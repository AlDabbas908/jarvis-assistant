"""One job, once, at a time the user names (one_job.py), with a clock moved by hand and nothing woken, said or built."""
import json
import threading
import time
from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest
import test_errands
import test_vault_maker

from jarvis import pc_wake
from jarvis.background import Background
from jarvis.one_job import OneJobs, at_time

EVENING = datetime(2026, 12, 24, 22, 30)  # a Thursday
ONE = datetime(2026, 12, 25, 1, 0)


class Awake:
    up = 0

    def on(self): Awake.up += 1
    def off(self): Awake.up -= 1


class Alarm:
    """Windows, as far as waking goes."""

    def __init__(self, allows=True, takes=True):
        self.allows, self.takes, self.at = allows, takes, None

    def timer(self, at):
        self.at = at
        return self.takes

    def allowed(self, plugged):
        return self.allows


class Research(Background):
    """Someone who does longer jobs, without doing any."""
    NAME, NOUN = "research", "the research"

    def __init__(self, path, now):
        super().__init__(path=path, user="sir", quiet_from="23:00", quiet_until="07:00", now=now)
        self.begun, self._offered, self.full = [], None, False

    def handle(self, text, **_):
        if self.full:
            offered, self._offered = self._offered, None
            if offered and text == "yes":
                self.full = False
                return self.handle(offered)
            if offered:
                return None
            self._offered = text
            return "Your plan is nearly used up. Shall I look into it anyway?"
        self.jobs.append({"topic": text, "state": "waiting", "asked": self.now().isoformat(), "tries": 0, "told": False})
        self._save()
        self._go()
        return "Looking into it."

    def _do(self, job):
        self.begun.append(job["topic"])
        job.update(state="done", ended=self.now().isoformat())
        self._save()

    def _tell(self, job):
        job["told"] = True
        self._save()
        return "Here is what I found."


class World:
    def __init__(self, tmp_path, at=EVENING, workers=("research",), waker=True, plugged=True, **alarm):
        self.t, self.folder, self.said, self.done, self.questions = at, tmp_path, [], [], []
        self.clear = True
        self.free, self.away, self.reply, self.pending, self.listened = True, False, {"reply": "Opening Spotify.", "steps": [{"tool": "open", "result": "done"}]}, None, 0
        self.alarm, self.plugged, self.with_, self.waker, self.dead = Alarm(**alarm), plugged, workers, waker, False
        Awake.up = 0
        self.start()

    def now(self):
        return self.t

    def start(self):
        """Jarvis starts, or starts again with what is on the disk."""
        self.research = Research(self.folder / "research.json", self.now)
        self.jobs = OneJobs(self.folder / "jobs.json", now=self.now, waker=pc_wake.Waker(self.alarm, Awake, lambda: self.plugged) if self.waker else None)
        self.jobs.workers = lambda: {"research": self.research} if "research" in self.with_ else {}
        self.jobs.ask = lambda q, yes, no: self.questions.append((yes, no))
        self.jobs.do, self.jobs.say, self.jobs.free, self.jobs.clear, self.jobs.away = self.do, lambda text, card=None: self.said.append(text), lambda: self.free, lambda: self.free and self.clear, lambda: self.away
        self.jobs.asking = lambda: self.pending
        self.jobs.listen = lambda: setattr(self, "listened", self.listened + 1)
        self.jobs.attach()
        self.research.announce = lambda text, card=None: self.said.append(text)
        self.research.resume()

    def do(self, what, lead, quiet):
        self.done.append((what, quiet))
        if self.dead:
            raise KeyboardInterrupt
        return self.reply

    def set(self, text):
        assert self.jobs.wants(text), text
        return self.jobs.set(text)[1]

    def at(self, *when, **later):
        self.t = datetime(2026, 12, *when) if when else self.t + timedelta(**later)
        self.jobs.step()
        self.research._due()
        wait = time.time() + 5
        while self.research._worker and time.time() < wait:
            time.sleep(0.005)
        self.jobs.step()
        self.research.tell()
        return self


