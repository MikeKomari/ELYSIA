# ELYSIA — Technical design

## Overview
ELYSIA runs as two small programs on a Windows PC. The **core**, written in Python, handles the microphone, wake word, speech services, conversation and actions. The **signet UI**, a Tauri window, draws the animated emblem, subtitles and task list. The thinking is done by **Claude Code**, running in the background on the owner's Claude Pro subscription. Claude can only act through a short list of safe tools that ELYSIA provides: open or close an app, control media, open a link, or remember something. Fish Audio turns her replies into speech.

Status: design only. The signet prototype exists; no core code yet.

## Scope and non-goals
- **In scope:** everything in [PRD §Scope](PRD.md#scope), phase 1.
- **Non-goals:** multiple users, remote access, mobile, scheduled tasks, any destructive action, Mac/Linux.

## Architecture
- **L0** ([`architecture/L0-context.puml`](architecture/L0-context.puml)): the owner talks to ELYSIA. ELYSIA uses Anthropic (through Claude Code), Fish Audio and the web, and opens or closes Windows apps.
- **L1** ([`architecture/L1-containers.puml`](architecture/L1-containers.puml)): five local parts (signet UI, core, Claude Code CLI, tools MCP server, SQLite memory), plus config and secrets. Only the core talks to Fish Audio; only Claude Code talks to Anthropic.

## Components
| Name | Responsibility | Tech | Path in repo |
|---|---|---|---|
| Signet UI | Signet animation, compact/HUD modes, subtitles, task list, typed input | Tauri 2 + WebView2, SVG + CSS 3D | `ui/` (planned); prototype `prototype/signet/` |
| Emblem tracer | Turns the owner's emblem image into the git-ignored shape file the UI animates | Python, OpenCV, potracer | `tools/trace_signet.py` |
| Core · audio | Mic capture (16 kHz mono), playback, output level for the signet | `sounddevice` | `core/elysia/audio/` (planned) |
| Core · wake | Wake word "Elysia"/"Ely"; global hotkey `Win+Alt+E` (fallback `Ctrl+Shift+Alt+E`) | openWakeWord (ONNX), Win32 `RegisterHotKey` | `core/elysia/wake/` (planned) |
| Core · speech | End-of-speech detection; speech-to-text; streaming text-to-speech | Silero VAD or WebRTC VAD; Fish Audio ASR/TTS; Edge-TTS fallback | `core/elysia/speech/` (planned) |
| Core · orchestrator | State machine (boot → idle → listening → thinking → speaking → idle/error), fast-path intents, sentence chunking | Python `asyncio` | `core/elysia/orchestrator/` (planned) |
| Core · brain | Starts and supervises the Claude Code process; parses the stream-json events | `asyncio.subprocess` | `core/elysia/brain/` (planned) |
| Core · UI bridge | WebSocket server on 127.0.0.1 with a per-launch token | `websockets` | `core/elysia/ui_bridge/` (planned) |
| Tools MCP server | Allowlisted tools (see [ADR 0007](adr/0007-allowlisted-actions-only.md)) | Python MCP SDK, stdio | `core/elysia/tools_mcp/` (planned) |
| Memory | Conversations, turns, memories, tasks | SQLite + FTS5, WAL | `%LOCALAPPDATA%\ELYSIA\elysia.db` |

## Data model
See [`architecture/erd.puml`](architecture/erd.puml). Memories are soft-deleted (`forgotten_at`), so "forget" is auditable and excluded from recall. Times are ISO-8601 in UTC.

## API contract
Two internal interfaces. Neither is network-exposed.

**1. Core ↔ Signet UI** (WebSocket `ws://127.0.0.1:<port>/?token=<t>`, JSON). The port and token are passed to the UI on its command line at launch. The server rejects any `Origin` other than the Tauri app's, so a browser tab can't connect.

| Direction | Event | Payload |
|---|---|---|
| core → UI | `state` | `{state: boot\|idle\|listening\|thinking\|speaking\|error, reason?}` |
| core → UI | `level` | `{v: 0..1}`, about 30 per second while speaking or listening |
| core → UI | `subtitle` | `{turn_id, who: user\|elysia, text, final: bool}` |
| core → UI | `task` | `{id, title, status: pending\|running\|done\|blocked}` |
| core → UI | `mode` | `{mode: compact\|hud}` |
| UI → core | `activate` | `{}` (click on signet) |
| UI → core | `cancel` | `{}` (stop speaking / cancel turn) |
| UI → core | `set_mode` | `{mode}` |
| UI → core | `text_input` | `{text}` |

Every message carries `{"v":1,"type":...,"id":<uuid>,"ts":<iso>}`. The UI is display-only: if it restarts, the core resends the current state, mode and open tasks.
`OPEN QUESTION:` turn this table into a formal AsyncAPI 3.0 file (`docs/api/ui-events.asyncapi.yaml`) before writing code.

**2. Claude Code ↔ Tools MCP server** (MCP over stdio). Tools: `open_app(name)`, `close_app(name)`, `media_control(action, value?)`, `open_url(url)`, `remember(kind, content)`, `recall(query, limit≤5)`, `forget(memory_id)`. Each returns `{ok, message}` and is logged. `open_app` and `close_app` match `name` against `apps.yaml` only.

## Key flows
- One voice turn: [`architecture/seq-voice-turn.puml`](architecture/seq-voice-turn.puml)
- Start-up and health checks: [`architecture/seq-boot.puml`](architecture/seq-boot.puml)

Notes on the flows:
- **Fast path.** Simple "open/close <app>" commands that exactly match `apps.yaml` skip Claude entirely: lower latency, no subscription use.
- **Streaming.** Claude's text is split into sentences as it arrives. Each sentence goes to Fish Audio immediately, and its audio plays as soon as it returns.
- **Task list.** Built from Claude Code's `tool_use` events and its to-do updates in the event stream. No extra protocol is needed.
- **Session.** One Claude Code process per conversation. A conversation ends after `OPEN QUESTION: idle timeout, suggest 10 min`. A new conversation can resume context with `--resume <session_id>` if the owner says "continue where we left off".

## Persona
Added to Claude Code with `--append-system-prompt`:
- Calm, composed, serious, warm. Speaks like a person: short sentences, contractions, no filler, no lists, no markdown.
- Default reply of at most 2 sentences. Offer more ("Want details?") instead of giving it.
- Say what she's doing before slow work ("Give me a moment.").
- Refuse out-of-scope actions in one sentence, without lecturing.
- Use `recall` when the owner refers to past things; use `remember` when the owner states a lasting preference or fact.

## Non-functional requirements
| Property | Target | How we know |
|---|---|---|
| RAM, idle, all ELYSIA processes | < 1 GB hard; ~300 MB target | `OPEN QUESTION: measure with Get-Process elysia*,claude* \| Measure-Object WorkingSet64 -Sum` |
| Speech end → first sound (chat) | `OPEN QUESTION: ≤ 1.5 s` | Turn log timestamps (`t_speech_end`, `t_first_audio`) |
| Speech end → app opened (fast path) | `OPEN QUESTION: ≤ 1.0 s` | Turn log |
| Wake false accepts | `OPEN QUESTION` | Count `wake` events with no follow-up speech |
| CPU while idle | `OPEN QUESTION: ≤ 3 % of one core` | Task Manager |
| Availability | Best effort (personal tool); degrade gracefully, never crash silently | [failure-modes.md](failure-modes.md) |

## Security
- **No destructive tools:** [ADR 0007](adr/0007-allowlisted-actions-only.md). This is the main defence against prompt injection from web pages.
- **Secrets:** the Fish Audio key lives in Windows Credential Manager (via `keyring`), never in files or logs. Claude Code manages its own sign-in.
- **Audio privacy:** no audio leaves the PC before the wake word or hotkey. A mic-mute toggle is shown on the signet (R-16).
- **Local interfaces:** the UI WebSocket binds to 127.0.0.1 only, with a per-launch random token and an Origin check.
- **Memory:** local only. "Forget" soft-deletes and excludes the memory from recall; a hard purge is available from the settings file.
- **Added MCP servers:** each is reviewed against ADR 0007 before being added to the MCP config.

## Observability
None exists yet. Planned:
- Structured JSON log at `%LOCALAPPDATA%\ELYSIA\logs\elysia-YYYY-MM-DD.jsonl`, one line per event, including a turn ID and per-stage timings.
- `turn.latency_ms` stored in SQLite for trend checks.
- Health shown on the signet: an error state plus a one-line reason.

## Deployment and environments
One environment: the owner's PC. Planned install: Python package (`uv`/`pip`) for the core plus a Tauri installer for the UI, started at Windows sign-in. Requires Claude Code installed and signed in. `OPEN QUESTION: packaging — single installer vs. two steps`.

## Rollback
Keep the previous release folder. Roll back by pointing the start-up shortcut at it. The SQLite schema is versioned (`PRAGMA user_version`); migrations only add columns and tables, so an older build can still read the file.

## Decisions
See the [ADR index](adr/README.md).

## Open questions
1. Latency, RAM, CPU and wake-accuracy targets (above): measure in phase 1a.
2. Pro usage limits per window, and current terms for driving Claude Code from a personal tool ([ADR 0002](adr/0002-claude-code-headless-as-the-brain.md)).
3. Fish Audio vs. Groq speech recognition comparison ([ADR 0004](adr/0004-speech-to-text-provider.md)).
4. Cold-start time of `claude -p`, to confirm the persistent-session choice.
5. AsyncAPI file for the UI events.
6. Conversation idle timeout.
7. Packaging.
8. Wake-word barge-in while ELYSIA is speaking: needs echo cancellation. Measure whether Windows' built-in echo cancellation is enough.
