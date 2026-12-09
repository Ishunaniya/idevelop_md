# 03 — misc.c + misc.h

> 历史基线：`open_dial v1.28.5`（`01f4e3e`）。详见[总览](00_总览.md)。

## 一、文件职责概述

`misc.c` 提供 AT 命令输出读取、SIM/网络注册状态检查、退出计数读写、Wi‑Fi 空闲判定、网络服务重启（ql_rild/ql_netd/ql_netcall）、进程计数、网络状态持久化、单调时钟和时间戳、温度、连通性 Ping 及目录清理。`misc.h` 声明供其它模块使用的接口，`read_status()` 和 `write_status()` 为本文件中有外部链接的辅助函数。

> 本文件使用 `g_callid`（`data_call/data_call.c:5`）、`NW_STATUS_PATH="/tmp/network_status"`（`nw/nw.h:10`）、`EXIT_COUNT_FILE="/tmp/exit_count.txt"`（`dial.h:13`）。

## 二、逐函数分析

### `char *executeATCommand(const char *cmd)`（`misc.c:9-45`）
- `popen(cmd,"r")` 读取标准输出，通过 `fgets` 和 `realloc` 拼接字符串。调用方负责 `free`。`popen` 或 `realloc` 失败时释放资源并返回 NULL。`pclose` 返回值被忽略，命令没有输出时返回空字符串。
- `malloc(1)` 返回值未判空即写 `*result='\0'`（`misc.c:12-13`），分配失败时会解引用空指针。

### `int extractSignalValue(const char *input)`（`misc.c:48-63`）
- 搜索 `+CSQ: ` 后用 `sscanf("%d")` 取信号值。找不到前缀时打印错误，找不到可解析整数时保留初始值 -1。

### `int checkSimCardStatus()`（`misc.c:72-114`）
- 先查 `AT+CREG?`。输出以子串匹配 `+CREG: 0,1` 或 `+CREG: 0,5` 才进入下一步，否则返回 2。
- 再查 `AT+CPIN?`。输出含 `READY` 子串时返回 0，否则返回 1。两步都使用 `strstr`，所以 `NOT READY` 也会命中 `READY`。
- 返回：0=SIM/网络均正常，1=SIM 不正常，2=网络注册不正常。

### `int checkCommandSuccess(const char *cmd)`（`misc.c:116-132`）/ `int isModuleOK()`（`misc.c:134-151`）
- 执行命令（isModuleOK 固定 `serial_atcmd at`），输出含 `OK` 返回 1，否则/失败返回 0。

### `int read_exit_count()` / `void write_exit_count(int count)`（`misc.c:154-181`）
- 读写 `EXIT_COUNT_FILE=/tmp/exit_count.txt` 的整数。读取目标初始化为 0，文件打开或整数转换失败时返回 0。写入只报告打开失败。基线内唯一写入来自 `main.c:315-322` 对 `>=20` 的计数清零，计数递增来源未见于源码。

### `int isIdleState()`（`misc.c:185-232`）
- 检查 `/sys/class/net/wlan0`，`access(F_OK)` 失败直接返回 1（idle）。
- 运行 `iw wlan0 info` 后解析 `type `。类型字符串含 `AP` 时，运行 `hostapd_cli -i wlan0 status` 并解析 `num_sta[0]=`，`>0` 时认定忙。其余类型走 `iw wlan0 link`，`runCommand` 返回成功且输出中无 `Not connected` 时认定忙。
- 调用点仅有 `restartNetworkServices()`（`misc.c:238`），该函数未接入启动或运行期流程。L3 直接退出进程（`dial.c:843-862`）。

### `void restartNetworkServices()`（`misc.c:236-285`）
- `isIdleState()==0` 时直接返回。空闲时先运行 `killall -9 ql_rild`。停止 `ql_netd` 的命令留在注释中（`misc.c:244-245`）。
- 对 `/usr/bin/ql_rild` 和 `/usr/bin/ql_netd` 分别双重 `fork`，孙进程执行 `execl`，原进程尝试 `waitpid` 回收中间进程。函数未检查子进程启动结果。

