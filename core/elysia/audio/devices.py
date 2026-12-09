"""Real microphone and speaker through sounddevice (PortAudio). Imported only when voice is on."""
from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncIterator, Awaitable, Callable

from . import pcm

log = logging.getLogger(__name__)


class AudioUnavailable(RuntimeError):
    """No device, no permission, or the device was taken by another app."""


def _sd():
    try:
        import sounddevice
    except (ImportError, OSError) as exc:   # OSError: PortAudio library missing
        raise AudioUnavailable(f"sounddevice unavailable: {exc}") from exc
    return sounddevice


def _device(name: str) -> str | None:
    return name or None   # "" = system default


class Microphone:
    """Yields 80 ms frames of 16 kHz mono int16. Frames stay on this PC unless the voice loop is listening."""

    def __init__(self, device: str = "", max_backlog: int = 50):
        self.device = device
        self.max_backlog = max_backlog   # 4 s; older frames are dropped if the consumer falls behind

    async def frames(self) -> AsyncIterator[bytes]:
        sd = _sd()
        loop = asyncio.get_running_loop()
        q: asyncio.Queue[bytes] = asyncio.Queue()

        def push(data: bytes) -> None:
            if q.qsize() >= self.max_backlog:
                q.get_nowait()
            q.put_nowait(data)

        def callback(indata, frames, time_info, status):   # PortAudio thread
            if status:
                log.debug("mic status: %s", status)
            loop.call_soon_threadsafe(push, bytes(indata))

        try:
            stream = sd.RawInputStream(samplerate=pcm.MIC_RATE, blocksize=pcm.FRAME_SAMPLES, channels=1,
                                       dtype="int16", device=_device(self.device), callback=callback)
            stream.start()
        except Exception as exc:   # PortAudioError and friends
            raise AudioUnavailable(f"cannot open microphone: {exc}") from exc
        try:
            while True:
                yield await q.get()
        finally:
            stream.stop()
            stream.close()


class Player:
    """Plays int16 mono PCM chunks as they arrive. stop() cuts playback at once (barge-in)."""

    def __init__(self, device: str = ""):
        self.device = device
        self._stream = None
        self._stopped = False

    async def play(self, chunks: AsyncIterator[bytes], rate: int,
                   on_level: Callable[[float], Awaitable[None]] | None = None) -> None:
        sd = _sd()
        self._stopped = False
        try:
            self._stream = sd.RawOutputStream(samplerate=rate, channels=1, dtype="int16", device=_device(self.device))
            self._stream.start()
        except Exception as exc:
            raise AudioUnavailable(f"cannot open speaker: {exc}") from exc
        try:
            async for chunk in chunks:
                if self._stopped:
                    break
                if on_level:
                    await on_level(pcm.level(chunk))
                await asyncio.to_thread(self._stream.write, chunk)   # blocks for the chunk's duration
        finally:
            stream, self._stream = self._stream, None
            if stream is not None:
                stream.stop()
                stream.close()
            if on_level:
                await on_level(0.0)

    def stop(self) -> None:
        self._stopped = True
        if self._stream is not None:
            try:
                self._stream.abort()
            except Exception:   # already closed
                pass