def test_quick_thing_is_done_at_its_time_without_a_sound_and_told_in_the_morning(tmp_path):
    w = World(tmp_path)
    assert w.set("At 1 tonight, open Spotify.") == "Tonight at 1 AM, I'll open Spotify, sir. The computer may go to sleep, as I'll wake it for that. Just don't shut it down."
    assert w.alarm.at == ONE - timedelta(seconds=90) if w.at(24, 22, 31) else None
    assert not w.at(25, 0, 50).done and Awake.up == 0
    w.at(25, 0, 59)
    assert Awake.up == 1 and not w.done  # so that Windows doesn't put it back to sleep first
    w.at(25, 1, 0)
    assert w.done == [("open Spotify", True)] and not w.said and Awake.up == 0
    w.at(25, 3, 0)
    w.away = True
    w.at(25, 7, 30)
    assert not w.said
    w.away = False
    assert w.at(25, 8, 0).said == ["I did what you set for 1 AM, sir: open Spotify."]
    assert len(w.at(25, 9, 0).said) == 1 and len(w.done) == 1


def test_by_day_he_says_it_as_he_does_it(tmp_path):
    w = World(tmp_path, at=datetime(2026, 12, 24, 15, 0))
    assert w.set("at 5, open Spotify").startswith("At 5 PM, I'll open Spotify, sir.")
    assert w.at(24, 17, 0).done == [("open Spotify", False)] and not w.at(24, 17, 5).said


def test_what_was_found_is_told_and_what_failed_too(tmp_path):
    w = World(tmp_path)
    w.set("at 6 AM, check the weather in Petra")
    w.reply = {"reply": "It's 9 degrees in Petra.", "steps": []}
    assert w.at(25, 6, 0).said == [] and w.at(25, 8, 0).said == ["I did what you set for 6 AM, sir: check the weather in Petra. It's 9 degrees in Petra."]
    w.set("at 1 tonight, open Spotify")
    w.reply = {"reply": "I couldn't find Spotify.", "steps": [{"tool": "open", "error": "not there"}]}
    w.at(26, 1, 0)
    assert w.at(26, 8, 0).said[-1] == "I couldn't open Spotify at 1 AM, sir. I couldn't find Spotify."
    w.set("at 1 tonight, open Chrome")
    w.reply = None
    w.at(27, 1, 0)
    assert w.at(27, 8, 0).said[-1] == "I couldn't open Chrome at 1 AM, sir. I don't know why. I'll wait. Check what finished before asking again."


def test_a_longer_one_waits_in_its_own_queue_until_then(tmp_path):
    w = World(tmp_path)
    assert w.set("At 1 tonight, research padel rackets").startswith("Tonight at 1 AM, I'll research padel rackets, sir.")
    [job] = w.research.jobs
    until = time.monotonic() + 10
    while w.research.busy() and time.monotonic() < until:
        time.sleep(0.01)  # the thread that looks whether there is anything to begin ends by itself, but not at once
    assert job["by"] and not w.research.busy() and not w.at(25, 0, 30).research.begun
    w.at(25, 1, 0)
    assert w.research.begun == ["research padel rackets"] and not w.said and not w.done
    w.at(25, 1, 5)
    assert w.jobs.items[0].state == "done" and Awake.up == 0
    assert w.at(25, 7, 10).said == ["Here is what I found."] and len(w.at(25, 8, 0).said) == 1


def test_a_restart_changes_nothing_before_its_time(tmp_path):
    w = World(tmp_path)
    w.set("At 1 tonight, research padel rackets")
    w.t += timedelta(hours=1)
    w.start()
    assert not w.at(25, 0, 0).research.begun and w.at(25, 1, 1).research.begun == ["research padel rackets"]


@pytest.mark.parametrize("what, long", [("research padel rackets", True), ("open Spotify", False)])
def test_one_that_was_missed_is_asked_about_and_never_just_begun(tmp_path, what, long):
    w = World(tmp_path)
    w.set(f"At 1 tonight, {what}")
    w.start()  # off all night
    w.t = datetime(2026, 12, 25, 6, 30)
    assert not w.at(25, 6, 31).said  # it is still quiet
    w.at(25, 9, 0)
    assert w.said == [f"I missed a job you had set, sir: {what}, tonight at 1 AM. I wasn't running then, or the computer was off or asleep. Shall I do it now?".replace("tonight at 1 AM", "at 1 AM")]
    assert not w.research.begun and not w.done and len(w.questions) == 1 and w.listened == 1
    assert len(w.at(25, 9, 30).said) == 1
    assert w.questions[0][0]() == "Very well, sir. I'm starting on it."
    w.at(25, 9, 31)
    assert (w.research.begun if long else w.done) == ([what] if long else [(what, False)])


