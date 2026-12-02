# SKES DataEngine 资料索引

这里维护叉车 `vehicleDataEngine` 的源码分析、Qt 接口、联调用例和现场排障记录。生产源码位于 SKES 源码仓库的 `skes-apps/skes-dataengine/`。本目录是资料的维护入口，源码树中的本地 `md/` 可从指定文档版本同步。联调前按文档开头的源码、固件或日期基线选择资料。

| 要做的事 | 从这里开始 |
| --- | --- |
| 了解架构和数据流 | [2026-11-25 源码核验总览](architecture/history/2026-11-25/00_总览.md) · [历史源码分析](architecture/vehicleDataEngine_源码分析.md) · [与 AEB2VCU 的对比](architecture/skes-aeb2vcu_vs_vehicleDataEngine_对比分析.md) |
| 对接 Qt 或查询字段 | [Qt 联调指南](interfaces/qt/Qt联调指南.md) · [接口总览](interfaces/vehicleDataEngine_接口说明.md) · [状态字段字典](interfaces/realtime_status_字段说明.md) · [JSONC 示例](interfaces/examples/realtime_status_注释示例.jsonc) |
| 查具体 Qt 功能 | [RFID 与保养](interfaces/qt/RFID刷卡历史与保养提示.md) · [转向与回中](interfaces/qt/转向与一键回中_UI对接.md) · [BCM](interfaces/qt/BCM参数页_UI对接.md) · [高度定址](interfaces/qt/高度定址功能对接文档.md) · [下电关 SoC](interfaces/qt/下电关SoC_UI对接.md) · [踏板、控制电压与 SIM](interfaces/qt/叉车UI补充对接_保养踏板控制电压SIM与PDO.md) · [驱动与泵设置](interfaces/qt/驱动与泵设置_PDO对接.md) |
| 在台架上验证 | [CAN 用例](validation/叉车CAN帧测试用例.md) · [PDO 用例及版本入口](validation/叉车PDO参数读写测试用例.md) |
| 查时间回拨或固件回归 | [时间和时区案例](troubleshooting/time-sync/time_sync_analysis.md) · [io_mng/MCU RTC 排查与验收](troubleshooting/time-sync/io_mng_mcu_rtc_sync_analysis.md) · [历史汇报原稿](troubleshooting/time-sync/时间异常问题总结.txt) · [烧录异常](troubleshooting/2026-06-19-烧录固件后vehicleDataEngine异常.md) |
| 追溯接口和实现变更 | [5 月 26 日亮度与掉电保持](changes/2026-05-26-亮度掉电保持与映射优化.md) · [5 月 29 日故障与温度实现](changes/2026-05-29-故障信息完善与转向温度.md) · [5 月 29 日 Qt 接口变更](changes/2026-05-29-Qt接口变更_故障信息与转向温度.md) · [6 月 3 日设置与 BMS](changes/2026-06-03-Qt接口变更_新增设置项与BMS数据修正.md) · [BCM 改动与定稿](changes/2026-06-05-BCM故障码分析与0x18FD0291改动记录.md) |
| 查通用协议、板卡或相邻模块 | [SKES 通信规范 v0.14 PDF](../SKES基于nanomsg的通信规范.pdf) · [SKES v0.14 入门解读](references/skes-protocol/SKES通信协议解读.md) · [SKES v0.14 完整解读](references/skes-protocol/SKES通信协议完整解读.md) · [RK3576 应用开发摘要](references/rk3576/2-2-Linux应用开发手册.md)与[原版 PDF](references/rk3576/2-2-Linux应用开发手册.pdf) · [RK3576 系统使用摘要](references/rk3576/3-1-Linux系统使用手册.md)与[原版 PDF](references/rk3576/3-1-Linux系统使用手册.pdf) · [AEB2VCU-GJ 报告](references/aeb2vcu/skes-aeb2vcu-gj_源码分析报告.md) |

新增接口先在接口文档写清字段、单位和版本，再更新对应示例或验证用例。带日期的变更记录保留当时的接口与证据，现场排障记录注明设备、固件基线和验证状态。
