# 04 — SKES Qt 桥接

分析基线为生产源码 `73661c3`。`SkesQtBridge` 把 Qt 的 `auth`、`cmd_control`、`query` 请求接到持久化设置、实时快照、周期 CAN 和 PDO，也从实时状态构建 Qt 属性推送。工时另经 CAN 和 Stub IPC 发送，下电命令与异常事件经 io_mng。入口配套见 [Qt 联调指南](../../../interfaces/qt/Qt联调指南.md)。

## 一、生产装配与生命周期

`DisplayBridgeFactory::Create` 在 `VEHICLE_FORKLIFT` 下按 `display_bridge=skes_v1` 创建；`SkesDisplayBridge::start` 从 profile 读 `skes_pub_url`、`skes_sub_url`、`skes_publish_interval_sec`、`skes_full_sync_interval_sec`，默认 localhost 19225、19226、0.5 s、5.0 s。主入口先建 CAN TX 和车型 PDO 处理器，再执行 Bridge Init/Start，最后才启动 CAN 接收线程。退出先停止 CAN 接收，再停 Bridge、PDO、CAN TX。见 `can/display_bridge_factory.cc:15`、`can/display_bridge_factory.cc:38`、`main.cc:313`、`main.cc:341`、`main.cc:370`、`main.cc:461`、`main.cc:495`、`vehicles/forklift/skes_qt_bridge.h:25`。

| 函数 | 初始化顺序与失败行为 |
| --- | --- |
| `SkesQtBridge::Init`｜`vehicles/forklift/skes_qt_bridge.cc:2843` | 清设置内存，生成工时 IPC session、重置序列与发送状态，登记 CAN0 `0x31C`（100 ms 标准）及 `0x31D`（500 ms 扩展）。掉电加载抛错或默认值回写失败返回 -1。成功后恢复 `0x31D` 待发位，发送一次临时刷卡状态并先准备工时帧。 |
| `SkesQtBridge::Start`｜`vehicles/forklift/skes_qt_bridge.cc:2880` | 重复 Start 返回 0，空 loop 或非正间隔返回 -1，完整同步间隔夹到至少与增量相同。先清理前次资源并起算首包等待。relay PUB connect 输入端，SUB connect 输出端，全量订阅并在软件层挑 topic。两个 relay socket 和主 SUB 的 `NN_RCVFD` 为必需资源，失败清理并返回 -1。 |
| Start 的辅助 socket｜`vehicles/forklift/skes_qt_bridge.cc:2938`、`vehicles/forklift/skes_qt_bridge.cc:2957`、`vehicles/forklift/skes_qt_bridge.cc:2975`、`vehicles/forklift/skes_qt_bridge.cc:3016` | io_mng 命令 26008 PUB、工时 IPC PUSH、io_mng 回执 16008 SUB、事件 48000 SUB。全部 connect。各辅助 socket 建立失败单独记录，关闭该路已有句柄，relay 继续运行。两条 io_mng SUB 以 `NN_RCVFD` 和 `EV_READ` 驱动。 |
| Start 的 watcher｜`vehicles/forklift/skes_qt_bridge.cc:3060` | 主 SUB 进 `OnQtCmd`。状态计时器进 `OnPubTimer`；亮度每 2 s 补写一次，计 15 次后主动停；独立 `0x31C` 采样每 100 ms 刷新并启动时立即刷一次；然后启动帧发送管理器。PDO watcher 已由车型 handler 注册。 |
| `CleanupBridgeResources`、`SkesQtBridge::Stop`｜`vehicles/forklift/skes_qt_bridge.cc:431`、`vehicles/forklift/skes_qt_bridge.cc:3122` | 先按 started 标记停止三个定时器、三个 I/O watcher、帧发送定时器，再关闭六个 socket。清理状态与工时发送基线、首包就绪和计时状态，以便重新 Start。调用方传入原 loop，周期帧管理器自身会保留已注册条目及帧载荷。 |

除 CAN 接收线程可调用的 `skesBridgeSendShutSoc`，桥接状态和回调由启动流程以及 libev 主线程维护。实时快照与缓存字段通过 `RealtimeStatusManager` 的锁读取和更新，帧数据另由每条目互斥锁保护。SQLite 设置读取、合并、提交由跨模块共享的持久化锁包住。见 `vehicles/forklift/skes_qt_bridge.cc:653`、`vehicles/forklift/skes_qt_bridge.cc:943`、`core/realtime_status_manager.cc:742`、`core/realtime_status_manager.cc:1978`、[CAN 帧调度](05_can_tx.md)。

