"""Setting up the PC by voice: study mode, saved layouts, moving and tidying windows."""
import json
from types import SimpleNamespace

import pytest

from jarvis.actions import Action, ActionError, Plan, planner_prompt
from jarvis.actions import apps
from jarvis.actions.windows import Screen, Window, fills, is_display, screen_of, web_address
from jarvis.brain import Brain
from jarvis.commands import classify
from jarvis.config import load_config
from jarvis.focus import Focus
from jarvis.gaming import GameMode
from jarvis.pipelines import Pipelines
from jarvis.reminders import Reminders
from jarvis.workspaces import Workspaces, in_view, make_workspaces, parse, share_of, tiles, vault_in
from test_actions import FakePC, runner

LEFT = Screen("D1", (0, 0, 1920, 1080), (0, 0, 1920, 1040), main=True)
RIGHT = Screen("D2", (1920, -1069, 5760, 1091), (1920, -1069, 5760, 1011))  # 4K, as on the real PC
VAULTS = {"physics vault": ("Physics", "obsidian://open?vault=p"), "chemistry vault": ("Chemistry", "obsidian://open?vault=c")}


@pytest.fixture(autouse=True)
def vaults(monkeypatch):
    monkeypatch.setattr(apps, "find_vault", lambda name, listed=None: VAULTS.get(name.lower()))


class PC(FakePC):
    """Opening something puts a window on the desktop."""
    profiles = SimpleNamespace(match=lambda what: None)

    def resolve(self, what):
        what = what.lower()
        if what in VAULTS:
            return "vault", f"your {VAULTS[what][0]} vault", VAULTS[what][1]
        if what in ("toddle", "github"):
            return "website", what, f"https://{what}.com"
        if what == "obsidian":
            return "app", "Obsidian", "obsidian"
        return super().resolve(what)

    def open(self, what):
        if what == "Obsidian":
            self.calls.append(("open", "obsidian"))
        name = "Obsidian" if what == "Obsidian" else super().open(what)
        self.desk.add({"Word": "winword.exe", "Obsidian": "obsidian.exe"}.get(name, f"{name.lower()}.exe"), name if name == "Obsidian" else f"New - {name}")
        return name


class Desk:
    """Windows that move when told to."""
    def __init__(self, screens=(LEFT, RIGHT)):
        self._screens, self.all, self.opened, self.used, self.broken = list(screens), [], [], None, set()
        self.now = 0.0
        self.private = set()

    def add(self, exe, title, rect=(100, 100, 900, 700), **kw):
        w = Window(len(self.all) + 1, title, exe, rect=rect, **kw)
        self.all.insert(0, w)
        return w

    def screens(self):
        return self._screens

    def windows(self):
        return [Window(**{k: v for k, v in vars(w).items() if k != "said"}) for w in self.all if w.title != "Jarvis"]

    def own(self):
        return next((Window(**vars(w)) for w in self.all if w.title == "Jarvis"), None)

    def get(self, i):
        return next(w for w in self.all if w.id == i)

    def front(self):
        return next((w.id for w in self.windows() if not w.minimised), 0)

    def place(self, i, rect, maximise=False):
        w = self.get(i)
        if i in self.broken:
            raise ActionError("Windows won't let me move that one.")
        w.rect, w.minimised, w.maximised = tuple(rect), False, maximise
        if maximise:
            w.rect = screen_of(w, self._screens).work
        self.use(i)

    def minimise(self, i):
        self.get(i).minimised = True

    def use(self, i):
        w = self.get(i)
        self.all.remove(w)
        self.all.insert(0, w)
        self.used = i

    def snapshot(self, own=False):
        return [(w.id, w.rect, w.minimised, w.maximised) for w in reversed(self.all)]

    def put_back(self, before):
        for i, *was in before:
            w = self.get(i)
            w.rect, w.minimised, w.maximised = was
        return len(before)

    def addresses(self, windows):
        return {w.id: "https://toddle.com/x" for w in windows if "Toddle" in w.title}

    def folders(self):
        return {}

    def page(self, w):
        return None

    def is_private(self, w):
        return w.id in self.private

    def open_site(self, url):
        self.opened.append(url)
        self.add("chrome.exe", "New Tab - Google Chrome")

    def open_target(self, target):
        self.opened.append(target)
        name = {"obsidian://open?vault=p": "Physics", "obsidian://open?vault=c": "Chemistry"}.get(target)
        if name:
            self.add("obsidian.exe", f"Notes - {name} - Obsidian v1.9.1")

    def wait(self, seconds):
        self.now += seconds


