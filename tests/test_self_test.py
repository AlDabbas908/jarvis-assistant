"""Trying himself out at night (self_test.py): when, what he says of it, the real tries (trials.py) and the sealed copy (rehearsal.py)."""
import ast
import json
import re
import subprocess
import sys
import threading
import time
import types
import urllib.error
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from jarvis import self_test, trials
from jarvis.config import load_config
from jarvis.guide import FEATURES
from jarvis.rehearsal import put_settings
from jarvis.self_test import SelfTest
from jarvis.trials import TRIALS, Bench, Broken, NotHere, Trial, Unsure

ROOT = Path(__file__).parent.parent
NIGHT = datetime(2027, 3, 4, 1, 30)


class Clock:
    def __init__(self, at=NIGHT):
        self.at = at

    def __call__(self):
        return self.at


def a_jarvis(tmp_path, tries, rows=None, **raw):
    """One whose copy answers with `rows` rather than being started."""
    clock = Clock()
    t = SelfTest({"self_test": {"enabled": True}, **raw}, lambda folder: Bench(None, folder), tmp_path / "work", features=FEATURES, path=tmp_path / "state.json", version=lambda: "1.1.0",
                 trials=[Trial(k, f"the {k}", (), run) for k, run in tries.items()], now=clock)
    t.clock, t.said, t.faults, t.logged = clock, [], [], []
    t._next = NIGHT
    t.idle, t.engaged, t.plugged, t.good_moment = lambda: 3600, lambda: False, lambda: True, lambda: True
    t.say = lambda text, card: t.said.append((text, card)) or True
    t.fault = lambda error, trace: t.faults.append(error)
    t.log = lambda **what: t.logged.append(what)
    good = [{"key": "sums", "how": "answered", "errors": []}, {"key": "toddle", "how": "not here", "errors": []}]

    def copy(state):
        state.update(rows=good if rows is None else rows, over=True)
        return True
    t._rehearse = copy
    return t


def fails(why="is broken"):
    def run(bench):
        raise Broken(why)
    return run


def fine(bench):
    (bench.folder / "made.txt").write_text("x")


# ---------- when ----------
def test_only_once_a_night_and_only_while_nobody_is_there(tmp_path):
    ran = []
    t = a_jarvis(tmp_path, {"lamp": lambda b: ran.append(1)})
    for name, value in (("idle", lambda: 60), ("engaged", lambda: True), ("plugged", lambda: False)):
        was = getattr(t, name)
        setattr(t, name, value)
        t.step()
        assert not ran, name
        setattr(t, name, was)
    t.raw["self_test"]["enabled"] = False
    t.step()
    assert not ran
    t.raw["self_test"]["enabled"] = True
    t.step()
    t.clock.at += timedelta(hours=3)
    t.step()
    assert ran == [1]
    t.clock.at += timedelta(hours=20)  # 00:30 the next night
    t.step()
    assert ran == [1, 1]


def test_by_day_he_waits_longer(tmp_path):
    ran = []
    t = a_jarvis(tmp_path, {"lamp": lambda b: ran.append(1)})
    t.clock.at = datetime(2027, 3, 4, 14, 0)
    t.idle = lambda: 3600
    t.step()
    assert not ran
    t.idle = lambda: 2 * 3600
    t.step()
    assert ran


def test_he_stops_when_somebody_is_back_and_goes_on_later(tmp_path):
    ran = []
    t = a_jarvis(tmp_path, {"lamp": lambda b: ran.append("lamp"), "rug": lambda b: ran.append("rug")})

    def lamp(b):
        ran.append("lamp")
        t.idle = lambda: 1
    t.trials[0] = Trial("lamp", "the lamp", (), lamp)
    t.step()
    assert ran == ["lamp"] and not t.said and not t.last
    t.idle = lambda: 3600
    t.step()
    assert ran == ["lamp"]  # not at once
    t.clock.at += timedelta(minutes=21)
    t.step()
    assert ran == ["lamp", "rug"] and t.last["works"] == ["the lamp", "the rug"]


