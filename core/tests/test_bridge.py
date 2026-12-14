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
        msgs = [json.loads(await asyncio.wait_for(ws.recv(), 2)) for _ in range(4)]
    assert [m["type"] for m in msgs] == ["mode", "state", "mic", "task"]
    assert msgs[1]["state"] == "thinking" and msgs[2]["muted"] is False and msgs[3]["task_id"] == "a"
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
        await recv_types(ws, 3)


async def test_inbound_dispatch_and_invalid_messages_ignored(bridge):
    got = []

    async def handler(msg):
        got.append(msg["type"])

    bridge.on_inbound = handler
    async with connect(bridge.url) as ws:
        await recv_types(ws, 3)
        await ws.send("not json")
        await ws.send(inbound("rm_rf"))
        await ws.send(inbound("text_input", text=""))
        await ws.send(inbound("text_input", text="hello"))
        await ws.send(inbound("set_mode", mode="compact"))
        await asyncio.sleep(0.2)
    assert got == ["text_input", "set_mode"]


async def test_broadcast_reaches_client(bridge):
    async with connect(bridge.url) as ws:
        await recv_types(ws, 3)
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


# ---- dev page serving (static_root) ----

@pytest.fixture
async def dev_bridge(tmp_path):
    (tmp_path / "index.html").write_text("<!DOCTYPE html><p>signet</p>")
    (tmp_path / "vendor").mkdir()
    (tmp_path / "vendor" / "ammo.wasm").write_bytes(b"\0asm")
    (tmp_path.parent / "secret.txt").write_text("nope")
    b = UiBridge(port=0, static_root=tmp_path)
    await b.start()
    yield b
    await b.stop()


async def http_get(port, path, host=None):
    reader, writer = await asyncio.open_connection("127.0.0.1", port)
    writer.write(f"GET {path} HTTP/1.1\r\nHost: {host or f'127.0.0.1:{port}'}\r\n\r\n".encode())
    await writer.drain()
    head = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), 2)
    lines = head.decode().split("\r\n")
    headers = dict(l.split(": ", 1) for l in lines[1:] if ": " in l)
    body = await reader.readexactly(int(headers.get("Content-Length", 0)))
    writer.close()
    return int(lines[0].split()[1]), headers, body


async def test_dev_serves_page_and_wasm_type(dev_bridge):
    status, headers, body = await http_get(dev_bridge.port, "/")
    assert status == 200 and b"signet" in body and headers["Content-Type"].startswith("text/html")
    status, headers, _ = await http_get(dev_bridge.port, "/vendor/ammo.wasm")
    assert status == 200 and headers["Content-Type"] == "application/wasm"
    assert dev_bridge.page_url == f"http://127.0.0.1:{dev_bridge.port}/index.html"


async def test_dev_blocks_traversal_and_foreign_host(dev_bridge):
    for path in ("/../secret.txt", "/%2e%2e/secret.txt", "/vendor/../../secret.txt"):
        status, _, body = await http_get(dev_bridge.port, path)
        assert status == 404 and b"nope" not in body
    status, _, _ = await http_get(dev_bridge.port, "/", host="evil.example:80")
    assert status == 403


async def test_dev_page_origin_may_connect_and_still_needs_token(dev_bridge):
    origin = f"http://127.0.0.1:{dev_bridge.port}"
    async with connect(dev_bridge.url, origin=origin) as ws:
        assert await recv_types(ws, 3) == ["mode", "state", "mic"]
    with pytest.raises(InvalidStatus):
        async with connect(f"ws://127.0.0.1:{dev_bridge.port}/?token=wrong", origin=origin):
            pass


async def test_no_static_serving_without_static_root(bridge):
    status, _, _ = await http_get(bridge.port, "/index.html")
    assert status == 403


async def test_dev_page_carries_a_strict_csp(dev_bridge):
    _, headers, _ = await http_get(dev_bridge.port, "/")
    csp = headers["Content-Security-Policy"]
    assert "default-src 'self'" in csp and f"ws://127.0.0.1:{dev_bridge.port}" in csp
    assert "frame-ancestors 'none'" in csp and "http:" not in csp.replace("http://ipc.localhost", "")
    _, headers, _ = await http_get(dev_bridge.port, "/vendor/ammo.wasm")
    assert "Content-Security-Policy" not in headers


async def test_mic_and_camera_status_reach_late_joiners(bridge):
    await bridge.mic(True)
    await bridge.camera(False, False, "camera support is not installed")
    async with connect(bridge.url) as ws:
        msgs = [json.loads(await asyncio.wait_for(ws.recv(), 2)) for _ in range(4)]
    by_type = {m["type"]: m for m in msgs}
    assert by_type["mic"]["muted"] is True
    assert by_type["camera"] == {**by_type["camera"], "on": False, "available": False}


def test_new_inbound_messages_are_validated():
    ok = lambda **f: protocol.parse_inbound(json.dumps({"v": 1, **f}))
    assert ok(type="poke", area="cheek")["area"] == "cheek"
    assert ok(type="set_mic", muted=True)["muted"] is True
    assert ok(type="set_camera", on=False)["on"] is False
    for bad in ({"type": "poke", "area": "chest"}, {"type": "set_mic", "muted": "yes"},
                {"type": "set_camera", "on": 1}):
        with pytest.raises(protocol.ProtocolError):
            ok(**bad)
