""" "What did you hear?", "that's not what I said", and the right words instead (what_heard.py)."""
import json
import types

import pytest

pytest.importorskip("PIL")
from test_repeating import act, email, jarvis, plan, respond

import jarvis.main as jmain
from jarvis.what_heard import Heard, WhatHeard, done

PEOPLE = "# People\n- Mr Adam Khalil: Physics teacher\n- Maya Nassar: friend\n"


class Clock:
    now = 1000.0

    def __call__(self):
        return self.now


def ears(path=None, heard="Open team.", text="", did=("opened Teams",), spoken=True, **more):
    w = WhatHeard(path, clock=Clock(), **more)
    w.note(heard, text or heard, list(did), spoken=spoken)
    return w


# --- what he says ---
@pytest.mark.parametrize("said", ["What did you hear?", "what did you just hear", "Jarvis, what did you think I said?", "show me what you heard", "what have you heard?"])
def test_what_did_you_hear(said):
    w = ears()
    assert w.handle(said) == "I heard “Open team.”, and I opened Teams."
    assert "Open team." in w.card["text"] and "I opened Teams" in w.card["text"] and not w.asking()


@pytest.mark.parametrize("said", ["That's not what I said", "No, that's not what I said!", "I didn't say that", "you misheard me", "you heard me wrong", "That isn’t what I asked for.", "no jarvis, that wasn't what I said"])
def test_that_is_not_what_i_said(said):
    w = ears()
    assert w.handle(said).endswith("What did you say?") and w.asking()
    assert w.put_right("Open Steam") == ("Open Steam", "Steam. I'll know next time.")
    assert not w.asking()


def test_names_put_right_are_told_apart_from_what_was_heard():
    assert ears(heard="Email Zaynab", text="Email Zeinab", did=[]).handle("what did you hear") == "I heard “Email Zaynab”, which I took as “Email Zeinab”, and I answered that."


@pytest.mark.parametrize("said", ["what did he say?", "what did you say?", "what did you hear about the match?", "I said six", "No, I said Maya", "that's not what I said to Maya",
                                  "did you hear the news?", "forget what you heard", "what do you hear about the exam", "I didn't say that to him"])
def test_what_is_for_others(said):
    w = ears()
    assert w.handle(said) is None and w.put_right(said) == (said, "")


def test_nothing_was_said_lately():
    w = ears()
    w.clock.now += 1000
    assert "Nothing" in w.handle("what did you hear") and "What was it" in w.handle("that's not what I said")
    assert not w.asking() and w.put_right("That's not what I said, I said open Steam")[0].startswith("That's")


# --- the right words ---
@pytest.mark.parametrize("said, right", [
    ("That's not what I said, I said open Steam", "Open Steam"), ("No, I said open Steam", "Open Steam"), ("No, I said open Steam, not open team", "Open Steam"),
    ("You misheard me. I said turn the lights off", "Turn the lights off"), ("What I said was open Steam", "Open Steam"), ("I didn't say that, I said “open Steam”", "Open Steam"),
    ("No, I said remind me about the dentist", None), ("I said thank you very much", None)])
def test_in_one_go(said, right):
    assert ears().put_right(said)[0] == (right or said)


def test_a_yes_is_weighed_where_every_other_is():
    w = ears()
    w.handle("that's not what I said")
    for yes in ("yes", "I said yes", "I said send it", "no"):
        assert w.put_right(yes) == (yes, "")
    assert w.handle("never mind") and not w.asking()


def test_the_question_is_open_for_a_minute():
    w = ears()
    w.handle("you misheard me")
    assert w.answers("Open Steam")
    w.clock.now += 61
    assert not w.answers("Open Steam") and w.put_right("Open Steam") == ("Open Steam", "")


# --- learning ---
def right(w, said):
    w.handle("that's not what I said")
    return w.put_right(said)[1]


def test_ordinary_words_are_learned_for_that_sentence_only(tmp_path):
    w = ears(tmp_path / "w.json")
    assert right(w, "Open Steam") == "Steam. I'll know next time."
    again = WhatHeard(tmp_path / "w.json")
    assert again.fix("open team") == "Open Steam" and again.fix("Who is in my team?") == "Who is in my team?"


def test_an_unusual_word_is_learned_everywhere(tmp_path):
    w = ears(heard="Open Todel")
    assert right(w, "Open Toddle") and w.fix("What's on Todel today?") == "What's on Toddle today?" and w.fix("a Todelling") == "a Todelling"
    assert right(ears(heard="Open Team"), "Open Steam") and w.fix("I met the todel man") == "I met the todel man"


def test_a_person_goes_to_the_names():
    taught = []
    names = types.SimpleNamespace(_people=lambda: ["Maya"], _known=lambda n: n == "Maya", correct=lambda t: taught.append(t) or "Maya. I'll know next time.")
    w = ears(heard="Text Mayor hello", names=names)
    assert right(w, "Text Maya hello").startswith("Maya") and taught == ["No, I said Maya"] and not w.rows()


