# 0001. Run ELYSIA natively on Windows, not in WSL

- **Status:** Accepted
- **Date:** 2026-12-06

## Context
The owner has both Windows and WSL. ELYSIA needs the microphone and speakers, has to launch and close Windows apps (Spotify, WhatsApp), and needs a transparent, always-on-top overlay window. WSL has no direct access to the audio devices, to Windows app launch protocols (`spotify:`, `whatsapp:`) or to the desktop window manager.

## Decision
We chose **native Windows** over **WSL** because every core feature (audio, app control, overlay window) is a Windows feature.

## Alternatives considered
| Option | Why not |
|---|---|
| WSL (Linux) | Audio goes through WSLg/PulseAudio with added latency. App launching needs a `cmd.exe` bridge. Overlay windows can't be transparent. |
| Core in WSL, UI on Windows | Two operating systems to debug for one personal tool. Adds a network hop. |

## Consequences
- Good: direct access to audio, apps and windows; one OS to support.
- Bad: Windows-only. A Mac or Linux port would need new audio and app-control adapters.
- Accepted risk: no cross-platform support, because the only user runs Windows.
