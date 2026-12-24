"""Jobs that repeat (repeats.py, schedule.py): no model, no sound, and a clock that is moved by hand."""
import types
from datetime import datetime, timedelta

import pytest

from jarvis.repeats import Coming, NotUnderstood, Repeats, sends
from jarvis.schedule import following, in_words, read

WEDNESDAY = datetime(2026, 12, 23, 15, 0)


class World:
    """Repeats with the parts main fills in."""
    def __init__(self, path=None, now=WEDNESDAY):
        self.at, self.path = now, path
        self.start()

    def start(self):
        """Jarvis starts, again perhaps."""
        self.done, self.said, self.listened = [], [], 0
        self.busy = self.gone = False
        self.pending, self.reply = None, {"reply": "Two new ones.", "steps": [{"tool": "use_plugin", "result": "data"}]}
        r = self.r = Repeats(self.path, now=lambda: self.at)
        r.do, r.say = self._do, lambda text, alarm: self.said.append((text, alarm))
        r.free, r.away, r.asking = lambda: not self.busy, lambda: self.gone, lambda: self.pending
        r.listen = self._listen

    def _do(self, what, lead):
        self.done.append((what, lead))
        return self.reply

    def _listen(self):
        self.listened += 1

    def to(self, day: int, hour: int, minute: int = 0, month: int = 12):
        self.at = datetime(2027 if month < 12 else 2026, month, day, hour, minute)
        return self.r.step()


def one(text, now=WEDNESDAY):
    r = Repeats(now=lambda: now)
    said = r.handle(text)
    return said, r.items[0] if r.items else None


def test_minutes_to_and_past_the_hour():
    _, job = one("remind me every day at five to six to call mum")
    assert (job.rule.at, job.what) == (["17:55"], "call mum")
    assert one("every Sunday at ten past seven, check my Gmail")[1].rule.at == ["07:10"]


@pytest.mark.parametrize("said, words, first", [
    ("every Sunday at 6", "every Sunday at 6 PM", "2026-12-27 18:00"),
    ("every morning", "every day at 8 AM", "2026-12-24 08:00"),
    ("every weekday at 7", "every day from Sunday to Thursday at 7 AM", "2026-12-24 07:00"),
    ("every weekend at noon", "every Friday and Saturday at noon", "2026-12-25 12:00"),
    ("every other Friday at 5 PM", "every other Friday at 5 PM", "2026-12-25 17:00"),
    ("every Monday and Wednesday at 4:30 PM", "every Monday and Wednesday at 4:30 PM", "2026-12-23 16:30"),
    ("on the 1st of every month at 9 AM", "on the 1st of every month at 9 AM", "2027-01-01 09:00"),
    ("every 2 hours", "every 2 hours, between 7 AM and 11 PM", "2026-12-23 17:00"),
    ("every Friday night at 12", "every Friday at midnight", "2026-12-25 23:59"),
    ("every Friday night at 1", "every Saturday at 1 AM", "2026-12-26 01:00"),
    ("every Saturday night at half past 12", "every Sunday at 12:30 AM", "2026-12-27 00:30"),
    ("every day at 21:15", "every day at 9:15 PM", "2026-12-23 21:15"),
])
def test_when(said, words, first):
    from jarvis.reminders import tidy

    rule = read(tidy(said), WEDNESDAY)
    assert rule, said
    assert in_words(rule).lower() == words.lower()
    assert f"{following(rule, WEDNESDAY):%Y-%m-%d %H:%M}" == first


def test_the_31st_is_left_out_of_shorter_months():
    rule = read("on the 31st of every month at 09:00", WEDNESDAY)
    at, seen = WEDNESDAY, []
    for _ in range(3):
        at = following(rule, at)
        seen.append((at.month, at.day))
    assert seen[0] == (12, 31) and all(d in (28, 29, 30, 31) for _, d in seen)


@pytest.mark.parametrize("text, what, kind", [
    ("Every Sunday at 6, check my Gmail", "check my Gmail", "do"),
    ("Jarvis, from now on every weekday at 7 AM, brief me please", "brief me", "do"),
    ("Open YouTube every day at 5", "Open YouTube", "do"),
    ("Every Friday at 5 PM, message Abbas that padel is on", "message Abbas that padel is on", "do"),
    ("Remind me every day at 9 PM to take my medicine", "take your medicine", "reminder"),
    ("Every day at 9 PM remind me to take my medicine", "take your medicine", "reminder"),
    ("Wake me up every weekday at 7", "", "alarm"),
    ("Every 30 minutes, tell me to drink water", "drink water", "reminder"),
    ("Put my PC to sleep every night at midnight", "Put my PC to sleep", "do"),
])
def test_set_without_a_model(text, what, kind):
    said, job = one(text)
    assert job and (job.what, job.kind) == (what, kind), said


