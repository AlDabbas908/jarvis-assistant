"""Spoken quizzes: setting one, marking answers, weak topics, and everything else said meanwhile."""
import json
import re
import zipfile

import pytest
from test_actions import FakeOutlook, FakePC
from test_repeating import act, email, plan, respond

from jarvis import main as jmain
from jarvis import quiz as mod
from jarvis.actions import ActionRunner
from jarvis.brain import Brain
from jarvis.codex_backend import CodexError
from jarvis.config import load_config
from jarvis.quiz import RIGHT, Quiz, Record, how_many, key
from jarvis.revision_notes import RevisionNotes


def q(n, topic="bonding", **kw):
    return {"subject": "Chemistry", "topic": topic, "question": f"Question {n}?", "answer": f"Answer {n}", "accept": [f"reply {n}"],
            "why": f"Because {n}.", "hint": f"Hint {n}.", **kw}


def a_round(*questions, title="Chemistry", problem=""):
    return json.dumps({"title": title, "problem": problem, "questions": list(questions)})


def mark(verdict, say=""):
    return json.dumps({"verdict": verdict, "say": say})


class Model:
    """Gives the replies in order (an exception is raised) and keeps the prompts."""

    def __init__(self, *replies):
        self.replies, self.prompts = list(replies), []

    def __call__(self, prompt, *a, **kw):
        self.prompts.append(prompt)
        r = self.replies.pop(0)
        if isinstance(r, Exception):
            raise r
        return r


def jarvis(tmp_path, *replies, section=None):
    cfg = load_config()
    cfg.router["mode"] = "rules"
    if section is not None:
        cfg.raw["quiz"] = section
    model = Model(*replies)
    brain = Brain(cfg, ask=model, actions=ActionRunner(FakePC(), FakeOutlook(), settle_seconds=0))
    if brain.quiz:
        brain.quiz.record = Record(tmp_path / "quiz.json")
    return brain, model


def say(brain, text):
    """As main.py does it, without the voice."""
    if brain.command(text) in ("stop", "end"):
        return brain.cancel_pending() or ""
    quick = brain.instant(text)
    return quick.text if quick else brain.answer(text, brain.local_route(text) or brain.route(text)).text


# ---------- asking for one ----------
@pytest.mark.parametrize("said", [
    "Quiz me on chemistry.", "Hey Jarvis, quiz me", "Can you quiz me on that?", "Okay so um quiz me on acids and bases",
    "test me on the causes of World War One", "Give me a quick quiz on biology", "ask me ten questions about supply and demand",
    "Let's do a quiz on physics", "throw some questions at me about cells", "ask me five hard questions on macroeconomics",
    "Quiz me from my notes on bonding", "quiz me on my weak topics", "start a quiz about photosynthesis"])
def test_a_quiz_is_recognised(said):
    assert Quiz.starts(said)


@pytest.mark.parametrize("said", [
    "How do I make a quiz in Google Forms?", "Remind me to quiz Omar", "Don't quiz me", "I have a quiz tomorrow", "test my microphone",
    "Email Sam a quiz about bonding", "ask Omar a question about padel", "What's a quiz?", "test me", "I failed my quiz on physics",
    "quiz me tomorrow on physics", "when I say study time, quiz me on physics", "open Quizlet"])
def test_other_things_are_not(said):
    assert not Quiz.starts(said)


@pytest.mark.parametrize("said,n", [
    ("quiz me on chemistry", 5), ("ask me ten questions on it", 10), ("quiz me on it, one question", 1), ("ask me 3 hard questions on it", 3),
    ("give me a quick quiz on it", 3), ("ask me 500 questions on it", 20), ("quiz me on world war one", 5),
    ("give me a ten question quiz on it", 10), ("give me another 5 questions on it", 5), ("ask me a few questions on it", 5), ("ask me a hard question on it", 1)])
def test_how_many(said, n):
    assert how_many(said) == n


@pytest.mark.parametrize("said,is_", [("Um, I think it's the mitochondria.", "mitochondria"), ("Sodium", "sodium"), ("The", "the"),
                                      ("It's not ionic", "not ionic"), ("a", "a")])
