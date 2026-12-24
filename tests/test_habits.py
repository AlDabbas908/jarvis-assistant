"""Noticing habits and offering to do them (habits.py): no model, no sound, and a clock that is moved by hand."""
import json
import types
from datetime import datetime, timedelta

import pytest

import jarvis.main as jmain
import together
from jarvis.habits import Habits, pattern
from jarvis.repeats import Repeats

APPS = {"obsidian": "Obsidian", "spotify": "Spotify", "word": "Word", "chrome": "Google Chrome", "whatsapp": "WhatsApp", "steam": "Steam"}
SITES = {"toddle": "https://web.toddleapp.com", "youtube": "https://www.youtube.com"}
SUNDAY = datetime(2026, 11, 29)  # the first day of a school week in Amman


def resolve(name):
    n = name.lower()
    return ("app", APPS[n], "id") if n in APPS else ("website", name, SITES[n]) if n in SITES else None


def app(name):
    return types.SimpleNamespace(kind="app", app=name, site="", key=f"C:\\Program Files\\{name}\\{name}.exe")


def page(site):
    return types.SimpleNamespace(kind="page", app="Chrome", site=site, key=f"https://{site}/secret?token=1")


class World:
    def __init__(self, path=None, **kw):
        self.at, self.path, self.kw = SUNDAY, path, kw
        self.repeats = Repeats(now=lambda: self.at)
        self.done, self.jobs_said = [], []
        self.repeats.do = lambda what, lead: self.done.append(what) or {"reply": "Done.", "steps": []}
        self.repeats.say = lambda text, alarm: self.jobs_said.append(text)
        self.start()

    def start(self):
        self.said, self.busy, self.there = [], False, True
        h = self.h = Habits(self.repeats, self.path, now=lambda: self.at, resolve=resolve, **self.kw)
        h.say, h.free, h.here = lambda text: self.said.append(text) or True, lambda: not self.busy, lambda: self.there
        self.repeats.fits, self.repeats.away = h.fits, lambda: not self.there

    def go(self, day: int, hour: int, minute: int = 0):
        """To a time on the day that is so many days after the first Sunday."""
        self.at = SUNDAY + timedelta(days=day, hours=hour, minutes=minute)

    def wait(self, seconds: int):
        for _ in range(0, seconds, 20):
            self.at += timedelta(seconds=20)
            self.h.step()
            if self.h.waiting():
                break

    def use(self, *things, seconds=60):
        for t in things:
            self.h.came_to_front(t)
            self.wait(seconds)
        self.h.came_to_front(app("Chrome"))

    def evenings(self, days, *things, hour=19, minute=5):
        for d in days:
            self.go(d, hour, minute + d % 3 * 5)
            self.use(*things)
            self.wait(240)

    def ask(self, text, **entry):
        self.h.after({"text": text, "reply": "Done.", "source": "voice", **entry})
        self.wait(240)


SCHOOL_DAYS = [0, 1, 2, 3, 4, 7, 8, 9, 10, 11]


# ---------- what is a habit ----------
def times(days, hour=19, minute=0):
    return [SUNDAY + timedelta(days=d, hours=hour, minutes=minute) for d in days]


@pytest.mark.parametrize("days, on, weekdays", [
    ([0, 1, 2, 3, 4, 7, 8], [], [0, 1, 2, 3, 6]),
    (range(14), [], list(range(7))),
    ([0, 7, 14], [], [6]),
    ([5, 6, 12, 13], [], [4, 5]),
    ([0, 3, 7, 10, 14, 17], [], [2, 6]),
    ([0, 1, 2, 3], [], None),                               # one busy week
    ([0, 7], [], None),
    ([0, 1, 7, 8], [2, 3, 4, 9, 10, 11], None),             # at the computer on the other evenings, and did something else
])
def test_the_days(days, on, weekdays):
    days = list(days)
    hours = {(SUNDAY + timedelta(days=d)).date().isoformat(): [19] for d in on}
    p = pattern(times(days), hours, SUNDAY + timedelta(days=max([*days, *on]), hours=20))
    assert (p and p.days) == weekdays and (p is None or p.minute == 15 * 60)


