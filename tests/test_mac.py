"""Jarvis on a Mac, with stand-ins for macOS itself, so these run anywhere. tests/live_mac.py tries the real thing."""
import os
import sys
import types
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from jarvis import mac
from jarvis.actions.pc import ActionError
from jarvis.mac import music, native
from jarvis.mac import pc as mac_pc
from jarvis.mac.calendar import MacCalendar
from jarvis.mac.desk import MacDesk
from jarvis.mac.desktop import MacDesktop
from jarvis.mac.pc import MacPC, mac_keys
from jarvis.mac.screen import MacScreen, MacWindow

APPS = {"Spotify": "/Applications/Spotify.app", "Google Chrome": "/Applications/Google Chrome.app", "Microsoft Word": "/Applications/Microsoft Word.app",
        "Finder": "/System/Library/CoreServices/Finder.app", "TextEdit": "/System/Applications/TextEdit.app",
        "System Settings": "/System/Applications/System Settings.app", "Terminal": "/System/Applications/Utilities/Terminal.app"}


class Mac:
    """What macOS would have done."""

    def __init__(self):
        self.did, self.scripts, self.answers = [], [], {}
        self.shown, self.apps = [], []
        self.elements = {}  # window number -> {"title", "minimised", "rect"...}

    def window(self, number, app, title, pid, rect=(0, 30, 800, 600), minimised=False, standard=True, full=False):
        self.elements[number] = {"id": number, "pid": pid, "title": title, "minimised": minimised, "rect": rect, "standard": standard, "full": full}
        if not minimised:
            self.shown.append({"id": number, "pid": pid, "app": app, "title": title, "rect": rect})
        if (pid, app) not in [(p, a) for p, a, _ in self.apps]:
            self.apps.append((pid, app, APPS.get(app, f"/Applications/{app}.app")))

    def osa(self, script, *args, timeout=15):
        self.scripts.append(script)
        for part, answer in self.answers.items():
            if part in script:
                return answer(script) if callable(answer) else answer
        return ""

    def flag(self, element, name, on):
        if name == "AXMinimized":
            element["minimised"] = on
        self.did.append((name, element["title"], on))
        return True

    def rect(self, element, rect):
        element["rect"] = tuple(rect)
        self.did.append(("moved", element["title"], tuple(rect)))
        return tuple(rect)


@pytest.fixture
def world(monkeypatch):
    m = Mac()
    for name, does in {
        "on_screen": lambda: list(m.shown), "running_apps": lambda: list(m.apps), "ax": lambda: None, "may_control": lambda: True, "may_see": lambda: True,
        "ax_windows": lambda pid: {n: e for n, e in m.elements.items() if e["pid"] == pid}, "described": lambda e: e, "rect_of": lambda e: e["rect"],
        "set_rect": m.rect, "set_flag": m.flag, "raise_window": lambda e, pid=0: m.did.append(("front", e["title"])),
        "press_close": lambda e: not m.did.append(("closed", e["title"])), "quit_app": lambda pid: not m.did.append(("quit", pid)),
        "press": lambda keys: m.did.append(("keys", "+".join(keys))), "type_text": lambda t: m.did.append(("typed", t)),
        "media_key": lambda k: m.did.append(("media", k)),
        "screens": lambda: [{"name": "Built-in Display", "full": (0, 0, 1440, 900), "work": (0, 30, 1440, 820), "main": True},
                            {"name": "VG271 S", "full": (1440, 0, 3360, 1080), "work": (1440, 30, 3360, 1080), "main": False}],
    }.items():
        monkeypatch.setattr(native, name, does)
    for module in (mac_pc, music, __import__("jarvis.mac.desktop", fromlist=["x"]), __import__("jarvis.mac.sound", fromlist=["x"])):
        monkeypatch.setattr(module, "osa", m.osa)
    monkeypatch.setattr(mac_pc, "installed", lambda: [{"Name": n, "AppID": p} for n, p in APPS.items()])
    monkeypatch.setattr(mac_pc, "_hosting", lambda pid: pid == 1)
    monkeypatch.setattr(mac_pc.MacPC, "_open", lambda self, *a: m.did.append(("open", *a)))
    monkeypatch.setattr(music.time, "sleep", lambda s: None)
    return m


