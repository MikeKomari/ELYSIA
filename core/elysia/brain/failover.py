"""Claude first, backup when Claude can't answer (ADR 0012).

Switches to the backup when the primary fails BEFORE saying anything: Claude Code missing or signed
out, usage limit reached, crashed or hung. ELYSIA says "Switching to my backup." and the same request
goes to the backup, seeded with the recent conversation. The primary is retried after a cooldown
(or when its usage window resets). If the primary fails after it started talking, nothing is retried:
the owner has already heard part of an answer.
"""
from __future__ import annotations

import logging
import time
from collections.abc import AsyncIterator, Callable

from .api_brain import ApiBrain
from .events import BrainEvent, RateLimit, TextDelta, TurnResult
from .session import BrainError

log = logging.getLogger(__name__)
SWITCH_LINE = "Switching to my backup. "


class FailoverBrain:
    def __init__(self, primary, backup: ApiBrain, recent_turns: Callable[[], list[tuple[str, str]]],
                 cooldown_seconds: float = 600, clock: Callable[[], float] = time.time):
        self.primary = primary
        self.backup = backup
        self.recent_turns = recent_turns
        self.cooldown = cooldown_seconds
        self.clock = clock
        self.primary_down_until = 0.0
        self.active = "primary"

    @property
    def session_id(self) -> str | None:
        return self.primary.session_id

    def _mark_down(self, until: float | None, why: str) -> None:
        self.primary_down_until = until or (self.clock() + self.cooldown)
        log.warning("primary brain unavailable (%s); using backup until %s", why,
                    time.strftime("%H:%M", time.localtime(self.primary_down_until)))

    async def ask(self, text: str) -> AsyncIterator[BrainEvent]:
        use_backup = self.clock() < self.primary_down_until and self.backup.configured
        if not use_backup:
            if self.active == "backup":
                log.info("retrying primary brain")
            self.active = "primary"
            said_something, limit, failed = False, None, None
            try:
                async for ev in self.primary.ask(text):
                    if isinstance(ev, RateLimit) and ev.status == "rejected" and self.backup.configured:
                        limit = ev   # held back: if we switch, the owner shouldn't hear "usage limit"
                        continue
                    if isinstance(ev, TurnResult) and ev.is_error and not said_something and self.backup.configured:
                        failed = "usage limit" if limit else f"error result ({ev.subtype})"
                        break
                    if limit is not None:   # not switching after all: pass the held event on
                        yield limit
                        limit = None
                    said_something = said_something or isinstance(ev, TextDelta)
                    yield ev
            except BrainError as exc:
                if said_something or not self.backup.configured:
                    raise
                failed = str(exc)
            if failed is None:
                return
            self._mark_down(limit.resets_at if limit and limit.resets_at else None, failed)
            yield TextDelta(SWITCH_LINE)
        if self.active != "backup":
            turns = self.recent_turns()
            if turns and turns[-1] == ("user", text):   # the current request is sent by ask() itself
                turns = turns[:-1]
            self.backup.seed(turns)
            self.active = "backup"
        async for ev in self.backup.ask(text):
            yield ev

    async def stop(self) -> None:
        await self.primary.stop()
