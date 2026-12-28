"""Something he depends on fails: the internet, ChatGPT or Claude, Outlook, the speaker. He notices soon, says what it is, uses
the other way if there is one, and never does later what he has said he didn't do."""
import sys
import threading
import time
import types
from pathlib import Path

import pytest

from jarvis import claude_backend, codex_server
from jarvis import main as jmain
from jarvis import online, voice_in
from jarvis.actions import outlook as ol
from jarvis.actions.pc import ActionError, NotSent
from jarvis.claude_backend import ClaudeCode, ClaudeError
from jarvis.codex_backend import CodexError, Patience, couldnt_connect
from jarvis.codex_server import AppServer
from jarvis.config import load_config
from jarvis.recovery import Recovery, clock
from jarvis.services import CHATGPT, CLAUDE, Services

from test_claude import Fake
from test_convlog import Speaker, brain_with_log
from test_outlook import App, office  # noqa: F401 (a fixture)
from test_recovering import Device, Inputs
from test_voice import ToneSpeaker, frame_at

HERE = Path(__file__).parent
LONG = "tell me something about the history of rome in detail"


@pytest.fixture
def net(monkeypatch):
    """net.on = False: the internet is gone."""
    n = types.SimpleNamespace(on=True, looks=0)

    def reachable(seconds=2.0):
        n.looks += 1
        return n.on
    monkeypatch.setattr(online, "reachable", reachable)
    return n


@pytest.fixture
def quick(monkeypatch):
    for name, seconds in dict(LOOK=0.05, QUIET=0.1, RETRYING=0.25, BEGIN={"low": 0.4}, BEGIN_HARD=0.8).items():
        monkeypatch.setattr(Patience, name, seconds)


def kind_of(ask, **kw):
    started = time.monotonic()
    with pytest.raises(CodexError) as e:
        ask("Say hi", model="m", effort="low", **kw)
    assert time.monotonic() - started < 5
    return e.value.kind


# ---------- is there internet? ----------
def test_one_place_that_answers_is_enough(monkeypatch):
    # Bound here, as every test's own `online.reachable` is a stand-in.
    import importlib.util
    spec = importlib.util.spec_from_file_location("really_online", online.__file__)
    real = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(real)
    import socket

    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        s.listen()
        with socket.socket() as gone:
            gone.bind(("127.0.0.1", 0))
            nobody = gone.getsockname()  # bound but not listening: refused
            monkeypatch.setattr(real, "_places", lambda: (nobody, s.getsockname()))
            assert real.reachable()
            monkeypatch.setattr(real, "_places", lambda: (nobody, nobody))
            assert not real.reachable()
    monkeypatch.setattr(real, "_places", lambda: (nobody,))
    monkeypatch.setattr(real.socket, "create_connection", lambda *a, **k: time.sleep(3) or types.SimpleNamespace(close=lambda: None))
    started = time.monotonic()
    assert not real.reachable(0.1) and time.monotonic() - started < 1  # a name that can't be looked up holds nobody up


@pytest.mark.parametrize("why, kind", [
    ("stream disconnected before completion: error sending request for url (https://chatgpt.com/backend-api/codex/auth)", "down"),
    ("Reconnecting... waiting for network", "down"), ("dns error: failed to lookup address information", "down"),
    ("You've hit your usage limit. Connection closed.", ""), ("401 Unauthorized", ""), ("the model is not supported", "")])
def test_a_failed_connection_is_told_from_a_limit_and_a_sign_in(net, why, kind):
    assert couldnt_connect(why) == kind
    net.on = False
    assert couldnt_connect(why) == (kind and "offline")


# ---------- Claude Code ----------
@pytest.fixture
def claude(tmp_path, monkeypatch):
    real = claude_backend._Process
    monkeypatch.setattr(claude_backend, "find_claude", lambda command: "claude")
    monkeypatch.setattr(claude_backend, "_Process", lambda args, cwd, **kw: real([sys.executable, str(HERE / "fake_claude.py"), *args[1:]], cwd, **kw))
    c = ClaudeCode(workdir=tmp_path, timeout=20)
    yield c
    c.close()


