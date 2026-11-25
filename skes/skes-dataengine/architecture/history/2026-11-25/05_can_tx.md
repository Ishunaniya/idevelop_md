# 05 — CAN 命令与帧调度

分析基线为生产源码 `73661c3`。`can_command_server` 收取独立的原始 CAN 命令，并为进程内调用者复用两路 CAN TX PUB。Qt 的 `/skes/filter` 业务命令通过桥接器更新缓冲或调用进程内发送入口。两路入口的报文、帧格式标志和返回码均有差别。见 [Qt 桥接](04_skes_qt_bridge.md) 与 [VCU PDO](06_vcu_pdo_manager.md)。

## 一、CAN 命令服务

### 启停和接收

| 函数 | 执行步骤与失败行为 |
| --- | --- |
| `InitCmdSocket`｜`vehicles/forklift/can_command_server.cc:211` | 创建 `AF_SP/NN_SUB`、空前缀订阅全部、`nn_connect`、读取 `NN_RCVFD`。任一步失败关闭本次 socket 并返回 false。全部成功后写入 `g_cmd_sock` 和调用方 fd。 |
| `InitPubSocket`｜`vehicles/forklift/can_command_server.cc:250` | 创建 `AF_SP/NN_PUB` 并 connect，成功后写入调用方 socket。connect 失败关闭本次 socket。 |
| `Start`｜`vehicles/forklift/can_command_server.cc:276` | 已启动直接返回 true，地址保持首次配置。首次需要有效 loop，先清上次残留句柄，按 CAN0 PUB → CAN1 PUB → 命令 SUB 顺序建立资源。第二或第三步失败回收此前已建立的 PUB。最后用 `NN_RCVFD` 注册 `EV_READ`，置 `g_started`。 |
| `OnCmdReadable`｜`vehicles/forklift/can_command_server.cc:174` | 检查启动状态，`nn_recv(NN_MSG, NN_DONTWAIT)` 排空队列，`EAGAIN` 结束本轮，其他错误记日志后结束。复制到字符串、释放 nanomsg 内存，然后解析裸 JSON。顶层数组按顺序逐项调用 `ProcessCommand`，非数组传给它一次。坏 JSON 只终止当前消息处理。 |
| `Stop`｜`vehicles/forklift/can_command_server.cc:325` | 使用原 loop 停止命令 watcher，再关闭三个 socket，将句柄置 -1、`g_started` 置 false。头文件约定运行时调用者传入同一个 loop。源码里的全局状态使用普通变量，依靠生产生命周期顺序管理。见 `vehicles/forklift/can_command_server.h:40`。 |

`main` 用 profile 的 `can_cmd_url`、`can0_pub_url`、`can1_pub_url` 配置这三个地址，默认分别为 localhost `27000`、`26002`、`26003`，均为 connect 方向。CAN 接收默认端口另为 `16002/16003`。叉车主入口先启动 CAN 命令服务，再初始化 PDO 和显示桥接。停止时先退出 CAN 接收线程、解除回调，再停桥接定时器、PDO 和 CAN 命令服务。见 `main.cc:313`、`main.cc:341`、`main.cc:358`、`main.cc:461`、`vehicles/forklift/can_command_server.cc:366`。

### `ProcessCommand` 的字段校验

| 字段 | 读取和边界 |
| --- | --- |
| `channel` | 四个字段 `channel/can_id/dlc/data` 必须齐全。`channel` 经 JSON `get<int>()` 再校验 0 或 1，未显式做整数类型预检。见 `vehicles/forklift/can_command_server.cc:88`。 |
| `can_id` | 字符串经 `std::stoul(..., base=0)`，要求消耗完整字符串且不超 `UINT32_MAX`。JSON 数字只走整数分支，分别检查无符号上限和有符号的非负及上限。协议级标识符上限没有额外校验。见 `vehicles/forklift/can_command_server.cc:101`。 |
| `dlc` 和 `data` | `dlc` 经 `get<int>()` 后须在 0～8。数组长度允许为 DLC 到 8，每个有效位必须是 `0..255` 的 JSON 整数。DLC 之外的数组元素不会被读取。见 `vehicles/forklift/can_command_server.cc:138`。 |
| 分发 | 选择对应 PUB 后调用 `SendCanInternal`。命令服务处理结果留在日志，SUB 路径没有关联应答。字段转换或解析异常分别被当前命令和当前消息的异常处理捕获。见 `vehicles/forklift/can_command_server.cc:162`、`vehicles/forklift/can_command_server.cc:192`。 |

