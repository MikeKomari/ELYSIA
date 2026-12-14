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
- Timers and alarms live in memory only and show in the task list.

## Alternatives considered
| Option | Why not |
|---|---|
| Brain with a clock tool | Correct, but slow and uses the usage limit for trivia. |
| Fuzzy or intent-model matching | Catches more phrasings, but wrongly grabs real questions. Strict first; widen from logs. |

## Consequences
- Good: answers in well under a second, offline, no usage.
- Bad: timers and alarms are **lost if ELYSIA restarts** (see failure modes). Persisting them is later work.
- Bad: phrasing outside the patterns goes to the brain (slower, still correct).
- Bad: this brings "reminders" into scope, which the PRD had out. Only short in-memory timers, alarms and reminders are in; scheduled tasks across restarts stay out.
