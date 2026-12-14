"""Message shapes for the core <-> signet UI link. Contract: docs/api/ui-events.asyncapi.yaml (v1)."""
from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from typing import Any

VERSION = 1
STATES = ("boot", "idle", "listening", "thinking", "speaking", "error")
MODES = ("compact", "hud")
TASK_STATUSES = ("pending", "running", "done", "blocked")
INBOUND_TYPES = ("activate", "cancel", "set_mode", "text_input", "get_settings", "set_settings", "poke",
                 "set_mic", "set_camera")
TOUCH_AREAS = ("head", "hair", "cheek", "hands")
MAX_SETTING_CHANGES = 10
MAX_INBOUND_BYTES = 8 * 1024
MAX_TEXT = 2000


class ProtocolError(ValueError):
    pass


def envelope(type_: str, **fields: Any) -> dict[str, Any]:
    return {
        "v": VERSION,
        "type": type_,
        "id": str(uuid.uuid4()),
        "ts": datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
        **fields,
    }


def state(s: str, reason: str | None = None) -> dict[str, Any]:
    if s not in STATES:
        raise ProtocolError(f"bad state {s!r}")
    msg = envelope("state", state=s)
    if reason:
        msg["reason"] = reason[:120]
    return msg


def level(l: float) -> dict[str, Any]:
    return envelope("level", l=round(min(1.0, max(0.0, float(l))), 3))


def subtitle(turn_id: str, who: str, text: str, final: bool) -> dict[str, Any]:
    if who not in ("user", "elysia"):
        raise ProtocolError(f"bad speaker {who!r}")
    return envelope("subtitle", turn_id=turn_id, who=who, text=text[:MAX_TEXT], final=bool(final))


def task(task_id: str, title: str, status: str) -> dict[str, Any]:
    if status not in TASK_STATUSES:
        raise ProtocolError(f"bad task status {status!r}")
    return envelope("task", task_id=task_id, title=title[:80], status=status)


def emote(name: str) -> dict[str, Any]:
    from ..emotions import EMOTIONS
    if name not in EMOTIONS:
        raise ProtocolError(f"bad emotion {name!r}")
    return envelope("emote", name=name)


def mic(muted: bool) -> dict[str, Any]:
    return envelope("mic", muted=bool(muted))


def camera(on: bool, available: bool, reason: str | None = None) -> dict[str, Any]:
    msg = envelope("camera", on=bool(on), available=bool(available))
    if reason:
        msg["reason"] = reason[:160]
    return msg


def mode(m: str) -> dict[str, Any]:
    if m not in MODES:
        raise ProtocolError(f"bad mode {m!r}")
    return envelope("mode", mode=m)


def settings(values: dict[str, Any], choices: dict[str, list[Any]], keys: dict[str, bool], speech_out: bool,
             restart_required: bool, saved: bool = False, error: str | None = None) -> dict[str, Any]:
    msg = envelope("settings", values=values, choices=choices, keys=keys, speech_out=bool(speech_out),
                   restart_required=bool(restart_required), saved=bool(saved))
    if error:
        msg["error"] = error[:200]
    return msg


def parse_inbound(raw: str | bytes) -> dict[str, Any]:
    """Validate one message from the UI. Unknown types raise ProtocolError (caller logs and ignores)."""
    if isinstance(raw, bytes):
        raw = raw.decode("utf-8", errors="strict")
    if len(raw.encode("utf-8")) > MAX_INBOUND_BYTES:
        raise ProtocolError("message too large")
    try:
        msg = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ProtocolError("not JSON") from exc
    if not isinstance(msg, dict):
        raise ProtocolError("not an object")
    if msg.get("v") != VERSION:
        raise ProtocolError(f"unsupported version {msg.get('v')!r}")
    t = msg.get("type")
    if t not in INBOUND_TYPES:
        raise ProtocolError(f"unknown type {t!r}")
    if t == "set_mode" and msg.get("mode") not in MODES:
        raise ProtocolError("set_mode needs mode compact|hud")
    if t == "set_settings":
        values = msg.get("values")
        if not isinstance(values, dict) or not 0 < len(values) <= MAX_SETTING_CHANGES:
            raise ProtocolError(f"set_settings needs 1-{MAX_SETTING_CHANGES} values")
    if t == "poke" and msg.get("area") not in TOUCH_AREAS:
        raise ProtocolError("poke needs area head|hair|cheek|hands")
    if t == "set_mic" and not isinstance(msg.get("muted"), bool):
        raise ProtocolError("set_mic needs muted true|false")
    if t == "set_camera" and not isinstance(msg.get("on"), bool):
        raise ProtocolError("set_camera needs on true|false")
    if t == "text_input":
        text = msg.get("text")
        if not isinstance(text, str) or not text.strip() or len(text) > MAX_TEXT:
            raise ProtocolError("text_input needs 1-2000 characters of text")
    return msg
