"""A conversation with the real file finder and journal, a fake clock, and no programs or models."""
import ctypes
import io
import os
import sqlite3
import stat
import threading
import zipfile
from contextlib import contextmanager
from datetime import datetime, timedelta
from itertools import chain
from pathlib import Path
from types import SimpleNamespace

import pytest
from test_actions import FakeOutlook, FakePC

from jarvis import conversation, version_fs as fs, version_restore as back
from jarvis.actions import ActionRunner
from jarvis.brain import Brain
from jarvis.config import load_config
from jarvis.deeds import Deeds
from jarvis.files import ANSWER_SECONDS, Files, Index
from jarvis.version_watch import REST
from jarvis.versions import Versions


@pytest.fixture
def b(tmp_path, monkeypatch):
    cfg = load_config()
    root = tmp_path / "made up"
    root.mkdir()
    cfg.codex["workspace"] = str(tmp_path / "workspace")
    cfg.raw["ia"] = {"enabled": True, "names": ["Indigo"]}
    cfg.raw["user_real_name"] = ""
    opened = []
    monkeypatch.setattr(fs, "launch", lambda opener, path: opened.append(str(path)))

    def never(*a, **kw):
        pytest.fail("no model call for a file version")

    files = Files(Index([root], fresh_seconds=0), opened.append, opened.append)
    brain = Brain(cfg, ask=never, files=files, actions=ActionRunner(FakePC(), FakeOutlook(), settle_seconds=0))
    brain.clock = datetime(2026, 12, 21, 15, 22)  # Monday
    brain.folder, brain.opened = root, opened
    brain.versions.now = brain.versions.store.now = brain.deeds.now = files.now = lambda: brain.clock
    brain.deeds.path = tmp_path / "deeds.json"
    brain.gaming = SimpleNamespace(playing=None, handle=lambda text: None) if not brain.gaming else brain.gaming
    yield brain
    brain.versions.close()


def say(b, words):
    reply = b.instant(words)
    assert reply, words
    return reply.text


def settle(b):
    watch = b.versions.watcher
    watch.poll()
    b.clock += timedelta(seconds=REST)
    return watch.poll()


def restart(b):
    b.versions.close()
    b.deeds = b.actions.deeds = Deeds(b, b.deeds.path, now=lambda: b.clock)
    b.versions = Versions(b, now=lambda: b.clock)


@pytest.fixture(params=["in place", "os.replace", "rename away", "delete then write",
                        pytest.param("ReplaceFileW", marks=pytest.mark.skipif(os.name != "nt", reason="Windows save API"))])
def editor_save(request):
    def save(path, data):
        temp = path.with_name("~WRD0001.tmp")
        if request.param == "in place":
            path.write_bytes(data)
        elif request.param == "delete then write":
            path.unlink()
            path.write_bytes(data)
        else:
            temp.write_bytes(data)
            if request.param == "os.replace":
                os.replace(temp, path)
            elif request.param == "rename away":
                old = path.rename(path.with_name("~WRL0002.tmp"))
                temp.rename(path)
                old.unlink()
            elif not ctypes.windll.kernel32.ReplaceFileW(str(path), str(temp), None, 0, None, None):
                raise ctypes.WinError()
    return save


def word(*paragraphs):
    data = io.BytesIO()
    with zipfile.ZipFile(data, "w") as doc:
        body = "".join(f"<w:p><w:r><w:t>{p}</w:t></w:r></w:p>" for p in paragraphs)
        doc.writestr("word/document.xml", f"<w:document><w:body>{body}</w:body></w:document>")
    return data.getvalue()


@pytest.mark.parametrize("scope", ["named", "folder", "IA", "revision"])
def test_several_editor_saves_keep_one_history_across_restart(b, editor_save, scope):
    path = b.folder / {"named": "Essay.docx", "folder": "Physics/Results.xlsx",
                       "IA": "Indigo - Physics IA.docx", "revision": "Slides.pptx"}[scope]
    path.parent.mkdir(exist_ok=True)
    path.write_bytes(b"first")
    if scope == "named":
        say(b, "keep versions of my essay")
    elif scope == "folder":
        say(b, "keep versions of everything in my Physics folder")
    elif scope == "IA":
        b.files.index.files()
    else:
        b.skills = SimpleNamespace(folder=b.folder, jobs=[{"state": "done", "folder": str(b.folder),
                                                          "said": ["revise my slides"], "files": [str(path)]}])
    assert not settle(b)
    original, = (i for i in b.versions.store.items() if not i.folder)
    data = [b"first", b"second", b"third", b"fourth"]
    for n, value in enumerate(data[1:], 1):
        editor_save(path, value)
        if n == 2:
            restart(b)
        assert not settle(b)
        store = b.versions.store
        item, = (i for i in store.items() if not i.folder)
        assert (item.id, item.reason, item.mode) == (original.id, original.reason, original.mode)
        assert item.identity == fs.identity(fs.mark(path)) and not store.earlier()
        assert [store.checked(c).read_bytes() for c in store.history(item.id)] == data[n::-1]


