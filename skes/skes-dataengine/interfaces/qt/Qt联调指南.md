# SKES DataEngine × Qt 联调指南

> 通信基线：SKES `main_ui@abea969`，叉车 `forklift`。原稿从 `v0.1.0.3.alpha26` 开始记录工时、里程、亮度和语言；目标固件以配套版本为准。
> 文档面向：skes-ui (Qt5) 开发人员  
> 维护人：yuping.liu（dataengine 侧）
> 通用规范现有 [SKES v0.14 PDF](../../../SKES基于nanomsg的通信规范.pdf) 和[协议解读](../../references/skes-protocol/SKES通信协议解读.md)。本指南描述 `main_ui@abea969` 实现基线；v0.14 未定义本指南使用的 `cmd_control` 载荷，不能据此直接替换本文消息字段。

---

## 1. 通信基础

Qt 与 dataengine 经 `skes-relay` 的 nanomsg PUB/SUB 在 `/skes/filter` 上交换 SKES 消息。默认 relay 输入端口为 `19225`，输出端口为 `19226`。以下示例展示应用层 JSON 正文；Qt 侧使用项目已有 SKES 封装。

### 1.1 Qt → dataengine（下发）

```json
{
  "version": "1.0",
  "id": "",
  "ts": 1716700000000,
  "msg_id": "brightness-example",
  "action": "request",
  "type": "properties",
  "data": {
    "type": "cmd_control",
    "data": [
      { "index": -1, "property_name": "screenBrightness", "data_type": "int", "data": 80 }
    ]
  }
}
```

实际请求使用当前毫秒时间戳和唯一、非空的 `msg_id`。驱动与泵设置每条 PDO 写请求只提交一个参数。

### 1.2 dataengine → Qt（应答）

响应回显请求的 `msg_id`。控制结果是整数，`data.result=0` 表示成功。单项返回与回滚的示例见[驱动与泵设置 PDO 对接](驱动与泵设置_PDO对接.md)。

```json
{
  "version": "1.0",
  "id": "",
  "ts": 1716700000100,
  "msg_id": "brightness-example",
  "action": "response",
  "type": "properties",
  "data": {
    "type": "cmd_control",
    "result": 0,
    "message": "OK",
    "data": [{ "property_name": "screenBrightness", "result": 0, "data_type": "int", "data": 80 }]
  }
}
```

### 1.3 dataengine → Qt（周期推送 filter_table）

状态推送使用 `action=post`、`type=properties`、`data.type=filter_table`。Qt 遍历 `data.data`，按 `property_name` 更新 `data` 值。

```json
{
  "version": "1.0",
  "id": "",
  "ts": 1716700000500,
  "action": "post",
  "type": "properties",
  "data": {
    "type": "filter_table",
    "data": [{ "property_name": "screenBrightness", "data_type": "int", "data": 80 }]
  }
}
```

DataEngine 默认每 500 ms 检查变化。启动后先等待 CAN0 `0x18FE7C03`（至少 1 字节），随后发送首个完整状态快照，并默认每 5 秒补一次完整快照。其余推送只携带变化项。无变化的检查周期可以没有消息。增量包缺少的属性继续使用原值。发送失败后按上一次成功发送的状态重新比较。刷卡历史通过主动查询获取，在[RFID 与保养对接](RFID刷卡历史与保养提示.md)中有完整示例。

---

## 2. 工时、里程、亮度与语言

以下属性支持 `cmd_control` 下发设置。

| 属性名 | data_type | 有效范围 | 掉电保存 | 说明 |
|---|---|---|---|---|
| `totalWorkHours` | `double` | ≥ 0.0 | ✅ | 强制修正总工作时间（单位：小时） |
| `totalMileage` | `double` | ≥ 0.0 | ✅ | 强制修正总里程（单位：km） |
| `screenBrightness` | `int` | 0 ~ 100 | ✅ | 屏幕亮度百分比（0 = 硬件最低亮度，非黑屏） |
| `language` | `int` | 0 = 中文, 1 = 英文 | ✅ | 界面语言 |