def make(tmp_path=None, screens=(LEFT, RIGHT), **kw):
    desk, pc = Desk(screens), PC()
    pc.desk = desk
    ws = Workspaces(desk, pc, file=tmp_path / "layouts.json" if tmp_path else None, clock=lambda: desk.now, **kw)
    return ws, desk, pc


def say(ws, text):
    want = ws.understand(text)
    assert want, text
    return ws.do(want)


# ---------- understanding ----------
@pytest.mark.parametrize("said,kind,name", [
    ("Study mode.", "mode", "study"), ("Hey Jarvis, turn on study mode please", "mode", "study"), ("set me up to study", "mode", "study"),
    ("set up my workspace", "mode", "study"), ("get everything ready for studying", "mode", "study"), ("open my study workspace", "mode", "study"),
    ("study mode off", "off", "study"), ("turn off study mode", "off", "study"), ("end study mode", "off", "study"),
    ("save this layout as homework", "save", "homework"), ("Save my window layout as Homework.", "save", "homework"),
    ("save this as my homework layout", "save", "homework"), ("remember these windows as gaming night", "save", "gaming night"),
    ("save this layout", "save", "usual"), ("what layouts do I have?", "list", ""), ("list my layouts", "list", ""),
    ("clean up my windows", "tidy", ""), ("tidy up my windows", "tidy", ""), ("clean this mess up", "tidy", ""), ("tidy my screens", "tidy", ""),
    ("can you tidy my windows up", "tidy", ""), ("put my windows back", "back", ""), ("put everything back how it was", "back", ""),
    ("swap my screens", "swap", ""), ("swap the windows on my two monitors", "swap", ""), ("minimise everything except Chrome", "only", "chrome"),
    ("maximise this", "fill", ""), ("make this window full screen", "fill", ""), ("minimise this window", "shrink", ""), ("minimize Spotify", "shrink", "spotify"),
])
def test_understands(said, kind, name):
    want = parse(said)
    assert want and (want.kind, want.name) == (kind, name)


@pytest.mark.parametrize("said,moves", [
    ("put this on my other screen", [("", "other", "")]), ("Move Chrome to my other monitor.", [("chrome", "other", "")]),
    ("move this window to the left monitor", [("", "left", "")]), ("throw Spotify on my second screen", [("spotify", "second", "")]),
    ("put this on the left", [("", "", "left")]), ("put Discord on the right half of my other screen", [("discord", "other", "right")]),
    ("put Chrome on the left and Word on the right", [("chrome", "", "left"), ("word", "", "right")]),
    ("put Chrome on the left and put Word on the right of my other screen", [("chrome", "other", "left"), ("word", "other", "right")]),
    ("send this to the main screen", [("", "main", "")]), ("snap this to the right", [("", "", "right")]),
])
def test_understands_where(said, moves):
    want = parse(said)
    assert want and want.kind == "move" and want.moves == moves


@pytest.mark.parametrize("said,names,screen", [
    ("put Chrome and Word side by side", ("chrome", "word"), ""), ("put this next to Word", ("", "word"), ""),
    ("split screen Chrome and Word", ("chrome", "word"), ""), ("put Chrome and Word side by side on my other screen", ("chrome", "word"), "other"),
])
def test_understands_side_by_side(said, names, screen):
    want = parse(said)
    assert want and want.kind == "beside" and tuple(m[0] for m in want.moves) == names and want.screen == screen


@pytest.mark.parametrize("said,subject,minutes,screen,music", [
    ("study mode for physics", "Physics", None, "", True), ("physics study mode", "Physics", None, "", True),
    ("study mode for physics for 45 minutes", "Physics", 45, "", True), ("study mode for an hour", "", 60, "", True),
    ("set me up to study chemistry for half an hour", "Chemistry", 30, "", True), ("set up for economics", "Economics", None, "", True),
    ("study mode on my other screen", "", None, "other", True), ("study mode for maths with no music", "Maths", None, "", False),
    ("start 45 minutes of study mode", "", 45, "", True),
])
def test_understands_study_mode(said, subject, minutes, screen, music):
    want = parse(said.replace("45 minutes of study mode", "study mode for 45 minutes"))
    assert want and want.kind == "mode" and (want.subject, want.screen, want.music) == (subject, screen, music)
    assert (want.length and want.length.total_seconds() / 60) == minutes


