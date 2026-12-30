"""Undo at the edge that made each change. No desktop, printer, account or model."""
import copy
import os
import threading
from datetime import timedelta
from types import SimpleNamespace

import pytest
import together
from test_deeds import do, jarvis, say  # noqa: F401
from test_print_jobs import desk, say as print_request  # noqa: F401

from jarvis import undo_warning
from jarvis.config import read_settings
from jarvis.deeds import Deeds, HOW
from jarvis.deeds_kept import files_how, made_how


def restart(brain, hours=0):
    old = brain.deeds
    now = old.now() + timedelta(hours=hours)
    brain.actions.deeds = brain.deeds = Deeds(brain, old.path, now=lambda: now)


def undo(brain):
    answer = say(brain, "undo that")
    return say(brain, "yes") if brain.actions.awaiting() else answer


@pytest.mark.parametrize("only", ["claude", "chatgpt"])
def test_last_three_count_requests_not_their_steps(tmp_path, monkeypatch, only):
    b, _ = together.everything(tmp_path, monkeypatch, only=only)
    b.deeds.path = tmp_path / "history.json"
    before = copy.deepcopy(b.paper.kept)
    with b.deeds.request(new=True):
        b.paper.follow("Birds")
        b.paper.follow("Forests")
    say(b, "Follow trees in my paper")
    say(b, "Follow beaches in my paper")
    assert len(b.paper.kept["topics"]) == 4
    restart(b, 23)
    assert "Shall I undo" in say(b, "undo the last three")
    assert len(b.paper.kept["topics"]) == 4
    assert "Undone" in say(b, "yes")
    assert b.paper.kept == before
    restart(b)
    assert all(d.undone for d in b.deeds.items)


def test_an_expired_deed_is_still_explained(jarvis):
    say(jarvis, "Follow trees in my paper")
    restart(jarvis, 25)
    assert "day" in say(jarvis, "undo that")
    assert jarvis.paper.kept["topics"] and not jarvis.deeds.items[-1].how


@pytest.mark.parametrize("kind", ["files", "made", "renamed", "moved"])
def test_a_same_size_edit_with_original_date_is_never_overwritten(jarvis, tmp_path, kind):
    f = tmp_path / "Dawn.txt"
    f.write_bytes(b"one")
    s = f.stat()
    if kind in ("files", "made"):
        how = (files_how if kind == "files" else made_how)(jarvis, [f])
    else:
        how = {"do": kind, "moves": [[str(f), str(tmp_path / "Before.txt")]], "made": []}
    with jarvis.deeds.request(new=True):
        jarvis.deeds.did("changed a file", how)
    f.write_bytes(b"two")
    os.utime(f, ns=(s.st_atime_ns, s.st_mtime_ns))
    assert "Shall I check again" in say(jarvis, "undo that")
    assert "changed since" in say(jarvis, "yes")
    assert f.read_bytes() == b"two" and not (tmp_path / "Before.txt").exists()
    assert not jarvis.deeds.items[-1].undone


def test_undo_stops_at_conflict_and_preserves_the_older_action(jarvis):
    for what in ("tulips", "trees", "beaches"):
        say(jarvis, f"Follow {what} in my paper")
    ask = say(jarvis, "Undo the last 3")
    assert "Shall I undo" in ask
    jarvis.paper.follow("stars")
    before = copy.deepcopy(jarvis.paper.kept)
    assert "changed since" in say(jarvis, "yes")
    assert jarvis.paper.kept == before
    assert not any(d.undone for d in jarvis.deeds.items)


def test_output_group_before_and_after_redo_and_restart(jarvis, tmp_path):
    folder = tmp_path / "exports"
    folder.mkdir()
    old = folder / "original"
    old.write_bytes(b"unchanged")
    before = {p.name: p.read_bytes() for p in folder.iterdir()}
    paths = [folder / name for name in ("Dawn.md", "Dawn.jpg")]
    with jarvis.deeds.request(new=True):
        for n, f in enumerate(paths):
            f.write_bytes(bytes([n]))
        jarvis.deeds.finished("saved a note and its drawing", paths, jarvis.deeds.group)
    restart(jarvis, 23)
    assert "out of the way" in undo(jarvis)
    assert {p.name: p.read_bytes() for p in folder.iterdir()} == before
    say(jarvis, "put it back")
    assert [p.read_bytes() for p in paths] == [b"\x00", b"\x01"]
    undo(jarvis)
    assert {p.name: p.read_bytes() for p in folder.iterdir()} == before


