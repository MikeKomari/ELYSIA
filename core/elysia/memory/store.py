"""Long-term memory in one local SQLite file (ADR 0008). Schema: docs/architecture/erd.puml.

Used by two processes at once (the core and the tools MCP server), so the file runs in WAL mode
with a busy timeout. All writes are idempotent where it matters:
- remember() returns the existing id when the same active fact is stored twice;
- forget() on an already forgotten memory is a no-op;
- upsert_task() can be replayed.
"""
from __future__ import annotations

import functools
import re
import sqlite3
import threading
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

SCHEMA_VERSION = 2
MEMORY_KINDS = ("preference", "fact", "person", "topic")
TASK_STATUSES = ("pending", "running", "done", "blocked")

_MIGRATIONS: dict[int, str] = {
    1: """
    CREATE TABLE conversation (
        id TEXT PRIMARY KEY,
        started_at TEXT NOT NULL,
        ended_at TEXT,
        claude_session_id TEXT,
        summary TEXT
    );
    CREATE TABLE turn (
        id TEXT PRIMARY KEY,
        conversation_id TEXT NOT NULL REFERENCES conversation(id),
        role TEXT NOT NULL CHECK (role IN ('user', 'elysia')),
        text TEXT NOT NULL,
        created_at TEXT NOT NULL,
        latency_ms INTEGER
    );
    CREATE INDEX turn_by_conversation ON turn(conversation_id, created_at);
    CREATE TABLE memory (
        id TEXT PRIMARY KEY,
        kind TEXT NOT NULL CHECK (kind IN ('preference', 'fact', 'person', 'topic')),
        content TEXT NOT NULL,
        created_at TEXT NOT NULL,
        updated_at TEXT,
        source_turn_id TEXT REFERENCES turn(id),
        forgotten_at TEXT
    );
    CREATE VIRTUAL TABLE memory_fts USING fts5(memory_id UNINDEXED, content);
    CREATE TABLE task (
        id TEXT NOT NULL,
        conversation_id TEXT NOT NULL REFERENCES conversation(id),
        title TEXT NOT NULL,
        status TEXT NOT NULL CHECK (status IN ('pending', 'running', 'done', 'blocked')),
        updated_at TEXT NOT NULL,
        PRIMARY KEY (conversation_id, id)
    );
    """,
    2: """
    CREATE TABLE timer (
        id TEXT PRIMARY KEY,
        title TEXT NOT NULL,
        due_ts REAL NOT NULL,
        ring_text TEXT NOT NULL,
        created_at TEXT NOT NULL
    );
    CREATE TABLE switch (
        name TEXT PRIMARY KEY,
        value INTEGER NOT NULL CHECK (value IN (0, 1)),
        updated_at TEXT NOT NULL
    );
    """,
}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def _fts_query(text: str) -> str | None:
    """Turn free text into a safe FTS5 query: each word quoted, OR-ed. None if no words."""
    words = re.findall(r"\w+", text.lower())
    if not words:
        return None
    return " OR ".join(f'"{w}"' for w in dict.fromkeys(words))


def _locked(fn):
    """Serialise access: the MCP SDK runs tools on worker threads, and one connection is shared."""
    @functools.wraps(fn)
    def wrapper(self, *args, **kwargs):
        with self._lock:
            return fn(self, *args, **kwargs)
    return wrapper


@dataclass(frozen=True)
class Memory:
    id: str
    kind: str
    content: str
    created_at: str


