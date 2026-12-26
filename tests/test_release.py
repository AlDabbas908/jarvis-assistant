"""An installed copy of Jarvis: which files are his, updates from finished releases only, and the user's own left alone."""
import hashlib
import io
import json
import os
import shutil
import urllib.error
import zipfile
from pathlib import Path

import pytest
import yaml

from jarvis import config, release, updates
from jarvis.release_updates import ReleaseUpdates, wanted_packages
from jarvis.supervisor import Supervisor, read
from tests.test_updates import CONFIG, STAND_IN

HERE = Path(__file__).resolve().parent.parent
HUB = "someone/jarvis"


def hashes(folder: Path) -> dict:
    return {p.relative_to(folder).as_posix(): release.hash_of(p) for p in sorted(folder.rglob("*")) if p.is_file() and "__pycache__" not in p.parts}


class World:
    """A copy put in place by the installer, and GitHub's releases."""

    def __init__(self, tmp: Path):
        self.tmp, self.pc, self.latest, self.files = tmp, tmp / "pc", None, {}
        self.version("1.0.0", {"config.yaml": CONFIG, "old/only.txt": "one"})
        shutil.copytree(tmp / "1.0.0", self.pc)
        (self.pc / "workspace").mkdir()
        self.own = {"notes.md": "- Ms Haddad\n", "vaults/Biology/Cells.md": "# Cells\n", "voices/a.onnx": "voice", "mine.txt": "mine"}
        for name, text in self.own.items():
            (self.pc / name).parent.mkdir(parents=True, exist_ok=True)
            (self.pc / name).write_text(text)

    def version(self, number, files=(), notes="", at_load="", at_start="pass", spoil=None, **said):
        """Release a version: what is in the last one, with these files changed (None = deleted)."""
        at = self.tmp / number
        if self.files:
            shutil.copytree(self.tmp / self.files["version"], at)
        (at / "jarvis").mkdir(parents=True, exist_ok=True)
        for name in ("supervisor", "off", "own_port", "release", "__main__", "config"):
            shutil.copy(HERE / f"jarvis/{name}.py", at / "jarvis")
        (at / "jarvis/__init__.py").write_text("")
        (at / "jarvis/main.py").write_text(STAND_IN.format(version=number, at_load=at_load, at_start=at_start, once_up="pass"))
        for name, text in dict(files).items():
            (at / name).parent.mkdir(parents=True, exist_ok=True)
            (at / name).unlink() if text is None else (at / name).write_text(text)
        (at / ".release").mkdir(exist_ok=True)
        shutil.copy(at / "config.yaml", at / ".release/config.yaml")
        (at / "release.json").unlink(missing_ok=True)
        self.files = {"version": number, "repository": HUB, "files": hashes(at)}
        (at / "release.json").write_text(json.dumps(self.files))
        packed = io.BytesIO()
        with zipfile.ZipFile(packed, "w") as z:
            for name in [*self.files["files"], "release.json"]:
                z.write(at / name, name)
            for name, text in (spoil or {}).items():
                z.writestr(name, text)
        self.zip = packed.getvalue()
        self.latest = {"tag_name": f"v{number}", "draft": False, "prerelease": False, "body": notes, "assets": [
            {"name": "jarvis-app.zip", "digest": "sha256:" + hashlib.sha256(self.zip).hexdigest(),
             "browser_download_url": f"https://github.com/{HUB}/releases/download/v{number}/jarvis-app.zip"}]} | said

    def get(self, url):
        if url == f"https://api.github.com/repos/{HUB}/releases/latest":
            if self.latest is None:
                raise urllib.error.HTTPError(url, 404, "no", {}, None)
            return json.dumps(self.latest).encode()
        assert url.endswith("/jarvis-app.zip")
        return self.zip

    def updates(self):
        return ReleaseUpdates(self.pc, kept=lambda: True, get=self.get)

    def ask(self, kind):
        u = self.updates()
        said, _ = u.answer(kind)
        if u.job:
            u.leave()
            os.replace(self.pc / "workspace/updates/request.json", self.pc / "workspace/ask.json")
        return said

    def run(self, monkeypatch, *argv):
        monkeypatch.chdir(self.pc)
        monkeypatch.delenv("PYTHONPATH", raising=False)
        assert Supervisor(list(argv), root=self.pc, start_seconds=30, settle_seconds=0.4, tick=0.02).run() == 0
        path = self.pc / "workspace/ran.jsonl"
        ran = [json.loads(x) for x in path.read_text().splitlines()]
        path.unlink()
        return ran

    def is_exactly(self, number):
        assert release.whole(self.pc) and release.read(self.pc)["version"] == number
        for name, text in self.own.items():
            assert (self.pc / name).read_text() == text
        return True


