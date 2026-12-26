"""Holding a whole desktop, using only stand-in windows, files and Office programs."""
import sys
from urllib.parse import urlsplit
from urllib.request import url2pathname

import pytest

from jarvis.actions.pc import ActionError
from jarvis.gaming import GameMode
from jarvis.held_place import HeldPlace, asked
from jarvis.saved import Open
from jarvis.whats_open import Eyes, WhatsOpen
from test_mac import world, pc  # noqa: F401  (stand-in macOS)
from test_whats_open import Desk
from test_workspaces import LEFT, RIGHT, jarvis, make, vaults  # noqa: F401


@pytest.fixture
def place(tmp_path):
    ws, _, pc = make(tmp_path)
    desk = ws.desktop = pc.desk = Desk()
    ws.clock = lambda: desk.now
    held = HeldPlace(ws, ws.held.file, booted=lambda: 123)
    return held, desk


@pytest.mark.parametrize("said", ["hold my place", "Jarvis, hold my place, I'm going to play.", "I’m switching to gaming",
                                  "hold my place while I am going to watch a film", "please keep my place", "hold my place for a minute", "I'm going to play, so hold my place"])
def test_hold_phrases(place, said):
    held, _ = place
    assert asked(said, held.ws, False)[0] == "hold"


@pytest.mark.parametrize("said", ["I'm gaming now", "game mode on", "I'm gaming", "I'm about to start gaming", "I'm finished gaming",
                                  "welcome back", "welcome me back", "start a study session", "resume my study session", "study mode",
                                  "what was that site I saw on Tuesday", "put my windows back", "party's over", "undo that", "yes",
                                  "I'm switching to gaming headphones", "hold my place in the queue", "hold my place and send my essay",
                                  "I'm back from school", "back to work on my essay", "what are you holding against me",
                                  "forget my place on the team", "where was I yesterday", "hold my place I'm going to play music"])
def test_not_a_request_for_a_place(place, said):
    held, _ = place
    assert asked(said, held.ws, False) is None and asked(said, held.ws, True) is None


def test_the_whole_desktop_and_the_same_window_in_front_after_jarvis_restarts(place):
    held, desk = place
    for i in range(12):  # fully overlapping, more than a named layout keeps
        desk.add("editor.exe", f"Essay {i}", rect=(1910, -101, 2901, 432), minimised=i == 5)
    maximised = desk.add("excel.exe", "Budget - Excel", rect=RIGHT.work, maximised=True)
    desk.front = lambda: 3  # the first window in z-order needn't have the keyboard
    before = desk.snapshot()
    assert "holding your place" in held.handle("hold my place") and all(w.minimised for w in desk.all)
    between = desk.add("game.exe", "A game")
    assert "first place" in held.handle("hold my place") and not between.minimised
    fresh = HeldPlace(held.ws, held.file, booted=lambda: 123)
    for w in desk.all:
        w.rect = (2, 3, 100, 90)
    assert "back where they were" in fresh.handle("I'm back")
    assert desk.used == 3 and maximised.maximised and not between.minimised
    assert {w.id: (w.rect, w.minimised, w.maximised) for w in desk.all if w != between} == {i: (r, m, x) for i, r, m, x in before}
    assert not fresh.file.exists() and not desk.opened


def test_private_unreadable_and_sensitive_windows_never_reach_disk_or_speech(place):
    held, desk = place
    normal = desk.browser(("Moles", "https://example.com/chemistry"), ("Secret tab title", "https://example.com/login"))
    normal.minimised = True
    desk.hidden.add(desk.browser(("Secret private", "https://example.com/private")).id)
    desk.browser(("Secret sign in", "https://example.com/sign-in"))
    desk.browser(("Secret password", "https://accounts.example.com/"))
    desk.browser(("Sign in to Secret", "https://example.com/"))
    desk.browser(("Secret key", "https://example.com/page?token=123"))
    desk.add("bitwarden.exe", "Secret vault")
    desk.add("safari.exe", "Secret unknown")
    desk.add("winword.exe", "Notes - Word")
    said = held.handle("hold my place")
    kept = held.file.read_text()
    assert "example.com/chemistry" in kept and "private" in said
    assert "secret" not in (kept + said + held.handle("what are you holding?")).lower()
    assert all(w.minimised for w in desk.all)
    held.handle("forget my place")
    assert not held.file.exists() and held.handle("back to work") is None


def test_private_windows_come_back_too_without_being_written_down(place):
    held, desk = place
    desk.add("editor.exe", "Essay")
    secret = desk.browser(("Secret private", "https://example.com/private"))
    desk.hidden.add(secret.id)
    was = secret.rect
    held.handle("hold my place")
    assert secret.minimised and "Secret" not in held.file.read_text()
    secret.rect = (2, 3, 100, 90)
    assert "back where they were" in held.handle("bring everything back")
    assert not secret.minimised and secret.rect == was and not desk.opened


