"""His own window: opening it, filling the screen, leaving that, and his icon (hud/window.py, app_icon.py). With a stand-in browser."""
import json
import plistlib
import subprocess
import sys
import threading
import time
import types
import urllib.request
from pathlib import Path

import pytest

from jarvis import app_icon
from jarvis.hud import EventBus, Hud
from jarvis.hud import window as own
from jarvis.hud.stage import Stage
from jarvis.hud.window import AppWindow

URL = "http://127.0.0.1:7777/"


class Browser:
    """Stands in for _Browser: one window, and what it was asked."""

    def __init__(self, state="normal", page=True):
        self.state, self.there, self.asked = state, page, []

    def __call__(self, folder):
        return self

    def __enter__(self):
        return self

    def __exit__(self, *_):
        pass

    def page(self, url):
        return {"targetId": "1", "url": url} if self.there else None

    def window(self, url):
        if not self.there:
            raise own._Gone("closed")
        return {"windowId": 7, "bounds": {"windowState": self.state}}

    def ask(self, method, **params):
        self.state = params["bounds"]["windowState"]
        self.asked.append(self.state)


@pytest.fixture
def made(tmp_path, monkeypatch):
    def make(state="normal", page=True, covered=False, app=None, **more):
        browser, bus = Browser(state, page), EventBus()
        monkeypatch.setattr(own, "_Browser", browser)
        monkeypatch.setattr("jarvis.hud.stage.hud_window", lambda what: browser.moved.append(what) or True)
        browser.moved, browser.opened = [], []
        folder = tmp_path / "workspace/window"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "DevToolsActivePort").write_text("1\n/x")

        def open_(command, **how):
            browser.opened.append((command, how))
            browser.there = True
            (folder / "DevToolsActivePort").write_text("1\n/x")
        w = AppWindow(bus, folder, browsers=lambda: [Path("edge.exe")], covered=lambda: covered, app=lambda: app, open_=open_, **more)
        w.url = URL
        w._brand = lambda: None
        w.in_front = lambda: True
        return w, browser
    return make


def news(q, seconds=3):
    """The next thing the page is told, without when."""
    return {k: v for k, v in q.get(timeout=seconds).items() if k != "time"}


def until(what, seconds=3):
    end = time.monotonic() + seconds
    while not what() and time.monotonic() < end:
        time.sleep(0.01)
    return what()


def test_he_opens_filling_the_screen(made):
    w, b = made(page=False)
    assert w.open(URL) and until(lambda: w.full)
    command, _ = b.opened[0]
    assert f"--app={URL}" in command and f"--user-data-dir={w.folder}" in command and b.asked == ["fullscreen"]
    assert w.open(URL) and until(lambda: b.moved == ["front"]) and len(b.opened) == 1  # it is there: no second one


def test_or_in_a_window_if_he_is_set_to(made):
    w, b = made(page=False, fullscreen=False)
    heard = w.bus.subscribe()
    w.open(URL)
    assert news(heard) == {"event": "window", "can": True, "full": False} and not b.asked


def test_never_over_a_game(made, monkeypatch):
    w, b = made(page=False)
    monkeypatch.setattr(own, "LOOK_EVERY", 0.01)
    w._tuck_away = lambda before: b.moved.append("away")
    playing = [1]
    w.covered = lambda: bool(playing)
    assert w.open(URL) and w.open(URL)
    time.sleep(0.05)
    assert not b.opened  # the browser would take the keyboard
    playing.clear()
    assert until(lambda: w.due) and len(b.opened) == 1 and b.moved == ["away"] and not b.asked
    playing.append(1)
    w.told({"seen": True})
    assert w.due and not b.asked
    playing.clear()
    w.told({"seen": True})
    assert until(lambda: b.asked == ["fullscreen"]) and not w.due
    w.fill(False)
    w.told({"seen": True})  # once left, it isn't filled again
    time.sleep(0.05)
    assert b.asked == ["fullscreen", "normal"]


