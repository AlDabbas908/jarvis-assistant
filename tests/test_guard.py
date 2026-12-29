"""Guarding the computer. No real camera, lock or phone is touched, and the clock is a made-up one."""
import re
import io
import json
import subprocess
import sys
import threading
import urllib.error
import urllib.request
from types import SimpleNamespace

import numpy as np
import pytest

from test_hud import CFG

from jarvis import guard as g
from jarvis.guard import Guard, asked, told_locked
from jarvis import hud as jhud
from jarvis.hud import EventBus, Hud
from jarvis.hud.stage import Stage
from jarvis.my_voice import Heard, MyVoice

JPEG = b"\xff\xd8made up"


def until(true):
    for _ in range(500):
        if true():
            return
        threading.Event().wait(0.01)
    raise AssertionError("it never came")


class World:
    """A computer with somebody at it, or nobody."""

    def __init__(self, folder, voice=True, camera=JPEG, locks=True, reads=True, phone=True, **named):
        self.t, self.last, self.is_locked, self.locks, self.reads, self.locked_times = 1000.0, 990.0, False, locks, reads, 0
        self.sent, self.said, self.shots = [], [], 0
        self.mine = None

        def shoot():
            self.shots += 1
            return camera
        bus = EventBus()
        bus.subscribe()
        self.moves = []
        stage = Stage(bus, window=lambda what: self.moves.append(what) or True)
        alerts = SimpleNamespace(on=True, ready=lambda: True, send=lambda text, **more: self.sent.append(text) or True)
        self.brain = SimpleNamespace(stage=stage, gaming=None, own_sound=None, actions=SimpleNamespace(pc=SimpleNamespace(lock=self.lock)), phone=SimpleNamespace(alerts=alerts) if phone else None,
                                     my_voice=SimpleNamespace(known=True, surely=lambda heard: heard) if voice else None)
        self.guard = Guard(self.brain, folder, camera=SimpleNamespace(there=lambda: bool(camera), photo=shoot), idle=lambda: self.t - self.last,
                           locked=lambda: self.is_locked if self.reads else None, clock=lambda: self.t, **named)
        self.brain.guard, self.guard.pause = self.guard, self.pause
        self.guard.say = lambda text, listen=False: self.said.append((text, listen))

    def lock(self):
        self.locked_times += 1
        self.is_locked = self.locks

    def pause(self, seconds):
        self.t += seconds

    def wait(self, seconds):
        for _ in range(int(seconds * 4)):
            self.t += 0.25
            self.guard.tick()

    def touch(self, seconds=1.0):
        for _ in range(int(seconds * 4)):
            self.t += 0.25
            self.last = self.t
            self.guard.tick()

    def arm(self):
        said = self.guard.handle("guard my PC")
        self.wait(11)
        assert self.guard.state == "watching"
        return said


@pytest.fixture
def world(tmp_path):
    return lambda **named: World(tmp_path, **named)


# ---------- what is meant ----------
@pytest.mark.parametrize("said, what", [
    ("Guard my PC", "start"), ("Hey Jarvis, guard my computer please", "start"), ("guard my laptop while I'm at lunch", "start"), ("don't let anyone touch my PC", "start"), ("stand guard", "start"), ("turn on guard mode", "start"),
    ("Stop guarding my PC", "stop"), ("turn off guard mode", "stop"), ("stop guarding", "stop"), ("are you guarding my PC?", "status"), ("who touched my PC?", "who"), ("Did anyone use my computer while I was away?", "who"),
    ("show me who touched my PC", "who"), ("set a guard PIN", "set pin"), ("change my guard pin", "set pin"), ("forget my guard PIN", "drop pin")])
def test_what_is_asked(said, what):
    assert asked(said) == what


@pytest.mark.parametrize("said", ["lock my PC", "what does a security guard earn?", "who plays point guard for the Lakers?", "keep an eye on my parcels", "is my PC slow?", "show me who won", "set a timer", "what's a PIN?"])
def test_and_what_is_not(said):
    assert asked(said) == ""


