# SKES DataEngine 工作区指南

## 工作区与源码基线

- 当前工作区 `/home/tronlong/lyp/perCode/idevelop_md/skes/skes-dataengine` 维护源码分析、接口约定、联调用例和现场记录。从 [README.md](README.md) 进入各专题。
- 生产应用目录 `/home/tronlong/lyp/code/skes/skes-apps/skes-dataengine`。其 Git 根目录为 `/home/tronlong/lyp/code/skes`。本指南的源码路径默认相对应用目录，标有「SKES 根」的路径相对 Git 根目录，文档链接相对当前资料工作区。
- 核对基线为 SKES `main_ui@73661c32b426d0c208a17a31f61a04559deb06c7`，应用目录最后一次提交为 `abea969`。SKES 根 `CMakeLists.txt` 在该基线定义 `PKG_VERSION=0.1.0.3.alpha53`。核对日期为 2026-11-25。
- 本机工具链入口核对：`/home/tronlong/lyp/code/install_toolchain.sh` 的 `skes()`，核对日期为 2026-12-01。该脚本位于 SKES Git 根之外，入口行为需结合脚本版本和本机 `build/` 缓存复核。
- 处理新任务时，在源码侧确认当前提交、应用目录的工作树状态以及任务涉及的构建选项和 profile。现场问题另记录设备、固件版本、接线、日志时间和复现结果。文档的版本标签说明其适用范围，运行行为以目标版本的调用链、配置和对应验证为据。例如，历史架构分析仍描述 JSON 掉电写入，当前存储实现见 `core/persistent_state_store.cc`。
- 应用 `.gitignore` 忽略源码目录内的本地 `md/`，资料维护入口是当前工作区。应用 `Makefile` 属于当前机器的本地构建入口，由 SKES 根忽略规则排除。全新检出从根 CMake、CI 和对应 SDK 文档进入。

```bash
SKES_SRC=/home/tronlong/lyp/code/skes
git -C "$SKES_SRC" rev-parse --show-toplevel HEAD
git -C "$SKES_SRC" status --short -- skes-apps/skes-dataengine
git -C "$SKES_SRC" log -1 --oneline -- skes-apps/skes-dataengine
```

## 程序入口与生命周期

`vehicleDataEngine` 是 Linux C++17 进程。它从 CAN、可选 Modbus、SKES 消息、GPS、网络及 MCU 服务采集状态，在内存里维护车辆状态树，并通过 SKES relay 对接叉车 Qt。Qt 请求可转成参数读写、CAN 帧、仪表设置或 `io_mng` 消息。装配与退出入口在 `main.cc`，对端 Qt 源码从 SKES 根 `skes-ui/skes-main_fork-lift/sep-main-ui.cpp`、`skes-ui/skes-main_fork-lift/VehicleController.cpp` 和同名头文件进入。

1. `sep.ini` 将应用注册为 SEP，启动入口为 `run.sh`。脚本切到自身目录再 `exec` 主程序。`main()` 以首个位置参数作为 profile 路径，叉车默认 `profiles/forklift/vehicle_profile.json`。profile 内相对路径随进程工作目录解析。
2. `main()` 根据 `realtime_schema` 初始化 `/tmp/realtime_status.json`，构造 `RealtimeStatusManager` 并恢复掉电状态，清零初始平台连接字段。按 profile 装配可选 Modbus、CAN 命令服务、车型协议处理器和显示桥。CMake 的 `VEHICLE_FORKLIFT` 默认开启，当前两工厂分别注册 `forklift_vcu_v1` 和 `skes_v1`。车型和桥接的生命周期契约见 `interfaces/i_can_protocol_handler.h` 与 `interfaces/i_display_bridge.h`。
3. CAN 回调在接收线程启动前注册。Qt、CAN 命令、PDO 状态机、可选 Modbus watcher 和定时器由 libev 主循环驱动。CAN、`NanoSubscriber`、GPS、网络探测、4G 查询、SDK 平台指标及 MCU 查询包含各自的后台工作。`SIGINT`、`SIGTERM` 让主循环退出，`stop_all` 回收线程和 watcher。CAN 先停止并 join，再注销回调和停止车型处理器。
4. 启动故障按 `main.cc` 的分支判断。必需的状态存储、车型桥接或 CAN 接收初始化失败会退出。GPS、4G、网络探测、SDK 平台指标及 MCU 状态查询允许相应能力降级，SDK 指标客户端还会在后台重连。nanomsg `connect` 成功说明本地端点初始化完成，对端数据是否到达另查消息或日志。

## 模块与定位入口

