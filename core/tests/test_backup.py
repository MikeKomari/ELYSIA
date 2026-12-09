import json

import httpx
import pytest

from elysia import secrets
from elysia.actions.toolbox import ToolBox
from elysia.actions import websearch
from elysia.actions.websearch import web_search
from elysia.brain import events as ev
from elysia.brain.api_brain import ApiBrain
from elysia.brain.failover import SWITCH_LINE, FailoverBrain
from elysia.brain.session import BrainError, ClaudeSession


def sse(*chunks):
    body = "".join(f"data: {json.dumps({'choices': [{'delta': c}]})}\n\n" for c in chunks) + "data: [DONE]\n\n"
    return httpx.Response(200, text=body, headers={"content-type": "text/event-stream"})


def tool_delta(idx, cid, name, args):
    return {"tool_calls": [{"index": idx, "id": cid, "function": {"name": name, "arguments": args}}]}


def brain_with(responses, registry, store, seen=None, key="k"):
    queue = list(responses)

    def handler(request):
        if seen is not None:
            seen.append(json.loads(request.content))
        return queue.pop(0)

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    return ApiBrain("https://example.test/v1", "m", key, ToolBox(registry, store, web_search=True), "persona",
                    client=client)


async def collect(brain, text):
    return [e async for e in brain.ask(text)]


async def test_tool_loop_runs_tools_then_answers(registry, store, recorder):
    seen = []
    brain = brain_with([
        sse(tool_delta(0, "c1", "open_app", '{"na'), tool_delta(0, "", "", 'me":"Spotify"}')),
        sse({"content": "Spotify is "}, {"content": "open."}),
    ], registry, store, seen)
    out = await collect(brain, "open spotify")
    kinds = [type(e).__name__ for e in out]
    assert kinds == ["ToolCall", "ToolDone", "TextDelta", "TextDelta", "TurnResult"]
    assert out[0].input == {"name": "Spotify"} and out[1].is_error is False
    assert recorder.launched == ["spotify:"]
    assert out[-1].text == "Spotify is open."
    # second request carried the tool result back to the model
    assert seen[1]["messages"][-1]["role"] == "tool" and json.loads(seen[1]["messages"][-1]["content"])["ok"]
    assert {t["function"]["name"] for t in seen[0]["tools"]} >= {"open_app", "web_search", "remember"}


async def test_model_cannot_call_tools_outside_the_allowlist(registry, store):
    brain = brain_with([sse(tool_delta(0, "c1", "delete_files", '{"path":"C:/"}')), sse({"content": "I can't."})],
                       registry, store)
    out = await collect(brain, "delete my files")
    done = [e for e in out if isinstance(e, ev.ToolDone)]
    assert done and done[0].is_error


async def test_rejected_key_and_missing_key_raise(registry, store):
    with pytest.raises(BrainError):
        await collect(brain_with([httpx.Response(401)], registry, store), "hi")
    with pytest.raises(BrainError):
        await collect(brain_with([], registry, store, key=None), "hi")


async def test_toolbox_refuses_bad_arguments(registry, store):
    box = ToolBox(registry, store)
    assert not (await box.call("open_app", "{not json"))["ok"]
    assert not (await box.call("open_app", {"name": "Spotify", "force": True}))["ok"]
    assert not (await box.call("web_search", {"query": "x"}))["ok"]          # disabled for Claude's toolbox
    assert (await box.call("remember", {"kind": "fact", "content": "Has a cat"}))["ok"]


async def test_web_search_maps_results_and_never_raises():
    calls = []

    def fake(query, count):
        calls.append((query, count))
        return [{"title": "T", "href": "https://x", "body": "D"}]

    assert await web_search("  latest   news ", search=fake) == {
        "ok": True, "results": [{"title": "T", "url": "https://x", "snippet": "D"}]}
    assert calls == [("latest news", 5)]
    assert not (await web_search("   ", search=fake))["ok"]

    class RatelimitException(Exception):
        pass

    def limited(q, c):
        raise RatelimitException("202")

    def broken(q, c):
        raise OSError("network down")

    assert "busy" in (await web_search("news", search=limited))["message"]
    assert "unavailable" in (await web_search("news", search=broken))["message"]
    assert (await web_search("news", search=lambda q, c: []))["results"] == []


