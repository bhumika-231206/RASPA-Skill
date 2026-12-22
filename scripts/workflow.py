"""Plan a portable run, then process its queue locally or on a shared filesystem."""
import argparse
from collections import Counter
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import time

from audit import check, compare_pair, framework, positive, read, sha, simulation, study
from validation import verify

CODE = ("audit.py", "validation.py", "workflow.py")


def save(path, obj):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(obj, indent=2, allow_nan=False) + "\n")
    tmp.replace(path)


def inventory(source, only):
    c, types = study(source)
    structures = sorted((source / "structures").glob("*.cif"))
    check(structures, "no structures/*.cif")
    if only:
        structures = [p for p in structures if p.stem in only]
        check(len(structures) == len(set(only)), "unknown pilot structure")
    common = ["study.json", "force_field.json"] + [g + ".json" for g in c["models"]]
    hashes = {name: sha(source / name) for name in common}
    jobs, errors = [], []
    protocols = [(p, None) for p in c["pressures_Pa"]] + [(None, g) for g in c["widom"]]
    for path in structures:
        try:
            sites, cells = framework(path, types, c["cutoff_A"])
        except (ValueError, KeyError, OSError, StopIteration, TypeError) as exc:
            errors.append(f"{path.name}: {exc!r}")
            continue
        key = "structures/" + path.name
        hashes[key] = sha(path)
        for pressure, gas in protocols:
            jobs.append(dict(id=len(jobs), structure=path.stem, Pa=pressure, widom=gas,
                             cells=cells, sites=len(sites)))
    if errors:
        raise ValueError(f"{len(errors)} invalid structures\n" + "\n".join(errors))
    return dict(hashes=hashes, common=common, jobs=jobs)


def batch_script(workers, minutes):
    return f"""#!/bin/bash
#SBATCH --array=0-{workers-1}
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=1
#SBATCH --time={minutes}
#SBATCH --output=logs/%A_%a.log
set -euo pipefail
cd "$SLURM_SUBMIT_DIR"
exec python3 -B scripts/workflow.py worker .
"""


def prepare(args, manifest):
    workers = min(args.cpus, args.job_slots, len(manifest["jobs"]))
    check(workers > 0 and args.minutes > 0, "worker budgets and minutes must be positive")
    run = args.run
    queue = list(range(len(manifest["jobs"])))
    if args.history:
        # A previous status report can be used when protocols match.
        history = read(args.history)["tasks"]
        times = {(r["structure"], r["Pa"], r["widom"]): positive(r["seconds"], "duration")
                 for r in history if r["state"] in ("review", "checked")}
        for job in manifest["jobs"]:
            job["estimate_s"] = times.get((job["structure"], job["Pa"], job["widom"]))
        queue.sort(key=lambda i: -(manifest["jobs"][i]["estimate_s"] or 0))
    manifest.update(queue=queue, workers=workers, minutes=args.minutes,
                    core_hours_upper_bound=workers*args.minutes/60,
                    python=platform.python_version(), created_unix=time.time())
    run.mkdir(parents=True, exist_ok=False)
    for name in ("inputs/structures", "scripts", "tasks", "logs"):
        (run / name).mkdir(parents=True)
    for name, digest in manifest["hashes"].items():
        target = run / "inputs" / name
        shutil.copyfile(args.source / name, target)
        check(sha(target) == digest, "changed while copying " + name)
    manifest["code"] = {}
    for name in CODE:
        target = run / "scripts" / name
        shutil.copyfile(Path(__file__).with_name(name), target)
        manifest["code"][name] = sha(target)
    save(run / "manifest.json", manifest)
    (run / "manifest.sha256").write_text(sha(run / "manifest.json") + "\n")
    (run / "pool.sbatch").write_text(batch_script(workers, args.minutes))
    return dict(workers=workers, core_hours_upper_bound=manifest["core_hours_upper_bound"])


def load(run):
    path = run / "manifest.json"
    check(sha(path) == (run / "manifest.sha256").read_text().strip(), "manifest changed")
    manifest = read(path)
    for name in CODE:
        check(sha(Path(__file__).with_name(name)) == manifest["code"][name],
              "use the original snapshot scripts: " + name)
    return manifest


def materialize(run, manifest, job, task):
    files = {name: name for name in manifest["common"]}
    files["framework.cif"] = "structures/" + job["structure"] + ".cif"
    for name, src in files.items():
        shutil.copyfile(run / "inputs" / src, task / name)
        check(sha(task / name) == manifest["hashes"][src], "changed input " + src)
    c, types = study(task)
    sites, cells = framework(task / "framework.cif", types, c["cutoff_A"])
    check(cells == job["cells"] and len(sites) == job["sites"], "cell mismatch")
    sim = simulation(c, cells, job["Pa"], job["widom"])
    save(task / "simulation.json", sim)
    return c, types, sites


