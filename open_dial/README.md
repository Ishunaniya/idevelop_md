# open_dial 技术资料

本目录保存 EC200A 拨号实现、现场排障、固件交付和设备回归资料。使用涉及运行行为的说明前，先确认设备上的拨号版本、固件和对应的源码分支。

| 要做什么 | 从哪里开始 |
| --- | --- |
| 现场排障，采集拨号日志、AP logcat 或 CP Log | [排障手册](troubleshooting/README.md) |
| 查看拨号调用链、恢复策略或历史源码分析 | [拨号实现](design/README.md) |
| 查找 SIM 瞬断、CP Dump、Ping 超时或长时间离线记录 | [故障案例](cases/README.md) |
| 核对镜像来源、线刷/FOTA 交付物和验证状态 | [固件索引](firmware/README.md) |
| 准备设备回归 | [测试入口](test/README.md) |
| 查阅移远 SDK、硬件手册和 API | [原厂 PDF 与 Markdown 解读索引](ec200a_wd/README.md) |

拨号实现入口以源码仓库 `open_dial` 的 `PATCH_R02A04 @ 4435ee5`（`v1.28.15_patch`）为已核验示例。现场设备、其他分支和历史版本的行为以各自的源码及产物为准。
