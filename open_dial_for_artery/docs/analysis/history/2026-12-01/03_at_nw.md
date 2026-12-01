# 03 — AT、MCM 与网络观测

源码基线见 [总览](00_总览.md)。拨号前的注册判据、已建立呼叫的 SDK 状态、AT 诊断、接口计数和 TCP 可达性来自独立接口，各自的失败值和时间边界如下。

## AT 传输函数

| 函数 | 实现 |
| --- | --- |
| `at_init()`，`src/at/at.c:269` | 以 `O_RDWR`、`O_NONBLOCK`、`O_NOCTTY` 打开 `/dev/smd8`，缓存成功得到的 fd。尝试 ATE0、AT、ATI，各传入 1000 ms，初始化返回 fd。 |
| `Ql_SendAT()`，`:129` | 控制命令。补 CRLF、清读一次后做一次 write。每轮 select 重设超时，从单个接收块匹配终止词并复制这一块。0 表示匹配成功，1 表示超时或显式错误，-1 表示 fd/select 失败。 |
| `at_query_wait()`，`:10` | 用单调时钟扣除已用时间，重新计算读/写的 select 预算，EINTR 后继续按剩余时间算。 |
| `at_query_result()`，`:43` | 识别完整且以 CR/LF 终止的独立 OK、ERROR、CME/CMS 错误行，忽略正文里的同名子串。 |
| `Ql_SendATQuery()`，`:64` | 要求有效非阻塞 fd 和接收缓冲。处理短写、分段响应和重试。发送、接收共用同一个 deadline，已收内容始终补 NUL，缓冲耗尽或 I/O 错误返回 -1。0 为 OK，1 为超时或错误终止行。 |

AT 函数自身不加互斥锁。控制路径在外层持 `g_at_port_mutex`。短诊断在 `nw_at_query_short()` 中 trylock，忙时直接跳过。控制状态的 CEREG 通过 `nw_at_lock_for_cereg()` 每约 10 ms 尝试一次，锁等待最多约 1 秒，拿到锁后的事务另有 1 秒预算。长 COPS 的参数约束每一轮等待。AT 分块、写入和文件落盘情况可影响实际观测时间。

使用固定版本的 `at.o` 在 PTY 上复核了两种实现。短查询在终止行拆为两次接收时仍成功，并忽略正文中的 `ERROR` 字样。老控制路径对同样字样按子串判失败，单独拆分终止行也会超时。测试参数和实测结果见 [07](07_build_validation.md)。

## NW client 与 MCM 采样

| 函数 | 输入、结果与边界 |
| --- | --- |
| `nw_client_init()`，`src/nw/nw.c:99` | 用 `g_nw_mcm_mutex` 初始化并发布共用 NW handle，后续复用。 |
| `nw_mcm_get_sim_card_status()`，`:127` | 在同一锁下读取 SIM1 卡状态。与 `sim_op()` 中 IMSI/ICCID 操作分别核对。 |
| `nw_reg_status_check()`，`:141` | 拨号线程阻塞持锁查询。仅 API 成功且 PS 数据注册字段有效、状态为 FULL 时通过。 |
| `nw_mcm_query_short()`，`:69` | 诊断 trylock，依赖已发布的 handle，调用 `mcm_client_execute_command_sync_ex()` 并传 1000 ms。 |
| `nw_get_lte_signal_str()`，`:557` | 校验传输、MCM result/error 和 LTE 有效标志，成功后输出 RSRP/RSRQ/SNR/RSSI。失败保留 N/A。 |
| `nw_get_data_reg_summary_str()` / `nw_radio_tech_text()`，`:584`、`:508` | 输出有效 PS 注册中的 SRV、RAT 和 DENY。已知 RAT 映射为名称，其余保留原始编码。 |
| `nw_get_operator_str()`，`:623` | 在堆上分配 operator response，校验有效位并强制字符串终止。优先短运营商名，附 MCC+MNC，完成即释放。该函数输出观察文本，PLMN 状态文件通过独立入口写。 |

## AT 查询与解析

