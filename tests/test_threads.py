"""Two longer jobs at the same time, each called by its name and changed on the way (threads.py, errands.py)."""
import threading
import time
from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest
from test_errands import ANSWER, RACKETS, Claude, errands, ok

from jarvis import errands as errands_module
from jarvis import main as jmain
from jarvis.actions.pc import ActionError
from jarvis.codex_backend import CodexError
from jarvis.conversation import shown
from jarvis.helpers import Helpers
from jarvis.threads import Threads, fits, pick

TRIP = {**RACKETS, "title": "the trip to Aqaba", "sends": [], "parts": [{"what": "Find hotels", "check": "three"}, {"what": "Compare the prices", "check": "a table"}, {"what": "Write a plan", "check": "it opens"}]}
TABLE = {**RACKETS, "sends": []}
ESSAY = {**TRIP, "title": "the economics IA", "parts": [{"what": "Find an article", "check": "it is recent"}]}


class Held(Claude):
    """Keeps every job at work until it is let go."""

    def __init__(self):
        super().__init__()
        self.free, self.doors, self.stops, self._own = threading.Event(), [], [], threading.Lock()

    def work(self, prompt, *, on_start=None, **kw):
        if not kw.get("session"):
            return ok(1, 2, 3)
        stopped = threading.Event()

        def go(t, prompt):
            for n in (1, 2, 3):
                t("progress", part=n, state="done", note="fine")
            return ANSWER
        on_start(lambda: (self.stops.append(prompt), stopped.set()))
        from test_errands import Tools

        t = Tools(kw["servers"]["jarvis"]["url"], kw["env"]["JARVIS_ERRAND_KEY"])
        with self._own:
            self.doors.append((prompt, t))
        t("progress", part=1, state="doing")
        end = time.monotonic() + 20
        while not (self.free.is_set() or stopped.is_set()) and time.monotonic() < end:
            time.sleep(0.005)
        return go(t, prompt)


def until(there):
    end = time.monotonic() + 20
    while not there():
        assert time.monotonic() < end
        time.sleep(0.005)


@pytest.fixture
def two(tmp_path):
    e, brain = begin(tmp_path, TABLE, TRIP)
    until(lambda: sum(j["parts"][0]["state"] == "doing" for j in e.jobs) == 2)
    yield e, brain
    e.claude.free.set()
    e.close()


def begin(tmp_path, *plans, **kw):
    e = errands(tmp_path, Held(), **kw)
    brain = SimpleNamespace(errands=e, room=None, helpers=None, threads=None, missions=None)
    e.brain, brain.helpers = brain, Helpers(brain)
    brain.threads = Threads(brain)
    for plan in plans:
        e.plan = lambda prompt, schema, plan=plan: plan
        e.act("start", f"do {plan['title']}")
    return e, brain


@pytest.mark.parametrize("said,title,loose,right", [
    ("the economics IA", "the economics IA", False, True), ("the IA job", "the economics IA", False, True), ("the IA", "the economics IA", False, False), ("the IA", "the economics IA", True, True),
    ("the racket table", "the racket table", False, True), ("the rackets one", "the racket table", False, True), ("the music", "the racket table", True, False), ("the timer", "timer comparison", False, False),
    ("the job", "the racket table", True, False), ("the physics IA", "the economics IA", True, False)])
def test_what_is_a_name_for_a_job(said, title, loose, right):
    assert fits(said, title, loose) is right


def test_the_exact_name_goes_first():
    assert pick("the IA", ["the IA", "the IA slides"], loose=True) == [0] and pick("the trip", ["the trip to Rome", "the trip to Aqaba"], loose=True) == [0, 1]


def test_two_are_worked_on_and_told_apart(two):
    e, brain = two
    said = brain.threads.handle("How's the job going?")
    assert said == "Two jobs at once, sir. The racket table: 0 of 3 parts done, find three rackets. The trip to Aqaba: 0 of 3 parts done, find hotels."
    assert "0 of 3 parts of the trip to Aqaba done" in brain.threads.handle("how's the Aqaba trip going?")
    assert "the racket table; the trip to Aqaba" in e.brief() and "do the trip to Aqaba" in e.about() and "do the racket table" in e.about()
    assert brain.threads.handle("stop the music") is None and brain.threads.handle("how's the weather") is None


def test_stopping_asks_which_and_stops_only_that(two):
    e, brain = two
    table, trip = e.jobs
    assert shown(brain.threads.handle("stop the job")) == "Which one shall I stop, sir: the racket table or the trip to Aqaba?"
    assert len(e.jobs) == 2 and not e.claude.stops
    assert brain.threads.handle("the trip").startswith("Stopped the trip to Aqaba, sir.")
    until(lambda: e.claude.stops)
    assert e.jobs == [table] and table["state"] == "running" and len(e.claude.stops) == 1 and "do the trip to Aqaba" in e.claude.stops[0]


@pytest.mark.parametrize("said,left", [("the first one", ["the trip to Aqaba"]), ("the last one", ["the racket table"]), ("both", []), ("never mind", ["the racket table", "the trip to Aqaba"])])
def test_ways_to_say_which(two, said, left):
    e, brain = two
    brain.threads.handle("cancel the job")
    assert brain.threads.handle(said) and [j["title"] for j in e.jobs] == left


