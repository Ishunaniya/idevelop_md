# 11 — logger_sd.c + logger_sd.h

> 历史基线：`open_dial v1.28.5`（`01f4e3e`）。详见[总览](00_总览.md)。

## 一、文件职责概述

SD 卡日志系统。

- 按本地日期存入 `LOG_ROOT/YYYY-MM-DD/dial_YYYYMMDD_HHMMSS.log`，按 40 天和空间下限回收日期目录。
- 时钟早于 `CLOCK_SANE_EPOCH` 时写入 `unsynced/`，按数量保留最新 20 个普通文件。
- 每次调用 `dial_log` 都打印到 stdout，文件句柄有效时同时写入 SD 日志文件。
- `dial_log` 通过递归锁保护主循环和 SDK 回调线程之间的换文件与写入操作。

`logger_sd.h` 声明 `log_init`、`log_close`、`dial_log` 三个接口。`dial_log` 带 `__attribute__((format(printf,1,2)))` 编译期格式检查（logger_sd.h:35）。`is_sdcard_mounted()` 也具有外部链接，但当前调用点都在 `logger_sd.c` 内。

## 二、关键宏与全局状态
| 名称 | 值 | 含义（行号） |
|---|---|---|
| `SDCARD_PATH` | `/media/sdcard` | SD 挂载点（c:19） |
| `LOG_ROOT` | `/media/sdcard/dial_log` | 日志根（c:20） |
| `LOG_UNSYNCED_DIR` | `LOG_ROOT/unsynced` | 未同步期目录（c:21） |
| `MIN_FREE_SPACE_MB` | 500 | 初始化最低可用空间门槛（c:22） |
| `LOG_RETAIN_DAYS` | 40 | 日期文件夹保留天数（c:29） |
| `UNSYNCED_KEEP` | 20 | unsynced/、legacy/ 按数量保留（c:30） |
| `LOG_FREE_FLOOR_MB` | 1024 | 运行清理时低于此值，从最旧日期目录起删（c:31） |
| `CLOCK_SANE_EPOCH` | 1577836800（2020-01-01 00:00:00 UTC） | 低于此值视为时钟未同步（c:34，c:196 注释中的 2024 已过时） |
| `g_log_fp` | FILE* static | 当前日志文件句柄（c:41） |
| `g_cur_daykey` | char[16] static | 当前文件所属天键（c:42） |
| `g_log_mtx` | pthread_mutex_t | **递归锁**，pthread_once 初始化（c:51-60） |

## 三、并发/锁设计（v1.28.2 核心，c:44-60, 490-514）
- **为何递归锁**：`dial_log` 被主循环和 SDK 指示回调线程（libql_sdk.so 内 epoll 线程）并发调用；换文件分支要 `fclose(g_log_fp)`+重开。无锁时另一线程 `fprintf` 撞已关闭句柄 → use-after-free。
- **为何必须递归**：换文件后持锁执行 `run_cleanup()`，`remove_logdir()` 和 `cleanup_dir_keep_newest()` 会再调用 `dial_log`（logger_sd.c:250,318-324,499-503；misc.c:693-696）。此时新的 `g_cur_daykey` 已更新。迁移日志也调用 `dial_log`（logger_sd.c:418），发生在启动打开文件前。
- **为何 pthread_once 运行期初始化**：本工具链 libc 无 `PTHREAD_RECURSIVE_MUTEX_INITIALIZER_NP`，改用 `pthread_once(&g_log_mtx_once, log_mtx_init)`（c:49-52, 458, 490），POSIX 通用跨 libc。
- 基线的构建命令链接 `-lpthread`（Makefile:35）。

## 四、逐函数分析

### `int is_sdcard_mounted(void)`（c:62-83）
- 读 `/proc/mounts`，逐行 `fscanf`，挂载点 == `/media/sdcard` 即返回 1。**非 static，对外可见**（唯一非 static 的辅助函数）。

### `static int check_sdcard_available(void)`（c:88-118）
- 未发现 `/media/sdcard` 挂载时尝试写 `/tmp/sdcard_avl` 为 `000` 并返回 0。`statvfs` 失败或按 `f_bavail * f_frsize` 折算的可用空间小于 500 MiB 时同样返回 0，达到 500 MiB 方通过。`log_init()` 使用这次即时检查。

### `static int check_sdcard_available_wait_30s(void)`（c:123-194，`__attribute__((unused))`）
- 备用函数轮询 SD 卡挂载与空间，最多执行 30 次一秒休眠。成功可在循环内返回 1，循环后的最终检查路径固定返回 0（c:152-193）。基线无调用方。

### `static int clock_is_sane(void)`（c:197-200）
- `time(NULL) >= CLOCK_SANE_EPOCH`（以时间阈值估计时钟有效性）。

