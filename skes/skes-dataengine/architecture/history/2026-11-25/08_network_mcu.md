# 08 — 网络、平台指标和 MCU 状态

基线为生产 `skes-dataengine` 的 `73661c3`。本篇按 `core/network_status_query.*`、`core/stub_network_metric_client.*` 和 `core/mcu_status_query.*` 的调用顺序展开。启动与退出见 [01 主程序](01_main.md)，Qt 消费见 [04 Qt 桥接](04_skes_qt_bridge.md)。

## 一、运行路径与字段

| 来源 | 配置和通信 | 内存字段及取值 | 谁写入 |
| --- | --- | --- | --- |
| 固定 TCP 探测 | `8.8.8.8:53`，直接 TCP connect，超时参数 1000 ms，每次完成后等 5 s | `statusIcons.networkSignal`，可达 `1`、不可达 `3` | 探测线程写 `g_network_signal`，普通消息处理在状态锁内投影。`main.cc:113`、`main.cc:146`、`core/realtime_status_manager.cc:2229` |
| 蜂窝 modem | `network_query_port=38001`、`network_query_interval=5.0`，本机 nanomsg REQ/REP | `chache.system.networkSignal`，明确无 SIM 为 `-1`，其余 `0` 到 `4` 格 | modem 查询线程交回快照，libev 主线程写状态。`main.cc:486`、`main.cc:530`、`core/network_status_query.cc:341` |
| SDK 平台会话 | `stub_network_request_url=tcp://127.0.0.1:11215`、`stub_network_status_url=tcp://127.0.0.1:11216`，客户端分别为 PUB 和 SUB | `chache.system.platform_connection`，默认 forwarder 的 MQTT 会话在线为 `1`，离线为 `0` | SDK 查询线程通过回调写入，主程序启动时先置 `0`。`main.cc:277`、`main.cc:426` |
| io_mng MCU | `tcp://127.0.0.1:38000`，本机 nanomsg REQ/REP，主程序间隔固定 5 s | `chache.bmsData.controlVoltage`，单位 V，精度 0.1 V | `VEHICLE_FORKLIFT` 编译分支启动 MCU 线程，线程写入有效值。`main.cc:534`、`core/mcu_status_query.cc:110` |

profile 实际值见 `profiles/forklift/vehicle_profile.json:30`、`profiles/forklift/vehicle_profile.json:40`。模板分别以 `1`、`0`、`0`、`0.0` 初始化上述四项，见 `profiles/forklift/realtime_status.json:10`、`profiles/forklift/realtime_status.json:25`、`profiles/forklift/realtime_status.json:240`。Qt 桥的 `networkSignal` 取 `chache.system.networkSignal`，平台状态取同层的 `platform_connection`，BMS Seq22 取 `controlVoltage`。公用 `UpdateField` 在 `mutex_` 下更新三个层级并输出日志。见 `vehicles/forklift/skes_qt_bridge.cc:2256`、`vehicles/forklift/skes_qt_bridge.cc:2539`、`core/realtime_status_manager.cc:742`。

```mermaid
flowchart LR
    Probe[固定 TCP 探测线程] --> Atomic[g_network_signal]
    Atomic --> Nano[普通消息更新]
    Nano --> Icons[statusIcons.networkSignal]
    Timer[libev timer] --> Modem[蜂窝查询线程]
    Modem --> Async[libev async]
    Async --> Signal[chache.system.networkSignal]
    SDK[SDK 指标线程] --> Platform[chache.system.platform_connection]
    MCU[MCU 查询线程] --> Voltage[chache.bmsData.controlVoltage]
    Signal --> Qt[Qt 属性]
    Platform --> Qt
    Voltage --> Qt
```

## 二、固定 TCP 探测

### `TcpProbeReachable`、`NetworkProbeThread`、`MarkNetworkOffline`

