"""Hand gestures (jarvis/hands): telling a wave and a palm from other movement, the switch, and what each does. No camera is used."""
import json
import math
import queue
import subprocess
import sys
import threading
import time
import types
from pathlib import Path

import numpy as np
import pytest

import jarvis.hands as hands_module
import jarvis.main as jmain
from jarvis import calls
from jarvis.hands import HandGestures, _asked
from jarvis.hands.camera import NoCamera, Watch, choose, frames
from jarvis.hands.moves import Moves, faces, fingers_out, is_open, is_palm
from jarvis.hud import EventBus
from jarvis.last_moment import LastMoment
from jarvis.voice_in import record_utterance

# An open right hand, upright, palm to the camera, as the model gives it. A palm is about 100 pixels long.
OPEN = np.array([[0, 0], [38, -18], [66, -45], [88, -68], [108, -86], [34, -96], [42, -135], [46, -160], [50, -182], [6, -100], [8, -145], [9, -172],
                 [10, -196], [-20, -94], [-26, -136], [-30, -162], [-33, -184], [-44, -80], [-56, -110], [-63, -130], [-70, -148]], float)
FIST = OPEN.copy()
for knuckle, joint, last, tip in ((5, 6, 7, 8), (9, 10, 11, 12), (13, 14, 15, 16), (17, 18, 19, 20)):
    FIST[last], FIST[tip] = FIST[knuckle] + (2, -12), FIST[knuckle] + (3, 18)


def turned(points, degrees):
    a = math.radians(degrees)
    return points @ np.array([[math.cos(a), math.sin(a)], [-math.sin(a), math.cos(a)]])


def play(path, seconds, right=0.95, shape=OPEN, hands=1, moves=None, start=0.0, fps=15):
    """What is made of a hand that is at path(t), or away where that is None."""
    moves, made = moves or Moves(), []
    for i in range(int(seconds * fps)):
        t = i / fps
        at = path(t)
        made.append(moves.hand(start + t, None if at is None else shape + at, right, 480, hands))
    return [m for m in made if m]


def still(t):
    return 320 + math.sin(t * 9), 350 + math.cos(t * 7)


def waving(t, times=1.5, far=45):
    return 320 + far * math.sin(2 * math.pi * times * t), 350


# ---------- shapes ----------
def test_an_open_palm_and_what_is_not_one():
    assert fingers_out(OPEN) == 4 and is_open(OPEN) and is_palm(OPEN, 0.95)
    assert fingers_out(FIST) == 0 and not is_open(FIST)
    assert not is_palm(OPEN, 0.05)  # those points on a left hand are its back
    mirrored = OPEN * (-1, 1)
    assert is_palm(mirrored, 0.05) and not is_palm(mirrored, 0.95)
    assert not is_palm(OPEN, 0.5)  # it can't tell
    assert not is_palm(turned(OPEN, 40), 0.95) and not is_open(turned(OPEN, 90)) and not is_open(turned(OPEN, 180))
    assert not faces(OPEN * (0.2, 1), 0.95)  # seen edge on


# ---------- movement ----------
def test_a_palm_held_still_counts_once():
    moves = Moves()
    assert play(still, 4, moves=moves) == ["palm"]
    assert play(lambda t: None, 1, moves=moves, start=4) == []
    assert play(still, 1.5, moves=moves, start=5) == ["palm"]


def test_a_palm_has_to_be_held():
    assert play(still, 0.6) == []


@pytest.mark.parametrize("times,far", [(1.0, 60), (1.5, 45), (2.5, 35)])
def test_a_wave(times, far):
    assert play(lambda t: waving(t, times, far), 3) == ["wave"]


def test_a_wave_with_either_side_of_the_hand():
    assert play(waving, 3, right=0.05) == ["wave"]


def test_a_wave_that_is_lost_for_a_moment():
    assert play(lambda t: None if 0.5 < t < 0.7 else waving(t), 3) == ["wave"]


