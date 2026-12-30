"""A made-up Downloads and a made-up bin. Nothing reaches the owner's files or the Shell."""
import os
import subprocess
import sys
import time

import pytest

from jarvis import downloads_fs as fs
from jarvis import downloads_plan as dp

DAY = 86400


@pytest.fixture
def folder(tmp_path):
    root = fs.downloads()
    assert root == tmp_path / "Downloads"
    root.mkdir()
    return root


def put(root, name, data=None, days=3):
    path = root / name
    path.write_bytes(name.encode() if data is None else data)
    at = time.time() - DAY * days
    os.utime(path, (at, at))
    return path


def test_exclusive_rename_on_this_system(folder):
    sub = folder / "Documents"
    sub.mkdir()
    src = put(folder, "درس.pdf")
    dest = put(sub, src.name, b"already here")
    args = fs.stamp(src), fs.directory(folder), fs.directory(sub)
    with pytest.raises(OSError):
        fs.rename(src, dest, *args)
    assert dest.read_bytes() == b"already here"
    new = sub / "درس (2).pdf"
    fs.rename(src, new, *args)
    assert new.read_bytes() == src.name.encode() and not src.exists()
    assert fs.stamp(new).same_file(args[0])


def test_only_reads_possible_doubles_and_only_lists_the_top_level(folder, monkeypatch):
    import builtins

    photos = folder / "photos"
    photos.mkdir()
    put(photos, "already.jpg")
    put(photos, "never compare.pdf", b"same")
    put(folder, "already.jpg", b"unique")
    for name in ["abc (1).pdf", "abc.pdf", "abc copy.pdf", "xyz.pdf"]:
        put(folder, name, b"same" if name != "xyz.pdf" else b"else")
    opened, real, scan = [], builtins.open, os.scandir

    def watch(path, *args, **kwargs):
        assert path.parent == folder
        opened.append(path.name)
        return real(path, *args, **kwargs)

    with monkeypatch.context() as guard:
        guard.setattr("builtins.open", watch)
        guard.setattr(os, "scandir", lambda p: scan(p) if p == folder else pytest.fail("went inside a folder"))
        p = dp.plan()
    assert sorted(opened) == ["abc (1).pdf", "abc copy.pdf", "abc.pdf", "xyz.pdf"]
    assert len(p.doubles) == 1 and p.doubles[0][0] == "abc.pdf" and set(p.extras()) == {"abc (1).pdf", "abc copy.pdf"}
    m = p.moves["already.jpg"]
    assert (m.folder, m.to) == ("photos", "already (2).jpg")
    assert not (folder / "Documents").exists() and not (folder / "Pictures").exists()


def test_hands_off(folder, monkeypatch):
    from types import SimpleNamespace

    put(folder, "yesterday.mp3", days=1.1)
    put(folder, "still editing.mp3", days=.99)
    for name in (".hidden.txt", "~$notes.docx", "thing.crdownload", "run.part", "a.TMP", "b.!ut", "c.!qB", "d.partial", "d.download",
                 "jump.lnk", "new.url", "site.webloc", "alias.alias", "placeholder.icloud", "busy.mp3"):
        put(folder, name)
    monkeypatch.setattr(fs, "available", lambda p: (_ for _ in ()).throw(PermissionError()) if p.name == "busy.mp3" else None)
    p = dp.plan()
    assert list(p.moves) == ["yesterday.mp3"]
    assert {n for _, n in p.left} == {p.name for p in folder.iterdir()} - {"yesterday.mp3"}
    for flag in (2, 4, 0x400, 0x1000, 0x40000, 0x400000):
        assert fs.protected("a.pdf", SimpleNamespace(st_file_attributes=flag, st_mode=0))
    assert fs.protected("a.pdf", SimpleNamespace(st_reparse_tag=0xA0000003, st_mode=0))
    assert fs.protected("a.pdf", SimpleNamespace(st_flags=0x40000000, st_mode=0))


def test_limits_and_large_old_files(folder, monkeypatch):
    monkeypatch.setattr(dp, "HASH_BYTES", 7)
    monkeypatch.setattr(dp, "BIG_FILE", 3)
    put(folder, "first.bin", b"bigg", 91)
    put(folder, "second.bin", b"bigg", 91)
    put(folder, "large.bin", b"large", 90.1)
    put(folder, "recent.mov", b"bigger", 89.9)
    put(folder, "small.zip", b"!", 91)
    p = dp.plan()
    assert not p.doubles and p.unchecked
    assert p.old == ["large.bin"]


