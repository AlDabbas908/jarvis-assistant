"""The first-run setup: what someone's answers turn into, signing in, trying voice and microphone, and its page's requests."""
import json
import socket
import sys
import threading
import time
import types
import urllib.error
import urllib.request

import numpy as np
import pytest

from jarvis import config, release, welcome
from jarvis.codex_backend import CodexError
from jarvis.config import load_config, on_top
from jarvis.guide import FEATURES
from jarvis.welcome import accounts, choices, flow, lines, places
from jarvis.welcome.accounts import ChatGPT, Claude
from jarvis.welcome.sound import Sound


def until(true, seconds=5):
    end = time.monotonic() + seconds
    while not true():
        assert time.monotonic() < end, "it never came true"
        time.sleep(0.01)


# ---------- what the answers turn into ----------
def set_up(chatgpt=True, claude=True, mac=False, **answers):
    chosen = choices.settings(answers, chatgpt, claude)
    cfg = load_config()
    cfg.raw = on_top(cfg.raw, choices.on_a_mac(chosen) if mac else chosen)
    return cfg


def test_what_is_not_ticked_is_off():
    raw = set_up(name="Sam", called="").raw
    assert raw["user_name"] == raw["user_real_name"] == "Sam"
    for section in ("messages", "replies", "mail_alerts", "toddle", "ia", "arabic"):
        assert raw[section]["enabled"] is False, section
    assert raw["actions"]["outlook"] is False and raw["headsup"]["events"] is False and raw["quiz"]["level"] == ""
    assert raw["workspaces"]["modes"]["study"]["open"] == ["vault"] and raw["paper"]["sections"] == ["world", "technology"]
    assert set(raw["not_used"]) <= {f.key for f in FEATURES}


def test_what_is_ticked_is_on():
    raw = set_up(called="boss", level="IB Diploma", country="+44", extras=dict.fromkeys([e[0] for e in choices.EXTRAS], True)).raw
    assert raw["user_name"] == "boss" and raw["messages"]["country_code"] == 44 and raw["messages"]["default"] == "whatsapp"
    assert all(raw[s]["enabled"] for s in ("messages", "replies", "mail_alerts", "toddle", "ia", "arabic"))
    assert raw["not_used"] == [] and raw["quiz"]["level"] == "IB Diploma"


def test_a_mac_keeps_its_calendar_without_email():
    raw = set_up(mac=True).raw
    assert raw["actions"]["outlook"] is True and raw["actions"]["email"] is False and raw["headsup"]["events"] is True


@pytest.mark.parametrize("chatgpt, claude", [(True, False), (False, True), (True, True)])
def test_he_uses_what_they_have(chatgpt, claude):
    raw = set_up(chatgpt, claude, level="IB Diploma").raw
    assert (raw["codex"]["enabled"], raw["claude"]["enabled"]) == (chatgpt, claude)


def test_answers_from_the_page_are_tidied():
    got = choices.clean({"name": "  Sam\n Lee ", "level": "PhD", "country": "00-44x", "extras": {"whatsapp": 1, "rm": True}, "vaults": [{"subject": ""}, "x", {"subject": "Art", "folder": "C:/Art"}]})
    assert got["name"] == "Sam Lee" and got["level"] == "" and got["country"] == "0044" and "rm" not in got["extras"]
    assert got["vaults"] == [{"subject": "Art", "folder": "C:/Art"}]
    assert choices.clean(None)["name"] == "" and choices.clean({"extras": [], "vaults": 3})["vaults"] == []


@pytest.mark.parametrize("typed", ["00962", "+962", "962", "0 962"])
def test_a_country_code_however_it_is_written(typed):
    raw = set_up(country=typed, extras={"whatsapp": True}).raw
    assert raw["messages"]["country_code"] == 962 and "home" in raw["paper"]["sections"]


def test_what_is_left_for_later():
    left = choices.left_to_do({"name": "Sam", "extras": {"toddle": True, "whatsapp": True}, "vaults": [{"subject": "Art", "folder": "C:/Art"}, {"subject": "Maths"}]}, False, True)
    assert "Sign in to Toddle" in left["card"]["text"] and "Any new WhatsApps?" in left["card"]["text"]
    assert left["ask"] == ["Build me a vault for Art from C:/Art", "Build me a vault for Maths"]
    assert choices.left_to_do({"vaults": [{"subject": "Art"}]}, False, False)["ask"] == []


