# 叉车驱动与泵设置 PDO 对接

> 源码基线：SKES `main_ui@abea969`，车型 `forklift`。接口名与地址核对自 `vehicles/forklift/vcu_pdo_manager.cc`，消息行为核对自 `vehicles/forklift/skes_qt_bridge.cc`。范围和默认值来自客户工作簿「参数设置」页的原始摘录，原件待补。

联调入口见[版本对应的 PDO 验证步骤](../../validation/叉车PDO参数读写测试用例.md)。

地址 16–18 的接口名以此源码基线为准。早期交接稿分别写作 `pumpSettings.tiltDownMaxOpeningCurrent`、`pumpSettings.sideShiftAttachmentMaxMotorSpeed`、`pumpSettings.attachmentForwardMaxMotorSpeed`。原工作簿的页面名称见表。


- **数据来源**：客户工作簿的「参数设置」页；地址 0 是示例，不是参数。驱动设置对应地址 1–14、页面序号 1–14；泵设置对应地址 15–70、页面序号 1–56。
- **字段对接**：下表 `property_name` 是 dataengine 接口字段，读请求、状态推送和 `cmd_control` 写请求均使用该字段。接口分组前缀 `driveSettings.`、`pumpSettings.` 保留；驱动字段后缀按工作簿独立「参数设置」页的当前参数含义命名。地址 21–25 的五个高度寻址字段沿用 `double` 米值接口，VCU/PDO 中仍以毫米 U32 保存；其余 65 个参数为整数原值。`liftMaxHeight`（地址 19）和两个缓冲距离（地址 29–30）仍为整数毫米。
- **UI 当前状态**：此源码基线的 `VehicleController.cpp` 定义了驱动 14 项与泵 56 项映射。驱动页为一页，泵设置实现四页及翻页。旧字段迁移表记录早期交接用名，实际页面行为按配套固件验收。
- **高度字段单位约定**：旧 UI 的 `heightAddr1~5` 属性是 `double` 米值，界面按毫米展示时乘 1000，编辑毫米值后除 1000 再下发。新字段 `heightAddress1Height~heightAddress5Height` 继续使用 `double` 米值；桥接层查询、状态推送和写入回显均把 VCU 原始毫米值除以 1000，写入时把米值乘以 1000 后转为 PDO U32 毫米。参数表的范围、最大位数和单位仍按参数页记录为毫米。
  - 五个寻址字段接口输入范围为 `0.001～14.000 m`，精度为 `0.001 m`；参数表的“5 位”指毫米整数的位数。显示单位为米时直接展示接口值；沿用现有毫米输入控件时保留显示乘 1000、提交除 1000 的换算。
