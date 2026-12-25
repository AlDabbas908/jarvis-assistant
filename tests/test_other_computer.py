"""One computer asking the other (other_computer.py): two of them over one folder, with the stand-in for Syncthing from test_shared."""
import json
import os
import threading
import time
from types import SimpleNamespace

import pytest
from test_shared import Net

from jarvis import other_computer as oc
from jarvis.actions.pc import ActionError
from jarvis.other_computer import OtherComputer, halves, parse, safe_name
from jarvis.shared import Shared

PAGE = "https://en.wikipedia.org/wiki/Suez_Crisis?x=1#Background"


class Finds:
    """files.Files, as far as it is used."""
    def __init__(self, **files):
        self.known, self.just, self.waiting_for = files, None, None

    def just_found(self):
        return self.just

    def to_send(self, what, use):
        for name, path in self.known.items():
            if name in what.lower():
                return use(SimpleNamespace(path=str(path)))
        return None


class Side:
    def __init__(self, world, name, root):
        self.name, self.root, self.world = name, root / name, world
        self.root.mkdir()
        (self.root / "Downloads").mkdir()
        self.shared = Shared(self.root / "shared.json", world.folder, syncthing=world.at(name), mac=name == "mac")
        self.opened, self.pages, self.revealed, self.copied, self.asked, self.news, self.did, self.logged = [], [], [], [], [], [], [], []
        self.replies = {}
        self.last = None
        self.open()

    def open(self):
        o = self.other = OtherComputer(self.shared, self.root / "Downloads")
        o.do, o.spoken = self.do, lambda: self.last
        o.open_page, o.open_file, o.show_file, o.copy = self.pages.append, self.opened.append, self.revealed.append, self.copied.append
        o.announce, o.did, o.files = lambda text, card=None: self.news.append(text), lambda what, files=(): self.did.append((what, files)), Finds()
        o.log = lambda **what: self.logged.append(what)

    def do(self, text):
        self.asked.append(text)
        r = self.replies.get(text, {"said": f"Doing {text}."})
        r = r() if callable(r) else r
        self.last = (text, r["said"])
        return r

    def say(self, text):
        return self.other.answer(text) or self.other.handle(text)


class World:
    def __init__(self, root):
        self.net, self.on = Net(), {"pc": True, "mac": True}
        self.folder = root / "folder"
        self.pc, self.mac = Side(self, "pc", root), Side(self, "mac", root)

    def at(self, me):
        base, world = self.net.at(me), self

        class Syncthing(base):
            def others(self):
                return [{**d, "connected": world.on.get(d["id"], True)} for d in super().others()]
        return Syncthing

    def link(self):
        self.pc.shared._link({"id": "mac", "name": "Sams-Macbook-Air"}, "jarvis-memory-1", joining=False)
        self.mac.shared._link({"id": "pc", "name": "STUDYPC"}, "jarvis-memory-1", joining=True)
        self.beat()
        for _ in range(3):
            self.pc.other.step(), self.mac.other.step()

    def beat(self):
        for s in (self.pc, self.mac):
            s.shared.step()
        for s in (self.pc, self.mac):
            s.shared._look_there()

    def start(self):
        for s in (self.pc, self.mac):
            s.other.start()


@pytest.fixture
def world(tmp_path, monkeypatch):
    monkeypatch.setattr(oc, "LOOK", 0.02)
    w = World(tmp_path)
    w.link()
    w.start()
    yield w
    w.pc.other.close(), w.mac.other.close()


def until(true, seconds=5):
    end = time.time() + seconds
    while not true():
        assert time.time() < end
        time.sleep(0.01)


# ---------- what is meant ----------
@pytest.mark.parametrize("said, want", [
    ("Open Spotify on my Mac", "ask: Open Spotify"),
    ("on my MacBook, play some jazz", "ask: play some jazz"),
    ("Hey Jarvis, can you open Spotify on my Mac and play some jazz?", "ask: open Spotify and play some jazz"),
    ("tell my Mac to take a screenshot", "ask: take a screenshot"),
    ("ask Jarvis on my Mac to update yourself", "ask: update yourself"),
    ("What's playing on my Mac?", "ask: What's playing"),
    ("restart my Mac", "ask: restart the computer"),
    ("shut down my other computer", "ask: shut down the computer"),
    ("lock my Mac", "ask: lock the computer"),
    ("open this page on my Mac", "this+open: page"),
    ("Open this on my Mac.", "this+open: "),
    ("open this tab on the other computer", "this+open: page"),
    ("send this page to my Mac", "this+open: page"),
    ("send this to my Mac", "this: "),
    ("send this file to my Mac", "this: file"),
    ("send this file to my Mac and open it", "this+open: file"),
    ("send this from my PC to my Mac", "this: "),
    ("put this file on my Mac", "this: file"),
    ("send my physics IA to my Mac", "file: my physics IA"),
    ("send my Mac the chemistry booklet", "file: the chemistry booklet"),
    ("copy the TOK essay to my MacBook and open it there", "file+open: the TOK essay"),
    ("put my chemistry notes on my Mac", "file: my chemistry notes"),
    ("put some jazz on my Mac", "ask: put some jazz"),
    ("send my clipboard to my Mac", "text: "),
    ("send what I just copied to my Mac", "text: "),
    ("send this folder to my Mac", "folder: "),
    ("get my history essay from my Mac", "fetch: my history essay"),
    ("send me the TOK essay from my Mac", "fetch: the TOK essay"),
    ("open the budget sheet from my Mac here", "fetch+open: the budget sheet"),
    ("send this page from my Mac to this PC", "fetch: this page"),
    ("is my Mac on?", "state: "),
    ("is my Mac still awake", "state: "),
    ("can you reach my Mac?", "state: "),
    ("take control of my Mac", "ask: take control of the computer"),
    ("can you control my Mac?", "ask: take control of the computer"),
    ("take control of my Mac and open Toddle in Chrome", "ask: open Toddle in Chrome"),
    ("go on my Mac and play some jazz", "ask: play some jazz"),
    ("keep my Mac awake", "ask: keep the computer awake"),
    ("keep my Mac awake for two hours", "ask: keep the computer awake for two hours"),
    ("turn off keep awake on my Mac", "ask: turn off keep awake"),
    ("turn on keep awake with Vorssaint", "ask: turn on keep awake with Vorssaint"),
    ("look through my Mac for my physics IA", "ask: find my physics IA"),
    ("open Chrome on my Mac and pick a profile", "ask: open Chrome and pick a profile"),
])
def test_what_is_asked_of_the_mac(said, want):
    assert repr(parse(said)) == want


