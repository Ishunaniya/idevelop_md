# modem_mng 工作区指南

## 路径、范围与证据

| 项目 | 路径或基线 |
| --- | --- |
| 当前 Codex 工作区 | `/home/tronlong/lyp/perCode/idevelop_md/rtms_sdk/modem_mng`，Git 根为 `/home/tronlong/lyp/perCode/idevelop_md` |
| 生产源码 | `/home/tronlong/lyp/code/rtms_sdk/apps/modem_mng`，Git 根为 `/home/tronlong/lyp/code/rtms_sdk` |
| 本文核对的源码 | `develop/rtms_sdk_v1.3_20240408_dc_switch`，`e2112e250f8ac0df4c57d41650ba08b7d3f76f8b` |
| 本次构建/导出链核对 | `/home/tronlong/lyp/code/install_toolchain.sh`；RTMS SDK HEAD `1eb5dd832b23bb399d236911f3cd9658b89894ff`；独立 EG25 `open_dial_for_artery` HEAD `e4930fd3286bc5c6b5777ebd90b90757939cadd7` |

- 本目录存放分析、手册、现场资料和自测材料。生产源码路径在下文中以 `apps/modem_mng/` 为基准，显式标明「SDK 根」的路径以 `rtms_sdk` 为基准，Markdown 相对链接指向当前资料工作区。
- 开始工作时分别检查两个检出的 `git status --short --branch` 和 `git rev-parse HEAD`。资料任务在当前工作区写入。源码变更、构建、提交和部署按各自任务授权执行，并在对应 Git 根核对变更。
- 用当前 `CMakeLists.txt` 确认目标实际编入的入口、文件和宏，再沿调用点核对运行行为。用 `version.h` 和入口核对版本，用设备上的 `/tmp/dial_version` 与启动日志核对正在运行的版本。`CHANGELOG.md`、Git 历史和资料文档用于追溯，按记录时的提交解释。例如本基线 EG25 的版本头为 `1.31.20`，源码更新日志顶部为 `1.31.19`。

## 源码导航

在本基线下，源码组件的 `git ls-files -- .` 列出 162 个跟踪文件，分布在根层和 11 个一级目录。下面给出所有一级目录的维护入口。SDK 根的关联应用按接口调用点追查。

| 路径 | 改动时首先核对 |
| --- | --- |
| 根层 | `CMakeLists.txt` 与 `CHANGELOG.md`，`nanomsg_process*` 的 C++ 服务与 C 接口，`nanomsg_json_frame.hpp` 的消息边界，`parse_config.hpp` 的配置解析，`quectel_sim_identity.*` 的 SDK SIM 会话 |
| `ec200a/`、`ag35/` | `main.cpp`、`dial/` 和 `dialer*.hpp` 的入口与接口，`apn/`、`at/`、`data_call/`、`nw/`、`sim/` 的 SDK 封装，`diag/` 的采集，`misc/` 的温度和目录清理，`test_utils/` 的输入、计时和 SDK 错误码辅助。AG35 额外有 `slot/`、`oper/`、`config/` |
| `eg25/` | `main.c`、`dial/` 的入口和状态机，`at/` 与 `diag/` 的串口和观察器，`sim/`、`nw/` 的 MCM 访问，`apn/` 的配置选择，`tz/` 的时区保存和 `opt_iniparser/` 的 INI 读取。`json_old/`、`*.d`、`*.o`、`*.bak` 的编入情况按 CMake 清单查证 |
| `imx6ull/`、`rk3506j/` | `main.cpp` 与 `service/` 组织进程，`device/` 枚举，`at/` 负责 AT 传输和解析，`dial/` 管理状态机，`nw/` 做 DHCP 和网络探测，`state/` 对接状态读取。i.MX6ULL 有 `led/`，RK3506J 另有 `startup/`、端口缓存、`scripts/` 和测试 |
| `cc_deque/`、`fault_report/` | 前者提供 C 队列及辅助函数，后者提供网络、信号和 SIM 监测。`WiFiMonitor.*_todel` 留在源码树供查阅，目标源文件清单列出编入的监测实现 |
| `logging/`、`traffic_sql/` | 日志落盘与清理，以及流量采样后端、SQLite 读写和 C 接口 |
| `roamlink/`、`status/` | EG25 的 Roamlink 进程、策略及证书路径，和 `/tmp/dial_status` 的状态序列化 |

## 构建矩阵

SDK 根 `CMakeLists.txt` 先纳入 `3rdparty/` 并把应用的依赖查找指向本次构建树，再纳入 `apps/`。`apps/CMakeLists.txt` 在 `WITH_RTMS_CORE=ON` 时启用 `modem_mng`，该选项默认 `OFF`。生产目标在交叉编译时按环境变量 `QL_MODULE_PLATFORM` 选平台，生成同名进程 `modem_mng`。

