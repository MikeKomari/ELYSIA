"""Speech-to-text: Fish Audio first, Groq Whisper as fallback (ADR 0004). Audio is sent only after activation."""
from __future__ import annotations

import logging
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


class FallbackStt:
    """Primary, retried once, then the fallback if there is one (failure-modes 'Speech-to-text')."""

    name = "fallback"

    def __init__(self, primary: SpeechToText, fallback: SpeechToText | None = None):
        self.primary, self.fallback = primary, fallback

    async def transcribe(self, wav: bytes) -> str:
        errors: list[str] = []
        for provider in [self.primary, self.primary] + ([self.fallback] if self.fallback else []):
            try:
                return await provider.transcribe(wav)
            except SttError as exc:
                errors.append(f"{provider.name}: {exc}")
                log.warning("speech-to-text failed: %s", exc)
        raise SttError("; ".join(errors))
