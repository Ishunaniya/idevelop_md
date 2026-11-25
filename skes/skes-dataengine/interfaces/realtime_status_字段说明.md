# realtime_status.json 字段说明

> 标明的接口修订以 SKES `main_ui@abea969`（`forklift`）为基线。完整消息见 [Qt 联调指南](qt/Qt联调指南.md)，数据结构参考 [JSONC 示例及其版本说明](examples/realtime_status_注释示例.jsonc)。

> 运行时 JSON 缓存，进程内实时维护，不直接落盘。
> 结构：顶层 `statusIcons` / `settings` + `chache` 子对象（包含来自 CAN/GPS/系统的所有状态）。

---

## 顶层 `statusIcons`（状态图标，来自各 SEP 模块汇聚）

| 字段 | 类型 | 来源 / 说明 |
|---|---|---|
| `aeb` | int | AEB 模块连接状态（SEP 心跳汇聚）0=无 1=连接正常 |
| `bsd` | int | BSD 模块状态（SEP 汇聚聚合值）|
| `alarmIndicator` | int | 报警指示灯（各 SEP alarm 触发后置1）|
| `workMode` | int | 工作模式（预留）|
| `seatBeltWarning` | int | 安全带报警等级（SEP alarm 汇聚）|
| `gpsStatus` | int | GPS 定位状态（GPS SEP 上报）0=无信号 1=定位中 3=已定位 |
| `view_nsat` | int | GPS 可见卫星数（GPS SEP 上报）|
| `networkSignal` | int | 4G 信号强度（Tbox/网络 SEP 上报）0-4 |
| `radarStatus` | int | 雷达模块状态（radar SEP 上报）255=未连接 |
| `sound_light_alarm` | int | 声光报警状态（alarm SEP 汇聚）0=无 1=触发 |
| `peoplewalking` | int | 行人检测报警（DMS/AEB SEP 上报）|
| `dms` | int | DMS 驾驶员监测状态（DMS SEP 上报）|
| `Rgear` | int | 倒档指示（CAN0 0x31A 解析）0=非倒档 1=倒档 |

---

## 顶层 `settings`（运行期设置）

| 字段 | 类型 | 来源 / 说明 |
|---|---|---|
| `reverseGuideLine` | int | 倒车辅助线开关（QT 下发）0=关 1=开 |
| `warningSound` | int | 报警音量（QT `volume` 命令写入）0-100 |

---

## `chache.system`（系统时间/网络，定时更新）

| 字段 | 类型 | 来源 / 说明 |
|---|---|---|
| `systemDate` | string | 系统日期（Linux `localtime()` 每秒刷新）格式 YYYY-MM-DD |
| `systemTime` | string | 系统时间（Linux `localtime()` 每秒刷新）格式 HH:MM:SS |
| `networkSignal` | int | modem 查询所得蜂窝状态：0–4 格，-1 表示明确无 SIM |
| `screenBrightness` | int | 0–100%。用同名控制字段设置，掉电保存。无已保存值时，当前源码加载的默认值为 75% |
| `language` | int | 0=中文，1=英文，掉电保存 |

---

## `chache.mainScreen`（主界面显示数据，来自 CAN0 各帧）

