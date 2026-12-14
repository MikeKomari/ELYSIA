# 0026. VRM models as well as MMD

- **Status:** Proposed
- **Date:** 2026-12-14
- **Changes:** [ADR 0021](0021-model-profile-for-any-mmd-model.md) ("VRM later")

## Context
ADR 0021 made any MMD model work through a profile and left VRM (VRoid, VTuber models) for later. VRM has standard humanoid bone names and a standard set of expressions, so one built-in profile fits every VRM model.

## Decision
We chose **loading VRM with `three-vrm` inside the same figurine** over **a second, separate figurine**:
- `tools/import_model.py` accepts a `.vrm` file (or a zip with one), copies it as `model.vrm`, and keeps the model's own name, authors and usage terms in `model.js`.
- The figurine loads it with three.js's GLTF loader and `@pixiv/three-vrm` 3.6 (MIT, vendored, loaded only for VRM models). The same 21 emotions, idle motion, lip movement and click reactions drive it through the built-in VRM profile: humanoid bones, VRM expressions (`aa`, `blink`, `happy`, ...), arms lowered from the T-pose, and finger-to-cheek and wave poses found the same way as for MMD.
- VRM's own spring bones move hair and clothes; ammo.js is not loaded for VRM.
- The page's CSP allows `blob:` loads, which the loader uses for textures inside the file.

## Alternatives considered
| Option | Why not |
|---|---|
| Convert VRM to MMD | A manual Blender job per model. |
| A separate VRM page | Two copies of every animation to maintain. |

## Consequences
- Good: drop in a VRoid export and she works, no profile to write.
- Bad: VRM has no standard blush, heart-eyes or sparkle expressions; those parts of an emotion are skipped unless the model adds them (map them in `model.js`).
- Bad: textures inside a VRM are used as they are. A heavy export costs GPU memory; export with 1024 px textures.