def test_one_that_has_asked_something_counts_as_well(two):
    e, brain = two
    table, trip = e.jobs
    with e._lock:
        trip["questions"].append({"id": "q1", "q": "Which week?", "a": None, "at": e.now().isoformat()})
        trip["state"] = "asking"
    for said in ("stop the job", "pause the job"):
        assert "the racket table or the trip to Aqaba?" in shown(brain.threads.handle(said))
    assert "Which one" in e.act("stop", "the job")[1] and e.jobs == [table, trip]


def test_part_of_a_name_does_not_stop_a_job(tmp_path):
    e, brain = begin(tmp_path, {**TRIP, "title": "Dentist appointment email"}, {**TABLE, "title": "Party music playlist"})
    until(lambda: sum(j["state"] == "running" for j in e.jobs) == 2)
    for said in ("cancel my dentist appointment", "stop the party music", "pause the party music"):
        assert brain.threads.handle(said) is None
    assert len(e.jobs) == 2 and not e.claude.stops
    assert "Stopped Dentist appointment email" in shown(brain.threads.handle("stop the dentist job")) and len(e.jobs) == 1
    e.claude.free.set()


@pytest.mark.parametrize("said,title", [("Lina at work", "The email to Lina"), ("Omar for the work", "Reply to Omar"), ("Lina about the job", "The email to Lina"), ("the Lina at work one", "The email to Lina")])
def test_a_person_is_not_a_job(said, title):
    from jarvis.threads import _named_fully

    assert not _named_fully(said, title)


@pytest.mark.parametrize("said,title", [("the economics job", "the economics IA"), ("the email to Lina job", "The email to Lina"), ("the rackets one", "the racket table"), ("economics IA", "the economics IA")])
def test_that_is_a_job(said, title):
    from jarvis.threads import _named_fully

    assert _named_fully(said, title)


def test_the_answer_to_which_is_only_that_for_a_moment(two):
    e, brain = two
    brain.threads.handle("stop the job")
    assert brain.threads.handle("what time is it") is None and brain.threads.handle("the first one") is None and len(e.jobs) == 2


def test_pausing_one_by_name_lets_the_next_begin(two):
    e, brain = two
    e.plan = lambda prompt, schema: ESSAY
    assert "I start once the job before it is done." in e.act("start", "see to the economics IA")[1]
    assert e.queued(e.jobs[2])
    brain.threads.handle("pause the racket table")
    until(lambda: e.jobs[2]["state"] == "running")
    assert [j["state"] for j in e.jobs] == ["paused", "running", "running"]
    assert "Carrying on with the racket table" in brain.threads.handle("carry on with the racket table")
    assert e.jobs[0]["state"] == "waiting"


def test_the_planner_can_name_one_too(two):
    e, _ = two
    assert "Which one shall I pause" in e.act("pause", "")[1] and "Paused" in e.act("pause", "the trip")[1] and [j["state"] for j in e.jobs] == ["running", "paused"]
    assert e.act("change", "use euros in the racket table")[1] == "I've passed that on to the racket table, sir."


def test_both_finish(two):
    e, _ = two
    e.claude.free.set()
    until(lambda: all(j["state"] == "done" for j in e.jobs))
    e.tell(), e.tell()
    assert "the racket table" in e.said[0] and "the trip to Aqaba" in e.said[1]


def test_only_one_at_a_time_when_the_plan_is_low_or_both_press_things(tmp_path):
    e, _ = begin(tmp_path)
    e.used = lambda job: 80
    for plan in (TABLE, TRIP):
        e.plan = lambda prompt, schema, plan=plan: plan
        e.act("start", f"do {plan['title']}")
    until(lambda: e.jobs[0]["parts"][0]["state"] == "doing")
    time.sleep(0.05)
    assert e.jobs[1]["state"] == "waiting"
    e.used = lambda job: 10
    e.jobs[0]["uses"], e.jobs[1]["uses"] = ["website"], ["website"]
    e._due()
    time.sleep(0.05)
    assert e.jobs[1]["state"] == "waiting"
    e.jobs[1]["uses"] = []
    e._due()  # there is room again
    until(lambda: e.jobs[1]["state"] == "running")
    e.claude.free.set()
    e.close()


# ---------- changed on the way ----------
def test_telling_one_to_do_something_otherwise(two):
    e, brain = two
    e.jobs[1]["leave"] = True
    assert brain.threads.handle("Tell the Aqaba trip to use Euros, not dollars.") == "I've passed that on to the trip to Aqaba, sir."
    assert not e.jobs[0]["news"] and "to use Euros, not dollars." in e.jobs[1]["news"][0] and e.jobs[1]["leave"] is False
    tools = next(t for prompt, t in e.claude.doors if "do the trip to Aqaba" in prompt)
    assert "use Euros" in tools("progress", part=1, state="doing") and not e.jobs[1]["news"]
    assert brain.threads.handle("tell Omar to come at six") is None and brain.threads.handle("tell Aqaba to wait") is None


