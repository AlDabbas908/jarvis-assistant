"""Updating himself, with real git repositories in a temporary folder and a tiny stand-in for the rest of Jarvis."""
import json
import os
import shutil
import subprocess
import sys
import types
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from jarvis import supervisor
from jarvis import updates as own
from jarvis.actions import Action, ActionRunner, Plan
from jarvis.supervisor import Supervisor, read
from jarvis.updates import Updates, _settings_kept, asked, make_updates, says_whose

HERE = Path(__file__).resolve().parent.parent
CONFIG = """user_name: sir
voice:
  speed: 1.0
  engine: kokoro
gta:
  playlist: ""
quiz:
  length: 5
"""
# What a version does when it is started: it writes down that it ran, says it is up, and asks for whatever is in ask.json.
STAND_IN = """
import json, os, sys, time
from pathlib import Path
import yaml
root = Path(__file__).resolve().parent.parent
VERSION = {version!r}
cfg = yaml.safe_load((root / "config.yaml").read_text(encoding="utf-8"))
{at_load}
def main():
    if "--check" in sys.argv:
        return
    updates = root / "workspace" / "updates"
    news = updates / "news.json"
    ran = dict(version=VERSION, config=cfg, argv=sys.argv[1:], news=json.loads(news.read_text(encoding="utf-8")) if news.exists() else None)
    news.unlink(missing_ok=True)
    with open(root / "workspace" / "ran.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps(ran) + "\\n")
    {at_start}
    (updates / "started").write_text("started")
    {once_up}
    ask = root / "workspace" / "ask.json"
    if ask.exists():
        os.replace(ask, updates / "request.json")
    (updates / "started").write_text("left")
"""


def git(root, *args):
    done = subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True, encoding="utf-8")
    assert done.returncode == 0, done.stderr
    return done.stdout.strip()


class World:
    """A GitHub of its own and a copy of Jarvis cloned from it."""

    def __init__(self, tmp: Path):
        self.hub, self.pc = tmp / "hub", tmp / "pc"
        (self.hub / "jarvis").mkdir(parents=True)
        git(tmp, "init", "-q", "-b", "main", str(self.hub))
        for who in (("user.name", "T"), ("user.email", "t@example.com"), ("commit.gpgsign", "false")):
            git(self.hub, "config", *who)
        for name in ("supervisor", "off", "own_port", "release", "__main__"):
            shutil.copy(HERE / f"jarvis/{name}.py", self.hub / "jarvis")
        (self.hub / "jarvis/__init__.py").write_text("")
        (self.hub / ".gitignore").write_text("workspace/\n__pycache__/\nnotes.md\n")
        self.first = self.release("First version", {"config.yaml": CONFIG, "requirements.txt": "pyyaml>=6.0\n", "help.txt": "one\ntwo\nthree\n"}, version="1")
        git(tmp, "clone", "-q", str(self.hub), str(self.pc))
        (self.pc / "workspace").mkdir()
        (self.pc / "notes.md").write_text("- Ms Haddad\n")

    def release(self, title, files=(), version=None, body="", **does):
        for name, text in dict(files).items():
            path = self.hub / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.unlink(missing_ok=True) if text is None else path.write_text(text, encoding="utf-8")
        if version:
            code = STAND_IN.format(version=version, at_load=does.get("at_load", ""), at_start=does.get("at_start", "pass"), once_up=does.get("once_up", "pass"))
            (self.hub / "jarvis/main.py").write_text(code, encoding="utf-8")
        git(self.hub, "add", "-A")
        git(self.hub, "commit", "-q", "--allow-empty", "-m", title, *(["-m", body] if body else []))
        return git(self.hub, "rev-parse", "HEAD")

    def checked(self, how, version):
        """What GitHub's own check leaves behind (check.yml): how is passed or failed."""
        git(self.hub, "update-ref", f"refs/checks/{how}", version)

    def edit(self, old, new, name="config.yaml"):
        path = self.pc / name
        path.write_text(path.read_text(encoding="utf-8").replace(old, new), encoding="utf-8")

    def updates(self, **kw):
        return Updates(self.pc, url=str(self.hub), kept=lambda: True, **kw)

    def ask(self, kind, **kw):
        """Have the running Jarvis be asked, then close for it."""
        u = self.updates(**kw)
        said, _ = u.answer(kind)
        if u.job:
            u.leave()
            os.replace(self.pc / "workspace/updates/request.json", self.pc / "workspace/ask.json")
        return said

    def run(self, monkeypatch, *argv, start=30, settle=0.4):
        monkeypatch.chdir(self.pc)
        monkeypatch.delenv("PYTHONPATH", raising=False)
        sup = Supervisor(list(argv), root=self.pc, start_seconds=start, settle_seconds=settle, tick=0.02)
        code = sup.run()
        return code, self.ran()

    def ran(self):
        path = self.pc / "workspace/ran.jsonl"
        out = [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines()] if path.exists() else []
        path.unlink(missing_ok=True)
        return out

    @property
    def state(self):
        return read(self.pc / "workspace/updates/state.json")

    @property
    def head(self):
        return git(self.pc, "rev-parse", "HEAD")


