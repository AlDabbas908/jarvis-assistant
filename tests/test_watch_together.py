"""Watching together with a friend (watch_together.py): two Jarvises over a real line on this computer, each with a made-up player. Nothing starts without a yes on
either side, what one does the other does, and a friend's copy can't do or learn anything else."""
import json
import threading
import time
from types import SimpleNamespace

import pytest

pytest.importorskip("iroh")
pytest.importorskip("PIL")
from test_friend_talk import Both

from jarvis import watch_together
from jarvis.config import load_config
from jarvis.friend_line import Lines
from jarvis.hud import Hud
from jarvis.pictures import Pictures
from jarvis.watch_players import OwnPlayer, Seen, rows_in, video
from jarvis.watch_together import KIND, WatchTogether, read_offer, understand

CFG = load_config()


# ---------- understanding ----------
@pytest.mark.parametrize("said, want", [
    ("Watch this with Omar", "start Omar"), ("let's watch this video with Omar", "start Omar"), ("hey Jarvis, watch it together with Omar please", "start Omar"), ("watch this in my browser with Omar", "start Omar own"),
    ("watch this with Omar in my browser", "start Omar own"), ("watch Netflix with Omar", "start Omar own"), ("start a watch party with Omar", "start Omar"), ("watch this with Omar's Jarvis", "start Omar"),
    ("stop watching together", "stop"), ("stop watching with Omar", "stop Omar"), ("leave the watch party", "stop"), ("I'm ready", "ready"), ("I've got it open", "ready"), ("we're out of sync", "level"), ("get us back in step", "level"),
    ("who paused it?", "why"), ("is Omar still watching?", "still Omar"), ("join Omar", "join Omar"), ("watch Shrek with Omar's Jarvis", "else Omar"),
])
def test_what_is_asked(said, want):
    assert repr(understand(said)) == want


@pytest.mark.parametrize("said", [
    "watch this with me", "watch a film with Omar on Saturday", "watch the football match with Omar tonight", "watch this movie with my friends", "join the meeting", "play that song with Omar", "I'm going to watch a film with Omar", "pause the video",
    "stop the video", "stop", "watch this page", "tell Omar to watch this", "remind me to watch this with Omar", "watch my PC", "play it with Omar", "keep it with Omar", "see that with Mum", "let's watch a movie with Dad", "it's on", "I'm up", "I got it", "we're behind", "he's ahead", "ready for school", "send this video to Omar"])
def test_what_is_left_alone(said):
    assert understand(said) is None


def test_an_offer_is_read_strictly():
    good = {"tube": "dQw4w9WgXcQ", "title": "A video", "at": 5, "asked": 1e9}
    assert read_offer(good) == good
    for bad in ({"tube": "../x"}, {"tube": "a" * 12}, {"tube": None}, {"title": 5}, {"at": -1}, {"at": "5"}, {"at": float("inf")}, {"asked": None}, {"at": True}):
        assert read_offer({**good, **bad}) is None
    assert len(read_offer({**good, "title": "x" * 5000})["title"]) <= 110


def row(title="Shrek", app="Chrome", status="Playing", position=100.0, duration=5400.0, **more):
    return {"title": title, "artist": "", "album": "", "app": app, "status": status, "current": False, "position": position, "duration": duration, **more}


def test_which_video_is_meant():
    assert video([row("Song", "Spotify.exe"), row("Lesson", status="Paused", current=True), row()]).title == "Shrek"
    assert video([row(status="Paused"), row("Lesson", status="Paused", current=True)]).title == "Lesson"
    assert video([row(duration=0), row(duration=1e12), row(album="An album")]) is None
    assert rows_in("nonsense") == [] and rows_in('[{"title": 5}]') == [] and rows_in(json.dumps([row(), row(app="a\nseek 5 b")])) == [row()]


