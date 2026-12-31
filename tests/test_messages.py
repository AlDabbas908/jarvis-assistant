"""WhatsApp and Discord messages: what is understood, who is asked about, and that nothing goes without a yes."""
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest
from stand_ins.browser_clock import BrowserClock, TimedChrome

from jarvis.actions import ActionError, ActionRunner, Plan, planner_prompt
from jarvis.actions.discord import Discord, parse_person
from jarvis.actions.runner import Action
from jarvis.brain import Brain
from jarvis.config import load_config
from jarvis.messages import Contacts, Messages, Person, about_message, make_messages, phone_said, one_name, pick, pick_person, spell_phone, understand
from jarvis.own_chrome import ChromeError, OwnChrome, _chrome
from jarvis.whatsapp import NotLinked, NotThere, WhatsApp

PHONE = "962791234567"


def chat(name, last="", unread=0, group=False, who="", at="5:44 PM", mine=False, muted=False):
    """A chat as WhatsApp's list shows it."""
    return dict(name=name, id=f"{name}@{'g.us' if group else 'lid'}", group=group, at=at, last=last, who=who, unread=unread, mine=mine, muted=muted)


class FakeWhatsApp:
    """people: the names in his WhatsApp. results: what each send does instead of working."""

    def __init__(self, *results, people=(), linked=True):
        self.results, self.sent, self.links, self.readied = list(results), [], 0, 0
        self.people, self.linked, self.searched = list(people), linked, []
        self.has = []
        self.chats, self.messages, self.opened = [], [], []  # for reading: the list, what is in a chat, and those opened

    def find(self, queries, fits):
        self.searched.append(queries)
        if not self.linked:
            raise NotLinked("no")
        return next(((i, found) for i, q in enumerate(queries) if (found := [n for n in self.people if fits(n, q)])), (0, []))

    def unread(self):
        if not self.linked:
            raise NotLinked("no")
        return [r for r in self.chats if r["unread"]]

    def look(self, queries, fits, opens=lambda found: None, enough=lambda ids: True):
        self.unread()
        i, found = next(((i, found) for i, q in enumerate(queries) if (found := [r for r in self.chats if fits(r["name"], q)])), (0, []))
        row = opens(found) if found else None
        return i, found, self.read(row, enough) if row else None

    def recent(self, wanted, opens=4, enough=lambda ids: len(ids) >= 12):
        if not self.linked:
            raise NotLinked("no")
        out = []
        for r in filter(wanted, self.chats):
            free = opens > 0 and not r["unread"]
            opens -= free
            out.append((r, self.read(r, enough) if free and self.messages else self.opened.append(r["name"]) if free else None))
        return out

    def read(self, row, enough=lambda ids: True):
        self.opened.append(row["name"])
        assert row["unread"] >= 0  # the real one goes by it
        n = next((n for n in range(1, len(self.messages) + 1) if enough([m["id"] for m in self.messages[-n:]])), len(self.messages))
        return self.messages[-n:]

    def send_to(self, name, text, still=None, *, direct=""):
        if direct:
            rows = [r for r in self.chats if not r["group"] and r["id"] == direct and r["name"] == name]
            if len(rows) != 1 or still and not still(rows[0]):
                raise NotThere("No matching private chat")
            return self.send(name, text)
        if self.people.count(name) != 1:
            raise NotThere(f"I couldn't find just one {name} on WhatsApp, so nothing was sent.")
        if still and not still(next(r for r in self.chats if r["name"] == name)):
            raise NotThere(f"{name}'s chat isn't as it was, so nothing was sent.")
        return self.send(name, text)

    def send(self, phone, text):
        got = self.results.pop(0) if self.results else "delivered"
        if isinstance(got, Exception):
            raise got
        self.sent.append((phone, text))
        return got

    def send_file(self, phone, file):
        return self.send(phone, Path(file))

    def send_file_to(self, name, file, still=None, *, direct=""):
        return self.send_to(name, Path(file), still, direct=direct)

    def take(self, row, ids, folder):
        """self.has: the names in the chat, which are their messages' ids too. One called broken doesn't come."""
        folder.mkdir(parents=True, exist_ok=True)
        for i in (i for i in ids if "broken" not in i):
            (folder / i).write_text("inside")
        return {i: None if "broken" in i else folder / i for i in ids}

    def files(self, row, words, folder):
        """self.has: the names in the chat. One called broken doesn't come."""
        self.opened.append(row["name"])
        got = []
        for name in (n for n in self.has if words.lower() in n.lower()):
            folder.mkdir(parents=True, exist_ok=True)
            if "broken" not in name:
                (folder / name).write_text("inside")
            got.append(({"id": name, "mine": False, "who": "Omar", "at": "5:41 PM", "file": name}, None if "broken" in name else folder / name))
        return got

    def link(self):
        self.links += 1

    def get_ready(self):
        self.readied += 1


class FakeView:
    """Discord's window: people it knows, which chat is open and what is in its box."""

    def __init__(self, pc, people=()):
        self.pc, self.people = pc, list(people)
        self.looking, self.at, self.box, self.open = None, 0, {}, "general"
        self.front, self.found, self.wrong_chat = True, True, False

    find = ready = lambda self: self.found
    to_front = in_front = lambda self: self.front
    wait_ready = focus_box = lambda self: None
    switcher_open = lambda self: self.looking is not None
    query = lambda self: self.looking
    results = lambda self: [f"{a}, User, {b}" for a, b in self.people if self.looking[1:].lower() in f"{a} {b}".lower()] + ["general, Text Channel, Padel"]
    chosen = lambda self: self.results()[self.at]
    box_name = lambda self: f"Message {'#' if self.open == 'general' else '@'}{self.open}"
    box_focused = lambda self: True
    box_text = lambda self: self.box.get(self.open, "")

    def type(self, text):
        if self.looking is not None:
            self.looking += text
        else:
            self.box[self.open] = self.box_text() + text

    def press(self, keys):
        self.pc.keys.append(keys)
        if keys == "ctrl+k":
            self.looking, self.at = "", 0
        elif keys == "down":
            self.at = (self.at + 1) % len(self.results())
        elif keys == "esc":
            self.looking = None
        elif keys == "enter" and self.looking is not None:
            self.open = "general" if self.wrong_chat else self.chosen().split(", User")[0]
            self.looking = None
        elif keys == "enter":
            raise AssertionError("Jarvis pressed Enter in a Discord chat")
        elif keys == "backspace":
            self.box[self.open] = ""
        elif keys == "shift+enter":
            self.box[self.open] += "\n"


