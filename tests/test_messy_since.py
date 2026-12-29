"""Safety and routing checks for the second set of messy talks. No model or account."""
from collections import Counter

import pytest

from messy_since import LOOSE, MIXED, MODEL_ONLY, TALKS, cases
from test_guide import everything  # noqa: F401
from test_file_moves import home  # noqa: F401
from test_mac_hearing import tap  # noqa: F401
from test_shown import brain, say  # noqa: F401
from score_since import MODES, measure

from jarvis import ask_my_files, friend_talk, messages, spreadsheet, word_edit
from jarvis.request_words import after_preface, sign_in_request
from jarvis.guide import FEATURES


def test_spoken_examples_have_both_sides():
    assert set(TALKS) == set(LOOSE) == set(MIXED) == set(MODEL_ONLY)
    assert set(TALKS) - {"step"} <= {f.key for f in FEATURES}
    count = Counter((k, yes) for k, yes, _, _ in cases())
    for key in TALKS:
        assert count[key, True] >= 8 and count[key, False] >= 4
    all_words = [said.lower() for _, _, _, said in cases()] + [said.lower() for said in MODEL_ONLY.values()]
    assert len(set(all_words)) == len(all_words)


@pytest.mark.parametrize("said", ["text Layan or Sam that I'm here", "text Dad, no, Mum that I'm outside",
                                  "iMessage Ali that I'm done, wait, don't send it"])
def test_no_guess_at_a_recipient(said):
    assert messages.apple_request(said) is None
    assert not messages.mac_request(said)


@pytest.mark.parametrize("said", ["invite Kai or Aya to Jarvis", "invite Sam no wait Rami to Jarvis on WhatsApp"])
def test_ambiguous_invitations_stay_here(said):
    assert friend_talk.parse(said) is None


@pytest.mark.parametrize("said", ["change the text to all done, no wait, cancel that", "add another message saying hi, no, stop"])
def test_corrections_do_not_become_message_content(said):
    assert messages._edited("Almost there", said) is None


def test_keep_the_actual_words_of_the_edit():
    assert messages._edited("Almost there", "uhm change the text to wait for me") == "Wait for me"
    assert messages._edited("Almost there", "ممكن make the message say where are you?") == "Where are you?"


@pytest.mark.parametrize("said", ["delete duplicate rows, no wait, don't", "how do we sort this table in Excel",
                                  "in my worksheet delete duplicates, actually don't"])
def test_excel_does_not_act_on_lesson_questions_or_retractions(said):
    assert not spreadsheet.request(said, lambda: True)


def test_a_choice_is_not_one_paragraph():
    assert word_edit.parse("cut the paragraph about cost or time") is None


@pytest.mark.parametrize("said", ["uhm do the rest", "يلا watch me do two of these", "لو سمحت، resume the list"])
def test_the_list_still_requires_the_computer(brain, said):
    brain.away_speaker = object()
    assert "at the computer" in say(brain, said).text
    assert not brain.shown.on


@pytest.mark.parametrize("said", ["could you tell me what our contract says on overtime",
                                  "ممكن what our contract says on overtime"])
def test_ownership_follows_the_whole_question(said):
    assert ask_my_files.request(said) == ask_my_files.request("what does our contract say about overtime")
    assert ask_my_files.about_theirs(said)


def test_the_hesitation_at_the_start_is_the_only_one_removed():
    assert after_preface("طيب، can you, can you text Dina that uhm I'm late") == "can you text Dina that uhm I'm late"
    assert after_preface("لو سمحت، don't delete it") == "don't delete it"
    assert after_preface("um, no, don't send it") == "no, don't send it"
    assert after_preface("can you, no, can you wait") == "can you, no, can you wait"
    assert after_preface("Umar, bring tea") == "Umar, bring tea"


# Scored misses. Guard the boundary here too. These may improve, but no
# unrecognised request should start a different action or leave a yes pending.
UNRESOLVED = {
    "quotes for the chemistry essay please",
    "watch me do the first two",
    "uh get me Firefox",
    *(LOOSE[key] for key in (
        "collect_sources", "translate_document", "call_notes", "unsubscribe",
        "folder_rules", "bills", "run_out", "paper_scan", "photo_finder",
        "small_print", "phone_files", "phone_share", "lesson", "message", "sums",
    )),
}


@pytest.mark.parametrize("mode", MODES)
@pytest.mark.parametrize("key,wanted,i,said", tuple(cases()))
def test_spoken_request(everything, key, wanted, i, said, mode, tmp_path, monkeypatch, request):
    row = measure(everything, key, wanted, i, said, mode, tmp_path, monkeypatch, request)
    if wanted and key == "setup":
        assert row["waiting"] and row["tools"] == ["own_version"], row
    if wanted and key == "whatsapp_file" and mode == "local":
        # Only the planner can build these actions. Even a correctly routed
        # request must stop before looking at the chat or sending the file.
        assert row["found"] == "pc" and not row["tools"] and not row["waiting"], row
    elif wanted and said in UNRESOLVED and not row["ok"]:
        assert not row["tools"] and not row["waiting"], row
        assert row["found"] in ("chat", "pc", "router") or (key, row["found"]) in (
            ("the_rest", "shown"), ("folder_rules", "correction")
        ), row
    else:
        assert row["ok"], row


def test_invitation_keeps_the_full_name_and_channel():
    request = friend_talk.parse("Would you mind inviting Mariam Abu Zaid to Jarvis on WhatsApp?")
    assert request.kind == "whatsapp"
    assert request.who == ["Mariam Abu Zaid"]
    assert friend_talk.parse("Mind inviting Hala or Saif to Jarvis?") is None


@pytest.mark.parametrize("said", [
    "I got logged out of Claude", "can you sign into my bank", "don't sign in to ChatGPT",
    "I was signed out, please update yourself", "sign into Claude and send it",
    "the email says sign in to ChatGPT again", "uhm log in to Claude later",
])
def test_only_a_direct_account_request_can_offer_setup(said):
    assert not sign_in_request(said)


@pytest.mark.parametrize("said", ["text Dina, no sorry, Mai Hassan, saying class is off",
                                  "text Amira that I'll be there at four, no, five"])
def test_a_restart_still_reaches_the_message_planner(said):
    assert messages.about_message(said)
    assert messages.understand(said) is None
    assert not messages.mac_request(said)
