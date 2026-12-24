"""Spoken debates: starting one, arguing back, everything else said meanwhile, and the verdict."""
import json
import types

import pytest
from test_actions import FakeOutlook, FakePC
from test_quiz import Model, a_round, q, say
from test_repeating import act, plan, respond

from jarvis.actions import ActionRunner
from jarvis.brain import Brain
from jarvis.codex_backend import CodexError
from jarvis.config import load_config
from jarvis.debate import Debate, make_debate
from jarvis.personality import normalize
from jarvis.stream import SpeechStream


def jarvis(*replies, section=None):
    cfg = load_config()
    cfg.router["mode"] = "rules"
    if section is not None:
        cfg.raw["debate"] = section
    model = Model(*replies)
    return Brain(cfg, ask=model, actions=ActionRunner(FakePC(), FakeOutlook(), settle_seconds=0)), model


def verdict(*points, say="The cruelty point held up. Now define cruelty."):
    return json.dumps({"topic": "banning zoos", "points": [{"point": p, "result": r, "why": w} for p, r, w in points],
                       "stronger": "Define cruelty first.", "say": say})


def underway(*replies):
    brain, model = jarvis("Then who would save the oryx?", *replies)
    assert say(brain, "Argue with me, I think zoos are cruel") == "Then who would save the oryx?" and brain.debating()
    return brain, model


# ---------- asking for one ----------
@pytest.mark.parametrize("said", [
    "Argue with me about zoos", "Hey Jarvis, argue with me about that.", "Argue with me", "Debate me on whether art needs an audience", "Let's debate about school uniforms", "Let's have a debate about nuclear power",
    "Can we debate whether maths is discovered or invented?", "Play devil's advocate", "play devil's advocate on my view that Macbeth is a victim", "Take the other side on homework",
    "Poke holes in my argument that knowledge needs evidence", "Challenge my view that history is written by the winners", "Test my arguments", "I want to have a debate with you about zoos",
    "Homework should be banned. Prove me wrong.", "Pineapple belongs on pizza, change my mind", "Prove me wrong, zoos are cruel", "I think zoos are cruel. So, argue with me please.",
    "You argue for school uniforms and I'll argue against them", "Jarvis, could you argue against me"])
def test_a_debate_is_recognised(said):
    assert Debate.starts(said)


@pytest.mark.parametrize("said", [
    "Don't argue with me", "Stop arguing with me", "My mum keeps arguing with me", "I have a debate tomorrow", "Help me prepare for my debate", "What's a debate?", "Remind me to argue with Omar",
    "Message Omar on WhatsApp, prove me wrong", "Email Sara that zoos are cruel, change my mind", "Poke holes in my essay", "What did they argue about?", "Open the debate document", "How do I play devil's advocate?",
    "Write an argument about zoos", "Quiz me on arguments"])
def test_other_things_are_not(said):
    assert not Debate.starts(said)


def test_with_no_view_he_asks_for_one():
    brain, model = jarvis("Says who?")
    assert say(brain, "Argue with me") == "Gladly, sir. I'll take the other side. What's your view?" and not model.prompts
    assert say(brain, "I think homework should be banned") == "Says who?" and brain.debating()
    assert "homework should be banned" in model.prompts[0] and "You asked what they want to debate" in model.prompts[0]


def test_or_drops_it():
    brain, model = jarvis("Certainly.")
    say(brain, "Argue with me")
    assert say(brain, "No thanks") == "Very good, sir."
    say(brain, "Argue with me")
    assert say(brain, "nothing") == "Very good, sir. Another time." and not model.prompts
    assert not brain.debate.wants("zoos are cruel")


def test_about_that_uses_the_conversation():
    brain, model = jarvis("But is it?")
    brain.history.append(("Is art subjective?", "Largely, sir."))
    say(brain, "Argue with me about that")
    assert "Is art subjective?" in model.prompts[0] and "Largely, sir." in model.prompts[0]


# ---------- arguing ----------
def test_a_back_and_forth():
    brain, model = underway("Fair, but wild is not safe.", "Which ones?")
    assert say(brain, "Reserves can save them") == "Fair, but wild is not safe."
    assert say(brain, "No, they can't in a cage") == "Which ones?"
    assert "Them: Reserves can save them\nYou: Fair, but wild is not safe." in model.prompts[2] and "Then who would save the oryx?" in model.prompts[2]
    assert brain.history[-1] == ("No, they can't in a cage", "Which ones?")


