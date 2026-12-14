import asyncio
from datetime import datetime, timedelta

import pytest

from elysia.actions.apps import ActionResult
from elysia.actions.system import Battery, Memory
from elysia.orchestrator.core import Orchestrator
from elysia.orchestrator.quick import QuickTools

from .test_orchestrator import FakeBrain, FakeSignet, Speaker

NOW = datetime(2026, 12, 14, 9, 5)   # a Monday


class Clock:
    def __init__(self, t=NOW):
        self.t = t
        self.slept: list[float] = []

    def now(self):
        return self.t

    async def sleep(self, s):
        self.slept.append(s)
        self.t += timedelta(seconds=s)


class Media:
    def __init__(self, ok=True):
        self.ok, self.calls = ok, []

    def __call__(self, action, steps=1):
        self.calls.append((action, steps))
        return ActionResult(self.ok, "")


def make(clock=None, media=None, battery=None, memory=None, lock=lambda: True):
    said, tasks = [], []
    clock = clock or Clock()

    async def announce(text, emotion):
        said.append((text, emotion))

    async def on_task(tid, title, status):
        tasks.append((title, status))

    q = QuickTools(announce, on_task, now=clock.now, sleep=clock.sleep, media=media or Media(),
                   battery=battery or (lambda: None), memory=memory or (lambda: None), lock=lock)
    return q, said, tasks, clock


@pytest.mark.parametrize("text", ["What time is it?", "hey Elysia, what's the time please", "time"])
def test_time(text):
    q, *_ = make()
    r = q.match(text)
    assert r and r.kind == "time" and r.text == "It's 9:05 AM."


def test_date_and_day():
    q, *_ = make()
    assert q.match("what's the date today").text == "It's Monday, December 14."
    assert q.match("What day is it?").text.startswith("It's Monday")


@pytest.mark.parametrize("text", ["what time does the shop close?", "open spotify", "tell me a joke",
                                  "set a timer for my presentation", "what's the time difference with Tokyo"])
def test_real_questions_go_to_the_brain(text):
    q, *_ = make()
    assert q.match(text) is None


async def test_timer_rings_and_updates_task_list():
    q, said, tasks, clock = make()
    r = q.match("set a timer for 10 minutes")
    assert r.text == "Okay! 10 minutes, starting now."
    await asyncio.gather(*(t.task for t in q.timers.values()))
    assert clock.slept == [600]
    assert said == [("Ding! Your 10 minutes timer is done~", "excited")]
    assert tasks == [("Timer · 10 minutes", "running"), ("Timer · 10 minutes", "done")]
    assert q.timers == {}


async def test_reminder_with_words():
    q, said, _, _ = make()
    assert q.match("remind me in half an hour to stretch").text == "Okay! I'll remind you in 30 minutes."
    await asyncio.gather(*(t.task for t in q.timers.values()))
    assert said[0][0] == "Hey~ it's time to stretch!"


async def test_timer_left_and_cancel():
    q, said, tasks, clock = make()
    q.sleep = lambda s: asyncio.sleep(3600)      # stays pending until cancelled
    q.match("five minute timer")
    await asyncio.sleep(0)
    assert q.match("how long is left").text == "5 minutes left on timer."
    assert q.match("cancel my timer").text == "Cancelled."
    await asyncio.sleep(0)
    assert said == [] and ("Timer · 5 minutes", "blocked") in tasks
    assert q.match("cancel the timers").text == "You don't have any timers right now."


def test_timer_limits():
    q, *_ = make()
    assert q.match("set a timer for 30 hours").kind == "timer"
    assert q.timers == {}


@pytest.mark.parametrize("text,due", [
    ("wake me up at 7 am", datetime(2026, 12, 15, 7, 0)),         # already past today -> tomorrow
    ("set an alarm for 6:30 pm", datetime(2026, 12, 14, 18, 30)),
    ("alarm at 8", datetime(2026, 12, 14, 20, 0)),                 # 8 am has passed, so the next 8 is the evening
    ("set alarm for 21:15", datetime(2026, 12, 14, 21, 15)),
])
async def test_alarm_picks_next_occurrence(text, due):
    q, *_ = make()
    r = q.match(text)
    assert r.kind == "alarm"
    (timer,) = q.timers.values()
    assert timer.due == due
    timer.task.cancel()


