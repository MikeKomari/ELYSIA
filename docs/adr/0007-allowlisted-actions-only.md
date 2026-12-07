# 0007. ELYSIA may only take allowlisted, non-destructive actions

- **Status:** Accepted
- **Date:** 2026-12-06

## Context
The owner's rule: no sending WhatsApp messages and no deleting files. ELYSIA may open and close apps, and do anything else that isn't dangerous. ELYSIA reads web pages, and a page can contain hidden instructions (prompt injection). So the limit can't rely on the model behaving; it has to come from which tools exist.

## Decision
We chose **a fixed allowlist of tools** over **asking for confirmation before risky actions**, because a confirmation prompt can be talked past and the owner wants no destructive actions at all.

- Claude Code's built-in shell, file and code tools are switched off (`--disallowedTools Bash Edit Write NotebookEdit Read Glob Grep`).
- ELYSIA's own MCP server exposes only these tools:

| Tool | Limit |
|---|---|
| `open_app` | Only apps listed in `apps.yaml`. Launch by path or URI. |
| `close_app` | Only apps in `apps.yaml`. Asks the window to close (like clicking X, never a force-kill), so the app can still ask to save. |
| `media_control` | Play, pause, next, previous, volume. |
| `open_url` | `https` only; opens in the default browser. |
| `remember` / `recall` / `forget` | ELYSIA's own memory database only. |

- Web search and web fetch stay on, as read-only tools.
- MCP servers the owner adds later each need a short review against this rule before they are enabled.

## Alternatives considered
| Option | Why not |
|---|---|
| Ask before every risky action | Relies on the model labelling actions correctly; prompt injection can get around it. |
| Full shell access | Can delete files or send messages. |

## Consequences
- Good: the worst a hijacked conversation can do is open or close an app on the list.
- Bad: every new ability needs a new tool in code.
