# 0003. Use Fish Audio for ELYSIA's voice

- **Status:** Accepted
- **Date:** 2026-12-06

## Context
ELYSIA's voice should be calm, composed and natural. The first sound must start quickly or replies feel robotic. The owner chose Fish Audio.

## Decision
We chose **Fish Audio streaming text-to-speech** over **Edge-TTS** because its voices are more natural, and streaming lets playback start before the full sentence is ready. ELYSIA sends text to Fish Audio sentence by sentence while Claude is still writing.

Voice rule: use a voice from Fish Audio's library that is not a clone of a real voice actor or character, or one designed from scratch.

## Alternatives considered
| Option | Why not |
|---|---|
| Edge-TTS | Free, but it uses an unofficial Microsoft endpoint that can break without notice, and offers fewer expressive voices. Kept as the offline fallback. |
| ElevenLabs | Similar quality; costs more at the same usage. |

## Consequences
- Good: natural voice, streaming playback.
- Bad: paid per character (`OPEN QUESTION: estimate monthly characters after one week of use`). Needs internet.
- Accepted risk: if Fish Audio is down, ELYSIA falls back to Edge-TTS, then to subtitles only.