@pytest.fixture
def world(tmp_path):
    return World(tmp_path)


# ---------- what was asked ----------
@pytest.mark.parametrize("said,kind", [
    ("Update yourself.", "update"), ("Hey Jarvis, can you update yourself please?", "update"), ("update Jarvis", "update"), ("Get the latest version of yourself", "update"),
    ("install the update", "update"), ("Upgrade yourself to the latest version", "update"), ("update yourself now", "update"),
    ("Is there an update?", "check"), ("Is there a new version of you?", "check"), ("check for updates", "check"), ("are you up to date", "check"),
    ("do you have any updates", "check"), ("Are there any updates for you?", "check"),
    ("Go back to the last version", "back"), ("go back to the previous version of yourself", "back"), ("undo the update", "back"), ("roll back the last update", "back"),
    ("Jarvis, go back to your old version", "back"),
    ("What's new in this version?", "new"), ("what's new with you", "new"), ("what changed in the last update", "new"), ("What version are you on?", "new")])
def test_understands(said, kind):
    assert asked(said) == kind


@pytest.mark.parametrize("said", [
    "update my calendar", "update Windows", "is there an update on my physics IA", "what's new", "update me on the news", "update Spotify", "what's new in Minecraft",
    "any updates on the Jarvis project?", "ask the Jarvis project for an update", "go back", "install GTA", "tell me when there's an update", "how do I update Python",
    "update the essay to the latest version", "undo that", "go back to the last song"])
def test_leaves_other_things_alone(said):
    assert asked(said) is None


def test_an_email_has_versions_too():
    assert not says_whose("go back to the last version") and says_whose("go back to your last version") and says_whose("undo the update")


# ---------- looking ----------
def test_nothing_new(world):
    said, offer = world.updates().answer("check")
    assert "I'm up to date, sir. This is the version from today at" in said and not offer


def test_an_update_is_offered_and_described(world):
    world.release("Keep trips: dates and a packing list (#74)")
    world.release("Merge pull request #73 from someone/a-branch", body="Keep going when something breaks\n\nCo-Authored-By: X <x@y.z>")
    u = world.updates()
    said, offer = u.answer("check")
    assert said == ("There is, sir: 2 changes. What's new: keep going when something breaks; keep trips: dates and a packing list. "
                    "Shall I update? I'd be gone for a minute or so.")
    assert offer == "update" and u.job is None and world.head == world.first
    assert u.card["text"] == "- Keep going when something breaks\n- Keep trips: dates and a packing list"


def test_a_model_puts_it_in_plain_words_once(world):
    world.release("Set COM up on every thread", body="So he can move sound.\n\nClaude-Session: https://example.com/secret")
    asks = []
    u = world.updates(ask=lambda p: asks.append(p) or "I can now move sound\nfrom **anywhere**.")
    assert "1 change. I can now move sound from anywhere. Shall I" in u.answer("check")[0]
    assert "I'll be back in a minute" in u.answer("update")[0] and u.job["says"] == "I can now move sound from anywhere."
    assert len(asks) == 1 and "So he can move sound." in asks[0] and "secret" not in asks[0]


def test_the_titles_do_when_no_model_answers(world):
    world.release("Learn names")

    def broken(prompt):
        raise RuntimeError("limit")
    assert "What's new: learn names." in world.updates(ask=broken).answer("check")[0]


def test_only_a_clear_request_updates(world):
    world.release("Better")
    u = world.updates()
    assert u.answer("update", sure=False)[1] == "update" and u.job is None
    assert u.answer("update")[1] == "" and u.job["do"] == "update"


