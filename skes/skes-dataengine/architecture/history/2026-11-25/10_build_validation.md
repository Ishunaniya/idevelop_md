# 10 — 构建、测试与核验记录

## 一、构建入口及产物

SKES 根 `CMakeLists.txt` 定义包版本、引入 `skes-3rd-party`、`skes-apps` 等，再经 `skes-apps/CMakeLists.txt` 装配应用。应用 `CMakeLists.txt` 要求 C++17，`VEHICLE_FORKLIFT` 默认开启，版本加 `V` 注入 `METER_SOFT_VERSION`。构建依赖为 libev 4.33、nanomsg 1.1.5、SQLite 3.39.4、libuuid 1.0.3、OpenSSL 1.1.1 的 SKES CMake 包。应用携带 nanomsg 与 nlohmann JSON 3.11.3 头文件，链接库取自构建目标环境。

主程序、`sep.ini`、`run.sh` 和发布 profile 安装到 `apps/vehicleDataEngine`，工具放在 `tools/` 子目录，SQLite 和 libev 共享库放在包的 `lib/`。正式构建与打包按 SKES 根 `.gitlab-ci.yml`、`cmake/README.md`、`cmake/toolchain_aarch64.cmake` 执行。本机应用 `Makefile` 是被根忽略规则排除的 RK3576 快捷入口，完整命令和环境见 [工作区指南](../../../AGENT.md)。

| 层次 | 静态定义与实际证据 |
| --- | --- |
| CMake 主目标 | `CMakeLists.txt:55` 收集入口、核心和 CAN 工厂，叉车实现按 `VEHICLE_FORKLIFT` 追加。`CMakeLists.txt:111` 起声明主目标链接和版本定义。关闭叉车选项会移除车型绑定，当前源码没有注册其他量产车型。 |
| 配置与安装 | `CMakeLists.txt:195` 起安装主目标和工具，保持二者的目录分级。第 209 行起的叉车 profile 安装清单含五项，示例 `config.json` 在清单之外。测试回放可执行文件未注册安装。 |
| RK3576 实际动态依赖 | 临时 Makefile 产物用 `readelf -d` 读取 DT_NEEDED，含 `libev.so.4`、`libsqlite3.so.0`、`libssl.so.3`、`libcrypto.so.3`、`libuuid.so.1` 和 C/C++ 运行库。该产物没有单列 nanomsg 共享依赖或 RUNPATH。其 OpenSSL ABI 来自本机 SDK，正式 CMake 的包要求见上文。 |
| CI 与整包 | 根 `.gitlab-ci.yml` 使用串行 `-j1` 等待第三方构建顺序，检查 CMake 依赖来源，之后执行 CTest。发布阶段按 tag 校验版本并运行 `package`。Qt5 开发包由 CI 镜像安装。 |

| 测试或工具 | 操作入口 |
| --- | --- |
| CAN 去重 | `tools/can_dedup_unit_test.cc` 构建为独立可执行文件，直接运行。 |
| SQLite 存储 | `tools/persistent_state_store_test.cc`，Linux GNU/Clang 下注册 6 个 `persistent_state_*` CTest。 |
| SDK 指标 | `tools/stub_network_metric_test.cc`，CTest 有协议场景，Linux GNU/Clang 下另有 I/O 故障注入的 transport 和 recovery。 |
| 生产实现回放 | `tools/dataengine_safety_test.cc`，Linux GNU/Clang 且叉车启用时注册 `dataengine_*`，使用生产 .cc 并拦截 CAN 下发和 `clock_settime`。 |
| CAN 字段日志 | `tools/can_field_logging_test.cc` 为独立入口，当前 CMake 和本地 Makefile 均未注册。 |
| 台架工具 | `tools/skes_qt_bridge_tester.cc` 联调 Qt 桥，`tools/can_command_tester.cc` 提交 CAN 命令，`tools/can_data_generator.cc` 生成输入，`tools/test_network_query.cc` 查询 modem。 |
| UDP 辅助 | `tools/udp_client.cc` 为独立源码，当前应用 CMake 未建该目标。 |

## 二、2026-11-25 实际执行

