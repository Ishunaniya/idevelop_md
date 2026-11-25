# open_dial_for_artery 维护指南

## 工作目录与核验基线

- 当前会话工作区 `/home/tronlong/lyp/perCode/idevelop_md/open_dial_for_artery` 是 `idevelop_md` 中的项目资料目录。排障资料、交付记录、现场诊断脚本和宿主机回归脚本在这里维护，入口见 [README.md](README.md)。
- 固件源码位于独立 Git 仓库 `/home/tronlong/lyp/code/open_dial_for_artery`。拨号程序、APN 样例、构建配置的改动应落在这个源码检出。文中的 `main.c`、`Makefile`、`src/` 和 `apn/` 路径均相对固件源码根目录，`docs/`、`scripts/` 和 `tests/` 路径均相对本工作区。
- 核验时固件分支为 `feature/dual_channel_switch`，HEAD 为 `e4930fd3286bc5c6b5777ebd90b90757939cadd7`，Git 跟踪文件无本地改动。`main.c` 的版本宏为 `1.29.18`。多个提交复用这个版本号，复核代码行为时同时记录提交和产物 SHA-256，现场版本从运行日志或设备状态取证。
- 固件仓库的 `README.md` 主要记录版本沿革，`CLAUDE.md` 和 `md/` 被该仓库的 `.gitignore` 忽略。当前本地 `CLAUDE.md` 仍写 `1.29.14`，其中的版本、心跳间隔及旧缺陷清单需要回查对应源码与提交。分析当前行为时优先核对实际执行的源码、`Makefile` 和目标版本配置。
- 仓库构建目标是 Quectel EC2x/EG2x OpenLinux 上的 `dial`。这里的现场资料聚焦 Artery EG25，代码通过 SDK 管理物理 SIM 数据呼叫，通过外部 `RBMaster` 管理 Roamlink 虚拟 SIM。通用 `open_dial`、其他模组实现和 Windows `idialLog` 各自有独立源码。比对移植逻辑或解析器时先确认目标仓库和版本。

```sh
src=/home/tronlong/lyp/code/open_dial_for_artery
git -C "$src" status --short --branch
git -C "$src" rev-parse HEAD
git -C "$src" ls-files -- main.c Makefile src apn
```

## 源码入口

| 位置 | 职责和定位入口 |
| --- | --- |
| `main.c` | 初始化日志、退出信号和版本文件，调用 `dial_mng_new()`，创建 `dial_task`，采集 CSQ、启动期 SIM 诊断和心跳 |
| `src/dial/dial.c`、`dial.h` | `dial_mng_t`、状态和定时器，`dial_task()` 拨号、重试及切换，`dail_start_data_call()`、`dail_stop_data_call()` 和异步回调，`dial_status_update()` 汇总快照与断网统计 |
| `src/sim/` | MCM SIM 句柄和 SIM 就绪检查，ICCID、IMSI 读取。`sim_card_ready()` 对照 SDK 的 3GPP 应用状态枚举 |
| `src/nw/` | MCM NW 句柄、PS 注册、DataCall 状态、AT 查询包装、接口及流量统计、IPv4 TCP 探测。`nw.h` 定义对外状态路径和探测目标 |
| `src/at/` | `at_init()` 打开非阻塞 `/dev/smd8`。`Ql_SendAT()` 用于控制命令，`Ql_SendATQuery()` 用于带整笔事务截止时间的短查询 |
| `src/apn/`、`apn/` | 从 JSON 选择 APN 并设置 SDK profile，维护 APN 对象及运营商列表。`apn/` 提供 normal、BEM、simboss 三组样例 |
| `src/roamlink/` | `roamlink_read_policy()` 读取策略，`roamlink_probe()` 探测部署条件，管理 license、RBMaster 及控制命令，写通道标记 |
| `src/status/` | `dial_stat_name()`、`dial_policy_name()` 和 `dial_status_write()`，定义 INI 快照字段及输出形式 |
| `src/tz/`、`src/seas_log/` | 解析联网后的 `AT+QLTS=1` 并保存时区。`seas_log` 提供分级输出及单文件日志轮转 |
| `src/json/`、`src/opt_iniparser/`、`src/cc_deque/` | 随程序编译的 cJSON、INI 解析器和 deque。deque 用于运营商候选和 APN 的运营商列表 |

