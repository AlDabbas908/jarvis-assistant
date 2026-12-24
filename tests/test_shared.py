"""One memory on two computers (shared.py): two of everything in two folders, a stand-in for Syncthing that copies the files
across when told to, and a clock that is moved by hand."""
import json
import shutil
import threading
from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest

from jarvis.brain import Brain
from jarvis.headsup import HeadsUp
from jarvis.memory import Fact, Memory
from jarvis.my_notes import MyNotes
from jarvis.notes import Notes
from jarvis.reminders import Reminder, Reminders
from jarvis.repeats import Repeats
from jarvis.shared import AGREED, GRACE, SETTLE, Shared
from jarvis.syncthing import NoSyncthing

START = datetime(2026, 12, 23, 15, 0).timestamp()


class Net:
    """The Syncthings of both computers, connected to each other and to a classmate's."""
    def __init__(self):
        self.folders = {"pc": {}, "mac": {}}  # computer -> {folder id: [other computers]}
        self.running = True

    def at(self, me):
        net = self

        class Syncthing:
            def _up(self):
                if not net.running:
                    raise NoSyncthing("Syncthing isn't running on this computer. Start it, then ask me again.")

            def me(self):
                self._up()
                return me

            def others(self):
                self._up()
                return [{"id": o, "name": n, "connected": True} for o, n in (("pc", "STUDYPC"), ("mac", "Sams-Macbook-Air"), ("friend", "Omar's laptop")) if o != me]

            def offered(self):
                self._up()
                return [{"folder": f, "id": o["id"], "name": o["name"]} for o in self.others() for f, whom in net.folders.get(o["id"], {}).items()
                        if me in whom and f not in net.folders[me]]

            def share(self, folder, path, other):
                self._up()
                net.folders[me][folder] = [other]

            def with_whom(self, folder):
                self._up()
                return net.folders[me].get(folder)

            def scan(self, folder):
                self._up()

            def drop(self, folder):
                self._up()
                net.folders[me].pop(folder, None)
        return Syncthing


class Computer:
    def __init__(self, world, name, root):
        self.world, self.name, self.root = world, name, root / name
        self.used = START
        self.on()

    def on(self):
        """Jarvis starts here."""
        root, now, clock = self.root, self.world.now, self.world.clock
        root.mkdir(exist_ok=True)
        self.said, self.did = [], []
        self.notes = Notes(root / "notes.md")
        self.memory = Memory(root / "memory.json", notes=self.notes, clock=clock)
        self.mine = MyNotes(root / "docs" / "My notes.txt", now=now)
        self.reminders = Reminders(root / "reminders.json", now=now)
        self.repeats = Repeats(root / "repeats.json", now=now)
        self.repeats.say = lambda text, alarm: self.said.append(text)
        self.repeats.do = lambda what, lead: self.did.append(what)
        self.reminders.others = self.repeats.coming
        self.headsup = HeadsUp(path=root / "headsup.json", now=now)
        self.shared = Shared(root / "shared.json", root / "folder", syncthing=self.world.net.at(self.name), clock=clock, mac=self.name == "mac")
        self.shared.used = lambda: self.used
        self.shared._running = lambda: True
        self.brain = SimpleNamespace(memory=self.memory, my_notes=self.mine, reminders=self.reminders, notes=self.notes, repeats=self.repeats)
        Brain.share(self.brain, self.shared, self.headsup)
        self.running = True
        self.shared.step()

    def off(self):
        self.shared.close()
        self.running = False

    def crash(self):
        self.running = False

    def look(self):
        self.shared.step()
        self.said += [self.reminders.announcement(r) for r in self.reminders.take_due()]
        self.repeats.step()
        self.shared.step()

    def ask(self, text):
        return self.shared.handle(text)


