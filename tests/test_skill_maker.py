"""Teaching him a skill aloud, phrases that stand for skills, and a skill meant by what it does (skill_maker.py, skills.py)."""
import json

import pytest
import yaml
from test_skills import FakeClaude, finish, skills

from jarvis.skill_maker import SkillMaker


@pytest.fixture
def made(tmp_path):
    s = skills(tmp_path)
    s.selected, s.clock = "", 0.0
    s.highlighted = lambda: s.selected
    m = SkillMaker(s, tmp_path / "taught.json", clock=lambda: s.clock)
    s.phrases, s.theirs = m.meant, lambda: m.phrases
    return m


def text_of(m, folder):
    return (m.folder / folder / "SKILL.md").read_text("utf-8")


def test_he_asks_for_what_is_missing_and_keeps_it_on_a_yes(made):
    assert "what it should do" in made.handle("Can I teach you a skill?") and made.listening
    assert "What shall I call it" in made.handle("Turn my notes into questions with one-line answers, ten at most") and not made.listening
    said = made.handle("Call it revision cards")
    assert said == "Here's your revision cards skill, sir. Shall I keep it?" and "ten at most" in made.card["text"]
    assert not (made.folder / "revision-cards").exists()
    assert "use my revision cards skill" in made.handle("Yes please")
    front = yaml.safe_load(text_of(made, "revision-cards").split("---")[1])
    assert front["name"] == "revision-cards" and "ten at most" in front["description"] and len(front["description"]) <= 1024
    assert made.skills.find("revision cards") == "revision-cards" and "revision-cards" in made.skills.own()
    assert "Using your revision cards skill" in made.skills.handle("use my revision cards skill on this")
    assert SkillMaker(made.skills, made.file).taught == made.taught


@pytest.mark.parametrize("said,name", [
    ("Learn a new skill called flashcards: turn my notes into short questions", "flashcards"),
    ("Make me a skill named lab report check that looks for missing units and errors", "lab report check"),
    ("I want to teach you a new skill called feedback, tell me what is weak in my essay", "feedback")])
def test_all_of_it_at_once(made, said, name):
    assert made.handle(said) == f"Here's your {name} skill, sir. Shall I keep it?"
    assert made.handle("keep it") and made.taught


def test_nothing_is_kept_without_a_yes(made):
    made.handle("Learn a new skill called flashcards: turn my notes into short questions")
    assert made.handle("what's the weather") is None and made.handle("yes") is None
    made.handle("Learn a new skill called flashcards: turn my notes into short questions")
    assert "haven't kept it" in made.handle("no thanks")
    made.handle("teach you a skill")
    made.skills.clock += 1000
    assert made.handle("turn my notes into short questions") is None and not made.taught and not (made.folder / "flashcards").exists()


def test_what_is_highlighted_goes_in_as_an_example(made):
    made.skills.selected = "Q: What is an enzyme?\n---\nA: A catalyst."
    made.handle("Learn a new skill called cards: write questions the way this one is written")
    made.handle("yes")
    assert "> Q: What is an enzyme?\n> ---" in text_of(made, "cards")
    made.handle("Learn a new skill called plain: write questions about my own notes")
    made.handle("yes")
    assert "enzyme" not in text_of(made, "plain")


def test_a_skill_of_the_users_own_is_never_touched(made):
    (made.folder / "brag" / "SKILL.md").write_text("mine", encoding="utf-8")
    assert "There's a skill called brag already" in made.handle("Learn a new skill called brag: say how good my work is")
    assert made.handle("boasting").startswith("Here's your boasting skill")
    made.handle("no")
    assert "isn't one I was taught here" in made.handle("Forget my brag skill")
    assert "isn't one I was taught here" in made.handle("Change my humanizer skill so that it is shorter")
    assert text_of(made, "brag") == "mine"


def test_changing_and_forgetting_one(made):
    made.handle("Learn a new skill called flashcards: turn my notes into short questions")
    made.handle("yes")
    assert "Shall I keep the change" in made.handle("Change my flashcards skill so that there are only ten")
    made.handle("yes")
    made.handle("Change my flashcards skill to use simple words")
    made.handle("yes")
    text = text_of(made, "flashcards")
    assert text.count("## Changed since") == 1 and text.index("There are only ten.") < text.index("Use simple words.")
    (made.folder / "flashcards" / "SKILL.md").write_text(text + "more", encoding="utf-8")
    assert "has been changed since I wrote it" in made.handle("Forget my flashcards skill")
    (made.folder / "flashcards" / "SKILL.md").write_text(text, encoding="utf-8")
    assert "forgotten your flashcards skill" in made.handle("Forget my flashcards skill")
    assert not (made.folder / "flashcards").exists() and not made.skills.find("flashcards")


