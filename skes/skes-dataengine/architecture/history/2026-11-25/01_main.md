# 01 — 入口、启动和退出

## 一、文件职责

`sep.ini:1` 注册 `vehicleDataEngine`、启用 SEP 并将入口指向 `run.sh`。`run.sh` 切到脚本目录后 exec 主程序，转发位置参数。任一日志标志 `/tmp/vde_log_enable` 或脚本同目录 `vde_log_enable` 存在时，stdout/stderr 追加至 `/tmp/vehicleDataEngine.log`。否则重定向到 `/dev/null`。脚本标志在启动时检查，CAN 字段日志可在进程运行后通过 SIGUSR1 切换。

SKES 根 `skes-scripts/skes-sepd.sh:92` 的 `check_proc_exists` 依次尝试多种进程查找。`run_sep_once` 使用 `flock -x -n` 异步拉起，锁名由启动命令的 basename 决定。`run_seps` 扫描应用目录和 `sep.ini`，读取 `cmd`、`param` 和 `enabled`，进入应用目录后调用入口。外层 `run` 每 5 s 扫描一次。见 SKES 根 `skes-scripts/skes-sepd.sh:113`、`skes-scripts/skes-sepd.sh:119`、`skes-scripts/skes-sepd.sh:154`。

## 二、逐入口核对

| 入口 | 行为 |
| --- | --- |
| `main.cc:68` `LoadProfile` | 打开、解析 JSON，文件或解析失败返回空。 |
| `main.cc:84` `LoadStringArray` | 验证数组类型、元素数量和非空字符串。显式 CAN URL 允许 1–8 路，Modbus 最多 4 路。 |
| `main.cc:113` `TcpProbeReachable` | 非阻塞 TCP connect，EINPROGRESS 时 poll 并读取 SO_ERROR。 |
| `main.cc:146` `NetworkProbeThread` | 探测 8.8.8.8:53，连接等待预算 1000 ms，每次完成后按条件变量等待最多 5 s，写共享原子值。 |
| `main.cc:157` `InitSensorStatusToFile` | Modbus 启用且装配成功时，把配置中的传感器键初始化为 0。 |
| `main.cc:167` `EnsureVehicleDataFileExists` | 尝试从 profile 模板覆盖运行目录文件。打开失败记录日志后返回，调用者继续尝试读目标文件。 |
| `main.cc:195` `BootMs` | 进程启动锚点的单调毫秒数。 |
| `main.cc:201` `ShutdownSignalCallback` | libev 信号回调令循环退出。 |
| `main.cc:206` / `main.cc:213` | `MarkGpsOffline` 清空并标记离线。TCP 探测线程创建失败时，`MarkNetworkOffline` 同时复位可达状态和蜂窝格缓存。 |
| `main.cc:221` `main` | 首个位置参数覆盖 profile。装配及退出顺序见下节。 |
| `main.cc:565` `InitializeSocket` | GPS SUB 订阅全部，接收超时 250 ms。 |
| `main.cc:589` `LocationReceiverLoop` | 有效非全零坐标置 1；全零、解析回退或超过有效期置 3。非超时类接收错误使线程离线退出。 |
| `main.cc:628` `ParseLocationMessage` | 解析 `location_info`，要求纬经度齐全、有限且在地理范围，拒绝负卫星数，异常返回空结构。 |

## 三、装配与回收

1. 读取 profile，注入 CAN 配置、通道与相同帧限频。缺省限频关闭，配置范围 0–1000 ms。加载状态模板并在构造状态管理器时恢复掉电数据，平台状态清零。见 `main.cc:221` 至 `main.cc:275`。
2. 可选 Modbus 加载配置和装配 watcher。注册超时检查及计时/保存。启动 CAN 命令服务，创建车型处理器，先注册其收帧回调，再创建、初始化并启动显示桥。见 `main.cc:277` 至 `main.cc:392`。
3. 启动普通消息和告警订阅，再启动 SDK 指标客户端、准备 GPS socket、启动 CAN 接收并等待本地初始化结果。常规订阅、告警订阅、CAN 接收启动失败返回退出。GPS、SDK 指标、TCP 探测、蜂窝和 MCU 查询可降级。见 `main.cc:394` 至 `main.cc:539`。
4. 注册 SIGINT/SIGTERM watcher，进入 ev_run。退出先停查询线程和探测/GPS，再停止并 join CAN，随后注销帧回调，关闭各订阅、显示桥、车型处理器、CAN 命令 watcher 和 Modbus 通道。见 `main.cc:444` 和 `main.cc:541`。

