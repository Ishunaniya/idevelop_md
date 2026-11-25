# 03 — 实时状态管理

## 一、状态树、入口与并发

`core/realtime_status_manager.h:25` 声明状态管理器。它接收 CAN、Modbus、普通 nanomsg 和独立 GPS 接收线程的数据，在一棵 JSON 树上维护各协议的状态。Qt 桥和状态请求服务读取副本，里程、工时、RFID 和保养字段另有 SQLite 恢复与保存。树中的历史拼写 `chache` 是现有查询路径。文件级计数、故障集合和传感器时戳有进程共享状态，当前由主程序创建单一 `real_manager`。见 `core/realtime_status_manager.cc:100`、`core/realtime_status_manager.cc:117`、`core/realtime_status_manager.h:233`、`main.cc:269`。[状态字典](../../../interfaces/realtime_status_字段说明.md) · [掉电状态](07_persistent_state.md)

| 函数 | 输入、操作与返回 |
| --- | --- |
| `RealtimeStatusManager::RealtimeStatusManager` | 注册 CAN 诊断信号，打开模板并要求根为对象。IO、JSON 和掉电读取失败抛异常。将恢复的总里程、显示/累计工时送 `mainScreen`，RFID 最近记录和历史送 `rfidData`，保养状态同步到 `faultInfo`，若 pending 恢复类型 8。设置仪表自身软/硬版本、版本页计数镜像和三个本进程 MCU 工时，最后初始化系统日期时间。见 `core/realtime_status_manager.cc:628`、`core/realtime_status_manager.cc:649`、`core/realtime_status_manager.cc:674`。 |
| `UpdateField(section, key, value)` | 内部加状态锁。`system/mainScreen/ioStatus/faultInfo/versionInfo/runStatus` 落在 `chache` 内，其他分区落在根下。路径通过 JSON 的 `operator[]` 写入。只省略 `statusIcons.view_nsat` 未变化的日志，值照常写入。见 `core/realtime_status_manager.cc:699`。 |
| `UpdateField(layer, section, key, value)` | 内部加状态锁，写 `realtime_status_[layer][section][key]` 并输出路径值。两个模板重载先把输入构造成 JSON，再委托对应的正式重载。见 `core/realtime_status_manager.cc:742`、`core/realtime_status_manager.h:150`、`core/realtime_status_manager.h:165`。 |
| `GetRealtimeStatus` / `GetSensorLastUpdateCopy` | 取同一状态锁后按值复制 JSON 或名称到单调时刻的 map，调用方取得独立结果。传感器时戳只覆盖成功处理的通用 CAN 映射/Modbus 信号及专用查找 helper 写入的字段，直接 CAN 分支的工时新鲜度另外记录。见 `core/realtime_status_manager.cc:1788`、`core/realtime_status_manager.cc:1908`、`core/realtime_status_manager.cc:1917`、`core/realtime_status_manager.cc:1978`。 |
| `HasReceivedCanFrame` | 用通道和清除最高位后的 ID 合成键，查询本进程已进入 CAN 状态更新的最大 DLC。用于区分模板默认值和收到过足够长度的帧。无时效语义，键在业务分支前记录，无法证明 VIN 序号等分支条件通过。见 `core/realtime_status_manager.cc:823`、`core/realtime_status_manager.cc:1983`。 |
| `LocationData::LocationData` / `UpdateLocation` | 位置默认经纬度、天线标志、可见卫星数为 0。更新先持有状态锁，再短暂获取位置 `g_mutex` 复制 `g_location` 和写 GPS 原子状态，随后更新根的 `longitude/latitude/view_nsat` 与 `statusIcons.view_nsat/gpsStatus`。同分区已有 `gps` 或 `location` 时同步，接收端传在线 1、离线 3。见 `core/realtime_status_manager.h:264`、`core/realtime_status_manager.cc:3015`、`main.cc:601`。 |

## 二、`UpdateRealtimeStatusByCan` 的入口和日志

入口持有状态锁，取得当前 `steady_clock`。ID 使用 `can_id & 0x7FFFFFFF`，与接收器给车型回调的原始 ID 约定相独立。对 CAN0 `0x31A`（DLC ≥8）、`0x18FD0291`（≥4）、`0x0CFF7C03`（≥8）、`0x360`（≥6）、`0x0CFF0008/0x0CFF0009`（≥7）先调用 `AccumulateCountersLocked(now)`，让前一时段按旧输入结算，再应用新帧。所有送到入口的帧先更新最大 DLC，然后执行直接分支，最后遍历通用映射，允许同一帧兼有两条更新路径。接收去重发生在这个入口之前。见 `core/realtime_status_manager.cc:753`、`core/realtime_status_manager.cc:811`、`core/realtime_status_manager.cc:1734`。[CAN 接收与限频](02_can.md)

- `Sigusr1Handler` 更新 `sig_atomic_t` 代次，奇数开启、偶数关闭，回卷处理上界，用 `write` 输出状态，不在信号回调里更改日志缓存。`RegisterCanVerboseSignal` 用 `sigaction` 和 `SA_RESTART` 注册。`CLOG` 宏也读此开关，当前实际还有 Modbus 调试输出。见 `core/realtime_status_manager.cc:55`、`core/realtime_status_manager.cc:67`、`core/realtime_status_manager.cc:1827`。
- `log_field` 每帧读取固定开关，遇到新的开启代次在状态锁内清缓存，然后按通道、规范化 ID、字段路径记录首次值及变化。JSON 字符串序列化遇到非法字符用替换模式。`set_can_field` 按路径写真实值，开启时才拼日志路径，不扫描整棵树。见 `core/realtime_status_manager.cc:759`、`core/realtime_status_manager.cc:766`、`core/realtime_status_manager.cc:779`。
- `set_work_time_counting` 保存上一开关，由计时转为停止时立即尝试 SQLite 提交，失败保留内存并由定时保存再尝试。关停信号与超时截断分属两条路径，过期截断本身不触发这个开关逻辑。见 `core/realtime_status_manager.cc:794`、`core/realtime_status_manager.cc:3052`。

