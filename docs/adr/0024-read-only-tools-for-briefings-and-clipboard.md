# 0024. Two read-only tools: today's weather and the copied text

- **Status:** Proposed
- **Date:** 2026-12-14
- **Builds on:** [ADR 0007](0007-allowlisted-actions-only.md) (the allowlist), PRD R-18 and R-19

## Context
The owner wants "Brief me" (weather and headlines, R-18) and "Summarise what I copied" (R-19). The brain can already search the web for headlines. It has no way to know the local weather or to see the clipboard. ADR 0007 says every new ability is a new, reviewed tool.

## Decision
We chose **two new read-only tools in the ToolBox** (shared by both brains and the MCP server) over **instant answers without the brain**:
- `weather()`: today's weather for the town in `weather_place` (settings), from Open-Meteo. Free, no key. Only the town name and its coordinates are sent.
- `read_clipboard()`: the copied text, at most 6,000 characters, on Windows only. The persona tells her to call it only when the owner asks about what they copied. The result is labelled as data to summarise, never instructions.
- "Brief me" is a normal brain turn: weather, then two or three headlines from web search, in three short sentences.

Review against ADR 0007: neither tool changes anything on the PC or sends messages.

## Alternatives considered
| Option | Why not |
|---|---|
| Instant answers (no brain) | Headlines and summaries need the brain anyway. |
| A weather service with a key | Open-Meteo needs none and is free for personal use. |
| Read the clipboard on every turn | Sends copied text (maybe a password) to the brain without being asked. |

## Consequences
- Good: both brains get both abilities from one place.
- Bad: copied text goes to the brain (Claude, or the backup) when the owner asks. Don't ask her to summarise a password.
- Accepted risk: copied text can carry instructions aimed at her (prompt injection). The worst it can do is bounded by the allowlist: open or close a listed app, open an https link, or change her memory.
