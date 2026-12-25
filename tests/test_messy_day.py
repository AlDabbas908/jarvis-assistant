"""What the messy talks (messy_talks.py) showed, each with the smallest thing that went wrong, and no model."""
import json
import types
from datetime import datetime, timedelta

import pytest

from jarvis import own_jobs
from jarvis.actions.diary import found_said
from jarvis.actions.music import wanted
from jarvis.actions.pc import ActionError
from jarvis.actions.runner import Action, ActionRunner, planner_prompt
from jarvis.actions.steps import FINDS, found
from jarvis.actions.yes_no import confirm_reply
from jarvis.conversation import unkept
from jarvis.messages import understand
from jarvis.notes import parse_remember
from jarvis.reminders import Reminder, Reminders, parse

NOW = datetime(2026, 12, 24, 18, 30)


def there(*items):
    r = Reminders(now=lambda: NOW)
    for x in items:
        r.add(x)
    return r


def at(**kw):
    return (NOW + timedelta(**kw)).isoformat()


# ---------- words that aren't only the one thing ----------
@pytest.mark.parametrize("said", ["remind me tomorrow at five to call the bank and text mum", "remind me to buy milk at 7 and what's the weather",
                                  "remind me to do that tomorrow at six pm", "remind me to call him at 9 pm"])
def test_a_reminder_with_more_in_it_is_for_a_model(said):
    assert parse(said, NOW) is None


@pytest.mark.parametrize("said, hour, what", [("remind me about the match tomorrow at like four ish", 16, "about the match"), ("remind me tomorrow around half three to eat", 15, "eat"),
                                              ("remind me tomorrow at about nine to call mum and dad", 9, "call mum and dad"), ("remind me at four to stretch", 16, "stretch")])
def test_about_a_time_is_that_time(said, hour, what):
    r = parse(said, NOW)
    assert r.at.hour == hour and r.what == what


def test_a_number_of_things_is_not_a_time():
    assert parse("remind me about 4 things tomorrow", NOW).what == "about 4 things"


def test_the_small_hours_are_meant_at_night_only():
    assert parse("remind me at one to sleep", datetime(2026, 12, 24, 23, 0)).at == datetime(2026, 12, 25, 1, 0)


@pytest.mark.parametrize("said", ["tell Adam I'm late and mum that I'm fine", "text Adam I'm outside and what's the weather"])
def test_a_message_with_more_in_it_is_for_a_model(said):
    assert understand(said) is None


def test_a_note_with_a_reminder_in_it_is_for_a_model():
    assert parse_remember("remember that my locker is 212 and remind me to buy a lock") is None


@pytest.mark.parametrize("said", ["play Drake but quietly", "play Drake on my phone", "play Drake if nothing's on"])
def test_how_to_play_it_is_not_its_name(said):
    assert wanted(said) is None


def test_songs_with_such_words_still_play():
    assert wanted("play Until") == "Until"


# ---------- changing what is set ----------
def test_a_timer_is_given_more_time_and_there_is_still_one():
    r = there(Reminder(at(minutes=12), "timer", "pasta"))
    assert r.change("change", "pasta", seconds=180) == "15 minutes left."
    assert [x.what for x in r.items] == ["pasta"]


def test_the_last_one_is_moved():
    r = there(Reminder(at(hours=20), "reminder", "buy milk"))
    r.add_at(at(hours=22), "do my econ")
    said = r.change("change", "last", due=at(hours=23))
    assert "do my econ" in said and sorted(x.due for x in r.items) == [at(hours=20), at(hours=23)]
    assert "the one just set" in r.about()


def test_one_of_several_goes_and_all_of_a_kind():
    r = there(Reminder(at(hours=1), "reminder", "buy milk"), Reminder(at(hours=2), "reminder", "call the bank"), Reminder(at(hours=3), "alarm"), Reminder(at(hours=4), "alarm"))
    assert "buy milk" in r.change("cancel", "milk")
    assert r.change("cancel", "alarms") == "All 2 cancelled."
    assert [x.what for x in r.items] == ["call the bank"]


