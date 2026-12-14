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
    # ---- voice (phase 1a step 4) ----
    voice: bool = True                        # false = typed input only
    mic_mode: str = "push_to_talk"            # push_to_talk: mic opens on hotkey/click only | wake_word: always open
    input_device: str = ""                    # "" = Windows default microphone
    output_device: str = ""                   # "" = Windows default speaker
    wake_model: str = ""                      # path to the "Elysia"/"Ely" ONNX model; "" = hotkey and click only
    wake_threshold: float = 0.5               # raise for false wakes, lower for misses (runbook)
    listen_timeout_seconds: float = 5.0       # stop listening if nobody speaks
    end_silence_ms: int = 700                 # this much silence ends what you said
    max_utterance_seconds: float = 15.0
    stt_provider: str = "whisper"             # whisper (local) | fish | groq (proposed ADR 0016)
    whisper_model: str = "base.en"            # tiny.en | base.en | small.en (bigger = better, slower)
    stt_fallback: str = "groq"                # groq | none; used only if a Groq key is stored
    stt_language: str = "en"
    fish_voice_id: str = ""                   # Fish Audio voice (reference_id); "" = Fish's default voice
    fish_tts_model: str = "s1"
    tts_provider: str = "edge"                # edge (free) | kokoro (offline) | fish (paid key) (proposed ADR 0015)
    tts_first_audio_seconds: float = 2.0      # slower than this counts as down: fall back to Edge-TTS
    edge_voice: str = "en-US-AvaNeural"
    kokoro_voice: str = "af_heart"            # offline backup voice (proposed ADR 0019)
    kokoro_speed: float = 1.0
    # ---- briefings (R-18) and the opt-in camera (ADR 0025) ----
    weather_place: str = ""                   # town for "brief me", e.g. "Jakarta"; "" = no weather
    camera_device: int = 0                    # which webcam (0 = the first); on/off is the owner's switch in the UI
    camera_away_minutes: float = 10.0         # gone at least this long before she greets you on return


# Settings with a fixed set of values (validated here, offered in the HUD's settings panel).
CHOICES: dict[str, tuple[str, ...]] = {
    "mic_mode": ("push_to_talk", "wake_word"),
    "stt_provider": ("whisper", "fish", "groq"),
    "whisper_model": ("tiny.en", "base.en", "small.en", "tiny", "base", "small"),
    "tts_provider": ("edge", "kokoro", "fish"),
}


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
    settings = Settings(**raw)
    for name, allowed in CHOICES.items():
        if getattr(settings, name) not in allowed:
            raise ConfigError(f"{path}: {name} must be one of {', '.join(allowed)}")
    if settings.stt_fallback not in ("groq", "none"):
        raise ConfigError(f"{path}: stt_fallback must be groq or none")
    if not 0.5 <= settings.kokoro_speed <= 2:
        raise ConfigError(f"{path}: kokoro_speed must be between 0.5 and 2")
    if not 0 < settings.wake_threshold < 1:
        raise ConfigError(f"{path}: wake_threshold must be between 0 and 1")
    return settings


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