@pytest.fixture
def pc(world):
    return MacPC()


# ---------- words ----------
def test_his_mac_is_his_computer(monkeypatch):
    monkeypatch.setattr(mac, "IS_MAC", False)
    assert mac.heard("restart my Mac") == "restart my Mac"  # on a PC, nothing changes
    monkeypatch.setattr(mac, "IS_MAC", True)
    assert mac.heard("restart my Mac") == "restart my computer"
    assert mac.heard("why is my MacBook Air slow?") == "why is my computer slow?"
    assert mac.heard("shut down Mac") == "shut down the computer"
    assert mac.heard("play the Mac and cheese song by Mac Miller") == "play the Mac and cheese song by Mac Miller"
    assert mac.heard("what's a machine?") == "what's a machine?"


def test_he_says_mac_not_pc(monkeypatch):
    monkeypatch.setattr(mac, "IS_MAC", False)
    line = "The recycle bin is empty. Nothing is playing on this PC, and Windows wouldn't open it."
    assert mac.said(line) == line
    monkeypatch.setattr(mac, "IS_MAC", True)
    assert mac.said(line) == "The Bin is empty. Nothing is playing on this Mac, and macOS wouldn't open it."


@pytest.mark.parametrize("said, whose", [
    ("why is my Mac slow?", "quick_command pc_health"), ("shut down my Mac in 30 minutes", "quick_command power"),
    ("mute my Mac", "quick_command volume"), ("why does my MacBook keep shutting down?", "->")])
def test_phrases_about_the_mac_go_where_the_pc_ones_do(tmp_path, monkeypatch, said, whose):
    pytest.importorskip("PIL")
    from together import everything, owner

    monkeypatch.setattr(mac, "IS_MAC", True)
    brain, _ = everything(tmp_path, monkeypatch)
    assert owner(brain, mac.heard(said)).startswith(whose)


# ---------- keys ----------
@pytest.mark.parametrize("said, pressed", [
    ("ctrl+c", "cmd+c"), ("ctrl+shift+s", "shift+cmd+s"), ("Ctrl + Y", "cmd+shift+z"), ("ctrl+insert", "cmd+c"), ("alt+f4", "cmd+q"), ("alt tab", "cmd+tab"),
    ("f5", "cmd+r"), ("alt+left", "cmd+["), ("ctrl+tab", "ctrl+tab"), ("page down", "pagedown"), ("return", "enter"), ("escape", "esc"),
    ("cmd+space", "cmd+space"), ("control+command+f", "ctrl+cmd+f"), ("windows+d", "cmd+d"), ("ctrl+left", "alt+left"), ("delete", "delete")])
def test_windows_shortcuts_become_the_macs(said, pressed):
    assert "+".join(mac_keys(said)) == pressed


def test_keys_he_wont_or_cant_press():
    with pytest.raises(ActionError, match="sign you out"):
        mac_keys("cmd+shift+q")
    with pytest.raises(ActionError, match="don't know the key banana"):
        mac_keys("ctrl+banana")


def test_every_mapped_key_exists():
    for keys in mac_pc._SAME_AS.values():
        assert all(k in native.KEYS or k in native.MODIFIERS for k in keys), keys


# ---------- apps ----------
@pytest.mark.parametrize("said, opened", [
    ("Spotify", APPS["Spotify"]), ("word", APPS["Microsoft Word"]), ("chrome", APPS["Google Chrome"]), ("file explorer", APPS["Finder"]),
    ("notepad", APPS["TextEdit"]), ("settings", APPS["System Settings"]), ("my downloads", "Downloads"),
    ("wifi settings", "x-apple.systempreferences:com.apple.wifi-settings-extension"), ("recycle bin", ".Trash")])
