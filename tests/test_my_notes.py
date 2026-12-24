"""The user's own notes by voice: which words count as one, and that no note is ever lost or put in a vault."""
from datetime import datetime, timedelta

import pytest

pytest.importorskip("PIL")
from together import everything, owner

from jarvis.actions.runner import Action
from jarvis.config import load_config
from jarvis.my_notes import INTRO, MyNotes, make_my_notes, read_file, shared


class Clock:
    def __init__(self):
        self.now, self.ticks = datetime(2026, 12, 23, 16, 51, 7), 0.0  # a Wednesday

    def on(self, **kw):
        self.now += timedelta(**kw)
        self.ticks += timedelta(**kw).total_seconds()


class Desk:
    """Notes on their own, with the conversation kept as Brain keeps it."""

    def __init__(self, folder):
        self.clock, self.opened, self.history = Clock(), [], []
        self.notes = MyNotes(folder / "Documents" / "Jarvis notes" / "My notes.txt", start=self.opened.append,
                             now=lambda: self.clock.now, clock=lambda: self.clock.ticks)

    def say(self, text):
        said = self.notes.handle(text, self.history)
        self.history.append((text, said or "Something else."))
        self.clock.on(seconds=5)
        return said

    @property
    def all(self):
        return [n.text for n in self.notes.notes()]


@pytest.fixture
def desk(tmp_path):
    return Desk(tmp_path)


@pytest.fixture
def three(desk):
    for days, text in ((3, "The trip to Petra costs 40 dinars"), (1, "Bring the poster board on Sunday"), (0, "Ask Ms Dina about the poster")):
        assert desk.say(f"Note this down: {text}.")
        desk.clock.on(days=days)
    return desk


# ---------- taking one ----------
@pytest.mark.parametrize("said, noted", [
    ("Note this down: bring the poster board on Sunday.", "Bring the poster board on Sunday"),
    ("Note this down, buy milk", "Buy milk"), ("Hey Jarvis, note down that I need a charger", "I need a charger"), ("jot down buy milk", "Buy milk"),
    ("Can you note down the locker code is 4412, please?", "The locker code is 4412"), ("write this down. The answer is 42.", "The answer is 42"),
    ("Note that the deadline moved to Friday", "The deadline moved to Friday"), ("Note: the deadline moved", "The deadline moved"),
    ("Take a note: call mum. Then email Omar.", "Call mum. Then email Omar."), ("Make a note to email Omar", "Email Omar"),
    ("make a quick note that the lab closes at 4 p.m.", "The lab closes at 4 p.m."), ("Note to self, stop buying crisps", "Stop buying crisps"),
    ("Write this down buy milk", "Buy milk"), ("Note this. Buy bread.", "Buy bread"), ("Put this in my notes: buy bread", "Buy bread"),
    ("Make me a note for the physics test: bring a calculator", "The physics test: bring a calculator"), ("create a new note called shopping: eggs and bread", "Shopping: eggs and bread"),
    ("new note: IKEA before Friday", "IKEA before Friday"), ("add milk to my notes", "Milk"), ("Make a note of the wifi name, Zain 5G", "The wifi name, Zain 5G"),
    ("make a note about the physics test being moved to Thursday", "The physics test being moved to Thursday"),
    ("note down remind Omar that padel is at six", "Remind Omar that padel is at six"), ("add to my notes that Omar owes me five", "Omar owes me five")])
def test_a_note_is_written_down(desk, said, noted):
    assert desk.say(said).startswith("Noted, sir: ") and desk.all == [noted]


@pytest.mark.parametrize("said", [
    "take a note", "Take a note please.", "Note this down.", "make a note for me", "write this down", "new note", "Jarvis, can you take a quick note?", "take this note"])
def test_he_waits_for_the_words(desk, said):
    assert desk.say(said) == "Go ahead, sir. What should it say?" and desk.notes.waiting
    assert desk.say("Email Ms Dina about the extension.") == ("Noted, sir: Email Ms Dina about the extension. It's in My notes.txt, in the "
                                                             "Jarvis notes folder in your Documents.")
    assert desk.all == ["Email Ms Dina about the extension"] and not desk.notes.waiting


def test_what_it_is_about_first(desk):
    assert desk.say("Make a note about the physics test") == "What should I put about physics test, sir?"
    desk.say("bring a ruler")
    assert desk.all == ["Physics test: bring a ruler"]


