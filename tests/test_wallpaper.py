"""Jarvis as the live wallpaper. Real windows: tests/live_wallpaper.py."""
import json
import threading
import time
from types import SimpleNamespace

import pytest

from jarvis.hud import EventBus
from jarvis.hud import wall_windows
from jarvis.hud.stage import Stage
from jarvis.hud.wallpaper import Wallpaper, title
from jarvis.music_pulse import MusicPulse
from jarvis.personality import normalize

ONE = wall_windows.Screen((0, 0, 1920, 1080), (0, 0, 1920, 1040), True)
TWO = wall_windows.Screen((1920, 0, 3840, 1080), (1920, 0, 3840, 1040), False)


class Windows:
    """A desktop with nothing real on it."""

    def __init__(self, *screens):
        self.all, self.titles, self.hung_at, self.by = list(screens) or [ONE], {}, {}, []
        self.is_locked, self.front, self.given, self.repainted, self.refuses = False, 1, [], 0, False
        self.covered = wall_windows.covered

    def real_pixels(self): pass
    def screens(self): return self.all
    def there(self, h): return h in self.titles
    def find(self, t): return next((h for h, x in self.titles.items() if x == t), None)
    def place(self): return "desktop"
    def hung(self, h, at, box): return self.hung_at.get(h) == box
    def in_front(self): return self.front
    def owner(self, h): return 77 if h == 50 else 0
    def give_back(self, h): self.given.append(h); self.front = h
    def hang_out_of_sight(self, h): pass
    def take_down(self, h): del self.titles[h]
    def repaint(self): self.repainted += 1
    def locked(self): return self.is_locked
    def covering(self): return self.by

    def hang(self, h, at, box):
        if not self.refuses:
            self.hung_at[h] = box
        return not self.refuses


def make(tmp_path, *screens, opens=True, **options):
    windows, opened = Windows(*screens), []

    def open_(command, **_):
        opened.append(command)
        n = int(command[1].split("wallpaper=")[1][0])
        windows.front = 50  # a new window takes the keyboard
        if opens:
            windows.titles[100 * n] = title(n)
        return SimpleNamespace(pid=77, poll=lambda: None, terminate=lambda: windows.titles.clear())
    wall = Wallpaper(EventBus(), tmp_path / "wallpaper", lambda: "http://127.0.0.1:7777/", browsers=lambda: ["edge"], windows=windows, open_=open_, **options)
    return wall, windows, opened


def ask(wall, said):
    stage = Stage(EventBus())
    stage.wallpaper = wall
    return stage.command(said)


@pytest.mark.parametrize("said, where", [
    ("Be my wallpaper", "main"), ("Jarvis, be my wallpaper please", "main"), ("Can you be my live wallpaper?", "main"), ("Become my desktop background", "main"),
    ("Make yourself my wallpaper", "main"), ("Set yourself as my wallpaper", "main"), ("I want you to be my wallpaper", "main"), ("I want you as my wallpaper", "main"),
    ("Put yourself on my desktop", "main"), ("Live behind my desktop icons", "main"), ("Turn on the live wallpaper", "main"), ("Go back to being my wallpaper", "main"),
    ("Be my wallpaper on both screens", "all"), ("Be my wallpaper on all of my monitors", "all"), ("Be my wallpaper on my other screen", "other"), ("Be the wallpaper on the second monitor", "other")])
def test_asked_to_be_the_wallpaper(tmp_path, said, where):
    wall, _, _ = make(tmp_path)
    assert "icons" in ask(wall, said)
    assert (wall.on, wall.where) == (True, where)
    assert (lambda w: (w.on, w.where))(make(tmp_path)[0]) == (True, where), "it is remembered"


@pytest.mark.parametrize("said", ["Stop being my wallpaper", "Get off my wallpaper", "Take yourself off my desktop", "Turn off the live wallpaper", "Wallpaper off",
                                  "Give me my old wallpaper back", "Give me back my normal wallpaper", "Bring back my wallpaper", "Put my wallpaper back"])
def test_asked_to_stop(tmp_path, said):
    wall, _, _ = make(tmp_path, on=True)
    assert ask(wall, said) == "Your own wallpaper's back." and not wall.on
    assert not make(tmp_path, on=True)[0].on, "that is remembered, whatever the settings say"


@pytest.mark.parametrize("said", ["Change my wallpaper", "My wallpaper", "Set my wallpaper to a picture of Petra", "Find me a wallpaper of Petra", "What's my wallpaper?", "Show the desktop",
                                  "Turn on", "Be my teacher", "Be my friend", "Give me my wallpaper", "Put a new background on my slides", "Put my old wallpaper back"])
def test_other_things_are_left_alone(tmp_path, said):
    wall, _, _ = make(tmp_path)
    assert wall.command(normalize(said)) is None and not wall.on


def test_he_says_when_he_cannot(tmp_path):
    wall, _, _ = make(tmp_path)
    wall.available = False
    assert "only be the wallpaper on Windows" in ask(wall, "be my wallpaper") and not wall.on
    wall.available, wall.browsers = True, lambda: []
    assert "Edge or Chrome" in ask(wall, "be my wallpaper") and not wall.on


def test_hung_up_once_and_the_keyboard_handed_back(tmp_path):
    wall, windows, opened = make(tmp_path)
    wall.look()
    assert not opened
    wall.turn(True)
    wall.look()
    wall.look()
    assert len(opened) == 1 and opened[0][1] == "--app=http://127.0.0.1:7777/?wallpaper=1" and f"--user-data-dir={tmp_path / 'wallpaper'}" in opened[0]
    assert windows.hung_at == {100: ONE.full} and windows.front == 1
    wall.turn(False)
    wall.look()
    assert not windows.titles and windows.repainted == 1


