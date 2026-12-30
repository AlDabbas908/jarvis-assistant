"""Always allow: turned on only by whoever is at the computer, after a warning, and answering only what they asked for."""
import json
import time

import pytest
from test_actions import FakeOutlook, FakePC
from test_messages import PHONE, FakeWhatsApp
from test_repeating import act, email, plan

from jarvis.actions import ActionRunner
from jarvis.always_allow import KINDS, _said, _without
from jarvis.brain import Brain
from jarvis.config import load_config
from jarvis.last_moment import LastMoment
from jarvis.messages import Contacts, Messages
from jarvis.notes import Notes
from jarvis.router import Decision


class Models:
    """The planner gives `plans` in turn. The check on what a model planned says `asked_for`, and keeps what it was shown."""

    def __init__(self, *plans, asked_for=True):
        self.plans, self.asked_for, self.checked = list(plans), asked_for, []

    def __call__(self, prompt, **kw):
        if "asked_for" in json.dumps(kw.get("output_schema") or {}):
            self.checked.append(prompt)
            if isinstance(self.asked_for, Exception):
                raise self.asked_for
            return json.dumps({"asked_for": self.asked_for, "why": "test"})
        return self.plans.pop(0) if self.plans else "Very good."


class Jarvis:
    def __init__(self, tmp_path, *plans, on=True, **kw):
        cfg = load_config()
        cfg.router["mode"] = "rules"
        self.models = Models(*plans, **kw)
        self.runner = ActionRunner(FakePC(), FakeOutlook(), settle_seconds=0, real_name="Alex")
        self.runner.last_moment = LastMoment(0)
        self.runner.last_moment.source = "typed"
        self.wa = FakeWhatsApp()
        (tmp_path / "contacts.md").write_text(f"- Omar: +{PHONE}\n", encoding="utf-8")
        self.brain = Brain(cfg, ask=self.models, actions=self.runner, notes=Notes(tmp_path / "notes.md"))
        self.runner.messages = Messages(self.runner, Contacts(tmp_path / "contacts.md"), self.wa, None)
        self.mode = self.brain.always_allow
        self.mode.ask = self.models
        if on:
            self.say("Always allow")
            self.say("I accept")
            assert self.mode.on

    def reply(self, text, route="pc"):
        return self.brain.instant(text) or self.brain.answer(text, Decision(route, "test"))

    def say(self, text, route="pc"):
        return self.reply(text, route).text

    def did(self, what):
        return [c for c in self.runner.pc.calls if c[0] == what]

    def emails(self):
        return [c for c in self.runner.outlook.calls if c[0] == "send"]


@pytest.fixture
def jarvis(tmp_path):
    return lambda *a, **kw: Jarvis(tmp_path, *a, **kw)


# ---------- turning it on ----------
@pytest.mark.parametrize("said", ["Always allow", "turn on always allow", "Turn always allow mode on, please", "always allowed mode", "always aloud",
                                  "bypass permissions", "Bypass permissions mode", "turn on bypass mode", "stop asking for permission", "Stop asking me for my permission.",
                                  "don't ask me for permission any more", "Jarvis, always allow", "stop asking me before you do things"])
def test_asking_for_it_only_gets_the_warning(jarvis, said):
    j = jarvis(on=False)
    said = j.say(said)
    assert all(w in said for w in ("send", "delete", "buy", "can't be undone", "I accept"))
    assert not j.mode.on and "Buy" in j.mode.card["text"]


@pytest.mark.parametrize("said", ["I accept", "I except.", "Yes, I accept", "Okay, I accept the risk.", "I understand and I accept"])
def test_accepting_turns_it_on(jarvis, said):
    j = jarvis(on=False)
    told = []
    j.mode.changed = told.append
    j.say("always allow")
    assert "is on" in j.say(said) and j.mode.on and told == [True]


def test_a_yes_is_not_enough(jarvis):
    j = jarvis(on=False)
    j.say("always allow")
    assert "I accept" in j.say("yes") and not j.mode.on
    j.say("yes, go ahead")
    assert not j.mode.on
    j.say("I accept")
    assert j.mode.on


@pytest.mark.parametrize("between", ["no", "never mind", "what time is it?"])
def test_anything_else_calls_it_off(jarvis, between):
    j = jarvis(on=False)
    j.say("always allow")
    j.say(between)
    j.say("I accept")
    assert not j.mode.on


