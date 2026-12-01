# 06 — 状态快照、日志和时区

源码基线见 [总览](00_总览.md)。对端可消费 INI 快照、单值文件和日志事件，三类输出采用不同写入时机。完整键映射见 [字段索引](11_状态与配置字段索引.md)。

## 状态快照

| 函数 | 实现 |
| --- | --- |
| `dial_stat_name()`，`src/status/status.c:20` | 0–18 映射为状态字符串，其余为 `unknown`。 |
| `dial_policy_name()`，`:50` | 策略 1–4 映射常量名，其余为 `UNKNOWN`。 |
| `dial_status_update()`，`src/dial/dial.c:675` | 用 manager、单调时刻、单值文件和 `/proc` 合成局部 `dial_status_t`。从工作线程首次循环、周期约 30 秒以及部分切换点调用。 |
| `dial_status_write()`，`src/status/status.c:69` | 用进程内 mutex 串行化临时文件写入，生成六个 section，flush/close 后 rename。更新时间使用墙钟。 |

- `[dial].channel` 由状态投影。Roamlink starting/active 为 ROAMLINK，net_connected 为 SIM，中间 SIM 状态为 SWITCHING，起始状态为 NONE。
- `[network].status` 与 `type` 是顺序读取的单值文件。SDK 异步回调、工作线程和服务函数之间没有跨文件事务，读者可见语义上不同步的组合。
- IP 和接口从 manager 复制，只有 `type=1` 才展示实例值或占位符。其余类型写 `n/a`。因此工作线程持有的旧 IPv4 信息有机会跨状态保留，并由类型字段决定是否可见。
- PID 是扫描 `/proc` 找到的首个匹配项。它与当前 dial 用于定向回收的 PID 含义不同。
- rename 提供单文件路径替换语义。实现未检查各次 fprintf、fflush、fclose 的返回值。底层写入出错时仍可能发布不完整内容。

## 断网累计

`src/dial/dial.c:848` 在采样时将 `net_connected`、`roamlink_active` 归为已连通。首次联网前不累计。已连通到其他状态时自增计数、保存单调起点并写 `[OUTAGE]`。恢复时累计 last/total 秒数并清除当前断网。计数的边沿由快照刷新观测，同步于状态机的采样而非精确的物理断线时刻。静态保持在 connected/active 的短期失败仍可出现在其他日志或外部网络指标。

## 日志实现

| 函数 | 实现 |
| --- | --- |
| `seas_log_init()` / `seas_log_uninit()`，`src/seas_log/seas_log.c:325`、`:333` | 编译器属性装配全局日志实例，初始化默认 ERROR、4 MiB 和 mutex，退出时释放。 |
| `seas_log_config()`，`:339` | 路径非空且 size>0 时启用文件，设置路径、上限及级别。主程序传入 INFO，见 [01](01_main.md)。 |
| `seas_log_get_min_level()` / `seas_log_get_max_level()` / `seas_log_set_level()` / `seas_log_get_level()`，`:81`、`:83`、`:126`、`:139` | 返回允许范围、设置和读取级别。头文件的宏借助级别判断决定是否调用 emit。 |
| `seas_log_set_max_file_size()` / `seas_log_set_file_path()` / `seas_log_enable_log_file()` / `seas_log_release()`，`:85`、`:91`、`:104`、`:106` | 管理文件配置与释放。 |
| `seas_open_log_file()` / `seas_rotate_log_file()`，`:141`、`:161` | 首次以 a+ 打开，达到上限以 w+ 截断重开同一文件。按片段锁定、写入、计数、flush。 |
| `seas_emit_log()`，`:210` | 动态格式化时间、级别、位置、消息等片段，同时输出 stdout 和已启用文件。并发保护粒度为文件片段，日志整行可能交错。 |
| `seas_log_lock()` / `seas_log_unlock()`，`:315`、`:320` | pthread mutex 包装。 |

状态进入用 `state: old -> new`，数据呼叫用 `[SDK]`，断网累计用 `[OUTAGE]`。AT 控制函数还把部分响应写 stdout，日志消费端的处理方式见 [09](09_运行依赖对照.md)。

## 时区

`get_tz_after_connected()`（`src/dial/dial.c:622`）在物理 SIM 连接路径发 `AT+QLTS=1`。持 AT 锁包括解析和时区文件写入。 `parse_tz_info()`（`src/tz/tz.c:50`）要求 `+QLTS:` 后有非空引号内容，通过日期时间格式提取带符号的原始偏移数字，空回复或解析失败时不写入。

`save_tz_info()`（`src/tz/tz.c:10`）创建或读取 `/usr/dial/tz.ini`，取 `dev:tz`，值变化时更新字典，随后即使值相同也以 w 模式重写并 sync。打开输出文件失败时打印错误，`iniparser_dump_ini()` 在输出句柄为空时直接返回（`src/opt_iniparser/iniparser.c:200`）。它保存模组回复中的偏移字段，当前路径没有调用系统日期或时区设置接口。
