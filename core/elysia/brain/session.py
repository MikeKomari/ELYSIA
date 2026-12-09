"""One long-running Claude Code process per conversation (ADR 0002), locked down per ADR 0007.

- Turns go in on stdin as stream-json; events come out on stdout and are parsed by brain.events.
- One turn at a time. A turn ends at the TurnResult event.
- If the process dies, the next ask() restarts it with backoff (1 s, 5 s, 30 s) and resumes the
  same Claude session, so the conversation context survives a crash.
- If no event arrives for `turn_timeout` seconds during a turn, the process is killed and the turn fails.
"""
from __future__ import annotations

import asyncio
import json
import logging
import shutil
import sys
import time
from collections.abc import AsyncIterator, Sequence
from pathlib import Path

from .events import BrainEvent, SessionStarted, TurnResult, parse_line

log = logging.getLogger(__name__)

# ToolSearch only loads tool definitions (Claude Code defers MCP tool schemas); it can't act on anything.
ALLOWED_TOOLS = ("mcp__elysia", "WebSearch", "WebFetch", "TodoWrite", "ToolSearch")
# Belt and braces: --permission-mode dontAsk already denies anything not in ALLOWED_TOOLS.
DISALLOWED_TOOLS = ("Bash", "Edit", "Write", "NotebookEdit", "Read", "Glob", "Grep", "Task", "Agent")
BACKOFF_SECONDS = (1, 5, 30)


class BrainError(RuntimeError):
    pass


class BrainTimeout(BrainError):
    pass


def build_command(claude_command: Sequence[str], model: str, mcp_config: Path, system_prompt: str,
                  resume_session_id: str | None = None) -> list[str]:
    exe, *rest = list(claude_command)
    resolved = shutil.which(exe) or exe   # finds claude.exe / claude.cmd on Windows
    cmd = [
        resolved, *rest,
        "-p",
        "--input-format", "stream-json",
        "--output-format", "stream-json",
        "--verbose",
        "--include-partial-messages",
        "--model", model,
        "--permission-mode", "dontAsk",
        "--allowedTools", *ALLOWED_TOOLS,
        "--disallowedTools", *DISALLOWED_TOOLS,
        "--mcp-config", str(mcp_config),
        "--strict-mcp-config",
        "--append-system-prompt", system_prompt,
    ]
    if resume_session_id:
        cmd += ["--resume", resume_session_id]
    return cmd


def write_mcp_config(path: Path, extra_servers: dict | None = None) -> Path:
    servers = {"elysia": {"command": sys.executable, "args": ["-m", "elysia.tools_mcp"]}}
    for name, spec in (extra_servers or {}).items():
        if name == "elysia":
            raise ValueError("'elysia' is reserved for ELYSIA's own tools server")
        servers[name] = spec
    path.write_text(json.dumps({"mcpServers": servers}, indent=2), encoding="utf-8")
    return path


class ClaudeSession:
    def __init__(self, claude_command: Sequence[str], model: str, mcp_config: Path, system_prompt: str,
                 cwd: Path, turn_timeout: float = 90.0, env: dict[str, str] | None = None):
        self.claude_command = tuple(claude_command)
        self.model = model
        self.mcp_config = mcp_config
        self.system_prompt = system_prompt
        self.cwd = cwd
        self.turn_timeout = turn_timeout
        self.env = env
        self.session_id: str | None = None
        self._proc: asyncio.subprocess.Process | None = None
        self._queue: asyncio.Queue[BrainEvent | None] = asyncio.Queue()
        self._reader: asyncio.Task | None = None
        self._stderr: asyncio.Task | None = None
        self._lock = asyncio.Lock()
        self._failures = 0

    @property
    def running(self) -> bool:
        return self._proc is not None and self._proc.returncode is None

    async def start(self) -> None:
        if self.running:
            return
        if self._failures:
            delay = BACKOFF_SECONDS[min(self._failures - 1, len(BACKOFF_SECONDS) - 1)]
            log.warning("restarting claude in %ss (failure %d)", delay, self._failures)
            await asyncio.sleep(delay)
        cmd = build_command(self.claude_command, self.model, self.mcp_config, self.system_prompt, self.session_id)
        log.info("starting claude session (resume=%s)", self.session_id)
        self._queue = asyncio.Queue()
        try:
            self._proc = await asyncio.create_subprocess_exec(
                *cmd, cwd=str(self.cwd), env=self.env,
                stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
                limit=16 * 1024 * 1024,
            )
        except OSError as exc:   # claude not installed / not on PATH
            self._failures += 1
            raise BrainError(f"cannot start Claude Code: {exc}") from exc
        self._reader = asyncio.create_task(self._read_stdout(self._proc))
        self._stderr = asyncio.create_task(self._read_stderr(self._proc))

    async def _read_stdout(self, proc: asyncio.subprocess.Process) -> None:
        assert proc.stdout
        async for line in proc.stdout:
            for ev in parse_line(line):
                if isinstance(ev, SessionStarted) and ev.session_id:
                    self.session_id = ev.session_id
                await self._queue.put(ev)
        await proc.wait()
        log.warning("claude exited with code %s", proc.returncode)
        await self._queue.put(None)   # end-of-stream marker

    @staticmethod
    async def _read_stderr(proc: asyncio.subprocess.Process) -> None:
        assert proc.stderr
        async for line in proc.stderr:
            log.debug("claude stderr: %s", line.decode("utf-8", errors="replace").rstrip())

    async def ask(self, text: str) -> AsyncIterator[BrainEvent]:
        """Send one user turn and yield its events, ending with a TurnResult."""
        async with self._lock:
            await self.start()
            assert self._proc and self._proc.stdin
            msg = {"type": "user", "message": {"role": "user", "content": text}}
            t0 = time.monotonic()
            try:
                self._proc.stdin.write((json.dumps(msg) + "\n").encode("utf-8"))
                await self._proc.stdin.drain()
            except (BrokenPipeError, ConnectionResetError) as exc:
                self._failures += 1
                raise BrainError("claude process is not accepting input") from exc
            while True:
                try:
                    ev = await asyncio.wait_for(self._queue.get(), timeout=self.turn_timeout)
                except asyncio.TimeoutError:
                    self._failures += 1
                    await self.stop()
                    raise BrainTimeout(f"no reply from claude for {self.turn_timeout:.0f}s") from None
                if ev is None:
                    self._failures += 1
                    raise BrainError("claude process exited during the turn")
                yield ev
                if isinstance(ev, TurnResult):
                    self._failures = 0
                    log.info("turn done in %.0f ms (claude peak rss %s MiB)",
                             (time.monotonic() - t0) * 1000, ev.peak_rss_mib)
                    return

    async def stop(self) -> None:
        proc, self._proc = self._proc, None
        if proc and proc.returncode is None:
            try:
                proc.stdin and proc.stdin.close()
                await asyncio.wait_for(proc.wait(), timeout=3)
            except (asyncio.TimeoutError, ProcessLookupError):
                proc.kill()
                await proc.wait()
        for t in (self._reader, self._stderr):
            if t:
                t.cancel()

    async def new_conversation(self, system_prompt: str | None = None) -> None:
        """Drop context: next ask() starts a fresh Claude session."""
        await self.stop()
        self.session_id = None
        if system_prompt is not None:
            self.system_prompt = system_prompt
