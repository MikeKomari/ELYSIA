import io
import sys

from elysia import console


def test_plain_when_not_a_terminal(monkeypatch):
    monkeypatch.setattr(console, "_ENABLED", False)
    assert console.elysia_says("Hi.") in ("ELYSIA › Hi.", "ELYSIA > Hi.")
    assert "\x1b[" not in console.banner()


def test_colour_when_enabled(monkeypatch):
    monkeypatch.setattr(console, "_ENABLED", True)
    assert "\x1b[1;38;2;245;174;211mE" in console.gradient("ELYSIA")
    assert console.hint("x").endswith("x\x1b[0m")


def test_no_color_env_disables(monkeypatch):
    monkeypatch.setattr(console, "_ENABLED", None)
    monkeypatch.setenv("NO_COLOR", "1")
    monkeypatch.setattr(sys.stdout, "isatty", lambda: True, raising=False)
    assert console.enabled() is False


def test_ascii_fallback_for_legacy_code_pages(monkeypatch):
    monkeypatch.setattr(console, "_ENABLED", False)
    monkeypatch.setattr(sys, "stdout", io.TextIOWrapper(io.BytesIO(), encoding="cp1252"))
    console.banner().encode("cp1252")                    # must not raise
    assert console.elysia_says("Hi.") == "ELYSIA > Hi."
