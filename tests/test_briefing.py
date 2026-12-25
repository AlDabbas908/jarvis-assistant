"""The daily briefing: when it is given, what it says, and what it does when a part is slow or broken."""
import time
import types
from datetime import datetime, timedelta

import pytest
from test_actions import FakeOutlook, FakePC
from test_repeating import act, jarvis, plan

from jarvis import main as jmain
from jarvis.actions import ActionRunner, Plan, quick_actions
from jarvis.actions.runner import Action
from jarvis.briefing import WRAP_UP, Briefing, asked_for, important
from jarvis.commands import classify
from jarvis.hud.stage import Stage
from jarvis.reminders import Reminder, Reminders

NOW = datetime(2026, 12, 22, 7, 30)  # a Tuesday
WEATHER = {"place": "Amman", "temp": 9, "text": "Clear sky", "units": "°C", "icon": "clear", "fetched": 0,
           "days": [{"date": "2026-12-22", "text": "Clear sky", "icon": "clear", "max": 14, "min": 5, "rain": 5},
                    {"date": "2026-12-23", "text": "Rain", "icon": "rain", "max": 10, "min": 4, "rain": 80}]}


def event(subject, start, minutes=60, location="", all_day=False):
    return {"id": subject, "subject": subject, "start": start, "end": start + timedelta(minutes=minutes),
            "location": location, "all_day": all_day}


def mail(sender, subject, address="", important=False, bulk=False, hours=1):
    return {"sender": sender, "subject": subject, "address": address, "important": important, "bulk": bulk,
            "at": NOW - timedelta(hours=hours)}


class Outlook(FakeOutlook):
    def __init__(self, events=(), unread=(), delay=0.0, error=None):
        super().__init__()
        self.on, self.new, self.delay, self.error = list(events), list(unread), delay, error

    def _answer(self, value):
        time.sleep(self.delay)
        if self.error:
            raise self.error
        return value

    def events(self, start, end, launch=True):
        return self._answer([e for e in self.on if e["start"] < end and e["end"] > start])

    def unread_since(self, since, launch=True):
        return self._answer(self.new)


class NotSignedIn(Exception):
    pass


class School:
    def __init__(self, due=(), lessons=(), tests=(), error=None):
        self.due, self.day, self.exams, self.error = due, lessons, tests, error

    def _answer(self, value):
        if self.error:
            raise self.error
        return list(value)

    def due_items(self, days):
        return self._answer(self.due)

    def lessons(self, day):
        return self._answer(x for x in self.day if x["start"].date() == day)

    def tests(self, days):
        return self._answer(self.exams)


def briefing(now=NOW, weather=WEATHER, **kw):
    kw.setdefault("wait", 2)
    kw.setdefault("patience", 0.05)
    return Briefing(weather=types.SimpleNamespace(latest=lambda: weather), now=lambda: now, **kw)


@pytest.mark.parametrize("said,day", [
    ("Brief me", ""), ("Hey Jarvis, brief me on my day please", ""), ("give me my daily briefing", ""),
    ("Could you give me a quick rundown of the day?", ""), ("What's my briefing for tomorrow?", "tomorrow"),
    ("run me through my day", ""), ("what does my day look like", ""), ("How's my day looking?", ""),
    ("what does tomorrow look like?", "tomorrow"), ("what's tomorrow looking like", "tomorrow"), ("catch me up", ""),
    ("what do I need to know today", "today"), ("Good morning Jarvis, what does my day look like?", ""),
    ("morning briefing", ""), ("today's briefing", "today"), ("Good morning.", "morning"), ("Morning, Jarvis", "morning"),
    ("Show me my morning briefing.", ""), ("I need my briefing", ""), ("I'm ready for my morning briefing", ""), ("begin the briefing", ""),
    ("go ahead with the briefing", ""), ("Repeat the briefing", ""), ("briefing time", ""), ("put my briefing on the screen", ""),
    ("show me my briefing on the screen", ""), ("can you start my morning briefing for today", "today"), ("I want to hear my briefing", ""),
    ("morning brief", ""), ("give me my daily brief", ""), ("give me a brief for today", "today"), ("let's get the briefing going", ""),
    ("could I hear tomorrow's briefing please", "tomorrow"), ("another briefing", ""), ("brief me again", ""), ("Can you quickly brief me on today?", "today"),
    ("give me a summary of my day", ""), ("summarise today", "today"), ("what's the plan for tomorrow?", "tomorrow"), ("start my day", ""),
    ("update me on today", "today"), ("anything important today?", "today"), ("How does my morning look?", "")])
