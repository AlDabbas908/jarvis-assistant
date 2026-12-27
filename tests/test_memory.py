"""What Jarvis learns about the user across days: learning, using, saying and forgetting it."""
import json
import types

import pytest
from test_actions import FakeOutlook, FakePC

from jarvis.actions import ActionRunner
from jarvis.brain import Brain
from jarvis.cache import ResponseCache
from jarvis.config import load_config
from jarvis.memory import Fact, Memory, disclosure, make_memory, private, to_you
from jarvis.notes import Notes
from jarvis.router import Decision


class Clock:
    def __init__(self):
        self.now = 1_800_000_000.0

    def __call__(self):
        return self.now


class Learner:
    """The model that picks out facts: gives these replies in order and keeps the prompts."""

    def __init__(self, *replies):
        self.replies, self.prompts = list(replies), []

    def __call__(self, prompt, **kw):
        self.prompts.append(prompt)
        r = self.replies.pop(0)
        if callable(r):
            r = r()
        if isinstance(r, Exception):
            raise r
        return r if isinstance(r, str) else json.dumps(r)


def fact(text, source=1, replaces="", until=""):
    return {"text": text, "from": source, "replaces": replaces, "until": until}


def learned(*facts, gone=()):
    return {"facts": list(facts), "gone": list(gone)}


def make(tmp_path, *replies, **kw):
    clock = Clock()
    notes = Notes(tmp_path / "notes.md")
    return Memory(tmp_path / "memory.json", ask=Learner(*replies), notes=notes, clock=clock, **kw), clock


def hear(m, text, **entry):
    m.after({"text": text, "route": "chat", "reply": "Very good.", **entry})


def taught(tmp_path, *facts):
    """A memory that has learned these, one request each."""
    m, clock = make(tmp_path, learned(*[fact(f, i) for i, f in enumerate(facts, 1)]))
    for f in facts:
        hear(m, f)
    m.learn()
    assert [f.text for f in m.facts] == list(facts)
    return m, clock


def texts(m):
    return [f.text for f in m.facts]


# ---------- what is worth a look ----------
@pytest.mark.parametrize("said", [
    "I play padel every Sunday with Omar", "I'm in grade 12", "My favourite team is Real Madrid",
    "I prefer my answers short", "Call me boss from now on", "I don't eat meat, so what can I cook?", "I've got a dog called Simba"])
def test_statements_about_himself_are_looked_at(said):
    assert disclosure(said)


@pytest.mark.parametrize("said", [
    "What's on my calendar?", "Open Spotify", "Can I have the volume down", "I want you to open Chrome", "Turn it up",
    "What did I miss?", "I need you to mute this", "How tall is Everest", "I said open Toddle", "WhatsApp Omar that I love padel", "Do I have homework?"])
def test_ordinary_requests_cost_nothing(said):
    assert not disclosure(said)


@pytest.mark.parametrize("said", [
    "My password is hunter2", "My wifi code is 4471", "I live at 14 Rainbow Street", "I'm on medication for anxiety",
    "My number is 079 555 1234", "My card ends in 4242", "I owe my cousin 200 dinars", "I was diagnosed with asthma",
    "I voted last week", "My girlfriend is annoyed"])
def test_private_things_are_never_picked_up(tmp_path, said):
    assert private(said)
    m, _ = make(tmp_path)
    hear(m, said)
    assert not m.waiting


def test_a_private_fact_from_the_model_is_dropped(tmp_path):
    m, _ = make(tmp_path, learned(fact("I take medication before padel"), fact("I play padel")))
    hear(m, "I play padel after my morning run")
    m.learn()
    assert texts(m) == ["I play padel"]


@pytest.mark.parametrize("local", ["dictation", "selection", "quiz", "debate", "note_added", "suggestion", "memory", "confirmation"])
def test_words_that_were_not_said_about_himself_are_skipped(tmp_path, local):
    m, _ = make(tmp_path)
    hear(m, "I love long walks on the beach", local=local)
    assert not m.waiting


