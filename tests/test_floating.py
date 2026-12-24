"""The small Jarvis over other windows, and the strip before a message goes. The windows themselves: tests/live_floating.py."""
import json
import sys
import time
from types import SimpleNamespace

import numpy as np
import pytest

from jarvis.hud import EventBus, float_pictures
from jarvis.hud.floating import Floating, Show, _last_question
from jarvis.hud.stage import Stage
from jarvis.last_moment import Leaving

ECHO = [sys.executable, "-c", "import sys\nfor l in sys.stdin:\n    sys.stderr.write(l)\n    if 'leaving' in l: print('undo', flush=True)"]


@pytest.fixture
def small():
    bus = EventBus()
    bus.state = "idle"
    stage = Stage(bus)
    f = Floating(bus, stage, command=["-"], minimised=lambda: True, covered=lambda: False)
    f.sent = []
    f._send = lambda m: f.sent.append(m) or True
    f._proc = object()
    return f


def orb(f):
    f.look()
    return f.sent[-1]["orb"] if f.sent else None


def test_he_floats_only_while_his_window_is_minimised(small):
    assert orb(small)["mood"] == "idle"
    small.look()
    assert len(small.sent) == 1, "the same again isn't sent"
    small.minimised = lambda: False
    assert orb(small) is None


@pytest.mark.parametrize("why", ["game", "film", "lock", "offline", "off"])
def test_he_is_hidden_where_he_would_be_in_the_way(small, why):
    if why == "game":
        small.game = lambda: True
    elif why == "film":
        small.covered = lambda: True
    elif why == "lock":
        small.stage.lock = SimpleNamespace(up=True)
    elif why == "offline":
        small.bus.state = "offline"
    else:
        small.on = False
    small.look()
    assert small.sent == []


def test_he_says_what_he_is_working_on(small):
    small.bus.state = "thinking"
    small.stage.request = "find my last chemistry worksheet"
    scene = orb(small)
    assert (scene["mood"], scene["title"], scene["text"]) == ("work", "Working on it", "find my last chemistry worksheet")
    small.stage.task = {"state": "working", "steps": [{"tool": "find_file", "label": "Finding your last chemistry worksheet", "state": "doing"}]}
    assert orb(small)["text"] == "Finding your last chemistry worksheet"
    small.stage.task["steps"][0]["tool"] = "use_screen"
    assert orb(small)["title"] == "", "the strip at the top says that"


def test_he_shows_that_he_listens_talks_and_waits(small):
    small.bus.mic = {"mode": "open"}
    assert orb(small)["mood"] == "hear"
    small.bus.voice = True
    assert orb(small)["mood"] == "talk"
    small.bus.voice, small.bus.mic = False, {"mode": "wake"}
    small.stage.task = {"state": "waiting", "question": "To Omar: “I'm late.” Shall I send it?", "steps": []}
    assert (orb(small)["title"], orb(small)["text"]) == ("Waiting for you", "Shall I send it?")


@pytest.mark.parametrize("said, last", [("Shall I send it?", "Shall I send it?"), ("", ""), ("It says: hello. Send it to Omar?", "Send it to Omar?")])
def test_only_the_question_itself_is_shown(said, last):
    assert _last_question(said) == last


def test_undo_comes_back_from_the_process_and_games_get_no_strip():
    f = Floating(EventBus(), Stage(EventBus()), command=ECHO)
    undone = []
    f.undo = lambda: undone.append(1)
    assert f.leaving(Leaving("Omar", "hi", "WhatsApp"), 5)
    until = time.time() + 10
    while not undone and time.time() < until:
        time.sleep(0.02)
    f._proc.stdin.close()
    assert undone
    f.game = lambda: True
    assert not f.leaving(Leaving("Omar", "hi", "WhatsApp"), 5)


def test_a_process_that_keeps_ending_is_given_up_on():
    f = Floating(EventBus(), Stage(EventBus()), command=[sys.executable, "-c", ""])
    until = time.time() + 20
    while f.available and time.time() < until:
        f.leaving(Leaving("Omar", "hi", "WhatsApp"), 5)
        time.sleep(0.02)
    assert not f.available and f._starts == 3
    assert not f.leaving(Leaving("Omar", "hi", "WhatsApp"), 5)


