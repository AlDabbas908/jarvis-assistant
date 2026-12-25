"""Everyday requests answered at once, with no model call, and what they must not be mistaken for."""
import types
from datetime import datetime, timedelta

import pytest

pytest.importorskip("PIL")
from test_actions import FakePC
from test_common_tasks import Event, at, calendar
from test_files import Files_
from test_ready_made import toddle
from test_repeating import Model

from jarvis import reckon
from jarvis.actions import Action, ActionRunner, diary, everyday
from jarvis.brain import WRITES_EMAIL, Brain
from jarvis.commands import classify
from jarvis.config import load_config
from jarvis.reminders import Reminders, parse
from jarvis.toddle import understand

CFG = load_config()
NOW = datetime(2026, 12, 22, 14, 0)  # a Tuesday


def talk(*events, pc=None, ask=None):
    """A brain whose calendar holds these. A model call fails the test unless there is an `ask`."""
    outlook = calendar(*events)
    outlook._running = lambda: True
    hands = ActionRunner(pc or FakePC(), outlook, settle_seconds=0)
    return Brain(CFG, ask=ask or Model(), actions=hands)


def said(brain, text):
    reply = brain.instant(text)
    return reply and reply.text


# ---------- the calendar ----------
@pytest.mark.parametrize("text,tool,target,to,change", [
    ("cancel padel", "calendar_delete", "padel", "", ""), ("cancel my dentist appointment tomorrow", "calendar_delete", "dentist appointment", "2026-12-23", ""),
    ("call off padel on Friday", "calendar_delete", "padel", "2026-12-25", ""), ("delete padel from my calendar", "calendar_delete", "padel", "", ""),
    ("move padel to 8", "calendar_change", "padel", "", "8"), ("move padel to eight", "calendar_change", "padel", "", "8"),
    ("reschedule the dentist to Thursday at 5 pm", "calendar_change", "dentist", "", "thursday at 5 pm"),
    ("push padel back an hour", "calendar_change", "padel", "", "+60"), ("bring padel forward by half an hour", "calendar_change", "padel", "", "-30"),
    ("when is padel?", "calendar_find", "padel", "", ""), ("how long until padel", "calendar_find", "padel", "", "how long"),
    ("what's my next event", "calendar_find", "", "", ""), ("when am I free tomorrow?", "calendar_free", "2026-12-23", "", ""),
    ("am I free on Friday afternoon", "calendar_free", "2026-12-25", "", "afternoon"), ("am I free tomorrow at 6", "calendar_free", "2026-12-23", "", "18:00"),
    ("what do I have this week", "calendar", "this week", "", ""), ("what am I doing tonight", "calendar", "tonight", "", "")])
def test_what_is_asked_of_the_calendar(text, tool, target, to, change):
    a = diary.asked(text, NOW)
    assert (a.tool, a.target, a.to, a.text) == (tool, target, to, change)


def test_an_event_is_made_longer():
    a = diary.asked("make padel 90 minutes", NOW)
    assert (a.tool, a.target, a.count) == ("calendar_change", "padel", 90)


@pytest.mark.parametrize("text", [
    "cancel that", "cancel the timer", "cancel my order", "cancel my trip to Petra", "delete padel", "move it to 8", "move this to tomorrow",
    "move the window to 2", "move padel forward an hour", "make it 90 minutes", "make the text bigger", "do I have time", "am I free to use this picture",
    "cancel padel and email Omar", "what's my calendar password"])
def test_what_is_not_about_an_event(text):
    assert diary.asked(text, NOW) is None


@pytest.mark.parametrize("change,start,becomes", [
    ("8", "22 19:00", "22 20:00"), ("8", "23 09:00", "23 08:00"), ("8", "22 10:00", "22 20:00"),  # 8 this morning is over
    ("5", "23 16:00", "23 17:00"), ("2", "23 10:00", "23 14:00"), ("half past 7", "22 19:00", "22 19:30"),
    ("8 am", "23 19:00", "23 08:00"), ("thursday at 5", "23 16:00", "24 17:00"), ("tomorrow", "22 19:00", "23 19:00"),
    ("tomorrow morning at 9", "22 19:00", "23 09:00"), ("9 tomorrow morning", "22 19:00", "23 09:00"), ("+60", "22 23:30", "23 00:30"),
    ("-30", "22 19:00", "22 18:30"), ("2026-12-25T18:00", "22 19:00", "25 18:00"), ("later", "22 19:00", None)])
