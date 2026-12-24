import json
import threading
import time
from datetime import datetime, timedelta

import pytest

from jarvis import main as jmain
from jarvis.actions import Action, Plan
from jarvis.brain import Brain
from jarvis.commands import classify
from jarvis.config import load_config
from jarvis.focus import Focus, make_focus, parse_start
from jarvis.reminders import Reminders

from test_actions import runner
from test_convlog import Ask, Speaker

CFG = load_config()
NOW = datetime(2026, 12, 22, 16, 0)  # a Tuesday


class Desk:
    """A Focus on a clock the test moves, with a game the test opens."""
    def __init__(self, tmp_path, **options):
        self.now, self.game, self.path, self.options = NOW, None, tmp_path, options
        self.open()

    def open(self):
        """Start Jarvis (again)."""
        self.reminders = Reminders(self.path / "r.json", now=lambda: self.now)
        self.focus = Focus(self.path / "study.json", self.reminders, now=lambda: self.now,
                           game=lambda: self.game, **self.options)

    def say(self, text):
        return self.focus.handle(text)

    def wait(self, minutes):
        """Let time pass a minute at a time. Returns what Jarvis says by himself."""
        said = []
        for _ in range(minutes):
            self.now += timedelta(minutes=1)
            said += [s for s in (self.reminders.announcement(r) for r in self.reminders.take_due()) if s]
            said += [s for s in [self.focus.check()] if s]
        return said


@pytest.fixture
def desk(tmp_path):
    return Desk(tmp_path)


@pytest.mark.parametrize("said,subject,minutes", [
    ("Start a 45 minute chemistry session.", "Chemistry", 45),
    ("Hey Jarvis, start a 45-minute chemistry session please", "Chemistry", 45),
    ("start a forty five minute session on physics", "Physics", 45),
    ("start an hour long econ study session", "Economics", 60),
    ("start a half hour maths revision session", "Maths", 30),
    ("start a chemistry HL session for an hour and a half", "Chemistry", 90),
    ("let's do a 30 minute focus session", "", 30),
    ("45 minute bio session", "Biology", 45),
    ("let's study chemistry for 45 minutes", "Chemistry", 45),
    ("I want to revise my computer science for 2 hours", "Computer Science", 120),
    ("focus on my extended essay for 40 minutes", "Extended Essay", 40),
    ("help me focus for 25 minutes", "", 25),
    ("start a TOK session", "TOK", None), ("start a study session", "", None), ("start studying chemistry", "Chemistry", None),
    ("start a physics session until 5:30", "Physics", 90),
    ("start a study session for chemistry for 20 minutes", "Chemistry", 20),
    ("start a chemistry IA session for an hour", "Chemistry IA", 60),
    ("start a pomodoro", "", 25), ("start a chemistry pomodoro", "Chemistry", 25),
    ("let's do some chemistry for an hour", "Chemistry", 60), ("let's do an hour of chemistry", "Chemistry", 60),
    ("I'm going to study chemistry for the next 45 minutes", "Chemistry", 45),
    ("Study session, 45 minutes, chemistry.", "Chemistry", 45),
])
def test_understands_a_start(said, subject, minutes):
    s = parse_start(said, NOW)
    assert s and (s.subject, s.length and s.length.total_seconds() / 60) == (subject, minutes)


@pytest.mark.parametrize("said", [
    "help me study chemistry", "how long should I study chemistry for", "start a new chrome session", "start a session with Omar",
    "start a 45 minute gaming session", "book a 45 minute chemistry session with Ms Dina tomorrow", "set a timer for 45 minutes",
    "start a 45 minute chemistry timer", "I need to study chemistry tomorrow", "explain photosynthesis for 5 minutes",
    "what's a focus session", "start the chemistry session recording", "study the effects of caffeine on sleep for 10 minutes",
    "add a chemistry session to my calendar at 5", "remind me to study chemistry in 45 minutes", "open spotify",
    "let's do lunch for an hour", "start a 45 minute chemistry session and open Spotify", "start a chemistry session at 6",
])
def test_leaves_other_requests_alone(said, desk):
    assert desk.say(said) is None and not desk.focus.current


