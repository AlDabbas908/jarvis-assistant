"""Everyday requests that went wrong in the runs of tests/live_tasks.py, 2026-12-22."""
import json
import re
import sys
import types
from datetime import datetime, timedelta, timezone

import pytest
from test_actions import FakeOutlook, FakePC
from test_repeating import Model, act, plan, respond

from jarvis.actions import Action, ActionError, ActionRunner, Plan, quick_actions
from jarvis.actions import outlook as ol
from jarvis.brain import Brain
from jarvis.commands import classify
from jarvis.config import load_config
from jarvis.notes import parse_remember
from jarvis.personality import instant_answer
from jarvis.reminders import Reminders
from jarvis.router import local_route
from jarvis.school import fix_levels

NOW = datetime(2026, 12, 22, 14, 0)


@pytest.mark.parametrize("said", [
    "next", "Next.", "What?", "tonight", "Remind me to study at 8 pm tonight", "remind me to call Omar tonight",
    "text", "quite", "Set an alarm for tonight", "I'm free tonight", "want"])
def test_ordinary_words_never_shut_him_down_or_stop_him(said):
    assert classify(said) is None


@pytest.mark.parametrize("said,tool,target,count", [
    ("next", "media", "next", 0), ("skip this one", "media", "next", 0), ("stop the music", "media", "pause", 0),
    ("set the volume to fifty percent", "volume", "set", 50), ("volume thirty", "volume", "set", 30),
    ("volume twenty five", "volume", "set", 25), ("turn the volume down to 20", "volume", "set", 20),
    ("turn the volume to max", "volume", "set", 100), ("lower the volume a bit", "volume", "down", 10),
    ("raise the volume by twenty", "volume", "up", 20), ("mute my pc", "volume", "mute", 0),
    ("unmute it", "volume", "unmute", 0), ("put my laptop to sleep", "power", "sleep", 0),
    ("search my emails for physics", "email_search", "physics", 5), ("look for the invoice in my inbox", "email_search", "the invoice", 5),
    ("what do I have tomorrow?", "calendar", "tomorrow", 0), ("what's on today", "calendar", "today", 0),
    ("do I have anything on Friday", "calendar", "friday", 0)])
def test_quick_commands_in_everyday_words(said, tool, target, count):
    steps = quick_actions(said)
    assert steps and (steps[0].tool, steps[0].target, steps[0].count) == (tool, target, count)


@pytest.mark.parametrize("said", ["what's today", "what is tomorrow", "close everything", "search for my physics notes",
                                  "volume of a sphere", "the sound of music", "what's on my mind"])
def test_what_only_looks_like_one_is_left_alone(said):
    assert quick_actions(said) is None


@pytest.mark.parametrize("said,route", [
    ("play some Drake", "pc"), ("play my liked songs", "pc"), ("what song is this", "pc"), ("turn on bluetooth", "pc"),
    ("turn the brightness down", "pc"), ("am I free on Friday afternoon", "pc"), ("cancel my dentist appointment", "pc"),
    ("forward that email to Omar", "pc"), ("let's play a game", "chat"), ("play twenty questions", "chat"),
    ("how does bluetooth work", "chat")])
def test_routes_without_asking_a_model(said, route):
    assert local_route(said, load_config()).route == route


def test_the_jacket_question_gets_an_answer():
    w = {"place": "Amman", "temp": 11, "text": "Partly cloudy", "units": "C",
         "days": [{"date": "2026-12-22", "text": "Clear", "max": 14, "min": 6, "rain": 5}]}
    assert "take a jacket" in instant_answer("What's the weather like, do I need a jacket?", weather=w)
    assert "take a jacket" in instant_answer("do I need a jacket", weather=w)
    assert "won't need a jacket" in instant_answer("do I need a jacket", weather={**w, "temp": 25, "days": []})
    assert "jacket" not in instant_answer("how cold is it outside", weather=w)


@pytest.mark.parametrize("said,noted", [
    ("Remember my cousin Dana's birthday is on the third of March", "My cousin Dana's birthday is on the third of March"),
    ("remember my padel is on Sundays", "My padel is on Sundays"),
    ("note down that I need a charger", "I need a charger")])
def test_facts_without_that_are_really_saved(said, noted):
    assert parse_remember(said)[2] == noted


