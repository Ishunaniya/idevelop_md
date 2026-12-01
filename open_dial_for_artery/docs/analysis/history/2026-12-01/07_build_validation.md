# 07 — 构建与验证记录

源码基线见 [总览](00_总览.md)。核验日期 2026-12-01。固件构建使用 EG25 OpenLinux 工具链，回归使用 Ubuntu 宿主机 GCC 13.3.0。

## 复跑入口

从本资料目录运行 [replay.py](verification/replay.py)。完整复跑需要本机 EG25 SDK 头文件、两个固定 Git 提交，以及 Python 3.12、GNU Make、C/C++ 编译器、`nm` 和 PTY。固件源码和模拟器按 Git 对象读入临时目录，日志分析器使用其指定提交的工作树。

```sh
replay=docs/analysis/history/2026-12-01/verification/replay.py
python3 -B "$replay" --recovery-only
python3 -B "$replay"
```

`--recovery-only` 只对 11 个重拨用例分组编译执行，无需 SDK 或 idialLog。输出目录由命令首行给出，包含生成的 C 用例和每例输出。完整模式另保存构建日志、产品桩执行日志、状态文件、AT 和 DataCall 底层用例以及两次 idialLog 回放日志。脚本检查是否复现基线的预期结果，因此命令成功完成时，表中 3 个重拨用例仍应失败。

## 交叉编译

`Makefile` 提供 `all` 与 `clean`。`all` 将 `main.c` 与 12 个 `src/` 子目录的 C 文件合编为一个 dial，共 15 个编译单元。交叉编译器为 `arm-oe-linux-gnueabi-gcc` 4.9.3，目标 `-march=armv7ve`，启用 `-Werror`。OpenLinux 环境加载的是 EG25G、`EG25GGBR07A08M2G_OCPU_BETA231211_30.200`。链接使用目标 sysroot 中的 `libql_common_api.a`，以及 Quectel 管理、MCM、QMI、DSI、日志等系统库。

从本资料目录运行，产物写到临时目录。绝对路径的 `file`、`readelf` 使用主机工具，避免 SDK 环境下的同名工具或 magic 数据影响检查。

```sh
src=/home/tronlong/lyp/code/open_dial_for_artery
build_dir=$(mktemp -d /tmp/artery-analysis-build.XXXXXXXX)
source /home/tronlong/lyp/code/install_toolchain.sh open
arm-oe-linux-gnueabi-gcc -dumpversion
make -C "$src" APP_NAME="$build_dir/dial" all
/usr/bin/file "$build_dir/dial"
/usr/bin/readelf -d "$build_dir/dial"
sha256sum "$build_dir/dial"
git -C "$src" show e4930fd:dial | sha256sum
cmp -s "$build_dir/dial" "$src/dial"
```

| 检查 | 本次结果 |
| --- | --- |
| 编译链接 | make 退出 0，交叉编译产物生成于临时目录 |
| 可执行文件 | ELF 32-bit LSB ARM EABI5，动态链接，解释器 `/lib/ld-linux.so.3`，含调试信息 |
| 产物 SHA-256 | `18172a897fc995f64822dc1f964b9a298e7932ba84aa4baebd91709bec73efd3` |
| 固定版本对照 | `e4930fd:dial` 的 SHA-256 同上，`cmp` 对当前检出退出 0 |
| 直接动态依赖 | `libql_sys_log.so.1`、`librt.so.1`、`libpthread.so.0`、`libql_mgmt_client.so.1`、`libmcm.so.0`、`libc.so.6`、`ld-linux.so.3` |
| 现场脚本语法 | `sh -n scripts/eg25_old_diag_network.sh` 退出 0 |

链接命令中还列出 `json-c`、DSI 和 QMI 等库。直接动态依赖以上述 ELF `DT_NEEDED` 为准。APN 解析使用内嵌 cJSON。另用 `CC='arm-oe-linux-gnueabi-gcc -H'` 重跑编译提取实际头文件路径，见 [运行依赖](09_运行依赖对照.md)。产物比对采用未附加 `-H` 的正常构建。

## 拨号恢复宿主机回归

```sh
src=/home/tronlong/lyp/code/open_dial_for_artery
ulimit -c 0
stdbuf -oL python3 tests/redial_regression.py --source "$src/src/dial/dial.c"
```

原脚本从 `dial.c` 提取 `diff()`、Start/Stop 和两个实际 switch 分支。使用 SDK、AT、流量、网络探测的 C 桩，驱动 `net_connected` 和 `start_call`。原样运行先打印普通强制 SIM 用例 PASS，随后在 license pending 用例的 `check_redial()` 中 SIGABRT，脚本退出 1。