def test_what_he_made_is_gone_and_the_computer_may_sleep_again(tmp_path):
    awake = []
    t = a_jarvis(tmp_path, {"lamp": fine})
    t.awake = types.SimpleNamespace(on=lambda: awake.append(1), off=lambda: awake.append(0))
    t.step()
    assert awake == [1, 0] and not (tmp_path / "work").exists() and not t.busy()


# ---------- what he says ----------
def test_all_well_is_said_once_for_a_version(tmp_path):
    t = a_jarvis(tmp_path, {"lamp": fine})
    t.step()
    assert "nothing broken" in t.said[0][0] and "1 thing worked" in t.said[0][0]
    t.clock.at += timedelta(days=1)
    t.step()
    assert len(t.said) == 1
    t.version = lambda: "1.2.0"
    t.clock.at += timedelta(days=1)
    t.step()
    assert len(t.said) == 2 and "new version" in t.said[1][0]


def test_a_trouble_is_said_once_then_after_a_week_and_when_it_is_over(tmp_path):
    t = a_jarvis(tmp_path, {"lamp": fails("gives no light"), "rug": fine})
    t.step()
    assert t.said[0][0] == "I tried myself out while you were away, sir. One thing is broken: the lamp gives no light. It's all on my display."
    assert "**The lamp** gives no light" in t.said[0][1]["text"] and "The rug" in t.said[0][1]["text"]
    for _ in range(6):
        t.clock.at += timedelta(days=1)
        t.step()
    assert len(t.said) == 1
    t.clock.at += timedelta(days=1, minutes=5)
    t.step()
    assert len(t.said) == 2
    t.trials[0] = Trial("lamp", "the lamp", (), fine)
    t.clock.at += timedelta(days=1)
    t.step()
    assert "The lamp works again" in t.said[2][0]


def test_what_only_failed_the_first_time_is_not_broken(tmp_path):
    goes = []

    def lamp(b):
        goes.append(1)
        if len(goes) == 1:
            raise Broken("gives no light")
    t = a_jarvis(tmp_path, {"lamp": lamp})
    t.step()
    assert goes == [1, 1] and not t.last["wrong"] and t.last["works"] == ["the lamp"]


def test_what_could_not_be_told_the_second_time_stays_broken(tmp_path):
    goes = []

    def lamp(b):
        goes.append(1)
        raise Broken("gives no light") if len(goes) == 1 else Unsure("nobody answered")
    t = a_jarvis(tmp_path, {"lamp": lamp})
    t.step()
    assert "lamp" in t.last["wrong"]


@pytest.mark.parametrize("error,how,fault", [
    (NotHere("there is none"), "not here", False), (Unsure("asleep"), "unsure", False), (Broken("is off"), "broken", False), (KeyError("Dana's essay"), "broken", True),
    (ModuleNotFoundError("no av", name="av"), "broken", False), (PermissionError("D:/essays/dana"), "broken", False), (trials.Broken("x"), "broken", False)])
def test_how_a_try_ends(tmp_path, error, how, fault):
    def run(b):
        raise error
    t = a_jarvis(tmp_path, {"lamp": run})
    got = t._try(t.trials[0], True)
    assert got["how"] == how and bool(t.faults) == fault
    assert "ana" not in got["why"].replace("anot", "")  # no word of what is in an error


def test_a_site_that_is_gone_is_broken_and_one_that_is_down_is_not(tmp_path):
    def answers(e):
        def run(b):
            raise e
        return a_jarvis(tmp_path, {})._try(Trial("site", "the site", (), run, online=True), True)["how"]
    http = lambda code: urllib.error.HTTPError("http://example.com", code, "", {}, None)
    assert [answers(e) for e in (http(404), http(503), http(429), urllib.error.URLError("no"), TimeoutError())] == ["broken", "unsure", "unsure", "unsure", "unsure"]
    assert a_jarvis(tmp_path, {})._try(Trial("site", "the site", (), fails(), online=True), False) == {"how": "unsure", "why": "there was no internet"}


def test_a_try_that_never_ends_holds_nothing_up(tmp_path):
    t = a_jarvis(tmp_path, {})
    got = t._try(Trial("lamp", "the lamp", (), lambda b: time.sleep(5), seconds=0.1), True)
    assert got == {"how": "broken", "why": "never came to an end"}


