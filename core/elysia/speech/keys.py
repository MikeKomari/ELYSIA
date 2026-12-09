"""Vendor keys for the voice parts. Thin wrapper over elysia.secrets (one key store for everything).

Store a key:  python -m elysia.secrets set fish_api_key   (or groq_api_key)
An environment variable (ELYSIA_FISH_API_KEY, ELYSIA_GROQ_API_KEY) overrides it, for development only.
"""
from __future__ import annotations

from .. import secrets


def get(name: str) -> str | None:
    return secrets.get_secret(name)
