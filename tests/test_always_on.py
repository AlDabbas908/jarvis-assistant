"""Starting with the computer (with_computer.py), coming back after a crash (supervisor.py, cut_off.py) and the morning check (morning_check.py)."""
import json
import plistlib
import sys
import types
from datetime import datetime, timedelta

import pytest
from together import everything

from jarvis import main as jmain
from jarvis import morning_check, start, supervisor, with_computer
from jarvis.cut_off import Doing, going_on
from jarvis.morning_check import Broken, Check, MorningCheck
from jarvis.reminders import tidy


# ---------- starting with the computer ----------
@pytest.mark.parametrize("said", ["Start with my computer", "Start up with the PC", "Launch when I log in", "Start automatically when my computer starts", "I want you to start with my Mac",
                                  "Jarvis, start when I turn on my PC", "Always start with Windows", "Can you start at startup", "Turn on starting with my computer", "Open yourself when my laptop boots up"])
def test_asked_to_start_with_the_computer(said, monkeypatch):
    done = []
    monkeypatch.setattr(with_computer, "on", lambda: False)
    monkeypatch.setattr(with_computer, "turn", done.append)
    assert "From now on" in with_computer.handle(tidy(said)) and done == [True]


@pytest.mark.parametrize("said", ["Don't start with my computer", "Stop starting with my PC", "Stop opening when I log in", "Never start automatically", "I don't want you to start with my computer anymore"])
def test_and_not_to(said, monkeypatch):
    done = []
    monkeypatch.setattr(with_computer, "on", lambda: True)
    monkeypatch.setattr(with_computer, "turn", done.append)
    assert "only start when you open me" in with_computer.handle(tidy(said)) and done == [False]


@pytest.mark.parametrize("said", ["Start my computer", "Restart my computer", "Start Spotify", "Open the computer science folder", "Run my morning routine when I log in", "Start a timer", "Turn on my PC lights",
                                  "Start with my chemistry homework", "Open Spotify when I log in", "Start the study session on time"])
def test_other_things_are_left_alone(said):
    assert with_computer.handle(tidy(said)) is None


def test_whether_he_does(monkeypatch):
    monkeypatch.setattr(with_computer, "on", lambda: False)
    assert with_computer.handle("do you start with my computer").startswith("No, sir")


def test_why_not_is_said(monkeypatch):
    def turn(wanted):
        raise with_computer.Cannot("Another copy of me does.")
    monkeypatch.setattr(with_computer, "on", lambda: False)
    monkeypatch.setattr(with_computer, "turn", turn)
    assert with_computer.handle("start with my computer") == "Another copy of me does."


@pytest.mark.skipif(sys.platform == "win32", reason="os.getuid")
def test_on_a_mac_a_small_file_starts_him(tmp_path, monkeypatch):
    ran = []
    monkeypatch.setattr(with_computer.subprocess, "run", lambda cmd, **k: ran.append(cmd))
    path, home, other = tmp_path / "agents/x.plist", tmp_path / "it's him", tmp_path / "other"
    home.mkdir()
    other.mkdir()
    assert not with_computer._mac("look", home, path)
    assert with_computer._mac("on", home, path)
    d = plistlib.loads(path.read_bytes())
    assert d["RunAtLoad"] and "KeepAlive" not in d and d["ProgramArguments"][:2] == ["/bin/sh", "-c"]
    # the line itself, with a stand-in for `open`: the mark is made, and the name with a quote in it arrives whole
    import subprocess as real

    line = d["ProgramArguments"][2].replace("exec /usr/bin/open", "printf '%s\\n'")
    out = real.Popen(["/bin/sh", "-c", line], stdout=real.PIPE, text=True).communicate()[0]
    assert out.splitlines()[-1] == str(home / "run_jarvis.command")
    assert supervisor._by_the_computer(home) and not supervisor._by_the_computer(home)  # it counts once
    assert "launchctl" in ran[0] and not any("bootstrap" in c or "load" in c for c in ran)  # it would start him a second time
    with pytest.raises(with_computer.Cannot):
        with_computer._mac("on", other, path)
    assert not with_computer._mac("off", other, path) and path.exists()  # not his to take away
    assert not with_computer._mac("off", home, path) and not path.exists()