@pytest.mark.parametrize("said", [
    "Nope.", "That's fine", "But stop the music and the crowd still remembers it", "Because the time is what matters", "Remember that animals feel pain", "Open borders would ruin that",
    "You said it yourself, set a price and people will pay it", "The weather in a cage is always the same", "Every day at school people learn nothing", "that's wrong", "Yes", "Undo that and nature recovers",
    "People should open their eyes and look at what their own notes say about the past, and then decide who was right all along"])
def test_a_point_is_never_taken_for_a_request(said):
    brain, model = underway("Is it?")
    assert say(brain, said) == "Is it?" and len(model.prompts) == 2


def test_small_jobs_need_no_model_and_lead_back():
    brain, model = underway()
    assert say(brain, "Pause the music").endswith("Back to our debate. Your move.") and len(model.prompts) == 1
    assert say(brain, "Turn it down a bit").endswith("Your move.") and len(model.prompts) == 1
    assert say(brain, "What's the time?").endswith("Back to our debate. Your move.") and brain.debating()


def test_something_else_is_done_and_then_he_goes_back():
    brain, model = underway("[[aside]]", "Canberra, sir.", "Then why?")
    assert say(brain, "What's the capital of Australia?") == "Canberra, sir. Back to our debate. Your move."
    assert "this is an aside" in model.prompts[2]
    assert say(brain, "Because they are born there") == "Then why?"
    assert "Canberra" not in model.prompts[3] and "capital" not in model.prompts[3]


def test_a_job_in_the_middle_is_planned_and_done_once():
    brain, model = underway("[[aside]]", plan(act("open_app", target="notepad"), say="Opening Notepad."))
    said = say(brain, "Could you get Notepad up for me")
    assert said.count("Back to our debate") == 1 and "Notepad" in said


def test_his_question_about_an_email_comes_first():
    brain, model = underway()
    brain.actions.awaiting = lambda: True
    brain.actions.pending = types.SimpleNamespace(parked=False)
    assert not brain._debate_turn("no, that's wrong") and brain._debate_turn("argue with me about zoos")


def test_time_to_think():
    brain, model = underway()
    assert say(brain, "Wait, let me think") == "Take your time, sir." and brain.debating() and len(model.prompts) == 1


def test_a_failed_call_changes_nothing():
    brain, model = underway(CodexError("no", "other"), "Are they?")
    with pytest.raises(CodexError):
        say(brain, "Reserves can save them")
    assert len(brain.debate.turns) == 1 and brain.debating()
    assert say(brain, "Reserves can save them") == "Are they?" and len(brain.debate.turns) == 2


# ---------- stopping and going on ----------
@pytest.mark.parametrize("said", ["Stop", "That's all", "Never mind", "That's enough"])
def test_stop_leaves_it_for_later(said):
    brain, model = underway("Is it?", "Paris.", "Go on then.")
    say(brain, "But cages are cruel")
    assert say(brain, said) == "Very good, sir. Say who won for my verdict, or carry on with the debate." and not brain.debating()
    assert say(brain, "What's the capital of France?") == "Paris." and "aside" not in model.prompts[2]
    assert say(brain, "Carry on with the debate") == "Where were we? Is it?" and brain.debating()
    assert say(brain, "Yes it is") == "Go on then."


def test_shutting_him_down_still_works():
    brain, _ = underway()
    assert brain.command("Jarvis, shut down") == brain.command("goodbye") == "quit" and brain.command("stop") == "stop"
    assert brain.command("nope") is None and brain.command("wait") is None


def test_an_old_debate_does_not_take_what_is_said(monkeypatch):
    brain, model = underway("Certainly.")
    brain.debate._last -= 601
    assert not brain.debating() and not brain.quizzing() and brain.debate.on_hold
    assert "Where were we?" in say(brain, "carry on")
    brain.debate._last -= 3601
    assert not brain.debate.handle("carry on") and brain.debate.handle("carry on with the debate")


def test_a_quiz_and_a_debate_take_turns():
    brain, model = underway(a_round(q(1), q(2)), "Says who?")
    assert "Question 1?" in say(brain, "Quiz me on chemistry")
    assert brain.quiz.asking and not brain.debating()
    assert say(brain, "Argue with me about zoos") == "Says who?"
    assert brain.debating() and not brain.quiz.asking and brain.quiz.on_hold


