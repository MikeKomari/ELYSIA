# Backlog

Ideas the owner wants, not yet designed or built. Each needs an ADR before it is built.

| Item | What the owner asked for | Notes for the design |
|---|---|---|
| More phrasings | Quick tools that catch more ways of asking. | Widen from real misses in the logs (turns that went to the brain but were simple). |
| Custom wake-word verifier | Fewer false wakes, tuned to the owner's own voice. | openWakeWord can train a small verifier from a few recordings of the owner. Load it next to the wake model; needs an ADR change to 0005. |
| Windows measurements | Confirm RAM and CPU of the camera on the owner's PC. | Measure on Windows: camera on vs off, a real webcam's check time. Update ADR 0025 with the numbers. |
