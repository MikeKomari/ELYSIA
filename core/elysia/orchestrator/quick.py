"""Quick tools: time, date, timers, alarms, volume and media, battery, memory, screen lock. Never the LLM.

Only whole, short sentences match (with an optional "hey Elysia", "please", "can you"), so a real question
that happens to mention the time ("what time does the shop close?") still goes to the brain.
Timers and alarms are saved in the memory database, so they survive a restart: one that came due while ELYSIA
was off is announced at the next start (up to 12 hours late; older ones are dropped quietly).
"""
from __future__ import annotations

import asyncio
import logging
import re
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from .. import logs
from ..actions import system
from ..actions.media import media_control

log = logging.getLogger(__name__)

Announce = Callable[[str, str], Awaitable[None]]          # (text, emotion) -> spoken when a timer rings
TaskUpdate = Callable[[str, str, str], Awaitable[None]]   # (task_id, title, status) -> task list


@dataclass(frozen=True)
class QuickReply:
    text: str
    emotion: str = "smile"
    kind: str = ""          # which tool answered, for logs and tests


@dataclass
class Timer:
    id: str
    title: str
    due: datetime
    ring_text: str
    task: asyncio.Task | None = field(default=None, repr=False)


_PREFIX = re.compile(r"^(?:(?:hey|hi|ok|okay)\s+)?(?:elysia|ely)?[\s,]*(?:please\s+|can you\s+|could you\s+|"
                     r"would you\s+|tell me\s+|do you know\s+)*", re.IGNORECASE)
_SUFFIX = re.compile(r"(?:[\s,]+(?:please|elysia|ely|now|right now))*[\s.!?~]*$", re.IGNORECASE)

_NUM_WORDS = {"a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7,
              "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12, "fifteen": 15, "twenty": 20,
              "twenty five": 25, "thirty": 30, "forty": 40, "forty five": 45, "fifty": 50, "sixty": 60,
              "ninety": 90, "a couple of": 2, "a few": 3}
_UNIT = {"s": 1, "sec": 1, "second": 1, "m": 60, "min": 60, "minute": 60, "h": 3600, "hr": 3600, "hour": 3600}
_NUM_ALT = r"\d+(?:\.\d+)?|half an?|" + "|".join(sorted(map(re.escape, _NUM_WORDS), key=len, reverse=True))


def _n(i: int) -> str:
    return rf"(?P<n{i}>{_NUM_ALT})"


def _u(i: int) -> str:
    return rf"(?P<unit{i}>seconds?|secs?|minutes?|mins?|hours?|hrs?)"


_TIME = re.compile(r"^(?:what(?:'s| is) the time|what time is it|what time it is|the time|time)$")
_DATE = re.compile(r"^(?:what(?:'s| is) (?:the |today's )?date(?: today)?|what date is it(?: today)?|today's date|"
                   r"the date|date)$")
_DAY = re.compile(r"^(?:what day is (?:it|today)(?: today)?|what(?:'s| is) (?:the )?day(?: today)?|"
                  r"which day is it(?: today)?)$")
_TIMER = re.compile(rf"^(?:(?:set|start) (?:a |an |the )?timer (?:for )?{_n(1)} {_u(1)}|"
                    rf"(?:set |start )?(?:a |an )?{_n(2)} {_u(2)} timer|"
                    rf"timer (?:for )?{_n(3)} {_u(3)}|"
                    rf"remind me in {_n(4)} {_u(4)}(?: to (?P<what>.+))?)$")
_TIMER_CANCEL = re.compile(r"^(?:cancel|stop|clear|delete) (?:the |my |all )?(?:my )?(?:timers?|alarms?|reminders?)$")
_TIMER_LEFT = re.compile(r"^(?:how (?:much time|long) is left(?: on (?:the|my) timer)?|how long left|"
                         r"timer status|check (?:the |my )?timers?)$")
_ALARM = re.compile(r"^(?:set (?:an |the |my )?alarm (?:for |at )?|wake me(?: up)? at |alarm (?:for |at )?)"
                    r"(?P<h>\d{1,2})(?:[:.](?P<m>\d{2}))?\s*(?P<ampm>a\.?\s?m\.?|p\.?\s?m\.?)?(?: tomorrow)?$")
