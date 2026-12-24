# RASPA-Skill

[English](README.md) · [输入规范](references/study.md) · [Slurm 与任务恢复](references/execution.md) · [SSH 监控](references/cluster.md) · [MIT 许可证](LICENSE) · [社区路线图](ROADMAP.md) · [讨论区](https://github.com/yimi528/RASPA-Skill/discussions)

RASPA-Skill 用于审计 RASPA3 吸附模拟参数、准备高通量计算和核查输出。Agent 将研究需求整理成可复核的配置，Python 脚本负责校验、执行和记录。

**验证范围**　已在本地用 RASPA 3.0.18 和合成数据完成试算，并在真实 Slurm 队列上验证了只读监控。提交和故障处理使用模拟调度器测试。尚未评测集群吞吐量和真实材料预测的准确性。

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

当前支持带电 P1 结构、刚性气体、平移截断的 Lorentz–Berthelot 力场、Ewald 静电和单位逸度系数。请先确认这些假设适用，再依据[输入规范](references/study.md)配置模型。

## 通过 SSH 监控 Slurm 作业

[SSH 指南](references/cluster.md)提供两种配置示例，分别用于原生工作进程池，以及另设 GCMC 和 Widom 试跑数组的工作进程池。请先配置可信的 SSH 别名，将对应的 JSON 示例保存到仓库外的私有目录，再替换示例中的数组编号和路径。下列命令假设环境变量 `$PRIVATE_DIR` 指向该目录，SSH 别名为 `my-cluster`。

```sh
python3 -B scripts/cluster.py --host my-cluster monitor "$PRIVATE_DIR/batch.json" --save "$PRIVATE_DIR/first.snapshot.json"
python3 -B scripts/cluster.py --host my-cluster monitor "$PRIVATE_DIR/batch.json" --previous "$PRIVATE_DIR/first.snapshot.json" --save "$PRIVATE_DIR/next.snapshot.json" --count 3 --interval 600
```

第一条命令保存一次快照。第二条命令对照前一次快照继续检查，最多采集三次，间隔十分钟。监控器核对任务领取记录和 Slurm 状态，限量抽读输出文件末尾，不会提交、取消或重试作业。若保存快照后返回退出码 2，请查看告警或缺失的调度信息。

| 状态 | 核查重点 |
| --- | --- |
| `pending` | 尚未领取的任务可以在池内排队，不一定有独立的 Slurm 作业号。 |
| `unconfirmed` | 调度信息不足，先查清作业状态，避免重复计算。 |
| `interrupted` | 调度记录显示作业已终止，但任务缺少最终结果。请检查退出码和日志。 |
| `review` | 使用结果前应复核统计误差、分块漂移和一致性检查。 |

### 提交预检与独立重复计算

对于**尚未使用的新计划**，请先将副本放到集群共享存储，按[提交指南](references/cluster.md#submit-a-new-native-plan)操作。独立入口 `scripts/submit.py` 默认只做预检。实际提交需要提供完整的清单哈希，脚本会创建锁，防止通过该命令重复提交。

对两次输入完全相同、已完成的原生计算，可用匹配的脚本版本[比较独立重复计算](references/execution.md#compare-independent-runs)。

```sh
python3 -B scripts/replicas.py "$PRIVATE_DIR/run-a" "$PRIVATE_DIR/run-b"
```

工具会标记重复的随机种子、引擎二进制文件差异、单次计算中的告警及互不重叠的误差范围。对 Widom 结果，核验器按等长分块平均插入权重，并检查以 K 和 kJ/mol 表示的超额化学势是否一致。通过这些检查后，仍需独立判断科学收敛性。

## 参与社区

欢迎阅读[中文招募](community/INVITATION.zh-CN.md)，或直接挑选[适合首次贡献的任务](https://github.com/yimi528/RASPA-Skill/labels/good%20first%20issue)。示例审计和离线测试无需超算账号。开始前请先在对应 Issue 下留言，并阅读[贡献指南](CONTRIBUTING.md)和[社区行为规范](CODE_OF_CONDUCT.md)。

如果在研究中使用了本软件，请参考 [CITATION.cff](CITATION.cff)，记录使用的提交或版本，并单独引用模拟引擎和科学模型。

## 安全分享结果

请将连接配置、账号、真实路径、作业编号、快照和未发表结果保存在仓库外。仅含元数据的快照也可能暴露任务信息。提交问题或合并请求时，请使用合成或明确获准公开的示例。

项目受 [raspa2-calc](https://github.com/Arobotmaster/raspa2-calc) 启发，独立实现脚本。仓库不附带 RASPA3、第三方力场或研究数据。
