# 02 — CAN 接收、去重与车型工厂

## 一、线路与报文契约

`io_mng` 的 CAN PUB → 每路一个 nanomsg SUB → 单个 CAN 接收线程 → 实时状态解析 → 车型回调。两条业务分支共用一次解包，实时状态分支受相同帧限频，车型回调在实时状态分支返回后逐帧执行。通道由 SUB 地址的数组下标确定，CAN0 对应第一个地址。接收配置在启动前写入全局变量，映射表和去重器在接收线程内一次构造。见 `can/can_receiver.cc:33`、`can/can_receiver.cc:73`、`can/can_receiver.cc:161`、`main.cc:238`。[主程序的装配与关闭顺序](01_main.md)

| 项目 | 契约与实现 |
| --- | --- |
| 通道数与地址 | `CAN_CHN_MAX=8`，接收器校验实际数在 1～8。默认启用 2 路，初始地址数组前 3 项为本机 TCP 16002/16003/16004。实际通道数、地址和映射位置由主程序配置。见 `can/can_receiver.h:14`、`can/can_receiver.cc:33`。 |
| 二进制帧 | 当前 ABI 下 `can_frame_t` 为 20 字节。偏移 0 为 `uint32_t can_id`，4 为 `uint16_t can_dlc`，6 为 `uint16_t rsv_ms`，8 为 8 字节数据，16 为 4 字节 `rsv`。接收端按本地结构布局 `memcpy`。接收路径未引用两个保留字段，也未用其参与时间或内容比较。见 `can/can_receiver.h:23`、`can/can_receiver.cc:147`、`can/can_frame_deduplicator.h:66`。 |
| 批量与长度 | 一次消息可以含多个完整帧，帧数取消息字节数除以 `sizeof(can_frame_t)` 的商。尾部不足一帧记录告警后忽略，DLC 大于 8 单独跳过，DLC 0 仍可分发。应用分支还要各自检查最小 DLC。见 `can/can_receiver.cc:147`。 |
| 回调参数 | `CanFrameCallback` 接收原始 ID、载荷、有效字节数和零基通道，`data` 指向接收线程局部帧的数组，跨调用保留时须复制。回调与 libev 线程并发，注册回调的互斥锁只保护函数对象的复制/替换。见 `can/can_receiver.h:32`、`can/can_receiver.cc:173`。 |
| 状态映射 | 叉车 profile 将同帧保活设置为 100 ms，映射文件仅定义 `0x0CF00400` 的 `can_rpm`（位偏移 24、长度 16、缩放 0.125）。主界面、故障、计时和 RFID 的直接解析在状态管理器，PDO 有独立车型回调。见 `profiles/forklift/vehicle_profile.json:36`、`profiles/forklift/can_config.json:2`。[状态解析](03_realtime_status_manager.md) |

## 二、接收器逐函数分析

| 函数 | 调用阶段、分支和结果 |
| --- | --- |
| `ReportCanStartup` | 接收线程第一次上报结果时，在 `s_startup_mutex` 内写入成功标志和完成标志，释放锁后通知等待者。后续调用因 `s_startup_done` 已置位直接返回，运行期异常因此不会改写已经上报的启动结果。见 `can/can_receiver.cc:57`。 |
| `SetCanFrameCallback` | 加 `s_callback_mutex` 移入新回调，空函数清除注册。接收线程对每个有效帧先在同一锁内复制，随后在锁外调用。一次已复制的旧回调仍可以执行完毕。见 `can/can_receiver.cc:67`、`can/can_receiver.h:42`。 |
| `ProcessCanMessage` 初始化 | 前置条件是调用方已准备按下标排列的 SUB socket。循环实际使用 `g_can_channel_num`，`can_rcv_cnt`、`can_chn`、`is_power_down`、`is_sleep`、`store_ascii` 均为保留参数。填 `NN_POLLIN`，从 `g_can_config_path` 用文件加载器取配置，空表返回 `-1` 并上报启动失败。错误日志提到数据库，当前路径只调用文件加载器。取得配置并构造去重器后上报启动成功。见 `can/can_receiver.h:49`、`can/can_receiver.cc:73`、`can/can_receiver.cc:97`。 |
| `ProcessCanMessage` 循环 | `nn_poll` 每次最多等 200 ms。超时继续，停机导致的错误退出正常，其他 poll 错误结束循环并返回 `-1`。可读时以 `NN_MSG/NN_DONTWAIT` 接收，`EAGAIN` 跳过，其他接收错误记录后处理后继通道。单个有效帧取一次单调时钟，经 `ShouldParse` 决定状态更新，再调车型回调、检查统计周期。完整批次最后 `nn_freemsg`。循环识别停机时返回 0。见 `can/can_receiver.cc:127`、`can/can_receiver.cc:147`、`can/can_receiver.cc:180`。 |
| `CanServerThread` | 再验通道数。每路依次创建 `AF_SP/NN_SUB`、用空前缀订阅全部消息、连接 `g_can_urls[i]`。任一步失败时关闭已建 socket、清运行标志、上报失败。处理函数退出或抛异常后记录异常，补报启动结果（如尚未上报），关闭各路 socket 并清运行标志。见 `can/can_receiver.cc:192`、`can/can_receiver.cc:209`、`can/can_receiver.cc:240`。 |
| `StartCanReceiver` | 如果已有线程可 join 且仍运行，直接返回 true。此前线程已结束则先 join。清握手标志，置运行标志后创建工作线程，线程创建异常返回 false。主调方等条件变量，失败则回收线程。成功表示 socket 配置及本地解析映射已就绪，链路对端的首帧尚待接收。见 `can/can_receiver.h:63`、`can/can_receiver.cc:263`。 |
| `StopCanReceiver` | 清原子运行标志并 join。socket 由接收线程关闭。退出检查覆盖 poll 循环、通道循环和批内帧循环。200 ms 是 poll 超时，已有同步状态解析/回调的耗时另外计入。见 `can/can_receiver.h:70`、`can/can_receiver.cc:127`、`can/can_receiver.cc:291`。 |

