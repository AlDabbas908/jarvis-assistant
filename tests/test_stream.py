"""Warm Codex app server, streamed answers and speaking the first sentence early."""
import json
import sys
import threading
import time

import psutil
import pytest
from conftest import on_a_busy_computer

from jarvis import main as jmain
from jarvis.brain import Brain
from jarvis.codex_backend import CodexError, run_codex
from jarvis.codex_server import CodexServer
from jarvis.config import load_config
from jarvis.router import Decision
from jarvis.stream import SpeechStream

CFG = load_config()

# A stand-in for `codex app-server`: the JSON-RPC calls Jarvis makes, answered the way
# codex-cli 0.179.0 answers them, with the reply streamed as deltas.
FAKE_SERVER = r'''#!/usr/bin/env python3
import json, sys, time
log = open(sys.argv[0] + ".log", "a")
def send(o): sys.stdout.write(json.dumps(o) + "\n"); sys.stdout.flush()
threads = {}
for line in sys.stdin:
    m = json.loads(line); log.write(line); log.flush()
    meth, p = m.get("method"), m.get("params") or {}
    if meth == "initialize":
        send({"id": m["id"], "result": {"userAgent": "fake"}})
    elif meth == "config/read":
        send({"id": m["id"], "result": {"config": {"mcp_servers": {"mail": {}}}}})
    elif meth == "thread/start":
        tid = "0190aaaa-0000-7000-8000-%012d" % (len(threads) + 1)
        threads[tid] = p
        send({"id": m["id"], "result": {"thread": {"id": tid}}})
    elif meth == "turn/start":
        tid = p["threadId"]; tier = threads[tid].get("serviceTier")
        send({"id": m["id"], "result": {"turn": {"id": "turn-1", "status": "inProgress"}}})
        if tier == "fast" and "nofast" in sys.argv[0]:
            send({"method": "turn/completed", "params": {"threadId": tid, "turn": {"id": "turn-1",
                  "status": "failed", "error": {"message": "service tier fast is not available"}}}})
            continue
        text = p["input"][0]["text"].split("SAY:")[-1].strip()
        send({"method": "item/started", "params": {"threadId": tid, "item": {"type": "agentMessage", "id": "c1", "text": "", "phase": "commentary"}}})
        send({"method": "item/agentMessage/delta", "params": {"threadId": tid, "turnId": "turn-1", "itemId": "c1", "delta": "Thinking about it."}})
        send({"method": "item/started", "params": {"threadId": tid, "item": {"type": "agentMessage", "id": "a1", "text": ""}}})
        for i in range(0, len(text), 7):
            send({"method": "item/agentMessage/delta", "params": {"threadId": tid, "turnId": "turn-1", "itemId": "a1", "delta": text[i:i + 7]}})
            time.sleep(0.01)
        send({"method": "item/completed", "params": {"threadId": tid, "item": {"type": "agentMessage", "id": "a1", "text": text}}})
        send({"method": "turn/completed", "params": {"threadId": tid, "turn": {"id": "turn-1", "status": "completed"}}})
    elif "id" in m:
        send({"id": m["id"], "result": {}})
'''

posix_only = pytest.mark.skipif(sys.platform == "win32", reason="fake CLI uses a shebang script")


def fake_codex(tmp_path, name="codex"):
    exe = tmp_path / name
    exe.write_text(FAKE_SERVER)
    exe.chmod(0o755)
    return exe


def sent(exe):
    return [json.loads(line) for line in open(str(exe) + ".log")]