## 三、CAN 直接业务分支

表格使用源码的零基 CAN 通道和字节下标。`B0` 表示第一字节，`LE16(Bn)` 表示从该字节取两字节无符号小端值。业务字段在表中使用其状态分区名称，`mainScreen/ioStatus/runStatus/faultInfo/versionInfo/bmsData/fuseBoxStatus/rfidData` 都在 `chache` 下。以下为 36 个有直接解析分支的规范化 ID。

### BSD、倒档、主界面和 BCM

| 通道 / ID / 最小 DLC | 读取与写入 |
| --- | --- |
| 任意 / `0x18FF8906` / 1 | `B0.bit7` 缓存到第一路 BSD 输入，与第二路最后接收值按 OR 聚合，写 `statusIcons.bsd`。启动未收到的源为 -1，聚合仅判等于 1，无自动过期。见 `core/realtime_status_manager.cc:803`、`core/realtime_status_manager.cc:830`。 |
| 任意 / `0x1C1F383B` / 7 | `B6.bit3` 缓存到第二路 BSD，同样立即重算 `statusIcons.bsd`。见 `core/realtime_status_manager.cc:842`。 |
| 任意 / `0x16D61B96` / 1 | `B0` 等于 `0x7C/0x7B/0x7A` 时写 `statusIcons.Rgear=1`，其余写 0。见 `core/realtime_status_manager.cc:855`。 |
| 任意 / `0x18A120EF` / 1 | `B0.bit2` 写 `statusIcons.Rgear`。两种倒档报文并用时同一键取最后一次写入的值。见 `core/realtime_status_manager.cc:869`。 |
| 0 / `0x31A` / 8 | `B0×0.1` 为 `vehicleSpeed`（km/h）并刷新里程时钟。`B1` 的 bit0～5 对应 READY、扳手、安全带警告、脚刹、坐椅警告、手刹，其中两种警告取反，手刹另写 `ioStatus.brakeSwitch`。bit6～7 为 `speedMode`。`LE16(B2)` 写 `forkWeight`（kg），`B7` 原值写 `batteryLevel`。 `B6=1..20` 写 `userErr`，其他非零写 `vcuErr`，未命中的类型也明确写 0。`fault_entry_changed` 只在新增、清零、换码或时钟恢复需补录时重建对应项，换码重新计时。见 `core/realtime_status_manager.cc:888`、`core/realtime_status_manager.cc:931`、`core/realtime_status_manager.cc:937`。 |
| 0 / `0x31B` / 8 | `B0.bit1:0` 同时写 `driveDirection` 和 `wheelDirection`，两套 UI 显示语义各异。`SteeringModeFromCanFeedback` 将 `bit3:2=01` 映到模式 1（180°），`10` 映到 2（360°），`00/11` 保持 0/3。见 `core/realtime_status_manager.cc:88`、`core/realtime_status_manager.cc:968`。 |
| 0 / `0x18FD0291` / 4 | `B0` 写保险盒当前故障循环码，恢复活跃编号并更新 `k5/k7/k9/k10/k11/k12`、`f5..f24`、已排序的 `activeFaultCodes` 及类型 7 列表。`B2.bit0..6` 写 `di1..di7`、bit7 为心跳，`di1` 是钥匙，刷新钥匙新鲜度。已有 BMS 样本且钥匙 1、充电模式 0 时开启整车工时。`B3.bit0..5` 写 `do1..do6`，bit0 另写大灯。`B5/B6/B7` 仅在 DLC ≥6/7/8 时分别写 `c11Ratio/c12Ratio/bcmSoftVersion`。见 `core/realtime_status_manager.cc:980`、`core/realtime_status_manager.cc:1025`、`core/realtime_status_manager.cc:1043`、`core/realtime_status_manager.cc:1058`。 |

### BMS 与 VCU 电源

| 通道 / ID / 最小 DLC | 读取与写入 |
| --- | --- |
| 0 / `0x0CFF7C03` / 8 | `LE16(B0)×0.1` 为总压 V，`LE16(B2)×0.1−1000` 为电流 A，`B4×0.4` 转 int 写 SOC%。`B5` 由低到高分别是自检两位、充电模式两位、连接两位、充电激活、下高压请求。`B6` 由低到高每两位为加热/充电/主正/主负继电器。`B7.bit1:0` 为 DC、bit5:4 为预充、bit6 为 ON 唤醒。刷新 BMS 时戳，钥匙 1 且充电模式 0 开启整车工时。见 `core/realtime_status_manager.cc:1076`、`core/realtime_status_manager.cc:1093`、`core/realtime_status_manager.cc:1108`、`core/realtime_status_manager.cc:1128`。 |
| 0 / `0x0CFF7D03` / 6 | `LE16(B0/B2)×0.001` 为最高/最低单体电压 V，`B4/B5−40` 为最高/最低单体温度 ℃。见 `core/realtime_status_manager.cc:1135`。 |
| 0 / `0x0CFF7F03` / 8 | `LE16(B6)` 写 `bmsData.insulation`（kΩ）。见 `core/realtime_status_manager.cc:1158`。 |
| 0 / `0x0CFF8003` / 7 | 读取前七字节。全零时 `faultInfo.bmsErr=0`。其他情况下 `B3.bit1:0` 非零用其等级，否则用 1。调用 `UpdateBmsFaults` 展开明细，诊断模式逐个记录 43 个故障位字段。见 `core/realtime_status_manager.cc:1172`。 |
| 0 / `0x18FE7C03` / 1 | `B0.bit0` 写 `bmsData.vcuPowerCmd`，变化时记录启动相对时刻。当前值 0 且旧值非 0 时进入下电处理，旧值初始 -1，首次收到 0 同样触发。RFID 结算、上轮异常清理及 io_mng 发送顺序见下文。见 `core/realtime_status_manager.cc:1193`、`core/realtime_status_manager.cc:1210`。 |

