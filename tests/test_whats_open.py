""" "Where was I?": noting what is open, and bringing it back."""
import json
import types
from datetime import datetime

import pytest

import test_workspaces
from test_workspaces import vaults  # noqa: F401  (stand-in vaults, for every test here)
from jarvis.actions.windows import Page, page_title, private, tab_open
from jarvis.whats_open import JUST_CLOSED, LOOK_SECONDS, PAUSE, Eyes, WhatsOpen, _page_name, asked, span

EVENING = datetime(2026, 12, 22, 21, 0).timestamp()  # a Tuesday
CHEM = "https://www.khanacademy.org/moles"
DOC = "https://docs.google.com/document/d/1/edit"


class Desk(test_workspaces.Desk):
    """Browser windows with tabs: `pages` is window -> [(title, address), ...], the first in front."""
    def __init__(self):
        super().__init__()
        self.pages, self.hidden = {}, set()

    def browser(self, *tabs, exe="chrome.exe", rect=(0, 0, 960, 1040)):
        w = self.add(exe, "", rect=rect, path="C:\\chrome.exe")
        self.pages[w.id] = list(tabs)
        return self.show(w, tabs[0][0])

    def show(self, w, title):
        tabs = self.pages[w.id]
        tabs.sort(key=lambda t: t[0] != title)
        self.get(w.id).title = f"{title} - Google Chrome"
        self.use(w.id)
        return w

    def close(self, w):
        self.all = [x for x in self.all if x.id != w.id]

    def page(self, w):
        if w.id in self.hidden or not self.pages.get(w.id):
            return None
        tabs = self.pages[w.id]
        return Page(tabs[0][1], tabs[0][0], tuple(f"{t} - Memory usage - 90 MB" for t, _ in tabs), "Profile 4")

    def open_sites(self, urls, profile="", exe=""):
        self.opened.append((*urls, profile))
        self.browser(*[(f"Page {u}", u) for u in urls])

    def open_target(self, target):
        self.opened.append(target)
        if "file=" in target:
            self.add("obsidian.exe", "Elasticity - Physics - Obsidian v1.9.1")
        else:
            self.add("winword.exe", f"{target.replace(chr(92), '/').split('/')[-1].split('.')[0]} - Word")


class Office:
    def __init__(self):
        self.paths, self.went = {}, []

    def front(self, program):
        return self.paths.get(program, ("", 0))

    def go_to(self, path, place):
        self.went.append((path, place))
        return True


class World:
    def __init__(self, tmp_path):
        self.ws, _, self.pc = test_workspaces.make(tmp_path)
        self.desk = self.ws.desktop = self.pc.desk = Desk()
        self.ws.clock = lambda: self.desk.now
        self.file, self.time, self.boot, self.office = tmp_path / "open.json", EVENING, 1000.0, Office()
        self.docs = tmp_path / "docs"
        self.docs.mkdir()
        self.start()

    def start(self):
        self.watch = WhatsOpen(Eyes(self.desk, None, self.office), file=self.file, clock=lambda: self.time, booted=lambda: self.boot)
        self.ws.whats_open = self.watch

    def essay(self, name="Macbeth essay.docx", place=420):
        path = self.docs / name
        path.write_text("x")
        self.office.paths["Word"] = (str(path), place)
        return self.desk.add("winword.exe", f"{path.stem} - Word", rect=(960, 0, 1920, 1040))

    def work(self, minutes=5):
        for _ in range(int(minutes * 60 / LOOK_SECONDS)):
            self.time += LOOK_SECONDS
            self.watch.look()

    def use(self, w, minutes=5):
        self.desk.use(w.id)
        self.work(minutes)

    def next_day(self):
        """The PC off overnight, with nothing open in the morning."""
        self.watch.close()
        self.time, self.boot = datetime(2026, 12, 23, 15, 0).timestamp(), 90000.0
        self.desk.all, self.desk.opened = [], []
        self.start()

    def say(self, text):
        want = self.ws.understand(text)
        assert want and want.kind == "where", text
        return self.ws.do(want)


@pytest.fixture
def world(tmp_path):
    return World(tmp_path)


