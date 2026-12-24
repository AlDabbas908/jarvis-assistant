"""Being woken like in the films (jarvis/wake_up.py): what sets it, what happens at the time, and that it always wakes the user."""
import threading
import time
import types
from datetime import datetime, timedelta

import pytest
from test_actions import runner
from test_jarvis import CFG

from jarvis import main as jmain
from jarvis import wake_up
from jarvis.brain import Brain
from jarvis.hud import EventBus
from jarvis.reminders import Reminder, Reminders, parse
from jarvis.repeats import Repeats
from jarvis.wake_up import Morning, Music, WakeUp, film, line, morning

NS = types.SimpleNamespace
NIGHT = datetime(2026, 12, 23, 23, 0)
SEVEN = datetime(2026, 12, 24, 7, 0)


def until(true, seconds=4):
    end = time.time() + seconds
    while time.time() < end:
        if true():
            return True
        time.sleep(0.005)
    return False


# ---------- asking for it ----------
@pytest.mark.parametrize("said, due, what", [
    ("Wake me up like Tony Stark at 7", "24T07:00", "film"), ("Jarvis, wake me up at 7 like in the films, please", "24T07:00", "film"),
    ("Wake me up like Tony Stark at 7 to AC/DC", "24T07:00", "film to AC/DC"), ("Wake me up like in the movies tomorrow at 6:30 with some calm piano.", "24T06:30", "film to calm piano"),
    ("Set a film alarm for 7", "24T07:00", "film"), ("Set an alarm for 7 with a sunrise", "24T07:00", "film"), ("Wake me up like Iron Man at quarter to 7", "24T06:45", "film"),
    ("Wake me up to Back in Black like Tony Stark at seven", "24T07:00", "film to Back in Black"), ("wake me up in 8 hours like a movie star", "24T07:00", "film"),
    ("wake me up at 7", "24T07:00", "")])
def test_what_sets_one(said, due, what):
    assert parse(said, NIGHT) == Reminder(f"2026-12-{due}:00", "alarm", what)


@pytest.mark.parametrize("said", ["play music like in the movies", "remind me to watch a film at 7", "what alarm does Tony Stark have?", "wake up Ultron"])
def test_what_does_not(said):
    assert film(said) == (said, "")


def test_what_he_says_when_it_is_set_listed_and_cancelled():
    r = Reminders(now=lambda: NIGHT, user="Mohammed")
    r.handle("wake me up at 7")
    assert r.handle("Wake me up like Tony Stark at 7") == "I'll wake you at 7 AM tomorrow, like in the films, Mohammed. Leave me running for it."
    assert [i.what for i in r.items] == ["film"]  # the plain one at the same time is gone
    assert "film alarm" in r.handle("what alarms do I have?")
    assert r.handle("cancel my alarm") == "Alarm cancelled." and not r.items
    assert r.handle("wake me up like Tony Stark") == "At what time, Mohammed?" and "7 AM" in r.handle("at 7")
    assert r.items[0].what == "film"


def test_every_weekday():
    r = Repeats(now=lambda: NIGHT, user="Mohammed")
    assert "like in the films" in r.handle("Wake me up like Tony Stark every weekday at 7")
    assert (r.items[0].kind, r.items[0].what) == ("alarm", "film")
    r.handle("wake me up every day at 9")
    assert r.items[1].what == ""


# ---------- what he says ----------
WX = {"temp": 8.2, "text": "Clear sky", "days": [{"date": "2026-12-24", "max": 16.1}]}


def lesson(h, m, what):
    return {"start": SEVEN.replace(hour=h, minute=m), "end": None, "subject": what}


def test_the_time_the_weather_and_what_is_first():
    m = morning({"weather": WX, "lessons": [lesson(8, 10, "Physics"), lesson(9, 0, "Maths")],
                 "calendar": [{"start": SEVEN.replace(hour=0), "subject": "Eid", "all_day": True}, {"start": SEVEN.replace(hour=18), "subject": "Padel", "all_day": False}]}, {}, SEVEN)
    assert line(0, "Mohammed", SEVEN, m) == "Good morning, Mohammed. It's 7 AM. It's 8 degrees outside and clear, going up to 16. First is Physics, at 8:10 AM."
    assert m.outside == ("8°, clear", "16° later") and m.first == ("Physics", "8:10 AM")
    assert line(1, "Mohammed", SEVEN, m) == "It's 7 AM, Mohammed. Physics is at 8:10 AM."


