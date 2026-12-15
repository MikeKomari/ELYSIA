# 0022. Instant answers without the brain: quick tools and phrase clips

- **Status:** Proposed
- **Date:** 2026-12-14
- **Changes:** [PRD scope](../PRD.md#scope) ("scheduled tasks and reminders" out of scope)

## Context
Asking the time took a full brain turn (seconds, and part of the usage limit). The owner wants common requests answered at once, with no LLM call, and everyday lines ("good morning") spoken instantly.

## Decision
We chose **strict whole-sentence matching before the brain** over **letting the brain call tools**:
- **Quick tools** (`orchestrator/quick.py`): time, date, day; timers, reminders and alarms; volume up/down, mute, play/pause, next, previous; battery, memory use; lock screen. Each pattern must match the whole sentence ("hey Elysia" and "please" allowed), so "what time does the shop close?" still goes to the brain.
- **Phrases** (`defaults/phrases.yaml`): 34 everyday lines, 45 replies, each with an emotion. `setup.cmd` makes each reply once as a WAV clip in her current voice (`%LOCALAPPDATA%\ELYSIA\phrases\<voice>`). A change of voice means a new folder, and the core remakes missing clips in the background. Until a clip exists, the line is spoken live.
- Order per turn: quick tools, phrases, app fast path, brain.
- Timers and alarms show in the task list and are saved in SQLite. After a restart, future ones are set again; ones that came due while ELYSIA was off (within 12 hours) are announced once ("While I was away, ... came due").
- The same clip mechanism voices her reactions when the owner right-clicks her head, hair, cheek or hands (a left click always means "talk") (a pout if poked four times in 20 seconds), and her "welcome back" line for the opt-in camera ([ADR 0025](0025-opt-in-camera-presence.md)).

## Alternatives considered
| Option | Why not |
|---|---|
| Brain with a clock tool | Correct, but slow and uses the usage limit for trivia. |
| Fuzzy or intent-model matching | Catches more phrasings, but wrongly grabs real questions. Strict first; widen from logs. |

## Consequences
- Good: answers in well under a second, offline, no usage.
- Good: timers and alarms survive a restart. One that came due while ELYSIA was off rings late, once, not on time.
- Bad: phrasing outside the patterns goes to the brain (slower, still correct).
- Bad: this brings "reminders" into scope, which the PRD had out. Timers, alarms and reminders are in, and survive a restart; recurring scheduled tasks stay out.
