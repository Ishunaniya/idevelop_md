# 08 — sim/sim.c + sim/sim.h

> 历史基线：`open_dial v1.28.5`（`01f4e3e`）。详见[总览](00_总览.md)。

## 一、文件职责概述

SIM 封装覆盖 SDK 初始化、注销、读取 IMSI/ICCID 和应用状态字符串转换。文件头仍标注示例名 `m_sim.c`。`sim_init()` 和 `sim_get_iccid()` 在 `main()` 的启动检查及进入 `dial_loop()` 后的初始化中使用，`sim_app_state_str()` 用于拨号日志。SIM 状态回调和初态查询由 `dial.c` 编排。

## 二、关键数据结构、宏（sim.h）
| 名称 | 值 | 含义 |
|---|---|---|
| `SIM_OP_INIT/DEINIT/GET_IMSI/GET_ICCID` | 0/1/2/3 | 操作码（sim.h:71-74，**未在 sim.c 使用**） |
| `SIM_BUF_SIZE` | 32 | sim_mng_t 缓冲（sim.h:75） |
| `SIM_INIT_ERROR` | -1 | `sim.h:77` 的错误码宏，`sim_init()` 直接返回字面量 -1。`sim.h:78-83` 有禁用的重复定义 |
| `sim_op_stat_enu` | get_iccid/get_imsi/get_deinit/suc | 状态枚举（sim.h:84-90，未使用） |
| `sim_mng_t` | `{sim_op_st, rsv[3], sim_iccid[32], sim_imsi[32]}` | 未使用 |
| `DIAL_STAT_NONE/DIAL_STAT_SIM_CARD_CHECK` | 0x00/0x01 | 未使用（`sim.h:101-102`） |

`sim.h:107-109` 声明 `sim_op()`、`sim_process()`、`sim_op_handler()`。基线源码中没有定义或调用点。

## 三、逐函数分析

### `int sim_init(void)`（`sim.c:25-40`）
- `ql_sim_init()` 成功时记录 `[SIM] sim_init OK` 并返回 `QL_ERR_OK`。失败时记录原始 SDK 返回码并返回 -1。

### `int sim_deinit(void)`（`sim.c:42-57`）
- `ql_sim_deinit()` 成功时记录日志并返回 0，失败时记录原始 SDK 返回码并返回 -1。基线源码的启动、恢复和进程退出路径均未调用。

### `int sim_get_imsi(char* imsi)`（`sim.c:59-111`）
- 示例输入写死为 `input = 1` 选择 `QL_SIM_SLOT_1`，随后写死为 `input = 0` 选择 `QL_SIM_APP_TYPE_UNKNOWN`，其它选择分支不可达。
- `ql_sim_get_imsi(slot, app_type, imsi, QL_SIM_IMSI_LENGTH + 1)` 成功时返回 0，失败时记录真实 SDK 返回码并返回 -1。基线源码中无调用点。初始化日志的 IMSI 来自 `get_imsi_at_safe()` 发出的 `AT+CIMI`（`dial.c:245-247`）。

### `int sim_get_iccid(char* iccid)`（`sim.c:113-144`）—— **运行期使用**
- 示例输入固定选 `QL_SIM_SLOT_1`。`ql_sim_get_iccid(slot, iccid, QL_SIM_ICCID_LENGTH + 1)` 成功时返回 `QL_ERR_OK`，失败时记录原始 SDK 返回码并返回 -1。调用方提供至少 `QL_SIM_ICCID_LENGTH + 1` 字节的缓冲区。
- 启动检查使用返回码判断 SIM 读卡状态。拨号初始化将输出缓冲区作为 `set_apn()` 的匹配键。

### `const char *sim_app_state_str(QL_SIM_APP_STATE_E s)`（`sim.c:150-166`）—— **运行期使用**
- 将 SDK 枚举映射为 `UNKNOWN`、`DETECTED`、`PIN1_REQ`、`PUK1_REQ`、`INIT`、`PERSO_CK`、`PERSO_PUK`、`PERSO_BLOCKED`、`PIN1_BLOCKED`、`ILLEGAL` 或 `READY`。未知枚举返回 `UNKNOWN`。拨号初始化、心跳和 `ST_SIM` 用它生成日志状态字符串（`dial.c:347,503,566`）。

## 四、调用顺序和状态来源

1. `main()` 先执行 `check_sim_status()`（`main.c:290-293`）。该函数先调用 `sim_init()`，成功时再读 ICCID，将最终返回码存入 `g_config.sim_status`。初始化失败时等待 2 秒（`reboot_conf/dial_reboot_conf.c:108-122`）。
2. 进入 `dial_loop()` 后再次调用 `sim_init()`，失败时等待 2 秒，随后仍调用 `sim_get_iccid()`。读卡返回值被忽略，输出缓冲区会交给 `set_apn()`（`dial.c:327-355`）。如果启动时先进入现网 keep-alive 监视，则第二次调用发生在监视退出、开始拨号时（`main.c:374-401`）。
3. `dial_loop()` 注册 `sim_card_status_cb()`，随后执行一次 `ql_sim_get_card_info(QL_SIM_SLOT_1, ...)`。查询成功时从 `app_3gpp.app_state` 初始化缓存和就绪标志（`dial.c:337-351`）。回调只更新这两个标志，收到空 `p_info` 时写 `UNKNOWN` 和未就绪（`dial.c:95-107`）。
4. `ST_SIM` 优先用缓存。只有就绪标志仍为初始值 -1 时才同步查询 `AT+CPIN?`，仅字符串 `READY` 判为就绪（`dial.c:555-572`）。30 秒基本心跳每次都查询 `AT+CPIN?`，并列记录 `SIM_AT` 与缓存中的 `SIM_CB`（`dial.c:494-515`）。

## 五、潜在问题 / 需实测确认

1. `ql_sim_set_card_status_cb()` 的返回值未检查。如果回调注册失败但初态查询成功，`ST_SIM` 仍使用已初始化的缓存。回调注册与初态查询的实际时序，以及设备上 SIM 插拔能否及时更新缓存，需要实测（`dial.c:337-351,559-571`）。
2. 两个 SDK 读卡封装都将卡槽固定为 `QL_SIM_SLOT_1`。状态回调忽略 `slot` 参数（`sim.c:63-79,117-132`、`dial.c:97-106`）。
