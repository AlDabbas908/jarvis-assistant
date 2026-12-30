"""A whole IA as a longer job (ia_thread.py, errands.py)."""
from pathlib import Path

import pytest
from test_errands import ANSWER, Claude, errands, ok, wait

from jarvis import ia_thread as ia
from jarvis.codex_backend import CodexError

ASKED = "Write me an economics IA, do the research, perfect it and grade it"
PLAN = {"title": "x", "say": "x", "parts": [{"what": "x", "check": "x"}], "sends": [], "uses": [], "questions": ["Which one?"]}
MOST = [3, 2, 3, 3, 3]


@pytest.mark.parametrize("said,subject,how,chosen", [
    (ASKED, "economics", "write", False), ("write an Economics HL internal assessment about https://news.example/a", "economics", "write", True),
    ("Can you do my maths IA on the shape of a football", "maths", "write", True), ("perfect my economics IA", "economics", "improve", False),
    ("polish my business IA and send it to dad", "business management", "improve", False), ("draft a full physics IA", "physics", "write", False), ("write me an IA for economics", "economics", "write", False), ("While I'm at school write me an economics IA", "economics", "write", False), ('write me a really good economics IA', "economics", "write", False), ('write a 12 page maths IA', "maths", "write", False), ('improve my economics IA until it gets a 7', "economics", "improve", False), ('research and write an economics IA', "economics", "write", False), ('write an economics IA in the cloud', "economics", "write", False), ('write me an economics IA so I can hand it in', "economics", "write", False), ("Hey Jarvis, while I'm at school, can you please write me an economics IA and grade it?", "economics", "write", False)])
def test_what_is_a_whole_ia(said, subject, how, chosen):
    assert ia.wanted(said) == {"subject": subject, "how": how, "chosen": chosen}


@pytest.mark.parametrize("said", ["make a plan for my economics IA", "write an economics IA outline", "write an email about my economics IA", "don't write my economics IA", "make flashcards for the economics IA",
                                  "how is my economics IA going", "write my english IA", "do my economics homework", "make an economics IA timeline",
                                  "How do you write a good economics IA?", "Did Omar write an economics IA?", "when do I have to do the economics IA", "write the economics IA conclusion", "prepare an economics IA presentation",
                                  "When you do an economics IA what matters most?", "Before we write an economics IA, what should I read first?", "Would you write a business IA yourself or get a tutor?",
                                  "Make an economics IA study guide", "Make a physics IA to do list", "Create a biology IA quiz for me", "make the math aa hl IA mark scheme", "do the chemistry IA lab report",
                                  "improve my physics IA grade", "Do the physics IA tomorrow", "when you write an economics IA do you need three articles",
                                  "make my economics IA shorter", "remind me to do my economics IA tomorrow", "I don't want you to write my economics IA"])
def test_what_is_not(said):
    assert ia.wanted(said) is None


def marks(*each, fixes=("Explain the shift of supply.",), wrong=()):
    return {"criteria": [{"name": n, "mark": m, "why": "because"} for (n, _, _), m in zip(ia.SUBJECTS["economics"][3], each)], "fixes": list(fixes), "wrong": list(wrong)}


def writes(n, *parts):
    def go(t, prompt):
        go.prompt = prompt
        folder = Path(t.folder)
        (folder / f"Draft {n}.docx").write_text(f"draft {n}")
        for p in parts:
            t("progress", part=p, state="done", note="fine")
        return ANSWER
    return go


class Writer(Claude):
    """Claude, whose every go is played in turn, and is told where the job's folder is."""

    def work(self, prompt, *, folder=None, **kw):
        go = self.goes[0]
        if callable(go):
            def with_folder(t, prompt, go=go):
                t.folder = folder
                return go(t, prompt)
            self.goes[0] = with_folder
        return super().work(prompt, folder=folder, **kw)


def begun(tmp_path, *goes, answer="https://news.example/tax", plan=PLAN, asked=ASKED, **kw):
    e = errands(tmp_path, Writer(*goes), plan, **kw)
    kind, said = e.act("start", asked)
    if answer:
        assert kind == "ask" and "Which article" in said
        e.runner.answer_pending(answer)
    return e


