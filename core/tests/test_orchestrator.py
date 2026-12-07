from elysia.brain import events as ev
from elysia.brain.session import BrainError
from elysia.orchestrator.core import Orchestrator


class FakeSignet:
    def __init__(self):
        self.log = []

    async def set_state(self, s, reason=None):
        self.log.append(("state", s))

    async def set_mode(self, m):
        self.log.append(("mode", m))

    async def subtitle(self, turn_id, who, text, final):
        self.log.append(("sub", who, text, final))

    async def task(self, task_id, title, status):
        self.log.append(("task", title, status))

    def clear_tasks(self):
        pass


class FakeBrain:
    session_id = None

    def __init__(self, events=None, error=None):
        self.events, self.error, self.asked = events or [], error, []

    async def ask(self, text):
        self.asked.append(text)
        if self.error:
            raise self.error
        for e in self.events:
            yield e


class Speaker:
    def __init__(self):
        self.said = []

    async def say(self, s):
        self.said.append(s)


async def test_fast_path_skips_brain(registry, store, recorder):
    sig, brain, spk = FakeSignet(), FakeBrain(), Speaker()
    reply = await Orchestrator(sig, brain, registry, store, spk).handle_text("Elysia, open Spotify")
    assert reply == "Spotify is opening." and brain.asked == [] and recorder.launched == ["spotify:"]
    assert ("task", "Open Spotify", "done") in sig.log and sig.log[-1] == ("state", "idle")


async def test_brain_turn_drives_tasks_subtitles_and_speech(registry, store):
    events = [
        ev.ToolCall("t1", "mcp__elysia__open_app", {"name": "Spotify"}),
        ev.ToolDone("t1", False),
        ev.ToolCall("t2", "WebSearch", {"query": "tech news today"}),
        ev.TextDelta("Spotify is open. Three stories "), ev.TextDelta("today. Want details?"),
        ev.TurnResult("…", False, "success"),
    ]
    sig, spk = FakeSignet(), Speaker()
    reply = await Orchestrator(sig, FakeBrain(events), registry, store, spk).handle_text("open spotify and get news")
    assert reply == "Spotify is open. Three stories today. Want details?"
    assert spk.said == ["Spotify is open.", "Three stories today.", "Want details?"]
    assert ("task", "Open Spotify", "done") in sig.log
    assert ("task", "Search: tech news today", "done") in sig.log   # closed at end of turn
    assert ("sub", "elysia", reply, True) in sig.log
    rows = store.db.execute("SELECT role, latency_ms FROM turn ORDER BY created_at").fetchall()
    assert [r["role"] for r in rows] == ["user", "elysia"] and rows[1]["latency_ms"] is not None


async def test_usage_limit_is_explained(registry, store):
    events = [ev.RateLimit("rejected", 1.0, 1796828400), ev.TurnResult("", True, "error_during_execution")]
    reply = await Orchestrator(FakeSignet(), FakeBrain(events), registry, store, Speaker()).handle_text("hi")
    assert reply.startswith("I've hit my usage limit")


async def test_brain_failure_degrades_gracefully(registry, store):
    sig = FakeSignet()
    reply = await Orchestrator(sig, FakeBrain(error=BrainError("dead")), registry, store, Speaker()).handle_text("hi")
    assert "train of thought" in reply and sig.log[-1] == ("state", "idle")


async def test_fast_path_failure_does_not_read_out_errors(registry, store, recorder):
    def boom(target):
        raise OSError("ERROR_FILE_NOT_FOUND 0x2")
    registry._launch = boom
    reply = await Orchestrator(FakeSignet(), FakeBrain(), registry, store, Speaker()).handle_text("open spotify")
    assert reply == "I couldn't open Spotify."
