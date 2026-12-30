"""What was copied today, pasted again by what it was (copied.py). The clipboard and the windows are stand-ins here;
tests/live_selection.py tries the real one on Windows."""
import json
import threading
import types
from datetime import datetime, timedelta

import pytest

from jarvis.actions.pc import ActionError
from jarvis.actions.windows import Page, Window
from jarvis.conversation import hidden, shown
from jarvis.copied import EMAIL, LINK, NUMBER, PHONE, TEXT, Ask, Copied, kind_of, parse, secret

DAY = datetime(2026, 12, 22, 15, 0)  # 3 PM


class FakeDesk:
    def __init__(self):
        self.busy, self.n, self.clip, self.program, self.title, self.window = threading.RLock(), 1, ("", None), "winword.exe", "Essay - Word", 7
        self.pasted, self.undone, self.held, self.why = [], 0, 0, ""
        self.passing = False

    def front(self):
        return self.window, self.title, self.program

    def count(self):
        return self.n

    def peek(self):
        if self.held:
            self.held -= 1
            raise ActionError("Another program is holding on to the clipboard.")
        return ("", None) if self.passing else self.clip

    def closed_to_me(self):
        return self.why

    def put(self, kind, data, passing=False):
        self.clip, self.n, self.passing = (kind, data), self.n + 1, passing

    def put_on_clipboard(self, text, passing=False):
        self.put("text", text, passing)

    def put_picture(self, data):
        self.put("picture", data)

    def put_files(self, files):
        self.put("files", files)

    def paste(self, it):
        self.pasted.append(it)
        self.n += 2  # there and back, marked as passing
        self.clip = ("", None)

    paste_picture = paste_files = paste

    def undo(self):
        self.undone += 1


class Windows:
    """A browser with one page."""
    def __init__(self):
        self.shows, self.secret = None, False

    def windows(self):
        return [Window(7, "x", "chrome.exe")]

    def page(self, w):
        return self.shows

    def is_private(self, w):
        return self.secret


def make(empty=False):
    desk, clock = FakeDesk(), types.SimpleNamespace(now=DAY, idle=1e9)
    c = Copied(desk, desktop=Windows(), window=types.SimpleNamespace(front=lambda: (7, "", False)), now=lambda: clock.now, idle=lambda: clock.idle)
    c.opened = []
    c.open_url = c.opened.append
    c.look()

    def copy(what, at=None, kind="text", program="winword.exe", title="Essay - Word"):
        if at:
            h, _, m = at.partition(":")
            clock.now = DAY.replace(hour=int(h), minute=int(m or 0))
        desk.program, desk.title = program, title
        desk.put(kind, what)
        c.look()
        c.look()
        clock.now, desk.program, desk.title = DAY, "winword.exe", "Essay - Word"
    c.copy, c.clock = copy, clock
    if not empty:
        copy("https://www.youtube.com/watch?v=kqtD5dpn9C8", "9:10", program="chrome.exe", title="How volcanoes erupt - YouTube - Google Chrome")
        copy("Price elasticity of supply measures how much the quantity supplied responds to a change in price.", "10:05")
        copy("https://www.khanacademy.org/economics/elasticity", "11:42", program="chrome.exe", title="Elasticity | Khan Academy - Google Chrome")
        copy("+962 79 555 0100", "12:15")
        copy("office@school.edu.jo", "13:20")
        copy("https://padelhouse.jo/book", "14:10", program="chrome.exe", title="Book a court - Google Chrome")
        copy("The Treaty of Versailles was signed in June 1919.", "14:50")
    return c, desk


@pytest.fixture
def it():
    return make()


