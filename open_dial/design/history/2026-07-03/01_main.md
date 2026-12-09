# 01 — main.c + _public.h

> 历史基线：`open_dial v1.28.5`（`01f4e3e`）。详见[总览](00_总览.md)。

## 一、文件职责概述

- **`main.c`**：程序入口。负责：网卡等待、启动期配置读取、SIM 状态读取、单实例检查、SIGCHLD/SIGINT 信号安装、CFUN 限频重置、版本号写文件、日志系统初始化、CP dump 捕获安装，最后进入 `dial_loop()` 运行期主循环（`main.c:264-405`）。
- **`_public.h`**：全局公共头，集中 `#include` 标准库、Quectel SDK 头（`ql_type.h/ql_data_call.h/ql_sim.h/ql_nw.h`）、各业务模块头，以及日志宏 `log.h`，并定义三个公网 APN 相关宏。

## 二、关键宏、全局变量

### _public.h
| 宏 | 值 | 含义 |
|---|---|---|
| `LOG_TAG` | `"DIAL"` | 日志标签（`_public.h:30`） |
| `LOG_NDEBUG` | `1` | 关闭 debug 日志（`_public.h:31`） |
| `DATA_CALL_APN_PUBLIC` | `6` | 公网 APN profile 索引（`_public.h:35`）。`set_apn()` 与 `dial_loop()` 都使用此索引（`apn/apn.c:338,362`、`dial.c:293,369`） |
| `DATA_CALL_ID_PUBLIC` | `1` | 公网 data call ID 常量，用于初始化旧全局 `g_callid`（`_public.h:36`、`data_call/data_call.c:5`）。`dial_loop()` 用局部 ID 4（`dial.c:273`） |
| `APN_NAME_PUBLIC` | `"apnpublic"` | 历史公网 APN 名宏（`_public.h:37`）。`set_apn()` 未匹配时写空 APN（`apn/apn.c:348-362`） |

### main.c
| 宏/变量 | 值 | 含义 |
|---|---|---|
| `MAIN_VERSION` | `1` | 主版本（`main.c:22`） |
| `SUB_VERSION` | `28` | 子版本（`main.c:23`） |
| `PATCH_VERSION` | `5` | 补丁版本（`main.c:24`）。版本宏与基线提交 `01f4e3e` 一致 |
| `exit_count` | `static int 0` | 退出计数缓存（`main.c:26`） |
| `MAX_CALLS` | `10` | CFUN 尝试次数上限（`main.c:28`） |
| `MIN_INTERVAL` | `600` | CFUN 最小调用间隔（秒）（`main.c:29`） |
| `CFUN_FILE` | `/tmp/cfun_count.txt` | 保存尝试次数（`main.c:30`） |
| `TIME_FILE` | `/tmp/cfun_last_call.txt` | 保存上次尝试开始时的系统运行秒数（`main.c:31,101,115`） |

## 三、逐函数分析

### `double get_system_uptime()` （`main.c:34-45`）
- 打开 `/proc/uptime`，`fscanf("%lf")` 读第一个字段（系统运行秒数），`fclose` 后返回。打开失败时 `perror` 并返回 0。若上次时间值正常且非负，此时 `current_time - last_call_time <= 0`，会被 600 秒间隔检查拒绝。
- `fscanf` 转换失败时可能返回未初始化的 `uptime`（`main.c:41-44`）。

### `double read_last_call_time()` （`main.c:49-59`）
- 读 `TIME_FILE`，打开失败时返回 0。`fscanf("%lf", &last_call)` 的返回值未检查，转换失败时可能返回未初始化的 `last_call`。

### `void write_last_call_time(double current_time)` （`main.c:62-68`）
- 以 `"%.0f"` 写入 `TIME_FILE`。打开失败静默返回。

### `int read_cfun_count()` / `void write_cfun_count(int count)` （`main.c:71-90`）
- 读/写 `CFUN_FILE` 中的整数尝试计数。读取时 `count` 初始化为 0，打开失败或未读到整数时返回 0。写文件打开失败时静默返回。

