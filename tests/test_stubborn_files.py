"""Local faults only. No devices, Office, network or accounts."""
import errno
import os
import threading
from pathlib import Path
from types import SimpleNamespace

import pytest

from jarvis import file_io as io, file_moves, notes, pdf_work, vault_files
from jarvis.actions.front_text import file_text
from jarvis.actions.pc import ActionError
from jarvis.making import sources


def failure(code, win=0):
    e = OSError(code, "private words", "/private/file")
    if win:
        e.winerror = win
    return e


FAULTS = [
    (errno.EACCES, 32, "locked"), (errno.EBUSY, 0, "locked"), (errno.EACCES, 33, "locked"),
    (errno.EROFS, 0, "readonly"), (errno.EACCES, 5, "readonly"), (errno.EACCES, 19, "readonly"),
    (errno.EIO, 362, "cloud"), (errno.EACCES, 4350, "cloud"),
    (errno.ENOSPC, 0, "full"), (errno.EINVAL, 112, "full"), (errno.EINVAL, 39, "full"),
    (errno.ENODEV, 0, "drive"), (errno.EIO, 0, "drive"), (errno.ENOENT, 1167, "drive"),
    (errno.ENOENT, 206, "long"), (errno.ENAMETOOLONG, 0, "long"), (errno.ENOENT, 0, "gone"),
]


@pytest.mark.parametrize("code,win,kind", FAULTS)
def test_one_safe_sentence_for_the_same_fault_on_read_and_on_flush(tmp_path, monkeypatch, code, win, kind):
    src = tmp_path / "Orbit.txt"
    src.write_text("Private text")
    line = io.MESSAGES[kind]
    assert line.count(".") == 1 and "private" not in line.lower() and ", so " in line

    def broken(*a, **kw):
        raise failure(code, win)

    with monkeypatch.context() as m:
        real = Path.open
        m.setattr(Path, "open", lambda p, *a, **kw: broken() if p == src else real(p, *a, **kw))
        assert sources.one(src, None).why == kind
        with pytest.raises(ActionError) as err:
            file_text(str(src))
        assert str(err.value) == line
    monkeypatch.setattr(os, "fsync", broken)
    with pytest.raises(OSError) as err:
        io.write(src, "Another version", replace=True)
    assert io.message(err.value) == line
    assert src.read_text() == "Private text" and list(tmp_path.iterdir()) == [src]


@pytest.mark.parametrize("extension", [".xlsx", ".docx"])
def test_office_owner_file(tmp_path, extension):
    src = tmp_path / ("Orbit" + extension)
    src.write_bytes(b"original")
    lock = tmp_path / ("~$" + (src.name[2:] if extension == ".docx" else src.name))
    lock.touch()
    assert sources.one(src, None).why == "locked"
    with pytest.raises(io.Problem, match="locked"):
        io.write(src, b"edited", replace=True)
    assert src.read_bytes() == b"original" and len(list(tmp_path.iterdir())) == 2


def test_read_only_input_is_usable_but_even_a_writable_parent_cannot_replace_it(tmp_path):
    src = tmp_path / "Orbit.md"
    src.write_text("notes")
    src.chmod(0o444)
    try:
        assert sources.one(src, None).parts == [("", "notes")]
        with pytest.raises(io.Problem, match="read-only"):
            vault_files.write_note(src, "updated")
        assert src.read_text() == "notes" and list(tmp_path.iterdir()) == [src]
    finally:
        src.chmod(0o600)


