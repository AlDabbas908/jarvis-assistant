"""The clean slate protocol (jarvis/clean_slate.py, jarvis/clean_junk.py) with stand-in windows, folders and a bin. Nothing real is closed or deleted."""
import os
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pytest
from test_file_moves import home, jarvis as brain_with_files, put, tree  # noqa: F401  (fixtures)
from test_whats_open import Desk
from test_workspaces import make as make_ws

from jarvis import clean_junk
from jarvis.actions.pc import ActionError
from jarvis.actions.tab_browser import Strip, WindowsTabs
from jarvis.actions.windows import Window
from jarvis.clean_slate import CleanSlate, asked, change, make_clean_slate
from jarvis.held_place import HeldPlace
from jarvis.saved import Open


class Tabs:
    """What a window's tabs are, or [] where one can't be read."""
    def __init__(self, desk):
        self.desk, self.wrong = desk, set()

    def whole(self, w):
        return [] if w.id in self.wrong else [url for _, url in self.desk.pages[w.id]]


class ClosingDesk(Desk):
    """Windows that go when asked to, but for those in `asks`, which put up a question of their own."""
    def __init__(self):
        super().__init__()
        self.asks, self.closed, self.before_close = set(), [], lambda i: None

    def add(self, *a, **kw):
        w = super().add(*a, **kw)
        w.id = self.n = getattr(self, "n", 0) + 1  # never one that was closed
        w.pid = w.pid or 1000 + w.id
        return w

    def close(self, i):
        self.before_close(i)
        self.closed.append(i)
        if i not in self.asks:
            self.all = [w for w in self.all if w.id != i]


@pytest.fixture
def him(home, brain_with_files, tmp_path):  # noqa: F811
    b = brain_with_files
    ws, _, pc = make_ws(tmp_path)
    desk = ws.desktop = pc.desk = ClosingDesk()
    ws.clock = lambda: desk.now
    b.workspaces = b.actions.workspaces = ws
    held = HeldPlace(ws, tmp_path / "slate.json", booted=lambda: 123)
    held.open_docs, held.document = lambda: [], lambda w: ("", 0)
    slate = b.clean_slate = CleanSlate(b, held, Tabs(desk))
    b.privacy.switches = SimpleNamespace(tells_use=True, read=dict)  # nothing uses the microphone
    slate.apart, slate.wait = False, lambda s: None
    b.stage.bus.watched = lambda: True
    b.stage.window = lambda what: True
    b.sent = []
    publish = b.stage.bus.publish
    b.stage.bus.publish = lambda event, **data: (b.sent.append((event, data)), publish(event, **data))[1]
    b.desk, b.slate, b.held = desk, slate, held
    return b


def say(b, text):
    answer = b.instant(text)
    assert answer is not None, text
    return answer.text


def fireworks(b):
    return sum(e == "fireworks" for e, _ in b.sent)


# ---------- the words ----------
@pytest.mark.parametrize("said", ["Clean slate protocol", "Jarvis, activate the clean slate protocol", "run the Clean Slate protocol, please", "Clean slate!", "give me a fresh desktop",
                                  "initiate clean slate", "give me a clean slate please"])
def test_ways_to_ask(said):
    assert asked(said) == "start"


@pytest.mark.parametrize("said", ["what is the clean slate protocol", "remind me to do the clean slate protocol tonight", "I want to start the year with a clean slate", "clean up my desktop", "stop", "fireworks",
                                  "bring everything back", "play fireworks", "tell Omar clean slate protocol", "close everything"])
def test_near_misses(said):
    assert asked(said) is None


def test_stop_and_back_only_count_when_there_is_something():
    assert asked("stop", on=True) == "stop" and asked("abort the protocol", on=True) == "stop"
    assert asked("bring it all back", held=True) == "back" and asked("bring it all back") is None