def test_not_a_habit():
    now = SUNDAY + timedelta(days=11, hours=22)
    assert pattern([t for d in range(12) for t in times([d], 8 + d % 12)], {}, now) is None  # any old time
    assert pattern([t for h in (9, 12, 15, 19) for t in times(range(12), h)], {}, now) is None  # all day long
    assert pattern(times(SCHOOL_DAYS), {}, now + timedelta(days=30)) is None  # long ago
    given_up = {(SUNDAY + timedelta(days=d)).date().isoformat(): [19] for d in (8, 9, 10, 11)}
    assert pattern(times([0, 1, 2, 3, 4, 7]), given_up, now) is None


def test_a_day_away_from_the_computer_says_nothing():
    days = [0, 1, 3, 4, 7, 8, 10]  # not there on 2 and 9
    assert pattern(times(days), {}, SUNDAY + timedelta(days=10, hours=20)).days == [0, 1, 2, 3, 6]


def test_after_midnight_is_still_the_evening_before():
    p = pattern(times(SCHOOL_DAYS, 24, 40), {}, SUNDAY + timedelta(days=12, hours=2))
    assert p.days == [0, 1, 2, 3, 6] and p.rule().at == ["00:30"] and p.rule().days == [0, 1, 2, 3, 4]


# ---------- noticing and offering ----------
def offered(world=None):
    w = world or World()
    w.evenings([0, 1, 2, 3, 4, 7], app("Obsidian"), app("Spotify"))
    return w


def test_he_offers_just_after_it_was_done():
    w = offered()
    assert w.said == ["I've noticed that you usually open Obsidian and Spotify around 7 PM, sir. "
                      "Shall I do it for you from now on, every day from Sunday to Thursday at 7 PM?"]
    assert w.h.answers("yes please") and w.h.answers("no thanks") and not w.h.answers("what's the weather")
    assert w.h.answers("sure, thanks") and not w.h.answers("thanks")
    assert not w.repeats.items


def test_yes_makes_a_job():
    w = offered()
    said = w.h.handle("Yes please, Jarvis.")
    assert said.startswith("Every day from Sunday to Thursday at 7 PM, starting tomorrow, I'll open Obsidian and Spotify.") and "leave" in said
    job, = w.repeats.items
    assert job.what == "open Obsidian and Spotify" and job.rule.at == ["19:00"]
    w.evenings([9, 10, 11, 14, 15, 16, 17], app("Obsidian"), app("Spotify"))
    assert len(w.said) == 1


@pytest.mark.parametrize("answer, what, at", [
    ("yes, but at 8", "open Obsidian and Spotify", "20:00"), ("make it 6:30", "open Obsidian and Spotify", "18:30"),
    ("only Spotify", "open Spotify", "19:00"), ("yes but just Obsidian please", "open Obsidian", "19:00")])
def test_yes_with_a_change(answer, what, at):
    w = offered()
    assert w.h.answers(answer) and w.h.handle(answer)
    assert (w.repeats.items[0].what, w.repeats.items[0].rule.at) == (what, [at])


@pytest.mark.parametrize("no", ["No.", "no thanks", "nope", "don't bother", "I'll do it myself", "never mind"])
def test_a_no_is_for_good(tmp_path, no):
    w = offered(World(tmp_path / "h.json"))
    assert w.h.refuses(no) and "won't ask about that again" in w.h.handle(no)
    w.start()
    w.evenings(range(9, 60), app("Obsidian"), app("Spotify"))
    assert not w.said and not w.repeats.items
    w.h.handle("forget my habits")
    assert "spotify" not in (tmp_path / "h.json").read_text().lower()
    w.evenings(range(60, 80), app("Obsidian"), app("Spotify"))
    assert not w.said


@pytest.mark.parametrize("answer", ["not now", "maybe later", None, "what's the weather"])
def test_putting_it_off_twice_is_enough(answer):
    w = offered()
    if answer:
        w.h.handle(answer)
    w.evenings(range(9, 21), app("Obsidian"), app("Spotify"))
    assert len(w.said) == 1
    w.evenings(range(21, 80), app("Obsidian"), app("Spotify"))
    assert len(w.said) == 2 and not w.repeats.items


def test_one_offer_in_three_days():
    w = World()
    for d in [0, 1, 2, 3, 4, 7, 8]:
        w.evenings([d], app("WhatsApp"), hour=16)
        w.evenings([d], app("Spotify"), hour=20)
    assert len(w.said) == 1 and "WhatsApp" in w.said[0]
    for d in [9, 10, 11]:
        w.evenings([d], app("WhatsApp"), hour=16)
        w.evenings([d], app("Spotify"), hour=20)
    assert len(w.said) == 2 and "Spotify" in w.said[1]


