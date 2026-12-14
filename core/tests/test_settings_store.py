import asyncio
import json

import pytest

from elysia import config, settings_store
from elysia.config import Settings
from elysia.settings_store import SettingsChangeError, SettingsService, update
from elysia.ui_bridge import protocol
from elysia.ui_bridge.server import UiBridge


@pytest.fixture
def settings_file(tmp_path):
    from importlib import resources
    path = tmp_path / "settings.yaml"
    path.write_text((resources.files("elysia.defaults") / "settings.yaml").read_text(encoding="utf-8"), encoding="utf-8")
    return path


def test_update_changes_values_and_keeps_comments(settings_file):
    s = update(settings_file, {"mic_mode": "wake_word", "voice": False, "brain": "backup"})
    assert (s.mic_mode, s.voice, s.brain) == ("wake_word", False, "backup")
    text = settings_file.read_text(encoding="utf-8")
    assert "mic_mode: wake_word" in text and "# push_to_talk: mic opens only on hotkey/click" in text
    assert "voice: false" in text and "brain: backup" in text
    assert text.count("\nbrain:") == 1


def test_only_allowlisted_settings_can_change(settings_file):
    before = settings_file.read_text(encoding="utf-8")
    for bad in ({"claude_command": "calc.exe"}, {"extra_mcp_servers": {}}, {"brain": "rm -rf"},
                {"voice": "true"}, {"voice": 1}, {"edge_voice": "x\nclaude_command: [calc]"}, {}):
        with pytest.raises(SettingsChangeError):
            update(settings_file, bad)
    assert settings_file.read_text(encoding="utf-8") == before


def test_missing_key_is_appended(tmp_path):
    path = tmp_path / "settings.yaml"
    path.write_text("model: haiku   # old file without the new settings\n", encoding="utf-8")
    assert update(path, {"tts_provider": "fish"}).tts_provider == "fish"
    assert config.load_settings(path).model == "haiku"


def test_invalid_combined_file_is_never_written(tmp_path):
    path = tmp_path / "settings.yaml"
    path.write_text("wake_threshold: 5\n", encoding="utf-8")       # already invalid on disk
    with pytest.raises(SettingsChangeError):
        update(path, {"brain": "claude"})
    assert path.read_text(encoding="utf-8") == "wake_threshold: 5\n" and not (tmp_path / "settings.yaml.new").exists()


async def test_service_saves_and_reports_restart_needed(settings_file):
    shown = []

    async def show(msg):
        shown.append(msg)

    svc = SettingsService(settings_file, config.load_settings(settings_file), show,
                          key_status=lambda: {"fish": False, "nous": True, "groq": False}, speech_out=True)
    await svc.handle({"type": "get_settings"})
    assert shown[-1]["values"]["mic_mode"] == "push_to_talk" and not shown[-1]["restart_required"]
    assert shown[-1]["keys"] == {"fish": False, "nous": True, "groq": False}
    await svc.handle({"type": "set_settings", "values": {"stt_provider": "groq"}})
    assert shown[-1]["saved"] and shown[-1]["restart_required"] and shown[-1]["values"]["stt_provider"] == "groq"
    await svc.handle({"type": "set_settings", "values": {"claude_command": "evil"}})
    assert "can't be changed" in shown[-1]["error"] and not shown[-1]["saved"]


def test_set_settings_message_shape_is_checked():
    msg = {"v": 1, "type": "set_settings", "id": "x", "ts": "2026-01-01T00:00:00Z"}
    for values in (None, {}, [], {str(i): 1 for i in range(11)}):
        with pytest.raises(protocol.ProtocolError):
            protocol.parse_inbound(json.dumps({**msg, "values": values}))
    assert protocol.parse_inbound(json.dumps({**msg, "values": {"brain": "auto"}}))["values"] == {"brain": "auto"}


async def test_bridge_sends_settings_to_a_new_ui():
    from websockets.asyncio.client import connect
    b = UiBridge(port=0)
    await b.start()
    try:
        await b.show_settings(protocol.settings({"brain": "auto"}, {}, {}, True, False))
        async with connect(b.url) as ws:
            types = [json.loads(await asyncio.wait_for(ws.recv(), 2))["type"] for _ in range(4)]
        assert types == ["mode", "state", "mic", "settings"]
    finally:
        await b.stop()
