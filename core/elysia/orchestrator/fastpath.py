"""Fast path: "open Spotify" / "close WhatsApp" skips Claude entirely (lower latency, no Pro usage).

Only an exact match on the app list counts. Anything more ("open Spotify and play jazz") goes to Claude.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from ..actions.apps import AppRegistry

_PATTERN = re.compile(
    r"^(?:(?:hey|ok|okay)\s+)?(?:elysia|ely)?[\s,]*(?:please\s+|can you\s+|could you\s+)?"
    r"(?P<verb>open|launch|start|close|quit|exit)\s+(?:the\s+|my\s+)?(?P<app>.+?)"
    r"(?:\s+(?:app|application))?(?:\s+please)?[\s.!?]*$",
    re.IGNORECASE,
)
_OPEN = {"open", "launch", "start"}


@dataclass(frozen=True)
class Intent:
    action: str   # "open" | "close"
    app: str      # canonical app name


def match(text: str, registry: AppRegistry) -> Intent | None:
    m = _PATTERN.match(text.strip())
    if not m:
        return None
    app = registry.find(m.group("app"))
    if not app:
        return None
    return Intent("open" if m.group("verb").lower() in _OPEN else "close", app.name)
