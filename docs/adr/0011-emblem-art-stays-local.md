# 0011. The signet emblem is traced locally from the owner's image and never committed

- **Status:** Superseded by [0017](0017-commit-the-owners-emblem.md)
- **Date:** 2026-12-06

## Context
The owner wants the signet animation to use a specific emblem image (a fan trace from HoYoLAB of an emblem from a HoYoverse game). Neither the owner nor this project owns that artwork. This repository is **public** on GitHub, so anything committed is redistributed.

## Decision
We chose **a git-ignored, locally generated shape file** over **committing the traced emblem**:
- `tools/trace_signet.py` (committed) turns any one-colour emblem image into `prototype/signet/assets/signet-shape.js`. It splits the emblem into four animated groups (outer ring, inner arcs, body, core).
- `signet-shape.js` is listed in `.gitignore`. The owner runs the script on their own PC with their own image.
- Without the file, the UI falls back to a built-in placeholder design, so the repo still runs for anyone else.

## Alternatives considered
| Option | Why not |
|---|---|
| Commit the traced emblem | Publicly redistributes artwork the project doesn't own. |
| Make the repo private and commit it | Possible later; it only removes the redistribution concern while the repo stays private. |

## Consequences
- Good: the code is shareable; the owner gets their emblem; any other emblem works too.
- Bad: one extra set-up step (run the script once).
- Credit: emblem fan trace by HoYoLAB user "Hanji's"; original design © HoYoverse. Personal use only.
