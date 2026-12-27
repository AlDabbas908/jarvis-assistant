"""Which Outlook is on this computer, and what he tells them to do about one that he can't read."""
import sys
import threading
import time
import types
from datetime import datetime
from pathlib import Path

import pytest

from jarvis.actions import outlook as ol
from jarvis.actions.pc import ActionError
from jarvis.web_mail import WebOutlook
from jarvis.welcome import choices, places

APP = r"software\microsoft\windows\currentversion\app paths\outlook.exe"
PROFILES = r"software\microsoft\office\16.0\outlook\profiles"
PREFERENCES = r"software\microsoft\office\16.0\outlook\preferences"


@pytest.fixture
def windows(monkeypatch):
    """A registry to put an Outlook in: {key: {value: data}, or how many keys are under it}."""
    kept = {}

    class Key:
        def __init__(self, what):
            self.what = what

        def __enter__(self):
            return self

        def __exit__(self, *a):
            pass

    def open_key(root, path):
        if path.lower() not in kept:
            raise FileNotFoundError(path)
        return Key(kept[path.lower()])

    def value(key, name):
        if not isinstance(key.what, dict) or name not in key.what:
            raise FileNotFoundError(name)
        return key.what[name], 4

    winreg = types.SimpleNamespace(HKEY_CURRENT_USER=1, HKEY_LOCAL_MACHINE=2, OpenKey=open_key, QueryValueEx=value,
                                   QueryInfoKey=lambda key: (key.what if isinstance(key.what, int) else 0, 0, 0))
    monkeypatch.setitem(sys.modules, "winreg", winreg)
    monkeypatch.setattr(places, "WINDOWS", True)
    monkeypatch.setattr(places, "MAC", False)
    monkeypatch.setattr(ol, "IS_WINDOWS", True)
    monkeypatch.setattr(ol, "_com_init", lambda: None)
    monkeypatch.setattr(ol, "_has_window", lambda: False)
    asked = []
    client = types.ModuleType("win32com.client")
    client.Dispatch = lambda name: asked.append(name) or (_ for _ in ()).throw(OSError("server execution failed"))
    package = types.ModuleType("win32com")
    package.client = client
    monkeypatch.setitem(sys.modules, "win32com", package)
    monkeypatch.setitem(sys.modules, "win32com.client", client)
    monkeypatch.setattr(ol.time, "sleep", lambda s: None)
    return types.SimpleNamespace(kept=kept, asked=asked)


def test_the_new_outlook_switch_is_what_he_names_and_outlook_is_not_waited_for(windows):
    windows.kept.update({APP: 0, PROFILES: 1, PREFERENCES: {"UseNewOutlook": 1}})
    with pytest.raises(ActionError) as e:
        ol.Outlook().unread()
    assert str(e.value) == ol.NEW_OUTLOOK and "switch" in str(e.value) and not windows.asked


def test_a_classic_outlook_that_is_open_is_used_whatever_the_switch_said_last(windows, monkeypatch):
    windows.kept.update({APP: 0, PROFILES: 1, PREFERENCES: {"UseNewOutlook": 1}})
    monkeypatch.setattr(ol, "_has_window", lambda: True)
    assert ol._setup_problem() is None


def test_without_the_classic_one_he_does_not_speak_of_a_switch(windows):
    with pytest.raises(ActionError) as e:
        ol.Outlook().unread()
    assert str(e.value) == ol.NO_CLASSIC and "switch" not in str(e.value) and "install" in str(e.value)


def test_a_classic_outlook_that_will_not_start_is_not_said_to_be_missing(windows):
    windows.kept.update({APP: 0, PROFILES: 1})
    with pytest.raises(ActionError) as e:
        ol.Outlook().unread()
    assert str(e.value) == ol.WONT_START and len(windows.asked) == 3


def test_an_email_can_still_be_written_with_the_new_one(windows, monkeypatch):
    windows.kept.update({APP: 0, PROFILES: 1, PREFERENCES: {"UseNewOutlook": 1}})
    opened = []
    monkeypatch.setattr(ol.webbrowser, "open", opened.append)
    assert "in your mail app" in ol.Outlook().draft("sam@example.com", "Hello", "Hi Sam")
    assert opened and opened[0].startswith("mailto:sam")


# ---------- the setup ----------
def _until(true, seconds=3):
    end = time.monotonic() + seconds
    while not true() and time.monotonic() < end:
        threading.Event().wait(0.01)
    assert true()


