---
name: erk-agent-log-analysis
description: >-
  分析 erk-agent 运行日志里的 CAN 接收（can_msg_received、can_msg_received_ps）、
  TCP/MQTT 连接计数、CAN 报文的本地存储和上传（write_info、upload_info、perf），
  以及 system 里的 CPU、负载、内存、进程数和磁盘。
  在用户要求分析 erk-agent 日志、task_counter、CAN 报文数量或速率、TCP 或 MQTT 连接情况、
  本地落盘或上传、CPU、内存、负载或磁盘使用率时使用。
---

# erk-agent 日志分析

给测试看四段计数：CAN 有没有收到、TCP/MQTT 是否连着、CAN 报文有没有落盘和上传、系统 CPU/内存/负载/磁盘是否越界。先出实测，再对照用户给出的用例预期。用户没给预期时，不要把“本段没有 CAN”写成失败。

## 先定位日志

1. 用户给了日志文件时优先分析该文件。给了目录时优先找其中有可解析采样的 `erk-agent.log`，也可使用目录下唯一有采样的其他 `.log`。
2. 无扩展名的 `erk-agent` 是程序文件，不是文本日志。文本计数在同目录的 `erk-agent.log`。
3. 用户只粘贴了一段 JSON 时，按下方规则直接分析这次采样，并写明“单次采样看不到增量”。不要为了粘贴内容去跑脚本。

日志里四段计数的来源：

| 日志来源 | 内容 |
| --- | --- |
| `task_counter (scp-adapter.c)` | CAN 接收。`can_msg_received` 是累计收到的 CAN 报文，`can_msg_received_ps` 是每秒 CAN 报文数 |
| `main (main.c)` 里的 `tcp`、`mqtt` | TCP 和 MQTT 连接情况 |
| `main (main.c)` 里的 `system` | 系统信息。CPU、uptime、avg_load、memory、procs、time、disk |
| `task_counter (scp-raw-data-filter.c)` | CAN 报文的本地存储。`perf(us)`、`write_info`、`upload_info` |

同一行可能粘着上一段 JSON 的结尾。计数大约每 10 秒一条，`_ps` 是周期窗口的整数速率。日志往往从进程中途开始。

## 分析整段日志

在本 skill 目录执行：

```bash
python3 scripts/parse_erk_agent_log.py <日志或目录>
```

脚本输出各段实测表。对多个日志分别运行，并注明每份报告的采样时间。

脚本不可用时，去掉 ANSI 颜色码，用大括号配对提取上面三个来源的 JSON，再按下方规则分段计算。字段含义见 [reference.md](reference.md)。

## 判定

同段内的累计字段用最后一条有效采样减第一条有效采样。至少需要两条可比较的采样。字段缺失、仅采到一次或跨重置而无法比较时标为未知，表格用 `—`。平均速率使用该字段的首尾采样间隔。

累计字段下降或 `app.startup_time` 指向日志覆盖区间内的一次启动时，按分段报告。来自不同模块的计数可能交错，使用相邻采样圈定同一事件。边界归属无法确认的采样单独注明时间和数量，分段增量仅使用归属明确的采样。系统 `uptime` 下降单独记录为设备重启。

CAN：

- `can_msg_received` 增量大于 0 时，报告本段收到的 CAN 报文数量。平均速率用这个增量除以该字段首尾采样的时间差。
- 增量是 0：本段没有收到 CAN 报文。只有用例要求该时段有报文时才算未达标。
- `can_msg_received_ps` 始终为 0 且累计增量大于 0 时，报告累计接收量以及各采样窗口的整数速率。
- `can_msg_dropped` 或 `can_msg_queue_dropped` 增量大于 0：有丢弃，写为异常。
- `can_bus[].can_id_received` 记录段尾该通道缓存的不同 CAN ID 数量。若要判定通道在该时间段有没有收到报文，结合通道周期分布和实际报文。

TCP：

- 段尾 `tcp_current_connected` 为 1：当前 TCP 已连接。为 0：当前未连接，写为异常。
- `tcp_connect_failed`、`tcp_error`、`tcp_disconnect` 的增量大于 0：本段有新的失败、错误或断开，写为异常。
- `tcp_cps`、`tcp_bps`、`tcp_rps`、`tcp_pps`、`tcp_conn_time` 为 0 不能说明断开。已连接时它们可以是 0。
- `tcp_connected`、`tcp_reconnected` 的段首值不是本段新事件。只有增量大于 0 才是本段发生了新连接或重连。