def test_skipping_a_part(two):
    e, brain = two
    assert brain.threads.handle("skip the part about the prices") == "Skipped, sir: compare the prices."
    trip = e.jobs[1]
    tools = next(t for prompt, t in e.claude.doors if "do the trip to Aqaba" in prompt)
    assert "called off part 2" in tools("progress", part=1, state="doing")
    assert tools("progress", part=2, state="done").startswith("! The user has called that part off")
    assert shown(brain.threads.handle("skip that step")) == "Which one shall I skip that in, sir: the racket table or the trip to Aqaba?"
    assert "find hotels" in brain.threads.handle("the trip")
    assert [p["state"] for p in trip["parts"]] == ["skipped", "skipped", "todo"] and [p["state"] for p in e.jobs[0]["parts"]] == ["doing", "todo", "todo"]
    assert brain.threads.handle("skip this song") is None and brain.threads.handle("skip the ad") is None
    e.claude.free.set()
    until(lambda: trip["state"] == "done")
    assert e._account(trip).startswith("I have finished the trip to Aqaba")


def test_a_part_that_sends_can_be_called_off_and_nothing_goes_by_itself(tmp_path):
    e, brain = begin(tmp_path)
    job = e.made("x", RACKETS)
    job["leave"], job["state"] = True, "running"
    e.jobs.append(job)
    assert "email it to Dad" in e.skip(job, "step 3") and job["leave"] is False
    assert "can't tell which part" in e.skip(job, "step 3") and "can't tell which part" in e.skip(job, "step 9")


def test_stopping_after_the_part_it_is_on(two):
    e, brain = two
    assert "Which one" in brain.threads.handle("stop after this step")
    assert brain.threads.handle("the racket table") == "I'll finish this part of the racket table and stop there, sir."
    assert [p["state"] for p in e.jobs[0]["parts"]] == ["doing", "skipped", "skipped"]


def test_jobs_of_other_kinds_have_names_too(two):
    e, brain = two
    r = brain.research = SimpleNamespace(
        jobs=[{"state": "running", "topic": "padel courts in Amman", "asked": e.now().isoformat(), "began": e.now().isoformat(), "searches": 2, "pages": 3}], _lock=threading.RLock(), now=e.now, on_jobs=lambda: None)
    r.stop_job = lambda job: r.jobs.remove(job)
    assert "2 searches, 3 pages read" in brain.threads.handle("how are the padel courts going?")
    assert shown(brain.threads.handle("pause the padel courts")) == "I can only stop padel courts in Amman, sir, not pause it."
    assert shown(brain.threads.handle("stop the padel courts")) == "Stopped padel courts in Amman, sir." and not r.jobs


def test_through_jarvis(two):
    from jarvis.brain import Brain
    from jarvis.config import load_config
    from test_claude import Fake

    e, _ = two
    b = Brain(load_config(), ask=Fake(), claude=None, actions=e.runner)
    b.errands = e
    e.brain = b
    assert "two jobs at once" in b.instant("how's the job going?").text.lower()
    assert b.instant("how's the Aqaba trip going?").details == {"local": "helpers"}
    assert b.instant("pause the racket table").text == "Paused the racket table, sir. Say carry on with the job when I should."
    assert b.instant("carry on with the racket table").text.startswith("Carrying on with the racket table")
    assert "Which one" in b.instant("skip that step").text or e.jobs[0]["state"] == "waiting"
    assert b.instant("tell the Aqaba trip to look at Petra too").text == "I've passed that on to the trip to Aqaba, sir."


# ---------- one yes at a time ----------
def letter(id, to, text):
    return {"id": id, "state": "kept", "subject": f"About {to}", "text": text, "files": [], "whom": {"kind": "email", "key": f"{to.lower()}@home.example", "name": to, "to": [f"{to.lower()}@home.example", to]}}


@pytest.fixture
def waiting(tmp_path, monkeypatch):
    """Two jobs are done, with three emails between them that wait for a yes."""
    monkeypatch.setattr(errands_module, "NEXT_AFTER", -1)
    e, brain = begin(tmp_path)
    for plan, tray in ((TABLE, [letter("a", "Dad", "The table."), letter("b", "Omar", "Which racket?")]), (TRIP, [letter("c", "Lina", "The trip.")])):
        job = e.made(plan["title"], plan)
        job.update(state="done", tray=tray, ended=e.now().isoformat())
        for p in job["parts"]:
            p.update(state="done", checked=True)
        e.jobs.append(job)
    e.runner.outlook.sent_since = lambda *a: None
    return e


def test_each_message_gets_a_yes_of_its_own(waiting):
    e, r = waiting, waiting.runner
    e.tell()
    assert "The email to Dad" in e.said[0] and "Omar" not in e.said[0] and "Lina" not in e.said[0]
    r.answer_pending("yes")
    assert [m[0] for m in r.outlook.sent] == ["dad@home.example"]
    r.answer_pending("yes")
    assert len(r.outlook.sent) == 1  # said twice: nothing more goes
    e.tell()
    assert e.said[1].startswith("There's another one, sir. From the racket table: The email to Omar")
    r.answer_pending("no")
    e.tell()
    assert "From the trip to Aqaba: The email to Lina" in e.said[2]
    r.answer_pending("yes")
    assert [m[0] for m in r.outlook.sent] == ["dad@home.example", "lina@home.example"]
    assert [t["state"] for j in e.jobs for t in j["tray"]] == ["sent", "left", "sent"]


