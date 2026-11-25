# vehicleDataEngine 接口说明文档

> 原始接口快照基于 rawframe_process（RSM_v4 / skes_v4）。通道、控制消息、转向、驻车/踏板、RFID 和状态推送口径已按 SKES `main_ui@abea969` 的 `forklift` 实现复核。其他历史字段和计数需按目标版本核对。

[状态字段字典](realtime_status_字段说明.md) · [Qt 联调指南](qt/Qt联调指南.md) · [CAN 验证用例](../validation/叉车CAN帧测试用例.md)

---

## 一、CAN 通道说明

> ⚠️ 源码内部的 channel 编号与物理总线名称存在映射关系，务必注意区分。

| 需求表名称 | 源码 can_channel | CanCommandServer channel | 物理总线用途 |
|-----------|----------------|--------------------------|------------|
| CAN1 | 0（接收）| 0 → port 26002 | 有接收有下发（0x31A/0x18FD0291/0x585/0x0CFF\* 等接收；0x31D 下发）|
| CAN2 | 1（接收）| 1 → port 26003 | 仅接收（0x32A/0x32B/0x32C/0x33A 等）|

> 表中 26002/26003 是 CAN 命令服务发送端；对应接收入口为 16002/16003。

> 本次源码基线的 `FRAME_0x31D_CHANNEL = 0`（源码 CAN0，对应上表需求 CAN1）。目标设备的 Linux 接口和接线按台架配置核对。

---

## 二、0x31D 下发帧结构（源码 CAN0，每 500 ms 周期发送）

| 字节 | Bit | 字段名 | 说明 |
|------|-----|--------|------|
| BYTE0 | Bit0~1 | speedMode | 速度模式：00=E 经济，01=S 标准，10=P 高速 |
| BYTE0 | Bit2 | cabinFan | 驾驶室风扇：0=关 1=开 |
| BYTE0 | Bit3 | ptc | PTC加热：0=关 1=开 |
| BYTE0 | Bit4 | headLight | 前大灯：0=关 1=开 |
| BYTE0 | Bit5 | rearLight | 后大灯：0=关 1=开 |
| BYTE0 | Bit6 | forkMonitor | 货叉监控：0=关 1=开 |
| BYTE1 | Bit0 | heightPreset1 | 高度定址1 触发脉冲（1000ms自复位）|
| BYTE1 | Bit1 | heightPreset2 | 高度定址2 触发脉冲（1000ms自复位）|
| BYTE1 | Bit2 | heightPreset3 | 高度定址3 触发脉冲（1000ms自复位）|
| BYTE1 | Bit3 | heightPreset4 | 高度定址4 触发脉冲（1000ms自复位）|
| BYTE1 | Bit4 | heightPreset5 | 高度定址5 触发脉冲（1000ms自复位）|
| BYTE1 | Bit5 | oneTouchLeveling | 1 触发 1 s 脉冲，0 立即清零|
| BYTE1 | Bit6 | heightPositioning | 高度定址停止，1 s 脉冲 |
| BYTE1 | Bit7 | horizontalStopSetting | 0/1，掉电保存 |
| BYTE3 | Bit0 | wheelCentering | 1 触发 2 s 脉冲 |
| BYTE3 | Bit1–2 | steeringMode | 1=180°，2=360°，掉电保存 |
| BYTE7 | Bit0 | softwareEnable | 0/1，重启恢复 0 |

---

## 三、Qt 下发命令

在 `/skes/filter` 发送 `action=request`、`type=properties`、`data.type=cmd_control`。每条请求携带唯一 `msg_id`，通过 `data.data` 传入 `property_name`、`data_type` 和 `data`。应答和完整示例见 [Qt 联调指南](qt/Qt联调指南.md)。

