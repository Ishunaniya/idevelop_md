# 05 — Roamlink、license 与策略切换

源码基线见 [总览](00_总览.md)。Roamlink 由独立的 RBMaster 接管虚拟 SIM。dial 经文件探测、进程管理和本机 TCP 控制切换，以固定目标 TCP 握手及接口流量判断链路。

## 策略及启动降级

`roamlink_read_policy()`（`src/roamlink/roamlink.c:502`）读取 `/usrdata/network.ini` 的 `network:network_select`。不存在、解析失败、超出 1–4 均用 4。策略读一次，构造和首次 dispatch 仍可能降级。

| 值 | 启动与运行期行为 |
| --- | --- |
| 1 PREFER_ROAMLINK | 首选 Roamlink。Roamlink 启动超时、连续 TCP 失败或 RX 无增长超时后切 SIM。进入备用 SIM 路径后已满 300 秒且本轮 TCP 通过时尝试回 Roamlink。 |
| 2 PREFER_SIM | 首选 SIM。SIM 注册超时或第三次 TCP 失败时可切 Roamlink。进入备用 Roamlink 路径后已满 300 秒且本轮 TCP 通过时尝试回 SIM。Roamlink 故障也回 SIM。 |
| 3 FORCE_ROAMLINK | 进入 Roamlink 后，其超时和故障均在该通道重启。启动探测不满足时，构造或 `none` 的统一防守仍可落到 FORCE_SIM。 |
| 4 FORCE_SIM | 只走物理 SIM。证书缺失且满足前置条件时仍可在 SIM 联网后启动 RBMaster 以下载 license。 |

策略 2/4 的配置启动时若已发现 RBMaster，先发 STOP 并等待，再执行部署探测。探测降级出现在这一步之后。进入 `none` 时仍要按有效策略及 `roamlink_available` 决定初始状态。初始 `network_type` 在构造器写出，策略 3 的缺证书降级可能使类型文件暂时先留 2，直至后续状态写值。

## 部署探测与 license

| 函数 | 实现 |
| --- | --- |
| `roamlink_probe()`，`src/roamlink/roamlink.c:142` | 依次查 RBMaster 可执行、`/opt/conf.ini` 存在以及主 license 文件非空，返回 NO_PACKAGE、CONF_MISSING、LICENSE_MISSING 或 OK。文件就绪判据不包含证书内容验证。 |
| `roamlink_check_availability()`，`:188` | 将探测结果折叠为布尔值。 |
| `roamlink_license_restore_from_backup()`，`:201` | 非空备份直接复制到主路径，以截断方式打开目标，写完 fsync。构造器随后重新探测。 |
| `roamlink_license_appeared()`，`:271` | 检查文件非空，两次 stat 间隔 2 秒并要求大小相同。 |
| `roamlink_license_write_backup()`，`:307` | 同目录临时文件，完整写入，复查源文件大小和 mtime，fsync 文件、关闭并 rename，再 fsync 父目录。rename 前失败保留旧备份。 |
| `roamlink_license_backup_and_reboot()`，`:474` | 备份成功才 sync、sleep(2) 并调用 reboot。备份失败直接返回供下一次轮询重试。若 reboot 调用返回，代码进入无限 sleep 循环。 |

`dial_mng_new()` 在探测 OK 且备份缺失/空时补写备份，失败仅告警。缺包或缺 conf 本次运行降至 FORCE_SIM。缺 license 时先尝试从备份恢复。无备份时策略 1/2/4 置 `license_pending` 并走 SIM，策略 3 保留原标志直到 `none` 的防守。

`dial_task()` 首次到 30 秒后进入 license 文件检查，之后按最近一次轮询时刻计算 30 秒间隔。300 秒总预算始终以构造器的等待起点计算。只有 SIM Info 返回已连接后才尝试启动 RBMaster，随后无论是否 fork 成功、是否复用已有进程，都将 `rbmaster_started` 置为 true。总预算结束时清 pending，若该标志已置位，则调用仅清理自有 PID 的函数、Stop SIM 呼叫、开门控并回注册。该路径与 pending 期间第三次 TCP 失败的恢复不同，见 [02](02_dial.md)。

