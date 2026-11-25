# 叉车 UI 补充对接

> 源码基线：SKES `main_ui@abea969`，车型 `forklift`。

## 保养提示

确认命令、状态字段和验收项见 [RFID 刷卡历史与保养提示](RFID刷卡历史与保养提示.md)。

## IO 状态 Seq1.23：安全踏板开关

- **数据来源**：CAN1 `0x32C` 的 BYTE1 bit7。
- **数据引擎属性**：`safetyPedalSwitch`，类型 `int`；`0=关`，`1=开`。数据引擎已解析该位，并通过 Qt bridge 输出同名属性。
- **UI 对接**：`VehicleController` 接收 `safetyPedalSwitch` 属性后，QML 可读取 `vehicle.safetyPedalSwitch`，按 `0/1` 显示“关/开”。这是只读状态。
- **相关字段**：驻车开关 `brakeSwitch` 来源为 CAN0 `0x31A` BYTE1 bit5，与本项安全踏板信号分开处理。
- **当前源码**：`VehicleController.cpp` 已接收此字段，`Gadget_IoInput.qml` 已绑定 `vehicle.safetyPedalSwitch`。目标固件显示按联调结果确认。

## BMS 参数 Seq22：控制电压

- **字段约定**：`controlVoltage`，类型 `double`，单位 V，分辨率 0.1；显示时保留一位小数。含义为低压 24V 控制电源的实时实测电压。
- **数据来源**：仪表自身逻辑读取 MCU。
- **当前状态**：数据引擎从 MCU 状态接口读取 `mcu_pwd_volt`（mV），换算为 V 后输出 `controlVoltage`（double，0.1 V 分辨率）。
- **现有 UI 字段**：`VehicleController` 已接收 `controlVoltage`，`Gadget_BmsParam.qml` 已按一位小数显示控制电压。
- **数据行为**：MCU 查询失败时保留最后一次成功读数；现有 UI 没有新鲜度字段。
- **注意**：不要用 `voltage`（BMS 电池总电压）代替，也不要把额定值 `24.0` 当成实时实测值。

## 蜂窝网络：SIM 卡状态

- **数据引擎属性**：复用现有 `networkSignal`，不新增实时 JSON 字段或 UI 属性。Qt bridge/QML 继续读取 `vehicle.networkSignal`。
- **取值约定**：`0`～`4` 表示信号格数；`-1` 表示数据引擎从 modem 状态中明确读到 `sim_present=0`，即未插入 SIM 卡。`0` 是信号格数为零，不代表无卡；未知 SIM 状态不会单独映射为 `-1`。
- **UI 显示**：QML 按 `vehicle.networkSignal` 分支显示信号格；`-1` 显示无 SIM 状态，`0`～`4` 显示对应信号格。不要把 `-1` 当作普通信号格数处理。
- **资源检查**：当前 QML 的 `-1` 分支引用 `assets/cellular_no_sim.png`，但在当前 UI 源码中未找到该资源。UI 接入时需补上该图片，或改用已存在的资源，否则无 SIM 图标可能无法显示。
- **当前状态**：数据引擎已将明确的无 SIM 状态写入现有 `networkSignal`；UI 无需增加字段解析，但需确认 `-1` 分支使用的图标资源存在。

## 驱动设置与泵设置参数

地址、字段、单位、异步读写和回滚见[驱动与泵设置 PDO 对接](驱动与泵设置_PDO对接.md)。
