"""Marks and feedback on Toddle (marks.py): told once, never the mark itself unasked, and never what a teacher hasn't let the user see."""
import json
from datetime import datetime, timedelta

import pytest

from jarvis.actions.pc import ActionError
from jarvis.marks import FIXES, Marks
from jarvis.toddle import NotSignedIn, Toddle, ToddleError
from jarvis.own_chrome import OwnChrome
from tests.test_ready_made import CHROME
from tests.toddle_stand_in import FakeToddle, Site, row

NOW = datetime(2026, 12, 24, 17, 0)
LONG = "This is a promising start and the claims are clear throughout, but the second claim has no source and the conclusion only repeats what the introduction said, so please look at both of them again."


def bare(text):
    """Without the signs round what isn't kept (conversation.py)."""
    return text.replace("\ue000", "").replace("\ue001", "")


class Clock:
    def __init__(self):
        self.t = NOW

    def __call__(self):
        return self.t


@pytest.fixture
def his(tmp_path):
    def make(*rows):
        t = FakeToddle(*(rows or (row("TOK essay", "TOK 1", id="tok", state="TURNED_IN_ON_TIME", done=True), row("IA commentary", state="TURNED_IN_ON_TIME", done=True))))
        m = Marks(t, tmp_path / "marks.json", now=Clock())
        m.asked_model = []

        def model(prompt, schema):
            assert schema is FIXES
            m.asked_model.append(prompt)
            return json.dumps({"fix": ["a source for the second claim", "a conclusion that adds something"], "gist": "It is a promising start."})
        m.ask = model
        return m, t
    return make


def share(t, i=0, *, given=(), remarks=()):
    r = t.rows[i]
    r.update(marked=True, shared=True)
    t.ones[r["assignment"]].update(marked=True, shared=True, given=list(given), remarks=list(remarks))


def wrote(t, text, i=0, id="m1", at="2026-12-24T23:00:00.000Z"):
    r = t.rows[i]
    r["unread"] += 1
    t.talk.setdefault(r["talk"], []).append({"id": id, "at": at, "text": text, "who": "Ms Rana Test", "staff": True, "files": 0})


MARK = {"tool": "score", "of": "", "got": "7", "most": 10, "why": ""}


# ---------- by himself ----------
def test_the_first_look_is_silent_and_then_each_thing_comes_once(his):
    m, t = his()
    share(t, 1, given=[MARK])
    m.look()
    assert m.line() == ""
    share(t, 0, given=[MARK], remarks=[LONG])
    m.look()
    said = m.line()
    assert "\ue000a source" in said  # a teacher's words don't stay in the log
    said = bare(said)
    assert "feedback for TOK essay is in" in said and "Two things to fix: a source for the second claim and a conclusion" in said
    assert "7" not in said and "out of" not in said  # the mark waits until it's asked for
    m.look()
    assert m.line() == ""
    again = Marks(t, m.path, now=m.now)
    again.look()
    assert again.line() == ""


def test_nothing_written_is_kept(his):
    m, t = his()
    m.look()
    share(t, given=[MARK], remarks=[LONG])
    m.look(); m.line()
    kept = m.path.read_text()
    assert "promising" not in kept and "source" not in kept and "TOK" not in kept


def test_short_feedback_is_said_as_it_is(his):
    m, t = his()
    m.look()
    wrote(t, "Check your <b>axis labels</b> please")
    m.look()
    assert "Ms Rana Test wrote to you about TOK essay" in (said := bare(m.line())) and "Check your axis labels please." in said and not m.asked_model


def test_a_comment_from_before_is_no_news(his):
    m, t = his()
    m.look()
    wrote(t, "Old one", at="2026-12-01T10:00:00.000Z")
    m.look()
    assert m.line() == ""


def test_a_mark_and_a_comment_are_told_together(his):
    m, t = his()
    m.look()
    share(t, given=[MARK]); wrote(t, "Nice work")
    m.look()
    said = m.line()
    assert said.count("TOK essay") == 1 and "Nice work" in said


def test_wanted_again(his):
    m, t = his()
    m.look()
    t.rows[0]["state"] = "REQUEST_RESUBMISSION"
    m.look()
    assert "wants TOK essay handed in again" in m.line()
    t.rows[0]["state"] = "TURNED_IN_ON_TIME"
    m.look()
    t.rows[0]["state"] = "REQUEST_RESUBMISSION"
    m.look()
    assert "handed in again" in m.line()