def test_from_minimised_it_goes_by_way_of_an_ordinary_window(made):
    w, b = made(state="minimized")
    assert w.fill(True) and b.asked == ["normal", "fullscreen"]
    assert w.fill(True) and len(b.asked) == 2


@pytest.mark.parametrize("said, fills", [
    ("fill the screen", True), ("go full screen", True), ("fullscreen", True), ("run in full screen", True), ("be full screen", True), ("full screen yourself", True),
    ("make yourself full screen", True), ("maximise yourself", True), ("put the hud in full screen", True), ("go into full screen mode", True),
    ("leave full screen", False), ("exit fullscreen", False), ("come out of full screen", False), ("get yourself out of full screen", False), ("go back to a window", False),
    ("stop filling the screen", False), ("stop being full screen", False), ("turn off full screen", False), ("exit full screen mode", False)])
def test_what_he_understands(made, said, fills):
    w, b = made(state="normal" if fills else "fullscreen")
    w.full = not fills
    assert w.command(said) and b.asked == ["fullscreen" if fills else "normal"]


@pytest.mark.parametrize("said", ["full screen the video", "is there a full screen game", "show the weather", "what is full screen", "minimise yourself", "go back to the window seat",
                                  "take a screenshot of the full screen", "close the window", "open a window"])
def test_what_is_about_something_else(made, said):
    assert made()[0].command(said) is None


def test_with_another_window_in_front_that_one_is_meant(made):
    w, b = made()
    w.in_front = lambda: False
    assert w.command("go full screen") is None and w.command("leave full screen") is None
    assert w.command("make yourself full screen") and w.command("go back to a window") and b.asked == ["fullscreen", "normal"]


def test_asked_for_in_a_game_he_waits(made):
    w, b = made(covered=True)
    w.in_front = lambda: False
    assert "next look" in w.command("make yourself full screen") and w.due and not b.asked


def test_the_stage_passes_it_on(made):
    w, b = made()
    stage = Stage(w.bus, window=w.move)
    stage.own_window = w
    assert stage.command("Go full screen") and stage.command("leave full screen please") == "Back in a window."
    assert stage.act("fullscreen on") and stage.act("fullscreen off") == "Back in a window."
    w.in_front = lambda: False
    assert stage.command("go full screen") is None  # F11, for the window in front
    b.there = False  # an ordinary tab: as it always was
    assert stage.command("go full screen") == "Full size." and b.moved[-1] == "maximise"


def test_the_app_on_a_mac(made, monkeypatch, tmp_path):
    ran = []
    monkeypatch.setattr(own.subprocess, "run", lambda c, **k: ran.append(c) or types.SimpleNamespace(returncode=0))
    w, b = made(page=False, app=Path("/A/Jarvis.app"))
    left = lambda: json.loads((tmp_path / "workspace/app_window.json").read_text())
    assert w.open(URL) and ran == [["open", "-a", str(Path("/A/Jarvis.app"))]] and not b.opened
    assert left()["fill"] and left()["fullscreen"] and left()["url"] == URL and not left()["quiet"]
    heard = w.bus.subscribe()
    w.told({"app": True, "full": True, "away": False, "front": True})
    assert news(heard) == {"event": "window", "can": True, "full": True}
    w.fill(False)
    assert heard.get_nowait()["do"] == "leave"
    assert w.move("minimise") and heard.get_nowait()["do"] == "minimise"
    assert w.move("restore") and "fill" not in left()  # brought back as it was
    w.covered = lambda: True
    w.open(URL)
    assert ran[-1][1] == "-g" and left()["quiet"]
    w.told({"app": False})  # closed
    assert not w.mine()