### `static void current_daykey(char*, size_t)`（c:203-213）
- 时钟可信 → `strftime "%Y-%m-%d"`；否则 → `"unsynced"`。

### `static unsigned long long sd_free_mb(void)`（c:216-222）
- `statvfs` 算剩余 MB；**失败返回 `(unsigned long long)-1`（极大值）**，避免误触发兜底删除。

### `static int parse_daydir(const char*, time_t*)`（c:225-242）
- 检查名字长度为 10，能用 `%4d-%2d-%2d` 读出年月日，且月份在 1–12、日期在 1–31。以本地正午交给 `mktime()`，该函数可归一化超出当月天数的日期。调用方以此结果筛选目录项，未另做文件类型检查（c:225-242,264-269,286-287）。

### `static void remove_logdir(const char *name)`（c:245-251）
- 以日志根与扫描得到的目录项名称拼接路径，经 `system()` 递归删除，随后用 `[LOGCLEAN]` 记录返回值（c:245-251）。

### `static void cleanup_by_age(void)`（c:255-272）
- 时钟低于阈值时直接返回。扫描 `LOG_ROOT`，当条目日期自本地正午起超过 `40 * 86400` 秒时调用 `remove_logdir()`，跳过 `g_cur_daykey`（c:257-269）。

### `static void cleanup_space_floor(void)`（c:275-315）
- 剩余空间低于 1024 MiB 时收集能解析为日期的条目名，按字典序由早到晚删除。每次删除前检查当前剩余空间是否达标，并跳过 `g_cur_daykey`。该分支可在时钟未同步时运行（c:275-315）。

### `static void run_cleanup(void)`（c:318-324）
- 依次调用 `cleanup_by_age()`、`cleanup_space_floor()` 和 `cleanup_dir_keep_newest(unsynced, 20)`。按数量的清理按 mtime 处理非隐藏普通文件，未排除正在写的 `unsynced/` 日志（misc.c:646-699）。

### `static int open_log_for_today(void)`（c:327-367）
- 按天键定目录（unsynced 或 `LOG_ROOT/daykey`）→ `mkdir -p` → **追加模式 `fopen(...,"a")`** 打开 `dial_YYYYMMDD_HHMMSS.log`（追加避免同秒重开丢内容、天键切换不覆盖，c:352）。成功写一行 `=== Dial Log Opened ... ===` 并 fflush，更新 `g_cur_daykey`；失败清空 daykey 返回 -1。

### `static void migrate_legacy_flat_logs(void)`（c:372-424）
- 启动时扫描 `LOG_ROOT` 平铺的 `dial_*.log`。通过普通文件检查后，文件名含可接受的年月日（年份至少 2000）时用 `rename()` 归入 `YYYY-MM-DD/`，其余迁入 `legacy/`。收集到平铺候选时执行 `legacy/` 的 20 个文件清理（c:397,423）。

### `void log_init(void)`（c:426-455）
- `main.c:340` 在启动时、进入 `dial_loop()` 前调用。已有文件句柄时直接返回。SD 检查通过后建日志根、迁移旧文件并尝试打开当天日志，打开成功才执行启动回收（c:426-455）。时间格式随设备进程的本地时区，强制 `TZ=CST-8` 的示例保持注释（c:430-435）。

### `void log_close(void)`（c:457-471）—— **持锁**
- 持 `g_log_mtx`，有文件句柄时写 `=== Program Exit ... ===`、关闭文件并置 NULL。SIGINT 由 `main.c:172-179` 的处理器置位，实际关闭发生在拨号主循环（dial.c:435-445）。

### `void dial_log(const char *fmt, ...)`（c:473-515）—— **热路径，持锁**
- 在锁外格式化时间戳，并分别用 `printf` 和 `vprintf` 输出到 stdout（c:476-487）。
- 文件句柄有效时，在持锁状态下检查日期键变化。变化后关闭旧文件并尝试打开新文件，只有成功才执行回收（c:490-504）。文件端写入后调用 `fflush()` 将 C 库缓冲交给系统，未调用 `fsync()`（c:506-511）。

## 五、关键点 / 潜在问题
1. stdout 的时间戳和消息分开输出，多线程并发时可能交错（c:483-487）。文件端由互斥锁串行化。
2. 启动检查、开文件或日期切换失败后，`g_log_fp` 为空，`dial_log()` 只输出到 stdout。启动后没有定时重试或 SD 卡热插拔恢复路径（main.c:340；logger_sd.c:437-453,492-513）。
3. 路径和阈值以实现为准。`logger_sd.h:12-14` 仍写 `/mnt/sdcard` 与“大于 500MB”，实现检查 `/media/sdcard` 并允许正好 500 MiB。
4. `mkdir` 和删除目录使用 `system()`，清理日志记录命令返回值。设备上该返回值可能受 `SIGCHLD` 回收影响（logger_sd.c:245-251,338-342,442-446；main.c:183-186,304-312）。