| `QL_MODULE_PLATFORM` | 入口 / 主拨号实现 | C++ 标准及选择宏 | 版本头的常规版本 |
| --- | --- | --- | --- |
| `EC200A` | `ec200a/main.cpp` / `ec200a/dial/dial.cpp` | C++14，`USE_EC200A_DIAL`，`QL_MODULE_PLATFORM_EC200A` | `1.31.11` |
| `AG35` | `ag35/main.cpp` / `ag35/dial/dial.cpp` | C++14，`USE_EC200A_DIAL`，`QL_MODULE_PLATFORM_EC200A`，`QL_MODULE_PLATFORM_AG35` | `1.32.0` |
| `EG25G` | `eg25/main.c` / `eg25/dial/dial.c` | C 入口和 C++11 公共服务，`USE_EG25_DIAL`，`QL_MODULE_PLATFORM_EG25G` | `1.31.20` |
| `MCIMX6Y2CVM08AB` | `imx6ull/main.cpp` / `imx6ull/dial/imx6ull_dialer.cpp` | C++11，`USE_IMX6U_DIAL` | `1.25.1` |
| `RK3506J` | `rk3506j/main.cpp` / `rk3506j/dial/rk3506j_dialer.cpp` | C++14，`USE_RK3506J_DIAL`，`USE_EG912_MINIMAL_DIAL` | `1.28.6` |

- `project(modem_mng VERSION 1.0)` 是 CMake 工程元数据。五个平台各有 `version.h`，CPActive 使用纯版本号，`/tmp/dial_version` 写平台展示名。EC200A 和 AG35 在 `ENABLE_FAST_RECOVERY_TEST=ON` 时使用 `-rtest` 版本后缀，且 L1/L2/L3 时间阈值从 5/10/35 分钟缩短为 30/60/120 秒。生产构建使用默认 `OFF`。定位触发时间时还要核对各阶段的前置条件和计时起点。
- 公共配置期依赖包括 libev、nanomsg、OpenSSL、tbox-common、cJSON、uthash、appmng。RK3506J 查找 `ledgpio-control`，其余平台查找 `ledcontrol`。实际源文件、链接库、strip 工具和预处理宏按目标分支及生成的编译命令核对。i.MX6ULL 和 RK3506J 在创建目标后才将 `MY_COMPILE_OPTIONS` 加到目录，已有构建的 `flags.make` 中平台选择分别体现为上述 `USE_*` 宏。EC200A、AG35 使用 `QL_SYSROOT_DIR` 下的 Quectel SDK，OpenSSL 1.1 优先选本次构建树 `build_dir/lib` 的版本化库。EG25G 使用 `QL_SDKPATH`、`QL_SDK_TARGET_SYSROOT` 对应的 Quectel 扩展 SDK 和 MCM/DSI/QMI 库。
- EC200A、AG35 分支也声明 `dialer_lib` 共享库目标。`modem_mng` 可执行文件直接编入该平台的部署源码，定位运行时符号时查可执行目标的源清单和链接命令。组件声明的 `ENABLE_DISPATCH_OPTIMIZE` 默认 `ON`，`ENABLE_SPI_DUMMY` 默认 `OFF`。全 SDK 配置还要满足第三方脚本的 CMake policy 要求，例如 `3rdparty/cjson/CMakeLists.txt` 设置 `CMP0135`。
- 安装目标为 `usr/bin/modem_mng`，相对于 `CMAKE_INSTALL_PREFIX`。构建生成 `modem_mng_startup_level.json`，启动级别为 1，SDK 根的 `generate_img.sh` 在打包时查找应用启动级别文件。AG35 另安装 `ag35/config/dualsim.json` 到 `usr/dial`。RK3506J 的生产安装规则保留 C++ 拨号进程及其 LED 库，`rk3506j/scripts/` 中的独立脚本留作源码参考。

### 交叉编译入口

从 SDK 根开始，在独立 shell 中加载匹配平台的环境脚本，核对脚本内机器相关路径、编译器、sysroot 和 `QL_MODULE_PLATFORM`，为每个平台使用独立构建目录。`QL_MODULE_PLATFORM` 由 CMake 通过环境读取，配置和可能触发重新配置的增量构建使用同一套平台环境。SDK 根的 `README.md` 和 `cross-profiles/` 是构建入口。EG25 环境脚本会调用 SDK 的 `ql_relocate_sdk.sh`，沿用已就绪的 SDK 时可通过已核对的本机环境变量指向它。资料区的编译指南记录历史环境，使用其中路径和动作前对照当前检出。

| 平台 | `cross-profiles/` 环境脚本 | `cross-profiles/` 工具链文件 |
| --- | --- | --- |
| EC200A | `ql-ol-crosstool-env-init-ec200a` | `toolchain_armv7-a-ec200a.cmake` |
| AG35 | `ql-ol-crosstool-env-init-ag35` | `toolchain_armv7-a-ag35.cmake` |
| EG25G | `ql-ol-crosstool-env-init-eg25g` | `toolchain_armv7-a-eg25g.cmake` |
| i.MX6ULL | `imx6y2cvm08ab-crosstool-env-init` | `toolchain_armv7-a-imx6y2cvm08ab.cmake` |
| RK3506J | `rk3506j-crosstool-env-init` | `toolchain_armv7-a-rk3506j.cmake` |

