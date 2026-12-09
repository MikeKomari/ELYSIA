"""Decide when the owner has started and stopped talking, and keep that audio."""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from enum import Enum

from ..audio.pcm import FRAME_MS


class Phase(Enum):
    WAITING = "waiting"       # listening, nobody has spoken yet
    SPEAKING = "speaking"
    DONE = "done"             # speech ended: audio() is ready
    NO_SPEECH = "no_speech"   # nobody spoke before the timeout


@dataclass(frozen=True)
class EndpointConfig:
    start_timeout_s: float = 5.0     # give up if nobody speaks this long
    end_silence_ms: int = 700        # this much silence ends the utterance
    max_utterance_s: float = 15.0    # hard cap, so a TV in the background can't keep her listening
    min_speech_ms: int = 160         # shorter blips (a cough, a click) are not speech
    threshold: float = 0.5           # VAD probability that counts as speech
    preroll_ms: int = 240            # audio kept from just before speech started, so the first syllable survives


class Endpointer:
    def __init__(self, cfg: EndpointConfig = EndpointConfig()):
        self.cfg = cfg
        self.phase = Phase.WAITING
        self._pre: deque[bytes] = deque(maxlen=max(1, cfg.preroll_ms // FRAME_MS))
        self._audio: list[bytes] = []
        self._waited = 0
        self._speech_run = 0
        self._silence = 0
        self._length = 0

    def feed(self, frame: bytes, prob: float) -> Phase:
        if self.phase in (Phase.DONE, Phase.NO_SPEECH):
            return self.phase
        speech = prob >= self.cfg.threshold
        if self.phase is Phase.WAITING:
            self._waited += FRAME_MS
            if speech:
                self._speech_run += FRAME_MS
                self._pre.append(frame)
                if self._speech_run >= self.cfg.min_speech_ms:
                    self.phase = Phase.SPEAKING
                    self._audio = list(self._pre)
                    self._length = len(self._audio) * FRAME_MS
            else:
                self._speech_run = 0
                self._pre.append(frame)
            if self.phase is Phase.WAITING and self._waited >= self.cfg.start_timeout_s * 1000:
                self.phase = Phase.NO_SPEECH
            return self.phase
        # SPEAKING
        self._audio.append(frame)
        self._length += FRAME_MS
        self._silence = 0 if speech else self._silence + FRAME_MS
        if self._silence >= self.cfg.end_silence_ms or self._length >= self.cfg.max_utterance_s * 1000:
            self.phase = Phase.DONE
        return self.phase

    def audio(self) -> bytes:
        return b"".join(self._audio)
