"""The user's ChatGPT plugins by voice (plugins.py) and how Codex runs them (codex_plugins.py)."""
import json
import sys
import threading
import time
from datetime import datetime
from pathlib import Path

import pytest
from test_actions import runner
from test_chats import Speaker
from test_claude import Fake
from test_skills import DONE

from jarvis import codex_plugins, codex_server
from jarvis import main as jmain
from jarvis.actions import Action, planner_prompt
from jarvis.brain import Brain
from jarvis.codex_backend import CodexError
from jarvis.codex_plugins import CodexPlugins
from jarvis.config import load_config
from jarvis.main import NullBus
from jarvis.plugins import Plugins, make_plugins

THERE = [{"id": f"{i}@{w}", "name": n, "from": w} for w, i, n in (
    ("openai-primary-runtime", "documents", "Documents"), ("openai-bundled", "chrome", "Chrome"), ("openai-bundled", "codex-app-tools", ""),
    ("mine", "humanizer-ultra", "Humanizer Ultra"), ("mine", "ee-reflections", "Extended Essay Reflections"), ("mine", "ms-dina-slides", ""),
    ("openai-curated-remote", "github", "GitHub"), ("openai-curated-remote", "google-drive", "Google Drive"), ("openai-curated-remote", "gmail", "Gmail"),
    ("openai-curated-remote", "google-calendar", "Google Calendar"), ("openai-curated-remote", "sites", "Sites"))]
SEND = ("Gmail", "send_email", {"to": "omar@example.com", "subject": "Padel", "body": "See you at six. " * 20, "thread_id": "18c2", "cc": []})


class FakeCodex:
    def __init__(self, *answers, error=None, wants=None):
        self.answers, self.error, self.wants, self.jobs, self.allowed = list(answers) or [DONE], error, wants, [], []

    def list_plugins(self):
        return THERE

    def work(self, prompt, *, on_start, on_thread, may, **kw):
        self.jobs.append((prompt, kw))
        on_start(lambda: None)
        on_thread("t1")
        if self.error:
            raise self.error
        if self.wants:
            self.allowed.append(may(*self.wants))
        return dict(self.answers.pop(0) if len(self.answers) > 1 else self.answers[0])


def plugins(tmp_path, codex=None, **kw):
    opened = []
    s = Plugins(codex or FakeCodex(), folder=tmp_path / "jobs", path=tmp_path / "plugins.json", home=tmp_path, opener=opened.append, **kw)
    s.names()
    s.opened, s.said = opened, []
    s.announce = lambda text, card=None: s.said.append((text, card))
    return s


def until(there):
    for _ in range(300):
        if there():
            return True
        time.sleep(0.01)
    return False


# ---------- what was asked ----------
@pytest.mark.parametrize("said,name", [
    ("use my Google Drive plugin to find my extended essay", "Google Drive"), ("find my extended essay with my Google Drive plugin", "Google Drive"), ("use the Gmail plugin to count my unread email", "Gmail"),
    ("use the ChatGPT plugin for Google Drive to find my essay", "Google Drive"), ("use my humanizer plugin on this", "Humanizer Ultra"), ("use the ee reflections plugin", "Extended Essay Reflections"),
    ("ask ChatGPT to check my Gmail", "Gmail"), ("ask ChatGPT to find my history essay in Google Drive", "Google Drive"), ("ask ChatGPT what's new in my GitHub", "GitHub"),
    ("ask ChatGPT to use my humanizer skill on this", "Humanizer Ultra"), ("use Ms Dina slides plugin for elasticity", "ms-dina-slides"), ("use a plugin for this", "")])
def test_starting_one(tmp_path, said, name):
    s = plugins(tmp_path)
    assert s.handle(said).startswith("Using your")
    assert s.jobs[0]["name"].rpartition(":")[2] == name
    assert finish_(s)


def finish_(s):
    until(lambda: not s.busy())
    s.tell()
    return s.said[-1][0] if s.said else None


@pytest.mark.parametrize("said,start", [
    ("what plugins do you have?", "11 of them, sir, such as Gmail, Google Drive and Google Calendar."), ("can you use all my ChatGPT plugins", "11 of them"), ("how's the plugin going?", "None of your plugins is running"),
    ("cancel the plugin", "None of your plugins"), ("ask Claude to use my Gmail plugin to count my unread email", "Your plugins run on ChatGPT")])
