# 10 — 构建矩阵和验证记录

生产基线 `1eb5dd832b23bb399d236911f3cd9658b89894ff`。2026-12-01 从固定提交归档到 `/tmp`，使用 CMake 3.28.3 配置五个平台。各自复制已有 SDK 构建树的 `build_dir/include` 和 `build_dir/lib`，用当前 CMake 编译并链接 `modem_mng`。首次尝试用目录符号链接时，CMake 向 staging include 写头文件失败。改用临时副本后重新配置通过。

## 交叉编译

| 平台环境 | 主要宏及标准 | GNU 编译器 | 生产编译单元 | ELF 展示版本 |
| --- | --- | --- | ---: | --- |
| `EC200A` | `USE_EC200A_DIAL`、`QL_MODULE_PLATFORM_EC200A`，C++14 | 8.4.0 | 17 | `rtms_ec200a_1.31.12` |
| `AG35` | `USE_EC200A_DIAL`、`QL_MODULE_PLATFORM_EC200A`、`QL_MODULE_PLATFORM_AG35`，C++14 | 13.3.0 | 19 | `rtms_ag35_1.32.0` |
| `EG25G` | `USE_EG25_DIAL`、`QL_MODULE_PLATFORM_EG25G`，C 入口与 C++11 公共部分 | 4.9.3 | 18 | `rtms_eg25_1.31.20` |
| `MCIMX6Y2CVM08AB` | `USE_IMX6U_DIAL`，C++11 | 4.9.4 | 17 | `rtms_imx6ull_1.25.1` |
| `RK3506J` | `USE_RK3506J_DIAL`、`USE_EG912_MINIMAL_DIAL`，C++14 | 10.3.1 | 20 | `rtms_rk3506j_1.28.6` |

五个目标都通过 configure、compile 和 link。`compile_commands.json` 按 `CMakeFiles/modem_mng.dir` 计数。`file` 均识别为 32 位 ARM EABI5，EG25G 为 PIE，`strings` 核验表内版本。构建选项为 `WITH_RTMS_CORE=ON`、默认生产恢复阈值。构建入口的环境、sysroot 和工具链文件见 [工作区指南](../../../../AGENT.md)。

复查时用 `readelf -d` 对照直接动态依赖。五个 ELF 都列出 `libnanomsg.so.6`、`libcjson.so.1`、`libsqlite3.so.0`、`libappmng.so.1`。EC200A 与 AG35 还有 `libql_sdk.so`、`libssl.so.1.1`、`libcrypto.so.1.1`、`libledcontrol.so.1`。EG25G 直接列出 `libmcm.so.0`、`libql_mgmt_client.so.1`、`libledcontrol.so.1`。RK3506J 直接列出 `libledgpio-control.so.1`，i.MX6ULL 的 ELF 无 LED 直接依赖。以上为样本 ELF 的直接依赖，完整依赖闭包取决于目标镜像。

对每个平台执行 `cmake --install <build-dir>/apps/modem_mng --prefix <临时暂存目录>`，五个应用子目录的安装规则均通过。核对 `usr/bin/modem_mng`、平台 LED 库及其链接、AG35 的 `usr/dial/dualsim.json`。五个安装产物均无构建树 RPATH/RUNPATH。原构建目录的启动级 JSON 均为 1，该文件由打包脚本从构建目录读取。应用局部安装没有执行 SDK 根安装和设备启动。

复核时从独立平台构建目录执行下面的入口，预先准备该平台只读来源的库和头文件副本。SDK 根 `apps/CMakeLists.txt:16` 开启 `modem_mng`，其余生产目标是否编译由构建命令选择。

```bash
cmake -S "$sdk_src" -B "$build_dir" -DWITH_RTMS_CORE=ON \
  -DCMAKE_TOOLCHAIN_FILE="$toolchain" \
  -DCMAKE_INSTALL_PREFIX="$build_dir/package_install" \
  -DCMAKE_EXPORT_COMPILE_COMMANDS=ON
cmake --build "$build_dir" --target modem_mng --parallel 2
file "$build_dir/apps/modem_mng/modem_mng"
strings "$build_dir/apps/modem_mng/modem_mng" | rg '^rtms_'
```

