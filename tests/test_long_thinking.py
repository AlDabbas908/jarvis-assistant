"""A long think: what is shown of it, a way to stop it, and what is shown when it fails (working_on.py, going_on.Alone, main.py)."""
import os
import queue
import sys
import threading
import time
from pathlib import Path

import pytest

from jarvis import main as jmain
from jarvis import working_on
from jarvis.brain import Brain
from jarvis.codex_backend import CodexError
from jarvis.config import load_config
from jarvis.going_on import Alone, WentOn
from jarvis.personality import CALLED_OFF, UNDERSTOOD

from test_actions import runner
from test_convlog import Ask
from test_voice_loop import Voice


class Bus:
    def __init__(self):
        self.sent = []

    def publish(self, event, **data):
        self.sent.append((event, data))

    def of(self, event):
        return [d for e, d in self.sent if e == event]


def asked(ask, source="typed", text="tell me about the history of rome"):
    brain, speaker, bus = Brain(load_config(), ask=ask, actions=runner()), Voice(), Bus()
    speaker.speaking = threading.Event()
    ask.brain, ask.bus = brain, bus
    return brain, speaker, bus, jmain.respond(brain, speaker, text, bus, source=source)


class While(Ask):
    """A model during whose answer something happens."""
    streams = True

    def __init__(self, during, answer="Rome began as a village."):
        super().__init__(answer)
        self.during = during

    def __call__(self, prompt, **kw):
        if "output_schema" not in kw:
            self.during(self)
        return super().__call__(prompt, **kw)


# ---------- in his words ----------
@pytest.mark.parametrize("method,item,line", [
    ("item/started", {"type": "reasoning"}, "Working it out"), ("item/started", {"type": "webSearch", "query": ""}, "Searching the web"),
    ("item/completed", {"type": "webSearch", "query": "bus to  Aqaba"}, "Looking up “bus to Aqaba”"), ("item/completed", {"type": "webSearch"}, None),
    ("item/started", {"type": "agentMessage"}, "Writing the answer"), ("item/started", {"type": "agentMessage", "phase": "commentary"}, None),
    ("item/completed", {"type": "reasoning"}, None), ("item/started", {"type": "mcpToolCall", "server": "Gmail"}, "Using Gmail"), ("item/started", {"type": "somethingNew"}, None)])
def test_what_chatgpt_does(method, item, line):
    told = []
    with working_on.heard_by(told.append):
        working_on.codex(method, item)
    assert told == ([line] if line else [])


@pytest.mark.parametrize("block,line", [
    ({"type": "tool_use", "name": "WebSearch", "input": {"query": "bus to Aqaba"}}, "Looking up “bus to Aqaba”"),
    ({"type": "tool_use", "name": "WebFetch", "input": {"url": "https://www.jett.example/prices?x=1"}}, "Reading jett.example"),
    ({"type": "tool_use", "name": "WebFetch", "input": {"url": "http://[bad"}}, "Reading a page"), ({"type": "tool_use", "name": "Read", "input": None}, "Reading a file"),
    ({"type": "tool_use", "name": "Unknown"}, None), ({"type": "text", "text": "hello"}, None)])
def test_what_claude_does(block, line):
    told = []
    with working_on.heard_by(told.append):
        working_on.claude({"type": "assistant", "message": {"content": [block]}})
    assert told == ([line] if line else [])


def test_a_long_search_is_cut_and_nobody_need_listen():
    told = []
    working_on.say("to nobody")
    with working_on.heard_by(told.append):
        working_on.codex("item/completed", {"type": "webSearch", "query": "word " * 40})
        thread = threading.Thread(target=working_on.say, args=("in the background",))
        thread.start(); thread.join()
    working_on.say("afterwards")
    assert len(told) == 1 and told[0].endswith("…”") and len(told[0]) < 80


def test_the_screen_hears_what_is_done_for_the_answer():
    _, speaker, bus, _ = asked(While(lambda it: (working_on.say("Working it out"), working_on.say("Working it out"), working_on.trouble("ChatGPT"))))
    told = [d["text"] for d in bus.of("doing")]  # what came before he waited for it is told by its last line alone
    assert told[-1] == "ChatGPT isn't answering. Trying again" and len(told) == len(set(told))
    assert any("village" in s for s in speaker.said)


# ---------- stopping it ----------
@pytest.mark.parametrize("source", ["typed", "voice", "phone"])
def test_a_click_on_stop_ends_it_without_an_answer(source):
    def stop(it):
        assert it.bus.of("state")[-1]["stop"]  # the button is there
        if source == "phone":
            assert jmain._leave_phones(it.brain)
        else:
            assert jmain.handle_command("stop", "stop", it.brain, Voice(), it.bus, source="typed")
    brain, speaker, bus, entry = asked(While(stop), source)
    assert entry["left"] and not any("village" in s for s in speaker.said) and not brain.history
    assert any(line.format(user="sir") in s for s in speaker.said for line in CALLED_OFF + UNDERSTOOD)  # "Very good, sir." may come out as another of the second
    assert bus.of("state")[-1]["state"] == "idle" and brain.asked_now is None and brain.rounds.now is None


def test_the_phone_does_not_stop_what_the_computer_asked():
    left = []
    _, speaker, _, _ = asked(While(lambda it: left.append(jmain._leave_phones(it.brain))))
    assert left == [False] and any("village" in s for s in speaker.said)