以 RK3506J 为例，下面用独立构建目录执行 SDK 的构建流程。首次构建使用 SDK 全量构建入口准备第三方库。已有依赖的对应构建树可用 `cmake --build "$build_dir" --target modem_mng` 做应用增量构建。安装或打包时依据任务另行执行。

```bash
cd /home/tronlong/lyp/code/rtms_sdk
source cross-profiles/rk3506j-crosstool-env-init
build_dir=$(mktemp -d /tmp/rtms-sdk-rk3506j.XXXXXX)
cmake -S . -B "$build_dir" \
  -DCMAKE_TOOLCHAIN_FILE="$PWD/cross-profiles/toolchain_armv7-a-rk3506j.cmake" \
  -DCMAKE_INSTALL_PREFIX="$build_dir/package_install" \
  -DCMAKE_EXPORT_COMPILE_COMMANDS=ON \
  -DWITH_RTMS_CORE=ON
cmake --build "$build_dir"
```

需要安装产物时，使用本次构建对应的 SDK 安装入口 `cmake --build "$build_dir" --target install`，检查 `package_install/usr/bin/modem_mng` 和 `apps/modem_mng/modem_mng_startup_level.json`。`generate_img.sh` 以 `package_install` 的同级 `apps/` 查启动级别，找不到文件时使用 10。它会在打包前从暂存目录移除 `etc/config/config.json`。该脚本当前平台菜单含 EC200A、EG25、EC20、IMX6U、AG35，RK3506J 镜像格式与打包入口需由目标发布资料确认。

### 本机 `install_toolchain.sh` 入口与产物导出

`/home/tronlong/lyp/code/install_toolchain.sh` 将环境配置、CMake 配置、编译和文件导出分成不同动作。`source ... rtms_<平台>` 会加载交叉工具链，切换到固定构建目录，清理该目录的 `build.ninja`、`CMakeCache.txt`、`CMakeFiles/`，清理 `~/.cmake/packages` 中指向其他 `rtms_sdk/build*` 的注册项，再以 `WITH_RTMS_CORE=1` 运行 CMake 配置；它本身不执行编译。缺少工具链或 SDK 时，部分平台入口还会解压安装包。调用前先确认目标构建目录和 CMake 包注册表可以按此入口重配；命令必须在同一 shell 中 `source`，因为环境变量与当前目录会留在调用 shell 中。

| 环境入口 | 平台 | 固定构建目录 | 构建产物 |
| --- | --- | --- | --- |
| `rtms_ec200a` | EC200A | `build_ec200a/` | `apps/modem_mng/modem_mng` |
| `rtms_ag35` | AG35 生产版 | `build_ag35/` | `apps/modem_mng/modem_mng` |
| `rtms_ag35_test` | AG35 `-rtest` 压测版 | `build_ag35_rtest/` | `apps/modem_mng/modem_mng` |
| `rtms_eg25` | EG25G | `build_eg25g/` | `apps/modem_mng/modem_mng` |
| `rtms_imx6` | i.MX6ULL | `build_imx6/` | `apps/modem_mng/modem_mng` |
| `rtms_rk3506` | RK3506J | `build_rk3506j/` | `apps/modem_mng/modem_mng` |

`rtms_ag35` 与 `rtms_ag35_test` 共用 `~/.cmake/packages`；脚本清理其他 RTMS 构建树的注册项，因此两个入口应串行配置。

例如，EG25G 入口配置后会把当前 shell 切到 `build_eg25g/`；依赖已准备时，在该 shell 中执行 `cmake --build . --target modem_mng --parallel 2`。`apps/modem_mng/CMakeLists.txt` 的实际目标名是 `modem_mng`。`rtms_ec200a`、`rtms_eg25`、`rtms_ag35` 的提示文本仍写 `modem_mng_v2`，当前源码 CMake 中没有这个目标；以 CMake 目标清单为准。首次构建需要的第三方依赖按当前平台构建树准备，目标构建失败时先查具体缺失的包和库。

`bash /home/tronlong/lyp/code/install_toolchain.sh modem <平台>` 按固定 `build_*` 路径导出现有二进制，不编译、不传输到设备，也不生成 OTA 包。它只检查二进制可执行和版本头存在，再用 `install -m 0755` 复制到 `/home/tronlong/lyp/code/firmware_out/rtms_<平台>/modem_mng_<平台>_<版本>`；同一路径、同版本文件会被覆盖。参数到构建目录和版本头的映射为：`ec200a` → `build_ec200a/`、`ec200a/version.h`；`ag35` → `build_ag35/`、`ag35/version.h`；`eg25` → `build_eg25g/`、`eg25/version.h`；`imx6ull` → `build_imx6/`、`imx6ull/version.h`；`rk3506` → `build_rk3506j/`、`rk3506j/version.h`。文件名从版本头生成，不是从 ELF 反查；导出器不核验二进制的平台、源码提交或构建模式。尤其 AG35/EC200A 版本头含 `MODEM_MNG_FAST_RECOVERY_TEST` 分支，导出器固定取生产分支版本；若固定目录内残留旧构建或测试二进制，仍可能以生产版本名导出。导出前要重建目标并核对编译平台、版本字符串和校验值。后续设备传输或整包安装是独立步骤；整包仍走上面的 CMake install 与 `generate_img.sh` 流程。