def test_he_waits_for_a_good_moment_and_not_for_ever():
    w = World()
    w.busy = True
    offered(w)
    assert not w.said
    w.busy = False
    w.wait(20)
    assert len(w.said) == 1
    w = World()
    w.busy = True
    offered(w)
    w.wait(1200)
    w.busy = False
    w.wait(60)
    assert not w.said


def test_late_at_night_he_waits_for_the_morning():
    w = World()
    w.evenings([0, 1, 2, 3, 4, 7, 8], app("Spotify"), hour=24)
    assert not w.said
    w.go(9, 7, 30)
    w.wait(40)
    assert len(w.said) == 1 and "around midnight" in w.said[0]


def test_passing_by_and_the_wrong_things_are_not_noted(tmp_path):
    w = World(tmp_path / "h.json")
    w.go(0, 19)
    w.h.came_to_front(app("Spotify"))
    w.at += timedelta(seconds=5)
    w.use(app("Steam"), app("Some Tool"), page("mybank.com"), page("google.com"), page("web.toddleapp.com"))
    assert list(w.h.things) == ["site:toddle"] and w.h.things["site:toddle"]["name"] == "Toddle"
    kept = (tmp_path / "h.json").read_text()
    assert not any(x in kept for x in ("mybank", "token", "Steam", "Some Tool", "Program Files"))


def test_an_afternoon_in_one_program_is_one_use():
    w = World()
    w.go(0, 16)
    w.h.came_to_front(app("Word"))
    w.wait(3 * 3600)
    w.use(app("Spotify"), app("Word"))
    assert len(w.h.things["app:word"]["at"]) == 1
    w.at += timedelta(hours=3)
    w.use(app("Word"))
    assert len(w.h.things["app:word"]["at"]) == 2


def test_what_jarvis_opened_is_not_the_users_habit():
    w = World()
    w.go(0, 19)
    w.h.after({"source": "voice", "text": "study mode", "local": "windows", "steps": [{"tool": "arrange_windows", "target": "study mode", "result": "done"}]})
    w.use(app("Obsidian"))
    assert not any(k.startswith("app:") for k in w.h.things)


# ---------- what he is asked for ----------
def test_something_he_is_asked_every_morning():
    w = World()
    for d in [0, 1, 2, 3, 4, 7]:
        w.go(d, 7, 35)
        w.ask(["What's the weather?", "Hey Jarvis, what's the weather", "what's the weather please"][d % 3], local="instant_answer")
    assert [x.lower() for x in w.said] == ["i've noticed that you usually ask me “what's the weather” around 7:30 am, sir. "
                                           "shall i tell you by myself from now on, every day from sunday to thursday at 7:30 am?"]
    w.h.handle("sure")
    assert w.repeats.items[0].what.lower() == "what's the weather"


def test_asked_by_voice_or_opened_by_hand_is_the_same_habit():
    w = World()
    for d in [0, 1, 2, 3, 4, 7]:
        w.go(d, 19)
        if d % 2:
            w.ask("open Spotify", local="quick_command", steps=[{"tool": "open", "target": "spotify", "result": "done"}])
        else:
            w.use(app("Spotify"))
            w.wait(240)
    assert len(w.said) == 1 and "open Spotify" in w.said[0]


def test_play_music_in_the_users_words():
    w = World()
    for d in [0, 1, 2, 3, 4, 7]:
        w.go(d, 21)
        w.ask("Play my gym playlist", steps=[{"tool": "play_music", "target": "gym playlist", "result": "done"}])
    assert "ask me to play your gym playlist around 9 PM" in w.said[0]


@pytest.mark.parametrize("entry", [
    {"text": "Email Sara that I'm late", "steps": [{"tool": "email_draft", "result": "done"}, {"tool": "email_send", "result": "ask"}]},
    {"text": "open that again", "steps": [{"tool": "open", "target": "that", "result": "done"}]},
    {"text": "Shut down the PC", "steps": [{"tool": "power", "result": "ask"}]},
    {"text": "what's 5 plus 5", "local": "instant_answer"},
    {"text": "open Spotify", "steps": [{"tool": "open", "target": "spotify", "error": "no"}]},
    {"text": "open Spotify", "error": "x", "steps": [{"tool": "open", "target": "spotify"}]},
    {"text": "open Spotify", "source": "schedule", "steps": [{"tool": "open", "target": "spotify", "result": "done"}]},
    {"text": "open Spotify", "source": "phone", "steps": [{"tool": "open", "target": "spotify", "result": "done"}]},
    {"text": "every day at 7 open Spotify", "local": "schedule"},
])
def test_requests_that_are_no_habit(entry):
    w = World()
    w.ask(**{"source": "voice", **entry})
    assert not w.h.things


