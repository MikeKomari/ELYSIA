"""Small helpers for 16-bit mono PCM. Pure Python, so the logic is testable without audio libraries."""
from __future__ import annotations

import io
import math
import wave
from array import array

MIC_RATE = 16_000          # Hz; what openWakeWord, VAD and speech-to-text expect
FRAME_SAMPLES = 1_280      # 80 ms at 16 kHz: openWakeWord's native frame
FRAME_MS = 80


def rms(frame: bytes) -> float:
    """Root mean square of an int16 frame, 0..32768."""
    a = array("h")
    a.frombytes(frame[: len(frame) // 2 * 2])
    if not a:
        return 0.0
    return math.sqrt(sum(x * x for x in a) / len(a))


def level(frame: bytes) -> float:
    """Loudness 0..1 for the signet. Normal speech lands around 0.3-0.8."""
    r = rms(frame)
    if r <= 1:
        return 0.0
    db = 20 * math.log10(r / 32768)          # dBFS, about -90..0
    return max(0.0, min(1.0, (db + 60) / 50))


def wav(pcm: bytes, rate: int = MIC_RATE) -> bytes:
    """Wrap raw PCM in a WAV header for speech-to-text uploads."""
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(pcm)
    return buf.getvalue()
