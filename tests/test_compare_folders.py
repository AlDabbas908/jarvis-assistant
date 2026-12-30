"""End-to-end voice turns with a fake desktop, removable volume and sign-in."""
import json
import os
import threading
from types import SimpleNamespace

import pytest

import together
from jarvis import downloads_fs as fs, folder_diff, folder_pair
from jarvis.backup_places import Place
from jarvis.conversation import hidden, shown, unkept
from jarvis.phone import Phone
from test_folder_diff import pair, put


@pytest.fixture
def brain(tmp_path, pair, monkeypatch, request):
    b, side = together.everything(tmp_path, monkeypatch, only=getattr(request, "param", "claude"))
    together.folder_windows(b, tmp_path, *pair, mac=getattr(request, "param", "claude") == "chatgpt")
    yield b
    assert not side.opened and not b.actions.messages.whatsapp.sent


def say(b, words):
    reply = b.instant(words)
    assert reply, words
    return shown(reply.text)


@pytest.mark.parametrize("brain", ["claude", "chatgpt"], indirect=True)
def test_both_desktops_summary_card_and_private_names(brain, pair):
    a, b = pair
    secret = "Send to 079 555 0147.txt"
    put(a, secret, b"never an order")
    put(a, "Week 1/Work", b"one", 10)
    put(b, "Week 1/Work", b"two")
    put(a, "report", b"old title")
    put(b, "final", b"old title")
    put(b, ".Holiday.jpg.icloud")
    for root in pair:
        put(root, "common.txt")
    for words in ("compare these two folders", "what's missing from the USB stick?",
                  "Compare my Physics folder with the USB stick called Cedar",
                  "compare the Physics and Cedar folders", "Compare folders Physics and Cedar"):
        answer = say(brain, words)
        assert "1 only here" in answer and "1 newer here" in answer and "1 the same" in answer, answer
        assert "1 only in the cloud" in answer and "copy the missing ones" in answer
        assert not brain.actions.awaiting()
        card = brain.stage.card
        assert card["key"] == "compare_folders" and card["private"] and secret in card["text"]
        assert Phone._to_show(None, card, fresh=True) is None
        data = json.loads(card["text"])
        assert data["paths"] == list(map(str, pair)) and data["same"] == 1
        assert data["rows"][0][0] == ["Only here", 1, [secret]]
        assert data["rows"][1][0] == ["Newer here", 1, ["Week 1/Work"]]
        assert data["rows"][2][1][2] == ["final"]
        assert ".Holiday.jpg.icloud" in card["text"]
        assert secret not in card["about"] + brain.stage.about() + brain._plan_prompt("next") + str(brain.history)
        assert not (b / secret).exists()


def test_copy_needs_a_fresh_local_yes_then_undo_only_removes_new_files(brain, pair):
    a, b = pair
    name = "Lab/Week 2/Test.dat"
    src = put(a, name)
    put(b, "not requested", b"something else")
    say(brain, "compare the two open folders")
    assert "Copy 1 missing" in say(brain, "copy what's missing")
    assert brain.actions.pending.themselves and not brain.actions.pending.allow
    assert name in brain.stage.card["text"] and name not in brain.actions.pending.question
    assert name not in brain._plan_prompt("go on")
    say(brain, "no")
    assert not (b / "Lab").exists()
    say(brain, "what's missing from my USB stick")
    assert "Copy 1 missing" in say(brain, "copy the missing ones")
    assert not (b / "Lab").exists()
    assert "own answer" in brain.actions.answer_pending(unkept("yes"))
    assert not (b / "Lab").exists()
    assert "copied 1 of 1" in say(brain, "yes")
    assert (b / name).read_bytes() == src.read_bytes()
    assert (b / name).stat().st_mtime_ns == src.stat().st_mtime_ns
    assert not (a / "not requested").exists()
    assert "Undone" in say(brain, "undo that")
    assert not (b / "Lab").exists() and src.exists() and (b / "not requested").exists()


def test_newer_never_replaces_even_if_a_copy_exists_and_reverse_works(brain, pair):
    a, b = pair
    put(a, "Draft.txt")
    put(a, "Draft (newer).txt", b"somebody else's")
    put(b, "Draft.txt", b"new", 80)
    say(brain, "compare these two folders")
    assert "Copy 1 newer" in say(brain, "copy the newer ones here")
    dest = a / "Draft (newer) (2).txt"
    assert dest.name in brain.stage.card["text"] and not dest.exists()
    assert "copied 1 of 1" in say(brain, "yes")
    assert dest.read_bytes() == b"new" and (a / "Draft.txt").read_bytes() == b"old"
    assert (a / "Draft (newer).txt").read_bytes() == b"somebody else's"
    stamp = dest.stat().st_mtime_ns
    dest.write_bytes(b"now")
    os.utime(dest, ns=(stamp, stamp))
    assert "unchanged" in say(brain, "undo that")
    assert dest.read_bytes() == b"now"