def test_asking_for_one(said, day):
    assert asked_for(said) == day


@pytest.mark.parametrize("said", [
    "good evening", "catch me up on the Website project", "what's on my calendar today", "what's the weather",
    "good morning Vietnam", "write a briefing on the Suez crisis", "what's a debrief", "open Spotify", "run", "brief",
    "what does this look like", "what's today", "give me", "tomorrow", "what do I need to know for the physics test", "play",
    "what is a briefing", "do I have a briefing today", "I have a briefing tomorrow", "is there a briefing today", "when is my briefing",
    "move my briefing to 8", "put a briefing on my calendar", "email my briefing to Omar", "turn off the morning briefing", "stop the briefing",
    "give me my briefing every day at 7", "I need to write a briefing", "read this briefing", "show me my brief", "read me the design brief",
    "open the briefing document", "how was my briefing", "summarise this", "summarise yesterday", "what's the plan for the party", "what's the plan",
    "I have to do a briefing", "add a briefing tomorrow", "cancel the briefing", "I'm run down", "I'm so run down today", "good briefing", "Good briefing, Jarvis", "the briefing is over",
    "I like the briefing", "the morning brief is good", "I'm going to a briefing", "would I like a briefing", "I'm over the briefing", "print the briefing", "a briefing for the board"])
def test_not_asking_for_one(said):
    assert asked_for(said) is None


def test_a_summary_of_the_day_in_the_evening_is_of_the_day_that_was():
    asked = "give me a summary of my day"
    assert briefing(NOW).wanted(asked) == "" and briefing(NOW.replace(hour=21)).wanted(asked) is None
    assert briefing(NOW.replace(hour=21)).wanted("summarise tomorrow") == "tomorrow"


def test_only_the_first_good_morning_of_the_day(tmp_path):
    clock = [NOW]
    b = Briefing(now=lambda: clock[0], path=tmp_path / "w" / "briefed")
    assert b.wanted("good morning") == "today"
    b.give("today")
    assert b.at == NOW and b.wanted("good morning") is None and b.wanted("brief me") == ""
    again = Briefing(now=lambda: clock[0], path=tmp_path / "w" / "briefed")  # after a restart
    assert again.wanted("good morning") is None
    clock[0] = NOW + timedelta(days=1)
    assert again.wanted("good morning") == "today"
    clock[0] = NOW.replace(day=24, hour=2)
    assert again.wanted("good morning") is None
    assert Briefing(now=lambda: NOW, good_morning=False).wanted("good morning") is None


def test_a_full_school_day():
    r = Reminders(now=lambda: NOW)
    r.add(Reminder(NOW.replace(hour=18, minute=0).isoformat(), "reminder", "call your mum"))
    r.add(Reminder(NOW.replace(hour=9).isoformat(), "alarm"))
    r.add(Reminder((NOW + timedelta(days=2)).isoformat(), "reminder", "pack"))
    day = NOW.replace(minute=0)
    b = briefing(
        outlook=Outlook([event("Padel", day.replace(hour=19), location="Club")],
                        [mail("Dina AbuTaleb", "RE: Economics IA draft?"), mail("Spotify", "Your mix", "no-reply@spotify.com")]),
        school=School(due=[{"title": "Lab report", "subject": "Physics", "due": day.replace(hour=23), "overdue": False},
                           {"title": "Essay", "subject": "English", "due": day + timedelta(days=1), "overdue": False},
                           *[{"title": f"Old {i}", "subject": "Maths", "due": None, "overdue": True} for i in range(12)]],
                      lessons=[{"subject": "Chemistry", "start": day.replace(hour=8), "end": day.replace(hour=9), "room": "B2", "period": "1"},
                               {"subject": "Maths", "start": day.replace(hour=13), "end": day.replace(hour=14, minute=30), "room": "", "period": "6"}],
                      tests=[{"title": "Unit 3 test", "subject": "Chemistry", "when": (day + timedelta(days=2)).date()}]),
        reminders=r)
    said, rest, card = b.give("today")
    assert said == rest and not b.problems
    assert said == (
        "Good morning, sir. It's Tuesday the 22nd. It's 9 degrees in Amman and clear sky, heading for 14 today. "
        "You have 2 lessons, starting with Chemistry at 8 AM and finishing at 2:30 PM. On your calendar: Padel at 7 PM. "
        "Due today: Physics, Lab report. Due tomorrow: English, Essay. "
        "Coming up: Chemistry, Unit 3 test on Thursday. And I'm to remind you: call your mum at 6 PM. "
        "One email worth a look: Dina AbuTaleb, about Economics IA draft.")
    assert card["title"] == "Tuesday 22 December" and card["kind"] == "briefing"
    assert "Old" not in card["text"] and "overdue" not in card["text"].lower()  # only when asked for
    assert "## School\n- Today: Physics, Lab report" in card["text"] and "- Padel at 7 PM, Club" in card["text"]


