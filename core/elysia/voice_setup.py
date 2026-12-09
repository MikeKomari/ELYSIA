"""Build the voice parts from settings. Anything missing degrades to less voice, never to a crash.

| Missing | Result |
|---|---|
| voice extras (`pip install -e ".[voice]"`) or a microphone | typed input only |
| Fish Audio key | Groq for speech-to-text if its key is stored; Edge-TTS voice |
| both speech-to-text keys | typed input; replies still spoken |
| wake model | hotkey and click start listening |
"""
from __future__ import annotations

import importlib.util
import logging
from dataclasses import dataclass

from .config import Settings
from .orchestrator.core import Orchestrator
from .orchestrator.voice import VoiceConfig, VoiceLoop
from .speech import keys
from .speech.endpoint import EndpointConfig
from .speech.speaker import VoiceSpeaker
from .speech.stt import FallbackStt, FishStt, GroqStt, SpeechToText
from .speech.tts import EdgeTts, FishTts, Synth

log = logging.getLogger(__name__)


@dataclass
class Voice:
    speaker: VoiceSpeaker | None
    loop: VoiceLoop | None
    notes: list[str]


def _stt(settings: Settings, fish_key: str | None, groq_key: str | None) -> SpeechToText | None:
    fish = FishStt(fish_key, settings.stt_language) if fish_key else None
    groq = GroqStt(groq_key, settings.stt_language) if groq_key else None
    primary, other = (fish, groq) if settings.stt_provider == "fish" else (groq, fish)
    fallback = groq if settings.stt_fallback == "groq" and primary is not groq else None
    if primary is None:
        primary, fallback = other, None
    return FallbackStt(primary, fallback) if primary else None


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
    if fish_key:
        synths.append(FishTts(fish_key, settings.fish_voice_id, settings.fish_tts_model))
    else:
        notes.append("no Fish Audio key: speaking with Edge-TTS")
    synths.append(EdgeTts(settings.edge_voice))
    speaker = VoiceSpeaker(synths, Player(settings.output_device), on_level=signet.level,
                           first_audio_s=settings.tts_first_audio_seconds)

    stt = _stt(settings, fish_key, groq_key)
    if stt is None:
        notes.append("no speech-to-text key: typed input only (replies are still spoken)")
        return Voice(speaker, None, notes)

    wake = None
    if settings.wake_model:
        try:
            from .wake.word import WakeWord
            wake = WakeWord.load(settings.wake_model, settings.wake_threshold)
        except Exception as exc:
            notes.append(f"wake word off ({type(exc).__name__}: {exc}); use the hotkey or a click")
    else:
        notes.append("no wake_model set: use the hotkey or a click")

    cfg = VoiceConfig(
        endpoint=EndpointConfig(start_timeout_s=settings.listen_timeout_seconds,
                                end_silence_ms=settings.end_silence_ms,
                                max_utterance_s=settings.max_utterance_seconds),
        followup_s=settings.followup_seconds,
    )
    loop = VoiceLoop(orch, signet, lambda: Microphone(settings.input_device), make_vad(), stt, wake, cfg)
    return Voice(speaker, loop, notes)
