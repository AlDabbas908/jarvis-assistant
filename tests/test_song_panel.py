import base64
import json
import re
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request

import pytest

from jarvis import nowplaying, song_panel
from jarvis.config import load_config
from jarvis.hud import EventBus, Hud
from jarvis.hud.stage import Stage
from jarvis.song_panel import PAUSED_FOR, Song, SongPanel, pick

JPG = b"\xff\xd8\xff cover"


def row(**more):
    return {"title": "Not Like Us", "artist": "Kendrick Lamar", "album": "Not Like Us", "app": "Spotify.exe", "status": "Playing",
            "position": 12.5, "duration": 274.0, **more}


@pytest.fixture
def clock(monkeypatch):
    now = [1000.0]
    monkeypatch.setattr(song_panel.time, "monotonic", lambda: now[0])
    return now


@pytest.fixture
def panel(clock):
    bus = EventBus()
    p = SongPanel(bus)
    page = bus.subscribe()
    p.told = lambda: [page.get_nowait() for _ in range(page.qsize())]
    return p


def test_the_song_is_read_from_what_windows_says():
    s = pick(json.dumps([row(art=base64.b64encode(JPG).decode())]))
    assert (s.title, s.artist, s.app, s.playing, s.position, s.duration, s.art) == ("Not Like Us", "Kendrick Lamar", "Spotify", True, 12.5, 274.0, JPG)
    assert pick(json.dumps(row())).title == "Not Like Us"  # PowerShell gives a lone one without its list
    assert pick("[]") is None and pick("oops") is None and pick(json.dumps([row(title=" ")])) is None


def test_a_video_is_not_music_but_a_music_site_is():
    video = row(title="How to weld", artist="A Channel", album="", app="Chrome")
    assert pick(json.dumps([video])) is None
    assert pick(json.dumps([video, row(status="Paused")])).playing is False
    assert pick(json.dumps([{**video, "album": "Hits", "artist": "Drake - Topic"}])).artist == "Drake"


def test_what_is_playing_comes_before_what_is_paused_and_spotify_first():
    other = row(title="Other", app="Chrome")
    assert pick(json.dumps([row(status="Paused"), other])).title == "Other"
    assert pick(json.dumps([other, row()])).title == "Not Like Us"


def test_a_cover_is_remembered_while_another_player_is_on():
    covers, art = {}, base64.b64encode(JPG).decode()
    web = row(title="Other", app="Chrome")
    assert pick(json.dumps([row(status="Paused", art=art), web]), covers).art == b""
    assert pick(json.dumps([row()]), covers).art == JPG
    assert pick(json.dumps([row(title="Next")]), covers).art == b""


def test_a_player_that_gives_no_length_has_no_place_in_the_song():
    s = pick(json.dumps([row(position=0, duration=0)]))
    assert s.position is None and s.duration == 0


def test_the_page_is_told_only_when_something_changes(panel, clock):
    for i in range(5):
        panel.hear(Song("A", "B", position=10.0 + i, duration=200))
        clock[0] += 1
    told = panel.told()
    assert len(told) == 1 and told[0]["event"] == "song" and told[0]["title"] == "A" and told[0]["position"] == 10.0
    assert panel.shown()["position"] == 15.0  # a page opened now is right too
    panel.hear(Song("A", "B", position=90, duration=200))  # skipped ahead
    panel.hear(Song("C", "B", position=0, duration=100))
    assert [(e["title"], e["position"]) for e in panel.told()] == [("A", 90), ("C", 0)]


def test_the_cover_is_kept_and_a_late_one_is_shown(panel):
    panel.hear(Song("A"))
    panel.hear(Song("A", art=JPG))
    panel.hear(Song("A"))
    assert [e["art"] for e in panel.told()] == [0, 1] and panel.art == JPG
    panel.hear(Song("B"))
    assert panel.told()[0]["art"] == 0 and panel.art == b""