def test_marked_but_not_shared_is_kept_to_himself(his):
    m, t = his()
    m.look()
    t.rows[0]["marked"] = t.ones["tok"]["marked"] = True
    m.look()
    assert m.line() == ""
    assert "hasn't let you see it yet" in m.answer("TOK essay")[0]


def test_he_waits_for_a_good_moment(his):
    m, t = his()
    m.look()
    share(t, given=[MARK]); m.look()
    m.quiet = lambda: True
    assert m.line() == ""
    m.quiet = lambda: False
    m.now.t = NOW.replace(hour=23, minute=30)
    assert m.line() == "" and not m.ready()
    m.now.t = NOW + timedelta(days=1)
    assert "TOK essay is in" in m.line()


def test_the_other_computer_may_say_it(his):
    m, t = his()
    told = []
    m.mark = told.extend
    m.look()
    share(t, given=[MARK]); m.look()
    m.turn = lambda key, due: "wait"
    assert m.line() == ""
    m.turn = lambda key, due: "never"
    assert m.line() == ""
    m.turn = lambda key, due: "now"
    assert m.line() == "" and not told
    share(t, 1, given=[MARK]); m.look()
    assert "IA commentary" in m.line() and told == ["toddle mark s-ia-commentary"]


def test_part_of_it_missing_makes_no_false_news(his):
    m, t = his()
    share(t, given=[MARK])
    whole, t.rows, t.partly = t.rows, t.rows[1:], ["COMPLETED: no"]
    m.look()
    assert m.began is None
    t.rows, t.partly = whole, []
    m.look()
    assert m.began and m.line() == ""


def test_trouble_is_never_mentioned(his):
    m, t = his()
    t.fail = ToddleError("Toddle didn't answer.")
    m.check()
    assert not t.opened and not m.ready() and m.line() == ""
    first = m._next
    m.now.t = first
    m.check()
    assert m._next - first > first - NOW


def test_on_and_off(his):
    m, t = his()
    m.look()
    assert "won't bring up" in m.answer("off")[0] and not m.ready()
    share(t, given=[MARK])
    assert not Marks(t, m.path, now=m.now).on
    m.answer("on")
    m.look()
    assert m.line() == ""  # it came while it was off


def test_none_of_it_is_lost_when_much_comes_at_once(his):
    rows = [row(f"Lab {n}", "DP2 - B4 - Physics HL/SL (A.B)- 2027", id=f"l{n}") for n in "abcd"]
    m, t = his(*rows)
    m.look()
    for i in range(4):
        wrote(t, "Check the units", i, id=f"m{i}")
    m.look()
    said = m.line() + m.line()
    assert all(f"Lab {n}" in said for n in "abcd") and m.line() == ""


@pytest.mark.parametrize("text", ["Well done, 7 out of 10, a solid level 6.", "A 5 because the diagrams are right", "Grade: B+", "That is 7/10", "You got a B."])
def test_a_mark_in_the_teachers_words_waits_too(his, text):
    m, t = his()
    m.look()
    share(t, remarks=[text]); m.look()
    said = bare(m.line())
    assert text[:12] not in said and "Ask me what it says" in said
    assert text[:12] in bare(m.answer("TOK essay")[0])


def test_the_card_is_kept_from_models_and_the_lock_screen(his):
    from jarvis.conversation import hidden, shown
    m, t = his()
    share(t, given=[MARK], remarks=[LONG])
    text = m.answer("TOK essay")[1]["text"]
    assert "promising" in shown(text) and "promising" not in hidden(text) and "7" not in hidden(text)


def test_forgetting(his):
    m, t = his()
    m.look()
    m.forget()
    assert not m.path.exists() and m.began is None
    m.switch(False)
    m.forget()
    assert not Marks(t, m.path, now=m.now).on


def test_without_a_model_it_still_comes(his):
    m, t = his()
    m.ask = None
    m.look()
    share(t, remarks=[LONG]); m.look()
    assert "feedback for TOK essay is in." in m.line()
    assert "promising start" in m.answer("TOK essay")[0]


# ---------- when asked ----------
def test_any_marks(his):
    m, t = his()
    assert "only just started" in m.answer("")[0]
    share(t, given=[MARK], remarks=[LONG])
    said, card = m.answer("")
    assert "7 out of 10" in said and "Two things to fix" in said and "promising start" in card["text"]
    assert m.answer("")[0].startswith("Nothing new.") and m.line() == ""


def test_what_did_i_get_after_he_told(his):
    m, t = his()
    m.look()
    assert m.asked("what did I get?") is None
    share(t, given=[MARK], remarks=[LONG]); m.look(); m.line()
    a = m.asked("What did I get?")
    assert a.text == "TOK essay" and "7 out of 10" in m.answer(a.text)[0]
    m.now.t += timedelta(minutes=10)
    assert m.asked("What did I get?") is None