def test_opening_things_by_their_windows_names_too(world, pc, said, opened):
    pc.open(said)
    assert world.did[-1][0] == "open" and world.did[-1][-1].endswith(opened)


def test_outlook_is_a_website_where_it_isnt_installed(pc):
    assert pc.resolve("outlook")[0] == "website"


def test_parts_of_windows_arent_found(pc):
    assert pc.resolve("paint") is None


def test_closing_an_app_asks_it_to_quit(world, pc):
    world.window(5, "Spotify", "Spotify Premium", 50)
    world.window(6, "Microsoft Word", "Essay", 60)
    assert pc.close("word") == ["Microsoft Word"] and world.did == [("quit", 60)]
    with pytest.raises(ActionError, match="doesn't seem to be running"):
        pc.close("Discord")


def test_finder_and_his_own_terminal_stay(world, pc):
    world.window(1, "Terminal", "Jarvis at work", 1)
    world.window(2, "Finder", "Downloads", 20)
    for app in ("terminal", "finder"):
        with pytest.raises(ActionError):
            pc.close(app)
    assert pc.close_front() == "" and not world.did


def test_his_own_display_is_not_closed_as_the_window_in_front(world, pc):
    world.window(3, "Jarvis", "Jarvis", 30)
    assert pc.close_front() == "" and not world.did


def test_only_the_users_chrome_is_closed(world, pc):
    world.apps = [(70, "Google Chrome", ""), (71, "Google Chrome", "")]
    pc.own_chrome = types.SimpleNamespace(chrome="/Applications/Google Chrome.app/Contents/MacOS/Google Chrome", others=lambda: [types.SimpleNamespace(pid=70)])
    pc.close("chrome")
    assert world.did == [("quit", 70)]
    pc.own_chrome.others = lambda: []
    assert pc.running("chrome") == []


def test_switching(world, pc):
    world.window(5, "Spotify", "Spotify Premium", 50)
    world.window(6, "Google Chrome", "Gas exchange - Google Docs", 60)
    assert pc.switch_to("spotify") and world.did[-1] == ("open", APPS["Spotify"])
    assert pc.switch_to("gas exchange") and world.did[-1] == ("front", "Gas exchange - Google Docs")
    assert not pc.switch_to("Discord")


# ---------- volume and power ----------
def test_volume(world, pc):
    world.answers["output volume of"] = "40"
    pc.volume("up", 10)
    assert world.scripts[-1].startswith("set volume output volume 50")
    pc.volume("set", 250)
    assert world.scripts[-1] == "set volume output volume 100"
    world.answers["output volume of"] = "missing value"
    with pytest.raises(ActionError, match="its own volume"):
        pc.volume("down")


def test_shutting_down_waits_and_can_be_called_off(world, pc):
    pc.power("shutdown", after=60)
    assert pc.cancel_power() and not any("shut down" in s for s in world.scripts)
    with pytest.raises(ActionError, match="sleep instead"):
        pc.power("hibernate")


# ---------- music ----------
def spotify(world, **tracks):
    world.apps = [(50, "Spotify", APPS["Spotify"])]
    world.shown = [{"id": 5, "pid": 50, "app": "Spotify", "title": "Spotify", "rect": (0, 0, 900, 700)}]
    state = {"track": "", "state": "paused"}

    def play(script):
        state.update(track=tracks.get("starts", ""), state="playing")
        return ""
    world.answers.update({"to play track": play, "current track": lambda s: f"{state['track']}\n\n{state['state']}" if state["track"] else "",
                          "player state as text": lambda s: state["state"]})
    return state


def test_an_exact_playlist(world, pc):
    spotify(world, starts="Nights\nFrank Ocean")
    assert pc.play_music("Gym spotify:playlist:0123456789abcdefghijAB") == "Playing Gym, starting with Nights by Frank Ocean."
    assert any('play track "spotify:playlist:0123456789abcdefghijAB"' in s for s in world.scripts)


