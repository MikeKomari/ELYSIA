"""Media keys (play/pause, next, previous, volume) via the Windows keyboard API. Safe, no app access."""
from __future__ import annotations

import sys

from .apps import ActionResult

VK = {"play_pause": 0xB3, "next": 0xB0, "previous": 0xB1, "volume_up": 0xAF, "volume_down": 0xAE, "mute": 0xAD}
KEYEVENTF_KEYUP = 0x0002


def _press(vk: int) -> None:
    import ctypes  # Windows only
    user32 = ctypes.windll.user32  # type: ignore[attr-defined]
    user32.keybd_event(vk, 0, 0, 0)
    user32.keybd_event(vk, 0, KEYEVENTF_KEYUP, 0)


def media_control(action: str, steps: int = 1, press=None) -> ActionResult:
    if action not in VK:
        return ActionResult(False, f"Unknown media action. Use one of: {', '.join(VK)}.")
    press = press or _press
    if press is _press and sys.platform != "win32":
        return ActionResult(False, "Media control works on Windows only.")
    n = max(1, min(int(steps), 10)) if action.startswith("volume") else 1
    for _ in range(n):
        press(VK[action])
    return ActionResult(True, f"Done: {action.replace('_', ' ')}.")