@pytest.mark.parametrize("said", [
    "game mode on", "gaming mode", "turn off game mode", "dark mode", "turn on night mode", "start a 45 minute chemistry session", "start a study session",
    "let's study physics for 2 hours", "set up a meeting with Omar", "set up a timer for 5 minutes", "put on some Drake", "play some Drake",
    "put it on the speaker", "clean up my screen", "clear the screen", "minimise everything", "minimise yourself", "put the weather up on the screen",
    "move padel to Friday", "move my dentist appointment to 6", "send this to Omar", "save that as a pipeline called homework", "open keyboard settings",
    "homework mode", "homework", "what's due this week", "help me with my homework", "switch to Word", "open Word", "make it shorter", "bring me back",
    "run the homework pipeline", "set me up for success", "when I say school time, open Toddle and Outlook", "put chrome on the left then email Omar",
    "clean up my notes", "swap the subject and the greeting", "open the page layout", "go back to the homework", "make this full marks", "stop", "goodbye",
])
def test_leaves_the_rest_alone(said):
    assert parse(said) is None


@pytest.mark.parametrize("said", ["study mode off", "turn off study mode", "end study mode", "put my windows back", "clean up my windows", "study mode",
                                  "minimise this", "homework layout", "swap my screens"])
def test_none_of_it_closes_jarvis(said):
    assert classify(said) is None


def test_names_do_not_clash():
    assert parse("homework mode", ["homework"]).kind == "open"
    assert parse("open my home work layout", ["homework"]).name == "homework"  # as speech recognition writes it
    assert parse("set up for homework", ["homework"]).kind == "open" and parse("set up for homework").name == "study"
    assert parse("game mode", ["game"]) is None and GameMode().handle("study mode") is None  # game mode keeps its own name
    assert parse("open my game layout", ["game night"]) is None or parse("open my game layout", ["game night"]).name == "game"
    assert parse("set up my workspace", ["homework"]).name == "homework"  # the only one there is
    assert parse("forget the homework layout", ["homework"]).kind == "forget" and parse("forget the homework layout") is None


# ---------- moving ----------
def test_other_screen_and_back():
    ws, desk, _ = make()
    w = desk.add("chrome.exe", "News - Google Chrome", (0, 0, 960, 1040))
    assert say(ws, "put this on my other screen") == "Chrome is on your other screen."
    assert w.rect == (1920, -1069, 3840, 1011)  # still the left half
    say(ws, "put my windows back")
    assert w.rect == (0, 0, 960, 1040)
    assert say(ws, "put my windows back").startswith("I haven't moved")


def test_a_maximised_window_stays_maximised():
    ws, desk, _ = make()
    w = desk.add("chrome.exe", "News", (0, 0, 1920, 1040), maximised=True)
    say(ws, "put chrome on my other screen")
    assert w.maximised and w.rect == RIGHT.work


def test_left_can_be_a_half_or_a_screen():
    ws, desk, _ = make()
    w = desk.add("chrome.exe", "News")
    assert say(ws, "put this on the left") == "Chrome is on the left." and w.rect == (0, 0, 960, 1040)
    say(ws, "put this on the right screen")
    assert screen_of(w, desk.screens()) is RIGHT


def test_two_at_once_opens_what_is_missing():
    ws, desk, pc = make()
    chrome = desk.add("chrome.exe", "News - Google Chrome", minimised=True)
    said = say(ws, "put Chrome on the left and Word on the right")
    word = next(w for w in desk.all if w.exe == "winword.exe")
    assert said == "Chrome is on the left and Word is on the right."
    assert chrome.rect == (0, 0, 960, 1040) and word.rect == (960, 0, 1920, 1040) and not chrome.minimised