def test_the_page_tells_him(tmp_path):
    hud = Hud(types.SimpleNamespace(raw={}, routes={}, router={}), port=0)
    hud.window.folder = tmp_path / "none"
    url = hud.start(open_window=False)

    def post(origin=None, **sent):
        ask = urllib.request.Request(f"{url}api/window", json.dumps(sent).encode(), {"Origin": origin} if origin else {})
        return json.loads(urllib.request.urlopen(ask).read())
    try:
        assert post(full=True)["ok"] and hud.window.full and hud.window.info() == {"can": False, "full": True}
        assert not post(do="format the disk")["ok"]
        with pytest.raises(urllib.error.HTTPError):
            post(origin="http://evil.example", full=False)
        for icon, kind in (("jarvis.ico", "image/x-icon"), ("jarvis.png", "image/png")):
            got = urllib.request.urlopen(f"{url}icon/{icon}")
            assert got.headers["Content-Type"] == kind and len(got.read()) > 1000
    finally:
        hud.stop()


def test_a_window_from_before_is_swapped_for_his_own(monkeypatch):
    from jarvis import hud as jhud

    opened = []
    monkeypatch.setattr(jhud, "open_app_window", opened.append)
    hud = Hud(types.SimpleNamespace(raw={}, routes={}, router={}), port=0)
    hud.bus.subscribe()
    hud.window.take_over = lambda: False
    hud._open_unless_back("url")
    assert not opened
    hud.window.take_over = lambda: True
    hud._open_unless_back("url")
    assert opened == ["url"]


# ---------- his icon ----------
def test_the_icons_hold_every_size():
    from PIL import Image

    sizes = Image.open(app_icon.ROOT / app_icon.ICO).info["sizes"]
    assert {(16, 16), (24, 24), (32, 32), (48, 48), (256, 256)} <= sizes
    assert Image.open(app_icon.ROOT / app_icon.ICNS).size[0] >= 512


@pytest.fixture
def mac(monkeypatch, tmp_path):
    root, app = tmp_path / "Jarvis", tmp_path / "Applications/Jarvis.app"
    for f in (app_icon.SWIFT, app_icon.ICNS):
        (root / f).parent.mkdir(parents=True, exist_ok=True)
        (root / f).write_bytes(b"x")
    monkeypatch.setenv("JARVIS_APP", str(app))
    state = types.SimpleNamespace(tools=True, root=root, app=app)

    def run(command, **_):
        ok = types.SimpleNamespace(returncode=0, stdout="", stderr="")
        if command[0] == "xcode-select":
            ok.returncode = 0 if state.tools else 2
        elif command[0] == "xcrun":
            Path(command[-1]).write_bytes(b"built")
        elif command[0] == "osacompile":
            (Path(command[2]) / "Contents/Resources").mkdir(parents=True)
            (Path(command[2]) / "Contents/Info.plist").write_bytes(plistlib.dumps({"CFBundleExecutable": "applet"}))
        elif command[0] == "osadecompile":
            ok.stdout = f'open -a Terminal "{state.old}"'
        return ok
    monkeypatch.setattr(app_icon.subprocess, "run", run)
    monkeypatch.setattr(app_icon.os, "uname", lambda: types.SimpleNamespace(machine="arm64"), raising=False)
    return state


def test_the_mac_app(mac):
    assert not app_icon._mac(False, True, mac.root) and not mac.app.exists()  # as he starts, nothing is added
    assert app_icon._mac(False, False, mac.root) and app_icon.mac_app(mac.root) == mac.app
    info = app_icon._info(mac.app)
    assert info["JarvisHome"] == str(mac.root) and info["CFBundleExecutable"] == "Jarvis"
    assert not app_icon._mac(False, True, mac.root)  # up to date
    (mac.root / app_icon.SWIFT).write_bytes(b"newer")
    assert app_icon._mac(False, True, mac.root)
    other = mac.root.parent / "Test copy"
    assert app_icon.mac_app(other) is None and not app_icon._mac(True, False, other) and mac.app.exists()
    assert app_icon._mac(True, False, mac.root) and not mac.app.exists()


def test_without_apples_tools_it_only_starts_him(mac):
    mac.tools = False
    assert app_icon._mac(False, False, mac.root) and mac.app.exists() and app_icon.mac_app(mac.root) is None
    assert app_icon._info(mac.app)["CFBundleIconFile"] == "Jarvis"


