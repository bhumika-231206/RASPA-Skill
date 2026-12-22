"""Opt-in submission for one staged, unused native plan. Never called by monitoring."""
from argparse import ArgumentParser
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def inspect(root):
    manifest = root / "manifest.json"
    fingerprint = digest(manifest)
    if fingerprint != (root / "manifest.sha256").read_text().strip():
        raise ValueError("manifest digest mismatch")
    plan = json.loads(manifest.read_text())
    if any((root / "tasks").iterdir()) or any((root / "logs").iterdir()) or (
            root / "submission.lock").exists() or (root / "submission.json").exists():
        raise ValueError("existing run or submission detected")
    if not plan["jobs"] or not 0 < plan["workers"] <= len(plan["jobs"]) or plan["minutes"] <= 0:
        raise ValueError("invalid plan limits")
    for subdir, entries in (("inputs", plan["hashes"]), ("scripts", plan["code"])):
        for name, expected in entries.items():
            path = root / subdir / name
            if not path.resolve().is_relative_to((root / subdir).resolve()) or digest(path) != expected:
                raise ValueError("staged file mismatch: " + name)
    return dict(manifest=fingerprint, batch=digest(root / "pool.sbatch"),
                tasks=len(plan["jobs"]), workers=plan["workers"], minutes=plan["minutes"])


def dispatch(root, expected, options, confirm):
    root = root.expanduser().resolve(strict=True)
    if not root.is_absolute() or inspect(root) != expected:
        raise ValueError("local and remote plans differ")
    if not confirm:
        return dict(preview=True, **expected)
    if confirm != expected["manifest"]:
        raise ValueError("confirmation must match full manifest hash")
    # Leave the lock on ambiguous failures, including connection loss after acceptance.
    (root / "submission.lock").mkdir()
    result = subprocess.run(["sbatch", "--parsable", *options, "pool.sbatch"], cwd=root,
                            text=True, capture_output=True, timeout=30, check=True)
    response = result.stdout.strip()
    if not re.fullmatch(r"[1-9]\d*(;[^;\s]+)?", response):
        raise ValueError("unknown sbatch reply, reconcile before any new submission")
    record = dict(array=int(response.split(";")[0]), options=options, **expected)
    with (root / "submission.json").open("x") as f:
        json.dump(record, f)
    return record


def main():
    from cluster import remote
    from workflow import batch_script
    parser = ArgumentParser(description=__doc__)
    target = parser.add_mutually_exclusive_group(required=True)
    target.add_argument("--host")
    target.add_argument("--bridge", type=Path)
    parser.add_argument("local", type=Path)
    parser.add_argument("remote_root")
    parser.add_argument("--account")
    parser.add_argument("--partition")
    parser.add_argument("--confirm-manifest", help="omit for read-only preview")
    args = parser.parse_args()
    if not args.remote_root.startswith(("/", "~/")):
        parser.error("provide an absolute remote path or ~/path")
    options = []
    for key in ("partition", "account"):
        value = getattr(args, key)
        if value:
            if not re.fullmatch("[a-zA-Z0-9_.-]+", value):
                parser.error("invalid " + key)
            options.append("--" + key + "=" + value)
    spec = inspect(args.local)
    if (args.local / "pool.sbatch").read_text() != batch_script(spec["workers"], spec["minutes"]):
        parser.error("use the generated, unmodified batch script")
    program = Path(__file__).read_text().split("\ndef main():")[0]
    program += (f"\nprint(json.dumps(dispatch(Path({args.remote_root!r}), {spec!r}, "
                f"{options!r}, {args.confirm_manifest!r})))\n")
    print(json.dumps(remote(args, program), indent=2))


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError, subprocess.TimeoutExpired) as exc:
        sys.exit(f"{exc}. If submission was requested, check Slurm and the lock before retrying.")