---

## 3. 属性详解

### 3.1 totalWorkHours — 总工作时间修正

用途：后台管理或服务工程师在界面上修改车辆累计工作时间（例如更换控制器后对齐历史数据）。

**下发示例（设置为 1234.5 小时）：**

```json
{
  "version": "1.0",
  "id": "qt-instrument",
  "ts": 1716700000000,
  "msg_id": "msg-001",
  "action": "request",
  "type": "properties",
  "data": {
    "type": "cmd_control",
    "data": [
      {
        "index": -1,
        "property_name": "totalWorkHours",
        "data_type": "double",
        "data": 1234.5
      }
    ]
  }
}
```

**本地缓存路径**（推送的 `property_name` 使用末段字段名）：

```
chache.mainScreen.totalWorkHours    → double，单位 h
chache.versionInfo.meterWorkHours   → double，单位 h（仪表盘镜像字段）
```

**注意：**
- 保存成功后更新工时并写入 SQLite 掉电数据。
- 重启后自动恢复为最后一次设置的值。
- 负数返回 `-3`。

---

### 3.2 totalMileage — 总里程修正

用途：同上，修正车辆累计行驶里程，负数返回 `-3`。

**下发示例（设置为 5678.9 km）：**

```json
{
  "version": "1.0",
  "id": "qt-instrument",
  "ts": 1716700000000,
  "msg_id": "msg-002",
  "action": "request",
  "type": "properties",
  "data": {
    "type": "cmd_control",
    "data": [
      {
        "index": -1,
        "property_name": "totalMileage",
        "data_type": "double",
        "data": 5678.9
      }
    ]
  }
}
```

**本地缓存路径**（推送的 `property_name` 使用末段字段名）：

```
chache.mainScreen.totalMileage         → double，单位 km
chache.versionInfo.meterTotalMileage   → double，单位 km（仪表盘镜像字段）
```

---

### 3.3 screenBrightness — 屏幕亮度

**Qt 侧使用 0~100 的百分比，dataengine 负责映射到硬件亮度值（sysfs 5–255，按平方曲线），Qt 无需关心底层映射。**

| Qt 值 | 实际硬件值 | 说明 |
|---|---|---|
| 0 | 5 | 最低亮度（硬件下限，不黑屏） |
| 50 | 67 | 中等亮度 |
| 100 | 255 | 最高亮度 |

**下发示例（设置为 80%）：**

```json
{
  "version": "1.0",
  "id": "qt-instrument",
  "ts": 1716700000000,
  "msg_id": "msg-003",
  "action": "request",
  "type": "properties",
  "data": {
    "type": "cmd_control",
    "data": [
      {
        "index": -1,
        "property_name": "screenBrightness",
        "data_type": "int",
        "data": 80
      }
    ]
  }
}
```

**本地缓存路径**（推送的 `property_name` 使用末段字段名）：

```
chache.system.screenBrightness   → int，0~100
```

**初始值读取（Qt 启动时）：**  
Qt 启动后等待第一次 `filter_table` 推送，从 `data.data` 中名为 `screenBrightness` 的属性读取当前值，用于初始化界面滑块位置。

**注意：**
- 下发后 dataengine 立即写入 sysfs，屏幕亮度实时生效。
- 超出 0~100 的值会被 clamp，不会报错。
- 属性名统一使用 `screenBrightness`（不是 `brightness`）。

---

### 3.4 language — 界面语言

| 值 | 含义 |
|---|---|
| 0 | 中文（默认） |
| 1 | 英文 |

**下发示例（切换为英文）：**

```json
{
  "version": "1.0",
  "id": "qt-instrument",
  "ts": 1716700000000,
  "msg_id": "msg-004",
  "action": "request",
  "type": "properties",
  "data": {
    "type": "cmd_control",
    "data": [
      {
        "index": -1,
        "property_name": "language",
        "data_type": "int",
        "data": 1
      }
    ]
  }
}
```