# ---------- learning ----------
def test_a_fact_is_learned_and_still_there_another_day(tmp_path):
    m, _ = taught(tmp_path, "I play padel on Sundays")
    again = Memory(tmp_path / "memory.json")
    assert texts(again) == ["I play padel on Sundays"] and not again.waiting


def test_what_was_not_learned_from_yet_survives_a_restart(tmp_path):
    m, _ = make(tmp_path)
    hear(m, "I play padel on Sundays")
    assert Memory(tmp_path / "memory.json").waiting[0]["text"] == "I play padel on Sundays"


def test_it_waits_for_the_conversation_to_end_and_never_runs_in_a_game(tmp_path):
    m, clock = make(tmp_path)
    assert not m.due(last_request=0)
    hear(m, "I play padel on Sundays")
    assert not m.due(last_request=clock.now - 10)
    assert m.due(last_request=clock.now - 200)
    assert not m.due(last_request=clock.now - 200, busy=True)


def test_an_invented_fact_is_not_kept(tmp_path):
    m, _ = make(tmp_path, learned(fact("I support Barcelona"), fact("I play padel"), fact("I like tennis", 7)))
    hear(m, "I play padel on Sundays")
    m.learn()
    assert texts(m) == ["I play padel"]


def test_a_changed_fact_takes_the_place_of_the_old_one(tmp_path):
    m, _ = taught(tmp_path, "I play padel on Sundays", "I like short answers")
    m.ask.replies = [learned(fact("I play padel on Tuesdays", 1, replaces="k1"))]
    hear(m, "I've moved my padel to Tuesdays")
    m.learn()
    assert texts(m) == ["I like short answers", "I play padel on Tuesdays"]


def test_a_fact_that_stopped_being_true_goes(tmp_path):
    m, _ = taught(tmp_path, "I play padel on Sundays", "I like short answers")
    m.ask.replies = [learned(gone=[{"id": "k1", "from": 1}, {"id": "k2", "from": 1}])]
    hear(m, "I don't play padel any more")
    m.learn()
    assert texts(m) == ["I like short answers"]  # nothing was said about the other one


def test_the_same_fact_is_kept_once(tmp_path):
    m, _ = taught(tmp_path, "I play padel on Sundays")
    m.ask.replies = [learned(fact("I play padel on Sundays."))]
    hear(m, "I play padel on Sundays, you know")
    m.learn()
    assert texts(m) == ["I play padel on Sundays"]


def test_a_fact_with_an_end_is_dropped_after_it(tmp_path):
    m, clock = make(tmp_path, learned(fact("I'm training for a tournament", until="2027-01-20")))
    hear(m, "I'm training for a tournament until the 20th")
    m.learn()  # the clock starts on 2027-01-15
    assert "tournament" in m.about("")
    clock.now += 7 * 86400
    assert "tournament" not in m.about("") and not m.facts


def test_what_is_in_the_notes_is_not_learned_again(tmp_path):
    m, _ = make(tmp_path, learned(fact("I hate mornings")))
    m.notes.remember("remember that I hate mornings")
    hear(m, "I hate mornings so much")
    m.learn()
    assert "I hate mornings" in m.ask.prompts[0] and not m.facts


def test_a_failed_call_is_tried_again_later_and_then_given_up(tmp_path):
    m, clock = make(tmp_path, RuntimeError("limit"), "not json", RuntimeError("limit"))
    hear(m, "I play padel on Sundays")
    for _ in range(3):
        assert m.due(last_request=0)
        m.learn()
        assert not m.due(last_request=0)
        clock.now += 3 * 3600
    assert not m.waiting


def test_learning_has_a_daily_limit(tmp_path):
    m, clock = make(tmp_path, learned(), learned(), per_day=1)
    hear(m, "I play padel on Sundays")
    m.learn()
    hear(m, "I like tennis too")
    assert not m.due(last_request=0)
    clock.now += 86400
    assert m.due(last_request=0)