@pytest.mark.parametrize("interrupted", [False, True])
def test_diff_restore_and_restart_undo_after_unpolled_editor_saves(b, editor_save, monkeypatch, interrupted):
    p = b.folder / "Essay.docx"
    first = word("Evaluation", "First.")
    p.write_bytes(first)
    say(b, "keep versions of my essay")
    settle(b)
    item, = b.versions.store.items()
    b.clock += timedelta(days=1)
    editor_save(p, word("Evaluation", "First.", "Another paragraph."))
    reply = b.instant("what changed in my essay since yesterday?")
    assert "1 paragraph added under Evaluation" in reply.text
    assert "Another paragraph." in conversation.shown(reply.card["text"])
    latest = word("Evaluation", "First.", "Another paragraph.", "Final addition.")
    editor_save(p, latest)
    restart(b)
    assert "2 paragraphs removed under Evaluation" in say(b, "put yesterday's version of my essay back")
    assert p.read_bytes() == latest
    with monkeypatch.context() as patch:
        if interrupted:
            def fail(*args):
                raise sqlite3.OperationalError("interrupted after rename")
            patch.setattr(back, "_record", fail)
        assert "put it back" in say(b, "yes")
    assert p.read_bytes() == first
    if interrupted:
        b.deeds.path = b.folder / "absent.json"  # only the unfinished restore ticket survives
    restart(b)
    store = b.versions.store
    saved, = store.items()
    assert saved.id == item.id and saved.identity == fs.identity(fs.mark(p))
    assert [store.checked(c).read_bytes() for c in store.history(saved.id)] == [first, latest, first]
    assert "undo" in say(b, "undo that").lower()
    assert "back" in say(b, "yes") and p.read_bytes() == latest
    assert not back.outstanding(store, "") and store.get(item.id).identity == fs.identity(fs.mark(p))


def test_editor_save_cannot_change_a_pending_restore_or_an_undo(b, editor_save):
    p = example(b)
    store = b.versions.store
    item, = store.items()
    old, = store.history(item.id)
    editor_save(p, b"before the question")
    plan = back.plan(store, item, old)
    editor_save(p, b"after the question")
    with pytest.raises(fs.Unsafe, match="changed"):
        back.restore(store, plan)
    assert p.read_bytes() == b"after the question" and not back.outstanding(store, "")
    ticket = back.restore(store, back.plan(store, store.get(item.id), old))
    editor_save(p, b"after restore")
    settle(b)
    restart(b)
    with pytest.raises(fs.Unsafe, match="changed"):
        back.undo(b.versions.store, ticket)
    assert p.read_bytes() == b"after restore"


def example(b, filename="essay.md"):
    p = b.folder / filename
    p.write_text("# Evaluation\n\nThe original text.", encoding="utf-8")
    assert "keep versions" in say(b, "Keep versions of my essay")
    settle(b)
    b.clock += timedelta(days=1)
    p.write_text("# Evaluation\n\nThe original text.\n\nA private paragraph.\n\nAnd another one.", encoding="utf-8")
    return p


def test_bare_bring_it_back_needs_a_recent_preview_or_comparison(b):
    p = example(b)
    before = p.read_bytes()
    assert b.versions.handle("bring it back") is None
    say(b, "list versions of my essay")
    assert b.versions.handle("bring it back") is None and not b.actions.awaiting()
    assert "read-only" in say(b, "show me my essay from Monday")
    assert "put that version back" in say(b, "bring it back")
    say(b, "no")
    b.clock += timedelta(seconds=ANSWER_SECONDS)
    assert b.versions.handle("bring it back") is None
    assert "put that version back" in say(b, "bring back my essay")
    say(b, "no")
    assert "paragraphs added" in say(b, "what changed in my essay since yesterday?")
    assert "put that version back" in say(b, "bring it back")
    assert p.read_bytes() == before


@pytest.mark.parametrize("said", ["the one before that", "open the essay I was reading yesterday", "show me the report I had open on Tuesday", "open the notes I saw yesterday"])
def test_what_you_had_open_and_another_list_are_left_alone(b, said):
    assert b.versions.handle(said) is None


def test_a_date_alone_is_no_request_for_a_version_of_a_file_he_does_not_keep(b):
    (b.folder / "Essay.docx").write_bytes(b"new")
    asks = "show me my essay from yesterday", "open the document from yesterday", "what's changed in the world today?", "what has changed since yesterday?", "what changed in my timetable since Monday?"
    assert [b.versions.handle(a) for a in asks] == [None] * 5
    b.versions.switch(False)
    assert [b.versions.handle(a) for a in asks] == [None] * 5 and "switched off" in b.versions.handle("how did my essay look yesterday?")


def test_bring_it_back_is_about_something_else_once_two_things_were_asked(b):
    example(b)
    assert "paragraphs added" in say(b, "what changed in my essay since yesterday?")
    for _ in range(2):
        with b.deeds.request(new=True):
            pass
    with b.deeds.request(new=True):
        assert b.versions.handle("bring it back") is None


