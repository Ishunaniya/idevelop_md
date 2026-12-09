# 07 — data_call/data_call.c + data_call/data_call.h

> 历史基线：`open_dial v1.28.5`（`01f4e3e`）。详见[总览](00_总览.md)。

## 一、文件职责概述

`dial_loop()` 在 `dial.c:324` 注册 `data_call_status_ind_cb()`。回调根据 SDK 的 PDP 状态更新 `g_pdp_connected`、`g_if_name` 和状态文件，配置默认路由、IPv4 NAT 和 DNS，并在断线时清理路由、NAT 和临时 DNS 文件。实际连通性由 `dial_loop()` 的 Ping 检查判断（`dial.c:613-656`）。

## 二、全局变量、宏
| 名称 | 定义 | 含义 |
|---|---|---|
| `g_callid` | `DATA_CALL_ID_PUBLIC`（1，`data_call.c:5`、`_public.h:36`） | 只供未接入运行期的 `readCallIdFromFile()` / `writeCallIdToFile()` 使用（`misc.c:382-415`）。`dial_loop()` 使用局部变量 `g_call_id`，初值为 4（`dial.c:273`） |
| `g_if_name[32]` | `{0}`（`data_call.c:6`） | 当前 PDP 接口名，回调写入 |
| `g_pdp_connected` | `volatile int`，初值 0（`data_call.c:7`） | PDP 建立标志，`dial_loop()` 的启动期 Fast-Fail 用它选择等待 PDP 或等待 Ping 的计时窗口（`dial.c:465-488`） |
| `dial_status[]` | 10 个字符串（`data_call.c:8-9`） | call_status 码→字符串 |
| `DIAL_CALL_NAME` | `"auto_network"`（`data_call.h:8`） | 回调事件过滤依据，必须与 `dial.c:298,365` 创建连接时传入的同值字符串保持一致 |

## 三、逐函数分析

### `const char* get_dial_status_msg(int errcode)`（`data_call.c:11-28`）
- 0-9 返回 `dial_status[errcode]`，其余 "Unknown status"。

### `void data_call_status_ind_cb(int call_id, pre_call_status, ql_data_call_status_t *p_msg)`（`data_call.c:31-241`）
SDK 状态回调收到空 `p_msg` 或 `call_name` 与 `DIAL_CALL_NAME` 不一致时直接返回（`data_call.c:38-44`）。`call_id` 用于记录 `[EVENT] DataCall` 状态迁移。按代码注释，SDK 重拨后 `call_id` 可能变化，因此过滤依据是创建连接时的名字。

匹配事件进入以下三个状态分支，其余状态仅记录迁移日志。

**(1) CONNECTED**（`data_call.c:50-179`）

- 先置 `g_pdp_connected = 1`，用 `echo` 将 0 写入 `/tmp/dial_Status`，调用 `update_network_status(1)`，然后将 `p_msg->device` 复制到 `g_if_name`（`data_call.c:52-60`）。此时尚未配置路由、NAT 或 DNS。
- 按事件的网口尝试删除旧 IPv4 和 IPv6 默认路由，并循环删除该网口的 IPv4 MASQUERADE 规则，失败即结束，最多调用 10 次（`data_call.c:64-72`）。
- `has_addr` 为真时，记录 IPv4 地址等信息，通过 `ip route add default dev <device>` 添加 dev-only 路由，并添加 IPv4 MASQUERADE 规则（`data_call.c:74-97`）。按代码注释，ccinet0 是 NOARP 接口，这样可避免经网关添加路由时依赖链路路由的就绪时序。
- 向 `/tmp/resolv_v4.conf` 写入非空的主备 IPv4 DNS，行尾用 LF。`echo ""` 覆盖 `/etc/resolv.conf` 并留下开头的空行，随后按 IPv4、IPv6 顺序追加当时存在的两个临时文件（`data_call.c:99-126`）。
- `has_addr6` 为真时，通过 `ip -6 route add default dev <device>` 添加 IPv6 路由，写入 `/tmp/resolv_v6.conf`，按相同顺序重建 `/etc/resolv.conf`（`data_call.c:130-178`）。两个地址族均存在时会重建两次。IPv6 分支没有添加 NAT 规则。
- 两个地址族内原有的 `call_id == DATA_CALL_ID_PUBLIC` 条件已注释（`data_call.c:88,142`），配置分别由 `has_addr`、`has_addr6` 门控。

