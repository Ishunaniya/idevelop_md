# car_fei_3d 项目说明：四组柜体电源监控

## 项目位置与用途

- 源码仓库：`/home/tronlong/lyp/code/car_fei_3d`。当前文档目录：`/home/tronlong/lyp/perCode/idevelop_md/car_fei_3d/four_unit`；源码与文档分开存放。
- 分析基线：`origin/four_unit`，完整提交 `d07d5909cf5e82886b7c38cc3ac6b2b9c9e97949`，提交日期 `2025-08-13 01:19:22 +0000`。本地 origin 跟踪引用在 2026-10-31 固定，未执行远端 fetch，不声称是服务器最新状态。
- **本提交四个开关成员和属性声明缺失，原解析函数无法编译；以下描述为代码设计与待修复路径。**
- 本分支将电源监控主页扩展为 G01 负载出线柜、G02 变压器出线柜、G03 发电机进线柜和 G04 市电进线柜的四柜展示。周期数据由 Qt 主线程每 3 秒逐项请求 UDP 9001，主页另有 6666 的 nanomsg 消息更新仪表；四柜布局不代表四套独立采集模型。
- 本目录的源码入口、字段、状态机、构建与风险详解见 [car_fei_3d_源码全面分析.md](car_fei_3d_源码全面分析.md)。修改数据接口、页面导航、视频、告警、持久化，或排查现场问题时，按该文第四至八节联查对应源码。

## 技术与名词

| 名词 | 含义 |
| --- | --- |
| Qt Quick／QML | 声明式车载界面；根窗口为 1280×800，页面按固定尺寸布局 |
| qmake／car_fei.pro | 主构建入口；默认目标名由工程名生成，设备实际 ELF 版本应单独记录 |
| VehicleData／dataUpdated | JSON 到 Q_PROPERTY 的模型；信号不保证值新鲜或完整 |
| vehicleDataEngine | 注释中提到的外部数据服务，实现不在本仓库 |
| nanomsg | QML 的本机消息通道；实时模型使用的通道依本分支说明 |
| CAN／Modbus | 数据生产者侧车辆总线／寄存器协议；本项目主要消费 JSON |
| RTSP／PTZ | 视频流／摄像头云台控制，网络和认证需分别验证 |
| LocalStorage／SQLite | 告警、维保、设置等本地存储，受运行 cwd 影响 |
| GCB／MCB | 发电机／市电开关字段名，物理状态极性依实际协议 |

## 主要文件与职责

| 路径 | 职责 |
| --- | --- |
| `main.cpp`、`main.qml` | 对象初始化、QML 注册、磁盘入口与导航 |
| `VehicleData.cpp/.h` | 接收实时数据、扁平化 JSON、模型属性和网络 IP |
| `CppNanoMsg.cpp/.h` | QML 可调用 PUB/SUB，接收线程和消息信号 |
| `HMI/` | 主页、车辆、终端、告警、设置及复用控件 |
| `RecordVehicle.*`、`TerminalData.*` | 车辆／终端档案 JSON |
| `SystemInfo.*`、`FileReader.*` | 系统命令采样、文件访问 |
| `GPSReceiver.*`、`PingHelper.h` | 串口 GGA、摄像头 ping 和进程退出条件 |
| `VideoUrl.*`、`CameraHkController.*` | 视频 URL／海康 SDK 旧控制；旧控制入口关闭 |
| `AlarmDatabaseHandler.*` | 告警信号桥，不直接写 SQL |
| `HMI/AlarmDatabase.js` | 当前使用的告警 SQLite；根目录同名 JS 为另一版本 |
| `HMI/maintenanceDatabase.js`、`AlarmThresholdManager.js`、`NetworkIPManager.js` | 维保、阈值和 IP 文本数据库 |
| `data/`、`can_config.json`、`modbus_config.json` | 部署档案、状态种子、视频和采集配置资料 |
| `qml.qrc`、图片字体、`*.so`、`HCNetSDKCom/` | 编译内嵌资源和第三方运行依赖 |
| `playercontroller.*`、`qml_gstreamer.pro` | 旧播放器方向，不能作为当前主工程完整入口 |

## 本分支的业务与数据条件

- 默认主页是 `HMI/MainPage.qml`；G01=负载出线柜、G02=变压器出线柜、G03=发电机进线柜、G04=市电进线柜，分别关联 loadCabinetStatus、transformerStatus、gcbStatus、mcbStatus。
- 周期更新的文件分支在 `#if 0` 内，实际每 3000ms 在主线程调用十个 UDP 查询：vehicleStatus、sensorValues、chassisInfo、latitude、locationStatus、longitude、networkCard1DataUsage、networkCard1Signal、networkCard2DataUsage、networkCard2Signal。
- UDP 服务为 `127.0.0.1:9001`；每项接收超时 2 秒、最多 1023 字节，十项连续超时会造成约 20 秒接收等待。应答必须是 JSON 对象，纯数字根值会被拒绝。
- 启动读 `/tmp/realtime_status.json` 不等于持续从文件刷新；改文件后没有同步改 UDP 服务，不能用来证明周期链路有效。
- 主页面另订阅 6666，以中文指标直接更新仪表；UDP 模型也会更新仪表，需要识别覆盖顺序。
- 四个柜体共享一套 ACData；UI 将开关值 0 画为绿色，物理断合语义须核对控制器协议。
- 构造器没有完整初始化数值成员，启动 JSON 必须核对完整性。设置页空维保库会写演示数据，终端页 5555 会直接改 GPS 文本。