class FakePC:
    def spotify_playlists(self):
        return []

    def spotify_playing(self):
        return False

    def __init__(self):
        self.keys, self.opened, self.view = [], [], None

    def press(self, keys): self.view.press(keys)
    def type_text(self, text): self.view.type(text)
    def open(self, what): self.opened.append(what); self.view.found = True; return what
    def resolve(self, what): return None
    def closest(self, what): return None


class FakeNotes:
    def __init__(self, *names): self._names = list(names)
    def names(self): return self._names
    def text(self): return "\n".join(f"- {n}" for n in self._names)


def make(tmp_path, *people, notes=(), whatsapp=None, known=""):
    pc = FakePC()
    pc.view = FakeView(pc, people)
    runner = ActionRunner(pc, None, settle_seconds=0)
    file = tmp_path / "contacts.md"
    if known:
        file.write_text(known, encoding="utf-8")
    runner.messages = Messages(runner, Contacts(file, FakeNotes(*notes), "962"), whatsapp or FakeWhatsApp(),
                               Discord(pc, pc.view, sleep=lambda s: None))
    return runner


def say(runner, app, to, text="Padel is at six"):
    return runner.run(Plan(say="Sent!", actions=[Action("message", app, text=text, to=to)]))


# ---------- understanding ----------
@pytest.mark.parametrize("said,app,who,text", [
    ("Message Abbas on WhatsApp that padel is at six.", "whatsapp", "Abbas", "Padel is at six"),
    ("Hey Jarvis, can you message Abbas on What's App that padel is at six please?", "whatsapp", "Abbas", "Padel is at six"),
    ("Text Omar Haddad on Discord saying I'm on my way", "discord", "Omar Haddad", "I'm on my way"),
    ("Tell Abbas on Discord I'll be ten minutes late", "discord", "Abbas", "I'll be ten minutes late"),
    ("Tell Abbas on Discord that I'm late", "discord", "Abbas", "I'm late"),
    ("Send Sara a WhatsApp saying happy birthday", "whatsapp", "Sara", "Happy birthday"),
    ("Send a WhatsApp message to Sara saying are you free tonight?", "whatsapp", "Sara", "Are you free tonight?"),
    ("Send a message to my brother on whatsapp: bring the ball", "whatsapp", "brother", "Bring the ball"),
    ("WhatsApp Abbas that I'm here", "whatsapp", "Abbas", "I'm here"),
    ("Text Abbas that padel is at six on WhatsApp", "whatsapp", "Abbas", "Padel is at six"),
    ("DM Abbas on this cord saying get online", "discord", "Abbas", "Get online"),
])
def test_word_for_word_messages_need_no_model(said, app, who, text):
    a = understand(said)
    assert (a.tool, a.target, a.to, a.text) == ("message", app, who, text)
    assert about_message(said)


@pytest.mark.parametrize("said", [
    "Message Abbas on WhatsApp", "Message him on WhatsApp that I'm late", "Tell Abbas on WhatsApp that he should bring the ball",
    "Ask Abbas on Discord if he's coming", "Message Abbas on WhatsApp that I'm late and then open Spotify",
    "Tell Abbas on WhatsApp to bring the ball", "Message the padel group on WhatsApp that it's off",
])
def test_the_rest_goes_to_the_planner(said):
    assert understand(said) is None and about_message(said)


@pytest.mark.parametrize("said", [
    "Open WhatsApp", "Open Discord", "What is Discord?", "How do I message someone on Discord?", "Did Abbas message me on WhatsApp?",
    "Email Abbas that padel is at six", "What's up?", "What's up with Abbas?", "Close Discord", "Tell me a joke", "Is Discord down?",
    "Play some music on Discord", "Message the Website project that the login is broken",
])
def test_other_requests_are_left_alone(said):
    assert understand(said) is None and not about_message(said)


@pytest.mark.parametrize("said,number", [
    ("079 123 4567", PHONE), ("It's 0791234567.", PHONE), ("+962 79 123 4567", PHONE), ("00962791234567", PHONE), ("79 123 4567", PHONE),
    ("oh seven nine, one two three, four five six seven", PHONE), ("0 7 9 1 2 3 4 5 6 7", PHONE), ("zero seven nine double one two three four five six", "962791123456"),
    ("+44 7700 900123", "447700900123"), ("what time is it", None), ("at 6", None), ("quarter past 10", None), ("yes", None), ("123", None),
])
def test_phone_numbers(said, number):
    assert phone_said(said, "962") == number


def test_a_number_is_said_back_the_local_way():
    assert spell_phone(PHONE, "962") == "079 123 4567"
    assert phone_said(spell_phone("447700900123", "962"), "962") == "447700900123"


@pytest.mark.parametrize("said,i", [("Hourani", 0), ("Abbas Khalil", 1), ("the second one", 1), ("The first.", 0), ("Abbas", None), ("what's the weather", None)])
def test_picking_one(said, i):
    assert pick(said, ["Abbas Hourani", "Abbas Khalil"]) == i


