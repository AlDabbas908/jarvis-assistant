"""Party mode, without a player, a real window or a sound device."""
import json
import shutil
import subprocess
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from jarvis import song_panel
from jarvis.actions import Action, ActionRunner, Plan
from jarvis.brain import Brain
from jarvis.config import load_config
from jarvis.hud import EventBus, Hud, stage
from jarvis.mac import cover
from jarvis.nowplaying import Track
from jarvis.song_panel import SongPanel
from tests.test_screen import FakePC


def test_the_panels_only_step_aside(on_a_pc):
    calls = []
    s = stage.Stage(EventBus(), start=["log", "system"], window=lambda what: not calls.append(what))
    s.put_up("Plans", "Sunday")
    s.show("weather", focus=True)
    s.set_colour("ice")
    s.stand(True)
    s.command("hide now playing")
    before = s.snapshot()
    q = s.bus.subscribe()
    assert "go full screen" in s.command("Party mode")
    assert s.party and q.get_nowait()["party"]
    assert s.command("Party mode on") and s.party and q.empty()
    assert "Party mode" in s.about() and "Sunday" not in s.about()
    assert not calls
    assert s.command("go full screen") and calls == ["maximise"]
    assert s.command("stop the party") and not q.get_nowait()["party"]
    assert s.snapshot() == before and not s.song


def test_party_mode_keeps_the_lock_screen_private():
    hud = Hud(load_config(), port=0)
    hud.lock.arrived([])
    hud.lock.revealed = True
    hud.stage.begin("party mode")
    hud.stage.command("party mode")
    assert not hud.lock.revealed
    assert "PC is locked" in hud.stage.about()


@pytest.mark.parametrize("other", ["stop the music", "let's have a party", "play my party mode playlist", "show me party mode photos",
                                   "remind me to stop the party", "message Omar party mode", "party mode tomorrow", "party mode on and off"])
def test_only_the_display_command_is_taken(other):
    s = stage.Stage(EventBus())
    assert s.command(other) is None and not s.party


def test_undo_works_in_both_directions(tmp_path, monkeypatch):
    from together import everything

    b, _ = everything(tmp_path, monkeypatch)
    assert b.instant("turn on party mode") and b.stage.party
    assert b.instant("undo that") and not b.stage.party
    assert b.instant("party mode on") and b.stage.party
    assert b.instant("party mode off") and not b.stage.party
    assert b.instant("undo that") and b.stage.party


def test_a_question_survives_entering_and_leaving():
    pc = FakePC()
    pc.switch_to = lambda what: True
    b = Brain(load_config(), ask=lambda *a, **k: pytest.fail("asked a model"), actions=ActionRunner(pc, None, settle_seconds=0))
    b.show_on(stage.Stage(EventBus()))
    b.actions.run(Plan(actions=[Action("open", "WhatsApp"), Action("type_text", text="hi"), Action("press_keys", "enter")]))
    waiting = b.actions.pending
    assert waiting is not None
    for said, on in [("party mode", True), ("stop the party", False)]:
        b.stage.begin(said)
        assert b.instant(said) and b.stage.party is on
        assert b.actions.pending is waiting and b.stage.snapshot()["task"]["state"] == "waiting"
    assert b.instant("no") and not b.actions.awaiting()


def test_a_click_can_only_end_it():
    hud = Hud(load_config(), port=0)
    url = hud.start(open_window=False)
    try:
        hud.stage.show("timers")
        hud.stage.party_mode(True)
        assert json.load(urllib.request.urlopen(url + "api/info"))["stage"]["party"]

        def post(do, **headers):
            return json.load(urllib.request.urlopen(urllib.request.Request(url + "api/stage", json.dumps({"do": do}).encode(),
                                                                          {"Content-Type": "application/json", **headers})))

        with pytest.raises(urllib.error.HTTPError) as err:
            post("stop_party", Origin="https://elsewhere.example")
        assert err.value.code == 403 and hud.stage.party
        assert post("stop_party")["ok"] and not hud.stage.party
        with pytest.raises(urllib.error.HTTPError) as err:
            post("start_party")
        assert err.value.code == 400 and list(hud.stage.open) == ["timers"] and hud.requests.empty()
    finally:
        hud.stop()


