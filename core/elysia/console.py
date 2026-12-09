"""Pastel console output for the terminal ELYSIA runs in: rose, lavender and the blue of Cyrene's feathers.

Colour only when the output is a real terminal and NO_COLOR is not set (https://no-color.org).
No game art here: just colours, so this file is safe in the public repo.
"""
from __future__ import annotations

import os
import sys

ROSE, LAVENDER, SKY, MUTED = (245, 174, 211), (199, 180, 243), (165, 216, 255), (187, 169, 211)
_ENABLED: bool | None = None


def enabled() -> bool:
    global _ENABLED
    if _ENABLED is None:
        _ENABLED = sys.stdout.isatty() and not os.environ.get("NO_COLOR")
        if _ENABLED and os.name == "nt":
            os.system("")   # switches on ANSI colours in the classic Windows console
    return _ENABLED


def _fancy() -> bool:
    """True if stdout can print the ornaments (✿ ─ ›); a piped cp1252 console can't."""
    try:
        "✿─›".encode(sys.stdout.encoding or "utf-8")
        return True
    except (UnicodeEncodeError, LookupError):
        return False


def paint(text: str, rgb: tuple[int, int, int], bold: bool = False) -> str:
    if not enabled():
        return text
    return f"\x1b[{'1;' if bold else ''}38;2;{rgb[0]};{rgb[1]};{rgb[2]}m{text}\x1b[0m"


def gradient(text: str, stops=(ROSE, LAVENDER, SKY), bold: bool = True) -> str:
    if not enabled() or len(text) < 2:
        return paint(text, stops[0], bold)
    out, n = [], len(text) - 1
    for i, ch in enumerate(text):
        t = i / n * (len(stops) - 1)
        a, b = stops[min(int(t), len(stops) - 2)], stops[min(int(t), len(stops) - 2) + 1]
        f = t - min(int(t), len(stops) - 2)
        rgb = tuple(round(a[k] + (b[k] - a[k]) * f) for k in range(3))
        out.append(f"\x1b[{'1;' if bold else ''}38;2;{rgb[0]};{rgb[1]};{rgb[2]}m{ch}")
    return "".join(out) + "\x1b[0m"


def banner() -> str:
    fancy = _fancy()
    title = "  ✿  E L Y S I A  ✿  " if fancy else "  *  E L Y S I A  *  "
    sub = "Embedded Lightweight Yet Sophisticated Intelligent Assistant"
    line = ("─" if fancy else "-") * len(sub)
    return "\n".join(["", gradient(title.center(len(sub))), paint(line, LAVENDER), paint(sub, MUTED), paint(line, LAVENDER), ""])


def elysia_says(text: str) -> str:
    return f"{gradient('ELYSIA')} {paint('›' if _fancy() else '>', ROSE)} {text}"


def hint(text: str) -> str:
    return paint(text, MUTED)