为继续验证后续断言，本次在临时目录复用同一个脚本生成的 C 前缀，按原有 PASS 报文边界将 11 个顶层场景拆成独立 `main()` 并逐个编译执行。保留每组的事件顺序和断言，分组后允许未使用的桩函数。结果为 8 通过、3 失败。

| 场景 | 结果 |
| --- | --- |
| 01 普通 FORCE_SIM 第三次 TCP 失败 | 通过。Stop 旧呼叫、重新 Init 和 Start，新 Start 后门控关闭 |
| 02 license pending 第三次 TCP 失败 | 失败。回注册时 `is_func_called` 仍为 false |
| 03 FORCE_SIM 单独 RX 超时 | 失败。同一重拨门控断言 |
| 04 前两次 TCP 失败 | 通过。计数增长，原呼叫继续 |
| 05 健康连接 | 通过。保持呼叫 |
| 06 常规 TCP 刷新与低 RX | 通过。1000 轮低流量模拟保持连接 |
| 07 DataCall Info 失联 | 通过。回注册，随后可再次 Start |
| 08 策略 1/2 第三次 TCP 失败 | 通过。Stop 后进入 Roamlink 启动 |
| 09 策略 1/2 单独 RX 超时 | 失败。同一重拨门控断言，两种策略各自单跑均复现 |
| 10 策略 1 备用 SIM 健康回切 | 通过。进入 Roamlink 启动 |
| 11 Stop/Start 返回失败 | 通过。门控保持可重试，下一轮 Start 成功 |

单独 RX 超时用例人为错开 TCP 与 RX 计时器。回归覆盖的是代码分支和 SDK 调用约定。SIM 注册、实网路由、证书激活、实际接口计数与 SDK 回调仍以目标设备验证为准。

复核时在原断言前增加只读打印。02、03、09，以及 09 的策略 1 和策略 2 各自单跑都得到 `reg_check=1 gate=0 stop_calls=0 service_starts=0`。01 的断言前记录为 `reg_check=1 gate=1 stop_calls=1 service_starts=0`。失败点是回注册时呼叫门控仍关闭，Stop 也未调用。两路 RX 时间关系见 [02](02_dial.md)。

## 同一固件源码的宿主机整进程执行

从 idialLog 的固定提交取 `sim/hostrun_artery/`、`sim/hostrun_eg25/fakemodem.c` 和 `sim/hostrun/fastclock.c`，在临时目录编译 15 个固件编译单元与既有 SDK 桩。通过 PTY 提供 AT 回应、加速时间，固定文件路径重定向至各场景的临时目录。TCP 不访问外部目标。先按 `sim/hostrun_artery/run_scenario.sh` 的参数运行 10 个场景，再单独补一个 DataCall Info 成功场景。

| 场景 | 运行记录 |
| --- | --- |
| `artery_all_normal`、`artery_weak_signal` | 观察到 SIM 注册和 Start 后进 `wait_for_connect`，随后超时回注册，状态日志含 `START_CALL_TIMEOUT`。原驱动的 Info 桩返回 0 但不填状态，实际读取到 DISCONNECTED，所以这两个场景只支持正常注册和拨号提交、等待超时及信号采集 |
| `artery_reg_down`、`artery_reg_timeout` | 观察到 `reg_check timeout (300s)`、自动选网，以及 `reg_check -> stop_cfun -> start_cfun -> sim_init` |
| `artery_qeng_uninitialized`、`artery_qeng_invalid_lte`、`artery_qeng_mcm_failed` | 观察到三种 MCM 取值受限情形的 QENG 回退。三组首个样本的 `SINR_RAW` 分别为 210、23、23，`SNR:N/A`，来源 QENG |
| `artery_roamlink_mcm_valid` | 心跳保留 MCM 的 `SNR:180`，无 QENG 来源标记 |
| `artery_qeng_error`、`artery_qeng_timeout` | 短查询错误或无回复时，基础心跳信号维持 N/A |
| 补充 `Info_Get` CONNECTED | 仅在测试副本给 Info 桩填 CONNECTED 与 `127.0.0.1`，观察到 `wait_for_connect -> net_connected`。生成的快照有 `state=net_connected`、`channel=SIM`、`status=1`、`type=1` 和该 IP。宿主机的 `getifaddrs()` 返回失败，快照 `ifname=none`。TCP socket 也返回 `Operation not permitted`，因此该次结果仅支持状态推进、心跳与快照 |

六个 Roamlink 心跳场景由 `driver.c:15` 的链接包装指定 active，实际执行产品主线程采集。Roamlink 任务状态机和 RBMaster 未进入该测试。这些场景从真实源码生成日志，使用相同的字段断言回放给 idialLog，见下一节。

