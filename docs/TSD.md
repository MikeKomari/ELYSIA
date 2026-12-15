# ELYSIA — Technical design

## Overview
ELYSIA runs as two small programs on a Windows PC. The **core**, written in Python, handles the microphone, wake word, speech services, conversation and actions. The **signet UI**, a Tauri window, draws the animated emblem, subtitles and task list. The thinking is done by **Claude Code**, running in the background on the owner's Claude Pro subscription. If Claude Code can't answer, a **backup brain** on Nous Portal takes over automatically ([ADR 0012](adr/0012-backup-brain-with-automatic-failover.md)). Claude can only act through a short list of safe tools that ELYSIA provides: open or close an app, control media, open a link, or remember something. Edge-TTS turns her replies into speech, and local Whisper turns the owner's speech into text (proposed ADRs [0015](adr/0015-edge-tts-default-voice.md) and [0016](adr/0016-local-whisper-speech-to-text.md)); Fish Audio and Groq remain optional.

Status: phase 1a in progress. Built: core skeleton, settings, logging, memory, UI bridge, Claude Code session, tools MCP server, text turns, signet prototype wired to the core, 3D figurine in the HUD with lite mode, backup brain with failover and DuckDuckGo web search, voice (step 4: wake word, hotkey, speech-to-text, streaming text-to-speech with fallbacks, follow-up window, interrupt), push to talk, local Whisper, and the HUD settings panel. Not built yet: Tauri shell. Voice has not yet been run on Windows with real keys and a trained wake model.