def test_only_a_day_he_could_read_is_called_empty():
    assert "nothing on your calendar" in morning({"lessons": [], "calendar": []}, {}, SEVEN).said
    assert morning({"calendar": []}, {"lessons": "late"}, SEVEN).said == "" and morning({}, {}, SEVEN) == Morning()


# ---------- the music ----------
class Spotify:
    """Spotify and Windows' volume for it."""
    KEY = r"x|\Device\Spotify.exe%b{0}"

    def __init__(self, on=False, level=0.8):
        self.on, self.level, self.heard, self.asked, self.windows, self._turned_down, self.fail = on, level, [], [], self, {}, False

    def volumes(self):
        return {self.KEY: self.level, "chrome.exe": 0.5}

    def set_volumes(self, to):
        assert set(to) == {self.KEY}
        self.level = to[self.KEY]
        if self.on:
            self.heard.append(self.level)

    def spotify_playing(self):
        return self.on

    def spotify_resume(self):
        self.asked.append("resume")
        if self.fail:
            raise RuntimeError("no Spotify")
        self.on = True

    def play_music(self, what):
        self.asked.append(what)
        self.spotify_resume()

    def media(self, what):
        assert what == "pause"
        self.on = False


@pytest.fixture
def quick(monkeypatch):
    for name, to in {"FADE_IN": 0.3, "FADE_OUT": 0.05, "NO_MUSIC": 0.1, "LIGHT_FIRST": 0.1, "GAP": 0.15, "LINES": 4}.items():
        monkeypatch.setattr(wake_up, name, to)


def test_it_comes_up_from_nothing_and_is_put_away_again(quick, tmp_path):
    s = Spotify()
    m = Music(s, s, tmp_path / "v.json", tick=0.01)
    m.begin("AC/DC")
    assert until(lambda: s.on and s.level > 0.78)
    assert s.asked[0] == "AC/DC" and s.heard[0] < 0.1 and s.heard == sorted(s.heard) and (tmp_path / "v.json").exists()
    m.under = True
    assert until(lambda: s.level < 0.3)
    m.end()
    assert not s.on and s.level == 0.8 and not (tmp_path / "v.json").exists()


def test_what_he_did_not_start_is_left_alone(quick):
    s = Spotify(on=True)
    m = Music(s, s, tick=0.01)
    m.begin()
    time.sleep(0.05)
    m.end()
    assert s.on and s.level == 0.8 and not s.asked


def test_it_can_stay_on_for_someone_who_is_up(quick):
    s = Spotify()
    m = Music(s, s, tick=0.01)
    m.begin()
    assert until(lambda: s.on)
    m.leave_on()
    assert until(lambda: not m._thread.is_alive()) and s.on and s.level == 0.8


def test_the_volume_comes_back_after_a_crash_and_when_spotify_never_starts(quick, tmp_path):
    s = Spotify(level=0.1)
    (tmp_path / "v.json").write_text('{"%s": 0.8}' % s.KEY.replace("\\", "\\\\"))
    Music(s, s, tmp_path / "v.json").mend()
    assert s.level == 0.8 and not (tmp_path / "v.json").exists()
    s.fail = True
    m = Music(s, s, tmp_path / "v.json", tick=0.01)
    m.begin("AC/DC")
    assert until(lambda: not m._thread.is_alive()) and s.level == 0.8 and not s.on


def test_the_volume_is_left_to_him_while_the_user_talks(quick):
    s = Spotify()
    m = Music(s, s, tick=0.01)
    m.begin()
    assert until(lambda: s.on and s.level > 0.1)
    s._turned_down = {s.KEY: [s.level, 0.02]}
    time.sleep(0.03)
    s.level = 0.02
    time.sleep(0.05)
    assert s.level == 0.02
    m.end()
    assert not s.on and s.level == 0.8