| 命令 | 接入约定 |
| --- | --- |
| `speedMode`、`steeringMode`、`horizontalStopSetting` | 取值及 CAN 位见上表，成功写入后掉电保存。转向模式按钮按 VCU 反馈显示。 |
| `cabinFan`、`ptc`、`headLight`、`rearLight`、`forkMonitor`、`softwareEnable` | 0/1 控制运行期发送帧。 |
| `heightPreset1` 至 `heightPreset5`、`heightPositioning` | 单次请求触发脉冲，Qt 监听即时状态。详见 [高度定址](qt/高度定址功能对接文档.md)。 |
| `oneTouchLeveling`、`wheelCentering` | 按上表触发。回中仅接受整数 1，详见 [转向与回中](qt/转向与一键回中_UI对接.md)。 |
| `screenBrightness`、`volume`、`language` | 仪表本地设置。亮度和语言掉电保存，音量更新运行期设置。 |

---

## 四、realtime_status.json 常用字段

### 4.1 原始快照结构

当前版本的主要分区与查询入口见 [状态字段字典](realtime_status_字段说明.md)。

```
realtime_status.json
├── statusIcons        ← nanomsg 订阅（AEB/BSD/DMS/雷达/GPS）写入
├── settings           ← 外部 settings 文件写入
└── chache
    ├── system         ← 仪表系统时间
    ├── mainScreen     ← 主界面显示字段
    ├── internal       ← 内部状态（开机/充电/工时计时）
    ├── ioStatus       ← IO状态 + IO输出界面字段
    ├── faultInfo      ← 故障信息界面字段
    ├── versionInfo    ← 版本信息界面字段
    └── runStatus      ← 运行状态界面字段
```

---

### 4.2 statusIcons（顶层）

| 字段名 | 类型 | 说明 | 数据来源 |
|--------|------|------|---------|
| `bsd` | int | BSD盲区预警状态 | nanomsg 订阅 |
| `Rgear` | int | 倒车档标志 | nanomsg 订阅 |
| `aeb` | int | AEB自动紧急制动状态 | nanomsg 订阅 |
| `dms` | int | DMS驾驶员监控状态 | nanomsg 订阅 |
| `radarStatus` | int | 雷达连接状态 | nanomsg 订阅 |
| `gpsStatus` | int | GPS连接状态 | nanomsg 订阅 |
| `gps` | int | GPS定位状态 | nanomsg 订阅 |
| `location` | int | 定位标志 | nanomsg 订阅 |
| `networkSignal` | int | 4G网络信号强度 0~4格 | nanomsg 订阅 |
| `view_nsat` | int | GPS可见卫星数 | nanomsg 订阅 |
| `sound_light_alarm` | int | 声光报警状态 | nanomsg 订阅 |

---

### 4.3 chache.system

| 字段名 | 类型 | 说明 | 需求 | 数据来源 |
|--------|------|------|------|---------|
| `systemDate` | string | 系统日期，格式 xxxx-xx-xx | 主界面 Seq1 | 仪表系统时间 |
| `systemTime` | string | 系统时间，格式 xx:xx:xx | 主界面 Seq2 | 仪表系统时间 |

---

### 4.4 chache.mainScreen（主界面）