| 构建位置 | 核对内容 |
| --- | --- |
| `CMakeLists.txt:4` 至 `CMakeLists.txt:15` | 公共配置期使用 libev、nanomsg、OpenSSL、tbox-common、cJSON、uthash、appmng，按平台选择 LED 库。运行链接依各分支。 |
| `CMakeLists.txt:89`、`CMakeLists.txt:293` | EC200A、AG35 来自各自目录。可执行目标直接编进平台实现，共享 `dialer_lib` 有独立构建目标。OpenSSL 在指定版本化库存在时优先使用对应 staging。 |
| `CMakeLists.txt:194` 至 `CMakeLists.txt:220` | EG25 递归收集生产 C，明确排除旧 cJSON。链接公共 libcjson、MCM、DSI、QMI 及厂商库。 |
| `CMakeLists.txt:223` 至 `CMakeLists.txt:261` | 两个外挂平台共用 IPC、流量、日志及辅助源文件，同时编入各自 AT、设备发现、网络配置与状态。 |
| `CMakeLists.txt:334` 至 `CMakeLists.txt:387` | 启动级别 1，平台 strip 与安装。程序目标路径 `usr/bin/modem_mng`，AG35 安装双卡 JSON。RK3506J 安装 LED 库，历史独立 shell 脚本保留在源码树。 |

## 主机验证

使用主机 GCC/G++ 13.3.0，配置期指定已有 SDK 包配置位置，`MODEM_MNG_BUILD_RK3506J_UNIT_TESTS=ON`。执行 `cmake --build <host-build> --parallel 2` 和 `ctest --test-dir <host-build> --output-on-failure`，结果 **4/4 通过**，总耗时 3.63 秒。`logging/logger_sd.c:455` 有一条 `-Wformat-truncation` 警告。

| CTest 目标 | 覆盖 |
| --- | --- |
| `modem_mng_at_channel_test` | PTY 正常回复、超时、部分响应、换口后的迟到回复隔离、连续噪声截止时间 |
| `modem_mng_at_port_cache_test` | 缓存往返、异常记录、串口路径和符号链接检查 |
| `modem_mng_modem_device_test` | 仿真 sysfs 下 USB VID/PID 的识别及错误输入 |
| `modem_mng_retained_network_probe_test` | MQTT、CID、CEREG、QNETDEVCTL 解析与保留网络分类 |

主机复查用 RTMS 附带的 cJSON 1.7.15 与 nanomsg 1.2、主机 SQLite，并直接编译 RTMS `1eb5dd83` 和 SKES `73661c3` 源码。脚本退出 0，**33/33 项断言通过**。进程内传输使用生产 REP 循环及 PUB 方法，i.MX6ULL 的硬件状态用固定快照替代，IPv4、路由和探测结果由测试切换。SKES 直接编入固定提交的 `ParseModemResponse()`。SQLite open 重定向到临时文件，生产的 SD 目录创建由替身接管。GCC 报出 `nanomsg_process.cpp:270` 和 `nanomsg_process.cpp:328` 的 `-Wignored-attributes`。

| 主机场景 | 结果和覆盖 |
| --- | --- |
| 帧解析 | 9 项，覆盖原长度 JSON、NUL 和空白填充、截断、兼容开关、分隔符与其他尾部。兼容开关覆盖解析器接口，生产各平台的开关组合已从 CMake 和源码核对。 |
| 流量内存算法 | 5 项，覆盖首次样本、64 位差值、计数归零、接口替换及跨月保持历史。 |
| nanomsg REP 与 PUB | 10 项，覆盖 REP 无 NUL 请求、NUL 填充、实际状态字段和秒级时间戳，及 PUB 的列顺序、描述、编号和帧尾。测试收尾显式调用 `set_isExit(true)` 后 join，EG25 C 包装的回收行为见 [核对项](11_核对与工单.md)。 |
| SKES 对端解析 | 3 项。先确认生产 REP 在注入的在线条件下实际发出 `network_online=1` 和字符串 `"registered roaming"`。该帧直接传入原版 SKES 解析器，CSQ、2G 和未知 SIM 保留，注册、联网、连接均为 false。对同一回复只将 `register` 替换为表示漫游注册的整数 5，三项均变为 true。 |
| SQLite | 6 项。实际建表和提交后，用触发器使第二张表 update 失败，通过生产数据库接口回滚、读回和重试。还检验最新行的无效日期被拒绝。该测试覆盖数据库方法，生产流量线程的触发时序由源码核对。 |

从本资料目录运行 [主机复查脚本](validation/run_host_contract.sh)，它读取两个 Git 仓库的固定提交并在 `/tmp` 构建和保留日志。需主机 GCC/G++、CMake、SQLite 开发库和仓库附带的源码包。用例对应 [复查源码](validation/host_contract.cpp)。

```bash
bash docs/architecture/history/2026-12-01/validation/run_host_contract.sh \
  /home/tronlong/lyp/code/rtms_sdk /home/tronlong/lyp/code/skes
```

整包构建、真实 SDK 回调、现场数据连接、SQLite 掉电和设备网络时序仍待实测，详见 [核验矩阵](11_核对与工单.md)。