| 验证项 | 结果及边界 |
| --- | --- |
| RK3576 本地 Makefile 主目标 | 用 `TARGET=/tmp/.../vehicleDataEngine` 输出临时产物。构建退出 0，`file` 确认为动态链接的 AArch64 ELF。GCC 报告若干既有未使用变量警告，见 [工单](11_核对与工单.md)。 |
| 主机 CAN 去重 | C++17 单独编译运行，1 个程序通过。 |
| 主机 CAN 字段日志 | 独立构建并直接执行，1 个程序通过。用临时数据库和启动计时替身，覆盖 SIGUSR1、首值和变化日志、短帧以及故障列表更新。 |
| 主机 ABI 静态断言 | 检查 `can_frame_t`、`CanMessage` 为 20 字节及各成员偏移，`ModbusFrame` 为 16 字节。交叉编译已生成 AArch64 程序，现场帧 ABI 仍需与生产发布端核对。 |
| 主机 SQLite | 使用主机 SQLite 库，6/6 场景通过。含尾部残留、串联对象、迁移重试、空白兼容和提交耐久性测试模型。 |
| 主机 SDK 指标 | 使用 SKES 仓库 nanomsg 1.1.5 的主机静态库，`protocol`、`transport`、`recovery` 3/3 通过。恢复场景的 Bad file descriptor 为测试注入。 |
| 主机生产实现回放 | 使用仓库 libev 4.33、nanomsg 1.1.5 和主机 SQLite/libuuid，按应用的链接配置单独构建，19 个场景以原测试入口通过。 |
| 主机带设备边界隔离的回放 | `one_touch_leveling`、`persistent_migration`、`persistent_runtime_failure` 3/3 通过。临时测试链接拦截 `/etc/localtime` 的 unlink/symlink、NTP 脚本 spawn 和 sysfs 背光 fopen。这些场景覆盖桥接和持久化行为，设备操作另行验证。 |
| 完整 SKES CMake/CTest、安装与板端 | 对临时 Git 归档尝试根 CMake 配置，在 SKES 根 `skes-ui/skes-main_default/CMakeLists.txt:51` 因本机缺失 Qt5 CMake 包退出。此配置未进入完整构建、CTest 或打包。板端操作未执行。 |

19 个原测试入口场景为 `platform`、`nano`、`utf8`、`vcu31b`、`wheel_angles`、`wheel_controls`、`pdo`、`time`、`counters`、`normal`、`status`、`maintenance`、`gps`、`persistent_fresh`、`persistent_db_unavailable`、`persistent_migration_invalid`、`persistent_migration_conflict`、`persistent_rfid_immediate`、`persistent_save_interval`。回放在生产应用目录作为工作目录读取 profile，持久化文件使用临时路径。三项额外隔离只在临时目录构建。

补充深读时，对上述 33 项主机验证再次执行，退出状态均为 0。其中 22 项为生产回放，另外 11 项为 CAN 去重/字段日志、SQLite 和 SDK 指标验证。

## 三、板端证据

CAN/Modbus 应同时确认端口、接线、标准/扩展位、DLC 及真实周期。PDO 使用进出各一侧抓帧、Qt 关联应答和 VCU 回读。时间问题观察系统 UTC、时区、NTP 服务、MCU RTC 与启动回灌。掉电跨重启检查 SQLite 行、磁盘、旧数据迁移和业务字段恢复。

[CAN 台架用例](../../../validation/叉车CAN帧测试用例.md) · [PDO 当前版本入口](../../../validation/叉车PDO参数读写测试用例.md) · [io_mng/MCU RTC 验收](../../../troubleshooting/time-sync/io_mng_mcu_rtc_sync_analysis.md)

## 四、生产回放的逐场景证据

`tools/dataengine_safety_test.cc:37` 的 `__wrap_clock_settime` 记录入参并可注入失败，`CanCommandServer_sendCanMessage` 将输出留在测试进程。`SubmitFrame` 调真实 CAN 状态解析，`ExpectNear` 容许浮点误差，`SendJson` 和 `BuildSkesFrame` 提供输入。`SendSkesRequestAndReceive` 用 inproc 模拟 Qt 一来一回，`WaitFor` 轮询条件，`RunCounterTimersUntil` 在主动推进事件循环时补充新鲜输入。`main` 按场景建独立路径及相应 fixture。