def test_a_job_that_is_set_already_is_not_offered():
    w = World()
    w.repeats.handle("every day at 7 PM open Spotify")
    w.evenings(SCHOOL_DAYS, app("Spotify"))
    assert not w.said


# ---------- the job that came of it ----------
def with_job():
    w = offered()
    w.h.handle("yes")
    return w


def test_the_job_leaves_out_what_is_open_already():
    w = with_job()
    w.go(8, 18, 50)
    w.use(app("Obsidian"))
    w.go(8, 19)
    w.repeats.step()
    assert w.done == ["open Spotify"] and w.h.opens("open Spotify") == ["Spotify"]
    w.go(9, 18, 50)
    w.use(app("Obsidian"), app("Spotify"))
    w.go(9, 19)
    w.repeats.step()
    assert w.done == ["open Spotify"] and w.repeats.items[0].due.startswith("2026-12-09T19")


def test_the_job_waits_for_the_user_and_is_dropped_when_late():
    w = with_job()
    w.there = False
    w.go(8, 19)
    assert w.repeats.step() and not w.done
    w.there = True
    w.go(8, 19, 20)
    w.repeats.step()
    assert w.done == ["open Obsidian and Spotify"]
    w.go(9, 22)
    w.repeats.step()
    assert len(w.done) == 1 and not w.jobs_said and not w.repeats.waiting()


def test_a_job_the_user_changed_is_theirs():
    w = with_job()
    w.repeats.items[0].what = "open Word"
    w.there = False
    w.go(8, 19)
    w.repeats.step()
    assert w.done == ["open Word"] and w.h.opens("open Word") == []


# ---------- by voice, and what is kept ----------
def test_asking_about_them():
    w = World()
    assert "None yet" in w.h.handle("What habits have you noticed?")
    w = offered()
    w.h.handle("later")
    said = w.h.handle("have you noticed any habits")
    assert said == "One, sir: you open Obsidian and Spotify, every day from Sunday to Thursday at 7 PM."
    w = World()
    w.busy = True
    offered(w)
    assert w.h.handle("what are my habits?").endswith("Shall I open Obsidian and Spotify for you from now on?")
    assert w.h.handle("yes") and w.repeats.items


def test_off_and_on(tmp_path):
    w = World(tmp_path / "h.json")
    assert "stopped" in w.h.handle("Stop noticing my habits")
    w.start()
    offered(w)
    assert not w.said and not w.h.things
    assert "only ever offer" in w.h.handle("start noticing my habits again")
    w.evenings([14, 15, 16, 17, 18, 21, 22], app("Spotify"))
    assert len(w.said) == 1


@pytest.mark.parametrize("said", ["what are good study habits", "how do I stop bad habits", "forget it", "yes", "no", "stop watching for emails",
                                  "what have you noticed", "tell me about the habits of owls", "what do you know about me"])
def test_other_things_are_left_alone(said):
    assert World().h.handle(said) is None


def test_it_survives_a_restart_and_a_broken_file(tmp_path):
    file = tmp_path / "h.json"
    w = World(file)
    w.evenings([0, 1, 2, 3, 4], app("Spotify"))
    w.start()
    w.evenings([7], app("Spotify"))
    assert len(w.said) == 1
    file.write_text("{half a", encoding="utf-8")
    w.start()
    assert not w.h.things and not w.h.first and (tmp_path / "h.unreadable").exists()


def test_the_last_two_weeks_come_from_the_debug_log(tmp_path):
    lines = [{"ts": t.isoformat(), "event": "exchange", "source": "voice", "text": "open Spotify", "steps": [{"tool": "open", "target": "spotify", "result": "done"}]}
             for t in times([0, 1, 2, 3, 4, 7])] + [{"ts": "x", "event": "startup"}]
    (tmp_path / "jarvis-2026-12-06.jsonl").write_text("\n".join(map(json.dumps, lines)) + "\n{half", encoding="utf-8")
    w = World(logs=tmp_path)
    w.go(8, 12)
    w.h.from_logs()
    w.wait(120)
    assert not w.said
    w.evenings([8], app("Spotify"))
    assert len(w.said) == 1


