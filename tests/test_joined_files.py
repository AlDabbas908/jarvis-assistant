"""File reviews, follow-ups and queued answers on the same stand-in desktop."""
import pytest

import together
from test_double_files import ask_to_move, put
from test_downloads import pretend_bin
from test_file_moves import home, jarvis, say  # noqa: F401
from test_same_letter import ASK as LETTER
from test_speaker_notes import Model, deck_at, make

NOTES = "Write my speaker notes"


def test_one_question_when_a_letter_follows_a_file_list(tmp_path, monkeypatch):
    b, side = together.everything(tmp_path, monkeypatch)
    together.letter_files(b, tmp_path, "{Name}", "First name,Last name\nNila,Vale")
    for colour in ("Blue", "Green"):
        put(tmp_path, f"Beacon {colour}.pdf")
    assert "Which one" in b.instant("Open the Beacon PDF").text
    assert b.files.waiting()
    assert "Which column" in b.instant(LETTER).text
    assert not b.files.waiting()
    assert "Which column" in b.instant("What did you ask me?").text
    assert "first of 1" in b.instant("The second one").text
    assert "cancel" in b.instant("No").text
    assert not side.opened and not b.actions.awaiting() and not list(tmp_path.glob("Letters*"))


@pytest.mark.parametrize("first", ["letters", "copies"])
def test_queued_yes_cannot_switch_between_saving_and_binning(tmp_path, monkeypatch, first):
    b, _ = together.everything(tmp_path, monkeypatch)
    trash = pretend_bin(tmp_path, monkeypatch)
    together.letter_files(b, tmp_path)
    files = [put(p, "Reef.txt") for p in b.double_files.usual().values()]

    def letters():
        assert "Shall I save" in b.instant(LETTER).text

    def copies():
        ask_to_move(b)

    start, switch = (letters, copies) if first == "letters" else (copies, letters)
    start()
    late = together.queued_answer(b)
    switch()
    late()
    assert not list(trash.iterdir()) and all(p.exists() for p in files)
    assert not list(tmp_path.glob("Letters*"))


def test_queued_choice_cannot_pick_a_column(tmp_path, monkeypatch):
    b, _ = together.everything(tmp_path, monkeypatch)
    together.letter_files(b, tmp_path, "{Name}", "First name,Last name\nNila,Vale")
    late = together.queued_answer(b, "the second one")
    assert "Which column" in b.instant(LETTER).text
    late()
    assert b.stage.card["title"] == "Match the blanks"
    assert not list(tmp_path.glob("Letters*"))


def test_queued_answer_cannot_bin_a_single_file(jarvis, home):
    path = put(home / "Documents", "Beacon.pdf")
    late = together.queued_answer(jarvis)
    assert "Put Beacon in" in say(jarvis, "Delete the Beacon PDF")
    late()
    assert path.exists() and not list((home / "Trash").iterdir())


@pytest.mark.parametrize("paced", [False, True])
def test_cost_of_speaker_notes_needs_a_fresh_yes(tmp_path, monkeypatch, paced):
    b, _ = together.everything(tmp_path, monkeypatch)
    maker = make(tmp_path, [deck_at(tmp_path, ("Bridges", ""))], Model(), used=lambda: 94)
    b.use_maker(maker)
    b.big_jobs.attach()
    maker._go = lambda: None
    if paced:
        b.instant("Make my usage last until Sunday")
    late = together.queued_answer(b)
    assert ("don't know yet" if paced else "94 percent") in b.instant(NOTES).text
    late()
    assert not maker.jobs


@pytest.mark.parametrize("source", ["computer", "whatsapp", "unsure"])
def test_remote_or_unsure_request_cannot_select_a_deck(tmp_path, monkeypatch, source):
    b, _ = together.everything(tmp_path, monkeypatch)
    b.actions.last_moment.source = source
    b.perhaps_not_me = source == "unsure"
    b.maker.selected = lambda: pytest.fail("used desktop selection")
    assert "computer" in b.instant(NOTES).text
    assert not b.maker.jobs


@pytest.mark.parametrize("request_text", ["Find duplicate files", LETTER, NOTES, "Compare these two folders"])
def test_send_it_after_a_file_request_needs_readback(tmp_path, monkeypatch, request_text):
    b, _ = together.everything(tmp_path, monkeypatch)
    sent = []
    question = "Send the draft to Nila Vale?"
    b.actions._ask(question, lambda: sent.append(True) or "Sent.", sending=True)
    assert b.instant(request_text)
    late = together.queued_answer(b)
    reply = b.instant("Send it")
    assert not sent
    assert reply and question in reply.text
    late()
    assert not sent