# ---------- two of them ----------
class Page(threading.Thread):
    """The page of one display with YouTube's player on it."""

    def __init__(self, pictures, stage):
        super().__init__(daemon=True)
        self.p, self.stage, self.key, self.at, self.on, self.speed, self.done, self.stop, self.state, self.fails = pictures, stage, None, 0.0, False, 1.0, 0, False, 5, False
        self.start()

    def run(self):
        last = time.monotonic()
        while not self.stop:
            time.sleep(0.02)
            now = time.monotonic()
            dt, last = now - last, now
            card = self.stage.card if "card" in self.stage.open else None
            if not card or card.get("kind") != "video":
                self.key = None
                continue
            order = card["order"]
            if card["key"] != self.key:
                self.key, self.done, self.at, self.on = card["key"], 0, 0.0, False
                self.state = 5
            if order["n"] != self.done:
                self.done = order["n"]
                if order["do"] in ("seek", "place"):
                    self.at = float(order["by"])
                if order["do"] == "rate":
                    self.speed = order["by"]
                else:
                    self.on = order["do"] in ("play", "seek")
            if self.on:
                self.at, self.state = self.at + dt * self.speed, 1
            elif self.state == 1:
                self.state = 2
            if self.fails:
                self.p.from_page(self.key, "failed", 0)
            elif card.get("step"):
                self.p.from_page(self.key, {1: "on", 2: "off", 5: "ready"}[self.state], 0, self.at)


class Media:
    """Windows' media controls, with one browser."""

    def __init__(self):
        self.row, self.since, self.told, self.open = None, time.monotonic(), [], 0

    def controls(self):
        self.open += 1
        return self

    def put(self, **more):
        self.row, self.since = row(**more), time.monotonic()

    @property
    def rows(self):
        now = time.monotonic()
        if self.row and self.row["status"] == "Playing":
            self.row["position"] += now - self.since
        self.since = now
        return [dict(self.row)] if self.row else []

    @property
    def when(self):
        return time.monotonic()

    def look(self):
        return self.rows

    def tell(self, do, app="", title="", at=0.0):
        self.rows
        self.told.append(do)
        if do == "seek":
            self.row["position"] = at
        else:
            self.row["status"] = "Playing" if do == "play" else "Paused"

    def close(self):
        self.open -= 1


class Two(Both):
    def __init__(self, tmp_path):
        super().__init__(tmp_path)
        self.titles = {"aaaaaaaaaaa": ("How volcanoes erupt", "Mr Rock"), "bbbbbbbbbbb": ("Hot sex tape", "x")}
        for c in (self.lina, self.omar):
            c.hud = Hud(CFG, weather=None, port=0)
            c.p = Pictures(get=self.web)
            c.p.stage, c.hud.stage.pictures = c.hud.stage, c.p
            c.hud.stage.window = lambda what: True
            c.page, c.media, c.front, c.game, c.here = Page(c.p, c.hud.stage), Media(), None, "", True
            c.lines = Lines(c.friends, relay=None)
            c.w = WatchTogether(c.t, c.lines, c.p, lambda c=c: c.front, c.media.controls, lambda: True, lambda c=c: c.here, lambda c=c: c.game)
            c.t.handle = lambda text, c=c, talk=c.t.handle: c.w.handle(text) or talk(text)
            c.w.start()

    def web(self, url, most=0):
        id = url[-11:]
        if id not in self.titles:
            raise OSError("no")
        return json.dumps(dict(zip(("title", "author_name"), self.titles[id]))).encode()

    def until(self, sure, seconds=15):
        end = time.monotonic() + seconds
        while not sure():
            assert time.monotonic() < end, [(c.w.room, c.page.at, c.page.on, c.media.row) for c in (self.lina, self.omar)]
            self.carry()
            time.sleep(0.02)

    def tube(self):
        """Both watch the same YouTube video."""
        self.lina.p.play("aaaaaaaaaaa", "How volcanoes erupt", "Mr Rock", 40)
        self.lina.says("watch this with Omar"), self.lina.says("yes")
        self.carry()
        asked = self.omar.told()
        said = self.omar.says("yes")
        self.until(lambda: self.lina.page.on and self.omar.page.on and self.level())
        return asked, said

    def own(self):
        self.lina.media.put(), self.omar.media.put(position=3.0, status="Paused")
        self.lina.says("watch this in my browser with Omar"), self.lina.says("yes")
        self.carry()
        self.omar.told()
        self.omar.says("yes")
        self.until(lambda: self.omar.w.room.line and self.omar.media.row["status"] == "Playing" and self.level(1.0))

    def level(self, by=0.4):
        a, b = self.lina, self.omar
        return abs(a.page.at - b.page.at) < by if a.w.room.tube else abs(a.media.rows[0]["position"] - b.media.rows[0]["position"]) < by

    def close(self):
        for c in (self.lina, self.omar):
            c.page.stop = True
            c.w.close(), c.lines.close(), c.hud.stop()


@pytest.fixture
def b(tmp_path):
    two = Two(tmp_path)
    yield two
    two.close()