def test_what_failed_in_the_copy_is_told_by_what_was_asked_and_goes_to_his_fixes(tmp_path):
    rows = [{"key": "sums", "how": "failed", "errors": [{"error": "TypeError: secret words", "traceback": "…"}]}, *[{"key": "chess", "how": "answered", "errors": []}] * 3]
    t = a_jarvis(tmp_path, {"lamp": fine}, rows)
    t.step()
    said, card = t.said[0]
    can = next(f.can for f in FEATURES if f.key == "sums")
    assert f"asking me to {can} ends in an error of mine" in said and "(TypeError)" in card["text"] and "secret" not in said + card["text"] + (tmp_path / "state.json").read_text()
    assert t.faults == ["TypeError: secret words"] and t.logged[0]["broken"] == ["asked sums"]


@pytest.mark.parametrize("rows", [[], [{"key": "sums", "how": "held", "errors": []}] * 9 + [{"key": "chess", "how": "failed", "errors": []}]])
def test_a_copy_that_got_nowhere_is_no_good_news_and_no_bad_news(tmp_path, rows):
    t = a_jarvis(tmp_path, {"lamp": fine}, rows)
    t.step()
    assert not t.last["wrong"] and t.last["no_copy"] and not t.last["asked"] and "That couldn't be done" in t._card()["text"] and "requests in a sealed" not in t.said[0][0]


def test_it_is_still_said_after_a_restart(tmp_path):
    t = a_jarvis(tmp_path, {"lamp": fails()})
    t.good_moment = lambda: False
    t.step()
    again = a_jarvis(tmp_path, {"lamp": fails()})
    again.step()
    assert len(again.said) == 1 and again.said[0][1]["text"] == t._card()["text"]


def test_old_news_is_not_said_once_it_is_over(tmp_path):
    t = a_jarvis(tmp_path, {"lamp": fails("gives no light")})
    t.good_moment = lambda: False
    t.step()
    t.trials[0] = Trial("lamp", "the lamp", (), fine)
    t.clock.at += timedelta(days=1)
    t.good_moment = lambda: True
    t.good_moment = lambda: False
    t.step()
    t.good_moment = lambda: True
    t.step()
    assert not any("gives no light" in text for text, _ in t.said)


def test_what_cannot_be_said_now_is_not_tried_every_few_seconds(tmp_path):
    t, tried = a_jarvis(tmp_path, {"lamp": fails()}), []
    t.say = lambda text, card: tried.append(text) and False or False
    for _ in range(5):
        t.step()
    assert len(tried) == 1
    t.clock.at += timedelta(minutes=6)
    t.step()
    assert len(tried) == 2


def test_half_a_test_is_not_called_a_whole_one(tmp_path):
    t = a_jarvis(tmp_path, {"lamp": fine}, [])
    t.step()
    assert "only part of it" in t.said[0][0] and "only part of it" in t.handle("how did your self test go")
    t.clock.at += timedelta(days=1)
    t.step()
    assert len(t.said) == 1  # and not every morning
    t._rehearse = lambda state: state.update(rows=[{"key": "sums", "how": "answered", "errors": []}], over=True) or True
    t.clock.at += timedelta(days=1)
    t.step()
    assert len(t.said) == 2 and "only part" not in t.said[1][0]


def test_when_it_goes_wrong_he_gives_up_for_the_night(tmp_path):
    t, goes = a_jarvis(tmp_path, {}), []

    def breaks():
        goes.append(1)
        raise ValueError("lamp")
    t._test = breaks
    waits = iter([None] * 6)

    def wait(seconds):
        t.clock.at += timedelta(minutes=30)
        if next(waits, "over") == "over":
            t._stop.set()
    t._wake = types.SimpleNamespace(wait=wait, clear=lambda: None, set=lambda: None)
    t.run()
    assert len(goes) == 2 and len(t.faults) == 2


# ---------- by voice ----------
def test_one_that_was_asked_for_can_be_stopped(tmp_path):
    ran, t, on = [], a_jarvis(tmp_path, {}), []
    t.switch = on.append

    def lamp(b):
        ran.append(t.handle("stop testing yourself"))
    t.trials = [Trial("lamp", "the lamp", (), lamp), Trial("rug", "the rug", (), lambda b: ran.append("rug"))]
    t.handle("test yourself")
    t.step()
    assert ran == ["I've stopped, sir."] and not on and not t.busy() and not t.said
    t.step()
    assert len(ran) == 1
    t.handle("stop testing yourself")
    assert on == [False]