def test_a_click_on_a_trip_is_not_part_of_the_last_spoken_request(jarvis):
    say(jarvis, "I'm going to Petra from Friday to Sunday")
    trip = jarvis.trips.trips[0]
    trip["items"] = [{"what": "Map", "done": False}]
    before = copy.deepcopy(jarvis.trips.trips)
    jarvis._ticked({"key": "trip-" + trip["id"], "text": "- [x] Map"})
    assert jarvis.trips.trips != before
    undo(jarvis)
    assert jarvis.trips.trips == before
    # The map was added later. Undoing the original trip must not remove it.
    undo(jarvis)
    assert jarvis.trips.trips == before


def test_settings_keep_unrelated_overrides_and_restore_the_default(jarvis, tmp_path):
    s = jarvis.settings
    s.cfg.folder = tmp_path
    old = s.value(s.find("personality.humour"))
    before = read_settings(tmp_path)
    assert s.change("personality.humour", 0.75)["ok"]
    assert s.value(s.find("personality.humour")) != old
    restart(jarvis, 22)
    undo(jarvis)
    assert s.value(s.find("personality.humour")) == old
    assert read_settings(tmp_path) == before


def test_a_dismissal_on_phone_or_desktop_is_reversible(jarvis):
    n = jarvis.needs
    key = "private question"
    n.items = lambda: [{"key": key}]
    before = dict(n._gone)
    assert n.skip(key) and key in n._gone
    assert key not in jarvis.deeds.path.read_text() + jarvis.deeds.about()
    undo(jarvis)
    assert n._gone == before


def test_phone_button_edits_and_permissions(jarvis):
    together.with_phone_buttons(jarvis)
    p, buttons = jarvis.phone, jarvis.phone.buttons
    buttons.deeds = jarvis.deeds
    mark = p.phones[0]["key"]

    def edit(how, **kw):
        assert buttons.edit(mark, dict(do=how, revision=buttons.revision, **kw))[0] == 200

    edit("add", text="Open maps", label="Road")
    first = copy.deepcopy(buttons.items)
    edit("add", text="Open notes", label="Book")
    pair = copy.deepcopy(buttons.items)
    token = pair[1]["id"]
    for action, args in [("rename", {"label": "Plan"}), ("move", {"to": 0})]:
        edit(action, id=token, **args)
        assert buttons.items != pair
        undo(jarvis)
        assert buttons.items == pair
    assert "Open notes" not in jarvis.deeds.path.read_text() + jarvis.deeds.about()
    restart(jarvis, 12)
    jarvis.away_speaker = SimpleNamespace(page_mark="unknown")
    assert "unlocked computer" in jarvis.deeds.undo([jarvis.deeds.items[1]], confirmed=True)
    assert buttons.items == pair
    jarvis.away_speaker = None
    undo(jarvis)
    assert buttons.items == first


def test_device_state_is_checked_before_undo(jarvis):
    levels = [30, False]
    pc = jarvis.actions.pc
    pc.volume_now = lambda: tuple(levels)
    pc.volume = lambda how, count=0: levels.__setitem__(0, count)
    do(jarvis, dict(tool="volume", target="set", count=68))
    assert levels == [68, False]
    undo(jarvis)
    assert levels == [30, False]
    do(jarvis, dict(tool="volume", target="set", count=68))
    levels[0] = 44
    assert "changed since" in say(jarvis, "undo that")
    assert levels == [44, False]


def test_worker_tracks_only_its_own_changes(jarvis):
    before = copy.deepcopy(jarvis.trackers.shareable())
    with jarvis.deeds.job("b0a1", "track"):
        jarvis.trackers.act("new", "Reading", "Dawn")
    assert jarvis.trackers.shareable() != before
    assert jarvis.deeds.reversible("b0a1")
    jarvis.deeds.ask_undo("b0a1")
    say(jarvis, "yes")
    assert jarvis.trackers.shareable() == before


def test_worker_finishing_during_undo_is_still_recorded(jarvis, monkeypatch):
    d = jarvis.deeds

    def finish(*_):
        worker = threading.Thread(target=lambda: d.did("finished a job", alone=True))
        worker.start()
        worker.join(timeout=3)
        assert not worker.is_alive()

    monkeypatch.setitem(HOW, "fake", finish)
    with d.request(new=True):
        d.did("changed a choice", {"do": "fake"})
    say(jarvis, "undo that")
    assert [(x.did, x.undone) for x in d.items] == [("changed a choice", True), ("finished a job", False)]