### `int runCommand(const char* command, char* output, int outputSize)`（`misc.c:290-321`）
- 清空缓冲区后用 `popen` 读命令输出，逐行追加。放不下整行时提示并停止。`popen` 失败或 `pclose` 返回 -1 时返回 -1，其余情况返回 0，包括子命令非零退出或输出截断。

### `int parseOutput(const char* output, const char* key, char* value, int valueSize)`（`misc.c:326-348`）
- `strstr(key)` 后跳空格，取到 `\n` 或串尾，`strncpy` 到 value（截断到 valueSize-1），末尾补 `\0`。找到返回 0，否则 -1。

### `void log_to_file(...)`（`misc.c:350-378`）
- `#if 1` 选中空函数体（`misc.c:350-353`）。写入 `/media/sdcard/call_fault.log` 的代码处在未编译的 `#else` 分支。
- `main.c:97,104,116` 的 CFUN 限频拒绝原因和重置消息不会输出。通过 `Ql_SendAT` 发送命令时仍有 `EXEC:` 输出（`test_utils/test_utils.c:405-420`）。

### `void readCallIdFromFile()` / `void writeCallIdToFile()`（`misc.c:382-412`）
- 读写 `/tmp/callid` 中的 `g_callid`。读取打开失败则将 `g_callid` 恢复为 `DATA_CALL_ID_PUBLIC(1)`，尝试创建文件。整数转换失败时沿用原值。
- 基线源码没有这两个函数的调用点。`dial_loop()` 使用自己的局部 `g_call_id=4`（`dial.c:273`）。

### ql_netcall 管理（`misc.c:416-455`）
- `start_ql_netcall`：`system("ql_netcall -p 1 -r 5 -d &")`。
- `is_ql_netcall_running`：`check_process("ql_netcall") >= 1`。
- `stop_ql_netcall`：`killall -9 ql_netcall`。
- `restart_ql_netcall`：停止、等待 1 秒后启动。首次立即检查，未检测到进程就尝试再启动，间隔 5 秒检查，检测到进程后返回。基线内这组函数只有组内调用。

### `int check_process(const char *process_name)`（`misc.c:457-482`）
- 参数校验：NULL/空/>64 → 返回 -1。
- 运行 `pgrep -x <name> | wc -l`，读取并打印计数。`popen` 失败返回 -1，读取不到整数时保留初值 0。`-x` 要求匹配整个字段，字段取决于目标设备的 `pgrep` 实现。
- 后续 v1.28.9 提交 `38cf19e` 记录了设备实测，目标 BusyBox 的 `pgrep -x dial` 匹配不到完整 `argv[0]` 为 `/usr/dial/dial` 的进程，导致基线这种单实例检查可能漏检。该后续提交改用 `pidof %s | wc -w`。

### `int restart_ql_netd()`（`misc.c:484-501`）
- `killall -9 ql_netd` → 等待 3 秒 → `fork`，子进程执行 `/usr/bin/ql_netd`。父进程只要 `fork` 成功便返回 0，`fork` 失败返回 -1。基线内未见调用点。

### 网络状态文件（`misc.c:505-553`）
- `read_status()` 读取 `NW_STATUS_PATH=/tmp/network_status` 的整数，打开失败或 `fscanf` 未读到一个整数时返回 -1（`misc.c:505-520`）。
- `write_status(int)` 以 `"w"` 打开并写入 `"%d\n"`，使用 LF 结尾。打开失败返回 -1，`fprintf` 和 `fclose` 的返回值未检查（`misc.c:523-533`）。
- `update_network_status(int new_status)` 先比较旧值，相同则直接返回 0。写入函数返回 0 时打 `[WARN] Status updated`，否则打错误并返回 -1（`misc.c:536-553`）。启动保活、应用层 Ping 成功通知、SDK PDP 状态回调均有调用点。SDK 回调可在 Ping 验证前写入 1（`main.c:378,398`、`dial.c:127`、`data_call/data_call.c:52-55,186-188,213-216`）。

