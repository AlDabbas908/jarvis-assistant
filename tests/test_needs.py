"""What needs the user: what is on the list, in what order, and what is kept off it."""
import json
import time
import types
from datetime import datetime, timedelta

import pytest

import together
from test_phone import ask, connected, phone  # noqa: F401  (a fixture)

from jarvis.conversation import unkept

from jarvis.needs import Needs, asked_for
from jarvis.toddle import Toddle

NOW = datetime(2026, 12, 23, 16, 0)  # a Wednesday
NS = types.SimpleNamespace


def at(hour, minute=0, days=0):
    return (NOW + timedelta(days=days)).replace(hour=hour, minute=minute)


def task(title, due, course="Economics HL", state="NOT_SUBMITTED"):
    return {"id": title, "title": title, "course": course, "due": due.isoformat(), "state": state}


def toddle(folder, read=NOW - timedelta(minutes=10), overdue=(), upcoming=(), events=(), lessons=()):
    t = Toddle(folder, None, now=lambda: NOW)
    t._data = {"at": read.timestamp(), "courses": ["Chemistry HL"], "overdue": list(overdue), "upcoming": list(upcoming), "events": list(events), "lessons": list(lessons)}
    t.refreshed = 0

    def refresh():
        t.refreshed += 1
    t.refresh_soon = refresh
    return t


def needs(folder, monkeypatch, **brain):
    monkeypatch.setattr(time, "time", lambda: NOW.timestamp())
    school = brain.pop("toddle", None)
    actions = brain.pop("actions", None) or NS(pending=None, lapsed=None)
    actions.toddle = school
    return Needs(NS(actions=actions, **brain), folder / "needs.json", now=lambda: NOW)


def fresh(n):
    n._last = (-1e9, [])
    return n.items()


def test_school_comes_soonest_first_and_overdue_work_is_never_there(tmp_path, monkeypatch):
    t = toddle(tmp_path, overdue=[task("Old essay", at(12, days=-3))], upcoming=[
        task("Problem set 4", at(8, days=1), "Maths AA"), task("Economics IA draft", at(20)), task("Handed in", at(21), state="TURNED_IN_ON_TIME"),
        task("Next week's reading", at(8, days=4)), task("Gone at noon", at(12))])
    n = needs(tmp_path, monkeypatch, toddle=t)
    assert [(i["title"], i["when"], i["note"], i["hot"]) for i in n.items()] == [
        ("Economics IA draft", "due 20:00 today", "Not handed in yet", True), ("Maths, Problem set 4", "due 08:00 tomorrow", "Not handed in yet", False)]
    assert n.answer() == "Two things need you, sir. Economics IA draft is due today at 8 PM. Maths, Problem set 4 is due tomorrow at 8 AM."


def test_old_answers_say_when_they_are_from_and_are_read_again(tmp_path, monkeypatch):
    t = toddle(tmp_path, read=NOW - timedelta(hours=3), upcoming=[task("Economics IA draft", at(20))])
    n = needs(tmp_path, monkeypatch, toddle=t)
    n.hold = lambda: True
    assert n.items()[0]["note"] == "Not handed in when I looked at 13:00" and not t.refreshed
    n.hold = lambda: False
    fresh(n), fresh(n)
    assert t.refreshed == 1  # not again and again
    t._data["at"] = (NOW - timedelta(hours=13)).timestamp()
    assert fresh(n) == [] and "haven't been able to look at Toddle" in n.answer()


def test_a_test_tomorrow_and_the_ias_are_there_once(tmp_path, monkeypatch):
    t = toddle(tmp_path, upcoming=[task("Economics IA draft", at(20))],
               events=[{"start": at(8, days=1).isoformat(), "label": "Chemistry Unit 4 test", "own": True, "tag": "", "course": "Chemistry HL"}])
    plan = NS(plans={"Physics": {"steps": [{"do": "Collect the data", "done": "", "by": "2026-12-23", "start": "2026-12-20"}]},
                     "Maths": {"steps": [{"do": "Later", "done": "", "by": "2026-12-26", "start": "2026-12-20"}]}}, coming=lambda name: "", called=lambda name: f"{name.lower()} IA")
    ias = NS(kept={"done": []}, plan=plan, extras=lambda: [], next_item=lambda name: None, _due=lambda: {
        "Economics": {"title": "Economics IA draft", "when": at(0)}, "Physics": {"title": "Physics IA final", "when": at(0, days=9)}})
    got = needs(tmp_path, monkeypatch, toddle=t, ias=ias).items()
    assert [(i["title"], i["when"]) for i in got] == [("Economics IA draft", "due 20:00 today"), ("Chemistry Unit 4 test", "tomorrow 08:00"), ("This week's physics IA step", "by tonight")]