### 控制器、货叉与 IO

| 通道 / ID / 最小 DLC | 读取与写入 |
| --- | --- |
| 0 / `0x0CFF0008` / 6 | `LE16(B2)−1023` 与 `LE16(B4)−32767` 写行走电机扭矩 N·m、转速 rpm。DLC ≥7 才读 `B6.bit3:0` 写状态机及刷新使能/新鲜度，原值 3 使能行走 MCU 工时。见 `core/realtime_status_manager.cc:1278`。 |
| 0 / `0x359` / 6 | `LE16(B0)−500` 写转向电机电流 A，`LE16(B4)−5000` 写转向目标转速 rpm。见 `core/realtime_status_manager.cc:1305`。 |
| 0 / `0x585` / 2 | 取 `B0 + (B1 & 0x0F)×256` 的 12 位结果，乘 0.1 后减 180，写货叉倾角 `forkTiltAngle`。见 `core/realtime_status_manager.cc:1320`。 |
| 0 / `0x0CFF0009` / 6 | `LE16(B2)−1023`、`LE16(B4)−32767` 写油泵扭矩 N·m 和转速 rpm。DLC ≥7 时读 `B6.bit3:0` 写状态机，值 3 使能油泵 MCU 工时并刷新其时戳。见 `core/realtime_status_manager.cc:1331`。 |
| 0 / `0x0CFF0108` / 6 | `B4−40`、`B5−40` 写行走电机、IGBT 温度（℃）。见 `core/realtime_status_manager.cc:1357`。 |
| 0 / `0x0CFF0109` / 6 | `B4−40`、`B5−40` 写油泵电机、IGBT 温度（℃）。见 `core/realtime_status_manager.cc:1370`。 |
| 0 / `0x360` / 6 | `B0` 整字节写 `strMotorState`，bit0 HMOE 为 1 使能转向 MCU 工时并刷新时间戳，bit1 中位信号单独记诊断。`B1` 为 `steerMcuErr`，用类型 4 更新列表。`LE16(B2)×0.1−1800` 写驱动轮角度，`LE16(B4)−5000` 写转向转速。见 `core/realtime_status_manager.cc:1383`、`core/realtime_status_manager.cc:1395`。 |
| 0 / `0x0CFF08EF` / 5 | `LE16(B3)−10000` 写行走目标转速 rpm。见 `core/realtime_status_manager.cc:1416`。 |
| 0 / `0x0CFF09EF` / 5 | `LE16(B3)−10000` 写油泵目标转速 rpm。见 `core/realtime_status_manager.cc:1426`。 |
| 0 / `0x18FF6E17` / 7 | `B5/B6` 原值依次写 `leftLoadWheelPWM/rightLoadWheelPWM`。见 `core/realtime_status_manager.cc:1437`。 |
| 1 / `0x32A` / 8 | `B1..B7` 依次写油门、方向盘、刹车第 1 路采样，以及前后移、升降、倾斜、侧移采样 `accelPedalAi1/angleSensorAi1/brakePedalAi1/thumbTelescopicAi/thumbUpDAi/thumbTiltAi/thumbShiftAi`。见 `core/realtime_status_manager.cc:1448`。 |
| 1 / `0x32B` / 8 | `B1..B5` 依次写 `accelPedalAi2/angleSensorAi2/brakePedalAi2/telescopicPosAi/pressureValveAi`，`LE16(B6)/1000.0` 将货叉高度从 mm 转为 m，没有在此处取一位小数。见 `core/realtime_status_manager.cc:1467`。 |
| 1 / `0x32C` / 8 | `B1.bit0..5` 依次给门架上下、属具左右、安全带、座椅，bit7 是安全踏板。驻车取 CAN0 `0x31A`。`B3.bit0..4` 依次给 `attachmentTiltShiftDO/liftDO/fanDO/attachmentDO1/attachmentDO2`。`B4..B7` 写 `strPWM/teleFPWM/teleRPWM/downPWM`。见 `core/realtime_status_manager.cc:1487`、`core/realtime_status_manager.cc:1505`。 |
| 0 / `0x0CFF0208` / 6 | 行走 MCU 故障取 `LE16(B4)`，写 `driveMcuErr`，更新类型 3。见 `core/realtime_status_manager.cc:1542`。 |
| 0 / `0x0CFF0209` / 6 | 油泵 MCU 故障取 `LE16(B4)`，写 `pumpMcuErr`，更新类型 5。见 `core/realtime_status_manager.cc:1550`。 |

### 版本、VIN 与 RFID

