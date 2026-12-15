# ELYSIA

**Embedded Lightweight Yet Sophisticated Intelligent Assistant.** A voice assistant for the Windows desktop. Call her by name, and she answers in a calm, short, human way, opens and closes apps, searches the web, and remembers you between conversations, all within 1 GB of RAM. Her animated signet shows what she's doing, as a small orb in the corner or a full-screen display with subtitles and a task list.

## Architecture at a glance
```mermaid
flowchart LR
  owner([Owner])
  subgraph pc[Windows PC]
    ui[Signet UI<br/>Tauri + SVG/CSS]
    core[ELYSIA Core<br/>Python, local Whisper]
    cc[Claude Code CLI<br/>headless]
    mcp[Tools MCP server<br/>allowlisted actions]
    db[(Memory<br/>SQLite)]
    apps[Windows apps]
  end
  anthropic[(Anthropic<br/>Claude Pro)]
  nous[(Nous Portal<br/>backup brain)]
  ddg[(DuckDuckGo)]
  tts[(Edge-TTS<br/>her voice)]

  owner -- "voice (push to talk), typing" --> core
  core -- spoken reply --> owner
  ui <-- "state, subtitles, tasks (WebSocket, localhost)" --> core
  core <-- "turns / events (stdin/stdout)" --> cc
  cc -- HTTPS --> anthropic
  cc -- "tool calls (MCP)" --> mcp
  mcp -- open / close --> apps
  mcp -- facts --> db
  core -- "reply text (HTTPS)" --> tts
  core -. "if Claude is down (HTTPS)" .-> nous
  core -. "backup's web search (HTTPS)" .-> ddg
```
Detailed PlantUML sources live in [`docs/architecture/`](docs/architecture/).

## Quick start
On Windows, with Python 3.12+ and Claude Code installed and signed in:

1. Double-click **`setup.cmd`**. The first time it opens `.env` in Notepad: fill in what you have (all optional: keys, paths to your theme and model zips), save and close. It installs everything, downloads her hearing (Whisper, ~145 MB) and her offline voice (Kokoro, ~120 MB), and makes her instant phrase clips. Safe to run again.
2. Double-click **`start.cmd`**. Her page opens in your browser.

Press `Win+Alt+E` or click her, then speak: the microphone opens only then (push to talk). Hearing runs on your PC; she speaks with Edge-TTS, and with Kokoro on your PC when offline. She answers the time, timers, alarms, volume, music, battery and 34 everyday lines ("good morning") instantly, without the brain, and shows 25 emotions (`E` in the HUD cycles them). Change the microphone mode, voices, hearing and brain from **SETTINGS** (`,`); changes apply after a restart. Details and manual steps: [runbook](docs/runbook.md).