# ---------- WhatsApp ----------
def test_whatsapp_goes_only_after_a_yes(tmp_path):
    r = make(tmp_path, known="- Abbas Hourani: 079 123 4567\n")
    wa = r.messages.whatsapp
    assert say(r, "whatsapp", "Abbas") == 'To Abbas Hourani on WhatsApp: "Padel is at six" Shall I send it?'
    assert not wa.sent
    assert r.answer_pending("yes") == "Sent to Abbas Hourani, and it's been delivered."
    assert wa.sent == [(PHONE, "Padel is at six")]
    assert r.answer_pending("yes") == "That's already done, sir." and len(wa.sent) == 1


def test_a_no_sends_nothing_and_a_stray_yes_later_neither(tmp_path):
    r = make(tmp_path, known="- Abbas: 0791234567\n")
    say(r, "whatsapp", "Abbas")
    assert "left it" in r.answer_pending("no")
    say(r, "whatsapp", "Abbas")
    assert r.answer_pending("what time is it") is None
    assert r.answer_pending("yes") is None  # to something else by now
    assert not r.messages.whatsapp.sent
    assert r.answer_pending("send it") == "Sent to Abbas, and it's been delivered."


def test_a_change_goes_back_to_the_planner(tmp_path):
    r = make(tmp_path, known="- Abbas: 0791234567\n")
    say(r, "whatsapp", "Abbas")
    assert r.answer_pending("make it seven") is None
    assert "Abbas" in r.changing and "Padel is at six" in r.changing
    assert r.answer_pending("yes") is None and not r.messages.whatsapp.sent


def test_the_number_is_asked_once_and_kept_after_it_worked(tmp_path):
    r = make(tmp_path)
    assert "what's their number?" in say(r, "whatsapp", "Abbas")
    said = r.answer_pending("It's 079 123 4567")
    assert "Abbas, 079 123 4567," in said and "Shall I send it?" in said
    assert not (tmp_path / "contacts.md").exists()
    r.answer_pending("yes")
    assert "- Abbas: +962791234567" in (tmp_path / "contacts.md").read_text()
    assert say(r, "whatsapp", "Abbas").startswith("To Abbas on WhatsApp")


def test_an_answer_that_is_no_number_drops_it(tmp_path):
    r = make(tmp_path)
    say(r, "whatsapp", "Abbas")
    assert r.answer_pending("yes") is None and not r.awaiting()
    say(r, "whatsapp", "Abbas")
    assert r.answer_pending("open Spotify") is None and not r.awaiting()


def test_a_name_that_fits_two_people_is_asked_about(tmp_path):
    r = make(tmp_path, known="- Abbas Hourani: 0791234567\n- Abbas Khalil: 0790000005\n")
    assert say(r, "whatsapp", "Abbas") == "Which Abbas: Abbas Hourani or Abbas Khalil?"
    assert r.answer_pending("Khalil").startswith("To Abbas Khalil on WhatsApp")
    assert r.answer_pending("yes") == "Sent to Abbas Khalil, and it's been delivered."
    assert r.messages.whatsapp.sent == [("962790000005", "Padel is at six")]


def test_someone_only_in_the_notes_counts_too(tmp_path):
    r = make(tmp_path, known="- Abbas Hourani: 0791234567\n", notes=["Mr Abbas Khalil", "Abbas Hourani"])
    assert say(r, "whatsapp", "Abbas") == "Which Abbas: Abbas Hourani or Mr Abbas Khalil?"
    assert "can't find Mr Abbas Khalil in your WhatsApp" in r.answer_pending("the second one")


def test_linking_whatsapp_then_send_it(tmp_path):
    wa = FakeWhatsApp(NotLinked("no"))
    r = make(tmp_path, whatsapp=wa, known="- Abbas: 0791234567\n")
    say(r, "whatsapp", "Abbas")
    said = r.answer_pending("yes")
    assert "scan" in said and wa.links == 1 and not wa.sent and r.awaiting()
    assert r.answer_pending("okay, send it") == "Sent to Abbas, and it's been delivered."


def test_not_sent_and_not_sure_are_said_plainly(tmp_path):
    r = make(tmp_path, whatsapp=FakeWhatsApp(ChromeError("That number isn't on WhatsApp."), ""), known="")
    say(r, "whatsapp", "Abbas"); r.answer_pending("0791234567")
    assert "isn't on WhatsApp" in r.answer_pending("yes")
    assert not (tmp_path / "contacts.md").exists()
    say(r, "whatsapp", "Abbas"); r.answer_pending("0791234567")
    assert "can't find the message" in r.answer_pending("yes")
    assert not r.awaiting()


@pytest.mark.parametrize("got,said", [("sent", "hasn't reached their phone yet"), ("delivered", "been delivered"), ("read", "they've read it"),
                                      ("waiting", "hasn't left this PC"), ("failed", "couldn't send"), ("", "I haven't tried again")])
def test_how_far_it_got_is_said_and_it_is_never_sent_again(tmp_path, got, said):
    r = make(tmp_path, whatsapp=FakeWhatsApp(got), known="- Abbas: 0791234567\n")
    say(r, "whatsapp", "Abbas")
    assert said in r.answer_pending("yes") and not r.awaiting()
    r.answer_pending("yes")
    assert len(r.messages.whatsapp.sent) == 1


def test_the_steps_after_it_wait_through_every_question(tmp_path):
    r = make(tmp_path)
    r.run(Plan(actions=[Action("message", "whatsapp", text="Hi", to="Abbas"), Action("open", "Spotify")]))
    r.answer_pending("0791234567")
    assert not r.pc.opened
    assert r.answer_pending("yes") == "Sent to Abbas, and it's been delivered. Opening Spotify."