def test_no_to_a_missed_one_and_no_answer_at_all(tmp_path):
    w = World(tmp_path)
    w.set("At 1 tonight, research padel rackets")
    w.start()
    w.at(25, 9, 0)
    assert w.questions[0][1]() == "Very well, sir. I'll leave it." and not w.research.jobs and not w.jobs.items
    w.set("At 1 tonight, open Spotify")
    w.start()
    w.at(26, 9, 0), w.at(26, 11, 0), w.at(26, 13, 0)
    assert len(w.said) == 3 and "not done yet" in w.jobs.handle("what jobs do you have?")  # asked twice, and still there to be asked about
    assert not w.at(28, 9, 0).done and w.jobs.items and not w.at(31, 9, 0).done


def test_a_little_late_it_is_simply_done(tmp_path):
    w = World(tmp_path)
    w.set("At 1 tonight, open Spotify")
    assert w.at(25, 1, 40).done


def test_cut_off_in_the_middle_it_is_not_done_again_unasked(tmp_path):
    w = World(tmp_path)
    w.set("At 1 tonight, open Spotify")
    w.dead = True
    real = w.jobs._over
    w.jobs._over = lambda *a, **k: None  # nothing more gets to the disk
    with pytest.raises(KeyboardInterrupt):
        w.at(25, 1, 0)
    assert json.loads((tmp_path / "jobs.json").read_text())[0]["state"] == "running" and real
    w.dead = False
    w.start()
    w.at(25, 1, 5)
    assert len(w.done) == 1
    assert w.at(25, 9, 0).said == ["I was cut off in the middle of a job, sir: open Spotify. I can't tell whether it got done. Shall I do it again?"] and len(w.done) == 1


def test_while_something_else_goes_on_it_waits_a_little_and_then_asks(tmp_path):
    w = World(tmp_path, at=datetime(2026, 12, 24, 15, 0))
    w.set("at 5, open Spotify"), w.set("at 6 pm, open Chrome")
    w.free = False
    w.at(24, 17, 0), w.at(24, 18, 10)
    assert not w.done
    w.free = True
    assert w.at(24, 18, 11).done == [("open Chrome", False)] and w.said == ["I missed a job you had set, sir: open Spotify, at 5 PM. Something else was going on. Shall I do it now?"]


def test_with_his_voice_off_it_is_done_all_the_same(tmp_path):
    w = World(tmp_path, at=datetime(2026, 12, 24, 15, 0))
    w.set("at 5, open Spotify")
    w.clear = False
    assert w.at(24, 17, 0).done == [("open Spotify", True)] and not w.said
    w.clear = True
    assert len(w.at(24, 17, 5).said) == 1


def test_with_a_codex_too_old_for_longer_jobs_it_is_done_the_plain_way(tmp_path):
    w = World(tmp_path)
    e = test_errands.errands(tmp_path / "e", None)
    e.chatgpt = SimpleNamespace(unfit="too old", look=lambda: "too old")
    w.jobs.workers = lambda: {"errands": e}
    w.set("At 1 tonight, compare three padel rackets")
    assert [(i.what, i.how) for i in w.jobs.coming()] == [("compare three padel rackets", "plain")] and not e.jobs


def test_it_is_there_while_it_is_being_planned(tmp_path):
    w = World(tmp_path)
    e = test_errands.errands(tmp_path / "e", test_errands.Claude(), {**test_errands.RACKETS, "sends": []}, clock=lambda: w.t)
    w.jobs.workers = lambda: {"errands": e}
    plan = e.plan
    e.plan = lambda *a: (w.jobs.step(), plan(*a))[1]  # his thread looks while the model thinks
    assert "I start tomorrow at 1 AM" in w.set("At 1 tonight, compare three padel rackets")
    w.jobs.step()
    assert [i.what for i in w.jobs.coming()] == ["compare three padel rackets"] and w.alarm.at and not e.working()


def test_what_is_set_for_in_a_few_minutes_is_not_a_job_for_the_night(tmp_path):
    w = World(tmp_path, at=datetime(2026, 12, 24, 23, 30))
    assert w.jobs.act("add", "pause the music", "2026-12-24T23:40:20")[1] == "At 11:40 PM, I'll pause the music, sir."
    assert not w.at(24, 23, 40).done
    w.at(24, 23, 41)
    assert w.done == [("pause the music", False)]  # they are still up, so he may answer aloud
    w.away = True
    w.jobs.act("add", "unmute the sound", "2026-12-24T23:50")
    w.at(24, 23, 50)
    assert w.done[-1] == ("unmute the sound", True)
    w.away = False
    assert not w.at(25, 9, 0).said  # and nobody needs to hear of that in the morning


