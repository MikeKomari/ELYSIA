"""Read the owner's `.env` file (repo root) into the environment at start-up.

Plain `NAME=value` lines; `#` starts a comment; quotes around a value are removed.
A variable already set in the real environment wins, so `.env` never overrides a deliberate setting.
Keys in `.env` sit in plain text on disk (git-ignored). Proposed ADR 0018 accepts that risk for an easier set-up;
Windows Credential Manager (`python -m elysia.secrets set ...`) stays available and is used when `.env` has no value.
Values are never logged: only the names that were loaded.
"""
from __future__ import annotations

import logging
import os
import re
from pathlib import Path

log = logging.getLogger(__name__)

_LINE = re.compile(r"^\s*(?:export\s+)?(?P<name>[A-Za-z_][A-Za-z0-9_]*)\s*=\s*(?P<value>.*?)\s*$")


def parse(text: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        m = _LINE.match(line)
        if not m:
            continue
        value = m.group("value")
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        else:
            value = re.split(r"\s+#", value, maxsplit=1)[0].strip()   # trailing comment
        out[m.group("name")] = value
    return out


def load(path: Path, environ: dict[str, str] | None = None) -> list[str]:
    """Copy non-empty values not already set into the environment. Returns the names loaded."""
    env = os.environ if environ is None else environ
    try:
        text = path.read_text(encoding="utf-8-sig")
    except FileNotFoundError:
        return []
    except OSError as exc:
        log.warning("could not read %s: %s", path, exc)
        return []
    loaded = []
    for name, value in parse(text).items():
        if value and not env.get(name):
            env[name] = value
            loaded.append(name)
    return loaded


def default_path() -> Path:
    from . import paths
    return Path(os.environ.get("ELYSIA_ENV_FILE") or paths.repo_root() / ".env")