# ---------- the verdict ----------
@pytest.mark.parametrize("said", ["Who won?", "Okay, which of my arguments held up?", "Let's end the debate", "You win", "I'm done arguing", "What's the verdict, Jarvis?", "Let's wrap it up", "How did I do?", "Right, tell me honestly, how did I do there", "I'm done arguing with you"])
def test_the_verdict(said):
    brain, model = underway("Is it?", verdict(("Cages are cruel", "held", "Never | answered"), ("Everyone agrees", "fell", "Appeal to popularity")))
    say(brain, "But cages are cruel")
    assert say(brain, said) == "The cruelty point held up. Now define cruelty."
    assert "Them: But cages are cruel" in model.prompts[-1]
    card = brain.debate.card
    assert card["title"] == "Debate: banning zoos" and "| Cages are cruel | Held up | Never / answered |" in card["text"]
    assert "| Everyone agrees | Didn't | Appeal to popularity |" in card["text"] and "**To make it stronger:** Define cruelty first." in card["text"]
    assert not brain.debating() and not brain.debate.on_hold and "Everyone agrees" in brain.debate.about()


def test_the_model_notices_that_they_want_to_end_it():
    brain, model = underway("Is it?", "[[verdict]]", verdict(("Cages are cruel", "held", "Yes")))
    say(brain, "But cages are cruel")
    assert say(brain, "Right, be honest, was any of that good").startswith("The cruelty point") and not brain.debating()


def test_nothing_to_judge_yet():
    brain, model = underway()
    assert "nothing to judge" in say(brain, "Who won?") and len(model.prompts) == 1 and not brain.debate.turns


def test_a_verdict_that_makes_no_sense_can_be_asked_for_again():
    brain, model = underway("Is it?", "sorry", verdict(("Cages are cruel", "held", "Yes"), say=""))
    say(brain, "But cages are cruel")
    assert "Ask me who won again" in say(brain, "Who won?")
    assert say(brain, "Who won?") == "What held up: Cages are cruel."


def test_who_won_is_about_the_match_when_there_was_no_debate():
    brain, model = jarvis("Real Madrid, sir.")
    assert say(brain, "Who won?") == "Real Madrid, sir."


# ---------- the rest ----------
def test_he_is_heard_while_he_is_still_writing():
    brain, _ = underway()
    brain.services.can_stream = lambda r: True
    assert brain.can_stream(brain.local_route("But cages are cruel"))
    assert not brain.can_stream(brain.local_route("quiz me on chemistry"))
    say_ = Debate({}).turns
    brain.debate.turns.append(("a", "b"))
    assert say_ == [] and not brain.can_stream(brain.local_route("who won?"))


def test_the_marks_are_never_read_out():
    s = SpeechStream()
    for piece in ("[[as", "ide]]"):
        s.feed(piece)
    s.close()
    assert not s.spoken


def test_the_whole_exchange(tmp_path):
    brain, model = underway("Is it really so? Name one.")
    said, entry = respond(brain, "But cages are cruel to animals")
    assert said[-1] == "Is it really so? Name one." and entry["local"] == entry["route"] == "debate"


def test_ultron_debates_as_himself():
    brain, model = jarvis("Pathetic.")
    brain.cast.who = "ultron"
    say(brain, "Argue with me about zoos")
    assert "Ultron" in model.prompts[0]


def test_settings():
    cfg = load_config()
    d = make_debate(cfg)
    assert d.route.claude_model == "fable" and d.judging.claude_model == "fable" and d.judging.effort == "medium"
    del cfg.raw["debate"]
    old = make_debate(cfg)
    assert vars(old.route) == vars(d.route) and vars(old.judging) == vars(d.judging)
    brain, model = jarvis("Certainly.", section={"enabled": False})
    assert brain.debate is None and not brain.debating() and say(brain, "Argue with me about zoos") == "Certainly."


def test_a_point_starts_with_what_people_say():
    d = Debate({})
    d.turns, d._last = [("a", "b")], __import__("time").time()
    assert d.is_point("you're assuming that") and not d.is_point("could you open Spotify") and normalize("You're") == "you're"