def test_an_old_missed_one_does_not_get_in_the_way(tmp_path):
    w = World(tmp_path)
    w.set("At 1 tonight, open Spotify")
    w.start()
    w.at(28, 9, 0)
    assert w.jobs.handle("set the volume to 5") is None and w.jobs.handle("set it to 5") is None
    assert w.jobs.handle("move the Spotify job to 5").startswith("Moved") and w.jobs.items[0].at > w.t


def test_a_question_left_open_all_night_is_told_as_that(tmp_path):
    w = World(tmp_path)
    w.research.full = True
    w.set("At 1 tonight, research padel rackets")
    w.start()
    assert w.at(25, 9, 0).said == ["I couldn't research padel rackets at 1 AM, sir. I still needed an answer from you before I could start."] and not w.questions


def test_an_older_question_is_not_taken_for_this_one(tmp_path):
    w = World(tmp_path)
    w.pending = SimpleNamespace(question="Shall I send the WhatsApp to Omar?", parked=True, expires=5)
    w.set("At 1 tonight, open Spotify")
    w.at(25, 1, 0)
    assert w.at(25, 8, 0).said == ["I did what you set for 1 AM, sir: open Spotify."] and w.pending.parked and w.pending.expires == 5


def test_move_cancel_now_and_list(tmp_path):
    w = World(tmp_path)
    h = w.jobs.handle
    assert h("cancel that") is None and h("what jobs do you have?") is None and "nothing set for later" in h("what have you got set for tonight?")
    w.set("At 1 tonight, research padel rackets")
    assert h("make it 2").startswith("Moved, sir. Tonight at 2 AM it is.")
    assert h("no, 3").startswith("Moved, sir. Tonight at 3 AM it is.") and w.jobs.items[0].at.hour == 3 and w.research.jobs[0]["not_before"] == "2026-12-25T03:00:00"
    w.set("At 4 AM, open Spotify")
    assert h("What have you got set for tonight?") == "2 jobs, sir: research padel rackets, tonight at 3 AM; open Spotify, tonight at 4 AM."
    w.jobs._about = None
    assert h("cancel the job").startswith("Which one, sir: research padel rackets") and h("move the job to 5").startswith("Which one, sir: research padel rackets")
    assert h("move the Spotify job to 5").startswith("Moved, sir. Tomorrow at 5 AM")
    assert h("cancel the padel job") == "Cancelled, sir: I won't research padel rackets." and not w.research.jobs
    assert h("do the spotify job now") == "Very well, sir. I'm starting on it."
    assert w.at(seconds=1).done and not w.jobs.coming()
    w.set("At 1 tonight, research shoes"), w.set("At 2 AM, open Chrome")
    assert h("cancel everything for tonight") == "All 2 are cancelled, sir." and not w.jobs.coming()


@pytest.mark.parametrize("said", ["stop", "cancel the meeting", "what's the weather tonight", "what am I doing tonight?", "what are my tasks", "move it", "make it louder", "cancel my subscription", "stop the music",
                                  "do it", "skip this", "stop that", "what tasks do I have", "what do I have tonight", "what's planned for tonight", "show me my tasks", "what do you think?", "make it 20 percent", "do you have the time", "skip this song", "what do I have tomorrow?", "show me my homework tonight"])
def test_other_things_are_left_to_others(tmp_path, said):
    w = World(tmp_path)
    w.set("At 1 tonight, open Spotify")
    w.t += timedelta(minutes=10)
    assert w.jobs.handle(said) is None


SETS = [
    ("At 1 tonight, build my chemistry vault.", "build my chemistry vault", ONE), ("Overnight, sort out my downloads folder", "sort out my downloads folder", ONE),
    ("Hey Jarvis, tonight at 1 AM build my chemistry vault from my Chem notes folder", "build my chemistry vault from my Chem notes folder", ONE),
    ("Can you, at 2 AM, go through my biology notes and make a summary sheet?", "go through my biology notes and make a summary sheet", datetime(2026, 12, 25, 2)),
    ("schedule a job for 1 AM tonight: compile my physics notes into one document", "compile my physics notes into one document", ONE),
    ("open Spotify at 5 pm tomorrow", "open Spotify", datetime(2026, 12, 25, 17)), ("In two hours, close Chrome", "close Chrome", datetime(2026, 12, 25, 0, 30)),
    ("research the Suez crisis at 1 tonight", "research the Suez crisis", ONE), ("turn off the lights at 11", "turn off the lights", datetime(2026, 12, 24, 23)),
]


