# RASPA-Skill community roadmap

The aim is to make it easier to check what an adsorption simulation actually ran and understand the results. Each item below is a proposal with a bounded first contribution. Milestones group related work without promising a release date. See [open issues](https://github.com/yimi528/RASPA-Skill/issues) for current status.

**First PR?** Try a [worked selectivity example](https://github.com/yimi528/RASPA-Skill/issues/1), [an isotherm plot](https://github.com/yimi528/RASPA-Skill/issues/2), [a client walkthrough](https://github.com/yimi528/RASPA-Skill/issues/3) or [a small container recipe](https://github.com/yimi528/RASPA-Skill/issues/9). Read [CONTRIBUTING.md](CONTRIBUTING.md) and leave a comment on the issue before starting.

## [Scientific input validation](https://github.com/yimi528/RASPA-Skill/milestone/1)

A reviewer should be able to trace a failed check back to an input field and an independent expectation.

| Issue | First useful result |
| --- | --- |
| [#4 · CIF uncertainties](https://github.com/yimi528/RASPA-Skill/issues/4) | A P1 cell with uncertainty notation and its nominal-value control give consistent replication counts. |
| [#5 · Geometry references](https://github.com/yimi528/RASPA-Skill/issues/5) | One independently sourced geometry catches both a distance error and a site-order error. |
| [#6 · Force-field differences](https://github.com/yimi528/RASPA-Skill/issues/6) | The diagnostic distinguishes formatting changes from changed parameters without weakening the digest check. |

## [Analysis and reporting](https://github.com/yimi528/RASPA-Skill/milestone/2)

A reader should see the units, conditions and reasons for uncertainty before interpreting a value.

| Issue | First useful result |
| --- | --- |
| [#1 · Mixture selectivity](https://github.com/yimi528/RASPA-Skill/issues/1) | A tested calculation handles a zero denominator and preserves review flags. |
| [#2 · Isotherms](https://github.com/yimi528/RASPA-Skill/issues/2) | A pressure-sorted plot shows reported errors and makes exclusions visible. |
| [#7 · HTML reporting](https://github.com/yimi528/RASPA-Skill/issues/7) | A self-contained, offline report summarizes a synthetic study safely. |
| [#8 · Monitoring dashboard](https://github.com/yimi528/RASPA-Skill/issues/8) | A local view separates workers from simulations and shows incomplete telemetry. |

## [Portable workflows](https://github.com/yimi528/RASPA-Skill/milestone/3)

A new client, engine or scheduler should have a reproducible offline check before anyone uses it with a real allocation.

| Issue | First useful result |
| --- | --- |
| [#3 · Another agent client](https://github.com/yimi528/RASPA-Skill/issues/3) | A tested walkthrough reaches the same toy audit as the CLI. |
| [#9 · Container recipe](https://github.com/yimi528/RASPA-Skill/issues/9) | A minimal image runs the synthetic audit without network access. |
| [#10 · RASPA2 compatibility](https://github.com/yimi528/RASPA-Skill/issues/10) | A versioned fixture makes the limits of a proposed parser explicit. |
| [#11 · PBS planning](https://github.com/yimi528/RASPA-Skill/issues/11) | A script generator respects worker limits without contacting a scheduler. |

For a different use case, [start a discussion](https://github.com/yimi528/RASPA-Skill/discussions/categories/ideas) with a synthetic example and the behavior you would expect.