## 四、需要区分的失败

| 阶段 | 失败与回收 |
| --- | --- |
| profile / 状态库 | 空 profile、超范围限频与错误 CAN 地址列表提前返回 -1。状态管理器构造异常被捕获，日志区分实时状态初始化失败。 |
| 可选 Modbus | 打开后必须有有效生产映射和合法 URL，任一通道装配失败由加载/通道层返回，主流程返回 -1。 |
| CAN 命令、车型工厂及显示桥 | 任一必需实例装配失败返回 -1。创建失败时回收已开启的 CAN 命令服务和 Modbus，回调已注册时先注销。显示桥 start 失败时显式调用桥 stop。 |
| 普通/告警订阅 | 任一 Start 失败返回 1。告警失败先停止已启动的普通订阅，后续回收显示桥、车型处理器与主循环资源。 |
| CAN 接收 / GPS | CAN 本地初始化失败通过通用退出分支清理并返回 1。GPS socket 或线程创建失败登记离线，主循环继续。 |
| 状态探测 | SDK 平台线程、网络探测、modem 和 MCU 查询失败不阻断核心装配。各模块自有重试/状态规则见 [08](08_network_mcu.md)。 |
| 正常退出 | 信号 watcher 注销后执行 `stop_all`，主程序返回 0。后台查询线程先停，等 CAN 接收线程终止后才撤掉车型回调。 |

- profile 的 `LoadProfile` 处理文件和 JSON 语法异常，后续部分 `profile.value` 直接取预期类型。类型不匹配时从相应装配路径定位，见 [核对工单](11_核对与工单.md)。
- 状态模板复制与 SQLite 初始化是不同步骤。模板缺失时进程是否继续取决于现有目标文件能否加载，以及掉电数据库能否初始化。
- GPS 使用 `steady_clock` 和 30 s 有效期，接收超时仅负责定期唤醒。坐标处理和时间行为的已执行场景见 [回放记录](10_build_validation.md)。

## 五、跨线程上下文

| 数据 | 所有权与读取时点 |
| --- | --- |
| `g_boot_t0` | `main` 起始处设置，随后供各日志的 `BootMs` 读取，衡量本进程启动后经过时间。 |
| `g_can_config_path`、`g_can_channel_num`、`g_can_urls`、`g_can_same_frame_dedup_interval_ms` | `main` 写完后才启动 CAN 线程，处理循环按该快照装配。 |
| `g_gps_running`、`rtms_gps_status` | 生命周期开关与值分开，使用原子变量。正常路径由状态管理器写位置结构和 JSON 快照。临时无管理器路径下，`g_location` 受 `g_mutex` 保护。 |
| `g_network_probe_running`、`g_network_signal` | 前者用于退出，后者缓存 TCP 可达状态。停止可打断周期等待，进行中的 connect/poll 按本次超时结束。 |
| `ClientManager`、车型处理器与桥接器 | 主栈持有。libev userdata 指向 `ClientManager`，CAN 线程持有指向车型处理器的回调副本，按停止顺序保证被指向对象存活。 |

GPS 状态有两类失效路径。收到无法使用的定位消息时，解析返回空坐标并在这次回调置离线。已在线后完全停止收包，由周期唤醒检测最后一条有效坐标的年龄。允许经纬度中单项为零，全零视为离线。见 `main.cc:589`、`main.cc:628`。
