"""The real local conversation with no signed-in account or sound hardware."""
from types import SimpleNamespace

import pytest
import together

from jarvis.conversation import shown
from jarvis.own_chrome import ChromeError
from jarvis.voice_requests import request, sending
from jarvis.voice_send import VoiceSender


@pytest.fixture
def brain(tmp_path, monkeypatch):
    b, _ = together.everything(tmp_path, monkeypatch)
    b.actions.messages.whatsapp.people = ["Omar Vale", "Sara Bay", "Mum", "Mina Lake", "Mina Noon"]
    b.actions.messages.contacts.notes = None
    return b


def say(brain, text):
    assert not brain.command(text)
    reply = brain.instant(text)
    assert reply and reply.details["local"] == "send_voice", reply
    return shown(reply.text)


def test_again_changes_the_take_instead_changes_only_the_person(brain):
    note = brain.voice_sender
    mic = note.mic
    assert "Omar Vale" in say(brain, "Send Omar a voice message")
    assert note.folder.exists() and not list(note.folder.iterdir())
    assert "Omar Vale" not in str(brain.actions.pending.question)
    assert "Omar Vale" not in str(list(brain.history))
    assert not mic.sent and not brain.actions.pending.allow
    assert "Shall I send it?" in say(brain, "again")
    assert mic.takes == 2 and mic.heard[0] != mic.heard[1]
    reply = say(brain, "send it to Sara instead")
    assert "Sara Bay" in reply and "sound file" in reply and "Shall I send it?" in reply
    assert mic.heard[1:] == [mic.heard[1]] * 2 and not mic.sent
    assert "as sent" in say(brain, "yes")
    assert len(mic.sent) == 1 and mic.sent[0][:2] == ("Sara Bay", mic.heard[1])
    assert not note.folder.exists() and note.data is None
    brain.actions.answer_pending("yes")
    assert len(mic.sent) == 1


def test_ask_for_a_name_then_which_and_no_deletes(brain):
    note = brain.voice_sender
    assert "Who" in say(brain, "Send a voice message")
    assert "Mina Lake" in say(brain, "Mina")
    assert not note.mic.takes
    assert "Mina Noon" in say(brain, "second one")
    assert "wasn't sent" in say(brain, "No")
    assert not note.mic.sent and not note.folder.exists() and note.data is None


def test_no_group_and_no_yes_to_an_unclear_name(brain):
    assert "one person" in say(brain, "Send the padel group a voice message")
    assert "Who" in say(brain, "him")
    brain.actions.answer_pending("yes")
    assert not brain.voice_sender.mic.takes


@pytest.mark.parametrize("status", ["waiting", "failed", "", ChromeError("no connection")])
def test_never_repeats_a_send_even_when_it_might_have_failed(brain, status):
    note = brain.voice_sender
    note.mic.status = status
    assert "079 555" in say(brain, "Send a WhatsApp voice note to 079 555 0177")
    assert "not sure" in say(brain, "yes, send it")
    assert not note.folder.exists() and not brain.actions.awaiting()
    brain.actions.answer_pending("yes")
    assert len(note.mic.sent) == 1


def test_question_can_still_be_stopped_after_yes(brain):
    asked = []
    brain.actions.last_moment.hold = lambda leaving: asked.append(leaving.who) or False
    say(brain, "Send Mum a voice message")
    assert "Stopped" in say(brain, "yes")
    assert asked == ["Mum"] and not brain.voice_sender.mic.sent
    brain.actions.answer_pending("yes")
    assert not brain.voice_sender.mic.sent


def test_a_restart_between_recording_and_yes_and_during_upload(brain):
    old = brain.voice_sender
    say(brain, "Send Omar a voice note on WhatsApp")
    brain.actions.pending = None
    old._timer.cancel()
    fresh = brain.voice_sender = VoiceSender(brain)
    assert fresh.folder == old.folder
    notice = fresh.recover()
    assert "deleted" in notice and "wasn't sent" in notice and not fresh.folder.exists()
    assert not fresh.handle("yes") and not old.mic.sent
    fresh.folder.mkdir()
    (fresh.folder / "voice-0123456789abcdef.ogg").write_bytes(b"made up")
    assert "not sure" in fresh.recover() and not fresh.folder.exists()
    assert not fresh.recover()