def test_the_rest_of_it(tmp_path, said, start):
    s = plugins(tmp_path)
    assert s.handle(said).startswith(start)
    finish_(s)


@pytest.mark.parametrize("said", [
    "check my Gmail", "open Gmail", "ask ChatGPT what GitHub is", "ask ChatGPT how to clean up my Gmail", "make me a Minecraft plugin", "install the Gmail plugin", "what is a plugin", "how do I write an Obsidian plugin",
    "remind me to update my plugins", "play some Drake", "use my humanizer skill on this", "ask ChatGPT to write about Google Drive", "use the speaker", "ask Claude to check my Gmail"])
def test_what_is_not_about_them(tmp_path, said):
    assert plugins(tmp_path).handle(said) is None


def test_the_list_on_the_display(tmp_path):
    s = plugins(tmp_path)
    s.handle("what plugins can you use?")
    assert s.card["text"].index("- Gmail") < s.card["text"].index("- GitHub") < s.card["text"].index("### Your own") < s.card["text"].index("- Chrome")


def test_a_job(tmp_path):
    codex = FakeCodex({**DONE, "say": "You have 12 unread.", "question": "Which inbox?"}, {**DONE, "say": "You have 12 unread."})
    s = plugins(tmp_path, codex)
    s.handle("use my Gmail plugin to count my unread email")
    assert finish_(s) == "Your Gmail plugin has a question, sir. Which inbox?"
    assert s.answers("the school one")
    assert finish_(s) == "You have 12 unread."
    (first, one), (second, two) = codex.jobs
    assert "Gmail plugin" in first and "count my unread email" in first and "there and nowhere else" in first and one["use"]["id"] == "gmail@openai-curated-remote" and not one["thread"]
    assert "the school one" in second and two["thread"] == "t1"


# ---------- a yes before anything is changed ----------
@pytest.mark.parametrize("said,allowed,instead", [("yes, send it", True, ""), ("go ahead", True, ""), ("no", False, ""), ("no thanks", False, ""), ("no, send it to Abbas", False, "no, send it to Abbas"),
                                                  ("tell the plugin yes", True, "")])
def test_he_asks_before_an_app_changes_anything(tmp_path, said, allowed, instead):
    codex = FakeCodex({**DONE, "say": "Done."}, wants=SEND)
    s = plugins(tmp_path, codex)
    s.handle("use my Gmail plugin to email Omar about padel")
    assert until(lambda: s.said)
    text, card = s.said[0]
    assert text == "Gmail wants to send email, to: omar@example.com, subject: Padel. Shall I let it?" and "See you at six." in card["text"] and not codex.allowed
    assert s.handle(said)
    assert finish_(s) == "Done." and codex.allowed == [(allowed, instead)]


def test_no_answer_is_a_no(tmp_path, monkeypatch):
    monkeypatch.setattr("jarvis.plugins.PERMIT_SECONDS", 0.2)
    codex = FakeCodex(wants=SEND)
    s = plugins(tmp_path, codex, muted=lambda: True)
    s.handle("use my Gmail plugin to email Omar")
    assert until(lambda: codex.allowed) and codex.allowed == [(False, "")] and not s.said


def test_an_old_question_or_another_one_is_no_yes(tmp_path):
    codex = FakeCodex(wants=SEND)
    s = plugins(tmp_path, codex)
    s.handle("use my Gmail plugin to email Omar")
    assert until(lambda: s.said)
    assert s.answers("what's the capital of France?") is None
    s._asked = (s._asked[0], time.monotonic() - 1000)
    assert s.handle("yes") is None and not codex.allowed
    assert "Shall I let it?" in s.handle("how's the plugin going?")  # which asks it again
    assert s.handle("cancel the plugin").startswith("Stopped")
    assert until(lambda: codex.allowed) and codex.allowed == [(False, "")]


def test_a_yes_to_another_question_lets_nothing_through(tmp_path):
    p = plugins(tmp_path)
    row = {"request": "x", "name": "mine:Gmail", "asked": datetime.now().isoformat(), "tries": 1, "about": [], "this": "", "details": "", "files": [], "state": "asking"}
    other, permit = {**row, "question": "Shall I use the new list?", "told": True}, {**row, "question": "Gmail wants to send. Shall I let it?", "permit": True, "told": False}
    p.jobs = [other, permit]
    p._asked, p._go = (other, time.monotonic()), lambda: None
    assert not p.asking_leave() and not p.agrees("yes")
    assert "pass that on" in p.answers("yes") and p._reply is None and other["answer"] == "yes"
    p._asked = (permit, time.monotonic())
    assert p.agrees("yes") and p.answers("yes") == "Very good, sir." and p._reply == (True, "")


