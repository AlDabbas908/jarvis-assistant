"""IAs by voice: which files are the user's, where each one is, opening one with a session, and having it read."""
import json
import os
import threading
import zipfile
from datetime import datetime, timedelta

import pytest
from test_actions import FakeOutlook, FakePC
from test_ready_made import COURSES, FakeBrowser, with_site

from jarvis.actions import ActionRunner
from jarvis.brain import Brain
from jarvis.config import load_config
from jarvis.files import Files, Index
from jarvis.focus import Focus
from jarvis.ia import SCHEMA, Dates, IAs, comments_in, is_name_of, make_ias, subject_said, understand
from jarvis.reminders import Reminders
from jarvis.toddle import Toddle

NOW = datetime.now().replace(hour=12, minute=0, second=0, microsecond=0)
W = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'


def put(root, name, days=0, text="My draft so far.", comments=()):
    """A file changed `days` ago. A .docx is a real one."""
    p = root / name
    p.parent.mkdir(parents=True, exist_ok=True)
    if p.suffix == ".docx":
        with zipfile.ZipFile(p, "w") as z:
            z.writestr("word/document.xml", f"<w:document {W}><w:body><w:p><w:r><w:t>{text}</w:t></w:r></w:p></w:body></w:document>")
            if comments:
                z.writestr("word/comments.xml", f"<w:comments {W}>" + "".join(
                    f'<w:comment w:author="{who}"><w:p><w:r><w:t>{what}</w:t></w:r></w:p></w:comment>' for who, what in comments) + "</w:comments>")
    else:
        p.write_text(text, encoding="utf-8")
    at = (NOW - timedelta(days=days)).timestamp()
    os.utime(p, (at, at))
    return p


def helper(tmp_path, dates=None, courses=COURSES, focus=True):
    opened = []
    files = Files(Index([tmp_path / "pc"], fresh_seconds=0), opened.append, opened.append, now=lambda: NOW)
    reminders = Reminders(None, now=lambda: NOW)
    ias = IAs(files, Focus(None, reminders, now=lambda: NOW, game=lambda: None) if focus else None, lambda: courses,
              (lambda: dates) if dates is not None else None, path=tmp_path / "ias.json", names=["Mohammed"], now=lambda: NOW)
    return ias, opened


def due(title, subject, days):
    return {"title": title, "subject": subject, "when": NOW + timedelta(days=days)}


# ---------- what was said ----------
@pytest.mark.parametrize("said, meant", [
    ("How are my IAs going?", ("all", "")), ("Jarvis, what IAs do I have left?", ("all", "")), ("which IA should I work on first?", ("all", "")),
    ("When are my IAs due?", ("all", "")), ("Give me an update on my IAs", ("all", "")), ("what are my IA deadlines", ("all", "")),
    ("Let's work on my economics IA.", ("work", "economics")), ("let's start the econ IA", ("work", "econ")), ("I want to work on my physics I.A.", ("work", "physics")),
    ("let's work on my maths i a now", ("work", "maths")), ("continue my computer science IA", ("work", "computer science")), ("let's do my maths exploration", ("work", "maths")),
    ("What's next for my economics IA?", ("next", "economics")), ("what should I do next on my physics IA", ("next", "physics")), ("how's my maths IA going", ("next", "maths")),
    ("what stage is my physics IA at?", ("next", "physics")), ("give me feedback on my econ IA", ("next", "econ")), ("What's missing from my CS IA?", ("next", "cs")),
    ("what does my economics IA still need", ("next", "economics")), ("what's next for my IA", ("next", "")), ("check my physics IA for me", ("next", "physics")),
    ("When is my economics IA due?", ("due", "economics")), ("how long do I have for my maths IA", ("due", "maths")), ("Open my economics IA", ("open", "economics")),
    ("I've finished my economics IA", ("done", "economics")), ("ignore my maths IA", ("done", "maths")), ("Write my economics IA for me", ("write", "economics")), ("can you finish my physics IA for me", ("write", "physics")), ("let's finish my physics IA", ("work", "physics")), ("write the conclusion of my physics IA", ("write", "physics"))])
