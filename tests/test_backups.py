"""Second copies of made-up files, in made-up places. No real disk or cloud drive is ever looked at (conftest.py)."""
import json
import os
import shutil
import time
import types
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from jarvis import backup_places as where
from jarvis import version_fs as fs
from jarvis.backup_places import Place, named
from jarvis.backup_store import Full, Shelf, Trouble, clean, relative, thinned
from jarvis.backup_words import understand
from jarvis.backups import OFFERS, Backups
from jarvis.deeds import make_deeds
from jarvis.files import BACKUP_FOLDER, Files, Index
from test_known import build

NOW = datetime(2026, 12, 26, 16, 0)


class Desk:
    """A computer with Documents, a USB stick and a OneDrive, and Jarvis on it."""
    def __init__(self, folder: Path, monkeypatch):
        self.at, self.home = NOW, folder / "home"
        self.docs = self.home / "Documents"
        self.docs.mkdir(parents=True)
        self.stick, self.cloud = folder / "stick", folder / "home" / "OneDrive"
        self.stick.mkdir()
        self.cloud.mkdir()
        self.places = [Place("drive", "the drive SANDISK", self.stick)]
        self.up = {}
        (folder / "notes.md").write_text("", encoding="utf-8")
        (folder / "logs").mkdir()
        monkeypatch.setattr(Path, "home", lambda: self.home)
        monkeypatch.setattr("jarvis.backup_places.same_disk", lambda a, b: False)
        monkeypatch.setattr("jarvis.backup_places.uploaded", lambda path: self.up.get("all"))
        monkeypatch.setattr("jarvis.files.usual_folders", lambda: [self.docs, self.home])
        self.brain = b = build(folder)
        b.files = Files(Index([self.docs, self.home], fresh_seconds=0), lambda p: None, lambda p: None, now=lambda: self.at)
        b.actions.files = b.files
        self.b = b.backups = Backups(b, now=lambda: self.at, places=lambda: list(self.places))
        self.said = []

    def put(self, name: str, text: str, folder: Path | None = None, old=600) -> Path:
        p = (folder or self.docs) / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
        os.utime(p, (self.at.timestamp() - old,) * 2)
        return p

    def say(self, text: str) -> str | None:
        reply = self.brain.instant(text)
        assert reply is None or reply.details["local"] in ("backups", "confirmation", "deeds"), reply
        return reply and reply.text

    def set_up(self, *more):
        assert "Shall I?" in self.say("back up my files")
        yes = self.say("yes")
        assert "second cop" in yes or "settled" in yes
        for text in more:
            self.say(text)
        return self.b.run()

    def copy(self, name="essay.docx", of=None) -> Path:
        return next(((of or self.stick) / BACKUP_FOLDER).glob(f"*/Files/**/{name}"))


@pytest.fixture
def desk(tmp_path, monkeypatch):
    return Desk(tmp_path, monkeypatch)


# ---------- the copies ----------
def test_a_copy_is_an_ordinary_file_and_what_it_replaces_is_kept(tmp_path):
    source = tmp_path / "essay.docx"
    source.write_bytes(b"one")
    shelf, files = Shelf.at(tmp_path / "stick", "PC", tmp_path) if (tmp_path / "stick").mkdir() is None else None
    assert files == {}
    first = shelf.keep(source, "Documents/essay.docx", None, NOW)
    assert (shelf.files / "Documents/essay.docx").read_bytes() == b"one" and "Jarvis" in (shelf.folder / "Read me.txt").read_text()
    source.write_bytes(b"two")
    second = shelf.keep(source, first["rel"], first, NOW + timedelta(days=1))
    assert (shelf.files / "Documents/essay.docx").read_bytes() == b"two"
    assert [(shelf.older / o["rel"]).read_bytes() for o in second["older"]] == [b"one"]
    assert not list(shelf.folder.rglob("*.part"))
    # Saved again with nothing changed: no new copy.
    os.utime(source, (1, 1))
    assert shelf.keep(source, first["rel"], second, NOW)["older"] == second["older"]
    shelf.write({str(source): second}, "PC", tmp_path)
    again, files = Shelf.at(tmp_path / "stick", "PC", tmp_path)
    assert again.id == shelf.id and files == {str(source): second}
    other, files = Shelf.at(tmp_path / "stick", "PC", tmp_path / "someone else")
    assert other.folder.name == "PC 2" and files == {}