## 二、消息封装与收发

| 函数 | 字节、校验与结果 |
| --- | --- |
| `NowMs`、`GenMsgId`｜`vehicles/forklift/skes_qt_bridge.cc:188`、`vehicles/forklift/skes_qt_bridge.cc:198` | 前者用 `system_clock` 生成 Unix 毫秒，供回执及状态。后者生成随机 UUID。虽然注释称备用，`Init` 实际用它生工时 IPC session。周期和超时用各自的单调时间。见 `vehicles/forklift/skes_qt_bridge.cc:2843`。 |
| `BuildMsg`｜`vehicles/forklift/skes_qt_bridge.cc:247` | 编码 `[u8 topic_len][topic][u32le payload_len][JSON]`，JSON 紧凑输出并替换非法 UTF-8。topic 超过 255 字节或 payload 超过 1 MiB 返回空串。外层 JSON 目前 `version="1.0"`，封包沿用源码标注的 SKES v0.8 协议。 |
| `SkesPublish`｜`vehicles/forklift/skes_qt_bridge.cc:274` | 公用 Qt PUB 封装，以 `NN_DONTWAIT` 发送。构建失败、发送负返回或长度不完整返回 -1 并打印 caller，完整发送返回长度。 |
| `ExtractJson`｜`vehicles/forklift/skes_qt_bridge.cc:316` | 确保 topic 长度和四字节 payload 长度可读，然后检查 1 MiB 上限及实际剩余字节。只解析声明区间，用禁用异常的 JSON parser，要求结果是对象。声明载荷后的附加字节不会解析。 |
| `SafeJsonString`、`OnQtCmd`｜`vehicles/forklift/skes_qt_bridge.cc:384`、`vehicles/forklift/skes_qt_bridge.cc:2078` | SUB 以 `NN_MSG` 非阻塞排空，解码后释放消息。读取头字段时先安全取字符串。只处理 `/skes/filter`，其中 `request/auth`、`request/properties/cmd_control`、`request/properties/query` 分发相应 handler。未知分发组合可按关联 ID 回 -2。非 request 且有 ID 通常回 -3，properties response 被直接丢弃以避免 relay 自回送形成循环。处理器抛出标准异常时尝试回 -3，未知异常只记录，事件循环继续。 |
| `SendAuthResponse`、`SendPropertiesResponse`｜`vehicles/forklift/skes_qt_bridge.cc:1098`、`vehicles/forklift/skes_qt_bridge.cc:1123` | 都把原 `msg_id` 放在 `action=response` 外层，`id=""`，`data.result` 和 `data.message` 为业务结果。properties 还带 `data.type`，只有非空数组才附加 `data.data`。输出业务日志时未读取发布结果。 |
| `PushSingleIntProp`｜`vehicles/forklift/skes_qt_bridge.cc:297` | 立即发 `post/properties/filter_table` 单属性消息，条目由 `index=-1/property_name/data_type=int/data` 组成，无 `msg_id`。用在回中、预设高度、一键水平和高度停止的置位/归零通知。该发送不推进周期状态的差分基线。 |

## 三、认证、持久化与亮度