@pytest.mark.parametrize("mode, on, kind", [("retry", True, "down"), ("retry", False, "offline"), ("hang", True, "down"), ("hang", False, "offline")])
def test_claude_out_of_reach_is_given_up_on_soon(claude, net, quick, monkeypatch, mode, on, kind):
    monkeypatch.setenv("FAKE_CLAUDE", mode)
    monkeypatch.setattr(Patience, "BEGIN", {"low": 1.5})  # it has to start first
    net.on = on
    assert kind_of(claude) == kind


def test_claude_that_is_out_of_usage_says_so_even_while_it_tries_again(claude, net, quick, monkeypatch):
    monkeypatch.setenv("FAKE_CLAUDE", "retry")
    monkeypatch.setenv("FAKE_ERROR", "rate_limit")
    monkeypatch.setattr(Patience, "BEGIN", {"low": 1.5})  # it has to start first
    assert kind_of(claude) == "limit"


# ---------- Codex ----------
@pytest.fixture
def codex(monkeypatch, tmp_path):
    real, servers = codex_server.subprocess.Popen, []
    monkeypatch.setattr(codex_server, "find_codex", lambda command="codex": "codex")

    def start(mode):
        monkeypatch.setattr(codex_server.subprocess, "Popen", lambda args, **kw: real([sys.executable, str(HERE / "fake_codex_down.py"), mode, str(tmp_path / "stopped")], **kw))
        servers.append(AppServer())
        return lambda prompt, **kw: servers[-1].ask(prompt, workdir=tmp_path, sandbox="read-only", timeout=20, **kw)
    yield start
    for s in servers:
        s.close()


@pytest.mark.parametrize("mode, on, kind", [("retry", True, "down"), ("retry", False, "offline"), ("silent", True, "down"), ("silent", False, "offline")])
def test_chatgpt_out_of_reach_is_given_up_on_and_stopped(codex, net, quick, tmp_path, mode, on, kind):
    net.on = on
    assert kind_of(codex(mode)) == kind
    assert (tmp_path / "stopped").read_text() == "u1"  # or it would answer, or do, it later


def test_one_that_has_begun_may_take_its_time(codex, net, quick):
    assert codex("slow")("hi", model="m", effort="low") == "Forty two."


def test_a_job_with_the_users_apps_may_be_quiet(net, quick):
    p = Patience(CodexError, "ChatGPT", job=True)
    p._started -= 500
    p._heard -= 500
    net.on = False
    p.look()  # it may be waiting for a yes
    p.trouble("reconnecting")
    p._trouble_since -= 61
    with pytest.raises(CodexError) as e:
        p.trouble("reconnecting")
    assert e.value.kind == "offline"


# ---------- which one answers ----------
def both(net, codex_error=None, claude_error=None):
    codex, cl = Fake("from ChatGPT"), Fake("from Claude")
    codex.error, cl.error = codex_error, claude_error
    cfg = load_config()
    s = Services(cfg, lambda: codex, cl)
    s._read_at = time.time()
    return cfg, s, codex, cl


def test_with_one_down_the_other_answers_and_goes_first_from_then_on(net):
    cfg, s, codex, cl = both(net, claude_error=ClaudeError("no answer", "down"))
    chat = cfg.routes["chat"]
    chosen = s.choose(chat)[0]
    assert chosen.service == CLAUDE and s.ask(chat, chosen, "hi").text == "from ChatGPT"
    assert s.choose(chat)[0].service == CHATGPT
    assert s.trouble[CLAUDE][0] == "down"
    s._resting.clear()
    cl.error = None
    assert s.ask(chat, s.options(chat)[CLAUDE], "hi").text == "from Claude" and not s.trouble


def test_without_internet_nobody_is_asked_twice_and_it_comes_back_by_itself(net):
    cfg, s, codex, cl = both(net, claude_error=ClaudeError("gone", "offline"))
    chat, gone = cfg.routes["chat"], []
    s.on_offline = lambda: gone.append(1)
    chosen = s.choose(chat)[0]
    net.on = False
    for _ in range(3):
        with pytest.raises(CodexError) as e:
            s.ask(chat, chosen, "hi")
        assert e.value.kind == "offline"
    assert len(cl.calls) == 1 and not codex.calls and gone == [1]  # after the first he knows
    net.on, cl.error = True, None
    assert s.ask(chat, chosen, "hi").text == "from Claude" and not s.offline_since