def test_requests_about_ias(said, meant):
    assert understand(said)[:2] == meant


@pytest.mark.parametrize("said", [
    "What is an IA?", "How long is an economics IA supposed to be?", "open Sam's economics IA", "Start a 45 minute economics IA session", "remind me to do my IA at six",
    "email Omar my economics IA", "open my economics notes", "let's work on my essay", "what's next", "what's due this week?", "Explain criterion D of the physics IA",
    "open my economics IA and email it to Sam", "play some music", "how is my maths going"])
def test_other_requests_are_left_alone(said):
    assert understand(said) is None


def test_how_long_is_heard():
    assert understand("let's work on my economics IA for an hour")[2] == "an hour"


def test_subjects():
    assert [subject_said(s) for s in ("econ", "maths", "math aa", "comp sci", "cs", "arabic", "english", "physics hl", "old")] == [
        "Economics", "Maths", "Maths", "Computer Science", "Computer Science", "Arabic B", "English", "Physics", None]


def test_names():
    assert all(is_name_of(w, ["Mohammed"]) for w in ("Mohammed", "mohamed", "Mhd", "mhd"))
    assert not any(is_name_of(w, ["Mohammed"]) for w in ("Mahmoud", "Muhannad", "Ahmad", "Hamad", "maths", "mind", "method"))


# ---------- whose, and which version ----------
def names(files):
    return [f.name for f in files]


def test_what_is_not_his_draft(tmp_path):
    pc = tmp_path / "pc"
    for i, name in enumerate(["Sara - Economics IA - Final.docx", "TARIQ ECON IA.docx", "Lina Haddad Econ IA - feedback.docx", "Economics IA Portfolio - abc123.docx",
                              "Econ IA source article.pdf", "Economics IA criteria.docx", "Friends Work/Economics IA.docx", "Course Files/Econ IA pack.docx", "Psychology IA.docx", "Economics essay.docx"]):
        put(pc, name, i)
    put(pc, "Mhd - Econ IA V2.docx", 20)
    put(pc, "Mhd - Econ IA V1.docx", 30)
    ias, _ = helper(tmp_path)
    assert names(ias._candidates("Economics", ias.files.index.files())) == ["Mhd - Econ IA V2.docx", "Mhd - Econ IA V1.docx"]


def test_word_beats_pdf_and_tool_leftovers_are_ignored(tmp_path):
    pc = tmp_path / "pc"
    put(pc, "Mhd - Physics IA V5.docx", 3)
    put(pc, "Mhd - Physics IA V5.pdf", 2)
    put(pc, "Mhd - Physics IA V5 (1).docx", 4)
    put(pc, "Codex/run/work/Mhd - Physics IA V6.docx", 1)
    put(pc, "Physics/Work/Mhd - IA first try.docx", 9)  # the folder says which subject
    ias, _ = helper(tmp_path)
    assert names(ias._candidates("Physics", ias.files.index.files())) == ["Mhd - Physics IA V5.docx", "Mhd - IA first try.docx"]


def test_the_newest_of_his_own_is_opened_with_a_session(tmp_path):
    put(tmp_path / "pc", "Mhd Maths IA V13.docx", 2)
    put(tmp_path / "pc", "Mhd Maths IA V12.docx", 1.5 + 2)
    ias, opened = helper(tmp_path, [due("Maths IA final", "Maths", 20)])
    said = ias.handle("Let's work on my maths IA")
    assert opened == [str(tmp_path / "pc" / "Mhd Maths IA V13.docx")]
    assert said.startswith("Opening Mhd Maths IA V13. 45 minutes of Maths IA, starting now.") and "Maths IA final is due on" in said
    assert ias.focus.current["subject"] == "Maths IA"
    assert "still running" in ias.handle("let's work on my maths IA")
    assert "An hour" not in said and "1 hour of Maths IA" in ias.handle("let's work on my maths IA for an hour")