def test_a_broken_file_is_set_aside(tmp_path):
    (tmp_path / "memory.json").write_text("{nope", encoding="utf-8")
    m = Memory(tmp_path / "memory.json")
    assert not m.facts and (tmp_path / "memory.json.bad").exists()


# ---------- "what do you know about me?" ----------
@pytest.mark.parametrize("said, heard", [
    ("I'm in grade 12", "You're in grade 12"), ("My dog is called Simba and I walk him", "Your dog is called Simba and you walk him"),
    ("I am tired of what's given to me", "You are tired of what's given to you"), ("I was in London, it's mine", "You were in London, it's yours"),
    ("Omar and I play padel", "Omar and you play padel"), ("I hate it when you call me sir", "You hate it when I call you sir"),
    ("I like your jokes and I like talking to you", "You like my jokes and you like talking to me")])
def test_said_back_to_him(said, heard):
    assert to_you(said) == heard


@pytest.mark.parametrize("asked", ["What do you know about me?", "Hey Jarvis, what do you remember about me", "tell me what you know about me",
                                   "What have you learned about me so far?", "Do you know anything about me?"])
def test_he_says_what_he_knows(tmp_path, asked):
    m, _ = taught(tmp_path, "I play padel on Sundays")
    m.notes.remember("remember that I hate mornings")
    said = m.handle(asked)
    assert "You play padel on Sundays." in said and "You hate mornings." in said
    assert "I play padel on Sundays" not in said


def test_a_long_list_is_said_in_parts(tmp_path):
    m, _ = taught(tmp_path, *[f"I like hobby{w}" for w in "abcdefgh"])
    first = m.handle("what do you know about me")
    assert first.count("You like") == 6 and "2 more" in first
    assert m.card["text"].count("You like") == 8
    assert m.handle("what else?").count("You like") == 2
    assert m.handle("what else?") is None


def test_nothing_known_yet(tmp_path):
    m, _ = make(tmp_path)
    assert "remember that" in m.handle("what do you know about me?")


@pytest.mark.parametrize("asked", ["what do you know about black holes", "what does Omar know about me", "tell me about me and my shadow",
                                   "forget it", "forget the email", "forget about the meeting", "put that back", "remember when we met"])
def test_other_requests_are_left_alone(tmp_path, asked):
    m, _ = taught(tmp_path, "I play padel on Sundays")
    m.moved_on()
    assert m.handle(asked) is None and len(m.facts) == 1


# ---------- forgetting ----------
@pytest.mark.parametrize("asked", ["Forget that I play padel", "forget about padel", "Jarvis, forget what you know about my padel.",
                                   "stop remembering that I play padel", "please forget I play padel on Sundays"])
def test_forgetting_one_thing(tmp_path, asked):
    m, _ = taught(tmp_path, "I play padel on Sundays", "I like short answers")
    said = m.handle(asked)
    assert "you play padel on Sundays" in said and texts(m) == ["I like short answers"]
    assert "padel" not in (tmp_path / "memory.json").read_text(encoding="utf-8")


def test_forget_that_is_about_what_was_just_said(tmp_path):
    m, _ = make(tmp_path)
    hear(m, "I play padel on Sundays")
    assert m.handle("forget that") and not m.waiting


def test_forget_that_takes_back_a_note_just_made(tmp_path):
    m, _ = make(tmp_path)
    m.notes.remember("remember that Lina is my cousin")
    before = m.notes.path.read_text(encoding="utf-8")
    m.notes.remember("remember that Lina is my doubles partner")
    m.noted()
    assert m.handle("actually, forget that")
    assert m.notes.path.read_text(encoding="utf-8") == before


def test_forget_that_much_later_is_not_about_it(tmp_path):
    m, clock = make(tmp_path)
    hear(m, "I play padel on Sundays")
    hear(m, "What's the weather?")
    assert m.handle("forget that") is None and m.waiting


def test_a_fact_in_the_notes_can_be_forgotten(tmp_path):
    m, _ = make(tmp_path)
    m.notes.remember("remember that Lina is my cousin")
    m.notes.remember("remember that I hate mornings")
    assert "you hate mornings" in m.handle("forget that I hate mornings")
    assert "mornings" not in m.notes.text() and "Lina" in m.notes.text()