class World:
    def __init__(self, root):
        self.t, self.net, self.connected = START, Net(), True
        self.pc, self.mac = Computer(self, "pc", root), Computer(self, "mac", root)

    def clock(self):
        return self.t

    def now(self):
        return datetime.fromtimestamp(self.t)

    def sync(self):
        """What Syncthing does: a file only one computer writes, copied to the other."""
        shared = set(self.net.folders["pc"]) & set(self.net.folders["mac"])
        if not self.connected or not shared:
            return
        for a, b in ((self.pc, self.mac), (self.mac, self.pc)):
            for f in a.shared.folder.glob(f"{a.shared.me}*.json"):
                there = b.shared.folder / f.name
                if not there.exists() or there.read_bytes() != f.read_bytes():
                    shutil.copy2(f, there)

    def go(self, seconds, step=1.0):
        end = self.t + seconds
        while self.t < end:
            self.t = min(end, self.t + step)
            for c in (self.pc, self.mac):
                if c.running:
                    c.look()
            self.sync()

    @property
    def said(self):
        return [("pc", s) for s in self.pc.said] + [("mac", s) for s in self.mac.said]

    def link(self):
        assert "Which of these" in self.pc.ask("Share your memory with my Mac")
        assert "Sams-Macbook-Air" in self.pc.ask("number one")
        assert "This side is ready" in self.pc.ask("yes")
        assert "offering" in self.mac.ask("share your memory")
        assert "Done" in self.mac.ask("yes")
        self.go(5)


@pytest.fixture
def two(tmp_path):
    return World(tmp_path)


@pytest.fixture
def linked(two):
    two.link()
    return two


def facts(c):
    return sorted(f.text for f in c.memory.facts)


# ---------- the same on both ----------
def test_what_each_knew_goes_to_the_other(two):
    two.pc.memory.facts = [Fact("I play padel on Sundays", START)]
    two.mac.memory.facts = [Fact("I like short answers", START), Fact("I play padel on Sundays", START)]
    two.pc.notes.path.write_text("<!-- how to\n use this -->\n# Teachers\n\n- Mr Haddad - physics teacher\n", encoding="utf-8")
    two.mac.notes.path.write_text("# About me\n\nI hate mornings.\n\n# Teachers\n", encoding="utf-8")
    two.pc.mine._save("Bring the poster board")
    two.pc.reminders.handle("remind me to call mum at 9 pm")
    two.mac.repeats.handle("every Sunday at 6, check my Gmail")
    two.link()
    for c in (two.pc, two.mac):
        assert facts(c) == ["I like short answers", "I play padel on Sundays"]
        assert [n.text for n in c.mine.notes()] == ["Bring the poster board"]
        assert [r.what for r in c.reminders.items] == ["call mum"]
        assert [j.what for j in c.repeats.items] == ["check my Gmail"]
        assert c.notes.names() == ["Mr Haddad"] and c.notes.facts() == ["I hate mornings."]
    assert "use this" in two.pc.notes.path.read_text(encoding="utf-8") and "use this" not in two.mac.notes.path.read_text(encoding="utf-8")


def test_nothing_is_shared_until_both_have_said_yes(two):
    two.pc.memory.facts = [Fact("I play padel on Sundays", START)]
    two.go(5)
    assert not two.pc.shared.folder.exists() and two.pc.ask("Is your memory shared?").startswith("No")
    two.pc.ask("share your memory with my other computer")
    assert "keep it to this computer" not in two.pc.ask("one") and "Then I'll keep it" in two.pc.ask("no")
    assert two.net.folders["pc"] == {} and two.pc.ask("yes") is None


def test_changes_and_forgetting(linked):
    pc, mac = linked.pc, linked.mac
    pc.memory.facts = [Fact("I play padel on Sundays", linked.t)]
    pc.notes.remember("remember that Lina is my cousin")
    note = pc.mine._save("Milk")
    linked.go(5)
    assert facts(mac) == ["I play padel on Sundays"] and mac.notes.names() == ["Lina"]
    dropped = []
    pc.memory.on_drop = lambda concerns: dropped.append(concerns("padel is on Sundays"))
    mac.memory.waiting = []
    pc.memory.waiting = [{"id": 1, "text": "I play padel on Sundays usually", "day": "2026-12-23"}]
    assert "Forgotten" in mac.memory.handle("forget that I play padel on Sundays")
    mac.mine.put(note.at, "Oat milk")
    linked.go(5)
    assert facts(pc) == [] and dropped == [True] and pc.memory.waiting == []
    assert [n.text for n in pc.mine.notes()] == ["Oat milk"]
    assert "padel" not in "".join(f.read_text(encoding="utf-8") for c in (pc, mac) for f in c.shared.folder.iterdir())
    assert "Back it goes" in mac.memory.handle("put that back")
    linked.go(5)
    assert facts(pc) == ["I play padel on Sundays"]
    assert "stop" not in pc.memory.handle("stop learning about me").lower()[:4]
    linked.go(5)
    assert mac.memory.paused
    pc.memory.handle("start learning about me again")
    linked.go(5)
    assert not mac.memory.paused