def test_a_session_runs_to_time_and_is_counted(desk):
    assert desk.say("start a 45 minute chemistry session") == "45 minutes of Chemistry, starting now. You'll be done at 4:45 PM."
    assert desk.wait(44) == []
    assert desk.say("how long is left?") == "1 minute left of Chemistry, sir."
    [done] = desk.wait(1)
    assert "45 minutes of Chemistry" in done and not desk.focus.current and not desk.reminders.items
    assert desk.say("how long did I study today?") == "45 minutes of Chemistry today, sir."


def test_a_long_session_has_breaks_inside_the_time_asked_for(desk):
    said = desk.say("start a 2 hour physics session")
    assert "two 10 minute breaks" in said and "6 PM" in said
    spoken = desk.wait(120)
    assert len(spoken) == 5 and "break" in spoken[0] and "Physics" in spoken[1]
    assert not desk.focus.current
    assert "1 hour and 40 minutes" in desk.say("how much did I study today")


def test_break_lengths_can_be_chosen(desk):
    assert "break" not in desk.say("start a 2 hour physics session with no breaks")
    desk.say("end the session")
    assert "5 minute break" in desk.say("start a 1 hour physics session with 5 minute breaks")


def test_asking_for_breaks_gets_them_in_a_shorter_session_too(desk):
    assert "one 5 minute break" in desk.say("start a 45 minute chemistry session with five minute breaks")


def test_how_long_is_left_says_when_the_break_and_the_end_are(desk):
    desk.say("start a 2 hour physics session"); desk.wait(3)
    assert desk.say("how much time do I have left?") == "30 minutes to your break, sir, and you'll be done at 6 PM."
    assert desk.say("when does the session end") == desk.say("how long is left in the session")
    desk.wait(32)
    assert desk.say("how long is left") == "8 minutes left of your break, sir, and you'll be done at 6 PM."
    assert "Physics" in desk.say("back to physics") and desk.focus.phase == "work"


@pytest.mark.parametrize("said", ["How much chemistry have I done this week?", "how much chemistry did I study this week",
                                  "how much did I study this week in chemistry", "how many hours of chemistry have I done this week"])
def test_other_ways_to_ask_for_a_total(said, desk):
    history(desk)
    assert desk.say(said) == "1 hour and 15 minutes of Chemistry this week, sir."


def test_adding_time_without_naming_the_session(desk):
    desk.say("start a 30 minute maths session")
    assert "40 minutes" in desk.say("add ten minutes")
    assert "45 minutes" in desk.say("give me five more minutes")
    assert desk.say("I'm done with the session")


def test_ending_early_counts_the_time_so_far(desk):
    desk.say("start a 45 minute chemistry session"); desk.wait(20)
    assert "20 minutes" in desk.say("stop the session")
    assert not desk.reminders.items and desk.wait(60) == []
    assert desk.say("end the session") == "There's no study session running, sir."


def test_pause_does_not_count(desk):
    desk.say("start a 30 minute maths session"); desk.wait(10)
    assert "20 minutes left" in desk.say("pause the session")
    assert desk.wait(60) == []
    assert "20 minutes" in desk.say("resume the session")
    assert len(desk.wait(20)) == 1
    assert "30 minutes of Maths" in desk.say("how long did I study today")


def test_an_unplanned_break_leaves_the_work_to_finish(desk):
    assert desk.say("take a break") is None  # no session: not ours
    desk.say("start a 30 minute maths session"); desk.wait(10)
    assert "5 minutes" in desk.say("take a five minute break")
    assert len(desk.wait(5)) == 1 and len(desk.wait(20)) == 1
    assert "30 minutes" in desk.say("how long did I study today")


def test_a_break_can_be_cut_short_or_made_longer(desk):
    desk.say("start a 2 hour physics session"); desk.wait(34)
    assert desk.focus.phase == "break"
    desk.say("add 5 minutes to the break"); assert desk.wait(12) == [] and desk.focus.phase == "break"
    assert "Physics" in desk.say("skip the break") and desk.focus.phase == "work"


