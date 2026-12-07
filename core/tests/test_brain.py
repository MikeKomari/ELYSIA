import json
import os

import pytest

from elysia.brain import events as ev
from elysia.brain.session import ALLOWED_TOOLS, BrainError, BrainTimeout, ClaudeSession, build_command, write_mcp_config
from tests.conftest import FAKE_CLAUDE


def session(tmp_path, monkeypatch, mode="echo", timeout=5.0):
    monkeypatch.setenv("FAKE_MODE", mode)
    monkeypatch.setenv("FAKE_STATE", str(tmp_path / "state"))
    cfg = write_mcp_config(tmp_path / "mcp.json")
    return ClaudeSession(FAKE_CLAUDE, "haiku", cfg, "persona", tmp_path, turn_timeout=timeout)


def test_command_is_locked_down(tmp_path):
    cmd = build_command(["claude"], "haiku", tmp_path / "mcp.json", "persona", "sid-1")
    joined = " ".join(cmd)
    assert "--permission-mode dontAsk" in joined
    assert "--strict-mcp-config" in cmd
    allowed = cmd[cmd.index("--allowedTools") + 1: cmd.index("--disallowedTools")]
    assert tuple(allowed) == ALLOWED_TOOLS
    assert "Bash" in cmd[cmd.index("--disallowedTools"):]
    assert cmd[-2:] == ["--resume", "sid-1"]


def test_mcp_config_reserves_elysia_name(tmp_path):
    cfg = json.loads(write_mcp_config(tmp_path / "m.json", {"weather": {"command": "w"}}).read_text())
    assert set(cfg["mcpServers"]) == {"elysia", "weather"}
    with pytest.raises(ValueError):
        write_mcp_config(tmp_path / "m.json", {"elysia": {"command": "evil"}})


def test_parser_handles_real_event_shapes_and_ignores_unknown():
    lines = [
        '{"type":"system","subtype":"init","session_id":"s","tools":["A"]}',
        '{"type":"stream_event","parent_tool_use_id":null,"event":{"type":"content_block_delta","index":0,"delta":{"type":"text_delta","text":"ok"}}}',
        '{"type":"stream_event","parent_tool_use_id":"sub","event":{"type":"content_block_delta","delta":{"type":"text_delta","text":"subagent"}}}',
        '{"type":"assistant","parent_tool_use_id":null,"message":{"content":[{"type":"tool_use","id":"t","name":"TodoWrite","input":{"todos":[{"content":"Search","status":"in_progress"}]}}]}}',
        '{"type":"rate_limit_event","rate_limit_info":{"status":"allowed_warning","resetsAt":1,"unifiedWindows":{"five_hour":{"utilization":0.9}}}}',
        '{"type":"result","subtype":"success","is_error":false,"result":"ok","duration_ms":5,"process_peak_rss_mib":200}',
        '{"type":"autocompact_state","value":{}}', "garbage", "",
    ]
    out = [e for l in lines for e in ev.parse_line(l)]
    assert [type(e).__name__ for e in out] == ["SessionStarted", "TextDelta", "TodoUpdate", "RateLimit", "TurnResult"]
    assert out[3].five_hour_utilization == 0.9 and out[4].peak_rss_mib == 200


async def collect(s, text):
    return [e async for e in s.ask(text)]


async def test_turn_streams_text_and_keeps_process(tmp_path, monkeypatch):
    s = session(tmp_path, monkeypatch)
    first = await collect(s, "hello")
    second = await collect(s, "again")
    await s.stop()
    text = "".join(e.text for e in first if isinstance(e, ev.TextDelta))
    assert text == "You said hello. Anything else?"
    assert isinstance(second[-1], ev.TurnResult)
    assert s.session_id == "11111111-2222-3333-4444-555555555555"
    assert len((tmp_path / "state.argv").read_text().splitlines()) == 1   # one process for two turns


async def test_crash_restarts_and_resumes_session(tmp_path, monkeypatch):
    s = session(tmp_path, monkeypatch, mode="crash_once")
    with pytest.raises(BrainError):
        await collect(s, "hello")
    out = await collect(s, "hello again")
    await s.stop()
    assert isinstance(out[-1], ev.TurnResult)
    argvs = [json.loads(l) for l in (tmp_path / "state.argv").read_text().splitlines()]
    assert "--resume" not in argvs[0] and argvs[1][-2:] == ["--resume", "11111111-2222-3333-4444-555555555555"]


async def test_hung_turn_times_out(tmp_path, monkeypatch):
    s = session(tmp_path, monkeypatch, mode="hang", timeout=0.5)
    with pytest.raises(BrainTimeout):
        await collect(s, "hello")
    assert not s.running
