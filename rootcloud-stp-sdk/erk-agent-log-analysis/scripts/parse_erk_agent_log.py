#!/usr/bin/env python3
"""Report CAN, TCP/MQTT, system, and storage samples from an erk-agent log."""

import argparse
import json
import re
import sys
from bisect import bisect_left, bisect_right
from datetime import datetime
from itertools import islice
from pathlib import Path

ANSI = re.compile(r"\x1b\[[0-9;]*m")
CPU_PART = re.compile(r"([0-9.]+)\s+(usr|sys|nic|idle|io|irq|sirq)")
DISK_LINE = re.compile(r"^(.*?),\s*(\S+),\s*(\S+),\s*(\S+),\s*([0-9.]+)%,\s*(.*)$")
MEM_TEXT = re.compile(r"^\s*([0-9.]+)\s*([A-Za-z]*)\s*$")
CPU_NAMES = ("usr", "sys", "nic", "idle", "io", "irq", "sirq")
TS = re.compile(r"(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}\.\d{3})")
MARKERS = (
    ("can", re.compile(r"task_counter \(scp-adapter\.c:\d+\) -")),
    ("link", re.compile(r"main \(main\.c:\d+\) -")),
    ("storage", re.compile(r"task_counter \(scp-raw-data-filter\.c:\d+\) -")),
)

CAN_CUMULATIVE = (
    "can_msg_pkt_received",
    "can_msg_pkt_raw_received",
    "can_msg_received",
    "can_msg_ignored",
    "can_msg_handled",
    "can_msg_dropped",
    "can_msg_mismatched",
    "can_msg_queue_dropped",
    "dbc_signal_parsed",
    "dbc_signal_ignored",
)
CAN_GAUGE = ("can_msg_queue_size1", "can_msg_queue_size2")
CAN_PS = (
    "can_msg_received_ps",
    "can_msg_pkt_received_ps",
    "can_msg_handled_ps",
    "can_msg_dropped_ps",
    "can_msg_ignored_ps",
    "can_msg_mismatched_ps",
    "can_msg_queue_dropped_ps",
)
CAN_FIELDS = frozenset((*CAN_CUMULATIVE, *CAN_GAUGE, *CAN_PS, "can_bus"))

TCP_CUMULATIVE = (
    "tcp_connecting",
    "tcp_connect_failed",
    "tcp_connected",
    "tcp_reconnected",
    "tcp_disconnect",
    "tcp_error",
)
TCP_RATE = ("tcp_cps", "tcp_bps", "tcp_rps", "tcp_pps")

MQTT_CUMULATIVE = (
    "mqtt_connecting",
    "mqtt_connect_ack",
    "mqtt_connect_ack_failed",
    "mqtt_disconnect",
    "mqtt_published",
    "mqtt_published_bytes",
    "mqtt_publish_ack",
    "mqtt_publish_rec",
    "mqtt_publish_rel",
    "mqtt_publish_comp",
    "mqtt_subscribed",
    "mqtt_subscribe_ack",
    "mqtt_subscribe_recv",
    "mqtt_subscribe_recv_bytes",
    "mqtt_unsubscribe",
    "mqtt_unsubscribe_ack",
    "mqtt_ping_req",
    "mqtt_ping_resp",
    "mqtt_error",
)
MQTT_RATE = ("mqtt_publish_ps", "mqtt_connect_ps")

STORAGE_GAUGE = (
    "current_list_size",
    "current_filterable_list_size",
    "current_memory_size_bytes",
)
WRITE_CUMULATIVE = (
    "recv_list_size",
    "recv_filterable_list_size",
    "write_list_size",
    "write_bytes",
)
UPLOAD_CUMULATIVE = (
    "total_uploaded_files",
    "already_uploaded_files",
    "failed_uploaded_files",
    "retry_upload",
)
UPLOAD_GAUGE = (
    "total_upload_bytes",
    "uploaded_bytes",
    "remaining_upload_files",
)
RESET_COUNTERS = {
    "can": ((None, CAN_CUMULATIVE),),
    "link": (("tcp", TCP_CUMULATIVE), ("mqtt", MQTT_CUMULATIVE)),
    "storage": (("write_info", WRITE_CUMULATIVE), ("upload_info", UPLOAD_CUMULATIVE)),
}


