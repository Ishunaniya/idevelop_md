# artery 旧日志分析修复验证

目标仓库：`/home/tronlong/lyp/perCode/idialLog`。版本定义 `version.h` 与修复前逐字节一致，保持 **1.11.11**。未提交；已入库的根目录 exe 未修改，新构建在 `build/x64`、`build/x86`。

- `make check-full`：日常回归通过；56 个变异全部被抓住，0 存活、0 片段失配、0 验证异常。包含 37 项 artery 专项回归。
- 写回后在目标仓库执行 `build/tests/regression/arterytest`：37 项通过。
- Windows x64/x86 构建通过；最终核心对象重新编译，构建文件已与隔离验证副本比对一致。
- 标准 EG25 样本及原始 artery 真机日志的 Win32/Wine 完整界面烟测均通过。旧脚本不能用 GetWindowTextLength 读取另一个进程的 Edit，现改为仅对该 Edit 使用 WM_GETTEXTLENGTH。
- 原日志由最终 Windows 程序实际导出 Markdown、HTML；确认包含证据不足、长期 start_call、状态冲突、11 次旧格式未归因断开及 EG25 NETWORK_FAILURE，且不再含网络注册被明确拒绝结论。
- `git diff --check` 通过。

真实样本：16810 行、16790 时间戳记录；11 次旧 SDK 断开、37 条状态迁移。
应用停留 L367→L16728，771335 秒、12802 条心跳，在新启动横幅前截段。该时段不折算为业务断网。
未知小区排除后 22 个有效小区，634 次连续观测切换；不是经网络侧确认的真实切换次数。

报告：`build/artery_report.md`、`build/artery_report.html`。
详细完整回归输出随同保存在 `build/artery_check_full.txt`。