- **旧字段迁移**：按此前 UI 对接记录，旧版 30 个 UI 字段中有 26 个需要切换到新接口名，4 个泵字段保留原名（`pumpSettings.liftMaxHeight`、`pumpSettings.weighCalibCmd`、`pumpSettings.weightSet`、`pumpSettings.pressureCalib`）。泵参数地址 31–70 是新增字段，见泵设置表。

  - `driveSettings.highSpeedMax` → `driveSettings.maxSpeed`
  - `driveSettings.highSpeedAccel` → `driveSettings.travelAccelStep`
  - `driveSettings.highSpeedDecel` → `driveSettings.travelDecelStep`
  - `driveSettings.stdSpeedMax` → `driveSettings.steeringTurnsSetting`
  - `driveSettings.stdSpeedAccel` → `driveSettings.acceleratorPedalMidpointSetting`
  - `driveSettings.stdSpeedDecel` → `driveSettings.acceleratorPedalMaxSetting`
  - `driveSettings.lowSpeedMax` → `driveSettings.acceleratorPedalMinSetting`
  - `driveSettings.lowSpeedAccel` → `driveSettings.forwardMoveBufferPosition`
  - `driveSettings.lowSpeedDecel` → `driveSettings.forwardMoveStopPosition`
  - `driveSettings.steerPotLeft` → `driveSettings.rearMoveBufferPosition`
  - `driveSettings.steerPotMid` → `driveSettings.rearMoveStopPosition`
  - `driveSettings.steerPotRight` → `driveSettings.brakePedalMidpointSetting`
  - `driveSettings.loadWheelBrakeEn` → `driveSettings.brakePedalMaxSetting`
  - `driveSettings.loadWheelBrakePct` → `driveSettings.brakePedalMinSetting`
  - `pumpSettings.liftMaxSpeed` → `pumpSettings.liftMaxMotorSpeed`
  - `pumpSettings.tiltMaxSpeed` → `pumpSettings.lowerMaxOpeningCurrent`
  - `pumpSettings.sideMaxSpeed` → `pumpSettings.attachmentMaxMotorSpeed`
  - `pumpSettings.attachMaxSpeed` → `pumpSettings.forwardMaxMotorSpeed`
  - `pumpSettings.forkLevelAngle` → `pumpSettings.forkOneTouchLevelAngle`
  - `pumpSettings.heightAddr1` → `pumpSettings.heightAddress1Height`
  - `pumpSettings.heightAddr2` → `pumpSettings.heightAddress2Height`
  - `pumpSettings.heightAddr3` → `pumpSettings.heightAddress3Height`
  - `pumpSettings.heightAddr4` → `pumpSettings.heightAddress4Height`
  - `pumpSettings.heightAddr5` → `pumpSettings.heightAddress5Height`
  - `pumpSettings.liftBufHeight` → `pumpSettings.raiseBufferDistance`
  - `pumpSettings.dropBufHeight` → `pumpSettings.lowerBufferDistance`
- **表格约定**：范围、最大位数、单位、默认值和说明均按独立「参数设置」页逐项记录；`—` 表示该页未提供，不应据此推定输入范围或默认值。旧需求清单中的显示文案不作为接口字段别名。
- **查询与写入**：UI 使用 `properties` 消息；`data.type` 为 `query` 时读取，`data.type` 为 `cmd_control` 时写入。查询请求可把本页字段逐项放入同一数组；PDO 写入每条请求只能包含一个参数。下面是现有 UI helper 的调用方式：

  ```cpp
  // 查询：整页时按表把本页所有 property_name 逐项 append 到 query_data。
  // handle为已初始化的UI连接；每个请求必须生成独立msg_id。
  const int64_t ts = skes_get_clock_time();
  char *query_uuid = NULL;
  skes_gen_uuid(&query_uuid);
  cJSON *query_data = NULL;
  sep_main_ui_append_property(&query_data, ts, -1,
                              "driveSettings.maxSpeed", "int32", NULL);
  sep_main_ui_send_request_json(handle, query_uuid, "query", query_data, ts);
  free(query_uuid);
  cJSON_Delete(query_data);

  // 普通 PDO 参数写入整数原值；高度字段接口值是 double 米值。
  char *write_uuid = NULL;
  skes_gen_uuid(&write_uuid);
  const int value = 2600;
  cJSON *write_data = NULL;
  sep_main_ui_append_property(&write_data, ts, -1,
                              "pumpSettings.liftMaxMotorSpeed", "int32",
                              cJSON_CreateNumber(value));
  sep_main_ui_send_request_json(handle, write_uuid, "cmd_control", write_data, ts);
  free(write_uuid);
  cJSON_Delete(write_data);

  // 高度示例：UI 接口单位为 m；VCU/PDO 端由 dataengine 换算为 mm。
  // 本例与普通参数写入是独立示例；实际UI应等待上一写请求完成再提交下一项。
  char *height_uuid = NULL;
  skes_gen_uuid(&height_uuid);
  cJSON *height_data = NULL;
  sep_main_ui_append_property(&height_data, ts, -1,
                              "pumpSettings.heightAddress1Height", "double",
                              cJSON_CreateNumber(1.234));
  sep_main_ui_send_request_json(handle, height_uuid, "cmd_control", height_data, ts);
  free(height_uuid);
  cJSON_Delete(height_data);
  ```

  - 查询响应项示例：普通参数 `{"property_name":"driveSettings.maxSpeed","data_type":"int","value":14,"result":0}`；高度参数 `{"property_name":"pumpSettings.heightAddress1Height","data_type":"double","value":1.234,"result":0}`。查询先返回缓存值，同时触发对应分区的 VCU 后台重读；后续状态推送再刷新页面。
  - UI 应按下表执行范围和最大位数校验。dataengine 对普通参数检查非负整数 U32；高度值按米接收，要求换算后是可表示的整毫米 U32。dataengine 不校验参数页的范围或最大位数。
  - 协议 `data_type="int"` 的PDO原值范围为 `0～4294967295`。如果UI需要支持完整U32，应使用无符号类型保存，并从cJSON的 `valuedouble` 校验后转换，不能依赖有符号 `valueint` 保存超过 `2147483647` 的值；最终输入仍以参数页范围为准。原表未提供范围的地址27、28沿用既有功能，不据U32上限推定其工程量范围。