# ---------- by what it was ----------
@pytest.mark.parametrize("said, got", [
    ("Paste the link I copied before lunch", "khanacademy"), ("Hey Jarvis, can you paste the link I copied before lunch please?", "khanacademy"),
    ("paste the link from before lunch", "khanacademy"), ("paste the link I copied", "padelhouse"), ("paste the last link I copied", "padelhouse"),
    ("paste the first link I copied today", "youtube"), ("paste the YouTube link I copied", "youtube"), ("paste the video I copied this morning", "khanacademy"),
    ("paste the link about volcanoes I copied", "youtube"), ("paste the khan academy link I copied earlier", "khanacademy"), ("paste the link I copied from Khan Academy", "khanacademy"),
    ("paste the paragraph about supply I copied this morning", "Price elasticity"), ("paste the paragraph I copied about elasticity", "Price elasticity"),
    ("paste the text I copied earlier", "Price elasticity"), ("paste the sentence I copied", "Versailles"), ("paste the thing I copied about the treaty", "Versailles"),
    ("paste the phone number I copied", "+962"), ("type the number I copied before", "+962"), ("paste the email address I copied", "office@"), ("paste the address I copied after lunch", "office@"),
    ("paste what I copied an hour ago", "padelhouse"), ("paste the link I copied at 9", "youtube"), ("paste the link I copied around 9:15 this morning", "youtube"),
    ("paste what I copied at 1:20", "office@"), ("paste the link I copied before 10 am", "youtube"), ("paste the link I copied three hours ago", "khanacademy"),
    ("paste what I copied before that", "padelhouse"), ("paste the second to last thing I copied", "padelhouse"), ("paste the link I copied before that", "khanacademy"),
    ("put the link I copied this morning here", "khanacademy"), ("paste the link I copied between 9 and 10", "youtube"), ("give me the link I copied before lunch", "khanacademy")])
def test_it_is_found_and_pasted(it, said, got):
    c, desk = it
    answer = c.handle(said)
    assert got in desk.pasted[-1], (answer, parse(said, DAY))
    assert "There you go" in answer and len(desk.pasted) == 1


@pytest.mark.parametrize("said", [
    "paste it", "paste", "paste that", "paste what I copied", "paste what I just copied", "explain what I copied", "send the link I copied to Omar", "put milk on the list I copied",
    "paste the link I copied and send it to Omar", "paste the link I copied into the email to Omar", "open the link I copied on my Mac", "what's on my clipboard", "copy my last dictation",
    "my home is the link I copied", "use the key I copied", "paste the notes from Omar", "what did Omar say", "yes", "the second one", "no, the one before that", "show me the email from this morning",
    "copy the files from my desktop", "open the document from this morning"])
def test_other_things_are_left_alone(it, said):
    c, desk = it
    assert c.handle(said) is None and not desk.pasted


def test_nothing_from_then_offers_the_nearest(it):
    c, desk = it
    c.items = [i for i in c.items if i.at.hour >= 13]
    said = shown(c.handle("paste the link I copied before lunch"))
    assert "no link like that from before lunch" in said and "padelhouse.jo, from 2:10 PM" in said and not desk.pasted
    assert "There you go" in c.handle("yes") and "padelhouse" in desk.pasted[0]
    c.handle("paste the link I copied before lunch")
    assert c.handle("yes", asking=True) is None  # that was the answer to something else
    c.handle("paste the link I copied before lunch")
    c.clock.now += timedelta(minutes=5)
    assert c.handle("yes") is None


def test_no_such_thing_shows_what_there_is(it):
    c, desk = it
    said = c.handle("paste the link I copied about tortoises")
    assert "can't find" in said and not desk.pasted and "Versailles" in c.card["text"]
    assert "padelhouse" in (c.handle("paste the second one"), desk.pasted[0])[1]


def test_the_one_before_that(it):
    c, desk = it
    c.handle("paste the link I copied")
    assert "khanacademy" in shown(c.handle("No, the one before that.")) and desk.undone == 1
    c.clock.idle, c.clock.now = 2, c.clock.now + timedelta(seconds=5)  # the mouse was used since
    assert "still there" in c.handle("not that one") and desk.undone == 1 and "youtube" in desk.pasted[-1]
    assert "only one" in c.handle("the one before that")
    c.handle("paste the phone number I copied")
    c.clock.now += timedelta(minutes=4)
    assert c.handle("the one before that") is None


def test_copying_opening_and_all_of_them(it):
    c, desk = it
    assert "on your clipboard" in c.handle("copy the link I copied before lunch") and "khanacademy" in desk.clip[1]
    before = len(c.items)
    c.look(), c.look()
    assert len(c.items) == before  # his own doing isn't something new
    assert "Opening" in c.handle("open the YouTube link I copied") and "youtube" in c.opened[0]
    assert "can't" in c.handle("open the phone number I copied").replace("isn't a link I can open", "can't")
    assert "3 of them" in c.handle("paste all the links I copied today") and [x[:16] for x in desk.pasted[0].split("\n")] == ["https://www.yout", "https://www.khan", "https://padelhou"]