@pytest.fixture
def brain(folder, tmp_path, monkeypatch):
    from together import everything

    b, _ = everything(tmp_path, monkeypatch)
    b.deeds.path = tmp_path / "deeds.json"
    return b


def say(brain, text):
    reply = brain.instant(text)
    assert reply is not None and reply.model == "instant", text
    return reply.text


def restart(brain):
    from jarvis.deeds import Deeds

    brain.deeds = brain.actions.deeds = Deeds(brain, brain.deeds.path, now=brain.deeds.now)


def pretend_bin(tmp_path, monkeypatch):
    from jarvis import downloads_bin

    trash = tmp_path / "Bin"
    trash.mkdir()

    def send(path, check):
        assert check()
        new = trash / ("recycled-" + path.name)
        assert not new.exists()
        path.rename(new)
        return new

    monkeypatch.setattr(downloads_bin, "recycle", send)
    return trash


def test_a_plan_and_a_clear_yes_for_that_plan_only(brain, folder):
    from jarvis.conversation import hidden
    from jarvis.downloads_log import journal

    put(folder, "something private.jpg", b"picture")
    put(folder, "one.pdf", b"text")
    put(folder, "two.zip", b"file")
    said = say(brain, "Clean up my Downloads.")
    assert "3 files" in said and "Move" in said and brain.actions.awaiting()
    card = brain.stage.card
    assert card["private"] and all(k in card["text"] for k in ("Documents", "Pictures", "Archives", "Doubles", "Large and old"))
    assert "something private" not in brain.stage.about()
    assert not journal(brain.deeds).exists()
    assert "2 files" in say(brain, "Leave the zip files")
    assert "1 file" in say(brain, "Yes, but only the pictures")
    assert "Left out as requested" in brain.stage.card["text"]
    for reply in ("yes but don't move it", "send it", "shut it down"):
        say(brain, reply)
        assert brain.actions.awaiting() and not (folder / "Pictures").exists()
    assert "moved 1 file" in say(brain, "yes please")
    assert not brain.actions.awaiting()
    assert (folder / "two.zip").is_file() and (folder / "one.pdf").is_file()
    assert (folder / "Pictures/something private.jpg").read_bytes() == b"picture"
    assert "something private" not in brain.deeds.path.read_text() + hidden(str(brain.actions.trace))
    assert "back" in say(brain, "undo that")
    assert (folder / "something private.jpg").is_file() and not (folder / "Pictures").exists()


def test_cancel_timeout_and_new_request_drop_the_plan(brain, folder):
    f = put(folder, "bill.pdf")
    for cancel in ("no", "cancel", "undo that", "what time is it?"):
        say(brain, "tidy my downloads")
        say(brain, cancel)
        assert not brain.actions.awaiting()
        brain.actions.answer_pending("yes")
        assert f.is_file()
    say(brain, "organize my downloads")
    brain.actions.pending.expires = time.time() - 1
    brain.actions.answer_pending("yes")
    assert f.is_file() and not brain.deeds.items


def test_not_the_doubles_leaves_extra_copies_in_place(brain, folder):
    put(folder, "map (2).jpg", b"map")
    put(folder, "map.jpg", b"map")
    say(brain, "clean up downloads")
    assert "1 file" in say(brain, "not the doubles")
    assert not (folder / "Pictures").exists()
    say(brain, "yes")
    assert (folder / "map (2).jpg").is_file() and (folder / "Pictures/map.jpg").is_file()
    assert not brain.actions.awaiting()


def test_three_separate_questions_and_undo_after_restart(brain, folder, tmp_path, monkeypatch):
    from jarvis.conversation import hidden

    trash = pretend_bin(tmp_path, monkeypatch)
    monkeypatch.setattr(dp, "BIG_FILE", 6)
    put(folder, "notes copy.pdf", b"private", days=100)
    put(folder, "notes.pdf", b"private", days=100)
    put(folder, "old.mp4", b"big film", days=91)
    put(folder, "smaller.mp4", b"abc", days=200)
    assert "extra copy" in say(brain, "clean up my downloads")
    said = say(brain, "yes")
    assert "notes.pdf" in said and "extra copy" in said and "notes.pdf" not in hidden(said)
    assert "notes.pdf" not in str(brain.actions.trace) and "notes.pdf" not in brain.actions.pending.question
    assert not list(trash.iterdir()) and (folder / "Documents/notes copy.pdf").exists()
    said = say(brain, "yes")
    assert "1 large old file" in said and (folder / "Videos/old.mp4").exists()
    assert (folder / "Documents/notes.pdf").exists() and not (folder / "Documents/notes copy.pdf").exists()
    say(brain, "yes")
    assert not (folder / "Videos/old.mp4").exists() and (folder / "Videos/smaller.mp4").exists()
    assert len(list(trash.iterdir())) == 2 and not brain.actions.awaiting()
    restart(brain)
    question = say(brain, "undo that")
    assert "tidy your Downloads" in question and "Shall I undo" in question
    assert "4 files" in say(brain, "yes")
    assert not list(trash.iterdir())
    assert sorted(p.name for p in folder.iterdir()) == ["notes copy.pdf", "notes.pdf", "old.mp4", "smaller.mp4"]