def test_it_can_be_put_back(tmp_path):
    m, _ = taught(tmp_path, "I play padel on Sundays")
    m.handle("forget that I play padel")
    assert "padel" in m.handle("no, put that back")
    assert texts(m) == ["I play padel on Sundays"]


def test_putting_it_back_keeps_what_was_noted_since(tmp_path):
    m, clock = make(tmp_path)
    for said in ("I play padel on Sundays", "Mr Haddad is my physics teacher", "Mr Haddad is strict"):
        m.notes.remember(f"remember that {said}")
    before = m.notes._raw()
    m.handle("forget that I play padel on Sundays")
    m.notes.remember("remember that Lina is my cousin")
    m.facts.append(Fact("I like tea", clock()))
    assert "padel" in m.handle("put that back")
    assert m.notes._raw().split() == f"{before} # Friends and family - Lina - cousin".split()
    assert texts(m) == ["I like tea"]
    m.handle("forget that Mr Haddad is strict")
    m.notes.remember("remember that Omar is my cousin")
    m.handle("put that back")
    assert "- Mr Haddad - physics teacher; strict\n" in m.notes._raw() and "Omar" in m.notes._raw() and m.notes._raw().count("Haddad") == 1


def test_forgetting_everything_asks_first_and_leaves_the_notes(tmp_path):
    m, _ = taught(tmp_path, "I play padel on Sundays", "I like short answers")
    m.notes.remember("remember that I hate mornings")
    assert m.handle("forget everything you know about me").endswith("?")
    assert len(m.facts) == 2
    assert "Very good" in m.handle("no") and len(m.facts) == 2
    m.handle("wipe your memory")
    m.handle("yes")
    assert not m.facts and "mornings" in m.notes.text()


def test_a_late_yes_wipes_nothing(tmp_path):
    m, clock = taught(tmp_path, "I play padel on Sundays")
    m.handle("forget everything you know about me")
    clock.now += 600
    assert m.handle("yes") is None and m.facts


def test_nothing_learned_after_it_was_forgotten(tmp_path):
    """He says "forget that" while the model is still working on what he said."""
    m, _ = make(tmp_path)
    hear(m, "I play padel on Sundays")

    def meanwhile():
        m.handle("forget that")
        return learned(fact("I play padel on Sundays"))
    m.ask.replies = [meanwhile]
    m.learn()
    assert not m.facts


# ---------- asked to remember ----------
@pytest.mark.parametrize("asked", ["remember that", "Remember this please", "keep that in mind"])
def test_remember_that_keeps_what_was_just_said_for_good(tmp_path, asked):
    m, _ = make(tmp_path)
    hear(m, "I'm allergic to nuts")  # not picked up by itself
    assert not m.waiting
    assert m.handle(asked) and "I'm allergic to nuts" in m.notes.text()


@pytest.mark.parametrize("asked", ["Keep in mind that I hate mornings", "I hate mornings, remember that"])
def test_other_ways_to_say_remember(tmp_path, asked):
    m, _ = make(tmp_path)
    assert m.handle(asked) and "I hate mornings" in m.notes.text()


@pytest.mark.parametrize("asked", ["stop learning things about me", "Stop learning about me.", "don't remember anything about me"])
def test_learning_can_be_switched_off_by_voice(tmp_path, asked):
    m, _ = make(tmp_path)
    assert m.handle(asked)
    hear(m, "I play padel on Sundays")
    assert not m.waiting
    again = Memory(tmp_path / "memory.json", ask=Learner())
    assert not again.learning
    assert again.handle("start learning about me again") and again.learning


# ---------- used by Jarvis ----------
def test_he_makes_no_false_promise_to_keep_private_things(tmp_path):
    m, _ = make(tmp_path)
    assert "are not, unless they say" in m.about("")
    m.handle("stop learning about me")
    assert m.about("") == ""