# ---------- signing in ----------
TOOL = '''
import sys, time
from pathlib import Path
here = Path(sys.argv[0]).parent
what = sys.argv[1:]
if what == ["login", "status"]: sys.exit(0 if (here / "in").exists() else 1)
if what == ["auth", "status"]: print('{"loggedIn": %s}' % ("true" if (here / "in").exists() else "false")); sys.exit()
if what in (["login"], ["auth", "login"]):
    print("Opening browser to sign in")
    print("If it didn't open, visit: \\x1b[34mhttps://claude.ai/oauth/authorize?code=true&x=1\\x1b[0m")
    print("or https://example.com/evil")
    print("Paste code here if prompted > ", end="", flush=True)
    if sys.stdin.readline().strip() == "right": (here / "in").touch()
'''


@pytest.fixture
def tool(tmp_path):
    at = tmp_path / "tool"
    at.write_text(f"#!{sys.executable}\n{TOOL}")
    at.chmod(0o755)
    return at


def claude(tool, ask=lambda: None):
    a = Claude(ask=ask)
    a.find = lambda: str(tool)
    return a


unix = pytest.mark.skipif(sys.platform == "win32", reason="the stand-in is a script")


@unix
def test_signing_in(tool):
    a = claude(tool)
    a.look()
    until(lambda: a.state == "out")
    a.connect()
    until(lambda: a.link and a.wants_code)
    assert a.state == "waiting" and a.link == "https://claude.ai/oauth/authorize?code=true&x=1"
    a.code(" right\n")
    until(lambda: a.ready)
    assert not a.link and not a.wants_code


@unix
def test_a_sign_in_that_is_not_finished_or_called_off(tool):
    a = claude(tool)
    a.connect()
    until(lambda: a.wants_code)
    a.code("wrong")
    until(lambda: a.state == "out")
    assert "wasn't finished" in a.note
    a.connect()
    until(lambda: a.wants_code)
    login = a._login
    a.cancel()
    until(lambda: a.state == "out")
    assert login.wait(5) is not None


@pytest.mark.parametrize("kind, state, says", [("limit", "ready", "limit is used up"), ("login", "out", "Sign in once more"), ("model", "failed", "paid Claude plan"), ("other", "failed", "didn't answer"),
                                               ("offline", "failed", "no internet"), ("down", "ready", "slow to answer"), ("timeout", "ready", "slow to answer")])
def test_a_plan_that_will_not_answer(kind, state, says):
    def no():
        raise CodexError("no", kind)
    a = Claude(ask=no)
    a.find, a.signed_in = lambda: "claude", lambda exe: True
    a.look()
    until(lambda: a.state == state)
    assert says in a.note


def test_installing_its_tool():
    done, here = [], []

    def run(args, **kw):
        done.append((args, kw["env"]["CODEX_NON_INTERACTIVE"]))
        here.append(True)
        return types.SimpleNamespace(returncode=0, stdout="", stderr="")
    a = ChatGPT(run=run, ask=lambda: None)

    def find():
        if not here:
            raise CodexError("none", "missing")
        return "codex"
    a.find, a.signed_in = find, lambda exe: True
    a.look()
    until(lambda: a.state == "missing")
    a.connect()
    until(lambda: a.ready)
    assert a.installed_here and "https://chatgpt.com/codex/install" in done[0][0][-1] and done[0][1] == "1"


@pytest.mark.parametrize("said, there, says", [("no network", False, "Check your connection"), ("There is not enough space on the disk.", True, "disk is full"),
                                               ("Operation did not complete because the file contains a virus or potentially unwanted software", True, "antivirus"), ("exit 1", True, "Try again in a minute")])
def test_an_installer_that_fails_says_so(monkeypatch, said, there, says):
    monkeypatch.setattr("jarvis.online.reachable", lambda *a: there)
    a = ChatGPT(run=lambda *a, **kw: types.SimpleNamespace(returncode=1, stdout="", stderr=said))

    def find():
        raise CodexError("none", "missing")
    a.find = find
    a.connect()
    until(lambda: a.state == "failed")
    assert says in a.note and not a.installed_here