@pytest.mark.parametrize("said, want", [
    ("send this file to my PC", "this: file"),
    ("Open Spotify on my PC", "ask: Open Spotify"),
    ("open this page on my Windows computer", "this+open: page"),
    ("send this from my computer to my PC", "this: "),  # "my Mac", as mac/__init__.py passes it on
    ("get the physics booklet from my PC", "fetch: the physics booklet"),
    ("is my PC on", "state: "),
])
def test_what_is_asked_of_the_pc(said, want):
    assert repr(parse(said, mac=True)) == want


@pytest.mark.parametrize("said", [
    "how do I take a screenshot on my Mac?", "what's the best way to edit video on my Mac?", "can I play GTA on my Mac?", "which browser is best on my Mac",
    "tell Omar I left it on my Mac", "remind me to update Word on my Mac", "email Mr Haddad that the file is on my Mac", "note down that the essay is on my Mac",
    "every Sunday at 6, open Toddle on my Mac", "I'm on my Mac", "my essay is on my Mac", "send a message to my Mac", "share your memory with my Mac", "what's on my Mac",
    "open Spotify", "open Spotify on my PC", "make mac and cheese", "is my Mac better than my PC", "why is it so hot on my Mac", "should I write it on my Mac", "tell me a joke",
])
def test_what_is_left_alone(said):
    assert parse(said) is None


@pytest.mark.parametrize("said, there, here", [
    ("open Spotify on my Mac and Word on my PC", "ask: open Spotify", "open Word"),
    ("Open Word on my PC and Spotify on my Mac", "ask: Open Spotify", "Open Word"),
    ("open Spotify on my Mac and Word here", "ask: open Spotify", "open Word"),
    ("open Spotify on my Mac and play some jazz and open Word on my PC", "ask: open Spotify and play some jazz", "open Word"),
    ("on my Mac open Spotify, and on my PC open Word and play some jazz", "ask: open Spotify", "open Word and play some jazz"),
    ("on my Mac open Spotify and on my PC Word", "ask: open Spotify", "open Word"),
    ("tell my Mac to open Spotify and my PC to open Word", "ask: open Spotify", "open Word"),
    ("what's playing on my Mac and what's the volume on my PC", "ask: what's playing", "what's the volume"),
    ("send this file to my Mac and open Word on my PC", "this: file", "open Word"),
    ("shut down my Mac and mute my PC", "ask: shut down the computer", "mute my PC"),
    ("open Spotify on both computers", "ask: open Spotify", "open Spotify"),
    ("restart my Mac and my PC", "ask: restart the computer", "restart this computer"),
    ("open Spotify on my Mac and tell Omar I'm on my PC", "ask: open Spotify", "tell Omar I'm on my PC"),
])
def test_something_for_each(said, there, here):
    a, b = halves(said)
    assert (repr(parse(a)), b) == (there, here)


@pytest.mark.parametrize("said", [
    "open Spotify on my Mac and play some jazz", "open my notes and the TOK essay on my Mac", "send this file to my Mac and open it", "send this from my PC to my Mac",
    "get my essay from my Mac and open it on my PC", "get my essay from my Mac and open it here", "compare my Mac and my PC", "what's the difference between my Mac and my PC",
    "email Omar that Spotify is on my Mac and Word is on my PC", "every Sunday open Word on my PC and open Spotify on my Mac", "open Word on my PC and remind me to charge my Mac",
    "open Spotify on my Mac and Word on my PC at 5", "open Spotify on my Mac, Word on my PC and Chrome on my Mac", "open Word on my PC and play some jazz", "is my Mac on?",
])
def test_not_something_for_each(said):
    assert halves(said) is None


def test_something_for_each_said_on_the_mac():
    assert halves("open Spotify on my PC and Word on this Mac", mac=True) == ("open Spotify on my PC", "open Word")
    assert halves("open Word on both computers", mac=True) == ("open Word on my other computer", "open Word")