def test_it_is_written_marked_and_mended_until_nothing_more_comes_of_it(tmp_path):
    second = writes(2, 5)
    e = begun(tmp_path, writes(1, 1, 2, 3, 4), ok(1, 2, 3, 4), marks(1, 1, 2, 2, 1), second, marks(2, 2, 2, 2, 2, fixes=["Weigh the losers too."]), writes(3, 6), marks(2, 1, 2, 2, 2))
    job = wait(e)
    e.close()
    assert job["title"] == "the economics IA" and [r["total"] for r in job["ia"]["rounds"]] == [7, 10, 9]
    assert Path(job["files"][0]).name == "Draft 2.docx"  # the best, not the last
    assert "Explain the shift of supply." in second.prompt
    said = e._account(job)
    assert "Draft 2 is the one to read" in said and "10 out of 14, up from 7, after 3 markings" in said and "not your teacher's" in said
    written = (Path(job["folder"]) / ia.RECORD).read_text(encoding="utf-8")
    assert "written by AI" in written and "news.example/tax" in written and "| Total (of 14) | 7 | 10 | 9 |" in written
    assert job["say"] in said and "Draft 2 is the one to read" in job["say"]  # his display says the same
    marker = e.claude.prompts[2]
    assert "Draft 1.docx" in marker and "fine" not in marker  # it isn't told what the writer says of it


def test_only_the_draft_to_read_goes_to_downloads(tmp_path):
    """Not five drafts and his notes, side by side."""
    downloads = tmp_path / "Downloads"
    downloads.mkdir()

    def first(t, prompt):
        for name in ("Draft 1.docx", "Sources.md", "Articles.md"):
            (Path(t.folder) / name).write_text(name)
        for n in (1, 2, 3, 4):
            t("progress", part=n, state="done", note="fine", files=["Draft 1.docx", "Sources.md", "Articles.md"])
        return ANSWER

    def second(t, prompt):
        (Path(t.folder) / "Draft 2.docx").write_text("better")
        t("progress", part=5, state="done", note="fine", files=["Draft 2.docx"])
        return ANSWER
    e = begun(tmp_path, first, ok(1, 2, 3, 4), marks(1, 1, 2, 2, 1), second, marks(3, 2, 3, 3, 3, fixes=[]), answer="")
    e.out = lambda: downloads
    e.runner.answer_pending("https://news.example/tax")
    job = wait(e)
    e.close()
    assert sorted(f.name for f in downloads.iterdir()) == ["Draft 2.docx", "Sources.md", ia.RECORD]
    assert Path(e.results(job)[0]) == downloads / "Draft 2.docx" and (Path(job["folder"]) / "Draft 1.docx").exists()


def test_what_the_writer_says_of_marks_is_left_out():
    """Seen in a real try: it wrote "Draft 3 hasn't been marked yet" before that was marked."""
    job = {"ia": {"subject": "economics", "rounds": [{"draft": 3, "total": 14, "marks": [], "fixes": [], "wrong": []}]}, "say": "Draft 3 of your economics IA is ready. Draft 3 hasn't been marked yet. You still need to fill in the commentary number."}
    said = ia.in_all(job)
    assert "Draft 3 is the one to read" in said and "hasn't been marked" not in said and said.endswith("You still need to fill in the commentary number.")


def test_it_stops_when_there_is_nothing_to_gain(tmp_path):
    e = begun(tmp_path, writes(1, 1, 2, 3, 4), ok(1, 2, 3, 4), marks(*MOST, fixes=()))
    job = wait(e)
    e.close()
    assert len(job["parts"]) == 4 and "14 out of 14, after one marking" in e._account(job)


def test_what_is_made_up_is_mended_even_with_full_marks_and_told_if_it_stays(tmp_path):
    bad = marks(*MOST, fixes=(), wrong=["The 12 percent isn't in the article."])
    e = begun(tmp_path, writes(1, 1, 2, 3, 4), ok(1, 2, 3, 4), bad, writes(2, 5), bad)
    job = wait(e)
    e.close()
    assert "One thing in it I couldn't confirm" in e._account(job) and "Not confirmed: The 12 percent" in ia.table(job["ia"])


