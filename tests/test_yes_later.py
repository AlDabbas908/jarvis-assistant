"""What the user says to something Jarvis asked or offered himself: "done" minutes after a job had them do something, and "well, send it!" to a
file he made and offered."""
import time
from datetime import timedelta
from types import SimpleNamespace

import pytest
from test_errands import ANSWER, RACKETS, Claude, Clock, all_done, errands, ok, wait
from test_whatsapp_files import ask, hands

from jarvis.actions.runner import Action, Plan
from jarvis.conversation import hidden, shown
from jarvis.errands import _done
from jarvis.mood import only_cursing

COPY = "Omar's list is cut off here. Can you copy it into a text file, save that in your Downloads and tell me when it's there?"


def asks(t, prompt):
    t("ask_user", question=COPY, part=1)
    t("progress", part=2, state="done")
    t("progress", part=3, state="done")
    return ANSWER


def waiting(tmp_path, question=COPY, ago=200):
    """A job that asked something `ago` seconds ago, and what it was told then."""
    clock = Clock()
    asking = lambda t, p: (t("ask_user", question=question, part=1), t("progress", part=2, state="done"), t("progress", part=3, state="done"), ANSWER)[-1]
    c = Claude(asking, lambda t, p: (t("progress", part=1, state="done"), ANSWER)[1], ok(1, 2, 3))
    e = errands(tmp_path, c, {**RACKETS, "sends": []}, clock)
    e.act("start", "check Omar's list")
    wait(e, "asking")
    e.tell()
    assert question in e.said[-1]
    job, q, at = e._put
    e._put = (job, q, at - ago)
    clock.t += timedelta(seconds=ago)
    return e, c, job, q


@pytest.mark.parametrize("said", ["done", "Done.", "ok done", "I've saved it", "it's in my Downloads, Omar List.txt", "It's there now", "I just put it in my downloads", "saved", "yes, done", "the file is in my Downloads",
                                  "I did it", "all done", "it's called Omar List", "Okay, it's ready"])
def test_done_answers_the_job_minutes_later(tmp_path, said):
    e, c, job, q = waiting(tmp_path)
    assert e.answers(said) is None and "go on with that" in e.answers(said, late=True)
    wait(e)
    assert len(job["parts"]) == 3 and said.rstrip(".") in q["a"] and said.rstrip(".") in c.prompts[1]


@pytest.mark.parametrize("said", ["is it done?", "it's in the wrong folder", "what's done so far?", "done with maths, now remind me at 6", "play some music", "it's too long, use the other one", "I'm not done yet", "add a table",
                                  "put that in my calendar for friday", "put it on spotify", "the meeting is at 5 so remind me", "saved it, stop the music", "moved it. cancel the job", "it's in my downloads. Now send Omar the report",
                                  "it's in my downloads, and email it to Omar as well", "the file is called report and send it to Omar", "added it to my shopping list", "that's on you", "I'm ready", "there",
                                  "put the references in a table", "put it in the introduction", "the title is in capitals, fix that", "it's in my downloads, send it to Omar", "downloaded the new update, open it"])
def test_what_is_no_answer_is_left_alone(tmp_path, said):
    e, _, job, q = waiting(tmp_path)
    assert not _done(said) and e.answers(said, late=True) is None and q["a"] is None


@pytest.mark.parametrize("question", ["Is 95 dinars too much?", "Should I upload it to your Drive?", "Shall I put Omar's name on the report?"])
def test_done_answers_no_question_that_had_them_do_nothing(tmp_path, question):
    e, _, job, q = waiting(tmp_path, question=question)
    assert e.answers("done", late=True) is None and q["a"] is None
    assert e.for_a_model("done")  # who sees the question, and what was said since


@pytest.mark.parametrize("target", ["add", "change", "answer"])
@pytest.mark.parametrize("said", ["done", "it's in my Downloads, Omar List.txt"])
def test_a_model_makes_no_new_part_of_an_answer(tmp_path, target, said):
    e, c, job, q = waiting(tmp_path)
    assert "go on with that" in e.act(target, "the user has attached the file", words=said)[1]
    wait(e)
    assert len(job["parts"]) == 3 and said in q["a"]


def test_more_for_the_job_is_still_added(tmp_path):
    e, _, job, q = waiting(tmp_path)
    assert "as part 4" in e.act("add", "put a table in it", words="Also put a table in it")[1] and q["a"] is None