def test_on_a_mac_with_no_other_computer_my_pc_may_mean_this_one():
    assert parse("open Spotify on my PC", mac=True, linked=False) is None
    assert parse("open Spotify on my other computer", mac=True, linked=False)


# ---------- doing it ----------
def test_what_is_asked_is_done_there_and_the_answer_comes_back(world):
    assert world.pc.say("open Spotify on my Mac") == "On your Mac: Doing open Spotify."
    assert world.mac.asked == ["open Spotify"] and not world.pc.asked
    assert world.mac.say("what time is it on my PC") == "On your Windows PC: Doing what time is it."
    until(lambda: not world.pc.other._out and not world.mac.other._waiting)


def test_a_page_opens_there(world):
    world.pc.other.in_front = SimpleNamespace(look=lambda: ("page", PAGE))
    assert world.pc.say("open this page on my Mac") == "It's open on your Mac, sir."
    assert world.pc.say("send this to my Mac") == "It's open on your Mac, sir."
    assert world.mac.pages == [PAGE, PAGE]


@pytest.mark.parametrize("url", ["file:///etc/passwd", "javascript:alert(1)", "ms-settings:privacy", "https://a.com/ --flag", "", 'https://a.com/"x'])
def test_only_web_pages_are_opened(world, url):
    with pytest.raises(oc.CantDo):
        world.mac.other._do_page({"url": url})
    assert not world.mac.pages


def test_a_file_arrives_whole_and_nothing_is_left_behind(world, tmp_path):
    essay = tmp_path / "TOK essay é.docx"
    essay.write_bytes(os.urandom(3_000_000))
    world.pc.other.in_front = SimpleNamespace(look=lambda: ("files", [str(essay)]))
    assert world.pc.say("send this file to my Mac") == "TOK essay é is on your Mac, sir, in Downloads."
    there = world.mac.root / "Downloads" / "TOK essay é.docx"
    assert there.read_bytes() == essay.read_bytes() and essay.exists()
    assert world.mac.opened == [] and world.mac.did == [("saved TOK essay é.docx from your other computer in Downloads", [there])]
    world.pc.say("send this file to my Mac and open it")  # again: beside the first, not over it
    again = world.mac.root / "Downloads" / "TOK essay é (2).docx"
    assert again.exists() and world.mac.opened == [str(again)]
    assert not list(world.folder.glob("*.blob")) and not list(world.pc.root.glob("*.blob")) and len(list((world.mac.root / "Downloads").iterdir())) == 2


def test_a_program_is_never_started_by_being_sent(world, tmp_path):
    exe = tmp_path / "setup.exe"
    exe.write_bytes(b"MZ")
    world.pc.other.files.known = {"setup": exe}
    assert "leave starting it to you" in world.pc.say("send the setup file to my Mac and open it")
    assert world.mac.opened == [] and len(world.mac.revealed) == 1


def test_a_named_file_from_there_is_sent_here(world, tmp_path):
    ia = tmp_path / "Physics IA.pdf"
    ia.write_bytes(b"%PDF" * 100)
    world.mac.other.files.known = {"physics": ia}
    world.mac.do = lambda text: {"said": world.mac.other.handle(text) or "nothing"}
    world.mac.other.do = world.mac.do
    assert world.pc.say("get my physics IA from my Mac") == "Physics IA is here, sir, in Downloads."
    assert (world.pc.root / "Downloads" / "Physics IA.pdf").read_bytes() == ia.read_bytes()


def test_the_clipboard_goes_across(world):
    world.pc.other.copied = lambda: "F = ma"
    assert "clipboard of your Mac" in world.pc.say("send my clipboard to my Mac")
    assert world.mac.copied == ["F = ma"]


def test_what_cannot_be_sent(world, tmp_path):
    world.pc.other.in_front = SimpleNamespace(look=lambda: ("", None))
    assert "Select it" in world.pc.say("send this file to my Mac")
    assert "web page" in world.pc.say("open this page on my Mac")
    assert "whole folder" in world.pc.say("send this folder to my Mac")
    world.pc.other.in_front = SimpleNamespace(look=lambda: ("files", [str(tmp_path)]))
    assert "whole folder" in world.pc.say("send this to my Mac")
    assert "couldn't find" in world.pc.say("send my unicorn essay to my Mac")
    assert not world.mac.logged


def test_too_big_or_no_room(world, tmp_path, monkeypatch):
    f = tmp_path / "film.mp4"
    f.write_bytes(b"x" * 2000)
    world.pc.other.in_front = SimpleNamespace(look=lambda: ("files", [str(f)]))
    monkeypatch.setattr(oc.shutil, "disk_usage", lambda p: SimpleNamespace(free=1000))
    assert "enough room" in world.pc.say("send this to my Mac")
    monkeypatch.setattr(oc, "MOST_BYTES", 1000)
    assert "too big" in world.pc.say("send this to my Mac")
    assert not list(world.folder.glob("*.blob")) and not list(world.pc.root.glob("*.blob"))


@pytest.mark.parametrize("name, kept", [("../../.bashrc", "bashrc"), ("C:\\Windows\\a.txt", "a.txt"), ("con.txt", "_con.txt"), ("a:b?.pdf", "a_b_.pdf"), ("...", "file"),
                                        ("invoice\u202efdp.exe", "invoicefdp.exe"), ("x" * 300 + ".pdf", "x" * 150 + ".pdf"), ("a\nb.txt", "ab.txt")])