def test_which_screens(tmp_path):
    wall, windows, _ = make(tmp_path, ONE, TWO)
    for where, there in (("all", {100, 200}), ("other", {200}), ("main", {100})):
        wall.turn(True, where)
        wall.look()
        assert set(windows.titles) == there
    windows.all = [ONE]  # the second one was unplugged
    wall.turn(True, "other")
    wall.look()
    assert set(windows.titles) == {100}


def test_his_window_from_before_is_used_again(tmp_path):
    wall, windows, opened = make(tmp_path, on=True)
    windows.titles[9] = title(1)  # he has only restarted
    wall.look()
    assert not opened and windows.hung_at == {9: ONE.full}
    del windows.titles[9]  # Explorer restarted, and took it along
    wall.look()
    assert len(opened) == 1 and set(windows.titles) == {100}


def test_he_gives_up_instead_of_opening_windows_for_ever(tmp_path, monkeypatch):
    monkeypatch.setattr("jarvis.hud.wallpaper.START_SECONDS", 0.01)
    wall, _, opened = make(tmp_path, opens=False, on=True)
    for _ in range(8):
        wall.look()
    assert len(opened) == 3 and wall.trouble
    wall.turn(True)
    wall.look()
    assert len(opened) == 4
    wall, windows, _ = make(tmp_path, on=True)
    windows.refuses = True
    wall.look()
    assert wall.trouble and not windows.titles


def test_a_page_that_never_came_up_is_opened_again(tmp_path, monkeypatch):
    wall, windows, opened = make(tmp_path, on=True)
    wall.look()
    monkeypatch.setattr("jarvis.hud.wallpaper.JOIN_SECONDS", -1)
    wall.look()
    assert not windows.titles
    wall.look()
    assert len(opened) == 2 and windows.titles
    wall.joined(1)
    wall.look()
    assert len(opened) == 2 and windows.titles
    windows.titles.clear()
    for _ in range(12):  # it never works
        wall.look()
    assert len(opened) == 5 and wall.trouble and not windows.titles


def test_still_when_nobody_can_see_him(tmp_path):
    wall, windows, _ = make(tmp_path, ONE, TWO, on=True, where="all")
    pages = [wall.bus.subscribe(wall.quiet(n), behind=True) for n in (1, 2)]
    playing = []
    wall.game, wall.lock = lambda: bool(playing), SimpleNamespace(up=False)
    said = lambda: [(m["screen"], m["draw"]) for m in iter(lambda: pages[0].get_nowait() if not pages[0].empty() else None, None) if m["event"] == "wallpaper"]
    wall.look()
    assert said() == [] and wall.bus.wants("music") and not wall.bus.watched()
    windows.by = [ONE.work]
    wall.look()
    assert said() == [(1, False)] and wall.bus.wants("music")
    playing.append("Rocket League")
    wall.look()
    assert said() == [(2, False)] and not wall.bus.wants("music") and not MusicPulse(wall.bus).wanted()
    playing.clear()
    windows.by = []
    wall.look()
    assert said() == [(1, True), (2, True)] and MusicPulse(wall.bus).wanted()
    for away in ("lock", "Windows"):
        wall.lock.up, windows.is_locked = away == "lock", away == "Windows"
        wall.look()
        assert said() == [(1, False), (2, False)]
        wall.lock.up = windows.is_locked = False
        wall.look()
        said()


def test_no_window_is_opened_during_a_game(tmp_path):
    wall, windows, opened = make(tmp_path)
    wall.game = lambda: True
    assert "game is over" in wall.turn(True)
    wall.look()
    assert not opened
    wall.game = lambda: False
    wall.look()
    assert len(opened) == 1


def test_goodbye_gives_the_desktop_back_and_a_restart_does_not(tmp_path):
    for goodbye in (False, True):
        wall, windows, _ = make(tmp_path / str(goodbye), on=True)
        stop = threading.Event()
        going = threading.Thread(target=wall.run, args=(stop,))
        going.start()
        until = time.monotonic() + 5
        while not windows.hung_at and time.monotonic() < until:
            time.sleep(0.01)
        wall.bus.publish("state", state="offline", **({"goodbye": True} if goodbye else {}))
        stop.set()
        going.join(6)
        assert not going.is_alive() and bool(windows.titles) != goodbye


def test_covered():
    c = wall_windows.covered
    box = (0, 0, 1920, 1040)
    assert not c(box, []) and c(box, [(-8, -8, 1928, 1048)]) and c(box, [(0, 0, 960, 1040), (960, 0, 1920, 1040)])
    assert not c(box, [(0, 0, 960, 1040)]) and not c(box, [(200, 100, 1700, 900)]) and not c(box, [(1920, 0, 3840, 1080)])


def test_the_settings_and_what_was_asked(tmp_path):
    (tmp_path / ".jarvis_wallpaper.json").write_text(json.dumps({"on": True, "where": "nonsense"}))
    wall, _, _ = make(tmp_path, where="other")
    assert wall.on and wall.where == "other"
    (tmp_path / ".jarvis_wallpaper.json").write_text("{broken")
    assert not make(tmp_path)[0].on


def test_the_model_can_do_it_too(tmp_path):
    wall, _, _ = make(tmp_path)
    stage = Stage(EventBus())
    with pytest.raises(ValueError):
        stage.act("wallpaper on")
    stage.wallpaper = wall
    assert "icons" in stage.act("wallpaper on") and wall.on
    stage.act("wallpaper off")
    assert not wall.on
