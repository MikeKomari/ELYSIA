# Runbook

Steps below use standard Windows and Claude Code commands. Steps that depend on code not yet written say so.

## Set up and start (the easy way)
1. Install Python 3.12 or newer (python.org) and Claude Code; run `claude` once and sign in.
2. Double-click `setup.cmd` in the repo folder. The first time, it opens `.env` in Notepad: fill in what you have (all optional: keys, and the full paths to your theme and model zips), save, close Notepad.
3. Wait for the summary. Each step says OK, SKIP or FAIL. A FAIL doesn't stop the rest; fix it and run `setup.cmd` again (it only redoes what's missing; `setup.cmd --force` redoes the theme, model and phrase clips).
4. Double-click `start.cmd`. It runs ELYSIA and opens her page in your browser.

What `setup.cmd` does: finds Python, makes `core\.venv`, installs the packages with `python -m pip` (never `pip.exe`, which Windows Application Control can block), creates `.env`, imports your theme and model, downloads Whisper (~145 MB) and the offline voice (~120 MB, checksum-verified), makes her 45 phrase clips, and checks for Claude Code.

## Desktop app
The app shows her as a floating orb in the bottom-right corner, with the HUD on demand, a tray icon, and optional start at sign-in ([ADR 0023](adr/0023-desktop-app-shell.md)). It runs the core for you.
1. Once, install: Node.js 20 or newer (nodejs.org), Rust (rustup.rs), and Visual Studio Build Tools with "Desktop development with C++".
2. Run `setup.cmd` (if you haven't), then double-click `build-app.cmd`. The first build takes several minutes.
3. Start `ui\src-tauri\target\release\elysia-desktop.exe`, or install it from `ui\src-tauri\target\release\bundle\nsis`. If you install it outside the ELYSIA folder, set the user environment variable `ELYSIA_REPO` to the ELYSIA folder.
4. Drag the orb to move it; click to talk; double-click for the HUD. Tray menu: Open HUD, Compact orb, Hide, Mute/unmute mic, Camera on/off, Start at sign-in, Quit.

## Desktop app problems
- **Splash says "Run setup.cmd first":** the app found the ELYSIA folder but no `core\.venv`. Run `setup.cmd`.
- **Splash says it can't find the ELYSIA folder:** set `ELYSIA_REPO` (step 3 above), then restart the app.
- **Splash shows an error after a few tries:** the core keeps exiting. Run `start.cmd` to see its messages in a terminal; the core log is in `%LOCALAPPDATA%\ELYSIA\logs`.
- **Two orbs:** only one copy runs; a second start brings the first to the front.

## Emotion gallery (demo)
Run the core with `--dev` (or `start.cmd`), then change the end of the page address from `index.html?...` to `gallery.html`. Scroll the list (or press ↑ ↓) and she plays each emotion as it reaches the middle. `SOUND` (or `S`) switches the sound effects on and off; the page remembers the choice. Needs the 3D model.

## Run the signet prototype
The emblem is included ([ADR 0017](adr/0017-commit-the-owners-emblem.md)). To re-trace or swap it:
```
pip install opencv-python-headless numpy potracer
python tools/trace_signet.py <path-to-emblem.jpg> prototype/signet/assets/signet-shape.js
```
Use a dark-on-light image; add `--invert` for light-on-dark. Then open `prototype/signet/index.html` in Edge or Chrome. Keys: `1`–`5` switch states, `B` replays the boot animation, `F` switches compact/HUD, `S` runs a demo conversation, `E` plays the next emotion, `D` hides the controls.

## Run the core (development)
From the repo, on Windows PowerShell:
```
cd core
py -3.12 -m venv .venv
.venv\Scripts\python -m pip install -e ".[dev,voice]"
.venv\Scripts\python -m pytest
.venv\Scripts\python -m elysia --dev
```
Keys go in `.env` ([ADR 0018](adr/0018-keys-in-a-local-env-file.md)). Or, to keep a key out of files, store it in Windows Credential Manager instead; the command asks for it without showing it:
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
A VRoid or other VRM model works too: pass the `.vrm` file instead of the zip ([ADR 0026](adr/0026-vrm-models.md)). Add `--max-texture 1024` (MMD only) to use about a quarter of the texture memory. Then run the core with `--dev` and open the printed `http://` link; the figurine needs http and does not load from disk. `M` or the `LITE MODE` button turns her off and back on.

## Figurine not showing
- **Symptom:** HUD shows the signet instead of her.
- **Check:** the page address starts with `http://127.0.0.1` (not `file://`); `prototype/signet/assets/model/model.js` exists; the button in the top right reads `FULL MODE` (not `LITE MODE`); the browser console (F12) for load errors.
- **Fix:** open the link `--dev` prints; re-run `tools/import_model.py`; press `M`. If the PC struggles, stay in lite mode or re-import with `--max-texture 1024`.

## Deploy
Pull the new version into the ELYSIA folder, run `setup.cmd` (it installs any new packages), then rebuild the desktop app with `build-app.cmd` if you use it.

## Roll back
Check out the previous version (or point the shortcut at the previous release folder), run `setup.cmd`, restart ELYSIA, and confirm the signet reaches the idle state.
If the older build stops with "database schema v2 is newer than this build", the newer build added saved timers and switches. Either restore your copy of `%LOCALAPPDATA%\ELYSIA\elysia.db` from before the upgrade, or, with ELYSIA closed, remove the two new tables (this deletes saved timers and switch settings only):
```
core\.venv\Scripts\python -c "import sqlite3,os; d=sqlite3.connect(os.path.expandvars(r'%LOCALAPPDATA%\ELYSIA\elysia.db')); d.executescript('DROP TABLE timer; DROP TABLE switch; PRAGMA user_version=1;')"
```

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

## Use your own model
Any MMD model (`.pmx`) works ([ADR 0021](adr/0021-model-profile-for-any-mmd-model.md)). Set `ELYSIA_MODEL_ZIP` in `.env` and run `setup.cmd --force`, or:
```
core\.venv\Scripts\python tools/import_model.py <model.zip> prototype/signet/assets/model
```
The importer prints the parts the model lacks (for example `pout`); those animations are skipped. To fine-tune, edit `profile` in `prototype/signet/assets/model/model.js`:
- `bones` / `morphs`: which of the model's bones and expressions play each part (`head`, `wink`, `blush`, ...).
- `cheek_pose`, `wave_pose`: arm angles for the finger-to-cheek and wave moves. They were found for the first model; adjust them if the hand misses.
- `framing`: `head_margin` (space above the head) and `bottom` (how far down the shot goes).
- `hit`: sizes of the touch zones (head, cheek, hands) and which materials count as hair.
- `physics`: kept family friendly. `still` names the physics parts that never jiggle (the chest), `calm` the parts that swing slowly (hair, veils), and `calm_damping` how slowly (0 to 1; higher is calmer). Names are matched as a regular expression.
To keep your changes across re-imports, save them as JSON and pass `--profile my-profile.json`. Press `E` in the HUD to try every emotion.

## Emotions look wrong or never play
- **Check:** press `E` in the HUD: each press plays the next emotion. If none play, the model isn't loaded (see "Figurine not showing").
- **One emotion does nothing:** the model lacks that expression; see "Use your own model".
- **She never shows emotions while talking:** the brain isn't writing tags. They are taught in the persona prompt; restart ELYSIA after an update so the prompt is reloaded.

## Voice problems
- **She can't hear me (first run):** local Whisper downloads its model (~145 MB for `base.en`) from huggingface.co on first use. Check the log for `whisper model … loaded`. If it failed, check the network and restart ELYSIA. Installed? `python -c "import faster_whisper"`; if not, `python -m pip install -e ".[voice]"` in `core`.
- **Hearing is slow:** open SETTINGS (`,`) and set Whisper size to Tiny, then restart ELYSIA.
- **Different voice for a while:** Edge-TTS was unreachable and her offline Kokoro voice took over. She switches back within a minute of Edge recovering.
- **No voice, subtitles only:** Edge-TTS is down and the offline voice isn't set up. Run `setup.cmd` (it downloads Kokoro). Edge-TTS may also have changed: `core\.venv\Scripts\python -m pip install -U edge-tts`.
- **Instant phrases are slow or in an old voice:** clips are remade in the background after a voice change; or run `setup.cmd --force`. Clips live in `%LOCALAPPDATA%\ELYSIA\phrases\`, one folder per voice; delete old folders to save space.
- **A timer never rang:** timers and alarms live in memory and are lost if ELYSIA restarts. Set it again.
- **Microphone icon always on:** SETTINGS → Microphone → Push to talk, then restart. Wake word mode keeps the microphone open by design.
- **Settings didn't apply:** they apply when ELYSIA restarts. The panel says "Restart ELYSIA to apply."

## Fish Audio failure
- Only if `tts_provider: fish` or `stt_provider: fish` (paid key).
- **Symptom:** robotic fallback voice or subtitles only; "Voice key missing."
- **Check:** `Test-NetConnection api.fish.audio -Port 443`; check the Fish Audio status page and account balance.
- **Fix:** if the key changed, update `ELYSIA_FISH_API_KEY` in `.env` (or `python -m elysia.secrets set fish_api_key`). Restart ELYSIA.
- **Escalate to:** Fish Audio support.

## Offline
- **Symptom:** "I'm offline."
- **Check:** `Test-NetConnection api.anthropic.com -Port 443`.
- **Still works offline:** quick tools (time, timers, volume, ...), instant phrases, opening apps, local Whisper and the Kokoro voice.
- **Fix:** restore the network. ELYSIA recovers on the next turn.

## No microphone
- **Symptom:** "I can't hear you."
- **Check:** Settings → Privacy & security → Microphone: access on for desktop apps. Settings → System → Sound → Input: correct device selected.
- **Fix:** close apps holding the mic exclusively (some call apps do), then wait about 10 seconds.

## Hotkey not working
- **Symptom:** `Win+Alt+E` does nothing; the log says the hotkey is taken.
- **Fix:** ELYSIA falls back to `Ctrl+Shift+Alt+E`. To pick another, set `hotkey` in `settings.yaml` (for example `ctrl+alt+f9`) and restart. On start-up the terminal lists which ways to talk are active.

## Train the wake word
Until you train one, she listens on the hotkey or a click (push to talk). Training runs in Google's free Colab, not on your PC. It uses openWakeWord's own tools ([ADR 0005](adr/0005-openwakeword-for-wake-word.md)). openWakeWord supports English only.
1. Open the openWakeWord page, github.com/dscripka/openWakeWord, section "Training New Models", and click its simple Google Colab notebook (https://colab.research.google.com/drive/1q1oe2zOyZp7UsB3jJiQ1IFn8z5YfjwEb). Sign in with a Google account.
2. Enter the wake phrase. Prefer "Elysia" over "Ely": a longer word gives fewer false wakes. If the result mispronounces it, spell it the way it sounds (for example "eh lee zee uh").
3. Run the notebook (Runtime → Run all). openWakeWord says this takes under an hour. It makes thousands of synthetic voice clips and trains a small model from them.
4. Download the `.onnx` file it produces (ELYSIA loads ONNX models; if you only see `.tflite`, check the notebook's export step for an ONNX option). Save it as, for example, `%LOCALAPPDATA%\ELYSIA\elysia.onnx`.
5. In `settings.yaml` (or the SETTINGS panel for the mode), set:
```
mic_mode: wake_word
wake_model: C:\Users\<you>\AppData\Local\ELYSIA\elysia.onnx
wake_threshold: 0.5
```
6. Restart ELYSIA. The terminal should list "say her name" among the ways to talk. Say "Elysia" from your usual seat a few times, then tune the threshold (next section).
- **Better quality:** openWakeWord's detailed notebook (`notebooks/automatic_model_training.ipynb` in the same repo) gives more control and better models, but needs more experience.
- **Your own voice:** openWakeWord can also train a small "custom verifier" from your recordings (at least 3 saying the word, about 10 seconds of other speech) to cut false wakes. ELYSIA doesn't load verifiers yet; it's a backlog item.

## Wake word tuning
- **Symptom:** wakes on its own, or ignores "Elysia".
- **Fix:** adjust `wake_threshold` in `settings.yaml` (default 0.5): raise it for false wakes, lower it for misses. Count false wakes in the log: a `wake` event followed by `no_speech`. Retrain the custom model with more negative samples if needed.
- **No wake word at all:** `wake_model` must point to an ONNX model trained for "Elysia"/"Ely" with openWakeWord's training notebook; until then the hotkey and a click still work. The Silero VAD model files are fetched once with `python -c "import openwakeword.utils as u; u.download_models()"`; without them ELYSIA uses a simpler loudness detector (log: `Silero VAD unavailable`).

## UI gone
- **Symptom:** no signet on screen, but ELYSIA still answers.
- **Fix:** in the desktop app, use the tray icon: Open HUD or Compact orb. In the browser, open the link the core printed again. If it fails again, restart ELYSIA.

## Mic muted
- **Symptom:** she doesn't listen on the hotkey or a click; "MIC MUTED" shows.
- **Fix:** press MIC in the HUD, or Mute/unmute mic in the tray. The mute is saved, so it stays after a restart until you unmute.

## Camera problems
The camera is off unless you switch it on (CAMERA button in the HUD, or the tray) ([ADR 0025](adr/0025-opt-in-camera-presence.md)).
- **CAMERA · N/A:** camera support isn't installed. Run `setup.cmd` again (it installs the `camera` extra).
- **"Camera off: the camera could not be opened":** no webcam, or another app (a video call) is using it. Close that app and switch the camera on again. Pick another webcam with `camera_device` in `settings.yaml` (0 is the first).
- **She doesn't greet you:** she greets only after you've been away at least `camera_away_minutes` (default 10). The detector needs your face toward the screen and some light. The log shows `owner_back` each time she noticed you.
- **To be sure it's off:** the webcam light is off, and the HUD shows no "CAMERA ON".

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