@pytest.mark.parametrize("flags", [{"st_file_attributes": 0x400000}, {"st_flags": 0x40000000}])
def test_only_a_quick_download_can_reach_the_reader(tmp_path, monkeypatch, flags):
    src = tmp_path / "Orbit.txt"
    src.write_text("notes")
    local, release, finished = threading.Event(), threading.Event(), threading.Event()
    stat = Path.stat

    def info(p, **kw):
        if p == src and not local.is_set():
            return SimpleNamespace(st_mode=stat(p).st_mode, **flags)
        return stat(p, **kw)

    def slow(p, stop):
        release.wait(3)
        finished.set()

    monkeypatch.setattr(Path, "stat", info)
    monkeypatch.setattr(io, "_fetch", slow)
    try:
        with pytest.raises(io.Problem, match="OneDrive or iCloud"):
            io.ready(src, wait=.02)
        assert not finished.is_set()
    finally:
        release.set()
    assert finished.wait(1)
    monkeypatch.setattr(io, "_fetch", lambda p, stop: local.set())
    assert sources.one(src, None).parts == [("", "notes")] and local.is_set()


def test_real_long_path_and_a_file_that_disappears_during_a_save(tmp_path):
    folder = tmp_path.joinpath(*["orbital" * 9] * 5)
    folder.mkdir(parents=True)
    src = folder / "Orbit.md"
    assert len(str(src)) > 260
    io.write(src, "notes")
    with pytest.raises(io.Problem, match="any more"):
        with io.writing(src, replace=True) as stream:
            stream.write(b"new")
            src.unlink()
    assert not list(folder.iterdir())


def test_no_in_place_fallback_even_if_the_swap_is_refused(tmp_path, monkeypatch):
    src = tmp_path / "Orbit.md"
    src.write_text("original")

    def refused(part, target):
        assert part.parent == target.parent and part.read_text() == "new"
        raise failure(errno.EACCES, 32)
    monkeypatch.setattr(os, "replace", refused)
    with pytest.raises(OSError) as error:
        notes._write(src, "new")
    assert io.reason(error.value) == "locked"
    assert list(tmp_path.iterdir()) == [src] and src.read_text() == "original"


def test_a_late_competitor_wins_and_a_late_edit_stays(tmp_path):
    to = tmp_path / "Orbit.md"
    with pytest.raises(FileExistsError):
        with io.staged(to) as part:
            part.write_bytes(b"mine")
            assert not to.exists()
            to.write_bytes(b"theirs")
    with pytest.raises(io.Problem, match="changed"):
        with io.staged(to, replace=True) as part:
            part.write_bytes(b"new")
            to.write_bytes(b"edited by someone else")
    assert list(tmp_path.iterdir()) == [to] and to.read_bytes() == b"edited by someone else"


def test_full_after_half_a_copy_pdf_or_archive(tmp_path, monkeypatch):
    src = tmp_path / "Orbit.md"
    src.write_text("original")
    out = tmp_path / "Result.pdf"

    def full(stream):
        stream.write(b"first half")
        assert not out.exists()
        raise failure(errno.ENOSPC)

    def partial(source, target):
        with target.open("wb") as f:
            full(f)

    monkeypatch.setattr(io.shutil, "copyfile", partial)
    for operation in (lambda: pdf_work.save(out, full), lambda: io.copy(src, out)):
        with pytest.raises(OSError) as error:
            operation()
        assert io.reason(error.value) == "full"
        assert list(tmp_path.iterdir()) == [src]
    monkeypatch.setattr(file_moves.zipfile.ZipFile, "write", lambda z, *a: full(z.fp))
    with pytest.raises(OSError):
        file_moves.pack([src], out)
    assert list(tmp_path.iterdir()) == [src]


@pytest.mark.parametrize("only", ["claude", "chatgpt"])
def test_a_locked_selection_with_every_feature_listening(tmp_path, monkeypatch, only):
    import together

    brain, _ = together.everything(tmp_path, monkeypatch, only=only)
    src = tmp_path / "Orbit.docx"
    src.write_bytes(b"private words")
    (tmp_path / "~$Orbit.docx").touch()
    together.comparing(brain, tmp_path, src)
    brain.file_jobs.work = lambda *a, **kw: pytest.fail("never convert a locked file")
    text = "Convert this Word document to PDF"
    assert together.owner(brain, text) == "-> pc (a job on your files)"
    reply = brain.answer(text, brain.local_route(text))
    assert io.MESSAGES["locked"] in reply.text and "private" not in str(reply.details)