def test_the_makers_own_folder_is_looked_in(tmp_path, monkeypatch):
    from jarvis import codex_backend

    monkeypatch.setattr(codex_backend.shutil, "which", lambda c: None)
    monkeypatch.setattr(codex_backend, "_installed_at", lambda: tmp_path / "codex")
    with pytest.raises(CodexError):
        codex_backend.find_codex()
    (tmp_path / "codex").touch()
    assert codex_backend.find_codex() == str(tmp_path / "codex")


# ---------- voice and microphone ----------
class Clock:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t


class KokoroSpeaker:
    sample_rate = 1000

    def __init__(self, clock=None, takes=0.0):
        self.clock, self.takes, self.said = clock, takes, []

    def synth(self, text):
        self.clock.t += self.takes
        return np.zeros(1000)

    def say(self, text):
        self.said.append(text)


class PiperSpeaker(KokoroSpeaker):
    pass


class Mic:
    heard_anything, noise_floor, closed = True, 100.0, False

    def __init__(self, on_level, frames):
        self.on_level, self.given = on_level, frames

    def flush(self): pass
    def recent(self): return []
    def close(self): Mic.closed = True

    def frames(self):
        for f in self.given:
            self.on_level(0.5)
            yield np.full(1280, f, dtype=np.int16)


def sound(tmp_path, clock=None, takes=0.0, hears="Hey Jarvis, can you hear me?", hearing=0.0, frames=(3000,) * 10 + (0,) * 30, mic=None):
    clock = clock or Clock()
    cfg = load_config()
    cfg.voice["voices_dir"] = str(tmp_path)
    loaded = []

    def ears(model):
        loaded.append(model)

        def listen(audio):
            clock.t += hearing
            return hears
        return listen
    s = Sound(cfg, make_speaker=lambda v: PiperSpeaker() if v.get("tts_engine") == "piper" else KokoroSpeaker(clock, takes), make_ears=ears,
              make_mic=mic or (lambda level: Mic(level, frames)), clock=clock)
    s.loaded = loaded
    return s


def test_he_talks_and_hears(tmp_path):
    s = sound(tmp_path)
    s.start()
    s._load_ears()
    until(lambda: s.voice == "ready")
    s.tell("Good to meet you.")
    until(lambda: s.speaker.said == ["Good to meet you."])
    s.hear()
    until(lambda: s.mic == "heard")
    assert s.heard == "Hey Jarvis, can you hear me?" and Mic.closed and s.changed == {} and s.shown()["voice_progress"] == s.shown()["ears_progress"] == 100


def test_a_slow_computer_gets_the_quicker_voice_and_hearing(tmp_path):
    s = sound(tmp_path, takes=2.0, hearing=5.0)
    s._load_voice()
    s._load_ears()
    s.hear()
    until(lambda: not s._work.empty())
    s._work.get()()
    assert s.speaker.__class__ is PiperSpeaker and s.loaded == ["small.en", "base.en"]
    assert s.changed == {"tts_engine": "piper", "whisper_model": "base.en"}


@pytest.mark.parametrize("anything, says", [(True, "nothing"), (False, "silent")])
def test_nobody_is_heard(tmp_path, anything, says):
    def mic(level):
        m = Mic(level, (0,) * 200)
        m.heard_anything = anything
        return m
    s = sound(tmp_path, mic=mic)
    s._load_ears()
    s.hear()
    until(lambda: s.mic == says)


def test_no_microphone_and_no_download(tmp_path):
    def none(*_):
        raise OSError("no device")
    s = sound(tmp_path, mic=none)
    s._load_ears()
    s.hear()
    until(lambda: s.mic == "none")
    s = sound(tmp_path)
    good, s._make_ears = s._make_ears, none
    s._load_ears()
    assert s.ears == "failed"
    s._make_ears = good
    s.again()
    s._work.get()()
    assert s.ears == "ready"


# ---------- the setup and its page ----------
class Account:
    installed_here, has_sign_in = True, False
    note = asks = thanks = ""

    def __init__(self, key, at_once=True):
        self.key, self.name, self.state, self.did, self.at_once = key, key, "out", [], at_once

    ready = property(lambda self: self.state == "ready")

    def shown(self):
        return {"state": self.state, "note": "", "link": "", "wants_code": False, "name": self.key, "needs": ""}

    def look(self): self.did.append("look")
    def connect(self): self.did.append("connect"); self.state = "ready" if self.at_once else "waiting"
    def cancel(self): self.did.append("cancel"); self.state = "out"
    def confirm(self): self.state = "ready"
    def code(self, text): self.did.append(text)
    def close(self): self.did.append("close")


