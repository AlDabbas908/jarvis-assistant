"""Marking a past paper from photos of the answers, and the quiz on what was lost. Every paper, answer and mark scheme here is made up, and no model is real."""
import base64
import itertools
import json
import types
from datetime import datetime, timedelta

import pytest
from test_phone import ask, jarvis, lines, words  # noqa: F401  (fixtures too)
from test_photo import Model, picture

from jarvis import past_papers as pp, personality
from jarvis.codex_backend import CodexError
from jarvis.files import Files, Index
from jarvis.quiz import OFFER
from jarvis.router import Decision

SCHEME = """Markscheme. Physics Higher level Paper 2.
1a gravitational force per unit mass acting on a small test mass [2]
1b use of v squared equals u squared plus 2as; correct substitution of values; 14 m per second with the unit [3]
2 light bends towards the normal because it slows down in glass [2]
"""
READ = {"pages": [{"photo": 1, "what": "answers"}], "subject": "Physics", "level": "HL", "paper": "2", "session": "May 2023", "zone": "", "code": "",
        "answers": [{"question": "1(a)", "photo": 1, "written": "force per mass on a small test mass", "unreadable": ""},
                    {"question": "1 b", "photo": 1, "written": "v = 14", "unreadable": ""}]}


def read(*answers, pages=None, **more):
    return json.dumps({**READ, **({"answers": [dict(zip(("question", "photo", "written", "unreadable"), a)) for a in answers]} if answers else {}),
                       **({"pages": [{"photo": n, "what": w} for n, w in pages]} if pages is not None else {}), **more})


def row(question="1a", got=(2,), worth=(2,), scheme=("gravitational force per unit mass acting on a small test mass",), why="", ring=None, **more):
    points = [{"scheme": s, "worth": w, "given": g, "written": "what they wrote", "why": why} for g, w, s in zip(got, worth, scheme)]
    return {"question": question, "topic": "gravitational fields", "in_scheme": True, "unreadable": "", "out_of": sum(worth), "by_level": False, "unsure": "", "points": points,
            "ring": dict(zip(("photo", "left", "top", "right", "bottom"), ring or (0, 0, 0, 0, 0))), **more}


B = dict(question="1b", got=(1, 1, 0), worth=(1, 1, 1), scheme=("use of v squared equals u squared plus 2as", "correct substitution of values", "14 m per second with the unit"), why="You left out the unit")


def marked(*rows, fits=True, why_not=""):
    return json.dumps({"fits": fits, "why_not": why_not, "questions": list(rows)})


@pytest.fixture
def him(jarvis, tmp_path, monkeypatch):  # noqa: F811
    b = jarvis.brain
    home = tmp_path / "my files"
    home.mkdir()
    b.files = b.past_papers.files = Files(Index([home], fresh_seconds=0), lambda p: None, None)
    b.past_papers.read = lambda paths, scratch: [types.SimpleNamespace(why="", cut=False, text=p.read_text(encoding="utf-8"), pictures=[]) for p in paths]
    ticks = itertools.count()
    b.past_papers.now = lambda: datetime(2026, 12, 24, 10, 0) + timedelta(seconds=next(ticks))
    model, b.phone.stage = Model(b), b.stage

    def send(text=None, *photos, one=False):
        pics = [base64.b64encode(p).decode() for p in photos]
        body = {**({"text": text} if text else {}), **({"photo": pics[0] if one else pics} if pics else {})}
        code, got, _ = ask(b.phone, "POST", "/api/say", body, **jarvis.key)
        assert code == 200
        return lines(got)

    def scheme(name="Physics paper 2 HL May 2023 markscheme.pdf", text=SCHEME):
        (home / name).parent.mkdir(parents=True, exist_ok=True)
        (home / name).write_text(text, encoding="utf-8")
    return types.SimpleNamespace(brain=b, papers=b.past_papers, model=model, send=send, scheme=scheme, home=home)