## 独立 AT 传输测试

将固定版本的 `at.o` 和 `seas_log.o` 链接到一次性的 PTY 驱动，使用非阻塞、raw 模式的端点和主机原始单调时钟。以下 6 个用例通过所列断言，耗时为该次观察值。

| 实现与输入 | 实测 |
| --- | --- |
| 短查询，正文含 `ERROR`，终止 OK 拆成两次写入 | 0，约 56 ms。正文和完整终止行都被保留 |
| 短查询，完整的 `+CME ERROR:` 结果行 | 1，约 1 ms |
| 短查询，每 40 ms 给一段正文，OK 超过 120 ms 总预算 | 1，约 123 ms，结果无 OK |
| 短查询，回复超过 12 字节输出缓冲，终止行尚未收全 | -1，缓冲仍有 NUL 终止 |
| 控制查询，首个回复块正文含 `ERROR` | 1，约 0.2 ms，错误分支复制该块 |
| 控制查询，正常正文且 OK 拆成两次写入，间隔 50 ms | 1，约 239 ms，终止词未匹配，输出缓冲维持原值。传入的 select 等待参数为 160 ms |

PTY 测试核验 C 函数对受控分块、错误、超时和缓冲边界的行为。板端模组的实际分块及长命令时序仍需原始串口证据。

## DataCall 归因和 COPS 部分响应

[拨号辅助测试](verification/callback_audit.c) 链接实际固件对象，通过桩控制 Stop 返回值和单调时间，直接送入 SDK 头定义的事件结构。9 次回调观测符合下表。

| 输入 | 观测 |
| --- | --- |
| profile 或 family 不匹配的断开 | 各自记 SDK_URC，保留原 Stop 归因 |
| 匹配的 CONNECTED 事件 | 发布在线，不消费待匹配的 Stop |
| 匹配断开，Stop 在 100 秒第 1 纳秒，回调在 130 秒最后一纳秒 | 记 APP_STOP。实现用秒字段之差，接受差值 30 |
| 再次收到匹配断开 | 已消费，记 SDK_URC |
| 秒字段差值 31 的匹配断开 | 已过期，记 SDK_URC |
| Stop 失败或后续已经发起新 Start | 待归因已清除，分别记 SDK_URC |
| 同一 profile 和 family 先后提交两次 Stop | 匹配断开时消费第二次原因，单槽归因无法区分两次 Stop 对应的 SDK 回调 |

同一驱动也直接调用 `parse_oper_list_info()`，输入含一个有效候选和一个未闭合的尾部元组。结果为 false，队列仍留有一个候选。状态机随后如何使用队列按 [02](02_dial.md) 对照。此测试未运行真实 SDK 的异步调度和模组 COPS 扫描。

## idialLog 日志消费回归

在 [对端基线](09_运行依赖对照.md) 构建并运行 `arterytest`，结果为 37 项通过、0 失败。覆盖状态停留、旧回调和新归因、日志混流、小区和 DENY 判据，并回读已有的 1.29.15 真机样本。

```sh
consumer_dir=$(mktemp -d /tmp/artery-idiallog-verify.XXXXXXXX)
idiallog=/home/tronlong/lyp/perCode/idialLog
make -C "$idiallog" BUILD_ROOT="$consumer_dir/build" arterytest
(
    cd "$idiallog"
    "$consumer_dir/build/tests/regression/arterytest"
)
```

另运行 `make -C "$idiallog" BUILD_ROOT="$consumer_dir/build" hostruntest`。先用仓库原夹具，之后用临时目录的新 Artery 日志替换对应输入。其他产品仍回放原夹具。两次输出均为 20 个结论例、11 个新字段例、0 失败、0 跳过。此汇总行之外还分别运行 9 个心跳用例，其中 Artery 占 6 个。新 Artery 日志的六组心跳字段断言都通过，测试采到的样本数为 12、12、13、13、3、2。测试断言检查来源、SNR、原始 SINR、信号字段和断网误报，也检查注册和弱信号场景。

## 分析核对口径

- 函数定义采用 Git 固定提交的 C 语法树提取。索引包含内嵌库的条件编译定义，编译输入范围和计数见 [10](10_源码函数索引.md)。
- 核对 308 个函数签名及其起止行、30 个状态文件键、19 个状态名称、18 个 switch 分支和文档链接。
- 四个 260605 历史包做了 24 个文件哈希对比和 12 项脚本语法检查，见 [13](13_Roamlink部署包.md)。当前基线的整包构建、部署、真模组和设备断电测试处于待验收状态，见 [08](08_核对与工单.md)。