def test_a_copy_that_goes_wrong_takes_nothing_away(tmp_path, monkeypatch):
    (tmp_path / "stick").mkdir()
    source = tmp_path / "essay.docx"
    source.write_bytes(b"one")
    shelf, _ = Shelf.at(tmp_path / "stick", "PC", tmp_path)
    first = shelf.keep(source, "essay.docx", None, NOW)
    source.write_bytes(b"two!")
    with monkeypatch.context() as m:
        m.setattr("jarvis.backup_store._hash", lambda *a, **k: "0" * 64)
        with pytest.raises(Trouble):
            shelf.keep(source, "essay.docx", first, NOW)
    with monkeypatch.context() as m:
        m.setattr(shutil, "disk_usage", lambda p: types.SimpleNamespace(free=10))
        with pytest.raises(Full):
            shelf.keep(source, "essay.docx", first, NOW)
    assert (shelf.files / "essay.docx").read_bytes() == b"one" and not list(shelf.folder.rglob("*.part"))


def test_getting_back_never_replaces_and_skips_a_damaged_copy(tmp_path):
    (tmp_path / "stick").mkdir()
    source = tmp_path / "essay.txt"
    source.write_bytes(b"one")
    shelf, _ = Shelf.at(tmp_path / "stick", "PC", tmp_path)
    r = shelf.keep(source, "essay.txt", None, NOW - timedelta(days=1))
    source.write_bytes(b"two")
    r = shelf.keep(source, "essay.txt", r, NOW)
    source.write_bytes(b"mine")
    to, copy = shelf.give_back(r, source)
    assert source.read_bytes() == b"mine" and to.name == "essay (backup from 26 Dec 1600).txt" and to.read_bytes() == b"two"
    to, copy = shelf.give_back(r, tmp_path / "old.txt", until=NOW - timedelta(hours=1))
    assert to.read_bytes() == b"one"
    (shelf.files / "essay.txt").write_bytes(b"tw0")  # the same size, gone bad
    to, copy = shelf.give_back(r, tmp_path / "new.txt")
    assert to.read_bytes() == b"one"
    (shelf.older / r["older"][0]["rel"]).unlink()
    with pytest.raises(Trouble):
        shelf.give_back(r, tmp_path / "none.txt")
    assert not (tmp_path / "none.txt").exists()


def test_old_copies_thin_out():
    older = [{"rel": str(n), "size": 1, "hash": "", "at": (NOW - timedelta(hours=6 * n)).timestamp()} for n in range(400)]
    keep, drop = thinned(older, NOW)
    assert keep[:3] == older[:3] and 16 <= len(keep) <= 24 and len(keep) + len(drop) == 400
    assert not thinned(keep, NOW)[1]


@pytest.mark.parametrize("name, safe", [("a:b?.txt", "a_b_.txt"), ("con.txt", "_con.txt"), ("dots...", "dots"), ("مقال.docx", "مقال.docx")])
def test_names_any_disk_takes(name, safe):
    assert clean(name) == safe


def test_where_a_file_goes_and_what_an_index_may_say(tmp_path):
    assert relative(Path("/home/me/Documents/a.txt"), Path("/home/me")) == "Documents/a.txt"
    assert relative(Path("/srv/a.txt"), Path("/home/me")) == "Computer/srv/a.txt"
    shelf = Shelf(tmp_path)
    good = {"rel": "a.txt", "size": 1, "mtime": 1, "hash": "a" * 64, "at": 1, "older": []}
    shelf.index.write_text(json.dumps({"id": "x", "computer": "PC", "home": "/", "files": {"/a": good, "/b": {**good, "rel": "../../etc/passwd"}, "/c": {**good, "rel": "/etc/passwd"}}}))
    assert list(shelf.read()["files"]) == ["/a"]


def test_no_copy_goes_through_a_link(tmp_path):
    if os.name == "nt":
        pytest.skip("links need rights there")
    (tmp_path / "stick").mkdir()
    (tmp_path / "elsewhere").mkdir()
    source = tmp_path / "essay.txt"
    source.write_bytes(b"one")
    shelf, _ = Shelf.at(tmp_path / "stick", "PC", tmp_path)
    shelf.files.mkdir()
    (shelf.files / "Documents").symlink_to(tmp_path / "elsewhere")
    with pytest.raises(Trouble):
        shelf.keep(source, "Documents/essay.txt", None, NOW)
    assert not list((tmp_path / "elsewhere").iterdir())