| 字段 | 类型 | 来源帧 | 说明 |
|---|---|---|---|
| `ready` | int | CAN0 0x31A BYTE1 bit0 | READY 就绪灯 0=熄灭 1=点亮 |
| `wrench` | int | CAN0 0x31A BYTE1 bit1 | 维修扳手指示灯 |
| `seatBeltWarning` | int | CAN0 0x31A BYTE1 bit2 | 安全带警告 |
| `footBrake` | int | CAN0 0x31A BYTE1 bit3 | 脚制动指示 |
| `seatWarning` | int | CAN0 0x31A BYTE1 bit4 | 坐椅警告 |
| `handBrake` | int | CAN0 0x31A BYTE1 bit5 | 手刹指示 |
| `headLightStatus` | int | CAN0 0x18FD0291 BYTE3 bit0 | BCM 大灯反馈 |
| `headLight` | int | Qt 命令 | 前大灯控制状态 |
| `faultCount` | int | 故障列表条数 | 故障计数 |
| `cabinFan` | int | Qt 命令 | 驾驶室风扇状态 |
| `rearLight` | int | Qt 命令 | 后工作灯状态 |
| `forkMonitor` | int | Qt 命令 | 货叉监控状态 |
| `oneTouchLeveling` | int | Qt 命令，定时复位 | 一键水平状态 0=停止 1=运行中 |
| `vehicleSpeed` | double | CAN0 0x31A BYTE0 | 车速 单位 km/h |
| `speedMode` | int | CAN0 0x31A / 回读 | 速度模式 0=经济 E，1=标准 S，2=高速 P |
| `batteryLevel` | int | CAN0 0x31A BYTE7 | 电量百分比 0-100 |
| `driveDirection` | int | CAN0 0x31B BYTE0 bit0–1 | 行车方向 0=N，1=右，2=左，3=双箭头闪烁 |
| `wheelDirection` | int | CAN0 0x31B BYTE0 bit0–1 | 轮向原始枚举，与 `driveDirection` 同码。UI 显示规则见[转向对接](qt/转向与一键回中_UI对接.md) |
| `steeringMode` | int | CAN0 0x31B BYTE0 bit2–3 | VCU 转向模式反馈，见[转向对接](qt/转向与一键回中_UI对接.md) |
| `wheelCentering` | int | 命令状态 | 一键回中指令置位 1，定时恢复为 0 |
| `forkWeight` | int | CAN0 0x31A BYTE2–3 | 货叉载重 单位 kg |
| `forkTiltAngle` | double | CAN0 0x585 BYTE0–1 低 12 位 | `raw × 0.1 − 180`，单位 ° |
| `forkHeight` | double | CAN1 0x32B BYTE6–7 | 原始值为毫米，缓存和推送以米表示 |
| `steeringAngle` | double | CAN0 0x360 BYTE2–3 | U16 小端，`raw × 0.1 − 1800`，单位 ° |
| `totalMileage` | double | 持久化 + 运行累计 + Qt修正命令 | 总里程 单位 km；`set_total_mileage` 可强制覆盖并落盘 |
| `singleMileage` | double | 运行累计（本次开机） | 单次里程 单位 km |
| `totalWorkHours` | double | 持久化 + 运行累计 + Qt修正命令 | 总工时 单位 h；`set_total_work_hours` 可强制覆盖并落盘 |
| `cumulativeTotalWorkHours` | double | 持久化 + 运行累计 | 保养累计工时，单位 h |
| `singleWorkHours` | double | 运行累计（本次开机） | 单次工时 单位 h |

---

## 工况与认证状态

旧快照中的 `chache.internal` 是历史结构。当前版本从 `fuseBoxStatus.di1` 读取钥匙状态，从 `bmsData.chargingMode` 读取充电模式。工时计时同时要求钥匙为 ON、未充电且两路信号有效，验证时观察工时增量。Qt 通过 `auth` 应答读取 `authVerified`。

---

## `chache.ioStatus`（IO 状态界面，来自 CAN0/CAN1 各帧）

