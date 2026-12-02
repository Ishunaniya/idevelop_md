# erk-agent 计数字段

累计字段在同段内用首尾两条有效采样计算增量。日志文件可能从进程中途开始，遇到重启或累计字段重置时按分段计算。`_ps` 是采样窗口的整数速率。

## CAN：`task_counter (scp-adapter.c)`

| 字段 | 含义 |
| --- | --- |
| `can_msg_received` | 接收到的 CAN 报文，累计 |
| `can_msg_received_ps` | 每秒 CAN 报文数量，瞬时 |
| `can_msg_pkt_received` | 收到的 CAN 包，累计 |
| `can_msg_pkt_raw_received` | 收到的原始 CAN 包，累计 |
| `can_msg_ignored` | 忽略的 CAN 报文，累计 |
| `can_msg_handled` | 已处理的 CAN 报文，累计 |
| `can_msg_dropped` | 丢弃的 CAN 报文，累计 |
| `can_msg_mismatched` | 未匹配的 CAN 报文，累计 |
| `can_msg_queue_size1` / `can_msg_queue_size2` | 两个队列的当前长度 |
| `can_msg_queue_dropped` | 队列丢弃，累计 |
| `dbc_signal_parsed` | 已解析的 DBC 信号，累计 |
| `dbc_signal_ignored` | 忽略的 DBC 信号，累计 |
| `can_bus[].channel_id` / `bus_id` | 通道 |
| `can_bus[].can_id_received` | 该通道采样缓存中的不同 CAN ID 数量 |
| `can_bus[].can_id_stats.freqs` | 该通道报文周期分布 |
| `dbc_file` | 加载的 DBC 文件数 |

同块里的 `stub_msg_received`、`loc_msg_received`、`dbc_signal_*`、`thing_property_*` 不是 CAN 报文接收结论，用户没问时不要写进结论。

## TCP：`main (main.c)` 的 `tcp`

| 字段 | 含义 |
| --- | --- |
| `tcp_connecting` | 发起连接的累计次数 |
| `tcp_connect_failed` | 连接失败累计次数 |
| `tcp_connected` | 连接成功累计次数 |
| `tcp_reconnected` | 重连累计次数 |
| `tcp_current_connected` | 当前是否连接，1 为已连接，0 为未连接 |
| `tcp_disconnect` | 断开累计次数 |
| `tcp_error` | 错误累计次数 |
| `tcp_cps` | 当前每秒连接数 |
| `tcp_bps` | 当前每秒字节数 |
| `tcp_rps` | 当前每秒接收数 |
| `tcp_pps` | 当前每秒包数 |
| `tcp_conn_time` | 连接时间字段。已连接时样本里可以是 0 |

## MQTT：同一个 JSON 的 `mqtt`

| 字段 | 含义 |
| --- | --- |
| `mqtt_connecting` | 发起 MQTT 连接的累计次数 |
| `mqtt_connect_ack` | 收到连接确认的累计次数 |
| `mqtt_connect_ack_failed` | 连接确认失败的累计次数 |
| `mqtt_disconnect` | 断开累计次数 |
| `mqtt_current_connected` | 当前是否连接，1 为已连接，0 为未连接 |
| `mqtt_published` | 已发布消息累计条数 |
| `mqtt_published_bytes` | 已发布字节累计 |
| `mqtt_publish_ack` | PUBACK 累计，QoS 1 |
| `mqtt_publish_rec` / `mqtt_publish_rel` / `mqtt_publish_comp` | QoS 2 握手累计 |
| `mqtt_publish_ps` | 当前每秒发布数 |
| `mqtt_connect_ps` | 当前每秒连接数 |
| `mqtt_subscribed` | 订阅动作累计。可以为 0，同时下面两项不为 0 |
| `mqtt_subscribe_ack` | 订阅确认累计 |
| `mqtt_subscribe_recv` | 订阅下行消息累计条数 |
| `mqtt_subscribe_recv_bytes` | 订阅下行字节累计 |
| `mqtt_unsubscribe` / `mqtt_unsubscribe_ack` | 取消订阅及确认累计 |
| `mqtt_ping_req` | PINGREQ 累计。可以为 0 |
| `mqtt_ping_resp` | PINGRESP 累计。增加表示收到心跳响应 |
| `mqtt_error` | 错误累计 |
| `mqtt_conn_time` | 连接时间字段。已连接时样本里可以是 0 |

同一个 `main` JSON 里的 `app.version`、`app.startup_time`、`app.running_time` 用来标明进程身份和本段是否中途开始。SDK 每次采样用墙钟时间与运行时长估算 `startup_time`。新启动时间落在两次采样之间时可以定位分段点，原启动时间的轻微偏移通常来自估算。

## 本地存储：`task_counter (scp-raw-data-filter.c)`

| 字段 | 含义 |
| --- | --- |
| `perf(us).raw_data_filter_run` | 过滤运行耗时，微秒 |
| `write_info.recv_list_size` | 累计接收条数 |
| `write_info.recv_filterable_list_size` | 累计可过滤接收条数 |
| `write_info.write_list_size` | 累计进入写入处理的条数 |
| `write_info.write_bytes` | 按写入条数乘以固定记录大小估算的累计字节数 |
| `write_info.current_list_size` | 当前列表长度 |
| `write_info.current_filterable_list_size` | 当前可过滤列表长度 |
| `write_info.current_memory_size_bytes` | 当前占用内存，字节 |
| `upload_info.total_uploaded_files` | 加入上传列表的累计文件数 |
| `upload_info.total_uploaded_files_bytes` | 上传进度回调累计的字节数，以整数 KB 字符串展示，例如 `00KB` |
| `upload_info.already_uploaded_files` | 标记为已上传的累计文件数，包含本次上传完成和数据库中已有上传记录的文件 |
| `upload_info.remaining_upload_files` | 剩余待上传文件个数 |
| `upload_info.failed_uploaded_files` | 上传失败累计个数 |
| `upload_info.retry_upload` | 重试累计次数 |
| `upload_info.upload_file_speed` | 上传速度，字符串，例如 `0.00KB/s` |
| `upload_info.total_upload_bytes` | 当前文件的应传字节数，上传结束时归零 |
| `upload_info.uploaded_bytes` | 当前文件的已传字节数，上传结束时归零 |

## 系统：同一个 `main` JSON 的 `system`

这些字段是采样时刻的当前值。

| 字段 | 含义 |
| --- | --- |
| `CPU.CPU(%)` | CPU 时间占比字符串，依次包含 usr、sys、nic、idle、io、irq、sirq |
| `CPU.cores` | CPU 核数 |
| `uptime` | 系统已运行秒数 |
| `avg_load.1min` / `5min` / `15min` | 1 分钟、5 分钟、15 分钟平均负载 |
| `memory.total_ram` | 总内存 |
| `memory.free_ram` | 可用内存 |
| `memory.shared_ram` | 共享内存。日志里可以和 free_ram 相同 |
| `memory.buffer_ram` | 缓冲区内存 |
| `memory.total_swap` | swap 总量。为 `0kB` 表示没有配置 swap |
| `memory.free_swap` | 剩余 swap |
| `procs` | 当前进程数 |
| `time` | 设备时间 |
| `disk.mounted[]` | 一行一个挂载点，格式为 `设备, 容量, 已用, 可用, 使用率%, 挂载点` |

读取阈值：`idle` 最低小于 20 为关注；`1min` 负载大于核数为关注；`free_ram / total_ram` 最低小于 10% 为关注；分区使用率达到 80% 为关注，达到 90% 为异常；`uptime` 下降为系统重启。
