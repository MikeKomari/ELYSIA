# 0006. Signet UI: Tauri window rendering SVG with CSS 3D (no WebGL)

- **Status:** Accepted
- **Date:** 2026-12-06

## Context
The signet needs a boot animation, an endless idle loop, reactions to each state (listening, thinking, speaking), and two display modes: a compact floating orb and a full-screen HUD with subtitles and a task list. Total RAM must stay under 1 GB, with about 300 MB as the target.

## Decision
- **Window shell:** we chose **Tauri** over **Electron** because Tauri uses the WebView2 engine built into Windows instead of bundling Chromium. That means less memory and a smaller install (`OPEN QUESTION: measure working set of both with the prototype page`).
- **Rendering:** we chose **SVG + CSS 3D transforms** over **Three.js/WebGL**. The emblem (traced to SVG paths, see [ADR 0011](0011-emblem-art-stays-local.md)) is stacked into depth layers that tilt in 3D. The boot animation draws the emblem's outlines, then fills the signet in, in under 2 seconds. Animations run on the GPU compositor and need no 3D library. Prototype: [`prototype/signet/index.html`](../../prototype/signet/index.html).

## Alternatives considered
| Option | Why not |
|---|---|
| Electron | Easiest toolchain, but bundles its own Chromium: more RAM and disk. |
| pywebview (Python) | Keeps one language, but transparent, click-through overlay windows on WebView2 are less reliable. |
| Three.js / WebGL | Real lighting and bloom, but larger and more GPU work for a flat emblem. Revisit for the phase-2 figurine, which needs it. |

## Consequences
- Good: no 3D library; the same page serves both modes.
- Bad: Tauri needs the Rust toolchain at build time; fake 3D has no real lighting.
- Accepted risk: the phase-2 figurine will add Three.js and a VRM loader, raising UI memory (see [ADR 0010](0010-figurine-in-phase-2.md)).