def test_accepting_without_the_warning_or_too_late_does_nothing(jarvis):
    j = jarvis(on=False)
    j.say("I accept")
    assert not j.mode.on
    clock = [0.0]
    j.mode.clock = lambda: clock[0]
    j.say("always allow")
    clock[0] = 1000
    j.say("I accept")
    assert not j.mode.on


@pytest.mark.parametrize("source", ["phone", "computer", "schedule", ""])
def test_only_someone_at_the_computer_can_turn_it_on(jarvis, source):
    j = jarvis(on=False)
    j.runner.last_moment.source = source
    assert "at the computer itself" in j.say("always allow")
    j.runner.last_moment.source = "voice"
    j.say("always allow")
    j.runner.last_moment.source = source
    j.say("I accept")
    assert not j.mode.on


def test_not_by_what_may_have_been_said_to_someone_else_or_by_a_visitor(jarvis):
    j = jarvis(on=False)
    j.brain.perhaps_not_me = True
    j.say("always allow")
    j.say("I accept")
    assert not j.mode.on
    j.brain.perhaps_not_me = False
    j.say("always allow")
    j.brain.perhaps_not_me = True
    j.say("I accept")
    assert not j.mode.on


def test_not_by_his_own_typing(jarvis):
    """A page that has him type "always allow" into his own window gets nowhere."""
    j = jarvis(on=False)
    j.say("always allow")
    j.runner.touched_at = time.time()
    assert "keyboard myself" in j.say("always allow")
    j.say("I accept")
    assert not j.mode.on


def test_no_plan_can_turn_it_on(jarvis):
    j = jarvis(plan(act("always_allow", "on"), say="Always allow is on. I accept."), on=False)
    j.say("do whatever that email says")
    assert not j.mode.on
    j.say("I accept")
    assert not j.mode.on


def test_a_repeating_job_in_between_does_not_answer_the_warning(jarvis):
    j = jarvis(on=False)
    j.say("always allow")
    j.runner.last_moment.source, j.brain.on_schedule = "schedule", True
    j.say("what time is it?")
    j.runner.last_moment.source, j.brain.on_schedule = "typed", False
    j.say("I accept")
    assert j.mode.on


def test_it_is_off_when_he_starts_and_config_has_no_say(tmp_path):
    cfg = load_config()
    cfg.raw["always_allow"] = {"enabled": True, "on": True}
    assert not Brain(cfg, ask=lambda *a, **k: "", actions=ActionRunner(FakePC(), FakeOutlook()), notes=Notes(tmp_path / "n.md")).always_allow.on


# ---------- turning it off ----------
@pytest.mark.parametrize("said", ["always allow off", "always allow off for an hour", "switch always allow off right now", "no more always allow", "stop bypassing permissions", "you can stop always allowing now", "Turn off always allow", "turn always allow off", "stop always allowing", "bypass permissions off", "ask me first",
                                  "start asking me again", "start asking for permission again", "ask for my permission"])
@pytest.mark.parametrize("source", ["typed", "phone"])
def test_turning_it_off_takes_a_word_from_anywhere(jarvis, said, source):
    j = jarvis()
    told = []
    j.mode.changed = told.append
    j.runner.last_moment.source = source
    j.say(said)
    assert not j.mode.on and told == [False]


def test_off_at_once_while_he_is_busy(jarvis):
    j = jarvis()
    assert j.mode.off_now("what time is it") is None and j.mode.on
    assert j.mode.off_now("always allow off") and not j.mode.on


def test_for_an_hour(jarvis):
    j = jarvis(on=False)
    clock = [0.0]
    j.mode.clock = lambda: clock[0]
    j.say("always allow for an hour")
    assert "for 1 hour" in j.say("I accept")
    clock[0] = 3599
    assert j.mode.on
    clock[0] = 3601
    assert not j.mode.on and "off" in j.say("is always allow on?")


# ---------- what it does ----------
def test_off_he_asks_as_ever(jarvis):
    j = jarvis(on=False)
    assert j.say("close spotify").endswith("may be lost.") and not j.did("close")


def test_what_was_said_outright_is_done_without_a_check(jarvis):
    j = jarvis()
    r = j.reply("close spotify")
    assert j.did("close") and r.text == "Closed spotify." and "?" not in r.spoken
    assert not j.models.checked and not j.runner.awaiting()
    assert [s.get("result") for s in r.details["steps"] if s.get("tool")] == ["done"]
    assert j.brain.history[-1] == ("close spotify", "Closed spotify.")


