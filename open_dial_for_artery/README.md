# open_dial_for_artery

这里收录 Artery EG25 拨号项目的排障资料、版本交付记录和验证脚本。固件源码由独立的 `open_dial_for_artery` 仓库维护，Windows 日志分析工具由独立的 [idialLog 仓库](https://github.com/Ishunaniya/idialLog)维护。

| 需要做什么 | 入口 |
| --- | --- |
| 接手 EG25 拨号或排查现场问题 | [调试经验交接](docs/operations/HANDOVER_DEBUG_EXPERIENCE_EG25.md)、[EG25 现场诊断脚本](scripts/eg25_old_diag_network.sh) |
| 核对在机验证或历史交付 | [v1.29.09 在机验证清单](docs/operations/在机验证清单.md)、[v1.29.12 提测说明](docs/releases/CHANGELOG_v1.29.12.md) |
| 查拨号源码、状态机和 SIM/Roamlink 切换 | [源码分析索引](docs/analysis/README.md) |
| 回查具体现场故障 | [马来西亚设备注册与重连案例](docs/incidents/马来西亚设备注册与重连问题分析_2026-07-16.md) |
| 回放 dialLog 漏报和误判的历史案例 | [Artery 日志核验与复现](docs/analysis/diallog-artery/README.md) |
| 学习 OpenSpec 和 MattPocock Skills | [学习实验室](docs/ai-skills-learning-lab/README.md) |
| 查交付流程和交接模板 | [硬件交付管理流程（试行版）](docs/reference/硬件交付管理流程（试行版）.zip) |

固件仓库的 `md/` 里还有本地资料副本。正式资料更新提交到这里，现场需要时从这里取用。

## 重拨回归

从本目录调用脚本，将 `--source` 指向目标固件检出中的 `src/dial/dial.c`：

```sh
python3 tests/redial_regression.py --source /path/to/firmware/src/dial/dial.c
```

脚本使用宿主机 C 编译器和 SDK 桩执行拨号状态机用例。固件提交 `e4930fd` 的已核验结果为强制 SIM 第三次 TCP 失败重拨用例通过，`license_pending` 用例在重拨门控断言处失败。
