# Execution and validation

Run the planner from the skill root. Use a fresh directory on storage visible to all workers. Only process trusted studies and run snapshots, which include executable Python code. A plan copies the selected CIFs, common inputs and scripts. The manifest records hashes, task IDs, replication counts and budgets. Treat the entire run directory as private.

## Plan a pilot

```sh
python3 scripts/workflow.py plan examples/toy runs/pilot --only toy --cpus 2 --job-slots 2 --minutes 10
cd runs/pilot
bash -n pool.sbatch
```

For your own study, omit `--only` to include every CIF. To prioritize long tasks, pass `--history previous-status.json` to the planner with a status report from a comparable protocol. The planner matches by stem, pressure and Widom guest only. It places longer successful tasks first and unknown durations last. It does not predict the time needed for changed models.

## Choose one execution mode

Load an environment that provides Python 3.9+ and the [RASPA3](https://github.com/iRASPA/RASPA3) 3.0.18 executable `raspa3` on PATH. Set `RASPA_DIR` to the installation prefix if required by your installation. Run a local queue from inside the run directory with `python3 -B scripts/workflow.py worker .`. A local worker processes tasks serially without a wall-time limit.

On a cluster, connect using an existing authorized SSH configuration and run the same workflow on a shared filesystem with atomic directory creation. Check account and partition policy, available cores, remaining job slots, array size limits, memory and time limits. Configure site-specific flags at submission. From the run root, submit once with `sbatch pool.sbatch` only when authorized. Record the array ID. See [Slurm job arrays](https://slurm.schedmd.com/job_array.html).

Each array element requests one CPU and claims tasks until the queue empties or a task fails. The array size is the minimum of tasks, available CPUs and available job slots. The ceiling in core-hours applies to one submission. It excludes requeues, retries and separate submissions. The script does not query account limits, enforce a global cap across submissions, or reserve time for the next task. A wall-time kill can leave a claim without a result.

## Inspect and recover

```sh
python3 -B scripts/workflow.py status . > status.json
python3 -B scripts/workflow.py status . --recheck > verified.json
```

The second command rereads completed task files and checks their hashes and parsed results. Use it after execution. Both commands return a nonzero status for failed or invalid tasks. Always inspect the counts, even after exit zero.

| State | Action |
| --- | --- |
| pending | Unclaimed. A new worker can pick this up after resources and prior jobs are reconciled. |
| claimed | A worker may still be active. Check `tasks/ID/start.json`, logs, `squeue` and `sacct`. |
| failed | Inspect `result.json` and `engine.log`. One authorized `python3 -B scripts/workflow.py retry . ID` runs a single task immediately on the current host. Use allocated compute resources. |
| invalid | A recheck found changed files or inconsistent results. Quarantine and investigate. |
| review | Parsed but uncertain. Examine block drift, zero loadings and errors. |
| checked | Passed the implemented checks. Establish scientific convergence separately. |

For an interrupted claim, add `--confirm-inactive` to the retry command only after confirming that its worker has stopped. Preserve the first attempt and its logs. Retries start from scratch in numbered subdirectories. Avoid concurrent retries for the same ID. Stop on recurring failures. For modified science inputs create a new plan.

## Interpret outputs

The checker reads the 3.0.18 text layout, produced cycle count, temperature, pressure, feed, both VDW cutoffs, box widths, charge source, ordered framework sites, guest distances and charges. A mismatch requires investigation, including possible site reordering or coordinate wrapping. Site comparison tolerance is 0.00000501 in printed coordinate or charge units. The generator emits a floating-point cutoff because a 3.0.18 smoke test used a 12 Å default when given integer `10` and applied 10 Å when given `10.0`.

GCMC metrics are absolute loadings in mol/kg of framework. Widom metrics are Henry coefficients in mol/kg/Pa and excess chemical potentials in kJ/mol. Excess chemical potential is distinct from isosteric heat. Each metric preserves the engine's reported ± value. Zero means or large relative errors trigger review. For loadings and Henry coefficients, the checker also compares the first and last equal-sized groups of blocks against the overall block mean, excluding an odd middle block from those groups. This is a drift heuristic. Inspect autocorrelation, stability under longer sampling, independent seeds and model sensitivity before making scientific claims. Preserve seeds, hashes, software environment, logs, charge provenance and the full run snapshot for reproducibility.

## Compare independent runs

For equal-length Widom blocks expressed in kelvin, combine the insertion weights using [Widom's exponential average](https://docs.lammps.org/fix_widom.html). The script evaluates `-T log(mean(exp(-mu_block/T)))` with a numerical shift. It checks the result against the printed kelvin value and the converted kJ/mol value. For GCMC it compares the block mean with the matching molecules-per-cell summary when available. Zero variation and inconsistent summaries trigger review. Relative drift and reported relative error are stored separately.

Run `python3 -B scripts/replicas.py /path/run-a /path/run-b` from the matching skill version for two or more completed native plans with identical input hashes. It rechecks each run and flags repeated seeds, different engine binaries, unresolved results and nonoverlapping reported ± ranges. Exit 2 means review. Consistency is a screening result. Matching intervals alone cannot rule out correlated samples or systematic bias. Use longer trajectories, independent initial conditions and domain benchmarks where warranted.

The [SSH guide](cluster.md) covers remote monitoring and guarded submission. Keep old run snapshots intact and use the original bundled worker for their status checks.
