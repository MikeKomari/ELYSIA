"""The voice loop: microphone -> wake word / hotkey / click -> listen -> speech-to-text -> a turn -> follow-up.

Two microphone modes (settings `mic_mode`):
- push to talk (no wake word): the microphone is opened only by the hotkey or a click, stays open for that
  utterance and the follow-up window, and is closed while she thinks and speaks and when she goes idle;
- wake word: the microphone stays open and frames go only to the local wake-word model until it hears her name.
Privacy (TSD 'Security'): audio leaves the PC only inside an utterance, after the wake word, hotkey or click.
"""
from __future__ import annotations

import asyncio
import contextlib
import logging
from collections.abc import AsyncIterator, Awaitable, Callable
from dataclasses import dataclass
from typing import Protocol

from .. import logs
from ..audio import pcm
from ..audio.devices import AudioUnavailable
from ..speech.endpoint import EndpointConfig, Endpointer, Phase
from ..speech.stt import SpeechToText, SttError
from ..speech.vad import Vad
from ..wake.word import WakeWord

log = logging.getLogger(__name__)

DIDNT_CATCH = "Sorry, I didn't catch that."
CANT_HEAR = "I can't hear you."


class Mic(Protocol):
    def frames(self) -> AsyncIterator[bytes]: ...


class Conversation(Protocol):
    busy: bool
    def submit(self, text: str) -> asyncio.Task: ...
    async def cancel(self, state: str = "idle") -> None: ...
    async def say_line(self, text: str) -> None: ...


class Signet(Protocol):
    async def set_state(self, s: str, reason: str | None = None) -> None: ...
    async def level(self, l: float) -> None: ...


@dataclass(frozen=True)
class VoiceConfig:
    endpoint: EndpointConfig = EndpointConfig()
    followup_s: float = 6.0          # R-03: listen this long after a reply without the wake word
    mic_retry_s: float = 10.0        # failure-modes 'Microphone'
    level_every: int = 1             # send a level every Nth frame (80 ms frames -> about 12 per second)


