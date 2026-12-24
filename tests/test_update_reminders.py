"""Being told by himself, every few days, that there is a newer version of him (update_reminders.py)."""
import time
import types
from datetime import datetime, timedelta

import pytest
from test_release import World as Installed
from test_updates import World as FromGit
from together import everything

from jarvis import headsup
from jarvis import main as jmain
from jarvis.release_updates import ReleaseUpdates
from jarvis.update_reminders import UpdateReminders
from jarvis.updates import Newer, Trouble, Updates

NOON = datetime(2026, 12, 27, 12, 0)


class Stand:
    """Updates, with a version that is there or not."""
    told_at = datetime.min

    def __init__(self, found=Newer("1.0.1", "version 1.0.1", [("Reminds you", "")])):
        self.found, self.looks = found, 0

    def newer(self):
        self.looks += 1
        if isinstance(self.found, Exception):
            raise self.found
        return self.found

    def in_words(self, found):
        return "I can now remind you."

    def changes_card(self, found):
        return {"title": "What's new in me", "text": "- Reminds you"}


class Clocked:
    def __init__(self, updates=None, path=None, raw=None):
        self.at, self.said, self.free, self.path = NOON, [], True, path
        self.updates, self.raw = updates or Stand(), {} if raw is None else raw
        self.start()

    def start(self):
        r = self.r = UpdateReminders(self.updates, self.raw, path=self.path, now=lambda: self.at)
        r.free, r.say = lambda: self.free, lambda text, card, version: self.said.append(text)
        r.switch = lambda on: self.raw.setdefault("updates", {}).update(remind=on)

    def go(self, every=timedelta(minutes=30), **span):
        """Let time pass; how many reminders came."""
        before, end = len(self.said), self.at + timedelta(**span)
        while self.at < end:
            self.at += every
            try:
                self.r.step()
            except Trouble:
                pass
        return len(self.said) - before

    def hear_one(self):
        """The next reminder, just now."""
        while not self.go(every=timedelta(minutes=2), minutes=2):
            assert self.at < NOON + timedelta(days=9)


def test_it_comes_back_every_few_days_and_is_looked_up_once_a_day():
    c = Clocked()
    c.r.step()
    assert not c.said and not c.updates.looks  # not the first thing he says
    assert c.go(hours=1) == 1
    assert c.said == ["There's a new version of me, sir: version 1.0.1. I can now remind you. Shall I update? I'd be gone for a minute or so."]
    assert c.go(days=2, hours=22) == 0 and c.go(hours=3) == 1
    assert c.go(days=12) == 4 and c.updates.looks <= 16


def test_a_newer_one_still_does_not_bring_it_sooner():
    c = Clocked()
    c.go(hours=1)
    c.updates.found = Newer("1.0.2", "version 1.0.2", [])
    assert c.go(days=2) == 0 and c.go(days=2) == 1 and "1.0.2" in c.said[-1]


def test_not_when_up_to_date_and_not_once_updated():
    c = Clocked(Stand(None))
    assert c.go(days=5) == 0 and c.updates.looks <= 6


def test_no_internet_is_tried_again_in_an_hour_and_says_nothing():
    c = Clocked(Stand(Trouble("GitHub isn't answering")))
    assert c.go(hours=5) == 0 and 4 <= c.updates.looks <= 6
    c.updates.found = Stand().found
    assert c.go(hours=2) == 1


def test_it_waits_for_a_good_moment_and_the_morning():
    c = Clocked()
    c.free = False
    assert c.go(hours=11) == 0  # until 23:00
    c.free = True
    assert c.go(hours=7) == 0   # the quiet hours
    assert c.go(hours=2) == 1
    c = Clocked(raw={"headsup": {"quiet_from": "11:00", "quiet_until": "13:30"}})
    assert c.go(hours=1) == 0 and c.go(hours=1) == 1


def test_a_restart_does_not_bring_it_again(tmp_path):
    c = Clocked(path=tmp_path / "updates" / "reminded.json")
    c.go(hours=1)
    c.start()
    assert c.go(days=2) == 0 and c.go(days=1) == 1
    c.path.write_text("{")
    c.start()
    assert c.go(hours=1) == 1


def test_having_asked_himself_counts():
    c = Clocked()
    c.updates.told_at = c.at
    assert c.go(days=2, hours=23) == 0 and c.go(hours=2) == 1


def test_how_often_can_be_set():
    c = Clocked(raw={"updates": {"remind_days": 7}})
    c.go(hours=1)
    assert c.go(days=6) == 0 and c.go(days=2) == 1
    c.raw["updates"]["remind_days"] = "often"
    assert c.r.every == timedelta(days=3)


@pytest.mark.parametrize("said", ["Stop reminding me about updates", "Don't remind me about new versions of you anymore", "No more update reminders", "stop nagging me about updating"])
def test_it_can_be_ended_and_begun_by_voice(said):
    c = Clocked()
    assert "won't bring up updates" in c.r.handle(said) and c.go(days=9) == 0 and not c.updates.looks
    assert c.r.handle("Remind me about updates again") and c.go(hours=1) == 1


def test_about_that_only_just_after():
    c = Clocked()
    assert c.r.handle("stop reminding me about that") is None and c.r.handle("remind me later") is None
    c.hear_one()
    assert c.r.handle("don't remind me about that again") and not c.r.on


@pytest.mark.parametrize("said,after", [("Remind me tomorrow", 1), ("not now, remind me later", 3), ("ask me again next week", 7)])
def test_later(said, after):
    c = Clocked()
    c.hear_one()
    assert "mention it again" in c.r.handle(said)
    assert c.go(days=after - 1, hours=10) == 0 and c.go(hours=22) == 1