@pytest.fixture
def world(tmp_path):
    return World(tmp_path)


def test_an_installed_copy_knows_itself(world, tmp_path):
    assert release.installed(world.pc)["version"] == "1.0.0" and release.whole(world.pc)
    assert release.installed(HERE) is None  # this one came from git
    (world.pc / ".git").mkdir()
    assert release.installed(world.pc) is None


@pytest.mark.parametrize("name", ["../x", "/etc/x", "C:/x", "a\\b", "workspace/x", "vaults/Biology/x.md", "Voices/x", "settings.yaml", "Notes.md",
                                  "release.json", "a/../b", "./a", ".venv/x", ""])
def test_a_release_cannot_reach_what_is_the_users(name):
    assert not release.safe(name)


def test_nothing_newer(world):
    assert "up to date" in world.updates().answer("check")[0]
    world.latest = None
    assert "can't find any releases" in world.updates().answer("check")[0]


@pytest.mark.parametrize("said", [{"draft": True}, {"prerelease": True}, {"tag_name": "nightly"}])
def test_only_a_finished_release_counts(world, said):
    world.version("1.1.0", **said)
    u = world.updates()
    assert "isn't one I can use" in u.answer("update")[0] and not u.job


def test_an_update_is_offered_and_described(world):
    world.version("1.1.0", notes="## New\n- He can sing\n- Quicker answers\n")
    u = world.updates()
    said, then = u.answer("check")
    assert "version 1.1.0" in said and "he can sing" in said and "Shall I update?" in said and then == "update" and not u.job


def test_an_update_keeps_everything_of_the_users(world, monkeypatch):
    world.version("1.1.0", {"config.yaml": CONFIG.replace("length: 5", "length: 8"), "old/only.txt": None, "new/here.txt": "two"}, "- He can sing\n")
    mine = world.pc / "config.yaml"
    mine.write_text(mine.read_text().replace("speed: 1.0", "speed: 1.4"))  # changed by hand
    assert "Updating now" in world.ask("update")
    first, second = world.run(monkeypatch)
    assert (first["version"], second["version"]) == ("1.0.0", "1.1.0")
    assert second["news"]["kind"] == "updated" and "sing" in second["news"]["says"]
    assert world.is_exactly("1.1.0") and not (world.pc / "old").exists() and (world.pc / "new/here.txt").exists()
    cfg = yaml.safe_load(mine.read_text())
    assert cfg["voice"]["speed"] == 1.0 and cfg["quiz"]["length"] == 8  # the file is as released...
    assert config.read_settings(world.pc) == {"voice": {"speed": 1.4}}  # ...and the user's own setting wins over it
    assert world.updates().answer("new")[0].startswith("I'm on version 1.1.0")


@pytest.mark.parametrize("does", [{"at_load": "raise SystemExit(3)"}, {"at_start": "raise RuntimeError('no')"}])
def test_a_broken_release_is_undone(world, monkeypatch, does):
    world.version("1.1.0", {"old/only.txt": None}, **does)
    world.ask("update")
    ran = world.run(monkeypatch)
    assert ran[-1]["version"] == "1.0.0" and ran[-1]["news"]["kind"] == "failed"
    assert world.is_exactly("1.0.0")
    assert "wouldn't start here" in world.updates().answer("check")[0]


def test_there_and_back(world, monkeypatch):
    world.version("1.1.0", {"old/only.txt": None, "new/here.txt": "two"})
    world.ask("update")
    world.run(monkeypatch)
    assert "Going back to version 1.0.0" in world.ask("back")
    assert world.run(monkeypatch)[-1]["version"] == "1.0.0"
    assert world.is_exactly("1.0.0") and not (world.pc / "new").exists()
    assert "don't have an earlier version" in world.updates().answer("back")[0]