def test_the_time_most_likely_meant(change, start, becomes):
    start = datetime.strptime(f"2026-12-{start}", "%Y-%m-%d %H:%M")
    new = diary.new_start(change, start, NOW)
    assert (new and new.strftime("%d %H:%M")) == becomes


def test_moving_waits_for_a_yes():
    padel = Event("Padel", at(1, 19))
    b = talk(padel)
    assert said(b, "move padel to 8") == "Move Padel, tomorrow at 7 PM, to 8 PM?" and not padel.saved
    assert said(b, "yes") == "Padel is now tomorrow at 8 PM." and padel.saved == 1


def test_a_no_leaves_it_where_it_was():
    padel = Event("Padel", at(1, 19))
    b = talk(padel)
    said(b, "cancel padel")
    said(b, "no")
    said(b, "yes")
    assert not padel.gone and not padel.saved


def test_which_one_is_asked_and_then_still_a_yes():
    a, b_ = Event("Padel", at(1, 18)), Event("Padel", at(3, 20))
    b = talk(a, b_)
    assert "Which one do you mean" in said(b, "cancel padel")
    assert said(b, "the second one").startswith("Cancel Padel") and not b_.gone
    assert "is cancelled" in said(b, "yes") and b_.gone and not a.gone


def test_a_planned_move_waits_for_a_yes_too():
    padel = Event("Padel", at(1, 19))
    b = talk(padel)
    kind, question = b.actions._do(Action("calendar_change", "padel", text=at(1, 21).isoformat()))
    assert kind == "ask" and "9 PM" in question and not padel.saved


def test_no_event_of_that_name_is_left_to_a_model():
    b = talk(Event("Padel", at(1, 19)))
    assert said(b, "cancel tennis") is None and said(b, "when is the French Revolution") is None and not b.actions.awaiting()


def test_one_of_a_weekly_event_is_the_one_that_moves():
    a, later = Event("Padel", at(1, 18), IsRecurring=True), Event("Padel", at(8, 18), IsRecurring=True)
    b = talk(a, later)
    said(b, "push padel back an hour")
    said(b, "yes")
    assert a.saved == 1 and not later.saved


def test_outlook_is_not_started_to_see_what_was_meant():
    b = talk(Event("Padel", at(1, 19)))
    b.actions.outlook._running = lambda: None
    assert said(b, "cancel padel") is None


def test_a_meeting_with_others_is_not_touched():
    review = Event("Review", at(1, 9), MeetingStatus=1)
    b = talk(review)
    assert "other people invited" in said(b, "cancel the review") and not b.actions.awaiting() and not review.gone


def busy(subject, day, start, end, all_day=False):
    t = lambda h: datetime(2026, 12, day) + timedelta(hours=h)
    return {"subject": subject, "start": t(start), "end": t(end), "location": "", "all_day": all_day}


@pytest.mark.parametrize("events,lessons,day,wanted,reply", [
    ([], [], 25, "", "You're free all day on Friday."), ([], [], 22, "", "You're free the rest of today."),
    ([busy("Padel", 23, 19, 20)], [], 23, "", "You have Padel at 7 PM tomorrow. You are free until 7 PM and after 8 PM."),
    ([busy("Padel", 23, 19, 20)], [], 23, "18:00", "Yes, you're free at 6 PM tomorrow, but you have Padel at 7 PM."),
    ([busy("Padel", 23, 19, 20)], [], 23, "19:30", "No, you have Padel at 7 PM tomorrow, until 8 PM."),
    ([busy("Padel", 23, 19, 20)], [], 23, "morning", "You're free tomorrow morning."),
    ([], None, 23, "", "You're free all day tomorrow. That's without your lessons, which I haven't got to hand."),
    ([busy("Eid", 25, 0, 24, True)], [], 25, "", "You're free all day on Friday. It's marked Eid all day."),
    ([], [{"start": datetime(2026, 12, 23, 8), "end": datetime(2026, 12, 23, 14, 45)}], 23, "",
     "You have school from 8 AM to 2:45 PM tomorrow. You are free after 2:45 PM.")])
def test_when_am_i_free(events, lessons, day, wanted, reply):
    assert diary.free(events, lessons, datetime(2026, 12, day).date(), wanted, NOW) == reply


def test_the_whole_week_is_read_out():
    b = talk(Event("Padel", datetime.now() + timedelta(minutes=5)))
    assert "Padel" in said(b, "what do I have this week")