def test_reboot_reopens_exact_things_and_leaves_a_reused_handle_alone(place, tmp_path):
    held, desk = place
    essay = tmp_path / "Essay.docx"
    essay.touch()
    folder = tmp_path / "Homework"
    folder.mkdir()
    word = desk.add("winword.exe", "Essay - Word", rect=(50, 60, 800, 500))
    desk.add("explorer.exe", "Homework", minimised=True)
    desk.add("obsidian.exe", "Elasticity - Physics - Obsidian v1.9.1")
    desk.browser(("Moles", "https://example.com/moles"), rect=RIGHT.work)
    desk.folders = lambda: {2: str(folder)}
    held.open_docs = lambda: [Open("Word", essay.name, str(essay), True)]
    assert "Essay in Word isn't saved" in held.handle("hold my place")
    desk.all.clear()
    other = desk.add("winword.exe", "Other essay - Word")
    assert other.id == word.id
    open_target = desk.open_target
    def open_again(target):
        if target == str(folder):
            desk.opened.append(target)
            desk.add("explorer.exe", "Homework")
        else:
            open_target(target)
    desk.open_target = open_again
    fresh = HeldPlace(held.ws, held.file, booted=lambda: 456)
    assert "back where they were" in fresh.handle("where was I?")
    assert set(desk.opened) == {str(essay), str(folder), "obsidian://open?vault=p&file=Elasticity", ("https://example.com/moles", "Profile 4")}
    assert next(w for w in desk.all if w.title == "Homework").minimised and other.rect != word.rect
    assert desk.get(desk.used).exe == "chrome.exe"


def test_unsaved_title_missing_file_and_retry(place, tmp_path):
    held, desk = place
    path = tmp_path / "Draft.txt"
    path.touch()
    desk.add("notepad.exe", "*Draft.txt - Notepad")
    held.document = lambda w: (str(path), 0)
    assert "Draft.txt in Notepad isn't saved" in held.handle("hold my place")
    path.unlink()
    desk.all.clear()
    assert "couldn't bring back Draft" in held.handle("bring it all back") and held.file.exists()
    path.touch()
    desk.open_target = lambda p: desk.add("notepad.exe", "Draft.txt - Notepad")
    assert "back where they were" in held.handle("pick up my place")
    assert not held.file.exists()


def test_full_screen_game_keeps_focus_until_it_is_safe(place):
    held, desk = place
    desk.add("editor.exe", "Essay")
    held.handle("hold my place")
    game = desk.add("game.exe", "A game", rect=LEFT.full)
    assert "full screen" in held.handle("back to work")
    assert desk.front() == game.id and not game.minimised and held.file.exists()
    game.rect = (50, 50, 300, 300)
    assert "back where they were" in held.handle("back to work") and not game.minimised


@pytest.mark.parametrize("name", ["homework", "coding"])
def test_only_named_layout_or_mode_opens_after_minimising(place, name):
    held, desk = place
    window = desk.add("notepad.exe", "Notes")
    if name == "homework":
        held.ws.act("save this layout as homework")
        action = held.ws._restore
        def restore(named):
            assert window.minimised
            return action(named)
        held.ws._restore = restore
    else:
        held.ws.modes[name] = {"open": ["Word"]}
    assert name in held.handle(f"I'm switching to {name}").lower()
    assert held.place and not all(w.minimised for w in desk.all)


def test_failed_write_keeps_windows_up_and_a_failed_minimise_is_reported(place, monkeypatch):
    held, desk = place
    w = desk.add("editor.exe", "Essay")
    held.file.with_suffix(".new").mkdir()
    assert "couldn't" in held.handle("hold my place") and not w.minimised and not held.place
    held.file.with_suffix(".new").rmdir()
    def failed(i):
        raise ActionError("Busy")
    monkeypatch.setattr(desk, "minimise", failed)
    assert "wouldn't minimise" in held.handle("hold my place") and held.place and not w.minimised


def test_real_routing_and_unrelated_yes(tmp_path):
    b, desk, pc = jarvis(tmp_path)
    desk.add("notepad.exe", "Essay")
    b.gaming = GameMode()
    b.gaming._force = lambda on: None
    for phrase in ("I'm gaming now", "game mode on"):
        assert "Game mode on" in b.instant(phrase).text and not b.workspaces.held.place
    assert "Chemistry" in b.instant("start a 45 minute chemistry session").text
    b.instant("pause the session")
    assert b.instant("back to work").details["local"] == "study"
    b.instant("pause the session")
    assert b.instant("I'm back").details["local"] == "study"
    assert b.instant("welcome me back").details["local"] == "welcome_back"
    b.workspaces.whats_open = WhatsOpen(Eyes(desk))
    assert b._about_windows("where was I?").kind == "where"
    b.instant("close spotify")
    assert b.actions.awaiting()
    assert b.instant("hold my place").details["local"] == "held_place"
    assert not b.actions.awaiting()
    assert "Essay" in b.instant("what are you holding?").text
    assert b.workspaces.held.handle("yes") is None and not any(c[0] == "close" for c in pc.calls)
    assert b.instant("back to work").details["local"] == "held_place"
    b.instant("hold my place")
    assert b.instant("forget my place").details["local"] == "held_place"


