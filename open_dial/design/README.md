# 拨号实现与版本资料

核验来源为独立的 `open_dial` 源码仓库，分支 `PATCH_R02A04`，提交 `4435ee5aaea0fd47ea296abb0b9407b401e3529f`（`v1.28.15_patch`）。在源码仓库运行 `git show 4435ee5:dial.c` 可查看该提交的实现。

| 要核对的行为 | 该提交中的入口 |
| --- | --- |
| 设备启动、`ecm0` 就绪、写版本文件 | `main.c`，启动日志与 `/tmp/dial_version` 使用 `dial_ec200a_1.28.15_patch` |
| 初始化与运行期拨号 | `dial.c` 的 `dial_loop()`，结合 `apn/apn.c`、`sim/sim.c`、`nw/nw.c` |
| 数据呼叫回调和网络配置 | `data_call/data_call.c`，沿 PDP 回调核对接口、路由和 DNS |
| 分级恢复 | `dial.c`。策略开启且曾成功联网，才会进入 L1/L2/L3。L3 阈值为 30.5 分钟，执行设备重启。换电标志置位时每 30 秒检查一次，最多延后 5 分钟。 |
| 诊断采集开关 | `diag/diag.h`，此提交默认关闭同步 dmesg/logcat 快照和实时 logcat 采集 |

查询其他分支时，先看 [分支和恢复策略对照](../troubleshooting/HANDOVER_DEBUG_EXPERIENCE_EC200A.md#6-恢复策略要按版本和分支理解)。通用概念和多种联网实现见 [4G 模组架构与拨号实现参考](4G模组架构与拨号实现参考.md)。

## 历史资料

以下资料保留各自的分析范围和当时的源码行号。

| 基线 | 文档 |
| --- | --- |
| V1.26 | [源码概览](history/v1.26/open_dial_源码分析.md) · [问题分析与修复方案](history/v1.26/open_dial_问题分析与修复方案.md) |
| `6954a787` → `259b37b` | [2026-05-09 源码差异分析](history/2026-05-09/open_dial_源码对比分析_6954a787_to_HEAD.md) |
| V1.27.3 | [源码深度分析](history/v1.27.3/open_dial_源码分析_详细版.md) |
| V1.27.5 | [逐模块技术分析](history/v1.27.5/dial_analysis.md) |
| V1.27.6 | [完整技术参考](history/v1.27.6/open_dial_技术参考.md) · [增量测试用例](../test/TEST_v1.27.6.md) |
| V1.28.5 时期 | [2026-07-03 逐文件核对总览](history/2026-07-03/00_总览.md) · [历史修复清理工单](history/2026-07-03/14_修复清理工单.md) |
| V1.28.9 | [拨号流程和用于技术对接的 SDK 接口速查](history/v1.28.9/open_dial_拨号流程.md) |