# ---------- the whole of it ----------
def test_asks_shows_does_and_undoes_everything(him, home):  # noqa: F811
    desk = him.desk
    chrome = desk.browser(("Moles", "https://example.com/moles"), ("Shoes", "https://example.com/shoes"))
    chat = desk.add("discord.exe", "Friends - Discord", rect=(5, 6, 700, 500))
    put(home / "Downloads", "Worksheet.pdf", "GameSetup.exe", "film.crdownload", "notes.pdf", days=40)
    copy = home / "Downloads" / "Worksheet (1).pdf"
    copy.write_bytes((home / "Downloads" / "Worksheet.pdf").read_bytes())
    os.utime(copy, (time.time() - 5 * 86400,) * 2)
    put(home / "Desktop", "beach.jpg", "Browser.lnk")
    before = tree(home / "Downloads"), tree(home / "Desktop")

    question = say(him, "Clean slate protocol")
    card = him.stage.card["text"]
    assert question.endswith("Shall I close 2 windows, put 3 files, 1 kilobyte, in the Recycle Bin and sort 1 file on your desktop into folders?")
    for word in ("Moles", "Friends", "Worksheet (1).pdf", "a copy of Worksheet.pdf", "GameSetup.exe", "film.crdownload", "beach.jpg"):
        assert word in card, word
    assert "notes.pdf" not in card and "Browser.lnk" not in card and him.stage.card["private"]
    assert not desk.closed and (tree(home / "Downloads"), tree(home / "Desktop")) == before and not fireworks(him)

    him.held.desktop.before_close = lambda i: him.held.file.exists() or pytest.fail("closed before it was written down how to open it again")
    said = say(him, "yes")
    assert "closed 2 windows, put 3 files in the Recycle Bin and sorted 1 file" in said
    assert sorted(desk.closed) == [chrome.id, chat.id] and not desk.all and fireworks(him) == 1
    assert {p.name for p in (home / "Downloads").iterdir()} == {"Worksheet.pdf", "notes.pdf"}
    assert (home / "Desktop" / "Pictures" / "beach.jpg").exists() and (home / "Desktop" / "Browser.lnk").exists()
    assert not him.stage.card or him.stage.card.get("key") != "clean-slate"

    him.workspaces._reopen = lambda spot: desk.add("discord.exe", "Discord")
    assert "Your windows are back" in say(him, "undo that")
    assert (tree(home / "Downloads"), tree(home / "Desktop")) == before
    assert ("https://example.com/moles", "https://example.com/shoes", "Profile 4") in desk.opened
    assert next(w for w in desk.all if w.exe == "discord.exe").rect == (5, 6, 700, 500) and not him.held.place


def test_no_and_something_else_do_nothing(him):
    him.desk.add("discord.exe", "Discord")
    assert "Shall I close Discord?" in say(him, "clean slate protocol")
    say(him, "no")
    assert not him.desk.closed
    say(him, "clean slate protocol")
    say(him, "what's the time?")
    him.instant("yes")
    assert not him.desk.closed and not fireworks(him)


def test_an_empty_desktop_gets_its_fireworks_at_once(him):
    assert say(him, "clean slate protocol") == "Clean slate, sir." and fireworks(him) == 1 and not him.actions.awaiting()
    assert say(him, "show me the fireworks") and fireworks(him) == 2
    assert him.slate.shown() < 5
    him.slate.lit -= 60
    assert him.slate.shown() is None


# ---------- what stays ----------
def test_nothing_that_could_be_lost_is_closed(him, tmp_path):
    desk = him.desk
    paths = {n: tmp_path / n for n in ("Essay.docx", "Report.docx")}
    for p in paths.values():
        p.touch()
    him.held.open_docs = lambda: [Open("Word", "Essay.docx", str(paths["Essay.docx"]), True), Open("Word", "Report.docx", str(paths["Report.docx"]), False)]
    him.privacy.switches = SimpleNamespace(tells_use=True, read=lambda: {"microphone": SimpleNamespace(name="microphone", apps=[
        SimpleNamespace(now=True, me=False, keys=("C:#Programs#Discord#Discord.exe",)), SimpleNamespace(now=False, me=False, keys=("C:#Programs#Steam#steam.exe",)),
        SimpleNamespace(now=True, me=False, keys=("5319275A.WhatsAppDesktop_cv1g1gvanyjgm",))])})
    him.actions.pc.spotify_playing = lambda: True
    stay = {desk.add("winword.exe", "Essay - Word").id: "isn't saved", desk.add("winword.exe", "Mystery - Word").id: "whether it's saved", desk.add("notepad.exe", "*list - Notepad").id: "isn't saved",
            desk.add("notepad.exe", "todo.txt - Notepad").id: "where its file is", desk.add("WindowsTerminal.exe", "build").id: "running in it", desk.add("Code.exe", "app").id: "running in it",
            desk.add("discord.exe", "Voice - Discord").id: "microphone", desk.add("whatsapp.root.exe", "WhatsApp").id: "microphone", desk.add("outlook.exe", "Inbox - Outlook").id: "new mail",
            desk.add("spotify.exe", "A song").id: "playing", desk.add("obs64.exe", "OBS").id: "middle", desk.add("tool.exe", "Copying 45%").id: "middle", desk.add("explorer.exe", "Copying").id: "middle",
            desk.add("FooSetup.exe", "Foo").id: "middle", desk.add("bitwarden.exe", "Vault").id: "private"}
    secret = desk.browser(("Bank", "https://example.com/private"))
    desk.hidden.add(secret.id)
    going = [desk.add("winword.exe", "Report - Word").id, desk.add("steam.exe", "Steam").id]
    seen = him.held.see()
    closing, staying = him.slate._sorted(seen)
    assert sorted(c.window.id for c in closing) == going
    whys = {w.id: him.slate._why(w, next((e for e in seen.entries if e["id"] == w.id), None), seen, set(), him.slate._listening(), True) for w in seen.here}
    for i, why in stay.items():
        assert why in whys[i], (desk.get(i).title, whys[i])
    assert "private" in whys[secret.id]
    assert say(him, "clean slate protocol").startswith("list in Notepad and Essay in Word aren't saved, so those stay.")
    said = say(him, "yes")
    assert sorted(desk.closed) == going and "still open, out of the way" in said
    assert all(w.minimised for w in desk.all)