# ---------- understanding ----------
@pytest.mark.parametrize("said,do,when", [
    ("Where was I?", "open", ""), ("hey Jarvis, where was I yesterday?", "open", "yesterday"), ("Where did I leave off?", "open", ""), ("pick up where I left off", "open", ""),
    ("take me back to what I was doing before school", "open", "before school"), ("reopen what I had open last night", "open", "last night"), ("Open everything I was working on yesterday", "open", "yesterday"),
    ("bring back my tabs", "open", ""), ("reopen the files and pages I had open", "open", ""), ("put back everything I had up on Monday", "open", "monday"), ("open what I was working on", "open", ""),
    ("bring back everything from last time", "open", "last time"), ("let's pick up where I left off before my break", "open", "before my break"),
    ("What was I working on last night?", "tell", "last night"), ("what was I doing yesterday", "tell", "yesterday"), ("what did I have open?", "tell", ""), ("What pages did I have open on Friday?", "tell", "friday"),
    ("bring it back", "again", ""), ("open them all", "again", ""), ("forget what I had open", "forget", ""), ("Stop keeping track of what I open.", "off", ""), ("don't track what I open", "off", ""),
    ("start keeping track of what I open again", "on", "")])
def test_understood(said, do, when):
    ask = asked(said)
    assert ask and (ask.do, ask.when) == (do, when)


@pytest.mark.parametrize("said", [
    "where were we?", "where am I?", "where was I born?", "open the document I was working on", "open the thing I was working on", "what was I saying?", "what was I doing", "what did I do yesterday?", "what did you do today",
    "open Chrome", "forget that", "stop", "where was I in the biology booklet", "remind me where I was at 5", "what am I working on for physics", "undo that", "start tracking my sleep"])
def test_not_this(said):
    assert asked(said) is None


def test_days():
    now = datetime(2026, 12, 23, 1, 30)  # Tuesday night, still
    assert span("yesterday", now) == (datetime(2026, 12, 21, 4), datetime(2026, 12, 22, 4))
    noon = datetime(2026, 12, 23, 12)
    assert span("last night", noon) == (datetime(2026, 12, 22, 17), datetime(2026, 12, 23, 4))
    assert span("wednesday", noon)[0] == datetime(2026, 12, 16, 4) and span("last monday", noon)[0] == datetime(2026, 12, 21, 4)
    assert span("last time", noon) is None and span("", noon) is None


# ---------- browser windows ----------
@pytest.mark.parametrize("name,hidden", [  # as Windows gives them, seen on a real one
    ("Apple page - Google Chrome", False), ("Apple page - Google Chrome - Person 1", False), ("Apple page - Google Chrome - Sara (school)", False), ("Apple page - Microsoft Edge", False),
    ("Apple page - Google Chrome (Incognito)", True), ("Apple page - Microsoft Edge (InPrivate)", True), ("Apple page - Google Chrome (Guest)", True), ("Page - Google Chrome (متصفح مخفي)", True),
    ("Something with no browser in it", True), ("", True)])
def test_private_windows_are_told_by_their_full_name(name, hidden):
    assert private(name) is hidden


def test_titles():
    assert page_title("(3) Moles - Google Chrome - Person 1") == "Moles" and page_title("Moles - Khan Academy - Microsoft\u200b Edge") == "Moles - Khan Academy"
    assert tab_open("Moles", ["Moles - Memory usage - 19.6 MB"]) and tab_open("Moles", ["(2) Moles"]) and not tab_open("Moles", ["Molesworth"])
    assert _page_name("Moles and molar mass - Chemistry - Khan Academy") == "Moles and molar mass" and _page_name("Inbox | Outlook") == "Inbox on Outlook"


# ---------- bringing it back ----------
def test_the_next_day(world):
    chrome = world.desk.browser(("Moles", CHEM), ("Physics IA", DOC))
    world.work()
    world.desk.show(chrome, "Physics IA")
    world.work()
    world.use(world.essay())
    world.next_day()
    said = world.say("Where was I?")
    assert said == "You left off in Macbeth essay, yesterday at 9:15 PM. I've put it back up, with Physics IA and Moles."
    # One window with both tabs, the last used in front, in the profile it was in; the essay last, so it ends up in front.
    assert world.desk.opened == [(DOC, CHEM, "Profile 4"), str(world.docs / "Macbeth essay.docx")]
    assert world.office.went == [(str(world.docs / "Macbeth essay.docx"), 420)]
    front, behind = world.desk.windows()
    assert front.title == "Macbeth essay - Word" and front.rect == (960, 0, 1920, 1040) and behind.rect == (0, 0, 960, 1040)


def test_only_one_thing(world):
    world.use(world.essay())
    world.next_day()
    assert world.say("Where was I?") == "You left off in Macbeth essay, yesterday at 9:05 PM. It is back up, at the place you were."


