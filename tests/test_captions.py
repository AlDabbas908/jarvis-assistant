"""His answers in a box over the game: when it shows, what is in it, and when it is left out."""
import json
import sys

import pytest

from jarvis import games
from jarvis.gaming import GameMode
from jarvis.hud import EventBus
from jarvis.hud.captions import LONGEST, Captions, corner, short
from jarvis.hud.overlay import Overlay


class Box:
    available, _proc = True, None

    def __init__(self):
        self.shown = []

    def _send(self, m):
        self.shown.append(m)

    def hide(self):
        self.shown.append({"hide": True})


@pytest.fixture
def c(tmp_path):
    front = {"game": ("Hades", 7)}
    g = GameMode("sir", look=lambda: front["game"], alive=lambda pid: True, clock=lambda: 0.0)
    g.check()
    g.check()
    box = Box()
    c = Captions(g, tmp_path / "captions.json", guarded=lambda game: game == "Valorant", pipe=lambda: box, clock=lambda: 1000.0)
    c.box, c.front = box, front
    return c


def feed(c, *events):
    bus = EventBus()
    bus.taps.append(c.tap)
    for name, data in events:
        bus.publish(name, **data)
    while not c._told.empty():
        c.take(*c._told.get())


HEARD, REPLY = ("heard", {"text": "who is Hypnos?"}), ("reply", {"text": "**Sleep**, sir."})


def test_the_question_then_the_answer(c):
    feed(c, HEARD, ("state", {"state": "thinking"}), REPLY, ("state", {"state": "idle"}))
    first, then = c.box.shown
    assert (first["heard"], first["text"], first["place"]) == ("who is Hypnos?", "...", "top right")
    assert (then["heard"], then["text"]) == ("who is Hypnos?", "Sleep, sir.") and 3 < then["for"] < 6


def test_a_question_with_no_answer_goes_and_a_reminder_shows_alone(c):
    feed(c, HEARD, ("state", {"state": "idle"}), ("reply", {"text": "Your timer is done."}))
    assert c.box.shown[1] == {"hide": True} and c.box.shown[2]["heard"] == ""


def test_a_message_that_can_still_be_stopped(c):
    feed(c, ("leaving", {"on": True, "who": "Omar", "seconds": 8}), ("leaving", {"on": False}))
    assert [(m["text"], m["for"]) for m in c.box.shown] == [("Sending to Omar. Say \"undo\" to stop it.", 8.0)]


def test_nothing_without_a_game_in_front_or_with_it_off(c):
    c.gaming._seen = -100.0  # on the desktop, the game behind
    feed(c, HEARD, REPLY)
    c.gaming._seen, c.on = 0.0, False
    feed(c, HEARD, REPLY)
    assert c.box.shown == []


def test_long_answers_are_cut():
    text = short("word " * 200)
    assert len(text) < LONGEST + 40 and text.endswith("word... The rest is in my window.")


def play(c, name):
    c.front["game"] = (name, 8)
    for _ in range(3):
        c.gaming.check()


def test_left_out_where_there_is_an_anti_cheat_until_he_says_so(c):
    play(c, "Valorant")
    feed(c, HEARD, REPLY)
    assert c.box.shown == []
    assert c.handle("show them anyway") is None  # nothing was asked
    assert "anti-cheat" in c.handle("Show your answers over my game, please")
    assert "Valorant only" in c.handle("show them anyway")
    feed(c, HEARD, REPLY)
    assert len(c.box.shown) == 2
    assert Captions(c.gaming, c.file).anyway == {"Valorant"}


def test_by_voice_and_kept(c):
    assert "bottom left" in c.handle("Can you move your answers to the lower left corner?")
    assert "off your game" in c.handle("Stop showing your answers over my game")
    again = Captions(c.gaming, c.file)
    assert (again.on, again.place) == (False, "bottom left")
    assert "turned off" in c.handle("why can't I see your answers?")
    assert "bottom left" in c.handle("turn on game captions")
    assert "borderless" in c.handle("why can't I see your answers over my game?")
    for other in ("turn off captions", "turn on the captions", "show me the answers", "show my game", "move the window to the top left", "hide that"):
        assert c.handle(other) is None, other


def test_broken_choices_are_ignored(tmp_path, c):
    for bad in ("not json", "[]", '{"place": "moon", "anyway": 3}'):
        (tmp_path / "bad.json").write_text(bad)
        assert Captions(c.gaming, tmp_path / "bad.json").place == "top right"


def test_the_process_ends_with_the_game(c):
    c._make = lambda: Overlay([sys.executable, "-c", "import sys; sys.stdin.read()"])
    feed(c, REPLY)
    proc = c._pipe._proc
    c.game("Hades")
    c.game(None)
    feed(c)
    assert proc.poll() == 0 and c._pipe is None


def test_anti_cheats_are_known_by_their_process(monkeypatch):
    psutil = pytest.importorskip("psutil")

    class P:
        def __init__(self, name):
            self.info = {"name": name}

    def running(*names):
        monkeypatch.setattr(psutil, "process_iter", lambda what: [P(n) for n in names])
        return games.guarded("Hades")
    assert running("BEService_x64.exe") and running("EasyAntiCheat_EOS.exe") and running("vgc.exe")
    assert not running("vgtray.exe", "steam.exe", None) and games.guarded("Valorant")
    monkeypatch.setattr(psutil, "process_iter", lambda what: 1 / 0)
    assert games.guarded("Hades")  # not known, so careful


def test_the_corners_on_a_second_monitor():
    area = (1920, 0, 3840, 1080)
    assert [corner(p, area, (400, 100), 20) for p in ("top right", "top left", "bottom right", "bottom left")] == \
        [(3420, 20), (1940, 20), (3420, 960), (1940, 960)]