| 字段名 | 类型 | 说明 | 需求 | CAN 来源 |
|--------|------|------|------|---------|
| `vehicleSpeed` | double | 车速，单位 km/h，分辨率 0.1 | Seq18/19 | CAN0 0x31A BYTE0 |
| `ready` | int | READY灯，0=不显示 1=显示 | Seq4 | CAN0 0x31A BYTE1 Bit0 |
| `wrench` | int | 维修扳手图标，0=不显示 1=显示 | Seq10 | CAN0 0x31A BYTE1 Bit1 |
| `seatBeltWarning` | int | 安全带警告，**反逻辑**：Bit=0时警告=1 | Seq7 | CAN0 0x31A BYTE1 Bit2 |
| `footBrake` | int | 脚制动图标，0=不显示 1=显示 | Seq5 | CAN0 0x31A BYTE1 Bit3 |
| `seatWarning` | int | 坐椅警告，**反逻辑**：Bit=0时警告=1 | Seq8 | CAN0 0x31A BYTE1 Bit4 |
| `handBrake` | int | 手刹图标，0=不显示 1=显示 | Seq6 | CAN0 0x31A BYTE1 Bit5 |
| `speedMode` | int | 速度模式，0=E 经济，1=S 标准，2=P 高速 | Seq20 | CAN0 0x31A BYTE1 Bit6~7 |
| `forkWeight` | int | 货叉称重，单位 KG | Seq24 | CAN0 0x31A BYTE2~3 |
| `steeringAngle` | double | 驱动轮角度，`raw × 0.1 − 1800`，单位 ° | Seq27/28 | CAN0 0x360 BYTE2–3，小端 |
| `faultCount` | int | 故障数量，>0 时主界面显示故障图标并闪烁 | Seq11 | 故障列表条数 |
| `batteryLevel` | int | 电量百分比 0~100 | Seq21/22 | CAN0 0x31A BYTE7 |
| `headLightStatus` | int | 大灯反馈，0=关 1=开 | Seq9 | CAN0 0x18FD0291 BYTE3 Bit0 |
| `driveDirection` | int | 0=N，1=右，2=左，3=双箭头闪烁 | Seq23 | CAN0 0x31B BYTE0 Bit0–1 |
| `forkTiltAngle` | double | 货叉倾角，`raw × 0.1 − 180`，单位 ° | Seq25 | CAN0 0x585 BYTE0–1 低 12 位 |
| `forkHeight` | double | 货叉高度，原始毫米值换算为米 | Seq26 | CAN1 0x32B BYTE6–7 |
| `totalMileage` | double | 总里程，单位 km，小数点后1位 | Seq29 | 仪表自身计算 |
| `singleMileage` | double | 单次里程，单次开机复位 | Seq30 | 仪表自身计算 |
| `totalWorkHours` | double | 总工时，单位 h，小数点后1位 | Seq33 | 仪表自身计算 |
| `singleWorkHours` | double | 单次工时，单次开机复位 | Seq34 | 仪表自身计算 |
| `cabinFan` | int | 驾驶室风扇状态，0=关 1=开 | Seq12 | Qt 下发 → 0x31D BYTE0 Bit2 |
| `headLight` | int | 前大灯控制状态，0=关 1=开 | Seq13 | Qt 下发 → 0x31D BYTE0 Bit4 |
| `rearLight` | int | 后大灯状态，0=关 1=开 | Seq14 | Qt 下发 → 0x31D BYTE0 Bit5 |
| `forkMonitor` | int | 货叉监控状态，0=关 1=开 | Seq16 | Qt 下发 → 0x31D BYTE0 Bit6 |
| `oneTouchLeveling` | int | 一键水平状态，0=复位，1=脉冲激活 | Seq17 | Qt 控制，0x31D BYTE1 Bit5 |

---

### 4.5 工况与认证状态

原快照中的 `chache.internal` 见 [字段字典的版本说明](realtime_status_字段说明.md)。当前查询使用 `fuseBoxStatus.di1` 与 `bmsData.chargingMode`，认证使用 `auth` 应答中的 `authVerified`。

### 4.6 chache.ioStatus（IO状态 + IO输出界面）

#### AI 采样值（来自 CAN1，需求表 CAN2）

| 字段名 | 类型 | 说明 | 需求 | CAN 来源 |
|--------|------|------|------|---------|
| `accelPedalAi1` | int | 油门采样值1 | IO状态 1.1 | CAN1 0x32A BYTE1 |
| `angleSensorAi1` | int | 方向盘转向角度采样值1 | IO状态 1.2 | CAN1 0x32A BYTE2 |
| `brakePedalAi1` | int | 刹车踏板采样值1 | IO状态 1.3 | CAN1 0x32A BYTE3 |
| `thumbTelescopicAi` | int | 前后移采样值 | IO状态 1.4 | CAN1 0x32A BYTE4 |
| `thumbUpDAi` | int | 升降采样值 | IO状态 1.5 | CAN1 0x32A BYTE5 |
| `thumbTiltAi` | int | 倾斜采样值 | IO状态 1.6 | CAN1 0x32A BYTE6 |
| `thumbShiftAi` | int | 侧移采样值 | IO状态 1.7 | CAN1 0x32A BYTE7 |
| `accelPedalAi2` | int | 油门采样值2 | IO状态 1.9 | CAN1 0x32B BYTE1 |
| `angleSensorAi2` | int | 方向盘转向角度采样值2 | IO状态 1.10 | CAN1 0x32B BYTE2 |
| `brakePedalAi2` | int | 刹车踏板采样值2 | IO状态 1.11 | CAN1 0x32B BYTE3 |
| `telescopicPosAi` | int | 前后移编码器采样值 | IO状态 1.8 | CAN1 0x32B BYTE4 |
| `pressureValveAi` | int | 压力传感器采样值 | IO状态 1.12 | CAN1 0x32B BYTE5 |