def test_a_song_by_name_goes_through_spotifys_search(world, pc):
    state = spotify(world)
    press = native.press

    def pressed(keys):
        press(keys)
        if keys == ["shift", "enter"]:
            state.update(track="Passionfruit\nDrake", state="playing")
    native.press = pressed  # put back by the fixture
    assert pc.play_music("Passionfruit") == "Playing Passionfruit by Drake."
    assert [d for d in world.did if d[0] in ("keys", "typed")] == [("keys", "cmd+k"), ("keys", "cmd+a"), ("typed", "Passionfruit"), ("keys", "shift+enter"), ("keys", "esc")]


def test_nothing_is_typed_into_another_app(world, pc):
    spotify(world)
    world.shown.insert(0, {"id": 9, "pid": 90, "app": "WhatsApp", "title": "Omar", "rect": (0, 0, 900, 700)})
    world.elements[9] = {"pid": 90, "title": "Omar"}
    with pytest.raises(ActionError, match="Another window"):
        pc.play_music("Passionfruit")
    assert not [d for d in world.did if d[0] in ("keys", "typed")]


def test_pausing_nothing_doesnt_start_something(world, pc, monkeypatch):
    monkeypatch.setattr("jarvis.mac.sound.something_on", lambda: False)
    pc.media("pause")
    assert not world.did
    monkeypatch.setattr("jarvis.mac.sound.something_on", lambda: True)
    pc.media("pause")
    assert world.did == [("media", "play_pause")]


def test_his_own_browser_profile(tmp_path, monkeypatch):
    import json

    from jarvis.actions import profiles

    data = tmp_path / "Library/Application Support/Google/Chrome"
    data.mkdir(parents=True)
    (data / "Local State").write_text(json.dumps({"profile": {"info_cache": {"Profile 4": {"user_name": "sam@school.edu"}}}}))
    monkeypatch.setattr(profiles, "IS_MAC", True)
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    program = tmp_path / "Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
    program.parent.mkdir(parents=True)
    program.touch()
    args = profiles.command(profiles.Profile("school", "sam@school.edu"), "https://x.com")
    assert args[0].replace("\\", "/").endswith("Google Chrome.app/Contents/MacOS/Google Chrome") and args[1:] == ["--profile-directory=Profile 4", "https://x.com"]


# ---------- windows ----------
def test_the_users_windows(world, pc):
    world.window(1, "Terminal", "Jarvis at work", 1)
    world.window(2, "Google Chrome", "Jarvis", 20)
    world.window(3, "Google Chrome", "Physics", 20)
    world.window(4, "Google Chrome", "Save as", 20, standard=False)
    world.window(5, "Obsidian", "Moles - Chemistry - Obsidian v1.9.1", 30, rect=(0, 30, 1440, 820))
    world.window(6, "Finder", "Downloads", 40, minimised=True)
    d = MacDesktop(pc)
    assert [(w.id, w.exe, w.minimised, w.maximised) for w in d.windows()] == [
        (3, "chrome.exe", False, False), (5, "obsidian.exe", False, True), (6, "explorer.exe", True, False)]
    assert d.own().id == 2 and d.front() == 3
    before = d.snapshot()
    d.place(3, (1440, 30, 2400, 1080), maximise=True)
    assert world.elements[3]["rect"] == (1440, 30, 3360, 1080)
    d.minimise(5)
    world.shown = [w for w in world.shown if w["id"] != 5]
    assert d.put_back(before) == 3 and world.elements[3]["rect"] == (0, 30, 800, 600) and not world.elements[5]["minimised"]


def test_a_full_screen_window_is_left(world, pc):
    world.window(3, "Google Chrome", "Film", 20, full=True)
    with pytest.raises(ActionError, match="full screen"):
        MacDesktop(pc).place(3, (0, 0, 10, 10))


