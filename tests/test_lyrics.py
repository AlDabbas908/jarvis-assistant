"""The words of the song that is on (jarvis/lyrics.py). The site is played by a stand-in, and the words are made up."""
import io
import json
import threading
import time
import urllib.error
import urllib.request

import pytest

from jarvis import lyrics, song_panel
from jarvis.config import load_config
from jarvis.hud import EventBus, Hud
from jarvis.hud.stage import Stage
from jarvis.lyrics import Lyrics, Words, bare, find, timed_lines
from jarvis.song_panel import Song, SongPanel

LRC = "[ti:Slow Rain]\n[00:01.00]Rain on the window\n[00:05.50]Keys on the floor\n[00:08.00]\n[00:20.00]Hold on"
SONG = Song("Slow Rain", "The Window Seats", "Evening", "Spotify", True, 10.0, 200.0)
TIMED = Words("timed", ((1.0, "Rain on the window"), (5.5, "Keys on the floor")), "Rain on the window\nKeys on the floor")


def record(**more):
    return {"trackName": "Slow Rain", "artistName": "The Window Seats", "duration": 200.0, "instrumental": False, "plainLyrics": "Rain on the window", "syncedLyrics": LRC, **more}


class Site:
    def __init__(self, get=None, search=()):
        self.get, self.search, self.asked = get, search, []

    def __call__(self, what, **about):
        self.asked.append((what, about))
        got = self.get if what == "get" else self.search
        if isinstance(got, Exception):
            raise got
        return got


# ---------- reading them ----------
def test_the_lines_and_when_they_are_sung():
    assert timed_lines(LRC) == ((1.0, "Rain on the window"), (5.5, "Keys on the floor"), (8.0, ""), (20.0, "Hold on"))


def test_a_short_breath_is_no_break_and_a_long_start_is():
    assert timed_lines("[00:30.00]One\n[00:33]\n[00:35.5]Two") == ((0.0, ""), (30.0, "One"), (35.5, "Two"))


def test_a_chorus_with_several_times_an_offset_and_times_for_each_word():
    assert timed_lines("[offset:+500]\n[00:02.00][01:02.00]Hold on\n[00:03:50]<00:03.50>We're <00:04.00>home") == ((1.5, "Hold on"), (3.0, "We're home"), (61.5, "Hold on"))


@pytest.mark.parametrize("text", ["", "no times at all\nhere", "[00:01.00]", "[00:01.00]only one", "[ar:Someone]"])
def test_what_has_no_times_is_not_timed(text):
    assert timed_lines(text) == ()


@pytest.mark.parametrize("title, short", [("Slow Rain (feat. Someone)", "Slow Rain"), ("Slow Rain - Remastered 2009", "Slow Rain"), ("Slow Rain - 2011 Remaster", "Slow Rain"), ("Slow Rain (Explicit)", "Slow Rain"),
                                          ("Slow Rain feat. Someone", "Slow Rain"), ("Slow Rain - Live", "Slow Rain - Live"), ("Slow (Rain)", "Slow (Rain)"), ("(feat. Someone)", "(feat. Someone)")])
def test_what_the_shops_add_to_a_title(title, short):
    assert bare(title) == short


# ---------- finding them ----------
def test_the_exact_recording_is_enough_and_only_the_song_is_told():
    site = Site(record())
    assert find(SONG, site).state == "timed"
    assert site.asked == [("get", {"track_name": "Slow Rain", "artist_name": "The Window Seats", "duration": 200})]


def test_another_release_of_the_same_length_will_do():
    site = Site(None, [record(trackName="Slow Rain - Live", duration=200), record(artistName="Somebody Else"), record(duration=230), record(duration=202, syncedLyrics="[00:01]A\n[00:02]B")])
    assert find(Song("Slow Rain (feat. Kyla)", "The Window Seats", duration=200), site).lines == ((1.0, "A"), (2.0, "B"))
    assert site.asked[1] == ("search", {"track_name": "Slow Rain", "artist_name": "The Window Seats"})


