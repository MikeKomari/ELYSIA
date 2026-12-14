# 0019. Kokoro on the PC as the offline voice backup

- **Status:** Proposed
- **Date:** 2026-12-14
- **Builds on:** [0015](0015-edge-tts-default-voice.md) ("Kokoro next")

## Context
Speaking is a must. Edge-TTS ([ADR 0015](0015-edge-tts-default-voice.md)) needs the internet and an unofficial endpoint that can change without notice. When it fails, ELYSIA falls back to subtitles only.

## Decision
We chose **Kokoro 82M through `kokoro-onnx`, int8 model** over **Piper**:
- Voice chain: the chosen voice (Edge by default, or Fish), then Edge, then Kokoro, then subtitles only. `tts_provider: kokoro` makes Kokoro the main voice.
- `setup.cmd` downloads the two model files (~120 MB) once from the kokoro-onnx GitHub releases into `%LOCALAPPDATA%\ELYSIA\models\kokoro`, checks each against a fixed SHA-256, and writes them atomically. The core never downloads at run time.
- It loads in the background at start-up (under a second) and synthesises in a worker thread.
- Voice `af_heart` by default; eight voices are offered in the settings panel.

## Alternatives considered
| Option | Why not |
|---|---|
| Piper | Smaller and faster, but its voices sound flatter; Kokoro sounds closer to Edge. |
| Subtitles only when offline (today) | Breaks "she always speaks". |

## Consequences
- Good: she speaks with no internet and no key. Measured here (Linux CPU): 1.3 s to make 2.4 s of speech, model load 0.7 s.
- Bad: ~120 MB on disk. RAM while loaded is estimated at 150–300 MB; **measure on Windows** with Whisper and the 3D model on, against the 1 GB budget.
- Bad: its voice differs from Edge's, so a fallback mid-reply changes her voice.