def card(got):
    return next((e["card"] for e in got if "card" in e), None)


# ---------- a whole one ----------
def test_it_is_marked_by_the_mark_scheme_and_shows_where_marks_went(him):
    him.scheme()
    him.model.replies = [read(), marked(row(), row(**B, ring=(1, 0.1, 0.5, 0.4, 0.55)))]
    got = him.send("Mark my past paper", picture())
    said = words(got)[-1]
    assert said.startswith("4 out of 5, sir, by the May 2023 mark scheme on this computer.") and "question 1 b: you left out the unit" in said and said.endswith("Shall I quiz you on the bits you lost marks on?")
    text = card(got)["text"]
    assert card(got)["title"] == "Physics HL paper 2: 4 / 5" and "| 1(a) | 2\u00a0/\u00a02 | Full marks |" in text and "14 m per second with the unit" in text
    assert {"marks": [[0.1, 0.5, 0.4, 0.55, 0]]} in got
    reading, marking = (p for _, p in him.model.asked)
    assert "Never put right" in reading and SCHEME.strip() in marking and "Never mark from what you know yourself" in marking
    assert not him.model.paths[0].exists() and him.papers.kept[0]["got"] == 4


def test_several_pages_and_the_mark_scheme_among_them(him):
    him.model.replies = [read(("1a", 1, "force per mass", ""), ("1b", 2, "v = 14", ""), pages=[(1, "answers"), (2, "answers"), (3, "mark scheme")]),
                         marked(row(), row(**B, ring=(1, 0.1, 0.5, 0.4, 0.55)))]
    got = him.send("mark this against the mark scheme", picture(), picture(), picture())
    assert "by the mark scheme in your photos" in words(got)[-1]
    assert [len(i) for i in him.model.images] == [3, 3] and "The last picture is the mark scheme" in him.model.asked[1][1]
    assert {"marks": [[0.1, 0.5, 0.4, 0.55, 2]]} in got  # two photos before the last


# ---------- no mark is made up ----------
def test_without_a_mark_scheme_there_is_no_mark(him):
    him.model.replies = [read()]
    said = words(him.send("Mark my past paper", picture()))[-1]
    assert "can't find a mark scheme for Physics HL paper 2, May 2023" in said and "won't make up a mark" in said
    assert len(him.model.asked) == 1 and not him.papers.kept
    him.model.replies = [json.dumps({**READ, "pages": [{"photo": 2, "what": "mark scheme"}], "answers": []}), marked(row(), row(**B))]
    assert words(him.send("here's the mark scheme", picture()))[-1].startswith("4 out of 5")
    assert "photo 2" in him.model.asked[1][1]


def test_a_mark_scheme_saved_afterwards(him):
    him.model.replies = [read(), marked(row(), row(**B))]
    him.send("Mark my past paper", picture())
    him.scheme()
    assert words(him.send("try again"))[-1].startswith("4 out of 5")


def test_the_mark_scheme_of_another_paper_marks_nothing(him):
    him.scheme()
    him.model.replies = [read(), marked(fits=False, why_not="its question 1 is about magnets")]
    said = words(him.send("Mark my past paper", picture()))[-1]
    assert said.startswith("I haven't marked it, sir.") and "magnets" in said and not him.papers.kept
    assert "won't make up a mark" in words(him.send("try again"))[-1] and len(him.model.asked) == 2  # nor is it tried twice


def test_what_he_cannot_read_gets_no_mark_until_it_is_clearer(him):
    him.scheme()
    him.model.replies = [read(("1a", 1, "force per mass", ""), ("1b", 1, "v = [?]", "the number is smudged")), marked(row(), {**row(**B), "unreadable": "the number is smudged", "points": []})]
    said = words(him.send("Mark my past paper", picture()))[-1]
    assert said.startswith("2 out of 2, sir for what I could mark") or "2 out of 2, sir, for" in said
    assert "I can't read all of question 1b" in said and "Send me a closer photo" in said and "Not a mark lost" not in said
    him.model.replies = [read(("1b", 2, "v = 14 m/s", ""), pages=[(2, "answers")]), marked(row(**{**B, "got": (1, 1, 1)}))]
    assert words(him.send("here's question 1b again", picture()))[-1].startswith("5 out of 5")
    assert len(him.papers.kept) == 1