### `void restart_cfun()` （`main.c:93-117`）
- CFUN 限频重置逻辑：
  - `read_cfun_count() >= MAX_CALLS(10)` → 调用 `log_to_file` 后返回（`main.c:96-99`）。
  - `get_system_uptime() - read_last_call_time() < MIN_INTERVAL(600)` → 拒绝（`main.c:103-106`）。
  - 满足则 `Ql_SendAT("AT+CFUN=0")` → `sleep(5)` → `Ql_SendAT("AT+CFUN=1")`（`main.c:109-111`），随后尝试写回 `count+1` 和发送前取到的 `current_time`（`main.c:101,114-115`）。两条 AT 命令的返回值均未检查，计数反映的是尝试。
- `Ql_SendAT` 是本地 `serial_atcmd` 封装，经 `run_cmd()` 打印 `EXEC:` 后调用 `system()`（`test_utils/test_utils.c:405-420`）。`log_to_file` 在此版本为空实现，限频拒绝原因和末尾的重置消息无输出（`main.c:97,104,116`、`misc.c:350-353`）。
- 时间基准是本次系统启动后的运行秒数。时间文件打开失败时以 0 为基准，系统运行不足 600 秒时仍会拒绝首次尝试。若重启清理 `/tmp`，累计次数会归零。若文件保留，旧时间仍属于上一次启动，新启动初期的时间差可能为负。设备上 `/tmp` 的保留行为待实测。

### `#if 0` 段 `stop_cfun`/`start_cfun`（`main.c:119-158`）
- 已被 `#if 0` 禁用，不参与编译。

### `dial_mng_t *dial_mng_new(void)` （`main.c:160-170`）
- `calloc(1, sizeof(dial_mng_t))`，失败 `perror` 返回 NULL；否则 `dial_st=dial_stat_none`，`clock_gettime(CLOCK_MONOTONIC, &dial_timer)`，返回。

### `void sig_handler(int signum)` （`main.c:172-180`）
- 仅处理 `SIGINT`：置 `g_sigint_received = 1`（async-signal-safe），注释明确说明不能在此 `free()`。

### `void sigchld_handler(int sig)` （`main.c:183-186`）
- `while(waitpid(-1, NULL, WNOHANG) > 0)` 回收所有已退出子进程。

### `void write_version_log(...)` （`main.c:189-198`）
- 以 `"Version: %d.%02d.%d\r\n"` 写入指定文件（main 调用时传 `/tmp/dial_version`）。
- 文件打开失败时 `perror` 后返回，启动流程继续（`main.c:190-195,327-329`）。

### `static int is_interface_present(const char *ifname)` （`main.c:202-225`）
- `socket(AF_INET, SOCK_DGRAM, 0)`；`strncpy(ifr.ifr_name, ifname, IFNAMSIZ-1)`；`ioctl(sock, SIOCGIFINDEX, &ifr)>=0` 返回 1 否则 0；`close(sock)`。
- 用 `SIOCGIFINDEX` 检测网卡索引存在性。

### `int wait_for_interface(const char *ifname, int timeout_sec)` （`main.c:230-255`）
- 循环最多 `timeout_sec` 次，每次 `is_interface_present` 成功即返回 1；否则每 2 秒打印一次等待日志，`sleep(1)`，`elapsed++`。超时返回 0。

### `int check_pid_running(pid_t pid)` （`main.c:258-262`）
- **实际实现忽略 pid 参数**，返回 `check_process("dial") >= 2`（即系统里名为 dial 的进程数 ≥2 视为已在运行）。
- **潜在点**：依赖 `check_process` 的匹配方式（见 03_misc）；命令行传入的 `-1` 无意义（注释亦说明"任意填入"）。

