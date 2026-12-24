"""What he says when asked for something they left out in the setup (jarvis/left_out.py)."""
import pytest

from jarvis import left_out
from jarvis.welcome import choices

NOTHING = choices.settings({"called": "sir"}, True, False)
ALL = choices.settings({"called": "sir", "extras": {e[0]: True for e in choices.EXTRAS}}, True, True)

ASKED = {
    "email": ["check my email", "Any new emails?", "read my latest email", "do I have any unread emails", "what's in my inbox?", "email Leo that I'm running late", "send an email to my tutor",
              "Can you check my emails please", "any emails from Sara?", "reply to the last email saying yes", "send Leo an email about padel"],
    "calendar": ["what's on my calendar tomorrow?", "add dentist on Friday at 4 to my calendar", "am I free on Friday at 6?", "what's my next meeting"],
    "whatsapp": ["any new WhatsApps?", "message Leo on WhatsApp that I'm late", "what did Sam say on WhatsApp?"],
    "discord": ["tell Omar I'm on my way on Discord", "message Omar on discord that I'm late"],
    "messages": ["text Leo that I'm late", "message my mum saying I'm on my way", "any new messages?"],
    "school": ["what's due this week?", "do I have any homework?", "what lessons do I have tomorrow?", "sign in to Toddle"],
}
NOT_FOR_THIS = ["write an email to my landlord about the heating", "what is WhatsApp?", "open whatsapp", "how do I set up email on my phone", "what's an email signature?", "tell me something nice about the sea",
                "write a message for my friend's birthday", "is oat milk free of sugar?", "what's a calendar year", "text to speech, how does it work?", "how does discord make money", "draft an email to my boss asking for a day off",
                "explain the difference between email and post", "remind me to email Leo at six", "when is the exam due date usually", "show me how to write an email", "what's the weather", "who invented email", "what are the advantages of email marketing"]


@pytest.mark.parametrize("kind,said", [(k, s) for k, all_ in ASKED.items() for s in all_])
def test_he_says_that_it_is_not_connected_and_how_to_connect_it(kind, said):
    got = left_out.about(said, NOTHING, mac=False)
    assert got and got[0] == kind and "run your setup" in got[1] and "connected" in got[1]
    assert left_out.about(said, ALL, mac=False) is None  # connected, so for the part of him that does it


@pytest.mark.parametrize("said", NOT_FOR_THIS)
def test_what_only_mentions_one_of_them_is_answered_as_ever(said):
    assert left_out.about(said, NOTHING, mac=False) is None


def test_a_mac_has_its_calendar_without_email():
    raw = choices.on_a_mac(NOTHING)
    assert left_out.about("what's on my calendar tomorrow?", raw, mac=True) is None
    assert left_out.about("check my email", raw, mac=True)[0] == "email"
