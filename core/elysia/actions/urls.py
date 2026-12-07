"""Open an https link in the default browser. Nothing else (no file:, no javascript:, no http)."""
from __future__ import annotations

import webbrowser
from urllib.parse import urlsplit

from .apps import ActionResult


def open_url(url: str, opener=webbrowser.open) -> ActionResult:
    parts = urlsplit(url.strip())
    if parts.scheme != "https" or not parts.hostname:
        return ActionResult(False, "Only https links can be opened.")
    opener(url.strip())
    return ActionResult(True, f"Opened {parts.hostname}.")