| 通道 / ID / 最小 DLC | 读取与写入 |
| --- | --- |
| 1 / `0x33A` / 8 | 取 `B1..B7` 作为 VCU 软件版本，ASCII 32～126 原样保留，非零非法字节换 `?`，遇 NUL 由最终 C 字符串构造截断。见 `core/realtime_status_manager.cc:1559`。 |
| 0 / `0x0CFF0308` / 3 | `B2` 原值写行走 MCU 软件版本。见 `core/realtime_status_manager.cc:1573`。 |
| 0 / `0x0CFF030A` / 3 | `B2` 为转向 MCU 软件版本。DLC ≥7 另取 `B5/B6−40` 写转向电机和 IGBT 温度。见 `core/realtime_status_manager.cc:1582`。 |
| 0 / `0x0CFF0309` / 3 | `B2` 原值写油泵 MCU 软件版本。见 `core/realtime_status_manager.cc:1596`。 |
| 0 / `0x0CFF8203` / 5 | `B4` 原值写 BMS 软件版本。见 `core/realtime_status_manager.cc:1603`。 |
| 1 / `0x33B` / 8 | `B0=7` 才接纳 `B1..B7` 为 VIN 第 1～7 位，置分段标志 bit0。见 `core/realtime_status_manager.cc:1615`。 |
| 1 / `0x33C` / 8 | `B0=8` 才接纳 `B1..B7` 为 VIN 第 8～14 位，置 bit1。见 `core/realtime_status_manager.cc:1622`。 |
| 1 / `0x33D` / 8 | `B0=9` 才接纳 `B1..B3` 为 VIN 第 15～17 位、置 bit2。标志齐全后用固定 17 字节构造字符串，包括 NUL 在内的不可打印字节改成 `?`，写 `vehicleVin`。`B6` 独立写 `vcuWorktime`（小时）。只有本分支检查完成并发布，分段标志未做批次清零或过期。见 `core/realtime_status_manager.cc:1629`。 |
| 1 / `0x4D1` / 5 | `B0.bit0` 为心跳、bit1 为工作、bit4:2 为故障。`B1..B4` 按原字节顺序格式化成八位大写十六进制 UID。实时状态每帧递增 `sequence`，历史仅由有效解锁和下电结算维护。见 `core/realtime_status_manager.cc:1654`、`core/realtime_status_manager.cc:1683`。 |

`0x32D/0x32E` 的旧故障分支已注释。`0x222` 由车型回调消费，CAN1 `0x4D2` 仍是接收器豁免帧，但在本函数没有独立分支。见 `core/realtime_status_manager.cc:1527`、`core/realtime_status_manager.cc:1728`、`can/can_frame_deduplicator.h:165`。[PDO 状态机](06_vcu_pdo_manager.md) · [CAN 台架用例](../../../validation/叉车CAN帧测试用例.md)

## 四、故障集合、保养和下电

| 函数 | 规则 |
| --- | --- |
| `FaultTypeName` / `FaultTypeCode` | 类型 1～8 依次为用户提醒、VCU、行走 MCU、转向 MCU、油泵 MCU、BMS、BCM、保养，机器键对应 `userErr/vcuErr/driveMcuErr/steerMcuErr/pumpMcuErr/bmsErr/bcmErr/maintenanceAlert`。未知类型返回“未知”或 `unknown`。见 `core/realtime_status_manager.cc:184`、`core/realtime_status_manager.cc:209`。 |
| `FaultNowStr` / `IsSystemClockSane` | 墙上时钟本地时区格式化 `YYYY-MM-DD HH:MM:SS`。故障首次记录通常由年份严格大于 2020 的校验保护，等待 RTC 校时期间时间为空，故障后续刷新可补录。RFID 的显示时间直接调用 `FaultNowStr`，其时长另用单调时钟。见 `core/realtime_status_manager.cc:233`、`core/realtime_status_manager.cc:246`、`core/realtime_status_manager.cc:1677`。 |
| `RebuildFaultList` | 按类型 1～8 升序，BMS 按故障位编号，BCM 按字符串码，两者可同时展开多条。每次从 1 重排 `seq`。BMS `code` 为等级、`subCode` 为故障位，BCM `code` 为字符串。尾部追加下电异常 `vehicleErr/INERR001`（如已置位）。同一列表大小同时写 `faultInfo.faultCount` 和 `mainScreen.faultCount`。见 `core/realtime_status_manager.cc:347`、`core/realtime_status_manager.cc:386`。 |
| `UpdateFaultEntry` | 数字故障非零加入或更新，零移除。默认换码保留首次时间，`0x31A` 的用户/VCU 轮巡传入 true 使换码重记。时钟正常时给尚未记时的存活项补记。调用后重建列表。见 `core/realtime_status_manager.cc:405`、`core/realtime_status_manager.cc:947`。 |
| `ReadBmsFaultBit` / `UpdateBmsFaults` | 43 个位置按表的字节、移位、位宽逐项提取。1～13 为两位等级，14～43 为一位有无。第 13 是汇总等级，通常由其余 42 个明确故障解释，只有它独自非零时才单独显示。添加、恢复、等级变化或时间补录触发重建，等级变化保留发生时间。见 `core/realtime_status_manager.cc:271`、`core/realtime_status_manager.cc:317`、`core/realtime_status_manager.cc:457`。 |
| `UpdateCircularFaultSet` / `UpdateBcmFaults` | BCM 当前非零循环码刷新单调时间戳，0 清除全部，后续 BCM 帧到达时淘汰间隔严格大于 5000 ms 的码。F 保险为 5～24，K 继电器为 5/7/9/10/11/12，重叠编号生成两条如 `BCMERRF009`、`BCMERRK009`。范围外非零码仍可进入 `activeFaultCodes`，格式化故障列表只使用已定义编号。BCM 具体码变化或时钟补记时重建列表。见 `core/realtime_status_manager.cc:535`、`core/realtime_status_manager.cc:548`、`core/realtime_status_manager.cc:575`、`core/realtime_status_manager.cc:1012`。 |
| `SetPowerOffAbnormalFault` | io_mng 的事件 watcher 收到 `EVENT_CODE_ABNORMAL_PWROFF(20)` 后进入此函数，状态锁内置位/补记时间/显式清除，重建列表。MCU 接受或拒绝下电命令的 ACK 只记录日志。下轮下电在已持状态锁的 CAN 分支直接清上轮故障并重建，避免递归获取非递归 mutex。见 `core/realtime_status_manager.cc:1258`、`core/realtime_status_manager.cc:2991`、`vehicles/forklift/skes_qt_bridge.cc:660`、`vehicles/forklift/skes_qt_bridge.cc:701`。 |