def test_never_mind(desk):
    desk.say("take a note")
    assert desk.say("Never mind.") == "Very good, sir. No note taken." and not desk.all
    desk.say("take a note")
    desk.clock.on(minutes=5)
    assert desk.say("play some Drake") is None and not desk.all


def test_note_that_down_is_the_answer_or_what_you_said(desk):
    desk.history.append(("What's the boiling point of ethanol?", "78 degrees Celsius, sir."))
    desk.say("Note that down.")
    desk.history.append(("My locker code is 4412", "Very good, sir."))
    desk.say("make a note of that")
    assert desk.all == ["My locker code is 4412", "78 degrees Celsius, sir"]
    assert "What should it say?" in desk.say("note that down")  # the last thing was a note already


@pytest.mark.parametrize("said", [
    "Note down that Mr Haddad is my physics teacher", "remember that I hate mornings", "make a note in my calendar", "add a note to the email", "add a note to my dentist appointment",
    "write a note to Omar saying thanks", "write a note about friendship", "note down what Omar said on WhatsApp", "take notes", "write down the lyrics",
    "what do my notes say about ionic bonding?", "read me my notes on enzymes", "quiz me from my notes", "open my notes on enzymes", "email my notes to Omar",
    "make me some notes on tariffs", "delete it", "change it to six", "delete the email from Sara", "add milk to my shopping list", "put that in my chemistry notes",
    "find the notes I downloaded yesterday", "what else?", "the second one", "note", "create a note in Obsidian about waves", "change the subject to hello", "delete the sticky note", "read me my chemistry note", "what do my notes say about padel", "write me a note for my teacher saying I was sick", "note to Omar that I'm late", "read that", "find my note about padel"])
def test_other_things_are_left_alone(desk, said):
    assert desk.say(said) is None and not desk.notes.path.exists()


# ---------- hearing them ----------
def test_reading_them(three):
    assert three.say("Read my notes") == ("You have 3 notes. Today at 4:51 PM: Ask Ms Dina about the poster. Yesterday at 4:51 PM: Bring the poster board on Sunday. "
                                          "Wednesday: The trip to Petra costs 40 dinars.")
    assert three.notes.card["text"].count("- ") == 3
    assert three.say("what was my last note?") == "Today at 4:51 PM: Ask Ms Dina about the poster."
    assert "trip to Petra" in three.say("What did I note down about Petra?")
    assert three.say("what did I write down yesterday") == "Yesterday at 4:51 PM: Bring the poster board on Sunday."
    assert "2 notes" in three.say("what did I note about the poster")
    assert "costs 40" in three.say("find my note about the trip")
    assert three.say("what did I note down about padel") == "Nothing in your notes about padel, sir."
    assert three.say("read me the note about ionic bonding") is None  # a school one, perhaps


def test_by_its_name_and_straight_after(three):
    assert "costs 40" in three.say("read me the Petra note") and "costs 40" in three.say("read that back")
    assert three.say("add book a bus to it") and three.all[2] == "The trip to Petra costs 40 dinars. Book a bus"
    assert "Deleted" in three.say("delete that") and len(three.all) == 2
    three.history.append(("What's the time?", "Five, sir."))
    assert three.say("delete that") is None and len(three.all) == 2
    assert three.say("what notes did I take today").count("poster") == 1 and three.say("how many notes do I have").startswith("You have 2 notes.")


def test_school_notes_go_first_when_they_cover_it(three):
    three.notes.school = lambda what: True
    assert three.say("what do my notes say about Petra") is None
    three.notes.school = lambda what: False
    assert "costs 40" in three.say("what do my notes say about Petra")


def test_many_are_read_a_few_at_a_time(desk):
    for i in range(7):
        desk.say(f"note this down: thing {i}")
    assert desk.say("what are my notes").endswith("Say what else to hear them.")
    assert "Thing 1. " in desk.say("What else?") and desk.say("what else?") is None


def test_opening_the_file(three):
    assert three.say("open my notes") == "Opening your notes." and three.opened == [str(three.notes.path)]