def test_workspaces_work_with_it(world, pc, tmp_path):
    """The Windows feature, whole, on a Mac's windows."""
    from jarvis.workspaces import Workspaces

    world.window(3, "Google Chrome", "Physics", 20)
    world.window(5, "Spotify", "Spotify Premium", 50)
    w = Workspaces(MacDesktop(pc), pc, file=tmp_path / "layouts.json", modes={})
    w.do(w.understand("put Chrome on the left and Spotify on the right"))
    assert world.elements[3]["rect"][0] == 0 and world.elements[5]["rect"][0] >= 700


# ---------- the screen ----------
def test_terminals_and_passwords_are_off_limits():
    from jarvis.actions.screen import OFF_LIMITS
    from jarvis.screen_help import PASSWORDS

    for app in ("Terminal", "iTerm2", "Script Editor", "Passwords", "Keychain Access", "1Password 7", "SecurityAgent", "Bitwarden"):
        assert native.exe_of(app).removesuffix(".exe") in OFF_LIMITS, app
    for app in ("Passwords", "Keychain Access", "1Password 7", "SecurityAgent"):
        assert native.exe_of(app).removesuffix(".exe") in PASSWORDS, app
    assert native.exe_of("Google Chrome") == "chrome.exe"


@pytest.mark.parametrize("shown,file,off", [("Passwörter", "/System/Applications/Passwords.app", True), ("Trousseaux d’accès", "/System/Library/CoreServices/Applications/Keychain Access.app", True),
                                            ("الطرفية", "/System/Applications/Utilities/Terminal.app", True), ("Kalender", "/System/Applications/Calendar.app", False)])
def test_they_are_off_limits_on_a_mac_in_another_language(monkeypatch, shown, file, off):
    """macOS gives the names of its own apps in the user's language."""
    from jarvis.actions.screen import OFF_LIMITS

    row = {"kCGWindowNumber": 4, "kCGWindowOwnerPID": 50, "kCGWindowOwnerName": shown, "kCGWindowBounds": {"X": 0, "Y": 0, "Width": 800, "Height": 600}}
    monkeypatch.setattr(native, "_filed", {})
    monkeypatch.setattr(native, "quartz", lambda: types.SimpleNamespace(kCGWindowListOptionOnScreenOnly=1, kCGWindowListExcludeDesktopElements=16, kCGNullWindowID=0,
                                                                        CGWindowListCopyWindowInfo=lambda *a: [row]))
    app = types.SimpleNamespace(bundleURL=lambda: types.SimpleNamespace(path=lambda: file))
    running = types.SimpleNamespace(runningApplicationWithProcessIdentifier_=lambda pid: app if pid == 50 else None)
    monkeypatch.setitem(sys.modules, "AppKit", types.SimpleNamespace(NSRunningApplication=running))
    for name in (native.on_screen()[0]["app"], native.at_point(5, 5)):
        assert (native.exe_of(name).removesuffix(".exe") in OFF_LIMITS) == off and (off or name == shown)


def test_clicks_land_in_points_not_pixels(world, monkeypatch, tmp_path):
    Image = pytest.importorskip("PIL.Image")
    monkeypatch.setattr("jarvis.mac.screen._picture", lambda path, *how: Image.new("RGB", (2880, 1800)))
    size, real = MacScreen().capture(tmp_path / "s.png", 1600)
    assert size == (1600, 1000) and real == (1440, 900)


def test_dictation_notices_the_users_own_keys(world, monkeypatch):
    count = [5]
    monkeypatch.setattr(native, "presses", lambda: count[0])
    world.window(3, "Google Chrome", "Physics", 20)
    w = MacWindow()
    w.settle()
    assert w.front() == (3, "chrome.exe", False) and not w.touched()
    count[0] += 1
    assert w.touched() and not w.touched()