class MemoryStore:
    def __init__(self, path: Path | str):
        self.path = str(path)
        self._lock = threading.RLock()
        self.db = sqlite3.connect(self.path, timeout=5.0, isolation_level=None, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA foreign_keys=ON")
        self.db.execute("PRAGMA busy_timeout=5000")
        self._migrate()

    @_locked
    def close(self) -> None:
        self.db.close()

    # ---- schema ----
    def _migrate(self) -> None:
        current = self.db.execute("PRAGMA user_version").fetchone()[0]
        if current > SCHEMA_VERSION:
            raise RuntimeError(f"database schema v{current} is newer than this build (v{SCHEMA_VERSION})")
        for version in range(current + 1, SCHEMA_VERSION + 1):
            self.db.execute("BEGIN IMMEDIATE")
            try:
                # re-check inside the lock: the other process may have migrated meanwhile
                if self.db.execute("PRAGMA user_version").fetchone()[0] >= version:
                    self.db.execute("ROLLBACK")
                    continue
                for stmt in filter(str.strip, _MIGRATIONS[version].split(";")):
                    self.db.execute(stmt)
                self.db.execute(f"PRAGMA user_version={version}")
                self.db.execute("COMMIT")
            except Exception:
                self.db.execute("ROLLBACK")
                raise

    @property
    def schema_version(self) -> int:
        return self.db.execute("PRAGMA user_version").fetchone()[0]

    # ---- conversations and turns ----
    @_locked
    def start_conversation(self, claude_session_id: str | None = None) -> str:
        cid = str(uuid.uuid4())
        self.db.execute(
            "INSERT INTO conversation (id, started_at, claude_session_id) VALUES (?, ?, ?)",
            (cid, _now(), claude_session_id),
        )
        return cid

    @_locked
    def set_claude_session(self, conversation_id: str, claude_session_id: str) -> None:
        self.db.execute("UPDATE conversation SET claude_session_id=? WHERE id=?", (claude_session_id, conversation_id))

    @_locked
    def end_conversation(self, conversation_id: str, summary: str | None = None) -> None:
        self.db.execute(
            "UPDATE conversation SET ended_at=COALESCE(ended_at, ?), summary=COALESCE(?, summary) WHERE id=?",
            (_now(), summary, conversation_id),
        )

    @_locked
    def add_turn(self, conversation_id: str, role: str, text: str, latency_ms: int | None = None) -> str:
        tid = str(uuid.uuid4())
        self.db.execute(
            "INSERT INTO turn (id, conversation_id, role, text, created_at, latency_ms) VALUES (?, ?, ?, ?, ?, ?)",
            (tid, conversation_id, role, text, _now(), latency_ms),
        )
        return tid

    # ---- memories ----
    @_locked
    def remember(self, kind: str, content: str, source_turn_id: str | None = None) -> str:
        if kind not in MEMORY_KINDS:
            raise ValueError(f"kind must be one of {MEMORY_KINDS}")
        content = " ".join(content.split())
        if not content:
            raise ValueError("content is empty")
        existing = self.db.execute(
            "SELECT id FROM memory WHERE kind=? AND content=? AND forgotten_at IS NULL", (kind, content)
        ).fetchone()
        if existing:
            return existing["id"]
        mid = str(uuid.uuid4())
        self.db.execute("BEGIN IMMEDIATE")
        try:
            self.db.execute(
                "INSERT INTO memory (id, kind, content, created_at, source_turn_id) VALUES (?, ?, ?, ?, ?)",
                (mid, kind, content, _now(), source_turn_id),
            )
            self.db.execute("INSERT INTO memory_fts (memory_id, content) VALUES (?, ?)", (mid, content))
            self.db.execute("COMMIT")
        except Exception:
            self.db.execute("ROLLBACK")
            raise
        return mid

    @_locked
    def recall(self, query: str, limit: int = 5) -> list[Memory]:
        q = _fts_query(query)
        if q is None:
            return []
        rows = self.db.execute(
            """SELECT m.id, m.kind, m.content, m.created_at
                 FROM memory_fts f JOIN memory m ON m.id = f.memory_id
                WHERE memory_fts MATCH ? AND m.forgotten_at IS NULL
                ORDER BY bm25(memory_fts) LIMIT ?""",
            (q, max(1, min(limit, 20))),
        ).fetchall()
        return [Memory(**dict(r)) for r in rows]

    @_locked
    def forget(self, memory_id: str) -> bool:
        """Soft delete (audit trail kept). Returns True if a memory was active and is now forgotten."""
        cur = self.db.execute(
            "UPDATE memory SET forgotten_at=? WHERE id=? AND forgotten_at IS NULL", (_now(), memory_id)
        )
        return cur.rowcount == 1

    @_locked
    def recent_turns(self, limit: int = 10) -> list[tuple[str, str]]:
        """The last `limit` turns across conversations, oldest first: [(role, text), ...]."""
        rows = self.db.execute(
            "SELECT role, text FROM turn ORDER BY created_at DESC, rowid DESC LIMIT ?", (limit,)).fetchall()
        return [(r["role"], r["text"]) for r in reversed(rows)]

    @_locked
    def profile(self, limit: int = 20) -> list[Memory]:
        """Most recent active memories, for the start-of-conversation summary."""
        rows = self.db.execute(
            """SELECT id, kind, content, created_at FROM memory WHERE forgotten_at IS NULL
                ORDER BY created_at DESC LIMIT ?""",
            (limit,),
        ).fetchall()
        return [Memory(**dict(r)) for r in rows]

    # ---- tasks ----
    @_locked
    def upsert_task(self, conversation_id: str, task_id: str, title: str, status: str) -> None:
        if status not in TASK_STATUSES:
            raise ValueError(f"status must be one of {TASK_STATUSES}")
        self.db.execute(
            """INSERT INTO task (id, conversation_id, title, status, updated_at) VALUES (?, ?, ?, ?, ?)
               ON CONFLICT(conversation_id, id) DO UPDATE SET title=excluded.title, status=excluded.status,
               updated_at=excluded.updated_at""",
            (task_id, conversation_id, title, status, _now()),
        )

    # ---- timers and alarms (quick tools): kept so they survive a restart ----
    @_locked
    def add_timer(self, timer_id: str, title: str, due_ts: float, ring_text: str) -> None:
        self.db.execute("INSERT OR REPLACE INTO timer (id, title, due_ts, ring_text, created_at) VALUES (?, ?, ?, ?, ?)",
                        (timer_id, title, due_ts, ring_text, _now()))

    @_locked
    def remove_timer(self, timer_id: str) -> None:
        self.db.execute("DELETE FROM timer WHERE id = ?", (timer_id,))

    @_locked
    def timers(self) -> list[dict]:
        rows = self.db.execute("SELECT id, title, due_ts, ring_text FROM timer ORDER BY due_ts").fetchall()
        return [dict(r) for r in rows]

    # ---- owner's on/off switches (mic muted, camera on): kept so a restart never flips them ----
    @_locked
    def set_switch(self, name: str, value: bool) -> None:
        self.db.execute("INSERT OR REPLACE INTO switch (name, value, updated_at) VALUES (?, ?, ?)",
                        (name, int(bool(value)), _now()))

    @_locked
    def switch(self, name: str, default: bool = False) -> bool:
        row = self.db.execute("SELECT value FROM switch WHERE name = ?", (name,)).fetchone()
        return default if row is None else bool(row[0])