_VOL_UP = re.compile(r"^(?:volume up|turn (?:it|the volume|the sound) up|louder|increase (?:the )?volume)"
                     r"(?: by (?P<n>\d+))?$")
_VOL_DOWN = re.compile(r"^(?:volume down|turn (?:it|the volume|the sound) down|quieter|softer|"
                       r"lower (?:the )?volume|decrease (?:the )?volume)(?: by (?P<n>\d+))?$")
_MUTE = re.compile(r"^(?:mute|unmute)(?: (?:the )?(?:sound|volume|audio))?$")
_PAUSE = re.compile(r"^(?:pause|pause (?:the )?(?:music|song|video|track)|stop the (?:music|song))$")
_PLAY = re.compile(r"^(?:play|resume|continue|play (?:the )?music|resume (?:the )?(?:music|song|video))$")
_NEXT = re.compile(r"^(?:next|next (?:song|track)|skip(?: this)?(?: (?:song|track))?|play the next (?:song|track))$")
_PREV = re.compile(r"^(?:previous|previous (?:song|track)|last (?:song|track)|go back a (?:song|track)|"
                   r"play the previous (?:song|track))$")
_BATTERY = re.compile(r"^(?:how(?:'s| is) (?:my |the )?battery(?: doing| level)?|battery(?: level| status)?|"
                      r"how much battery (?:do i have|is left|have i got)(?: left)?|"
                      r"what(?:'s| is) (?:my |the )?battery(?: level)?)$")
_MEMORY = re.compile(r"^(?:how much (?:memory|ram) (?:am i|is) (?:using|used|being used)|(?:memory|ram) usage|"
                     r"how(?:'s| is) (?:my |the )?(?:memory|ram)(?: doing)?|how much (?:memory|ram) (?:is )?free)$")
_LOCK = re.compile(r"^lock (?:my |the )?(?:screen|pc|computer|laptop)$")


def _normalise(text: str) -> str:
    t = " ".join(text.lower().replace("’", "'").split())
    t = _PREFIX.sub("", t, count=1)
    t = _SUFFIX.sub("", t, count=1)
    return t.strip(" ,")


def _number(word: str) -> float | None:
    word = word.strip()
    if word.startswith("half"):
        return 0.5
    if word in _NUM_WORDS:
        return float(_NUM_WORDS[word])
    try:
        return float(word)
    except ValueError:
        return None


def _seconds(n: float, unit: str) -> int:
    key = unit.rstrip("s") or unit
    return int(round(n * _UNIT.get(key, _UNIT.get(unit[0], 60))))


def duration_words(seconds: int) -> str:
    if seconds % 3600 == 0 and seconds >= 3600:
        h = seconds // 3600
        return f"{h} hour{'s' if h != 1 else ''}"
    if seconds % 60 == 0:
        m = seconds // 60
        return f"{m} minute{'s' if m != 1 else ''}"
    if seconds > 60:
        m, s = divmod(seconds, 60)
        return f"{m} minute{'s' if m != 1 else ''} and {s} second{'s' if s != 1 else ''}"
    return f"{seconds} second{'s' if seconds != 1 else ''}"


def clock_words(t: datetime) -> str:
    return t.strftime("%I:%M %p").lstrip("0")


