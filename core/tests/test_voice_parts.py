import asyncio
import math
from array import array

import httpx
import pytest

from elysia.audio import pcm
from elysia.speech.endpoint import EndpointConfig, Endpointer, Phase
from elysia.speech.stt import FallbackStt, FishStt, GroqStt, SttError
from elysia.speech.tts import FishTts, TtsError
from elysia.speech.vad import EnergyVad
from elysia.wake.hotkey import HotkeyError, parse
from elysia.wake.word import WakeWord


def tone(amplitude: int, samples: int = pcm.FRAME_SAMPLES) -> bytes:
    return array("h", [int(amplitude * math.sin(i / 5)) for i in range(samples)]).tobytes()


SILENCE, VOICE = tone(0), tone(8000)


# ---- pcm ----
def test_level_is_zero_for_silence_and_high_for_speech():
    assert pcm.level(SILENCE) == 0.0
    assert 0.5 < pcm.level(VOICE) <= 1.0


def test_wav_has_header_and_payload():
    w = pcm.wav(VOICE)
    assert w[:4] == b"RIFF" and w[8:12] == b"WAVE" and len(w) == len(VOICE) + 44


# ---- endpointing ----
def feed(ep, frames):
    return [ep.feed(f, 1.0 if f is VOICE else 0.0) for f in frames][-1]


def test_utterance_ends_after_silence_and_keeps_preroll():
    ep = Endpointer(EndpointConfig(end_silence_ms=400, min_speech_ms=160, preroll_ms=240))
    assert feed(ep, [SILENCE] * 3 + [VOICE] * 10) is Phase.SPEAKING
    assert feed(ep, [SILENCE] * 5) is Phase.DONE
    # preroll (3 frames, one of them the first voice frame), the rest of the voice, then the trailing silence
    assert len(ep.audio()) == (3 + 8 + 5) * len(VOICE)


def test_no_speech_times_out():
    ep = Endpointer(EndpointConfig(start_timeout_s=0.8))
    assert feed(ep, [SILENCE] * 10) is Phase.NO_SPEECH


def test_a_click_is_not_speech():
    ep = Endpointer(EndpointConfig(min_speech_ms=160, start_timeout_s=0.8))
    assert feed(ep, [VOICE] + [SILENCE] * 9) is Phase.NO_SPEECH


def test_long_speech_is_capped():
    ep = Endpointer(EndpointConfig(max_utterance_s=1.0))
    assert feed(ep, [VOICE] * 20) is Phase.DONE


def test_energy_vad_separates_voice_from_room_noise():
    vad = EnergyVad()
    assert vad(tone(50)) == 0.0 and vad(VOICE) == 1.0


# ---- wake word ----
def test_wake_word_fires_once_per_cooldown():
    t = [0.0]
    scores = iter([0.1, 0.9, 0.9, 0.9])
    w = WakeWord(lambda f: next(scores), threshold=0.5, cooldown_s=2.0, clock=lambda: t[0])
    assert w.detect(b"") is False
    assert w.detect(b"") is True
    t[0] = 1.0
    assert w.detect(b"") is False
    t[0] = 3.5
    assert w.detect(b"") is True


# ---- hotkey ----
def test_hotkey_parsing():
    assert parse("win+alt+e") == (0x0008 | 0x0001, ord("E"))
    assert parse("ctrl+shift+alt+e") == (0x0002 | 0x0004 | 0x0001, ord("E"))
    assert parse("ctrl+f9") == (0x0002, 0x78)
    for bad in ["e", "hyper+e", "ctrl+enter", ""]:
        with pytest.raises(HotkeyError):
            parse(bad)


# ---- speech-to-text ----
def client(handler):
    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


async def test_fish_stt_sends_audio_and_reads_text():
    seen = {}

    def handler(req):
        seen["auth"] = req.headers["authorization"]
        seen["body"] = req.content
        return httpx.Response(200, json={"text": " open spotify ", "duration": 1.2})

    text = await FishStt("k1", client=client(handler)).transcribe(b"RIFF....")
    assert text == "open spotify" and seen["auth"] == "Bearer k1" and b"RIFF" in seen["body"]


async def test_stt_retries_once_then_falls_back_to_groq():
    calls = []

    def fish(req):
        calls.append("fish")
        return httpx.Response(503)

    def groq(req):
        calls.append("groq")
        assert b"whisper-large-v3-turbo" in req.content
        return httpx.Response(200, json={"text": "hello"})

    stt = FallbackStt(FishStt("k", client=client(fish)), GroqStt("g", client=client(groq)))
    assert await stt.transcribe(b"x") == "hello" and calls == ["fish", "fish", "groq"]


async def test_stt_error_never_contains_the_response_body():
    stt = FishStt("k", client=client(lambda r: httpx.Response(401, text="invalid key k")))
    with pytest.raises(SttError) as e:
        await stt.transcribe(b"x")
    assert "invalid key" not in str(e.value)


# ---- text-to-speech ----
async def test_fish_tts_streams_whole_samples():
    def handler(req):
        assert req.headers["model"] == "s1" and b'"format":"pcm"' in req.content.replace(b" ", b"")
        async def body():
            for c in [b"\x01\x02\x03", b"\x04\x05", b"\x06"]:
                yield c

        return httpx.Response(200, content=body())

    chunks = [c async for c in FishTts("k", client=client(handler)).stream("Hi there.")]
    assert b"".join(chunks) == b"\x01\x02\x03\x04\x05\x06" and all(len(c) % 2 == 0 for c in chunks)


async def test_fish_tts_error_status_raises():
    with pytest.raises(TtsError):
        [c async for c in FishTts("k", client=client(lambda r: httpx.Response(402))).stream("x")]