def test_a_doubt_is_asked_about_once_and_remembered(tmp_path):
    pc = tmp_path / "pc"
    put(pc, "IA econ portfolio macro.docx", 0)
    put(pc, "Mhd - Econ IA Portfolio.docx", 60)
    ias, opened = helper(tmp_path)
    said = ias.handle("let's work on my economics IA")
    assert said.startswith("Which is your Economics IA, sir: IA econ portfolio macro") and said.endswith("?") and not opened
    said = ias.handle("the first one")
    assert opened == [str(pc / "IA econ portfolio macro.docx")] and "Economics IA, starting now" in said
    put(pc, "IA econ portfolio macro v2.docx", 0)  # its next version needs no asking, even after a restart
    ias, opened = helper(tmp_path)
    assert ias.handle("open my economics IA").startswith("Opening IA econ portfolio macro")


def test_the_other_answer_rules_the_first_file_out(tmp_path):
    pc = tmp_path / "pc"
    put(pc, "IA econ portfolio macro.docx", 0)
    put(pc, "Mhd - Econ IA Portfolio.docx", 60)
    ias, opened = helper(tmp_path)
    ias.handle("open my economics IA")
    ias.handle("the second one")
    assert opened == [str(pc / "Mhd - Econ IA Portfolio.docx")]
    ias.handle("open my economics IA")
    assert len(opened) == 2 and opened[0] == opened[1]


def test_something_else_said_instead_of_which(tmp_path):
    put(tmp_path / "pc", "IA econ portfolio macro.docx", 0)
    put(tmp_path / "pc", "Mhd - Econ IA Portfolio.docx", 60)
    ias, _ = helper(tmp_path)
    ias.handle("open my economics IA")
    assert ias.handle("what's the weather like") is None and ias.handle("the first one") is None


def test_the_wrong_one_is_learned_from(tmp_path):
    pc = tmp_path / "pc"
    put(pc, "Mhd - Physics IA free fall.docx", 1)
    put(pc, "Mhd - Physics IA lift.docx", 5)
    ias, opened = helper(tmp_path)
    ias.handle("open my physics IA")
    ias.files.handle("no, the other one")
    ias.files.handle("yes")
    assert opened[-1].endswith("lift.docx")
    ias.handle("open my physics IA")
    assert ias.kept["mine"]["Physics"] == "mhd physics ia lift"


def test_only_someone_elses_is_checked_first(tmp_path):
    put(tmp_path / "pc", "Tariq Physics IA.docx", 1)
    ias, opened = helper(tmp_path)
    assert ias.handle("open my physics IA").startswith("Is this your Physics IA, sir: Tariq Physics IA, from") and not opened
    assert ias.handle("no").startswith("Then I haven't found it")
    assert ias.handle("open my physics IA").startswith("I can't find a draft")


# ---------- where they all are ----------
def test_overview(tmp_path):
    put(tmp_path / "pc", "Mhd Maths IA V13.docx", 2)
    put(tmp_path / "pc", "Mhd - Physics IA V5.docx", 40)
    ias, _ = helper(tmp_path, [due("IA first draft", "Economics", 14), due("Physics test", "Physics", 3)])
    said = ias.handle("how are my IAs going?")
    assert said.startswith("Economics: no draft that I can find, and IA first draft is due on")
    assert "Maths: version 13, last changed on" in said and "Physics: version 5" in said and "test" not in said
    assert "**Maths IA**: Mhd Maths IA V13.docx" in ias.card["text"]
    assert "I can't find anything for your English individual oral, Computer Science IA and TOK exhibition." in said and said.endswith("I'd start with Economics.")


