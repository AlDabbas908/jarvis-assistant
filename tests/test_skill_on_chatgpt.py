"""The user's Claude skills done by ChatGPT while Claude's plan is used up (skill_on_chatgpt.py)."""
import time
from types import SimpleNamespace

import pytest
from test_errands import Claude as ErrandClaude
from test_errands_chatgpt import ChatGPT, Plans, both
from test_skills import DONE, FakeClaude, finish, skills

from jarvis.claude_backend import ClaudeError
from jarvis.codex_backend import CodexError
from jarvis.services import CHATGPT, CLAUDE, LUNA
from jarvis.skill_on_chatgpt import OnChatGPT, folders, has_scripts

MADE = {"say": "Your essay is humanized.", "question": "", "details": "", "files": ["essay.md"], "needs_claude": ""}


def put(home, where, text="---\ndescription: Makes a text sound like them\n---\nRead style.md first.", scripts=()):
    at = home / ".claude" / where
    at.mkdir(parents=True, exist_ok=True)
    (at / "SKILL.md").write_text(text)
    (at / "style.md").write_text("Short sentences.")
    for s in scripts:
        (at / s).parent.mkdir(parents=True, exist_ok=True)
        (at / s).write_text("print(1)")
    return at


@pytest.fixture
def out(tmp_path):
    """Skills whose Claude is out, with a ChatGPT beside it."""
    put(tmp_path, "skills/synced/acct/humanizer-ultra")

    def make(*goes, claude=None, unfit="", **kw):
        gpt, plans = ChatGPT(*goes, unfit=unfit), Plans()
        e = both(tmp_path / "e", ErrandClaude(), gpt, plans=plans)
        e.brain = SimpleNamespace(maker=None)
        s = skills(tmp_path, claude or FakeClaude(error=ClaudeError("x", "limit")), **kw)
        s.other = OnChatGPT(e, tmp_path)
        s.gpt, s.plans = gpt, plans
        return s
    return make


def humanize(t, prompt):
    assert "humanizer-ultra" in prompt and "read_skill" in prompt and "Skill tool" not in prompt and "Chrome" not in prompt
    assert "Read style.md first" in t("read_skill", name="humanizer-ultra") and "Short sentences" in t("read_skill", name="humanizer-ultra", file="style.md")
    t("write_file", name="essay.md", text="Hi.")
    return dict(MADE)


def test_one_goes_on_with_chatgpt_when_claudes_limit_is_hit(out):
    s = out(humanize)
    s.handle("use my humanizer skill on my essay")
    assert finish(s) == "Your essay is humanized. Say open it to see it."
    job = s.jobs[-1]
    assert job["state"] == "done" and job["on"] == CHATGPT and job["files"][0].endswith("essay.md") and list(s.gpt.kw[0]["tools"])
    assert "needs_claude" in s.gpt.kw[0]["schema"]["required"]


def test_one_begins_there_when_claude_is_known_to_be_out(out):
    s = out(humanize, used=lambda: 100.0)
    assert s.handle("use my humanizer skill on my essay") == "Using your humanizer ultra skill with ChatGPT, sir. I'll tell you when it's done."
    assert finish(s).startswith("Your essay") and not s.claude.jobs


def test_asked_for_with_chatgpt_it_goes_there(out):
    s = out(humanize, claude=FakeClaude())
    assert "with ChatGPT" in s.handle("ask ChatGPT to use my humanizer skill on my essay")
    assert finish(s).startswith("Your essay") and not s.claude.jobs


@pytest.mark.parametrize("why, said", [("scripts", "that skill runs programs, which only Claude can"), ("unfit", "ChatGPT can't take jobs here: too old"), ("gone", "ChatGPT can't read that skill here")])
def test_one_that_chatgpt_cannot_do_waits_for_claude_and_he_says_why(out, tmp_path, why, said):
    if why == "scripts":
        put(tmp_path, "skills/synced/acct/humanizer-ultra", scripts=["tools/run.py"])
    elif why == "gone":
        (tmp_path / ".claude/skills/synced/acct/humanizer-ultra/SKILL.md").unlink()
    s = out(unfit="too old" if why == "unfit" else "")
    s.handle("use my humanizer skill on my essay")
    told = finish(s)
    assert told.startswith("Your Claude plan is used up for now, sir, so your humanizer ultra skill waits, as ") and said in told
    assert s.jobs[-1]["put_off"] == "limit" and not s.gpt.prompts


def test_one_that_turns_out_to_need_claude_waits_for_it(out):
    s = out({**MADE, "say": "", "needs_claude": "it has to open their Chrome"})
    s.handle("use my humanizer skill on my essay")
    s.plans._resting[(CLAUDE, "")] = time.time() + 900
    assert "waits, as ChatGPT says it has to open their Chrome." in finish(s) and len(s.gpt.prompts) == 1
    s.claude.error = None
    s.plans._resting.clear()
    assert s._hurry()
    assert finish(s) == DONE["say"] or s.jobs[-1]["state"] == "done"
    assert not s.claude.jobs[-1][2].get("carry_on")  # Claude has heard nothing of it yet