### `int main(int argc, char *argv[])` （`main.c:264-405`）
主流程顺序：
1. `wait_for_interface("ecm0", 30)`：失败则 `sleep(2); return -1`（`main.c:277-286`）。
2. `read_config()` 读配置，`check_sim_status()` 调用 `sim_init()`，成功后查 ICCID，将返回结果放入 `g_config.sim_status`（`reboot_conf/dial_reboot_conf.c:108-122`）。随后读取 CSQ、将 `g_config.ql_netd_status` 置 0 并打印配置（`main.c:290-295`）。
3. 单实例：`check_pid_running(-1)` 为真 → 打印并 `exit(EXIT_FAILURE)`（`main.c:299-302`）。
4. 安装 SIGCHLD，`sa.sa_flags = SA_RESTART | SA_NOCLDSTOP`，`sigaction` 失败时 `exit(1)`（`main.c:305-312`）。
5. `exit_count = read_exit_count()`。若 `>=20`，先尝试将 0 写回，再调用限频的 `restart_cfun()`（`main.c:315-323`）。基线源码里只有这处计数写回，计数增加和外部保活逻辑未见于此提交的源码。
6. `ALOGI` 打印版本 + `write_version_log("/tmp/dial_version", …)`（`main.c:325-327`）。
7. `p_dial_mng = dial_mng_new()`，失败 return -1（`main.c:329-333`）。
8. `signal(SIGINT, sig_handler)`（`main.c:334`）。`SIGTERM` 被注释掉（`main.c:335`）。
9. `log_init()` 即时检查 `/media/sdcard` 挂载和可用空间（至少 500 MiB），检查未通过时仅输出控制台（`logger_sd.c:19-22,88-118,426-454`）。随后记录启动日志并调用 `setup_cp_dump_capture()`（`main.c:340-342`）。
10. `p_dial_mng->dial_st = dial_stat_none`（`main.c:344`）。
11. `#if 0` 段的 ql_rild 检查被禁用（`main.c:349-370`）。
12. **Keep-alive 预检**（`main.c:375-394`）：若 `test_can_ping_google(NULL)` 成功，调用 `update_network_status(1)` 后持续监视。成功则 `sleep(6)` 并清零 `retry_cnt`，失败则递增计数，前 10 次各 `sleep(1)`，连续第 11 次失败时跳出。注释中的「600 次/10 分钟」与实际阈值不符（`main.c:387`）。探测本身使用 `ping -c 1 -W 2`，耗时随失败类型而变化（`misc.c:605-611`）。该监视循环不读取 SIGINT 标志。
13. 预检失败或保活退出后，调用 `update_network_status(0)`（`main.c:398`）。
14. `dial_loop(on_network_connected, NULL)`（`main.c:401`）。源码保留调用后的 `log_close(); return 0`，基线 `dial_loop()` 的退出分支直接调用 `exit()`（`main.c:403-404`、`dial.c:436-445,473-486,843-862`）。

## 四、关键分支/阈值

| 位置 | 阈值/分支 |
|---|---|
| `main.c:277` | ecm0 网卡等待超时 30s，失败 return -1 |
| `main.c:316` | `exit_count >= 20` → 清零后尝试 CFUN 重置 |
| `main.c:96` | CFUN 记录的累计尝试次数 `>= 10` 时拒绝 |
| `main.c:103` | CFUN 调用间隔 `< 600s` 拒绝 |
| `main.c:387` | keep-alive 连续第 11 次 ping 失败时进入重拨流程 |

## 五、潜在问题 / 需实测确认

1. **版本基线**。`/tmp/dial_version` 写入成功时为 `Version: 1.28.5`。基线提交未跟踪 `CLAUDE.md`。
2. **CFUN 跨重启行为**。需实测 `/tmp` 是否保留计数与时间文件。即使文件保留，记录的时间仍是上次启动的运行秒数。
3. **`fscanf` 返回值未检查**。`get_system_uptime` 和 `read_last_call_time` 的转换失败路径可能使用未初始化的值。`read_cfun_count` 的默认值为 0，转换失败时会放宽累计次数限制。
4. **keep-alive 阈值和 SIGINT**。`main.c:387` 的注释与连续第 11 次失败退出的行为不符。保活期间收到 SIGINT 仅会置标志，须进入 `dial_loop()` 并到达其主循环后才走 SIGINT 清理分支。
5. `check_pid_running` 的 PID 形参未用，单实例判据依赖 `check_process("dial") >= 2`。设备上的 `pgrep -x` 识别行为见 [03_misc](03_misc.md)。
6. `restart_cfun` 发送开关射频的两条 AT 命令，未根据返回值判断操作是否成功，限频计数仍会尝试写回。
