"""Faster jobs on the PC: a plan started before it is known to be wanted, and less sent along with it."""
import json
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pytest
from conftest import on_a_busy_computer
from test_actions import FakeOutlook, FakePC

from jarvis import briefing
from jarvis import main as jmain
from jarvis.actions import ActionRunner
from jarvis.actions.runner import plain
from jarvis.brain import Brain
from jarvis.codex_backend import CodexError
from jarvis.codex_server import JOB_RULES, AppServer, ServerDown
from jarvis.config import load_config
from jarvis.personality import FILLERS, pick
from jarvis.stream import SpeechStream

CFG = load_config()

UNCLEAR = "the lights in here are too much for me so sort that out for tonight"  # the router model has to be asked


class Ask:
    """ChatGPT: the router's answer after a while, the chat model's, and a plan. Keeps what each was asked."""
    streams = True

    def __init__(self, route="pc", tool="open", target="Spotify", chat="[[do]]", slow=0.25, fails=False):
        self.route, self.step, self.chat, self.slow, self.fails = route, (tool, target), chat, slow, fails
        self.plans, self.lock = [], threading.Lock()
        self.busy, self.meanwhile = [], False  # whether a plan was written while the router or the chat model was at work

    def __call__(self, prompt, on_text=None, output_schema=None, **kw):
        wants = (output_schema or {}).get("properties", {})
        what = "plan" if "actions" in wants else "decide" if output_schema is None or "route" in wants else ""
        with self.lock:
            self.busy.append(what)
            self.meanwhile |= {"plan", "decide"} <= set(self.busy)
        time.sleep(self.slow)
        with self.lock:
            self.busy.remove(what)
        if output_schema is None:
            if on_text:
                on_text(self.chat)
            return self.chat
        if "route" in output_schema["properties"]:
            return json.dumps({"route": self.route, "reason": "x"})
        if "actions" not in output_schema["properties"]:
            return "{}"
        with self.lock:
            self.plans.append(prompt)
        if self.fails:
            raise CodexError("no", "timeout")
        tool, target = self.step
        return json.dumps({"say": "Right.", "sign_as": "", "actions": [dict(tool=tool, target=target, text="", to="", subject="", count=0)]})


class Quiet:
    def __init__(self):
        self.said = []

    def say(self, text):
        self.said += [text] if isinstance(text, str) else list(text)


def make(ask):
    pc = FakePC()
    return Brain(load_config(), ask=ask, actions=ActionRunner(pc, FakeOutlook(), settle_seconds=0)), pc


def did(pc):
    return [c for c in pc.calls if c[0] == "open"]


@on_a_busy_computer
def test_the_plan_is_written_while_the_route_is_picked():
    ask = Ask(slow=0.7)
    brain, pc = make(ask)
    assert brain.local_route(UNCLEAR) is None
    jmain.respond(brain, Quiet(), UNCLEAR)
    assert ask.meanwhile  # not the router and then the plan
    assert len(ask.plans) == 1 and len(did(pc)) == 1


@on_a_busy_computer
def test_a_plan_nobody_wanted_does_nothing():
    ask = Ask(route="chat", chat="It is a bright evening, sir.")
    brain, pc = make(ask)
    jmain.respond(brain, Quiet(), UNCLEAR)
    time.sleep(0.4)
    assert len(ask.plans) == 1 and not did(pc) and not brain.actions.trace
    assert [s for s, _ in brain.history] == [UNCLEAR]
    ask.route = "pc"
    jmain.respond(brain, Quiet(), "well then put the other thing on for me before my friends all get here")
    assert len(did(pc)) == 1 and "before my friends" in ask.plans[-1]  # nor is it taken for the next one's


@on_a_busy_computer
def test_a_remark_after_a_job_is_planned_at_once():
    ask = Ask(slow=0.7)
    brain, pc = make(ask)
    jmain.respond(brain, Quiet(), "open spotify")
    assert not ask.plans  # that needed no model
    began = time.perf_counter()
    jmain.respond(brain, Quiet(), "and the other one too")
    assert time.perf_counter() - began < 0.7 * 2
    assert len(ask.plans) == 1 and len(did(pc)) == 2


@pytest.mark.parametrize("said, likely", [("up", True), ("my headset", True), ("also remove the chemistry", True), ("Alright, thanks Jarvis", False),
                                          ("okay bro", False), ("Hm.", False), ("what is entropy", False), ("Right away", False)])
def test_what_may_be_about_the_last_job(said, likely):
    brain, _ = make(Ask())
    jmain.respond(brain, Quiet(), "open spotify")
    assert brain.likely_job(said) is likely