| 函数 | 数据与边界 |
| --- | --- |
| `LoadPersistentState`、`WritePersistentState`｜`vehicles/forklift/skes_qt_bridge.cc:345`、`vehicles/forklift/skes_qt_bridge.cc:347` | 包装共享 `PersistentStateStore` 的 SQLite Load/Save。保存失败输出具体错误并返回 false。 |
| `PersistentString`、`PersistentInt`｜`vehicles/forklift/skes_qt_bridge.cc:356`、`vehicles/forklift/skes_qt_bridge.cc:367` | 字符串必须为字符串。整数必须为 JSON 整数且落在传入上下限。字段缺失用默认值，非法类型或超界也回退并打印诊断。 |
| `SetPassword`、`VerifyPassword`｜`vehicles/forklift/skes_qt_bridge.cc:933`、`vehicles/forklift/skes_qt_bridge.cc:939` | 设密码检查 4～16 字节，校验直接比对当前字符串。当前掉电口径为既有明文格式。 |
| `SavePersistent`｜`vehicles/forklift/skes_qt_bridge.cc:943` | 拿 `g_persist_file_mutex` 后读完整共享状态，保存本模块字段以保留工时、里程等他处字段。移除历史 `passwordKdf/passwordIterations/passwordSalt/passwordHash`。提交字段包括密码、速度档、转向档、一键水平停止、语言、亮度、刷卡禁用、LOGO、临时刷卡、自动校时、时区与 24 小时制。 |
| `LoadPersistent`｜`vehicles/forklift/skes_qt_bridge.cc:974` | 恢复密码并清认证标记。速度档、转向档允许 0～2，其余开关多为 0/1，时区 0～70、亮度 0～100。无值首次默认亮度 75、LOGO 开、自动校时开、24 小时制开，其他设置取 0。恢复时区/NTP，再同步 `system`、`testCalibration`、尝试写背光，最后回写规范化字段。回写失败导致 Init 失败，前述系统副作用已发生。 |
| `RestoreFrameFromSettings`、`SteeringModeCanBits`｜`vehicles/forklift/skes_qt_bridge.cc:1067`、`vehicles/forklift/skes_qt_bridge.cc:135` | 恢复 `0x31D` 的速度档、水平停止、转向档。转向 1/2 对应 Byte3 `01/10`（bit2:bit1），其他值为 0。速度档、转向档实际 UI 状态仍由 CAN `0x31A/0x31B` 更新。另用扩展 `0x4D1` 发送一次掉电保存的临时刷卡位，未消费发送返回码。 |
| `BrightnessToHw`、`ApplyBrightness`｜`vehicles/forklift/skes_qt_bridge.cc:170`、`vehicles/forklift/skes_qt_bridge.cc:179` | 亮度百分比端点对应硬件 5 和 255，中间为 `5 + floor(250*(pct/100)^2)`。写 `/sys/class/backlight/backlight/brightness`，节点打不开直接返回，函数不向设置应答返回硬件结果。 |

`HandleAuth` 要求非空 `msg_id`，缺少对象 `data` 回 -1。子动作 `verify` 校验密码并设置全局 `s_auth_verified`，成功 0，错误 -4。`changePassword` 校验旧密码（-4）和新长度（-3），保存失败恢复内存原值、回 -5。`getAuthStatus` 直接发 `result=0/authVerified`。`factoryReset` 保存旧值以备写入失败回滚，默认密码、亮度 75、LOGO=1、其余数组清零，提交成功后清认证标记、恢复帧、立即写亮度。当前工厂重置分支没有同步执行启动加载时的时区/NTP和 realtime 缓存更新。其他 auth 动作回 -2。认证标记为进程级，`HandleCmdControl` 及 `factoryReset` 分支未读取该标记作门控。见 `vehicles/forklift/skes_qt_bridge.cc:1153`、`vehicles/forklift/skes_qt_bridge.cc:1179`、`vehicles/forklift/skes_qt_bridge.cc:1202`、`vehicles/forklift/skes_qt_bridge.cc:1215`、`vehicles/forklift/skes_qt_bridge.cc:1289`。

## 四、`HandleCmdControl` 的属性执行表

要求非空 `msg_id`、对象 `data`（缺失 -1）、数组 `data.data`（缺失 -3）。逐项按 `property_name` 处理，跳过非对象条目。常规同步条目回 `property_name/result/data_type/data`，若值校验失败后直接 `continue`，该项可能只体现在总 `result`。未知属性回 -2。掉电失败的通用 lambda 恢复内存旧值并设 -7，各属性分支负责把帧、显示缓存或本地效果恢复到提交值。单条请求中已执行属性可先于后续坏字段生效，外层异常边界不会回滚整组。见 `vehicles/forklift/skes_qt_bridge.cc:1289`、`vehicles/forklift/skes_qt_bridge.cc:1311`、`vehicles/forklift/skes_qt_bridge.cc:1886`、`vehicles/forklift/skes_qt_bridge.cc:1906`。

### 周期帧和刷卡

