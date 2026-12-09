# 02 — dial.c + dial.h

> 历史基线：`open_dial v1.28.5`（`01f4e3e`）。详见[总览](00_总览.md)。

## 一、文件职责概述

`dial.c` 是**运行期核心**。`dial_loop()` 驱动 `ST_STATUS → ST_SIM → ST_SIGNAL → ST_PING`，达到恢复条件时进入 `ST_RECOVERY`，处理 L1/L2/L3、Fast-Retry 和连接通知。SIM 状态和 data call 服务异常回调在 `dial.c`，SDK data call 状态回调在 [data_call 模块](07_data_call.md)。`dial.h` 定义状态枚举 `dial_stat_enu`、恢复档位 `RecoveryLevel`、运行期结构 `dial_mng_t`，并声明共享全局。

> 文件头注释仍写 `@file main_apn.c` / Quectel sample（`dial.c:1-21`），是历史遗留，与实际内容无关。

## 二、关键数据结构、全局变量、宏

### dial.h
| 名称 | 值/定义 | 含义 |
|---|---|---|
| `DIAL_TIMEOUT_SECONDS` | 120 | 声明存在，dial.c 未使用（`dial.h:10`） |
| `DILA_IFNAME_TIMEOUT_CNT` | 10 | 同上（`dial.h:11`） |
| `EXIT_COUNT_FILE` | `/tmp/exit_count.txt` | 退出计数文件（`dial.h:13`） |
| `DODIAL_TIMEOUT_SECONDS` | 60 | 声明存在，未在 dial.c 使用（`dial.h:15`） |
| `dial_stat_enu` | none/call_init/apn_init/call_create/call_start/stop/stop_cfun/start_cfun/wait_for_connect/net_connected | 旧状态枚举，基线中 `dial_st` 仅在 `main.c:167,344` 设为 `dial_stat_none`。运行期用 `dial.c:36,398` 的 `enum Stage`（`dial.h:17-29`） |
| `RecoveryLevel` | NONE=0/L1=1/L2=2/L3=3 | 分级恢复档（`dial.h:32-37`） |
| `dial_mng_t` | `{dial_st, level, dial_timer}` | 大部分字段已注释掉（`dial.h:39-50`） |

### dial.c 全局/静态
| 名称 | 初值 | 含义 |
|---|---|---|
| `p_dial_mng` | NULL | 运行期状态指针，main 分配（`dial.c:54`） |
| `g_sigint_received` | 0 | `volatile sig_atomic_t`，SIGINT 处理器置位，运行期主循环读取（`dial.c:55,436`、`main.c:172-180`） |
| `g_dev_name[32]` | `"ccinet0"` | **声明存在但 dial_loop 内未使用**（`dial.c:59`） |
| `enable_policy_recovery` | 1 | 应用层策略总开关（`dial.c:65`） |
| `g_last_reg_stat` | -1 | 心跳缓存的 REG 状态（`dial.c:68`） |
| `g_sim_app_ready` | -1 | SIM READY: -1未初始化/0非READY/1READY（`dial.c:72`） |
| `g_sim_app_state` | 0 | SIM app_state 整数（`dial.c:73`） |
| `g_sdk_service_error` | 0 | CP 服务崩溃标志（`dial.c:75`） |
| `PING_FAIL_THRESHOLD` | 3 | 连续 3 次 Ping 失败才进入故障诊断和恢复判断。若 SIM 检测已启动故障计时，沿用原时间（`dial.c:78,586,662-671`） |
| `RETRY_COUNT_FILE` | `/tmp/dial_retry_count` | Fast-Retry 计数文件（`dial.c:131`） |
| `MAX_FAST_RETRY_TIMES` | 3 | 计数为 1、2、3 的启动启用 Fast-Fail，计数已达 3 时下一次启动进入驻留模式（`dial.c:132,139-168,276-284`） |
| `FAST_FAIL_TIMEOUT_MS` | 10000 | 主循环首次观察到当前 PDP 已连接后的 Ping 窗口（`dial.c:133,466-478`） |
| `PDP_WAIT_TIMEOUT_MS` | 60000 | 从进入 `dial_loop()` 开始计时，主循环检测到 PDP 未连接且超过此时间便快速退出（`dial.c:134,276-278,479-486`） |

`enum Stage { ST_STATUS=0, ST_SIM, ST_SIGNAL, ST_PING, ST_RECOVERY }`（`dial.c:36`）。

## 三、逐函数分析

### 回调

