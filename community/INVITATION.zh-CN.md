# 一起让吸附模拟更容易核查

分子几何或电荷设置出错，模拟也可能正常结束。[RASPA-Skill](https://github.com/yimi528/RASPA-Skill) 想帮研究者把输入条件和 RASPA3 实际输出逐项对上。我们邀请做过吸附计算、数据分析、可视化和软件工程的朋友，一起改进这些检查和结果展示。

没有超算账号也可以参与。在仓库根目录运行 `python3 -B scripts/workflow.py audit examples/toy`，就能看到一个合成结构对应的两项计算。这个命令只做审计，不会提交作业。

**可以先挑一个小问题。**

- 熟悉吸附数据？[用两种气体的吸附量计算选择性](https://github.com/yimi528/RASPA-Skill/issues/1)，补一个分母为零的测试。
- 喜欢画图？[画一条带误差棒的等温线](https://github.com/yimi528/RASPA-Skill/issues/2)，让读者能识别需要复核的数据点。
- 在用其他 Agent 工具？[写一份经过实测的接入教程](https://github.com/yimi528/RASPA-Skill/issues/3)，让别人也能复现示例审计。
- 熟悉容器？[给离线审计做一个最小镜像](https://github.com/yimi528/RASPA-Skill/issues/9)，验证断网后也能运行。

欢迎查看[社区路线图](../ROADMAP.md)，在感兴趣的 Issue 下留言，简单说说想改什么、打算怎么验证。一个能复现问题的最小示例，一条指出单位或假设错误的评审意见，都能帮助项目。请只使用合成或明确允许再分发的输入，保留真实集群信息和未发表数据的私密性。

[贡献指南](../CONTRIBUTING.md) · [提问区](https://github.com/yimi528/RASPA-Skill/discussions/categories/q-a) · [English](INVITATION.md)