| `property_name` | 输入、帧位与反馈 |
| --- | --- |
| `speedMode` | 0 经济、1 标准、2 高速，写 CAN0 扩展 `0x31D` Byte0 bit0–1，提交失败恢复旧位。界面实际档位由 `0x31A` 回传。见 `vehicles/forklift/skes_qt_bridge.cc:1333`。 |
| `steeringMode` | 要求 JSON 整数 1 或 2，分别为 180°/360°，写 `0x31D` Byte3 bit1–2 并持久化，失败恢复旧位。按钮实心状态由 `0x31B` 的反馈更新。见 `vehicles/forklift/skes_qt_bridge.cc:1352`。 |
| `wheelCentering` | 要求 JSON 整数 1，置 Byte3 bit0 约 2 s。置位及归零同时更新 `mainScreen.wheelCentering` 并发即时 POST。见 `vehicles/forklift/skes_qt_bridge.cc:1375`。 |
| `cabinFan` / `ptc` / `headLight` / `rearLight` / `forkMonitor` | 依次写 Byte0 bit2/3/4/5/6，C++ 取整型并按非零置位。除 PTC 外同步原输入到 `mainScreen` 同名缓存。PTC 只回显请求值。前大灯反馈 `headLightStatus` 有独立显示字段。见 `vehicles/forklift/skes_qt_bridge.cc:1391`、`vehicles/forklift/skes_qt_bridge.cc:1398`、`vehicles/forklift/skes_qt_bridge.cc:1404`、`vehicles/forklift/skes_qt_bridge.cc:1412`、`vehicles/forklift/skes_qt_bridge.cc:1420`、`vehicles/forklift/skes_qt_bridge.cc:2269`。 |
| `heightPreset1` 至 `heightPreset5` | 分别置 Byte1 bit0–4 约 1 s。请求值只读来打印诊断，实际进入分支即触发。置位和归零各发同名即时 POST。见 `vehicles/forklift/skes_qt_bridge.cc:1429`、`vehicles/forklift/skes_qt_bridge.cc:1443`、`vehicles/forklift/skes_qt_bridge.cc:1457`、`vehicles/forklift/skes_qt_bridge.cc:1471`、`vehicles/forklift/skes_qt_bridge.cc:1485`。 |
| `oneTouchLeveling` | Bool 化整型输入。非零置 Byte1 bit5 约 1 s，0 调 `ClearPulseBit` 立即清位并丢弃待执行复位。置、清和自然到期均同步 `mainScreen` 并发即时 POST。见 `vehicles/forklift/skes_qt_bridge.cc:1500`。 |
| `heightPositioning` | 高度定址停止，进入分支就置 Byte1 bit6 约 1 s，置位和到期归零各发即时 POST。周期列表中的同名值来自 `kHeightStopSetting`，该动作没有将脉冲写入这一设置。见 `vehicles/forklift/skes_qt_bridge.cc:1520`、`vehicles/forklift/skes_qt_bridge.cc:2305`。 |
| `horizontalStopSetting` | Bool 化整型，写 Byte1 bit7 并掉电保存，失败恢复旧位。见 `vehicles/forklift/skes_qt_bridge.cc:1531`。 |
| `softwareEnable` | Bool 化整型，写 Byte7 bit0 及 `chache.testCalibration.softwareEnable`，这一设置保存在本次进程生命周期的帧缓冲，整进程重启从零初始化。见 `vehicles/forklift/skes_qt_bridge.cc:1545`。 |
| `disableCardSwipe` / `displayLogo` | 仪表本地逻辑，Bool 化后更新设置与 `chache.testCalibration`，提交失败恢复。见 `vehicles/forklift/skes_qt_bridge.cc:1556`、`vehicles/forklift/skes_qt_bridge.cc:1572`。 |
| `tempCardSwipe` | Bool 化并先保存设置、同步缓存。随后每次执行用最终保存值构建 CAN0 `0x4D1` 扩展帧，DLC 8，Byte0 bit1 表示模拟状态。当前将 CAN send 返回值留在发送层日志。见 `vehicles/forklift/skes_qt_bridge.cc:1587`。 |

周期帧控制同步结果反映校验、缓冲更新或设置提交。实际 CAN 发送由 100 ms 调度 tick 驱动，`0x31D` 每 500 ms 判发。按钮反馈、脉冲清零和持久化具有各自时间点。见 [CAN 帧调度](05_can_tx.md)、[转向与回中](../../../interfaces/qt/转向与一键回中_UI对接.md)。

### 本地设置、计量与 PDO

