"""Check independent repeat runs with identical inputs and engine binaries."""
import argparse
from collections import Counter
import json
from pathlib import Path
import sys

from audit import check, read
from workflow import current, load, status


def compare(rows):
    flags = []
    if any(r["state"] not in ("review", "checked") for r in rows):
        return ["incomplete or invalid run"]
    if len({r["seed"] for r in rows}) < len(rows):
        flags.append("repeated seed")
    if any(r["state"] == "review" for r in rows):
        flags.append("within-run review")
    first = rows[0]["metrics"]
    for name in first:
        metrics = [r["metrics"][name] for r in rows]
        check(len({m["unit"] for m in metrics}) == 1, "metric units changed")
        if max(m["value"]-m["error"] for m in metrics) > min(m["value"]+m["error"] for m in metrics):
            flags.append(name + ": reported error ranges do not overlap")
    return flags


def replicas(roots):
    check(len(roots) >= 2 and len(set(root.resolve() for root in roots)) == len(roots),
          "provide two or more distinct runs")
    plans = [load(root) for root in roots]
    for plan in plans[1:]:
        check(plan["hashes"] == plans[0]["hashes"], "different study inputs")
    reports = [status(root, recheck=True) for root in roots]
    output = []
    for rows in zip(*(r["tasks"] for r in reports)):
        job = rows[0]
        check(all((r["structure"], r["Pa"], r["widom"]) ==
                  (job["structure"], job["Pa"], job["widom"]) for r in rows),
              "task order differs")
        flags = compare(rows)
        if all(r["state"] in ("review", "checked") for r in rows):
            engines = {read(current(root, job["id"])[0] / "start.json")["engine_sha256"]
                       for root in roots}
            if len(engines) != 1:
                flags.append("different engine binaries")
        output.append(dict(id=job["id"], state="review" if flags else "consistent", flags=flags))
    return dict(counts=dict(Counter(r["state"] for r in output)), tasks=output)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("runs", nargs="+", type=Path)
    try:
        result = replicas(parser.parse_args().runs)
    except (OSError, KeyError, ValueError) as exc:
        sys.exit(str(exc))
    print(json.dumps(result, indent=2))
    sys.exit(2 if result["counts"].get("review") else 0)