def test_an_answer_that_is_not_surely_theirs_asks_again(tmp_path):
    e, _, job, q = waiting(tmp_path)
    said = e.act("answer", "it is saved")[1]
    assert COPY in said and q["a"] is None


def test_the_planner_knows_the_question_for_as_long_as_it_can_be_answered(tmp_path):
    e, _, job, q = waiting(tmp_path)
    assert COPY in e.brief() and "target answer" in e.brief()
    e.now.t += timedelta(hours=4)
    e._put = (job, q, time.monotonic() - 4 * 3600)
    assert "target answer" not in e.brief() and e.answers("done", late=True) is None


def test_after_a_restart_done_still_answers_it(tmp_path):
    e, _, job, q = waiting(tmp_path)
    e._put = None
    assert "go on with that" in e.answers("done", late=True)


def test_a_question_nobody_heard_takes_no_answer(tmp_path):
    e, _, job, q = waiting(tmp_path)
    e.unheard(job)
    assert e.answers("done", late=True) is None and "target answer" not in e.brief()


def test_the_job_hears_which_file_is_new(tmp_path):
    e, c, job, q = waiting(tmp_path)
    there = tmp_path / "Downloads"
    there.mkdir()
    e.out = lambda: there
    (there / "Omar List.txt").write_text("1")
    (there / "half.crdownload").write_text("1")
    old = there / "Old.txt"
    old.write_text("1")
    q["at"] = e.now().isoformat()
    import os

    at = e.now().timestamp()
    os.utime(there / "Omar List.txt", (at + 60, at + 60))
    e.answers("done", late=True)
    wait(e)
    assert "Omar List.txt" in c.prompts[1] and "half" not in c.prompts[1]


# ---------- "well, send it!" ----------
@pytest.fixture
def report(tmp_path, monkeypatch):
    from test_messages import chat

    from jarvis import which_file

    r, app = hands(tmp_path, monkeypatch, chat("Omar"))
    mine = tmp_path / "Chemistry - Citation check for Omar.docx"
    mine.write_text("x")
    monkeypatch.setattr(which_file, "one", lambda said, files, ias=None: SimpleNamespace(path=str(mine), name=mine.name) if "itation" in said else None)
    made = [[mine]]
    r.errands = SimpleNamespace(just_made=lambda: made)
    return r, app, mine, made


@pytest.mark.parametrize("target", ["Chemistry - Citation check for Omar.docx", "it", "the report", "citation check"])
def test_send_it_sends_what_his_job_just_made_after_a_yes(report, target):
    r, app, mine, _ = report
    r.heard = "Well send it!"
    said = ask(r, target, "send")
    assert mine.name in shown(said) and "Omar" in said and "Shall I send it?" in said and not app.sent and not r.pending.allow
    r.answer_pending("yes")
    assert app.sent == [("Omar", mine)]


def test_a_file_only_a_model_chose_is_named_first_and_takes_two_yeses(report):
    r, app, mine, made = report
    made.clear()
    r.heard = "Well send it!"
    said = ask(r, "citation check", "send")
    assert mine.name in shown(said) and "Omar" in said and "Do you mean" in said and mine.name not in hidden(said) + r.pending.question
    assert "Shall I send it?" in r.answer_pending("yes") and not app.sent
    r.answer_pending("yes")
    assert app.sent == [("Omar", mine)]


def test_no_to_that_file_sends_nothing(report):
    r, app, _, made = report
    made.clear()
    r.heard = "send it to Omar"
    ask(r, "citation check", "send")
    r.answer_pending("no")
    assert not app.sent and not r.awaiting()


@pytest.mark.parametrize("said", ["Read Omar's last message", "what does the page say", "oh my god", "Read Omar's last WhatsApp message", "what did Omar send me?", "Did Omar forward anything?", "what does the page say about how to share a folder"])
def test_what_was_no_request_to_send_offers_no_file(report, said):
    r, app, _, _ = report
    r.heard = said
    assert "name of the file yourself" in ask(r, "citation check", "send") and not r.awaiting() and not app.sent


def test_two_files_of_a_job_are_not_guessed_between(report, tmp_path):
    r, app, mine, made = report
    made[0].append(tmp_path / "Other.docx")
    r.heard = "send it"
    assert "Shall I send it" not in ask(r, "it", "send") and not app.sent