def test_he_asks_which_and_changes_nothing_he_cannot():
    r = there(Reminder(at(hours=1), "timer", "eggs"), Reminder(at(hours=2), "timer", "rice"))
    for args in (("change", "timer", "", 60), ("cancel", "pizza"), ("change", "eggs", at(hours=-1)), ("change", "eggs", "soon")):
        with pytest.raises(ValueError):
            r.change(*args)
    assert len(r.items) == 2


# ---------- yes, in more ways ----------
@pytest.mark.parametrize("said", ["yep that one too", "yes and that one", "yeah the other one as well", "right, that's it, off it goes"])
def test_a_yes_to_the_next_one(said):
    assert confirm_reply(said, sending=True) == "yes"


@pytest.mark.parametrize("said", ["and that", "that one too", "no not that one too", "yes and that he should bring food", "that's it, no"])
def test_not_a_yes(said):
    assert confirm_reply(said, sending=True) != "yes"


# ---------- the calendar ----------
def test_how_long_an_event_lasts():
    e = {"subject": "Dentist", "start": NOW + timedelta(days=1), "end": NOW + timedelta(days=1, minutes=30), "location": "", "all_day": False}
    assert found_said([e], NOW, lasting=True).endswith(", for 30 minutes.")
    assert "30 minutes" not in found_said([e], NOW)


# ---------- his own small jobs as steps ----------
class Counts:
    def handle(self, text):
        return "Econ commentary is 612 words, sir." if text.lower() == "how many words is my econ commentary" else None


def brain(**kw):
    return types.SimpleNamespace(**{"word_count": Counts(), "on_schedule": False, "away_speaker": None, **kw})


def test_a_plan_can_count_words():
    hands = ActionRunner(types.SimpleNamespace(calls=[]), None)
    hands.brain = brain()
    assert hands._do(Action("own_job", "count_words", "How many words is my econ commentary?")) == ("data", "Econ commentary is 612 words, sir.")


def test_only_those_that_are_there_are_offered():
    told = own_jobs.about(brain())
    assert "count_words" in told and "school_bag" not in told
    assert "own_job" in planner_prompt("x", user="sir", name="Jarvis", own_jobs=told)
    assert "own_job" not in planner_prompt("x", user="sir", name="Jarvis")


def test_what_he_has_not_got_is_said_plainly():
    for name in ("school_bag", "launch_rockets", "count_words"):
        with pytest.raises(ActionError):
            own_jobs.do(brain(), name, "nonsense")


def test_what_needs_someone_there_waits_for_them():
    copied = types.SimpleNamespace(handle=lambda t: "Pasted.", card=None)
    with pytest.raises(ActionError):
        own_jobs.do(brain(copied=copied, away_speaker=object()), "copied", "what did I copy today")


def test_nothing_read_later_can_start_one_and_what_he_copied_stays_here():
    assert "own_job" not in FINDS  # these may be used by a second plan, which has read what others wrote
    assert "secret" not in found([(Action("own_job", "copied"), unkept("secret"))], [])


# ---------- once, later ----------
def jobs(tmp_path=None):
    from jarvis.repeats import Repeats

    clock = [NOW]
    r = Repeats(tmp_path and tmp_path / "jobs.json", now=lambda: clock[0])
    r.asked = []
    r.do = lambda what, lead: r.asked.append(what) or {}
    return r, clock


def test_a_job_is_done_once_at_its_time_and_is_gone(tmp_path):
    r, clock = jobs(tmp_path)
    assert r.act("once", "pause the music", "2026-12-24T18:40:20") == "At 6:41 PM, I'll pause the music."
    r = type(r)(tmp_path / "jobs.json", now=lambda: clock[0])  # he was started again meanwhile
    r.asked = []
    r.do = lambda what, lead: r.asked.append(what) or {}
    r.step()
    assert not r.asked
    clock[0] = datetime(2026, 12, 24, 18, 41, 1)
    r.step()
    r.step()
    assert r.asked == ["pause the music"] and not r.items


