# Runbook

ELYSIA isn't built yet. Steps below use standard Windows and Claude Code commands. Steps that depend on code not yet written say so.

## Run the signet prototype
Once, generate your emblem's shape file (it stays local, see [ADR 0011](adr/0011-emblem-art-stays-local.md)):
```
pip install opencv-python-headless numpy potracer
python tools/trace_signet.py <path-to-emblem.jpg> prototype/signet/assets/signet-shape.js
```
Use a dark-on-light image; add `--invert` for light-on-dark. Then open `prototype/signet/index.html` in Edge or Chrome. Keys: `1`–`5` switch states, `B` replays the boot animation, `F` switches compact/HUD, `S` runs a demo conversation, `D` hides the controls.

## Run the core (development)
From the repo, on Windows PowerShell:
```
cd core
py -3.12 -m venv .venv
.venv\Scripts\python -m pip install -e ".[dev,voice]"
.venv\Scripts\python -m pytest
.venv\Scripts\python -m elysia --dev
```
Optional, for the backup brain ([ADR 0012](adr/0012-backup-brain-with-automatic-failover.md)). The command asks for the key without showing it and stores it in Windows Credential Manager:
```
.venv\Scripts\python -m elysia.secrets set nous_api_key
.venv\Scripts\python -m elysia.secrets check
```
`--dev` serves the signet page on the bridge port and prints its `http://127.0.0.1:...` link, connected to the core. Type in the terminal or in the HUD's text box. Settings and the app list are created in `%LOCALAPPDATA%\ELYSIA` on first run.

## Add the 3D figurine
Once, import your model (it stays local, see [ADR 0014](adr/0014-mmd-figurine-replaces-signet-in-hud.md)):
```
pip install pillow
python tools/import_model.py <path-to-model.zip> prototype/signet/assets/model
```
Add `--max-texture 1024` to use about a quarter of the texture memory. Then run the core with `--dev` and open the printed `http://` link; the figurine needs http and does not load from disk. `M` or the `LITE MODE` button turns her off and back on.

## Figurine not showing
- **Symptom:** HUD shows the signet instead of her.
- **Check:** the page address starts with `http://127.0.0.1` (not `file://`); `prototype/signet/assets/model/model.js` exists; the button in the top right reads `FULL MODE` (not `LITE MODE`); the browser console (F12) for load errors.
- **Fix:** open the link `--dev` prints; re-run `tools/import_model.py`; press `M`. If the PC struggles, stay in lite mode or re-import with `--max-texture 1024`.