def test_a_youtube_video_on_both_screens(b):
    b.lina.p.play("aaaaaaaaaaa", "How volcanoes erupt", "Mr Rock", 40)
    said = b.lina.says("watch this with Omar")
    assert said == ("I'd ask Omar to watch “How volcanoes erupt” with you. It plays on my screen, on both sides, and a pause, play or skip on one does the same on the other. "
                    "The two computers connect directly for that, so each learns the other's internet address. Shall I ask?")
    b.carry()
    assert not b.omar.w.offers  # nothing before the yes
    assert b.lina.says("yes").startswith("Asked, sir. It starts once Omar is there")
    assert "hasn't heard of it yet" in b.lina.says("is Omar watching yet?")
    b.carry()
    assert "hasn't said yes yet" in b.lina.says("is Omar watching yet?")
    assert b.omar.told() == ("Lina asks if you'd watch “How volcanoes erupt”, by Mr Rock on YouTube, with them. I'd put it on my screen, and a pause, play or skip on one does the same on the other. "
                             "The two computers connect directly for that, so each learns the other's internet address. Shall we?")
    b.until(lambda: b.lina.page.on)
    assert b.omar.page.key is None  # and she goes on meanwhile
    assert b.omar.says("yes") == "On my screen, sir. It starts when both are ready."
    b.until(lambda: b.lina.page.on and b.omar.page.on and b.level() and b.omar.page.at > 40)
    assert b.lina.told() == "Omar is there, sir. Enjoy it."
    assert b.omar.says("is Lina still watching?") == "Lina is with you, sir, and the two are in step."
    b.until(lambda: b.omar.hud.stage.card["label"] == "Lina is watching too")
    # What one asks of his Jarvis, or does on the page, both do.
    assert b.omar.p.handle("pause the video") == "Paused."
    b.until(lambda: not b.lina.page.on)
    b.until(lambda: b.lina.hud.stage.card["label"] == "Omar paused it" and b.omar.hud.stage.card["label"] == "You paused it")
    assert b.lina.says("who paused it?") == "Omar did, sir." and b.omar.says("who paused it?") == "You did, sir."
    b.lina.page.on = True
    b.until(lambda: b.omar.page.on and b.level())
    b.lina.page.at = 900.0
    b.until(lambda: b.omar.page.at > 900 and b.level())
    b.omar.p.go_to("aaaaaaaaaaa", 100)
    b.until(lambda: b.lina.page.at < 200 and b.omar.page.at < 200 and b.lina.page.on and b.level())
    # And one leaves.
    assert b.omar.says("stop watching together") == "You're watching on your own again, sir. Lina's goes on without you."
    b.until(lambda: b.lina.w.room is None)
    heard = []  # he says it just after the room is shut
    b.until(lambda: heard.append(b.lina.told()) or heard[-1])
    assert heard[-1] == "Omar has stopped watching with you, sir. Yours goes on."
    assert b.lina.page.on and not b.lina.hud.stage.card["step"] and not b.lina.hud.stage.card["label"] and not b.lina.hud.stage.under
    b.lina.page.at = 5.0
    time.sleep(0.5)
    assert b.omar.page.at > 50


def test_a_no_tells_them_nothing(b):
    b.lina.p.play("aaaaaaaaaaa", "x", "", 0)
    b.lina.says("watch this with Omar"), b.lina.says("yes")
    b.carry()
    b.omar.told()
    sent = b.kinds()
    assert b.omar.says("no") == "Then not, sir. I've told Lina nothing."
    b.carry()
    assert b.kinds() == sent and not b.omar.w.offers and not b.omar.w.room and b.omar.page.key is None


def test_no_here_asks_nobody(b):
    b.lina.p.play("aaaaaaaaaaa", "x", "", 0)
    b.lina.says("watch this with Omar"), b.lina.says("no")
    b.carry()
    assert not b.lina.w.room and not b.omar.w.offers


def test_taken_back(b):
    b.lina.p.play("aaaaaaaaaaa", "x", "", 0)
    b.lina.says("watch this with Omar"), b.lina.says("yes")
    b.carry()
    b.omar.told()
    assert b.lina.says("stop watching with Omar") == "I've taken it back, sir."
    b.until(lambda: not b.omar.w.offers)
    assert "gone" in b.omar.says("yes") and not b.omar.w.room