# ---------- somebody comes ----------
def test_a_stranger_is_asked_photographed_locked_out_and_told_of(world, tmp_path):
    w = world()
    assert "take a photo, lock it and alert your phone" in w.arm()
    w.touch()
    assert w.guard.state == "asking" and w.brain.stage.snapshot()["guard"]["state"] == "asking"
    until(lambda: w.said and "front" in w.moves)
    assert "Who are you?" in w.said[0][0] and w.said[0][1] is True
    assert w.locked_times == 0 and not w.sent
    w.wait(21)
    assert w.guard.state == "locked" and w.locked_times == 1
    assert len(w.sent) == 1 and "locked it" in w.sent[0] and "photo" in w.sent[0]
    (seen,) = w.guard.seen
    assert (tmp_path / ".jarvis_guard_photos" / f"{seen['id']}.jpg").read_bytes() == JPEG
    assert w.guard.photo(seen["id"]) == b""  # not for whoever is there
    w.touch(30)  # at the lock screen
    assert w.locked_times == 1 and w.guard.state == "locked"
    w.is_locked = False  # they signed in
    w.touch(1)
    assert w.guard.state == "off" and w.guard.photo(seen["id"]) == JPEG
    until(lambda: len(w.said) == 2)
    assert "Someone touched your PC" in w.said[1][0]


def test_he_waits_until_the_user_has_left(world):
    w = world()
    w.guard.handle("guard my PC")
    w.touch(60)
    assert w.guard.state == "leaving" and not w.guard.guarding
    w.wait(11)
    assert w.guard.state == "watching"


def test_a_bumped_desk_and_his_own_hand_are_nobody(world):
    w = world()
    w.arm()
    w.touch(0.25)
    w.wait(20)
    w.touch(0.25)
    assert w.guard.state == "watching"
    w.guard.own = lambda: True
    w.touch(5)
    w.guard.own = lambda: False
    w.wait(10)
    assert w.guard.state == "watching"
    w.touch(1)
    assert w.guard.state == "asking"


def test_no_webcam_and_no_phone_leave_out_only_that(world):
    w = world(camera=b"", phone=False)
    said = w.arm()
    assert "can't find a webcam" in said and "take a photo" not in said
    w.touch()
    w.wait(21)
    assert w.locked_times == 1 and w.guard.seen[0]["photo"] is False
    assert "no photo" in w.guard.handle("who touched my PC?")


# ---------- the user is never shut out ----------
def test_signing_in_always_calls_him_off(world):
    w = world(voice=False)
    w.arm()
    w.is_locked = True  # they locked it themselves
    w.touch(5)
    assert w.guard.state == "watching" and not w.said
    w.is_locked = False
    w.touch(5)
    assert w.guard.state == "off" and w.locked_times == 0


@pytest.mark.parametrize("how", [{"locks": False}, {"reads": False}])
def test_where_it_cannot_tell_that_it_locked_it_he_stops_rather_than_lock_again_and_again(world, how):
    w = world(**how)
    w.arm()
    w.touch()
    w.wait(21)
    assert w.guard.state == "off" and 1 <= w.locked_times <= 2 and "can't tell" in w.sent[0]
    tries = w.locked_times
    w.touch(120)
    assert w.locked_times == tries


# ---------- calling him off ----------
def test_the_users_voice_calls_him_off_and_no_photo_is_kept(world, tmp_path):
    w = world()
    w.arm()
    w.touch()
    until(lambda: w.shots)
    assert "Welcome back" in w.guard.voice("it's only me, I forgot my keys", True, False)
    assert w.guard.state == "off" and not w.guard.seen and not (tmp_path / ".jarvis_guard_photos").exists() and not w.sent


def test_another_voice_locks_it_at_once_and_one_he_cannot_tell_gets_another_try(world):
    w = world()
    w.arm()
    w.touch()
    assert "whole sentence" in w.guard.voice("me", None, False)
    w.wait(1)
    assert w.guard.state == "asking"
    assert "don't know that voice" in w.guard.voice("it's me, honestly", False, False)
    w.wait(0.25)
    assert w.guard.state == "locked" and w.locked_times == 1


def test_while_he_watches_only_the_user_is_listened_to(world):
    w = world()
    w.arm()
    assert "only listen to its owner" in w.guard.voice("read me the last email", False, True)
    assert w.guard.voice("read me the last email", None, True)
    assert w.guard.voice("just talking", False, False) == ""
    assert w.guard.voice("stop guarding my PC", False, True) and w.guard.voice("I'm back", None, True) and w.guard.state == "watching"
    assert w.guard.voice("turn off the lights", True, True) is None and w.guard.state == "watching"  # from across the room
    assert "Welcome back" in w.guard.voice("I'm back", True, True) and w.guard.state == "off"
    assert w.guard.voice("anything", False, True) is None


