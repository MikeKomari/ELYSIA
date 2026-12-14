"""API keys: the owner's `.env` file or Windows Credential Manager (never in logs or chat).

Order: an environment variable ELYSIA_<NAME> (which `.env` fills at start-up, see envfile.py),
then Windows Credential Manager via `keyring`.

Store a key (prompts without echo):   python -m elysia.secrets set nous_api_key
Names in use: nous_api_key, fish_api_key, groq_api_key
"""
from __future__ import annotations

import getpass
import os
import sys

SERVICE = "elysia"
KNOWN = ("nous_api_key", "fish_api_key", "groq_api_key")


def get_secret(name: str) -> str | None:
    env = os.environ.get(f"ELYSIA_{name.upper()}")
    if env:
        return env
    try:
        import keyring
        return keyring.get_password(SERVICE, name)
    except Exception:   # no keyring backend available (e.g. a headless Linux box)
        return None


def set_secret(name: str, value: str) -> None:
    import keyring
    keyring.set_password(SERVICE, name, value)


def main(argv: list[str] | None = None) -> int:
    args = argv if argv is not None else sys.argv[1:]
    if len(args) != 2 or args[0] not in ("set", "check") or args[1] not in KNOWN:
        print(f"usage: python -m elysia.secrets set|check {{{','.join(KNOWN)}}}")
        return 2
    action, name = args
    if action == "set":
        value = getpass.getpass(f"{name}: ").strip()
        if not value:
            print("nothing stored")
            return 1
        set_secret(name, value)
        print(f"{name} stored in the system credential store")
        return 0
    print(f"{name}: {'set' if get_secret(name) else 'missing'}")   # never prints the value
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