def test_a_browser_that_cannot_be_looked_through_stays_and_so_does_office_when_silent(him):
    page = him.desk.browser(("Form", "https://example.com/form"))
    him.slate.tabs.wrong.add(page.id)
    say(him, "clean slate protocol")
    say(him, "yes")
    assert not him.desk.closed and him.desk.get(page.id).minimised
    him.slate.tabs = None
    assert "can't check its pages" in him.slate._sorted(him.held.see())[1][0][1]


def test_where_a_call_cannot_be_told_the_apps_for_it_stay(him):
    him.privacy.switches = SimpleNamespace(tells_use=False)
    him.desk.add("discord.exe", "Discord")
    assert "call" in him.slate.plan().staying[0][1]


def test_what_changed_after_the_question_is_left(him):
    word = him.desk.add("notepad.exe", "list - Notepad")
    other = him.desk.add("discord.exe", "Discord")
    say(him, "clean slate protocol")
    word.title = "*list - Notepad"
    new = him.desk.add("steam.exe", "Steam")
    assert "list in Notepad isn't saved" in say(him, "yes")
    assert him.desk.closed == [other.id] and {w.id for w in him.desk.all} == {word.id, new.id}


def test_a_program_that_asks_is_left_for_the_user(him):
    w = him.desk.add("paint.exe", "Untitled - Paint")
    him.desk.asks.add(w.id)
    say(him, "clean slate protocol")
    him.slate.wait = lambda s: setattr(him.slate, "_waited", True)
    import jarvis.clean_slate as module
    was, module.CLOSING = module.CLOSING, 0.01
    try:
        assert "may be asking you something" in say(him, "yes")
    finally:
        module.CLOSING = was
    assert not w.minimised and him.desk.closed == [w.id]  # asked once, never forced


def test_nothing_closes_if_it_cannot_be_written_down(him, monkeypatch):
    him.desk.add("discord.exe", "Discord")
    say(him, "clean slate protocol")
    monkeypatch.setattr(him.held, "_keep", lambda place: (_ for _ in ()).throw(ActionError("disk full")))
    assert "I've left them" in say(him, "yes") and not him.desk.closed


def test_a_file_that_changed_or_lost_its_first_copy_is_kept(home):  # noqa: F811
    d = home / "Downloads"
    put(d, "a.pdf", "b.pdf", "OldSetup.exe", days=40)
    for name in ("a (1).pdf", "b (1).pdf"):
        (d / name).write_bytes((d / name.replace(" (1)", "")).read_bytes())
        os.utime(d / name, (time.time() - 5 * 86400,) * 2)
    junk, _ = clean_junk.look()
    assert {j.path.name for j in junk} == {"a (1).pdf", "b (1).pdf", "OldSetup.exe"}
    (d / "a.pdf").unlink()
    (d / "b (1).pdf").write_bytes(b"written since")
    (d / "OldSetup.exe").write_bytes(b"another")
    assert len(clean_junk.clear(junk)[2]) == 3 and (d / "a (1).pdf").exists()