@pytest.mark.skipif(sys.platform != "win32", reason="a shortcut of Windows'")
def test_on_windows_a_shortcut_does(tmp_path):
    link, home, other = tmp_path / "startup/Jarvis.lnk", tmp_path / "him", tmp_path / "other"
    home.mkdir()
    other.mkdir()
    assert not with_computer._windows("look", home, link)
    try:
        assert with_computer._windows("on", home, link)
    except with_computer.Cannot as e:
        pytest.skip(str(e))  # this Python has no pythonw.exe
    from jarvis.app_icon import _link

    assert _link(link).GetArguments() == f"-m jarvis.start {start.WITH_COMPUTER}"
    with pytest.raises(with_computer.Cannot):
        with_computer._windows("on", other, link)
    assert not with_computer._windows("off", other, link) and link.exists()
    assert not with_computer._windows("off", home, link) and not link.exists()


# ---------- coming back ----------
class Him:
    """Stands for jarvis: each life ends with the next code."""

    def __init__(self, tmp_path, monkeypatch, codes, mark="crashed", come_back=True):
        self.codes, self.envs, self.mark, self.slept = list(codes), [], mark, []
        monkeypatch.setattr(supervisor.time, "sleep", self.slept.append)
        monkeypatch.setattr(supervisor.subprocess, "Popen", self.popen)
        self.s = supervisor.Supervisor([], root=tmp_path, come_back=lambda: come_back, waits=(2, 15, 60))
        self.s.dir.mkdir(parents=True, exist_ok=True)

    def popen(self, cmd, env=None, **k):
        self.envs.append(env)
        self.s.started_file.write_text(self.mark)
        code = self.codes.pop(0)
        return types.SimpleNamespace(wait=lambda *a, **k: code, poll=lambda: code, returncode=code, pid=1)

    @property
    def fell(self):
        return supervisor.read(self.s.dir / "fell.json")


def test_he_comes_back_after_a_crash(tmp_path, monkeypatch):
    him = Him(tmp_path, monkeypatch, [1, 0])
    assert him.s.run() == 0
    assert len(him.envs) == 2 and him.fell["code"] == 1 and him.fell["times"] == 1 and not him.fell["stayed"]
    assert supervisor.FELL not in him.envs[0] and him.envs[1][supervisor.FELL] == him.envs[1][supervisor.RETURNING] == "1"


def test_but_not_for_ever(tmp_path, monkeypatch, capsys):
    him = Him(tmp_path, monkeypatch, [3] * 10)
    assert him.s.run() == 3
    assert len(him.envs) == 4 and [t for t in him.slept if t >= 2] == [2, 15, 60]
    assert him.fell["stayed"] and him.fell["times"] == 4 and supervisor.STAYS_CLOSED in capsys.readouterr().out


def test_long_ago_doesnt_count(tmp_path, monkeypatch):
    him = Him(tmp_path, monkeypatch, [3] * 6 + [0])
    now = [1000.0]

    def clock():
        now[0] += 700
        return now[0]
    monkeypatch.setattr(supervisor.time, "time", clock)
    assert him.s.run() == 0 and not him.codes


@pytest.mark.parametrize("codes, mark, come_back", [([1], "", True), ([1], "crashed", False), ([1], "started", True), ([-9], "started", True), ([1], "left", True), ([0], "started", True),
                                                    ([0xC000013A], "started", True), ([0x40010004], "started", True), ([-15], "started", True), ([-1], "started", True)])