- `TcpProbeReachable` 建 IPv4 `SOCK_STREAM`，以 `fcntl` 设 `O_NONBLOCK`，通过 `inet_pton`、`htons` 拼接地址。`connect` 即刻成功直接置真，`EINPROGRESS` 等 `poll(POLLOUT)` 再查 `SO_ERROR`，最后关闭 fd。函数直接拨 TCP，期间没有发送 DNS 报文。`fcntl`、`inet_pton`、`getsockopt` 的返回值未检查，尤其 `SO_ERROR` 查询失败时 `err` 初值 `0` 仍可被判可达。见 `main.cc:113`。
- `NetworkProbeThread` 第一次启动即探测，原子缓存写 `1/3`，再用条件变量等 5 s。退出先清 `g_network_probe_running` 并通知，再 join，正在 `poll` 的当前探测可以继续到返回。初始化时缓存 `-1` 表示尚无结果。见 `main.cc:142`、`main.cc:450`、`core/realtime_status_manager.cc:109`。
- `UpdateRealtimeStatusFromNanomsg` 在状态锁内消费缓存。即使 JSON 解析为 discarded 或没有 `data` 数组，也会走网络投影。探测缓存变化本身没有触发状态提交，普通消息长时间静默时 `statusIcons.networkSignal` 可保留模板或上一值。探测线程创建失败时 `MarkNetworkOffline` 当场写缓存和图标为 `3`，并把蜂窝格数初始化为 `0`，周期蜂窝查询仍会独立启动。见 `core/realtime_status_manager.cc:2220`、`core/realtime_status_manager.cc:2347`、`main.cc:213`、`main.cc:517`。

## 三、`network_status_query` 蜂窝请求和投影

### （A）快照和 wire 契约

`CellularStatus()` 初始 `signal_strength=-1`、`signal_quality=0`、`sim_present=-1`，网络类型和运营商为 `Unknown`，注册、数据在线及合成连接均为 false。内存里同时维护最新快照、查询 worker 的条件变量、结果 watcher、日志基线和上次 UI 格数。见 `core/network_status_query.h:18`、`core/network_status_query.h:29`、`core/network_status_query.cc:28`。

`QueryModem` 发纯 JSON 字节 `{"ts":<epoch_ms>,"status":{"network":["cellular"]}}`。`ts` 来自 `time(nullptr) * 1000`，分辨率为秒。解析从响应的 `status.network.cellular` 读取下列字段。收到的 `ts`、`model` 和 `imei` 没有参与连接判定，查询回包也没有比较时间戳。见 `core/network_status_query.cc:81`、`core/network_status_query.cc:245`。

| JSON 字段 | `ParseModemResponse` 的实际规则 |
| --- | --- |
| `csq` | 取整数，`0–31` 存入强度并按整数 `(csq * 100) / 31` 算百分比，其余为 `-1/0`，包括 `99`。`core/network_status_query.cc:114` |
| `sim_present` | 接受 JSON boolean 及整数 `0/1`。缺失、其他值或其他类型保留 `-1`。`core/network_status_query.cc:132` |
| `network_type` | 数值 `0/1/2/7` 分别对应 `No Service`、`2G`、`3G`、`4G`，其余为 `Unknown`。`core/network_status_query.cc:144` |
| `operator`、`iccid` | 优先用非空 `operator`。只有存在且为空字符串时才从 `iccid` 前 7 字符识别 `8986040/8986041` 中国移动、`8986010/8986011` 中国联通、`8986030/8986031` 中国电信。`core/network_status_query.cc:166` |
| `register` | 本地 `1` 或漫游 `5` 视为注册。`core/network_status_query.cc:192` |
| `network_online` | JSON 值与数字 `1` 相等才视为在线，最终 `is_connected = is_registered && is_network_online`。`core/network_status_query.cc:199` |

解析主体只设一个异常捕获。JSON 语法出错返回默认快照，若后半段字段类型转换出错，可返回前半段已写的字段，连接标志按当时进度停在默认值。根节点缺少 `status.network.cellular` 时也返回默认快照。见 `core/network_status_query.cc:81`、`core/network_status_query.cc:204`、`core/network_status_query.cc:210`。

### （B）逐函数调用链