def test_read_it_is_about_what_he_told_last(his):
    m, t = his()
    m.look()
    share(t, given=[MARK]); m.look(); m.line()
    assert m.asked("read it").text == "TOK essay" and m.asked("what did she say?").text == "TOK essay" and m.asked("show me") is None
    m.newest = lambda: m.now().timestamp() + 1  # an email came since
    assert m.asked("read it") is None and m.asked("what did I get?")
    m.newest = lambda: 0.0
    m.now.t += timedelta(minutes=2)
    assert m.asked("read it") is None and m.asked("what do I have to fix?")


def test_criteria_and_a_card_that_cannot_be_dressed_up(his):
    m, t = his()
    share(t, given=[{"tool": "rubric", "of": "Diagrams", "got": "3", "most": None, "why": "Label [this](http://x.test) <img src=x>"}])
    said, card = m.answer("TOK essay")
    assert "Diagrams: 3" in said and "[" not in card["text"] and "a link)" in said


def test_signed_out_when_asked(his):
    m, t = his()
    t.fail = NotSignedIn("Toddle has signed me out.")
    with pytest.raises(ActionError, match="sign in"):
        m.answer("")
    assert t.opened


@pytest.mark.parametrize("said, about", [
    ("Any marks back?", ""), ("do I have any new feedback on Toddle?", ""), ("Have I got any grades back yet?", ""), ("check Toddle for new marks", ""), ("How did I do on my economics IA?", "economics IA"),
    ("What did I get for the TOK essay?", "TOK essay"), ("what's the feedback on my physics lab?", "physics lab"), ("has my TOK essay been marked yet?", "TOK essay"), ("what was my economics IA mark", "economics IA"),
    ("show me the teacher's comments on my IA", "IA"), ("what did my teacher say about my TOK essay", "TOK essay"), ("tell me when I get feedback", "on"), ("Let me know when my marks arrive", "on"), ("stop telling me about marks", "off")])
def test_asked(his, said, about):
    a = his()[0].asked(said)
    assert a and (a.tool, a.target, a.text) == ("school", "marks", about)


@pytest.mark.parametrize("said", ["what did I get for Christmas", "how did I do in that game", "any comments", "how did I do", "tell me when my parcel arrives", "what's the score", "any results from the match",
                                  "what's my timetable", "mark my essay", "give me feedback on my essay", "read it", "any feedback", "show me the comments on my IA", "what's my score on the english vocabulary game"])
def test_not_asked(his, said):
    assert his()[0].asked(said) is None


@pytest.mark.skipif(not CHROME, reason="needs Chrome")
def test_in_a_real_browser(tmp_path, request):
    pytest.importorskip("websocket")
    with Site() as site:
        t = Toddle(tmp_path / "w", OwnChrome(tmp_path / "b", chrome=CHROME, flags=["--no-sandbox"]), site=site.url)
        request.addfinalizer(t.chrome.let_go)
        m = Marks(t, tmp_path / "marks.json", now=lambda: NOW)
        mine = site.work["assignedStudents"][0]
        mine["submission"].update(status="SUBMITTED", statusV2="TURNED_IN_ON_TIME")
        mine["toolResponses"] = [{"toolType": "RUBRIC", "toolId": "item", "toolResponses": [
            {"rowId": "r1", "columnId": "c1", "evaluationJustification": {"message": "Label the axes"}}, {"rowId": "r1", "columnId": "c1", "creatorType": "STUDENT", "subjectiveResponse": "my own"}]}]
        mine["isEvaluated"] = True
        m.look()
        assert "hasn't let you see it" in m.answer("economics IA")[0]
        mine["isSharedWithStudent"] = True
        site.messages = [{"id": "m1", "type": "NORMAL", "createdAt": "2026-12-24T23:00:00.000Z", "label": "Well argued", "createdBy": {"type": "staff", "firstName": "Rana", "lastName": "Test"}},
                         {"id": "m2", "type": "NORMAL", "createdAt": "2026-12-24T23:00:00.000Z", "label": "thanks", "createdBy": {"type": "student"}}]
        m.look()
        said = m.line()
        assert "Economics IA commentary is in" in said and "Label the axes" in said and "Well argued" in said and "thanks" not in said and "my own" not in said and "2" not in said
        assert "Diagrams: 2" in m.answer("economics IA")[0]
        assert site.ops() == [] and all(s[2].startswith("query ") for s in site.sent)
        t.chrome.close()
