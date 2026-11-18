from pathlib import Path
root=Path(__file__).resolve().parent
def change(name,old,new):
 p=root/name;s=p.read_text();assert old in s,(name,old[:80]);p.write_text(s.replace(old,new,1))
change('src/core/log_internal.h','} // namespace dl',r'''
// artery 的历史固定文案。共享识别规则，避免时间线与计数使用不同口径。
inline bool arteryStateTransition(const LogLine& line, std::string* from = nullptr,
                                  std::string* to = nullptr) {
    if (line.fmt != FMT_SEAS || line.msg.compare(0, 7, "state: ") != 0) return false;
    const size_t arrow = line.msg.find(" -> ", 7);
    if (arrow == std::string::npos) return false;
    const std::string left = line.msg.substr(7, arrow - 7);
    const std::string right = line.msg.substr(arrow + 4);
    const auto valid = [](const std::string& value) {
        if (value.empty()) return false;
        for (char c : value) if ((c < 'a' || c > 'z') && c != '_') return false;
        return true;
    };
    if ((left != "(start)" && !valid(left)) || !valid(right)) return false;
    if (from) *from = left;
    if (to) *to = right;
    return true;
}
inline bool arteryLegacyConnected(const LogLine& line) {
    return line.fmt == FMT_SEAS && line.msg == "Net Connected";
}
inline bool arteryLegacyDisconnected(const LogLine& line) {
    const std::string prefix = "Net disconnected, and reason code 0x";
    if (line.fmt != FMT_SEAS || line.msg.compare(0, prefix.size(), prefix) != 0 ||
        line.msg.size() == prefix.size()) return false;
    for (size_t i = prefix.size(); i < line.msg.size(); ++i)
        if (!std::isxdigit(static_cast<unsigned char>(line.msg[i]))) return false;
    return true;
}

} // namespace dl''')
change('src/core/log_parser.cpp','    splitTag(line.substr(p), L);   // 消息内可再带 [TAG](实证:[INIT]/[HEARTBEAT]/[ROAMLINK]/[ZERO ADDR])\n    return true;', '''    splitTag(line.substr(p), L);   // 消息内可再带 [TAG](实证:[INIT]/[HEARTBEAT]/[ROAMLINK]/[ZERO ADDR])
    // 旧版 artery 的 INFO 状态/回调没有内嵌标签，正文保持原样，只补语义标签。
    if (L.tagText().empty()) {
        if (arteryStateTransition(L)) L.setTag("STATE");
        else if (arteryLegacyConnected(L) || arteryLegacyDisconnected(L)) L.setTag("SDK");
    }
    return true;''')
change('src/core/log_types.h','// 多来源日志的实际观测窗口。', '''// artery 应用状态停留与 SDK 事件分别保存；停留区间不是业务断网时长。
struct ArteryStateStall {
    long long start = 0, end = 0;
    size_t entryLine = 0, lastLine = 0, redialLine = 0, sdkConnectedLine = 0;
    size_t heartbeatCount = 0;
};
struct ArteryDiagnostics {
    std::vector<ArteryStateStall> startCallStalls;
    std::vector<size_t> legacyDisconnectEvidence;
    std::vector<size_t> contradictoryStateEvidence;
    size_t legacyDisconnected = 0;
};

// 多来源日志的实际观测窗口。''')
change('src/core/log_types.h','    bool fullValid() const {', '''    // 百分比仍是“已识别事件”口径；以下证据缺口禁止把数值标成业务正常。
    bool legacyArteryEvents = false, arteryStateStall = false, mixedArteryStates = false;
    bool evidenceLimited() const {
        return legacyArteryEvents || arteryStateStall || mixedArteryStates;
    }
    bool fullValid() const {''')
change('src/core/log_analysis.h','// ---- 分析 ----','''// ---- 分析 ----
ArteryDiagnostics collectArteryDiagnostics(const std::vector<LogLine>& lines);
ArteryDiagnostics collectArteryDiagnostics(const LogView& lines);
std::string availabilityEvidenceNote(const AvailabilityStats& stats);''')
change('src/core/log_analysis.cpp','        if (line.msg.find("DataCall disconnected") == std::string::npos) continue;','        if (line.msg.find("DataCall disconnected") == std::string::npos &&\n            !arteryLegacyDisconnected(line)) continue;')
change('src/core/log_analysis.cpp','!equalsIgnoreCase("N/A") &&','!equalsIgnoreCase("N/A") && !equalsIgnoreCase("NA") &&')
change('src/core/log_analysis.cpp','        if (metric.cellId.empty()) continue;','''        if (metric.cellId.empty()) {
            // 未知小区终止连续观测，不能拼出 A→未知→B 的确定切换/乒乓。
            previousCell.clear(); cellBeforePrevious.clear(); previousSwitchTime = 0;
            continue;
        }
        if (!previousCell.empty() && (metric.t < previousTime || metric.t - previousTime > 600)) {
            previousCell.clear(); cellBeforePrevious.clear(); previousSwitchTime = 0;
        }''')
change('src/core/log_analysis.cpp','            if (!metrics[metricCursor].cellId.empty()) latestMetric[sourceIds[metricCursor]] = metricCursor;','''            if (!metrics[metricCursor].cellId.empty()) latestMetric[sourceIds[metricCursor]] = metricCursor;
            else latestMetric.erase(sourceIds[metricCursor]);''')
change('src/core/log_analysis.cpp','        if (haveSource && l.sourceId != currentSource) {','''        if (haveSource && (l.sourceId != currentSource ||
                           (l.fmt == FMT_SEAS && isProgramStartBanner(l.msg)))) {''')