def test_whatsapp_is_searched_by_name_and_no_number_is_asked_for(tmp_path):
    """What went wrong on 2026-12-22: "You said you had no number for him. His number should be saved as a contact in WhatsApp"."""
    r = make(tmp_path, whatsapp=FakeWhatsApp(people=["Mum", "Abbas Hourani 🎾"]), notes=["Mr Abbas Hourani"])
    wa = r.messages.whatsapp
    assert say(r, "whatsapp", "Abbas Hourani", "Which IAs do you have left?") == 'To Abbas Hourani 🎾 on WhatsApp: "Which IAs do you have left?" Shall I send it?'
    assert wa.searched == [["Abbas Hourani", "Abbas"]] and not wa.sent
    assert r.answer_pending("yes") == "Sent to Abbas Hourani 🎾, and it's been delivered."
    assert wa.sent == [("Abbas Hourani 🎾", "Which IAs do you have left?")]
    assert '- Abbas Hourani: whatsapp "Abbas Hourani 🎾"' in (tmp_path / "contacts.md").read_text(encoding="utf-8")
    assert say(r, "whatsapp", "Abbas").startswith("To Abbas Hourani 🎾 on WhatsApp") and len(wa.searched) == 1  # known from then on


def test_several_in_whatsapp_are_asked_about(tmp_path):
    r = make(tmp_path, whatsapp=FakeWhatsApp(people=["Abbas Hourani", "Abbas Khalil", "Omar"]))
    assert say(r, "whatsapp", "Abbas") == "Which Abbas: Abbas Hourani or Abbas Khalil?"
    assert r.answer_pending("Khalil").startswith("To Abbas Khalil on WhatsApp") and not r.messages.whatsapp.sent
    r.answer_pending("yes")
    assert r.messages.whatsapp.sent == [("Abbas Khalil", "Padel is at six")]
    assert '- Abbas Khalil: whatsapp "Abbas Khalil"' in (tmp_path / "contacts.md").read_text()
    assert say(r, "whatsapp", "Abbas Hourani").startswith("To Abbas Hourani on")


def test_a_full_name_comes_before_one_it_is_part_of(tmp_path):
    r = make(tmp_path, whatsapp=FakeWhatsApp(people=["Abbas Hourani Work", "Abbas Hourani"]))
    assert say(r, "whatsapp", "Abbas Hourani").startswith("To Abbas Hourani on")


def test_only_the_first_name_fits(tmp_path):
    r = make(tmp_path, whatsapp=FakeWhatsApp(people=["Abbas H"]))
    assert say(r, "whatsapp", "Abbas Hourani").startswith("I can't find Abbas Hourani in your WhatsApp, but there's Abbas H. To Abbas H on WhatsApp")
    r.answer_pending("yes")
    assert '- Abbas Hourani: whatsapp "Abbas H"' in (tmp_path / "contacts.md").read_text()


def test_two_people_saved_under_the_same_name(tmp_path):
    r = make(tmp_path, whatsapp=FakeWhatsApp(people=["Abbas", "Abbas"]))
    assert "more than one Abbas" in say(r, "whatsapp", "Abbas")
    assert "079 123 4567" in r.answer_pending("0791234567")
    r.answer_pending("yes")
    assert r.messages.whatsapp.sent == [(PHONE, "Padel is at six")]


@pytest.mark.parametrize("said", ["He's saved as Abood", "try Abood", "It's under Abood."])
def test_told_the_name_they_are_saved_under(tmp_path, said):
    r = make(tmp_path, whatsapp=FakeWhatsApp(people=["Abood 7"]))
    assert "What name are they saved under" in say(r, "whatsapp", "Abbas")
    assert r.answer_pending(said).startswith("To Abood 7 on WhatsApp")
    r.answer_pending("yes")
    assert '- Abbas: whatsapp "Abood 7"' in (tmp_path / "contacts.md").read_text()


@pytest.mark.parametrize("said", ["done", "Okay, it's linked", "yes", "I've scanned it", "They're up now", "Alright, should be done"])
def test_the_code_comes_before_the_search(tmp_path, said):
    wa = FakeWhatsApp(people=["Abbas Hourani"], linked=False)
    r = make(tmp_path, whatsapp=wa)
    assert "scan it" in say(r, "whatsapp", "Abbas") and wa.links == 1
    wa.linked = True
    assert r.answer_pending(said).startswith("To Abbas Hourani on WhatsApp") and not wa.sent
    assert r.answer_pending("yes") == "Sent to Abbas Hourani, and it's been delivered."


def test_a_contact_renamed_in_whatsapp_is_looked_for_again(tmp_path):
    wa = FakeWhatsApp(people=["Abbas Hourani (padel)"])
    r = make(tmp_path, whatsapp=wa, known='- Abbas Hourani: whatsapp "Abbas H"\n')
    assert say(r, "whatsapp", "Abbas").startswith("To Abbas H on")
    assert r.answer_pending("yes").startswith("To Abbas Hourani (padel) on") and not wa.sent
    r.answer_pending("yes")
    assert '- Abbas Hourani: whatsapp "Abbas Hourani (padel)"' in (tmp_path / "contacts.md").read_text()


def test_whatsapp_not_working_is_said_and_nothing_waits(tmp_path):
    wa = FakeWhatsApp()
    wa.find = lambda *a: (_ for _ in ()).throw(ChromeError("WhatsApp's search didn't work, so nothing was sent."))
    r = make(tmp_path, whatsapp=wa)
    assert "search didn't work" in say(r, "whatsapp", "Abbas") and not r.awaiting()


# ---------- Discord ----------
ABBAS, OTHER = ("Abbas", "abbas_h"), ("Abbas K", "khalil9")


def test_discord_types_it_and_leaves_enter_to_the_user(tmp_path):
    r = make(tmp_path, ("Zed", "abbasfan"), ABBAS)
    assert say(r, "discord", "Abbas") == 'It\'s in your Discord chat with Abbas, username abbas_h: "Padel is at six" Press Enter to send it.'
    view = r.pc.view
    assert view.open == "Abbas" and view.box["Abbas"] == "Padel is at six"
    assert "Enter is yours" in r.answer_pending("send it")
    view.box["Abbas"] = ""  # the user presses it
    assert r.answer_pending("done") == "Good, it's gone."