@pytest.mark.parametrize("said, what, due", SETS)
def test_understood(tmp_path, said, what, due):
    assert World(tmp_path).jobs.split(said) == (what, due)


@pytest.mark.parametrize("said", [
    "what's the weather tomorrow at 9", "At 5 I have padel", "remind me at 5 to call mum", "tomorrow at 9, message Omar that I'm late", "at 9 tomorrow I have a chemistry test", "shut down the PC at 11",
    "wake me up at 7", "tonight, play some music", "show me what I have at 9 tomorrow", "put gym in my calendar at 5", "move the meeting to 5", "create an event at 5 called padel", "every day at 5 open Spotify",
    "what am I doing at 5", "play the 1975", "in ten minutes tell me to check the oven", "write an essay about the night", "find flights at 9 tomorrow", "at 7 set an alarm", "email Sarah at 9", "open the 9 am meeting",
    "play in the end", "at the moment open spotify", "tomorrow what do I have", "start a timer in 5 minutes", "run in 2 minutes", "make it 2", "at 1",
    "find a film for tonight", "look up the weather for tonight", "find restaurants open tonight", "do I have anything tonight", "find flights leaving at 1 am", "make a dinner reservation for tonight", "do you think it will rain tonight"])
def test_not_taken(tmp_path, said):
    assert not World(tmp_path).jobs.wants(said)


def test_that_is_what_was_just_asked_for(tmp_path):
    w = World(tmp_path)
    w.jobs.last_request = lambda: "research padel rackets"
    assert w.set("do that at 1 tonight").startswith("Tonight at 1 AM, I'll research padel rackets")
    w.jobs.last_request = lambda: None
    assert w.set("do it at 2 tonight").startswith("Tell me what to do then")


def test_asked_twice_it_is_set_once(tmp_path):
    w = World(tmp_path)
    w.set("At 1 tonight, research padel rackets")
    assert w.set("At 1 tonight, research padel rackets") == "I have that one already, sir, for tonight at 1 AM."
    assert w.set("At 2 tonight, research padel rackets").startswith("Moved") and len(w.research.jobs) == len(w.jobs.items) == 1


# ---------- what is asked when it is set ----------
def test_a_question_is_asked_now_and_the_answer_goes_to_the_job_for_later(tmp_path):
    w = World(tmp_path)
    w.research.full = True
    assert w.set("At 1 tonight, research padel rackets") == "I can do that tonight at 1 AM. Your plan is nearly used up. Shall I look into it anyway?"
    assert w.jobs.follow("research", "yes", lambda: w.research.handle("yes")).startswith("Tonight at 1 AM, I'll research padel rackets")
    assert not w.research.begun and w.at(25, 1, 0).research.begun


def test_no_to_it_calls_the_job_off(tmp_path):
    w = World(tmp_path)
    w.research.full = True
    w.set("At 1 tonight, research padel rackets")
    assert w.jobs.follow("research", "no", lambda: w.research.handle("no")) == "Very well, sir. I won't do that then." and not w.jobs.items


def test_never_answered_it_is_told(tmp_path):
    w = World(tmp_path)
    w.research.full = True
    w.set("At 1 tonight, research padel rackets")
    w.at(25, 1, 0)
    assert w.at(25, 8, 0).said == ["I couldn't research padel rackets at 1 AM, sir. I still needed an answer from you before I could start."]


def vault(tmp_path, w):
    maker, _, opened = test_vault_maker.make(tmp_path / "v", now=w.now)
    maker.began = []
    maker._do = lambda job: (maker.began.append(job["subject"]), job.update(state="done", ended=w.t.isoformat()))
    w.jobs.workers = lambda: {"vault_maker": maker}
    w.jobs.attach()
    return maker, opened


def wait(maker):
    end = time.time() + 5
    while maker._worker and time.time() < end:
        time.sleep(0.005)