def extract_json(text, start):
    depth = 0
    in_str = False
    esc = False
    for i in range(start, len(text)):
        c = text[i]
        if in_str:
            if esc:
                esc = False
            elif c == "\\":
                esc = True
            elif c == '"':
                in_str = False
            continue
        if c == '"':
            in_str = True
        elif c == "{":
            depth += 1
        elif c == "}":
            depth -= 1
            if depth == 0:
                blob = text[start : i + 1]
                try:
                    return json.loads(blob), i + 1
                except json.JSONDecodeError:
                    return None, i + 1
    return None, start


def read_samples(path: Path):
    if not path.is_file():
        return []
    try:
        with path.open("rb") as stream:
            prefix = stream.read(4096)
            if b"\x00" in prefix:
                return []
            raw = prefix + stream.read()
    except OSError:
        return []
    return parse_samples(ANSI.sub("", raw.decode("utf-8", errors="replace")))


def resolve_log(raw: Path):
    if raw.is_dir():
        preferred = raw / "erk-agent.log"
        samples = read_samples(preferred)
        if samples:
            return preferred, "", samples
        match = None
        for path in sorted(raw.glob("*.log")):
            if path == preferred:
                continue
            samples = read_samples(path)
            if samples:
                if match is not None:
                    break
                match = path, "", samples
        else:
            if match is not None:
                return match
        raise SystemExit(f"目录里没有唯一的 erk-agent 文本日志: {raw}")
    samples = read_samples(raw)
    if samples:
        return raw, "", samples
    for candidate in dict.fromkeys((raw.parent / "erk-agent.log", raw.with_suffix(".log"))):
        if candidate == raw:
            continue
        samples = read_samples(candidate)
        if samples:
            note = f"给定路径没有可解析的计数，已改分析同目录文件: {candidate}"
            return candidate, note, samples
    raise SystemExit(f"在给定路径及候选日志中未找到可解析的 erk-agent 采样: {raw}")


def parse_samples(text):
    found = []
    for kind, pattern in MARKERS:
        for match in pattern.finditer(text):
            brace = text.find("{", match.end())
            if brace < 0 or brace - match.end() > 8:
                continue
            line_start = text.rfind("\n", 0, match.start()) + 1
            ts_match = TS.search(text[line_start:match.start()])
            if not ts_match:
                continue
            data, _ = extract_json(text, brace)
            if not isinstance(data, dict):
                continue
            if kind == "link" and not any(key in data for key in ("tcp", "mqtt", "system", "app")):
                continue
            if kind == "storage" and not any(key in data for key in ("write_info", "upload_info", "perf(us)")):
                continue
            if kind == "can" and CAN_FIELDS.isdisjoint(data):
                continue
            found.append(
                (
                    datetime.strptime(ts_match.group(1), "%Y-%m-%d %H:%M:%S.%f"),
                    kind,
                    data,
                )
            )
    found.sort(key=lambda item: item[0])
    return found


def num(data, key):
    value = data.get(key)
    return value if type(value) in (int, float) else None


def measurements(samples, getter):
    return [(sample[0], value) for sample in samples if (value := getter(sample)) is not None]


def counter_dropped(readings):
    return any(after < before for (_, before), (_, after) in zip(readings, islice(readings, 1, None)))


def change_of(readings):
    if len(readings) < 2 or counter_dropped(readings):
        return None
    return readings[-1][1] - readings[0][1]


def delta(samples, getter):
    return change_of(measurements(samples, getter))


def fmt_ts(ts):
    return ts.strftime("%Y-%m-%d %H:%M:%S.%f")[:-3]


def fmt_num(value, precision=None):
    if value is None:
        return "—"
    if precision is not None:
        return f"{value:.{precision}f}"
    if isinstance(value, float):
        return f"{value:.4f}".rstrip("0").rstrip(".")
    return str(value)


def avg_per_sec(readings, change):
    if change is None:
        return None
    dt = (readings[-1][0] - readings[0][0]).total_seconds()
    if dt <= 0:
        return None
    return change / dt


def table(headers, rows):
    lines = ["| " + " | ".join(headers) + " |", "| " + " | ".join("---" for _ in headers) + " |"]
    for row in rows:
        lines.append("| " + " | ".join(str(cell) for cell in row) + " |")
    return "\n".join(lines)


