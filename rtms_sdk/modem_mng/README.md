# modem_mng 资料索引

这里是 `idevelop_md` 仓库的 modem_mng 资料目录。RTMS SDK 的生产源码和构建入口位于独立源码仓库的 `apps/modem_mng/` 下。

| 要找的资料 | 入口 |
| --- | --- |
| 编译与调试交接 | [编译指南](docs/guides/BUILD_GUIDE.md) · [调试经验交接](docs/guides/HANDOVER_DEBUG_NOTES_MODEM.md) |
| 4G 联网架构与拨号机制 | [架构资料](docs/architecture/) · [4G 模组架构与拨号实现参考](docs/architecture/4G模组架构与拨号实现参考.md) · [拨号机制](docs/architecture/DIAL_MECHANISM.md) |
| 五个平台的生产源码走读 | [源码核验总览](docs/architecture/history/2026-12-01/00_总览.md) · [函数索引](docs/architecture/history/2026-12-01/12_源码函数索引.md) · [运行依赖对照](docs/architecture/history/2026-12-01/13_运行依赖对照.md) · [构建和验证](docs/architecture/history/2026-12-01/10_build_validation.md) |
| 板卡源码分析 | [i.MX6ULL](imx6ull/IMX6ULL_MODEM_MNG_源码分析.md) · [RK3506J](rk3506j/RK3506J_modem_mng_源码分析.md) |
| 专题分析与故障排查 | [代码与方案分析](docs/analysis/) · [故障排查](docs/troubleshooting/) · [历史会话](docs/sessions/) |
| EC200A / AG35 双卡单待 | [实现论证](docs/analysis/EC200A_AG35_双卡单待实现论证_方案.md) · [真机首测问答](docs/sessions/EC200A_AG35_双卡真机首测_问答记录_2026-06-26.md) |
| 远控及联网唤醒 | [远控资料](remote_control/) · [RK3506 休眠唤醒方案](docs/architecture/RK3506_拨号链路与休眠唤醒方案.md) |
| 提测、日志与版本记录 | [提测资料和自测代码](test/) · [EG25 样本日志](log/dial_20260630_000026.log) · [版本记录](docs/history/) |
| 设备网络诊断脚本 | [AG35](scripts/ag35_rtms_modem_network.sh) · [EC200A](scripts/ec200a_rtms_modem_network.sh) · [EC200A 网络监控](scripts/ec200a_rtms_net_watch.sh) · [EG25](scripts/eg25_rtms_modem_network.sh) |
| 厂商手册 | [AG35](references/ag35/) · [EG25](references/eg25/) · [EG912](references/eg912/) · [EC200A（open_dial 资料）](../../open_dial/ec200a_wd/README.md) |
