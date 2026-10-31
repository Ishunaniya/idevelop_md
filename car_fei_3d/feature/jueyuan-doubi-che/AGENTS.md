# car_fei_3d 项目说明：绝缘斗臂车监控与作业统计

## 项目位置与用途

- 源码仓库：`/home/tronlong/lyp/code/car_fei_3d`。当前文档目录：`/home/tronlong/lyp/perCode/idevelop_md/car_fei_3d/feature/jueyuan-doubi-che`；源码与文档分开存放。
- 分析基线：`origin/feature/jueyuan-doubi-che`，完整提交 `43d56cb63a57d7643efbd706e79969c3bbe2b1a6`，提交日期 `2026-10-26 09:59:18 +0800`。本地 origin 跟踪引用在 2026-10-31 固定，未执行远端 fetch，不声称是服务器最新状态。
- 本分支面向绝缘斗臂车，保留车辆、终端、环境和视频界面，增加动作／支腿状态、车身水平、载荷、风速风向、根窗口作业统计与 ONVIF 云台。实时状态由后台线程订阅 50001 并投递给主线程解析；统计、持久化和页面导航均有本分支专门实现。
- 本目录的源码入口、字段、状态机、构建与风险详解见 [car_fei_3d_源码全面分析.md](car_fei_3d_源码全面分析.md)。修改数据接口、页面导航、视频、告警、持久化，或排查现场问题时，按该文第五章查模块、第八章查构建、第九章查字段、第十一章查现场排障。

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
| `HmiWorkStatsEcho.*` | 单调时钟、统计快照与 tmp／永久 JSON 写入 |
| `PtzBridge.*`、`OnvifPtzController.*` | QML 到 SOAP／HTTP 云台控制 |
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

- 默认主页 `HMI/MainPage.qml`，单路车前视频；MainPage2 是保留文件。主页到底层保留，进入子页 push，子页间 replace，返回主页 pop；pageActive 控制部分刷新。
- `VehicleData::startStatusSubscribe()` 后台 std::thread 阻塞订阅 50001，通过 queued invokeMethod 回 UI 线程解析。线程 detach，没有停止／join；3 秒定时器只更新网卡 IP，不定时读状态文件。
- 风速风向、水平和部分报警优先用完整路径字段；`can_oilPressure` 覆盖主页油压。急停 raw=0 表示按下，起升 raw=0 表示起升；支腿虚腿显示由“起升且任一垂直未到位”在界面计算。
- 作业统计由 `main.qml` 根窗口监听数据；起升 0→非起升时次数加 1并结算小时数，当前次数无需再除 2。计时使用 HmiWorkStatsEcho 的 steady_clock；断流不会自动停止计时。
- HmiWorkStatsEcho 启动先读固定永久 JSON，再写 tmp 三行文件；JSON 缺失或坏会创建全零。QML 优先 tmp，其次 HmiWorkStats LocalStorage，再次车端字段。根窗口先以 null 初始化时，即使无存储也会以零锁定，后续车端值不会补种。
- `/tmp/hmi_work_stats.txt` 三行是次数、本次小时、总小时；永久路径 `/root/car_fei_3d/data/hmi_work_stats.json`，首次快照立即刷、此后约 3 秒刷。不是原子持久化，进程重启不恢复完整进行中会话。
- `PtzBridge → OnvifPtzController` 是主页实际控制链；main 固定摄像头 IP/80 与凭据，独立于 RTSP 配置。同步 curl 每请求最长约 15 秒，可阻塞 UI；旧 Dialog 中仍存在 cameraControl 引用，应与新链区分。
- 统计显示依赖每条数据都 restart 的单次 500ms 定时器；持续更高频消息可能推迟同步。设置页含空维保库插入四条演示记录的分支，须前序字体初始化成功并执行到该分支；当前缺失id可能先中断初始化。车辆页不会自动插入。
- VideoUrl 小窗优先 previewUrl，否则把 subtype=0 改成 subtype=1。终端页 5555 只记录消息，显示以 VehicleData 属性为准；车辆页／终端页使用固定字号。
- `CAR_FEI_DROP_CACHES_ENABLE` 默认为关；旧 DISABLE 优先，INTERVAL_MS 仅正整数生效。该诊断写入不是已验证的黑屏修复方案。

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
| `tcp://127.0.0.1:50001`、`:6666`、`:5555` | 分支／页面的三个独立 nanomsg 端口 |

## 维护与排查要点

