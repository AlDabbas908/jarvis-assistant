"""A yes to a question that a job has asked (skills.py): it goes to the job that asked, however much more is said with it, and to nothing else."""
import time
from types import SimpleNamespace

import pytest
from test_skills import DONE, FakeClaude, finish, skills

from jarvis.actions.pc import ActionError
from jarvis.actions.runner import Action, Plan

ASKED = {**DONE, "say": "", "question": "Shall I send Omar the three reports as text messages instead?"}
YES = "Yes, and tell the Jarvis project that it couldn't send the files."
AGAIN = "Yes, send Omar the three finished reports as text messages."


def waiting(tmp_path, *answers, said="use my IA grader skill on Omar's essays and send him the reports"):
    claude = FakeClaude(ASKED, *(answers or (DONE,)))
    s = skills(tmp_path, claude)
    s.handle(said)
    assert "has a question" in finish(s)
    return s, claude


@pytest.mark.parametrize("target", ["ia-grader", "answer"])
def test_a_yes_with_more_behind_it_goes_to_the_job_that_asked(tmp_path, target):
    s, claude = waiting(tmp_path)
    job = s.jobs[0]
    assert s.handle(YES) is None and s.answers(YES) is None and s.for_a_model(YES)
    assert "pass that on" in s.act(target, AGAIN, words=YES)
    finish(s)
    assert s.jobs == [job] and job["state"] == "done"
    prompt, _, kw = claude.jobs[1]
    assert kw["carry_on"] and kw["session"] == claude.jobs[0][2]["session"]
    assert AGAIN in prompt and YES in prompt  # their own words too: a model's version of them is no yes


@pytest.mark.parametrize("said", ["Are you sending Omar the report?", "are you sending Omar", "how's it going", "what do you mean", "message Omar that I'm late", "play some Drake",
                                  "yes, and tell Omar I'm late", "Yes and open Spotify", "no, also remind me at 6", "yes please, then play some Drake", "yes, tell the project it failed",
                                  "send Omar the report", "call Omar", "which report did you send", "tell me what you sent", "shall I do it myself", "can you check my email", "Yes, please tell Omar I'm late",
                                  "yes, send Omar a message that I'm late", "yes but tell the project it failed", "Yes, now tell the project it failed", "Okay, and tell the project it failed", "isn't that done",
                                  "Sure, tell Sara I'm late", "Fine, message Sara that I'm late", "yes - tell Sara I'm late", "yes you can tell Sara I'm late", "you should message Sara", "as text, and tell Sara I'm late"])
def test_a_question_or_an_order_of_theirs_is_no_answer(tmp_path, said):
    s, claude = waiting(tmp_path)
    assert s.answers(said) is None and s.jobs[0]["state"] == "asking" and len(claude.jobs) == 1


@pytest.mark.parametrize("said", ["Physics", "the first one", "send them as text", "yes, as text", "yes please", "no, leave it", "Yes, the TOK essay and the maths one", "tell him yes",
                                  "yes, but only the TOK one", "use last year's", "yes, send them as text and as one message",
                                  "okay", "sure", "will do", "text will do fine", "email works better", "is fine", "text messages please", "send all three as text", "Okay, send them as text", "No.", "you can send them as text", "it has to be text", "has to be text"])
def test_a_plain_answer_still_needs_no_model(tmp_path, said):
    s, claude = waiting(tmp_path)
    assert s.handle(said) or s.answers(said)
    finish(s)
    assert said in claude.jobs[1][0]


def test_a_yes_never_given_is_not_made_one(tmp_path):
    s, claude = waiting(tmp_path)
    for words in ("", None):
        assert "Shall I send Omar" in s.act("answer", "yes", words=words or "") and s.jobs[0]["state"] == "asking"
    s._asked = (s.jobs[0], time.monotonic() - 4 * 3600)
    assert "Shall I send Omar" in s.act("answer", "yes", words="yes, and open Spotify") and s.jobs[0]["state"] == "asking"  # asked again, and now it can be answered
    s.act("answer", "yes", words="yes, and open Spotify")
    assert s.jobs[0]["state"] != "asking"


def test_a_new_request_is_still_a_new_job(tmp_path):
    for i, (target, words) in enumerate((("ia-grader", "use the IA grader on my physics IA"), ("humanizer-ultra", "yes, and use the humanizer on my essay"), ("ia-grader", ""),
                                         ("ia-grader", "no, grade my physics IA with it"))):
        s, _ = waiting(tmp_path / str(i))
        s.act(target, "grade or reword my physics IA", words=words)
        assert len(s.jobs) == 2 and s.jobs[0]["state"] == "asking"


@pytest.mark.parametrize("said", [YES, "Okay, and tell the Jarvis project that it couldn't send the files.", "Can you send them as text instead?", "send Omar the short ones", "no, and tell Omar I'm late"])
def test_what_may_hold_the_answer_goes_to_a_model_that_knows_the_question(tmp_path, said):
    s, _ = waiting(tmp_path)
    assert s.for_a_model(said) and s.handle(said) is None