@pytest.mark.parametrize("reply", ["no", "undo that", "cancel"])
def test_declining_one_question_or_unwinding_midway(brain, folder, tmp_path, monkeypatch, reply):
    trash = pretend_bin(tmp_path, monkeypatch)
    monkeypatch.setattr(dp, "BIG_FILE", 6)
    put(folder, "a.pdf", b"x")
    put(folder, "a (1).pdf", b"x")
    put(folder, "file.zip", b"123456", days=100)
    say(brain, "clean up my downloads")
    say(brain, "yes")
    said = say(brain, reply)
    if reply == "no":
        assert "1 large old file" in said and brain.actions.awaiting()
        say(brain, "no")
    assert not brain.actions.awaiting() and not list(trash.iterdir())
    if reply != "undo that":
        assert (folder / "Archives/file.zip").exists()
        say(brain, "undo that")
    assert (folder / "file.zip").exists() and (folder / "a (1).pdf").exists()


def test_changed_keeper_stops_recycling_even_at_same_size_and_date(brain, folder, tmp_path, monkeypatch):
    trash = pretend_bin(tmp_path, monkeypatch)
    put(folder, "doc.pdf", b"123")
    put(folder, "doc (2).pdf", b"123")
    say(brain, "clean up my downloads")
    say(brain, "yes")
    edited = folder / "Documents/doc.pdf"
    mark = edited.stat()
    edited.write_bytes(b"456")
    os.utime(edited, ns=(mark.st_atime_ns, mark.st_mtime_ns))
    said = say(brain, "yes")
    assert "couldn't" in said and "doc (2).pdf" in said
    assert not list(trash.iterdir()) and (folder / "Documents/doc (2).pdf").exists()


def test_no_bin_means_no_delete(brain, folder, monkeypatch):
    def fail(*args):
        raise OSError("unavailable")

    monkeypatch.setattr("jarvis.downloads_bin.recycle", fail)
    put(folder, "doc.pdf", b"123")
    put(folder, "doc (2).pdf", b"123")
    say(brain, "clean up my downloads")
    say(brain, "yes")
    assert "couldn't" in say(brain, "yes")
    assert len(list((folder / "Documents").iterdir())) == 2
    say(brain, "undo that")
    assert (folder / "doc (2).pdf").read_bytes() == b"123"


def test_rechecks_each_file_and_never_adds_new_ones(brain, folder, monkeypatch):
    put(folder, "a.mp3")
    change = put(folder, "b.mp3")
    gone = put(folder, "c.mp3")
    put(folder, "d.mp3")
    say(brain, "clean up my downloads")
    new = put(folder, "e.mp3")
    original = fs.rename

    def intervene(src, *args, **kwargs):
        if src.name == "a.mp3":
            change.write_bytes(b"changed")
            gone.rename(folder / "gone")
        original(src, *args, **kwargs)

    monkeypatch.setattr(fs, "rename", intervene)
    said = say(brain, "yes")
    assert "b.mp3" in said and "c.mp3" in said
    assert change.read_bytes() == b"changed" and new.exists()
    assert sorted(p.name for p in (folder / "Music").iterdir()) == ["a.mp3", "d.mp3"]