class VoiceLoop:
    IDLE, LISTENING, BUSY = "idle", "listening", "busy"

    def __init__(self, conv: Conversation, signet: Signet, mic_factory: Callable[[], Mic], vad: Vad,
                 stt: SpeechToText, wake: WakeWord | None = None, cfg: VoiceConfig = VoiceConfig(),
                 sleep: Callable[[float], Awaitable[None]] = asyncio.sleep):
        self.conv, self.signet, self.mic_factory = conv, signet, mic_factory
        self.vad, self.stt, self.wake, self.cfg = vad, stt, wake, cfg
        self._sleep = sleep
        self.mode = self.IDLE
        self._endpointer: Endpointer | None = None
        self._pending_activation = False
        self._job: asyncio.Task | None = None
        self._frame_no = 0
        self._mic_wanted = asyncio.Event()   # push to talk: open the microphone
        self.muted = False                   # R-16: the owner muted her; the microphone stays closed
        self._unmuted = asyncio.Event()
        self._unmuted.set()

    @property
    def push_to_talk(self) -> bool:
        return self.wake is None

    # ---- mute (R-16): closes the microphone itself, not only ignores it ----
    def set_muted(self, muted: bool) -> None:
        self.muted = bool(muted)
        if self.muted:
            self._unmuted.clear()
            self._pending_activation = False
            self._mic_wanted.clear()
            if self.mode == self.LISTENING:
                self.mode = self.IDLE
                asyncio.ensure_future(self.signet.set_state("idle"))
        else:
            self._unmuted.set()
        logs.event(log, "mic_muted" if self.muted else "mic_unmuted")

    # ---- activation: hotkey (from its thread via call_soon_threadsafe), click, or wake word ----
    def activate(self) -> None:
        if self.muted:
            log.info("activate ignored: the microphone is muted")
            return
        if self.mode == self.BUSY or self.conv.busy:
            # R-13: the hotkey or a click interrupts her; then she listens
            if self._job and not self._job.done():
                self._job.cancel()
            asyncio.ensure_future(self.conv.cancel(state="listening"))
            logs.event(log, "barge_in")
        self._pending_activation = True
        self._mic_wanted.set()

    # ---- main loop ----
    async def run(self) -> None:
        if self.push_to_talk:
            await self._run_push_to_talk()
            return
        warned = False
        while True:
            await self._unmuted.wait()
            try:
                async with contextlib.aclosing(self.mic_factory().frames()) as frames:
                    async for frame in frames:
                        if self.muted:
                            break          # leaving the block closes the microphone
                        warned = False
                        await self._on_frame(frame)
            except AudioUnavailable as exc:
                if not warned:
                    log.error("microphone: %s", exc)
                    await self.signet.set_state("error", reason="mic")
                    with contextlib.suppress(Exception):
                        await self.conv.say_line(CANT_HEAR)
                    warned = True
                self.mode = self.IDLE
                await self._sleep(self.cfg.mic_retry_s)

    async def _run_push_to_talk(self) -> None:
        """Open the microphone only while she is listening; close it as soon as she isn't."""
        while True:
            await self._mic_wanted.wait()
            try:
                async with contextlib.aclosing(self.mic_factory().frames()) as frames:
                    async for frame in frames:
                        if self.muted:
                            break
                        await self._on_frame(frame)
                        if self.mode != self.LISTENING and not self._pending_activation:
                            break          # leaving the block closes the microphone
            except AudioUnavailable as exc:
                log.error("microphone: %s", exc)
                await self.signet.set_state("error", reason="mic")
                with contextlib.suppress(Exception):
                    await self.conv.say_line(CANT_HEAR)
                self.mode, self._pending_activation = self.IDLE, False
            if self.mode != self.LISTENING and not self._pending_activation:
                self._mic_wanted.clear()   # wait for the next hotkey, click or follow-up window

    async def _on_frame(self, frame: bytes) -> None:
        self._frame_no += 1
        if self._pending_activation and self.mode != self.LISTENING:
            self._pending_activation = False
            await self._listen(self.cfg.endpoint, reason="activate")
        if self.mode == self.IDLE:
            if self.wake and not self.conv.busy and self.wake.detect(frame):
                logs.event(log, "wake")
                await self._listen(self.cfg.endpoint, reason="wake")
            return
        if self.mode == self.BUSY:
            return   # her own voice would echo into the mic (TSD open question 7)
        # LISTENING
        self._pending_activation = False
        assert self._endpointer is not None
        if self._frame_no % self.cfg.level_every == 0:
            await self.signet.level(pcm.level(frame))
        phase = self._endpointer.feed(frame, self.vad(frame))
        if phase is Phase.DONE:
            self.mode = self.BUSY
            await self.signet.level(0.0)
            self._job = asyncio.create_task(self._process(self._endpointer.audio()))
        elif phase is Phase.NO_SPEECH:
            logs.event(log, "no_speech")   # after a wake: counts toward false wakes (TSD NFR)
            self.mode = self.IDLE
            await self.signet.level(0.0)
            await self.signet.set_state("idle")

    async def _listen(self, cfg: EndpointConfig, reason: str) -> None:
        self.mode = self.LISTENING
        self._endpointer = Endpointer(cfg)
        await self.signet.set_state("listening", reason=reason)

    async def _process(self, audio: bytes) -> None:
        try:
            await self.signet.set_state("thinking")
            try:
                text = await self.stt.transcribe(pcm.wav(audio))
            except SttError as exc:
                logs.event(log, "stt_failed", error=str(exc)[:200])
                text = ""
            if not text:
                await self.conv.say_line(DIDNT_CATCH)
                self.mode = self.IDLE
                return
            logs.event(log, "heard", chars=len(text), ms=len(audio) // 32)
            try:
                await self.conv.submit(text)
            except asyncio.CancelledError:
                me = asyncio.current_task()
                if me is not None and me.cancelling():
                    raise          # we were cancelled (barge-in)
                self.mode = self.IDLE   # the turn was replaced, e.g. by typed input
                return
            if self.muted:             # muted while she was answering: no follow-up window
                self.mode = self.IDLE
                return
            # R-03: a short window for a follow-up without the wake word
            await self._listen(EndpointConfig(**{**self.cfg.endpoint.__dict__,
                                                 "start_timeout_s": self.cfg.followup_s}), reason="followup")
            self._mic_wanted.set()
        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception("voice turn failed")
            self.mode = self.IDLE
            await self.signet.set_state("idle")
