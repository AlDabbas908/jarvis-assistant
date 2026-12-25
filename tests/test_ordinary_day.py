"""What went wrong when a whole day of ordinary requests was tried on Jarvis (tests/live_tasks.py day), one test for each."""
import json
from datetime import datetime, timedelta

import pytest
from together import everything, owner

from jarvis.actions import Action, ActionError, ActionRunner
from jarvis.actions import outlook as ol
from jarvis.actions import steps
from jarvis.actions.dj import asked
from jarvis.actions.runner import Plan, parse_plan, quick_actions
from jarvis.commands import classify
from jarvis.config import load_config
from jarvis.memory import _REMEMBER_IT
from jarvis.reminders import Reminders, parse
from jarvis.router import local_route
from jarvis.toddle import understand
from test_outlook import Coll, Mail, mailer, office  # noqa: F401 (fixtures)

NOW = datetime(2026, 12, 23, 15, 0)  # a Wednesday


@pytest.fixture
def reminders():
    r = Reminders(now=lambda: NOW)
    r.add_at("2026-12-24T15:30", "your dentist appointment")
    return r


# ---------- reminders and timers ----------
@pytest.mark.parametrize("answer, said", [
    ("to take my kit", "I'll remind you to take your kit at 5 PM."), ("Take my kit.", "I'll remind you to take your kit at 5 PM."),
    ("about the match", "I'll remind you about the match at 5 PM."), ("my kit", "I'll remind you about your kit at 5 PM.")])
def test_a_reminder_with_only_a_time_asks_what_for(reminders, answer, said):
    assert reminders.handle("Remind me at 5") == "What should I remind you about, sir?"
    assert reminders.handle(answer) == said
    assert len(reminders.items) == 2  # the one already there is left alone


@pytest.mark.parametrize("instead", ["never mind", "what's the weather", "open Spotify", "no"])
def test_something_else_isnt_taken_for_the_reminder(reminders, instead):
    reminders.handle("remind me at 5")
    assert reminders.handle(instead) is None and len(reminders.items) == 1
    assert reminders.handle("call mum") is None  # nor what is said after that


def test_an_answer_long_after_isnt_one(reminders):
    reminders.handle("remind me at 5")
    reminders.now = lambda: NOW + timedelta(minutes=5)
    assert reminders.handle("to take my kit") is None


@pytest.mark.parametrize("said, due, what", [
    ("remind me on the 28th to pay Omar", "2026-12-28T09:00:00", "pay Omar"),
    ("remind me to pay Omar on the 28th", "2026-12-28T09:00:00", "pay Omar"),
    ("remind me to pay Omar on the 28th at 6", "2026-12-28T18:00:00", "pay Omar"),
    ("remind me on the 3rd to pay Omar", "2027-01-03T09:00:00", "pay Omar"),
    ("remind me on December 30th to pay Omar", "2026-12-30T09:00:00", "pay Omar"),
    ("remind me on 5 January to pay Omar", "2027-01-05T09:00:00", "pay Omar"),
    ("remind me on the 31st of January to pay Omar", "2027-01-31T09:00:00", "pay Omar"),
    ("remind me to pay Omar at 5", "2026-12-23T17:00:00", "pay Omar"),
    ("remind me to read the 2nd chapter at 5", "2026-12-23T17:00:00", "read the 2nd chapter")])
def test_a_reminder_on_a_date(said, due, what):
    r = parse(said, NOW)
    assert (r.due, r.what) == (due, what)


@pytest.mark.parametrize("said", ["remind me about the test on the 28th", "remind me to do the essay due on the 28th", "remind me on the 45th to pay Omar"])
def test_a_date_that_may_be_something_elses_is_for_the_model(said):
    assert parse(said, NOW) is None


def test_one_timer_is_the_one_that_gets_more_time(reminders):
    assert reminders.handle("add 5 minutes") is None  # there is none
    reminders.handle("set a timer for 25 minutes")
    assert reminders.handle("add 5 minutes") == "Done. 30 minutes left."
    assert reminders.handle("give me 5 more minutes") == "Done. 35 minutes left."


def test_more_time_for_what_has_just_rung_is_a_snooze(reminders):
    reminders.handle("set a timer for 25 minutes")
    reminders.announcement(parse("remind me at 3 pm to call Omar", NOW - timedelta(minutes=1)))
    assert reminders.handle("give me 5 more minutes") == "Very well. 5 minutes more, sir."


@pytest.mark.parametrize("said", ["open my maths IA and set a timer for 45 minutes", "set a 5 minute timer for the pasta and a 20 minute timer",
                                  "set a pasta timer for 5 minutes and an oven timer for 20 minutes"])
def test_two_requests_arent_one_timers_name(said):
    assert parse(said, NOW) is None