#### DI 开关量（CAN1 0x32C BYTE1；驻车开关来自 CAN0 0x31A BYTE1）

| 字段名 | 类型 | 说明 | 需求 | CAN 来源 |
|--------|------|------|------|---------|
| `mastRaiseSwitch` | int | 门架上升到位开关，0=断 1=通 | IO状态 1.14 | CAN1 0x32C BYTE1 Bit0 |
| `mastLowerSwitch` | int | 门架下降到位开关，0=断 1=通 | IO状态 1.15 | CAN1 0x32C BYTE1 Bit1 |
| `attachmentLeftSwitch` | int | 属具左移到位，0=断 1=通 | IO状态 1.16 | CAN1 0x32C BYTE1 Bit2 |
| `attachmentRightSwitch` | int | 属具右移到位，0=断 1=通 | IO状态 1.17 | CAN1 0x32C BYTE1 Bit3 |
| `seatBeltSwitch` | int | 安全带开关信号，0=断 1=通 | IO状态 1.18 | CAN1 0x32C BYTE1 Bit4 |
| `opsSeatSwitch` | int | 座椅开关，0=断 1=通 | IO状态 1.19 | CAN1 0x32C BYTE1 Bit5 |
| `brakeSwitch` | int | 驻车开关，0=断 1=通 | IO状态 1.13 | CAN0 0x31A BYTE1 Bit5 |
| `safetyPedalSwitch` | int | 安全踏板开关，0=关 1=开 | IO状态 1.23 | CAN1 0x32C BYTE1 Bit7 |

#### DO 输出开关量（来自 CAN1 0x32C BYTE3）

| 字段名 | 类型 | 说明 | 需求 | CAN 来源 |
|--------|------|------|------|---------|
| `attachmentTiltShiftDO` | int | 倾斜开关控制 | IO输出 13 | CAN1 0x32C BYTE3 Bit0 |
| `liftDO` | int | 起升开关控制 | IO输出 10 | CAN1 0x32C BYTE3 Bit1 |
| `fanDO` | int | 散热风扇控制 | IO输出 14 | CAN1 0x32C BYTE3 Bit2 |
| `attachmentDO1` | int | 左移/前倾开关控制 | IO输出 11 | CAN1 0x32C BYTE3 Bit3 |
| `attachmentDO2` | int | 右移/后倾开关控制 | IO输出 12 | CAN1 0x32C BYTE3 Bit4 |

#### PWM 输出值（来自 CAN1 0x32C BYTE4~7）

| 字段名 | 类型 | 说明 | 需求 | CAN 来源 |
|--------|------|------|------|---------|
| `strPWM` | int | 转向阻尼PWM控制值 | IO输出 4 | CAN1 0x32C BYTE4 |
| `teleFPWM` | int | 前移比例阀PWM控制值 | IO输出 2 | CAN1 0x32C BYTE5 |
| `teleRPWM` | int | 后移比例阀PWM控制值 | IO输出 3 | CAN1 0x32C BYTE6 |
| `downPWM` | int | 下降比例阀PWM控制值 | IO输出 1 | CAN1 0x32C BYTE7 |

#### 电机状态机 & 承载轮PWM（来自 CAN0）

| 字段名 | 类型 | 说明 | 需求 | CAN 来源 |
|--------|------|------|------|---------|
| `strMotorState` | int | 转向电机状态机，Bit0=HMOE Bit1=中位信号 | IO输出 5 | CAN0 0x360 BYTE0 |
| `driveMotorState` | int | 行走1状态机（0=Init 1=Standby 2=TorqueCtrl 3=SpeedCtrl 5=Failure）| IO输出 6 | CAN0 0x0CFF0008 BYTE6 Bit0~3 |
| `pumpMotorState` | int | 油泵1状态机（同行走状态机编码）| IO输出 7 | CAN0 0x0CFF0009 BYTE6 Bit0~3 |
| `leftLoadWheelPWM` | int | 左承载轮PWM信号值 | IO输出 8 | CAN0 0x18FF6E17 BYTE5 |
| `rightLoadWheelPWM` | int | 右承载轮PWM信号值 | IO输出 9 | CAN0 0x18FF6E17 BYTE6 |