两路回切时间记录于进入备用路径时，包含重新注册、启动和等待时间。中间探测失败不会重启该 300 秒计时。到期后仍须等到对应的 TCP 成功分支。

## RBMaster 进程和控制

| 函数 | 实现 |
| --- | --- |
| `roamlink_reap_child()`，`src/roamlink/roamlink.c:33` | 对记录的 PID 做定向 `waitpid(WNOHANG)`，避免竞争回收其他组件的子进程。 |
| `roamlink_is_master_running()`，`:548` | 扫描 `/proc/<pid>/cmdline` 中首个字符串的 RBMaster 文本，返回进程存在信号。 |
| `roamlink_start_master()`，`:665` | 回收已退出子进程，发现同名进程时复用。否则 fork，子进程切到工作目录、重定向标准输出与错误并 exec。父进程记录 PID，等待约 3 秒。 |
| `roamlink_shutdown_owned_master()`，`:56` | 有自有 PID 才进清理路径。先向共享环回端点发 STOP，然后对自有 PID 发 SIGTERM 并最多轮询约 3 秒，必要时 SIGKILL 并等待回收。正常退出、DataCall Init 失败和 license 超时三个调用点均忽略返回值。 |
| `roamlink_kill_master()`，`:597` | 按 `/proc` 扫描向匹配进程发送 SIGTERM，等待后再次扫描并 SIGKILL 残留，随后回收已跟踪的子进程。用于 FORCE_ROAMLINK 的整路重启。 |
| `roamlink_send_cmd()`，`:734` | 非阻塞连接 `127.0.0.1:5568`，select 和 SO_ERROR 核对连接结果。再切回阻塞，单次发送字符串并关闭。成功依据 send 非负值，没有业务应答处理和完整发送重试。 |
| `roamlink_start_service()`，`:859` | 持 AT 锁发 `AT+COPS=0`。结果只用于日志。发送 `RBstartServiceMaster` 成功才在该函数写 type=2。 |
| `roamlink_stop_service()`，`:896` | 发送 `RBstopServiceMaster`。两种结果均写 type=0 并等待 3 秒，返回控制命令发送结果。 |
| `roamlink_mark_network_type()`，`:831` | 打开并截断单值文件，写当前传入的标记。 |

## 启动与保活状态

- `roamlink_starting`（`src/dial/dial.c:1791`）每轮测试固定 TCP，另睡 10 秒。成功写在线，记录 RX 基线并进入 active。失败且经过时间严格大于 300 秒时，策略 1/2 停服务、释放 APN，从已有 NW handle 的 `sim_init` 或首次 `init` 重入。策略 3 停、杀、重新拉起并留在 starting。
- `roamlink_active`（`:1883`）每 30 秒探测一次。成功清失败计数并写在线。策略 2 先核对回切条件，实际回切后用 `did_switch` 跳过同轮 RX 读取，同时仍可能打印 `no rmnet_data iface found`（`:1963`、`:2064–2071`）。该日志也用于实际读取失败，单看它无法区分两种路径。若读取到接口总量且较基线增长，更新时间和基线。无增长达到 120 秒则进入恢复，RX 正常摘要间隔为 3600 秒。
- active 连续三次 TCP 失败，或 TCP 成功但 RX 无增长达到阈值时，写离线。策略 1/2 走物理 SIM，策略 3 走重启并进入 starting。启动和保活多处未用 `roamlink_start_service()` 的返回值分流，后续可达性负责决定状态。
- RX 来源是系统全部 `rmnet_data*`，接口被替换或重置可导致总量回落。TCP 探测和 RX 增长均属于代理指标，现场成功判据应结合实际通道和应用流量。