def test_a_vault_gets_its_files_now_and_is_built_then(tmp_path):
    w = World(tmp_path)
    maker, opened = vault(tmp_path, w)
    said = w.set("At 1 tonight, build my chemistry vault")
    assert said.startswith("I can do that tonight at 1 AM. Copy your Chemistry files into the folder I've opened") and opened
    (drop := tmp_path / "v/Jarvis/vaults/_Files to add/Chemistry").mkdir(parents=True, exist_ok=True)
    (drop / "moles.md").write_text("A mole is 6.02 times ten to the 23 particles of anything at all, and that is its number. " * 5)
    assert w.jobs.follow("vault_maker", "they're in", lambda: maker.handle("they're in")).startswith("Tonight at 1 AM, I'll build your chemistry vault, sir.")
    wait(maker)
    assert not maker.began and "tomorrow at 1 AM" in maker.handle("how's my chemistry vault coming along?")
    w.at(25, 1, 0), wait(maker)
    assert maker.began == ["Chemistry"]


def test_files_put_there_without_a_word_are_used(tmp_path):
    w = World(tmp_path)
    maker, _ = vault(tmp_path, w)
    w.set("At 1 tonight, build my chemistry vault")
    drop = tmp_path / "v/Jarvis/vaults/_Files to add/Chemistry"
    drop.mkdir(parents=True, exist_ok=True)
    (drop / "moles.md").write_text("A mole is 6.02 times ten to the 23 particles of anything at all, and that is its number. " * 5)
    w.at(25, 1, 0), wait(maker)
    assert maker.began == ["Chemistry"]


def test_saying_which_folder_keeps_the_time(tmp_path):
    w = World(tmp_path)
    maker, _ = vault(tmp_path, w)
    w.set("At 1 tonight, build my chemistry vault")
    (folder := tmp_path / "chem").mkdir()
    (folder / "moles.md").write_text("A mole is 6.02 times ten to the 23 particles of anything at all, and that is its number. " * 5)
    text = f"build my chemistry vault from {folder}"
    assert w.jobs.follow("vault_maker", text, lambda: maker.handle(text)).startswith("Tonight at 1 AM") and not maker.began
    w.at(25, 1, 0), wait(maker)
    assert maker.began == ["Chemistry"]


def test_a_vault_asked_for_now_is_not_kept_for_the_night(tmp_path):
    w = World(tmp_path)
    maker, _ = vault(tmp_path, w)
    w.set("At 1 tonight, build my chemistry vault")
    text = "build my history vault"
    assert "History" in w.jobs.follow("vault_maker", text, lambda: maker.handle(text)) and not w.jobs.items


def test_a_job_of_several_steps_is_planned_and_asked_about_now(tmp_path):
    w = World(tmp_path)
    clock = SimpleNamespace(t=w.t)
    claude = test_errands.Claude(test_errands.table, test_errands.ok(1, 2, 3))
    e = test_errands.errands(tmp_path / "e", claude, clock=lambda: w.t)
    w.jobs.workers = lambda: {"errands": e}
    w.jobs.attach()
    kind, said = w.jobs.set("At 1 tonight, compare three padel rackets and email Omar the table")
    assert kind == "ask" and "?" in said and clock
    [job] = e.jobs
    assert w.jobs.items[0].how == "errands" and job["by"] == w.jobs.items[0].id
    said = e.runner.answer_pending("yes")
    assert "I start tomorrow at 1 AM" in said and "wake it" in said and not e.working()
    w.t = datetime(2026, 12, 25, 1, 0)
    w.jobs.step()
    test_errands.wait(e, "done")
    w.jobs.step()
    assert w.jobs.items[0].state == "done"
    news = []
    e.announce = lambda text, card=None: news.append(text)
    e.tell()
    assert not news  # at 1 AM, even with them at the computer
    w.t = datetime(2026, 12, 25, 8, 0)
    e.tell()
    assert len(news) == 1


def test_a_missed_errand_is_held_and_does_not_keep_the_computer_up(tmp_path):
    w = World(tmp_path)
    e = test_errands.errands(tmp_path / "e", test_errands.Claude(test_errands.table), clock=lambda: w.t)
    e.awake = Awake
    w.jobs.workers = lambda: {"errands": e}
    w.jobs.attach()
    w.jobs.set("At 1 tonight, compare three padel rackets and email Omar the table")
    e.runner.answer_pending("no")
    w.t = datetime(2026, 12, 25, 9, 0)
    e._due()
    w.jobs.step()
    e._due()
    assert e.jobs[0]["state"] == "waiting" and not e.working() and Awake.up == 0 and "Shall I do it now?" in w.said[-1]


