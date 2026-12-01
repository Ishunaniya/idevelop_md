# 04 — SIM 与 APN

源码基线见 [总览](00_总览.md)。拨号先由 MCM 识别 SIM1，再用 ICCID 前缀匹配 APN，最终设置模组侧 IPv4 profile 1。

## SIM

| 函数 | 实现 |
| --- | --- |
| `sim_card_state_text()` / `sim_app_state_text()`，`src/sim/sim.c:60`、`:78` | 把 SDK 的卡状态和 3GPP 应用状态译成日志文字。卡状态包括 absent/present 和读卡错误，应用状态包括检测、初始化、PIN/PUK、个性化限制及 READY。 |
| `sim_status_log_due()`，`:99` | 记录最近的返回码、卡状态、应用状态和单调时刻。状态元组有变化时立即允许日志，重复状态限频至 60 秒。 |
| `sim_card_ready()`，`:123` | 先检查 SIM handle 标志，再委托 NW 层在 MCM 锁内取卡状态。仅查询成功且 SIM1 的 3GPP 应用为 READY 时通过。卡状态与 SDK 原码用于诊断。 |
| `sim_strerr()`，`:297` | 在已知错误码数组边界内取字符串，其余返回未知错误码描述。 |
| `sim_op_handler()`，`:306` | 分派 ICCID、IMSI、DEINIT，写 `sim_mng_t` 中的两个缓冲并打印结果。ICCID 与 IMSI 分支均有 break。 |
| `sim_deinit()` / `sim_process()`，`:346`、`:364` | 提供旧的重试包装。当前工作线程通过 `sim_op()` 和 `sim_op_handler()` 分步执行。 |
| `sim_op()`，`:399` | SDK 客户端初始化和释放，ICCID/IMSI 读取使用 SIM1，IMSI 指定 3GPP 应用。两个 GET 分支直接清零调用方缓冲区再调用 SDK，调用方须提供有效的 32 字节缓冲区。函数内无空指针检查。 |

SIM READY 仅完成应用检查。后面的 MCM PS 注册、CEREG、APN 设置、DataCall 与 TCP 仍是不同阶段。IMSI 失败不阻止已成功读取 ICCID 的拨号流程。

## APN

| 函数 | 实现 |
| --- | --- |
| `apn_scan_from_json()`，`src/apn/apn.c:106` | 整文件读入并解析 `apn` 数组。按顺序匹配第一个非空 ICCID 前缀。复制凭据字段，`supplier` 用于日志，`oper` 字符串各自分配并入 APN 对象的 deque。 |
| `apn_get_apn_obj()`，`:371` | 固定读 `/usr/dial/apn.json`。无有效匹配对象时构造空 APN 默认对象，默认 `is_oper_select=false`。 |
| `apn_scan_idx()` / `apn_set()`，`:266`、`:237` | 前者立即返回 `apn_set(1, obj)`，后面历史查表逻辑不可达。后者组装 SDK APN 参数，固定 PDP IPv4，`QL_APN_Set()` 返回 -1 时失败，否则返回 profile 1。 |
| `apn_add()` / `delete_apn_profile()`，`:61`、`:80` | 保留新增与删除 profile 的 SDK 辅助逻辑。当前 `apn_scan_idx()` 走直接设置路径。 |
| `apn_obj_free()`，`:354` | 用 `cc_deque_destroy_cb(..., free)` 释放运营商字符串和队列，再释放 APN 对象并清空调用方指针。 |

`apn` 条目缺少布尔 `is_oper_select` 时，匹配项默认允许选网。未匹配的空对象默认关闭。该标志仅决定 `wait_for_connect` 超时后的分流。实际手动选网用的是 `dial_mng_t.deque_oper`，由 `AT+COPS=?` 填充。APN 配置中的 `deque_apn_oper` 随对象管理，两者各自拥有元素。

| 跟踪样例 | 条目数 | ICCID 前缀长度 | 显式关闭选网 |
| --- | ---: | ---: | ---: |
| `apn/apn for BEM/apn.json` | 5 | 6 | 1 |
| `apn/apn for simboss/apn.json` | 17 | 5 | 0 |
| `apn/apn normal/apn.json` | 6 | 6 | 1 |

现场由交付包选用实际的 `/usr/dial/apn.json`。多个前缀重叠时先匹配数组中更靠前的条目。当前解析有若干分配和字符串类型检查缺口，日志还直接输出了标识及 APN 凭据字段，证据见 [工单](08_核对与工单.md)。
