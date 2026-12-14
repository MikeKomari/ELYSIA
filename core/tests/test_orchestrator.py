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

    async def emote(self, name):
        self.log.append(("emote", name))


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
        self.said, self.emotions, self.finished, self.stopped = [], [], 0, 0

    async def say(self, s, emotion=None):
        self.said.append(s)
        self.emotions.append(emotion)

    async def finish(self):
        self.finished += 1

    async def stop(self):
        self.stopped += 1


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
    reply = await Orchestrator(FakeSignet(), FakeBrain(events), registry, store, Speaker()).handle_text("what is the news")
    assert reply.startswith("I've hit my usage limit")


async def test_brain_failure_degrades_gracefully(registry, store):
    sig = FakeSignet()
    reply = await Orchestrator(sig, FakeBrain(error=BrainError("dead")), registry, store, Speaker()).handle_text("what is the news")
    assert "train of thought" in reply and sig.log[-1] == ("state", "idle")


async def test_fast_path_failure_does_not_read_out_errors(registry, store, recorder):
    def boom(target):
        raise OSError("ERROR_FILE_NOT_FOUND 0x2")
    registry._launch = boom
    reply = await Orchestrator(FakeSignet(), FakeBrain(), registry, store, Speaker()).handle_text("open spotify")
    assert reply == "I couldn't open Spotify."


async def test_turn_waits_for_speech_before_idle(registry, store):
    sig, spk = FakeSignet(), Speaker()
    await Orchestrator(sig, FakeBrain([ev.TextDelta("All done here."), ev.TurnResult("", False, "success")]),
                       registry, store, spk).handle_text("what is the news")
    assert spk.finished == 1 and sig.log[-1] == ("state", "idle")


async def test_cancel_stops_speech_and_sets_state(registry, store):
    sig, spk = FakeSignet(), Speaker()
    orch = Orchestrator(sig, FakeBrain(), registry, store, spk)
    await orch.cancel(state="listening")
    assert spk.stopped == 1 and sig.log[-1] == ("state", "listening")


async def test_click_activates_voice(registry, store):
    orch = Orchestrator(FakeSignet(), FakeBrain(), registry, store, Speaker())
    pressed = []
    orch.on_activate = lambda: pressed.append(True)
    await orch.on_ui({"type": "activate"})
    assert pressed == [True]


async def test_emotion_tags_drive_figurine_and_never_reach_subtitles_or_voice(registry, store):
    deltas = ["<hap", "py> Morning, sleepyhead! ", "<wink> Did you dream", " of me? <dance> I did~"]
    brain = FakeBrain([ev.TextDelta(d) for d in deltas] + [ev.TurnResult("", False, "success")])
    sig, spk = FakeSignet(), Speaker()
    reply = await Orchestrator(sig, brain, registry, store, spk).handle_text("say something sweet")
    assert reply == "Morning, sleepyhead! Did you dream of me? I did~"
    assert spk.said == ["Morning, sleepyhead!", "Did you dream of me?", "I did~"]
    assert spk.emotions == ["happy", "wink", "wink"]          # unknown <dance> is ignored
    assert all("<" not in e[2] for e in sig.log if e[0] == "sub")


async def test_silent_speaker_still_sends_emotions(registry, store):
    brain = FakeBrain([ev.TextDelta("<blush> Oh, you flatter me."), ev.TurnResult("", False, "success")])
    sig = FakeSignet()
    await Orchestrator(sig, brain, registry, store).handle_text("rate my outfit")
    assert ("emote", "blush") in sig.log