def test_print_before_yes_and_cancel_only_this_receipt(desk):
    before = dict(desk.queue.jobs)
    question = print_request(desk, "Print three copies of this")
    assert "can't undo printed pages" in question and not desk.queue.sent
    assert "accepted" in print_request(desk, "yes")
    assert desk.queue.jobs != before
    assert "cancelled" in undo(desk.brain)
    assert desk.queue.jobs == before


@pytest.mark.parametrize("kw", [dict(sending=True), dict(allow="screen"), dict(allow="install"), dict(allow="message")])
def test_warning_does_not_change_the_question_or_grant_permission(jarvis, kw):
    r, did = jarvis.actions, []
    words = "Submit the form. Shall I go ahead?"
    r._ask(words, lambda: did.append(True), **kw)
    answer = undo_warning.readback(words, r.pending)
    assert "can't" in answer and answer.endswith("Shall I go ahead?")
    assert r.pending.question == words and not did
    r.answer_pending("no")
    assert not did


def test_restoring_a_temporary_hold(jarvis):
    pc = jarvis.actions.pc
    holding = [False]
    pc._awake = SimpleNamespace(_until=None, holding=lambda: holding[0])

    def set_hold(state, *args):
        holding[0] = state == "on"
        return "Keep awake is " + state

    pc.keep_awake = set_hold
    before = holding.copy()
    do(jarvis, dict(tool="keep_awake", target="on"))
    assert holding != before
    undo(jarvis)
    assert holding == before


@pytest.mark.parametrize("name", ["MacQueue", "WindowsQueue"])
def test_native_one_copy_warns_before_submit(desk, name):
    from jarvis import print_queue

    # Override every queue operation with the same in-memory printer.
    fake = desk.queue
    desk.queue = type("LocalQueue", (type(fake), getattr(print_queue, name)), {})()
    assert "can't undo printed pages" in print_request(desk, "Print this")
    assert not desk.queue.sent
    print_request(desk, "no")
    assert not desk.queue.sent


def test_later_input_in_same_app_is_not_undone(jarvis, monkeypatch):
    pc = jarvis.actions.pc
    pc.front_title = lambda: "My draft"
    pc.calls.clear()
    monkeypatch.setattr("jarvis.headsup.input_seconds", lambda **kw: 0)
    do(jarvis, dict(tool="type_text", text="first line"))
    before = list(pc.calls)
    assert "Shall I undo" in say(jarvis, "undo that")
    assert "changed since" in say(jarvis, "yes")
    assert pc.calls == before


def test_new_screenshot_next_to_a_recent_picture(jarvis, tmp_path, monkeypatch):
    from jarvis.actions import noted

    folder = tmp_path / "screens"
    folder.mkdir()
    old = folder / "Another.png"
    old.write_bytes(b"other")
    snapshot = lambda: {p.name: p.read_bytes() for p in folder.iterdir()}
    monkeypatch.setattr("jarvis.deeds_kept.captures", lambda: set(folder.iterdir()))
    before = snapshot()
    with jarvis.deeds.request(new=True):
        action = SimpleNamespace(tool="screenshot")
        was = noted.before(jarvis.actions, action)
        (folder / "New.png").write_bytes(b"new")
        noted.write_down(jarvis.actions, action, "data", "Captured", was)
    assert snapshot() != before
    undo(jarvis)
    assert snapshot() == before


def test_delete_a_palace_needs_yes_and_restores_across_restart(jarvis):
    p = jarvis.palaces
    before = copy.deepcopy(p.palaces)
    key = next(iter(before))
    assert "?" in say(jarvis, "delete my memory palace on enzymes")
    assert p.palaces == before
    say(jarvis, "yes")
    assert key in p.gone and key not in p.palaces
    restart(jarvis, 8)
    # Simulate a fresh instance with no short-lived custom undo.
    p._deleted = ("", -9)
    undo(jarvis)
    assert p.palaces == before and key not in p.gone


def test_click_during_a_request_gets_just_one_receipt(jarvis):
    d = jarvis.deeds

    def click():
        with d.page("paper_topics"):
            jarvis.paper.follow("Leaves")

    with d.request(new=True):
        worker = threading.Thread(target=click)
        worker.start()
        worker.join(timeout=3)
        assert not worker.is_alive()
    assert len(d.items) == 1 and d.items[0].group != d.group
    undo(jarvis)
    assert not jarvis.paper.kept["topics"]


def test_late_export_counts_once_in_a_batch(jarvis, tmp_path):
    say(jarvis, "Follow trees in my paper")
    say(jarvis, "Follow flowers in my paper")
    path = tmp_path / "Dawn.txt"
    path.write_bytes(b"one")
    jarvis.deeds.finished("made a file", [path])
    assert "made a file" in say(jarvis, "undo the last three")
    assert path.is_file()
    say(jarvis, "yes")
    assert not path.exists() and not jarvis.paper.kept["topics"]