def test_the_article_is_theirs_to_choose(tmp_path):
    seen = {}

    def asks(t, prompt):
        seen["prompt"] = prompt
        seen["tries"] = [t("progress", part=1, state="done", note="I took one"), t("progress", part=2, state="doing")]
        t("ask_user", question="A fuel tax, a rent cap or a rate rise?", part=1)
        return ANSWER
    e = begun(tmp_path, asks, writes(1, 1, 2, 3, 4), ok(1, 2, 3, 4), marks(*MOST, fixes=()), answer="find some")
    job = wait(e, "asking")
    assert "for the user to choose" in seen["tries"][0] and "The first part comes first" in seen["tries"][1]
    assert "haven't settled on an article" in seen["prompt"] and len(e.claude.prompts) == 1
    e._answered(job, job["questions"][0], "The rent cap")
    job = wait(e)
    e.close()
    assert job["state"] == "done" and "The rent cap" in (Path(job["folder"]) / ia.RECORD).read_text(encoding="utf-8")


def test_without_a_choice_nothing_is_written(tmp_path):
    e = begun(tmp_path, lambda t, prompt: t("ask_user", question="Which of the three?", part=1) and ANSWER, answer="you pick")
    job = wait(e, "asking")
    job["questions"][0]["a"] = "(no answer)"  # as _due does after some hours
    job["state"] = "waiting"
    e._go()
    job = wait(e)
    e.close()
    assert [p["state"] for p in job["parts"]] == ["waiting"] * 4 and len(e.claude.prompts) == 1


def test_nothing_is_sent_before_the_last_marking(tmp_path):
    said = []

    def early(t, prompt):
        said.append(t("send", kind="email", to="dad", subject="IA", text="Here it is."))
        return writes(1, 1, 2, 3, 4)(t, prompt)

    def sends(t, prompt):
        t("send", kind="email", to="dad", subject="IA", text="Here it is.", files=["Draft 1.docx"])
        t("progress", part=5, state="done", note="sent")
        return ANSWER
    e = begun(tmp_path, early, ok(1, 2, 3, 4), marks(*MOST, fixes=()), sends, ok(5), plan={**PLAN, "sends": [{"kind": "email", "to": "dad", "what": "the IA"}]}, asked=ASKED + " and email it to my dad")
    e.runner.answer_pending("yes")
    job = wait(e)
    e.close()
    assert "before the last marking" in said[0] and "from draft 1" in job["parts"][4]["what"] and len(e.runner.outlook.sent) == 1


def test_no_mark_is_told_as_none(tmp_path):
    e = begun(tmp_path, writes(1, 1, 2, 3, 4), ok(1, 2, 3, 4), CodexError("no", "other"), CodexError("no", "other"))
    job = wait(e)
    e.close()
    assert not job["ia"]["rounds"] and "couldn't get it marked" in e._account(job)


def test_a_mark_with_a_criterion_missing_counts_for_nothing():
    job = {"ia": {"subject": "economics"}}
    got = marks(9, 2, 3, 3, 3)
    assert ia.marked(job, got, 1)["total"] == 14  # never more than there is to get
    got["criteria"].pop()
    assert ia.marked(job, got, 1) is None


def test_their_own_draft_is_made_better_as_a_copy(tmp_path):
    e = errands(tmp_path, Writer(writes(1, 1), ok(1), marks(*MOST, fixes=())), PLAN)
    assert "Your own file stays as it is" in e.act("start", "perfect my economics IA")[1]
    job = wait(e)
    e.close()
    assert len(job["parts"]) == 1 and "copy of the student's own" in (Path(job["folder"]) / ia.RECORD).read_text(encoding="utf-8")


def test_a_document_he_made_for_it_becomes_the_draft(tmp_path):
    made = tmp_path / "Fuel tax.docx"
    made.write_text("x")
    job = {"folder": str(tmp_path), "parts": [{"state": "done", "first": True}, {"state": "doing", "draft": True}, {"state": "todo"}], "ia": {"subject": "economics", "rounds": []}}
    assert ia.newest(tmp_path) is None and Path(ia.as_draft(job, [str(made)])).name == "Draft 1.docx" and ia.newest(tmp_path)[0] == 1
    job["ia"]["rounds"], job["parts"][1]["state"] = [{"draft": 1}], "todo"
    assert ia.as_draft(job, [str(made)]) is None  # what is made while it is planned is no draft
    job["parts"].append({"state": "doing", "marked": True})
    assert Path(ia.as_draft(job, [str(made)])).name == "Draft 2.docx"


