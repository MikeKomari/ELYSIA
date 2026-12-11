"""Speech-to-text: local Whisper by default (proposed ADR 0016); Fish Audio and Groq as cloud options.
Audio is captured only after activation; with Whisper it never leaves the PC."""
from __future__ import annotations

import asyncio
import io
import logging
import wave
from collections.abc import Callable
from typing import Protocol

import httpx

log = logging.getLogger(__name__)


class SttError(RuntimeError):
    pass


class SpeechToText(Protocol):
    name: str

    async def transcribe(self, wav: bytes) -> str: ...


async def _post(client: httpx.AsyncClient, url: str, key: str, files: dict, data: dict, timeout: float) -> dict:
    try:
        r = await client.post(url, headers={"Authorization": f"Bearer {key}"}, files=files, data=data, timeout=timeout)
    except httpx.HTTPError as exc:
        raise SttError(f"{url}: {type(exc).__name__}") from exc
    if r.status_code != 200:
        raise SttError(f"{url}: http {r.status_code}")   # never log the body: it can echo the key
    try:
        return r.json()
    except ValueError as exc:
        raise SttError(f"{url}: not JSON") from exc


class FishStt:
    name = "fish"
    URL = "https://api.fish.audio/v1/asr"

    def __init__(self, key: str, language: str = "en", client: httpx.AsyncClient | None = None, timeout: float = 10.0):
        self.key, self.language, self.timeout = key, language, timeout
        self.client = client or httpx.AsyncClient()

    async def transcribe(self, wav: bytes) -> str:
        body = await _post(self.client, self.URL, self.key, {"audio": ("speech.wav", wav, "audio/wav")},
                           {"language": self.language, "ignore_timestamps": "true"}, self.timeout)
        return str(body.get("text", "")).strip()


class GroqStt:
    name = "groq"
    URL = "https://api.groq.com/openai/v1/audio/transcriptions"

    def __init__(self, key: str, language: str = "en", model: str = "whisper-large-v3-turbo",
                 client: httpx.AsyncClient | None = None, timeout: float = 10.0):
        self.key, self.language, self.model, self.timeout = key, language, model, timeout
        self.client = client or httpx.AsyncClient()

    async def transcribe(self, wav: bytes) -> str:
        body = await _post(self.client, self.URL, self.key, {"file": ("speech.wav", wav, "audio/wav")},
                           {"model": self.model, "language": self.language, "response_format": "json"}, self.timeout)
        return str(body.get("text", "")).strip()


class WhisperStt:
    """faster-whisper on the CPU (int8). The model downloads once (~75-500 MB by size), then works offline."""

    name = "whisper"
    retries = 0          # local: retrying the same audio gives the same answer

    def __init__(self, model: str = "base.en", language: str = "en", loader: Callable[[str], object] | None = None,
                 timeout: float = 30.0):
        self.model_name, self.language, self.timeout = model, language, timeout
        self._loader = loader or _load_whisper
        self._model: object | None = None
        self._lock = asyncio.Lock()

    async def warm(self) -> None:
        """Load the model in the background at start-up, so the first question isn't slow."""
        try:
            await self._get()
        except SttError as exc:
            log.warning("whisper: %s", exc)

    async def _get(self) -> object:
        async with self._lock:
            if self._model is None:
                try:
                    self._model = await asyncio.to_thread(self._loader, self.model_name)
                except Exception as exc:   # not installed, download failed, bad model name
                    raise SttError(f"whisper model {self.model_name}: {type(exc).__name__}: {exc}"[:200]) from exc
                log.info("whisper model %s loaded", self.model_name)
            return self._model

    async def transcribe(self, wav: bytes) -> str:
        model = await self._get()
        audio = _wav_to_float(wav)
        lang = self.language or None

        def run() -> str:
            segments, _ = model.transcribe(audio, language=lang, beam_size=1, condition_on_previous_text=False)
            return "".join(seg.text for seg in segments)   # segments is lazy: decode here, off the event loop

        try:
            text = await asyncio.wait_for(asyncio.to_thread(run), self.timeout)
        except asyncio.TimeoutError as exc:
            raise SttError("whisper: timed out") from exc
        except Exception as exc:
            raise SttError(f"whisper: {type(exc).__name__}") from exc
        return text.strip()


def _load_whisper(name: str) -> object:
    from faster_whisper import WhisperModel   # optional dependency (voice extras)
    return WhisperModel(name, device="cpu", compute_type="int8")


def _wav_to_float(wav: bytes):
    import numpy as np
    with wave.open(io.BytesIO(wav)) as w:
        frames = w.readframes(w.getnframes())
    return np.frombuffer(frames, dtype=np.int16).astype(np.float32) / 32768.0


class FallbackStt:
    """Primary, retried once, then the fallback if there is one (failure-modes 'Speech-to-text')."""

    name = "fallback"

    def __init__(self, primary: SpeechToText, fallback: SpeechToText | None = None):
        self.primary, self.fallback = primary, fallback

    async def transcribe(self, wav: bytes) -> str:
        errors: list[str] = []
        tries = [self.primary] * (1 + getattr(self.primary, "retries", 1))
        for provider in tries + ([self.fallback] if self.fallback else []):
            try:
                return await provider.transcribe(wav)
            except SttError as exc:
                errors.append(f"{provider.name}: {exc}")
                log.warning("speech-to-text failed: %s", exc)
        raise SttError("; ".join(errors))