def test_the_tab_in_front(b):
    b.lina.front = ("youtube.com/watch?v=aaaaaaaaaaa&t=95s", "How volcanoes erupt - YouTube")
    b.lina.media.put(title="How volcanoes erupt", position=250.0)
    b.lina.says("watch this with Omar"), b.lina.says("yes")
    b.carry()
    assert "from 1 minute 35 in" in b.omar.told()
    b.omar.says("yes")
    b.until(lambda: b.lina.page.on and b.omar.page.on and b.level())
    assert b.omar.page.at >= 250 and b.lina.media.row["status"] == "Paused"  # from where she really was, and not twice
    assert not b.lina.media.open


def test_what_each_has_open(b):
    b.lina.media.put(), b.omar.media.put(title="Something private", position=3.0)
    said = b.lina.says("watch this with Omar")
    assert "“Shrek”" in said and "Omar has to open it too" in said
    b.lina.says("yes")
    b.carry()
    assert "You'd open it yourself" in b.omar.told()
    assert b.omar.says("yes") == "Open “Shrek” here, sir, start it or not, as you like, and say, I'm ready."
    b.omar.media.row = None
    assert b.omar.says("I'm ready").startswith("I don't see it yet")
    b.omar.media.put(position=3.0, status="Paused")
    assert b.omar.says("I'm ready") == "There, sir. It starts when both are ready."
    b.until(lambda: b.omar.media.row["status"] == "Playing" and b.level(1.0))
    assert b.omar.media.row["position"] > 100
    b.omar.media.tell("pause", "")
    b.until(lambda: b.lina.media.row["status"] == "Paused")
    b.lina.media.tell("play", "")
    b.until(lambda: b.omar.media.row["status"] == "Playing" and b.level(1.0))
    b.lina.media.tell("seek", at=2000.0)
    b.until(lambda: b.omar.media.row["position"] > 1999 and b.level(1.0))


def test_something_else_there_ends_it_and_isnt_told(b, monkeypatch):
    from jarvis import watch_players

    monkeypatch.setattr(watch_players, "OTHER", 0.5)
    b.own()
    heard = []
    was = b.lina.w.room.step.heard
    b.lina.w.room.step.heard = lambda *a: heard.append(a[0]) or was(*a)
    b.omar.media.put(title="Something private", position=777.0)
    # Rooms are cleared before the line closes and the two notices are queued.
    b.until(lambda: b.omar.w.room is None and b.lina.w.room is None and
            len(b.omar.t.news) == 1 and len(b.lina.t.news) == 2)
    assert "something else is on in your player" in b.omar.told() and "is there" in b.lina.told() and "stopped watching with you" in b.lina.told()
    assert "private" not in json.dumps(heard) and "777" not in json.dumps(heard)
    told = len(b.omar.media.told)
    b.lina.media.tell("pause", "")
    time.sleep(0.6)
    assert len(b.omar.media.told) == told and b.omar.media.row["status"] == "Playing" and not b.omar.media.open and not b.lina.media.open


def test_netflix_is_never_moved(b):
    b.lina.front, b.omar.front = ("https://www.netflix.com/watch/1", "x"), ("https://www.netflix.com/watch/1", "x")
    b.lina.media.put(), b.omar.media.put(position=100.0, status="Paused")
    assert "Netflix doesn't let me move it" in b.lina.says("watch this with Omar")
    b.lina.says("yes")
    b.carry()
    b.omar.told(), b.omar.says("yes")
    b.until(lambda: b.omar.media.row["status"] == "Playing" and b.level(1.2))
    b.lina.media.tell("seek", at=2000.0)
    b.until(lambda: b.lina.media.row["status"] == "Paused" and b.omar.media.row["status"] == "Paused")
    assert "seek" not in b.omar.media.told and "Lina went to 33 minutes 20, sir. I can't move yours there" in b.omar.told()
    b.omar.media.row["position"] = 2001.0
    b.until(lambda: b.lina.media.row["status"] == b.omar.media.row["status"] == "Playing" and b.level(1.2))
    assert "seek" not in b.omar.media.told


def test_another_card_over_it_and_back(b):
    b.tube()
    b.omar.hud.stage.put_up("Weather", "Sunny")
    b.until(lambda: not b.lina.page.on)
    at = b.lina.page.at
    b.omar.hud.stage.hide("card")
    b.until(lambda: b.lina.page.on and b.omar.page.on and b.level())
    assert abs(b.omar.page.at - at) < 5
    b.omar.hud.stage.hide("card")  # and now the video itself
    b.until(lambda: b.omar.w.room is None and b.lina.w.room is None)
    assert "the video was closed" in b.omar.told()