class QuickTools:
    MAX_TIMER_S = 24 * 3600

    def __init__(self, announce: Announce, on_task: TaskUpdate | None = None,
                 now: Callable[[], datetime] = datetime.now, sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
                 media=media_control, battery=system.battery, memory=system.memory, lock=system.lock_screen,
                 store=None):
        self.announce, self.on_task, self.now, self.sleep = announce, on_task, now, sleep
        self.store = store              # MemoryStore (or None: timers in memory only)
        self.media, self.battery, self.memory, self.lock = media, battery, memory, lock
        self.timers: dict[str, Timer] = {}

    # ---- matching: returns a reply, or None to let the brain answer ----
    def match(self, text: str) -> QuickReply | None:
        t = _normalise(text)
        if not t or len(t) > 80:
            return None
        now = self.now()
        if _TIME.match(t):
            return QuickReply(f"It's {clock_words(now)}.", "smile", "time")
        if _DATE.match(t):
            return QuickReply(f"It's {now.strftime('%A, %B')} {now.day}.", "smile", "date")
        if _DAY.match(t):
            return QuickReply(f"It's {now.strftime('%A')}~", "happy", "day")
        if m := self._timer_match(t):
            return m
        if _TIMER_CANCEL.match(t):
            return self._cancel_all()
        if _TIMER_LEFT.match(t):
            return self._time_left()
        if m := _ALARM.match(t):
            return self._alarm(m)
        if m := _VOL_UP.match(t):
            return self._media("volume_up", int(m.group("n") or 2), "Louder~", "volume")
        if m := _VOL_DOWN.match(t):
            return self._media("volume_down", int(m.group("n") or 2), "A little softer.", "volume")
        if _MUTE.match(t):
            return self._media("mute", 1, "Done.", "volume")
        if _PAUSE.match(t):
            return self._media("play_pause", 1, "Paused.", "media")
        if _PLAY.match(t):
            return self._media("play_pause", 1, "Playing~", "media")
        if _NEXT.match(t):
            return self._media("next", 1, "Next one~", "media")
        if _PREV.match(t):
            return self._media("previous", 1, "Going back one.", "media")
        if _BATTERY.match(t):
            return self._battery()
        if _MEMORY.match(t):
            return self._memory()
        if _LOCK.match(t):
            ok = self.lock()
            return QuickReply("Locking up. See you soon~" if ok else "I can only lock the screen on Windows.",
                              "wave" if ok else "sorry", "lock")
        return None

    # ---- timers and alarms ----
    def _timer_match(self, t: str) -> QuickReply | None:
        m = _TIMER.match(t)
        if not m:
            return None
        groups = {k: v for k, v in m.groupdict().items() if v}
        n = _number(next(v for k, v in groups.items() if k.startswith("n")))
        unit = next(v for k, v in groups.items() if k.startswith("unit"))
        if n is None:
            return None
        secs = _seconds(n, unit)
        if not 1 <= secs <= self.MAX_TIMER_S:
            return QuickReply("I can set timers from one second up to a day.", "sorry", "timer")
        what = groups.get("what")
        words = duration_words(secs)
        ring = f"Hey~ it's time to {what}!" if what else f"Ding! Your {words} timer is done~"
        title = f"Remind: {what}"[:80] if what else f"Timer · {words}"
        self._schedule(title, self.now() + timedelta(seconds=secs), ring)
        reply = f"Okay! I'll remind you in {words}." if what else f"Okay! {words[0].upper()}{words[1:]}, starting now."
        return QuickReply(reply, "wink", "timer")

    def _alarm(self, m: re.Match) -> QuickReply:
        h, mins, ampm = int(m.group("h")), int(m.group("m") or 0), (m.group("ampm") or "").replace(".", "").replace(" ", "")
        if mins > 59 or h > 23 or (ampm and not 1 <= h <= 12):
            return QuickReply("That time doesn't look right. Try something like 'wake me at 7 am'.", "curious", "alarm")
        now = self.now()
        candidates = []
        if ampm:
            candidates.append((h % 12) + (12 if ampm.startswith("p") else 0))
        elif h > 12 or h == 0:
            candidates.append(h)
        else:
            candidates += [h % 12, h % 12 + 12]           # "7" = the next 7:00, morning or evening
        dues = []
        for hour in candidates:
            due = now.replace(hour=hour, minute=mins, second=0, microsecond=0)
            if due <= now:
                due += timedelta(days=1)
            dues.append(due)
        due = min(dues)
        when = clock_words(due)
        ring = f"Good morning~ It's {when}. Rise and shine!" if due.hour < 11 else f"It's {when}, your alarm~"
        self._schedule(f"Alarm · {when}", due, ring)
        day = "tomorrow " if due.date() != now.date() else ""
        return QuickReply(f"Alarm set for {day}{when}.", "wink", "alarm")

    def _schedule(self, title: str, due: datetime, ring_text: str, timer_id: str | None = None,
                  save: bool = True) -> None:
        timer = Timer(timer_id or str(uuid.uuid4()), title, due, ring_text)
        self.timers[timer.id] = timer
        if save and self.store:
            self._persist(lambda: self.store.add_timer(timer.id, title, due.timestamp(), ring_text))
        timer.task = asyncio.ensure_future(self._run(timer))
        logs.event(log, "timer_set", title=title, seconds=int((due - self.now()).total_seconds()))

    def _persist(self, op) -> None:
        try:
            op()
        except Exception as exc:     # a full or locked database must not cost the timer itself
            log.warning("could not save timer change: %s", exc)

    MISSED_LIMIT = timedelta(hours=12)

    async def restore(self) -> int:
        """Re-arm saved timers after a restart; announce the ones that came due while ELYSIA was off."""
        if not self.store:
            return 0
        try:
            saved = self.store.timers()
        except Exception as exc:
            log.warning("could not read saved timers: %s", exc)
            return 0
        now = self.now()
        missed = []
        for row in saved:
            due = datetime.fromtimestamp(row["due_ts"])
            if due > now:
                self._schedule(row["title"], due, row["ring_text"], row["id"], save=False)
                continue
            self._persist(lambda r=row: self.store.remove_timer(r["id"]))
            if now - due <= self.MISSED_LIMIT:
                missed.append(row["title"].split(" · ")[-1] if " · " in row["title"] else row["title"])
        if missed:
            what = missed[0] if len(missed) == 1 else f"{len(missed)} timers"
            await self.announce(f"While I was away, {what} came due. Sorry I missed it~", "sorry")
        logs.event(log, "timers_restored", rearmed=len(saved) - len(missed), missed=len(missed))
        return len(saved)

    async def _run(self, timer: Timer) -> None:
        try:
            if self.on_task:
                await self.on_task(timer.id, timer.title, "running")
            await self.sleep(max(0.0, (timer.due - self.now()).total_seconds()))
            self.timers.pop(timer.id, None)
            if self.store:
                self._persist(lambda: self.store.remove_timer(timer.id))
            if self.on_task:
                await self.on_task(timer.id, timer.title, "done")
            await self.announce(timer.ring_text, "excited")
        except asyncio.CancelledError:
            if self.on_task:
                await self.on_task(timer.id, timer.title, "blocked")
            raise
        except Exception:
            log.exception("timer %s failed", timer.title)

    def _cancel_all(self) -> QuickReply:
        if not self.timers:
            return QuickReply("You don't have any timers right now.", "smile", "timer")
        n = len(self.timers)
        for timer in list(self.timers.values()):
            if timer.task:
                timer.task.cancel()
            if self.store:
                self._persist(lambda t=timer: self.store.remove_timer(t.id))
        self.timers.clear()
        return QuickReply("Cancelled." if n == 1 else f"All {n} cancelled.", "smile", "timer")

    def _time_left(self) -> QuickReply:
        if not self.timers:
            return QuickReply("No timers running~", "smile", "timer")
        nxt = min(self.timers.values(), key=lambda x: x.due)
        left = max(1, int((nxt.due - self.now()).total_seconds()))
        return QuickReply(f"{duration_words(left if left < 120 else left // 60 * 60)} left on {nxt.title.split(' · ')[0].lower()}.",
                          "smile", "timer")

    # ---- volume, media, system ----
    def _media(self, action: str, steps: int, ok_text: str, kind: str) -> QuickReply:
        result = self.media(action, steps)
        return QuickReply(ok_text if result.ok else "I can only do that on Windows.", "smile" if result.ok else "sorry",
                          kind)

    def _battery(self) -> QuickReply:
        b = self.battery()
        if b is None:
            return QuickReply("I can't find a battery. You must be plugged in for good~", "curious", "battery")
        if b.plugged_in:
            return QuickReply(f"{b.percent}% and charging.", "happy", "battery")
        if b.percent <= 20:
            return QuickReply(f"Only {b.percent}% left. Maybe plug in soon?", "worried", "battery")
        return QuickReply(f"{b.percent}% left.", "smile", "battery")

    def _memory(self) -> QuickReply:
        m = self.memory()
        if m is None:
            return QuickReply("I can only check memory on Windows.", "sorry", "memory")
        return QuickReply(f"You're using {m.used_percent}% of your memory: {m.used_gb} of {m.total_gb} gigabytes.",
                          "thinking" if m.used_percent >= 85 else "smile", "memory")