# ---------- sending ----------
def test_what_would_be_sent_waits_for_a_yes_in_the_morning(tmp_path):
    w = World(tmp_path, workers=())
    w.set("At 1 tonight, summarize my notes and send them to Omar")
    asked = SimpleNamespace(question="Shall I send it?", parked=False, expires=0)
    w.reply = {"reply": "Here is the email. Shall I send it?", "steps": [{"tool": "email_draft", "result": "ask"}]}
    real = w.do
    w.jobs.do = lambda *a: (setattr(w, "pending", asked), real(*a))[1]
    w.at(25, 1, 0)
    assert asked.parked and not w.said and asked.expires > time.time() + 11 * 3600
    w.at(25, 8, 0)
    assert w.said == ["The job for 1 AM is ready, sir: summarize your notes and send them to Omar. Shall I send it?"] and not asked.parked and w.listened == 1


# ---------- the computer ----------
def test_one_that_cannot_be_woken_is_kept_up_if_it_is_plugged_in(tmp_path):
    w = World(tmp_path, allows=False)
    assert w.set("At 1 tonight, open Spotify").endswith("I'll keep the computer awake for it, so leave it on, plugged in and open.")
    assert w.at(24, 22, 31) and Awake.up == 1
    w.plugged = False
    assert w.at(24, 22, 40) and Awake.up == 0
    w.plugged = True
    w.at(25, 1, 0)
    assert Awake.up == 0
    w.plugged = False
    assert "can't be sure to wake it" in w.set("At 5 AM, open Chrome")


def test_a_timer_that_windows_refuses_counts_as_none(tmp_path):
    w = World(tmp_path, takes=False)
    w.set("At 1 tonight, open Spotify")
    w.at(24, 22, 31), w.at(24, 22, 32)
    assert Awake.up == 1


def test_it_is_woken_again_for_one_that_waits_for_the_plan(tmp_path):
    w = World(tmp_path)
    w.set("At 1 tonight, research padel rackets")
    w.research._do = lambda job: w.research._put_off(job, datetime(2026, 12, 25, 3, 5), "limit")
    w.at(25, 1, 0)
    assert w.alarm.at == datetime(2026, 12, 25, 3, 5) - timedelta(seconds=90) and Awake.up == 0 and w.jobs.items[0].state == "running"
    del w.research._do
    w.at(25, 3, 5)
    assert w.research.begun and w.alarm.at is None


def test_it_stays_up_while_the_work_goes_on(tmp_path):
    w = World(tmp_path)
    go = threading.Event()
    real = w.research._do
    w.research._do = lambda job: (go.wait(5), real(job))
    w.set("At 1 tonight, research padel rackets")
    w.t = ONE
    w.jobs.step()
    w.jobs.step()
    assert Awake.up == 1
    go.set()
    w.at(25, 1, 20)
    assert Awake.up == 0


def test_called_off_the_timer_goes_too(tmp_path):
    w = World(tmp_path)
    w.set("At 1 tonight, open Spotify")
    assert w.at(24, 22, 31).alarm.at
    w.jobs.handle("cancel that")
    assert w.at(24, 22, 33).alarm.at is None


# ---------- taking it back ----------
@pytest.mark.parametrize("what", ["research padel rackets", "open Spotify"])
def test_undone_and_put_back(tmp_path, what):
    w = World(tmp_path)
    w.set(f"At 1 tonight, {what}")
    [(id, was)] = w.jobs.snapshot().items()
    w.jobs.handle("cancel that")
    assert not w.jobs.snapshot() and not w.research.jobs
    w.jobs.put(id, was)
    w.at(25, 1, 0)
    assert w.research.begun or w.done
    assert not w.jobs.coming()


def test_a_broken_file_is_put_aside(tmp_path):
    (tmp_path / "jobs.json").write_text("{nonsense")
    w = World(tmp_path)
    assert not w.jobs.items and (tmp_path / "jobs.unreadable").exists()
    w.set("At 1 tonight, open Spotify")