def test_the_run_up_to_an_answer_is_dropped(said, is_):
    assert key(said) == is_


# ---------- a whole round ----------
def test_a_round_from_start_to_finish(tmp_path):
    brain, model = jarvis(tmp_path, a_round(q(1), q(2, "energetics"), q(3), q(4)), mark("wrong", "Not quite, it's answer two."),
                          mark("partly", "Half of it."))
    said = say(brain, "Quiz me on chemistry")
    assert said == "Chemistry, 4 questions. First: Question 1?"
    assert "Chemistry" in brain.quiz.card["title"] and "Answer" not in brain.quiz.card["text"]
    assert re.match(rf"({'|'.join(re.escape(r.split(',')[0].rstrip('.')) for r in RIGHT)}).*Question 2\?$", say(brain, "Um, I think it's answer 1."))
    assert len(model.prompts) == 1  # word for word right: marked on the PC
    assert say(brain, "the mitochondria").startswith("Not quite, it's answer two. ")
    assert "Last one: Question 4?" in say(brain, "Sort of")
    said = say(brain, "I don't know")
    assert said == "The answer: Answer 4. Because 4. That's 1 and a half out of 4. Energetics and bonding will be back in your quizzes from tomorrow. Another round?"
    assert "| Question 2? | Answer 2 | Missed |" in brain.quiz.card["text"]
    assert not brain.quizzing()


def test_the_marking_prompt_has_what_it_takes(tmp_path):
    brain, model = jarvis(tmp_path, a_round(q(1), q(2)), mark("right"))
    say(brain, "Quiz me on chemistry")
    say(brain, "the first thing")
    p = model.prompts[-1]
    assert "Question 1?" in p and "Answer 1" in p and "reply 1" in p and '"the first thing"' in p


def test_another_round(tmp_path):
    brain, model = jarvis(tmp_path, a_round(q(1)), a_round(q(2)), a_round(q(3)))
    say(brain, "ask me one question on chemistry")
    say(brain, "answer 1")
    assert say(brain, "Yes, but harder") == "Chemistry, 1 question. Question 2?"
    assert "one question on chemistry" in model.prompts[-1] and "harder" in model.prompts[-1] and "- Question 1?" in model.prompts[-1]
    say(brain, "answer 2")
    assert say(brain, "go again").endswith("Question 3?")
    assert model.prompts[-1].count("another round") == 1  # they don't pile up
    say(brain, "answer 3")
    assert say(brain, "no thanks") == "Very good, sir."
    assert not brain.quiz.wants("yes")


def test_quiz_me_on_nothing_asks_what(tmp_path):
    brain, model = jarvis(tmp_path, a_round(q(1)))
    assert say(brain, "Quiz me") == "On what, sir?"
    assert say(brain, "Chemistry").endswith("Question 1?")


def test_when_there_is_nothing_to_ask(tmp_path):
    brain, _ = jarvis(tmp_path, a_round(problem="I'm not sure what you'd like."), "nonsense")
    assert say(brain, "quiz me on that") == "I'm not sure what you'd like."
    assert "couldn't put a quiz together" in say(brain, "quiz me on chemistry")
    assert not brain.quizzing()


# ---------- during a question ----------
def started(tmp_path, *replies, n=3):
    brain, model = jarvis(tmp_path, a_round(*[q(i) for i in range(1, n + 1)]), *replies)
    say(brain, "Quiz me on chemistry")
    return brain, model


def test_help_without_a_model(tmp_path):
    brain, model = started(tmp_path)
    assert say(brain, "Give me a hint") == "Hint 1."
    assert say(brain, "Can you repeat the question?") == "Question 1?"
    assert say(brain, "Wait, let me think") == "Take your time, sir."
    assert say(brain, "Hold on a second") == "Take your time, sir."
    assert say(brain, "What's my score?") == "Nothing marked yet. Question 1?"
    assert say(brain, "Skip this one").startswith("The answer: Answer 1. Because 1. ")
    assert say(brain, "what's my score") == "0 out of 1 so far. Question 2?"
    assert len(model.prompts) == 1


