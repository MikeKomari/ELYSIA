# Failure modes

"Planned" names a signal the code doesn't have yet; the other rows are built and tested (`core/tests/`). Each row links to the runbook.

| Component | Failure | How we detect it | What the owner sees | What happens automatically | What a human does |
|---|---|---|---|---|---|
| Claude Code | Not installed or signed out | Planned: start-up check on the `system/init` event | Signet error state, "Sign in to Claude Code." | Fast-path app commands still work | [Claude Code signed out](runbook.md#claude-code-signed-out) |
| Claude Code | Pro usage limit reached | `rate_limit_event` with status `rejected`, then an error result; warnings logged earlier at `allowed_warning` | "I've hit my usage limit. I'll be back around <time>." | Fast path keeps working; chat paused | [Usage limit](runbook.md#usage-limit-reached) |
| Claude Code | Process crashes or hangs | Process exit during a turn; no event for `turn_timeout_seconds` (default 90) | "I lost my train of thought. Say that again?", then idle | Next turn restarts it with backoff (1 s, 5 s, 30 s) and `--resume`s the same session | [Claude Code crash loop](runbook.md#claude-code-crash-loop) |
| Fish Audio TTS | Down, slow (> 2 s to first audio) or key rejected | HTTP status / first-audio timeout per sentence (`tts_fallback` log event) | Edge-TTS voice, then subtitles only (`tts_unavailable`). Planned: warning on signet | Fall back per [ADR 0003](adr/0003-fish-audio-for-voice.md) | [Fish Audio failure](runbook.md#fish-audio-failure) |
| Speech-to-text | Down or slow | HTTP status / 10 s timeout (`stt_failed` log event) | "I didn't catch that." | Retry once, then Groq fallback if configured | [Fish Audio failure](runbook.md#fish-audio-failure) |
| Network | Offline | Planned: all cloud calls fail | Error state, "I'm offline." | Fast path still works (open/close apps) | [Offline](runbook.md#offline) |
| Microphone | Missing, muted or taken by another app | Audio device error at open | Signet error, "I can't hear you." | Retry device every 10 s | [No microphone](runbook.md#no-microphone) |
| Wake word | Too many false wakes, or misses | `wake` log events followed by `no_speech` | Signet wakes on its own, or ignores the name | None | [Wake word tuning](runbook.md#wake-word-tuning) |
| Signet UI | Window crashes, or core gone | WebSocket disconnect (UI shows "Core offline. Reconnecting…" and retries with backoff) | Signet disappears; voice still works | Core relaunches UI once, then stays voice-only | [UI gone](runbook.md#ui-gone) |
| Memory DB | Locked, corrupt or disk full | Planned: SQLite error on write | Replies still work; "I couldn't save that." | Writes skipped and logged; reads continue if possible | [Memory database problem](runbook.md#memory-database-problem) |
| Secrets | Fish Audio key missing or expired | Start-up check (log `voice: no Fish Audio key`); 401 on call | Edge-TTS voice; Groq listens if its key is stored, else typed input only. Planned: "Voice key missing." on the signet | Fall back to Edge-TTS | [Fish Audio failure](runbook.md#fish-audio-failure) |
| Bad update | New build fails to start or misbehaves | Planned: start-up health check fails | Signet stuck in error or absent | None | [Roll back](runbook.md#roll-back) |
| RAM | Working set grows past 1 GB | Planned: self-check every 5 min | Warning on signet | Restart Claude Code session if it is the cause | [High memory](runbook.md#high-memory) |
| Tools MCP | App not in `apps.yaml`, or launch fails | Tool returns `ok: false`; logged in `elysia-tools-*.jsonl` | "I couldn't open <app>." (details only in the log) | None | [Add an app](runbook.md#add-an-app) |