# ---------- places ----------
def test_which_place_is_meant():
    own, school, stick = Place("cloud", "OneDrive", Path("/1")), Place("cloud", "school or work OneDrive", Path("/2"), True), Place("drive", "the drive SANDISK", Path("/3"))
    every = [own, school, stick]
    assert named("my onedrive", every) == [own, school] and named("the cloud", [stick]) == [] and named("dropbox", every) == []
    assert named("my USB stick", every) == [stick] and named("sandisk", every) == [stick] and named("my mac", every) is None


@pytest.mark.parametrize("text, action, name, place", [
    ("Are my IAs backed up?", "check", "", ""), ("is my physics IA backed up", "check", "my physics ia", ""), ("when was my last backup?", "list", "", ""),
    ("Back up my files", "now", "", ""), ("back up my essay to my USB stick", "add", "my essay", "my usb stick"), ("back up my documents to OneDrive", "add", "my documents", "onedrive"),
    ("back up to Google Drive", "now", "", "google drive"), ("back this up", "add", "", ""), ("make sure my econ IA is backed up", "add", "my econ ia", ""),
    ("stop backing up my essay", "drop", "my essay", ""), ("stop backing up", "off", "", ""), ("turn my backups back on", "on", "", ""),
    ("use my USB stick for backups", "place", "", "my usb stick"), ("I accidentally deleted my essay", "back", "my essay", ""), ("my economics IA has disappeared", "back", "my economics ia", ""),
    ("get back my essay from the backup", "back", "my essay", ""), ("what's missing from my backup?", "missing", "", ""), ("back up my whole computer", "computer", "", ""),
])
def test_what_is_understood(text, action, name, place):
    r = understand(text, NOW)
    assert (r.action, r.name, r.place) == (action, name, place)


@pytest.mark.parametrize("text", ["back up a bit", "back up thirty seconds", "I lost my keys", "I lost my phone", "back up my phone", "back up your memory", "open my essay", "restore my tabs", "bring back my windows", "I lost the game",
                                  "when was the french revolution", "when was the berlin wall built", "turn off", "switch off"])
def test_what_is_about_something_else(text):
    assert understand(text, NOW) is None


# ---------- by voice ----------
def test_ordinary_requests_are_left_alone(desk):
    desk.put("essay.docx", "one")
    desk.set_up("back up my essay")
    for text in ("is traffic backed up on the highway", "is the sink backed up", "back up a step", "back up one page", "back up to the start", "get my notes from google drive", "my physics teacher is gone"):
        assert desk.b.handle(text) is None, text
    assert desk.b.handle("back up the essay") and desk.b.handle("get my essay from my usb stick")


def test_a_yes_from_elsewhere_chooses_nothing(desk):
    desk.put("essay.docx", "one")
    desk.brain.away_speaker = object()
    assert "at this computer" in desk.b.handle("back up my files")
    desk.brain.away_speaker = None
    assert "Shall I?" in desk.say("back up my files")
    desk.brain.away_speaker = object()
    desk.say("yes")
    assert not desk.b.kept["place"]
    desk.brain.away_speaker = None
    desk.say("yes")
    assert desk.b.kept["place"]


def test_a_wiped_stick_is_never_called_a_second_copy(desk):
    desk.put("essay.docx", "one")
    desk.set_up("back up my essay")
    next(desk.stick.glob("*/*/index.json")).write_text("{")  # only the list is damaged: it is written again
    assert desk.say("is my essay backed up?").startswith("Yes")
    shutil.rmtree(desk.stick / BACKUP_FOLDER)
    desk.b.run()
    assert "can't say it's still good" in desk.say("is my essay backed up?") and "Yes" not in desk.say("are my files backed up?")
    desk.at += timedelta(days=31)
    assert "I haven't seen the drive SANDISK since" in desk.b._late()
    assert "aren't on it any more" in desk.say("back up my files")
    desk.say("yes")
    assert desk.b.run().copied == 1 and desk.say("is my essay backed up?").startswith("Yes")