`rtms_ag35_test` 使用独立的 `build_ag35_rtest/`，脚本提示将该产物手动 `scp` 到设备 `/media/sdcard/` 作压测，并注明不打 `.img`。`modem ag35` 导出器固定读取生产目录 `build_ag35/`，不会导出 `-rtest` 产物。脚本中显示的 `scp` 是提示文本，不是脚本实际执行的远程传输。

同一文件里的 `open` 与 `dial <平台>` 属于独立的 `open_dial` 工程，不是 RTMS 的 `modem_mng`：`source /home/tronlong/lyp/code/install_toolchain.sh open` 只加载 EG25 SDK 环境；`dial eg25` 固定读取 `/home/tronlong/lyp/code/open_dial_for_artery/dial`，按该工程 `main.c` 的版本宏命名后复制到 `/home/tronlong/lyp/code/firmware_out/dial_eg25/`。独立工程 Makefile 默认也生成源码根下的 `dial`；安全的临时输出编译方法见[独立拨号工程指南](../../open_dial_for_artery/AGENT.md)。该临时产物不在 `dial eg25` 的固定输入路径上，当前导出动作没有接收临时二进制路径的参数；不要把 `dial` 导出器当成 `modem_mng` 的构建或部署入口。

## 平台运行链路

### EC200A 与 AG35

- `main.cpp` 将 CPActive、nanomsg、流量监测和退出处理接到各自的拨号器。两套实现各在自己的目录编译。`dial/dial.cpp` 中的 `ST_STATUS`、`ST_SIM`、`ST_SIGNAL`、`ST_PING`、`ST_RECOVERY` 组织拨号监测与恢复。检查呼叫与路由时顺读 `data_call/` 回调、`apn/` 的 profile、`nw/` 和 `diag/`。SDK 回调上报的接口名参与主机网络配置。
- `apn/apn.c` 的 `set_apn()` 按配置顺序选择首个命中的非空 ICCID 前缀，向 `DATA_CALL_APN_PUBLIC` 写入 APN。无匹配时写空 APN 交由模组选择。核对配置是否生效时同时读 APN profile、数据呼叫绑定的 profile 和 SDK 返回值。
- EC200A 与 AG35 的恢复代码包含 L1 软重拨、L2 `CFUN` 射频重置、L3 退出进程以交由守护端再拉起。检查首次联网前后门控、注册状态、冷却以及恢复回调，避免把单个 `RECOVERY_L*_MS` 数字当成断网至动作的保证时长。
- AG35 的 `slot/slot_mgr.c` 管理双卡单待、快启、冷启动选卡、切卡回拨和回探。出厂 `dualsim.json` 默认 `enable=1`，`primary_phy_slot=1`，物理槽 1 为 eSIM，槽 2 为可拔卡。缺文件时 `slot_mgr_load_config()` 使用并尝试写入内置默认，旧文件缺键时合并补写，`slot_mgr_init()` 再归一化。槽位、当前网络状态和身份快照应在切卡路径一起核对。`oper/oper.cpp` 负责独立的海外选网功能，只有 `oper_select=1` 才尝试启用，出厂值为 `0`。
- `quectel_sim_identity.cpp/.h` 由这两个目标编入。SIM READY/失效观察更新会话，拨号或卡槽线程负责采集，IPC 侧通过 `quectel_identity_snapshot()` 读取。新会话重新获得缺失字段的重试预算；重复 READY 沿用当前会话。处理 SDK 回调时保留原子更新和采集职责的边界。
- `diag/diag.c` 提供故障快照与 `/media/sdcard` 到 `/sdcard` 的 CP dump 挂载路径。两个平台的 `diag.h` 当前都将同步 dmesg/logcat 和实时 logcat 开关设为 0。判断现场有没有诊断产物时，核对实际编译开关、SD 卡和调用时机。优雅退出的清理由 `main.cpp` 接线，L3 的快速退出由拨号状态机直接触发。

### EG25G