def test_spoken_ones_come_last_and_finished_ones_can_be_left_out(tmp_path):
    put(tmp_path / "pc", "Mhd - Physics IA V5.docx", 4)
    put(tmp_path / "pc", "Mhd - TOK Exhibition - Final.pdf", 90)
    ias, _ = helper(tmp_path)
    said = ias.handle("how are my IAs going?")
    assert "There's also the TOK exhibition, last changed on" in said and not said.endswith("waited longest.")
    assert ias.handle("My TOK exhibition is done.").startswith("Good. I'll leave your TOK exhibition out")
    ias, _ = helper(tmp_path)
    assert "TOK" not in ias.handle("how are my IAs going?") and "TOK" not in ias.card["text"]
    ias.handle("my TOK exhibition isn't finished yet")
    assert "TOK" in ias.handle("how are my IAs going?")


def test_the_newest_word_file_is_read_when_the_newest_is_a_pdf(tmp_path):
    put(tmp_path / "pc", "Mhd - Physics IA V6.pdf", 1)
    put(tmp_path / "pc", "Mhd - Physics IA V5.docx", 2)
    ias, _ = helper(tmp_path)
    ias.handle("check my physics IA")
    assert ias.look(lambda *a: READ).startswith("I read Mhd Physics IA V5, since the newest, Mhd Physics IA V6, isn't a Word file.")


def test_overview_without_dates_or_courses(tmp_path):
    put(tmp_path / "pc", "Mhd Maths IA V13.docx", 2)
    put(tmp_path / "pc", "Mhd - Physics IA V5.docx", 40)
    ias, _ = helper(tmp_path, [], courses=[])
    said = ias.handle("how are my IAs going?")
    assert "no IA dates in the next 5 months" in said and said.endswith("I'd pick up Physics, which has waited longest.")


def test_when_one_is_due(tmp_path):
    ias, _ = helper(tmp_path, [due("Final IA", "Maths", 30)])
    assert ias.handle("when is my maths IA due?").endswith("30 days from now.")
    assert "no date for your Physics IA" in ias.handle("when is my physics IA due?")


def test_my_ia_is_the_one_being_talked_about(tmp_path):
    ias, _ = helper(tmp_path, [due("Final IA", "Maths", 30)])
    assert ias.handle("when is my IA due?").startswith("Which one, sir? English, Physics")
    assert ias.handle("The maths one.").startswith("Final IA is due")
    assert ias.handle("when is my IA due?").startswith("Final IA is due")


def test_he_does_not_write_it(tmp_path):
    ias, _ = helper(tmp_path)
    assert ias.handle("write my economics IA for me").startswith("The writing has to be yours") and ias.job is None


# ---------- having it read ----------
READ = json.dumps({"say": "It's a full draft with a thin evaluation.", "stage": "Full draft", "steps": [
    {"do": "Weigh the stakeholders in the evaluation", "minutes": 40}, {"do": "Label the second diagram", "minutes": 15}]})


def test_whats_next_reads_the_draft_comments_and_his_notes(tmp_path):
    pc = tmp_path / "pc"
    draft = put(pc, "Mhd - Econ IA V2.docx", 1, "The tax raises the price.", [("Teacher", "Explain the shift")])
    before = draft.read_bytes()
    put(pc, "Economics/Assessments/Internal Assessment.md", 9, "Criterion E: evaluation.")
    put(pc, "Economics/Work/Mhd - Econ IA planning.md", 9, "Idea: sugar tax.")
    put(pc, "Economics/Work/Sara - Econ IA planning.md", 1, "Not his.")
    ias, opened = helper(tmp_path, [due("IA draft 2", "Economics", 9)])
    asked = []
    text = "what's next for my economics IA?"
    assert ias.handle(text) is None and ias.wanted(text)
    said = ias.look(lambda prompt, schema: asked.append((prompt, schema)) or READ)
    prompt, schema = asked[0]
    assert schema is SCHEMA and said == "It's a full draft with a thin evaluation."
    assert all(x in prompt for x in ("The tax raises the price.", "Teacher: Explain the shift", "Criterion E", "sugar tax", "IA draft 2", "Never write, rewrite"))
    assert "Not his." not in prompt and not opened and draft.read_bytes() == before
    assert "- [ ] Weigh the stakeholders in the evaluation (40 min)" in ias.card["text"]
    ias, _ = helper(tmp_path)  # kept for the next session, and the overview
    assert ias.handle("let's work on my economics IA").endswith("The next step was: Weigh the stakeholders in the evaluation.")
    ias.handle("how are my IAs going")
    assert "- Next: Weigh the stakeholders" in ias.card["text"]