# ---------- only versions that passed GitHub's check ----------
def test_one_that_failed_its_check_is_never_taken(world):
    world.checked("passed", world.first)
    world.checked("failed", world.release("Broken"))
    u = world.updates(now=lambda: datetime.now() + timedelta(days=3))
    for kind in ("check", "update"):
        said, offer = u.answer(kind)
        assert "didn't pass its check" in said and "I've left it alone" in said and not offer and u.job is None


def test_the_newest_that_passed_is_taken_instead(world):
    good = world.release("Keep trips")
    world.checked("passed", good)
    world.checked("failed", world.release("Broken"))
    u = world.updates()
    said, offer = u.answer("check")
    assert "There is, sir: 1 change. What's new: keep trips." in said and "didn't pass its check" in said and offer == "update"
    said, _ = u.answer("update")
    assert u.job["to"] == good and "Updating now, sir: 1 change." in said


def test_one_still_being_checked_is_waited_for(world):
    world.checked("passed", world.first)
    world.release("Just merged")
    u = world.updates()
    said, offer = u.answer("update")
    assert "still being checked" in said and not offer and u.job is None


def test_one_that_was_never_checked_is_tried_here(world):
    """GitHub's free minutes can run out, and he must not be stuck on one version until next month."""
    world.checked("passed", world.first)
    new = world.release("Nobody looked")
    u = world.updates(now=lambda: datetime.now() + timedelta(hours=2))
    said, _ = u.answer("update")
    assert u.job["to"] == new and "wasn't checked" in said and "put this one back" in said


@pytest.mark.parametrize("title, body", [("Files in WhatsApp (#425) [skip ci]", ""), ("Files in WhatsApp (#425)", "Tried in the cloud. [no ci]")])
def test_one_github_was_told_not_to_check_is_taken_at_once(world, title, body):
    world.checked("passed", world.first)
    new = world.release(title, body=body)
    u = world.updates()
    assert u.newer().id == new
    said, _ = u.answer("update")
    assert u.job["to"] == new and "wasn't checked" in said and "put this one back" in said
    assert u.job["says"] == "What's new: files in WhatsApp."  # neither the number nor the mark is read out


def test_a_merge_just_now_does_not_hold_back_the_one_before_it(world):
    world.checked("passed", world.first)
    ready = world.release("Keep trips [skip ci]")
    world.release("Just merged")
    u = world.updates()
    said, _ = u.answer("update")
    assert u.job["to"] == ready and "Updating now, sir: 1 change." in said and "even newer one, but it is still being checked" in said


def test_nothing_older_than_a_failed_one_is_tried_unchecked(world):
    world.checked("passed", world.first)
    world.release("Maybe what broke it [skip ci]")
    world.checked("failed", world.release("Broken"))
    world.release("Just merged")
    u = world.updates()
    said, offer = u.answer("update")
    assert "follows one that didn't pass" in said and not offer and u.job is None


def test_one_built_on_a_failed_one_is_not_taken_at_once(world):
    world.checked("passed", world.first)
    world.checked("failed", world.release("Broken"))
    new = world.release("Something else [skip ci]")
    said, offer = world.updates().answer("update")
    assert "follows one that didn't pass" in said and not offer
    u = world.updates(now=lambda: datetime.now() + timedelta(hours=2))
    u.answer("update")
    assert u.job["to"] == new
    world.checked("passed", world.release("Put right"))  # and once one after it passed, it no longer matters
    newer = world.release("One more [skip ci]")
    u = world.updates()
    u.answer("update")
    assert u.job["to"] == newer


def test_he_never_leaves_what_he_has_for_a_side_road(world):
    """This copy is on a branch that was merged a moment ago: the main line before that merge doesn't hold it."""
    world.checked("passed", world.first)
    git(world.hub, "checkout", "-q", "-b", "side")
    world.release("On the side", {"side.txt": "1\n"})
    git(world.pc, "pull", "-q", "origin", "side")
    git(world.hub, "checkout", "-q", "main")
    world.release("On main [skip ci]", {"other.txt": "1\n"})
    git(world.hub, "merge", "-q", "--no-ff", "-m", "Join the side", "side")
    u = world.updates()
    said, _ = u.answer("update")
    assert "still being checked" in said and u.job is None


def test_a_version_ahead_of_the_checked_one_stays(world):
    """Put on the PC by hand before its check was done."""
    world.checked("passed", world.first)
    world.release("Two")
    git(world.pc, "pull", "-q")
    assert "I'm up to date" in world.updates().answer("update")[0]