def test_a_stick_somebody_prepared(desk):
    essay = desk.put("essay.docx", "one")
    thesis = desk.put("thesis.docx", "mine")
    desk.set_up("back up my essay")
    index = next(desk.stick.glob("*/*/index.json"))
    if os.name != "nt":
        index.with_name("index.new").symlink_to(thesis)
    d = json.loads(index.read_text())
    r = d["files"][str(essay)]
    d["files"] |= {"\\\\server\\share\\a.docx": r, str(desk.docs / "b.docx"): {**r, "at": 1e999}, str(desk.docs / "c.docx"): {**r, "at": -9e9}}
    index.write_text(json.dumps(d))
    desk.b.kept["of"] = ""
    desk.put("essay.docx", "two", old=300)
    assert desk.b.run().copied == 1 and thesis.read_text() == "mine" and list(desk.b.kept["files"]) == [str(essay)]


def test_saving_battery_copies_nothing_but_still_notices(desk, monkeypatch):
    desk.put("essay.docx", "one")
    monkeypatch.setattr(fs, "saving_power", lambda: True)
    assert desk.set_up("back up my essay").copied == 0 and len(desk.b.kept["behind"]) == 1
    assert desk.b.run(asked=True).copied == 1 and not desk.b.kept["behind"]


def test_a_copy_that_cannot_take_its_name_leaves_the_old_one(tmp_path, monkeypatch):
    (tmp_path / "stick").mkdir()
    source = tmp_path / "essay.txt"
    source.write_bytes(b"one")
    shelf, _ = Shelf.at(tmp_path / "stick", "PC", tmp_path)
    r = shelf.keep(source, "essay.txt", None, NOW)
    source.write_bytes(b"two")
    real = os.replace

    def held(a, b):
        if str(a).endswith(".part"):
            raise PermissionError("held")
        real(a, b)
    monkeypatch.setattr(os, "replace", held)
    # Exercise the same failure for exclusive publication, including systems without os.replace here.
    from jarvis import file_io
    claim = file_io.claim

    def held_claim(a, b):
        if str(a).endswith(".part"):
            raise PermissionError("held")
        claim(a, b)

    monkeypatch.setattr(file_io, "claim", held_claim)
    with pytest.raises(PermissionError):
        shelf.keep(source, "essay.txt", r, NOW)
    assert shelf.sound(r) and not [f for f in shelf.older.rglob("*") if f.is_file()]


def test_nothing_is_copied_before_a_yes(desk):
    desk.put("essay.docx", "one")
    asked = desk.say("back up my essay")
    assert "the drive SANDISK" in asked and not list(desk.stick.iterdir())
    assert "Very well" in desk.say("no")
    desk.b.run()
    assert not list(desk.stick.iterdir()) and desk.b.kept["offers"] == OFFERS


def test_a_file_is_kept_checked_and_got_back(desk):
    essay = desk.put("essay.docx", "one")
    desk.put("shopping.docx", "milk")
    desk.say("back up my essay")
    assert "second copy of essay.docx" in desk.say("yes")
    assert desk.b.run().copied == 1
    assert desk.copy().read_text() == "one" and not list(desk.stick.rglob("shopping.docx"))
    assert "Yes, sir. essay.docx has a second copy in the drive SANDISK" in desk.say("is my essay backed up?")
    essay = desk.put("essay.docx", "two", old=300)
    assert "Only an older one" in desk.say("is my essay backed up?")
    desk.b.run()
    essay.unlink()
    assert "essay.docx is back in Documents" in desk.say("I lost my essay")
    assert essay.read_text() == "two"
    desk.say("undo that")
    assert not essay.exists()
    assert desk.copy().read_text() == "two"  # it being gone never takes the copy
    desk.b.run()
    assert desk.copy().read_text() == "two"


def test_ias_are_kept_without_being_named_and_a_friends_is_not(desk, monkeypatch):
    mine, theirs = desk.put("Mhd - Physics IA V2.docx", "beam"), desk.put("Omar - Physics IA.docx", "pendulum")
    monkeypatch.setattr("jarvis.backups.drafts", lambda brain, listed: [(mine, "IA")])
    assert "No, sir" in desk.say("are my IAs backed up?")
    assert desk.set_up().copied == 1
    assert desk.copy(mine.name) and not list(desk.stick.rglob(theirs.name))
    assert desk.say("are my IAs backed up?").startswith("Yes, sir")
    desk.say("stop backing up my IAs")
    assert not desk.b.wanted()
    desk.say("undo that")
    assert list(desk.b.wanted()) == [mine]