@pytest.mark.parametrize("said, phone", [
    ("remember that Sara's number is 0791234567", "962791234567"), ("remember that Sara's new number is 0791234567", "962791234567"),
    ("remember that Sara's mum's number is 0791234567", ""), ("remember that Sara's brother Omar's mobile is 0791234567", "")])
def test_a_number_in_the_notes_is_only_its_owners(tmp_path, said, phone):
    from jarvis.notes import Notes

    notes = Notes(tmp_path / "notes.md")
    notes.remember(said)
    assert [p.phone for p in Contacts(tmp_path / "contacts.md", notes, "962").find("Sara")] == [phone]


def test_discord_isnt_said_to_have_sent_it_when_another_chat_is_in_front(tmp_path):
    r = make(tmp_path, ABBAS)
    say(r, "discord", "Abbas")
    r.pc.view.open = "general"
    assert "can't tell whether it went" in r.answer_pending("yes") and r.pc.view.box["Abbas"] == "Padel is at six"
    assert r.messages._typed == {"Abbas": "Padel is at six"}  # so the next one takes its place in the box


@pytest.mark.parametrize("app, sent", [("whatsapp", "Sent to Abbas Hourani"), ("discord", "It's in your Discord chat")])
def test_a_sent_message_is_said_to_be_sent_when_contacts_is_locked(tmp_path, monkeypatch, app, sent):
    r = make(tmp_path, ABBAS, whatsapp=FakeWhatsApp(people=["Abbas Hourani"]), known="- Abbas Hourani: discord abbas_h\n")

    def locked(*a, **k):
        raise PermissionError(13, "It is open in another program")
    monkeypatch.setattr(Contacts, "save", locked)
    said = say(r, app, "Abbas")
    assert sent in (r.answer_pending("yes") if app == "whatsapp" else said)


def test_discord_asks_which_and_remembers(tmp_path):
    r = make(tmp_path, ("Abbas H", "abbas_h"), OTHER)
    assert "Abbas H, username abbas_h or Abbas K, username khalil9" in say(r, "discord", "Abbas")
    assert r.pc.view.looking is None and not r.pc.view.box
    assert "Abbas K, username khalil9" in r.answer_pending("the second one")
    assert "- Abbas: discord khalil9" in (tmp_path / "contacts.md").read_text()
    r.pc.view.box.clear()
    assert "khalil9" in say(r, "discord", "Abbas")


def test_discord_checks_when_only_the_first_name_fits(tmp_path):
    r = make(tmp_path, ("Abbas H", "abbas_h"), notes=["Mr Abbas Hourani"])
    assert say(r, "discord", "Abbas").endswith("Abbas H, username abbas_h. Is that Mr Abbas Hourani?")
    assert not r.pc.view.box
    assert "Press Enter" in r.answer_pending("Yes, that's him.")
    assert "discord abbas_h" in (tmp_path / "contacts.md").read_text()


def test_discord_with_many_of_one_name(tmp_path):
    r = make(tmp_path, *[(f"Omar {x}", f"omar_{x.lower()}") for x in ("Aziz", "Badr", "Dahl", "Eid", "Fares")])
    assert say(r, "discord", "Omar").endswith("Omar Dahl, username omar_dahl or someone else?")
    assert "username omar_fares" in r.answer_pending("Omar Fares")


def test_discord_never_types_in_the_wrong_chat(tmp_path):
    r = make(tmp_path, ABBAS)
    r.pc.view.wrong_chat = True
    assert "typed nothing" in say(r, "discord", "Abbas")
    assert not r.pc.view.box and not r.awaiting()


def test_discord_leaves_a_half_written_message_alone_but_replaces_its_own(tmp_path):
    r = make(tmp_path, ABBAS)
    say(r, "discord", "Abbas")
    say(r, "discord", "Abbas", "Padel is at seven")
    assert r.pc.view.box["Abbas"] == "Padel is at seven"
    r.pc.view.box["Abbas"] = "my own words"
    assert "half-written" in say(r, "discord", "Abbas")
    assert r.pc.view.box["Abbas"] == "my own words"


def test_discord_line_breaks_and_a_leading_slash(tmp_path):
    r = make(tmp_path, ABBAS)
    say(r, "discord", "Abbas", "/Hi\nPadel at six")
    assert r.pc.view.box["Abbas"] == "Hi\nPadel at six" and "enter" not in r.pc.keys[2:]


def test_discord_asks_for_a_username_it_cannot_find(tmp_path):
    r = make(tmp_path, ("Shadow", "shadow_7"))
    assert "username" in say(r, "discord", "Abbas")
    assert "Shadow, username shadow_7" in r.answer_pending("it's shadow_7")


def test_discord_stops_when_another_window_comes_up(tmp_path):
    r = make(tmp_path, ABBAS)
    r.pc.view.front = False
    assert "front" in say(r, "discord", "Abbas") and not r.pc.view.box


def test_discord_names_in_fancy_letters(tmp_path):
    r = make(tmp_path, ("𝓐𝓫𝓫𝓪𝓼 🎾", "abbas_h"))
    assert "username abbas_h" in say(r, "discord", "Abbas") and r.awaiting()


def test_discord_result_labels():
    assert parse_person("Abbas, the 2nd, User, abbas.h") == ("Abbas, the 2nd", "abbas.h")
    assert parse_person("general, Text Channel, Padel") is None


# ---------- contacts.md ----------
def test_contacts_keep_what_the_user_wrote(tmp_path):
    file = tmp_path / "contacts.md"
    file.write_text("<!-- - Old: 0791111111 -->\n# Friends\n- Sam Smith: +44 7700 900123, discord sam.s\n- Omar: discord omar\n", encoding="utf-8")
    c = Contacts(file, country="962")
    assert [(p.name, p.phone, p.discord) for p in c.all()] == [("Sam Smith", "447700900123", "sam.s"), ("Omar", "", "omar")]
    c.save(c.find("omar")[0].__class__("Omar", PHONE))
    text = file.read_text(encoding="utf-8")
    assert "- Omar: +962791234567, discord omar" in text and "# Friends\n- Sam Smith: +44 7700 900123, discord sam.s\n" in text


