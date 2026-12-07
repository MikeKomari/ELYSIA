# 0008. Keep long-term memory in a local SQLite file, served through ELYSIA's MCP server

- **Status:** Accepted
- **Date:** 2026-12-06

## Context
ELYSIA should remember the owner across conversations: preferences, facts, ongoing topics. Memory must stay on the PC, be easy to inspect, and support "forget that".

## Decision
We chose **SQLite with full-text search (FTS5)** over **a vector database**, because a single-user memory of a few thousand short facts is searched well enough by keywords, needs no embedding model, and is one file that's easy to back up. Claude reads and writes memory through the `remember`, `recall` and `forget` tools. At the start of each conversation, ELYSIA adds a short profile summary to the prompt.

## Alternatives considered
| Option | Why not |
|---|---|
| Vector database (Chroma, LanceDB) | Better at fuzzy recall, but needs an embedding model (more RAM or another API) and adds a dependency. Revisit if keyword recall misses too often. |
| Markdown file (CLAUDE.md style) | Simplest, but no search, and it grows without limit inside every prompt. |

## Consequences
- Good: private, small, easy to back up, and "forget" can be audited.
- Bad: keyword search misses paraphrases. `OPEN QUESTION:` track how often `recall` returns nothing useful.
- Write-ahead logging (WAL) mode is on, so the core and the MCP server can access the file at the same time.