def test_new_input_before_yes_leaves_an_edited_reminder(jarvis):
    say(jarvis, "Remind me to call mum at six")
    jarvis.reminders.items[0].restored = True
    before = copy.deepcopy(jarvis.reminders.items)
    assert "changed since" in say(jarvis, "undo that")
    assert jarvis.reminders.items == before


def test_changed_parent_cannot_redirect_a_restore(jarvis, tmp_path):
    source, old, other = (tmp_path / n for n in ("new", "old", "other"))
    source.write_bytes(b"mine")
    old.mkdir()
    with jarvis.deeds.request(new=True):
        jarvis.deeds.did("moved a file", {"do": "moved", "moves": [[str(source), str(old / "before")]], "made": []})
    old.rename(other)
    old.symlink_to(other, target_is_directory=True)
    assert "changed since" in say(jarvis, "undo that")
    assert source.read_bytes() == b"mine" and not list(other.iterdir())


def test_remote_yes_never_unmutes_the_desktop_mic(jarvis):
    say(jarvis, "mute your mic")
    assert jarvis.own_sound.bus.muted["mic"]
    jarvis.away_speaker = SimpleNamespace(page_mark="unknown")
    assert "unlocked computer" in jarvis.deeds.undo([jarvis.deeds.items[-1]], confirmed=True)
    assert jarvis.own_sound.bus.muted["mic"]


def test_three_waiting_jobs_in_reverse_order_after_a_restart(desk, tmp_path):
    b = desk.brain
    b.deeds.path = tmp_path / "history.json"
    before = dict(desk.queue.jobs)
    for copies in ("three", "four", "five"):
        assert "can't undo printed pages" in print_request(desk, f"Print {copies} copies of this")
        assert "accepted" in print_request(desk, "yes")
    tickets = list(desk.queue.jobs)
    assert len(tickets) == 3
    assert "Home Ink" not in b.deeds.path.read_text()
    restart(b, 18)
    desk.last = None
    assert "Shall I undo" in say(b, "undo the last three")
    say(b, "yes")
    assert desk.queue.cancelled == tickets[::-1]
    assert desk.queue.jobs == before


def test_reused_print_number_is_never_cancelled(desk):
    from dataclasses import replace

    print_request(desk, "Print three copies of this")
    print_request(desk, "yes")
    ticket = desk.last
    desk.queue.jobs[replace(ticket, title="someone else's job")] = desk.queue.jobs.pop(ticket)
    before = dict(desk.queue.jobs)
    assert "can't undo printed pages" in undo(desk.brain)
    assert desk.queue.jobs == before and not desk.queue.cancelled


def test_clipboard_undo_never_needs_the_words_in_the_journal(jarvis):
    c = jarvis.copied
    c.copy("A quiet river in the valley.")
    before = c.desk.clip
    say(jarvis, "Copy the link I copied before lunch")
    assert c.desk.clip != before
    assert jarvis.deeds.items[-1].how["do"] == "clipboard"
    assert before[1] not in jarvis.deeds.path.read_text() + jarvis.deeds.about()
    undo(jarvis)
    assert c.desk.clip == before


@pytest.mark.parametrize("later", ["forgotten", "other copy", "private"])
def test_clipboard_never_retrieves_excluded_or_forgotten_text(jarvis, later):
    c = jarvis.copied
    if later == "private":
        c.copy("289371", program="keepass.exe")
    say(jarvis, "Copy the link I copied before lunch")
    if later == "forgotten":
        c.handle("forget what I copied")
    if later == "other copy":
        c.desk.put("text", "A more recent change")
    left = c.desk.clip
    assert "289371" not in jarvis.deeds.path.read_text()
    assert "clipboard" in say(jarvis, "undo that")
    assert c.desk.clip == left


def test_a_later_edit_in_the_same_window_is_not_the_paste(jarvis):
    say(jarvis, "Paste the link I copied before lunch")
    assert jarvis.copied.desk.pasted
    jarvis.copied.clock.idle = 0
    assert "changed since" in say(jarvis, "undo that")
    assert not jarvis.copied.desk.undone


