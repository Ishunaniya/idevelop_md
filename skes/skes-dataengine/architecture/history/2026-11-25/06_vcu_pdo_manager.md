# 06 — VCU PDO 参数读写

分析基线为生产源码 `73661c3`。`VcuPdoManager` 把控制属性映射到仪表和 VCU 的请求/应答协议，通过 CAN0 发送 `0x111`。CAN 接收线程只接收匹配的 `0x222` 应答并唤醒 libev，队列、状态迁移、缓存更新和完成回调都由主线程驱动。见 `vehicles/forklift/vcu_pdo_manager.h:5`、`vehicles/forklift/vcu_pdo_manager.h:19`、[驱动与泵设置](../../../interfaces/qt/驱动与泵设置_PDO对接.md)。

## 一、收发边界

| 字节 | `0x111` 仪表请求 | `0x222` VCU 应答 |
| --- | --- | --- |
| 0 | `0` 写或 `1` 读 | 回应命令，接收门控按该字节匹配 |
| 1 | 参数地址 1～70 | 回应地址，接收门控按该字节匹配 |
| 2～5 | 32 位无符号小端值，读请求填 0 | 读应答的实际 U32 值，小端 |
| 6 | 填 0 | 当前实现未检查 |
| 7 | 第一帧使能 1，50 ms 后第二帧清 0 | 写应答 0 为 ACK，任意非零进入 NACK。读应答直接取 2～5，无 BYTE7 成功标记校验 |

`SendPdoFrame` 固定 DLC 8、channel 0、ID `0x111`，经保持 ID 原样的 C ABI PUB 入口以标准帧发送。调用返回值不进入 PDO 状态机，两次发送均会打印 `TX` 调试日志，失败仍靠随后等待超时处理。见 `vehicles/forklift/vcu_pdo_manager.cc:234`、`vehicles/forklift/vcu_pdo_manager.cc:403`、`vehicles/forklift/can_command_server.cc:378`。

`ForkliftCanHandler::init` 初始化 PDO。CAN 接收按 DLC 过滤异常记录，状态解析有去重，但车型回调逐帧调用。车型分发目前要求原始 ID 恰好等于 `0x222u` 且长度至少 8，`channel` 参数被忽略。因此任一输入通道的同 ID 标准格式记录都能参加 cmd/addr 匹配，而附加扩展标志位的 ID 无法命中。生产退出先 join CAN 线程再停 handler 和 PDO。见 `can/can_handler_factory.cc:17`、`can/can_handler_factory.cc:25`、`can/can_receiver.cc:154`、`can/can_receiver.cc:171`、`main.cc:461`。

## 二、操作入队与状态机

### 公共入口

| 函数 | 主线程行为 |
| --- | --- |
| `Init`｜`vehicles/forklift/vcu_pdo_manager.cc:511` | 保存 loop，重置状态、队列、上电读取标志、计数与应答槽。先启动 `ev_async` 再以原子变量开放入口。头文件要求有效 loop，且每次初始化前尚未初始化或已停止。 |
| `QueueRead`｜`vehicles/forklift/vcu_pdo_manager.cc:528` | 交互读追加队尾，带完成回调，空闲时立即派发。头文件允许空回调。当前 Qt `query` 走缓存加分区批读。 |
| `QueueBgRead`｜`vehicles/forklift/vcu_pdo_manager.cc:541` | 追加单地址后台任务，`is_bg=true`、回调为空，成功只更新缓存。 |
| `QueueWrite`｜`vehicles/forklift/vcu_pdo_manager.cc:553` | 保存地址、目标值、调用者读取的旧值以及回调。插到第一个尚未执行的后台读之前，已运行的操作不被抢占，交互写之间维持提交顺序。三个 Queue 入口都在 inactive 时直接返回，队列层信任调用方地址和值。 |
| `TriggerPowerOnRead`｜`vehicles/forklift/vcu_pdo_manager.cc:573` | 每次 Init 后至多触发一次，`repeat<1` 归一到 1，按表顺序将全部 70 项每轮追加为静默读。当前生产初始化调用被注释。见 `can/can_handler_factory.cc:19`。 |
| `IsBusy`、`TriggerBatchBgRead`｜`vehicles/forklift/vcu_pdo_manager.cc:598`、`vehicles/forklift/vcu_pdo_manager.cc:600` | 活动操作或队列非空即忙。页面按分区选择 14 个驱动项、56 个泵项或两者。忙、未初始化或未选分区时直接返回，当次页面请求不会留下一个延迟执行的批次。 |
| `Stop`｜`vehicles/forklift/vcu_pdo_manager.cc:627` | 先关闭 active，撤销定时器，清队列和应答槽、归零本次 wait generation，停止 async watcher 并置 idle，输出忽略帧/重复帧累计数。放弃当前请求及队列任务时不通知调用方。 |