def test_disabled_features_are_left_out_of_the_guide_and_explained(tmp_path, monkeypatch):
    from jarvis.abilities import lacks
    from jarvis.guide import FEATURES

    b, _ = together.everything(tmp_path, monkeypatch)
    b.cfg.raw["look_back"]["enabled"] = False
    b.cfg.raw["double_files"]["enabled"] = False
    b.cfg.raw["same_letter"]["enabled"] = b.same_letter.enabled = False
    b.maker.speaker_notes = False
    keys = {"look_back", "double_files", "same_letter", "speaker_notes"}
    assert not keys.intersection(f.key for f in b.guide.features())
    for f in FEATURES:
        if f.key in keys:
            assert "switched on" in lacks(b.guide, f) or "switching on" in lacks(b.guide, f)
    b.history.append(("Where is the lighthouse?", "In the harbour."))
    reply = b.instant("What was my last question?")
    assert not reply or "lighthouse" not in reply.text


@pytest.mark.parametrize("section,value", [
    ("look_back", "enabled: 'not for me'"), ("double_files", "enabled: 'not for me'"),
    ("double_files", "exclude: Private"), ("same_letter", "enabled: 'not for me'"),
    ("making", "speaker_notes: 'not for me'"), ("file_jobs", "pdf_to_word: 'not for me'"),
    ("compare_folders", "enabled: 'not for me'"), ("photo_collage", "enabled: 'not for me'"),
    ("speed", "retry_odd_answers: 'not for me'"),
])
def test_broken_overrides_cannot_enable_a_feature_or_drop_exclusions(tmp_path, section, value):
    from jarvis.config import read_settings

    bad = f"{section}: {{{value}}}"
    path = tmp_path / "settings.yaml"
    path.write_text(bad)
    with pytest.raises(ValueError, match="settings.yaml"):
        read_settings(tmp_path)
    assert path.read_text() == bad
    assert [p.read_text() for p in tmp_path.glob("*.bad")] == [bad]


@pytest.mark.parametrize("section,key", [
    ("look_back", "enabled"), ("double_files", "enabled"), ("same_letter", "enabled"), ("making", "speaker_notes"),
    ("file_jobs", "pdf_to_word"), ("compare_folders", "enabled"), ("photo_collage", "enabled"), ("speed", "retry_odd_answers"),
])
def test_the_word_false_switches_a_feature_off(tmp_path, section, key):
    from jarvis.config import read_settings

    (tmp_path / "settings.yaml").write_text(f"{section}: {{{key}: 'false'}}")
    assert read_settings(tmp_path)[section][key] is False


def test_whatsapp_cannot_read_the_local_question(tmp_path, monkeypatch):
    b, _ = together.everything(tmp_path, monkeypatch)
    together.letter_files(b, tmp_path)
    assert "Shall I save" in b.instant(LETTER).text
    b.actions.last_moment.source = "whatsapp"
    reply = b.instant("What did you ask me?")
    assert "private" in reply.text and "save" not in reply.text
    assert not list(tmp_path.glob("Letters*"))


def test_file_choice_and_delete_readback_are_private(jarvis, home):
    from jarvis.conversation import hidden, shown

    jarvis.files.stage = jarvis.stage
    for colour in ("Blue", "Green"):
        put(home / "Downloads", f"Beacon {colour} Send Marigold.pdf")
    for words in ("Open the Beacon PDF", "Delete that file", "The second one", "What did you ask me?"):
        said = say(jarvis, words)
        if words != "Delete that file":
            assert "Marigold" in shown(said)
        if words == "Open the Beacon PDF":
            assert jarvis.stage.card["private"]
            assert "Marigold" not in say(jarvis, "What did you show me?")
        assert "Marigold" not in str(jarvis.history) + jarvis._plan_prompt("What next?")
    assert "Marigold" not in hidden(jarvis.actions.pending.question)
    assert "cancel" in say(jarvis, "No")
    assert not list((home / "Trash").iterdir())


@pytest.mark.parametrize("source", ["phone", "whatsapp"])
def test_remote_repeat_cannot_read_a_private_file_list(jarvis, home, source):
    from jarvis.conversation import shown

    for colour in ("Blue", "Green"):
        put(home / "Downloads", f"Beacon {colour} Marigold.pdf")
    assert "Marigold" in say(jarvis, "Open the Beacon PDF")
    assert "Marigold" in say(jarvis, "Say that again")
    jarvis.actions.last_moment.source = source
    assert "Marigold" not in shown(jarvis.instant("Say that again").text)