@posix_only
def test_app_server_streams_and_returns_the_answer(tmp_path):
    exe = fake_codex(tmp_path)
    ask = CodexServer(workdir=tmp_path / "ws", command=str(exe), timeout=20)
    pieces = []
    try:
        got = ask("persona... SAY: Canberra, sir. It was a compromise.", model="gpt-6.2-sol", effort="low",
                  sandbox="read-only", service_tier="fast", on_text=pieces.append)
        again = ask("SAY: Second answer.", model="gpt-6-luna", effort="low")  # same warm process
    finally:
        ask.close()
    assert got == "Canberra, sir. It was a compromise."
    assert "".join(pieces) == got  # commentary ("Thinking about it.") is not part of the answer
    assert again == "Second answer." and ask.last_path == "server"
    calls = sent(exe)
    assert [c["method"] for c in calls].count("initialize") == 1
    start = next(c["params"] for c in calls if c["method"] == "thread/start")
    assert all(c["params"]["config"]["mcp_servers.mail.enabled"] is False for c in calls if c["method"] == "thread/start")
    assert start["model"] == "gpt-6.2-sol" and start["sandbox"] == "read-only"
    assert start["serviceTier"] == "fast" and start["ephemeral"] is True and start["approvalPolicy"] == "never"
    turn = next(c["params"] for c in calls if c["method"] == "turn/start")
    assert turn["effort"] == "low"


@posix_only
def test_app_server_retries_without_fast_mode_when_refused(tmp_path):
    exe = fake_codex(tmp_path, "codex-nofast")
    ask = CodexServer(workdir=tmp_path / "ws", command=str(exe), timeout=20)
    try:
        assert ask("SAY: Standard speed.", model="gpt-6-luna", effort="low", service_tier="fast") == "Standard speed."
    finally:
        ask.close()
    tiers = [c["params"].get("serviceTier") for c in sent(exe) if c["method"] == "thread/start"]
    assert tiers == ["fast", None]


@posix_only
def test_an_app_server_that_would_not_start_is_not_left_running(tmp_path):
    exe = tmp_path / "codex"
    exe.write_text(FAKE_SERVER.replace('"result": {"userAgent": "fake"}', '"error": {"message": "not now"}').replace("threads = {}", "log.write(str(__import__('os').getpid())); log.flush()"))
    exe.chmod(0o755)
    ask = CodexServer(workdir=tmp_path / "ws", command=str(exe), fallback=lambda prompt, **kw: "From exec.")
    assert ask("hi", model="m") == "From exec."
    pid = int((tmp_path / "codex.log").read_text().split("{")[0])
    assert not psutil.pid_exists(pid)


@posix_only
@pytest.mark.parametrize("ending", ["sys.exit()", """send({"method": "turn/completed", "params": {"threadId": tid, "turn": {"id": "turn-1", "status": "failed", "error": {"message": "it broke"}}}}); continue"""],
                         ids=["it stopped", "it failed"])
def test_a_job_on_files_that_had_begun_is_not_done_over(tmp_path, ending):
    exe, again = tmp_path / "codex", []
    work = """send({"method": "item/started", "params": {"threadId": tid, "item": {"type": "commandExecution", "id": "x1"}}}); """
    exe.write_text(FAKE_SERVER.replace('text = p["input"]', work + ending + '\n        text = p["input"]'))
    exe.chmod(0o755)
    ask = CodexServer(workdir=tmp_path / "ws", command=str(exe), timeout=20, fallback=lambda prompt, **kw: again.append(prompt) or "Done.")
    try:
        with pytest.raises(CodexError) as e:
            ask("add a line to the list", model="m", effort="high", sandbox="workspace-write", service_tier="fast")
    finally:
        ask.close()
    assert e.value.begun  # so it doesn't go to the other service either
    assert not again and [c["method"] for c in sent(exe)].count("turn/start") == 1


def test_falls_back_to_codex_exec_when_the_app_server_is_missing(tmp_path):
    calls = []

    def exec_fallback(prompt, **kw):
        calls.append(kw)
        return "From exec."

    ask = CodexServer(workdir=tmp_path, command=str(tmp_path / "no-such-codex"), fallback=exec_fallback)
    pieces = []
    assert ask("hi", model="gpt-6-luna", effort="low", on_text=pieces.append) == "From exec."
    assert pieces == ["From exec."] and ask.last_path == "exec"
    assert calls[0]["model"] == "gpt-6-luna" and "on_text" not in calls[0]