def test_one_that_was_missed_is_done_when_he_is_told_to(tmp_path):
    r, clock = jobs(tmp_path)
    said = []
    r.say = lambda text, alarm: said.append(text)
    r.act("once", "unmute the sound", "2026-12-24T18:40")
    clock[0] = datetime(2026, 12, 24, 21, 30)
    r.step()
    assert "Shall I do it now?" in said[-1] and not r.asked
    assert r.handle("yes") == "Very well, sir."
    r.step()
    r.step()
    assert r.asked == ["unmute the sound"] and not r.items


def test_it_can_be_moved_and_called_off():
    r, _ = jobs()
    r.act("once", "pause the music", "2026-12-24T18:40")
    assert r.act("change", when="2026-12-24T18:50") == "Changed, sir: pause the music, at 6:50 PM."
    r.act("stop", which="music")
    assert not r.items


def test_a_time_that_has_gone_by_is_not_set():
    from jarvis.repeats import NotUnderstood

    r, _ = jobs()
    for when in ("2026-12-24T18:00", "soon", ""):
        with pytest.raises(NotUnderstood):
            r.act("once", "pause the music", when)
    assert not r.items


def test_a_time_in_the_middle_of_a_reminder_is_not_asked_for_again():
    assert parse("remind me to email Sara tomorrow morning about the trip", NOW) is None


@pytest.mark.parametrize("first, then, due", [
    ("remind me tomorrow at 5 to call mum", "make it 6", "2026-12-25T18:00:00"), ("remind me tomorrow at 5 to call mum", "actually make it 8 am", "2026-12-25T08:00:00"),
    ("wake me at 7 tomorrow", "actually 7:30", "2026-12-25T07:30:00"), ("wake me at 7 tomorrow", "no, at 8", "2026-12-25T08:00:00"),
    ("remind me at 9 to call mum", "make it 10", "2026-12-24T22:00:00"), ("remind me tomorrow at 5 to call mum", "make it 7 tonight", None)])
def test_another_time_is_for_the_same_day(first, then, due):
    r = there()
    r.handle(first)
    r.handle(then)
    if due:
        assert [x.due for x in r.items] == [due]


def test_something_else_is_not_nothing_else():
    from jarvis.commands import classify

    assert classify("something else") is None and classify("anything else?") is None and classify("nothing else") == "end"


# ---------- what needs a yes doesn't hold up the rest ----------
def order(*actions, tied=()):
    from jarvis.actions.steps import asking_last

    return [a.tool for a in asking_last(list(actions), tied)]


def test_the_rest_is_done_before_he_asks():
    close, open_, loud = Action("close_app", "Chrome"), Action("open", "Steam"), Action("volume", "set", count=70)
    assert order(close, open_, loud) == ["volume", "close_app", "open"]
    assert order(Action("message", "mum", "I'll be late"), Action("reminder", "2026-12-25T10:00", "stretch"), Action("media", "pause")) == ["reminder", "media", "message"]


def test_the_order_stays_where_it_may_matter():
    close, again = Action("close_app", "Chrome"), Action("open", "Chrome")
    assert order(close, again) == ["close_app", "open"]
    typed = Action("type_text", text="hello")
    assert order(close, Action("open", "Word"), typed) == ["close_app", "open", "type_text"]
    loud = Action("volume", "mute")
    assert order(close, loud, tied=[(loud, close)]) == ["close_app", "volume"]
    assert order(Action("email_draft", "Sara", "hi"), Action("open", "Word")) == ["email_draft", "open"]


def test_a_plan_can_go_by_the_weather_later_in_the_week():
    from jarvis.weather import week_ahead

    days = [{"date": f"2026-12-{24 + i}", "text": "Rain", "max": 12.4, "min": 5, "rain": 10 * i} for i in range(4)]
    assert "Sunday 27: rain, 5 to 12 degrees, 30 percent chance of rain" in week_ahead({"days": days})
    assert week_ahead({"days": [{}, {"date": "x"}]}) == "" == week_ahead({})


# ---------- ChatGPT, sure that music can't be played ----------
def raw_plan(say, *acts):
    return json.dumps({"say": say, "actions": [{"tool": t, "target": g} for t, g in acts]})