def test_it_leaves_a_while_after_pausing_and_comes_back(panel, clock):
    panel.hear(Song("A", playing=False))
    assert panel.told() == []  # paused since before Jarvis looked
    panel.hear(Song("In the browser"))
    panel.hear(Song("A", playing=False))  # the browser stopped, and Spotify's old one is all that is left
    assert [e["title"] for e in panel.told()] == ["In the browser", ""]
    panel.hear(Song("A", position=5, duration=50))
    panel.hear(Song("A", position=5, duration=50, playing=False))
    clock[0] += PAUSED_FOR - 1
    panel.hear(Song("A", position=5, duration=50, playing=False))
    assert [e["playing"] for e in panel.told()] == [True, False]
    clock[0] += 2
    panel.hear(Song("A", position=5, duration=50, playing=False))
    panel.hear(Song("A", position=5, duration=50, playing=False))
    assert [e["title"] for e in panel.told()] == [""] and panel.shown() == {"title": ""}
    panel.hear(Song("A", position=5, duration=50))
    assert panel.told()[0]["playing"]


def test_it_watches_only_for_a_page_and_never_in_a_game():
    bus, game, closed = EventBus(), [False], []

    def lines():
        try:
            while True:
                yield Song("A")
                time.sleep(0.01)
        finally:
            closed.append(1)
    p = SongPanel(bus, busy=lambda: game[0], lines=lines)
    lock_screen = bus.subscribe(without=("music", "song"))
    assert not p.wanted()
    page = bus.subscribe()
    thread = threading.Thread(target=p.run, daemon=True)
    thread.start()
    assert page.get(timeout=5)["title"] == "A"
    game[0] = True
    assert page.get(timeout=5)["title"] == ""
    p.stop.set()
    thread.join(5)
    assert closed and lock_screen.empty()


def test_it_gives_up_quietly(capsys):
    bus, tries = EventBus(), []
    bus.subscribe()

    def fail():
        tries.append(1)
        raise OSError("no media controls")
    p = SongPanel(bus, lines=fail)
    p.stop.wait = lambda seconds: None
    p.run()
    assert len(tries) == 3 and "no media controls" in capsys.readouterr().out


def test_the_page_gets_the_song_and_its_cover():
    hud = Hud(load_config(), port=0)
    hud.start(open_window=False)
    base = f"http://127.0.0.1:{hud.port}"
    try:
        get = lambda path: urllib.request.urlopen(base + path, timeout=5)
        assert json.load(get("/api/info"))["song"] == {"title": ""}
        hud.song = SongPanel(hud.bus)
        hud.song.hear(Song("A", "B", art=JPG))
        assert json.load(get("/api/info"))["song"]["title"] == "A"
        cover = get("/api/cover?n=1")
        assert cover.read() == JPG and cover.headers["Content-Type"] == "image/jpeg"
        hud.song.hear(Song("C", art=b"<svg onload=alert(1)>"))  # only a real picture is passed on
        assert hud.song.shown()["art"] == 0
        with pytest.raises(urllib.error.HTTPError):
            get("/api/cover?n=2")
    finally:
        hud.stop()


def test_it_can_be_put_away_by_voice():
    s = Stage(EventBus())
    assert s.song
    assert s.command("hide now playing") == "Gone." and not s.song
    assert s.command("show me the now playing panel") and s.song
    assert s.command("close the music panel") and not s.song
    assert s.command("bring back the song card") and s.song
    for other in ("close the music", "hide the song", "what's playing", "play the song", "show me what's now playing on Netflix"):
        assert s.command(other) is None
    assert s.song


@pytest.mark.parametrize("script", [song_panel._SCRIPT, nowplaying._SCRIPT])
def test_no_name_in_the_script_is_used_twice(script):
    """PowerShell doesn't tell $P from $p: a type kept in one was lost when the first player was put in the other."""
    names = set(re.findall(r"\$([A-Za-z]\w*)", script))
    assert len({n.lower() for n in names}) == len(names)


@pytest.mark.skipif(sys.platform != "win32", reason="starts the PowerShell it is about")
def test_the_powershell_ends_with_him():
    """It used to stay for ever, one more for each time he restarted."""
    import psutil

    him = ("import os, psutil; from jarvis.song_panel import windows_songs; songs = windows_songs(); next(songs); "  # kept, as it ends with the generator
           "print([c.pid for c in psutil.Process().children() if 'powershell' in c.name().lower()][0], flush=True); os._exit(0)")
    pid = int(subprocess.run([sys.executable, "-c", him], capture_output=True, text=True, timeout=60).stdout)
    end = time.monotonic() + 15
    while psutil.pid_exists(pid) and time.monotonic() < end:
        time.sleep(0.2)
    assert not psutil.pid_exists(pid)