@pytest.mark.parametrize("said, on, corner", [
    ("hide the orb", False, "bottom-right"), ("show the orb", True, "bottom-right"), ("move the orb to the top left", True, "top-left"),
    ("put the orb in the bottom left corner", True, "bottom-left"), ("move the floating Jarvis to the left", True, "bottom-left"), ("move the orb to the top", True, "top-right")])
def test_he_is_moved_and_hidden_by_voice(small, said, on, corner):
    small.stage.floating = small
    assert small.stage.command(said)
    assert (small.on, small.corner) == (on, corner)


class Pane:
    def __init__(self, click=None):
        self.click, self.up, self.shown = click, False, None

    def show(self, picture, x, y, seen):
        self.up, self.shown = True, (picture, x, y, seen)

    def hide(self):
        self.up = False


class Screen:
    scale, dots, top_gap = 1.0, 1, 0

    def __init__(self):
        self.at, self.undo = (0, 0), None

    def pane(self, click=None): return Pane(click)
    def area(self): return SimpleNamespace(full=(0, 0, 1920, 1080), work=(0, 0, 1920, 1040))
    def mouse(self): return self.at
    def escape(self, undo): self.undo = undo


def drawn(show, seconds=1.5):
    for _ in range(int(seconds / 0.1)):
        show.last -= 0.1
        show.draw()


def test_he_is_drawn_in_his_corner_and_fades_by_the_mouse():
    screen = Screen()
    show = Show(screen, lambda: None)
    show.told({"orb": {"mood": "work", "title": "Working on it", "text": "Finding it", "corner": "bottom-right", "tones": "gold"}})
    drawn(show)
    picture, x, y, seen = show.him.shown
    assert x + picture.shape[1] <= 1920 and y + picture.shape[0] <= 1040 and seen == 1
    card, cx, _, _ = show.card.shown
    assert cx + card.shape[1] <= x + 10
    screen.at = (x + 95, y + 95)
    drawn(show)
    assert show.him.shown[3] < 0.15
    show.told({"orb": None})
    drawn(show)
    assert not show.him.up and not show.card.up and not show.busy()


def test_only_the_button_stops_it():
    screen, undone = Screen(), []
    show = Show(screen, lambda: undone.append(1))
    show.told({"leaving": {"who": "Omar", "words": "hi", "app": "WhatsApp", "seconds": 5}})
    drawn(show, 0.2)
    assert show.strip.up and screen.undo
    show.strip.click(100, 40)
    assert not undone
    x, y, w, h = float_pictures.UNDO
    show.strip.click(x + w / 2, y + h / 2)
    assert undone
    show.told({"leaving": None})
    assert not show.strip.up and screen.undo is None
    show.strip.click(x + w / 2, y + h / 2)
    assert len(undone) == 1


def test_pictures_are_see_through_and_never_brighter_than_their_alpha():
    for picture in (float_pictures.orb(190, 1.0, float_pictures.TONES["gold"], 1.4), float_pictures.card("Listening", "", 1.0), float_pictures.strip("Omar", "hi", "WhatsApp", 0.5, 0, 1.25)):
        assert picture.dtype == np.uint8 and (picture[..., :3].max(-1) <= picture[..., 3]).all()
    assert float_pictures.orb(190, 0, float_pictures.TONES["gold"])[0, 0].sum() == 0


def test_arabic_is_left_out_rather_than_drawn_as_boxes():
    assert float_pictures.drawable("عمر") == "" and float_pictures.drawable("See you 🙂 at 6") == "See you at 6"
    float_pictures.strip("عمر", "مرحبا", "WhatsApp", 1, 0, 1)


def test_messages_to_the_process_are_plain_json(small):
    small.bus.state = "thinking"
    small.stage.request = "ask عمر"
    assert json.loads(json.dumps(orb(small)))["text"] == "ask عمر"