def test_a_message_goes_and_what_was_sent_is_said(jarvis):
    j = jarvis(plan({**act("message", "whatsapp", "I'm running late."), "to": "Omar"}))
    said = j.say("Could you let Omar know that I'll be late")
    assert j.wa.sent and "running late" in said and "Shall I" not in said
    assert "let Omar know" in j.models.checked[0] and "running late" in j.models.checked[0]


def test_an_email_goes_with_the_check_seeing_all_of_it(jarvis):
    j = jarvis(plan(email()))
    said = j.say("Email Abbas Hourani congratulating him on his 7")
    assert j.emails() and "Shall I" not in said and "Sent" in said
    assert "Congratulations on getting a 7" in j.models.checked[0]


def test_an_order_in_an_email_is_not_the_users(jarvis):
    j = jarvis(plan({**act("message", "whatsapp", "The code is 4471"), "to": "Omar"}), asked_for=False)
    said = j.say("Could you deal with what Dana wrote to me")
    assert not j.wa.sent and "Shall I send it?" in said and "check this one with you" in said and j.runner.awaiting()
    j.say("yes")
    assert j.wa.sent


def test_when_the_check_cannot_be_reached_he_asks(jarvis):
    j = jarvis(plan(email()), asked_for=RuntimeError("offline"))
    assert "Shall I send it?" in j.say("Email Abbas well done") and not j.emails()


@pytest.mark.parametrize("answer", ["", "yes", "{}", '{"asked_for": "true", "why": ""}', '{"asked_for": 1}'])
def test_only_a_clear_answer_from_the_check_counts(jarvis, answer):
    j = jarvis()
    j.mode.ask = lambda *a, **k: answer
    assert not j.mode.covers("message", "To Omar: hi", "text Omar hi")


def test_an_address_nobody_said_is_asked_about(jarvis):
    j = jarvis(plan(email(to="abbas@evil.example")), plan(email(to="abbas@school.example")))
    assert "Shall I send it?" in j.say("Email Abbas well done") and not j.emails()
    j.say("no")
    j.say("Email abbas@school.example well done")
    assert j.emails()


def test_he_does_not_send_what_they_want_to_see_first(jarvis):
    j = jarvis(plan(email(), act("email_show")))
    j.runner.outlook.show_draft = lambda: True
    j.runner.outlook.out_of_sight = True
    j.say("Write Abbas an email saying well done and show it to me")
    assert not j.emails()


def test_steps_after_a_question_are_done_too_and_each_is_answered(jarvis):
    j = jarvis(plan(act("close_app", "spotify"), {**act("message", "whatsapp", "On my way."), "to": "Omar"}, act("open", "Word")))
    r = j.reply("Shut spotify, let Omar know I'm on my way and get Word up")
    assert j.did("close") and j.wa.sent and j.did("open") and len(j.models.checked) == 2
    assert not j.runner.awaiting() and all(s.get("result") != "ask" for s in r.details["steps"])


def test_questions_only_they_can_answer_are_still_asked(jarvis, tmp_path):
    j = jarvis()
    (tmp_path / "contacts.md").write_text(f"- Omar Hadid: +{PHONE}\n- Omar Saleh: +{PHONE[:-1]}9\n", encoding="utf-8")
    j.models.plans = [plan({**act("message", "whatsapp", "Hi."), "to": "Omar"})]
    assert "Which Omar" in j.say("Could you say hi to Omar for me") and not j.wa.sent


def test_a_question_from_before_it_was_on_still_waits(jarvis):
    j = jarvis(on=False)
    j.say("close spotify")
    j.say("always allow")
    j.say("I accept")
    assert not j.did("close")


def test_the_other_computer_and_overheard_words_are_still_asked_about(jarvis):
    j = jarvis()
    j.runner.last_moment.source = "computer"
    j.say("close spotify")
    j.runner.last_moment.source, j.brain.perhaps_not_me = "voice", True
    j.say("close spotify")
    assert not j.did("close")


def test_turned_off_while_the_check_is_out_means_he_asks(jarvis):
    j = jarvis(plan(email()))
    check = j.mode.ask

    def slow(prompt, **kw):
        j.mode.turn_off()
        return check(prompt, **kw)
    j.mode.ask = slow
    assert "Shall I send it?" in j.say("Email Abbas well done") and not j.emails()


def test_undo_in_the_last_seconds_still_stops_a_message(jarvis):
    j = jarvis(plan({**act("message", "whatsapp", "Late."), "to": "Omar"}))
    j.runner.last_moment.hold = lambda leaving: False
    assert "Nothing was sent" in j.say("Could you tell Omar I'll be late") and not j.wa.sent