@pytest.mark.parametrize("say", ["I can replay it from your local or connected music library if you authorise access, sir.", "Volume to 40 percent, sir. I can’t play Drake from Spotify.",
                                 "Starting a ten-minute timer, sir; add the Sound plugin to play some music.", "I can play it from a copy you provide."])
def test_a_plan_that_wont_play_is_asked_for_again(say):
    from jarvis.actions.runner import wont_play

    assert "play_music" in wont_play(raw_plan(say, ("volume", "set")), "play some Drake and turn it up")
    assert not wont_play(raw_plan(say, ("play_music", "Drake")), "play Drake") and not wont_play(raw_plan(say), "play it on my phone") and not wont_play(raw_plan(say), "what's due")
    assert not wont_play(raw_plan("Which playlist do you mean, sir?")) and not wont_play(raw_plan("I can't restart the PC now.")) and not wont_play("not a plan")


def test_the_second_answer_is_the_one_carried_out(tmp_path):
    from test_repeating import act, jarvis, plan, say

    brain, asked = jarvis(tmp_path, json.dumps({**json.loads(plan(act("volume", "mute"))), "say": "I can't play Drake, sir, without the Sound plugin."}), plan(act("volume", "mute"), act("play_music", "Drake")))
    say(brain, "play Drake, I mean Fairuz, and mute the sound")
    assert [c[0] for c in brain.actions.pc.calls] == ["volume", "play_music"]


@pytest.mark.parametrize("said", ["play that song again", "restart this song", "play this song from the start"])
def test_the_song_again_needs_no_model(said):
    from jarvis.actions.runner import quick_actions

    assert [(a.tool, a.target) for a in quick_actions(said)] == [("media", "previous")]


@pytest.mark.parametrize("said, tool, what", [
    ("play some Drake and set the volume to 40", "play_music", "Drake"), ("start a 10 minute timer and play some music", "media", "play"), ("put my gym stuff on", "spotify", "the gym"),
    ("play that uh that Weeknd song you know blinding something", "play_music", "Weeknd blinding"), ("open the maths IA and stick on some Fairuz quietly", "play_music", "Fairuz"),
    ("set me up, Word, Chrome, my gym playlist quiet like fifteen percent, and a fifty minute timer", "play_music", "gym playlist"),
    ("put the kettle on", "", ""), ("play Drake, no wait Fairuz", "", ""), ("play chess with me", "", ""), ("put it on", "", ""), ("play a video about beams", "", "")])
def test_the_music_in_his_own_words(said, tool, what):
    from jarvis.actions.music_words import music_in

    a = music_in(said)
    assert (a.tool, a.text if a.target == "mood" else a.target) == (tool, what) if tool else a is None


def test_the_music_is_added_to_a_plan_that_wont_have_it(tmp_path):
    from test_repeating import act, jarvis, plan, say

    brain, model = jarvis(tmp_path, plan(act("volume", "mute"), act("use_plugin", "Sound", "play Drake"), say="Add the Sound plugin to play Drake, sir."))
    say(brain, "play some Drake and mute the sound")
    assert [c[0] for c in brain.actions.pc.calls] == ["volume", "play_music"] and len(model.prompts) == 1


def test_something_chill_instead_is_music_only_while_music_is_on():
    from jarvis.actions import dj

    assert dj.asked("something chill instead", playing=lambda: True).text == "relaxing" and dj.asked("something chill instead") is None


def test_what_was_planned_stands_if_asking_again_fails(tmp_path):
    from test_repeating import act, jarvis, plan, say

    brain, _ = jarvis(tmp_path, json.dumps({**json.loads(plan(act("volume", "mute"))), "say": "I can't play Drake, sir, without the Sound plugin."}))
    ask, calls = brain.services.ask, []

    def once(*a, **k):
        calls.append(a)
        if len(calls) > 1:
            raise OSError("offline")
        return ask(*a, **k)
    brain.services.ask = once
    say(brain, "play Drake, I mean Fairuz, and mute the sound")
    assert len(calls) == 2 and [c[0] for c in brain.actions.pc.calls] == ["volume"]


