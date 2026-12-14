"""The one allowlist of things ELYSIA can do (ADR 0007), shared by both brains:
- Claude Code reaches it through the tools MCP server (elysia.tools_mcp);
- the API backup brain calls it directly (elysia.brain.api_brain).
Adding a capability means adding it here, and nowhere else.
"""
from __future__ import annotations

import json
import logging
from typing import Any

from .. import logs
from ..memory.store import MEMORY_KINDS, MemoryStore
from . import info
from .apps import AppRegistry
from .media import VK, media_control
from .urls import open_url
from .websearch import web_search

log = logging.getLogger("elysia.tools")


def _fn(name: str, description: str, props: dict, required: list[str]) -> dict:
    return {"type": "function", "function": {"name": name, "description": description,
            "parameters": {"type": "object", "properties": props, "required": required}}}


class ToolBox:
    def __init__(self, registry: AppRegistry, store: MemoryStore, web_search: bool = False, weather_place: str = ""):
        self.registry = registry
        self.store = store
        self.weather_place = weather_place
        self.web_search_enabled = web_search   # only the API brain; Claude Code has its own search

    # ---- actions ----
    def list_apps(self) -> dict:
        return {"ok": True, "apps": self.registry.names()}

    def open_app(self, name: str) -> dict:
        return self.registry.open(name).as_dict()

    def close_app(self, name: str) -> dict:
        return self.registry.close(name).as_dict()

    def media_control(self, action: str, steps: int = 1) -> dict:
        return media_control(action, steps).as_dict()

    def open_url(self, url: str) -> dict:
        return open_url(url).as_dict()

    def remember(self, kind: str, content: str) -> dict:
        if kind not in MEMORY_KINDS:
            return {"ok": False, "message": f"kind must be one of {MEMORY_KINDS}"}
        try:
            return {"ok": True, "id": self.store.remember(kind, content)}
        except ValueError as exc:
            return {"ok": False, "message": str(exc)}

    def recall(self, query: str, limit: int = 5) -> dict:
        return {"ok": True, "memories": [
            {"id": m.id, "kind": m.kind, "content": m.content, "since": m.created_at[:10]}
            for m in self.store.recall(query, limit)]}

    def forget(self, memory_id: str) -> dict:
        ok = self.store.forget(memory_id)
        return {"ok": ok, "message": "Forgotten." if ok else "No active memory with that id."}

    # ---- read-only information (proposed ADR 0024) ----
    async def weather(self) -> dict:
        return await info.weather(self.weather_place)

    async def read_clipboard(self) -> dict:
        return await info.clipboard()

    # ---- schema + dispatch for the API brain ----
    def schemas(self) -> list[dict]:
        s = [
            _fn("list_apps", "List the apps you may open and close.", {}, []),
            _fn("open_app", "Open an app from the owner's allowlist by name or alias.", {"name": {"type": "string"}}, ["name"]),
            _fn("close_app", "Ask an allowlisted app to close normally (never force-kills).", {"name": {"type": "string"}}, ["name"]),
            _fn("media_control", "Control media playback; steps (1-10) applies to volume only.",
                {"action": {"type": "string", "enum": list(VK)}, "steps": {"type": "integer"}}, ["action"]),
            _fn("open_url", "Open an https link in the default browser.", {"url": {"type": "string"}}, ["url"]),
            _fn("remember", "Store a lasting fact about the owner as one short sentence.",
                {"kind": {"type": "string", "enum": list(MEMORY_KINDS)}, "content": {"type": "string"}}, ["kind", "content"]),
            _fn("recall", "Search memory about the owner by keywords.",
                {"query": {"type": "string"}, "limit": {"type": "integer"}}, ["query"]),
            _fn("forget", "Forget one memory by the id returned from recall.", {"memory_id": {"type": "string"}}, ["memory_id"]),
            _fn("weather", "Today's weather in the owner's town (for a briefing).", {}, []),
            _fn("read_clipboard", "The text the owner copied. Only when they ask about what they copied.", {}, []),
        ]
        if self.web_search_enabled:
            s.append(_fn("web_search", "Search the web; returns titles, links and snippets.",
                         {"query": {"type": "string"}}, ["query"]))
        return s

    async def call(self, name: str, raw_args: str | dict | None) -> dict:
        """Run one tool call from the model. Unknown tools and bad arguments are refused, never raised."""
        try:
            args = raw_args if isinstance(raw_args, dict) else json.loads(raw_args or "{}")
            if not isinstance(args, dict):
                raise ValueError("arguments must be an object")
        except (json.JSONDecodeError, ValueError) as exc:
            return self._audit(name, {}, {"ok": False, "message": f"Bad arguments: {exc}"})
        allowed = {s["function"]["name"] for s in self.schemas()}
        if name not in allowed:
            return self._audit(name, args, {"ok": False, "message": f"No tool named {name}."})
        try:
            if name == "web_search":
                result = await web_search(str(args.get("query", "")))
            elif name in ("weather", "read_clipboard"):
                result = await getattr(self, name)(**args)
            else:
                result = getattr(self, name)(**args)
        except TypeError as exc:
            result = {"ok": False, "message": f"Bad arguments: {exc}"}
        return self._audit(name, args, result)

    @staticmethod
    def _audit(tool: str, args: dict, result: dict) -> dict:
        logs.event(log, "tool call", tool=tool, args=args, ok=result.get("ok"))
        return result