@pytest.mark.parametrize("path", [
    lambda t: (60 + 250 * t, 350),                                     # reaching across
    lambda t: (320 + 100 * math.sin(2 * math.pi * 0.35 * t + 0.5), 350), # drifting about
    lambda t: (320, 350 + 60 * math.sin(2 * math.pi * 1.5 * t)),       # up and down
    lambda t: (320 + 60 * min(1, t * 4), 350 - 60 * t),                # one swing, on its way up
], ids=["reach", "drift", "up and down", "once"])
def test_ordinary_movement_is_nothing(path):
    assert play(path, 2.5) == []


def test_other_hands_are_nothing():
    assert play(waving, 3, shape=FIST) == [] and play(still, 3, shape=FIST) == []
    assert play(still, 3, hands=2) == []  # both arms up is a stretch
    assert play(still, 3, shape=OPEN * 0.35) == []  # someone further back


# ---------- the camera program ----------
class Frame:
    def __init__(self, image):
        self.image, self.width, self.height = image, *image.size

    def reformat(self, **_):
        return self

    def to_image(self):
        return self.image


class NoHands:
    def __init__(self):
        self.asked = 0

    def palms(self, picture):
        self.asked += 1
        return []


def test_nothing_is_looked_for_while_nothing_moves():
    from PIL import Image

    said, reader = [], NoHands()
    watch, rng = Watch(reader, lambda event, **more: said.append((event, more))), np.random.default_rng(0)
    for i in range(300):  # 10 seconds of an empty room, with the noise any camera has
        watch.picture(i / 30, Frame(Image.fromarray(rng.integers(100, 104, (240, 320, 3), np.uint8))))
    assert reader.asked < 12 and said == []


def test_the_same_picture_for_ever_is_no_camera():
    from PIL import Image

    said = []
    watch = Watch(NoHands(), lambda event, **more: said.append((event, more)))
    for i in range(240):
        watch.picture(i / 30, Frame(Image.new("RGB", (320, 240), "grey")))
    assert said == [("picture", {"ok": False})]
    watch.picture(9, Frame(Image.new("RGB", (320, 240), "white")))
    assert said[-1] == ("picture", {"ok": True})


def test_a_camera_that_says_not_yet():
    class Source:
        left = [1, BlockingIOError(), BlockingIOError(), 2, 3]

        def decode(self, video):
            while self.left:
                got = self.left.pop(0)
                if isinstance(got, Exception):
                    raise got
                yield got
    assert list(frames(Source())) == [1, 2, 3]


def test_which_camera():
    iriun, obs, built_in = ("a", "Iriun Webcam"), ("b", "OBS Virtual Camera"), ("c", "FaceTime HD Camera")
    assert choose([iriun, obs]) == iriun and choose([obs, iriun, built_in]) == built_in
    assert choose([("0", "Capture screen 0"), ("1", "Mohammed's iPhone Camera"), ("2", "FaceTime HD Camera")])[0] == "2"
    assert choose([iriun, built_in], "iriun") == iriun
    for cameras, wanted, kind in (([obs], "", "none"), ([], "", "none"), ([iriun], "Logitech", "unknown")):
        with pytest.raises(NoCamera) as e:
            choose(cameras, wanted)
        assert e.value.kind == kind


def test_the_camera_program_goes_when_jarvis_does(tmp_path):
    """However he goes: his end of its input closes."""
    code = "import time, threading; from jarvis.hands import camera; threading.Thread(target=camera._leave_with_jarvis, daemon=True).start(); print('up', flush=True); time.sleep(60)"
    p = subprocess.Popen([sys.executable, "-c", code], stdin=subprocess.PIPE, stdout=subprocess.PIPE, cwd=Path(__file__).resolve().parent.parent)
    assert p.stdout.readline().strip() == b"up"
    p.stdin.close()
    assert p.wait(20) == 0


def test_no_picture_leaves_the_camera_program():
    """It has no way to keep one or send one, but for the download of its models."""
    folder = Path(hands_module.__file__).parent
    code = (folder / "camera.py").read_text(encoding="utf-8") + (folder / "moves.py").read_text(encoding="utf-8")
    for word in (".save(", "write_bytes", "socket", "urllib", "requests", "imwrite", "b64"):
        assert word not in code


# ---------- the switch ----------
class Program:
    """Stands in for the camera program: says what it is told to."""

    def __init__(self, *lines):
        self.lines, self.killed = queue.Queue(), False
        for line in lines:
            self.say(**line)
        self.stdout = iter(self.lines.get, None)

    def say(self, **told):
        self.lines.put(json.dumps(told) + "\n")

    def kill(self):
        self.killed = True
        self.lines.put(None)

    def wait(self, timeout=None):
        return 0