# ---------- highlighted text ----------
def test_the_clipboard_is_put_back(world, pc, monkeypatch):
    board = {"items": [{native.TEXT: b"mine"}], "n": 1}

    def write(items):
        board.update(items=items, n=board["n"] + 1)

    def press(keys):
        if keys == ["cmd", "c"]:
            write([{native.TEXT: b"the highlighted bit"}])
    for name, does in {"clip_save": lambda most: board["items"], "clip_count": lambda: board["n"], "clip_write": write, "press": press,
                       "clip_text": lambda: board["items"][0][native.TEXT].decode()}.items():
        monkeypatch.setattr(native, name, does)
    assert MacDesk(pc).selected() == "the highlighted bit"
    assert board["items"][0][native.TEXT] == b"mine"


def test_what_is_copied_on_a_mac(pc, monkeypatch, tmp_path):
    board = {"items": []}
    monkeypatch.setattr(native, "clip_open", lambda: True)
    monkeypatch.setattr(native, "clip_kinds", lambda: [k for i in board["items"] for k in i])
    monkeypatch.setattr(native, "clip_each", lambda kind: [i[kind].decode() for i in board["items"] if kind in i])
    monkeypatch.setattr(native, "clip_data", lambda kind: board["items"][0][kind])
    monkeypatch.setattr(native, "clip_text", lambda: board["items"][0][native.TEXT].decode())
    monkeypatch.setattr(native, "clip_write", lambda items: board.update(items=items))
    desk = MacDesk(pc)
    desk.put_on_clipboard("some words")
    assert desk.peek() == ("text", "some words")
    desk.put_on_clipboard("for a moment", passing=True)
    assert desk.peek() == ("", None)
    board["items"] = [{native.TEXT: b"secret", "org.nspasteboard.ConcealedType": b""}]
    assert desk.peek() == ("", None)
    files = [str(tmp_path / "Lab 1 é.pdf"), str(tmp_path / "b.txt")]
    desk.put_files(files)
    assert desk.peek() == ("files", [("/" if os.name == "nt" else "") + Path(f).as_posix() for f in files])  # a Mac's paths, also when this runs on Windows
    desk.put_picture(b"\x89PNG12")
    assert desk.peek() == ("picture", b"\x89PNG12") and not desk.closed_to_me()
    monkeypatch.setattr(native, "clip_open", lambda: False)
    assert desk.peek() == ("", None) and "Paste from Other Apps" in desk.closed_to_me()


# ---------- the calendar ----------
class Event:
    MeetingStatus, IsRecurring, AllDayEvent, Location, Body = 0, False, False, "", ""

    def __init__(self, store, subject="", start=None, minutes=60):
        self.store, self.Subject, self._start, self.Duration = store, subject, start, minutes
        self._e = types.SimpleNamespace(setStartDate_=lambda d: setattr(self, "_start", d))

    EntryID = property(lambda s: s.Subject)
    End = property(lambda s: s._start + timedelta(minutes=s.Duration - s.AllDayEvent))
    Start = property(lambda s: s._start, lambda s, when: setattr(s, "_start", when.replace(tzinfo=None)))

    def Save(self):
        self.store.events = [e for e in self.store.events if e is not self] + [self]

    def Delete(self):
        self.store.events.remove(self)


class Store:
    def __init__(self):
        self.events = []

    def between(self, start, end):
        return sorted((e for e in self.events if e.Start < end and e.End > start), key=lambda e: e.Start)

    def new(self):
        return Event(self)

    date = staticmethod(lambda when: when)


def test_the_calendar_uses_outlooks_own_words():
    store = Store()
    c = MacCalendar(store=store)
    at = datetime.now().replace(hour=16, minute=0, second=0, microsecond=0) + timedelta(days=1)
    assert c.add_event("Dentist", at.isoformat(), 30).startswith("Added Dentist to your calendar")
    assert "Dentist at 4 PM" in c.calendar("tomorrow")
    assert "5 PM" in c.change_event("dentist", start=at.replace(hour=17).isoformat()) and store.events[0].Start.hour == 17
    assert store.events[0].Duration == 30
    c.find_event("dentist")
    assert "is cancelled" in c.delete_event() and not store.events
    assert c.events(at, at + timedelta(hours=1)) == []