**本地缓存路径**（推送的 `property_name` 使用末段字段名）：

```
chache.system.language   → int，0 或 1
```

**注意：**
- dataengine 仅负责持久化语言设置并通过 `filter_table` 通知 Qt 当前值。
- Qt 侧收到 `language` 字段变更后，负责自行切换界面语言资源（Qt Linguist / tr()）。
- 非 0/1 的值传入时，dataengine 会原样存储（不做 clamp），建议 Qt 侧只传 0 或 1。

---

## 4. 状态树路径速查

下表列出本次新增字段在 dataengine 本地状态树中的缓存路径。对外推送按第 1.3 节的属性数组读取：

| 字段 | JSON 路径 | 类型 | 说明 |
|---|---|---|---|
| 总工作时间 | `chache.mainScreen.totalWorkHours` | double | 主界面读值路径 |
| 总工作时间（仪表） | `chache.versionInfo.meterWorkHours` | double | 仪表盘版本信息路径 |
| 总里程 | `chache.mainScreen.totalMileage` | double | 主界面读值路径（km） |
| 总里程（仪表） | `chache.versionInfo.meterTotalMileage` | double | 仪表盘版本信息路径 |
| 屏幕亮度 | `chache.system.screenBrightness` | int | 0~100 |
| 语言 | `chache.system.language` | int | 0=中文, 1=英文 |

---

## 5. 主动查询（可选）

若 Qt 需要立刻拉取当前值（不等待下次 filter_table 推送），可发送 `query` 请求：

```json
{
  "version": "1.0",
  "id": "qt-instrument",
  "ts": 1716700000000,
  "msg_id": "msg-query-001",
  "action": "request",
  "type": "properties",
  "data": {
    "type": "query",
    "data": [
      { "index": -1, "property_name": "system.screenBrightness", "data_type": "int" },
      { "index": -1, "property_name": "system.language", "data_type": "int" },
      { "index": -1, "property_name": "mainScreen.totalWorkHours", "data_type": "double" },
      { "index": -1, "property_name": "mainScreen.totalMileage", "data_type": "double" }
    ]
  }
}
```

响应的 `data.data` 逐项给出 `property_name`、整数 `result` 和 `value`。查询路径使用 `分区.字段`，例如 `mainScreen.totalWorkHours`。

---

## 6. 联调测试工具

dataengine 提供命令行测试工具 `skes_qt_bridge_tester`，可在开发机上模拟 Qt 下发：

```bash
# 编译（在 skes-dataengine build 目录下）
make skes_qt_bridge_tester

# 设置总工作时间为 300 小时
./skes_qt_bridge_tester set_total_work_hours 300

# 设置总里程为 12345.6 km
./skes_qt_bridge_tester set_total_mileage 12345.6

# 设置屏幕亮度为 80%
./skes_qt_bridge_tester set_brightness 80

# 切换语言为英文
./skes_qt_bridge_tester set_language 1

# 订阅 filter_table 推送（验证字段变更）
./skes_qt_bridge_tester subscribe --full
```

---

## 7. 持久化说明

四个属性由 DataEngine 写入 SQLite `/data/forklift_persistent.db`，设备重启后恢复。旧 JSON `/data/forklift_persistent.json` 用作迁移来源。Qt 通过消息接口读写属性。下例为存储中的 JSON 字段片段。

```json
{
  "totalWorkHours": 1234.5,
  "totalMileage": 5678.9,
  "language": 1,
  "screenBrightness": 80
}
```

---

## 8. RFID 刷卡信息（rfidData）

RFID 状态和卡号来自 CAN1 `0x4D1`，有效解锁时开始本地计时，由 CAN0 `0x18FE7C03` 的下电请求结束。DataEngine 通过 `filter_table` 推送实时属性。完整会话和历史规则见 [RFID 与保养对接](RFID刷卡历史与保养提示.md)。

### 8.1 字段说明