def test_a_permission_that_was_never_said_aloud_is_not_given(tmp_path):
    p = plugins(tmp_path)
    permit = {"request": "x", "name": "mine:Gmail", "asked": datetime.now().isoformat(), "tries": 1, "about": [], "this": "", "details": "", "files": [], "state": "asking",
              "question": "Gmail wants to send. Shall I let it?", "permit": True, "told": False}
    p.jobs = [permit]
    assert p.handle("tell the plugin yes") is None and "waiting for an answer" in p.answer("yes") and p._reply is None
    p.announce = lambda text, card=None: False  # a game or a shared screen: it is kept back
    p.tell()
    assert permit["told"] and not p.asking_leave() and p.answers("yes") is None and p._reply is None
    permit["told"], p.announce = False, lambda text, card=None: True
    p.tell()
    assert p.asking_leave() and p.answers("yes") == "Very good, sir." and p._reply == (True, "")


def test_a_question_left_when_jarvis_closed(tmp_path):
    (tmp_path / "plugins.json").write_text(json.dumps([{"request": "x", "name": "mine:Gmail", "state": "asking", "permit": True, "question": "?", "asked": datetime.now().isoformat(), "tries": 1,
                                                        "told": True, "about": [], "this": ""}]))
    s = plugins(tmp_path)
    s.resume()
    s.tell()
    assert "I was closed before it was done" in s.said[0][0]


def test_failures(tmp_path):
    s = plugins(tmp_path, FakeCodex(error=CodexError("x", "limit")))
    s.handle("use my Gmail plugin to count my unread email")
    assert "your ChatGPT plan's limit was reached" in finish_(s) and "try the plugin again" in s.said[-1][0]


# ---------- Codex ----------
@pytest.fixture
def codex(monkeypatch):
    real = codex_server.subprocess.Popen
    monkeypatch.setattr(codex_server, "find_codex", lambda command="codex": "codex")
    monkeypatch.setattr(codex_server.subprocess, "Popen", lambda args, **kw: real([sys.executable, str(Path(__file__).parent / "fake_codex_server.py")], **kw))
    return CodexPlugins()


def test_codex_lists_only_what_is_on(codex):
    assert codex.list_plugins() == [{"id": "gmail@openai-curated-remote", "name": "Gmail", "from": "openai-curated-remote"}]


@pytest.mark.parametrize("answer", [(True, ""), (False, "no, to Abbas")])
def test_reading_is_let_through_and_sending_is_asked_about(codex, tmp_path, answer):
    asked, threads = [], []
    got = codex.work("Email Omar.", folder=tmp_path / "job", model="m", effort="low", timeout=20, schema={"type": "object"}, use=codex.list_plugins()[0], on_thread=threads.append,
                     may=lambda *a: (asked.append(a), answer)[1])
    assert asked == [("Gmail", "send_email", {"to": "omar@example.com", "subject": "Hello"})] and threads == ["t1"]
    assert got["read"] == "accept" and got["send"] == ("accept" if answer[0] else "decline")
    method, setup = got["start"]
    assert method == "thread/start" and setup["config"] == codex_plugins.WITH_APPS and setup["sandbox"] == "workspace-write"
    assert got["turn"]["input"][1] == {"type": "mention", "name": "Gmail", "path": "plugin://gmail@openai-curated-remote"}
    assert answer[0] or "no, to Abbas" in got["steer"]["input"][0]["text"]


def test_an_answer_that_beats_the_start_of_the_job_is_passed_on(codex, tmp_path, monkeypatch):
    call = codex_plugins.JobServer.call

    def slow(self, method, *a, **kw):
        got = call(self, method, *a, **kw)
        if method == "turn/start":
            time.sleep(0.5)  # Codex asked, and was told no, before this had read that the job began
        return got
    monkeypatch.setattr(codex_plugins.JobServer, "call", slow)
    got = codex.work("Email Omar.", folder=tmp_path / "job", model="m", effort="low", timeout=5, schema={}, may=lambda *a: (False, "no, to Abbas"))
    assert "no, to Abbas" in got["steer"]["input"][0]["text"]