def test_a_job_is_told_with_its_own_message(waiting):
    e = waiting
    e.jobs[0]["told"] = True
    e.tell()
    assert "the trip to Aqaba, sir. The email to Lina" in e.said[0] and "Dad" not in e.said[0]


def test_the_next_one_waits_until_the_first_is_answered(waiting):
    e = waiting
    e.tell()
    first = e.runner.pending
    e.tell()  # the other job, whose message isn't asked about as well
    assert e.runner.pending is first and "Lina" not in "".join(e.said[1:]).partition("Shall I")[2]
    assert "Shall I send it?" not in e.said[-1] or len(e.said) == 1


def asks(e, id, q, title=ESSAY["title"], **more):
    job = e.made(title, {**ESSAY, "title": title})
    job["state"] = "asking"
    job["questions"].append({"id": id, "q": q, "a": None, "at": e.now().isoformat(), **more})
    job["parts"][0].update(state="waiting", question=id)
    e.jobs.insert(0, job)
    return job


def test_a_yes_to_one_jobs_question_never_sends_anothers_message(waiting):
    e, r = waiting, waiting.runner
    job = asks(e, "q1", "Shall I use the 2025 figures as well?")
    e.tell()
    e.tell()
    assert len(e.said) == 1 and "2025" in e.said[0] and r.pending is None
    assert e.answers("yes") and job["questions"][0]["a"] == "yes" and not r.outlook.sent
    e.tell()
    assert "The email to Dad" in e.said[1] and r.pending


def test_what_is_for_a_finished_job_is_no_answer_to_anothers_question(waiting):
    """Seen in a real try: "tell the club comparison job to..." came just after that one was done, and went to the job that was asking."""
    from jarvis.helpers import Helpers
    from jarvis.threads import Threads

    e = waiting
    job = asks(e, "q1", "How many days a week can you train?")
    b = SimpleNamespace(errands=e, room=None, missions=None)
    b.helpers = Helpers(b)
    said = Threads(b).handle("Tell the racket table job to say which one is lightest.")
    assert "I've finished the racket table already" in shown(said) and job["questions"][0]["a"] is None and not job["news"]
    assert Threads(b).handle("tell Omar to say which one is lightest") is None


def test_where_what_a_job_made_is(waiting, tmp_path):
    """Seen in a real try: "where's the IA?" searched all their files, seconds after the job had made one."""
    from jarvis.helpers import Helpers
    from jarvis.threads import Threads

    e = waiting
    made = tmp_path / "Table.docx"
    made.write_text("x")
    e.jobs[0]["files"] = [str(made)]
    b = SimpleNamespace(errands=e, room=None, missions=None)
    b.helpers = Helpers(b)
    for said in ("Where's the racket table?", "where is my table", "where did you put the racket table"):
        assert "Table.docx" in shown(Threads(b).handle(said))
    for said in ("where's the trip to Aqaba", "where is Omar", "where's the car", "where is Aqaba"):  # that one made no file
        assert Threads(b).handle(said) is None


def test_from_the_phone_the_last_question_is_answered(waiting):
    e = waiting
    new = asks(e, "q2", "Which week?", "the trip to Petra", phoned=e.now().isoformat())
    old = asks(e, "q1", "Shall I use the 2025 figures?", phoned=(e.now() - timedelta(minutes=9)).isoformat())
    assert "Which week?" in e.answers("the second one", on_phone=True)
    assert new["questions"][0]["a"] and old["questions"][0]["a"] is None


def test_what_waits_is_counted_and_named(waiting):
    said = waiting.waiting_for_yes()
    assert said.startswith("3 messages wait for your yes, sir. From the racket table: The email to Dad")


def test_a_question_that_was_not_said_aloud_takes_no_yes(waiting):
    e, r = waiting, waiting.runner
    e.announce = lambda text, card=None, final=None: False  # a game, or a shared screen
    e.tell()
    assert r.pending is None and r.answer_pending("yes") is None and not r.outlook.sent
    assert "The email to Dad" in e.waiting_for_yes() and r.answer_pending("yes") and len(r.outlook.sent) == 1


def test_nothing_is_asked_while_he_is_busy_with_a_request(waiting):
    e, r = waiting, waiting.runner
    r._ask("Shall I close Word?", lambda: "Closed.")
    mine = r.pending
    e.tell()
    assert not e.said and r.pending is mine and not e.jobs[0]["told"]  # theirs is still open
    r.answer_pending("no")
    e.tell()
    assert "The email to Dad" in e.said[0] and r.pending