@pytest.mark.parametrize("said", ["remember my keys", "remember the milk", "don't forget to email Omar", "remember when we met"])
def test_what_is_not_a_fact_is_not_saved(said):
    assert parse_remember(said) is None


def test_timers_the_way_people_ask():
    r = Reminders(now=lambda: NOW)
    assert r.handle("how long left?") is None  # no timer, so it's about something else
    r.handle("set a timer for ten minutes")
    assert r.handle("How long left?") == "10 minutes left, sir."
    assert r.handle("Remind me to study at 8 pm tonight") == "I'll remind you to study at 8 PM."
    assert r.handle("cancel the padel one") is None
    assert r.handle("cancel the study one") == "Reminder cancelled."
    assert "7 AM tomorrow" in r.handle("set an alarm for tomorrow at 7")
    assert [i.kind for i in r.items] == ["timer", "alarm"]


def test_enter_after_a_web_address_needs_no_yes():
    hands = ActionRunner(FakePC(), FakeOutlook(), settle_seconds=0)
    hands.run(Plan(actions=[Action("open", "Chrome"), Action("type_text", text="https://www.youtube.com"), Action("press_keys", "enter")]))
    assert ("press", "enter") in hands.pc.calls
    hands.run(Plan(actions=[Action("open", "Chrome"), Action("type_text", text="hi Omar"), Action("press_keys", "enter")]))
    assert hands.awaiting()


def test_one_filler_not_two(tmp_path):
    cfg = load_config()
    cfg.router["mode"] = "rules"
    cfg.raw["speed"]["filler_after_seconds"] = 0
    model = Model("[[do]]", plan(act("volume", "mute"), say="Muted."))
    slow = lambda *a, **k: (__import__("time").sleep(0.1), model(*a, **k))[1]
    said, _ = respond(Brain(cfg, ask=slow, actions=ActionRunner(FakePC(), FakeOutlook())), "silence the thing for me")
    assert len(said) == 2 and said[-1] == "Muted."


# ---------- moving and cancelling events ----------
class Event:
    AllDayEvent, Location, MeetingStatus, IsRecurring, Duration, EntryID = False, "", 0, False, 60, ""

    def __init__(self, subject, start, **kw):
        self.Subject, self.at, self.saved, self.gone = subject, start, 0, False
        self.__dict__.update(kw)
    @property
    def Start(self): return self.at
    @Start.setter
    def Start(self, when):  # as pywin32 does it in Amman: a plain time is moved to UTC, a labelled one isn't
        self.at = when if when.tzinfo else (when - timedelta(hours=3)).replace(tzinfo=timezone.utc)
    @property
    def End(self): return self.Start + timedelta(minutes=self.Duration)
    def Save(self): self.saved += 1
    def Delete(self): self.gone = True


def calendar(*events):
    class Items:
        def Sort(self, *a): pass
        def Restrict(self, test):
            left = iter(sorted((e for e in events if not e.gone), key=lambda e: e.Start))
            step = lambda: next(left, None)
            return types.SimpleNamespace(GetFirst=step, GetNext=step)
    o = ol.Outlook()
    o._call = lambda fn, *a, **k: fn(*a)
    o._folder = lambda which: types.SimpleNamespace(Items=Items())
    return o


def at(days, hour):
    return datetime.now().replace(hour=hour, minute=0, second=0, microsecond=0) + timedelta(days=days)


@pytest.mark.parametrize("order, read", [("0", ("%m/%d/%Y", "%d/%m/%Y")), ("1", ("%d/%m/%Y", "%m/%d/%Y")), ("2", ("%Y-%m-%d", "%m/%d/%Y", "%d/%m/%Y"))])
def test_a_day_is_the_same_day_however_the_pc_writes_dates(monkeypatch, order, read):
    """Outlook takes the first reading that is a date at all, so 01/05 is another day on a PC that puts the day first."""
    monkeypatch.setitem(sys.modules, "win32api", types.SimpleNamespace(GetLocaleInfo=lambda who, what: order))
    dentist = Event("Dentist", datetime(2027, 1, 5, 16))

    def day(said):
        for fmt in read:
            try:
                return datetime.strptime(said.split()[0], fmt)
            except ValueError:
                pass
        raise ValueError(said)

    class Items:
        def Sort(self, *a): pass
        def Restrict(self, test):
            end, start = (day(d) for d in re.findall(r"'(.*?)'", test))
            left = iter([dentist] if start <= dentist.Start <= end else [])
            return types.SimpleNamespace(GetFirst=lambda: next(left, None), GetNext=lambda: next(left, None))
    o = calendar()
    o._folder = lambda which: types.SimpleNamespace(Items=Items())
    assert "Dentist at 4 PM" in o.calendar("2027-01-05")