# ---------- the whole of it ----------
class PC(Spotify):
    def __init__(self):
        super().__init__()
        self.pc_volume, self.done = (12, True), []

    def volume_now(self):
        return self.pc_volume

    def volume(self, how, amount=0):
        self.done.append((how, amount))


def room(said, clock=lambda: SEVEN, look=None, music=True):
    pc = PC()
    briefing = NS(include=("weather", "calendar", "school"), look=look or (lambda names, day, wait: ({"weather": WX, "lessons": [lesson(8, 10, "Physics")], "calendar": []}, {})))
    brain = NS(actions=NS(pc=pc, sound=None), briefing=briefing, reminders=Reminders(now=clock), log=NS(write=lambda kind, **k: brain.logged.append((kind, k))), logged=[])
    w = WakeUp(brain, Music(pc, pc, tick=0.01) if music else None, user="Mohammed", now=clock)
    w.page, w.asked = [], 0.0
    w.say = lambda text, sound: said.append((text, sound))
    w.show = lambda **data: w.page.append(data)
    w.last_request = lambda: w.asked
    return w, pc


def test_light_then_music_then_him_until_somebody_answers(quick):
    said = []
    w, pc = room(said)
    assert w.takes("film to AC/DC", SEVEN)
    assert until(lambda: len(said) == 3)
    assert [p["do"] for p in w.page[:2]] == ["begin", "facts"] and w.shown()["first"] == ("Physics", "8:10 AM") and w.shown()["do"] == "begin"
    assert pc.asked[0] == "AC/DC" and pc.done == [("unmute", 0), ("set", 40)]
    assert said[0][0].startswith("Good morning, Mohammed. It's 7 AM.") and [s for _, s in said] == [False, False, True]
    w.asked = time.time()
    assert w.heard("Good morning, Jarvis") == "Good morning, Jarvis"
    assert w.page[-1] == {"do": "end", "how": "up"} and until(lambda: not pc.on and pc.level == 0.8)
    n = len(said)
    time.sleep(0.3)
    assert len(said) == n and w.shown() == {"do": "end", "how": "up"}
    assert w.brain.logged == [("wake_up", {"lines": n, "answered": True, "music": "AC/DC"})]


def test_five_more_minutes(quick):
    said = []
    w, pc = room(said)
    w.takes("film to AC/DC", SEVEN)
    assert until(lambda: said)
    w.heard("Jarvis, five more minutes please")
    assert w.page[-1]["how"] == "sleep" and until(lambda: not pc.on)
    assert "5 minutes more" in w.brain.reminders.handle("five more minutes please")
    assert w.brain.reminders.items == [Reminder("2026-12-24T07:05:00", "alarm", "film to AC/DC")]


@pytest.mark.parametrize("words", ["let me sleep for ten more minutes", "another ten minutes", "snooze", "wake me up again in ten minutes"])
def test_other_ways_to_say_it(words):
    r = Reminders(now=lambda: SEVEN)
    r.rang_now("alarm", SEVEN, "film")
    assert wake_up._LATER.fullmatch(words) and "10 minutes more" in r.handle(words)


def test_im_up_is_a_good_morning_and_other_requests_leave_the_music(quick):
    w, pc = room([])
    w.takes("film", SEVEN)
    assert until(lambda: pc.on) and w.heard("All right, I'm up, Jarvis") == "Good morning"
    assert until(lambda: not pc.on)
    w.takes("film", SEVEN)
    assert until(lambda: pc.on) and w.heard("what's the news?") == "what's the news?" and not w.on
    assert until(lambda: not w.music._thread.is_alive()) and pc.on
    assert w.heard("I'm up") == "I'm up"  # nothing is going on: it's his to answer


def test_stop_the_alarm_is_answered_once():
    w, _ = room([])
    w.on = True
    w.heard("stop the alarm")
    assert w.answer() == "Very good, Mohammed." and w.answer() == ""