| 字段 | 类型 | 来源帧 | 说明 |
|---|---|---|---|
| `accelPedalAi1` | int | CAN1 0x32A BYTE1 | 加速踏板 AI1（模拟量） |
| `angleSensorAi1` | int | CAN1 0x32A BYTE2 | 角度传感器 AI1 |
| `brakePedalAi1` | int | CAN1 0x32A BYTE3 | 制动踏板 AI1 |
| `thumbTelescopicAi` | int | CAN1 0x32A BYTE4 | 拇指前移遥控 AI |
| `thumbUpDAi` | int | CAN1 0x32A BYTE5 | 拇指起升遥控 AI |
| `thumbTiltAi` | int | CAN1 0x32A BYTE6 | 拇指倾斜遥控 AI |
| `thumbShiftAi` | int | CAN1 0x32A BYTE7 | 拇指侧移遥控 AI |
| `accelPedalAi2` | int | CAN1 0x32B BYTE1 | 加速踏板 AI2 |
| `angleSensorAi2` | int | CAN1 0x32B BYTE2 | 角度传感器 AI2 |
| `brakePedalAi2` | int | CAN1 0x32B BYTE3 | 制动踏板 AI2 |
| `telescopicPosAi` | int | CAN1 0x32B BYTE4 | 前后移编码器 AI |
| `pressureValveAi` | int | CAN1 0x32B BYTE5 | 液压压力传感器 AI |
| `mastRaiseSwitch` | int | CAN1 0x32C BYTE1 bit0 | 门架上升开关 |
| `mastLowerSwitch` | int | CAN1 0x32C BYTE1 bit1 | 门架下降开关 |
| `attachmentLeftSwitch` | int | CAN1 0x32C BYTE1 bit2 | 属具左移到位开关 |
| `attachmentRightSwitch` | int | CAN1 0x32C BYTE1 bit3 | 属具右移到位开关 |
| `seatBeltSwitch` | int | CAN1 0x32C BYTE1 bit4 | 安全带开关 |
| `opsSeatSwitch` | int | CAN1 0x32C BYTE1 bit5 | 操作员坐椅开关 |
| `brakeSwitch` | int | CAN0 0x31A BYTE1 bit5 | 驻车开关 |
| `safetyPedalSwitch` | int | CAN1 0x32C BYTE1 bit7 | 0=关，1=开。首次解析该帧时创建缓存字段，主动查询前先确认已收到该帧 |
| `attachmentTiltShiftDO` | int | CAN1 0x32C BYTE3 bit0 | 属具倾斜侧移 DO |
| `liftDO` | int | CAN1 0x32C BYTE3 bit1 | 起升 DO |
| `fanDO` | int | CAN1 0x32C BYTE3 bit2 | 风扇 DO |
| `attachmentDO1` | int | CAN1 0x32C BYTE3 bit3 | 属具 DO1 |
| `attachmentDO2` | int | CAN1 0x32C BYTE3 bit4 | 属具 DO2 |
| `strPWM` | int | CAN1 0x32C BYTE4 | 转向阻尼 PWM |
| `teleFPWM` | int | CAN1 0x32C BYTE5 | 前移比例阀 PWM |
| `teleRPWM` | int | CAN1 0x32C BYTE6 | 后移比例阀 PWM |
| `downPWM` | int | CAN1 0x32C BYTE7 | 下降比例阀 PWM |

---

## `chache.faultInfo`（故障与保养提示）

| 字段 | 类型 | 来源 / 说明 |
|---|---|---|
| `faultCount` | int | 当前活跃故障条目数；由 `faultList` 自动汇总 |
| `faultList` | array | 当前故障列表；主动查询返回数组，`filter_table` 推送序列化为 JSON 字符串 |
| `userErr` / `vcuErr` / `driveMcuErr` / `steerMcuErr` / `pumpMcuErr` / `bmsErr` / `bcmErr` | int | 各 CAN 故障源的当前故障码或等级。BCM 的活动故障条目从 `faultList` 读 |
| `maintenanceAlert` | bool | 保养提示是否显示；与 `maintenancePending` 同步 |
| `maintenancePending` | bool | 是否存在待清除的保养提示；为 true 时 UI 显示“清除”按钮 |
| `nextMaintenanceHours` | double | 下一保养固定工时节点（h）：300、1500、2700… |

> 保养提示由 `mainScreen.cumulativeTotalWorkHours` 触发，首次 300 h，后续每 1200 h。Qt 用 `clearMaintenanceAlert=1` 确认，节点按累计工时推进。修正显示工时不影响此计数。

## `chache.rfidData`（RFID 刷卡信息）