MQTT：

- 连接状态按段尾的 `mqtt_current_connected` 或 `tcp_current_connected` 实测值报告。缺字段时标为未知。判断采样期间的变化时，结合状态切换记录和断开、失败、错误计数。
- `mqtt_published` 增量大于 0：本段有上报。`mqtt_publish_ps` 为 0 只说明采样时刻不足 1 条/秒。
- `mqtt_publish_ack`、`mqtt_publish_rec`、`mqtt_publish_rel`、`mqtt_publish_comp` 不增加，同时 `mqtt_published` 增加：与 QoS 0 相符。只有用例要求 QoS 1 或 2 时才把 ack 不增加写成问题。
- 下行看 `mqtt_subscribe_ack` 和 `mqtt_subscribe_recv`。`mqtt_subscribed` 为 0 不能写成“没有订阅”。
- `mqtt_ping_resp` 增加表示收到心跳响应。`mqtt_ping_req` 为 0 不能单独写成保活失败。
- `mqtt_conn_time` 为 0 不能单独写成连接失败。

本地存储：

- `current_*` 字段看缓存水位和峰值。接收、可过滤和写入条数看分段增量。`write_bytes` 是按写入条数估算的累计字节数。用例要求验证实际落盘时，结合产物文件或写入结果日志。
- 上传是否有进展，结合 `already_uploaded_files`、`total_uploaded_files_bytes` 与当前文件进度。`total_uploaded_files_bytes` 以整数 KB 展示，`upload_file_speed` 按原文报告。
- `uploaded_bytes` 和 `total_upload_bytes` 是当前文件的进度与总大小，上传结束时会归零。按水位报告首尾值和峰值。
- `failed_uploaded_files` 或 `retry_upload` 增加时，分别报告上传失败和重试。
- 段尾仍有待上传文件，且同一采样区间内累计上传大小、标记已上传的文件数和当前文件进度都有首尾实测值且均未变化时，报告“本段采样未观察到上传进展”。
- `raw_data_filter_run` 只作为耗时观察，单位微秒。单独变高不写成功能失败。
- CAN 增量为 0 且存储全是 0：没有报文可存，不要再写成存储故障。

系统，来自同一个 `main` JSON 的 `system`。这些是当前水位，不是累计计数，比较段首、段尾、最低和最高：

- `CPU(%)` 按 `usr sys nic idle io irq sirq` 拆开。`idle` 最低值小于 20：关注，CPU 空闲偏低。
- `avg_load` 的 `1min` 大于 `cores`：关注，1 分钟负载超过核数。`5min`、`15min` 一并列出。
- 可用内存比例 = `free_ram / total_ram`。最低值小于 10%：关注。`total_swap` 为 0 表示没有配置 swap，不写成故障。
- `shared_ram` 与 `free_ram` 相同只照录，不另作判断。
- `disk.mounted` 每一项是 `设备, 容量, 已用, 可用, 使用率%, 挂载点`。某一挂载点使用率达到 90%：异常。达到 80% 且低于 90%：关注。`/media/sdcard`、`/usrdata`、`/` 要单独写出来。
- `uptime` 下降：异常，系统重启过。`procs` 只记录段首、段尾和峰值，不单独判失败。

## 输出

每个时间分段按下列顺序输出四类结果。每类先写结论，再给计数表。用户给了用例预期时，在对应类别中报告“符合”“不符合”或“证据不足”。整类没有采样时写“无采样”。

```markdown
# erk-agent 日志分析

## 范围
- 日志、时间、版本、启动时间、已运行时长

## CAN 报文接收解析与数量
- 接收数量：can_msg_received 的本段增量、平均速率、can_msg_received_ps 最大值
- 解析：can_msg_handled、can_msg_ignored、can_msg_dropped、can_msg_mismatched、dbc_signal_parsed 的本段增量
- 各通道 can_id_received

## MQTT 连接情况
- mqtt_current_connected、本段断开/失败/错误增量、published 与 ping_resp 增量
- 同一时段的 tcp_current_connected、tcp_connect_failed、tcp_error、tcp_disconnect

## 系统资源使用情况
- CPU idle 最低、1 分钟负载最高和核数、可用内存比例最低、各挂载点最高使用率、uptime 是否下降

## CAN 报文存储情况
- write_bytes 估算增量、内存水位、上传完成或失败计数、当前文件进度与待上传数
```
