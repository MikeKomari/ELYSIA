"""Stand-in for the Claude Code CLI: speaks the same stream-json protocol (format captured from CLI 2.1).

FAKE_MODE: echo (default) | tool | crash_once | hang | limit
FAKE_STATE: path of a file used to remember a crash across restarts and to record argv.
"""
import json
import os
import sys
import uuid

mode = os.environ.get("FAKE_MODE", "echo")
state = os.environ.get("FAKE_STATE", "")
sid = "11111111-2222-3333-4444-555555555555"


def emit(obj):
    sys.stdout.write(json.dumps(obj) + "\n")
    sys.stdout.flush()


if state:
    with open(state + ".argv", "a", encoding="utf-8") as fh:
        fh.write(json.dumps(sys.argv[1:]) + "\n")

emit({"type": "system", "subtype": "init", "session_id": sid, "tools": ["mcp__elysia__open_app", "WebSearch"]})
for line in sys.stdin:
    msg = json.loads(line)
    text = msg["message"]["content"]
    if mode == "crash_once" and state and not os.path.exists(state):
        open(state, "w").close()
        sys.exit(3)
    if mode == "hang":
        continue
    emit({"type": "rate_limit_event", "rate_limit_info": {
        "status": "rejected" if mode == "limit" else "allowed", "resetsAt": 1796828400,
        "unifiedWindows": {"five_hour": {"utilization": 1.0 if mode == "limit" else 0.2}}}})
    if mode == "limit":
        emit({"type": "result", "subtype": "error_during_execution", "is_error": True, "result": "", "session_id": sid})
        continue
    if mode == "tool":
        tid = "toolu_" + uuid.uuid4().hex[:8]
        emit({"type": "assistant", "parent_tool_use_id": None, "message": {"content": [
            {"type": "tool_use", "id": tid, "name": "mcp__elysia__open_app", "input": {"name": "Spotify"}}]}})
        emit({"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": tid, "is_error": False}]}})
    reply = f"You said {text}. Anything else?"
    for part in (reply[:9], reply[9:]):
        emit({"type": "stream_event", "parent_tool_use_id": None,
              "event": {"type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": part}}})
    emit({"type": "result", "subtype": "success", "is_error": False, "result": reply, "duration_ms": 12,
          "process_peak_rss_mib": 180.5, "session_id": sid})