`Makefile` 直接编译 `main.c` 与所列 `src/` 子目录下的 `.c`。源码检出还跟踪 `dial`、部分 `.o` 和 `.d`、`html/`、`latex/`、`understand/` 及 `.vscode/`。定位当前行为时从编译输入出发，历史生成物和编辑器配置用于辅助查阅。基线的源码仓库仅提供 `all` 和 `clean` 构建目标，现场部署及测试入口见本文后两节。

## 状态机、策略与恢复

### 物理 SIM

正常路径在 `dial_task()` 的 `switch` 中。下面省略各枚举的 `dial_stat_` 前缀。`src/dial/dial.h` 定义 19 个状态，`src/status/status.c` 映射全部 19 个状态名。`dial_task()` 有 18 个对应的 `case`，`stop_call` 仅保留在枚举和名字映射中。

```text
none → init → sim_init → sim_check → sim_op → reg_check → cereg_check
  → precondition_check → pre_start_call → start_call → wait_for_connect
  → net_connected
```

- `init` 初始化 NW client，`sim_init` 初始化 SIM client，`sim_check` 等待 SIM 应用 READY。SIM 检查超时阈值为 3600 秒。`sim_op` 依靠 ICCID 推进，IMSI 读取失败只记录告警。字段 `sim_initialized` 在 `dial_init()` 成功后置位，用于回切时复用已初始化的 NW client。
- `reg_check` 要求 MCM PS 域注册且服务状态为 `SERVICE_FULL`，`cereg_check` 再检查 `AT+CEREG?` 的已注册或漫游状态（1、5）。两级共享 300 秒注册超时预算。超时进入 `reg_timeout_handler`，策略 1/2 且 Roamlink 可用、无 license 等待时转 Roamlink，其余走 `AT+COPS=0`、`stop_cfun`、`start_cfun` 再回 SIM。
- `apn_scan_from_json()` 按 `/usr/dial/apn.json` 的 `apn` 数组顺序匹配第一个非空 ICCID 前缀，长度取该条 JSON 字符串长度。仓库中 simboss 样例使用 5 位，normal 和 BEM 样例使用 6 位。配置键包括 `iccid`、`apn`、`usrname`、`pwd`、`supplier`、`oper`、`is_oper_select`。`supplier` 用于日志，`oper` 值随 APN 对象分配和释放，选网状态用的是从模组扫描得到的独立候选 deque。未匹配或读取、解析失败时 `apn_get_apn_obj()` 尝试分配默认空 APN 对象。匹配项的 `is_oper_select` 缺失或非布尔时默认为 `true`，默认空对象的该标志为 `false`。
- `precondition_check` 调用 `QL_Data_Call_Init_Precondition()`。`pre_start_call` 写 APN，`apn_scan_idx()` 当前直接调用 `apn_set(1, ...)`，设定 IPv4 profile 1，随后调用 `QL_Data_Call_Set_Default_Profile()`。`start_call` 以 `is_func_called` 为 Init/Start 门控，Start 成功清门控，失败保留门控以便重试。`AUTO_REDIAL` 已定义，Start 请求中的 `reconnect=true` 是 SDK 参数，应用状态机还执行自己的恢复流程。60 秒基线用于 Start 成功后 `wait_for_connect` 的等待，Init/Start 返回前的耗时需分别核对 SDK 调用。
- `net_connected` 同时观察 DataCall 状态、接口 RX 和 TCP。TCP 探测间隔 60 秒，连续失败阈值为 3。每次 TCP 检查的成功和失败均刷新 `dial_timer`，应结合 TCP 检查顺序、两只定时器和 RX 分支的严格 `> 60` 比较解释重拨。单独的 DataCall 断开、第三次 TCP 失败、RX 超时以及 license 等待超时是不同恢复入口。