def test_one_that_was_asked_for_waits_for_a_game(tmp_path):
    ran, t = [], a_jarvis(tmp_path, {})
    t.trials = [Trial("lamp", "the lamp", (), lambda b: setattr(t, "engaged", lambda: True)), Trial("rug", "the rug", (), lambda b: ran.append("rug"))]
    t.handle("test yourself")
    t.step()
    assert not ran and t.busy()
    t.engaged = lambda: False
    t.step()
    assert ran and t.said


def test_asked_for_while_he_is_at_it(tmp_path):
    t = a_jarvis(tmp_path, {})
    t._said_for = "1.1.0"
    t.trials = [Trial("lamp", "the lamp", (), lambda b: t.handle("test yourself"))]
    t.step()
    assert t.said[0][0].startswith("I've tried") and not t.busy()


@pytest.mark.parametrize("said", ["test yourself", "test yourself now", "run a self test", "do a self test", "try yourself out", "try out all your features", "check that all your features still work", "do your self test again"])
def test_asked_for_he_does_it_with_the_user_there(tmp_path, said):
    t = a_jarvis(tmp_path, {"lamp": fine})
    t.idle, t.plugged, t.night = lambda: 0, lambda: False, t._tonight()
    assert "tell you then" in t.handle(said) and "still at it" in t.handle(said) and t.busy()
    t.step()
    assert t.said[0][0].startswith("I've tried myself out, sir.") and not t.busy()


def test_the_other_wordings(tmp_path):
    t, on = a_jarvis(tmp_path, {"lamp": fails("gives no light")}), []
    t.switch = on.append
    assert "hasn't been one" in t.handle("how did your self test go")
    for said in ("stop testing yourself at night", "stop testing yourself", "turn off the self test", "no more self tests"):
        assert "won't" in t.handle(said), said
    for said in ("test yourself at night", "test yourself every night", "turn the self test back on"):
        assert "each night" in t.handle(said), said
    assert on == [False] * 4 + [True] * 3
    t.good_moment = lambda: False
    t.step()
    for said in ("how did your self test go", "what's broken in you", "which features are broken", "what did your self test find"):
        assert t.handle(said) == "The lamp gives no light." and t.card, said
    t.good_moment = lambda: True
    t.step()
    assert not t.said  # they have heard it


@pytest.mark.parametrize("said", ["test me on chemistry", "test my microphone", "how did your day go", "how did my test go", "what's broken", "try again", "test the lights", "check my sign ins", "stop testing", "is everything working"])
def test_not_about_this(tmp_path, said):
    assert a_jarvis(tmp_path, {}).handle(said) is None


# ---------- the real tries ----------
def test_every_try_stands_for_features_there_are():
    keys = {f.key for f in FEATURES}
    assert len({t.key for t in TRIALS}) == len(TRIALS)
    for t in TRIALS:
        assert set(t.covers) <= keys, t.key


def test_no_try_uses_what_sends_plays_or_presses():
    """The rule at the top of trials.py, by the names it uses."""
    used = {n.attr for n in ast.walk(ast.parse((ROOT / "jarvis/trials.py").read_text(encoding="utf-8"))) if isinstance(n, ast.Attribute)}
    assert not used & {"send", "send_to", "send_draft", "draft", "reply", "say", "speak", "play", "play_music", "press", "tap", "click", "type_text", "media", "switch", "set_mute", "set_volumes", "startfile", "open_url",
                       "power", "delete_email", "add_event", "delete_event", "put_away", "print_file", "StartDocPrinter", "SetClipboardData", "save", "use", "change", "read_text_from", "link", "watch"}


def bench(tmp_path, **more):
    return Bench(types.SimpleNamespace(cfg=load_config(), **more), tmp_path, flags=("--no-sandbox", "--enable-unsafe-swiftshader"))