def test_a_note_opens_in_its_vault(world):
    world.use(world.desk.add("obsidian.exe", "Moments - Physics - Obsidian v1.9.1"), 2)
    world.desk.get(1).title = "Elasticity - Physics - Obsidian v1.9.1"
    world.work(2)
    world.next_day()
    assert "Elasticity" in world.say("Where was I?") and world.desk.opened == ["obsidian://open?vault=p&file=Elasticity"]


def test_told_then_brought_back(world):
    world.use(world.essay())
    world.next_day()
    assert world.say("What was I working on last night?") == "Yesterday at 9:05 PM, you had Macbeth essay up. Say bring it back and I'll open it."
    assert not world.desk.opened
    assert "back up" in world.say("bring it back") and len(world.desk.opened) == 1
    assert world.ws.understand("bring it back") is None  # only straight after


def test_open_it_is_not_about_these_once_something_else_was_asked(world):
    world.use(world.essay())
    world.next_day()
    world.say("What was I working on last night?")
    world.ws.understand("what's the weather")
    assert world.ws.understand("open it") is None


def test_what_was_done_with_is_left_closed(world):
    early = world.essay("Old worksheet.docx")
    world.use(early, 3)
    world.desk.close(early)
    world.use(world.desk.browser(("Moles", CHEM)), 30)
    world.next_day()
    assert "worksheet" not in world.say("Where was I?") and world.desk.opened == [(CHEM, "Profile 4")]


def test_closing_everything_at_the_end_is_not_being_done_with_it(world):
    essay, chrome = world.essay(), world.desk.browser(("Moles", CHEM))
    world.use(essay, 20)
    world.use(chrome, 20)
    world.desk.close(essay)
    world.work(1)
    world.desk.close(chrome)
    world.desk.add("spotify.exe", "Spotify")
    world.work(1)
    world.next_day()
    world.say("Where was I?")
    assert len(world.desk.opened) == 2


def test_a_tab_gone_on_to_another_page_is_not_two(world):
    w = world.desk.browser(("Moles", CHEM))
    world.work(3)
    world.desk.pages[w.id] = [("Atoms", CHEM + "2")]
    world.desk.show(w, "Atoms")
    world.work(3)
    world.next_day()
    world.say("Where was I?")
    assert world.desk.opened == [(CHEM + "2", "Profile 4")]


def test_a_title_that_counts_is_the_same_tab(world):
    w = world.desk.browser(("Inbox (4) - Mail", "https://mail.example.com/a"), ("Moles", CHEM))
    world.work(3)
    world.desk.pages[w.id] = [("Inbox (5) - Mail", "https://mail.example.com/a"), ("Moles", CHEM)]
    world.desk.show(w, "Moles")
    world.work(3)
    assert not any("gone" in e for e in world.watch.sessions[-1]["things"])


def test_videos_stay_closed(world):
    world.use(world.desk.browser(("Beam deflection - YouTube", "https://www.youtube.com/watch?v=1")))
    world.use(world.essay())
    world.next_day()
    said = world.say("Where was I?")
    assert said.endswith("I've left the video off: Beam deflection.") and len(world.desk.opened) == 1


def test_a_file_that_has_gone(world):
    world.use(world.essay())
    world.next_day()
    (world.docs / "Macbeth essay.docx").unlink()
    assert "couldn't open Macbeth essay" in world.say("Where was I?") and not world.desk.opened


def test_a_file_that_runs_is_never_started(world):
    world.use(world.essay("setup.bat"))
    assert not world.watch.sessions
    world.watch.sessions = [{"start": 1, "end": EVENING, "boot": 1, "worked": 100, "things": [
        {"kind": "file", "key": str(world.docs / "setup.bat"), "name": "setup", "app": "Word", "site": "", "title": "setup", "secs": 90, "at": 100, "when": EVENING, "win": 1, "exe": "winword.exe"}]}]
    world.time += PAUSE * 2
    world.desk.all = []
    assert "couldn't open" in world.say("Where was I?") and not world.desk.opened


def test_still_open_after_a_break(world):
    essay = world.essay()
    world.use(essay)
    world.time += PAUSE + 60
    world.desk.add("spotify.exe", "Spotify")
    assert world.say("Where was I?") == "You left off in Macbeth essay, at 9:05 PM. It's still open."
    assert not world.desk.opened and world.desk.front() == essay.id


def test_in_the_middle_of_things(world):
    essay = world.essay()
    world.use(essay, 20)
    world.desk.add("spotify.exe", "Spotify")
    assert world.say("Where was I?") == "You were in Macbeth essay. It's in front of you." and world.desk.front() == essay.id
    world.desk.close(essay)  # Word crashed
    assert "back up" in world.say("Where was I?") and len(world.desk.opened) == 1