def test_what_is_done_already_can_not_be_left():
    it = Alone()
    assert not it.leave()  # no model has been asked, so it is being done
    it.thinks = True
    it.settle()
    assert not it.open and not it.leave()
    it.check()
    it = Alone()
    it.thinks = True
    assert it.leave() and it.leave()  # pressed twice
    for go_on in (it.check, it.settle, it.doing):
        with pytest.raises(WentOn):
            go_on()


# ---------- and the model with it ----------
def leaves_after(seconds, ask):
    """What `ask` raises when whoever waits for it leaves then, and how long it took."""
    waiting, began = working_on.Waiting(), time.monotonic()
    threading.Timer(seconds, waiting.leave).start()
    with working_on.heard_by(waiting), pytest.raises(CodexError) as e:
        ask()
    return e.value, time.monotonic() - began


def test_claude_is_ended(tmp_path, monkeypatch):
    from jarvis.claude_backend import ClaudeCode

    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.setenv("FAKE_CLAUDE", "hang")
    monkeypatch.setattr("jarvis.claude_backend.find_claude", lambda command="claude": sys.executable)
    started, start = [], ClaudeCode._start

    def with_fake(self, args, *a, **k):
        started.append(start(self, (str(Path(__file__).with_name("fake_claude.py")), *args), *a, **k))
        return started[-1]
    monkeypatch.setattr(ClaudeCode, "_start", with_fake)
    it = ClaudeCode(workdir=tmp_path)
    e, took = leaves_after(0.5, lambda: it("think hard", model="opus"))
    assert e.kind == "left" and took < 5 and started[0].proc.poll() is not None
    it.close()


def test_chatgpt_is_told_to_end_its_turn(tmp_path):
    from jarvis.codex_server import AppServer

    server, told = AppServer.__new__(AppServer), []
    server._start_thread = lambda *a, **k: {"thread": {"id": "t"}}
    server.subscribe, server.unsubscribe = lambda tid: queue.Queue(), lambda tid: None
    server.call = lambda method, params, timeout=0: told.append((method, params)) or {"turn": {"id": "u"}}
    e, took = leaves_after(0.2, lambda: server.ask("think hard", model="m", effort="high", sandbox="read-only", workdir=tmp_path, timeout=60))
    assert e.kind == "left" and took < 2 and told[-1] == ("turn/interrupt", {"threadId": "t", "turnId": "u"})


def test_so_is_codex_without_its_server():
    from jarvis.codex_backend import _run

    waiting, began = working_on.Waiting(), time.monotonic()
    threading.Timer(0.3, waiting.leave).start()
    with working_on.heard_by(waiting):
        _run([sys.executable, "-c", "import time; time.sleep(30)"], "", timeout=60, env=dict(os.environ))
        assert working_on.left() and time.monotonic() - began < 5
    assert not working_on.left()


def test_the_other_service_is_not_asked_instead_and_nothing_is_wrong_with_the_first():
    waiting = working_on.Waiting()

    def codex(prompt, **kw):
        waiting.leave()
        raise CodexError("ended", "down")
    brain = Brain(load_config(), ask=codex, actions=runner())
    route = brain.cfg.routes["chat"]
    asked_claude = []
    brain.services.claude = lambda *a, **k: asked_claude.append(1) or "x"
    with working_on.heard_by(waiting):
        for _ in range(2):  # and nothing more is begun
            with pytest.raises(CodexError):
                brain.services.ask(route, brain.services.options(route)["ChatGPT"], "hello")
    assert not asked_claude and not brain.services.trouble and not brain.services._resting


def test_leaving_ends_every_answer_that_was_begun():
    seen = []

    def stop(it):
        seen.extend(it.brain.asked_now.jobs)
        it.brain.asked_now.leave()
    asked(While(stop))
    assert seen and all(j.waiting.gone for j in seen)


def test_a_plan_written_ahead_is_told_of_and_ended_too():
    going_on, end = threading.Event(), threading.Event()

    def ask(prompt, **kw):
        with working_on.until_left(end.set):
            working_on.say("Working it out")
            going_on.set()
            end.wait(5)
        raise CodexError("ended", "left")
    brain = Brain(load_config(), ask=ask, actions=runner())
    brain.plan_ahead("open Spotify on my headset and then find the thing from yesterday", wanted=True)
    ahead, told = brain._ahead, []
    assert going_on.wait(5)
    waiting = working_on.Waiting(told.append)
    threading.Timer(0.1, waiting.leave).start()
    with working_on.heard_by(waiting), pytest.raises(CodexError):
        ahead.answer()
    assert end.is_set() and told == ["Working it out"]
    brain.plan_ahead("open Spotify on my headset and then find the thing from yesterday", wanted=True)
    ahead = brain._ahead
    brain.drop_ahead()
    assert ahead.waiting.gone and brain._ahead is None


# ---------- when it fails ----------
def test_a_failure_says_what_to_do_about_it():
    _, speaker, bus, _ = asked(Ask(CodexError("gpt-x took longer than 180 seconds", "timeout")))
    (said,) = bus.of("error")
    assert said["said"] in " ".join(speaker.said) and said["next"] == "try again" and "180" in said["message"]
    assert "180" not in said["said"] and "gpt-x" not in said["message"]
    assert "too long" in said["said"] and "Try one part" in said["said"]


@pytest.mark.parametrize("kind,installed,button", [("timeout", False, "try again"), ("model", False, ""), ("login", True, "run your setup"), ("login", False, "try again")])
def test_the_button_under_it(monkeypatch, kind, installed, button):
    from jarvis import release

    monkeypatch.setattr(release, "installed", lambda: installed)
    assert jmain.what_next(CodexError("x", kind)) == button
    assert jmain.what_next(ValueError("a bug")) == "try again"
