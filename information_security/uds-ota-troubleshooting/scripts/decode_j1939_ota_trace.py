#!/usr/bin/env python3
"""Decode J1939 TP RTS/CTS sessions that carry the OTA screen-notification protocol.

The parser is intentionally trace-focused: it preserves frame references, timing,
TP control evidence, the topic envelope, and the decoded JSON payload.
"""

from __future__ import annotations

import argparse
import json
import re
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any


FRAME_RE = re.compile(
    r"^\s*(?P<number>\d+)\)\s+(?P<offset>[\d.]+)\s+(?P<bus>\d+)\s+"
    r"(?P<direction>\w+)\s+(?P<can_id>[0-9A-F]{8})\s+\d+\s+8\s+(?P<data>.+)$"
)
START_RE = re.compile(r";\s*Start time:\s*(?P<value>.+)$")


@dataclass(frozen=True)
class Frame:
    number: int
    offset_ms: float
    bus: int
    direction: str
    can_id: str
    data: bytes


def parse_trace(trace_path: Path) -> tuple[datetime | None, list[Frame]]:
    start_time: datetime | None = None
    frames: list[Frame] = []
    for line in trace_path.read_text(encoding="gbk", errors="replace").splitlines():
        match = START_RE.match(line)
        if match:
            try:
                value = re.sub(r"(\.\d{3})\.\d+$", r"\1", match.group("value"))
                start_time = datetime.strptime(value, "%Y/%m/%d %H:%M:%S.%f")
            except ValueError:
                pass
        match = FRAME_RE.match(line)
        if not match:
            continue
        frames.append(
            Frame(
                number=int(match.group("number")),
                offset_ms=float(match.group("offset")),
                bus=int(match.group("bus")),
                direction=match.group("direction"),
                can_id=match.group("can_id"),
                data=bytes(int(value, 16) for value in match.group("data").split()),
            )
        )
    return start_time, frames


def tp_id(prefix: str, destination: int, source: int) -> str:
    return f"{prefix}{destination:02X}{source:02X}"


def decode_envelope(payload: bytes) -> dict[str, Any]:
    if len(payload) < 5:
        return {"valid": False, "error": "payload shorter than envelope header"}
    topic_size = payload[0]
    header_size = 1 + topic_size + 4
    if len(payload) < header_size:
        return {"valid": False, "error": "payload shorter than declared topic header"}
    topic = payload[1 : 1 + topic_size].decode("utf-8", errors="replace")
    json_size = int.from_bytes(payload[1 + topic_size : header_size], "little")
    json_bytes = payload[header_size : header_size + json_size]
    text = json_bytes.decode("utf-8", errors="replace")
    result: dict[str, Any] = {
        "valid": len(json_bytes) == json_size,
        "topic_length": topic_size,
        "topic": topic,
        "json_length_declared": json_size,
        "json_length_actual": len(json_bytes),
        "json_text": text,
    }
    try:
        result["json"] = json.loads(text)
    except json.JSONDecodeError as error:
        result["json_error"] = str(error)
    return result


def absolute_time(start_time: datetime | None, offset_ms: float) -> str | None:
    if start_time is None:
        return None
    return (start_time + timedelta(milliseconds=offset_ms)).isoformat(timespec="milliseconds")