def test_a_job_on_files_that_had_begun_is_not_started_again_elsewhere(net):
    late = ClaudeError("gone quiet", "down")
    cfg, s, codex, cl = both(net, claude_error=late)
    code = cfg.routes["coding"]
    chosen = s.options(code)[CLAUDE]
    with pytest.raises(CodexError):
        s.ask(code, chosen, "write it", sandbox="workspace-write")
    assert not codex.calls
    late.begun = False  # it never got as far as starting
    assert s.ask(code, chosen, "write it", sandbox="workspace-write").text == "from ChatGPT"


# ---------- what he says ----------
def test_each_failure_is_said_plainly():
    def said(error):
        return jmain.spoken_error(error, "sir")
    assert "internet seems to be down" in said(CodexError("x", "offline"))
    assert said(ClaudeError("x", "down")).startswith("Claude isn't answering")
    limit = CodexError("x", "limit")
    assert "resets after a while" in said(limit)
    limit.resets_at = time.time() + 60
    assert f"resets at {clock(limit.resets_at)}" in said(limit)
    limit.before = ClaudeError("x", "login")
    assert said(limit) == (f"Neither ChatGPT nor Claude can answer just now, sir: I've been signed out of Claude, and your ChatGPT allowance is used up "
                           f"until {clock(limit.resets_at)}. Say try again in a while.")


def test_a_failed_request_is_asked_again_only_when_he_is_told_to(net, tmp_path):
    asked = []

    def ask(prompt, **kw):
        asked.append(prompt)
        if not net.on:
            raise CodexError("no internet", "offline")
        return "Forty two, sir."
    brain, _ = brain_with_log(tmp_path, ask=ask)
    brain.services.claude = None
    net.on, sp = False, Speaker()
    jmain.respond(brain, sp, LONG)
    assert "internet seems to be down" in sp.said[-1] and brain.failed

    said, stop, moment, before = [], threading.Event(), [True, False], len(asked)
    t = threading.Thread(target=brain.recovery.run, args=(said.append, lambda: moment.pop(0) if len(moment) > 1 else moment[0], stop, 0.02), daemon=True)
    t.start()
    time.sleep(0.2)
    assert not said
    net.on = True
    until = time.time() + 6
    while not said and time.time() < until:
        time.sleep(0.02)
    stop.set()
    t.join(3)
    assert said == ["The internet is back, sir. Say try again and I'll see to what you last asked."] and len(asked) == before
    jmain.respond(brain, sp, "try again")
    assert sp.said[-1] == "Forty two, sir."


def test_nobody_is_told_it_is_back_who_never_knew_it_was_gone(net):
    _, s, *_ = both(net)
    r, said = Recovery(s), []
    s._failed(None, CodexError("x", "offline"))  # something of his own, in the background
    r._back(said.append, lambda: False, threading.Event())
    r._told_at = time.time() - 3 * 3600
    r._back(said.append, lambda: False, threading.Event())
    assert not said


def test_a_used_up_plan_is_mentioned_once(net):
    _, s, *_ = both(net)
    r = Recovery(s)
    assert not r.mention()
    s.answered, s.trouble[CLAUDE] = CHATGPT, ("limit", 1.0)
    assert r.mention() == "By the way, your Claude allowance is used up, so ChatGPT is answering for now."
    assert not r.mention()
    s.trouble[CLAUDE] = ("login", 2.0)
    assert "signed out of Claude, so ChatGPT is answering for now. Open Claude Code" in r.mention() and not r.mention()