def test_a_timer_the_model_sets_is_a_timer(reminders):
    assert reminders.add_at("", "pasta timer", "timer", 300) == "Pasta timer set for 5 minutes."
    assert reminders.add_at("", "Oven", "timer", 1200) == "Oven timer set for 20 minutes."
    assert reminders.handle("stop all the timers") == "All 2 timers cancelled."
    assert reminders.add_at("2026-12-24T07:00", "", "alarm") == "I'll wake you at 7 AM tomorrow, sir."


@pytest.mark.parametrize("change, due", [
    ("actually make it two hours", "2026-12-23T17:00:00"), ("make it 6", "2026-12-23T18:00:00"), ("no, at 7", "2026-12-23T19:00:00"), ("change it to tomorrow at 9", "2026-12-24T09:00:00")])
def test_the_one_just_set_can_be_moved(reminders, change, due):
    reminders.handle("remind me to call Omar in an hour")
    assert reminders.handle(change).startswith("I'll remind you to call Omar at")
    assert [(r.due, r.what) for r in reminders.items if "Omar" in r.what] == [(due, "call Omar")]


def test_cancel_that_is_the_one_just_talked_about(reminders):
    reminders.handle("remind me to call Omar in an hour")
    assert reminders.handle("actually make it two hours")
    assert reminders.handle("cancel that") == "Reminder cancelled." and [r.what for r in reminders.items] == ["your dentist appointment"]
    assert reminders.handle("what reminders do I have?").startswith("You have 1")
    assert reminders.handle("no cancel it") == "Reminder cancelled." and not reminders.items
    assert reminders.handle("cancel that") is None


def test_but_only_straight_away(reminders):
    reminders.handle("remind me to call Omar in an hour")
    assert reminders.handle("open Spotify") is None and reminders.handle("make it 6") is None


# ---------- music ----------
def test_no_mood_in_particular_just_plays(day):
    assert day.actions.run(Plan(actions=[Action("spotify", "mood")])) == "Playing."
    assert asked("put on something calm") == Action("spotify", "mood", text="relaxing")


def test_repeat_isnt_a_playlist():
    assert asked("put this song on repeat") is None
    assert asked("put this song on gym mix", known=lambda: ["Gym mix"]).to == "gym mix"


@pytest.mark.parametrize("said", ["play something else", "put on something different", "play another song", "change the song"])
def test_something_else_isnt_a_songs_name(said):
    assert quick_actions(said) == [Action("media", "next")]


# ---------- words taken for something else ----------
def test_that_file_isnt_thats_fine():
    assert classify("delete that file") is None and classify("send that file") is None
    assert classify("that's fine") == "end"


def test_save_this_is_about_the_document():
    assert not _REMEMBER_IT.fullmatch("save this") and _REMEMBER_IT.fullmatch("save that") and _REMEMBER_IT.fullmatch("save this for later")


def test_a_kind_of_sender_isnt_a_name():
    from jarvis.actions.everyday import asked as everyday

    assert everyday("do I have any unread emails from teachers?") is None and everyday("any emails from Ms Dina?")


# ---------- school ----------
def test_the_room_of_one_lesson():
    assert understand("What room is physics in?") == ("lesson", "physics")
    assert understand("where do I have physics tomorrow") == ("lesson", "physics tomorrow")
    assert understand("where is my physics IA") is None


def test_the_models_next_lesson_can_be_one_subjects(day):
    t = day.actions.toddle
    assert t.answer("lesson", "physics").startswith("Physics") and t.answer("next", "physics") == t.answer("lessons", "physics") == t.answer("lesson", "physics")


# ---------- the router: jobs in few words don't go by way of a chat ----------
@pytest.mark.parametrize("said", [
    "text mum I'll be late", "whatsapp Omar are we still on", "tell mum I'm on my way", "ask Abbas if he's coming to padel", "any messages?", "read my messages",
    "add dentist on Monday at 4", "print this", "rename this file to final version", "call mum", "send my physics IA to Ms Dina", "cancel everything tomorrow",
    "put this song on repeat", "save this", "make a folder called Chemistry"])
def test_a_job_goes_straight_to_the_pc(said):
    assert local_route(said, load_config()).route == "pc"


@pytest.mark.parametrize("said", [
    "tell me a joke", "ask me a question", "tell me about Omar Khayyam", "text size matters", "what does the text say", "call me Mo", "how do I tell mum I failed",
    "add two and two", "print this list in python", "tell Ultron he is wrong", "tell us a story", "send help"])
def test_and_talk_doesnt(said):
    d = local_route(said, load_config())
    assert d is None or d.route != "pc"


# ---------- files on an email ----------
def plan(*steps_):
    return parse_plan(json.dumps({"say": "", "sign_as": "", "actions": [{"tool": t, "target": x, "text": "", "to": to, "subject": "", "count": 0} for t, x, to in steps_],
                                  "tied": [], "later": {"what": "", "tools": []}}))


