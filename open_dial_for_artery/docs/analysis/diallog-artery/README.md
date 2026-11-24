# dialLog 对 Artery 日志的历史核验

这次评审记录了旧版 Artery 日志中 `start_call` 长期停留漏报、旧格式事件未纳入统计和可用率解释的问题。独立 idialLog 仓库在 `c8362c6` 纳入了此次修复。

| 材料 | 位置 |
| --- | --- |
| 原始评审和修复前输出 | [核验结论](核验结论.md)、[日志分析输出](当前工具实际输出.txt)、[已有基线回归输出](已有基线回归输出.txt) |
| 修复后 Windows 工具导出的报告 | [Markdown](artery_report.md)、[HTML](artery_report.html) |
| 修复验证结果 | [验证摘要](artery_fix_validation.md) |

原始材料中的本机路径和 `build/` 指当时的验证环境。验证摘要提到的 `build/artery_check_full.txt` 与旧快照的 `review_check_full.txt` 内容相同。

## 重放原始日志

在本资料目录根部运行下面的命令，将 `idiallog` 指向独立的 [idialLog 仓库](https://github.com/Ishunaniya/idialLog)检出目录。需要 Git、GNU Make、C 和 C++ 编译器。

```sh
set -e
idiallog=/path/to/idialLog
review_dir="$(pwd)/docs/analysis/diallog-artery"
replay=$(mktemp -d)
mkdir "$replay/before" "$replay/after"

git -C "$idiallog" archive 08f5d124f45fa1bfe1ae86e70b5fef7f80393dbb |
    tar -xf - -C "$replay/before"
git -C "$idiallog" archive c8362c600760d2bc71b43ca5eed654252df1d1f3 |
    tar -xf - -C "$replay/after"
fixture="$replay/after/samples/dial_eg25/real_artery_1.29.15_start_call_stall.log"

for version in before after; do
    (
        cd "$replay/$version"
        make selftest
        build/tests/unit/selftest "$fixture" > "$replay/$version.txt"
    )
done

cmp "$replay/before.txt" "$review_dir/当前工具实际输出.txt"
printf '重放结果位于 %s\n' "$replay"
```

修复前的输出可用 `cmp` 与归档的 65 行原始输出逐字节核对。修复后的输出应包含长期停留 `start_call`、状态证据冲突和业务可用率证据不足。

## 查看历史快照

旧工具源码、补丁脚本、校验清单和详细测试输出都可从 `idevelop_md` 提交 `15d686f` 的 `open_dial_for_artery/test/idiallog_fix/` 取回。从本资料目录查看完整变异测试输出：

```sh
git -C .. show 15d686f:open_dial_for_artery/test/idiallog_fix/review_check_full.txt
```

日常使用和维护从独立的 idialLog 仓库获取工具。
