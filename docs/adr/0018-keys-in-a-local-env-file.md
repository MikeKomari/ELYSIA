# 0018. Keys and local paths in a git-ignored `.env` file

- **Status:** Proposed
- **Date:** 2026-12-14
- **Changes:** [TSD §Security](../TSD.md#security) ("keys never in files")

## Context
The last set-up took 14 steps. Each key needed its own `python -m elysia.secrets set ...` command, and the theme and model needed their own import commands with long paths. The owner wants one file to fill in and one script to run.

## Decision
We chose **a `.env` file in the repo folder, git-ignored, read at start-up** over **Windows Credential Manager only**:
- `.env.example` (committed) lists every value: the three optional keys (`ELYSIA_NOUS_API_KEY`, `ELYSIA_FISH_API_KEY`, `ELYSIA_GROQ_API_KEY`) and the paths to the owner's theme and model zips.
- `setup.cmd` copies it to `.env` and opens it in Notepad the first time.
- The core loads `.env` into its environment at start-up and logs only the names it loaded, never values. A variable already set in the real environment wins.
- Order for a key: environment (including `.env`), then Windows Credential Manager. `python -m elysia.secrets set` still works for owners who prefer it.

## Alternatives considered
| Option | Why not |
|---|---|
| Credential Manager only (today) | One command per key; the owner found it too many steps. |
| `setup.cmd` asks for each key and stores it in Credential Manager | Safer, but the owner chose a file they can edit. Still possible later. |

## Consequences
- Good: one file to fill in; re-running `setup.cmd` changes nothing that is already set.
- Bad (**accepted by the owner**): keys sit in plain text on disk. Anyone or anything that can read the repo folder can read them, including backups and sync tools (OneDrive). Keep the repo folder out of synced folders, or use Credential Manager instead.
- Bad: a mistaken `git add -f .env` would publish the keys. `.gitignore` covers it; never force-add it. If it happens, rotate the keys at once.