## 启动、接口与文件

1. `main()` 创建 Qt 应用、设置键盘和背光、启动 PingThread，配置图形格式与字体，再构造 GPS、档案、视频源和数据对象。
2. 缺少 `/tmp/realtime_status.json` 时从 `/root/car_fei_3d/data/realtime_status.json` 尝试复制；加载启动值后暴露上下文模型。
3. `engine.setOfflineStoragePath("./")`，实际 `engine.load(QUrl::fromLocalFile("main.qml"))`。运行工作目录需要含完整 QML/JS/data 及数据库写权限；固定路径仍要求 `/root/car_fei_3d` 有相应资源。
4. 根窗口监听告警桥信号并调用 HMI 数据库 JS，进入事件循环。读取 JSON／数据库后页面显示，需要区分解析、属性通知和实际设备状态。

| 路径／接口 | 用途 |
| --- | --- |
| `data/sources.json` | VideoUrl 和 PingThread 启动时读取；相对 cwd |
| `/root/car_fei_3d/data/vehicleRecord.json` | 车辆档案 |
| `data/terminal_info.json` 与部署目录同名文件 | main 与终端页分别读取 |
| `/tmp/realtime_status.json` | 启动状态，本分支后续数据源见上文 |
| `/tmp/SensorStatus` | 终端页约 3 秒读取一次独立状态 |
| `Databases/` | LocalStorage 逻辑库文件，不以样例数据库证明生产数据 |
| `/dev/ttyS9` | GPGGA 串口，9600/8N1，300 秒失效判断 |
| `127.0.0.1:9001` UDP | VehicleData 查询函数，本分支是否实际周期使用见上文 |
| `tcp://127.0.0.1:6666`、`:5555` | 主页与终端页辅助nanomsg订阅；本分支周期模型走UDP9001 |

## 维护与排查要点

- 修改字段时联查生产者格式、`parseJson()`、成员类型／getter／Q_PROPERTY 和实际活动页面。短键扁平化会覆盖同名叶子；缺字段保留旧值；普通 toDouble 不兼容数值字符串。
- 本提交 cpp 使用四个开关，但 ACData 没有这些成员，头文件也未导出对应 Q_PROPERTY／getter，存在构建阻断；补齐后仍需避免 int 引用强转单字节成员。wlan0IP/wlan1IP 查询 wlan 名称，但采集列表只有 usb0/usb1，通常显示 0.0.0.0。
- `checkForAlarms()` 只有定义／声明，没有接入实时更新调用；阈值与网络地址保存只落本地库，没有确认的检测／系统配置消费者。
- PingThread 仅在摄像头 IP 从可达转为不可达时 SIGKILL 自身；先不通与先通后断不同。CppNanoMsg 接收线程无停止／join，切页需观测生命周期。
- SystemInfo 每 2 秒同步执行 bash 命令；IP 查询同步 popen；SQLite 和部分控制也在主线程。定时器周期不等于处理完成周期。
- 油量条高度固定，缩放逻辑已注释；电源车数值追加 %，另外两分支追加 L，没有比例／容量换算。
- GPS 串口仅匹配 GPGGA，未做校验和、定位质量或度分→十进制度转换；页面常用消息模型坐标，应先识别实际来源。
- 现场先固定进程 cwd、exe、Git/ELF 版本、外部服务、原始消息和日志，再分层判断。程序存在、端口打开、信号触发、记录写入均不能独立证明物理功能正常。

## 构建与核验范围

- 主工程使用 qmake、Qt Quick／Concurrent／SerialPort、C++11，并链接 nanomsg 与海康库；还需要 nlohmann JSON 头文件、QML Controls／Layouts／LocalStorage／VirtualKeyboard／Multimedia 运行模块。
- 本分支额外依赖和实际构建注意事项见详细分析第六节。QtMultimedia 6.0 与旧 5.15 import 混用需目标 Kit 加载验证。CONFIG static 不是完全静态链接的证据。
- `-L./` 对离源构建的位置敏感；部署应包含磁盘 QML/JS、固定路径图片、data、字体与第三方库，qmake 默认目标安装并不覆盖全部运行文件。
- 本说明来自固定提交源码分析、资源／JSON 一致性检查及详细分析第九节列出的隔离探针；未执行完整交叉编译、设备运行、视频／云台／总线验证。当前仓库未见独立自动测试套件。

## 整车配套与分支复核

- 本分支实际声明71项Q_PROPERTY，完整名称/类型/getter见[附录D](car_fei_3d_源码全面分析.md#附录-d全部公开属性与getter契约)；不能套用斗臂车96属性字典。
- 共用模块逐文件比较、车型专属边界及整车接入步骤见[第十节](car_fei_3d_源码全面分析.md#十整车关系与共用模块复核)。消息/GPS/Ping等相同不等于统计、视频或窗口实现相同。
- 修改约定：保留字段大小写、单位、状态极性及源文件换行；新增C++/资源分别同步.pro与qrc，部署另查磁盘文件。运行数据用副本验证，线程退出联查socket、worker及QObject寿命。
- 变更后按本分支第八节选择断流、切页、数据库、媒体及部署回归，分别报告静态检查/构建/设备验证范围。旧报告历史探针不能写作本次重跑。
