# 09 — diag/diag.c + diag/diag.h

> 历史基线：`open_dial v1.28.5`（`01f4e3e`）。详见[总览](00_总览.md)。

## 一、文件职责概述

故障诊断数据采集模块，自 `dial.c` 剥离（diag.c:4-6）。三件事：
1. **故障/恢复快照** `diag_snapshot`：一次性抓 `dmesg` + `logcat -d` 到 SD 卡。
2. **CP dump 捕获** `setup_cp_dump_capture`：把 `/media/sdcard` bind mount 到 `/sdcard`。源码注释说明，EC200A（ASR1803 OpenCPU）内核 EEH 在 CP 崩溃时把 dump 写到 `/sdcard/modem_dump/`，以便真实挂载 SD 卡时跨重启保留（diag.c:60-65）。
3. **解除挂载** `teardown_cp_dump_capture`。

不触碰 dial 运行期状态，纯旁路采集。

## 二、接口（diag.h）
| 函数 | 声明位置 | 基线调用点 |
|---|---|---|
| `void diag_snapshot(const char *label)` | diag.h:10 | `dial.c:634` 在有故障计时的 Ping 恢复时抓 `recovery`，`dial.c:707` 在连续 3 次 Ping 失败且本轮 `diag_snap_done` 未置位时抓 `fault`（阈值见 dial.c:78,661-667）。两次都要求 `has_connected_once` |
| `void setup_cp_dump_capture(void)` | diag.h:11 | `main.c:342`（启动时、`log_init()` 之后） |
| `void teardown_cp_dump_capture(void)` | diag.h:12 | `dial.c:435-445`（`dial_loop` 处理 SIGINT 时） |

## 三、逐函数分析

### `void diag_snapshot(const char *label)`（diag.c:22-58）
- 前置条件为 `/media/sdcard` 路径存在（`access(..., F_OK)`，diag.c:24）。挂载点目录仍在但 SD 卡未挂载时，后续写入可落在该目录所在的文件系统。
- 建目录：先 `mkdir("/media/sdcard/dial_log")`（补父目录，diag.c:29），再建 `dial_log/dial_snap`；`mkdir` 失败且非 `EEXIST` → 打日志并 return（diag.c:31-34）。
- **写前清理**调用 `cleanup_dir_keep_newest(diag_dir, 40)`（diag.c:37；misc.c:646-699），按 mtime 清理非隐藏的普通文件。清理后本次最多再写 2 个新文件，40 是写前的保留目标。每个完整故障与恢复周期通常共写 4 个文件。
- 时间戳 `%Y%m%d_%H%M%S`（localtime_r，diag.c:39-43）。
- 依次用 `system()` 执行 `dmesg` 与 `logcat -d -v time`，将 stdout 写入 `dmesg_<label>_<ts>.log` 和 `logcat_<label>_<ts>.log`，将 stderr 重定向到 `/dev/null`（diag.c:47-55）。`logcat -d` 导出后退出，两次 `system()` 均在拨号主循环中同步执行。
- 收尾固定打 `[DIAG] Snapshot saved: ...`（diag.c:57）。源码跳过了命令返回值与文件内容校验，生成的文件可能为空。
- 注释称单次 ~300KB（diag.c:20）。

### `void setup_cp_dump_capture(void)`（diag.c:67-128）
- `access("/media/sdcard", F_OK)` 失败时打日志并返回（diag.c:69-72）。此处同样只检查路径存在。
- 比较 `/sdcard` 与 `/media/sdcard` 的 `st_dev`，相同即按已经挂载处理（diag.c:74-85）。`st_dev` 可区分文件系统，但两个路径位于同一底层文件系统时也会相同，无法单独确认 SD 卡或 bind mount。
- 未挂载则 `mount("/media/sdcard","/sdcard",NULL,MS_BIND,NULL)`（diag.c:89）——**用 `mount(2)` 系统调用而非 `system("mount --bind")`**，注释说明是为避免本进程 `SIGCHLD` 处理干扰 `system()` 内部 `waitpid()`（diag.c:87-88）。失败打日志 return；成功置 `g_cp_dump_mounted=1`。
- `mkdir("/sdcard/modem_dump")`（非 EEXIST 报错，diag.c:98-100）。
- `cleanup_dir_keep_newest("/sdcard/modem_dump", 10)` 尝试保留最新 10 个非隐藏普通文件，子目录保留（diag.c:103；misc.c:673-696）。
- 扫描 `modem_dump` 的非隐藏目录项，记录项数和合并到 1024 字节缓冲区的名字列表（diag.c:106-123）。
- 额外再清一次 dial_snap 保留 40（diag.c:126-127）。

### `void teardown_cp_dump_capture(void)`（diag.c:130-138）
- 仅当 `g_cp_dump_mounted` 置位时尝试 `umount("/sdcard")`。成功或失败均记录日志并清零标志（diag.c:132-137）。启动时命中 `already_mounted` 的挂载由原建立方负责。

## 四、关键点 / 潜在问题
1. `main.c:183-186,304-312` 注册 `SIGCHLD` 处理器，使用 `waitpid(-1, ... WNOHANG)` 回收子进程，可能影响 `system()` 的等待结果。设备上 `dmesg`、`logcat` 的可用性与快照内容仍需实测。
2. L3 和 Fast Fail 直接结束进程（dial.c:476-486,843-862），已建立的 bind mount 可能留在原挂载命名空间。新进程从 `g_cp_dump_mounted=0` 开始，路径 `st_dev` 相同即复用该挂载（diag.c:65,77-95）。
3. `has_connected_once` 在 `dial_loop()` 首次 Ping 成功后置位（dial.c:426,650）。首次确认 Ping 故障时，`dial.c:685-703` 的 AT 查询和扩展诊断行仍可在首连前执行。