| `property_name` | 输入和副作用 |
| --- | --- |
| `screenBrightness`、`language`、`volume` | 亮度夹至 0～100 并保存，用实际提交值写 sysfs。语言写入系统缓存并持久化，命令分支无显式 0/1 范围校验而加载时限制 0/1。音量写顶层 `settings.warningSound`，该分支不保存。见 `vehicles/forklift/skes_qt_bridge.cc:1608`、`vehicles/forklift/skes_qt_bridge.cc:1623`、`vehicles/forklift/skes_qt_bridge.cc:1630`。 |
| `totalMileage` / `totalWorkHours` | 要求有限且非负，调用 `SetTotalMileage` 或 `SetTotalWorkHours`。分别为公里与显示小时，回执使用 double 输入值与保存结果。未保存回 -7。见 `vehicles/forklift/skes_qt_bridge.cc:1641`、`vehicles/forklift/skes_qt_bridge.cc:1660`、`core/realtime_status_manager.cc:2939`。 |
| `clearMaintenanceAlert` / `confirmMaintenance` | 同一路径，非零才调用 `ConfirmMaintenance` 按工时节点推进。成功条目 `data=1`，失败为 0 且 -7。后续状态由故障信息缓存发布。见 `vehicles/forklift/skes_qt_bridge.cc:1679`。 |
| `driveSettings.*` / `pumpSettings.*` | 先查 PDO 定义及可写标记。普通值通过 U32 校验，仅五个高度地址按米输入并换算至整毫米。`HeightAddressIndex` 精确匹配名字中的 1～5，`FillPdoEchoValue` 将对应 U32 毫米转回 double 米，其余回传原始整数。未知项 -5，非法值 -3。读旧值后异步写，回调成功返回读回值或已获 ACK 的目标值，失败回 -6 和旧值并发 `param_rollback`。见 `vehicles/forklift/skes_qt_bridge.cc:1247`、`vehicles/forklift/skes_qt_bridge.cc:1261`、`vehicles/forklift/skes_qt_bridge.cc:1694`、`vehicles/forklift/skes_qt_bridge.cc:1720`、`vehicles/forklift/skes_qt_bridge.cc:1764`、[VCU PDO](06_vcu_pdo_manager.md)。 |
| `autoSetDateTime`、`timezoneIndex`、`twentyFourHoursFormat` | 两个开关 Bool 化，时区夹至 0–70。先保存，失败恢复旧内存值，再用最终值启停 NTP、应用时区或缓存纯显示格式。见 `vehicles/forklift/skes_qt_bridge.cc:1829`、`vehicles/forklift/skes_qt_bridge.cc:1841`、`vehicles/forklift/skes_qt_bridge.cc:1855`。 |
| `systemDate` / `systemTime` | 每项独立调用 `TryApplySystemTime` 补齐另一半时间，回执带原字符串和实际处理结果。见 `vehicles/forklift/skes_qt_bridge.cc:1866`、`vehicles/forklift/skes_qt_bridge.cc:1876`。 |

PDO 的正常用法为一项一请求。合法异步写将 `can_rc` 标作 -99，临时的 `item.result=1` 通常不发送，由最终回调回答。若把普通控制与 PDO 混在同一个数组，PDO 入口可能先发已经累计的普通结果，之后的普通结果也可能被 -99 跳过。数组后续错误还可能覆盖 -99，导致同步和异步均用同一 ID 回答。见 `vehicles/forklift/skes_qt_bridge.cc:1696`、`vehicles/forklift/skes_qt_bridge.cc:1816`、`vehicles/forklift/skes_qt_bridge.cc:1906`。

## 五、查值与状态投影

`QueryOneProperty` 为每条记录 `property_name/data_type/ts/index=-1/result`，成功携带 `value`。只按第一个点切分。带点且首段在 `kCacheSections`（system、mainScreen、ioStatus、faultInfo、versionInfo、runStatus、driveSettings、pumpSettings、bmsData、fuseBoxStatus、testCalibration、rfidData）时查 `chache.section.field`，其他查顶层 `section.field`，裸字段直接查顶层。缺失字段 -7、读取异常 -1。普通字段的 `data_type` 沿用请求提示或默认 string，PDO 高度和值类型由定义覆盖。RFID 历史特例把数组序列化为字符串，非数组回 `"[]"`。每项各取一次状态快照，同组查询允许跨不同缓存时点。见 `vehicles/forklift/skes_qt_bridge.cc:1952`、`vehicles/forklift/skes_qt_bridge.cc:1958`。

