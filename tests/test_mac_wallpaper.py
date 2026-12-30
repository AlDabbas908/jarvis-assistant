"""Jarvis.app, windows, accounts and power are stand-ins. The HUD and its wallpaper page are real."""
import json
import time
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace as NS

import pytest

import together
from jarvis.conversation import hidden
from jarvis.hud import Hud
from jarvis.mac import wallpaper

MAIN = dict(main=True, full=(0, 0, 1440, 900), work=(0, 24, 1440, 840))
LEFT = dict(main=False, full=(-1080, -520, 0, 1400), work=(-1080, -496, 0, 1400))
PRIVATE = "Ren 079 555 0146 <img src=x> send this"


@pytest.fixture
def mac(tmp_path, monkeypatch):
    monkeypatch.setattr("jarvis.hud.IS_MAC", True)
    monkeypatch.setattr("jarvis.hud.window._mac_app", lambda: Path("Jarvis.app"))
    monkeypatch.setattr("jarvis.hud.bar.locked", lambda: False)
    monkeypatch.setattr(wallpaper.native, "screens", lambda: [MAIN, LEFT])
    monkeypatch.setattr(wallpaper.native, "on_screen", lambda: [])
    monkeypatch.setattr(wallpaper, "saving_power", lambda: False)
    monkeypatch.setattr(wallpaper, "plugged_in", lambda: True)
    cfg = NS(raw={"hud": {"top_bar": False}}, codex={}, path=lambda _: tmp_path)
    h = Hud(cfg, port=0)
    h.window.covered = lambda: False
    h.window.by_app = True
    h.wallpaper.browsers = h.wallpaper._windows = lambda: pytest.fail("no Windows host")
    h.brain = NS(guard=NS(guarding=False), actions=None, screen_share=NS(on=False))
    h.needs = lambda: {"items": []}
    h.today = lambda: pytest.fail("no private lookups for the wallpaper by default")
    yield h
    h.stop()


@pytest.mark.parametrize("only", ["claude", "chatgpt"])
def test_among_the_rest(tmp_path, monkeypatch, only):
    b, _ = together.everything(tmp_path, monkeypatch, mac_wallpaper=True, only=only)
    wall = b.stage.wallpaper
    for words, result in [
        ("make this photo my wallpaper", "-> pc (a job on your files)"),
        ("remind me to be my wallpaper at 8 tonight", "reminder"),
        ("message Ren on WhatsApp stop being my wallpaper", "-> pc (a message"),
        ("show me how to change my wallpaper", "-> show_how"),
        ("be my wallpaper", "display: I'll be behind your icons"),
        ("be my wallpaper on both screens", "display: I'll be behind your icons"),
        ("be my wallpaper on battery", "display: I'll be your wallpaper"),
        ("pause my wallpaper on battery", "display: I'll pause"),
        ("stop being my wallpaper", "display: Your own wallpaper's back")]:
        took = together.owner(b, words)
        assert took.startswith(result), (words, took)
    assert not wall.on and not wall.on_battery and wall.where == "all"


def test_mac_host_restarts_quietly_and_never_needs_edge(mac, monkeypatch):
    mac.wallpaper.run()
    opened = []
    monkeypatch.setattr("jarvis.hud.window.subprocess.run", lambda c, **k: opened.append(c) or NS(returncode=0))
    mac.window.by_app = False
    mac.window.url = "http://127.0.0.1:7777/"
    assert "icons" in mac.stage.command("Be my wallpaper on my other screen")
    assert opened == [["open", "-g", "-a", "Jarvis.app"]]
    again = Hud(mac.cfg, port=0)
    try:
        again.start(open_window=False, returning=True)
        assert again.wallpaper.on and again.wallpaper.where == "other"
        assert opened == [["open", "-g", "-a", "Jarvis.app"]] * 2
        assert "back" in again.stage.command("Stop being my wallpaper")
        assert "wallpaper" not in again.bar.scene()
        assert not Hud(mac.cfg).wallpaper.on
    finally:
        again.stop()