# His own words, from the logs. The first of each pair of lists were handed over by the chat model, after two to five seconds.
@pytest.mark.parametrize("said, likely", [
    ("Drop my needle on my headset.", True), ("Well, max it out on Spotify the app.", True), ("My Music.", True), ("Hang on, can you go over it again?", True),
    ("Shaliz.", False), ("Duh", False), ("Al-Fusriem,", False), ("Alright, thanks Jarvis", False), ("what's 12 times 12", False), ("why can't you send it?", False)])
def test_what_may_be_a_job_with_none_before_it(said, likely):
    brain, _ = make(Ask())
    assert brain.likely_job(said) is likely


@on_a_busy_computer
def test_a_job_the_chat_model_hands_over_is_planned_meanwhile():
    ask = Ask(slow=0.7)
    brain, pc = make(ask)
    jmain.respond(brain, Quiet(), "Get my tunes going on my headset.")
    assert ask.meanwhile and len(ask.plans) == 1 and len(did(pc)) == 1


@on_a_busy_computer
def test_a_plan_does_not_wait_for_one_moment_sir(monkeypatch):
    """A question, so it isn't planned ahead: the chat model hands it over while he is saying "one moment"."""
    ask, began, planned = Ask(slow=0.5), time.perf_counter(), []
    brain, pc = make(ask)
    brain.cfg.raw["speed"] = {**(brain.cfg.raw.get("speed") or {}), "filler_after_seconds": 0.05}

    class Slow(Quiet):
        def say(self, text):
            super().say(text)
            if len(self.said) == 1:
                time.sleep(1.5)
                planned.append(len(ask.plans))
    jmain.respond(brain, Slow(), "what did I leave open?")
    assert planned == [1] and len(ask.plans) == 1 and len(did(pc)) == 1
    assert time.perf_counter() - began < 1.5 + 0.45


def test_a_hand_over_is_planned_early_even_when_the_allowance_runs_low():
    ask = Ask()
    brain, _ = make(ask)
    brain.services.used = lambda service, model="": 75.0
    brain.plan_ahead("what did I leave open?")
    assert brain._ahead is None
    brain.plan_ahead("what did I leave open?", wanted=True)
    first = brain._ahead
    brain.plan_ahead("what did I leave open?", wanted=True)
    assert first is not None and brain._ahead is first


# ---------- what is said while he works ----------
def test_the_line_before_a_quick_answer_is_a_short_one():
    for _ in range(60):
        line = pick(FILLERS, short=True, user="sir")
        assert len(line) <= 16 and f"~{line}" not in FILLERS


def test_nothing_is_said_in_front_of_an_answer_that_has_begun():
    speaker, stream = Quiet(), SpeechStream()
    stream.feed("Because the air in your ")
    assert stream.begun
    threading.Timer(0.2, lambda: stream.feed("ears expands, sir. And then")).start()
    assert jmain._fill_silence(stream.started.wait, CFG.routes["chat"], speaker, "sir", after=0.05, begun=lambda: stream.begun) is False
    assert not speaker.said and not stream.begun


def test_but_not_for_long(monkeypatch):
    monkeypatch.setattr(jmain, "NEARLY", 0.05)
    speaker, waits = Quiet(), []
    jmain._fill_silence(lambda t: waits.append(t) or len(waits) > 2, CFG.routes["chat"], speaker, "sir", after=0.01, begun=lambda: True)
    assert waits[:2] == [0.01, 0.05] and len(speaker.said) == 1


def test_what_is_said_on_handing_over_is_short():
    speaker = Quiet()
    for _ in range(12):
        jmain._fill_silence(lambda t: t > 1, CFG.routes["pc"], speaker, "sir", after=0.01, short=True)
    assert len(speaker.said) == 12 and all(len(line) <= 16 for line in speaker.said)


@pytest.mark.parametrize("said, does", [("Stop my music. Stop my music.", "stop my music"), ("Go fullscreen, go fullscreen!", "go fullscreen"),
                                        ("play New York, New York", "play new york, new york"), ("no, no", "no, no")])
def test_said_twice_is_asked_once(said, does):
    assert plain(said).lower() == does


def test_yo_is_only_a_greeting():
    assert plain("Yo, show me my morning briefing.") == "show me my morning briefing" and briefing.asked_for("Yo, show me my morning briefing.") == ""


def test_a_plan_made_before_something_changed_is_not_used():
    ask = Ask(slow=0)
    brain, pc = make(ask)
    brain.plan_ahead(UNCLEAR)
    brain._ahead._thread.join()
    brain.history.append(("I meant Downloads, not Spotify", "Understood."))
    ask.step = ("open", "Downloads")
    brain.answer(UNCLEAR, brain.takes_over(brain.fallback_decision()))
    assert len(ask.plans) == 2 and "I meant Downloads" in ask.plans[1]
    assert did(pc) == [("open", "x")]  # the folder


