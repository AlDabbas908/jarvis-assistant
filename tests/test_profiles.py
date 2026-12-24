import json
from types import SimpleNamespace

import pytest

from jarvis.actions import Action, ActionError, ActionRunner, Plan, make_runner, planner_prompt, quick_actions
from jarvis.actions import pc as pc_mod
from jarvis.actions import profiles as mod
from jarvis.actions.pc import WindowsPC
from jarvis.actions.profiles import Profiles
from jarvis.actions.screen import step_prompt
from jarvis.config import load_config

SCHOOL = {"school": {"account": "Sam.Smith@school.edu", "sites": ["toddleapp.com"]}}
TODDLE = "https://web.toddleapp.com"


@pytest.fixture
def browser(tmp_path, monkeypatch):
    """Chrome with three people's profiles from the same school. Returns what was run and opened."""
    data = tmp_path / "local" / "Google/Chrome/User Data"
    data.mkdir(parents=True)
    exe = tmp_path / "programs" / "Google/Chrome/Application/chrome.exe"
    exe.parent.mkdir(parents=True)
    exe.touch()
    people = {"Default": "", "Profile 2": "ali@school.edu", "Profile 4": "sam.smith@school.edu", "Profile 7": "sam@home.com"}
    (data / "Local State").write_text(json.dumps({"profile": {"info_cache": {
        k: {"name": "school.edu", "user_name": v} for k, v in people.items()}}}))
    monkeypatch.setattr(mod, "IS_MAC", False)
    monkeypatch.setitem(mod.BROWSERS, "chrome", ("Google/Chrome/User Data", "Google/Chrome/Application/chrome.exe"))
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))
    monkeypatch.setenv("PROGRAMFILES", str(tmp_path / "programs"))
    did = []
    monkeypatch.setattr(mod, "subprocess", SimpleNamespace(Popen=lambda args: did.append(args[1:])))
    monkeypatch.setattr(WindowsPC, "refresh_apps", lambda self: [])  # not this PC's own Start menu
    monkeypatch.setattr(pc_mod.webbrowser, "open", lambda url: did.append(url))
    monkeypatch.setattr(WindowsPC, "_need_windows", lambda self: None)
    return did


def pc(section=SCHOOL):
    return WindowsPC(profiles=Profiles.from_config(section))


@pytest.mark.parametrize("said,url", [
    ("school profile", ""), ("my school profile", ""), ("my school Chrome profile", ""), ("school account", ""),
    ("Chrome in my school profile", ""), ("Toddle in my school profile", TODDLE), ("toddle on my school account", TODDLE),
    ("toddle in my school profile website", TODDLE), ("school Gmail", "https://mail.google.com"),
    ("bbc.co.uk in my school profile", "https://bbc.co.uk"), ("Toddle", TODDLE),
    ("Toddle in the user's school Chrome profile", TODDLE), ("Chrome in the user's school profile", ""), ("the user’s school profile", ""),
])
def test_opens_in_his_own_profile(browser, said, url):
    pc().open(said)
    assert browser == [["--profile-directory=Profile 4", *([url] if url else [])]]


@pytest.mark.parametrize("said", ["YouTube", "Gmail"])
def test_other_sites_open_as_before(browser, said):
    pc().open(said)
    assert isinstance(browser[0], str)


def test_addresses_and_switching_too(browser):
    pc().open_url("https://web.toddleapp.com/platform/1")
    assert pc().switch_to("my school profile")
    pc().open_url("https://nottoddleapp.com")
    assert browser == [["--profile-directory=Profile 4", "https://web.toddleapp.com/platform/1"],
                       ["--profile-directory=Profile 4"], "https://nottoddleapp.com"]


def test_never_someone_elses(browser):
    with pytest.raises(ActionError, match="haven't opened anyone else's"):
        pc({"school": {"account": "gone@school.edu", "sites": ["toddleapp.com"]}}).open("Toddle")
    assert browser == []


@pytest.mark.parametrize("said", ["school", "school books", "Ali's school profile", "old school music", "work profile"])
def test_not_a_profile(said):
    assert Profiles.from_config(SCHOOL).match(said) is None


def test_none_set_changes_nothing(browser):
    pc({}).open("Toddle")
    assert browser == [TODDLE] and Profiles().about() == ""


@pytest.mark.parametrize("bad", [{"school": {}}, {"school": {"account": "Sam"}},
                                 {"school": {"account": "a@b.c", "browser": "lynx"}}])
def test_bad_settings_are_refused(bad):
    with pytest.raises(ValueError, match="profiles: school"):
        Profiles.from_config(bad)


@pytest.mark.parametrize("said", ["open my school profile", "Jarvis, open Toddle in my school profile", "Can you open Toddle on my school Chrome account?", "go to my school profile"])
def test_needs_no_model(browser, said):
    runner = ActionRunner(pc(), None)
    assert runner.quick(said) and browser[0][0] == "--profile-directory=Profile 4"


def test_the_models_are_told():
    about = Profiles.from_config(SCHOOL).about()
    assert "sam.smith@school.edu" in about and "never open" in about
    assert about in planner_prompt("x", user="sir", name="Jarvis", profiles=about)
    assert "sam.smith@school.edu" not in planner_prompt("x", user="sir", name="Jarvis")
    assert about in step_prompt("x", 1600, 900, [], about=about)


def test_built_from_config():
    cfg = load_config()
    cfg.raw["actions"] = {**cfg.raw["actions"], "profiles": SCHOOL}
    cfg.raw["user_real_name"] = "Sam"
    r = make_runner(cfg)
    assert r.profiles is r.pc.profiles and r.screen.about.startswith("The user is Sam. ") and "Smith" not in r.screen.user
    assert "sam.smith@school.edu" in r.screen.about