READY = {"event": "ready", "camera": "FaceTime HD Camera"}


def gestures(folder, *lines, **how):
    """(HandGestures, the programs it started)"""
    started = []

    def start():
        started.append(Program(*(lines or (READY,))))
        return started[-1]
    return HandGestures(models=folder / "models", file=folder / "on.json", start=start, **how), started


def until(true):
    end = time.time() + 5
    while not true() and time.time() < end:
        time.sleep(0.01)
    assert true()


@pytest.mark.parametrize("said,asked", [
    ("Turn on hand gestures", "on"), ("Hey Jarvis, turn hand gestures on please", "on"), ("can you turn on the gestures", "on"), ("watch for my hand gestures", "on"),
    ("enable gesture control", "on"), ("Hand gestures off", "off"), ("turn off the hand gestures", "off"), ("stop watching me", "off"), ("stop hand gestures", "off"),
    ("turn off the camera", "camera off"), ("turn the webcam off", "camera off"), ("Are hand gestures on?", "is on"), ("are you watching me?", "is on"), ("can you see me", "is on"),
    ("is your camera on?", "is on"), ("What gestures can I use?", "which"), ("how do hand gestures work", "which"),
    ("open the camera", ""), ("what's a kind gesture for my teacher", ""), ("turn on the lights", ""), ("wave", ""), ("I need a hand", ""), ("stop", "")])
def test_what_is_asked(said, asked):
    assert _asked(said) == asked


def test_the_camera_is_off_until_asked(tmp_path):
    g, started = gestures(tmp_path)
    g.check()
    assert not started and not g.state()["live"] and "off" in g.handle("are hand gestures on?")
    assert g.handle("turn off the camera") is None  # not his: he isn't using it
    said = g.handle("turn on hand gestures")
    assert "FaceTime HD Camera" in said and "never kept" in said
    assert len(started) == 1 and g.state() == {"on": True, "live": True, "seen": False, "done": False, "text": "Camera on"}
    assert "already on" in g.handle("turn on hand gestures") and len(started) == 1
    assert "camera" in g.handle("turn off the camera")
    assert started[0].killed and not g.state()["live"] and not g.on
    g.check()
    assert len(started) == 1


def test_they_stay_on_for_next_time_until_told(tmp_path):
    g, _ = gestures(tmp_path)
    g.handle("turn on hand gestures")
    g.close()
    again, started = gestures(tmp_path)
    again.check()
    assert again.on and len(started) == 1
    again.handle("hand gestures off")
    assert not gestures(tmp_path)[0].on


def test_only_someone_at_the_computer_can_turn_it_on(tmp_path):
    g, started = gestures(tmp_path)
    assert "at the computer" in g.handle("turn on hand gestures", away=True) and not g.on and not started
    g.handle("turn on hand gestures")
    assert "off" in g.handle("hand gestures off", away=True) and not g.on


def test_the_camera_is_let_go_during_a_game(tmp_path):
    g, started = gestures(tmp_path)
    playing = [""]
    g.busy = lambda: playing[0]
    g.handle("turn on hand gestures")
    playing[0] = "Rocket League"
    g.check()
    assert started[0].killed and g.state()["text"] == "Camera off: Rocket League" and "Rocket League" in g.handle("are hand gestures on")
    g.check()
    assert len(started) == 1
    playing[0] = ""
    g.check()
    assert len(started) == 2 and g.state()["live"]


def test_turned_on_during_a_game(tmp_path):
    g, started = gestures(tmp_path)
    g.busy = lambda: "a game"
    assert "once you're done with a game" in g.handle("turn on hand gestures") and g.on and not started


@pytest.mark.parametrize("trouble,said", [
    ({"kind": "none"}, "can't find a camera"), ({"kind": "unknown", "camera": "Logi"}, "called Logi"), ({"kind": "models"}, "internet"),
    ({"kind": "gone", "camera": "Iriun Webcam"}, "open its app")])
