"""Two messages to one person, a name WhatsApp has another way, and reporting it when that goes wrong: what a real conversation got stuck on.
The names and the words are made up."""
import json

import pytest

from jarvis.actions import Plan
from jarvis.actions.runner import Action
from jarvis.brain import Brain
from jarvis.config import load_config
from jarvis.own_chrome import ChromeError
from jarvis.whatsapp import NotLinked, NotThere

from test_messages import FakeWhatsApp, make
from test_projects import FakeClaude
from test_suggestions import ex, make as make_suggestions, offered

ONE, TWO = "The poster is ready", "Sorry for the wait"
KNOWN = "- Omar Nasser: whatsapp \"Omar\"\n"


def msg(text, to="Omar", app="whatsapp", when=""):
    return Action("message", app, text=text, to=to, subject=when)


def both(r, *more):
    return r.run(Plan(say="Both, sir.", actions=[msg(ONE), msg(TWO), *more]))


def known(tmp_path, *results, **kw):
    return make(tmp_path, whatsapp=FakeWhatsApp(*results, people=["Omar"], **kw), known=KNOWN)


def guessed(tmp_path):
    """WhatsApp has only "Omar", and the notes have Omar Nasser."""
    return make(tmp_path, whatsapp=FakeWhatsApp(people=["Omar"]), notes=["Omar Nasser"])


def sent(r):
    return [text for _, text in r.messages.whatsapp.sent]


# ---------- two messages, one yes ----------
def test_two_messages_to_one_person_are_one_question_and_each_goes_once(tmp_path):
    r = known(tmp_path)
    assert both(r) == f'To Omar on WhatsApp, 2 messages: "{ONE}" Then: "{TWO}" Shall I send them?'
    assert not sent(r)
    assert r.answer_pending("yes") == "Both sent to Omar, and they've been delivered."
    assert r.messages.whatsapp.sent == [("Omar", ONE), ("Omar", TWO)]
    r.answer_pending("yes"), r.answer_pending("send them")
    assert sent(r) == [ONE, TWO]


@pytest.mark.parametrize("said", ["Send it.", "Send them", "Yes, send both", "Send both of them please", "And then you send it. Send it.", "Yes, send them both"])
def test_the_ways_to_say_send_both(tmp_path, said):
    r = known(tmp_path)
    both(r)
    r.answer_pending(said)
    assert sent(r) == [ONE, TWO]


def test_no_to_two_messages_sends_neither(tmp_path):
    r = known(tmp_path)
    both(r)
    assert "left it" in r.answer_pending("no") and not r.awaiting()
    assert not sent(r) and not r.undone()


def test_a_change_to_one_of_them_tells_the_planner_of_both(tmp_path):
    r = known(tmp_path)
    both(r)
    assert r.answer_pending("yes, but make the second one shorter") is None
    assert ONE in r.changing and TWO in r.changing and not sent(r)


@pytest.mark.parametrize("actions", [
    [msg(ONE), msg(TWO, to="Sara")], [msg(ONE), msg(TWO, app="discord")], [msg(ONE), msg(TWO, when="2099-01-01T09:00")],
    [msg(ONE), Action("open", "Spotify"), msg(TWO)]])
def test_what_does_not_belong_together_is_asked_one_at_a_time(tmp_path, actions):
    r = make(tmp_path, whatsapp=FakeWhatsApp(people=["Omar", "Sara"]), known=KNOWN + '- Sara: whatsapp "Sara"\n')
    said = r.run(Plan(actions=actions))
    assert ONE in said and TWO not in said


def test_the_steps_after_them_still_wait(tmp_path):
    r = known(tmp_path)
    both(r, Action("open", "Spotify"))
    assert not r.pc.opened
    assert r.answer_pending("yes").endswith("Opening Spotify.") and sent(r) == [ONE, TWO]


def test_reminders_that_each_need_a_yes_stay_apart(tmp_path):
    r = known(tmp_path)
    r.messages.asks_first = lambda name, text: text == TWO
    assert TWO not in both(r)


@pytest.mark.parametrize("got", ["", "failed"])
def test_the_second_waits_when_the_first_is_not_sure_to_have_gone(tmp_path, got):
    r = known(tmp_path, got)
    both(r)
    said = r.answer_pending("yes")
    assert sent(r) == [ONE] and "haven't sent the second" in said and not r.awaiting()
    r.answer_pending("yes")
    assert sent(r) == [ONE]