### BMS 故障位字典

以下按 `kBmsFaultBits` 列出零基字节/位、上报 `subCode` 和源码注释名称。故障等级与总等级的展示条件见上表。

| 字节 | 位 → subCode / 故障 | 定义 |
| --- | --- | --- |
| 0 | 0–1 → 1 单体电压过高 · 2–3 → 2 单体电压过低 · 4–5 → 3 总压过高故障 · 6–7 → 4 总压过低故障 | `core/realtime_status_manager.cc:272` 起 |
| 1 | 0–1 → 5 压差一致性故障 · 2–3 → 6 温差故障 · 4–5 → 7 温度过高故障 · 6–7 → 8 温度过低故障 | `core/realtime_status_manager.cc:276` 起 |
| 2 | 0–1 → 9 SOC过低故障 · 2–3 → 10 绝缘故障 · 4–5 → 11 回馈功率过高故障 · 6–7 → 12 放电功率过高故障 | `core/realtime_status_manager.cc:280` 起 |
| 3 | 0–1 → 13 总故障状态 · 2 → 14 低压供电过高 · 3 → 15 低压供电过低 · 4 → 16 SOC跳变故障 · 5 → 17 充电座过温 · 6 → 18 加热温升异常 · 7 → 19 MSD互锁故障 | `core/realtime_status_manager.cc:284` 起 |
| 4 | 0 → 20 VCU离线故障 · 1 → 21 BMS内部通信故障 · 2 → 22 热失控故障 · 3 → 23 单体电压检测故障 · 4 → 24 电流检测故障 · 5 → 25 均衡电路故障 · 6 → 26 均衡区温度过高 · 7 → 27 PCB板内温度过高 | `core/realtime_status_manager.cc:291` 起 |
| 5 | 0 → 28 主负继电器粘连故障 · 1 → 29 主负继电器失效故障 · 2 → 30 主正继电器粘连故障 · 3 → 31 主正继电器失效故障 · 4 → 32 快充继电器粘连故障 · 5 → 33 快充继电器失效故障 · 6 → 34 快充负继电器粘连故障 · 7 → 35 快充负继电器失效故障 | `core/realtime_status_manager.cc:299` 起 |
| 6 | 0 → 36 单体温度检测故障 · 1 → 37 充电插座NTC故障 · 2 → 38 快充充电电流异常故障 · 3 → 39 快充通讯故障 · 4 → 40 预充失败故障 · 5 → 41 DC继电器粘连故障 · 6 → 42 DC继电器失效故障 · 7 → 43 预充继电器失效故障 | `core/realtime_status_manager.cc:307` 起 |

### RFID 会话的起止与提交

1. CAN1 `0x4D1` 以实时状态已有的 `workStatus` 判断 0→1，且故障为 0、UID 非 `00000000` 时认定有效边沿。帧级 `sequence`、实时卡号、心跳和故障字段照常更新。有效边沿先写显示时间。已有活跃会话时保留原有会话与掉电记录，只记录被忽略的第二次解锁。见 `core/realtime_status_manager.cc:1663`、`core/realtime_status_manager.cc:1683`、`core/realtime_status_manager.cc:1717`。
2. 无活跃会话时，更新掉电卡号/时间/时长 0，追加历史，超过 100 条从头删除，记录处理时刻、在裁剪后数组的索引及卡号。释放掉电锁后更新实时历史和时长，再调用 `SavePersistentData` 即时提交。保存失败时该路径仍保留内存记录，保存函数记录错误，后续周期可重试。进程重启会恢复记录，不会重建运行中的计时会话。见 `core/realtime_status_manager.cc:123`、`core/realtime_status_manager.cc:1697`、`core/realtime_status_manager.cc:2814`。
3. CAN0 `0x18FE7C03` 的新下电请求在会话活跃时用单调时钟算整秒，范围夹在 0～`INT_MAX`。在掉电锁内核对历史数组索引及卡号，匹配则更新最近时长及该条历史，随后刷新状态树并立即保存。不匹配记录原因。两种情况都结束当前会话。后续清除上轮 `INERR001` 并经 `skesBridgeSendShutSoc(1)` 下发，桥用 io_mng 非阻塞发送。首次 0 与 1→0 都进入发送。旧值随收帧更新，重复 0 不会因上次发送失败而重试。见 `core/realtime_status_manager.cc:1210`、`core/realtime_status_manager.cc:1222`、`core/realtime_status_manager.cc:1240`、`core/realtime_status_manager.cc:1258`、`vehicles/forklift/skes_qt_bridge.cc:629`。[RFID 与保养接口](../../../interfaces/qt/RFID刷卡历史与保养提示.md)

## 五、CAN 通用映射、Modbus 与在线状态

### CAN 通用映射

每个匹配规范化 ID 的映射独立验证位跨度。位长 1～64，起点在实际 DLC 内，所需位数不越过 DLC。用 `uint64_t` 从跨越的字节组装。代码实际的 `byte_order == 0` 将起始字节放在低位、右移 `start_bit`。其他值将起始字节放在高位、右移 `8×覆盖字节数−length−start_bit`。组装后掩取位宽，按无符号 raw 算 `float(raw × scale_factor + offset_value)`。字段先写入 `sensorStatus → sensorValues → vehicleStatus` 的第一个已有位置，若 `chassisInfo` 有同名字段则额外更新。解析成功即刷新映射名的传感器时间，模板缺字段时也刷新。见 `core/realtime_status_manager.cc:1734`、`core/realtime_status_manager.cc:1751`、`core/realtime_status_manager.cc:1767`。[配置解析](09_config_ipc.md)