def test_what_is_not_junk(home):  # noqa: F811
    put(home / "Downloads", "PortableTool.exe", "Essay.docx", "song.mp3", days=400)
    put(home / "Downloads", "NewSetup.exe", "new.crdownload", days=3)
    put(home / "Downloads" / "Work", "OldSetup.exe", days=400)
    put(home / "Desktop", "GameSetup.exe", days=400)
    junk, loose = clean_junk.look()
    assert not junk


def test_a_desktop_that_is_a_project_is_not_sorted(home):  # noqa: F811
    put(home / "Desktop", "main.png", "package.json")
    assert not clean_junk.look()[1].files


# ---------- changing it, and who may answer ----------
def test_edits_only_ever_take_something_out(him, home):  # noqa: F811
    him.desk.add("discord.exe", "Discord")
    him.desk.add("steam.exe", "Steam")
    put(home / "Downloads", "GameSetup.exe", days=40)
    put(home / "Desktop", "beach.jpg")
    say(him, "clean slate protocol")
    assert him.answers_question("leave Discord open")
    assert "close Steam" in say(him, "leave Discord open") and "you asked me to leave it" in him.stage.card["text"]
    assert "GameSetup" not in say(him, "keep GameSetup") and "Recycle" not in him.actions.pending.question
    assert "I don't see minecraft" in say(him, "leave Minecraft open")
    assert him.actions.pending.question == "Shall I close Steam and sort 1 file on your desktop into folders?"
    assert say(him, "leave my desktop alone") == "The list is on your display. Shall I close Steam?"
    say(him, "yes")
    assert [w.exe for w in him.desk.all] == ["discord.exe"] and (home / "Downloads" / "GameSetup.exe").exists() and (home / "Desktop" / "beach.jpg").exists()


@pytest.mark.parametrize("said,left", [("just the windows", (1, 0, 0)), ("yes, but just the windows", (1, 0, 0)), ("leave the files", (1, 0, 1)), ("only the junk", (0, 1, 0)), ("leave my desktop alone", (1, 1, 0)),
                                       ("don't close the windows", (0, 1, 1)), ("don't touch my files", (1, 0, 1))])
def test_edits(him, home, said, left):  # noqa: F811
    him.desk.add("discord.exe", "Discord")
    put(home / "Downloads", "GameSetup.exe", days=40)
    put(home / "Desktop", "beach.jpg")
    new = change(said, him.slate.plan())
    assert (len(new.closing), len(new.junk), len(new.loose.files)) == left


@pytest.mark.parametrize("said", ["not really", "not right now", "skip this song", "keep the music on", "nope", "leave it"])
def test_what_is_no_edit(him, said):
    him.desk.add("discord.exe", "Discord")
    assert change(said, him.slate.plan()) is None


def test_leaving_the_only_one_leaves_nothing_to_do(him):
    him.desk.add("discord.exe", "Discord")
    say(him, "clean slate protocol")
    assert "nothing left to do" in say(him, "leave Discord open") and not him.actions.awaiting()


def test_a_second_run_keeps_what_the_first_one_closed(him, home):  # noqa: F811
    him.desk.add("discord.exe", "Discord")
    terminal = him.desk.add("cmd.exe", "build")
    say(him, "clean slate protocol")
    say(him, "yes")
    first, terminal.minimised = him.held.place["id"], False
    assert say(him, "clean slate protocol").startswith("Clean slate") and him.held.place["id"] == first and terminal.minimised
    put(home / "Downloads", "GameSetup.exe", days=40)
    say(him, "clean slate protocol")
    say(him, "yes")
    assert him.deeds.items[-1].how["place"] == ""  # undoing this one is about the file, not the windows of the first
    him.slate.undo(him.deeds.items[-1].how)
    assert (home / "Downloads" / "GameSetup.exe").exists() and him.held.place["id"] == first
    with pytest.raises(ActionError, match="last clean slate"):
        him.slate.undo({"place": "another", "moves": [], "made": [], "lost": 0})


def test_what_was_done_is_written_down_when_windows_fails_halfway(him):
    him.desk.add("discord.exe", "Discord")
    say(him, "clean slate protocol")
    was = him.desk.windows
    him.desk.before_close = lambda i: setattr(him.desk, "windows", lambda: (_ for _ in ()).throw(RuntimeError("gone")))
    assert "halfway" in say(him, "yes")
    him.desk.windows = was
    assert him.deeds.items[-1].how["place"] == him.held.place["id"]