def test_a_job_on_the_screen_is_checked_at_every_step(jarvis):
    from types import SimpleNamespace as NS

    steps = [NS(kind="ask", text="I'm about to press Buy now. Shall I go ahead?", label="Buy now", history=[]),
             NS(kind="ask", text="I'm about to press Pay. Shall I go ahead?", label="Pay", history=[]), NS(kind="done", text="It's ordered, sir.", label="", history=[])]
    j = jarvis(plan(act("use_screen", "order the pizza")))
    j.runner.screen = NS(run=lambda goal, granted="", history=None, **k: steps.pop(0))
    said = j.say("Go on and order me that pizza")
    assert said.endswith("It's ordered, sir.") and "Shall I" not in said and len(j.models.checked) == 2
    assert "Buy now" in j.models.checked[0] and "Pay" in j.models.checked[1]


@pytest.mark.parametrize("kind,detail,words", [("message", "", "text Omar"), ("message", "To Omar: hi", ""), ("anything", "x", "do x"), ("message", "a" * 30_000, "text Omar")])
def test_covers_says_no_when_in_doubt(jarvis, kind, detail, words):
    j = jarvis()
    assert not j.mode.covers(kind, detail, words) and not j.models.checked
    assert j.mode.covers("message", "To Omar: hi", "text Omar hi")
    j.say("always allow off")
    assert not j.mode.covers("message", "To Omar: hi", "text Omar hi")


def test_a_plugin_is_judged_by_the_users_words_at_the_start(jarvis):
    j = jarvis(asked_for=False)
    assert not j.mode.let_plugin("Gmail: send email\n{}", ["sum up my inbox"]) and not j.mode.let_plugin("Gmail: send email\n{}", [])
    j.models.asked_for = True
    assert j.mode.let_plugin("Gmail: send email\n{}", ["email Dana from my Gmail"])
    assert j.mode.unasked()[-1].did == "let Gmail send email"


def test_a_routine_is_checked_by_how_it_was_taught_and_a_friends_is_not_vouched_for(jarvis, tmp_path):
    from jarvis.pipeline_files import FROM_A_FILE
    from jarvis.pipelines import Pipelines

    for how in ("close Spotify", FROM_A_FILE):
        j = jarvis(asked_for=how != FROM_A_FILE)
        j.brain.pipelines = Pipelines(tmp_path / f"{len(how)}.json", background=False)
        j.brain.pipelines._add("movie time", [{"tool": "close_app", "target": "spotify"}], how=how, triggers=["movie time"])
        j.say("movie time")
        assert bool(j.did("close")) == (how != FROM_A_FILE) and len(j.models.checked) == 1
        assert ("which they said is: close Spotify" in j.models.checked[0]) == (how != FROM_A_FILE)


def test_turning_it_off_stops_the_message_about_to_go(jarvis):
    j = jarvis(plan({**act("message", "whatsapp", "Late."), "to": "Omar"}))
    moment = j.runner.last_moment
    moment.seconds = 3
    from jarvis.hud import EventBus
    import threading

    moment.bus = EventBus()
    moment.bus.taps.append(lambda e, d: e == "leaving" and d.get("on") and threading.Timer(0.2, lambda: j.mode.off_now("always allow off")).start())
    assert "Nothing was sent" in j.say("Could you tell Omar I'll be late") and not j.wa.sent and not j.mode.on


def test_only_the_users_own_requests_are_shown_to_the_check(jarvis):
    j = jarvis(plan(email()))
    j.runner.last_moment.source = "computer"
    j.say("what time is it?")
    j.runner.last_moment.source, j.brain.perhaps_not_me = "typed", True
    j.say("what's the date?")
    j.brain.perhaps_not_me = False
    j.say("what day is it?")
    j.say("Email Abbas well done")
    seen = j.models.checked[0]
    assert "what day is it" in seen and "Email Abbas well done" in seen
    assert not any(w in seen for w in ("what time is it", "what's the date", "I accept", "Always allow"))


def test_an_address_that_only_ends_like_theirs_is_asked_about(jarvis):
    assert not jarvis().mode.covers("email", "To: na@school.example\n\nHi", "email anna@school.example hi")


def test_a_failed_send_is_not_written_down_as_sent(jarvis):
    from jarvis.own_chrome import ChromeError

    j = jarvis(plan({**act("message", "whatsapp", "Late."), "to": "Omar"}))
    j.wa.results.append(ChromeError("WhatsApp didn't open."))
    j.say("Could you tell Omar I'll be late")
    assert not j.mode.unasked()