def test_a_recording_of_another_length_is_read_and_not_timed():
    assert find(SONG, Site(None, [record(duration=230)])) == Words("untimed", text="Rain on the window")
    assert find(SONG, Site(record(syncedLyrics=None), [record(syncedLyrics=None)])).state == "untimed"


def test_the_first_artist_is_tried_alone():
    asked = []

    def site(what, **about):
        asked.append(about["artist_name"])
        return [record(artistName="Drake")] if about["artist_name"] == "Drake" else None if what == "get" else []
    assert find(Song("Slow Rain", "Drake, Wizkid", duration=200), site).state == "timed"
    assert asked == ["Drake, Wizkid", "Drake, Wizkid", "Drake"]


def test_nothing_instrumental_and_no_answer():
    assert find(SONG, Site(None, [])).state == "none"
    assert find(SONG, Site(record(instrumental=True, plainLyrics=None, syncedLyrics=None))).state == "instrumental"
    for wrong in (OSError("no internet"), TimeoutError(), ValueError("not JSON")):
        assert find(SONG, Site(wrong)).state == "offline"
    assert find(SONG, Site("oops", "oops")).state in ("none", "offline")
    assert find(SONG, Site(record(syncedLyrics=None), OSError())).text  # half an answer is better than none


def test_what_is_sent_to_the_site(monkeypatch):
    sent = []

    def urlopen(request, timeout):
        sent.append(request)
        return io.BytesIO(json.dumps(record()).encode())
    monkeypatch.setattr(lyrics.urllib.request, "urlopen", urlopen)
    assert lyrics._ask("get", track_name="Rain & Sun", artist_name="فيروز")["duration"] == 200
    assert sent[0].full_url == "https://lrclib.net/api/get?track_name=Rain+%26+Sun&artist_name=%D9%81%D9%8A%D8%B1%D9%88%D8%B2" and sent[0].headers == {"User-agent": "jarvis-voice"}

    def missing(request, timeout):
        raise urllib.error.HTTPError(request.full_url, code[0], "", {}, None)
    monkeypatch.setattr(lyrics.urllib.request, "urlopen", missing)
    code = [404]
    assert lyrics._ask("get") is None
    code[0] = 503
    with pytest.raises(OSError):
        lyrics._ask("get")


# ---------- on his screen ----------
class Room:
    def __init__(self, words=TIMED, song=SONG):
        self.found, self.words, self.game = [], words, False
        self.bus = EventBus()
        self.page = self.bus.subscribe()
        self.panel = SongPanel(self.bus)
        self.stage = Stage(self.bus, window=lambda what: True)
        self.lyrics = self.stage.lyrics = Lyrics(self.bus, self.panel, find=self.find, game=lambda: self.game)
        self.panel.hear(song)

    def find(self, song):
        self.found.append(song.title)
        return self.words(song) if callable(self.words) else self.words

    def told(self, state, seconds=5):
        """The next `lyrics` event in that state."""
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            ev = self.page.get(timeout=seconds)
            if ev["event"] == "lyrics" and ev["state"] == state:
                return ev
        raise AssertionError(state)


def test_they_come_up_in_time_with_the_song_and_go():
    room = Room()
    assert not room.found and room.lyrics.shown()["on"] is False  # nothing is asked until they are wanted
    room.stage.show("weather")
    assert room.stage.command("Show me the lyrics") == "Here are the words."
    assert not room.stage.open and room.panel.following and "lyrics" in room.stage.about()
    assert room.told("timed")["lines"] == [[1.0, "Rain on the window"], [5.5, "Keys on the floor"]]
    assert room.stage.command("hide the lyrics") == "Gone." and not room.panel.following
    assert room.told("")["on"] is False and room.stage.command("hide the lyrics") == "They aren't up."