@pytest.mark.parametrize("kind,code,win", [
    ("locked", errno.EACCES, 32), ("readonly", errno.EROFS, 0), ("cloud", errno.EIO, 362),
    ("full", errno.ENOSPC, 0), ("drive", errno.ENODEV, 0), ("long", errno.ENAMETOOLONG, 0),
    ("gone", errno.ENOENT, 0),
])
@pytest.mark.parametrize("writer", [
    "notes", "vault", "settings", "pdf", "word", "office", "workbook", "copy", "archive",
    "file manager", "transcript", "photo", "recording",
])
def test_late_failure_at_each_kind_of_writer(tmp_path, monkeypatch, writer, kind, code, win):
    """Exercise real producers, with the fault after all bytes have been handed to the OS."""
    import io as streams
    import zipfile

    from jarvis import game_settings, media_transcript, recording_files, word_edit, wordfile
    from jarvis.lab_results import workbook

    original = tmp_path / "Orbit.ini"
    data = b"[Orbit]\nzoom=3\n"
    original.write_bytes(data)
    to = tmp_path / "Result"
    monkeypatch.setattr(workbook, "build", lambda *args: b"sheet")

    def office():
        with zipfile.ZipFile(streams.BytesIO(), "w") as package:
            wordfile.copy_with(package, to, {"word/document.xml": b"example"})

    def transcript():
        with media_transcript.output(tmp_path, "Orbit.txt") as (part, _):
            part.write_text("a recording")

    def photo():
        directory = os.open(tmp_path, os.O_RDONLY)
        try:
            io.write_in(directory, "Orbit.jpg", b"photo")
        finally:
            os.close(directory)

    def recording():
        with io.temporary(tmp_path / "Orbit.mp4") as part:
            part.write_bytes(b"movie")
            recording_files.new_file(tmp_path, source=part)

    writers = {
        "notes": lambda: notes._write(original, "updated"),
        "vault": lambda: vault_files.write_note(original, "updated"),
        "settings": lambda: game_settings.write(original, [("Orbit|zoom", "3", "4")]),
        "pdf": lambda: pdf_work.save(to, lambda out: out.write(b"pdf")),
        "word": lambda: word_edit.word_copy(tmp_path, "Orbit", "one page"),
        "office": office,
        "workbook": lambda: workbook.save(tmp_path, None, None, None),
        "copy": lambda: io.copy(original, to),
        "archive": lambda: file_moves.pack([original], to),
        "file manager": lambda: file_moves.copy(original, to),
        "transcript": transcript,
        "photo": photo,
        "recording": recording,
    }

    def fail(fd):
        assert os.fstat(fd).st_size and original.read_bytes() == data
        raise failure(code, win)

    monkeypatch.setattr(os, "fsync", fail)
    with pytest.raises(OSError) as error:
        writers[writer]()
    assert io.reason(error.value) == kind
    assert original.read_bytes() == data and list(tmp_path.iterdir()) == [original]


def test_icloud_hidden_marker_is_not_a_document_or_a_free_name(tmp_path, monkeypatch):
    import sys

    path = tmp_path / "Orbit.txt"
    marker = tmp_path / ".Orbit.txt.icloud"
    marker.write_bytes(b"metadata")
    monkeypatch.setattr(io, "sys", SimpleNamespace(platform="darwin"))
    with pytest.raises(io.Problem, match="iCloud"):
        io.write(path, "replacement", replace=True)
    with pytest.raises(io.Problem, match="iCloud"):
        io.ready(path, wait=0)

    class Provider:
        def startDownloadingUbiquitousItemAtURL_error_(self, url, _):
            assert url == str(path)
            path.write_text("downloaded")

    monkeypatch.setitem(sys.modules, "Foundation", SimpleNamespace(
        NSFileManager=SimpleNamespace(defaultManager=Provider), NSURL=SimpleNamespace(fileURLWithPath_=str)))
    assert io.ready(path).read_text() == "downloaded" and marker.read_bytes() == b"metadata"