@pytest.mark.parametrize("trouble", [ChromeError("Chrome closed."), NotThere("gone")])
def test_the_first_is_said_to_have_gone_when_the_second_cannot(tmp_path, trouble):
    r = known(tmp_path, "delivered", trouble)
    both(r)
    said = r.answer_pending("yes")
    assert sent(r) == [ONE] and "The first one has gone" in said
    r.answer_pending("yes")
    assert sent(r).count(ONE) == 1


def test_linking_in_between_never_sends_the_first_again(tmp_path):
    r = known(tmp_path, "delivered", NotLinked("no"))
    both(r)
    assert "scan" in r.answer_pending("yes") and sent(r) == [ONE]
    r.answer_pending("send it")
    assert sent(r) == [ONE, TWO]


def test_saved_under_another_name_since_asks_about_what_is_left(tmp_path):
    r = make(tmp_path, whatsapp=FakeWhatsApp("delivered", NotThere("gone"), people=["Omar"]), known='- Omar: whatsapp "Omar"\n')
    both(r)
    said = r.answer_pending("yes")
    assert sent(r) == [ONE] and TWO in said and ONE not in said
    r.answer_pending("yes")
    assert sent(r) == [ONE, TWO]


def test_the_seconds_to_undo_cover_both(tmp_path):
    r = known(tmp_path)
    both(r)
    r.last_moment.hold = lambda leaving: not (ONE in leaving.words and TWO in leaving.words)
    assert "Nothing was sent" in r.answer_pending("yes") and not sent(r)
    r.last_moment.hold = lambda leaving: True
    r.answer_pending("send it")
    assert sent(r) == [ONE, TWO]


def test_what_has_gone_is_not_sent_again_when_it_is_planned_again(tmp_path):
    r = known(tmp_path)
    r.run(Plan(actions=[msg(ONE)]))
    r.answer_pending("yes")
    said = both(r)
    assert said == f'"{ONE}" has gone already. To Omar on WhatsApp: "{TWO}" Shall I send it?'
    r.answer_pending("yes")
    assert sent(r) == [ONE, TWO]
    said = r.run(Plan(actions=[msg(TWO)]))
    assert "a second time" in said and said.endswith("Shall I send it again?") and not r.pending.allow
    r.answer_pending("no")
    assert sent(r) == [ONE, TWO]


def test_carry_on_after_trouble_has_only_what_is_left(tmp_path):
    r = known(tmp_path, "delivered", ChromeError("Chrome closed."))
    both(r, Action("open", "Spotify"))
    r.answer_pending("yes")
    assert [a.text for a in r.undone() if a.tool == "message"] == [TWO]


def test_both_can_be_set_for_later(tmp_path):
    from jarvis.later import Later

    r = known(tmp_path)
    r.later = Later(r, tmp_path / "later.json")
    both(r)
    assert "They go to Omar" in r.answer_pending("send them tomorrow at 9")
    assert [i.text for i in r.later.items] == [ONE, TWO] and not sent(r)


# ---------- "send it to Omar" ----------
@pytest.mark.parametrize("said", ["and then send it to Omar.", "Send it to Omar", "Yes, send it to Omar Nasser please", "send them to Omar"])
def test_send_it_to_the_one_it_is_for_is_a_yes(tmp_path, said):
    r = known(tmp_path)
    both(r)
    r.answer_pending(said)
    assert sent(r) == [ONE, TWO]


@pytest.mark.parametrize("said", ["send it to Sara", "send it to Omar Haddad", "send it to Omar and Sara", "no, send it to Omar", "don't send it to Omar", "send it to Omar tomorrow",
                                  "send it to Omar on Discord", "did you send it to Omar?", "send it to"])
def test_anyone_or_anything_else_is_not(tmp_path, said):
    r = known(tmp_path)
    both(r)
    r.answer_pending(said)
    assert not sent(r)


# ---------- one person, two names ----------
@pytest.mark.parametrize("said", ["They're one and the same person.", "It's the same person", "Same guy", "Yeah, that's him", "Omar and Omar Nasser are the same person", "He's the same one",
                                  "They are the same"])