def test_the_action_of_a_plan(tmp_path):
    w = World(tmp_path)
    assert w.jobs.act("add", "open Spotify", "2026-12-25T01:00")[1].startswith("Tonight at 1 AM, I'll open Spotify")
    assert w.jobs.act("change", when="2026-12-25T02:00", which="spotify")[1].startswith("Moved, sir. Tonight at 2 AM")
    assert "open Spotify" in w.jobs.act("list")[1] and w.jobs.act("stop", which="spotify")[1].startswith("Cancelled")
    for bad in ({"do": "add", "what": "open Spotify"}, {"do": "add", "when": "2026-12-25T01:00"}, {"do": "add", "what": "x", "when": "2025-01-01T01:00"}):
        with pytest.raises(ValueError):
            w.jobs.act(**bad)


@pytest.mark.parametrize("due, now, said", [(ONE, EVENING, "tonight at 1 AM"), (ONE, datetime(2026, 12, 25, 0, 30), "tonight at 1 AM"), (datetime(2026, 12, 25, 0, 0), EVENING, "at midnight tonight"),
                                            (datetime(2026, 12, 25, 6, 0), EVENING, "tomorrow at 6 AM"), (datetime(2026, 12, 26, 1, 0), EVENING, "on Saturday at 1 AM"), (datetime(2026, 12, 24, 23, 0), EVENING, "at 11 PM")])
def test_when_as_people_say_it(due, now, said):
    assert at_time(due, now) == said


# ---------- in the whole of him ----------
@pytest.fixture
def brain(tmp_path, monkeypatch):
    pytest.importorskip("PIL")
    import together

    brain = together.everything(tmp_path, monkeypatch)
    return brain[0] if isinstance(brain, tuple) else brain


def test_among_all_his_features(brain):
    from together import owner

    brain.one_jobs.now = lambda: EVENING
    brain.vault_maker.now = brain.one_jobs.now
    assert owner(brain, "At 1 tonight, open Spotify").startswith("one_job: Tonight at 1 AM, I'll open Spotify")
    assert owner(brain, "make it 2").startswith("one_job: Moved")
    assert owner(brain, "What have you got set for tonight?").startswith("one_job:")
    assert owner(brain, "cancel that").startswith("one_job: Cancelled")
    assert owner(brain, "At 1 tonight, build my chemistry vault").startswith("one_job: I can do that tonight at 1 AM. Copy your Chemistry files")
    assert brain.cancel_pending() == "Very well, sir. I won't do that then." and not brain.one_jobs.coming()
    assert owner(brain, "build a chemistry vault from my chem notes folder at 1 tonight").startswith("one_job") and not brain.one_jobs.coming()
    assert owner(brain, "At 1 tonight, sort out my downloads and write me a summary of what is there").startswith(("-> pc (a job for later)", "one_job"))
    for said, whose in (("remind me at 9 tonight to call mum", "reminder"), ("every Sunday at 6, check my Gmail", "schedule"), ("what jobs do you have?", "schedule")):
        assert owner(brain, said).startswith(whose), said


def test_shutting_down_with_one_set_says_so(brain):
    brain.one_jobs.now = lambda: EVENING
    brain.one_jobs.set("At 1 tonight, open Spotify")
    brain.actions.power.now, brain.one_jobs.waker = brain.one_jobs.now, SimpleNamespace(way=lambda: "wake")
    assert "The job you set for tonight at 1 AM can't run then. It can if the PC only sleeps." in brain.actions.power.ask_now("shutdown")
    assert "job" not in brain.actions.power.ask_now("sleep")
    brain.one_jobs.waker.way = lambda: "stay"
    assert "can't run then." in brain.actions.power.ask_now("sleep") and "only sleeps" not in brain.actions.power.ask_now("shutdown")


def test_undo_takes_a_new_one_back(brain):
    brain.one_jobs.now = lambda: EVENING
    from jarvis.deeds_kept import OneJobList

    kept = OneJobList()
    before = kept.read(brain)
    brain.one_jobs.set("At 1 tonight, open Spotify")
    [(did, how, _)] = kept.told(before, kept.read(brain), EVENING)
    assert did == "set a job for later: open Spotify, tomorrow at 1 AM" or did.startswith("set a job for later: open Spotify")
    kept.undo(brain, how)
    assert not brain.one_jobs.coming()


def test_the_planners_do_later_sets_one_of_these(brain):
    from jarvis.actions.runner import Action

    brain.one_jobs.now = brain.repeats.now = lambda: EVENING
    _, said = brain.actions._do(Action("do_later", (EVENING + timedelta(minutes=10)).isoformat(), "pause the music"))
    assert "I'll pause the music" in said and [i.what for i in brain.one_jobs.coming()] == ["pause the music"] and not brain.repeats.items
