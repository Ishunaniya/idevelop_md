# 06 — i.MX6ULL 外挂模组拨号

生产版本 `1.25.1`。主控 Linux 发现同一 USB 拓扑的串口和网卡，拨号线程和状态请求中的 APN 查询共用 `AtSession`。环境变量以 `RTMS_MODEM_*` 覆盖平台默认配置。本章行号对应生产基线 `1eb5dd83`，板卡背景见 [既有板卡走读](../../../../imx6ull/IMX6ULL_MODEM_MNG_源码分析.md)。

## 状态与恢复

| 状态 | 主要工作 |
| --- | --- |
| `POWER_ON` / `CONFIGURE_USB` | GPIO 上电、尝试驱动绑定、按 USB 拓扑探测 AT 和数据网卡。见 `imx6ull/dial/imx6ull_dialer.cpp:1227`、`imx6ull/dial/imx6ull_dialer.cpp:1247`。 |
| `WRITE_TO_MODEM` / `WAIT_REGISTRATION` | 关闭回显后检查 `CPIN` 和 `CEREG`，在约 120 秒注册等待窗内轮询。`RTMS_MODEM_APN` 非空且校验通过时写 CID 1，`RTMS_MODEM_PDP_TYPE` 可选 `IP`、`IPV6` 或 `IPV4V6`，默认 `IPV4V6`。未配置 APN 时沿用模组上下文。`usbnet` 配置拒绝只记诊断，PDP 启动拒绝进恢复。见 `imx6ull/dial/imx6ull_dialer.cpp:919`、`imx6ull/dial/imx6ull_dialer.cpp:1308` 至 `imx6ull/dial/imx6ull_dialer.cpp:1463`、`imx6ull/dial/imx6ull_dialer.hpp:108` 至 `imx6ull/dial/imx6ull_dialer.hpp:136`。 |
| `CONFIGURE_NETWORK` | 查询 QNETDEVCTL，必要时回退到 QNETDEVSTATUS。PDP 连通且网卡出现后运行 DHCP，等待 IPv4 和默认路由后进探测阶段。见 `imx6ull/dial/imx6ull_dialer.cpp:1467`。 |
| `CHECK_CONNECTION` / `SUCCESS` | 验证主机路径，成功时公布接口，清空 `dial_failure`，随后周期复查。见 `imx6ull/dial/imx6ull_dialer.cpp:1535`、`imx6ull/dial/imx6ull_dialer.cpp:1758`。 |
| `RECOVER_PDP` / `RECOVER_CFUN` / `RECOVER_HARDWARE` | 在 DHCP/路由、数据链、PDP、注册、SIM、AT、USB 等故障分类后选择层级。动作有重试、退避与冷却时间。见 `imx6ull/dial/imx6ull_dialer.cpp:990`、`imx6ull/dial/imx6ull_dialer.cpp:1628` 至 `imx6ull/dial/imx6ull_dialer.cpp:1756`。 |
| `CONFIG_ERROR` / `LIST_OPERATOR` / `SELECT_OPERATOR` / `FAILURE_RETRY` | 配置错误写诊断原因，手动选网进配置错误，延迟重试用单调截止时间进入预设的后继状态。见 `imx6ull/dial/imx6ull_dialer.cpp:1777` 至 `imx6ull/dial/imx6ull_dialer.cpp:1801`。 |

恢复日志中的 L1 是 DHCP，L2 是 PDP，L3 是 CFUN，L4 是硬件恢复。主机侧这些标签与 QuecOpen 的同名 L 档各自对应其状态机。设备 LED 封装见 `imx6ull/led/imx_led.hpp`，本基线的拨号器 LED 调用位于注释。板端证据从上电、串口探测到网卡、路由和外网按顺序采集。

`imx6ull/dial/imx6ull_dialer.cpp:133` 的默认策略给 DHCP、PDP 和 AT 失败各设 3 次预算，DHCP 获取窗为 20 秒，CFUN 和硬件冷却为 600／900 秒。具体动作时刻还取决于故障分类、前置 I/O 的耗时和重试计数。

状态查询中的 APN 另有取样路径。`imx6ull/dial/imx6ull_dialer.hpp:398` 在已有长度至少 5 的 APN 时沿用缓存，否则经过已确认 AT 口的就绪检查，以共享会话查询 `CGDCONT`。因此 38001 应答耗时可能包含 APN 查询。见 `nanomsg_process.cpp:1281`、`imx6ull/dial/imx6ull_dialer.hpp:228`。

