"""Voice activity: how likely an 80 ms frame contains speech (0..1)."""
from __future__ import annotations

import logging
from collections.abc import Callable

from ..audio import pcm

log = logging.getLogger(__name__)

Vad = Callable[[bytes], float]


class EnergyVad:
    """Fallback when Silero is not available: speech is clearly louder than the room's noise floor."""

    def __init__(self, ratio: float = 3.0, min_rms: float = 300.0):
        self.ratio = ratio
        self.min_rms = min_rms
        self.noise = min_rms / ratio

    def __call__(self, frame: bytes) -> float:
        r = pcm.rms(frame)
        speech = r >= max(self.min_rms, self.noise * self.ratio)
        if not speech:
            self.noise = 0.95 * self.noise + 0.05 * r   # follow the room slowly
        return 1.0 if speech else 0.0


def make_vad() -> Vad:
    """Silero VAD bundled with openWakeWord (TSD 'Core · speech'), else the energy fallback."""
    try:
        import numpy as np
        from openwakeword.vad import VAD

        silero = VAD()

        def prob(frame: bytes) -> float:
            return float(silero.predict(np.frombuffer(frame, dtype=np.int16)))

        return prob
    except Exception as exc:   # not installed, or model files not downloaded yet
        log.warning("Silero VAD unavailable (%s); using the energy detector", exc)
        return EnergyVad()