def test_no_camera_is_said_and_they_stay_off(tmp_path, trouble, said):
    g, _ = gestures(tmp_path, {"event": "failed", **trouble})
    assert said in g.handle("turn on hand gestures") and not g.on and not gestures(tmp_path)[0].on


def test_a_slow_camera_is_told_of_when_it_comes(tmp_path, monkeypatch):
    monkeypatch.setattr(hands_module, "FIRST_PICTURE", 0.05)
    g, started = gestures(tmp_path, {"event": "fetching"})
    told = []
    g.tell = told.append
    assert "I'll say when" in g.handle("turn on hand gestures")
    started[0].say(**READY)
    until(lambda: told)
    assert "watching" in told[0] and g.on


@pytest.mark.usefixtures("on_a_pc")
def test_a_camera_that_never_comes_is_told_of(tmp_path, monkeypatch):
    monkeypatch.setattr(hands_module, "FIRST_PICTURE", 0.05)
    now, told = [100.0], []
    g, started = gestures(tmp_path, {"event": "fetching"}, clock=lambda: now[0])
    g.tell = told.append
    g.handle("turn on hand gestures")
    until(lambda: started[0].lines.empty())
    now[0] += hands_module.SILENT + 1
    g.check()
    until(lambda: told)
    assert "couldn't get a picture" in told[0] and not g.on and started[0].killed


def test_a_lost_camera_is_tried_again_later_and_quietly(tmp_path):
    now = [100.0]
    g, started = gestures(tmp_path, clock=lambda: now[0])
    told = []
    g.tell = told.append
    g.handle("turn on hand gestures")
    started[0].say(event="failed", kind="gone", camera="Iriun Webcam")
    started[0].lines.put(None)
    until(lambda: not g.state()["live"])
    g.check()
    assert len(started) == 1 and g.on and g.state()["text"] == "Camera lost" and not told
    now[0] += hands_module.TRY_AGAIN + 1
    g.check()
    assert len(started) == 2


def test_a_camera_program_that_hangs_is_started_again(tmp_path):
    now = [100.0]
    g, started = gestures(tmp_path, clock=lambda: now[0])
    g.handle("turn on hand gestures")
    now[0] += hands_module.SILENT + 1
    g.check()
    assert started[0].killed
    now[0] += hands_module.TRY_AGAIN + 1
    g.check()
    assert len(started) == 2


def test_what_the_hud_is_told(tmp_path):
    g, started = gestures(tmp_path)
    shown = []
    g.show = lambda **state: shown.append((state["live"], state["seen"], state["done"], state["text"]))
    g.do = lambda move: {"palm": "Music paused"}.get(move, "")
    g.handle("turn on hand gestures")
    started[0].say(event="hand", seen=True)
    started[0].say(event="move", move="palm")
    until(lambda: (True, True, True, "Music paused") in shown)
    started[0].say(event="picture", ok=False)
    until(lambda: g._note)
    assert "moving picture" in g.handle("are hand gestures on")


# ---------- a call ----------
def test_on_a_call():
    path = "C:#Users#me#AppData#Local#Discord#app-1.0.9#Discord.exe"
    running = lambda: {r"c:\users\me\appdata\local\discord\app-1.0.9\discord.exe"}  # noqa: E731
    assert calls.in_use([(path, 0)], running) and not calls.in_use([(path, 134425079790590933)], running)
    assert not calls.in_use([(path.replace("1.0.9", "1.0.2"), 0)], running)  # left behind by an old version
    assert calls.in_use([("MSTeams_8wekyb3d8bbwe", 0)], set) and not calls.in_use([("C:#Jarvis#python.exe", 0)], set)


# ---------- what each does ----------
class Voice:
    def __init__(self):
        self.speaking, self.said, self.cut = threading.Event(), [], 0
        self.last_interrupted = False

    def interrupt(self):
        self.cut += 1
        self.speaking.clear()

    def resume(self):
        pass

    def say(self, text):
        self.said.append(text)