def test_back_uses_an_offer_only_until_the_next_command(place):
    held, desk = place
    desk.add("notepad.exe", "Essay")
    hist = held.ws.whats_open = WhatsOpen(Eyes(desk), clock=lambda: 100)
    hist._told = (100, [])
    assert held.handle("bring it all back") is None and hist.asked("bring it all back").do == "again"
    held.handle("hold my place")
    assert not hist.asked("yes bring them all back")
    assert "back where they were" in held.handle("bring it all back")
    assert "not holding" in held.handle("bring it all back")


def test_changed_browser_page_is_left_open_and_the_held_page_reopens(place):
    held, desk = place
    w = desk.browser(("Draft", "https://example.com/draft"))
    held.handle("hold my place")
    w.minimised = False
    desk.pages[w.id] = [("Draft", "https://example.com/another")]
    assert "back where they were" in held.handle("I'm back")
    assert desk.opened == [("https://example.com/draft", "Profile 4")]
    assert desk.used != w.id and desk.pages[w.id][0][1].endswith("/another")


def test_undo_restores_only_the_hold_that_made_the_deed(tmp_path):
    b, desk, _ = jarvis(tmp_path)
    w = desk.add("notepad.exe", "Notes")
    b.instant("hold my place")
    old = b.workspaces.held.place["id"]
    assert "back where they were" in b.instant("undo that").text and not w.minimised
    b.instant("hold my place")
    with pytest.raises(ActionError, match="no longer holding"):
        b.workspaces.held.undo(old)
    assert w.minimised


def test_windows_native_placement_round_trip(place, monkeypatch):
    import sys
    from contextlib import nullcontext
    from types import SimpleNamespace
    from jarvis.actions.windows import Desktop

    held, desk = place
    w = desk.add("notepad.exe", "Notes", minimised=True)
    placement = (2, 2, (-1, -1), (-1, -1), (40, 50, 800, 600))
    desk.snapshot = lambda: [(w.id, placement, None)]
    held.handle("hold my place")
    calls = []
    monkeypatch.setitem(sys.modules, "win32gui", SimpleNamespace(SetWindowPlacement=lambda *a: calls.append(a), error=OSError))
    monkeypatch.setitem(sys.modules, "win32con", SimpleNamespace(SW_SHOWMINIMIZED=2, SW_SHOWMINNOACTIVE=7, SW_SHOWMAXIMIZED=3))
    win = Desktop(None)
    win.windows, win._check, win._pixels = lambda own: desk.windows(), lambda i: None, nullcontext
    desk.put_back = win.put_back
    fresh = HeldPlace(held.ws, held.file, booted=lambda: 123)
    assert "back where they were" in fresh.handle("pick up my place")
    assert calls == [(w.id, (2, 7, *placement[2:]))] and desk.used is None


def test_mac_puts_a_window_back_that_was_already_in_the_dock(tmp_path, world, pc, monkeypatch):
    from jarvis.in_front import InFront
    from jarvis.mac.desktop import MacDesktop
    from jarvis.workspaces import Workspaces

    world.window(8, "TextEdit", "Draft.txt", 42, rect=(40, 70, 700, 400), minimised=True)
    world.window(9, "TextEdit", "Essay.txt", 42, rect=(1450, 100, 1850, 600))
    desktop = MacDesktop(pc)
    held = Workspaces(desktop, pc, file=tmp_path / "layouts.json").held
    draft = tmp_path / "Draft.txt"
    draft.touch()
    world.elements[8]["AXDocument"] = draft.as_uri()
    monkeypatch.setattr("jarvis.mac.front_text.Element", lambda element: element)
    if sys.platform == "win32":  # a file's address has a drive in it here, which it hasn't on a Mac
        monkeypatch.setattr("jarvis.mac.front_text.file_of", lambda url: url2pathname(urlsplit(url).path))
    held.document = lambda w: (InFront._mac_document(w), 0)
    held.handle("hold my place")
    assert any(e["key"] == str(draft) for e in held.place["windows"])
    assert world.elements[9]["minimised"] and world.elements[8]["minimised"]
    world.window(8, "TextEdit", "Draft.txt", 42, rect=(10, 20, 500, 300))  # the user took it out of the Dock
    assert "back where they were" in held.handle("bring it all back")
    assert world.elements[8]["rect"] == (40, 70, 700, 400) and world.elements[8]["minimised"]
    assert not world.elements[9]["minimised"] and world.did[-1] == ("front", "Essay.txt")
    assert not any(action[0] in ("keys", "quit", "closed", "typed") for action in world.did)