# ---------- email ----------
@pytest.mark.parametrize("text,tool,who", [
    ("any emails from Ms Dina?", "email_search", "Ms Dina"), ("did Abbas email me", "email_search", "Abbas"),
    ("read the email from Omar Dean", "email_read", "Omar Dean"), ("what did Ms Dina say in her email", "email_read", "Ms Dina"),
    ("read my latest email", "email_read", ""), ("how many unread emails do I have", "email_unread", ""),
    ("delete the email from Abbas", "email_delete", "Abbas")])
def test_what_is_asked_about_email(text, tool, who):
    [a] = everyday.asked(text)
    assert (a.tool, a.target) == (tool, who)


@pytest.mark.parametrize("text", [
    "any emails from my teacher", "any emails from the bank", "any emails about padel", "what did Omar say", "undo that", "save my essay as a pdf",
    "copy the essay to my desktop", "cut the video", "empty my inbox", "clear the bin folder", "press the button", "scroll through my playlist"])
def test_what_is_left_to_a_model(text):
    assert everyday.asked(text) is None


def test_a_title_is_not_part_of_an_address():
    from jarvis.actions.outlook import _TITLE
    assert [_TITLE.sub("", w) for w in ("Ms Dina", "Dr. Omar", "Mrs", "Misses")] == ["Dina", "Omar", "Mrs", "Misses"]


def test_outlook_opens_while_the_email_is_being_written():
    assert all(WRITES_EMAIL.search(t) for t in ("send an email to Abbas about padel", "write an email to Ms Dina", "email Omar that I'm late"))
    assert not any(WRITES_EMAIL.search(t) for t in ("any emails from Abbas", "read my email", "open Chrome"))


# ---------- the recycle bin and keys ----------
def test_emptying_the_recycle_bin_waits_for_a_yes():
    pc, emptied = FakePC(), []
    pc.recycle_bin, pc.empty_recycle_bin = lambda: (3, 5 * 2 ** 30), lambda: emptied.append(1)
    b = talk(pc=pc)
    assert said(b, "what's in the recycle bin") == "There are 3 things in it, 5.0 gigabytes." and not b.actions.awaiting()
    assert said(b, "empty the recycle bin") == "Empty the recycle bin? There are 3 things in it, 5.0 gigabytes, and they can't be brought back."
    said(b, "no")
    assert not emptied
    said(b, "empty the recycle bin")
    assert said(b, "yes") == "The recycle bin is empty." and emptied == [1]


def test_an_empty_bin_asks_nothing():
    pc = FakePC()
    pc.recycle_bin = lambda: (0, 0)
    b = talk(pc=pc)
    assert "is empty" in said(b, "empty the recycle bin") and not b.actions.awaiting()


@pytest.mark.parametrize("text,keys,reply", [("undo", "ctrl+z", "Undone."), ("new tab", "ctrl+t", "New tab."), ("copy that", "ctrl+c", "Copied."),
                                             ("press escape", "escape", "Pressed."), ("hit the space bar", "space", "Pressed.")])
def test_keys(text, keys, reply):
    [a] = everyday.asked(text)
    assert (a.tool, a.target, a.subject) == ("press_keys", keys, reply)


# ---------- lessons and tests ----------
@pytest.mark.parametrize("text,meant", [
    ("when is my physics test", ("tests", "physics")), ("do I have physics tomorrow", ("lesson", "physics tomorrow")),
    ("what time does school start tomorrow", ("first", "tomorrow")), ("what time do I finish school tomorrow", ("last", "tomorrow"))])
def test_what_is_asked_about_school(text, meant):
    kind, what = understand(text)
    assert kind == meant[0] and what.startswith(meant[1].split()[0]) and meant[1].split()[-1] in what


@pytest.mark.parametrize("text", ["when was my last physics test", "how did I do in my physics test", "what's my physics grade", "help me get ready for my physics test"])
def test_what_is_not_when_a_test_is(text):
    assert (understand(text) or ("",))[0] not in ("tests", "lesson")


def test_a_subject_with_no_test_is_said_plainly(tmp_path):
    t = toddle(tmp_path)
    t.data()
    assert t.answer("tests", "history") == "I see no History tests of yours in the next two weeks."


