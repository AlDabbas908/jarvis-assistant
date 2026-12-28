"""Handing work in on Toddle (hand_in.py): the right file for the right piece of work, never without a yes, and only "it's in" if it is.
Everything here goes to a stand-in (toddle_stand_in.py), never to Toddle."""
import os
import threading
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

import pytest

from jarvis.actions import ActionRunner
from jarvis.actions.pc import ActionError
from jarvis.actions.runner import Action
from jarvis.hand_in import HandIn, asked, fits
from jarvis.last_moment import LastMoment
from jarvis.own_chrome import OwnChrome, PageError
from jarvis.toddle import NotSignedIn, Toddle
from tests.test_ready_made import CHROME
from tests.toddle_stand_in import WRITES, FakeToddle, Site, row

NOW = datetime(2026, 12, 24, 20, 0)
ECON, PHYS, TOK = row("IA commentary"), row("Momentum lab report", "DP2 - B4 - Physics HL/SL (A.B)- 2027", "2026-12-20T20:59:00.000Z", id="lab"), row("TOK essay final draft", "TOK 1", id="tok")


@pytest.fixture
def desk(tmp_path):
    """A runner with a file for each piece of work."""
    def make(*rows, **about):
        t = FakeToddle(*(rows or (ECON, PHYS, TOK)), **about)
        (tmp_path / "Economics IA.docx").write_bytes(b"x" * 4000)
        (tmp_path / "momentum lab.pdf").write_bytes(b"y" * 4000)
        r = ActionRunner(None, None)
        r.toddle, r.shown_cards = t, []
        r.display = SimpleNamespace(put_up=lambda **k: r.shown_cards.append(k))
        r.last_moment = LastMoment(0)
        r.hand_in = HandIn(t, None, None, now=lambda: NOW, sleep=lambda s: None)
        names = {"econ": "Economics IA.docx", "lab": "momentum lab.pdf"}
        r.hand_in._file = lambda said: next((str(tmp_path / n) for k, n in names.items() if k in said.lower()), "")
        return r, t
    return make


def ask(r, said="hand in my economics IA"):
    a = asked(said)
    assert a, said
    return r.hand_in.start(a, r)[1]


# ---------- understanding ----------
@pytest.mark.parametrize("said, work, file", [
    ("Hand in my economics IA", "my economics IA", "my economics IA"), ("Turn in my TOK essay on Toddle.", "my TOK essay", "my TOK essay"), ("hand my physics lab report in", "my physics lab report", "my physics lab report"),
    ("Submit the lab report PDF for the momentum lab", "momentum lab", "the lab report PDF"), ("submit my essay", "my essay", "my essay"), ("upload the commentary to Toddle for my economics IA", "economics IA", "the commentary"),
    ("submit this to Toddle", "", "this"), ("hand in my letter to the editor for english", "english", "my letter to the editor"), ("hand this in for my economics IA", "economics IA", "this")])
def test_asked(said, work, file):
    a = asked(said)
    assert (a.tool, a.target, a.text) == ("hand_in", work, file)


@pytest.mark.parametrize("said", ["hand in my notice", "submit the form", "hand in my essay tomorrow", "submit my uni application", "turn in for the night", "did I hand in my economics IA", "don't hand in my economics IA",
                                  "hand in my economics IA at 6", "submit my essay to the writing competition", "turn my essay in to a pdf", "submit the form for my homework club", "turn in for the night after my essay", "take back my economics IA", "unsubmit my economics IA on Toddle", "submit"])
def test_not_asked(said):
    assert asked(said) is None


def test_which_piece_of_work():
    rows = [ECON, PHYS, TOK, row("IA commentary 2", id="two"), row("Quiz 3", "DP2 - B4 - Physics HL/SL (A.B)- 2027")]
    assert [r["title"] for r in fits("economics IA", rows)] == ["IA commentary", "IA commentary 2"]
    assert [r["title"] for r in fits("momentum lab", rows)] == ["Momentum lab report"]
    assert [r["title"] for r in fits("my TOK essay", rows)] == ["TOK essay final draft"]
    assert fits("biology IA", rows) == [] and fits("the document", rows) == [] and fits("physics IA", rows) == []