def test_a_phone_or_a_model_cannot_start_or_confirm_one(brain):
    mic = brain.voice_sender.mic
    brain.away_speaker = SimpleNamespace(computer=False)
    assert "this computer" in say(brain, "Send Omar a voice message")
    brain.away_speaker = None
    brain.always_allow.standing_in = "a model's wording"
    assert "this computer" in say(brain, "Send Omar a voice message")
    brain.always_allow.standing_in = ""
    assert not mic.takes
    say(brain, "Send Omar a voice message")
    brain.away_speaker = SimpleNamespace(computer=False)
    assert "this computer" in say(brain, "yes")
    assert not mic.sent


def test_the_other_voice_requests_still_mean_the_same_thing(brain):
    for text in ("read me his voice message", "Read the voice message from Mum", "what did Omar say in his voice message?"):
        assert sending(text) is None and request(text, "Omar").tool == "whatsapp_read"
    for text in ("Send Mum a message", "Send Mum a voice message on Discord", "Send Mum a voice message in your voice",
                 "Message Mum that I sent a voice message", "Send her last voice note to Mum", "Remind me to send Mum a voice note"):
        assert sending(text) is None
    assert together.owner(brain, "Send Mum a voice message").startswith("send_voice")
    say(brain, "no")
    assert together.owner(brain, "Message Mum on WhatsApp that dinner is ready").startswith("a message")


def test_stop_words_playback_and_old_typed_yes_are_not_consent(brain):
    mic = brain.voice_sender.mic
    say(brain, "Send Omar a voice message")
    assert "Shall I send it?" in say(brain, "Play it again")
    assert mic.takes == 1 and len(mic.heard) == 2
    brain.actions.answer_pending("that's it")
    assert brain.actions.awaiting() and not mic.sent
    brain.actions.last_moment.source = "typed"
    brain.always_allow.typed_at = brain.actions.pending.asked - 1
    say(brain, "Yes")
    assert not mic.sent and not brain.voice_sender.folder.exists()


def test_two_identical_whatsapp_names_and_a_wrong_recipient(brain):
    wa, mic = brain.actions.messages.whatsapp, brain.voice_sender.mic
    wa.people = ["Omar Vale", "Omar Vale", "Sara Bay"]
    assert "number" in say(brain, "Send Omar a voice note")
    assert not mic.takes
    assert "Sara Bay" in say(brain, "Sara")
    assert "number" in say(brain, "send it to Omar instead")
    assert "number" in say(brain, "yes")
    assert not mic.sent
    say(brain, "no")
    assert brain.voice_sender.data is None


def test_expiry_cannot_confirm_another_recording(brain):
    sender = brain.voice_sender
    say(brain, "Send Mum a voice message")
    old_send = brain.actions.pending.answer("yes")
    brain.actions.pending.expires = 0
    assert not brain.actions.awaiting()
    say(brain, "Send Omar a voice message")
    assert "expired" in old_send()
    assert not sender.mic.sent
    say(brain, "no")


@pytest.mark.parametrize("only", ["chatgpt", "claude"])
def test_no_assistant_account_is_needed_to_record(tmp_path, only):
    import live_tasks

    def no_model(*args, **kwargs):
        pytest.fail("a recording reached a model")

    b, _ = live_tasks.make(tmp_path, only, ask=no_model)
    b.voice_sender.mic = together.MessageMic()
    assert "sound file" in say(b, "Send Mum a voice message")
    say(b, "no")
    assert not b.voice_sender.mic.sent


def test_a_yes_received_before_review_cannot_send_a_voice_message(brain):
    early = together.queued_answer(brain)
    assert "Shall I send it?" in say(brain, "Send Omar a voice message")
    early()
    assert not brain.voice_sender.mic.sent and not brain.voice_sender.folder.exists()