### Modbus 与 SensorStatus

| 函数 | 输入和分支 |
| --- | --- |
| `UpdateRealtimeStatus` | 持状态锁遍历 `ClientManager::configs`。先匹配寄存器地址。配置 `slave_id=0` 要求当前订阅 port 等于配置 port，非零则比帧从站号。通过 `ParseModbusData` 用帧中固定数据数组解析，失败跳过该映射。状态树字段与 CAN 通用映射同样按旧三分区找第一个，并额外写已存在的 `chassisInfo`。成功解析后刷新时戳。见 `core/realtime_status_manager.cc:1808`、`core/realtime_status_manager.cc:1823`、`core/realtime_status_manager.cc:1908`。 |
| `UpdateRealtimeStatus` 燃油特殊项 | `fuelEmptyDay/Hour/Minute` 以转 int 后的值改变来标记和盖单调时刻。分钟变化触发一次合成，三项的最近变化须都在严格 60 s 内。上限 99/23/59，组为整数 `day×10000+hour×100+minute`，写 `vehicleStatus.remainingFuelGenerationTime`。相同的日或小时重复上报不会更新它的变化时戳。见 `core/realtime_status_manager.cc:1794`、`core/realtime_status_manager.cc:1858`。 |
| `CheckSensorTimeout` | 读旧文件，JSON 坏时记录诊断，根非对象时重建。旧文件已有键先全部置 0，再在状态锁内遍历最近时戳，`duration_cast<seconds>(now-last).count()>30` 写离线，否则在线。这一比较按整秒截断，达到约 31 s 后的首次 watcher 才会标离线。锁外调用 `atomic_file::Write`，失败只记日志。见 `core/realtime_status_manager.cc:1923`、`core/realtime_status_manager.cc:1941`、`core/realtime_status_manager.cc:1957`。 |
| `SetupTimeoutChecker` | 进程内只注册一次静态 libev timer，初始延迟 0、重复 5 s，回调检查 `real_manager` 后使用默认 `/tmp/SensorStatus`。见 `core/realtime_status_manager.cc:1963`、`core/realtime_status_manager.h:88`。 |

## 六、普通 nanomsg 消息和兼容路径

`UpdateRealtimeStatusFromNanomsg(payload)` 委托两参数重载，`topic` 参数在运行代码里保留，分流依据是载荷中 `data[]` 的 `source`。`TrimToJsonBody` 从第一个 `{` 或 `[` 截至最后一个 `}` 或 `]`，无结束符就保留起点之后的内容，允许头部 topic。无抛出 JSON 解析发生在加锁前。解析结果不是对象或 `data` 不是数组时，仍会从原子缓存 `g_network_signal` 更新已有的 `statusIcons.networkSignal`，负值跳过。该缓存是连通性 1/3，与 `chache.system.networkSignal` 的移动网络信号格数分开。见 `core/alarm_models.h:87`、`core/realtime_status_manager.cc:2207`、`core/realtime_status_manager.cc:2215`、`core/realtime_status_manager.cc:2344`、`main.cc:146`。[网络指标](08_network_mcu.md)

| 函数 | 查找、兼容与值归一化 |
| --- | --- |
| `HasObjectSection` / `FirstExistingSection` | 检查相应根键存在且是对象，然后按 `sensorStatus/sensorValues/vehicleStatus/chassisInfo/statusIcons/settings/chache` 取第一个有效分区。见 `core/realtime_status_manager.cc:2061`、`core/realtime_status_manager.cc:2067`、`core/realtime_status_manager.cc:2072`。 |
| `ChooseSectionForCreate` / `UpdateFieldIfExists` | double、string 两个重载都先按同序寻找一级分区下的已有键。允许创建且未找到时，落在已有的 prefer_section、settings、statusIcons 或第一个对象分区。更新成功时刷新该字段的传感器时戳。它们不自行加锁。当前生产入口未调用这两个私有重载。源中早期两参数版本在 `#if 0` 内。见 `core/realtime_status_manager.cc:2037`、`core/realtime_status_manager.cc:2080`、`core/realtime_status_manager.cc:2091`、`core/realtime_status_manager.cc:2120`。 |
| `FindNodeIfExists` / `UpdateIntIfExists` / `UpdateWithCandidates` | 按显式路径逐层查对象并取得节点指针，找不到返回空。更新 helper 对已有节点赋整数。候选路径按给定顺序只写第一个命中，路径不自动创建，不刷新传感器时戳。见 `core/realtime_status_manager.cc:2148`、`core/realtime_status_manager.cc:2161`、`core/realtime_status_manager.cc:2171`。 |
| `NormalizeText` / `MapCommonStatus` | 去首尾空格、TAB、CR、LF，转小写。当前函数值域为 `disabled=1, normal=2, triggered=3`，未知 -1，函数上方注释仍写另一组数字。见 `core/realtime_status_manager.cc:2181`、`core/realtime_status_manager.cc:2199`。 |

