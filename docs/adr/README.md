# Architecture decision records

| # | Decision | Status | Date |
|---|---|---|---|
| [0001](0001-run-natively-on-windows.md) | Run natively on Windows, not WSL | Accepted | 2026-12-06 |
| [0002](0002-claude-code-headless-as-the-brain.md) | Claude Code headless as the brain, on Claude Pro | Accepted | 2026-12-06 |
| [0003](0003-fish-audio-for-voice.md) | Fish Audio for the voice | Accepted | 2026-12-06 |
| [0004](0004-speech-to-text-provider.md) | Speech-to-text: Fish Audio first, Groq fallback | Accepted | 2026-12-06 |
| [0005](0005-openwakeword-for-wake-word.md) | openWakeWord, plus hotkey and click | Accepted | 2026-12-06 |
| [0006](0006-signet-ui-tauri-svg-css.md) | Signet UI: Tauri + SVG/CSS 3D | Accepted | 2026-12-06 |
| [0007](0007-allowlisted-actions-only.md) | Allowlisted, non-destructive actions only | Accepted | 2026-12-06 |
| [0008](0008-local-sqlite-memory.md) | Local SQLite memory via MCP | Accepted | 2026-12-06 |
| [0009](0009-python-modular-monolith-core.md) | Python modular-monolith core | Accepted | 2026-12-06 |
| [0010](0010-figurine-in-phase-2.md) | 3D figurine in phase 2 | Accepted | 2026-12-06 |
| [0011](0011-emblem-art-stays-local.md) | Emblem art traced locally, never committed | Superseded by [0017](0017-commit-the-owners-emblem.md) | 2026-12-06 |
| [0012](0012-backup-brain-with-automatic-failover.md) | Backup brain on Nous Portal, with automatic failover | Accepted | 2026-12-07 |
| [0013](0013-character-theme-pack-stays-local.md) | Character theme pack, imported locally, never committed | Accepted | 2026-12-09 |
| [0014](0014-mmd-figurine-replaces-signet-in-hud.md) | MMD figurine, loaded locally, replaces the signet in the HUD | Proposed | 2026-12-09 |
| [0015](0015-edge-tts-default-voice.md) | Edge-TTS as the default voice, Fish Audio optional, Kokoro next | Proposed | 2026-12-10 |
| [0016](0016-local-whisper-speech-to-text.md) | Local Whisper speech-to-text; push to talk by default | Proposed | 2026-12-10 |
| [0017](0017-commit-the-owners-emblem.md) | Commit the owner's emblem to the repository | Accepted | 2026-12-14 |
| [0018](0018-keys-in-a-local-env-file.md) | Keys and local paths in a git-ignored `.env` file | Proposed | 2026-12-14 |
| [0019](0019-kokoro-offline-voice-backup.md) | Kokoro on the PC as the offline voice backup | Proposed | 2026-12-14 |
| [0020](0020-emotion-tags-and-playful-persona.md) | Emotion tags drive face, body and tone; playful persona | Proposed | 2026-12-14 |
| [0021](0021-model-profile-for-any-mmd-model.md) | Any MMD model through a per-model profile; VRM later | Proposed | 2026-12-14 |
| [0022](0022-instant-answers-without-the-brain.md) | Instant answers without the brain: quick tools and phrase clips | Proposed | 2026-12-14 |
| [0023](0023-desktop-app-shell.md) | Desktop app: a Tauri shell around the page the core serves | Proposed | 2026-12-14 |
| [0024](0024-read-only-tools-for-briefings-and-clipboard.md) | Two read-only tools: today's weather and the copied text | Proposed | 2026-12-14 |
| [0025](0025-opt-in-camera-presence.md) | Opt-in camera: notice the owner is back, on the PC only | Proposed | 2026-12-14 |
| [0026](0026-vrm-models.md) | VRM models as well as MMD | Proposed | 2026-12-14 |