| 任务 | 源码入口与核对点 |
| --- | --- |
| CAN 接收、通道与重帧 | `can/can_receiver.h` 定义 nanomsg `can_frame_t`，`can/can_receiver.cc` 建立订阅、按完整结构体取帧并校验 DLC。`can/can_frame_deduplicator.h` 限制相同帧进入状态解析的频率，首帧、内容变化和周期保活仍解析，PDO 与 RFID 帧豁免。车型回调始终逐帧执行。`can_urls` 缺省用两路，显式配置上限 8 路。去重缺省关闭，叉车 profile 配置 100 ms，启动接受 0–1000 ms。按源码零基通道号、接口文档和台架接线核对通道。 |
| CAN 信号、故障与状态计算 | 从 `core/realtime_status_manager.cc` 的 `UpdateRealtimeStatusByCan()` 跟踪。这里既有叉车 VCU、BMS、BCM、控制器、RFID 等专用分支，也有 JSON 通用映射。排查时同时核对帧类型与 ID、通道、DLC、字节序、位域、缩放及状态失效策略，再跟到 Qt 属性投影。CAN 启动路径使用 `profiles/forklift/can_config.json` 对应的文件加载器。`core/config_loader.cc` 另有 CAN 数据库加载器。 |
| PDO 参数 | `can/can_handler_factory.cc` 将匹配 ID 和长度的 `0x222` 交给 `VcuPdoManager`。`vehicles/forklift/vcu_pdo_manager.cc` 的 `kPdoParamTable` 定义地址 1–70、Qt 属性及缓存路径，交互读写与后台读由状态机串行处理。CAN 接收线程经应答门控和 `ev_async` 将匹配结果交回主循环。上电批量读调用在工厂初始化里被注释，页面及单项行为从桥接器和 `QueueRead`、`QueueWrite`、`TriggerBatchBgRead` 核对。 |
| Qt 消息、字段与仪表设置 | `vehicles/forklift/skes_qt_bridge.cc` 的 `OnQtCmd()`、`HandleAuth()`、`HandleCmdControl()`、`HandleQuery()`、`BuildAndPublishStatus()`。检查请求和应答关联、值的类型与单位、字段路径、对端处理、设备副作用及失败回执。`can/display_bridge_factory.cc` 将 profile 的 relay 和推送时序参数传入桥接器。 |
| CAN 下发与帧调度 | `vehicles/forklift/can_command_server.cc` 接收 nanomsg JSON 命令，也给应用内部提供发送接口。`vehicles/forklift/can_tx_frame_manager.cc` 管理周期帧、持续位和脉冲位。周期帧由桥接器注册，包含 100 ms 的 `0x31C` 和 500 ms 的 `0x31D`；`0x4D1` 有触发式发送路径。映射和操作语义以桥接器代码与配套接口资料为准。 |
| Modbus | `core/subscriber.h`、`core/subscriber.cc`、`core/modbus_frame.h`、`core/data_parser.cc`、`core/config_loader.cc`，以及 `RealtimeStatusManager::UpdateRealtimeStatus()`。叉车 profile 默认 `modbus_enabled: false`。显式开启时配置先查 JSON、后查 SQLite 的 `sensor_config` 表，最多 4 个订阅通道，须有有效生产映射。当前 `profiles/forklift/modbus_config.json` 为空数组，`profiles/forklift/sensor_config.db` 查无业务表。`profiles/forklift/config.json` 是示例。 |
| SKES relay 状态、告警与 GPS | `core/nano_subscriber.cc` 订阅 relay 及告警，交给 `RealtimeStatusManager::UpdateRealtimeStatusFromNanomsg()`。`main.cc` 的 `LocationReceiverLoop()`、`ParseLocationMessage()` 处理单独 GPS 订阅和失效，位置数据写入状态树前经过类型和数值检查。 |
| 4G、平台连接与网络可达性 | `core/network_status_query.cc` 查询 modem 状态并计算 `chache.system.networkSignal`，桥接器将这个信号值推给 Qt。`core/stub_network_metric_client.cc` 独立维护 `chache.system.platform_connection`，包含快照请求、订阅、超时失效和重连。`main.cc` 中的 TCP 连通性探测由状态更新路径反映到 `statusIcons.networkSignal`。排查 UI 图标时同时查两个推送属性及 Qt 对端绑定。 |
| MCU、设时及电源 | `core/mcu_status_query.cc` 查询 MCU 控制电压，由 mV 换算后写入 `chache.bmsData.controlVoltage`。`vehicles/forklift/skes_qt_bridge.cc` 连接 `io_mng` 命令、回执、事件总线，处理设时、时区、NTP、下电和背光。时间问题核对 Linux 系统时钟、显示时区、NTP、MCU RTC 和开机回灌的各自证据。 |
| 实时状态查询服务 | `core/status_request_server.cc` 实现可绑定 URL 的 nanomsg REP 服务并参加编译。当前 `main()` 未调用 `status_request_server::Start()`，Qt 主动查询由 `SkesQtBridge::HandleQuery()` 处理。 |
| 配置、依赖和辅助文件 | 发布配置在 `profiles/forklift/`。`third_party/` 带 nanomsg 和 nlohmann JSON 头文件，链接库来自构建环境。`core/alarm_models.h`、`core/log_utils.h`、`core/payload_printer.h`、`core/atomic_file_utils.h` 分别提供告警模型、日志、载荷打印、文件替换辅助，使用前检查调用点。 |