def test_told_that_they_are_one_person_he_remembers_and_asks_once_more(tmp_path, said):
    r = guessed(tmp_path)
    assert both(r).startswith("I can't find Omar Nasser in your WhatsApp, but there's Omar. To Omar on WhatsApp")
    again = r.answer_pending(said)
    assert again.endswith(f'To Omar on WhatsApp, 2 messages: "{ONE}" Then: "{TWO}" Shall I send them?') and "can't find" not in again
    assert not sent(r) and "- Omar Nasser: whatsapp \"Omar\"" in (tmp_path / "contacts.md").read_text(encoding="utf-8")
    r.answer_pending("yes")
    assert sent(r) == [ONE, TWO]
    assert "can't find" not in r.run(Plan(actions=[msg("Hello")]))


def test_the_same_person_and_send_it_does_both(tmp_path):
    r = guessed(tmp_path)
    both(r)
    r.answer_pending("They're the same person, send it")
    assert sent(r) == [ONE, TWO]


@pytest.mark.parametrize("said", ["They're not the same person", "Omar and Sara are the same person", "Is that the same person?", "No, the same", "No, that's him in the other chat", "That's not him"])
def test_anything_less_is_not_remembered(tmp_path, said):
    r = guessed(tmp_path)
    both(r)
    r.answer_pending(said)
    assert not (tmp_path / "contacts.md").exists() and not sent(r)


def test_always_allow_is_no_yes_to_a_guess_that_was_settled(tmp_path):
    r = guessed(tmp_path)
    both(r)
    assert not r.pending.allow
    r.answer_pending("They're the same person")
    assert not r.pending.allow and r.awaiting() and not sent(r)


def test_the_name_he_could_not_find_is_no_yes(tmp_path):
    r = guessed(tmp_path)
    both(r)
    r.answer_pending("Send it to Omar Nasser")
    assert not sent(r) and not (tmp_path / "contacts.md").exists()


def test_a_message_that_rests_on_another_step_stays_on_its_own(tmp_path):
    r = known(tmp_path)
    first, second = msg(ONE), msg(TWO)
    before = Action("open", "Spotify")
    assert r.messages.together([before, first, second], [(first, before)]) == [before, first, second]


def test_after_the_first_has_gone_only_the_second_is_spoken_of(tmp_path):
    wa = FakeWhatsApp("delivered", NotThere("gone"), people=["Omar"])
    r = make(tmp_path, whatsapp=wa, known=KNOWN)
    both(r)
    send = wa.send_to
    wa.send_to = lambda name, text: send(name, text) if text == ONE else (wa.people.clear(), send(name, text))[1]
    assert "what's their number" in r.answer_pending("yes")
    assert TWO in r.pending.about and ONE not in r.pending.about


def test_it_means_nothing_where_he_was_not_guessing(tmp_path):
    r = known(tmp_path)
    both(r)
    assert r.answer_pending("They're the same person") is None and not sent(r)


def test_one_message_to_a_guess_works_the_same(tmp_path):
    r = guessed(tmp_path)
    r.run(Plan(actions=[msg(ONE)]))
    assert r.answer_pending("they're one and the same person") == f'I\'ll remember that. To Omar on WhatsApp: "{ONE}" Shall I send it?'
    r.answer_pending("yes")
    assert sent(r) == [ONE]


# ---------- the whole conversation ----------
@pytest.fixture
def jarvis(tmp_path):
    """The planner makes the same plan of whatever it is asked, as it did."""
    r = guessed(tmp_path)
    cfg = load_config()
    cfg.raw["projects"] = {"links": {"Jarvis": "https://claude.ai/code/session_1"}}
    cfg.raw["router"]["mode"] = "rules"
    b = Brain(cfg, ask=lambda *a, **k: json.dumps({"say": "Both, sir.", "actions": [{"tool": "message", "target": "whatsapp", "to": "Omar", "text": t} for t in (ONE, TWO)]}),
              actions=r, claude=FakeClaude())
    b.services.claude = None
    b.say = lambda text: (b.instant(text) or b.answer(text, b.route(text))).text
    b.went = lambda: sent(r)
    return b


