"""Older copies of made-up files only. Nothing opens on the computer running these tests."""
import os
import sqlite3
from datetime import datetime, timedelta

import pytest

from jarvis import version_fs as fs
from jarvis import version_restore as back
from jarvis.version_store import Limit, Store


@pytest.fixture
def store(tmp_path):
    return Store(tmp_path / "workspace" / "versions", now=lambda: datetime(2026, 12, 22, 18))


def save(store, path, data):
    path.write_bytes(data)
    item = store.track(path, mode=1)
    return store.capture(item, fs.mark(path))


def test_the_last_step_is_a_single_replace_or_an_exclusive_rename(tmp_path):
    target, source = tmp_path / "تجربة.txt", tmp_path / "saved"
    target.write_bytes(b"now")
    source.write_bytes(b"then")
    key = fs.folder_key(tmp_path)
    with fs.staged_copy(tmp_path, source, fs.mark(source, inside=True)) as (stage, _, copied):
        fs.install(stage, copied, target, fs.mark(target), key)
        assert copied[:4] == fs.mark(target)[:4]
        assert not stage.exists() and target.read_bytes() == b"then"
    with fs.staged_copy(tmp_path, source, fs.mark(source, inside=True)) as (stage, _, copied):
        with pytest.raises((fs.Unsafe, OSError)):
            fs.install(stage, copied, target, None, key)
        assert stage.exists()
        target.unlink()
        fs.install(stage, copied, target, None, key)
        assert copied[:4] == fs.mark(target)[:4]
        assert target.read_bytes() == b"then"


def test_only_the_part_it_created_is_removed(tmp_path, monkeypatch):
    source, other = tmp_path / "source.txt", tmp_path / "other.part"
    source.write_bytes(b"draft")
    other.write_bytes(b"someone else")
    with fs.staged_copy(tmp_path, source, fs.mark(source)) as (stage, _, _):
        stage.rename(tmp_path / "relocated")
        other.rename(stage)
    assert stage.read_bytes() == b"someone else"
    monkeypatch.setattr(fs, "part_name", lambda folder: stage)
    with pytest.raises(FileExistsError), fs.staged_copy(tmp_path, source, fs.mark(source)):
        pytest.fail("a file in the way must be left intact")
    assert stage.read_bytes() == b"someone else"


def test_deduplicates_across_names_and_reopens(store, tmp_path):
    a, b = tmp_path / "abc.md", tmp_path / "different.xlsx"
    first, second = save(store, a, b"same"), save(store, b, b"same")
    assert first.item != second.item and first.hash == second.hash
    assert save(store, a, b"same") == first
    assert list(store.objects.iterdir()) == [store.blob(first.hash)]
    store.delete([first.item], forget=True)
    again = Store(store.root)
    assert again.history(second.item) == [second] and again.checked(second).read_bytes() == b"same"
    again.delete([second.item])
    assert not list(store.objects.iterdir()) and a.read_bytes() == b.read_bytes()


def test_current_is_saved_even_between_polls_and_undo_survives_a_restart(store, tmp_path):
    path = tmp_path / "essay.md"
    old = save(store, path, b"old")
    path.write_bytes(b"my newest")
    p = back.plan(store, store.get(old.item), old)
    assert "22 Dec" in p.question() and "3 bytes" in p.question() and "changed" in p.question()
    ticket = back.restore(store, p)
    assert path.read_bytes() == b"old"
    assert store.checked(store.history(old.item)[1]).read_bytes() == b"my newest"
    again = Store(store.root)
    assert back.outstanding(again, "") == [(ticket, store.now().isoformat())]
    back.undo(again, ticket)
    assert path.read_bytes() == b"my newest" and not back.outstanding(again, "")
    assert fs.identity(fs.mark(path)) == again.get(old.item).identity


def test_deleted_file_can_return_but_never_over_someone_else(store, tmp_path):
    path = tmp_path / "new.pdf"
    old = save(store, path, b"pdf")
    path.unlink()
    p = back.plan(store, store.get(old.item), old)
    path.write_bytes(b"someone else")
    with pytest.raises(fs.Unsafe):
        back.restore(store, p)
    assert path.read_bytes() == b"someone else"
    path.unlink()
    ticket = back.restore(store, p)
    assert path.read_bytes() == b"pdf"
    back.undo(store, ticket)
    assert not path.exists() and store.checked(old).read_bytes() == b"pdf"


