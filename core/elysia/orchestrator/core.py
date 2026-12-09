"""The conversation loop: one turn = text in (spoken or typed) -> fast path or Claude -> reply out.

Drives the signet (state, subtitles, tasks), records turns in memory, and hands finished sentences
to the speaker. Spoken input arrives through orchestrator/voice.py; typed input through the UI or terminal.
"""
from __future__ import annotations

import asyncio
import logging
import time
import uuid
from collections.abc import AsyncIterator, Callable
from datetime import datetime
from typing import Any, Protocol

from .. import logs
from ..actions.apps import AppRegistry
from ..brain.events import BrainEvent, RateLimit, TextDelta, TodoUpdate, ToolCall, ToolDone, TurnResult
from ..brain.session import BrainError
from ..memory.store import MemoryStore
from ..speech.chunker import SentenceChunker
from . import fastpath

log = logging.getLogger(__name__)


class Brain(Protocol):
    session_id: str | None

    def ask(self, text: str) -> AsyncIterator[BrainEvent]: ...


class Signet(Protocol):
    async def set_state(self, s: str, reason: str | None = None) -> None: ...
    async def set_mode(self, m: str) -> None: ...
    async def subtitle(self, turn_id: str, who: str, text: str, final: bool) -> None: ...
    async def task(self, task_id: str, title: str, status: str) -> None: ...
    def clear_tasks(self) -> None: ...


class Speaker(Protocol):
    async def say(self, sentence: str) -> None: ...   # queue; returns before the sentence is spoken
    async def finish(self) -> None: ...                # wait until everything queued is spoken
    async def stop(self) -> None: ...                  # barge-in: drop the queue, cut the audio


class SilentSpeaker:
    """Voice off (no audio libraries or keys): subtitles only."""

    async def say(self, sentence: str) -> None:
        return None

    async def finish(self) -> None:
        return None

    async def stop(self) -> None:
        return None


INTERNAL_TOOLS = {"ToolSearch"}   # bookkeeping, not something the owner should see as a task


def task_title(name: str, args: dict[str, Any]) -> str:
    short = name.removeprefix("mcp__elysia__")
    titles = {
        "open_app": f"Open {args.get('name', 'app')}",
        "close_app": f"Close {args.get('name', 'app')}",
        "list_apps": "Check app list",
        "media_control": f"Media: {str(args.get('action', '')).replace('_', ' ')}",
        "open_url": "Open link",
        "remember": "Remember this",
        "recall": "Check memory",
        "forget": "Forget",
        "WebSearch": f"Search: {str(args.get('query', ''))[:48]}",
        "web_search": f"Search: {str(args.get('query', ''))[:48]}",
        "WebFetch": "Read a web page",
    }
    return titles.get(short, short.replace("_", " ").capitalize())


TODO_STATUS = {"pending": "pending", "in_progress": "running", "completed": "done"}


def _time_word(unix: int | None) -> str:
    return datetime.fromtimestamp(unix).strftime("%H:%M") if unix else "later"