def test_he_talks_whatever_else_fails(quick):
    said = []

    def broken(*a, **k):
        raise RuntimeError("no")
    w, pc = room(said, look=broken)
    pc.fail, pc.volume_now, w.show, w.wake_screen, w.to_phone = True, broken, broken, broken, broken
    w.takes("film", SEVEN)
    assert until(lambda: said) and said[0][0] == "Good morning, Mohammed. It's 7 AM."
    w.end()


def test_if_he_cannot_even_do_that_it_is_the_usual_alarm(quick):
    usual = []
    w, _ = room([])
    w.say, w.usual = None, usual.append
    w.takes("film", SEVEN)
    assert until(lambda: usual) and usual == ["It's 7:00 AM, Mohammed. This is your alarm."] and until(lambda: not w.on)


def test_nobody_answers(quick):
    said = []
    w, pc = room(said)
    w.takes("film", SEVEN)
    assert until(lambda: not w.on) and len(said) == 4 and until(lambda: not pc.on)


def test_which_alarms_he_takes():
    w, _ = room([])
    w._run = lambda *a: None
    assert not w.takes("", SEVEN)
    w.not_now = lambda: "a game"
    assert not w.takes("film", SEVEN)
    w.not_now, w.always = (lambda: ""), True
    assert not w.takes("", SEVEN.replace(hour=15)) and w.takes("", SEVEN)


def test_the_computer_is_kept_awake_for_it(monkeypatch):
    w, _ = room([], clock=lambda: NIGHT)
    done = []
    w.awake = NS(on=lambda: done.append("on"), off=lambda: done.append("off"))
    monkeypatch.setattr(wake_up, "plugged_in", lambda: True)
    assert not w.look_ahead(False)
    w.brain.reminders.handle("wake me up at 7")
    assert not w.look_ahead(False)
    w.brain.reminders.handle("wake me up like Tony Stark at 7")
    assert w.look_ahead(False) and w.look_ahead(True) and done == ["on"]
    w.brain.reminders.handle("cancel my alarm")
    assert not w.look_ahead(True) and done == ["on", "off"]
    w.brain.reminders.handle("wake me up like Tony Stark at 7")
    monkeypatch.setattr(wake_up, "plugged_in", lambda: False)
    assert not w.look_ahead(False)


# ---------- with the rest of Jarvis ----------
class Speaker:
    def __init__(self):
        self.said = []

    def say(self, text, *a):
        self.said.append(text)


def test_from_the_alarm_to_good_morning(quick, monkeypatch):
    monkeypatch.setattr(wake_up, "monitor_on", lambda: None)
    monkeypatch.setattr(wake_up, "LOOK_EVERY", 0.05)
    r, sp, bus = Reminders(), Speaker(), EventBus()
    brain = Brain(CFG, ask=None, actions=runner(), reminders=r)
    brain.briefing.look = lambda *a: ({}, {})
    brain.briefing.give = lambda day, **k: ("Your day.", "Your day.", {"title": "Today", "text": "x", "kind": "briefing"})
    brain.briefing.now = lambda: SEVEN
    brain.wake_up.music = brain.wake_up.awake = None
    events = []
    bus.taps.append(lambda event, data: events.append((event, data)))
    announce = jmain.announcer(brain, sp, bus)
    jmain._wake_like_a_film(brain, bus, announce)
    try:
        threading.Thread(target=r.run, args=(announce,), daemon=True).start()
        r.add(Reminder((datetime.now() + timedelta(seconds=0.05)).isoformat(), "alarm", "film"))
        assert until(lambda: sp.said) and "It's " in sp.said[0] and "your alarm" not in sp.said[0]
        assert ("wake" in [e for e, _ in events]) and "alert" not in [e for e, _ in events]
        jmain.respond(brain, sp, "I'm up", bus, source="typed")
        assert "Your day." in sp.said[-1] and [d for e, d in events if e == "wake"][-1]["do"] == "end"
        n = len(sp.said)
        time.sleep(0.3)
        assert len(sp.said) == n
        brain.wake_up.takes("film", datetime.now())
        jmain.handle_command("stop", "stop", brain, sp, bus)
        assert not brain.wake_up.on
    finally:
        brain.wake_up.close()
        jmain._last_request[0] = 0.0