def cumulative_rows(samples, block_getter, keys):
    rows = []
    notes = []
    for key in keys:
        readings = measurements(samples, lambda sample: num(block_getter(sample), key))
        if not readings:
            continue
        change = change_of(readings)
        rate = avg_per_sec(readings, change)
        rate_cell = "—" if rate is None else f"{rate:.4f}/s"
        rows.append((key, fmt_num(readings[0][1]), fmt_num(readings[-1][1]), fmt_num(change), rate_cell))
        if counter_dropped(readings):
            notes.append(f"{key} 在本段内下降，计数被重置或进程重启过，不能把段尾减段首当成增量。")
    return rows, notes


def gauge_rows(samples, block_getter, keys):
    rows = []
    for key in keys:
        readings = measurements(samples, lambda sample: num(block_getter(sample), key))
        if not readings:
            continue
        peak_at, peak = max(readings, key=lambda item: item[1])
        rows.append((key, fmt_num(readings[0][1]), fmt_num(readings[-1][1]), fmt_num(peak), fmt_ts(peak_at)))
    return rows


def rate_rows(samples, block_getter, keys):
    rows = []
    for key in keys:
        readings = measurements(samples, lambda sample: num(block_getter(sample), key))
        if not readings:
            continue
        peak_at, peak = max(readings, key=lambda item: item[1])
        rows.append((key, fmt_num(peak), fmt_ts(peak_at), sum(value > 0 for _, value in readings), len(readings)))
    return rows


def startup_window(now, startup, previous, first_time):
    if previous is not None and startup == previous[1]:
        return None
    try:
        started_at = datetime.fromisoformat(startup)
    except ValueError:
        return (previous[0], now) if previous is not None else None
    since = previous[0] if previous is not None else first_time
    if started_at.tzinfo is None and since < started_at <= now:
        return started_at, started_at
    # The SDK derives startup from wall time and elapsed time on each sample.
    return None


def reset_counters(kind, data):
    for block, keys in RESET_COUNTERS[kind]:
        values = data if block is None else data.get(block) or {}
        for key in keys:
            yield (kind, block, key), num(values, key)
    if kind == "storage":
        yield (kind, "upload_info", "total_uploaded_files_bytes"), upload_traffic_kib(data)


def split_segments(samples):
    windows = []
    previous_startup = None
    previous_counters = {}
    for time, kind, data in samples:
        if kind == "link":
            startup = (data.get("app") or {}).get("startup_time")
            if isinstance(startup, str) and startup:
                window = startup_window(time, startup, previous_startup, samples[0][0])
                if window is not None:
                    windows.append(window)
                previous_startup = time, startup
        for identity, value in reset_counters(kind, data):
            if value is None:
                continue
            previous = previous_counters.get(identity)
            if previous is not None and value < previous[1]:
                windows.append((previous[0], time))
            previous_counters[identity] = time, value

    # A cut inside overlapping windows can explain drops from multiple sources.
    cuts = []
    for since, until in sorted(windows, key=lambda window: window[1]):
        if not cuts or cuts[-1][1] < since or (cuts[-1][1] == since < until):
            cuts.append((since, until))
        else:
            earlier_since, earlier_cut = cuts[-1]
            cuts[-1] = max(since, earlier_since), earlier_cut

    times = [sample[0] for sample in samples]
    segments = []
    start = 0
    for since, until in cuts:
        stop = bisect_left(times, until, start)
        if stop == start:
            continue
        trusted_stop = bisect_right(times, since, start, stop)
        segments.append((samples[start:trusted_stop], samples[trusted_stop:stop]))
        start = stop
    if start < len(samples):
        segments.append((samples[start:], []))
    return segments


def system_of(sample):
    return sample[2].get("system") or {}


def cpu_parts(sample):
    text = ((system_of(sample).get("CPU") or {}).get("CPU(%)")) or ""
    return {name: float(value) for value, name in CPU_PART.findall(text)}


def size_kib(text):
    match = MEM_TEXT.match(str(text))
    if not match:
        return None
    value = float(match.group(1))
    unit = match.group(2).lower()
    scale = {"": 1, "b": 1 / 1024, "kb": 1, "mb": 1024, "gb": 1024 * 1024}.get(unit)
    if scale is None:
        return None
    return value * scale


def upload_traffic_kib(data):
    return size_kib((data.get("upload_info") or {}).get("total_uploaded_files_bytes"))