def test_an_empty_day_and_no_weather():
    said, _, _ = briefing(weather=None, outlook=Outlook()).give("today")
    assert said == "Good morning, sir. It's Tuesday the 22nd. Your calendar is clear. No new email."
    assert "Nothing else needs you" in briefing().give("today")[0]


def test_in_the_evening_it_looks_ahead():
    now = NOW.replace(hour=20, minute=0)
    b = briefing(now, outlook=Outlook([event("Call", now + timedelta(hours=1)), event("Dentist", now + timedelta(hours=20)),
                                       event("Lunch", now - timedelta(hours=7))]))
    said = b.give("")[0]
    assert "Good evening, sir. Tomorrow is Wednesday. In Amman: rain" in said
    assert "Still to come today: Call at 9 PM. On your calendar tomorrow: Dentist at 4 PM." in said and "Lunch" not in said
    assert "It's Tuesday" in b.give("today")[0]
    assert "Call" not in b.give("tomorrow")[0]  # asked for by name, so only that day


def test_it_starts_talking_while_outlook_is_slow():
    b = briefing(outlook=Outlook([event("Padel", NOW.replace(hour=19, minute=0))], delay=0.3))
    early = []
    b.say = early.append
    said, rest, _ = b.give("today", aloud=True)
    assert early[0].startswith("Good morning, sir.") and "Padel" not in early[0]
    assert "Padel" in said and " ".join([*early, rest]) == said


def test_talking_over_it_ends_the_wait():
    b = briefing(outlook=Outlook(delay=5), wait=5)
    b.say = lambda text: False
    started = time.monotonic()
    _, rest, _ = b.give("today", aloud=True)
    assert rest == ""  # nor is anything more said
    assert time.monotonic() - started < 1


@pytest.mark.usefixtures("on_a_pc")
def test_what_could_not_be_read_is_said():
    said, _, card = briefing(outlook=Outlook(error=RuntimeError("gone")), school=School(error=ValueError("offline"))).give("today")
    assert "I couldn't read your calendar and email from Outlook." in said and "some of school is missing" in said
    assert "clear" not in said.split("Amman")[1].replace("clear sky", "") and "Nothing is due" not in said
    b = briefing(outlook=Outlook(delay=1), wait=0.1)
    assert "I couldn't get your calendar and email out of Outlook in time." in b.give("today")[0]


def test_not_using_toddle_is_only_on_the_display():
    said, _, card = briefing(school=School(error=NotSignedIn("x"))).give("today")
    assert "Toddle" not in said and "due" not in said and "Toddle isn't signed in" in card["text"]


def test_parts_can_be_left_out():
    said = briefing(include=["weather"], outlook=Outlook(error=RuntimeError())).give("today")[0]
    assert said.endswith("heading for 14 today.")


def test_which_emails_matter():
    box = [mail("Shop", "Sale", "deals@shop.com", bulk=True), mail("Someone New", "Hello"), mail("Omar Hijazi", "Notes", hours=5),
           mail("Omar Hijazi", "RE: Notes", hours=6), mail("IT", "Password expires", "noreply@school.org", important=True),
           mail("Toddle", "New post", "notifications@toddleapp.com")]
    assert [m["sender"] for m in important(box, ["Omar Hijazi"])] == ["Omar Hijazi", "IT", "Someone New"]
    assert important(box[:1]) == []


def test_through_the_brain_it_needs_no_model(tmp_path):
    brain, model = jarvis(tmp_path)
    b = brain.briefing = briefing(outlook=Outlook([event("Padel", NOW.replace(hour=19, minute=0))]))
    assert brain.briefed_at is None
    reply = brain.instant("Good morning, Jarvis")
    assert "Padel at 7 PM" in reply.text and reply.card and not model.prompts and brain.briefed_at == NOW
    assert brain.history[-1][1] == reply.text
    assert "Padel" not in brain.instant("Good morning, Jarvis").text
    assert "Padel" in brain.instant("run me through my day").text  # not "run", the command
    assert b.at


def test_a_waiting_email_is_not_sent_by_a_yes_after_the_briefing(tmp_path):
    brain, _ = jarvis(tmp_path)
    brain.briefing = briefing()
    brain.actions.run(Plan(actions=[Action("email_draft", to="Omar", subject="x", text="y")]))
    brain.instant("brief me")
    brain.instant("yes")
    assert ("send",) not in brain.actions.outlook.calls


