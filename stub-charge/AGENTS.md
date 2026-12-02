# stub-charge 项目说明

## 工作目录与分析基线

- 源码仓库在 `/home/tronlong/lyp/code/stub-charge`。当前目录 `/home/tronlong/lyp/perCode/idevelop_md/stub-charge` 用于维护分析文档。查看源码状态时使用 `git -C /home/tronlong/lyp/code/stub-charge status --short --branch`。
- 项目归属为国内新 C 港机集卡功能仓库。本文对应 `master` 的 `d832e4e22d7d87b0c04de363c7ba6cc275d47485`。后续分析先核对源码分支、提交、工作树和现场实际点表。
- 涉及业务链路、协议、时序、构建或故障归因时，查阅 [stub-charge_源码全面分析.md](stub-charge_源码全面分析.md) 中对应章节。文档含调用点、端口、点表统计、已验证行为和现场证据需求。
- 查同事交接和 SDK 集成线索时，先看分析文档第一节的[交接说明核对](stub-charge_源码全面分析.md#交接说明核对)，再参照[交接原稿](交接文档/新C港机集卡功能与交接说明.md)。

## 入口与源码定位

| 任务 | 先查这里 |
| --- | --- |
| 启动、定时任务、消息缓存、线程退出 | `stub-charge.c`、`stub-charge.h` |
| SCP 命令、设备参数请求、整车编码、响应 | `app/stub-core/stub-handler/`、`app/stub-core/stub-cmd/`、`app/config/` |
| 充电命令打包、BAM、CAN 回执与主动取消 | `app/stub-core/stub-cmd/stub-cmd-internal.c`、`app/j1939-app/`、`app/nn-recv/`、`app/report/report.c` |
| 车辆授时、充电桩状态帧 | `app/output/`。桩状态来源在 `app/stub-core/stub-cmd/stub-cmd.c` |
| 工况点表、缩放、上报周期 | 根目录 `Pointsheet_info1.json`、`app/scp/` |
| GPS、VIN、CSQ、MCU、T-Box 本机接口 | `src/nn-sock/`、`app/nn-recv/`、`app/nn-send/`、`app/report/` |
| SCP 心跳、默认端点联网状态、版本 | `app/stub-core/stub-heartbeat/`、`stub-network-metric/`、`stub-version/`、`app/version/` |
| 构建、安装、运行配置 | `CMakeLists.txt`、`stub.ini`、`app_info.ini`、`app/config/config.h`。交叉编译参数见分析文档第八节 |

## 分析与维护

1. **跟实际调用。** 从 `main`、接收回调或定时任务追到最终发布句柄、CAN 出口或文件写入。SCP 命令订阅连接本机 11216，常规工况、位置、事件和命令回执经 11215 发送。11225 的原始 CAN 上报函数有实现，其正常接收路径中的调用已注释。端口方向以句柄和调用为准。
2. **核对充电关联。** `j1939_req` 只有一个待处理槽位，新命令覆盖旧请求。核对 `msg_id`、`cmd_id`、PGN、车端回执和清槽顺序。车端主动取消经独立事件上报，平台下发取消预约属于 BAM 命令。桩状态经独立 CAN 单帧定时发送。
3. **核对 CAN 与点表。** 从进程工作目录定位 `Pointsheet_info1.json`，比对 `mver/sver/pver`、帧 ID、通道、位偏移、量纲和上报条件。根点表版本为 `EV.1.6`。分析新点表时检查 `pointsheet_parse` 的 `slot` 取值写法及 `data_rule_set` 的子规则执行方式。涉及归档时先核对实际使用的 JSON。分析文档第 6.4 节列出同包工作表与 JSON 的差异。
4. **区分业务状态。** `vehicle_code` 来自平台参数写盘，`EV_VIN` 来自车端 CAN 拼包。SCP 心跳和默认端点联网状态各有来源。MCU 校时受默认端点联网状态门控，CAN 授时独立调度。
5. **保留验证条件。** 对行为结论记录文件与函数、输入和触发条件、可观测结果及验证方式。协议修改对照 SDK 实现和车端接口，记录目标工具链与依赖架构。分析文档第十一节列出静态核对、离线业务探针和 AArch64 构建安装证据，目标板与平台交互需现场证据。

## 现场定位

- 先确认进程可执行文件、工作目录、日志 `/tmp/stub-charge.log`、版本文件 `/tmp/stub-charge.ver` 与 `/tmp/pointsheet.ver`，再核对对应部署件。
- 查整车编码时核对平台命令及响应、进程文件权限和落盘内容。交叉构建路径为 `/opt/vehicle_code`，定义了 `x86_64` 宏的构建使用 `/tmp/vehicle_code`。
- 查工况或充电故障时，按分析文档第十节把本机 SCP、T-Box nanomsg、CAN 和平台侧证据对在同一时间窗口。以实际回执和报文确认到达层级。