def test_calendar_changes_can_be_undone():
    store = Store()
    c = MacCalendar(store=store)
    at = datetime.now().replace(hour=16, minute=0, second=0, microsecond=0) + timedelta(days=1)
    c.add_event("Dentist", at.isoformat(), 30)
    added = c.last_change
    c.change_event("dentist", start=at.replace(hour=17).isoformat())
    moved = c.last_change
    assert (added["do"], moved["do"]) == ("calendar_add", "calendar_change")
    c.undo_change(moved["was"], moved["now"])
    assert store.events[0].Start == at
    c.find_event("dentist")
    c.delete_event()
    assert c.last_change["do"] == "calendar_delete" and not store.events
    assert "is back on your calendar" in c.undo_delete(c.last_change["was"]) and store.events[0].Start == at
    c.undo_add(added["now"])
    assert not store.events


class EKEvent:
    """macOS's own, as far as its dates go."""
    def __init__(self, title="", start=None, end=None, whole=False):
        self.title_, self.start, self.end, self.whole = title, start, end, whole

    title, startDate, endDate, isAllDay = (lambda s: s.title_), (lambda s: s._at(s.start)), (lambda s: s._at(s.end)), (lambda s: s.whole)
    eventIdentifier, location, notes, hasRecurrenceRules, hasAttendees = lambda s: "e", lambda s: "", lambda s: "", lambda s: False, lambda s: False
    _at = staticmethod(lambda d: types.SimpleNamespace(timeIntervalSince1970=d.timestamp))

    def setTitle_(self, t): self.title_ = t
    def setStartDate_(self, d): self.start = d
    def setEndDate_(self, d): self.end = d
    def setAllDay_(self, whole): self.whole = whole


@pytest.mark.parametrize("change", [{"subject": "Beach"}, {"start": "2027-01-15T00:00"}])
def test_an_all_day_event_stays_one_day_long_when_changed(change):
    from jarvis.mac.calendar import _Event

    day, saved = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(days=2), []
    store = types.SimpleNamespace(date=lambda when: when, save=saved.append)
    ek = EKEvent("School trip", day, day + timedelta(hours=23, minutes=59, seconds=59), True)
    store.between = lambda start, end: [_Event(store, ek)]
    c = MacCalendar(store=store)
    c._events = lambda *a, **k: [_Event(store, ek)]
    c.change_event("school trip", **change)
    assert saved and ek.whole and ek.end.date() == ek.start.date()
    c.undo_change(c.last_change["was"], c.last_change["now"])
    assert (ek.title_, ek.start, ek.whole) == ("School trip", day, True) and ek.end.date() == day.date()


def test_an_email_with_a_file_isnt_written_as_it_cant_go_on():
    from jarvis.actions import Action, ActionRunner, Plan

    written = []
    mail = types.SimpleNamespace(chrome=types.SimpleNamespace(chrome="chrome"), has_draft=False, draft=lambda *a: written.append(a) or "Shall I send it?", open_draft=lambda: None, last_sent=lambda: None)
    said = ActionRunner(object(), MacCalendar(store=Store(), mail=mail)).run(Plan(actions=[Action("email_draft", to="Sara Haddad", subject="Lab", text="Hi", files=__file__)]))
    assert "can't attach files to an email on this computer, so I haven't written it" in said and not written


def test_undoing_a_screenshot(world, tmp_path, monkeypatch):
    from jarvis import deeds_kept

    shot, gone = tmp_path / "Screenshot 2026-12-23 at 03.00.00.png", []
    shot.write_bytes(b"png")
    monkeypatch.setattr(deeds_kept, "IS_MAC", True)
    monkeypatch.setattr(mac_pc, "screenshots", lambda: tmp_path)
    monkeypatch.setattr(deeds_kept, "files_how", lambda brain, paths: list(paths))
    monkeypatch.setattr(deeds_kept, "_files", lambda brain, how: gone.extend(how))
    deeds_kept._screenshot(None, {"at": shot.stat().st_mtime})
    assert gone == [shot]
    with pytest.raises(ActionError):
        deeds_kept._screenshot(None, {"at": 5.0})