@pytest.mark.parametrize("text", [
    "I play padel every Sunday at 6", "do I have maths every Sunday?", "remind me tomorrow at 9 to call Omar", "play every day", "check my Gmail",
    "what tasks are due?", "stop the music", "skip this song", "put gym in my calendar every Monday at 6", "message Abbas that I train every Sunday at 6",
    "make it louder", "cancel my reminder", "what reminders do I have?"])
def test_anything_else_is_left_alone(text):
    said, job = one(text)
    assert said is None and job is None


def test_sending_is_asked_about_each_time_and_he_says_so():
    assert "ask you each time" in one("Every Friday at 5 PM, message Abbas that padel is on")[0]
    assert "ask you each time" not in one("Every Friday at 5 PM, check my email")[0]
    assert sends("email Mr Tamer the plan") and not sends("read my messages")


def test_hear_change_skip_pause_and_stop():
    w = World()
    h = w.r.handle
    h("Every Sunday at 6, check my Gmail")
    h("Every weekday at 7 AM, brief me")
    assert h("What jobs do you have?").startswith("2 of them") and w.r.card
    assert "every Sunday at 7 PM" in h("Move my Sunday job to 7").replace("Every", "every")
    assert "8 PM" in h("no, 8")
    assert "3 January" in h("skip the Gmail job this week")
    assert "Paused" in h("pause the Gmail job") and w.r.items[0].paused
    assert "Back on" in h("resume the Gmail job") and not w.r.items[0].paused
    assert h("cancel the Gmail job").startswith("I won't do that any more")
    assert [j.what for j in w.r.items] == ["brief me"]
    h("cancel all my jobs")
    assert w.r.items == [] and "No repeating jobs" in h("what jobs do I have?")


def test_which_one():
    w = World()
    w.r.handle("Every Sunday at 6, check my Gmail")
    w.r.handle("Every Monday at 6, check my Outlook")
    assert w.r.handle("cancel the check job").startswith("Which one")
    w.r.handle("the second one")
    assert [j.what for j in w.r.items] == ["check my Gmail"]


def test_skip_tomorrow_still_does_today():
    w = World()
    w.r.handle("Every day at 6 PM, check the news")
    w.r.handle("skip it tomorrow")
    for day in (23, 24, 25):
        w.to(day, 18)
    assert len(w.done) == 2 and w.at.day == 25
    assert "nothing like that" in w.r.handle("skip the news job today")  # it is done already


def test_done_at_its_time_and_again_the_next_week():
    w = World()
    w.r.handle("Every Sunday at 6, check my Gmail")
    w.to(27, 17, 59)
    assert not w.done
    w.to(27, 18)
    w.to(27, 18, 1)
    assert w.done == [("check my Gmail", "Your 6 PM job, sir.")]
    w.to(3, 18, month=1)
    assert len(w.done) == 2


def test_waits_for_a_game_however_long():
    w = World()
    w.r.handle("Every Sunday at 6, check my Gmail")
    w.busy = True
    assert w.to(27, 18) is True and not w.done  # held
    w.to(27, 21)
    w.busy = False
    w.to(27, 21, 30)
    assert w.done == [("check my Gmail", "This was for 6 PM, sir.")] and not w.said


def test_a_little_late_is_simply_done(tmp_path):
    w = World(tmp_path / "r.json")
    w.r.handle("Every Sunday at 6, check my Gmail")
    w.start()
    w.to(27, 18, 40)
    assert w.done == [("check my Gmail", "This was for 6 PM, sir.")]


def test_after_a_night_with_the_pc_off_he_asks_once(tmp_path):
    w = World(tmp_path / "r.json")
    w.r.handle("Every Sunday at 6, check my Gmail")
    w.start()
    w.to(28, 9)
    w.to(28, 9, 1)
    assert not w.done and len(w.said) == 1 and w.said[0][0].endswith("Shall I do it now?") and w.listened == 1
    assert w.r.answers("yes please") and not w.r.answers("what's for dinner")
    w.r.handle("Yes please")
    w.to(28, 9, 1)
    assert [d[0] for d in w.done] == ["check my Gmail"]
    w.to(28, 9, 5)
    assert len(w.done) == 1