---

### 4.7 chache.faultInfo（故障信息界面）

| 字段名 | 类型 | 说明 | 需求 | CAN 来源 |
|--------|------|------|------|---------|
| `userErr` | int | 用户提醒故障码，范围 1–20 | 故障信息 类型 1 | CAN0 0x31A BYTE6 |
| `vcuErr` | int | 其他非零故障码归为 VCU 类 | 故障信息 类型 2 | CAN0 0x31A BYTE6 |

---

### 4.8 chache.versionInfo（版本信息界面）

| 字段名 | 类型 | 说明 | CAN 来源 |
|--------|------|------|---------|
| `vcuSoftVersion` | string | VCU软件版本号，ASCII字符串 | CAN1 0x33A BYTE1–7 |

---

### 4.9 chache.rfidData（RFID刷卡信息）

> 当前基线由 CAN1（需求表 CAN2）的 `0x4D1` 提供状态，CAN0 `0x18FE7C03` 下电请求触发时长结算。实时属性用下表的裸字段名，历史使用 `rfidData.rfidHistory` 主动查询。见 [RFID 对接](qt/RFID刷卡历史与保养提示.md)。

| 字段名 | 类型 | 说明 | 需求# | CAN 来源 |
|--------|------|------|-------|---------|
| `heartbeatStatus` | int | 心跳状态，0=指示灯灭 1=指示灯亮 | 1 | CAN1 0x4D1 byte0 bit0 |
| `workStatus` | int | 工作状态，0=待机 1=工作 | 2 | CAN1 0x4D1 byte0 bit1 |
| `faultStatus` | int | 故障状态，0=正常 1=解卡失败/IC卡未录入 2=加卡错误/已达最大加卡数 | 3 | CAN1 0x4D1 byte0 bit2~4 |
| `sequence` | int | 序号，仪表自增（每收到 0x4D1 帧 +1，重启归零） | 4 | 仪表自行维护 |
| `unlockCardId` | string | 解锁卡号，4字节 UID 格式化为大写十六进制，如 `"A1B2C3D4"` | 5 | CAN1 0x4D1 byte1~4 |
| `unlockTime` | string | 解卡时间，格式 `YYYY-MM-DD HH:MM:SS`，有效解锁时仪表自动记录 | 6 | 仪表自行记录 |
| `unlockDuration` | int | 有效解锁后开始本地计时，下电结算为秒 | 7 | CAN0 0x18FE7C03 下电请求 |

**Push 属性名对照表**（Qt 侧订阅 `/skes/filter` 时使用）：

| JSON 字段名 | Push property_name | data_type |
|------------|-------------------|-----------|
| `heartbeatStatus` | `heartbeatStatus` | int |
| `workStatus` | `workStatus` | int |
| `faultStatus` | `faultStatus` | int |
| `sequence` | `sequence` | int |
| `unlockCardId` | `unlockCardId` | string |
| `unlockTime` | `unlockTime` | string |
| `unlockDuration` | `unlockDuration` | int |

---

### 4.10 chache.runStatus（运行状态界面）