class Orchestrator:
    def __init__(self, signet: Signet, brain: Brain, registry: AppRegistry, store: MemoryStore,
                 speaker: Speaker | None = None):
        self.signet = signet
        self.brain = brain
        self.registry = registry
        self.store = store
        self.speaker = speaker or SilentSpeaker()
        self.conversation_id: str | None = None
        self._turn: asyncio.Task | None = None
        self._last_limit: RateLimit | None = None
        self.on_activate: Callable[[], None] | None = None   # set by the voice loop: click on the signet

    @property
    def busy(self) -> bool:
        """A turn is running (thinking or speaking)."""
        return self._turn is not None and not self._turn.done()

    # ---- inbound from the UI ----
    async def on_ui(self, msg: dict[str, Any]) -> None:
        t = msg["type"]
        if t == "text_input":
            self.submit(msg["text"])
        elif t == "set_mode":
            await self.signet.set_mode(msg["mode"])
        elif t == "cancel":
            await self.cancel()
        elif t == "activate":
            if self.on_activate:
                self.on_activate()
            else:
                log.info("activate pressed, but voice is off")

    def submit(self, text: str) -> asyncio.Task:
        """Start a turn; a new turn cancels one still running (the owner changed their mind)."""
        if self._turn and not self._turn.done():
            self._turn.cancel()
        self._turn = asyncio.create_task(self.handle_text(text))
        return self._turn

    async def cancel(self, state: str = "idle") -> None:
        if self._turn and not self._turn.done():
            self._turn.cancel()
        await self.speaker.stop()
        await self.signet.set_state(state)

    async def say_line(self, text: str) -> None:
        """Say one fixed line outside a turn (e.g. "I didn't catch that.") and wait for it."""
        await self._speak_all(str(uuid.uuid4()), text)
        await self.speaker.finish()
        await self.signet.set_state("idle")

    # ---- one turn ----
    async def handle_text(self, text: str) -> str:
        text = text.strip()
        if not text:
            return ""
        if self.conversation_id is None:
            self.conversation_id = self.store.start_conversation()
            self.signet.clear_tasks()
        turn_id = str(uuid.uuid4())
        t0 = time.monotonic()
        self.store.add_turn(self.conversation_id, "user", text)
        await self.signet.subtitle(turn_id, "user", text, True)
        await self.signet.set_state("thinking")

        try:
            intent = fastpath.match(text, self.registry)
            if intent:
                reply = await self._fast(intent)
            else:
                reply = await self._ask_brain(text)
        except asyncio.CancelledError:
            await self.speaker.stop()
            raise
        except BrainError as exc:
            log.error("brain failed: %s", exc)
            reply = "I lost my train of thought. Say that again?"
            await self._speak_all(turn_id, reply)
        await self.speaker.finish()   # stay in "speaking" until the last sentence has been heard
        latency = int((time.monotonic() - t0) * 1000)
        self.store.add_turn(self.conversation_id, "elysia", reply, latency_ms=latency)
        logs.event(log, "turn", path="fast" if intent else "brain", latency_ms=latency, chars=len(reply))
        await self.signet.set_state("idle")
        return reply

    async def _fast(self, intent: fastpath.Intent) -> str:
        task_id = str(uuid.uuid4())
        title = f"{intent.action.capitalize()} {intent.app}"
        await self._task(task_id, title, "running")
        result = self.registry.open(intent.app) if intent.action == "open" else self.registry.close(intent.app)
        await self._task(task_id, title, "done" if result.ok else "blocked")
        # the detailed reason goes to the log, not into ELYSIA's mouth
        reply = result.message if result.ok else f"I couldn't {intent.action} {intent.app}."
        if not result.ok:
            log.warning("fast path %s %s failed: %s", intent.action, intent.app, result.message)
        await self._speak_all(str(uuid.uuid4()), reply)
        return reply

    async def _ask_brain(self, text: str) -> str:
        turn_id = str(uuid.uuid4())
        chunker = SentenceChunker()
        reply = ""
        running: dict[str, str] = {}   # tool_use_id -> title
        result: TurnResult | None = None
        async for ev in self.brain.ask(text):
            if isinstance(ev, TextDelta):
                if not reply:
                    await self.signet.set_state("speaking")
                reply += ev.text
                await self.signet.subtitle(turn_id, "elysia", reply, False)
                for sentence in chunker.feed(ev.text):
                    await self.speaker.say(sentence)
            elif isinstance(ev, ToolCall) and ev.name not in INTERNAL_TOOLS:
                title = task_title(ev.name, ev.input)
                running[ev.id] = title
                await self._task(ev.id, title, "running")
                await self.signet.set_state("thinking")
            elif isinstance(ev, ToolDone) and ev.tool_use_id in running:
                await self._task(ev.tool_use_id, running.pop(ev.tool_use_id), "blocked" if ev.is_error else "done")
            elif isinstance(ev, TodoUpdate):
                for i, todo in enumerate(ev.todos):
                    await self._task(f"todo-{i}", str(todo.get("content", ""))[:80],
                                     TODO_STATUS.get(str(todo.get("status")), "pending"))
            elif isinstance(ev, RateLimit):
                self._last_limit = ev
                if ev.status == "allowed_warning":
                    log.warning("Claude usage warning: 5h utilisation %s", ev.five_hour_utilization)
            elif isinstance(ev, TurnResult):
                result = ev
        for tid, title in running.items():
            await self._task(tid, title, "done")
        for sentence in chunker.flush():
            await self.speaker.say(sentence)
        if result and result.is_error:
            if self._last_limit and self._last_limit.status == "rejected":
                reply = f"I've hit my usage limit. I'll be back around {_time_word(self._last_limit.resets_at)}."
            elif not reply:
                reply = "Something went wrong on my side. Try again in a moment."
            await self._speak_all(turn_id, reply)
        elif reply:
            await self.signet.subtitle(turn_id, "elysia", reply, True)
        return reply.strip()

    async def _speak_all(self, turn_id: str, text: str) -> None:
        await self.signet.set_state("speaking")
        await self.signet.subtitle(turn_id, "elysia", text, True)
        await self.speaker.say(text)

    async def _task(self, task_id: str, title: str, status: str) -> None:
        await self.signet.task(task_id, title, status)
        if self.conversation_id:
            self.store.upsert_task(self.conversation_id, task_id, title, status)