def test_the_app_from_the_first_installer_becomes_this_one(mac):
    (mac.app / "Contents").mkdir(parents=True)
    (mac.app / "Contents/Info.plist").write_bytes(plistlib.dumps({"CFBundleExecutable": "applet"}))
    mac.old = "/somebody/else"
    assert not app_icon._mac(False, True, mac.root)
    assert "alone" in app_icon._mac(False, False, mac.root)[0]
    mac.old = mac.root / "run_jarvis.command"
    assert app_icon._mac(False, True, mac.root) and app_icon.mac_app(mac.root)


def test_refreshing_is_tried_once_for_each_version(monkeypatch, tmp_path):
    tried = []
    monkeypatch.setattr(app_icon, "install", lambda **k: tried.append(k) or [])
    app_icon.refresh(tmp_path)
    app_icon.refresh(tmp_path)
    assert tried == [{"only_mine": True}]


@pytest.mark.skipif(sys.platform != "win32", reason="Windows' shortcuts")
def test_windows_shortcuts(tmp_path):
    root, places = tmp_path / "Jarvis", [tmp_path / "Desktop/Jarvis.lnk", tmp_path / "Start/Jarvis.lnk"]
    (root / app_icon.ICO).parent.mkdir(parents=True)
    (root / app_icon.ICO).write_bytes((app_icon.ROOT / app_icon.ICO).read_bytes())
    (root / "run_jarvis.bat").write_text("rem")
    assert not app_icon._windows(False, True, root, places) and not places[0].exists()
    assert len(app_icon._windows(False, False, root, places)) == 2 and app_icon._same(app_icon._starts(places[0]), root / "run_jarvis.bat")
    link = app_icon._link(places[1])
    assert link.GetIconLocation()[0].endswith("jarvis.ico") and link.GetShowCmd() == 7
    assert not app_icon._windows(True, False, tmp_path / "Other", places) and places[0].exists()  # another copy's are left
    assert "alone" in app_icon._windows(False, False, tmp_path / "Other", places)[0]
    assert len(app_icon._windows(True, False, root, places)) == 2 and not places[0].exists()


# ---------- closing the browser ----------
def test_closing_edge_leaves_his_window(monkeypatch, tmp_path):
    from jarvis import own_chrome
    from jarvis.actions.pc import WindowsPC

    copy = lambda pid, *a: types.SimpleNamespace(pid=pid, info={"name": "msedge.exe", "cmdline": ["msedge.exe", *a]})
    folder = tmp_path / "window"
    his, wall, theirs = copy(1, f"--user-data-dir={folder}"), copy(3, f"--user-data-dir={tmp_path / 'wallpaper'}"), copy(2)
    running = [his, wall, theirs]
    monkeypatch.setattr(own_chrome, "_main_processes", lambda image: running)
    pc = WindowsPC()
    assert pc._but_his_window("msedge.exe") is None  # not told of a window
    pc.own_window = folder
    assert pc._but_his_window("msedge.exe") == [theirs] and pc._but_his_window("spotify.exe") is None
    running.remove(theirs)
    assert pc._but_his_window("msedge.exe") == []
    running[:] = [theirs]
    assert pc._but_his_window("msedge.exe") is None


def test_his_app_on_a_mac_says_itself_that_it_is_minimised(monkeypatch):
    """Asking macOS about other apps' windows takes a permission. His own app is asked instead, so the small Jarvis comes without it."""
    monkeypatch.setattr("jarvis.hud.floating.hud_minimised", lambda name: False)
    hud = Hud(types.SimpleNamespace(raw={}, routes={}, router={}), port=0)
    hud.window.told({"app": True, "full": True, "away": False, "front": True})
    assert not hud.floating.minimised()
    hud.window.told({"away": True, "front": False})
    assert hud.floating.minimised()
    hud.window.told({"app": False})  # closed, or a browser's window: as before
    assert hud.floating.minimised() is False