### `DispatchNext`、定时器与 `ProcessFrame222`

`PdoOp` 保留操作类型、原值/目标值、属性名、回调、当前阶段重试次数以及后台标记。`DispatchNext` 仅在 idle 且队列有项时移出队首，重置重试计数，发送第一帧并进入写或读的 `WaitFrame2`。`TimerStop` 在有 loop 和 active 标志时注销 watcher 并清标志。`TimerStart` 先调用 `TimerStop`，再以 repeat=0 注册一次性 watcher。`OnTimer` 回调开始即清 active 标志。见 `vehicles/forklift/vcu_pdo_manager.cc:126`、`vehicles/forklift/vcu_pdo_manager.cc:261`、`vehicles/forklift/vcu_pdo_manager.cc:275`、`vehicles/forklift/vcu_pdo_manager.cc:361`、`vehicles/forklift/vcu_pdo_manager.cc:370`。

| 事件 | 下一步与回调 |
| --- | --- |
| `kWriteWaitFrame2` / `kReadWaitFrame2` 的 50 ms 到期 | 先切到对应 `WaitAck` 并打开门控，再发第二帧。交互写、交互读及写后读回均等待 300 ms，后台读等待 150 ms。见 `vehicles/forklift/vcu_pdo_manager.cc:278`、`vehicles/forklift/vcu_pdo_manager.cc:308`。 |
| 写应答 `cmd=0`、`ack=0` | 停止应答定时器，清 wait generation，将阶段重试计数重置为 0，保留原操作类型 `kWrite`，发读回第一帧并进入 `kReadWaitFrame2`。见 `vehicles/forklift/vcu_pdo_manager.cc:424`。 |
| 写 NACK，或写应答两次等待均超时 | NACK 直接失败。超时首次重发写双帧，第二次失败。回调 `false, old_value, prop_name`，然后调度下一项。VCU 物理状态仍依赖后续实测读取。见 `vehicles/forklift/vcu_pdo_manager.cc:287`、`vehicles/forklift/vcu_pdo_manager.cc:441`。 |
| 读应答 `cmd=1` | 停止定时器，按地址查定义、写入实际值，再回调 `true, val, prop_name`。这一路同时处理独立读、静默读和写后读回。回调完成后恢复 idle 并派发下一项。见 `vehicles/forklift/vcu_pdo_manager.cc:450`。 |
| 读应答超时 | 后台读首次超时即跳过，保留缓存。交互型首次重发读双帧。最终失败时，独立读回调 `false, 0`；写已 ACK 时将目标值写缓存并回调 `true, write_value`。写阶段和读回阶段分别拥有一次重试。见 `vehicles/forklift/vcu_pdo_manager.cc:317`。 |

`UpdateCache` 依地址定义调用 `real_manager->UpdateField("chache", section, key, value)`，由状态管理器互斥锁保护。定义或管理器缺失时直接跳过。这里更新的是实时缓存，写 ACK 之后能否跨 VCU 掉电恢复由设备负责。见 `vehicles/forklift/vcu_pdo_manager.cc:251`、`core/realtime_status_manager.cc:742`。

## 三、CAN 接收线程、单槽应答与超时裁决