@pytest.mark.parametrize("key", ["documents", "pdfs", "moves", "design", "video", "versions", "reminders", "chess"])
def test_what_he_makes_really_works(tmp_path, key):
    for name in {"design": ["manifold3d"], "video": ["av"], "documents": ["docx", "pptx", "xlsxwriter"], "pdfs": ["pypdf"]}.get(key, []):
        pytest.importorskip(name)
    next(t for t in TRIALS if t.key == key).run(bench(tmp_path))


def test_his_screen_really_comes_up(tmp_path, monkeypatch):
    from test_hud import CHROME

    pytest.importorskip("websocket")
    if not CHROME:
        pytest.skip("needs Chrome")
    monkeypatch.setattr("jarvis.own_chrome._chrome", lambda: CHROME)
    trials._hud(bench(tmp_path / "a") if (tmp_path / "a").mkdir() is None else None)


def test_an_error_on_his_screen_is_found(tmp_path, monkeypatch):
    from test_hud import CHROME

    pytest.importorskip("websocket")
    if not CHROME:
        pytest.skip("needs Chrome")
    monkeypatch.setattr("jarvis.own_chrome._chrome", lambda: CHROME)
    monkeypatch.setattr(trials, "_WATCH", trials._WATCH + " setTimeout(() => { lamp.oil(); }, 50);")
    with pytest.raises(Broken, match="lamp is not defined"):
        trials._hud(bench(tmp_path))


class Voice:
    sample_rate = 24000

    def synth(self, words):
        import numpy as np

        return np.sin(np.arange(24000) / 20).astype("float32") * 0.4


def test_his_voice_is_heard_by_his_own_ears(tmp_path):
    b = bench(tmp_path)
    with pytest.raises(NotHere):
        trials._voice(b)
    b.speaker, heard = Voice(), []
    b.hear = types.SimpleNamespace(_hear=lambda sound, hot: heard.append(len(sound)) or "The train leaves at 9:15.")
    trials._voice(b)
    assert heard == [16000]
    b.hear = types.SimpleNamespace(_hear=lambda sound, hot: "Thank you.")
    with pytest.raises(Broken):
        trials._voice(b)


def test_accounts_that_are_signed_out_are_left_to_the_morning_check(tmp_path):
    from jarvis.whatsapp import NotLinked

    looked = []

    def check():
        looked.append(1)
        raise NotLinked("scan it")
    actions = types.SimpleNamespace(messages=types.SimpleNamespace(whatsapp=types.SimpleNamespace(check=check, unread=lambda: [])))
    b = bench(tmp_path, actions=actions, morning=types.SimpleNamespace(worked={}, broken={}))
    with pytest.raises(NotHere):
        trials._whatsapp(b)
    b.brain.morning.worked["whatsapp"] = "2027-03-01"
    b.brain.morning.broken["whatsapp"] = "has unlinked"
    with pytest.raises(Unsure):
        trials._whatsapp(b)
    assert not looked
    b.brain.morning.broken.clear()
    with pytest.raises(Unsure):
        trials._whatsapp(b)


@pytest.mark.parametrize("kind,wanted", [("limit", Unsure), ("login", Unsure), ("down", Unsure), ("other", Broken), ("", None), ("wrong", Broken)])
def test_each_model_is_asked_by_itself(tmp_path, kind, wanted):
    from jarvis.codex_backend import CodexError

    asked = []

    def send(chosen, prompt, **kw):
        asked.append(chosen)
        if kind in ("", "wrong"):
            return "42" if not kind else "I can't say."
        raise CodexError("words of the user's", kind)
    b = bench(tmp_path, services=types.SimpleNamespace(options=lambda route: {"Claude": "C", "ChatGPT": "G"}, resting=lambda r: False, _send=send))
    if wanted:
        with pytest.raises(wanted) as e:
            trials._model("Claude")(b)
        assert "words of" not in str(e.value)
    else:
        trials._model("Claude")(b)
    assert asked == ["C"]


def test_a_second_try_has_a_folder_of_its_own_while_the_clock_stands_still(tmp_path, monkeypatch):
    t, places = a_jarvis(tmp_path, {}), []
    monkeypatch.setattr("jarvis.self_test.time.monotonic_ns", lambda: 1)  # as Windows' does for 15 ms at a time
    for _ in range(3):
        assert t._try(Trial("lamp", "the lamp", (), lambda b: places.append(b.folder)), True)["how"] == "works"
    assert len(set(places)) == 3


