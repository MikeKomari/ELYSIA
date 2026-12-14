"""Instant phrases: everyday lines ("good morning", "thank you") answered at once, without the brain.

Each reply is made once in her current voice and kept as a WAV clip in %LOCALAPPDATA%\\ELYSIA\\phrases\\<voice>.
Changing the voice changes <voice>, so the clips are made again (in the background at start-up, or by setup.cmd).
Until a clip exists, the line is spoken live like any other sentence: never silent, only slower.
"""
from __future__ import annotations

import hashlib
import logging
import random
import re
import wave
from dataclasses import dataclass
from importlib import resources
from pathlib import Path

import yaml

from . import emotions, logs, paths

log = logging.getLogger(__name__)

_DROP = re.compile(r"\b(?:elysia|ely|please)\b")
_PUNCT = re.compile(r"[^\w\s']")


def normalise(text: str) -> str:
    t = text.lower().replace("’", "'")
    t = _PUNCT.sub(" ", t)
    t = _DROP.sub(" ", t)
    return " ".join(t.split())


@dataclass(frozen=True)
class Phrase:
    heard: tuple[str, ...]
    say: tuple[str, ...]
    emotion: str


@dataclass(frozen=True)
class Reply:
    text: str
    emotion: str


class PhraseBook:
    def __init__(self, items: list[Phrase], pick=random.choice):
        self.items = items
        self._pick = pick
        self._index = {h: p for p in items for h in p.heard}

    @classmethod
    def load(cls, path: Path | None = None) -> "PhraseBook":
        text = path.read_text(encoding="utf-8") if path else \
            (resources.files("elysia.defaults") / "phrases.yaml").read_text(encoding="utf-8")
        items = []
        for raw in (yaml.safe_load(text) or {}).get("phrases", []):
            emotion = emotions.known(raw.get("emotion")) or emotions.DEFAULT
            items.append(Phrase(tuple(normalise(h) for h in raw["heard"]), tuple(raw["say"]), emotion))
        return cls(items)

    def match(self, text: str) -> Reply | None:
        p = self._index.get(normalise(text))
        return Reply(self._pick(p.say), p.emotion) if p else None

    def lines(self) -> list[tuple[str, str]]:
        return [(line, p.emotion) for p in self.items for line in p.say]


def _name(text: str, emotion: str) -> str:
    return hashlib.sha1(f"{emotion}|{text}".encode()).hexdigest()[:16] + ".wav"


def clip_dir(voice_key: str) -> Path:
    safe = re.sub(r"[^A-Za-z0-9._-]", "_", voice_key)
    return paths.data_dir() / "phrases" / safe


class ClipCache:
    """sentence -> (pcm, rate) for the current voice. Read from disk on demand; tiny (a few MB in all)."""

    def __init__(self, book: PhraseBook, voice_key: str):
        self.folder = clip_dir(voice_key)
        self._files = {text: self.folder / _name(text, emotion) for text, emotion in book.lines()}

    def missing(self) -> list[str]:
        return [t for t, f in self._files.items() if not f.is_file()]

    def get(self, sentence: str) -> tuple[bytes, int] | None:
        f = self._files.get(sentence)
        if f is None or not f.is_file():
            return None
        try:
            with wave.open(str(f), "rb") as w:
                return w.readframes(w.getnframes()), w.getframerate()
        except (OSError, wave.Error, EOFError):
            log.warning("bad phrase clip %s; speaking live", f.name)
            return None


def _write_wav(path: Path, pcm: bytes, rate: int) -> None:
    tmp = path.with_suffix(".part")
    with wave.open(str(tmp), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(pcm)
    tmp.replace(path)


async def render(book: PhraseBook, synths: list, settings_key: str | None = None, force: bool = False) -> tuple[int, int]:
    """Make the missing clips with the first voice that works. Returns (made, total ready).

    Clips are filed under the voice that actually made them, so an offline fallback never poses as the main voice.
    """
    from .speech.tts import TtsError
    made = 0
    lines = book.lines()
    target_key = settings_key or (synths[0].key if synths else "")
    for text, emotion in lines:
        if not force and (clip_dir(target_key) / _name(text, emotion)).is_file():
            continue
        for synth in synths:
            try:
                pcm = b"".join([c async for c in synth.stream(text, emotions.tone(emotion))])
            except TtsError as exc:
                log.info("phrase clip with %s failed: %s", synth.name, exc)
                continue
            if pcm:
                folder = clip_dir(synth.key)
                folder.mkdir(parents=True, exist_ok=True)
                _write_wav(folder / _name(text, emotion), pcm, synth.sample_rate)
                made += synth.key == target_key
                break
    ready = sum((clip_dir(target_key) / _name(t, e)).is_file() for t, e in lines)
    logs.event(log, "phrase_clips", voice=target_key, made=made, ready=ready, total=len(lines))
    return made, ready


def render_missing(settings, force: bool = False) -> tuple[int, int, int]:
    """Blocking wrapper for setup.cmd: build her voices from settings and make the clips."""
    import asyncio

    from .speech import keys
    from .voice_setup import synth_chain
    book = PhraseBook.load()
    synths = synth_chain(settings, [], keys.get("fish_api_key"))
    made, ready = asyncio.run(render(book, synths, force=force))
    return made, ready, len(book.lines())