@pytest.mark.parametrize("said", ["Stop the quiz", "stop", "that's all", "I'm done with the quiz", "no more questions",
                                  "nah I'm done with the quiz"])
def test_stopping_and_carrying_on(tmp_path, said):
    brain, _ = started(tmp_path)
    say(brain, "answer 1")
    assert say(brain, said) == "Very good, sir. You're on 1 out of 1. Say carry on with the quiz when you're ready."
    assert not brain.quizzing() and not brain.quiz.wants("sodium")
    assert "Question 2?" in say(brain, "Carry on with the quiz")
    assert "Question 3?" in say(brain, "answer 2")


@pytest.mark.parametrize("said", ["sleep", "Switch off", "silence"])
def test_a_one_word_answer_does_not_switch_him_off(tmp_path, said):
    brain, _ = started(tmp_path)
    assert brain.command(said) is None
    assert brain.command("Jarvis, shut down") == brain.command("goodbye") == "quit"


def test_something_else_is_done_and_the_question_asked_again(tmp_path):
    brain, model = started(tmp_path, mark("other"), mark("other"), "Because of its electrons.")
    assert say(brain, "Open Spotify").endswith("Back to the quiz: Question 1?")
    assert ("open", "Spotify") in [c[:2] for c in brain.actions.pc.calls] or brain.actions.pc.calls
    assert say(brain, "Why is sodium so reactive?") == "Because of its electrons. Back to the quiz: Question 1?"
    assert brain.history[-1][1].endswith("Question 1?")
    assert brain.quiz.marks == []
    assert "Question 2?" in say(brain, "answer 1")


def test_a_yes_to_another_question_is_not_marked(tmp_path):
    brain, model = started(tmp_path, mark("other"), plan(email()))
    said = say(brain, "Send an email to Abbas Hourani saying well done")
    assert "Back to the quiz" not in said and brain.actions.awaiting()
    assert "Sent" in say(brain, "Yes, send it")
    assert len(model.prompts) == 3 and brain.quiz.marks == []
    assert "Question 2?" in say(brain, "answer 1")


def test_misheard_and_put_right(tmp_path):
    brain, _ = started(tmp_path, mark("wrong", "No, it's answer one."), mark("previous_was_right", "My mistake."))
    say(brain, "and sir won")
    assert brain.quiz.record.weak()
    assert say(brain, "No, I said answer one") == "My mistake. Question 2?"
    assert brain.quiz.marks == [1.0] and not brain.quiz.record.weak()


def test_unclear_and_odd_replies(tmp_path):
    brain, _ = started(tmp_path, mark("unclear"), mark("hint", "Think of salt."), mark("wrong"), mark("right"))
    assert say(brain, "is it the").endswith("Question 1?")
    assert say(brain, "help me out here") == "Think of salt."
    assert say(brain, "chlorine").startswith("Not quite. The answer: Answer 1. ")
    assert "Question 3?" in say(brain, "the second")


def test_a_failed_call_changes_nothing_and_try_again_works(tmp_path):
    brain, _ = jarvis(tmp_path, CodexError("down"), a_round(q(1), q(2)), CodexError("down"), mark("right", "Yes."))
    _, sp = respond(brain, "Quiz me on chemistry"), None
    assert not brain.quizzing()
    respond(brain, "try again")
    assert brain.quizzing()
    respond(brain, "the first")
    assert brain.quiz.marks == []
    respond(brain, "try again")
    assert brain.quiz.marks == [1.0]


def test_stopping_in_other_words(tmp_path):
    brain, _ = started(tmp_path, mark("stop"))
    assert "Say carry on" in say(brain, "right I've had it with this let's leave it there")
    assert not brain.quizzing()


@pytest.mark.parametrize("verdict,said,heard", [
    ("wrong", "The ions are free to move, sir.", "Not quite. The ions are free to move, sir."), ("wrong", "I'm afraid not, sir.", "I'm afraid not, sir."),
    ("partly", "You left out the charge.", "Partly right. You left out the charge."), ("partly", "Right idea, but no charge.", "Right idea, but no charge.")])