### 头文件中的接口与数据结构

| 需要查的契约 | 声明入口 |
| --- | --- |
| 车型选择、接收与显示桥 | 工厂入口在 `can/can_handler_factory.h`、`can/display_bridge_factory.h`，实现生命周期和调用线程约定见 `interfaces/i_can_protocol_handler.h`、`interfaces/i_display_bridge.h`，输入帧和回调载荷生命周期见 `can/can_receiver.h`。 |
| 状态、配置与 Modbus | `core/realtime_status_manager.h` 定义状态更新、快照、GPS `LocationData` 和传感器时效；`core/config_loader.h` 定义 `SensorMapping`、`CanDataMapping` 与加载器；`core/data_parser.h`、`core/modbus_frame.h`、`core/subscriber.h` 定义解析及消费入口。 |
| 订阅、网络和状态查询 | 订阅器、蜂窝状态、MCU 查询、SDK 指标及可选 REP 服务的接口分别在 `core/nano_subscriber.h`、`core/network_status_query.h`、`core/mcu_status_query.h`、`core/stub_network_metric_client.h`、`core/status_request_server.h`。REP 可接受整树、键集、前缀和单点查询，启用情况仍以启动调用点为据。 |
| 掉电存储 | `core/persistent_state_store.h` 定义 `Load()`、`Save()`、错误返回与初始化约定。上层读改写的串行化必须核对实际调用点和共享锁。 |
| 叉车输出与 PDO | `vehicles/forklift/can_command_server.h` 定义下发帧及发送接口，`vehicles/forklift/can_tx_frame_manager.h` 定义周期与脉冲接口，`vehicles/forklift/skes_qt_bridge.h` 定义桥接器生命周期，`vehicles/forklift/vcu_pdo_manager.h` 定义参数描述、队列入口和完成回调。 |

### CAN 信号索引

下表使用源码零基通道编号和业务解析时使用的 ID。接收器传给车型回调的是原始 ID，`UpdateRealtimeStatusByCan()` 则在解析前清掉最高位。比较抓包、测试输入和下发帧时核对各自的 ID 表示、标准/扩展位及 DLC。

| 从哪类信号查起 | 本基线的源码入口 |
| --- | --- |
| 整车主界面与故障 | CAN0 `0x31A` 主状态、驻车、称重和 UserERR/VCUERR，`0x31B` 行车方向、轮向和转向模式反馈，`0x585` 货叉倾角。历史 CAN1 `0x32D`、`0x32E` 的故障分支处于注释中，当前故障从 `0x31A` 跟踪。 |
| BCM、电池与电源 | CAN0 `0x18FD0291` 保险盒、钥匙、大灯与 BCM 故障，`0x0CFF7C03`、`0x0CFF7D03`、`0x0CFF7F03`、`0x0CFF8003` 为 BMS 主状态、单体、绝缘及故障，`0x18FE7C03` 为 VCU 电源指令。BMS 和 BCM 故障分别从 `UpdateBmsFaults()`、`UpdateBcmFaults()` 跟到 `RebuildFaultList()`。 |
| 驱动、转向、油泵 | CAN0 `0x0CFF0008`、`0x0CFF0009` 为驱动、油泵电机状态，`0x359`、`0x360` 为转向电机，`0x0CFF0108`、`0x0CFF0109`、`0x0CFF030A` 含电机温度，`0x0CFF08EF`、`0x0CFF09EF` 为电机目标速度，`0x18FF6E17` 为承载轮 PWM。故障和版本的分支从 `0x0CFF0208`、`0x0CFF0209`、`0x0CFF0308`、`0x0CFF0309`、`0x0CFF030A`、`0x0CFF8203` 查起。 |
| IO、车架号和身份 | CAN1 `0x32A`–`0x32C` 为 IO，`0x33A` 为 VCU 软件版本，`0x33B`–`0x33D` 参与 VIN 拼接，`0x4D1` 为 RFID 状态和解锁事件。接收限频的例外按通道匹配，CAN0 `0x222`、CAN1 `0x4D1` 和 `0x4D2`。保留逐帧事件语义。 |
| 兼容解析 | `UpdateRealtimeStatusByCan()` 仍有 BSD 和倒档分支，入口 ID 为 `0x18FF8906`、`0x1C1F383B`、`0x16D61B96`、`0x18A120EF`。函数末尾按通用映射提取位段和换算物理量，并尝试更新对应状态项。 |

