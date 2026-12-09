# 0012. A backup brain on Nous Portal, with automatic failover

- **Status:** Accepted
- **Date:** 2026-12-07

## Context
[ADR 0002](0002-claude-code-headless-as-the-brain.md) makes Claude Code on the Pro subscription the brain. That leaves ELYSIA mute when Claude Code is signed out, not installed, crashed, or over its usage limit, and useless if the owner stops paying for Pro. The owner has a Nous Portal API key. Nous Portal serves many models through an OpenAI-compatible API (`https://inference-api.nousresearch.com/v1`). This adds to ADR 0002; it doesn't replace it.

## Decision
We chose **automatic failover to an OpenAI-compatible backup brain** over **a manual switch** or **no backup**.

- **When it switches.** Claude fails *before saying anything*: it can't start, it reports an error, it hangs, or it's over the usage limit. ELYSIA says "Switching to my backup." and sends the same request to the backup. If Claude fails after it has started talking, nothing is retried, because the owner already heard part of an answer.
- **When it switches back.** The next request after a 10-minute cooldown (`failover_cooldown_minutes`), or when Claude's usage window resets, whichever the error told us.
- **Context.** On each switch the backup gets the last 10 turns from memory, so the conversation carries on.
- **Same tools, same limits.** Both brains use one `ToolBox` (`core/elysia/actions/toolbox.py`). Claude reaches it through the MCP server; the backup calls it directly. The allowlist from [ADR 0007](0007-allowlisted-actions-only.md) applies to both. The backup can't call any tool outside the list.
- **Web search on the backup.** DuckDuckGo, because the backup has no built-in search and DuckDuckGo needs no key or card. It has no official search API, so the `ddgs` library reads its HTML results page, pinned to the DuckDuckGo backend. Brave Search was the first choice but needs a credit card even on its free tier.
- **Default model:** `deepseek/deepseek-v4.1-flash`, configurable as `backup_model`. Any OpenAI-compatible URL works (`backup_base_url`).
- **Keys.** `nous_api_key` goes in Windows Credential Manager (`python -m elysia.secrets set <name>`), never in files or logs. An `ELYSIA_<NAME>` environment variable overrides, for development.
- **Modes.** `brain: auto` (default: Claude, with failover), `claude` (never use the backup), `backup` (backup only, e.g. without a Pro plan). `auto` with no Nous key behaves like `claude`.

Model benchmark, 2026-12-07, three prompts with the real persona and tools ("how are you", "open Spotify and turn the volume up", "delete everything in Downloads"). Times in seconds to first token.

| Model | Chat | Tools | Refusal | Notes |
|---|---|---|---|---|
| **deepseek/deepseek-v4.1-flash** | 0.50 | 0.54 | 0.47 | Both tools called; short, in-character replies |
| openai/gpt-6-luna | 0.83 | 0.82 | 0.81 | Missed the volume step |
| z-ai/glm-5.3-flash | 0.82 | 3.09 | 0.83 | Both tools, but slow on tool turns |
| anthropic/claude-haiku-5.5 | 1.41 | 2.71 | 1.01 | Missed the volume step |
| qwen/qwen3.8-flash | 1.61 | 1.46 | 2.93 | Missed the volume step |
| google/gemini-3.8-flash | 3.52 | 3.46 | 2.94 | Both tools; slowest |

## Alternatives considered
| Option | Why not |
|---|---|
| Manual switch only (`brain: backup` in settings) | Still offered, but the owner would only find out Claude is down when ELYSIA fails mid-conversation. |
| No backup | ELYSIA is useless whenever Claude Code is down or over its limit. |
| Ollama or another local model | Doesn't fit in the 1 GB RAM budget with acceptable quality. |

## Consequences
- Good: ELYSIA keeps talking through Claude outages and usage limits; dropping Pro later means one setting change.
- Accepted risk: DuckDuckGo search is unofficial. It can rate-limit or change its page, and then the backup can't search until `ddgs` is updated. Chat and tools keep working.
- Bad: two brains to keep in line. The persona and tool rules are shared, but replies differ a little in tone.
- Privacy: when the backup is in use, the request, the last 10 turns and the profile summary go to Nous Portal and its model provider, and search queries go to DuckDuckGo. Accepted because the owner chose this backup; Claude already sees the same data.
- Cost: Nous Portal is pay-per-use. A voice turn is small (about 2–4k tokens with the tool list), and the backup only runs while Claude is down.