- 修改字段时联查生产者格式、`parseJson()`、成员类型／getter／Q_PROPERTY 和实际活动页面。短键扁平化会覆盖同名叶子；缺字段保留旧值；普通 toDouble 不兼容数值字符串。
- 四个 uint8_t 开关被 reinterpret_cast 为 int 引用赋值，存在越界及对齐／别名风险。排查状态错乱先检查这条路径。
- `checkForAlarms()` 只有定义／声明，没有接入实时更新调用；阈值与网络地址保存只落本地库，没有确认的检测／系统配置消费者。
- PingThread 仅在摄像头 IP 从可达转为不可达时 SIGKILL 自身；先不通与先通后断不同。CppNanoMsg 接收线程无停止／join，切页需观测生命周期。
- SystemInfo 每 10 秒同步执行 bash 命令；IP 查询同步 popen；SQLite 和部分控制也在主线程。定时器周期不等于处理完成周期。
- 油量条高度固定，缩放逻辑已注释；电源车数值追加 %，另外两分支追加 L，没有比例／容量换算。
- GPS 串口仅匹配 GPGGA，未做校验和、定位质量或度分→十进制度转换；页面常用消息模型坐标，应先识别实际来源。
- 现场先固定进程 cwd、exe、Git/ELF 版本、外部服务、原始消息和日志，再分层判断。程序存在、端口打开、信号触发、记录写入均不能独立证明物理功能正常。

## 构建与核验范围

- 主工程使用 qmake、Qt Quick／Concurrent／SerialPort、C++11，并链接 nanomsg 与海康库；还需要 nlohmann JSON 头文件、QML Controls／Layouts／LocalStorage／VirtualKeyboard／Multimedia 运行模块。
- 本分支额外依赖和实际构建注意事项见详细分析第八章。QtMultimedia 6.0 与旧 5.15 import 混用需目标 Kit 加载验证。CONFIG static 不是完全静态链接的证据。
- `-L./` 对离源构建的位置敏感；部署应包含磁盘 QML/JS、固定路径图片、data、字体与第三方库，qmake 默认目标安装并不覆盖全部运行文件。
- 本说明来自固定提交源码分析、资源／JSON一致性检查及详细分析12.3/12.4记载的历史隔离探针；未执行完整交叉编译、设备运行、视频／云台／总线验证。当前仓库未见独立自动测试套件。


## 修改约定与验证

- 字段变更联查发布者、parseJson、存储类型/getter/Q_PROPERTY与活动QML；完整96属性及状态语义只维护在[报告第九章](car_fei_3d_源码全面分析.md#九接口设计规范)，逐条赋值顺序见附录B。
- 保留中文、单位、合法零与低电平状态语义；缺失、异常类型、NaN和过期分别处理。源码现有缩进/CRLF保持一致，中文使用UTF-8。
- 新C++文件同步SOURCES/HEADERS，内嵌资源同步qml.qrc，部署另查磁盘/绝对路径；DISTFILES及.gitignore都不能代替运行依赖清单。相关Qt信号优先使用function onXxx形式，销毁/异步回调先确认对象有效。
- 发布/订阅、socket关闭、阻塞接收退出、worker等待和QObject生命周期一起检查；高频回调避免加入重复日志、同步shell、数据库查询和昂贵创建。
- 用户库、档案、统计和摄像头配置用可丢弃副本验证；更换厂商库记录来源、架构及兼容结果。保留生成物与资产跟踪边界，任务差异只包含实际需要的文件。
- 字段/统计/数据库/视频PTZ/部署的回归范围见[11.1](car_fei_3d_源码全面分析.md#111-按改动选择回归范围)；静态JSON/QRC核查脚本在第十一章“场景七”；排障命令、判读和处理后验收在[11.2～11.15](car_fei_3d_源码全面分析.md#112-现场排障入口)。
- C++变更在匹配Qt/目标依赖中构建，QML使用同版本工具并结合上下文解释诊断；媒体/串口/EGLFS和掉电结果必须分别记录实测范围。仓库没有统一make test/CTest入口，不以保存二进制代替本次构建或运行。
- 收尾记录改动模块、实际执行检查、未执行项及原因；接口/统计格式/数据库/路径变化同步报告，提交前核对文档仓库和源码仓库各自差异。

旧目录维护指南的长表、输入样例、配置/数据库契约、页面差异与历史验证已并入同目录报告；旧目录保持删除，不创建参考副本。源码固定基线及历史测试范围见报告开头和12.5迁移表。