`profiles/forklift/can_config.json` 在该基线只有通用 `can_rpm` 映射。叉车业务帧的大部分解析在 `UpdateRealtimeStatusByCan()` 的代码分支。调整通用映射时从 `CanConfigFileLoader::LoadConfigs()` 查配置校验，再从状态管理器的位移运算确认 `byte_order` 与真实报文的关系。更换配置后核对启动握手能加载至少一项有效映射。

### Profile 配置读取点

| 配置项 | 谁读取及如何生效 |
| --- | --- |
| `_comment`、`vehicle_type`、`vehicle_name`、`can_protocol`、`display_bridge` | `vehicle_name` 用于启动日志，两个工厂按后两项选择已编译实现。当前装配路径由工厂键控制，profile 中的注释和车型标记供阅读。 |
| `realtime_schema`、`can_config`、`can_urls`、`can_same_frame_dedup_interval_ms` | `main.cc` 初始化状态模板、注入 CAN 文件和接收选项。当前 profile 省略 `can_urls`，由接收器提供默认两路。 |
| `modbus_enabled`、`modbus_config`、`sensor_db`、`modbus_urls` | `main.cc` 在 Modbus 开启时加载映射并注册通道。`persistent_file` 是 profile 里保留的旧字段，当前掉电存储路径见下文。 |
| `skes_pub_url`、`skes_sub_url`、`skes_publish_interval_sec`、`skes_full_sync_interval_sec`、`skes_nano_sub` | 前四项由显示桥工厂读取，`skes_nano_sub` 由 `main.cc` 传给普通状态订阅器。`skes_sub_url` 和 `skes_nano_sub` 默认同端口，各有独立订阅及处理路径。 |
| `can_cmd_url`、`can0_pub_url`、`can1_pub_url`、`stub_network_request_url`、`stub_network_status_url` | `main.cc` 分别配置 CAN 命令服务和 SDK 指标客户端。 |
| `gps_sub_url`、`alarm_sub_url`、`network_query_port`、`network_query_interval` | `main.cc` 配置 GPS 与告警订阅和 4G 查询。MCU、`io_mng` 和工时 IPC 的固定端点查对应实现。 |

## 接口与状态约定

下表为当前 profile 或源码默认值。核对另一车型或固件时以实际 profile、编译宏和对端配置为准。

| 链路 | DataEngine 的方向与定位 |
| --- | --- |
| SKES relay / Qt | PUB 连 `127.0.0.1:19225`，SUB 连 `127.0.0.1:19226`。对端默认绑定方向见 SKES 根 `skes-core/skes-relay/skes-relay.c`。Qt 交互 topic `/skes/filter`，帧为 1 字节 topic 长度、topic、4 字节小端 JSON 长度、JSON。`action=request` 按 `auth`、`properties/cmd_control`、`properties/query` 分派。`properties/filter_table` 默认 0.5 秒检查变化，首次和默认每 5 秒发全量，发送失败后保留上次成功基线。 |
| CAN 输入、命令与输出 | 输入 SUB 默认连 `127.0.0.1:16002/16003`。命令 SUB 默认连 `127.0.0.1:27000`，输出 CAN0/CAN1 的 PUB 默认分别连 `127.0.0.1:26002/26003`。从 `can/can_receiver.h` 与 `vehicles/forklift/can_command_server.cc` 核对各方向的消息布局。 |
| GPS、告警及 Modbus | GPS SUB 连 `127.0.0.1:16005`，告警 SUB 连 `127.0.0.1:5555` 并配置 `alarm` 前缀。Modbus 启用时各 SUB 连接 `modbus_urls`。 |
| modem、SDK 平台与 MCU | modem REQ 查询 `127.0.0.1:38001`，MCU REQ 查询 `127.0.0.1:38000`。SDK 指标 RAW PUB 请求连 `11215`，RAW SUB 状态连 `11216`，topic `/stub/network/metric`。其长度编码由 `core/stub_network_metric_client.cc` 定义。 |
| `io_mng` 与工时数据 | 桥接器向 `127.0.0.1:26008` 发布 `io_mng` 命令，从 `16008` 订阅命令回执、从 `48000` 订阅事件。工时与里程 PUSH 使用 `ipc:///tmp/skes-workmeter.ipc`，消息和发布策略见 `PublishWorkmeter()`。 |