### `GetTimestampMs`、`SendCanInternal` 和两个进程内 API

`GetTimestampMs` 将 `CLOCK_MONOTONIC` 转为毫秒后取低 32 位，内部发送再取低 16 位，约 65.536 秒回绕。`CanMessage` 的 ABI 字段为 ID 4B、DLC 2B、毫秒低 16 位 2B、载荷 8B、Unix 秒低 32 位 4B。第二条进程内入口以同样的字段宽度封装 CAN 发送记录，把毫秒和末尾位置作为零填保留字节。见 `vehicles/forklift/can_command_server.cc:28`、`vehicles/forklift/can_command_server.h:15`、`vehicles/forklift/can_command_server.cc:391`。

| 入口 | 格式、返回值与后续 |
| --- | --- |
| `SendCanInternal`｜`vehicles/forklift/can_command_server.cc:37` | 对 ID 按位或 `0x80000000`，填两处时间字段并拷贝前 DLC 字节，`nn_send(..., 0)`。socket 未就绪为 -1，DLC 越界为 -2，`nn_send` 负值为 -3，非负时输出 TX 日志并返回 0。调用方提供有效的数据缓冲。 |
| `can_command_server::SendCanMessage`｜`vehicles/forklift/can_command_server.cc:346` | 先要求 `g_started`，再检查通道，最后调用 `SendCanInternal`。启动检查失败 -1，通道错误 -2。头文件约定 DLC 大于 0 时 `data` 必须可读。见 `vehicles/forklift/can_command_server.h:48`。 |
| `CanCommandServer_sendCanMessage`｜`vehicles/forklift/can_command_server.cc:378` | C ABI 入口，校验通道、DLC、正 DLC 空指针，参数错 -2。按提供的 ID 原样写入，清零保留区和 DLC 之外的载荷，`nn_send(..., NN_DONTWAIT)`。socket 未就绪或发送负返回均为 -1，其余为 0。周期帧、PDO、临时刷卡均走此处。 |

两条原始 CAN 发送实现按 `nn_send` 负返回判输送失败，成功返回对应本地 PUB 调用。VCU 接收、执行和反馈由实际总线和各自协议路径确认。见 `vehicles/forklift/can_command_server.cc:59`、`vehicles/forklift/can_command_server.cc:407`。

## 二、`CanTxFrameManager` 逐函数