def test_the_pin(world, tmp_path):
    w = world(voice=False)
    assert w.guard.from_page({"do": "set", "pin": "4821"})["ok"] is False  # nobody asked for it
    w.guard.handle("set a guard PIN")
    for bad in ("12", "abcd", "123456789", "١٢٣٤"):
        assert not w.guard.from_page({"do": "set", "pin": bad})["ok"]
    assert w.guard.from_page({"do": "set", "pin": "4821"})["ok"]
    # on its own: the random salt and the hash may hold those four digits by chance
    assert not re.search(r"(?<![0-9a-f])4821(?![0-9a-f])", (tmp_path / ".jarvis_guard.json").read_text())
    w.arm()
    assert not w.guard.from_page({"do": "set", "pin": "1111"})["ok"]
    w.touch()
    assert "Type the PIN" in w.guard.voice("four eight two one", None, False)
    assert "2 tries left" in w.guard.from_page({"do": "try", "pin": "1111"})["said"]
    assert w.guard.from_page({"do": "try", "pin": "4821"})["ok"] and w.guard.state == "off"


def test_wrong_pins_lock_it_and_then_even_the_right_one_waits(world, tmp_path):
    w = world(voice=False)
    w.guard.pin = g.sealed_pin("4821")
    w.arm()
    w.touch()
    for _ in range(3):
        assert not w.guard.from_page({"do": "try", "pin": "0000"})["ok"]
    assert "Too many" in w.guard.from_page({"do": "try", "pin": "4821"})["said"]
    again = Guard(w.brain, tmp_path)  # nor does closing him help
    assert again.guarding and "Too many" in again.from_page({"do": "try", "pin": "4821"})["said"]
    w.wait(0.25)
    assert w.guard.state == "locked"
    w.is_locked = False
    w.wait(0.25)
    assert w.guard.state == "off" and w.guard.pin_from == 0  # signing in puts that right


def test_from_the_phone(world):
    w = world()
    w.arm()
    w.touch()
    assert "stopped guarding" in w.guard.handle("stop guarding my PC", far=True) and w.guard.state == "off"
    assert "screen at the computer" in w.guard.handle("set a guard PIN", far=True)


def test_the_voice_is_checked_more_strictly_than_elsewhere():
    def unit(*v):
        v = np.array([*v, *[0.0] * (256 - len(v))], np.float32)
        return v / np.linalg.norm(v)
    whose = MyVoice(None, load=None)
    heard = lambda like, seconds=2.0: Heard(seconds, unit(like, (1 - like * like) ** 0.5))  # noqa: E731
    assert whose.surely(heard(0.9)) is None  # he doesn't know the user yet
    whose.prints, whose.likes = [unit(1.0)], [0.6] * 10
    assert [whose.surely(heard(x)) for x in (0.7, 0.35, 0.1)] == [True, None, False]
    assert whose.surely(heard(0.9, 0.5)) is None
    whose.also = [{"print": heard(0.1).print, "until": None}]  # someone who once said "it's me"
    whose.anyone_until = float("inf")
    assert whose.surely(heard(0.1)) is False


# ---------- what is kept, and his being closed ----------
def test_started_again_he_goes_on_unless_that_was_long_ago_or_the_computer_was_restarted(world, tmp_path, monkeypatch):
    import psutil

    w = world()
    w.arm()
    monkeypatch.setattr(psutil, "boot_time", lambda: 0)
    assert Guard(w.brain, tmp_path).guarding
    monkeypatch.setattr(psutil, "boot_time", lambda: 9e12)
    assert not Guard(w.brain, tmp_path).guarding
    monkeypatch.setattr(psutil, "boot_time", lambda: 0)
    now = g.time.time()
    assert not Guard(w.brain, tmp_path, now=lambda: now + 3600).guarding


def test_closing_him_in_the_middle_of_it_locks_it(world):
    w = world()
    w.arm()
    w.touch()
    w.guard.close()
    assert w.locked_times == 1


def test_old_visits_go_and_one_can_be_deleted(world, tmp_path):
    w = world()
    now = g.time.time()
    w.guard.seen = [{"id": c * 16, "at": at, "locked": True, "photo": True} for c, at in (("a", now - 40 * 86400), ("b", now - 100), ("c", now))]
    (tmp_path / ".jarvis_guard_photos").mkdir()
    for s in w.guard.seen:
        (tmp_path / ".jarvis_guard_photos" / f"{s['id']}.jpg").write_bytes(JPEG)
    w.guard._tidy()
    w.guard.forget({"b" * 16})
    assert [f.stem for f in (tmp_path / ".jarvis_guard_photos").iterdir()] == ["c" * 16]
    assert w.guard.photo("../../secret") == b""