def test_a_question_the_mark_scheme_does_not_have_is_left_out(him):
    him.scheme()
    him.model.replies = [read(), marked(row(), row("1b", in_scheme=False))]
    said = words(him.send("Mark my past paper", picture()))[-1]
    assert "2 out of 2" in said and "Question 1 b I left out" in said


def test_photos_with_no_answers(him):
    him.model.replies = [read(pages=[(1, "other")], answers=[])]
    assert "can't find any written answers" in words(him.send("Mark my past paper", picture()))[-1]


def test_which_paper_it_is_can_be_told(him):
    him.scheme("Physics paper 2 HL May 2023 TZ1 markscheme.pdf")
    him.scheme("Physics paper 2 HL May 2023 TZ2 markscheme.pdf")
    him.model.replies = [read(), marked(row(), row(**B))]
    got = him.send("Mark my past paper", picture())
    assert words(got)[-1].endswith("Which paper is it?") and "TZ2" in card(got)["text"]
    him.send("time zone 2")
    assert him.papers.kept[0]["name"].endswith("time zone 2")


@pytest.mark.parametrize("said", ["the second one", "it's called physics paper 2 hl may 2023 tz2 markscheme"])
def test_which_mark_scheme_can_be_picked(him, said):
    him.scheme("Physics paper 2 HL May 2023 TZ1 markscheme.pdf")
    him.scheme("Physics paper 2 HL May 2023 TZ2 markscheme.pdf")
    him.model.replies = [read(), marked(row(), row(**B))]
    him.send("Mark my past paper", picture())
    want = him.papers.paper.choices[1] if "second" in said else "TZ2"
    him.send(said)
    assert want in str(him.home / him.papers.paper.scheme)


# ---------- what the model gives is checked ----------
def test_marks_are_added_up_here_and_never_more_than_there_are():
    words_ = f" {' '.join(pp._bare(SCHEME))} "
    answer = {"question": "1a"}
    assert pp.result(row(got=(9,)), answer, words_).got == 2
    assert pp.result(row(got=(2, 2), worth=(2, 2), scheme=("gravitational force per unit mass acting",) * 2, out_of=3), answer, words_).got == 3
    r = pp.result({**row(), "points": [{**row()["points"][0], "written": ""}]}, answer, words_)
    assert r.got == 0 and r.lost[0]["marks"] == 2  # a mark for nothing written


def test_a_point_the_mark_scheme_does_not_have_marks_nothing():
    words_ = f" {' '.join(pp._bare(SCHEME))} "
    r = pp.result(row(scheme=("mentions Einstein and the curvature of space",)), {"question": "1a"}, words_)
    assert r.left_out and not r.out_of
    assert pp._quoted("B", words_) is None  # too short to tell


def test_marks_that_do_not_add_up_or_are_nowhere_to_be_found_give_none():
    words_ = f" {' '.join(pp._bare(SCHEME))} "
    assert pp.result(row(out_of=6), {"question": "1a"}, words_).left_out
    some = row(got=(2, 1), worth=(2, 1), scheme=("gravitational force per unit mass acting", "mentions Einstein and the curvature of space"))
    assert pp.result(some, {"question": "1a"}, words_).left_out


def test_a_blank_answer_loses_its_marks(him):
    him.scheme()
    him.model.replies = [read(("1a", 1, "[blank]", "")), marked({**row(got=(0,), why="You left it blank"), "points": [{"scheme": "gravitational force per unit mass", "worth": 2, "given": 0, "written": "", "why": "You left it blank"}]})]
    assert words(him.send("Mark my past paper", picture()))[-1].startswith("0 out of 2")