### 刷新、写入结果与回滚

- 查询先返回缓存，再触发对应分区的整组后台读；忙时跳过新一轮读取。当前未启用上电批量读。无应答时每项最多约 200ms，驱动 14 项约 2.8s、泵 56 项约 11.2s；页面应持续接收状态推送，不要把首次查询响应当作已完成整页VCU重读。交互写入优先于待执行的后台读，当前正在执行的操作完成后才会切到写入。
- 缓存模板中的 0 是初始占位值，表中的默认值仅为客户资料，不会自动下发；后台读超时会保留旧缓存，目前没有逐项有效性标记。UI 不应在页面打开时自动提交初始值或默认值。
- 写入由 `msg_id` 关联异步响应；一个请求只写一个PDO参数，UI等待该请求完成后再提交下一项。查询响应值键是 `value`；写入响应和状态推送使用 `data`。
- 写入响应示例（顶层省略公共版本与时间字段）：

  ```json
  {"action":"response","type":"properties","msg_id":"对应写请求的ID","data":{"type":"cmd_control","result":0,"message":"OK","data":[{"property_name":"pumpSettings.heightAddress1Height","result":0,"data_type":"double","data":1.234}]}}
  ```

- `result=0` 表示写入成功。正常路径返回VCU读回值；现有状态机在写ACK成功、后续读回最终超时时，会以本次下发值更新缓存并返回成功，因此此结果不保证已收到实际读回。UI继续以之后的状态推送刷新数值。
- `result=-6` 表示VCU写失败或写ACK超时；响应项携带旧值，随后还会推送 `data.type="param_rollback"` 的旧值，UI按字段恢复。五个寻址字段的旧值同样是 `double` 米值。
- `result=-3` 为非法数据或不可写，`-5` 为未知PDO字段；错误项可能不带旧值，UI不能把缺少的 `data` 当成0来回滚。查询单项 `result=-7` 表示缓存字段不存在。

### 驱动设置（地址 1–14）