def test_the_last_change_wins_after_a_time_apart(linked):
    note = linked.pc.mine._save("One")
    linked.go(5)
    linked.connected = False
    linked.pc.mine.put(note.at, "Two")
    linked.go(60)
    linked.mac.mine.put(note.at, "Three")
    linked.mac.reminders.handle("remind me to call mum at 9 pm")
    linked.go(60)
    linked.connected = True
    linked.go(5)
    for c in (linked.pc, linked.mac):
        assert [n.text for n in c.mine.notes()] == ["Three"] and len(c.reminders.items) == 1


def test_a_lost_file_is_not_the_user_forgetting_everything(linked):
    linked.pc.memory.facts = [Fact("I play padel on Sundays", linked.t)]
    linked.pc.mine._save("Milk")
    linked.go(5)
    linked.pc.mine.path.unlink()
    linked.go(5)
    assert [n.text for n in linked.pc.mine.notes()] == ["Milk"]
    linked.pc.off()
    (linked.pc.root / "memory.json").write_text("not json", encoding="utf-8")
    linked.pc.on()
    linked.go(5)
    assert facts(linked.pc) == facts(linked.mac) == ["I play padel on Sundays"]


def test_notes_that_go_missing_while_he_runs_are_put_back(linked):
    pc, mac = linked.pc, linked.mac
    pc.notes.remember("remember that Mr Haddad is my physics teacher")
    linked.go(10)
    assert "Haddad" in mac.notes.text()
    pc.notes.path.unlink()
    linked.go(10)
    assert "Haddad" in pc.notes.text() and "Haddad" in mac.notes.text()


def test_nothing_is_put_in_during_a_request(linked):
    linked.pc.shared.lock = threading.Lock()
    linked.mac.mine._save("Milk")
    with linked.pc.shared.lock:
        linked.pc.mine._save("Eggs")
        linked.go(5)
        assert [n.text for n in linked.pc.mine.notes()] == ["Eggs"] and len(linked.mac.mine.notes()) >= 1
    linked.go(5)
    assert len(linked.pc.mine.notes()) == len(linked.mac.mine.notes()) == 2 or linked.pc.mine.snapshot() == linked.mac.mine.snapshot()


def test_a_half_written_or_odd_file_does_no_harm(linked, capsys):
    linked.pc.mine._save("Milk")
    linked.go(5)
    theirs = linked.pc.shared.folder / f"{linked.mac.shared.me}.json"
    theirs.write_text('{"records": {"my_no', encoding="utf-8")
    (linked.pc.shared.folder / "notes.sync-conflict-20261223.json").write_text("{}", encoding="utf-8")
    linked.pc.shared.step()
    assert [n.text for n in linked.pc.mine.notes()] == ["Milk"]


# ---------- once ----------
@pytest.mark.parametrize("who", ["pc", "mac"])
@pytest.mark.parametrize("what", ["one", "repeating"])
def test_a_reminder_goes_off_once_on_the_computer_used_last(linked, who, what):
    said = "remind me every day at 4 pm to stretch" if what == "repeating" else "remind me to stretch at 4 pm"
    linked.pc.reminders.handle(said) if what == "one" else linked.pc.repeats.handle(said)
    linked.go(30 * 60, 5)
    getattr(linked, who).used = linked.t
    linked.go(40 * 60, 2)
    assert [w for w, _ in linked.said] == [who], linked.said
    assert "stretch" in linked.said[0][1] and "away" not in linked.said[0][1]


