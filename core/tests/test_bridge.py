import asyncio
import json

import pytest
from websockets.asyncio.client import connect
from websockets.exceptions import InvalidStatus

from elysia.ui_bridge import protocol
from elysia.ui_bridge.server import UiBridge


async def recv_types(ws, n):
    return [json.loads(await asyncio.wait_for(ws.recv(), 2))["type"] for _ in range(n)]


def inbound(type_, **kw):
    return json.dumps({"v": 1, "type": type_, "id": "x", "ts": "2026-01-01T00:00:00Z", **kw})


@pytest.fixture
async def bridge():
    b = UiBridge(port=0)
    await b.start()
    yield b
    await b.stop()


async def test_snapshot_on_connect_includes_open_tasks_only(bridge):
    await bridge.set_state("thinking")
    await bridge.task("a", "Open Spotify", "running")
    await bridge.task("b", "Old", "done")
    async with connect(bridge.url) as ws:
        msgs = [json.loads(await asyncio.wait_for(ws.recv(), 2)) for _ in range(3)]
    assert [m["type"] for m in msgs] == ["mode", "state", "task"]
    assert msgs[1]["state"] == "thinking" and msgs[2]["task_id"] == "a"
    assert all(m["v"] == 1 and m["id"] and m["ts"] for m in msgs)


async def test_bad_token_rejected(bridge):
    with pytest.raises(InvalidStatus):
        async with connect(f"ws://127.0.0.1:{bridge.port}/?token=wrong"):
            pass


async def test_foreign_origin_rejected_and_file_origin_needs_dev(bridge):
    with pytest.raises(InvalidStatus):
        async with connect(bridge.url, origin="https://evil.example"):
            pass
    with pytest.raises(InvalidStatus):
        async with connect(bridge.url, origin="null"):
            pass
    async with connect(bridge.url, origin="http://tauri.localhost") as ws:
        await recv_types(ws, 2)


async def test_inbound_dispatch_and_invalid_messages_ignored(bridge):
    got = []

    async def handler(msg):
        got.append(msg["type"])

    bridge.on_inbound = handler
    async with connect(bridge.url) as ws:
        await recv_types(ws, 2)
        await ws.send("not json")
        await ws.send(inbound("rm_rf"))
        await ws.send(inbound("text_input", text=""))
        await ws.send(inbound("text_input", text="hello"))
        await ws.send(inbound("set_mode", mode="compact"))
        await asyncio.sleep(0.2)
    assert got == ["text_input", "set_mode"]


async def test_broadcast_reaches_client(bridge):
    async with connect(bridge.url) as ws:
        await recv_types(ws, 2)
        await bridge.subtitle("t", "elysia", "Hello", True)
        await bridge.level(1.7)
        sub = json.loads(await ws.recv())
        lvl = json.loads(await ws.recv())
    assert sub["text"] == "Hello" and sub["final"] is True
    assert lvl["l"] == 1.0


def test_protocol_rejects_bad_values():
    with pytest.raises(protocol.ProtocolError):
        protocol.state("dancing")
    with pytest.raises(protocol.ProtocolError):
        protocol.parse_inbound(json.dumps({"v": 2, "type": "cancel"}))
    with pytest.raises(protocol.ProtocolError):
        protocol.parse_inbound("x" * 9000)
