"""Vendor keys from Windows Credential Manager via keyring (TSD 'Security'); never from files or logs.

Store a key:  python -m keyring set elysia fish_api_key
An environment variable (ELYSIA_FISH_API_KEY, ELYSIA_GROQ_API_KEY) overrides it, for development only.
"""
from __future__ import annotations

import logging
import os

log = logging.getLogger(__name__)
SERVICE = "elysia"


def get(name: str) -> str | None:
    env = os.environ.get(f"ELYSIA_{name.upper()}")
    if env:
        return env
    try:
        import keyring

        return keyring.get_password(SERVICE, name) or None
    except Exception as exc:   # keyring not installed or no backend
        log.warning("cannot read %s from the credential store: %s", name, exc)
        return None