| 入口 | 当前分支与下一状态 |
| --- | --- |
| `wait_for_connect` 超时 | 停止旧呼叫、打开重拨门控。APN 允许选网时去 `list_oper`，否则发送 `AT+COPS=0` 后去 `reg_check` |
| `list_oper` | 队列为空时用 `AT+COPS=?` 扫描，超时参数 180 秒。仅将 `stat=1` 且数字码为带引号字段的候选入队。扫描失败达到两次或扫描后没有候选则回 `reg_check`，有候选进入 `select_oper` |
| `select_oper` | 取队首，以 `AT+COPS=1,2,<PLMN>` 尝试手动选网，超时参数 30 秒。成功后移除队首并去 `stop_cfun`。失败达到两次时移除队首，有余项回 `list_oper`，队列耗尽直接去 `start_cfun`。取不到队首的防御路径去 `stop_cfun` |
| `stop_cfun`、`start_cfun` | `AT+CFUN=0` 成功后去 `start_cfun`，`AT+CFUN=1` 成功后去 `sim_init`。两条命令各传入 15 秒超时。连续失败达到 `AT_RETRY_NB=2` 则回 `reg_check`。成功路径在持 AT 锁时还有 5 秒等待 |
| `net_connected` 中 DataCall 失联 | 写离线，打开门控，清 TCP 失败计数并回 `reg_check` |
| `net_connected` 中第三次 TCP 失败 | 写离线并清 TCP 计数。普通 FORCE_SIM 停旧呼叫、打开门控并回 `reg_check`。策略 1/2 切 Roamlink。`license_pending` 分支直接回 `reg_check`，缺少停旧呼叫及打开门控 |
| `net_connected` 中单独 RX 超时 | 写离线并清 TCP 计数，直接回 `reg_check`，缺少停旧呼叫及打开门控。与 TCP 失败共享部分计时状态，现场触发需要实际时间线 |

### 策略选择与 Roamlink

`roamlink_read_policy()` 在启动时读取 `/usrdata/network.ini` 的 `[network]` 下的 `network_select`。文件缺失、解析失败、缺键或数值越界时按默认 4 处理。下表描述探测可用时的策略，启动探测可以覆盖有效策略值。

| 值 | 策略 | 初始路径和恢复策略 |
| --- | --- | --- |
| 1 | `PREFER_ROAMLINK` | 首选 Roamlink，故障时可切物理 SIM。SIM 备用阶段满 300 秒后，在 TCP 成功且满足可用性等门控时尝试回切 |
| 2 | `PREFER_SIM` | 首选物理 SIM，故障时可切 Roamlink。Roamlink 备用阶段满 300 秒后，在 TCP 成功时尝试回切 SIM |
| 3 | `FORCE_ROAMLINK` | 可用时从 Roamlink 启动，运行中的故障走服务停止及 RBMaster 重启。启动探测的降级规则仍适用 |
| 4 | `FORCE_SIM` | 走物理 SIM。基线的第三次 TCP 失败分支停止旧呼叫、重置门控并回注册检查，license 特殊流程见下文 |

