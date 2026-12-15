"""Emotion tags: how ELYSIA shows feelings in her face, body and voice (proposed ADR 0020).

The brain writes a tag such as <wink> right before the words it belongs to:
    "<happy> Morning~ <wink> Did you dream of me?"
Tags never reach the subtitles or the voice as text. Each one:
  - plays an animation on the figurine (sent to the UI as an `emote` message when that sentence starts), and
  - sets the tone of voice for its sentence: Edge-TTS rate/pitch/volume, Kokoro speed,
    or a Fish Audio emotion marker when a Fish key is in use.
Unknown tags are dropped silently, so a model that invents <dance> does no harm.
"""
from __future__ import annotations

import re
from collections.abc import Iterator
from dataclasses import dataclass


@dataclass(frozen=True)
class Tone:
    rate: int = 0        # Edge-TTS speaking rate, percent
    pitch: int = 0       # Edge-TTS pitch, Hz
    volume: int = 0      # Edge-TTS volume, percent
    fish: str = ""       # Fish Audio emotion marker, e.g. "(happy)"

    @property
    def speed(self) -> float:   # Kokoro speed multiplier
        return round(1.0 + self.rate / 100, 2)


DEFAULT = "smile"
EMOTIONS: dict[str, Tone] = {
    "smile":     Tone(0, 0, 0, ""),
    "happy":     Tone(6, 6, 0, "(happy)"),
    "laugh":     Tone(8, 10, 5, "(laughing)"),
    "wink":      Tone(4, 8, 0, "(joyful)"),
    "excited":   Tone(12, 12, 8, "(excited)"),
    "love":      Tone(-4, 4, -5, "(delighted)"),
    "blush":     Tone(-6, 6, -10, "(shy)"),
    "shy":       Tone(-8, 2, -15, "(shy)"),
    "playful":   Tone(6, 8, 0, "(amused)"),
    "proud":     Tone(0, 4, 5, "(confident)"),
    "surprised": Tone(10, 14, 6, "(surprised)"),
    "curious":   Tone(2, 6, 0, "(curious)"),
    "thinking":  Tone(-8, -2, -5, ""),
    "cheek":     Tone(-2, 6, -5, "(amused)"),     # finger to her cheek, a little coy
    "pout":      Tone(-4, 4, 0, "(upset)"),
    "sad":       Tone(-12, -8, -10, "(sad)"),
    "sorry":     Tone(-8, -4, -8, "(sincere)"),
    "worried":   Tone(-4, -2, -5, "(worried)"),
    "sleepy":    Tone(-18, -6, -15, "(relaxed)"),
    "wave":      Tone(6, 6, 0, "(joyful)"),
    "nod":       Tone(0, 0, 0, ""),
    "no":        Tone(-4, -2, -4, "(sincere)"),     # a gentle head shake: politely can't or won't
    "confused":  Tone(-2, 4, 0, "(confused)"),      # didn't catch that
    "thanks":    Tone(-2, 4, 0, "(grateful)"),      # a small bow
    "relieved":  Tone(-8, -2, -5, "(relaxed)"),     # a soft exhale: it worked after all
}

_TAG = re.compile(r"<\s*([a-zA-Z]{2,12})\s*/?\s*>")
_OPEN = re.compile(r"<[a-zA-Z\s/]{0,14}$")       # a tag that may still be arriving in the next delta


def tone(name: str | None) -> Tone:
    return EMOTIONS.get(name or "", EMOTIONS[DEFAULT])


def known(name: str | None) -> str | None:
    n = (name or "").strip().lower()
    return n if n in EMOTIONS else None


def strip(text: str) -> str:
    """Remove every tag (known or not) and tidy the spaces left behind."""
    return re.sub(r"[ \t]{2,}", " ", _TAG.sub("", text)).strip()


@dataclass(frozen=True)
class Piece:
    text: str
    emotion: str | None   # the emotion now in force (None until the first tag)


class TagParser:
    """Splits streamed text into plain text and emotion changes. Tags may be split across deltas."""

    def __init__(self) -> None:
        self._pending = ""
        self.emotion: str | None = None

    def feed(self, delta: str) -> Iterator[Piece]:
        data = self._pending + delta
        self._pending = ""
        hold = _OPEN.search(data)
        if hold:
            data, self._pending = data[:hold.start()], data[hold.start():]
        yield from self._split(data)

    def flush(self) -> Iterator[Piece]:
        data, self._pending = self._pending, ""
        yield from self._split(data)

    def _split(self, data: str) -> Iterator[Piece]:
        pos = 0
        for m in _TAG.finditer(data):
            if m.start() > pos:
                yield Piece(data[pos:m.start()], self.emotion)
            self.emotion = known(m.group(1)) or self.emotion
            pos = m.end()
        if pos < len(data):
            yield Piece(data[pos:], self.emotion)


def prompt_block() -> str:
    """The persona instruction that teaches the brain the tags."""
    names = " ".join(f"<{n}>" for n in EMOTIONS)
    return ("Show your feelings with emotion tags. Put one tag right before the words it belongs to, "
            "at most one per sentence, for example: <happy> Morning~ <wink> Did you dream of me? "
            f"Use only these tags: {names}. Tags are never read aloud. "
            "Use <confused> when you didn't catch what was said, <no> to decline politely, "
            "<thanks> to thank or be thanked, and <relieved> when something finally works.")
