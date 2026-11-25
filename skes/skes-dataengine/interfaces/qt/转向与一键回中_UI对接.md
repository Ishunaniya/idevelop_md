# 叉车UI对接说明

> 源码基线：SKES `main_ui@abea969`（`forklift`）。本页描述 dataengine 接口。Qt 源码已有这些属性的处理，各页面实际行为按配套固件联调。

DataEngine 复用 `driveDirection`、`steeringAngle`，并提供 `wheelDirection`、`wheelCentering`、`steeringMode`。通道编号沿用源码，CAN0 对应需求表 CAN1。

## 1. 主界面

| 功能 | 字段 | 类型 / 默认值 | CAN位置 |
| --- | --- | --- | --- |
| 原有行车方向 | `driveDirection` | int / 0 | CAN0 `0x31B` Byte0 Bit0～1 |
| 驱动轮动态图、数字角度（27、28） | `steeringAngle` | double / 0.0，单位° | CAN0 `0x360` Byte2～3 |
| 新增轮向指示（35） | `wheelDirection` | int / 0 | CAN0 `0x31B` Byte0 Bit0～1 |
| 暖风加热按钮（36） | 预留，无接口 | — | — |
| 一键回中（37） | `wheelCentering` | int / 0 | 指令：CAN0 `0x31D` Byte3 Bit0 |

`driveDirection`、`steeringAngle`、`wheelDirection`只读；`wheelCentering`可触发控制，并接收指令状态。

### 行车方向和轮向

下表的轮向左右列保留原交接约定。此源码基线的 `Gadget_1.qml` 用 `wheelDirection` 控制箭头显隐，用 `directionValue` 与轮角选择箭头落在哪一侧，两者的页面效果请按目标 UI 版本和客户要求联调。

两者收到相同的原始编码，显示规则分别如下：

| 数值 | CAN编码 | 原有行车方向 `driveDirection` | 新增轮向 `wheelDirection` |
| --- | --- | --- | --- |
| 0 | 00 | N | 无箭头 |
| 1 | 01 | 右箭头 | 左箭头 |
| 2 | 10 | 左箭头 | 右箭头 |
| 3 | 11 | 双箭头闪烁 | 无箭头 |

原行车方向已取消 CAN0 `0x0CFF0008` 来源，默认值从10000改为0。当前 Qt 源码已将 `driveDirection` 绑定到 `directionValue` 的 0–3 枚举，方向图标显隐和双闪也已有绑定。

轮向显示绑定 `wheelDirection`，收到 0 或 3 时隐藏箭头。行车方向收到3时由UI启动双箭头闪烁，两箭头同时亮灭，每500ms切换一次可见状态（亮500ms、灭500ms）；切换到其他值时停止闪烁，恢复对应显示。

### 驱动轮角度

27、28继续共用 `steeringAngle` → `VehicleController.wheelAngle`，页面上的前后排列保持原样。0°水平，−90°垂直向上，90°垂直向下；动态图显示0～180°和0～−180°，数字沿用一位小数。

CAN字节按小端无符号数解析。数据引擎计算从 `raw × 0.1 − 1200` 改为 **`raw × 0.1 − 1800`**。UI直接使用收到的角度，不再乘分辨率或减偏移，也不增加第二个角度字段。−180°～180°是页面显示要求，数据引擎未裁剪数值范围。

### 一键回中

按钮按 `wheelCentering` 显示：0空心、1实心。点击发送整数 `wheelCentering=1`；数据引擎置位并立即推送1，2000ms到期后自动清0并推送0。UI跟随推送更新，不在松手或到期时另发0，接口只接受1作为触发值。

不带记忆，再次发送有效值 1 会重新计时。本次基线的 Qt 按钮处理仍会在连续点击时切换本地值并可能发送 0，而 dataengine 只接受 1。需要联调连续点击、拒绝响应和图标恢复。该状态表示指令位，不表示车辆已经回到中心。复位由100ms定时检查执行，清0后的CAN报文随下一次500ms周期发送。

主界面暖风仅预留，本次没有新增字段或控制指令。

## 2. 快捷页面

180°和360°按钮共用 `steeringMode`，类型int，反馈默认值0。

| 反馈值 | 180°按钮 | 360°按钮 |
| --- | --- | --- |
| 0或3 | 空心 | 空心 |
| 1（01） | 实心 | 空心 |
| 2（10） | 空心 | 实心 |

| 操作 / 来源 | 接口值 | CAN位置 |
| --- | --- | --- |
| 点击180° | 发送整数 `steeringMode=1` | CAN0 `0x31D` Byte3 Bit1～2写01 |
| 点击360° | 发送整数 `steeringMode=2` | CAN0 `0x31D` Byte3 Bit1～2写10 |
| 接收实际模式 | 读取 `steeringMode` 推送 | CAN0 `0x31B` Byte0 Bit2～3 |

选择由数据引擎保存，启动时恢复待发指令；保存失败会回滚设置和发送位。**点击、控制回复成功、恢复保存值都不直接改变实心图标，图标只跟随VCU反馈。** UI不用另存选中状态，控制接口不接受0或3。