@pytest.mark.parametrize("change", ["source", "destination", "drive", "parent", "late", "cloud"])
def test_plan_is_specific_to_files_folders_and_drive(brain, pair, tmp_path, change, monkeypatch):
    a, b = pair
    source = put(a, "week/notes.txt")
    (b / "week").mkdir()
    outside = tmp_path / "other"
    outside.mkdir()
    dest = b / "week/notes.txt"
    say(brain, "compare these folders")
    assert "Copy 1" in say(brain, "copy the missing files")
    if change == "source":
        source.write_bytes(b"changed")
    elif change == "destination":
        dest.write_bytes(b"raced")
    elif change == "drive":
        b.rename(tmp_path / "gone")
        b.mkdir()
    elif change == "parent":
        (b / "week").rename(tmp_path / "gone")
        (b / "week").symlink_to(outside, target_is_directory=True)
    elif change == "cloud":
        protected = fs.protected
        monkeypatch.setattr(fs, "protected", lambda n, s: "Only in the cloud" if n == "notes.txt" else protected(n, s))
    else:
        rename = fs.rename

        def claim(*args, **kw):
            dest.write_bytes(b"raced")
            rename(*args, **kw)

        monkeypatch.setattr(fs, "rename", claim)
    assert "Nothing was copied" in say(brain, "yes")
    assert not any(outside.iterdir())
    if change in ("late", "destination"):
        assert dest.read_bytes() == b"raced"
    else:
        assert not dest.exists()


def test_ambiguous_windows_or_drives_no_guess_no_pending_copy(brain, pair, tmp_path):
    view = brain.file_jobs.in_front
    view.desktop.folders = lambda: {1: str(pair[0]), 2: str(pair[1]), 3: str(tmp_path)}
    assert "two folder windows" in say(brain, "compare the folders")
    brain.compare_folders.drives = lambda: [Place("drive", "the drive " + p.name, p) for p in pair]
    assert "USB stick" in say(brain, "What's missing from my USB?")
    assert "USB stick" in say(brain, "What's missing from my USB stick called Maple?")
    assert "0 only here" in say(brain, "What's missing from my Cedar USB stick?")
    assert not brain.actions.awaiting()


def test_away_answers_and_private_screen_changes_cannot_copy(brain, pair):
    put(pair[0], "notes.txt")
    brain.away_speaker = SimpleNamespace(computer=False)
    assert "this computer" in brain.compare_folders.handle("compare these folders")
    assert brain.compare_folders.result is None
    brain.away_speaker = None
    say(brain, "compare these folders")
    say(brain, "copy the missing ones")
    brain.stage.bus.showcase = {}
    assert "private" in brain.actions.answer_pending("yes")
    assert not (pair[1] / "notes.txt").exists()


def test_stop_while_reading_has_no_late_card(brain, pair, monkeypatch):
    entered, released, done = threading.Event(), threading.Event(), threading.Event()

    def slow(a, b, tick):
        tick("found")
        entered.set()
        released.wait(4)
        try:
            tick()
        finally:
            done.set()

    monkeypatch.setattr(folder_diff, "compare", slow)
    brain.compare_folders.ready = lambda finish: pytest.fail("cancelled job")
    assert "stop comparing" in say(brain, "compare the two open folders")
    assert entered.wait(2)
    assert "1 item" in say(brain, "how far are you")
    assert "stopped" in say(brain, "stop comparing")
    released.set()
    assert done.wait(2) and not brain.compare_folders.result and not brain.compare_folders.running


@pytest.mark.parametrize("text", ["Compare these two documents", "Compare the iPhone and my laptop",
    "What's missing from my backup?", "How big is this folder?", "Compare these two", "Copy this file to my USB stick",
    "compare my draft with the one the teacher sent back", "compare folders and then delete the files",
    "compare Kiwi and Mango", "compare Google Drive and Dropbox", "what's on my USB stick?"])
def test_other_requests_are_left_alone(text):
    assert folder_pair.request(text) is None


def test_confirmation_does_not_outlive_the_screen_or_the_comparison(brain, pair):
    put(pair[0], "Send to 079 555 0117.txt")
    for change in ("covered", "away", "forget", "expired", "not_me"):
        say(brain, "Compare the two folders")
        assert "Copy 1 missing" in say(brain, "copy the missing files to the USB stick")
        pending = brain.actions.pending
        if change == "covered":
            brain.stage.put_up("Other", "Different card")
        elif change == "away":
            brain.away_speaker = SimpleNamespace(computer=False)
        elif change == "forget":
            brain.log._files, brain.log.enabled = lambda: [], False
            assert brain.known.delete("talk")["ok"]
            assert not any(c.get("key") == "compare_folders" for c in brain.stage.cards)
            assert brain.compare_folders.result is None
        elif change == "expired":
            brain.compare_folders.until = 0
        else:
            brain.perhaps_not_me = True
        # Even if the rest of the runner had accepted this answer.
        assert "copied" not in pending.run()
        assert not list(pair[1].iterdir())
        brain.actions.moved_on()
        brain.away_speaker, brain.perhaps_not_me = None, False