def test_errors_made_to_be_said_are_not_faults_of_his(tmp_path):
    from jarvis.actions.pc import NotSent
    from jarvis.mac import NotAllowed

    t = a_jarvis(tmp_path, {})
    for error, how in ((NotSent("Dana"), "broken"), (NotAllowed("Automation"), "not here")):
        def run(b):
            raise error
        assert t._try(Trial("lamp", "the lamp", (), run), True)["how"] == how
    assert not t.faults


def test_a_window_the_user_has_open_is_no_fault_of_toddles(tmp_path):
    from jarvis.own_chrome import ChromeError, WindowOpen
    from jarvis.toddle import ToddleError

    def data(**k):
        try:
            raise error
        except ChromeError as e:
            raise ToddleError(str(e)) from e
    toddle = types.SimpleNamespace(data=data)
    b = bench(tmp_path, actions=types.SimpleNamespace(toddle=toddle), morning=types.SimpleNamespace(worked={"toddle": "x"}, broken={}))
    for error, wanted in ((WindowOpen("close it"), Unsure), (ChromeError("I can't reach that site. Is the internet on?"), Unsure), (ChromeError("Toddle looks different"), Broken)):
        with pytest.raises(wanted):
            trials._toddle(b)


def test_a_closed_outlook_stays_closed(tmp_path, monkeypatch):
    monkeypatch.setattr("jarvis.headsup._new_outlook", lambda: False)
    monkeypatch.setattr(trials, "IS_MAC", False)
    asked = []
    outlook = types.SimpleNamespace(connection=lambda: pytest.fail("that starts it"), unread_since=lambda *a, launch=True, **k: asked.append(launch), events=lambda *a, launch=True: asked.append(launch) or [])
    b = bench(tmp_path, actions=types.SimpleNamespace(outlook=outlook), morning=types.SimpleNamespace(worked={"outlook": "x"}, broken={}))
    with pytest.raises(Unsure, match="closed"):
        trials._email(b)
    trials._calendar(b)
    assert asked == [False, False]


def test_with_his_real_notes(tmp_path):
    from jarvis.vault_index import Library

    notes = tmp_path / "vault"
    notes.mkdir()
    (notes / ".obsidian").mkdir()
    (notes / "Lanterns.md").write_text("# Lanterns\n\nAn oil lantern burns for nine hours on one filling of clear oil.\n")
    library = Library(tmp_path / "index.db", [tmp_path])
    b = bench(tmp_path, vault=types.SimpleNamespace(library=library))
    with pytest.raises(NotHere):
        trials._notes(b)
    library.update()
    trials._notes(b)


def test_what_the_models_are_asked_with_is_what_they_take(tmp_path):
    """A stand-in that takes anything hid that the real ones take no such thing."""
    import inspect

    from jarvis.claude_backend import ClaudeCode
    from jarvis.codex_server import CodexServer
    from jarvis.services import Services

    given = {}
    b = bench(tmp_path, services=types.SimpleNamespace(options=lambda route: {"Claude": "C"}, resting=lambda r: False, _send=lambda chosen, prompt, **kw: given.update(kw) or "42"))
    trials._model("Claude")(b)
    for real in (ClaudeCode, CodexServer):
        assert set(given) <= set(inspect.signature(real.__call__).parameters)
    assert Services._send


# ---------- the sealed copy ----------
def copied(folder, code):
    """Run `code` in a program of its own, as the copy is."""
    return subprocess.run([sys.executable, "-c", code, str(folder)], cwd=ROOT, capture_output=True, text=True, timeout=120)


@pytest.mark.parametrize("does", [
    "import socket; socket.create_connection(('127.0.0.1', 9), 1)", "import subprocess, sys; subprocess.run([sys.executable, '-c', ''])", "open(sys.argv[1] + '/../out.txt', 'w')",
    "import sounddevice", "import comtypes", "import ctypes; ctypes.CDLL(LIBC).system(b'true')", "import ctypes; ctypes.CFUNCTYPE(ctypes.c_int)(('system', ctypes.CDLL(LIBC)))", "import os; os.kill(os.getpid(), 9)", "import os; os.remove(sys.argv[1] + '/../kept.txt')",
    "import urllib.request; urllib.request.urlopen('http://127.0.0.1:9')", "import winsound"])
