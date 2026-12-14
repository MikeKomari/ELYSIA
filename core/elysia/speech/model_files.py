"""Download the offline voice models once, check them, and keep them in %LOCALAPPDATA%\\ELYSIA\\models.

Files are checked against a fixed SHA-256 before use and written atomically (temp file, then rename),
so a cut download never leaves a broken model behind. Run by setup.cmd; the core never downloads at runtime.
"""
from __future__ import annotations

import hashlib
import logging
import os
from dataclasses import dataclass
from pathlib import Path

import httpx

from .. import paths

log = logging.getLogger(__name__)

_KOKORO_URL = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/"


@dataclass(frozen=True)
class ModelFile:
    name: str
    url: str
    sha256: str
    size: int


KOKORO = (
    ModelFile("kokoro-v1.0.int8.onnx", _KOKORO_URL + "kokoro-v1.0.int8.onnx",
              "6e742170d309016e5891a994e1ce1559c702a2ccd0075e67ef7157974f6406cb", 92_361_271),
    ModelFile("voices-v1.0.bin", _KOKORO_URL + "voices-v1.0.bin",
              "bca610b8308e8d99f32e6fe4197e7ec01679264efed0cac9140fe9c29f1fbf7d", 28_214_398),
)


def kokoro_dir() -> Path:
    return paths.data_dir() / "models" / "kokoro"


def kokoro_ready(folder: Path | None = None) -> bool:
    folder = folder or kokoro_dir()
    return all((folder / f.name).is_file() and (folder / f.name).stat().st_size == f.size for f in KOKORO)


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def fetch(item: ModelFile, folder: Path, client: httpx.Client | None = None,
          progress=lambda name, done, total: None) -> Path:
    """Download one file if missing or wrong; verify its hash. Raises RuntimeError on a bad download."""
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / item.name
    if target.is_file() and target.stat().st_size == item.size and _sha256(target) == item.sha256:
        return target
    tmp = target.with_suffix(target.suffix + ".part")
    own = client is None
    client = client or httpx.Client(follow_redirects=True, timeout=60)
    try:
        h, done = hashlib.sha256(), 0
        with client.stream("GET", item.url) as r, tmp.open("wb") as out:
            if r.status_code != 200:
                raise RuntimeError(f"{item.name}: http {r.status_code}")
            for chunk in r.iter_bytes(1 << 16):
                out.write(chunk)
                h.update(chunk)
                done += len(chunk)
                progress(item.name, done, item.size)
        if h.hexdigest() != item.sha256:
            raise RuntimeError(f"{item.name}: checksum mismatch (download damaged or file changed upstream)")
        os.replace(tmp, target)
        return target
    finally:
        tmp.unlink(missing_ok=True)
        if own:
            client.close()


def fetch_kokoro(folder: Path | None = None, **kw) -> Path:
    folder = folder or kokoro_dir()
    for item in KOKORO:
        fetch(item, folder, **kw)
    return folder
