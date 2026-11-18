from pathlib import Path
root=Path(__file__).resolve().parent
def change(name,old,new):
 p=root/name;s=p.read_text();assert old in s,(name,old[:80]);p.write_text(s.replace(old,new,1))
change('src/core/log_analysis.cpp','        const std::string reason = dataCallField(line.msg, "reason");','        const std::string reason = arteryLegacyDisconnected(line)\n            ? line.msg.substr(line.msg.rfind("0x")) : dataCallField(line.msg, "reason");')
change('src/core/log_analysis.cpp','            f.advice = "按注册/SIM/账户方向处理，并保留原始 AT 证据；SUSPECTED 不能当成停机实锤。";','            f.advice = "按对应注册/服务异常证据核查网络、SIM 与运营商，并保留原始 AT 响应；SDK DENY 不等于明确拒绝，SUSPECTED 不能当成停机实锤。";')
change('tests/unit/selftest.cpp','    if (availability.neverConnectedStartupSegments)','    if (availability.evidenceLimited())\n        std::printf("  业务可用率:证据不足；以上百分比仅为已识别事件口径。%s\\n",\n                    availabilityEvidenceNote(availability).c_str());\n    if (availability.neverConnectedStartupSegments)')
change('src/win32/overview_page.cpp','    const bool availValid = availability.runtimeValid();','    const bool evidenceLimited = availability.evidenceLimited();\n    const bool availValid = availability.runtimeValid() && !evidenceLimited;')
change('src/win32/overview_page.cpp','    const wchar_t* heroTag = noFirstConnection ?','    const wchar_t* heroTag = evidenceLimited ? L"证据不足" : noFirstConnection ?')
change('src/win32/overview_page.cpp','    const COLORREF heroColor = noFirstConnection ?','    const COLORREF heroColor = evidenceLimited ? th::warning : noFirstConnection ?')
change('src/win32/overview_page.cpp','    if (availability.fullValid()) {','    if (evidenceLimited) {\n        serviceReachability = L"业务可用率证据不足：已识别事件统计无法确认持续在线，详见结论";\n    } else if (availability.fullValid()) {')
# reports state clearly whether there is sufficient evidence before exposing percentages
change('src/win32/load_controller.cpp','        if (App().document.sources.size() > 1) {',r'''        const AvailabilityStats availability = availabilityStats(App().document.filtered, App().document.outages);
        const DataCallStats calls = collectDataCallStats(App().document.filtered);
        if (availability.evidenceLimited()) {
            add(L"- 业务可用率：证据不足");
            add(L"- " + U8ToW(availabilityEvidenceNote(availability)));
        }
        if (availability.runtimeValid())
            add(FmtW(L"- 首次联网后运行期可用率%s：%.3f%%",
                     availability.evidenceLimited() ? L"（仅已识别事件口径）" : L"",
                     availability.runtimePercent()));
        if (availability.fullValid())
            add(FmtW(L"- 全程服务可达率%s：%.3f%%",
                     availability.evidenceLimited() ? L"（仅已识别事件口径）" : L"",
                     availability.fullPercent()));
        add(FmtW(L"- DataCall 断开：%d 次（APP_STOP %d / SDK_URC %d / 旧格式未归因 %d）",
                 (int)calls.disconnected, (int)calls.appStop, (int)calls.sdkUrc, (int)calls.legacy));

        if (App().document.sources.size() > 1) {''')
change('src/win32/load_controller.cpp','        const ObservationStats observation = observationStats(App().document.lines);\n        html +=',r'''        const AvailabilityStats availability = availabilityStats(App().document.filtered, App().document.outages);
        const DataCallStats calls = collectDataCallStats(App().document.filtered);
        if (availability.evidenceLimited()) kpi("业务可用率", "证据不足");
        if (availability.runtimeValid())
            kpi(availability.evidenceLimited() ? "运行期可用率（仅已识别事件）" : "运行期可用率",
                WToU8(FmtW(L"%.3f%%", availability.runtimePercent())));
        if (availability.fullValid())
            kpi(availability.evidenceLimited() ? "全程可达率（仅已识别事件）" : "全程可达率",
                WToU8(FmtW(L"%.3f%%", availability.fullPercent())));
        kpi("DataCall 断开", std::to_string(calls.disconnected) + " 次（APP_STOP " +
            std::to_string(calls.appStop) + " / SDK_URC " + std::to_string(calls.sdkUrc) +
            " / 旧格式未归因 " + std::to_string(calls.legacy) + "）");
        const ObservationStats observation = observationStats(App().document.lines);
        html +=''')
change('src/win32/load_controller.cpp','                " 处</p></section>";','                " 处</p>" + (availability.evidenceLimited()\n                    ? "<p>" + escape(availabilityEvidenceNote(availability)) + "</p>" : "") + "</section>";')
change('README.md','| 标题栏 | `dialLog v1.11.8 — 拨号日志分析` |','| 标题栏 | `dialLog v1.11.11 — 拨号日志分析` |')
change('README.md','## 版本\n',r'''### 1.11.11 同版本修复：旧版 artery 日志

本次不修改 `version.h` 或发布文件名。旧版 seas_log 的 `state: X -> Y` 与
`Net Connected` / `Net disconnected, and reason code 0x...` 补入时间线语义标签；
后者统计为旧格式未归因 SDK 回调，保留原码，不推定 APP_STOP/SDK_URC，不折算成业务断网区间。

新增 `start_call` 长期停留诊断：至少 300 秒、3 条基础心跳，相邻间隔不超过 120 秒。
这是工程观察规则，不是固件协议超时；启动横幅、来源、时钟回退/授时跳变和心跳空洞都会截段。
SDK 联网回调不能代替应用状态迁移。明确迁移后重复冲突心跳另报疑似混合实例/日志流，
无 PID 时不声称能确定实例数量。上述异常或旧回调使概览显示“证据不足”，
报告保留已识别事件口径的数值并说明不能据此确认业务 100% 可用。

SDK `SRV!=2 && DENY>0` 改为注网异常线索；仅 `NETWORK REJECTED` / `Registration Denied`
属于明确拒绝证据。EG25 SDK 的 9/10/21 分别为无合适小区、网络失败、消息类型不存在或未实现；
仅在 artery/EG25 来源证据中添加这三个名称，其他码/SDK 继续保留原码，不跨平台套表。
旧版 artery `cereg=0/1` 仍按原有 ready 布尔值保留，不提升为原始 CEREG stat。

小区 `NA` 与 `N/A`、`FFFFFFFF` 一样作为未知值；未知样本与超过 600 秒的采样空洞
会终止连续切换/乒乓链，避免将 A→未知→B 拼成确定切换。切换统计仅为连续观测，非网络侧认证切换数。

`make arterytest` / `make check` 包含真实 1.29.15 日志及健康、截段、混流、DENY 和未知小区反例回归。

## 版本
''')
