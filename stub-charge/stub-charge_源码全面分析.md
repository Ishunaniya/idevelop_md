# stub-charge 源码全链路分析

## 一、项目定位与核验基线

本项目是国内新 C 港机集卡的功能仓库。项目归属来自维护者说明。当前源码实现了一个 C 进程，连接本机 SCP SDK 和 T-Box nanomsg 服务，负责点表工况、定位及充电事件上报，处理平台设备参数和充电指令，并通过 T-Box 接口发送车端 CAN 消息及 MCU 校时请求。

| 项目 | 核验结果 |
| --- | --- |
| 源码目录 | `/home/tronlong/lyp/code/stub-charge` |
| 快照 | `master`，`d832e4e22d7d87b0c04de363c7ba6cc275d47485`，提交于 2026-11-25，工作树干净 |
| 模块版本 | `1.0.2.0`，以 `app/version/version.c` 的四段宏为准。根目录 README 仍写 `v1.0.0.0` |
| 根目录点表 | `mver=EV`、`sver=1`、`pver=6`、`mtyp=1`。导出版本字符串为 `EV.1.6` |
| 本机交叉参考 | `rootcloud-stp-sdk` 提交 `7d3b27745064eca3bf6a9cfb81d48fc6bfdf5648`。`skes` 提交 `73661c32b426d0c208a17a31f61a04559deb06c7` |
| 验证范围 | 静态源码追踪、根点表统计、三个归档的 XLSX 与 JSON 逐点对照、应用函数离线验证、主机配置与编译尝试、AArch64 编译链接和安装检查。各项证据见第十一节 |

