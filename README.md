# RASPA-Skill

[中文说明](README.zh-CN.md) · [Study format](references/study.md) · [Slurm and recovery](references/execution.md) · [SSH monitoring](references/cluster.md) · [MIT](LICENSE) · [Roadmap](ROADMAP.md) · [Discussions](https://github.com/yimi528/RASPA-Skill/discussions)

A research skill for auditing RASPA3 adsorption studies and running high-throughput GCMC and Widom calculations. An agent turns the request into a study specification. Python scripts check the inputs, build an isolated run, and compare the simulation output with the requested conditions.

**Validation status.** Local tests cover RASPA 3.0.18 with synthetic inputs. Read-only monitoring has run against a live Slurm queue. Submission and fault handling have been tested with a simulated scheduler. Cluster throughput and the accuracy of material predictions have not been benchmarked.

## Try it without a cluster

Python 3.9+ and the standard library are enough to audit inputs, prepare a plan and run the offline tests.

```sh
git clone https://github.com/yimi528/RASPA-Skill.git raspa-skill
cd raspa-skill
python3 -B scripts/workflow.py audit examples/toy
python3 -B scripts/workflow.py plan examples/toy runs/demo --cpus 2 --job-slots 2 --minutes 10
python3 -B scripts/workflow.py status runs/demo
python3 -B -m unittest discover -s tests -v
```

Expect **one synthetic structure, two pending tasks** and an array ceiling of one third of a core-hour. The planner refuses to overwrite an existing directory. The example uses invented force-field parameters, a toy P1 structure, and short runs for testing only.

To run the calculations locally, activate an environment containing `raspa3` version 3.0.18 and run the following from the repository root after planning. The local worker processes both tasks sequentially. A `review` result is common with this short example.

```sh
python3 -B runs/demo/scripts/workflow.py worker runs/demo
python3 -B runs/demo/scripts/workflow.py status runs/demo --recheck
RASPA_SMOKE=1 python3 -B -m unittest discover -s tests -v
```

## Use as an agent skill

Place this checkout under `~/.codex/skills/raspa-skill` to make [SKILL.md](SKILL.md) discoverable in Codex. Other Agent Skills clients can load the same directory. Keep research inputs and runs outside the skill installation.

> Use $raspa-skill to audit my study at ./study. Check N₂ geometry and CIF charges, then plan a two-structure pilot for Slurm with eight free CPUs, four free job slots and 30 minutes per worker. Do not submit.

## What is checked

| Stage | Behavior |
| --- | --- |
| Before execution | Check pair distances against independent model references, force-field coverage, neutrality, occupancies, feed composition and cutoff-compatible supercells. |
| Planning | Generate one GCMC task per pressure and one Widom task per requested guest per structure. Snapshot inputs, scripts and SHA-256 hashes. |
| Execution | Use a local worker or a bounded Slurm array with dynamic task claims. Optionally prioritize historically long tasks. Keep failed attempts for diagnosis. |
| After execution | Check actual site charges, guest geometry, cutoffs, conditions, cycles, loadings and Widom results. Flag large reported errors and differences between early and late blocks. |

Read the [input contract](references/study.md) before using your own models. The supported profile uses charged P1 frameworks, rigid guests, shifted Lorentz–Berthelot interactions, Ewald electrostatics and unit fugacity coefficients. A completed job can still require longer sampling. See [execution and validation](references/execution.md) for limitations.

## Monitor Slurm jobs over SSH

The [SSH guide](references/cluster.md) describes two supported layouts, a native worker pool and a pool with separate GCMC and Widom pilot arrays. Configure a trusted SSH alias, copy the appropriate JSON example into a private directory outside this checkout, and replace the example array IDs and paths. The commands below assume that directory is available as `$PRIVATE_DIR` and the alias is `my-cluster`.

```sh
python3 -B scripts/cluster.py --host my-cluster monitor "$PRIVATE_DIR/batch.json" --save "$PRIVATE_DIR/first.snapshot.json"
python3 -B scripts/cluster.py --host my-cluster monitor "$PRIVATE_DIR/batch.json" --previous "$PRIVATE_DIR/first.snapshot.json" --save "$PRIVATE_DIR/next.snapshot.json" --count 3 --interval 600
```

The first command takes one snapshot. The second compares up to three more snapshots, ten minutes apart. The collector matches task claims with Slurm records and samples a bounded number of output tails. It never submits, cancels or retries jobs. Exit code 2 after saving a snapshot means an alert or incomplete scheduler data needs review.

| Signal | What to check |
| --- | --- |
| `pending` | A task can wait inside the worker pool without its own Slurm job ID. |
| `unconfirmed` | Scheduler evidence is missing. Check the job before considering a retry. |
| `interrupted` | Accounting reports a terminal state but the task lacks a final result. Inspect the exit code and logs. |
| `review` | Inspect uncertainties, block drift and consistency checks before using the result. |

### Preview a submission or compare repeats

For a **new, unused plan**, stage a copy on shared storage and follow the [submission guide](references/cluster.md#submit-a-new-native-plan). The separate `scripts/submit.py` command previews by default. Submission requires the full manifest hash and creates a lock to prevent duplicate requests through this command.

For two completed native runs with identical inputs, use the matching skill version to [compare independent runs](references/execution.md#compare-independent-runs).

```sh
python3 -B scripts/replicas.py "$PRIVATE_DIR/run-a" "$PRIVATE_DIR/run-b"
```

The comparison flags repeated seeds, different engine binaries, within-run warnings and nonoverlapping reported error ranges. For Widom simulations, the validator averages insertion weights across equal-length blocks and checks the reported excess chemical potential in both K and kJ/mol. A consistent result still needs a scientific convergence assessment.

## Contribute

[Choose a starter task](https://github.com/yimi528/RASPA-Skill/labels/good%20first%20issue) or read the [community invitation](community/INVITATION.md). The toy audit and offline tests run without cluster access. Comment on the issue before starting, then follow the [contribution guide](CONTRIBUTING.md) and [code of conduct](CODE_OF_CONDUCT.md).

If you use RASPA-Skill in a study, see [CITATION.cff](CITATION.cff). Record the software commit or release and cite the engine and scientific models separately.

## Sharing results safely

Keep connection settings, account names, real paths, job identifiers, snapshots and unpublished outputs outside the repository. Even a metadata-only snapshot can identify a run. Use synthetic or explicitly redistributable examples in issues and pull requests.

[raspa2-calc](https://github.com/Arobotmaster/raspa2-calc) inspired the workflow. This repository implements its own scripts and does not bundle [RASPA3](https://github.com/iRASPA/RASPA3), third-party force fields or research datasets.