| 地址 | 序号 | `property_name` | 参数设置页名称 | 数据范围 | 最大位数 | 单位 | 默认值 | 参数页说明 | 备注 |
|---:|---:|---|---|---:|---:|---|---:|---|---|
| 1 | 1 | `driveSettings.maxSpeed` | 最大车速(1~最大速) | 1~15 | 2 | KM/H | 14 | 单位KM/H;默认初始14KM/H | — |
| 2 | 2 | `driveSettings.travelAccelStep` | 行走加速步长 | 10-300 | 3 | RPM | 5 | 10表示一个周期加10RPM或减少10RPM;默认初始5 | 范围下限10与说明默认值5冲突，待确认 |
| 3 | 3 | `driveSettings.travelDecelStep` | 行走减速步长 | 10-300 | 3 | RPM | 5 | 10表示一个周期加10RPM或减少10RPM;默认初始5 | 范围下限10与说明默认值5冲突，待确认 |
| 4 | 4 | `driveSettings.steeringTurnsSetting` | 转向圈数设置 | 20~60 | 2 | — | 20 | 20表示2圈对应90度；默认初始20 | — |
| 5 | 5 | `driveSettings.acceleratorPedalMidpointSetting` | 加速踏板中位设定 | 10-300 | 4 | — | 50 | 10表示10/20=0.5V；默认50 | — |
| 6 | 6 | `driveSettings.acceleratorPedalMaxSetting` | 加速踏板最大值设定 | 10-300 | 4 | — | 90 | 10表示10/20=0.5V；默认90 | — |
| 7 | 7 | `driveSettings.acceleratorPedalMinSetting` | 加速踏板最小值设定 | 10-300 | 4 | — | 10 | 10表示10/20=0.5V；默认10 | — |
| 8 | 8 | `driveSettings.forwardMoveBufferPosition` | 前移缓冲位 | 10-600 | 3 | mm | 450 | 100表示距离电池面100mm；默认450 | — |
| 9 | 9 | `driveSettings.forwardMoveStopPosition` | 前移停止位 | 10-600 | 3 | mm | 530 | 100表示距离电池面100mm；默认530 | — |
| 10 | 10 | `driveSettings.rearMoveBufferPosition` | 后移缓冲位 | 10-600 | 3 | mm | 100 | 100表示距离电池面100mm；默认100 | — |
| 11 | 11 | `driveSettings.rearMoveStopPosition` | 后移停止位 | 10-600 | 3 | mm | 10 | 100表示距离电池面100mm；默认10 | — |
| 12 | 12 | `driveSettings.brakePedalMidpointSetting` | 刹车踏板中位设定 | 10-1000 | 4 | — | 50 | 10表示10/20=0.5V；默认50 | — |
| 13 | 13 | `driveSettings.brakePedalMaxSetting` | 刹车踏板最大值设定 | 10-1000 | 4 | — | 90 | 10表示10/20=0.5V；默认90 | — |
| 14 | 14 | `driveSettings.brakePedalMinSetting` | 刹车踏板最小值设定 | 10-1000 | 4 | — | 10 | 10表示10/20=0.5V；默认10 | — |

### 泵设置（地址 15–70）