def test_a_name_never_says_where_to(name, kept):
    assert safe_name(name) == kept


# ---------- questions ----------
SEND = {"said": "To Omar: I'm late. Shall I send it?", "asking": True}


def test_what_he_asks_about_there_is_asked_here(world):
    world.mac.replies = {"write to Omar": SEND, "yes": {"said": "Sent."}}
    assert world.pc.say("on my Mac, write to Omar").endswith("Shall I send it?")
    assert world.pc.other.confirms("yes") and world.mac.asked == ["write to Omar"]  # nothing is sent without the yes
    assert world.pc.say("yes") == "On your Mac: Sent."
    assert world.mac.asked == ["write to Omar", "yes"]
    assert world.pc.say("yes") is None  # and only once


def test_no_and_never_mind(world):
    world.mac.replies = {"write to Omar": SEND, "no": {"said": "Very well."}}
    world.pc.say("on my Mac, write to Omar")
    assert world.pc.other.decline() == "On your Mac: Very well." and world.mac.asked[-1] == "no"
    assert world.pc.other.decline() is None


def test_a_yes_is_for_the_question_it_was_given_to(world):
    world.mac.replies = {"write to Omar": SEND}
    world.pc.say("on my Mac, write to Omar")
    world.mac.last = ("someone at the Mac", "Shut down the computer?")  # something else is waiting for a yes there now
    assert "lapsed" in world.pc.say("yes") and world.mac.asked == ["write to Omar"]


def test_asking_for_something_else_leaves_the_question(world):
    world.mac.replies = {"write to Omar": SEND}
    world.pc.say("on my Mac, write to Omar")
    assert world.pc.say("open Toddle") is None  # it is for this computer
    assert world.pc.say("yes") is None and world.mac.asked == ["write to Omar"]


def test_each_does_its_own_part(world):
    assert world.pc.other.for_both("open Spotify on my Mac and Word on my PC") == ("On your Mac: Doing open Spotify.", "open Word")
    assert world.mac.asked == ["open Spotify"]
    assert world.pc.other.for_both("open Spotify on my Mac and play some jazz") is None


def test_a_question_from_there_is_the_last_thing_said(world):
    world.mac.replies["shut down the computer"] = {"said": "Shut down the Mac?", "asking": True}
    said, rest = world.pc.other.for_both("shut down my Mac and open Word on my PC")
    assert not rest and "“open Word”" in said and said.endswith("Shut down the Mac?")
    world.pc.say("yes")
    assert world.mac.asked == ["shut down the computer", "yes"]


def test_what_is_here_is_done_though_the_other_is_off(world):
    world.net.on = world.on["mac"] = False
    said, rest = world.pc.other.for_both("open Spotify on my Mac and Word on my PC")
    assert "Mac" in said and rest == "open Word" and not world.mac.asked


def test_when_it_is_unclear_whose_is_whose_nothing_is_done(world):
    assert "one at a time" in world.pc.say("open Spotify on my Mac, Word on my PC and Chrome on my Mac")
    assert not world.mac.asked


def test_which_one(world):
    world.mac.replies = {"open the biology paper": {"said": "I found 2: Paper 1; or Paper 2. Which one?", "asking": True}}
    world.pc.say("on my Mac, open the biology paper")
    assert world.pc.say("the second one") == "On your Mac: Doing the second one."


def test_undo_that_goes_where_it_was_done(world):
    assert world.pc.say("undo that") is None
    world.pc.say("mute my Mac")
    assert world.pc.say("undo that") == "On your Mac: Doing undo that."


def test_on_the_mac_the_pc_is_still_called_the_pc(world, monkeypatch):
    from jarvis import mac

    monkeypatch.setattr(mac, "IS_MAC", True)
    world.pc.replies = {"shut down the computer": {"said": "Shut down the PC? Save anything you need first.", "asking": True}, "yes": {"said": "the PC wouldn't", "failed": True}}
    assert mac.said(world.mac.say("is my PC on?")) == "Yes, sir, your Windows PC is on, and I'm running there."
    assert mac.said(world.mac.say("shut down my PC")) == "On your Windows PC: Shut down the Windows PC? Save anything you need first."
    assert mac.said(world.mac.say("yes")) == "That didn't work on your Windows PC, sir: the Windows PC wouldn't."


def test_undo_that_is_about_what_was_done_last_on_either(world):
    here = [None]
    world.pc.other.done_here = lambda: here[0]
    world.pc.say("mute my Mac")
    here[0] = "a timer set since"
    assert world.pc.say("undo that") is None
    here[0] = None  # that one is taken back
    assert world.pc.say("undo that") == "On your Mac: Doing undo that."


def test_a_shutdown_set_there_is_called_off_there(world):
    assert world.pc.say("cancel the shutdown") is None
    world.pc.say("shut down my Mac in 30 minutes")
    world.pc.other.off_here = lambda: True
    assert world.pc.say("cancel the shutdown") is None  # there is one here too, or it is being asked about
    world.pc.other.off_here = lambda: False
    assert world.pc.say("cancel the shutdown") == "On your Mac: Doing cancel the shutdown."
    assert world.pc.say("cancel the shutdown") is None