def disk_map(sample):
    mounted = (system_of(sample).get("disk") or {}).get("mounted") or []
    found = {}
    for line in mounted:
        match = DISK_LINE.match(str(line).strip())
        if not match:
            continue
        found[match.group(6)] = {
            "device": match.group(1),
            "size": match.group(2),
            "used": match.group(3),
            "avail": match.group(4),
            "pct": float(match.group(5)),
        }
    return found


def load_value(sample, key):
    raw = (system_of(sample).get("avg_load") or {}).get(key)
    try:
        return float(raw)
    except (TypeError, ValueError):
        return None


def system_restarts(samples):
    readings = measurements(samples, lambda sample: num(system_of(sample), "uptime"))
    return [
        f"异常：uptime 从 {fmt_num(before)}s 降到 {fmt_num(after)}s（{fmt_ts(time)}），系统重启过。"
        for (_, before), (time, after) in zip(readings, islice(readings, 1, None))
        if after < before
    ]


def system_notes(link):
    """Return conclusion, attention lines, and markdown body for system gauges."""
    usable = [sample for sample in link if system_of(sample)]
    if not usable:
        return "系统：日志中没有 system。", [], ["无采样。"]
    body = []
    flags = []
    last_sys = system_of(usable[-1])
    cores = num(last_sys.get("CPU") or {}, "cores")
    cpu_last = cpu_parts(usable[-1])
    body.append(f"段尾 CPU 原文：`{((last_sys.get('CPU') or {}).get('CPU(%)')) or ''}`，核数 {fmt_num(cores)}。")
    body.append("")
    cpu_rows = []
    for name in CPU_NAMES:
        readings = measurements(usable, lambda sample: cpu_parts(sample).get(name))
        if not readings:
            continue
        low_at, low = min(readings, key=lambda item: item[1])
        peak_at, peak = max(readings, key=lambda item: item[1])
        cpu_rows.append((
            name, fmt_num(readings[0][1], 1), fmt_num(readings[-1][1], 1),
            fmt_num(low, 1), fmt_ts(low_at), fmt_num(peak, 1), fmt_ts(peak_at),
        ))
        if name == "idle" and low < 20:
            flags.append(f"关注：CPU idle 最低 {low:.1f}%，低于 20%。")
    body.append(table(("项", "段首", "段尾", "最低", "最低时间", "最高", "最高时间"), cpu_rows))

    body += ["", "平均负载：", ""]
    load_rows = []
    for key in ("1min", "5min", "15min"):
        readings = measurements(usable, lambda sample: load_value(sample, key))
        if not readings:
            continue
        _, low = min(readings, key=lambda item: item[1])
        peak_at, peak = max(readings, key=lambda item: item[1])
        load_rows.append((
            key, fmt_num(readings[0][1], 4), fmt_num(readings[-1][1], 4),
            fmt_num(low, 4), fmt_num(peak, 4), fmt_ts(peak_at),
        ))
        if key == "1min" and cores and peak > cores:
            flags.append(f"关注：1 分钟负载最高 {peak:.4f}，大于核数 {fmt_num(cores)}，出现在 {fmt_ts(peak_at)}。")
    body.append(table(("窗口", "段首", "段尾", "最低", "最高", "最高时间"), load_rows))

    def mem_text(sample, key):
        return str((system_of(sample).get("memory") or {}).get(key, ""))

    body += ["", "内存：", ""]
    mem_rows = []
    for key in ("total_ram", "free_ram", "shared_ram", "buffer_ram", "total_swap", "free_swap"):
        mem_rows.append((key, mem_text(usable[0], key), mem_text(usable[-1], key)))
    body.append(table(("字段", "段首", "段尾"), mem_rows))
    ratios = []
    for sample in usable:
        total = size_kib(mem_text(sample, "total_ram"))
        free = size_kib(mem_text(sample, "free_ram"))
        if total and free is not None and total > 0:
            ratios.append((sample, free / total * 100))
    if ratios:
        low = min(ratios, key=lambda item: item[1])
        final_sample, final_ratio = ratios[-1]
        body += [
            "",
            f"可用内存比例最后一次采样 {final_ratio:.1f}%（{fmt_ts(final_sample[0])}），"
            f"最低 {low[1]:.1f}%（{fmt_ts(low[0][0])}）。",
            "",
        ]
        if low[1] < 10:
            flags.append(f"关注：可用内存比例最低 {low[1]:.1f}%，低于 10%。")
    if mem_text(usable[-1], "total_swap") in ("0kB", "0", "0KB", "0kb"):
        body.append("total_swap 为 0，设备没有配置 swap，不作为故障。")

    body += ["", table(
        ("字段", "段首", "段尾", "峰值", "峰值时间"),
        gauge_rows(usable, system_of, ("procs", "uptime")),
    )]
    body.append(f"设备时间段首 {system_of(usable[0]).get('time', '—')}，段尾 {last_sys.get('time', '—')}。")
    flags.extend(system_restarts(usable))

    seen = []
    for sample in usable:
        for name in disk_map(sample):
            if name not in seen:
                seen.append(name)
    body += ["", "磁盘。一行格式为 `设备, 容量, 已用, 可用, 使用率%, 挂载点`。", ""]
    disk_rows = []
    for name in seen:
        series = []
        for sample in usable:
            item = disk_map(sample).get(name)
            if item:
                series.append((sample, item))
        if not series:
            continue
        peak = max(series, key=lambda pair: pair[1]["pct"])
        last_item = series[-1][1]
        disk_rows.append(
            (
                name,
                last_item["device"],
                f"{series[0][1]['pct']:.1f}%",
                f"{last_item['pct']:.1f}%",
                f"{peak[1]['pct']:.1f}%",
                fmt_ts(peak[0][0]),
                last_item["size"],
                last_item["used"],
                last_item["avail"],
            )
        )
        if peak[1]["pct"] >= 90:
            flags.append(f"异常：{name} 使用率最高 {peak[1]['pct']:.1f}%，达到 90%。")
        elif peak[1]["pct"] >= 80:
            flags.append(f"关注：{name} 使用率最高 {peak[1]['pct']:.1f}%，达到 80%。")
    body.append(
        table(("挂载点", "设备", "段首使用率", "段尾使用率", "最高使用率", "最高时间", "段尾容量", "段尾已用", "段尾可用"), disk_rows)
    )
    idle_now = cpu_last.get("idle")
    idle_text = "未知" if idle_now is None else f"{idle_now:.1f}%"
    free_text = "未知"
    if ratios and ratios[-1][0] == usable[-1]:
        free_text = f"{ratios[-1][1]:.1f}%"
    uptime = num(last_sys, "uptime")
    uptime_text = "未知" if uptime is None else f"{fmt_num(uptime)}s"
    conclusion = (
        f"系统：段尾 idle {idle_text}，1 分钟负载 {fmt_num(load_value(usable[-1], '1min'), 4)}（{fmt_num(cores)} 核），"
        f"可用内存 {free_text}，uptime {uptime_text}。"
    )
    return conclusion, flags, body


