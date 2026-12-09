# 13 — test_utils/test_utils.c + test_utils.h

> 历史基线：`open_dial v1.28.5`（`01f4e3e`）。详见[总览](00_总览.md)。

## 一、文件职责概述

Quectel SDK 示例的测试和交互辅助库（源码版权标记为 2018，创建记录为 2019-05-08、tyler.kuang）。`_public.h:27` 引入 `test_utils.h`。基线中的拨号程序启动路径仍使用 `Ql_SendAT()`，其余辅助函数用于未接入的示例或监测函数，或无调用方。

| 函数 | `dial` 是否可达 | 基线调用关系 |
|---|---|---|
| `t_get_int` | 否 | `nw/nw.c:421,812,835,859,883,907,931,1331,1481` 的示例菜单，菜单未接入拨号入口 |
| `t_get_hex` | 否 | `item_ql_nw_set_pref_nwmode_roaming()`（nw/nw.c:411），菜单未接入拨号入口 |
| `ql_data_call_state_str` | 否 | `nw_get_status()`（nw/nw.c:1620-1636）；该函数无调用方 |
| `diff` | 否 | `flow_monitor_task()`（data_call/data_call.c:244-277）；该监测功能未接入主循环 |
| `Ql_SendAT` | 启动时有条件调用 | `main.c:322` 调用 `restart_cfun()`，限频通过后在 `main.c:109,111` 下发命令 |
| `t_get_char` / `t_get_string` / `t_get_int_list` / `t_get_float_list` / `get_error_msg` | 否 | 仅定义和头文件声明 |
| `run_cmd` | 随 `Ql_SendAT` 调用 | `test_utils.c:419`；有外部链接，头文件未声明，基线无跨源文件调用 |

## 二、逐函数分析

### stdin 读取族（sample 交互辅助）
统一约定返回值：`0 成功 / 1 读到空回车 / -1 非法输入`（.h:49-121）。
- `int t_get_int(int*)`（c:37-70）对一行调用十进制 `strtol`，要求停止位置是 `\n`，未检查 `errno` 和 `int` 范围。
- `int t_get_hex(uint32_t*)`（c:82-115）改用十六进制 `strtol`，经有符号 `int dat` 再赋给 `uint32_t`，未检查范围。目标 ARM32 ABI 的 `long` 为 32 位，部分合法的 `uint32_t` 正值超出 `strtol` 的范围。
- `int t_get_char(int*)`（c:127-157）要求恰好 1 字节后接 `\n`。
- `int t_get_string(char*,int)`（c:169-198）移除读到的 `\n`，再用 `strncpy(str_buf, buf, str_len-1)` 复制。源串长度达到复制上限时，调用方须确保末尾另有终止符。
- `int t_get_int_list(int*,int*)`（c:211-262）用 `strtok_r` 把逗号、句点、冒号及指定空白字符作为分隔符，用 `strtol` 解析。`int t_get_float_list(float*,int*)`（c:275-326）保留小数点，用 `strtof` 解析。`dat_len` 入参是容量，完整解析后更新为写入数。处理额外合法元素时若已达容量，两者都提前返回 0，保留传入的 `dat_len`。

### `struct timespec diff(struct timespec start, struct timespec end)`（c:328-342）
- 计算 `end - start`，纳秒之差为负时借 1 秒并加 1e9 ns。`flow_monitor_task()` 用其计算自上次记录收包起的单调时钟间隔（data_call/data_call.c:244-273）。

### `const char *ql_data_call_state_str(int state)`（c:344-373）
- 将 data call 状态转换为 `NONE`、`CREATE`、`IDLE`、`CONNECTING`、`PARTIAL_V4_CONNECTED`、`PARTIAL_V6_CONNECTED`、`CONNECTED`、`DISCONNECTED`、`ERROR`、`DELETE`，其余返回 `"UNKNOW"`（c:372 的原拼写）。`nw_get_status()` 将其输出到 stdout。

### `const char* get_error_msg(int errcode)`（c:377-400）
- QL 错误码 → 字符串（-1001…-1023 部分），default 返回 `"Unknown status u can lookup in ql_type.h"`。**当前无调用者**（其它模块打真实数字码）。

### `int run_cmd(char *cmd, ...)`（c:404-415）
- `vsnprintf` 格式化到 256 字节缓冲区，未检查截断。随后固定向 stdout 打印 `EXEC:`，并把 `system(buf)` 的返回值原样传回调用方（c:404-415）。

### `int Ql_SendAT(char *atCmd)`（c:417-420）
- 通过 `run_cmd("serial_atcmd %s", atCmd)` 调用外部 `serial_atcmd`。启动时 `exit_count >= 20` 会请求 `restart_cfun()`，通过 10 次上限和至少 600 秒间隔的检查后，以 `AT+CFUN=0`、等待 5 秒、`AT+CFUN=1` 的顺序发送。两处调用都丢弃返回值（main.c:28-31,93-117,314-323）。

## 三、关键点 / 潜在问题
1. 保留启动所需的 `Ql_SendAT()` 与 `run_cmd()`。删除 `diff` 需同时处理 `flow_monitor_task()`；删除 `t_get_int`、`t_get_hex`、`ql_data_call_state_str` 需同时处理各自的 `nw.c` 调用方，因为 Makefile 仍编译并链接这些源码（Makefile:25,35）。
2. `Ql_SendAT()` 用于启动 CFUN 路径。运行期 L2 在 `dial.c:821,824` 直接用 `system()` 发 CFUN 命令，`at/at.c` 则通过 `serial_atcmd` 查询并解析响应。