# ---------- when it can't ----------
def test_a_computer_that_is_off_is_said_to_be(world):
    world.on["mac"] = False
    began = time.time()
    said = world.pc.say("open Spotify on my Mac")
    assert said == "Your Mac is off, asleep or not on the internet, sir, so I haven't done anything." and time.time() - began < 1
    assert world.pc.say("is my Mac on?") == "Your Mac is off, asleep or not on the internet, sir."
    world.on["mac"] = True
    assert "is on, and I'm running there" in world.pc.say("is my Mac on?")
    time.sleep(0.1)
    assert world.mac.asked == []  # nor later


def test_on_but_jarvis_is_not_running_there(world):
    world.mac.shared.close()
    world.pc.shared._look_there()
    assert "not running there" in world.pc.say("open Spotify on my Mac")


def test_no_answer_is_called_off(world, monkeypatch):
    monkeypatch.setattr(oc, "NO_ANSWER", 0.4), monkeypatch.setattr(oc, "SAY_SO", 0.1)
    world.mac.other._stop.set()
    time.sleep(0.05)
    lines = []
    world.pc.other.wait_line = lambda: lines.append(1)
    assert "isn't answering" in world.pc.say("open Spotify on my Mac") and lines
    assert "Spotify" not in "".join(f.read_text() for f in world.folder.glob("*.work.json"))


def test_nothing_is_done_late(world):
    world.mac.other.clock = lambda: time.time() + oc.FRESH + 5
    assert "too late" in world.pc.say("open Spotify on my Mac") and world.mac.asked == []


def test_busy_there(world):
    world.mac.other.busy = lambda: "is in the middle of a quiz"
    assert world.pc.say("open Spotify on my Mac") == "Your Mac is in the middle of a quiz, sir, so I've left it."


def test_both_asking_at_once_does_not_hang(world):
    out = {}
    lock = {"pc": threading.Lock(), "mac": threading.Lock()}  # main's: one request at a time

    def busy(name):
        if lock[name].acquire(timeout=0.2):
            lock[name].release()
            return ""
        return "is busy with something else"

    def ask(side, text):
        with lock[side.name]:
            out[side.name] = side.say(text)
    for s in (world.pc, world.mac):
        s.other.busy = lambda name=s.name: busy(name)
    threads = [threading.Thread(target=ask, args=a) for a in ((world.pc, "open Spotify on my Mac"), (world.mac, "open Spotify on my PC"))]
    [t.start() for t in threads], [t.join(5) for t in threads]
    assert len(out) == 2 and all("busy" in x or "Doing" in x for x in out.values())


def test_what_takes_long_is_told_later(world, monkeypatch):
    monkeypatch.setattr(oc, "HERE_FOR", 0.3), monkeypatch.setattr(oc, "SAY_SO", 0.1)
    go = threading.Event()
    world.mac.replies = {"tidy my desktop": lambda: go.wait(5) and {"said": "All tidy. Shall I empty the Bin?", "asking": True}}
    held = [True]
    world.pc.other.hold = lambda: held[0]
    assert "I'll tell you how it goes" in world.pc.say("tidy my desktop on my Mac")
    assert "still waiting for your Mac" in world.pc.say("open Spotify on my Mac")
    go.set()
    until(lambda: not world.pc.other._waiting)
    assert not world.pc.news  # not while something else is being said
    held[0] = False
    until(lambda: world.pc.news)
    assert world.pc.news == ["On your Mac: All tidy. Shall I empty the Bin?"] and world.pc.other.asking()


def test_stop_reaches_the_other(world, monkeypatch):
    monkeypatch.setattr(oc, "HERE_FOR", 0.3), monkeypatch.setattr(oc, "SAY_SO", 0.1)
    stopped = threading.Event()
    world.mac.other.stopped = stopped.set
    world.mac.replies = {"tidy my desktop": lambda: stopped.wait(5) and {"said": "Stopped."}}
    assert world.pc.other.halt() is False
    world.pc.say("tidy my desktop on my Mac")
    assert world.pc.other.halt() is True and stopped.wait(3)
    until(lambda: world.pc.news == ["On your Mac: Stopped."])


def test_what_goes_wrong_there_is_said(world):
    def broken():
        raise ActionError("I can't find an app called Foo.")
    world.mac.replies = {"open Foo": broken}
    assert world.pc.say("open Foo on my Mac") == "That didn't work on your Mac, sir: I can't find an app called Foo."


def test_it_goes_no_further_than_the_other(world):
    world.mac.other.do = lambda text: {"said": world.mac.other.handle(text) or "done"}
    assert "won't pass it back" in world.pc.say("on my Mac, open Spotify on my other computer")
    assert world.pc.asked == []
    assert "on the computer it's about" in world.pc.say("on my Mac, let my computers work together")


def test_other_peoples_words_are_not_kept(world):
    from jarvis.conversation import hidden, shown

    world.mac.replies = {"read my WhatsApps": {"said": "Omar: see you at six", "private": True}}
    said = world.pc.say("read my WhatsApps on my Mac")
    assert "six" in shown(said) and "six" not in hidden(said)


# ---------- who may ask ----------
def forged(world, **change):
    """A line put in the folder as if by the PC."""
    o = world.pc.other
    body = {"id": "ab" * 8, "kind": "ask", "from": o.me, "to": world.mac.other.me, "t": time.time(), "text": "open Spotify", **change}
    return json.dumps(body)


