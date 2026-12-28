"""Programs the Start menu doesn't list. From a real evening: a game unzipped into a folder of its own, "open it", "I couldn't find it", "it's an app"."""
import json
import os
from pathlib import Path

import pytest
from test_guide import everything  # noqa: F401  (a fixture)

from jarvis import programs
from jarvis.actions import pc as pc_module
from jarvis.actions.pc import ActionError, WindowsPC
from jarvis.actions.runner import Action, ActionRunner, Plan

START = [{"Name": n, "AppID": n} for n in ("Zoom Workplace", "Word", "Paint", "Notepad", "Spotify")]


def put(folder: Path, *names: str, size: int = 1):
    for n in names:
        p = folder / n
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(b"x" * size)
    return folder


@pytest.fixture
def windows(tmp_path, monkeypatch):
    """A PC with Windows' own lists stood in for: (pc, what was started, set(started=, installed=, desktop=, drive=))."""
    began, there = [], {"started": [], "installed": [], "desktop": [], "drive": []}
    monkeypatch.setattr(pc_module, "IS_WINDOWS", True)
    monkeypatch.setattr(programs, "IS_WINDOWS", True)
    monkeypatch.setattr(programs, "_here", lambda path: "\\\\" not in path)
    monkeypatch.setattr(programs, "_started", lambda: there["started"])
    monkeypatch.setattr(programs, "_installed", lambda: there["installed"])
    monkeypatch.setattr(programs, "_desktops", lambda: there["desktop"])
    monkeypatch.setattr(programs, "_roots", lambda: there["drive"])
    monkeypatch.setattr(WindowsPC, "_powershell", lambda self, script, timeout=15: json.dumps(START))
    monkeypatch.setattr(pc_module.my_games, "installed", lambda: [])
    monkeypatch.setattr(pc_module.subprocess, "Popen", lambda args, **k: began.append(args[-1]))
    monkeypatch.setattr(pc_module.os, "startfile", lambda path, cwd="": began.append((path, cwd)), raising=False)

    def make():
        pc = WindowsPC(tmp_path / "ws" / ".jarvis_apps.json")
        pc.refresh_apps()
        return pc
    return make, began, there


# ---------- which programs there are ----------
def test_one_that_was_only_ever_started_from_its_folder_opens_in_that_folder(windows, tmp_path):
    make, began, there = windows
    home = put(tmp_path / "Games/MoonDiggers.v1.2/Moon Diggers", "MoonDiggers.exe", "UnityCrashHandler64.exe")
    there["started"] = [(str(home / "MoonDiggers.exe"), ""), (str(home / "UnityCrashHandler64.exe"), ""), (str(home / "gone.exe"), "")]
    r = ActionRunner(make(), None, settle_seconds=0)
    for said in ("Open Moon Diggers", "open the moondiggers app", "launch Moon Diggers"):
        assert r.quick(said) == "Opening Moon Diggers."
        assert began.pop() == (str(home / "MoonDiggers.exe"), str(home))
    assert r.run(Plan(actions=[Action("game", "MOON DIGGERS")])) == "Opening Moon Diggers." and began  # planned as a game
    assert r.pc.resolve("Unity Crash Handler") is None and r.pc.resolve("gone") is None


def test_the_newer_of_two_and_what_a_program_calls_itself(windows, tmp_path):
    make, _, there = windows
    old, new = (put(tmp_path / v, "MoonDiggers.exe") / "MoonDiggers.exe" for v in ("v1", "v2"))
    os.utime(old, (1, 1))
    os.chmod(new, 0o755)  # changed last
    video = put(tmp_path / "v", "ob64.exe") / "ob64.exe"
    there["started"] = [(str(old), ""), (str(new), ""), (str(video), "Big Studio")]
    pc = make()
    assert pc.resolve("moon diggers")[2] == programs.PROGRAM + str(new)
    assert pc.resolve("Big Studio")[2] == pc.resolve("ob64")[2] == programs.PROGRAM + str(video)


def test_the_desktop_and_windows_list_of_installed_programs(windows, tmp_path):
    make, began, there = windows
    desk = put(tmp_path / "Desktop", "Garden Planner.lnk", "Setup.exe", "Uninstall Garden Planner.lnk", "essay.docx")
    (desk / "My bank.url").write_text("[InternetShortcut]\nURL=https://example.com/\n")
    (desk / "Sea Game.url").write_text("[InternetShortcut]\nURL=somelauncher://run/12\n")
    folder = put(tmp_path / "Tuner", "Tuner.exe", "uninstall.exe", "other.exe")
    there["desktop"], there["installed"] = [desk], [("Tuner 2.4.1 (x64)", str(folder)), ("Tuner Runtime Setup", str(folder))]
    pc = make()
    assert {p["Name"] for p in pc._programs} == {"Garden Planner", "Sea Game", "Tuner"}
    assert pc.open("garden planner") == "Garden Planner" and began == [(str(desk / "Garden Planner.lnk"), str(desk))]


