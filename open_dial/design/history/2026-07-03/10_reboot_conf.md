# 10 — reboot_conf/dial_reboot_conf.c + .h

> 历史基线：`open_dial v1.28.5`（`01f4e3e`）。详见[总览](00_总览.md)。

## 一、文件职责概述

此模块保留了早期超时整机重启方案。在基线中，`main.c:290-295` 只在启动时读配置（必要时尝试初始化落盘）、检查 SIM、查询 CSQ、把 `ql_netd_status` 写为 0，并打印配置。这段代码位于单实例检查、`SIGCHLD` 注册和 SD 日志初始化之前。`handle_dial_up_down()` 的调用已注释（main.c:292），运行期分级恢复由 `dial.c` 负责，L3 以 `exit(1)` 结束拨号进程（dial.c:843-862）。

## 二、配置与结构（dial_reboot_conf.h）
| 宏/字段 | 值/类型 | 含义 |
|---|---|---|
| `CONFIG_FILE` | `/usrdata/dial_config.txt` | 持久化配置文件（.h:5） |
| `REBOOT_FILE` | `/tmp/system_is_rebooting` | 重启标志文件（.h:6） |
| `THRESHOLD_TIME` | 1200（20 分钟） | 断网重启阈值（.h:7，**当前无生效路径**） |
| `Config.uptime` | int | 开机时间（.h:11） |
| `Config.restart_flag` | int | 0 未重启 / 1 已重启（.h:12） |
| `Config.first_disconnect` | int | 首次断网标记（.h:13，读配置时恒置 0） |
| `Config.signal_strength` | int | 信号强度（.h:14） |
| `Config.sim_status` | int | `sim_init` 或 `sim_get_iccid` 的返回码（.h:15 的注释称 0 好 / 1 坏） |
| `Config.ql_netd_status` | int | .h:16 约定 0 运行 / 1 未运行。`main.c:294` 直接置 0，未查询进程状态 |
| `g_config` | 全局 Config | 全局配置实例（.c:10，extern .h:20） |

## 三、逐函数分析

### `read_config()`（.c:13-30，启动调用见 main.c:290）
- 以读模式打开 `CONFIG_FILE`。凡 `fopen` 失败（包括文件不存在），均设置 `uptime=get_uptime()`、`restart_flag=0`、`first_disconnect=0`，再调用 `write_config()`（.c:14-24）。
- 打开成功时用 `fscanf("%d,%d", &uptime, &restart_flag)` 读取，随后把 `first_disconnect` 置 0。扫描结果未检查（.c:26-29）。

### `write_config()`（.c:33-41）
- 以 `"w"` 打开写 `"%d,%d\n"`（只写 `uptime` 和 `restart_flag`）。打开失败直接 `exit(1)`。`fprintf` 与 `fclose` 的返回值未检查（.c:33-41）。

### `get_uptime()`（.c:59-72）
- 读 `/proc/uptime` 的第一个浮点秒数并截去小数部分。`fopen` 失败时 `exit(1)`（.c:60-64），扫描失败未处理，局部变量 `uptime` 可能未初始化（.c:66-71）。44-56 行保留了注释掉的整数版本。

### `get_signal_csq()`（.c:75-98，启动调用见 main.c:293）
- `popen("serial_atcmd at+csq", "r")`，找到首个包含 `+CSQ:` 的行即按以 `+CSQ:` 开头的格式读取第一个整数。打开失败、没有匹配行或该行解析失败时返回初值 -1，忽略 `pclose` 返回值（.c:75-98）。

### `is_connection_down()`（.c:102-105）
- 执行 `ping -c 10 8.8.8.8 > /dev/null 2>&1`，把 `system` 的非 0 返回值视为断开。基线无调用者，启动和运行期的探测均调用 `misc.c:599` 的 `test_can_ping_google()`（main.c:375,381；dial.c:616）。

### `check_sim_status()`（.c:108-122，启动调用见 main.c:291）
- `sim_init()` 失败时用 `ALOGE` 报错并 `sleep(2)`，成功则调用 `sim_get_iccid(iccid)`。把最后执行的 SIM 操作的返回码存入 `g_config.sim_status`（.c:108-122，sim/sim.c:25-39,113-143）。该函数在 `main` 启动路径中调用一次，`dial_loop()` 随后还会再次初始化 SIM 并读 ICCID（dial.c:327-334）。

### `handle_dial_up_down()`（.c:156-177，已停用）
- `check_pre_conditions()` 通过且 `restart_flag==0` 时比较 `当前 uptime - 持久化 uptime`，严格大于 `THRESHOLD_TIME` 才把标记置 1、写配置并调用 `perform_reboot()`。比较基准是配置内的开机秒数，函数体未调用 `is_connection_down()`。
- **main.c:292 已注释此调用 → 整条断网重启链路不生效。**

### `check_pre_conditions()`（.c:125-133）
- 重新调用 `get_signal_csq()` 后仅在 `signal_strength>20 && sim_status>=0 && ql_netd_status==0` 时返回 1。其唯一调用方为停用的 `handle_dial_up_down()`。

### `perform_reboot()`（.c:136-153，已停用）
- 打开 `REBOOT_FILE` 失败时 `perror` 并返回。打开成功则写入 `1\n`，等待 10 秒并执行 `system("reboot")`。其唯一调用方是已停用的 `handle_dial_up_down()`。

### `print_config()`（.c:181-189）
- 用 `printf` 输出 `g_config` 的全部字段（main.c:295）。

## 四、关键点 / 潜在问题
1. **重启机制整体停用**：`handle_dial_up_down`/`perform_reboot`/`check_pre_conditions`/`is_connection_down`/`THRESHOLD_TIME` 均无生效调用路径（main.c:292 注释），属遗留代码。恢复策略已由 dial.c 的 L1/L2/L3 接管。
2. 即使整机重启链路已停用，启动时的配置初始化仍可因 `/proc/uptime` 或配置文件无法打开而以 `exit(1)` 退出。两个 `fscanf` 都未检查转换次数（.c:27,67）。
3. `sim_status` 记录 SIM 封装层的成功码 `QL_ERR_OK`（0）或失败码 -1。`ql_netd_status` 在启动时恒为 0，只表示代码写入的占位值。
4. 本模块的配置和命令诊断通过 `printf`、`perror` 或 `ALOGE` 输出，相关 SIM 封装还调用 `dial_log`。这些启动调用发生在 `log_init()` 之前（main.c:290-295,340）。
