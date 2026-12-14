"""The conversation loop: one turn = text in (spoken or typed) -> fast path or Claude -> reply out.

Drives the signet (state, subtitles, tasks), records turns in memory, and hands finished sentences
to the speaker. Spoken input arrives through orchestrator/voice.py; typed input through the UI or terminal.
"""
from __future__ import annotations

import asyncio
import logging
import time
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from datetime import datetime
from typing import Any, Protocol

from .. import emotions, logs
from ..phrases import PhraseBook
from ..actions.apps import AppRegistry
from ..brain.events import BrainEvent, RateLimit, TextDelta, TodoUpdate, ToolCall, ToolDone, TurnResult
from ..brain.session import BrainError
from ..memory.store import MemoryStore
from ..speech.chunker import SentenceChunker
from . import fastpath
from .quick import QuickTools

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
    async def emote(self, name: str) -> None: ...
    async def mic(self, muted: bool) -> None: ...


class Speaker(Protocol):
    async def say(self, sentence: str, emotion: str | None = None) -> None: ...   # queue; returns at once
    async def finish(self) -> None: ...                # wait until everything queued is spoken
    async def stop(self) -> None: ...                  # barge-in: drop the queue, cut the audio


class SilentSpeaker:
    """Voice off (no audio libraries or keys): subtitles only. Emotions still reach the figurine."""

    def __init__(self, on_emote: Callable[[str], Any] | None = None):
        self.on_emote = on_emote

    async def say(self, sentence: str, emotion: str | None = None) -> None:
        if emotion and self.on_emote:
            await self.on_emote(emotion)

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
        "weather": "Check the weather",
        "read_clipboard": "Read what you copied",
    }
    return titles.get(short, short.replace("_", " ").capitalize())


TODO_STATUS = {"pending": "pending", "in_progress": "running", "completed": "done"}


def _time_word(unix: int | None) -> str:
    return datetime.fromtimestamp(unix).strftime("%H:%M") if unix else "later"