def test_when_he_stays_closed(tmp_path, monkeypatch, codes, mark, come_back):
    him = Him(tmp_path, monkeypatch, codes, mark, come_back)
    him.s.run()
    assert len(him.envs) == 1 and not him.fell


def test_gone_without_a_word_is_a_crash_too(tmp_path, monkeypatch):
    him = Him(tmp_path, monkeypatch, [0xC0000005, 0], "started")
    assert him.s.run() == 0 and len(him.envs) == 2


def test_not_as_the_computer_shuts_down(tmp_path, monkeypatch):
    him = Him(tmp_path, monkeypatch, [1])
    monkeypatch.setattr(supervisor, "_shutting_down", lambda: True)
    assert him.s.run() == 1


def test_only_the_first_of_him_was_started_by_the_computer(tmp_path, monkeypatch):
    monkeypatch.setenv(supervisor.WITH_COMPUTER, "1")
    him = Him(tmp_path, monkeypatch, [1, 0])
    him.s.run()
    assert him.envs[0][supervisor.WITH_COMPUTER] == "1" and supervisor.WITH_COMPUTER not in him.envs[1]


def test_no_conversation_gets_into_the_file_about_the_error():
    lines = ["Traceback (most recent call last)", "ValueError: old", f"{supervisor.CAME_BACK} (code 1). Starting him again...", "You: my secret", "Jarvis: noted"]
    assert "secret" not in start.why(lines, 5, True) and "old" not in start.why(lines, 5, True)
    stays = f"{supervisor.STAYS_CLOSED} 4 times in 30 minutes, so he stays closed now."
    reason = start.why([*lines, "Traceback (most recent call last)", "KeyError: 'x'", stays], 1, True, crashed=True)
    assert start.short(reason) == f"KeyError: 'x'\n{stays}"


# ---------- what was cut off ----------
def doing(tmp_path, at=1000.0, fell=None):
    if fell is not None:
        (tmp_path / "fell.json").write_text(json.dumps({"at": at, "code": 1, "times": 1, "stayed": False, **fell}))
    return Doing(tmp_path / "doing.json", tmp_path / "fell.json", now=lambda: at)


def test_what_was_cut_off_is_told_and_can_be_tried_again(tmp_path):
    doing(tmp_path).begin("tell me about the sea", "voice")
    assert doing(tmp_path).again() == "tell me about the sea"
    doing(tmp_path).begin("what's due tomorrow?", "voice")
    d = doing(tmp_path, 1010, fell={})
    assert d.again() == "what's due tomorrow?"
    said = d.tell()
    assert "I'm back" in said and "what's due tomorrow" in said and "try again" in said
    d.told(said)
    assert not doing(tmp_path, 1020).news                      # once
    assert d.handle("did you crash") == said
    assert "Not that I know of" in doing(tmp_path, 1030).handle("did you just crash")


def test_a_message_that_was_going_out_is_never_sent_again(tmp_path):
    doing(tmp_path).begin("yes send it", "voice", sending=True)
    d = doing(tmp_path, 1010, fell={})
    assert d.again() is None and "can't tell whether it went" in d.tell() and "yes send it" not in d.tell()


@pytest.mark.parametrize("said", ["tell Omar I'm late", "email Ms Dina that I'm sick and send it", "hand in my physics lab"])
def test_nor_is_what_may_have_sent_something(tmp_path, said):
    doing(tmp_path).begin(said, "voice")
    d = doing(tmp_path, 1010, fell={})
    assert d.again() is None and said in d.tell() and "Say try again" not in d.tell()


def test_try_again_works_after_being_told(tmp_path, monkeypatch):
    brain, _ = everything(tmp_path, monkeypatch)
    doing(tmp_path).begin("what's due tomorrow?", "voice")
    brain.doing = doing(tmp_path, 1010, fell={})
    jmain.respond(brain, types.SimpleNamespace(say=lambda *a, **k: None), "did you crash?", source="typed")
    assert brain.retry("try again") == "what's due tomorrow?"