def test_a_power_cut_halfway(world, monkeypatch):
    world.version("1.1.0", {"old/only.txt": None, "new/here.txt": "two"})
    world.ask("update")
    job = read(world.pc / "workspace/ask.json")
    (world.pc / "workspace/ask.json").unlink()
    state = world.pc / "workspace/updates/state.json"
    state.write_text(json.dumps({"step": "switching", "job": job}))
    (world.pc / "new").mkdir()
    (world.pc / "new/here.txt").write_text("two")
    (world.pc / "jarvis/main.py").write_text("half")
    assert world.run(monkeypatch)[-1]["version"] == "1.0.0"
    assert world.is_exactly("1.0.0") and not (world.pc / "new").exists()


@pytest.mark.parametrize("change, says", [
    (lambda w: setattr(w, "zip", w.zip + b"x"), "didn't arrive"),
    (lambda w: w.latest["assets"][0].update(digest=None), "isn't complete"),
    (lambda w: w.latest["assets"][0].update(browser_download_url="https://example.com/jarvis-app.zip"), "isn't complete"),
    (lambda w: w.latest.update(assets=[]), "isn't complete"),
    (lambda w: w.version("1.1.1", spoil={"../out.txt": "x"}), "where it shouldn't"),
    (lambda w: w.version("1.1.1", spoil={"vaults/Biology/Cells.md": "x"}), "where it shouldn't"),
    (lambda w: (w.pc / "new").write_text("the user's") and w.version("1.1.1", {"new": "his"}), "that isn't mine"),
])
def test_a_download_that_is_not_right_is_not_used(world, change, says):
    world.version("1.1.0")
    change(world)
    u = world.updates()
    assert says in u.answer("update")[0] and not u.job
    assert world.is_exactly("1.0.0") and not (world.tmp / "out.txt").exists()


def test_a_copy_from_git_updates_as_before(world, monkeypatch):
    cfg = config.load_config()
    assert type(updates.make_updates(cfg)) is updates.Updates
    monkeypatch.setattr(release, "installed", lambda root=None: {"version": "1.0.0", "repository": HUB, "files": {}})
    assert type(updates.make_updates(cfg)) is ReleaseUpdates


def test_only_packages_that_changed_are_installed(tmp_path, monkeypatch):
    monkeypatch.setattr("jarvis.release_updates.lock_file", lambda: "installer/mac.txt")
    (tmp_path / "installer").mkdir()
    (tmp_path / "installer/mac.txt").write_text("# made by build\nnumpy==2.1.0 \\\n    --hash=sha256:aa\nnew-thing==1.0 \\\n    --hash=sha256:bb\n")
    assert wanted_packages(tmp_path, {"numpy": "2.1.0", "new-thing": ""}.get) == ["new-thing==1.0"]


def test_putting_a_newer_version_over_it_by_hand(world, monkeypatch):
    """The installer run again, over an older version."""
    mine = world.pc / "config.yaml"
    mine.write_text(mine.read_text().replace("playlist: \"\"", "playlist: Drives"))
    monkeypatch.setattr(release, "ROOT", world.pc)
    monkeypatch.setattr(release.keep_edits, "__defaults__", (world.pc,))
    monkeypatch.setattr(release.finish, "__defaults__", (world.pc,))
    release.main(["keep-edits"])
    world.version("1.1.0", {"old/only.txt": None})
    shutil.copytree(world.tmp / "1.1.0", world.pc, dirs_exist_ok=True)
    release.main(["finish"])
    assert world.is_exactly("1.1.0") and not (world.pc / "old").exists()
    assert config.read_settings(world.pc) == {"gta": {"playlist": "Drives"}}


def over_it(world, monkeypatch, *numbers):
    """The installer run over an older version. All but the last are cut off before they are done."""
    for f in (release.keep_edits, release.finish):
        monkeypatch.setattr(f, "__defaults__", (world.pc,))
    monkeypatch.setattr(release, "ROOT", world.pc)
    for n in numbers:
        release.main(["keep-edits"])
        shutil.copytree(world.tmp / n, world.pc, dirs_exist_ok=True)
    release.main(["finish"])


def test_an_installer_that_was_cut_off_still_clears_the_older_version_away(world, monkeypatch):
    """What an old version leaves behind may not load beside the new one, and then the installer never gets to its end."""
    world.version("1.1.0", {"old/only.txt": None, "new/here.txt": "two"})
    over_it(world, monkeypatch, "1.1.0", "1.1.0")
    assert world.is_exactly("1.1.0") and not (world.pc / "old").exists() and (world.pc / "new/here.txt").exists()