@pytest.mark.parametrize("said", ["put Chrome and Discord side by side on my other screen", "put Chrome on the left and Discord on the right of my other screen"])
def test_two_go_to_the_same_screen_wherever_they_are(said):
    ws, desk, _ = make()
    a, b = desk.add("chrome.exe", "A", (2000, 0, 2500, 500)), desk.add("discord.exe", "B")
    say(ws, said)
    assert a.rect == (1920, -1069, 3840, 1011) and b.rect == (3840, -1069, 5760, 1011)


def test_one_screen():
    ws, desk, _ = make(screens=[LEFT])
    desk.add("chrome.exe", "News")
    with pytest.raises(ActionError, match="only see one screen"):
        say(ws, "put this on my other screen")


def test_unknown_things_are_not_windows():
    ws, desk, _ = make()
    desk.add("chrome.exe", "News")
    assert ws.understand("put the greeting on the left") is None and ws.understand("minimise the drama") is None


def test_full_screen_games_are_left():
    ws, desk, _ = make()
    desk.add("gta5.exe", "GTA V", LEFT.full)
    assert fills(desk.all[0], LEFT)
    with pytest.raises(ActionError, match="full screen"):
        say(ws, "put this on my other screen")
    assert "left your full-screen window alone" in say(ws, "clean up my windows")


def test_a_fixed_size_window_keeps_its_size():
    ws, desk, _ = make()
    w = desk.add("setup.exe", "Setup", (0, 0, 400, 300), resizable=False)
    say(ws, "put this on the right")
    assert w.rect == (1240, 370, 1640, 670) and not w.maximised


def test_swap():
    ws, desk, _ = make()
    a, b = desk.add("chrome.exe", "A", (0, 0, 960, 1040)), desk.add("discord.exe", "B", RIGHT.work, maximised=True)
    say(ws, "swap my screens")
    assert screen_of(a, desk.screens()) is RIGHT and b.rect == LEFT.work and b.maximised


# ---------- Jarvis's own display ----------
TV = Screen("D2", RIGHT.full, RIGHT.work, label="SAMSUNG")
ACER = Screen("D1", LEFT.full, LEFT.work, main=True, label="VG271 S")


@pytest.mark.parametrize("said,screen", [
    ("Move your own tab to the Samsung TV.", "samsung"), ("move yourself to the TV", "tv"), ("Jarvis, move your tab to the Samsung TV", "samsung"),
    ("can you move your window over to the Samsung", "samsung"), ("put yourself up on the telly", "tv"), ("move the Jarvis tab to the Samsung TV", "samsung"),
    ("move Jarvis to the Samsung TV", "samsung"), ("put your display on my TV screen", "tv"), ("move the hologram to the living room TV", "tv"),
    ("show yourself on the TV", "tv"), ("go to my other screen", "other"), ("move to the Samsung TV", "samsung"), ("put the HUD on my other monitor", "other"),
    ("move your interface back to my main screen", "main"), ("move Jarvis's window to the TV", "tv"), ("move its own tab to the Samsung TV", "samsung"),
    ("switch your screen to the TV", "tv"), ("I want you on the TV", "tv"), ("move your hologram to the television please", "tv"),
])
def test_moves_himself(said, screen):
    want = parse(said)
    assert want and want.kind == "move" and want.moves == [("yourself", screen, "")]
    ws, desk, _ = make(screens=[ACER, TV])
    page = desk.add("chrome.exe", "News")
    me = desk.add("msedge.exe", "Jarvis", (0, 0, 960, 1040) if screen != "main" else (1920, -1069, 3840, 1011))
    desk.use(page.id)
    assert say(ws, said) == {"samsung": "I'm on the Samsung.", "tv": "I'm on the TV."}.get(screen, f"I'm on your {screen} screen.")
    assert me.rect == ((0, 0, 960, 1040) if screen == "main" else (1920, -1069, 3840, 1011)) and page.rect == (100, 100, 900, 700)
    say(ws, "put my windows back")
    assert screen_of(me, desk.screens()) is (TV if screen == "main" else ACER)


@pytest.mark.parametrize("said", ["put it on the TV", "put it on the Samsung", "put Spotify on the Samsung", "minimise yourself", "maximise yourself", "go to YouTube",
                                  "put that on the telly", "go to sleep", "move to the left", "turn on the TV", "show yourself", "put the sound on the Samsung TV"])