def test_changing_computer_just_before(linked):
    """Whatever the moment, never twice and never not at all."""
    linked.pc.repeats.handle("remind me every day at 4 pm to stretch")
    for before in (90, 61, 40, 21, 19, 5, 1):
        linked.pc.said, linked.mac.said = [], []
        day = linked.now().replace(hour=16, minute=0, second=0) + timedelta(days=linked.now().hour >= 16)
        linked.pc.used = linked.t
        linked.t = day.timestamp() - 600
        linked.go(600 - before)
        linked.mac.used = linked.t
        linked.go(before + GRACE + 30)
        assert len(linked.said) == 1, (before, linked.said)


def test_a_short_timer_goes_off_where_it_was_set_and_on_time(linked):
    linked.pc.used = linked.t
    linked.go(120)
    linked.mac.used = linked.t  # nobody knows yet that they've moved
    linked.mac.reminders.handle("set a timer for 10 seconds")
    linked.go(11)
    assert [w for w, _ in linked.said] == ["mac"]
    linked.go(60)
    assert len(linked.said) == 1


def test_one_that_is_off_or_crashed_or_cut_off(linked):
    linked.go(130)
    linked.mac.used = linked.t
    linked.pc.reminders.handle("remind me to stretch in 10 minutes")
    linked.go(120)
    linked.mac.off()
    linked.sync()
    linked.go(8 * 60 + 2)
    assert [w for w, _ in linked.said] == ["pc"], "closed: said at once by the other"
    linked.mac.on()
    linked.go(120)
    assert len(linked.said) == 1, "and not again when it is back"
    linked.mac.used = linked.t
    linked.pc.reminders.handle("remind me to drink in 6 minutes")
    linked.go(5 * 60 + 50)
    linked.mac.crash()
    linked.go(GRACE + 15)
    assert [w for w, _ in linked.said] == ["pc", "pc"], "half a minute late"
    linked.mac.on()
    linked.go(120)
    linked.pc.reminders.handle("remind me to sleep in 10 minutes")
    linked.go(60)
    linked.connected = False
    linked.go(12 * 60)
    assert len([s for s in linked.said if "sleep" in s[1]]) == 2, "with no connection, twice is better than never"


def test_missed_with_both_off_is_said_by_one(linked):
    linked.pc.reminders.handle("remind me to stretch at 4 pm")
    linked.go(5)
    linked.pc.off(), linked.mac.off()
    linked.sync()
    linked.t += 3 * 3600
    linked.mac.on()
    linked.go(20)
    linked.pc.on()
    linked.go(SETTLE + GRACE + 60)
    assert len(linked.said) == 1 and "While I was away" in linked.said[0][1]


def test_nothing_is_written_over_and_over_while_the_other_is_off_for_weeks(linked):
    linked.pc.repeats.handle("remind me every day at 3:10 PM to stretch")
    linked.go(11 * 60)
    linked.mac.off()
    linked.sync()
    linked.t += 20 * 86400
    linked.go(5)
    saved, save = [], linked.pc.shared._save
    linked.pc.shared._save = lambda: (saved.append(1), save())
    linked.go(30)
    assert not saved


def test_waking_up_waits_for_the_others_news(linked):
    linked.pc.used = linked.t + 60
    linked.pc.reminders.handle("remind me to stretch at 4 pm")
    linked.go(5)
    linked.mac.running = linked.connected = False  # asleep, not closed
    linked.go(61 * 60, 5)
    assert [w for w, _ in linked.said] == ["pc"]
    assert linked.mac.reminders.take_due() == [], "said before looking"
    linked.mac.running = True
    linked.go(SETTLE - 5)  # its network takes a while
    linked.connected = True
    linked.go(120)
    assert len(linked.said) == 1


def test_cancelled_there_is_cancelled_here(linked):
    linked.pc.reminders.handle("remind me to stretch at 4 pm")
    linked.go(5)
    assert "cancelled" in linked.mac.reminders.handle("cancel my stretch reminder")
    linked.go(62 * 60, 5)
    assert linked.said == [] and linked.pc.reminders.items == []


