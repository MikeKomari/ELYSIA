# 0020. Emotion tags drive her face, body and tone of voice; playful persona

- **Status:** Proposed
- **Date:** 2026-12-14
- **Changes:** [PRD R-05](../PRD.md#requirements) and [TSD §Persona](../TSD.md#persona) ("calm, composed, serious")

## Context
The owner wants her to feel alive: at least 15 animations the brain can call, a tone of voice to match, and the personality of Elysia from Honkai Impact 3rd (playful, bubbly, a little flirty, elegant, kind), always safe for work.

## Decision
We chose **inline tags in her reply** (`<happy> Morning~ <wink> Did you dream of me?`) over **a separate tool call per emotion**:
- 25 tags (smile, happy, laugh, wink, excited, love, blush, shy, playful, proud, surprised, curious, thinking, cheek, pout, sad, sorry, worried, sleepy, wave, nod, no, confused, thanks, relieved), listed in `core/elysia/emotions.py` and taught in the persona prompt.
- The core strips tags from the stream (even when one is split across chunks), so they never reach subtitles, memory or the voice. Unknown tags are dropped.
- Each sentence carries the emotion in force when it starts. Just before that sentence plays, the core sends `emote` to the UI, and the figurine plays that face and body animation.
- Tone of voice per emotion: Edge-TTS rate, pitch and volume; Kokoro speed; Fish Audio emotion markers (e.g. `(happy)`) when a Fish key is used.
- The persona becomes playful, bubbly, elegant, kind and SFW. Replies stay short (1–2 sentences).

## Alternatives considered
| Option | Why not |
|---|---|
| A tool call per emotion | Adds a round trip per emotion and can't sit at the right point mid-sentence. |
| Guess the emotion from the words (sentiment) | No extra prompt, but it is often wrong and can't express a wink. |

## Consequences
- Good: one prompt line; works the same for Claude and the backup brain; a model that ignores the tags just gets the random gestures.
- Bad: tags cost a few tokens per reply. A brain that writes `<` in normal text keeps it (only `<word>` is treated as a tag).
- Bad: Edge prosody is subtle; Fish markers are stronger but need a paid key.