| 字段名 | 类型 | 说明 | 需求 | 偏移/分辨率 | CAN 来源 |
|--------|------|------|------|------------|---------|
| `driveMotorTargetSpeed` | int | 行走电机目标速度，单位 RPM | 3.1 | 偏移 -10000 | CAN0 0x0CFF08EF BYTE3~4 |
| `strMotorTargetSpeed` | int | 转向电机目标速度，单位 RPM | 3.2 | 偏移 -5000 | CAN0 0x359 BYTE4~5 |
| `pumpMotorTargetSpeed` | int | 油泵电机目标速度，单位 RPM | 3.3 | 偏移 -10000 | CAN0 0x0CFF09EF BYTE3~4 |
| `driveMotorTorque` | int | 行走电机扭矩，单位 NM | 3.4 | 偏移 -1023 | CAN0 0x0CFF0008 BYTE2~3 |
| `driveMotorSpeed` | int | 行走电机转速，单位 rpm | 3.5 | 偏移 -32767 | CAN0 0x0CFF0008 BYTE4~5 |
| `driveMotorTemp` | int | 行走电机温度，单位 ℃ | 3.6 | 偏移 -40 | CAN0 0x0CFF0108 BYTE4 |
| `driveIGBTTemp` | int | 行走IGBT温度，单位 ℃ | 3.7 | 偏移 -40 | CAN0 0x0CFF0108 BYTE5 |
| `strMotorCurrent` | double | 转向电机电流，单位 A | 3.8 | ×0.1 偏移 -500 | CAN0 0x359 BYTE0~1 |
| `strMotorSpeed` | int | 转向电机转速，单位 RPM | 3.9 | 偏移 -5000 | CAN0 0x360 BYTE4~5 |
| `pumpMotorTorque` | int | 油泵电机扭矩，单位 NM | 3.12 | 偏移 -1023 | CAN0 0x0CFF0009 BYTE2~3 |
| `pumpMotorSpeed` | int | 油泵电机转速，单位 rpm | 3.13 | 偏移 -32767 | CAN0 0x0CFF0009 BYTE4~5 |
| `pumpMotorTemp` | int | 油泵电机温度，单位 ℃ | 3.14 | 偏移 -40 | CAN0 0x0CFF0109 BYTE4 |
| `pumpIGBTTemp` | int | 油泵IGBT温度，单位 ℃ | 3.15 | 偏移 -40 | CAN0 0x0CFF0109 BYTE5 |

> ⚠️ **待实现**：3.10 转向电机温度、3.11 转向IGBT温度，需求表标注"待定"，CAN 帧未确认，暂未添加。

---

## 五、持久化文件字段说明

当前基线使用 SQLite `/data/forklift_persistent.db`。旧版 `/data/forklift_persistent.json` 用于迁移。字段来源见 [状态字段字典](realtime_status_字段说明.md)。

| 字段名 | 负责模块 | 说明 |
|--------|---------|------|
| `totalMileage` | RealtimeStatusManager | 总里程，每 60s 保存 |
| `totalWorkHours` | RealtimeStatusManager | 总工时，每 60s 保存 |
| `lastSaveTime` | RealtimeStatusManager | 上次保存时间戳 |
| `password` | SkesQtBridge | 开机密码，默认值见 SKES 源码的 `DEFAULT_PASSWORD` |
| `speedMode` | SkesQtBridge | 速度模式（0/1/2）|
| `steeringMode` | SkesQtBridge | 转向模式待发值（1/2） |
| `horizontalStopSetting` | SkesQtBridge | 一键水平停止使能（0/1）|

> Qt 通过 `auth` 应答读取 `authVerified`。认证状态在进程重启后重新建立。

---

## 六、SKES 推送字段汇总

VEH 默认每 500 ms 检查状态变化。收到 CAN0 `0x18FE7C03` 后发送首个周期状态快照，随后默认每 5 秒发送完整状态，其余轮次只通过 `/skes/filter` 发送变化字段。现行消息格式、状态推送与查询入口见 [Qt 联调指南](qt/Qt联调指南.md) 和 [状态字段字典](realtime_status_字段说明.md)。

下列字段需要区分缓存与线上的表现形式。

| 用途 | 查询或推送形式 |
| --- | --- |
| 通用状态 | 查询使用 `分区.字段`，推送中的 `data.data` 项使用该字段的发布名 |
| RFID 历史 | 查询 `rfidData.rfidHistory` 返回序列化字符串 |
| 故障列表 | 查询 `faultInfo.faultList` 返回数组，周期推送的 `faultList` 属性为序列化字符串 |
| PDO 设置 | 查询和推送用带分区的参数名，见 [PDO 对接](qt/驱动与泵设置_PDO对接.md) |