def test_bad_alarm_time():
    q, *_ = make()
    assert q.match("set an alarm for 13 pm").emotion == "curious"


def test_media_and_volume():
    media = Media()
    q, *_ = make(media=media)
    assert q.match("volume up").text == "Louder~"
    q.match("turn it down by 5")
    q.match("pause the music")
    q.match("next song")
    q.match("mute")
    assert media.calls == [("volume_up", 2), ("volume_down", 5), ("play_pause", 1), ("next", 1), ("mute", 1)]


def test_media_off_windows():
    q, *_ = make(media=Media(ok=False))
    assert q.match("skip").text == "I can only do that on Windows."


def test_battery_and_memory():
    q, *_ = make(battery=lambda: Battery(15, False), memory=lambda: Memory(90, 14.4, 16.0))
    assert q.match("how's my battery").emotion == "worried"
    assert q.match("ram usage").text == "You're using 90% of your memory: 14.4 of 16.0 gigabytes."
    q, *_ = make()
    assert q.match("battery level").kind == "battery"
    assert q.match("memory usage").text == "I can only check memory on Windows."


def test_lock():
    q, *_ = make(lock=lambda: False)
    assert q.match("lock my screen").emotion == "sorry"


async def test_orchestrator_answers_without_brain(registry, store):
    sig, brain, spk = FakeSignet(), FakeBrain(), Speaker()
    clock = Clock()
    orch = Orchestrator(sig, brain, registry, store, spk)
    orch.quick.now = clock.now
    reply = await orch.handle_text("What time is it?")
    assert reply == "It's 9:05 AM." and brain.asked == [] and spk.said == [reply]
    assert sig.log[-1] == ("state", "idle")


async def test_orchestrator_rings_timer_after_turn(registry, store):
    sig, brain, spk = FakeSignet(), FakeBrain(), Speaker()
    orch = Orchestrator(sig, brain, registry, store, spk)
    clock = Clock()
    orch.quick.now, orch.quick.sleep = clock.now, clock.sleep
    await orch.handle_text("timer for 30 seconds")
    await asyncio.gather(*(t.task for t in list(orch.quick.timers.values())), return_exceptions=True)
    await asyncio.sleep(0)
    assert spk.said[-1] == "Ding! Your 30 seconds timer is done~"
    assert ("task", "Timer · 30 seconds", "done") in sig.log


# ---- timers survive a restart ----
async def test_timer_is_saved_and_rearmed_after_restart(store):
    clock = Clock()
    q, said, _, _ = make(clock=clock)
    q.store = store
    q.sleep = lambda s: asyncio.sleep(3600)       # "ELYSIA stops" before it rings
    q.match("set a timer for 10 minutes")
    await asyncio.sleep(0)
    assert len(store.timers()) == 1
    for t in q.timers.values():
        t.task.cancel()
    # restart, 2 minutes later: re-armed for the 8 minutes left
    clock2 = Clock(NOW + timedelta(minutes=2))
    q2, said2, _, _ = make(clock=clock2)
    q2.store = store
    assert await q2.restore() == 1
    await asyncio.gather(*(t.task for t in q2.timers.values()))
    assert clock2.slept == [480] and said2[-1][0] == "Ding! Your 10 minutes timer is done~"
    assert store.timers() == []


async def test_timer_missed_while_off_is_announced_once(store):
    q, _, _, _ = make()
    q.store = store
    store.add_timer("t1", "Alarm · 7:00 AM", (NOW - timedelta(hours=1)).timestamp(), "Rise and shine!")
    store.add_timer("t2", "Timer · 5 minutes", (NOW - timedelta(days=2)).timestamp(), "Ding!")   # too old
    q2, said, _, _ = make()
    q2.store = store
    await q2.restore()
    assert said == [("While I was away, 7:00 AM came due. Sorry I missed it~", "sorry")]
    assert store.timers() == [] and q2.timers == {}


async def test_cancel_removes_saved_timer(store):
    q, _, _, _ = make()
    q.store = store
    q.sleep = lambda s: asyncio.sleep(3600)
    q.match("five minute timer")
    q.match("cancel my timer")
    await asyncio.sleep(0)
    assert store.timers() == []