### 时间/温度工具
- `now_ms()`（`misc.c:557-562`）：`CLOCK_MONOTONIC` → 毫秒。
- `get_timestamp(buf,size)`（`misc.c:564-570`）：`localtime` + `strftime "%Y-%m-%d %H:%M:%S"`。
- `clean_str`（static unused，`misc.c:573`）：去 `\n`/`\r`，未使用。
- `get_cpu_temp()`（`misc.c:585-592`）：读 `/sys/class/thermal/thermal_zone0/temp`，以整数 `raw/1000` 转换为 °C。打开失败、未读到整数或 `raw<0` 时返回 -1。`thermal_zone0` 对应的实际传感器需在设备上确认。

### `bool test_can_ping_google(const char *interface_name)`（`misc.c:599-644`）
- 构造 `ping -c 1 -W 2 8.8.8.8 2>/dev/null`（指定接口时加 `-I <if>`），popen 逐行读，含 `ttl=`/`TTL=` 即 `is_success=true` 并 break。
- **有意忽略 pclose 返回值**（注释说明为规避 SIGCHLD 干扰），只信读到的内容。
- 目标固定为 `8.8.8.8`，使用 ICMP 连通性探测。启动保活和拨号状态机均以 `NULL` 调用，由系统路由选择出口（`main.c:375,381`、`dial.c:616`）。

### 目录清理（`misc.c:648-699`）
- `dir_entry_t{name, mtime}` + `cmp_mtime_asc`（升序，最旧在前）。
- `cleanup_dir_keep_newest(dir, max_keep)` 先统计非隐藏目录项，数量 `<=max_keep` 时返回。第二遍按 `stat` 和 `S_ISREG` 收集文件名、`mtime`，包含指向普通文件的符号链接。超过上限时按时间升序尝试删除最旧的 `n-max_keep` 项。
- 单项日志仅在 `unlink` 成功后打印，汇总仍按计划数量记录 `kept` 和 `removed`（`misc.c:687-696`）。两次扫描之间新增的目录项也受首次分配容量限制（`misc.c:668-683`）。

## 三、关键分支/阈值

| 位置 | 内容 |
|---|---|
| `misc.c:80` | CREG 输出含 `+CREG: 0,1` 或 `+CREG: 0,5` 才继续检查 SIM |
| `misc.c:99` | CPIN 输出子串匹配 `READY` |
| `misc.c:193` | wlan0 不存在即视为 idle |
| `misc.c:465` | 基线以 `pgrep -x` 输出行数作为进程计数 |
| `misc.c:540` | 状态相同则跳过写文件 |
| `misc.c:627` | ping 成功判据 `ttl=`/`TTL=` |

## 四、潜在问题 / 需实测确认

1. **CFUN 日志**。`log_to_file()` 为空实现，启动期限频拒绝原因和重置消息无输出（`misc.c:350-353`、`main.c:97,104,116`）。
2. **未接入启动或拨号流程的辅助函数**。基线内未找到 `checkSimCardStatus`、`checkCommandSuccess`、`isModuleOK`、`restartNetworkServices`、`restart_ql_netd`、`restart_ql_netcall` 的调用点。`main.c:291` 调用的是 `reboot_conf/dial_reboot_conf.c:108-122` 中的 `check_sim_status()`。
3. **温度来源**。设备上 `thermal_zone0` 对应哪一个传感器，需结合 sysfs `type` 或平台资料核实。
4. **进程检测**。`check_process` 每次调用都将计数打印到标准输出（`misc.c:478`），实际启动路径在单实例判断时调用（`main.c:261`）。设备侧漏检见 v1.28.9 提交 `38cf19e`。
5. **转换失败处理**。`read_status()` 检查 `fscanf` 并返回 -1（`misc.c:513-516`）。`read_exit_count()` 和 `check_process()` 未检查转换结果，读不到整数时保留 0（`misc.c:162-165,473-476`）。`get_cpu_temp()` 保留 -1（`misc.c:588-591`）。