def app_info(link_samples):
    apps = [sample[2]["app"] for sample in link_samples if sample[2].get("app")]
    if not apps:
        return {}
    app, last = apps[0], apps[-1]
    version = app.get("version", {})
    return {
        "version": version.get("version", ""),
        "name": version.get("name", ""),
        "startup": app.get("startup_time", ""),
        "running_first": app.get("running_time", ""),
        "running_last": last.get("running_time", ""),
    }


def channel_rows(can_samples):
    last = can_samples[-1][2]
    rows = []
    for bus in last.get("can_bus") or []:
        freqs = (bus.get("can_id_stats") or {}).get("freqs") or {}
        active = ", ".join(f"{k}:{v}" for k, v in freqs.items() if v)
        rows.append(
            (
                bus.get("channel_id", ""),
                bus.get("bus_id", ""),
                bus.get("can_id_received", ""),
                bus.get("spn_count", ""),
                active or "-",
            )
        )
    return rows


def transitions(samples, block_getter, key):
    events = []
    prev = None
    for sample in samples:
        value = num(block_getter(sample), key)
        if prev is not None and value is not None and value != prev:
            events.append((fmt_ts(sample[0]), prev, value))
        prev = value
    return events


def upload_of(sample):
    return sample[2].get("upload_info") or {}