# ---------- afterwards ----------
def test_a_mark_can_be_looked_at_again(him):
    him.scheme()
    him.model.replies = [read(), marked(row(), row(**B)), marked(row(**{**B, "got": (1, 1, 1)}))]
    him.send("Mark my past paper", picture())
    said = words(him.send("look at 1b again, I did write the unit"))[-1]
    assert said.startswith("I've looked again, sir. I give question 1 b 3 out of 3. That makes 5 out of 5.")
    assert "not because they ask" in him.model.asked[2][1] and him.papers.kept[0]["got"] == 5 and len(him.papers.kept) == 1


def test_asking_on_about_it_knows_the_marks(him):
    him.scheme()
    him.model.replies = [read(), marked(row(), row(**B)), "You wrote fourteen with no unit, sir."]
    him.send("Mark my past paper", picture())
    him.send("why is that wrong")
    assert "You left out the unit" in him.model.asked[2][1]


@pytest.mark.parametrize("fails", [0, 1])
def test_after_a_failure_it_goes_on_where_it_was(him, fails):
    him.scheme()
    good = [read(), marked(row(), row(**B))]
    him.model.replies = [*good[:fails], CodexError("no", "other"), *good[fails:]]
    him.send("Mark my past paper", picture(), picture())
    assert words(him.send("try again"))[-1].startswith("4 out of 5") and len(him.model.asked) == 3


def test_a_long_paper_is_marked_in_lots_and_goes_on_from_the_one_that_failed(him):
    him.scheme()
    of = [f"{n}a" for n in range(1, 15)]
    him.model.replies = [read(*((q, 1, "force per mass", "") for q in of)), marked(*(row(q) for q in of[:12])), CodexError("no", "other"), marked(*(row(q) for q in of[12:]))]
    him.send("Mark my past paper", picture())
    assert words(him.send("try again"))[-1].startswith("28 out of 28") and '"question": "1a"' not in him.model.asked[3][1]


def test_another_photo_ends_it(him):
    him.scheme()
    him.model.replies = [read(), marked(row(), row(**B)), "A cat, sir."]
    him.send("Mark my past paper", picture())
    him.send("what is this", picture(), one=True)
    assert him.papers.paper is None and len(him.model.images[2]) == 1 and him.papers.kept


def test_two_papers_are_never_mixed(him):
    him.scheme()
    him.model.replies = [read(("1a", 1, "force per mass", ""), ("1b", 1, "[?]", "smudged")), marked(row(), row("1b", unreadable="smudged", points=[])),
                         read(("1a", 2, "no idea", ""), ("2", 2, "it bends", ""), pages=[(2, "answers")]), marked(row(got=(0,), why="That isn't it"), row("2", scheme=("light bends towards the normal",)))]
    him.send("Mark my past paper", picture())
    assert words(him.send("Mark my past paper", picture()))[-1].startswith("2 out of 4") and len(him.papers.kept) == 2 and len(him.model.images[3]) == 1


def test_photos_for_the_calendar_end_it(him):
    him.scheme()
    him.model.replies = [read(), marked(row(), row(**B)), json.dumps({"events": [], "note": "No dates."})]
    him.send("Mark my past paper", picture(), picture())
    him.send("Add these to my calendar", picture())
    him.brain.away_speaker = types.SimpleNamespace(computer=False)
    assert him.papers.paper is None and not him.papers.wants("look at 1b again, I did write the unit")


def test_a_file_that_may_be_another_years_is_asked_about_first(him):
    him.scheme("Physics paper 2 HL Nov 2021 markscheme.pdf")
    him.model.replies = [read(session=""), marked(row(), row(**B))]
    assert words(him.send("Mark my past paper", picture()))[-1].endswith("is Physics HL paper 2, November 2021. Is that the paper you did?") and len(him.model.asked) == 1
    assert words(him.send("yes"))[-1].startswith("4 out of 5")