def test_carrying_on_and_stopping(codex, tmp_path):
    kw = dict(folder=tmp_path, model="m", effort="low", timeout=20, schema={})
    assert codex.work("x", thread="t1", may=lambda *a: (True, ""), **kw)["start"][0] == "thread/resume"
    stops, asked = [], threading.Event()
    threading.Thread(target=lambda: (asked.wait(5), stops[0]()), daemon=True).start()
    with pytest.raises(CodexError):
        codex.work("x", on_start=stops.append, may=lambda *a: (asked.set(), time.sleep(0.5), (False, ""))[2], **kw)


# ---------- through Jarvis ----------
def test_making_them_from_the_config():
    cfg = load_config()
    services = type("S", (), {"used": lambda *a: 0})()
    assert make_plugins(cfg, services).model == "gpt-6.2-sol"
    cfg.raw["plugins"] = {"enabled": False}
    assert make_plugins(cfg, services) is None


def test_the_planner_can_use_one(tmp_path):
    hands = runner()
    hands.plugins = plugins(tmp_path)
    assert hands._do(Action("use_plugin", "Google Drive", text="find my extended essay in Google Drive"))[1].startswith("Using your Google Drive plugin")
    finish_(hands.plugins)
    p = planner_prompt("x", user="sir", name="Jarvis", plugins=hands.plugins.brief())
    assert "- use_plugin:" in p and "Gmail, Google Drive" in p and "use_plugin" not in planner_prompt("x", user="sir", name="Jarvis")


def test_who_takes_it_and_starting_up(tmp_path):
    b = Brain(load_config(), ask=Fake(), claude=None, actions=None)
    b.plugins = plugins(tmp_path, FakeCodex(wants=SEND))
    said = []
    jmain._last_request[0] = time.time()
    jmain._tell_jobs(b, NullBus(), lambda text, **kw: said.append(text))
    assert b.instant("use my Gmail plugin to email Omar").details == {"local": "plugin"}
    assert until(lambda: said) and "Shall I let it?" in said[0]
    assert b.instant("what's 12 times 13").details["local"] == "instant_answer"
    assert b.instant("yes please").details == {"local": "plugin"} and until(lambda: b.plugins.claude.allowed == [(True, "")])


@pytest.mark.parametrize("said,allowed", [("that's fine", True), ("yes, that's fine", True), ("nope", False), ("never mind", False), ("that's all", False)])
def test_an_answer_that_sounds_like_the_end_of_the_conversation(tmp_path, said, allowed):
    b = Brain(load_config(), ask=Fake(), claude=None, actions=None)
    b.plugins = plugins(tmp_path, FakeCodex(wants=SEND))
    b.instant("use my Gmail plugin to email Omar")
    assert until(lambda: b.plugins.said)
    if not jmain.handle_command(b.command(said), said, b, Speaker()):
        b.instant(said)
    assert until(lambda: b.plugins.claude.allowed == [(allowed, "")])


def test_a_question_is_not_kept_until_a_game_ends(tmp_path):
    from jarvis.gaming import GameMode

    b = Brain(load_config(), ask=Fake(), claude=None, actions=None)
    b.plugins, b.gaming, said = plugins(tmp_path, FakeCodex(wants=SEND)), GameMode(), []
    b.gaming.playing = "GTA V"
    jmain._last_request[0] = time.time()
    b.plugins.watch = lambda: None
    jmain._tell_jobs(b, NullBus(), lambda text, **kw: b.gaming.hold(text) or said.append(text))
    b.instant("use my Gmail plugin to email Omar")
    assert until(lambda: b.plugins._permit()) and not b.gaming.news() and not said
    b.gaming.playing = None
    b.plugins.tell()
    assert "Shall I let it?" in said[0]


def test_with_only_claude_he_says_what_gmail_needs():
    cfg = load_config()
    cfg.codex["enabled"] = False
    b = Brain(cfg, ask=lambda *a, **k: pytest.fail("no model is needed for that"), claude=None, actions=None)
    assert "through ChatGPT" in b._about_skills("Check my Gmail").text and "Google Drive" in b._about_skills("find my essay in my Google Drive").text
    assert b._about_skills("open Gmail") is None and b._about_skills("check my email") is None
