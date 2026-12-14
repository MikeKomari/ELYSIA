"""WebSocket server the signet UI connects to (127.0.0.1 only, per-launch token, Origin check).

The core is the source of truth. The bridge remembers the current state, mode and open tasks and
sends them to any UI that (re)connects, so a restarted UI catches up without replaying history.
"""
from __future__ import annotations

import asyncio
import hmac
import json
import logging
import secrets
import mimetypes
from collections.abc import Awaitable, Callable
from http import HTTPStatus
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

from websockets.asyncio.server import Server, ServerConnection, serve
from websockets.exceptions import ConnectionClosed
from websockets.datastructures import Headers
from websockets.http11 import Request, Response

from . import protocol

log = logging.getLogger(__name__)

# Tauri 2 serves its pages from these origins (Windows uses the http form).
DEFAULT_ORIGINS = ("http://tauri.localhost", "https://tauri.localhost", "tauri://localhost")

InboundHandler = Callable[[dict[str, Any]], Awaitable[None]]

# Content types for the dev page; the platform's mimetypes table misses some of these.
STATIC_TYPES = {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8",
                ".css": "text/css; charset=utf-8", ".json": "application/json", ".wasm": "application/wasm",
                ".webp": "image/webp", ".png": "image/png", ".svg": "image/svg+xml",
                ".pmx": "application/octet-stream", ".mp3": "audio/mpeg", ".woff2": "font/woff2"}