| `source` 或消息 | 取值和目标路径 |
| --- | --- |
| `aeb` | 优先取通用状态文本。未识别时尝试 `entry.data[0].alarm.trigger`，布尔真/假给 2/1，写已有的 `statusIcons.aeb`。见 `core/realtime_status_manager.cc:2364`。 |
| `dms` | 取通用状态文本，先尝试 `statusIcons.dms` 再试 `dmsStatus`，未知状态记录告警。见 `core/realtime_status_manager.cc:2407`。 |
| `radar` | 取 `data[0].x/y`，距离为 `sqrt(x²+y²)`。0（含缺数据时的默认值）写 `radarStatus=255`。非零且小于 1 m 写 3，1 至小于 6.6 m 写 2，至少 6.6 m 写 1。注释里的速度门控和自动清空目前没有执行代码。见 `core/realtime_status_manager.cc:2421`、`core/realtime_status_manager.cc:2501`。 |
| `usb` | 对象 `data.action` 为 `inserted/removed` 时写 1/2，未知或缺失写 0，目标先 `statusIcons.usb` 再 `usbStatus`。见 `core/realtime_status_manager.cc:2452`、`core/realtime_status_manager.cc:2507`。 |
| `sound_light_alarm` | 取通用状态值，依次尝试 `statusIcons.sound_light_alarm` / `sound_light_alarmStatus`，未知告警。见 `core/realtime_status_manager.cc:2463`。 |
| `bsd` 与 GPS | 旧 BSD JSON 分支为注释，当前 BSD 状态由 CAN 聚合。旧 location/topic 分支在 `#if 0`，GPS 接收线程直接进 `UpdateLocation`。报警专用订阅对源的业务解析另见 IPC 章。见 `core/realtime_status_manager.cc:2243`、`core/realtime_status_manager.cc:2390`、`main.cc:601`。[配置与 IPC](09_config_ipc.md) |

遍历只处理对象元素。AEB、DMS、声光报警在循环内写一次，循环后按保留的有效值再写，雷达/USB 仅在遍历后写。同一源有多条时保留最后取到的有效值。`write_network_signal` 在循环后刷新连通性。`print_if` 兼容整数、浮点、布尔和字符串，用它输出整树快照的调用块在 `#if 0`。对象里的字段类型错误仍可能令 `value<T>()` 抛异常，`NanoSubscriber::Loop` 捕获、记录、释放消息并继续接收。在抛出之前已经写入的字段保留。见 `core/realtime_status_manager.cc:2229`、`core/realtime_status_manager.cc:2324`、`core/realtime_status_manager.cc:2360`、`core/realtime_status_manager.cc:2483`、`core/realtime_status_manager.cc:2524`、`core/nano_subscriber.cc:76`。

## 七、恢复、积分与定时器

### 掉电字段恢复和编辑

| 函数 | 输入与边界 |
| --- | --- |
| `PersistentNonNegativeDouble` | 从 JSON 数字取有限非负 double。缺字段走提供的默认值，非法字段记录后走默认。见 `core/realtime_status_manager.cc:2750`。 |
| `PersistentStringValue` | 缺字段返回空串。类型为字符串则返回其值，其他类型记录告警后用空串。见 `core/realtime_status_manager.cc:2767`。 |
| `PersistentNonNegativeInt` | 接受整数类型并限制 0～`INT_MAX`，默认值用于缺失或非法类型/范围。见 `core/realtime_status_manager.cc:2778`。 |
| `PersistentBoolValue` | 接受 JSON 布尔，仅缺失时静默回退，类型不符再记录。见 `core/realtime_status_manager.cc:2793`。 |
| `NormalizedRfidHistoryEntry` | 对象仅留下 `cardId/unlockTime/unlockDuration`，分别用字符串和非负整数 helper 清洗。见 `core/realtime_status_manager.cc:2806`。 |
| `LoadPersistentData` | 在构造阶段从 SQLite 恢复。累计工时缺失/坏值以显示工时代替。历史数组略过非对象，取尾部最多 100 条。没有可用的数组类型而单条字段有内容时合成一条，兼容条目含 `sequence=1`。默认待保养 false，下一节点最低 300 h。恢复后由构造函数发布至对应分区。见 `core/realtime_status_manager.cc:2814`、`core/realtime_status_manager.cc:2841`。 |
| `SavePersistentDataLocked` / `SavePersistentData` | Locked 入口依赖调用方已持掉电锁，读最新共享对象后改写本模块字段并提交，保留 Qt 桥的密码/设置。读取和写入失败记录后返回 false。公开入口取掉电锁并传当前计数。见 `core/realtime_status_manager.cc:2865`、`core/realtime_status_manager.cc:2900`。[SQLite 与锁](07_persistent_state.md) |
| `SetTotalMileage` / `SetTotalWorkHours` | 有限非负值才接收，状态锁 → 掉电锁，在共享对象提交成功后才换内存和版本页镜像。里程写总里程，显示工时修改不改变 `cumulativeTotalWorkHours` 或保养状态，两种编辑都不重置本次累计。见 `core/realtime_status_manager.cc:2906`、`core/realtime_status_manager.cc:2926`。 |
| `ConfirmMaintenance` | 无 pending 直接成功。有提示时以当前节点为基准，若节点 ≤ 当前累计工时，加 `(floor((累计−节点)/1200)+1)×1200`，跳到严格大于累计工时的下个节点。非有限值或浮点无法表达到更大节点返回 false。写盘失败回退旧 pending 和节点，成功才清状态树、提示和故障类型 8。默认节点序列 300、1500、2700 h。见 `core/realtime_status_manager.cc:2945`、`core/realtime_status_manager.cc:2970`。 |

### `AccumulateCountersLocked` 的积分规则

调用方持状态锁，函数再取掉电锁。以所有计数共用的 `s_last_update_time` 为左端，当前时刻为右端。针对每个计数，按其所依赖源将右端截断到最早的 `last_seen + 30 s`。任一所需源未见时长为 0，截止早于起点也按 0 计。每次调用先推进公共左端，即使当前信号无效，因而重连不会补计间隔。收帧入口结算旧状态后改变使能和 `last_seen`，定时器也调用同一积分。积分直接比较时间点，使用秒的浮点时长。见 `core/realtime_status_manager.cc:814`、`core/realtime_status_manager.cc:3052`、`core/realtime_status_manager.cc:3057`。