def test_nothing_is_left_when_he_is_done_or_closed(tmp_path):
    d = doing(tmp_path)
    d.begin("x", "typed")
    assert (tmp_path / "doing.json").exists()
    d.end()
    assert not (tmp_path / "doing.json").exists()
    d.look(["reading something aloud"])
    assert (tmp_path / "doing.json").exists()
    d.close()
    d.look(["reading something aloud"])
    assert not (tmp_path / "doing.json").exists()


def test_what_he_was_doing_is_no_news_a_day_later_and_a_broken_file_no_trouble(tmp_path):
    doing(tmp_path).begin("x", "typed")
    assert not doing(tmp_path, 1000 + 25 * 3600).news and not (tmp_path / "doing.json").exists()
    (tmp_path / "doing.json").write_text("{nonsense")
    assert not doing(tmp_path).news


def test_cut_off_twice_before_he_could_tell(tmp_path):
    doing(tmp_path).begin("first", "voice")
    doing(tmp_path, 1010, fell={}).look(["reading something aloud"])
    doing(tmp_path, 1015).end()
    assert "reading something aloud" in doing(tmp_path, 1020, fell={"times": 2}).tell()


def test_dictated_words_and_passwords_arent_kept(tmp_path):
    d = doing(tmp_path)
    d.begin("dear diary", "voice", private=True)
    assert "diary" not in (tmp_path / "doing.json").read_text()
    d.begin("my password is hunter2hunter", "voice")
    assert "hunter2" not in (tmp_path / "doing.json").read_text()


# ---------- the morning check ----------
class Morning:
    def __init__(self, tmp_path=None, **looks):
        self.at, self.said, self.looks, self.fine, self.free = datetime(2026, 12, 28, 6, 0), [], looks, True, True
        self.path, self.raw = tmp_path and tmp_path / "morning.json", {}
        self.start()

    def start(self):
        def look(key):
            def go():
                if self.looks[key]:
                    raise self.looks[key]
            return go
        self.c = MorningCheck([Check(k, k.capitalize(), look(k), f"Fix {k}.") for k in self.looks], self.raw, path=self.path, now=lambda: self.at)
        self.c.say, self.c.free, self.c.good_moment = self.said.append, lambda: self.free, lambda: self.fine

    def go(self, **span):
        end, before = self.at + timedelta(**span), len(self.said)
        while self.at < end:
            self.at += timedelta(minutes=5)
            self.c.step()
        return self.said[before:]


@pytest.fixture(autouse=True)
def _online(monkeypatch):
    monkeypatch.setattr(morning_check.online, "reachable", lambda *a, **k: True)


def test_he_says_nothing_while_all_is_well_and_speaks_up_once_when_not(tmp_path):
    m = Morning(tmp_path, whatsapp=None, toddle=None)
    assert m.go(days=2) == []
    m.looks["whatsapp"] = Broken("has unlinked")
    assert m.go(days=1) == ["Whatsapp has unlinked, sir. Everything else works. Fix whatsapp."]
    assert m.go(days=5) == [] and m.c.troubles() == ["Whatsapp has unlinked"]
    assert len(m.go(days=4)) == 1            # and again after a week
    m.looks["whatsapp"] = None
    assert m.go(days=1) == [] and not m.c.troubles()
    m.looks["whatsapp"] = Broken("has unlinked")
    assert len(m.go(days=1)) == 1


def test_not_before_the_hour_nor_in_a_game():
    m = Morning(toddle=None)
    m.go(minutes=55)
    assert not m.c.day
    m.free = False
    m.go(hours=3)
    assert not m.c.day
    m.free = True
    m.go(minutes=5)
    assert m.c.day


def test_what_was_never_signed_in_to_isnt_broken():
    assert Morning(toddle=Broken("has signed me out"), whatsapp=None).go(days=2) == []


