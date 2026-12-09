"""Speaks sentences in order while Claude keeps writing. Falls back Fish -> Edge -> subtitles only (R-17)."""
from __future__ import annotations

import asyncio
import contextlib
import logging
import time
from collections.abc import AsyncIterator, Awaitable, Callable
from typing import Protocol

from .. import logs
from .tts import Synth, TtsError

log = logging.getLogger(__name__)


class Player(Protocol):
    async def play(self, chunks: AsyncIterator[bytes], rate: int,
                   on_level: Callable[[float], Awaitable[None]] | None = None) -> None: ...

    def stop(self) -> None: ...


class VoiceSpeaker:
    def __init__(self, synths: list[Synth], player: Player,
                 on_level: Callable[[float], Awaitable[None]] | None = None,
                 first_audio_s: float = 2.0, retry_after_s: float = 60.0,
                 clock: Callable[[], float] = time.monotonic):
        self.synths = synths
        self.player = player
        self.on_level = on_level
        self.first_audio_s = first_audio_s     # failure-modes: Fish slower than 2 s to first audio counts as down
        self.retry_after_s = retry_after_s     # skip a failed provider this long, so each sentence doesn't wait again
        self._clock = clock
        self._down_until: dict[str, float] = {}
        self._queue: asyncio.Queue[str] = asyncio.Queue()
        self._worker: asyncio.Task | None = None
        self.first_audio_at: float | None = None   # for the turn log (t_first_audio)

    async def say(self, sentence: str) -> None:
        """Queue a sentence and return at once; it is spoken after the ones before it."""
        if not sentence.strip():
            return
        if self._worker is None or self._worker.done():
            self._worker = asyncio.create_task(self._run())
        self._queue.put_nowait(sentence)

    async def finish(self) -> None:
        """Wait until everything queued has been spoken (or skipped)."""
        if self._worker and not self._worker.done():
            await self._queue.join()

    async def stop(self) -> None:
        """Barge-in: drop the queue and cut the current sentence."""
        while not self._queue.empty():
            self._queue.get_nowait()
            self._queue.task_done()
        self.player.stop()
        if self._worker and not self._worker.done():
            self._worker.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._worker
        self._worker = None
        self._queue = asyncio.Queue()

    async def _run(self) -> None:
        while True:
            sentence = await self._queue.get()
            try:
                await self._speak(sentence)
            except asyncio.CancelledError:
                raise
            except Exception:   # never let one sentence kill the speaker
                log.exception("speaking failed")
            finally:
                self._queue.task_done()

    async def _speak(self, sentence: str) -> None:
        now = self._clock()
        for synth in self.synths:
            if self._down_until.get(synth.name, 0) > now:
                continue
            stream = synth.stream(sentence)
            try:
                first = await asyncio.wait_for(anext(stream), self.first_audio_s)
            except (TtsError, TimeoutError, StopAsyncIteration) as exc:
                await stream.aclose()
                self._down_until[synth.name] = now + self.retry_after_s
                logs.event(log, "tts_fallback", provider=synth.name, reason=type(exc).__name__)
                continue
            if self.first_audio_at is None:
                self.first_audio_at = self._clock()
            await self.player.play(self._chain(first, stream), synth.sample_rate, self.on_level)
            return
        logs.event(log, "tts_unavailable", chars=len(sentence))   # subtitles already show the text

    @staticmethod
    async def _chain(first: bytes, rest: AsyncIterator[bytes]) -> AsyncIterator[bytes]:
        yield first
        try:
            async for chunk in rest:
                yield chunk
        except TtsError as exc:   # cut mid-sentence: stop here rather than replay it on another voice
            log.warning("speech stream broke: %s", exc)
