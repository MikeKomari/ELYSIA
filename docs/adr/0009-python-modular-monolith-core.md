# 0009. Build the core as one Python program (a modular monolith)

- **Status:** Accepted
- **Date:** 2026-12-06

## Context
The core handles microphone capture, wake word, speech services, the Claude Code process, playback and the link to the UI. The wake-word and audio libraries (openWakeWord, sounddevice) are Python-first.

## Decision
We chose **a single Python 3.12 program with clear internal modules** (audio, wake, speech, brain, actions, memory, ui_bridge) over **separate services**. The same package provides a second entry point: the MCP tools server that Claude Code starts.

## Alternatives considered
| Option | Why not |
|---|---|
| Go | Small and fast, but weak wake-word and audio library support. |
| Separate services | No benefit for one user on one PC; adds failure points. |

## Consequences
- Good: one codebase and one install; modules can be swapped behind interfaces (for example, another speech provider).
- Bad: Python's base memory (`OPEN QUESTION: measure core working set with wake word running`).