- `roamlink_probe()` 依次检查 `/usrdata/roamlink/RBMaster` 可执行、`/opt/conf.ini` 存在、主 license 存在且非空。缺包或配置缺失会降级为 FORCE_SIM。license 缺失时先尝试 `/data/ufs/license.cer` 备份并重新探测。无可恢复备份时，策略 1/2/4 进入 `license_pending` 并以 FORCE_SIM 先拨。策略 3 不进入该激活流程，`dial_stat_none` 会依据 `roamlink_available=false` 的守卫把实际策略降为 FORCE_SIM。查这条路径时同时阅读 `dial_mng_new()` 和 `dial_stat_none`，前者的日志只反映其中一步。
- `license_pending` 从初始化起计总等待 300 秒，30 秒轮询一次。进入 `net_connected` 的成功路径才尝试拉起 RBMaster 下载 license。源码主证书路径为 `/usrdata/roamlink/etc/.pconfig/license.cer`。`roamlink_license_appeared()` 间隔 2 秒读取两次大小，要求非空且大小相同。主文件写到备份使用同目录临时文件、`fsync`、`rename` 和父目录同步，备份成功才请求重启设备。从备份恢复到主文件走单独的直接复制路径。证书内容及云端有效性需另取证。
- license 等待总超时后清除 `license_pending` 并保持 FORCE_SIM。若置过 `rbmaster_started`，则执行受管子进程清理、停止 SIM 呼叫、打开门控并回 `reg_check`。`rbmaster_started` 记录该路径已尝试启动，确认进程应另查 PID 和日志。较早交付资料和现场脚本提到 7200 秒，当前编译输入的 `LICENSE_WAIT_TIMEOUT_SEC` 是 300 秒，设备以实际交付版本为准。
- Roamlink 的 `roamlink_starting` 按轮做 TCP 探测，分支末尾休眠 10 秒，启动超时阈值为 300 秒。TCP 成功进入 `roamlink_active`，之后按 30 秒间隔探测，连续失败阈值为 3。活跃态还在 TCP 成功时检查 `rmnet_data*` 的累计 `rx_packets`，统计可读且 120 秒无增长可能触发策略定义的故障恢复。
- 两条通道的 TCP 探测均使用 `src/nw/nw.h` 的 `18.196.0.17:22` 和 5 秒连接等待。`nw_tcp_connectivity_test()` 通过系统路由建立 TCP 连接，成功表示该目标可达。判断特定通道、DNS 或业务是否正常，还需要相应的接口、路由或应用证据。
- SIM 转 Roamlink 的恢复路径会停止物理 DataCall 并按分支释放 APN 对象、初始化计数和启动服务。`roamlink_start_service()` 先尝试 `AT+COPS=0`，然后向 `127.0.0.1:5568` 发送 `RBstartServiceMaster`。切回 SIM 时发送 `RBstopServiceMaster` 并写 `network_type=0`，随后按 NW client 是否已初始化选择 `init` 或 `sim_init`。控制命令发送、进程存在和 `roamlink_active` 分别对应不同证据。
- `roamlink_start_master()` 检查进程后启动 RBMaster，并记录直接 `fork` 的子进程 PID。正常退出、DataCall 初始化失败退出和 license 下载超时走 `roamlink_shutdown_owned_master()`，按该 PID 做 TERM、等待及必要时 KILL 和回收。强制 Roamlink 的恢复路径另用 `roamlink_kill_master()`，涉及 `/proc` 扫描。改退出或恢复时分别核对两个调用链的处理范围。

## 并发、输出和排障

- 主线程约每 5 秒尝试 CSQ 查询，基础心跳间隔 30 秒，扩展心跳间隔 300 秒。Roamlink 状态且 MCM LTE 指标无效时，基础心跳可用本轮 `AT+QENG="servingcell"` 补充，扩展心跳复用同轮结果。保留 `LTE_SRC:QENG` 与 `SINR_RAW` 的含义，MCM 的 `SNR` 仍用 0.1 dB 单位。扩展心跳自行扫描 `rmnet*` IPv4，避免拿拨号线程会释放或重赋值的 `p_ifname` 和 `p_ipv4_data_call_info`。
- 启动期 SIM 账户诊断在 NW 初始化后按 30 秒间隔尝试，首轮最早在主循环开始约 30 秒后。主循环观测到注册成功、SIM 连通或 Roamlink 已激活后结束启动期诊断。`[INIT][SIM-REG]` 区分 CEREG 查询失败与有限服务。SIM READY 时，CEREG 拒绝或 CSQ 10–31 且采样到 `REG=0` 持续至少 120 秒会触发账户相关提示，真实账户状态仍需运营商确认。`nw_at_cereg_status()` 取符合 `<n>,<stat>` 的查询行并跳过单字段 URC，解析失败用 `-1` 表示。
- `at_init()` 在 `dial_mng_new()` 内打开 `/dev/smd8`，成功后尝试 `ATE0`、`AT`、`ATI`。打开失败时主线程记录错误后仍继续启动，当前调用链没有循环重开该串口的路径。排查 `CEREG` 或 CSQ 长期无数据时先回看这条启动日志。
- `g_at_port_mutex` 串行化同一进程的 AT 口使用。常规诊断短查询忙时跳过，获得锁后 `Ql_SendATQuery()` 用单调时钟约束整笔收发为 1000 ms，累积分段并要求完整结果码行。拨号侧 CEREG 另有约 1000 ms 等锁预算。旧的 `Ql_SendAT()` 每轮重设 `select` 等待，表中的长命令超时是传参值。`nw.c` 通过 `g_nw_mcm_mutex` 串行化相关 MCM 调用，心跳查询使用 `mcm_client_execute_command_sync_ex` 的 1000 ms 响应超时并复用已初始化句柄。使用内部加锁的查询或 `roamlink_start_service()` 时从未持有 AT 锁的调用点进入。
- `dial_task` 推进状态机，SDK 回调可能异步写网络状态和日志。Stop 归因按 profile、IP family 和 30 秒有效期匹配，一次匹配后消费，新一轮 Start 或 Stop 失败时清理。分析 `[SDK]` 时结合前序 stop 请求和 `APP_STOP`、`SDK_URC`，`err=0` 缺少明确断网原因。
- `dial_mng_t` 有跨线程读写的标量，AT 锁的作用域是串口事务。修改共享状态时核对读写线程和同步关系。`SIGTERM`/`SIGINT` 处理函数只置 `sig_atomic_t` 标志，主线程等待 `dial_task` 结束后清理受管进程。`QL_Data_Call_Init()` 失败则执行清理并 `exit(0)`，外部守护程序负责重新拉起。