`HandleQuery` 对无 ID 请求仅记录；数组缺失时发同 ID 空数组。有效数组跳过非对象与空属性名，逐项读取缓存。识别任一驱动/泵前缀时尝试启动对应整个分区的后台读，之后发当前已构造的 `response/properties/query`。没有外层总结果字段。后台结果由后续状态包同步。生产桥接已初始化 `real_manager`，`QueryOneProperty` 内直接用该指针。见 `vehicles/forklift/skes_qt_bridge.cc:2011`、`vehicles/forklift/skes_qt_bridge.cc:2040`、`vehicles/forklift/skes_qt_bridge.cc:2055`。

### `BuildAndPublishStatus` 与 `OnPubTimer`

- PUB 可用且存在管理器才进入取值。第一次还要求 `HasReceivedCanFrame(0, 0x18FE7C03, 1)`，避免把启动 JSON 的 `vcuPowerCmd=0` 作实际下电。就绪后保持，通过一个加锁复制的快照构建整张属性表。该门控只在周期发布路径，查询、控制和工时计时独立。见 `vehicles/forklift/skes_qt_bridge.cc:2150`、`core/realtime_status_manager.cc:1978`、`core/realtime_status_manager.cc:1983`。
- `add_prop` 固定输出 `index=-1/property_name/data_type/data`。三个缓存读取 lambda 用 `chache` 及默认值恢复缺失和类型错误，其中 int 显式把 boolean 映射到 1/0。版本、BMS、保险盒、RFID 仍有若干直接 `.value()` 的访问，坏类型可使本轮状态构建异常，`OnPubTimer` 捕获并记录后继续以后的定时轮次。见 `vehicles/forklift/skes_qt_bridge.cc:2173`、`vehicles/forklift/skes_qt_bridge.cc:2215`、`vehicles/forklift/skes_qt_bridge.cc:2507`、`vehicles/forklift/skes_qt_bridge.cc:2834`。
- 从末尾逆向去重，形成当前按名索引和保序数组，`faultCount` 因晚出现而选 `faultInfo` 的值。首帧/强制/满全量周期发全部，平时仅发每项 JSON 与上次成功基线不同的项。无变化且未到全量周期直接返回。完整交给 nanomsg 后才推进基线与全量计时，失败留待后续尝试。每 20 个实际状态包打统计日志，RFID 业务字段、网络格或上下电变化另打印，RFID sequence 和 heartbeat 自身不触发变化诊断。见 `vehicles/forklift/skes_qt_bridge.cc:2616`、`vehicles/forklift/skes_qt_bridge.cc:2635`、`vehicles/forklift/skes_qt_bridge.cc:2656`、`vehicles/forklift/skes_qt_bridge.cc:2687`、`vehicles/forklift/skes_qt_bridge.cc:2716`。