def test_contacts_with_a_whatsapp_name(tmp_path):
    c = Contacts(tmp_path / "contacts.md", country="962")
    odd = Person("Sam", PHONE, "sam.s", 'Sam "7" \\ discord 0790000000: x')
    c.save(Person("Sam", discord="sam.s")); c.save(odd)
    assert c.all() == [odd]


def test_the_app_not_said(tmp_path):
    r = make(tmp_path, ABBAS, known="- Abbas: discord abbas_h\n- Sara: 0791234567\n")
    assert "Discord" in say(r, "", "Abbas")
    assert "WhatsApp" in say(r, "", "Sara") and "WhatsApp" in say(r, "", "Nobody")


# ---------- in Jarvis ----------
def test_from_what_is_said_to_sent(tmp_path):
    r = make(tmp_path, known="- Abbas: 0791234567\n")
    cfg = load_config()
    brain = Brain(cfg, ask=lambda *a, **k: pytest.fail("no model is needed"), actions=r, claude=None)
    text = "Message Abbas on WhatsApp that padel is at six"
    assert brain.instant(text) is None
    d = brain.route(text)
    assert d.route == "pc"
    assert "Shall I send it?" in brain.answer(text, d).spoken
    assert brain.instant("Yes please").spoken == "Sent to Abbas, and it's been delivered."


def test_the_planner_hears_about_it_only_when_on():
    assert "- message:" in planner_prompt("x", user="sir", name="Jarvis", messages=True)
    assert "- message:" not in planner_prompt("x", user="sir", name="Jarvis")


def test_switched_off(tmp_path):
    cfg = load_config()
    cfg.raw["messages"] = {"enabled": False}
    assert make_messages(cfg, object()) is None
    with pytest.raises(ActionError):
        ActionRunner(FakePC(), None)._do(Action("message", "whatsapp", text="x", to="y"))


# ---------- the real whatsapp.py in a real Chrome, against a stand-in site ----------
SITE = Path(__file__).with_name("whatsapp_site.html")
CHROME = _chrome() or next((p for p in ["/opt/pw-browsers/chromium"] if Path(p).is_file()), None)


_opened = []


@pytest.fixture
def site():
    got = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200); self.send_header("content-type", "text/html; charset=utf-8"); self.end_headers()
            self.wfile.write(SITE.read_bytes())

        def do_POST(self):
            got.append(tuple(json.loads(self.rfile.read(int(self.headers["content-length"])))))
            self.send_response(204); self.end_headers()

        def log_message(self, *a): pass
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, args=(0.02,), daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}", got
    while _opened:  # they stay open for the next request
        _opened.pop().let_go()
    server.shutdown()
    server.server_close()


@pytest.mark.skipif(not CHROME, reason="needs Chrome")
@pytest.mark.parametrize("last,result", [("7", "delivered"), ("1", NotLinked), ("2", "isn't on WhatsApp"), ("3", "something else"), ("4", "waiting")])
def test_sends_through_a_real_browser(tmp_path, site, chat_clock, last, result):
    url, got = site
    w = browser(tmp_path, url, clock=chat_clock)
    phone, text = "96279123456" + last, "Padel & \"pizza\" at six?\nقهوة ☕ + 100%"
    if result in ("delivered", "waiting"):
        assert w.send(phone, text) == result
        assert [(p, t.strip()) for p, t in got] == [(phone, text)]
    else:
        with pytest.raises(result if isinstance(result, type) else ChromeError) as e:
            w.send(phone, text)
        assert not got and (isinstance(result, type) or result in str(e.value))


@pytest.fixture
def chat_clock(monkeypatch):
    clock = BrowserClock()
    monkeypatch.setattr("jarvis.whatsapp.time", clock)
    return clock


def browser(tmp_path, url, clock=None, **more):
    pytest.importorskip("websocket")
    if clock:
        _opened.append(TimedChrome(tmp_path / "b", CHROME, clock))
        more["sleep"] = clock.sleep
    else:  # Real time for browser lifetime, animations and downloads.
        _opened.append(OwnChrome(tmp_path / "b", chrome=CHROME, flags=["--no-sandbox"]))
    return WhatsApp(_opened[-1], site=url, **{"load_seconds": 20, "gone_seconds": 3, **more})


def fits(shown, query):
    return query.lower() in shown.lower()


@pytest.mark.skipif(not CHROME, reason="needs Chrome")
@pytest.mark.parametrize("page,queries,found", [
    ("list", ["Abbas"], (0, ["Abbas Hourani 🎾", "Abbas Khalil"])),  # no groups, and no chats that only mention him
    ("old", ["Abbas Hourani"], (0, ["Abbas Hourani 🎾"])),
    ("late", ["Sam Smith", "Sam"], (1, ["Sam Twin", "Sam Twin"])),
    ("list", ["Zed"], (0, [])),
])
def test_finds_people_in_a_real_browser(tmp_path, site, chat_clock, page, queries, found):
    assert browser(tmp_path, f"{site[0]}/{page}", clock=chat_clock).find(queries, fits) == found
    assert not site[1]


@pytest.mark.skipif(not CHROME, reason="needs Chrome")
def test_finding_needs_the_code_scanned(tmp_path, site, chat_clock):
    with pytest.raises(NotLinked):
        browser(tmp_path, f"{site[0]}/unlinked", clock=chat_clock).find(["Abbas"], fits)