- `eg25/main.c` 启动 `dial_task`、诊断观察器和本机服务，经 `nanomsg_process_cinterface.h`、`nanomsg_process_wraper.cpp` 接入 C++。`eg25/dial/dial.c` 管理注册、APN/profile、SDK 数据呼叫、物理 SIM 与 Roamlink 切换、选网及恢复。`eg25/at/at.c` 管理 `/dev/smd8` 与响应窗口，`eg25/diag/` 管理心跳和诊断快照，`eg25/nw/network_address.hpp` 为状态回复采集接口地址和路由。
- `roamlink/roamlink.c/.h` 读取 `/usrdata/network.ini` 的 `[network]` 节 `network_select`，维护 `RBMaster` 的启动、控制和受管子进程清理，探测 `/opt/conf.ini` 和 license 状态。策略 1 优先 Roamlink，2 优先物理 SIM，3 强制 Roamlink，4 强制物理 SIM，缺省为 4。定位回退时一并核对生效策略、`dial_stat_*`、`/tmp/network_type` 和 `/tmp/dial_status`，区分进程受管 PID 与已有外部进程。`/tmp/network_type` 的 0/1/2 分别表示未设置或切换中、物理 SIM、已确认连通的 Roamlink。
- EG25 的 L1/L2/L3 阈值为 60 秒、5 分钟、30 分钟，适用于策略 4 且曾联网后的断网路径。L1 在注册有效时停呼叫，L2 执行 `CFUN=0` 再 `CFUN=1`，两档均由拨号状态机完成后续重拨。当前 L3 实际执行 `exit(1)` 交给守护端，函数上方的旧注释仍提到 `CFUN=1,1`。定位恢复时以活跃分支、`start_fail_ts`、注册和冷却门控为准。
- `g_at_port_mutex` 串行化拨号、诊断和状态线程的共享 AT 访问。修改 `Ql_SendAT` 调用要核对返回值、`AT_MSG_LENGTH_MAX` 应答缓冲、锁获取方式以及状态查询回退值。状态查询的若干 AT 调用使用 `trylock`，避免 REP 请求跟随长时间 `CFUN` 或扫网一起等待。
- `dial_set_identity_channel()`、`set_eg25_sim_identity()` 和 `ModemReqHandler` 的身份缓存跨越拨号状态机与 IPC。路由切换中保留已发布身份对，主循环在稳定通道补采缺失项，每字段最多 5 次实际 AT 尝试，间隔 30 秒。两个字段都取得值或各自结束重试后，在同一把锁下发布身份对。状态查询读取已发布快照。调试 ICCID 要区分物理 SIM、Roamlink 与切换阶段，并保留 EG25 `+QCCID` 解析允许的末尾 `F/f`。

### i.MX6ULL 与 RK3506J

- 两者通过外接 USB 模组联网，平台各自拥有 `device/`、`at/`、`dial/`、`nw/`、`state/` 和 `service/modem_service.hpp`。查问题依次核对同一 USB 拓扑内的 AT 口和数据网卡、SIM/注册、APN/PDP、数据通路、DHCP、接口地址与默认路由、绑定接口的外网探测。注册状态、主机网络可用性和业务可达性需各自取证。`PlatformModemState` 向 IPC 提供平台状态快照。
- i.MX6ULL 读 `RTMS_MODEM_*` 环境变量，按显式 APN 设置决定是否修改 CID 1，使用 `QNETDEVCTL` 与 `udhcpc`，外网探测由 `RTMS_MODEM_PROBE_ENDPOINTS` 覆盖。首次拨号默认持续恢复，可由 `RTMS_MODEM_INITIAL_DIAL_TIMEOUT_SECONDS` 限时。恢复从 DHCP、PDP、CFUN 到硬件电源操作，选择条件见 `imx6ull_dialer.cpp`。当前手动选网状态进入配置错误路径，LED 头文件的存在仅证明有 GPIO LED 封装，接线状态以拨号实现为准。
- RK3506J 用 `MODEM_*` 环境变量覆盖内置值。启动先取得 `/tmp/modem_mng_at.lock` 的进程所有权，再从已校验的 USB 拓扑及 `/opt/modem_at.state` 等发现 AT 端口。EG912 有精简拨号路径，EC200A 使用完整流程，未知模组按通用完整流程处理。端口编号由设备识别、显式配置与实际枚举共同决定。
- RK3506J 的入口以 `Unknown` 启动，跳过本机网络唤醒事件等待。`startup/retained_network_probe.*` 和拨号器查询模组内 MQTT/注册/PDP/数据通路状态，并尝试接管保留网络；`startup/network_wake_event_receiver.*` 编入目标，是否在启动时调用以 `main.cpp` 为准。改冷启、网络唤醒或恢复前核对保留连接保护、AT 端口所有权及 `MODEM_PHYSICAL_POWER_CYCLE` 的门控。回环服务绑定失败时后台重试，拨号线程独立推进；首次发布接口的服务等待默认 360 秒。

### 外挂平台配置查找