def test_a_pdf_or_a_bad_reply_is_admitted(tmp_path):
    put(tmp_path / "pc", "Mhd - Physics IA V5.pdf", 1)
    ias, _ = helper(tmp_path)
    ias.handle("check my physics IA")
    assert "is a PDF, so I can't read it" in ias.look(None)
    put(tmp_path / "pc", "Mhd - Physics IA V6.docx", 0)
    ias.handle("check my physics IA")
    assert "nothing useful" in ias.look(lambda *a: "sorry?") and not ias.kept["seen"]


def test_broken_files_do_no_harm(tmp_path):
    p = put(tmp_path / "pc", "Mhd - Physics IA V6.docx")
    p.write_bytes(b"not a word file")
    (tmp_path / "ias.json").write_text("[1]")
    ias, _ = helper(tmp_path)
    ias.handle("check my physics IA")
    assert "can't read" in ias.look(None) and comments_in(p) == []


# ---------- in Jarvis ----------
def jarvis(tmp_path, *replies):
    cfg = load_config()
    cfg.router["mode"] = "rules"
    left, prompts = list(replies), []

    def ask(prompt, *a, **kw):
        prompts.append(prompt)
        return left.pop(0)
    ias, opened = helper(tmp_path)
    brain = Brain(cfg, ask=ask, actions=ActionRunner(FakePC(), FakeOutlook(), settle_seconds=0), files=ias.files, focus=ias.focus)
    brain.ias = brain.actions.ias = ias
    return brain, opened, prompts


def test_draft_choices_and_opening_stay_out_of_the_planner(tmp_path):
    from jarvis.conversation import hidden, shown

    put(tmp_path / "pc", "IA econ portfolio Harbor.docx")
    put(tmp_path / "pc", "Mhd - Econ IA Portfolio.docx", 60)
    brain, opened, _ = jarvis(tmp_path)
    for text in ("open my economics IA", "the first one"):
        reply = brain.instant(text)
        assert "Harbor" in shown(reply.text) and "Harbor" not in hidden(reply.text)
        assert "Harbor" not in str(brain.history) + brain._plan_prompt("What next?")
    assert len(opened) == 1


def test_through_jarvis(tmp_path):
    put(tmp_path / "pc", "Mhd - Econ IA V2.docx", 1)
    brain, opened, prompts = jarvis(tmp_path, READ)
    text = "Hey Jarvis, what's next for my economics IA?"
    assert brain.instant(text) is None
    decision = brain.local_route(text)
    assert decision.route == "ia" and not brain.can_stream(decision) and brain.chosen(decision).ack
    reply = brain.answer(text, decision)
    assert reply.spoken.startswith("It's a full draft") and reply.card["title"] == "Your Economics IA" and len(prompts) == 1
    assert brain.instant("let's work on my economics IA").details == {"local": "ia"} and len(opened) == 1
    assert brain.local_route("what's next for my economics IA?") is None or brain.ias.job is None


def test_as_a_planned_step(tmp_path):
    put(tmp_path / "pc", "Mhd - Econ IA V2.docx", 1)
    plan = json.dumps({"say": "", "sign_as": "", "actions": [{"tool": "ia", "target": "next", "text": "economics", "to": "", "subject": "", "count": 0}]})
    brain, _, prompts = jarvis(tmp_path, plan)
    brain.ias.ask = lambda prompt, schema: READ
    reply = brain.answer("so about that economics internal thing, where next?", brain.takes_over(brain.fallback_decision()))
    assert reply.text.startswith("It's a full draft") and len(prompts) == 1