def test_private_card_read_only_preview_restore_and_restart(b):
    p = example(b)
    current = p.read_bytes()
    assert "read-only" in say(b, "show me my essay from Monday")
    preview = Path(b.opened[-1])
    assert "2026-12-21" in preview.name and not preview.stat().st_mode & stat.S_IWRITE
    assert b"The original text" in preview.read_bytes() and b"private" not in preview.read_bytes()
    assert preview != p and p.read_bytes() == current
    r = b.instant("what changed since yesterday?")
    assert "2 paragraphs added under Evaluation" in r.text
    assert "A private paragraph" in conversation.shown(r.card["text"])
    assert "private" not in conversation.hidden(r.card["text"]) and "private" not in str(list(b.history))
    question = say(b, "Bring it back")
    assert "21 Dec" in question and "bytes" in question and "removed" in question and b.actions.awaiting()
    assert p.read_bytes() == current
    assert "put it back" in say(b, "yes")
    assert p.read_bytes() == preview.read_bytes()
    assert "private" not in b.deeds.path.read_text(encoding="utf-8")
    b.deeds = b.actions.deeds = Deeds(b, b.deeds.path, now=lambda: b.clock)
    b.versions.close()
    assert not preview.exists()
    b.versions = Versions(b, now=lambda: b.clock)
    assert "undo" in say(b, "undo that").lower()
    assert "back" in say(b, "yes") and p.read_bytes() == current


def test_asks_before_deleting_and_stop_is_distinct_and_undoable(b):
    p = example(b)
    assert "essay.md" in say(b, "What are you keeping versions of?")
    assert "stopped" in say(b, "Stop keeping versions of my essay")
    assert "not keeping" in say(b, "What are you keeping versions of?")
    assert "read-only" in say(b, "Show me my essay from Monday")
    count = len(b.versions.store.history(b.versions.store.items()[0].id))
    settle(b)
    assert len(b.versions.store.history(b.versions.store.items()[0].id)) == count
    assert "delete" in say(b, "Delete the old versions of my essay").lower()
    say(b, "no")
    assert b.versions.rows()[0]["when"].startswith("1 saved")
    say(b, "delete the old versions of my essay")
    assert "Deleted" in say(b, "yes")
    assert p.exists() and not list(b.versions.store.objects.iterdir())
    assert "can't" in say(b, "undo that")


def test_undo_keep_and_stop(b):
    (b.folder / "Essay.txt").write_text("own")
    say(b, "keep versions of my essay")
    assert "setting back" in say(b, "undo that")
    assert "not keeping" in say(b, "what are you keeping versions of?")
    say(b, "keep versions of my essay")
    say(b, "stop keeping versions of my essay")
    assert "setting back" in say(b, "undo that")
    assert "Essay" in say(b, "what are you keeping versions of?")


def test_an_unkept_file_is_an_offer_not_a_watch(b):
    (b.folder / "Essay.docx").write_bytes(b"new")
    text = say(b, "How did my essay look yesterday?")
    assert "haven't kept" in text and "from now on?" in text
    assert not b.versions.store.items()
    say(b, "no")
    assert not b.versions.store.items()
    say(b, "how did my essay look on Monday?")
    say(b, "yes")
    assert len(b.versions.store.items()) == 1


def test_same_filename_means_ask_even_if_one_is_newer(b):
    for name in ("Autumn", "Spring"):
        where = b.folder / name
        where.mkdir()
        (where / "Essay.txt").write_text(name)
    question = say(b, "keep versions of my essay")
    assert "Which one" in question and "Autumn" in question and "Spring" in question and not b.versions.store.items()
    say(b, "the one in Spring")
    assert b.versions.store.items()[0].path.parent.name == "Spring"
    settle(b)
    assert "Which one" in say(b, "show me my essay from today")
    say(b, "Spring")
    assert Path(b.opened[-1]).read_text() == "Spring"


def test_watches_only_named_folder_and_ignores_locks_hidden_and_temp(b):
    folder = b.folder / "Physics"
    folder.mkdir()
    (folder / "sub").mkdir()
    names = ["sub/Report.docx", "data.xlsx", "Power.pptx", "work.pdf", "plain.txt", "نص.md"]
    for name in names + ["a.exe", "~$Report.docx", ".hidden.txt", "~foo.txt", "x.tmp.docx", "x.md.part"]:
        (folder / name).write_bytes(name.encode())
    (b.folder / "other.txt").touch()
    say(b, "Keep versions of everything in my Physics folder")
    settle(b)
    store = b.versions.store
    assert {i.path.relative_to(folder).as_posix() for i in store.items() if store.history(i.id)} == set(names)
    say(b, "stop keeping versions of my Physics folder")
    (folder / "data.xlsx").write_bytes(b"new")
    settle(b)
    assert len(list(store.objects.iterdir())) == len(names)