def ask_for_both(jarvis):
    said = jarvis.say("Send Omar two messages on WhatsApp, that the poster is ready and that I'm sorry for the wait")
    assert "Shall I send them?" in said
    return said


def test_told_to_send_it_he_sends_and_does_not_plan_it_again(jarvis):
    ask_for_both(jarvis)
    assert jarvis.say("and then you send it. Send it.").startswith("Both sent")
    assert jarvis.went() == [ONE, TWO]


def test_a_yes_to_a_question_in_a_models_own_words_gets_the_real_one(jarvis):
    asked = ask_for_both(jarvis)
    assert jarvis.actions.answer_pending("what's the capital of Peru?") is None  # the talk went on
    jarvis.history.append(("Hm?", f'I only caught that, sir. Shall I send Omar "{ONE}", followed by "Sorry it took a while"?'))
    said = jarvis.say("Yes.")
    assert not jarvis.went() and said == asked  # what would really go, word for word
    jarvis.say("Yes.")
    assert jarvis.went() == [ONE, TWO]


def test_a_yes_after_the_talk_went_on_answers_nothing_else(jarvis):
    ask_for_both(jarvis)
    jarvis.actions.answer_pending("what's the capital of Peru?")
    jarvis.history.append(("Hm?", "Shall I send your brother a card, or would you rather call?"))
    jarvis.actions.moved_on()
    assert jarvis._asks_what("Yes.") is None and not jarvis.went()


def test_told_who_it_is_in_the_middle_of_it(jarvis):
    assert "can't find Omar Nasser" in ask_for_both(jarvis)
    said = jarvis.say("They're one and the same person.")
    assert said.startswith("I'll remember that. To Omar on WhatsApp") and not jarvis.went()
    jarvis.say("Send it to Omar.")
    assert jarvis.went() == [ONE, TWO]


def test_one_yes_more_after_both_went_sends_nothing(jarvis):
    ask_for_both(jarvis)
    jarvis.say("Yes.")
    jarvis.say("Yes.")
    assert jarvis.went() == [ONE, TWO]


# ---------- reporting it ----------
@pytest.mark.parametrize("said", ["Report a problem", "Report a problem, you're getting everything wrong.", "Just report the problem the second it's active.",
                                  "You won't do it this time either. Just report the problem as soon as you can.", "I told you to pass it on to the Jarvis project."])
def test_reporting_works_where_he_has_a_project_of_his_own(said):
    s = make_suggestions()
    s.after(ex("What time is it in Petra"))
    assert s.handle(said).endswith("Shall I?") and not s.sent
    s.handle("yes")
    assert "What time is it in Petra" in s.sent[0][1]


@pytest.mark.parametrize("said", ["Report a problem, open Spotify", "Report the problem to Omar", "Did you report the problem?", "Report a problem with my order to the shop"])
def test_what_is_no_report_about_him(said):
    s = make_suggestions()
    s.after(ex("What time is it in Petra"))
    assert s.handle(said) is None


def test_he_never_says_that_reporting_is_not_there(jarvis):
    from jarvis.abilities import for_answers, for_plans

    f = next(f for f in jarvis.guide.features() if "report a problem" in f.can)
    assert "its own Claude project" in f.more
    assert "Report a problem" in for_answers(jarvis.guide)
    for told in (for_answers(jarvis.guide), for_plans(jarvis.guide)):
        assert not any("report a problem" in line and "It needs" in line for line in told.splitlines())


@pytest.mark.parametrize("said", ["I passed it on to the Jarvis project.", "Passed it on to the Jarvis project", "I pass it on", "Pass it on to the Jarvis project."])
def test_pass_it_on_misheard_while_he_is_offering_to(said):
    s = offered()
    assert "Sent to the Jarvis project" in s.handle(said) and len(s.sent) == 1


@pytest.mark.parametrize("said", ["I already passed it on to the Jarvis project", "I passed it on myself", "I passed it on to Omar", "I haven't passed it on", "I just passed it on"])
def test_what_they_did_themselves_sends_nothing(said):
    s = offered()
    s.handle(said)
    assert not s.sent


def test_with_no_offer_it_is_only_said():
    s = make_suggestions()
    s.after(ex("What time is it in Petra"))
    assert s.handle("I passed it on to the Jarvis project.") is None and not s.sent
