# modem_mng 源码分析

`modem_mng` 管理蜂窝拨号与恢复，向本机应用提供状态和事件。本文以 RTMS SDK 生产分支的 `1eb5dd83` 为基线，覆盖 EC200A、AG35、EG25G、i.MX6ULL 和 RK3506J。五个平台均完成应用交叉构建，主机测试和 EG25 IPC 的 ARM 仿真范围见末章。板端拨号、恢复及完整进程退出仍待实测。

**按问题阅读**

- 按平台了解开机、拨号与恢复，见[五平台速查表](#platforms)。
- 排查状态与实际网络不一致，先看[联网判定](#online-evidence)和[IPC 字段](#cellular-fields)，再按[设备现象](#troubleshooting)定位。
- 核对一个结论如何得出，从正文的源码位置查起，构建、主机测试和仿真结果见[核验记录](#verification)。

## 文档目录

1. [项目概述、分析基线与构建](#overview)
2. [源码目录与模块定位](#source-tree)
3. [进程、线程与 SDK 上下游](#architecture)
4. [EC200A：QuecOpen 拨号与断线恢复](#ec200a)
5. [AG35：双卡单待与运营商选择](#ag35)
6. [EG25G：物理 SIM、Roamlink 与拨号状态机](#eg25)
7. [i.MX6ULL：外挂 USB 模组拨号与分级恢复](#imx6ull)
8. [RK3506J：保留网络接管和外挂拨号](#rk3506j)
9. [共享模块：状态、身份、流量、日志与事件](#shared)
10. [设备排查与术语](#troubleshooting)
11. [本次核验、复查命令与相关资料](#verification)

<a id="overview"></a>
## 一、项目概述、分析基线与构建

程序从模组接入开始，依次处理 SIM、注册、APN/PDP 与数据通路，持续检测故障并执行恢复。可观察的输出包括网卡状态、本机 IPC、流量、拨号日志和平台诊断文件。业务上报连接由各应用进程自行建立。

### 1. 分析范围与阅读方法

| 项目 | 本文依据 |
| --- | --- |
| 生产源码仓库 | `/home/tronlong/lyp/code/rtms_sdk` |
| 主体源码 | SDK 根下的 `apps/modem_mng/`，基线含 162 个 Git 跟踪文件 |
| 分支与提交 | `develop/rtms_sdk_v1.3_20240408_dc_switch`，`1eb5dd832b23bb399d236911f3cd9658b89894ff`，2026-11-29。初次分析及复核时源码工作树均干净 |
| 文档工作区 | `/home/tronlong/lyp/perCode/idevelop_md/rtms_sdk/modem_mng`，`idevelop_md` 仓库，编写前 HEAD 为 `4a0f58a4` |
| 写法参考 | 同资料仓库的 [aibox_stream 源码分析](../../skes/aibox_stream/aibox_stream_源码分析.md)，沿项目职责、目录、架构、深度走读、排障与验证组织 |
| 直接依赖范围 | SDK 构建和镜像入口、进程心跳与启动管理、状态和事件的消费者、LED 适配、厂商 SDK 与 Linux 接口的调用边界。厂商二进制内部和业务应用完整实现留在各自项目 |

文中的 `ec200a/...`、`nanomsg_process.cpp` 等源码引用默认相对于 SDK 的 `apps/modem_mng/`。标为「SDK 根」的路径从 `rtms_sdk/` 起算。行号对应本次提交，可用末尾的 Git 命令复查。阅读时先确定运行平台和展示版本，再定位该平台的拨号章节。状态字段、事件或计费问题直接进入第九节。

本资料此前常引用 `e2112e25`。相对此基线，当前组件树多出 `9db1ac18`、`1eb5dd83` 两个提交。前者把 EC200A 的恢复设为 L1 30 秒、常规 L2 330 秒、`REG=0` L2 90 秒，并增加接口双向空闲和 CP 日志介质诊断。后者将 EC200A 升至 1.31.12，把旧 JSON 帧的 `--raw` 兼容从 EG25 扩展到 EC200A，AG35 仍按普通长度帧解析。报告以最终代码为准。

<a id="platforms"></a>
### 2. 五平台速查

SDK 交叉构建时选定一个平台实现，设备上的程序名均为 `modem_mng`。EC200A、AG35、EG25G 属于 OpenCPU，由应用调用模组 SDK 或本地 AT 接口。i.MX6ULL、RK3506J 属于 Linux 主机加外挂模组，由主机发现 USB、管理 AT 串口及数据网卡。

| 平台 | 数据通路 | 拨号与恢复章节 |
| --- | --- | --- |
| EC200A | QuecOpen 数据呼叫和接口回调 | [SDK 重连、软重拨、CFUN 和进程重启](#ec200a) |
| AG35 | QuecOpen 数据呼叫，双卡单待 | [卡槽、同卡恢复、海外选网的先后顺序](#ag35) |
| EG25G | 物理 SIM 的 MCM 呼叫，或由 RBMaster 接入 Roamlink | [策略选择、通道切换、强制 SIM 恢复](#eg25) |
| i.MX6ULL | USB 模组 AT、ECM 和 DHCP | [USB 发现、注册和按故障分级恢复](#imx6ull) |
| RK3506J | USB 模组 AT、ECM 和 DHCP，可尝试接管已有连接 | [保留网络、EG912 精简路径与完整拨号](#rk3506j) |

### 3. 构建选择、依赖与安装

SDK 根 `CMakeLists.txt:43–61` 先加入 `3rdparty` 并为应用指定同构建树的包配置目录。SDK 根 `apps/CMakeLists.txt:15–27` 在 `WITH_RTMS_CORE` 打开时加入 `modem_mng`、`rtms_client`、`sw_mng`、`network_mng` 等目标。生产目标同名，由 CMake 交叉构建和环境变量 `QL_MODULE_PLATFORM` 选择。排查部署差异时，先读目标的编译命令与版本头，再读平台代码。

| 平台选择值 | 程序入口、主要宏 | C++ 标准 | 默认展示版本 |
| --- | --- | --- | --- |
| `EC200A` | `ec200a/main.cpp`，`USE_EC200A_DIAL`、`QL_MODULE_PLATFORM_EC200A` | 14 | `rtms_ec200a_1.31.12` |
| `AG35` | `ag35/main.cpp`，沿用上述两宏并增加 `QL_MODULE_PLATFORM_AG35` | 14 | `rtms_ag35_1.32.0` |
| `EG25G` | `eg25/main.c`，`USE_EG25_DIAL`、`QL_MODULE_PLATFORM_EG25G` | 11 | `rtms_eg25_1.31.20` |
| `MCIMX6Y2CVM08AB` | `imx6ull/main.cpp`，`USE_IMX6U_DIAL` | 11 | `rtms_imx6ull_1.25.1` |
| `RK3506J` | `rk3506j/main.cpp`，`USE_RK3506J_DIAL`、`USE_EG912_MINIMAL_DIAL` | 14 | `rtms_rk3506j_1.28.6` |

- 平台宏表以本次生产目标的 `compile_commands.json` 为准。i.MX6ULL、RK3506J 分支把 `QL_MODULE_PLATFORM_*` 放入 `MY_COMPILE_OPTIONS`，共用的 `add_compile_options()` 位于这两个 `add_executable()` 之后，本次命令实际只出现表列的 `USE_*` 平台宏。`QL_MODULE_PLATFORM` 环境变量仍负责选择构建分支。
- 组件 CMake 声明最低版本 3.11，完整 SDK 还受依赖各自的 CMake policy 约束。配置阶段查找 libev 4.33、nanomsg 1.2、OpenSSL 1.1.1、tbox-common 1.0、cJSON 1.7.15、uthash 2.3.0、appmng 1.0 及平台 LED 包。实际链接按每个平台的 `target_link_libraries` 确认。SQLite 由链接命令引入，组件顶部的 `find_package(sqlite)` 处于注释状态。
- EC200A、AG35 链接 Quectel `ql_sdk` 及 IPC、日志和 UCI 库，并优先使用构建树中成对的 OpenSSL 1.1 动态库，缺失时选厂商 sysroot 中的链接库。CMake 同时声明 `dialer_lib`，生产可执行目标直接编入平台 C/C++ 实现。AG35 比 EC200A 额外编入 `slot_mgr.c` 和 `oper.cpp`。
- EG25 链接 `libql_common_api.a` 及 MCM、DSI/QMI 库。CMake 从 `eg25/`、`cc_deque/` 和 `status/` 收集 C 文件，并显式排除 `eg25/json_old/cJSON.c`，统一使用公共 cJSON。i.MX6ULL 与 RK3506J 复用 `MODEM_HOST_SHARED_SOURCES`，各自编入 USB、串口、网络配置和状态模块。
- `ENABLE_DISPATCH_OPTIMIZE` 默认开启，`ENABLE_SPI_DUMMY` 默认关闭。EC200A、AG35 可通过 `ENABLE_FAST_RECOVERY_TEST=ON` 启用 `MODEM_MNG_FAST_RECOVERY_TEST`，展示版本追加 `-rtest`。RK3506J 有独立的建测试和装测试选项，默认都关闭。
- `modem_mng` 安装到前缀下的 `usr/bin`，LED 动态库安装到 `usr/lib`，AG35 额外安装 `usr/dial/dualsim.json`。构建生成 `modem_mng_startup_level.json`，级别为 1。SDK 根 `generate_img.sh:104–145` 读取该构建树文件，将级别写入包中文件记录的 `runlevel`。设备上的启动项还受镜像及 `sw_mng` 配置影响。RK3506J 三份历史 shell 脚本没有生产安装规则。
- 组件源码依据 `CMakeLists.txt:1–41,67–145,194–260,293–386`。开发机上的工具链、打包与独立拨号工程入口见 [AGENT.md](AGENT.md) 和 [构建指南](docs/guides/BUILD_GUIDE.md)。

<a id="source-tree"></a>
## 二、源码目录与模块定位

```text
apps/modem_mng/
├── CMakeLists.txt、CHANGELOG.md       构建入口和变更历史
├── ec200a/                           QuecOpen EC200A 拨号、SDK 回调、APN、AT、诊断
├── ag35/                             QuecOpen AG35、双卡槽管理和海外选网
├── eg25/                             EG25 C 入口、MCM 数据呼叫、SMD AT、INI、时区
├── imx6ull/                          外挂 USB 模组发现、AT、DHCP、恢复和服务
├── rk3506j/                          外挂 EG912/EC200A、保留网络、端口缓存和测试
├── nanomsg_process.*                 REP 状态、PUB 事件、状态组装和流量线程
├── nanomsg_json_frame.hpp            长度帧与旧客户端兼容
├── nanomsg_process_cinterface.h、
│   nanomsg_process_wraper.cpp        C 入口调用 C++ 服务的桥接
├── quectel_sim_identity.*            EC200A/AG35 的设备和 SIM 身份缓存
├── parse_config.hpp                  RTMS 业务配置取值
├── roamlink/、status/                EG25 的 RBMaster 控制与状态文件
├── cc_deque/、fault_report/          队列容器、SIM/信号/网络监测
├── logging/                          多平台 SD 卡拨号日志
└── traffic_sql/                      64 位采样算法、SQLite、C 接口
```

| 到哪里查 | 重点文件和联查对象 |
| --- | --- |
| OpenCPU 拨号 | `{ec200a,ag35}/main.cpp`、`dial/dial.cpp` → 平台 `data_call/`、`apn/`、`nw/`、`sim/`、`at/`、`diag/`。`misc/` 提供 CPU 温度等辅助读取，`test_utils/` 含 SDK 辅助实现 |
| AG35 双卡与选网 | `ag35/slot/slot_mgr.c`、`ag35/config/dualsim.json`、`ag35/oper/oper.cpp` → `quectel_sim_identity.cpp` 与 `getStatus()` |
| EG25 主链 | `eg25/main.c`、`eg25/dial/dial.c`、`eg25/at/at.c` → `eg25/{sim,apn,nw,diag,tz}/`、`roamlink/`、`status/`。选网候选使用 `cc_deque/`。INI 解析在 `eg25/opt_iniparser/` |
| 外挂主机主链 | 两平台的 `main.cpp`、`service/modem_service.hpp`、`dial/*_dialer.cpp` → 各自 `device/`、`at/`、`nw/`、`state/` |
| RK3506J 快启 | `startup/retained_network_probe.*`、`device/at_port_cache.*`、`dial/rk3506j_dialer.cpp`。 `startup/network_wake_event_receiver.*` 提供事件解析与接收实现 |
| 共享接口 | `nanomsg_process.cpp`、`nanomsg_process.hpp`、`nanomsg_json_frame.hpp` → SDK 根的 `apps/rtms_client/src/data_proc/` |
| 历史数据 | `traffic_sql/traffic_accounting.hpp`、`sql_traffic.hpp`、`traffic_sql_interface.*` → `TrafficMonitor` 与应用状态回复 |
| 历史实现与辅助文件 | EG25 的 `json_old/`、`nw/ifconfig.c.bak`，`fault_report/WiFiMonitor.*_todel`，i.MX6ULL 的 `led/imx_led.hpp`，RK3506J 的 `scripts/`，用途按 CMake 和入口调用点判断 |

<a id="architecture"></a>
## 三、进程、线程与 SDK 上下游

```mermaid
flowchart LR
    launch["sw_mng / 设备启动配置"] --> main["一个 modem_mng 进程"]
    main --> dial["平台拨号线程与状态机"]
    main --> rep["本机 REP 38001"]
    main --> pub["本机 PUB 48001"]
    dial <-->|SDK 调用与回调| ocpu["EC200A、AG35、EG25G OpenCPU"]
    dial <-->|USB 拓扑、AT、DHCP| host["i.MX6ULL / RK3506J 外挂模组"]
    dial --> active["appmng CPActive 心跳"]
    dial --> log["拨号日志、运行标记、LED 调用"]
    dial -->|更新平台状态| rep
    dial -->|接口接线按平台| traffic["流量线程 / SQLite"]
    traffic -->|累计收发字节| rep
    traffic --> pub
    dial --> pub
    client["rtms_client / 本机业务端"] <-->|REQ / REP| rep
    pub --> client
    skes["SKES 客户端，按镜像部署"] <-->|REQ / REP| rep
```

### 1. 入口、首连等待与退出

| 平台 | 启动与首连等待 | 退出路径 |
| --- | --- | --- |
| EC200A、AG35 | 初始化日志、诊断，等待 `ccinet0` 最多 30 秒。接口出现后登记 CPActive，写版本并启动 IPC 与拨号。主线程等首次接口回调最多 60 秒，收到回调或超时都启动限额线程。等待超时仅记录提示，拨号继续 | 正常信号退出停止拨号和流量，清理本实例创建的 CP dump 挂载，再 `exit(0)`。其后的 REP 停止代码不可达 |
| EG25G | 启动诊断观察线程，登记 CPActive、建立 IPC，再运行 `dial_task`。主线程补采身份、监测信号。流量对象的接口接线见 [EG25 流量监测](#eg25-traffic) | 信号退出依次等待拨号线程，停止诊断观察、受管 RBMaster 和流量，然后等 REP。REP 的等待边界见下文 |
| i.MX6ULL | `runModemService()` 先绑定 REP/PUB，再启动拨号、REP 和停止监听线程。收到首次接口回调后运行流量监测。默认无首连等待时限 | 停止监听将退出请求传给拨号线程，服务等待拨号线程和 REP 线程收尾 |
| RK3506J | 先取得 AT 进程锁。拨号独立推进，REP 和 PUB 在后台各自绑定并重试。主线程默认等待首个接口 360 秒，随后按接口是否就绪处理 | 通知拨号与 IPC 停止，收拢线程，再关闭 NET 灯 |

- EC200A、AG35 创建 REP 线程后才初始化 PUB。PUB 初始化失败时，局部 `std::thread` 仍可 join，析构会触发 `std::terminate`。EG25 的 C 入口在同类错误时返回 1，i.MX6ULL 在创建 REP 线程前检查绑定，失败返回 -1。依据 `ec200a/main.cpp:142–157`、`ag35/main.cpp:138–153`、`eg25/main.c:89–103`、`imx6ull/service/modem_service.hpp:85–100`、`rk3506j/service/modem_service.hpp:85–143`。
- **EG25 的 REP 退出。** 拨号与 C 主循环检查 `g_dial_shutdown_requested`，REP 则检查独立的 `isExit`。C 包装的 `stopNanoReqHandler()` 直接 join，未设置 `isExit`。ARM 仿真中，等待跨过一次空闲接收超时后仍未返回，置退出位后才完成 join。验证范围见[主机与仿真结果](#runtime-verification)。源码依据 `eg25/main.c:38–55,213–229`、`nanomsg_process_wraper.cpp:19–39`、`nanomsg_process.hpp:168–176,230–233`、`nanomsg_process.cpp:1383–1394`。

<a id="online-evidence"></a>
### 2. 联网判定与观察点

| 层次 | 能从哪项证据确认 |
| --- | --- |
| SIM / 注册 | CPIN 或 SDK 卡状态确认卡可读，CEREG 或 SDK 注册状态确认模组驻网。AG35 还需要记录物理槽位 |
| 数据通路 | OpenCPU 查 SDK 数据呼叫或 Roamlink 通道，外挂场景查 PDP CID、`QNETDEVCTL` 与 USB 网卡 |
| 系统网络 | 按实际出接口检查 IPv4、路由及 DNS。SDK 已报 CONNECTED 时，地址和路由配置仍可能在后面执行 |
| 程序探测 | 平台状态机分别使用 ping 或 TCP 推进拨号与恢复。`network_online` 又由状态请求即时探测，目标和接口约束见 [IPC 字段](#cellular-fields) |
| 业务可用 | 从实际业务进程确认目标域名、连接、认证和服务回执。IPC 或公网探测成功时，业务侧仍可能处于不同状态 |

### 3. SDK 直接上下游

| 相邻组件 | 可复核的接线 |
| --- | --- |
| `rtms_client` | SDK 根 `apps/rtms_client/src/data_proc/data_proc.c:1249,1268` 注册 cellular REQ 和 modem 事件 SUB。 `network_req.c:65,494,609,634` 解析状态、标记更新、构造请求。客户端头文件声明地址字面量 `tcp://0.0.0.0:38001` 和 `tcp://0.0.0.0:48001`，服务实际绑定 `127.0.0.1` |
| 锂电 CAN 客户端 | SDK 根 `apps/can_client_for_lithium_energy/src/can_mng/can_mng.c:61` 建立 38001 请求端。同应用 `src/nn_sock/nn_sock.c:126,150,170–180` 构造 cellular 请求并消费 `csq`、`network_online` |
| `self_check` | SDK 根 `apps/self_check/main.cpp` 含 modem 事件订阅入口，实际编入条件查 SDK 根的 `WITH_SELF_CHECK` |
| 进程启动与心跳 | SDK 根 `apps/sw_mng/src/main.cpp:159–233` 巡检超时心跳，确认登记的进程已不存在后调度重启。 `apps/sw_mng/include/program_launcher.hpp` 处理 `/opt/apps.json` 与 `/opt/runlevel.json`，按配置启动程序。SDK 根 `3rdparty/libappmng/appmng.cpp:133,206,226,295` 实现共享内存进程项、运行时钟、刷新和清理。拨号代码通过 C 包装调用 `cpactive_upt_atime()` |
| LED | EC200A、AG35、EG25 调用 `LEDControl`，库连接本机 26008，组帧后写 `/tmp/cmdled`，两个发送调用均处于注释。SDK 根 `apps/io_mng/src/cmd/cmd.c:191` 注册端口的指令订阅。RK3506J 的 `LEDGpioControl(LEDS_NET)` 写 sysfs 灯属性。i.MX6ULL 拨号器的 GPIO LED 调用处于注释 |
| Linux 与厂商边界 | OpenCPU 三平台通过各自 SDK/AT 读注册和数据状态，外挂两平台通过 USB、AT、网卡、路由及 DHCP 观察主机侧。公网探测、运营商网络、SIM 账户及固件回调均需实际环境配合 |

- SDK 根 `3rdparty/ledctl/led_control.cpp:87–112,122–193` 说明 26008 连接、20 字节命令落盘和发送的各自位置。三个本次复用的 QuecOpen LED 动态库都有 `nn_connect` 和 `sendCmdLED` 符号，动态符号表均无 `nn_send`，并带 `/tmp/cmdled` 字符串。实际灯态仍需核对镜像中安装的库和设备。RK3506J 的 NET 灯对应 SDK 根 `3rdparty/ledgpioctl/ledgpio_control.cpp:53–82` 里的 `/sys/class/leds/net-led/` 属性。
- SDK 根 `apps/rtms_client/src/data_proc/event_fwd.c:125–234` 从 `event.all.data` 按位置取时间、事件码和描述。SDK 根的 `apps/network_mng/src/main.cpp:1167` 和 `apps/sys_mng/src/app_mng/app_mng.h:20` 虽定义了 48001 地址，固定提交内未找到这两个宏的使用点，因此本文的事件订阅方以实际注册代码为证。

### 4. 跨仓消费端与版本边界

SKES 消费端的对照固定在独立仓库 `/home/tronlong/lyp/code/skes` 的 `main_ui@73661c32`。以下是直接比对两个接口实现的证据。设备使用哪个 provider、具体 UI 结果仍须以部署版本确认。

| 对端 | 源码对照与兼容边界 |
| --- | --- |
| SKES DataEngine | `skes-apps/skes-dataengine/main.cc:486,530` 取配置并启动轮询，`core/network_status_query.cc:34,107–159,191–212,300–345` 解读本机 cellular。它把 `network_type=1` 映射为 2G，且把 `register` 按数字取值。本文基线的 `modem_mng` 固定返回 `network_type=1`、字符串类型的 `register`，也没有 `sim_present` 字段。如果把该回复送到这个解析器，字符串注册字段会进入异常捕获，后续 `network_online` 和连接标志的赋值无法执行。 |
| SKES Qt `NetStatusPoller` | `skes-ui/skes-main/main.cpp:274` 创建实例并向 QML 暴露。 `NetStatusPoller.cpp:12–25,115–187` 轮询并读取两项，它用 `network_online` 判断服务在线，同时把 `register` 当整数读，缺省 0。代码把 cellular 对象非空当作 SIM 在位的判断之一，再基于注册位生成显示文案。这与基线中的注册字符串口径不同。 |
| 独立 `open_dial` 与 `open_dial_for_artery` | 当前本地提交分别为 `4435ee5a`、`e4930fd3`，均有自己的 `Makefile` 与 `main.c`，用于同源行为对照。当前五平台的 CMake 没有从这两个仓库取源文件或链接其目标。 |

心跳登记值为 EC200A、AG35、EG25 60 秒，i.MX6ULL、RK3506J 30 秒。它记录拨号任务是否仍在推进，拨号成功和业务可达各有独立判据。设备上 L3 退出后由谁拉起、多久拉起，应对照该镜像配置和守护日志。

<a id="ec200a"></a>
## 四、EC200A：QuecOpen 拨号与断线恢复

### 1. 启动、APN 与数据呼叫

`ec200a/main.cpp:78–243` 初始化 SD 日志和 CP dump 准备，等待默认蜂窝接口 `ccinet0`，30 秒仍未就绪时在 CPActive 注册和 IPC 前退出。新版 `diag_report_modem_log_media()` 按 `/etc`、`/system/etc`、`/marvell` 顺序尝试打开 `mrvl_tel_diag.cfg`，读取首个可打开文件的 `default_media` 并记录 `off/usb/sd/tcp` 或未知状态。它是启动诊断，实际介质由固件配置决定。依据 `ec200a/diag/diag.c:23–65`。

`EC200ADialer::dial_loop()` 使用单调时钟，启动期先执行 `ql_data_call_init()`，对服务尚未就绪重试，然后登记数据呼叫和服务错误回调。注网服务初始化另有重试，失败后继续运行，并由后续诊断保留未知值。接着初始化 SIM、读取 ICCID、注册 SIM 回调，调用 `set_apn()`，最后创建、配置并启动 IPv4 数据呼叫。启动呼叫失败会记录，后续由 SDK 重连和应用状态机处理。代码中的几个同名虚方法是空实现，实际主链在 `dial_loop()`。依据 `ec200a/dial/dial.cpp:481–484,707–859`。

`ec200a/apn/apn.c` 按 `/usr/dial/apn.json` 的顺序匹配第一个非空 ICCID 前缀，写入 `DATA_CALL_APN_PUBLIC`（profile 6）。未匹配时写空 APN，让模组走默认选择。呼叫用同一 profile，重连模式为 NORMAL，间隔参数为 25 秒。判断专网 APN 是否真正应用，要一起看 ICCID、命中项、profile 写入与实际呼叫的 profile。

`data_call_status_ind_cb()` 按稳定的 `call_name` 过滤回调，使用 SDK 回报的接口名。在 IPv4 地址分支按接口清理旧默认路由与 NAT，添加 dev-only 默认路由及出接口 MASQUERADE，把 SDK DNS 写入临时文件并更新系统解析配置。接口采用 SDK 下发的设备名，`ccinet0` 只是启动阶段的默认探测名。断开或曾连接后变为 IDLE 时清 PDP 标志、接口诊断状态、该接口路由/NAT 及临时 DNS。回调进入 CONNECTED 时先更新内部连接状态，之后才校验设备名、配置 Linux 网络，因此仍需查地址、路由和探测。依据 `ec200a/data_call/data_call.c:86–309`。

### 2. 运行循环与恢复门槛

```mermaid
flowchart TD
    init["SDK 数据服务 → SIM/APN → start call"] --> status["ST_STATUS 读取呼叫状态"]
    status --> sim["ST_SIM 检查卡状态，必要时轮询 CPIN"]
    sim --> sig["ST_SIGNAL 采样信号"]
    sig --> ping["ST_PING 检查公网探测"]
    ping -->|成功| live["首连发布接口，清故障周期"]
    live --> status
    ping -->|连续失败到阈值 3| timer["记录故障起点与诊断"]
    timer -->|曾成功且达到门槛| recovery["ST_RECOVERY 执行 L1 / L2 / L3"]
    timer -->|继续观察| status
    recovery -->|L1 / L2| status
    recovery -->|L3| exit["exit(1)，由设备守护配置接续"]
```

`ST_SIM` 优先观察 SDK 卡回调，必要时查询 `CPIN?`。`ST_SIGNAL` 与心跳采样有自己的节流，`ST_PING` 成功时清连续失败数、故障起点与恢复周期状态，首次确认后发布接口。三次连续失败后才开始计时。EC200A 和 AG35 的拨号循环调用 `ping -c 1 -W 2 8.8.8.8`，按返回文本中的 TTL 判断成功，命令沿系统路由发送。启动还有快速失败重试窗口和持久等待模式，`/tmp/dial_retry_count` 跨进程保存启动尝试次数，PDP 等待上限和启动探测窗口用自己的计时规则。故障阶梯只在策略开启且本进程曾连通过时进入。当前代码位置见 `ec200a/dial/dial.cpp:931–957,1253–1558`。

| 级别 | 生产门槛与动作 |
| --- | --- |
| L0 | SDK 间隔参数 25 秒。程序把 L1 门槛前恢复的事件标记为 SDK 阶段 |
| L1 | 从故障起点经过 **30 秒** 且最近注册状态非 0，停止并启动 SDK 数据呼叫。首轮不受上一轮时间戳限制，重复尝试要求 60 秒冷却 |
| L2 | 常规 **330 秒**，`CEREG=0` 走独立的 **90 秒** 门槛。停呼叫并执行 `CFUN=0 → CFUN=1`，再重拨。普通冷却 300 秒，`REG=0` 冷却 90 秒 |
| L3 | **35 分钟**，记录诊断后 `exit(1)`。后续由设备守护配置决定 |
| 压测版本 | L1/L2/L3 为 30/60/120 秒，`REG=0` 的 L2 门槛为 30 秒。实际动作仍受冷却、采样及先前连通过的条件控制 |

判断顺序为 L3、L2、L1，比较符为严格大于。故障起点发生在连续失败确认后，实际间隔还包括探测周期、SDK 和 AT 操作时间。诊断中出现 `REG=0` 只说明当前采样到未注册。开机 SIM/账户诊断同时看注册拒绝、CSQ、AT 结果与 SDK 服务就绪度，帮助区分证据。依据 `ec200a/dial/dial.cpp:44–52,1426–1626`。

### 3. 1.31.12 基线的流量空闲诊断

`ec200a/data_call/data_call.c:37–69` 用独立互斥锁保存用于诊断的接口名和连接代次，断开时清空，重新接通或接口变化时更新。 `EC200ADialer::dial_loop()` 每约 2 秒采一次 sysfs RX/TX 字节及 `ifindex`，采样前后核对连接代次，缺样时清本次基线。接口代次、ifindex 改变，或任一字节计数回退时，两方向基线一起更新。RX 与 TX 分别在持续 10 秒无增长时打一次 warning，重新增长时写恢复事件及增长字节。此路径产生拨号日志，月度计费另由公共线程负责。依据 `ec200a/dial/dial.cpp:656–702,1013–1027`。

<a id="ag35"></a>
## 五、AG35：双卡单待与运营商选择

AG35 与 EC200A 同属 QuecOpen，但编译各自的入口、拨号器、SDK 适配及诊断文件。基本顺序仍是数据服务 → SIM/APN → 数据呼叫 → 状态与探测循环。初始化期间，AG35 在排定呼叫前读卡槽和选网配置。切卡管理在拨号主线程内推进，海外选网有独立 worker。公共状态侧通过 `quectel_sim_identity` 获取身份。依据 `ag35/dial/dial.cpp:593–867`、`ag35/main.cpp:78–240`。

### 1. 卡槽配置、快启动与冷选

| 配置项 | 默认值和含义 |
| --- | --- |
| `enable`、`primary_phy_slot` | 1、1。物理槽 1 是 eSIM，物理槽 2 是可拔卡。主副角色由配置映射，物理槽索引与 SDK 逻辑 SIM 索引分别核对 |
| `fast_boot_enable`、`last_good_ttl_sec` | 1、86400。有效的 `/media/sdcard/sim_last_good` 指向上次确认可用槽位 |
| `switch_after_sec`、`switch_cooldown_sec`、`max_switch_per_cycle` | 600 秒、120 秒、3 次。分别控制持续断网、切槽间隔和同故障周期预算 |
| `data_dead_settle_sec`、`weak_csq_threshold` | 120 秒、6。达到 L2 后留出数据恢复时间，并配置弱信号条件 |
| `switch_after_denied_sec`、`probe_back_interval_sec` | 都为 0，分别关闭注册拒绝单独快切时限和周期回探 |
| `oper_select` | 默认 0，只有 1 允许启用海外选网，独立于双卡开关 |

`slot_mgr_load_config()` 从 `/usr/dial/dualsim.json` 读取，缺文件时采用并尝试写入内置默认，旧文件缺键时填充后尝试补写。 `slot_mgr_init()` 归一化配置。开机快启优先试 last-good 记录的槽位，检查卡、PDP 和有界 ping。快启未成功则进入依次探测两槽的冷选流程。冷选按探测通、PDP UP、home 注册、roaming 注册、SIM READY 分层评分，再考虑 RAT、信号和本地驻网偏好。只看到卡 READY 或 PDP UP 时，评分仍低于探测已成功的卡。卡槽切换包含停呼叫、使当前身份失效、RF 切换、SDK 槽选择、恢复射频和自动选网，接着重新初始化相应的数据面。依据 `ag35/slot/slot_mgr.c:84–244,329–442,468–721`。

### 2. 故障期间切卡与同卡恢复

`ST_PING` 确认故障后先评估切槽，再评估同卡恢复。有三类切槽入口。

| 入口 | 条件与约束 |
| --- | --- |
| A 注册/信号 | `REG=0`、`REG=3`、`CSQ=99` 或 CSQ 落入配置的弱信号范围之一，且持续超过相应门槛。明确拒绝可单独配置更短门槛。负的 CSQ 查询错误不会被归为弱信号 |
| B 数据长期不可用 | 最近采样的注册状态大于 0 且非 DENIED，CSQ 不等于 99 且未落入弱信号范围，已经走过 L2，并且过了 L2 结算期和 B 路径额外冷却。这里的注册谓词比常用的 home/roam 1/5 更宽，追现场须查看实际值 |
| C6 可拔卡离线 | 当前用可拔卡且 SDK 报 ABSENT，可绕过 `switch_after_sec`。它仍在 `ST_PING` 故障判定内，仍受切槽预算、冷却和选网互斥条件约束 |

每次切槽尝试都会消耗预算，即使 SDK 返回失败。切完重取 APN 和数据呼叫，成功探测后清故障计时与切槽次数，并更新 last-good。 `/tmp/sim_slot` 记录槽位，`/tmp/sim_slot_status.json` 提供切槽原因和计数等证据。稳定连接后的可选回探受 10 分钟稳定期、与选网恢复的避让时间、回探间隔与退避控制。依据 `ag35/dial/dial.cpp:1384–1467,1532–1618`、`ag35/slot/slot_mgr.c:302–328,696–773`。

同卡生产阶梯为 L1 5 分钟、L2 10 分钟、L3 35 分钟。 `REG=0` 时 L2 可以在越过 L1 门槛后评估，常规 L2 冷却 5 分钟，`REG=0` 冷却 90 秒。L1 停启呼叫，L2 经 `CFUN=0 → CFUN=1` 重建，L3 退出进程。要求策略开启且本进程已有过公网探测成功。选网 worker 运行时抑制 L1/L2，L3 判断优先并仍可触发。切槽逻辑位于首次联网门控之外，所以首次拨号未成功仍可能换卡。压测档为 30/60/120 秒，AG35 与 EC200A 的生产阈值和 `REG=0` 分支各自维护。依据 `ag35/dial/dial.cpp:47–53,1622–1660,1719–1784`。

### 3. 海外选网的实际执行路径

`oper_init()` 就绪且配置启用时，拨号循环仅在启用策略且本进程从未连通的故障路径申请选网轮次。要求故障超过 10 分钟、未处于切槽协调窗口、worker 空闲且满足轮间节流。 `ag35/oper/oper.cpp` 通过 SDK 异步扫描收集候选，最长等待 180 秒，维护有时效的候选队列，每轮最多试 5 家，由 worker 调用手动选网及相关恢复动作。主循环识别 worker 的执行中、选中和耗尽状态，由探测确认结果。稳定连通后可触发独立的恢复自动选网 worker。选网执行与切槽、射频恢复在拨号循环中有避让判断，调试时应同时看 `[OPER]`、`[SLOT]`、`[RECOVERY]` 的时间线。AG35 的 SDK 呼叫回调也会更新接口、路由、NAT 和 DNS，清理时按接口区分，对应实现为 `ag35/data_call/data_call.c:61–279`。依据 `ag35/oper/oper.cpp:29–32,71–159,175–298,308–388`、`ag35/dial/dial.cpp:1200–1223,1397–1445,1614–1679`。

<a id="eg25"></a>
## 六、EG25G：物理 SIM、Roamlink 与拨号状态机

### 1. 物理 SIM 与 SDK 数据通路

`eg25/main.c:58–230` 负责版本和 CPActive 登记，建立状态/事件服务、流量对象，打开 AT 通道并启动拨号任务和诊断观察器。 `dial_mng_t` 持有当前拨号状态、策略、profile、计时器与通道标志。 `eg25/at/at.c` 的 `at_init()` 打开 `/dev/smd8`，事务使用单调截止时间。调用者通过 `g_at_port_mutex` 协调拨号、诊断、查询。扫网等长命令占用 AT 时，部分遥测请求采用 try-lock 并保留缓存。主循环的进度与诊断观察器的采样各有时间戳。

| 状态或阶段 | 当前动作和推进条件 |
| --- | --- |
| `none → init → sim_init → sim_check → sim_op` | 评估启动策略，准备 SIM 服务，获取卡状态及相关参数。Roamlink 可以绕开常规 SIM 启动，已有可用链路也有启动复用路径 |
| `reg_check → cereg_check → precondition_check` | 先观察 SDK 注册，再由 AT 侧读取分组网络注册。启动准备和注网分别有超时处理，故障后进入共用策略分支 |
| `pre_start_call → start_call` | 按实际 SIM 的 ICCID 解析 `/usr/dial/apn.json`，取得 APN 和选网标志，调用 `apn_scan_from_json()` 按非空前缀找首个匹配项，`apn_scan_idx()` 实际直调 `apn_set(1, ...)`。首次进入物理 SIM 路径时会在修改 APN 前确认 profile 1 是否已连接，可直接复用并跳过写 APN。非复用路径在取得有效 profile 后设置为默认。 `dail_start_data_call()` 按需初始化 MCM 客户端并提交呼叫 |
| `wait_for_connect → net_connected` | 用 `nw_get_connect_state(profile_idx)` 验证连接，取得 SDK 回调/地址信息，写物理 SIM 网络类型并发布身份。进入该状态与后续公网探测成功分别取证 |
| `list_oper → select_oper` | `AT+COPS=?` 扫描，原始回复经队列整理，再依次尝试候选。状态机按尝试结果、超时及 APN 项的 `is_oper_select` 决定回拨、继续选网和回自动 |
| `stop_cfun → start_cfun` | 重置射频并回到注册或 SIM 准备路径，具体落点根据状态和触发原因判断 |
| `roamlink_starting → roamlink_active` | 先等待探测确认，继而监测外联与数据通路接收计数，失败按策略重启 Roamlink 或回物理 SIM |

SDK 数据呼叫成功回调把 profile、地址和网关交给 `eg25_publish_pdp_address()`。状态查询只从已 UP 且有有效 IPv4 的 `rmnet*` 接口选取地址，优先取有效的默认路由和最低 metric。并列且不同的候选返回空快照。无默认路由时只报告唯一可辨的蜂窝地址。网关缺失或为零时，用与本机当前 IP 匹配、且各缓存项无冲突的 SDK 网关填充。缓存按 profile 更新，按地址关联到状态快照。每约 30 秒执行一次的拨号心跳调用 `ping -c 1 8.8.8.8`，命令未绑定物理接口，现场存在其他默认路由时要合看 `ip route`。状态文件写入、MCM 呼叫建立、网络类型切换和首次 ping 各有落点。依据 `eg25/dial/dial.c:226–409,1457–1943`、`eg25/nw/network_address.hpp`、`nanomsg_process.cpp:58–77,992–1024,1239–1263`。

### 2. Roamlink 策略、license 和通道切换

```mermaid
flowchart TD
    policy["network.ini → network_select"] --> assess["检查 RBMaster / conf.ini / license"]
    assess --> sim["物理 SIM / MCM"]
    assess --> rl["RBMaster：启动服务并等待探测"]
    sim -->|策略允许且持续失败| rl
    rl -->|优先策略下超时或长时间无 RX| sim
    sim -->|策略 1 的备用链路稳定| rl
    rl -->|策略 2 的备用链路稳定| sim
    rl -->|策略 3 的恢复| rl
    sim -->|策略 4 的恢复| sim
    sim --> publish["通道标记、身份快照与诊断"]
    rl --> publish
```

| `network_select` | 启动意图和恢复 |
| --- | --- |
| 1 | 优先 Roamlink，失败允许回物理 SIM，备用 SIM 达到稳定回探窗口后可再试 Roamlink |
| 2 | 优先物理 SIM，失败允许转 Roamlink，备用 Roamlink 达到稳定回探窗口后可再试 SIM |
| 3 | 优先保持 Roamlink，进入 Roamlink 后服务失败按本策略重启，不执行优先策略的普通 SIM 回退。启动材料不足的处理另见下文 |
| 4 | 默认，强制物理 SIM。公网持续故障走本策略的 L1–L3 阶梯 |

`roamlink/roamlink.c` 从 `/usrdata/network.ini` 的 `[network]` 读策略。服务程序为 `/usrdata/roamlink/RBMaster`，服务启停使用本机 TCP 5568。启动会检查可执行文件、`/opt/conf.ini` 与 license 状态，尝试从 `/data/ufs/license.cer` 恢复备份。缺证书的激活链可以先临时走物理 SIM，让 RBMaster 取得联网条件，再有界等待证书。缺 RBMaster、缺配置或证书恢复后再次探测不通过时，初始化可直接降为策略 4。证书不存在且备份恢复失败时，策略 3 保留强制 Roamlink 意图并报告不可用，其余策略进入证书等待并使用策略 4。等待窗口 300 秒，最多约每 30 秒检查一次。发现证书后仅在备份成功时请求重启，超时则清理受管 RBMaster 并保持策略 4。现场应同时核对配置原值和实际生效策略。当前实例拥有的 RBMaster 子进程与启动时已存在的外部进程分别处理。依据 `eg25/dial/dial.c:71–198,799–850`、`roamlink/roamlink.h:12–78`、`roamlink/roamlink.c:31–120,440–478,605–834`。

物理 SIM 已确认故障满 180 秒后可评估切入 Roamlink，Roamlink 首次连通或再次失联观察窗约 300 秒，备用通道回探阈值 300 秒，Roamlink 还有有效 RX 数据样本连续 120 秒无增长的判断。计时起点、重试预算、策略和读数有效性决定实际切换时间。 `/tmp/network_type` 的 0 表示未设或切换中，1 表示物理 SIM 已发布，2 表示 Roamlink 已通过连通判定。 `/tmp/dial_status` 由 `status/dial_status.c:115–208` 先写临时文件再重命名，记录状态机、策略、通道和调试数据。依据 `eg25/dial/dial.c:984–1223,2162–2317`。

### 3. 强制 SIM 的恢复与选网故障

策略 4、本进程曾公网探测成功且本轮故障已建立计时，才进入 EG25 的 L1–L3。L1 自故障起点满 60 秒且注册仍有效时停呼叫，把重拨交给状态机。L2 自故障起点满 5 分钟且满足冷却时执行 `CFUN=0 → CFUN=1`，随后设置 `is_func_called=true` 并更新时间戳。重拨由拨号状态机继续。L3 满 30 分钟执行 `exit(1)`。L2 时间段等待冷却时保持该级，源码没有降回 L1 的分支。策略 4 已连过的注册超时分支把 CFUN 权限留给 L2，冷启或其他策略仍需看各自分支。依据 `eg25/dial/dial.c:1226–1343,2323–2450`。

`reg_timeout_handler` 对普通注册超时检查 `COPS?`，策略 4 遇到手动锁网时尝试回到自动选网。若一直停在 `dial_stat_start_call`，要核对 `profile_idx`、`is_func_called`、SDK 初始化、呼叫真实返回值、`wait_for_connect` 与 setup 超时路径。 `COPS=?` 返回和候选选择也应结合响应内容、AT 锁持有和实际注册事件读取。历史故障的演进记录见 [EG25 start_call 与 COPS 自愈](docs/troubleshooting/EG25_start_call卡死与COPS自愈_根因分析_2026-07-15.md) 与 [EG25 选网走读](docs/troubleshooting/EG25_选网逻辑_list_oper_select_oper_代码走读_2026-07-16.md)。

<a id="eg25-traffic"></a>
### 4. 监测接口、流量线程和读数的证据

| 核对点 | 当前证据 |
| --- | --- |
| 存储的接口名 | `eg25/main.c:128–131` 调用 `create_TrafficMonitor("")`。拨号器使用 `p_dial_mng->p_ifname`，当前没有把它传给监测器。全组件搜索只有设置接口函数的实现、声明和一处注释中的调用。 |
| 编译后的调用 | 检查 EG25G 的 18 个生产目标文件的 ARM 调用重定位。`create_TrafficMonitor`、`get_interface`、`check_4g_hasTraffic`、`check_4g_overlimit` 的引用均在 `eg25/main.c.o`。调用重定位中没有 `set_interface` 或 `set_packet_limit`，C 包装目标文件仍定义这两个符号。 |
| 启动判断 | `eg25/main.c:164–170` 对 `get_interface()` 返回值执行 `strlen()`。 `TrafficMonitor::get_inferface()` 返回 `std::string` 值，C 包装返回该临时值的 `c_str()`，临时对象在包装函数返回前结束生命周期。接口成员初始为空是源码事实，`strlen()` 的观测结果取决于该指针，不能从初值保证线程必定不启动。 |
| 可用样本 | 限额采样先检查监测器的实际接口字符串是否为空，无流量监测也要求非空再读 sysfs。即使有周期线程启动，也没有源码赋值把蜂窝网卡交给这两个监测器。 `TrafficMonitor` 构造时尝试恢复 SQLite 历史快照，`cellular.tx/rx` 读取公共历史快照。 |

依据 `eg25/main.c:89–91,128–170`、`eg25/dial/dial.c:2514–2533`、`nanomsg_process_wraper.cpp:94–104,138–146`、`nanomsg_process.hpp:429–445,537–560`。实际设备上的线程启动与日志需要针对所用固件取证。

<a id="imx6ull"></a>
## 七、i.MX6ULL：外挂 USB 模组拨号与分级恢复

### 1. 发现设备、建立网络

`imx6ull/main.cpp` 写展示版本，读取 `RTMS_MODEM_INITIAL_DIAL_TIMEOUT_SECONDS`。默认值 0 表示主服务一直等待首次返回接口，允许 0～86400 秒。 `ModemDeviceLocator` 从 `/sys/class/tty` 和 `/sys/class/net` 找同一个 USB 根下的串口和网卡，默认 VID:PID 为 `2c7c:0901`。程序尝试给 option 驱动注册 ID，随后在实际枚举的候选口发送基础 AT。AT 会话用 115200 raw 串口、单事务互斥、发送前排空与结束响应判定，记录可被主循环消费的超时事件。依据 `imx6ull/device/modem_device.cpp`、`imx6ull/at/at_channel.cpp`。

| 状态 | 正常路径及失败分流 |
| --- | --- |
| `POWER_ON → CONFIGURE_USB` | 执行板级上电序列，等待同一 USB 拓扑下的 AT 与网卡。已有网络通过 IPv4、目标网卡默认路由、绑定网卡 TCP 和 AT 验证时可复用 |
| `WRITE_TO_MODEM → WAIT_REGISTRATION` | 关闭回显，确认 CPIN READY、CEREG 为 1/5。未注册时进入有界等候，注册后回到配置状态 |
| `WRITE_TO_MODEM → CONFIGURE_NETWORK` | 根据配置保留或修改 CID 1，尝试 USB 网络模式，查询并激活 `QNETDEVCTL`。检查 PDP 和网卡，再启动 `udhcpc` |
| `CHECK_CONNECTION → SUCCESS` | 要求该接口有 IPv4、默认路由且绑定接口的 TCP 探测成功。写 `/tmp/dial_success`，回调接口并周期复查 |
| `FAILURE_RETRY`、`CONFIG_ERROR` | 前者按恢复目标及截止时间重试。非法设置或走到目前无有效实现的手动选网状态会进入配置错误路径 |

主循环同时更新 `PlatformModemState`。身份、注册、信号和异常原因可沿快照查，`pdn_status` 还有单独状态字段。 `getStatus()` 的 i.MX6ULL 分支重新做网络探测，`getApn()` 在缓存缺失等条件下可能查询 AT。默认 TCP 目标为 `1.1.1.1:443`、`8.8.8.8:443`，通过 `RTMS_MODEM_PROBE_ENDPOINTS` 可输入最多四个 IPv4 目标和端口。 `RTMS_MODEM_APN` 缺失则保留 CID 1，显式配置时类型默认为 `IPV4V6`。依据 `imx6ull/dial/imx6ull_dialer.cpp:905–1016,1227–1815`、`imx6ull/nw/network_configurator.cpp`。

### 2. 故障分类与动作

| 分类和层级 | 当前实现 |
| --- | --- |
| DHCP/路由 → L1 | 目标接口重跑 DHCP。连接检查中的无 IPv4 或路由，默认允许 3 次重配，再升级 PDP。DHCP 拉起失败有自己的失败重试分支，可持续回配置网络 |
| PDP/数据通路 → L2 | 停 DHCP，停止原数据通路并重建 PDP，再回网络配置。TCP 连续 5 次失败也能走此路径，软恢复失败达到上限后评估 CFUN |
| SIM/注册 → L3 | 停 DHCP 并切换 `CFUN=0/1`，等待重新注册。默认冷却 600 秒 |
| AT/USB → L4 | 记录硬件恢复冷却后回 `POWER_ON`。默认冷却 900 秒，时间戳记录在 `/tmp/modem_mng_imx6ull_hard_reset_ms`。L4 状态本身没有独立断电步骤，已有启动痕迹且当前未联网的入口另有断电操作 |
| 配置错误 | 保留失败原因，在 `CONFIG_ERROR` 等待。例行重试退避为 10、30、60、120、300、600 秒，具体动作可使用自己的等待参数 |

一次遥测 AT 超时先作为传输异常记录，主循环用基础 AT 再确认后才累计到硬件恢复门槛。 `RTMS_MODEM_DHCP_RECOVERY_LIMIT`、`RTMS_MODEM_PDP_RECOVERY_LIMIT`、`RTMS_MODEM_AT_UNRESPONSIVE_LIMIT` 和冷却变量由 `recoveryPolicyFromEnvironment()` 读取。板卡详细 AT 顺序、参数区间和 GPIO 证据见 [i.MX6ULL 源码分析](imx6ull/IMX6ULL_MODEM_MNG_源码分析.md)。上述源码位置以本报告提交为准。

<a id="rk3506j"></a>
## 八、RK3506J：保留网络接管和外挂拨号

### 1. AT 所有权、端口枚举与保留网络

1. `rk3506j/main.cpp:7–32` 初始化日志并取得 `/tmp/modem_mng_at.lock` 进程所有权，启动 GPIO NET LED，设置 `Rk3506jStartupMode::Unknown`。生产入口绕过 48000 启动事件等待，直接探测模组常驻状态。 `startup/network_wake_event_receiver.*` 仍编入目标，提供面向 `io_mng` 的 SUB 实现。
2. `ensure_modem_at_ports()` 优先识别部署显式变量 `MODEM_AT_PORT`、`MODEM_AT_PRIMARY`、`MODEM_AT_AUX`，否则尝试 `/opt/modem_at.state` 并核对 USB 拓扑、节点、驱动和模组类型。设备发现同时联查 `MODEM_TYPE`、`MODEM_USB_VENDOR`、`MODEM_USB_PRODUCT`。缓存含 USB 和 AT 端口关联，写入采用临时文件与重命名。 `network_iface()` 先看合法的 `MODEM_NET_IFACE` 和已发现 USB 网卡，再进行有效候选检查和板级回退。
3. 保留连接探测读取模组内 MQTT 状态、其 PDP CID、`CEREG`、`CGACT` 和 `QNETDEVCTL`。MQTT 状态 3 分类为 `ConnectedMqtt`，否则已注册且 PDP 活跃才分类为 `ActivePdp`。这些证据确定能否尝试接管，实际可用取决于 USB 数据通路和主机网络。
4. `rk3506j_try_adopt_existing_network()` 使用约 10 秒预算。ECM 未连时尝试启动对应 CID 并复查，网卡上线后查看 IPv4 和默认路由，缺失时在剩余预算内尝试 DHCP，单次 DHCP 最多取 3 秒。主机具备 IP/路由后绑定接口 ping `223.5.5.5`，首次确认写 `[INTERNET-READY]`。有保留证据但 ECM 或网卡接管失败时进入软恢复，此时启用可改动数据通路的恢复动作，硬恢复保持关闭。若 ECM 已接管但 IP、路由或 ping 未确认，会先带接管保护进入网络复查，后续由探测失败阶梯决定何时放开。没有可复用证据时才直接放开两类恢复并允许完整拓扑准备。
5. 主机 AT 事务由 `AtSession` 保持单口有界读写，响应包含终止行与传输结果。超时、换口、迟到响应通过重新同步和输入清理处理。该机制由 PTY 测试覆盖部分边界。

依据 `rk3506j/dial/rk3506j_dialer.cpp:2212–2442,2673–2784,2895–2935,3636–3705`、`rk3506j/at/at_channel.cpp:48–67,118–204`、`rk3506j/device/at_port_cache.cpp` 和 `rk3506j/startup/retained_network_probe.cpp:113–118`。

### 2. 完整拨号、EG912 与恢复阶梯

```mermaid
flowchart TD
    boot["取得 AT 锁，探测 USB 拓扑"] --> retained{"模组内有可复用的 MQTT / PDP"}
    retained -->|有| adopt{"尝试接管 ECM 和主机网络"}
    retained -->|无| full["准备完整拓扑，按 EG912 或完整路径进入拨号"]
    adopt -->|ECM 和网卡可用，IP、路由和 ping 均通过| online["SUCCESS：发布接口，更新 NET 灯"]
    adopt -->|ECM 和网卡可用，主机网络未通过| check["CHECK_CONNECTION：先复查网络"]
    adopt -->|ECM 或网卡接管失败| soft["REDIAL_AT：先软恢复，硬恢复仍受保护"]
    full --> setup["AT → SIM → 注册 → PDP/ECM → 主机网络"]
    setup --> network["CONFIGURE_NETWORK：等待网卡与配置地址路由"]
    soft -->|数据通路恢复| network
    network --> check
    check -->|探测成功| online
    online -->|周期复查| check
    check -->|每组连续 5 次失败| ladder["依次尝试 DHCP、AT 重连和模组恢复"]
    ladder -->|前三类未耗尽| check
    ladder -->|耗尽，完整路径| select_net["运营商选择"]
    ladder -->|耗尽，EG912| retry["重新开始恢复循环"]
```

接管分支给出两个拨号循环的起始状态。图中恢复阶梯回到复查，表示各级完成相应尝试后的检查，过程中仍有地址配置、失败回退和冷却。启动分支依据 `rk3506j/dial/rk3506j_dialer.cpp:2380–2429,3392–3423,3658–3689,3747–3778`。

完整拨号以 `WRITE_TO_MODEM` 中的基础 AT、`CFUN?`、`CPIN?`、CID 1 设置、CEREG 注册、`CGACT` 和 `QNETDEVCTL` 为主。写命令返回异常时，部分路径重新查询实际状态确认是否已生效。未配置 `MODEM_PDP_APN` 保留模组配置，配置了 APN 时以 `MODEM_PDP_TYPE` 指定类型或默认 `IPV4V6`，保留网络保护期间限制修改。之后等待网卡，运行目标接口 DHCP，条件允许时根据 `CGCONTRDP` 尝试静态 IPv4/路由。 `CONFIGURE_NETWORK` 返回成功只代表已完成接口等待和相关尝试，在线仍由 `CHECK_CONNECTION` 的绑定接口 ping 判定。依据 `rk3506j/dial/rk3506j_dialer.cpp:986–1092,1695–1821,3460–3579,3830–3963`。

| 项目 | EG912 精简循环 | EC200A 外挂 / 未知模组完整循环 |
| --- | --- | --- |
| 数据接口等待参数 | 30 × 2 秒 | 5 × 2 秒 |
| 连续探测失败后的恢复 | 每积累 5 次连续失败评估并推进恢复，依次重做 DHCP、AT 数据通路和模组恢复，各阶段至多 2 轮 | 前三段相同，耗尽后还可进入运营商选择 |
| 运营商选择 | 阶梯耗尽后转回失败重试 | 先试缓存 PLMN，否则扫描，手动选择后用 `COPS?` 回读校验选中目标。扫描无候选与候选用尽走不同状态 |
| 保留网络及硬件 | 同受保留连接处理和恢复门控约束 | 同左。 `MODEM_PHYSICAL_POWER_CYCLE` 为 `1/true/TRUE` 才允许可配置的物理断电动作，还要看当前阶段、模组和冷却 |

服务首次接口等待默认 360 秒，REP 与 PUB 的重绑线程独立于拨号，字段还可能晚于首条公网探测更新。 `SUCCESS` 周期回调接口，而服务把第一个成功公布的接口交给流量线程。进一步核对 AT 事务、缓存格式、事件接线和设备读数见 [RK3506J 源码分析](rk3506j/RK3506J_modem_mng_源码分析.md) 与 [远控流程](remote_control/远控流程与联网快恢复分析.md)。

<a id="shared"></a>
## 九、共享模块：状态、身份、流量、日志与事件

### 1. 38001 状态请求的字节协议

`NanoReqHandler` 建立 nanomsg `NN_REP`，接收超时 1000 ms，发送超时 3000 ms。当前 RTMS 客户端按 JSON 文本长度发送，既有调用方也可在完整对象之后添加空白或终止 NUL。示例请求中的 `ts` 是客户端毫秒时间。

```json
{"ts":1796000000000,"status":{"network":["cellular"]}}
```

```mermaid
sequenceDiagram
    participant C as rtms_client / 本机请求方
    participant R as NanoReqHandler
    participant S as ModemReqHandler
    participant D as 拨号缓存 / Linux / AT
    C->>R: NN_REQ，JSON 字节及实际长度
    R->>R: 有界解析并检查 status.network
    R->>S: getStatus()
    S->>D: 读取各平台的状态来源
    D-->>S: 回调缓存、内核接口或实时查询
    S-->>R: cellular JSON 对象
    R-->>C: NN_REP，秒级 ts + status.network.cellular + NUL
    C->>C: 解析已知字段并标记数据更新
```

1. `nn_recv(..., NN_MSG, ...)` 返回实际字节数，`modemParseJsonFrame()` 使用 `cJSON_ParseWithLengthOpts()`。完整 JSON 后允许空白、NUL，正文 NUL、截断和第二段额外负载会被拒绝。
2. EG25 与 EC200A 允许对象后通过空白分隔的已知 `--raw` 后缀，再允许末尾填充。AG35 虽也定义 `USE_EC200A_DIAL`，但被 `QL_MODULE_PLATFORM_AG35` 条件排除。i.MX6ULL 和 RK3506J 也不启用这个兼容分支。
3. 当前要求 `ts` 和 `status` 存在，`status.network` 为数组。遍历时跳过非字符串，匹配字符串中包含 `cellular`。成功应答嵌套 `status.network.cellular`，外层 `ts=time(NULL)`，发送长度为 JSON 字节数加终止 NUL。
4. 空闲接收超时、EINTR 与实际套接字错误分别处理。不可解析帧、缺少结构或不匹配的请求没有正常状态应答。连续 10 次非超时接收错误进入套接字重建，重建失败后等待 5 秒。查问题时结合 `[NANOMSG]`、请求端对收到的长度和字节记录、REP 绑定结果与当前平台的 `getStatus()` 实现。

源码位置为 `nanomsg_process.hpp:164–241`、`nanomsg_json_frame.hpp:10–49`、`nanomsg_process.cpp:1377–1556`。SDK 客户端组包与数据更新见 SDK 根 `apps/rtms_client/src/data_proc/network_req.c:65–122,494–514,609–637`。

<a id="cellular-fields"></a>
### 2. `cellular` 状态字段与判定口径

| 字段 | 来源和解释 |
| --- | --- |
| `model`、`md_sw_ver`、`md_hw_ver` | 模组查询及平台回退值。应用的 `rtms_<平台>_<版本>` 由各自 `version.h` 与 `/tmp/dial_version` 提供 |
| `imei`、`imsi`、`iccid` | 设备或 SIM 身份，详见下节。缺 IMEI/IMSI 回退 `"000"`，ICCID 可能为空字符串 |
| `phonenum`、`lac`、`cellid` | `phonenum` 固定 `"186"`。LAC、Cell ID 在空值或值太短时回退 `"271a"`、`"0d176547"`。回退值只说明 IPC 返回了默认内容 |
| `csq`、`roaming`、`operator`、`plmn`、`register` | 信号、漫游、运营商和注册。先读取 PLMN 再取运营商名，PLMN 空值可见 `"99"`。EC200A/AG35 用 PLMN 等于 `46000` 区分 `CHINA MOBILE` 与其余全部报 `CHN-UNICOM`，此枚举无法表达任意海外运营商。它们用 CREG 值 5 判漫游，EG25 的 `roaming` 当前为 0，外挂平台看注册快照。EC200A、AG35、EG25 的 `register` 返回 `"undefined"`，外挂平台同样返回快照字符串 |
| `network_type` | 公共 getter 当前固定返回 1。EG25 实际通道另查 `/tmp/network_type`，含 0/1/2 三态 |
| `network_online` | 请求时调用独立探测。EC200A、AG35、EG25 走 `8.8.8.8:53` TCP，未强制绑定蜂窝接口，RK3506J 走绑定接口的 `223.5.5.5:53` TCP，i.MX6ULL 再查接口 IPv4、默认路由及绑定接口 TCP |
| `ip`、`gateway` | EG25 从内核/SDK 组合快照填入，RK3506J 的 `getGateway()` 固定查 `eth1` 的 IPv4 默认路由，只提取合法 `via` 地址，即使拨号实际使用其他网卡也不切换查询接口。EC200A、AG35、i.MX6ULL 在已有 IPv4 时用末位改成 1 的兼容值。精确网关以实际路由和数据通路为证 |
| `dns1`、`dns2`、`apn` | 公共 `getDns()` 读取 `/etc/resolv.conf` 的前两条 nameserver，并一般以 `8.8.8.8` 补缺。打开文件失败会在重置缓存前返回，此时 `getStatus()` 仍继续组包，对已有值去除 `#` 后附注，DNS1 仍空时才会产生带尾点的字面量 `"8.8.8.8."`。EG25 的 IPC APN 固定是 `"eg25_develop"`，当前拨号 APN 应查 profile 或日志。EC200A/AG35 经 `serial_atcmd AT+CGDCONT?` 和正则解析，匹配不到可返回 `"unknown"`。外挂平台调用 `refreshApn()` 后读快照 |
| `tx`、`rx` | 历史累积字节各除以 1024 后的整数，字段类型为 JSON 数字 |
| `pdn_status`、`dial_failure`、`sim_slot` | i.MX6ULL 增加前两项，失败字段只在非空时发布。存在且可解析时会附 `/tmp/sim_slot_status.json`，AG35 用当前身份快照中的 ICCID 替换槽位 JSON 内的对应项 |

一次 `getStatus()` 有快照、实时查询和连接探测，多字段的更新时间可能不同。三类容易同时出现在同一设备上的读数是 SDK/PDP 连接态、拨号循环探测、请求时的 `network_online`，它们的目标和触发频率不同。依据 `nanomsg_process.cpp:68–264,1099–1163,1239–1291`。

### 3. SIM 与设备身份的并发边界

- **EC200A、AG35。** SIM 状态回调仅更新 READY 位和会话代次，显式切卡时调用 `quectel_identity_invalidate()`。拨号路径执行 `quectel_identity_refresh()`，用 SDK 获取 ICCID/IMSI，使用安全 AT 助手取 IMEI。刷新期间若会话改变，丢弃本次 SIM 采样，查询线程按代次检查快照。ICCID/IMSI 每字段最多 5 次，间隔 30 秒，新的 READY 会话重新开预算，重复的同状态通知延用本代。IMEI 属于设备，SIM 切换不会把已缓存的设备身份一并清空。依据 `quectel_sim_identity.cpp:14–156`。
- **EG25。** 拨号状态机区分物理 SIM、Roamlink 与切换中。切换期间保留上次已发布的 ICCID/IMSI 对，跳过 AT 补采。进入稳定通道后，以待发布的一对值为单位更新。物理 SIM 分支可直接提供已取得的一对，缺失项由主循环用 `CIMI`、`QCCID` 按 30 秒、每字段最多 5 次 AT 尝试补齐。AT 口忙时当轮跳过。直到两项各自取得值或耗尽次数再一起发布，`+QCCID` 解析允许末尾 `F/f`。依据 `eg25/dial/dial.c:30–43,1752–1824`、`eg25/main.c:153–163`、`nanomsg_process.cpp:612–756`。
- **i.MX6ULL、RK3506J。** 平台拨号器在已确认的 AT 口读设备和 SIM 信息，把解析结果交给 `PlatformModemState`。查询线程消费平台数据，少数实时字段有各自的 AT 触发条件。遇到空值先查串口拓扑、AT 回复、SIM READY 和采集时机，再看 IPC 展示回退。依据两平台 `state/platform_modem_state.*` 及 `at/quectel_parser.*`。

### 4. 64 位接口流量、月账、历史和持久化

```mermaid
flowchart LR
    sysfs["sysfs ifindex / rx_bytes / tx_bytes"] --> valid["读前后 ifindex，核对有效样本"]
    valid --> acc["Accounting：基线、重建、计数回退、月份"]
    acc --> db["SQLite 同事务写月度与历史"]
    acc --> status["历史字节快照 → cellular.tx/rx"]
    acc --> limit["月总字节超正阈值 → 事件 6"]
    sysfs --> diag["EC200A 独立 TX/RX 空闲诊断"]
```

1. `getCCINetStats64()` 按完整网卡名读 `/sys/class/net/<iface>/`。两次 ifindex 夹住 RX/TX 读取，同一批读数无法验证时返回读取失败，调用者把这次视为缺样。旧的窄类型接口仍有兼容入口。
2. `Accounting::observe()` 首个有效样本建立基线。相同接口且方向计数递增时只加差值。ifindex 改变时两方向都从新接口计数起算，单向回退时该方向从当前值起算。累计使用 64 位并防止加法溢出。
3. `TrafficMonitor` 约每 10 秒采样，约每 6 轮尝试持久化。 `/usrdata/traffic_record.db` 的 `MonthlyTraffic` 和 `HistoryTraffic` 使用既有 REAL 数值列。两表以事务初始化，每个空表预填 60 行 1970 零值记录。启动恢复读取各表最新值，更新时重用最旧行。SQLite 延迟可用时只合并已保存数据一次，某次写失败会回滚两表并保留内存累积。
4. 计费月份由本地墙钟提供，月度和历史量口径独立。可用计费月须满足 `YYYY-MM` 格式且不早于 2000-01。暂时跳到未来月份后，提交前回拨会恢复正确月份的累计，并把临时未来月份的增量并入纠正后的月份。历史累计与采样基线不变。写盘时间早于已保存时间时跳过本次持久化。DB 提交成功后才确认保存月份并清理用于回退的临时月份。时钟在两次样本之间跨月时，增量按采样时所处月份归属。
5. `parse_config.hpp` 从 `/etc/config/config.json` 的 `config.data.C020102` 取限额。EC200A、AG35、i.MX6ULL、RK3506J 应用数值，异常/缺键走 `0xffff` 回退，字符串形式保留初值。EG25 入口读到局部变量，当前未调用 `set_packet_limit()`，公共静态限额保持 0。EG25 的接口赋值、线程启动判断与采样边界见 [EG25 流量监测](#eg25-traffic)。事件 6 在月 RX+TX 字节严格超过正阈值时按超过样本次数节流，第一次及之后每新增 10 次超限采样尝试发布。配置描述允许最高 4294967295，解析器却把 JSON 数从 double 直接转换到有符号 int，超出 int 可表示范围的值没有可靠的转换语义。缺键回退的 65535 是正阈值，仍满足参与限额判断的条件。依据 SDK 根 `apps/rtms_client/doc/config_desc.json` 的 `C020102` 项、`parse_config.hpp:15–29,61–78` 与 `nanomsg_process.hpp:440–445`。

实现位置为 `nanomsg_process.cpp:1312–1359`、`nanomsg_process.hpp:375–614`、`traffic_sql/traffic_accounting.hpp:12–211`、`traffic_sql/sql_traffic.hpp:72–122,186–328`、`eg25/main.c:98–116,153–172`。设备上单次接口计数、月累积和历史累积是三个不同数据源。

### 5. PUB 事件、日志和现场标记

48001 是本机 `NN_PUB`。 `NetWork_EventPublisher::pub()` 在互斥锁内组包，使用秒级时间，`names` 与 `data` 内各行字段按位置对应，`event` 函数参数不另占一列。示例为结构示意。

```json
{
  "ts": 1796000000,
  "event": {
    "all": {
      "names": ["ts", "event_code", "description"],
      "data": [[1796000000, 6, "packets over limit"]]
    }
  }
}
```

| 事件与记录 | 触发位置 |
| --- | --- |
| 事件 6 | 公共限额线程的月累积超过阈值 |
| 事件 7 | 公共无流量监测在同一接口两次计数相同时可发布 `NoTraffic`。EG25 的现场读数需同时排查[接口配置和启动条件](#eg25-traffic)。i.MX6ULL/RK3506J 的拨号连接丢失路径直接发布事件 7，描述不同 |
| 事件 208/209 | EG25 主循环约每 5 秒采样，在 CSQ <20 或 >25 各持续至少 300 秒后发布 208 或 209。达到条件且一直维持时每轮可能再发。两个计时器独立，209 分支未要求先发生过 208。AT 解析失败返回 -1，同样满足低信号分支的 `<20` 条件，不能单凭事件断定实际 RF 信号低。 `fault_report/` 另定义 SIM、信号和网络的事件，EC200A/AG35 入口的相应独立监测对象处于注释状态 |
| 拨号 SD 日志 | `logging/logger_sd.c` 写 `/media/sdcard/dial_log`。以 2020-01-01 对应 epoch 作为时钟门槛，未满足时用 `unsynced/`，满足后按本地日期目录写日志。初始化空间门槛 500 MiB，默认日期保留 40 天，未同步目录保留最新 20 个，另有 1024 MiB 空间清理目标 |
| CP dump 与抓取 | EC200A/AG35 的诊断准备可把 `/media/sdcard` 绑定到 `/sdcard`，两平台头文件当前关闭同步 dmesg/logcat 和实时 logcat 开关。CP 日志介质另受模块固件配置控制，任务启动和故障快照日志仍有各自调用点 |
| 心跳与重启线索 | EC200A/AG35 看 `[INIT]`、`[EVENT]`、`[RECOVERY L*]`，EG25 看 `[STATE]`、进度/observer、`[ROAMLINK]`，外挂看 USB、AT、DHCP、`[FAST-BOOT]`、`[INTERNET-READY]`。串起过程时同时记录墙钟和单调运行时间 |

依据 `nanomsg_process.hpp:261–372,547–584`、`eg25/main.c:153–207`、`logging/logger_sd.c:25–40,258–431,489–578`、`{ec200a,ag35}/diag/`。 `fflush()` 将缓冲交给内核，突然断电后的保留情况仍取决于内核、文件系统与写入时机。

<a id="troubleshooting"></a>
## 十、设备排查与术语

### 1. 按症状找第一处失败

| 症状 | 源码链路与现场证据 |
| --- | --- |
| 进程未启动或反复退出 | 先查 `/tmp/dial_version`、启动日志、二进制版本、`sw_mng` 配置和 CPActive。区分 IPC 绑定失败、串口所有权失败、首次接口等待超时、恢复触发 `exit(1)`。EG25 另查依赖程序和 AT 启动状态 |
| SIM READY 但不注册 | 取 CPIN/CEREG 原始应答、CSQ/QENG、PLMN、profile 和 `COPS?`，AG35 配合物理槽及选网 worker，EG25 配合生效策略与手动锁网状态 |
| 注册成功但无数据 | OpenCPU 查 SDK 呼叫状态、APN profile、回调地址和接口。外挂查 CID、QNETDEVCTL、网卡枚举与 DHCP。分别确认 PDP、IPv4 和默认路由 |
| 有 IP 但业务不通 | 查默认路由落在哪块网卡、绑定接口的探测与 DNS，再查真实业务的目标地址和应用日志。公网 IP 探测通过时，DNS 错配仍能导致按域名的服务失败 |
| EG25 长时间不恢复 | 同一时间线核对 `/tmp/dial_status`、`/tmp/network_type`、当前/上次成功探测、`reg_timeout_handler`、`is_func_called`、profile 和 `[RECOVERY L*]` |
| AG35 意外换卡或未回主槽 | 核对 `dualsim.json`、`/tmp/sim_slot_status.json`、`[SLOT]`、`[OPER]`、SM last-good 时间戳。检查 A/B/C6 触发条件、切槽预算及是否启用了回探 |
| RK3506J 唤醒后断业务 | 先看 `[FAST-BOOT]` 的 AT 端口、PDP/MQTT/CID、ECM、DHCP、接口 IP/路由和耗时，再看 `[INTERNET-READY]` 与后续连接。检查是否进入保留保护，以及何时允许完整恢复 |
| 38001 超时或字段不对 | 先固定实际发帧长度、末尾字节和平台版本。查 REP 绑定、解析日志、串口拥塞、请求时 TCP 探测，再定位字段各自缓存或采集路径 |
| 流量跳变、限额不发布 | 核对接口名、ifindex、RX/TX 原始计数、计费月份、`C020102` 和两表时间戳。EC200A 的 10 秒单向空闲日志与 48001 事件 7 属于不同监测链 |

现场取证可先读进程、状态和网络文件，再与同一段拨号日志对齐。下列命令均为读取。最后两项状态文件按平台存在，输出可含完整 SIM 身份，分享记录前先遮蔽。

```bash
date '+%F %T %z'
cat /proc/uptime
cat /tmp/dial_version
pidof modem_mng
ip -br addr
ip route show
cat /etc/resolv.conf
cat /tmp/dial_status /tmp/network_type
cat /tmp/sim_slot_status.json
```

沿[各层联网证据](#online-evidence)定位第一处失败。恢复阈值从程序各自记录的故障起点算起，采样、冷却和等待会影响实际动作时间。卡或账户是否停用需由运营商侧确认。

### 2. 术语速查

| 名称 | 源码中的作用 |
| --- | --- |
| QuecOpen / OpenCPU | EC200A、AG35、EG25G 的应用运行在模组操作系统侧，经厂商 SDK 控制 SIM、注册与呼叫 |
| APN / PDP / CID | APN 决定数据接入配置，PDP 表示数据上下文，CID 是 AT 接口的上下文编号。厂商 SDK 的 APN profile 和 call ID 是另一层编号 |
| `CPIN` / `CEREG` / `CSQ` / PLMN | 依次用来观察 SIM 就绪、分组注册、信号和运营商编号。比如常见 `CEREG=1/5` 分别表示 home、roaming 注册 |
| ECM / QNETDEVCTL / DHCP | 外挂场景先让模组建立 USB 侧数据通路，再给主机网卡配置 IP 与路由。主机拿到地址后才进入数据可达性检查 |
| MCM / DSI / QMI | EG25 SDK 数据通路所用接口和库。RTMS 可观察呼叫状态、profile 和地址返回，厂商库内部实现由 SDK 提供 |
| Roamlink / RBMaster | EG25 的另一个数据通道和服务程序，由策略选择并由本机 TCP 控制 |
| REQ/REP、PUB/SUB | 38001 为按请求返回状态，48001 为异步发布事件。IPC 消费侧是否更新数据由各自回调及业务条件决定 |

<a id="verification"></a>
## 十一、本次核验、复查命令与相关资料

### 1. 核验账目与证据来源

对固定提交列出 `apps/modem_mng/` 的 162 个跟踪文件，用五个平台的 `compile_commands.json` 与编译器生成的 `CMakeFiles/modem_mng.dir/**/*.o.d` 对账。每个目标单独统计，其后两列按路径取并集。这里的「被包含头文件」表示编译器依赖中实际出现，头文件内部禁用的条件分支仍按调用与编译条件单独读。

| 平台 | 生产编译单元 | 被包含的本组件头文件 | 拨号入口及重点判定 |
| --- | ---: | ---: | --- |
| EC200A | 17 | 26 | `ec200a/main.cpp:78–237`、`ec200a/dial/dial.cpp:707–1626`，启动、数据回调、首连、超时与恢复门槛 |
| AG35 | 19 | 28 | `ag35/main.cpp:78–234`、`ag35/dial/dial.cpp:593–1784`，另回查槽位、选网和二者互斥 |
| EG25G | 18 | 23 | `eg25/main.c:58–230`、`eg25/dial/dial.c:672–2478`，另回查 Roamlink、SMD AT、APN 与通道状态源 |
| i.MX6ULL | 17 | 26 | `imx6ull/service/modem_service.hpp:67–190`、`imx6ull/dial/imx6ull_dialer.cpp:905–1815`，另回查 USB、PDP 到 DHCP、快照与恢复 |
| RK3506J | 20 | 28 | `rk3506j/service/modem_service.hpp:69–222`、`rk3506j/dial/rk3506j_dialer.cpp:3365–4115`，另回查端口所有权、启动接管、软硬门控和两条循环 |
| 路径取并集 | 61 | 81 | 共 142 个文件进入至少一个默认生产目标 |

其余 20 个跟踪文件逐一对账如下，合计 `142 + 20 = 162`。

| 类型 | 数量 | 原因和路径 |
| --- | ---: | --- |
| 构建、版本记录和忽略文件 | 3 | `CMakeLists.txt` 控制目标，`CHANGELOG.md` 只作历史定位，`.gitignore` 针对工作树 |
| 安装数据 | 1 | `ag35/config/dualsim.json` 由 AG35 安装到 `/usr/dial`，运行时按文件和缺省规则读取 |
| 独立主机测试 | 4 | `rk3506j/at/at_channel_test.cpp`、`device/at_port_cache_test.cpp`、`device/modem_device_test.cpp`、`startup/retained_network_probe_test.cpp`，路径后三个也在 `rk3506j/` 下 |
| 外挂参考脚本 | 3 | `rk3506j/scripts/{4g_bringup.sh,S53start_4g,at2.sh}`，当前生产安装规则省略 |
| EG25 历史文件 | 7 | `eg25/json_old/{cJSON.c,cJSON.h,cJSON.d,cJSON.o}`、`eg25/nw/ifconfig.c.bak`、`eg25/opt_iniparser/{dictionary.d,iniparser.d}`，均未进入本次生产编译依赖 |
| 已停用 WiFi 监测源 | 2 | `fault_report/WiFiMonitor.{cpp,h}_todel`，五个目标均未编入 |

可在固定提交运行 `git ls-tree -r --name-only 1eb5dd83 apps/modem_mng` 复查总数。每个平台由 `compile_commands.json` 过滤 `CMakeFiles/modem_mng.dir` 找编译单元，再从该目标的 `.o.d` 提取组件路径并去重，两类路径取并集后与 Git 清单做差。

文件数描述构建归属。行为结论按源码调用关系、构建产物或实际运行记录逐项取证。板端、固件内部和外部服务的待验范围见本章第 4 节。

### 2. 五平台交叉构建

基于干净的 `1eb5dd83`，使用 CMake 3.28.3 分别在临时目录配置五个完整 SDK 构建树，以 `WITH_RTMS_CORE=1` 和各目标 `cross-profiles/` 工具链配置选择分支。复用每个平台已生成的依赖头文件与库，执行 `cmake --build <build_dir> --target modem_mng --parallel 2`。再用 `compile_commands.json` 统计目标编译单元，以 `file` 和 `strings` 核对 ELF 和版本。

| 平台 | 交叉 GNU C++ | 编译单元数 | 结果与 ELF 展示版本 |
| --- | --- | --- | --- |
| EC200A | 8.4.0 | 17 | 通过，ARM 32 位，`rtms_ec200a_1.31.12` |
| AG35 | 13.3.0 | 19 | 通过，ARM 32 位，`rtms_ag35_1.32.0` |
| EG25G | 4.9.3 | 18 | 通过，ARM 32 位动态 ELF，`rtms_eg25_1.31.20` |
| i.MX6ULL | 4.9.4 | 17 | 通过，ARM 32 位，`rtms_imx6ull_1.25.1` |
| RK3506J | 10.3.1 | 20 | 通过，ARM 32 位，`rtms_rk3506j_1.28.6` |

这次构建验证 CMake 平台选择、编译与链接。使用的是已有 SDK 依赖库，第三方从头构建、完整打包安装、实际板卡拨号和业务链路未验证。

<a id="runtime-verification"></a>
### 3. 主机测试与 ARM 仿真

| 核验 | 结果和覆盖范围 |
| --- | --- |
| RK3506J 仓库内置 CTest，GCC/G++ 13.3.0 | 4/4 通过。覆盖 PTY AT 正常响应、超时和换口，AT 端口缓存，模拟 USB 设备发现，以及保留 MQTT/PDP 解析与分类。构建发出一条 `logging/logger_sd.c:455` 的 `-Wformat-truncation` 警告，位置为旧平铺日志迁移 |
| 公共 JSON 帧解析临时样例 | 直接编译基线的 `nanomsg_json_frame.hpp`，复核时链接由 SDK 自带 `cJSON-1.7.15.tar.gz` 在主机编译的源码。8/8 通过，覆盖无终止 NUL 的 JSON、填充、后缀开关与边界、截断、第二段 JSON。平台是否开启后缀由源码宏和交叉编译入口确认 |
| 流量算法临时样例 | 直接编译 `traffic_accounting.hpp`，5/5 通过，覆盖首样本、差值、单方向计数回退、网卡重建跨月和提交前时钟回拨。样例验证内存记账 |
| EG25 地址选择与 PDP 缓存临时样例 | 6/6 通过，覆盖忽略以太网、按 metric 选择蜂窝默认路由、并列歧义、无默认路由时唯一地址、网关按 IP 匹配及断线移除缓存 |
| EG25 ARM 仿真 IPC | 11/11 通过。使用五平台交叉构建生成的 EG25 `nanomsg_process.cpp.o` 和 `nanomsg_process_wraper.cpp.o`，配 SDK 库，在 QEMU 8.2.2 上通过真实 nanomsg `inproc://` 套接字验证。用测试替身替代模组 AT、SD 日志和公网 TCP，保留原始 IPC 处理函数、JSON 组包及 C 包装层。核对普通/旧格式请求、无效尾部后仍可再查询、状态字段类型、事件布局和停机等待 |
| SQLite 主机内存库临时样例 | 7/7 通过，通过链接包装把生产路径映射到内存库并略去日志目录创建。使用生产 `TrafficDatabase` 代码核对初始化、两表提交、读回、第二表故障后的手动回滚及最新记录时间非法时拒读。这项样例覆盖数据库方法，`TrafficMonitor` 的自动回滚由调用链静态确认 |

ARM 仿真中，合法 REQ 得到携带结束 NUL 的 cellular 响应，`ts` 为秒，`register` 为字符串，`network_type` 为数字 1，且缺少 `sim_present`。已验证一次无效后缀请求无回复，随后重新创建请求端仍可正常查询。调用原 `stopNanoReqHandler()` 后 1.4 秒仍在等待，测试端直接调用原 `set_isExit(true)` 后等待结束。这两次观测覆盖包装层，没有通过真机 SIGTERM 触发主程序退出。

主机 CTest 可在未加载交叉工具链的 shell 中复跑。独立配置组件时，依赖包配置路径可以使用当前开发机已生成的 SDK 构建树。

```bash
source_dir=/home/tronlong/lyp/code/rtms_sdk/apps/modem_mng
sdk_packages=/home/tronlong/lyp/code/rtms_sdk/build_rk3568/3rdparty
test_build_dir=$(mktemp -d /tmp/modem-mng-host.XXXXXX)
env -u QL_MODULE_PLATFORM cmake -S "$source_dir" -B "$test_build_dir" \
  -DMODEM_MNG_BUILD_RK3506J_UNIT_TESTS=ON \
  -Dlibev_DIR="$sdk_packages/libev" -Dnanomsg_DIR="$sdk_packages/nanomsg" \
  -Dopenssl_DIR="$sdk_packages/openssl" -Dtbox-common_DIR="$sdk_packages/tbox-common" \
  -Dcjson_DIR="$sdk_packages/cjson" -Duthash_DIR="$sdk_packages/uthash" \
  -Dappmng_DIR="$sdk_packages/libappmng" -Dledcontrol_DIR="$sdk_packages/ledctl"
cmake --build "$test_build_dir"
ctest --test-dir "$test_build_dir" --output-on-failure
```

### 4. 真机或完整进程待核验项

| 尚未验证的行为 | 需要的证据 |
| --- | --- |
| 五平台的实际启动、重拉和灯态 | 完整包、运行清单、已安装动态库、设备树、守护日志及 GPIO 或实物动作。EG25 的信号退出还需观察线程是否卡在 REQ/REP join |
| EC200A 和 AG35 的回调、恢复时序与双卡切换 | 正确固件、真实 SIM 与运营商覆盖，串起 CPIN、注册、SDK 呼叫、PDP、路由和探测，记录冷却及实际动作 |
| EG25 的 Roamlink 登入、license 和通道切换 | 实际 RBMaster 版本及服务回执，成功/失败通道、AT、接口、配对身份和流量变化 |
| 两个外挂平台的 USB、AT、DHCP 和掉线 | 真实板卡与模组枚举、USB 供电、主机路由和租约。RK3506J 还需带保留 MQTT/PDP、无保留网络及接管失败样本 |
| IPC 完整服务及下游显示 | 板端 38001/48001 TCP、完整进程启动、真实模组查询耗时、消费者版本与输出。ARM 仿真已覆盖 EG25 公共服务在进程内的套接字往返、帧和字段，TCP 和板级依赖待核验 |
| 流量持久化现场行为 | 目标文件系统、SQLite 版本、存量数据和设备校时/断电场景。主机 SQLite 样例使用内存库 |

### 5. 按固定提交复查源码

```bash
sdk=/home/tronlong/lyp/code/rtms_sdk
rev=1eb5dd832b23bb399d236911f3cd9658b89894ff
git -C "$sdk" show "$rev:apps/modem_mng/CMakeLists.txt" | nl -ba
git -C "$sdk" show "$rev:apps/modem_mng/nanomsg_process.cpp" | nl -ba
git -C "$sdk" diff e2112e25 "$rev" -- apps/modem_mng
```

- [本目录资料索引](README.md) 与 [维护说明](AGENT.md) 提供基础路径、工具链和专题入口。版本差异仍以各文档标注的日期、提交为准。
- [RTMS SDK 拨号机制](docs/architecture/DIAL_MECHANISM.md)、[恢复与 Roamlink 分析](docs/analysis/recovery_and_roamlink_analysis.md) 和 [双卡真机测试矩阵](test/双卡_L0-L3_真机测试矩阵.md) 对应机制和现场用例。
- [i.MX6ULL 平台走读](imx6ull/IMX6ULL_MODEM_MNG_源码分析.md)、[RK3506J 平台走读](rk3506j/RK3506J_modem_mng_源码分析.md) 提供板级专项细节。