- **`sim_card_status_cb(slot, p_info)`**（`dial.c:97-107`）：`p_info==NULL` → 置 `UNKNOWN`/ready=0；否则读 `p_info->app_3gpp.app_state`，READY 置 ready=1。注释强调不得在此调 SDK API。
- **`data_call_service_error_cb(int error)`**（`dial.c:109-118`）：忽略 `error`，仅设置 `g_sdk_service_error=1`。源码注释称对应 SDK 发现 CP 侧 IPC 断开的 `QL_ERR_ABORTED`。上述两个回调由 SDK 内部线程触发，只更新 `volatile` 标志。
- **`on_network_connected(void *user_data)`**（`dial.c:121-128`）：打印接口名并调用 `update_network_status(1)`。`main()` 传入此应用回调，`dial_loop()` 在 Ping 成功且尚未通知时同步调用。

### Fast-Retry 计数
- **`check_and_update_retry_count()`**（`dial.c:139-169`）：读 `/tmp/dial_retry_count`，打开失败或转换失败时以 0 起算，`>=3` 时返回 -1。其余情况递增计数并尝试写回（`fflush`、`fsync`、`fclose`），仍返回新计数，写回结果未校验。
- **`clear_retry_count()`**（`dial.c:173-179`）：每次 Ping 成功时调用。若文件存在，尝试 `unlink` 后输出已清除日志，未校验删除结果。

### 诊断辅助（popen 抓 AT/dmesg）
- **`log_sim_disconnect_diag()`**（`dial.c:182-194`）：`popen` 发送 `AT+QSIMSTAT?`、`AT+CEREG?`，分别取首行 `+` 开头的输出。`dmesg` 按 `sim|uicc|usim` 忽略大小写查找，取最后一条。输出 `[DIAG-SIM]` 和 `[DIAG-DMESG]`，无可用输出时分别显示 `TIMEOUT` 或 `(none)`。
- **`log_sim_recovery_diag()`**（`dial.c:197-207`）：同样采集 `AT+QSIMSTAT?` 和 `dmesg`，输出 `[DIAG-SIM-REC]` 和 `[DIAG-DMESG-REC]`。即使 SIM 已恢复，AT 没有可用输出时也显示 `TIMEOUT`。
- **`log_recovery_snapshot()`**（`dial.c:210-221`）：`get_ceer_safe`（最近错误）+ `get_cgact_safe`（PDP 态），非空则打 `[RECOVERY]`。
- **`print_init_info()`**（`dial.c:224-266`）：依次 `get_imei_safe/get_cgmr_safe/get_csub_safe/get_zcgmr_safe/get_acgmr_safe/get_imsi_at_safe/get_nw_mode_pref_safe`，打 IMEI/FW/SUB/AP_FW/CP_FW/IMSI/NW mode。Operator/CFUN/PDP cfg 三段被注释掉。

### `void dial_loop(void (*on_connected)(void *user), void *user_data)`（`dial.c:269-876`）
函数在 `while (1)` 中运行。源码中的 SIGINT 清理、Fast-Fail 和 L3 结束路径均直接调用 `exit()`。

#### 初始化段（`dial.c:271-394`）
1. Fast-Retry：`check_and_update_retry_count()`→`current_launch_count`；`is_fast_fail_mode = (count != -1)`；`start_loop_ts = now_ms()`（`dial.c:276-284`）。
2. 拨号参数为 `apn_id=DATA_CALL_APN_PUBLIC(6)`、`ip_ver=QL_NET_IP_VER_V4`、`reconnect_interval=25` 秒、`call_name="auto_network"`（`dial.c:293-298`）。`set_apn()` 同样使用 profile 6，未匹配时传空 APN，模组实际选择需在设备上核对（`apn/apn.c:338,348-362`）。`dial.c:288` 的「默认 apnpublic」和 `dial.c:297` 的「设为 20 秒」均为旧注释。
3. `ql_data_call_init()` 最多调用 200 次。仅 `ret==-1001` 时递减剩余次数并 `usleep(100ms)`，每 20 次输出进度。其它返回值结束重试。最终结果只用于记录 OK 或失败日志，失败时也继续初始化（`dial.c:303-322`）。
4. 注册 `data_call_status_ind_cb` 与 `data_call_service_error_cb`，未检查注册返回值（`dial.c:324-325`）。
5. `sim_init()`：失败仅 `sleep(2)` 退避（`dial.c:327-332`）。
6. 调用 `sim_get_iccid(iccid)`，未检查返回值。日志使用缓冲区内容，为空则打 `(empty)`（`dial.c:333-335`）。
7. 注册 `sim_card_status_cb`，未检查注册返回值（`dial.c:338`）。
8. 主动查一次 `ql_sim_get_card_info(QL_SIM_SLOT_1, &card_info)`，成功时写 `g_sim_app_state/g_sim_app_ready` 并记录初始态。失败只告警。`ST_SIM` 在 `g_sim_app_ready` 仍为 -1 时才回落到 `AT+CPIN?`（`dial.c:341-351,564-571`）。
9. `print_init_info()`（`dial.c:353`）。
10. `set_apn(iccid)`：OK/失败打日志（`dial.c:355-362`）。
11. `ql_data_call_create(4, "auto_network", 0)`，未检查返回值。局部 `g_call_id` 固定为 4（`dial.c:273,365`）。
12. `ql_data_call_param_alloc()` 后设置 profile、IP 版本、重连模式 `NORMAL` 和重连间隔（数组 `{25, 0}`，传入长度 1），再调用 `ql_data_call_config(4, p_cfg)` 并释放参数。仅记录设置重连模式和应用配置的成功或失败。分配失败时告警，仍会进入 `start`（`dial.c:367-388`）。
13. `ql_data_call_start(4)`，返回非 0 时记失败日志，继续进入主循环（`dial.c:390-398`）。