@pytest.mark.parametrize("rect, covers", [((0, 0, 1440, 900), True), ((-2, -2, 1442, 902), True), ((0, 25, 1440, 900), False), ((5, 0, 1445, 900), False), ((0, 0, 1440, 820), False)])
def test_what_fills_a_macs_screen(monkeypatch, rect, covers):
    from jarvis.mac import floating, native

    monkeypatch.setattr(native, "on_screen", lambda: [{"rect": rect}])
    monkeypatch.setattr(native, "screens", lambda: [{"full": (0, 0, 1440, 900), "work": (0, 25, 1440, 830)}])
    monkeypatch.setattr(native, "full_screen", lambda: False)
    assert floating.something_fills_the_screen() is covers
    monkeypatch.setattr(native, "screens", lambda: [{"full": (0, 0, 1440, 900), "work": (0, 0, 1440, 900)}])  # the menu bar and the Dock hide themselves
    assert not floating.something_fills_the_screen(), "only a window made as large as it goes"
    monkeypatch.setattr(native, "full_screen", lambda: True)
    assert floating.something_fills_the_screen() is covers


def test_word_from_his_app_that_comes_late_is_left(tmp_path):
    w = AppWindow(EventBus(), tmp_path, app=lambda: None)
    w.told({"app": True, "full": True, "at": 10.0})
    w.told({"app": False, "full": False, "at": 12.0})
    w.told({"app": True, "full": True, "at": 11.0})
    assert not w.by_app and not w.full
    w.told({"app": True, "at": 13.0})  # opened again
    assert w.by_app


def test_asked_to_show_himself_after_his_app_was_closed_he_opens_it_again(tmp_path, monkeypatch):
    opened = []
    monkeypatch.setattr(own.subprocess, "run", lambda command, **k: opened.append(command) or types.SimpleNamespace(returncode=0))
    w = AppWindow(EventBus(), tmp_path / "window", covered=lambda: False, app=lambda: Path("/Applications/Jarvis.app"))
    w.url = URL
    w.told({"app": True, "full": True})
    w.told({"app": False})
    assert w.move("front") and opened == [["open", "-a", str(Path("/Applications/Jarvis.app"))]]


def test_start_in_top_bar_is_silent_and_never_opens_a_browser(tmp_path, monkeypatch):
    ran = []
    monkeypatch.setattr(own.subprocess, "run", lambda c, **k: ran.append(c) or types.SimpleNamespace(returncode=0))
    h = Hud(types.SimpleNamespace(raw={"hud": {"start_in": "top_bar"}}), port=0)
    h.window.app = lambda: Path("/A/Jarvis.app")
    h.window.folder = tmp_path / "window"
    try:
        h.start()
        assert ran == [["open", "-g", "-a", str(h.window.app())]]
        assert json.loads((tmp_path / "app_window.json").read_text())["quiet"]
        assert not h.claim_entrance() and not h.bus.entrance
        h.window.app = lambda: None
        assert not h.window.quiet() and len(ran) == 1
    finally:
        h.stop()


def test_no_mac_windows_is_minimised(monkeypatch):
    from jarvis.mac import floating
    monkeypatch.setattr("jarvis.mac.screen.hud_windows", lambda: [])
    assert floating.hud_minimised()


