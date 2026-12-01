# 08 — 流量采样、累计与 SQLite

流量逻辑横跨 sysfs、内存累计、SQLite 和 38001/48001。月累计用于限额，历史累计用于 38001 的 `tx/rx`。进程启动后第一次有效样本建立基线，已有数据由 SQLite 恢复。

| 入口 | 行为 |
| --- | --- |
| `nanomsg_process.cpp:1312` `getCCINetStats64` | 从接口 sysfs 读取 `ifindex`、`rx_bytes`、`tx_bytes`，以 64 位结果返回，采样前后检查接口身份。读取失败跳过该样本。 |
| `traffic_sql/traffic_accounting.hpp:12` `parseCounter` | 严格解析十进制计数并检查溢出。累计用饱和加法，遗留 32 位接口有显式降宽。 |
| `traffic_sql/traffic_accounting.hpp:115` `advanceMonth` | 用本地年月轮转暂存窗口。保存过的月份提供回退保护，未经提交的前跳月份可在时钟修正后重新协调。 |
| `traffic_sql/traffic_accounting.hpp:194` `observe` | 同接口且计数递增取差值。换 ifindex 或对应方向回滚时，按新计数累加。月累计和历史累计分别保留。 |
| `nanomsg_process.hpp:400` `restoreDatabase` | 基线恢复从 `MonthlyTraffic` 与 `HistoryTraffic` 读最新记录，结合首次保留的内存计数与保存时钟。取到有效记录前可以继续采样，恢复完成后更新共享快照。 |
| `nanomsg_process.hpp:429` `checkTrafficOverLimit` | 每轮先推进年月，再尝试采样。正阈值且月总字节严格超过阈值才发布事件 6，命中次数每十次节流。 |
| `nanomsg_process.hpp:449` `persistTraffic` | 校验本地时间后开 `BEGIN IMMEDIATE`，两表更新共同提交。失败路径回滚并保留内存累计，提交成功才推进已保存的年月与时刻。 |
| `traffic_sql/sql_traffic.hpp:73`、`traffic_sql/sql_traffic.hpp:179` | 打开 `/usrdata/traffic_record.db`，初始化两张同结构的表。旧记录取值校验和历史时间解析在 `traffic_sql/sql_traffic.hpp:239`。 |
| `nanomsg_process.hpp:547`、`nanomsg_process.hpp:588` | 公共无流量线程每 60 秒比较同接口的有效样本，同一持续段发布事件 7。额度线程每 10 秒采样、每六轮尝试落盘。 |
| `nanomsg_process.hpp:514`、`nanomsg_process.cpp:249` | 互斥保护历史 RX/TX 读对，转换为整 KiB 供 IPC。数据库阈值和采样原值使用字节。 |

两表字段为 `ID`、`TotalValue`、`SentValue`、`ReceivedValue`、`TrafficThreshold`、`RecordTime`。持久层保留 SQLite REAL 表结构，内存累计使用整数。兼容 C 接口由 `traffic_sql/traffic_sql_interface.cpp` 提供。旧文件读写方法仍可在类中定位，正常落盘由 `persistTraffic()` 的 SQLite 路径负责。

恢复成功前，每次尝试读取两表各自最新一行。读取端检查 SQLite 类型、有限非负值和合法日历日期，最新一行无效时返回失败。两行均有效后，只把已保存的累计量合并到内存一次。写入更新两表各自最旧行，提交失败后由作用域守卫执行回滚。主机故障注入使用临时库和相同的公开数据库接口，覆盖第二表写失败后回滚和重试，见 [10](10_build_validation.md)。实际流量线程按时钟和采样决定何时调用这些接口。

EC200A 自己的每方向静默诊断在拨号线程中执行，`ec200a/main.cpp:210` 只启动公共额度监测。

EG25G 在 `eg25/main.c:128` 用空接口创建监测对象，`eg25/main.c:144` 的接口赋值处于注释。拨号线程在 `eg25/dial/dial.c:2527` 更新的是拨号上下文的 `p_ifname`，供状态文件使用，未赋给监测对象。主线程仍在 `eg25/main.c:164` 检查监测对象的接口名以启动两类监测，而 `nanomsg_process_wraper.cpp:143` 返回临时字符串的内部指针，调用点使用时字符串已销毁。EG25G 读取的 `C020102` 也未写入公共阈值。现场取证同时看监测对象的接口、采样日志和月记录。见 [核对项](11_核对与工单.md)。