def test_a_file_goes_with_its_email():
    p = plan(("email_draft", "", "Dina"), ("email_attach", "my physics IA", ""), ("email_attach", "my lab report", ""), ("email_draft", "", "Omar"), ("email_attach", "the notes", ""))
    assert [(a.to, a.files) for a in p.actions] == [("Dina", "my physics IA\nmy lab report"), ("Omar", "the notes")]
    p = plan(("email_attach", "my physics IA", ""), ("email_draft", "", "Dina"), ("email_attach", "the notes", ""), ("email_draft", "", "Omar"))
    assert [(a.to, a.files) for a in p.actions] == [("Dina", "my physics IA"), ("Omar", "the notes")]
    assert plan(("email_attach", "it", "")).actions == [Action("email_attach", "it")]  # for the one already written


@pytest.fixture
def day(tmp_path, monkeypatch):
    return everything(tmp_path, monkeypatch)[0]


def test_the_file_is_named_before_the_yes(day):
    hands, mail = day.actions, day.actions.outlook
    said = hands.run(plan(("email_draft", "", "Ms Dina"), ("email_attach", "my physics IA", "")))
    assert said.endswith("Mhd - Physics IA draft.docx is attached. Shall I send it?") and hands.awaiting()
    assert [c[0] for c in mail.calls][-2:] == ["draft", "attach"]
    assert "off the email. Shall I send it?" in hands.run(Plan(actions=[Action("email_attach", "it", text="remove")]))
    assert "Econ IA V2.docx is attached" in hands.run(Plan(actions=[Action("email_attach", "my economics IA")]))


def test_nothing_is_written_without_the_file(day):
    hands, mail = day.actions, day.actions.outlook
    said = hands.run(plan(("email_draft", "", "Ms Dina"), ("email_attach", "my zebra biography", "")))
    assert "couldn't find my zebra biography" in said and not hands.awaiting()
    assert not [c for c in mail.calls if c[0] == "draft"]


def test_an_email_that_cant_take_files_says_so(day, monkeypatch):
    monkeypatch.delattr(type(day.actions.outlook), "attach")
    said = day.actions.run(plan(("email_draft", "", "Ms Dina"), ("email_attach", "my physics IA", "")))
    assert "can't attach files" in said and not day.actions.awaiting()


def test_a_file_that_wont_go_on_is_never_sent_without(day):
    def locked(paths):
        raise ActionError("It is locked.")
    day.actions.outlook.attach = locked
    said = day.actions.run(plan(("email_draft", "", "Ms Dina"), ("email_attach", "my physics IA", "")))
    assert "couldn't attach" in said and not day.actions.awaiting() and not day.actions.outlook.has_draft


class Files(Coll):
    """An email's attachments, in Outlook's own words."""
    def Add(self, path):
        from pathlib import Path
        from types import SimpleNamespace

        if "locked" in path and "jarvis-" not in path:
            raise RuntimeError("in use")
        a = SimpleNamespace(FileName=Path(path).name)
        a.Delete = lambda: self.all.remove(a)
        self.all.append(a)


def test_attachments_in_outlook_itself(office, mailer, tmp_path, monkeypatch):  # noqa: F811
    files = Files([])
    monkeypatch.setattr(Mail, "Attachments", files, raising=False)
    one, locked = tmp_path / "IA.docx", tmp_path / "locked.docx"
    one.write_text("a"), locked.write_text("b")
    with pytest.raises(ActionError):
        mailer.attach([str(one)])  # nothing written yet
    mailer.draft("Abbas Hourani", "IA", "Hi")
    mailer.attach([str(one)])
    mailer.attach([str(one), str(locked)])  # not on it twice, and one that Word has open goes as a copy
    assert [f.FileName for f in files.all] == ["IA.docx", "locked.docx"] == mailer.attached() and mailer.has_draft
    assert mailer.detach("ia") == ["IA.docx"] and mailer.attached() == ["locked.docx"]
    mailer.draft("Omar", "Else", "Hi")
    assert mailer.attached() == []


def test_how_many_words(day):
    assert owner(day, "how many words is my physics IA?").startswith("word_count: Mhd Physics IA draft is 13 words")
    assert owner(day, "how long is the film").startswith("->")


# ---------- IAs ----------
def test_what_to_work_on_asks_nothing_back(day):
    assert "Which one" not in day.ias.act("next", "")


def test_a_search_that_points_back_is_not_taken_word_for_word():
    from jarvis.actions.runner import quick_actions

    for said in ("search for flights there", "search for hotels near that one", "look up the other one on youtube"):
        assert quick_actions(said) is None
    for said in ("search for flights to Lisbon", "search for what's out there", "google is there life on mars"):
        assert quick_actions(said)[0].tool == "search_web"