def test_two_menu_streams_are_not_open_windows(monkeypatch):
    import urllib.error
    from jarvis.hud import bar

    monkeypatch.setattr(bar, "locked", lambda: False)
    h = Hud(types.SimpleNamespace(raw={}), port=0)
    h.window.covered = lambda: False
    h.window.app = lambda: None
    guard = types.SimpleNamespace(guarding=False)
    a = types.SimpleNamespace(pending=None, awaiting=lambda: bool(a.pending))
    h.brain = types.SimpleNamespace(guard=guard, actions=a)
    h.today = lambda: []
    h.needs = lambda: {"items": [1, 2]}
    h.bus.publish("mic", mode="wake")
    h.bus.publish("heard", text="your chemistry quiz")
    for i in range(4):
        h.bus.publish("reply", text=f"Answer {i}")
    def get(stream):
        while line := stream.readline():
            if line.strip():
                return json.loads(line)
        pytest.fail("the stream ended")
    url = h.start(open_window=False) + "api/bar"
    try:
        with pytest.raises(urllib.error.HTTPError) as e:
            urllib.request.urlopen(urllib.request.Request(url, headers={"Origin": "https://other.example"}))
        assert e.value.code == 403
        app = urllib.request.Request(url, headers={"X-Jarvis-App": h.window.app_key})
        with urllib.request.urlopen(app, timeout=4) as one, urllib.request.urlopen(app, timeout=4) as two:
            initial = get(one)
            assert get(two) == initial and not h.bus.watched()
            assert initial["state"] == "Listening for his name" and initial["needs"] == 2
            assert initial["answers"] == ["Answer 3", "Answer 2", "Answer 1"]
            h.bus.publish("state", state="thinking")
            assert get(one)["state"] == "Working on: your chemistry quiz" and get(two)["ring"] == "work"
            h.bus.mute("mic", True)
            assert get(one)["mic"]
            a.pending = types.SimpleNamespace(parked=False)
            h.bus.publish("state", state="idle")
            assert get(one)["ask"]
            guard.guarding = True
            h.bus.publish("state", state="listening")
            private = get(one)
            assert "menu" not in private and "Answer" not in str(private)
            guard.guarding = False
            h.bus.share = object()
            assert "menu" not in h.bar.scene()
            h.bus.share = None
            h.window.covered = lambda: True
            assert "answers" not in h.bar.scene()
            h.bus.publish("state", state="offline")
            assert get(one)["returning"]
            h.bus.publish("state", state="offline", goodbye=True)
            assert not get(one)["returning"]
    finally:
        h.stop()


def test_no_tools_is_said_once(tmp_path, monkeypatch):
    said = []
    monkeypatch.setattr(app_icon, "sys", types.SimpleNamespace(platform="darwin"))
    monkeypatch.setattr(app_icon, "install", lambda **k: [])
    monkeypatch.setattr(app_icon, "mac_app", lambda: None)
    monkeypatch.setattr(app_icon.subprocess, "run", lambda *a, **k: types.SimpleNamespace(returncode=1))
    app_icon.refresh(tmp_path, said.append)
    app_icon.refresh(tmp_path, said.append)
    assert len(said) == 1 and "command line tools" in said[0]


def test_drawing_the_dot_never_expires_a_draft():
    from jarvis.hud.bar import waiting
    draft = types.SimpleNamespace(parked=False, expires=time.time() - 10)
    runner = types.SimpleNamespace(pending=draft, awaiting=lambda: pytest.fail("drawing could discard a draft"))
    brain = types.SimpleNamespace(actions=runner)
    assert waiting(brain) is None and runner.pending is draft
    draft.expires += 60
    assert waiting(brain) is draft
    draft.parked = True
    assert waiting(brain) is None


def test_menu_answers_keep_their_place_when_another_arrives(monkeypatch):
    from jarvis.hud import bar
    monkeypatch.setattr(bar, "IS_MAC", True)
    monkeypatch.setattr(bar, "locked", lambda: False)
    h = Hud(types.SimpleNamespace(raw={}), port=0)
    h.window.covered = lambda: False
    h.bus.publish("reply", text="A line\nwith a break")
    before = h.bar.scene()
    h.bus.publish("reply", text="One more")
    later = h.bar.scene()
    assert later["answers"] == ["One more", "A line with a break"]
    assert before["numbers"][0] == later["numbers"][1] == h.bus.log[0]["reply_number"] != later["numbers"][0]
    monkeypatch.setattr(bar, "locked", lambda: True)
    assert "answers" not in h.bar.scene()