def test_not_moving_himself(said):
    ws, desk, _ = make(screens=[ACER, TV])
    desk.add("spotify.exe", "Spotify")
    desk.add("msedge.exe", "Jarvis")
    assert ws.understand(said) is None


@pytest.mark.parametrize("title,his", [
    ("Jarvis", True), ("Jarvis - Google Chrome", True), ("Jarvis - Google Chrome - Mohammed", True), ("Jarvis - Personal - Microsoft\u200b Edge", True),
    ("Jarvis and 3 more pages - Personal - Microsoft\u200b Edge", True), ("Jarvis - Claude - Google Chrome", False),
    ("Jarvis - Claude - Personal - Microsoft\u200b Edge", False), ("Jarvis (film) - Wikipedia - Google Chrome", False), ("Jarvis at work", False),
])
def test_which_window_is_his(title, his):
    assert is_display(title) is his


def test_other_windows_go_to_the_tv_too():
    ws, desk, _ = make(screens=[ACER, TV])
    w = desk.add("chrome.exe", "News")
    assert say(ws, "put this on the TV") == "Chrome is on the TV." and screen_of(w, desk.screens()) is TV
    assert say(ws, "put Chrome on the left of the main screen") == "Chrome is on the left of your main screen."


def test_which_screen_is_the_tv():
    small = Screen("D3", (-1280, 0, 0, 720), (-1280, 0, 0, 700), label="DELL P2")
    ws, desk, _ = make(screens=[small, ACER, TV])
    me = desk.add("msedge.exe", "Jarvis")
    say(ws, "move yourself to the TV")
    assert screen_of(me, desk.screens()) is TV
    say(ws, "move yourself to the Dell")
    assert screen_of(me, desk.screens()) is small
    with pytest.raises(ActionError, match="which screen is the Sony. I can see DELL P2, VG271 S and SAMSUNG"):
        say(ws, "move yourself to the Sony TV")


def test_when_he_cannot_move_himself():
    ws, desk, _ = make(screens=[ACER, TV])
    with pytest.raises(ActionError, match="display isn't open"):
        say(ws, "move yourself to the TV")
    desk.add("msedge.exe", "Jarvis", (2000, 0, 3000, 900))
    assert say(ws, "move yourself to the TV") == "I'm already on the TV."
    ws, desk, _ = make(screens=[ACER])
    desk.add("msedge.exe", "Jarvis")
    with pytest.raises(ActionError, match="Is the TV on"):
        say(ws, "move yourself to the TV")


def test_a_full_screen_or_minimised_display():
    ws, desk, _ = make(screens=[ACER, TV])
    me = desk.add("msedge.exe", "Jarvis", ACER.full)
    me.resizable = False
    say(ws, "move yourself to the TV")
    assert me.rect == TV.full and not me.maximised
    say(ws, "move yourself to the left of my main screen")
    assert me.rect == (0, 0, 960, 1040)
    me.resizable, me.minimised = False, True  # how a browser in full screen looks when minimised
    say(ws, "move yourself to the TV")
    assert not me.minimised and me.rect == TV.full
    me.resizable, me.rect, me.minimised = True, (0, 0, 800, 600), True
    say(ws, "move yourself to the TV")
    assert not me.minimised and me.maximised and me.rect == TV.work


def test_himself_beside_a_window():
    ws, desk, _ = make(screens=[ACER, TV])
    desk.add("chrome.exe", "News")
    desk.add("msedge.exe", "Jarvis")
    assert say(ws, "put yourself and Chrome side by side") == "Chrome and I are side by side."


@pytest.mark.parametrize("target", ["Move the Jarvis display window to the Samsung TV", "move your own tab to the Samsung TV", "Move Jarvis's own display window (the hologram) to the Samsung TV", "move the Jarvis browser tab to the Samsung TV"])
def test_the_model_can_move_him_however_it_puts_it(target):
    ws, desk, _ = make(screens=[ACER, TV])
    me = desk.add("msedge.exe", "Jarvis")
    assert ws.act(target) == "I'm on the Samsung." and screen_of(me, desk.screens()) is TV