def test_the_list(it):
    c, _ = it
    said = c.handle("What did I copy today?")
    text = shown(c.card["text"])
    assert "The last 7" in said and text.startswith("1. **2:50 PM** The Treaty") and "7. **9:10 AM** https://www.youtube" in text and c.card["private"]
    assert "only 7" in c.handle("paste the ninth one")
    c.handle("what did I copy this morning?")
    assert shown(c.card["text"]).startswith("1. **11:42 AM**")


# ---------- pictures and files ----------
def test_pictures_and_files(tmp_path):
    c, desk = make(empty=True)
    f = tmp_path / "Lab.pdf"
    f.write_text("x")
    c.copy(b"dib" * 100, "10", kind="picture", program="SnippingTool.exe")
    c.copy([str(f)], "11", kind="files", program="explorer.exe")
    c.copy("words", "12")
    c.handle("paste the screenshot I copied this morning")
    c.handle("paste the file I copied earlier")
    assert desk.pasted == [b"dib" * 100, [str(f)]]
    f.unlink()
    assert "moved or deleted" in c.handle("paste the PDF I copied")
    for n in range(15):
        c.copy(b"%d" % n, kind="picture")
    assert sum(i.kind == "picture" for i in c.items) == 10


# ---------- what is left out ----------
@pytest.mark.parametrize("text", [
    "Tiger2024", "hunter2!", "xK9#mQ2$vL", "correct7horse", "P@ssw0rd", "mohammed@x.com\nTiger2024!", "482913", "123 456", "G-482913", "4111 1111 1111 1111", "my password is blue horse", "sk-abcdefghijklmnopqrstuvwx",
    "https://site.com/reset?token=abcdef123456", "https://zoom.us/j/123?pwd=abcDEF123", "ghp_abcdefghijklmnopqrstuvwxyz0123456789", "aGVsbG9Xb3JsZEhvd0FyZVlvdQ", "Your code is 482913"])
def test_secrets_are_not_kept(text):
    c, _ = make(empty=True)
    assert secret(text)
    c.copy(text)
    assert not c.items


@pytest.mark.parametrize("text, kind", [
    ("https://www.youtube.com/watch?v=kqtD5dpn9C8", LINK), ("https://docs.google.com/document/d/1AbCdEfGhIjKlMnOpQrStUvWxYz012345/edit?usp=sharing", LINK), ("khanacademy.org/math", LINK),
    ("+962 79 555 0100", PHONE), ("0795550100", PHONE), ("a.b@c.com", EMAIL), ("3.14159", NUMBER), ("$1,250.50", NUMBER), ("photosynthesis", TEXT), ("well-being", TEXT), ("don't", TEXT), ("CO2", TEXT),
    ("Physics IA V3.docx", TEXT), ("C:\\Users\\sam\\Desktop\\Lab2.pdf", TEXT), ("E = mc²", TEXT), ("Mohammed Alsalem", TEXT), ("مرحبا كيف حالك", TEXT), ("JavaScript", TEXT),
    ("The mitochondria is the powerhouse of the cell.", TEXT), ("Meet at 7:30 in room B12", TEXT)])
def test_ordinary_things_are(text, kind):
    assert not secret(text) and kind_of(text) == kind


def test_where_nothing_is_kept():
    c, desk = make(empty=True)
    for program in ("1Password.exe", "WindowsTerminal.exe", "KeePassXC.exe"):
        c.copy("some ordinary words", program=program)
    c.desktop.shows = Page("https://accounts.google.com/signin", "Sign in")
    c.copy("some ordinary words", program="chrome.exe")
    c.desktop.shows, c.desktop.secret = None, True  # Incognito
    c.copy("some ordinary words", program="chrome.exe")
    assert not c.items
    c.desktop.shows, c.desktop.secret = Page("https://en.wikipedia.org/wiki/Petra", "Petra"), False
    c.copy("some ordinary words", program="chrome.exe")
    assert "en.wikipedia.org" in c.items[0].where
    assert "never keep passwords" in c.handle("paste the password I copied this morning")


def test_long_text_is_looked_through_quickly():
    import time

    start = time.perf_counter()
    secret("The quantity supplied rose from 1200 to 1500 units, and the code of the lab is not what 12 people said. " * 1900)
    assert time.perf_counter() - start < 3