def test_a_new_session_replaces_the_old_and_keeps_its_time(desk):
    desk.say("start a 45 minute chemistry session"); desk.wait(15)
    said = desk.say("start a 30 minute physics session")
    assert "15 minutes of Chemistry" in said and "30 minutes of Physics" in said
    assert len(desk.reminders.items) == 1


def test_game_nudges(desk):
    desk.say("start a 2 hour chemistry session"); desk.wait(1)
    desk.game = "Rocket League"
    [first] = desk.wait(1)
    assert "Rocket League" in first and "Chemistry" in first
    assert desk.wait(4) == [] and len(desk.wait(1)) == 1   # a second one if it's still open five minutes on
    assert len(desk.wait(20)) == 1                         # three at most, then he lets it go
    desk.game = None; desk.wait(8); assert desk.focus.phase == "break"
    desk.game = "Rocket League"
    assert not any("Rocket" in s for s in desk.wait(5)) and desk.focus.phase == "break"  # games are fine on a break


def test_nudges_can_be_waved_off(desk):
    desk.say("start a 45 minute chemistry session"); desk.game = "Minecraft"; desk.wait(1)
    assert desk.say("stop nagging me")
    assert desk.wait(20) == []


def test_no_nudge_without_a_session_or_when_paused_or_switched_off(tmp_path, desk):
    desk.game = "Minecraft"
    assert desk.wait(10) == []
    desk.say("start a 45 minute chemistry session"); desk.say("pause the session")
    assert desk.wait(10) == []
    (tmp_path / "b").mkdir()
    quiet = Desk(tmp_path / "b", nudge=False)
    quiet.game = "Minecraft"; quiet.say("start a 45 minute chemistry session")
    assert quiet.wait(10) == []


def history(desk):
    for days_ago, said, minutes in [(9, "chemistry", 50), (3, "physics", 40), (2, "chemistry", 30), (1, "physics", 60), (0, "chemistry", 45)]:
        desk.now = NOW - timedelta(days=days_ago, hours=3)
        desk.say(f"start a {minutes} minute {said} session with no breaks"); desk.wait(minutes)
    desk.now = NOW


def test_totals_by_day_week_and_subject(desk):
    history(desk)  # Tuesday 22nd. The week began on Sunday 20th.
    assert desk.say("How long did I study this week?") == "2 hours and 15 minutes this week, sir: 1 hour and 15 minutes of Chemistry and 1 hour of Physics."
    assert desk.say("how much time have I spent studying chemistry this week") == "1 hour and 15 minutes of Chemistry this week, sir."
    assert desk.say("how long did I study yesterday") == "1 hour of Physics yesterday, sir."
    assert desk.say("how long did I study last week") == "1 hour and 30 minutes last week, sir: 50 minutes of Chemistry and 40 minutes of Physics."
    assert "Biology" in desk.say("how long have I studied biology this week") and "no" in desk.say("how long have I studied bio this week").lower()
    assert desk.say("how long did I study chemistry") == "1 hour and 15 minutes of Chemistry this week, sir."
    assert desk.say("how long did people study in the 1800s") is None
    assert desk.say("how long did I spend on my essay") is None  # never studied here: not ours to answer


def test_week_start_can_be_monday(tmp_path):
    desk = Desk(tmp_path, week_starts="monday")
    history(desk)
    assert "1 hour and 45 minutes" in desk.say("how long did I study this week")


def test_the_running_session_is_in_the_total(desk):
    desk.say("start a 45 minute chemistry session"); desk.wait(20)
    assert "20 minutes of Chemistry" in desk.say("how long did I study this week")
    assert "20 minutes of Chemistry" in desk.focus.about()


def test_a_few_seconds_are_still_a_sentence(desk):
    desk.say("start a 45 minute chemistry session"); desk.now += timedelta(seconds=9)
    assert desk.say("how long did I study today") == "Less than a minute of Chemistry today, sir."


def test_a_restart_carries_on(desk):
    desk.say("start a 45 minute chemistry session"); desk.wait(10)
    desk.open()
    assert "35 minutes" in desk.say("how long is left in the session")
    assert len(desk.wait(35)) == 1
    assert "45 minutes" in desk.say("how long did I study today")