def _setup():
    opened = []
    return places.Outlook(sleep=lambda s: threading.Event().wait(0.005), open_url=opened.append), opened


def test_the_setup_does_not_call_the_new_outlook_connected(windows):
    windows.kept.update({APP: 0, PROFILES: 1, PREFERENCES: {"UseNewOutlook": 1}})
    a, opened = _setup()
    a.look()
    _until(lambda: a.state == "out")
    a.connect()
    _until(lambda: a.state == "waiting" and a.note)
    assert "New Outlook" in a.note and "off" in a.note and opened == ["outlook.exe"]
    a.confirm()  # their word isn't enough: he can see that it's still on
    threading.Event().wait(0.05)
    assert a.state == "waiting"
    windows.kept[PREFERENCES] = {"UseNewOutlook": 0}
    _until(lambda: a.ready)


def test_the_setup_says_so_when_the_switch_is_off_and_there_is_no_account_yet(windows):
    windows.kept.update({APP: 0, PREFERENCES: {"UseNewOutlook": 1}})
    a, _ = _setup()
    a.connect()
    _until(lambda: "New Outlook" in a.note)
    windows.kept[PREFERENCES] = {"UseNewOutlook": 0}
    _until(lambda: a.state == "waiting" and not a.note)
    windows.kept[PROFILES] = 1
    _until(lambda: a.ready)


# ---------- email on the web instead ----------
class Chrome:
    chrome, folder = "chrome", Path("nowhere")


def _runner(tmp_path, monkeypatch, chrome="chrome"):
    from jarvis import actions, own_chrome
    from jarvis.config import load_config

    cfg = load_config()
    cfg.raw["codex"]["workspace"] = str(tmp_path)
    monkeypatch.setattr(actions, "IS_MAC", False)
    monkeypatch.setattr(actions, "IS_WINDOWS", True)
    monkeypatch.setattr(own_chrome, "own_chrome", lambda cfg: types.SimpleNamespace(chrome=chrome, folder=tmp_path / "chrome"))
    return actions.make_runner(cfg).outlook


@pytest.mark.parametrize("kept, web", [({}, True), ({APP: 0, PROFILES: 1, PREFERENCES: {"UseNewOutlook": 1}}, True), ({APP: 0, PROFILES: 1}, False), ({APP: 0}, False)])
def test_email_goes_through_the_web_where_there_is_no_classic_outlook_to_use(windows, tmp_path, monkeypatch, kept, web):
    windows.kept.update(kept)
    outlook = _runner(tmp_path, monkeypatch)
    assert isinstance(outlook, WebOutlook) is web and outlook.has_calendar is not web


def test_without_chrome_there_is_only_the_classic_one(windows, tmp_path, monkeypatch):
    assert not isinstance(_runner(tmp_path, monkeypatch, chrome=None), WebOutlook)


def test_the_calendar_still_says_what_it_needs(windows):
    mail = types.SimpleNamespace(chrome=Chrome, unread=lambda count: "You have 2 unread emails.")
    outlook = WebOutlook(mail=mail)
    assert outlook.unread() == "You have 2 unread emails."
    with pytest.raises(ActionError, match="calendar needs the classic Outlook app"):
        outlook.calendar("today")
    windows.kept.update({APP: 0, PROFILES: 1, PREFERENCES: {"UseNewOutlook": 1}})
    with pytest.raises(ActionError, match="turn off the New Outlook switch"):
        outlook.calendar("today")


def test_the_briefing_leaves_out_a_calendar_that_is_not_there(windows):
    from jarvis.briefing import Briefing

    asked = []
    outlook = types.SimpleNamespace(has_calendar=False, events=lambda *a, **kw: asked.append("calendar"), unread_since=lambda *a, **kw: asked.append("email") or [])
    groups = Briefing(outlook=outlook, include=("calendar", "email"))._sources(datetime.now(), launch=True)
    assert [name for name, _ in groups["outlook"]] == ["email"]


@pytest.mark.parametrize("kept, kind, title", [({}, places.WebMail, "Email"), ({APP: 0}, places.Outlook, "Email and calendar")])
def test_the_setup_offers_what_this_computer_can_do(windows, kept, kind, title):
    windows.kept.update(kept)
    made = places.make(Chrome, mac=False)[0]
    assert type(made) is kind
    assert next(e for e in choices.extras(False, web_mail=kind is places.WebMail) if e["key"] == "email")["title"] == title