| 函数或状态 | 同步约定 |
| --- | --- |
| `PendingReplyGate`、`s_wait_generation`｜`vehicles/forklift/vcu_pdo_manager.cc:170` | `s_reply_mutex` 保护 armed、expected cmd/addr、generation、slot_full 和一个帧槽。主线程独占 `s_wait_generation`、队列及当前操作。active 与两个计数器是原子对象。 |
| `ArmExpectedReply`、`CancelExpectedReply`｜`vehicles/forklift/vcu_pdo_manager.cc:195`、`vehicles/forklift/vcu_pdo_manager.cc:205` | 打开窗口时递增 generation、设置 cmd/addr 并清空槽。取消时关门并清槽，用于启停。 |
| `OnFrame222`｜`vehicles/forklift/vcu_pdo_manager.cc:483` | inactive、空数据或长度小于 8 直接返回。拷贝前 8 字节。在同一把锁中，槽满且匹配归入 duplicate，门未开或字段不匹配归入 ignored。首条匹配帧携带当前代次写槽，立即解除 armed，解锁后才 `ev_async_send`。 |
| `CloseReplyGateIfNoReply`｜`vehicles/forklift/vcu_pdo_manager.cc:214` | 定时器通过同一把锁裁决竞争。代次不一致或该代应答已在槽内时返回 false，由 async 消费；槽空且代次正确时关门后返回 true，由超时路径重试或收尾。 |
| `TakeAcceptedReply`、`OnAsync222`｜`vehicles/forklift/vcu_pdo_manager.cc:225`、`vehicles/forklift/vcu_pdo_manager.cc:394` | 主线程取出并清槽，在锁外执行处理。`ProcessFrame222` 再验证长度、generation、地址和当前状态对应的命令，完成缓存和回调。见 `vehicles/forklift/vcu_pdo_manager.cc:403`。 |

generation 由收到帧时的本地窗口附加。若旧帧在下一次同 cmd/addr 的窗口内到达，现有线上字段无法区分它所属的请求。重复计数只在槽仍满时命中，空槽且门已关闭的下一条旧包计入 ignored。生产线程退出顺序避免 socket、loop 和 watcher 在 CAN 接收者仍访问时被销毁。其他宿主复用该管理器时需遵守相同生命周期。见 `vehicles/forklift/vcu_pdo_manager.cc:195`、`vehicles/forklift/vcu_pdo_manager.cc:489`、`main.cc:461`。

## 四、Qt 请求、单位与页面行为

- `HandleCmdControl` 按 `driveSettings.` 或 `pumpSettings.` 前缀走 PDO，`FindPdoParam` 以全名精确查找，未定义属性返回 -5。所有表项当前 `is_writable=true`。普通字段接受数值可精确表示为 U32 的输入，高度地址 21～25 接受以米表示的值并乘 1000。换算后要求有限、非负、在 U32 范围且距离整毫米最多 `1e-6`。格式或范围错误为 -3。旧值来自入队前 `chache` 快照，缺失取 0。见 `vehicles/forklift/skes_qt_bridge.cc:1247`、`vehicles/forklift/skes_qt_bridge.cc:1694`、`vehicles/forklift/skes_qt_bridge.cc:1720`。
- Qt 将每个 PDO 写作为单项控制请求。dataengine 回调按原 `msg_id` 发送最终 `cmd_control` 应答，成功带回读值或已确认的目标值，失败返回 -6 及入队前旧值，并发送 `post/properties/param_rollback`。单项正常路径中内部的 `result=1` 只暂存于本地数组，由 `can_rc=-99` 跳过同步应答。同消息混装时后面的属性可触发同 ID 多个应答或被 `-99` 抑制。见 `vehicles/forklift/skes_qt_bridge.cc:1696`、`vehicles/forklift/skes_qt_bridge.cc:1764`、`vehicles/forklift/skes_qt_bridge.cc:1816`、`vehicles/forklift/skes_qt_bridge.cc:1906`。
- `QueryOneProperty` 返回当下缓存，`HandleQuery` 按属性前缀尝试触发整个分区后台读取。已构建的应答不会等待读取结束，后台读成功的缓存变化随后通过周期 `filter_table` 发布。查询结果载荷键为 `value`，POST 与控制应答用 `data`。高度地址均以 double 米回到 Qt，其它参数以 `int` 类型标签承载原始 U32。见 `vehicles/forklift/skes_qt_bridge.cc:1958`、`vehicles/forklift/skes_qt_bridge.cc:2037`、`vehicles/forklift/skes_qt_bridge.cc:2594`。
- 对端 `VehicleController` 把写请求串行化，分配独立 PDO `msg_id`，初始乐观更新本地显示。完成应答由该 `msg_id` 释放发送队列。3 s 未完成时同样释放，本地超时本身不会取消 dataengine 队列。尚有同属性后续请求在 Qt 队列时，较早的写应答项不覆盖新显示。QML 高度输入、显示为毫米，经 `PdoSettingFields.qml` 与接口米值互换。普通字段的 Qt 接收存储为有符号 int，超过 `2147483647` 的 U32 值被拒绝更新，输入还受页面字段限制。见 `skes-ui/skes-main_fork-lift/VehicleController.cpp:2113`、`skes-ui/skes-main_fork-lift/VehicleController.cpp:2154`、`skes-ui/skes-main_fork-lift/VehicleController.cpp:2179`、`skes-ui/skes-main_fork-lift/VehicleController.cpp:2214`、`skes-ui/skes-main_fork-lift/VehicleController.cpp:4450`、`skes-ui/skes-main_fork-lift/PdoSettingFields.qml:29`。
- 两参数页 2 s 定时查询，软键盘打开期间停止各自查询计时。按源码时间推算，全部无应答时每地址约 200 ms，则完整驱动批次约 2.8 s、泵批次约 11.2 s。期间查询仍回复缓存，但新的批次因 busy 跳过。时长为调度估算，需结合实车应答、发送和主循环延迟。见 `skes-ui/skes-main_fork-lift/VehicleController.cpp:2260`、`skes-ui/skes-main_fork-lift/Gadget_DriverSettings.qml:303`、`skes-ui/skes-main_fork-lift/Gadget_PumpSettings.qml:376`、`vehicles/forklift/vcu_pdo_manager.cc:151`。