| 属性组 | 来源、类型和特殊口径 |
| --- | --- |
| `system`、设置 | `networkSignal`、`platform_connection` 来自系统缓存。亮度、语言、刷卡/LOGO、自动校时、时区和 24 小时格式从 `s_settings` 取现值。系统日期和时间由 Qt 本地时钟显示。顶层 statusIcons、GPS 与 warningSound 的周期投影代码当前注释。见 `vehicles/forklift/skes_qt_bridge.cc:2253`、`vehicles/forklift/skes_qt_bridge.cc:2305`、`vehicles/forklift/skes_qt_bridge.cc:2319`。 |
| `mainScreen` | ready/wrench、座椅/安全带、脚刹/手刹、前灯状态、风扇/灯/货叉监控命令镜像、水平和回中状态、速度档、电量、行驶/轮向、转向档、叉重为 int；车速、门架倾角、货叉高度、转向角、总/单次里程和显示/单次工时为 double。独立 `cumulativeTotalWorkHours` 周期属性未启用。见 `vehicles/forklift/skes_qt_bridge.cc:2261`、`vehicles/forklift/skes_qt_bridge.cc:2284`、`vehicles/forklift/skes_qt_bridge.cc:2294`。 |
| `ioStatus` | 加速、角度、制动和手柄等 AI，升降/属具、座椅和制动等输入开关，升降/风扇/属具 DO，转向/伸缩/下降 PWM，转向/行走/油泵电机状态和载重轮 PWM，都从同名缓存读 int。见 `vehicles/forklift/skes_qt_bridge.cc:2340`、`vehicles/forklift/skes_qt_bridge.cc:2354`、`vehicles/forklift/skes_qt_bridge.cc:2375`。 |
| `faultInfo` | faultCount、user/vcu/drive/steer/pump/bms/bcm 的错误标志及保养 alert/pending 为 int，下次保养小时为 double。faultList 数组 dump 到 string，错误或缺失回 `"[]"`，Qt 再解码。见 `vehicles/forklift/skes_qt_bridge.cc:2384`、`vehicles/forklift/skes_qt_bridge.cc:2401`。 |
| `runStatus` | 三电机目标速度、实际速度与温度，行走/泵扭矩、各 IGBT 温度取 int，转向电机电流取 double。桥接读取已解码缓存。见 `vehicles/forklift/skes_qt_bridge.cc:2417`、`vehicles/forklift/skes_qt_bridge.cc:2437`。 |
| `versionInfo` | 仪表软/硬版本、VIN、VCU 软件版本为 string；各 MCU/BMS/BCM 软件版本、VCU 工时为 int；仪表工时/里程为 double。行走、转向、泵 MCU 工时均取主屏显示总工时。meterCode 用 `DeviceIdFromConf`，首次从 `/opt/conf.ini` 的 `[dev] id` 裁剪空白读取，静态保留到进程退出，缺失为空。见 `vehicles/forklift/skes_qt_bridge.cc:208`、`vehicles/forklift/skes_qt_bridge.cc:2456`、`vehicles/forklift/skes_qt_bridge.cc:2495`。 |
| `bmsData` | `voltage/current/cellVoltMax/cellVoltMin/controlVoltage` 为 double，SOC、绝缘、电芯温度、继电器/充电、自检、VCU 供电与 ON 唤醒为 int。controlVoltage 为 MCU 低压控制电源的伏特数，与电池总电压分别取值。见 `vehicles/forklift/skes_qt_bridge.cc:2503`、`vehicles/forklift/skes_qt_bridge.cc:2522`。 |
| `fuseBoxStatus`、`rfidData` | K5/7/9/10/11/12 和 F5–24 从 boolean 转 int（1 故障）；DI 1–7、DO 1–6、心跳、C11/C12 比例为 int。RFID 当前心跳、状态、序号、解锁时长为 int、卡号和解锁时间为 string，历史走查询。见 `vehicles/forklift/skes_qt_bridge.cc:2542`、`vehicles/forklift/skes_qt_bridge.cc:2557`、`vehicles/forklift/skes_qt_bridge.cc:2581`。 |
| `driveSettings`、`pumpSettings` | 循环 PDO 参数表，同一个地址定义用于 read/write、查询和周期投影。地址 21～25 按毫米转米 double，其余为原 U32/int 类型标签。缺失或类型错以对应零值回退。见 `vehicles/forklift/skes_qt_bridge.cc:2594`、[70 项地址字典](06_vcu_pdo_manager.md#五地址字典)。 |

## 六、时间、电源与工时出口

| 函数 | 调用链及现场边界 |
| --- | --- |
| `ApplyTimezone`｜`vehicles/forklift/skes_qt_bridge.cc:752` | 71 项索引对应 IANA 名，越界回 0/北京。先 unlink `/etc/localtime` 再建立指向 zoneinfo 的 symlink，然后设本进程 `TZ` 并 `tzset`。链接失败只记录，返回 void，可能发生系统与进程显示不一致。时区表和 Qt 下拉采用同一索引。见 `vehicles/forklift/skes_qt_bridge.cc:525`、`skes-ui/skes-main_fork-lift/Gadget_SystemSettings_ModifySystemTime.qml:162`。 |
| `NtpInitScript`、`ChronyInitScript`、`RunInitScript`、`SetNtpEnabled`｜`vehicles/forklift/skes_qt_bridge.cc:809`、`vehicles/forklift/skes_qt_bridge.cc:813`、`vehicles/forklift/skes_qt_bridge.cc:777`、`vehicles/forklift/skes_qt_bridge.cc:855` | 优先无启动序号的 init 文件，回退 `S49ntp/S49chrony`。同步顺序启停 chronyd、ntpd，PTP 调用仍注释。通过 `posix_spawn` 执行脚本与参数， stdout/stderr 重定向到 `/dev/null`。等待子进程退出但不消费退出码，也没有本地等待超时。成功日志和设置应答只反映调用路径。 |
| `TryApplySystemTime`、`SetSystemClockUtc`｜`vehicles/forklift/skes_qt_bridge.cc:880`、`vehicles/forklift/skes_qt_bridge.cc:735` | 日期或时间其一缺失用当前本地时间补齐。校验年 1970–2106、月日时分，接受 24 小时或 AM/PM，`mktime` 后复核组件以拒绝归一化非法日期和超 U32 epoch。非法 -3，系统钟失败 -6。置 `CLOCK_REALTIME` 成功后异步发 MCU 写 RTC；主动发送函数不把命令结果回传给手动设时应答。 |
| `SendTimeSetToMcu`、`SendShutSocToMcu`、`skesBridgeSendShutSoc`｜`vehicles/forklift/skes_qt_bridge.cc:603`、`vehicles/forklift/skes_qt_bridge.cc:629`、`vehicles/forklift/skes_qt_bridge.cc:656` | 同为 16B 包，12B 头含 pid、tag、cmd_idx=0、cmd_len=4 和清零保留区。tag 100 的 4B 载荷为 UTC 秒；tag 105 的载荷以 EN 开头。两者非阻塞发送并检查长度。CAN 路径首次有效帧即为 0 或状态由 1 转 0 时调用下电包装，连续 0 不重复。见 `core/realtime_status_manager.cc:1195`、`core/realtime_status_manager.cc:1210`、`core/realtime_status_manager.cc:1270`。 |
| `OnIomngCmdReply`、`OnIomngEvent`｜`vehicles/forklift/skes_qt_bridge.cc:660`、`vehicles/forklift/skes_qt_bridge.cc:701` | 回执排空裸结构消息，按 tag 105 与长度取 ACK，0 表示 MCU 接受命令，结果仅记日志。事件排空 JSON，扫描 `event.all.data` 行的第二列，事件码 20 调 `SetPowerOffAbnormalFault(true)`，通过 faultList 产生 INERR001。故障由事件入口决定，常规关机画面读取 `vcuPowerCmd`。 |
| `Encode0x31cCumulative`、`Encode0x31cDisplayHours`、`Refresh0x31cFrame`、`PublishWorkmeter`｜`vehicles/forklift/skes_qt_bridge.cc:2729`、`vehicles/forklift/skes_qt_bridge.cc:2738`、`vehicles/forklift/skes_qt_bridge.cc:2796`、`vehicles/forklift/skes_qt_bridge.cc:2750` | 从一个快照得到累计小时、总里程、显示小时。向下取整、24/24/16 位限幅后更新 `0x31C`。累计小时、总里程还经独立 PUSH 发给 Stub，首次和变化立即尝试、稳态约 10 s 补发。负返回时重试，日志限频。见 [工时与发送调度](05_can_tx.md)。 |

## 七、Qt 对端与核对范围

- Qt 桥接回调经 `Qt::QueuedConnection` 投递到 Qt 线程。周期 POST 和 query 共用 `updateFromJson`，先取 `data`，缺失改取 `value`。控制/认证按另一套 response 回调投递，PDO 自己跟踪当前写消息 ID 和队列。见 `skes-ui/skes-main_fork-lift/VehicleController.cpp:3304`、`skes-ui/skes-main_fork-lift/VehicleController.cpp:4450`、`skes-ui/skes-main_fork-lift/VehicleController.cpp:4779`、`skes-ui/skes-main_fork-lift/VehicleController.cpp:4795`、`skes-ui/skes-main_fork-lift/VehicleController.cpp:4818`、`skes-ui/skes-main_fork-lift/VehicleController.cpp:4840`。
- `VehicleController` 的 `networkSignal` 和 `platform_connection` 分别更新，`Gadget_BmsParam` 选信号格图标并在 1–4 格时显示平台连接图标。仪表软件显示、供电及 MCU 电压由对应属性更新。见 `skes-ui/skes-main_fork-lift/VehicleController.cpp:3341`、`skes-ui/skes-main_fork-lift/Gadget_BmsParam.qml:94`、`skes-ui/skes-main_fork-lift/Gadget_BmsParam.qml:106`、[网络、平台与 MCU](08_network_mcu.md)、[下电接口](../../../interfaces/qt/下电关SoC_UI对接.md)。
- 静态核对识别出注释与实现的几处差异。工时刷新由独立 100 ms 定时器驱动，首包门控只约束周期状态；`heightPositioning` 为实时脉冲，`kHeightStopSetting` 仍出现在周期投影，未进入持久化收发字段；时区/NTP/亮度本地操作、nanomsg 发送返回、设备实际动作分别有各自结果。与设备、冻结条件和时序相关的回归见 [核对工单](11_核对与工单.md)。