# ---------- noticing ----------
def test_what_was_there_before_and_what_he_does_himself_are_not_noted():
    desk = FakeDesk()
    desk.put("text", "from before")
    c = Copied(desk, now=lambda: DAY)
    c.look(), c.look()
    assert not c.items
    done = threading.Event()

    def busy():
        with desk.busy:
            desk.put("text", "highlighted")
            done.set()
            again.wait(5)
            desk.put("", None)
    again = threading.Event()
    t = threading.Thread(target=busy)
    t.start()
    done.wait(5)
    c.look(), c.look()
    again.set()
    t.join()
    c.look(), c.look()
    assert not c.items
    desk.put("text", "mine")
    desk.held = 3  # another program has it for a moment
    for _ in range(6):
        c.look()
    assert [i.text for i in c.items] == ["mine"]
    c.look()
    assert len(c.items) == 1


def test_all_forgotten_at_the_end_of_the_day_and_when_asked(it):
    c, desk = it
    gone = []
    c.cleared = lambda: gone.append(1)
    c.clock.now = DAY.replace(hour=23) + timedelta(hours=4)  # 3 AM
    c.look()
    assert len(c.items) == 7 and not gone
    c.clock.now += timedelta(hours=1, minutes=1)
    c.look()
    assert not c.items and gone
    assert "haven't seen you copy" in c.handle("paste the link I copied this morning")
    c.copy("some words")
    c.clock.now = DAY + timedelta(days=1)
    assert "end of each day" in c.handle("paste the link I copied yesterday") or not c.items
    c, _ = make()
    assert "end of each day" in c.handle("paste the link I copied yesterday")
    assert "Forgotten" in c.handle("forget what I copied") and not c.items and "nothing to forget" in c.handle("clear my clipboard history")
    c, _ = make()
    assert "I've forgotten" in c.handle("stop remembering what I copy")
    c.copy("new words")
    assert not c.items and "not remembering" in c.handle("paste the link I copied before lunch")
    c.handle("start remembering what I copy")
    c.copy("newer words")
    assert len(c.items) == 1


def test_forgetting_a_person_forgets_it_here_too(it):
    c, _ = it
    c.drop(lambda text: "Versailles" in text)
    assert len(c.items) == 6


# ---------- where it can't go ----------
def test_not_into_his_own_window_or_a_terminal(it):
    c, desk = it
    desk.program = "WindowsTerminal.exe"
    assert "on your clipboard" in c.handle("paste the link I copied before lunch") and not desk.pasted and "khanacademy" in desk.clip[1]
    desk.program, c.window = "chrome.exe", types.SimpleNamespace(front=lambda: (7, "", True))
    assert "my own window" in c.handle("paste the link I copied before lunch") and not desk.pasted


def test_a_mac_that_wont_let_him_look():
    c, desk = make(empty=True)
    desk.why = "macOS won't let me see what you copy, {user}."
    assert c.handle("paste the link I copied before lunch") == "macOS won't let me see what you copy, sir."


# ---------- with the rest of him ----------
@pytest.fixture
def brain(tmp_path, monkeypatch):
    import together

    return together.everything(tmp_path, monkeypatch)[0]


def test_nothing_of_it_is_written_down_or_told_to_a_model(brain, tmp_path):
    from jarvis.convlog import _clean

    reply = brain.instant("What did I copy today?")
    brain.stage.put_up(**reply.card)
    reply2 = brain.instant("paste the phone number I copied")
    assert "Versailles" not in brain.stage.about() and brain.stage.card["private"]
    kept = json.dumps([_clean([r.text, r.spoken, r.details]) for r in (reply, reply2)]) + str([hidden(a) for _, a in brain.history]) + json.dumps([d.did for d in brain.deeds.items])
    brain.instant("paste the YouTube link I copied")
    kept += str(list(brain.history)[-1][1])
    assert not any(w in kept for w in ("Versailles", "youtube", "0100", "khan"))
    assert not any("Versailles" in p.read_text(errors="ignore") for p in tmp_path.rglob("*") if p.is_file())
    brain.instant("forget what I copied")
    assert not brain.stage.card and not any(c.get("key") == "copied" for c in brain.stage.cards)


def test_undo_that_takes_it_out(brain):
    brain.instant("paste the link I copied before lunch")
    said = brain.instant("undo that")
    assert brain.copied.desk.undone == 1, said


def test_only_at_the_computer(brain):
    brain.away_speaker = object()
    assert "at the computer" in brain.instant("paste the link I copied before lunch").text and not brain.copied.desk.pasted


def test_switched_off(tmp_path):
    from jarvis.copied import make_copied

    desk = types.SimpleNamespace(desk=FakeDesk())
    assert make_copied(types.SimpleNamespace(raw={}), None, desk) and make_copied(types.SimpleNamespace(raw={"copied": {"enabled": False}}), None, desk) is None