def test_no_it_is_another_one(him):
    him.scheme("Physics paper 2 HL Nov 2021 markscheme.pdf")
    him.model.replies = [read(session="")]
    him.send("Mark my past paper", picture())
    assert "won't make up a mark" in words(him.send("no"))[-1] and len(him.model.asked) == 1


def test_only_a_mark_scheme_is_sent_as_one(him):
    (him.home / "my diary.txt").write_text("private")
    him.model.replies = [read()]
    him.send("Mark my past paper", picture())
    assert "doesn't sound like a mark scheme" in words(him.send("it's called my diary"))[-1] and len(him.model.asked) == 1


def test_photos_that_are_there_already_are_marked(him):
    him.scheme()
    him.model.replies = ["A page of physics, sir.", read(), marked(row(), row(**B))]
    him.send("what is this", picture())
    assert words(him.send("mark my past paper"))[-1].startswith("4 out of 5")


def test_a_second_look_that_failed_is_taken_again(him):
    him.scheme()
    him.model.replies = [read(), marked(row(), row(**B)), CodexError("no", "other"), marked(row(**{**B, "got": (1, 1, 1)}))]
    him.send("Mark my past paper", picture())
    him.send("look at 1b again, I did write the unit")
    assert "3 out of 3" in words(him.send("try again"))[-1] and "I did write the unit" in him.model.asked[3][1]


def test_the_next_paper_while_he_waits_for_a_mark_scheme(him):
    him.scheme("Biology paper 1 SL May 2023 markscheme.pdf")
    him.model.replies = [read(), read(("1a", 2, "force per mass", ""), pages=[(2, "answers")], subject="Biology", level="SL", paper="1"), marked(row(ring=(1, 0.1, 0.5, 0.4, 0.55), got=(1,)))]
    him.send("Mark my past paper", picture())
    got = him.send("Mark my past paper", picture())
    assert words(got)[-1].startswith("1 out of 2") and card(got)["title"].startswith("Biology SL paper 1") and {"marks": [[0.1, 0.5, 0.4, 0.55, 0]]} in got
    assert len(him.model.images[2]) == 1


def test_forgetting_the_photos_forgets_the_answers(him):
    him.scheme()
    him.model.replies = [read(), marked(row(), row(**B))]
    him.send("Mark my past paper", picture(), picture())
    assert words(him.send("forget those photos")) == ["They're gone, sir."] and him.papers.paper is None


def test_homework_goes_the_old_way_unless_it_is_exam_answers(him):
    him.model.replies = ["Quite right, sir."]
    assert words(him.send("mark this", picture(), one=True))[-1] == "Quite right, sir." and "[[paper]]" in him.model.asked[0][1]
    him.scheme()
    him.model.replies = ["[[paper]]", read(), marked(row(), row(**B))]
    assert words(him.send("how many marks is this worth", picture()))[-1].startswith("4 out of 5")


# ---------- the quiz ----------
def quiz_round():
    q = {"subject": "Physics", "topic": "units", "question": "What is the unit of speed?", "answer": "metres per second", "accept": [], "why": "Distance over time.", "hint": "Distance over time."}
    return json.dumps({"title": "Speed", "problem": "", "questions": [q]})


def test_yes_starts_a_quiz_on_what_was_lost(him):
    him.scheme()
    him.model.replies = [read(), marked(row(), row(**B)), quiz_round()]
    him.send("Mark my past paper", picture())
    said = words(him.send("yes please"))[-1]
    assert "on where you lost marks" in said and "unit of speed" in said
    prompt = him.model.asked[2][1]
    assert "14 m per second with the unit" in prompt and "gravitational fields" in prompt and him.model.images[2] == []


