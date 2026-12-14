# Backlog

Ideas the owner wants, not yet designed or built. Each needs an ADR before it is built.

| Item | What the owner asked for | Notes for the design |
|---|---|---|
| Camera, opt-in | An optional camera the owner turns on, so she can see them (for example, notice they are back). Off by default. | Privacy first: off unless switched on in SETTINGS, a visible indicator while on, frames processed on the PC only. Check the RAM budget (1 GB) before choosing a model. |
| Click to interact | Click her cheek or hair and she reacts, like in the game (a giggle, a blush, a pout if poked too often). | Raycast the click onto the model's mesh; map hit areas (head, hair, cheek, hands) in the model profile; react with an emotion and an instant phrase clip. Keep it SFW. |
| VRM models | VRoid / VRM models as well as MMD ([ADR 0021](adr/0021-model-profile-for-any-mmd-model.md)). | `three-vrm` loader; VRM has standard bone and expression names, so its profile is simpler. |
| Persistent timers | Timers and alarms that survive a restart ([ADR 0022](adr/0022-instant-answers-without-the-brain.md)). | Store in SQLite; on start-up, ring overdue ones with "You missed a timer". |
| More phrasings | Quick tools that catch more ways of asking. | Widen from real misses in the logs (turns that went to the brain but were simple). |