@pytest.mark.parametrize("claude_out", [True, False])
def test_when_chatgpt_fails_too_claude_does_it(out, claude_out):
    s = out(CodexError("no", "limit"), claude=FakeClaude(error=ClaudeError("x", "limit")) if claude_out else FakeClaude())
    if claude_out:
        s.plans._resting[(CLAUDE, "")] = time.time() + 900
        s.handle("use my humanizer skill on my essay")
        assert "ChatGPT couldn't do it either" in finish(s) and len(s.gpt.prompts) == 1
    else:
        s.handle("ask ChatGPT to use my humanizer skill on my essay")
        assert finish(s) and s.jobs[-1]["state"] == "done" and len(s.claude.jobs) == 1


def test_a_question_and_the_answer(out):
    def asks(t, prompt):
        t("write_file", name="half.md", text="half")
        return {**MADE, "files": [], "question": "British or American spelling?"}

    def goes_on(t, prompt):
        assert "You asked them: British or American spelling?\nTheir answer: British" in prompt and "half.md" in prompt
        return humanize(t, prompt)
    s = out(asks, goes_on)
    s.handle("use my humanizer skill on my essay")
    assert "British or American" in finish(s)
    s.answers("British")
    assert finish(s).startswith("Your essay")


def test_cut_off_halfway_chatgpt_finds_what_claude_had_made(out):
    def half(prompt, *, folder, **kw):
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "draft.md").write_text("x")
        raise ClaudeError("x", "limit")

    def goes_on(t, prompt):
        assert "draft.md" in prompt
        return humanize(t, prompt)
    s = out(goes_on)
    s.claude.work = half
    s.handle("use my humanizer skill on my essay")
    assert finish(s).startswith("Your essay")


def test_only_the_skill_that_is_used_can_be_read_and_nothing_is_changed(out, tmp_path):
    put(tmp_path, "skills/brag")
    (tmp_path / "Documents").mkdir()
    (tmp_path / "Documents" / "essay.txt").write_text("mine")

    def go(t, prompt):
        go.said = [t("read_skill", name="brag"), t("run", command="dir"), t("write_file", name="../../Documents/essay.txt", text="x")]
        return dict(MADE)
    s = out(go)
    s.handle("use my humanizer skill on my essay")
    finish(s)
    assert all(x.startswith("! ") for x in go.said) and (tmp_path / "Documents" / "essay.txt").read_text() == "mine"


def test_the_free_plan_has_the_lighter_model(out):
    s = out(CodexError("x", "model"), humanize)
    s.handle("use my humanizer skill on my essay")
    assert finish(s).startswith("Your essay") and s.gpt.kw[1]["model"] == LUNA


def test_where_skills_are(tmp_path):
    own, synced = put(tmp_path, "skills/brag"), put(tmp_path, "skills/synced/acct/docx", scripts=["scripts/pack.py"])
    put(tmp_path, "skills/.trash/old")
    put(tmp_path, "skills/synced/acct/.staging")
    old, new = put(tmp_path, "plugins/synced/acct/ia-grader/skills/ia-grader"), put(tmp_path, "plugins/synced/acct/ia-grader~g2/skills/ia-grader")
    import os
    os.utime(old / "SKILL.md", (1, 1))
    there = folders(tmp_path)
    assert there == {"brag": own, "docx": synced, "ia-grader:ia-grader": new, "ia-grader": new}
    assert has_scripts(synced) and not has_scripts(own)


def test_a_plugins_skill_is_not_taken_for_another_of_the_same_name(out, tmp_path):
    s = out()
    put(tmp_path, "skills/review")
    named = put(tmp_path, "plugins/synced/acct/0f3a-11/skills/check")
    (named.parent.parent / ".claude-plugin").mkdir()
    (named.parent.parent / ".claude-plugin/plugin.json").write_text('{"name": "tidy"}')
    assert s.other._at(folders(tmp_path), "tidy:check") == named
    there = folders(tmp_path)
    assert s.other._at(there, "other-plugin:review") is None and s.other._at(there, "anthropic-skills:review") and s.other._at(there, "review")


def test_after_a_hand_over_nothing_more_goes_to_the_same_person_unasked(out):
    def go(prompt, *, folder, **kw):
        folder.mkdir(parents=True, exist_ok=True)
        s.jobs[-1]["sent"] = [{"key": "omar", "name": "Omar", "text": "I'm late", "files": [], "names": [], "yeses": 0, "got": "sent"}]
        raise ClaudeError("x", "limit")
    s = out(humanize)
    s.claude.work = go
    s.handle("use my humanizer skill on my essay")
    finish(s)
    assert s.jobs[-1]["handed"] and "To Omar: I'm late" in s.gpt.prompts[0] and "in other words either" in s.gpt.prompts[0]


@pytest.mark.parametrize("linked", [False, True])
def test_made_file_keeps_a_previous_draft_or_link_in_the_job_folder(out, tmp_path, linked):
    skill = out().other
    folder = tmp_path / "job"
    folder.mkdir()
    original = tmp_path / "first.docx" if linked else folder / "Essay.docx"
    original.write_bytes(b"before")
    if linked:
        (folder / "Essay.docx").symlink_to(original)
    made = tmp_path / "Essay.docx"
    made.write_bytes(b"after")
    skill.errands.brain.maker = SimpleNamespace(make=lambda *a, **k: {"files": [str(made)]})
    result = skill._make({"folder": str(folder)}, {}, lambda stop: None)
    assert original.read_bytes() == b"before"
    assert "Essay 2.docx" in result and (folder / "Essay 2.docx").read_bytes() == b"after"
