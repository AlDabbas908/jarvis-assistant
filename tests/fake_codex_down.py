"""Stands in for `codex app-server` while ChatGPT can't be reached: `python fake_codex_down.py retry|silent|slow <file>`.
What it was told to stop is written to the file."""
import json
import sys
import time
from pathlib import Path

mode, stopped = sys.argv[1], Path(sys.argv[2])


def send(**m):
    print(json.dumps(m), flush=True)


for line in sys.stdin:
    m = json.loads(line)
    rid, method = m.get("id"), m.get("method")
    if method == "initialize":
        send(id=rid, result={})
    elif method == "config/read":
        send(id=rid, result={"config": {}})
    elif method == "thread/start":
        send(id=rid, result={"thread": {"id": "t1"}})
    elif method == "turn/start":
        send(id=rid, result={"turn": {"id": "u1"}})
        question = {"type": "userMessage", "id": "q"}
        send(method="item/started", params={"threadId": "t1", "item": question})
        send(method="item/completed", params={"threadId": "t1", "item": question})
        if mode == "retry":
            for _ in range(6):
                send(method="error", params={"threadId": "t1", "turnId": "u1", "willRetry": True, "error": {"message": "Reconnecting... waiting for network"}})
                time.sleep(0.1)
        elif mode == "slow":  # it has begun, and takes its time
            send(method="item/started", params={"threadId": "t1", "item": {"type": "reasoning", "id": "r"}})
            time.sleep(1)
            send(method="item/completed", params={"threadId": "t1", "item": {"type": "agentMessage", "id": "a", "text": "Forty two."}})
            send(method="turn/completed", params={"threadId": "t1", "turn": {"id": "u1", "status": "completed"}})
    elif method == "turn/interrupt":
        stopped.write_text(m["params"]["turnId"])
        send(id=rid, result={})
    elif rid is not None:
        send(id=rid, result={})