# ---------- changing and deleting ----------
def test_changing(three):
    assert three.say("Change my last note to ask Ms Dina on Monday") == "Changed, sir. It now says: Ask Ms Dina on Monday."
    assert three.say("change Monday to Tuesday in my last note") and three.all[0] == "Ask Ms Dina on Tuesday"
    assert three.say("In that note, change Tuesday to Thursday") and three.all[0] == "Ask Ms Dina on Thursday"
    assert three.say("change the note about the trip to Petra to Petra is off") and three.all[2] == "Petra is off"
    assert three.say("Add two colours to the note about the poster board.") and three.all[1] == "Bring the poster board on Sunday. Two colours"
    assert three.say("add to that note: and tape") and three.all[1] == "Bring the poster board on Sunday. Two colours. And tape"
    assert three.say("change it") == "What should it say instead, sir?"
    assert three.say("Buy tape") and three.all[1] == "Buy tape" and len(three.all) == 3
    assert "doesn't say glue" in three.say("change glue to paint in that note") and three.all[1] == "Buy tape"


def test_deleting(three):
    assert three.say("Delete the note about Petra") == "Deleted, sir: The trip to Petra costs 40 dinars. Say undo that if you want it back."
    assert "Which one" in three.say("delete the note about the poster") and len(three.all) == 2
    assert three.say("the second one") and three.all == ["Ask Ms Dina about the poster"]
    assert three.say("delete the note about padel") == "I can't find a note about padel, sir."
    assert three.say("delete my last note") and three.all == []


def test_saying_it_twice_does_not_delete_two(three):
    three.say("delete my last note")
    assert three.say("delete that note") == "That note isn't there any more, sir." and len(three.all) == 2


def test_picking_by_its_words_or_none(three):
    three.say("delete the note about the poster")
    assert three.say("the one about the board") and len(three.all) == 2
    three.say("note this down: poster glue")
    three.say("delete the note about the poster")
    assert three.say("never mind") == "Very good, sir. I've left them as they are." and len(three.all) == 3
    three.say("delete the note about the poster")
    assert three.say("what's the time") is None and three.say("the first one") is None and len(three.all) == 3


def test_deleting_all_asks_first(three):
    assert three.say("delete all my notes") == "You have 3 notes, sir. Shall I delete all of them?"
    assert three.say("no") and len(three.all) == 3
    three.say("clear my notes")
    assert three.say("what's the time") is None and three.say("yes") is None and len(three.all) == 3
    three.say("clear my notes")
    assert three.say("yes please") and three.all == []


# ---------- the file ----------
def test_the_file_can_be_changed_by_hand(three):
    path = three.notes.path
    raw = path.read_text(encoding="utf-8")
    assert raw.startswith(INTRO)
    path.write_bytes(("\ufeffMy own heading\n\n" + raw[len(INTRO):].strip().replace("40 dinars", "50 dinars\nand lunch") + "\n\n[2026-12-01 09:00]\nالعربية too\n").replace("\n", "\r\n").encode())
    assert three.all[3] == "العربية too" and "50 dinars\nand lunch" in three.all[2]
    three.say("note this down: one more")
    raw = path.read_text(encoding="utf-8")
    assert raw.startswith("My own heading") and "50 dinars\nand lunch" in raw and "العربية too" in raw and len(three.all) == 5


def test_two_at_the_same_time_stay_apart():
    _, notes = read_file("[2026-12-01 09:00]\na\n\n[2026-12-01 09:00]\nb\n")
    assert [n.at for n in notes] == ["2026-12-01 09:00", "2026-12-01 09:00#2"] and notes[1].when


def test_a_file_he_cannot_read_is_never_written_over(three):
    three.notes.path.write_bytes(b"\x81\x8d\xff precious")
    assert "left it alone" in three.say("note this down: something")
    assert three.notes.path.read_bytes() == b"\x81\x8d\xff precious"


def test_a_note_that_could_not_be_saved_is_not_called_noted(desk, monkeypatch):
    def full(*a):
        raise PermissionError(13, "Permission denied")
    monkeypatch.setattr("jarvis.my_notes.os.replace", full)
    assert "nothing was changed" in desk.say("note this down: buy milk") and not desk.all


def test_never_in_a_vault(tmp_path):
    vaults = tmp_path / "Vaults"
    (vaults / "Physics" / ".obsidian").mkdir(parents=True)
    assert shared(vaults / "Physics" / "mine") and shared(vaults / "new", [vaults]) and not shared(tmp_path / "Documents", [vaults])
    cfg = load_config()
    cfg.raw["vaults"] = {"folders": [str(vaults)]}
    cfg.raw["my_notes"] = {"folder": str(vaults / "Mine")}
    assert "Vaults" not in str(make_my_notes(cfg).path)
    cfg.raw["my_notes"] = {"folder": str(tmp_path / "Mine")}
    assert make_my_notes(cfg).path == tmp_path / "Mine" / "My notes.txt"
    cfg.raw["my_notes"] = {"enabled": False}
    assert make_my_notes(cfg) is None