def test_dates_come_from_toddle_months_ahead(tmp_path):
    day = lambda n: (NOW + timedelta(days=n)).isoformat()
    event = lambda label, n: {"start": day(n), "end": day(n), "own": False, "tag": "DP Assessment", "course": "", "label": label}
    task = lambda title, n, **k: {"id": title, "title": title, "course": COURSES[3], "due": day(n), "state": "NOT_SUBMITTED", **k}
    answer = {"name": "", "courses": COURSES, "failed": [], "queries": {}, "lessons": [], "overdue": [task("IA proposal", -200)],
              "upcoming": [task("Econ IA commentary 2", 40)], "events": [event("DP2-B4 Physics IA Final", 80), event("DP2-B6 Physics IA Final", 70), event("CP2-Maths IA", 60)]}
    near = Toddle(tmp_path, FakeBrowser(answer), now=lambda: NOW)
    far = near.further(150, 30 * 86400, ".jarvis_ia_dates.json")
    with_site(far, far.chrome)
    dates = Dates(far)
    with pytest.raises(LookupError):
        dates()  # never waits for Toddle
    far.data()
    assert far.chrome.reads[-1]["eventsTo"] == (NOW.date() + timedelta(days=150)).isoformat()
    assert [(x["title"], x["subject"]) for x in dates()] == [("Econ IA commentary 2", "Economics"), ("Physics IA Final", "Physics")]
    assert not (tmp_path / ".jarvis_toddle.json").exists()  # the everyday copy is a separate one
    far._data["at"] -= 86400  # a day old: still used, and read again behind it
    assert len(dates()) == 2
    for t in threading.enumerate():
        if t.name == "ia dates":
            t.join(5)
    assert len(far.chrome.reads) == 2
    far._data["events"] = None  # the calendar couldn't be read, which isn't the same as no dates
    with pytest.raises(LookupError):
        dates()


def test_can_be_switched_off(tmp_path):
    cfg = load_config()
    ias, _ = helper(tmp_path)
    assert make_ias(cfg, None) is None
    cfg.raw["ia"] = {"enabled": False}
    assert make_ias(cfg, ias.files) is None


# ---------- "my physics IA is the pendulum" ----------
@pytest.mark.parametrize("said, topic", [
    ("My physics IA is the pendulum.", "the pendulum"), ("my physics IA is the pendulum one", "the pendulum"), ("my physics IA is about the pendulum", "the pendulum"),
    ("My physics IA is the pendulum, not the rocket", "the pendulum"), ("my physics IA is actually the swinging pendulum", "the swinging pendulum"),
    ("my physics IA is about pendulums", "about pendulums")])
def test_what_an_ia_is_on_is_heard(said, topic):
    assert understand(said) == ("topic", "physics", topic)


@pytest.mark.parametrize("said", ["my physics IA is the worst", "my physics IA is on Friday", "my physics IA is on track", "my IA is the pendulum", "Sam's physics IA is the pendulum",
                                  "my physics IA is the next thing to do"])
def test_what_says_nothing_about_the_topic(said):
    assert understand(said) is None


def two_topics(pc):
    put(pc, "Drafts/Mhd - Physics IA V2.docx", 5, "The pendulum swings. A longer pendulum is slower. My pendulum was 1 m.")
    put(pc, "Drafts/Mhd - Physics IA V1.docx", 9, "The pendulum.")
    put(pc, "Physics IA Drafts (B7 Rocket)/Mhd - Physics IA B7 V1.docx", 1, "The rocket flies. I used a pendulum before.")
    put(pc, "Physics IA B7 Notes/Mhd - IA B7 00 Brief.md", 1, "The rocket replaces the pendulum.")
    put(pc, "Physics/Internal Assessment.md", 9, "The criteria.")
    put(pc, "Physics/Mhd - Physics IA log.md", 9, "Measured the string.")


