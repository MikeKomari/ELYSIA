"""Build the voice parts from settings. Anything missing degrades to less voice, never to a crash.

| Missing | Result |
|---|---|
| voice extras (`pip install -e ".[voice]"`) or a microphone | typed input only |
| the chosen speech-to-text (no key, or faster-whisper not installed) | the next one available: Whisper, Groq, Fish |
| no speech-to-text at all | typed input; replies still spoken |
| Fish Audio key with `tts_provider: fish` | Edge-TTS voice |
| wake model with `mic_mode: wake_word` | push to talk (hotkey and click) |
"""
from __future__ import annotations

import asyncio
import importlib.util
import logging
from dataclasses import dataclass

from .config import Settings
from .orchestrator.core import Orchestrator
from .orchestrator.voice import VoiceConfig, VoiceLoop
from .speech import keys
from .speech.endpoint import EndpointConfig
from .speech.speaker import VoiceSpeaker
from .speech.stt import FallbackStt, FishStt, GroqStt, SpeechToText, WhisperStt
from .speech.tts import EdgeTts, FishTts, Synth

log = logging.getLogger(__name__)


@dataclass
class Voice:
    speaker: VoiceSpeaker | None
    loop: VoiceLoop | None
    notes: list[str]


def _stt(settings: Settings, fish_key: str | None, groq_key: str | None,
         whisper_installed: bool | None = None) -> SpeechToText | None:
    if whisper_installed is None:
        whisper_installed = importlib.util.find_spec("faster_whisper") is not None
    available: dict[str, SpeechToText | None] = {
        "whisper": WhisperStt(settings.whisper_model, settings.stt_language) if whisper_installed else None,
        "groq": GroqStt(groq_key, settings.stt_language) if groq_key else None,
        "fish": FishStt(fish_key, settings.stt_language) if fish_key else None,
    }
    primary = available[settings.stt_provider] or next((p for p in available.values() if p), None)
    if primary is None:
        return None
    if primary is not available[settings.stt_provider]:
        log.warning("speech-to-text %s unavailable; using %s", settings.stt_provider, primary.name)
    groq = available["groq"]
    fallback = groq if settings.stt_fallback == "groq" and groq and primary is not groq else None
    return FallbackStt(primary, fallback)


def build(settings: Settings, orch: Orchestrator, signet) -> Voice:
    notes: list[str] = []
    if not settings.voice:
        return Voice(None, None, ["voice is off in settings.yaml"])
    missing = [m for m in ("sounddevice", "numpy") if importlib.util.find_spec(m) is None]
    if missing:
        return Voice(None, None, [f"voice extras not installed ({', '.join(missing)}); typed input only. "
                                  'Install with: pip install -e ".[voice]"'])
    from .audio.devices import Microphone, Player
    from .speech.vad import make_vad

    fish_key, groq_key = keys.get("fish_api_key"), keys.get("groq_api_key")
    synths: list[Synth] = []
    if settings.tts_provider == "fish":
        if fish_key:
            synths.append(FishTts(fish_key, settings.fish_voice_id, settings.fish_tts_model))
        else:
            notes.append("no Fish Audio key: speaking with Edge-TTS")
    synths.append(EdgeTts(settings.edge_voice))
    speaker = VoiceSpeaker(synths, Player(settings.output_device), on_level=signet.level,
                           first_audio_s=settings.tts_first_audio_seconds)

    stt = _stt(settings, fish_key, groq_key)
    if stt is None:
        notes.append("no speech-to-text: install the voice extras for local Whisper; typed input only "
                     "(replies are still spoken)")
        return Voice(speaker, None, notes)
    if isinstance(stt.primary, WhisperStt):
        _background(stt.primary.warm())

    wake = None
    if settings.mic_mode == "wake_word" and not settings.wake_model:
        notes.append("mic_mode is wake_word but no wake_model is set: push to talk (hotkey or click)")
    elif settings.mic_mode == "wake_word":
        try:
            from .wake.word import WakeWord
            wake = WakeWord.load(settings.wake_model, settings.wake_threshold)
        except Exception as exc:
            notes.append(f"wake word off ({type(exc).__name__}: {exc}); use the hotkey or a click")

    cfg = VoiceConfig(
        endpoint=EndpointConfig(start_timeout_s=settings.listen_timeout_seconds,
                                end_silence_ms=settings.end_silence_ms,
                                max_utterance_s=settings.max_utterance_seconds),
        followup_s=settings.followup_seconds,
    )
    loop = VoiceLoop(orch, signet, lambda: Microphone(settings.input_device), make_vad(), stt, wake, cfg)
    return Voice(speaker, loop, notes)


def _background(coro) -> None:
    """Start a coroutine if an event loop is running (it is, under `python -m elysia`)."""
    try:
        asyncio.get_running_loop().create_task(coro)
    except RuntimeError:
        coro.close()