def deliver(world, body, seal):
    world.mac.other._stamp = None
    world.pc.other._stop.set()
    time.sleep(0.06)
    (world.folder / f"{world.pc.other.me}.work.json").write_text(json.dumps({"has": True, "msgs": [{"body": body, "seal": seal}]}))
    time.sleep(0.2)
    return world.mac.asked


def test_a_line_that_is_really_from_there_is_done(world):
    body = forged(world)
    assert deliver(world, body, world.pc.other._seal(body)) == ["open Spotify"]


@pytest.mark.parametrize("change", [{"t": 0}, {"t": time.time() + 9999}, {"to": "0" * 12}, {"from": "0" * 12}, {"kind": "exec"}, {"id": "../x"}, {"t": "now"}])
def test_a_line_that_is_old_or_for_someone_else_is_not(world, change):
    body = forged(world, **change)
    assert deliver(world, body, world.pc.other._seal(body)) == []


def test_nobody_without_the_key_is_listened_to(world):
    body = forged(world)
    assert deliver(world, body, "0" * 64) == [] and deliver(world, body, "") == [] and deliver(world, body, None) == []
    good = world.pc.other._seal(body)
    assert deliver(world, body.replace("open Spotify", "delete it all"), good) == []


def test_a_line_is_done_once(world):
    body = forged(world)
    deliver(world, body, world.pc.other._seal(body))
    assert deliver(world, body + "", world.pc.other._seal(body)) == ["open Spotify"]


def test_a_folder_that_someone_else_got_into_is_not_trusted(world):
    world.net.folders["mac"]["jarvis-memory-1"].append("friend")
    assert "wasn't sure who was asking" in world.pc.say("open Spotify on my Mac") and world.mac.asked == []
    world.net.folders["pc"]["jarvis-memory-1"].append("friend")
    assert "sent nothing" in world.pc.say("open Spotify on my Mac")


def test_the_halves_of_the_key_do_not_stay_in_the_folder(world):
    keys = {s.shared.link["key"] for s in (world.pc, world.mac)}
    assert len(keys) == 1
    until(lambda: not any("half" in json.loads(f.read_text()) for f in world.folder.glob("*.work.json")))
    assert all("half" not in s.shared.link for s in (world.pc, world.mac)) and keys.pop() not in "".join(f.read_text() for f in world.folder.iterdir())


def test_a_key_is_never_replaced(world):
    key = world.mac.shared.link["key"]
    world.mac.other._swap({"half": "ab" * 32}, "f" * 12)
    world.mac.other._swap({"half": "ab" * 32}, world.pc.other.me)
    assert world.mac.shared.link["key"] == key


def test_both_have_to_have_said_yes(tmp_path, monkeypatch):
    monkeypatch.setattr(oc, "LOOK", 0.02)
    w = World(tmp_path)
    w.pc.shared._link({"id": "mac", "name": "Sams-Macbook-Air"}, "jarvis-memory-1", joining=False)
    w.mac.shared._link({"id": "pc", "name": "STUDYPC"}, "jarvis-memory-1", joining=True)
    for k in ("work", "half"):  # linked before there was any of this
        del w.pc.shared.link[k], w.mac.shared.link[k]
    w.beat()
    w.start()
    assert "may not ask your Mac" in w.pc.say("open Spotify on my Mac")
    assert not list(w.folder.glob("*.work.json"))
    assert "Say the same to me on your Mac" in w.pc.say("let my computers work together")
    time.sleep(0.1)
    assert "may not do things on your Mac" in w.pc.say("open Spotify on my Mac")
    w.mac.say("let my PC use this computer")
    until(lambda: w.pc.shared.link.get("key"))
    assert w.pc.say("open Spotify on my Mac") == "On your Mac: Doing open Spotify."
    assert "Neither can ask" in w.mac.say("stop letting my computers work together")
    until(lambda: not (w.folder / f"{w.mac.other.me}.work.json").exists())
    assert w.mac.shared.link  # they still share what he knows
    monkeypatch.setattr(oc, "NO_ANSWER", 0.3), monkeypatch.setattr(oc, "SAY_SO", 0.1)
    w.mac.asked.clear()
    assert "isn't answering" in w.pc.say("open Spotify on my Mac") and w.mac.asked == []
    w.pc.other.close(), w.mac.other.close()


def test_they_can_work_together_again_after_one_was_told_to_stop(world):
    world.mac.say("stop letting my computers work together")
    until(lambda: not (world.folder / f"{world.mac.other.me}.work.json").exists())
    world.mac.say("let my computers work together")
    until((world.folder / f"{world.mac.other.me}.work.json").exists)
    time.sleep(0.1)
    assert not world.mac.shared.link.get("key")  # not before it is said on both
    assert "Done here" in world.pc.say("let my computers work together")
    until(lambda: world.mac.shared.link.get("key") and world.mac.shared.link["key"] == world.pc.shared.link.get("key"))
    assert world.pc.say("open Spotify on my Mac") == "On your Mac: Doing open Spotify."
    assert "They already do" in world.pc.say("let my computers work together")