def test_the_model_can_ask_for_one_among_other_steps():
    r = ActionRunner(FakePC(), FakeOutlook(), settle_seconds=0)
    r.briefing = briefing(outlook=Outlook([event("Padel", NOW.replace(hour=19, minute=0))]))
    shown = []
    stage = Stage(types.SimpleNamespace(publish=lambda *a, **k: shown.append(k)))
    stage.attach(r)
    said = r.run(Plan("Good morning, sir.", [Action("briefing", "today"), Action("open", "spotify")]))
    assert said.count("Good morning") == 1 and "Padel at 7 PM" in said and r.pc.calls and stage.card["kind"] == "briefing"
    r.briefing = None
    assert "switched off" in r.run(Plan(actions=[Action("briefing")]))


def test_one_that_a_model_planned_begins_at_once_too(tmp_path):
    brain, model = jarvis(tmp_path, plan(act("briefing", "today"), say="Good morning, sir."))
    brain.briefing = brain.actions.briefing = briefing(outlook=Outlook([event("Padel", NOW.replace(hour=19, minute=0))], delay=0.4))
    said = []
    brain.briefing.say = said.append
    from jarvis.router import Decision

    reply = brain.answer("do the usual run through for me", Decision("pc", "test"))
    assert said[0].startswith("Good morning, sir. It's Tuesday") and "Padel" not in said[0]
    assert reply.text == " ".join([*said, reply.spoken]) and reply.text.count("Good morning") == 1 and reply.text.count("Padel") == 1
    assert reply.details["began_s"] < 0.3


def test_only_the_emails_worth_a_look(tmp_path):
    brain, model = jarvis(tmp_path)
    brain.briefing = briefing(outlook=Outlook([], [mail("Dina", "IA draft"), mail("Shop", "Sale", "deals@shop.com", bulk=True)]))
    reply = brain.instant("any important emails?")
    assert reply.text == "One email worth a look: Dina, about IA draft." and reply.card["text"] == "- Dina: IA draft" and not model.prompts
    brain.briefing = briefing(outlook=Outlook(error=RuntimeError("gone")))
    assert brain.instant("any important emails?") is None  # a model can say what is wrong


def test_the_voice_hears_the_rest_once(tmp_path):
    brain, _ = jarvis(tmp_path)
    brain.briefing = briefing(outlook=Outlook([event("Padel", NOW.replace(hour=19, minute=0))], delay=0.3))
    said = []
    speaker = types.SimpleNamespace(say=said.append, last_interrupted=False)
    jmain._brief_aloud(brain, speaker, jmain.NullBus())
    jmain.respond(brain, speaker, "brief me")
    assert len(said) >= 2 and " ".join(said).count("Padel") == 1 and " ".join(said).count("Good morning") == 1


def outlook_with(**ns):
    from jarvis.actions import outlook as ol

    o = ol.Outlook()
    o._call = lambda fn, *a, **k: fn(*a)
    o._outlook = lambda: types.SimpleNamespace(GetNamespace=lambda _: ns["mapi"])
    return o


def test_an_outlook_that_just_started_gets_time_to_fetch_new_mail(monkeypatch):
    class Mapi:
        modes = [400, 400, 700]  # as seen on the user's PC, 2026-12-22

        @property
        def ExchangeConnectionMode(self):
            return self.modes.pop(0) if len(self.modes) > 1 else self.modes[0]

    slept = []
    monkeypatch.setattr("jarvis.actions.outlook.time.sleep", slept.append)
    o = outlook_with(mapi=Mapi())
    o._catch_up()
    assert slept == [0.25, 0.25, 2]
    slept.clear()
    o._catch_up()  # connected already
    assert not slept