### 需要跨模块核对的接口

- **Qt 请求、查询和推送**。请求与应答用 `msg_id` 关联。`cmd_control` 和 `query` 请求的属性列表在 `data.data`。在 `QueryOneProperty()` 中查查询返回的 `value`，在 `BuildAndPublishStatus()` 中查推送项的 `data`。例如 `pumpSettings.heightAddress1Height` 等定址高度由缓存的毫米换算为 Qt 侧的米，RFID 历史的部分对外接口以 JSON 字符串传输。在 SKES 根 `skes-ui/skes-main_fork-lift/VehicleController.cpp` 复核两种输入的处理。
- **Qt 周期状态的首包**。`BuildAndPublishStatus()` 等待 `HasReceivedCanFrame(0, 0x18FE7C03, 1)` 成立，下一次状态检查才尝试发送首份全量，从而避免将启动模板的 `vcuPowerCmd=0` 当作真实下电。这个条件作用在周期状态出口。排查能收到查询应答却一直没有周期状态时，先核对 CAN0 电源帧是否进入解析。
- **PDO 事务**。`vehicles/forklift/vcu_pdo_manager.cc` 用 `0x111` 发送请求、用 `0x222` 接收应答，状态机匹配命令与地址并控制超时。带驱动或泵参数的 Qt 查询返回当时的缓存值。后台批读只处理查询涉及的分区，状态机忙时跳过批读。修改参数写入时沿 `HandleCmdControl()`、`QueueWrite()` 和 PDO 回读路径检查 Qt 回执、最终缓存及后续推送。
- **工时与里程**。`AccumulateCountersLocked()` 是收帧和定时器共用的积分路径。里程依赖车速有效期，工时依赖计时状态及钥匙、BMS 信号的新鲜度。修改显示工时后仍需核对独立的 `cumulativeTotalWorkHours`。`Refresh0x31cFrame()` 和 `PublishWorkmeter()` 分别处理 CAN 工时帧和 IPC 发布。IPC 快照包含 `session`、`seq`、`work_hours`、`mileage`，数值变化时发布，稳定时按 10 秒周期补发。
- **RFID 与保养**。CAN1 `0x4D1` 工作状态从 0 到 1、无故障且卡号非全零时，状态管理器可建立解锁会话。有效会话开始和下电结算都触发即时保存。时长用单调时钟计量，历史保留最近 100 条，状态上报的 `sequence` 随接收帧递增。保养以独立累计工时计算，首次 300 h、以后每 1200 h，提示保持到 `ConfirmMaintenance()` 成功提交。超期确认后推进到累计工时之后的下一个固定节点。
- **平台连接**。`PlatformConnectionMonitor` 只用默认 forwarder 端点的状态判断平台连接。MQTT 状态确认在线，底层 TCP 断开或重连会清除在线状态，目标指标超过 3 分钟未刷新后失效。检查 modem 信号格及平台连接图标时分别追踪两个状态源和配套 Qt 绑定。
- **设时与下电**。`SkesQtBridge::Init()` 恢复设置，`LoadPersistent()` 会尝试恢复时区、NTP 模式和背光。手动设时追踪 `TryApplySystemTime()`、系统 `clock_settime()` 与 `SendTimeSetToMcu()`。下电追踪 `UpdateRealtimeStatusByCan()` 的 VCU 电源分支、`SendShutSocToMcu()`、`OnIomngCmdReply()` 与 `OnIomngEvent()`。端点就绪、消息已发、MCU 回执和最终设备状态分别取证。

### 状态文件与掉电数据

- `profiles/forklift/realtime_status.json` 是启动模板，顶层名称为 `statusIcons`、`settings`、`chache`。`chache` 是现有接口拼写。`/tmp/realtime_status.json` 承载启动副本，运行状态由 `RealtimeStatusManager` 在内存里维护，`GetRealtimeStatus()` 返回受锁保护的快照。查 Qt 字段时继续跟到桥接层，树路径、对外属性名和数据类型可能不同。`/tmp/SensorStatus` 是传感器在线状态文件，`CheckSensorTimeout()` 每 5 秒用单调时钟检查 30 秒超时，并原子替换文件。
- `core/persistent_state_store.cc` 的默认掉电库是 `/data/forklift_persistent.db`，SQLite 表 `persistent_state` 保存单条 JSON 对象。旧路径 `/data/forklift_persistent.json` 用于首次迁移。迁移提交并回读成功后清理旧文件，已有库与旧文件冲突时报错并保留旧文件。profile 仍含 `persistent_file`，当前存储实例使用 `PERSISTENT_DB_FILE`、`PERSISTENT_DATA_FILE` 的编译期路径。
- `RealtimeStatusManager` 与 `SkesQtBridge` 通过 `g_persist_file_mutex` 协调共享状态的读、合并、写。状态管理器负责里程、可校正显示工时、累计工时、RFID 和保养，桥接器负责仪表设置。涉及两把锁时沿用状态锁先于持久化锁的顺序。`SetupDateTimeMileageTimer()` 每秒更新时间与累计量，自动保存首次在 5 秒触发，随后每 60 秒触发。即时保存和回包条件查对应命令及 CAN 分支。排查存储故障时分别查看启动恢复、运行时保存和命令应答，保留数据库和迁移源的现场副本。