| 字段 | 类型 | 来源 / 说明 |
|---|---|---|
| `heartbeatStatus` | int | CAN1 0x4D1 BYTE0 bit0；0=灯灭，1=灯亮 |
| `workStatus` | int | CAN1 0x4D1 BYTE0 bit1；0=待机，1=工作/已解锁 |
| `faultStatus` | int | CAN1 0x4D1 BYTE0 bit2~4；0=正常，1=解卡失败，2=加卡错误 |
| `unlockCardId` | string | CAN1 0x4D1 BYTE1~4，8 位大写十六进制 UID |
| `sequence` | int | 每收到一帧 CAN1 0x4D1 自增，用于诊断 RFID 帧是否到达 |
| `unlockTime` | string | 工作状态 0→1、无故障且卡号非全零时记录的本地解锁时间 |
| `unlockDuration` | int | 有效解锁开始为 0，由 CAN0 0x18FE7C03 的下电请求触发本地时长结算（秒） |
| `rfidHistory` | array | 最近 100 条成功解锁记录；每项含 `cardId`、`unlockTime`、`unlockDuration`；掉电保存 |

> `rfidHistory` 在缓存中为数组，通过 `rfidData.rfidHistory` 主动查询，响应的 `value` 为 JSON 数组序列化后的字符串。周期和全量状态推送均省略历史。详见 [RFID 刷卡历史与保养提示](qt/RFID刷卡历史与保养提示.md)。

---

## `chache.versionInfo`（版本信息，来自 CAN1）

| 字段 | 类型 | 来源帧 | 说明 |
|---|---|---|---|
| `vcuSoftVersion` | string | CAN1 0x33A BYTE1–7 | VCU 软件版本字符串，如 "V1.0.0" 默认 "---" |

---

## `chache` 其他分区

| 字段 | 说明 |
|---|---|
| `runStatus` | 电机、温度等运行状态|
| `driveSettings` | 驱动设置，见 [PDO 对接](qt/驱动与泵设置_PDO对接.md)|
| `pumpSettings` | 泵设置，见 [PDO 对接](qt/驱动与泵设置_PDO对接.md)|
| `bmsData` | BMS 电池数据与控制电压|
| `rfidData` | RFID 实时状态与最近 100 条解锁历史 |
| `fuseBoxStatus` | BCM/保险盒状态，见 [BCM 参数页](qt/BCM参数页_UI对接.md)|

> `chache.bmsData.controlVoltage`（Seq22）为 MCU `mcu_pwd_volt` 实测的低压控制电源电压，源码将 mV 换算为 V。类型为 `double`，分辨率 0.1 V。查询用 `bmsData.controlVoltage`，Qt 状态推送用 `controlVoltage`。另有 `bmsData.voltage` 表示 BMS 电池总电压。

---

## 掉电持久化字段

> 当前源码使用 SQLite `/data/forklift_persistent.db` 中的 `persistent_state.payload`，旧版 `/data/forklift_persistent.json` 可作为迁移来源。RealtimeStatusManager 与 SkesQtBridge 通过同一存储读写各自字段。Qt 从接口获取状态。

| 字段 | 类型 | 说明 |
|---|---|---|
| `password` | string | 操作密码（默认 66999）|
| `speedMode` | int | 速度模式（QT 下发，重启恢复到 0x31D BYTE0 bit0-1）|
| `steeringMode` | int | 转向模式指令待发值，重启恢复到 0x31D BYTE3 bit1–2 |
| `horizontalStopSetting` | int | 货叉一键水平停止设置（QT 下发，重启恢复到 0x31D BYTE1 bit7）|
| `totalMileage` | double | 总里程累计（RealtimeStatusManager 每 60s 定时写入；`set_total_mileage` 修正命令则立即覆盖落盘）|
| `totalWorkHours` | double | 总工时累计（RealtimeStatusManager 每 60s 定时写入；`set_total_work_hours` 修正命令则立即覆盖落盘）|
| `lastSaveTime` | int | 上次保存时间戳（RealtimeStatusManager 写入）|
| `unlockCardId` / `unlockTime` / `unlockDuration` | string / string / int | 兼容既有“最近一次解锁”字段 |
| `rfidHistory` | array | 最近 100 条成功解锁记录，超出后删除最旧记录 |
| `maintenancePending` | bool | 当前是否有待清除保养提示 |
| `nextMaintenanceHours` | double | 下一保养固定工时节点（h） |