| 函数 | 输出口径 |
| --- | --- |
| `nw_at_query_short()` / `nw_at_lock_for_cereg()`，`src/nw/nw.c:181`、`:198` | 会话封装，负责锁策略和调用 1 秒短查询。普通查询失败清空输出。 |
| `nw_at_cereg_status()`，`:290` | 遍历 `+CEREG:` 行，要求 `<n>,<stat>` 且 n=0–5、stat=0–13，检查第二个整数后的终止或逗号。跳过格式不合的行，可提供定长原始行文本。 |
| `nw_at_get_cereg_status()` / `nw_at_get_cereg_stat()`，`:340`、`:345` | 前者为诊断，返回状态或 -1。后者为控制，限时取锁且只接受 stat 1 或 5。 |
| `nw_at_query_text()`，`:674` | 去掉空行、OK/ERROR 和 AT 回显，按空格拼接剩余文本。 |
| `nw_cops_snapshot()` / `nw_cops_mode_parse()` / `nw_cops_mode_text()`，`:270`、`:226`、`:250` | 读取 COPS，提取冒号后的首个数字，映射 0–4 到 auto/manual/dereg/set-fmt/manual/auto。输出同时保留原始正文。 |
| `nw_at_get_servingcell_with_signal()` / `nw_at_get_servingcell()`，`:487`、`:502` | 单次 AT+QENG 查询可同时产出小区摘要和信号摘要。兼容包装只取小区摘要。 |
| `nw_parse_servingcell()` / `nw_parse_servingcell_line()`，`:468`、`:395` | 选择首个可解析的 LTE servingcell 行。过滤 MCC/MNC、cellID、PCI、TAC 的空值和占位值，建立小区摘要。 |
| `nw_qeng_trim()` / `nw_qeng_integer()`，`:355`、`:372` | 去空白和成对引号。整数要求完整转换、无溢出且落在调用方范围，失败填 N/A。RSRP/RSRQ/RSSI 要求负值，SINR 原码接受 -20–250。 |
| `nw_at_get_csq()`，`:709` | 解析两个 `+CSQ` 整数。CSQ 变化时以原始数字写文件，失败返回 -1。 |

QENG 同一回复可含多行，解析跳过不可用小区并保留原始 `SINR_RAW`。MCM 的 `SNR` 与该原码由不同路径产生。

## DataCall、接口与 TCP

| 函数 | 实现 |
| --- | --- |
| `nw_get_connect_state()` / `nw_get_connect_ipv4_data_call_info()`，`src/nw/nw.c:770`、`:789` | 调用 IPv4 Info。前者用 1/0/-1 表示已连/未连/查询失败，查询成功同步写状态文件。后者交付堆上的详情，获取失败时释放。 |
| `nw_mark_network_status()` / `nw_mark_plmn()`，`:743`、`:165` | 前者将状态写入单值文件，由 DataCall 回调与状态机共同调用。后者能写 MCC+MNC，本提交的拨号入口没有活跃调用点。 |
| `nw_get_ifaddrs()`，`:878` | 扫描 AF_INET/AF_INET6，用 SDK 地址字符串长度作前缀比较，匹配时返回需释放的接口名。 |
| `nw_get_if_statistics_rx_packets()`，`:927` | 读取单接口 sysfs RX 计数，空网卡名、打开或读取失败返回 false。 |
| `nw_get_rmnet_rx_packets_sum()`，`:1079` | 扫描 `/sys/devices/virtual/net` 下的 `rmnet_data*`，累加读到的 RX 包计数。只要有一条成功读取就返回 true。 |
| `nw_tcp_connectivity_test()`，`:980` | IPv4 字面量的非阻塞 TCP connect，select 可写后检查 `SO_ERROR`。默认端口 22，等待 5 秒，用系统路由选出口。 |
| `nw_data_call_valid()` / `nw_get_network_info()`，`:803`、`:819` | 保留的 precondition 重试与接口打印辅助入口。实际拨号状态直接调用 SDK precondition。 |

TCP 探测证明固定目标的握手可达性。链路采用系统路由，当前实现没有绑定接口，也没有通过探测验证 DNS、业务服务器或实际走哪路通道。结合 DataCall 信息、接口和现场路由判断。