| 设备端路径 | 核对要点 |
| --- | --- |
| `/tmp/dial_version` | 启动写入 `dial_eg25_1.29.18` 加换行，先写唯一临时文件再 `rename`。同格式也出现在 `DIAL Version` 日志 |
| `/tmp/dial_status` | INI 快照，有 `[dial]`、`[sim]`、`[network]`、`[counters]`、`[roamlink]`、`[stats]`。`version` 为纯数字版本字符串，状态机首次及约 30 秒周期输出，部分切换点额外刷新。写入 `.tmp` 后 `rename`，Roamlink 等非 SIM 类型的 `ip` 和 `ifname` 输出 `n/a` |
| `/tmp/network_status`、`/tmp/network_type` | 分别记录连通标记（0/1）和通道标记（0 切换中或未设置、1 物理 SIM、2 Roamlink）。启动时会按策略预写通道，回切后物理 SIM 成功连接才再次写 1。结合状态机、回调及探测结果读取 |
| `/tmp/network_csq`、`/tmp/network_plmn` | CSQ 文件仅在成功得到变化值时刷新，锁忙或应答失败保留旧值。原始 CSQ 99 在 `dial_mng_t` 中映射为 0。状态快照会读取 PLMN 文件，但基线编译输入中 `nw_mark_plmn()` 无调用点。当前运营商另查心跳中的运营商采集和 COPS 快照 |
| 系统接口及计数器 | SIM 连接后用 SDK IPv4 地址匹配接口，再读取 `/sys/devices/virtual/net/<ifname>/statistics/rx_packets`。Roamlink 读 `rmnet_data*` 计数合计。扩展心跳扫描的是 `rmnet*`，采集范围不同 |
| `/usr/dial/tz.ini` | SIM 连通后尝试用有效的 `AT+QLTS=1` 应答更新 `[dev]` 的 `tz` |
| `/media/sdcard/seas_log_dial.log` | 默认 INFO，启动最多等待约 10 秒确认 SD 卡可用空间达到 1 GiB，满足后启用 60 MiB 单文件轮转，到阈值截断重写。采集时同时保留控制台日志 |

分析现场时从版本、实际策略和通道出发，按 SIM READY → MCM 注册及 CEREG → APN/profile → DataCall 与 IP/GW/DNS → TCP/业务流量 → 切换或恢复串联证据。日志可按 `[INIT]`、`[HEARTBEAT]`、`[APN]`、`[COPS]`、`[OPER]`、`[SDK]`、`[OUTAGE]` 及 `state:` 查找。断网统计按 `net_connected`、`roamlink_active` 的状态边沿在快照更新时统计，首次联网前等待不计入已联网后的断网。内部时长使用单调时钟，跨设备或跨日志对齐时核对授时跳变。SIM 账户状态、运营商拒绝原因、射频硬件和云端 license 原因需相应外部证据。发布排障材料前遮盖 ICCID、IMSI、IMEI、APN 凭据等设备或账户信息。

