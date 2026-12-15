"""Import an MMD model (.pmx + textures, zipped or in a folder) or a VRM model (.vrm, e.g. from VRoid) for the
signet UI's 3D figurine (ADR 0014, ADR 0026).

    python tools/import_model.py <model.zip|model.vrm> prototype/signet/assets/model [--max-texture 1024] [--profile p.json]

A VRM file is copied as it is (model.vrm): VRM has standard bone and expression names, so it needs no profile.
Its own usage terms (license, author) are read from the file and kept in model.js. The rest of this note is MMD:

What it does, so the browser can load it fast and safely:
- reads the archive in memory (never extracts its paths), picks the main .pmx (the largest one);
- renames every texture the model uses to plain ASCII (t00.webp, t01.webp, ...) and rewrites the
  model's texture table to match, so file names never break on Windows or over HTTP;
- shrinks textures to at most 2048 px (the 4096 px ones dominate GPU memory) and stores them as WebP;
  --max-texture 1024 cuts their GPU memory about 4x (~116 MiB -> ~30 MiB) at some loss of detail;
- writes model.js with the file name, the model's own name, its usage rules and a profile: which of the
  model's bones and expressions play each part (head, wink, smile, ...), found by their usual MMD names.
  Any MMD model works; parts it lacks are skipped. Edit the profile in model.js to fine-tune, or pass
  --profile my-profile.json to merge your own (see docs/runbook.md "Use your own model").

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


# ---- names of bones and morphs, for the profile ----
def pmx_names(data: bytes) -> tuple[str, list[str], list[str]]:
    """(model name, bone names, morph names) from a PMX 2.x file."""
    if data[:4] != b"PMX ":
        raise PmxError("not a PMX file")
    r = _Reader(data)
    r.skip(8)
    n, = r.take("B")
    enc, add_vec, vi, ti, mi, bi, mo, ri = r.take(f"{n}B")[:8]

    def text() -> str:
        ln, = r.take("i")
        raw = data[r.o:r.o + ln]
        r.skip(ln)
        return raw.decode("utf-16-le" if enc == 0 else "utf-8", "replace")

    name = text()
    for _ in range(3):
        text()
    nv, = r.take("i")
    for _ in range(nv):
        r.skip(32 + 16 * add_vec)
        kind, = r.take("B")
        r.skip({0: bi, 1: 2 * bi + 4, 2: 4 * bi + 16, 3: 2 * bi + 40, 4: 4 * bi + 16}[kind])
        r.skip(4)
    nf, = r.take("i")
    r.skip(nf * vi)
    nt, = r.take("i")
    for _ in range(nt):
        text()
    nm, = r.take("i")
    for _ in range(nm):                       # materials
        text(); text()
        r.skip(16 + 12 + 4 + 12 + 1 + 16 + 4)  # diffuse, specular, power, ambient, flags, edge colour, edge size
        r.skip(2 * ti + 1)                    # texture, sphere texture, sphere mode
        shared, = r.take("B")
        r.skip(1 if shared else ti)
        text()
        r.skip(4)
    bones = []
    nb, = r.take("i")
    for _ in range(nb):
        bones.append(text()); text()
        r.skip(12 + bi + 4)
        flags, = r.take("H")
        r.skip(bi if flags & 0x1 else 12)
        if flags & 0x300:
            r.skip(bi + 4)
        if flags & 0x400:
            r.skip(12)
        if flags & 0x800:
            r.skip(24)
        if flags & 0x2000:
            r.skip(4)
        if flags & 0x20:
            r.skip(bi + 8)
            links, = r.take("i")
            for _ in range(links):
                r.skip(bi)
                limited, = r.take("B")
                if limited:
                    r.skip(24)
    morphs = []
    nmo, = r.take("i")
    per = {0: mo + 4, 1: vi + 12, 2: bi + 28, 3: vi + 16, 4: vi + 16, 5: vi + 16, 6: vi + 16, 7: vi + 16,
           8: mi + 1 + 28 * 4, 9: mo + 4, 10: ri + 1 + 24}
    for _ in range(nmo):
        morphs.append(text()); text()
        r.skip(1)
        kind, count = r.take("Bi")
        r.skip(per[kind] * count)
    return name, bones, morphs


# Parts the figurine animates -> usual names in MMD models (Japanese standard first, then common variants).
BONES = {
    "center": ["センター", "center"], "groove": ["グルーブ", "groove"],
    "upper": ["上半身", "upper body"], "upper2": ["上半身2", "upper body2"],
    "neck": ["首", "neck"], "head": ["頭", "head"], "eyes": ["両目", "eyes"],
    "shoulder_l": ["左肩", "shoulder_L"], "shoulder_r": ["右肩", "shoulder_R"],
    "arm_l": ["左腕", "arm_L"], "arm_r": ["右腕", "arm_R"],
    "elbow_l": ["左ひじ", "elbow_L"], "elbow_r": ["右ひじ", "elbow_R"],
    "wrist_l": ["左手首", "wrist_L"], "wrist_r": ["右手首", "wrist_R"],
    **{f"{f}{k}_r": [f"右{jp}{kj}", f"{en}{k}_R"]
       for f, jp, en in (("index", "人指", "index"), ("middle", "中指", "middle"), ("ring", "薬指", "ring"),
                         ("little", "小指", "little"))
       for k, kj in (("1", "１"), ("2", "２"), ("3", "３"))},
    "thumb1_r": ["右親指１", "thumb1_R"], "thumb2_r": ["右親指２", "thumb2_R"],
}
MORPHS = {
    "a": ["あ", "a"], "i": ["い", "i"], "u": ["う", "u"], "e": ["え", "e"], "o": ["お", "o"],
    "blink": ["まばたき", "blink"], "wink": ["ウィンク", "wink"], "wink_r": ["ウィンク右", "wink_R"],
    "laugh": ["笑い", "smile_eye", "笑"], "smile": ["口角上げ", "にっこり", "mouth_smile"],
    "joy": ["喜び", "joy"], "blush": ["脸红", "赤面", "頬染め", "blush", "照れ"], "shy": ["照れ", "shy"],
    "sparkle": ["星目", "キラキラ", "star"], "heart": ["はぁと", "ハート", "heart"],
    "surprised": ["びっくり", "surprised"], "smug": ["にやり", "にやり２", "grin"],
    "troubled": ["困る", "troubled"], "sad": ["悲しい", "sad"], "angry": ["怒り", "angry"],
    "pout": ["ω", "ω□", "むっ", "pout"], "half_eyes": ["じと目", "ジト目", "なごみ", "half"],
}


def build_profile(bones: list[str], morphs: list[str]) -> dict:
    def pick(names: list[str], table: dict[str, list[str]]) -> dict[str, str]:
        exact = {n: n for n in names}
        loose = {n.strip().lower(): n for n in names}
        found = {}
        for part, options in table.items():
            for o in options:
                hit = exact.get(o) or loose.get(o.strip().lower())
                if hit:
                    found[part] = hit
                    break
        return found
    b, m = pick(bones, BONES), pick(morphs, MORPHS)
    return {"bones": b, "morphs": m,
            "missing": sorted(set(BONES) - set(b)) + sorted(set(MORPHS) - set(m)),
            # model-specific numbers, tuned for the first model; adjust for yours
            "cheek_pose": {"arm": [-2, 1.29, -1.09], "elbow": [-1.01, 2.39, -0.69], "wrist": [-0.61, 0.38, 0.62],
                           "curl": 1.1},
            "wave_pose": {"arm": [3.39, 0.32, -1.76], "elbow": [0.1, 3.08, -0.9], "wrist": [0, 0, 0]},
            "framing": {"head_margin": 4.2, "bottom": 0.56}}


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
            if p.is_file() and p.suffix.lower() in IMAGE_EXT + (".pmx", ".vrm", ".txt"):
                files[p.relative_to(src).as_posix().lower()] = p.read_bytes()
    else:
        with zipfile.ZipFile(src) as z:
            for info in z.infolist():
                name = info.filename.replace("\\", "/")
                if PurePosixPath(name).suffix.lower() in IMAGE_EXT + (".pmx", ".vrm", ".txt") and info.file_size < 128 * 2**20:
                    files[name.lower()] = z.read(info)
    return files


def vrm_meta(data: bytes) -> dict:
    """Name, authors and usage terms from a .vrm file (a binary glTF with VRM 0.x or 1.0 data)."""
    if len(data) < 20 or data[:4] != b"glTF":
        raise PmxError("not a VRM file (no glTF header)")
    size, kind = struct.unpack_from("<I4s", data, 12)
    if kind != b"JSON":
        raise PmxError("not a VRM file (no JSON chunk)")
    ext = json.loads(data[20:20 + size]).get("extensions", {})
    if "VRMC_vrm" in ext:
        m = ext["VRMC_vrm"].get("meta", {})
        terms = [f"License: {m.get('licenseUrl', 'not given')}",
                 f"Commercial use: {m.get('commercialUsage', 'not given')}",
                 f"Redistribution allowed: {m.get('allowRedistribution', False)}"]
        return {"version": "1.0", "name": m.get("name") or "", "authors": [a for a in m.get("authors", []) if a],
                "rules": "\n".join(terms + ([f"Other terms: {m['otherLicenseUrl']}"] if m.get("otherLicenseUrl") else []))}
    if "VRM" in ext:
        m = ext["VRM"].get("meta", {})
        terms = [f"License: {m.get('licenseName', 'not given')}", f"Allowed users: {m.get('allowedUserName', 'not given')}",
                 f"Commercial use: {m.get('commercialUssageName', 'not given')}"]
        return {"version": "0.x", "name": m.get("title") or "", "authors": [m["author"]] if m.get("author") else [],
                "rules": "\n".join(terms + ([f"Other terms: {m['otherPermissionUrl']}"] if m.get("otherPermissionUrl") else []))}
    raise PmxError("this file has no VRM data (a plain glTF/GLB model?)")


def import_vrm(name: str, data: bytes, out: Path, extra: dict) -> int:
    try:
        meta = vrm_meta(data)
    except (PmxError, ValueError, struct.error) as exc:
        print(f"Can't read {name}: {exc}")
        return 1
    out.mkdir(parents=True, exist_ok=True)
    for old in [*out.glob("t[0-9][0-9]*.webp"), out / "model.pmx"]:
        old.unlink(missing_ok=True)                 # a previous MMD model's files
    (out / "model.vrm").write_bytes(data)
    title = meta["name"] or Path(name).stem.title()
    by = ", ".join(meta["authors"])
    manifest = {
        "file": "model.vrm",
        "format": "vrm",
        "name": title,
        "credit": (f"Model by {by.rstrip('.')}. " if by else "") + "Used under its own terms (see rules). Not included in the ELYSIA repo.",
        "rules": meta["rules"],
        "profile": {k: v for k, v in extra.items() if isinstance(v, dict)},
    }
    (out / "model.js").write_text(
        "// Generated by tools/import_model.py. Local only, git-ignored (ADR 0014).\n"
        f"window.ELYSIA_MODEL = {json.dumps(manifest, ensure_ascii=False, indent=2)};\n", encoding="utf-8")
    print(f"{title} (VRM {meta['version']}, {len(data) / 2**20:.0f} MiB) -> {out}")
    print(meta["rules"])
    if len(data) > 60 * 2**20:
        print("This file is large; its textures may use a lot of GPU memory. A lighter export (1024 px textures) helps.")
    return 0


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
    max_px, extra, args = MAX_TEXTURE, {}, list(argv)
    try:
        if "--max-texture" in args:
            i = args.index("--max-texture")
            max_px = int(args[i + 1])
            del args[i:i + 2]
        if "--profile" in args:
            i = args.index("--profile")
            extra = json.loads(Path(args[i + 1]).read_text(encoding="utf-8"))
            del args[i:i + 2]
    except (IndexError, ValueError, OSError) as exc:
        print(f"Bad option: {exc}\n{__doc__}")
        return 2
    if len(args) != 2:
        print(__doc__)
        return 2
    src, out = Path(args[0]), Path(args[1])
    if src.suffix.lower() == ".vrm":
        return import_vrm(src.name, src.read_bytes(), out, extra)
    files = read_archive(src)
    vrms = sorted((k for k in files if k.endswith(".vrm")), key=lambda k: -len(files[k]))
    if vrms and not any(k.endswith(".pmx") for k in files):
        return import_vrm(PurePosixPath(vrms[0]).name, files[vrms[0]], out, extra)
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
    try:
        _, bones, morphs = pmx_names(data)
        profile = build_profile(bones, morphs)
    except (PmxError, struct.error, KeyError) as exc:
        print(f"Could not read bone and expression names ({exc}); using the standard MMD names.")
        profile = build_profile([], [])
        profile["bones"] = {k: v[0] for k, v in BONES.items()}
        profile["morphs"] = {k: v[0] for k, v in MORPHS.items()}
    for key in ("bones", "morphs", "cheek_pose", "wave_pose", "framing", "hit", "physics"):
        if isinstance(extra.get(key), dict):
            profile.setdefault(key, {}).update(extra[key])
    manifest = {
        "file": "model.pmx",
        "name": name,
        "credit": "Model by its credited authors (see its rules). Personal use only. Not included in the ELYSIA repo.",
        "rules": rules.strip(),
        "profile": profile,
    }
    (out / "model.js").write_text(
        "// Generated by tools/import_model.py. Local only, git-ignored (ADR 0014).\n"
        f"window.ELYSIA_MODEL = {json.dumps(manifest, ensure_ascii=False, indent=2)};\n", encoding="utf-8")
    print(f"{name}: {len(names)} textures ({before / 2**20:.0f} MiB -> {after / 2**20:.0f} MiB) -> {out}")
    if profile["missing"]:
        print("Parts this model lacks (those animations are skipped):", ", ".join(profile["missing"]))
    if missing:
        print("Missing textures (the model will show them blank):", ", ".join(missing))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