def test_what_is_wrong(net):
    _, s, *_ = both(net)
    r = Recovery(s)
    ok = "Yes, sir. The internet is up, and I know of nothing that isn't working."
    assert r.handle("Is everything working?") == ok and r.handle("are you online?") == "Yes, sir, the internet is there."
    assert r.handle("What isn't working?") == r.handle("is anything broken?") == "Nothing that I know of, sir. The internet is up."
    assert r.handle("Is Claude down?") == "I've had no trouble with Claude, sir."
    for other in ("What's wrong?", "is something wrong with my essay", "what is wrong with this answer?", "is the shop down the road open?", "is everything working in my circuit?"):
        assert r.handle(other) is None, other
    s.trouble[CLAUDE] = ("down", time.time())
    s._resting[(CLAUDE, "")] = time.time() + 60
    assert r.handle("is claude working?") == "Claude isn't answering, sir."
    assert r.handle("what isn't working?") == "Claude isn't answering, so ChatGPT is answering everything."
    s._resting.clear()
    assert r.handle("is everything working?") == ok  # long enough ago to be over
    r.mic_lost, r.speaker, r.outlook = True, types.SimpleNamespace(lost=True), types.SimpleNamespace(is_stuck=True)
    said = r.handle("What's wrong?")
    assert "microphone" in said and "only on screen" in said and "Outlook isn't answering" in said
    net.on = False
    assert r.handle("are you online?").startswith("The internet has been down since")


# ---------- Outlook ----------
@pytest.fixture
def stuck(office, monkeypatch):  # noqa: F811
    """Outlook hangs at stuck.at ("connect" or "send") until stuck.go is set."""
    s = types.SimpleNamespace(at="", go=threading.Event(), news=[], office=office)
    monkeypatch.setattr(ol, "STUCK_SECONDS", 0.05)
    m = s.mailer = ol.Outlook()
    m.sent_check_seconds, m.caught_up = 0.02, s.news.append
    m.draft("Abbas Hourani", "Well done", "Hi Abbas")
    m.timeout = 0.2
    connect, push = m._outlook, m._push

    def wait(where, then):
        def do(*a):
            if s.at == where:
                s.go.wait(5)
            return then(*a)
        return do
    m._outlook, m._push = wait("connect", connect), wait("send", push)
    yield s
    s.go.set()
    m._pool.shutdown()


def sent(s):
    return [m.Subject for m in s.office.folders[ol.SENT].mails]


def settle(s):
    s.at = ""
    s.go.set()
    s.mailer._pool.submit(lambda: None).result(5)
    time.sleep(0.05)


def test_an_email_he_said_had_not_gone_does_not_go_later(stuck):
    stuck.at = "connect"
    with pytest.raises(NotSent, match="hasn't gone. I still have it"):
        stuck.mailer.send_draft()
    started = time.monotonic()
    with pytest.raises(NotSent):  # and nothing waits in line behind it
        stuck.mailer.send_draft()
    assert time.monotonic() - started < 0.15 and stuck.mailer.is_stuck
    settle(stuck)
    assert not sent(stuck) and not stuck.news
    assert stuck.mailer.send_draft() == "Sent to Abbas Hourani." and sent(stuck) == ["Well done"]


def test_one_that_may_have_gone_is_told_about_when_he_knows_and_never_sent_twice(stuck):
    stuck.at = "send"
    with pytest.raises(ActionError, match="can't tell whether that email went") as e:
        stuck.mailer.send_draft()
    assert not isinstance(e.value, NotSent)
    with pytest.raises(ActionError):
        stuck.mailer.send_draft()
    settle(stuck)
    assert stuck.news == ["Outlook is answering again. Sent to Abbas Hourani."] and sent(stuck) == ["Well done"]


def test_an_event_he_said_was_not_added_is_not_added_later(stuck, monkeypatch):
    saved = []
    monkeypatch.setattr(App, "CreateItem", lambda self, kind: types.SimpleNamespace(Save=lambda: saved.append(1)), raising=False)
    stuck.at = "connect"
    with pytest.raises(NotSent, match="I won't by myself"):
        stuck.mailer.add_event("Dentist", "2026-12-28T16:00")
    settle(stuck)
    assert not saved and not stuck.news


def test_getting_ready_does_not_queue_behind_a_stuck_outlook(stuck):
    stuck.at = "connect"
    with pytest.raises(ActionError):
        stuck.mailer.send_draft()
    waiting = stuck.mailer._pool._work_queue.qsize()
    stuck.mailer.get_ready()
    assert stuck.mailer._pool._work_queue.qsize() == waiting


