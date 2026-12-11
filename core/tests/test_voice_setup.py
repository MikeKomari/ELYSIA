import asyncio
import struct

import pytest

from elysia.audio import pcm
from elysia.config import Settings
from elysia.speech.stt import FallbackStt, SttError, WhisperStt
from elysia.voice_setup import _stt, build


def test_stt_defaults_to_local_whisper_with_groq_fallback():
    stt = _stt(Settings(), "fish-key", "groq-key", whisper_installed=True)
    assert stt.primary.name == "whisper" and stt.fallback.name == "groq"


def test_stt_uses_the_chosen_cloud_provider():
    stt = _stt(Settings(stt_provider="fish"), "fish-key", "groq-key", whisper_installed=True)
    assert stt.primary.name == "fish" and stt.fallback.name == "groq"


def test_chosen_provider_without_a_key_falls_back_to_whisper():
    stt = _stt(Settings(stt_provider="fish"), None, None, whisper_installed=True)
    assert stt.primary.name == "whisper" and stt.fallback is None


def test_without_whisper_installed_a_key_still_works():
    stt = _stt(Settings(), None, "groq-key", whisper_installed=False)
    assert stt.primary.name == "groq" and stt.fallback is None


def test_nothing_available_means_no_speech_to_text():
    assert _stt(Settings(), None, None, whisper_installed=False) is None


def test_fallback_none_is_respected():
    stt = _stt(Settings(stt_fallback="none"), "f", "g", whisper_installed=True)
    assert stt.fallback is None


def test_voice_off_in_settings():
    v = build(Settings(voice=False), orch=None, signet=None)
    assert v.loop is None and v.speaker is None


# ---- local Whisper (model faked: no download in tests) ----
class FakeSegment:
    def __init__(self, text):
        self.text = text


class FakeModel:
    def __init__(self):
        self.calls = []

    def transcribe(self, audio, **kw):
        self.calls.append((len(audio), kw))
        return iter([FakeSegment(" Open"), FakeSegment(" Spotify. ")]), None


def wav_of(samples: int) -> bytes:
    return pcm.wav(struct.pack(f"<{samples}h", *([1000] * samples)))


async def test_whisper_transcribes_locally_and_loads_the_model_once():
    model, loads = FakeModel(), []
    stt = WhisperStt("base.en", "en", loader=lambda name: loads.append(name) or model)
    assert await stt.transcribe(wav_of(1600)) == "Open Spotify."
    assert await stt.transcribe(wav_of(800)) == "Open Spotify."
    assert loads == ["base.en"] and model.calls[0][0] == 1600 and model.calls[0][1]["language"] == "en"


async def test_whisper_load_failure_is_an_stt_error_and_is_not_retried():
    loads = []

    def broken(name):
        loads.append(name)
        raise OSError("download failed")

    stt = FallbackStt(WhisperStt("base.en", loader=broken))
    with pytest.raises(SttError, match="download failed"):
        await stt.transcribe(wav_of(160))
    assert len(loads) == 1


async def test_whisper_warm_never_raises():
    stt = WhisperStt("base.en", loader=lambda name: (_ for _ in ()).throw(OSError("offline")))
    await asyncio.wait_for(stt.warm(), 1)