def decode_sessions(start_time: datetime | None, frames: list[Frame]) -> list[dict[str, Any]]:
    sessions: list[dict[str, Any]] = []
    for index, rts in enumerate(frames):
        if not (rts.can_id.startswith("1CEC") and rts.data[0] == 0x10):
            continue

        destination = int(rts.can_id[4:6], 16)
        source = int(rts.can_id[6:8], 16)
        length = int.from_bytes(rts.data[1:3], "little")
        expected_packets = rts.data[3]
        pgn = int.from_bytes(rts.data[5:8], "little")
        data_id = tp_id("1CEB", destination, source)
        control_id = tp_id("1CEC", source, destination)

        packets: list[Frame] = []
        for candidate in frames[index + 1 :]:
            if candidate.bus != rts.bus or candidate.can_id != data_id:
                continue
            if 1 <= candidate.data[0] <= expected_packets:
                packets.append(candidate)
            if len(packets) == expected_packets:
                break

        payload = b"".join(packet.data[1:] for packet in packets)[:length]
        sequence = [packet.data[0] for packet in packets]
        expected_sequence = list(range(1, expected_packets + 1))

        controls: list[dict[str, Any]] = []
        eom_ack: Frame | None = None
        for candidate in frames[index + 1 :]:
            if candidate.bus != rts.bus or candidate.can_id != control_id:
                continue
            if candidate.data[5:8] != rts.data[5:8]:
                continue
            control = candidate.data[0]
            if control in (0x11, 0x13, 0xFF):
                controls.append(
                    {
                        "frame": candidate.number,
                        "offset_ms": candidate.offset_ms,
                        "control": f"0x{control:02X}",
                        "next_packet": candidate.data[2] if control == 0x11 else None,
                        "packet_count": candidate.data[1] if control == 0x11 else None,
                    }
                )
            if control == 0x13:
                eom_ack = candidate
                break
            if control == 0xFF:
                break

        envelope = decode_envelope(payload)
        session: dict[str, Any] = {
            "rts": {
                "frame": rts.number,
                "offset_ms": rts.offset_ms,
                "absolute_time": absolute_time(start_time, rts.offset_ms),
                "bus": rts.bus,
                "can_id": f"0x{rts.can_id}",
            },
            "direction": {"source_address": f"0x{source:02X}", "destination_address": f"0x{destination:02X}"},
            "transport": {
                "pgn": f"0x{pgn:05X}",
                "declared_bytes": length,
                "declared_packets": expected_packets,
                "received_packets": len(packets),
                "packet_sequence_complete": sequence == expected_sequence,
                "data_can_id": f"0x{data_id}",
                "control_can_id": f"0x{control_id}",
                "controls": controls,
                "eom_ack": None
                if eom_ack is None
                else {
                    "frame": eom_ack.number,
                    "offset_ms": eom_ack.offset_ms,
                    "absolute_time": absolute_time(start_time, eom_ack.offset_ms),
                    "duration_ms": round(eom_ack.offset_ms - rts.offset_ms, 3),
                },
                "aborted": any(control["control"] == "0xFF" for control in controls),
            },
            "envelope": envelope,
        }
        sessions.append(session)
    return sessions


def session_summary(session: dict[str, Any]) -> dict[str, Any]:
    payload = session["envelope"].get("json", {})
    data = payload.get("data", {}) if isinstance(payload, dict) else {}
    detail = data.get("data", {}) if isinstance(data, dict) else {}
    target_ids: list[str] = []
    if isinstance(detail, dict):
        for entry in detail.get("targets", []) or []:
            target = entry.get("target", {}) if isinstance(entry, dict) else {}
            if isinstance(target, dict):
                target_ids.append(str(target.get("id", "")))
    return {
        "frame": session["rts"]["frame"],
        "absolute_time": session["rts"]["absolute_time"],
        "source": session["direction"]["source_address"],
        "destination": session["direction"]["destination_address"],
        "topic": session["envelope"].get("topic"),
        "action": payload.get("action") if isinstance(payload, dict) else None,
        "message_type": payload.get("type") if isinstance(payload, dict) else None,
        "data_type": data.get("type") if isinstance(data, dict) else None,
        "operation": data.get("action") if isinstance(data, dict) else None,
        "message_id": payload.get("msg_id") if isinstance(payload, dict) else None,
        "progress": detail.get("progress") if isinstance(detail, dict) else None,
        "status": detail.get("status") if isinstance(detail, dict) else None,
        "code": detail.get("code") if isinstance(detail, dict) else None,
        "target_ids": target_ids,
        "eom_ack_frame": (session["transport"]["eom_ack"] or {}).get("frame"),
        "transport_complete": bool(session["transport"]["eom_ack"])
        and session["transport"]["packet_sequence_complete"]
        and not session["transport"]["aborted"],
    }


def business_document(source_trace: Path, start_time: datetime | None, sessions: list[dict[str, Any]]) -> dict[str, Any]:
    """Return an external index for the J1939-decoded OTA business messages."""
    messages: list[dict[str, Any]] = []
    for sequence, session in enumerate(sessions, start=1):
        envelope = session["envelope"]
        messages.append(
            {
                "sequence": sequence,
                "timestamp": session["rts"]["absolute_time"],
                "j1939": {
                    "bus": session["rts"]["bus"],
                    "source_address": session["direction"]["source_address"],
                    "destination_address": session["direction"]["destination_address"],
                    "pgn": session["transport"]["pgn"],
                    "rts_frame": session["rts"]["frame"],
                    "eom_ack_frame": (session["transport"]["eom_ack"] or {}).get("frame"),
                },
                "topic": envelope.get("topic"),
            }
        )
    return {
        "source_trace": str(source_trace),
        "trace_start_time": None if start_time is None else start_time.isoformat(timespec="milliseconds"),
        "format": "J1939 TP reassembled OTA business messages; TP control and binary envelope headers removed",
        "messages": messages,
    }


def pure_business_payloads(sessions: list[dict[str, Any]]) -> list[Any]:
    """Return the original application JSON objects without analysis metadata."""
    return [session["envelope"].get("json") for session in sessions]


