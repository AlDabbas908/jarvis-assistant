"""A yes to "Shall I send it?" that was misheard still sends; a yes with a change, or a no, never does.
The first group is from the user's logs of 2026-12-22 and 23, where each one had the message read out again."""
import pytest
from test_actions import FakeOutlook, FakePC

from jarvis.actions import Action, ActionRunner, Plan
from jarvis.actions.runner import confirm_reply

HEARD = ["Yes, andat.", "Yeah, yeah, just subbed it.", "Yeah, I signed it.", "Yes, I did.", "Well, yeah, send it."]
LIKELY = ["yes, andet", "Yes, and it.", "Yes, sent it.", "Yeah, sanded.", "Yes, end it.", "Yes please, sand it now", "Uh, yes, send it",
          "Okay, sent it, Jarvis.", "Yes, sendit", "Oh, sorry, yes, send it"]
UNCLEAR = ["Yes, Sunday.", "Yes, and", "Yes, but", "Yeah, Sandy.", "Yes, Santa bit."]
CHANGES = ["Yes, but shorter", "yes, but make it shorter", "yes, and tell them I said hi", "Yes, send it to Sarah instead",
           "Yes, send it at five", "Yes, edit it", "Yes, edit", "Yes, amend it", "Yes, add it", "yes, sign it Mohammed", "Yes, and add that I'm late",
           "Yeah, more formal", "Yes, at 9", "Well, sorry, no, but modified a bit", "Yes, I sent it to Omar yesterday"]
REFUSALS = ["No.", "Well, no.", "no, andat", "Yes, no, don't send it", "Yeah, wait", "Uh, no, leave it", "Yes, undo it", "Yes, don't, andat"]


def asking():
    r = ActionRunner(FakePC(), FakeOutlook(), settle_seconds=0)
    r.run(Plan(actions=[Action("email_draft", to="Ahmed", subject="Late", text="Hi Ahmed, running late.\n\nBest,")]))
    assert r.awaiting()
    return r


def sent(r):
    return ("send",) in r.outlook.calls


@pytest.mark.parametrize("said", HEARD + LIKELY)
def test_a_misheard_yes_sends_it(said):
    r = asking()
    assert "Sent" in r.answer_pending(said) and sent(r)


@pytest.mark.parametrize("said", UNCLEAR)
def test_an_unclear_yes_gets_one_short_question(said):
    r = asking()
    assert r.answer_pending(said) == "Yes or no, sir?"
    assert not sent(r) and r.awaiting() and r.changing is None  # nothing thrown away or written again
    assert "Sent" in r.answer_pending("yes") and sent(r)


@pytest.mark.parametrize("said", CHANGES)
def test_a_yes_with_a_change_goes_to_the_planner(said):
    r = asking()
    assert r.answer_pending(said) is None
    assert not sent(r) and "running late" in r.changing


@pytest.mark.parametrize("said", REFUSALS)
def test_a_no_never_sends(said):
    r = asking()
    r.answer_pending(said)
    assert not sent(r)


def test_a_misheard_send_it_only_counts_when_sending():
    assert confirm_reply("Yes, andat.", False, "Shut down the PC?") != "yes"


def test_a_draft_left_waiting_still_needs_a_clear_send_it():
    r = asking()
    assert r.answer_pending("what's the weather") is None and r.pending.parked
    for said in ("Yes, andat.", "Yes, Sunday."):
        assert r.answer_pending(said) is None and not sent(r)
    assert "Sent" in r.answer_pending("Well, yes, send it")