连接回调会打印实际返回的 IP、网关和 DNS。`wait_for_connect` 里针对全零地址的自动重拨及写入公共 DNS 代码位于注释中。对于 SDK 已连通但地址全零的现场，单独记录回调、接口地址、路由和解析配置。

## 构建与回归

`Makefile` 使用 `arm-oe-linux-gnueabi-gcc`、`-march=armv7ve` 和 `-Werror`，依赖 EG25 Quectel SDK 的头文件、`libql_common_api.a`、MCM/QMI、DSI、日志和 `json-c` 等库。`QL_SDK_PATH` 默认指向执行目录上两级，独立检出需给出实际 SDK 路径，`SDKTARGETSYSROOT` 应指向 ARM 目标 sysroot。默认 `make all` 写源码根的 `dial`，`make clean` 删除该产物，两者都涉及当前已经跟踪的 `dial` 文件。日常只验证能否编译时用下面的临时输出方式。

本机用以下命令实际编译并链接了 `e4930fd`，交叉编译器为 GCC 4.9.3，`file` 和 `readelf` 确认为 32 位 ARMv7 EABI5 动态 ELF。编译验证用临时目录输出，可重新运行并独立核对生成物。

```sh
src=/home/tronlong/lyp/code/open_dial_for_artery
sdk=/home/tronlong/lyp/SDK/EG25/ql-ol-sdk
crosstool="$sdk/ql-ol-crosstool"
sysroot="$crosstool/sysroots/armv7a-vfp-neon-oe-linux-gnueabi"
compiler="$crosstool/sysroots/x86_64-oesdk-linux/usr/bin/arm-oe-linux-gnueabi/arm-oe-linux-gnueabi-gcc"
build_dir=$(mktemp -d /tmp/artery-agent-build.XXXXXXXX)
make -C "$src" QL_SDK_PATH="$sdk" SDKTARGETSYSROOT="$sysroot" \
    CC="$compiler --sysroot=$sysroot" APP_NAME="$build_dir/dial" all &&
    file "$build_dir/dial" && sha256sum "$build_dir/dial"
```

从本资料目录运行宿主机回归，需 Python 3 和宿主机 C 编译器，可用 `CC` 指定。显式传 `--source` 以定位到独立固件检出。脚本编译 `dial.c` 中的实际 C 函数和 `case` 片段，SDK、AT、网络等外部行为由桩提供。其覆盖范围见 [tests/redial_regression.py](tests/redial_regression.py)。

```sh
python3 tests/redial_regression.py \
    --source /home/tronlong/lyp/code/open_dial_for_artery/src/dial/dial.c
sh -n scripts/eg25_old_diag_network.sh
```

- 原样运行时，首项强制 SIM 第三次 TCP 失败通过，后续 `license_pending` 用例在 `check_redial()` 门控断言处中止，退出 1。`f37e66f` 改的是普通 FORCE_SIM 分支。
- 为查明中止后的用例，在临时目录复用同一测试的 C 片段、桩和原有断言，为每个顶层场景单独启动测试进程。11 个场景中 8 个通过，3 个失败。失败项是 `license_pending` 第三次 TCP 失败、强制 SIM 单独 RX 超时、策略 1/2 的单独 RX 超时场景，均停在 `dial_st == dial_stat_reg_check && is_func_called` 断言。另将策略 1 和 2 的 RX 子用例分别运行，两者都复现同一断言。RX 超时用例通过错开定时器构造该分支，现场触发仍需实际证据。
- 通过的 8 项覆盖普通 FORCE_SIM 第三次 TCP 失败、前两次 TCP 失败保持呼叫、健康连接保持呼叫、定时器同步时低流量循环保持连接、DataCall 失联重拨、策略 1/2 的 TCP 故障切换、策略 1 健康备用回切、Stop/Start 失败后的重试。宿主机桩从既有连接或 `start_call` 开始，直接验证两个状态处理片段和对应辅助函数。真机的 SIM 注册、SDK 回调时序、实际路由、Roamlink 云端激活及切换仍需要对应固件和板卡验证。

