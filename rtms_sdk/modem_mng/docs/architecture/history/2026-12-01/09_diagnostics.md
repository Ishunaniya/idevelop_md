# 09 — SD 日志、心跳、故障快照与监测

## 共用 SD 日志

| 入口 | 行为 |
| --- | --- |
| `logging/logger_sd.c:68`、`logging/logger_sd.c:94`、`logging/logger_sd.c:489` | 以挂载和空间确认 `/media/sdcard` 状态，初始化 SD 日志。常量定义含 500 MiB 初始空间门槛、40 天保留期、20 个未校时记录和 1024 MiB 清理空间线。 |
| `logging/logger_sd.c:258`、`logging/logger_sd.c:264`、`logging/logger_sd.c:389` | 以本地墙钟决定 `unsynced/` 或日期目录、日志文件和日期切换。 |
| `logging/logger_sd.c:316`、`logging/logger_sd.c:336`、`logging/logger_sd.c:434` | 清理过期目录、按空间回收、迁移旧平铺日志。 |
| `logging/logger_sd.c:520`、`logging/logger_sd.c:536` | 文件关闭、换文件和文件写入用递归互斥锁。入口先写控制台，文件每次调用 `fflush()` 刷新用户态缓冲。实际掉电保留范围需设备验证。 |

## 平台诊断入口

| 平台 | 采样、进度与保留内容 |
| --- | --- |
| EC200A | `ec200a/diag/diag.c:23` 报厂商日志介质，`ec200a/diag/diag.c:73` 抓故障快照，`ec200a/diag/diag.c:144` 管理 CP dump bind mount。每方向静默采样及注册诊断入口见 [03](03_ec200a.md)。 |
| AG35 | `ag35/diag/diag.c:26`、`ag35/diag/diag.c:97` 提供快照和 CP dump。双卡诊断要连同槽位、注册、SIM 与选网 worker 状态解读。 |
| EG25G | `eg25/diag/diag.c:50` 和 `eg25/diag/diag.c:58` 分别记录拨号进度与通道，`eg25/diag/diag.c:71` 的 observer 可在拨号段较慢时输出缓存心跳。另有故障快照 `eg25/diag/diag.c:196`、心跳采样 `eg25/diag/diag.c:258` 与 INI 格式状态写入 `status/dial_status.c:115`。 |
| i.MX6ULL / RK3506J | 启动、AT、注册、PDP、DHCP 与公网探测都有各自日志点。i.MX6ULL 的周期心跳取拨号采样和主机接口数据，见 `imx6ull/dial/imx6ull_dialer.cpp:481`。RK3506J 利用 `[FAST-BOOT]` 和 `[INTERNET-READY]` 区分快启与完整拨号。 |

EC200A/AG35 的 `diag.h` 关闭同步 dmesg/logcat 和实时 logcat。启动阶段仍调用相应初始化，对遗留任务有处理。诊断能指出卡在位、READY、注册拒绝、路由和流量等观测，运营商账户是否欠费或封停需要外部证据。

`fault_report/` 的网络、SIM 和信号监测类编入 EC200A、AG35、i.MX6ULL、RK3506J。当前五个生产入口没有启动这些类，EC200A 和 AG35 的调用示例处于注释。见 `ec200a/main.cpp:81`、`ag35/main.cpp:81` 和 [公共编译单元](11_核对与工单.md#公共生产编译单元核对)。

EG25G 主循环独立发布 208/209，分别检查 CSQ 小于 20 和大于 25，并以单调时钟计满 300 秒。主循环直接比较 AT getter 的整数结果，解析失败的 `-1` 进入低信号判断，若模组回报 `99` 则进入恢复判断。达到时间门槛后，条件持续满足时可每轮发布。见 `eg25/nw/nw.c:267`、`eg25/main.c:172`、`eg25/main.c:185` 至 `eg25/main.c:208`。

EG25 在主循环里有公共无流量监测的启动逻辑，接口名的生命周期问题见 [08](08_traffic.md)。EC200A 有自己的逐方向日志采样。对端转发入口及事件字段分别见 [13](13_运行依赖对照.md) 和 [14](14_接口字段索引.md)。