| 函数 | 操作和边界 |
| --- | --- |
| `IsSameCellularStatus` `core/network_status_query.cc:51` | 逐项比较 CSQ、SIM、网络类型、运营商和三个连接标志，百分比由同一 CSQ 派生，省去独立比较。仅用于正长度回包的日志去重。 |
| `AdjustQueryInterval` `core/network_status_query.cc:62` | 只在主循环有有效 watcher 时重设定时器。联网取配置周期，未联网取 `min(配置周期, 1.0)`。周期改变时从结果消费时刻重新起算，周期相同沿用当前定时器。 |
| `QueryModem` `core/network_status_query.cc:218` | 每次建立一个 `AF_SP/NN_REQ`，同一个超时值分别写入 `NN_RCVTIMEO`、`NN_SNDTIMEO`，此处未检查两个 setsockopt 的返回。连接 `tcp://127.0.0.1:<port>`，发送请求，接收正长度时复制并释放 `NN_MSG` 缓冲后解析。建 socket、连接、发送或接收失败记录日志并返回默认快照，开启的 socket 会关闭。接收零字节也落入失败分支，此分支未像 MCU 查询那样检查并释放可能的空消息缓冲。日志中的 `BootMs` 来自进程启动的 `steady_clock`，与请求 `ts` 使用不同时间基准。`main.cc:195`。 |
| `ApplyLatestStatus` `core/network_status_query.cc:301` | 持锁复制最新快照后释放锁，再按下表算显示值并调整定时器。格数变化才写状态和打印，`g_last_applied_signal_bars` 初始 `-2`，即使管理器为空也会推进日志及格数基线。 |
| `OnResultAsync` `core/network_status_query.cc:361` | libev async 回调只调用 `ApplyLatestStatus`。多个 worker 结果之间共享同一个快照，回调消费当时的最新值。 |
| `RequestQuery`、`OnQueryTimer` `core/network_status_query.cc:363`、`core/network_status_query.cc:371` | timer 只设置请求标志并唤醒 worker，标志为 bool，忙时的多个 tick 合成一次待处理请求。 |
| `QueryWorker` `core/network_status_query.cc:373` | 等运行标志或请求标志，在锁内消费请求后释放锁，用固定 `1000 ms` 参数进行一次查询。结果包括默认失败快照均覆盖 `g_latest_status`，再向传入的实际 libev loop 发 async。主线程不承担 nanomsg 阻塞收发。 |
| `QueryCellularStatus` `core/network_status_query.cc:397` | 同步单次接口，默认端口 `38001`、超时 `1000 ms`，直接调用 `QueryModem`。当前生产装配无调用点。它共享 `QueryModem` 的日志基线，源码未提供同步调用与周期 worker 并行时的日志锁。`core/network_status_query.h:47`。 |
| `StartPeriodicQuery` `core/network_status_query.cc:401` | 已启动时返回 true 并沿用原参数。首次启动检验 loop、端口 `1–65535` 和 `interval_sec > 0`，但代码仅用 `<= 0` 拒绝非法周期，没有显式 `isfinite`。先起 async，创建线程失败则注销 async 并清 loop，再起常规周期 timer，最后主动投递首次查询。 |
| `StopPeriodicQuery` `core/network_status_query.cc:447` | 已停时返回。优先用保存的 loop，先停 timer，再清 worker 标志、通知并 join，随后注销 async、清请求和 loop。停止不取消正在执行的 I/O，不重置最新快照和去重基线。启动与停止由控制线程串行调用。 |
| `GetLatestStatus` `core/network_status_query.cc:465` | 持快照锁返回拷贝，含最后一次失败结果，当前生产装配无调用点。 |

| UI 条件 | `chache.system.networkSignal` |
| --- | --- |
| 明确 `sim_present == 0` | `-1`，覆盖下面两条规则。 |
| SIM 已插入或未知，未满足注册且数据在线 | `0`，即使 modem 仍报告上次的 CSQ。 |
| SIM 已插入或未知，已注册且数据在线 | `CSQ <= 0` 为 `0`，`1–7` 为 `1`，`8–14` 为 `2`，`15–19` 为 `3`，`20–31` 为 `4`。 |