# ---------- asking ----------
def test_says_the_file_and_the_work_and_waits(desk):
    r, t = desk()
    said = ask(r)
    assert "Economics IA commentary" in said and "Economics IA.docx" in said and said.endswith("Shall I hand it in?") and "10 January" in said
    assert r.pending.sending and r.pending.themselves and not t.went
    assert "Economics IA.docx" in r.shown_cards[0]["text"]
    out = r.answer_pending("yes, hand it in")
    assert len(t.went) == 1 and t.went[0]["name"] == "Economics IA.docx" and t.went[0]["submission"] == "sub-ia-commentary"
    assert "is in" in str(out) and "Toddle has it" in str(out) and t.told == ["s-ia-commentary"]


def test_no_means_no(desk):
    r, t = desk()
    ask(r)
    r.answer_pending("no")
    assert not t.went and not r.pending


def test_late_work_is_said_to_be_late(desk):
    r, t = desk()
    assert "It will show as late" in ask(r, "hand in the momentum lab")


def test_asks_which_when_two_fit(desk):
    r, t = desk(ECON, row("IA commentary 2", id="two", due="2027-02-10T20:59:00.000Z"))
    assert "Which one is it for" in ask(r) and not t.went
    assert "Shall I hand it in?" in str(r.answer_pending("the second one")) and not t.went
    r.answer_pending("yes, hand it in")
    assert t.went[0]["submission"] == "sub-two"


@pytest.mark.parametrize("about, says", [
    ({"in": True, "at": "2026-12-20T10:00:00.000Z"}, "handed in already"), ({"locked": True}, "locked"), ({"closes": "2026-12-01T10:00:00.000Z"}, "closed"), ({"special": True}, "quiz"),
    ({"takes": False}, "doesn't take files"), ({"submission": ""}, "doesn't take files"), ({"gone": True}, "isn't on Toddle")])
def test_what_he_leaves_alone(desk, about, says):
    r, t = desk(ECON, ia_commentary=about)
    with pytest.raises(ActionError, match=says):
        ask(r)
    assert not r.pending and not t.went


def test_an_agreement_is_the_users_to_accept(desk):
    r, t = desk(ECON, ia_commentary={"similarity": True})
    t.wants_agreement = True
    with pytest.raises(ActionError, match="agreement"):
        ask(r)
    assert not r.pending


def test_nothing_by_that_name(desk):
    r, _ = desk()
    with pytest.raises(ActionError, match="nothing called"):
        ask(r, "hand in my biology IA")
    with pytest.raises(ActionError, match="couldn't find"):
        ask(r, "hand in my TOK essay")


def test_files_that_do_not_go(desk, tmp_path):
    r, t = desk()
    doc = tmp_path / "Economics IA.docx"
    r.hand_in.unsaved = lambda path: "Word"
    with pytest.raises(ActionError, match="aren't saved"):
        ask(r)
    r.hand_in.unsaved = lambda path: None
    doc.write_bytes(b"")
    with pytest.raises(ActionError, match="empty"):
        ask(r)
    r.hand_in._file = lambda said: str(tmp_path / "Economics IA.gdoc")
    (tmp_path / "Economics IA.gdoc").write_bytes(b"{}")
    with pytest.raises(ActionError, match="only a link"):
        ask(r)


def test_a_file_changed_after_the_question_is_not_sent(desk, tmp_path):
    r, t = desk()
    ask(r)
    (tmp_path / "Economics IA.docx").write_bytes(b"new" * 5000)
    assert "has changed since I asked" in _said(r, "yes, hand it in") and not t.went


def test_closed_or_handed_in_since_he_asked(desk):
    r, t = desk()
    ask(r)
    t.ones["ia-commentary"]["in"] = True
    assert "handed in already" in _said(r, "yes, hand it in") and not t.went


def _said(r, answer):
    try:
        return str(r.answer_pending(answer))
    except ActionError as e:
        return str(e)


# ---------- when it goes wrong ----------
@pytest.mark.parametrize("step, says", [("signing", "is not handed in"), ("uploading", "didn't upload"), ("attaching", "wouldn't put the file"), ("submitting", "refused it at the last step")])
def test_a_failure_is_told_and_tidied_and_not_tried_again(desk, step, says):
    r, t = desk()
    ask(r)
    t.fail = step
    said = _said(r, "yes, hand it in")
    assert says in said and " is in." not in said and len(t.went) == 1 and t.cleaned == 1


def test_a_lost_answer_is_looked_up(desk):
    r, t = desk()
    ask(r)
    t.fail, t.lost = "submitting", True  # it went in, but the answer never came
    assert "is in" in _said(r, "yes, hand it in") and len(t.went) == 1 and not t.cleaned