@pytest.mark.parametrize("said", ["remind me about updates tomorrow at 5", "remind me to update the spreadsheet", "remind me about the meeting", "any updates from Omar?", "update yourself", "is there an update?"])
def test_other_things_are_left_alone(said):
    c = Clocked()
    c.hear_one()
    assert c.r.handle(said) is None


# ---------- what is newer ----------
def test_an_installed_copy_looks_at_finished_releases(tmp_path):
    w = Installed(tmp_path)
    assert w.updates().newer() is None  # the newest is the one it has
    w.version("1.0.1", notes="## New\n- Reminds you of updates\n")
    u = w.updates()
    found = u.newer()
    assert (found.id, found.name, found.changes) == ("1.0.1", "version 1.0.1", [("Reminds you of updates", "")])
    assert u.job is None and u.card is None and not (w.pc / "workspace/updates/versions").exists()  # it only looked
    (w.pc / "workspace/updates").mkdir(exist_ok=True)
    (w.pc / "workspace/updates/state.json").write_text('{"bad": "1.0.1"}')
    assert u.newer() is None  # it wouldn't start here
    (w.pc / "workspace/updates/state.json").unlink()
    with pytest.raises(Trouble):  # opened in a way he can't restart from
        ReleaseUpdates(w.pc, kept=lambda: False, get=w.get).newer() or pytest.fail("said nothing")


@pytest.fixture
def git_copy(tmp_path):
    return FromGit(tmp_path)


def test_a_copy_from_git_looks_at_what_passed_its_check(git_copy):
    w = git_copy
    assert w.updates().newer() is None
    good = w.release("Keep trips")
    w.checked("passed", good)
    w.checked("failed", w.release("Broken"))
    found = w.updates().newer()
    assert (found.id, found.name) == (good, "1 change") and w.head == w.first
    w.checked("passed", w.first)
    assert w.updates().newer() is None  # nothing good to go to


def test_asking_him_is_noted(git_copy):
    u = git_copy.updates()
    u.answer("new")
    assert u.told_at == datetime.min
    u.answer("check")
    assert datetime.now() - u.told_at < timedelta(minutes=1)


# ---------- in Jarvis himself ----------
@pytest.fixture
def jarvis(tmp_path, monkeypatch):
    brain, _ = everything(tmp_path, monkeypatch)
    said = []
    bus = types.SimpleNamespace(state="idle", muted={"voice": False}, publish=lambda *a, **k: None)
    idle = [0.0]
    monkeypatch.setattr(headsup, "idle_seconds", lambda: idle[0])
    monkeypatch.setattr(jmain, "_to_phone", lambda brain: False)
    monkeypatch.setattr(jmain, "_last_request", [time.time() - 200])
    monkeypatch.setattr(jmain, "_last_phone", [0.0])
    jmain._offered.clear()
    c = Clocked(raw=brain.cfg.raw)
    brain.update_reminders, c.r.switch = c.r, lambda on: brain.settings.change("updates.remind", on)  # as in Brain, whose own is off here
    c.said = said
    monkeypatch.setattr(c.r, "run", lambda *a: None)
    brain.history.append(("hello", "Good evening, sir."))
    speaker = types.SimpleNamespace(last_interrupted=False)

    def announce(text, **how):
        said.append(text)
        brain.history.append(("(x)", text))
        return True
    jmain._remind_of_updates(brain, speaker, bus, announce)
    yield types.SimpleNamespace(brain=brain, bus=bus, said=said, speaker=speaker, c=c, idle=idle)
    jmain._offered.clear()


def test_a_yes_to_the_reminder_updates(jarvis):
    j = jarvis
    j.c.hear_one()
    assert len(j.said) == 1 and jmain._offered.is_set()
    assert j.brain.answers_question("yes please") and not j.brain.answers_question("pass me the salt")
    assert "Updating now" in j.brain.instant("yes please").text
    assert j.brain.actions.updates.calls == [("update", True)] and j.brain.actions.updates.job


def test_a_no_changes_nothing_and_says_how_to_end_it(jarvis):
    j = jarvis
    j.c.hear_one()
    said = j.brain.instant("no thanks").text
    assert "in 3 days" in said and "stop reminding me about updates" in said and not j.brain.actions.updates.job
    assert "won't bring up updates" in j.brain.instant("stop reminding me about updates").text
    assert j.brain.cfg.raw["updates"]["remind"] is False and j.brain.settings.value(j.brain.settings.find("updates.remind")) is False
    assert "Done" in j.brain.instant("turn on update reminders").text or j.c.r.on
    assert j.c.r.on


@pytest.mark.parametrize("said", ["remind me later", "remind me tomorrow"])
def test_putting_it_off(jarvis, said):
    j = jarvis
    j.c.hear_one()
    assert j.brain.answers_question(said)
    assert "mention it again" in j.brain.instant(said).text and not j.brain.actions.awaiting()


def test_cut_off_he_asks_nothing(jarvis):
    j = jarvis
    j.speaker.last_interrupted = True
    j.c.hear_one()
    assert j.said and not j.brain.actions.awaiting() and not jmain._offered.is_set()


def test_he_waits_for_a_draft_his_voice_and_someone_there(jarvis, monkeypatch):
    j, free = jarvis, jarvis.c.r.free
    assert free()
    j.bus.muted["voice"] = True
    assert not free()
    j.bus.muted["voice"] = False
    j.idle[0] = 3600
    jmain._last_request[0] = time.time() - 3600
    assert not free()
    j.idle[0] = 0
    with monkeypatch.context() as m:
        m.setattr(j.brain.welcome_back, "holds", lambda: True)
        assert not free()
    with jmain._busy:
        assert not free()
    j.brain.actions._ask("Shall I send it?", lambda: "Sent.", sending=True)
    j.brain.actions.pending.parked = True
    assert not free()
