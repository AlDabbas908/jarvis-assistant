"""Stands in for `codex app-server` in a plugin job (codex_plugins.py): asks to read, then to send, then says what it was told."""
import json
import sys


def send(**m):
    print(json.dumps(m), flush=True)


def permission(rid, tool, read, **params):
    send(id=rid, method="mcpServer/elicitation/request", params={"threadId": "t1", "turnId": "u1", "serverName": "codex_apps", "mode": "form", "message": "Allow?", "_meta": {
        "codex_approval_kind": "mcp_tool_call", "connector_name": "Gmail", "tool_title": tool, "tool_name": f"gmail.{tool}", "tool_params": params,
        "tool_annotations": {"readOnlyHint": read}}, "requestedSchema": {"type": "object", "properties": {}}})


def receipt_result(tool, data):
    item = {"type": "mcpToolCall", "server": "codex_apps", "tool": "gmail_" + tool, "result": {"content": [{"type": "text", "text": json.dumps(data)}]}, "status": "completed"}
    send(method="item/completed", params={"threadId": "t1", "item": item})


got = {}
for line in sys.stdin:
    m = json.loads(line)
    rid, method, p = m.get("id"), m.get("method"), m.get("params") or {}
    if method == "initialize":
        send(id=rid, result={})
    elif method == "config/read":
        send(id=rid, result={"config": {"mcp_servers": {"elsewhere": {}}}})
    elif method == "plugin/installed":
        send(id=rid, result={"marketplaces": [{"name": "openai-curated-remote", "plugins": [
            {"id": "gmail@openai-curated-remote", "installed": True, "enabled": True, "availability": "AVAILABLE", "interface": {"displayName": "Gmail"}},
            {"id": "off@openai-curated-remote", "installed": True, "enabled": False, "availability": "AVAILABLE", "interface": {"displayName": "Off"}}]}]})
    elif method in ("thread/start", "thread/resume"):
        got["start"] = [method, p]
        send(id=rid, result={"thread": {"id": "t1"}})
    elif method == "turn/start":
        got["turn"] = p
        send(id=rid, result={"turn": {"id": "u1"}})
        if "receipts" in p.get("outputSchema", {}).get("properties", {}):
            permission(950, "get_profile", True)
            continue
        permission(900, "search_messages", True, query="is:unread")
    elif rid == 950:
        receipt_result("get_profile", {"email": "me@example.com"})
        query = next(s for s in got["turn"]["input"][0]["text"].splitlines() if s.startswith("after:"))
        permission(951, "search_emails", True, query=query, max_results=60)
    elif rid == 951:
        receipt_result("search_emails", {"emails": [{"id": "a"}]})
        permission(952, "read_attachment", True, message_id="a")
    elif rid == 952:
        permission(953, "read_email", True, message_id="a")
    elif rid == 953:
        receipt_result("read_email", {"id": "a", "from_": "Example Store <shop@example.com>", "to": ["me@example.com"],
                                      "received": "2026-12-18T10:00", "subject": "Your receipt", "body": "Total USD 12.50"})
        permission(954, "send_email", False)
    elif rid == 954:
        receipt = {"id": "a", "shop": "Example Store", "mine": True, "kind": "receipt", "category": "home", "suspicious": False,
                   "currency": "USD", "amount": "12.50", "order_number": "", "asks": "nothing", "date": ""}
        text = json.dumps({"account": "me@example.com", "reached": True, "receipts": [receipt]})
        send(method="item/completed", params={"threadId": "t1", "item": {"type": "agentMessage", "id": "a", "text": text}})
        send(method="turn/completed", params={"threadId": "t1", "turn": {"id": "u1", "status": "completed"}})
        got = {}
    elif method == "turn/steer":
        got["steer"] = p
        send(id=rid, result={"turnId": "u1"})
        done = True
    elif method == "thread/unsubscribe":
        send(id=rid, result={})
    elif rid == 900:
        got["read"] = m["result"]["action"]
        permission(901, "send_email", False, to="omar@example.com", subject="Hello")
    elif rid == 901:
        got["send"] = m["result"]["action"]
    looking = "start" in got and got["start"][1].get("sandbox") == "read-only"  # nobody is asked, so nothing is said instead of a yes
    if ("send" in got and (got["send"] == "accept" or looking)) or "steer" in got:
        text = json.dumps(got)
        send(method="item/completed", params={"threadId": "t1", "item": {"type": "agentMessage", "id": "a", "text": text}})
        send(method="turn/completed", params={"threadId": "t1", "turn": {"id": "u1", "status": "completed"}})
        got = {}