def test_unread_and_events_as_data():
    def mail_item(subject, at, bulk=False, kind=43):
        def prop(name):
            if not bulk:
                raise RuntimeError("no such property")
            return "<https://x>"
        return types.SimpleNamespace(EntryID=subject, Class=kind, SenderName="Dina ", SenderEmailAddress="r@x.org", Subject=subject, ReceivedTime=at,
                                     Importance=2, PropertyAccessor=types.SimpleNamespace(GetProperty=prop))

    box = [mail_item("New", NOW), mail_item("Meeting", NOW, kind=53), mail_item("List", NOW, bulk=True),
           mail_item("Old", NOW - timedelta(days=9))]
    items = types.SimpleNamespace(Count=len(box), Item=lambda i: box[i - 1], Sort=lambda *a: None, Restrict=lambda t: items)
    o = outlook_with(mapi=types.SimpleNamespace(ExchangeConnectionMode=700))
    o._folder = lambda which: types.SimpleNamespace(Items=items)
    got = o.unread_since(NOW - timedelta(days=1))
    assert [(m["subject"], m["bulk"], m["sender"]) for m in got] == [("New", False, "Dina"), ("List", True, "Dina")]
    o._events = lambda start, end: [types.SimpleNamespace(EntryID="1", Subject="", Start=NOW, End=NOW, Location=None, AllDayEvent=False)]
    assert o.events(NOW, NOW)[0] == {"id": "1", "subject": "Something untitled", "start": NOW, "end": NOW, "location": "", "all_day": False}
    o._running = lambda: None
    assert o.events(NOW, NOW, launch=False) is None


def test_odd_data_in_one_part_does_not_stop_the_rest():
    said = briefing(outlook=Outlook([event("Padel", NOW.replace(hour=19, minute=0))]), school=School(due=[{"nonsense": 1}])).give("today")[0]
    assert "Padel" in said and "some of school is missing" in said


# ---------- having it ready ----------
class Slow:
    """Outlook and Toddle that count look-ups and can be made slow or broken after the first."""
    def __init__(self, clock):
        self.clock, self.looks, self.delay, self.error, self.launched = clock, 0, 0.0, None, []
        self.on, self.new, self.due, self.read = [], [], [], None

    def _answer(self, value):
        self.looks += 1
        time.sleep(self.delay)
        if self.error:
            raise self.error
        return list(value)

    def events(self, start, end, launch=True):
        self.launched.append(launch)
        return self._answer(self.on)

    def unread_since(self, since, launch=True):
        return self._answer(self.new)

    def due_items(self, days):
        found = self._answer(self.due)
        self.read = self.clock[0]
        return found

    def lessons(self, day):
        return []

    def tests(self, days):
        return []

    def read_at(self):
        return self.read


def prepared(at=NOW, **kw):
    clock = [at]
    src = Slow(clock)
    b = Briefing(weather=types.SimpleNamespace(latest=lambda: WEATHER), outlook=src, school=src, now=lambda: clock[0],
                 **{"wait": 0.3, "patience": 0.05, **kw})
    return b, src, clock


def test_what_was_prepared_is_said_at_once_when_looking_again_is_slow():
    b, src, clock = prepared(wait=5)
    src.on = [event("Padel", NOW.replace(hour=19, minute=0))]
    src.due = [{"title": "Lab", "subject": "Physics", "due": NOW.replace(hour=23), "overdue": False}]
    assert set(b.prepare()) == {"weather", "outlook", "school"}
    clock[0] += timedelta(minutes=6)
    src.delay = 3
    early, started = [], time.monotonic()
    b.say = early.append
    said, rest, _ = b.give("today", aloud=True)
    assert time.monotonic() - started < 1 and b.began < 0.3
    assert early[0].startswith("Good morning, sir. It's Tuesday") and " ".join([*early, rest]) == said
    assert "Padel" in said and "Due today: Physics, Lab" in said and "as of" not in said


def test_a_quick_look_beats_what_was_prepared():
    b, src, clock = prepared()
    src.new = [mail("Omar", "Old news")]
    b.prepare()
    src.new = [mail("Dina", "New news")]
    said = b.give("today")[0]
    assert "New news" in said and "Old news" not in said


def test_old_news_is_only_said_with_its_time_and_never_the_next_day():
    b, src, clock = prepared()
    src.on = [event("Padel", NOW.replace(hour=19, minute=0))]
    b.prepare()
    src.error = RuntimeError("gone")
    clock[0] = NOW + timedelta(hours=2)
    said = b.give("today")[0]
    assert "Padel" in said and "I couldn't check again just now, so calendar, email and school are as of 7:30 AM." in said
    assert "I couldn't read" not in said
    for later in (timedelta(hours=8), timedelta(days=1)):
        clock[0] = NOW + later
        said = b.give("today")[0]
        assert "Padel" not in said and "as of" not in said and "I couldn't read your calendar and email" in said


def test_the_moment_counts_not_when_it_was_prepared():
    b, src, clock = prepared()
    src.on = [event("Tutor", NOW + timedelta(minutes=1), minutes=5), event("Padel", NOW.replace(hour=19, minute=0))]
    src.due = [{"title": "Lab", "subject": "Physics", "due": NOW + timedelta(minutes=5), "overdue": False}]
    b.prepare()
    clock[0] += timedelta(minutes=9)
    src.delay = 1
    said = b.give("today")[0]
    assert "Tutor" not in said and "Padel" in said and "Lab" not in said  # it was due four minutes ago