def test_a_topic_settles_the_draft_and_drops_the_other_one_and_its_notes(tmp_path):
    two_topics(tmp_path / "pc")
    ias, opened = helper(tmp_path)
    ias.kept["seen"]["Physics"] = {"stage": "Rocket", "steps": [{"do": "Launch it", "minutes": 5}]}
    said = ias.handle("My physics IA is the pendulum")
    assert said == "The pendulum it is, sir. That's Mhd Physics IA V2, and I'll ignore the other drafts and their notes." and not opened
    ias, _ = helper(tmp_path)  # after a restart
    files = ias.files.index.files()
    assert names(ias._candidates("Physics", files)) == ["Mhd - Physics IA V2.docx", "Mhd - Physics IA V1.docx"]
    assert sorted(names(ias._notes("Physics", files))) == ["Internal Assessment.md", "Mhd - Physics IA log.md"] and "Physics" not in ias.kept["seen"]
    assert ias.handle("what's next for my physics IA?") is None
    prompt = []
    ias.look(lambda p, schema: prompt.append(p) or json.dumps({"say": "Go on.", "stage": "", "steps": []}))
    assert "their Physics IA is the pendulum. That is settled" in prompt[0] and "rocket" not in prompt[0].lower()


def test_a_topic_can_be_changed_and_an_unknown_one_is_left_alone(tmp_path):
    two_topics(tmp_path / "pc")
    ias, _ = helper(tmp_path)
    ias.handle("my physics IA is the pendulum")
    before = json.dumps(ias.kept)
    assert ias.handle("my physics IA is the volcano") is None and json.dumps(ias.kept) == before
    assert "Mhd Physics IA B7 V1" in ias.handle("my physics IA is the rocket")
    files = ias.files.index.files()
    assert names(ias._candidates("Physics", files)) == ["Mhd - Physics IA B7 V1.docx"]
    assert "Mhd - IA B7 00 Brief.md" in names(ias._notes("Physics", files))


# ---------- the list, changed by voice, and other people's drafts ----------
def his_list(tmp_path):
    for name in ("Mhd - Physics IA V5.docx", "IA econ portfolio macro revamp.docx", "Chemistry IA V8 - CS EE style.docx"):
        put(tmp_path / "pc", name, 2)
    ias, _ = helper(tmp_path, courses=["DP2-B1-English A SL", "DP2-B2-Arabic B SL", "DP2 - B4 - Physics HL/SL", "DP2 - B5 - Computer Science HL/SL", "DP2-B6-Economics HL/SL", "DP2-TOK 1"])
    data = {"courses": ["DP2-TOK 1"], "overdue": [], "upcoming": [], "events": [
        {"start": (NOW + timedelta(days=d)).isoformat(), "own": False, "tag": "DP Assessment", "course": "", "label": f"DP2-TOK Essay {w}"} for d, w in ((16, "Draft"), (60, "Final"))]}
    toddle = with_site(Toddle(tmp_path, None, now=lambda: NOW), FakeBrowser(data))
    toddle.data()
    ias.dates = Dates(toddle)
    return ias


def test_an_unnamed_draft_is_never_called_his(tmp_path):
    ias = his_list(tmp_path)
    said = ias.handle("Show me how all my IAs are going on the screen")
    assert "Computer Science" in said and "Chemistry" not in said  # "CS EE style" is only how it was written
    assert "nothing with your name on it" in said
    assert "macro revamp" in ias.handle("how's the progress going on my economics IA?")
    assert "isn't yours" in ias.handle("a bunch of IAs that are on my computer aren't mine, you have to take that into account, this one isn't")
    assert "macro revamp" not in ias.handle("how are my IAs going?")


def test_what_to_start_with_counts_the_tok_essay(tmp_path):
    """He said to start with Computer Science while the TOK essay was due in two weeks."""
    ias = his_list(tmp_path)
    ias.act("add", "TOK essay")
    assert "I'd start with the TOK essay." in ias.handle("how are my IAs going?")