@pytest.mark.parametrize("heard, said", [("Open team", "Close Discord"), ("Open team", "What's the weather tomorrow in Aqaba"), ("yes", "Open Steam"), ("Open team", "Open the garage")])
def test_a_change_of_mind_teaches_nothing(heard, said):
    w = ears(heard=heard)
    assert right(w, said) == "" and not w.rows()


def test_what_was_typed_teaches_nothing():
    w = ears(spoken=False)
    assert w.handle("what did you hear").startswith("I read") and right(w, "Open Steam") == "" and not w.rows()


def test_it_is_taken_back(tmp_path):
    w = ears(tmp_path / "w.json")
    right(w, "Open Steam")
    w.note("open team", w.fix("open team"), ["opened Steam"])
    said = "No, I said open team"
    assert w.fix(said) == said and w.put_right(said) == ("Open team", "I won't change that again.")
    assert w.fix("open team") == "open team" and json.loads((tmp_path / "w.json").read_text())["sentences"] == {}


def test_what_he_did():
    steps = [{"tool": "open", "target": "Teams"}, {"tool": "volume", "target": "up", "error": "no"}, {"note": "x"}, {"tool": "nonsense"}]
    assert done({"steps": steps}, []) == ["went to open Teams", "tried to turn the volume up, which didn't work"]
    assert done({"steps": steps}, [types.SimpleNamespace(did="opened Teams")]) == ["opened Teams"]


def test_a_message_in_its_last_seconds_is_stopped():
    from jarvis.last_moment import takes_back

    assert all(map(takes_back, ["That's not what I said", "You misheard me", "I didn't say that, I said call Maya"])) and not takes_back("What did you hear?")


# --- in the whole program ---
def heard(brain, text, was=None):
    brain.log = types.SimpleNamespace(write=lambda *a, **d: None, error=lambda *a, **k: None, enabled=False)
    from test_repeating import Speaker

    speaker = Speaker()
    entry = jmain.respond(brain, speaker, text, misheard=was)
    return speaker.said, entry


def test_the_email_that_came_of_it_is_dropped_and_asked_about_afresh(tmp_path):
    brain, model = jarvis(tmp_path, plan(email("Well done!", to="Maya")), "Yes to what, sir?", plan(email("Well fun!", to="Maya")))
    said, _ = heard(brain, "Send an email to Maya saying well done")
    assert said[-1].endswith("Shall I send it?")
    said, entry = heard(brain, "That's not what I said")
    assert entry["local"] == "what_heard" and "nothing was sent" in " ".join(said) and not brain.actions.awaiting()
    heard(brain, "yes")
    assert not [c for c in brain.actions.outlook.calls if c[0] == "send"]
    brain.what_heard._asked = brain.what_heard.clock()
    said, entry = heard(brain, "Send an email to Maya saying well fun")
    assert said[-1].endswith("Shall I send it?") and not [c for c in brain.actions.outlook.calls if c[0] == "send"]


def test_what_did_you_hear_leaves_the_question_open(tmp_path):
    brain, _ = jarvis(tmp_path, plan(email("Well done!", to="Maya")))
    heard(brain, "Send an email to Maya saying well done")
    said, _ = heard(brain, "What did you hear?")
    assert "Send an email to Maya saying well done" in " ".join(said) and brain.actions.awaiting() and brain.actions.pending.sending


def test_one_go_runs_the_right_request(tmp_path):
    brain, _ = jarvis(tmp_path)
    heard(brain, "Mute the sound")
    said, entry = heard(brain, "That's not what I said, I said unmute the sound")
    assert entry["text"] == "Unmute the sound"


def test_an_older_question_stays(tmp_path):
    brain, _ = jarvis(tmp_path, plan(email("Well done!", to="Maya")))
    heard(brain, "Send an email to Maya saying well done")
    brain.what_heard.note("What day is it", "What day is it", [], began=brain.actions.pending.asked + 5)
    heard(brain, "That's not what I said")
    assert brain.actions.awaiting()


def test_a_change_to_a_draft_keeps_the_draft(tmp_path):
    brain, _ = jarvis(tmp_path, plan(email("Well done!", to="Maya")))
    heard(brain, "Send an email to Maya saying well done")
    brain.what_heard.note("Send it to Madam", "Send it to Madam", [], began=1.0)
    heard(brain, "That's not what I said")
    assert brain.actions.pending.parked  # only a plain "send it" would do now


def test_readback_does_not_repeat_private_words_into_the_log_or_planner(tmp_path):
    from jarvis.hud.stage import Stage
    from jarvis.hud import EventBus
    from jarvis.phone import Phone

    b, _ = jarvis(tmp_path)
    b.what_heard.note("Read the document", "Read the document", ["opened Nima's private essay"])
    said, entry = heard(b, "What did you hear?")
    assert "private essay" in str(said)
    assert "private essay" not in str(entry) + str(b.history) + b._plan_prompt("open Word")
    stage = Stage(EventBus())
    stage.put_up(**b.what_heard.card)
    assert "private essay" not in stage.about()
    assert stage.card["private"] and Phone._to_show(None, stage.card) is None
