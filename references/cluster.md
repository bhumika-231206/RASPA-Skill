# SSH operations

Use Python 3.9+ on both hosts and a trusted SSH alias with host keys already verified. For gateways, replace `--host my-cluster` with `--bridge /path/to/trusted-wrapper`. A wrapper receives one command argument, forwards its standard input to that command, and returns its stdout, stderr and exit code. Keep aliases, private paths, snapshots and credentials outside the public repository.

## Read-only monitoring

Set `PRIVATE_DIR` to a private directory outside the checkout. For an existing native pool, save this as `$PRIVATE_DIR/batch.json` with the real run root, Slurm parent array ID and expected number of workers.

```json
{"root":"~/runs/pilot","layout":"native","array":100,"pool_size":2,"sample":2}
```

A second layout supports separate GCMC and Widom pilot arrays plus a shared worker pool. Both pilot arrays must use the same indices. Replace the following synthetic identifiers.

```json
{
  "root":"~/runs/paired",
  "layout":"claims",
  "array":100,
  "pool_size":8,
  "pilots":{"gcmc":101,"widom":102},
  "pilot_indices":[1,3],
  "sample":4
}
```

This layout expects `manifest.csv` with numeric `idx`, a complete nonpilot `queue.txt` of keys like `gcmc_2`, `claims/KEY/worker` holding a numeric Slurm job ID and optional `pass` or `failed` markers. Each successful case has `MODE/INDEX/verified.txt` beginning with `PASS MODE INDEX`. The monitor checks this record without repeating the original scientific verification.

```sh
python3 -B scripts/cluster.py --host my-cluster monitor "$PRIVATE_DIR/batch.json" --save "$PRIVATE_DIR/first.snapshot.json"
python3 -B scripts/cluster.py --host my-cluster monitor "$PRIVATE_DIR/batch.json" --previous "$PRIVATE_DIR/first.snapshot.json" --save "$PRIVATE_DIR/next.snapshot.json" --count 3 --interval 600
```

The monitor streams a standard-library collector over stdin with bytecode disabled. It reads metadata, issues one [sacct](https://slurm.schedmd.com/sacct.html) and one [squeue](https://slurm.schedmd.com/squeue.html) query per snapshot, and samples the last 32 KiB of up to 64 running outputs. Set `sample` to zero for metadata only. Pilot tasks take priority, followed by stable task order. Shared filesystems still incur read load. Adapt the interval to local policy. The first command takes one snapshot. The second saves up to three new snapshots ten minutes apart, stopping on alerts, incomplete telemetry or completion. Existing files are never overwritten.

- A pending task has no claim. It can be waiting in a worker queue without a distinct Slurm allocation. A completed worker can have handled multiple tasks.
- Live array slots are matched to numeric job IDs. Missing scheduler evidence yields `unconfirmed`. A terminal accounting record without a final result yields `interrupted`. Markers and scheduling state can change during a scan. Recheck before intervention.
- Stable output size on the same worker across scans can flag possible stalls after `--stale-seconds` (default 3600). Buffering, a long cycle, or a phase change can explain quiet files. Initialization and production have separate cycle counters. No automatic recovery occurs.
- Counts, sampled cycles and transitions are separate from uncertainty checks. Exit 0 means no observed alert. Exit 2 after a saved scan means review the snapshot. Read stderr for configuration, SSH and parsing failures.

## Submit a new native plan

Use only for a newly planned, authorized computation. Stage a copy of the unused plan on the cluster's shared filesystem. Retain the matching local plan. Verify the compute environment, account, requested cores, remaining job slots, partition and single-array cost ceiling. Run a preview from the skill root.

```sh
python3 -B scripts/submit.py --host my-cluster /local/new-plan /shared/new-plan --partition compute
```

The preview checks local and remote manifests, inputs, scripts, the generated batch file and evidence of previous use. It reads every staged input. It is separate from monitoring. If authorized to submit, repeat the same command once with `--confirm-manifest` followed by the complete preview hash. Optional `--account` and `--partition` are passed to [sbatch](https://slurm.schedmd.com/sbatch.html). A successful submission creates `submission.lock` and `submission.json` in the remote root. Record the returned array ID for monitoring.

The lock guards this command against repeat submission. A manual scheduler invocation can bypass it. After any timeout or ambiguous failure, reconcile queue and accounting records before further action. Do not remove the lock automatically. This command cannot submit an existing claims-layout run.
