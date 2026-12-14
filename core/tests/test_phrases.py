import wave

import pytest

from elysia import phrases
from elysia.phrases import ClipCache, PhraseBook, normalise
from elysia.speech.tts import TtsError

from .test_orchestrator import FakeBrain, FakeSignet, Speaker
from elysia.orchestrator.core import Orchestrator


@pytest.fixture(autouse=True)
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("ELYSIA_HOME", str(tmp_path))


def book():
    return PhraseBook.load()


def test_at_least_thirty_phrases_and_valid_emotions():
    b = book()
    assert len(b.items) >= 30
    assert all(p.emotion != "" and p.say for p in b.items)


@pytest.mark.parametrize("text", ["Good morning!", "good morning, Elysia", "Elysia, good night~",
                                  "Hey Elysia", "thank you so much!", "I’m back"])
def test_everyday_lines_match(text):
    assert book().match(text) is not None


@pytest.mark.parametrize("text", ["good morning, what's the weather", "thank you for the news, now open spotify",
                                  "what happened last night"])
def test_longer_requests_go_on(text):
    assert book().match(text) is None


def test_normalise():
    assert normalise("Hey, ELYSIA!!  please") == "hey"


class Synth:
    sample_rate = 24_000

    def __init__(self, name, fail=False):
        self.name, self.key, self.fail, self.calls = name, f"{name}-v", fail, []

    async def stream(self, text, tone=None):
        self.calls.append((text, tone))
        if self.fail:
            raise TtsError("down")
        yield b"\x01\x00" * 240


async def test_render_makes_clips_once_and_cache_reads_them():
    b, edge = book(), Synth("edge")
    made, ready = await phrases.render(b, [edge])
    total = len(b.lines())
    assert made == ready == total
    assert edge.calls[0][1] is not None                 # spoken with the phrase's tone
    cache = ClipCache(b, "edge-v")
    assert cache.missing() == []
    pcm, rate = cache.get(b.lines()[0][0])
    assert rate == 24_000 and len(pcm) == 480
    assert await phrases.render(b, [edge]) == (0, total)     # nothing to redo
    assert cache.get("not a phrase") is None


async def test_offline_fallback_clips_are_not_filed_under_the_main_voice():
    b = book()
    made, ready = await phrases.render(b, [Synth("edge", fail=True), Synth("kokoro")])
    assert (made, ready) == (0, 0)
    assert ClipCache(b, "kokoro-v").missing() == [] and ClipCache(b, "edge-v").missing() != []


def test_corrupt_clip_means_live_speech():
    b = book()
    cache = ClipCache(b, "edge-v")
    text = b.lines()[0][0]
    cache.folder.mkdir(parents=True)
    cache._files[text].write_bytes(b"not a wav")
    assert cache.get(text) is None


async def test_orchestrator_answers_phrase_without_brain(registry, store):
    sig, brain, spk = FakeSignet(), FakeBrain(), Speaker()
    b = PhraseBook(book().items, pick=lambda xs: xs[0])
    reply = await Orchestrator(sig, brain, registry, store, spk, phrases=b).handle_text("Good morning!")
    assert reply == "Good morning~ Did you sleep well?" and brain.asked == []
    assert spk.emotions == ["happy"]