## 三、`CanFrameDeduplicator`

接收器在线程本地持有该对象。缓存键是 `channel + raw_can_id`，`Key::operator==` 比较两者，`KeyHash::operator()` 混合两个字段。每条 `Entry` 缓存 8 字节空间、有效 DLC、上次送状态解析和上次收到的单调时间。构造默认容量 1024，传入容量 0 时取 1，间隔 0 关闭限频。见 `can/can_frame_deduplicator.h:21`、`can/can_frame_deduplicator.h:40`、`can/can_frame_deduplicator.h:138`。

| 函数 | 判定及可观察结果 |
| --- | --- |
| `ShouldParse` | 入口要求 DLC ≤ 8，首先累加 `received`。间隔为 0 时直接放行。豁免帧也直接放行，开启限频时额外统计 `exempt_passed`。上述两个路径均不入缓存。普通帧新键首次解析并初始化两个时间点。已有键每次刷新 `last_seen`，DLC 不同或前 DLC 个有效载荷字节不同均记为内容变化。变化或 `now-last_parsed >= interval` 时解析并刷新内容和 `last_parsed`，其他情况只计 `same_data_skipped`。例如间隔 100 ms 时，内容相同的 99 ms 帧抑制，100 ms 帧放行，任意提前的变化帧也放行。见 `can/can_frame_deduplicator.h:55`。 |
| `MustAlwaysParse` | 仅此处对豁免判定使用清除最高位的 ID。CAN0 `0x222` 和 CAN1 `0x4D1/0x4D2` 始终通过状态解析闸门。缓存键仍保留原始 ID，状态管理器另行规范 ID。见 `can/can_frame_deduplicator.h:165`、`core/realtime_status_manager.cc:811`。 |
| `EvictLeastRecentlySeen` | 缓存满且新键到达时线性扫描，淘汰 `last_seen` 最早的一项并累加 `evicted`。判据是上次收帧，抑制帧也会刷新。见 `can/can_frame_deduplicator.h:69`、`can/can_frame_deduplicator.h:171`。 |
| `LogIfDue` | 限频关闭时直接返回。首次调用设统计起点，至少 5 s 后的首个有效帧业务回调结束后汇总 raw、parsed、skipped、exempt、evicted 和当前缓存大小，百分比为整数。只清计数，缓存保留。无有效帧时不会定期输出。见 `can/can_frame_deduplicator.h:105`、`can/can_receiver.cc:180`。 |
| `TrackedFrameCount` / `stats` | 前者返回缓存大小，后者返回当前统计结构的只读引用，统计清零后同一引用反映新值。接收线程外调用需要满足对象串行使用的前提。见 `can/can_frame_deduplicator.h:131`。 |

## 四、工厂及接口契约

### CAN 车型协议