def test_a_whole_one_goes_to_a_job_and_writing_theirs_for_them_does_not():
    from types import SimpleNamespace

    from jarvis.brain import Brain

    b = SimpleNamespace(errands=SimpleNamespace(cloud=None), actions_route="pc", cfg=SimpleNamespace(routes={"pc"}), quizzing=lambda: False, noting=lambda: False, pipelines=None, missions=None)
    job = Brain._errand_job(b, ASKED)
    assert (job.tool, job.target, job.text) == ("errand", "start", ASKED)
    assert Brain._errand_job(b, "Perfect my economics IA").target == "start" and Brain._errand_job(b, "Write my economics IA for me") is None


@pytest.mark.parametrize("said,settled", [("https://news.example/tax", True), ("I'm not sure", False), ("let me think", False), ("whatever", False), ("something about inflation", False), ("the one on the fuel tax", False)])
def test_only_an_address_settles_the_article_beforehand(said, settled):
    job = {"ia": {"subject": "economics", "chosen": False}, "parts": [{"first": True}], "answers": [["Which?", said]], "questions": []}
    assert ia.chosen(job) is settled


def test_a_draft_from_before_a_change_is_not_the_one_they_get(tmp_path):
    def changes(t, prompt):
        e.change(None, "Use the rent cap article instead")
        return writes(2, 5)(t, prompt)
    e = begun(tmp_path, writes(1, 1, 2, 3, 4), ok(1, 2, 3, 4), marks(2, 2, 2, 2, 2), changes, marks(1, 2, 2, 2, 2, fixes=()))
    job = wait(e)
    e.close()
    assert "Draft 2 is the one to read" in e._account(job) and "rent cap" in (Path(job["folder"]) / ia.RECORD).read_text(encoding="utf-8")


def test_a_marking_that_failed_is_tried_once_more(tmp_path):
    e = begun(tmp_path, writes(1, 1, 2, 3, 4), ok(1, 2, 3, 4), CodexError("no", "other"), marks(*MOST, fixes=()))
    job = wait(e)
    e.close()
    assert [r["total"] for r in job["ia"]["rounds"]] == [14]


def test_the_draft_with_their_change_is_theirs_even_if_it_could_not_be_marked(tmp_path):
    def changes(t, prompt):
        e.change(None, "Use the rent cap article instead")
        return writes(2, 5)(t, prompt)
    e = begun(tmp_path, writes(1, 1, 2, 3, 4), ok(1, 2, 3, 4), marks(2, 2, 2, 2, 2), changes, CodexError("no", "other"), CodexError("no", "other"))
    job = wait(e)
    e.close()
    assert Path(job["files"][0]).name == "Draft 2.docx" and not any(f.endswith("Draft 1.docx") for f in job["files"])
    assert "Draft 2 is the one to read" in e._account(job) and "couldn't get that one marked" in e._account(job) and "out of 14" not in e._account(job)


def test_a_change_when_only_the_sending_is_left_gets_another_draft_and_no_other_is_sent(tmp_path):
    said = []

    def sends(t, prompt):
        assert "draft 2 is the one they get" in prompt.lower()
        said.append(t("send", kind="email", to="dad", subject="x", text="here", files=["Draft 1.docx"]))
        e.change(None, "Make it about renters")
        said.append(t("send", kind="email", to="dad", subject="x", text="here", files=["Draft 2.docx"]))
        return ANSWER

    def last(t, prompt):
        said.append(t("send", kind="email", to="dad", subject="x", text="here", files=["Draft 3.docx"]))
        n = len(e.jobs[0]["parts"])
        for i in range(1, n + 1):
            if e.jobs[0]["parts"][i - 1]["state"] != "done":
                t("progress", part=i, state="done", note="fine")
        return ANSWER
    e = begun(tmp_path, writes(1, 1, 2, 3, 4), ok(1, 2, 3, 4), marks(1, 1, 1, 1, 1), writes(2, 5), marks(*MOST, fixes=()), sends, writes(3, 7), marks(1, 2, 2, 2, 2, fixes=()), last, ok(*range(1, 9)),
              plan={**PLAN, "sends": [{"kind": "email", "to": "dad", "what": "the IA", "files": True}]}, asked=ASKED + " and email it to my dad")
    e.runner.answer_pending("yes")
    job = wait(e)
    e.close()
    assert "Send draft 2" in said[0] and "before the last marking" in said[1] and not said[2].startswith("!"), said
    assert "Draft 3 is the one to read" in e._account(job) and job["parts"][5]["what"].endswith("from draft 3") and [p["state"] for p in job["parts"]].count("done") == len(job["parts"])