def test_what_cant_be_told_is_looked_at_again_first():
    m = Morning(toddle=None, whatsapp=None)
    m.go(days=1)
    m.looks["toddle"] = TimeoutError()
    assert m.go(minutes=80) == []             # 7:00 and 7:20
    assert m.go(minutes=40) == ["Toddle won't load, sir. Everything else works. Fix toddle."]


def test_a_window_the_user_has_open_says_nothing_about_the_sign_in():
    m = Morning(toddle=None, whatsapp=None)
    m.go(days=1)
    m.looks["toddle"] = morning_check.WindowOpen("open")
    assert m.go(hours=5) == []
    m.c.handle("check my sign ins")
    assert m.go(minutes=5) == ["I can't tell about Toddle just now, sir. In order: Whatsapp."]


def test_his_chrome_leaves_an_open_window_alone(monkeypatch, tmp_path):
    from jarvis.own_chrome import OwnChrome

    chrome = OwnChrome(tmp_path)
    monkeypatch.setattr(chrome, "_open_now", lambda: True)
    monkeypatch.setattr(chrome, "_close_window", lambda: pytest.fail("it was in use"))
    with pytest.raises(morning_check.WindowOpen), chrome.page(spare=True):
        pass


def test_spotify_is_signed_out_only_if_its_settings_say_so():
    app = types.SimpleNamespace(installed=lambda: True, signed=lambda: None, kept=lambda: False)
    with pytest.raises(morning_check.Unsure):
        morning_check._spotify(app)()
    app.kept = lambda: True
    with pytest.raises(Broken):
        morning_check._spotify(app)()


def test_no_internet_is_no_broken_sign_in(monkeypatch):
    m = Morning(toddle=None)
    m.go(days=1)
    m.looks["toddle"] = Broken("has signed me out")
    monkeypatch.setattr(morning_check.online, "reachable", lambda *a, **k: False)
    assert m.go(days=1) == []


def test_found_but_closed_before_he_could_say(tmp_path):
    m = Morning(tmp_path, toddle=None)
    m.go(days=1)
    m.looks["toddle"], m.fine = Broken("has signed me out"), False
    assert m.go(hours=3) == []
    m.start()
    m.fine = True
    assert len(m.go(minutes=10)) == 1


def test_asked_for_he_says_it_either_way():
    m = Morning(toddle=None, whatsapp=None)
    assert "I'll look" in m.c.handle("check my sign-ins".replace("-", " "))
    assert m.go(minutes=5) == ["All in order, sir: Toddle and Whatsapp."]
    m.looks["toddle"] = TimeoutError()
    assert "in a minute" in m.c.handle("start the morning check")
    assert m.go(minutes=5)[0].startswith("Toddle won't load")
    assert m.c.handle("what did the morning check find") == "Toddle won't load."


def test_it_can_be_turned_off():
    m = Morning(toddle=None)
    m.raw["morning_check"] = {"enabled": False}
    m.go(days=2)
    assert not m.c.day


@pytest.mark.parametrize("modes, broken", [([800], ""), ([0], ""), ([300, 300, 700], ""), ([300] * 99, "password"), ([200], "offline")])
def test_outlook(modes, broken, monkeypatch):
    from jarvis import headsup

    monkeypatch.setattr(headsup, "_new_outlook", lambda: False)
    clock = [0.0]
    monkeypatch.setattr(morning_check.time, "monotonic", lambda: clock[0])
    modes = iter(modes)
    look = morning_check._outlook(types.SimpleNamespace(connection=lambda: next(modes)), sleep=lambda s: clock.__setitem__(0, clock[0] + s))
    if not broken:
        return look()
    with pytest.raises(Broken, match=broken):
        look()