def test_a_yes_that_says_more_is_asked_about(him):
    him.desk.add("discord.exe", "Discord")
    say(him, "clean slate protocol")
    him.instant("yes but not my homework")
    assert not him.desk.closed


def test_only_at_this_computer(him):
    him.desk.add("discord.exe", "Discord")
    him.away_speaker = SimpleNamespace(computer=False, name="phone")
    assert "at this computer" in him.slate.handle("clean slate protocol")
    him.away_speaker = None
    say(him, "clean slate protocol")
    him.away_speaker = SimpleNamespace(computer=False, name="phone")
    assert him.actions.answer_pending("yes") == "Answer me at this computer." and not him.desk.closed
    assert him.actions.pending.adjust("what's the weather") is None


def test_files_stay_if_the_list_cannot_be_shown(him, home):  # noqa: F811
    him.desk.add("discord.exe", "Discord")
    put(home / "Downloads", "GameSetup.exe", days=40)
    him.stage.bus.watched, him.own_sound = lambda: False, None
    put(home / "Desktop", "beach.jpg")
    assert say(him, "clean slate protocol") == "Shall I close Discord?"
    say(him, "yes")
    assert (home / "Downloads" / "GameSetup.exe").exists() and (home / "Desktop" / "beach.jpg").exists()
    for i in range(7):
        him.desk.add("tool.exe", f"Tool {i}")
    assert "no screen" in say(him, "clean slate protocol") and not him.actions.awaiting()


def test_not_in_a_game_and_not_twice(him):
    him.desk.add("discord.exe", "Discord")
    say(him, "clean slate protocol")
    him.gaming = SimpleNamespace(playing="Portal")
    assert "left everything" in him.slate._go(him.slate.plan()) and "middle of Portal" in him.slate.handle("clean slate protocol")
    him.gaming, him.slate.on = None, True
    assert "still at it" in him.slate.handle("clean slate protocol")


def test_stop_halfway(him, home):  # noqa: F811
    first, second = him.desk.add("discord.exe", "Discord"), him.desk.add("steam.exe", "Steam")
    put(home / "Downloads", "GameSetup.exe", days=40)
    say(him, "clean slate protocol")
    him.desk.before_close = lambda i: him.command("stop")
    assert "Stopped" in say(him, "yes")
    assert len(him.desk.closed) == 1 and (home / "Downloads" / "GameSetup.exe").exists() and not fireworks(him)
    assert not him.desk.all[0].minimised


def test_the_windows_come_back_by_themselves_after_a_restart(him):
    w = him.desk.browser(("Moles", "https://example.com/moles"))
    say(him, "clean slate protocol")
    say(him, "yes")
    him.slate.held = HeldPlace(him.workspaces, him.held.file, booted=lambda: 456)
    assert "Your windows are back" in say(him, "bring everything back") and him.desk.all[0].id != w.id
    assert not him.held.file.exists()


def test_he_answers_at_once_and_tells_how_it_went_later(him):
    him.desk.add("discord.exe", "Discord")
    told, done = [], threading.Event()
    him.slate.tell, him.slate.apart = lambda text: (told.append(text), done.set()), True
    say(him, "clean slate protocol")
    assert say(him, "yes") == "Clean slate protocol, sir." and done.wait(10)
    assert "I closed 1 window." in told[0] and not him.desk.all
    him.workspaces._reopen = lambda spot: him.desk.add("discord.exe", "Discord")
    assert "Your windows are back" in say(him, "undo that")


def test_switched_off(him):
    him.cfg.raw["clean_slate"] = {"enabled": False}
    assert make_clean_slate(him.cfg, him, native=False) is None


def test_the_place_is_not_kept_for_ever(him, tmp_path):
    him.cfg.codex["workspace"] = str(tmp_path)
    him.cfg.raw["clean_slate"] = {"enabled": True}
    old = tmp_path / ".jarvis_clean_slate.json"
    old.write_text("{}")
    os.utime(old, (time.time() - 20 * 86400,) * 2)
    assert make_clean_slate(him.cfg, him) and not old.exists()