class UiBridge:
    def __init__(self, port: int = 0, token: str | None = None,
                 allowed_origins: tuple[str, ...] = DEFAULT_ORIGINS, allow_file_origin: bool = False,
                 static_root: Path | None = None):
        self.host = "127.0.0.1"
        self.port = port
        self.token = token or secrets.token_urlsafe(32)
        self.allowed_origins = set(allowed_origins) | ({"null"} if allow_file_origin else set())
        # Dev only: plain GETs on the bridge port serve the signet page, so the 3D model can load
        # (browsers block module, model and wasm loads from file://).
        self.static_root = static_root.resolve() if static_root else None
        self.on_inbound: InboundHandler | None = None
        self._server: Server | None = None
        self._clients: set[ServerConnection] = set()
        self._state = protocol.state("boot")
        self._mode = protocol.mode("hud")
        self._tasks: dict[str, dict[str, Any]] = {}
        self._settings: dict[str, Any] | None = None
        self._mic = protocol.mic(False)
        self._camera: dict[str, Any] | None = None

    # ---- lifecycle ----
    async def start(self) -> None:
        self._server = await serve(self._handle, self.host, self.port, process_request=self._check,
                                   max_size=protocol.MAX_INBOUND_BYTES)
        self.port = self._server.sockets[0].getsockname()[1] if self._server.sockets else self.port
        if self.static_root:
            self.allowed_origins |= {f"http://127.0.0.1:{self.port}", f"http://localhost:{self.port}"}
        log.info("ui bridge listening on ws://%s:%d", self.host, self.port)

    async def stop(self) -> None:
        if self._server:
            self._server.close()
            await self._server.wait_closed()

    @property
    def url(self) -> str:
        return f"ws://{self.host}:{self.port}/?token={self.token}"

    @property
    def page_url(self) -> str | None:
        return f"http://{self.host}:{self.port}/index.html" if self.static_root else None

    # ---- access control ----
    def _check(self, connection: ServerConnection, request: Request):
        if self.static_root and request.headers.get("Upgrade", "").lower() != "websocket":
            return self._static(request)
        query = parse_qs(urlsplit(request.path).query)
        token = (query.get("token") or [""])[0]
        if not hmac.compare_digest(token.encode(), self.token.encode()):
            log.warning("ui bridge: rejected connection with bad token")
            return connection.respond(HTTPStatus.FORBIDDEN, "bad token\n")
        origin = request.headers.get("Origin")
        # No Origin = a local non-browser client, which also had to know the token.
        if origin is not None and origin not in self.allowed_origins:
            log.warning("ui bridge: rejected origin %s", origin)
            return connection.respond(HTTPStatus.FORBIDDEN, "origin not allowed\n")
        return None

    def _static(self, request: Request) -> Response:
        """Serve a file from static_root. Read-only, GET only, no directory listing."""
        # Only our own host names: blocks DNS-rebinding pages from reading the files.
        if request.headers.get("Host") not in (f"127.0.0.1:{self.port}", f"localhost:{self.port}"):
            return _plain(HTTPStatus.FORBIDDEN, "host not allowed")
        rel = urlsplit(request.path).path.lstrip("/") or "index.html"
        assert self.static_root is not None
        target = (self.static_root / rel).resolve()
        if not target.is_relative_to(self.static_root) or not target.is_file():
            return _plain(HTTPStatus.NOT_FOUND, "not found")
        ctype = STATIC_TYPES.get(target.suffix.lower()) or mimetypes.guess_type(target.name)[0] \
            or "application/octet-stream"
        body = target.read_bytes()
        headers = [("Content-Type", ctype), ("Content-Length", str(len(body))), ("Cache-Control", "no-store"),
                   ("X-Content-Type-Options", "nosniff")]
        if target.suffix.lower() == ".html":
            headers.append(("Content-Security-Policy", self._csp()))
        return Response(200, "OK", Headers(headers), body)

    def _csp(self) -> str:
        """Only this page's own files, its WebSocket to this core, and the desktop app's IPC. Nothing remote."""
        return ("default-src 'self'; script-src 'self' 'unsafe-inline' 'wasm-unsafe-eval'; "
                "style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; font-src 'self' data:; "
                f"connect-src 'self' blob: ws://127.0.0.1:{self.port} ipc: http://ipc.localhost; "
                "object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'none'")

    # ---- connections ----
    async def _handle(self, ws: ServerConnection) -> None:
        self._clients.add(ws)
        log.info("ui connected (%d client(s))", len(self._clients))
        try:
            for msg in self._snapshot():
                await ws.send(json.dumps(msg))
            async for raw in ws:
                try:
                    msg = protocol.parse_inbound(raw)
                except protocol.ProtocolError as exc:
                    log.warning("ui bridge: ignored message: %s", exc)
                    continue
                if self.on_inbound:
                    try:
                        await self.on_inbound(msg)
                    except Exception:
                        log.exception("ui bridge: inbound handler failed")
        except ConnectionClosed:
            pass
        finally:
            self._clients.discard(ws)
            log.info("ui disconnected (%d client(s))", len(self._clients))

    def _snapshot(self) -> list[dict[str, Any]]:
        open_tasks = [t for t in self._tasks.values() if t["status"] != "done"]
        return [self._mode, self._state, self._mic, *open_tasks] + \
            [m for m in (self._camera, self._settings) if m]

    async def _broadcast(self, msg: dict[str, Any]) -> None:
        if not self._clients:
            return
        data = json.dumps(msg)
        await asyncio.gather(*(self._send(c, data) for c in list(self._clients)))

    @staticmethod
    async def _send(ws: ServerConnection, data: str) -> None:
        try:
            await ws.send(data)
        except ConnectionClosed:
            pass

    # ---- outbound API used by the orchestrator ----
    @property
    def current_state(self) -> str:
        return self._state["state"]

    async def set_state(self, s: str, reason: str | None = None) -> None:
        self._state = protocol.state(s, reason)
        await self._broadcast(self._state)

    async def set_mode(self, m: str) -> None:
        self._mode = protocol.mode(m)
        await self._broadcast(self._mode)

    async def level(self, l: float) -> None:
        await self._broadcast(protocol.level(l))

    async def subtitle(self, turn_id: str, who: str, text: str, final: bool) -> None:
        await self._broadcast(protocol.subtitle(turn_id, who, text, final))

    async def emote(self, name: str) -> None:
        """Play an emotion on the figurine (not replayed to late joiners: it is momentary)."""
        await self._broadcast(protocol.emote(name))

    async def task(self, task_id: str, title: str, status: str) -> None:
        msg = protocol.task(task_id, title, status)
        self._tasks[task_id] = msg
        await self._broadcast(msg)

    async def show_settings(self, msg: dict[str, Any]) -> None:
        self._settings = msg
        await self._broadcast(msg)

    async def mic(self, muted: bool) -> None:
        self._mic = protocol.mic(muted)
        await self._broadcast(self._mic)

    async def camera(self, on: bool, available: bool, reason: str | None = None) -> None:
        self._camera = protocol.camera(on, available, reason)
        await self._broadcast(self._camera)

    def clear_tasks(self) -> None:
        self._tasks.clear()


def _plain(status: HTTPStatus, text: str) -> Response:
    body = (text + "\n").encode()
    return Response(status.value, status.phrase, Headers([("Content-Type", "text/plain; charset=utf-8"),
                                                          ("Content-Length", str(len(body)))]), body)