def test_time_while_jarvis_was_closed_is_not_counted(desk):
    desk.say("start a 45 minute chemistry session"); desk.wait(10)
    desk.now += timedelta(hours=5)
    desk.open()
    [said] = desk.wait(1)
    assert "10 minutes" in said and not desk.focus.current
    assert "10 minutes of Chemistry" in desk.say("how long did I study today")


def test_a_damaged_file_is_set_aside_not_overwritten(tmp_path):
    (tmp_path / "study.json").write_text("{oops")
    desk = Desk(tmp_path)
    desk.say("start a 45 minute chemistry session")
    assert (tmp_path / "study.json.bad").read_text() == "{oops"
    assert json.loads((tmp_path / "study.json").read_text())["current"]


def test_reminders_and_timers_keep_to_themselves(desk):
    desk.say("start a 45 minute chemistry session")
    assert desk.reminders.handle("cancel the chemistry one") is None
    desk.reminders.handle("set a timer for ten minutes")
    assert desk.say("how long is left?") is None  # the timer's question
    assert desk.reminders.handle("how long is left?") == "10 minutes left, sir."
    assert desk.reminders.handle("cancel all timers") and desk.focus.current


@pytest.mark.parametrize("said", ["stop the session", "end the study session", "pause the session", "I'm done studying",
                                  "skip the break", "take a break", "stop studying", "finish the session"])
def test_not_taken_for_goodbye_or_stop(said, desk):
    assert classify(said) is None
    desk.say("start a 2 hour chemistry session"); desk.wait(35)
    assert desk.say(said)


def test_brain_answers_without_a_model(tmp_path):
    r = Reminders(now=lambda: NOW)
    brain = Brain(CFG, ask=None, actions=runner(), reminders=r, focus=Focus(None, r, now=lambda: NOW, game=lambda: None))
    reply = brain.instant("start a 45 minute chemistry session")
    assert "Chemistry" in reply.text and reply.model == "instant"
    assert "study session" in brain.build_prompt("how are my studies going?").lower()


def test_the_model_can_start_and_stop_one():
    r = Reminders(now=lambda: NOW)
    brain = Brain(CFG, ask=None, actions=runner(), reminders=r, focus=Focus(None, r, now=lambda: NOW, game=lambda: None))
    said = brain.actions.run(Plan(actions=[Action("study", target="start", text="chem", count=50)]))
    assert "50 minutes of Chemistry" in said and brain.focus.current
    assert brain.actions.run(Plan(actions=[Action("study", target="stop")])) and not brain.focus.current
    assert "didn't catch" in brain.actions.run(Plan(actions=[Action("study", target="juggle")]))


def test_setting_one_does_not_let_a_later_yes_send_the_email():
    r = Reminders(now=lambda: NOW)
    brain = Brain(CFG, ask=None, actions=runner(), reminders=r, focus=Focus(None, r, now=lambda: NOW, game=lambda: None))
    brain.actions.run(Plan(actions=[Action("email_draft", to="Ahmed", subject="x", text="y")]))
    brain.instant("start a 45 minute chemistry session")
    assert brain.actions.answer_pending("yes") is None


def test_on_by_default_and_can_be_switched_off(tmp_path):
    cfg = load_config()
    cfg.raw["codex"] = {"workspace": str(tmp_path)}
    cfg.raw.pop("focus", None)
    assert make_focus(cfg, Reminders()) is not None
    cfg.raw["focus"] = {"enabled": False}
    assert make_focus(cfg, Reminders()) is None


def test_spoken_aloud_on_the_real_clock():
    r, sp = Reminders(), Speaker()
    focus = Focus(None, r, game=lambda: None)
    brain = Brain(CFG, ask=Ask(), actions=None, reminders=r, focus=focus)
    threading.Thread(target=r.run, args=(jmain.announcer(brain, sp),), daemon=True).start()
    focus.start("Chemistry", timedelta(seconds=0.3))
    time.sleep(0.8)
    assert len(sp.said) == 1 and "Chemistry" in sp.said[0]