def test_only_on_youtube_itself(b):
    b.omar.page.fails = True
    b.lina.p.play("aaaaaaaaaaa", "x", "", 0)
    b.lina.says("watch this with Omar"), b.lina.says("yes")
    b.carry()
    b.omar.told(), b.omar.says("yes")
    b.until(lambda: b.omar.w.room is None and b.lina.w.room is None)
    assert "watch this in my browser with Lina" in b.omar.told()
    b.until(lambda: any("in my browser with Omar" in n for n in b.lina.t.news))


def test_the_line_breaks_and_they_find_each_other(b, monkeypatch):
    monkeypatch.setattr(watch_together, "AGAIN", (0, 0.5, 0.5, 0.5))
    b.tube()
    b.lina.w.room.line.close()
    b.until(lambda: b.lina.w.room.line is None and b.omar.w.room.line is None)
    b.lina.page.on = False
    b.until(lambda: b.omar.w.room.line and not b.omar.page.on)
    monkeypatch.setattr(watch_together, "GIVE_UP", 0.3)
    monkeypatch.setattr(b.omar.lines, "ring", lambda *a, **k: False)
    b.lina.w.room.line.close()
    b.until(lambda: b.lina.w.room is None and b.omar.w.room is None)
    told = b.omar.told()
    assert "watching on your own" in told or "Lina has stopped watching with you" in told  # whichever comes first: he gives up, or word comes that hers did


def test_what_a_friend_calls_it_isnt_believed(b):
    b.lina.p.play("bbbbbbbbbbb", "Cute cats", "", 0)
    offer = {"do": "offer", "id": "ab" * 8, "tube": "bbbbbbbbbbb", "title": "Cute cats", "at": 0, "asked": round(time.time())}
    b.lina.friends.send(b.lina.friends.find("Omar"), KIND, offer)
    b.carry()
    assert "rather not put on" in b.omar.told() and not b.omar.w.offers
    b.lina.friends.send(b.lina.friends.find("Omar"), KIND, {**offer, "id": "cd" * 8, "tube": "ccccccccccc"})
    b.carry()
    assert "Cute cats" not in b.omar.told()


def test_old_ones_and_too_many_are_let_go(b):
    omar = b.lina.friends.find("Omar")
    offer = {"do": "offer", "tube": "aaaaaaaaaaa", "title": "x", "at": 0}
    b.lina.friends.send(omar, KIND, {**offer, "id": "ab" * 8, "asked": round(time.time()) - 3000})
    b.carry()
    assert not b.omar.w.offers
    for i in range(10):
        b.lina.friends.send(omar, KIND, {**offer, "id": f"{i:016x}", "asked": round(time.time())})
        b.carry()
        assert len(b.omar.w.offers) == 1
        assert bool(b.omar.told()) == (i < watch_together.MOST_TOLD)
        b.omar.says("no")


def test_not_from_afar_nor_in_a_game(b):
    b.lina.p.play("aaaaaaaaaaa", "x", "", 0)
    b.lina.here = False
    assert "at the computer" in b.lina.says("watch this with Omar")
    b.lina.here = True
    b.lina.says("watch this with Omar"), b.lina.says("yes")
    b.carry()
    b.omar.told()
    b.omar.here = False
    assert "at the computer" in b.omar.says("yes") and b.omar.page.key is None
    b.omar.here, b.omar.game = True, "Rocket League"
    assert "Shall we?" in b.omar.says("join Lina")
    assert "while you're in Rocket League" in b.omar.says("yes") and b.omar.page.key is None
    b.omar.game = ""
    b.omar.says("join Lina"), b.omar.says("yes")
    b.until(lambda: b.lina.page.on and b.omar.page.on)


def test_nothing_to_watch_and_nobody_to_watch_with(b):
    assert b.lina.says("watch this with Omar").startswith("I don't see a video")
    assert b.lina.w.handle("watch this with Sara") is None and "not connected with Sara" in b.lina.says("start a watch party with Sara")
    omar = b.lina.friends.find("Omar")
    b.lina.friends.find = lambda name: omar
    assert "one friend at a time" in b.lina.w.handle("watch this with Omar and Sara")
    assert b.lina.says("I'm ready") is None and b.lina.says("we're out of sync") is None and b.lina.says("who paused it?") is None


def test_a_friend_who_is_gone(b):
    b.tube()
    b.lina.says("disconnect Omar's Jarvis"), b.lina.says("yes")
    b.until(lambda: b.lina.w.room is None)
    assert b.lina.page.on and not b.lina.hud.stage.card["step"]