def test_the_start_menu_and_the_rest_come_first(windows, tmp_path):
    make, began, there = windows
    there["started"] = [(str(put(tmp_path / n, f"{n}.exe") / f"{n}.exe"), "") for n in ("Zoom", "Paint", "Game", "Paintt")]
    pc = make()
    assert pc.resolve("zoom")[2] == "Zoom Workplace" and pc.resolve("paint")[2] == "Paint" and pc.resolve("downloads")[0] == "folder"
    assert pc.resolve("Paintt")[1] == "Paintt"  # called just that, and not only spelt like Paint
    assert pc.resolve("game") is None and pc.resolve("the zoo") is None  # nothing that is only like it


def test_a_path_someone_asks_for_is_never_started(windows, tmp_path):
    make, began, _ = windows
    bad = put(tmp_path / "Mail", "Invoice.exe") / "Invoice.exe"
    for said in (str(bad), programs.PROGRAM + str(bad)):
        with pytest.raises(ActionError):
            make().open(said)
    assert began == []


@pytest.mark.parametrize("path, name", [
    (r"D:\Games\MoonDiggers.exe", "Moon Diggers"), (r"D:\a\OCCT (1).exe", "OCCT"), (r"D:\a\Fancy-Win64-Shipping.exe", "Fancy"), (r"D:\a\Reader_x64.exe", "Reader"),
    (r"D:\a\LINK.exe", ""), (r"D:\a\unins000.exe", ""), (r"D:\a\Reader Setup 3.exe", ""), (r"D:\a\Game.exe", ""), (r"D:\a\UnityCrashHandler64.exe", ""), (r"D:\a\vc_redist.x64.exe", ""), ("", "")])
def test_what_a_program_is_called(path, name):
    assert programs.called(path) == name


def test_names_are_the_same_however_they_are_written():
    assert programs.joined("Moon Diggers™ 2") == programs.joined("moon-diggers 2") == programs.joined("MoonDiggers2") == "moondiggers2"


def test_nothing_on_another_computer_or_in_windows_is_looked_at(monkeypatch):
    monkeypatch.setattr(programs, "IS_WINDOWS", True)
    monkeypatch.setenv("SystemRoot", r"C:\Windows")
    monkeypatch.setenv("TEMP", r"C:\Profiles\a\AppData\Local\Temp")
    assert programs._here(r"D:\Games\a.exe") and programs._here(r"C:\Windows Things\a.exe")
    for path in (r"\\server\share\a.exe", "//server/a.exe", r"C:\Windows\System32\cmd.exe", r"C:\Profiles\a\AppData\Local\Temp\x\a.exe", r"C:\$Recycle.Bin\a.exe", "a.exe", "/usr/bin/a.exe"):
        assert not programs._here(path), path


# ---------- one that was never opened ----------
def test_one_never_opened_is_found_in_its_folder_and_asked_about_once(windows, tmp_path):
    make, began, there = windows
    drive = put(tmp_path / "D", "Unzipped/Moon Diggers/MoonDiggers.v1.2-X/Moon Diggers/MoonDiggers.exe", "Films/a/b/c/d/deep.exe", "Unzipped/notes.txt")
    there["drive"] = [drive]
    exe = drive / "Unzipped/Moon Diggers/MoonDiggers.v1.2-X/Moon Diggers/MoonDiggers.exe"
    r = ActionRunner(make(), None, settle_seconds=0)
    for tool in ("game", "open"):
        said = r.run(Plan(actions=[Action(tool, "MOON DIGGERS")]))
        assert said.startswith("There's a program called Moon Diggers in the Moon Diggers folder") and said.endswith("Shall I open it?") and began == []
        assert r.answer_pending("no") and began == [] and r.pc.resolve("Moon Diggers") is None
    r.run(Plan(actions=[Action("open", "MOON DIGGERS")]))
    assert r.answer_pending("yes") == "Opening Moon Diggers." and began == [(str(exe), str(exe.parent))]
    again = ActionRunner(make(), None, settle_seconds=0)  # after a restart
    assert again.quick("open Moon Diggers") == "Opening Moon Diggers." and len(began) == 2
    exe.unlink()
    assert make().resolve("Moon Diggers") is None