@on_a_busy_computer
def test_one_that_fails_says_so_once():
    ask, speaker = Ask(fails=True), Quiet()
    brain, pc = make(ask)
    jmain.respond(brain, speaker, UNCLEAR)
    assert "too long" in speaker.said[-1] and not did(pc) and len(ask.plans) == 1
    assert brain.failed == UNCLEAR


def test_nothing_is_planned_ahead_when_the_allowance_runs_low():
    ask = Ask()
    brain, _ = make(ask)
    brain.services.used = lambda service, model="": 75.0
    brain.plan_ahead(UNCLEAR)
    assert brain._ahead is None


def test_how_long_each_step_took_is_kept():
    brain, _ = make(Ask(slow=0))
    reply = brain.answer(UNCLEAR, brain.takes_over(brain.fallback_decision()))
    assert reply.details["plan_s"] >= 0 and reply.details["steps"][0]["s"] >= 0


# ---------- what goes to Codex with a job ----------
class Server(AppServer):
    """An app server with its calls answered here."""

    def __init__(self, refuses=False, config=None):
        self._job_config, self.refuses, self.config, self.calls = None, refuses, config, []

    def call(self, method, params, timeout=60):
        self.calls.append((method, params))
        if method == "config/read":
            if self.config is None:
                raise ServerDown("no answer")
            return {"config": self.config}
        if method == "thread/start" and self.refuses and any(k.startswith("features.") for k in params["config"]):
            raise CodexError("unknown setting")
        return {"thread": {"id": "t"}} if method == "thread/start" else {"turn": {"id": "u"}}

    def _collect(self, *a):
        return "{}"

    def subscribe(self, tid):
        return None

    def unsubscribe(self, tid):
        pass

    def starts(self):
        return [p for m, p in self.calls if m == "thread/start"]


def ask(server, tmp_path, **kw):
    return server.ask("x", **{"model": "m", "effort": "low", "sandbox": "read-only", "workdir": tmp_path, "timeout": 5, **kw})


def test_a_job_goes_without_the_users_own_set_up(tmp_path):
    s = Server(config={"mcp_servers": {"claude-bridge": {}, "odd.name": {}}})
    ask(s, tmp_path, output_schema={})
    ask(s, tmp_path, output_schema={})
    start = s.starts()[0]
    assert start["baseInstructions"] == JOB_RULES and start["config"]["features.plugins"] is False
    assert start["config"]["mcp_servers.claude-bridge.enabled"] is False and not any("odd" in k for k in start["config"])
    assert start["config"]["apps"]  # and still never their connected apps
    assert [m for m, _ in s.calls].count("config/read") == 1


def test_work_on_files_keeps_its_tools(tmp_path):
    s = Server(config={})
    ask(s, tmp_path, output_schema={}, sandbox="workspace-write")
    assert "baseInstructions" not in s.starts()[0] and list(s.starts()[0]["config"]) == ["apps"]


def test_an_answer_can_search_the_web_but_not_run_commands(tmp_path):
    """An email or a page in the question could ask for a file to be read and searched for."""
    s = Server(config={})
    ask(s, tmp_path)
    config = s.starts()[0]["config"]
    assert config["features.shell_tool"] is False and config["features.unified_exec"] is False
    assert "web_search" not in config and "baseInstructions" not in s.starts()[0]


def test_a_codex_that_does_not_know_that_setting_still_answers(tmp_path):
    s = Server(refuses=True)
    assert ask(s, tmp_path) == "{}"


def test_a_codex_that_refuses_gets_everything_from_then_on(tmp_path):
    s = Server(refuses=True)
    ask(s, tmp_path, output_schema={})
    ask(s, tmp_path, output_schema={})
    assert ["baseInstructions" in p for p in s.starts()] == [True, False, False, False, False]
    assert [list(p["config"]) == ["apps"] for p in s.starts()] == [False, False, True, False, True]  # commands are still tried without


@pytest.mark.parametrize("sandbox,runs", [("read-only", False), ("workspace-write", True)])
def test_a_codex_started_for_one_answer_runs_no_commands_either(tmp_path, monkeypatch, sandbox, runs):
    from jarvis import codex_backend

    def run(args, prompt, **kw):
        Path(args[args.index("--output-last-message") + 1]).write_text("Hello")
        said.extend(args)
        return SimpleNamespace(returncode=0, stdout="", stderr="")
    said = []
    monkeypatch.setattr(codex_backend, "find_codex", lambda c: "codex")
    monkeypatch.setattr(codex_backend, "_run", run)
    codex_backend.run_codex("x", model="m", effort="low", sandbox=sandbox, workdir=tmp_path)
    assert ("features.shell_tool=false" not in said and "features.unified_exec=false" not in said) is runs