def test_at_rest_only_not_in_a_game_or_on_saver(b, monkeypatch):
    p = b.folder / "Essay.md"
    p.write_text("one")
    say(b, "keep versions of my essay")
    watch, store = b.versions.watcher, b.versions.store
    b.gaming.playing = "A game"
    settle(b)
    b.gaming.playing = None
    monkeypatch.setattr(fs, "saving_power", lambda: True)
    settle(b)
    monkeypatch.setattr(fs, "saving_power", lambda: False)
    watch.poll()
    b.clock += timedelta(seconds=REST)
    p.write_text("two")
    watch.poll()
    assert not list(store.objects.iterdir())
    b.clock += timedelta(seconds=REST)
    watch.poll()
    assert [x.read_text() for x in store.objects.iterdir()] == ["two"]
    monkeypatch.setattr(fs, "digest", lambda *a, **k: pytest.fail("no hashing unchanged files"))
    settle(b)


def test_confirmed_ia_and_own_revision_only(b):
    for name in ["Indigo - Physics IA.docx", "Example - Maths IA.pdf", "Chemistry IA.docx", "IA checklist.pdf", "private.md"]:
        (b.folder / name).write_bytes(name.encode())
    b.files.index.files()
    result = b.folder / "edited.txt"
    result.write_text("revised")
    skills = b.skills
    b.skills = SimpleNamespace(folder=b.folder, jobs=[{"state": "done", "folder": str(b.folder), "said": ["revise my essay"],
                                                        "files": [str(result), str(b.folder.parent / "unknown.txt")]}])
    settle(b)
    b.skills = skills
    assert {i.path.name for i in b.versions.store.items()} == {"Indigo - Physics IA.docx", "edited.txt"}
    b.clock += timedelta(days=1)
    assert "read-only" in say(b, "how did my IA look yesterday?")
    say(b, "stop keeping versions of my physics IA")
    assert "Indigo" not in say(b, "what are you keeping versions of?")


def test_no_restore_by_a_different_yes_or_an_unrelated_command(b):
    p = example(b)
    current = p.read_bytes()
    b.always_allow._since = b.always_allow.clock()
    assert "put that version back?" in say(b, "put yesterday's version of my essay back")
    assert b.actions.awaiting() and p.read_bytes() == current
    say(b, "send it")
    assert p.read_bytes() == current
    say(b, "no")
    assert p.read_bytes() == current
    b.always_allow.standing_in = "A model's guess"
    assert b.versions.handle("delete the old versions of my essay") is None


def test_lazy_worker_returns_the_voice_loop_and_queues_the_real_question(b, monkeypatch):
    example(b)
    started, gate, done = threading.Event(), threading.Event(), threading.Event()
    original = b.versions._request

    def slow(req):
        started.set()
        gate.wait(3)
        return original(req)

    queue = []
    b.versions.ready = lambda finish: (queue.append(finish), done.set())
    monkeypatch.setattr(b.versions, "_request", slow)
    assert "checking" in say(b, "put yesterday's version back") and started.is_set()
    assert not b.actions.awaiting()
    gate.set()
    assert done.wait(3) and not b.actions.awaiting()
    assert "put that version back" in queue.pop()()
    assert b.actions.awaiting()


@pytest.mark.parametrize("title", ["Pendulum", "التجربة"])
def test_a_known_title_works_in_a_dated_request_after_restart(b, title):
    p = b.folder / f"{title}.md"
    p.write_text("before")
    assert "keep versions" in say(b, f"keep versions of my {title}")
    settle(b)
    b.clock += timedelta(days=1)
    p.write_text("after")
    b.versions.close()
    b.versions = Versions(b, now=lambda: b.clock)
    assert "read-only" in say(b, f"show me my {title} from Monday")
    assert Path(b.opened[-1]).read_text() == "before"
    assert "put that version back" in say(b, f"bring back my {title}")
    assert p.read_text() == "after"
    say(b, "no")
    b.versions.forget([b.versions.store.items()[0].id])
    assert b.versions.handle(f"show me my {title} from Monday") is None
    assert b.versions.handle("show me my appointments from Monday") is None


def test_previous_steps_through_history_without_writing_the_source(b):
    p = example(b)
    settle(b)
    p.write_text("third")
    assert "read-only" in say(b, "the version before this one")
    assert "private" in Path(b.opened[-1]).read_text()
    assert "read-only" in say(b, "the version before this one")
    assert "private" not in Path(b.opened[-1]).read_text()
    assert "far back" in say(b, "the version before this one")
    assert p.read_text() == "third"


def test_moves_keep_history_and_the_old_place_is_never_overwritten(b):
    p = example(b)
    moved = b.folder / "Other" / "Analysis.md"
    moved.parent.mkdir()
    p.rename(moved)
    assert "read-only" in say(b, "Show me yesterday's version of Analysis")
    assert "original" in Path(b.opened[-1]).read_text()
    assert b.versions.store.items()[0].path == moved
    assert "put it back there" in say(b, "bring it back where it was").lower()
    p.write_text("unrelated")
    assert "won't replace" in say(b, "yes")
    assert p.read_text() == "unrelated" and "private" in moved.read_text()
    p.unlink()
    say(b, "bring it back where it was")
    assert "put it back" in say(b, "yes")
    assert "original" in p.read_text() and "private" in moved.read_text()
    say(b, "undo that")
    assert moved.exists() and not p.exists()