@pytest.mark.parametrize("said", ["how do I improve my speaking skills", "add a skill to my CV", "learn new skills to get a job", "forget my speaking skill", "teach me a skill", "what skills can you use",
                                  "improve my writing skill so I get better marks", "when I say school time, open Toddle", "create a skill tree for my game"])
def test_what_is_not_about_teaching(made, said):
    assert made.handle(said) is None


def test_only_at_the_computer(made):
    assert "at the computer" in made.handle("Learn a new skill called flashcards: turn my notes into short questions", here=False)
    assert made.handle("what's the weather", here=False) is None and not made.waiting


# ---------- phrases ----------
def test_a_phrase_stands_for_skills_in_order(made):
    said = made.handle("When I say polish my essay, use my humanizer skill and then my IA grader skill")
    assert said == "Very good, sir. When you say polish my essay, I'll use your humanizer ultra and then your IA grader skills."
    s = made.skills
    assert s.handle("Polish my essay on Othello").startswith("Using your humanizer ultra and IA grader skills")
    finish(s)
    prompt = s.claude.jobs[0][0]
    assert "`humanizer-ultra:humanizer-ultra`, then `ia-grader:ia-grader`" in prompt and "Othello" in prompt
    assert s.handle("polish my shoes") is None
    s.listed()
    assert "polish my essay" in s.card["text"]
    assert SkillMaker(s, made.file).phrases == made.phrases
    assert made.handle("Forget what I mean by polish my essay") == "Forgotten, sir." and s.handle("polish my essay") is None


def test_a_phrase_for_a_skill_that_is_not_there(made):
    assert "don't know a skill called cooking" in made.handle("when I say dinner time use my cooking skill") and not made.phrases


def test_a_damaged_file_is_no_trouble(made):
    made.file.write_text(json.dumps({"taught": 3}), encoding="utf-8")
    assert SkillMaker(made.skills, made.file).taught == {}


# ---------- by what it does ----------
@pytest.mark.parametrize("said,names", [
    ("humanize my history essay", ["humanizer-ultra"]), ("can you humanise this", ["humanizer-ultra"]), ("grade my physics IA", ["ia-grader"]), ("mark my economics IA", ["ia-grader"]),
    ("humanize my physics IA and grade it", ["humanizer-ultra", "ia-grader"]),
    ("make a new version of my physics IA, humanize it and grade it, then tell me how it went", ["humanizer-ultra", "ia-grader"]),
    ("grade my essay", []), ("humanize", []), ("humanize my essay and email it to Sara", []), ("mark my physics IA as done", []), ("make a new version of my physics IA", []),
    ("tutor me in maths", []), ("what is a humanizer", []), ("write an essay", [])])
def test_a_skill_is_meant_by_what_it_does(tmp_path, said, names):
    assert [n.split(":")[-1] for n in skills(tmp_path).by_deed(said)] == names


def test_nothing_is_meant_without_such_a_skill(tmp_path):
    s = skills(tmp_path)
    s._names = [n for n in s._names if "humanizer" not in n]
    assert s.by_deed("humanize my essay") == [] and s.handle("humanize my essay") is None


@pytest.mark.parametrize("name,said", [("vault-builder", "build me a vault for Biology"), ("day-planner", "plan my day"), ("email-writer", "write an email to Sara"), ("alarm-setter", "set an alarm for 7")])
def test_what_he_does_himself_stays_his(tmp_path, name, said):
    s = skills(tmp_path)
    (tmp_path / ".claude/skills" / name).mkdir()
    s._names = [*s._names, name]
    assert s.by_deed(said) == []


def test_the_draft_he_knows_of_is_passed_on(tmp_path):
    s = skills(tmp_path, FakeClaude(), draft=lambda request: "Their newest draft is C:/x.docx" if "IA" in request else "")
    s.handle("grade my physics IA")
    finish(s)
    assert "Their newest draft is C:/x.docx" in s.claude.jobs[0][0]