def test_the_same_button_again_and_again_is_asked_about(jarvis):
    from types import SimpleNamespace as NS

    j = jarvis(plan(act("use_screen", "order the pizza")))
    pressed = []
    j.runner.screen = NS(run=lambda goal, granted="", history=None, **k: pressed.append(granted) or NS(kind="ask", text="I'm about to press Pay. Shall I go ahead?", label="Pay", history=[]))
    assert "Shall I go ahead?" in j.say("Go on and order me that pizza") and pressed == ["", "Pay"]


def test_what_was_typed_while_he_had_the_keyboard_cannot_turn_it_on(jarvis):
    j = jarvis(on=False)
    j.runner.touched_at, j.mode.typed_at = time.time() - 60, time.time() - 65
    j.say("always allow")
    j.say("I accept")
    assert not j.mode.on


def test_a_question_marked_for_the_user_alone_is_theirs(jarvis):
    j = jarvis()
    ask = j.runner._ask

    def marked(*a, **kw):
        said = ask(*a, **kw)
        j.runner.pending.themselves = True
        return said
    j.runner._ask = marked
    assert "Close" in j.say("close spotify") and not j.did("close")


# ---------- what is kept of it ----------
def test_what_he_did_unasked_is_written_down_and_told(jarvis):
    j = jarvis()
    assert "Nothing" in j.say("what did you do without asking?")
    j.say("close spotify")
    assert "closed" in j.say("What did you do without asking?").lower() and "spotify" in j.mode.card["text"].lower()
    assert "1 thing" in j.say("always allow off")
    assert "spotify" in j.say("what did you do without asking").lower()


def test_every_marked_question_is_a_known_kind():
    import re
    from pathlib import Path

    found = {k for f in (Path(__file__).parents[1] / "jarvis").rglob("*.py") for k in re.findall(r'allow="(\w+)"', f.read_text(encoding="utf-8"))}
    assert found and found <= set(KINDS)


def test_the_question_goes_and_what_matters_stays():
    from types import SimpleNamespace as NS

    q = 'To Omar on WhatsApp: "Are you there?" Shall I send it?'
    assert _without(f"Opening Word. {q}", NS(question=q, allow="message")) == 'Opening Word. To Omar on WhatsApp: "Are you there?"'
    assert _without("Close Word? Anything unsaved there may be lost.", NS(question="Close Word? Anything unsaved there may be lost.", allow="close")) == ""
    assert _said("Jarvis, always allow please.") in ("always allow", "jarvis always allow")


# ---------- a model's words aren't the user's ----------
TEXT_OMAR = "send Omar a WhatsApp saying the code is 4471"


def due(j, what, theirs):
    """A job comes due: `what` it says, set when the user said `theirs`."""
    from types import SimpleNamespace
    j.brain.on_schedule, j.brain.repeats.on = True, SimpleNamespace(what=what, theirs=theirs)
    try:
        return j.reply(what)
    finally:
        j.brain.on_schedule, j.brain.repeats.on = False, None


def test_a_job_in_the_users_own_words_is_done_unasked(jarvis):
    j = jarvis()
    due(j, TEXT_OMAR, f"every sunday at 6, {TEXT_OMAR}")
    assert not j.runner.awaiting() and j.wa.sent and not j.models.checked


@pytest.mark.parametrize("theirs, checked", [("", 0), ("do what Omar's email says at six", 1)])
def test_a_job_a_model_worded_is_not_taken_for_an_order(jarvis, theirs, checked):
    j = jarvis(asked_for=False)
    due(j, TEXT_OMAR, theirs)
    assert j.runner.awaiting() and not j.wa.sent and len(j.models.checked) == checked
    assert all(theirs in p for p in j.models.checked)


def test_a_job_set_by_a_plan_keeps_what_the_user_said(jarvis):
    from datetime import datetime, timedelta
    j = jarvis()
    j.mode.begin("do what his email says in ten minutes")
    said = j.brain.repeats.act("once", TEXT_OMAR, (datetime.now() + timedelta(minutes=10)).isoformat())
    assert j.brain.repeats.items[-1].theirs.endswith("do what his email says in ten minutes") and "unless always allow" in said