def test_it_only_looks_when_a_briefing_is_likely():
    b, src, clock = prepared()
    assert b.likely(NOW) and b.likely(NOW, away=True)
    assert not b.likely(NOW.replace(hour=13), away=True) and b.likely(NOW.replace(hour=13))
    assert not b.likely(NOW.replace(hour=2)) and not b.likely(NOW.replace(hour=16))
    b.give("today")
    looks = src.looks
    assert b.prepare() == {} and src.looks == looks  # had it already
    clock[0] += timedelta(minutes=30)
    assert set(b.prepare()) == {"outlook"} and not src.launched[-1]  # now and then, for a second one
    assert b.prepare(away=True) == {}
    clock[0] += timedelta(minutes=40)
    assert set(b.prepare()) == {"weather", "outlook", "school"}
    clock[0] = NOW.replace(hour=19)
    assert b.prepare() and not b.likely(clock[0], away=True)
    b.give()
    assert not b.likely(clock[0])


def test_it_looks_again_as_things_get_old_and_backs_off_when_they_fail():
    b, src, clock = prepared()
    b.prepare()
    assert b.prepare() == {}
    clock[0] += timedelta(minutes=6)
    assert set(b.prepare()) == {"outlook"}
    clock[0] += timedelta(minutes=10)
    src.error = RuntimeError("busy")
    assert set(b.prepare()) == {"weather", "outlook", "school"}
    clock[0] += timedelta(minutes=11)
    assert set(b.prepare()) == {"weather"}


def test_outlook_is_not_started_over_and_over():
    b, src, clock = prepared()
    for _ in range(3):
        b.prepare()
        clock[0] += timedelta(minutes=6)
    assert src.launched == [True, False, False]
    b, src, _ = prepared()
    b.prepare(launch=False)
    assert src.launched == [False]


def test_the_greeting_waits_for_nothing():
    b, src, _ = prepared(wait=2)
    b.weather = types.SimpleNamespace(latest=lambda: time.sleep(0.5) or WEATHER)
    src.delay, early = 0.4, []
    b.say = early.append
    said, rest, card = b.give("today", aloud=True)
    assert early[0] == "Good morning, sir. It's Tuesday the 22nd." and b.began < 0.2
    assert "9 degrees" in said and " ".join([*early, rest]) == said
    assert card["text"].index("## Weather") == 0  # the display keeps its order


def test_what_is_ready_is_said_before_what_is_slow():
    b = briefing(outlook=Outlook([event("Padel", NOW.replace(hour=19, minute=0))], delay=0.6), school=School(
        due=[{"title": "Lab", "subject": "Physics", "due": NOW.replace(hour=23), "overdue": False}]))
    b.say = lambda text: None
    said, _, card = b.give("today", aloud=True)
    assert said.index("Physics, Lab") < said.index("No new email") and card["text"].index("Padel") < card["text"].index("Lab")


def test_a_long_wait_is_explained_once_and_isnt_part_of_it(monkeypatch):
    monkeypatch.setattr("jarvis.briefing.STILL", 0.1)
    b = briefing(school=School())
    b.school.due_items = lambda days: time.sleep(0.6) or []
    early = []
    b.say = early.append
    said, _, _ = b.give("today", aloud=True)
    assert early.count("I'm still waiting for Toddle.") == 1 and "waiting" not in said and "Nothing is due" in said


def test_earlier_today_will_do_when_a_look_takes_long(monkeypatch):
    monkeypatch.setattr("jarvis.briefing.SETTLE", 0.2)
    b, src, clock = prepared(wait=5)
    src.on = [event("Padel", NOW.replace(hour=19, minute=0))]
    b.prepare()
    clock[0] += timedelta(hours=2)
    src.delay, started = 2, time.monotonic()
    said = b.give("today")[0]
    assert time.monotonic() - started < 1.5 and "Padel" in said and "as of 7:30 AM" in said


def test_nothing_is_looked_up_during_a_game():
    b, src, _ = prepared()
    playing, log = [True], []
    b.keep_ready(hold=lambda: playing[0], log=types.SimpleNamespace(write=lambda e, **d: log.append((e, d))), first=0, every=0.02)
    time.sleep(0.15)
    assert src.looks == 0
    playing[0] = False
    time.sleep(0.3)
    assert src.looks and log[0][0] == "briefing_prepared"