去重针对格数，状态日志则能看到格数没变的网络类型、运营商和注册变化。一次超时会将蜂窝 UI 推到 `0`，并回到最快周期，除非上一结果已经导出 `0` 且间隔本来就在最快档。适配现场问题时宜区分 `sim_present=0`、`sim_present=-1` 以及收到非零 CSQ 但尚未注册或联网。见 `core/network_status_query.cc:273`、`core/network_status_query.cc:307`、`core/network_status_query.cc:329`。

## 四、`stub_network_metric_client` SDK 平台会话

### （A）帧和 JSON

收发使用相同的 topic `/stub/network/metric`，格式为 `[uint8 topic 长度][topic 原始字节][本机 uint32 正文长度][JSON 正文]`，正文与 topic 都没有额外终止符。`NetworkMetric` 保存端点地址、插件类别、协议、状态和默认端点标记。连接监视器是单个默认 forwarder 会话。见 `core/stub_network_metric_client.h:23`、`core/stub_network_metric_client.h:26`、`core/stub_network_metric_client.h:72`。

| 函数 | 输入、结果和失败处理 |
| --- | --- |
| `EqualsIgnoreCase` `core/stub_network_metric_client.cc:28` | 先比长度再逐字节比较小写值，用 `unsigned char` 送 `tolower`。适用于消息类别、动作、插件、协议和状态，地址仍按原字符串比较。 |
| `ReadString`、`ReadBool` `core/stub_network_metric_client.cc:37`、`core/stub_network_metric_client.cc:45` | 前者要求字段存在、为字符串且非空，后者要求 JSON boolean，数字 `0/1` 不通过。 |
| `DecodeMetricFrame` `core/stub_network_metric_client.cc:54` | 拒绝空指针、头部不足、topic 长度 0、topic 不匹配、正文长度 0 或不等于剩余实际字节数。用 `memcpy` 读取本机字节序长度，失败时保持输出字符串，成功只提取正文。 |
| `ParseBroadcast` `core/stub_network_metric_client.cc:84` | 根对象须有 `type=status`、`action=broadcast` 和 `data` 数组。每项要求 `address`、`plugin_type`、`status` 为非空字符串，`default_endpoint` 为 bool，优先取 `protocol`，缺失或无效时尝试 `protocol_type`。先写临时 vector，单项无效或解析异常拒绝整包且保留原输出。空数组格式有效并返回空列表。 |
| `BuildRequestFrame` `core/stub_network_metric_client.cc:122` | 编码 `{"version":"","id":"","ts":<epoch_ms>,"msg_id":"dataengine-<pid>-<epoch_ms>","action":"request","type":"status","data":[]}`。JSON 超过 `UINT32_MAX` 返回空字符串，正常按同一 wire 格式发送。 |
| `CurrentTimeMillis` `core/stub_network_metric_client.cc:223` | 用系统时钟 Unix epoch 毫秒填请求，接收新鲜度和发送调度另用 `steady_clock`。 |

广播可为查询快照或异步通知，消费者只依据当前收包时间和帧内顺序更新。未使用广播的 `ts`、`msg_id` 做请求关联或包排序。见 `core/stub_network_metric_client.cc:84`、`core/stub_network_metric_client.cc:372`。

### （B）`PlatformConnectionMonitor` 状态机

`UpdateMetric` 仅处理 `plugin_type=forwarder`、`default_endpoint=true`、地址非空、协议 `MQTT` 或 `TCP`、状态 `connected/connecting/disconnected` 的条目。识别到新地址时先替换地址并清除旧 MQTT 会话，再应用当条状态。见 `core/stub_network_metric_client.cc:147`。

| 目标状态 | 地址未变化时的结果 |
| --- | --- |
| MQTT `connected` | 在线 `1`。 |
| MQTT `connecting`、`disconnected` | 离线 `0`。 |
| TCP `connected` | 保持 MQTT 标志，刷新有效指标时间。 |
| TCP `connecting`、`disconnected` | 清 MQTT 标志，置离线 `0`。 |