def test_a_lost_page_is_looked_up_too(desk):
    r, t = desk()
    ask(r)
    t.fail = "gone"
    said = _said(r, "yes, hand it in")
    assert "doesn't show" in said and len(t.went) == 1


def test_toddle_taking_it_without_showing_it(desk):
    r, t = desk()
    ask(r)
    t.shows = False
    said = _said(r, "yes, hand it in")
    assert "doesn't show it as handed in yet" in said and len(t.went) == 1


def test_a_second_try_puts_no_second_copy_on_it(desk, tmp_path):
    r, t = desk()
    ask(r)
    real, t.lost = t._go, True

    def lost(want):
        real(want)
        t.ones["ia-commentary"].update({"in": False, "at": None})
        return True
    t.fail, t._go = "submitting", lost
    said = _said(r, "yes, hand it in")
    assert "may still go in" in said and "Economics IA.docx is on it" in said and "ask me again" not in said and not t.cleaned
    t.fail, t._go = "", real
    assert "on it already" not in ask(r)
    assert "is in" in _said(r, "yes, hand it in") and "name" not in t.went[-1] and len(t.ones["ia-commentary"]["files"]) == 1
    t.ones["ia-commentary"]["in"] = False


# ---------- whose yes it is ----------
@pytest.mark.parametrize("said, does", [("yes", "yes"), ("yes, hand it in on Toddle", "yes"), ("submit it", "yes"), ("turn it in", "yes"), ("go ahead", "yes"), ("send it", "yes"), ("don't hand it in", "no"), ("no", "no"),
                                        ("hand it in tomorrow", "change"), ("not yet", "no")])
def test_answers(said, does):
    from jarvis.actions.yes_no import HANDING_IN, confirm_reply
    got = confirm_reply(said, True, HANDING_IN)
    assert got == does or does != "yes" and got != "yes"


def test_an_email_waiting_takes_its_own_send_it(desk):
    r, t = desk()
    r.outlook = SimpleNamespace(has_draft=True)
    ask(r)
    assert r.answer_pending("okay, send the email") is None and not t.went and r.pending.parked


@pytest.mark.parametrize("question", ["Shall I send it?", "Close Word?"])
def test_hand_it_in_is_no_yes_to_anything_else(question):
    from jarvis.actions.yes_no import confirm_reply
    assert confirm_reply("hand it in", "send" in question, question) != "yes" and confirm_reply("submit it", "send" in question, question) != "yes"


@pytest.mark.parametrize("said, does", [
    ("stop submitting", "undo"), ("cancel the submission", "undo"), ("stop the upload", "undo"), ("cancel handing in", "undo"), ("that's the wrong file", "undo"), ("it's the wrong assignment", "undo"), ("wait", "undo"),
    ("yes, hand it in", "go"), ("stop the music", ""), ("what time is it", "")])
def test_stopping_it_in_time(said, does):
    from jarvis.last_moment import Leaving
    from jarvis.hud import EventBus
    m = LastMoment(3)
    m.bus, m.source = EventBus(), "typed"
    held = threading.Thread(target=lambda: m.hold(Leaving("Economics IA", "x.pdf", "Toddle")))
    held.start()
    while not m.on:
        pass
    assert m.heard(said) == does
    m.undo(); held.join()


def test_signed_out(desk):
    r, t = desk()
    t.fail = NotSignedIn("Toddle has signed me out.")
    with pytest.raises(ActionError, match="sign in there"):
        ask(r)
    assert t.opened


# ---------- in a real browser ----------
@pytest.fixture
def real(tmp_path):
    pytest.importorskip("websocket")
    with Site() as site:
        t = Toddle(tmp_path / "w", OwnChrome(tmp_path / "b", chrome=CHROME, flags=["--no-sandbox"]), site=site.url)
        doc = tmp_path / "Economics IA.docx"
        doc.write_bytes(os.urandom(5000))
        r = ActionRunner(None, None)
        r.toddle, r.last_moment = t, LastMoment(0)
        r.hand_in = HandIn(t, None, None, now=lambda: NOW)
        r.hand_in._file = lambda said: str(doc)
        yield r, site, doc
        t.chrome.let_go()  # release the hidden page before the fixture cancels its expiry timer
        t.chrome.close()


