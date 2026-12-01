# 02 — 物理 SIM 状态机与 DataCall

源码基线见 [总览](00_总览.md)。`dial_mng_t` 保存 AT fd、SIM/NW 句柄或上下文、APN、当前状态、呼叫门控和策略计时。状态枚举在 `src/dial/dial.h`，快照名称与其数值映射见 [字段索引](11_状态与配置字段索引.md)。

## 函数与生命周期

| 函数 | 实现 |
| --- | --- |
| `pending_stop_reset_locked()` / `pending_stop_set()` / `pending_stop_clear()` / `pending_stop_take()`，`src/dial/dial.c:29–79` | 维护进程内一条 Stop 归因。Stop 前写入原因、profile、IP family 和单调时刻。匹配回调单次消费，下一次 Stop 覆盖，Stop 失败和下一次 Start 清除。处理断开回调时按 `tv_sec` 差值判断，超过 30 才过期。 |
| `diff()`，`src/dial/dial.c:87` | 计算 timespec 差，纳秒为负时向秒位借位。 |
| `dial_mng_new()`，`src/dial/dial.c:103` | 两次 calloc 建立 manager 与 SIM 上下文，初始化 AT、运营商队列和门控，读取策略，处理 Roamlink 探测/备份/降级，并写初始类型。见 [05](05_roamlink.md)。 |
| `dial_init()`，`src/dial/dial.c:333` | 通过 nw 层初始化或复用 NW client。 |
| `dial_data_call_state_callback()`，`src/dial/dial.c:342` | CONNECTED 输出地址、网关和 DNS 并写状态 1。其余状态写 0，根据待配对 Stop 标注 `APP_STOP` 或 `SDK_URC`。工作线程仍通过 Info 查询决定实际状态转移。 |
| `dail_start_data_call()`，`src/dial/dial.c:387` | `is_func_called=true` 时执行 Init 和 IPv4 Start，`AUTO_REDIAL` 令 `reconnect=true`。Init 失败尝试清理当前 dial 创建的 RBMaster，忽略清理结果并 exit(0)，由外部监督进程决定是否拉起。Start 成功清门控，失败保留门控。 |
| `dail_stop_data_call()`，`src/dial/dial.c:438` | 先登记原因，再请求同一 IPv4 profile 停止。SDK 失败清登记，返回值供调用方区分提交结果。 |
| `parse_oper_info_str()` / `parse_oper_list_info()`，`src/dial/dial.c:460`、`:519` | 将 COPS 候选括号组拆成字段。只将 status=1 且数字码起于引号的条目入队，保留引号，去首尾空格。分配/入队失败跳过单条。 |
| `get_tz_after_connected()` / `ipv4_data_call_info_init()`，`src/dial/dial.c:622`、`:645` | 前者持 AT 锁读取 QLTS 并保存时区。后者更新 SDK IPv4 信息，并据地址查接口名和重置 RX 基线。 |
| `dial_status_update()`，`src/dial/dial.c:675` | 合成状态快照和断网统计，见 [06](06_status_log_tz.md)。 |
| `dial_task()`，`src/dial/dial.c:889` | 取单调时钟、轮询 license、刷新状态文件，记录进入状态并 dispatch。常态轮尾 sleep(1)，具体状态另有等待。 |

SDK 事件只有可供应用配对的 profile 和 IP family，没有被当前实现使用的 Stop 请求序号。先后两笔同 profile、同 family 的 Stop 会覆盖同一槽位。随后匹配的回调可被标记为后一笔原因，单凭 `APP_STOP` 无法还原 SDK 内的实际请求对应关系。主机用例复核了覆盖、边界、清除和单次消费，见 [07](07_build_validation.md)。

## 从初始化到有效呼叫

| 状态 | 条件与下一步 |
| --- | --- |
| `none`，`src/dial/dial.c:1019` | license 等待和 SIM 初始策略进入 `init`。Roamlink 策略且探测就绪时拉起进程并进入 `roamlink_starting`。不可用的 Roamlink 策略被入口防守降为 FORCE_SIM。 |
| `init` / `sim_init`，`:1076`、`:1088` | NW 成功即标记 `sim_initialized`，然后初始化 SIM client。SIM 成功启动检查计时。 |
| `sim_check`，`:1101` | SIM1 3GPP READY 则进 `sim_op`，超出 3600 秒时进 `stop_cfun`。 |
| `sim_op`，`:1119` | ICCID 成功才继续。IMSI 失败只告警。开启注册计时。 |
| `reg_check` / `cereg_check`，`:1137`、`:1166` | MCM PS 数据注册有效且 FULL 后查 CEREG 1/5。两级共享上面的 300 秒预算，失败分支用严格 `>300` 触发超时。 |
| `precondition_check`，`:1189` | SDK precondition 成功设置 profile 为 -1，进入 APN 准备。 |
| `pre_start_call`，`:1201` | 构建或复用 APN 对象，写 profile 1。下次循环调用 Set Default Profile 并转 Start，该调用返回值未参与分支。 |
| `start_call`，`:1239` | Start 成功进入 `wait_for_connect` 并设置等待起点。Start 失败留在该状态。 |
| `wait_for_connect`，`:1246` | Info 返回已连通后尝试处理时区、IP/网卡并写 SIM 类型。IP、网关和 DNS 全零的兜底代码处于注释内。随后采样 COPS 和状态，等待 license 时延迟调用 RBMaster 启动函数。严格 `>60` 秒仍未连接则 Stop 并打开门控，按 APN 标志进入 `list_oper` 或发送 `AT+COPS=0` 后回注册。 |
| `net_connected`，`:1395` | 用 DataCall Info、RX 及 TCP 保护物理 SIM 连接，见下表。 |
| `stop_call`，`src/dial/dial.h` | 枚举与名称表保留此值，运行 switch 落入 default。 |

