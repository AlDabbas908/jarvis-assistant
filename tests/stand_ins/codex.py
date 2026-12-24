"""Stands in for `codex app-server` in live_start.py: signed in, and good evening is all it says."""
import json
import sys


def send(**msg):
    print(json.dumps(msg), flush=True)


if "app-server" not in sys.argv:
    sys.exit("only app-server is stood in for")
threads = 0
for line in sys.stdin:
    m = json.loads(line)
    what, p = m.get("method"), m.get("params") or {}
    if what == "thread/start":
        threads += 1
        send(id=m["id"], result={"thread": {"id": f"thread-{threads}"}})
    elif what == "turn/start":
        where = {"threadId": p["threadId"]}
        text = '{"route": "chat"}' if "outputSchema" in p else "Good evening."
        send(id=m["id"], result={"turn": {"id": "turn-1", "status": "inProgress"}})
        send(method="item/completed", params={**where, "item": {"type": "agentMessage", "id": "a1", "text": text}})
        send(method="turn/completed", params={**where, "turn": {"id": "turn-1", "status": "completed"}})
    elif "id" in m:
        send(id=m["id"], result={})
