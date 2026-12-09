from elysia.config import Settings
from elysia.voice_setup import _stt, build


def test_stt_prefers_fish_with_groq_fallback():
    stt = _stt(Settings(), "fish-key", "groq-key")
    assert stt.primary.name == "fish" and stt.fallback.name == "groq"


def test_stt_uses_groq_alone_without_a_fish_key():
    stt = _stt(Settings(), None, "groq-key")
    assert stt.primary.name == "groq" and stt.fallback is None


def test_no_keys_means_no_speech_to_text():
    assert _stt(Settings(), None, None) is None


def test_fallback_none_is_respected():
    stt = _stt(Settings(stt_fallback="none"), "f", "g")
    assert stt.fallback is None


def test_voice_off_in_settings():
    v = build(Settings(voice=False), orch=None, signet=None)
    assert v.loop is None and v.speaker is None