def test_the_mark_is_always_plain(tmp_path, verdict, said, heard):
    brain, _ = started(tmp_path, mark(verdict, said))
    assert say(brain, "a purple elephant").startswith(heard)


def test_why_is_about_the_question_before(tmp_path):
    brain, model = started(tmp_path, mark("other"), "Because of the charge.")
    say(brain, "answer 1")
    say(brain, "Why is that?")
    p = model.prompts[-1]
    assert 'marked on: "Question 1?" (answer: Answer 1)' in p and 'yet to answer this one: "Question 2?"' in p and "Answer 2" not in p


def test_a_job_handed_on_by_the_chat_model_comes_back_to_the_quiz(tmp_path):
    brain, model = started(tmp_path, mark("other"), "[[do]]", plan(act("volume", "mute"), say="Muted, sir."))
    said, entry = respond(brain, "silence the thing for me")
    assert said[-1] == "Muted, sir. Back to the quiz: Question 1?" and entry["handed_over"]
    assert "yet to answer this one" in model.prompts[-1] and brain.quiz.at == 0


def test_the_chat_model_leaves_the_quiz_alone(tmp_path):
    brain, model = started(tmp_path, mark("other"), "Its electrons.", "Paris.")
    say(brain, "Why is sodium so reactive?")
    assert "this is an aside" in model.prompts[-1]
    say(brain, "stop the quiz")
    say(brain, "What's the capital of France?")
    assert "is paused. Don't bring it up" in model.prompts[-1]


def test_left_alone_it_lets_go(tmp_path, monkeypatch):
    brain, _ = started(tmp_path)
    now = mod.time.time()
    monkeypatch.setattr(mod.time, "time", lambda: now + mod.OPEN_SECONDS + 1)
    assert not brain.quizzing() and not brain.quiz.wants("what's the capital of France")
    assert "Question 1?" in say(brain, "continue the quiz")


def test_ask_claude_to_quiz_me(tmp_path):
    brain, _ = jarvis(tmp_path, a_round(q(1)))
    from jarvis.services import asked_for

    assert asked_for("Ask Claude to quiz me on chemistry") == ("Claude", "quiz me on chemistry")
    assert brain.local_route("quiz me on chemistry").route == "quiz"


def test_on_without_a_section_and_can_be_off(tmp_path):
    brain, _ = jarvis(tmp_path, section={})
    assert brain.quiz.route.model and brain.quiz.route.claude_model == "opus"
    cfg = load_config()
    del cfg.raw["quiz"]
    assert mod.make_quiz(cfg)
    brain, _ = jarvis(tmp_path, "Certainly.", section={"enabled": False})
    assert brain.quiz is None and not brain.quizzing()
    assert say(brain, "quiz me on chemistry") == "Certainly."


# ---------- weak topics ----------
def test_a_weak_topic_comes_back_until_right_twice(tmp_path):
    r = Record(tmp_path / "r.json")
    r.add(q(1), 0)
    assert [w[1] for w in r.weak()] == ["bonding"] and r.weak("chemistry") and not r.weak("biology")
    r = Record(tmp_path / "r.json")  # kept between runs
    r.add(q(2, "Bonding"), 1)
    assert r.weak()[0][2]["missed"] == ["Question 1?"]
    r.add(q(3), 1)
    assert not r.weak() and list(r.topics["Chemistry"]) == ["bonding"]


def test_weak_topics_reach_the_next_quiz(tmp_path):
    brain, model = started(tmp_path, a_round(q(9)), n=1)
    assert "no weak topics" in say(jarvis(tmp_path / "new")[0], "quiz me on my weak topics")
    say(brain, "no idea")
    assert say(brain, "What are my weak topics?").startswith("Bonding.")
    say(brain, "Quiz me on my weak topics")
    assert "ask only about these" in model.prompts[-1] and "- Chemistry: bonding (missed: Question 1?)" in model.prompts[-1]


def test_a_damaged_record_is_no_trouble(tmp_path):
    (tmp_path / "r.json").write_text('{"topics": []}')
    r = Record(tmp_path / "r.json")
    r.add(q(1), 0)
    assert r.weak()