@pytest.mark.parametrize("country, there", [("GB", "Sunday"), ("JO", "Friday")])
def test_the_weekend_is_the_one_where_they_live(country, there):
    from jarvis import weather as wx

    days = [at(n, 11) for n in range(1, 15)]
    o = calendar(*(Event(f"{d:%A} thing", d) for d in days if f"{d:%A}" in ("Friday", "Sunday")))
    w = wx.WeatherService("Leeds")
    w._place = {"name": "Somewhere", "code": country, "lat": 0, "lon": 0}
    brain = Brain(load_config(), ask=Model(), actions=ActionRunner(FakePC(), o), weather=w)
    said = brain.instant("what's on next weekend").text
    assert f"{there} thing" in said and said.count("thing") == 1


def test_an_event_is_moved_not_added_again():
    padel, other = Event("Padel with Omar", at(3, 17)), Event("Dentist", at(1, 16))
    new = at(3, 18)
    said = calendar(padel, other).change_event("padel", start=new.isoformat())
    assert padel.Start.replace(tzinfo=None) == new and padel.saved == 1 and not other.saved
    assert "Padel with Omar is now on" in said and "6 PM" in said


def test_an_all_day_event_moved_to_another_day_is_still_all_day():
    trip = Event("School trip", at(1, 0), AllDayEvent=True, Duration=1440)
    hands = ActionRunner(FakePC(), calendar(trip))
    said = hands.run(Plan(actions=[Action("calendar_change", "school trip", text=at(3, 0).isoformat())]))
    assert said.startswith("Move School trip, tomorrow, to") and "AM" not in said
    assert "AM" not in hands.answer_pending("yes")
    assert (trip.AllDayEvent, trip.Duration, trip.Start.replace(tzinfo=None)) == (True, 1440, at(3, 0))
    hands.run(Plan(actions=[Action("calendar_change", "school trip", text=at(3, 9).isoformat())]))
    hands.answer_pending("yes")
    assert (trip.AllDayEvent, trip.Duration, trip.Start.replace(tzinfo=None)) == (False, 60, at(3, 9))


def test_cancelling_an_event_waits_for_a_yes(tmp_path):
    dentist = Event("Dentist", at(1, 16))
    hands = ActionRunner(FakePC(), calendar(dentist, Event("Padel", at(1, 18))))
    brain = Brain(load_config(), ask=Model(plan(act("calendar_delete", "dentist"))), actions=hands)
    said, _ = respond(brain, "cancel my dentist appointment tomorrow")
    assert said[-1] == "Cancel Dentist tomorrow at 4 PM?" and not dentist.gone
    assert respond(brain, "yes")[0] == ["Dentist tomorrow at 4 PM is cancelled."] and dentist.gone


def test_which_event_is_asked_and_a_day_settles_it():
    a, b = Event("Padel", at(1, 18)), Event("Padel", at(2, 18))
    o = calendar(a, b)
    with pytest.raises(ActionError, match="Which one do you mean"):
        o.change_event("padel", minutes=90)
    o.change_event("padel", at(2, 0).date().isoformat(), minutes=90)
    assert b.Duration == 90 and not a.saved


def test_the_next_of_a_repeating_event_and_never_a_meeting_with_others():
    a, b = Event("Padel", at(1, 18), IsRecurring=True), Event("Padel", at(8, 18), IsRecurring=True)
    calendar(a, b).change_event("padel", subject="Tennis")
    assert a.Subject == "Tennis" and b.Subject == "Padel"
    with pytest.raises(ActionError, match="other people"):
        calendar(Event("Review", at(1, 9), MeetingStatus=1)).find_event("review")
    with pytest.raises(ActionError, match="couldn't find"):
        calendar(a).find_event("dentist")


