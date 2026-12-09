# 0013. A character theme pack, imported locally and never committed

- **Status:** Accepted
- **Date:** 2026-12-09

## Context
The owner wants the signet UI and terminal styled after Cyrene (Honkai: Star Rail), using an art pack of official game images (splash art, icons) downloaded from skowt.cc. The pack's own notice says the files belong to HoYoverse and are for personal, non-commercial fan use. This repository is public. [ADR 0011](0011-emblem-art-stays-local.md) already keeps the traced emblem out of git for the same reason.

## Decision
We chose **a git-ignored, locally imported theme pack** over **committing the art**, following ADR 0011:
- `tools/import_theme.py <pack.zip> prototype/signet/assets/theme` reads the pack in memory, writes web-sized WebP pictures and a `theme.js` manifest, and embeds the small skill icons in it (CSS masks can't load files when the page is opened from disk).
- `prototype/signet/assets/theme/` is in `.gitignore`. Without it, the UI keeps its default look.
- **Restrained by design:** a dim blurred sky, muted colours, skill icons as state and task glyphs, and her portrait beside her subtitles. Full character art, the filigree frame, drifting petals and the arch behind the signet were tried and dropped: too busy and too bright.
- The terminal gets matching pastel colours (`core/elysia/console.py`). It contains colours only, no art, so it is committed.

## Alternatives considered
| Option | Why not |
|---|---|
| Commit the art | Publicly redistributes artwork the project doesn't own. |
| Use every asset (character art, frame, petals) | Tried: the HUD became cluttered and too bright to read. |

## Consequences
- Good: the owner gets a Cyrene look; anyone else gets the default look; another character's pack works the same way if its file names match.
- Bad: one more set-up step on each PC. Adds well under 100 KB of images to the UI.
- Credit: art © HoYoverse (miHoYo), via skowt.cc. Personal use only.