def test_just_started_means_the_time_before(world):
    world.use(world.essay(), 20)
    world.next_day()
    world.use(world.desk.browser(("Moles", CHEM)), 2)
    assert "Macbeth essay, yesterday" in world.say("Where was I?")


def test_a_day_with_nothing(world):
    world.use(world.essay())
    world.next_day()
    assert world.say("reopen what I had open on Friday") == "I don't have anything from Friday, sir."
    world.watch.sessions = []
    assert world.say("Where was I?") == "I don't have anything from before now, sir."


# ---------- what is kept ----------
def test_what_is_never_noted(world):
    heard = []
    world.watch.listeners.append(lambda thing, when: heard.append(thing))
    for title, url in (("Sign in", "https://accounts.google.com/v3/signin"), ("Log in", "https://toddleapp.com/login"), ("My bank", "https://online.arabbank.jo/home"), ("Pay", "https://shop.com/checkout/1"),
                       ("Reset", "https://x.com/r?token=abc"), ("Typing", "how do magnets work"), ("Me", "https://me:secret@x.com/")):
        w = world.desk.browser((title, url))
        world.work(1)
        world.desk.close(w)
    hidden = world.desk.browser(("Surprise party", "https://party.com"))
    world.desk.hidden.add(hidden.id)
    world.work(1)
    world.desk.close(hidden)
    world.desk.add("keepass.exe", "Passwords - KeePass")
    world.work(1)
    assert not world.watch.sessions and not heard and not world.file.exists()


def test_not_in_a_game_or_while_away(world):
    world.essay()
    world.watch.playing = lambda: True
    world.work()
    world.watch.playing, world.watch.away = (lambda: False), lambda: True
    world.work()
    assert not world.watch.sessions


def test_listeners_hear_of_each_new_thing_once(world):
    heard = []
    world.watch.listeners += [lambda *a: 1 / 0, lambda thing, when: heard.append(thing and (thing.kind, thing.app, thing.site, when.hour))]
    world.use(world.essay(), 2)
    chrome = world.desk.browser(("Moles", CHEM))
    world.use(chrome, 2)
    world.use(world.desk.add("spotify.exe", "Spotify"), 2)
    world.use(chrome, 2)
    page = ("page", "Chrome", "khanacademy.org", 21)
    assert heard == [("file", "Word", "", 21), page, ("app", "Spotify", "", 21), page]
    world.desk.hidden.add(chrome.id)
    world.work(2)
    assert heard[4:] == [None]  # so nobody goes on thinking the page is still in use


def test_forgotten_and_turned_off(world):
    world.use(world.essay())
    assert "Forgotten" in world.say("forget what I had open") and not json.loads(world.file.read_text())["sessions"]
    world.say("stop keeping track of what I open")
    world.work()
    world.start()  # and it stays off
    world.work()
    assert not world.watch.sessions and "not keeping track" in world.say("Where was I?")
    world.say("start keeping track of what I open")
    world.work()
    assert world.watch.sessions


def test_a_week_and_no_more(world):
    world.use(world.essay())
    world.time += 8 * 86400
    world.work(1)
    assert len(world.watch.sessions) == 1


def test_a_broken_file_is_no_trouble(world):
    world.file.write_text("[1, 2")
    world.start()
    assert not world.watch.sessions


def test_it_is_not_shared_with_the_other_computer():
    from pathlib import Path

    import jarvis.shared

    assert "jarvis_open" not in Path(jarvis.shared.__file__).read_text(encoding="utf-8")


def test_through_jarvis(world, tmp_path, monkeypatch):
    """Nobody else takes these, and no model is asked."""
    import together

    (tmp_path / "all").mkdir()
    brain, _ = together.everything(tmp_path / "all", monkeypatch)
    brain.workspaces = brain.actions.workspaces = world.ws
    brain.whats_open = world.watch
    world.use(world.essay())
    world.next_day()
    assert "Macbeth essay" in together.owner(brain, "What was I working on last night?")
    assert "back up" in together.owner(brain, "bring it back")
    world.desk.all = []
    assert "left off in Macbeth essay" in together.owner(brain, "Hey Jarvis, where was I?")
    assert "I've stopped" in together.owner(brain, "stop keeping track of what I open")
    assert "keep track" in together.owner(brain, "start keeping track of what I open")
    assert "Forgotten" in together.owner(brain, "forget what I had open")