# ---------- revision notes ----------
def notes_folder(tmp_path):
    chem = tmp_path / "Vault" / "Chemistry HL"
    (chem / ".obsidian").mkdir(parents=True)
    (tmp_path / "Vault" / "Economics").mkdir()
    (chem / ".obsidian" / "x.md").write_text("ionic bonding secret " * 20)
    (chem / "Bonding.md").write_text("---\ntags: [x]\n---\n# Ionic\nIonic bonding is the attraction between oppositely charged [[Ions|ions]] in a lattice. ![[pic.png]]\n")
    (tmp_path / "Vault" / "Economics" / "Trade.md").write_text("Tariffs raise the domestic price and reduce the quantity of imports demanded.")
    with zipfile.ZipFile(chem / "Acids.docx", "w") as z:
        z.writestr("word/document.xml", '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body><w:p><w:r>'
                   '<w:t>A Bronsted acid is a proton donor, and a Bronsted base is a proton acceptor.</w:t></w:r></w:p></w:body></w:document>')
    (chem / "Broken.docx").write_bytes(b"not a zip")
    (chem / "Metals.txt").write_text("Metallic bonding is a lattice of cations in a sea of delocalised electrons.", encoding="utf-16")  # as Notepad can
    return tmp_path / "Vault"


def test_finding_passages(tmp_path):
    notes = RevisionNotes([notes_folder(tmp_path)])
    found = notes.find("Quiz me on ionic bonding from my notes")
    assert "oppositely charged ions in a lattice" in found and "secret" not in found and "tags" not in found and "pic.png" not in found
    assert "Tariffs" not in found
    assert "proton donor" in notes.find("quiz me on chemistry") and "Ionic" in notes.find("quiz me on chemistry")  # by the folder's name
    assert "proton donor" in notes.find("five questions about acids") and "sea of delocalised" in notes.find("quiz me on metallic bonding")
    assert notes.find("quiz me on the French Revolution") == notes.find("quiz me") == ""
    assert RevisionNotes([tmp_path / "missing"]).find("quiz me on chemistry") == ""


def test_a_quiz_from_notes_says_so(tmp_path):
    brain, model = jarvis(tmp_path, a_round(q(1)), a_round(q(2)), a_round(q(3)))
    assert "haven't been given a notes folder" in say(brain, "quiz me on bonding from my notes")
    brain.quiz.notes = RevisionNotes([notes_folder(tmp_path)])
    assert say(brain, "quiz me on bonding").startswith("Chemistry, 1 question, from your notes. ")
    assert "oppositely charged" in model.prompts[-1]
    assert "found nothing on that in your notes" in say(brain, "quiz me on the French Revolution from my notes")


# ---------- said aloud, start to finish ----------
def test_through_the_main_loop(tmp_path):
    brain, _ = jarvis(tmp_path, a_round(q(1), q(2)))
    respond(brain, "Quiz me on chemistry")
    assert brain.quizzing()
    respond(brain, "answer 1")
    assert brain.quiz.marks == [1.0]


def test_a_quiz_started_after_which_file_still_hears_its_answers(tmp_path):
    from datetime import datetime

    from jarvis.files import Files

    brain, _ = jarvis(tmp_path, a_round(q(1), q(2)))
    brain.files = Files.__new__(Files)
    brain.files._choices, brain.files._asked_at, brain.files.now = ["a", "b"], datetime.now(), datetime.now  # "Which one?"
    brain.files.handle = lambda *a, **k: None
    say(brain, "Quiz me on chemistry")
    assert say(brain, "Skip this one").startswith("The answer: Answer 1.")


def test_cancel_stops_the_quiz_when_an_email_only_waits_for_send_it(tmp_path):
    from jarvis.actions import Action, Plan

    brain, _ = jarvis(tmp_path, a_round(q(1), q(2)))
    brain.actions.run(Plan(actions=[Action("email_draft", to="Ahmed", subject="x", text="y")]))
    brain.actions.pending.parked = True  # he talked about something else
    say(brain, "quiz me on chemistry")
    assert brain.quizzing()
    assert say(brain, "cancel") and not brain.quizzing()
    assert brain.actions.awaiting()  # the email still waits