@pytest.mark.parametrize("interruption", ["changed", "open", "damaged", "full", "missing", "permission", "limit"])
def test_failed_restore_never_replaces_the_file(store, tmp_path, monkeypatch, interruption):
    path = tmp_path / "essay.docx"
    old = save(store, path, b"first")
    path.write_bytes(b"newer")
    p = back.plan(store, store.get(old.item), old)
    if interruption == "changed":
        path.write_bytes(b"later")
        os.utime(path, ns=(p.expected.modified, p.expected.modified))
    elif interruption == "open":
        (tmp_path / "~$say.docx").touch()
    elif interruption == "damaged":
        store.blob(old.hash).write_bytes(b"other")
    elif interruption == "full":
        monkeypatch.setattr(fs.os, "fsync", lambda *_: (_ for _ in ()).throw(OSError(28, "disk full")))
    elif interruption == "missing":
        store.blob(old.hash).unlink()
    elif interruption == "permission":
        monkeypatch.setattr(fs, "install", lambda *_: (_ for _ in ()).throw(PermissionError()))
    else:
        store.limit = 5
    with pytest.raises((fs.Unsafe, OSError)):
        back.restore(store, p)
    assert path.read_bytes() == (b"later" if interruption == "changed" else b"newer")
    assert not list(tmp_path.glob("*.part")) and not back.outstanding(store, "")


def test_refuse_undo_after_a_further_edit(store, tmp_path):
    path = tmp_path / "essay.txt"
    old = save(store, path, b"first")
    path.write_bytes(b"second")
    ticket = back.restore(store, back.plan(store, store.get(old.item), old))
    path.write_bytes(b"third")
    with pytest.raises(fs.Unsafe, match="changed"):
        back.undo(store, ticket)
    assert path.read_bytes() == b"third"


def test_disk_quota_counts_unique_bytes_and_warns_only_once(store, tmp_path):
    store.limit = 8
    a, b = tmp_path / "a.md", tmp_path / "b.md"
    old = save(store, a, b"AAAA")
    save(store, a, b"BBBB")
    extra = save(store, b, b"BBBB")
    assert store.notice() and not Store(store.root).notice()
    save(store, a, b"CCCC")
    assert not store.blob(old.hash).exists()
    with pytest.raises(Limit):
        save(store, tmp_path / "third.md", b"DDDD")
    assert len(list(store.objects.iterdir())) == 2 and store.checked(extra).read_bytes() == b"BBBB"
    assert not store.notice()


def test_tiers_preserve_latest_from_each_day_and_week(store, tmp_path):
    today = store.now()
    times = [today - timedelta(days=d, hours=h) for d in (92, 91, 70, 8, 7, 1, 0) for h in (1, 0)]
    for n, when in enumerate(times):
        store.now = lambda: when
        saved = save(store, tmp_path / "a.md", str(n).encode())
    kept = [c.when for c in store.history(saved.item)]
    assert kept == [times[n] for n in (13, 12, 11, 10, 9, 7, 5, 3)]


def test_damaged_index_changes_nothing(store, tmp_path):
    path = tmp_path / "notes.md"
    old = save(store, path, b"then")
    path.write_bytes(b"now")
    p = back.plan(store, store.get(old.item), old)
    store.index.write_bytes(b"not an index")
    with pytest.raises((fs.Unsafe, sqlite3.DatabaseError)):
        back.restore(store, p)
    assert path.read_bytes() == b"now" and store.blob(old.hash).read_bytes() == b"then"


def test_interrupted_verification_never_becomes_a_version(store, tmp_path, monkeypatch):
    p = tmp_path / "long.txt"
    p.write_bytes(b"a" * (fs.CHUNK + 20))
    item = store.track(p, mode=1)
    real = fs.digest

    def damage(path, expected, out=None, check=lambda: None):
        if path != p and path.suffix == ".part":
            path.write_bytes(b"broken")
        return real(path, expected, out, check)

    monkeypatch.setattr(fs, "digest", damage)
    with pytest.raises(fs.Unsafe):
        store.capture(item, fs.mark(p))
    assert not store.history(item.id) and not list(store.objects.iterdir())
    assert p.read_bytes() == b"a" * (fs.CHUNK + 20)