@pytest.mark.parametrize("step", ["switching", "trying"])
def test_the_installer_ends_an_update_that_was_cut_off(world, monkeypatch, step):
    """He hung as he updated, so the user closed him and ran the newest installer: that version is to stay."""
    world.version("1.1.0")
    world.ask("update")
    job = read(world.pc / "workspace/ask.json")
    (world.pc / "workspace/ask.json").unlink()
    (world.pc / "workspace/updates/state.json").write_text(json.dumps({"step": step, "tries": 2, "job": job, "bad": "1.0.5"}))
    world.version("1.2.0")
    over_it(world, monkeypatch, "1.2.0")
    ran = world.run(monkeypatch)
    assert ran[-1]["version"] == "1.2.0" and not ran[-1]["news"] and world.is_exactly("1.2.0")
    assert read(world.pc / "workspace/updates/state.json")["bad"] == "1.0.5"


def test_settings_go_over_the_config(tmp_path):
    shutil.copy(HERE / "config.yaml", tmp_path)
    config.save_settings({"user_name": "Sam", "voice": {"speech_speed": 1.3}}, tmp_path)
    config.save_settings({"claude": {"enabled": False}}, tmp_path)
    cfg = config.load_config(tmp_path / "config.yaml")
    assert cfg.raw["user_name"] == "Sam" and cfg.voice["speech_speed"] == 1.3 and cfg.voice["input_mode"]
    assert cfg.claude["enabled"] is False and cfg.claude["command"] == "claude"


def test_a_settings_file_that_cannot_be_read_says_so(tmp_path):
    shutil.copy(HERE / "config.yaml", tmp_path)
    (tmp_path / "settings.yaml").write_text("- a list")
    with pytest.raises(ValueError, match="settings.yaml"):
        config.load_config(tmp_path / "config.yaml")


# ---------- the packages an update brings ----------
LOCK = "numpy==2.1.0 \\\n    --hash=sha256:{0}\nnew-thing==1.{1} \\\n    --hash=sha256:{2} \\\n    --hash=sha256:{3}\n"


@pytest.fixture
def packages(world, monkeypatch):
    """What pip is asked, with the list it is given."""
    monkeypatch.setattr("jarvis.release_updates.lock_file", lambda: "installer/mac.txt")
    monkeypatch.setattr("jarvis.release_updates._have", {"numpy": "2.1.0", "new-thing": "1.0"}.get)
    asked = []

    def pip(self, *args):
        asked.append((args, Path(args[args.index("-r") + 1]).read_text() if "-r" in args else ""))
        return ""
    monkeypatch.setattr(Supervisor, "_pip", pip)
    monkeypatch.setattr(Supervisor, "_installed", staticmethod(lambda: {"numpy": "2.1.0", "new-thing": "1.0"}))
    world.version("1.0.1", {"installer/mac.txt": LOCK.format("a" * 64, 0, "b" * 64, "c" * 64)})
    world.ask("update")
    world.run(monkeypatch)
    asked.clear()
    return asked


CHECKED = ("--no-deps", "--only-binary", ":all:", "--require-hashes")


def test_an_update_checks_each_package_it_installs(world, packages, monkeypatch):
    world.version("1.1.0", {"installer/mac.txt": LOCK.format("a" * 64, 1, "d" * 64, "e" * 64)})
    world.ask("update")
    assert world.run(monkeypatch)[-1]["version"] == "1.1.0"
    (args, given), = packages
    assert set(CHECKED) <= set(args) and "new-thing==1.1" not in args
    assert "new-thing==1.1 " in given and "d" * 64 in given and "e" * 64 in given and "numpy" not in given


def test_the_ones_put_back_are_checked_too(world, packages, monkeypatch):
    world.version("1.1.0", {"installer/mac.txt": LOCK.format("a" * 64, 1, "d" * 64, "e" * 64)}, at_load="raise SystemExit('boom')")
    world.ask("update")
    assert world.run(monkeypatch)[-1]["version"] == "1.0.1"
    args, given = packages[-1]
    assert set(CHECKED) <= set(args) and "new-thing==1.0 " in given and "b" * 64 in given


def test_a_package_the_list_does_not_vouch_for_is_not_installed(world, packages, monkeypatch):
    world.version("1.1.0", {"installer/mac.txt": "new-thing==1.1\n"})
    world.ask("update")
    ran = world.run(monkeypatch)[-1]
    assert ran["version"] == "1.0.1" and ran["news"]["kind"] == "failed"
    assert not any("new-thing==1.1" in " ".join(args) + given for args, given in packages)