def test_a_test_further_off_is_found_in_what_is_saved(tmp_path):
    t = toddle(tmp_path)
    t.data()
    t.far = t.further(150, 86400, "far.json")
    t.far.tests = lambda days, wait: [{"title": "History", "subject": "History", "when": t.now() + timedelta(days=25)}] if not wait else 1 / 0
    assert t.answer("tests", "history").startswith("Your History test is on ") and "25 days from now" in t.answer("tests", "history")
    assert t.answer("tests", "history this week").startswith("I see no History tests")


# ---------- reminders ----------
@pytest.mark.parametrize("text,due,what", [
    ("remind me about school at 6", "22 18:00", "about school"), ("remind me at 6 about school", "22 18:00", "about school"),
    ("remind me on Thursday to bring my calculator", "24 09:00", "bring your calculator"), ("set a reminder for 6 pm to call mum", "22 18:00", "call mum"),
    ("remind me in the morning to print my essay", "23 09:00", "print your essay")])
def test_reminders(text, due, what):
    r = parse(text, NOW)
    assert (r.at.strftime("%d %H:%M"), r.what) == (due, what)


def test_a_timer_gets_more_time_and_a_reminder_is_snoozed():
    clock = [NOW]
    r = Reminders(now=lambda: clock[0])
    r.handle("set a timer for 5 minutes")
    r.handle("add 5 minutes to the timer")
    assert [x.at for x in r.items] == [NOW + timedelta(minutes=10)]
    assert "no timer" in Reminders(now=lambda: NOW).handle("add 5 minutes to the timer")
    r._rang = (parse("remind me to call mum at 3", NOW), NOW)
    r.items.clear()
    r.handle("snooze for 10 minutes")
    assert [(x.what, x.at) for x in r.items] == [("call mum", NOW + timedelta(minutes=10))]


# ---------- sums, dates and clocks ----------
@pytest.mark.parametrize("text,reply", [
    ("what's 15 percent of 240", "36."), ("what's 12 times 13", "156."), ("what's the square root of 81", "9."),
    ("how many days until Christmas", "3 days, sir."), ("what date is Friday", "Friday the 25th of December."), ("how long until 6 pm", "4 hours, sir."),
    ("what year is it", "It's 2026.")])
def test_worked_out_here(text, reply):
    assert reckon.answer(text, "sir", NOW) == reply


@pytest.mark.parametrize("text", ["what's 9/11", "what does 24/7 mean", "what is the 25th amendment", "what is one direction", "pick a movie", "what's 2026"])
def test_not_a_sum(text):
    assert reckon.answer(text, "sir", NOW) is None


# ---------- files ----------
def test_my_economics_ia_is_never_another_economics_file(tmp_path_factory):
    tmp_path = tmp_path_factory.mktemp("u")  # the test's own name would count as a folder's
    (tmp_path / "Documents" / "Economics").mkdir(parents=True)
    (tmp_path / "Documents" / "Economics" / "Economics notes.docx").write_text("x")
    files = Files_(tmp_path)
    files.handle("open my economics IA")
    assert not files.opened
    files.handle("open my economics notes")
    assert files.opened == ["Economics notes.docx"]
    (tmp_path / "Documents" / "Economics" / "Economics commentary draft.docx").write_text("x")
    files = Files_(tmp_path)
    files.handle("open my economics IA")
    assert files.opened == ["Economics commentary draft.docx"]


# ---------- never quits by mistake ----------
@pytest.mark.parametrize("text", ["turn on night light", "cancel shutdown", "cancel the shutdown", "turn off the night light"])
def test_a_setting_never_closes_jarvis(text):
    assert classify(text) is None


@pytest.mark.parametrize("text", ["good night", "night night", "shut down", "goodbye"])
def test_goodbyes_still_do(text):
    assert classify(text) == "quit"


def test_a_claude_waits_for_plans_only_while_plans_go_to_claude():
    b, calls, on = talk(), [], ["Claude"]
    r = types.SimpleNamespace(model="claude-fable", effort="low")
    b.services = types.SimpleNamespace(choose=lambda route: [types.SimpleNamespace(service=on[0], **vars(r))],
                                       claude=types.SimpleNamespace(keep_ready=lambda model, **k: calls.append(f"keep {model}"),
                                                                    let_go=lambda model, **k: calls.append(f"let go {model}")))
    b._ready_to_plan()
    b._ready_to_plan()
    r.model = "claude-sonnet"  # Fable's own limit is running low
    b._ready_to_plan()
    on[0] = "ChatGPT"
    b._ready_to_plan()
    assert calls == ["keep claude-fable", "let go claude-fable", "keep claude-sonnet", "let go claude-sonnet"]