@pytest.mark.skipif(not CHROME, reason="needs Chrome")
def test_hands_in_through_a_real_browser(real):
    r, site, doc = real
    ask(r)
    assert site.ops() == []  # nothing before the yes
    said = str(r.answer_pending("yes, hand it in"))
    assert "is in" in said, said
    assert site.ops() == ["signS3URL", "PUT", "createAttachmentGroups", "editStudentAssignmentSubmission"]
    assert site.files["/up/1"] == doc.read_bytes()
    assert next(s for s in site.sent if s[0] == "PUT")[1] == {"content-type": "application/vnd.openxmlformats-officedocument.wordprocessingml.document", "x-amz-tagging": "scan=yes", "if-none-match": "*"}
    edit = next(s for s in site.sent if s[0] == "editStudentAssignmentSubmission")[1]
    assert edit == {"id": "sub1", "response": "", "status": "SUBMITTED", "checkForSimilarity": True, "isWorksheet": False}


@pytest.mark.skipif(not CHROME, reason="needs Chrome")
@pytest.mark.parametrize("fail, ops", [
    ("signS3URL", ["signS3URL"]), ("PUT", ["signS3URL", "PUT"]), ("createAttachmentGroups", ["signS3URL", "PUT", "createAttachmentGroups"]),
    ("editStudentAssignmentSubmission", ["signS3URL", "PUT", "createAttachmentGroups", "editStudentAssignmentSubmission", "deleteAttachmentGroups"])])
def test_a_real_browser_leaves_nothing_behind(real, fail, ops):
    r, site, _ = real
    ask(r)
    site.fail = fail
    said = _said(r, "yes, hand it in")
    assert site.ops() == ops and " is in." not in said
    s = site.work["assignedStudents"][0]["submission"]
    assert s["status"] == "DRAFT" and not s["attachmentGroups"]


@pytest.mark.skipif(not CHROME, reason="needs Chrome")
def test_a_lost_answer_in_a_real_browser(real):
    r, site, _ = real
    ask(r)
    site.lose = True
    assert "is in" in _said(r, "yes, hand it in")
    assert site.ops().count("editStudentAssignmentSubmission") == 1 and "deleteAttachmentGroups" not in site.ops()


@pytest.mark.skipif(not CHROME, reason="needs Chrome")
def test_an_upload_that_takes_too_long_never_goes_in_later(real, monkeypatch):
    monkeypatch.setattr("jarvis.hand_in.UPLOAD_SECONDS", 1.5)
    r, site, _ = real
    ask(r)
    site.slow = threading.Event()
    said = _said(r, "yes, hand it in")
    site.slow.set()
    threading.Event().wait(1)
    assert "not handed in" in said and site.ops() == ["signS3URL", "PUT"]


@pytest.mark.skipif(not CHROME, reason="needs Chrome")
def test_the_page_can_send_nothing_else(real):
    r, site, _ = real
    js = (Path(__file__).parent.parent / "jarvis/toddle_hand_in.js").read_text(encoding="utf-8")

    def tries(page):
        page.eval(js)
        return page.eval("""(async () => { const out = [];
            for (const q of ['mutation x { a }', '# query\\nmutation x { a }']) { try { await window.__jarvis.send('x', q, {}); out.push('sent'); } catch (e) { out.push('no'); } }
            try { await window.__jarvisHandIn.clean(); } catch (e) {}
            return out.concat(Object.keys(window.__jarvisHandIn)); })()""")
    got = r.toddle.on_page(tries, WRITES, whole=True)
    assert got[:2] == ["no", "no"] and set(got[2:]) == {"file", "at", "agreement", "box", "go", "stop", "clean"} and site.ops() == []


# ---------- on the screen ----------
@pytest.mark.parametrize("label, goal, window, his", [
    ('press "Mark as done"', "finish my work", "Home", True), ("turn in the essay", "", "", True), ('press "Submit"', "hand my essay in on Toddle", "", True), ('press "Submit"', "", "Economics IA - Toddle", True),
    ('press "Submit"', "fill in the pizza form", "Pizza", False), ("delete the file", "tidy my essay folder", "", False)])
def test_a_press_that_hands_work_in_is_the_users_own_yes(label, goal, window, his):
    from jarvis.actions.screen import Result
    r = ActionRunner(None, None, screen=SimpleNamespace(run=lambda *a, **k: Result("ask", f"I'm about to {label}. Shall I go ahead?", label, []), _on=SimpleNamespace(front_window=lambda: window)))
    assert r._use_screen(goal)[0] == "ask" and r.pending.themselves is his