def test_unsaved_office_changes_protect_the_whole_export(jarvis, tmp_path):
    pic, sheet = tmp_path / "River.png", tmp_path / "River.xlsx"
    pic.write_bytes(b"image")
    sheet.write_bytes(b"table")
    with jarvis.deeds.request(new=True):
        jarvis.deeds.finished("made a chart", [pic, sheet], jarvis.deeds.group)
    jarvis.file_jobs.unsaved = lambda name: name == str(sheet)
    assert "changed since" in say(jarvis, "undo that")
    assert pic.read_bytes() == b"image" and sheet.read_bytes() == b"table"
    assert jarvis.actions.awaiting()
    say(jarvis, "yes")
    assert pic.read_bytes() == b"image" and sheet.read_bytes() == b"table"


@pytest.mark.parametrize("source", ["phone", "whatsapp"])
def test_local_export_cannot_be_redone_from_elsewhere(jarvis, tmp_path, source):
    path = tmp_path / "نتيجة.txt"
    path.write_bytes(b"local")
    with jarvis.deeds.request(new=True):
        jarvis.deeds.finished("saved a local file", [path], jarvis.deeds.group, local=True)
    undo(jarvis)
    assert not path.exists()
    if source == "phone":
        jarvis.away_speaker = SimpleNamespace(computer=False)
    else:
        jarvis.actions.last_moment.source = source
    assert "unlocked computer" in jarvis.deeds.handle("redo that")
    assert not path.exists()
    jarvis.away_speaker = None
    jarvis.actions.last_moment.source = "typed"
    assert "again" in jarvis.deeds.handle("redo that")
    assert path.read_bytes() == b"local"


@pytest.mark.parametrize("kind", ["renamed", "moved"])
def test_partial_undo_does_not_adopt_an_unrelated_file_for_redo(jarvis, tmp_path, kind):
    one, two, old, other = [tmp_path / name for name in ("one", "two", "old", "other")]
    one.write_bytes(b"first")
    two.write_bytes(b"second")
    with jarvis.deeds.request(new=True):
        jarvis.deeds.did("changed two files", {"do": kind, "moves": [[str(one), str(old)], [str(two), str(other)]], "made": []})
    two.rename(tmp_path / "elsewhere")
    other.write_bytes(b"unrelated")
    undo(jarvis)
    assert old.read_bytes() == b"first" and other.exists()
    say(jarvis, "redo that")
    assert other.exists() and other.read_bytes() == b"unrelated" and not two.exists()
    assert one.read_bytes() == b"first"


def test_named_undo_never_drops_an_arabic_name(jarvis, tmp_path):
    first, second = (tmp_path / name for name in ("سليم.txt", "سليمان.txt"))
    for path in (first, second):
        path.write_bytes(b"kept")
        with jarvis.deeds.request(new=True):
            jarvis.deeds.finished(f"saved file {path.stem}", [path], jarvis.deeds.group)
    say(jarvis, "undo file سليم")
    assert second.exists() and not first.exists()


@pytest.mark.parametrize("words", ["yes لا تحذف", "send it", "close it", "shut it down"])
def test_an_answer_for_another_action_cannot_approve_batch_undo(jarvis, words):
    for topic in ("sun", "trees"):
        say(jarvis, f"Follow {topic} in my paper")
    before = copy.deepcopy(jarvis.paper.kept)
    assert "Shall I undo" in say(jarvis, "undo the last two")
    jarvis.actions.answer_pending(words)
    assert jarvis.paper.kept == before and not any(d.undone for d in jarvis.deeds.items)


@pytest.mark.parametrize("heading", ["What do I have twice?", "Tidying Downloads", "Compare two folders or check a USB stick"])
def test_file_undo_instructions_match_the_actual_window(heading):
    from pathlib import Path

    readme = (Path(__file__).resolve().parents[1] / "README.md").read_text(encoding="utf-8")
    section = readme.split("### " + heading + "\n", 1)[1].split("\n### ", 1)[0]
    assert "24 hours" in section


@pytest.mark.parametrize("when", ["after restart", "after redo", "before redo"])
def test_undo_only_removes_the_empty_folder_it_made(jarvis, tmp_path, when):
    folder = tmp_path / "Dawn"
    folder.mkdir()
    with jarvis.deeds.request(new=True):
        jarvis.deeds.did("made a folder called Dawn", {"do": "moved", "moves": [], "made": [str(folder)]})
    if when == "after restart":
        restart(jarvis)
    else:
        undo(jarvis)
        assert not folder.exists()
        if when == "after redo":
            say(jarvis, "redo that")
            assert folder.is_dir()
    if folder.exists():
        folder.rename(tmp_path / "Original")
    folder.mkdir()
    if when == "before redo":
        say(jarvis, "redo that")
    undo(jarvis)
    assert folder.is_dir()
