"""Open and close apps from the owner's allowlist only (ADR 0007).

Opening uses the Windows shell (paths or URIs like "spotify:"). Closing uses `taskkill /IM <image>`
WITHOUT /F, which asks the app's windows to close (like clicking X), so the app can still ask to save.
"""
from __future__ import annotations

import logging
import os
import subprocess
import sys
from collections.abc import Callable, Sequence
from dataclasses import dataclass

from ..config import AppEntry

log = logging.getLogger(__name__)

Launcher = Callable[[str], None]
Runner = Callable[[Sequence[str]], int]


@dataclass(frozen=True)
class ActionResult:
    ok: bool
    message: str

    def as_dict(self) -> dict:
        return {"ok": self.ok, "message": self.message}


def _default_launcher(target: str) -> None:
    if sys.platform == "win32":
        os.startfile(target)  # type: ignore[attr-defined]  # Windows only
    else:
        raise OSError("opening apps is only supported on Windows")


def _default_runner(cmd: Sequence[str]) -> int:
    if sys.platform != "win32":
        raise OSError("closing apps is only supported on Windows")
    return subprocess.run(list(cmd), capture_output=True, timeout=10, check=False).returncode


class AppRegistry:
    def __init__(self, apps: list[AppEntry], launcher: Launcher | None = None, runner: Runner | None = None):
        self.apps = apps
        self._launch = launcher or _default_launcher
        self._run = runner or _default_runner

    def find(self, spoken: str) -> AppEntry | None:
        return next((a for a in self.apps if a.matches(spoken)), None)

    def names(self) -> list[str]:
        return [a.name for a in self.apps]

    def open(self, spoken: str) -> ActionResult:
        app = self.find(spoken)
        if not app:
            return ActionResult(False, f"'{spoken}' is not on the app list.")
        try:
            self._launch(app.launch)
        except OSError as exc:
            log.warning("open %s failed: %s", app.name, exc)
            return ActionResult(False, f"Couldn't open {app.name}: {exc}")
        log.info("opened %s", app.name)
        return ActionResult(True, f"{app.name} is opening.")

    def close(self, spoken: str) -> ActionResult:
        app = self.find(spoken)
        if not app:
            return ActionResult(False, f"'{spoken}' is not on the app list.")
        try:
            code = self._run(["taskkill", "/IM", app.process])   # no /F: graceful close only
        except (OSError, subprocess.TimeoutExpired) as exc:
            return ActionResult(False, f"Couldn't close {app.name}: {exc}")
        if code == 0:
            log.info("asked %s to close", app.name)
            return ActionResult(True, f"Asked {app.name} to close.")
        if code == 128:
            return ActionResult(False, f"{app.name} isn't running.")
        return ActionResult(False, f"{app.name} didn't accept the close request (code {code}).")