def test_undo_leaves_edited_and_occupied_files_and_unrelated_folders(brain, folder):
    (folder / "Docs").mkdir()
    put(folder, "abc.pdf")
    put(folder, "music.mp3")
    put(folder, "mine.zip")
    put(folder, "my.jpg")
    say(brain, "clean up my downloads")
    say(brain, "yes")
    (folder / "Music/music.mp3").write_bytes(b"edited")
    put(folder, "mine.zip", b"taken")
    put(folder / "Pictures", "added.jpg")
    said = say(brain, "undo that")
    assert "music.mp3" in said and "mine.zip" in said
    assert (folder / "abc.pdf").exists() and (folder / "Docs").is_dir()
    assert (folder / "mine.zip").read_bytes() == b"taken" and (folder / "Archives/mine.zip").exists()
    assert (folder / "Music/music.mp3").read_bytes() == b"edited"
    assert (folder / "my.jpg").is_file() and (folder / "Pictures/added.jpg").is_file()


def test_power_cut_before_history_or_final_journal_update(brain, folder, monkeypatch):
    from datetime import timedelta

    from jarvis import downloads_moves
    from jarvis.downloads_log import Journal, journal

    class PowerCut(BaseException):
        pass

    put(folder, "book.pdf")
    put(folder, "still here.pdf")
    p, original = dp.plan(), fs.rename
    at = brain.deeds.now()
    log = Journal(journal(brain.deeds), "interrupted")

    def lose_power(*args, **kw):
        before = log.read()
        assert set(before["files"]) == {"book.pdf", "still here.pdf"} and before["made"] == ["Documents"]
        original(*args, **kw)
        raise PowerCut()

    with monkeypatch.context() as crash, pytest.raises(PowerCut):
        crash.setattr(fs, "rename", lose_power)
        downloads_moves.arrange(p, log, at.isoformat(), (at - timedelta(days=14)).isoformat())
    assert not brain.deeds.path.exists() and (folder / "Documents/book.pdf").exists()
    restart(brain)
    assert "Shall I undo" in say(brain, "undo that")
    say(brain, "yes")
    assert sorted(f.name for f in folder.iterdir()) == ["book.pdf", "still here.pdf"]


@pytest.mark.parametrize("problem", ["journal", "full", "denied"])
def test_no_unrecorded_moves_or_partial_copies(brain, folder, monkeypatch, problem):
    import errno
    import sqlite3

    def refuse(*a):
        if problem == "journal":
            raise sqlite3.OperationalError("disk full")
        if problem == "full":
            raise OSError(errno.ENOSPC, "no room")
        raise PermissionError()

    target = "jarvis.downloads_log.Journal.save" if problem == "journal" else "jarvis.downloads_fs.rename"
    monkeypatch.setattr(target, refuse)
    f = put(folder, "a.pdf", b"original")
    say(brain, "clean up my downloads")
    assert "couldn't" in say(brain, "yes")
    assert f.read_bytes() == b"original" and list(folder.iterdir()) == [f]


def test_long_names_collisions_and_reusing_a_folder(brain, folder):
    docs = folder / "dOcS"
    docs.mkdir()
    name = "x" * 250 + ".pdf"
    put(docs, name, b"old")
    put(folder, name, b"new")
    put(folder, "ملف.pdf")
    p = dp.plan()
    m = p.moves[name]
    assert m.folder == "dOcS" and m.to.endswith(" (2).pdf") and len(m.to) <= 255
    assert dp._target(folder, "Pictures", None, "A.JPG", {"a.jpg"}) == "A (2).JPG"
    say(brain, "clean up my downloads")
    say(brain, "yes")
    assert (docs / m.to).read_bytes() == b"new" and (docs / name).read_bytes() == b"old"
    assert (docs / "ملف.pdf").is_file()
    say(brain, "undo that")
    assert (folder / name).read_bytes() == b"new" and (folder / "ملف.pdf").exists()
    assert list(docs.iterdir()) == [docs / name]


def test_folder_or_name_claimed_while_asking(brain, folder):
    (folder / "Docs").mkdir()
    put(folder, "notes.pdf")
    put(folder, "movie.mp4")
    put(folder, "app.exe")
    say(brain, "clean up my downloads")
    (folder / "Videos").mkdir()
    (folder / "Docs").rename(folder / "Mine")
    (folder / "Docs").mkdir()
    put(folder / "Docs", "notes.pdf", b"someone else")
    say(brain, "yes")
    assert (folder / "Docs/notes.pdf").read_bytes() == b"someone else"
    assert (folder / "notes.pdf").exists() and (folder / "movie.mp4").exists()
    assert (folder / "Installers/app.exe").is_file()
    say(brain, "undo that")
    assert (folder / "Videos").is_dir()