def test_a_yes_said_before_the_question_is_not_an_answer_to_it(waiting):
    e, r = waiting, waiting.runner
    r.came = time.time()
    e.tell()
    assert "The email to Dad" in r.answer_pending("yes") and not r.outlook.sent and "The email to Dad" in r.answer_pending("send it")
    r.came = time.time() + 1
    assert r.answer_pending("yes") and len(r.outlook.sent) == 1


@pytest.mark.parametrize("does", ["stop", "pause", "change", "skip"])
def test_what_was_asked_is_off_when_its_job_is_stopped_or_changed(waiting, does):
    e, r = waiting, waiting.runner
    job = e.jobs[0]
    job.update(state="asking", leave=True)
    job["parts"][2]["state"] = "todo"
    e.waiting_for_yes()
    assert "Dad" in r.pending.question
    e._go = lambda: None
    {"stop": lambda: e.stop(job), "pause": lambda: e.pause(job), "change": lambda: e.change(job, "not to Dad"), "skip": lambda: e.skip(job, "step 3")}[does]()
    assert r.answer_pending("yes") is None and "haven't sent it" in r.answer_pending("send it") and not r.outlook.sent and not getattr(r.outlook, "has_draft", False)
    assert job["leave"] is (does == "pause") or does == "stop"


def test_one_that_is_to_be_worded_otherwise_is_not_offered_again(waiting):
    e, r = waiting, waiting.runner
    e.tell()
    r.about = "x"
    assert r.answer_pending("make it shorter") is None and e.jobs[0]["tray"][0]["state"] == "left"


def test_nothing_goes_once_the_job_was_stopped_or_changed_during_the_second_look(two):
    e = two[0]
    job, sent = e.jobs[1], []
    e.post.whom = lambda kind, to: {"kind": kind, "key": "dad@home.example", "name": "Dad", "to": ["dad@home.example", "Dad"]}
    e.post.send = lambda *a: sent.append(a) or "sent"
    job.update(leave=True, grants=[{"id": "g", "kind": "email", "asked": "dad", "whom": e.post.whom("email", "dad"), "used": False}])
    mail = {"kind": "email", "to": "dad", "subject": "Plan", "text": "Here it is."}
    e._looks_wrong = lambda item: bool(e.change(job, "not to Dad")) and False
    assert "once the user says yes" in e._send(job, mail) and not sent and job["tray"]
    job.update(leave=True, grants=[{**job["grants"][0], "used": False}])
    e._looks_wrong = lambda item: bool(e.stop(job)) and False
    with pytest.raises(ActionError, match="stopped"):
        e._send(job, {**mail, "text": "Another."})
    assert not sent and not job["sent"]


@pytest.mark.parametrize("said", ["tell Ms Haddad that I'll be late", "ask Ms Haddad to move the meeting", "how is Ms Haddad", "any news from Ms Haddad", "stop after this one", "finish with this one", "skip that part", "skip the boring part", "leave out the last part"])
def test_what_is_not_about_a_job(tmp_path, said):
    e, brain = begin(tmp_path, {**TRIP, "title": "Email to Ms Haddad"})
    until(lambda: e.jobs[0]["parts"][0]["state"] == "doing")
    assert brain.threads.handle(said) is None and [p["state"] for p in e.jobs[0]["parts"]] == ["doing", "todo", "todo"]
    e.claude.free.set()
    e.close()


@pytest.mark.parametrize("said,told", [("tell the racket table not to email dad please", "not to email dad"), ("Tell the racket table job not to send it to Dad for now.", "not to send it to Dad")])
def test_what_it_is_told_is_whole(two, said, told):
    e, brain = two
    assert brain.threads.handle(said) and f"about the job: {told}" in e.jobs[0]["news"][0]


def test_a_no_is_for_the_question_asked_last(two):
    e, brain = two
    brain.threads.handle("stop the job")
    assert brain.threads.asking
    assert brain.threads.handle("no", open_question=True) is None and brain.threads.handle("cancel the racket table", open_question=True) is None and len(e.jobs) == 2


def test_carrying_on_with_one_that_is_at_work_changes_nothing(two):
    e, brain = two
    assert "0 of 3 parts of the racket table done" in brain.threads.handle("carry on with the racket table") and e.jobs[0]["state"] == "running"


def test_a_job_cannot_put_a_question_in_the_place_of_the_users(two):
    e, r = two[0], two[0].runner
    r._ask("Shall I close Word?", lambda: "Closed.")
    with r.for_a_job(), pytest.raises(ActionError, match="user's own yes"):
        r._ask("Shall I add it anyway?", lambda: "Added.")
    assert r.pending.question == "Shall I close Word?"
    r._ask("Shall I close Excel?", lambda: "Closed.")
    assert r.pending.question == "Shall I close Excel?"


# ---------- its page ----------
@pytest.fixture
def paged(two, monkeypatch):
    from jarvis import thread_page
    from jarvis.hud import EventBus
    from jarvis.hud.stage import Stage

    monkeypatch.setattr(thread_page, "DRAWN", 0)
    e, brain = two
    stage = Stage(EventBus())
    return e, brain, stage, thread_page.ThreadPage(e, lambda: stage)


