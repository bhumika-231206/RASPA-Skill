# RASPA-Skill

[English](README.md) · [输入规范](references/study.md) · [Slurm 与任务恢复](references/execution.md) · [MIT 许可证](LICENSE)

RASPA-Skill 用于审计 RASPA3 吸附模拟参数、准备高通量计算和核查输出。Agent 将研究需求整理成可复核的配置，Python 脚本负责校验、执行和记录。

**当前是早期原型。** 已在本地用 RASPA 3.0.18 和合成数据完成试算，检查了 Slurm 脚本语法，并用本地并发进程测试任务领取。尚未验证真实集群性能和实际材料的计算准确性。

## 无需超算的快速体验

审计、生成计划和离线测试只需 Python 3.9 以上版本和标准库。

```sh
git clone https://github.com/yimi528/RASPA-Skill.git raspa-skill
cd raspa-skill
python3 -B scripts/workflow.py audit examples/toy
python3 -B scripts/workflow.py plan examples/toy runs/demo --cpus 2 --job-slots 2 --minutes 10
python3 -B scripts/workflow.py status runs/demo
python3 -B -m unittest discover -s tests -v
```

预期得到一个合成结构、两个等待领取的任务。数组一次提交最多消耗三分之一核时。重复规划请使用新目录。示例力场和结构仅供测试，循环数很少，结果不能作为科研依据。

如需本地试算，请激活提供 `raspa3` 3.0.18 的环境，在完成上述规划后从仓库根目录运行下列命令。本地单进程依次处理两个任务，不受 Slurm 时限约束。

```sh
python3 -B runs/demo/scripts/workflow.py worker runs/demo
python3 -B runs/demo/scripts/workflow.py status runs/demo --recheck
RASPA_SMOKE=1 python3 -B -m unittest discover -s tests -v
```

## 在 Codex 中使用

将整个仓库放到 `~/.codex/skills/raspa-skill`，由 Codex 发现 [SKILL.md](SKILL.md)。其他兼容 Agent Skills 的工具也可加载此目录。请将真实研究数据和运行目录放在仓库之外。

> 使用 $raspa-skill 审计 ./study 下的研究配置，重点核查氮气键长以及两种计算的 CIF 电荷来源。选两个代表结构准备试跑，剩余 8 核、4 个作业名额，每个工作进程限时 30 分钟。仅生成计划，不提交。

## 能力与边界

- **输入审计**。用独立模型参考值核查位点间距，检查力场覆盖、电中性、占有率、进料组成和超胞垂直宽度。
- **计算规划**。每个结构按压力点生成 GCMC 任务，按指定气体生成零负载 Widom 任务。保留输入、脚本和 SHA-256 摘要。
- **任务执行**。支持本地串行和 Slurm 单核工作进程数组，按剩余核数和作业名额的较小值限制数组大小。可参考历史耗时优先运行长任务。失败重试保留原始记录。
- **结果复核**。核对实际位点电荷、分子几何、截断半径、温压、循环数、绝对吸附量、Henry 系数和超额化学势。遇到误差过大或前后分块差异较大的情况会标为 `review`。即使标为 `checked`，仍需独立判断收敛性。

当前支持带电 P1 结构、刚性气体、平移截断的 Lorentz–Berthelot 力场、Ewald 静电和单位逸度系数。请先确认这些假设适用，再依据[输入规范](references/study.md)配置模型。命令行暂不自动登录 SSH、提交作业、生成材料排名或训练模型。

项目受 [raspa2-calc](https://github.com/Arobotmaster/raspa2-calc) 启发，独立实现脚本。仓库不附带 RASPA3、第三方力场或研究数据。提交问题时请使用合成或经授权可公开的样例，移除个人路径、凭据、作业编号和未发表结果。