def test_people_waiting_come_from_what_was_read_with_the_event_they_are_in(tmp_path, monkeypatch):
    waiting = [{"who": "Omar", "asks": unkept("asks if 23:00 still works"), "at": at(15, 10), "app": "WhatsApp"}, {"who": "Ms Dina", "asks": "", "at": at(9, days=-1), "app": "Outlook"}]
    n = needs(tmp_path, monkeypatch, replies=NS(known=lambda: waiting))
    n.events = lambda: [{"title": "Padel with Omar", "start": at(18).isoformat(), "end": at(19).isoformat(), "all_day": False}]
    dina, omar = n.items()
    assert (omar["title"], omar["when"], omar["note"]) == ("Padel with Omar", "in 2 h", "Omar asks if 23:00 still works")
    assert (dina["title"], dina["when"], dina["note"]) == ("Ms Dina", "since Tuesday", "Waiting for a reply on Outlook")
    assert "23:00" not in n.answer()  # his words aren't for the room, the log or a model


def test_what_is_waved_away_stays_away(tmp_path, monkeypatch):
    t = toddle(tmp_path, upcoming=[task("Economics IA draft", at(20))])
    n = needs(tmp_path, monkeypatch, toddle=t)
    assert not n.skip("nonsense") and n.skip(n.items()[0]["key"]) and n.items() == []
    assert n.answer() == "Nothing needs you just now, sir."
    assert needs(tmp_path, monkeypatch, toddle=t).items() == []  # after a restart too


def test_the_phones_day(tmp_path, monkeypatch):
    lessons = [{"date": f"2026-12-{d}", "start": s, "end": "23:00", "course": c, "room": "14", "period": 1} for d, s, c in ((23, "08:00", "Physics HL"), (24, "08:15", "Chemistry HL"))]
    sky = {"temp": 13.6, "text": "Partly cloudy", "icon": "partly", "is_day": True, "fetched": NOW.timestamp(), "days": [{"max": 16.2, "min": 7, "rain": 40}]}
    n = needs(tmp_path, monkeypatch, toddle=toddle(tmp_path, lessons=lessons), weather=NS(latest=lambda: sky))
    n.events = lambda: [{"title": "Maths tutoring", "start": at(16, 45).isoformat(), "end": at(17).isoformat(), "all_day": False, "where": ""}]
    day = n.day()
    assert day["next"] == {"title": "Next", "when": "in 45 min", "text": "Maths tutoring, 16:45"}
    assert (day["weather"]["temp"], day["weather"]["text"]) == ("14°", "Partly cloudy, up to 16°, 40% chance of rain")
    sky["headline"], n.events = "Rain likely around 16:00", lambda: []
    assert n.day()["weather"]["text"] == "Rain likely around 16:00" and n.day()["next"] == {"title": "Tomorrow", "when": "08:15", "text": "Starts with Chemistry, 14"}
    assert needs(tmp_path, monkeypatch).day() == {"next": None, "needs": {"items": [], "sure": False}, "weather": None}


class Mail:
    """Outlook, with an email just written."""
    has_draft, sent = True, None

    def last_sent(self): return self.sent
    def discard_draft(self): self.has_draft = False


def test_an_email_waits_for_a_yes_and_is_still_there_when_nobody_answered(tmp_path, monkeypatch):
    from test_actions import FakePC

    from jarvis.actions import ActionRunner

    runner = ActionRunner(FakePC(), Mail())
    n = needs(tmp_path, monkeypatch, actions=runner)
    runner.last_draft, runner.drafted_at = "To: Omar <omar@example.com>\nSubject: Late\n\nTen minutes late.", NOW.timestamp()
    runner._ask("Shall I send it?", lambda: "Sent.", sending=True)
    one, = n.items()
    assert (one["title"], one["note"], one["when"], one["text"]) == ("Email to Omar", "Written and waiting for your yes", "since 16:00", "Ten minutes late.")
    monkeypatch.setattr(time, "time", lambda: NOW.timestamp() + 600)
    assert not runner.awaiting()
    one, = fresh(n)
    assert one["note"].startswith("Written, but I haven't sent it") and one["when"] == "since 16:00"
    runner.outlook.sent = object()  # it went after all
    assert fresh(n) == []


def test_an_email_he_was_told_to_leave_is_not_there(tmp_path, monkeypatch):
    from test_actions import FakePC

    from jarvis.actions import ActionRunner

    runner = ActionRunner(FakePC(), Mail())
    n = needs(tmp_path, monkeypatch, actions=runner)
    runner.last_draft, runner.drafted_at = "To: Omar\nSubject: Late\n\nHi.", NOW.timestamp()
    runner._ask("Shall I send it?", lambda: "Sent.", sending=True)
    runner.answer_pending("no")
    assert n.items() == []