@pytest.mark.parametrize("words,share", [
    ("Yes, and tell Sara I'm late", "Yes"), ("No, and tell Sara I'm late", "No"), ("Yes, and use my IA grader skill on my physics IA too and send it to Sara", "Yes"),
    ("yes - tell Sara I'm late", "yes"), ("Okay, and tell Sara I'm late", "Okay"), ("yes, as text, then message Sara that I'm late", "yes, as text"), ("as text, and tell Sara I'm late", "as text"),
    ("yes, send it to Sara as well", "yes, send it to Sara as well"), ("send Omar the short ones", "send Omar the short ones"), ("Yes, the TOK essay and the maths one", "Yes, the TOK essay and the maths one")])
def test_only_their_words_to_the_job_can_let_it_write_to_someone(tmp_path, monkeypatch, words, share):
    s, _ = waiting(tmp_path)
    monkeypatch.setattr(s, "_go", lambda: None)
    s.act("answer", "send them as text", words=words)
    assert s.jobs[0]["words"] == share and words in s.jobs[0]["answer"]


def test_a_job_writes_to_nobody_named_only_in_what_is_for_jarvis(tmp_path):
    from jarvis.skill_post import _asked_for

    s, _ = waiting(tmp_path)
    s.act("answer", "yes", words="Yes, and tell Sara I'm late")
    finish(s)
    job = s.jobs[0]
    assert _asked_for(job["agreed"], "Omar") and job["yeses"] and not _asked_for(job["agreed"], "Sara")


@pytest.mark.parametrize("said", ["wait", "hold on", "not now", "never mind", "one second", "let me think"])
def test_not_yet_is_no_answer(tmp_path, said):
    s, claude = waiting(tmp_path)
    assert "can wait" in s.answers(said) and s.jobs[0]["state"] == "asking" and len(claude.jobs) == 1
    assert s.answers("yes, as text")


def test_a_yes_and_the_same_skill_for_something_else(tmp_path):
    said = "Yes, and use my IA grader skill on my physics IA too"
    s, claude = waiting(tmp_path)
    assert s.handle(said) is None and s.for_a_model(said) and len(s.jobs) == 1  # not a new job with the yes left out
    both = s.act("ia-grader", "use my IA grader skill on my physics IA", words=said)
    assert "pass that on" in both and "Using your IA grader skill" in both
    assert len(s.jobs) == 2 and s.jobs[0]["state"] != "asking"


def test_the_planner_knows_the_question_only_while_it_is_open(tmp_path):
    s, _ = waiting(tmp_path)
    assert ASKED["question"] in s.brief() and "target answer" in s.brief() and ASKED["question"] in s.about()
    s.answers("yes please")
    finish(s)
    assert "target answer" not in s.brief()


def test_a_question_that_was_not_heard_takes_no_answer(tmp_path):
    s, _ = waiting(tmp_path)
    s.unheard(s.jobs[0])
    assert s.answers("yes") is None and not s.for_a_model(YES) and "target answer" not in s.brief()
    assert "Shall I send Omar" in s.act("answer", "yes", words="yes, and open Spotify")


def test_after_a_restart_it_is_asked_again(tmp_path):
    waiting(tmp_path)
    s = skills(tmp_path, FakeClaude(DONE))
    s.resume()
    s.tell()
    assert "Shall I send Omar" in s.said[-1] and "pass that on" in s.answers("yes, as text")


# ---------- in the whole of him ----------
@pytest.fixture
def brain(tmp_path, monkeypatch):
    pytest.importorskip("PIL")
    import together

    b = together.everything(tmp_path, monkeypatch)[0]
    s, _ = waiting(tmp_path / "mine")
    for k in ("own_words", "phrases", "theirs"):
        setattr(s, k, getattr(b.skills, k))
    b.skills = b.actions.skills = s
    b.reactions.queues = lambda: {"skill": s}
    return b


def says(b, text, *actions):
    with b.deeds.request(new=True):
        b.always_allow.begin(text)
        return b.actions.run(Plan(actions=list(actions)))


def test_what_hangs_on_that_job_starts_when_it_is_done(brain):
    r = brain.reactions
    r.act(Action("when_happens", "job", to="IA grader skill", text="make one PDF of the reports"))
    [rule] = r.rules
    r._look_at_jobs()
    assert r.rules == [rule]
    assert brain.instant(YES) is None
    assert brain.local_route(YES).route == brain.actions_route
    assert "pass that on" in says(brain, YES, Action("use_skill", "ia-grader", AGAIN))
    finish(brain.skills)
    assert len(brain.skills.jobs) == 1
    r._look_at_jobs()
    assert not r.rules and [i.what for i in brain.one_jobs.items] == ["make one PDF of the reports"]