def test_a_check_from_somewhere_else_says_nothing(world):
    new = world.release("Two")
    git(world.hub, "checkout", "-q", "--orphan", "other")
    world.checked("passed", world.release("Not on main"))
    git(world.hub, "checkout", "-q", "main")
    u = world.updates(now=lambda: datetime.now() + timedelta(hours=2))
    u.answer("update")
    assert u.job["to"] == new


def test_when_it_cannot(world, monkeypatch):
    world.release("Better")
    u = world.updates()
    u.kept = lambda: False
    assert "Close me and open me from my shortcut" in u.answer("update")[0] and not u.job
    u = world.updates()
    u.url = str(world.hub / "nowhere")
    assert "GitHub" in u.answer("check")[0]
    git(world.pc, "checkout", "-q", "-b", "mine")
    assert "branch called mine" in world.updates().answer("update")[0]
    git(world.pc, "checkout", "-q", "main")
    git(world.pc, "-c", "user.name=T", "-c", "user.email=t@example.com", "commit", "-q", "--allow-empty", "-m", "his own")
    assert "aren't on GitHub" in world.updates().answer("update")[0]
    shutil.rmtree(world.pc / ".git", ignore_errors=True)
    assert "wasn't downloaded with Git" in world.updates().answer("check")[0]


# ---------- the whole round ----------
def test_updates_keeps_settings_and_files_and_says_what_is_new(world, monkeypatch):
    world.edit('playlist: ""', "playlist: tst3")
    (world.pc / "help.txt").write_text("ONE of his own\ntwo\nthree\n")
    (world.pc / "his.txt").write_text("his")
    new = world.release("Trips", {"config.yaml": CONFIG.replace("length: 5", "length: 8") + "trips:\n  enabled: true\n", "help.txt": "one\ntwo\nthree\nfour\n",
                                  "jarvis/trips.py": "x = 1\n"}, version="2")
    assert "Updating now, sir: 1 change." in world.ask("update")
    code, ran = world.run(monkeypatch, "--mode", "text")
    assert code == 0 and [r["version"] for r in ran] == ["1", "2"] and world.head == new
    assert ran[1]["argv"] == ["--mode", "text"]
    c = ran[1]["config"]
    assert c["gta"]["playlist"] == "tst3" and c["quiz"]["length"] == 8 and c["trips"]["enabled"]
    assert ran[1]["news"]["kind"] == "updated" and ran[1]["news"]["says"] == "What's new: trips."
    assert (world.pc / "help.txt").read_text() == "ONE of his own\ntwo\nthree\nfour\n"
    assert (world.pc / "his.txt").read_text() == "his" and (world.pc / "notes.md").read_text() == "- Ms Haddad\n"
    assert world.state["step"] is None and len(world.state["versions"]) == 1


def test_a_setting_of_his_for_something_taken_out_does_not_stop_the_update(world, monkeypatch):
    world.edit('playlist: ""', "playlist: tst3")
    new = world.release("Gone", {"config.yaml": CONFIG.replace('gta:\n  playlist: ""\n', "")}, version="2")
    world.ask("update")
    code, ran = world.run(monkeypatch, "--mode", "text")
    assert code == 0 and [r["version"] for r in ran] == ["1", "2"] and world.head == new
    assert ran[1]["config"]["quiz"]["length"] == 5 and ran[1]["news"]["kind"] == "updated"


def test_there_and_back_leaves_every_byte(world, monkeypatch):
    path = world.pc / "config.yaml"
    path.write_bytes(CONFIG.replace('playlist: ""', "playlist: tst3").replace("\n", "\r\n").encode())
    before = path.read_bytes()
    world.release("Two", {"config.yaml": CONFIG.replace("speed: 1.0", "speed: 1.2"), "new.txt": "new"}, version="2")
    world.ask("update")
    world.run(monkeypatch)
    assert b"speed: 1.2\r\n" in path.read_bytes() and b"tst3" in path.read_bytes()
    assert "Going back to the version from today at" in world.ask("back")
    _, ran = world.run(monkeypatch)
    assert [r["version"] for r in ran] == ["2", "1"] and ran[1]["news"]["kind"] == "back"
    assert world.head == world.first and path.read_bytes() == before and not (world.pc / "new.txt").exists()
    assert "don't have an earlier version" in world.ask("back")
    assert "Shall I update?" in world.updates().answer("check")[0]  # and forward again when he likes


