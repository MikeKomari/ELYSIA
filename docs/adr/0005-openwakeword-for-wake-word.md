# 0005. Use openWakeWord for "Elysia" / "Ely", plus hotkey and click

- **Status:** Proposed
- **Date:** 2026-12-06

## Context
ELYSIA listens all the time for her name. That listening must stay on the machine (privacy), use little CPU and RAM, and accept custom words ("Elysia", "Ely").

## Decision
We chose **openWakeWord** over **Picovoice Porcupine** because it is open source, needs no account key, and supports custom words trained on synthetic speech. A global hotkey and a click on the signet also start listening, so ELYSIA still works if the wake word misfires.

**Hotkey:** `Win+Alt+E` (E for Elysia). It isn't in Windows 11's default shortcut list, and the Win key means it can't clash with typing (unlike `Ctrl+Alt+<letter>`, which equals `AltGr+<letter>` on many keyboard layouts and types characters such as €). ELYSIA registers it at start-up. If another app already holds it, she says so and uses the fallback `Ctrl+Shift+Alt+E`. Both can be changed in `settings.yaml`.

## Alternatives considered
| Option | Why not |
|---|---|
| Picovoice Porcupine | Very accurate, but needs an access key and its free tier is restricted. |
| Vosk keyword spotting | Heavier model, and less accurate on a single custom word. |

## Consequences
- Good: no audio leaves the PC before the wake word; free.
- Bad: custom models need training and tuning. `OPEN QUESTION:` measure false triggers per hour with music and calls running, and misses per 50 calls.