| 地址 | 序号 | `property_name` | 参数页名称 | 数据范围 | 最大位数 | 单位 | 默认值 | 参数页说明 | 备注 |
|---:|---:|---|---|---:|---:|---|---:|---|---|
| 15 | 1 | `pumpSettings.liftMaxMotorSpeed` | 起升最大电机速度 | 100~5000 | 4 | RPM | 2600 | 单位RPM,默认2600 | — |
| 16 | 2 | `pumpSettings.lowerMaxOpeningCurrent` | 倾斜下降最大开口电流 | 100~1500 | 4 | ma | 600 | 单位ma,默认600 | — |
| 17 | 3 | `pumpSettings.attachmentMaxMotorSpeed` | 侧移属具最大电机速度 | 100~5000 | 4 | RPM | 350 | 单位RPM,默认350 | — |
| 18 | 4 | `pumpSettings.forwardMaxMotorSpeed` | 属具前移最大电机速度 | 100~5000 | 4 | RPM | 450 | 单位RPM,默认450 | — |
| 19 | 5 | `pumpSettings.liftMaxHeight` | 起升最大高度设置 | 4500~14000 | 5 | mm | 14000 | 单位mm,默认14000 | — |
| 20 | 6 | `pumpSettings.forkOneTouchLevelAngle` | 货叉一键调平角度设置 | 0~50 | 2 | ° | 0 | 单位°，默认0 | — |
| 21 | 7 | `pumpSettings.heightAddress1Height` | 高度寻址1高度设置 | 1~14000 | 5 | mm | 1000 | 单位mm,默认1000 | — |
| 22 | 8 | `pumpSettings.heightAddress2Height` | 高度寻址2高度设置 | 1~14000 | 5 | mm | 2000 | 单位mm,默认2000 | — |
| 23 | 9 | `pumpSettings.heightAddress3Height` | 高度寻址3高度设置 | 1~14000 | 5 | mm | 3000 | 单位mm,默认3000 | — |
| 24 | 10 | `pumpSettings.heightAddress4Height` | 高度寻址4高度设置 | 1~14000 | 5 | mm | 4000 | 单位mm,默认4000 | — |
| 25 | 11 | `pumpSettings.heightAddress5Height` | 高度寻址5高度设置 | 1~14000 | 5 | mm | 5000 | 单位mm,默认5000 | — |
| 26 | 12 | `pumpSettings.weighCalibCmd` | 称重标定发送按钮 | 0/1 | — | — | — | — | 客户确认沿用既有功能和接口字段名 |
| 27 | 13 | `pumpSettings.weightSet` | 重量值设置 | — | — | — | — | — | 客户确认沿用既有功能和接口字段名；原表未提供范围和单位 |
| 28 | 14 | `pumpSettings.pressureCalib` | 压力值标定 | — | — | — | — | — | 客户确认沿用既有功能和接口字段名；原表未提供范围和单位 |
| 29 | 15 | `pumpSettings.raiseBufferDistance` | 上升缓冲距离设置 | 100~1000 | 4 | mm | 500 | 单位mm，默认500 | — |
| 30 | 16 | `pumpSettings.lowerBufferDistance` | 下升缓冲距离设置 | 100~1000 | 4 | mm | 500 | 单位mm，默认500 | 参数页原文“下升”疑似笔误；字段暂按下行缓冲含义命名，需客户确认 |
| 31 | 17 | `pumpSettings.liftMaxOpeningCurrent` | 起升最大开口电流 | 0~2000 | 4 | ma | 850 | 单位ma，默认850 | — |
| 32 | 18 | `pumpSettings.forwardMaxOpeningCurrent` | 前移最大开口电流 | 0~2000 | 4 | ma | 850 | 单位ma，默认850 | — |
| 33 | 19 | `pumpSettings.liftAccelStage1Step` | 起升加速1段步长 | 0~2000 | 4 | ma | 10 | 单位ma，默认10 | — |
| 34 | 20 | `pumpSettings.liftAccelStage1StopCurrent` | 起升加速1段停止电流 | 0~2000 | 4 | ma | 450 | 单位ma，默认450 | — |
| 35 | 21 | `pumpSettings.liftAccelStage2Step` | 起升加速2段步长 | 0~2000 | 4 | ma | 5 | 单位ma，默认5 | — |
| 36 | 22 | `pumpSettings.liftDecelStage1Step` | 起升减速1段步长 | 0~2000 | 4 | ma | 10 | 单位ma，默认10 | — |
| 37 | 23 | `pumpSettings.liftDecelStage1StopCurrent` | 起升减速1段停止电流 | 0~2000 | 4 | ma | 450 | 单位ma，默认450 | — |
| 38 | 24 | `pumpSettings.liftDecelStage2Step` | 起升减速2段步长 | 0~2000 | 4 | ma | 5 | 单位ma，默认5 | — |
| 39 | 25 | `pumpSettings.lowerAccelStage1Step` | 下降加速1段步长 | 0~2000 | 4 | ma | 10 | 单位ma，默认10 | — |
| 40 | 26 | `pumpSettings.lowerAccelStage1StopCurrent` | 下降加速1段停止电流 | 0~2000 | 4 | ma | 450 | 单位ma，默认450 | — |
| 41 | 27 | `pumpSettings.lowerAccelStage2Step` | 下降加速2段步长 | 0~2000 | 4 | ma | 5 | 单位ma，默认5 | — |
| 42 | 28 | `pumpSettings.lowerDecelStage1Step` | 下降减速1段步长 | 0~2000 | 4 | ma | 10 | 单位ma，默认10 | — |
| 43 | 29 | `pumpSettings.lowerDecelStage1StopCurrent` | 下降减速1段停止电流 | 0~2000 | 4 | ma | 450 | 单位ma，默认450 | — |
| 44 | 30 | `pumpSettings.lowerDecelStage2Step` | 下降减速2段步长 | 0~2000 | 4 | ma | 5 | 单位ma，默认5 | — |
| 45 | 31 | `pumpSettings.rearMoveMaxOpeningCurrent` | 后移最大开口电流 | 0~2000 | 4 | ma | 550 | 单位ma，默认550 | — |
| 46 | 32 | `pumpSettings.forwardMoveAccelStage1Step` | 前移加速1段步长 | 0~2000 | 4 | ma | 10 | 单位ma，默认10 | — |
| 47 | 33 | `pumpSettings.forwardMoveAccelStage1StopCurrent` | 前移加速1段停止电流 | 0~2000 | 4 | ma | 550 | 单位ma，默认550 | — |
| 48 | 34 | `pumpSettings.forwardMoveAccelStage2Step` | 前移加速2段步长 | 0~2000 | 4 | ma | 5 | 单位ma，默认5 | — |
| 49 | 35 | `pumpSettings.forwardMoveDecelStage1Step` | 前移减速1段步长 | 0~2000 | 4 | ma | 10 | 单位ma，默认10 | — |
| 50 | 36 | `pumpSettings.forwardMoveDecelStage1StopCurrent` | 前移减速1段停止电流 | 0~2000 | 4 | ma | 550 | 单位ma，默认550 | — |
| 51 | 37 | `pumpSettings.forwardMoveDecelStage2Step` | 前移减速2段步长 | 0~2000 | 4 | ma | 5 | 单位ma，默认5 | — |
| 52 | 38 | `pumpSettings.rearMoveAccelStage1Step` | 后移加速1段步长 | 0~2000 | 4 | ma | 10 | 单位ma，默认10 | — |
| 53 | 39 | `pumpSettings.rearMoveAccelStage1StopCurrent` | 后移加速1段停止电流 | 0~2000 | 4 | ma | 550 | 单位ma，默认550 | — |
| 54 | 40 | `pumpSettings.rearMoveAccelStage2Step` | 后移加速2段步长 | 0~2000 | 4 | ma | 5 | 单位ma，默认5 | — |
| 55 | 41 | `pumpSettings.rearMoveDecelStage1Step` | 后移减速1段步长 | 0~2000 | 4 | ma | 10 | 单位ma，默认10 | — |
| 56 | 42 | `pumpSettings.rearMoveDecelStage1StopCurrent` | 后移减速1段停止电流 | 0~2000 | 4 | ma | 550 | 单位ma，默认550 | — |
| 57 | 43 | `pumpSettings.rearMoveDecelStage2Step` | 后移减速2段步长 | 0~2000 | 4 | ma | 5 | 单位ma，默认5 | — |
| 58 | 44 | `pumpSettings.steeringWheelDampingCurrent` | 方向盘阻尼电流 | 0~1000 | 4 | ma | 0 | 单位ma，默认0 | — |
| 59 | 45 | `pumpSettings.oneTouchLiftSpeed` | 一键起升速度 | 0~2000 | 4 | — | 0 | 默认0 | — |
| 60 | 46 | `pumpSettings.vehicleNumber` | 车号序列 | 0~9999 | 4 | — | 0 | 默认0 | 接口名按“车号”命名，避免 `SerialNumber` 被理解为车辆序列号 |
| 61 | 47 | `pumpSettings.reservedParam3` | 预留参数3 | 0~2000 | 4 | — | 0 | 默认0 | — |
| 62 | 48 | `pumpSettings.reservedParam4` | 预留参数4 | 0~2000 | 4 | — | 0 | 默认0 | — |
| 63 | 49 | `pumpSettings.reservedParam5` | 预留参数5 | 0~2000 | 4 | — | 0 | 默认0 | — |
| 64 | 50 | `pumpSettings.reservedParam6` | 预留参数6 | 0~2000 | 4 | — | 0 | 默认0 | — |
| 65 | 51 | `pumpSettings.reservedParam7` | 预留参数7 | 0~2000 | 4 | — | 0 | 默认0 | — |
| 66 | 52 | `pumpSettings.reservedParam8` | 预留参数8 | 0~2000 | 4 | — | 0 | 默认0 | — |
| 67 | 53 | `pumpSettings.reservedParam9` | 预留参数9 | 0~2000 | 4 | — | 0 | 默认0 | — |
| 68 | 54 | `pumpSettings.reservedParam10` | 预留参数10 | 0~2000 | 4 | — | 0 | 默认0 | — |
| 69 | 55 | `pumpSettings.reservedParam11` | 预留参数11 | 0~2000 | 4 | — | 0 | 默认0 | — |
| 70 | 56 | `pumpSettings.reservedParam12` | 预留参数12 | 0~2000 | 4 | — | 0 | 默认0 | — |