@pytest.fixture
def world(tmp_path, monkeypatch):
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    cfg = load_config()
    cfg.raw["codex"]["workspace"], cfg.raw["hud"]["port"] = str(tmp_path / "workspace"), port
    monkeypatch.setattr(flow, "save_settings", lambda more: config.save_settings(more, tmp_path))
    monkeypatch.setattr(flow, "read_settings", lambda: config.read_settings(tmp_path))
    opened = []
    s = flow.Setup(cfg, accounts=[Account("chatgpt"), Account("claude")], others=[Account("github", False), Account("whatsapp", False), Account("spotify", False)], sound=sound(tmp_path), open_window=opened.append, mac=False)
    w = types.SimpleNamespace(cfg=cfg, setup=s, at=f"http://127.0.0.1:{port}", tmp=tmp_path, opened=opened, result=[])

    def ask(path, sent=None, **headers):
        body = None if sent is None else json.dumps(sent).encode()
        headers = {"Origin": w.at, **headers} if body else headers
        with urllib.request.urlopen(urllib.request.Request(w.at + path, body, headers), timeout=5) as r:
            return r.read()
    w.ask = ask
    w.do = lambda what, **more: json.loads(ask("/api/setup", {"do": what, **more}))
    t = threading.Thread(target=lambda: w.result.append(s.run()), daemon=True)
    t.start()
    until(lambda: opened)
    yield w
    s.over.set()
    t.join(10)


def test_all_the_way_through(world):
    assert b"Set up Jarvis" in world.ask("/") and b"@font-face" in world.ask("/setup.css") and world.ask("/saira.woff2")[:4] == b"wOF2"
    first = json.loads(world.ask("/api/setup/first"))
    assert first["answers"]["called"] == "sir" and {e["key"] for e in first["extras"]} == {e[0] for e in choices.EXTRAS}
    answers = {"name": "Sam", "called": "", "extras": {"spotify": True}}
    assert "Sign in to one" in world.do("finish", answers=answers)["error"]
    world.do("keep", answers=answers)
    assert welcome.kept(world.tmp / "workspace")["answers"]["name"] == "Sam" and not welcome.kept(world.tmp / "workspace").get("done")
    assert world.do("connect", which="claude")["accounts"]["claude"]["state"] == "ready"
    assert world.do("finish", answers=answers)["finished"]
    until(lambda: world.result == [True], 10)
    saved = config.read_settings(world.tmp)
    assert saved["user_name"] == "Sam" and saved["codex"]["enabled"] is False and saved["claude"]["enabled"] is True and saved["voice"] == {"input_mode": "wakeword"}
    kept = welcome.kept(world.tmp / "workspace")
    assert kept["done"] and kept["installed"] == ["chatgpt", "claude"]
    left = welcome.afterwards(world.cfg)
    assert left["card"]["title"] == "Welcome, Sam" and welcome.afterwards(world.cfg) is None  # told once


@pytest.mark.parametrize("state, signed", [("checking", False), ("trying", True), ("failed", True)])
def test_one_that_is_still_being_looked_at_is_not_switched_off(world, state, signed):
    """Gone through again, with both signed in: whoever presses Start before the second has answered keeps it."""
    chatgpt, claude = world.setup.accounts
    chatgpt.state, claude.state, claude.has_sign_in = "ready", state, signed
    if state == "checking":
        threading.Timer(0.3, lambda: setattr(claude, "state", "ready")).start()
    assert world.do("finish", answers={"name": "Sam"})["finished"]
    saved = config.read_settings(world.tmp)
    assert saved["codex"]["enabled"] is True and saved["claude"]["enabled"] is True


@pytest.mark.parametrize("headers", [{"Origin": "https://example.com"}, {"Origin": ""}, {"Host": "example.com"}, {"Origin": "http://127.0.0.1:1"}])
def test_other_web_pages_cannot_use_it(world, headers):
    with pytest.raises(urllib.error.HTTPError) as e:
        world.ask("/api/setup", {"do": "connect", "which": "chatgpt"}, **headers)
    assert e.value.code == 403 and world.setup.accounts[0].state == "out"