def test_a_folder_and_what_is_left_out_of_it(desk):
    physics = desk.docs / "Physics"
    for n in "ab":
        desk.put(f"{n}.txt", n, physics)
    desk.put("c.txt", "c", physics / "node_modules")
    desk.put(".secret", "x", physics)
    desk.set_up("back up my Physics folder")
    assert {p.name for p in desk.b.wanted()} == {"a.txt", "b.txt"}
    assert desk.b.kept["files"].keys() == {str(physics / "a.txt"), str(physics / "b.txt")}
    desk.b._leave_out(types.SimpleNamespace(path=physics / "b.txt"))
    assert {p.name for p in desk.b.wanted()} == {"a.txt"}
    (physics / "b.txt").unlink()
    assert desk.b.gone() == [str(physics / "b.txt")]  # a.txt has the same time and size, and isn't it
    (physics / "a.txt").rename(desk.docs / "moved.txt")
    assert str(physics / "a.txt") not in desk.b.gone()
    (desk.docs / "moved.txt").unlink()
    shutil.rmtree(physics)
    asked = desk.say("get back my Physics folder from the backup")
    assert "a.txt and b.txt are gone" in asked
    assert "2 files are back" in desk.say("yes") and (physics / "a.txt").read_text() == "a"
    desk.say("undo that")
    assert not (physics / "a.txt").exists()


def test_a_stick_that_is_out_or_has_another_letter(desk, tmp_path):
    desk.put("essay.docx", "one")
    desk.set_up("back up my essay")
    away = tmp_path / "drawer"
    desk.stick.rename(away)
    desk.places = []
    desk.put("essay.docx", "two", old=300)
    assert not desk.b.run().there
    assert "the drive SANDISK, which I can't see now" in desk.say("are my files backed up?")
    desk.stick = tmp_path / "other letter"
    away.rename(desk.stick)
    desk.places = [Place("drive", "the drive SANDISK", desk.stick)]
    assert desk.b.run().copied == 1 and desk.copy().read_text() == "two"
    # Another stick in its place isn't written to.
    shutil.rmtree(desk.stick)
    desk.stick.mkdir()
    desk.put("essay.docx", "three", old=200)
    assert not desk.b.run().there and not list(desk.stick.iterdir())


def test_the_same_disk_is_never_called_a_second_copy(desk, monkeypatch):
    desk.put("essay.docx", "one")
    monkeypatch.setattr("jarvis.backup_places.same_disk", lambda a, b: True)
    out = desk.set_up("back up my essay")
    assert out.copied == 0 and out.left and "No, sir" in desk.say("is my essay backed up?")


def test_a_cloud_drive_is_only_believed_once_it_has_uploaded(desk):
    desk.places = [Place("cloud", "OneDrive", desk.cloud)]
    desk.put("essay.docx", "one")
    assert "takes it off this computer" in desk.say("back up my essay")
    desk.say("yes")
    desk.b.run()
    assert "can't see from here" in desk.say("is my essay backed up?")
    desk.up["all"] = False
    assert "hasn't been uploaded" in desk.say("is my essay backed up?")
    desk.at += timedelta(days=3)
    assert "hasn't uploaded essay" in desk.b._late()
    desk.up["all"] = True
    assert desk.say("is my essay backed up?").startswith("Yes") and not desk.b._late()
    # What is in that folder already isn't put there twice.
    desk.put("report.docx", "x", desk.cloud)
    desk.say("back up my report")
    desk.b.run()
    assert not list(desk.cloud.glob(f"{BACKUP_FOLDER}/**/report.docx"))


def test_his_copies_are_not_found_as_files(desk):
    desk.places = [Place("cloud", "OneDrive", desk.cloud)]
    desk.put("essay.docx", "one")
    desk.set_up("back up my essay")
    assert [f.path for f in desk.brain.files.index.files(fresh=True) if f.name == "essay.docx"] == [str(desk.docs / "essay.docx")]