## 构建、测试与部署

正式入口为 SKES 根 `CMakeLists.txt`，经 `skes-apps/CMakeLists.txt` 加入本应用。它先引入 `skes-3rd-party`，应用要求 `libev-git` 4.33、`nanomsg-git` 1.1.5、`sqlite-git` 3.39.4、`libuuid-git` 1.0.3 和 `openssl-git` 1.1.1 的 CMake 包。版本由根 `PKG_VERSION` 注入 `METER_SOFT_VERSION`，前缀 `V` 用于仪表版本。SKES 根 `.gitlab-ci.yml` 给出主机配置、串行构建、CTest 和打包入口。初次构建沿用 CI 的 `-j1`，CI 注释记录了第三方依赖构建顺序问题。构建前检查缓存中的编译器、依赖来源和目标架构。

主机 CMake 示例，使用已准备好 SKES 构建依赖的可写源码检出和隔离的测试机或容器。根 CMake 配置会执行 `make-version.sh`。`dataengine_*` 有场景会调用生产桥接初始化，CAN 发送与 `clock_settime` 在测试中被拦截，时区、NTP 和背光仍有生产调用路径。运行该组前核对运行环境的设备资源与系统权限。

```bash
cd /home/tronlong/lyp/code/skes
cmake -S . -B build/dataengine-host -DBUILD_TESTING=ON
cmake --build build/dataengine-host -j1
ctest --test-dir build/dataengine-host -N -R '^(dataengine_|persistent_state_|stub_network_metric_)'
ctest --test-dir build/dataengine-host --output-on-failure -R '^(dataengine_|persistent_state_|stub_network_metric_)'
./build/dataengine-host/skes-apps/skes-dataengine/can_dedup_unit_test
```

RK3576 交叉构建从 SKES 根 `cmake/README.md` 与 `cmake/toolchain_aarch64.cmake` 进入。当前源码侧 `build/CMakeCache.txt` 记录的是 aarch64，测试二进制先用 `file` 确认架构。交叉产物应在兼容目标环境执行。应用目录的本地 `Makefile` 另有快捷入口，指定 RK3576 Buildroot sysroot，默认在应用目录生成产物。`make help` 可列目标，`make -n -B vehicleDataEngine` 可查看命令和注入版本。仅交叉编译主程序时，可用 `make TARGET="$check_dir/vehicleDataEngine" "$check_dir/vehicleDataEngine"` 将产物输出至已创建的临时目录。

```bash
cd /home/tronlong/lyp/code/skes
. /home/tronlong/RK3576/rk3576_linux6.1_release/buildroot/output/rockchip_rk3576/host/environment-setup
cmake -S . -B build/dataengine-rk3576 -DCMAKE_TOOLCHAIN_FILE="$PWD/cmake/toolchain_aarch64.cmake"
cmake --build build/dataengine-rk3576 -j1
```

### 本机 `install_toolchain.sh` 的 SKES 入口

`source /home/tronlong/lyp/code/install_toolchain.sh skes` 会在当前 shell 中切到 SKES 根，加载 RK3576 Buildroot 的 `environment-setup`，将 `~/bin_override` 放到 `PATH` 前面，再进入 `build/`。环境变量和工作目录会保留在调用 shell 中。该入口不会清理构建缓存、运行 CMake 配置或编译；函数里的配置和构建命令都是注释。当前本机 `build/CMakeCache.txt` 记录 `cmake/toolchain_aarch64.cmake`、`BUILD_TESTING=ON` 和 `VEHICLE_FORKLIFT=ON`，这是已有构建树状态。使用前检查缓存中的编译器、依赖来源和目标架构，避免把残留配置误认为入口本次生成的配置。

