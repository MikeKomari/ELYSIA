# 0010. Ship the 3D figurine in phase 2, after the signet works

- **Status:** Accepted
- **Date:** 2026-12-06

## Context
The owner wants an animated 3D figurine beside the signet. It needs a 3D engine (Three.js plus a VRM loader) and a model, which the owner will source. It is the largest memory cost in the UI.

## Decision
We chose **signet first, figurine in phase 2** over **both at once**, so the voice loop and its latency are proven before adding the heaviest UI part.

## Consequences
- Good: a smaller first release, and memory numbers measured before the figurine lands.
- Bad: phase 1 has no character body.
- Phase 2 constraint: the figurine must be a model the owner has the right to use, loaded in VRM format, and must keep total RAM under 1 GB.