# ---------- a browser's tabs, before its window goes ----------
class FakeStrip:
    def __init__(self, tabs, front=0):
        self.items = {str(i): t for i, t in enumerate(tabs)}
        self.now, self.visits, self.window = str(front), [], Window(101, "x - Google Chrome", "chrome.exe")

    allowed = staticmethod(lambda: True)

    def selected(self):
        return self.now

    def select(self, key):
        self.now = key
        self.visits.append(key)
        return True

    def tab(self, key):
        from jarvis.tab_plan import Tab

        title, url, more = self.items[key]
        flags = {"pinned": False, "audible": None, **{k: v for k, v in more.items() if k != "typed"}}
        return Tab("chrome.exe", 101, int(key) + 1, key, title, url, self.now == key, **flags)

    def typed(self, url, wait=1.5):
        return next((t[2].get("typed", False) for t in self.items.values() if t[1] == url), False)


def whole(tabs, front=0, monkeypatch=None):
    s = FakeStrip(tabs, front)
    return WindowsTabs(SimpleNamespace(), strip=lambda desktop, w: s).whole(s.window), s


def test_every_tab_is_noted_with_the_front_one_first(monkeypatch):
    monkeypatch.setattr("jarvis.actions.tab_browser.time.sleep", lambda s: None)
    urls, s = whole([("A", "https://example.com/a", {}), ("B", "https://example.com/b", {}), ("New Tab", "", {})], front=1)
    assert urls == ["https://example.com/b", "https://example.com/a"] and s.now == "1"


@pytest.mark.parametrize("bad", [("B", "https://example.com/b", {"typed": True}), ("B", "https://example.com/b", {"typed": None}), ("B", "", {}), ("B", "https://example.com/b", {"pinned": True}),
                                 ("B", "https://example.com/b", {"audible": True}), ("Untitled document", "https://docs.google.com/document/d/1/edit", {}), ("Checkout", "https://example.com/checkout", {})])
def test_one_tab_that_could_lose_something_keeps_the_window(bad, monkeypatch):
    monkeypatch.setattr("jarvis.actions.tab_browser.time.sleep", lambda s: None)
    urls, s = whole([("A", "https://example.com/a", {}), bad])
    assert urls == [] and s.now == "0"


def test_what_is_typed_into_a_page(monkeypatch):
    def box(name="", value="", password=False, fixed=False):
        inner = SimpleNamespace(CurrentIsReadOnly=fixed, CurrentValue=value)
        return SimpleNamespace(CurrentName=name, CurrentIsPassword=password, GetCurrentPattern=lambda _: SimpleNamespace(QueryInterface=lambda _: inner))

    def typed(*boxes, page=True):
        s = Strip.__new__(Strip)
        s.window = Window(1, "", "chrome.exe")
        s.m = SimpleNamespace(UIA_ControlTypePropertyId=1, TreeScope_Descendants=2, TreeScope_Children=3, UIA_DocumentControlTypeId=4, UIA_EditControlTypeId=5, UIA_ValuePatternId=6, IUIAutomationValuePattern=7)
        doc = SimpleNamespace(FindFirst=lambda *a: object(), FindAll=lambda *a: SimpleNamespace(Length=len(boxes), GetElement=lambda i: boxes[i]))
        s.u = SimpleNamespace(CreatePropertyCondition=lambda *a: a, CreateTrueCondition=lambda: 1, ElementFromHandle=lambda i: SimpleNamespace(FindFirst=lambda *a: doc if page else None))
        return s.typed("https://example.com/find?q=red+shoes", wait=0)
    assert typed() is False and typed(box(value="")) is False and typed(box("Search", "blue")) is False
    assert typed(box("Your answer", "Because the ruler was bent")) is True
    assert typed(box("What", "red shoes")) is False and typed(box("Id", "x1", fixed=True)) is False
    assert typed(box("What", "shoes")) is True and typed(SimpleNamespace(CurrentName="", CurrentIsPassword=False, GetCurrentPattern=lambda _: None)) is None
    assert typed(page=False) is None and typed(*[box()] * 1000) is None


def test_the_page_draws_them():
    static = Path(__file__).parent.parent / "jarvis/hud/static"
    page = (static / "index.html").read_text(encoding="utf-8")
    assert "fireworks.js" in page and "fireworks.css" in page and page.index("fireworks.js") < page.index('"hud.js"')
    text = (static / "fireworks.js").read_text(encoding="utf-8")
    from jarvis.clean_slate import FIREWORKS

    assert f"LONG: {FIREWORKS}," in text and "still.matches" in text