| 关注点 | i.MX6ULL | RK3506J |
| --- | --- | --- |
| USB 和端口 | `RTMS_MODEM_USB_VENDOR`、`RTMS_MODEM_USB_PRODUCT`，从 `Imx6uDialer` 追 USB 拓扑和 AT 探测 | `MODEM_USB_VENDOR`、`MODEM_USB_PRODUCT`、`MODEM_TYPE`。`ensure_modem_at_ports()` 优先用 `MODEM_AT_PORT`，其次 `MODEM_AT_PRIMARY`，并可用 `MODEM_AT_AUX` 单独指定辅口。无显式主口时从缓存验证及设备发现继续。`network_iface()` 读取 `MODEM_NET_IFACE` |
| APN/PDP | `RTMS_MODEM_APN`、`RTMS_MODEM_PDP_TYPE`。APN 未设置时保留 CID 1 上下文 | `MODEM_PDP_APN`、`MODEM_PDP_TYPE`。APN 未设置时保留现有 profile。显式 APN 且未给 PDP 类型时填 `IPV4V6`，保留网络阶段受修改门控 |
| 探测和恢复 | `RTMS_MODEM_PROBE_ENDPOINTS` 接受逗号分隔的 IPv4 地址，可附端口，缺省端口 443。DHCP、PDP、AT 失败重试上限和 CFUN、硬件冷却从 `recoveryPolicyFromEnvironment()` 查 | `MODEM_PHYSICAL_POWER_CYCLE` 只接受 `1`、`true`、`TRUE` 开启物理断电路径。还要核对保留网络、恢复阶段和冷却条件。首次公网 ping 证据查 `[INTERNET-READY]` |

## 共享接口、运行配置与数据

| 调查对象 | 当前入口与约定 |
| --- | --- |
| 蜂窝状态查询 | 五个平台在 `tcp://127.0.0.1:38001` 提供 nanomsg REP。`NanoReqHandler::processModemRequests()` 读取 `ts` 和数组 `status.network`，识别包含 `cellular` 的字符串项，返回 `status.network.cellular`。字段、类型、单位和缺省值见 `ModemReqHandler::getStatus()` 的平台分支。SDK 根 `apps/rtms_client/src/data_proc/network_req.c` 的 `network_modem_send_request()` 和 `network_modem_rcv_cb()` 是对应的请求与接收入口。 |
| JSON 帧 | `nanomsg_json_frame.hpp` 按 `nn_recv` 返回的字节长度解析。完整 JSON 后允许空白或 NUL 填充，EG25 分支另兼容已知 `--raw` 后缀。回复发送长度包含终止 NUL。EG25 的 CMake 显式把 `eg25/json_old/cJSON.c` 排除在可执行目标之外，实际使用公共 libcjson。IPC 修改时覆盖正常、截断、填充及平台兼容输入。 |
| 网络事件与守护 | `NetWork_EventPublisher` 在 `tcp://127.0.0.1:48001` 发布含 `event.all.names/data` 的 JSON。SDK 根 `apps/rtms_client/src/data_proc/data_proc.c` 通过 `IPC_URL_EVENT_MODEMMNG_SUB` 注册 `event_rcv_cb`，启用 `WITH_SELF_CHECK` 的构建也可在 `apps/self_check/main.cpp` 找到订阅入口。进程保活走 appmng CPActive，拨号侧调用 `cpactive_upt_atime()` 刷新。配置登记超时为 EC200A/AG35/EG25 60 秒、i.MX6ULL/RK3506J 30 秒。守护端程序登记和启动处理见 `apps/sw_mng/`。 |
| 流量上限 | `parse_config.hpp` 从 `/etc/config/config.json` 的 `config.data.C020102` 取值。EC200A、AG35、i.MX6ULL、RK3506J 把数值传给 `TrafficMonitor::PacketLimit`，缺键回退 `0xffff`，字符串维持初值。EG25 的 `main.c` 读取到局部变量 `value`，当前没有调用 `set_packet_limit()`，该进程的阈值保留初值 0。公共监测仅在阈值为正且月收发字节之和严格超过阈值时节流发布事件 6。 |
| 流量持久化 | `nanomsg_process.hpp/.cpp` 中的 `TrafficMonitor` 负责监测和状态输出。`traffic_sql/traffic_accounting.hpp` 处理 64 位计数、接口变化、回退和月份切换，`traffic_sql/sql_traffic.hpp`、`traffic_sql_interface.*` 管理 SQLite 和 C 接口。数据库为 `/usrdata/traffic_record.db`，关注 `MonthlyTraffic` 与 `HistoryTraffic` 的事务边界、既有记录和校时前后行为。 |
| APN 与时区 | EC200A、AG35、EG25 从各自 `apn/` 追溯 `/usr/dial/apn.json`、ICCID 匹配和 SDK profile。i.MX6ULL、RK3506J 追环境变量和 AT 上下文。`/usr/dial/tz.ini` 的采集、时机和持久化由各平台自身的拨号或 `tz/` 代码决定。 |
| 运行标记 | `/tmp/dial_version` 是展示版本。`/tmp/dial_success` 用于外挂拨号器的成功状态，`/tmp/dial_status` 是 EG25 的状态输出。AG35 的 `/tmp/sim_slot`、`/tmp/sim_slot_status.json` 与 SD 卡上的 `sim_last_good` 分别对应当前槽位、状态快照和快启记录。排障时查对应写入点、清理点和文件生命周期。 |
| 网络 LED | EC200A、AG35、EG25 通过 `LEDControl` 向本机 `26008` 下发灯控，分别查对应 `dial` 入口及恢复分支。RK3506J 在 `main.cpp` 使用 `LEDGpioControl(LEDS_NET)`，i.MX6ULL 的 GPIO LED 封装位于 `led/`，拨号器内相关接线为注释。 |
| 日志与故障监测 | `logging/logger_sd.*` 管理 `/media/sdcard/dial_log`、校时前的 `unsynced/` 和清理策略。`fault_report/` 提供网络、SIM、信号监测类，具体启用点按平台入口和目标源文件确认。分析心跳、恢复冷却、流量月份和日志日期时分别核对单调时钟、墙钟的实际用途。对外摘录日志时遮蔽完整 SIM/模组身份和凭据。 |
| 平台辅助源码 | `cc_deque/` 提供 C 队列，`eg25/opt_iniparser/` 为 INI 解析，`status/` 与 `roamlink/` 当前由 EG25 目标编入。公共目录中的源码以 CMake 的目标清单和实际调用为准。备份文件、版本日志里的旧路径和资料区脚本可能与活跃实现有差异。 |