def test_another_place_and_back(desk):
    desk.put("essay.docx", "one")
    desk.set_up("back up my essay")
    desk.places.append(Place("cloud", "OneDrive", desk.cloud))
    assert "Shall I change to that?" in desk.say("keep my backups on OneDrive")
    desk.say("yes")
    desk.b.run()
    assert desk.copy(of=desk.cloud).read_text() == "one"
    desk.say("undo that")
    desk.b.run()
    assert desk.b.kept["place"]["kind"] == "drive" and desk.b.kept["of"] == desk.b.kept["place"]["id"]
    assert len(list(desk.stick.rglob("essay*.docx"))) == 1
    assert "can't keep second copies on another computer" in desk.say("keep my backups on my Mac")


def test_a_new_computer_gets_a_file_from_the_old_ones_backup(desk, tmp_path):
    old = tmp_path / "old"
    old.mkdir()
    essay = old / "essay.docx"
    essay.write_bytes(b"from the old one")
    shelf, _ = Shelf.at(desk.stick, "Old PC", old)
    r = shelf.keep(essay, "AppData/Startup/essay.docx", None, NOW)
    shelf.write({str(desk.home / "AppData" / "Startup" / "essay.docx"): r}, "Old PC", old)
    said = desk.say("get back my essay from the backup")
    assert "the backup of Old PC" in said and (desk.docs / "From my backup" / "essay.docx").read_bytes() == b"from the old one"
    assert not (desk.home / "AppData").exists()  # where the stick says it belongs isn't followed


def test_too_much_is_refused(desk):
    desk.put("film.txt", "x" * 5000, desk.docs / "Films")
    desk.set_up()
    desk.b.most = 4000
    assert "too much for me" in desk.say("back up my Films folder") and not desk.b.kept["chosen"]
    desk.put("essay.docx", "x" * 5000)
    desk.say("back up my essay")
    assert desk.b.run().left


def test_a_copy_gone_bad_is_made_again(desk):
    desk.put("essay.docx", "one")
    desk.set_up("back up my essay")
    desk.copy().write_text("0ne")
    assert "damaged" in desk.say("is my essay backed up?")
    desk.at += timedelta(days=40)
    desk.b.run()
    desk.b.run()
    assert desk.copy().read_text() == "one"


def test_a_game_or_a_change_of_mind_stops_it(desk):
    desk.put("essay.docx", "one")
    desk.set_up("back up my essay")
    desk.brain.gaming = types.SimpleNamespace(playing="Elden Ring")
    with pytest.raises(fs.Paused):
        desk.b.run()


# ---------- by himself ----------
def heard(desk, answer=True):
    said = []

    def offer(text, ask):
        said.append(text)
        if answer and ask:
            ask()
        return answer
    desk.b.free, desk.b.offer = lambda: True, offer
    return said


def test_he_offers_twice_at_most_and_never_after_a_no(desk, monkeypatch):
    ia = desk.put("Mhd - Physics IA V2.docx", "beam")
    monkeypatch.setattr("jarvis.backups.drafts", lambda brain, listed: [(ia, "IA")])
    said = heard(desk)
    desk.b.run()
    desk.b.speak_up()
    assert not said  # it was only just noticed
    desk.at += timedelta(days=1)
    desk.b.speak_up()
    assert said == ["Your Physics IA is only on this computer, sir. I can keep a second copy on the drive SANDISK, whenever it's plugged in. Shall I?"]
    desk.b.speak_up()
    desk.at += timedelta(days=15)
    desk.b.speak_up()
    assert len(said) == 2
    desk.at += timedelta(days=15)
    desk.b.speak_up()
    assert len(said) == 2


def test_a_no_to_the_offer_is_the_last_word(desk, monkeypatch):
    ia = desk.put("Mhd - Physics IA V2.docx", "beam")
    monkeypatch.setattr("jarvis.backups.drafts", lambda brain, listed: [(ia, "IA")])
    said = heard(desk)
    desk.b.run()
    desk.at += timedelta(days=1)
    desk.b.speak_up()
    desk.say("no thanks")
    desk.at += timedelta(days=30)
    desk.b.speak_up()
    assert len(said) == 1