**(2) CONNECTED → IDLE**（`data_call.c:180-209`）。代码注释指出，`AT+CFUN=0/4` 关射频时 SDK 可能上报这条迁移。分支记录 `[EVENT] PDP Idle`，将 `g_pdp_connected` 清零，向 `/tmp/dial_Status` 写 1，调用 `update_network_status(0)`。`g_if_name` 非空时按该接口删双栈默认路由、循环删 IPv4 NAT 并清空接口名。最后尝试删除两个 DNS 临时文件，`/etc/resolv.conf` 保留上一次合并结果。

**(3) DISCONNECTED**（`data_call.c:210-240`）。记录 `[EVENT] PDP Disconnected`，执行同样的标志、状态文件、路由、NAT 和临时 DNS 清理。此分支接受任意前序状态。

### `dial_stat_enu flow_monitor_task(struct timespec* dial_timer)`（`data_call.c:244-277`）
- 用 `CLOCK_MONOTONIC` 取当前时间，读取当前接口 `rx_packets`。第一次读取成功时初始化 `dial_timer`，以后仅在包数增长时刷新。每次读取成功均保存包数作为下次基准。
- `diff()` 算出的时间差 `tv_sec > DIAL_TIMEOUT_SECONDS`（120，`dial.h:10`）时返回 `dial_stat_stop`，否则等待 4900 毫秒后返回 `dial_stat_net_connected`。此函数在基线中无调用者。

## 四、关键分支/阈值

| 位置 | 内容 |
|---|---|
| `data_call.c:42` | 事件过滤用 call_name==`"auto_network"` |
| `data_call.c:52/186/213` | g_pdp_connected 置位/清零点 |
| `data_call.c:71/202/232` | iptables MASQUERADE 循环删除上限 10 |
| `data_call.c:93/146` | 默认路由用 dev-only（NOARP 接口） |
| `data_call.c:109,114,159,164` | DNS 写入用 `\n`（LF） |
| `data_call.c:268` | 流量超时阈值 120s（flow_monitor_task，未启用） |

## 五、潜在问题 / 需实测确认

1. 回调依次用 `system()` 执行路由、NAT、状态文件和 DNS 操作，命令次数受地址族、临时文件和 NAT 清理次数影响。除 NAT 循环用退出状态结束外，多数命令的返回值被忽略。目标 SDK 的回调调度、命令执行耗时和系统网络配置结果需实测。
2. 两个地址族的 DNS 临时文件打开失败会提前返回（`data_call.c:100-104,150-154`），路由和状态可能已改写，且代码没有回滚。IPv4 分支提前返回也会跳过 IPv6 分支，代码未保证后续 SDK 会补发事件。
3. 基线的 `/tmp/dial_Status` 由 PDP 回调写入，0 表示 CONNECTED，1 表示离线。`/tmp/network_status` 的 1 表示在线，0 表示离线。回调通过 `misc.c:523-553` 更新后者，启动检查和成功联网通知也使用该函数。自 `a013acb`（`v1.28.6`）起，启动分支也写入 `/tmp/dial_Status`，此后仅看到 0 无法据此判断 PDP 回调是否发生。参见[版本对照](00_总览.md#八排障时先确认版本)。
4. CONNECTED 预清理不删除 DNS 临时文件。如果前一次退出未触发断线清理，重建 `/etc/resolv.conf` 时可能合入上一次连接留下的另一地址族记录（`data_call.c:61-72,118-126,168-175`）。
5. IDLE 与 DISCONNECTED 分支有重复的路由、NAT 和临时 DNS 清理（`data_call.c:190-208,220-239`）。
