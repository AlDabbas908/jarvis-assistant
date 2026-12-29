""" "Try it another way" (another_way.py): a road not taken yet, three at most, and never what may already have gone."""
import types

import pytest

pytest.importorskip("PIL")
from test_repeating import act, email, jarvis, plan

import jarvis.main as jmain
from jarvis.actions import ActionError
from jarvis.actions.runner import Action
from jarvis.another_way import Ways, wants


@pytest.mark.parametrize("said", ["Try it another way", "try another way", "Do it a different way", "That didn't work, try something else", "Is there another way?", "Find another way to do it",
                                  "no, try that some other way please", "Jarvis, do it differently", "That's not it. Try another way.", "It didn't open, try a different way", "another way"])
def test_wanted(said):
    assert wants(said)


@pytest.mark.parametrize("said", ["explain it another way", "say it another way", "is there another way to school?", "try again", "try the other door", "what's another way to say happy?", "find another one", "send it another way to Maya"])
def test_not_wanted(said):
    assert not wants(said)


def ways(*steps, said="Open Toldun", **kw):
    w = Ways(clock=lambda: 1000.0, **kw)
    w.note(said, list(steps))
    return w


FAILED = {"tool": "open", "target": "Toldun", "error": "I couldn't find an app called Toldun."}


def test_the_same_road_is_never_taken_twice():
    w = ways(FAILED)
    again = w.again()
    ok, no = again.left([Action("open", "toldun"), Action("open_url", "https://toldun.example"), Action("message", "whatsapp", "hi", "Maya"), Action("power", "restart")], w.tried)
    assert [a.tool for a in ok] == ["open_url", "message"] and [a.tool for a in no] == ["open", "power"]
    assert "couldn't find an app called Toldun" in again.prompt and "use_screen" in again.prompt


@pytest.mark.parametrize("said, trace", [
    ("send it", [{"confirmed": "Shall I send it?"}, {"error": "I can't tell whether it went."}]),
    ("delete the email from the shop", [{"tool": "email_delete", "target": "shop", "error": "Outlook didn't answer."}]),
    ("buy the blue shoes", [{"tool": "use_screen", "target": "buy the blue shoes", "error": "I lost the page."}]),
    ("hand in my essay", [{"tool": "hand_in", "target": "essay", "error": "It timed out."}]),
    ("type hello and press enter", [{"tool": "type_text", "text": "hello"}, {"tool": "press_keys", "target": "enter"}])])
def test_what_may_have_gone_is_not_tried_again(said, trace):
    w = ways(FAILED, said="open Toldun")
    w.note(said, trace)
    assert w.ours("try it another way") and "already have gone" in w.refusal() and not w.by_himself_now()


def test_the_part_that_went_is_left_out():
    w = ways(FAILED, {"tool": "recycle_bin", "target": "empty"}, said="open Toldun and empty the bin")
    again = w.again()
    assert not w.refusal() and again.allowed.isdisjoint({"recycle_bin", "use_screen", "message", "email_draft"}) and "Leave that part out" in again.prompt


def test_a_message_that_was_never_written_can_be():
    w = ways({"tool": "message", "target": "discord", "to": "Maya", "text": "hi", "error": "Discord isn't open."}, said="tell Maya hi")
    assert not w.refusal() and "message" in w.again().allowed


def test_the_hands_stay_away_from_what_is_final():
    assert "use_screen" not in ways(FAILED, said="order a pizza in Toldun").again().allowed
    assert "use_screen" not in ways(FAILED).again(himself=True).allowed


def test_three_at_most():
    w = ways(FAILED)
    w.tried_again([{"tool": "open_url", "target": "a.example", "error": "No page."}])
    assert not w.refusal()
    w.tried_again([{"tool": "search_web", "target": "toldun"}])
    assert w.refusal().startswith("I've tried 3 ways") and "open Toldun" in w.refusal()


def test_the_talk_moves_on():
    w = ways(FAILED)
    w.note("it didn't open", [])
    assert w.ours("try another way")
    w.note("what is a gerund?", None)
    assert not w.ours("try another way")


# --- in the whole program ---
def heard(brain, text):
    from test_repeating import Speaker

    brain.log = types.SimpleNamespace(write=lambda *a, **d: None, error=lambda *a, **k: None, enabled=False)
    speaker = Speaker()
    return speaker.said, jmain.respond(brain, speaker, text)


def broken(brain, *names):
    """Apps he can't find."""
    pc, was = brain.actions.pc, brain.actions.pc.open

    def open_(target, *a, **k):
        if target in names:
            raise ActionError(f"I couldn't find an app called {target}.")
        return was(target, *a, **k)
    pc.open = open_
    return brain


def test_he_looks_for_one_other_way_by_himself(tmp_path):
    brain, model = jarvis(tmp_path, plan(act("open", "Quillpad")), plan(act("open_url", "https://quillpad.example"), say="I'll open its website instead."))
    broken(brain, "Quillpad")
    said, entry = heard(brain, "Could you get Quillpad up for me on the pc")
    assert "couldn't find an app called Quillpad" in said[-1] and "website instead" in said[-1]
    assert [s["tool"] for s in entry["steps"]] == ["open", "open_url"] and "already tried" in model.prompts[-1]


def test_not_by_himself_when_that_is_off_and_then_when_asked(tmp_path):
    brain, model = jarvis(tmp_path, plan(act("open", "Quillpad")), plan(act("open", "Quillpad"), act("open_url", "https://quillpad.example"), say="I'll open its website instead."))
    broken(brain, "Quillpad").ways.by_himself = False
    said, entry = heard(brain, "Could you get Quillpad up for me on the pc")
    assert "website" not in said[-1]
    said, entry = heard(brain, "Try it another way")
    assert entry["local"] == "another_way" and [s["tool"] for s in entry["steps"]] == ["open_url"] and brain.ways.roads == 2


def test_an_email_is_never_sent_twice(tmp_path):
    brain, model = jarvis(tmp_path, plan(email("Well done!", to="Maya")))
    heard(brain, "Send an email to Maya saying well done")
    heard(brain, "yes")
    said, entry = heard(brain, "Try it another way")
    assert "already have gone through" in said[-1] and entry["local"] == "another_way"
    assert len([c for c in brain.actions.outlook.calls if c[0] == "send"]) == 1


def test_an_explicit_mishearing_retires_the_request_before_a_retry(tmp_path):
    brain, _ = jarvis(tmp_path, plan(email("Good work!", to="Nima")))
    heard(brain, "Send an email to Nima saying good work")
    assert brain.actions.awaiting()
    heard(brain, "That's not what I said")
    assert not brain.actions.awaiting() and brain.what_heard.asking()
    assert not brain.ways.ours("Try it another way")