@pytest.mark.parametrize("text,reply", [("what's 1,5 plus 2", None), ("what's 1,500 plus 2", "1,502."), ("what's 12,50 times 2", None), ("what's 1,234,567 plus 1", "1,234,568.")])
def test_a_decimal_comma_is_not_read_as_a_bigger_number(text, reply):
    assert reckon.answer(text, "sir", NOW) == reply


def test_the_weekend_starts_when_it_does_there():
    assert reckon.answer("how many days until the weekend", "sir", NOW) == "3 days, sir."  # Friday, in Amman
    assert reckon.answer("how many days until the weekend", "sir", NOW, weekend=5) == "4 days, sir."


def test_brain_counts_to_the_weekend_of_the_place_he_lives(monkeypatch):
    from jarvis.brain import Brain
    from jarvis.config import load_config

    brain = Brain(load_config(), ask=None, actions=None)
    seen = []
    monkeypatch.setattr(brain, "_weekend", lambda: 5)
    monkeypatch.setattr(reckon, "answer", lambda text, user, now, weekend=4: seen.append(weekend) or "Two days, sir.")
    assert brain.instant("how many days until the weekend").text == "Two days, sir." and seen == [5]


# ---------- what used to go to a model though the answer was here ----------
@pytest.mark.parametrize("text,reply", [
    ("what's 100 fahrenheit in celsius", "37.8 degrees Celsius."), ("Convert 5 miles to kilometres", "About 8.05 kilometres."), ("5000 metres in km", "5 kilometres."),
    ("how many minutes in 3 hours", "180 minutes."), ("how many centimetres are in a foot?", "About 30.5 centimetres."), ("60 minutes in hours", "1 hour."),
    ("how many grams in a kilo", "1,000 grams."), ("convert 12 inches to feet", "1 foot."), ("half of 250", "125."), ("double 45", "90."), ("add 5 and 7", "12."),
    ("how many litres in a gallon", None), ("how many kilometres in a kilogram", None), ("how many days in February", None), ("how many days in a month", None),
    ("add milk and eggs", None), ("half of my class", None), ("half 8", None), ("1 mm in km", None), ("double it", None), ("how many km in a kilometre", None)])
def test_units_and_small_sums(text, reply):
    assert reckon.answer(text) == reply


@pytest.mark.parametrize("text", ["who messaged me?", "Who texted me today?", "did anyone message me", "has anyone texted me"])
def test_who_wrote_is_looked_up_on_whatsapp(text):
    from jarvis.chats import asked

    a = asked(text)
    assert (a.tool, a.target) == ("whatsapp_read", "")


@pytest.mark.parametrize("text", ["did anyone message Omar", "who messaged Omar", "message me", "any messages from the bank"])
def test_who_wrote_to_someone_else_isnt(text):
    from jarvis.chats import asked

    assert asked(text) is None


@pytest.mark.parametrize("text,tool,target", [
    ("tell me what's on today", "calendar", "today"), ("what's the agenda tomorrow", "calendar", "tomorrow"), ("what's on the agenda for today", "calendar", "today"),
    ("turn the music down", "volume", "down"), ("turn my music up a bit", "volume", "up"), ("too loud", "volume", "down"), ("that's too loud", "volume", "down")])
def test_other_words_for_the_calendar_and_the_volume(text, tool, target):
    from jarvis.actions import quick_actions

    a, = quick_actions(text)
    assert (a.tool, a.target) == (tool, target)


def test_more_words_for_school():
    assert understand("when does my next lesson start") == ("next", "") and understand("what am I missing on Toddle") == ("overdue", "")


def test_the_weather_tonight_needs_no_model():
    from test_weather_curve import sky

    from jarvis.weather_advice import local_now

    w = sky()
    today = local_now(w).date()
    w["days"] = [{**w["days"][0], "date": str(today + timedelta(days=n))} for n in range(3)]
    brain = talk()
    brain.weather = types.SimpleNamespace(latest=lambda: w, at=lambda place: {**w, "place": place.title()})
    reply = brain.instant("What's the weather tomorrow evening?")
    assert reply.text.startswith("Tomorrow evening in Amman") and reply.details["weather"] == {"place": "", "day": str(today + timedelta(days=1))}
    assert "London" in said(brain, "what's the weather in London") and "London" in said(brain, "will it rain tomorrow evening?")
