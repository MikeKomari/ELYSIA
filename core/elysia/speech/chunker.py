"""Split Claude's streamed text into sentences, so each one can go to text-to-speech as soon as it's complete."""
from __future__ import annotations

import re

# a sentence ends at . ! ? (optionally followed by quotes/brackets) and then whitespace
_END = re.compile(r"(?<=[.!?])[\"')\]]*\s+")
_MIN_CHARS = 12   # don't send tiny fragments like "Hi." on their own; join them with the next sentence


class SentenceChunker:
    def __init__(self) -> None:
        self._buf = ""

    def feed(self, delta: str) -> list[str]:
        self._buf += delta
        out: list[str] = []
        start = 0
        for m in _END.finditer(self._buf):
            candidate = self._buf[start:m.end()].strip()
            if len(candidate) >= _MIN_CHARS:
                out.append(candidate)
                start = m.end()
        self._buf = self._buf[start:]
        return out

    @property
    def empty(self) -> bool:
        return not self._buf.strip()

    def flush(self) -> list[str]:
        rest, self._buf = self._buf.strip(), ""
        return [rest] if rest else []