def test_the_list_is_changed_as_he_says(tmp_path):
    ias = his_list(tmp_path)
    assert ias.handle("remove the orals") is None  # no list was being talked about
    ias.handle("how are my IAs going?")
    assert "off the list" in ias.handle("could you also remove the orals, both of them from the list?")
    assert "English" not in ias.card["text"] and "Arabic" not in ias.card["text"]
    said = ias.handle("Remove the TOK exhibition and add the TOK essay.")
    assert "TOK exhibition is off the list" in said and "TOK essay, due on" in said
    assert "TOK essay" in ias.card["text"] and "exhibition" not in ias.card["text"]
    assert "off the list" in ias.handle("Also remove the chemistry, I don't take chemistry.")
    assert ias.handle("remove the last email") is None and ias.handle("add milk to the list") is None
    assert "off the list" in ias.act("remove", "TOK essay") and "TOK essay" not in ias.card["text"]


def test_progress_on_one_ia_reads_nothing(tmp_path):
    ias = his_list(tmp_path)
    said = ias.handle("what's the progress on my physics IA?")
    assert "V5" in said or "version 5" in said.lower()
    assert not ias.job and "Economics" not in said


def test_something_that_is_no_ia_keeps_its_draft_and_date(tmp_path):
    ias = his_list(tmp_path)
    put(tmp_path / "pc", "Mohammed TOK essay draft 2026-11-10.docx", 3)
    ias.act("add", "TOK essay")
    said = ias.handle("So, show me the latest progress of my IAs now")
    assert "TOK essay: your draft changed" in said and "and it is due on" in said
    assert "Mohammed TOK essay draft" in ias.card["text"]
    assert "It's due on" in ias.act("due", "TOK essay") and ias.act("open", "my TOK essay").startswith("Opening Mohammed TOK essay draft")
    assert ias.draft_of("is my TOK essay saved?")[0].name.startswith("Mohammed TOK essay draft")


def test_what_is_finished_leaves_the_card(tmp_path):
    ias = his_list(tmp_path)
    assert "off the list" in ias.handle("remove the orals from my IA card")
    assert "leave your TOK exhibition out" in ias.handle("my TOK exhibition is finished and should stop appearing on the IA card")
    ias.handle("how are my IAs going?")
    assert "exhibition" not in ias.card["text"] and "oral" not in ias.card["text"]
    ias2 = his_list(tmp_path / "b")
    assert "English" in ias2.handle("My English oral is finished")


# ---------- for the wrap-up at night ----------
def test_the_next_step_at_night(tmp_path):
    pc = tmp_path / "pc"
    put(pc, "Mhd - Physics IA V2.docx", 3)
    put(pc, "Mhd - Econ IA V2.docx", 1)
    put(pc, "Sara - Chemistry IA.docx", 0)
    ias, _ = helper(tmp_path, dates=[])
    assert ias.tonight() == "Ask me what's next for your Economics IA and I'll read the draft."
    ias.kept["seen"]["Physics"] = {"stage": "Draft", "steps": [{"do": "Redo the uncertainties.", "minutes": 30}], "when": (NOW - timedelta(days=2)).isoformat(timespec="minutes")}
    assert ias.tonight() == "The next step on your Physics IA: Redo the uncertainties." and ias._current() == "Physics"
    put(pc, "Mhd - Physics IA V3.docx", 0)
    assert "Physics IA has changed since I last read it" in ias.tonight()
    ias.dates = lambda: [due("Economics IA final", "Economics", 1), due("Old IA", "Physics", -4)]
    assert ias.tonight() == "Economics IA final is due tomorrow. Ask me what's next for your Economics IA and I'll read the draft."
    ias.kept["done"]["Economics"] = "x"
    assert "Physics" in ias.tonight()


def test_nobody_elses_ia_at_night(tmp_path):
    put(tmp_path / "pc", "Sara - Economics IA.docx", 0)
    put(tmp_path / "pc", "Physics IA.docx", 0)
    ias, _ = helper(tmp_path, dates=[])
    assert ias.tonight() == "" and not ias._offered
