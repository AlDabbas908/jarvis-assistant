"""Tab plans, visits and undo in made-up browsers. No browser, window, script or mouse is used."""
from dataclasses import replace
from datetime import datetime
from types import SimpleNamespace

import pytest

from jarvis.actions.pc import ActionError
from jarvis.actions.tab_browser import WindowsTabs
from jarvis.actions.windows import Window
from jarvis.mac.tab_browser import MacTabs
from jarvis.tab_plan import Tab, address, plan


def tab(i, title="Physics lesson", path="lesson", **flags):
    return replace(Tab("chrome.exe", 101, i, str(i), title, f"https://example.com/{path}", False, False, False), **flags)


class Browser:
    may_select = False

    def __init__(self, tabs):
        self.tabs, self.calls, self.opened = list(tabs), [], []
        self.desktop = SimpleNamespace(open_sites=self.opened.append)
        self.before_close = lambda: None
        self.refuse = set()

    def scan(self):
        return self.tabs[:], []

    def read(self, t):
        self.calls.append(("read", t.identity))
        return next((x for x in self.tabs if x.identity == t.identity), None)

    def close(self, t):
        self.before_close()
        self.calls.append(("close", t.identity))
        if t.identity in self.refuse:
            return False
        self.tabs.remove(t)
        return True


@pytest.fixture
def brain(tmp_path):
    from live_tasks import make

    b = make(tmp_path, "claude", ask=lambda *a, **k: pytest.fail("no model for tabs"))[0]
    cleaner = b.tab_cleaner
    cleaner.file = tmp_path / "lists.json"
    cleaner.browser = Browser([tab(1, front=True), tab(2), tab(3, "Shop for shoes", "shoes"), tab(4, "A video", "film")])
    cleaner.now = lambda: datetime(2026, 1, 5, 12)
    return b


def say(brain, text):
    answer = brain.instant(text)
    assert answer is not None, text
    return answer.text


def closes(browser):
    return [i for op, i in browser.calls if op == "close"]


def test_review_edit_save_then_close_and_undo(brain):
    c, b = brain.tab_cleaner, brain.tab_cleaner.browser
    b.tabs.append(tab(5, "Secret", "account?access_token=secret"))
    assert "1 tab" in say(brain, "I have too many tabs")
    assert all(word in brain.stage.card["text"] for word in ("School (2)", "Shopping (1)", "Videos (1)", "tab 2:"))
    assert brain.stage.card["private"] and "Physics lesson" not in brain.stage.about()
    assert "3 tabs" in say(brain, "save and close the rest")
    assert "2 tabs" in say(brain, "leave the shopping ones")
    proposed = brain.stage.card["text"].split("Stay open:")[0]
    assert "tab 3:" not in proposed and "tab 4:" in proposed
    assert not c.file.exists() and b.calls == []
    b.before_close = lambda: len(c.lists()[0]["pages"]) == 2 or pytest.fail("list must be saved first")
    assert "closed 2 tabs" in say(brain, "yes")
    assert closes(b) == ["4", "2"] and "shoes" not in c.file.read_text() and "secret" not in c.file.read_text().lower()
    assert "2 tabs" in say(brain, "bring those tabs back") and b.opened == [[tab(4, path="film").url, tab(2).url]]
    say(brain, "bring those tabs back")
    assert len(b.opened) == 1


def test_only_repeats_and_no(brain):
    say(brain, "clean up my tabs")
    say(brain, "save and close the rest")
    assert "1 tab" in say(brain, "only the repeats")
    say(brain, "no")
    assert not brain.tab_cleaner.file.exists() and not brain.actions.awaiting()


def test_save_failure_and_stale_or_unrelated_yes(brain, tmp_path):
    c = brain.tab_cleaner
    for next_word in ("no", "what time is it?", "show my week"):
        say(brain, "sort out my tabs")
        say(brain, next_word)
        brain.actions.answer_pending("yes")
        assert not c.file.exists() and not closes(c.browser)
    say(brain, "clean up my tabs")
    brain.actions.pending.expires = 0
    brain.actions.answer_pending("yes")
    assert not c.file.exists()
    c.file = tmp_path  # a directory cannot be atomically replaced with this JSON file
    say(brain, "sort out my tabs")
    assert "couldn't save" in say(brain, "yes") and not closes(c.browser)


@pytest.mark.parametrize("change", ["move", "navigate", "rename", "disappear", "front", "pinned", "audible", "keeper"])
def test_checks_again_and_never_adds_a_new_tab(brain, change):
    b = brain.tab_cleaner.browser
    kept, target = b.tabs[:2]
    say(brain, "clean up my tabs")
    if change == "keeper":
        b.tabs[0] = replace(kept, url=kept.url + "/other")
    elif change == "disappear":
        b.tabs.remove(target)
    else:
        flags = {"move": {"slot": 8}, "navigate": {"url": target.url + "/changed"}, "rename": {"title": "Changed"}}
        b.tabs[1] = replace(target, **flags.get(change, {change: True}))
    b.tabs.append(tab(7))
    assert "skipped 1 tab" in say(brain, "yes") and not closes(b)


