# 0023. Desktop app: a Tauri shell around the page the core serves

- **Status:** Proposed
- **Date:** 2026-12-14
- **Builds on:** [ADR 0006](0006-signet-ui-tauri-svg-css.md) (Tauri as the window shell)

## Context
ELYSIA ran as a console plus a browser tab. The owner wants a real desktop app: a small floating orb, the full HUD on demand, a tray icon, and start at sign-in. ADR 0006 chose Tauri. Tauri itself can grant a page powerful abilities (files, shell, any URL), so the app's design decides how safe it is.

## Decision
We chose **a thin Tauri shell that loads the page the core already serves** over **bundling the page inside the app**:
- The app (`ui/`) starts the core as a child process (`python -m elysia --app`), reads the page link it prints (only `http://127.0.0.1:` links are accepted), and shows that page. Closing the app closes the core's input, and the core shuts down cleanly.
- The window is a transparent, frameless orb (260 px, bottom right, always on top) or the full-screen HUD. Tray menu: Open HUD, Compact orb, Hide, Mute/unmute mic, Camera on/off, Start at sign-in, Quit. One copy runs at a time.
- The page gets exactly two native abilities: drag the window, and switch between orb and HUD. No file, shell, HTTP or plugin access. The page keeps its own strict content policy (CSP).
- If the core stops, the app restarts it up to 3 times, showing a short splash message meanwhile.
- The 3D model is never built into the app. It stays in the git-ignored model folder ([ADR 0014](0014-mmd-figurine-replaces-signet-in-hud.md)).

## Alternatives considered
| Option | Why not |
|---|---|
| Bundle the page in the app | Two copies of the page to keep in step, and the model would end up inside the installer. |
| Keep the browser tab | No orb, no tray, no start at sign-in. |
| Electron | More RAM and disk (ADR 0006). |

## Consequences
- Good: one page for browser and app. The app's own RAM and WebView2's are not measured yet (TSD open question 1).
- Good: a hijacked page can do no more in the app than in a browser tab, apart from moving its own window.
- Bad: building needs Node, Rust and the Visual Studio C++ build tools (`build-app.cmd`). The app must sit inside the ELYSIA folder, or `ELYSIA_REPO` must point to it.
- Accepted risk: the app trusts any page on `127.0.0.1`. Another local program could serve one. It would still get only drag and resize, because the core's token is not in its link.
