# vehicleDataEngine 源码分析

源码基线为 SKES `main_ui@73661c3`（`V0.1.0.3.alpha53`）。正文以应用的叉车 profile 为主线，Qt 侧以 `skes-main_fork-lift` 为对照。该提交的根 CMake 选择 `skes-main_default`，实际装车的 UI 需结合镜像确认。已执行静态核对、33 项主机回归和 RK3576 主程序交叉构建，整包与板端验证的进度见 [§16 核验与测试入口](#verification)。

## 文档目录

1. [一、项目概述](#overview)
   - [1. 分析范围与版本基线](#scope)
   - [2. 职责和系统边界](#boundary)
   - [3. 构建、安装与车型开关](#build)
2. [二、源码目录与文件索引](#source-tree)
3. [三、核心架构设计](#architecture)
   - [4. 启动、退出与线程模型](#lifecycle)
   - [5. 输入、输出与对端契约](#endpoints)
4. [四、核心模块深度分析](#modules)
   - [6. CAN 接收、二进制帧及限频](#can-rx)
   - [7. 实时状态树、信号解析与故障聚合](#state)
   - [8. SKES relay、Qt 查询和状态推送](#qt)
   - [9. Qt 控制、CAN 发送与脉冲调度](#can-tx)
   - [10. VCU PDO 读写状态机](#pdo)
   - [11. 掉电恢复、里程、工时与 RFID](#persistence)
   - [12. GPS、蜂窝、平台会话和 MCU](#services)
   - [13. 通用订阅、Modbus 与状态 REP](#compatibility)
5. [五、专题详解与设备排障](#diagnostics)
   - [14. 典型业务链路](#scenarios)
   - [15. 实现边界与故障定位](#limitations)
   - [16. 核验与测试入口](#verification)
   - [附录 A. PDO 地址字典](#pdo-table)
   - [附录 B. 逐函数、状态字段与历史资料入口](#references)
   - [附录 C. 源码覆盖与证据对照](#evidence)

<a id="overview"></a>
## 一、项目概述

`vehicleDataEngine` 是叉车 Linux 仪表系统的数据与控制进程。它接收 CAN、定位、通用 SKES 消息和设备服务状态，维护 JSON 状态树，经 SKES relay 向 Qt 提供查询与推送。反向处理 Qt 设置、VCU 参数读写和周期 CAN 控制。里程、工时、RFID、保养和仪表设置持久化到同一个 SQLite 数据库。

<a id="scope"></a>
### 1. 分析范围与版本基线

| 对象 | 本文核对口径 |
| --- | --- |
| 生产源码 | `/home/tronlong/lyp/code/skes/skes-apps/skes-dataengine`，Git 根为 `/home/tronlong/lyp/code/skes`。 |
| 版本 | `main_ui@73661c32b426d0c208a17a31f61a04559deb06c7`，应用目录最后一次提交 `abea969`，仪表编译版本 `V0.1.0.3.alpha53`。 |
| 核对日期 | 2026-12-01。应用及本文涉及的 SKES 内部对端路径相对该提交无本地改动。 |
| 分析组合 | C++17、Linux、`VEHICLE_FORKLIFT=ON` 和应用随包叉车 profile。Qt 行为对照 `skes-main_fork-lift` 源码，根构建实际选择及外部依赖版本见 §3、§5。 |
| 路径约定 | `main.cc`、`core/…`、`vehicles/…` 等均相对应用目录；标为 SKES 根或其他仓库根的路径从对应根计算。行号对应上述基线。 |

理解程序如何运行，可从 [§4 启动流程](#lifecycle) 和 [§5 接口总表](#endpoints) 入手。查车辆状态按 [CAN 接收](#can-rx) → [状态树](#state) → [Qt 推送](#qt) 阅读。查控制动作按 [Qt 控制与 CAN 发送](#can-tx) → [VCU PDO](#pdo) 阅读。现场已有具体现象时，可以直接查看 [§14 典型链路](#scenarios) 或 [§15 排障表](#limitations)。

正文按可达调用链说明配置、报文、线程和异常分支。外部仓库、第三方头文件和预编译二进制按与应用的接合点说明。索引的覆盖范围、源码依据和运行结果见 [附录 C](#evidence)。

<a id="boundary"></a>
### 2. 职责和系统边界

```mermaid
flowchart LR
    vcu["VCU、BMS、BCM、电机控制器、RFID"] <--> io["io_mng 与设备接口"]
    io -->|"CAN、GPS、控制电压、事件"| app["vehicleDataEngine"]
    app -->|"周期帧、PDO、设时、关 SoC"| io
    app <-->|"SKES filter 请求、回执和状态"| relay["skes-relay"]
    relay <--> qt["叉车 Qt / QML 对端源码"]
    modem["modem_mng_v2"] <-->|"蜂窝状态查询"| app
    forwarder["SDK 默认 forwarder 会话"] --> adapter["SDK 设备适配器"]
    adapter <-->|"平台指标请求与广播"| app
    app -->|"累计工时与里程"| stub["Stub 与 DTP 上报"]
    app <-->|"设置与掉电状态"| db["SQLite"]
```

- `io_mng` 通过硬件接口收发 CAN，和 DataEngine 在本机交换 nanomsg 二进制帧。Qt 提交控制并展示反馈。DataEngine 维护状态和控制缓冲，实际速度档与转向档从 VCU 反馈更新。
- 蜂窝接入由 modem 负责，平台 MQTT 连接由 SDK 维护。DataEngine 向 SDK 设备适配器查询连接指标，经 Stub 报送累计工时和里程。
- `chache` 是状态树的既有拼写，与 `statusIcons`、`settings` 同属顶层。状态路径和 Qt 属性名各有用途。例如，内存中是 `chache.faultInfo.faultList`，Qt 查询写 `faultInfo.faultList`，周期推送的属性名是 `faultList`。三者的值格式见 [§8](#qt)。

<a id="build"></a>
### 3. 构建、安装与车型开关

| 项目 | 当前入口与配置 |
| --- | --- |
| CMake 装配 | SKES 根 `CMakeLists.txt` 先定义 `PKG_VERSION` 并引入 `skes-3rd-party`，经 `skes-apps/CMakeLists.txt` 加入本目录。应用主目标 `vehicleDataEngine`，要求 C++17。 |
| 链接 | 应用 `CMakeLists.txt:26` 查找 libev 4.33、nanomsg 1.1.5、SQLite 3.39.4、libuuid 1.0.3、OpenSSL 1.1.1 的 SKES CMake 包。目标链接 `nanomsg ev sqlite3 ssl crypto pthread rt uuid`。本目录带 nanomsg 与 nlohmann JSON 头文件。 |
| 车型 | `VEHICLE_FORKLIFT` 默认 ON，加入 `vehicles/forklift/` 并打开两工厂的注册。profile 的 `can_protocol=forklift_vcu_v1`、`display_bridge=skes_v1` 决定走哪套实现。`vehicle_type` 属于描述字段，`vehicle_name` 用于日志。关闭叉车构建后，当前默认 profile 无可匹配的车型实现。 |
| Qt 目标选择 | SKES 根 `CMakeLists.txt:54` 纳入 `skes-ui/`。该目录的 `CMakeLists.txt:1` 启用 `skes-main_default`，`skes-main_fork-lift` 的 `add_subdirectory` 被注释。DataEngine 的车型开关与 Qt 构建入口独立。本文 Qt 侧的 PDO 队列、回滚和 QML 行为据叉车 Qt 源码核对，设备采用的 UI 目标须由固件证据确认。 |
| 版本与安装 | `METER_SOFT_VERSION="V${PKG_VERSION}"`。安装主程序、`sep.ini`、`run.sh` 至 `apps/vehicleDataEngine`。工具进 `tools/`，叉车发布安装五个 profile 文件，示例 `config.json` 在清单之外。本目标的安装规则将 SQLite、libev 动态库置于包内 `lib/`，Linux RPATH 使用 `$ORIGIN` 系列相对路径。见应用 `CMakeLists.txt:33`、`:195`。 |
| RK3576 | SKES 根 `cmake/toolchain_aarch64.cmake` 和 `cmake/README.md` 是交叉入口。全量构建、CTest、CPack 见根 `.gitlab-ci.yml`；初次构建沿用其 `-j1`。本机另有被 Git 忽略的应用 Makefile。 |

本机 `install_toolchain.sh skes` 的 shell 入口负责加载 RK3576 环境并进入已有 `build/`，CMake 配置和编译由后续命令执行。按需要核对 CMake 缓存中的编译器、工具链和库路径。包名由根 CPack 配置生成，默认基线对应 `skes-agent_0.1.0.3.alpha53_aarch64.tar.gz`。构建命令、单目标和打包入口见 [工作区指南](../AGENT.md#构建测试与部署)。

<a id="source-tree"></a>
## 二、源码目录与文件索引

```text
skes-apps/skes-dataengine/
├── main.cc、CMakeLists.txt、sep.ini、run.sh
├── can/                   CAN 接收、限频、车型及显示桥工厂
├── interfaces/            ICanProtocolHandler、IDisplayBridge 生命周期契约
├── core/                  实时状态、持久化、配置、通用 IPC 和设备状态查询
├── vehicles/forklift/     Qt 桥接、CAN 命令和发送调度、VCU PDO
├── profiles/forklift/     入口 profile、状态模板、CAN/Modbus 映射
├── tools/                回归、消息生成、协议联调
└── third_party/          nanomsg 与 nlohmann JSON 头文件
```

| 路径 | 从哪里读 |
| --- | --- |
| `main.cc`、`run.sh`、`sep.ini` | `main` 装配、`stop_all` 退出；GPS 与 TCP 可达性 worker 在同文件。 |
| `can/can_receiver.*`、`can/can_frame_deduplicator.h` | `StartCanReceiver → CanServerThread → ProcessCanMessage`，查看通道下标、批帧 ABI、限频和车型回调。 |
| `can/can_handler_factory.*`、`can/display_bridge_factory.*`、`interfaces/` | 两个工厂按 profile 绑定，实现 `init/start/stop` 及 CAN 收帧线程约定。 |
| `core/realtime_status_manager.*` | `UpdateRealtimeStatusByCan`、`UpdateRealtimeStatusFromNanomsg`、`UpdateRealtimeStatus`、`UpdateField` 是四类入口；其后追计时、新鲜度、故障和快照。 |
| `core/persistent_state_store.*`、`core/atomic_file_utils.h` | SQLite 单条状态和旧 JSON 迁移；原子文件写入辅助供 `SensorStatus` 等文本写入使用。 |
| `core/config_loader.*`、`core/subscriber.*`、`core/modbus_frame.h`、`core/data_parser.*` | 映射加载、Modbus 批帧和位段解码；CAN 另有文件与数据库加载器。 |
| `core/nano_subscriber.*`、`core/status_request_server.*`、`core/alarm_models.h` | 通用 SKES/告警、可选 REP、旧模型和 JSON 截取。诊断/打印辅助在 `core/log_utils.h`、`core/payload_printer.h`。 |
| `core/network_status_query.*`、`core/stub_network_metric_client.*`、`core/mcu_status_query.*` | 蜂窝格数、默认 forwarder MQTT 状态、MCU 控制电压。 |
| `vehicles/forklift/skes_qt_bridge.*` | `OnQtCmd`、`HandleAuth`、`HandleCmdControl`、`HandleQuery`、`BuildAndPublishStatus`。 |
| `vehicles/forklift/can_command_server.*`、`can_tx_frame_manager.*`（同目录） | 原始 CAN JSON 命令、C/C++ 发送、周期帧位域和脉冲归零。 |
| `vehicles/forklift/vcu_pdo_manager.*` | 参数表、请求队列、`DispatchNext`、`OnFrame222` 和 `ProcessFrame222`。 |
| `profiles/forklift/` | `vehicle_profile.json` 装配入口，`realtime_status.json` 默认字段，`can_config.json` 一条通用映射；Modbus 配置数组为空，`sensor_config.db` 当前无业务表，`config.json` 是样例。 |
| `tools/` | CMake 测试与板端联调入口见 §16，逐函数定位见附录 B。 |

<a id="architecture"></a>
## 三、核心架构设计

<a id="lifecycle"></a>
### 4. 启动、退出与线程模型

```mermaid
flowchart TD
    sep["SEP 扫描 sep.ini"] --> run["run.sh 切目录并 exec"]
    run --> profile["读取 profile、校验通道与限频"]
    profile --> state["加载状态模板、SQLite 恢复"]
    state --> enabled{"profile 启用 Modbus？"}
    enabled -->|"是"| modbus["加载映射和订阅通道"]
    enabled -->|"否（默认）"| timer["注册状态、计时和保存定时器"]
    modbus --> timer
    timer --> tx["CAN 命令服务"]
    tx --> factory["车型 PDO、注册收帧回调"]
    factory --> bridge["显示桥 init / start"]
    bridge --> sub["普通和告警订阅"]
    sub --> sdk["SDK worker、准备 GPS"]
    sdk --> rx{"CAN 本地初始化成功？"}
    rx -->|"是"| aux["GPS、TCP 探测、蜂窝、MCU"]
    rx -->|"否"| stop["stop_all"]
    aux --> loop["libev 事件循环"]
    loop -->|"信号触发退出"| stop
```

1. SKES 根 `skes-scripts/skes-sepd.sh:113`、`:119` 扫描并异步拉起启用的 SEP，外层约每 5 s 再检查。脚本工作目录与应用目录对齐，第一个位置参数可替换默认 `profiles/forklift/vehicle_profile.json`。profile 内的相对路径以工作目录解析。仅工作线程退出而 SEP 进程仍在时，不会由这一进程检查触发重拉。
2. `main.cc:221` 加载 profile，创建状态管理器并将平台连接初始化为 0。启用 Modbus 时要求有效映射和合法通道。CAN 命令服务、车型和显示桥均属当前默认启动的必需资源。模板文件打开失败时仍尝试读现有 `/tmp/realtime_status.json`。覆盖路径先截断目标文件，流拷贝结果未检查，途中写失败可能留下不完整的启动文件。管理器构造失败则退出。见 `main.cc:166`、`:266`。
3. 普通及告警订阅或 CAN 启动失败会清理相应资源并退出。CAN 的条件变量无超时，等待本地 socket 和映射装配结果。SDK 指标、GPS、TCP 探测、蜂窝和 MCU 查询支持降级。配置的部分 `profile.value<T>()` 直接取类型，JSON 语法有效但字段类型错误也可能导致装配异常。见 `main.cc:238`、`:394`、`:495`、`can/can_receiver.cc:283`。
4. `main.cc:444` 的 `stop_all` 停止蜂窝、MCU、TCP 和 GPS，join CAN 后注销帧回调，再停告警、SDK、普通订阅、桥接、车型、CAN 命令和 Modbus。CAN 启动失败或主循环退出时进入这一路径。SIGINT/SIGTERM watcher 在辅助模块启动后注册，回调负责打断 libev。正在执行的 I/O 或同步 SQLite 操作会计入退出耗时。退出路径没有额外的最终计数提交。见 `main.cc:495`、`:541`。

| 执行上下文 | 所有权与数据交接 |
| --- | --- |
| libev 主线程 | Qt、启用后的 Modbus 接收 watcher、原始 CAN 命令、PDO 状态机和 `ev_async` 应答、CAN TX 周期和脉冲、状态投影、亮度、日期计时、保养与周期保存。 |
| CAN 接收线程 | 按通道 `nn_poll`，同步调用状态管理器，再调用车型回调；PDO 匹配帧写入应答槽后通知主循环。 |
| 普通、告警与 GPS | 每个 `NanoSubscriber` 有自己的线程。GPS 单独 SUB，直接更新状态树和定位全局快照。 |
| TCP、蜂窝、SDK、MCU | TCP worker 写原子可达性。蜂窝 worker 经 `ev_async` 交最新值给主循环。SDK、MCU worker 通过带锁的 `UpdateField` 写状态。 |
| 数据同步 | 状态树/时效由 `RealtimeStatusManager::mutex_` 保护，读为副本。需同时访问掉电对象时按状态锁 → `g_persist_file_mutex` → 存储实例锁。PDO 应答槽另用互斥锁；周期帧按条目持锁并复制待发字节。 |

<a id="endpoints"></a>
### 5. 输入、输出与对端契约

本节省略 TCP URI 的本机地址前缀。查看现场前以设备 profile 和两端实际 bind/connect 为准。

| 端点 / 方向 | 应用的一端 | 对端与格式 |
| --- | --- | --- |
| 16002 / 16003 入 | CAN0/1 SUB connect | `io_mng` PUB；20 B `can_frame_t` 记录，可批量。 |
| 26002 / 26003 出 | CAN0/1 PUB connect | `io_mng` SUB；20 B 发送结构，CAN 标志取决于发送接口。 |
| 27000 入 | 原始命令 SUB connect | 工具或其他发布者发送裸 JSON 对象/数组，默认联调工具在此端口 bind。 |
| 19225 出、19226 入 | Qt 桥 PUB/SUB connect；普通状态另有 SUB 接 19226 | relay 分别 SUB/PUB bind；Qt 也接 relay。同一总线中 `/skes/filter` 走桥接解包，普通状态走兼容 JSON 消费。 |
| 5555 入 | 告警 SUB connect | 纳入 `alarm` 字节前缀匹配；发布者按设备组件配置确认。 |
| 16005 入 | GPS SUB connect | `io_mng` PUB，裸 JSON `location_info`。 |
| 38001 / 38000 请求 | REQ connect | modem 蜂窝 / io_mng MCU 状态 REP，裸 JSON。 |
| 11215 出、11216 入 | SDK 客户端 raw PUB/SUB connect | SDK 设备适配器分别 SUB/PUB bind，交换 `/stub/network/metric` 长度帧。指标中的 `forwarder` 是被监测的连接类别。 |
| 26008 出、16008 入、48000 入 | io_mng 命令 PUB、应答 SUB、事件 SUB connect | 设时/关 SoC 命令为二进制，回执也为二进制；事件为 JSON。 |
| `ipc:///tmp/skes-workmeter.ipc` 出 | PUSH connect | Stub PULL bind，版本化工时 JSON。 |
| 16006 / 16007 / 16030 / 16031 入 | 可选 Modbus SUB connect | profile 原样为 `tcp://0.0.0.0:…`，逻辑 port 为地址数组下标，默认关闭。已核对的 io_mng 16006/16007 是串口数据批次的 PUB，端口吻合不足以证实内容为本应用的 16 B Modbus 记录。16030/16031 对端未确认。 |

| 对端源码 | 核对版本和操作位置 |
| --- | --- |
| SKES relay 与叉车 Qt | 与本文相同 SKES HEAD。根 `skes-core/skes-relay/skes-relay.json:8`、`skes-relay.c:415`、`:483`；`skes-ui/skes-main_fork-lift/sep-main-ui.cpp:245`、`:394`、`VehicleController.cpp:3304` 与对应 QML。 |
| `rtms_sdk` | 本机 `/home/tronlong/lyp/code/rtms_sdk`，取 `rk3576_20250821@c719b15dc4f3a8e0d029fd2e19c5c983ae2811df`。CAN、GPS 与设备命令见根 `apps/io_mng/src/io_mng/io_mng.h:68`、`:77`、`apps/io_mng/src/cmd/`、`apps/io_mng/src/location/location.c:232`。`apps/CMakeLists.txt:16` 声明 `WITH_RTMS_CORE` 默认 OFF，启用时加入 `io_mng` 和 `modem_mng_v2`。蜂窝响应见 `apps/modem_mng_v2/src/modem/modem.c:418`、`:455`，新旧实现字段类型差异见 §12。 |
| `rootcloud-stp-sdk` | `7d3b27745064eca3bf6a9cfb81d48fc6bfdf5648`。SCP 的监听与请求分发见根 `erk-plugins/plugins/scp-adapter/can-data-link.c:3516`、`:3850`、`:3895`。DTP 也有对应入口，见 `erk-plugins/plugins/dtp-adapter/dev-data-link.c:1875`、`:1916`。示例 `erk-core/config.json:82` 启用 SCP、禁用 DTP。另一路 `erk-core/rcpv4/rcpv4-forwarder.c:590`、`:703` 调用 `stub_connect`，与设备适配器的 bind 入口独立。 |
| `stub-sany-forklift` | `fec98f6a7a6a33496ef8ed573fde47b179913202`。根 `stub-sany-forklift.c:461`、`:2281`、`:2459`，校验 IPC 及其与 Nu0011/Nu0012 的上报转换。 |

以上为本机选定的依赖源码基线。整机的包组合、线束、SDK 插件和 MCU 行为需结合设备版本核实。11 月 25 日的依赖记录保留当时的定位，38001 的 v2 实现、SDK 设备适配器 bind 位置和 38000 的缓存行为以本节与 §12 的复核为准。[历史对端记录](history/2026-11-25/13_运行依赖对照.md)

<a id="modules"></a>
## 四、核心模块深度分析

<a id="can-rx"></a>
### 6. CAN 接收、二进制帧及限频

`StartCanReceiver` 启动单个线程。每路用空前缀 SUB，配置来自显式 `can_urls`（1–8 路）或默认两路，数组下标就是源码的零基通道。每批按 `sizeof(can_frame_t)` 复制完整记录，记录并忽略余尾。DLC 大于 8 的帧丢弃，DLC 为 0 的帧允许分发，各业务分支再检查自己的最小长度。去重比较有效载荷及 DLC，时间戳字段仅随记录布局传递。见 `can/can_receiver.h:23`、`can/can_receiver.cc:73`、`:147`、`:263`。

#### 与 io_mng 的实际字节契约

固定 `rtms_sdk` 提交的 `apps/io_mng/src/can/can_channel.h:9` 定义 `can_msg_item_t`。以下为两端真实头文件通过主机和 AArch64 编译静态断言得到的布局。

| 偏移 / 长度 | io_mng 通用记录 | DataEngine 接收 | DataEngine 发送 |
| --- | --- | --- | --- |
| 0 / 4 B | `id` | `can_id`，原始 ID | `id`，标准/扩展位由发送入口控制 |
| 4 / 2 B | `dlc` | `can_dlc` | `dlc` |
| 6 / 2 B | `timestamp_ms` | `rsv_ms`，业务不读取 | JSON/C++ 入口写单调毫秒低 16 位，C ABI 写零 |
| 8 / 8 B | `dt` | `data` | `data` |
| 16 / 4 B | `timestamp` | `rsv`，业务不读取 | JSON/C++ 入口写 Unix 秒低 32 位，C ABI 写零 |

固定对端的 USB 分支按 MCU 包标签和通道把记录入接收环形队列，再按通道把 `记录数×记录长度` 的字节发布到 16002/16003。反向在 26002/26003 按 `sizeof(can_msg_item_t)` 分帧并入发送队列，USB 打包保持记录字节。另一 `RK3576_GANGJI` 分支从 SocketCAN 取原始 ID，并将下发的 ID 和 DLC 赋给 Linux `can_frame`。SocketCAN 接收的毫秒字段来自墙钟秒内余数，DataEngine 发送入口的单调毫秒字段含义不同。两端字段位置一致，接收侧状态计时用本地单调时间。见对端根 `apps/io_mng/src/io_mng/io_mng.c:134`、`:881`、`:1091`、`apps/io_mng/src/can/can_process.c:41`、`can_channel.c:28`、`can_socket.c:90`。

`ProcessCanMessage` 启动时要求所选 JSON 至少加载一个有效 CAN 映射，内置业务 ID 也受该条件约束。错误日志提到数据库，当前调用点使用文件加载器。每轮 poll 最多 200 ms，按通道非阻塞收包。正常处理时，状态分支在车型回调之前同步执行。回调接收原始 ID，数据指针仅在调用期间有效，回调函数对象在锁内复制、锁外调用。CAN 状态解析把 ID 最高位清掉，PDO 直接比原始 ID。运行中 poll 返回负值会结束线程；单次非 `EAGAIN` 的 `nn_recv` 错误记录后继续。解析或回调抛异常由外层捕获并退出，主入口没有相应自动重启路径。见 `can/can_receiver.cc:97`、`:127`、`:140`、`:166`、`:240`。

`CanFrameDeduplicator::ShouldParse` 按 `(channel, raw_id)` 管理最多 1024 个条目，以 `steady_clock` 判定保活。首帧、DLC 或有效载荷变化、距上次解析达到间隔时放行。未变化帧也刷新最近收到时间，缓存满时淘汰最久未收的键。缺省间隔 0，叉车 profile 为 100 ms，入口允许 0–1000 ms。规范化 ID 下 CAN0 `0x222`、CAN1 `0x4D1/0x4D2` 免限频，`0x4D2` 在当前状态管理器中无专用解析。正常处理时车型回调逐帧执行。开启限频时约 5 秒的统计靠后续有效帧推动，间隔为 0 时不输出该统计。见 `can/can_frame_deduplicator.h:55`、`:105`、`:165`。

<a id="state"></a>
### 7. 实时状态树、信号解析与故障聚合

`RealtimeStatusManager` 加载模板对象和掉电数据。启动模板副本 `/tmp/realtime_status.json` 用于构造，生产查询和周期推送走内存快照。模板主要由 `statusIcons`、`settings`、`chache` 构成，后者按系统、主界面、IO、故障、版本、运行、驱动、泵、BMS、校准、RFID、保险盒分区。更新字段与 Qt 属性关联见 §8。源码入口为 `core/realtime_status_manager.cc:628`、`:742`、`:807`、`:1978`。

#### CAN 直接解析索引

下表为 36 个有效直接解析 ID。通道和字节使用零基，`LE16(Bn)` 表示从 Byte n 读两字节小端无符号值。位值和单位按本基线实现。

| 通道 | 规范化 ID | 最小 DLC | 主要解码和状态落点 |
| --- | --- | --- | --- |
| 任意 | `0x18FF8906` | 1 | B0.bit7 为第一路 BSD，两路最后读值 OR 到 `statusIcons.bsd`。 |
| 任意 | `0x1C1F383B` | 7 | B6.bit3 为第二路 BSD。同一图标无独立时效回落。 |
| 任意 | `0x16D61B96` | 1 | B0 为 `0x7C/0x7B/0x7A` 时置 `Rgear`。 |
| 任意 | `0x18A120EF` | 1 | B0.bit2 写 `Rgear`，两种倒档源并存时按末次写入。 |
| 0 | `0x31A` | 8 | B0×0.1 km/h；B1 低六位主状态（安全带/坐椅告警取反），高两位速度档；LE16(B2) 叉重 kg；B6 用户/VCU 故障；B7 电量。 |
| 0 | `0x31B` | 8 | B0 低 2 位写行驶/轮向，高邻两位写转向模式。01/10 对应 180°/360°，00/11 映 0/3。 |
| 0 | `0x18FD0291` | 4 | B0 BCM 循环故障，B2 DI/心跳（DI1 钥匙），B3 DO/大灯，DLC 允许时 B5/B6/B7 写 C11/C12 比例与 BCM 软件版本。 |
| 0 | `0x0CFF7C03` | 8 | LE16(B0)×0.1 V，LE16(B2)×0.1−1000 A，B4×0.4 转 int SOC；B5–B7 自检、充电、继电器和唤醒。 |
| 0 | `0x0CFF7D03` | 6 | LE16(B0/B2)×0.001 V 为单体最高/最低电压，B4/B5−40 ℃ 为温度。 |
| 0 | `0x0CFF7F03` | 8 | LE16(B6) 为绝缘 kΩ。 |
| 0 | `0x0CFF8003` | 7 | BMS 故障的前七字节。全零时 `bmsErr=0`，其余取 B3 低两位，低两位为零时取 1；另展开 43 个位段。 |
| 0 | `0x18FE7C03` | 1 | B0.bit0 写 `vcuPowerCmd`，同时驱动状态首包门控及 RFID 下电结算。 |
| 0 | `0x0CFF0008` | 6 | 行走扭矩/转速 `LE16(B2)−1023` N·m / `LE16(B4)−32767` rpm。DLC≥7 时 B6 低四位为状态机。 |
| 0 | `0x359` | 6 | 转向电流 `LE16(B0)−500` A，转向目标转速 `LE16(B4)−5000` rpm。 |
| 0 | `0x585` | 2 | `(B0 + (B1 & 0x0F)×256)×0.1−180` 写货叉倾角。 |
| 0 | `0x0CFF0009` | 6 | 油泵扭矩和转速同相应行走公式。DLC≥7 时 B6 低四位为油泵状态机。 |
| 0 | `0x0CFF0108` | 6 | B4/B5−40 ℃ 为行走电机/IGBT 温度。 |
| 0 | `0x0CFF0109` | 6 | B4/B5−40 ℃ 为油泵电机/IGBT 温度。 |
| 0 | `0x360` | 6 | B0 为转向电机状态，bit0 HMOE 参与计时；B1 转向故障；LE16(B2)×0.1−1800 为驱动轮角度，LE16(B4)−5000 为转向转速。 |
| 0 | `0x0CFF08EF` | 5 | LE16(B3)−10000 rpm 写行走目标转速。 |
| 0 | `0x0CFF09EF` | 5 | LE16(B3)−10000 rpm 写油泵目标转速。 |
| 0 | `0x18FF6E17` | 7 | B5/B6 写左右承载轮 PWM。 |
| 1 | `0x32A` | 8 | B1–B7 写第 1 路油门/方向/刹车采样和前后移、升降、倾斜、侧移。 |
| 1 | `0x32B` | 8 | B1–B5 写第 2 路采样、伸缩位置和压力；LE16(B6)/1000.0 为货叉高度 m。 |
| 1 | `0x32C` | 8 | B1 为门架、属具、安全带、座椅、安全踏板；B3 为 DO；B4–B7 为 PWM。 |
| 0 | `0x0CFF0208` | 6 | LE16(B4) 行走 MCU 故障。 |
| 0 | `0x0CFF0209` | 6 | LE16(B4) 油泵 MCU 故障。 |
| 1 | `0x33A` | 8 | B1–B7 为 VCU 版本 ASCII，非法非 NUL 字节替换为 `?`，NUL 截断。 |
| 0 | `0x0CFF0308` | 3 | B2 行走 MCU 版本。 |
| 0 | `0x0CFF030A` | 3 | B2 转向 MCU 版本，DLC≥7 时 B5/B6−40 ℃。 |
| 0 | `0x0CFF0309` | 3 | B2 油泵 MCU 版本。 |
| 0 | `0x0CFF8203` | 5 | B4 BMS 版本。 |
| 1 | `0x33B` | 8 | B0=7 才取 B1–B7 作为 VIN 第 1–7 位。 |
| 1 | `0x33C` | 8 | B0=8 才取 B1–B7 作为 VIN 第 8–14 位。 |
| 1 | `0x33D` | 8 | B0=9 才取 B1–B3 作为 VIN 第 15–17 位。在本分支判断齐段并发布固定 17 字节 VIN，非打印字节（含 NUL）替为 `?`；B6 另写 VCU 工时。 |
| 1 | `0x4D1` | 5 | B0 bit0/bit1/bit4:2 为心跳/工作/故障，B1–B4 格式化为 8 位十六进制卡号。 |

`0x32D/0x32E` 是注释中的旧故障分支，当前用户和 VCU 故障来自 `0x31A`。PDO `0x222` 走车型回调。通用映射另有 `0x0CF00400` 的 `can_rpm`（偏移 24、长 16、比例 0.125），按任意通道的规范化 ID 匹配。位段越过实际 DLC 时跳过。设覆盖字节数为 n、位宽为 w、首字节内偏移为 b，`byte_order=0` 对覆盖字节按小端拼值右移 b 位，另一条路径按大端拼值右移 `8n−w−b` 位，掩取后按无符号 raw 做比例/偏移。成功解析后先找已有的 `sensorStatus → sensorValues → vehicleStatus`，再独立写入已有 `chassisInfo` 同名项。随包模板缺该目标，`can_rpm` 可刷新传感器时间戳，但没有对应业务值。见 `core/realtime_status_manager.cc:1734`、`:1751`、`:1767`、`:1788`。[逐帧位域与源码行号](history/2026-11-25/03_realtime_status_manager.md#三can-直接业务分支)

#### 故障集合

- `0x31A` 的 B6 为 1–20 时走用户提醒，其余非零走 VCU，0 清除。不同类之间切换时清未命中的旧值。用户/VCU 同类换码重计时间，行走、转向、油泵的单类故障更新默认保留首次时间。
- BMS `UpdateBmsFaults` 按 `kBmsFaultBits` 维护各位的等级和出现时间。subCode 1–13 为两位，14–43 为一位。13 是总等级，仅其独自非零时单独列出。BCM `UpdateCircularFaultSet` 在收到 BCM 帧时淘汰超过 5 s 的码，B0=0 清空。5–24 映保险 F，5/7/9/10/11/12 同时可映继电器 K。编号 9 可展开为 `BCMERRF009` 与 `BCMERRK009`。范围外非零值可出现在 `activeFaultCodes`，具体 F/K 项和故障行只按已定义编号生成。
- `RebuildFaultList` 按用户、VCU、行走、转向、油泵、BMS、BCM、保养重排 `seq`，末尾可附 `vehicleErr/INERR001`。总数镜像到 `faultInfo` 和 `mainScreen`。墙钟年份大于 2020 时可记录故障发生时间，先前空时间在对应故障后续刷新时可补。内存路径为 `chache.faultInfo.faultList`（数组），Qt 周期推送为裸属性 `faultList`（JSON 字符串），主动查询 `faultInfo.faultList` 时返回原数组。见 `core/realtime_status_manager.cc:233`、`:271`、`:347`、`:405`、`:457`、`:535`、`vehicles/forklift/skes_qt_bridge.cc:1983`、`:2399`。[BMS 故障位字典](history/2026-11-25/03_realtime_status_manager.md#bms-故障位字典)

<a id="qt"></a>
### 8. SKES relay、Qt 查询和状态推送

#### 封包与请求分发

`BuildMsg` 写 `[u8 topic_len][topic][u32le JSON_len][JSON]`，限制 topic 为 255 B、正文为 1 MiB，序列化替换无效 UTF-8。`ExtractJson` 校验头部、1 MiB 上限和声明长度，解析结果须为对象，声明区间外的尾字节未做拒绝。SKES wire 协议沿用 v0.8，桥发出的外层 JSON 版本为 `1.0`。relay 和 Qt 使用的 `skes-linker` 以本机字节序复制长度，和当前小端目标上的桥相符。relay 解析后再序列化转发 filter。SDK 指标也使用本机长度，但其接收器要求声明长度恰好匹配。见 `vehicles/forklift/skes_qt_bridge.cc:247`、`:316`、SKES 根 `skes-core/skes-relay/skes-relay.c:263`、`skes-3rd-party/skes-linker-git/skes-linker.c:296`、`:446`。

`Start` 为 relay SUB 安装 `NN_RCVFD` watcher。`OnQtCmd` 以 `NN_DONTWAIT` 排空，解包并释放消息，对 `/skes/filter` 的请求按下面规则分发。同一 relay 会将本机发送的消息转回，桥显式忽略 properties response，避免反复应答。业务错误通过原 `msg_id` 关联，发布使用非阻塞 PUB。

| 消息 | 处理 |
| --- | --- |
| `request/auth` | `verify` 比较当前密码并设置进程级认证标记；`changePassword` 校验旧值和新密码 4–16 字节，持久化失败回滚内存；`getAuthStatus` 返回标记；`factoryReset` 提交默认设置后清认证标记，恢复部分 CAN 位、重发临时刷卡并应用亮度。该分支保留里程、工时和 RFID 等其他持久字段，未重跑启动的完整状态镜像或时区/NTP 初始化。当前 `cmd_control` 与工厂重置分支未读认证标记作门控。 |
| `request/properties/cmd_control` | 逐项处理 `data.data[]`。普通同步项以 `property_name/result/data_type/data` 回应，PDO 单项经完成回调回答。部分坏项仅影响总 `result`，之前已执行项保留。 |
| `request/properties/query` | 每个属性单独取一次快照。命中时记录有 `property_name/result/data_type/value/ts/index`，缺字段为 −7 且无 `value`。按首个点分割，已知业务区查 `chache.section.field`，其他分区按顶层查，裸名查顶层。属性带驱动/泵前缀即可尝试触发相应整分区后台读，包括地址表中缺失的属性，本包使用触发前读取的缓存作答。 |
| `post/properties/filter_table` | 应用周期发布或单属性即时通知，条目使用 `data`。 |
| `post/properties/param_rollback` | PDO 最终写失败发旧值；对应控制 response 也通知失败。 |

主要入口见 `vehicles/forklift/skes_qt_bridge.cc:1098`、`:1153`、`:1215`、`:1289`、`:1958`、`:2011`、`:2078`。叉车 Qt 的 `sep-main-ui.cpp` 按消息类型分派，`VehicleController::updateFromJson` 经 `Qt::QueuedConnection` 在 Qt 线程更新，先读 `data`，缺失时读 `value`。PDO 写有独立队列和消息 ID。该 Qt 的 RFID 状态查询用七个裸名，随包模板将对应字段放在 `chache.rfidData`，裸名在当前桥查询时会走顶层而返回 −7。周期 POST 能更新这些状态。RFID 历史查询用 `rfidData.rfidHistory`，桥将数组转成字符串。见 SKES 根 `skes-ui/skes-main_fork-lift/VehicleController.cpp:1086`、`:1133`，应用 `vehicles/forklift/skes_qt_bridge.cc:1975`、`:2581`。

#### 状态投影和全量同步

1. `BuildAndPublishStatus` 首次要求 `HasReceivedCanFrame(0, 0x18FE7C03, 1)`。收到后门控保持通过，首帧的供电值可以是 0。等待期间周期状态静默，查询、控制和工时刷新仍按各自入口执行。
2. 每轮从一个带锁副本构建属性表，属性记录为 `index=-1/property_name/data_type/data`。从末端去重，晚出现的故障区 `faultCount` 优先。首包或全量周期到点发全表，常规每 0.5 s 比较成功发送基线并挑变化项，默认每 5 s 全量。无变化且无全量触发时跳过，只有 `nn_send` 完整返回才推进基线。该返回值对应本机 PUB 结果。
3. 立即 POST 用于回中、高度预设、水平等按钮反馈，单独发送且不推进周期差分基线。`OnPubTimer` 捕获本轮投影异常，后续定时轮次继续。部分缓存读取 helper 支持缺值/类型回退，仍有直接 `.value()` 的取值点。见 `vehicles/forklift/skes_qt_bridge.cc:2150`、`:2616`、`:2656`、`:2687`、`:2834`。

| 属性组 | 来源与类型 |
| --- | --- |
| 系统与显示 | `networkSignal`、`platform_connection` 来自 `chache.system`；亮度、语言、时区、制式等取 `s_settings`。日期/时间的周期推送当前未启用，Qt 自身显示时钟。 |
| 主界面 | 车速、叉高、叉倾、转向角、里程和工时等为 double；按钮、档位、荷重、信号状态等为 int。速度/转向档位取 VCU 反馈。 |
| IO 与运行 | IO 与 PWM 主要为 int；运行电机目标/实际转速、扭矩及温度为 int，转向电流为 double。 |
| 故障与保养 | 数字故障、提示与待处理状态为 int，下次保养工时为 double，周期 `faultList` 为序列化 JSON 字符串。 |
| 版本 | VIN、VCU 软件、仪表版本及仪表编号等为 string；仪表工时和总里程为 double。仪表编号首次从 `/opt/conf.ini` 的 `[dev] id` 读取并缓存。 |
| BMS、保险盒与 RFID | BMS 电压、电流、控制电压为 double，SOC、继电器等为 int；保险布尔转 0/1，RFID 卡号与时间为 string。RFID 历史经查询返回序列化数组。 |
| 驱动和泵设置 | 按 PDO 表统一生成 `section.key`，地址 21–25 从 mm 转 double 米，其他原 U32 以 `int` 类型标签发送。 |

完整周期包构建 258 个不同属性，包括 168 个直接命名、20 个保险丝和 70 个 PDO 属性。统计执行中的分支，`faultList` 的正常取值和异常回退只执行其中一路，`faultCount` 重名保留较后的一项。顶层 `statusIcons`、GPS 与 `warningSound` 的周期投影代码当前注释，USB 也未列入此包。Qt 查值需分别核对状态路径、属性名、查询或周期形式、类型和单位。[状态模板逐字段与投影表](history/2026-11-25/14_状态模板字段索引.md)

<a id="can-tx"></a>
### 9. Qt 控制、CAN 发送与脉冲调度

#### 发送入口

`can_command_server::Start` 依次建立 CAN0 PUB、CAN1 PUB、命令 SUB，并为 SUB 注册 watcher。`ProcessCommand` 要求 `channel/can_id/dlc/data`。通道和 DLC 经 `get<int>()` 后校验为 0/1 和 0–8，ID 允许完整解析的十进制或带前缀字符串及 U32 范围内的 JSON 整数。数据数组长度须在 DLC 到 8 之间，只校验和发送前 DLC 个元素，其值须是 0–255 的整数。顶层数组按条目发送，失败体现于日志。该入口没有业务应答。

| 调用 | 实际发送行为 |
| --- | --- |
| JSON → `SendCanInternal` 或 C++ `SendCanMessage` | 强制 OR `0x80000000` 扩展标志。结构偏移 6 写单调毫秒低 16 位，偏移 16 写 Unix 秒低 32 位。使用 `nn_send(..., 0)`。 |
| `CanCommandServer_sendCanMessage`（C ABI） | 保留传入 ID，固定布局中的保留区清零，DLC 之外填零。校验通道、DLC 和正 DLC 时的数据指针并用 `NN_DONTWAIT`。周期帧、PDO、模拟刷卡走此接口。 |

两种结构均为 20 B，字段宽度与接收记录兼容，保留区内容见各自实现。见 `vehicles/forklift/can_command_server.cc:37`、`:88`、`:174`、`:276`、`:346`、`:378`。

#### `CanTxFrameManager` 与帧位域

桥在 `Init` 预注册 `(CAN ID, channel)` 的周期帧。每项 8 字节缓冲有独立锁。持续设置覆写位或掩码；脉冲同时登记单调过期点和可选回调，重触发覆盖同位截止点及回调。每 100 ms tick 先在锁内清已过期脉冲、取本轮待发快照，再在锁外回调及发送。发送失败后等待下个正常周期。停止只撤 watcher，进程内重复启停保留帧段和已注册脉冲，重启则重新装配。见 `vehicles/forklift/can_tx_frame_manager.cc:69`、`:145`、`:183`、`:220`、`:293`。

| CAN0 输出 | 周期 / 格式 | 生产来源和载荷 |
| --- | --- | --- |
| `0x31C` | 100 ms，标准，DLC 8 | Byte0–2 累计整车工时（h），Byte3–5 总里程（km），Byte6–7 显示总工时（h）。小端整数，负值及非法值归 0，向下取整后分别限 24/24/16 位。独立 100 ms watcher 采样状态。 |
| `0x31D` | 500 ms，扩展，DLC 8 | B0 bit0–1 速度档，bit2 风扇，bit3 PTC，bit4/5 前后灯，bit6 货叉监控；B1 bit0–4 预设高度，bit5 一键水平，bit6 高度定址停止，bit7 水平停止设置；B3 bit0 回中，bit1–2 转向档；B7 bit0 软件使能。 |
| `0x4D1` | 触发，扩展，DLC 8 | B0.bit1 为临时刷卡。设置命令、初始化恢复、工厂重置恢复时发送。接收 RFID 的同 ID 用 CAN1。 |
| `0x111` | 请求双帧，标准，DLC 8 | 由 PDO 状态机发送，见 §10。 |

| Qt 控制属性 | 应用侧执行及可见结果 |
| --- | --- |
| `speedMode` / `steeringMode` | 速度 0/1/2，转向仅 1/2，改 `0x31D` 并做掉电提交。失败恢复旧位；界面反馈分别来自 CAN0 `0x31A/0x31B`。 |
| `cabinFan` / `ptc` / `headLight` / `rearLight` / `forkMonitor` | 改 B0 持续位。PTC 分支回显，其他几个会同步主界面命令镜像；前大灯反馈还有独立 `headLightStatus`。 |
| `wheelCentering` | 整数 1 触发 B3.bit0 约 2 s，置位/归零同时更新缓存和即时 POST。 |
| `heightPreset1`–`heightPreset5` | 进入属性分支触发 B1 对应位约 1 s，置位/归零各即时 POST。 |
| `oneTouchLeveling` / `heightPositioning` | 一键水平 1 s，0 可主动清除并移除待复位项；高度定址停止进入分支发 1 s 脉冲，周期列表中的同名项取独立设置槽。 |
| `horizontalStopSetting` / `softwareEnable` | 分别改 B1.bit7 和 B7.bit0，前者持久化，后者保留于本次进程的帧缓存。 |
| `disableCardSwipe` / `displayLogo` / `tempCardSwipe` | 三者保存设置和缓存；临时刷卡还额外发送一次 `0x4D1`。应用应答与总线效果分别核对。 |
| `screenBrightness` / `language` / `volume` | 亮度 0–100，写 sysfs 时为 `5 + floor(250×(pct/100)²)`；桥启动另每 2 s 补写，最多 15 轮。语言持久化；音量只写 `settings.warningSound`。 |
| `totalMileage` / `totalWorkHours`、`confirmMaintenance` / `clearMaintenanceAlert` | 调用状态管理器确认提交。显示工时编辑不改变累计工时口径，保养确认按累计节点推进。 |
| `autoSetDateTime` / `timezoneIndex` / `twentyFourHoursFormat` / `systemDate` / `systemTime` | 设置保存、本地时区或 NTP 应用、格式切换和手动设时，见 §12。 |
| `driveSettings.*` / `pumpSettings.*` | 单项异步 PDO，源见 §10。 |

`Refresh0x31cFrame` 同时将 24 位累计工时和里程发给 Stub。IPC JSON 有 `version=1/session/seq/work_hours/mileage`，启动会话 ID 为随机 UUID，序号按发送尝试递增。首次、变化或约 10 s 保活发送；失败不推进成功基线。Stub 接受新会话，同会话只接受更大的序号。其 DTP 路径使用按本地接收时间判断仍新鲜的 30 s 数据窗口，将工时与里程上报为 Nu0011、Nu0012。见 `vehicles/forklift/skes_qt_bridge.cc:2729`、`:2750`、`:2796` 和 §5 的 Stub 源码。

<a id="pdo"></a>
### 10. VCU PDO 读写状态机

#### Wire 与队列

| 字节 | CAN0 标准 `0x111` 请求 | `0x222` 应答 |
| --- | --- | --- |
| B0 | 0 写、1 读 | 回送 cmd |
| B1 | 参数地址 1–70 | 回送 addr |
| B2–B5 | 小端 U32，读请求填 0 | 读回实际小端 U32 |
| B6 | 0 | 当前解析忽略 |
| B7 | 第一帧 1，50 ms 后第二帧 0 | 写回 0 为 ACK，非零为 NACK；读回直接取数值 |

`VcuPdoManager` 在 libev 主线程维护当前操作和队列。写插入首个待执行后台读之前，执行中的操作不会被抢占。操作回到 Idle 后立即尝试派发下一项。页面 query 立即回复缓存，并尝试排入 14 个驱动项或 56 个泵项后台读。忙时跳过当次批次，等待页面再次触发。公开 `QueueRead` 可排交互读，但当前生产 Qt 查询用缓存和后台读。工厂初始化的上电全参数多轮读调用处于注释。见 `can/can_handler_factory.cc:17`、`vehicles/forklift/vcu_pdo_manager.cc:234`、`:461`、`:528`、`:553`、`:573`、`:600`。

```mermaid
stateDiagram-v2
    [*] --> Idle
    Idle --> WriteFrame2: 发送写首帧
    Idle --> ReadFrame2: 发送读首帧
    WriteFrame2 --> WriteAck: 50 ms 后开门并发写次帧
    WriteAck --> ReadFrame2: ACK 0，开始读回
    WriteAck --> WriteFrame2: 首次写等待超时
    WriteAck --> Idle: NACK 或写重试耗尽
    ReadFrame2 --> ReadAck: 50 ms 后开门并发读次帧
    ReadAck --> Idle: 读应答，更新缓存
    ReadAck --> ReadFrame2: 交互读首次超时
    ReadAck --> Idle: 后台超时或交互重试耗尽
```

- 交互写、读和写后读回各等待 300 ms，阶段首次超时可重发整组双帧。后台只等 150 ms，超时即处理下一项。写 NACK 或写阶段重试耗尽回旧值、发送失败应答和回滚通知；已获写 ACK 但两次读回都超时，缓存目标值并以成功完成。独立读重试耗尽为失败。发送函数的本地返回值不参与状态推进，等待超时负责处理无应答。
- 接收端 `ForkliftCanHandler::onFrameReceived` 比较 raw ID `0x222`、长度 ≥8，上游接收器拒绝超过 8，生产输入因此要求 DLC=8。车型回调当前忽略 channel。扩展标记会改变 raw ID。匹配 cmd/addr 的首帧进入单槽、关闭门控并触发 `ev_async`。定时器在同一把门控锁下查询该代次的槽，已入槽优先交给 async。主线程消费时再次检查 generation、地址和状态。线上无事务序号，前一次同 cmd/addr 的延迟应答若进入新窗口仍可能被接收。见 `can/can_receiver.cc:154`、`can/can_handler_factory.cc:25`、`vehicles/forklift/vcu_pdo_manager.cc:170`、`:195`、`:214`、`:275`、`:394`、`:403`、`:483`。
- 叉车 Qt 单项提交按 `msg_id` 等最终 response。DataEngine 普通值须可精确表示为 U32，21–25 高度项对外为米、线上为整毫米。桥把米转到毫米后允许与整数字的偏差不超过 `1e-6` mm。叉车 Qt 的高度写入口限 0.001–14 m，并有 0.05 mm 的取整容差，QML 以 mm 显示。普通回读超出 0–2147483647 时 Qt 拒绝更新，还需满足各输入字段的界面限制。Qt 3 s 本地等待结束放行客户端队列，不取消 DataEngine 在途操作，也不主动回滚乐观值。见 `vehicles/forklift/skes_qt_bridge.cc:1720`、SKES 根 `skes-ui/skes-main_fork-lift/VehicleController.cpp:2037`、`:2113`、`:2179`、`:4450`。
- 控制请求混装时，PDO 入口可先发已累计的普通结果。后置普通项仍进入控制循环，异步标记 `can_rc=-99` 若保持到末尾，后置项的同步结果可不发。后置错误覆盖该标记时还可能额外发送同 ID 同步包。驱动/泵页采用一项 PDO 写一条请求，页面 2 s 定时 query，编辑时可暂停。全无应答时按 50+150 ms 估计后台驱动约 2.8 s、泵约 11.2 s，尚需加调度耗时，期间重复发起的批次可因 busy 被跳过。见 `vehicles/forklift/skes_qt_bridge.cc:1694`、`:1764`、`:1886`。[PDO 中文语义、状态与时间证据](history/2026-11-25/06_vcu_pdo_manager.md)

<a id="persistence"></a>
### 11. 掉电恢复、里程、工时与 RFID

#### 三个文件的用途

| 文件 | 生命周期 |
| --- | --- |
| `/tmp/realtime_status.json` | 启动复制模板，读取后由状态管理器维护内存树。运行态字段通过快照查询或推送。 |
| `/tmp/SensorStatus` | Modbus 启用并初始化成功时预填键；状态定时器每 5 s 处理 CAN 通用映射和 Modbus 的传感器时效。以单调整秒 `>30` 判过期，保留旧文件已知键并重置离线，坏 JSON 则重建。 |
| `/data/forklift_persistent.db` | SQLite 表 `persistent_state`，单行 `id=1`、`payload TEXT` 为完整 JSON。旧 `/data/forklift_persistent.json` 用于首次迁移。路径取 C++ 编译期定义，profile 的 `persistent_file` 是遗留字段。 |

`PersistentStateStore` 首次 Load/Save 延迟初始化，在实例锁内用 `READWRITE/CREATE/FULLMUTEX` 打开数据库。初始化后各次 Load/Save 重新建立连接，并设置 busy timeout 5000 ms 和 `synchronous=EXTRA`。每次写入运行 `BEGIN IMMEDIATE → UPSERT → COMMIT`，失败尝试回滚。代码没有显式指定 journal 模式，设备的实际模式及文件系统行为需要现场核对。见 `core/persistent_state_store.cc:29`、`:78`、`:116`、`:172`、`:230`、`:240`。

| 迁移时发现 | 启动处理 |
| --- | --- |
| 无数据库行、无旧 JSON | 写入空对象并回读核验。 |
| 无行、存在旧 JSON | 完整解析对象，提交并回读，与输入对象等值后删除旧文件。尾随空白允许，拼接另一个对象或其他残留拒绝。 |
| 已有有效行、无旧 JSON | 直接使用有效行。 |
| 已有有效行、仍有旧 JSON | 两份对象等值才清理旧文件，覆盖上次提交后未成功删除的情况。冲突、旧文件损坏或操作失败报错并保留旧文件。 |
| SQLite 无法打开、已有行坏、旧文件清理失败 | 初始化失败，实例保留可重试状态。管理器构造的异常使主程序退出。 |

Qt 桥和状态管理器各自读完整对象、合并本模块字段后更新单行。桥保存密码、速度/转向档、水平停止、亮度、语言、LOGO、刷卡及时间设置。状态管理器保存总里程、显示/累计工时、RFID 最近记录与历史和保养节点，单次里程和单次工时从模板初始化。旧数据缺有效累计工时时以显示工时回退。旧 RFID 有单条记录但缺数组或数组类型不符时可合成一条历史。外层 `g_persist_file_mutex` 把同进程两个模块的读改写串行化。启动设置加载会同步缓存、尝试应用时区/NTP/亮度并回写规范值。密码字段沿用明文存储。管理器构造和桥初始化各有掉电读取失败分支。见 `main.cc:269`、`core/realtime_status_manager.cc:2814`、`:2865`、`vehicles/forklift/skes_qt_bridge.cc:943`、`:974`、`:2863`。

`SensorStatus` 的原子写由 `atomic_file::Write` 完成，先写同目录临时文件、同步并关闭，再 rename，最后尝试同步目录。提交前错误返回 false，rename 成功后目录同步问题记诊断。它是在线状态文件的辅助路径，SQLite 有自己的事务。见 `core/atomic_file_utils.h:59`、`:98`、`core/realtime_status_manager.cc:1923`。

#### 积分、编辑和保养

`AccumulateCountersLocked` 使用 `steady_clock`。每次先以共用上次积分时间为左端，将各计数的右端截在所需信号中最早的 `last_seen + 30 s`，然后推进公共左端。收帧先结算旧状态再更新新样本，周期计时器每秒也使用同一入口。重连不会补记断流时长，手动设墙上时钟不会改变有效时长。

| 计数 | 条件与结果 |
| --- | --- |
| 总里程、单次里程 | 车速有效且 >0.01 km/h，每段按 `speed × seconds / 3600` 计。3.6 km/h 的样本在断流有效期内最多贡献约 0.03 km。 |
| 显示总工时、累计总工时、单次工时 | BCM 钥匙为 ON，BMS 充电模式 0，两源均新鲜；同一时长累加三项。退出使能可立即保存。 |
| 三个 MCU 工时 | 行走/油泵状态机等于 3、转向 HMOE=1，各用自己的时间戳；启动从 0 开始且未纳入掉电字段。 |
| 手动校正 | 有限非负值才接受，总里程/显示总工时在提交成功后换内存与版本页镜像。显示总工时的修改独立于累计和保养，单次统计也继续累计。 |
| 保养 | 首个节点 300 h，此后每 1200 h。达到节点先置 pending 和故障类型 8（码 8000），保存失败时保留内存提示并等待后续保存。用户确认将节点推进到严格大于当前累计工时，确认提交失败时恢复旧 pending 与节点。 |

日期显示每秒用本地墙钟生成，周期保存首次 5 s、之后 60 s。即时保存点包括信号条件切换导致退出整车工时计数、保养触发/确认、设置修改、有效刷卡和匹配的下电结算。纯断流时积分在有效期停止，单凭过期不会走工时退出即时保存。周期回调即使保存失败也可输出保存摘要，需要结合 SQLite 错误或落库数据确认提交。见 `core/realtime_status_manager.cc:794`、`:2906`、`:2945`、`:3034`、`:3052`、`:3114`、`:3146`、`:3160`。

#### RFID 解锁与下电结算

1. CAN1 `0x4D1` 每个 DLC≥5 的记录更新 `sequence`、卡号、心跳和工作/故障状态。工作位 0→1、故障为 0 且 UID 非全零时，产生有效解锁。已有活跃会话时，实时卡号和解锁时间可能更新，第一份计时会话和已存记录仍保留。
2. 新会话记录显示时间、卡号、零时长和单调起点，历史只留最近 100 条，即时尝试落库。保存失败的内存数据可由之后的周期保存重试。重启恢复历史和最近记录，运行中的计时会话依靠新有效解锁边沿重新建立。
3. CAN0 `0x18FE7C03` 的首个 0 或 1→0 到来，若有会话则按单调差值结算整秒，历史索引与卡号匹配时更新记录并保存。下电路径继续清上一次异常下电故障并经桥走 io_mng 关 SoC，包括没有有效会话或记录不匹配的情况。连续 0 不重复发送。详见 §12 的回执、事件及供电更新。

入口见 `core/realtime_status_manager.cc:1193`、`:1210`、`:1258`、`:1654`、`:1697`。[RFID 与保养联调](../interfaces/qt/RFID刷卡历史与保养提示.md) · [掉电文件及逐函数核对](history/2026-11-25/07_persistent_state.md)

<a id="services"></a>
### 12. GPS、蜂窝、平台会话和 MCU

#### 读状态的链路

| 状态 | 生产、超时和消费方 |
| --- | --- |
| GPS | GPS SUB 收 `location_info`，经纬度须齐全、有限且在地理范围，卫星数转整数后不可为负。经纬度同时为 0 或解析失败时立即置 3，单项为 0 可接受，其他有效坐标置 1。天线字段保留在全局结构中，GPS 在线位按坐标判断。250 ms 轮询唤醒，在线断流达到 30 s 后失效。不可恢复接收错误会置离线并退出。`UpdateLocation` 同步全局和状态树中的坐标、卫星数及图标。见 `main.cc:565`、`:589`、`:628`、`core/realtime_status_manager.cc:3015`。 |
| TCP 可达性 | 固定目标 `8.8.8.8:53`，非阻塞 connect，poll 参数 1000 ms，完成后按约 5 s 间隔探测。原子值 1 可达/3 不可达，由通用消息落入 `statusIcons.networkSignal`。普通消息静默时该字段可保持旧值。见 `main.cc:113`、`:146`。 |
| 蜂窝格数 | 38001 REQ 查询 `status.network.cellular`，依赖 SIM、注册、数据在线和 CSQ，写 `chache.system.networkSignal`。由 libev timer 请求 worker 执行，再从 `ev_async` 主线程写入。 |
| 平台会话 | SDK 11215 请求、11216 订阅的 MQTT 会话指标写 `chache.system.platform_connection`。Qt 的 BMS 页分别使用蜂窝格数和平台连接值，信号 1–4 格时显示平台连接图标。 |
| MCU 控制电压 | 固定 38000，一次 REQ 读取 `status.io[]` 中 `dev="mcu"` 的 `params.mcu_pwd_volt`。有效非负数取 `round(mV/100.0)/10.0` V，写 `chache.bmsData.controlVoltage`。失败保留上一成功值，默认 0.0。发送/接收各设置 7 s 超时，默认查询完成后再等待 5 s。 |

#### 蜂窝格数与平台在线各自怎样更新

`chache.system.networkSignal` 表示蜂窝格数，`chache.system.platform_connection` 表示 SDK 默认平台的连接状态，`statusIcons.networkSignal` 表示固定 TCP 目标的可达性。遇到网络图标异常，先按以上状态路径定位产生数据的进程。

`QueryModem` 用 JSON `{"ts":<epoch_ms>,"status":{"network":["cellular"]}}` 提问，常规 worker 查询超时参数 1000 ms。SIM 明确缺失时为 −1 格，未注册或未数据在线时为 0 格，注册值 1/5 且 `network_online=1` 时按 CSQ 1–7、8–14、15–19、20–31 映 1–4 格，CSQ 为 0 或未知时为 0。断线时计时周期调至 `min(配置周期, 1 s)`，连接后回默认 5 s。快照变化与格数变化分别去重。见 `core/network_status_query.cc:81`、`:218`、`:301`、`:373`。

固定的 `rtms_sdk` 提交中，`modem_mng_v2` 发送数字 `register`、`network_online` 和 `sim_present`。v2 的 `register=1` 在 WAN 在线或原始注册为 1/5 时成立，`network_online` 取 v2 自身的 WAN 探测状态。旧 `modem_mng` 的状态生成器发送字符串 `register` 且缺 `sim_present`，该格式在 DataEngine 的整型转换处触发解析错误，连接字段维持默认 false，显示为 0 格。两种格式即使使用同一端口，结果也不同。见对端 `apps/modem_mng_v2/src/modem/modem.c:418`、`:1751`、`apps/modem_mng/nanomsg_process.cpp:79`，应用 `core/network_status_query.cc:191`、`:329`。

平台消息为 `[u8 topic_len][topic][本机 u32 JSON_len][JSON]`，topic 固定 `/stub/network/metric`，正文须等于报文剩余长度。更新端要求 `type=status/action=broadcast` 和 `data[]`，单项格式错误拒绝整包。仅默认 forwarder 的有效 TCP/MQTT 指标影响会话。MQTT connected 置 1，MQTT connecting/disconnected、TCP connecting/disconnected 或默认地址变化清旧连接。TCP connected 刷新已匹配指标的本地接收时间，同一广播按条目顺序应用。首次约 500 ms 请求，常规 10 s 补请求，目标 180 s 未续期则归 0。非超时/中断类 socket 错误进入立即清零和间隔 5 s 重建的路径。见 `core/stub_network_metric_client.cc:54`、`:84`、`:147`、`:213`、`:344`。

SDK 的 SCP 适配器收到指标请求时可以重播自身保存的最后一项指标。DataEngine 用本地接收时刻续期，不比较广播里的 `ts` 或 `msg_id`。因此反复收到同一有效 MQTT connected 缓存可使在线值超过 180 s，该阈值约束的是本地有效报文的间隔。见 SDK 根 `erk-plugins/plugins/scp-adapter/can-data-link.c:3516`、`scp-adapter.c:6260`，应用 `core/stub_network_metric_client.cc:178`、`:379`。

#### MCU 电压的两级缓存

MCU 电压请求在固定 RK3576 对端的 USB 构建中，从 io_mng 的异步刷新缓存作答。MCU 信息约每 5 s 发起刷新，缓存未就绪时 `status.io` 可为空，回复路径未用样本年龄筛掉缓存值。应用按 JSON 内容更新，并在无有效电压时保留自身上一成功值，两个进程各自有缓存。见对端 `apps/io_mng/src/cmd/cmd_sts_req.c:1`、`:916`、`:1254`、`:1342`，`cmd_sts_req.h:12`。

#### Linux 设时、MCU RTC 与其他校时来源

`TryApplySystemTime` 用当前本地钟补齐未提供的日期或时间，校验 1970–2106、时分、AM/PM、归一化后日期和 U32 epoch 上限，秒按 0 填充。设置 Linux `CLOCK_REALTIME` 成功后，以 tag 100 异步发 MCU RTC UTC 秒。手动设时回执反映本地钟设置。时区 0–70 经 `/etc/localtime` symlink 和进程 TZ 应用，链接失败仍可改变进程 TZ。NTP 设置经脚本启停 chronyd/ntpd，`posix_spawn` 后同步等待，当前不检查脚本退出码。SKES 根安装脚本在识别叉车后可重命名相关脚本，PTP 调用处于注释。见 `vehicles/forklift/skes_qt_bridge.cc:603`、`:735`、`:752`、`:777`、`:855`、`:880`，SKES 根 `skes-scripts/install.sh:441`。

固定对端源码还有独立时钟写入路径。io_mng 在有效 RTC 的本地年份为 2023–2098 时可一次性回灌 Linux。GPS 有有效经纬度和时间戳且与当前墙钟相差至少 2 s 时可触发一次同步。SDK RCPv4 可按云端回包和自身差值门限设 Linux 时钟。Stub 在网络连接或本地校时标志条件成立时，从周期定时器将当前 Linux 时间转发给 MCU，首轮 60 s、其后 600 s。上述路径各自有门槛，均未读取 DataEngine 的 `autoSetDateTime`。因此排查跳时时需要区分写入来源与时序。见 `rtms_sdk` 根 `apps/io_mng/src/io_mng/io_mng.c:700`、`:757`、`:823`，SDK 根 `erk-core/rcpv4/rcpv4-cmd-time.c:59`，Stub 根 `stub-sany-forklift.c:2777`。[历史时间与 RTC 排查](../troubleshooting/time-sync/io_mng_mcu_rtc_sync_analysis.md)

#### 关 SoC 命令、回执与异常事件

电源位下电路径以 tag 105 发 16 B 指令，12 B 头含 pid、tag、cmd_idx=0、cmd_len=4，首个载荷字节为 EN。26008 发送、16008 回执、48000 事件。桥按 tag 及长度提取 ACK 并记录，未按 PID、命令序号或另一发送状态关联，0 表示 MCU 接受。事件码 20 经 `OnIomngEvent → SetPowerOffAbnormalFault(true)` 生成 `INERR001`，叉车 Qt 正常关机界面消费 `vcuPowerCmd`。下电发送失败后同一 0 值不自动重发。由于 CAN 在进入 libev 前启动，首条有效电源帧也可能在 loop 运行前触发发送。固定 io_mng 提交的 USB 命令分支处理 tag 105，`RK3576_GANGJI` 的替代解析分支仅接 tag 100。见应用 `main.cc:495`、`:552`、`vehicles/forklift/skes_qt_bridge.cc:629`、`:660`、`:701`，对端 `apps/io_mng/src/cmd/cmd.c:108`、`:208`、`:240`。[下电接口](../interfaces/qt/下电关SoC_UI对接.md)

<a id="compatibility"></a>
### 13. 通用订阅、Modbus 与状态 REP

#### 普通消息和告警

两个 `NanoSubscriber` 分别接 19226 与 5555，后者只接字节首部匹配 `alarm` 的消息。工作线程用 250 ms 接收超时。每个 payload 经 `TrimToJsonBody` 截取 JSON，在解析后持状态锁按 `data[].source` 路由，写目标为已有键。两条入口也都可将 TCP 探测缓存投影到 `statusIcons.networkSignal`，无有效 JSON 对象也可走该投影。类型异常由订阅线程捕获，前面已直接写入的 AEB、DMS、声光状态保留，雷达和 USB 要等整个数组循环完成才写。普通/告警订阅遇不可恢复收包错误会退出，本版无主循环重拉。见 `core/nano_subscriber.cc:20`、`:76`、`core/realtime_status_manager.cc:2207`、`:2364`、`:2483`。

| source | 更新 |
| --- | --- |
| `aeb` / `dms` / `sound_light_alarm` | 文本去首尾空白、转小写，代码值为 disabled=1、normal=2、triggered=3。AEB 状态缺失或文本未知可回退 `alarm.trigger`，布尔真 2/假 1。状态字段类型错误可中断该包。 |
| `radar` | 从首个数据项 x/y 算距离。0 为 255，非零且 <1 m 为 3，1 至 <6.6 m 为 2，其他为 1。当前速度门控和自动超时清空在此路径无执行代码。 |
| `usb` | inserted/removed 映 1/2，未知 0，按候选键写；叉车模板当前缺 USB 键。 |
| BSD / GPS | 通用旧分支处于注释或禁用块，生产 BSD 走 CAN 聚合、GPS 走单独 SUB。 |

`alarm_models.h` 的若干结构、状态 helper 与 `payload_printer.h` 是兼容/诊断工具，当前通用路径实际引用 JSON 截取 helper，状态映射从业务分支查。详见 `core/alarm_models.h:87`、`core/realtime_status_manager.cc:2199`、`:2347`、`:2360`、`:2483`。

#### 可选 Modbus、配置与在线状态

- `modbus_enabled=true` 时先查 JSON，再查 SQLite `sensor_config`，用首份非空结果，各来源不做合并。当前发布 JSON 为空，随包 DB 无业务表，只翻开关会在装配阶段退出。数据库读取的列不含 `slave_id/port/offset_value`，三个默认值均为 0，DB 映射因此按逻辑通道 0 匹配。示例 `config.json`、默认 loader 及旧 CAN loader 都有源码，但生产各自只走已经选择的 file/DB 或 CAN 文件 loader。
- `ComCallback` 从 `ev_userdata` 定位 `ClientManager`，按 watcher fd 找逻辑通道。每个完整 `ModbusFrame` 为 16 B，偏移 0/1 为从站/功能码，2/4 为本机 U16 地址/数量，6–7 保留，8–15 为数据。按完整结构拆批、余尾忽略。
- 状态匹配用寄存器地址，并在 `slave_id=0` 时对逻辑 port，其他值对帧从站。功能码、`read_quantity`、`data_type` 不参与此生产值计算。载荷按覆盖字节大端拼、右移位偏移低三位、掩取位宽、比例换算并四舍五入到两位小数。输出按 CAN 通用映射的旧分区规则落入已存在字段，解析成功即添时效信息；默认叉车模板缺这些通用分区。
- 燃油剩余时间拼装另追踪日/时/分的数值变化，分钟变化时要求三个变化时点均距当前 <60 s。按上限 99/23/59 生成 `day×10000 + hour×100 + minute`，可直接创建 `vehicleStatus.remainingFuelGenerationTime`。重复的日/时样本可刷新通用时效，专用变化时间保持原值。
- `/tmp/SensorStatus` 在启用 Modbus 且装配成功时先以配置名初始化为 0。随后两个 profile 分支都注册 5 s 检查器，先将旧文件已有键置 0，再将解析时长的截断整秒不超过 30 s 的项标 1。通用 CAN/Modbus 映射即使缺状态树落点也可记录在线。见 `main.cc:157`、`:300`、`core/realtime_status_manager.cc:1788`、`:1908`、`:1923`、`:1963`。

见 `core/config_loader.cc:23`、`:131`、`:193`、`core/subscriber.cc:110`、`core/data_parser.cc:12`、`core/realtime_status_manager.cc:1808`、`:1923`。[配置项、字段范围和加载器索引](history/2026-11-25/09_config_ipc.md)

#### 可选状态 REP

`core/status_request_server.cc` 编入主目标，当前 `main` 未调用其 `Start`。头文件 16011 为示例地址。启用的宿主可传入 bind URL 并查询整树（空文本或 `__ALL__`）、`keys`、`prefix:*` 或单路径。响应把状态树与另行取得的 GPS 快照合并，两份快照可能来自不同采样时刻。REP 的 `locationStatus` 按 `antenna_valid` 派生，与坐标判定的 `gpsStatus` 口径不同。路径支持前缀和从扁平结果回退查数组叶子。回复走事件循环中的阻塞 `nn_send`，初始化未设置发送超时。当前 Qt 主动查询走桥接 `HandleQuery`。见 `core/status_request_server.cc:34`、`:77`、`:98`、`:224`、`:237`。

<a id="diagnostics"></a>
## 五、专题详解与设备排障

<a id="scenarios"></a>
### 14. 典型业务链路

| 场景 | 从输入追到输出 |
| --- | --- |
| 上电有进程但 Qt 还没状态 | `sep.ini → run.sh → main → CAN 握手 → 0x18FE7C03/DLC≥1 → HasReceivedCanFrame → BuildAndPublishStatus → relay → updateFromJson`。用 CAN0 首个电源帧和 relay 首次全量包确定等待位置。 |
| Qt 请求切换转向档 | `cmd_control/steeringMode → HandleCmdControl → SetPersistentByteMask → SQLite 提交 → 0x31D.B3[2:1] → VCU → 0x31B.B0[3:2] → chache.mainScreen.steeringMode → Qt`。对照消息外层 `ts` 和实车抓包记录。叉车 Qt 等待匹配的 VCU 反馈最多 2500 ms，见 SKES 根 `skes-ui/skes-main_fork-lift/VehicleController.cpp:713`、`:3506`、`:4735`。 |
| Qt 修改泵的高度地址 1 | `pumpSettings.heightAddress1Height → 米转整毫米 → QueueWrite(addr=21) → 0x111 双帧 → 0x222 写 ACK → 读回 → 缓存和应答毫米转米 → Qt/QML 显示毫米`。设备返回实际值优先，写已确认且读回耗尽时回目标值。 |
| BMS 或 BCM 故障出现 | `0x0CFF8003 或 0x18FD0291 → UpdateBmsFaults/UpdateBcmFaults → RebuildFaultList → faultInfo 属性及字符串 JSON → Qt 故障列表`。检查 BMS 总等级与细分位、BCM 循环码刷新及墙钟是否已校准。 |
| 刷卡后正常下电 | `CAN1 0x4D1 有效上升沿 → 历史追加和即时保存 → CAN0 0x18FE7C03 变为 0 → 结算时长和保存 → tag 105 → io_mng/MCU`。另查 16008 ACK、48000 异常事件和下一次启动恢复。 |
| 蜂窝有信号但平台不在线 | `modem 38001 → networkSignal` 与 `SDK 11216 → platform_connection` 分别追踪。Qt 按两属性显示，检查 SDK 指标选中的协议、地址、默认端点和最近有效时间；TCP 探测值另有其状态分区。 |

<a id="limitations"></a>
### 15. 实现边界与故障定位

`run.sh` 启动时检查 `/tmp/vde_log_enable` 或脚本同目录 `vde_log_enable`，启用后把 stdout/stderr 追加到 `/tmp/vehicleDataEngine.log`。SIGUSR1 可运行时切换 CAN 逐字段日志；查看冷启动要用脚本同目录标志。两级控制分别决定输出目标和字段详细度。日志时间中的 `BootMs` 是启动后单调毫秒，可与 wall-clock 字段分别比对。

| 设备现象 | 排查到哪一步及已确认的边界 |
| --- | --- |
| SEP 反复退出 | 查 profile 路径/类型、状态模板、SQLite 初始化、工厂键和 CAN 映射。分清缺模板但存在旧启动副本，与状态管理器无法构造。 |
| 开机有查询应答、状态包静默 | 优先查 16002、CAN0 电源 ID、DLC 和首包门控。应用能 connect 表示本地端点登记。 |
| 某字段静止或数值偏差 | 逐项核对通道、raw/规范化 ID、DLC、位序、缩放、状态路径和 Qt 属性。VIN 第三段才触发拼接，已有分段标志未按批清空；BCM 老循环码须等后续 BCM 帧淘汰。 |
| UI 请求已成功但动作或实际值不同 | 区分本地配置应答、下一次 CAN 周期、本地发送结果、VCU 实际反馈。脉冲归零依赖 100 ms 调度 tick，500 ms 帧会采样此时缓冲。主循环延迟时结合抓包比较实际高电平。 |
| PDO 显示回滚、反复超时或命中异常 | 校验标准 `0x111/0x222`、第二帧前后的回包时点、cmd/addr、通道、DLC。接收工厂忽略通道，读回应答无线上代次，Qt 本地 3 s 超时后应用请求仍可能完成。 |
| 重启计数、亮度或 RFID 结果与预期不符 | 查最近一次成功提交、SQLite/旧文件冲突、工时与保养口径、已恢复设置和当前 sysfs 可写性。亮度写接口没有读取硬件反馈。SQLite 事务测试和板载实际掉电分别取证。 |
| 信号格为 0、平台图标看不到 | 先核对设备启用的 Qt 目标、38001 回包类型及 `sim_present/register/network_online`，再看 SDK bind 方、广播状态和 Qt 的 1–4 格可见条件。 |
| Qt 时间正确但重启变更 | 分别查 Linux 时钟、时区链接与进程 TZ、chronyd/ntpd、GPS/云端校时、tag 100 和 MCU RTC 回灌。设置应答只涵盖其应用侧路径。 |
| 关闭时等待较久 | 对照 MCU/modem I/O 超时、同步 SQLite、NTP 子进程等待与各线程 join。SIGTERM 只触发主循环退出，进行中的工作仍可能需要返回。 |

[CAN 台架用例](../validation/叉车CAN帧测试用例.md) · [PDO 台架用例](../validation/叉车PDO参数读写测试用例.md) · [历史详细核对结果及板端验收项](history/2026-11-25/11_核对与工单.md)

<a id="verification"></a>
### 16. 核验与测试入口

| 核验范围 | 本文证据 |
| --- | --- |
| 源码静态 | 核对固定提交和相关路径工作树。对照 CAN 接收与状态、Qt/PDO、存储和外部服务的调用与边界，按实际代码修订本报告。逐项比对 36 个 CAN ID/通道/最小 DLC、70 个 PDO 地址/名称/定义行、273 个模板字段/默认值/定义行、53 个自有 C++ 文件及其索引行数。Graphify 的临时索引用于辅助调用定位。 |
| 2026-12-01 主机重跑 | **33/33 通过。** 按应用 CMake 场景清单重新编译并逐项执行 22 个生产实现回放、6 个 SQLite 存储场景、3 个 SDK 指标场景，另运行 CAN 去重和 CAN 字段日志测试。主机使用仓库归档编译的 nanomsg 1.1.5、libev 4.33、libuuid 1.0.3 和主机 SQLite。 |
| 生产回放隔离 | 回放源码已拦截 CAN 发送、系统设时，并把掉电路径指向临时目录。本次另用临时链接包装隔离 `/etc/localtime`、NTP 脚本、背光 sysfs，将 io_mng 和工时 IPC 改接测试进程的 inproc 地址。该证据验证应用逻辑、回执和状态变化，在这些边界使用模拟结果。 |
| 补充主机样例 | 额外用原解析函数运行 v2 数字 `register`、旧版字符串 `register`、明确无 SIM、MCU 11729 mV、空缓存响应五个输入。确认 v2 样例连接、旧格式不连接、无 SIM 单独识别、有效电压为 11.7 V、空数组无有效电压。结构体静态断言确认主机 CAN RX/TX 各 20 B、Modbus 16 B。样例使用固定 JSON，无实际 modem 或 MCU 收发。 |
| 两端 CAN ABI | 使用固定提交 io_mng 和 DataEngine 的实际头文件，主机和 RK3576 工具链均通过两个方向的大小及成员偏移静态断言。主机字节样例分别用对端扩展电源帧和应用标准 PDO 帧复制验证 ID、DLC 和载荷。AArch64 只编译样例对象，板端传输仍需实测。 |
| RK3576 交叉构建 | 以本机应用 Makefile 将主程序编译到临时目录。退出码 0，`file` 确认为动态链接 AArch64 ELF。动态依赖含 libev、SQLite、OpenSSL 3、libuuid 和 C/C++ 运行库。出现 `updated`、`velocity_x`、`velocity_y`、`print_if` 四个既有未使用项告警。OpenSSL 3 是本机 SDK 链接结果，正式根 CMake 的包要求见 §3。 |
| 根 CMake 与整机 | 对固定提交的临时 Git 归档配置，停在 `skes-ui/skes-main_default/CMakeLists.txt:51`，主机无 `Qt5Config.cmake`。整包构建、CTest 全仓执行、安装、实车总线、设备设时和真实掉电没有完成实测。本文保留相关静态契约及测试边界。 |

22 个生产回放场景与应用 `CMakeLists.txt:177` 对齐，分别为 `platform`、`nano`、`utf8`、`vcu31b`、`wheel_angles`、`wheel_controls`、`one_touch_leveling`、`pdo`、`time`、`counters`、`normal`、`status`、`maintenance`、`gps`、`persistent_fresh`、`persistent_db_unavailable`、`persistent_migration`、`persistent_migration_invalid`、`persistent_runtime_failure`、`persistent_migration_conflict`、`persistent_rfid_immediate`、`persistent_save_interval`。同基线的早期主机运行和每个场景的证据详见 [2026-11-25 回放记录](history/2026-11-25/10_build_validation.md)。

| 源码测试与工具 | 入口 |
| --- | --- |
| 去重及字段日志 | `tools/can_dedup_unit_test.cc` 对应直接运行的构建目标；`tools/can_field_logging_test.cc` 是独立源，当前未注册 CMake/Makefile。 |
| SQLite | `tools/persistent_state_store_test.cc`，Linux GNU/Clang 注册 6 个 `persistent_state_*`。 |
| SDK | `tools/stub_network_metric_test.cc`，协议、transport 与 recovery，后两组使用链接故障注入。 |
| 生产回放 | `tools/dataengine_safety_test.cc`，Linux GNU/Clang 且启用叉车时注册 `dataengine_*`，直接纳入生产实现。含 CAN 和 `clock_settime` 包装，独立运行含生产初始化的场景前要核对时区、NTP 与背光调用所在环境。 |
| 联调与生成 | `skes_qt_bridge_tester`、`can_tester`、`generate_can_data`、`network_test` 对应 Qt 协议、原始命令、CAN 输入、modem 查询；`tools/udp_client.cc` 是未进应用 CMake 的独立工具源码。 |

<a id="pdo-table"></a>
### 附录 A. PDO 地址字典

以下逐项来自 `vehicles/forklift/vcu_pdo_manager.cc` 的 `kPdoParamTable`。属性全名为 `section.key`，缓存路径为 `chache.section.key`；地址 1–14 为 `driveSettings`，15–70 为 `pumpSettings`。所有表项当前标记可写，地址 21–25 的外部单位为米，其余用原始 U32。实际设备可接受的物理量和值域见 [驱动与泵 PDO 接口](../interfaces/qt/驱动与泵设置_PDO对接.md)。

| 地址 | Qt 属性 | 源码行 |
| --- | --- | --- |
| 1 | `driveSettings.maxSpeed` | 30 |
| 2 | `driveSettings.travelAccelStep` | 31 |
| 3 | `driveSettings.travelDecelStep` | 32 |
| 4 | `driveSettings.steeringTurnsSetting` | 33 |
| 5 | `driveSettings.acceleratorPedalMidpointSetting` | 34 |
| 6 | `driveSettings.acceleratorPedalMaxSetting` | 35 |
| 7 | `driveSettings.acceleratorPedalMinSetting` | 36 |
| 8 | `driveSettings.forwardMoveBufferPosition` | 37 |
| 9 | `driveSettings.forwardMoveStopPosition` | 38 |
| 10 | `driveSettings.rearMoveBufferPosition` | 39 |
| 11 | `driveSettings.rearMoveStopPosition` | 40 |
| 12 | `driveSettings.brakePedalMidpointSetting` | 41 |
| 13 | `driveSettings.brakePedalMaxSetting` | 42 |
| 14 | `driveSettings.brakePedalMinSetting` | 43 |
| 15 | `pumpSettings.liftMaxMotorSpeed` | 44 |
| 16 | `pumpSettings.lowerMaxOpeningCurrent` | 45 |
| 17 | `pumpSettings.attachmentMaxMotorSpeed` | 46 |
| 18 | `pumpSettings.forwardMaxMotorSpeed` | 47 |
| 19 | `pumpSettings.liftMaxHeight` | 48 |
| 20 | `pumpSettings.forkOneTouchLevelAngle` | 49 |
| 21 | `pumpSettings.heightAddress1Height` | 50 |
| 22 | `pumpSettings.heightAddress2Height` | 51 |
| 23 | `pumpSettings.heightAddress3Height` | 52 |
| 24 | `pumpSettings.heightAddress4Height` | 53 |
| 25 | `pumpSettings.heightAddress5Height` | 54 |
| 26 | `pumpSettings.weighCalibCmd` | 56 |
| 27 | `pumpSettings.weightSet` | 57 |
| 28 | `pumpSettings.pressureCalib` | 58 |
| 29 | `pumpSettings.raiseBufferDistance` | 59 |
| 30 | `pumpSettings.lowerBufferDistance` | 61 |
| 31 | `pumpSettings.liftMaxOpeningCurrent` | 62 |
| 32 | `pumpSettings.forwardMaxOpeningCurrent` | 63 |
| 33 | `pumpSettings.liftAccelStage1Step` | 64 |
| 34 | `pumpSettings.liftAccelStage1StopCurrent` | 65 |
| 35 | `pumpSettings.liftAccelStage2Step` | 66 |
| 36 | `pumpSettings.liftDecelStage1Step` | 67 |
| 37 | `pumpSettings.liftDecelStage1StopCurrent` | 68 |
| 38 | `pumpSettings.liftDecelStage2Step` | 69 |
| 39 | `pumpSettings.lowerAccelStage1Step` | 70 |
| 40 | `pumpSettings.lowerAccelStage1StopCurrent` | 71 |
| 41 | `pumpSettings.lowerAccelStage2Step` | 72 |
| 42 | `pumpSettings.lowerDecelStage1Step` | 73 |
| 43 | `pumpSettings.lowerDecelStage1StopCurrent` | 74 |
| 44 | `pumpSettings.lowerDecelStage2Step` | 75 |
| 45 | `pumpSettings.rearMoveMaxOpeningCurrent` | 76 |
| 46 | `pumpSettings.forwardMoveAccelStage1Step` | 77 |
| 47 | `pumpSettings.forwardMoveAccelStage1StopCurrent` | 78 |
| 48 | `pumpSettings.forwardMoveAccelStage2Step` | 79 |
| 49 | `pumpSettings.forwardMoveDecelStage1Step` | 80 |
| 50 | `pumpSettings.forwardMoveDecelStage1StopCurrent` | 81 |
| 51 | `pumpSettings.forwardMoveDecelStage2Step` | 82 |
| 52 | `pumpSettings.rearMoveAccelStage1Step` | 83 |
| 53 | `pumpSettings.rearMoveAccelStage1StopCurrent` | 84 |
| 54 | `pumpSettings.rearMoveAccelStage2Step` | 85 |
| 55 | `pumpSettings.rearMoveDecelStage1Step` | 86 |
| 56 | `pumpSettings.rearMoveDecelStage1StopCurrent` | 87 |
| 57 | `pumpSettings.rearMoveDecelStage2Step` | 88 |
| 58 | `pumpSettings.steeringWheelDampingCurrent` | 89 |
| 59 | `pumpSettings.oneTouchLiftSpeed` | 90 |
| 60 | `pumpSettings.vehicleNumber` | 92 |
| 61 | `pumpSettings.reservedParam3` | 93 |
| 62 | `pumpSettings.reservedParam4` | 94 |
| 63 | `pumpSettings.reservedParam5` | 95 |
| 64 | `pumpSettings.reservedParam6` | 96 |
| 65 | `pumpSettings.reservedParam7` | 97 |
| 66 | `pumpSettings.reservedParam8` | 98 |
| 67 | `pumpSettings.reservedParam9` | 99 |
| 68 | `pumpSettings.reservedParam10` | 100 |
| 69 | `pumpSettings.reservedParam11` | 101 |
| 70 | `pumpSettings.reservedParam12` | 102 |

<a id="references"></a>
### 附录 B. 逐函数、状态字段与历史资料入口

| 需要进一步追踪 | 同基线明细 |
| --- | --- |
| 生产及工具的逐函数源码行、接口声明 | [源码函数定义索引](history/2026-11-25/12_源码函数索引.md) |
| JSON 模板逐键类型与 Qt 投影 | [状态模板字段索引](history/2026-11-25/14_状态模板字段索引.md) |
| 主入口、CAN、实时状态 | [入口与生命周期](history/2026-11-25/01_main.md) · [CAN 收帧与工厂](history/2026-11-25/02_can.md) · [状态、帧位域和故障字典](history/2026-11-25/03_realtime_status_manager.md) |
| Qt、CAN 输出、VCU | [Qt 桥接](history/2026-11-25/04_skes_qt_bridge.md) · [CAN 发送与调度](history/2026-11-25/05_can_tx.md) · [VCU PDO](history/2026-11-25/06_vcu_pdo_manager.md) |
| 存储、网络、可选采集 | [掉电存储](history/2026-11-25/07_persistent_state.md) · [网络与 MCU](history/2026-11-25/08_network_mcu.md) · [配置和通用 IPC](history/2026-11-25/09_config_ipc.md) |
| 对端与验证 | [运行依赖](history/2026-11-25/13_运行依赖对照.md) · [测试证据](history/2026-11-25/10_build_validation.md) · [Qt 联调指南](../interfaces/qt/Qt联调指南.md) |
| 旧版实现和资料目录 | [历史源码分析](vehicleDataEngine_源码分析.md) 包含旧 JSON 掉电、旧 PDO 表和当时的接口口径。[工作区资料索引](../README.md) |

<a id="evidence"></a>
### 附录 C. 源码覆盖与证据对照

应用目录按 `git ls-files` 盘点共 126 项。同基线文件索引收录 43 个生产自有 C++ 文件和 10 个工具或测试 C++ 文件。已核对这些文件的行数，以及函数索引 391 条记录的行号范围和起始签名中的函数名。此项验证说明索引可定位到源码。行为核验以正文列出的调用链、消费方和 §16 运行记录为据。发布输入和辅助配置另有 6 项，构建和启动入口为 CMake/SEP 相关文件。56 个第三方头文件按依赖入口核对。其余为两个仓库配置文件和 6 个跟踪的预编译文件，本文的构建结果来自新编产物。

| 要核验的结论 | 查阅的源码或配置 | 本次能确定的范围 |
| --- | --- | --- |
| 哪些路径能从默认 profile 启动 | `main.cc:221`，`CMakeLists.txt:55`、`:79`，`profiles/forklift/vehicle_profile.json`，两工厂，SKES 根 `skes-ui/CMakeLists.txt` | 选项、工厂键、必需和可降级资源。确认默认 Modbus 关闭、REP 未启动、PDO 上电批读未装配、根默认 Qt 目标与叉车 Qt 对端独立。 |
| 收帧是否能落状态或形成回复 | `can/can_receiver.cc:147`、`:161`，`core/realtime_status_manager.cc:807`、`:1734`，`can/can_handler_factory.cc:25` | 36 个直接解析分支的输入范围与通用映射，核对首包门控、回调顺序和 PDO 单独分发。实车收帧及线束以设备抓包确认。 |
| Qt 一个字段从何而来 | `profiles/forklift/realtime_status.json`，`vehicles/forklift/skes_qt_bridge.cc:1958`、`:2150`，SKES 根叉车 Qt 的 `VehicleController.cpp:3304` | 273 个模板字段均定位至默认值和源码行，完整周期包 258 个不同属性。内存字段、主动查询与周期投影可能有名字、类型和发布条件差异。 |
| PDO 地址、线上的值和完成条件 | `vehicles/forklift/vcu_pdo_manager.cc:26`、`:275`、`:403`，`vehicles/forklift/skes_qt_bridge.cc:1694`，SKES 根叉车 Qt 的 `VehicleController.cpp:2113`、`:4450` | 70 个地址的映射、缓存和转单位、写 ACK 和读回超时路径均有代码定位。VCU 物理量范围、执行效果及实际固件掉电恢复由目标端验收。 |
| 哪些状态能跨重启 | `core/persistent_state_store.cc:172`，`core/realtime_status_manager.cc:2814`、`:2865`、`:3052`，`vehicles/forklift/skes_qt_bridge.cc:943` | 迁移完整性、字段所有权、积分截断和失败回滚有源码及主机回放。耐久性场景是模拟模型。 |
| 谁生产网络、供电与时钟状态 | §5 固定提交的 peer 代码，应用 `core/network_status_query.cc:81`、`core/stub_network_metric_client.cc:344`、`core/mcu_status_query.cc:36`、`vehicles/forklift/skes_qt_bridge.cc:603` | 已定位 bind/connect、消息格式、成功条件、缓存和独立系统钟写入者。设备装载的组件组合、当前远端连接、MCU 执行和 RTC 回读需现场证据。 |

此次复核将先前的 38001 旧拨号器引用修订为同提交的 v2 装配入口，将 11215/11216 的 bind 方定位到 SDK 设备适配器，并补充 38000 的缓存及 USB 构建条件。它同时纠正了根 Qt 目标、保养两类提交失败和 PDO 混装应答的口径。若引用历史分册，以上条目采用本文的最新核对结果。