def test_protected_tabs_and_exact_addresses():
    tabs = [tab(1), tab(2, pinned=True), tab(3, path="lesson#other"), tab(4, title="Lookalike", url=""),
            tab(5, audible=True), tab(6, pinned=None), tab(7, audible=None), tab(8, title="Unsaved draft"),
            tab(9, path="forms/1"), tab(10, path="upload"), tab(11, url="https://docs.google.com/document/1"),
            tab(12, url="https://teams.microsoft.com/l/meetup"), tab(13, url="https://zoom.us/j/4"), tab(14, front=True, path="other")]
    assert plan(tabs) == [(tabs[0], tabs[1])]
    assert {t.slot for t, _ in plan(tabs, rest=True)} == {1, 3}
    for url in ("example.com/a", "file:///example", "https://login.example.com", "https://example.com/a?access_token=s",
                "https://example.com/#code=s", "https://example.com/%63heckout", "https://user@example.com/read", "https://[oops"):
        assert not address(url)


def test_failed_close_is_not_undone_and_does_not_block_another_window(brain):
    b = brain.tab_cleaner.browser
    b.tabs[3] = replace(b.tabs[3], window=102, browser="msedge.exe")
    b.refuse.add("3")
    say(brain, "clean up my tabs")
    say(brain, "save and close the rest")
    assert "closed 1 tab" in say(brain, "yes")
    say(brain, "bring those tabs back")
    assert b.opened == [[tab(4, path="film").url]]


def test_saved_list_by_date_and_delete_the_one_just_named(brain):
    c, b = brain.tab_cleaner, brain.tab_cleaner.browser
    say(brain, "clean up my tabs")
    say(brain, "yes")
    c.now = lambda: datetime(2026, 1, 6)
    b.tabs = [tab(1, "Shop for books", "books", front=True)]
    say(brain, "clean up my tabs")
    say(brain, "yes")
    from jarvis.had_open import make_had_open

    brain.use_had_open(make_had_open(brain.cfg, brain, brain.services))
    assert "1 tab" in say(brain, "open the shopping tabs from yesterday") and b.opened[-1] == [tab(3, path="shoes").url]
    assert "deleted" in say(brain, "delete that list") and len(c.lists()) == 1
    assert "1 tab" in say(brain, "what tabs did you save?") and "books" in brain.stage.card["text"]
    assert "1 tab" in say(brain, "open my saved tabs") and b.opened[-1] == [tab(1, path="books").url]


def test_near_misses_leave_other_features_their_words(brain):
    c = brain.tab_cleaner
    for text in ("clean up my tabs tomorrow", "sort out my downloads", "clean up my windows", "open my tabs",
                 "what tabs did I have open yesterday", "delete that list", "close the shopping tab", "open the shopping list from yesterday",
                 "take a note that I have too many tabs", "open my saved tabs and send them", "bring it back", "only the repeats"):
        assert c.handle(text) is None, text


class FakeStrip:
    def __init__(self):
        self.window = Window(5, "Example - Google Chrome", "chrome.exe")
        self.items = {"1": tab(1, window=5), "2": tab(2, window=5)}
        self.active = "1"
        self.bar = SimpleNamespace(CurrentHasKeyboardFocus=False)
        self.visits = []
        self.private = False

    def allowed(self):
        return not self.private

    def selected(self):
        return self.active

    def select(self, k):
        assert self.allowed()
        self.visits.append(k)
        self.active = k
        return True

    def tab(self, k):
        assert self.allowed()
        return replace(self.items[k], front=k == self.active, url=self.items[k].url if self.active == k else "",
                       audible=False if k == self.active else None)

    def invoke_close(self, k):
        assert self.allowed() and k != self.active
        self.items.pop(k)
        return True


def test_windows_visit_has_its_own_yes_and_restores_front(brain):
    s = FakeStrip()
    desk = SimpleNamespace(windows=lambda: [s.window])
    b = WindowsTabs(desk, strip=lambda desktop, window: s)
    brain.tab_cleaner.browser = b
    assert "briefly select" in say(brain, "clean up my tabs") and not s.visits
    say(brain, "no")
    assert not s.visits
    say(brain, "clean up my tabs")
    assert "close the 1 tab" in say(brain, "yes")
    assert s.visits == ["2", "1"] and s.active == "1" and len(s.items) == 2
    assert "closed 1 tab" in say(brain, "yes")
    assert s.active == "1" and list(s.items) == ["1"]
    s.private = True
    assert b.scan()[0] == []