# ---------- windows that hang ----------
def test_an_app_that_hangs_is_a_sentence_and_not_a_crash(monkeypatch):
    import subprocess

    from jarvis.actions import pc

    def hang(*a, **k):
        raise subprocess.TimeoutExpired("powershell", 1)
    monkeypatch.setattr(pc.subprocess, "run", hang)
    with pytest.raises(ActionError, match="isn't answering"):
        pc.WindowsPC._powershell(object(), "x")


def test_his_own_chrome_is_not_waited_for_without_end(monkeypatch, tmp_path):
    from jarvis import own_chrome

    monkeypatch.setattr(own_chrome, "BUSY_SECONDS", 0.05)
    chrome = own_chrome.OwnChrome(tmp_path, "chrome")
    with chrome._turn():
        with pytest.raises(own_chrome.ChromeError, match="busy"):
            with chrome._turn():
                pass
    assert not chrome.wanted
    with chrome._turn():
        pass


# ---------- sound ----------
class Sound(Inputs):
    """sounddevice with a microphone and no speaker, until one is plugged in and the list is read again."""
    def __init__(self):
        super().__init__()
        self.there = self.listed = False
        self.out = Device(after=10 ** 9, times=0)

    def OutputStream(self, **kw):
        if not self.listed:
            raise OSError("no output device")
        return self.out(**kw)

    def _initialize(self):
        self.listed = self.there


def test_a_speaker_plugged_in_later_is_found_without_a_restart(monkeypatch):
    sd, lost = Sound(), []
    monkeypatch.setitem(sys.modules, "sounddevice", sd)
    s = ToneSpeaker()
    s.when_lost(lost.append)
    mic = voice_in.Microphone()
    s.use_mic(mic.look_again)
    s.say("One.")
    assert s.lost and lost == [True] and sd.restarts == 1 and len(sd.open) == 2  # the microphone was opened again
    s.say("Two.")
    assert sd.restarts == 1  # not at every sentence, as that interrupts the microphone
    sd.there, s._looked = True, -1e9
    s.say("Three.")
    assert not s.lost and lost == [True, False] and sd.out.written


def test_a_microphone_found_that_way_is_noticed(monkeypatch):
    sd, news = Inputs(), []
    monkeypatch.setitem(sys.modules, "sounddevice", sd)
    monkeypatch.setattr(voice_in, "MIC_GONE", 0.05)
    monkeypatch.setattr(voice_in, "MIC_RETRY", 60)
    mic = voice_in.Microphone(on_change=news.append)
    sd.plugged, frames = False, mic.frames()
    next(frames)
    sd.plugged = True
    mic.look_again()
    sd.open[-1].callback(frame_at(0.2).reshape(-1, 1), voice_in.FRAME, None, None)
    assert next(frames).any() and news == [False, True]


def test_one_bad_moment_does_not_end_cutting_in(monkeypatch):
    lost = iter([True])
    heard = threading.Event()

    def listen(self):
        if next(lost, False):
            raise ValueError("a bad frame")
        heard.set()
        threading.Event().wait()
    monkeypatch.setattr(voice_in.BargeIn, "_listen", listen)
    voice_in.BargeIn(types.SimpleNamespace(add_tap=lambda f: None), ToneSpeaker())
    assert heard.wait(3)


def test_the_hold_to_talk_key_survives_a_bad_look():
    from jarvis.hold_key import HoldKey

    key = HoldKey.__new__(HoldKey)
    looks, stop = [], types.SimpleNamespace(wait=lambda s: len(looks) > 2)

    def look():
        looks.append(1)
        if len(looks) == 1:
            raise OSError("no")
    key.look = look
    key.run(stop)
    assert len(looks) == 3


def test_speech_recognition_starts_from_what_is_here(monkeypatch, tmp_path):
    asked = []
    utils = types.SimpleNamespace(download_model=lambda name, local_files_only=False: asked.append(local_files_only) or str(tmp_path))
    monkeypatch.setitem(sys.modules, "faster_whisper", types.SimpleNamespace(utils=utils))
    monkeypatch.setitem(sys.modules, "faster_whisper.utils", utils)
    t = voice_in.Transcriber.__new__(voice_in.Transcriber)
    t.model_name = "small.en"
    assert t._here() == "small.en"  # half downloaded
    (tmp_path / "model.bin").write_bytes(b"x")
    assert t._here() == str(tmp_path) and asked == [True, True]