def test_out_of_date_answer_does_not_replace_a_new_question(brain, folder, monkeypatch):
    import threading

    from jarvis import downloads

    f = put(folder, "voice.mp3")
    put(folder, "voice copy.mp3", f.read_bytes())
    started, release, finished = threading.Event(), threading.Event(), threading.Event()
    thread, calls, real = threading.get_ident(), [], dp.digest

    def slow(*args):
        assert threading.get_ident() != thread
        started.set()
        assert release.wait(5)
        return real(*args)

    def done(fn):
        calls.append(fn())
        finished.set()

    monkeypatch.setattr(dp, "digest", slow)
    monkeypatch.setattr(downloads, "QUICK", .01)
    brain.downloads.ready = done
    assert "checking" in say(brain, "clean up my downloads")
    assert started.wait(2) and not brain.actions.awaiting()
    say(brain, "close Spotify")
    question = brain.actions.pending
    release.set()
    assert finished.wait(5)
    assert calls == [""] and brain.actions.pending is question and f.exists()


def test_a_long_scan_speaks_once_more_and_only_then_arms_a_yes(brain, folder, monkeypatch):
    import threading

    from jarvis import downloads

    put(folder, "exercise.pdf")
    release, finished, real = threading.Event(), threading.Event(), dp.plan
    follow = []

    def done(fn):
        follow.append(fn())
        finished.set()

    monkeypatch.setattr(dp, "plan", lambda: release.wait(5) and real())
    monkeypatch.setattr(downloads, "QUICK", .01)
    brain.downloads.ready = done
    assert "checking" in say(brain, "tidy my downloads")
    assert not brain.actions.awaiting()
    release.set()
    assert finished.wait(5) and len(follow) == 1 and "Move" in follow[0]
    assert brain.actions.awaiting() and (folder / "exercise.pdf").exists()


def test_thousands_have_totals_and_samples(folder, monkeypatch):
    from jarvis.downloads_card import card
    from jarvis.hud.stage import MAX_CARD

    for i in range(2000):
        put(folder, f"{i:04d}.pdf", b"x")
    put(folder, "last.jpg", b"xx")
    put(folder, "latest.zip", days=0)
    monkeypatch.setattr(dp, "HASH_FILES", 100)
    p = dp.plan()
    text = card(p)["text"]
    assert len(p.moves) == 2001 and "2,001 files" in text and "2,000" in text
    assert "0000.pdf" in text and "1999.pdf" not in text and "last.jpg" in text and "latest.zip" in text
    assert "limit" in text and len(text) < MAX_CARD


def test_os_links_and_files_with_another_name(folder):
    a = put(folder, "a.pdf")
    os.link(a, folder / "another.pdf")
    assert not dp.plan().moves


def test_lock_checked_again_after_yes_on_windows(brain, folder):
    import sys

    if sys.platform != "win32":
        pytest.skip("Windows sharing modes")
    f = put(folder, "book.pdf")
    say(brain, "clean up my downloads")
    with f.open("rb"):
        assert not dp.plan().moves
        assert "book.pdf" in say(brain, "yes")
    assert f.exists() and not (folder / "Documents").exists()


def test_windows_will_veto_a_permanent_delete(folder):
    import sys

    if sys.platform != "win32":
        pytest.skip("Windows Shell interfaces")
    from types import SimpleNamespace
    from win32com.server.exception import COMException
    from win32com.shell import shellcon
    from jarvis.downloads_bin import _RecycleOnly

    f = put(folder, "name.pdf")
    shell_item = SimpleNamespace(GetDisplayName=lambda mode: str(f))
    sink = _RecycleOnly(f, lambda: True)
    with pytest.raises(COMException):
        sink.PreDeleteItem(0, shell_item)
    flag = shellcon.TSF_DELETE_RECYCLE_IF_POSSIBLE
    sink.PreDeleteItem(flag, shell_item)
    sink.check = lambda: False
    with pytest.raises(COMException):
        sink.PreDeleteItem(flag, shell_item)
    assert f.exists()


def test_mac_uses_finders_trash_api_with_no_fallback(folder, monkeypatch):
    import sys
    from types import SimpleNamespace

    from jarvis.mac.downloads import recycle

    f = put(folder, "name.pdf")
    url = SimpleNamespace(fileURLWithPath_=lambda p: p)
    target = folder.parent / "Bin" / f.name
    calls = []

    def send(p, result, error):
        calls.append(p)
        return True, SimpleNamespace(path=lambda: str(target)), None

    fake = SimpleNamespace(trashItemAtURL_resultingItemURL_error_=send)
    foundation = SimpleNamespace(NSFileManager=SimpleNamespace(defaultManager=lambda: fake), NSURL=url)
    monkeypatch.setitem(sys.modules, "Foundation", foundation)
    assert recycle(f) == target and calls == [str(f)]
    fake.trashItemAtURL_resultingItemURL_error_ = lambda *a: (False, None, "unavailable")
    with pytest.raises(OSError):
        recycle(f)
    assert f.exists()