def test_mac_isolation_permission_unknown_flags_and_safari(monkeypatch):
    from jarvis.mac import ask_to_allow
    import psutil

    calls = []
    def run(pid, op, *args):
        calls.append((pid, op))
        if pid == 4:
            raise ActionError(ask_to_allow("control that app", "Automation"))
        return [["normal", 11, 1, 22, "Physics", "https://example.com/a", 2, -1, -1, [], "Example", 2]]
    apps = [(1, "Safari", ""), (2, "Google Chrome", ""), (3, "Google Chrome", ""), (4, "Microsoft Edge", "")]
    monkeypatch.setattr(psutil, "Process", lambda pid: SimpleNamespace(cmdline=lambda: ["--user-data-dir=jarvis-folder" if pid == 2 else "ordinary"]))
    b = MacTabs(SimpleNamespace(pc=SimpleNamespace(own_chrome=SimpleNamespace(folder="jarvis-folder"))), run=run, running=lambda: apps)
    tabs, notes = b.scan()
    assert calls == [(3, "look"), (4, "look")]
    assert len(tabs) == 1 and not tabs[0].closable and tabs[0].identity == "3.22"
    assert any("Safari" in n for n in notes) and any("Automation" in n for n in notes)


def test_a_missing_or_replaced_card_never_arms_a_close(brain):
    c = brain.tab_cleaner
    say(brain, "sort out my tabs")
    assert brain.answers_question("leave the shopping ones")
    brain.stage.put_up(title="Another question", text="Read this first.")
    say(brain, "yes")
    assert not c.file.exists() and not closes(c.browser)
    brain.stage = None
    assert "couldn't show" in say(brain, "sort out my tabs")
    assert not brain.actions.awaiting()


def test_large_plan_names_the_last_close_and_protects_the_whole_card(brain):
    c = brain.tab_cleaner
    c.browser.tabs = [tab(1, front=True)] + [tab(i, title="A long lesson " + "x" * 90) for i in range(2, 102)]
    say(brain, "sort out my tabs")
    card = brain.stage.card
    assert len(card["text"]) > 12000 and "tab 2:" in card["text"] and "tab 101:" in card["text"]
    assert card["private"] and "long lesson" not in card["about"]
    say(brain, "no")


def test_windows_privacy_uses_the_whole_browser_name():
    from jarvis.actions.tab_browser import Strip

    s = Strip.__new__(Strip)
    s.window = Window(1, "", "chrome.exe")
    s.root = SimpleNamespace(CurrentName="")
    for name in ("Example", "Unknown browser", "Example - Google Chrome (Incognito)", "Example - Google Chrome (Invité)", "Jarvis - Google Chrome"):
        s.root.CurrentName = name
        assert not s.normal()
    s.root.CurrentName = "Example - Google Chrome - Sara"
    assert s.normal()


@pytest.mark.parametrize("name,shown,url,audible", [
    ("Moles", "example.com/moles", "https://example.com/moles", False), ("Moles - Memory usage - 120 MB", "http://example.com/moles", "http://example.com/moles", False),
    ("Moles - Audio playing - Memory usage - 1.2 GB", "example.com/moles", "https://example.com/moles", True), ("Moles", "accounts.example.com/login", "", False),
    ("Moles", "search for moles", "", False)])
def test_windows_reads_the_address_as_the_bar_shows_it(name, shown, url, audible):
    from jarvis.actions.tab_browser import Strip

    def pattern(**has):
        return SimpleNamespace(QueryInterface=lambda _: SimpleNamespace(**has))
    s = Strip.__new__(Strip)
    s.window, s.root = Window(1, "", "chrome.exe"), SimpleNamespace(CurrentName="Moles - Google Chrome - Sara")
    s.m = SimpleNamespace(UIA_ValuePatternId=1, IUIAutomationValuePattern=1, UIA_SelectionItemPatternId=2, IUIAutomationSelectionItemPattern=2)
    s.items = {"1": SimpleNamespace(CurrentName=name, CurrentItemStatus="", GetCurrentPattern=lambda _: pattern(CurrentIsSelected=1))}
    s.bar = SimpleNamespace(CurrentHasKeyboardFocus=False, GetCurrentPattern=lambda _: pattern(CurrentValue=shown))
    s.allowed, s.button = lambda: True, lambda key: object()
    t = s.tab("1")
    assert (t.url, t.audible, t.pinned) == (url, audible, False) and (audible or t.title == "Moles")


@pytest.mark.parametrize("said", ["Clean up my tabs", "tidy my tabs", "organise my browser tabs", "sort my tabs out", "I've got way too many tabs open", "close my duplicate tabs"])
def test_ways_to_ask(brain, said):
    assert "close the" in say(brain, said)
    say(brain, "no")