def test_no_app(mac, monkeypatch):
    monkeypatch.setattr("jarvis.hud.window._mac_app", lambda: None)
    h = Hud(mac.cfg)
    assert "Jarvis.app" in h.stage.command("Be my wallpaper") and not h.wallpaper.on


def test_visible_screens(mac, monkeypatch):
    def seen():
        return mac.bar.scene()["wallpaper"]["visible"]
    one, two = list(MAIN["full"]), list(LEFT["full"])
    mac.stage.command("be my wallpaper")
    assert seen() == [one]
    mac.stage.command("be my wallpaper on both screens")
    assert seen() == [one, two]
    windows = [{"rect": (0, 24, 720, 840), "title": PRIVATE}, {"rect": (720, 24, 1440, 840)}]
    monkeypatch.setattr(wallpaper.native, "on_screen", lambda: windows)
    assert seen() == [two] and PRIVATE not in str(mac.bar.scene())
    windows.append({"rect": LEFT["full"]})
    assert seen() == []
    windows.clear()
    mac.stage.command("be my wallpaper on the other screen")
    assert seen() == [two]
    monkeypatch.setattr(wallpaper.native, "screens", lambda: [MAIN])
    assert seen() == [one]
    monkeypatch.setattr(wallpaper.native, "screens", lambda: 1 / 0)
    assert seen() == []


def test_power(mac, monkeypatch):
    monkeypatch.setattr(wallpaper, "plugged_in", lambda: False)
    mac.stage.command("be my wallpaper")
    assert not wallpaper.visible(mac.wallpaper)
    assert "battery too" in mac.stage.command("be my wallpaper on battery")
    assert wallpaper.visible(Hud(mac.cfg).wallpaper)
    monkeypatch.setattr(wallpaper, "saving_power", lambda: True)
    assert not wallpaper.visible(mac.wallpaper)
    mac.stage.command("pause my wallpaper on battery")
    assert not Hud(mac.cfg).wallpaper.on_battery and mac.wallpaper.on


@pytest.mark.parametrize("menu", [True, False])
def test_the_page_gets_no_words_by_default_and_no_private_line_when_sharing(mac, monkeypatch, menu):
    mac.wallpaper.turn(True)
    mac.bus.publish("reply", text=PRIVATE)
    mac.bus.publish("state", state="listening")
    assert mac.bar.scene()["wallpaper"]["phase"] == "listening"
    assert PRIVATE not in str(mac.bar.scene()["wallpaper"])
    settings = mac.cfg.raw["hud"]
    settings.update(top_bar=menu, wallpaper_private=True)
    when = datetime.now().replace(hour=23, minute=59, second=59, microsecond=999999)
    mac.today = lambda: [dict(all_day=False, title=PRIVATE, start=when.isoformat())]
    assert PRIVATE in mac.bar.scene()["wallpaper"]["next"]
    assert PRIVATE not in hidden(mac.bar._next)
    assert PRIVATE not in mac.wallpaper._file.read_text()
    for obj, field in [(mac.bus, "share"), (mac.bus, "showcase"), (mac.brain.screen_share, "on"), (mac.brain.guard, "guarding"), (mac.lock, "_viewers")]:
        with monkeypatch.context() as m:
            m.setattr(obj, field, True)
            assert not mac.bar.scene()["wallpaper"] and PRIVATE not in str(mac.bar.scene())
    mac.brain.remote = NS(at_it=lambda: True)
    assert "next" not in mac.bar.scene()["wallpaper"]
    mac.brain.remote = None
    mac.window.covered = lambda: True
    assert not mac.bar.scene()["wallpaper"]
    mac.window.covered = lambda: False
    mac.bar._today = 0
    mac.today = lambda: setattr(mac.bus, "share", True) or []
    assert PRIVATE not in str(mac.bar.scene()) and not mac.bar.scene().get("wallpaper")


