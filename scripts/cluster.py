"""Transport for read-only diagnostics and explicit submission of new plans."""
import argparse
import json
from pathlib import Path
import re
import subprocess
import sys
import time

HERE = Path(__file__).resolve().parent


def remote(args, program):
    command = "python3 -I -B -"
    if args.bridge:
        cmd = [str(args.bridge.resolve()), command]
    else:
        if not re.fullmatch(r"[a-zA-Z0-9_][a-zA-Z0-9_.@-]*", args.host):
            raise ValueError("use a configured SSH alias")
        cmd = ["ssh", "-T", "-o", "BatchMode=yes", "-o", "ConnectTimeout=15",
               "-o", "ForwardAgent=no", "-o", "ClearAllForwardings=yes",
               "-o", "StrictHostKeyChecking=yes", "-o", "UpdateHostKeys=no",
               args.host, command]
    result = subprocess.run(cmd, input=program, capture_output=True, text=True, timeout=90)
    if result.returncode:
        raise ValueError(f"remote exit {result.returncode}: {result.stderr[-500:]}")
    return json.loads(result.stdout)


def diagnostics(report, previous, stale):
    alerts = []
    baseline = {}
    if previous:
        if previous["arrays"] != report["arrays"] or previous["total"] != report["total"]:
            raise ValueError("previous snapshot belongs to another batch")
        baseline = {r["id"]: r for r in previous["tasks"]}
    changes = {}
    for row in report["tasks"]:
        state = row["state"]
        old = baseline.get(row["id"], {})
        if old and state != old["state"]:
            transition = old["state"] + " -> " + state
            changes[transition] = changes.get(transition, 0) + 1
        if state not in ("pending", "running", "configuring", "completing", "verified", "checked"):
            alerts.append(dict(id=row["id"], issue=state, cause=row.get("cause")))
        info = row.get("progress", {})
        if "observation" in info:
            alerts.append(dict(id=row["id"], issue=info["observation"]))
        before = old.get("progress", {})
        if (info.get("age_s", 0) >= stale and before.get("bytes") == info.get("bytes")
                and info.get("bytes") is not None and old.get("slot") == row.get("slot")
                and info["age_s"] - before["age_s"] >= min(stale, 60)):
            alerts.append(dict(id=row["id"], issue="unchanged_output_check_buffering"))
    for slot, worker in report["workers"].items():
        if worker["state"] in ("FAILED", "TIMEOUT", "OUT_OF_MEMORY", "CANCELLED", "NODE_FAIL",
                               "PREEMPTED", "BOOT_FAIL", "DEADLINE") or (
                worker["state"] == "COMPLETED" and worker.get("exit_code") != "0:0"):
            alerts.append(dict(slot=slot, issue=worker["state"], exit_code=worker.get("exit_code")))
    report["transitions"] = changes
    report["alerts"] = alerts


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    connect = parser.add_mutually_exclusive_group(required=True)
    connect.add_argument("--host")
    connect.add_argument("--bridge", type=Path, help="trusted local SSH wrapper")
    actions = parser.add_subparsers(dest="action", required=True)
    monitor = actions.add_parser("monitor")
    monitor.add_argument("config", type=Path)
    monitor.add_argument("--previous", type=Path)
    monitor.add_argument("--save", type=Path, required=True)
    monitor.add_argument("--stale-seconds", type=int, default=3600)
    monitor.add_argument("--count", type=int, default=1, help="maximum snapshots, default 1")
    monitor.add_argument("--interval", type=int, default=600, help="seconds between snapshots")
    args = parser.parse_args()
    if args.count < 1 or args.interval < 60:
        parser.error("use a positive count and at least 60 seconds between scans")
    config = json.loads(args.config.read_text())
    if args.save.exists() or args.stale_seconds < 60:
        parser.error("use a fresh snapshot path and a threshold of at least 60 seconds")
    program = (HERE / "observe.py").read_text()
    program += f"\nconfig = {config!r}\nprint(json.dumps(collect(Path(config['root']).expanduser(), config)))\n"
    previous = json.loads(args.previous.read_text()) if args.previous else None
    for i in range(args.count):
        path = args.save if not i else args.save.with_name(f"{args.save.stem}-{i+1}{args.save.suffix}")
        if path.exists():
            raise ValueError(f"snapshot already exists: {path}")
        if i:
            time.sleep(args.interval)
        report = remote(args, program)
        diagnostics(report, previous, args.stale_seconds)
        with path.open("x") as out:
            json.dump(report, out, indent=2)
        summary = {k: v for k, v in report.items() if k not in ("workers", "tasks", "alerts")}
        print(json.dumps(dict(summary, alert_count=len(report["alerts"]),
                              alerts=report["alerts"][:10]), indent=2), flush=True)
        if report["alerts"] or report["warnings"]:
            return 2
        if all(r["state"] in ("verified", "checked") for r in report["tasks"]):
            break
        previous = report
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError, KeyError, subprocess.TimeoutExpired) as exc:
        sys.exit(str(exc))