def test_not_linked_at_all(tmp_path):
    w = World(tmp_path)
    assert "aren't linked yet" in w.pc.say("open Spotify on my Mac")
    assert "Shall I link them now?" in w.pc.say("is my Mac on?")
    w.pc.other.step()
    assert not w.folder.exists()


def test_stopping_the_sharing_takes_everything_out(world):
    world.mac.shared._unlink()
    until(lambda: not list(world.folder.glob("*.work.json")) or world.pc.shared.link)
    assert "aren't linked" in world.mac.say("open Spotify on my other computer")


def test_after_a_restart_the_key_is_still_there_and_old_lines_are_not_done(world):
    body = forged(world)
    world.mac.other.close()
    world.pc.other._stop.set()
    time.sleep(0.1)
    (world.folder / f"{world.pc.other.me}.work.json").write_text(json.dumps({"has": True, "msgs": [{"body": body, "seal": world.pc.other._seal(body)}]}))
    world.mac.open()
    world.mac.other._started += 5
    world.mac.other.start()
    time.sleep(0.2)
    assert world.mac.asked == [] and world.mac.other._out  # it says it was too late


def test_a_file_changed_on_the_way_is_not_kept(world, tmp_path, monkeypatch):
    f = tmp_path / "a.pdf"
    f.write_bytes(b"real")
    world.pc.other.in_front = SimpleNamespace(look=lambda: ("files", [str(f)]))
    real = OtherComputer._copy
    monkeypatch.setattr(OtherComputer, "_copy", staticmethod(lambda a, b: real(a, b) if str(b).endswith(".blob") else real(a, b)[::-1]))
    assert "damaged on the way" in world.pc.say("send this to my Mac")
    assert not list((world.mac.root / "Downloads").iterdir())


# ---------- what main does with a request from there ----------
@pytest.fixture
def answers(tmp_path, monkeypatch):
    import together

    import jarvis.main as jmain

    brain, did = together.everything(tmp_path, monkeypatch)
    brain.log = SimpleNamespace(write=lambda *a, **k: None, error=lambda *a, **k: None, enabled=False)
    monkeypatch.setattr(jmain, "_last_request", [0.0])
    monkeypatch.setattr(jmain, "_last_phone", [0.0])
    return SimpleNamespace(brain=brain, did=did, main=jmain, do=jmain._computer_answers(brain, jmain.NullBus()))


def test_a_private_card_stays_private_on_the_way(world):
    from jarvis.conversation import hidden

    world.mac.replies = {"brief me on Omar": {"said": "Omar: zqcourt", "private": True, "card": {"title": "Omar", "text": "zqcourt", "private": True}}}
    world.pc.say("ask the Mac to brief me on Omar")
    assert world.pc.other.card["private"] and "zqcourt" not in hidden(world.pc.other.card["text"])


def test_a_request_from_there_is_answered_and_nobody_here_was_asked(answers):
    got = answers.do("what's 15 percent of 240")
    assert got["said"] == "36." and not got["asking"] and not got["private"]
    assert answers.main._last_request == [0.0] and answers.brain.away_speaker is None


@pytest.mark.usefixtures("on_a_pc")
def test_what_he_would_ask_here_is_asked_there(answers):
    got = answers.do("shut down the computer")
    assert got["asking"] and got["said"].startswith("Shut down the PC?")
    assert not answers.do("no")["asking"] and not answers.brain.actions.awaiting()


def test_he_cannot_be_closed_or_dictated_to_from_there(answers):
    assert "stay on" in answers.do("goodbye")["said"]
    assert "dictation" in answers.do("start typing")["said"]


def test_reading_aloud_is_not_done_to_an_empty_room(answers):
    got = answers.do("read me the Physics IA")
    assert not answers.brain.aloud.on and got["said"]


@pytest.mark.usefixtures("on_a_pc")
def test_undo_and_the_shutdown_among_what_is_done_here(tmp_path, monkeypatch):
    import together

    brain, _ = together.everything(tmp_path, monkeypatch)
    o, sent = brain.other, []
    monkeypatch.setattr(o, "ready", lambda: None)
    monkeypatch.setattr(o, "_send", lambda kind, telling, blobs=(), **more: sent.append(more["text"]) or telling({"said": "Done."}))
    brain.shared.link = {"other": "mac", "folder": "f", "name": "Mac"}
    talk = [("open Spotify on my other computer", "other"), ("set a timer for 5 minutes", "reminder"), ("undo that", "deeds: Undone"), ("undo that", "other"),
            ("restart my other computer in 30 minutes", "other"), ("open Spotify", "quick"), ("undo that", "deeds"), ("cancel the restart", "other"),
            ("restart my other computer in 30 minutes", "other"), ("shut down the PC in an hour", "quick_command power: Shut down"), ("cancel the shutdown", "quick_command power")]
    for said, whose in talk:
        assert together.owner(brain, said).startswith(whose), said
    assert sent == ["open Spotify", "undo that", "restart the computer in 30 minutes", "cancel the restart", "restart the computer in 30 minutes"]


def test_an_answer_to_a_question_that_came_back_late_is_heard(tmp_path, monkeypatch):
    """He says it by himself, so the voice loop asks whether what is heard next was meant for him."""
    import together

    brain, _ = together.everything(tmp_path, monkeypatch)
    assert not brain.answers_question("yes")
    brain.other._open = (time.time() + 60, "0" * 16, "On your Mac: Shall I send it?")
    assert brain.answers_question("yes") and brain.answers_question("no, leave it")
    assert not brain.answers_question("so what are we having for dinner")
    assert brain.other.asking()  # only looked at, not used up