def test_the_mac_explains_once(monkeypatch):
    monkeypatch.setattr(stage, "IS_MAC", True)
    s = stage.Stage(EventBus())
    assert "can't hear Spotify" in s.command("Jarvis, party mode on please.")
    assert s.snapshot()["party_mac"]
    assert s.command("stop moving to the music") and not s.snapshot()["party_mac"]
    assert s.command("dance to the beat") and s.snapshot()["party_mac"]
    assert s.command("turn party mode off") and not s.snapshot()["party_mac"]
    assert "Spotify" not in s.command("party mode") and s.party


def test_the_mac_only_asks_once_per_song_and_only_for_the_party(monkeypatch):
    monkeypatch.setattr(song_panel, "IS_MAC", True)
    monkeypatch.setattr(song_panel, "MAC_EVERY", 0)
    tracks = iter(Track(title, app="Music") for title in ["A", "A", "A", "B", "B", "C"])
    monkeypatch.setattr(song_panel, "now_playing", lambda: next(tracks))
    asked = []
    monkeypatch.setattr(cover, "cover", lambda song: asked.append(song.title) or b"\x89PNG" + song.title.encode())
    on = False
    panel = SongPanel(EventBus(), party=lambda: on)
    songs = panel._lines()
    panel.hear(next(songs))
    assert not panel.art and not asked
    on = True
    for _ in range(4):
        panel.hear(next(songs))
    assert asked == ["A", "B"] and panel.art == b"\x89PNGB" and panel.shown()["art"] == 2
    on = False
    panel.hear(next(songs))
    assert not panel.art and asked == ["A", "B"]


def test_mac_covers_are_pictures_from_the_player_only(monkeypatch):
    track = Track("Evening Piano", app="Spotify")
    assert not cover.cover(Track("Title", app="Another player"))
    for address in ["https://other.example/a", "file:///tmp/track", "http://i.scdn.co/image/" + "a" * 40, "https://i.scdn.co/image/../a"]:
        monkeypatch.setattr(cover, "osa", lambda *args, **kw: address)
        assert not cover.cover(track)
    monkeypatch.setattr(cover, "osa", lambda *args, **kw: "«data tdta89504e4701»")
    assert cover.cover(Track("A", app="Music")) == b"\x89PNG\x01"
    monkeypatch.setattr(cover, "osa", lambda *args, **kw: "«data tdta0050»")
    assert not cover.cover(Track("A", app="Music"))

    class Server:
        status = 200
        data = b"\xff\xd8\xffpicture"

        def __init__(self, host, timeout):
            assert host == "i.scdn.co" and 0 < timeout <= 5

        def request(self, method, path):
            assert method == "GET" and path == "/image/" + "a" * 40

        def getresponse(self):
            return self

        def read(self, size):
            assert size == cover.LIMIT
            if self.data is None:
                raise TimeoutError
            return self.data[:size]

        def close(self):
            pass

    monkeypatch.setattr(cover, "HTTPSConnection", Server)
    monkeypatch.setattr(cover, "osa", lambda *args, **kw: "https://i.scdn.co/image/" + "a" * 40)
    assert cover.cover(track) == Server.data
    Server.status = 302
    assert not cover.cover(track)
    Server.status = 200
    for Server.data in (None, b"<svg/>", b"\xff\xd8" + b"x" * cover.LIMIT):
        assert not cover.cover(track)


@pytest.mark.skipif(not shutil.which("node"), reason="needs node")
def test_the_lights_on_a_very_fast_track():
    subprocess.run(["node", str(Path(__file__).with_name("party_music.js"))], check=True, timeout=15)