def test_a_change_while_it_is_marked_gets_a_draft_of_its_own(tmp_path):
    def marking(t, prompt):
        e.change(None, "Use the rent cap article instead")
        return marks(*MOST, fixes=())
    third = writes(2, 5)
    e = begun(tmp_path, writes(1, 1, 2, 3, 4), ok(1, 2, 3, 4), marking, third, marks(1, 1, 1, 1, 1, fixes=()))
    job = wait(e)
    e.close()
    assert "rent cap" in third.prompt and ia.best(job["ia"])["draft"] == 2


def test_with_the_first_part_skipped_the_others_go_on(tmp_path):
    def skips(t, prompt):
        e.skip(e.jobs[0], "the first part")
        t.said = t("progress", part=2, state="doing")
        assert not t.said.startswith("!")
        return writes(1, 2, 3, 4)(t, prompt)
    e = begun(tmp_path, skips, ok(2, 3, 4), marks(*MOST, fixes=()))
    job = wait(e)
    e.close()
    assert len(job["ia"]["rounds"]) == 1


def test_skipping_the_mending_ends_it(tmp_path):
    def skips(t, prompt):
        e.skip(e.jobs[0], "step five")
        return ANSWER
    e = begun(tmp_path, writes(1, 1, 2, 3, 4), ok(1, 2, 3, 4), marks(1, 1, 1, 1, 1), skips)
    job = wait(e)
    e.close()
    assert job["ia"]["settled"] and ia.best(job["ia"])["draft"] == 1


def test_sending_that_was_added_on_the_way_waits_for_the_marking(tmp_path):
    def adds(t, prompt):
        e.add("also email it to dad")
        writes(1, 1, 2, 3, 4)(t, prompt)
        t("progress", part=5, state="doing")
        assert t("send", kind="email", to="dad", subject="IA", text="Here.").startswith("! Nothing of it goes")
        t("progress", part=5, state="waiting", note="after the marking")
        return ANSWER

    def sends(t, prompt):
        t("send", kind="email", to="dad", subject="IA", text="Here.")
        t("progress", part=5, state="done", note="kept")
        return ANSWER
    e = begun(tmp_path, adds, ok(1, 2, 3, 4), marks(*MOST, fixes=()), sends, ok(5))
    job = wait(e)
    e.close()
    assert len(job["tray"]) + len(job["sent"]) == 1 and len(job["parts"]) == 5


def test_one_that_failed_still_says_what_ai_did(tmp_path):
    def trouble(t, prompt):
        writes(1, 1, 2)(t, prompt)
        e.jobs[0]["strikes"] = 9
        raise RuntimeError("no luck")
    e = begun(tmp_path, trouble)
    job = wait(e)
    e.close()
    assert (Path(job["folder"]) / ia.RECORD).exists() and any(f.endswith("Draft 1.docx") for f in job["files"])


def test_a_change_at_the_turn_limit_ends(tmp_path):
    def last(t, prompt):
        writes(1, 1, 2, 3, 4)(t, prompt)
        e.jobs[0]["turns"] = 999
        e.change(None, "Use the rent cap article instead")
        return ANSWER
    e = begun(tmp_path, last, ok(1, 2, 3, 4), marks(1, 1, 1, 1, 1), *[ok(1, 2, 3, 4)] * 3)
    job = wait(e)
    e.close()
    assert len(job["parts"]) <= 5


def test_news_that_changes_nothing_keeps_the_marking(tmp_path):
    def marking(t, prompt):
        e.add("make a one page summary too")
        return marks(*MOST, fixes=())
    e = begun(tmp_path, writes(1, 1, 2, 3, 4), ok(1, 2, 3, 4), marking, writes(1, 5), ok(5))
    job = wait(e)
    e.close()
    assert [r["draft"] for r in job["ia"]["rounds"]] == [1] and not job["ia"]["rounds"][0].get("old")


def test_making_another_document_never_overwrites_an_unmarked_draft(tmp_path):
    old, new = tmp_path / "Draft 1.docx", tmp_path / "Essay.docx"
    old.write_bytes(b"original")
    new.write_bytes(b"revision")
    job = {"folder": str(tmp_path), "parts": [{"state": "doing", "draft": True}], "ia": {"rounds": []}}
    result = ia.as_draft(job, [str(new)])
    assert old.read_bytes() == b"original" and Path(result).read_bytes() == b"revision"
    assert ia.newest(tmp_path) == (2, Path(result))