[模块版本定义](../../../code/stub-charge/app/version/version.c#L8) · [README](../../../code/stub-charge/README.md) · [根点表](../../../code/stub-charge/Pointsheet_info1.json#L1)

### 交接说明核对

同事交接稿提供了 SDK 集成和部署线索。以下按本节源码快照核对。[新 C 港机集卡功能与交接说明](交接文档/新C港机集卡功能与交接说明.md)

- **工况抓包。** 交接稿的拓扑图、端口表和点表章节把 `data_table` 写到了 11225。实际 `data_table` 与 `filter_table` 都通过发件队列走本机 11215。11225 对应 `report_raw_can_msg`，常规 CAN 接收中的调用已注释。主题和发送路径见第 4.1 节。[点表入队](../../../code/stub-charge/stub-charge.c#L241) · [filter 入队](../../../code/stub-charge/app/report/report.c#L60) · [队列发布](../../../code/stub-charge/app/stub-core/stub-handler/stub-handler.c#L153) · [CAN 接收](../../../code/stub-charge/app/nn-recv/nn-recv.c#L129)
- **设备参数请求与回写。** `request_dev_info` 按 180 s 调度，距上次请求小于等于 180 s 时跳过。当前参数回写没有设置 `responsed`，成功写入后仍可能继续请求。`vehicleCode` 取命令条目的 `data.data.value`，打开编码文件或写入校验失败时回 `code=3`。见第 4.3 节。[请求与参数命令](../../../code/stub-charge/app/stub-core/stub-cmd/stub-cmd.c#L17) · [编码写入](../../../code/stub-charge/app/config/config.c#L47)
- **桩状态回执。** `status=[]` 也会立即回 `code=0`，并保留之前的状态和发送计数。`code=0` 表示本地命令处理成功，后续是否发出 CAN 帧以第 5.4 节的计数和发送行为为准。[状态数组处理](../../../code/stub-charge/app/stub-core/stub-cmd/stub-cmd.c#L220) · [定时发送](../../../code/stub-charge/app/output/output.c#L33)
- **SDK 集成与安装。** 交接稿所述 `erk-plugins/plugins/scp-adapter/tools/stub-charge-2` 在本机参考 SDK 快照中未找到，源目录及 scp-adapter 拉起方式需核对实际集成版本。独立仓库的 CMake 目标和进程名为 `stub-charge`，安装路径为 `<prefix>/tools/stub-charge/`。板端生效的点表由进程工作目录决定，确认方法见第 10.1 节。[SDK 工具构建入口](../../../code/rootcloud-stp-sdk/erk-plugins/plugins/scp-adapter/tools/CMakeLists.txt#L1) · [本仓库安装规则](../../../code/stub-charge/CMakeLists.txt#L84)

## 二、源码结构与系统边界

该快照有 65 个 Git 跟踪文件，包括 22 个 C 翻译单元和 23 个头文件。C 文件分布为业务层 `app/` 15 个、`src/` 3 个、`utils/` 3 个和根入口 1 个。本节列出各目录的入口和用途，验证深度见第十一节。

| 文件或目录 | 职责和入口 |
| --- | --- |
| `stub-charge.c/.h` | `main`、`stub_rc_handle_t`、SCP socket、消息队列、周期调度、信号和资源清理 |
| `app/stub-core/stub-handler/` | SCP 接收回调、收件队列、主题分派和发件队列 |
| `app/stub-core/stub-cmd/` | SCP 命令体解析、充电载荷打包、整车编码同步和 SCP 命令响应 |
| `app/stub-core/stub-heartbeat/` | 心跳发送、同一进程心跳 ID 的响应匹配、SCP 在线状态 |
| `app/stub-core/stub-network-metric/` | SCP 网络状态请求和默认端点联网状态 |
| `app/stub-core/stub-version/` | 处理收到的 SCP 协议版本和模块版本消息 |
| `app/version/`、`app/config/` | 模块版本生成与广播、两个版本文件、日志级别和整车编码文件 |
| `src/nn-sock/` | T-Box 本机 nanomsg socket、轮询线程、CAN/命令传输结构 |
| `app/nn-recv/`、`app/nn-send/` | CAN、GPS、MCU、蜂窝网络接收分派以及 T-Box 查询和 MCU 校时发送 |
| `app/j1939-app/`、`app/output/` | 单槽充电请求与 BAM、CAN 授时、充电桩状态单帧 |
| `app/scp/`、根目录 `Pointsheet_info1.json` | CAN 规则索引、测点数据提取、上报判定和 `data_table` JSON |
| `app/report/` | filter、GPS、取消事件，以及当前调用点处于注释状态的原始 CAN 上报 |
| `src/iniparser/`、`src/uthash/`、`utils/` | INI 与字典、点表 CAN ID 哈希、文件/时间/UUID/十六进制辅助。MD5、SHA-256 和文件复制 helper 编译进目标，业务入口无调用点 |
| `CMakeLists.txt`、`stub.ini`、`app_info.ini` | 目标与依赖、安装项目、外部加载元数据和程序编码 |
| `Pointsheet/`、`openspec/`、`.cursor/` | 点表资料归档、OpenSpec 模板和编辑器工作流说明 |

```mermaid
flowchart LR
    S["本机 SCP SDK"] -->|"11216 · 命令 / 心跳 / 网络 / 版本"| H["SCP 消息处理"]
    H -->|"充电命令"| J["单槽请求 → J1939 BAM"]
    H -->|"桩状态更新"| O["周期 CAN 输出"]
    H -->|"vehicleParam / set / vehicleCode"| F["整车编码文件"]
    J -->|"CAN0 · 26002"| T["本机 T-Box 服务"]
    O -->|"CAN0 · 26002"| T
    T -->|"CAN0/1 · 16002/16003"| C["点表解析 / VIN / 充电回执 / 主动取消"]
    T -->|"GPS / MCU / 蜂窝接口"| R["定位和设备状态"]
    C --> P["工况、命令回执、取消事件"]
    R --> P
    P -->|"11215 · 正常业务发布"| S
```

图中端口方向均以本进程视角定义。平台的转发、T-Box 对端进程、物理 CAN 和车端 ECU 各自是独立的交付边界。接口上的一次发送、车端响应和平台最终消费分别需要对应层的证据。[启动与句柄初始化](../../../code/stub-charge/stub-charge.c#L116) · [CAN 接收分派](../../../code/stub-charge/app/nn-recv/nn-recv.c#L129)

## 三、启动、连接、调度与退出

### 3.1 进程生命周期

1. `main` 初始化日志，打印 stub-linker 协议三段版本和本模块四段版本，安装 `SIGUSR1`、`SIGUSR2`。当前入口虽然接收 `argc/argv`，函数中没有参数解析。
2. `stub_rc_new` 分配清零的上下文，初始化收件队列锁，生成实例 UUID，创建三个 `STUB_AF_SP_RAW`、`STUB_DONTWAIT` 的 SCP 句柄。订阅句柄设置空过滤器和接收回调。三句柄创建与连接等返回值用按位或汇总，失败提前释放并让 `main` 返回 `-1`。
3. 初始化队列、句柄私有数据和心跳结构。打开 T-Box socket，挂接接收回调并设置接收运行标志。随后加载点表，读取整车编码，初始化 J1939 请求锁。点表加载失败时句柄可为 NULL，应用仍继续启动。CAN 业务 ID 解析和 filter 上报仍可运行，点表解码、点表上报和本次点表版本导出缺失。
4. 主线程尝试导出 `stub-charge.ver` 与已加载点表的版本，设置运行标志并启动 SCP 消息线程和 T-Box 接收线程。SCP 订阅由主循环 `stub_run` 推动，返回 `-1` 时休眠 10 ms，然后执行到期任务。
5. `SIGUSR1` 逐级切换日志级别并写入配置，超过最大值时回到最小值。选用源码注册的 `SIGUSR2` 时仅将进程运行标志置为 false，主循环退出后停止 T-Box 接收、等待两个线程，再释放句柄、队列、点表和请求等。T-Box 接收线程到达循环尾部后关闭其 socket，`nn_poll` 报错提前退出的路径跳过该关闭点。

[初始化与释放](../../../code/stub-charge/stub-charge.c#L73) · [信号与日志](../../../code/stub-charge/stub-charge.c#L188) · [主循环](../../../code/stub-charge/stub-charge.c#L285) · [T-Box 线程](../../../code/stub-charge/src/nn-sock/nn-sock.c#L263)

### 3.2 本机端口和数据方向

所有地址均为 `tcp://127.0.0.1:<port>`，由本进程调用 connect。SCP 使用 stub-linker，T-Box 使用原生 nanomsg `AF_SP`。CAN/GPS/命令 SUB 订阅空前缀。T-Box socket 按顺序分别尝试打开，单个打开失败记录日志，`nn_sock_open` 在上下文非空时仍返回 0。连接调用成功表明接口已配置，持续数据流需另外观测。

| 接口 | 端口和本进程角色 | 当前业务 |
| --- | --- | --- |
| SCP 命令订阅 | 11216 SUB | 心跳、网络状态、版本、`cmd/dev` |
| SCP 命令发布 | 11215 PUB | 普通工况与 filter、位置、版本、心跳、网络请求、设备参数请求、充电事件及命令响应 |
| SCP 数据发布 | 11225 PUB | 已创建并连接。只有当前未被活跃路径调用的 `report_raw_can_msg` 使用该句柄 |
| T-Box CAN 接收 | 16002/16003 SUB | CAN0/CAN1 批量 `can_frame_t`。两路均进入接收处理 |
| T-Box CAN 发送 | 26002/26003 PUB | 两路均打开。BAM、CAN 授时、桩状态均调用 `can_pub_fd[0]`，即 26002 |
| T-Box GPS | 16005 SUB | 定位 JSON |
| T-Box MCU 与蜂窝网络 | 38000/38001 REQ | 请求 JSON 和状态响应 |
| T-Box 内部命令 | 16008 SUB、26008 PUB | 接收解析命令响应头。当前发送业务为 MCU 校时 |

启动日志在 11216 和 11215 的两条英文提示中把 publish/subscribe 的文字写反。方向按实际句柄初始化与发布调用判定。外部 SDK 交叉参考中的 SCP adapter 也定义了这三个端口。[SCP 地址与句柄](../../../code/stub-charge/stub-charge.h#L11) · [SCP 初始化](../../../code/stub-charge/stub-charge.c#L124) · [T-Box 端口](../../../code/stub-charge/src/nn-sock/nn-sock.h#L11) · [SDK 对端端口](../../../code/rootcloud-stp-sdk/erk-plugins/plugins/scp-adapter/can-data-link.c#L3880)

### 3.3 主循环任务与时钟来源

`run_pub_tasks` 一次取 `CLOCK_MONOTONIC` 毫秒值，任务到期先将 `last` 更新到本轮时间，再调用任务。每轮最多执行每项一次，回调返回值不参与调度。所有初始 `last=0`，首轮是否到期取决于系统单调时钟与各间隔。周期是检查间隔，实际发送还取决于条件、处理耗时和本机通信。

| 注册顺序 | 间隔 | 任务及额外条件 |
| ---: | ---: | --- |
| 1 | 1 s | `report_condition_info_task`，filter 属性 |
| 2 | 1 s | `report_scp_msg_task`，点表数据包 |
| 3 | 180 s | `broadcast_stub_version_task`，模块版本广播 |
| 4 | 180 s | `request_dev_info`，内部还有请求间隔和响应标志判断 |
| 5 | 180 s | `request_stub_heartbeat_task`，同轮判断 SCP 离线 |
| 6 | 180 s | `request_stub_network_status_task`，SCP 默认端点状态请求 |
| 7 | 2 s | `req_tbox_info`，MCU 信息与蜂窝网络信息各请求一次 |
| 8 | 30 s | `set_tbox_info`，`network_connected` 为真时向 MCU 校时 |
| 9 | 10 s | `send_time_task`，独立发送 CAN 授时帧 |
| 10 | 0.5 s | `send_charge_station_status_task`，发送计数大于零时尝试一次 |
| 11 | 5 s | `stub_cmd_charge_req_task`，存在 J1939 请求才发 BAM |

`stub_get_clock_time` 使用 `CLOCK_REALTIME` 毫秒，供 JSON 时间、CAN 发送时间和主动取消去重。点表接收、点表上报周期、调度和 SCP 心跳使用 `CLOCK_MONOTONIC` 毫秒。CAN 授时日历字段取本地时区，另行放入帧结构的时间戳使用 epoch 秒和毫秒余数。[任务表与调度](../../../code/stub-charge/stub-charge.c#L316) · [调度函数](../../../code/stub-charge/stub-charge.c#L175) · [时钟函数](../../../code/stub-charge/utils/utils.c#L214)

### 3.4 三线程、队列与共享状态

| 执行上下文 | 工作与共享数据 |
| --- | --- |
| 主线程 | `stub_run` 触发 `on_stub_msg_received`，复制消息入收件队列。执行周期任务并生产点表/filter/设备信息请求等发件。同时负责定时 CAN 出口 |
| SCP 消息线程 | `stub_sub_msg_thread` 先取收件逐条处理，再清空发件。更新心跳、联网、桩状态和整车编码，调用充电请求写入 |
| T-Box 接收线程 | `nn_poll` 超时 30 ms，处理两路 CAN、GPS、MCU、蜂窝和内部命令。每笔收到的 nanomsg 数据由接收层在回调返回后释放。该线程更新测点及设备字段并可直接用 SCP 命令发布句柄发送 |

收件在入队、出队时使用 `mutex`，部分大小检查在锁外，当前代码无收件队列上限。该锁在忙时先循环尝试，达到 20 s 后记录提示并在每次忙时休眠 5 ms，随后继续尝试。发件复制后追加到队尾，由线程从队首取出，满 1024 条移除最老项。发送一次后释放，发送失败仅记录，且当前出入队和大小判断缺少同一把锁。J1939 请求单次读写有专用锁，完整回执事务跨多次加锁。测点、GPS、VIN、CSQ、桩状态及在线相关字段也存在跨线程访问。应用层多处共用 `handle_pub_cmd`，SDK 内部线程安全和现场影响需按实际链接版本及负载核验。[入队与释放](../../../code/stub-charge/stub-charge.c#L37) · [队列处理](../../../code/stub-charge/app/stub-core/stub-handler/stub-handler.c#L18) · [T-Box 回调生命周期](../../../code/stub-charge/src/nn-sock/nn-sock.c#L148)

## 四、SCP 消息、整车参数和版本

### 4.1 主题和发布路径

`do_handle_stub_msg` 只分派 `heartbeat`、`network_metric`、`version`、`cmd_dev` 四类。其余主题记录不支持并返回错误。已分派 handler 的返回值未被该 switch 继续传播。下表中的主题字符串来自本机参考 SDK 的枚举映射。

| 主题 | 用途 | 出口实现 |
| --- | --- | --- |
| `/stub/heartbeat` | `keep_alive` 请求及响应 | 主线程直接发布，响应由 SCP 消息线程处理 |
| `/stub/network/metric` | `status` 请求及网络状态 | 主线程直接发布，响应由 SCP 消息线程处理 |
| `/stub/version` | 模块版本广播及收到的版本消息 | 主线程直接发布，SCP 消息线程处理接收 |
| `/stub/cmd/dev` | 平台命令和设备端回复 | 按分支直接发布，车端充电回执从 T-Box 线程发布 |
| `/stub/info/dev` | `req_dev_param_info` | 主线程入队，SCP 消息线程经 11215 发送 |
| `/stub/data/dev/data` | 点表 `properties/data_table` | 主线程入队，SCP 消息线程经 11215 发送 |
| `/stub/data/filter/data` | filter 工况 `properties/filter_table` | 主线程入队，SCP 消息线程经 11215 发送 |
| `/stub/data/location` | `tbox/GPS` | T-Box 接收线程直接经 11215 发布 |
| `/stub/event/dev` | `event/custom` 下的 `charge_cancel` | T-Box 接收线程直接经 11215 发布 |
| `/stub/data/dev/data/raw` | 原始 CAN 二进制包 | 函数使用 11225，常规 CAN 接收中该调用处于注释 |

[本仓库主题分派](../../../code/stub-charge/app/stub-core/stub-handler/stub-handler.c#L83) · [队列发布的句柄](../../../code/stub-charge/app/stub-core/stub-handler/stub-handler.c#L153) · [SDK 主题表](../../../code/rootcloud-stp-sdk/erk-3rd-party/stub-linker-git/stub-linker.c#L402)

### 4.2 命令入口和回复格式

1. `on_stub_msg_cmd_dev` 按长度解析 JSON，SDK 提取 `msg_id/action/type/data`。本模块检查 `msg_id` 指针非空，头 `type` 比较忽略大小写，接受以 `custom` 或 `reset` 开头的内容。源码未单独实现 reset 动作。
2. 消息体按数组条目处理，读取条目 `cmd_id`、`type`、`data`。根 `data` 缺失由 SDK 解析失败，当前业务体处理函数未显式检查数组类型。条目缺少 `type` 或 `data` 时返回错误。仅 `action=request` 时尝试回复，其中缺少 `type` 时 `name=NULL` 又被回复函数拒绝。合法条目的实际分支没有统一的 `action=request` 门控。
3. `vehicleParam` 用忽略大小写的完整匹配。充电类命令及桩状态使用区分大小写的前缀匹配。无分支命中的条目落到函数返回 0，未生成回复。
4. `stub_cmd_reply` 构造消息头 `action=response`，调用者传 NULL 的 `cmd_type` 取 `custom`，沿用相应 `msg_id`。数组条目按调用参数生成 `cmd_id/name/code/output/desc/tips`，由 `handle_pub_cmd` 直接发送。代码中传入 NULL 的字段由 cJSON 构造结果决定，不能视为必有字段。回复的含义取决于业务分支。

[命令入口与分派](../../../code/stub-charge/app/stub-core/stub-cmd/stub-cmd.c#L120) · [回复构造](../../../code/stub-charge/app/stub-core/stub-cmd/stub-cmd-reply.c#L6) · [SDK JSON 包装](../../../code/rootcloud-stp-sdk/erk-3rd-party/stub-linker-git/stub-msg.c#L21)

### 4.3 整车编码同步

- **启动读取。** `get_vehicle_code` 读取文件全文并将缓冲区保存在 `rc_handle->vehicle_code`，读取长度大于零时记录日志。应用源码中的后续用途为参数更新与退出释放。它与 CAN 拼接的 `vin/vin_map` 使用不同字段。
- **主动请求。** `request_dev_info` 生成新的 `msg_id`，发送头 `action=request`、`type=req_dev_param_info`、体 `data.info={}`。默认防重复窗口 180000 ms。已请求且距上次发起时间小于等于窗口，或 `responsed` 为真时略过。当前仓库中 `responsed` 没有写入点，参数写入成功也未设置它。任务注册间隔与防重复边界同为 180000 ms，实际两次发送之间可能略过一个调度轮次。入队返回值未被用于决定 `requested`。
- **平台回写。** 命令条目要求 `type=vehicleParam`，内层 `data.action=set`、`data.type=vehicleCode`，值从条目 `data.data.value` 取得。获得非空字符串后先复制，再写入路径，写入函数返回成功才替换内存值并回 `code=0`。字段或写入校验失败时返回 `code=3`。未知的 `vehicleParam/set` 子类型只记警告并回 `code=0`，该分支未写编码。参数回写分支没有用主动请求 ID 关联。
- **持久化。** 构建定义 `x86_64` 宏时路径为 `/tmp/vehicle_code`，否则为 `/opt/vehicle_code`。通过 `fopen("w")` 和 `fputs` 直接写入，源码检查打开和 `fputs` 错误，未检查 `fclose` 结果。
- **对端参考。** 本机 SDK 的 SCP adapter 将 `req_dev_param_info` 映射到 `GET-VIN`。它有自身的数据上报启用条件和后续调用。该参考说明两端调用语义，现场适配器版本、云端字段和设备收发需用现场数据确认。

离线探针用真实命令解析、消息入队、回复组包和文件读写函数，编码文件重定向到临时目录。验证了请求主题和 JSON 嵌套、距上次请求恰好 180000 ms 时跳过以及 180001 ms 时可重发。有效编码回 `code=0` 且能读回，空值和模拟的打开文件失败回 `code=3`。文件打开失败时保留原编码，未知子类型回 `code=0` 且保留原编码。

[请求及参数命令](../../../code/stub-charge/app/stub-core/stub-cmd/stub-cmd.c#L17) · [编码文件读写](../../../code/stub-charge/app/config/config.c#L37) · [路径宏](../../../code/stub-charge/app/config/config.h#L10) · [SDK 请求映射](../../../code/rootcloud-stp-sdk/erk-plugins/plugins/scp-adapter/can-data-link.c#L3288)

### 4.4 心跳、联网和版本

| 状态 | 更新来源和判定 | 当前消费者 |
| --- | --- | --- |
| `soi.is_online`、`soi.ts`、`peer_counter` | 心跳初始化时生成请求 `msg_id`，每次请求累加计数。有效 `response` 必须匹配该 ID，解析后设置在线并刷新单调时间。发送任务发现距上次有效响应达到 180 s 会标记离线 | SCP 心跳状态与日志，工况、命令和 CAN 主路径无该门控 |
| `network_connected` | 遍历已解析的 network metric，仅处理 `default_endpoint`，`status` 忽略大小写等于 `connected` 为真。无默认项时保持旧值，多条默认项时按遍历顺序覆盖。未见额外的消息 ID 和时效检查 | 仅门控 MCU 校时 |
| 模块版本广播 | 180 s 周期发 `broadcast/module`，包含 `stub-charge` 模块名、固定模块 UUID 和四段版本 | 对端 SDK 的模块版本接口。启动版本文件是另一条出口 |
| 协议版本响应状态 | 接收 `protocol` 响应时与本地库版本比对、记录不匹配并设标志 | 作为接收记录。当前任务表没有主动协议版本请求入口 |
| 模块版本响应状态 | 解析 `module`，广播检查版本、名称、UUID 字段。响应先置标志，再校验版本和参考 SDK UUID 前缀 | 作为接收记录。未见业务据此启停 |

[心跳](../../../code/stub-charge/app/stub-core/stub-heartbeat/stub-heartbeat.c#L6) · [默认端点](../../../code/stub-charge/app/stub-core/stub-network-metric/stub-network-metric.c#L5) · [版本广播](../../../code/stub-charge/app/version/version.c#L179) · [版本接收](../../../code/stub-charge/app/stub-core/stub-version/stub-version.c#L4)

## 五、充电协同与 CAN 输出

### 5.1 CAN 消息边界

`can_frame_t` 依次定义 `uint32_t can_id`、`uint16_t can_dlc`、`uint16_t rsv_ms`、`uint8_t data[8]`、`uint32_t timestamp`。本机离线探针测得结构 20 字节，数据区从第 8 字节开始。T-Box 入站 nanomsg 消息按该结构的完整记录数逐帧遍历，尾部不足一帧的字节不会进入解码。两路 CAN 均按点表、VIN、主动取消、命令回执顺序调用处理函数。点表使用通道索引，后三个业务解析无 CAN0/CAN1 限定。出站使用结构体字节序列，涉及多字节整数的 `memcpy` 按 CPU 原生表示。实测交叉目标为小端 AArch64。表中的 CAN ID 是源码比较或设置的原始 32 位值，保留扩展帧标志位。[帧结构](../../../code/stub-charge/src/nn-sock/nn-sock.h#L53) · [入站遍历](../../../code/stub-charge/app/nn-recv/nn-recv.c#L129) · [BAM 写帧](../../../code/stub-charge/app/j1939-app/j1939-app.c#L94)

### 5.2 平台命令到 J1939 BAM

充电命令取条目 `data` 中的业务字段。五类涉及车辆和桩的命令共同携带 `vin`、`vin_alias`、`station`。按顺序拷贝到 14、7、21 字节字段，结构以 1 字节对齐并预先清零，长字符串截断到字段容量。此处 `vin` 是命令载荷，源码未见与本地 CAN VIN 或整车编码比较。数值直接写入打包结构，`percentage` 经 `float` 传参后乘 10 转入 `uint16_t`，未做范围检查。

| 命令条目 `type` 前缀 | 请求 PGN | 除公共字段外的载荷 | 长度 |
| --- | --- | --- | ---: |
| `charge_notice` | `0x1FF01` | `uint32_t deadline`、`uint16_t percentage × 10` | 48 字节 |
| `charge_complete` | `0x1FF02` | 公共字段 | 42 字节 |
| `charge_warning` | `0x1FF03` | `uint32_t deadline` | 46 字节 |
| `equipment_auth_failed` | `0x1FF04` | 公共字段 | 42 字节 |
| `start_charge_failed` | `0x1FF05` | 公共字段 | 42 字节 |
| `cancel_reservation` | `0x1FF06` | 独立的 42 字节保留区，初始化为零 | 42 字节 |

1. `j1939_req_add` 要求 `msg_id` 和 `cmd_id` 等指针有效。持锁释放此前请求，保存新命令名称、两个标识、PGN 和载荷副本。每个进程同时只有一个请求。命令分派函数调用各打包函数后未消费其返回值。
2. 每 5 s 检查到期任务时，存在待处理请求就持锁发送。CAN0 先发 TP.CM（`0x98ECFF00`），DLC=8，首字节 `0x20`，后续为 2 字节总长度、1 字节包数、`0xFF` 和 3 字节应用 PGN。
3. 继而发 TP.DT（`0x98EBFF00`），DLC=8。每包首字节是从 1 开始的序号，其余最多 7 字节载荷，末包余位补 `0xFF`，42 字节为 6 包，46 和 48 字节均为 7 包。当前实现连续调用发送，没有显式包间延时。
4. 同一请求仍在槽位时，后续 5 s 任务继续尝试。源码未设置请求到期或重发上限。可结束该请求的已见路径为匹配车端响应、被新请求覆盖或进程退出。发送返回值没有控制清槽、回执或重试，BAM 函数成功返回也只能说明执行走到结束。

离线探针直接调用本仓库打包函数与 `j1939_req_bam`，用内存接收函数截获发送。验证了通知 48 字节对应 7 个 TP.DT 包、百分比 55.5 编码为 555、末包填充，以及随后取消预约覆盖槽位并产生 42 字节全零载荷、6 个 TP.DT 包。清槽后无帧输出。

[命令常量](../../../code/stub-charge/app/stub-core/stub-cmd/stub-cmd-internal.h#L10) · [打包布局](../../../code/stub-charge/app/stub-core/stub-cmd/stub-cmd-internal.c#L7) · [PGN 和 TP ID](../../../code/stub-charge/app/j1939-app/j1939-app.h#L10) · [单槽和 BAM](../../../code/stub-charge/app/j1939-app/j1939-app.c#L60)

### 5.3 车端回执与主动取消

| 链路 | 输入判定 | 后续行为 |
| --- | --- | --- |
| BAM 命令回执 | `0x98EDFF00`、DLC=8、存在待处理请求，`data[0..2]` 组成的 PGN 匹配槽位 | 复制当前请求 `msg_id/cmd_id`，清槽，再发 SCP `cmd/dev` 响应。第 4 个数据字节赋给 `bool`，任意非零对应 `code=0`，零对应 `code=1`。未取得两个标识时直接退出。源码清槽早于 SCP 发送 |
| 车端主动取消 | `0x98EEFF00`、DLC=8、`data[0..2]` PGN 为 `0x1FF07`，第 4 个数据字节取 `cmd_req` | 首次、值变化或距上次已上报值的实时时钟差严格大于 5000 ms 时触发。先更新去重状态，再发 SCP `event/custom/charge_cancel`，不经过 J1939 请求槽 |

取消事件的数据包括 `seq`、`event_type=charge_cancel` 和 `events[]`。第一个 `seq` 取当前 epoch 秒，后续递增。单次事件对象写 `id=0`、`ts`、`report_time` 和 `param.cmd_req`。回复关联仅用 PGN 匹配及槽里存的两个标识，同 PGN 的旧回执与新请求存在歧义。查错时按时间线关联命令、BAM 批次、车端响应和 SCP 回复。[收帧常量](../../../code/stub-charge/app/nn-recv/nn-recv.h#L10) · [回执与去重](../../../code/stub-charge/app/nn-recv/nn-recv.c#L40) · [事件打包](../../../code/stub-charge/app/report/report.c#L194)

离线探针从 `on_stub_msg_cmd_dev` 下发充电完成，再经 `nn_sock_recv_cb` 喂入 CAN 回执。PGN 不匹配时保留请求且无回复，匹配后清槽并按标志回 `code=0` 或 `1`，沿用原消息和命令 ID。另一路主动取消以首次、相同值间隔刚好 5000 ms、超过 5000 ms、值变化四种条件核对了事件发布次数和 `param.cmd_req`。

### 5.4 充电桩状态和两类授时

| 链路 | 触发 | 实际动作 |
| --- | --- | --- |
| 桩状态 | `charge_station_status` 命令条目要求 `data.status` 为数组 | 逐元素更新 `chg_sta_stat[16]`，每处理一个元素就把发送次数置 10。0 至 3 是日志中标示的预期状态，实际只检查数值的 `valueint <= 3`，因此也会接受负值及整数化后的部分小数。大于 3 和非数值填 `0xFF`。空数组可回复成功，并保持原状态和发送计数 |
| 桩状态 CAN | 每 500 ms 检查发送计数 | 计数非零时先减一，再尝试发 `0x98EEFF01`、DLC=8。每字节是两项，偶数索引直接与奇数索引左移 4 位按位或，未分别掩码。短数组保留未覆盖位置，初始数组随句柄清零。SCP `code=0` 在本地命令处理时生成，独立于后续 CAN 发送结果 |
| CAN 授时 | 每 10 s 检查，无 SCP 联网门控 | CAN0 发送 `0x98EFFF00`、DLC=8。年份字段为 `tm_year <= 90 ? 0 : tm_year - 90`，按低字节在前写两字节，随后写本地月、日、时、分、秒及 `0xFF` |
| MCU 校时 | 每 30 s 检查，`network_connected=true` | 经本机 26008 发 `cmd_request_t`，写 PID、递增并存入 8 位字段的索引、`cmd_len=4`、`CMD_TIME_SET=100`，尾部为 `uint32_t` epoch 秒。16008 接收分支只读响应头，目前无业务 tag 分支 |

桩状态帧、CAN 授时帧和 BAM 内的 `timestamp/rsv_ms` 由发送方当前实时时钟填充。在桩状态编码中，偶数位置的 `0xFF` 会使整个字节成为 `0xFF`。状态数组上限、取值边界与并发交互见第九节。[桩状态解析](../../../code/stub-charge/app/stub-core/stub-cmd/stub-cmd.c#L220) · [CAN 输出](../../../code/stub-charge/app/output/output.c#L5) · [MCU 校时](../../../code/stub-charge/app/nn-send/nn-send.c#L52) · [T-Box 内部命令接收](../../../code/stub-charge/app/nn-recv/nn-recv.c#L310)

离线探针经真实命令解析输入 `status=[1,2,3]`，收到本地成功响应。手动执行 11 次输出函数，记录了 10 次发送，帧的头两个数据字节为 `0x21 0x03`。随后依次输入短数组和空数组，验证未覆盖位置、已有发送计数及相应输出。该检查验证分支与载荷，主循环的 500 ms 周期来自任务表。

## 六、点表解析、测点更新和工况上报

### 6.1 生效文件与仓库数据

程序启动时通过相对路径 `Pointsheet_info1.json` 读文件一次。随 CMake 安装的是仓库根目录同名文件。源码没有归档发现、车型自动识别或热重载路径。缺文件或 JSON 无法解析会使 `scp_handle_new` 返回 NULL。根 JSON 缺少有效 `dev` 数组时，解析记录警告并返回 0，进程可持有空规则句柄。点表导出还要求 `mver` 非空。

| 文件 | `mver.sver.pver` | `mtyp` | 规则所在 slot | 顶层 CAN ID 规则数 | 测点数 |
| --- | --- | ---: | ---: | ---: | ---: |
| 根目录 `Pointsheet_info1.json` | `EV.1.6` | 1 | 0 | 38 | 300 |
| `Pointsheet/电动堆高机.zip` 内 JSON | `EST.1.2` | 1 | 0 | 41 | 188 |
| `Pointsheet/电动正面吊.zip` 内 JSON | `ERS.1.2` | 1 | 0 | 40 | 237 |
| `Pointsheet/电动重叉.zip` 内 JSON | `EP.1.2` | 1 | 0 | 33 | 261 |

统计按 `dev[].msg[]` 的规则递归计数，四份 JSON 的 `dev` 还有一个空对象。三个 ZIP 各包含两个 XLSX 和一份 JSON，表中统计来自 JSON。根点表的 SHA-256 为 `d6bdc21dd96b7765eed2ea8a381ac4e2a43a2500de4c08fd210ddf8071718a72`。根表 38 个 CAN ID 无重复，每条含一个 `ofs=32,len=8,val="8"` 的子规则。300 个 `cbidx` 唯一，范围 1 至 349，存在跳号。数据类型为 `ptyp=3` 的 297 个、`ptyp=1` 的 3 个，所有 `bo/sign` 均为 0。位偏移覆盖结构体的 payload 区域，单测点宽度最大 32 bit。273 点 `udif=0`、21 点为 1、6 点为 0.1，所有 `scems` 都是四个 2000。[根点表](../../../code/stub-charge/Pointsheet_info1.json#L1) · [仓库归档](../../../code/stub-charge/Pointsheet/) · [文件加载](../../../code/stub-charge/app/scp/scp.c#L320)

根表中，`#248` 包含 `cbidx=321/322` 的空调压缩机转速和工作小时，`#9ACEDA27` 包含 `cbidx=343–349` 的 VCU 程序版本和修改日期。后者走普通点表测点上报，供版本文件导出的 `EV.1.6` 则来自根 JSON 元数据。[压缩机测点](../../../code/stub-charge/Pointsheet_info1.json#L7016) · [VCU 版本测点](../../../code/stub-charge/Pointsheet_info1.json#L7645)

### 6.2 字段如何参与解析

| 点表字段 | 当前实现 |
| --- | --- |
| 根 `mver/sver/pver` | 保存到点表句柄并用于启动版本导出 |
| 根 `mtyp`、根或测点 `sce`、设备 `typ` | `mtyp` 保存到句柄，调试可打印。业务解析未按这些字段选择场景或模式 |
| 设备 `slot` | 意图是选择哈希分组。实际 `int port = cJSON_GetInt32Value(json_dev_item, "slot", &port)` 将 helper 返回值赋给 `port`，读到有效数值的返回码是 0。这导致有效非零 slot 的规则也落到 0。空对象因无 `msg` 被跳过。根表本身的有效 slot 为 0 |
| 顶层规则 `val` | 字符串 `#...` 按十六进制读到 `uint32_t value`，作为该通道的哈希键。CAN 接收用包含扩展位的完整 `can_id` 查找 |
| `rls`、`pts` | 递归建子规则与测点列表。运行时有 `pts` 的节点处理测点，只有子规则时遍历子规则。子规则的 `typ/ofs/len/val` 虽有读取，运行时未用于匹配或筛选，点表的 DLC 规则因而没有拦截作用 |
| 测点 `ofs/len/bo/sign/sc/pofs` | 对整个 `can_frame_t` 起始地址计算 bit offset，payload 首位对应 64。按 `bo` 选择字节组装与移位方案。数值类视 `sign` 补码解释，再用 `raw × sc + pofs`。字符串类按覆盖字节复制并按需要反转 |
| 测点 `nm/cbidx/ptyp/udif/scems` | 名称、索引、类型与上报条件。只读取 `scems[0]` 作周期，`ptyp=1/2/3/4/5` 分别为整数、布尔、数值、字符串、JSON 字符串。当前最后两种都以 JSON 字符串值输出 |

载荷字节序按 `data_rule_set` 的位运算定义，当前根表全为 `bo=0`，本次离线测试覆盖的是实际根表路径。离线检查了点表的通道与 DLC 行为。`cJSON_GetInt32Value` 的 slot=1 调用结果被初始化表达式赋成 0。在根表上的样帧 `0x8CFFA0EF`、payload 首字节 `0x03`，分别以 DLC=8 和 DLC=7 输入，CAN0 均产生 `channel_id=1`、`VCU_BMS_1=3`，CAN1 均查无规则。[解析与哈希查找](../../../code/stub-charge/app/scp/scp.c#L71) · [规则装载](../../../code/stub-charge/app/scp/scp.c#L195) · [slot 赋值](../../../code/stub-charge/app/scp/scp.c#L364) · [cJSON helper](../../../code/skes/skes-3rd-party/cjson-git/cJSON.c#L3234) · [样例点表](../../../code/stub-charge/Pointsheet_info1.json#L16)

### 6.3 上报条件和 JSON 形状

1. 命中 CAN 规则后更新 `value_raw`、解码值、`time_recv`，置 `PRESENT` 和 `DIRTY`。相同 raw 值短路的代码已注释，每次命中都重新标记。
2. 主线程每 1 s 扫描测点，先要求 `PRESENT`。对非零 `udif` 的数值类要求 `DIRTY`，首条值可上报，之后 `fabs(当前值 - 上次上报值) >= udif` 时才上报。变化型字符串仅检查 `DIRTY`，没有内容比较。对近似为零的 `udif`，等到 `time_report + scems[0]`，以扫描时钟判定，不要求 `DIRTY`。因此周期型数据可沿用已缓存值重复上报，`time_recv` 没有用于失效判断。
3. 通过条件时更新 `time_report` 并清 `DIRTY`，测点对象包含 `ts/index/name/data_type/value`。类型文本是 `int32`、`double`、`boolean` 或 `string`。整数分支的 JSON 数字仍来自 `value_double`。扫描时的实时时钟写入表和测点时间字段。
4. 每个有数据的通道产生一个 `name=table1` 的表，`index` 和 `channel_id` 都是通道索引加 1。消息头为 `action=post`、`type=properties`，体含 `type=data_table` 与 `data_tables`。只要点表句柄有效且序列化成功，即使 `data_tables=[]`，任务仍会尝试入队。离线探针验证收帧前确实生成空数组。
5. 入队的数据用 `stub_topic_type_data_dev_data` 发送。测点的时间与阈值游标在序列化和发送以前更新，队列挤压或发送失败后没有恢复该批样本的逻辑。

[点状态更新](../../../code/stub-charge/app/scp/scp.c#L115) · [测点上报判定](../../../code/stub-charge/app/scp/scp.c#L464) · [表和消息头](../../../code/stub-charge/app/scp/scp.c#L556) · [定时入队](../../../code/stub-charge/stub-charge.c#L241)

用离线可控时钟检查根表的两类测点。`VCU_BMS_1` 第一次上报后不再送入新帧，经过 1999 ms 时略过，满 2000 ms 时用缓存值再次上报。`Port_Aircondition_Set_Temperature` 的比例为 1、偏移为 −40、阈值为 1，原始值从 50、50 到 51，依次得到上报 10、略过、上报 11。

### 6.4 归档中的 XLSX 与 JSON 对照

逐点读取三个 `Pointsheet.xlsx` 的 `Pointsheet` 工作表。以通道、完整 CAN ID 和测点名称关联同包 JSON，比较位偏移、位宽、变化阈值、符号、比例、字节序、类型、偏移量、索引、场景和间隔。扩展帧依据工作表的 `ext_frame` 还原 ID 标志位。每个压缩包还包括一个 IO 参数模板，工作表名为 `合并`，它按参数 ID 组织平台侧字段资料。

| 归档 | XLSX 与 JSON 测点数 | 关联键匹配 | 仅 XLSX / 仅 JSON | IO 模板中有参数 ID 的行数 |
| --- | ---: | ---: | ---: | ---: |
| 电动堆高机 | 188 / 188 | 186 | 2 / 2 | 203 |
| 电动正面吊 | 237 / 237 | 237 | 0 / 0 | 252 |
| 电动重叉 | 261 / 261 | 260 | 1 / 1 | 276 |

- **电动堆高机。** XLSX 的 `#9C1F2D26` 带有 `BMS_Status1_6`，JSON 同 ID 有 `Battery_SOC_1`。XLSX 的 `#9C1F2DA6` 带有 `Battery_SOC_2`，JSON 同 ID 有 `BMS_Status1_6`。这四个名称与 ID 组合是两侧的未匹配项。已匹配的 `Lithium_Battery_Current` 在 XLSX 的 `base` 为数值 −1000，JSON 的 `pofs` 为字符串 `"-1000"`。cJSON 的取数函数要求数字节点，解析器因而保留零偏移。临时使用该归档 JSON 的离线探针确认，原始值为 0 时上报 0。
- **电动正面吊。** 匹配的 237 点在所比较字段上对应，其中 `#9C1F2C41 / Empty_Container_Status` 的 XLSX 位宽为空，JSON `len=null`。当前规则装载无法取到有效位宽，测点长度保留为零，解码依赖有效位宽。此条来自文件和代码对照。
- **电动重叉。** XLSX 的 `#9ACED727` 带有 `Total_move_mileage`，JSON 同 ID 有 `Veh_Meg4_1`，其余 260 个关联点的比较字段对应。其中 `#9ACEC327 / Running_motor_voltage` 的 XLSX 偏移为空，JSON `pofs=null`，当前解析器保留零偏移。

三份归档的 JSON 与仓库根目录的 `EV.1.6` 各有独立版本。安装和默认启动均指向根文件，归档差异适用于现场主动选用对应归档内容的情形。[三个归档](../../../code/stub-charge/Pointsheet/) · [数值字段装载](../../../code/stub-charge/app/scp/scp.c#L253) · [cJSON 数字节点判断](../../../code/skes/skes-3rd-party/cjson-git/cJSON.c#L3172)

## 七、GPS、VIN、MCU、蜂窝状态和其他上报

### 7.1 本机输入与缓存字段

| 输入 | 源码读取 | 使用方式 |
| --- | --- | --- |
| GPS SUB，16005 | `location_info` 下的 `lat/lon/used_nsat/velocity/accuracy/altitude/direction/view_nsat/mode/snr/antenna_valid` | 写入 `gps_info`。成功解析后立即调用位置上报，filter 每秒读取经纬度 |
| CAN VIN，`0x98E1F3EF` | 首字节为索引。0 和 1 各从后续字节取 7 字节，2 取 3 字节，共 17 字节 | 索引 0 将 `vin_map` 设为 1，索引 1/2 各置对应位。位图为 7 后保持已拼结果，filter 才带 `EV_VIN`。若 1/2 先于 0 到达，0 会清此前位图。此函数未检查 DLC |
| MCU REQ，38000 | 发 `status.io=["mcu"]`，从响应的 `status.io[]` 找 `dev="mcu"` 的 `params.main_ver/sub_ver` | 合成为 `main_ver << 8 \| sub_ver` 存入 `mcu_ver`。当前业务无读取消费者 |
| 蜂窝状态 REQ，38001 | 发 `status.network=["cellular"]`，读取响应的 `status.network.cellular.csq` | 缓存入 `csq`，filter 上报 `GPRS_SigStrength`，沿用原值，未做 dBm 换算 |
| T-Box 命令 SUB，16008 | 长度达到 `cmd_reply_t` 后复制头并看 `cmd_tag` | switch 只有默认分支，当前未处理校时结果 |

MCU 和网络请求均带毫秒 `ts`，当前响应解析不与请求时间做匹配。GPS、MCU、NET 的解析函数使用 `cJSON_Parse(msg)`，没有用 nanomsg 接收层提供的消息长度。对端消息结束约定见第九节。[VIN 与 GPS 输入](../../../code/stub-charge/app/nn-recv/nn-recv.c#L9) · [MCU 和网络响应](../../../code/stub-charge/app/nn-recv/nn-recv.c#L208) · [本机两类查询](../../../code/stub-charge/app/nn-send/nn-send.c#L13)

### 7.2 Filter 数据与位置数据

- **Filter。** 1 s 任务构造 `properties/filter_table`。纬度、经度分别通过近零判断，非零项分别写入。`EV_VIN` 由位图控制。`GPRS_SigStrength` 始终加入，`csq` 字段从清零开始，没有单独的“首次读取有效”标志。各条目的 `index=-1`，用 `property_name/data_type/data` 表示名称、类型和值。最终入队发往 `/stub/data/filter/data`。
- **位置。** GPS 回调成功后立即构造并发布 `tbox/GPS`。两个坐标都近零时被归一为 0，仍尝试发布。模板用 `status=true` 的整数表示、当前时钟、带符号经纬度、按正负得到的 E/W 和 N/S、缓存的速度和高度。方位和磁场填 0，`mag_direction=E`、`indication_mode=A`。零经纬度按表达式得到 W/S。输入中的定位模式、卫星数、方向和天线状态未参与位置有效性判断。
- **原始 CAN。** `report_raw_can_msg` 将记录组装成 stub-linker CAN 二进制消息并用数据发布句柄发。当前 `nn_sock_recv_can_handler` 中调用已注释，默认运行链路中仍会继续解析点表和业务 CAN。

用包含全部读取字段的 GPS 样本，经实际接收回调确认位置上报保留有符号经纬度，方位字段固定为 0。另经实际回调确认 MCU 主、次版本合成 `0x0605`，三帧 VIN 拼合后出现在 filter，蜂窝应答的 CSQ 16 原值进入 `GPRS_SigStrength`。

[Filter 构造](../../../code/stub-charge/app/report/report.c#L6) · [GPS 模板和发布](../../../code/stub-charge/app/report/report.c#L119) · [原始 CAN 打包](../../../code/stub-charge/app/report/report.c#L77) · [当前 CAN 调用点](../../../code/stub-charge/app/nn-recv/nn-recv.c#L129)

## 八、配置、版本文件、构建和安装

### 8.1 配置和现场文件

| 路径 | 读写方与含义 |
| --- | --- |
| `<工作目录>/Pointsheet_info1.json` | 程序启动读取的点表。运行文件以进程 cwd 为基准 |
| `<工作目录>/app_info.ini` | `stub_rc_program_code` 读取 `[program] program_code`。启动调用 `make_stub_version(NULL)`，文件缺失、取值失败或空值时用源码默认编码 |
| 安装目录的 `stub.ini` | `[stub]` 下为 `enabled=true`、`name=stub-charge`、空 `param`。应用源码没有读取它的调用，实际加载行为由部署侧启动器决定 |
| `/tmp/stub-charge.ini` | `[log] level`，进程启动尝试读取，默认 `ERK_LEVEL_ERROR`，并写回配置。`SIGUSR1` 也更新 |
| `/tmp/stub-charge.log` | 初始化时开启文件日志、设置最大文件大小参数 2 MiB |
| `/opt/vehicle_code` 或 `/tmp/vehicle_code` | 分别为普通交叉目标与定义 `x86_64` 宏的目标端整车编码文件。启动读取，平台命令覆盖 |
| `/tmp/stub-charge.ver` | 启动写模块版本 `1.0.2.0`，包含 `[program]` 名称、固定模块 UUID、程序编码及 `[software] version` |
| `/tmp/pointsheet.ver` | 启动在加载到点表句柄且 `mver` 非空时写出。program 的三个字段均为 `pointsheet`，software 版本由点表三段拼成 |

模块 UUID 固定，心跳所用 `instance_uuid` 在进程创建时随机生成，心跳消息还另有运行期生成的 `msg_id`。启动版本导出的返回值没有用于决定是否继续运行，旧版本文件在本轮跳过导出时也不会被主动删除。版本文件生成供外部扫描的产物，扫描是否发生需由对端进程证据确认。[配置路径](../../../code/stub-charge/app/config/config.h#L10) · [版本文件实现](../../../code/stub-charge/app/version/version.c#L65) · [启动的导出调用](../../../code/stub-charge/stub-charge.c#L285) · [安装元数据](../../../code/stub-charge/stub.ini)

当前提交从任务表移除了此前每秒执行的 `report_dev_info_task`，加入设备参数请求与点表版本导出，并保留模块版本广播。排查版本上报时应分别核查启动文件、模块广播和点表中的 VCU 测点。[当前启动任务表](../../../code/stub-charge/stub-charge.c#L301)

### 8.2 CMake 规则与依赖

- 根 CMake 生成单个 release 可执行目标 `stub-charge`，声明最小 CMake 版本 2.8，C flags 追加 `-std=c99`。它扫描 `src/`、`app/`、`app/stub-core/` 的直接子目录，再收集 `utils/` 和根目录的源码。本次生成的编译目标含 22 个 C 文件。
- 要求的 package 为 `e2fsprogs-git 1.44.4`、`cjson-git 1.7.15`、`nanomsg-git 1.1.5`、`libcbor-git 0.10.2`、`collections-c-git 0.0.1`、`stub-linker-git 0.0.1`、`libev-git 4.33`。部分 cJSON 调用来自本机 SDK 提供的扩展 API，如 `cJSON_GetInt32Value`、`cJSON_GetStringValueEx`。
- 显式链接 `rcpv4-utils_static erk-log erk-utils stub-linker_static uuid collections-c cbor z nanomsg cjson ev pthread rt dl`。`x86_64` 与其他 processor 分支使用同一链接清单，前者额外定义 `x86_64`。交叉工具链和 SDK core 头库路径由构建环境提供。
- 安装至 `<prefix>/tools/stub-charge/`，包含程序、`stub.ini`、根点表和 `app_info.ini`。依赖动态库由外部 SDK 或系统提供。安装 RPATH 含基于 `$ORIGIN` 的本目录、祖先 lib 目录和相邻 `erk-agent/lib` 路径。
- CMake 没有注册测试目标，`UNIT_TESTING` 和 `MCC_TEST` 只出现在注释。主机与交叉构建配置下 `ctest -N` 均列出 0 个测试。

[CMake 包依赖](../../../code/stub-charge/CMakeLists.txt#L1) · [RPATH](../../../code/stub-charge/CMakeLists.txt#L19) · [目标和安装](../../../code/stub-charge/CMakeLists.txt#L66)

### 8.3 本机验证的结果及复现条件

在同一源码快照上做了两次独立的 CMake 配置。默认 x86_64 配置完成，编译因搜索路径缺少 `erk/erk-log.h` 失败。该配置还发现了本机 package registry 指向的 AArch64 依赖，故不能据此次 x86 配置判断 x86 目标可链接。使用现有 RK3576 工具链、AArch64 package 和 SDK core 头库路径后，编译、链接、安装均完成。

```bash
src=/home/tronlong/lyp/code/stub-charge
sdk=/home/tronlong/lyp/code/rootcloud-stp-sdk
cross=/home/tronlong/RK3576/rk3576_linux6.1_release/buildroot/output/rockchip_rk3576/host/bin/aarch64-buildroot-linux-gnu
build=$(mktemp -d /tmp/stub-charge-build.XXXXXXXX)

cmake -S "$src" -B "$build" \
  -DCMAKE_SYSTEM_NAME=Linux -DCMAKE_SYSTEM_PROCESSOR=aarch64 \
  -DCMAKE_C_COMPILER="${cross}-gcc" -DCMAKE_CXX_COMPILER="${cross}-g++" \
  "-DCMAKE_C_FLAGS=-D_GNU_SOURCE -DENABLE_ERK_LOG -I${sdk}/erk-core/include" \
  "-DCMAKE_EXE_LINKER_FLAGS=-L${sdk}/build/erk-core/erk-log -L${sdk}/build/erk-core/erk-utils -L${sdk}/build/erk-core/rcpv4-utils"
cmake --build "$build" --parallel 4
cmake --install "$build" --prefix "$build/staged"
file "$build/staged/tools/stub-charge/stub-charge"
readelf -d "$build/staged/tools/stub-charge/stub-charge"
ctest --test-dir "$build" -N
```

- 交叉编译器为 GNU 12.4.0。该命令依赖本机已配置的七个 CMake package。在其他环境应指定同架构、同 ABI 的 package 与 core 头库。
- 本次编译警告出在 `nn-send.c:67`，将 `cmd_request_t *` 传给期望 `const char *` 的 `stub_hex_dump`，以及 `stub-charge.c:271`，调用 `request_stub_network_status` 时缺少可见声明。CMake 另有最低版本兼容性弃用提示。
- 安装产物经 `file/readelf` 确认为 AArch64 小端动态链接 ELF，使用 `/lib/ld-linux-aarch64.so.1`，直接依赖包括 `libcollections-c.so`、`libcbor.so.0.10`、`libz.so.1`、`libnanomsg.so.5`、`libcjson.so.1`、`libev.so.4` 和系统运行库。安装目录核对到上述四个文件。

[缺声明的调用](../../../code/stub-charge/stub-charge.c#L268) · [函数原型](../../../code/stub-charge/app/stub-core/stub-network-metric/stub-network-metric.h#L10) · [指针类型警告处](../../../code/stub-charge/app/nn-send/nn-send.c#L65)

## 九、已核实的实现局限与影响条件

下表记录源码可确认的行为或缺口，并注明适用条件。是否已经影响现场设备，依据第十节对应链路的日志、报文或文件判定。

| 范围 | 源码证据与影响条件 |
| --- | --- |
| 点表通道和 DLC | `pointsheet_parse` 将读取 slot 的返回码赋给通道，合法非零 slot 也落入 0。 `data_rule_set` 跳过子规则匹配。根表本身为 slot 0，现行表不能证明多通道已生效。离线样例确认了 slot 赋值、CAN0/1 分组和 DLC 不过滤。[slot](../../../code/stub-charge/app/scp/scp.c#L370) · [子规则遍历](../../../code/stub-charge/app/scp/scp.c#L166) |
| 点表值安全与时效 | 装载缺少面向结构体、位宽、类型的完整校验，取值直接按偏移处理。根表统计中的位宽和位偏移在 8 字节 payload 内。测点无失效时间，周期型点可持续发送最后值，测点和全量扫描跨线程。[提取](../../../code/stub-charge/app/scp/scp.c#L71) · [上报条件](../../../code/stub-charge/app/scp/scp.c#L464) |
| 充电请求覆盖与回执 | 单槽覆盖，未设有效期、重发上限或独立待处理队列。回执查 PGN、复制 ID、清槽分属不同临界区，处理中插入新请求时可能误关联或清除新请求。同 PGN 只有帧级 PGN 匹配，没有独立流水号。[单槽更新](../../../code/stub-charge/app/j1939-app/j1939-app.c#L60) · [回执组合操作](../../../code/stub-charge/app/nn-recv/nn-recv.c#L84) |
| 桩状态边界 | 解析循环按数组长度写 `chg_sta_stat[i]`，缓存大小为 16，源码无长度上限检查。条目取值和压缩掩码见第五节，短数组保留旧值，工作线程更新状态和计数时主线程可能同时读取。车端如何解释保留值需按其协议确认。[缓存定义](../../../code/stub-charge/stub-charge.h#L101) · [解析](../../../code/stub-charge/app/stub-core/stub-cmd/stub-cmd.c#L220) · [输出](../../../code/stub-charge/app/output/output.c#L33) |
| 发布与持久化 | 发件队列本身仅在内存中，发送失败移除原条目，入队满丢队首，发送句柄被多个线程调用。参数回写和版本导出使用直接覆盖，相关返回值只能反映实现检查的阶段。SCP 心跳在线、发送返回、回执成功和云端入库是不同事实。[发件入队](../../../code/stub-charge/stub-charge.c#L44) · [消费](../../../code/stub-charge/app/stub-core/stub-handler/stub-handler.c#L153) · [编码文件](../../../code/stub-charge/app/config/config.c#L47) |
| 上报和响应错误路径 | 部分 JSON 组包后直接对返回缓冲区 `strlen`，例如 `scp_msg_report`、`stub_cmd_reply`、`report_location`。分配或序列化失败时缺少相应保护。`scp_msg_report` 收到 NULL 句柄会提前返回。充电回执先清请求，再尝试发布。[点表组包](../../../code/stub-charge/app/scp/scp.c#L601) · [命令回复](../../../code/stub-charge/app/stub-core/stub-cmd/stub-cmd-reply.c#L35) · [位置上报](../../../code/stub-charge/app/report/report.c#L173) |
| GPS 数值完整性 | 接收端只检查 `location_info` 存在。本机 cJSON 的 `cJSON_GetNumberValue` 对缺失或非数字节点返回 NaN。若用于格式化位置 JSON 的坐标、速度或高度带 NaN，文本解析可失败，而后续调用未保护空输出缓冲区。缺字段的主机探针观察到进程退出，完整字段样本通过。现场风险取决于 GPS 对端实际输入。[GPS 字段读取](../../../code/stub-charge/app/nn-recv/nn-recv.c#L150) · [cJSON Getter](../../../code/skes/skes-3rd-party/cjson-git/cJSON.c#L109) · [位置 JSON 处理](../../../code/stub-charge/app/report/report.c#L142) |
| 消息长度 | SCP JSON 入口使用 `cJSON_ParseWithLength`。GPS、MCU、蜂窝入口使用 `cJSON_Parse`，nanomsg 回调没有追加字符串终止符，部分调试日志同样按字符串读。对这些接口的结束约定依赖实际 T-Box 对端。[SCP 入口](../../../code/stub-charge/stub-charge.c#L27) · [三类解析](../../../code/stub-charge/app/nn-recv/nn-recv.c#L150) · [接收缓冲区处理](../../../code/stub-charge/src/nn-sock/nn-sock.c#L175) |
| 初始化和退出边界 | SCP 初始化失败可在 J1939 锁初始化之前进入包含该锁操作的释放路径。队列、接收标志和线程创建的部分返回值未检查。T-Box `nn_poll` 失败立即退出接收线程，主循环未据此重建该线程。信号处理直接执行日志及配置操作或解引用全局句柄，启动时存在句柄尚未赋值的窗口。[启动顺序](../../../code/stub-charge/stub-charge.c#L116) · [信号与退出](../../../code/stub-charge/stub-charge.c#L188) · [线程创建](../../../code/stub-charge/stub-charge.c#L294) · [T-Box 轮询](../../../code/stub-charge/src/nn-sock/nn-sock.c#L284) |

## 十、现场排查与归因

### 10.1 固定现场版本和工作目录

有设备访问权限时，先记录 PID、进程工作目录和对应部署产物。取版本文件时一并记录修改时间，避免把上次启动的落盘当作当前状态。命令仅用于读取现场状态。

```bash
pid=$(pidof stub-charge)
# 有多个 PID 时，先选定待分析的单个 PID。
readlink "/proc/$pid/exe"
readlink "/proc/$pid/cwd"
ls -l "/proc/$pid/cwd/Pointsheet_info1.json" "/proc/$pid/cwd/app_info.ini"
sha256sum "/proc/$pid/cwd/Pointsheet_info1.json"
stat /tmp/stub-charge.ver /tmp/pointsheet.ver /tmp/stub-charge.ini
cat /tmp/stub-charge.ver /tmp/pointsheet.ver
ss -ntp
tail -n 120 /tmp/stub-charge.log
```

### 10.2 按症状追踪

| 症状 | 按顺序收集的证据 |
| --- | --- |
| 进程退出、反复拉起或无输出 | 查启动日志和使用的二进制，核对 cwd、点表读取、动态库和 11215/11216/11225 的本机对端。查 T-Box `nn_poll failed` 后接收线程是否退出 |
| filter 有值，点表无值或只有空表 | 核对进程使用的 JSON、通道、完整 CAN ID、报文位偏移、收到首样本、`udif` 或 `scems[0]`。有 filter 只能说明独立链路可工作 |
| 点值看似停住但仍定时出现 | 对照原始收帧时间、包内上报时间和点表周期。周期分支会上报缓存值，收到新包与测点更新需要分别验证 |
| 充电通知或取消预约没收到车端结果 | 对齐命令头 `msg_id` 和条目 `cmd_id/type`，检查必填字段及槽位覆盖，再对齐 CAN0 BAM 头、分包和车端 `0x98EDFF00` 的 PGN、标志，然后看 11215 的 SCP 回复 |
| 车端主动取消没到平台 | 按 `0x98EEFF00`、DLC 8、PGN `0x1FF07` 校验输入。检查 `cmd_req` 是否落在同值去重窗口，最后比对 `charge_cancel` 事件与平台接收 |
| 充电桩状态显示异常 | 确认命令的 `status` 个数、元素值、上一组缓存和回复，按 500 ms 轮次观察 26002 与 CAN0 的 `0x98EEFF01`。应用回复和车端状态显示各自核实 |
| 整车编码为空或写入失败 | 确认 11215 的 `req_dev_param_info`、对端处理和 11216 的 `vehicleParam/set/vehicleCode`。核对 `data.data.value`、进程权限、响应 `code`、对应架构的文件路径内容 |
| MCU 和 CAN 授时表现不同 | 查 network metric 中实际选中的默认端点和 `status`，观察 26008 的 MCU 校时。CAN 授时直接查 26002、`0x98EFFF00`、系统时间及时区，车端实际应用时间用对端证据确认 |
| GPS、VIN、CSQ 只缺一路 | GPS 查 16005 和 `location_info`。VIN 查 16002/16003 的分片及位图。CSQ 查 38001 的蜂窝响应。对应核对 11215 的 GPS 或 filter 属性 |

归因记录建议同时保留设备与版本、时间基准、输入证据、处理分支、输出证据及无法覆盖的对端区间。C 源码中的函数名、成功日志、某个端口已建立连接各自只能支持相应层的判断。

## 十一、核验记录与未覆盖范围

| 手段 | 结果或范围 |
| --- | --- |
| 源码与历史 | 对照 65 个跟踪文件及构建清单，核对入口、任务表、三个线程、SCP/T-Box 端口与活跃发送调用。参考历史有 `6fb5cd7` 点表 pver 6、`31fb47f` 模块版本文件和 `d832e4e` 整车编码同步及点表版本导出。历史意图和当前行为分别以提交与当前代码认定 |
| 本机 SDK 对照 | 查阅 stub-linker 主题映射和 JSON envelope、SCP adapter 端口及 `GET-VIN` 映射、cJSON 扩展接口。引用的本机 SDK 与设备实际集成版本需要现场比对 |
| 结构索引 | 用 Graphify 在临时目录生成 C 结构索引，结果 393 个节点、871 条边，部分头文件有提取警告。它用于搜索入口，调用、条件和常量以源码人工复核 |
| 包与点表 | 统计根 JSON 和三个 ZIP 中的 JSON，读取六个 XLSX。三个 `Pointsheet.xlsx` 与同包 JSON 逐点关联并对照 11 个字段。另核对 IO 模板的工作表和参数 ID 行数，适配车型以实际部署为准 |
| 离线点表 | 主机上直接链接本仓库 `scp.c` 与本机依赖源码。确认 `EV.1.6`、收帧前空数据表、通道差异、不执行 DLC 过滤、slot 取值、周期重报、变化阈值、实际偏移，以及 `EST.1.2` 字符串偏移被忽略。样本见第六节 |
| 离线 BAM | 主机上直接编译本仓库请求打包与 BAM 实现，用内存记录替换 `nn_send`。核实通知、取消预约的打包分段、通知补位、单槽覆盖和清槽行为。样本见第五节 |
| 离线业务链路 | 使用实际源码的 JSON 命令、CAN/T-Box 回调、上报、组包和配置读写，将发布和 CAN 出口换为内存记录，时钟可控，整车编码文件写入临时路径。核验设备参数请求及回写、充电回执、主动取消、桩状态、GPS、VIN、CSQ 和 MCU 版本。细节见第四、五、七节 |
| 静态核对 | 主循环调度、并发与退出、SCP 心跳和联网、版本广播、版本文件、两类授时、原始 CAN 上报开关按调用和实参核对。并发交错、端到端时序、对端动作仍需实测 |
| 构建验证 | 主机默认配置通过、编译失败。AArch64 完成编译、链接、安装及 ELF/依赖检查，保留两条编译警告。无 CTest 用例可执行 |
| 现场待核 | 未连接目标 T-Box、充电桩、CAN 总线或生产 SCP。未在目标板启动产物。云端服务逻辑、不同设备的软件/点表组合、物理 CAN 发送成功、车端响应时序与状态含义均需对应部署与现场证据 |

分析文件放在会话工作目录，引用按本机目录布局定位。离线探针及其样本位于临时目录。本仓库第三方哈希、INI 和摘要代码按调用边界及构建单元核对。SDK 和 T-Box 的全量实现、归档 IO 模板与平台模型的映射属于外部核验范围。