#### 状态机变量（`dial.c:398-432`）
- 间隔常量：`PING_INTERVAL_MS=1500`、`SIM_INTERVAL_MS=800`、`SIG_INTERVAL_MS=800`、`HEARTBEAT_INTERVAL_MS=30000`（`dial.c:401-404`）。
- `ST_SIM`、`ST_SIGNAL`、`ST_PING` 共用 `next_ts`，分别为**下一阶段**设置 800、800、1500 ms 的最早执行时间。无阻塞或恢复动作时，相邻两次探测的名义间隔约为 3.1 秒，另计循环开销（`dial.c:555-558,607-616,778-779,874`）。
- 故障阈值为 `LEVEL1_TIMEOUT=5min`、`LEVEL2_TIMEOUT=10min`、`LEVEL3_TIMEOUT=35min`（`dial.c:408-410`）。
- 故障起点、L1/L2 冷却、PDP 窗口及两类心跳使用独立时间戳。恢复档位、Ping 失败次数、连接通知、历史连通、故障快照和 SIM 异常为单独状态（`dial.c:412-432`）。

#### 主循环 `while(1)`（`dial.c:434-875`）

**(0) SIGINT 处理**（`dial.c:436-445`）：`teardown_cp_dump_capture()` → 若 `p_dial_mng` 非空则释放并清空 → `log_close()` → `exit(0)`。

**(1) SDK 服务崩溃**（`dial.c:450-456`）：置位则清零并打 `[FATAL]` 日志。**注意：`log_close(); exit(1);` 两行被注释掉**（`dial.c:454-455`）——即当前**检测到 CP 服务崩溃只打日志，不主动退出**（与注释描述的"主动退出交 keepalive 重拉"行为不符，是当前实际行为的偏差，见潜在问题）。

**(2) Fast-Fail 检测**（`dial.c:466-489`）。仅当 `is_fast_fail_mode && !has_notified_connect` 时生效，检查位置在本轮的心跳和 Ping 之前。

- `g_pdp_connected` 为真时，首次观察到该标志便记录 `pdp_ready_ts`。`tnow - pdp_ready_ts > 10s` 时关闭日志并 `exit(1)`。
- `g_pdp_connected` 为假时，清零 `pdp_ready_ts`。`tnow - start_loop_ts > 60s` 时关闭日志并 `exit(1)`。`start_loop_ts` 从 `dial_loop()` 进入时起算，包含初始化耗时，PDP 再断开时也沿用该起点。

**(A) 30s 心跳**（`dial.c:494-520`）：始终通过 `AT+CPIN?` 查询一份 SIM 状态，并附上 SDK 缓存的 SIM 状态（或 `CB_UNINIT`）。查询 CSQ、CEREG（写 `g_last_reg_stat`）和温度，连同断网时长打 `[HEARTBEAT]`。`reg_stat==3` 时另打 `[WARNING] Registration Denied`。

**(A2) 5min 扩展心跳**（`dial.c:527-545`）：仅 `has_notified_connect` 为真时执行。首次连接或故障恢复后将下次触发时间置零。在进入本段时更新下一次时间，查询 CESQ、CREG、CGPADDR，`build_ext_line()` 生成非空内容后打印 `[HEARTBEAT]`。单纯 Ping 失败并不清除通知标志，SIM 异常或 L1/L2 才会清除它（`dial.c:582,630,652-655,658-777,869`）。