def test_no_means_no_and_two_ignored_offers_are_the_last(tmp_path):
    w = World(tmp_path / "r.json")
    w.r.handle("Every Sunday at 6, check my Gmail")
    w.to(28, 9)
    assert "leave it" in w.r.handle("no")
    for day in (4, 11, 18):
        w.to(day, 9, month=1)
    assert len(w.said) == 2 and "stop asking" in w.said[1][0] and not w.done
    w.to(24, 18, month=1)  # but on time it is still done
    assert len(w.done) == 1


def test_too_old_to_offer():
    w = World()
    w.r.handle("Every day at 6 PM, check my Gmail")
    w.to(24, 9)  # nearer to tonight's than to last night's
    assert not w.said and not w.done
    w.to(24, 18)
    assert len(w.done) == 1


def test_offered_only_when_someone_is_there():
    w = World()
    w.r.handle("Every Sunday at 6, check my Gmail")
    w.gone = True
    w.to(28, 9)
    assert not w.said
    w.gone = False
    w.to(28, 10)
    assert len(w.said) == 1


def test_all_day_jobs_dont_pile_up():
    w = World()
    w.r.handle("Every 2 hours, check my Gmail")
    w.to(24, 13, 30)  # hours later: only the next one counts
    assert not w.done and not w.said
    w.gone = True
    w.to(24, 15)
    assert not w.done


def test_reminders_are_said_even_in_a_game_and_late_ones_as_late():
    w = World()
    w.r.handle("Remind me every day at 9 PM to take my medicine")
    w.busy = True
    w.to(23, 21)
    assert w.said == [("A reminder, sir: take your medicine.", False)]
    w.to(24, 23)
    assert "While I was away" in w.said[1][0]


def test_an_alarm_hours_late_wakes_nobody():
    w = World()
    w.r.handle("Wake me up every day at 7 AM")
    w.to(24, 7)
    assert w.said[0][1] is True
    w.to(25, 10)
    assert len(w.said) == 1


def test_a_question_about_sending_waits_until_they_are_back():
    w = World()
    w.r.handle("Every Friday at 5 PM, message Abbas that padel is on")
    w.gone = True
    w.pending = types.SimpleNamespace(question="Shall I send it?", expires=0.0, parked=False)
    w.to(25, 17)
    assert w.pending.expires > 0 and len(w.done) == 1
    w.to(25, 17, 10)
    assert w.pending.parked and not w.said  # a stray yes sends nothing
    w.gone = False
    w.to(25, 20)
    assert w.said[0][0].endswith("Shall I send it?") and not w.pending.parked
    w.pending = None
    w.to(25, 20, 5)
    assert len(w.said) == 1


def test_what_was_done_while_away_is_told_on_return():
    w = World()
    w.r.handle("Every Friday at 5 PM, check my Gmail")
    w.gone = True
    w.to(25, 17)
    w.gone = False
    w.to(25, 20)
    assert "While you were away" in w.said[0][0] and "Two new ones." in w.said[0][0]


def test_kept_and_a_broken_file_is_put_aside(tmp_path):
    path = tmp_path / "r.json"
    w = World(path)
    w.r.handle("Every Sunday at 6, check my Gmail")
    assert Repeats(path).items == w.r.items
    path.write_text("{", encoding="utf-8")
    assert Repeats(path).items == [] and path.with_suffix(".unreadable").exists()


def test_a_job_that_brings_him_down_isnt_done_again(tmp_path):
    w = World(tmp_path / "r.json")
    w.r.handle("Every night at 11 PM, shut down my PC")
    w.r.do = lambda what, lead: 1 / 0
    with pytest.raises(ZeroDivisionError):
        w.to(23, 23)
    w.start()
    w.to(23, 23, 1)
    assert not w.done