def test_how_loud_the_mac_is(world, pc):
    world.answers["get volume settings"] = "40,true"
    assert pc.volume_now() == (40, True)
    world.answers["get volume settings"] = "missing value,missing value"
    assert pc.volume_now() is None


def test_the_full_voice_when_the_small_one_makes_no_sound(monkeypatch, tmp_path):
    from jarvis import voice_out

    made = []

    def kokoro(voice, speed, lang, model, folder, device):
        made.append(model)
        if "int8" in model:
            raise ValueError("zero-size array")
        return types.SimpleNamespace(voice=voice, provider="CPUExecutionProvider")
    monkeypatch.setattr(voice_out, "KokoroSpeaker", kokoro)
    monkeypatch.setattr(voice_out, "onnx_providers", lambda device: ["CPUExecutionProvider"])
    monkeypatch.setattr(voice_out, "IS_MAC", True)
    voice_out.make_speaker({}, lambda p: tmp_path)
    assert made == ["kokoro-v1.0.int8.onnx", "kokoro-v1.0.onnx"]


def test_what_is_imported_from_the_macs_own_code_is_there():
    """Much of it is imported only when it's needed on a Mac, so a wrong name would go unnoticed anywhere else."""
    import ast
    import importlib.util
    from pathlib import Path

    root, wrong = Path(__file__).parents[1], []
    for file in (root / "jarvis").rglob("*.py"):
        package = file.relative_to(root).with_suffix("").parts[:-1]
        for node in ast.walk(ast.parse(file.read_text(encoding="utf-8"))):
            if not isinstance(node, ast.ImportFrom) or not node.level:
                continue
            name = ".".join([*package[:len(package) - node.level + 1], *([node.module] if node.module else [])])
            if name.startswith("jarvis.mac"):
                module = importlib.import_module(name)
                wrong += [f"{file.name}: {name}.{a.name}" for a in node.names
                          if not hasattr(module, a.name) and not (hasattr(module, "__path__") and importlib.util.find_spec(f"{name}.{a.name}"))]
    assert not wrong


# ---------- full control ----------
def test_what_macos_still_has_to_allow(world, pc, monkeypatch):
    from jarvis.mac import setup

    asked = []
    monkeypatch.setattr(setup, "_keys", lambda: asked.append("keys"))
    monkeypatch.setattr(setup, "_screen", lambda: asked.append("screen"))
    assert pc.ask_for_control() == "" and not asked
    monkeypatch.setattr(native, "may_see", lambda: False)
    said = pc.ask_for_control()
    assert "Screen Recording" in said and "Accessibility" not in said and asked == ["screen"] and world.did[-1][1].endswith("Privacy_ScreenCapture")
    monkeypatch.setattr(native, "may_control", lambda: False)
    said = pc.ask_for_control()
    assert "under Accessibility and under Screen Recording" in said and world.did[-1][1].endswith("Privacy_Accessibility")


def test_the_macs_own_lock_screen_counts(pc, monkeypatch):
    from jarvis.actions import ActionRunner

    monkeypatch.setattr(native, "session_state", lambda: (True, False))
    assert pc.locked() and ActionRunner(pc, None)._locked()
    monkeypatch.setattr(native, "session_state", lambda: (False, False))
    assert not pc.locked() and not ActionRunner(pc, None)._locked()


def test_an_app_is_known_by_its_own_name_on_a_mac_in_another_language(world, pc):
    """macOS says "Kalender" for Calendar.app there, and the list of apps says Calendar."""
    world.apps = [(80, "Kalender", "/System/Applications/Calendar.app")]
    assert pc.running("calendar") == ["Kalender"] and pc.close("calendar") == ["Kalender"] and world.did == [("quit", 80)]
    assert pc.running("music") == []