def collect(stream):
    out = []
    t = threading.Thread(target=lambda: out.extend(stream), daemon=True)
    t.start()
    return out, t


def test_speech_stream_releases_sentences_as_they_finish():
    s = SpeechStream()
    out, t = collect(s)
    for piece in ["Canberra", ", sir. It was ", "chosen as a com"]:
        s.feed(piece)
    time.sleep(0.05)
    assert out == ["Canberra, sir."]  # spoken before the model has finished
    s.feed("promise between Sydney and Melbourne. Tidy")
    s.feed(" solution.")
    s.close()
    t.join(2)
    assert out == ["Canberra, sir.", "It was chosen as a compromise between Sydney and Melbourne.", "Tidy solution."]


def test_speech_stream_never_reads_code_or_list_numbers_early():
    s = SpeechStream()
    out, t = collect(s)
    s.feed("Here is the script, sir. It is short.\n```python\nprint('hi. there')\n```\nRun it. ")
    s.feed("1. Open a terminal. ")
    time.sleep(0.05)
    assert out == ["Here is the script, sir."]
    s.close()
    t.join(2)
    rest = " ".join(out[1:])
    assert "print" not in rest and "code is on screen" in rest and "Open a terminal" in rest


def test_abandoned_stream_drops_the_unspoken_part():
    s = SpeechStream()
    out, t = collect(s)
    s.feed("First sentence here. Half a sec")
    s.abandon()
    s.close()
    t.join(2)
    assert out == ["First sentence here."]


class StreamingAsk:
    """Fake CodexServer: writes the answer in pieces, slowly."""
    streams = True

    def __init__(self, answer):
        self.answer, self.calls = answer, []

    def __call__(self, prompt, on_text=None, **kw):
        self.calls.append(kw)
        if "output_schema" in kw:
            return '{"route": "chat", "reason": "x"}'
        for word in self.answer.split(" "):
            if on_text:
                on_text(word + " ")
            time.sleep(0.03)
        return self.answer


def test_which_routes_stream():
    brain = Brain(CFG, ask=StreamingAsk("x"), actions=None)
    assert brain.can_stream(Decision("chat", ""))
    assert brain.can_stream(Decision("reasoning", ""))
    assert not brain.can_stream(Decision("coding", ""))  # may run tools: progress notes in its text
    assert not Brain(CFG, ask=lambda *a, **k: "x", actions=None).can_stream(Decision("chat", ""))


@on_a_busy_computer
def test_jarvis_starts_speaking_before_the_answer_is_complete():
    answer = ("Canberra, sir. It was chosen in 1908 as a compromise between Sydney and Melbourne, "
              "neither of which would let the other win.")
    brain = Brain(CFG, ask=StreamingAsk(answer), actions=None)
    t0 = time.perf_counter()
    heard = []

    class Speaker:
        def say(self, text):
            for piece in ([text] if isinstance(text, str) else text):
                heard.append((round(time.perf_counter() - t0, 2), piece))

    events = []

    class Bus:
        state = "idle"

        def publish(self, event, **data):
            events.append((event, data))

    jmain.respond(brain, Speaker(), "explain why canberra became the capital of australia", Bus())
    first_at, first = heard[0]
    assert first == "Canberra, sir." and first_at < 0.3  # the whole answer takes ~0.6 s to write
    assert " ".join(p for _, p in heard) == answer
    assert any(e == "partial" for e, _ in events)
    assert [d for e, d in events if e == "reply"][0]["text"] == answer
    assert brain.history[-1][1] == answer


class RoutedAsk(StreamingAsk):
    """The router takes a while and picks `route`; answers say which model wrote them."""

    def __init__(self, route, router_secs=0.3):
        super().__init__("")
        self.route, self.router_secs = route, router_secs

    def __call__(self, prompt, on_text=None, **kw):
        self.calls.append(kw)
        if "output_schema" in kw:
            time.sleep(self.router_secs)
            return json.dumps({"route": self.route, "reason": "x"})
        said = f"Answer from {kw['model']}. Done."
        if on_text:
            on_text(said)
        return said


