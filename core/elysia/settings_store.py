"""Settings the HUD's settings panel may read and change, and the safe way to save them to settings.yaml.

Only the settings in EDITABLE can be changed from the UI. Anything that starts programs or widens what
ELYSIA can do (claude_command, extra_mcp_servers, ...) stays file-only (ADR 0007).
Saving keeps the file's comments, validates the result with the normal loader, then replaces the file
atomically, so a bad value never leaves a half-written or invalid settings.yaml behind.
Changes apply when ELYSIA restarts.
"""
from __future__ import annotations

import os
import re
from collections.abc import Awaitable, Callable
from dataclasses import asdict
from pathlib import Path
from typing import Any

from . import config
from .config import ConfigError, Settings
from .ui_bridge import protocol

EDGE_VOICES = ("en-US-AvaNeural", "en-US-AnaNeural", "en-US-AriaNeural", "en-US-EmmaNeural",
               "en-US-JennyNeural", "en-GB-SoniaNeural", "en-GB-MaisieNeural", "ja-JP-NanamiNeural")
KOKORO_VOICES = ("af_heart", "af_bella", "af_nicole", "af_sky", "af_nova", "af_sarah", "bf_emma", "bf_isabella")

EDITABLE: dict[str, tuple[Any, ...]] = {
    "voice": (True, False),
    "mic_mode": config.CHOICES["mic_mode"],
    "stt_provider": config.CHOICES["stt_provider"],
    "whisper_model": config.CHOICES["whisper_model"],
    "tts_provider": config.CHOICES["tts_provider"],
    "edge_voice": EDGE_VOICES,
    "kokoro_voice": KOKORO_VOICES,
    "brain": ("auto", "claude", "backup"),
}


class SettingsChangeError(ValueError):
    pass


def values(settings: Settings) -> dict[str, Any]:
    raw = asdict(settings)
    return {k: raw[k] for k in EDITABLE}


def validate(changes: Any) -> dict[str, Any]:
    if not isinstance(changes, dict) or not changes:
        raise SettingsChangeError("nothing to change")
    clean: dict[str, Any] = {}
    for key, value in changes.items():
        if key not in EDITABLE:
            raise SettingsChangeError(f"{key} can't be changed from the UI")
        allowed = EDITABLE[key]
        # bool is checked by type: 1 == True in Python, and "1" must not pass as a bool
        ok = isinstance(value, bool) if isinstance(allowed[0], bool) else (isinstance(value, str) and value in allowed)
        if not ok:
            raise SettingsChangeError(f"{key} must be one of {', '.join(map(str, allowed))}")
        clean[key] = value
    return clean


def _yaml(value: Any) -> str:
    return ("true" if value else "false") if isinstance(value, bool) else str(value)   # allowlisted: plain tokens


def update(path: Path, changes: dict[str, Any]) -> Settings:
    """Write the changes to settings.yaml, keeping comments; returns the settings as they now are on disk."""
    clean = validate(changes)
    text = path.read_text(encoding="utf-8")
    for key, value in clean.items():
        line = re.compile(rf"^{re.escape(key)}:[ \t]*([^#\n]*?)([ \t]*#[^\n]*)?$", re.MULTILINE)
        new = f"{key}: {_yaml(value)}"
        match = line.search(text)
        if match:
            if match.group(2):   # keep the comment, in its column when it fits
                comment = match.group(2).strip()
                hash_col = match.start(2) - match.start() + len(match.group(2)) - len(match.group(2).lstrip(" \t"))
                new = f"{new.ljust(hash_col - 1)} {comment}"
            text = text[:match.start()] + new + text[match.end():]
        else:
            text = text.rstrip("\n") + f"\n{new}\n"
    tmp = path.with_name(path.name + ".new")
    tmp.write_text(text, encoding="utf-8")
    try:
        settings = config.load_settings(tmp)        # never save something the loader would refuse
    except ConfigError as exc:
        tmp.unlink(missing_ok=True)
        raise SettingsChangeError(str(exc)) from exc
    os.replace(tmp, path)                           # atomic on Windows and POSIX
    return settings


class SettingsService:
    """Answers the HUD's settings panel: shows what is saved, saves changes, says when a restart is needed."""

    def __init__(self, path: Path, active: Settings, show: Callable[[dict[str, Any]], Awaitable[None]],
                 key_status: Callable[[], dict[str, bool]], speech_out: bool):
        self.path, self.active, self.show = path, active, show
        self.key_status, self.speech_out = key_status, speech_out

    def message(self, saved: bool = False, error: str | None = None) -> dict[str, Any]:
        try:
            on_disk = config.load_settings(self.path)
        except (OSError, ConfigError):
            on_disk = self.active               # file broken by hand: show what is running
        current = values(on_disk)
        return protocol.settings(current, {k: list(v) for k, v in EDITABLE.items()}, self.key_status(),
                                 self.speech_out, restart_required=current != values(self.active),
                                 saved=saved, error=error)

    async def publish(self) -> None:
        await self.show(self.message())

    async def handle(self, msg: dict[str, Any]) -> None:
        if msg["type"] == "get_settings":
            await self.show(self.message())
            return
        try:
            update(self.path, msg["values"])
        except (SettingsChangeError, OSError) as exc:
            await self.show(self.message(error=str(exc)))
            return
        await self.show(self.message(saved=True))