def test_a_setting_changed_since_the_update_survives_going_back(world, monkeypatch):
    world.edit('playlist: ""', "playlist: tst3")
    world.release("Two", {"config.yaml": CONFIG + "trips:\n  enabled: true\n"}, version="2")
    world.ask("update")
    world.run(monkeypatch)
    world.edit("speed: 1.0", "speed: 1.3")
    world.ask("back")
    _, ran = world.run(monkeypatch)
    c = ran[1]["config"]
    assert c["voice"]["speed"] == 1.3 and c["gta"]["playlist"] == "tst3" and "trips" not in c


@pytest.mark.parametrize("does,why", [
    ({"at_load": "import a_package_nobody_has"}, "a_package_nobody_has"), ({"at_load": "this is not Python"}, "didn't load"),
    ({"at_start": "raise RuntimeError('no voice')"}, "closed while starting"), ({"once_up": "os._exit(3)"}, "straight after"),
    ({"at_start": "time.sleep(60)"}, "didn't finish starting")])
def test_a_broken_version_is_undone(world, monkeypatch, does, why):
    world.edit('playlist: ""', "playlist: tst3")
    before = (world.pc / "config.yaml").read_bytes()
    bad = world.release("Broken", {"config.yaml": CONFIG.replace("length: 5", "length: 8")}, version="2", **does)
    world.ask("update")
    code, ran = world.run(monkeypatch, start=3)
    assert code == 0 and ran[-1]["version"] == "1" and world.head == world.first
    assert ran[-1]["news"]["kind"] == "failed" and why in ran[-1]["news"]["why"] and "stuck" not in ran[-1]["news"]
    assert (world.pc / "config.yaml").read_bytes() == before and not world.state.get("versions")
    said, offer = world.updates().answer("check")
    assert world.state["bad"] == bad and "wouldn't start here" in said and not offer
    fixed = world.release("Fixed", version="3")
    world.ask("update")
    _, ran = world.run(monkeypatch)
    assert ran[-1]["version"] == "3" and world.head == fixed


def test_a_broken_supervisor_is_caught_before_it_is_needed(world, monkeypatch):
    world.release("Broken", {"jarvis/__main__.py": "raise SystemExit('oh no')\n"}, version="2")
    world.ask("update")
    _, ran = world.run(monkeypatch)
    assert ran[-1]["version"] == "1" and "oh no" in ran[-1]["news"]["why"]


@pytest.mark.parametrize("step,tries,ends", [("switching", 0, "1"), ("trying", 1, "2"), ("trying", 2, "1")])
def test_a_power_cut_halfway(world, monkeypatch, step, tries, ends):
    world.edit('playlist: ""', "playlist: tst3")
    new = world.release("Two", {"config.yaml": CONFIG + "trips: {}\n"}, version="2")
    u = world.updates()
    u.answer("update")
    git(world.pc, "reset", "-q", "--hard", new)  # as far as it got: his settings aren't back yet
    if step == "trying":
        shutil.copy(world.pc / "workspace/updates/next/config.yaml", world.pc)
    supervisor.write(world.pc / "workspace/updates/state.json", {"step": step, "job": u.job, "tries": tries})
    _, ran = world.run(monkeypatch)
    assert [r["version"] for r in ran] == [ends] and ran[0]["config"]["gta"]["playlist"] == "tst3" and world.state["step"] is None


# ---------- the user's own changes ----------
def test_his_setting_wins_where_both_changed_it(world, monkeypatch):
    world.edit("speed: 1.0", "speed: 1.4")
    world.release("Two", {"config.yaml": CONFIG.replace("speed: 1.0", "speed: 1.1")}, version="2")
    world.ask("update")
    assert world.run(monkeypatch)[1][-1]["config"]["voice"] == {"speed": 1.4, "engine": "kokoro"}


def test_both_adding_at_the_same_place_keeps_both(world, monkeypatch):
    with open(world.pc / "config.yaml", "a") as f:
        f.write("sound:\n  speaker: JBL\n")
    world.release("Two", {"config.yaml": CONFIG + "trips:\n  enabled: true\n"}, version="2")
    world.ask("update")
    c = world.run(monkeypatch)[1][-1]["config"]
    assert c["sound"] == {"speaker": "JBL"} and c["trips"] == {"enabled": True}


