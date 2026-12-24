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


def test_a_copy_from_git_is_left_to_its_owner(monkeypatch, root, capsys):
    monkeypatch.setattr(release, "ROOT", root)
    assert removal.main(["--keep"]) == 2 and (root / "vaults").exists()
    assert removal.main(["--look"]) == 0 and "tool claude" in capsys.readouterr().out