# ---------- together ----------
def test_by_voice(tmp_path, monkeypatch):
    brain, _ = everything(tmp_path, monkeypatch)
    monkeypatch.setattr(with_computer, "on", lambda: False)
    monkeypatch.setattr(with_computer, "turn", lambda wanted: None)
    for said, local in (("Start with my computer", "always"), ("Did you crash?", "cut_off"), ("Check my sign-ins", "morning_check"), ("Check that everything still works", None),
                        ("What did the morning check find?", "morning_check")):
        reply = brain.instant(said)
        if local:
            assert reply and reply.details["local"] == local, said


def test_noted_while_he_answers_and_gone_after(tmp_path, monkeypatch):
    brain, _ = everything(tmp_path, monkeypatch)
    seen = []

    def answer(brain, speaker, text, bus, entry, *a):
        seen.append(json.loads(brain.doing.path.read_text())["now"])
        entry["not_for_me"] = True
    monkeypatch.setattr(jmain, "_respond", answer)
    jmain.respond(brain, types.SimpleNamespace(say=lambda *a, **k: None), "what's due tomorrow", source="typed")
    assert seen[0]["text"] == "what's due tomorrow" and not brain.doing.path.exists()
    assert going_on(brain) == []


@pytest.mark.parametrize("code", [1, 0xFFFFFFFF])
def test_windows_end_task_closes_the_launcher_without_an_error(tmp_path, monkeypatch, code):
    # Windows reports a DWORD. The Python crash that also exits with 1 has marked itself "crashed".
    monkeypatch.setattr(supervisor, "sys", types.SimpleNamespace(platform="win32", executable=sys.executable))
    him = Him(tmp_path, monkeypatch, [code, 0], mark="started")
    assert him.s.run() == 0 and len(him.envs) == 1 and not him.fell
    failed = Him(tmp_path, monkeypatch, [1, 0], mark="crashed")
    assert failed.s.run() == 0 and len(failed.envs) == 2 and failed.fell["code"] == 1


@pytest.mark.parametrize("args,target,expected", [
    ("-m jarvis.start --with-computer", "pythonw.exe", True),
    ("-m jarvis.start --with-computer", "other.exe", False),
    ("-m jarvis.start --with-computer", "gone.exe", None),
    ("-m jarvis.startled --with-computer", "pythonw.exe", False),
    ("-m jarvis.start", "pythonw.exe", False),
])
def test_windows_startup_only_claims_its_own_shortcut(tmp_path, monkeypatch, args, target, expected):
    from jarvis import app_icon

    root = tmp_path / "Zoé Lúne"
    root.mkdir()
    for name in ("pythonw.exe", "other.exe", "Jarvis.lnk"):
        (root / name).touch()
    monkeypatch.setattr(with_computer, "sys", types.SimpleNamespace(executable=str(root / "python.exe")))
    link = types.SimpleNamespace(GetWorkingDirectory=lambda: str(root), GetArguments=lambda: args,
                                 GetPath=lambda flags: (str(root / target), None))
    monkeypatch.setattr(app_icon, "_link", lambda path: link)
    assert with_computer._is_his(root / "Jarvis.lnk", root) is expected


@pytest.mark.parametrize("failure", ["busy", "unknown", "stale pid", None])
def test_windows_single_instance_depends_on_the_byte_lock(tmp_path, monkeypatch, failure):
    import errno

    def lock(fd, mode, size):
        assert mode == 2 and size == 1
        if failure in ("busy", "unknown"):
            raise OSError(errno.EACCES if failure == "busy" else errno.ENOLCK, "no lock")

    stale = supervisor.pid_file(tmp_path)
    stale.parent.mkdir(parents=True)
    stale.write_text("123")
    (stale.parent / "running").touch()
    if failure == "stale pid":
        def denied(text):
            raise PermissionError(errno.EACCES, "pid file in use")
        monkeypatch.setattr(supervisor, "pid_file", lambda root: types.SimpleNamespace(write_text=denied))
    monkeypatch.setattr(supervisor, "os", types.SimpleNamespace(name="nt", getpid=lambda: 456))
    monkeypatch.setitem(sys.modules, "msvcrt", types.SimpleNamespace(locking=lock, LK_NBLCK=2))
    monkeypatch.setattr(supervisor, "_held", None)
    try:
        assert supervisor._alone(tmp_path) == (failure in ("stale pid", None))
        assert stale.read_text() == ("456" if failure is None else "123")
    finally:
        supervisor._held.close()