def test_a_setting_there_twice_is_not_called_kept():
    base = b"a: 1\n"
    assert not _settings_kept(b"a: 2\na: 3\n", b"a: 2\n", base, b"a: 3\n", strict=False)
    assert _settings_kept(b"a: 2\nb: 1\n", b"a: 2\n", base, b"a: 1\nb: 1\n", strict=True)
    assert not _settings_kept(b"a: 2\n", b"a: 2\n", base, b"a: 1\nb: 1\n", strict=True)


def test_other_files_that_clash_stop_it(world):
    (world.pc / "help.txt").write_text("mine\ntwo\nthree\n")
    world.release("Two", {"help.txt": "yours\ntwo\nthree\n"})
    u = world.updates()
    assert "Help.txt has been edited" in u.answer("update")[0] and not u.job and (world.pc / "help.txt").read_text().startswith("mine")
    world.edit("mine", "one", "help.txt")
    (world.pc / "extra.txt").write_text("my own")
    world.release("Three", {"extra.txt": "yours"})
    assert "Extra.txt" in u.answer("update")[0] and not u.job


# ---------- packages ----------
def test_only_new_packages_that_are_missing(world):
    world.release("Two", {"requirements.txt": "pyyaml>=6.0\n# for PDFs\nno-such-pkg-x>=1  # why\nnumpy>=1.0\npywin32>=306; sys_platform == 'nowhere'\n"})
    u = world.updates()
    u.answer("update")
    assert u.job["install"] == ["no-such-pkg-x>=1"]


def test_the_graphics_card_runtime_is_left_alone(tmp_path, monkeypatch):
    s = Supervisor([], root=tmp_path)
    calls = []

    def pip(*args):
        calls.append(args)
        return json.dumps({"install": [{"metadata": {"name": n, "version": v}} for n, v in (("newthing", "2.0"), ("onnxruntime", "1.26.0"), ("Old_Dep", "3.0"))]})
    monkeypatch.setattr(s, "_pip", pip)
    monkeypatch.setattr(s, "_installed", lambda: {"onnxruntime-gpu": "1.26.0", "old-dep": "2.5"})
    assert s._install(["newthing>=2"], {}) == ["Old_Dep==2.5"]
    assert calls[1] == ("install", "--quiet", "--no-deps", "newthing==2.0", "Old_Dep==3.0")


def test_a_failed_install_changes_nothing(world, monkeypatch):
    world.release("Two", {"requirements.txt": "pyyaml>=6.0\nno-such-pkg-x>=1\n"}, version="2")
    world.ask("update")

    def pip(self, *args):
        raise supervisor.Failed("What it needs couldn't be installed: offline")
    monkeypatch.setattr(Supervisor, "_pip", pip)
    _, ran = world.run(monkeypatch)
    assert ran[-1]["version"] == "1" and "offline" in ran[-1]["news"]["why"] and world.head == world.first


# ---------- what he says ----------
def test_news_is_told_once(world):
    u = world.updates()
    at = world.pc / "workspace/updates/news.json"
    supervisor.write(at, {"kind": "updated", "to": world.first, "says": "I can now keep trips.", "card": {"title": "t", "text": "x"}})
    assert u.news() == ("The update went well, sir. I can now keep trips.", {"title": "t", "text": "x"}) and u.news() == ("", None)
    assert u.answer("new")[0].endswith("I can now keep trips.") and u.card["title"] == "t"
    supervisor.write(at, {"kind": "failed", "do": "update", "why": "It didn't load: boom"})
    said, card = u.news()
    assert "I've put this one back. Your settings are as they were." in said and "boom" in card["text"]


class FakeUpdates:
    name, card = "Jarvis", {"title": "What's new in me", "text": "- x"}

    def __init__(self):
        self.calls, self.job = [], None

    def answer(self, kind, sure=True):
        self.calls.append((kind, sure))
        if kind == "update" and sure:
            self.job = {"do": "update"}
            return "Updating now.", ""
        return "There is. Shall I update? I'd be gone for a minute or so.", "update"


def runner():
    r = ActionRunner(types.SimpleNamespace(), None, settle_seconds=0)
    r.updates = FakeUpdates()
    return r


def test_a_yes_updates():
    r = runner()
    r.heard = "is there an update"
    assert "Shall I update?" in r.run(Plan(actions=[Action("own_version", "check")])) and r.updates.job is None
    assert "Updating now." in r.answer_pending("yes please") and r.updates.job


def test_a_model_reading_it_that_way_only_offers():
    r = runner()
    r.heard = "you feel a bit old these days"
    r.run(Plan(actions=[Action("own_version", "update")]))
    assert r.updates.calls == [("update", False)] and r.awaiting() and not r.updates.job
    r.heard = "update yourself"
    r.run(Plan(actions=[Action("own_version", "update")]))
    assert r.updates.job