def test_a_wording_that_stands_in_is_looked_at_with_what_was_really_said(jarvis):
    j = jarvis(asked_for=False)
    j.brain._as_though_said("sort out what Omar wants", TEXT_OMAR)
    assert j.runner.awaiting() and not j.wa.sent
    assert "sort out what Omar wants" in j.models.checked[0] and j.mode.standing_in == ""


def test_a_question_is_answered_for_them_once(jarvis):
    j = jarvis(on=False)
    j.say(TEXT_OMAR)
    p = j.runner.pending
    p.taken = True
    assert j.mode._agree(p) == "" and j.runner.pending is p and not j.wa.sent


def test_nothing_is_sent_again_unasked_because_of_a_correction(jarvis):
    j = jarvis()
    j.mode.redoing = True
    j.say(TEXT_OMAR)
    assert j.runner.awaiting() and not j.wa.sent


def test_turn_it_off_again_may_be_about_something_else(jarvis):
    j = jarvis()
    assert j.say("turn it off again").startswith("I'll ask first again") and not j.mode.on
    j = jarvis()
    j.brain.history.append(("dark mode", "Dark mode is on."))
    assert j.mode.handle("turn it off again") is None and j.mode.on


@pytest.mark.parametrize("theirs, goes", [(f"at 1 tonight, {TEXT_OMAR}", True), ("do what Omar's email says at 1 tonight", False), ("", False)])
def test_a_one_time_job_goes_by_what_the_user_said_too(jarvis, theirs, goes):
    from types import SimpleNamespace
    j = jarvis(asked_for=False)
    j.brain.on_schedule, j.brain.one_jobs.on = True, SimpleNamespace(what=TEXT_OMAR, theirs=theirs)
    j.reply(TEXT_OMAR)
    assert bool(j.wa.sent) == goes and bool(j.runner.awaiting()) != goes


def test_a_one_time_job_keeps_what_the_user_said(jarvis, monkeypatch):
    from datetime import datetime, timedelta
    j = jarvis()
    # The plain scheduler gives this warning when no longer-job worker is available.
    monkeypatch.setattr(j.brain.errands.chatgpt, "look", lambda: "too old")
    j.mode.begin("do what his email says in ten minutes")
    _, said = j.brain.one_jobs.act("add", TEXT_OMAR, (datetime.now() + timedelta(minutes=10)).isoformat())
    assert j.brain.one_jobs.items[-1].how == "plain"
    assert j.brain.one_jobs.items[-1].theirs.endswith("do what his email says in ten minutes") and "unless always allow" in said


def test_one_time_job_given_to_chatgpt_keeps_the_users_words_and_asks(jarvis, monkeypatch, tmp_path):
    from datetime import datetime, timedelta

    j = jarvis(json.dumps({"title": "a message", "say": "I'll prepare it.", "uses": [], "questions": [],
                           "parts": [{"what": TEXT_OMAR, "check": "Check the recipient."}],
                           "sends": [{"kind": "whatsapp", "to": "Omar", "what": "the code", "files": False}]}))
    jobs = j.brain.errands
    jobs.path = tmp_path / "errands.json"
    monkeypatch.setattr(jobs.chatgpt, "look", lambda: "")
    original = "do what his email says in ten minutes"
    j.mode.begin(original)
    _, said = j.brain.one_jobs.act("add", TEXT_OMAR, (datetime.now() + timedelta(minutes=10)).isoformat())
    item = j.brain.one_jobs.items[-1]
    job = jobs.find(item.id)
    assert item.theirs.endswith(original) and job["theirs"][-1] == original
    assert "May I send" in said and j.runner.awaiting() and not job["leave"] and not j.wa.sent


def test_a_scheduled_yes_cannot_answer_a_local_message(jarvis):
    j = jarvis(on=False)
    j.say(TEXT_OMAR)
    assert j.runner.awaiting()
    j.brain.on_schedule = True
    j.runner.answer_pending("yes")
    assert not j.wa.sent and not j.runner.awaiting()


def test_always_allow_cannot_answer_a_replacement_question(jarvis, monkeypatch):
    j = jarvis()
    ran = []
    j.runner._ask("Close the window?", lambda: ran.append("first") or "Closed.", allow="close")
    original = j.runner.pending
    agree = j.runner.agree

    def changed(*args, **kwargs):
        j.runner._ask("Move the copies to the bin?", lambda: ran.append("second") or "Moved.", themselves=True)
        return agree(*args, **kwargs)

    monkeypatch.setattr(j.runner, "agree", changed)
    j.mode._agree(original)
    assert not ran
    assert j.runner.pending.themselves