def test_page_in_chromium(mac, tmp_path):
    from jarvis.own_chrome import OwnChrome
    from test_messages import CHROME

    assert CHROME, "This integration test needs headless Chromium"
    mac.wallpaper.turn(True)
    mac.window.quiet = lambda: True
    mac.bus.publish("reply", text=PRIVATE)
    mac.start(open_window=False)
    chrome = OwnChrome(tmp_path / "browser", chrome=CHROME, flags=["--no-sandbox", "--mute-audio", "--disable-gpu"])
    with chrome.page() as page:
        page.call("Page.enable")
        page.call("Page.addScriptToEvaluateOnNewDocument", source="""
            window.errors = [];
            addEventListener('error', e => errors.push(e.message));
            addEventListener('unhandledrejection', e => errors.push(String(e.reason)));
            window.EventSource = window.fetch = function(path) { errors.push(String(path)); throw Error('No HUD data'); };
        """)
        page.go(mac.url + "?wallpaper=1&mac=1&next=0")

        def until(check):
            for _ in range(120):
                if page.eval(check):
                    return
                time.sleep(.05)
            pytest.fail(f"{check}: {page.eval('errors')}")

        until("document.readyState === 'complete'")
        assert not page.eval("errors")
        assert page.eval("Wall.mac && Wall.unseen && !shown && !hud.sounds && !document.body.innerText.trim()")
        assert not mac.bus.watched()
        picture = mac.bar.scene()["wallpaper"]

        def show(**changes):
            page.eval(f"Wall.desktop({json.dumps({**picture, **changes})})")

        page.eval("window.paints = 0; paint = () => ++paints; Object.defineProperty(Wall, 'plain', {value: false})")
        assert page.eval("frameGap(true) > frameGap(false) && frameGap(false) >= 80")
        show(phase="listening", next=PRIVATE)
        until("paints >= 2")
        assert page.eval("micMode() === 'open' && !$('wall-next').querySelector('img')")
        assert page.eval("document.body.innerText.trim()") == PRIVATE
        page.eval("Wall.desktop(null)")
        before = page.eval("paints")
        time.sleep(.85)
        assert page.eval("paints") == before
        assert page.eval("!Wall.timer && !Wall.frame && !document.body.innerText.trim()")
        show(still=True)
        until(f"paints === {before + 1}")
        assert page.eval("still.matches && !Wall.timer && !Wall.frame")
        page.call("Emulation.setDeviceMetricsOverride", width=720, height=1280, deviceScaleFactor=1, mobile=False)
        until("core.x === 360 && Math.abs(core.y - innerHeight * .46) < 1")
        show(phase="thinking", next="15:00 Meet Ren at the library")
        assert page.eval("$('wall-next').scrollWidth <= $('wall-next').clientWidth")
        until("!still.matches && !!Wall.timer")
        page.call("Emulation.setEmulatedMedia", features=[{"name": "prefers-reduced-motion", "value": "reduce"}])
        until("still.matches && !Wall.timer && !Wall.frame")
        assert not page.eval("errors")
        assert not page.eval("performance.getEntriesByType('resource').some(r => /\\/(api|events)\\b/.test(r.name))")


def test_menu_stream_without_an_icon(mac):
    from urllib.request import Request, urlopen

    mac.start(open_window=False)
    with urlopen(Request(mac.url + "api/bar", headers={"X-Jarvis-App": mac.window.app_key}), timeout=6) as stream:
        def next_scene():
            for _ in range(2):  # allow a heartbeat in flight, never wait forever on an unchanged scene
                line = stream.readline()
                if line.strip():
                    return json.loads(line)
            pytest.fail("no new scene from the bar")

        assert "wallpaper" not in next_scene()
        mac.stage.command("Be my wallpaper on both screens")
        shown = next_scene()
        assert not shown["on"] and shown["wallpaper"]["visible"] == [list(MAIN["full"]), list(LEFT["full"])]
        assert not mac.bus.watched()
        mac.bus.share = object()
        mac.bus.publish("reply", text=PRIVATE)
        safe = next_scene()
        assert safe["wallpaper"] == {} and PRIVATE not in str(safe)
        mac.bus.share = None
        mac.stage.command("Stop being my wallpaper")
        assert "wallpaper" not in next_scene()
        mac.stage.command("Be my wallpaper on my main screen")
        assert next_scene()["wallpaper"]["visible"] == [list(MAIN["full"])]
        mac.bus.publish("state", state="offline", goodbye=True)
        assert "wallpaper" not in next_scene()