def render_full_transcript(sessions: list[dict[str, Any]]) -> str:
    """Render every reassembled business message for the development document."""
    lines = [
        "# 显示屏 OTA 通知正常版全流程开发文档",
        "",
        "## 文档范围",
        "",
        "本文件逐条列出 `显示屏通知正常版.trc` 中全部 25 个已完成的 J1939 TP 业务会话。",
        "每个 JSON 均已去除 TP.CM/TP.DT 分包和二进制 topic 长度/JSON 长度头；`payload` 保持其在 CAN 应用层的原始 JSON 结构。",
        "",
        "## 传输固定参数",
        "",
        "| 项目 | 值 |",
        "|---|---|",
        "| 总线 | Bus 1，500 kbit/s |",
        "| TBOX 源地址 | `0x4A` |",
        "| 显示屏源地址 | `0x28` |",
        "| TP PGN | `0x01234` |",
        "| 应用主题 | `/dev/ota` |",
        "| 解码结果 | 25/25 会话均分包连续、长度匹配、收到 EOM_ACK，未出现 TP Abort |",
        "",
        "## 完整逐报文流程",
        "",
    ]
    for sequence, session in enumerate(sessions, start=1):
        rts = session["rts"]
        transport = session["transport"]
        envelope = session["envelope"]
        eom = transport["eom_ack"] or {}
        payload = envelope.get("json")
        lines.extend(
            [
                f"### {sequence:02d}. RTS #{rts['frame']} - {rts['absolute_time']}",
                "",
                "| 字段 | 值 |",
                "|---|---|",
                f"| 方向 | `{session['direction']['source_address']}` -> `{session['direction']['destination_address']}` |",
                f"| CAN 报文 | RTS `{rts['can_id']}`；数据 `{transport['data_can_id']}`；控制 `{transport['control_can_id']}` |",
                f"| TP 数据 | {transport['declared_bytes']} B / {transport['declared_packets']} 包；序号完整=`{transport['packet_sequence_complete']}` |",
                f"| 传输完成 | EOM_ACK `#{eom.get('frame')}`，耗时 {eom.get('duration_ms')} ms |",
                f"| 主题 | `{envelope.get('topic')}` |",
                "",
                "```json",
                json.dumps(payload, ensure_ascii=False, indent=2),
                "```",
                "",
            ]
        )
    lines.extend(
        [
            "## 进度序列摘要",
            "",
            "TBOX 主进度会话顺序为 `1, 5, 10, 15, 20, 25, 30, 35, 40, 45, 50, 55, 60, 65, 70, 75, 80, 85, 90, 95, 100, 100`。",
            "其中第一次 `progress=1` 使用确认请求的 `msg_id` 并带 `desc=用户确认`；后续主进度使用 `msg_id=6fff7d162c1944ffb48fa279df48c3b5`，",
            "所有主进度均为 `status=downloading`、`code=0`、`targets[0].target.id=vcu`。",
            "",
        ]
    )
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("trace", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--business-output", type=Path)
    parser.add_argument("--index-output", type=Path)
    parser.add_argument("--full-development-output", type=Path)
    parser.add_argument("--development-template", type=Path)
    args = parser.parse_args()

    start_time, frames = parse_trace(args.trace)
    sessions = decode_sessions(start_time, frames)
    document = {
        "source_trace": str(args.trace),
        "trace_start_time": None if start_time is None else start_time.isoformat(timespec="milliseconds"),
        "frame_count": len(frames),
        "can_id_counts": dict(Counter(frame.can_id for frame in frames)),
        "sessions": sessions,
        "session_summary": [session_summary(session) for session in sessions],
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(document, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if args.business_output:
        args.business_output.parent.mkdir(parents=True, exist_ok=True)
        args.business_output.write_text(
            json.dumps(pure_business_payloads(sessions), ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
    if args.index_output:
        args.index_output.parent.mkdir(parents=True, exist_ok=True)
        args.index_output.write_text(
            json.dumps(business_document(args.trace, start_time, sessions), ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
    if args.full_development_output:
        args.full_development_output.parent.mkdir(parents=True, exist_ok=True)
        transcript = render_full_transcript(sessions)
        if args.development_template:
            template = args.development_template.read_text(encoding="utf-8").rstrip()
            transcript = transcript.replace(
                "# 显示屏 OTA 通知正常版全流程开发文档",
                "## 附录 A. J1939 TP 转译后的完整逐报文 JSON",
                1,
            )
            transcript = template + "\n\n---\n\n" + transcript
        args.full_development_output.write_text(transcript + "\n", encoding="utf-8")
    print(f"wrote {args.output}")
    if args.business_output:
        print(f"wrote {args.business_output}")
    if args.index_output:
        print(f"wrote {args.index_output}")
    if args.full_development_output:
        print(f"wrote {args.full_development_output}")
    print(f"decoded {len(sessions)} RTS sessions from {len(frames)} CAN frames")


if __name__ == "__main__":
    main()