def test_a_yes_to_something_else_is_no_quiz(him):
    him.scheme()
    him.model.replies = [read(), marked(row(), row(**B)), "They orbit, sir. Shall I tell you more?"]
    him.send("Mark my past paper", picture())
    assert him.brain.quiz._waiting() == "paper"
    him.send("why is that wrong")
    assert him.brain.quiz._waiting() == ""


def test_no_starts_none(him):
    him.scheme()
    him.model.replies = [read(), marked(row(), row(**B))]
    him.send("Mark my past paper", picture())
    assert words(him.send("no"))[-1] in [x.format(user="sir") for x in personality.UNDERSTOOD] and him.brain.quiz._waiting() == ""


def test_another_day(him):
    him.scheme()
    him.model.replies = [read(), marked(row(), row(**B)), quiz_round()]
    him.send("Mark my past paper", picture())
    again = pp.PastPapers(him.papers.route, him.papers.file, "sir", him.brain.photos)
    him.brain.quiz.papers = again.last
    him.brain.photos.forget()
    him.brain.quiz._paper_until = 0
    him.send("quiz me on what I got wrong in my last paper")
    assert "You left out the unit" in him.model.asked[2][1]


def test_a_quiz_on_a_paper_there_never_was(him):
    assert "haven't marked a past paper you lost marks in" in words(him.send("quiz me on what I got wrong in my last paper"))[-1]


@pytest.mark.parametrize("said", ["quiz me on biology", "quiz me on biology paper 1", "quiz me from the paper about photosynthesis", "help me get ready for my physics mock",
    "quiz me on the stuff from the past paper my teacher gave us", "quiz me on the questions in this past paper", "quiz me on what I missed in the lesson on paper chromatography", "quiz me on why plants lost marks"])
def test_other_quizzes_are_as_they_were(him, said):
    him.papers.kept = [{"id": "1", "at": "2026-12-24T10:00:00", "name": "x", "subject": "Physics", "got": 1, "of": 2, "lost": [{"topic": "t", "marks": 1}]}]
    from jarvis.personality import normalize

    assert him.brain.quiz._paper_meant(normalize(said)) is None


@pytest.mark.parametrize("said", ["quiz me on what I got wrong in my last paper", "quiz me on my last past paper", "quiz me on where I lost marks", "quiz me on the marks I lost", "quiz me on what I got wrong in my physics mock"])
def test_these_are_on_the_paper(him, said):
    from jarvis.personality import normalize

    him.papers.kept = [{"id": "1", "at": "2026-12-24T10:00:00", "name": "x", "subject": "Physics", "got": 1, "of": 2, "lost": [{"topic": "t", "marks": 1}]}]
    assert him.brain.quiz._paper_meant(normalize(said))


# ---------- what is said ----------
@pytest.mark.parametrize("said,yes", [
    ("Mark my past paper", True), ("can you mark my physics paper two", True), ("Hey Jarvis, grade this mock exam for me", True), ("mark my answers against the mark scheme", True), ("here's my answers and the mark scheme", True),
    ("mark my physics IA", False), ("mark my homework", False), ("what does this say", False), ("add my mock exams to my calendar", False), ("mark this", False),
    ("explain question 3 from the mark scheme", False), ("I don't understand this and the mark scheme doesn't help", False), ("what's wrong with my working and the mark scheme answer", False),
    ("grade my research paper", False), ("can you grade this essay for my english paper", False), ("how many marks is this question worth on the paper", False), ("how many marks did I get on this mock", True)])
def test_with_photos_what_is_about_a_past_paper(him, said, yes):
    him.brain.away_speaker = types.SimpleNamespace(computer=False)
    him.brain.photos.take(picture())
    assert bool(him.papers.wants(said)) == yes


