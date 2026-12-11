# 0016. Speech-to-text runs locally with Whisper; push to talk by default

- **Status:** Proposed
- **Date:** 2026-12-10
- **Would supersede:** [0004](0004-speech-to-text-provider.md)

## Context
[ADR 0004](0004-speech-to-text-provider.md) chose Fish Audio speech recognition with Groq as the fallback, and rejected local Whisper for its RAM and CPU cost. The owner has no Fish Audio plan and no Groq account, so ELYSIA could not hear at all. The owner also wants the microphone closed unless they ask her to listen.

## Decision
We chose **local Whisper** (`stt_provider: whisper`, faster-whisper, int8 on the CPU) over **a free Groq account**:
- The model downloads once from Hugging Face on first use, then works offline. Default size `base.en` (~145 MB on disk); `tiny.en` (~75 MB, faster) and `small.en` (~480 MB, more accurate) are in the settings panel.
- It loads in the background at start-up, so the first question isn't slow.
- Fish Audio and Groq remain options. If the chosen provider has no key or isn't installed, ELYSIA uses the next one available (Whisper, Groq, Fish). Groq stays the fallback when its key is stored.
- **Push to talk is the default** (`mic_mode: push_to_talk`): the microphone opens only on the hotkey or a click, stays open for that question and the follow-up window, and is closed while she thinks and speaks. `mic_mode: wake_word` keeps the microphone open for the local wake word ([ADR 0005](0005-openwakeword-for-wake-word.md)), and needs `wake_model`.

## Alternatives considered
| Option | Why not |
|---|---|
| Groq free account | Fast and accurate with no code change, but needs an account and sends audio to the cloud. Kept as an option and fallback. |
| Keep Fish Audio first (ADR 0004) | Needs a paid plan. |
| Typing only | No new parts, but no voice input. |

## Consequences
- Good: free, private (audio never leaves the PC), works offline after the first download; the microphone is closed most of the time.
- Bad: **RAM** — the reason ADR 0004 said no. `base.en` adds roughly 150–250 MB while loaded (estimate; `tiny.en` about half). With the 3D model on, the 1 GB budget is at risk: **measure the core's working set on Windows** with Whisper loaded, and use `tiny.en` or lite mode if it is over.
- Bad: CPU. Expect roughly 0.5–1.5 s per sentence on a typical laptop CPU with `base.en` (to be measured), against ~0.3 s for Groq.
- Bad: the first run needs to reach huggingface.co to download the model. Without it she says "Sorry, I didn't catch that."
- Push to talk adds about 0.1–0.3 s while the microphone opens after the press.
