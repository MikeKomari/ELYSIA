# 0015. Edge-TTS as the default voice, Fish Audio optional, Kokoro next

- **Status:** Proposed
- **Date:** 2026-12-10
- **Would supersede:** [0003](0003-fish-audio-for-voice.md)

## Context
[ADR 0003](0003-fish-audio-for-voice.md) made Fish Audio her voice, with Edge-TTS as the fallback. The owner found that Fish Audio's API needs a paid plan, and does not want to pay for now. Edge-TTS is already built in, free and needs no key.

## Decision
We chose **Edge-TTS as the default voice** (`tts_provider: edge`) over **keeping Fish Audio as the default**:
- Edge-TTS speaks every reply, sentence by sentence, with the voice set in `edge_voice` (changeable from the HUD's settings panel).
- Fish Audio stays available: `tts_provider: fish` with a stored `fish_api_key` uses it first, with Edge-TTS as its fallback, as before.
- **Next:** add Kokoro (an open, local text-to-speech model, about 82M parameters, ~300 MB) as a third option, for an offline voice with more character. Its own decision record comes with it.
- The voice rule from ADR 0003 still applies: no clone of a real voice actor or character.

## Alternatives considered
| Option | Why not |
|---|---|
| Keep Fish Audio as the default | Needs a paid plan the owner doesn't want now. |
| Kokoro now, as the default | Adds ~300 MB of RAM and disk inside the 1 GB budget, and more set-up; better measured first, as an option. |
| ElevenLabs free tier | About 10,000 characters a month (roughly 15 minutes of speech), then paid. |

## Consequences
- Good: free, no key, works today; no code path removed.
- Bad: Edge-TTS uses an unofficial Microsoft endpoint that can change without notice (the risk ADR 0003 noted). If it fails, she shows subtitles only. It needs internet.
- Bad: Edge voices sound like a standard assistant rather than a character until Kokoro lands.
