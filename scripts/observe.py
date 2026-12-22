"""Read-only Slurm/filesystem collector. Standalone so SSH can stream it on stdin."""
import csv
from collections import Counter, defaultdict
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import subprocess
import time


def small(path, limit=4096):
    try:
        with path.open("rb") as f:
            return f.read(limit).decode(errors="replace").strip()
    except FileNotFoundError:
        return ""


def scheduler(arrays):
    ids = ",".join(map(str, arrays))
    if not re.fullmatch(r"[1-9]\d*(,[1-9]\d*)*", ids):
        raise ValueError("expected numeric Slurm array IDs")
    commands = [
        ["sacct", "-X", "-n", "-P", "-j", ids, "-o", "JobID,JobIDRaw,State,ExitCode,ElapsedRaw,TimelimitRaw"],
        ["squeue", "-r", "-h", "-j", ids, "-o", "%F_%K|%A|%T|%C|%M|%L"],
    ]
    workers, warnings = {}, []
    for cmd in commands:
        try:
            result = subprocess.run(cmd, capture_output=True, text=True, timeout=15)
        except (OSError, subprocess.TimeoutExpired):
            warnings.append(cmd[0] + "_unavailable")
            continue
        if result.returncode:
            warnings.append(cmd[0] + "_unavailable")
            continue
        for line in result.stdout.splitlines():
            fields = [s.strip() for s in line.split("|")]
            if len(fields) != 6 or not re.fullmatch(r"\d+_\d+", fields[0]):
                warnings.append(cmd[0] + "_unparsed")
                continue
            key, raw, state, value, elapsed, remaining = fields
            if key.split("_")[0] not in ids.split(","):
                continue
            entry = dict(job=raw, state=state.split()[0].rstrip("+"), source=cmd[0])
            if cmd[0] == "squeue":
                entry.update(cpus=int(value), elapsed=elapsed, remaining=remaining)
            else:
                entry.update(exit_code=value, elapsed_s=elapsed, limit_min=remaining)
            workers[key] = entry
    return workers, sorted(set(warnings))


def legacy(root, config):
    pilots = config["pilots"]
    if set(pilots) != {"gcmc", "widom"}:
        raise ValueError("expected a pilot array per protocol")
    with (root / "manifest.csv").open() as stream:
        indices = [int(r["idx"]) for r in csv.DictReader(stream)]
    chosen = set(config["pilot_indices"])
    if (not indices or len(set(indices)) != len(indices) or
            not chosen.issubset(indices) or any(type(i) is not int for i in chosen)):
        raise ValueError("invalid manifest or pilot indices")
    queue = (root / "queue.txt").read_text().splitlines()
    expected = {f"{mode}_{i}" for mode in pilots for i in indices if i not in chosen}
    if set(queue) != expected or len(queue) != len(expected):
        raise ValueError("queue coverage or duplicate task")
    claims = root / "claims"
    assigned = {d.name for d in claims.iterdir()}
    if assigned - expected:
        raise ValueError("unexpected or duplicate pilot claim")
    for mode, array in pilots.items():
        for i in indices:
            key = f"{mode}_{i}"
            base = root / mode / str(i)
            if i not in chosen and key not in assigned:
                yield dict(id=key, mode=mode, state="pending"), base
                continue
            row = dict(id=key, mode=mode, state="claimed")
            markers = set()
            if i in chosen:
                row["slot"] = f"{array}_{i}"
                row["pilot"] = True
            else:
                claim = claims / key
                markers = {p.name for p in claim.iterdir()}
                row["job"] = small(claim / "worker", 64)
            verified = small(base / "verified.txt").split()[:3]
            if "failed" in markers:
                row["state"] = "conflict" if verified or "pass" in markers else "failed"
                row["cause"] = cause(small(claims / key / "failed"))
            elif verified == ["PASS", mode, str(i)]:
                row["state"] = "verified" if i in chosen or "pass" in markers else "marker_pending"
            elif verified or "pass" in markers:
                row["state"] = "marker_mismatch"
            yield row, base


def native(root):
    jobs = json.loads((root / "manifest.json").read_text())["jobs"]
    if not jobs or [j["id"] for j in jobs] != list(range(len(jobs))):
        raise ValueError("invalid job manifest")
    for job in jobs:
        base = root / "tasks" / str(job["id"])
        task = base
        n = 0
        while (base / f"retry-{n+1}").exists():
            n += 1
            task = base / f"retry-{n}"
        row = dict(id=str(job["id"]), mode="widom" if job["widom"] else "gcmc",
                   state="pending", attempt=n)
        if task.exists():
            row["state"] = "claimed"
            start = json.loads(small(task / "start.json") or "{}")
            row["job"] = str(start.get("slurm") or "")
            if (task / "result.json").is_file():
                result = json.loads((task / "result.json").read_text())
                row["state"] = result["state"]
                if row["state"] == "failed":
                    row["cause"] = cause(result.get("reason", ""))
                elif result.get("flags"):
                    row["flags"] = result["flags"]
        yield row, task