**(B) 业务状态机 switch**（`dial.c:550-872`）：
- `ST_STATUS`：直接转 ST_SIM（`dial.c:551-553`）。
- `ST_SIM`（`dial.c:555-605`）：通过共享 `next_ts` 节流。优先使用 SDK 的初始查询或回调状态。`g_sim_app_ready<0` 时，每次进入该阶段调用 `get_cpin_status_str()`，精确比较 `READY`。
  - `!sim_ready` 时，若 `has_notified_connect` 为真，则记录 SIM 异常、调用 `log_sim_disconnect_diag()`，并设置 `has_notified_connect=0`、`ping_fail_count=0`、`sim_error_active=1`（`dial.c:574-585`）。只要 `start_fail_ts==0` 就设为 `tnow`（`dial.c:586`）。
  - `sim_ready && sim_error_active` 时，记录 `[INFO] SIM recovered` 并调用 `log_sim_recovery_diag()`，随后清零 `sim_error_active`。日志时长取自共享的 `start_fail_ts`（`dial.c:587-600`）。从 v1.28.3（`716a35d`）起，SIM 恢复后统一由后续 Ping 阶段判断 L1/L2/L3。
  - 转 ST_SIGNAL。
- `ST_SIGNAL`（`dial.c:607-611`）：节流 `SIG_INTERVAL_MS` 后转 ST_PING。**本阶段实际不做任何信号读取动作**（仅节流+转移）。
- `ST_PING`（`dial.c:613-779`）：检查 `next_ts`，设置 1500 ms 后最早可进入的下一阶段，通过默认路由 Ping `8.8.8.8`（`misc.c:605-612`）。
  - **成功**（`dial.c:617-657`）：清 `ping_fail_count`。若 `start_fail_ts!=0`，记录断网时长，时长 `<5min` 时标为 L0 恢复，并提前下一次扩展心跳。曾连接过才调用 `diag_snapshot("recovery")`。清 `start_fail_ts`、`diag_snap_done`、`gated_notice_done`、`last_l1_ts`、`recovery_level`，保留 `last_l2_ts`。尝试删除重试计数文件并退出 Fast-Fail，设置 `has_connected_once=1` 解锁分级恢复。若尚未通知，调用非空 `on_connected`，随后将 `has_notified_connect` 设为 1 并提前扩展心跳。
  - **失败**（`dial.c:658-777`）：`ping_fail_count++`，`< 3` 则转 ST_STATUS 跳过（`dial.c:663-667`）。达阈值：
    - `start_fail_ts==0` 时置 `tnow` 并打 SDK 自动重连期开始日志（`dial.c:670-678`）。
    - `!diag_snap_done` 时置 1，抓 6 项 AT（CESQ/CREG/CGPADDR/QTEMP/CEER/CGACT），输出非空的 `[DIAG]` 行。曾连接过才调用 `diag_snapshot("fault")` 采集文件快照（`dial.c:685-708`）。因此即使 SIM 已先启动故障计时，仍会在达到 Ping 失败阈值时进行一次诊断。
    - `fail_duration = tnow - start_fail_ts`，`tnow` 在本轮阻塞查询及 Ping 之前采样（`dial.c:458,616,710`）。

#### 分级判断（`dial.c:719-762`）—— **核心恢复逻辑**
门控条件为 `enable_policy_recovery==1 && has_connected_once`（`dial.c:719`）。`has_connected_once` 从首次 Ping 成功起持续为 1。注册状态取自基本心跳缓存（`dial.c:494-508,650`）。
- **L3**：`fail_duration > 35min` → RECOVERY_L3（`dial.c:723-725`）。
- **L2**：`fail_duration > 10min` 或 `(g_last_reg_stat==0 && fail_duration > 5min)`（`dial.c:732-733`）。冷却为 `REG==0` 时 90s，其余 5min。`tnow-last_l2_ts > cooldown` 才选中 L2（`dial.c:734-739`）。进入此分支却仍在冷却期时，本轮跳过恢复。
- **L1**：在 L3、L2 条件均未命中时，要求 `fail_duration > 5min && g_last_reg_stat != 0`，且 `tnow-last_l1_ts > 60s`（`dial.c:746-749`）。`REG=0` 跳过 L1。`dial.c:744-745` 提到的 SIM 强制 L1 已由 `716a35d` 移除。
- **门控日志**（`dial.c:755-762`）：策略开启但进程内从未 Ping 通，且断网超过 10 分钟时，每个故障周期最多记录一次 `[INFO] never-connected … gated`。
- 触发任一级 → 打 `[ALARM]`，转 ST_RECOVERY（`dial.c:771-776`）；否则转 ST_STATUS。