| 函数 | 缓冲、同步与返回 |
| --- | --- |
| `CurrentSteadyTimeMs`、`Decode0x31d`｜`vehicles/forklift/can_tx_frame_manager.cc:19`、`vehicles/forklift/can_tx_frame_manager.cc:34` | 前者以 `steady_clock` 得到整数毫秒，免受设时影响。后者仅在日志中解释 Byte0、Byte1 和 Byte7，当前解码字符串没有 Byte3 的回中与转向位。 |
| `CanTxFrameEntry` 构造、`~CanTxFrameEntry` 和 `operator=`｜`vehicles/forklift/can_tx_frame_manager.cc:47`、`vehicles/forklift/can_tx_frame_manager.cc:60`、`vehicles/forklift/can_tx_frame_manager.h:53` | 初始化配置、发送时序、8 字节载荷和日志快照，创建每帧 `pthread_mutex_t`。析构销毁互斥锁。拷贝构造与拷贝赋值已删除，避免复制互斥锁。`CanTxFrameManager` 的构造及 `~CanTxFrameManager` 均为 private/default，局部静态单例持有注册条目的指针容器。见 `vehicles/forklift/can_tx_frame_manager.h:32`、`vehicles/forklift/can_tx_frame_manager.h:164`、`vehicles/forklift/can_tx_frame_manager.h:166`。 |
| `instance`、`RegisterFrame`、`FindEntry`｜`vehicles/forklift/can_tx_frame_manager.cc:63`、`vehicles/forklift/can_tx_frame_manager.cc:69`、`vehicles/forklift/can_tx_frame_manager.cc:88` | 返回静态实例，按 `(CAN ID, channel)` 线性查找。同键重复注册会打印并保留首次条目。首次登记将当前单调时间记为 `last_send_ms`，用于首帧周期判定。帧容器没有整体锁，约定在 `Start` 前完成注册。 |
| `SetPersistentBit`、`SetPersistentByteMask`｜`vehicles/forklift/can_tx_frame_manager.cc:95`、`vehicles/forklift/can_tx_frame_manager.cc:115` | 校验索引并在帧锁内更新。单位置位条件为输入非零。掩码更新清除旧值的目标位，再将新值的目标位按位或进去。帧缓冲保持到下次更新，掉电提交由桥接器决定。 |
| `SetFrameData`、`GetFrameData`｜`vehicles/forklift/can_tx_frame_manager.cc:130`、`vehicles/forklift/can_tx_frame_manager.cc:210` | 在帧锁内原子复制 8 字节。设置接口对空指针或未找到帧返回 false。读取接口对未找到帧返回 false，调用方应提供可写 8 字节缓冲。 |
| `SetPulseBit`、`ClearPulseBit`｜`vehicles/forklift/can_tx_frame_manager.cc:145`、`vehicles/forklift/can_tx_frame_manager.cc:183` | 索引有效、帧存在时在锁内写位。置位登记 `expire_ms=now+pulse_ms`，同一位重触发替换截止时间和回调。显式清位同时删除对应的待执行记录，业务方若需要立即通知 UI，自行在调用点发送。 |
| `Tick`｜`vehicles/forklift/can_tx_frame_manager.cc:220` | 每轮共享一个当前毫秒值，各条目依次加锁。先复位到期位并取走回调，再检查 `period_ms>0 && elapsed>=period_ms`，取待发快照并推进 `last_send_ms`。解锁后调用归零回调，再用此前快照发送固定 DLC=8。扩展帧才加最高位。发送失败留待下一正常周期，无单独重发。 |
| `TimerCallback`、`Start`、`Stop`｜`vehicles/forklift/can_tx_frame_manager.cc:288`、`vehicles/forklift/can_tx_frame_manager.cc:293`、`vehicles/forklift/can_tx_frame_manager.cc:302` | libev 每 100 ms 调用 `Tick`。重复启动直接返回。停止只撤销 watcher，已注册帧、位和计时记录跨 `Stop/Start` 保留，过期位在恢复后的首轮扫描归零。调用者负责 loop 有效和一致。 |

到期清位和发帧快照在同一把锁下完成，回调在锁外，可安全调用同一帧的访问方法。回调若改写该帧，已复制的本轮快照仍保留当时的值。周期和脉冲均由 tick 采样，回调阻塞或周期对齐会影响实际发送时间。日志比较上次**打印**的载荷，变化立即打印，同值通常 60 秒补一次，日志会打印发送返回码。见 `vehicles/forklift/can_tx_frame_manager.cc:226`、`vehicles/forklift/can_tx_frame_manager.cc:255`、`vehicles/forklift/can_tx_frame_manager.cc:266`。

## 三、生产发送者、工时 IPC 与反馈