## Deploy
`OPEN QUESTION:` no installer yet (see [TSD §Deployment](TSD.md#deployment-and-environments)).

## Roll back
`OPEN QUESTION:` depends on packaging. Planned: point the start-up shortcut at the previous release folder, restart ELYSIA, and confirm the signet reaches the idle state.

## Claude Code signed out
- **Symptom:** signet error, "Sign in to Claude Code."
- **Check:** in PowerShell, run `claude --version`, then `claude` and type `/status`.
- **Fix:** in `claude`, run `/login` and sign in with the Pro account. Restart ELYSIA.
- **Roll back if the fix fails:** reinstall Claude Code from the official instructions.
- **Escalate to:** Anthropic support status page / Claude Code issues.

## Usage limit reached
- **Symptom:** "I've hit my usage limit."
- **Check:** run `claude` and type `/status` to see when the usage window resets.
- **Fix:** with a Nous key set, nothing: the backup answers until the reset. Without one, wait for the reset; fast-path app commands keep working meanwhile.
- **Escalate to:** consider a higher plan if this happens most days (track in the turn log).

## Claude Code crash loop
- **Symptom:** ELYSIA keeps losing the conversation.
- **Check:** the last 50 lines of today's log: `Get-Content $env:LOCALAPPDATA\ELYSIA\logs\elysia-<date>.jsonl -Tail 50`.
- **Fix:** update Claude Code; if the stream format changed, pin the last working version in `settings.yaml`.
- **Roll back if the fix fails:** reinstall the previous Claude Code version.

## Voice problems
- **She can't hear me (first run):** local Whisper downloads its model (~145 MB for `base.en`) from huggingface.co on first use. Check the log for `whisper model … loaded`. If it failed, check the network and restart ELYSIA. Installed? `python -c "import faster_whisper"`; if not, `python -m pip install -e ".[voice]"` in `core`.
- **Hearing is slow:** open SETTINGS (`,`) and set Whisper size to Tiny, then restart ELYSIA.
- **No voice, subtitles only:** Edge-TTS needs internet and may have changed. Update it: `python -m pip install -U edge-tts`. Try another Edge voice in SETTINGS.
- **Microphone icon always on:** SETTINGS → Microphone → Push to talk, then restart. Wake word mode keeps the microphone open by design.
- **Settings didn't apply:** they apply when ELYSIA restarts. The panel says "Restart ELYSIA to apply."

## Fish Audio failure
- Only if `tts_provider: fish` or `stt_provider: fish` (paid key).
- **Symptom:** robotic fallback voice or subtitles only; "Voice key missing."
- **Check:** `Test-NetConnection api.fish.audio -Port 443`; check the Fish Audio status page and account balance.
- **Fix:** if the key changed, store the new one: `python -m elysia.secrets set fish_api_key`. Restart ELYSIA.
- **Escalate to:** Fish Audio support.

## Offline
- **Symptom:** "I'm offline."
- **Check:** `Test-NetConnection api.anthropic.com -Port 443`.
- **Fix:** restore the network. ELYSIA recovers on the next turn.

## No microphone
- **Symptom:** "I can't hear you."
- **Check:** Settings → Privacy & security → Microphone: access on for desktop apps. Settings → System → Sound → Input: correct device selected.
- **Fix:** close apps holding the mic exclusively (some call apps do), then wait about 10 seconds.

## Hotkey not working
- **Symptom:** `Win+Alt+E` does nothing; the log says the hotkey is taken.
- **Fix:** ELYSIA falls back to `Ctrl+Shift+Alt+E`. To pick another, set `hotkey` in `settings.yaml` (for example `ctrl+alt+f9`) and restart. On start-up the terminal lists which ways to talk are active.

## Wake word tuning
- **Symptom:** wakes on its own, or ignores "Elysia".
- **Fix:** adjust `wake_threshold` in `settings.yaml` (default 0.5): raise it for false wakes, lower it for misses. Count false wakes in the log: a `wake` event followed by `no_speech`. Retrain the custom model with more negative samples if needed.
- **No wake word at all:** `wake_model` must point to an ONNX model trained for "Elysia"/"Ely" with openWakeWord's training notebook; until then the hotkey and a click still work. The Silero VAD model files are fetched once with `python -c "import openwakeword.utils as u; u.download_models()"`; without them ELYSIA uses a simpler loudness detector (log: `Silero VAD unavailable`).

## UI gone
- **Symptom:** no signet on screen, but ELYSIA still answers.
- **Fix:** say "Elysia, show yourself" or use the tray icon (planned) to relaunch the UI. If it fails again, restart ELYSIA.

## Memory database problem
- **Symptom:** "I couldn't save that."
- **Check:** free disk space; `%LOCALAPPDATA%\ELYSIA\elysia.db` exists. Run `sqlite3 elysia.db "PRAGMA integrity_check;"` if `sqlite3` is installed.
- **Fix:** free disk space. If corrupt, stop ELYSIA, rename the file, and restore the latest backup (planned: daily copy to `backups\`).

## High memory
- **Symptom:** warning on the signet.
- **Check:** `Get-Process | Where-Object { $_.ProcessName -match 'elysia|claude|msedgewebview2' } | Sort-Object WorkingSet64 -Descending | Select-Object -First 10 ProcessName, @{n='MB';e={[int]($_.WorkingSet64/1MB)}}`
- **Fix:** say "Elysia, new conversation" to restart the Claude Code session; restart ELYSIA if the core itself is large, and report the log.

## Add an app
- **Symptom:** "I can't open that yet."
- **Fix:** add an entry to `apps.yaml` (planned format: `name`, `aliases`, `launch` as a path or URI such as `spotify:`, `process` for closing). Restart ELYSIA or say "Elysia, reload apps".

## Backup brain failure
- **Symptom:** "Switching to my backup." followed by "Something went wrong on my side.", or answers saying search is busy or unavailable.
- **Check:** `python -m elysia.secrets check` shows which keys are set. In today's log, look for `primary brain unavailable` (why Claude was skipped) and the backup's HTTP status.
- **Fix:** 401/403: set the key again with `python -m elysia.secrets set nous_api_key`. 429: check the balance and limits in the Nous Portal dashboard. Search says "busy" or "unavailable": DuckDuckGo is rate-limiting or changed its page; wait a few minutes, then `pip install -U ddgs`. Model gone: change `backup_model` in `settings.yaml`.
- **Roll back if the fix fails:** set `brain: claude` in `settings.yaml` to turn the backup off.
- **Escalate to:** Nous Portal support; for search, the `ddgs` project's issue tracker.