def test_the_copy_reaches_nothing(tmp_path, does):
    folder = tmp_path / "copy"
    folder.mkdir()
    (tmp_path / "kept.txt").write_text("x")
    code = f"import sys\nfrom pathlib import Path\nfrom jarvis.rehearsal import fence, Fence\nLIBC = 'msvcrt' if sys.platform == 'win32' else None\nfence(Path(sys.argv[1]))\ntry:\n    {does}\nexcept (PermissionError, ImportError, OSError) as e:\n    print('refused', Fence.count > 0)\nelse:\n    print('did it')"
    got = copied(folder, code)
    assert got.stdout.strip() == "refused True", got.stdout + got.stderr[-800:]
    assert (tmp_path / "kept.txt").exists() and not (tmp_path / "out.txt").exists()


def rehearsed(tmp_path, first, before=""):
    folder = tmp_path / "copy"
    folder.mkdir()
    put_settings(load_config().raw, folder)
    got = copied(folder, f"import sys\n{before}\nfrom jarvis import rehearsal\nsys.exit(rehearsal.main([sys.argv[1], '{first}']))")
    return got.returncode, [json.loads(line) for line in got.stdout.splitlines()], got.stderr


def _number(key):
    n = 0
    for f in FEATURES:
        if f.key == key:
            return n
        n += len(f.say)


def test_the_copy_is_asked_to_the_end(tmp_path):
    first = _number("settings")
    code, rows, wrong = rehearsed(tmp_path, first)
    assert code == 0, wrong[-800:]
    assert [r["n"] for r in rows] == list(range(first, sum(len(f.say) for f in FEATURES) + 1)) and rows[-1]["over"]
    assert not [r for r in rows if r.get("errors")] and [r for r in rows if r.get("how") == "answered"]


@pytest.mark.parametrize("wrong,how,errors", [
    ("raise KeyError('lamp')", "failed", ["KeyError: 'lamp'"]), ("raise ActionError('I can only do that on Windows.')", "answered", []), ("open('/etc/jarvis-lamp', 'w')", "held", []),
    ("import lampshade", "held", [])])
def test_an_error_of_his_own_is_found_and_one_of_the_fence_is_not(tmp_path, wrong, how, errors):
    before = f"import jarvis.brain as b\nfrom jarvis.actions.pc import ActionError\ndef instant(self, text):\n    {wrong}\nb.Brain.instant = instant\nimport jarvis.guide as g\ng.FEATURES = [f for f in g.FEATURES if f.key == 'sums']"
    code, rows, said = rehearsed(tmp_path, 0, before)
    assert code == 0, said[-800:]
    assert {r["how"] for r in rows[:-1]} == {how} and [e["error"] for e in rows[0]["errors"]] == errors


def test_what_only_fails_after_something_was_refused_is_no_error(tmp_path):
    """On Windows a thread of Outlook's that couldn't start left its pool broken for the next sentence."""
    before = ("import jarvis.brain as b\ndef instant(self, text):\n    if getattr(self, 'lamp', 0):\n        raise KeyError('lamp')\n    self.lamp = 1\n    open('/etc/jarvis-lamp', 'w')\nb.Brain.instant = instant\n"
              "import jarvis.guide as g\ng.FEATURES = [f for f in g.FEATURES if f.key == 'sums']")
    code, rows, said = rehearsed(tmp_path, 0, before)
    assert code == 0 and {r["how"] for r in rows[:-1]} == {"held"}, said[-800:]


def test_a_copy_that_cannot_be_made_says_so(tmp_path):
    code, rows, _ = rehearsed(tmp_path, 0, "import jarvis.brain as b\ndef init(self, *a, **k): raise TypeError('no lamp')\nb.Brain.__init__ = init")
    assert code == 1 and rows == [{"error": "TypeError: no lamp", "traceback": rows[0]["traceback"]}]