| 计数 | 输入与输出 |
| --- | --- |
| 总/单次里程 | 车速必须有限且 >0.01 km/h，乘该速度样本仍有效的秒数再除 3600，加到 `totalMileage/singleMileage` 并更新 `meterTotalMileage`。见 `core/realtime_status_manager.cc:3069`。 |
| 显示/累计/单次整车工时 | 钥匙 ON 且 BMS 未充电（模式 0），两路样本均需有效。秒数除 3600 后同时累加显示工时、独立累计工时和单次工时，版本页显示工时镜像同步。钥匙/BMS 切换导致退出计时时即时保存。见 `core/realtime_status_manager.cc:794`、`core/realtime_status_manager.cc:1025`、`core/realtime_status_manager.cc:1128`、`core/realtime_status_manager.cc:3081`。 |
| 三个 MCU 工时 | 行走和油泵状态机为 3、转向 HMOE bit0 为 1 时各按自己的时戳累计，写版本页。启动从 0 开始，未加入共享对象提交键。见 `core/realtime_status_manager.cc:674`、`core/realtime_status_manager.cc:3081`。 |

例如速度为 3.6 km/h、样本后没有补帧，截止有效期 30 秒的新增里程为 0.03 km。钥匙若比 BMS 样本先过期，整车工时先在钥匙截止时刻停止，即使 BMS 仍有帧。这个边界对独立时钟、时效截断和重连处理均适用。见 `core/realtime_status_manager.cc:3057`。

### 时间视图、保养触发与保存

| 函数 | 行为 |
| --- | --- |
| `UpdateDateTime` | 用 `system_clock` 和 `localtime_r` 生成本地日期 `%Y-%m-%d`、时间 `%H:%M:%S`，状态锁内写 `chache.system.systemDate/systemTime`。见 `core/realtime_status_manager.cc:3034`。 |
| `UpdateMileageAndWorkHours` | 状态锁内调用积分。返回后获取掉电锁检查保养。无 pending 且累计值达到节点时同步 pending、提示布尔和类型 8（码 8000），尝试立即保存。保存失败保留本次提示，由周期保存重试。其他 tick 同步三个保养字段。见 `core/realtime_status_manager.cc:3107`。 |
| `DateTimeMileageTimerCallback` | 若 `real_manager` 有效，按日期时间、积分/保养顺序调用，两次分别取得状态锁。见 `core/realtime_status_manager.cc:3138`。 |
| `SavePersistentTimerCallback` | 调保存后独立获取快照并输出总里程、显示工时、累计工时。回调未检查保存布尔值，单看“自动保存”摘要不能确定 COMMIT 成功，错误由保存函数另行输出。见 `core/realtime_status_manager.cc:3146`。 |
| `SetupDateTimeMileageTimer` | 静态标志保证进程内只注册一次，日期/积分 watcher 的初始延迟为 0、重复 1 s，保存 watcher 为首次 5 s、重复 60 s。见 `core/realtime_status_manager.cc:3160`。 |

通用状态锁 `mutex_` 保护状态树、传感器时间、诊断缓存、已收 CAN 最大 DLC 和直接分支的业务状态。积分及 RFID/保养修改掉电对象时不同程度地嵌套 `g_persist_file_mutex`。共享对象提交再嵌套 SQLite 存储实例锁，周期保存结束释放掉电锁后独立读状态快照。GPS 用状态锁 → `g_mutex`，请求服务也用 `g_mutex` 取位置副本。当前同步 SQLite 保存可能发生在 CAN 或 libev 调用线程持状态锁期间，现场长尾耗时同时影响状态读取和后续帧处理。见 `core/realtime_status_manager.h:233`、`core/realtime_status_manager.cc:1210`、`core/realtime_status_manager.cc:2906`、`core/realtime_status_manager.cc:3015`、`core/realtime_status_manager.cc:3146`、`core/status_request_server.cc:86`。

## 八、排查时可直接验证的边界

| 现象 | 核对位置 |
| --- | --- |
| VIN 已见三种 ID 仍无字符串，或字符串混入旧分段 | 从 CAN1 校对 7/8/9 序号，检查第三段是否在另外两段之后又进过解析以及三段是否来自同一车辆。完整标志仅在第三段检查，进程存活期间保留三种已见标志。见 `core/realtime_status_manager.cc:1615`。 |
| 整车工时停止，但某个 MCU 工时继续 | 分别校对钥匙、BMS 和目标 MCU 使能及最近有效帧，两个整车源和三路 MCU 源各自独立过期。见 `core/realtime_status_manager.cc:3052`。 |
| CAN2 或其他主题有连续流量，某传感器仍离线 | 保活只关联已成功解析的配置名，`HasReceivedCanFrame` 也只代表进程曾见过对应帧。见 `core/realtime_status_manager.cc:1788`、`core/realtime_status_manager.cc:1923`、`core/realtime_status_manager.cc:1983`。 |
| 首次故障时间为空或下电故障再次出现 | 查 RTC 校时与事件到达时序。普通故障被相同有效帧再次处理时可补记，恢复保养故障时尚未校时，后续保养定时分支只同步提示字段。下电异常复位在新请求，置位走独立事件源。见 `core/realtime_status_manager.cc:246`、`core/realtime_status_manager.cc:433`、`core/realtime_status_manager.cc:1258`、`core/realtime_status_manager.cc:2991`、`core/realtime_status_manager.cc:3127`。 |

版本/UTF-8、BCM/BMS 多故障、跨信号时效、RFID 与掉电场景可结合主机用例和台架回放检查。[构建与验证](10_build_validation.md) · [核对与工单](11_核对与工单.md)
