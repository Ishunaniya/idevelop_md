# car_fei_3d 源码全链路分析：绝缘斗臂车监控与作业统计

> 源码：`/home/tronlong/lyp/code/car_fei_3d`；分支：`origin/feature/jueyuan-doubi-che`；提交：`43d56cb63a57d7643efbd706e79969c3bbe2b1a6`；提交时间：`2026-10-26 09:59:18 +0800`。分析日期：2026-10-31。使用本地远程跟踪引用固定版本，未 fetch。源码工作树未切换，正文以 `git show 43d56cb63a57d7643efbd706e79969c3bbe2b1a6:路径` 的内容为准。所有行号对应该提交。

## 文档目录

1. [一、项目概述](#一项目概述)
2. [二、源码目录总览](#二源码目录总览)
3. [三、核心架构设计](#三核心架构设计)
4. [四、核心模块深度分析](#四核心模块深度分析)
5. [五、关键数据流与状态机](#五关键数据流与状态机)
6. [六、运行参数、配置与构建](#六运行参数配置与构建)
7. [七、源码可确认的限制与风险](#七源码可确认的限制与风险)
8. [八、设备故障排查](#八设备故障排查)
9. [九、术语、分支对照与核验范围](#九术语分支对照与核验范围)

附录提供主要函数入口、实时字段赋值和 CAN／Modbus 配置清单。建议先读一至四节，再按问题读五至八节。

## 一、项目概述

本分支面向绝缘斗臂车，保留车辆、终端、环境和视频界面，增加动作／支腿状态、车身水平、载荷、风速风向、根窗口作业统计与 ONVIF 云台。实时状态由后台线程订阅 50001 并投递给主线程解析；统计、持久化和页面导航均有本分支专门实现。

程序包含告警、车辆、主页、终端、设置五类入口。本文按当前源码说明实际调用、未启用路径和待实机验证的行为。

## 二、源码目录总览

### 2.1 代码组织与运行边界

```text
car_fei_3d/
├── car_fei.pro                  主 qmake 工程
├── main.cpp / main.qml          C++ 初始化／QML 窗口与导航
├── VehicleData.cpp/.h           实时 JSON 解析与属性桥接
├── HmiWorkStatsEcho.cpp/.h      统计快照、单调时钟与双文件写入
├── PtzBridge.cpp/.h             QML 云台接口
├── OnvifPtzController.cpp/.h     SOAP／HTTP 云台实现
├── CppNanoMsg.cpp/.h            QML 可调用的 nanomsg PUB/SUB 包装
├── GPSReceiver.cpp/.h           本机串口 GPGGA 接收
├── RecordVehicle / TerminalData 车辆档案／终端档案
├── SystemInfo / FileReader      系统指标／文件访问
├── AlarmDatabaseHandler         C++ 到 QML 的告警信号桥
├── VideoUrl / CameraHkController 视频地址／海康 SDK 控制代码
├── HMI/                         五类业务页面、控件与数据库 JS
├── CAR/                         车辆与烟火粒子效果
├── data/                        设备档案、状态种子、视频配置
├── can_config.json              CAN 信号配置数据
├── modbus_config.json           Modbus 配置数据
├── qml.qrc                      内嵌资源清单
├── images/ image/ fonts/ sounds/ 展示资源
├── Databases/                   已跟踪的 LocalStorage 数据文件
├── HCNetSDKCom/ 与 *.so         第三方预编译库及 SDK 组件
└── qml_gstreamer.pro / playercontroller.* 另一套播放器工程遗留
```

上图按职责归类；类名项表示同名 `.cpp/.h`。本分支的新增文件、主页入口及备用文件在第四节单独展开。仓库中的 `car_fei` 可执行文件、`.qmake.stash`、数据库和第三方库属于版本内工件，不能据其存在认定当前源码已成功编译，或设备正在运行该版本。

### 2.2 文件职责与修改联动

| 文件／目录 | 输入与输出 | 修改时需要联查 |
| --- | --- | --- |
| `main.cpp`、`main.qml` | 初始化 C++ 对象、注册 QML 类型、加载窗口和页面 | 上下文属性名、页面 URL、离线存储目录 |
| `VehicleData.cpp/.h` | JSON → 成员字段 → `Q_PROPERTY` → `dataUpdated` | 发布者字段名、类型、比例和页面使用方式 |
| `CppNanoMsg.cpp/.h` | nanomsg 消息 → 跨线程 Qt 信号 → QML JS | 页面创建销毁、订阅地址、消息格式 |
| `RecordVehicle.*` | `vehicleInfo` 对象 → 名称、车牌、底盘号、启用日期、车型 | `data/vehicleRecord.json`、车辆页 |
| `TerminalData.*` | 终端 JSON → 名称、型号、程序版本、出厂日期、设备编号 | 终端页的独立 `TerminalData` 实例 |
| `SystemInfo.*`、`FileReader.*` | 外部命令输出／文件 → 文本属性 | 主线程阻塞、命令可用性、路径权限 |
| `GPSReceiver.*` | `/dev/ttyS9` 的 GPGGA → `globalGPSData` | 实际页面 GPS 数据来源、NMEA 格式 |
| `AlarmDatabaseHandler.*` | C++ 信号 → `main.qml` → 数据库 JS | 告警触发入口、类型、时间戳 |
| `HMI/AlarmDatabase.js` | SQLite 告警增删查、最新十条 | 告警页／车辆页、同秒去重和类型筛选 |
| `HMI/maintenanceDatabase.js` | SQLite 维保 CRUD | 设置页／车辆页的录入和初始化 |
| `HMI/AlarmThresholdManager.js` | 阈值持久化 | 是否有实际检测消费者 |
| `HMI/NetworkIPManager.js` | 网口地址文本持久化 | 本机 `ip addr show` 结果、系统网络服务 |
| `HMI/FontSettings.qml` | 字号读取与保存 | 各页是否使用统一设置或固定字号 |
| `HMI/Meter.qml`、`SpeedMeter.qml` | 数值 → 仪表 | 上下限、单位、无效值与页面归一化 |
| `HMI/Dashboard.qml`、`EnvDisplay.qml` | 时间、环境和状态展示 | 全局模型、字体和页面布局 |
| `HMI/NavButton.qml`、`DatePicker.qml`、`ThresholdControl.qml` | 导航、日期、阈值交互 | 调用页和数据持久化接口 |
| `CAR/CarWithSmoke.qml` | 车图与粒子动画 | 展示条件不能替代实际火警检测 |

## 三、核心架构设计

### 3.1 系统边界

`vehicleDataEngine` 是注释中标明的外部状态生产者，实现不在本仓库。CAN／Modbus JSON 是配置资料，本主工程没有对应总线采集器的启动入口。`can_config.json` 的字段定义和界面解析键名也可能不同，必须连同外部生产者核对。

```mermaid
flowchart LR
    External["进程外车辆数据服务"] --> Model["VehicleData：后台 SUB 50001"]
    Seed["/tmp/realtime_status.json 启动种子"] --> Model
    Model --> Properties["Q_PROPERTY / dataUpdated"]
    Properties --> Pages["QML 主页、车辆页、终端页"]
    Other["其他本机 nanomsg 发布者"] --> Bridge["CppNanoMsg / QML 消息处理"]
    Bridge --> Pages
    Archives["data/ 车辆档案与终端档案"] --> Pages
    Cameras["网络摄像头 RTSP"] --> Media["QML MediaPlayer / VideoOutput"]
    Media --> Pages
    Pages --> LocalDB["QtQuick.LocalStorage / SQLite"]
    OS["Linux 命令、串口、文件"] --> Pages
```

图中两套消息接收实现需要分别追踪：`VehicleData` 的数据通道与 QML 实例化的 `CppNanoMsg` 是不同对象，既不共享接收线程，也不自动共享数据新鲜度或错误状态。

### 3.2 启动执行链

1. `main()` 设置虚拟键盘环境，创建 `QGuiApplication`，启用 QML 本地文件读取，并执行背光亮度写入。该写入由 `system()` 完成，未根据其返回值阻断启动。依据：`main.cpp:200`。
2. 构造并启动 `PingThread`；它在构造时读取相对路径 `data/sources.json`，随后后台循环 ping 摄像头 IP。此时视频配置尚未由 `VideoUrl` 加载。
3. 配置 OpenGL ES 3.2 格式、加载字体、构造串口 GPS 对象，读取车辆档案、终端档案和视频源。字体成功与否、显示驱动支持情况需要设备验证。
4. 注册 `Terminal 1.0`、`NanoMsg 1.0` 类型，创建 QML engine 和告警桥，缺少 `/tmp/realtime_status.json` 时尝试从固定备份路径复制；构造 `VehicleData` 并调用 `loadJson()` 读启动值。
5. 设置 `vehicleData`、`RecordVehicleData`、`systemInfo`、`fileReader`、`videoUrl` 等上下文属性，注册 `AppController`。
6. `engine.setOfflineStoragePath("./")`，随后实际加载 `QUrl::fromLocalFile("main.qml")`；并非直接加载资源里的 `qrc:/main.qml`。加载后通过信号初始化告警库，进入 `app.exec()`。本分支额外的初始化见第四节。依据：`main.cpp:394`。

`main.cpp` 未在 `engine.load()` 后检查 `rootObjects().isEmpty()` 或设置加载失败退出逻辑，因此进入事件循环不能证明根窗口创建成功。相对路径以进程工作目录解释，固定 `/root/car_fei_3d` 路径以目标机部署目录解释；二者需要同时满足。

### 3.3 执行位置与生命周期

| 执行位置 | 工作 | 对界面的影响 |
| --- | --- | --- |
| Qt 主线程 | 初始化、JSON 解析、QML、LocalStorage、系统信息与文件读取 | 同步 I/O 直接延迟事件处理和刷新 |
| `PingThread::run()` | 初次 ping；循环探测，轮末休眠 2 秒 | 可向自身发送 SIGKILL，见风险章节 |
| 每个 `CppNanoMsg` 的 `QThread::create` 线程 | 阻塞 `nn_recv()`，发出 `messageReceived` | 页面切换可不断创建／销毁接收对象 |
| `GPSReceiver` 事件回调 | 串口 `readyRead`，每秒检查一次超时 | 无完整 NMEA 流缓冲，数据需核验 |
| `VehicleData` 后台 std::thread | 阻塞读取 50001，再 queued 投递 | 接收离开主线程，解析仍在主线程 |

`CppNanoMsg` 构造时同时创建 PUB、SUB socket；`startPublisher()` 使用 `nn_bind()`，`startSubscriber()` 使用 `nn_connect()` 并订阅所有主题。`publishMessage()` 的成功只说明本地 `nn_send()` 返回非负；实现没有应用层回执。当前活动页面主要调用订阅接口，不能因存在发布函数就认定界面控制已经下发给车辆。依据：`CppNanoMsg.cpp:21`、`CppNanoMsg.cpp:54`。

## 四、核心模块深度分析

### 4.1 实时模型的公共解析规则

`parseJson()` 先校验 JSON 可解析且根为对象，再递归扁平化对象。每个叶子同时保存完整路径和短键名，例如 `sensorValues.noiseValue` 与 `noiseValue`。数组不按对象规则进一步展开。依据：`VehicleData.cpp:252`。

此机制允许完整快照和局部更新共用解析器，但也产生三个边界：不同对象的同名短键会互相覆盖；缺少的字段保留旧值；合法 JSON 对象即便未包含任何有效业务字段，仍可返回成功并发出 `dataUpdated`。因此“解析成功”“信号触发”和“数据新鲜且完整”是三件事。

数值转换分多种路径：普通 `assignDouble`／`assignInt` 使用 `QJsonValue::toDouble()`／`toInt()`；`assignNumeric`、`assignDoubleNumeric` 额外兼容数值字符串。普通路径读取字符串数值时不能得到预期数值。尤其 `networkCard1DataUsage`、`networkCard2DataUsage` 先 `toDouble()` 再 `QString::number()`，而示例 JSON 使用字符串；现场流量显示为 0 时应先核对类型。

底盘 CAN 转速的独立属性是 `EngineRPM`，它不等价于 `chassisEngineRPM`；后者通过 `modbus_rpm` 赋值。底盘机油压力、冷却液读取 `can_oilPressure`／`can_coolantTemperature`，机组指标读取 Modbus 字段，具体兼容别名和覆盖顺序见本分支说明及附录字段表。

燃油显示：模型原样保存 fuelLevel，活动页面直接四舍五入并追加 L，没有比例／容量换算；若生产者提供 0～1 比例，显示会偏离百分数或升数。油量条高度固定为 parent.height，按油量缩放的代码已注释，因此条形图不反映实际余量。依据：`HMI/MainPage.qml:943`、`HMI/MainPage.qml:987`。

### 4.2 本分支实时接收与主页业务

#### 4.2.1 50001 后台订阅与 Qt 主线程更新

`VehicleData` 构造时启动网络 IP 的 3 秒定时器、清零 `WorkInfo`、将大气压设为字符串 0，再运行 `startStatusSubscribe()`。后台 `std::thread` 创建 SUB，连接 `tcp://127.0.0.1:50001` 并订阅全部消息，阻塞 `nn_recv()`。每条有效长度消息复制后释放 nanomsg 缓冲，通过 `QMetaObject::invokeMethod(..., Qt::QueuedConnection)` 把解析交给 Qt 主线程，`parseJson()` 内发一次 `dataUpdated`。依据：`VehicleData.cpp:532`。

这使阻塞接收离开 UI 线程，但 JSON 解析和 QML 更新仍在 UI 线程，消息过密时没有合并最新帧／背压策略。线程最终 `detach()`，无退出标志、join 或对象生命周期保护。socket 建立／订阅失败会直接返回；接收 `bytes<=0` 时休眠 100 毫秒继续使用原 socket，没有显式重建链路。当前 `updateData()` 只更新网络 IP，不定时重读文件，也不发额外 dataUpdated。

此分支没有对全部基础数据结构做统一 `{}` 初始化；工作统计和动作字段有各自默认值，但不能推定所有 double／int 成员均为零。启动种子读取成功且完整仍很重要。

#### 4.2.2 绝缘斗臂车字段和显示语义

新增风速／风向、车身水平 X/Y、工作斗载荷、作业次数与时长，以及急停、支腿垂直／水平到位、权限、超载、起升状态等 Q_PROPERTY。风速风向优先 `sensorValues.*` 完整路径，水平优先 `vehicleStatus.*`，部分报警优先 `vehicleAlarmStatus.*`，再回退短键，减少同名短字段覆盖。依据：`VehicleData.cpp:343`。

`can_oilPressure` 在模型内会覆盖主界面机油压力（此前先读 Modbus），这与电源车默认主要用 Modbus 机组油压不同。`EngineRPM` 来自 CAN，`chassisEngineRPM` 仍读取 `modbus_rpm`。风速／载荷／水平的范围和单位以外部生产者协议为准，不能仅根据字段名假定有效性。

终端页的极性：`emergencyStopActive===0` 显示急停按下，1 显示释放；`insulatedBucketArmIsLifting===0` 表示起升，默认 1 避免未收帧先计时。支腿虚腿报警显示采用 UI 计算：起升且任一个垂直到位为 0；它不是直接展示模型 `outriggerVirtualLegAlarm` 的原始值。水平到位和垂直到位字段不能混淆。依据：`HMI/DevicePage.qml:29`。

终端页 5555 通道仍订阅，但只日志记录 GPS，不再直接改 Text；显示统一绑定 `vehicleData` 的 GPS 属性，避免破坏属性绑定。终端页固定字号 20，车辆页固定 24，不随通用字号设置一致变化。

#### 4.2.3 页面导航与视频优化

根窗口默认 `HMI/MainPage.qml`，MainPage2 是另一份保留页面，没有被当前根窗口导航引用。主页只保留一路“车前”视频。`VideoUrl` 支持显式 `previewUrl`；若缺失，自动把 `subtype=0` 替换成 `subtype=1` 作为预览，放大仍可用主 URL。摄像头是否支持这一参数需实际确认。依据：`VideoUrl.cpp:22`。

导航从主页到子页使用 push，子页之间 replace 栈顶，回主页 pop，保留底层 MainPage。切页调用 `onPageDeactivated/onPageActivated`，通过 `pageActive` 限制部分高频刷新；这并不停止全局 VehicleData 和根窗口统计。车辆页 Component 在启动时预热，告警库查询延迟 300 毫秒，维保查询延迟 2000 毫秒；延迟调用仍在主线程执行。依据：`main.qml:400`、`HMI/CarPage.qml:68`。

小窗播放器增加加载状态、错误回调和 15 秒 UI 加载提示兜底；该兜底清除 loading 提示不能证明视频已成功解码。页面销毁会释放登记的播放器，但页面隐藏时是否继续解码，应按具体组件的 stop 和可见性条件实测。

主页用单次 500ms 的 workStatsSyncDefer 同步根窗口统计，每次 dataUpdated 都 restart()。这是等待更新间隙的行为；若消息连续以小于 500ms 的间隔到达，同步会持续推迟，根窗口计数与落盘已更新而主页显示仍可能滞后。回主页的 onPageActivated() 只设置 pageActive=true，未立即调用统计同步。依据：`HMI/MainPage.qml:503`。

#### 4.2.4 作业统计：状态转换才是次数来源

统计放在根 `ApplicationWindow`，持续监听 `vehicleData.dataUpdated`，独立于当前显示页面。`hmiTickLiftWorkStats()` 把原始起升值 0 视为 true，记录起升起点；从起升 true 变为 false 时次数加 1，把这段时长加到累计。虽然变量名叫 `hmiWorkCountEdges`，当前实际语义是已结算作业次数，不能按 MainPage 旧注释再除 2。依据：`main.qml:199`。

```mermaid
stateDiagram-v2
    [*] --> 未判定
    未判定 --> 起升中: 首次状态为0，记录起点
    未判定 --> 非起升: 首次状态为1
    非起升 --> 起升中: 1变0，记录起点
    起升中 --> 起升中: 0保持，更新本次显示时长
    起升中 --> 非起升: 0变1，次数加1、结算时长、累计保存
```

时长优先由 C++ `steady_clock` 毫秒差计算，避免 NTP 墙钟跳变；墙钟 Date.now 只保留兼容后备。起升中本次时长实时显示，累计总时长主要在完成转变时加总。缺少下降消息时不会自动结算；数据流停止而起升状态保留时，界面本次计时没有按数据年龄暂停。此时 C++ 仍周期写最近 setSnapshot 的数值，而没有新 dataUpdated 就不会推入新快照，因此文件中的本次时长可停在最后通知值，直到下一次状态更新才追上。

#### 4.2.5 三种统计存储的真实优先级

`HmiWorkStatsEcho` 在 QML 加载前构造：先读 `/root/car_fei_3d/data/hmi_work_stats.json`，解析失败或缺失则生成全零 JSON，然后把结果写为 `/tmp/hmi_work_stats.txt` 三行。QML 再依次尝试 tmp 文件、LocalStorage `HmiWorkStats.kv`、车端 WorkInfo。正常可写时 C++ 已建立 tmp，后两项通常不会被采用。此外根窗口 Component.onCompleted 主动调用 hmiInitWorkStatsOnce(null)：即使 tmp 和数据库都没有值，这次调用也会以零标记初始化完成，后续状态消息不能再用车端总数补种。车端回退仅在首次初始化传入有效 vd 时才可达。依据：`HmiWorkStatsEcho.cpp:140`、`main.qml:151`。

| 存储 | 内容／时机 | 注意事项 |
| --- | --- | --- |
| `/tmp/hmi_work_stats.txt` | 次数、本次小时、总小时，三行文本，时长四位小数 | C++ 启动同步；首个快照立即刷，此后 3 秒刷 |
| `/root/car_fei_3d/data/hmi_work_stats.json` | `workCountTimes/sessionHours/totalHours/version` | tmp 写成功后再写永久 JSON，截断写，非原子替换 |
| LocalStorage `HmiWorkStats.kv` | `workCountEdges/cumulativeTotalWorkHours` | 初始化和完成一轮作业时更新，不持有完整进行中状态 |
| `VehicleData.workCount/currentWorkDuration/totalWorkDuration` | 车端输入字段 | UI 使用自己的累计状态，初始化后不会持续覆盖本地计数 |

C++ 首次 `setSnapshot()` 前跳过周期写，收到后立即写文件，再每 3 秒刷新。永久 JSON 缺失／损坏时以零重建且优先生成 tmp，可能掩盖其他存储的历史；`session>total` 会被视为异常并归零。进行中会话的开始单调时钟没有持久化，进程重启后不能恢复同一次作业的完整跨重启时长。

`writeOnePath()` 正常用 QFile 截断写；失败后回退 `/bin/sh cat > path`，有同步等待（启动最多 3 秒，完成最多 8 秒）。回退不会提升文件权限。每 3 秒写永久目录还会产生持续写入负载。调试日志追加 `/dev/shm/car_fei_hmi_debug.log`，未见轮转。依据：`HmiWorkStatsEcho.cpp:92`。

`FileReader` 此分支还导出 writeFile()：先用 QFile 截断写，失败再同步调用 shell 写文件，最长分别等待启动 3 秒、结束 8 秒；当前活动 QML 未调用此写接口。统计落盘实际由 HmiWorkStatsEcho 的独立 writeOnePath() 完成。依据：`FileReader.cpp:34`。

#### 4.2.6 实际云台：PtzBridge → ONVIF

此分支新增 `PtzBridge` 上下文对象，在 main 配置 `192.168.2.64:80` 与源码默认凭据（本文不复制密码），主页 `Component.onCompleted` 同步执行 `initialize()`。四方向按下 `startMove`，松开／取消 `stopMove`。它独立于仍关闭的 `cameraControl` 海康路径，也不自动跟随 data/sources 的 RTSP IP 改变。依据：`main.cpp:299`。

ONVIF 初始化先尝试 `/onvif/Media`、`/onvif/media_service`、`/onvif/device_service` 的 GetProfiles，字符串查找首个 token；再依次探测 PTZ 路径，通过 Stop 成功选择端点。请求使用 libcurl HTTP POST、HTTP Digest/Basic 和 SOAP WSSE PasswordDigest：随机 nonce、UTC Created、SHA1 后 Base64。它没有实现完整服务发现和 XML 命名空间解析，成功主要依据 HTTP 2xx 与 token 字符串，未解析所有 SOAP Fault。依据：`OnvifPtzController.cpp:278`。

`ContinuousMove` 支持 left/right/up/down/zoomin/zoomout，速度限制输入 0～1；俯仰方向反向并乘 2 后夹到 ±1，水平方向原比例。UI 上下使用 0.8、左右 0.35。请求连接超时 5 秒、总超时 15 秒，初始化会尝试多个 URL 且在 UI 线程执行，因此失败时可能长时间卡顿。Stop 失败不会自动通过其他硬件通路兜底。

#### 4.2.7 其他分支特有设置

设置页增加 `SettingsDatabase.settings` 的 `locationEnable` 持久化开关，当前已读链路只是 UI 设置存储，没有自动停止串口／发布者采集。车辆页增加维保展示和录入，其 insertExperimentalData() 只有定义、初始化不调用；设置页则明确在空维保库时自动插入四条演示记录。

`main.cpp` 的 drop_caches 定时器默认关闭；只有 `CAR_FEI_DROP_CACHES_ENABLE=1/true` 才启用，`CAR_FEI_DROP_CACHES_DISABLE=1/true` 优先禁用，间隔可由 `CAR_FEI_DROP_CACHES_INTERVAL_MS` 的正整数覆盖（默认 300000 毫秒）。动作是写 `/proc/sys/vm/drop_caches` 的 `3`；这是诊断开关，不能从代码注释推断它已解决 EGLFS/DRM 黑屏。

### 4.3 档案、设备与系统信息

`RecordVehicle::loadJson()` 读取 `vehicleInfo`；成员包括名称、车牌、底盘号、启用日期和车型。构造器中的更新定时器被注释，当前主要是启动读档。`parseJson()` 末尾没有主动发出 `dataUpdated`；首次创建页面可以读已装载值，不能据此承诺运行中修改档案文件会自动刷新。依据：`RecordVehicle.cpp:30`。

`TerminalData::loadJson()` 读取终端五项档案后发信号，另有 `saveToJson()`。`main()` 的局部 `terminal` 对象没有作为同名上下文对象暴露；终端页自己实例化已注册的 `TerminalData`，再读取绝对路径的终端 JSON。终端 JSON 中的 `programVersion` 是档案文本，不能替代可执行文件的 Git 版本证据。

`SystemInfo` 构造时立即执行一次采样，此后每 10 秒用 `bash -c` 执行 CPU、内存、磁盘命令，并同步等待完成。CPU 使用 `/proc/stat` 累计值直接计算，没有做相邻样本差分；磁盘值为根分区可用块比例，尽管成员名为 `diskUsage`。这些显示不应解释为标准的瞬时 CPU 利用率或所有磁盘剩余容量。依据：`SystemInfo.cpp:11`。

`VehicleData::updateNetworkIPs()` 用 `popen("ip addr show")` 同步读取 IPv4 与 bridge 关系，形成 `eth0/eth1/eth2/usb0/usb1` 的显示列表。`wlan0IP/wlan1IP` getter 实际对应 `usb0/usb1`。没有匹配地址显示 `0.0.0.0`；这是本机信息查询，与设置页数据库里的地址文本属于两套状态。

### 4.4 视频地址、播放和旧 SDK 路径

`VideoUrl` 把名称 `1～6` 映射为“车前、车后、车左、车右、车上、车下”，按名称返回 URL；映射不存在返回空字符串。活动 QML 采用 `MediaPlayer` 和 `VideoOutput`，主页动态创建小窗播放器，`HMI/Dialog.qml` 用于放大播放。播放受 URL、路由、认证、编码、QtMultimedia 后端和设备解码能力共同约束。

主页维护容器／对话框集合，切页和销毁时的播放器释放策略需要结合当前分支实现判断。`Dialog.qml` 使用外层 `mainpage` 的动态上下文。关闭按钮先设 visible=false 并停止播放器；父页面 createDialog() 连接了 visibleChanged，收到隐藏状态后调用 destroy()、删除 openedDialogs 引用并重排布局，所以正常关闭链最终会销毁放大窗口。依据：`HMI/MainPage.qml:389`。该旧 Dialog 的触摸云台仍调用未暴露的 `cameraControl`；即使本分支另外有新 PTZ 控制，也不能推定此处已经自动接通。

`CameraHkController` 实现 SDK init/login/logout/PTZ，但 `main.cpp` 中实例化、初始化和暴露 `cameraControl` 的整段入口被 `#if 0` 关闭。工程仍编译该文件并链接海康库，这说明“参与链接”与“运行时启用”不同。旧 `ptzControl()` 会同步等待 2 秒后停止运动；当前业务不能把它当成已接通的云台链路。

`loadCameraConfigAndLoginInThread()` 属于未启用的辅助路径：把栈上 `ThreadData` 地址传给 pthread，函数返回后存在悬空指针风险；登录线程还有无限重试循环。应在重新启用前处理生命周期，不能直接照搬。依据：`main.cpp:180`。

`playercontroller.cpp` 属于另一套 GStreamer `playbin` 封装，未加入主 `car_fei.pro` 的 SOURCES。`qml_gstreamer.pro` 引用旧 `/home/topeet/...` 路径和仓库缺少的 `VideoSurface.h`，且只列了部分当前 `main.cpp` 依赖源，不构成当前主工程的完整备用构建入口。`only_video_main.qml` 也不是当前 `engine.load()` 的入口。

### 4.5 GPS 的三种来源

| 来源 | 接收者 | 行为边界 |
| --- | --- | --- |
| 状态 JSON 的经纬度／定位文本 | `VehicleData::parseJson` | QML 属性来自生产者，不自动与串口数据合并 |
| nanomsg `tcp://127.0.0.1:5555` | 终端页 `CppNanoMsg` | 对 UI 的实际写入因分支不同，见第四节分支说明 |
| `/dev/ttyS9`，9600/8N1，无流控 | `GPSReceiver` | 接收 `$GPGGA`，更新全局结构体 |

串口代码每次 `readAll()` 后直接匹配 `$GPGGA`，没有跨回调拼接完整 NMEA 行，没有校验校验和、定位质量，也不支持 `$GNGGA`。经纬度以 NMEA 度分数字直接 `toDouble()` 保存，未转换为十进制度；300 秒未成功解析标记无效。`globalGPSData` 在当前业务中没有形成对 `VehicleData` 的更新调用链。依据：`GPSReceiver.cpp:68`、`GPSReceiver.h:10`。

### 4.6 告警、维保、阈值和网络持久化

`AlarmDatabaseHandler` 不直接执行 SQLite，只发出初始化／插入信号。`main.qml` 监听信号后调用 `HMI/AlarmDatabase.js`。根目录的另一个 `AlarmDatabase.js` 是旧版本，时间列为 TEXT 且没有完整同名 API；实际入口明确导入 HMI 版本，分析时应区分二者。

告警表结构为 `alarms(id INTEGER PRIMARY KEY AUTOINCREMENT, timestamp INTEGER, type TEXT, content TEXT)`。插入前按“秒级 timestamp + type + content”检查重复，检查与插入是两个事务，没有唯一索引。跨秒重复告警仍会累计，不能把这个策略称为状态边沿去重。查询按开始／结束时间和类型筛选，“全部”省略类型条件；最新查询为按时间倒序最多十条。建表采用 IF NOT EXISTS，未迁移旧库 schema；已有数据库的列类型应通过 PRAGMA table_info(alarms) 核对。无自动容量清理逻辑。依据：`HMI/AlarmDatabase.js:31`。

`VehicleData::checkForAlarms()` 定义噪声 >80、左右温度 >60、烟雾状态 >1 的固定检测，并通过桥接插入；在当前自研源码里只找到定义／声明，没有实际调用。因此不能说“实时数据更新会自动触发这些告警”，也不能把终端页的报警文字或颜色等同于数据库已有事件。

维保库 `MaintenanceDatabase` 的 `maintenance` 表包含类别、上次日期、下次日期、备注，提供增删改查与按下次日期排序查询。页面中的演示数据插入行为按分支另述。日期是文本，排序和筛选要考虑统一格式。

阈值库保存 `thresholds(type TEXT PRIMARY KEY, value INTEGER)`；网络库保存 `network_ips(id, interface TEXT UNIQUE, ip TEXT)`。已读路径没有把这些设置写往控制器或执行 `ip addr add` 等配置命令，也没有使 C++ 固定阈值检测读取阈值库。因此“界面已保存”仅能证明本地持久化调用路径。`NetworkIPManager.initializeIPs()` 在事务内调用另外开启事务的 `upsertIP()`，嵌套事务在目标 Qt LocalStorage 的行为应验证。

## 五、关键数据流与状态机

### 5.1 一帧数据到界面的生命周期

```mermaid
sequenceDiagram
    participant E as 外部数据服务
    participant V as VehicleData
    participant Q as QML 页面
    participant DB as LocalStorage
    E->>V: nanomsg 50001 消息，经后台线程投递
    V->>V: JSON 校验、扁平化、按存在字段赋值
    V-->>Q: dataUpdated / 属性重新求值
    Q->>Q: 数值换算、仪表、状态颜色、文本
    Note over V,Q: 信号触发不能证明字段新鲜或物理状态正确
    Q->>DB: 用户操作对应的设置或记录持久化
```

同一时刻界面可能混用启动文件值、最新收到的部分字段和上次消息的遗留值。发布者若发送局部对象，需要明确其语义；模型没有统一快照序号、来源时间、超时变灰或字段失效状态。

### 5.2 告警保存链与缺失环节

预期的调用链是“检测入口 → `emitAlarm()` → `AlarmDatabaseHandler::insertAlarm()` → QML `onInsertAlarmSignal` → JS `insertAlarm()` → SQLite”。当前入口缺少 `checkForAlarms()` 的调用，因此应分层验证，不能用数据库查询页面存在来证明整条链路有效。

如果后续接通检测，还需统一告警类型：检测函数使用“噪声告警／温度告警／烟雾告警”，而筛选按钮常用“告警／变位／事件／操作”；精确类型筛选可能不显示前述专用类型。还应定义首次报警、持续报警、恢复、去重和时间同步的语义。

### 5.3 摄像头网络状态变化

`PingThread` 先为每个 IP 保存初始成功／失败状态，随后循环比较：只有状态发生变化且新状态失败，才执行 `kill -9 <自身PID>`。所以“启动就不通”和“先通后断”行为不同。正常程序结束时也没有线程停止／等待流程。该逻辑不检查 RTSP 是否能解码；反过来 ping 失败也不一定意味着摄像头所有服务都失效。依据：`PingHelper.h:56`。

## 六、运行参数、配置与构建

### 6.1 部署路径与外部接口

| 路径／接口 | 读取者／写入者 | 用途和前提 |
| --- | --- | --- |
| 当前工作目录 `main.qml`、`HMI/` | QML engine | 实际入口为磁盘文件；应部署整套对应分支页面 |
| 当前工作目录 `data/sources.json` | `VideoUrl`、`PingThread` | 视频地址及 ping 列表，启动时读取 |
| `/root/car_fei_3d/data/vehicleRecord.json` | `RecordVehicle` | 车辆档案；固定绝对路径 |
| `data/terminal_info.json` 与固定目录下同名文件 | main 与终端页不同实例 | 工作目录不一致时可能读到两份不同档案 |
| `/tmp/realtime_status.json` | main 启动读取 | 缺失时尝试从固定目录 `data/realtime_status.json` 复制 |
| `/tmp/SensorStatus` | 终端页定时器 | 独立传感器状态，约 3 秒一次 |
| 当前目录下 `Databases/` | QtQuick.LocalStorage | 告警、维保、字号、阈值、IP 等库；启动目录需可写 |
| `/dev/ttyS9` | `GPSReceiver` | 串口权限与设备占用需要核对 |
| `/sys/class/backlight/backlight/brightness` | main 的 shell 命令 | 写入 100，依赖目标设备节点与权限 |
| `tcp://127.0.0.1:5555` | 终端页 | GPS JSON 订阅；不是普通 TCP 明文服务 |
| UDP `127.0.0.1:9001` | 保留的查询函数 | 本分支启动和周期数据路径未调用 |
| nanomsg `50001/6666` | 分支相关模型／主页 | 地址和消息键名必须匹配实际发布者 |

`AppController::exitApp()` 先调用 `std::exit(-1)`，后面的 Qt exit 不会正常执行；这是另一个直接退出入口。视频 URL 的配置和日志可能包含认证信息，整理现场日志时应去除凭据。

程序没有业务命令行参数解析器，`argc/argv` 交给 Qt；业务文件路径、端口和摄像头控制参数主要在源码／JSON 中配置。本地连接为 nanomsg 时，单纯 `curl` 或普通 TCP 通即可不能证明消息格式兼容。

### 6.2 主工程依赖

`car_fei.pro` 使用 qmake，启用 `quick`、`concurrent`、`serialport` 和 C++11，声明 `CONFIG += static`；链接 `/usr/local/lib` 的 nanomsg、当前目录的 `hcnetsdk/HCCore/hpr/PlayCtrl`。Qt Quick 的头文件依赖与运行时 QML 模块要分别核对：页面还导入 Controls、Layouts、LocalStorage、VirtualKeyboard、QtMultimedia，少任一模块都可能导致页面加载失败。

`CONFIG += static` 不能证明最终是完全静态 ELF，`.pro` 也没有为全部第三方库配置静态依赖闭包。`nlohmann/json.hpp` 被 `VehicleData.cpp` 包含，但仓库未供应这个第三方头文件。源码涉及 QtNetwork 类型，主 `.pro` 没有单独显式写 `QT += network`；具体是否由现有 Qt 模块配置间接带入，应以目标 Kit 的构建结果为准。

项目混用 QtQuick/Controls 的 2.15 导入和 QtMultimedia 6.0；部分主页还同时保留 QtMultimedia 5.15 与 6.0 导入。不能仅看 `2.15` 就断定应使用 Qt5，也不能只换 qmake 就认为兼容问题已解决。需用实际目标 Qt Kit 加载活动页面验证。Qt6 的默认 C++ 标准要求也应与 `.pro` 的 C++11 声明一起检查。

本分支还编译 `HmiWorkStatsEcho.cpp`、`OnvifPtzController.cpp`、`PtzBridge.cpp`，显式追加 `-lcurl -lssl -lcrypto`；需与目标板 ABI 匹配的 libcurl 和 OpenSSL 头库。

### 6.3 构建与交付步骤

以下是根据工程推导的操作顺序，尚未在目标机工具链下验证：

1. 固定本文对应提交，在独立构建目录用目标机匹配的 qmake 和 mkspec 配置 `car_fei.pro`，确认 Qt 模块、nanomsg 头库、JSON 头文件、海康 SDK 库完整。
2. `.pro` 使用 `-L./`，离源构建时应保证此路径能解析到目标架构的 SDK 库，或在独立构建配置中调整库路径；不要误链主机库。
3. 构建后记录编译器、Qt 版本、Git 提交和 ELF 架构，核对动态解释器、依赖库及运行时搜索路径。
4. 部署可执行文件、当前分支的磁盘 QML／JS、data、图片、字体、Qt QML 插件和第三方运行库；qmake 默认安装规则主要是目标程序，并不保证全部磁盘依赖已经部署。
5. 以 `/root/car_fei_3d` 为工作目录准备读写权限和数据服务，按实际图形环境启动。qrc 资源并不能替代当前 `fromLocalFile()` 和绝对路径资源所需文件。
6. 现场验证状态生产者断开／恢复、缺文件、页面反复切换、视频播放／停止、记录重启恢复和错误日志。

## 七、源码可确认的限制与风险

### 7.1 共用实现问题

| 优先级 | 问题与源码证据 | 影响／复核方法 |
| --- | --- | --- |
| 高 | `assignNumeric()` 接收 `int&`，调用时把 `uint8_t` 开关成员 `reinterpret_cast<int&>` | 对单字节对象以 int 写入，存在别名、对齐和越界问题，可能覆盖相邻开关或后续成员；应先修复再相信状态值。依据：`VehicleData.cpp:384`、`VehicleData.h:130`。 |
| 高 | `PingThread` 在先通后断时自发 SIGKILL | 突然退出不会走对象析构和正常持久化；应与普通崩溃、图形黑屏分开归因。 |
| 高 | `CppNanoMsg` 接收线程没有保存句柄、停止标志和 join；析构直接关 socket | 页面销毁时接收线程仍捕获 `this`，存在生命周期竞争；反复导航需观察线程和 fd 增长。依据：`CppNanoMsg.cpp:13`、`CppNanoMsg.cpp:45`。 |
| 中 | 扁平化短键冲突、缺字段保留旧值，无统一新鲜度 | 正常旧值可能一直显示；应比对原始消息、字段完整路径和时间。 |
| 中 | 普通 `toDouble()` 读取字符串数值 | 示例网络流量字段等可显示为 0，需做类型检查。 |
| 中 | 系统信息、IP 查询、LocalStorage 和部分控制调用在 UI 线程同步执行 | 慢命令／慢存储会卡顿，分支接收差异见下节。 |
| 中 | 根 QML 加载后未检查 rootObjects | 进程存在但无窗口，首先查模块与 QML 错误。 |
| 中 | 告警检测未接通、阈值和 IP 保存未形成设备控制链 | UI 提示和持久化成功不能说明业务动作完成。 |
| 低／维护 | SDK 登录辅助线程使用栈参数；当前入口关闭 | 重新启用前必须修复参数生命周期及退出机制。 |

### 7.2 本分支特有限制

- 后台状态线程 detach 并捕获 this，没有停止／join；对象销毁与消息队列投递有生命周期风险。消息不合并可能让 UI 的 queued 调用积压。
- `updateNetworkIPs()` 只修改网络列表，此分支周期函数没有发 dataUpdated；发布者停更时 IP 属性可能得不到通知。
- 基础结构未全部初始化，启动 JSON 不完整时部分数值可能不确定；部分字段虽有默认值，不能覆盖整个模型的初始化问题。
- 作业统计无数据年龄控制：最后帧为起升时，断流可继续按时间累计本次时长；重新收到非起升才结算，可能把失联时间计入。
- 根窗口先以 null 初始化时，即使没有可恢复存储也会锁定零值；连续高频消息还可能一直重启 500ms 显示同步定时器，导致根统计与主页显示不同步。
- C++ 启动时 JSON→tmp 会覆盖既存 tmp；JSON 损坏后建立零值文件，使 QML 正常路径优先取零而不尝试旧 LocalStorage。
- 永久 JSON 非原子写且无 fsync／事务，突然 SIGKILL／掉电可能留下空文件或半文件；每 3 秒写入增加存储负载。与 PingThread 自杀退出需联合考虑。
- 起升中 session 可大于尚未结算的 total；恢复代码若 session>total 则把 session 清零。单调时钟只能保证本次进程内时间差，不能恢复跨重启会话。
- PTZ 初始化、移动和停止通过同步 curl 在 UI 线程运行，每个请求最长约 15 秒，多个端点可累计更久；未解析 SOAP Fault，HTTP 成功不必然证明物理动作成功。
- ONVIF 控制 IP 和凭据写死，独立于 RTSP 配置；更换视频源不保证控制同一摄像头。WSSE 依赖正确 UTC 时间。
- 主页面保留减少重建但不等于视频后端一定停止隐藏页解码，仍需测资源占用。默认关闭的 drop_caches 不属于常规业务必需项。

### 7.3 判断范围

以上“源码确认”指当前提交的调用、条件、类型和路径；“潜在影响”指由实现推导的后果。本文没有把未运行的分支、旧播放器、注释内容或链接库当成已经启用的功能。设备 CPU/GPU、网络、总线数据准确性、QtMultimedia 和摄像头兼容性仍需实机验证。

## 八、设备故障排查

### 8.1 按层定位

| 现象 | 首先核查 | 应保留的证据 |
| --- | --- | --- |
| 进程在但界面空白 | cwd、main.qml、QML import、图片路径、图形平台与根对象错误 | 完整启动 stderr、实际 ELF 和 Qt 插件版本 |
| 进程突然消失 | 摄像头 ping 状态变化、SIGKILL、自启动守护进程是否拉起 | 退出前 ping 日志、退出信号、重启时间 |
| 数值停在旧值 | 分支实际接收方式、外部发布者、字段时间、局部更新 | 原始消息与显示值同时间采样 |
| 数值恒为 0／比例异常 | JSON 类型、别名覆盖、页面换算、CAN/Modbus 来源 | 原始字段、类型、页面使用属性 |
| 四个开关互相影响 | uint8_t 到 int 引用的写入 | 输入开关组合和逐次赋值过程 |
| 终端 GPS 与其他页面不同 | 5555、状态流、串口三条路径的来源区别 | 经纬度、坐标单位、定位状态来源 |
| 告警列表为空 | 检测入口、桥接信号、库目录、时间与类型条件 | 告警表记录、查询参数、插入日志 |
| 设置重启丢失 | cwd、离线存储目录写权限、同名数据库 | 运行目录、数据库路径和备份副本 |
| 视频无画面 | URL 名称映射、网络、认证、编码和解码后端 | MediaPlayer errorString、实际视频配置（去除凭据） |
| 切页后变慢 | 主线程同步调用、线程/fd/播放器生命周期 | 切页次数、线程数、fd 数、内存变化 |

### 8.2 只读现场命令

先保存日志和数据副本，再复现。下面命令需要在目标设备执行，本文未执行设备读写操作；PID 以实际进程号替换。

```bash
ps -ef | grep '[c]ar_fei'
readlink /proc/PID/cwd
readlink /proc/PID/exe
ls -l /proc/PID/fd
ps -T -p PID
ip addr show
ss -lntup
ls -l /dev/ttyS9 /tmp/realtime_status.json /tmp/SensorStatus
```

在拷出的数据库上查询，保留原库和元数据映射；Qt LocalStorage 的文件名通常为标识映射后的名称，应依据 `.ini` 与表结构识别用途，不能只凭某个 `.sqlite` 文件名猜用途。

```sql
SELECT name, sql FROM sqlite_master WHERE type='table';
SELECT COUNT(*) FROM alarms;
SELECT timestamp, type, content FROM alarms ORDER BY timestamp DESC LIMIT 10;
```

`ss` 显示监听只证明进程持有端口，不能证明 nanomsg 应用层消息正确；Qt 数据库句柄打开、SQL 调用返回和物理数据持久可靠也应分开验证。

### 8.3 本分支验证场景

1. 验证起升原始序列 `1→0→0→1`：只在最后一次转换结算一轮；首次状态 0、重复状态、页面切换都分别测试。
2. 起升过程中切到终端／车辆／设置，确认根窗口统计继续；断开 50001 后观察当前会话是否持续增长，明确失联时间语义。
3. 测试正常持久 JSON、缺失 JSON、损坏 JSON、JSON 和 LocalStorage 不一致、tmp 不可写、永久目录不可写，记录启动实际采用值。
4. 在隔离环境验证起升中重启、已结算后重启、墙钟大幅调整对计时的影响；比较 UI、tmp 三行、永久 JSON 与 LocalStorage。
5. 对起升 0／急停 0／支腿任一未到位组合逐一检查界面文字，区分原始虚腿位和 UI 计算值；不以显示结果代替车辆联锁验证。
6. 摄像头正常／离线／认证错误／非 2xx／SOAP Fault 分别测 PTZ 初始化与动作，确认 UI 等待时间、松开与取消的 Stop；保存错误信息且去除凭据。
7. 重复主页 push/pop、子页 replace、播放小窗和放大，观察线程、fd、CPU/GPU 与内存；确认 pageActive 变化及隐藏页资源行为。

## 九、术语、分支对照与核验范围

### 9.1 术语

| 术语 | 本项目语境 |
| --- | --- |
| HMI | 车载人机界面；本仓库主要负责显示和交互 |
| QML／Qt Quick | 声明式界面和组件，依赖 Qt 图形与 QML 模块 |
| qmake／`.pro` | 当前构建入口和源文件／链接依赖描述 |
| nanomsg PUB/SUB | 本机发布订阅；建立连接不等于收到完整业务数据 |
| `vehicleDataEngine` | 源码注释中的进程外数据生产者，实现不在本仓库 |
| CAN／Modbus | 车辆总线／寄存器通信；本仓库的 JSON 配置不等价于采集实现 |
| GCB／MCB | 代码中发电机／市电开关状态名称，物理极性依现场协议确认 |
| RTSP／MediaPlayer | 摄像头流协议／QML 播放器，控制协议与视频传输分开 |
| PTZ | 摄像头水平、俯仰与变焦控制 |
| LocalStorage | QtQuick 的本地 SQLite 存储，受离线目录和逻辑库名影响 |
| NMEA／GGA | 串口定位语句；度分坐标需要转换后才可按十进制度使用 |

### 9.2 三分支核心差异

| 维度 | `dianyuanche` | `feature/jueyuan-doubi-che` | `four_unit` |
| --- | --- | --- | --- |
| VehicleData 周期数据源 | 主线程每 3 秒非阻塞 drain 50001；仅链路错误时走文件 | 后台 std::thread 阻塞订阅 50001，queued 回主线程解析 | 主线程每 3 秒顺序向 UDP 9001 发十项查询 |
| 主页入口 | 低压／中压页面，设置持久化选择 | MainPage 单路视频、风速风向、水平／载荷、作业统计 | MainPage 四柜布局与多视频 |
| 主页额外订阅 | 低压 50001，中压 6666 | 6666（活动页才处理） | 6666 |
| 主要新增能力 | MainPageModeDB、字段别名兼容、单位归一化 | HmiWorkStatsEcho、ONVIF/PtzBridge、主页面保留导航 | G01～G04 对应柜体显示 |
| 主要特有限制 | 无消息不回退；回退后无周期重订阅 | detach 生命周期、持久化优先级、PTZ UI 同步等待 | UDP 最坏约 20 秒等待／轮、跨应答时刻混合快照 |

对照依据为三个固定提交的源码逐文件比较，不据分支时间新旧推定功能继承。共用文件相同不代表活动页面、接收路径和设备配置相同。

### 9.3 已核验与未核验

再次核验将 202 个已提取文本文件逐字节比对对应 Git 对象，并检查活动页面属性、主工程源文件、qrc、JSON 和文档引用。使用实际 Qt 6.4.2 Core，将本分支原始 parseJson() 与数据结构提取到隔离探针，验证对象根检查、错误 JSON、空对象、数值字符串、局部更新保留旧值及本分支字段覆盖；这不是全工程构建。另直接提取原根窗口统计函数，在 Node 中验证 7 组计数、持续状态、恢复优先级、null 初始化和失联起升场景；存储、时钟用桩替代，不代表 QML 渲染和文件 I/O 的实机验证。对原解析函数输入 mcb=1，UBSan 在本机报告 int 引用绑定到未对齐地址，支持单字节开关强转风险结论。

本次读取固定提交下自研 C++、QML、JS、`.pro`、qrc 和 JSON；比较三个分支文件差异，并对 qrc 文件项在 Git 树中是否存在、JSON 语法和文档源码定位进行静态核验。仓库中的数据库和第三方二进制只核对存在性，不把其内容视为生产环境证据。README 如存在，内容是 GitLab 初始化模板，未提供可复用的设备部署规范；four_unit 未跟踪 README。

未执行硬件控制、设备网络配置、摄像头登录和实际运行；未声称主工程构建通过。仓库未发现独立自动化测试套件；故本次交付的验证结果限于源码分析、一致性检查和上述隔离探针。所有源路径和行号对应本文件开头固定提交，切换源码工作树后应使用 `git show 提交:路径` 复核。

## 附录 A、主要源码入口索引

以下列主要函数定义及行号；备用页面和旧播放器的用途已在第四节说明，不重复展开其同类函数。

| 文件 | 行数 | 入口／函数（括号为行号） |
| --- | --- | --- |
| `AlarmDatabase.js` | 78 | initDatabase（4）、insertAlarm（16）、queryAlarms（32）、readAlarm（51）、deleteAlarm（65） |
| `AlarmDatabaseHandler.cpp` | 22 | AlarmDatabaseHandler::AlarmDatabaseHandler（4）、AlarmDatabaseHandler::initDatabase（10）、AlarmDatabaseHandler::insertAlarm（17） |
| `AppController.h` | 14 | exitApp（9） |
| `CameraHkController.cpp` | 126 | CameraHkController::CameraHkController（10）、CameraHkController::~CameraHkController（14）、CameraHkController::init（22）、CameraHkController::login（37）、CameraHkController::logout（64）、CameraHkController::ptzControl（80） |
| `CameraLoginWorker.h` | 105 | CameraLoginWorker（17）、parseRtspUrl（21）、loginCameras（38） |
| `CppNanoMsg.cpp` | 78 | CppNanoMsg::CppNanoMsg（6）、CppNanoMsg::~CppNanoMsg（13）、CppNanoMsg::startPublisher（21）、CppNanoMsg::startSubscriber（31）、CppNanoMsg::publishMessage（54）、CppNanoMsg::listenForMessages（64） |
| `FileReader.cpp` | 70 | FileReader::FileReader（7）、FileReader::readFile（9）、FileReader::writeFile（34） |
| `GPSReceiver.cpp` | 86 | GPSReceiver::GPSReceiver（9）、GPSReceiver::~GPSReceiver（36）、GPSReceiver::onDataReceived（44）、GPSReceiver::onTimeout（60）、GPSReceiver::parseGGA（68） |
| `HMI/AlarmDatabase.js` | 180 | initDatabase（4）、insertAlarm（31）、queryAlarms（66）、convertToTimestamp（71）、readAlarm（96）、deleteAlarm（110）、deleteAllAlarms（126）、getAlarmCount（144）、queryLatestAlarms（156） |
| `HMI/AlarmThresholdManager.js` | 90 | initDatabase（4）、upsertThreshold（17）、queryThreshold（33）、queryAllThresholds（50）、deleteThreshold（67）、deleteAllThresholds（80） |
| `HMI/AlertDisplay.qml` | 706 | updateFontSize（35）、getFormattedTime（48）、formatTimestamp（61）、updateAlarmModel（88） |
| `HMI/CarPage.qml` | 495 | markCarPageDbInitializedIfReady（24）、initAlarmDatabases（29）、initMaintenanceDatabases（48）、insertExperimentalData（162）、updateMaintenanceText（170）、formatTimestamp（238）、onDataUpdated（250） |
| `HMI/Dashboard.qml` | 191 | onDataUpdated（17） |
| `HMI/DatePicker.qml` | 206 | modify（153） |
| `HMI/DevicePage.qml` | 952 | syncInsulatedBucketArmLiftingUi（22）、syncVirtualLegAlarmUi（29）、addNoise（42）、updateFontSize（68）、updateSensorText（115）、resetTextValues（127） |
| `HMI/Dialog.qml` | 214 | extractIpFromSource（28）、pingIp（35）、cameraControlEnabledChanged（45） |
| `HMI/FontSettings.qml` | 49 | loadFontSize（9）、saveFontSize（42） |
| `HMI/MainPage.qml` | 1816 | hmiResolveAppRoot（49）、mainpageTrySyncWorkDisplay（63）、safeInt（65）、safeReal（69）、onPageActivated（92）、onPageDeactivated（96）、updateFontSize（112）、createMediaPlayer（119）、clearPreviewLoading（174）、handleStatusChanged（179）、registerContainer（235）、destroyAllMediaPlayers（239）、destroyMediaPlayer（247）、createDialog（360）、updateDialogSizes（405）、clearPreviewLoading（1335）、handleStatusChanged（1416） |
| `HMI/NetworkIPManager.js` | 109 | initDatabase（4）、upsertIP（17）、queryIP（36）、initializeIPs（56）、queryAllIPs（78）、saveIP（98）、updateIP（105） |
| `HMI/SettingsPage.qml` | 1280 | updateFontSize（47）、applyFontSize（66）、insertExperimentalData（194）、updateMaintenanceText（202）、loadLocationEnable（226）、saveLocationEnable（243） |
| `HMI/maintenanceDatabase.js` | 135 | initDatabase（3）、insertMaintenance（24）、queryMaintenance（39）、readMaintenance（62）、updateMaintenance（75）、deleteMaintenance（91）、deleteAllMaintenance（104）、queryLatestMaintenance（119） |
| `HmiWorkStatsEcho.cpp` | 311 | HmiWorkStatsEcho::HmiWorkStatsEcho（44）、HmiWorkStatsEcho::steadyClockMs（66）、HmiWorkStatsEcho::setSnapshot（72）、HmiWorkStatsEcho::writeOnePath（92）、HmiWorkStatsEcho::restorePersistentToTmpOnStartup（140）、HmiWorkStatsEcho::writePersistentJsonFromValues（205）、HmiWorkStatsEcho::writePersistentJson（226）、HmiWorkStatsEcho::flushToFile（231） |
| `OnvifPtzController.cpp` | 443 | OnvifPtzController::OnvifPtzController（185）、OnvifPtzController::~OnvifPtzController（193）、OnvifPtzController::setCameraConfig（197）、OnvifPtzController::lastError（212）、OnvifPtzController::getMediaProfileToken（216）、OnvifPtzController::probePtzUrl（258）、OnvifPtzController::initialize（278）、OnvifPtzController::ptzStop（288）、OnvifPtzController::ptzContinuousMove（321）、OnvifPtzController::move（391）、OnvifPtzController::stop（436） |
| `PingHelper.h` | 126 | ping（23）、run（56） |
| `PtzBridge.cpp` | 66 | PtzBridge::PtzBridge（3）、PtzBridge::ready（7）、PtzBridge::lastError（11）、PtzBridge::setCameraConfig（15）、PtzBridge::initialize（25）、PtzBridge::startMove（43）、PtzBridge::stopMove（56） |
| `RecordVehicle.cpp` | 72 | RecordVehicle::RecordVehicle（10）、RecordVehicle::loadJson（17）、RecordVehicle::parseJson（30）、RecordVehicle::updateData（62） |
| `SystemInfo.cpp` | 30 | SystemInfo::SystemInfo（5）、SystemInfo::updateSystemInfo（11）、SystemInfo::readCommandOutput（24） |
| `TerminalData.cpp` | 100 | TerminalData::TerminalData（8）、TerminalData::loadJson（11）、TerminalData::parseJson（53）、TerminalData::saveToJson（80） |
| `VehicleData.cpp` | 741 | VehicleData::VehicleData（28）、VehicleData::loadJson（45）、VehicleData::loadFromUdp（58）、VehicleData::loadFromUdp（130）、VehicleData::receiveJsonData（187）、VehicleData::parseJson（252）、VehicleData::updateData（526）、VehicleData::startStatusSubscribe（532）、VehicleData::updateNetworkIPs（582）、VehicleData::getNetworkIP（696）、VehicleData::checkForAlarms（707）、VehicleData::emitAlarm（732） |
| `VideoUrl.cpp` | 104 | VideoUrl::VideoUrl（3）、VideoUrl::resolveSearchName（5）、VideoUrl::effectivePreviewUrl（22）、VideoUrl::loadJson（34）、VideoUrl::parseJson（48）、VideoUrl::getUrlByName（78）、VideoUrl::getPreviewUrlByName（91） |
| `main.cpp` | 464 | parseRtspUrl（37）、loadCameraConfigAndLogin（54）、loadCameraConfigAndLoginThread（113）、loadCameraConfigAndLoginInThread（180）、main（200） |
| `main.qml` | 508 | hmiGuardNum（54）、hmiLiftElapsedMs（62）、hmiSessionHoursForEcho（71）、hmiPushWorkStatsToCpp（80）、hmiTryLoadWorkStatsFromTmpFile（94）、hmiLoadPersistedWorkStats（126）、hmiInitWorkStatsOnce（151）、hmiSavePersistedWorkStats（187）、hmiTickLiftWorkStats（199）、onDataUpdated（246）、onInitDatabaseSignal（263）、onInsertAlarmSignal（270）、hmiPreloadCarPageComponent（282）、hmiGoToMainPage（386）、hmiNavigateToSubPage（400） |

## 附录 B、实时字段赋值清单

以下从本提交 `parseJson()` 提取，保持源码赋值先后顺序；重复字段表示多个赋值位置，完整路径回退条件以第四节和源码为准。普通数值转换与兼容字符串转换分列，方便排查“上游有值、界面为零”。此表列出赋值目标，不表示所有字段都被当前主页使用。

| JSON 键 | 成员目标 | 转换方式 | 位置 |
| --- | --- | --- | --- |
| `latitude` | `m_gpsStatus.latitude` | toDouble | `VehicleData.cpp:284` |
| `longitude` | `m_gpsStatus.longitude` | toDouble | `VehicleData.cpp:285` |
| `locationStatus` | `m_gpsStatus.locationStatus` | toString | `VehicleData.cpp:286` |
| `noise` | `m_sensorStatus.noise` | toInt | `VehicleData.cpp:289` |
| `temp1` | `m_sensorStatus.temp1` | toInt | `VehicleData.cpp:290` |
| `temp2` | `m_sensorStatus.temp2` | toInt | `VehicleData.cpp:291` |
| `smoke` | `m_sensorStatus.smoke` | toInt | `VehicleData.cpp:292` |
| `noiseValue` | `m_sensorValues.noiseValue` | toDouble | `VehicleData.cpp:295` |
| `leftTemperatureValue` | `m_sensorValues.leftTemperatureValue` | toDouble | `VehicleData.cpp:296` |
| `rightTemperatureValue` | `m_sensorValues.rightTemperatureValue` | toDouble | `VehicleData.cpp:297` |
| `leftHumidityValue` | `m_sensorValues.leftHumidityValue` | toDouble | `VehicleData.cpp:298` |
| `rightHumidityValue` | `m_sensorValues.rightHumidityValue` | toDouble | `VehicleData.cpp:299` |
| `sensorValues.windSpeed` | `m_sensorValues.windSpeed` | assignDoubleNumeric | `VehicleData.cpp:343` |
| `windSpeed` | `m_sensorValues.windSpeed` | assignDoubleNumeric | `VehicleData.cpp:345` |
| `sensorValues.windDirection` | `m_sensorValues.windDirection` | assignDoubleNumeric | `VehicleData.cpp:346` |
| `windDirection` | `m_sensorValues.windDirection` | assignDoubleNumeric | `VehicleData.cpp:348` |
| `ACFrequency` | `m_acData.acFrequency` | assignDouble | `VehicleData.cpp:350` |
| `LineVoltageAB` | `m_acData.lineVoltageAB` | assignDouble | `VehicleData.cpp:351` |
| `LineVoltageAC` | `m_acData.lineVoltageAC` | assignDouble | `VehicleData.cpp:352` |
| `LineVoltageBC` | `m_acData.lineVoltageBC` | assignDouble | `VehicleData.cpp:353` |
| `PhaseVoltageA` | `m_acData.phaseVoltageA` | assignDouble | `VehicleData.cpp:354` |
| `PhaseVoltageB` | `m_acData.phaseVoltageB` | assignDouble | `VehicleData.cpp:355` |
| `PhaseVoltageC` | `m_acData.phaseVoltageC` | assignDouble | `VehicleData.cpp:356` |
| `ACCurrent` | `m_acData.acCurrent` | assignDouble | `VehicleData.cpp:357` |
| `ActivePower` | `m_acData.activePower` | assignDouble | `VehicleData.cpp:358` |
| `BatteryVoltage` | `m_acData.batteryVoltage` | assignDouble | `VehicleData.cpp:359` |
| `cityCurrentIa` | `m_acData.cityCurrentIa` | assignDouble | `VehicleData.cpp:361` |
| `cityCurrentIb` | `m_acData.cityCurrentIb` | assignDouble | `VehicleData.cpp:362` |
| `cityCurrentIc` | `m_acData.cityCurrentIc` | assignDouble | `VehicleData.cpp:363` |
| `cityInputP` | `m_acData.cityInputP` | assignDouble | `VehicleData.cpp:364` |
| `cityInputQ` | `m_acData.cityInputQ` | assignDouble | `VehicleData.cpp:365` |
| `cityBusUa` | `m_acData.cityBusUa` | assignDouble | `VehicleData.cpp:366` |
| `cityBusUb` | `m_acData.cityBusUb` | assignDouble | `VehicleData.cpp:367` |
| `cityBusUc` | `m_acData.cityBusUc` | assignDouble | `VehicleData.cpp:368` |
| `cityBusUab` | `m_acData.cityBusUab` | assignDouble | `VehicleData.cpp:369` |
| `cityBusUbc` | `m_acData.cityBusUbc` | assignDouble | `VehicleData.cpp:370` |
| `cityBusUca` | `m_acData.cityBusUca` | assignDouble | `VehicleData.cpp:371` |
| `generatorUa` | `m_acData.generatorUa` | assignDouble | `VehicleData.cpp:373` |
| `generatorUb` | `m_acData.generatorUb` | assignDouble | `VehicleData.cpp:374` |
| `generatorUc` | `m_acData.generatorUc` | assignDouble | `VehicleData.cpp:375` |
| `generatorUab` | `m_acData.generatorUab` | assignDouble | `VehicleData.cpp:376` |
| `generatorUbc` | `m_acData.generatorUbc` | assignDouble | `VehicleData.cpp:377` |
| `generatorUca` | `m_acData.generatorUca` | assignDouble | `VehicleData.cpp:378` |
| `generatorIa` | `m_acData.generatorIa` | assignDouble | `VehicleData.cpp:379` |
| `generatorIb` | `m_acData.generatorIb` | assignDouble | `VehicleData.cpp:380` |
| `generatorIc` | `m_acData.generatorIc` | assignDouble | `VehicleData.cpp:381` |
| `gcb` | `reinterpret_cast<int&>(m_acData.gcbStatus)` | assignNumeric | `VehicleData.cpp:384` |
| `mcb` | `reinterpret_cast<int&>(m_acData.mcbStatus)` | assignNumeric | `VehicleData.cpp:385` |
| `loadCabinetStatus` | `reinterpret_cast<int&>(m_acData.loadCabinetStatus)` | assignNumeric | `VehicleData.cpp:387` |
| `transformerStatus` | `reinterpret_cast<int&>(m_acData.transformerStatus)` | assignNumeric | `VehicleData.cpp:388` |
| `powerOutput` | `m_vehicleStatus.powerOutput` | assignDouble | `VehicleData.cpp:406` |
| `modbus_rpm` | `m_vehicleStatus.rpm` | assignInt | `VehicleData.cpp:408` |
| `can_rpm` | `m_chassisInfo.rpm_engine` | assignNumeric | `VehicleData.cpp:410` |
| `modbus_oilPressure` | `m_vehicleStatus.oilPressure` | assignDouble | `VehicleData.cpp:411` |
| `can_oilPressure` | `m_vehicleStatus.oilPressure` | toDouble | `VehicleData.cpp:414` |
| `modbus_coolantTemperature` | `m_vehicleStatus.coolantTemperature` | assignDouble | `VehicleData.cpp:416` |
| `fuelLevel` | `m_vehicleStatus.fuelLevel` | assignDoubleNumeric | `VehicleData.cpp:418` |
| `totalGeneratedPower` | `m_vehicleStatus.totalGeneratedPower` | assignDouble | `VehicleData.cpp:419` |
| `remainingFuelGenerationTime` | `m_vehicleStatus.remainingFuelGenerationTime` | assignDouble | `VehicleData.cpp:420` |
| `vehicleStatus.vehicleHorizontalX` | `m_vehicleStatus.vehicleHorizontalX` | assignDoubleNumeric | `VehicleData.cpp:422` |
| `vehicleHorizontalX` | `m_vehicleStatus.vehicleHorizontalX` | assignDouble | `VehicleData.cpp:424` |
| `vehicleStatus.vehicleHorizontalY` | `m_vehicleStatus.vehicleHorizontalY` | assignDoubleNumeric | `VehicleData.cpp:425` |
| `vehicleHorizontalY` | `m_vehicleStatus.vehicleHorizontalY` | assignDouble | `VehicleData.cpp:427` |
| `workBucketLoad` | `m_vehicleStatus.workBucketLoad` | assignDouble | `VehicleData.cpp:428` |
| `emergencyStopActive` | `m_emergencyStopActive` | assignNumeric | `VehicleData.cpp:431` |
| `vehicleAlarmStatus.outriggerVirtualLegAlarm` | `m_outriggerVirtualLegAlarm` | assignNumeric | `VehicleData.cpp:432` |
| `outriggerVirtualLegAlarm` | `m_outriggerVirtualLegAlarm` | assignNumeric | `VehicleData.cpp:434` |
| `exceedPermission` | `m_exceedPermission` | assignNumeric | `VehicleData.cpp:435` |
| `vehicleAlarmStatus.workBucketOverloadAlarm` | `m_workBucketOverloadAlarm` | assignNumeric | `VehicleData.cpp:436` |
| `workBucketOverloadAlarm` | `m_workBucketOverloadAlarm` | assignNumeric | `VehicleData.cpp:438` |
| `leftFrontVerticalInPosition` | `m_leftFrontVerticalInPosition` | assignNumeric | `VehicleData.cpp:440` |
| `leftRearVerticalInPosition` | `m_leftRearVerticalInPosition` | assignNumeric | `VehicleData.cpp:441` |
| `rightFrontVerticalInPosition` | `m_rightFrontVerticalInPosition` | assignNumeric | `VehicleData.cpp:442` |
| `rightRearVerticalInPosition` | `m_rightRearVerticalInPosition` | assignNumeric | `VehicleData.cpp:443` |
| `leftFrontHorizontalInPosition` | `m_leftFrontHorizontalInPosition` | assignNumeric | `VehicleData.cpp:444` |
| `leftRearHorizontalInPosition` | `m_leftRearHorizontalInPosition` | assignNumeric | `VehicleData.cpp:445` |
| `rightFrontHorizontalInPosition` | `m_rightFrontHorizontalInPosition` | assignNumeric | `VehicleData.cpp:446` |
| `rightRearHorizontalInPosition` | `m_rightRearHorizontalInPosition` | assignNumeric | `VehicleData.cpp:447` |
| `vehicleAlarmStatus.insulatedBucketArmIsLifting` | `m_insulatedBucketArmIsLifting` | assignNumeric | `VehicleData.cpp:448` |
| `insulatedBucketArmIsLifting` | `m_insulatedBucketArmIsLifting` | assignNumeric | `VehicleData.cpp:450` |
| `workCount` | `m_workInfo.workCount` | assignInt | `VehicleData.cpp:453` |
| `currentWorkDuration` | `m_workInfo.currentWorkDuration` | assignDouble | `VehicleData.cpp:454` |
| `totalWorkDuration` | `m_workInfo.totalWorkDuration` | assignDouble | `VehicleData.cpp:455` |
| `speed` | `m_chassisInfo.speed` | assignStr | `VehicleData.cpp:462` |
| `modbus_rpm` | `m_chassisInfo.engineRPM` | assignStr | `VehicleData.cpp:463` |
| `atmosphericPressure` | `m_chassisInfo.atmosphericPressure` | assignStr | `VehicleData.cpp:464` |
| `can_oilPressure` | `m_chassisInfo.oilPressure` | assignStr | `VehicleData.cpp:465` |
| `can_coolantTemperature` | `m_chassisInfo.coolantTemp` | assignStr | `VehicleData.cpp:466` |
| `oilTemp` | `m_chassisInfo.oilTemp` | assignStr | `VehicleData.cpp:467` |
| `fuelConsumption` | `m_chassisInfo.fuelConsumption` | assignStr | `VehicleData.cpp:468` |
| `totalMileage` | `m_chassisInfo.totalMileage` | assignStr | `VehicleData.cpp:469` |
| `networkCard1Signal` | `m_networkStatus.signalStrength1` | toInt | `VehicleData.cpp:472` |
| `networkCard1DataUsage` | `m_networkStatus.dataUsage1` | toDouble | `VehicleData.cpp:473` |
| `networkCard2Signal` | `m_networkStatus.signalStrength2` | toInt | `VehicleData.cpp:475` |
| `networkCard2DataUsage` | `m_networkStatus.dataUsage2` | toDouble | `VehicleData.cpp:477` |

## 附录 C、CAN／Modbus 配置清单

配置项来自本分支 JSON；`byte_order`、`data_type` 为原始枚举值，仓库没有实际采集器定义可供核验其枚举语义。长度／偏移按原值记录，不据此替外部引擎保证解析正确。

### C.1 CAN 配置

| name | CAN ID | offset | length | byte_order | data_type | scale_factor | offset_value |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `can_rpm` | `0x0CF00400` | 24 | 16 | 1 | 0 | 0.125 | 0.0 |
| `coolantTemperature` | `0x18FEEE00` | 0 | 8 | 1 | 0 | 1 | -40 |
| `oilTemp` | `0x18FEEE00` | 16 | 16 | 0 | 0 | 0.03125 | -273.0 |
| `unitWorkingTime` | `0x18FEE500` | 0 | 32 | 1 | 0 | 0.05 | 0.0 |
| `fuelConsumption` | `0x18FEF200` | 0 | 16 | 1 | 0 | 0.05 | 0.0 |
| `totalFuelConsumption` | `0x18FEE900` | 4 | 32 | 1 | 0 | 0.5 | 0.0 |
| `totalMileage` | `0x18FEC1EE` | 0 | 32 | 0 | 0 | 0.005 | 0.0 |
| `fuelLevel` | `0x18FEFC17` | 8 | 8 | 1 | 0 | 0.004 | 0.0 |
| `batteryVoltage` | `0x18FF2121` | 16 | 8 | 1 | 0 | 1 | 0.0 |
| `ambientTemperature` | `0x18FEF500` | 0 | 16 | 1 | 0 | 0.03125 | -273.0 |
| `armRetractInPosition` | `0x19C` | 37 | 1 | 0 | 0 | 1.0 | 0.0 |

### C.2 Modbus 配置

| name | address | function_code | data_length | data_type | scale_factor | offset |
| --- | --- | --- | --- | --- | --- | --- |
| temperature | 100 | 3 | 1 | 0 | 1.0 | 0.0 |
| pressure | 102 | 3 | 1 | 2 | 1.0 | 0.0 |

以上配置没有在主程序中形成直接采集调用链。修改后需同步外部数据引擎的加载路径和输出键名。