## 生产编译单元核对

`MCIMX6Y2CVM08AB` 交叉构建的 `compile_commands.json` 中，`modem_mng` 目标包含以下 7 个平台专用 `.cpp`。另见 [公共生产编译单元核对](11_核对与工单.md#公共生产编译单元核对) 和 [构建与验证](10_build_validation.md)。

| 编译单元 | 生产入口、分支与结果 |
| --- | --- |
| `imx6ull/main.cpp` | `main()` 初始化日志、构造 `Imx6uDialer`，并将有效的 `RTMS_MODEM_INITIAL_DIAL_TIMEOUT_SECONDS` 十进制整数 `0` 至 `86400` 传给 `runModemService()`。缺省或非法值沿用 `0`，即持续等待首接口。版本文件写入失败记日志后继续。服务启动时绑定 PUB `48001` 和 REP `38001`，任一初始化失败返回 `-1`。读取 `/etc/config/config.json` 的 `C020102` 后启动拨号线程，首次接口回调更新请求处理器和流量观察接口。等首接口超时或拨号线程提前退出时返回 `1`，正常停止返回 `0`。见 `imx6ull/main.cpp:10` 至 `imx6ull/main.cpp:40`、`imx6ull/service/modem_service.hpp:43`、`imx6ull/service/modem_service.hpp:84` 至 `imx6ull/service/modem_service.hpp:190`。 |
| `imx6ull/dial/imx6ull_dialer.cpp` | 服务线程入口 `dial_loop()` 先枚举已有拓扑。IPv4、默认路由和绑网卡 TCP 均通过时写 `/tmp/dial_success`，经 `CONFIGURE_USB` 确认 AT 口后进入 `SUCCESS`。上次运行标记存在且此次探测失败时请求先下电再启动。常规拨号以 CEREG `1` 或 `5` 推进到 PDP，配置拒绝进 `CONFIG_ERROR`。网络检查缺少 IPv4 或默认路由时先重做 DHCP，超过预算转 PDP 恢复。具备本地网络条件后连续 5 次 TCP 探测失败则归 `DATA_PATH`，同样进 PDP 恢复。成功分支调用接口回调并清理失败状态。见 `imx6ull/service/modem_service.hpp:138`、`imx6ull/dial/imx6ull_dialer.cpp:1090` 至 `imx6ull/dial/imx6ull_dialer.cpp:1135`、`imx6ull/dial/imx6ull_dialer.cpp:1283`、`imx6ull/dial/imx6ull_dialer.cpp:1341` 至 `imx6ull/dial/imx6ull_dialer.cpp:1413`、`imx6ull/dial/imx6ull_dialer.cpp:1535` 至 `imx6ull/dial/imx6ull_dialer.cpp:1623`、`imx6ull/dial/imx6ull_dialer.cpp:1769`。 |
| `imx6ull/at/at_channel.cpp` | `sendATCommand()` 通过共享会话发指令，显式端口路径先调用 `setPort()`，再调用 `transact()`，两次调用各自持锁。切换端口关闭旧 fd，事务以非阻塞、raw 115200 配置打开设备，清理已有输入后写入。写入和读取各自计算截止时间。终止响应原样返回，`responseOk()` 要求有 `OK` 且没有 `ERROR`。打开、清理、写入或读取失败，以及读到截止时间仍缺终止响应时记录事件并返回空串或已收内容。事件缓冲最多 16 条，拨号器按递增世代消费。见 `imx6ull/dial/imx6ull_dialer.hpp:228` 至 `imx6ull/dial/imx6ull_dialer.hpp:253`、`imx6ull/at/at_channel.cpp:82`、`imx6ull/at/at_channel.cpp:116` 至 `imx6ull/at/at_channel.cpp:190`、`imx6ull/at/at_channel.cpp:217` 至 `imx6ull/at/at_channel.cpp:285`、`imx6ull/dial/imx6ull_dialer.cpp:1029`。 |
| `imx6ull/device/modem_device.cpp` | `discover()` 从 `/sys/class/tty` 和 `/sys/class/net` 沿真实路径向上匹配 VID，按 USB 根合并 `ttyUSB*`／`ttyACM*` 与网卡。网卡取同组中字典序最前者，串口排序后返回首个具备串口和网卡的组，缺完整组时返回首个部分匹配或空对象。`CONFIGURE_USB` 按四位十六进制 VID/PID 尝试写 `option1/new_id`、`option/new_id`，写成功返回 `true`，失败记原因并继续等待自动绑定。随后拨号器逐个发基本 `AT`，以收到 `OK` 确认端口。见 `imx6ull/device/modem_device.cpp:39` 至 `imx6ull/device/modem_device.cpp:107`、`imx6ull/device/modem_device.cpp:110` 至 `imx6ull/device/modem_device.cpp:155`、`imx6ull/dial/imx6ull_dialer.cpp:1247` 至 `imx6ull/dial/imx6ull_dialer.cpp:1284`。 |
| `imx6ull/at/quectel_parser.cpp` | `get_csq()` 解析 `+CSQ` 首字段，接受 `0` 至 `99`。`registrationStatus()` 接受 `CREG`、`CGREG`、`CEREG` 的 `0` 至 `5`。`readPdnStatus()` 先解析 `QNETDEVCTL` 第四字段 `0/1`，再尝试 `QNETDEVSTATUS` 的单字段、带引号的详细记录或双字段，双字段末值 `1/2` 被映射为连通。两种查询均无法解析时拨号器返回 `-1`。`get_apn()` 取首条匹配 `CGDCONT` 记录的 APN，可解析空字段。各解析函数用 `false` 报告格式或范围错误。见 `imx6ull/at/quectel_parser.cpp:23` 至 `imx6ull/at/quectel_parser.cpp:100`、`imx6ull/dial/imx6ull_dialer.cpp:235` 至 `imx6ull/dial/imx6ull_dialer.cpp:243`、`imx6ull/dial/imx6ull_dialer.hpp:326`、`imx6ull/dial/imx6ull_dialer.hpp:398`。 |
| `imx6ull/nw/network_configurator.cpp` | `CONFIGURE_NETWORK` 先停止匹配接口的 DHCP，等 PDP 和网卡都就绪后启动后台 `udhcpc -b -t 5 -T 3`，继续检查地址及默认路由。DHCP 先验 pid 文件再查 `/proc/*/cmdline`，以 `udhcpc` 和 `-i <接口>` 选进程。启动复用已有客户端，或以子进程正常退出且退出码 `0` 判成功。`CHECK_CONNECTION` 的探测通过 `SO_BINDTODEVICE` 绑定网卡，对每个 IPv4 端点执行非阻塞 TCP connect，任一成功返回 `true`。`RTMS_MODEM_PROBE_ENDPOINTS` 接受最多 4 个有效端点，缺有效配置时用 `1.1.1.1:443` 和 `8.8.8.8:443`。见 `imx6ull/dial/imx6ull_dialer.cpp:1467` 至 `imx6ull/dial/imx6ull_dialer.cpp:1567`、`imx6ull/nw/network_configurator.cpp:50` 至 `imx6ull/nw/network_configurator.cpp:188`、`imx6ull/nw/network_configurator.cpp:236` 至 `imx6ull/nw/network_configurator.cpp:324`、`imx6ull/nw/network_configurator.cpp:378` 至 `imx6ull/nw/network_configurator.cpp:415`。 |
| `imx6ull/state/platform_modem_state.cpp` | `PlatformModemState::snapshot()` 转发拨号器快照，字段在 `s_modem_info_mtx` 下复制。公共 CSQ getter 从快照取值并将 `0` 至 `31` 及 `99` 以外的值归为 `99`。状态请求调 `refreshApn()` 后读 APN。已编入的 `SimSignalMonitor` 和 `SimMonitor` 在当前生产入口均无启动调用，两者分别提供 `refreshSignalQuality()` 后读 CSQ、`refreshIccid()` 后读 ICCID 的辅助路径。已有 ICCID 时复用，否则在确认 AT 口后查 `QCCID`。见 `imx6ull/state/platform_modem_state.cpp:4` 至 `imx6ull/state/platform_modem_state.cpp:12`、`imx6ull/dial/imx6ull_dialer.cpp:674`、`imx6ull/dial/imx6ull_dialer.hpp:313` 至 `imx6ull/dial/imx6ull_dialer.hpp:332`、`nanomsg_process.cpp:1045`、`nanomsg_process.cpp:1281`、`fault_report/SimMonitor.cpp:37`、`fault_report/SimSignalMonitor.cpp:68`。 |