def test_a_shutdown_stays_on_its_own_computer(linked):
    linked.pc.reminders.add(Reminder(datetime.fromtimestamp(linked.t + 600).isoformat(), "power", "Shut down the PC"))
    linked.go(10)
    assert linked.mac.reminders.items == []


def test_a_job_runs_where_it_was_set(linked):
    linked.pc.repeats.handle("every day at 4 pm, check my Gmail")
    linked.go(5)
    linked.mac.used = linked.t + 3600
    assert "on your Windows PC" in linked.mac.repeats.handle("what jobs do you have?")
    linked.go(62 * 60, 5)
    assert linked.pc.did == ["check my Gmail"] and linked.mac.did == []
    assert linked.mac.repeats.items[0].at.day == 24
    linked.mac.repeats.handle("move the Gmail job to 5 pm")
    linked.go(5)
    assert linked.pc.repeats.items[0].at.hour == 17
    linked.pc.off()
    linked.go(65 * 60, 5)
    assert linked.mac.did == []
    linked.mac.repeats.handle("stop the Gmail job")
    linked.go(5)
    linked.pc.on()
    linked.go(60)
    assert linked.pc.repeats.items == [] and linked.pc.did == []


@pytest.mark.parametrize("said, times", [("skip the stretch reminder", 0), ("skip the stretch reminder today", 0), ("pause the stretch reminder", 0)])
def test_skipped_or_paused_there(linked, said, times):
    linked.pc.repeats.handle("remind me every day at 4 pm to stretch")
    linked.go(5)
    assert linked.mac.repeats.handle(said)
    linked.go(65 * 60, 5)
    assert len(linked.said) == times
    linked.mac.repeats.handle("resume the stretch reminder")
    linked.go(24 * 3600, 20)
    assert len(linked.said) == 1


def test_the_same_job_set_on_both_before(two):
    for c in (two.pc, two.mac):
        c.repeats.handle("every day at 4 pm, check my Gmail")
        two.t += 60
    two.link()
    two.go(65 * 60, 5)
    assert len(two.pc.repeats.items) == len(two.mac.repeats.items) == 1 and len(two.pc.did + two.mac.did) == 1


def test_heads_ups_are_given_once(linked):
    event = {"subject": "Dentist", "start": linked.now() + timedelta(minutes=30)}
    told = []
    for c in (linked.pc, linked.mac):
        c.headsup.outlook = SimpleNamespace(events=lambda a, b, launch, c=c: [{**event, "id": c.name}])
    linked.mac.used = linked.t + 60
    for _ in range(100):
        linked.go(20, 5)
        told += [c.name for c in (linked.pc, linked.mac) if c.headsup.event_line()]
    assert told == ["mac"]


# ---------- who it is shared with ----------
def test_a_third_computer_in_the_folder_stops_it(linked):
    linked.pc.memory.facts = [Fact("I play padel on Sundays", linked.t)]
    linked.go(5)
    next(iter(linked.net.folders["pc"].values())).append("friend")
    linked.go(61)
    assert linked.pc.shared.trouble and not list(linked.pc.shared.folder.glob(f"{linked.pc.shared.me}*"))
    linked.pc.mine._save("Milk")
    linked.go(61)
    assert not list(linked.pc.shared.folder.glob(f"{linked.pc.shared.me}*"))
    assert "some other computer" in linked.pc.ask("is your memory shared?")


def test_asked_on_both_before_they_met(two):
    offered = two.net.at
    for c, n in ((two.pc, "one"), (two.mac, "one")):
        real, c.shared.syncthing = c.shared.syncthing, type("Early", (c.shared.syncthing,), {"offered": lambda self: []})
        c.ask("share your memory"), c.ask(n), c.ask("yes")
        c.shared.syncthing = real
    assert set(two.net.folders["pc"]).isdisjoint(two.net.folders["mac"])
    two.pc.mine._save("Milk")
    two.go(130)
    assert set(two.net.folders["pc"]) == set(two.net.folders["mac"]) and [n.text for n in two.mac.mine.notes()] == ["Milk"]