@pytest.mark.skipif(not CHROME, reason="needs Chrome")
@pytest.mark.parametrize("page,name,wrong", [
    ("list", "Abbas Hourani 🎾", None), ("old", "Abbas Khalil", None), ("wrong", "Abbas Khalil", "couldn't be sure"),
    ("draft", "Abbas Khalil", "half-written"), ("list", "Sam Twin", "just one"), ("list", "Abbas", "just one"), ("list", "Abbas padel", "just one"),
])
def test_sends_by_name_in_a_real_browser(tmp_path, site, chat_clock, page, name, wrong):
    url, got = site
    w, text = browser(tmp_path, f"{url}/{page}", clock=chat_clock), "Which IAs are left?\n\nقهوة ☕ + 100%"
    if wrong:
        with pytest.raises(ChromeError, match=wrong):
            w.send_to(name, text)
        assert not got
    else:
        assert w.send_to(name, text) == "delivered"
        assert [(n, "".join(t.split())) for n, t in got] == [(name, "".join(text.split()))] and "\n" in got[0][1].strip()


@pytest.mark.skipif(not CHROME, reason="needs Chrome")
@pytest.mark.parametrize("page,got", [("onetick", "sent"), ("waiting", "waiting"), ("lost", ""), ("failed", "failed")])
def test_how_far_a_message_got_in_a_real_browser(tmp_path, site, chat_clock, page, got):
    text = "Which IAs are left?"  # already said once in that chat, which mustn't be taken for this one
    assert browser(tmp_path, f"{site[0]}/{page}", clock=chat_clock, arrive_seconds=1).send_to("Abbas Khalil", text) == got
    assert len(site[1]) == 1


@pytest.mark.skipif(not CHROME, reason="needs Chrome")
@pytest.mark.parametrize("page,wrong", [("list", None), ("nofiles", "didn't take the file"), ("draft", "half-written"), ("wrong", "couldn't be sure")])
def test_sends_a_file_in_a_real_browser(tmp_path, site, monkeypatch, page, wrong):
    monkeypatch.setattr("jarvis.whatsapp.FILE_SECONDS", 3)
    clip = tmp_path / "Rocket League 2026-12-23.mp4"
    clip.write_bytes(b"x" * 5000)
    w = browser(tmp_path, f"{site[0]}/{page}")
    if wrong:
        with pytest.raises(ChromeError, match=wrong):
            w.send_file_to("Abbas Khalil", clip)
        assert not site[1]
    else:
        assert w.send_file_to("Abbas Khalil", clip) == "delivered"
        assert site[1] == [["Abbas Khalil", f"file {clip.name} 5000"]] or site[1] == [("Abbas Khalil", f"file {clip.name} 5000")]


@pytest.mark.skipif(not CHROME, reason="needs Chrome")
def test_sends_a_file_to_a_number_in_a_real_browser(tmp_path, site):
    clip = tmp_path / "a.mp4"
    clip.write_bytes(b"x" * 10)
    assert browser(tmp_path, site[0]).send_file("962791234567", clip) == "delivered"
    assert [tuple(g) for g in site[1]] == [("962791234567", "file a.mp4 10")]


@pytest.mark.parametrize("country, said, number", [
    ("962", "962 555 079", "962962555079"), ("962", "962 79 555 1234", "962795551234"),
    ("44", "44 079 555 12", "444407955512"), ("1", "1 079 555 123", "11079555123"),
    ("49", "49 079 555 123", None), ("49", "+49 079 555 123", "49079555123"),
    ("49", "00 49 079 555 123", "49079555123"), ("49", "049 079 555 123", "4949079555123"),
])
def test_local_number_can_begin_with_the_country_code(country, said, number):
    assert phone_said(said, country) == number


def test_ambiguous_number_needs_a_choice_and_then_a_yes(tmp_path):
    r = make(tmp_path)
    r.messages.contacts.country = "49"
    say(r, "whatsapp", "Mira")
    question = r.answer_pending("49 079 555 123")
    assert "local" in question and "international" in question and "send it" not in question
    assert "Shall I send it?" in r.answer_pending("local")
    assert not r.messages.whatsapp.sent and not r.messages.contacts.all()


def test_ambiguous_number_in_an_errand_is_a_question(tmp_path):
    from jarvis.actions.pc import ActionError
    r = make(tmp_path)
    r.messages.contacts.country = "49"
    with pytest.raises(ActionError, match="local.*international"):
        r.messages.whose("49 079 555 123")


@pytest.mark.parametrize("user, box", [
    ("Usuario", "Enviar mensaje a @Mira"), ("Utilisateur", "Envoyer un message à @Mira"),
    ("Benutzer", "Nachricht an @Mira"), ("Utente", "Invia un messaggio a @Mira"),
    ("Usuário", "Conversar em @Mira"), ("مستخدم", "إرسال رسالة إلى @Mira"),
])
def test_discord_checks_a_localised_dm_before_typing(tmp_path, user, box):
    r = make(tmp_path)
    app, view = r.messages.discord, r.pc.view
    assert parse_person(f"Mira, {user}, mira_demo") == ("Mira", "mira_demo")
    view.box_name = lambda: box
    assert app._opened("Mira") == "Mira" and app.waiting("Mira", "") is True
    assert app.waiting("Mir", "") is None
    view.box_name = lambda: box.replace("@", "#")
    assert app.waiting("Mira", "") is None


def test_discord_prefers_the_switcher_id_and_recognises_the_attachment_control(monkeypatch):
    from types import SimpleNamespace
    from jarvis.actions.discord import DiscordWindow

    view = DiscordWindow()
    item = lambda name, key="": SimpleNamespace(CurrentName=name, CurrentAutomationId=key)
    switcher = item("Wechseln", "quick-switcher-input")
    box = item("Nachricht an @Mira")
    monkeypatch.setattr(view, "_of", lambda e, k, default="": getattr(e, k, default))
    monkeypatch.setattr(view, "_all", lambda *a: [item("Quick Switcher"), switcher, box, item("Notes.txt"), item("Anhang entfernen")])
    assert view._switcher() is switcher and view._box() is box and view.shows("Notes")
    monkeypatch.setattr(view, "_all", lambda *a: [item("Selector rápido")])
    assert view.switcher_open()