def test_different_contents_at_the_same_path_are_kept_before_restoring(b):
    p = example(b)
    p.unlink()
    p.write_text("Another file entirely")
    assert "put that version back" in say(b, "put yesterday's version of my essay back")
    assert b.actions.awaiting() and p.read_text() == "Another file entirely"
    say(b, "yes")
    assert "original" in p.read_text()
    say(b, "undo that")
    assert p.read_text() == "Another file entirely" and len(b.versions.store.items()) == 1


def test_cancel_a_stale_delete_plan_and_review_again(b):
    example(b)
    say(b, "delete the old versions of my essay")
    settle(b)
    assert "changed" in say(b, "yes")
    assert len(list(b.versions.store.objects.iterdir())) == 2


def test_deleted_file_returns_only_after_a_yes_and_undo_removes_only_the_copy(b):
    p = example(b)
    p.unlink()
    text = say(b, "bring back my essay")
    assert "no file" in text and "Put it back" in text and not p.exists()
    say(b, "yes")
    assert "original" in p.read_text()
    say(b, "undo that")
    assert not p.exists() and len(b.versions.store.items()) == 1


def test_recovery_even_if_the_deeds_file_never_made_it_to_disk(b):
    p = example(b)
    text = p.read_bytes()
    say(b, "put yesterday's version back")
    say(b, "yes")
    assert p.read_bytes() != text
    b.deeds.path.unlink()
    b.deeds = b.actions.deeds = Deeds(b, b.deeds.path, now=lambda: b.clock)
    b.versions = Versions(b, now=lambda: b.clock)
    assert "undo" in say(b, "undo that").lower()
    say(b, "yes")
    assert p.read_bytes() == text


def test_cloud_placeholders_are_never_opened_even_when_they_were_watched(b, monkeypatch):
    p = b.folder / "Essay.docx"
    p.write_bytes(b"offline")
    say(b, "keep versions of my essay")
    real = Path.lstat
    from jarvis.storage import CLOUD_ONLY

    def placeholder(path):
        st = real(path)
        if path != p:
            return st
        return SimpleNamespace(st_file_attributes=CLOUD_ONLY, st_mode=st.st_mode, st_flags=0)

    monkeypatch.setattr(Path, "lstat", placeholder)
    monkeypatch.setattr(fs, "digest", lambda *a, **k: pytest.fail("a cloud placeholder must not be read"))
    settle(b)
    assert not list(b.versions.store.objects.iterdir())
    assert "cloud" in say(b, "keep versions of my essay").lower()


def test_named_folder_follows_each_physical_file_not_the_reused_name(b):
    folder = b.folder / "Physics"
    folder.mkdir()
    p = folder / "Notes.txt"
    p.write_text("one")
    say(b, "keep versions of everything in my Physics folder")
    settle(b)
    p.rename(folder / "Moved.txt")
    p.write_text("two")
    b.files.index.files()
    settle(b)
    store = b.versions.store
    items = [i for i in store.items() if not i.folder]
    assert {i.path.name: store.checked(store.history(i.id)[0]).read_text() for i in items} == {"Notes.txt": "two", "Moved.txt": "one"}
    assert all(len(store.history(i.id)) == 1 for i in items)


@pytest.mark.parametrize("where", ["same folder", "listing", "vanishing neighbour"])
def test_a_renamed_named_document_keeps_its_history_and_the_new_one_is_separate(b, where, monkeypatch):
    p = example(b)
    store = b.versions.store
    original, = store.items()
    earlier, = store.history(original.id)
    directory = b.folder / "Archive" if where == "listing" else b.folder
    directory.mkdir(exist_ok=True)
    moved = p.rename(directory / "Renamed.md")
    p.write_text("new document")
    if where == "listing":
        b.files.index.files(fresh=True)
    elif where == "vanishing neighbour":
        from jarvis import version_watch

        def gone():
            raise FileNotFoundError()

        @contextmanager
        def scan(parent):
            with os.scandir(parent) as entries:
                yield chain([SimpleNamespace(path=str(parent / "vanished.docx"), inode=gone)], entries)

        monkeypatch.setattr(version_watch, "os", SimpleNamespace(name=os.name, scandir=scan))
    settle(b)
    named = {i.path: i.id for i in store.items()}
    assert len(named) == 2 and named[moved] == original.id and named[p] != original.id
    assert store.earlier() == [(original.id, p)]
    assert store.history(original.id)[-1] == earlier
    assert store.checked(store.history(original.id)[0]).read_bytes() == moved.read_bytes()
    new, = store.history(named[p])
    assert store.checked(new).read_text() == "new document"
    with pytest.raises(fs.Unsafe, match="another file"):
        back.plan(store, store.get(original.id), earlier, p)


@pytest.mark.parametrize("leftover", ["~WRL0002.tmp", "~$temp.docx", ".sb-123.docx", "Backup of Essay.docx", "Essay.bak.docx"])
def test_a_word_leftover_is_neither_a_move_nor_another_watched_document(b, leftover):
    folder = b.folder / "Physics"
    folder.mkdir()
    p = folder / "Essay.docx"
    p.write_bytes(b"first")
    say(b, "keep versions of everything in my Physics folder")
    settle(b)
    store = b.versions.store
    original, = (i for i in store.items() if not i.folder)
    p.rename(folder / leftover)
    p.write_bytes(b"second")
    b.files.index.files(fresh=True)
    settle(b)
    item, = (i for i in store.items() if not i.folder)
    assert item.path == p and item.id == original.id and not store.earlier()
    assert [store.checked(c).read_bytes() for c in store.history(item.id)] == [b"second", b"first"]