def test_the_action():
    w = World()
    act = w.r.act
    assert "Every Sunday at 6 PM" in act("add", "check my Gmail for anything from school", "every Sunday at 18:00")
    act("add", "remind me to stretch", "every weekday at 16:00")
    assert w.r.items[1].kind == "reminder"
    act("change", "", "every Monday at 19:00", "Gmail")
    assert in_words(w.r.items[0].rule) == "every Monday at 7 PM"
    act("change", "check my Outlook", "", "Gmail")
    assert w.r.items[0].what == "check my Outlook"
    act("stop", which="Outlook")
    assert len(w.r.items) == 1
    for bad in (("add", "check", "sometimes"), ("add", "", "every day at 18:00"), ("wave", "", "", "stretch")):
        with pytest.raises(NotUnderstood):
            act(*bad)


def test_listed_with_the_reminders(tmp_path):
    from jarvis.reminders import Reminders

    w = World()
    w.r.handle("Remind me every day at 9 PM to take my medicine")
    reminders = Reminders(now=lambda: w.at)
    reminders.others = w.r.coming
    assert isinstance(reminders.coming()[0], Coming)
    assert "every day at 9 PM" in reminders.handle("what reminders do I have?")


# ---------- in the whole of Jarvis ----------
@pytest.fixture
def jarvis(tmp_path, monkeypatch):
    from together import everything

    return everything(tmp_path, monkeypatch)[0]


@pytest.mark.parametrize("text", [
    "Every Sunday at 6, check my Gmail", "Shut down my PC every night at 11", "Every weekday at 7 AM, brief me", "Every Friday at 5 PM, message Abbas that padel is on",
    "Every morning at 8, open YouTube", "Every day at 6 PM, check for updates to yourself", "Every evening at 7, wrap up my day", "Every Monday at 4, quiz me on economics", "What jobs do you have?"])
def test_set_not_done(jarvis, text):
    from together import owner

    assert owner(jarvis, text).startswith("schedule:"), text


def test_one_for_a_model_goes_to_the_actions(jarvis):
    from together import owner

    assert owner(jarvis, "Can you check my Gmail every Sunday at 6 and tell me what's new") == f"-> {jarvis.actions_route} (a job to repeat)"
    assert "remind" not in owner(jarvis, "I play padel every Sunday at 6")


def test_undone_and_in_the_days_list(jarvis):
    jarvis.instant("What time is it?")
    jarvis.instant("Every Sunday at 6, check my Gmail")
    assert jarvis.repeats.items
    reply = jarvis.instant("Undo that")
    assert reply and jarvis.repeats.items == [], reply and reply.text


def test_doing_one_goes_through_respond_without_learning(jarvis, monkeypatch):
    from jarvis import main

    said = []
    spoken = types.SimpleNamespace(say=said.append, speaking=None, last_interrupted=False)
    monkeypatch.setattr(jarvis, "suggest", lambda *a, **k: pytest.fail("nobody said it"))
    main._last_request[0] = 5.0
    entry = main.respond(jarvis, spoken, "What time is it?", source="schedule", lead="Your 6 PM job, sir.")
    assert said[0] == "Your 6 PM job, sir." and entry["source"] == "schedule" and entry["reply"]
    assert main._last_request[0] == 5.0 and jarvis.on_schedule is False


def test_only_an_answer_is_taken_without_his_name(jarvis):
    assert not jarvis.answers_question("yes")
    jarvis.repeats._open = ("missed", [], jarvis.repeats.now())
    assert jarvis.answers_question("yes") and not jarvis.answers_question("pass the salt")


def test_switched_off(tmp_path):
    from jarvis.repeats import make_repeats

    assert make_repeats(types.SimpleNamespace(raw={"repeats": {"enabled": False}}, codex={}, path=lambda p: tmp_path)) is None


# ---------- next to everything else he does ----------
@pytest.fixture
def running(jarvis, monkeypatch):
    """The whole of Jarvis with main looking after the jobs, but for the thread that waits for their time."""
    from jarvis import main

    said = []
    monkeypatch.setattr(main, "_busy", main.threading.Lock())
    monkeypatch.setattr(main, "_last_request", [0.0])
    monkeypatch.setattr(main, "_last_phone", [0.0])
    jarvis.repeats.run = lambda: None
    speaker = types.SimpleNamespace(say=said.append, speaking=None, last_interrupted=False)
    main._run_repeats(jarvis, speaker, types.SimpleNamespace(state="idle", publish=lambda *a, **k: None), lambda text, **kw: said.append(text))
    jarvis.said = said
    return jarvis