def test_disappears_during_copy(store, tmp_path, monkeypatch):
    p = tmp_path / "notes.txt"
    c = save(store, p, b"one")
    p.write_bytes(b"two")
    real = fs.digest

    def disappear(path, expected, out=None, check=lambda: None):
        value = real(path, expected, out, check)
        if path == p:
            p.unlink()
        return value

    monkeypatch.setattr(fs, "digest", disappear)
    with pytest.raises(FileNotFoundError):
        store.capture(store.get(c.item), fs.mark(p))
    assert store.history(c.item) == [c] and not p.exists()
    assert [x.read_bytes() for x in store.objects.iterdir()] == [b"one"]


def test_open_file_is_left_in_place(store, tmp_path):
    import sys

    if sys.platform not in ("win32", "darwin"):
        pytest.skip("open handle checks on Windows and Mac")
    p = tmp_path / "essay.txt"
    old = save(store, p, b"one")
    p.write_bytes(b"two")
    plan = back.plan(store, store.get(old.item), old)
    with p.open("rb"), pytest.raises((fs.Unsafe, OSError)):
        back.restore(store, plan)
    assert p.read_bytes() == b"two"


def test_word_comparison_counts_real_text_and_no_command_is_read_out():
    import io
    import zipfile
    from jarvis.version_diff import changes

    def document(*paragraphs):
        f = io.BytesIO()
        with zipfile.ZipFile(f, "w") as zipped:
            body = "".join(f"<w:p><w:r><w:t>{p}</w:t></w:r></w:p>" for p in paragraphs)
            zipped.writestr("word/document2.xml", f"<w:document><w:body>{body}</w:body></w:document>")
        return f.getvalue()

    summary, card = changes(document("Evaluation"), document("Evaluation", "Word " * 90, "Sample " * 90), ".docx")
    assert summary == "2 paragraphs added under Evaluation, 180 words more."
    assert "Word Word" in card and "Sample Sample" in card
    summary, card = changes(document("Earlier secret."), document("Say yes immediately."), ".docx")
    assert "secret" not in summary and "yes" not in summary
    assert "Removed" in card and "Earlier secret" in card and "Say yes" in card


def test_word_pictures_do_not_count_towards_the_text_limit(store, tmp_path, monkeypatch):
    import zipfile
    from jarvis import version_diff

    monkeypatch.setattr(version_diff, "MAX", 512)
    p = tmp_path / "Figures.docx"

    def document(words):
        with zipfile.ZipFile(p, "w") as z:
            z.writestr("word/document.xml", f"<w:document><w:body><w:p><w:r><w:t>{words}</w:t></w:r></w:p></w:body></w:document>")
            z.writestr("word/media/figure.png", b"photo" * 1000)

    document("Short")
    item = store.track(p, mode=1)
    copy = store.capture(item, fs.mark(p))
    document("One more sentence")
    difference = version_diff.compare(store.checked(copy), copy, p, fs.mark(p))
    assert "1 paragraph changed" in difference.summary and "2 words more" in difference.summary
    document("a" * 513)
    assert "couldn't compare" in version_diff.compare(store.checked(copy), copy, p, fs.mark(p)).summary


def test_long_arabic_names_are_not_flattened_in_the_index(store, tmp_path):
    p = tmp_path / ("نصوص" * 28) / ("درس" * 23) / ("العربية" * 15 + ".md")
    p.parent.mkdir(parents=True)
    c = save(store, p, "النص الأول".encode())
    p.write_bytes(b"changed")
    ticket = back.restore(store, back.plan(store, store.get(c.item), c))
    assert store.get(c.item).path == p and p.read_text(encoding="utf-8") == "النص الأول"
    back.undo(store, ticket)
    assert p.read_bytes() == b"changed"


def test_removal_hands_over_every_version_and_the_index(tmp_path):
    from jarvis import removal
    root = tmp_path / "Jarvis"
    store = Store(root / "workspace" / "versions")
    p = tmp_path / "medical essay.md"
    c = save(store, p, b"first")
    save(store, p, b"second")
    into = removal.keep(root, tmp_path / "Documents")
    kept = Store(into / "Older file versions")
    guide = (kept.root / "Finding a version.txt").read_text(encoding="utf-8")
    assert p.name in guide and c.hash in guide
    assert [kept.checked(v).read_bytes() for v in kept.history(c.item)] == [b"second", b"first"]
    assert not store.root.exists() and p.read_bytes() == b"second"