SDK 客户端的蜂窝状态请求形如 `{"ts":1700000000000,"status":{"network":["cellular"]}}`，请求长度为 JSON 文本字节数。客户端用毫秒构造 `ts`，服务回复用 `time(NULL)` 填写秒级 `ts`，并带终止 NUL。核对采集时延时先确认取的是哪一侧的时间戳。

## 按故障查证

| 现象 | 从哪里追到证据 |
| --- | --- |
| 进程启动了，38001 超时或某些客户端拿不到应答 | 对照启动日志中的 REP 绑定结果和实际请求字节，顺查 `modemParseJsonFrame()`、`processModemRequests()`、`getStatus()` 和客户端回调。区分空闲接收超时、无效帧、串口忙时使用缓存及真实发送失败。 |
| ICCID 空值、切卡后身份滞后 | EC200A/AG35 核对 READY、失效通知和采样会话，EG25 核对生效通道和发布的身份对，外挂平台核对 AT 查询与快照更新时机。配合当前版本、槽位或通道、原始 AT 与 IPC 输出。 |
| 已注册但业务不通，或 LED 与预期不同 | 分别核对注册、SDK 呼叫或 PDP 状态、接口 IP/路由、探测结果及 LED 调用点。EG25、EC200A、AG35 的 `[SIM-ACCOUNT]` 和 `[SIM-REG]` 记录 AT 侧证据与诊断推断，运营商账户状态须向运营商核实。 |
| EG25 恢复不推进 | 用 `/tmp/dial_status` 对照策略、通道和状态机，再查 `reg_timeout_handler` 标签、`dial_stat_start_call`、`is_func_called` 及 `[RECOVERY L*]`。选网问题沿 `dial_stat_pre_start_call`、`dial_stat_list_oper`、`dial_stat_select_oper` 和 `COPS` 的调用查。对应历史用例见 [EG25 恢复专题](docs/troubleshooting/EG25_start_call卡死与COPS自愈_根因分析_2026-07-15.md)。 |
| 休眠唤醒后 DHCP 或远控掉线 | RK3506J 先核对 `[FAST-BOOT]`、MQTT/PDP 保留证据、接口变化及两次启动的 DHCP/公网探测结果，再核对何时进入完整拓扑和恢复。使用 `[INTERNET-READY]` 的进程、开机耗时与现场日志对齐。 |
| 流量跳变、跨月不一致或无流量告警 | 依次查 sysfs 的 `ifindex` 与收发计数、`Accounting::observe()`、两表事务、状态输出及事件。计数读取失败属于缺样，接口重建和计数回退走各自的基线逻辑。`cellular.tx/rx` 取累计字节除以 1024 的整数结果，阈值比较用月收发总字节。 |

## 验证入口与记录方式

### 交叉构建核验

针对本文的源码提交，使用 CMake 3.28.3 为五个平台分别在 `/tmp` 新建 SDK 构建树，指定本机交叉编译器、对应平台和 sysroot。复用各平台既有 SDK 构建中已生成的 `build_dir/include` 和 `build_dir/lib`，执行 `cmake --build <build_dir> --target modem_mng --parallel 2`。用生成的 `compile_commands.json` 核对入口、编译单元和平台宏，用 `file` 和 `strings` 核对 ELF 架构与展示版本。

| 平台 | GNU C++ 编译器版本 | `modem_mng` 编译单元 | 结果及 ELF 中的展示版本 |
| --- | --- | --- | --- |
| EC200A | 8.4.0 | 17 | 构建通过，`rtms_ec200a_1.31.11` |
| AG35 | 13.3.0 | 19 | 构建通过，`rtms_ag35_1.32.0` |
| EG25G | 4.9.3 | 18 | 构建通过，`rtms_eg25_1.31.20` |
| i.MX6ULL | 4.9.4 | 17 | 构建通过，`rtms_imx6ull_1.25.1` |
| RK3506J | 10.3.1 | 20 | 构建通过，`rtms_rk3506j_1.28.6` |