def test_an_empty_name_mid_poll_is_reserved_until_the_editor_finishes(b, monkeypatch):
    from jarvis import version_watch

    folder = b.folder / "Physics"
    folder.mkdir()
    p = folder / "Essay.docx"
    p.write_bytes(b"earlier")
    say(b, "keep versions of everything in my Physics folder")
    settle(b)
    store = b.versions.store
    original, = (i for i in store.items() if not i.folder)
    p.rename(folder / "~WRL0002.tmp")
    new = folder / "~WRD0001.tmp"
    new.write_bytes(b"new")
    inside = version_watch._inside

    def finish_save(folder, check):
        new.rename(p)  # absent for the identity check, present on the ensuing folder walk
        yield from inside(folder, check)

    with monkeypatch.context() as patch:
        patch.setattr(version_watch, "_inside", finish_save)
        assert b.versions.watcher.poll() == "" and p.exists()
    assert not settle(b)
    item, = (i for i in store.items() if not i.folder)
    assert item.id == original.id and len(store.history(item.id)) == 2 and not store.earlier()


@pytest.mark.parametrize("ask", ["put yesterday's version of my essay back", "what changed in my essay since yesterday?"])
def test_a_request_between_word_renames_compares_the_completed_save(b, monkeypatch, ask):
    p = example(b)
    p.rename(b.folder / "~WRL0002.tmp")
    new = b.folder / "~WRD0001.tmp"
    new.write_text("# Evaluation\n\nThe original text.\n\nOne more paragraph.", encoding="utf-8")
    monkeypatch.setattr(fs, "time", SimpleNamespace(sleep=lambda delay: new.rename(p)))
    answer = say(b, ask)
    assert "1 paragraph" in answer and "no file" not in answer
    assert "One more paragraph." in p.read_text(encoding="utf-8")
    assert len(b.versions.store.items()) == 1 and not b.versions.store.earlier()


@pytest.mark.parametrize("temporary", ["~WRL0002.tmp", ".sb-123"])
def test_slow_swap_never_prompts_for_a_deleted_file(b, temporary, monkeypatch):
    p = example(b)
    old = p.rename(b.folder / temporary)
    monkeypatch.setattr(fs, "time", SimpleNamespace(sleep=lambda delay: None))
    assert b.versions.watcher.poll() == ""
    assert "still being saved" in say(b, "put yesterday's version of my essay back")
    assert not b.actions.awaiting() and not p.exists() and old.exists()
    p.write_text("saved")
    assert "put that version back" in say(b, "put yesterday's version of my essay back")
    assert p.read_text() == "saved" and not b.versions.store.earlier()


def test_identical_bytes_from_a_later_save_do_not_make_undo_safe(b):
    p = example(b)
    store = b.versions.store
    item, = store.items()
    old, = store.history(item.id)
    ticket = back.restore(store, back.plan(store, item, old))
    placed = p.stat()
    new = p.with_name("~WRD0001.tmp")
    new.write_bytes(p.read_bytes())
    os.utime(new, ns=(placed.st_atime_ns, placed.st_mtime_ns))
    os.replace(new, p)
    assert p.stat().st_ino != placed.st_ino
    settle(b)
    restart(b)
    with pytest.raises(fs.Unsafe, match="changed"):
        back.undo(b.versions.store, ticket)
    assert p.read_bytes() == store.checked(old).read_bytes()


def test_no_watches_on_behalf_of_another_device_or_scheduled_text(b):
    p = b.folder / "Essay.md"
    p.write_text("article")
    b.versions.card = {"title": "Previous answer", "text": "private words"}
    b.away_speaker = object()
    assert "on this computer" in b.versions.handle("keep versions of my essay")
    assert b.versions.card is None
    b.away_speaker, b.on_schedule = None, True
    assert "on this computer" in b.versions.handle("keep versions of my essay")
    assert not b.versions.store.items()


def test_interrupt_capture_when_a_game_starts(b, monkeypatch):
    p = b.folder / "Essay.txt"
    p.write_bytes(b"large" * fs.CHUNK)
    say(b, "keep versions of my essay")
    real = fs.digest

    def start_game(*a, **kw):
        b.gaming.playing = "A game"
        return real(*a, **kw)

    monkeypatch.setattr(fs, "digest", start_game)
    settle(b)
    assert not list(b.versions.store.objects.iterdir())
    assert not b.versions.watcher.waiting


def test_version_data_can_be_deleted_from_known_without_deleting_the_doc(b):
    p = example(b)
    rows = b.known.rows("versions")["rows"]
    assert "essay" in rows[0]["text"] and "bytes" in rows[0]["when"]
    assert b.known.delete("versions")["ok"]
    assert p.exists() and not b.versions.store.root.exists()
    settle(b)
    assert not b.versions.store.root.exists()


