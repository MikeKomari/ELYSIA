"""One-time (and safe to repeat) set-up after the packages are installed. Run by setup.cmd:

    python -m elysia.setup            # do what is missing
    python -m elysia.setup --force    # also redo the theme, model and phrase clips

Each step is idempotent and independent: one failing step is reported and the rest still run.
Nothing here prints a key; .env values are only used to find the owner's art zips.
"""
from __future__ import annotations

import argparse
import importlib.util
import os
import shutil
import subprocess
import sys
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from . import config, console, envfile, paths
from .secrets import KNOWN, get_secret
from .speech import model_files


@dataclass
class Step:
    name: str
    status: str      # ok | skip | fail
    detail: str = ""


def _import_art(tool: str, zip_var: str, target: Path, force: bool, extra: list[str] | None = None) -> Step:
    name = target.name
    src = os.environ.get(zip_var, "").strip().strip('"')
    if not src:
        return Step(name, "skip", f"set {zip_var} in .env to import it")
    if (target / f"{name}.js").exists() and not force:
        return Step(name, "ok", "already imported")
    if not Path(src).exists():
        return Step(name, "fail", f"{zip_var} points to a file that does not exist")
    cmd = [sys.executable, str(paths.repo_root() / "tools" / tool), src, str(target), *(extra or [])]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode:
        lines = (r.stdout + r.stderr).strip().splitlines()
        return Step(name, "fail", lines[-1] if lines else f"exit {r.returncode}")
    return Step(name, "ok", "imported")


def theme(force: bool) -> Step:
    return _import_art("import_theme.py", "ELYSIA_THEME_ZIP",
                       paths.repo_root() / "prototype" / "signet" / "assets" / "theme", force)


def model(force: bool) -> Step:
    px = os.environ.get("ELYSIA_MODEL_MAX_TEXTURE", "").strip()
    return _import_art("import_model.py", "ELYSIA_MODEL_ZIP",
                       paths.repo_root() / "prototype" / "signet" / "assets" / "model", force,
                       ["--max-texture", px] if px.isdigit() else None)


def whisper(settings: config.Settings) -> Step:
    if importlib.util.find_spec("faster_whisper") is None:
        return Step("hearing", "fail", "faster-whisper not installed (voice extras)")
    from .speech.stt import _load_whisper
    _load_whisper(settings.whisper_model)      # downloads once into the Hugging Face cache
    return Step("hearing", "ok", f"Whisper {settings.whisper_model} ready")


def kokoro() -> Step:
    if model_files.kokoro_ready():
        return Step("offline voice", "ok", "already downloaded")
    last = [-1]

    def progress(name, done, total):
        pct = done * 100 // max(total, 1)
        if pct // 10 != last[0]:
            last[0] = pct // 10
            print(f"    {name}: {pct}%", flush=True)
    model_files.fetch_kokoro(progress=progress)
    return Step("offline voice", "ok", "Kokoro downloaded (~120 MB)")


def phrases(settings: config.Settings, force: bool) -> Step:
    from . import phrases as ph
    made, ready, total = ph.render_missing(settings, force=force)
    if ready < total:
        return Step("phrases", "fail", f"{ready} of {total} clips ready: her voice was unreachable. "
                    "The rest are spoken live (a little slower); run setup.cmd again when online")
    return Step("phrases", "ok", f"all {total} clips ready ({made} new)")


def claude() -> Step:
    if shutil.which("claude"):
        return Step("Claude Code", "ok", "found")
    return Step("Claude Code", "fail", "not found: install it and run `claude` once to sign in")


def keys() -> Step:
    have = [k.removesuffix("_api_key") for k in KNOWN if get_secret(k)]
    return Step("keys", "ok" if have else "skip", ", ".join(have) if have else "none set (all optional)")


def run(force: bool = False) -> list[Step]:
    envfile.load(envfile.default_path())
    settings = config.load_settings()
    steps: list[tuple[str, Callable[[], Step]]] = [
        ("theme", lambda: theme(force)),
        ("model", lambda: model(force)),
        ("hearing", lambda: whisper(settings)),
        ("offline voice", kokoro),
        ("phrases", lambda: phrases(settings, force)),
        ("Claude Code", claude),
        ("keys", keys),
    ]
    results: list[Step] = []
    for name, fn in steps:
        print(console.hint(f"- {name}…"), flush=True)
        try:
            step = fn()
        except Exception as exc:     # keep going: report it, run the rest
            step = Step(name, "fail", f"{type(exc).__name__}: {exc}")
        results.append(step)
        print(f"  {step.status.upper():4} {step.detail}", flush=True)
    return results


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m elysia.setup", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--force", action="store_true", help="redo the theme, model and phrase clips")
    args = ap.parse_args(argv)
    results = run(args.force)
    failed = [s for s in results if s.status == "fail"]
    print()
    print(console.hint("Set-up finished." if not failed else
                       f"Set-up finished with {len(failed)} problem(s): " + ", ".join(s.name for s in failed)))
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
