"""Taking Jarvis off a computer: what is the user's is moved to safety first, and nothing that he didn't bring is touched."""
import json

import pytest

from jarvis import release, removal


def put(at, text="x"):
    at.parent.mkdir(parents=True, exist_ok=True)
    at.write_text(text, encoding="utf-8")
    return at


@pytest.fixture
def root(tmp_path):
    root = tmp_path / "Jarvis"
    for n in ("vaults/Biology/Cells.md", "vaults/_Files to add/Biology/a.pdf", "notes.md", "workspace/.jarvis_memory.json", "workspace/essay.py", "workspace/research/report.md",
              "workspace/chrome/Default/Cookies", "workspace/window/Default/Cookies", "workspace/wallpaper/Default/Cookies", "workspace/updates/state.json", "workspace/.jarvis_cache.json", "jarvis/main.py", "config.yaml", "logs/a.jsonl"):
        put(root / n, n)
    put(root / "contacts.md", "")
    put(root / "workspace/setup.json", json.dumps({"installed": ["claude"]}))
    return root


def test_what_is_theirs_goes_to_documents(root, tmp_path):
    put(tmp_path / "Documents/From Jarvis/mine.txt")
    to = removal.keep(root, tmp_path / "Documents")
    assert to.name == "From Jarvis 2" and {p.relative_to(to).as_posix() for p in to.rglob("*") if p.is_file()} == {
        "vaults/Biology/Cells.md", "vaults/_Files to add/Biology/a.pdf", "notes.md", "what he knew about me.json", "essay.py", "research/report.md"}
    assert (to / "vaults/Biology/Cells.md").read_text() == "vaults/Biology/Cells.md" and not (root / "vaults").exists()
    assert (root / "jarvis/main.py").exists() and removal.belongings(root) == [] and removal.keep(root, tmp_path / "Documents") is None


def test_if_it_cannot_be_moved_everything_stays(root, tmp_path, monkeypatch):
    monkeypatch.setattr(removal.shutil, "copy2", lambda *a: (_ for _ in ()).throw(OSError("disk full")))
    with pytest.raises(OSError):
        removal.keep(root, tmp_path / "Documents")
    assert (root / "vaults/Biology/Cells.md").exists() and (root / "notes.md").exists()


def test_only_tools_he_installed_are_removed(root, tmp_path):
    home = tmp_path / "home"
    for n in (".codex/auth.json", ".claude/x", ".claude.json", ".local/bin/claude", ".local/share/claude/versions/1", ".local/bin/other"):
        put(home / n)
    removal.remove_tools(root, home, tmp_path / "local")
    assert {p.relative_to(home).as_posix() for p in home.rglob("*") if p.is_file()} == {".codex/auth.json", ".local/bin/other"}


def test_a_tool_that_is_open_does_not_stop_the_rest(root, tmp_path, monkeypatch):
    """Windows won't delete Claude Code while it runs, and the uninstaller takes an error for notes that couldn't be moved."""
    home, unlink = tmp_path / "home", removal.Path.unlink
    for n in (".claude.json", ".local/bin/claude.exe"):
        put(home / n)
    monkeypatch.setattr(removal.Path, "unlink", lambda p, **kw: (_ for _ in ()).throw(PermissionError(13, "in use")) if p.name == "claude.exe" else unlink(p, **kw))
    removal.remove_tools(root, home, tmp_path / "local")
    assert (home / ".local/bin/claude.exe").exists() and not (home / ".claude.json").exists()


def test_documents_may_have_another_name(root, tmp_path, monkeypatch):
    """OneDrive in German has them in Dokumente."""
    from jarvis import files, my_notes

    theirs = tmp_path / "OneDrive/Dokumente"
    monkeypatch.setattr(release, "ROOT", root)
    monkeypatch.setattr(release, "installed", lambda root: {"version": "1.0.0"})
    monkeypatch.setattr(files, "usual_folders", lambda: [tmp_path / "Documents", theirs, tmp_path])
    monkeypatch.setattr(my_notes, "documents", lambda: theirs)
    for name in ("sign_out", "take_icon_away"):
        monkeypatch.setattr(removal, name, lambda: None)
    assert removal.main(["--keep"]) == 0
    assert (theirs / "From Jarvis/notes.md").exists() and not (tmp_path / "Documents").exists()


def test_a_copy_from_git_is_left_to_its_owner(monkeypatch, root, capsys):
    monkeypatch.setattr(release, "ROOT", root)
    assert removal.main(["--keep"]) == 2 and (root / "vaults").exists()
    assert removal.main(["--look"]) == 0 and "tool claude" in capsys.readouterr().out


def test_what_he_kept_for_them_goes_too_unless_it_is_empty(root, tmp_path):
    put(root / "workspace/.jarvis_trackers.json", json.dumps({"kept": {"uni applications": [{"what": "Leeds"}]}}))
    put(root / "workspace/.jarvis_trips.json", "[]")
    put(root / "workspace/.jarvis_reminders.json", '{"items": [], "on": false}')
    to = removal.keep(root, tmp_path / "Documents")
    assert "Leeds" in (to / "what he tracked for me.json").read_text() and not (to / "my trips.json").exists() and not (to / "my reminders.json").exists()


def test_skills_they_taught_him_are_kept_when_claude_code_goes(root, tmp_path, monkeypatch):
    from jarvis import my_notes

    home, documents = tmp_path / "home", tmp_path / "Documents"
    put(home / ".claude/skills/flashcards/SKILL.md", "ten only")
    put(root / "release.json", "{}")
    monkeypatch.setattr(release, "ROOT", root)
    monkeypatch.setattr(release, "installed", lambda r: {"version": "1.0.0"})
    monkeypatch.setattr(removal.Path, "home", lambda: home)
    monkeypatch.setattr(my_notes, "documents", lambda: documents)
    monkeypatch.setattr(removal, "sign_out", lambda: None)
    monkeypatch.setattr(removal, "take_icon_away", lambda: None)
    monkeypatch.delenv("LOCALAPPDATA", raising=False)
    assert removal.main(["--keep", "--tools"]) == 0
    assert (documents / "From Jarvis/skills/flashcards/SKILL.md").read_text() == "ten only" and not (home / ".claude").exists()
