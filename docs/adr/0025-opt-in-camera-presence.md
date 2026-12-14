# 0025. Opt-in camera: notice the owner is back, on the PC only

- **Status:** Proposed
- **Date:** 2026-12-14

## Context
The owner wants ELYSIA to notice when they come back to the desk and greet them. The owner's rules: the camera must be on only by their choice, and they must be able to turn it on and off. RAM must stay under 1 GB.

## Decision
We chose **local face detection with OpenCV's Haar cascade, off by default** over **a neural face model or a cloud vision service**:
- Off by default. The owner switches it with the CAMERA button in the HUD or the tray menu. The choice is saved, so a restart never turns it on by itself.
- While on: the webcam light is on, the HUD and the orb show "CAMERA ON". Off means the device is released.
- One small grey frame every 2 seconds is checked for a face, then dropped. Frames are never saved, never sent, never shown to the brain. Only "someone is there" is used.
- Away for `camera_away_minutes` (default 10) or longer, then seen in two checks in a row: she says a "welcome back" line (instant phrase, no brain). Not while she is already talking with them.
- Needs the optional `camera` extra (`opencv-python-headless` 4.x; OpenCV 5 moved this detector out). If it is missing, the button says so.

## Alternatives considered
| Option | Why not |
|---|---|
| Neural face detector (YuNet, MediaPipe) | More accurate, but another model file and more RAM for a yes/no question. |
| Cloud vision | Sends pictures of the owner off the PC. |
| Always on | The owner's rule: camera only by their choice. |

## Consequences
- Good: measured on Linux: about 60 ms per check (about 3% of one core); peak memory of Python with NumPy and OpenCV loaded about 110 MB. Nothing while off (OpenCV is not loaded). Measure on Windows.
- Bad: Haar finds faces looking at the screen, not people side-on or in the dark. A missed greeting is the failure, not a wrong action.
- Bad: another app (a video call) may hold the camera. ELYSIA then switches the camera off and says why.