def test_they_carry_on_with_the_next_song_and_a_song_is_asked_for_once():
    room = Room()
    room.stage.command("lyrics")
    room.panel.hear(Song("Next", "B", position=1, duration=100))
    room.told("timed"), room.told("timed")
    room.panel.hear(SONG)
    room.told("timed")
    assert room.found == ["Slow Rain", "Next"]
    room.panel.hear(None)
    assert room.told("")["on"] is True


def test_words_that_come_late_for_a_song_that_is_over_are_not_shown():
    slow = threading.Event()
    room = Room(lambda song: slow.wait(5) and TIMED if song.title == "Next" else Words("none"))
    room.stage.command("show the lyrics")
    room.panel.hear(Song("Next", position=1, duration=100))
    room.panel.hear(Song("Third", position=1, duration=100))
    room.told("none"), room.told("none")
    slow.set()
    while room.lyrics._looking:
        time.sleep(0.01)
    assert room.lyrics.shown()["state"] == "none"


def test_he_says_what_is_missing():
    say = lambda words, song=SONG: Room(words, song).stage.command("what are the lyrics to this song")
    assert say(Words("none")) == "I couldn't find the lyrics for Slow Rain by The Window Seats. I'll show them for the next song that has some."
    assert "instrumental" in say(Words("instrumental")) and "can't reach" in say(Words("offline"))
    assert "Nothing is playing" in say(TIMED, None)
    room = Room()
    room.game = True
    assert "after the game" in room.stage.command("show me the lyrics") and not room.found and not room.lyrics.on


def test_words_without_times_go_on_a_card_and_not_to_a_model():
    room = Room(Words("untimed", text="Rain on the window"))
    assert "to read" in room.stage.command("show me the lyrics")
    assert room.stage.card["text"] == "Rain on the window" and "card" in room.stage.open
    assert "Rain on" not in room.stage.about() and "The words of the song Slow Rain" in room.stage.about()


def test_a_player_that_does_not_say_where_it_is(monkeypatch):
    monkeypatch.setattr(lyrics, "ANSWER_IN", 3.2)
    room = Room(TIMED, Song("Slow Rain", "A"))
    threading.Timer(0.3, lambda: room.panel.hear(Song("Slow Rain", "A", position=4, duration=200))).start()  # a Mac says so once it is asked
    assert room.stage.command("show me the lyrics") == "Here are the words."
    monkeypatch.setattr(lyrics, "ANSWER_IN", 0.5)
    monkeypatch.setattr(lyrics.time, "sleep", lambda s: None)
    end = [0.0]
    monkeypatch.setattr(lyrics.time, "monotonic", lambda: end.__setitem__(0, end[0] + 1) or end[0])
    room = Room(TIMED, Song("Slow Rain", "A"))
    assert "can't tell how far" in room.stage.command("show me the lyrics") and room.lyrics.shown()["state"] == "untimed"


def test_a_slow_site_does_not_keep_him(monkeypatch):
    monkeypatch.setattr(lyrics, "ANSWER_IN", 0.05)
    go = threading.Event()
    room = Room(lambda song: go.wait(5) and TIMED)
    assert "taking its time" in room.stage.command("show me the lyrics") and room.told("looking")["lines"] == []
    go.set()
    assert room.told("timed")["lines"]


def test_a_site_that_did_not_answer_is_asked_again():
    answers = [Words("offline"), TIMED]
    room = Room(lambda song: answers.pop(0))
    assert "can't reach" in room.stage.command("show me the lyrics")
    assert room.stage.command("show me the lyrics") == "Here are the words."


def test_early_and_late():
    room = Room()
    assert room.stage.command("the lyrics are late") is None  # not up: about something else
    room.stage.command("show me the lyrics")
    assert room.stage.command("The lyrics are a bit behind") == "Half a second sooner." and room.lyrics.shown()["shift"] == 0.5
    assert room.stage.command("the lyrics are too early") == "Half a second later." and room.lyrics.shown()["shift"] == 0


