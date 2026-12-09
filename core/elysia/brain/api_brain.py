"""Backup brain: any OpenAI-compatible chat API (default: Nous Portal), with ELYSIA running the tool loop.

It emits the same events as the Claude Code session (TextDelta, ToolCall, ToolDone, TurnResult), so the
orchestrator, signet and memory don't know which brain answered. Tools come only from the shared
ToolBox, so the backup can do exactly what Claude can and nothing more (ADR 0007, ADR 0012).
"""
from __future__ import annotations

import asyncio
import json
import logging
import time
from collections.abc import AsyncIterator
from typing import Any

import httpx

from ..actions.toolbox import ToolBox
from .events import BrainEvent, TextDelta, ToolCall, ToolDone, TurnResult
from .session import BrainError, BrainTimeout

log = logging.getLogger(__name__)
MAX_TOOL_ROUNDS = 6        # a turn may chain tools, but never loop forever
MAX_HISTORY = 40           # messages kept in context (system prompt excluded)


class ApiBrain:
    def __init__(self, base_url: str, model: str, api_key: str | None, toolbox: ToolBox, system_prompt: str,
                 timeout: float = 60.0, client: httpx.AsyncClient | None = None):
        self.url = base_url.rstrip("/") + "/chat/completions"
        self.model = model
        self.api_key = api_key
        self.toolbox = toolbox
        self.system_prompt = system_prompt
        self.timeout = timeout
        self.session_id: str | None = None
        self.history: list[dict[str, Any]] = []
        self._client = client
        self._lock = asyncio.Lock()

    @property
    def configured(self) -> bool:
        return bool(self.api_key)

    def seed(self, turns: list[tuple[str, str]]) -> None:
        """Carry recent conversation over from the other brain: [(role 'user'|'elysia', text), ...]."""
        self.history = [{"role": "user" if r == "user" else "assistant", "content": t} for r, t in turns]

    async def ask(self, text: str) -> AsyncIterator[BrainEvent]:
        if not self.api_key:
            raise BrainError("backup brain has no API key")
        async with self._lock:
            self.history.append({"role": "user", "content": text})
            t0 = time.monotonic()
            full_text = ""
            for _ in range(MAX_TOOL_ROUNDS):
                content, calls = "", {}
                async for kind, payload in self._stream():
                    if kind == "text":
                        content += payload
                        yield TextDelta(payload)
                    else:
                        idx, call_id, name, args = payload
                        c = calls.setdefault(idx, {"id": "", "name": "", "args": ""})
                        c["id"] = c["id"] or call_id
                        c["name"] += name
                        c["args"] += args
                full_text += content
                if not calls:
                    self.history.append({"role": "assistant", "content": content})
                    break
                ordered = [calls[i] for i in sorted(calls)]
                self.history.append({"role": "assistant", "content": content or None, "tool_calls": [
                    {"id": c["id"] or f"call_{i}", "type": "function", "function": {"name": c["name"], "arguments": c["args"] or "{}"}}
                    for i, c in enumerate(ordered)]})
                for i, c in enumerate(ordered):
                    cid = c["id"] or f"call_{i}"
                    try:
                        args = json.loads(c["args"] or "{}")
                    except json.JSONDecodeError:
                        args = {}
                    yield ToolCall(cid, c["name"], args if isinstance(args, dict) else {})
                    result = await self.toolbox.call(c["name"], c["args"])
                    yield ToolDone(cid, not result.get("ok", False))
                    self.history.append({"role": "tool", "tool_call_id": cid, "content": json.dumps(result)})
            else:
                log.warning("backup brain hit the tool-round limit")
            del self.history[:-MAX_HISTORY]
            yield TurnResult(full_text, False, "success", int((time.monotonic() - t0) * 1000))

    async def _stream(self) -> AsyncIterator[tuple[str, Any]]:
        body = {"model": self.model, "stream": True, "max_tokens": 600, "tools": self.toolbox.schemas(),
                "messages": [{"role": "system", "content": self.system_prompt}, *self.history]}
        headers = {"Authorization": f"Bearer {self.api_key}"}
        client = self._client or httpx.AsyncClient(timeout=self.timeout)
        try:
            async with client.stream("POST", self.url, json=body, headers=headers) as r:
                if r.status_code in (401, 403):
                    raise BrainError(f"backup brain rejected the key ({r.status_code})")
                if r.status_code == 429:
                    raise BrainError("backup brain rate limited")
                if r.status_code >= 400:
                    raise BrainError(f"backup brain HTTP {r.status_code}: {(await r.aread())[:200]!r}")
                async for line in r.aiter_lines():
                    if not line.startswith("data:"):
                        continue
                    data = line[5:].strip()
                    if data == "[DONE]":
                        break
                    try:
                        delta = ((json.loads(data).get("choices") or [{}])[0].get("delta") or {})
                    except (json.JSONDecodeError, AttributeError, IndexError):
                        continue
                    if delta.get("content"):
                        yield "text", delta["content"]
                    for tc in delta.get("tool_calls") or []:
                        f = tc.get("function") or {}
                        yield "tool", (tc.get("index", 0), tc.get("id") or "", f.get("name") or "", f.get("arguments") or "")
        except httpx.TimeoutException as exc:
            raise BrainTimeout("backup brain timed out") from exc
        except httpx.HTTPError as exc:
            raise BrainError(f"backup brain unreachable: {exc}") from exc
        finally:
            if self._client is None:
                await client.aclose()

    async def stop(self) -> None:
        return None