@pytest.mark.skipif(sys.platform != "darwin", reason="asks macOS itself")
def test_mac_leaves_open_and_invisible_files_alone(folder):
    from jarvis.mac.downloads import available, finder_info

    f = put(folder, "name.pdf")
    assert finder_info(f) == b"" and available(f) is None
    with open(f, "rb"), pytest.raises(OSError):
        available(f)
    subprocess.run(["xattr", "-wx", "com.apple.FinderInfo", "00" * 8 + "40" + "00" * 23, str(f)], check=True)
    with pytest.raises(OSError):
        available(f)
    with pytest.raises(OSError):
        finder_info(folder / "gone.pdf")


def test_wrong_files_cannot_be_restored_from_a_damaged_journal(brain, folder, tmp_path):
    from jarvis.downloads_log import journal, Journal

    untouched = put(tmp_path, "unrelated.pdf")
    put(folder, "only.pdf")
    say(brain, "clean up my downloads")
    say(brain, "yes")
    log = Journal(journal(brain.deeds), brain.deeds.items[-1].how["ticket"])
    data = log.read()
    data["files"]["../unrelated.pdf"] = data["files"].pop("only.pdf")
    log.save(data)
    assert "couldn't" in say(brain, "undo that")
    assert untouched.read_bytes() == b"unrelated.pdf" and (folder / "Documents/only.pdf").exists()


def test_search_and_listing_are_never_cleanup_commands(brain):
    from jarvis.downloads import wanted

    for text in ("What's in my Downloads?", "Find my physics PDF in my downloads", "Open my Downloads",
                 "Delete everything in Downloads", "Tell Omar to tidy my Downloads"):
        assert not wanted(text)
    assert brain.instant("find the physics PDF in my downloads").details["local"] == "file"
    assert brain.instant("What's in my Downloads?").details["local"] == "file"
    assert not brain.actions.awaiting()


def test_editing_a_file_and_restoring_its_date_is_not_approval(brain, folder):
    original = put(folder, "a.txt", b"cat")
    other = put(folder, "b.pdf", b"book")
    say(brain, "clean up my downloads")
    st = original.stat()
    original.write_bytes(b"dog")
    os.utime(original, ns=(st.st_atime_ns, st.st_mtime_ns))
    said = say(brain, "yes")
    assert "a.txt" in said and original.read_bytes() == b"dog"
    out = folder / "Documents/b.pdf"
    st = out.stat()
    out.write_bytes(b"film")
    os.utime(out, ns=(st.st_atime_ns, st.st_mtime_ns))
    assert "b.pdf" in say(brain, "undo that")
    assert out.read_bytes() == b"film" and not other.exists()


def test_refused_move_can_be_retried_without_taking_a_new_file(brain, folder):
    original = put(folder, "song.wav")
    say(brain, "tidy my downloads")
    say(brain, "yes")
    conflict = put(folder, "song.wav", b"another")
    assert "song.wav" in say(brain, "undo that")
    conflict.rename(folder / "keep.wav")
    say(brain, "undo that")
    assert original.read_bytes() == b"song.wav" and (folder / "keep.wav").read_bytes() == b"another"
    assert not (folder / "Music").exists()


def test_no_deeper_scan_after_moving_or_undoing(brain, folder, monkeypatch):
    from jarvis.files import Index

    put(folder, "a.jpg")
    put(folder, "b.pptx")
    monkeypatch.setattr(Index, "refresh", lambda *a: pytest.fail("tidying does not walk the search index"))
    say(brain, "clean up my downloads")
    assert "1 file" in say(brain, "only the pictures")
    assert not (folder / "Pictures").exists()
    say(brain, "go ahead")
    assert (folder / "Pictures/a.jpg").exists() and (folder / "b.pptx").exists()
    say(brain, "undo that")
    assert (folder / "a.jpg").exists()