def test_a_program_by_another_name_in_the_folder_with_its_name(tmp_path):
    root = put(tmp_path, "Moon Diggers 2/engine/tiny.exe", "Moon Diggers 2/unins000.exe")
    put(root, "Moon Diggers 2/engine/md.exe", size=50)
    assert programs.search("moon diggers", [root]) == str(root / "Moon Diggers 2/engine/md.exe")
    assert programs.search("diggers", [root]) == programs.search("md", [root]) == programs.search("game", [root]) == ""


def test_looking_stops_in_time(tmp_path):
    put(tmp_path, "a/b/Moon Diggers.exe")
    assert programs.search("moon diggers", [tmp_path]) and programs.search("moon diggers", [tmp_path], seconds=0) == ""


@pytest.mark.parametrize("path, said", [(r"D:\Unzipped\Moon Diggers\a.exe", "in the Moon Diggers folder on your D drive"), (r"D:\a.exe", "on your D drive")])
def test_where_it_is(path, said):
    assert programs.where(path) == said


# ---------- "it's an app" ----------
@pytest.mark.parametrize("text, name", [
    ("Its an app.", ""), ("It's an app", ""), ("No, it’s an app!", ""), ("no it's an app, not a game", ""), ("It's an app on my computer", ""), ("I mean the app", ""), ("the app", ""), ("It's a program, sir.", ""),
    ("it's an app called Moon Diggers", "Moon Diggers"), ("It's a game", ""),
    ("make an app", None), ("It's an app I want you to build", None), ("close the app", None), ("app", None), ("it's a nice day", None), ("is it an app?", None)])
def test_what_says_that_it_is_an_app(text, name):
    assert programs.said_app(text) == name


def test_its_an_app_looks_again_and_takes_a_name_less_like_it(windows, tmp_path):
    make, began, there = windows
    r = ActionRunner(make(), None, settle_seconds=0)
    assert r.quick("it's an app") is None  # nothing was missed
    assert r.run(Plan(actions=[Action("game", "Moon Dickers")])) == "I couldn't find a game called Moon Dickers on this computer."
    assert "no app called Moon Dickers" in r.quick("It's an app.")
    there["started"] = [(str(put(tmp_path / "m", "MoonDiggers.exe") / "MoonDiggers.exe"), "")]  # there by now
    assert r.quick("It's an app.") == "I can't find Moon Dickers. Did you mean Moon Diggers?" and began == []
    assert r.answer_pending("yes") == "Opening Moon Diggers." and len(began) == 1
    assert r.pc.resolve("Moon Dickers")[1] == "Moon Diggers"


def test_its_an_app_with_its_name_and_as_an_answer(windows, tmp_path):
    make, began, there = windows
    there["started"] = [(str(put(tmp_path / "m", "MoonDiggers.exe") / "MoonDiggers.exe"), "")]
    r = ActionRunner(make(), None, settle_seconds=0)
    assert "Did you mean Toddle?" in r.quick("Open Toldun")
    assert r.answer_pending("No, it's an app called Moon Diggers") == "Opening Moon Diggers." and len(began) == 1 and not r.awaiting()


def test_its_an_app_is_forgotten_after_a_while(windows, monkeypatch):
    r = ActionRunner(windows[0](), None, settle_seconds=0)
    r.run(Plan(actions=[Action("open", "Moon Diggers")]))
    r._not_found = (r._not_found[0], r._not_found[1] - 1000)
    assert r.quick("it's an app") is None


def test_the_whole_of_him_with_no_model(everything):  # noqa: F811
    """No other part of him takes "it's an app", and it takes no model."""
    b = everything
    b.actions.run(Plan(actions=[Action("open", "Moon Diggers")]))
    for said in ("Its an app.", "No, it's an app"):
        assert "no app called Moon Diggers" in b.instant(said).text


def test_a_program_file_on_the_desktop_never_started_is_asked_about(windows, tmp_path):
    make, began, there = windows
    desk = put(tmp_path / "Desktop", "Invoice.exe", "Tuner.exe")
    there["desktop"] = there["drive"] = [desk]
    there["started"] = [(str(desk / "Tuner.exe"), "")]
    pc = make()
    assert {p["Name"] for p in pc._programs} == {"Tuner"}  # the other is found by search(), which asks first
    assert pc.look_for("invoice")[0] == "Invoice" and not began