@pytest.mark.parametrize("offered", [False, True])
def test_it_is_the_file_just_opened_unless_he_offered_his_own(report, monkeypatch, offered):
    from jarvis import chat_files, which_file

    r, app, mine, _ = report
    other = mine.with_name("Essay.docx")
    other.write_text("x")
    found = SimpleNamespace(path=str(other), name=other.name)
    r.files = SimpleNamespace(just_found=lambda: found)
    monkeypatch.setattr(which_file, "one", lambda *a, **k: found)
    monkeypatch.setattr(chat_files, "_offered", lambda brain: offered)
    r.heard = "send it to Omar"
    assert (mine if offered else other).name in shown(ask(r, "it", "send")) and not app.sent


def test_a_yes_counts_when_he_offered_to_send_it():
    from jarvis.chat_files import _wants_it_sent
    from jarvis.conversation import Conversation

    talk = Conversation(5)
    talk.append(("did you send it?", "No, sir. The report is in your Downloads, and I’ll send it on WhatsApp only if you say so."))
    assert _wants_it_sent(SimpleNamespace(history=talk), "yes") and all(_wants_it_sent(None, t) for t in ("Well send it!", "can you send it to Omar", "please send it", "yes, send it"))
    talk.append(("read it", "Omar says: send me the file."))
    assert not _wants_it_sent(SimpleNamespace(history=talk), "yes")


# ---------- in the whole of him ----------
@pytest.fixture
def brain(tmp_path, monkeypatch):
    pytest.importorskip("PIL")
    import together

    b = together.everything(tmp_path, monkeypatch)[0]
    e, _, job, q = waiting(tmp_path / "mine")
    e.brain = b
    b.errands = b.actions.errands = e
    b.history.append(("(a longer job of the user's)", f"A question about the list, sir. {COPY}"))
    return b


def test_done_goes_to_the_job_in_the_whole_of_him(brain):
    q = brain.errands.jobs[0]["questions"][0]
    r = brain.instant("done")
    assert r and "go on with that" in r.text and q["a"] == "done" and len(brain.errands.jobs[0]["parts"]) == 3


def test_done_after_something_else_was_said_goes_to_the_planner(brain):
    q = brain.errands.jobs[0]["questions"][0]
    brain.history.append(("what's 2 plus 2", "Four, sir."))
    assert not brain.instant("done") and q["a"] is None
    assert brain.local_route("done").route == brain.actions_route
    with brain.deeds.request(new=True):
        brain.always_allow.begin("done")
        assert "go on with that" in brain.actions.run(Plan(actions=[Action("errand", "answer", text="done")]))


@pytest.mark.parametrize("whose", ["on_schedule", "perhaps_not_me"])
def test_only_the_user_says_it_is_done(brain, monkeypatch, whose):
    monkeypatch.setattr(brain, whose, True)
    brain.instant("done")
    e = brain.errands
    assert e.jobs[0]["questions"][0]["a"] is None
    e.act("answer", "done")  # asked again, which opens the question to nobody else
    brain.instant("sure, the second one")
    assert e.jobs[0]["questions"][0]["a"] is None


def test_nothing_said_yet_is_no_trouble(brain):
    brain.history.clear()
    assert not brain._still_on_it() and brain.local_route("done")


def test_done_after_a_newer_question_is_not_the_jobs(brain):
    with brain.deeds.request(new=True):
        brain.actions._ask("Which Omar: Omar Haddad or Omar Nasser?", lambda: "Sent.")
    brain.instant("done")
    assert brain.errands.jobs[0]["questions"][0]["a"] is None


@pytest.mark.parametrize("said, only", [("oh my fucking god", True), ("for fuck's sake, Jarvis", True), ("ugh", True), ("send the damn file", False), ("damn it, send it", False), ("what the hell is a mole", False), ("is this", False), ("god, no", False), ("hell no", False)])
def test_swearing_alone_is_no_request(said, only):
    assert only_cursing(said) == only


def test_swearing_does_not_try_what_failed_again(brain):
    brain.actions._undone = (time.time(), [Action("whatsapp_file", "it", text="send", to="Omar")])
    r = brain.instant("oh my fucking god")
    assert "I'm sorry" in r.text and "haven't tried it again" in r.text
    brain.actions._undone = (0.0, [])
    r = brain.instant("oh my fucking god")
    assert not r or "tried it again" not in r.text