def test_large_unchecked_files_are_visible_but_protected(folder, monkeypatch):
    from jarvis.downloads_card import card

    monkeypatch.setattr(dp, "HASH_SECONDS", 0)
    monkeypatch.setattr(dp, "BIG_FILE", 3)
    monkeypatch.setattr(dp, "digest", lambda *a: pytest.fail("out of time"))
    put(folder, "old.iso", b"123", 100)
    put(folder, "old copy.iso", b"123", 100)
    p = dp.plan()
    assert not p.old and len(p.held) == 2 and not p.doubles
    assert "Large and old · 2" in card(p)["text"] and "incomplete checks" in card(p)["text"]


def test_recycled_file_still_findable_after_a_power_cut(brain, folder, tmp_path, monkeypatch):
    from jarvis import downloads_bin, downloads_moves
    from jarvis.downloads_log import Journal, journal

    class PowerCut(BaseException):
        pass

    trash = pretend_bin(tmp_path, monkeypatch)
    put(folder, "doc.pdf", b"same")
    put(folder, "doc (1).pdf", b"same")
    p = dp.plan()
    say(brain, "tidy my downloads")
    say(brain, "yes")
    log = Journal(journal(brain.deeds), brain.deeds.items[-1].how["ticket"])
    send = downloads_bin.recycle

    def crash(path, check):
        assert log.read()["files"]["doc (1).pdf"]["trash"] is None
        send(path, check)
        raise PowerCut()

    monkeypatch.setattr(downloads_bin, "recycle", crash)
    with pytest.raises(PowerCut):
        downloads_moves.recycle(p, log, ["doc (1).pdf"], doubles=True)
    brain.actions.moved_on()
    restart(brain)
    say(brain, "undo that")
    assert "2 files" in say(brain, "yes")
    assert not list(trash.iterdir()) and (folder / "doc (1).pdf").read_bytes() == b"same"


def test_changed_file_in_bin_is_left_and_named(brain, folder, tmp_path, monkeypatch):
    trash = pretend_bin(tmp_path, monkeypatch)
    put(folder, "map.pdf", b"same")
    put(folder, "map (1).pdf", b"same")
    say(brain, "tidy my downloads")
    say(brain, "yes")
    say(brain, "yes")
    changed = next(trash.iterdir())
    changed.write_bytes(b"different")
    said = say(brain, "undo that")
    assert "map (1).pdf" in said and changed.read_bytes() == b"different"
    assert (folder / "map.pdf").is_file() and not (folder / "map (1).pdf").exists()


def test_slow_move_and_undo_report_after_work_and_save_completion(brain, folder, monkeypatch):
    import queue
    import threading

    from jarvis import downloads, downloads_moves

    put(folder, "file.docx")
    say(brain, "tidy my downloads")
    monkeypatch.setattr(downloads, "QUICK", .01)
    queue_ = queue.Queue()
    brain.downloads.ready = queue_.put
    for name, word, expected in [("arrange", "yes", "moving"), ("undo", "undo that", "putting")]:
        run, release = getattr(downloads_moves, name), threading.Event()

        def wait_and_do(*args):
            assert release.wait(5)
            return run(*args)

        monkeypatch.setattr(downloads_moves, name, wait_and_do)
        assert expected in say(brain, word)
        assert not brain.actions.awaiting()
        release.set()
        assert "1 file" in queue_.get(timeout=5)()
    assert (folder / "file.docx").exists()
    restart(brain)
    assert brain.deeds.items[-1].undone


def test_shell_adapter_must_attach_the_veto_before_any_operation(folder, monkeypatch):
    import sys
    if sys.platform != "win32":
        pytest.skip("Windows Shell interfaces")
    from types import SimpleNamespace
    import pythoncom
    from win32com.shell import shell, shellcon
    from jarvis import downloads_bin

    path = put(folder, "doc.pdf")
    result = folder.parent / "Bin" / "recycled.pdf"
    item = SimpleNamespace(GetDisplayName=lambda mode: str(path))
    recycled = SimpleNamespace(GetDisplayName=lambda mode: str(result))
    calls = []

    class Operation:
        def SetOperationFlags(self, flags):
            assert flags & 0x80000 and flags & shellcon.FOFX_EARLYFAILURE
            assert flags & shellcon.FOF_NO_CONNECTED_ELEMENTS
            calls.append("recycle")

        def DeleteItem(self, target, sink):
            assert target is item and isinstance(sink, downloads_bin._RecycleOnly)
            self.sink = sink

        def PerformOperations(self):
            flag = shellcon.TSF_DELETE_RECYCLE_IF_POSSIBLE
            self.sink.PreDeleteItem(flag, item)
            calls.append("approved")
            self.sink.PostDeleteItem(flag, item, 0x270008, recycled)  # what Windows 10 really answers

        def GetAnyOperationsAborted(self):
            return False

    monkeypatch.setattr(pythoncom, "CoInitialize", lambda: None)
    monkeypatch.setattr(pythoncom, "CoUninitialize", lambda: None)
    monkeypatch.setattr(pythoncom, "CoCreateInstance", lambda *a: Operation())
    monkeypatch.setattr(shell, "SHCreateItemFromParsingName", lambda *a: item)
    monkeypatch.setattr(downloads_bin, "_veto", lambda sink: sink)
    assert downloads_bin._windows(path, lambda: True) == result
    assert calls == ["recycle", "approved"] and path.exists()