def test_a_slow_question_cannot_be_asked_over_a_newer_one(b, monkeypatch):
    p = example(b)
    gate, done = threading.Event(), threading.Event()
    queued = []
    original = b.versions._request

    def slow(req):
        gate.wait(3)
        return original(req)

    b.versions.ready = lambda f: (queued.append(f), done.set())
    monkeypatch.setattr(b.versions, "_request", slow)
    before = p.read_bytes()
    assert "checking" in say(b, "put yesterday's version back")
    b.deeds.group = "another request"
    gate.set()
    assert done.wait(3) and queued[0]() == "" and not b.actions.awaiting()
    assert before == p.read_bytes()


def test_once_only_warning_for_a_full_disk_then_a_safe_retry(b, monkeypatch):
    p = b.folder / "Essay.txt"
    p.write_bytes(b"on my disk")
    say(b, "keep versions of my essay")
    watch = b.versions.watcher
    with monkeypatch.context() as patch:
        patch.setattr(fs, "checked_copy", lambda *a: (_ for _ in ()).throw(OSError(28, "full")))
        assert "disk is full" in settle(b)
        assert watch.poll() == ""
        assert p.read_bytes() == b"on my disk" and not list(b.versions.store.objects.iterdir())
    settle(b)
    assert len(list(b.versions.store.objects.iterdir())) == 1


def test_permission_error_on_one_document_does_not_block_the_others(b, monkeypatch):
    folder = b.folder / "Physics"
    folder.mkdir()
    a, z = folder / "A.txt", folder / "Z.txt"
    a.write_bytes(b"locked")
    z.write_bytes(b"available")
    say(b, "keep versions of everything in my Physics folder")
    store, watch = b.versions.store, b.versions.watcher
    copy = fs.checked_copy

    def one_denied(path, *args):
        if path == a:
            raise PermissionError("private path")
        return copy(path, *args)

    with monkeypatch.context() as patch:
        patch.setattr(fs, "checked_copy", one_denied)
        warning = settle(b)
        assert "permissions" in warning and "private path" not in warning
        assert watch.poll() == ""
        assert {i.path for i in store.items() if store.history(i.id)} == {z}
    watch.poll()
    assert {i.path for i in store.items() if store.history(i.id)} == {a, z}
    assert a.read_bytes() == b"locked"


def test_failure_stays_plain_after_a_damaged_index_and_missing_copy(b):
    p = example(b)
    before = p.read_bytes()
    next(b.versions.store.objects.iterdir()).unlink()
    assert "damaged" in say(b, "put yesterday's version back")
    b.versions.store.index.write_bytes(b"corrupt")
    assert "index" in say(b, "show me my essay from Monday")
    assert not b.opened and not b.actions.awaiting() and p.read_bytes() == before


def test_the_version_before_this_one_skips_the_current_bytes(b):
    p = example(b)
    settle(b)
    current = p.read_bytes()
    assert "read-only" in say(b, "the version before this one")
    assert "private" not in Path(b.opened[-1]).read_text()
    say(b, "bring it back")
    p.write_text("yet another change")
    assert "changed" in say(b, "yes")
    assert p.read_text() == "yet another change" and current != p.read_bytes()


def test_stopped_ia_stays_stopped_across_restarts(b):
    p = b.folder / "Indigo Physics IA.docx"
    p.write_bytes(b"old")
    b.files.index.files()
    settle(b)
    say(b, "stop keeping versions of my Physics IA")
    b.versions = Versions(b, now=lambda: b.clock)
    p.write_bytes(b"new")
    settle(b)
    assert [f.read_bytes() for f in b.versions.store.objects.iterdir()] == [b"old"]


def test_no_new_disk_walk_to_find_known_drafts_at_rest(b, monkeypatch):
    p = b.folder / "Indigo Physics IA.docx"
    p.write_bytes(b"draft")
    b.files.index.files()
    monkeypatch.setattr(b.files.index, "files", lambda *a, **k: pytest.fail("no whole-PC search during a poll"))
    settle(b)
    assert [i.path for i in b.versions.store.items()] == [p]


def test_lock_files_prevent_restore_and_byte_changes_in_an_office_file_are_explained(b):
    p = b.folder / "essay.xlsx"
    p.write_bytes(b"first")
    say(b, "keep versions of my essay")
    settle(b)
    b.clock += timedelta(days=1)
    p.write_bytes(b"second")
    lock = p.with_name("~$essay.xlsx")
    lock.touch()
    assert "Close" in say(b, "put yesterday's version of my essay back")
    lock.unlink()
    q = say(b, "put yesterday's version of my essay back")
    assert "5 bytes" in q and "6 bytes" in q and "files differ" in q
    lock.touch()
    assert "Close" in say(b, "yes") and p.read_bytes() == b"second"