@pytest.fixture
def room(monkeypatch):
    keys, music, waiting = [], [None], [None]
    monkeypatch.setattr("jarvis.nowplaying.now_playing", lambda: music[0])
    panels = {}
    stage = types.SimpleNamespace(open=panels, hide=panels.clear)
    pc = types.SimpleNamespace(media=lambda what: (keys.append(what), music.__setitem__(0, types.SimpleNamespace(playing=not music[0].playing))))
    brain = types.SimpleNamespace(aloud=None, stage=stage, stop_screen=lambda: False, cancel_pending=lambda: waiting.pop() if waiting else None,
                                  log=types.SimpleNamespace(write=lambda *a, **k: None), actions=types.SimpleNamespace(pc=pc, last_moment=LastMoment(), power=types.SimpleNamespace(stop=lambda: None)))
    voice, bus = Voice(), EventBus()
    jmain._dismissed.clear()
    yield types.SimpleNamespace(act=jmain._by_hand(brain, voice, bus), keys=keys, music=music, waiting=waiting, panels=panels, voice=voice, bus=bus, brain=brain)
    jmain._dismissed.clear()


def song(playing):
    return types.SimpleNamespace(playing=playing)


def test_a_palm_pauses_the_music_and_sets_it_going_again(room):
    room.music[0] = song(True)
    assert room.act("palm") == "Music paused" and room.act("palm") == "Music on"
    assert room.keys == ["play_pause"] * 2


def test_a_palm_never_starts_music(room):
    assert room.act("palm") == ""
    room.music[0] = song(False)
    assert room.act("palm") == "" and room.keys == []


def test_a_palm_stops_him_talking_and_leaves_the_music(room):
    room.music[0] = song(True)
    room.voice.speaking.set()
    assert room.act("palm") == "Stopped talking" and room.voice.cut == 1 and not room.keys and not jmain._dismissed.is_set()


def test_a_wave_dismisses_him(room):
    room.voice.speaking.set()
    room.panels["weather"] = {}
    assert room.act("wave") == "Dismissed"
    assert room.voice.cut == 1 and not room.panels and jmain._dismissed.is_set() and room.voice.said == []


def test_a_wave_puts_the_lyrics_away(room):
    away = []
    room.brain.stage = types.SimpleNamespace(open={}, sky=None, lyrics=types.SimpleNamespace(on=True), hide=lambda: away.append(1))
    assert room.act("wave") == "Dismissed" and away


def test_a_wave_is_a_no(room):
    room.waiting[0] = "Very well, I won't send it."
    assert room.act("wave") == "Dismissed" and room.voice.said == ["Very well, I won't send it."]


def test_a_wave_at_nothing_does_nothing(room):
    room.music[0] = song(True)
    assert room.act("wave") == "" and not room.keys and not jmain._dismissed.is_set()


def test_a_wave_or_a_palm_takes_his_hands_off_the_mouse(room):
    room.brain.stop_screen = lambda: True
    assert room.act("wave") == room.act("palm") == "Stopped"


def test_a_wave_quiets_an_alarm(room):
    jmain._last_request[0] = 0
    room.act("wave")
    assert time.time() - jmain._last_request[0] < 5


def test_being_dismissed_ends_the_wait_for_a_follow_up_but_not_a_sentence():
    quiet, loud = np.zeros(1280, np.int16), np.full(1280, 9000, np.int16)

    class Mic:
        noise_floor = 50

        def __init__(self, frames):
            self.given, self.left = 0, frames

        def flush(self):
            pass

        def frames(self):
            for f in self.left:
                self.given += 1
                yield f
    mic = Mic([quiet] * 200)
    assert record_utterance(mic, start_timeout=30, stop=lambda: mic.given > 5) is None and mic.given == 6
    mic = Mic([loud] * 10 + [quiet] * 40)
    assert record_utterance(mic, stop=lambda: mic.given > 3) is not None


def test_the_page_can_turn_the_camera_off_but_not_on(tmp_path):
    from urllib.request import Request, urlopen

    from jarvis.config import load_config
    from jarvis.hud import Hud

    hud = Hud(load_config(), port=0)
    g, started = gestures(tmp_path)
    hud.brain = types.SimpleNamespace(hands=g)
    url = hud.start(open_window=False)
    try:
        g.handle("turn on hand gestures")
        assert json.load(urlopen(url + "api/info"))["hands"]["live"]
        for sent in (b"{}", b'{"on": true}'):
            assert json.load(urlopen(Request(url + "api/hands", sent, method="POST")))["ok"] and not g.on
    finally:
        hud.stop()