只有当入口切入的 `build/` 已用正确的 RK3576 工具链配置、且依赖已准备好时，才执行 `cmake --build . --target vehicleDataEngine -j1` 单独构建主程序。新建或尚未配置的 `build/`，需在该目录手动执行脚本注释里的 `cmake .. -DCMAKE_TOOLCHAIN_FILE=../cmake/toolchain_aarch64.cmake`；依赖尚未构建时，先从该目录执行 `cmake --build . -j1` 完成全树构建。缓存中的编译器或目标架构不匹配时，不要直接复用该构建目录，使用上面的独立 `build/dataengine-rk3576` 配置。SKES 整包由 CPack 的 `package` 目标生成：全量构建后在构建目录执行 `cmake --build . --target package`，产物位于该构建目录，命名为 `skes-agent_<PKG_VERSION>_<CMAKE_SYSTEM_PROCESSOR>.tar.gz`；本次核对基线为 `skes-agent_0.1.0.3.alpha53_aarch64.tar.gz`。这是包含 SKES 应用及运行文件的整包，不是单独导出的 `vehicleDataEngine`；`install_toolchain.sh skes` 本身不打包或传输产物。

| 变更范围 | 验证入口 |
| --- | --- |
| 主流程和状态回归 | `tools/dataengine_safety_test.cc` 在 CMake 的 `BUILD_TESTING`、Linux、GNU/Clang 且启用叉车时注册为 `dataengine_*`。场景包括协议输入、UTF-8、CAN/转向/PDO、计时与累计、发布、GPS、保养、掉电恢复和故障分支。该目标直接包含生产实现，时间场景使用链接包装的 `clock_settime`。 |
| 掉电存储 | `tools/persistent_state_store_test.cc` 的 `persistent_state_*` 覆盖旧 JSON 的完整解析、重试和提交耐久性模型，Linux GNU/Clang 下由 CTest 注册。设备断电耐久性另用配套固件和台架验证。 |
| SDK 指标 | `tools/stub_network_metric_test.cc` 注册 `stub_network_metric_protocol`。Linux GNU/Clang 另注册 `stub_network_metric_transport`、`stub_network_metric_recovery`，链接包装用于测试 I/O 故障。 |
| CAN 去重与字段日志 | `tools/can_dedup_unit_test.cc` 对应 `can_dedup_unit_test` 构建目标，需直接运行可执行文件。`tools/can_field_logging_test.cc` 是源码目录的独立测试入口，当前 CMake 与 Makefile 均未注册该目标。 |
| 对端和台架 | `skes_qt_bridge_tester` 对接 Qt 协议，入口 `tools/skes_qt_bridge_tester.cc`。`network_test` 直接查询 modem，入口 `tools/test_network_query.cc`。`generate_can_data` 生成 CAN 订阅数据，入口 `tools/can_data_generator.cc`。`can_tester` 发送 CAN 命令，入口 `tools/can_command_tester.cc`。`tools/udp_client.cc` 是单独的 UDP 工具源码。台架联调前核对程序、relay、固件、端口和接线版本。 |

主机仅核对 CAN 去重和 SQLite 存储时，可以用 C++17 编译器和主机 SQLite 开发库，将这两个测试单独编译到临时目录。它们使用内存或临时数据，与整包 CMake 构建、板端运行分别记录。

```bash
(
    set -e
    cd /home/tronlong/lyp/code/skes/skes-apps/skes-dataengine
    check_dir=$(mktemp -d /tmp/skes-dataengine-check.XXXXXX)
    g++ -std=c++17 -I. -Ithird_party tools/can_dedup_unit_test.cc \
        -o "$check_dir/can_dedup_unit_test"
    g++ -std=c++17 -UNDEBUG -I. -Ithird_party tools/persistent_state_store_test.cc \
        core/persistent_state_store.cc -lsqlite3 -pthread -o "$check_dir/persistent_state_store_test"
    "$check_dir/can_dedup_unit_test"
    for scenario in migration_trailing migration_concatenated migration_retry_trailing \
                    migration_whitespace migration_retry_whitespace commit_durability; do
        "$check_dir/persistent_state_store_test" "$scenario"
        printf 'PASS: %s\n' "$scenario"
    done
)
```

应用 CMake 把主程序、`sep.ini`、`run.sh` 和叉车 profile 安装到 `apps/vehicleDataEngine`，构建工具安装到其 `tools/`，SQLite、libev 的共享库安装到包的 `lib/`。整包目标为 SKES 根 `package`。排查日志时，`run.sh` 发现 `/tmp/vde_log_enable` 或同目录 `vde_log_enable` 才将 stdout、stderr 追加至 `/tmp/vehicleDataEngine.log`。`SIGUSR1` 切换进程内 CAN 字段日志。每次开启后按通道、ID 和字段记录首次值及后续变化，原始收帧频率应从 CAN 抓包或接收统计核对。主程序也会使用 `/data`、固定 IPC、设备时钟和背光等设备资源，日常源码验证先选无需启动整车进程的测试。