def test_the_facts_that_matter_come_first_when_there_are_many(tmp_path):
    m, _ = taught(tmp_path, "I play padel on Sundays")
    m.facts += [Fact(f"I like thing{i} and here is why {'x' * 100}", 0.0) for i in range(40)]
    assert "padel" in m.about("when should I book padel?")
    assert len(m.about("when should I book padel?")) < 5000


class Model:
    def __init__(self, reply="Certainly."):
        self.reply, self.prompts = reply, []

    def __call__(self, prompt, **kw):
        self.prompts.append(prompt)
        return self.reply


def jarvis(tmp_path, *facts, reply="Certainly."):
    m, clock = taught(tmp_path, *facts) if facts else make(tmp_path)
    cfg = load_config()
    cfg.router["mode"] = "rules"
    model = Model(reply)
    brain = Brain(cfg, ask=model, actions=ActionRunner(FakePC(), FakeOutlook(), settle_seconds=0), notes=m.notes,
                  cache=ResponseCache())
    brain.use_memory(m)
    return brain, model


def test_answers_know_the_user(tmp_path):
    brain, model = jarvis(tmp_path, "I play padel on Sundays")
    brain.answer("What should I do this weekend?", Decision("chat", "test"))
    assert "I play padel on Sundays" in model.prompts[0]


def test_so_does_the_planner(tmp_path):
    brain, model = jarvis(tmp_path, "I play padel on Sundays", reply='{"say": "Done.", "actions": [], "sign_as": ""}')
    brain.answer("Put my usual game in the calendar", Decision("pc", "test"))
    assert "I play padel on Sundays" in model.prompts[0]


def test_asked_through_the_brain_with_no_model_call(tmp_path):
    brain, model = jarvis(tmp_path, "I play padel on Sundays")
    reply = brain.instant("What do you know about me?")
    assert "You play padel" in reply.text and reply.card and not model.prompts


def test_forgetting_reaches_the_conversation_and_saved_answers(tmp_path):
    brain, model = jarvis(tmp_path, "I play padel on Sundays")
    brain.history.append(("I play padel on Sundays with Omar", "Splendid."))
    brain.history.append(("Hello", "Good day."))
    brain.cache.put("suggest something fun for Sunday", "Padel, naturally.", "chat", "x")
    brain.instant("forget that I play padel")
    assert "padel" not in brain.build_prompt("What do people play?").lower()
    assert "Good day." in brain.build_prompt("x") and brain.cache.get("suggest something fun for Sunday") is None


def test_forget_that_still_cancels_a_waiting_question(tmp_path):
    brain, _ = jarvis(tmp_path)
    brain.memory.after({"text": "I play padel on Sundays", "route": "chat", "reply": "Good."})
    brain.actions.awaiting, brain.actions.pending = lambda: True, types.SimpleNamespace(parked=False, sending=False, question="", about="", lightly="")
    brain.actions.answer_pending = lambda text: "Cancelled."
    assert brain.instant("forget that").text == "Cancelled." and brain.memory.waiting


def test_a_note_made_by_voice_can_be_taken_back_through_the_brain(tmp_path):
    brain, _ = jarvis(tmp_path)
    brain.instant("remember that I hate mornings")
    assert "mornings" in brain.notes.text()
    brain.instant("forget that")
    assert "mornings" not in brain.notes.text()


def test_made_from_the_config(tmp_path):
    cfg = load_config()
    cfg.codex["workspace"] = str(tmp_path)
    assert make_memory(cfg, None).path == tmp_path / ".jarvis_memory.json"
    cfg.raw.pop("memory", None)
    assert make_memory(cfg, None)
    cfg.raw["memory"] = {"enabled": False}
    assert make_memory(cfg, None) is None


def test_every_exchange_reaches_it(tmp_path):
    from jarvis.main import respond

    brain, _ = jarvis(tmp_path)
    speaker = types.SimpleNamespace(say=lambda t: None, last_interrupted=False)
    respond(brain, speaker, "I play padel on Sundays", source="typed")
    assert brain.memory.waiting[0]["text"] == "I play padel on Sundays"