def test_the_own_player_says_when_it_is_gone():
    now = [0.0]
    c = SimpleNamespace(rows=[row()], when=0.0)
    p = OwnPlayer(c, Seen("Shrek", "Chrome", 100, True), clock=lambda: now[0])
    assert p.read().at == 100 and p.movable and not OwnPlayer(c, Seen("Netflix", "Chrome", 0, True)).movable
    c.rows = []
    assert p.read() is None and not p.gone
    now[0] = 6.0
    assert p.read() is None and p.gone == "closed"
    p = OwnPlayer(c, Seen("Shrek", "Chrome", 100, True), clock=lambda: now[0])
    c.rows = [row(status="Paused", position=5399.5)]
    assert p.read().over
    now[0] = 30.0
    assert p.read() is None and p.gone == "closed"  # PowerShell is gone


def test_the_video_after_it_is_left_alone():
    told = []
    c = SimpleNamespace(rows=[row(title="Next episode")], when=0.0, tell=lambda *a: told.append(a))
    p = OwnPlayer(c, Seen("Shrek", "Chrome", 100, True), clock=lambda: 1.0)
    p.pause()
    assert told == [("pause", "Chrome", "Shrek", 0.0)]  # and only that one is stopped
    p.read()
    p.pause(), p.go(5, True)
    assert len(told) == 1


def test_a_title_that_has_to_be_cleaned(b):
    b.lina.media.put(title="Shrek  [[2]] " + "x" * 150), b.omar.media.put(position=3.0, status="Paused")
    b.lina.says("watch this with Omar"), b.lina.says("yes")
    b.carry()
    b.omar.told(), b.omar.says("yes"), b.omar.says("I'm ready")
    b.until(lambda: b.lina.w.room and b.lina.w.room.state == "on" and b.omar.media.row["status"] == "Playing")


def test_a_copy_that_goes_on_talking_moves_nothing(b):
    b.tube()
    r = b.omar.w.room
    b.lina.w._over = lambda *a: None  # hers doesn't hang up
    b.omar.says("stop watching together")
    at = b.omar.page.at
    b.lina.page.at = 3000.0
    time.sleep(1)
    assert r.step and at <= b.omar.page.at < at + 5


def test_stopping_what_isnt_on(b):
    assert "not watching anything with anyone" in b.lina.says("stop watching together")
    assert "not watching anything with Omar" in b.lina.says("stop watching with Omar")
    assert b.lina.w.handle("stop watching") is None  # that is some other watching
    assert b.lina.w.handle("stop watching with Zed") is None


def test_nobody_is_there_when_the_friend_comes(b):
    b.lina.p.play("aaaaaaaaaaa", "x", "", 0)
    b.lina.says("watch this with Omar"), b.lina.says("yes")
    b.carry()
    b.lina.here = False
    b.omar.told(), b.omar.says("yes")
    b.until(lambda: b.lina.w.room is None and b.omar.w.room is None)
    assert "you were away" in b.lina.told()


def covered(c, on=True):
    """They begin to share their screen, or have stopped (screen_share.py)."""
    c.hud.bus.share = SimpleNamespace(aloud=lambda text: text) if on else None
    c.hud.stage.sharing("You're sharing your screen." if on else None)


def test_his_screen_is_covered_while_they_share_it(b):
    b.lina.p.play("aaaaaaaaaaa", "How volcanoes erupt", "Mr Rock", 40)
    covered(b.lina)
    assert "Not while you're sharing your screen" in b.lina.says("watch this with Omar") and not b.lina.w.room
    covered(b.lina, False)
    b.tube()
    covered(b.omar)  # the curtain takes the video away, and Lina mustn't wait for it
    b.until(lambda: b.omar.w.room is None and b.lina.w.room is None)
    assert "as you're sharing your screen" in b.omar.told() and b.lina.told().startswith("Omar is there") and b.lina.page.on


def test_an_offer_waits_for_the_curtain(b):
    b.lina.p.play("aaaaaaaaaaa", "How volcanoes erupt", "Mr Rock", 40)
    b.lina.says("watch this with Omar"), b.lina.says("yes")
    b.carry()
    b.omar.told()
    covered(b.omar)
    assert "Say, join Lina, afterwards" in b.omar.says("yes") and b.omar.w.offers
    covered(b.omar, False)
    assert b.omar.says("join Lina").endswith("Shall we?")
    b.omar.says("yes")
    b.until(lambda: b.omar.page.on and b.level())