class Orchestrator:
    def __init__(self, signet: Signet, brain: Brain, registry: AppRegistry, store: MemoryStore,
                 speaker: Speaker | None = None, quick: QuickTools | None = None,
                 phrases: PhraseBook | None = None):
        self.signet = signet
        self.brain = brain
        self.registry = registry
        self.store = store
        self.speaker = speaker or SilentSpeaker(signet.emote)
        self.conversation_id: str | None = None
        self._turn: asyncio.Task | None = None
        self._last_limit: RateLimit | None = None
        self.on_activate: Callable[[], None] | None = None   # set by the voice loop: click on the signet
        self.on_announce: Callable[[str], None] | None = None  # set by the console: show timer rings when typing
        self.quick = quick or QuickTools(announce=self._announce, on_task=self._task, store=store)
        self.phrases = phrases if phrases is not None else PhraseBook.load()
        self._pokes: list[float] = []                 # when she was last clicked, for "that's enough poking"
        self._poke: asyncio.Task | None = None
        self.on_mute: Callable[[bool], None] | None = None        # set by the voice loop (R-16)
        self.on_camera: Callable[[bool], Awaitable[None]] | None = None   # set by the camera watcher (ADR 0025)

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
        elif t == "poke":
            self.poke(msg["area"])
        elif t == "set_mic":
            await self.set_mic(msg["muted"])
        elif t == "set_camera":
            if self.on_camera:
                await self.on_camera(msg["on"])
            else:
                log.info("camera switch pressed, but no camera support is installed")

    async def greet_back(self) -> None:
        """The opt-in camera saw the owner come back. Skipped if she is already busy with them."""
        reply = self.phrases.welcome()
        if reply is None or self.busy or (self._poke and not self._poke.done()):
            return
        await self.say_line(reply.text, reply.emotion)

    async def set_mic(self, muted: bool) -> None:
        """The owner muted or unmuted her. Saved, so a restart (or sign-in autostart) keeps it."""
        self.store.set_switch("mic_muted", muted)
        if self.on_mute:
            self.on_mute(muted)
        await self.signet.mic(muted)

    POKE_WINDOW = 20.0      # seconds
    POKE_TOO_MUCH = 4       # this many pokes inside the window -> she pouts

    def poke(self, area: str, now: float | None = None) -> asyncio.Task | None:
        """The owner clicked part of her figurine. She reacts with a short fixed line, never the brain.

        Ignored while she is busy with a turn or still reacting to the last poke, so clicks never cut her off.
        """
        if self.busy or (self._poke and not self._poke.done()):
            return None
        now = time.monotonic() if now is None else now
        self._pokes = [t for t in self._pokes if now - t < self.POKE_WINDOW] + [now]
        reply = self.phrases.touched(area, too_much=len(self._pokes) >= self.POKE_TOO_MUCH)
        if reply is None:
            return None
        if len(self._pokes) >= self.POKE_TOO_MUCH:
            self._pokes.clear()
        logs.event(log, "poke", area=area)
        self._poke = asyncio.create_task(self.say_line(reply.text, reply.emotion))
        return self._poke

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

    async def say_line(self, text: str, emotion: str | None = None) -> None:
        """Say one fixed line outside a turn (e.g. "I didn't catch that.") and wait for it."""
        await self._speak_all(str(uuid.uuid4()), text, emotion)
        await self.speaker.finish()
        await self.signet.set_state("idle")

    async def _announce(self, text: str, emotion: str) -> None:
        """A timer or alarm rang: wait for any running turn to end, then say it."""
        if self._turn and not self._turn.done():
            await asyncio.wait({self._turn})
        logs.event(log, "announce", chars=len(text))
        if self.on_announce:
            self.on_announce(text)
        await self.say_line(text, emotion)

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

        path = "brain"
        try:
            quick = self.quick.match(text) or self.phrases.match(text)   # instant answers, never the brain
            intent = None if quick else fastpath.match(text, self.registry)
            if quick:
                path, reply = f"quick:{getattr(quick, 'kind', 'phrase')}", quick.text
                await self._speak_all(str(uuid.uuid4()), reply, quick.emotion)
            elif intent:
                path = "fast"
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
        logs.event(log, "turn", path=path, latency_ms=latency, chars=len(reply))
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
        tags = emotions.TagParser()
        mood: str | None = None      # emotion of the sentence being collected
        reply = ""
        running: dict[str, str] = {}   # tool_use_id -> title
        result: TurnResult | None = None
        async for ev in self.brain.ask(text):
            if isinstance(ev, TextDelta):
                for piece in tags.feed(ev.text):
                    if not reply.strip() and piece.text.strip():
                        await self.signet.set_state("speaking")
                    reply += piece.text
                    if chunker.empty or mood is None:
                        mood = piece.emotion
                    for sentence in chunker.feed(piece.text):
                        await self.speaker.say(sentence, mood)
                        mood = piece.emotion
                if reply.strip():
                    await self.signet.subtitle(turn_id, "elysia", emotions.strip(reply), False)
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
        for piece in tags.flush():
            reply += piece.text
            if chunker.empty or mood is None:
                mood = piece.emotion
            for sentence in chunker.feed(piece.text):
                await self.speaker.say(sentence, mood)
                mood = piece.emotion
        for sentence in chunker.flush():
            await self.speaker.say(sentence, mood)
        reply = emotions.strip(reply)
        if result and result.is_error:
            if self._last_limit and self._last_limit.status == "rejected":
                reply = f"I've hit my usage limit. I'll be back around {_time_word(self._last_limit.resets_at)}."
            elif not reply:
                reply = "Something went wrong on my side. Try again in a moment."
            await self._speak_all(turn_id, reply)
        elif reply:
            await self.signet.subtitle(turn_id, "elysia", reply, True)
        return reply.strip()

    async def _speak_all(self, turn_id: str, text: str, emotion: str | None = None) -> None:
        await self.signet.set_state("speaking")
        await self.signet.subtitle(turn_id, "elysia", text, True)
        await self.speaker.say(text, emotion)

    async def _task(self, task_id: str, title: str, status: str) -> None:
        await self.signet.task(task_id, title, status)
        if self.conversation_id:
            self.store.upsert_task(self.conversation_id, task_id, title, status)