| 接口或函数 | 调用约定与当前实现 |
| --- | --- |
| `ICanProtocolHandler::~ICanProtocolHandler` / `protocolName` | 虚析构支持基类所有权销毁，`protocolName` 返回实现持有的零结尾字符串。叉车实现固定为 `forklift_vcu_v1`。见 `interfaces/i_can_protocol_handler.h:17`、`interfaces/i_can_protocol_handler.h:47`、`can/can_handler_factory.cc:37`。 |
| `ICanProtocolHandler::init` / `ForkliftCanHandler::init` | 主循环开始前传入 libev loop，成功 0，loop 至 stop 仍有效。叉车转交 `VcuPdoManager::Init` 后返回 0，上电 70 参数三轮读代码保留在注释中。见 `interfaces/i_can_protocol_handler.h:20`、`can/can_handler_factory.cc:17`。 |
| `ICanProtocolHandler::onFrameReceived` / `ForkliftCanHandler::onFrameReceived` | CAN 接收线程运行，实现负责并发安全。接口支持原始 ID、0～8 字节和通道。当前转发只判断原始 ID 等于 `0x222` 且长度至少 8，不读取 channel。带最高位标志的 ID 即使通过去重豁免，也不会命中这个转发条件。见 `interfaces/i_can_protocol_handler.h:28`、`can/can_handler_factory.cc:25`。[PDO 应答状态机](06_vcu_pdo_manager.md) |
| `ICanProtocolHandler::stop` / `ForkliftCanHandler::stop` | 在主循环生命周期内调用并释放 watcher 等资源，重复调用的保证由实现决定。叉车委托 `VcuPdoManager::Stop`。见 `interfaces/i_can_protocol_handler.h:40`、`can/can_handler_factory.cc:32`。 |
| `CanHandlerFactory::Create` | 完整 profile 的 `can_protocol` 缺省空字符串。仅在 `VEHICLE_FORKLIFT` 编译时匹配 `forklift_vcu_v1`，返回持有具体实现的 `unique_ptr`。未知或未编入的实现记录错误后返回空。见 `can/can_handler_factory.h:19`、`can/can_handler_factory.cc:42`。 |

### HMI 桥接

| 接口或函数 | 调用约定与当前实现 |
| --- | --- |
| `IDisplayBridge::~IDisplayBridge` / `bridgeName` | 接口提供虚析构，显示桥返回其持有的零结尾配置名称，SKES 当前为 `skes_v1`。见 `interfaces/i_display_bridge.h:16`、`interfaces/i_display_bridge.h:44`、`can/display_bridge_factory.cc:33`。 |
| `IDisplayBridge::init` / `SkesDisplayBridge::init` | 准备持久化和协议状态，不需要 loop，返回 0 成功。SKES 直接传递 `SkesQtBridge::Init` 的返回值。见 `interfaces/i_display_bridge.h:21`、`can/display_bridge_factory.cc:17`。 |
| `IDisplayBridge::start` / `SkesDisplayBridge::start` | 主循环运行前传入 loop 和完整 profile，准备通信端点和 watcher。SKES 读取 `skes_pub_url`（默认本机 19225）、`skes_sub_url`（19226）、`skes_publish_interval_sec`（0.5 s）和 `skes_full_sync_interval_sec`（5.0 s），转交 `SkesQtBridge::Start`。见 `interfaces/i_display_bridge.h:27`、`can/display_bridge_factory.cc:19`。 |
| `IDisplayBridge::stop` / `SkesDisplayBridge::stop` | 若注册 watcher，停止时传入 start 使用的同一有效 loop，再销毁 loop。SKES 委托 `SkesQtBridge::Stop`。见 `interfaces/i_display_bridge.h:36`、`can/display_bridge_factory.cc:31`。 |
| `DisplayBridgeFactory::Create` | 查 profile 的 `display_bridge`，无键用空字符串。叉车构建匹配 `skes_v1` 后返回 `unique_ptr`，其他值或构建组合记录错误并返回空。见 `can/display_bridge_factory.h:19`、`can/display_bridge_factory.cc:38`。[SKES Qt 桥](04_skes_qt_bridge.md) |

## 五、故障定位与验证

- 启动握手通过后若持续无业务更新，结合通道地址、对端收发、尾部字节与 DLC 诊断区分无报文和收到后丢弃。poll 运行期异常后接收线程清理退出，接收器自身没有重启循环。同步状态解析或车型回调抛出异常也会退出线程，此时当前 `NN_MSG` 尚未到达批尾的 `nn_freemsg`。见 `can/can_receiver.cc:124`、`can/can_receiver.cc:127`、`can/can_receiver.cc:166`、`can/can_receiver.cc:183`、`can/can_receiver.cc:240`。
- PDO 接收允许同一原始 ID 的任意配置通道。若接口约定仅 CAN0，结合台架核对跨通道同 ID 的应答行为。CAN1 `0x4D2` 仍通过去重闸门，状态管理器当前有专门字段解析的 RFID 帧是 `0x4D1`。见 `can/can_handler_factory.cc:25`、`can/can_frame_deduplicator.h:165`、`core/realtime_status_manager.cc:1654`。[核对与工单](11_核对与工单.md)
- `tools/can_dedup_unit_test.cc:28`、`tools/can_dedup_unit_test.cc:47`、`tools/can_dedup_unit_test.cc:62` 分别隔离验证刷新/内容变化、豁免条件和缓存淘汰。接收循环的真实 PUB 批组包、目标通道和吞吐需看台架帧及运行统计。[CAN 台架用例](../../../validation/叉车CAN帧测试用例.md)
