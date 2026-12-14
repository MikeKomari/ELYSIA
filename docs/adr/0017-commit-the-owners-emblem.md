# 0017. Commit the owner's emblem to the repository

- **Status:** Accepted
- **Date:** 2026-12-14
- **Supersedes:** [0011](0011-emblem-art-stays-local.md)

## Context
[ADR 0011](0011-emblem-art-stays-local.md) kept the traced emblem out of git, so every new PC showed a placeholder until the owner ran the tracer. The owner wants their emblem in the signet everywhere, with no extra step, and chose to keep the repository public.

## Decision
We chose **committing `prototype/signet/assets/signet-shape.js`** over **tracing it locally on each PC**:
- The traced shape file is tracked in git. A fresh clone shows the owner's emblem.
- `tools/trace_signet.py` stays, to re-trace or swap the emblem; its output now overwrites the committed file.
- The theme art pack ([ADR 0013](0013-character-theme-pack-stays-local.md)) and the 3D model ([ADR 0014](0014-mmd-figurine-replaces-signet-in-hud.md)) stay local: this decision covers the emblem only. The model's own rules forbid redistribution.

## Alternatives considered
| Option | Why not |
|---|---|
| Keep tracing locally (ADR 0011) | One more set-up step on every PC; the owner doesn't want it. |
| Make the repo private, then commit | Removes the redistribution concern, but the owner wants the repo public. |

## Consequences
- Good: the owner's emblem works everywhere with no step.
- Bad, accepted by the owner: the public repo redistributes a fan trace of HoYoverse artwork. A takedown request could require removing it from the repo and its history.
- Credit: emblem fan trace by HoYoLAB user "Hanji's"; original design © HoYoverse. Fan project, not affiliated with HoYoverse.
