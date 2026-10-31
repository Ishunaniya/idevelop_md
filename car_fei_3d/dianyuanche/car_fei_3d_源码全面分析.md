# car_fei_3d 源码全链路分析：电源车低压／中压监控

> 源码：`/home/tronlong/lyp/code/car_fei_3d`；分支：`origin/dianyuanche`；提交：`08473d5d31c00047f929d88ca6a54105250b69d8`；提交时间：`2026-10-26 10:06:54 +0800`。分析日期：2026-10-31。使用本地远程跟踪引用固定版本，未 fetch。源码工作树未切换，正文以 `git show 08473d5d31c00047f929d88ca6a54105250b69d8:路径` 的内容为准。所有行号对应该提交。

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
10. [十、整车关系与共用模块复核](#十整车关系与共用模块复核)

附录提供主要函数入口、实时字段赋值、CAN／Modbus配置清单及本分支完整公开属性。整车配套和共用模块复核见第十节。建议先读一至四节，再按问题读五至八节。

## 一、项目概述

本分支用于电源车监控，以低压／中压两套主页承载机组、电气、柜体、环境、车辆与视频信息。与旧 four_unit 的主线程 UDP 查询不同，VehicleData 已切换为每 3 秒非阻塞读取本机 50001 的 nanomsg 状态流；仅在链路初始化或接收错误时回退文件。界面和模型还存在独立消息通道，必须逐条追踪。

程序包含告警、车辆、主页、终端、设置五类入口。本文按当前源码说明实际调用、未启用路径和待实机验证的行为。

## 二、源码目录总览

### 2.1 代码组织与运行边界

```text
car_fei_3d/
├── car_fei.pro                  主 qmake 工程
├── main.cpp / main.qml          C++ 初始化／QML 窗口与导航
├── VehicleData.cpp/.h           实时 JSON 解析与属性桥接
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
    External["进程外车辆数据服务"] --> Model["VehicleData：定时非阻塞 SUB 50001"]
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

1. `main()` 设置虚拟键盘环境，创建 `QGuiApplication`，启用 QML 本地文件读取，并执行背光亮度写入。该写入由 `system()` 完成，未根据其返回值阻断启动。依据：`main.cpp:192`。
2. 构造并启动 `PingThread`；它在构造时读取相对路径 `data/sources.json`，随后后台循环 ping 摄像头 IP。此时视频配置尚未由 `VideoUrl` 加载。
3. 配置 OpenGL ES 3.2 格式、加载字体、构造串口 GPS 对象，读取车辆档案、终端档案和视频源。字体成功与否、显示驱动支持情况需要设备验证。
4. 注册 `Terminal 1.0`、`NanoMsg 1.0` 类型，创建 QML engine 和告警桥，缺少 `/tmp/realtime_status.json` 时尝试从固定备份路径复制；构造 `VehicleData` 并调用 `loadJson()` 读启动值。
5. 设置 `vehicleData`、`RecordVehicleData`、`systemInfo`、`fileReader`、`videoUrl` 等上下文属性，注册 `AppController`。
6. `engine.setOfflineStoragePath("./")`，随后实际加载 `QUrl::fromLocalFile("main.qml")`；并非直接加载资源里的 `qrc:/main.qml`。加载后通过信号初始化告警库，进入 `app.exec()`。本分支额外的初始化见第四节。依据：`main.cpp:378`。

`main.cpp` 未在 `engine.load()` 后检查 `rootObjects().isEmpty()` 或设置加载失败退出逻辑，因此进入事件循环不能证明根窗口创建成功。相对路径以进程工作目录解释，固定 `/root/car_fei_3d` 路径以目标机部署目录解释；二者需要同时满足。

### 3.3 执行位置与生命周期

| 执行位置 | 工作 | 对界面的影响 |
| --- | --- | --- |
| Qt 主线程 | 初始化、JSON 解析、QML、LocalStorage、系统信息与文件读取 | 同步 I/O 直接延迟事件处理和刷新 |
| `PingThread::run()` | 初次 ping；循环探测，轮末休眠 2 秒 | 可向自身发送 SIGKILL，见风险章节 |
| 每个 `CppNanoMsg` 的 `QThread::create` 线程 | 阻塞 `nn_recv()`，发出 `messageReceived` | 页面切换可不断创建／销毁接收对象 |
| `GPSReceiver` 事件回调 | 串口 `readyRead`，每秒检查一次超时 | 无完整 NMEA 流缓冲，数据需核验 |
| `VehicleData` 主线程定时回调 | 3000ms 触发，非阻塞读取 50001 | 解析和连续信号刷新仍占用主线程 |

`CppNanoMsg` 构造时同时创建 PUB、SUB socket；`startPublisher()` 使用 `nn_bind()`，`startSubscriber()` 使用 `nn_connect()` 并订阅所有主题。`publishMessage()` 的成功只说明本地 `nn_send()` 返回非负；实现没有应用层回执。当前活动页面主要调用订阅接口，不能因存在发布函数就认定界面控制已经下发给车辆。依据：`CppNanoMsg.cpp:21`、`CppNanoMsg.cpp:54`。

## 四、核心模块深度分析

### 4.1 实时模型的公共解析规则

`parseJson()` 先校验 JSON 可解析且根为对象，再递归扁平化对象。每个叶子同时保存完整路径和短键名，例如 `sensorValues.noiseValue` 与 `noiseValue`。数组不按对象规则进一步展开。依据：`VehicleData.cpp:318`。

此机制允许完整快照和局部更新共用解析器，但也产生三个边界：不同对象的同名短键会互相覆盖；缺少的字段保留旧值；合法 JSON 对象即便未包含任何有效业务字段，仍可返回成功并发出 `dataUpdated`。因此“解析成功”“信号触发”和“数据新鲜且完整”是三件事。

数值转换分多种路径：普通 `assignDouble`／`assignInt` 使用 `QJsonValue::toDouble()`／`toInt()`；`assignNumeric`、`assignDoubleNumeric` 额外兼容数值字符串。普通路径读取字符串数值时不能得到预期数值。尤其 `networkCard1DataUsage`、`networkCard2DataUsage` 先 `toDouble()` 再 `QString::number()`，而示例 JSON 使用字符串；现场流量显示为 0 时应先核对类型。

底盘 CAN 转速的独立属性是 `EngineRPM`，它不等价于 `chassisEngineRPM`；后者通过 `modbus_rpm` 赋值。底盘机油压力、冷却液读取 `can_oilPressure`／`can_coolantTemperature`，机组指标读取 Modbus 字段，具体兼容别名和覆盖顺序见本分支说明及附录字段表。

燃油显示：模型原样保存 fuelLevel，活动页面直接四舍五入并追加 %，没有比例／容量换算；若生产者提供 0～1 比例，显示会偏离百分数或升数。油量条高度固定为 parent.height，按油量缩放的代码已注释，因此条形图不反映实际余量。依据：`HMI/diya_MainPage.qml:817`、`HMI/diya_MainPage.qml:861`。

### 4.2 本分支实时接收与主页业务

#### 4.2.1 模型接收：50001 轮询与一次性文件回退

构造器先对底盘、传感器、机组、GPS、网络和 AC 结构做 `{}` 初始化，创建 nanomsg SUB 并连接 `tcp://127.0.0.1:50001`，最后启动 3000 毫秒定时器。`nn_connect()` 成功只表示端点配置被接受，不能证明远端正在发布。依据：`VehicleData.cpp:27`、`VehicleData.cpp:51`。

每次 `updateData()` 先同步查询本机 IP，再按 `m_statusSubReady` 二选一：为真调用 `loadFromNanoMsg()`，用 `NN_DONTWAIT` 循环读取直到 EAGAIN；为假读取 `/tmp/realtime_status.json`。没有消息、JSON 错误或返回 false，不会立即触发文件回退。只有初始化失败或运行接收发生其他错误，才把链路视为不可用。

存在两个容易误判的行为：一是 socket 仍可用但发布者停止发送时，界面继续保留旧值；二是一旦 `m_statusSubReady` 变假，后续 `updateData()` 直接走文件，虽然 `loadFromNanoMsg()` 内部有初始化逻辑，正常调度已经不会进入它，因此没有周期性恢复订阅。成功解析每条消息会发信号，定时函数结尾又发一次；突发消息多时会在一轮 UI 回调中连续解析和更新。

UDP 两种重载及分块接收仍留在文件中，但此分支当前周期更新不调用它们。文件开头“直接解析文件”的注释不能代替实际执行条件。

#### 4.2.2 低压／中压主页选择

`main.qml` 默认 `mainPageMode="diya"`；`MainPageModeDB.settings` 保存键 `mainPageMode`，只有值 `zhongya` 进入中压，其他值归一为低压。启动加载保存值后，用 `Qt.callLater` 替换 StackView 初始页面，避免初始取值早于数据库恢复。依据：`main.qml:23`、`main.qml:44`。

| 模式 | 实际文件 | 页面额外通道 | 业务重点 |
| --- | --- | --- | --- |
| `diya` | `HMI/diya_MainPage.qml` | 50001 | 机组功率、转速、油压、冷却液、燃油、电气与视频 |
| `zhongya` | `HMI/zhongya_MainPage.qml` | 6666 | 市电／发电机多相电气、柜体状态、中压布局与视频 |

`HMI/MainPage.qml` 仍存在，但根窗口正常路径已经选择上述两份文件。修改主页应先确认模式；仅修改 MainPage 不会自动修改低压／中压活动页。设置页包含两种模式选择及保存入口，导航主要使用 `stackView.replace()`，离开后原页面可能销毁，返回时重新创建订阅和播放器。

#### 4.2.3 值来源、单位与显示

模型按顺序兼容 `modbus_rpm → rpm`、`modbus_oilPressure → oilPressure`、`modbus_coolantTemperature → coolantTemperature`、`WorkingTime → workingTime`、`BatteryVoltage → batteryVoltage`；后赋值的别名优先。底盘油压／冷却液优先 CAN，只有字符串成员为空才尝试通用别名，因此旧 CAN 字符串非空时不会因新帧缺 CAN 而刷新回退值。

低压页和中压页的 `normalizeOilPressureToKpa()` 对 >2000 的值除 1000，对 >200 的值除 10；`normalizeRpm()` 对 >10000 的值除 10。中压还按阈值猜测电压、电流和功率比例，阈值分别见函数实现。这样能兼容若干历史源，但同一物理单位的正常大值也可能被误缩放；这些规则是显示启发式，不是总线协议规范。依据：`HMI/zhongya_MainPage.qml:57`。

页面同时监听 `vehicleData.dataUpdated` 与独立 `CppNanoMsg`，直接更新仪表值；中压额外 6666 通道使用中文指标，低压也使用中文指标键，尽管其端口为 50001；这与模型英文层级 JSON 的契约不同。不同通道更新同一界面区域时，应对比两个来源和更新时间，不能只观察 C++ 成员。

#### 4.2.4 终端、设置与视频

`data/sources.json` 配置六个视频源，名字和位置经 `VideoUrl` 映射。视频小窗按点击动态创建，放大由 Dialog 承载。云台开关改变页面布尔值，但没有启用 main.cpp 中的海康控制对象，不构成已验证的云台控制能力。

终端页 5555 消息解析后直接写定位 Text，可能打断原属性绑定；同时每 3 秒读 `/tmp/SensorStatus`，失败时保留旧状态。设置页空维保库时自动写四条 2023／2024 年演示记录，应与设备真实维保历史分开。告警页默认起始时间实际调用 `getFormattedTime(-2400)`，即约 100 天前，不能按附近“12小时”注释解释。

### 4.3 档案、设备与系统信息

`RecordVehicle::loadJson()` 读取 `vehicleInfo`；成员包括名称、车牌、底盘号、启用日期和车型。构造器中的更新定时器被注释，当前主要是启动读档。`parseJson()` 末尾没有主动发出 `dataUpdated`；首次创建页面可以读已装载值，不能据此承诺运行中修改档案文件会自动刷新。依据：`RecordVehicle.cpp:30`。

`TerminalData::loadJson()` 读取终端五项档案后发信号，另有 `saveToJson()`。`main()` 的局部 `terminal` 对象没有作为同名上下文对象暴露；终端页自己实例化已注册的 `TerminalData`，再读取绝对路径的终端 JSON。终端 JSON 中的 `programVersion` 是档案文本，不能替代可执行文件的 Git 版本证据。

`SystemInfo` 构造时立即执行一次采样，此后每 2 秒用 `bash -c` 执行 CPU、内存、磁盘命令，并同步等待完成。CPU 使用 `/proc/stat` 累计值直接计算，没有做相邻样本差分；磁盘值为根分区可用块比例，尽管成员名为 `diskUsage`。这些显示不应解释为标准的瞬时 CPU 利用率或所有磁盘剩余容量。依据：`SystemInfo.cpp:11`。

`VehicleData::updateNetworkIPs()` 用 `popen("ip addr show")` 同步读取 IPv4 与 bridge 关系，形成 `eth0/eth1/eth2/usb0/usb1` 的显示列表。`wlan0IP/wlan1IP` getter 实际对应 `usb0/usb1`。没有匹配地址显示 `0.0.0.0`；这是本机信息查询，与设置页数据库里的地址文本属于两套状态。

### 4.4 视频地址、播放和旧 SDK 路径

`VideoUrl` 把名称 `1～6` 映射为“车前、车后、车左、车右、车上、车下”，按名称返回 URL；映射不存在返回空字符串。活动 QML 采用 `MediaPlayer` 和 `VideoOutput`，主页动态创建小窗播放器，`HMI/Dialog.qml` 用于放大播放。播放受 URL、路由、认证、编码、QtMultimedia 后端和设备解码能力共同约束。

主页维护容器／对话框集合，切页和销毁时的播放器释放策略需要结合当前分支实现判断。`Dialog.qml` 使用外层 `mainpage` 的动态上下文。关闭按钮先设 visible=false 并停止播放器；父页面 createDialog() 连接了 visibleChanged，收到隐藏状态后调用 destroy()、删除 openedDialogs 引用并重排布局，所以正常关闭链最终会销毁放大窗口。依据：`HMI/diya_MainPage.qml:237`。该旧 Dialog 的触摸云台仍调用未暴露的 `cameraControl`；即使本分支另外有新 PTZ 控制，也不能推定此处已经自动接通。

`CameraHkController` 实现 SDK init/login/logout/PTZ，但 `main.cpp` 中实例化、初始化和暴露 `cameraControl` 的整段入口被 `#if 0` 关闭。工程仍编译该文件并链接海康库，这说明“参与链接”与“运行时启用”不同。旧 `ptzControl()` 会同步等待 2 秒后停止运动；当前业务不能把它当成已接通的云台链路。

`loadCameraConfigAndLoginInThread()` 属于未启用的辅助路径：把栈上 `ThreadData` 地址传给 pthread，函数返回后存在悬空指针风险；登录线程还有无限重试循环。应在重新启用前处理生命周期，不能直接照搬。依据：`main.cpp:172`。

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
    E->>V: nanomsg 50001 消息，由定时回调读取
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
| 高 | `assignNumeric()` 接收 `int&`，调用时把 `uint8_t` 开关成员 `reinterpret_cast<int&>` | 对单字节对象以 int 写入，存在别名、对齐和越界问题，可能覆盖相邻开关或后续成员；应先修复再相信状态值。依据：`VehicleData.cpp:444`、`VehicleData.h:120`。 |
| 高 | `PingThread` 在先通后断时自发 SIGKILL | 突然退出不会走对象析构和正常持久化；应与普通崩溃、图形黑屏分开归因。 |
| 高 | `CppNanoMsg` 接收线程没有保存句柄、停止标志和 join；析构直接关 socket | 页面销毁时接收线程仍捕获 `this`，存在生命周期竞争；反复导航需观察线程和 fd 增长。依据：`CppNanoMsg.cpp:13`、`CppNanoMsg.cpp:45`。 |
| 中 | 扁平化短键冲突、缺字段保留旧值，无统一新鲜度 | 正常旧值可能一直显示；应比对原始消息、字段完整路径和时间。 |
| 中 | 普通 `toDouble()` 读取字符串数值 | 示例网络流量字段等可显示为 0，需做类型检查。 |
| 中 | 系统信息、IP 查询、LocalStorage 和部分控制调用在 UI 线程同步执行 | 慢命令／慢存储会卡顿，分支接收差异见下节。 |
| 中 | 根 QML 加载后未检查 rootObjects | 进程存在但无窗口，首先查模块与 QML 错误。 |
| 中 | 告警检测未接通、阈值和 IP 保存未形成设备控制链 | UI 提示和持久化成功不能说明业务动作完成。 |
| 低／维护 | SDK 登录辅助线程使用栈参数；当前入口关闭 | 重新启用前必须修复参数生命周期及退出机制。 |

### 7.2 本分支特有限制

- 订阅无新帧时保留旧值，不触发文件回退；非阻塞 drain 没有批次上限，持续高流量时可能占用 UI 线程。
- 链路错误降级到文件后没有定时重订阅，恢复发布者不一定恢复实时模型。诊断时记录 `m_statusSubReady` 的变化和下一轮分支。
- 模型、低压／中压页的独立订阅可能刷新同一仪表；中压 6666 与模型 50001 不是同一格式保证。
- 阈值猜单位会误缩放合法大值，例如已经是 kPa 的 300 会走除 10 分支；应由上游协议明确单位。
- 构造时的值初始化解决首帧前部分随机值问题，但不消除开关量 `reinterpret_cast` 的越界写。
- 切页 replace 会重建页面对象；结合 CppNanoMsg 的无 join 析构，需验证线程、fd 和视频资源释放。
- 初次进入设置页会写演示维保记录，后续“非空库”不能直接理解为真实业务历史。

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

1. 分别测试首次无 MainPageModeDB、保存低压、保存中压、异常值四种启动，记录实际加载文件；从主页和其他页切换模式后重启复核。
2. 发布者保持连接但停止消息：确认 UI 保留值且不会每 3 秒读文件；再区分进程停止与 socket 接收错误两种情况。
3. 触发订阅初始化／接收错误，观察进入文件回退后重启发布者能否恢复；预期当前调度没有主动重订阅。
4. 用已约定单位的边界数值检查油压、转速、电压、电流和功率归一化；对别名并存时确认后者覆盖语义。
5. 反复切换低压／中压／终端与视频窗口，保存线程和 fd 基线及变化；测试摄像头先通后断会触发的进程退出。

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

再次核验将 202 个已提取文本文件逐字节比对对应 Git 对象，并检查活动页面属性、主工程源文件、qrc、JSON 和文档引用。使用实际 Qt 6.4.2 Core，将本分支原始 parseJson() 与数据结构提取到隔离探针，验证对象根检查、错误 JSON、空对象、数值字符串、局部更新保留旧值及本分支字段覆盖；这不是全工程构建。另直接提取原主页归一化函数，在 Node 中验证 8 个比例／边界案例。对原解析函数输入 mcb=1，UBSan 在本机报告 int 引用绑定到未对齐地址，支持单字节开关强转风险结论。

本次读取固定提交下自研 C++、QML、JS、`.pro`、qrc 和 JSON；比较三个分支文件差异，并对 qrc 文件项在 Git 树中是否存在、JSON 语法和文档源码定位进行静态核验。仓库中的数据库和第三方二进制只核对存在性，不把其内容视为生产环境证据。README 如存在，内容是 GitLab 初始化模板，未提供可复用的设备部署规范；four_unit 未跟踪 README。

未执行硬件控制、设备网络配置、摄像头登录和实际运行；未声称主工程构建通过。仓库未发现独立自动化测试套件；故本次交付的验证结果限于源码分析、一致性检查和上述隔离探针。所有源路径和行号对应本文件开头固定提交，切换源码工作树后应使用 `git show 提交:路径` 复核。

## 十、整车关系与共用模块复核

本节是2026-10-31补充的固定源码检查。旧显示目录只与绝缘斗臂车43d56cb6的选定70个文件一致，因此完整迁移放在该车型；本分支适用的共用事实已在下面独立核对，不借用其作业统计、ONVIF或页面逻辑。

| 对照项 | 电源车08473d5d | 四机组d07d5909 | 绝缘斗臂车43d56cb6 |
| --- | --- | --- | --- |
| Q_PROPERTY声明数 | 76 | 71 | 96 |
| 工况主接收路径 | 主线程3秒非阻塞订阅50001 | 主线程3秒串行UDP9001查询 | 后台订阅50001，主线程解析 |
| SystemInfo定时周期 | 2000ms | 2000ms | 10000ms |
| 车型统计/ONVIF是否能直接继承 | 未在本分支建立同样链路 | 未在本分支建立同样链路 | 根窗口统计与ONVIF已见调用 |

### 10.1 可以共用的内容及证据

逐字节比较三个固定提交，`CppNanoMsg.cpp`、`GPSReceiver.cpp`、`PingHelper.h`、`AlarmDatabaseHandler.cpp`、`HMI/AlarmThresholdManager.js`、`HMI/NetworkIPManager.js`六个文件完全一致。因此以下源码结论适用于三条分支：

- 页面消息封装的PUB使用bind、SUB使用connect，订阅全部主题；接收线程未保存并等待退出，页面销毁要核对socket与对象寿命。
- 串口GPS使用GPGGA和300秒失效检查，缺完整分包、校验和及度分转换；它不能自动替代页面工况坐标。
- 摄像头先通后断可触发PingThread的SIGKILL；初始不通、ping正常、RTSP解码成功是不同状态。
- 告警桥通过信号交给QML，阈值和网络库仅有本地存储接口，不能从文件相同推定所有页面已接通业务消费者。

`VehicleData`、主窗口、VideoUrl、SystemInfo及部分数据库文件存在差异，不能按文件名相同继承细节。各自解析键见附录B，所有声明属性及getter见附录D；四机组缺少开关声明的构建阻断也不能按另两分支已有声明视为已修复。

### 10.2 本分支接入海德馨整车时的检查顺序

1. 确认50001的实际发布者和英文工况对象。本地final_config main/电源车可读引擎只见UDP9001，分支同名不等于接口配套；另查低压50001/中压6666的中文仪表更新。
2. 核对采集表、显示映射、启动模板和IEC点表四处对应；Web显示导出缺data_type、CAN键名不兼容，TCP配置保存丢port等整车问题仍需单独处理。
3. 确认当前mainPageMode，再定位diya/zhongya活动页；回退文件后的周期重订阅缺失、单位阈值换算及双源覆盖按本分支第4、7节排查。
4. 本分支没有已经核验的斗臂车根统计文件生产链；不能因IEC读取该固定路径，就声称电源车也自动产生同样统计。

详细整车链、Web/TCP配置兼容性和待确认项见[海德馨整车系统综合分析](../../rtms_sdk/Haidexin/海德馨整车系统跨目录综合分析.md)；逐项固定源码依据见[跨目录核验笔记](../../rtms_sdk/Haidexin/海德馨跨目录源码核验笔记.md)。本节重新核对的是源码/配置，没有运行车辆或重跑旧Qt/Node探针。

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
| `FileReader.cpp` | 22 | FileReader::FileReader（4）、FileReader::readFile（6） |
| `GPSReceiver.cpp` | 86 | GPSReceiver::GPSReceiver（9）、GPSReceiver::~GPSReceiver（36）、GPSReceiver::onDataReceived（44）、GPSReceiver::onTimeout（60）、GPSReceiver::parseGGA（68） |
| `HMI/AlarmDatabase.js` | 181 | initDatabase（4）、insertAlarm（31）、queryAlarms（66）、convertToTimestamp（71）、readAlarm（96）、deleteAlarm（110）、deleteAllAlarms（126）、getAlarmCount（144）、queryLatestAlarms（156） |
| `HMI/AlarmThresholdManager.js` | 90 | initDatabase（4）、upsertThreshold（17）、queryThreshold（33）、queryAllThresholds（50）、deleteThreshold（67）、deleteAllThresholds（80） |
| `HMI/AlertDisplay.qml` | 575 | updateFontSize（35）、getFormattedTime（49）、formatTimestamp（62）、updateAlarmModel（89） |
| `HMI/CarPage.qml` | 305 | safeNumber（17）、updateFontSize（34）、formatTimestamp（85） |
| `HMI/DatePicker.qml` | 206 | modify（153） |
| `HMI/DevicePage.qml` | 686 | addNoise（18）、updateFontSize（47）、updateSensorText（95）、resetTextValues（107） |
| `HMI/Dialog.qml` | 214 | extractIpFromSource（28）、pingIp（35）、cameraControlEnabledChanged（45） |
| `HMI/FontSettings.qml` | 42 | loadFontSize（9）、saveFontSize（36） |
| `HMI/NetworkIPManager.js` | 109 | initDatabase（4）、upsertIP（17）、queryIP（36）、initializeIPs（56）、queryAllIPs（78）、saveIP（98）、updateIP（105） |
| `HMI/SettingsPage.qml` | 1136 | updateFontSize（55）、applyFontSize（80）、insertExperimentalData（220）、updateMaintenanceText（228） |
| `HMI/diya_MainPage.qml` | 1460 | normalizeOilPressureToKpa（27）、normalizeRpm（43）、updateFontSize（79）、createMediaPlayer（108）、registerContainer（167）、destroyAllMediaPlayers（171）、destroyMediaPlayer（179）、createDialog（208）、updateDialogSizes（253）、updateDialogSizes04（312）、updateDialogSizes03（367） |
| `HMI/maintenanceDatabase.js` | 132 | initDatabase（3）、insertMaintenance（24）、queryMaintenance（39）、readMaintenance（59）、updateMaintenance（72）、deleteMaintenance（88）、deleteAllMaintenance（101）、queryLatestMaintenance（116） |
| `HMI/zhongya_MainPage.qml` | 1807 | normalizeOilPressureToKpa（27）、normalizeRpm（43）、normalizeVoltageToV（57）、normalizeCurrentToA（73）、normalizePowerToKW（89）、updateFontSize（121）、createMediaPlayer（150）、registerContainer（209）、destroyAllMediaPlayers（213）、destroyMediaPlayer（221）、createDialog（337）、updateDialogSizes（382）、updateDialogSizes04（441）、updateDialogSizes03（496） |
| `PingHelper.h` | 126 | ping（23）、run（56） |
| `RecordVehicle.cpp` | 72 | RecordVehicle::RecordVehicle（10）、RecordVehicle::loadJson（17）、RecordVehicle::parseJson（30）、RecordVehicle::updateData（62） |
| `SystemInfo.cpp` | 30 | SystemInfo::SystemInfo（5）、SystemInfo::updateSystemInfo（11）、SystemInfo::readCommandOutput（24） |
| `TerminalData.cpp` | 100 | TerminalData::TerminalData（8）、TerminalData::loadJson（11）、TerminalData::parseJson（53）、TerminalData::saveToJson（80） |
| `VehicleData.cpp` | 738 | VehicleData::VehicleData（27）、VehicleData::initStatusSubscriber（51）、VehicleData::loadFromNanoMsg（79）、VehicleData::loadJson（110）、VehicleData::loadFromUdp（123）、VehicleData::loadFromUdp（195）、VehicleData::receiveJsonData（253）、VehicleData::parseJson（318）、VehicleData::updateData（563）、VehicleData::updateNetworkIPs（579）、VehicleData::getNetworkIP（693）、VehicleData::checkForAlarms（704）、VehicleData::emitAlarm（729） |
| `VideoUrl.cpp` | 74 | VideoUrl::VideoUrl（3）、VideoUrl::loadJson（6）、VideoUrl::parseJson（20）、VideoUrl::getUrlByName（48） |
| `main.cpp` | 398 | parseRtspUrl（29）、loadCameraConfigAndLogin（46）、loadCameraConfigAndLoginThread（105）、loadCameraConfigAndLoginInThread（172）、main（192） |
| `main.qml` | 263 | loadMainPageMode（23）、saveMainPageMode（36）、applyMainPageMode（44）、onInitDatabaseSignal（81）、onInsertAlarmSignal（88） |

## 附录 B、实时字段赋值清单

以下从本提交 `parseJson()` 提取，保持源码赋值先后顺序；重复字段表示多个赋值位置，完整路径回退条件以第四节和源码为准。普通数值转换与兼容字符串转换分列，方便排查“上游有值、界面为零”。此表列出赋值目标，不表示所有字段都被当前主页使用。

| JSON 键 | 成员目标 | 转换方式 | 位置 |
| --- | --- | --- | --- |
| `latitude` | `m_gpsStatus.latitude` | toDouble | `VehicleData.cpp:350` |
| `longitude` | `m_gpsStatus.longitude` | toDouble | `VehicleData.cpp:351` |
| `locationStatus` | `m_gpsStatus.locationStatus` | toString | `VehicleData.cpp:352` |
| `noise` | `m_sensorStatus.noise` | toInt | `VehicleData.cpp:355` |
| `temp1` | `m_sensorStatus.temp1` | toInt | `VehicleData.cpp:356` |
| `temp2` | `m_sensorStatus.temp2` | toInt | `VehicleData.cpp:357` |
| `smoke` | `m_sensorStatus.smoke` | toInt | `VehicleData.cpp:358` |
| `noiseValue` | `m_sensorValues.noiseValue` | toDouble | `VehicleData.cpp:361` |
| `leftTemperatureValue` | `m_sensorValues.leftTemperatureValue` | toDouble | `VehicleData.cpp:362` |
| `rightTemperatureValue` | `m_sensorValues.rightTemperatureValue` | toDouble | `VehicleData.cpp:363` |
| `leftHumidityValue` | `m_sensorValues.leftHumidityValue` | toDouble | `VehicleData.cpp:364` |
| `rightHumidityValue` | `m_sensorValues.rightHumidityValue` | toDouble | `VehicleData.cpp:365` |
| `ACFrequency` | `m_acData.acFrequency` | assignDouble | `VehicleData.cpp:409` |
| `LineVoltageAB` | `m_acData.lineVoltageAB` | assignDouble | `VehicleData.cpp:410` |
| `LineVoltageAC` | `m_acData.lineVoltageAC` | assignDouble | `VehicleData.cpp:411` |
| `LineVoltageBC` | `m_acData.lineVoltageBC` | assignDouble | `VehicleData.cpp:412` |
| `PhaseVoltageA` | `m_acData.phaseVoltageA` | assignDouble | `VehicleData.cpp:413` |
| `PhaseVoltageB` | `m_acData.phaseVoltageB` | assignDouble | `VehicleData.cpp:414` |
| `PhaseVoltageC` | `m_acData.phaseVoltageC` | assignDouble | `VehicleData.cpp:415` |
| `ACCurrent` | `m_acData.acCurrent` | assignDouble | `VehicleData.cpp:416` |
| `ActivePower` | `m_acData.activePower` | assignDouble | `VehicleData.cpp:417` |
| `BatteryVoltage` | `m_acData.batteryVoltage` | assignDouble | `VehicleData.cpp:418` |
| `batteryVoltage` | `m_acData.batteryVoltage` | assignDouble | `VehicleData.cpp:419` |
| `cityCurrentIa` | `m_acData.cityCurrentIa` | assignDouble | `VehicleData.cpp:421` |
| `cityCurrentIb` | `m_acData.cityCurrentIb` | assignDouble | `VehicleData.cpp:422` |
| `cityCurrentIc` | `m_acData.cityCurrentIc` | assignDouble | `VehicleData.cpp:423` |
| `cityInputP` | `m_acData.cityInputP` | assignDouble | `VehicleData.cpp:424` |
| `cityInputQ` | `m_acData.cityInputQ` | assignDouble | `VehicleData.cpp:425` |
| `cityBusUa` | `m_acData.cityBusUa` | assignDouble | `VehicleData.cpp:426` |
| `cityBusUb` | `m_acData.cityBusUb` | assignDouble | `VehicleData.cpp:427` |
| `cityBusUc` | `m_acData.cityBusUc` | assignDouble | `VehicleData.cpp:428` |
| `cityBusUab` | `m_acData.cityBusUab` | assignDouble | `VehicleData.cpp:429` |
| `cityBusUbc` | `m_acData.cityBusUbc` | assignDouble | `VehicleData.cpp:430` |
| `cityBusUca` | `m_acData.cityBusUca` | assignDouble | `VehicleData.cpp:431` |
| `generatorUa` | `m_acData.generatorUa` | assignDouble | `VehicleData.cpp:433` |
| `generatorUb` | `m_acData.generatorUb` | assignDouble | `VehicleData.cpp:434` |
| `generatorUc` | `m_acData.generatorUc` | assignDouble | `VehicleData.cpp:435` |
| `generatorUab` | `m_acData.generatorUab` | assignDouble | `VehicleData.cpp:436` |
| `generatorUbc` | `m_acData.generatorUbc` | assignDouble | `VehicleData.cpp:437` |
| `generatorUca` | `m_acData.generatorUca` | assignDouble | `VehicleData.cpp:438` |
| `generatorIa` | `m_acData.generatorIa` | assignDouble | `VehicleData.cpp:439` |
| `generatorIb` | `m_acData.generatorIb` | assignDouble | `VehicleData.cpp:440` |
| `generatorIc` | `m_acData.generatorIc` | assignDouble | `VehicleData.cpp:441` |
| `gcb` | `reinterpret_cast<int&>(m_acData.gcbStatus)` | assignNumeric | `VehicleData.cpp:444` |
| `mcb` | `reinterpret_cast<int&>(m_acData.mcbStatus)` | assignNumeric | `VehicleData.cpp:445` |
| `loadCabinetStatus` | `reinterpret_cast<int&>(m_acData.loadCabinetStatus)` | assignNumeric | `VehicleData.cpp:447` |
| `transformerStatus` | `reinterpret_cast<int&>(m_acData.transformerStatus)` | assignNumeric | `VehicleData.cpp:448` |
| `powerOutput` | `m_vehicleStatus.powerOutput` | assignDouble | `VehicleData.cpp:469` |
| `modbus_rpm` | `m_vehicleStatus.rpm` | assignInt | `VehicleData.cpp:471` |
| `rpm` | `m_vehicleStatus.rpm` | assignInt | `VehicleData.cpp:472` |
| `can_rpm` | `m_chassisInfo.rpm_engine` | assignNumeric | `VehicleData.cpp:474` |
| `modbus_oilPressure` | `m_vehicleStatus.oilPressure` | assignDouble | `VehicleData.cpp:475` |
| `oilPressure` | `m_vehicleStatus.oilPressure` | assignDouble | `VehicleData.cpp:476` |
| `modbus_coolantTemperature` | `m_vehicleStatus.coolantTemperature` | assignDouble | `VehicleData.cpp:477` |
| `coolantTemperature` | `m_vehicleStatus.coolantTemperature` | assignDouble | `VehicleData.cpp:478` |
| `WorkingTime` | `m_vehicleStatus.workingTime` | assignDouble | `VehicleData.cpp:479` |
| `workingTime` | `m_vehicleStatus.workingTime` | assignDouble | `VehicleData.cpp:480` |
| `fuelLevel` | `m_vehicleStatus.fuelLevel` | assignDoubleNumeric | `VehicleData.cpp:482` |
| `totalGeneratedPower` | `m_vehicleStatus.totalGeneratedPower` | assignDouble | `VehicleData.cpp:483` |
| `remainingFuelGenerationTime` | `m_vehicleStatus.remainingFuelGenerationTime` | assignDouble | `VehicleData.cpp:484` |
| `speed` | `m_chassisInfo.speed` | assignStr | `VehicleData.cpp:491` |
| `modbus_rpm` | `m_chassisInfo.engineRPM` | assignStr | `VehicleData.cpp:492` |
| `atmosphericPressure` | `m_chassisInfo.atmosphericPressure` | assignStr | `VehicleData.cpp:493` |
| `can_oilPressure` | `m_chassisInfo.oilPressure` | assignStr | `VehicleData.cpp:496` |
| `can_coolantTemperature` | `m_chassisInfo.coolantTemp` | assignStr | `VehicleData.cpp:497` |
| `oilPressure` | `m_chassisInfo.oilPressure` | assignStr | `VehicleData.cpp:499` |
| `coolantTemp` | `m_chassisInfo.coolantTemp` | assignStr | `VehicleData.cpp:502` |
| `oilTemp` | `m_chassisInfo.oilTemp` | assignStr | `VehicleData.cpp:504` |
| `fuelConsumption` | `m_chassisInfo.fuelConsumption` | assignStr | `VehicleData.cpp:505` |
| `totalMileage` | `m_chassisInfo.totalMileage` | assignStr | `VehicleData.cpp:506` |
| `networkCard1Signal` | `m_networkStatus.signalStrength1` | toInt | `VehicleData.cpp:509` |
| `networkCard1DataUsage` | `m_networkStatus.dataUsage1` | toDouble | `VehicleData.cpp:510` |
| `networkCard2Signal` | `m_networkStatus.signalStrength2` | toInt | `VehicleData.cpp:512` |
| `networkCard2DataUsage` | `m_networkStatus.dataUsage2` | toDouble | `VehicleData.cpp:514` |

## 附录 C、CAN／Modbus 配置清单

配置项来自本分支 JSON；`byte_order`、`data_type` 为原始枚举值，仓库没有实际采集器定义可供核验其枚举语义。长度／偏移按原值记录，不据此替外部引擎保证解析正确。

### C.1 CAN 配置

| name | CAN ID | offset | length | byte_order | data_type | scale_factor | offset_value |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `can_rpm` | `0x0CF00400` | 24 | 16 | 1 | 0 | 0.125 | 0.0 |
| `can_coolantTemperature` | `0x18FEEE00` | 0 | 8 | 1 | 0 | 1 | -40 |
| `can_oilPressure` | `0x18FEEF00` | 24 | 8 | 0 | 0 | 4.0 | 0.0 |
| `unitWorkingTime` | `0x18FEE500` | 0 | 32 | 1 | 0 | 0.05 | 0.0 |
| `fuelConsumption` | `0x18FEF200` | 0 | 16 | 1 | 0 | 0.05 | 0.0 |
| `totalFuelConsumption` | `0x18FEE900` | 4 | 32 | 1 | 0 | 0.5 | 0.0 |
| `totalMileage` | `0x430` | 16 | 16 | 1 | 0 | 0.125 | 0.0 |
| `fuelLevel` | `0x18FEFC17` | 8 | 8 | 1 | 0 | 0.004 | 0.0 |
| `batteryVoltage` | `0x18FF2121` | 16 | 8 | 1 | 0 | 1 | 0.0 |
| `ambientTemperature` | `0x18FEF500` | 0 | 16 | 1 | 0 | 0.03125 | -273.0 |

### C.2 Modbus 配置

| name | address | function_code | data_length | data_type | scale_factor | offset |
| --- | --- | --- | --- | --- | --- | --- |
| temperature | 100 | 3 | 1 | 0 | 1.0 | 0.0 |
| pressure | 102 | 3 | 1 | 2 | 1.0 | 0.0 |

以上配置没有在主程序中形成直接采集调用链。修改后需同步外部数据引擎的加载路径和输出键名。


## 附录 D、全部公开属性与getter契约

从本页固定提交VehicleData.h逐条提取，共76项Q_PROPERTY声明。此表说明界面可见名称、类型及读取成员；JSON赋值顺序和别名仍查附录B。聚合属性不代表成员自动反射，声明存在也不证明页面实际使用。

| 属性 | C++类型 | READ getter | 返回成员或表达式 | 固定源码位置 |
| --- | --- | --- | --- | --- |
| `chassisInfo` | `ChassisInfo` | `chassisInfo` | `m_chassisInfo` | `VehicleData.h:131` |
| `sensorStatus` | `SensorStatus` | `sensorStatus` | `m_sensorStatus` | `VehicleData.h:132` |
| `sensorValues` | `SensorValues` | `sensorValues` | `m_sensorValues` | `VehicleData.h:133` |
| `vehicleStatus` | `VehicleStatus` | `vehicleStatus` | `m_vehicleStatus` | `VehicleData.h:134` |
| `gpsLocationStatus` | `QString` | `gpsLocationStatus` | `m_gpsStatus.locationStatus` | `VehicleData.h:136` |
| `gpsLongitude` | `double` | `gpsLongitude` | `m_gpsStatus.longitude` | `VehicleData.h:137` |
| `gpsLatitude` | `double` | `gpsLatitude` | `m_gpsStatus.latitude` | `VehicleData.h:138` |
| `networkSignalStrength1` | `int` | `networkSignalStrength1` | `m_networkStatus.signalStrength1` | `VehicleData.h:139` |
| `networkDataUsage1` | `QString` | `networkDataUsage1` | `m_networkStatus.dataUsage1` | `VehicleData.h:140` |
| `networkSignalStrength2` | `int` | `networkSignalStrength2` | `m_networkStatus.signalStrength2` | `VehicleData.h:141` |
| `networkDataUsage2` | `QString` | `networkDataUsage2` | `m_networkStatus.dataUsage2` | `VehicleData.h:142` |
| `chassisSpeed` | `QString` | `chassisSpeed` | `m_chassisInfo.speed` | `VehicleData.h:144` |
| `chassisEngineRPM` | `QString` | `chassisEngineRPM` | `m_chassisInfo.engineRPM` | `VehicleData.h:145` |
| `chassisAtmosphericPressure` | `QString` | `chassisAtmosphericPressure` | `m_chassisInfo.atmosphericPressure` | `VehicleData.h:146` |
| `chassisOilPressure` | `QString` | `chassisOilPressure` | `m_chassisInfo.oilPressure` | `VehicleData.h:147` |
| `chassisCoolantTemp` | `QString` | `chassisCoolantTemp` | `m_chassisInfo.coolantTemp` | `VehicleData.h:148` |
| `chassisOilTemp` | `QString` | `chassisOilTemp` | `m_chassisInfo.oilTemp` | `VehicleData.h:149` |
| `chassisFuelConsumption` | `QString` | `chassisFuelConsumption` | `m_chassisInfo.fuelConsumption` | `VehicleData.h:150` |
| `chassisTotalMileage` | `QString` | `chassisTotalMileage` | `m_chassisInfo.totalMileage` | `VehicleData.h:151` |
| `sensorNoise` | `int` | `sensorNoise` | `m_sensorStatus.noise` | `VehicleData.h:153` |
| `sensorTemp1` | `int` | `sensorTemp1` | `m_sensorStatus.temp1` | `VehicleData.h:154` |
| `sensorTemp2` | `int` | `sensorTemp2` | `m_sensorStatus.temp2` | `VehicleData.h:155` |
| `sensorSmoke` | `int` | `sensorSmoke` | `m_sensorStatus.smoke` | `VehicleData.h:156` |
| `sensorNoiseValue` | `double` | `sensorNoiseValue` | `m_sensorValues.noiseValue` | `VehicleData.h:158` |
| `sensorLeftTemperatureValue` | `double` | `sensorLeftTemperatureValue` | `m_sensorValues.leftTemperatureValue` | `VehicleData.h:159` |
| `sensorRightTemperatureValue` | `double` | `sensorRightTemperatureValue` | `m_sensorValues.rightTemperatureValue` | `VehicleData.h:160` |
| `sensorLeftHumidityValue` | `double` | `sensorLeftHumidityValue` | `m_sensorValues.leftHumidityValue` | `VehicleData.h:161` |
| `sensorRightHumidityValue` | `double` | `sensorRightHumidityValue` | `m_sensorValues.rightHumidityValue` | `VehicleData.h:162` |
| `vehiclePowerOutput` | `double` | `vehiclePowerOutput` | `m_vehicleStatus.powerOutput` | `VehicleData.h:164` |
| `vehicleRPM` | `int` | `vehicleRPM` | `m_vehicleStatus.rpm` | `VehicleData.h:165` |
| `EngineRPM` | `int` | `EngineRPM` | `m_chassisInfo.rpm_engine` | `VehicleData.h:166` |
| `vehicleOilPressure` | `double` | `vehicleOilPressure` | `m_vehicleStatus.oilPressure` | `VehicleData.h:167` |
| `vehicleCoolantTemperature` | `double` | `vehicleCoolantTemperature` | `m_vehicleStatus.coolantTemperature` | `VehicleData.h:168` |
| `vehicleWorkingTime` | `double` | `vehicleWorkingTime` | `m_vehicleStatus.workingTime` | `VehicleData.h:169` |
| `vehicleFuelLevel` | `double` | `vehicleFuelLevel` | `m_vehicleStatus.fuelLevel` | `VehicleData.h:170` |
| `vehicleTotalGeneratedPower` | `double` | `vehicleTotalGeneratedPower` | `m_vehicleStatus.totalGeneratedPower` | `VehicleData.h:171` |
| `vehicleRemainingFuelGenerationTime` | `double` | `vehicleRemainingFuelGenerationTime` | `m_vehicleStatus.remainingFuelGenerationTime` | `VehicleData.h:172` |
| `eth0IP` | `QString` | `eth0IP` | `getNetworkIP("eth0")` | `VehicleData.h:176` |
| `eth1IP` | `QString` | `eth1IP` | `getNetworkIP("eth1")` | `VehicleData.h:177` |
| `eth2IP` | `QString` | `eth2IP` | `getNetworkIP("eth2")` | `VehicleData.h:178` |
| `wlan0IP` | `QString` | `wlan0IP` | `getNetworkIP("usb0")` | `VehicleData.h:179` |
| `wlan1IP` | `QString` | `wlan1IP` | `getNetworkIP("usb1")` | `VehicleData.h:180` |
| `acFrequency` | `double` | `acFrequency` | `m_acData.acFrequency` | `VehicleData.h:183` |
| `lineVoltageAB` | `double` | `lineVoltageAB` | `m_acData.lineVoltageAB` | `VehicleData.h:184` |
| `lineVoltageAC` | `double` | `lineVoltageAC` | `m_acData.lineVoltageAC` | `VehicleData.h:185` |
| `lineVoltageBC` | `double` | `lineVoltageBC` | `m_acData.lineVoltageBC` | `VehicleData.h:186` |
| `phaseVoltageA` | `double` | `phaseVoltageA` | `m_acData.phaseVoltageA` | `VehicleData.h:187` |
| `phaseVoltageB` | `double` | `phaseVoltageB` | `m_acData.phaseVoltageB` | `VehicleData.h:188` |
| `phaseVoltageC` | `double` | `phaseVoltageC` | `m_acData.phaseVoltageC` | `VehicleData.h:189` |
| `acCurrent` | `double` | `acCurrent` | `m_acData.acCurrent` | `VehicleData.h:190` |
| `activePower` | `double` | `activePower` | `m_acData.activePower` | `VehicleData.h:191` |
| `batteryVoltage` | `double` | `batteryVoltage` | `m_acData.batteryVoltage` | `VehicleData.h:192` |
| `cityCurrentIa` | `double` | `cityCurrentIa` | `m_acData.cityCurrentIa` | `VehicleData.h:195` |
| `cityCurrentIb` | `double` | `cityCurrentIb` | `m_acData.cityCurrentIb` | `VehicleData.h:196` |
| `cityCurrentIc` | `double` | `cityCurrentIc` | `m_acData.cityCurrentIc` | `VehicleData.h:197` |
| `cityInputP` | `double` | `cityInputP` | `m_acData.cityInputP` | `VehicleData.h:198` |
| `cityInputQ` | `double` | `cityInputQ` | `m_acData.cityInputQ` | `VehicleData.h:199` |
| `cityBusUa` | `double` | `cityBusUa` | `m_acData.cityBusUa` | `VehicleData.h:200` |
| `cityBusUb` | `double` | `cityBusUb` | `m_acData.cityBusUb` | `VehicleData.h:201` |
| `cityBusUc` | `double` | `cityBusUc` | `m_acData.cityBusUc` | `VehicleData.h:202` |
| `cityBusUab` | `double` | `cityBusUab` | `m_acData.cityBusUab` | `VehicleData.h:203` |
| `cityBusUbc` | `double` | `cityBusUbc` | `m_acData.cityBusUbc` | `VehicleData.h:204` |
| `cityBusUca` | `double` | `cityBusUca` | `m_acData.cityBusUca` | `VehicleData.h:205` |
| `generatorUa` | `double` | `generatorUa` | `m_acData.generatorUa` | `VehicleData.h:208` |
| `generatorUb` | `double` | `generatorUb` | `m_acData.generatorUb` | `VehicleData.h:209` |
| `generatorUc` | `double` | `generatorUc` | `m_acData.generatorUc` | `VehicleData.h:210` |
| `generatorUab` | `double` | `generatorUab` | `m_acData.generatorUab` | `VehicleData.h:211` |
| `generatorUbc` | `double` | `generatorUbc` | `m_acData.generatorUbc` | `VehicleData.h:212` |
| `generatorUca` | `double` | `generatorUca` | `m_acData.generatorUca` | `VehicleData.h:213` |
| `generatorIa` | `double` | `generatorIa` | `m_acData.generatorIa` | `VehicleData.h:214` |
| `generatorIb` | `double` | `generatorIb` | `m_acData.generatorIb` | `VehicleData.h:215` |
| `generatorIc` | `double` | `generatorIc` | `m_acData.generatorIc` | `VehicleData.h:216` |
| `gcbStatus` | `int` | `gcbStatus` | `static_cast<int>(m_acData.gcbStatus)` | `VehicleData.h:219` |
| `mcbStatus` | `int` | `mcbStatus` | `static_cast<int>(m_acData.mcbStatus)` | `VehicleData.h:220` |
| `loadCabinetStatus` | `int` | `loadCabinetStatus` | `static_cast<int>(m_acData.loadCabinetStatus)` | `VehicleData.h:223` |
| `transformerStatus` | `int` | `transformerStatus` | `static_cast<int>(m_acData.transformerStatus)` | `VehicleData.h:224` |