def test_ambiguous_replies_cannot_bin_anything(brain, folder, tmp_path, monkeypatch):
    trash = pretend_bin(tmp_path, monkeypatch)
    put(folder, "doc.pdf", b"same")
    put(folder, "doc (1).pdf", b"same")
    say(brain, "tidy my downloads")
    say(brain, "yes")
    for text in ("yes, but only the pictures", "yes, send it", "yes ما عدا هذه", "yes, except that one"):
        say(brain, text)
        assert not list(trash.iterdir()) and (folder / "Documents/doc (1).pdf").is_file()
    say(brain, "cancel")
    assert not brain.actions.awaiting()


def test_inaccessible_folder_gets_a_single_plain_reply(brain, folder, monkeypatch):
    def fail(*args):
        raise PermissionError("secret path")

    monkeypatch.setattr(dp.fs, "directory", fail)
    said = say(brain, "tidy my downloads")
    assert said == "I couldn't look through Downloads." and not brain.actions.awaiting()


def test_a_substituted_journal_entry_cannot_extend_the_bin_approval(brain, folder, tmp_path, monkeypatch):
    from jarvis.downloads_log import Journal, journal

    trash = pretend_bin(tmp_path, monkeypatch)
    monkeypatch.setattr(dp, "BIG_FILE", 5)
    put(folder, "approved.zip", b"original", days=110)
    put(folder, "other.zip", b"other")
    say(brain, "clean up my downloads")
    assert "large old file" in say(brain, "yes")
    log = Journal(journal(brain.deeds), brain.deeds.items[-1].how["ticket"])
    data = log.read()
    data["files"]["approved.zip"] = data["files"]["other.zip"]
    log.save(data)
    assert "couldn't" in say(brain, "yes")
    assert not list(trash.iterdir())
    assert (folder / "Archives/other.zip").read_bytes() == b"other"
    assert (folder / "Archives/approved.zip").read_bytes() == b"original"


def test_windows_callback_can_be_wrapped_without_starting_a_shell_operation(folder):
    import sys
    if sys.platform != "win32":
        pytest.skip("Windows Shell interfaces")
    import pythoncom
    from win32com.shell import shell
    from jarvis.downloads_bin import _RecycleOnly, _veto

    veto = _veto(_RecycleOnly(folder / "unused", lambda: False))
    assert veto.QueryInterface(shell.IID_IFileOperationProgressSink, pythoncom.IID_IUnknown) is not None


def test_whats_in_downloads_lists_instead_of_moving(brain, folder):
    from jarvis.files import Index

    put(folder, "travel.pdf")
    brain.files.index = Index([folder])
    assert "travel" in say(brain, "What's in my Downloads?")
    assert not brain.actions.awaiting() and (folder / "travel.pdf").is_file()


@pytest.mark.parametrize("expired", [False, True])
def test_forgetting_one_tidy_up_survives_restart(brain, folder, expired):
    from datetime import timedelta
    from jarvis import known
    from jarvis.downloads_log import journal, outstanding

    for name in ("Notes.pdf", "تقرير.pdf"):
        put(folder, name)
        say(brain, "tidy my downloads")
        say(brain, "yes")
    first, second = [d for d in brain.deeds.items if d.tag]
    if expired:
        now = brain.deeds.now() + timedelta(hours=25)
        brain.deeds.now = lambda: now
        restart(brain)
    known._drop_deeds(brain.deeds, {known._id(first.at, first.did)})
    restart(brain)
    assert [ticket for ticket, *_ in outstanding(journal(brain.deeds), "")] == [second.tag]
    assert [d.tag for d in brain.deeds.items if d.tag] == [second.tag]