def test_being_signed_out_of_toddle_is_said_if_it_used_to_work():
    b, src, clock = prepared()
    b.prepare()
    clock[0] += timedelta(hours=1)
    src.error = NotSignedIn("out")
    assert "Toddle has signed me out" in b.give("today")[0]


def test_weather_from_hours_ago_is_left_out():
    assert "Amman" not in briefing(weather={**WEATHER, "fetched": time.time() - 9000}).give("today")[0]


# ---------- new messages ----------
def test_email_and_whatsapp_are_one_part():
    from test_messages import chat

    from jarvis.conversation import shown

    b = briefing(outlook=Outlook([], [mail("Dina AbuTaleb", "IA draft")]))
    b.whatsapp = lambda: [chat("Boys", "x", 9, group=True, who="Omar"), chat("Abbas", "Coming?", 1)]
    said, _, card = b.give("today")
    assert shown(said).endswith("One email worth a look: Dina AbuTaleb, about IA draft. On WhatsApp: Abbas: Coming?; 9 new in Boys.")
    assert "## New messages\n- Email, Dina AbuTaleb: IA draft\n- WhatsApp, **Abbas**" in card["text"] and "whatsapp" not in b._kept
    b = briefing(outlook=Outlook())
    b.whatsapp = list
    assert b.give("today")[0].endswith("No new email or WhatsApp messages.")


def test_a_briefing_goes_on_without_whatsapp():
    from jarvis.whatsapp import NotLinked

    b = briefing(outlook=Outlook())
    b.whatsapp = lambda: (_ for _ in ()).throw(NotLinked("no"))
    said, _, card = b.give("today")
    assert "WhatsApp" not in said and "No new email." in said and "WhatsApp isn't linked" in card["text"]
    b.whatsapp = lambda: (_ for _ in ()).throw(RuntimeError("x"))
    assert "I couldn't get into your WhatsApp just now." in b.give("today")[0]


def test_whatsapp_is_only_looked_at_for_a_briefing():
    looked = []
    b = briefing(outlook=Outlook())
    b.whatsapp = lambda: looked.append(1) or []
    b.prepare()
    assert not looked
    b.give("today")
    assert looked == [1]


# ---------- the night's version ----------
TONIGHT = datetime(2026, 12, 22, 22, 30)


def lesson(subject, start, minutes=60):
    return {"subject": subject, "start": start, "end": start + timedelta(minutes=minutes), "room": "", "period": "1"}


@pytest.mark.parametrize("said", [
    "Wrap up my day", "wrap my day up", "wrap up my day before I go to bed", "Jarvis, let's wrap up the day.", "wrap up for tonight", "Rap up my day.", "give me my evening wrap-up", "my nightly wrap up", "end of day summary",
    "anything I should know before bed?", "Is there anything I need to do before I sleep?", "what do I need to know before I go to bed", "am I ready for tomorrow?", "Wrap up my day, then good night."])
def test_asking_for_the_wrap_up(said):
    assert asked_for(said) == WRAP_UP and classify(said) is None


@pytest.mark.parametrize("said", ["I'm going to bed", "Right, I'm off to bed.", "I'm heading to bed now", "time for bed", "bedtime"])
def test_off_to_bed(said):
    assert asked_for(said) == "bed" and classify(said) is None


@pytest.mark.parametrize("said", ["wrap up", "wrap it up", "how do I wrap a present", "wrap up my physics IA", "wrap up the email", "I'm going to bed early tomorrow", "what time should I go to bed",
                                  "what is a bedtime story", "summary", "is my essay ready for tomorrow", "I can't sleep", "evening"])
def test_not_asking_for_the_wrap_up(said):
    assert asked_for(said) is None


@pytest.mark.parametrize("said", ["good night", "Good night, Jarvis.", "goodnight", "night night", "I'm done for today", "sleep"])
def test_good_night_still_closes_him(said):
    assert classify(said) == "quit" and asked_for(said) is None


def night(now=TONIGHT, **kw):
    r = Reminders(now=lambda: now)
    day = datetime(2026, 12, 23)
    r.add(Reminder(day.replace(hour=7).isoformat(), "alarm"))
    r.add(Reminder(day.replace(hour=18).isoformat(), "reminder", "call your mum"))
    kw.setdefault("outlook", Outlook([event("Padel", day.replace(hour=19), location="Club"), event("Call", TONIGHT.replace(hour=23, minute=0))], [mail("Dina", "Draft")]))
    kw.setdefault("school", School(
        due=[{"title": "Lab report", "subject": "Physics", "due": day.replace(hour=23), "overdue": False}, {"title": "Essay", "subject": "English", "due": day.replace(day=24, hour=9), "overdue": False},
             {"title": "Old", "subject": "Maths", "due": None, "overdue": True}, {"title": "Late", "subject": "Maths", "due": day - timedelta(days=3), "overdue": True}],
        lessons=[lesson("Chemistry", day.replace(hour=8)), lesson("Maths", day.replace(hour=13), 90)],
        tests=[{"title": "Unit 3 test", "subject": "Chemistry", "when": day.date()}, {"title": "Mock", "subject": "Maths", "when": day.date() + timedelta(days=1)}]))
    b = briefing(now, reminders=r, **kw)
    b.ias = types.SimpleNamespace(tonight=lambda: "The next step on your Physics IA: redo the uncertainties.")
    return b