def test_web_search_uses_duckduckgo_backend_only(monkeypatch):
    import ddgs
    seen = {}

    class FakeDDGS:
        def __init__(self, **kw):
            pass

        def text(self, query, **kw):
            seen.update(kw)
            return []

    monkeypatch.setattr(ddgs, "DDGS", FakeDDGS)
    websearch._ddg_text("q", 3)
    assert seen["backend"] == "duckduckgo" and seen["max_results"] == 3


def test_secret_env_override_and_check_never_prints_value(monkeypatch, capsys):
    monkeypatch.setenv("ELYSIA_NOUS_API_KEY", "super-secret")
    assert secrets.get_secret("nous_api_key") == "super-secret"
    assert secrets.main(["check", "nous_api_key"]) == 0
    assert "super-secret" not in capsys.readouterr().out


async def test_missing_claude_binary_is_a_brain_error(tmp_path):
    s = ClaudeSession(["definitely-not-claude-xyz"], "haiku", tmp_path / "m.json", "p", tmp_path)
    with pytest.raises(BrainError):
        [e async for e in s.ask("hi")]


# ---- failover ----
class Primary:
    session_id = None

    def __init__(self, script):
        self.script, self.calls = script, 0

    async def ask(self, text):
        self.calls += 1
        for item in self.script:
            if isinstance(item, Exception):
                raise item
            yield item

    async def stop(self):
        pass


class Backup:
    configured = True

    def __init__(self):
        self.seeded, self.asked = None, []

    def seed(self, turns):
        self.seeded = turns

    async def ask(self, text):
        self.asked.append(text)
        yield ev.TextDelta("backup answer")
        yield ev.TurnResult("backup answer", False, "success")


async def run(brain, text="hi"):
    return [e async for e in brain.ask(text)]


async def test_switches_when_claude_fails_before_speaking_and_cools_down():
    now = [1000.0]
    primary, backup = Primary([BrainError("signed out")]), Backup()
    fb = FailoverBrain(primary, backup, lambda: [("user", "earlier"), ("elysia", "reply"), ("user", "hi")],
                       cooldown_seconds=60, clock=lambda: now[0])
    out = await run(fb)
    assert out[0] == ev.TextDelta(SWITCH_LINE) and out[-1].text == "backup answer"
    assert backup.seeded == [("user", "earlier"), ("elysia", "reply")]     # current request not duplicated
    await run(fb)
    assert primary.calls == 1                                              # still cooling down
    now[0] += 61
    await run(fb)
    assert primary.calls == 2                                              # retried after cooldown


async def test_usage_limit_switches_until_window_resets():
    now = [1000.0]
    primary = Primary([ev.RateLimit("rejected", 1.0, 5000), ev.TurnResult("", True, "error_during_execution")])
    fb = FailoverBrain(primary, Backup(), lambda: [], cooldown_seconds=60, clock=lambda: now[0])
    out = await run(fb)
    assert out[0] == ev.TextDelta(SWITCH_LINE) and fb.primary_down_until == 5000
    assert not any(isinstance(e, ev.RateLimit) for e in out)   # orchestrator must not say "usage limit"


async def test_no_switch_after_claude_started_talking():
    primary = Primary([ev.TextDelta("Half an ans"), BrainError("crashed")])
    fb = FailoverBrain(primary, Backup(), lambda: [])
    with pytest.raises(BrainError):
        await run(fb)


async def test_healthy_claude_never_touches_backup():
    backup = Backup()
    fb = FailoverBrain(Primary([ev.TextDelta("ok"), ev.TurnResult("ok", False, "success")]), backup, lambda: [])
    out = await run(fb)
    assert [type(e).__name__ for e in out] == ["TextDelta", "TurnResult"] and backup.asked == []