def test_a_job_waits_while_something_he_asked_is_open(running):
    from jarvis import main

    assert running.repeats.free()
    running.instant("Take a note")
    assert running.noting() and not running.repeats.free()  # or "check my email" would be what the note says
    running.instant("Buy milk")
    assert running.repeats.free()

    running.plugins.asking_leave = lambda: True  # "Shall I let it?"
    assert not running.repeats.free()
    running.plugins.asking_leave = lambda: False

    main._last_request[0] = main.time.time()
    running.instant("Plan my physics IA")
    assert running.history.last().endswith("?") and not running.repeats.free()  # the answer is still to come
    main._last_request[0] -= 300
    assert running.repeats.free()


def test_a_plugins_question_waits_for_his_own_about_a_job_or_a_note(jarvis):
    from jarvis import main

    jarvis.plugins.watch = lambda: None
    main._tell_jobs(jarvis, main.NullBus(), lambda text, **kw: None)
    jarvis.plugins.jobs = [{"state": "running", "asked": "email Omar", "told": False, "permit": {"app": "Gmail"}}]
    assert not jarvis.plugins.hold()
    jarvis.repeats._open = ("missed", [], jarvis.repeats.now())
    assert jarvis.plugins.hold()
    jarvis.repeats._open = None
    jarvis.instant("Take a note")
    assert jarvis.plugins.hold()


def test_two_messages_to_send_are_asked_about_one_after_the_other():
    w = World()
    w.r.handle("Every Friday at 5 PM, message Abbas that padel is on")
    w.r.handle("Every Friday at 6 PM, email Omar that padel is on")
    w.r.handle("Every Friday at 6 PM, check my Gmail")
    w.gone = True
    w.pending = first = types.SimpleNamespace(question="Shall I send it?", expires=0.0, parked=False)
    w.to(25, 17)
    w.to(25, 18)
    assert [what for what, _ in w.done] == ["message Abbas that padel is on", "check my Gmail"] and w.pending is first
    w.pending = None
    w.to(25, 18, 5)
    assert w.done[-1][0] == "email Omar that padel is on"


def test_a_yes_he_needs_is_listened_for_and_missed_out_loud():
    w = World()
    w.r.handle("Shut down my PC every night at 11 PM")
    w.reply = {"reply": "Shut down the PC? Save anything you need first.", "steps": [{"tool": "power", "result": "ask"}]}
    w.to(23, 23)
    assert w.listened == 1
    w.gone = True
    w.to(24, 23)
    w.gone = False
    w.to(25, 9)
    assert "needed your answer" in w.said[-1][0]


@pytest.mark.parametrize("text, left, once", [
    ("Cancel all my alarms", 0, 0), ("Cancel my alarms", 0, 0), ("Cancel the repeating alarm", 0, 1), ("Cancel my alarm", 1, 1)])
def test_cancelling_alarms_of_both_kinds(jarvis, text, left, once):
    jarvis.instant("Wake me up every weekday at 7 AM")
    jarvis.instant("Wake me up at 6 AM tomorrow")
    said = jarvis.instant(text).text
    assert (len(jarvis.repeats.items), len(jarvis.reminders.items)) == (left, once), said


@pytest.mark.parametrize("answer, left, once", [("The repeating one", 0, 1), ("Just tomorrow's", 1, 0), ("Both", 0, 0), ("Never mind", 1, 1)])
def test_which_alarm(jarvis, answer, left, once):
    jarvis.instant("Wake me up every weekday at 7 AM")
    jarvis.instant("Wake me up at 6 AM tomorrow")
    assert "Which one" in jarvis.instant("Cancel my alarm").text
    said = jarvis.instant(answer)
    assert (len(jarvis.repeats.items), len(jarvis.reminders.items)) == (left, once), said and said.text


def test_going_off_with_an_alarm_that_repeats(jarvis):
    from jarvis import main

    said = []
    speaker = types.SimpleNamespace(say=said.append, interrupt=lambda: None)
    jarvis.instant("Wake me up every weekday at 7 AM")
    main.handle_command("quit", "Good night", jarvis, speaker)
    assert "can't sound while I'm off" in said[-1] and "jobs wait" not in said[-1]


def test_found_by_a_word_that_is_two():
    w = World()
    w.r.handle("Every day at 11 PM, shut down the PC")
    assert "won't do that any more" in w.r.handle("Stop the shutdown job")
