import sqlite3

import pytest

from elysia.memory.store import SCHEMA_VERSION, MemoryStore


def test_schema_created_and_versioned(store):
    assert store.schema_version == SCHEMA_VERSION


def test_second_process_opening_same_file_does_not_remigrate(tmp_path):
    a = MemoryStore(tmp_path / "m.db")
    b = MemoryStore(tmp_path / "m.db")
    assert a.schema_version == b.schema_version == SCHEMA_VERSION
    a.remember("fact", "Lives in Jakarta")
    assert b.recall("Jakarta")[0].content == "Lives in Jakarta"


def test_remember_is_idempotent_and_recall_finds_it(store):
    a = store.remember("preference", "Prefers  metric units")
    b = store.remember("preference", "Prefers metric units")
    assert a == b
    found = store.recall("what units do I like? metric")
    assert [m.id for m in found] == [a]


def test_forget_hides_memory_and_is_idempotent(store):
    mid = store.remember("fact", "Works as a solution architect")
    assert store.forget(mid) is True
    assert store.forget(mid) is False
    assert store.recall("architect") == []
    # audit trail kept
    row = store.db.execute("SELECT forgotten_at FROM memory WHERE id=?", (mid,)).fetchone()
    assert row["forgotten_at"] is not None


def test_recall_tolerates_fts_syntax_in_queries(store):
    store.remember("topic", "Likes AND jazz")
    store.recall('"AND" OR NEAR( * -')   # FTS operators in user text must not raise
    assert store.recall("!!!") == []


def test_bad_kind_and_empty_content_rejected(store):
    with pytest.raises(ValueError):
        store.remember("secret", "x")
    with pytest.raises(ValueError):
        store.remember("fact", "   ")


def test_turns_tasks_and_conversation(store):
    cid = store.start_conversation()
    store.add_turn(cid, "user", "hi")
    store.upsert_task(cid, "t1", "Open Spotify", "running")
    store.upsert_task(cid, "t1", "Open Spotify", "done")
    assert store.db.execute("SELECT status FROM task WHERE id='t1'").fetchone()[0] == "done"
    store.end_conversation(cid, "short chat")
    with pytest.raises(sqlite3.IntegrityError):
        store.add_turn(cid, "robot", "x")


def test_newer_schema_refused(tmp_path):
    p = tmp_path / "m.db"
    sqlite3.connect(p).execute("PRAGMA user_version=99")
    with pytest.raises(RuntimeError):
        MemoryStore(p)


def test_store_usable_from_worker_threads(store):
    # regression: the MCP SDK runs tool functions on worker threads
    import concurrent.futures
    with concurrent.futures.ThreadPoolExecutor(4) as pool:
        ids = list(pool.map(lambda i: store.remember("fact", f"fact number {i}"), range(20)))
    assert len(set(ids)) == 20 and len(store.recall("number", limit=20)) == 20


def test_recent_turns_oldest_first(store):
    cid = store.start_conversation()
    for i in range(5):
        store.add_turn(cid, "user" if i % 2 == 0 else "elysia", f"t{i}")
    assert store.recent_turns(3) == [("user", "t2"), ("elysia", "t3"), ("user", "t4")]