五份产物均为 32 位 ARM ELF。上述结果覆盖新的 SDK 配置和 `modem_mng` 的编译链接。第三方库从头重建、整包安装、镜像打包和目标机运行尚未实测。

### RK3506J 主机单元测试

RK3506J 源码内置四项主机测试，覆盖 PTY AT 会话、AT 端口缓存、模组设备发现和保留网络探测。`MODEM_MNG_BUILD_RK3506J_UNIT_TESTS=ON` 在非交叉配置下建立这四个测试并注册 CTest。配置期仍执行组件顶部的 `find_package(...)`，因此需要可解析的 SDK CMake 包配置。在尚无可用配置的机器上，使用已有 SDK 构建树中的包配置目录，必要时通过对应的 `-D<包名>_DIR=...` 明确指定。测试用主机编译器时，在未加载交叉工具链的 shell 中运行并清除遗留平台选择。

| 测试目标 | 用例覆盖示例 |
| --- | --- |
| `modem_mng_at_channel_test` | PTY 上的正常应答、超时、缺少结束行的部分应答、换口后隔离迟到回复，以及持续噪声下的事务时间边界 |
| `modem_mng_at_port_cache_test` | 缓存字段往返、非法记录、端口名和符号链接校验 |
| `modem_mng_modem_device_test` | 模拟 sysfs 中 USB VID/PID 的匹配、大小写和无效输入 |
| `modem_mng_retained_network_probe_test` | MQTT、CID、CEREG、QNETDEVCTL 响应解析与保留网络分类 |

```bash
unset QL_MODULE_PLATFORM
source_dir=/home/tronlong/lyp/code/rtms_sdk/apps/modem_mng
test_build_dir=$(mktemp -d /tmp/modem-mng-host.XXXXXX)
cmake -S "$source_dir" -B "$test_build_dir" -DMODEM_MNG_BUILD_RK3506J_UNIT_TESTS=ON
cmake --build "$test_build_dir"
ctest --test-dir "$test_build_dir" --output-on-failure
```

- 本次初始化用 CMake 3.28.3 和主机 GCC/G++ 13.3.0 执行上述流程，SDK 包配置解析到了本机已有的 `build_rk3568/3rdparty/`，四项主机测试全部通过。构建时 `logging/logger_sd.c` 的 `migrate_legacy_flat_logs()` 输出一条 `-Wformat-truncation` 警告。
- RK3506J 交叉构建若开启同一开关，会生成四个 ARM 测试目标，由目标机或配置好的模拟环境运行。另设 `MODEM_MNG_INSTALL_RK3506J_UNIT_TESTS=ON` 才会将测试目标装到 `usr/libexec/modem_mng`。两项开关默认关闭。
- 核对共享变更时先列出受影响的实际构建分支。针对 IPC、AT、SIM、流量或恢复改动，沿「输入或硬件状态 → 读取方 → 平台状态机或公共处理 → 缓存与外部输出」追到最终消费点，并检查涉及的其他平台、旧客户端或存量数据。记录具体测试命令、源码提交、平台、产物与结果。现场验证还应记录固件展示版本、模组型号、接口、配置和时钟基准，并用实测时间戳支撑恢复路径的结论。
- 在真机上执行停止进程、改变路由、AT 选网、射频重置、断电、切卡或切换 Roamlink 前，核实操作范围及当前远控链路。日常排障优先读取日志、状态、配置和当前接口，保留能够证明现场原始状态的证据。

## 资料入口

- 总索引见 [README.md](README.md)。构建环境及历史问题见 [编译指南](docs/guides/BUILD_GUIDE.md) 和 [调试经验交接](docs/guides/HANDOVER_DEBUG_NOTES_MODEM.md)。
- 外挂平台细节见 [i.MX6ULL 指南](imx6ull/AGENTS.md)、[RK3506J 指南](rk3506j/AGENTS.md) 和 [远控及唤醒资料](remote_control/)。两份平台指南记载源码提交 `e15a5232`，引用具体行为前核对与当前检出的差异。
- 双卡切换读 [实现论证](docs/analysis/EC200A_AG35_双卡单待实现论证_方案.md) 和 [真机测试矩阵](test/双卡_L0-L3_真机测试矩阵.md)。EG25 恢复和选网问题读 [故障排查资料](docs/troubleshooting/) 及 [版本记录](docs/history/CHANGELOG_EG25.md)。
- 查询模组 AT 规格时，按真实型号和固件选择 [厂商参考资料](references/) 并与当前解析器、原始回复核对。现场采集脚本见 [scripts/](scripts/)，提测和独立自测材料见 [test/](test/)。
