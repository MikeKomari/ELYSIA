# 0014. An MMD figurine, loaded locally, replaces the signet in the HUD

- **Status:** Proposed
- **Date:** 2026-12-09
- **Would supersede:** [0010](0010-figurine-in-phase-2.md)

## Context
[ADR 0010](0010-figurine-in-phase-2.md) planned the 3D figurine for phase 2, in VRM format. The owner now has a Cyrene model, but it is an MMD model (`.pmx`, 55,830 vertices, 19 textures, 570 bones, 84 facial morphs, 447 physics bodies). Converting it to VRM is a manual Blender job that loses some physics and expressions. The model's own rules allow edits but forbid redistribution, commercial use, and 18+, extreme or gory content. This repository is public. The owner wants her to talk and move, the signet to give way to her when she is present, and a button to turn her off to save resources.

## Decision
We chose **loading the `.pmx` directly with three.js** over **converting to VRM**:
- **Engine:** three.js **0.171.0, pinned and vendored** in `prototype/signet/vendor/three/` (2 MB). It is the last release that ships `MMDLoader` and `MMDAnimationHelper`; later releases removed them. Physics uses ammo.js (wasm), loaded only when the model loads.
- **Animation is procedural, no motion files:** breathing, sway, a small bow on appearing, looking toward the mouse, a pose per state (listening leans in, thinking looks up, error looks down), blinking every 2–6 s, and a per-state expression. While speaking, the mouth cycles through the vowel morphs at the speech level the core already sends; with no voice output (voice off, or the voice service failing), it moves from her subtitle text instead. Random flourishes play every few seconds while she talks and now and then when idle: a wink, a finger to her cheek with a blush, a head tilt with a closed-eye smile, a nod, star eyes. Hair and cloth move by physics.
- **Placement:** in the HUD, when the model is ready, she replaces the signet: a **half-body shot** (waist up), with the rings dimmed behind her. Compact mode keeps the signet orb.
- **Lite mode:** the `LITE MODE` button or the `M` key unloads the model completely (geometry, textures, WebGL context) and turns off decorative effects (sky, scanlines, ring spin). The choice is saved in the browser. The signet comes back.
- **Kept local:** `tools/import_model.py <model.zip> prototype/signet/assets/model` writes the model with ASCII texture names and WebP textures of at most 2048 px. That folder is git-ignored, like [ADR 0011](0011-emblem-art-stays-local.md) and [ADR 0013](0013-character-theme-pack-stays-local.md).
- **Served over http:** browsers block module, model and wasm loads from `file://`, so `python -m elysia --dev` serves `prototype/signet/` on the bridge's own port (127.0.0.1 only, GET only, files under that folder only, `Host` must be the loopback address). Opened from disk, the page falls back to the signet.
- **Rendering cost is bounded:** at most 30 frames a second, only while the HUD is shown and the window is visible, pixel ratio at most 1.5, no outline pass.

## Alternatives considered
| Option | Why not |
|---|---|
| Convert to VRM (ADR 0010's plan) | A manual Blender step for every model update; loses physics bodies and some expressions. |
| Latest three.js with a community MMD loader | Adds an unmaintained third-party dependency; the pinned official loader works today. |
| Pre-recorded motion files (`.vmd`) | Large files of uncertain licence; procedural motion reacts to state and speech level for free. |
| Keep the signet and show her beside it | Cluttered, and twice the visual cost. The owner chose to replace it. |

## Consequences
- Good: she talks, blinks, breathes and reacts to each state; no conversion step; one key turns her off.
- Bad: three.js is pinned to an old release; upgrading means replacing the MMD loader.
- Bad: memory. Her textures take about 116 MiB of GPU memory at 2048 px (about 30 MiB with `--max-texture 1024`). Total RAM must still stay under 1 GB: **measure the WebView2 working set on Windows with the model on and off** before release. Lite mode is the fallback.
- If the model is missing, fails to load, or the page is opened from disk, the HUD shows the signet as before.
- Credit: model © miHoYo/HoYoverse, edited by its credited author. Personal, non-commercial use only, not in this repo.