@pytest.mark.parametrize("said,yes", [("mark my past paper", True), ("can you mark past papers", True), ("mark my physics IA", False), ("mark my essay", False), ("mark that", False), ("print my paper", False), ("mark this email as read", False),
    ("show me my past papers", False), ("show me my past paper marks", True), ("mark the test paper", False), ("help me mark these papers for my class", False), ("can you mark a paper I wrote on climate change", False)])
def test_with_none_he_says_how(him, said, yes):
    assert bool(him.papers.handle(said)) == yes


def test_how_they_are_going(him):
    assert "haven't marked a past paper" in him.papers.handle("how are my past papers going")
    him.scheme()
    him.model.replies = [read(), marked(row(), row(**B))]
    him.send("Mark my past paper", picture())
    assert "4 out of 5" in him.papers.handle("How are my past papers going?") and "gravitational fields" in him.papers.card["text"]


# ---------- finding the mark scheme ----------
@pytest.mark.parametrize("name,want", [
    ("Physics_paper_2__TZ1_HL_markscheme.pdf", {"subject": "Physics", "paper": "2", "level": "HL", "zone": "1"}),
    ("Biology SL P1 Nov 2022 MS.pdf", {"subject": "Biology", "paper": "1", "level": "SL", "month": "November", "year": "2022"}),
    ("chemistry m23 p2 hl mark scheme.docx", {"subject": "Chemistry", "paper": "2", "level": "HL", "month": "May", "year": "2023"})])
def test_what_a_name_says(name, want):
    got = pp.facts(name)
    assert {k: got.get(k) for k in want} == want and pp.is_scheme(name.rsplit(".", 1)[0])


def test_a_file_for_another_paper_does_not_fit():
    want = {"subject": "Physics", "paper": "2", "year": "2023"}
    assert pp.fits(want, {"subject": "Physics", "paper": "2", "year": "2023"}) > pp.fits(want, {"subject": "Physics", "paper": "2"}) > 0
    assert not pp.fits(want, {"subject": "Physics", "paper": "1", "year": "2023"}) and not pp.fits(want, {"subject": "Physics", "paper": "2", "year": "2022"})
    assert not pp.fits(want, {"subject": "Physics"}) and not pp.fits({"paper": "2"}, {"subject": "Physics", "paper": "2"})


def test_switched_off():
    from jarvis.config import load_config

    cfg = load_config()
    cfg.raw = {**cfg.raw, "past_papers": {"enabled": False}}
    assert pp.make_past_papers(cfg, object(), None) is None


def test_a_mark_shifts_the_revision_plan_and_yes_is_still_for_the_quiz(him):
    him.scheme()
    season = him.brain.exam_season
    season.now = him.papers.now
    him.brain.instant("plan my exam season")
    him.brain.instant("physics on 5 May and chemistry on 8 May")
    season.shifted()
    him.papers.answer = lambda *a: (setattr(him.papers, "paper", types.SimpleNamespace(kept_as="1")), him.papers.kept.append(
        {"id": "1", "at": "2026-12-24T10:00:00", "name": "x", "subject": "Physics", "got": 4, "of": 60, "lost": [{"topic": "waves", "marks": 9}]}), f"4 out of 60. {OFFER}")[-1]
    said = him.brain._marked_paper("mark my past paper", Decision("photo", pp.MARK, base=him.papers.route)).text
    assert said == f"4 out of 60. I've moved more time to Physics, after 4 out of 60 in your last past paper. {OFFER}"


def test_bad_saved_marks_do_not_hide_the_other_papers(tmp_path):
    good = {"id": "1", "name": "Physics", "at": "2026-12-21", "subject": "Physics", "got": 4, "of": 5, "lost": []}
    path = tmp_path / "papers.json"
    path.write_text(json.dumps([{"id": "2", "lost": []}, good, dict(good, id="3", lost=[None]), dict(good, id="4", at="?")]))
    papers = pp.PastPapers(None, path)
    assert "4 out of 5" in papers._how("") and papers.kept == [good]
