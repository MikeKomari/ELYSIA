"""Settings (settings.yaml) and the app allowlist (apps.yaml), both in the data folder.

On first run, default files are copied there so the owner can edit them.
"""
from __future__ import annotations

import logging
import shutil
from dataclasses import dataclass, field, fields
from importlib import resources
from pathlib import Path

import yaml

from . import paths

log = logging.getLogger(__name__)


class ConfigError(ValueError):
    pass


@dataclass(frozen=True)
class Settings:
    model: str = "haiku"                      # Claude Code --model for conversation
    claude_command: tuple[str, ...] = ("claude",)
    hotkey: str = "win+alt+e"                 # ADR 0005
    hotkey_fallback: str = "ctrl+shift+alt+e"
    followup_seconds: float = 6.0             # R-03 follow-up window
    conversation_idle_minutes: float = 10.0
    turn_timeout_seconds: float = 90.0        # no event from Claude for this long = hung
    ui_port: int = 0                          # 0 = pick a free port
    log_level: str = "INFO"
    extra_mcp_servers: dict = field(default_factory=dict)  # owner-reviewed only (ADR 0007)
    brain: str = "auto"                       # auto | claude | backup (ADR 0012)
    backup_base_url: str = "https://inference-api.nousresearch.com/v1"
    backup_model: str = "deepseek/deepseek-v4.1-flash"
    failover_cooldown_minutes: float = 10.0


@dataclass(frozen=True)
class AppEntry:
    name: str
    launch: str            # path, or URI such as "spotify:"
    process: str           # image name used to close it, e.g. "Spotify.exe"
    aliases: tuple[str, ...] = ()

    def matches(self, spoken: str) -> bool:
        s = normalise(spoken)
        return s == normalise(self.name) or s in {normalise(a) for a in self.aliases}


def normalise(s: str) -> str:
    return " ".join(s.lower().replace("-", " ").split())


def _ensure_default(name: str, target_dir: Path) -> Path:
    target = target_dir / name
    if not target.exists():
        with resources.as_file(resources.files("elysia.defaults") / name) as src:
            shutil.copyfile(src, target)
        log.info("created default %s", target)
    return target


def load_settings(path: Path | None = None) -> Settings:
    path = path or _ensure_default("settings.yaml", paths.data_dir())
    raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    if not isinstance(raw, dict):
        raise ConfigError(f"{path}: expected a mapping")
    known = {f.name for f in fields(Settings)}
    unknown = set(raw) - known
    if unknown:
        raise ConfigError(f"{path}: unknown settings {sorted(unknown)}")
    if raw.get("brain", "auto") not in ("auto", "claude", "backup"):
        raise ConfigError(f"{path}: brain must be auto, claude or backup")
    if "claude_command" in raw:
        cmd = raw["claude_command"]
        raw["claude_command"] = tuple([cmd] if isinstance(cmd, str) else cmd)
    return Settings(**raw)


def load_apps(path: Path | None = None) -> list[AppEntry]:
    path = path or _ensure_default("apps.yaml", paths.data_dir())
    raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    items = raw.get("apps", [])
    apps: list[AppEntry] = []
    seen: set[str] = set()
    for i, item in enumerate(items):
        try:
            entry = AppEntry(
                name=str(item["name"]),
                launch=str(item["launch"]),
                process=str(item["process"]),
                aliases=tuple(str(a) for a in item.get("aliases", [])),
            )
        except (KeyError, TypeError) as exc:
            raise ConfigError(f"{path}: apps[{i}] needs name, launch and process") from exc
        for key in (entry.name, *entry.aliases):
            k = normalise(key)
            if k in seen:
                raise ConfigError(f"{path}: '{key}' is used by more than one app")
            seen.add(k)
        apps.append(entry)
    return apps
