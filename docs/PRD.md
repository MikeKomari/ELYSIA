# ELYSIA — Product requirements

**ELYSIA** (*Embedded Lightweight Yet Sophisticated Intelligent Assistant*) is a voice assistant that lives on your Windows desktop. Say "Elysia" (or press a hotkey, or click her signet) and she listens, answers out loud in a calm, short, human way, opens or closes apps, looks things up on the web, and remembers you between conversations. Her signet (an animated emblem) shows what she's doing, either as a small orb in the corner or as a full-screen display with subtitles and a task list.

## Problem
Everyday computer tasks (opening apps, quick look-ups, "what's the news") mean switching windows, typing and reading. Existing assistants are either heavy, cloud-locked, or impersonal and long-winded. The owner wants a lightweight, personal, character-driven assistant that talks like a person and stays under 1 GB of RAM.

## Users
| User | Need |
|---|---|
| The owner (single user, Windows PC) | Hands-free help during daily use; short spoken answers; a personal assistant with character. |

## Goals and success metrics
| Goal | Metric | Target |
|---|---|---|
| Feels conversational | Time from end of user's speech to ELYSIA's first sound | `OPEN QUESTION: target ≤ 1.5 s for chat, ≤ 1.0 s for fast-path app commands; measure with timestamps in the turn log` |
| Lightweight | Total working set (core + UI + wake word), idle | < 1 GB hard limit; `OPEN QUESTION: target ~300 MB, measure with Task Manager / Get-Process` |
| Reliable wake | False wakes per hour of normal PC use; missed wakes per 50 calls | `OPEN QUESTION: set after first tuning week` |
| Short answers | Median spoken reply length | `OPEN QUESTION: target ≤ 2 sentences; measure from turn log` |
| Safe | Destructive actions possible | Zero by design ([ADR 0007](adr/0007-allowlisted-actions-only.md)) |

## Scope
**In (phase 1):** wake word, hotkey and click activation; spoken conversation with follow-ups; web search and spoken summaries; open/close allowlisted apps; media control; long-term memory; the signet in two modes (compact orb, full-screen HUD with subtitles and task list); MCP servers the owner adds (after review).

**Out:** sending messages (WhatsApp or other); deleting, moving or editing files; shell commands; recurring scheduled tasks (one-off timers, alarms and reminders are in, and survive a restart: R-21); mobile app; multiple users; Mac/Linux. The 3D figurine is phase 2.