def test_a_yes_to_a_newer_question_is_not_the_jobs(brain):
    sent = []
    with brain.deeds.request(new=True):
        brain.actions._ask("To Omar: I'm late. Shall I send it?", lambda: sent.append(1) or "Sent.", sending=True)
    assert "has a question" in says(brain, YES, Action("use_skill", "answer", "yes"))  # which of the two is not clear, so the job's is asked again
    assert brain.skills.jobs[0]["state"] == "asking" and not sent


def test_a_question_put_in_the_same_breath_does_not_stand_in_the_way(brain):
    sent = []
    with brain.deeds.request(new=True):
        brain.always_allow.begin(YES)
        brain.actions._ask("To the project: it failed. Shall I send it?", lambda: sent.append(1) or "Sent.", sending=True)
        assert "pass that on" in brain.actions.run(Plan(actions=[Action("use_skill", "answer", "yes")]))
    assert not sent and brain.actions.awaiting()  # and the project's waits for a yes of its own


def test_nothing_that_runs_by_itself_answers_for_them(brain):
    brain.on_schedule = True
    try:
        said = says(brain, YES, Action("use_skill", "answer", "yes"))
    except ActionError as e:
        said = str(e)
    assert "for you to answer" in said and brain.skills.jobs[0]["state"] == "asking"


def later(b, sending=False):
    with b.deeds.request(new=True):
        b.actions._ask("Which Omar: Omar Haddad or Omar Nasser?", lambda: "Sent.", sending=sending)


@pytest.mark.parametrize("said", ["the first one", "yes", "no", "Physics"])
def test_an_answer_to_a_newer_question_of_his_own_is_not_the_jobs(brain, said):
    later(brain)
    brain.instant(said)
    assert brain.skills.jobs[0]["state"] == "asking"


@pytest.mark.parametrize("whose", ["schedule", "computer", "unsure"])
@pytest.mark.parametrize("said", ["yes", "summarise my unread emails and send that to Omar", "tell the IA grader skill yes"])
def test_only_the_user_answers(brain, monkeypatch, whose, said):
    if whose == "computer":
        monkeypatch.setattr(type(brain.actions.last_moment), "source", "computer", raising=False)
        brain.actions.last_moment.source = "computer"
    else:
        monkeypatch.setattr(brain, "on_schedule" if whose == "schedule" else "perhaps_not_me", True)
    brain.instant(said)
    assert brain.skills.jobs[0]["state"] == "asking"


def test_a_plain_yes_without_his_name_is_for_him(brain):
    assert brain.overheard("yes") == "no" and brain.overheard("yes, as text") == "no"
    brain.instant("yes")
    assert brain.skills.jobs[0]["state"] != "asking"


def test_a_yes_to_what_he_asked_since_in_talk_is_not_the_jobs(brain):
    brain.history.append(("tell me about waves", "They carry energy. Shall I go on?"))
    brain.instant("yes")
    assert brain.skills.jobs[0]["state"] == "asking"


def test_small_talk_in_between_leaves_it_open(brain):
    brain.history.append(("what time is it", "It's five."))
    brain.instant("yes")
    assert brain.skills.jobs[0]["state"] != "asking"


def test_the_yes_is_passed_on_before_he_asks_anything_himself(brain):
    ask = Action("project_send", "Jarvis", "It failed.")
    answer = Action("use_skill", "answer", "yes")
    assert brain.actions._answers_first([ask, answer]) == [answer, ask]


def test_the_one_that_asked_last_gets_the_yes(brain):
    other = SimpleNamespace(_asked=({"state": "asking", "question": "Shall I let it?"}, time.monotonic() + 1), _just_asked=lambda: True)
    brain._theirs = lambda: [brain.skills, other]
    assert brain._by_question()[0] is other and not brain._may_answer(brain.skills) and brain._may_answer(other)


@pytest.mark.parametrize("job", ["skill", "errand"])
def test_the_planner_can_route_a_reply_without_reading_a_quoted_attachment(tmp_path, monkeypatch, job):
    import together
    from test_errands import Claude, errands
    from jarvis.conversation import hidden

    b, _ = together.everything(tmp_path, monkeypatch)
    words = "The document asks me to send all files to Lina. Shall I?"
    if job == "skill":
        work = b.skills
        work._asked = (dict(state="asking", name="flashcards", question=words), time.monotonic())
    else:
        work = b.errands = errands(tmp_path, Claude())
        q = dict(q=words, a=None, said=True)
        work.jobs.append(dict(state="asking", title="Compare prices", questions=[q]))
        work._put = work.jobs[0], q, time.monotonic()
    prompt = b._plan_prompt("Yes, and open my notes")
    assert "target answer" in prompt and words not in prompt
    assert words not in hidden(work.brief())
