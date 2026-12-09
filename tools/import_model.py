"""Import an MMD model (.pmx + textures, zipped or in a folder) for the signet UI's 3D figurine (ADR 0014).

    python tools/import_model.py <Cyrene.zip> prototype/signet/assets/model [--max-texture 1024]

What it does, so the browser can load it fast and safely:
- reads the archive in memory (never extracts its paths), picks the main .pmx (the largest one);
- renames every texture the model uses to plain ASCII (t00.webp, t01.webp, ...) and rewrites the
  model's texture table to match, so file names never break on Windows or over HTTP;
- shrinks textures to at most 2048 px (the 4096 px ones dominate GPU memory) and stores them as WebP;
  --max-texture 1024 cuts their GPU memory about 4x (~116 MiB -> ~30 MiB) at some loss of detail;
- writes model.js with the file name, the model's own name and its usage rules.

The output folder is git-ignored: the model belongs to its publisher and its rules forbid redistribution.
Needs Pillow:  pip install pillow
"""
from __future__ import annotations

import io
import json
import struct
import sys
import zipfile
from pathlib import Path, PurePosixPath

from PIL import Image

MAX_TEXTURE = 2048
IMAGE_EXT = (".png", ".jpg", ".jpeg", ".bmp", ".tga", ".spa", ".sph", ".webp")


class PmxError(ValueError):
    pass


class _Reader:
    def __init__(self, data: bytes):
        self.d, self.o = data, 0

    def take(self, fmt: str):
        fmt = "<" + fmt
        v = struct.unpack_from(fmt, self.d, self.o)
        self.o += struct.calcsize(fmt)
        return v

    def skip(self, n: int) -> None:
        self.o += n


def texture_table(data: bytes) -> tuple[int, int, list[str], int]:
    """Locate the PMX 2.x texture table: (start, end, names, text encoding 0=UTF-16LE 1=UTF-8)."""
    if data[:4] != b"PMX ":
        raise PmxError("not a PMX file")
    r = _Reader(data)
    r.skip(4)
    version, = r.take("f")
    if version < 2.0:
        raise PmxError(f"unsupported PMX version {version}")
    n, = r.take("B")
    g = r.take(f"{n}B")
    enc, add_vec, vi, ti, mi, bi = g[:6]
    if enc not in (0, 1):
        raise PmxError("unknown text encoding")

    def text() -> str:
        ln, = r.take("i")
        raw = data[r.o:r.o + ln]
        r.skip(ln)
        return raw.decode("utf-16-le" if enc == 0 else "utf-8", "replace")

    for _ in range(4):           # model name/comment, Japanese and English
        text()
    nv, = r.take("i")
    for _ in range(nv):
        r.skip(32 + 16 * add_vec)   # position, normal, uv + additional vec4s
        kind, = r.take("B")
        r.skip({0: bi, 1: 2 * bi + 4, 2: 4 * bi + 16, 3: 2 * bi + 40, 4: 4 * bi + 16}[kind])
        r.skip(4)                   # edge scale
    nf, = r.take("i")
    r.skip(nf * vi)
    start = r.o
    nt, = r.take("i")
    names = [text() for _ in range(nt)]
    return start, r.o, names, enc


def rewrite_textures(data: bytes, new_names: list[str]) -> bytes:
    start, end, names, enc = texture_table(data)
    if len(new_names) != len(names):
        raise PmxError("texture count mismatch")
    out = [struct.pack("<i", len(new_names))]
    for name in new_names:
        raw = name.encode("utf-16-le" if enc == 0 else "utf-8")
        out.append(struct.pack("<i", len(raw)) + raw)
    return data[:start] + b"".join(out) + data[end:]


def read_archive(src: Path) -> dict[str, bytes]:
    """{lower-case posix path inside the archive: bytes}, for models and images only."""
    files: dict[str, bytes] = {}
    if src.is_dir():
        for p in src.rglob("*"):
            if p.is_file() and p.suffix.lower() in IMAGE_EXT + (".pmx", ".txt"):
                files[p.relative_to(src).as_posix().lower()] = p.read_bytes()
    else:
        with zipfile.ZipFile(src) as z:
            for info in z.infolist():
                name = info.filename.replace("\\", "/")
                if PurePosixPath(name).suffix.lower() in IMAGE_EXT + (".pmx", ".txt") and info.file_size < 128 * 2**20:
                    files[name.lower()] = z.read(info)
    return files


def find(files: dict[str, bytes], base: str, ref: str) -> bytes | None:
    key = str(PurePosixPath(base) / ref.replace("\\", "/")).lower().lstrip("./")
    return files.get(key) or next((v for k, v in files.items() if k.endswith("/" + key) or k == key), None)


def convert(raw: bytes, max_px: int = MAX_TEXTURE) -> bytes:
    im = Image.open(io.BytesIO(raw))
    im = im.convert("RGBA") if ("A" in im.getbands() or im.mode == "P") else im.convert("RGB")
    im.thumbnail((max_px, max_px), Image.LANCZOS)
    buf = io.BytesIO()
    im.save(buf, "WEBP", quality=90, method=6)
    return buf.getvalue()


def main(argv: list[str]) -> int:
    max_px = MAX_TEXTURE
    if len(argv) == 4 and argv[2] == "--max-texture" and argv[3].isdigit():
        max_px = int(argv[3])
    elif len(argv) != 2:
        print(__doc__)
        return 2
    src, out = Path(argv[0]), Path(argv[1])
    files = read_archive(src)
    pmx_paths = sorted((k for k in files if k.endswith(".pmx")), key=lambda k: -len(files[k]))
    if not pmx_paths:
        print("No .pmx model in the archive.")
        return 1
    main_pmx = pmx_paths[0]
    data = files[main_pmx]
    _, _, names, _ = texture_table(data)
    base = str(PurePosixPath(main_pmx).parent)
    out.mkdir(parents=True, exist_ok=True)
    for old in out.glob("t[0-9][0-9]*.webp"):
        old.unlink()
    new_names, missing, before, after = [], [], 0, 0
    for i, ref in enumerate(names):
        raw = find(files, base, ref)
        new = f"t{i:02d}.webp"
        if raw is None:
            missing.append(ref)
        else:
            webp = convert(raw, max_px)
            (out / new).write_bytes(webp)
            before, after = before + len(raw), after + len(webp)
        new_names.append(new)
    (out / "model.pmx").write_bytes(rewrite_textures(data, new_names))
    rules = next((v.decode("utf-8-sig", "replace") for k, v in files.items() if k.endswith(".txt")), "")
    name = Path(main_pmx).stem.title()
    manifest = {
        "file": "model.pmx",
        "name": name,
        "credit": "Model © miHoYo/HoYoverse; edited by its credited author. Personal, non-commercial use only. "
                  "Not included in the ELYSIA repo.",
        "rules": rules.strip(),
    }
    (out / "model.js").write_text(
        "// Generated by tools/import_model.py. Local only, git-ignored (ADR 0014).\n"
        f"window.ELYSIA_MODEL = {json.dumps(manifest, ensure_ascii=False, indent=2)};\n", encoding="utf-8")
    print(f"{name}: {len(names)} textures ({before / 2**20:.0f} MiB -> {after / 2**20:.0f} MiB) -> {out}")
    if missing:
        print("Missing textures (the model will show them blank):", ", ".join(missing))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