def test_stopping(linked):
    linked.pc.mine._save("Milk")
    linked.pc.repeats.handle("every day at 4 pm, check my Gmail")
    linked.mac.repeats.handle("every day at 4 pm, open Spotify")
    linked.go(5)
    assert linked.pc.ask("stop sharing your memory").startswith("Stopped")
    assert [n.text for n in linked.pc.mine.notes()] == ["Milk"] and not list(linked.pc.shared.folder.glob("*.json"))
    assert [j.what for j in linked.pc.repeats.items] == ["check my Gmail"]
    linked.mac.ask("stop sharing your memory")
    linked.pc.mine._save("Eggs")
    linked.go(65 * 60, 5)
    assert [n.text for n in linked.mac.mine.notes()] == ["Milk"]
    assert linked.pc.did == ["check my Gmail"] and linked.mac.did == ["open Spotify"]


def test_with_no_syncthing(two):
    two.net.running = False
    assert "isn't running" in two.pc.ask("share your memory with my Mac")
    two.net.running = True
    two.link()
    two.net.running = False
    two.pc.mine._save("Milk")
    two.go(120)
    assert not two.pc.shared.trouble and "isn't running" in two.pc.ask("is your memory shared?")


@pytest.mark.parametrize("text", ["share my screen with Omar", "share this note with my friend", "connect to my computer", "sync my watch", "stop sharing my screen",
                                  "message Omar to share your memory", "what do you know about me?", "yes", "connect my phone", "link my PC to the TV", "Alright, I told Omar to share your memory with my Mac",
                                  "don't share your memory with my Mac", "I don't want you to share your memory with my Mac", "connect my headphones to my PC", "share my notes", "link my PC",
                                  "remind me to share your memory with my Mac", "open Spotify and share your memory"])
def test_other_requests_are_left_alone(two, text):
    assert two.pc.ask(text) is None


@pytest.mark.parametrize("text", ["Share your memory with my Mac", "sync your memory with my PC", "Can you sync my reminders between my computers?", "share what you know about me with my other computer",
                                  "link yourself to my Mac", "sync with my laptop", "Share your memory across my computers, please",
                                  "Alright, I'll share your memory with my other computer", "Okay so I want you to share your memory with my MacBook", "All right, share your memories with my other one, thanks",
                                  "Yeah, let's link my computers", "link my PC and my MacBook", "connect my PC to my Mac", "Jarvis, share your memory between my PC and my MacBook", "go ahead and share memory with my MacBook Air"])
def test_ways_of_asking(two, text):
    assert "Which of these" in two.pc.ask(text)


@pytest.mark.parametrize("text, which", [("Number one", 0), ("the second one", 1), ("I think it's number two", 1), ("two, please", 1), ("the first one", 0), ("it's one", 0)])
def test_ways_of_choosing(two, text, which):
    two.pc.ask("share your memory with my Mac")
    assert ("Sams-Macbook-Air", "Omar's laptop")[which] in two.pc.ask(text)


def test_only_computers_that_are_on_are_offered(two):
    real = two.pc.shared.syncthing
    two.pc.shared.syncthing = type("Off", (real,), {"others": lambda self: [{**d, "connected": d["id"] == "mac"} for d in real.others(self)]})
    assert "would go to Sams-Macbook-Air" in two.pc.ask("share your memory with my Mac")


def test_a_yes_after_being_told_they_arent_linked(two):
    two.pc.shared.offer()
    assert "Which of these" in two.pc.ask("yes")
    two.pc.shared.offer()
    assert "Very good" in two.pc.ask("no") and not two.net.folders["pc"]
    two.pc.shared.offer()
    assert two.pc.ask("what's the time?") is None and two.pc.ask("yes") is None


def test_the_files_hold_nothing_but_records(linked):
    linked.pc.mine._save("Milk")
    linked.go(5)
    d = json.loads((linked.pc.shared.folder / f"{linked.pc.shared.me}.json").read_text(encoding="utf-8"))
    assert set(d) == {"records"} and set(d["records"]) <= {"facts", "notes", "my_notes", "reminders", "jobs", "said", "rang"}
    assert AGREED < GRACE