# ---------- in the whole of him ----------
class Speaker:
    last_interrupted = False

    def __init__(self):
        self.said = []

    def say(self, text, *a, **k):
        self.said.append(text)


@pytest.fixture
def jarvis(tmp_path, monkeypatch):
    brain, _ = together.everything(tmp_path, monkeypatch)
    clock = lambda: brain.habits.at
    h = brain.habits
    h.at, h.now, h.resolve = SUNDAY, clock, resolve
    brain.repeats.now = clock
    w = types.SimpleNamespace(brain=brain, h=h, said=[])
    h.say, h.free, h.here = lambda text: w.said.append(text) or True, lambda: True, lambda: True
    for d in [0, 1, 2, 3, 4, 7]:
        h.at = SUNDAY + timedelta(days=d, hours=19)
        for name in ("Obsidian", "Spotify"):
            h.came_to_front(app(name))
            h.at += timedelta(seconds=60)
            h.step()
        h.came_to_front(app("Chrome"))
        h.at += timedelta(minutes=4)
        h.step()
    assert len(w.said) == 1
    return w


def test_yes_is_taken_for_the_offer_and_can_be_undone(jarvis):
    b = jarvis.brain
    assert jmain._still_asking(b) and b.answers_question("yes please")
    reply = b.instant("Yes please.")
    assert reply.details["local"] == "habits" and len(b.repeats.items) == 1
    assert not jmain._still_asking(b)
    assert b.instant("Undo that").details["local"] == "deeds" and not b.repeats.items


def test_no_thanks_does_not_end_the_conversation(jarvis):
    b = jarvis.brain
    assert b.command("no thanks") is None
    assert "won't ask" in b.instant("No thanks.").text
    assert b.command("no thanks") == "end"


def test_stop_only_puts_it_off(jarvis):
    assert jarvis.brain.command("stop") == "stop" and "leave it" in jarvis.brain.cancel_pending()
    assert not jarvis.h.waiting()


def test_another_request_goes_where_it_always_did(jarvis):
    assert jarvis.brain.instant("Set a timer for 8 minutes").details["local"] == "reminder"
    assert not jarvis.h.waiting()


def test_the_job_is_done_with_no_model(jarvis):
    b = jarvis.brain
    b.instant("yes")
    b.actions.pc.resolve = resolve
    opened = []
    b.actions.pc.open = lambda name: opened.append(name) or name
    entry = jmain.respond(b, Speaker(), "open Obsidian and Spotify", source="schedule")
    assert opened == ["Obsidian", "Spotify"] and not entry.get("error")


def test_he_says_it_through_main_and_listens(jarvis, monkeypatch):
    b, h = jarvis.brain, jarvis.h
    b.instant("later")
    monkeypatch.setattr(jmain.threading, "Thread", lambda **kw: types.SimpleNamespace(start=lambda: None))
    speaker, bus, before = Speaker(), jmain.NullBus(), jmain._last_request[0]
    b.whats_open = types.SimpleNamespace(listeners=[])
    jmain._spot_habits(b, speaker, bus, jmain.announcer(b, speaker, bus))
    try:
        jmain._last_request[0] = jmain._last_phone[0] = 0
        b.history.clear()
        assert h.free()
        bus.muted = {"voice": True}
        assert not h.free()
        bus.muted = {}
        b.focus.start("Physics")
        assert not h.free()
        b.focus.current = None
        jmain._offered.clear()
        assert h.say("Shall I do it for you from now on?") and speaker.said and jmain._offered.is_set()
    finally:
        jmain._last_request[0] = before
        jmain._offered.clear()


def test_nothing_known_in_front_ends_the_use_of_what_was():
    w = World()
    w.go(0, 19)
    w.h.came_to_front(app("Spotify"))
    w.wait(60)
    w.h.came_to_front(None)
    w.wait(4 * 3600)
    w.use(app("Spotify"))
    assert len(w.h.things["app:spotify"]["at"]) == 2


def test_forgetting_everything_forgets_habits_too(jarvis):
    b = jarvis.brain
    b.instant("no")
    b.instant("forget everything you know about me")
    b.instant("yes")
    assert not jarvis.h.things


def test_switched_off_in_the_config(tmp_path, monkeypatch):
    from jarvis.habits import make_habits

    cfg = types.SimpleNamespace(raw={"habits": {"enabled": False}})
    assert make_habits(cfg, Repeats(), resolve) is None