启动器的 SEP 扫描和命令执行见 SKES 根 `skes-scripts/skes-sepd.sh`。源码目录跟踪的 `vehicleDataEngine`、`can_tester`、`generate_can_data`、`network_test`、`skes_qt_bridge_tester` 和 `build/skes_qt_bridge_tester` 在该基线均为 AArch64 ELF。联调记录应写明实际运行的产物来源、编译选项和版本，尤其要区分应用根目录和 `build/` 内的同名 tester。

## 文档与变更核对

| 目标 | 路径 |
| --- | --- |
| 找模块或理解历史实现 | [资料索引](README.md) · [历史源码分析](architecture/vehicleDataEngine_源码分析.md) · [与 AEB2VCU 的历史对比](architecture/skes-aeb2vcu_vs_vehicleDataEngine_对比分析.md) |
| 确认 Qt 消息、状态字段、数据类型和单位 | [接口总览](interfaces/vehicleDataEngine_接口说明.md) · [字段字典](interfaces/realtime_status_字段说明.md) · [Qt 联调指南](interfaces/qt/Qt联调指南.md) · [状态示例](interfaces/examples/realtime_status_注释示例.jsonc) |
| 追踪叉车具体功能 | [RFID 与保养](interfaces/qt/RFID刷卡历史与保养提示.md) · [转向与回中](interfaces/qt/转向与一键回中_UI对接.md) · [驱动与泵 PDO](interfaces/qt/驱动与泵设置_PDO对接.md) · [高度定址](interfaces/qt/高度定址功能对接文档.md) · [BCM](interfaces/qt/BCM参数页_UI对接.md) · [下电](interfaces/qt/下电关SoC_UI对接.md) · [踏板、控制电压与 SIM](interfaces/qt/叉车UI补充对接_保养踏板控制电压SIM与PDO.md) |
| 确认台架与现场范围 | [CAN 用例](validation/叉车CAN帧测试用例.md) · [PDO 用例及版本入口](validation/叉车PDO参数读写测试用例.md) · [时间异常](troubleshooting/time-sync/time_sync_analysis.md) · [MCU RTC 排查](troubleshooting/time-sync/io_mng_mcu_rtc_sync_analysis.md) · [烧录异常](troubleshooting/2026-06-19-烧录固件后vehicleDataEngine异常.md) |

- CAN 或 Qt 接口变更沿「输入布局 → 生产解析/状态 → 对端属性 → 测试/台架」核对。记录 CAN 通道、标准/扩展帧、DLC、位域、符号、比例、单位，以及 Qt 的属性名、类型、默认值、应答和失效行为。PDO 再检查等待、匹配、超时及回读。
- 配置或持久化变更沿「默认 profile → 加载与校验 → 失败/重试 → 安装产物」核对。涉及掉电数据时覆盖旧数据读入、新数据提交、共享字段保留和失败分支。涉及计时则确认间隔使用的时钟、跳时与过期口径。
- 源码格式以应用 `.clang-format` 为准，配置为 Google、C++17、两空格缩进、80 列。核对涉及的 `CMakeLists.txt` 目标和本地 `Makefile` 源列表。跟踪的预编译文件与工作区资料的 Git 状态分别核对。
- 资料更新遵循 [README.md](README.md) 的版本记录规则。新增接口描述先补字段、单位和版本，再补对应示例或验证用例。保留带日期变更的原始语境，结论注明源文件、源码或固件基线，以及静态核对、主机回归或台架实测的范围。

本指南核对基线时已用本地 `Makefile` 将主程序交叉编译至 `/tmp`，`file` 确认为 AArch64 ELF。主机单独编译执行了 CAN 去重、6 个 SQLite 场景和 3 个 SDK 指标场景，均通过。SDK 指标测试链接了由仓库内 nanomsg 1.1.5 源码构建的主机库。完整 SKES CMake 构建与整包安装、`dataengine_*` 回放组及板端行为仍需在相应环境验证。

覆盖范围按应用目录 `git ls-files` 核对，包括自有源码与头文件、配置及启动构建入口。第三方头文件按 nanomsg 和 nlohmann JSON 两个依赖目录定位。CAN 索引覆盖当前 `UpdateRealtimeStatusByCan()` 中直接比较的全部 36 个有效 ID，另外注明车型 PDO、去重例外与历史分支。需要逐位核对 CAN 字段、参数取值或固件行为时，从本指南指向的实现、配套协议和对应验证用例进入。