def test_a_full_wrap_up():
    b = night()
    b.whatsapp = lambda: pytest.fail("not looked at for this")
    said, rest, card = b.give(WRAP_UP)
    assert said == rest and not b.problems and said == (
        "Wrapping up, sir. Tomorrow starts with Chemistry at 8 AM, and your 2 lessons finish at 2:30 PM. Still to come tonight: Call at 11 PM. "
        "On your calendar: Padel at 7 PM. Due tomorrow: Physics, Lab report. Also tomorrow: Chemistry, Unit 3 test. "
        "The next step on your Physics IA: redo the uncertainties. I'm to remind you: call your mum at 6 PM. "
        "Your alarm is set for 7 AM. Leave me running for it, or it won't sound. Say good night when you're done with me.")
    assert card["title"] == "Wednesday 23 December" and "Old" not in card["text"] and "Late" not in card["text"] and "Dina" not in card["text"]


def test_after_midnight_it_is_about_the_day_already_begun(tmp_path):
    now = datetime(2026, 12, 23, 1, 30)
    b = night(now, path=tmp_path / "briefed")
    said, _, card = b.give(WRAP_UP)
    assert "Wednesday starts with Chemistry at 8 AM" in said and "Due on Wednesday: Physics, Lab report." in said and "omorrow" not in said and "tonight" not in said
    assert card["title"] == "Wednesday 23 December"
    b.now = lambda: now.replace(hour=7)
    assert b.wanted("good morning") == "today"  # the morning's isn't used up by it


def test_a_quiet_tomorrow():
    b = briefing(TONIGHT, outlook=Outlook(), school=School())
    assert b.give(WRAP_UP)[0] == "Wrapping up, sir. You have no lessons tomorrow. Your calendar is clear. Nothing is due tomorrow. Say good night when you're done with me."
    assert "nothing waiting for you" in briefing(TONIGHT).give(WRAP_UP)[0]


@pytest.mark.usefixtures("on_a_pc")
def test_the_wrap_up_says_what_it_could_not_read():
    b = night(outlook=Outlook(error=RuntimeError("gone")), school=School(error=ValueError("offline")))
    b.ias = types.SimpleNamespace(tonight=lambda: 1 / 0)
    said = b.give(WRAP_UP)[0]
    assert "couldn't read your calendar from Outlook" in said and "some of school is missing" in said and "couldn't look at your IAs" in said
    assert "Nothing is due" not in said and "no lessons" not in said and "clear" not in said and "7 AM" in said


def test_going_to_bed_gets_one_a_night():
    clock = [TONIGHT]
    b = night()
    b.now = lambda: clock[0]
    assert b.wanted("I'm going to bed") == WRAP_UP
    b.give(WRAP_UP)
    assert b.wanted("I'm going to bed") is None and b.wanted("wrap up my day") == WRAP_UP
    clock[0] = TONIGHT + timedelta(days=1)
    assert b.wanted("I'm going to bed") == WRAP_UP
    clock[0] = clock[0].replace(hour=15)
    assert b.wanted("I'm going to bed") is None
    clock[0], b.good_morning = TONIGHT + timedelta(days=2), False
    assert b.wanted("I'm going to bed") is None and b.wanted("wrap up my day") == WRAP_UP


def test_the_wrap_up_through_the_brain_and_the_planner(tmp_path):
    brain, model = jarvis(tmp_path)
    brain.briefing = night()
    reply = brain.instant("I'm off to bed, Jarvis")
    assert reply.text.startswith("Wrapping up") and reply.details["local"] == "wrap_up" and not model.prompts and brain.briefed_at == TONIGHT
    r = ActionRunner(FakePC(), FakeOutlook(), settle_seconds=0)
    r.briefing = night()
    said = r.run(Plan("Of course, sir.", [Action("briefing", WRAP_UP)]))
    assert "Chemistry at 8 AM" in said and "Wrapping up" not in said and "Say good night" not in said