下表字段缓存在 `chache.rfidData`，状态推送用单项属性名。历史数据使用 `rfidData.rfidHistory` 单独查询。

| 字段名 | 类型 | 来源报文 | 说明 |
|---|---|---|---|
| `heartbeatStatus` | int | CAN1 0x4D1 byte0 bit0 | RFID 模块心跳指示灯状态：0=灯灭，1=灯亮 |
| `workStatus` | int | CAN1 0x4D1 byte0 bit1 | 工作状态：0=待机，1=工作（已刷卡解锁） |
| `faultStatus` | int | CAN1 0x4D1 byte0 bit2~4 | 故障状态，见下表 |
| `unlockCardId` | string | CAN1 0x4D1 byte1~4 | 当前解锁卡号，4字节 UID 十六进制字符串，如 `"A1B2C3D4"` |
| `sequence` | int | CAN1 0x4D1 | 收到 0x4D1 报文时自动 +1 的计数器 |
| `unlockTime` | string | 由 dataengine 生成 | 有效解锁时记录的本地时间，格式 `"YYYY-MM-DD HH:MM:SS"` |
| `unlockDuration` | int | DataEngine 本地计时 | 有效解锁开始为 0，下电结算为整秒 |

### 8.2 faultStatus 枚举

| 值 | 含义 |
|---|---|
| 0 | 正常 |
| 1 | 解卡失败 / IC 卡未录入 |
| 2 | 加卡错误 / 已达最大录入数 |

### 8.3 sequence 的用途

`sequence` 每次收到 0x4D1 报文时自增（不重置）。  
Qt 可用 `sequence` 判断是否收到新的 RFID 状态帧，结合 `workStatus` 的 0→1 跳变、故障为 0 和非全零卡号识别有效解锁。

```js
// 伪代码示例
if (newData.rfidData.sequence !== lastSequence) {
    lastSequence = newData.rfidData.sequence;
    // 收到新状态帧，结合 workStatus 判断是否解锁
}
```

### 8.4 unlockTime 说明

`unlockTime` 在有效解锁时更新，心跳不刷新此时间。
格式示例：`"2026-05-26 14:30:00"`

### 8.5 RFID 缓存路径速查

```
chache.rfidData.heartbeatStatus   → int    心跳灯
chache.rfidData.workStatus        → int    工作状态
chache.rfidData.faultStatus       → int    故障码
chache.rfidData.unlockCardId      → string 卡号(8位十六进制)
chache.rfidData.sequence          → int    RFID 状态帧序号
chache.rfidData.unlockTime        → string 最近解锁时间 "YYYY-MM-DD HH:MM:SS"
chache.rfidData.unlockDuration    → int    当前会话时长，结算后为整秒
```

### 8.6 注意事项

- `rfidData` 字段**只读**，Qt 侧不支持通过 `cmd_control` 写入（RFID 数据来自 CAN 硬件，非可配置项）。
- 若 RFID 模块未接入或 CAN 总线无报文，所有字段保持初始值：数值字段为 `0`，字符串字段为 `""`。
- `unlockCardId` 是最近一帧的原始 UID。判断有效解锁还需工作状态边沿和故障状态，查询历史时取持久化记录中的卡号。

---

## 9. 常见问题

**Q：下发 totalWorkHours 后，filter_table 里读到的值没变？**  
A：先核对控制应答，再等待后续变化推送，或主动 `query mainScreen.totalWorkHours`。

**Q：screenBrightness 设置 0 会黑屏吗？**  
A：本源码基线将 0% 映射到 sysfs 值 5，100% 映射到 255。实际亮度以板卡和屏幕版本的显示为准。

**Q：重启后亮度/语言会不会恢复默认？**  
A：不会，两者均持久化。dataengine 启动时从 SQLite 读取并恢复，亮度还会同步写入 sysfs 立即生效。

**Q：totalWorkHours 和 totalMileage 是覆盖写还是增量加？**  
A：是**覆盖写**，即下发的值就是新的绝对值，不是在原有基础上加减。