def test_going_back_straight_after_an_update(world):
    world.release("Two", version="2")
    u = world.updates()
    u.answer("update")
    git(world.pc, "fetch", "-q")
    git(world.pc, "reset", "-q", "--hard", u.job["to"])
    supervisor.write(world.pc / "workspace/updates/state.json", {"step": "trying", "tries": 1, "job": u.job})
    assert "Going back" in u.answer("back")[0] and u.job["to"] == world.first


def test_nothing_is_changed_without_a_copy_to_put_back(world, monkeypatch):
    world.edit('playlist: ""', "playlist: tst3")
    world.release("Two", version="2")
    world.ask("update")
    shutil.rmtree(world.pc / "workspace/updates/saved")
    _, ran = world.run(monkeypatch)
    assert ran[-1]["version"] == "1" and "nothing was changed" in ran[-1]["news"]["why"] and ran[-1]["config"]["gta"]["playlist"] == "tst3"


def test_asking_again_while_the_last_change_is_still_being_watched(world, monkeypatch):
    """Updated, then at once back, then a broken update: his settings come through all of it."""
    world.edit('playlist: ""', "playlist: tst3")
    before = (world.pc / "config.yaml").read_bytes()
    world.release("Two", {"config.yaml": CONFIG.replace("length: 5", "length: 8")}, version="2")
    monkeypatch.chdir(world.pc)
    sup = Supervisor([], root=world.pc, start_seconds=30, settle_seconds=30, tick=0.02)
    for kind in ("update", "back", "update"):
        if kind == "update" and world.state:
            world.release("Broken", version="3", at_start="raise RuntimeError()")
        u = world.updates()
        u.answer(kind)
        assert u.job, kind
        if sup.state.get("step") == "trying":
            sup._keep()  # he left when told to, with this already prepared
        u.leave()
        assert sup._change(read(sup.request_file))
    assert sup._try() is None and world.head == world.first and (world.pc / "config.yaml").read_bytes() == before


def test_goes_straight_to_his_own_hands():
    from jarvis.brain import Brain
    from jarvis.config import load_config

    r = runner()
    brain = Brain(load_config(), ask=lambda *a, **k: pytest.fail("no model needed"), actions=r, claude=None)
    for said in ("Update yourself, Jarvis.", "is there an update?", "What's new in this version?"):
        assert brain.instant(said) is None and brain.local_route(said).route == brain.route(said).route == "pc"
    brain.instant("update yourself")
    reply = brain.answer("update yourself", brain.local_route("update yourself"))
    assert reply.text == "Updating now." and r.updates.calls == [("update", True)]


def test_he_closes_after_saying_so(monkeypatch):
    import threading

    from jarvis import main as jmain

    monkeypatch.setattr(jmain, "_shutdown", threading.Event())
    left, log = [], types.SimpleNamespace(write=lambda *a, **k: None)
    brain = types.SimpleNamespace(actions=types.SimpleNamespace(updates=types.SimpleNamespace(job=None, leave=lambda: left.append(1))), log=log)
    jmain._change_version(brain, jmain.NullBus())
    assert not left and not jmain._shutdown.is_set()
    brain.actions.updates.job = {"do": "update"}
    jmain._change_version(brain, jmain.NullBus())
    assert left and jmain._shutdown.is_set()


def test_an_open_page_is_not_opened_again(monkeypatch):
    from jarvis import hud

    opened = []
    monkeypatch.setattr(hud, "open_app_window", opened.append)
    monkeypatch.setattr(hud, "BACK_SECONDS", 0.3)
    h = hud.Hud(types.SimpleNamespace(raw={}, routes={}, router={}, codex={}, path=Path), port=0)
    h._open_unless_back("url")
    assert opened == ["url"]
    h.bus.subscribe()
    h._open_unless_back("url")
    assert opened == ["url"] and h.bus.watched()


def test_settings():
    cfg = types.SimpleNamespace(raw={})
    assert make_updates(cfg).url == "https://github.com/AlDabbas908/jarvis-assistant"
    cfg.raw = {"updates": {"enabled": False}}
    assert make_updates(cfg) is None


def test_this_version_loads():
    done = subprocess.run([sys.executable, "-m", "jarvis", "--check"], capture_output=True, text=True, cwd=HERE)
    assert done.returncode == 0 and "Everything loads." in done.stdout, done.stderr
    assert own.check