def test_a_message_and_a_skills_question(tmp_path, monkeypatch):
    from jarvis.actions.runner import Pending

    p = Pending("To Omar: hi. Shall I send it?", None, NOW.timestamp() + 60, "A WhatsApp message to Omar, not sent yet, saying: See you at six", True, asked=NOW.timestamp())
    job = {"state": "asking", "asked": at(15).isoformat(), "ended": at(15, 20).isoformat(), "name": "anthropic-skills:ia-grader", "question": "Which IA?"}
    n = needs(tmp_path, monkeypatch, actions=NS(pending=p, lapsed=None, last_draft=""), skills=NS(jobs=[job, {**job, "state": "done"}]))
    skill, message = n.items()
    assert (message["title"], message["text"]) == ("WhatsApp message to Omar", "See you at six")
    assert (skill["title"], skill["note"], skill["when"]) == ("Your ia grader skill has a question", "Which IA?", "since 15:20")


@pytest.mark.parametrize("said, mine", [
    ("What needs me?", True), ("show what needs me today", True), ("Jarvis, what still needs my attention?", True), ("does anything need me right now", True), ("what's waiting for me?", True),
    ("is anything waiting for me", True), ("who needs a reply?", False), ("who's waiting on me", False), ("what do I need to pack", False), ("Omar needs me at six", False), ("what needs melting first", False)])
def test_ways_of_asking(said, mine):
    assert asked_for(said) == mine


def test_asking_puts_the_list_up_but_not_from_the_phone(tmp_path, monkeypatch):
    brain, _ = together.everything(tmp_path, monkeypatch)
    item = {"key": "k", "kind": "work", "title": "Economics IA draft", "note": "Not handed in yet", "when": "due 20:00 today", "hot": True, "due": "", "said": "Economics IA draft is due today at 8 PM"}
    brain.needs.items = lambda: [item]
    brain.away_speaker = object()
    assert brain.instant("what needs me?").text.startswith("One thing needs you, sir. Economics IA draft is due")
    assert "needs" not in brain.stage.open
    brain.away_speaker = None
    brain.instant("what needs me?")
    assert "needs" in brain.stage.open
    assert brain.instant("hide what needs me").text == "Gone." and "needs" not in brain.stage.open


def test_the_lock_screen_keeps_it_covered():
    from test_hud import CFG

    from jarvis.hud import Hud

    hud = Hud(CFG)
    hud.brain = NS(needs=NS(picture=lambda: {"items": [{"title": "Email to Omar", "when": "since 15:10", "note": "Written"}], "sure": True}))
    assert "Omar" not in json.dumps(hud.lock._panel("needs", False)) and "Omar" in json.dumps(hud.lock._panel("needs", True))


def test_the_page_can_wave_one_away():
    from test_hud import CFG, _post

    from jarvis.hud import Hud

    gone = []
    hud = Hud(CFG, port=0)
    hud.brain = NS(needs=NS(skip=lambda key: not gone.append(key)))
    hud.start(open_window=False)
    try:
        _post(hud, "/api/needs", {"skip": "work 1"})
        assert gone == ["work 1"]
    finally:
        hud.stop()


def test_only_a_connected_phone_sees_the_day(phone):  # noqa: F811
    gone = []
    phone.needs = NS(day=lambda: {"next": None}, skip=lambda key: not gone.append(key))
    key = connected(phone)
    assert ask(phone, "GET", "/api/day")[0] == 401 and ask(phone, "POST", "/api/skip", {"key": "x"})[0] == 401
    assert ask(phone, "GET", "/api/day", **{**key, "Tailscale_User_Login": "friend@example.com"})[0] == 403 and not gone
    assert json.loads(ask(phone, "GET", "/api/day", **key)[1]) == {"next": None}
    assert json.loads(ask(phone, "POST", "/api/skip", {"key": "x"}, **key)[1]) == {"ok": True} and gone == ["x"]


def test_the_day_by_the_hour_for_a_wide_page(tmp_path, monkeypatch):
    assert needs(tmp_path, monkeypatch).today() is None
    n = needs(tmp_path, monkeypatch)
    day = NOW.replace(hour=0, minute=0)
    event = lambda title, a, b, where="", whole=False: {"title": title, "start": a.isoformat(), "end": b.isoformat(), "all_day": whole, "where": where}
    h = timedelta(hours=1)
    n.events = lambda: [event("Later", NOW + 2 * h, NOW + 3 * h), event("Now on", NOW - h / 2, NOW + h / 2, "Room 9"), event("Over", NOW - 2 * h, NOW - h), event("Sports day", day, day + 24 * h, whole=True),
                        event("After", NOW + h, NOW + 2 * h)]
    n.brain.reminders = NS(coming=lambda: [NS(kind="reminder", at=NOW + h * 1.5, what="call Omar"), NS(kind="timer", at=NOW + h, what="eggs"),
                                                        NS(kind="reminder", at=NOW + 48 * h, what="another day")])
    got = n.today()
    assert [(x["title"], x["when"]) for x in got] == [("Sports day", "now"), ("Over", "past"), ("Now on", "now"), ("After", "next"), ("Call Omar", "later"), ("Later", "later")]
    assert got[0]["at"] == "" and got[2]["where"] == "Room 9" and got[2]["at"] == f"{NOW - h / 2:%H:%M}" and got[4]["to"] == ""