@pytest.mark.parametrize("path", ["/../config.yaml", "/flow.py", "/api/ask"])
def test_nothing_else_is_served(world, path):
    with pytest.raises(urllib.error.HTTPError) as e:
        world.ask(path)
    assert e.value.code == 404


def test_closing_the_window_ends_it_and_keeps_the_answers(world, monkeypatch):
    world.do("keep", answers={"name": "Sam"})
    monkeypatch.setattr(flow, "LEFT_SECONDS", 0.1)
    until(lambda: world.result == [False], 10)
    again = flow.Setup(world.cfg, accounts=[], others=[], sound=world.setup.sound, mac=False)
    assert again.answers["name"] == "Sam"


def test_macs_questions(world):
    s = flow.Setup(world.cfg, accounts=[], others=[], sound=world.setup.sound, mac=True, mac_steps=(("the microphone", lambda: True), ("your calendar", lambda: False)))
    s.do("allow", {})
    until(lambda: [p["state"] for p in s.shown()["permissions"]] == ["yes", "no"])


def test_he_opens_one_after_another_and_says_so(world, monkeypatch):
    monkeypatch.setattr(flow, "BREATH", 0.05)
    s, said = world.setup, []
    tell = s.sound.tell
    s.sound.tell = lambda text, **kw: (said.append(text), tell(text, **kw))
    _, whatsapp, spotify = s.others
    world.do("at", step="places", passed=["you", "minds"], answers={"name": "Sam", "extras": {"whatsapp": True, "spotify": True}})
    world.do("together", which=["whatsapp", "spotify"])
    until(lambda: whatsapp.state == "waiting")
    assert spotify.state == "out" and json.loads(world.ask("/api/setup"))["queue"] == ["spotify"]
    until(lambda: any("whatsapp" in x for x in said))
    whatsapp.state = "ready"
    until(lambda: spotify.state == "waiting")
    assert world.do("confirm", which="spotify")["accounts"]["spotify"]["state"] == "ready"
    until(lambda: "That's spotify, signed in." in said)
    assert [x for x in said if "whatsapp" in x] == ["I've opened the page for whatsapp. Sign in there. I'll notice when you're done.", "That's whatsapp, signed in."]
    until(lambda: welcome.kept(world.tmp / "workspace")["connected"] == ["whatsapp", "spotify"])


def test_one_left_for_later_goes_on_to_the_next(world, monkeypatch):
    monkeypatch.setattr(flow, "BREATH", 0.05)
    _, whatsapp, spotify = world.setup.others
    world.do("together", which=["whatsapp", "spotify"])
    until(lambda: whatsapp.state == "waiting")
    assert world.do("later", which="whatsapp")["skipped"] == ["whatsapp"]
    until(lambda: spotify.state == "waiting")
    assert whatsapp.state == "out"
    world.do("cancel", which="spotify")
    assert spotify.state == "out" and not world.setup.going


def test_closed_halfway_it_carries_on_there(world):
    world.do("at", step="places", passed=["you", "minds", "nonsense"], answers={"name": "Sam", "extras": {"whatsapp": True}})
    world.setup.others[1].state = "ready"
    world.do("later", which="spotify")
    again = flow.Setup(world.cfg, accounts=[Account("chatgpt")], others=[Account("whatsapp"), Account("spotify")], sound=world.setup.sound, mac=False)
    first = again.first()
    assert (first["at"], first["passed"], first["skipped"], first["answers"]["name"]) == ("places", ["you", "minds"], ["spotify"], "Sam")
    assert first["accounts"]["whatsapp"]["state"] == "ready"
    again.do("at", {"step": "places"})
    assert again.sound.line.startswith("Welcome back, Sam. We carry on")
    again.do("at", {"step": "sound"})
    assert again.sound.line.startswith("Now let's see")


def test_going_through_it_again_starts_at_the_beginning(world):
    world.setup.accounts[0].state = "ready"
    world.do("at", step="ready", passed=["you"], answers={"name": "Sam"})
    world.do("finish", answers={"name": "Sam"})
    again = flow.Setup(world.cfg, accounts=[], others=[], sound=world.setup.sound, mac=False)
    assert again.at == "" and again.passed == [] and again.answers["name"] == "Sam"