#### ST_RECOVERY（`dial.c:782-871`）
`log_recovery_snapshot()` 后按 recovery_level：
- **L1**（`dial.c:789-813`）：`ql_data_call_stop(4)` → `sleep(2)` → `ql_data_call_start(4)`。start 失败：`last_l1_ts=tnow` 后 break（不更新 last_l2_ts）。成功：`last_l1_ts=tnow`，`sleep(3)`。
- **L2**（`dial.c:815-841`）：`last_l2_ts=tnow`、`last_l1_ts=tnow`；`system("serial_atcmd at+cfun=0")` → `sleep(3)` → `system("serial_atcmd at+cfun=1")` → `sleep(10)` → `ql_data_call_start(4)`。ret==0 打 OK，ret==-1013 打"already connected"，其它打 failed。
  - L2 直接用 `system()` 运行 `serial_atcmd`，不检查命令结果。`main.c:109-111` 则通过 `Ql_SendAT` 封装调用 `serial_atcmd`（`test_utils/test_utils.c:405-420`），等待时间和限频逻辑各自独立。
- **L3**（`dial.c:843-862`）：打 `[RECOVERY L3] FATAL` → `sync()` → `log_close()` → `exit(1)`。旧的 `CFUN=1,1` 指令保留在注释中。源码注释称进程退出后由外部 `start_prog` 重拉，其实现不在基线源码内。
- L1/L2 结束后将 `has_notified_connect` 清零，转 `ST_STATUS`，待 Ping 成功后可重新通知（`dial.c:867-871`）。

**循环尾**：`usleep(50ms)`（`dial.c:874`）。

## 四、关键分支/阈值定位表

| 位置 | 内容 |
|---|---|
| `dial.c:466-489` | Fast-Fail：观察到 PDP 已连后 `>10s` 未确认 Ping 成功，或从入口起 `>60s` 且 PDP 当前未连 → `exit(1)` |
| `dial.c:663` | ping 抖动过滤阈值 3 |
| `dial.c:719` | 分级恢复门控 `enable_policy_recovery && has_connected_once` |
| `dial.c:723/732/746` | L3>35min / L2>10min(或REG0>5min) / L1>5min(REG≠0) |
| `dial.c:734-736` | L2 冷却 REG0=90s / 正常=5min |
| `dial.c:747` | L1 节流 60s |
| `dial.c:755-762` | 门控关闭自证日志阈值 >10min |
| `dial.c:861` | L3 exit(1) |

## 五、潜在问题 / 需实测确认

1. **Call ID 与 APN profile**。`create/config/start/stop` 都使用局部 `g_call_id=4`（`dial.c:273,365,382,391,793,798,832`）。`DATA_CALL_ID_PUBLIC=1` 初始化的是旧全局 `g_callid`（`_public.h:36`、`data_call/data_call.c:5`）。SDK 状态回调按 `call_name` 过滤（`data_call/data_call.c:38-44`），APN profile 独立绑定 6。SDK 对 ID 4 的设备侧约束待确认。
2. **CP 服务崩溃处理**。主循环清除标志并打印 `[FATAL] ... Exiting ...`，此分支的 `log_close()/exit(1)` 在注释里（`dial.c:450-456`）。SDK 进程行为和外部保活响应仍需现场验证。
3. **旧注释**。SDK 重连参数实传 25 秒（`dial.c:297,377-378`），未命中 APN 规则时配置空串（`apn/apn.c:348-362`），SIM 恢复统一由 Ping 周期判断（`dial.c:595-599`）。
4. **`ST_SIGNAL` 阶段空转**：只节流转移，未做任何信号采集（信号读取在心跳里做）（`dial.c:607-611`）。
5. **旧枚举 `dial_stat_enu` 与 `enum Stage` 并存**：状态机实际只用 `enum Stage`，`p_dial_mng->dial_st` 仅在 main 赋值 none，运行期不参与逻辑。
6. **`g_dev_name`（`dial.c:59`）声明后 dial_loop 未使用**。
7. **从未连接时的驻留**。Fast-Fail 次数耗尽后，从未 Ping 通的进程仍被 `has_connected_once` 门控挡住 L1/L2/L3，应用继续记录心跳并等待 SDK 重连。运行期首次成功后门控永久打开，随后的断网可触发分级恢复（`dial.c:276-284,643-650,715-762`）。
8. **阻塞与信号处理**。L2 有 3 秒和 10 秒两段显式等待，另有恢复诊断、外部 AT 命令和 SDK 调用，实际耗时需实测。主循环在下一次迭代入口才读取 SIGINT 标志（`dial.c:436,786,815-841,874`）。