def test_a_second_windows_icon_never_starts_without_the_lock(tmp_path, monkeypatch):
    monkeypatch.setattr(supervisor, "os", types.SimpleNamespace(name="nt"))
    monkeypatch.setattr(supervisor, "_alone", lambda root: False)
    monkeypatch.setattr(supervisor, "_page", lambda root: ("", None))
    clock = iter([0, supervisor.START_SECONDS + 1])
    monkeypatch.setattr(supervisor, "time", types.SimpleNamespace(monotonic=lambda: next(clock), sleep=lambda seconds: None))
    assert supervisor._open_already(tmp_path)


@pytest.mark.parametrize("info", [{"state": "standby"}, {"off": True, "state": "offline"}])
def test_windows_login_does_not_show_or_power_on_an_existing_instance(tmp_path, monkeypatch, info):
    requests = []
    monkeypatch.setenv(supervisor.WITH_COMPUTER, "1")
    monkeypatch.setattr(supervisor, "sys", types.SimpleNamespace(platform="win32"))
    monkeypatch.setattr(supervisor, "_alone", lambda root: False)
    monkeypatch.setattr(supervisor, "_page", lambda root: ("here/", info))
    monkeypatch.setattr(supervisor, "_ask", lambda url, *args: requests.append(url))
    monkeypatch.setattr(supervisor.time, "sleep", lambda seconds: None)
    assert supervisor._open_already(tmp_path) and not requests


def test_a_windows_sharing_violation_on_the_crash_note_cannot_stop_recovery(tmp_path, monkeypatch):
    path = tmp_path / "fell.json"
    doing(tmp_path).begin("what time is it", "typed")
    unlink = type(path).unlink

    def in_use(self, **kw):
        if self == path:
            error = PermissionError("a scanner still has the file open")
            error.winerror = 32
            raise error
        return unlink(self, **kw)

    monkeypatch.setattr(type(path), "unlink", in_use)
    back = doing(tmp_path, fell={})
    assert "I'm back" in back.tell() and back.again() == "what time is it"


@pytest.mark.parametrize("file,damaged", [
    ("fell.json", {"at": "bad", "code": 5}), ("fell.json", {"at": 1000, "times": [], "code": "bad"}),
    ("fell.json", {"at": 1000, "times": "unknown", "code": 5}),
    ("doing.json", {"at": 1000, "now": "bad"}), ("doing.json", {"at": 1000, "going": 5}),
    ("doing.json", {"at": 1000, "now": {"source": "typed", "text": ["bad"]}}),
])
def test_damaged_windows_recovery_notes_are_neither_announced_nor_retried(tmp_path, monkeypatch, file, damaged):
    monkeypatch.setattr(sys, "platform", "win32")
    (tmp_path / file).write_text(json.dumps(damaged))
    back = doing(tmp_path)
    assert not back.tell() and back.again() is None


@pytest.mark.parametrize("request_text", ["buy me a bookcase", "order us lunch", "send me the file", "email Zuri about class",
                                           "purchase a lamp", "submit my essay", "delete the folder"])
def test_windows_recovery_never_offers_to_repeat_a_possible_side_effect(tmp_path, monkeypatch, request_text):
    monkeypatch.setattr(sys, "platform", "win32")
    doing(tmp_path).begin(request_text, "typed")
    back = doing(tmp_path, 1010, fell={})
    assert back.again() is None and "try again" not in back.tell()
    doing(tmp_path).begin("tell me about the sea", "typed")
    assert doing(tmp_path).again() == "tell me about the sea"