原有空调、暖风入口及接口保留。

## 3. 消息对接

继续使用原有SKES封装，topic为 `/skes/filter`。以下为JSON正文示例；发送时使用当前毫秒时间戳和非空、不同的 `msg_id`。

5个字段都存放在数据引擎 `chache.mainScreen`，其中 `steeringMode` 用于快捷页面。名称写法区分如下：

| 用途 | 字段名 | 取值位置 |
| --- | --- | --- |
| 状态推送 | `driveDirection` 等，不带分区 | 每项的 `data` |
| 控制指令 | `wheelCentering`、`steeringMode`，不带分区 | 每项的 `data` |
| 查询 | `mainScreen.driveDirection` 等，带分区 | 回复每项的 `value` |

### 状态推送

`action=post`、`type=properties`、`data.type=filter_table`。示例只列本次相关字段：

```json
{
  "version": "1.0", "id": "", "ts": 1700000000000,
  "action": "post", "type": "properties",
  "data": {
    "type": "filter_table",
    "data": [
      {"index": -1, "property_name": "driveDirection", "data_type": "int", "data": 1},
      {"index": -1, "property_name": "steeringAngle", "data_type": "double", "data": -90.0},
      {"index": -1, "property_name": "wheelDirection", "data_type": "int", "data": 1},
      {"index": -1, "property_name": "wheelCentering", "data_type": "int", "data": 0},
      {"index": -1, "property_name": "steeringMode", "data_type": "int", "data": 2}
    ]
  }
}
```

默认每500ms检查变化、每5秒补发全量；回中1/0还会立即单独推送。UI逐项更新，包里未出现的字段保留原值。

沿用现有启动条件：收到 CAN0 `0x18FE7C03` 后才开始周期推送；若尚未收到 `0x31B` 或 `0x360`，相关字段仍可能是默认值。

### 控制请求和回复

回中请求：

```json
{
  "version": "1.0", "id": "qt-instrument", "ts": 1700000000000,
  "msg_id": "center-001", "action": "request", "type": "properties",
  "data": {
    "type": "cmd_control",
    "data": [
      {"index": -1, "property_name": "wheelCentering", "data_type": "int", "data": 1}
    ]
  }
}
```

转向模式使用同一格式，把数组项的 `property_name` 改为 `steeringMode`、`data` 改为1或2，并更换 `msg_id`。这两个控制字段必须传JSON整数，不能传字符串、布尔值或小数。

成功回复：

```json
{
  "version": "1.0", "id": "", "ts": 1700000000000,
  "msg_id": "center-001", "action": "response", "type": "properties",
  "data": {
    "type": "cmd_control", "result": 0, "message": "OK",
    "data": [
      {"property_name": "wheelCentering", "result": 0, "data_type": "int", "data": 1}
    ]
  }
}
```

按 `msg_id` 关联请求，先检查 `data.result`：

| 结果 | 含义 |
| --- | --- |
| 0 | 已写入发送缓冲；转向选择已保存。不代表CAN发送成功或车辆动作完成 |
| −3 | 参数不合法，未执行 |
| −7 | 转向选择保存失败，已回滚 |

上表按单字段控制请求解释；批量请求整体失败不代表所有项均未执行。错误回复可能没有逐项数组。控制回复中的转向值是待发选择，不能代替VCU反馈；回中的立即推送也可能先于控制回复到达。

### 查询

以下查询转向反馈。其他字段按同一格式替换名称和类型，可在数组中一次查询多个字段。

```json
{
  "version": "1.0", "id": "qt-instrument", "ts": 1700000000000,
  "msg_id": "query-001", "action": "request", "type": "properties",
  "data": {
    "type": "query",
    "data": [
      {"index": -1, "property_name": "mainScreen.steeringMode", "data_type": "int"}
    ]
  }
}
```

查询回复按每项的 `result` 判断成功，从 `value` 取值：

```json
{
  "version": "1.0", "id": "", "ts": 1700000000000,
  "msg_id": "query-001", "action": "response", "type": "properties",
  "data": {
    "type": "query",
    "data": [
      {"ts": 1700000000000, "index": -1, "property_name": "mainScreen.steeringMode", "data_type": "int", "result": 0, "value": 2}
    ]
  }
}
```

## 4. 联调和待确认项

目标设备工具命令：

```sh
./skes_qt_bridge_tester subscribe
./skes_qt_bridge_tester query mainScreen.steeringMode
./skes_qt_bridge_tester center_wheel
./skes_qt_bridge_tester set_steering_mode 1
./skes_qt_bridge_tester set_steering_mode 2
```

`subscribe` 在单独终端运行；其他字段查询时替换名称。联调核对方向左右映射、角度旋转与数字一致、回中1→0、模式按钮跟随反馈，以及单字段推送不清空其他状态。

待确认：方向位当前按 Byte0 Bit0～1实现，需求文字曾写Bit0～2，与两位编码不一致。