def test_rename_in_the_same_directory_before_the_next_file_search(b, monkeypatch):
    p = example(b)
    moved = p.rename(b.folder / "New title.md")
    monkeypatch.setattr(b.files.index, "files", lambda *a, **k: pytest.fail("the watcher shouldn't start a new search"))
    settle(b)
    store = b.versions.store
    item, = store.items()
    assert item.path == moved
    assert len(store.history(item.id)) == 2 and store.earlier() == [(item.id, p)]


def test_same_leaf_folder_still_gives_distinguishable_choices(b):
    for parent in ("Spring", "Winter"):
        p = b.folder / parent / "Drafts" / "Essay.txt"
        p.parent.mkdir(parents=True)
        p.write_text(parent)
    choices = say(b, "keep versions of my essay")
    assert "Spring" in choices and "Winter" in choices
    say(b, "the one in Winter")
    assert b.versions.store.items()[0].path.parent.parent.name == "Winter"


def test_a_new_occupant_in_a_watched_folder_is_the_next_version(b):
    folder = b.folder / "Physics"
    folder.mkdir()
    p = folder / "Experiment.txt"
    p.write_bytes(b"original")
    say(b, "keep versions of everything in my Physics folder")
    settle(b)
    p.unlink()
    p.write_bytes(b"different")
    settle(b)
    store = b.versions.store
    item, = (i for i in store.items() if not i.folder)
    assert [store.checked(c).read_bytes() for c in store.history(item.id)] == [b"different", b"original"]
    assert "read-only" in say(b, "show me today's version of Experiment")
    assert Path(b.opened[-1]).read_bytes() == b"different"


def test_ignored_names_or_finished_non_edit_jobs_never_start_a_watch(b):
    a = b.folder / "A.pdf"
    a.write_bytes(b"job output")
    workers = b.skills
    b.skills = SimpleNamespace(folder=b.folder, jobs=[
        {"state": "done", "folder": str(b.folder), "request": "revise my essay", "said": [], "files": [str(a)]},
        {"state": "done", "folder": str(b.folder), "said": ["revise the article", "read my notes"], "files": [str(a)]},
        {"state": "running", "folder": str(b.folder), "said": ["revise the article"], "files": [str(a)]},
    ])
    settle(b)
    b.skills = workers
    assert not b.versions.store.items() and not b.versions.store.root.exists()


def test_stop_in_a_subfolder_overrides_a_parent_watch(b):
    lab = b.folder / "Physics" / "Lab"
    lab.mkdir(parents=True)
    p = lab / "Notes.md"
    p.write_bytes(b"one")
    say(b, "keep versions of everything in my Physics folder")
    say(b, "keep versions of everything in my Lab folder")
    settle(b)
    say(b, "stop keeping versions of my Lab folder")
    p.write_bytes(b"two")
    (lab / "more.md").write_bytes(b"three")
    (lab.parent / "Still watched.md").write_bytes(b"four")
    settle(b)
    assert {f.read_bytes() for f in b.versions.store.objects.iterdir()} == {b"one", b"four"}


def test_an_ia_later_disowned_is_not_saved_again(b):
    from jarvis import ia

    p = b.folder / "Indigo Physics IA.docx"
    p.write_bytes(b"before")
    draft, = b.files.index.files()
    settle(b)
    b.ias.kept["not"][ia.subject_of(draft)] = [ia.family(draft)]
    p.write_bytes(b"after")
    settle(b)
    assert [f.read_bytes() for f in b.versions.store.objects.iterdir()] == [b"before"]
    assert "not keeping" in say(b, "What are you keeping versions of?")


def test_a_preview_the_user_changed_is_never_deleted(b):
    example(b)
    say(b, "show me my essay from Monday")
    preview = Path(b.opened[-1])
    preview.chmod(stat.S_IREAD | stat.S_IWRITE)
    preview.write_bytes(b"my own changes")
    b.versions.close()
    assert preview.read_bytes() == b"my own changes"


def test_an_offer_to_start_does_not_follow_a_replacement(b):
    p = b.folder / "essay.md"
    p.write_text("first")
    assert "from now on?" in say(b, "how did my essay look yesterday")
    p.rename(b.folder / "someone else.md")
    p.write_text("second")
    assert "same file" in say(b, "yes")
    assert not b.versions.store.items()


def test_privacy_switch_stops_polling_immediately_and_does_not_erase_anything(b, tmp_path):
    p = example(b)
    b.cfg.folder = tmp_path
    assert b.settings.change("versions.enabled", False)["ok"]
    assert not b.versions.enabled
    settle(b)
    assert len(list(b.versions.store.objects.iterdir())) == 1
    assert "switched off" in say(b, "show me yesterday's version of my essay")
    assert b.settings.change("versions.enabled", True)["ok"]
    assert b.settings.change("versions.limit_mb", 512)["ok"]
    assert b.versions.store.limit == 512 * 1024**2
    settle(b)
    assert len(list(b.versions.store.objects.iterdir())) == 2
    assert "private" in p.read_text()


def test_what_i_changed_since_monday_is_still_one_document(b):
    example(b)
    assert "paragraphs added" in say(b, "what changed in my essay since Monday?")
    reply = b.instant("what did I change since Monday?")
    assert reply.details["local"] == "versions" and "paragraphs added" in reply.text