def test_he_goes_on_after_a_sentence_that_never_ended(tmp_path, monkeypatch):
    t = a_jarvis(tmp_path, {})
    del t._rehearse
    script = tmp_path / "copy.py"
    script.write_text("import sys, json\nn = int(sys.argv[2])\nfor i in range(n, 4):\n    stuck = i in (1, 2)\n    print(json.dumps({'n': i, 'key': 'sums', 'how': 'stuck' if stuck else 'answered', 'errors': []}), flush=True)\n"
                      "    if stuck: sys.exit(4)\nprint(json.dumps({'n': 4, 'over': True}))")
    real = subprocess.Popen
    monkeypatch.setattr(self_test.subprocess, "Popen", lambda args, **k: real([sys.executable, str(script), *args[3:]], **k))
    state = {"next": 0, "rows": [], "stuck": 0}
    assert t._rehearse(state) and state["over"] and [r["how"] for r in state["rows"]] == ["answered", "stuck", "stuck", "answered"]


def test_the_copy_is_ended_when_somebody_is_back(tmp_path, monkeypatch):
    t = a_jarvis(tmp_path, {})
    del t._rehearse
    script = tmp_path / "copy.py"
    script.write_text("import time\nprint('{\"n\": 0, \"key\": \"sums\", \"how\": \"answered\", \"errors\": []}', flush=True)\ntime.sleep(60)")
    real = subprocess.Popen
    monkeypatch.setattr(self_test.subprocess, "Popen", lambda args, **k: real([sys.executable, str(script)], **k))
    threading.Timer(0.5, lambda: setattr(t, "idle", lambda: 0)).start()
    state, at = {"next": 0, "rows": [], "stuck": 0}, time.monotonic()
    assert t._rehearse(state) is False and time.monotonic() - at < 20 and state["next"] == 1 and "unmade" not in state


def test_nothing_secret_goes_with_the_copy(tmp_path, monkeypatch):
    seen = {}
    monkeypatch.setenv("LAMP_API_KEY", "x")

    class Stop(Exception):
        pass

    def start(args, **k):
        seen.update(k)
        raise Stop
    monkeypatch.setattr(self_test.subprocess, "Popen", start)
    t = a_jarvis(tmp_path, {})
    with pytest.raises(Stop):
        t._ask_copy(tmp_path, {"next": 0, "rows": []}, 0)
    assert "LAMP_API_KEY" not in seen["env"] and "PATH" in seen["env"]


def test_he_says_what_he_never_tries(tmp_path):
    t = a_jarvis(tmp_path, {"lamp": fine})
    t.step()
    assert re.search(r"never try by myself\nAnything that sends", t._card()["text"])


# ---------- together ----------
def test_wired_in(tmp_path, monkeypatch):
    from jarvis import main as jmain
    from test_always_on import everything

    brain, _ = everything(tmp_path, monkeypatch)
    for said in ("Test yourself", "How did your self-test go?", "Stop testing yourself at night"):
        assert brain.instant(said).details["local"] == "self_test", said
    assert not brain.self_test.on
    twins, bus = [], types.SimpleNamespace(state="standby", watched=lambda: False)
    monkeypatch.setattr(brain.self_test, "run", lambda: None)
    jmain._try_himself_out(brain, bus, lambda text, **k: True, types.SimpleNamespace(write=lambda *a, **k: None), Voice(), ("ears", [types.SimpleNamespace(twin=lambda: twins.append(1) or "twin")]))
    assert brain.self_test.voice["wake"] == "twin" and brain.self_test.say("Hello.", None) is True
    assert isinstance(brain.self_test.idle(), float) and brain.self_test.engaged() in (True, False) and brain.self_test.good_moment() in (True, False)


def test_the_real_one_hands_its_errors_to_his_fixes(tmp_path):
    from jarvis.faults import Faults

    f = Faults(ROOT, None)
    try:
        trials._weather(Bench(types.SimpleNamespace(weather=7), tmp_path))
    except AttributeError as e:
        import traceback

        trace = "".join(traceback.format_exception(e))
    f.seen("self_test", {"error": "AttributeError: 'int' object has no attribute 'home'", "traceback": trace})
    assert f.items and f.items[0]["doing"] == "trying myself out at night"