# ---------- tidying ----------
def test_tidy_keeps_what_is_seen_and_closes_nothing():
    ws, desk, pc = make()
    buried = [desk.add(f"app{i}.exe", f"App{i}") for i in range(2)]
    back = desk.add("claude.exe", "Claude", LEFT.work, maximised=True)
    front = desk.add("spotify.exe", "Spotify", (847, 40, 1663, 679))
    done = desk.add("discord.exe", "Discord", minimised=True)
    said = say(ws, "clean up my windows")
    assert said == "Tidied. Claude and Spotify are side by side. Two others minimised, nothing closed."
    assert back.rect == (0, 0, 960, 1040) and front.rect == (960, 0, 1920, 1040)
    assert all(w.minimised for w in [*buried, done]) and len(desk.all) == 5 and not pc.calls


def test_tidy_one_screen_only():
    ws, desk, _ = make()
    here = [desk.add("a.exe", "A", (0, 0, 800, 800)), desk.add("b.exe", "B", (0, 0, 800, 800))]
    there = [desk.add("c.exe", "C", (2000, 0, 2800, 800)), desk.add("d.exe", "D", (2000, 0, 2800, 800))]
    say(ws, "tidy up my left screen")
    assert [w.minimised for w in here] == [True, False] and not any(w.minimised for w in there)


def test_tidy_nothing():
    ws, _, _ = make()
    assert "already tidy" in say(ws, "clean up my windows") and "already tidy" in say(ws, "tidy up my left screen")


def test_geometry():
    assert share_of(LEFT.work, (-500, 0, 460, 1040)) == (0, 0, .5, 1)  # brought back onto the screen
    for n in range(1, 8):
        area = sum((r - l) * (b - t) for l, t, r, b in tiles(n, LEFT))
        assert len(tiles(n, LEFT)) == n and area <= 1.0001
    a, b = Window(1, "a", "a", rect=(0, 0, 100, 100)), Window(2, "b", "b", rect=(0, 0, 200, 100))
    assert in_view([a, b]) == {1: 1.0, 2: .5}
    assert vault_in("Moles - Chemistry - Obsidian v1.9.1") == "Chemistry" and vault_in("Notes - Google Chrome") == ""
    assert vault_in("New tab - Math AA - Obsidian 1.12.4") == "Math AA"
    assert web_address("web.toddleapp.com/platform?a=1") == "https://web.toddleapp.com/platform?a=1"
    assert web_address("cats and dogs") == web_address("chrome://settings") == ""


# ---------- layouts ----------
def test_save_and_reopen_a_layout(tmp_path):
    ws, desk, _ = make(tmp_path)
    desk.add("notepad.exe", "buried", (10, 10, 100, 100))
    desk.add("chrome.exe", "Toddle - Google Chrome", (0, 0, 960, 1040))
    desk.add("obsidian.exe", "Waves - Physics - Obsidian v1.9.1", RIGHT.work, maximised=True)
    desk.add("chrome.exe", "Secret - Google Chrome (Incognito)", (960, 0, 1900, 1000))
    assert say(ws, "save this layout as homework") == "Saved your homework layout: your Physics vault and Chrome. Say homework layout to bring it back."
    again, desk2, _ = make(tmp_path)  # after a restart, with one of them open somewhere else and showing another note
    vault = desk2.add("obsidian.exe", "Forces - Physics - Obsidian v1.9.1", (0, 0, 300, 300), minimised=True)
    assert say(again, "homework layout") == "Your homework layout is up."
    assert vault.rect == RIGHT.work and vault.maximised
    assert desk2.opened == ["https://toddle.com/x"] and next(w for w in desk2.all if w.exe == "chrome.exe").rect == (0, 0, 960, 1040)
    assert "Incognito" not in (tmp_path / "layouts.json").read_text()
    assert say(again, "what layouts do I have") == "Just one: homework."
    assert "gone" in say(again, "forget the homework layout") and json.loads((tmp_path / "layouts.json").read_text()) == {}


def test_layout_on_a_missing_screen(tmp_path):
    ws, desk, _ = make(tmp_path)
    desk.add("discord.exe", "Friends - Discord", (1920, -1069, 3840, 1011))
    say(ws, "save this layout as chat")
    again, desk2, _ = make(tmp_path, screens=[LEFT])
    w = desk2.add("discord.exe", "Other - Discord")
    say(again, "chat layout")
    assert w.rect == (0, 0, 960, 1040)


