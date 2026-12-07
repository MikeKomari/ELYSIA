# 0002. Use Claude Code in headless mode as the brain, on the Claude Pro subscription

- **Status:** Accepted (subscription: decided by owner) · Proposed (persistent-session mechanism)
- **Date:** 2026-12-06

## Context
The owner has a Claude Pro subscription and no Anthropic API key. Claude Code already includes web search, web fetch, MCP support and session resume, and it signs in with the subscription. Starting a fresh `claude -p` process for every request adds a cold start (`OPEN QUESTION: measure with time claude -p "hi"`), which makes conversation feel slow.

## Decision
We chose **one long-running Claude Code process per conversation** (`claude -p --input-format stream-json --output-format stream-json --verbose`), with user turns sent over stdin, over **one process per turn**, because it pays the start-up cost once. ELYSIA reads the JSON event stream for text deltas, tool calls and to-do updates.

Settings for that process:
- `--model`: a fast model for conversation; the owner can switch it in config.
- `--append-system-prompt`: ELYSIA's personality and spoken-reply rules (see TSD §Persona).
- `--mcp-config` + `--strict-mcp-config`: only the ELYSIA tools server and any MCP servers the owner adds.
- `--disallowedTools Bash Edit Write NotebookEdit Read Glob Grep`: see [ADR 0007](0007-allowlisted-actions-only.md).
- Working directory: an empty folder under `%LOCALAPPDATA%\ELYSIA\workspace`.

## Alternatives considered
| Option | Why not |
|---|---|
| Anthropic API directly | Needs a paid API key on top of Pro, and we'd rebuild web search and MCP ourselves. |
| One `claude -p` process per turn | Simpler, but every reply pays the cold start. |
| Gemini or Groq free tiers | The owner wants Claude. |

## Consequences
- Good: no extra bill; web search, MCP and session resume come built in.
- Bad: Pro usage limits apply (`OPEN QUESTION: how many voice turns fit in one usage window; count them during the first week`). The process and its JSON stream format can change between Claude Code releases.
- Accepted risk: tied to Claude Code CLI behaviour. Mitigation: pin the Claude Code version in config and log its version at start-up.
- `OPEN QUESTION:` confirm Anthropic's current terms allow a personal, self-run tool to drive the Claude Code CLI on a Pro subscription.
