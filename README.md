# ELYSIA

**Embedded Lightweight Yet Sophisticated Intelligent Assistant.** A voice assistant for the Windows desktop. Call her by name, and she answers in a calm, short, human way, opens and closes apps, searches the web, and remembers you between conversations, all within 1 GB of RAM. Her animated signet shows what she's doing, as a small orb in the corner or a full-screen display with subtitles and a task list.

## Architecture at a glance
```mermaid
flowchart LR
  owner([Owner])
  subgraph pc[Windows PC]
    ui[Signet UI<br/>Tauri + SVG/CSS]
    core[ELYSIA Core<br/>Python]
    cc[Claude Code CLI<br/>headless]
    mcp[Tools MCP server<br/>allowlisted actions]
    db[(Memory<br/>SQLite)]
    apps[Windows apps]
  end
  anthropic[(Anthropic<br/>Claude Pro)]
  nous[(Nous Portal<br/>backup brain)]
  ddg[(DuckDuckGo)]
  fish[(Fish Audio<br/>speech in / out)]

  owner -- voice, hotkey, click --> core
  core -- spoken reply --> owner
  ui <-- "state, subtitles, tasks (WebSocket, localhost)" --> core
  core <-- "turns / events (stdin/stdout)" --> cc
  cc -- HTTPS --> anthropic
  cc -- "tool calls (MCP)" --> mcp
  mcp -- open / close --> apps
  mcp -- facts --> db
  core -- "audio / text (HTTPS)" --> fish
  core -. "if Claude is down (HTTPS)" .-> nous
  core -. "backup's web search (HTTPS)" .-> ddg
```
Detailed PlantUML sources live in [`docs/architecture/`](docs/architecture/).

## Quick start
Run the core on Windows (Python 3.12, Claude Code signed in):

```
cd core
py -3.12 -m venv .venv
.venv\Scripts\pip install -e ".[dev,voice]"
.venv\Scripts\python -m elysia.secrets set fish_api_key
.venv\Scripts\python -m elysia --dev
```

It prints a link to the signet page, connected live. Press `Win+Alt+E` or click the signet, then speak. Without a Fish Audio key she uses Groq for listening (`python -m elysia.secrets set groq_api_key`) and Edge-TTS for speaking. Without either speech-to-text key, or without the `voice` extras, you can still type in the terminal or the HUD. The wake word needs a custom "Elysia"/"Ely" model: set `wake_model` in `settings.yaml` (see [runbook](docs/runbook.md#wake-word-tuning)).

Optional backup brain, used automatically when Claude Code is down or over its limit ([ADR 0012](docs/adr/0012-backup-brain-with-automatic-failover.md)). Store the Nous key once; the command asks for it without showing it. Web search on the backup uses DuckDuckGo and needs no key:

```
.venv\Scripts\python -m elysia.secrets set nous_api_key
```

To see the signet with your emblem, first generate your emblem's shape file. It's kept out of git because the emblem art isn't ours ([ADR 0011](docs/adr/0011-emblem-art-stays-local.md)):

```
pip install opencv-python-headless numpy potracer
python tools/trace_signet.py <path-to-emblem.jpg> prototype/signet/assets/signet-shape.js
```

Optional Cyrene theme from your own art pack (also kept out of git, [ADR 0013](docs/adr/0013-character-theme-pack-stays-local.md)):

```
pip install pillow
python tools/import_theme.py <path-to-Cyrene-pack.zip> prototype/signet/assets/theme
```

Optional 3D figurine from your own MMD model (also kept out of git, [ADR 0014](docs/adr/0014-mmd-figurine-replaces-signet-in-hud.md)). In the HUD she replaces the signet, talks, blinks and moves:

```
python tools/import_model.py <path-to-model.zip> prototype/signet/assets/model
```

Then open [`prototype/signet/index.html`](prototype/signet/index.html) in Edge or Chrome. Without the shape file, a placeholder emblem is shown; without the theme pack, the default lavender look. The figurine needs the page served over http: use the link `python -m elysia --dev` prints (from disk, the signet shows instead).

| Key | Action |
|---|---|
| `1`–`5` | Idle, listening, thinking, speaking, error |
| `B` | Replay boot animation |
| `F` | Switch compact orb / full-screen HUD (or double-click the signet) |
| `S` | Run a demo conversation |
| `D` | Hide the prototype controls |
| `M` | Lite mode: turn the figurine and decorative effects off or on (also the button top right) |

## Docs
| Doc | What it answers |
|---|---|
| [PRD](docs/PRD.md) | What we're building and why |
| [TSD](docs/TSD.md) | How it's built |
| [ADRs](docs/adr/README.md) | Why we chose X over Y |
| [Failure modes](docs/failure-modes.md) | What breaks and what happens then |
| [Runbook](docs/runbook.md) | What to do when it breaks |

## Inspiration
ELYSIA is a personal fan project, heavily inspired by **Elysia** from *Honkai Impact 3rd* and **Cyrene** from *Honkai: Star Rail*. Her name, her calm and warm personality, and her lavender signet all come from them.

ELYSIA is not affiliated with or endorsed by HoYoverse. The characters and their emblem art belong to HoYoverse. The emblem is not included in this repo: you trace it locally from your own image (see [ADR 0011](docs/adr/0011-emblem-art-stays-local.md)), so a fresh clone shows a placeholder signet.

## Status
- **Done:** design docs; signet prototype (1.8 s line-draw boot, endless idle loop, all states, compact and HUD modes, subtitles, task list); emblem tracer.
- **Built (phase 1a, steps 1–3):** core skeleton, settings, JSON logs, SQLite memory, UI bridge (WebSocket contract), Claude Code session (locked down, crash-resume), tools MCP server, fast path, typed turns.
- **Built (phase 1a, step 4):** voice: microphone and speaker, wake word (openWakeWord, needs your trained model), global hotkey, end-of-speech detection (Silero, energy fallback), speech-to-text (Fish Audio, retry, Groq fallback), streaming Fish Audio voice with Edge-TTS then subtitles-only fallback, follow-up window, interrupt by hotkey or click. Not yet run on a Windows PC with real keys.
- **Built:** backup brain on Nous Portal with automatic failover, DuckDuckGo web search, keys in Windows Credential Manager. Tested live against Nous Portal.
- **Tests:** 85, with fakes for audio, Claude and vendors.
- **Next:** try voice and the backup brain on Windows with real keys and measure latency (TSD open question 1); then step 5, the Tauri window.
- **Later:** phase 2, the 3D figurine.