def build_report(path: Path, note: str, samples):
    segments = split_segments(samples)
    lines = ["# erk-agent 日志分析", "", f"- 日志：`{path}`"]
    if note:
        lines.append(f"- {note}")
    lines.append("- 累计字段按分段内首尾可用采样计算。— 表示无法取得该值。")
    if len(segments) > 1:
        lines.append(f"- 检测到进程启动时间变化或累计计数下降，共 {len(segments)} 段。")
        lines.extend(f"- {event}" for event in system_restarts(samples))
    for index, (segment, uncertain) in enumerate(segments, 1):
        heading = "##"
        if len(segments) > 1:
            lines.extend(("", f"## 分段 {index}"))
            heading = "###"
        if uncertain:
            lines.extend((
                "",
                f"- 边界归属未确认：{fmt_ts(uncertain[0][0])} ~ "
                f"{fmt_ts(uncertain[-1][0])} 的 {len(uncertain)} 条采样未纳入分段统计。",
            ))
        if segment:
            lines.extend(("", *build_segment(segment, heading)))
    return "\n".join(lines) + "\n"


def build_segment(samples, heading):
    by_kind = {"can": [], "link": [], "storage": []}
    for sample in samples:
        by_kind[sample[1]].append(sample)
    lines = [
        f"{heading} 范围",
        f"- 采样时间：{fmt_ts(samples[0][0])} ~ {fmt_ts(samples[-1][0])}",
        f"- CAN 采样 {len(by_kind['can'])} 次，TCP/MQTT/系统采样 {len(by_kind['link'])} 次，本地存储采样 {len(by_kind['storage'])} 次",
    ]
    info = app_info(by_kind["link"])
    if info:
        lines.append(
            f"- 进程：{info['name']} {info['version']}，启动 {info['startup']}，"
            f"日志段首已运行 {info['running_first']}，段尾已运行 {info['running_last']}"
        )
    lines += [
        "",
        "`_ps` 为 0 只表示采样窗口的整数速率低于 1 条/秒。",
        "",
    ]

    conclusions = []
    attention = []
    got = None

    if by_kind["can"]:
        can = by_kind["can"]
        received = measurements(can, lambda s: num(s[2], "can_msg_received"))
        got = change_of(received)
        dropped = delta(can, lambda s: num(s[2], "can_msg_dropped"))
        queue_dropped = delta(can, lambda s: num(s[2], "can_msg_queue_dropped"))
        speeds = measurements(can, lambda s: num(s[2], "can_msg_received_ps"))
        peak = max((value for _, value in speeds), default=None)
        rate = avg_per_sec(received, got)
        handled = delta(can, lambda s: num(s[2], "can_msg_handled"))
        ignored = delta(can, lambda s: num(s[2], "can_msg_ignored"))
        mismatched = delta(can, lambda s: num(s[2], "can_msg_mismatched"))
        parsed = delta(can, lambda s: num(s[2], "dbc_signal_parsed"))
        parse_line = (
            f"解析：handled 增量 {fmt_num(handled)}，ignored 增量 {fmt_num(ignored)}，"
            f"dropped 增量 {fmt_num(dropped)}，mismatched 增量 {fmt_num(mismatched)}，"
            f"dbc_signal_parsed 增量 {fmt_num(parsed)}。"
        )
        if got is None:
            conclusions.append("接收数量：无法计算增量，需至少两条可比较的 CAN 累计采样。")
        elif got == 0:
            conclusions.append("接收数量：本段 can_msg_received 增量为 0，没有收到 CAN 报文。")
        else:
            conclusions.append(
                f"接收数量：本段收到 {got} 条，平均 {fmt_num(rate, 4)} 条/秒，"
                f"瞬时 can_msg_received_ps 最大 {fmt_num(peak)}。"
            )
        conclusions.append(parse_line)
        if (dropped or 0) > 0 or (queue_dropped or 0) > 0:
            attention.append(
                f"异常：CAN 丢弃增加，can_msg_dropped 增量 {fmt_num(dropped)}，"
                f"can_msg_queue_dropped 增量 {fmt_num(queue_dropped)}。"
            )
        queue_peak = max(
            (value for key in CAN_GAUGE for _, value in measurements(can, lambda s: num(s[2], key))),
            default=None,
        )
        if queue_peak:
            attention.append(f"关注：CAN 队列长度峰值 {queue_peak}。")
    else:
        conclusions.append("CAN：日志中没有 scp-adapter 的 task_counter。")

    link = by_kind["link"]
    for protocol, failed_name, extra in (
        ("tcp", "connect_failed", ()),
        ("mqtt", "connect_ack_failed", ("published", "ping_resp")),
    ):
        label = protocol.upper()
        if not any(sample[2].get(protocol) for sample in link):
            conclusions.append(f"{label}：无采样。")
            continue
        block = lambda sample: sample[2].get(protocol) or {}
        connected_key = f"{protocol}_current_connected"
        connected = num(block(link[-1]), connected_key)
        state = {0: "段尾未连接", 1: "段尾已连接"}.get(connected, "段尾连接状态未知")
        counters = {
            key: delta(link, lambda sample: num(block(sample), f"{protocol}_{key}"))
            for key in (*extra, failed_name, "error", "disconnect")
        }
        details = "，".join(f"{key} 增量 {fmt_num(value)}" for key, value in counters.items())
        conclusions.append(f"{label}：{state}。本段 {details}。")
        if connected == 0:
            attention.append(f"异常：段尾 {label} 未连接。")
        if any((counters[key] or 0) > 0 for key in (failed_name, "error", "disconnect")):
            attention.append(f"异常：本段 {label} 出现新的失败、错误或断开。")
        if any(after == 0 for _, _, after in transitions(link, block, connected_key)):
            attention.append(f"异常：{label} 当前连接在本段内掉到 0，见下方切换记录。")

    if by_kind["storage"]:
        storage = by_kind["storage"]
        write_delta = delta(storage, lambda s: num(s[2].get("write_info") or {}, "write_bytes"))
        failed = delta(storage, lambda s: num(upload_of(s), "failed_uploaded_files"))
        retry = delta(storage, lambda s: num(upload_of(s), "retry_upload"))
        remaining_last = num(upload_of(storage[-1]), "remaining_upload_files")
        finished_files = measurements(storage, lambda s: num(upload_of(s), "already_uploaded_files"))
        finished = change_of(finished_files)
        traffic = measurements(storage, lambda s: upload_traffic_kib(s[2]))
        progress = measurements(storage, lambda s: num(upload_of(s), "uploaded_bytes"))
        mem = measurements(storage, lambda s: num(s[2].get("write_info") or {}, "current_memory_size_bytes"))
        mem_max = max((value for _, value in mem), default=None)
        conclusions.append(
            f"本地存储：write_bytes 估算增量 {fmt_num(write_delta)} 字节，"
            f"标记已上传的文件增量 {fmt_num(finished)}，内存占用峰值 {fmt_num(mem_max)} 字节。"
        )
        if (failed or 0) > 0 or (retry or 0) > 0:
            attention.append(f"异常：上传失败增量 {fmt_num(failed)}，重试增量 {fmt_num(retry)}。")
        observed_upload_interval = storage[0][0] < storage[-1][0] and all(
            readings and readings[0][0] == storage[0][0] and readings[-1][0] == storage[-1][0]
            for readings in (finished_files, traffic, progress)
        )
        if (
            (remaining_last or 0) > 0 and observed_upload_interval and finished == 0
            and change_of(traffic) == 0 and len({value for _, value in progress}) == 1
        ):
            attention.append(f"关注：段尾有 {remaining_last} 个文件待上传，本段采样未观察到上传进展。")
        if (got or 0) > 0 and write_delta == 0 and len(mem) == len(storage) and mem_max == 0:
            attention.append("关注：本段收到了 CAN 报文，存储写入计数未增加，内存水位未见积压。")
    else:
        conclusions.append("本地存储：日志中没有 scp-raw-data-filter 的 task_counter。")

    system_conclusion, system_flags, system_body = system_notes(link)

    def lead(prefixes):
        return [item for item in conclusions if item.startswith(prefixes)]

    def flags_for(words):
        return [item for item in attention if any(word in item for word in words)]

    lines += [f"{heading} CAN 报文接收解析与数量", ""]
    lines += [f"- {item}" for item in lead(("接收", "解析", "CAN"))]
    lines += [f"- {item}" for item in flags_for(("CAN 丢弃", "CAN 队列"))]

    if by_kind["can"]:
        can = by_kind["can"]
        rows, notes = cumulative_rows(can, lambda s: s[2], CAN_CUMULATIVE)
        lines += ["", table(("字段", "段首", "段尾", "本段增量", "本段平均"), rows)]
        lines += ["", "采样窗口速率", ""]
        lines.append(table(("字段", "最大值", "出现时间", "大于 0 的采样", "有效采样"), rate_rows(can, lambda s: s[2], CAN_PS)))
        lines += ["", "队列长度", ""]
        lines.append(table(("字段", "段首", "段尾", "峰值", "峰值时间"), gauge_rows(can, lambda s: s[2], CAN_GAUGE)))
        channels = channel_rows(can)
        if channels:
            lines += ["", "段尾各 CAN 通道：", ""]
            lines.append(table(("channel_id", "bus_id", "can_id_received", "spn_count", "周期分布中非 0 项"), channels))
        for note in notes:
            lines += ["", note]
    else:
        lines.append("无采样。")

    lines += ["", f"{heading} MQTT 连接情况", ""]
    lines += [f"- {item}" for item in lead(("MQTT", "TCP"))]
    lines += [f"- {item}" for item in flags_for(("MQTT", "TCP"))]
    for protocol, cumulative, rates in (("mqtt", MQTT_CUMULATIVE, MQTT_RATE), ("tcp", TCP_CUMULATIVE, TCP_RATE)):
        block = lambda sample: sample[2].get(protocol) or {}
        if not any(block(sample) for sample in link):
            continue
        lines += ["", f"{heading}# {protocol.upper()}", ""]
        rows, notes = cumulative_rows(link, block, cumulative)
        lines.append(table(("字段", "段首", "段尾", "本段增量", "本段平均"), rows))
        connected_key = f"{protocol}_current_connected"
        lines += ["", table(
            ("字段", "段首", "段尾", "峰值", "峰值时间"),
            gauge_rows(link, block, (connected_key, f"{protocol}_conn_time")),
        )]
        lines += ["", table(
            ("字段", "最大值", "出现时间", "大于 0 的采样", "有效采样"),
            rate_rows(link, block, rates),
        )]
        events = transitions(link, block, connected_key)
        if events:
            lines += ["", f"`{connected_key}` 变化", ""]
            for ts, prev, value in events:
                lines.append(f"- {ts}，{prev} → {value}")
        for note in notes:
            lines += ["", note]

    lines += ["", f"{heading} 系统资源使用情况", ""]
    lines.append(f"- {system_conclusion}")
    lines += [f"- {item}" for item in system_flags]
    lines += [""]
    lines.extend(system_body)

    lines += ["", f"{heading} CAN 报文存储情况", ""]
    lines += [f"- {item}" for item in lead(("本地存储",))]
    lines += [f"- {item}" for item in flags_for(("上传", "落盘", "存储"))]
    if by_kind["storage"]:
        storage = by_kind["storage"]
        write_block = lambda s: s[2].get("write_info") or {}
        perf_block = lambda s: s[2].get("perf(us)") or {}
        lines += ["", "缓存水位"]
        lines += ["", table(("字段", "段首", "段尾", "峰值", "峰值时间"), gauge_rows(storage, write_block, STORAGE_GAUGE)), ""]
        rows, notes = cumulative_rows(storage, write_block, WRITE_CUMULATIVE)
        upload_rows, upload_notes = cumulative_rows(storage, upload_of, UPLOAD_CUMULATIVE)
        lines.append(table(("字段", "段首", "段尾", "本段增量", "本段平均"), rows + upload_rows))
        lines += ["", "当前文件上传进度与待上传数量", ""]
        lines.append(table(
            ("字段", "段首", "段尾", "峰值", "峰值时间"),
            gauge_rows(storage, upload_of, UPLOAD_GAUGE),
        ))
        upload_text = []
        for key in ("total_uploaded_files_bytes", "upload_file_speed"):
            readings = measurements(storage, lambda sample: upload_of(sample).get(key))
            if readings:
                upload_text.append((key, readings[0][1], readings[-1][1]))
        if upload_text:
            lines += ["", table(("字段", "段首", "段尾"), upload_text)]
        perf_rows = gauge_rows(storage, perf_block, ("raw_data_filter_run",))
        lines += ["", "`raw_data_filter_run` 单位是微秒。", "", table(("字段", "段首", "段尾", "峰值", "峰值时间"), perf_rows)]
        for note in notes + upload_notes:
            lines += ["", note]
    else:
        lines.append("无采样。")

    return lines


def main():
    parser = argparse.ArgumentParser(description="分析 erk-agent 日志中的 CAN、TCP/MQTT、系统资源和本地存储")
    parser.add_argument("log", help="erk-agent.log、其所在目录，或同目录下的 erk-agent 程序文件")
    args = parser.parse_args()
    path, note, samples = resolve_log(Path(args.log))
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stdout.write(build_report(path, note, samples))


if __name__ == "__main__":
    main()
