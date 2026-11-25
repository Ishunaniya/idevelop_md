# open_dial 开发指引

本目录保存 EC200A 拨号技术资料。代码和构建入口在独立的 [open_dial 源码仓库](../../../code/open_dial/)。本指引按 `PATCH_R02A04 @ 4435ee5` 核对，对应设备版本 `dial_ec200a_1.28.15_patch`。排查其他版本时，先记录设备的模块、固件、`/tmp/dial_version` 和匹配的源码提交，再按该提交核对行为。

## 去哪里查

| 任务 | 入口 |
| --- | --- |
| 启动、等待 `ecm0`、单实例、版本写入和已联网保活 | [main.c](../../../code/open_dial/main.c) |
| 首次拨号、运行期状态机、Fast Fail 和分级恢复 | [dial.c](../../../code/open_dial/dial.c) 的 `dial_loop()` |
| PDP 回调、接口、路由、NAT 和 DNS | [data_call.c](../../../code/open_dial/data_call/data_call.c) 的 `data_call_status_ind_cb()` |
| AT 访问和解析、SIM、网络域与 APN | [at/](../../../code/open_dial/at/)、[sim/](../../../code/open_dial/sim/)、[nw/](../../../code/open_dial/nw/)、[apn/](../../../code/open_dial/apn/) |
| Ping 探测、单调时钟、状态文件和重启配置 | [misc.c](../../../code/open_dial/misc.c)、[reboot_conf/](../../../code/open_dial/reboot_conf/) |
| 拨号日志、诊断采集开关和 CP Dump | [logger_sd.c](../../../code/open_dial/logger_sd.c)、[diag/](../../../code/open_dial/diag/) |
| 公共 SDK 头文件和拨号常量、启动期 `Ql_SendAT()`、双端队列实现 | [_public.h](../../../code/open_dial/_public.h)、[test_utils/](../../../code/open_dial/test_utils/)、[cc_deque/](../../../code/open_dial/cc_deque/) |
| 设计与历史版本、现场排障、设备回归 | [拨号实现](design/README.md)、[排障手册](troubleshooting/README.md)、[设备回归](test/README.md) |
| 原厂 SDK/API、现场案例、固件与 FOTA | [原厂资料](ec200a_wd/README.md)、[案例索引](cases/README.md)、[固件索引](firmware/README.md) |

发布变更见源码仓库的 [README.md](../../../code/open_dial/README.md)。历史文档中的平台架构、L3 动作和诊断默认值随版本变化，以当前提交的 `Makefile`、`main.c`、`dial.c` 和 `diag/diag.h` 为准。核对 `R02A04_PATCH` 等其他分支或设备机型时，先看[现场版本与恢复策略对照](troubleshooting/HANDOVER_DEBUG_EXPERIENCE_EC200A.md)。

## 启动、回调和设备接口

- `main()` 等待 `ecm0`，初始化日志和诊断。启动时 ping 已通就先进入保活监控，连续失败后转入 `dial_loop()`。单实例判断沿用 BusyBox 下的 `pidof <进程名> | wc -w`。
- `dial_loop()` 初始化 data call、网络域和 SIM，读取 ICCID，配置 APN，再创建并启动拨号。调用其他 `ql_nw_*` API 前先执行 `ql_nw_init()`。APN 在 `/usr/dial/apn.json` 按完整 ICCID 匹配，写入和绑定都使用 `DATA_CALL_APN_PUBLIC`（6），IPv4 使用 `QL_NET_IP_VER_V4`。
- SIM 状态和 SDK 服务异常回调只传递状态，由主循环处理。当前 SDK 服务异常分支清除标志并记录 `[FATAL]`，随后继续循环。需要判断进程是否重拉时，核对后续启动日志或 PID。
- PDP 状态回调按稳定的 `DIAL_CALL_NAME` 过滤，重拨后的数值 call ID 可能变化。处理 `CONNECTED → IDLE` 和 `DISCONNECTED` 时都要清理连接状态、该接口的路由和 NAT 规则以及临时 DNS 文件。配置 DNS 时保留 LF 换行。
- PDP 已连接和 ping 判活分别观察。状态回调在 PDP 建立时即可写入连接状态，恢复门控由 `dial_loop()` 中的首次 ping 成功解锁。当前探测目标由 `misc.c` 的 `test_can_ping_google()` 定义，为 `8.8.8.8`。

| 设备路径 | 当前读写约定 |
| --- | --- |
| `/tmp/network_status` | `update_network_status()` 写入，`1` 为连接，`0` 为断开 |
| `/tmp/dial_Status` | `0` 为拨号连接，`1` 为断开 |
| `/tmp/dial_version` | `main.c` 通过临时文件和 `rename()` 写入，版本号取自 `MAIN_VERSION`、`SUB_VERSION`、`PATCH_VERSION` |
| `/tmp/dial_retry_count` | 启动 Fast Retry 次数，首次 ping 成功后清理 |