def test_he_listens_by_himself_once_he_has_asked(world, monkeypatch):
    monkeypatch.setattr(flow, "BREATH", 0.05)
    s = world.setup
    until(lambda: s.sound.voice == s.sound.ears == "ready")
    world.do("at", step="sound", answers={})
    until(lambda: s.sound.mic == "heard")
    assert json.loads(world.ask("/api/setup"))["understood"]
    until(lambda: s.sound.line == "I hear you loud and clear.")


def test_someone_who_types_is_not_listened_to(world, monkeypatch):
    monkeypatch.setattr(flow, "BREATH", 0.01)
    until(lambda: world.setup.sound.ears == "ready")
    world.do("at", step="sound", answers={"typed": True})
    time.sleep(0.4)
    assert world.setup.sound.mic == "" and "rather type" in world.setup.sound.line


def test_every_step_and_state_has_its_words():
    assert all(lines.step(k, "Sam", False, {}) for k in flow.STEPS)
    a = Account("x")
    a.state, a.note = "failed", "It broke."
    assert lines.account(a, "waiting") == "It broke." and lines.account(a, "checking") == ""


class Voice:
    """A speaker that can be stopped, as his real ones can."""

    def __init__(self):
        self.said, self.stop = [], threading.Event()

    def say(self, text):
        if not self.stop.is_set():
            self.said.append(text)
            self.stop.wait(3)

    def interrupt(self): self.stop.set()
    def resume(self): self.stop.clear()


def test_a_newer_line_ends_the_one_before(tmp_path):
    s = sound(tmp_path)
    s._make_speaker = lambda v: Voice()
    s.tell("Before there is a voice.")
    assert not s.saying and s.line == "Before there is a voice."
    s._load_voice()
    until(lambda: s.speaker.said == ["There, now you can hear me too. Before there is a voice."])
    s.tell("One.")
    until(lambda: s.speaker.said[-1] == "One.")
    s.tell("Two.")
    until(lambda: s.speaker.said[-1] == "Two.")
    s.hush(True)
    until(lambda: not s._talking.locked())
    s.tell("Three.")
    assert s.line == "Three." and not s.saying and s.speaker.said[-1] == "Two."
    s.hush(False)
    until(lambda: s.speaker.said[-1] == "Three.")
    s.close()


# ---------- the sites and apps ----------
PAGE = """<title>Chats</title><body><script>
setTimeout(() => { document.body.innerHTML = '<div id="side">chats</div>'; }, 1500)</script></body>"""


def browser():
    import glob
    import shutil

    return shutil.which("google-chrome") or next(iter(glob.glob("/opt/pw-browsers/chromium")), None)


@unix
@pytest.mark.skipif(not browser(), reason="no Chrome here")
@pytest.mark.parametrize("closed", [False, True])
def test_a_site_notices_the_sign_in(tmp_path, closed):
    from jarvis.own_chrome import OwnChrome

    page = tmp_path / "site.html"
    page.write_text(PAGE if not closed else "<title>Sign in</title>")
    chrome = OwnChrome(tmp_path / "chrome", browser(), flags=("--headless=new", "--no-sandbox"))
    a = places.WhatsApp(chrome)
    a.url = page.as_uri()
    a.connect()
    until(lambda: a.state == "waiting" and chrome._window, 10)
    if closed:
        time.sleep(1.5)
        chrome._window.terminate()
    until(lambda: a.state == ("out" if closed else "ready"), 25)
    assert ("closed before" in a.note) is closed
    until(lambda: chrome._window is None and not chrome.in_use, 10)


def test_an_app_is_opened_and_its_own_sign_in_seen(tmp_path, monkeypatch):
    opened = []
    a = places.Spotify(sleep=lambda s: time.sleep(0.01), open_url=opened.append)
    monkeypatch.setattr(places.Spotify, "mac_places" if places.MAC else "places", (str(tmp_path / "Spotify.exe"),))
    monkeypatch.setattr(places.Spotify, "mac_prefs" if places.MAC else "prefs", (str(tmp_path / "prefs"),))
    a.look()
    until(lambda: a.state == "missing")
    a.connect()
    until(lambda: opened == [a.page])
    assert a.state == "waiting" and "isn't on this computer" in a.note
    (tmp_path / "Spotify.exe").touch()
    until(lambda: opened == [a.page, "spotify:"])
    until(lambda: not a.note)
    (tmp_path / "prefs").write_text('app.volume=1\nautologin.username="sam"\n')
    until(lambda: a.ready)