def test_what_windows_says_of_the_session():
    info = lambda flags, level=1: b"".join(n.to_bytes(4, "little") for n in (level, 0, 1, 0, flags))  # noqa: E731
    assert [told_locked(info(0)), told_locked(info(1)), told_locked(info(0xFFFFFFFF)), told_locked(info(0, 2)), told_locked(b"")] == [True, False, None, None, None]


# ---------- his window ----------
def test_his_window_takes_only_the_pin_while_he_guards(world, monkeypatch):
    w = world()
    w.guard.pin = g.sealed_pin("4821")
    monkeypatch.setattr(jhud, "open_app_window", lambda *_: None)
    hud = Hud(CFG, port=0)
    hud.brain = w.brain
    url = hud.start()
    try:
        def post(path, what):
            try:
                with urllib.request.urlopen(urllib.request.Request(f"{url.rstrip('/')}/{path}", json.dumps(what).encode(), {"Content-Type": "application/json"}), timeout=5) as r:
                    return r.status, json.loads(r.read())
            except urllib.error.HTTPError as e:
                return e.code, {}
        w.arm()
        assert post("api/ask", {"text": "stop guarding my PC"})[0] == 409 and post("api/settings", {"key": "guard.enabled", "value": False})[0] == 409 and hud.requests.empty()
        w.touch()
        assert post("api/guard", {"do": "try", "pin": "4821"}) == (200, {"ok": True})
        assert post("api/ask", {"text": "hello"})[0] == 200
    finally:
        hud.stop()


def test_the_camera_program_takes_one_picture(tmp_path):
    av = pytest.importorskip("av")
    video = tmp_path / "v.mp4"
    with av.open(str(video), "w") as out:
        stream = out.add_stream("mpeg4", rate=30)
        stream.width, stream.height, stream.pix_fmt = 64, 48, "yuv420p"
        for _ in range(40):
            out.mux(stream.encode(av.VideoFrame.from_ndarray(np.full((48, 64, 3), 90, np.uint8), format="rgb24")))
        out.mux(stream.encode())
    from jarvis import guard_camera

    ticks = iter(range(100))
    got = guard_camera.take(av.open(str(video)), clock=lambda: next(ticks) / 10)
    from PIL import Image

    assert Image.open(io.BytesIO(got)).size == (64, 48)
    done = subprocess.run([sys.executable, "-m", "jarvis.guard_camera", "--file", str(tmp_path / "none.mp4")], capture_output=True)
    assert done.returncode == 1 and not done.stdout


# ---------- the voice loop ----------
@pytest.mark.parametrize("mine, answered", [(False, False), (None, False), (True, True)])
def test_in_the_voice_loop_only_the_user_gets_an_answer(monkeypatch, mine, answered):
    from test_voice_loop import ANSWER, Q, talk

    from jarvis.brain import Brain

    class Whose:
        known, news, start, learn = True, "", lambda self: None, lambda self, *a: None

        def listening(self, audio, step=False):
            return lambda: SimpleNamespace(mine=mine, like=None, print=None)

        def surely(self, heard):
            return heard.mine

        def its_me(self, text):
            return None

        handle = its_me

        def someone_else(self, heard, doubted=False):
            return False
    made = Brain.__init__

    def make(self, *a, **k):
        made(self, *a, **k)
        self.my_voice = Whose()
        self.guard = Guard(self, None, camera=SimpleNamespace(there=lambda: False), idle=lambda: 0.0, locked=lambda: False)
        self.guard.state = "watching"
        asks = []

        def record(*a, **k):  # goodbye, once he may be told so
            asks.append(1)
            if len(asks) == 2:
                self.guard.state = "off"
            return Q
        Q_and.append(record)
    Q_and = []
    monkeypatch.setattr(Brain, "__init__", make)
    said, _, brain = talk(monkeypatch, [lambda *a, **k: Q_and[0](), lambda *a, **k: Q_and[0]() and None], one_breath=[True, True])
    assert (ANSWER in said) == answered and (any("only listen to its owner" in s for s in said)) != answered