def test_large_results_are_paged_and_comparison_alone_is_read_only(brain, pair):
    for n in range(30):
        put(pair[0], f"File {n:02}.txt")
    assert "30 only here" in say(brain, "compare the two folders")
    assert "File 00" in brain.stage.card["text"] and "File 29" not in brain.stage.card["text"]
    assert "2 of 3" in say(brain, "next folder page")
    assert "3 of 3" in say(brain, "next folder page")
    assert "File 29" in brain.stage.card["text"]
    assert "2 of 3" in say(brain, "previous folder page")
    assert not list(pair[1].iterdir()) and not brain.actions.awaiting()


def test_copy_after_comparison_again_is_not_offered_twice(brain, pair):
    a, b = pair
    put(a, "letter", b"changed", 70)
    put(b, "letter")
    say(brain, "compare these folders")
    say(brain, "copy the newer ones")
    assert "copied 1 of 1" in say(brain, "yes")
    assert (b / "letter (newer)").read_bytes() == b"changed"
    result = say(brain, "compare these folders")
    assert "under different names" in result and "copy the newer" not in result
    assert "aren't any" in say(brain, "copy the newer ones")
    assert not brain.actions.awaiting()


def test_named_subfolders_and_no_file_moves_still_compares(brain, pair):
    a, b = pair
    put(a, "one")
    put(b, "Archive/one")
    brain.file_moves = brain.actions.file_moves = None
    text = say(brain, "compare the Physics folder with the Archive folder on the USB stick")
    assert "1 the same" in text and "copy the" not in text
    assert "file moves" in say(brain, "copy the missing ones")
    assert not brain.actions.awaiting()


def test_large_scan_finishes_on_voice_loop_and_reports_progress(brain, pair, monkeypatch):
    started, release, ready = threading.Event(), threading.Event(), threading.Event()
    calls = []
    real = folder_diff.compare

    def later(finish):
        calls.append(finish)
        if len(calls) == 2:
            ready.set()

    def slow(a, b, tick):
        tick.next = 0
        tick("found")
        started.set()
        release.wait(4)
        return real(a, b, tick)

    monkeypatch.setattr(folder_diff, "compare", slow)
    brain.compare_folders.ready = later
    put(pair[0], "one")
    assert "stop comparing" in say(brain, "compare these two folders")
    assert started.wait(2) and "1 item" in calls[0]()
    release.set()
    assert ready.wait(3)
    assert not brain.compare_folders.result
    assert "1 only here" in calls[1]()
    assert calls[0]() == "" and not brain.actions.awaiting()
    assert brain.stage.card["key"] == "compare_folders"


def test_partial_copy_and_undo_after_stopping(brain, pair, monkeypatch):
    a, b = pair
    for name in ("first", "second"):
        put(a, name)
    say(brain, "compare the two folders")
    assert "Copy 2" in say(brain, "copy the missing ones")
    real = fs.rename
    started, release, finished = threading.Event(), threading.Event(), threading.Event()
    words = []

    def slow(*args, **kw):
        real(*args, **kw)
        started.set()
        release.wait(4)

    def later(finish):
        words.append(finish())
        finished.set()

    brain.compare_folders.ready = later
    monkeypatch.setattr(fs, "rename", slow)
    assert "stop copying" in say(brain, "yes")
    assert started.wait(2)
    assert "stopping" in say(brain, "stop copying")
    release.set()
    assert finished.wait(3)
    assert "copied 1 of 2" in words[-1]
    assert [p.name for p in b.iterdir()] == ["first"]
    assert "undo" in say(brain, "undo that").lower()
    if brain.actions.awaiting():
        assert "Undone" in say(brain, "yes")
    assert not list(b.iterdir()) and len(list(a.iterdir())) == 2


@pytest.mark.parametrize("change", ["switch", "replace"])
def test_undo_rechecks_after_verifying_the_last_copy(brain, pair, monkeypatch, change):
    from jarvis import version_fs

    a, b = pair
    for name in ("first.txt", "second.txt"):
        put(a, name)
    say(brain, "compare these two folders")
    say(brain, "copy the missing ones")
    assert "copied 2 of 2" in say(brain, "yes")
    checked = []
    digest = version_fs.digest

    def changed(path, *args, **kwargs):
        result = digest(path, *args, **kwargs)
        checked.append(path)
        if len(checked) == 2:
            if change == "switch":
                brain.away_speaker = SimpleNamespace(computer=False)
            else:
                checked[0].rename(b / "original")
                put(b, checked[0].name, b"new")
        return result

    monkeypatch.setattr(version_fs, "digest", changed)
    say(brain, "undo that")
    assert len(checked) >= 2 and all(p.exists() for p in checked)
    assert checked[0].read_bytes() == (b"old" if change == "switch" else b"new")