## 五、地址字典

`PDO_PARAM(addr, section, key)` 生成 `property_name=section.key`、缓存路径 `chache.section.key`、可写标记 true。`kPdoParamTableSize` 由数组长度计算。`FindPdoParam` 和 `FindPdoParamByAddr` 分别按属性名和地址线性查找，缺失返回空指针。1–14 为驱动设置，15–32 为泵基础量、预设高度、校准与开口电流，33–44 为起升/下降分段步长、电流，45–57 为后移开口电流及前后移分段，58–60 为阻尼电流、一键起升速度和车号，61–70 为预留项。见 `vehicles/forklift/vcu_pdo_manager.cc:26`、`vehicles/forklift/vcu_pdo_manager.cc:105`、`vehicles/forklift/vcu_pdo_manager.cc:108`、`vehicles/forklift/vcu_pdo_manager.cc:116`。

| 地址 | Qt 属性名 | Qt 页面名和单位 | 缓存键 | 定义 |
| --- | --- | --- | --- | --- |
| 1 | `driveSettings.maxSpeed` | 最大车速(KM/H) | `maxSpeed` | `vehicles/forklift/vcu_pdo_manager.cc:30` |
| 2 | `driveSettings.travelAccelStep` | 行走加速步长(RPM) | `travelAccelStep` | `vehicles/forklift/vcu_pdo_manager.cc:31` |
| 3 | `driveSettings.travelDecelStep` | 行走减速步长(RPM) | `travelDecelStep` | `vehicles/forklift/vcu_pdo_manager.cc:32` |
| 4 | `driveSettings.steeringTurnsSetting` | 转向圈数设置 | `steeringTurnsSetting` | `vehicles/forklift/vcu_pdo_manager.cc:33` |
| 5 | `driveSettings.acceleratorPedalMidpointSetting` | 加速踏板中位设定 | `acceleratorPedalMidpointSetting` | `vehicles/forklift/vcu_pdo_manager.cc:34` |
| 6 | `driveSettings.acceleratorPedalMaxSetting` | 加速踏板最大值设定 | `acceleratorPedalMaxSetting` | `vehicles/forklift/vcu_pdo_manager.cc:35` |
| 7 | `driveSettings.acceleratorPedalMinSetting` | 加速踏板最小值设定 | `acceleratorPedalMinSetting` | `vehicles/forklift/vcu_pdo_manager.cc:36` |
| 8 | `driveSettings.forwardMoveBufferPosition` | 前移缓冲位(mm) | `forwardMoveBufferPosition` | `vehicles/forklift/vcu_pdo_manager.cc:37` |
| 9 | `driveSettings.forwardMoveStopPosition` | 前移停止位(mm) | `forwardMoveStopPosition` | `vehicles/forklift/vcu_pdo_manager.cc:38` |
| 10 | `driveSettings.rearMoveBufferPosition` | 后移缓冲位(mm) | `rearMoveBufferPosition` | `vehicles/forklift/vcu_pdo_manager.cc:39` |
| 11 | `driveSettings.rearMoveStopPosition` | 后移停止位(mm) | `rearMoveStopPosition` | `vehicles/forklift/vcu_pdo_manager.cc:40` |
| 12 | `driveSettings.brakePedalMidpointSetting` | 刹车踏板中位设定 | `brakePedalMidpointSetting` | `vehicles/forklift/vcu_pdo_manager.cc:41` |
| 13 | `driveSettings.brakePedalMaxSetting` | 刹车踏板最大值设定 | `brakePedalMaxSetting` | `vehicles/forklift/vcu_pdo_manager.cc:42` |
| 14 | `driveSettings.brakePedalMinSetting` | 刹车踏板最小值设定 | `brakePedalMinSetting` | `vehicles/forklift/vcu_pdo_manager.cc:43` |
| 15 | `pumpSettings.liftMaxMotorSpeed` | 起升最大电机速度(RPM) | `liftMaxMotorSpeed` | `vehicles/forklift/vcu_pdo_manager.cc:44` |
| 16 | `pumpSettings.lowerMaxOpeningCurrent` | 下降最大开口电流(ma) | `lowerMaxOpeningCurrent` | `vehicles/forklift/vcu_pdo_manager.cc:45` |
| 17 | `pumpSettings.attachmentMaxMotorSpeed` | 属具最大电机速度(RPM) | `attachmentMaxMotorSpeed` | `vehicles/forklift/vcu_pdo_manager.cc:46` |
| 18 | `pumpSettings.forwardMaxMotorSpeed` | 前移最大电机速度(RPM) | `forwardMaxMotorSpeed` | `vehicles/forklift/vcu_pdo_manager.cc:47` |
| 19 | `pumpSettings.liftMaxHeight` | 起升最大高度设置(mm) | `liftMaxHeight` | `vehicles/forklift/vcu_pdo_manager.cc:48` |
| 20 | `pumpSettings.forkOneTouchLevelAngle` | 货叉一键调平角度设置(°) | `forkOneTouchLevelAngle` | `vehicles/forklift/vcu_pdo_manager.cc:49` |
| 21 | `pumpSettings.heightAddress1Height` | 高度寻址1高度设置(mm) | `heightAddress1Height` | `vehicles/forklift/vcu_pdo_manager.cc:50` |
| 22 | `pumpSettings.heightAddress2Height` | 高度寻址2高度设置(mm) | `heightAddress2Height` | `vehicles/forklift/vcu_pdo_manager.cc:51` |
| 23 | `pumpSettings.heightAddress3Height` | 高度寻址3高度设置(mm) | `heightAddress3Height` | `vehicles/forklift/vcu_pdo_manager.cc:52` |
| 24 | `pumpSettings.heightAddress4Height` | 高度寻址4高度设置(mm) | `heightAddress4Height` | `vehicles/forklift/vcu_pdo_manager.cc:53` |
| 25 | `pumpSettings.heightAddress5Height` | 高度寻址5高度设置(mm) | `heightAddress5Height` | `vehicles/forklift/vcu_pdo_manager.cc:54` |
| 26 | `pumpSettings.weighCalibCmd` | 称重标定发送按钮 | `weighCalibCmd` | `vehicles/forklift/vcu_pdo_manager.cc:56` |
| 27 | `pumpSettings.weightSet` | 重量值设置 | `weightSet` | `vehicles/forklift/vcu_pdo_manager.cc:57` |
| 28 | `pumpSettings.pressureCalib` | 压力值标定 | `pressureCalib` | `vehicles/forklift/vcu_pdo_manager.cc:58` |
| 29 | `pumpSettings.raiseBufferDistance` | 上升缓冲距离设置(mm) | `raiseBufferDistance` | `vehicles/forklift/vcu_pdo_manager.cc:59` |
| 30 | `pumpSettings.lowerBufferDistance` | 下降缓冲距离设置(mm) | `lowerBufferDistance` | `vehicles/forklift/vcu_pdo_manager.cc:61` |
| 31 | `pumpSettings.liftMaxOpeningCurrent` | 起升最大开口电流(ma) | `liftMaxOpeningCurrent` | `vehicles/forklift/vcu_pdo_manager.cc:62` |
| 32 | `pumpSettings.forwardMaxOpeningCurrent` | 前移最大开口电流(ma) | `forwardMaxOpeningCurrent` | `vehicles/forklift/vcu_pdo_manager.cc:63` |
| 33 | `pumpSettings.liftAccelStage1Step` | 起升加速1段步长(ma) | `liftAccelStage1Step` | `vehicles/forklift/vcu_pdo_manager.cc:64` |
| 34 | `pumpSettings.liftAccelStage1StopCurrent` | 起升加速1段停止电流(ma) | `liftAccelStage1StopCurrent` | `vehicles/forklift/vcu_pdo_manager.cc:65` |
| 35 | `pumpSettings.liftAccelStage2Step` | 起升加速2段步长(ma) | `liftAccelStage2Step` | `vehicles/forklift/vcu_pdo_manager.cc:66` |
| 36 | `pumpSettings.liftDecelStage1Step` | 起升减速1段步长(ma) | `liftDecelStage1Step` | `vehicles/forklift/vcu_pdo_manager.cc:67` |
| 37 | `pumpSettings.liftDecelStage1StopCurrent` | 起升减速1段停止电流(ma) | `liftDecelStage1StopCurrent` | `vehicles/forklift/vcu_pdo_manager.cc:68` |
| 38 | `pumpSettings.liftDecelStage2Step` | 起升减速2段步长(ma) | `liftDecelStage2Step` | `vehicles/forklift/vcu_pdo_manager.cc:69` |
| 39 | `pumpSettings.lowerAccelStage1Step` | 下降加速1段步长(ma) | `lowerAccelStage1Step` | `vehicles/forklift/vcu_pdo_manager.cc:70` |
| 40 | `pumpSettings.lowerAccelStage1StopCurrent` | 下降加速1段停止电流(ma) | `lowerAccelStage1StopCurrent` | `vehicles/forklift/vcu_pdo_manager.cc:71` |
| 41 | `pumpSettings.lowerAccelStage2Step` | 下降加速2段步长(ma) | `lowerAccelStage2Step` | `vehicles/forklift/vcu_pdo_manager.cc:72` |
| 42 | `pumpSettings.lowerDecelStage1Step` | 下降减速1段步长(ma) | `lowerDecelStage1Step` | `vehicles/forklift/vcu_pdo_manager.cc:73` |
| 43 | `pumpSettings.lowerDecelStage1StopCurrent` | 下降减速1段停止电流(ma) | `lowerDecelStage1StopCurrent` | `vehicles/forklift/vcu_pdo_manager.cc:74` |
| 44 | `pumpSettings.lowerDecelStage2Step` | 下降减速2段步长(ma) | `lowerDecelStage2Step` | `vehicles/forklift/vcu_pdo_manager.cc:75` |
| 45 | `pumpSettings.rearMoveMaxOpeningCurrent` | 后移最大开口电流(ma) | `rearMoveMaxOpeningCurrent` | `vehicles/forklift/vcu_pdo_manager.cc:76` |
| 46 | `pumpSettings.forwardMoveAccelStage1Step` | 前移加速1段步长(ma) | `forwardMoveAccelStage1Step` | `vehicles/forklift/vcu_pdo_manager.cc:77` |
| 47 | `pumpSettings.forwardMoveAccelStage1StopCurrent` | 前移加速1段停止电流(ma) | `forwardMoveAccelStage1StopCurrent` | `vehicles/forklift/vcu_pdo_manager.cc:78` |
| 48 | `pumpSettings.forwardMoveAccelStage2Step` | 前移加速2段步长(ma) | `forwardMoveAccelStage2Step` | `vehicles/forklift/vcu_pdo_manager.cc:79` |
| 49 | `pumpSettings.forwardMoveDecelStage1Step` | 前移减速1段步长(ma) | `forwardMoveDecelStage1Step` | `vehicles/forklift/vcu_pdo_manager.cc:80` |
| 50 | `pumpSettings.forwardMoveDecelStage1StopCurrent` | 前移减速1段停止电流(ma) | `forwardMoveDecelStage1StopCurrent` | `vehicles/forklift/vcu_pdo_manager.cc:81` |
| 51 | `pumpSettings.forwardMoveDecelStage2Step` | 前移减速2段步长(ma) | `forwardMoveDecelStage2Step` | `vehicles/forklift/vcu_pdo_manager.cc:82` |
| 52 | `pumpSettings.rearMoveAccelStage1Step` | 后移加速1段步长(ma) | `rearMoveAccelStage1Step` | `vehicles/forklift/vcu_pdo_manager.cc:83` |
| 53 | `pumpSettings.rearMoveAccelStage1StopCurrent` | 后移加速1段停止电流(ma) | `rearMoveAccelStage1StopCurrent` | `vehicles/forklift/vcu_pdo_manager.cc:84` |
| 54 | `pumpSettings.rearMoveAccelStage2Step` | 后移加速2段步长(ma) | `rearMoveAccelStage2Step` | `vehicles/forklift/vcu_pdo_manager.cc:85` |
| 55 | `pumpSettings.rearMoveDecelStage1Step` | 后移减速1段步长(ma) | `rearMoveDecelStage1Step` | `vehicles/forklift/vcu_pdo_manager.cc:86` |
| 56 | `pumpSettings.rearMoveDecelStage1StopCurrent` | 后移减速1段停止电流(ma) | `rearMoveDecelStage1StopCurrent` | `vehicles/forklift/vcu_pdo_manager.cc:87` |
| 57 | `pumpSettings.rearMoveDecelStage2Step` | 后移减速2段步长(ma) | `rearMoveDecelStage2Step` | `vehicles/forklift/vcu_pdo_manager.cc:88` |
| 58 | `pumpSettings.steeringWheelDampingCurrent` | 方向盘阻尼电流(ma) | `steeringWheelDampingCurrent` | `vehicles/forklift/vcu_pdo_manager.cc:89` |
| 59 | `pumpSettings.oneTouchLiftSpeed` | 一键起升速度 | `oneTouchLiftSpeed` | `vehicles/forklift/vcu_pdo_manager.cc:90` |
| 60 | `pumpSettings.vehicleNumber` | 车号序列 | `vehicleNumber` | `vehicles/forklift/vcu_pdo_manager.cc:92` |
| 61 | `pumpSettings.reservedParam3` | 预留参数3 | `reservedParam3` | `vehicles/forklift/vcu_pdo_manager.cc:93` |
| 62 | `pumpSettings.reservedParam4` | 预留参数4 | `reservedParam4` | `vehicles/forklift/vcu_pdo_manager.cc:94` |
| 63 | `pumpSettings.reservedParam5` | 预留参数5 | `reservedParam5` | `vehicles/forklift/vcu_pdo_manager.cc:95` |
| 64 | `pumpSettings.reservedParam6` | 预留参数6 | `reservedParam6` | `vehicles/forklift/vcu_pdo_manager.cc:96` |
| 65 | `pumpSettings.reservedParam7` | 预留参数7 | `reservedParam7` | `vehicles/forklift/vcu_pdo_manager.cc:97` |
| 66 | `pumpSettings.reservedParam8` | 预留参数8 | `reservedParam8` | `vehicles/forklift/vcu_pdo_manager.cc:98` |
| 67 | `pumpSettings.reservedParam9` | 预留参数9 | `reservedParam9` | `vehicles/forklift/vcu_pdo_manager.cc:99` |
| 68 | `pumpSettings.reservedParam10` | 预留参数10 | `reservedParam10` | `vehicles/forklift/vcu_pdo_manager.cc:100` |
| 69 | `pumpSettings.reservedParam11` | 预留参数11 | `reservedParam11` | `vehicles/forklift/vcu_pdo_manager.cc:101` |
| 70 | `pumpSettings.reservedParam12` | 预留参数12 | `reservedParam12` | `vehicles/forklift/vcu_pdo_manager.cc:102` |

表中页面名取自 `skes-ui/skes-main_fork-lift/Gadget_DriverSettings.qml:256` 与 `skes-ui/skes-main_fork-lift/Gadget_PumpSettings.qml:262`。源码对地址 26～28 延用原属性名，地址 30 依下降缓冲解释，地址 60 用 `vehicleNumber` 避免与车辆 VIN 混淆。见 `vehicles/forklift/vcu_pdo_manager.cc:55`、`vehicles/forklift/vcu_pdo_manager.cc:60`、`vehicles/forklift/vcu_pdo_manager.cc:91`。

## 六、验证范围

本章为静态核对。仓内 `tools/dataengine_safety_test.cc:1054` 的主机夹具使用模拟应答覆盖全地址的桥接写与读回，`tools/dataengine_safety_test.cc:1177` 附近覆盖写优先于剩余后台读。实车端需结合 `io_mng` 转发和 VCU 抓包确认端口/线束编号、帧格式、应答时间及同地址晚包。见 [PDO 测试用例](../../../validation/叉车PDO参数读写测试用例.md) 与 [核对工单](11_核对与工单.md)。