def test_interrupted_form_worker_does_not_publish_its_first_page(tmp_path, monkeypatch):
    from jarvis.making import form

    def interrupted(job):
        part = Path(job["to"])
        assert part.parent == tmp_path and part != destination
        part.write_bytes(b"only page one")
        return {}

    monkeypatch.setattr(form, "_apart", interrupted)
    destination = tmp_path / "Orbit.pdf"
    assert not form.fill(tmp_path / "Source.pdf", {}, destination)
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("code,win,kind", FAULTS)
def test_readers_and_copy_sources_reject_a_failed_open_before_decoding(tmp_path, monkeypatch, code, win, kind):
    from jarvis import wordfile
    from jarvis.making import finish

    path = tmp_path / "Orbit.docx"
    path.write_bytes(b"private")
    real = Path.open

    def fail(p, *a, **kw):
        if p == path:
            raise failure(code, win)
        return real(p, *a, **kw)

    monkeypatch.setattr(Path, "open", fail)
    for read in (wordfile.WordFile, vault_files.read_note, finish.read_word,
                 lambda p: io.copy(p, tmp_path / "Orbit copy.docx"),
                 lambda p: file_moves.pack([p], tmp_path / "Archive.zip")):
        with pytest.raises(OSError) as error:
            read(path)
        assert io.message(error.value) == io.MESSAGES[kind]
    assert list(tmp_path.iterdir()) == [path]


def test_background_index_leaves_a_cloud_file_online_then_retries(tmp_path, monkeypatch):
    from jarvis.vault_index import Library

    root = tmp_path / "Vaults"
    folder = root / "Astronomy"
    (folder / ".obsidian").mkdir(parents=True)
    src = folder / "Topics" / "Orbit.md"
    src.parent.mkdir()
    src.write_text("An orbit is the path of one object around another.")
    index = Library(tmp_path / "index.db", [root])
    with monkeypatch.context() as m:
        m.setattr(io, "_cloud", lambda p, info: p == src)
        m.setattr(io, "_fetch", lambda *args: pytest.fail("background download"))
        result = index.update()
        assert result["failed"] == 1 and not result["read"]
    assert index.update()["read"] == 1


def test_phone_access_revoked_during_flush_leaves_no_file(tmp_path, monkeypatch):
    from io import BytesIO

    from jarvis import friend_beam, phone_share

    monkeypatch.setattr(phone_share, "folder", lambda: tmp_path)
    monkeypatch.setattr(friend_beam, "from_the_internet", lambda part: None)
    connected = True
    sync = io.sync

    def disconnect(part):
        nonlocal connected
        sync(part)
        connected = False

    monkeypatch.setattr(io, "sync", disconnect)
    with pytest.raises(PermissionError):
        phone_share._save(BytesIO(b"notes"), 5, "Orbit.txt", lambda: connected)
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("when", ["writing", "sync", "aborted"])
def test_a_replacement_at_the_staging_name_is_neither_published_nor_cleaned_up(tmp_path, monkeypatch, when):
    to = tmp_path / "Orbit.txt"
    to.write_text("original")
    sync = io.sync

    def swap(path):
        path.rename(tmp_path / "moved")
        path.write_text("something else")

    if when == "sync":
        monkeypatch.setattr(io, "sync", lambda path: (sync(path), swap(path)))
    with pytest.raises(OSError):
        with io.staged(to, replace=True) as part:
            part.write_text("mine")
            if when != "sync":
                swap(part)
            if when == "aborted":
                raise OSError("aborted")
    assert to.read_text() == "original" and part.read_text() == "something else"