class Quiet:
    def say(self, text):
        for _ in ([text] if isinstance(text, str) else text):
            pass


UNCLEAR = "who was the very first person to ever walk on the moon back then"  # 13 words, no route signals


def test_answer_starts_while_the_router_decides_and_is_used_when_it_picks_chat():
    ask = RoutedAsk("chat")
    brain = Brain(CFG, ask=ask, actions=None)
    assert brain.local_route(UNCLEAR) is None  # needs the router model
    t = time.perf_counter()
    jmain.respond(brain, Quiet(), UNCLEAR)
    took = time.perf_counter() - t
    answers = [c for c in ask.calls if "output_schema" not in c]
    assert len(answers) == 1 and answers[0]["model"] == CFG.routes["chat"].model
    assert brain.history[-1] == (UNCLEAR, f"Answer from {CFG.routes['chat'].model}. Done.")
    assert took < 0.3 + 0.25  # router time, not router time plus answer time


def test_early_answer_is_dropped_when_the_router_picks_another_route():
    ask = RoutedAsk("reasoning")
    brain = Brain(CFG, ask=ask, actions=None)
    jmain.respond(brain, Quiet(), UNCLEAR)
    time.sleep(0.05)
    models = [c["model"] for c in ask.calls if "output_schema" not in c]
    assert set(models) == {CFG.routes["chat"].model, CFG.routes["reasoning"].model}
    assert list(brain.history) == [(UNCLEAR, f"Answer from {CFG.routes['reasoning'].model}. Done.")]


@posix_only
def test_two_requests_at_once_keep_their_answers_apart(tmp_path):
    ask = CodexServer(workdir=tmp_path / "ws", command=str(fake_codex(tmp_path)), timeout=20)
    got, pieces = {}, {i: [] for i in range(4)}

    def one(i):
        got[i] = ask(f"SAY: Answer number {i} for this one.", model="gpt-6-luna", on_text=pieces[i].append)

    try:
        threads = [threading.Thread(target=one, args=(i,)) for i in range(4)]
        [t.start() for t in threads]
        [t.join(20) for t in threads]
    finally:
        ask.close()
    for i in range(4):
        assert got[i] == "".join(pieces[i]) == f"Answer number {i} for this one."


@posix_only
def test_images_go_to_the_model_with_the_prompt(tmp_path):
    exe = fake_codex(tmp_path)
    ask = CodexServer(workdir=tmp_path / "ws", command=str(exe), timeout=20)
    try:
        ask("SAY: A window.", model="gpt-6.2-sol", images=[tmp_path / "screen.png"])
    finally:
        ask.close()
    turn = next(c["params"] for c in sent(exe) if c["method"] == "turn/start")
    assert [i["type"] for i in turn["input"]] == ["text", "localImage"]
    assert turn["input"][1]["path"] == str((tmp_path / "screen.png").resolve())


def test_images_reach_the_exec_fallback(tmp_path):
    calls = []
    ask = CodexServer(workdir=tmp_path, command=str(tmp_path / "no-such-codex"),
                      fallback=lambda prompt, **kw: calls.append(kw) or "ok")
    ask("look", model="m", images=["a.png"])
    ask("no picture", model="m")
    assert calls[0]["images"] == ["a.png"] and "images" not in calls[1]


@posix_only
def test_codex_that_took_too_long_does_not_work_on(tmp_path):
    exe = tmp_path / "codex"  # what npm installs is a script that starts the real one
    exe.write_text("#!/bin/sh\nsh -c 'sleep 2; echo changed > \"$0\"' " + str(tmp_path / "file.txt") + "\n")
    exe.chmod(0o755)
    t = time.monotonic()
    with pytest.raises(CodexError) as e:
        run_codex("change the file", model="m", sandbox="workspace-write", workdir=tmp_path / "ws", command=str(exe), timeout=1)
    assert e.value.kind == "timeout" and time.monotonic() - t < 1.9
    time.sleep(1.5)
    assert not (tmp_path / "file.txt").exists()
