import hashlib
import os
from pathlib import Path

import httpx
import pytest

from elysia import envfile
from elysia.config import Settings
from elysia.speech import model_files
from elysia.speech.model_files import ModelFile
from elysia.speech.tts import KokoroTts, TtsError
from elysia.voice_setup import _kokoro


# ---- .env ----
def test_env_parse_handles_comments_quotes_and_blanks():
    text = '# keys\nELYSIA_NOUS_API_KEY=abc123\nexport A = "x y"\nB=\'q\'\nC=val # note\nD=\nnot a line\n'
    assert envfile.parse(text) == {"ELYSIA_NOUS_API_KEY": "abc123", "A": "x y", "B": "q", "C": "val", "D": ""}


def test_env_load_never_overrides_and_skips_empty(tmp_path):
    p = tmp_path / ".env"
    p.write_text("﻿ELYSIA_FISH_API_KEY=from-file\nELYSIA_GROQ_API_KEY=from-file\nELYSIA_NOUS_API_KEY=\n",
                 encoding="utf-8")
    env = {"ELYSIA_GROQ_API_KEY": "already-set"}
    assert envfile.load(p, env) == ["ELYSIA_FISH_API_KEY"]
    assert env == {"ELYSIA_GROQ_API_KEY": "already-set", "ELYSIA_FISH_API_KEY": "from-file"}


def test_env_missing_file_is_fine(tmp_path):
    assert envfile.load(tmp_path / "nope", {}) == []


# ---- model downloads ----
def _item(data: bytes, name="m.bin"):
    return ModelFile(name, "https://example.invalid/" + name, hashlib.sha256(data).hexdigest(), len(data))


def _client(body: bytes, status=200, calls=None):
    def handler(request):
        if calls is not None:
            calls.append(request.url)
        return httpx.Response(status, content=body)
    return httpx.Client(transport=httpx.MockTransport(handler))


def test_fetch_downloads_verifies_and_skips_when_present(tmp_path):
    data, calls = b"model-bytes" * 100, []
    item = _item(data)
    path = model_files.fetch(item, tmp_path, client=_client(data, calls=calls))
    assert path.read_bytes() == data and len(calls) == 1
    model_files.fetch(item, tmp_path, client=_client(data, calls=calls))
    assert len(calls) == 1                           # already there and correct


def test_fetch_rejects_damaged_download_and_leaves_nothing(tmp_path):
    item = _item(b"the real thing")
    with pytest.raises(RuntimeError, match="checksum"):
        model_files.fetch(item, tmp_path, client=_client(b"something else"))
    assert list(tmp_path.iterdir()) == []


def test_fetch_http_error(tmp_path):
    with pytest.raises(RuntimeError, match="http 404"):
        model_files.fetch(_item(b"x"), tmp_path, client=_client(b"", status=404))
    assert list(tmp_path.iterdir()) == []


# ---- Kokoro ----
def test_kokoro_skipped_when_not_installed_or_files_missing(tmp_path, monkeypatch):
    notes = []
    assert _kokoro(Settings(), notes, installed=False) is None and "not installed" in notes[0]
    monkeypatch.setenv("ELYSIA_HOME", str(tmp_path))
    notes = []
    assert _kokoro(Settings(), notes, installed=True) is None and "setup.cmd" in notes[0]


def test_kokoro_used_when_files_present(tmp_path, monkeypatch):
    monkeypatch.setenv("ELYSIA_HOME", str(tmp_path))
    folder = model_files.kokoro_dir()
    folder.mkdir(parents=True)
    for f in model_files.KOKORO:
        with (folder / f.name).open("wb") as fh:
            fh.truncate(f.size)
    k = _kokoro(Settings(kokoro_voice="af_bella"), [], installed=True)
    assert isinstance(k, KokoroTts) and k.voice == "af_bella"


async def test_kokoro_stream_chunks_pcm_and_wraps_errors(tmp_path):
    np = pytest.importorskip("numpy")

    class FakeModel:
        def create(self, text, voice, speed, lang):
            return np.full(4800, 0.5, dtype=np.float32), 24_000

    k = KokoroTts(tmp_path)
    k._model = FakeModel()
    chunks = [c async for c in k.stream("hi")]
    assert sum(len(c) for c in chunks) == 9600 and len(chunks) == 2

    broken = KokoroTts(tmp_path / "missing")
    with pytest.raises(TtsError, match="kokoro"):
        [c async for c in broken.stream("hi")]


# ---- setup steps ----
def test_setup_art_steps_skip_without_zip_and_fail_on_bad_path(tmp_path, monkeypatch):
    from elysia import setup
    monkeypatch.setattr(setup.paths, "repo_root", lambda: tmp_path)
    monkeypatch.delenv("ELYSIA_MODEL_ZIP", raising=False)
    assert setup.model(False).status == "skip"
    monkeypatch.setenv("ELYSIA_MODEL_ZIP", str(tmp_path / "missing.zip"))
    assert setup.model(False).status == "fail"


def test_setup_keeps_going_after_a_failing_step(tmp_path, monkeypatch):
    from elysia import setup
    monkeypatch.setenv("ELYSIA_HOME", str(tmp_path))
    monkeypatch.setenv("ELYSIA_ENV_FILE", str(tmp_path / "none"))
    monkeypatch.setattr(setup, "theme", lambda force: (_ for _ in ()).throw(OSError("disk")))
    monkeypatch.setattr(setup, "model", lambda force: setup.Step("model", "skip"))
    monkeypatch.setattr(setup, "whisper", lambda s: setup.Step("hearing", "ok"))
    monkeypatch.setattr(setup, "kokoro", lambda: setup.Step("offline voice", "ok"))
    monkeypatch.setattr(setup, "phrases", lambda s, f: setup.Step("phrases", "ok"))
    monkeypatch.setattr(setup, "claude", lambda: setup.Step("Claude Code", "ok"))
    results = setup.run()
    assert [r.status for r in results][:2] == ["fail", "skip"] and len(results) == 7
    assert "OSError" in results[0].detail
