"""Wake word "Elysia" / "Ely" with openWakeWord, on this PC only (ADR 0005)."""
from __future__ import annotations

import logging
import time
from collections.abc import Callable

log = logging.getLogger(__name__)


class WakeWord:
    """Fires when the model's score reaches the threshold, at most once per cooldown."""

    def __init__(self, score: Callable[[bytes], float], threshold: float = 0.5, cooldown_s: float = 2.0,
                 reset: Callable[[], None] | None = None, clock: Callable[[], float] = time.monotonic):
        self._score = score
        self.threshold = threshold
        self.cooldown_s = cooldown_s
        self._reset = reset
        self._clock = clock
        self._last = -1e9

    def detect(self, frame: bytes) -> bool:
        s = self._score(frame)
        now = self._clock()
        if s >= self.threshold and now - self._last >= self.cooldown_s:
            self._last = now
            if self._reset:
                self._reset()   # clear the model's buffer so the same word doesn't fire twice
            return True
        return False

    @classmethod
    def load(cls, model_path: str, threshold: float) -> WakeWord:
        """Load a custom ONNX model trained for "Elysia" / "Ely" (see runbook 'Wake word tuning')."""
        import numpy as np
        from openwakeword.model import Model

        model = Model(wakeword_models=[model_path], inference_framework="onnx")

        def score(frame: bytes) -> float:
            scores = model.predict(np.frombuffer(frame, dtype=np.int16))
            return float(max(scores.values(), default=0.0))

        log.info("wake word model loaded: %s (threshold %.2f)", model_path, threshold)
        return cls(score, threshold, reset=model.reset)