# ---------- closing what's in front, deleting an email ----------
def test_close_this_window_means_the_one_in_front():
    for said in ("close this window", "close the window", "close this"):
        assert [a.tool for a in quick_actions(said)] == ["close_window"], said
    assert [(a.tool, a.target) for a in quick_actions("close this tab")] == [("press_keys", "ctrl+w")]
    assert [(a.tool, a.target) for a in quick_actions("close chrome")] == [("close_app", "chrome")]


def test_deleting_the_email_just_read_waits_for_a_yes():
    gone = []
    mail = lambda n: types.SimpleNamespace(EntryID=str(n), SenderName=f"Sender {n}", Subject=f"Subject {n}", Body="Hi", UnRead=True,
                                           ReceivedTime=datetime.now(), Delete=lambda: gone.append(n))
    a, b = mail(1), mail(2)
    o = calendar()
    o._find = lambda q, count, which=6: [m for m in (a, b) if (q or "").lower() in m.Subject.lower()][:count]
    brain = Brain(load_config(), ask=Model(plan(act("email_delete"))), actions=ActionRunner(FakePC(), o))
    o.read("subject 2")
    said, _ = respond(brain, "delete that email please")
    assert said[-1] == "Delete the email from Sender 2, about Subject 2?" and not gone
    assert respond(brain, "yes")[0] == ["It's in your Deleted Items."] and gone == [2]


# ---------- short commands misheard (tests/live_hearing.py) ----------
@pytest.mark.parametrize("heard,meant", [
    ("OpenToddle", "Open Toddle"), ("Claude's Chrome", "Close Chrome"), ("Clothes Chrome.", "Close Chrome."), ("Vol. 30", "Volume 30"),
    ("Unmuted", "Unmute"), ("Cancelled.", "Cancel."), ("OpenAI is a company", "OpenAI is a company"), ("Claude's answer was better", "Claude's answer was better"),
    ("Claude's Word document is wrong", "Claude's Word document is wrong"), ("Clothes shops near me", "Clothes shops near me")])
def test_short_commands_heard_wrong(heard, meant):
    assert fix_levels(heard) == meant


def test_settings_pages_by_the_names_a_model_gives_them():
    from jarvis.actions.apps import find_setting

    for said in ("Windows display settings", "display settings", "brightness settings", "my screen settings"):
        assert find_setting(said) == "ms-settings:display", said
    assert find_setting("windows update settings") == "ms-settings:windowsupdate" and find_setting("spotify settings") is None


@pytest.mark.parametrize("said,playing,pressed", [("pause", True, 1), ("pause", False, 0), ("play", False, 1), ("play", True, 0), ("pause", None, 1)])
def test_pause_never_starts_the_music(monkeypatch, said, playing, pressed):
    from jarvis import nowplaying
    from jarvis.actions.pc import WindowsPC

    monkeypatch.setattr(nowplaying, "now_playing", lambda: None if playing is None else nowplaying.Track("One Dance", playing=playing))
    pc, keys = WindowsPC.__new__(WindowsPC), []
    pc.tap = lambda key, times=1: keys.append(key)
    pc.media(said)
    assert len(keys) == pressed


def test_a_new_event_is_at_the_time_said():
    made = Event("", None, ReminderSet=False)
    o = calendar()
    o._outlook = lambda: types.SimpleNamespace(CreateItem=lambda kind: made)
    o.add_event("Padel", "2026-12-25T17:00")
    assert made.Start.replace(tzinfo=None) == datetime(2026, 12, 25, 17) and made.saved == 1


def test_switching_to_a_window_finds_the_one_meant():
    from jarvis.actions.pc import pick_window

    open_now = [(1, "Discord tips - YouTube - Google Chrome", "chrome.exe"), (2, "ronaldo the goat | a group - Discord", "Discord.exe"),
                (3, "Calculator", "ApplicationFrameHost.exe"), (4, "Drake - One Dance", "Spotify.exe"),
                (5, "Physics IA - Word", "WINWORD.EXE"), (6, "Downloads", "explorer.exe")]
    want = {"discord": 2, "Calculator": 3, "Spotify": 4, "Word": 5, "chrome": 1, "physics ia": 5, "downloads": 6, "Excel": None, "": None}
    assert {w: pick_window(w, open_now) for w in want} == want