## Scope and non-goals
- **In scope:** everything in [PRD §Scope](PRD.md#scope), phase 1.
- **Non-goals:** multiple users, remote access, mobile, scheduled tasks, any destructive action, Mac/Linux.

## Architecture
- **L0** ([`architecture/L0-context.puml`](architecture/L0-context.puml)): the owner talks to ELYSIA. ELYSIA uses Anthropic (through Claude Code), Edge-TTS, the web, and Hugging Face once (to download the Whisper model), and opens or closes Windows apps.
- **L1** ([`architecture/L1-containers.puml`](architecture/L1-containers.puml)): five local parts (signet UI, core, Claude Code CLI, tools MCP server, SQLite memory), plus config and secrets. Only the core talks to Edge-TTS (or Fish Audio), Hugging Face, Nous Portal and DuckDuckGo; only Claude Code talks to Anthropic.

## Components
| Name | Responsibility | Tech | Path in repo |
|---|---|---|---|
| Signet UI | Signet animation, compact/HUD modes, subtitles, task list, typed input, mic and camera switches with badges, click to interact | HTML, SVG + CSS 3D | `prototype/signet/index.html` |
| Desktop app | Orb and HUD window, tray menu, start at sign-in, one copy only; starts the core with `--app`, loads the page it serves, restarts it up to 3 times ([ADR 0023](adr/0023-desktop-app-shell.md)) | Tauri 2 + WebView2 (Rust) | `ui/`; build with `build-app.cmd` |
| Emotion gallery | Demo page: scroll through all 25 emotions on her figurine, with optional sound effects made in the browser | HTML, Web Audio | `prototype/signet/gallery.html` |
| Emblem tracer | Turns the owner's emblem image into the git-ignored shape file the UI animates | Python, OpenCV, potracer | `tools/trace_signet.py` |
| Theme importer | Turns a character art pack into the git-ignored theme pack: muted palette, dim sky, skill icons, portrait ([ADR 0013](adr/0013-character-theme-pack-stays-local.md)) | Python, Pillow | `tools/import_theme.py` → `prototype/signet/assets/theme/` |
| Figurine | MMD or VRM model ([ADR 0026](adr/0026-vrm-models.md)) in the HUD instead of the signet: half-body shot, procedural idle and state poses, lip movement from the speech level, blinking, hair/cloth physics (family friendly: chest physics held still, hair and veils damped, no hops or hip swings), 25 emotion animations played on `emote` ([ADR 0020](adr/0020-emotion-tags-and-playful-persona.md)); reads the model's profile to find its bones and expressions ([ADR 0021](adr/0021-model-profile-for-any-mmd-model.md)); lite mode unloads it ([ADR 0014](adr/0014-mmd-figurine-replaces-signet-in-hud.md)); finds which part of her a right-click hit (head, hair, cheek, hands) | three.js 0.171 (vendored), MMDLoader, ammo.js wasm; GLTFLoader and three-vrm 3.6 for VRM | `prototype/signet/figurine.js`, `vendor/three/`, `vendor/three-vrm/` |
| Model importer | Turns an MMD model zip into the git-ignored model folder: ASCII texture names, WebP textures ≤ 2048 px, and a profile mapping the parts we animate to the model's own bone and expression names. A `.vrm` is copied as it is, with its usage terms | Python, Pillow | `tools/import_model.py` → `prototype/signet/assets/model/` |
| Set-up | `setup.cmd` (Python check, private venv, packages, `.env`) then `python -m elysia.setup`: theme and model import, Whisper and Kokoro downloads, phrase clips, Claude Code check. Each step idempotent; one failure doesn't stop the rest. `start.cmd` runs the core and opens the page | Windows batch, Python | `setup.cmd`, `start.cmd`, `core/elysia/setup.py`, `core/elysia/speech/model_files.py` |
| Console | Pastel terminal output; plain text when piped or `NO_COLOR` is set | Python, ANSI colours | `core/elysia/console.py` |
| Core · audio | Mic capture (16 kHz mono), playback, output level for the signet | `sounddevice` | `core/elysia/audio/` |
| Core · wake | Wake word "Elysia"/"Ely"; global hotkey `Win+Alt+E` (fallback `Ctrl+Shift+Alt+E`) | openWakeWord (ONNX), Win32 `RegisterHotKey` | `core/elysia/wake/` (wake word off until `wake_model` points to a trained model) |
| Core · speech | End-of-speech detection; speech-to-text; streaming text-to-speech | Silero VAD (bundled with openWakeWord), energy detector as fallback; local Whisper (`faster-whisper`, int8 CPU) by default, Fish Audio or Groq optional; Edge-TTS by default (decoded with `miniaudio`), Kokoro offline backup (`kokoro-onnx`, [ADR 0019](adr/0019-kokoro-offline-voice-backup.md)), Fish Audio optional; tone of voice per emotion | `core/elysia/speech/`; voice loop `core/elysia/orchestrator/voice.py`; wiring `core/elysia/voice_setup.py` |
| Core · orchestrator | Turn loop: quick tools, phrases, app fast path, then the brain; emotion tags stripped from the stream; signet state/subtitles/tasks/emotes; sentence chunking for speech | Python `asyncio` | `core/elysia/orchestrator/`, `core/elysia/emotions.py`, `core/elysia/speech/chunker.py` |
| Quick tools | Time, date, day, timers, alarms, reminders, volume and media, battery, memory, lock screen, answered without the brain ([ADR 0022](adr/0022-instant-answers-without-the-brain.md)) | Python, Win32 via `ctypes` | `core/elysia/orchestrator/quick.py`, `core/elysia/actions/system.py` |
| Phrases | 34 everyday lines (45 replies), touch reactions and "welcome back" lines, spoken from WAV clips made in her current voice | PyYAML, `wave` | `core/elysia/phrases.py`, `core/elysia/defaults/phrases.yaml` → `%LOCALAPPDATA%\ELYSIA\phrases\` |
| Core · brain | Starts and supervises the Claude Code process; parses the stream-json events | `asyncio.subprocess` | `core/elysia/brain/session.py`, `events.py` |
| Core · backup brain | OpenAI-compatible chat with streaming and a tool loop (max 6 rounds); used when Claude can't answer | `httpx`, Nous Portal | `core/elysia/brain/api_brain.py` |
| Core · failover | Claude first; switches to the backup if Claude fails before speaking; retries Claude after the cooldown or usage reset | Python | `core/elysia/brain/failover.py` |
| ToolBox | The one list of allowed tools, shared by both brains; validates arguments, never raises, logs each call | Python | `core/elysia/actions/toolbox.py` |
| Information tools | `weather()` from Open-Meteo for the town in `weather_place`; `read_clipboard()` (Windows, ≤ 6,000 characters, only when asked) ([ADR 0024](adr/0024-read-only-tools-for-briefings-and-clipboard.md)) | `httpx`, Win32 clipboard via `ctypes` | `core/elysia/actions/info.py` |
| Camera | Opt-in presence check: one grey frame every 2 s to a local face detector, never stored or sent; greets the owner back after `camera_away_minutes` ([ADR 0025](adr/0025-opt-in-camera-presence.md)) | OpenCV 4 Haar cascade (optional `camera` extra) | `core/elysia/camera.py` |
| Web search | DuckDuckGo results page via the `ddgs` library, DuckDuckGo backend only, no key; backup brain only (Claude has its own) | `ddgs` | `core/elysia/actions/websearch.py` |
| Secrets | API keys from `.env` (loaded into `ELYSIA_<NAME>` at start-up, [ADR 0018](adr/0018-keys-in-a-local-env-file.md)), else Windows Credential Manager; set/check CLI | `keyring` | `core/elysia/secrets.py`, `core/elysia/envfile.py` |
| Core · UI bridge | WebSocket server on 127.0.0.1 with a per-launch token; with `--dev`, also serves `prototype/signet/` over http on the same port (GET only, path-confined, loopback `Host` only) | `websockets` | `core/elysia/ui_bridge/` |
| Tools MCP server | Allowlisted tools (see [ADR 0007](adr/0007-allowlisted-actions-only.md)) | Python MCP SDK 2.x (`MCPServer`), stdio | `core/elysia/tools_mcp/`, actions in `core/elysia/actions/` |
| Settings | `settings.yaml`, `apps.yaml` in the data folder; defaults copied on first run | PyYAML | `core/elysia/config.py`, `core/elysia/defaults/` |
| Settings panel | HUD panel (`,` or the SETTINGS button): microphone mode, hearing, voice, brain. Saves only allowlisted values, keeps the file's comments, validates before an atomic replace; applies on restart | Python, WebSocket messages `get_settings` / `set_settings` / `settings` | `core/elysia/settings_store.py`; UI in `prototype/signet/index.html` |
| Memory | Conversations, turns, memories, tasks, saved timers, the owner's switches (mic muted, camera on) | SQLite + FTS5, WAL; one shared connection guarded by a lock (the MCP SDK runs tools on worker threads) | `core/elysia/memory/store.py` → `%LOCALAPPDATA%\ELYSIA\elysia.db` |

## Data model
See [`architecture/erd.puml`](architecture/erd.puml). Memories are soft-deleted (`forgotten_at`), so "forget" is auditable and excluded from recall. Times are ISO-8601 in UTC.

## API contract
Two internal interfaces. Neither is network-exposed.

**1. Core ↔ Signet UI** (WebSocket `ws://127.0.0.1:<port>/?token=<t>`, JSON). The port and token are passed to the UI on its command line at launch. The server rejects any `Origin` other than the Tauri app's and, with `--dev` or `--app`, the page the core itself serves, so other sites in a browser can't connect. With `--app` the desktop app reads the page link from the core's output ([ADR 0023](adr/0023-desktop-app-shell.md)).

| Direction | Event | Payload |
|---|---|---|
| core → UI | `state` | `{state: boot\|idle\|listening\|thinking\|speaking\|error, reason?}` |
| core → UI | `level` | `{l: 0..1}`, about 30 per second while speaking or listening |
| core → UI | `subtitle` | `{turn_id, who: user\|elysia, text, final: bool}` |
| core → UI | `task` | `{task_id, title, status: pending\|running\|done\|blocked}` |
| core → UI | `mode` | `{mode: compact\|hud}` |
| core → UI | `emote` | `{name}` (one of 25 emotions) |
| core → UI | `mic` | `{muted: bool}` |
| core → UI | `camera` | `{on: bool, available: bool, reason?}` |
| UI → core | `activate` | `{}` (click on signet) |
| UI → core | `cancel` | `{}` (stop speaking / cancel turn) |
| UI → core | `set_mode` | `{mode}` |
| UI → core | `text_input` | `{text}` |
| UI → core | `poke` | `{area: head\|hair\|cheek\|hands}` (click on her figurine) |
| UI → core | `set_mic` | `{muted: bool}` |
| UI → core | `set_camera` | `{on: bool}` |

Every message carries `{"v":1,"type":...,"id":<uuid>,"ts":<iso>}`. The UI is display-only: if it restarts, the core resends the current state, mode, mic and camera status, and open tasks.
The formal contract is [`api/ui-events.asyncapi.yaml`](api/ui-events.asyncapi.yaml) (AsyncAPI 3.0). If it and this table disagree, the YAML file wins.

**2. Claude Code ↔ Tools MCP server** (MCP over stdio). Tools: `open_app(name)`, `close_app(name)`, `media_control(action, value?)`, `open_url(url)`, `remember(kind, content)`, `recall(query, limit≤5)`, `forget(memory_id)`, `weather()`, `read_clipboard()`. Each returns `{ok, message}` and is logged. `open_app` and `close_app` match `name` against `apps.yaml` only.

**3. Backup brain ↔ Nous Portal** (HTTPS, OpenAI-compatible `POST /v1/chat/completions`, streamed). The same tools as above, sent as function schemas, plus `web_search(query)` (DuckDuckGo). ELYSIA runs the tools itself through the `ToolBox`; a name not on the list gets `{ok: false}` back.

## Key flows
- One voice turn: [`architecture/seq-voice-turn.puml`](architecture/seq-voice-turn.puml)
- Start-up and health checks: [`architecture/seq-boot.puml`](architecture/seq-boot.puml)

Notes on the flows:
- **Instant answers.** Each turn tries, in order: quick tools (time, timers, volume, ...), phrases ("good morning"), then the app fast path, and only then the brain. Each matches the whole sentence only, so real questions still reach the brain ([ADR 0022](adr/0022-instant-answers-without-the-brain.md)).
- **Touch her.** A right-click on her head, hair, cheek or hands (found by a ray cast onto the model) sends `poke`; she answers with a fixed line and emotion from `phrases.yaml`, or pouts after four pokes in 20 s. Pokes never interrupt a turn. A left click always means "talk", wherever it lands, so talking and touching never collide.
- **Brief me.** A normal brain turn: `weather`, then web search for two or three headlines, spoken in up to three sentences ([ADR 0024](adr/0024-read-only-tools-for-briefings-and-clipboard.md)).
- **Fast path.** Simple "open/close <app>" commands that exactly match `apps.yaml` skip Claude entirely: lower latency, no subscription use.
- **Emotions.** The brain writes tags such as `<wink>` before the words they belong to. The core removes them from subtitles, memory and speech, gives each sentence the emotion in force when it starts, and sends `emote` to the UI just before that sentence plays. The sentence is spoken in that emotion's tone ([ADR 0020](adr/0020-emotion-tags-and-playful-persona.md)).
- **Streaming.** Claude's text is split into sentences as it arrives. Each sentence goes to the voice service (Edge-TTS, or Fish Audio if chosen) immediately, and its audio plays as soon as it returns.
- **Task list.** Built from Claude Code's `tool_use` events and its to-do updates in the event stream. No extra protocol is needed.
- **Failover.** If Claude fails before saying anything (can't start, error, hang, usage limit), ELYSIA says "Switching to my backup." and the backup answers the same request, primed with the last 10 turns. Claude is tried again after 10 minutes, or when its usage window resets. Setting `brain` picks `auto` (default), `claude` or `backup`.
- **Mute (R-16).** The MIC button or the tray mutes her: the microphone is closed (not just ignored), the hotkey and clicks don't open it, and "MIC MUTED" shows on the HUD and the orb. Saved, so it survives a restart.
- **Microphone.** Push to talk (default): the microphone opens on the hotkey or a click, stays open for the question and the follow-up window, and is closed while she thinks and speaks. Wake word mode keeps it open, and frames go only to the local wake-word model until it hears her name.
- **Voice turn.** Listening ends after `end_silence_ms` of silence (default 700 ms), `max_utterance_seconds` (15 s), or no speech for `listen_timeout_seconds` (5 s). Sentences are queued to the speaker as Claude writes them; the turn stays in `speaking` until the last one has played. After the reply she listens for `followup_seconds` without the wake word (R-03).
- **Interrupt (R-13).** The hotkey or a click while she is thinking or speaking cancels the turn, cuts the audio and starts listening. The wake word is ignored while she speaks, because her own voice would reach the mic (open question 7).
- **Voice fallbacks.** The chain is the chosen voice, then Edge-TTS, then Kokoro on the PC, then subtitles only. A voice slower than `tts_first_audio_seconds` (2 s; Kokoro 6 s, as the last voice) or failing is skipped for 60 s. Cloud speech-to-text is retried once (local Whisper is not: it would give the same answer), then Groq if its key is stored. If the chosen speech-to-text has no key or isn't installed, the next available is used (Whisper, Groq, Fish). A missing key or missing voice libraries reduce voice, they never stop ELYSIA (table in `core/elysia/voice_setup.py`).
- **Session.** One Claude Code process per conversation. A conversation ends after `OPEN QUESTION: idle timeout, suggest 10 min`. A new conversation can resume context with `--resume <session_id>` if the owner says "continue where we left off".

## Persona
Added to Claude Code with `--append-system-prompt`:
- Playful, bubbly, elegant and kind; a little flirty in a teasing, wholesome way; always safe for work ([ADR 0020](adr/0020-emotion-tags-and-playful-persona.md)). Speaks like a person: short sentences, contractions, no filler, no lists, no markdown.
- Shows feelings with one of 25 emotion tags per sentence; tags are never read aloud.
- Default reply of at most 2 sentences. Offer more ("Want details?") instead of giving it.
- Say what she's doing before slow work ("Give me a moment.").
- Refuse out-of-scope actions in one sentence, without lecturing.
- Use `recall` when the owner refers to past things; use `remember` when the owner states a lasting preference or fact.

## Non-functional requirements
| Property | Target | How we know |
|---|---|---|
| RAM, idle, all ELYSIA processes | < 1 GB hard; ~300 MB target. **Measured so far:** Claude Code peak 275 MiB (CLI 2.1, Linux, haiku, 4 turns), read from the `process_peak_rss_mib` field of each turn result and logged. Core and UI not yet measured on Windows. | `Get-Process python*,claude*,msedgewebview2 \| Measure-Object WorkingSet64 -Sum` |
| Speech end → first sound (chat) | `OPEN QUESTION: ≤ 1.5 s` | Turn log timestamps (`t_speech_end`, `t_first_audio`) |
| Speech end → app opened (fast path) | `OPEN QUESTION: ≤ 1.0 s` | Turn log |
| Wake false accepts | `OPEN QUESTION` | Count `wake` events with no follow-up speech |
| CPU while idle | `OPEN QUESTION: ≤ 3 % of one core` | Task Manager |
| Availability | Best effort (personal tool); degrade gracefully, never crash silently | [failure-modes.md](failure-modes.md) |

## Security
Claude Code runs with `--permission-mode dontAsk` (any tool not allowlisted is denied without asking) and `--allowedTools mcp__elysia WebSearch WebFetch TodoWrite ToolSearch`. TodoWrite feeds the task list; ToolSearch only loads tool definitions. Neither touches the PC. Verified against the real CLI: requests to delete files or run commands were refused with no tool available, and only ELYSIA's tools were called.

- **No destructive tools:** [ADR 0007](adr/0007-allowlisted-actions-only.md). This is the main defence against prompt injection from web pages.
- **Settings from the UI:** only `voice`, `mic_mode`, `stt_provider`, `whisper_model`, `tts_provider`, `edge_voice`, `kokoro_voice` and `brain` can be changed, each to a fixed list of values. Settings that start programs or widen what ELYSIA can do (`claude_command`, `extra_mcp_servers`) stay file-only. The panel shows whether each key is stored, never its value.
- **Secrets:** the Fish Audio, Groq and Nous Portal keys come from the git-ignored `.env` file in the repo folder, or from Windows Credential Manager (via `keyring`). Never in logs: the core logs only which names `.env` provided. Keys in `.env` are plain text on disk, a risk the owner accepted for an easier set-up ([ADR 0018](adr/0018-keys-in-a-local-env-file.md)); keep the folder out of synced folders, and never force-add `.env` to git. `python -m elysia.secrets check` reports only whether a key is set. Claude Code manages its own sign-in.
- **Downloads:** `setup.cmd` fetches the Kokoro model files from GitHub and checks each against a fixed SHA-256 before use; the core downloads nothing at run time except the Whisper model on first use.
- **Backup brain:** has no tools of its own. It can only ask ELYSIA to run a `ToolBox` tool, and the `ToolBox` rejects unknown tools and unexpected arguments. Verified live: asked to delete files or send a WhatsApp, it refused and called nothing. While it is in use, requests and the last 10 turns go to Nous Portal ([ADR 0012](adr/0012-backup-brain-with-automatic-failover.md)).
- **Audio privacy:** with push to talk the microphone is closed until the hotkey or a click. With local Whisper, audio never leaves the PC; with Fish Audio or Groq, only the utterance after activation is sent. Mute closes the microphone and is saved across restarts (R-16).
- **Camera:** off unless the owner switches it on; saved, so a restart never turns it on. Frames stay in memory for one face check and are never saved, sent or given to the brain. Badge and webcam light while on ([ADR 0025](adr/0025-opt-in-camera-presence.md)).
- **Clipboard:** read only when the owner asks; the text is labelled as data, and the allowlist bounds what any instruction hidden in it could do ([ADR 0024](adr/0024-read-only-tools-for-briefings-and-clipboard.md)).
- **Desktop app:** the page gets only window drag and orb/HUD switching; no file, shell or network permissions. It accepts only `http://127.0.0.1:` pages from the core ([ADR 0023](adr/0023-desktop-app-shell.md)).
- **Page content policy (CSP):** the core serves the page with a strict CSP: scripts and styles from the page only, connections only to itself, its WebSocket and `blob:` (VRM textures), no frames, forms or plugins.
- **Local interfaces:** the UI WebSocket binds to 127.0.0.1 only, with a per-launch random token and an Origin check.
- **Memory:** local only. "Forget" soft-deletes and excludes the memory from recall; a hard purge is available from the settings file.
- **Added MCP servers:** each is reviewed against ADR 0007 before being added to the MCP config.

## Observability
- **Exists:** JSON-lines logs at `%LOCALAPPDATA%\ELYSIA\logs\elysia-YYYY-MM-DD.jsonl` (core) and `elysia-tools-YYYY-MM-DD.jsonl` (tools server, one line per tool call). A `turn` event per turn records the path (fast or brain), latency and length. `turn.latency_ms` is stored in SQLite. Each Claude turn logs its duration and Claude's peak RSS.
- **Exists:** usage warnings from Claude Code's `rate_limit_event` (5-hour utilisation) are logged.
- **Exists:** each switch to the backup is logged with the reason and when Claude will be retried; each `ToolBox` call is logged as a `tool call` event.
- **Planned:** health shown on the signet (error state plus reason) for voice failures; per-stage timings once voice exists.

## Deployment and environments
One environment: the owner's PC. Today: `setup.cmd` once (safe to repeat), then `start.cmd` (browser) or the desktop app built with `build-app.cmd` (tray, orb, optional start at sign-in). Requires Claude Code installed and signed in, or a Nous Portal key with `brain: backup`. `OPEN QUESTION: packaging — single installer vs. two steps`.

## Rollback
Keep the previous release folder. Roll back by pointing the start-up shortcut at it. The SQLite schema is versioned (`PRAGMA user_version`); migrations only add columns and tables. An older build refuses a newer database and says so; to roll back past a schema change (v2 added saved timers and switches), keep a copy of `elysia.db` from before the upgrade, or delete the `timer` and `switch` tables and set `PRAGMA user_version = 1`.

## Decisions
See the [ADR index](adr/README.md).

## Open questions
1. Latency, RAM, CPU and wake-accuracy targets (above): measure in phase 1a.
2. Pro usage limits per window, and current terms for driving Claude Code from a personal tool ([ADR 0002](adr/0002-claude-code-headless-as-the-brain.md)).
3. Local Whisper latency and RAM on the owner's PC (`base.en` vs `tiny.en`), and whether the total stays under 1 GB with the 3D model on ([ADR 0016](adr/0016-local-whisper-speech-to-text.md), proposed).
4. Cold-start time of `claude -p`, to confirm the persistent-session choice.
5. Conversation idle timeout.
6. Packaging: the desktop app builds an NSIS installer ([ADR 0023](adr/0023-desktop-app-shell.md)); code signing and auto-update are not decided.
7. Wake-word barge-in while ELYSIA is speaking: needs echo cancellation. Measure whether Windows' built-in echo cancellation is enough.
8. RAM of the desktop app (WebView2) and of the camera on Windows. Measured on Linux only: camera check ~60 ms, ~110 MB peak ([ADR 0025](adr/0025-opt-in-camera-presence.md)).