def test_showing_one_by_name(paged):
    e, brain, stage, _ = paged
    assert brain.threads.handle("show me the Aqaba trip") == "The trip to Aqaba, sir."
    card = stage.card
    assert card["kind"] == "thread" and card["private"] and "card" in stage.open and card["thread"]["status"] == "Working" and card["thread"]["now"] == "Find hotels"
    assert [s["state"] for s in card["thread"]["steps"]] == ["doing", "todo", "todo"]
    assert "Which one shall I show you" in brain.threads.ask("show", brain.threads.rows())
    assert brain.threads.handle("open Spotify") is None and brain.threads.handle("show me the weather") is None


def test_the_page_follows_the_job(paged):
    e, brain, stage, _ = paged
    brain.threads.handle("open the Aqaba trip")
    tools = next(t for prompt, t in e.claude.doors if "Aqaba" in prompt)
    tools("progress", part=1, state="done", note="Three hotels near the beach")
    until(lambda: stage.card["thread"]["steps"][0]["state"] == "done")
    until(lambda: stage.card["thread"]["log"] and stage.card["thread"]["log"][0]["what"] == "Three hotels near the beach")
    brain.threads.handle("tell the Aqaba trip to look at Petra too")
    until(lambda: stage.card["thread"]["log"][0]["yours"])
    assert "Petra" in stage.card["thread"]["log"][0]["what"]
    stage.hide("card")
    tools("progress", part=2, state="doing")
    until(lambda: stage.cards[-1]["thread"]["steps"][1]["state"] == "doing")
    assert "card" not in stage.open  # one that was closed stays closed


def test_a_stopped_job_has_no_page(paged):
    e, brain, stage, _ = paged
    brain.threads.handle("show me the racket table")
    brain.threads.handle("stop the racket table")
    until(lambda: not stage.cards)
    assert "card" not in stage.open


def test_what_is_pressed_on_the_page(paged):
    e, brain, stage, page = paged
    table, trip = e.jobs
    lights = {r["title"]: r["id"] for r in brain.helpers.snapshot()}
    assert page.from_page({"do": "show", "id": lights["the racket table"]})["ok"] and stage.card["thread"]["id"] == table["id"]
    assert not page.from_page({"do": "show", "id": "0" * 32})["ok"] and not page.from_page({"do": "show"})["ok"]
    assert page.from_page({"do": "say", "id": table["id"], "text": " only cheap ones "})["ok"] and "only cheap ones" in table["log"][-1]["what"]
    assert not page.from_page({"do": "say", "id": table["id"], "text": "  "})["ok"]
    assert not page.from_page({"do": "stop", "id": table["id"]})["ok"] and table in e.jobs  # it has to be pressed twice
    assert page.from_page({"do": "pause", "id": table["id"]})["ok"] and table["state"] == "paused"
    assert page.from_page({"do": "stop", "id": table["id"], "confirmed": True})["ok"] and e.jobs == [trip] and trip["state"] == "running"
    assert not page.from_page({"do": "say", "id": table["id"], "text": "hello"})["ok"]


def test_an_answer_typed_on_the_page_is_for_that_question(paged):
    e, brain, stage, page = paged
    tools = next(t for prompt, t in e.claude.doors if "Aqaba" in prompt)
    trip = e.jobs[1]
    tools("ask_user", part=2, question="How many nights?")
    page.show(trip)
    q = stage.card["thread"]["question"]
    assert q["q"] == "How many nights?"
    assert page.from_page({"do": "say", "id": trip["id"], "text": "Two", "question": q["id"]})["ok"] and trip["questions"][0]["a"] == "Two"
    late = page.from_page({"do": "say", "id": trip["id"], "text": "Three", "question": q["id"]})
    assert late == {"ok": False, "said": "That question has been answered already."} and trip["questions"][0]["a"] == "Two"


def test_files_are_opened_but_programs_only_shown_in_their_folder(paged, tmp_path):
    e, brain, stage, page = paged
    opened, job = [], e.jobs[0]
    e.opener = opened.append
    for name in ("table.docx", "run.exe"):
        (tmp_path / name).write_text("x")
    job["files"] = [str(tmp_path / "table.docx"), str(tmp_path / "run.exe"), str(tmp_path / "gone.docx")]
    assert [page.from_page({"do": "open", "id": job["id"], "n": n})["ok"] for n in (0, 1, 2, 3, -1, True)] == [True, True, False, False, False, False]
    assert opened == [str(tmp_path / "table.docx"), str(tmp_path)]
    assert page.picture(job)["files"] == ["table.docx", "run.exe"]  # names, never where they are, and only what is there


def test_a_finished_one_can_be_seen_and_what_it_made_opened(paged, tmp_path):
    e, brain, stage, _ = paged
    e.claude.free.set()
    until(lambda: all(j["state"] == "done" for j in e.jobs))
    (tmp_path / "plan.docx").write_text("x")
    opened, trip = [], next(j for j in e.jobs if "Aqaba" in j["title"])
    e.opener, trip["files"] = opened.append, [str(tmp_path / "plan.docx")]
    assert brain.threads.handle("show me the Aqaba trip") == "The trip to Aqaba, sir." and stage.card["thread"]["state"] == "done"
    assert "Here it is" in brain.threads.handle("open the Aqaba trip") and opened == [str(tmp_path / "plan.docx")]