def test_an_app_that_cannot_be_seen_is_taken_at_their_word(tmp_path, monkeypatch):
    a = places.Discord(sleep=lambda s: time.sleep(0.01), open_url=lambda u: None)
    monkeypatch.setattr(places.Discord, "installed", lambda self: True)
    a.connect()
    until(lambda: a.state == "waiting")
    time.sleep(0.05)
    assert a.state == "waiting"
    a.confirm()
    until(lambda: a.ready)


def test_how_far_an_installer_is(tmp_path, monkeypatch):
    monkeypatch.setattr(accounts, "_scratch", lambda: tmp_path)
    a = ChatGPT()
    a.state, a.size = "installing", 1000
    assert a.shown()["progress"] == 0
    a.arriving().mkdir()
    (a.arriving() / "part").write_bytes(b"x" * 400)
    assert a.shown()["progress"] == 40
    (a.arriving() / "more").write_bytes(b"x" * 4000)
    assert a.shown()["progress"] == 95


def test_when_it_opens(tmp_path, monkeypatch):
    cfg = load_config()
    cfg.raw["codex"]["workspace"] = str(tmp_path)
    assert not welcome.needed(cfg) and welcome.needed(cfg, asked=True)  # a copy from git isn't asked
    monkeypatch.setattr(release, "installed", lambda root=None: {"version": "1.0.0"})
    assert welcome.needed(cfg)
    welcome.finish(cfg, {}, {})
    assert not welcome.needed(cfg) and welcome.needed(cfg, asked=True)


def test_on_windows_it_opens_in_the_window_he_will_have(world, monkeypatch):
    from jarvis.hud import window

    did = []

    class Window:
        def __init__(self, bus, folder, **how):
            did.append((folder.name, how["fullscreen"]))

        def open(self, url):
            did.append(url)
            return True

        def fill(self, on):
            did.append(on)
    monkeypatch.setattr(window, "AppWindow", Window)
    world.ask("/")  # Python sets itself up for the web on the first request, for the real system
    monkeypatch.setattr(flow.sys, "platform", "win32")
    world.setup._in_his_own("http://x/")
    assert did == [("window", False), "http://x/"]
    world.do("connect", which="claude")
    world.do("finish", answers={"name": "Sam"})
    until(lambda: did[-1] is True)  # and it fills the screen as his display takes its place


def test_a_sign_in_page_opens_in_their_own_browser(world, monkeypatch):
    opened = []
    monkeypatch.setattr(flow.webbrowser, "open", opened.append)
    a = world.setup.accounts[0]
    a.link, a.join = "https://auth.openai.com/x", "file:///etc/passwd"
    world.do("browse", which="chatgpt", page="link")
    world.do("browse", which="chatgpt", page="join")
    world.do("browse", which="nobody", page="link")
    assert opened == ["https://auth.openai.com/x"]


def test_languages_are_kept_and_shown_again():
    from jarvis.welcome.flow import _as_set

    cfg = set_up(country="52", extras={"spanish": True, "german": True})
    assert cfg.raw["languages"]["speak"] == ["spanish", "german"] and cfg.raw["arabic"]["enabled"] is False and cfg.raw["messages"]["country_code"] == 52
    again = _as_set(cfg)["extras"]
    assert again["spanish"] and again["german"] and not again["arabic"] and "french" not in again
    assert set_up().raw["languages"]["speak"] == []


@pytest.mark.parametrize("when", ["ready", "loading", "unused"])
def test_setup_releases_the_system_voice_thread(tmp_path, monkeypatch, when):
    from test_voice import SystemEngine, system_voice

    setup = sound(tmp_path)
    voice = system_voice(monkeypatch, SystemEngine())
    choices = iter([KokoroSpeaker(setup.clock, takes=2), voice] if when == "unused" else [voice])
    setup._make_speaker = lambda v: next(choices)
    try:
        if when == "loading":
            setup.close()
        setup._load_voice()
        if when == "ready":
            setup.close()
        assert not voice._thread.is_alive()
    finally:
        voice.close()