def test_windows_does_not_read_changing_address_or_answer_a_dialog(monkeypatch):
    s = FakeStrip()
    desk = SimpleNamespace(windows=lambda: [s.window])
    b = WindowsTabs(desk, strip=lambda desktop, window: s)
    original = s.items["2"]
    monkeypatch.setattr("jarvis.actions.tab_browser.time.sleep", lambda _: s.items.update({"2": replace(original, url=original.url + "/new")}))
    assert b.read(original) is None and s.active == "1"
    s.items["2"] = original
    monkeypatch.setattr("jarvis.actions.tab_browser.time.sleep", lambda _: None)
    s.invoke_close = lambda key: True  # the close control opens a Leave site question and the tab remains
    assert not b.close(original) and s.active == "1" and "2" in s.items


def test_mac_rechecks_the_same_script_tab_and_skips_unknown_controls():
    from jarvis.mac import tab_browser as mac

    rows = [["normal", 11, 1, 22, "Physics", "https://example.com/a", 2, -1, -1, [0, 0, 400, 300], "Reading", 2]]
    calls, close = [], [True]

    def script(pid, op, *args):
        calls.append((pid, op, args))
        if op == "close":
            return close
        return rows

    controls = [({"Physics"}, True, 0), ({"Reading"}, True, 1)]
    b = mac.MacTabs(SimpleNamespace(pc=SimpleNamespace()), run=script, running=lambda: [(7, "Google Chrome", "")], flags=lambda *args: controls)
    rows.extend([[mode, 99, 1, 99, "Hidden", "https://example.com/private", 1, 0, 0, [], "Hidden", 1] for mode in ("incognito", None, "guest")])
    visible, _ = b.scan()
    assert len(visible) == 1
    t = visible[0]
    assert t.closable
    controls[0] = ({"Physics", "Audio playing"}, True, 0)
    assert not b.close(t) and all(op != "close" for _, op, _ in calls)
    controls[0] = ({"Physics"}, True, 0)
    rows[0][5] += "/new"
    assert not b.close(t)
    rows[0][5] = t.url
    assert b.close(t) and calls[-1] == (7, "close", ("11", "22", "1", t.url, t.title, "checked"))
    close.clear()
    assert not b.close(t)


def test_mac_ambiguous_rectangle_never_reads_either_windows_tabs(monkeypatch):
    from jarvis.mac import tab_browser as mac

    monkeypatch.setattr(mac.native, "may_control", lambda: True)
    monkeypatch.setattr(mac.native, "ax_windows", lambda pid: {1: "window", 2: "another"})
    monkeypatch.setattr(mac.native, "rect_of", lambda w: (0, 0, 800, 600))
    monkeypatch.setattr(mac.native, "get", lambda *args: pytest.fail("no titles or tabs of an ambiguous window"))
    assert mac.strip_flags(5, [0, 0, 800, 600], "Physics") == []


def test_mac_passes_browser_text_as_arguments_to_a_single_handler(monkeypatch):
    from jarvis.mac import tab_browser as mac

    commands = []
    def stand_in(command, **kwargs):
        commands.append(command)
        return SimpleNamespace(returncode=0, stdout="[]", stderr="")
    monkeypatch.setattr("jarvis.mac.subprocess.run", stand_in)
    url, title = "https://example.com/a?x=1", 'A "quoted"\nlesson'
    assert mac.script(7, "close", "3", "4", "2", url, title, "script") == []
    source = commands[0][2]
    assert source.count("on run argv") == 1 and title not in source and url not in source
    assert commands[0][3:] == ["7", "close", "3", "4", "2", url, title, "script"]


@pytest.mark.parametrize("said, closed", [("Yep, go ahead.", True), ("Yes, do it.", True), ("Sure, Jarvis", True), ("No, don't.", False), ("Leave it", False),
                                          ("Yes, but not the shoes", False), ("Yes, and the other window too", False), ("Hang on", False)])
def test_a_yes_is_heard_as_elsewhere_and_anything_more_is_none(brain, said, closed):
    say(brain, "clean up my tabs")
    answer = brain.instant(said)
    assert bool(closes(brain.tab_cleaner.browser)) is closed is brain.tab_cleaner.file.exists() and (answer or not closed)
    brain.actions.answer_pending("yes")  # and no later yes brings it back
    assert bool(closes(brain.tab_cleaner.browser)) is closed


def test_undo_that_opens_them_again_once(brain):
    b = brain.tab_cleaner.browser
    say(brain, "clean up my tabs")
    say(brain, "yes")
    assert "brought back 1 tab" in say(brain, "undo that") and len(b.opened) == 1
    assert "haven't" in say(brain, "bring those tabs back") and len(b.opened) == 1
    b.tabs.append(tab(2))
    say(brain, "clean up my tabs")
    say(brain, "yes")
    say(brain, "bring those tabs back")
    say(brain, "undo that")
    assert len(b.opened) == 2