def test_a_goodbye_is_no_error_and_a_crash_is(world, monkeypatch):
    """run_jarvis.bat keeps its window open after an error only."""
    (world.pc / "workspace/updates").mkdir()
    world.release("Told to close", version="2", once_up="(__import__('pathlib').Path('workspace/updates/started').write_text('left'), __import__('os')._exit(3))")
    git(world.pc, "pull", "-q")
    assert world.run(monkeypatch)[0] == 0
    world.release("Breaks", version="3", once_up="__import__('os')._exit(3)")
    git(world.pc, "pull", "-q")
    assert world.run(monkeypatch)[0] == 3


# ---------- one of him at a time ----------
@pytest.fixture
def two(world, monkeypatch):
    """start(): his icon is clicked. What it did is in .did."""
    did = []
    monkeypatch.setattr(supervisor, "ROOT", world.pc)
    monkeypatch.setattr(supervisor, "START_SECONDS", 0.5)
    monkeypatch.setattr(supervisor.time, "sleep", lambda s: None)
    monkeypatch.setattr(supervisor.Supervisor, "run", lambda self: did.append("started") or 0)
    monkeypatch.setattr(supervisor, "_show", lambda url, setup: did.append("shown"))
    monkeypatch.setattr(supervisor.signal, "signal", lambda *a: None)
    return types.SimpleNamespace(start=lambda *a: supervisor.main(list(a)), did=did, pc=world.pc)


@pytest.fixture
def open_already(two):
    """Another of him, started from the same folder."""
    code = "import sys\nfrom pathlib import Path\nfrom jarvis import supervisor\nprint(supervisor._alone(Path(sys.argv[1])), flush=True)\ninput()"
    p = subprocess.Popen([sys.executable, "-c", code, str(two.pc)], cwd=HERE, stdin=subprocess.PIPE, stdout=subprocess.PIPE)
    assert p.stdout.readline().strip() == b"True"
    yield lambda: p.communicate(b"\n")
    p.kill()
    p.wait()


@pytest.mark.parametrize("info, does", [({"state": "standby"}, "shown"), ({"page": "setup", "setup": True}, "shown"), (None, "started"), ({"state": "offline"}, "started")])
def test_his_icon_clicked_twice_opens_one_of_him(two, open_already, monkeypatch, info, does):
    monkeypatch.setattr(supervisor, "_page", lambda root: ("http://127.0.0.1:1/", info))
    assert two.start() == 0 and two.did == [does]  # one that has hung, with no page and no end, is not waited for for ever


def test_he_brings_up_his_window_when_opened_again(monkeypatch):
    from jarvis import config, hud

    opened = []
    monkeypatch.setattr(hud, "open_app_window", opened.append)
    his = hud.Hud(config.load_config(), weather=None, port=0)
    his.start(open_window=False)
    try:
        supervisor._show(his.url, False)
        assert opened == [his.url]
    finally:
        his.stop()


def test_one_that_has_closed_is_no_other(two, open_already, monkeypatch):
    monkeypatch.setattr(supervisor, "_page", lambda root: ("http://127.0.0.1:1/", {"state": "standby"}))
    open_already()
    two.start()
    assert two.did == ["started"]


@pytest.mark.parametrize("said", ["Okay, connect it then.", "yes please", "Sure, set it up", "connect my WhatsApp then", "go ahead"])
def test_what_he_said_would_connect_it_is_what_it_then_means(said):
    from jarvis.brain import Brain
    from jarvis.config import load_config

    r = runner()
    brain = Brain(load_config(), ask=lambda *a, **k: pytest.fail("no model needed"), actions=r, claude=None)
    assert brain._own_version(said) is None  # nothing was said about it
    brain.history.append(("check my WhatsApp", "Your WhatsApp isn't connected, sir. Say \"run your setup\" if you'd like to add it."))
    decision = brain.local_route(said)
    assert brain._own_version(said).target == "setup" and decision.route == "pc" and brain._own_version("play some jazz") is None
    brain.instant(said)
    brain.answer(said, decision)
    assert r.updates.calls[-1][0] == "setup"
    brain.history.append(("check my WhatsApp", "Your WhatsApp isn't connected, sir. Say \"run your setup\" if you'd like to add it."))
    brain.history.at -= 600
    assert brain._own_version(said) is None  # said long after, it is about something else