def test_nothing_goes_up_for_somebody_on_the_phone_or_while_the_screen_is_shared(paged):
    e, brain, stage, _ = paged
    brain.away_speaker = object()
    assert "0 of 3 parts" in brain.threads.handle("show me the Aqaba trip") and not stage.cards
    brain.away_speaker = None
    stage.present("hello")
    brain.threads.handle("show me the Aqaba trip")
    assert not stage.cards


def test_the_page_reaches_the_job_through_his_window(paged):
    import json
    import urllib.error
    import urllib.request

    from jarvis.config import load_config
    from jarvis.hud import Hud

    e, brain, stage, page = paged
    hud = Hud(load_config(), port=0)
    url = hud.start()
    hud.brain = SimpleNamespace(errands=e, helpers=brain.helpers, guard=None, remote=None)

    def post(data, **headers):
        try:
            with urllib.request.urlopen(urllib.request.Request(url + "api/thread", data=json.dumps(data).encode(), headers={"Content-Type": "application/json", **headers})) as r:
                return json.loads(r.read())
        except urllib.error.HTTPError as err:
            return err.code
    try:
        sent = {"do": "say", "id": e.jobs[0]["id"], "text": "only red ones"}
        assert post(sent, Origin="https://elsewhere.example") == 403 and not any("red" in r["what"] for r in e.jobs[0].get("log", []))
        assert post(sent)["ok"] and "red" in e.jobs[0]["log"][-1]["what"]
        e.page = None
        assert post(sent) == {"ok": False}
    finally:
        hud.stop()


# ---------- only a yes to what was heard, and only once ----------
class Later:
    def __init__(self, r):
        self.r, self.kept = r, []

    def now(self):
        return datetime.now()

    def time(self, said):
        return None

    def add_email(self, at):
        self.kept.append(self.r.outlook.drafts[-1])
        self.r.outlook.has_draft = False
        return "It goes then."

    def went(self, *a):
        pass

    rewording = went


@pytest.fixture
def later(waiting):
    r = waiting.runner
    r.outlook.keep_for_later, r.later = (lambda: None), Later(r)
    return r.later


def test_one_that_is_to_go_later_goes_only_then(waiting, later):
    e, r = waiting, waiting.runner
    e.tell()
    assert r.answer_pending("send it at 11 pm") == "It goes then."
    assert len(later.kept) == 1 and e.jobs[0]["tray"][0]["state"] == "sent"
    assert "Dad" not in e.waiting_for_yes()


@pytest.mark.parametrize("does", ["stop", "change"])
def test_nor_does_it_go_later_once_the_job_was_stopped_or_changed(waiting, later, does):
    e, r = waiting, waiting.runner
    job = e.jobs[0]
    job.update(state="asking")
    job["parts"][2]["state"] = "todo"
    e.waiting_for_yes()
    e._go = lambda: None
    e.stop(job) if does == "stop" else e.change(job, "not to Dad")
    assert "stopped or changed" in r.answer_pending("send it at 11 pm") and not later.kept and not r.outlook.has_draft


@pytest.mark.parametrize("cut", [False, True])
def test_a_yes_while_the_account_is_still_being_said_is_none(waiting, cut):
    e, r = waiting, waiting.runner
    brain = SimpleNamespace(actions=r, history=[], cfg=SimpleNamespace(raw={}), log=SimpleNamespace(write=lambda *a, **kw: None))
    speaking, asked = threading.Event(), threading.Event()
    speaker = SimpleNamespace(last_interrupted=cut)

    def say():
        speaking.set()
        asked.wait(10)
    out = []

    def user():
        speaking.wait(10)
        at = time.time()
        asked.set()
        with jmain._busy:
            r.came = at + 60 * cut  # cut short, he is answered at once, and what he asked wasn't heard
            out.append(r.answer_pending("yes"))
    t = threading.Thread(target=user)
    t.start()
    with jmain._busy, jmain._heard_out(brain, speaker):
        e.waiting_for_yes()
        say()
        if cut:  # then something else is said to its end
            r.spoken(cut=True)
            speaker.last_interrupted = False
    t.join()
    assert out[0].startswith("I had only just asked") and not r.outlook.sent
    speaker.last_interrupted = False
    with jmain._heard_out(brain, speaker):
        pass
    r.came = time.time() + 1
    r.answer_pending("yes")
    assert len(r.outlook.sent) == 1


def test_a_no_to_which_one_is_no_answer_about_an_email(waiting):
    e, r = waiting, waiting.runner
    threads, said = e.brain.threads, []
    rows = [{"id": "h1", "kind": "errand", "state": "running", "title": "A"}, {"id": "h2", "kind": "errand", "state": "running", "title": "B"}]
    threads.titles = lambda rows: [x["title"] for x in rows]

    def announce(text, card=None, final=None, **kw):  # it waited for the request in which he asks "Which one?"
        threads.ask("stop", rows)
        said.append(final())
        return True
    e.announce = announce
    e.tell()
    assert threads.asking and "Shall I send" not in (said[0] or "") and not r.awaiting()


