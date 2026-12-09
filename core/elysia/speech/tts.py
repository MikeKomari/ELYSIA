"""Text-to-speech: Fish Audio streaming (ADR 0003), Edge-TTS as the fallback (R-17). Output: int16 mono PCM."""
from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from typing import Protocol

import httpx

log = logging.getLogger(__name__)


class TtsError(RuntimeError):
    pass


class Synth(Protocol):
    name: str
    sample_rate: int

    def stream(self, text: str) -> AsyncIterator[bytes]: ...


class FishTts:
    """Streams raw PCM so playback starts before the sentence is fully synthesised."""

    name = "fish"
    URL = "https://api.fish.audio/v1/tts"

    def __init__(self, key: str, voice_id: str = "", model: str = "s1", sample_rate: int = 44_100,
                 client: httpx.AsyncClient | None = None, timeout: float = 15.0):
        self.key, self.voice_id, self.model, self.sample_rate = key, voice_id, model, sample_rate
        self.client = client or httpx.AsyncClient()
        self.timeout = timeout

    async def stream(self, text: str) -> AsyncIterator[bytes]:
        body: dict = {"text": text, "format": "pcm", "sample_rate": self.sample_rate,
                      "latency": "balanced", "normalize": True}
        if self.voice_id:
            body["reference_id"] = self.voice_id
        headers = {"Authorization": f"Bearer {self.key}", "model": self.model}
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

    async def stream(self, text: str) -> AsyncIterator[bytes]:
        try:
            import edge_tts
            import miniaudio
        except ImportError as exc:
            raise TtsError(f"edge tts not installed: {exc}") from exc
        mp3 = bytearray()
        try:
            async for item in edge_tts.Communicate(text, self.voice).stream():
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
