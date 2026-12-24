# Help make adsorption simulations easier to check

A simulation can finish successfully with the wrong geometry or charge settings. RASPA-Skill checks what went into a RASPA3 study and what the engine reported. We are looking for contributors who can make those checks easier to reproduce and the results easier to interpret.

You can start without a cluster. In a checkout of [RASPA-Skill](https://github.com/yimi528/RASPA-Skill), run `python3 -B scripts/workflow.py audit examples/toy`. You should see one synthetic structure and two tasks. No simulation is submitted.

**What would you like to build?**

- If you work with adsorption data, [turn two loadings into a tested mixture selectivity](https://github.com/yimi528/RASPA-Skill/issues/1). Explain what happens when the denominator is zero.
- If you like visualization, [plot a pressure series](https://github.com/yimi528/RASPA-Skill/issues/2) and make the uncertain points easy to find.
- If you use another agent client, [write a short walkthrough](https://github.com/yimi528/RASPA-Skill/issues/3) showing how to reproduce the audit.
- If you work on reproducible environments, [package the offline audit in a container](https://github.com/yimi528/RASPA-Skill/issues/9).

[Browse the roadmap](../ROADMAP.md) and comment on one issue with the change you want to try and a test you would run. A small example or a careful review is welcome. Please use synthetic or explicitly redistributable inputs and keep cluster details and unpublished results private.

[Contribution guide](../CONTRIBUTING.md) · [Ask a question](https://github.com/yimi528/RASPA-Skill/discussions/categories/q-a) · [中文招募](INVITATION.zh-CN.md)