| 出口 | 数据与触发点 |
| --- | --- |
| CAN0 `0x31D` 扩展帧 | 注册周期 500 ms。Byte0 bit0–1 速度档，bit2 风扇、bit3 PTC、bit4/5 前后灯、bit6 货叉监控。Byte1 bit0–4 高度预设、bit5 一键水平、bit6 高度定址停止、bit7 水平停止设置。Byte3 bit0 一键回中、bit1–2 转向档。Byte7 bit0 软件使能。控制输入、持久化与反馈详见 [Qt 桥接控制表](04_skes_qt_bridge.md)。见 `vehicles/forklift/skes_qt_bridge.cc:63`、`vehicles/forklift/skes_qt_bridge.cc:1273`、`vehicles/forklift/skes_qt_bridge.cc:1500`。 |
| CAN0 `0x4D1` 扩展帧 | 触发式，Bridge 初始化和工厂重置恢复设置时发送一次，临时刷卡命令每次处理发送一次。除 Byte0 bit1 外载荷清零。源码通道为 channel 0，相关需求资料中的通道标记需要按物理线束核对。见 `vehicles/forklift/skes_qt_bridge.cc:70`、`vehicles/forklift/skes_qt_bridge.cc:1085`、`vehicles/forklift/skes_qt_bridge.cc:1587`。 |
| CAN0 `0x31C` 标准帧 | 周期 100 ms。独立 100 ms 状态采样定时器用一个快照取三个字段。Byte0–2 为 `cumulativeTotalWorkHours`，Byte3–5 为 `totalMileage`，Byte6–7 为显示口径 `totalWorkHours`，单位分别为小时、公里、小时。三段均小端，非有限或非正数按 0，其余向下取整，前两段限到 `0xFFFFFF`，最后一段限到 `0xFFFF`。见 `vehicles/forklift/skes_qt_bridge.cc:53`、`vehicles/forklift/skes_qt_bridge.cc:2729`、`vehicles/forklift/skes_qt_bridge.cc:2738`、`vehicles/forklift/skes_qt_bridge.cc:2796`、`vehicles/forklift/skes_qt_bridge.cc:3099`。 |
| 本地工时 IPC | 裸 JSON `version=1/session/seq/work_hours/mileage` 经 PUSH connect 到 `ipc:///tmp/skes-workmeter.ipc`，Stub bind。两数采用累计工时和里程的 24 位编码结果。首次、变化和稳定约 10 s 发送，发送负返回时保留上次成功基线，刷新回调继续尝试。seq 每次尝试均递增，故可出现跳号。见 `vehicles/forklift/skes_qt_bridge.cc:61`、`vehicles/forklift/skes_qt_bridge.cc:2750`、`vehicles/forklift/skes_qt_bridge.cc:2827`、`vehicles/forklift/skes_qt_bridge.cc:2957`。 |
| CAN0 `0x111` 标准帧 | 由 PDO 状态机逐请求发送双帧，参见 [VCU PDO](06_vcu_pdo_manager.md)。见 `vehicles/forklift/vcu_pdo_manager.cc:234`。 |

Qt 状态定时器独立于 `0x31C` 采样与两个周期帧的发送定时器。主界面的显示工时修正与此处的累计工时字段分别取值。MCU 下电命令走 io_mng `26008` 命令总线，回执与事件分走 `16008`、`48000`，详细边界见 [Qt 桥接](04_skes_qt_bridge.md) 与 [下电接口](../../../interfaces/qt/下电关SoC_UI对接.md)。见 `vehicles/forklift/skes_qt_bridge.cc:3073`、`vehicles/forklift/skes_qt_bridge.cc:3099`、`vehicles/forklift/skes_qt_bridge.cc:401`。

## 四、源代码边界与台架核对点

- 瞬时 ACK 只反映 `0x31D` 的属性处理。Qt `speedMode`、`steeringMode` 的实际状态分别等 CAN0 `0x31A`、`0x31B` 回传。检查 100 ms/500 ms 周期、位高电平持续时间、实际总线收帧和 UI 备选/实心状态时，要使用各自的日志或抓包时间。见 `vehicles/forklift/skes_qt_bridge.cc:1081`、`vehicles/forklift/skes_qt_bridge.cc:1371`、[转向与回中](../../../interfaces/qt/转向与一键回中_UI对接.md)。
- 进程内 `Stop/Start` 和整进程重启的帧缓冲语义不同。前者保留所有帧和未到期脉冲，后者新建条目并由桥接器恢复已持久化的位。根据默认析构与裸指针容器，可见条目采用进程生命周期，当前实现没有逐条释放入口。见 `vehicles/forklift/can_tx_frame_manager.h:156`、`vehicles/forklift/can_tx_frame_manager.h:164`、`vehicles/forklift/skes_qt_bridge.cc:1067`。