# ---------- what may go wrong in between ----------
def test_called_off_while_the_photo_is_still_coming_nothing_is_kept_or_sent(world):
    w = world()
    w.arm()
    w.touch()
    until(lambda: w.shots)
    w.guard._shot["done"] = SimpleNamespace(wait=lambda seconds: w.guard.call_off())
    w.wait(21)
    assert w.guard.state == "off" and not w.guard.seen and not w.sent


def test_called_off_at_the_last_moment_it_is_not_locked(world):
    w = world()
    w.arm()
    w.touch()
    shot = w.guard._shot
    w.guard.call_off()
    assert w.guard._lock_it(shot) is False and w.locked_times == 0


def test_signing_in_while_he_was_closed_counts_too(world, tmp_path, monkeypatch):
    import psutil

    monkeypatch.setattr(psutil, "boot_time", lambda: 0)
    w = world()
    w.arm()
    w.touch()
    w.guard.close()
    assert Guard(w.brain, tmp_path, locked=lambda: True).guarding
    assert not Guard(w.brain, tmp_path, locked=lambda: False).guarding


def test_where_a_touch_cannot_be_noticed_he_says_so(world):
    w = world()
    w.guard.idle = lambda: None
    w.guard.handle("guard my PC")
    w.wait(1)
    until(lambda: w.said)
    assert w.guard.state == "off" and "can't guard" in w.said[0][0]


def test_an_old_photo_that_cannot_be_deleted_stops_nothing(world, monkeypatch):
    w = world()
    w.guard.seen = [{"id": "a" * 16, "at": 0, "locked": True, "photo": True}]

    def held(*a, **k):
        raise PermissionError("open")
    monkeypatch.setattr(g.Path, "unlink", held)
    w.arm()
    w.touch()
    w.wait(21)
    assert w.guard.state == "locked" and len(w.sent) == 1


def test_the_photo_goes_to_the_phone_only_when_asked_there(world):
    w = world()
    w.guard.seen = [{"id": "a" * 16, "at": g.time.time(), "locked": True, "photo": True}]
    w.guard.handle("who touched my PC?")
    assert not w.brain.stage.card["far"]
    w.guard.handle("who touched my PC?", far=True)
    assert w.brain.stage.card["far"]


# ---------- where he meets the rest ----------
def test_what_he_presses_himself_is_no_hand(world, monkeypatch):
    """The alarm that wakes the user turns the monitor on and the volume up. A request that is only being answered hides nobody."""
    from jarvis import main as jmain
    from jarvis import own_hand

    w = world()
    w.brain.actions.screen = SimpleNamespace(running=threading.Event())
    monkeypatch.setattr(w.guard, "run", lambda: None)
    jmain._guard(w.brain, EventBus(), lambda *a, **k: True)
    w.guard.say = lambda text, listen=False: None
    w.arm()
    at = [0.0]
    monkeypatch.setattr(own_hand.time, "monotonic", lambda: at[0])
    monkeypatch.setattr(own_hand, "_last", float("-inf"))
    for _ in range(12):
        at[0] += 0.25
        own_hand.moved()
        w.touch(0.25)
    assert w.guard.state == "watching"
    at[0] += 60
    w.wait(20)
    with jmain._busy:
        w.touch()
    assert w.guard.state == "asking"


def test_every_key_he_presses_says_so():
    from pathlib import Path

    import jarvis

    for name in ("actions/pc.py", "mac/native.py", "wake_up.py", "actions/his_monitor.py"):
        lines = (Path(jarvis.__file__).parent / name).read_text(encoding="utf-8").splitlines()
        for n, line in enumerate(lines):
            if "SendInput(" in line or "CGEventPost(" in line or "SetCursorPos(" in line or "mouse_event(" in line:
                assert any("own_hand.moved()" in one for one in lines[max(0, n - 14):n]), (name, line)


def test_its_fine_is_about_other_things_until_he_asks(world):
    w = world()
    w.arm()
    assert w.guard.handle("it's fine") is None and w.guard.on
    w.touch()
    assert w.guard.state == "asking" and w.guard.handle("it's fine") and not w.guard.on


def test_back_brings_the_windows_too(tmp_path, monkeypatch):
    from together import everything, owner

    brain, _ = everything(tmp_path, monkeypatch)
    owner(brain, "hold my place"), owner(brain, "guard my PC")
    said = owner(brain, "I'm back")
    assert "stopped guarding" in said and "windows are back" in said and not brain.workspaces.held.place
