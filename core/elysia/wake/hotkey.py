"""Global hotkey through Win32 RegisterHotKey (ADR 0005). Windows only; elsewhere it reports unavailable."""
from __future__ import annotations

import asyncio
import logging
import sys
import threading
from collections.abc import Callable

log = logging.getLogger(__name__)

MODIFIERS = {"alt": 0x0001, "ctrl": 0x0002, "control": 0x0002, "shift": 0x0004, "win": 0x0008}
MOD_NOREPEAT = 0x4000
WM_HOTKEY = 0x0312
WM_QUIT = 0x0012


class HotkeyError(ValueError):
    pass


def parse(spec: str) -> tuple[int, int]:
    """'win+alt+e' -> (modifier flags, virtual-key code)."""
    parts = [p.strip().lower() for p in spec.split("+") if p.strip()]
    if not parts:
        raise HotkeyError("empty hotkey")
    *mods, key = parts
    flags = 0
    for m in mods:
        if m not in MODIFIERS:
            raise HotkeyError(f"unknown modifier '{m}' in '{spec}'")
        flags |= MODIFIERS[m]
    if not flags:
        raise HotkeyError(f"'{spec}' needs at least one modifier")
    if len(key) == 1 and key.isalnum():
        vk = ord(key.upper())
    elif key.startswith("f") and key[1:].isdigit() and 1 <= int(key[1:]) <= 24:
        vk = 0x70 + int(key[1:]) - 1
    elif key == "space":
        vk = 0x20
    else:
        raise HotkeyError(f"unsupported key '{key}' in '{spec}'")
    return flags, vk


class GlobalHotkey:
    """Registers the first free hotkey of `specs` and calls `on_press` on the event loop when pressed."""

    def __init__(self, specs: list[str], on_press: Callable[[], None]):
        self.specs = specs
        self.on_press = on_press
        self.registered: str | None = None
        self._thread: threading.Thread | None = None
        self._thread_id: int | None = None

    async def start(self) -> str | None:
        """Returns the hotkey that was registered, or None (all taken, or not on Windows)."""
        if sys.platform != "win32":
            log.info("global hotkey needs Windows; use a click on the signet instead")
            return None
        loop = asyncio.get_running_loop()
        ready = threading.Event()
        self._thread = threading.Thread(target=self._run, args=(loop, ready), name="hotkey", daemon=True)
        self._thread.start()
        await asyncio.to_thread(ready.wait, 5)
        return self.registered

    def _run(self, loop: asyncio.AbstractEventLoop, ready: threading.Event) -> None:
        import ctypes
        from ctypes import wintypes

        user32 = ctypes.windll.user32
        kernel32 = ctypes.windll.kernel32
        self._thread_id = kernel32.GetCurrentThreadId()
        for i, spec in enumerate(self.specs):
            try:
                mods, vk = parse(spec)
            except HotkeyError as exc:
                log.error("hotkey %s", exc)
                continue
            if user32.RegisterHotKey(None, 1, mods | MOD_NOREPEAT, vk):
                self.registered = spec
                if i > 0:
                    log.warning("hotkey %s is taken by another app; using %s", self.specs[0], spec)
                break
        ready.set()
        if not self.registered:
            log.error("no hotkey could be registered (%s)", ", ".join(self.specs))
            return
        msg = wintypes.MSG()
        try:
            while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                if msg.message == WM_HOTKEY:
                    loop.call_soon_threadsafe(self.on_press)
        finally:
            user32.UnregisterHotKey(None, 1)

    def stop(self) -> None:
        if self._thread_id is not None and sys.platform == "win32":
            import ctypes
            ctypes.windll.user32.PostThreadMessageW(self._thread_id, WM_QUIT, 0, 0)
