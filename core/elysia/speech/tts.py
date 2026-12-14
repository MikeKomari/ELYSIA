"""Text-to-speech. Output: int16 mono PCM.

Edge-TTS by default (proposed ADR 0015), Fish Audio when paid for (ADR 0003),
Kokoro on this PC as the offline backup (proposed ADR 0019).
"""
from __future__ import annotations

import asyncio
import logging
import threading
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Protocol

from ..emotions import Tone

import httpx

log = logging.getLogger(__name__)


class TtsError(RuntimeError):
    pass


class Synth(Protocol):
    name: str
    sample_rate: int
    key: str             # this exact voice (provider, voice, speed), for the phrase-clip cache

    def stream(self, text: str, tone: Tone | None = None) -> AsyncIterator[bytes]: ...


class FishTts:
    """Streams raw PCM so playback starts before the sentence is fully synthesised."""

    name = "fish"
    URL = "https://api.fish.audio/v1/tts"

    def __init__(self, api_key: str, voice_id: str = "", model: str = "s1", sample_rate: int = 44_100,
                 client: httpx.AsyncClient | None = None, timeout: float = 15.0):
        self.api_key, self.voice_id, self.model, self.sample_rate = api_key, voice_id, model, sample_rate
        self.client = client or httpx.AsyncClient()
        self.timeout = timeout

    @property
    def key(self) -> str:            # names this voice, for the phrase-clip cache
        return f"fish-{self.voice_id or 'default'}-{self.model}"

    async def stream(self, text: str, tone: Tone | None = None) -> AsyncIterator[bytes]:
        if tone and tone.fish:
            text = f"{tone.fish} {text}"      # Fish Audio emotion marker
        body: dict = {"text": text, "format": "pcm", "sample_rate": self.sample_rate,
                      "latency": "balanced", "normalize": True}
        if self.voice_id:
            body["reference_id"] = self.voice_id
        headers = {"Authorization": f"Bearer {self.api_key}", "model": self.model}
        carry = b""
        try:
            async with self.client.stream("POST", self.URL, json=body, headers=headers, timeout=self.timeout) as r:
                if r.status_code != 200:
                    raise TtsError(f"fish tts: http {r.status_code}")
                async for chunk in r.aiter_bytes():
                    data = carry + chunk
                    cut = len(data) // 2 * 2          # keep whole 16-bit samples
                    carry = data[cut:]
                    if cut:
                        yield data[:cut]
        except httpx.HTTPError as exc:
            raise TtsError(f"fish tts: {type(exc).__name__}") from exc


class EdgeTts:
    """Free fallback through edge-tts (unofficial endpoint, ADR 0003); MP3 decoded with miniaudio."""

    name = "edge"
    sample_rate = 24_000

    def __init__(self, voice: str = "en-US-AvaNeural"):
        self.voice = voice

    @property
    def key(self) -> str:
        return f"edge-{self.voice}"

    async def stream(self, text: str, tone: Tone | None = None) -> AsyncIterator[bytes]:
        try:
            import edge_tts
            import miniaudio
        except ImportError as exc:
            raise TtsError(f"edge tts not installed: {exc}") from exc
        mp3 = bytearray()
        try:
            prosody = {}
            if tone:
                prosody = {"rate": f"{tone.rate:+d}%", "pitch": f"{tone.pitch:+d}Hz", "volume": f"{tone.volume:+d}%"}
            async for item in edge_tts.Communicate(text, self.voice, **prosody).stream():
                if item.get("type") == "audio":
                    mp3 += item["data"]
        except Exception as exc:   # network or endpoint change
            raise TtsError(f"edge tts: {type(exc).__name__}") from exc
        if not mp3:
            raise TtsError("edge tts: no audio")
        decoded = miniaudio.decode(bytes(mp3), output_format=miniaudio.SampleFormat.SIGNED16,
                                   nchannels=1, sample_rate=self.sample_rate)
        pcm = decoded.samples.tobytes()
        step = self.sample_rate // 10 * 2   # 100 ms chunks keep the level meter moving
        for i in range(0, len(pcm), step):
            yield pcm[i:i + step]


class KokoroTts:
    """Offline voice on the CPU (kokoro-onnx, ~120 MB of model files fetched by setup.cmd).

    The model loads on first use (under a second) in a worker thread, so the event loop never blocks.
    """

    name = "kokoro"
    sample_rate = 24_000
    first_audio_s = 6.0     # last in the chain: give it time to load rather than go silent

    def __init__(self, folder: Path, voice: str = "af_heart", speed: float = 1.0, lang: str = "en-us"):
        self.folder, self.voice, self.speed, self.lang = folder, voice, speed, lang
        self._model = None
        self._lock = threading.Lock()

    @property
    def key(self) -> str:
        return f"kokoro-{self.voice}-{self.speed:g}"

    def _load(self):
        with self._lock:
            if self._model is None:
                from kokoro_onnx import Kokoro
                self._model = Kokoro(str(self.folder / "kokoro-v1.0.int8.onnx"), str(self.folder / "voices-v1.0.bin"))
            return self._model

    def _synth(self, text: str, speed: float) -> bytes:
        import numpy as np
        samples, rate = self._load().create(text, voice=self.voice, speed=speed, lang=self.lang)
        if rate != self.sample_rate:
            raise TtsError(f"kokoro: unexpected sample rate {rate}")
        return (np.clip(samples, -1.0, 1.0) * 32767).astype("<i2").tobytes()

    async def warm(self) -> None:
        try:
            await asyncio.to_thread(self._load)
        except Exception as exc:
            log.warning("kokoro warm-up failed: %s", exc)

    async def stream(self, text: str, tone: Tone | None = None) -> AsyncIterator[bytes]:
        speed = max(0.5, min(2.0, self.speed * (tone.speed if tone else 1.0)))
        try:
            pcm = await asyncio.to_thread(self._synth, text, speed)
        except TtsError:
            raise
        except Exception as exc:   # missing package or files, bad model
            raise TtsError(f"kokoro: {type(exc).__name__}: {exc}") from exc
        step = self.sample_rate // 10 * 2
        for i in range(0, len(pcm), step):
            yield pcm[i:i + step]