## 稳态恢复

| 触发 | 当下行为 |
| --- | --- |
| DataCall Info 非连接或查询失败，`src/dial/dial.c:1396` | 写离线、清 TCP 计数、开门控，回 `reg_check`。 |
| TCP 首次或第二次失败，`:1471` | 加计数，刷新 dial timer，继续原呼叫。 |
| 第三次 TCP 失败且 license pending，`:1494` | 写离线、清计数并回注册。该分支未执行 Stop 或开门控。 |
| 第三次 TCP 失败且策略 1/2，`:1508` | Stop，释放 APN，启动 RBMaster、标记 Roamlink 与备用计时，然后进入 `roamlink_starting`。 |
| 第三次 TCP 失败且走 FORCE_SIM 分支，`:1540` | Stop 原呼叫，开门控，回注册。 |
| 单独 RX 超时，`:1559` | 写离线、清计数，回注册。该分支未执行 Stop 或开门控。 |
| 策略 1 进入备用 SIM 路径后已满 300 秒且本轮 TCP 通过，`:1445` | 主动结束 SIM 呼叫，尝试回 Roamlink。时间包含备用 SIM 的注册和拨号过程。 |

在单调时钟成功、按正常状态进入稳态的前提下，Start 设置的 `dial_timer` 不早于构造或回切前设置的 `tcp_test_timer`。稳态 RX 增长或 DataCall 失联会把 `dial_timer` 向前刷新，每次 TCP 探测又会把两只钟设为同一轮时刻。因而在两只钟遵循上述不变量时，若 RX 判据的经过时间已 `>60`，TCP 的 `>=60` 已先满足，探测会刷新时钟，或者本轮 Info 已失联并刷新 `dial_timer`。回归通过人为反转两只时钟的先后顺序构造单独 RX 超时，证据只到该分支被执行后的行为。

license 等待期间第三次 TCP 失败不打开门控。如果后续注册与配置过程一路成功并重新进入 `start_call`，此时两次 SDK 调用都被门控跳过。总预算到期且 `rbmaster_started` 已置位时另有 Stop 和打开门控的路径，注册超时的 CFUN 恢复也会打开门控。当前测试不能推出设备会无限期停留。见 [验证记录](07_build_validation.md)。

## 注册超时、选网与 CFUN

- `reg_timeout_handler`（`src/dial/dial.c:2147`）在策略 1/2 且 Roamlink 可用、无 license 等待时切 Roamlink。其余先发送 `AT+COPS=0`，然后开启重拨门控，进入 `stop_cfun`。
- `list_oper`（`:1570`）只在候选队列为空时发送 `AT+COPS=?`，传入 180 秒的单次等待参数。命令失败最多尝试两次，空列表或重试耗尽回注册。长事务持有 AT 锁。调用方在 `:1593–1595` 忽略解析布尔值。若前一元组已入队，后一元组不完整导致解析返回 false，已入队候选仍能进入选网。
- `select_oper`（`:1667`）取队首并发送 `AT+COPS=1,2,<PLMN>`，单次等待参数为 30 秒。成功移除候选后进 `stop_cfun`。两次失败移除该候选，有剩余回 `list_oper`，耗尽进 `start_cfun`。若已进入该状态但没有候选，则记录空队列并直接进 `stop_cfun`（`:1730–1738`）。
- `stop_cfun` / `start_cfun`（`:1739`、`:1762`）分别发送 CFUN=0/1，命令等待参数为 15 秒。成功时持锁额外等待约 5 秒，再推进到下一阶段。失败两次重置注册起点并回注册。
- 普通五字段 COPS 元组的末尾 AcT 前无后续逗号，解析返回 4 时 AcT 未赋值。调用方只依据状态和号码字段入队。选网成功是命令层证据，注册还要重新通过 MCM 和 CEREG。
