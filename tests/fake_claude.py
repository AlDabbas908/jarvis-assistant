"""Stands in for Claude Code: `python fake_claude.py <args>`, driven by the FAKE_CLAUDE variable."""
import json
import os
import sys
import time

mode = os.environ.get("FAKE_CLAUDE", "ok")


def out(**msg):
    print(json.dumps(msg), flush=True)


if mode == "crash":
    sys.exit("error: unknown option '--restricted'")
if os.environ.get("ANTHROPIC_API_KEY"):
    sys.exit("would have billed the API key")
if "--cloud" in sys.argv:  # a message for a cloud session: plain text in, one JSON line out
    session = sys.argv[sys.argv.index("--cloud") + 1]
    ok = bool(sys.stdin.read().strip()) and "missing" not in session
    out(**({"ok": True} if ok else {"ok": False, "error": f"Session not found: {session}"}), session_id=session)
    sys.exit(0 if ok else 1)
msg = json.loads(sys.stdin.readline())
prompt = msg["message"]["content"]
out(type="system", subtype="init", skills=["brag", "ia-grader:ia-grader"])
if prompt == "/usage":
    limits = [{"kind": "session", "percent": 12, "resets_at": "2099-01-01T00:00:00Z", "scope": None},
              {"kind": "weekly_all", "percent": 34, "resets_at": "2099-01-01T00:00:00.5+00:00"},
              {"kind": "weekly_scoped", "percent": 95, "resets_at": None, "scope": {"model": {"display_name": "Opus"}}}]
    out(type="assistant", message={}, usage_report={"rate_limits": {"limits": limits}})
    out(type="result", subtype="success", is_error=False, result="...")
elif mode == "limit":
    out(type="assistant", message={}, error="rate_limit")
    out(type="result", subtype="success", is_error=True, result="You've hit your session limit")
elif mode == "login":
    out(type="result", subtype="success", is_error=True, result="Not logged in · Please run /login")
elif mode == "hang":
    sys.stdin.read()
elif mode == "retry":  # it can't get through, and says so before each new try
    for n in range(1, 11):
        out(type="system", subtype="api_retry", attempt=n, max_retries=10, retry_delay_ms=500, error_status=None, error=os.environ.get("FAKE_ERROR", "unknown"))
        time.sleep(0.1)
    sys.stdin.read()
elif mode == "asks":  # may I use these tools?
    if os.environ.get("MCP_CONNECTION_NONBLOCKING") != "false":
        sys.exit("the connectors aren't there yet")
    answers = []
    for n, tool in enumerate(("mcp__claude_ai_Spotify__query_catalog", "Bash")):
        out(type="control_request", request_id=f"r{n}", request={"subtype": "can_use_tool", "tool_name": tool, "input": {"n": n}})
        answers.append(json.loads(sys.stdin.readline())["response"])
    out(type="result", subtype="success", is_error=False, result="", structured_output={"answers": answers})
elif isinstance(prompt, list):  # with pictures: say what arrived
    out(type="result", subtype="success", is_error=False, result=" ".join(
        f"{b['type']}:{len(b['source']['data'])}" if b["type"] == "image" else b["text"] for b in prompt))
elif "--json-schema" in sys.argv:
    out(type="result", subtype="success", is_error=False, result="Done", structured_output={"route": "writing"})
else:
    for piece in ("Good ", "evening."):
        out(type="stream_event", event={"type": "content_block_delta", "delta": {"type": "text_delta", "text": piece}})
    out(type="rate_limit_event", rate_limit_info={"status": "allowed", "unifiedWindows": {
        "five_hour": {"utilization": 0.5, "resetsAt": 4070908800}}})
    out(type="result", subtype="success", is_error=False, result="Good evening.")
