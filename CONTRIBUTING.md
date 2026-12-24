# Contributing to RASPA-Skill

You can contribute a small test, a scientific correction or a documentation example without access to an HPC cluster. Use [Discussions](https://github.com/yimi528/RASPA-Skill/discussions) for questions and early ideas. Use [Issues](https://github.com/yimi528/RASPA-Skill/issues) for reproducible problems and scoped changes.

## Pick one change

1. Look through the [starter tasks](https://github.com/yimi528/RASPA-Skill/labels/good%20first%20issue) or the [roadmap](ROADMAP.md). Check the conversation for work already in progress. Comment with your proposed scope so others can coordinate.
2. For an issue labeled [design needed](https://github.com/yimi528/RASPA-Skill/labels/design%20needed), describe the interface, assumptions and a small test case before writing a large patch. A single failing example can be useful on its own.
3. Fork the repository, make a focused change on a branch in your fork, and open a pull request against `main`. Link the issue, give reproduction steps and name any remaining limitations.

## Run the offline checks

From the repository root, use Python 3.9 or newer and a POSIX shell. The default suite uses synthetic cases and fake scheduler commands.

```sh
python3 -B scripts/workflow.py audit examples/toy
python3 -B -m unittest discover -s tests -v
git diff --check
```

The audit should find one structure and two tasks. The engine test is skipped by default. To run it locally with RASPA 3.0.18 available on PATH, use `RASPA_SMOKE=1 python3 -B -m unittest discover -s tests -v`. Review flags are common for short simulations.

## What reviewers need

- **Scientific changes** — Identify the model, units and source. Show a known-valid case and a counterexample with an independently derived expectation. Explain how the change affects existing results and unsupported inputs. See the [study contract](references/study.md).
- **Workers and schedulers** — Test with temporary directories and synthetic command output. Include a failure case and show what a retry preserves. Keep [monitoring](references/cluster.md) read-only. A contribution never requires a live submission.
- **User-facing changes** — Show a working command, expected output and migration notes where applicable. Keep the English and Chinese quick starts consistent. Mention if you need translation help.
- **Dependencies** — Keep the core offline path usable with the Python standard library. Isolate optional integrations and document how to test them.

## Public data and credit

Before posting, check the entire diff including filenames, screenshots and generated files. Use synthetic or explicitly redistributable fixtures with provenance. Exclude real hostnames, credentials, account identifiers, paths, run snapshots and unpublished data. If a problem requires sensitive context, describe its structure with an invented example.

The project uses the [MIT license](LICENSE). Submit only material you may contribute under the applicable terms. Preserve third-party notices. Follow the [code of conduct](CODE_OF_CONDUCT.md).

Git history and pull requests document software contributions. [CITATION.cff](CITATION.cff) describes how to cite the software. Authorship of any research paper is assessed separately for that paper under its venue's criteria. Opening an issue or merging a PR neither guarantees nor waives authorship. If a collaboration grows into research, discuss roles, attribution and publication plans early, record contributions and revisit them before submission.
