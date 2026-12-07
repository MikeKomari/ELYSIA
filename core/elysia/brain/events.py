"""Turn Claude Code's stream-json output lines into a few typed events ELYSIA cares about.

Everything else in the stream (status, summaries, partial message bookkeeping) is ignored, so new
event types in future Claude Code releases don't break the parser.
"""
from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from typing import Any

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class SessionStarted:
    session_id: str
    tools: tuple[str, ...] = ()


@dataclass(frozen=True)
class TextDelta:
    text: str


@dataclass(frozen=True)
class ToolCall:
    id: str
    name: str
    input: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class ToolDone:
    tool_use_id: str
    is_error: bool


@dataclass(frozen=True)
class TodoUpdate:
    todos: tuple[dict[str, Any], ...]


@dataclass(frozen=True)
class RateLimit:
    status: str                    # allowed | allowed_warning | rejected
    five_hour_utilization: float | None
    resets_at: int | None          # unix seconds of the window that matters most


@dataclass(frozen=True)
class TurnResult:
    text: str
    is_error: bool
    subtype: str
    duration_ms: int | None = None
    peak_rss_mib: float | None = None
    session_id: str | None = None


BrainEvent = SessionStarted | TextDelta | ToolCall | ToolDone | TodoUpdate | RateLimit | TurnResult


def parse_line(line: str | bytes) -> list[BrainEvent]:
    line = line.decode("utf-8", errors="replace") if isinstance(line, bytes) else line
    line = line.strip()
    if not line:
        return []
    try:
        d = json.loads(line)
    except json.JSONDecodeError:
        log.debug("non-JSON line from claude: %.200s", line)
        return []
    if not isinstance(d, dict):
        return []
    t = d.get("type")

    if t == "system" and d.get("subtype") == "init":
        return [SessionStarted(str(d.get("session_id", "")), tuple(d.get("tools") or ()))]

    if t == "stream_event":
        ev = d.get("event") or {}
        delta = ev.get("delta") or {}
        if ev.get("type") == "content_block_delta" and delta.get("type") == "text_delta" and d.get("parent_tool_use_id") is None:
            return [TextDelta(str(delta.get("text", "")))]
        return []

    if t == "assistant" and d.get("parent_tool_use_id") is None:
        out: list[BrainEvent] = []
        for block in (d.get("message") or {}).get("content") or []:
            if block.get("type") != "tool_use":
                continue
            name, inp = str(block.get("name", "")), block.get("input") or {}
            if name == "TodoWrite":
                out.append(TodoUpdate(tuple(inp.get("todos") or ())))
            else:
                out.append(ToolCall(str(block.get("id", "")), name, inp))
        return out

    if t == "user":
        out = []
        content = (d.get("message") or {}).get("content")
        if isinstance(content, list):
            for block in content:
                if isinstance(block, dict) and block.get("type") == "tool_result":
                    out.append(ToolDone(str(block.get("tool_use_id", "")), bool(block.get("is_error"))))
        return out

    if t == "rate_limit_event":
        info = d.get("rate_limit_info") or {}
        five = ((info.get("unifiedWindows") or {}).get("five_hour") or {})
        return [RateLimit(str(info.get("status", "")), five.get("utilization"), info.get("resetsAt"))]

    if t == "result":
        return [TurnResult(
            text=str(d.get("result") or ""),
            is_error=bool(d.get("is_error")),
            subtype=str(d.get("subtype", "")),
            duration_ms=d.get("duration_ms"),
            peak_rss_mib=d.get("process_peak_rss_mib"),
            session_id=d.get("session_id"),
        )]
    return []