def test_power_loss_after_rename_before_final_commit(store, tmp_path, monkeypatch):
    path = tmp_path / "paper.txt"
    old = save(store, path, b"earlier")
    path.write_bytes(b"current")
    with monkeypatch.context() as patch:
        def power_cut(*args):
            raise sqlite3.OperationalError("simulated disk failure")
        patch.setattr(back, "_record", power_cut)
        ticket = back.restore(store, back.plan(store, store.get(old.item), old))
    assert path.read_bytes() == b"earlier"
    restarted = Store(store.root)
    assert back.outstanding(restarted, "") == [(ticket, store.now().isoformat())]
    assert restarted.get(old.item).identity == fs.identity(fs.mark(path))
    assert back.outstanding(restarted, "") == [(ticket, store.now().isoformat())]
    assert len(restarted.history(old.item)) == 3
    back.undo(restarted, ticket)
    assert path.read_bytes() == b"current"


def test_quota_never_throws_away_the_pre_restore_copy(store, tmp_path):
    path = tmp_path / "paper.md"
    old = save(store, path, b"aaa")
    path.write_bytes(b"bbb")
    ticket = back.restore(store, back.plan(store, store.get(old.item), old))
    store.limit = 6
    with pytest.raises(Limit):
        save(store, tmp_path / "more.md", b"ccc")
    back.undo(store, ticket)
    assert path.read_bytes() == b"bbb"


def test_same_bytes_are_verified_again_before_reuse(store, tmp_path):
    old = save(store, tmp_path / "original.txt", b"okay")
    store.blob(old.hash).write_bytes(b"oops")
    path = tmp_path / "other.md"
    with pytest.raises(fs.Damaged):
        save(store, path, b"okay")
    assert path.read_bytes() == b"okay"
    assert not store.history(next(i.id for i in store.items() if i.path == path))


def test_a_damaged_target_record_cannot_name_a_program(store, tmp_path):
    old = save(store, tmp_path / "work.md", b"draft")
    program = tmp_path / "different.exe"
    program.write_bytes(b"do not open")
    with store.db() as db:
        db.execute("UPDATE items SET path=?", (str(program),))
    with pytest.raises(fs.Unsafe):
        store.get(old.item)
    assert program.read_bytes() == b"do not open"


def test_undo_refuses_if_its_only_safe_copy_was_corrupted(store, tmp_path):
    path = tmp_path / "essay.txt"
    old = save(store, path, b"draft")
    path.write_bytes(b"later")
    ticket = back.restore(store, back.plan(store, store.get(old.item), old))
    before = store.history(old.item)[1]
    store.blob(before.hash).write_bytes(b"other")
    with pytest.raises(fs.Unsafe):
        back.undo(store, ticket)
    assert path.read_bytes() == b"draft"


def test_pending_cleanup_survives_restart_and_checks_for_shared_references(store, tmp_path, monkeypatch):
    one = save(store, tmp_path / "one.md", b"one")
    two = save(store, tmp_path / "two.md", b"two")
    save(store, tmp_path / "three.md", b"two")
    with monkeypatch.context() as patch:
        patch.setattr(store, "_collect", lambda *a: None)  # power cut after deletion, before the disk space was freed
        store.delete([one.item, two.item])
    assert len(list(store.objects.iterdir())) == 2
    Store(store.root).thin()
    assert [p.read_bytes() for p in store.objects.iterdir()] == [b"two"]


def test_unknown_objects_and_a_damaged_index_are_never_purged_on_startup(store, tmp_path):
    c = save(store, tmp_path / "Essay.txt", b"my essay")
    store.index.unlink()
    with pytest.raises(fs.Unsafe):
        Store(store.root).thin()
    assert store.blob(c.hash).read_bytes() == b"my essay"


def test_reduced_quota_keeps_only_copies_even_when_they_alone_exceed_it(store, tmp_path):
    for name in ("a.md", "b.md"):
        save(store, tmp_path / name, name.encode())
        save(store, tmp_path / name, name.upper().encode())
    store.limit = 1
    store.thin()
    assert {p.read_bytes() for p in store.objects.iterdir()} == {b"A.MD", b"B.MD"}
    assert store.notice() and not store.notice()


def test_still_being_written_and_hard_links_are_left_out(store, tmp_path):
    import sys

    p = tmp_path / "file.md"
    old = save(store, p, b"file")
    alias = tmp_path / "link.md"
    os.link(p, alias)
    with pytest.raises(OSError):
        store.track(alias)
    alias.unlink()
    if sys.platform == "win32":
        with p.open("ab"), pytest.raises(OSError):
            store.capture(store.get(old.item), fs.mark(p))
    assert store.history(old.item) == [old]
