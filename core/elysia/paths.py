"""Where ELYSIA keeps its files on disk."""
from __future__ import annotations

import os
import sys
from pathlib import Path


def data_dir() -> Path:
    """%LOCALAPPDATA%\\ELYSIA on Windows, ~/.local/share/elysia elsewhere. ELYSIA_HOME overrides both."""
    override = os.environ.get("ELYSIA_HOME")
    if override:
        base = Path(override)
    elif sys.platform == "win32":
        base = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local")) / "ELYSIA"
    else:
        base = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share")) / "elysia"
    base.mkdir(parents=True, exist_ok=True)
    return base


def logs_dir() -> Path:
    p = data_dir() / "logs"
    p.mkdir(exist_ok=True)
    return p


def workspace_dir() -> Path:
    """Empty working folder for the Claude Code process (ADR 0002): no project files for it to see."""
    p = data_dir() / "workspace"
    p.mkdir(exist_ok=True)
    return p


def db_path() -> Path:
    return data_dir() / "elysia.db"


def repo_root() -> Path:
    """Repository root when running from a checkout (core/elysia/paths.py -> repo)."""
    return Path(__file__).resolve().parents[2]