# ---------- with all the rest of him ----------
@pytest.fixture
def jarvis(tmp_path, monkeypatch):
    return everything(tmp_path, monkeypatch)[0]


def say(brain, text):
    reply = brain.instant(text)
    return reply and (reply.details.get("local"), reply.text)


def texts(brain):
    return [n.text for n in brain.my_notes.notes()]


def test_undo(jarvis):
    say(jarvis, "note this down: buy milk")
    say(jarvis, "change my last note to buy bread")
    assert say(jarvis, "undo that")[0] == "deeds" and texts(jarvis) == ["Buy milk"]
    say(jarvis, "delete that note")
    assert not texts(jarvis) and "back" in say(jarvis, "undo that")[1] and texts(jarvis) == ["Buy milk"]
    say(jarvis, "note this down: buy eggs")
    say(jarvis, "delete all my notes")
    assert say(jarvis, "yes")[0] == "my_note" and not texts(jarvis)
    assert "2 notes are back" in say(jarvis, "undo that")[1] and sorted(texts(jarvis)) == ["Buy eggs", "Buy milk"]
    assert "milk" not in str([d.did for d in jarvis.deeds.items])


def test_the_words_of_a_note_are_not_a_request(jarvis):
    for words in ("Remind me to call mum at six", "undo that", "pause", "open Spotify", "What's my next lesson"):
        say(jarvis, "take a note")
        assert jarvis.noting() and say(jarvis, words)[0] == "my_note"
    assert len(texts(jarvis)) == 5 and not jarvis.reminders.items and not jarvis.noting()


def test_stop_ends_the_waiting(jarvis):
    say(jarvis, "take a note")
    assert jarvis.command("stop") == "stop" and "left your notes" in jarvis.cancel_pending() and not jarvis.noting()


def test_a_note_is_not_learned_as_a_fact(jarvis):
    before = list(jarvis.memory.waiting)
    owner(jarvis, "note down that I need a charger")
    assert jarvis.memory.waiting == before and "charger" not in jarvis.notes.text()


def test_the_planner_can_do_it_too(jarvis):
    run = lambda **kw: jarvis.actions._do(Action("my_note", **kw))[1]
    assert "Buy milk" in run(target="save", text="buy milk") and "Buy milk" in run(target="read") and "milk" in run(target="read", to="milk")
    assert "Two litres" in run(target="add", text="two litres") and run(target="change", to="last", text="bread") and texts(jarvis) == ["Bread"]
    assert "Shall I" in run(target="delete", to="all") and texts(jarvis) == ["Bread"]
    assert say(jarvis, "yes")[0] == "my_note" and not texts(jarvis)


@pytest.mark.parametrize("said, whose", [
    ("read my notes", "my_note"), ("open my notes", "my_note"), ("read me my notes on gas exchange", "-> vault"), ("what do my notes say about gas exchange?", "-> vault"),
    ("note down that my physics IA is due Friday", "my_note"), ("make a note to look into padel rackets", "my_note"), ("remember that I need a charger", "note_added"),
    ("remember that", "->"), ("forget that I play padel", "memory"), ("start typing", "dictation"), ("remind me to read my notes at 8 tonight", "reminder"),
    ("message Abbas on WhatsApp take a note", "-> pc (a message"), ("undo that", "deeds"), ("add this song to my gym playlist", "quick_command spotify")])
def test_who_takes_it(jarvis, said, whose):
    jarvis.my_notes.act("save", text="buy milk")
    jarvis.dictation.can_hear = True
    assert owner(jarvis, said).startswith(whose) or whose in owner(jarvis, said)


def test_the_planner_is_told_only_when_it_is_on(jarvis):
    from jarvis.actions.runner import planner_prompt

    assert "- my_note:" in planner_prompt("x", user="sir", name="Jarvis", my_notes=True) and "- my_note:" not in planner_prompt("x", user="sir", name="Jarvis")


def test_hand_made_brains_never_touch_the_real_file():
    from jarvis.brain import Brain

    assert Brain(load_config(), ask=lambda *a, **k: "", actions=None).my_notes is None
