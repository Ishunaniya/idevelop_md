from pathlib import Path
root=Path(__file__).resolve().parent
def change(name,old,new):
 p=root/name;s=p.read_text();assert old in s,(name,old[:80]);p.write_text(s.replace(old,new,1))
change('src/core/log_analysis.cpp','template <typename Lines>\nstatic AvailabilityStats availabilityStatsImpl',r'''// 仅判定有连续心跳支持的应用状态停留；300/120 秒是观察阈值，不是拨号协议超时。
template <typename Lines>
static ArteryDiagnostics collectArteryDiagnosticsImpl(const Lines& lines) {
    ArteryDiagnostics result;
    struct Progress {
        std::string state;
        long long lastTime = 0, transitionTime = 0, mismatchTime = 0;
        size_t transitionLine = 0, redialLine = 0, mismatchLine = 0;
        bool haveTime = false, conflictReported = false;
        ArteryStateStall span;
    };
    std::map<std::uint16_t, Progress> progress;
    auto finish = [&](Progress& p) {
        if (p.span.heartbeatCount >= 3 && p.span.end - p.span.start >= 300)
            result.startCallStalls.push_back(p.span);
        p.span = ArteryStateStall{};
    };
    for (const auto& item : lines) {
        const LogLine& l = lineRef(item);
        if (l.fmt != FMT_SEAS) continue;
        Progress& p = progress[l.sourceId];
        if (isProgramStartBanner(l.msg) ||
            (p.haveTime && (l.t < p.lastTime || crossesClockBase(p.lastTime, l.t)))) {
            finish(p); p = Progress{};
        }
        p.haveTime = true; p.lastTime = l.t;
        if (arteryLegacyDisconnected(l)) {
            ++result.legacyDisconnected;
            if (result.legacyDisconnectEvidence.size() < 3)
                result.legacyDisconnectEvidence.push_back(l.lineNo);
        }
        if (l.msg == "policy=force_sim: SIM failed, redialing" ||
            l.msg.compare(0, 43, "license pending: SIM TCP failed, redialing SIM") == 0)
            p.redialLine = l.lineNo;
        std::string to;
        if (arteryStateTransition(l, nullptr, &to)) {
            finish(p);
            p.state = to; p.transitionTime = l.t; p.transitionLine = l.lineNo;
            p.mismatchLine = 0; p.conflictReported = false;
            if (to == "net_connected") p.redialLine = 0;
            if (to == "start_call") {
                p.span.start = p.span.end = l.t;
                p.span.entryLine = p.span.lastLine = l.lineNo;
                p.span.redialLine = p.redialLine;
            }
            continue;
        }
        // SDK 成功回调不能代替应用状态迁移，不能提前结束 start_call 停留。
        if (arteryLegacyConnected(l) && p.span.entryLine)
            p.span.sdkConnectedLine = l.lineNo;
        if (l.tagText() != "HEARTBEAT") continue;
        const std::string_view state = heartbeatFields(l.msg).state;
        if (state.empty()) continue;
        const bool conflict = (p.state == "net_connected" && state == "start_call") ||
                              (p.state == "start_call" && state == "net_connected");
        if (conflict && l.t - p.transitionTime >= 15 && !p.conflictReported) {
            if (p.mismatchLine && l.t - p.mismatchTime <= 180) {
                if (result.contradictoryStateEvidence.empty())
                    result.contradictoryStateEvidence = {p.transitionLine, p.mismatchLine, l.lineNo};
                p.conflictReported = true;
            } else { p.mismatchLine = l.lineNo; p.mismatchTime = l.t; }
        }
        if (state != "start_call") { finish(p); continue; }
        // 明确迁移到别的状态后出现的旧心跳只作冲突证据，不能归到新进程的停留区间。
        if (!p.state.empty() && p.state != "start_call") continue;
        if (p.span.entryLine && l.t - p.span.end > 120) finish(p);
        if (!p.span.entryLine) {
            p.span.start = l.t; p.span.entryLine = l.lineNo;
            p.span.redialLine = p.redialLine;
        }
        p.span.end = l.t; p.span.lastLine = l.lineNo; ++p.span.heartbeatCount;
    }
    for (auto& entry : progress) finish(entry.second);
    return result;
}

template <typename Lines>
static AvailabilityStats availabilityStatsImpl''')
# hardcoded prefix length corrected via find (source has two variants)
change('src/core/log_analysis.cpp','l.msg.compare(0, 43, "license pending: SIM TCP failed, redialing SIM") == 0','l.msg.find("license pending: SIM TCP failed, redialing SIM") == 0')
change('src/core/log_analysis.cpp','    return stats;\n}\n\ntemplate <typename Lines>\nstatic CellAnalysis analyzeCellsImpl', '''    const ArteryDiagnostics artery = collectArteryDiagnosticsImpl(lines);
    stats.legacyArteryEvents = artery.legacyDisconnected > 0;
    stats.arteryStateStall = !artery.startCallStalls.empty();
    stats.mixedArteryStates = !artery.contradictoryStateEvidence.empty();
    return stats;
}

template <typename Lines>
static CellAnalysis analyzeCellsImpl''')
change('src/core/log_analysis.cpp','AvailabilityStats availabilityStats(const std::vector<LogLine>& lines,',r'''ArteryDiagnostics collectArteryDiagnostics(const std::vector<LogLine>& lines) {
    return collectArteryDiagnosticsImpl(lines);
}
ArteryDiagnostics collectArteryDiagnostics(const LogView& lines) {
    return collectArteryDiagnosticsImpl(lines);
}
std::string availabilityEvidenceNote(const AvailabilityStats& stats) {
    if (!stats.evidenceLimited()) return {};
    std::string note = "证据不足：";
    if (stats.legacyArteryEvents) note += "旧版 SDK 断开回调未计入业务断网区间；";
    if (stats.arteryStateStall) note += "应用长期停留 start_call，后续监测状态不能确认；";
    if (stats.mixedArteryStates) note += "状态证据冲突，可能混入多个实例/日志流；";
    return note + "百分比仅按已识别事件计算，不能据此确认业务 100% 可用。";
}

AvailabilityStats availabilityStats(const std::vector<LogLine>& lines,''')
change('src/core/log_analysis.cpp','    const bool v2Platform = pi.plat == PLAT_MODEM_MNG_V2;\n',r'''    const bool v2Platform = pi.plat == PLAT_MODEM_MNG_V2;
    const ArteryDiagnostics artery = collectArteryDiagnosticsImpl(lines);
    auto addLineEvidence = [&](Finding& f, size_t number) {
        if (!number) return;
        auto it = std::lower_bound(lines.begin(), lines.end(), number,
            [](const auto& item, size_t n) { return lineRef(item).lineNo < n; });
        if (it != lines.end() && lineRef(*it).lineNo == number) f.ev.push_back(mkEv(lineRef(*it)));
    };
    if (!artery.startCallStalls.empty()) {
        const ArteryStateStall* longest = &artery.startCallStalls.front();
        for (const auto& s : artery.startCallStalls)
            if (s.end - s.start > longest->end - longest->start) longest = &s;
        Finding f;
        f.severity = 2; f.title = "artery 应用长期停留 start_call";
        f.detail = "【日志直证】连续心跳支持 " + std::to_string(artery.startCallStalls.size()) +
            " 段 start_call 停留，最长 " + fmtDuration(longest->end - longest->start) +
            "，" + std::to_string(longest->heartbeatCount) +
            " 条心跳。观察规则为至少 300 秒、3 条心跳且相邻间隔不超过 120 秒，非协议超时。";
        if (longest->redialLine) f.detail += " 该段前记录了 SIM TCP 失败重拨。";
        if (longest->sdkConnectedLine) f.detail += " 期间 SDK 仍报告联网；SDK 连通不代表应用恢复 net_connected。";
        f.detail += " 这是应用状态推进/后续监测异常证据，不能折算成整段业务断网。";
        f.advice = "核对重拨后的 DataCall Stop/Start 与状态门控；日志未打印门控变量，具体代码原因需结合对应固件源码确认。补充 PID、业务探测和单调时间，勿以 tcp_fail=0 证明健康。";
        addLineEvidence(f, longest->redialLine);
        addLineEvidence(f, longest->entryLine);
        addLineEvidence(f, longest->sdkConnectedLine);
        addLineEvidence(f, longest->lastLine);
        fs.push_back(std::move(f));
    }
    if (!artery.contradictoryStateEvidence.empty()) {
        Finding f;
        f.severity = 1; f.title = "artery 状态证据冲突，疑似混合实例/日志流";
        f.detail = "【日志直证】明确状态迁移后，超过 15 秒仍重复出现相反的 start_call/net_connected 心跳（180 秒内至少两次）。【推断】可能有多个实例/日志流；无 PID，无法确定实例数量或逐行归属。";
        f.advice = "按 PID/启动标识分别采集日志，并核对守护进程是否重复拉起；不要把这些心跳解释成同一实例反复迁移，也不要跨启动拼接停留时长。";
        for (size_t number : artery.contradictoryStateEvidence) addLineEvidence(f, number);
        fs.push_back(std::move(f));
    }
    if (artery.legacyDisconnected) {
        Finding f;
        f.severity = 1; f.title = "artery 旧版 SDK 断开回调 " + std::to_string(artery.legacyDisconnected) + " 次";
        f.detail = "【日志直证】Net disconnected 回调已纳入旧格式未归因计数；原始原因码不能证明是应用主动停止或 SDK 自发断开，回调区间也不等于业务中断区间。";
        f.advice = "结合对应 Net Connected、业务探测和 RX 判断恢复；未识别业务断网不意味着业务 100% 可用，概览和报告按证据不足展示。";
        for (size_t number : artery.legacyDisconnectEvidence) addLineEvidence(f, number);
        fs.push_back(std::move(f));
    }
''')
start='    if (!evDenied.empty() || !evSdkDeny.empty()) {'
end='\n    if (!evLimited.empty()) {'
p=root/'src/core/log_analysis.cpp';s=p.read_text();a=s.index(start);b=s.index(end,a)
s=s[:a]+r'''    if (!evDenied.empty()) {
        Finding f;
        f.severity = 2; f.title = "网络注册被明确拒绝(REG=3)";
        f.detail = "【源码直证】产品输出 NETWORK REJECTED/Registration Denied；这是明确拒绝证据，仍需原始 AT 响应确定具体原因。";
        f.advice = "核对 SIM/运营商签约、漫游权限与 COPS 原始响应；明确拒绝本身不能证明欠费。";
        for (size_t i = 0; i < evDenied.size() && i < 3; ++i) f.ev.push_back(mkEv(*evDenied[i]));
        fs.push_back(std::move(f));
    }
    if (!evSdkDeny.empty()) {
        Finding f;
        f.severity = 1; f.title = "SDK 注网异常(SDK DENY)";
        f.detail = "【日志直证】SDK 摘要存在 SRV!=2(FULL) 且 DENY>0；该组合表示注册/服务异常线索，不能统一提升为 REG=3 明确拒绝，更不能直接判断账户欠费。FULL 状态下的非零原因码可能是残留值。";
        f.advice = "保留 SRV/RAT/DENY 原码，结合 CEREG/COPS/CEER 与 SDK 版本核验；EG25 SDK 的 DENY=9 为无合适小区、10 为网络失败、21 为消息类型不存在或未实现；勿套用 EC200A 编码表。";
        // 原因名称仅使用有来源证据的 artery/EG25 平台，其他 SDK 保留原码。
        const auto platforms = sourceDisplayPlatforms(lines);
        for (size_t i = 0; i < evSdkDeny.size() && i < 3; ++i) {
            const MetricRow& m = *evSdkDeny[i];
            Evidence e; e.lineNo = m.lineNo; e.ts = fmtTime(m.t, "MD");
            e.text = "SDK注网摘要 SRV=" + std::to_string(m.srvVal) +
                     " RAT=" + (m.rat.empty() ? "-" : m.rat) + " DENY=" + std::to_string(m.denyVal);
            auto platform = platforms.find(sourceIdAtLine(lines, m.lineNo));
            if (platform != platforms.end() && (platform->second == PLAT_ARTERY || platform->second == PLAT_EG25)) {
                if (m.denyVal == 9) e.text += " (EG25 SDK: NO_SUITABLE_CELLS_IN_LA)";
                if (m.denyVal == 10) e.text += " (EG25 SDK: NETWORK_FAILURE)";
                if (m.denyVal == 21) e.text += " (EG25 SDK: MESSAGE_TYPE_NON_EXISTENT_OR_NOT_IMPLEMENTED)";
            }
            f.ev.push_back(std::move(e));
        }
        fs.push_back(std::move(f));
    }
''' +s[b:];p.write_text(s)
change('src/core/log_analysis.cpp','    // 才算拒绝证据；DENY=0 不臆测。两套 SDK 的 DENY 数字表不同,这里只保留原码。','    // 才作为注网异常线索；不能统一当作明确拒绝，SDK 编码表按来源区分。')
# existing start banner reset is already generic; remove redundant second clause
change('src/core/log_analysis.cpp','        if (haveSource && (l.sourceId != currentSource ||\n                           (l.fmt == FMT_SEAS && isProgramStartBanner(l.msg)))) {','        if (haveSource && l.sourceId != currentSource) {')
# do not step past explicit unknown while falling back from a future metric
change('src/core/log_analysis.cpp','                if (sourceIds[fallback] != sourceId || metrics[fallback].cellId.empty()) continue;','                if (sourceIds[fallback] != sourceId) continue;\n                if (metrics[fallback].cellId.empty()) break;')