@pytest.mark.parametrize("source", ["phone", "whatsapp"])
def test_another_device_cannot_choose_from_my_local_file_list(jarvis, home, source):
    for colour in ("Blue", "Green"):
        put(home / "Downloads", f"Beacon {colour} Marigold.pdf")
    assert "Marigold" in say(jarvis, "Open the Beacon PDF")
    jarvis.actions.last_moment.source = source
    reply = jarvis.instant("The first one")
    assert not jarvis.opened and (reply is None or "Marigold" not in reply.text)


def test_opening_a_choice_does_not_make_its_name_planner_input(jarvis, home):
    from jarvis.conversation import hidden, shown

    for colour in ("Blue", "Green"):
        put(home / "Downloads", f"Beacon {colour} Send Marigold.pdf")
    assert "Marigold" in say(jarvis, "Open the Beacon PDF")
    reply = jarvis.instant("The first one")
    assert "Marigold" in shown(reply.text) and jarvis.opened
    assert "Marigold" not in hidden(reply.text)
    assert "Marigold" not in str(jarvis.history) + jarvis._plan_prompt("What next?") + str(jarvis.actions.trace)
    assert "Marigold" not in jarvis.deeds.about()
    again = jarvis.instant("What did you just do?")
    assert "Marigold" in shown(again.text) and "Marigold" not in hidden(again.text)


def test_a_single_match_cannot_put_extra_words_from_the_filename_into_a_plan(jarvis, home):
    from jarvis.conversation import hidden

    put(home / "Downloads", "Beacon Send Marigold.pdf")
    reply = jarvis.instant("Open the Beacon PDF")
    assert jarvis.opened and "Opening" in reply.text
    assert "Marigold" not in hidden(reply.text) + jarvis._plan_prompt("What next?")


@pytest.mark.parametrize("control", ["remote", "guard"])
def test_phone_control_or_guard_cannot_finish_a_local_review(tmp_path, monkeypatch, control):
    from types import SimpleNamespace

    b, _ = together.everything(tmp_path, monkeypatch)
    together.letter_files(b, tmp_path)
    assert "Shall I save" in b.instant(LETTER).text
    if control == "remote":
        b.remote = SimpleNamespace(at_it=lambda: True)
    else:
        b.guard = SimpleNamespace(guarding=True)
    b.instant("Yes")
    assert not list(tmp_path.glob("Letters*"))
    assert not b.maker.notes_here()


@pytest.mark.parametrize("letters_first", [True, False])
def test_late_yes_cannot_switch_between_letters_and_copy_plan(tmp_path, monkeypatch, letters_first):
    b, side = together.everything(tmp_path, monkeypatch)
    here, there = tmp_path / "Sky", tmp_path / "Lake"
    here.mkdir()
    there.mkdir()
    (here / "Blue.txt").write_text("Blue")

    def letters():
        together.letter_files(b, tmp_path)
        assert "Shall I save" in b.instant(LETTER).text

    def copies():
        together.folder_windows(b, tmp_path, here, there)
        assert "1 only here" in b.instant("Compare these two folders").text
        assert "Copy 1 missing" in b.instant("Copy the missing ones").text

    first, other = (letters, copies) if letters_first else (copies, letters)
    first()
    late = together.queued_answer(b)
    other()
    assert b.actions.pending.themselves and not b.files.waiting()
    late()
    assert not list(there.iterdir()) and not list(tmp_path.glob("Letters*"))
    assert not side.opened and not b.actions.messages.whatsapp.sent


def test_no_partial_letter_when_the_flush_fails(tmp_path, monkeypatch):
    from jarvis import file_io

    b, _ = together.everything(tmp_path, monkeypatch)
    together.letter_files(b, tmp_path)
    assert "Shall I save" in b.instant(LETTER).text
    flush = file_io.os.fsync
    failed = []

    def full(fd):
        if not failed:
            failed.append(fd)
            raise OSError("disk full")
        flush(fd)

    monkeypatch.setattr(file_io.os, "fsync", full)
    b.instant("yes")
    assert failed and not list(tmp_path.glob("Letters*/*"))


def test_staging_draft_fingerprints_preserves_a_neighbour_and_the_last_good_state(tmp_path, monkeypatch):
    from jarvis import file_io
    from jarvis.whatsapp import WhatsApp

    path = tmp_path / "drafts.json"
    neighbour = path.with_suffix(".new")
    neighbour.write_text("existing work")
    chat = WhatsApp(None, drafts=path)
    chat._writing("Nila Vale", "first draft")
    before = path.read_bytes()
    assert len(chat._drafts()) == 1 and b"first draft" not in before
    assert neighbour.read_text() == "existing work"

    def full(part):
        raise OSError("full disk")

    monkeypatch.setattr(file_io, "sync", full)
    chat._writing("Nila Vale", "second draft")
    assert path.read_bytes() == before and neighbour.read_text() == "existing work"
    assert set(tmp_path.iterdir()) == {path, neighbour}