def cause(text):
    for pattern, label in [(r"timed out|time limit|TimeoutExpired", "timeout"),
                           (r"out.of.memory|oom.kill|MemoryError", "memory"),
                           (r"quota|no space", "storage"),
                           (r"SIGSEGV|segmentation", "segfault"),
                           (r"verify.py|charge|cutoff|geometry|incomplete", "verification"),
                           (r"FileNotFound|No such file", "missing_input")]:
        if re.search(pattern, text, re.I):
            return label
    return "inspect_logs"


def sample(task):
    files = list((task / "output").glob("*.txt"))
    if len(files) != 1:
        return {"observation": "multiple_outputs" if files else "awaiting_output"}
    path, = files
    stat = path.stat()
    with path.open("rb") as stream:
        stream.seek(max(0, stat.st_size - 32768))
        tail = stream.read(32768).decode(errors="replace")
    info = dict(bytes=stat.st_size, age_s=max(0, int(time.time()-stat.st_mtime)))
    cycles = re.findall(r"^(?:(Initialization|Equilibration): )?Current cycle: (\d+) out of (\d+)", tail, re.M)
    if "Simulation finished!" in tail or "Final state after " in tail:
        info["phase"] = "finishing"
    elif cycles:
        phase, cycle, total = cycles[-1]
        info.update(phase=phase.lower() or "production", cycle=int(cycle), total=int(total))
    # At zero pressure, ideal and total chemical potentials can be nonfinite.
    for line in tail.splitlines():
        if (re.search(r"Average Henry coefficient:|Excess chemical potential:|Abs\. loading average", line)
                and re.search(r"(?i)\b(?:nan|inf|infinity)\b", line)):
            info["observation"] = "nonfinite_target_metric"
    return info


def collect(root, config):
    started = time.time()
    layout = config["layout"]
    arrays = [config["array"]]
    if layout == "claims":
        arrays.extend(config["pilots"].values())
    elif layout != "native":
        raise ValueError("choose claims or native layout")
    if len(set(arrays)) != len(arrays):
        raise ValueError("overlapping Slurm arrays")
    limit = config.get("sample", 8)
    if type(limit) is not int or not 0 <= limit <= 64:
        raise ValueError("sample must be 0..64")
    tasks = list((legacy(root, config) if layout == "claims" else native(root)))
    workers, warnings = scheduler(arrays)
    reverse = {w["job"]: key for key, w in workers.items() if key.split("_")[0] == str(arrays[0])}
    active = defaultdict(list)
    for row, path in tasks:
        slot = row.get("slot") or reverse.get(row.get("job"))
        if slot:
            row["slot"] = slot
        worker = workers.get(slot, {})
        state = worker.get("state", "UNKNOWN")
        if row["state"] == "claimed":
            if state == "RUNNING" and worker.get("source") == "squeue":
                row["state"] = "running"
                active[slot].append(row)
            elif state in ("PENDING", "CONFIGURING", "COMPLETING", "SUSPENDED", "RESIZING"):
                row["state"] = state.lower()
            elif state in ("UNKNOWN", "RUNNING") or worker.get("source") == "squeue":
                row["state"] = "unconfirmed"
            else:
                row.update(state="interrupted", cause=state.lower() if state != "COMPLETED"
                           else "completed_without_result")
        if row.get("pilot") and row["state"] == "verified" and state not in (
                "RUNNING", "COMPLETING", "COMPLETED", "UNKNOWN"):
            row["state"] = "conflict"
    pool_key = str(arrays[0]) + "_"
    pool = {k: w for k, w in workers.items() if k.startswith(pool_key)}
    if any(w["state"] == "RUNNING" and w.get("cpus", 1) != 1 for w in workers.values()):
        warnings.append("unexpected_cpus_per_worker")
    if layout == "claims":
        for mode, array in config["pilots"].items():
            expected = {f"{array}_{i}" for i in config["pilot_indices"]}
            if expected != {k for k in workers if k.startswith(str(array) + "_")}:
                warnings.append(mode + "_pilot_coverage")
    if config.get("pool_size") is not None and len(pool) != config["pool_size"]:
        warnings.append("pool_coverage")
    for group in active.values():
        if len(group) > 1:
            for row in group:
                row["state"] = "multiple_active_claims"
    candidates = [(r, p) for r, p in tasks if r["state"] == "running"]
    candidates.sort(key=lambda pair: (not pair[0].get("pilot"), pair[0]["id"]))
    for row, path in candidates[:limit]:
        try:
            row["progress"] = sample(path)
        except OSError:
            row["progress"] = {"observation": "unreadable"}
    rows = [r for r, p in tasks]
    counts = {mode: dict(Counter(r["state"] for r in rows if r["mode"] == mode))
              for mode in ("gcmc", "widom")}
    if any("pending" in c for c in counts.values()) and not any(
            w["source"] == "squeue" and w["state"] in ("RUNNING", "PENDING", "CONFIGURING")
            for w in pool.values()):
        warnings.append("pending_without_visible_pool")
    return dict(at=datetime.now(timezone.utc).isoformat(), scan_s=round(time.time()-started, 2),
                arrays=arrays, total=len(rows), counts=counts, warnings=warnings,
                slurm=dict(Counter(w["state"] for w in workers.values())),
                running_cpus=sum(w.get("cpus", 0) for w in workers.values() if w["state"] == "RUNNING"),
                workers=workers, tasks=rows)