| 场景与入口 | 核对的断言或观察 |
| --- | --- |
| `platform` · `tools/dataengine_safety_test.cc:609` | 实际收取 0、1、0 三个值，确保平台属性唯一、类型为 int、值正确，稳态立即重复发布不发消息。首包日志确认全量属性为 258 项，与 [投影索引](14_状态模板字段索引.md#qt-周期属性投影) 的计数相同。 |
| `nano` · `tools/dataengine_safety_test.cc:646` | 普通订阅反复启动/停止，先注入类型错误和异常内容，再验证合法 DMS 更新与停止时间。 |
| `utf8` · `tools/dataengine_safety_test.cc:666` | 版本和 VIN 输入含异常字节时状态能序列化，后续合法帧仍抵达状态和推送。 |
| `vcu31b` · `tools/dataengine_safety_test.cc:687` | 校验 CAN0 方向、轮向、转向档全部组合及查询、差量推送。错通道、短帧和无关字节不更新这三项，行走电机帧也不会覆盖方向。 |
| `wheel_angles` · `tools/dataengine_safety_test.cc:808` | 校验 `0x360` 驱动轮转向角的多组小端值、0.1° 分辨率、短帧和错通道过滤，以及查询与周期投影仅使用 `steeringAngle`。 |
| `wheel_controls` · `tools/dataengine_safety_test.cc:847` | 比较 Qt 指令与 CAN 位映射、反馈读回、回中置位与取消，并覆盖持久化失败。 |
| `one_touch_leveling` · `tools/dataengine_safety_test.cc:278` | 通过 inproc 请求、查询和通知确认一键调平置位、主动撤销与到期恢复，以及周边持续位保持。 |
| `pdo` · `tools/dataengine_safety_test.cc:1003` | 检查读写门控、错误帧不入槽、重复帧、异步和超时竞争、读回值与读回/写阶段超时后的回滚口径。 |
| `time` · `tools/dataengine_safety_test.cc:1207` | 基于固定 TZ 验证 12/24 小时、非法日期、部分值用当前时钟补齐，以及系统设时失败回执。 |
| `counters` · `tools/dataengine_safety_test.cc:1230` | 30 s 有效期、错通道和短帧、恢复时不补过期区间，与钥匙/BMS 边沿切换。 |
| `normal` · `tools/dataengine_safety_test.cc:1275` | 有效输入下的 km/h 到里程、总/累计工时和三类 MCU 计数，保养公式与旧循环对照。 |
| `status` · `tools/dataengine_safety_test.cc:1318` | 空、损坏、数组、标量和已有键的在线标记文件都能重建为 JSON 对象。 |
| `maintenance` · `tools/dataengine_safety_test.cc:1334` | 显示工时与保养累计值分开，首次和后续节点、有限数值校验、大数推进及不可推进的失败。 |
| `gps` · `tools/dataengine_safety_test.cc:1387` | inproc GPS 正常更新、非法类型离线、恢复后停止供数，超过有效期清零定位和卫星状态。 |
| `persistent_fresh` · `tools/dataengine_safety_test.cc:492` | 新路径下建立数据库，默认里程与工时正确。 |
| `persistent_db_unavailable` · `tools/dataengine_safety_test.cc:167` | 不可打开数据库时状态/桥接初始化拒绝，旧 JSON 仍可读。 |
| `persistent_migration` · `tools/dataengine_safety_test.cc:450`、`tools/dataengine_safety_test.cc:554` | 准备旧数据后导入，校验旧文件清理、仪表设置与认证可在后续桥接操作和重新加载保留。 |
| `persistent_migration_invalid` · `tools/dataengine_safety_test.cc:476` | 损坏数据拒绝初始化，文件保留。 |
| `persistent_runtime_failure` · `tools/dataengine_safety_test.cc:228` | 运行中故障使里程和认证修改失败。恢复数据库后，重启仍读已提交值。 |
| `persistent_migration_conflict` · `tools/dataengine_safety_test.cc:201` | 已有数据库与新出现的不同旧文件相冲突，子进程重新初始化拒绝并保留该文件。 |
| `persistent_rfid_immediate` · `tools/dataengine_safety_test.cc:498` | 有效刷卡立刻可从数据库读取历史，时长起点为零。 |
| `persistent_save_interval` · `tools/dataengine_safety_test.cc:509` | 实际推进 ev timer，检查首次、周期保存及其之间的掉电值边界。 |

## 五、独立测试与联调工具函数

| 文件 | 入口与证据 |
| --- | --- |
| `tools/can_dedup_unit_test.cc` | `MakeFrame` 建样本，`Expect` 打印失败，`TestSameFrameInterval`、`TestExemptFrames`、`TestCapacityEviction` 分别验证周期、豁免和容量，`main` 汇总退出码。 |
| `tools/can_field_logging_test.cc` | `skesBridgeSendShutSoc` 在此为替身，`CaptureOutput` 合并 C/C++ stdout 捕获，`OneField` 断言一行及字段名，`main` 回放相同值、变化、信号切换、故障类型、BCM、BMS、RFID 和映射。 |
| `tools/persistent_state_store_test.cc` | `TemporaryDirectory` 与 `WriteFile` / `ReadFile` 准备、读取和销毁输入。`JournalCrashModel` 在构造/析构注册和恢复 VFS，`BeginCommit` 开始捕获，`Delete` 保存 journal 并记录是否要求同步目录，`SimulatePowerLoss` 仅在模型允许时复活删除。`CheckMigration` 验证完整解析与重试，`CheckCommittedStateSurvivesLostUnlink` 验证近期提交，`main` 按参数分发。 |
| `tools/stub_network_metric_test.cc` | `Check`/ `MakeFrame` 建断言和封包，`TestDecodeMetricFrame`、`TestRequestFrameMatchesSdkContract`、`TestParseBroadcastAcceptsSdkAndDocumentProtocolKeys` 核对线协议。`TestPlatformStateTracksDefaultPlatformAndTransportLoss` 与 `TestMonitorExpiresOnlyAfterTargetMetricsGoStale` 验证选择和失效。 |
| 同上，传输与恢复 | `InjectError` 和 `__wrap_nn_recv` / `__wrap_nn_send` / `__wrap_nn_socket` 定点注入错误。`MetricPeer` 管理 bind/close、收 `ExpectRequest`、发 `Send` 和构造 `Metric`，`StatusHistory::Add/Expect` 记录检查状态轨迹，`WaitFor` 提供期限。`TestTransportAndSdkRestart`、`TestSocketErrorsRecoverAndStopIsBounded` 由 `main` 分场景运行。 |
| `tools/can_command_tester.cc` | `PrintUsage` 覆盖通道、ID、字节参数。`main` 在本机命令端点绑定 PUB，等待订阅建立再发布一条 JSON。发送成功代表交给本地 socket，需在接收侧核对。 |
| `tools/can_data_generator.cc` | `main` 建两路 PUB，`GenerateCanData` 构造固定的一类兼容帧，`PublishCanData` 发送并打印，每秒重复。 |
| `tools/test_network_query.cc` | `CellularStatus` 构造默认结果，`QueryModem` 发一次请求，`ParseResponse` 生成诊断值，`main` 打印。工具有自己的解析和显示逻辑，生产显示走 [08](08_network_mcu.md)。 |
| `tools/udp_client.cc` | `main` 只调用 `SendUdpRequest`，向本机 UDP 地址发状态请求，接一条数据并解析 JSON。此源码未加入应用构建，等待没有独立超时。 |

### Qt 联调工具

| 函数入口 | 职责 |
| --- | --- |
| `tools/skes_qt_bridge_tester.cc:413` 至 `tools/skes_qt_bridge_tester.cc:448` | `NowMs`、`GenMsgId` 生成时间与消息标识，`BuildMsg` / `ExtractJson` 负责工具侧二进制封包和提取。 |
| `tools/skes_qt_bridge_tester.cc:461`、`tools/skes_qt_bridge_tester.cc:481` | `CreatePubSocket` / `CreateSubSocket` 建 relay 访问，收端设置超时。 |
| `tools/skes_qt_bridge_tester.cc:516`、`tools/skes_qt_bridge_tester.cc:554` | `WaitForFilterTablePost` 先证明当前状态流已可见，`VerifyNoResponseLoop` 验证原始 response 经 relay 回环后没有产生重复应答。 |
| `tools/skes_qt_bridge_tester.cc:631`、`tools/skes_qt_bridge_tester.cc:749` | `SendAndWait` 关联普通响应，`SendAndWaitPdo` 专门等待 PDO 结果，处理回显与回滚消息。 |
| `tools/skes_qt_bridge_tester.cc:827` 至 `tools/skes_qt_bridge_tester.cc:928` | `BuildVerifyPwd`、`BuildChangePwd`、`BuildGetAuthStatus`、`BuildFactoryReset` 生成认证动作。`BuildCtrlInt`、`BuildPulse`、`BuildCtrlDouble` 构造属性写入，`IsHeightAddressProperty` 判定使用浮点口径的高度地址字段，`BuildQuery` 构造读取。 |
| `tools/skes_qt_bridge_tester.cc:943` 至 `tools/skes_qt_bridge_tester.cc:1187` | `SignalHandler` 停止订阅，`RunSubscribe` 观察周期消息，`PrintUsage` 给出命令，`main` 解析参数、选择协议路径并回收 socket。 |

全部函数可按起止行在 [源码函数索引](12_源码函数索引.md) 定位。工具协议、真实 VCU 应答与设备副作用仍按对应台架用例验证。

生命周期辅助函数也参与断言环境。`TemporaryDirectory::File` 拼接路径，`~TemporaryDirectory` 清理测试数据，`~JournalCrashModel` 恢复原 VFS。`MetricPeer::Bind` 和 `MetricPeer::Close` 支撑模拟对端重启，`~MetricPeer` 复用 Close，拷贝构造和 `operator=` 被删除以维持 socket 单所有者。