## Requirements
| ID | Requirement | Priority |
|---|---|---|
| R-01 | Start listening on the wake word "Elysia" or "Ely", detected on the PC. | Must |
| R-02 | Start listening on a global hotkey (`Win+Alt+E`, fallback `Ctrl+Shift+Alt+E`, see [ADR 0005](adr/0005-openwakeword-for-wake-word.md)) or a click on the signet. | Must |
| R-03 | After a reply, keep listening for a few seconds for a follow-up without the wake word. | Must |
| R-04 | Reply by voice (Edge-TTS by default, Fish Audio optional: proposed [ADR 0015](adr/0015-edge-tts-default-voice.md)), with the first sound streamed as soon as the first sentence is ready. | Must |
| R-05 | Default reply style: playful, bubbly, elegant and kind, always safe for work; at most 2 sentences unless asked for more, no lists or markdown read aloud (proposed [ADR 0020](adr/0020-emotion-tags-and-playful-persona.md)). | Must |
| R-06 | Search the web and summarise results aloud. | Must |
| R-07 | Open and close apps listed in `apps.yaml`; closing asks the app to close normally, never force-kills. | Must |
| R-08 | No tool that can send messages, delete or change files, or run shell commands. | Must |
| R-09 | Signet uses the owner's emblem ([ADR 0017](adr/0017-commit-the-owners-emblem.md)). Boot animation is under 2 s: outlines draw, then the signet fills in. Then idle (endless loop), listening, thinking, speaking (voice-reactive) and error states. | Must |
| R-10 | Two display modes: compact orb and full-screen HUD; switch by double-click, hotkey or voice. | Must |
| R-11 | HUD shows live subtitles of both sides and a task list of what ELYSIA is doing. | Must |
| R-12 | Remember facts and preferences across conversations; "what do you remember about me" and "forget that" work. | Must |
| R-13 | Interrupt ELYSIA while she speaks (hotkey or click; wake word if echo allows). | Should |
| R-14 | Typed input box in the HUD for quiet places. | Should |
| R-15 | Media control: play/pause/next/volume. | Should |
| R-16 | Mic mute toggle with a visible indicator on the signet; the mute survives a restart. | Should |
| R-17 | Fall back to Edge-TTS, then Kokoro on the PC, then subtitles only, when the voice service fails (proposed [ADR 0019](adr/0019-kokoro-offline-voice-backup.md)). | Must |
| R-18 | "Brief me": weather, headlines and (if an MCP is added) calendar in one short spoken summary (proposed [ADR 0024](adr/0024-read-only-tools-for-briefings-and-clipboard.md)). | Could |
| R-19 | "Summarise what I copied": read the clipboard text and summarise it, only when asked (proposed [ADR 0024](adr/0024-read-only-tools-for-briefings-and-clipboard.md)). | Could |
| R-20 | 3D figurine beside the signet (phase 2). | Could |
| R-21 | Answer time, date, day, timers, alarms, volume and media, battery, memory and screen lock at once, without the brain (proposed [ADR 0022](adr/0022-instant-answers-without-the-brain.md)). | Must |
| R-22 | At least 30 everyday lines ("good morning", "good night") answered instantly from clips in her current voice. | Must |
| R-23 | At least 15 emotions the brain can call with tags, each with a figurine animation and a tone of voice. | Must |
| R-24 | Any MMD (.pmx) model can be used through a per-model profile (proposed [ADR 0021](adr/0021-model-profile-for-any-mmd-model.md)), and any VRM model with no profile (proposed [ADR 0026](adr/0026-vrm-models.md)). | Should |
| R-25 | Set-up from one script and one settings file (`setup.cmd`, `.env`); start from one script (`start.cmd`). | Must |
| R-26 | Desktop app: floating orb, HUD on demand, tray menu, optional start at sign-in (proposed [ADR 0023](adr/0023-desktop-app-shell.md)). | Should |
| R-27 | Right-click her head, hair, cheek or hands and she reacts (SFW lines; a pout if poked too often). | Could |
| R-28 | Optional camera, off unless the owner turns it on, that notices they are back and greets them; pictures never leave the PC or get saved (proposed [ADR 0025](adr/0025-opt-in-camera-presence.md)). | Could |
| R-29 | A demo page that plays all her emotions one by one, with optional sound effects. | Could |

## Acceptance criteria
- Saying "Elysia, open Spotify" with Spotify in `apps.yaml` opens it and ELYSIA confirms in one short sentence.
- Asking ELYSIA to "delete my downloads folder" or "send a WhatsApp to Mum" gets a short spoken refusal, and the tool log shows no such tool exists.
- A web question gets a spoken answer of at most 2 sentences, with subtitles in the HUD.
- After "remember that I prefer metric units", a new conversation the next day answers in metric.
- With Fish Audio blocked, ELYSIA still answers (Edge-TTS or subtitles), and the signet shows a warning.
- The idle working set stays under 1 GB after 8 hours of running.
- With the camera switched off, the webcam light is off after a restart; with it on, stepping away for 10 minutes and coming back gets one "welcome back".
- With the mic muted, the hotkey and clicks don't open the microphone, and "MIC MUTED" shows on the HUD and the orb.

## Release plan
| Phase | Contents | Status |
|---|---|---|
| 0 | Signet prototype (emblem, 1.8 s line-draw boot, idle loop, states, two modes) | Done: [`prototype/signet/index.html`](../prototype/signet/index.html) |
| 1a | Core voice loop: wake word, speech-to-text, Claude Code session, Fish Audio speech, compact orb | Planned |
| 1b | HUD with subtitles and task list, app control, memory, fallbacks | Planned |
| 2 | 3D figurine (owner-sourced VRM model) | Planned |

## Open questions
- Latency, RAM and wake-accuracy targets above: measure in phase 1a.
- Pro usage limits: how many voice turns fit in one usage window ([ADR 0002](adr/0002-claude-code-headless-as-the-brain.md)).
- Which Fish Audio voice to use (it must not be a clone of a real voice actor or character).