def test_he_warns_when_changes_have_no_copy(desk):
    desk.put("essay.docx", "one")
    desk.set_up("back up my essay")
    said = heard(desk)
    places, desk.places = desk.places, []
    root = Path(desk.b.kept["place"]["root"])
    root.rename(root.with_name("drawer"))
    desk.at += timedelta(hours=1)
    desk.put("essay.docx", "two", old=300)
    desk.b.run()
    desk.at += timedelta(days=6)
    desk.b.speak_up()
    assert not said
    desk.at += timedelta(days=2)
    desk.b.speak_up()
    assert len(said) == 1 and "changes since 26 December 2026 have no second copy" in said[0].replace("Essay", "essay") and "plug it in" in said[0]
    desk.b.speak_up()
    assert len(said) == 1
    desk.at = desk.at.replace(hour=23, minute=30) + timedelta(days=10)
    desk.b.speak_up()
    assert len(said) == 1  # it is night


def test_what_he_backs_up_survives_a_restart_and_a_damaged_file(desk):
    desk.put("essay.docx", "one")
    desk.set_up("back up my essay")
    again = Backups(desk.brain, now=lambda: desk.at, places=lambda: desk.places)
    assert again.kept == desk.b.kept and not again.run().copied
    desk.b.path.write_text("{broken")
    assert Backups(desk.brain, now=lambda: desk.at).kept["place"] is None


def test_someone_elses_voice_and_the_phone(desk):
    desk.put("essay.docx", "one")
    desk.brain.perhaps_not_me = True
    assert "not sure that was you" in desk.say("back up my files")
    desk.brain.perhaps_not_me = False
    desk.brain.away_speaker = object()
    assert "at this computer" in desk.b.handle("get back my essay from the backup")


def test_the_loop_reports_when_it_was_asked(desk):
    desk.put("essay.docx", "one")
    desk.set_up()
    desk.say("back up my essay")
    lines = []
    desk.b.ready = lambda finish: (lines.append(finish()), desk.b.close())
    desk.b._loop()
    assert lines == ["I've copied 1 file to the drive SANDISK."]


def test_same_disk_is_the_safe_answer_when_it_cannot_be_told(tmp_path):
    assert where.same_disk(tmp_path, tmp_path) and where.same_disk(tmp_path / "gone", tmp_path)


def test_damaged_local_backup_records_do_not_stop_the_next_copy(desk):
    desk.put("essay.docx", "one")
    desk.set_up("back up my essay")
    desk.b.kept["files"]["lost.txt"] = {"older": [None]}
    desk.b._save()
    desk.put("essay.docx", "second")
    again = Backups(desk.brain, now=lambda: desk.at, places=lambda: desk.places)
    assert again.run().copied == 1
    assert desk.copy().read_text() == "second"


def test_incomplete_backup_destination_needs_a_new_choice(desk):
    desk.b.kept.update(place={"kind": "cloud"}, chosen={"essay.docx": None})
    desk.b._save()
    again = Backups(desk.brain, now=lambda: desk.at, places=lambda: [])
    assert not again.kept["place"] and not again.wanted()


@pytest.mark.parametrize("race", ["current", "older"])
def test_backup_publication_and_rollback_never_replace_a_new_arrival(tmp_path, monkeypatch, race):
    from jarvis import file_io

    (tmp_path / "stick").mkdir()
    source = tmp_path / "essay.txt"
    source.write_bytes(b"one")
    shelf, _ = Shelf.at(tmp_path / "stick", "PC", tmp_path)
    first = shelf.keep(source, source.name, None, NOW)
    source.write_bytes(b"two")
    dest = shelf.files / source.name
    older = shelf.older / f"essay ({NOW:%Y-%m-%d %H%M%S}).txt"
    publish, make = file_io.publish, shelf._make

    def clash(part, path, **kw):
        dest.write_bytes(b"another program")
        return publish(part, path, **kw)

    def claimed(folder):
        make(folder)
        if folder == shelf.older:
            older.write_bytes(b"another program")

    if race == "current":
        monkeypatch.setattr(file_io, "publish", clash)
    else:
        monkeypatch.setattr(shelf, "_make", claimed)
    with pytest.raises(OSError):
        shelf.keep(source, source.name, first, NOW + timedelta(days=1))
    assert (dest if race == "current" else older).read_bytes() == b"another program"
    assert (older if race == "current" else dest).read_bytes() == b"one"
    assert source.read_bytes() == b"two"
