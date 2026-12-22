# RASPA-Skill

[中文说明](README.zh-CN.md) · [Study format](references/study.md) · [Slurm and recovery](references/execution.md) · [MIT](LICENSE)

A research skill for auditing RASPA3 adsorption studies and running high-throughput GCMC and Widom calculations. An agent turns the request into a study specification. Python scripts check the inputs, build an isolated run, and compare the simulation output with the requested conditions.

**Early prototype.** Tested locally with RASPA 3.0.18 on synthetic data. The Slurm script has been syntax-checked and the worker pool tested with local processes. Live cluster performance and scientific accuracy on real materials remain unvalidated.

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

## Scope and contributions

Current priorities include a live Slurm pilot, broader CIF support, independent convergence checks and reproducible benchmarking. The CLI does not automate SSH access, submit jobs, rank materials, or train models. Please use synthetic or explicitly redistributable examples in bug reports. Remove private paths, credentials, run identifiers and unpublished results.

[raspa2-calc](https://github.com/Arobotmaster/raspa2-calc) inspired the workflow. This repository implements its own scripts and does not bundle [RASPA3](https://github.com/iRASPA/RASPA3), third-party force fields or research datasets.