def test_an_email_left_open_is_sent_as_the_jobs_own(waiting):
    e, r = waiting, waiting.runner
    ol = r.outlook
    ol.open_draft = lambda: dict(zip(("to", "subject", "body"), ol.drafts[-1])) if ol.has_draft else None
    e.waiting_for_yes()
    r.pending = None  # something else was asked in between
    kind, question = r._send_open()
    assert kind == "ask" and "The email to Dad" in question
    r.came = time.time() + 1
    r.answer_pending("yes")
    assert len(ol.sent) == 1 and e.jobs[0]["tray"][0]["state"] == "sent"
    assert "Dad" not in e.waiting_for_yes()


class Again(Claude):
    """A go whose message is still being looked over when it is stopped, and the one after it."""

    def __init__(self):
        super().__init__()
        self.n, self.looking, self.let, self.second, self.out = 0, threading.Event(), threading.Event(), threading.Event(), {}

    def work(self, prompt, *, on_start=None, **kw):
        from test_errands import Tools

        if not kw.get("session"):
            return ok(1, 2, 3)
        self.n += 1
        t, stopped = Tools(kw["servers"]["jarvis"]["url"], kw["env"]["JARVIS_ERRAND_KEY"]), threading.Event()
        on_start(stopped.set)

        def send(which):
            self.out[which] = t("send", kind="email", to="dad", subject="Rackets", text=f"Hi Dad, the {which} wording.")
        if self.n == 1:
            t("progress", part=3, state="doing")
            self.old = threading.Thread(target=send, args=("first",), daemon=True)
            self.old.start()
            stopped.wait(10)
            raise CodexError("stopped", "other")
        self.second.set()
        self.old.join(10)
        send("second")
        for n in (1, 2, 3):
            t("progress", part=n, state="done", note="fine")
        return ANSWER


def test_what_an_earlier_go_still_had_in_hand_does_not_go(tmp_path):
    c = Again()
    e = errands(tmp_path, c)

    def looks(item):
        if "first" in item["text"]:
            c.looking.set()
            c.let.wait(10)
        return False
    e._looks_wrong = looks
    e.act("start", "find three rackets, make a table and email it to my dad")
    e.runner.answer_pending("yes")
    job = e.jobs[0]
    assert c.looking.wait(10)
    e.pause(job)
    until(lambda: id(job) not in e._stops)
    e.carry_on(job)
    assert c.second.wait(10)
    c.let.set()
    until(lambda: job["state"] == "done")
    e.close()
    assert ["second" in m["body"] for m in e.runner.outlook.sent] == [True] and not job["tray"]


def test_a_missing_job_name_never_stops_the_only_other_job(two):
    e, brain = two
    brain.threads.handle("stop the racket table")
    assert len(e.jobs) == 1
    brain.threads.handle("stop working on the racket table after this step")
    assert [p["state"] for p in e.jobs[0]["parts"]] == ["doing", "todo", "todo"]


def test_a_thread_file_button_never_opens_the_next_file(paged, tmp_path):
    e, brain, stage, page = paged
    opened, job = [], e.jobs[0]
    e.opener = opened.append
    a, b = tmp_path / "First.docx", tmp_path / "Second.docx"
    for f in (a, b):
        f.write_text("test")
    job["files"] = [str(a), str(b)]
    page.show(job)
    a.rename(tmp_path / "Moved.docx")
    assert not page.from_page({"id": job["id"], "do": "open", "n": 0})["ok"]
    assert not opened


def _thread_input(actions):
    import subprocess
    from pathlib import Path

    script = Path("jarvis/hud/static/thread.js").read_text(encoding="utf-8")
    probe = """
const esc = String, DEMO = false, document = {}, handlers = {}, field = {value: "", closest: () => true, matches: () => true};
const body = {querySelector: () => field, addEventListener: (key, f) => (handlers[key] ||= []).push(f)};
function draw(id) {
  const thread = {id:"job", question:{id, q:"Approve?"}, steps:[], waiting:[], files:[], log:[]};
  Thread.card({thread}).after(body);
  return field.value;
}
function type(text) { field.value = text; handlers.input.forEach(f => f({target:field})); }
draw("one");
type("yes");
""" + actions
    got = subprocess.run(["node", "-e", script + probe], check=True, timeout=10, text=True, capture_output=True)
    return got.stdout.strip()


def test_thread_input_follows_the_question():
    assert _thread_input('console.log(JSON.stringify([draw("one"), draw("two")]));') == "[\"yes\",\"\"]"


def test_thread_reply_acknowledgement_preserves_new_typing():
    result = _thread_input("""
function post() { return Promise.resolve({json: async () => ({ok:true})}); }
function drawPanel() { console.log(draw("one")); }
handlers.submit[0]({target:{closest:()=>true, dataset:{question:"one"}}, preventDefault(){}});
type("Another thought");
""")
    assert result == "Another thought"
