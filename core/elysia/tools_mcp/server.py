"""ELYSIA's tools MCP server, started by Claude Code over stdio. The ONLY way Claude can act (ADR 0007).

Run directly for testing:  python -m elysia.tools_mcp
"""
from __future__ import annotations

import logging

from mcp.server.mcpserver import MCPServer

from .. import config, logs, paths
from ..actions.apps import AppRegistry
from ..actions.media import media_control as _media
from ..actions.urls import open_url as _open_url
from ..memory.store import MEMORY_KINDS, MemoryStore

log = logging.getLogger("elysia.tools")


def build_server(registry: AppRegistry, store: MemoryStore) -> MCPServer:
    mcp = MCPServer("elysia")

    def audit(tool: str, args: dict, result: dict) -> dict:
        logs.event(log, "tool call", tool=tool, args=args, ok=result.get("ok"))
        return result

    @mcp.tool()
    def list_apps() -> dict:
        """List the apps ELYSIA is allowed to open and close."""
        return audit("list_apps", {}, {"ok": True, "apps": registry.names()})

    @mcp.tool()
    def open_app(name: str) -> dict:
        """Open an app from the owner's allowlist by its name or alias (e.g. "Spotify")."""
        return audit("open_app", {"name": name}, registry.open(name).as_dict())

    @mcp.tool()
    def close_app(name: str) -> dict:
        """Ask an app from the owner's allowlist to close normally (it may ask to save). Never force-kills."""
        return audit("close_app", {"name": name}, registry.close(name).as_dict())

    @mcp.tool()
    def media_control(action: str, steps: int = 1) -> dict:
        """Control media playback. action: play_pause, next, previous, volume_up, volume_down, mute.
        steps (1-10) applies to volume only."""
        return audit("media_control", {"action": action, "steps": steps}, _media(action, steps).as_dict())

    @mcp.tool()
    def open_url(url: str) -> dict:
        """Open an https link in the owner's default browser."""
        return audit("open_url", {"url": url}, _open_url(url).as_dict())

    @mcp.tool()
    def remember(kind: str, content: str) -> dict:
        """Store a lasting fact about the owner. kind: preference, fact, person or topic.
        content: one short self-contained sentence, e.g. "Prefers metric units"."""
        if kind not in MEMORY_KINDS:
            return audit("remember", {"kind": kind}, {"ok": False, "message": f"kind must be one of {MEMORY_KINDS}"})
        try:
            mid = store.remember(kind, content)
        except ValueError as exc:
            return audit("remember", {"kind": kind}, {"ok": False, "message": str(exc)})
        return audit("remember", {"kind": kind}, {"ok": True, "id": mid})

    @mcp.tool()
    def recall(query: str, limit: int = 5) -> dict:
        """Search ELYSIA's memory of the owner by keywords. Returns up to `limit` memories with ids."""
        found = [{"id": m.id, "kind": m.kind, "content": m.content, "since": m.created_at[:10]}
                 for m in store.recall(query, limit)]
        return audit("recall", {"query": query}, {"ok": True, "memories": found})

    @mcp.tool()
    def forget(memory_id: str) -> dict:
        """Forget one memory by the id returned from recall."""
        ok = store.forget(memory_id)
        return audit("forget", {"memory_id": memory_id},
                     {"ok": ok, "message": "Forgotten." if ok else "No active memory with that id."})

    return mcp


def main() -> None:
    settings = config.load_settings()
    logs.setup(settings.log_level, name="elysia-tools")
    # stdout belongs to the MCP protocol; logging above goes to file and stderr only.
    server = build_server(AppRegistry(config.load_apps()), MemoryStore(paths.db_path()))
    server.run()   # stdio


if __name__ == "__main__":
    main()