- `ApplyBroadcast` 按数组顺序逐项应用，因此同一广播里多个合格条目的先后会影响最终结果。只要识别到至少一项，就用本地收到时间续期。非默认、非 forwarder、未知协议或状态及有效空数组均不会续期。见 `core/stub_network_metric_client.cc:178`。
- `ExpireIfStale` 在已有目标记录且 `now - last_target_metric_ >= 180 s` 时调用 `Reset`。`Reset` 清地址、MQTT 标志、最后时间和有效记录标志，`value()` 以 `1/0` 暴露 MQTT 标志。过期后仍持续查询，下一条合格的 MQTT `connected` 可以恢复。见 `core/stub_network_metric_client.cc:192`、`core/stub_network_metric_client.cc:199`、`core/stub_network_metric_client.cc:201`、`core/stub_network_metric_client.cc:216`。

### （C）`StubNetworkMetricClient` 的线程和恢复

| 函数 | 具体行为 |
| --- | --- |
| `StubNetworkMetricClient`、`~StubNetworkMetricClient` `core/stub_network_metric_client.cc:231`、`core/stub_network_metric_client.cc:238` | 移入两个 URL 和回调并常量保存，析构调用 `Stop`。启停和析构由同一控制线程串行执行，状态回调由 worker 执行且不能重入启停。`core/stub_network_metric_client.h:107`。 |
| 复制构造、复制赋值 `operator=` `core/stub_network_metric_client.h:128`、`core/stub_network_metric_client.h:129` | 两者均声明为 `delete`，实例独占线程和 socket。 |
| `Start` `core/stub_network_metric_client.cc:240` | 已运行直接成功，否则先 `Stop` 回收旧线程。拒绝空 URL 或空回调，线程建立失败清运行标志并返回 false。返回 true 仅代表 worker 建立，SDK 是否可达由后续收包反映。 |
| `OpenSockets` `core/stub_network_metric_client.cc:269` | 先打开 `AF_SP_RAW/NN_SUB` 并订阅空前缀再 connect，STUB 帧的首字节为 topic 长度，因此随后按解出的 topic 过滤。再打开 `AF_SP_RAW/NN_PUB` 并 connect 请求端，SUB 接收和 PUB 发送超时分别配置 250 ms，任一步出错都关闭已开的两个 socket。 |
| `CloseSockets` `core/stub_network_metric_client.cc:315` | 关闭有效 PUB、SUB 句柄并置 `-1`，可重复调用。运行期间由 worker 操作，控制线程的兜底关闭在 join 之后。 |
| `WaitForReconnect` `core/stub_network_metric_client.cc:326` | 等 5 s 或退出通知，使用与 `Stop` 相同的 mutex 串联条件检查和退出通知。 |
| `PublishStatus` `core/stub_network_metric_client.cc:331` | 与上次成功发布的值相同则跳过，初始基线为 `0`。回调抛异常时捕获并记录，发布基线不前移，后续再尝试发布同一值时可重试。 |
| `Loop` `core/stub_network_metric_client.cc:344` | socket 初始化失败就等 5 s 重试。每次打开后约 500 ms 首次发快照请求，之后按上次发送结束后 10 s 计划下一次请求。送收 `EAGAIN/ETIMEDOUT/EINTR` 继续循环，坏帧或坏 JSON 被跳过，`NN_MSG` 缓冲用带 `nn_freemsg` 删除器的 `unique_ptr` 回收。有效广播先更新 monitor 后发布，循环中检查过期。其他 I/O 错误进入异常路径，关闭 socket、清会话、发布 `0`、等 5 s 重建。正常退出也关闭 socket、清会话并发布 `0`。 |
| `Stop` `core/stub_network_metric_client.cc:258` | 在重试 mutex 下清运行标志，通知等待、join 后兜底关 socket。已进入收、发、回调时等当前操作返回，250 ms 是单次 I/O 预算。 |

主程序将平台指标视为辅助显示，线程创建失败时继续使用启动值 `0`。单纯收包超时只触发轮询和新鲜度检查，达到 180 s 才收回此前在线状态。`main.cc:479`、`core/stub_network_metric_client.cc:385`。

## 五、`mcu_status_query` 控制电压

### （A）请求、响应与电压单位