@pytest.mark.parametrize("said", ["ok that's it", "okay, that's it, thanks jarvis", "sure that's the one"])
def test_being_done_is_no_yes_to_closing_something(said):
    assert confirm_reply(said, False, "Shut down the PC?") != "yes" and confirm_reply("ok and that", True) != "yes"


def test_more_orders_that_stay():
    A = Action
    assert order(A("close_app", "Chrome"), A("open_url", "youtube.com")) == ["close_app", "open_url"]
    assert order(A("close_app", "Spotify"), A("play_music", "jazz")) == ["close_app", "play_music"]
    assert order(A("media", "pause"), A("read_aloud", "this"), A("media", "play")) == ["media", "read_aloud", "media"]
    assert order(A("volume", "mute"), A("message", "mum", "hi"), A("volume", "unmute")) == ["volume", "message", "volume"]
    assert order(A("calendar_change", "padel", "Friday"), A("calendar", "friday")) == ["calendar_change", "calendar"]


@pytest.mark.parametrize("job, said", [("screen_time", "forget my screen time"), ("school_bag", "clear my school bag"), ("copied", "stop keeping what I copy"),
                                       ("heads_ups", "turn off all heads-ups"), ("background_jobs", "stop the research one")])
def test_a_plan_cant_undo_things_through_the_small_jobs(job, said):
    j = own_jobs.JOBS[job]
    assert not own_jobs._allowed(j, said)
    assert all(own_jobs._allowed(j, s.replace("...", "calculator")) for x in own_jobs.JOBS.values() for s in x.say if x is j)
    assert own_jobs._allowed(own_jobs.JOBS["record_screen"], "stop recording")


@pytest.mark.parametrize("now, said, due", [("2026-12-24T21:30", "remind me at 1 to go to bed", "2026-12-25T01:00"), ("2026-12-24T18:00", "remind me at 4 to stretch", "2026-12-25T16:00")])
def test_the_small_hours_only_late_in_the_evening(now, said, due):
    assert parse(said, datetime.fromisoformat(now)).due.startswith(due)


@pytest.mark.parametrize("was, to, hour", [(15, "11", 11), (20, "11", 23), (11, "1", 13), (20, "1", 13), (18, "6", 18), (9, "10", 10)])
def test_another_time_is_the_nearest_one(was, to, hour):
    r = Reminders(now=lambda: datetime(2026, 12, 24, 12))
    r.add(it := Reminder(f"2026-12-26T{was:02d}:00:00", "reminder", "x"))
    assert r._instead((it, it.at), f"make it {to}", datetime(2026, 12, 24, 12)).at == datetime(2026, 12, 26, hour)


def test_yep_go_is_a_yes():
    from jarvis.actions.yes_no import confirm_reply

    assert confirm_reply("yep go", True) == "yes" and confirm_reply("yes go away", True) != "yes" and confirm_reply("go", True) is None


def test_nothing_needs_you_is_said_after_looking(tmp_path):
    from types import SimpleNamespace

    from jarvis.needs import Needs

    class Toddle:
        connected, _data, looked = True, {}, 0

        def refresh_soon(self): pass

        def further(self, *a): raise AssertionError("never read")

        def due_items(self, days, wait=True):
            self.looked += 1
            raise OSError("offline")
    t = Toddle()
    n = Needs(SimpleNamespace(actions=SimpleNamespace(toddle=t, pending=None, lapsed=None)))
    n._toddle = lambda refresh=True: None
    assert "haven't been able to look at Toddle" in n.answer() and t.looked == 1


def test_closing_everything_is_asked_first(tmp_path):
    from test_repeating import act, jarvis, plan, say

    brain, _ = jarvis(tmp_path, plan(act("use_screen", text="Close every open app window on this PC, one by one.")))
    done = []
    brain.actions._use_screen = lambda goal, *a, **k: (done.append(goal), ("done", "All closed."))[1]
    assert "Close everything" in say(brain, "close everything") and not done
    assert "All closed" in say(brain, "yes") and len(done) == 1


def test_two_more_ways_of_saying_it():
    from jarvis.halfway import changed_mind

    assert changed_mind("put on some Coldplay, ah no, my gym playlist") and confirm_reply("yes to that one as well", True) == "yes"
