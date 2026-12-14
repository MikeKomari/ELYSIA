"""Opt-in camera (proposed ADR 0025): she notices when the owner comes back and says hello.

- Off by default. Only the owner switches it on or off (the CAMERA button, or the tray menu); the choice is saved.
- While on, the webcam light is on and the HUD shows "CAMERA ON". Off means the device is released, not paused.
- One small grey frame every couple of seconds goes to a local face detector (OpenCV's Haar cascade).
  Frames stay in memory for that one check: never saved, never sent anywhere, never shown to the brain.
- Gone for `camera_away_minutes` or longer, then seen twice in a row: she greets them ("Welcome back~").
Needs the optional `camera` extra (opencv-python-headless). Without it the button stays hidden.
"""
from __future__ import annotations

import asyncio
import contextlib
import logging
import sys
import time
from collections.abc import Awaitable, Callable
from typing import Any

from . import logs

log = logging.getLogger(__name__)
INTERVAL_S = 2.0          # one check every 2 seconds: enough to notice a person, tiny CPU
WIDTH = 320               # frames are shrunk to this width before the check


class Presence:
    """Pure logic: is the owner back after being away? (no camera here, so it is easy to test)"""

    def __init__(self, away_s: float, confirm: int = 2):
        self.away_s, self.confirm = away_s, confirm
        self.reset()

    def reset(self) -> None:
        self.last_present: float | None = None   # unknown until the camera has seen them once
        self.streak = 0

    def update(self, seen: bool, now: float) -> bool:
        """Feed one check. True = they just came back after being away long enough: greet them."""
        if not seen:
            self.streak = 0
            return False
        self.streak += 1
        if self.streak < self.confirm:           # one lucky match is not a person
            return False
        back = self.last_present is not None and now - self.last_present >= self.away_s
        self.last_present = now
        return back


class OpenCvEye:
    """The webcam and a face detector. Imported only when the owner switches the camera on."""

    def __init__(self, device: int):
        import cv2   # optional dependency
        self.cv2 = cv2
        api = cv2.CAP_DSHOW if sys.platform == "win32" else cv2.CAP_ANY
        self.cap = cv2.VideoCapture(device, api)
        if not self.cap.isOpened():
            self.cap.release()
            raise OSError("the camera could not be opened (in use by another app, or not connected?)")
        self.faces = cv2.CascadeClassifier(cv2.data.haarcascades + "haarcascade_frontalface_default.xml")

    def sees_someone(self) -> bool:
        ok, frame = self.cap.read()
        if not ok or frame is None:
            raise OSError("the camera stopped sending pictures")
        cv2 = self.cv2
        h, w = frame.shape[:2]
        small = cv2.resize(frame, (WIDTH, max(1, int(h * WIDTH / w))))
        grey = cv2.equalizeHist(cv2.cvtColor(small, cv2.COLOR_BGR2GRAY))
        found = self.faces.detectMultiScale(grey, scaleFactor=1.15, minNeighbors=5, minSize=(36, 36))
        del frame, small, grey                   # nothing is kept
        return len(found) > 0

    def close(self) -> None:
        self.cap.release()


def available() -> tuple[bool, str | None]:
    """Is OpenCV installed? Checked without importing it: it costs ~60 MB, paid only once the camera is on."""
    import importlib.util
    if importlib.util.find_spec("cv2") is None:
        return False, "Camera support isn't installed. Run setup.cmd again to add it."
    return True, None


class Camera:
    def __init__(self, store: Any, publish: Callable[..., Awaitable[None]], on_back: Callable[[], Awaitable[None]],
                 device: int = 0, away_minutes: float = 10.0, eye_factory: Callable[[int], Any] = OpenCvEye,
                 interval_s: float = INTERVAL_S, clock: Callable[[], float] = time.monotonic,
                 is_available: Callable[[], tuple[bool, str | None]] = available):
        self.store, self.publish, self.on_back = store, publish, on_back
        self.device, self.eye_factory, self.interval_s, self.clock = device, eye_factory, interval_s, clock
        self.presence = Presence(away_minutes * 60)
        self.available, self.reason = is_available()
        self._task: asyncio.Task | None = None

    @property
    def on(self) -> bool:
        return self._task is not None and not self._task.done()

    async def start(self) -> None:
        """At start-up: restore the owner's last choice (off unless they switched it on)."""
        await self.set_on(self.store.switch("camera_on", False), save=False)

    async def set_on(self, on: bool, save: bool = True) -> None:
        if save:
            self.store.set_switch("camera_on", on)
        if on and not self.available:
            await self.publish(False, False, self.reason)
            return
        if on and not self.on:
            self.presence.reset()
            self._task = asyncio.create_task(self._watch())   # says "on" once the camera has really opened
            return
        if not on and self.on:
            self._task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._task
            self._task = None
        if not on:
            logs.event(log, "camera_off")
        await self.publish(self.on, self.available, None)

    async def stop(self) -> None:
        if self.on:
            self._task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._task

    async def _watch(self) -> None:
        eye = None
        try:
            eye = await asyncio.to_thread(self.eye_factory, self.device)
            logs.event(log, "camera_on")
            await self.publish(True, self.available, None)
            while True:
                seen = await asyncio.to_thread(eye.sees_someone)
                if self.presence.update(seen, self.clock()):
                    logs.event(log, "owner_back")
                    with contextlib.suppress(Exception):
                        await self.on_back()
                await asyncio.sleep(self.interval_s)
        except (OSError, RuntimeError) as exc:
            log.warning("camera: %s", exc)
            self.store.set_switch("camera_on", False)
            self._task = None
            await self.publish(False, self.available, f"Camera off: {exc}")
        finally:
            if eye is not None:
                await asyncio.to_thread(eye.close)
