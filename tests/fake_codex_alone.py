"""Stands in for `codex app-server` in a thread with only Jarvis's tools (codex_worker.py). FAKE_CODEX says what it does wrong, if anything."""
import json
import os
import sys

how = os.environ.get("FAKE_CODEX", "")
if os.environ.get("FAKE_PID"):
    open(os.environ["FAKE_PID"], "w").write(str(os.getpid()))


def send(**m):
    print(json.dumps(m), flush=True)


def ask(rid, tool, call="c1", thread="t1", **given):
    send(id=rid, method="item/tool/call", params={"threadId": thread, "turnId": "u1", "callId": call, "tool": tool, "arguments": given})


def over(answer):
    send(method="item/completed", params={"threadId": "t1", "item": {"type": "agentMessage", "id": "m", "text": json.dumps(answer)}})
    send(method="turn/completed", params={"threadId": "t1", "turn": {"status": "completed"}})


said = []
for line in sys.stdin:
    m = json.loads(line)
    rid, method, p = m.get("id"), m.get("method"), m.get("params") or {}
    if method == "initialize":
        send(id=rid, result={})
        able = p.get("capabilities")
    elif method == "thread/start":
        start = p
        if how == "refuses":
            send(id=rid, error={"code": -32600, "message": "thread/start.isolatedDynamicTools requires experimentalApi capability"})
            continue
        kind = {} if how == "old" else {"isolatedDynamicTools": True}
        send(id=rid, result={"thread": {"id": "t1", "ephemeral": True}, "sandbox": {"type": "dangerFullAccess" if how == "open" else "readOnly", "networkAccess": False},
                             "instructionSources": ["/x/AGENTS.md"] if how == "told" else [], **kind})
    elif method == "turn/start":
        turn = p
        send(id=rid, result={"turn": {"id": "u1"}})
        if how == "shell":
            send(method="item/started", params={"threadId": "t1", "item": {"type": "commandExecution", "id": "x", "command": "rm"}})
        elif how == "leave":
            send(id=77, method="item/commandExecution/requestApproval", params={"threadId": "t1"})
            over({"say": "done"})  # and ends as if nothing was the matter
        elif how == "limit":
            send(method="turn/completed", params={"threadId": "t1", "turn": {"status": "failed", "error": {"message": "You've hit your usage limit."}}})
        elif how == "quiet":
            ask(901, "look", what="a")
        else:
            send(method="item/started", params={"threadId": "t1", "item": {"type": "dynamicToolCall", "id": "d1", "tool": "read_file", "arguments": {"path": "~/notes.md"}}})
            ask(901, "look", what="a")
            ask(902, "shell", "c2", command="touch x")
            ask(903, "look", "c1", what="again")            # the same call once more
            ask(904, "look", "c3", thread="t2", what="b")   # from a thread that isn't his
    elif rid in (901, 902, 903, 904):
        said.append([rid, m["result"]["success"], m["result"]["contentItems"][0]["text"]])
        if len(said) == 4:
            over({"start": start, "able": able, "turn": turn, "said": sorted(said)})
