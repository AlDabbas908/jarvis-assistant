"""Only invented local trees. Never follow a link or read a cloud placeholder."""
import os
from pathlib import Path
from types import SimpleNamespace

import pytest

from jarvis import downloads_fs as fs, version_fs
from jarvis.folder_diff import compare


def put(root, name, content=b"old", seconds=0):
    path = root / name
    path.parent.mkdir(exist_ok=True, parents=True)
    path.write_bytes(content)
    os.utime(path, (1700000000 + seconds,) * 2)
    return path


@pytest.fixture
def pair(tmp_path):
    a, b = tmp_path / "Physics", tmp_path / "Cedar"
    a.mkdir()
    b.mkdir()
    return a, b


def test_relative_paths_same_size_and_time_renames_duplicates_and_both_directions(pair):
    a, b = pair
    for root in pair:
        put(root, "report.txt", seconds=100 if root == a else 0)
        put(root, "unit/report.txt", b"new" if root == a else b"old", 9 if root == a else 0)
        put(root, "draft.txt", b"short" if root == a else b"a longer draft", 5 if root == b else 0)
        put(root, "clash", b"AAA" if root == a else b"BBB")
    put(a, "first", b"moved")
    put(a, "second", b"moved")
    put(b, "elsewhere/third", b"moved")
    put(b, "bonus", b"bonus file")
    before = {p: (p.read_bytes(), p.stat().st_mtime_ns) for root in pair for p in root.rglob("*") if p.is_file()}
    result = compare(a, b)
    assert result.only == (["second"], ["bonus"])
    assert result.renamed == [("first", "elsewhere/third")]
    assert result.newer == (["unit/report.txt"], ["draft.txt"])
    assert result.same == 1 and result.uncertain == ["clash"]
    assert before == {p: (p.read_bytes(), p.stat().st_mtime_ns) for root in pair for p in root.rglob("*") if p.is_file()}


@pytest.mark.parametrize("seconds", [0, 1, -2, 2, 3598, 3600, -3600, 3602])
def test_two_second_and_hour_offsets_are_not_evidence_of_age(pair, seconds):
    a, b = pair
    put(a, "same")
    put(b, "same", seconds=seconds)
    put(a, "different", b"ABC")
    put(b, "different", b"XYZ", seconds)
    diff = compare(*pair)
    assert diff.same == 1 and diff.uncertain == ["different"] and diff.newer == ([], [])


def test_placeholders_links_collisions_and_unreadable_files_are_never_missing(pair, monkeypatch):
    a, b = pair
    for name in ("Win", "Mac", "Letter", "Unreadable", "Blocked/file", "Shortcut"):
        put(a, name)
    for name in ("Win", "Mac", ".Letter.icloud", "Unreadable", "Blocked"):
        put(b, name)
    (b / "Shortcut").symlink_to(a / "Letter")
    real, read = Path.lstat, version_fs.digest

    def lstat(path):
        if path == b / "Win":
            return SimpleNamespace(st_file_attributes=0x400000)
        if path == b / "Mac":
            return SimpleNamespace(st_flags=0x40000000)
        return real(path)

    def guarded(path, *args, **kw):
        if path.parent == b:
            assert path.name in ("Blocked", "Unreadable")
            if path.name == "Unreadable":
                raise PermissionError
        return read(path, *args, **kw)

    monkeypatch.setattr(Path, "lstat", lstat)
    monkeypatch.setattr(version_fs, "digest", guarded)
    d = compare(a, b)
    assert d.only == ([], []) and not d.same and not d.renamed
    assert set(d.trees[1].cloud) == {"Win", "Mac", ".Letter.icloud"}
    assert {"Blocked", "Unreadable", "Shortcut"} <= set(d.trees[1].skipped)


def test_no_read_for_unique_sizes_and_can_stop_mid_file(pair, monkeypatch):
    put(pair[0], "unique", b"just here")
    monkeypatch.setattr(fs, "read_fd", lambda *a: pytest.fail("nothing the same size"))
    assert compare(*pair).only == (["unique"], [])
    monkeypatch.undo()
    for root in pair:
        put(root, "big", b"a" * (3 * version_fs.CHUNK))
    ticks = []

    def stop(*what):
        ticks.append(what)
        if ticks.count(("reading",)) == 3:
            raise Interrupted

    class Interrupted(Exception):
        pass

    with pytest.raises(Interrupted):
        compare(*pair, tick=stop)
    assert ("total", 6 * version_fs.CHUNK) in ticks and not any(t and t[0] == "read" for t in ticks)


def test_separate_trees_only(pair):
    a, b = pair
    with pytest.raises(ValueError):
        compare(a, a)
    with pytest.raises(ValueError):
        compare(a, a.parent)
    link = b / "link"
    link.symlink_to(a, target_is_directory=True)
    with pytest.raises(OSError):
        compare(a, link)


def test_unreadable_subtree_is_not_empty(pair, monkeypatch):
    a, b = pair
    put(a, "Private/letter.txt")
    (b / "Private").mkdir()
    put(b, "other.txt")
    scan = os.scandir

    def available(folder):
        if folder == b / "Private":
            raise PermissionError
        return scan(folder)

    monkeypatch.setattr(os, "scandir", available)
    result = compare(*pair)
    assert result.only == ([], ["other.txt"])
    assert "Private" in result.trees[1].skipped
    assert "Private/letter.txt" in result.trees[0].skipped


def test_mac_and_windows_spellings_retain_the_existing_destination_parent(pair):
    a, b = pair
    put(a, "Week/Caf\u00e9.txt")
    put(b, "WEEK/Cafe\u0301.txt")
    put(a, "Week/other.txt", b"different")
    result = compare(*pair)
    assert result.same == 1
    source, target = result.trees
    assert target.destination(source, source.files[result.only[0][0]]) == b / "WEEK/other.txt"
