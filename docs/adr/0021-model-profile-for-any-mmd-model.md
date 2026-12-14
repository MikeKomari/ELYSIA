# 0021. Any MMD model through a per-model profile; VRM later

- **Status:** Proposed
- **Date:** 2026-12-14
- **Builds on:** [0014](0014-mmd-figurine-replaces-signet-in-hud.md)

## Context
The figurine code named one model's bones and expressions directly. Others should be able to use their own model.

## Decision
We chose **a profile per model, written by the importer** over **a fixed list of standard names**:
- `tools/import_model.py` reads the model's bone and expression names from the `.pmx` and maps each part the figurine animates (head, arms, fingers, wink, smile, blush, ...) to the model's own name, using the usual MMD names (Japanese standard, then common English and Chinese ones).
- The profile goes into the git-ignored `model.js`, with model-specific numbers (cheek and wave poses, framing). Parts the model lacks are listed and skipped, never an error.
- `--profile my.json` merges the owner's own mapping on import.
- VRM (VRoid) models are later: they need a different loader (`three-vrm`) and expression set. Now done: [ADR 0026](0026-vrm-models.md).

## Alternatives considered
| Option | Why not |
|---|---|
| Standard Japanese names only | Many models use English or Chinese names and would lose expressions silently. |
| VRM now | Common for VTubers, but a second loader and rig; the owner chose PMX first. |

## Consequences
- Good: a new model works after one import; tuning is one JSON edit.
- Bad: the hand poses (finger to cheek, wave) were found for the first model. On other models they may miss and need tuning in the profile.