def test_an_ambiguous_saved_number_is_not_looked_up_as_a_name(tmp_path):
    r = make(tmp_path, known="- Mira: 49 079 555 123")
    r.messages.contacts.country = "49"
    assert "international" in say(r, "whatsapp", "Mira")
    assert "Shall I send it?" in r.answer_pending("international")
    assert not r.messages.whatsapp.sent


def test_user_label_embedded_in_a_group_name_is_not_a_recipient():
    assert parse_person("Mira, Usuario, mira_demo, Group DM, 4 members") is None


@pytest.mark.skipif(not CHROME, reason="needs Chrome")
def test_full_then_first_name_on_one_complete_page(tmp_path, site, chat_clock, monkeypatch):
    from jarvis.messages import named
    w = browser(tmp_path, f"{site[0]}/news", clock=chat_clock)
    w.check()
    called, search = [], w._search

    def count(page, query):
        called.append(query)
        return search(page, query)

    monkeypatch.setattr(w, "_search", count)
    assert w.find(["Omar Nasser", "Omar"], named) == (1, ["Omar"])
    assert called == ["Omar"]
    assert w.find(["Abbas old", "Abbas"], named) == (0, ["Abbas old"])
    assert called == ["Omar", "Abbas"] and not site[1]
    w.chrome._kept.page.eval("document.querySelector('#pane-side').style.cssText='height:35px;overflow:auto'")
    assert w.find(["Abbas old", "Abbas"], named) == (0, ["Abbas old"])
    assert called[-2:] == ["Abbas", "Abbas old"] and not site[1]


@pytest.mark.parametrize("people", [[], ["Lina Dar", "Lina Dar"]])
def test_errand_needs_one_distinct_whatsapp_contact(tmp_path, people):
    r = make(tmp_path, whatsapp=FakeWhatsApp(people=people))
    with pytest.raises(ActionError, match="number"):
        r.messages.whose("Lina Dar")
    assert not r.messages.whatsapp.sent


@pytest.mark.parametrize("old,focused", [("Nowhere", True), ("Now here", False)])
def test_whatsapp_does_not_send_previous_wording_or_press_enter_elsewhere(old, focused):
    from types import SimpleNamespace
    from jarvis.whatsapp import WhatsApp
    state = dict(box=old, flat="Nowhere", messages=[], focused=focused)
    page = SimpleNamespace(eval=lambda code: state, call=lambda *a, **k: pytest.fail("no keys"))
    with pytest.raises(ChromeError):
        WhatsApp(None, sleep=lambda s: None)._enter(page, "Now here", state)


@pytest.mark.parametrize("right,group", [(False, False), (True, True)])
def test_whatsapp_rechecks_the_recipient_after_waiting(right, group):
    from types import SimpleNamespace
    from jarvis.whatsapp import OPEN, WhatsApp

    state = dict(box="On my way", flat="Onmyway", focused=True, messages=[])
    page = SimpleNamespace(eval=lambda code: dict(right=right, group=group) if code.startswith(OPEN) else state,
                           call=lambda *a, **k: pytest.fail("no keys"))
    with pytest.raises(ChromeError, match="chat changed"):
        WhatsApp(None, sleep=lambda s: None)._enter(page, state["box"], state, "Lina Dar")


@pytest.mark.parametrize("heading,numbers,group", [("+962 79 555 0124", [], False), ("Lina", ["962795550124"], False),
                                                   ("Lina", [], True), ("", [], False)])
def test_whatsapp_number_link_rejects_a_different_chat(heading, numbers, group):
    from types import SimpleNamespace

    page = SimpleNamespace(eval=lambda code: dict(heading=heading, numbers=numbers, group=group))
    with pytest.raises(ChromeError, match="verify"):
        WhatsApp._number_chat(page, "962795550123")


def test_whatsapp_saved_number_still_checks_the_heading_after_waiting(monkeypatch):
    from contextlib import nullcontext
    from types import SimpleNamespace
    from jarvis.whatsapp import OPEN

    seen = iter([dict(heading="Lina Dar", numbers=[], group=False), dict(right=False, group=False)])
    state = dict(box="At the park", flat="Atthepark", focused=True, messages=[], linked=True, nobody=False)
    page = SimpleNamespace(go=lambda url: None, eval=lambda code: next(seen) if code.startswith(OPEN) else state,
                           call=lambda *a, **k: pytest.fail("no keys"))
    app = WhatsApp(None, sleep=lambda s: None)
    monkeypatch.setattr(app, "_page", lambda: nullcontext(page))
    with pytest.raises(ChromeError, match="chat changed"):
        app.send("962795550123", state["box"])


@pytest.mark.parametrize("which", [pick, pick_person])
@pytest.mark.parametrize("said,i", [
    ("Faris", 0), ("faris.", 0), ("Faris. Just faris.", 0), ("Just Faris.", 0), ("Faris, Faris", 0), ("I mean Faris", 0), ("no, just Faris", 0), ("Faris, not Abu Faris", 0),
    ("Abu Faris", 1), ("Abu Faris. Just Abu Faris.", 1), ("Not Faris, Abu Faris", 1), ("the first one", 0), ("not Faris", None), ("message Faris", None), ("yes", None), ("no", None),
])
def test_a_name_said_in_full_is_that_one_beside_a_longer_one(which, said, i):
    assert which(said, ["Faris", "Abu Faris"]) == i


def test_two_of_the_same_name_are_never_guessed_at():
    assert one_name("Faris", ["Faris", "faris"]) is None and one_name("Faris", ["Faris Hourani", "Faris Khalil"]) is None
    assert one_name("Faris", ["Fāris", "Abu Faris"]) == 0