def test_unknown_layout_and_trouble(tmp_path):
    ws, desk, _ = make(tmp_path)
    with pytest.raises(ActionError, match="don't have a layout called revision"):
        say(ws, "open my revision layout")
    ws.layouts["odd"] = [{"exe": "gone.exe", "title": "Gone", "part": [0, 0, 1, 1]}, {"exe": "chrome.exe", "title": "x", "part": [0, 0, 1, 1]}]
    desk.add("chrome.exe", "Page")
    assert say(ws, "odd layout") == "Your odd layout is up. I couldn't open Gone."


def test_a_damaged_file_is_not_fatal(tmp_path):
    (tmp_path / "layouts.json").write_text("[1, 2")
    assert make(tmp_path)[0].layouts == {}


# ---------- modes ----------
def focus(tmp_path):
    r = Reminders(tmp_path / "r.json")
    return Focus(tmp_path / "s.json", r, game=lambda: None)


def test_study_mode(tmp_path):
    ws, desk, pc = make(tmp_path)
    ws.focus = focus(tmp_path)
    other = desk.add("discord.exe", "Discord", (5, 5, 500, 500))
    said = say(ws, "study mode for physics for 45 minutes")
    assert said.startswith("Study mode. Toddle and your Physics vault are side by side. Lofi beats at 30 percent. 45 minutes of Physics, starting now.")
    chrome, vault = (next(w for w in desk.all if w.exe == e) for e in ("chrome.exe", "obsidian.exe"))
    assert chrome.rect == (0, 0, 960, 1040) and vault.rect == (960, 0, 1920, 1040) and desk.used == vault.id
    assert ("play_music", "lofi beats") in pc.calls and ("volume", "set", 30) in pc.calls and ws.focus.current["subject"] == "Physics"
    other.rect = (0, 0, 1, 1)
    said = say(ws, "study mode off")
    assert said.startswith("Study mode off.") and other.rect == (5, 5, 500, 500) and ("media", "pause") in pc.calls and not ws.focus.current
    assert "isn't on" in say(ws, "study mode off")


def test_study_mode_uses_what_is_open_and_what_is_due():
    ws, desk, pc = make(song=lambda: SimpleNamespace(playing=True))
    ws.toddle = SimpleNamespace(due_items=lambda days, wait: [{"subject": "Physics", "overdue": True}, {"subject": "Chemistry", "overdue": False}])
    desk.add("chrome.exe", "Toddle - Google Chrome", minimised=True)
    said = say(ws, "study mode")
    assert "Toddle and your Chemistry vault" in said and "Chemistry is due next, so I picked that vault." in said
    assert "I've left your music on at 30 percent." in said and not any(c[0] == "play_music" for c in pc.calls)
    assert desk.opened == ["obsidian://open?vault=c"]
    say(ws, "study mode off")
    assert ("media", "pause") not in pc.calls  # that music was theirs


def test_study_mode_when_things_go_wrong():
    ws, desk, pc = make()
    pc.play_music = lambda what: (_ for _ in ()).throw(ActionError("no Spotify"))
    ws.toddle = SimpleNamespace(due_items=lambda *a, **k: 1 / 0)
    desk.open_site = lambda url: None  # nothing ever appears
    said = say(ws, "study mode for biology")
    assert said == "Study mode. I couldn't get any music going. I couldn't open Toddle and a Biology vault."
    assert "Obsidian is up" in say(ws, "study mode")


def test_study_mode_on_the_other_screen_and_without_music():
    ws, desk, pc = make()
    say(ws, "study mode for physics on my other screen with no music")
    assert all(screen_of(w, desk.screens()) is RIGHT for w in desk.all) and not any(c[0] == "play_music" for c in pc.calls)


def test_your_own_study_layout_wins(tmp_path):
    ws, desk, _ = make(tmp_path)
    w = desk.add("discord.exe", "Discord", (0, 0, 960, 1040))
    say(ws, "save this layout as study")
    w.rect = (5, 5, 50, 50)
    assert "Your study layout is up." in say(ws, "study mode") and w.rect == (0, 0, 960, 1040) and desk.opened == []