**Desktop app (optional):** install Node.js 20+, Rust and Visual Studio Build Tools once, then double-click **`build-app.cmd`**. The app starts the core for you and shows her as a floating orb with a tray icon (mute, camera, start at sign-in). See [Desktop app](docs/runbook.md#desktop-app).

Right-click her head, hair, cheek or hands in the HUD and she reacts (a left click always means "talk"). Ask "brief me" for the time, weather and your timers, or "summarise what I copied". The **MIC** button mutes the microphone; the **CAMERA** button (off by default) lets her notice you're back and greet you ([ADR 0025](docs/adr/0025-opt-in-camera-presence.md)). For a wake word, train your own: [Train the wake word](docs/runbook.md#train-the-wake-word).

Keys in `.env` sit in plain text on your PC (git-ignored, [ADR 0018](docs/adr/0018-keys-in-a-local-env-file.md)). Never force-add `.env` to git. To keep a key out of files, use `core\.venv\Scripts\python -m elysia.secrets set nous_api_key` instead.

The owner's emblem is included ([ADR 0017](docs/adr/0017-commit-the-owners-emblem.md)). To use a different emblem, re-trace it:

```
pip install opencv-python-headless numpy potracer
python tools/trace_signet.py <path-to-emblem.jpg> prototype/signet/assets/signet-shape.js
```

The theme and model are your own files and stay out of git. `setup.cmd` imports them from the zip paths in `.env`; by hand:

Optional Cyrene theme from your own art pack ([ADR 0013](docs/adr/0013-character-theme-pack-stays-local.md)):

```
pip install pillow
python tools/import_theme.py <path-to-Cyrene-pack.zip> prototype/signet/assets/theme
```

Optional 3D figurine from any MMD or VRM (VRoid) model ([ADR 0014](docs/adr/0014-mmd-figurine-replaces-signet-in-hud.md), [ADR 0021](docs/adr/0021-model-profile-for-any-mmd-model.md)). In the HUD she replaces the signet, talks, blinks, moves and shows her emotions. VRM: [ADR 0026](docs/adr/0026-vrm-models.md). The importer maps the model's own bones and expressions; see [Use your own model](docs/runbook.md#use-your-own-model):

```
python tools/import_model.py <path-to-model.zip-or-.vrm> prototype/signet/assets/model
```

To see all her emotions one by one, open `gallery.html` next to the HUD page (scroll, or ↑ ↓; `SOUND` toggles sound effects). See [Emotion gallery](docs/runbook.md#emotion-gallery-demo).

Then open [`prototype/signet/index.html`](prototype/signet/index.html) in Edge or Chrome. Without the theme pack, the default lavender look. The figurine needs the page served over http: use the link `python -m elysia --dev` prints (from disk, the signet shows instead).

| Key | Action |
|---|---|
| `1`–`5` | Idle, listening, thinking, speaking, error |
| `B` | Replay boot animation |
| `F` | Switch compact orb / full-screen HUD (or double-click the signet) |
| `S` | Run a demo conversation |
| `E` | Play the next of her 25 emotions |
| `D` | Hide the prototype controls |
| `M` | Lite mode: turn the figurine and decorative effects off or on (also the button top right) |
| `,` | Settings panel (live mode): microphone, hearing, voice, brain |

## Docs
| Doc | What it answers |
|---|---|
| [PRD](docs/PRD.md) | What we're building and why |
| [TSD](docs/TSD.md) | How it's built |
| [ADRs](docs/adr/README.md) | Why we chose X over Y |
| [Failure modes](docs/failure-modes.md) | What breaks and what happens then |
| [Runbook](docs/runbook.md) | What to do when it breaks |

## Inspiration
ELYSIA is a personal fan project, heavily inspired by **Elysia** from *Honkai Impact 3rd* and **Cyrene** from *Honkai: Star Rail*. Her name, her playful and kind personality, and her lavender signet all come from them.

ELYSIA is not affiliated with or endorsed by HoYoverse. The characters and their emblem art belong to HoYoverse. The signet uses a fan trace of HoYoverse's emblem art by HoYoLAB user "Hanji's", included here for this fan project ([ADR 0017](docs/adr/0017-commit-the-owners-emblem.md)). The theme art and the 3D model are not included.

## Status
- **Done:** design docs; signet prototype (1.8 s line-draw boot, endless idle loop, all states, compact and HUD modes, subtitles, task list); emblem tracer.
- **Built (phase 1a, steps 1–3):** core skeleton, settings, JSON logs, SQLite memory, UI bridge (WebSocket contract), Claude Code session (locked down, crash-resume), tools MCP server, fast path, typed turns.
- **Built (phase 1a, step 4):** voice: microphone and speaker, wake word (openWakeWord, needs your trained model), global hotkey, end-of-speech detection (Silero, energy fallback), speech-to-text (local Whisper by default; Fish Audio or Groq optional), Edge-TTS voice (Fish Audio optional) with a subtitles-only fallback, push to talk, follow-up window, interrupt by hotkey or click, HUD settings panel. Not yet run on a Windows PC end to end.
- **Built:** backup brain on Nous Portal with automatic failover, DuckDuckGo web search, keys in Windows Credential Manager. Tested live against Nous Portal.
- **Built:** one-click `setup.cmd` / `start.cmd` with a `.env` file; Kokoro offline voice backup; 25 emotion tags (face, body, tone of voice); quick tools and 34 instant phrases without the brain; any MMD model through a per-model profile. Proposed ADRs 0018–0022.
- **Built (branch `app`):** Tauri desktop app (orb, HUD, tray, start at sign-in, core as child process); right-click to touch her; timers that survive a restart; mic mute; brief me and clipboard summary (weather from Open-Meteo); VRM models; opt-in camera greeting; emotion gallery. Proposed ADRs 0023–0026. Not yet run on Windows.
- **Tests:** 179, with fakes for audio, Claude, Whisper, Kokoro and vendors.
- **Next:** try voice and the backup brain on Windows with real keys and measure latency (TSD open question 1); build the desktop app and measure its RAM, with the camera on and off.
- **Later:** see [BACKLOG](docs/BACKLOG.md): more phrasings, a wake-word verifier for your own voice.