## 现场脚本与部署

- [EG25 现场诊断脚本](scripts/eg25_old_diag_network.sh) 已通过 `sh -n`，面向设备上的 BusyBox `sh`。运行 `sh eg25_old_diag_network.sh -v` 可收集详细输出。它读取运行文件、进程和接口信息，并按可用工具做网络探测。正常退出码为 0，健康判读看 `PASS/WARN/FAIL` 汇总和原始证据。运行 `dial` 时优先使用该脚本及已有状态和日志，外部进程直接读写 `/dev/smd8` 会竞争串口。
- 脚本基于约 `1.29.13` 的格式。它按 ICCID 前 6 位及固定文本格式查 APN，而源码按配置前缀长度解析 JSON。它把策略文件与快照策略不一致提示为未重启，而程序也会因 Roamlink 条件降级。它以状态文件超过 60 秒未更新报错，而 COPS 长查询、授时跳变和状态写入问题也会影响文件年龄。结合当前源码、原始日志和设备版本复核这些提示。
- `RBMaster`、看门狗和安装脚本由部署包提供。`v1.29.12` 提测说明所述看门狗链路由 `/etc/rc5.d/S60start_check_network` 启动，约 30 秒检查 `/usr/dial/dial` 进程，切换和恢复判断在 `dial_task()`。部署包可能混带不同版本的二进制和脚本。交付时记录源码提交、工具链和 SDK、目标 `dial` 校验值、设备启动版本、配置、用例及板端日志。根据实际安装包代码确认升级动作，早期提测说明中的强制重装分支会清理主部署目录和备份 license。见 [v1.29.12 提测说明](docs/releases/CHANGELOG_v1.29.12.md)。

## 按任务查资料

| 任务 | 入口 |
| --- | --- |
| 修改状态转移或重试 | 从 `dial_task()` 目标状态追踪所有进入和退出路径，核对策略、`is_func_called`、计数器、计时基准、快照和异步回调。结合 [源码分析索引](docs/analysis/README.md) 定位历史上下文 |
| 修改 AT、MCM 诊断或 SIM 注册 | 对照 `src/at/`、`src/nw/`、`src/sim/` 的锁和返回值，检查超时、解析失败及跨通道采样。现场分层诊断见 [EG25 调试经验交接](docs/operations/HANDOVER_DEBUG_EXPERIENCE_EG25.md) |
| 修改 APN 或运营商选择 | 对照实际设备 APN 配置、`src/apn/apn.c` 和 `list_oper`、`select_oper`、`reg_timeout_handler`。检查 APN 对象、两个 deque 的元素归属和释放，以及手动选网后退出该模式的路径 |
| 修改状态字段或日志 | 同步核对 `dial_status_update()`、`dial_status_write()`、枚举名映射、诊断脚本和下游日志消费者。旧格式兼容和复现见 [Artery 日志核验](docs/analysis/diallog-artery/README.md) |
| 真机联调、部署及交付 | 先确认设备实际使用的部署包、`/usr/dial/dial`、对应 APN、RBMaster 及守护脚本。`RBMaster` 和 `check_network.sh` 属于部署环境，固件 `Makefile` 只构建 `dial`。按设备版本取用 [在机验证清单](docs/operations/在机验证清单.md)、[v1.29.12 提测说明](docs/releases/CHANGELOG_v1.29.12.md) 和 [交付流程](docs/reference/硬件交付管理流程（试行版）.zip) |
| 查具体历史故障或方案 | [马来西亚注册与重连案例](docs/incidents/马来西亚设备注册与重连问题分析_2026-07-16.md)、[源码分析索引](docs/analysis/README.md)、[AI 编程 Skills 学习实验室](docs/ai-skills-learning-lab/README.md)。学习实验室的 `transition_reason` 是设计练习，基线状态文件字段以 `src/status/status.c` 为准 |