固定向 `tcp://127.0.0.1:38000` 发 `{"ts":<epoch_ms>,"status":{"io":["mcu"]}}`。`ts` 取系统时钟毫秒。源码按 io_mng 等待 MCU 响应的注释留出 7000 ms，为发送和接收分别设置。响应路径为 `status.io[]`，条目要求 `dev` 为大小写精确的 `"mcu"` 且 `params` 为对象，读取 `params.mcu_pwd_volt`。例如 `11729 mV` 得到 `11.7 V`。见 `core/mcu_status_query.cc:26`、`core/mcu_status_query.cc:36`、`core/mcu_status_query.cc:71`、`core/mcu_status_query.cc:82`。

### （B）逐函数

| 函数 | 行为 |
| --- | --- |
| `ParseControlVoltage` `core/mcu_status_query.cc:36` | `status.io` 须为数组。遍历跳过不符合设备类型、字段缺失、非数值、非有限或负值的项，取第一份合法值。执行 `round(mV / 100.0) / 10.0`，`0 mV` 是有效值。结构查找或 JSON 解析异常及找不到有效候选均返回 `nullopt`。 |
| `QueryControlVoltage` `core/mcu_status_query.cc:63` | 建 `AF_SP/NN_REQ`，依次检查发送超时配置、接收超时配置和 connect。发送后只收一次，随即关闭 socket。正长度响应复制、释放后进入解析，零长度或接收失败时也按指针有无释放缓冲并返回 `nullopt`。 |
| `QueryWorker` `core/mcu_status_query.cc:110` | 启动即查询。只对存在的 `optional` 写 `chache.bmsData.controlVoltage`，成功时每次写入，包括与上一采样相同的值。随后才等配置间隔，因此两次开始之间包含前次收发时间，失败同样等待间隔。 |
| `StartPeriodicQuery` `core/mcu_status_query.cc:127` | 检查 manager 和有限正间隔，已存在 joinable 线程时沿用它。创建失败清运行标志并返回 false。manager 在 worker 生命周期内须有效。`core/mcu_status_query.h:12`。 |
| `StopPeriodicQuery` `core/mcu_status_query.cc:145` | 无 worker 时直接返回，否则清运行标志、通知条件变量并 join。等待间隔可以被通知打断，正在执行的 REQ I/O 仍按各自超时返回。若退出请求正好穿过进入 `wait_for` 的条件检查，通知与检查未共用锁，停止延迟仍可能包含间隔等待。 |

失败回包、缺少 MCU 电压、数值非法或短时断开都保留状态中的上一成功值，初始无采样时表现为模板 `0.0`。代码未给电压缓存附带更新时间或离线标志。此路径无 libev timer，MCU 与 SDK worker 通过带锁的 `UpdateField` 直接写入，蜂窝 worker 则经 libev async 在主线程更新。见 `core/mcu_status_query.cc:110`、`core/realtime_status_manager.cc:742`、`core/network_status_query.cc:373`。

## 六、观察边界

- TCP 探测、蜂窝格数、MQTT 平台标记拥有独立数据源。外部 TCP 端点不可达时，modem 已注册并在线仍能显示信号格数。TCP 连通或收到 SDK 的 TCP `connected` 时，仍取 MQTT 会话作为平台状态依据。`main.cc:146`、`core/network_status_query.cc:329`、`core/stub_network_metric_client.cc:168`。
- SDK 的配置错误、协议错误和无目标指标表现不同。空 URL 导致 `Start` 失败，socket 初始化错误进入定期重试，合法帧但指标无法识别时只让先前值自然过期。`core/stub_network_metric_client.cc:240`、`core/stub_network_metric_client.cc:350`、`core/stub_network_metric_client.cc:379`。
- 生产 `stop_all` 先停 modem、MCU，再停 TCP 探测及 GPS，最后停止普通订阅、平台客户端和桥。SDK worker 退出时通知的 `0` 仍写入本进程状态，退出前是否已经被 Qt 定时发布取决于主循环是否继续消费。见 `main.cc:444`、`main.cc:552`、`core/stub_network_metric_client.cc:404`。台架与主机覆盖见 [10 构建和验证](10_build_validation.md)。