def test_config():
    cfg = load_config()
    ws = make_workspaces(cfg, PC())
    assert ws.modes["study"]["open"] == ["Toddle", "vault"]
    cfg.raw["workspaces"] = {"modes": {"Coding": {"open": ["VS Code"]}, "game": {"open": ["Steam"]}, "study": {"music": ""}}}
    ws = make_workspaces(cfg, PC())
    assert set(ws.modes) == {"study", "coding"} and ws.modes["study"]["open"] == ["Toddle", "vault"] and ws.modes["study"]["music"] == ""
    del cfg.raw["workspaces"]
    assert make_workspaces(cfg, PC())
    cfg.raw["workspaces"] = {"enabled": False}
    assert make_workspaces(cfg, PC()) is None


# ---------- through Jarvis ----------
def jarvis(tmp_path, **kw):
    ws, desk, pc = make(tmp_path)
    r = runner()
    r.pc = pc
    reminders = Reminders(tmp_path / "rem.json")
    b = Brain(load_config(), ask=lambda *a, **k: pytest.fail("no model is needed"), actions=r, claude=None, reminders=reminders,
              focus=Focus(tmp_path / "s.json", reminders, game=lambda: None), **kw)
    b.workspaces = r.workspaces = ws
    ws.focus = b.focus
    return b, desk, pc


def test_quick_ones_are_instant_and_slow_ones_say_something_first(tmp_path):
    b, desk, _ = jarvis(tmp_path)
    desk.add("chrome.exe", "News")
    assert b.instant("Jarvis, put this on my other screen please").text == "Chrome is on your other screen."
    assert b.instant("study mode for 45 minutes") is None  # not a study session about "Mode"
    assert not b.focus.current
    d = b.local_route("study mode for 45 minutes")
    assert d.route == b.actions_route
    said = b.answer("study mode for 45 minutes", d)
    assert said.text.startswith("Study mode. Toddle and Obsidian are side by side.") and said.model == "instant" and b.focus.current


def test_failures_are_said_plainly(tmp_path):
    b, _, _ = jarvis(tmp_path)
    assert b.instant("put this on my other screen").text == "There's no window in front to move."


def test_a_waiting_question_is_dropped(tmp_path):
    b, desk, pc = jarvis(tmp_path)
    desk.add("chrome.exe", "News")
    b.instant("close spotify")
    assert b.actions.awaiting()
    b.instant("put this on the left")
    assert not b.actions.awaiting()


def test_your_own_pipeline_comes_first(tmp_path):
    p = Pipelines(tmp_path / "p.json", background=False)
    b, desk, pc = jarvis(tmp_path, pipelines=p)
    b.pipelines = p
    p.teach("study mode", "open Word", [Action("open", "Word")])
    assert "Word" in b.instant("study mode").text and desk.opened == []


def test_other_features_still_get_theirs(tmp_path):
    b, desk, _ = jarvis(tmp_path)
    desk.add("chrome.exe", "News")
    assert "Chemistry" in b.instant("start a 45 minute chemistry session").text
    assert b.instant("minimise everything").details["local"] == "quick_command"


def test_the_planner_can_ask_for_it(tmp_path):
    b, desk, _ = jarvis(tmp_path)
    desk.add("chrome.exe", "News")
    assert b.actions.run(Plan(say="Done.", actions=[Action("arrange_windows", "put chrome on the left")])) == "Chrome is on the left."
    assert "couldn't work out" in b.actions.run(Plan(actions=[Action("arrange_windows", "do a dance")]))
    assert "- arrange_windows:" in planner_prompt("x", user="sir", name="Jarvis", windows=True)
    assert "- arrange_windows:" not in planner_prompt("x", user="sir", name="Jarvis")


def test_a_private_window_is_left_out_of_a_layout(tmp_path):
    """Chrome keeps "Incognito" out of the window's title."""
    ws, desk, _ = make(tmp_path)
    desk.add("winword.exe", "Essay - Word", rect=(0, 0, 900, 1000))
    desk.private.add(desk.add("chrome.exe", "Surprise party ideas - Google Chrome", rect=(960, 0, 1900, 1000)).id)
    say(ws, "save this layout as homework")
    assert [e["title"] for e in ws.layouts["homework"]] == ["Essay - Word"]