@pytest.mark.usefixtures("on_a_pc")
def test_the_part_for_here_is_a_request_like_any_other(answers, monkeypatch):
    sent, spoken = [], []
    other = answers.brain.other
    monkeypatch.setattr(other, "_go", lambda want: sent.append(want.text) or "On your Mac: Opening Spotify.")
    speaker = SimpleNamespace(say=lambda text: spoken.append(text if isinstance(text, str) else " ".join(text)), last_interrupted=False)
    entry = answers.main.respond(answers.brain, speaker, "open Spotify on my Mac and what's 15 percent of 240 on my PC", source="typed")
    assert sent == ["open Spotify"] and entry["reply"] == "36."
    assert spoken[:2] == ["On your Mac: Opening Spotify.", "36."] or "Spotify" in spoken[0] and "36" in spoken[1]


@pytest.mark.parametrize("said", ["Alright, well, tell it I updated the Jarvis on the PC and the Mac", "Okay so remind me to look at the notes on my Mac",
                                  "well, message Omar that the game is on my Mac", "Alright, what's the best browser on my Mac"])
def test_words_in_front_dont_hide_what_it_is(said):
    assert halves(said) is None and parse(said) is None


@pytest.mark.parametrize("said, there", [("Alright, open Google Chrome on my MacBook", "open Google Chrome"), ("okay so can you play some jazz on my Mac", "play some jazz")])
def test_words_in_front_are_left_out(said, there):
    want = parse(said)
    assert want.kind == "ask" and want.text == there


def told(side, text):
    """Said, and answered: what he says next is about this."""
    said = side.say(text)
    if said:
        side.last = (text, said)
    return said


@pytest.mark.parametrize("again", ["Try now.,", "try again", "Okay, I started you on the Mac, try now", "it's on now", "I've opened Jarvis on my MacBook", "how about now?", "you're running there now, so do it", "again"])
def test_try_now_repeats_what_could_not_be_asked(world, again):
    world.on["mac"] = False
    assert "is off" in told(world.pc, "Open chrome on my macbook")
    assert "is off" in told(world.pc, "try now")  # still off, and still remembered
    world.on["mac"] = True
    assert told(world.pc, again) == "On your Mac: Doing Open chrome."
    assert world.mac.asked == ["Open chrome"] and told(world.pc, "try now") is None  # done, so not twice


def test_try_now_after_asking_whether_it_is_on(world):
    world.on["mac"] = False
    told(world.pc, "open Spotify on my Mac")
    world.on["mac"] = True
    assert "running there" in told(world.pc, "is my Mac on?")
    assert "Doing open Spotify" in told(world.pc, "try now")


def test_try_now_about_something_else_is_left_alone(world):
    assert world.pc.say("try now") is None
    world.on["mac"] = False
    told(world.pc, "open Spotify on my Mac")
    world.on["mac"] = True
    assert world.pc.say("try the new Italian place") is None and world.pc.say("what's on now?") is None
    world.pc.last = ("open Toddle", "I couldn't open Toddle, sir.")
    assert world.pc.say("try again") is None
    told(world.pc, "is my Mac on?")
    assert world.pc.say("try again") is None and world.mac.asked == []


def test_a_plan_can_have_it_done_there(world):
    from jarvis.actions import Action, Plan, planner_prompt
    from test_actions import runner

    hands = runner()
    assert "aren't linked" in hands.run(Plan(actions=[Action("other_computer", text="open Chrome")]))
    hands.other = world.pc.other
    assert hands.run(Plan(say="On it.", actions=[Action("other_computer", text="open Chrome with my school profile")])) == "On your Mac: Doing open Chrome with my school profile."
    hands.run(Plan(actions=[Action("other_computer", text="close Chrome on my Mac")]))
    assert world.mac.asked == ["open Chrome with my school profile", "close Chrome"]
    world.mac.replies["write to Omar"] = {"said": "To Omar: hello. Shall I send it?", "asking": True}
    assert "Shall I send it?" in hands.run(Plan(actions=[Action("other_computer", text="write to Omar")]))
    assert world.pc.say("yes") and world.mac.asked[-1] == "yes"
    world.on["mac"] = False  # a plan can't have it done there now, says why, and "try now" is for that too
    said = hands.run(Plan(say="On it.", actions=[Action("other_computer", text="open Notes")]))
    assert "is off" in said
    world.pc.last = ("open Notes there", said)
    world.on["mac"] = True
    assert told(world.pc, "try now") == "On your Mac: Doing open Notes."
    on = planner_prompt("x", user="sir", name="Jarvis", other=world.pc.other.about())
    assert "- other_computer:" in on and "the user's Mac" in on and "- other_computer:" not in planner_prompt("x", user="sir", name="Jarvis")


def test_what_came_from_there_is_not_passed_back_by_a_plan(world):
    world.pc.other.from_there.on = True
    assert world.pc.other.about() == ""
    with pytest.raises(oc.CantDo):
        world.pc.other.pass_on("open Chrome")
    world.pc.other.from_there.on = False
    world.pc.other.refuse()
    assert world.pc.other.about() == ""
