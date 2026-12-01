# 01 — 启动、退出和心跳

源码基线见 [总览](00_总览.md)。入口只有 `main.c` 的 `main()`。工作线程推进状态机，主线程采集心跳和首次 SIM 诊断，SDK DataCall 回调提供独立的异步事件。

## 入口与辅助函数

| 函数 | 实现 |
| --- | --- |
| `dial_shutdown_signal_handler()`，`main.c:51` | 只写 `volatile sig_atomic_t` 退出标志。 |
| `install_shutdown_signal_handlers()`，`main.c:57` | 为 SIGTERM 和 SIGINT 安装同一处理器，`sa_flags=0`。 |
| `write_dial_version_file()`，`main.c:69` | 打开 `/tmp/dial_version.XXXXXX`，设为 0644，检查格式化写入和关闭结果，成功后 rename 到 `/tmp/dial_version`。失败记录日志并清理临时文件。 |
| `seas_log_config_init()`，`main.c:123` | 最多检查 10 次 SD 卡目录和 `f_bavail * f_frsize`。可用空间达到 1 GiB 时启用 60 MiB 文件日志，其余取 size=0。级别固定 INFO。 |
| `is_physical_sim_state()`，`main.c:170` | 将 `roamlink_starting` 和 `roamlink_active` 排除出 SIM 启动诊断窗口。 |
| `hb_scan_rmnet()`，`main.c:183` | 用 `getifaddrs()` 取第一个具 IPv4 地址且名称以 rmnet 起始的接口，再用 `getnameinfo()` 转为数字地址。返回值只描述本次接口扫描。 |
| `print_init_info()`，`main.c:218` | 工作线程创建前打印有效策略。AT 可用时查询 IMEI、FW、COPS 快照及同组 CEREG 文本。 |
| `main()`，`main.c:257` | 装配日志和信号，记录单调启动时刻、版本文件，创建 manager 和工作线程，随后进入采样循环。manager 分配或线程创建失败退出 1。AT 口打开失败时告警后仍启动工作线程，后续 AT 操作使用同一无效 fd。固定版本唯一的 `at_init()` 调用在 `src/dial/dial.c:122`。 |

`main.c:523` 在退出标志置位后 join 工作线程，并尝试清理当前 dial 创建的 RBMaster。调用方忽略清理返回值并打印完成日志。工作线程会在当前 AT、SDK 调用或 sleep 返回后观察标志，因此退出时延取决于所处状态。DataCall Init 失败有另一条进程级退出入口，见 [02](02_dial.md)。

## 首次 SIM 注册诊断

`main.c:311` 以启动查询和线程创建后的 `hb_last` 为起点，约 30 秒后首次允许采样，随后以 30 秒为间隔。还要满足 NW 初始化且处于物理 SIM 诊断窗口。每轮分别读取 CEREG 和 CPIN，在追加 COPS、CGATT、CEER 前后重读状态。

| 条件 | 诊断结果 |
| --- | --- |
| CEREG 查询或解析失败 | 状态未知，记录 `[INIT][SIM-REG]` 查询失败提示。 |
| CEREG 1 或 5，或主线程看到 `net_connected` / `roamlink_active` | 关闭本次进程的启动诊断。 |
| SIM READY 且 CEREG 3 | `NETWORK REJECTED`，保留信号和注册证据。 |
| SIM READY 且 CEREG 6–13 | `LIMITED SERVICE`。 |
| SIM READY 且合格样本的 CEREG 为 0、CSQ 为 10–31，距这组样本的计时起点至少 120 秒 | `SUSPECTED subscription issue`，属于日志推断。 |

后三种详细诊断仅打一轮。120 秒判据由这些离散样本和单调起点计算，主循环跳过采样时没有连续注册状态证据。账户状态仍取运营商侧证据。

## 周期观测

| 周期 | 采样与输出 |
| --- | --- |
| 约 5 秒 | `nw_at_get_csq()` 尝试短 AT 查询，变化时更新 `/tmp/network_csq`。返回 -1 时主线程保留旧值，返回 99 时 manager 内存值转换成 0。 |
| 30 秒 | `main.c:449` 取 MCM 注册摘要、LTE 信号，打印 state、csq、`SRV/RAT/DENY`、`RSRP/RSRQ/SNR/RSSI`、`tcp_fail`、`rl_fail`。 |
| 300 秒 | 同轮 QENG 回复提供小区字段，另取运营商、CEREG，独立扫 rmnet 得接口、IP 和 RX。起始时刻与基础心跳一同初始化。 |

30 秒心跳在采样开始时属于 Roamlink 且 MCM LTE 数据无效时尝试 QENG。基础心跳和扩展心跳到期重叠时复用同一次回复。如果输出时已经切回 SIM，基础心跳跳过该 QENG 信号。QENG 的 SNR 以 `N/A` 输出，`SINR_RAW` 保留原值，`LTE_SRC:QENG` 标明来源。MCM 数据和状态分别采样，日志可能跨状态边沿。

主线程采样持有 AT 或 NW MCM 的各自互斥锁，并用本地缓冲区保存接口信息。共享的 `dial_st`、计数器和 `csq` 仍是普通标量，各状态和诊断字段之间没有统一的同步快照。接口指针的所有权留在工作线程。见 [03](03_at_nw.md) 和 [06](06_status_log_tz.md)。
