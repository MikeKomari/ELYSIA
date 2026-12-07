# 0004. Speech-to-text: Fish Audio speech recognition first, Groq Whisper as fallback

- **Status:** Accepted
- **Date:** 2026-12-06

## Context
After the wake word, ELYSIA has to turn the user's speech into text quickly. Running Whisper locally would take hundreds of MB of RAM and break the 1 GB limit. One vendor key is simpler to manage than two.

## Decision
We chose **Fish Audio speech recognition** over **Groq Whisper** because it reuses the Fish Audio key from [ADR 0003](0003-fish-audio-for-voice.md). Groq Whisper stays as the fallback if Fish's accuracy or speed falls short.

Check in phase 1a: record 20 sample commands (app names, English with Indonesian names) and compare word error rate and latency on both providers. If Fish falls short, make Groq the primary through a config switch (both sit behind the same speech-to-text interface).

## Alternatives considered
| Option | Why not |
|---|---|
| Groq Whisper (`whisper-large-v3-turbo`) | Very fast, with a free tier, but it's a second vendor and key. |
| Local faster-whisper | No network needed, but uses too much RAM and CPU for the budget. |
| Deepgram streaming | Strong real-time recognition, but a third vendor. |

## Consequences
- Good: one key; low local RAM.
- Bad: needs internet; audio leaves the machine (only after the wake word).