def execute(run, manifest, job, task, engine):
    start = time.monotonic()
    meta = dict(start_unix=time.time(), python=platform.python_version(),
                slurm=os.environ.get("SLURM_JOB_ID"), array=os.environ.get("SLURM_ARRAY_TASK_ID"),
                engine_sha256=sha(engine))
    save(task / "start.json", meta)
    try:
        c, types, sites = materialize(run, manifest, job, task)
        inputs = {p.name: sha(p) for p in task.iterdir() if p.is_file()}
        env = dict(os.environ, OMP_NUM_THREADS="1", OPENBLAS_NUM_THREADS="1", MKL_NUM_THREADS="1",
                   VECLIB_MAXIMUM_THREADS="1", BLIS_NUM_THREADS="1")
        with (task / "engine.log").open("wb") as log:
            subprocess.run([engine], cwd=task, env=env, stdout=log,
                           stderr=subprocess.STDOUT, check=True)
        for name, digest in inputs.items():
            check(sha(task / name) == digest, name + " mutated during run")
        output, = (task / "output").glob("*.txt")
        result = verify(output.read_text(), c, job, sites, types)
        result.update(inputs=inputs, output=output.name, output_sha256=sha(output))
    except Exception as exc:
        result = dict(state="failed", reason=f"{type(exc).__name__}: {exc}")
    result["seconds"] = time.monotonic() - start
    save(task / "result.json", result)
    print(job["id"], result["state"], result.get("reason", ""), flush=True)
    return result["state"] != "failed"


def current(run, idx):
    base = run / "tasks" / str(idx)
    if not base.exists():
        return base, {"state": "pending"}
    attempt = 0
    task = base
    while (base / f"retry-{attempt+1}").exists():
        attempt += 1
        task = base / f"retry-{attempt}"
    path = task / "result.json"
    result = read(path) if path.exists() else dict(state="claimed")
    result["attempt"] = attempt
    return task, result


def worker(args):
    run = args.run
    manifest = load(run)
    engine = shutil.which("raspa3")
    check(engine, "raspa3 missing from PATH")
    engine = Path(engine).resolve()
    if args.command == "retry":
        check(0 <= args.id < len(manifest["jobs"]), "invalid id")
        _, result = current(run, args.id)
        check(result["state"] == "failed" or
              (result["state"] == "claimed" and args.confirm_inactive), "not eligible to retry")
        task = run / "tasks" / str(args.id) / f"retry-{result['attempt']+1}"
        task.mkdir()
        return execute(run, manifest, manifest["jobs"][args.id], task, engine)
    claimed = set(os.listdir(run / "tasks"))
    for idx in manifest["queue"]:
        if str(idx) in claimed:
            continue
        task = run / "tasks" / str(idx)
        try:
            task.mkdir()  # The sole claim operation, including on shared filesystems.
        except FileExistsError:
            continue
        if not execute(run, manifest, manifest["jobs"][idx], task, engine):
            return False  # Stop this worker on first failure.
    return True


def status(run, recheck=False):
    manifest = load(run)
    rows = []
    for job in manifest["jobs"]:
        task, result = current(run, job["id"])
        if recheck and result["state"] in ("review", "checked"):
            try:
                for name, digest in result["inputs"].items():
                    check(sha(task / name) == digest, "changed " + name)
                output = task / "output" / result["output"]
                check(sha(output) == result["output_sha256"], "changed output")
                c, types = study(task)
                sites, cells = framework(task / "framework.cif", types, c["cutoff_A"])
                checked = verify(output.read_text(), c, job, sites, types)
                check(all(result[k] == v for k, v in checked.items()), "changed result")
            except (OSError, ValueError, KeyError) as exc:
                result = dict(state="invalid", reason=str(exc))
        rows.append(dict(job, **result))
    return dict(counts=dict(Counter(r["state"] for r in rows)), tasks=rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    pair = commands.add_parser("compare")
    pair.add_argument("source", type=Path)
    pair.add_argument("structure")
    pair.add_argument("gcmc", type=Path)
    pair.add_argument("widom", type=Path)
    for name in ("audit", "plan"):
        p = commands.add_parser(name)
        p.add_argument("source", type=Path)
        p.add_argument("--only", action="append", help="CIF stem, repeat for a pilot")
        if name == "plan":
            p.add_argument("run", type=Path)
            for budget in ("--cpus", "--job-slots", "--minutes"):
                p.add_argument(budget, required=True, type=int)
            p.add_argument("--history", type=Path)
    for name in ("worker", "retry", "status"):
        p = commands.add_parser(name)
        p.add_argument("run", type=Path)
        if name == "retry":
            p.add_argument("id", type=int)
            p.add_argument("--confirm-inactive", action="store_true")
        if name == "status":
            p.add_argument("--recheck", action="store_true")
    args = parser.parse_args()
    if args.command in ("plan", "audit"):
        data = inventory(args.source, args.only)
        report = dict(tasks=len(data["jobs"]), structures=len(data["hashes"])-len(data["common"]),
                      max_cells=[max(j["cells"][i] for j in data["jobs"]) for i in range(3)])
        if args.command == "plan":
            report.update(prepare(args, data))
    elif args.command == "compare":
        report = compare_pair(args.source, args.structure, args.gcmc, args.widom)
    elif args.command == "status":
        report = status(args.run, args.recheck)
        print(json.dumps(report, indent=2))
        return int(bool(set(report["counts"]) & {"invalid", "failed"}))
    else:
        return int(not worker(args))
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (ValueError, KeyError, TypeError, OSError, AttributeError, OverflowError, IndexError, StopIteration) as exc:
        sys.exit(f"error: {exc}")