def test_clearing_the_screen_or_putting_the_panel_away_takes_them_too():
    for said in ("clear the screen", "hide now playing"):
        room = Room()
        room.stage.command("show me the lyrics")
        assert room.stage.command(said) and not room.lyrics.on
    assert room.stage.act("show lyrics") == "Here are the words." and room.stage.song  # and asking brings the panel back
    assert room.stage.act("hide lyrics") == "Gone."


@pytest.mark.parametrize("said", ["show me the lyrics", "Show the lyrics please", "lyrics", "can you show me the lyrics to this song", "put the lyrics up on the screen", "bring up the lyrics", "turn on lyrics", "karaoke mode",
                                  "what are the lyrics", "show me the words to this song", "Jarvis, show me this song's lyrics", "can I see the lyrics for this", "let me see the lyrics"])
def test_ways_of_asking(said):
    assert Room().stage.command(said) == "Here are the words."


@pytest.mark.parametrize("said", ["show me the lyrics to Hello by Adele", "write me some lyrics", "show me the words", "what are the words I missed", "what do the lyrics mean", "show me my notes on lyrics", "read me the lyrics", "hide the words", "stop the music",
                                  "open the lyrics document", "the bus is late"])
def test_what_is_about_something_else(said):
    room = Room()
    room.stage.command("show me the lyrics")
    assert room.stage.command(said) is None


def test_without_the_panel_he_says_why():
    stage = Stage(EventBus())
    assert "switched off" in stage.command("show me the lyrics") and stage.command("hide the lyrics") == "They aren't up."


def test_the_place_in_the_song_is_kept_closer_while_they_are_up(monkeypatch):
    now = [100.0]
    monkeypatch.setattr(song_panel.time, "monotonic", lambda: now[0])
    bus = EventBus()
    panel, page = SongPanel(bus), bus.subscribe()
    panel.hear(Song("A", position=10, duration=100))
    now[0] += 1
    panel.hear(Song("A", position=12, duration=100))  # a second out
    assert page.qsize() == 1
    panel.following = True
    panel.hear(Song("A", position=12, duration=100))
    assert page.qsize() == 2 and panel.shown()["position"] == 12


def test_on_a_mac_the_place_is_asked_for_only_while_they_are_up(monkeypatch):
    from jarvis.mac import music
    from jarvis.nowplaying import Track

    asked, up = [], [False]
    monkeypatch.setattr(song_panel, "now_playing", lambda: Track("A", "B", "", "Spotify"))
    monkeypatch.setattr(music, "osa", lambda script, **k: asked.append(script) or "12,5\n200000")
    songs = song_panel.mac_songs(lambda: up[0])
    assert next(songs).position is None and not asked
    up[0] = True  # and he doesn't wait out the slow round
    began = time.monotonic()
    song = next(songs)
    assert (song.position, song.duration) == (12.5, 200.0) and time.monotonic() - began < 1
    monkeypatch.setattr(music, "osa", lambda script, **k: "12.5\n200.25")
    assert music.place("Music") == (12.5, 200.25)
    monkeypatch.setattr(music, "osa", lambda script, **k: "missing value\nmissing value")
    assert music.place("Music") == (None, 0.0)


def test_a_page_opened_now_has_them():
    hud = Hud(load_config(), port=0)
    hud.start(open_window=False)
    info = lambda: json.load(urllib.request.urlopen(f"http://127.0.0.1:{hud.port}/api/info", timeout=5))["lyrics"]
    try:
        assert info() == {"on": False}
        panel = SongPanel(hud.bus)
        hud.stage.lyrics = Lyrics(hud.bus, panel, find=lambda song: TIMED)
        panel.hear(SONG)
        hud.stage.lyrics.show()
        assert info()["lines"][0] == [1.0, "Rain on the window"]
    finally:
        hud.stop()