## 恢复与诊断

- Fast Fail 独立于分级恢复。前 3 次拨号启动可在 PDP 超过 60 秒仍未建立，或 PDP 建立后超过 10 秒 ping 仍未成功时退出，由设备保活机制重拉。
- 启动时若读到 `/tmp/exit_count.txt` 的计数达到 20，`main()` 会清零该计数并尝试 `restart_cfun()`。这条路径独立于 L2，受 `/tmp/cfun_count.txt` 的 10 次上限和 `/tmp/cfun_last_call.txt` 的 600 秒间隔约束。
- Ping 路径连续失败 3 次才确认故障。SIM 非 READY 时可提前设置 `start_fail_ts`，SIM 恢复 READY 后继续走常规 ping 周期。L1/L2/L3 需要恢复策略开启且 `has_connected_once` 已置位。运行期窗口使用单调时钟，新增阈值和状态码沿用命名常量或枚举。

| 档位 | 触发与动作 |
| --- | --- |
| L0 | 按 SDK 自重连路径等待 |
| L1 | 断网超过 30 秒，`REG=0` 跳过。软重拨，冷却 60 秒 |
| L2 | 常规断网超过 5.5 分钟，冷却 5 分钟。最近的注册采样为 `REG=0` 时，断网超过 90 秒走快速路径，冷却 90 秒。执行射频重置 |
| L3 | 断网超过 30.5 分钟后执行设备 `reboot`。仅当 `/tmp/do_06` 解析为完整整数 `1` 时按 30 秒间隔等待，最多 5 分钟。换电结束、等待到上限或标记异常时执行重启并记录原因 |

- 启动期账户诊断区分 CEREG 查询失败（`-1`）、未注册（`0`）、注册拒绝（`3`）和受限状态（`6..13`）。拨号初始化完成约 30 秒后开始判断，SIM READY 且 CSQ 为 10–31 时累计连续 `REG=0`，满 120 秒提示疑似账户问题。首次注册或 ping 成功以及输出一条明确诊断后均结束该诊断流程。
- 拨号日志位于 `/media/sdcard/dial_log/`，按天存放，时钟未同步时进入 `unsynced/`。`dial_log()` 和 `log_close()` 共用递归锁，SDK 回调也可能写日志。故障快照调用以 `diag_snap_done` 判定当前故障周期是否已经取证。
- 此提交的 `DIAG_SYNC_DMESG_LOGCAT_ENABLED` 和 `DIAG_LIVE_LOGCAT_ENABLED` 均为 0。启动时 `diag_live_capture_init()` 清理遗留的采集进程，`setup_cp_dump_capture()` 处理 CP Dump 的挂载和扫描。网口统计心跳 `[HEARTBEAT-NET]` 默认关闭，由 `DIAL_ENABLE_HEARTBEAT_NET_LOG` 控制。
- 重新启用实时采集时，检查已联网保活和运行期心跳两处维护入口、logcat 轮转参数的单参数形式，以及子进程停止时的 SIGTERM/SIGKILL 路径。子进程在 `fork()` 后直接准备 `exec`，把日志留在父进程，避免继承其他线程持有的日志锁。

## 构建与验证

1. 在源码仓库根目录执行 `make -n all`，核对实际的工具链、SDK 头文件和库路径。此提交的 [Makefile](../../../code/open_dial/Makefile) 引入 R02A04 SDK 的 `sdk.mk`，在当前机器解析为 ARMv7 hard-float 的 `arm-openwrt-linux-gcc`。部署前核对设备和产物架构。
2. `make all` 会递归收集 `.c` 文件，覆盖 Git 跟踪的 `dial` 并复制产物到 `~/output_debug`。仅验证编译时，可在临时源码副本移除 `all` 规则里的复制命令，执行 `make all DIAL_TARGET_EXE=dial-verify` 和 `file dial-verify`，由 `make` 保留 SDK 导出的构建环境。核对编译告警以及源码仓库的 `git status --short`。
3. 按[设备回归入口](test/README.md)选择与改动对应的真机用例。变更拨号或恢复时，至少核对首次拨号、PDP 与 ping 判活、首连前门控及首连后的受影响档位。涉及 L3 时分开记录换电结束、持续换电满 5 分钟、标记异常三条重启路径。现场取证先核对运行版本、采集开关及设备实际日志。

本基线已在临时源码副本完成交叉编译，产物为 ELF32 ARM hard-float。设备侧结论以对应固件上的回归记录为准。
