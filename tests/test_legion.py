"""The Iron Legion (legion.py): what sends it, how a job is split, flown and joined, what it costs and how it is stopped.
Claude is a stand-in throughout."""
import json
import threading
import time
from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest

from jarvis.claude_backend import ClaudeError
from jarvis.helpers import Helpers
from jarvis.legion import PLAN, Legion, cited, gathered, understand

NOW = datetime(2026, 12, 26, 14)
NAMES = ("Rome", "Athens", "Istanbul")


def found(name):
    return {"title": name, "answer": f"{name} is fine.", "report": f"{name} costs 90 [1] and is warm [2].",
            "sources": [{"title": "Shared", "url": "https://all.example/"}, {"title": f"{name} only", "url": f"https://{name.lower()}.example/prices"}]}


def looked_up(name):
    """What Claude Code reports of a search and a page."""
    links = f"https://all.example https://{name.lower()}.example/prices"
    return [{"type": "assistant", "message": {"content": [{"type": "tool_use", "id": "a", "name": "WebSearch"}, {"type": "tool_use", "id": "b", "name": "WebFetch"}]}},
            {"type": "user", "message": {"content": [{"type": "tool_result", "content": links}]}}]


class Claude:
    """Splits into NAMES, joins, and looks into each piece until it is let go."""

    def __init__(self, names=NAMES, wait=False, errors=None, left=""):
        self.names, self.left, self.errors, self.tasks, self.joins, self.splits = names, left, dict(errors or {}), [], [], []
        self.go, self.stopped, self.out = threading.Event(), [], threading.Semaphore(0)
        if not wait:
            self.go.set()

    def think(self, prompt, schema):
        if schema is PLAN:
            self.splits.append(prompt)
            return {"title": "Five days", "pieces": [{"name": n, "task": f"Price five days in {n}."} for n in self.names], "left": self.left}
        self.joins.append(prompt)
        return {"title": "Five days in October", "answer": "Athens is your best bet. It is cheapest.", "report": "**Athens** wins [3], as all say [1]."}

    def ask(self, prompt, on_message, on_start):
        name = next(n for n in self.names if f"in {n}." in prompt.splitlines()[0])
        gone = threading.Event()
        self.tasks.append((name, prompt))
        on_start(lambda: (self.stopped.append(name), gone.set()))
        for m in looked_up(name):
            on_message(m)
        self.out.release()
        while not self.go.is_set() and not gone.wait(0.005):
            pass
        if gone.is_set():
            raise ClaudeError("Claude Code stopped")
        if name in self.errors:
            raise self.errors.pop(name)
        return found(name)

    def wait_for(self, n):
        for _ in range(n):
            assert self.out.acquire(timeout=5)


@pytest.fixture
def make(tmp_path):
    def build(claude=None, **kw):
        claude = claude or Claude()
        kw.setdefault("now", lambda: NOW)
        it = Legion(claude.ask, claude.think, path=tmp_path / "legion.json", folder=tmp_path / "reports", opener=lambda f: None, **kw)
        it.claude = claude
        return it
    return build


def settle(it):
    for _ in range(1000):
        if not it._worker:
            return
        time.sleep(0.005)
    raise AssertionError("still going")


@pytest.mark.parametrize("said, meant", [
    ("Send the legion", ("start", "")), ("Jarvis, send the legion to find a gaming PC under 700 dinars", ("start", "find a gaming PC under 700 dinars")),
    ("send in the iron legion on that", ("start", "that")), ("Find me a good laptop under 500, and send the legion", ("start", "Find me a good laptop under 500")),
    ("have the legion compare Rome and Athens", ("start", "compare Rome and Athens")), ("legion, find me three padel rackets", ("start", "find me three padel rackets")),
    ("split planning my trip to Rome among a few small Jarvises", ("start", "planning my trip to Rome")), ("send the legion again", ("again", "")),
    ("call off the legion", ("stop", "")), ("bring the legion home", ("stop", "")), ("recall Mark 2", ("recall", "2")), ("call back mark two", ("recall", "2")),
    ("how's the legion doing?", ("status", "")), ("what did the legion find?", ("status", "")), ("open the legion's report", ("open", ""))])
def test_what_is_meant(said, meant):
    assert understand(said) == meant


@pytest.mark.parametrize("said", ["launch Legion", "open Legion", "compare my laptop with the Legion", "get the legion for 900", "send the legion to Omar", "message Omar: hey, send the legion",
                                  "remind me to send the legion at 6", "play I am Legion", "what is the iron legion?", "send Omar the legion video", "tell Omar to stand down", "stop", "send it", "Legion Go vs Steam Deck", "legion see you later", "put the legion on hold"])
def test_what_is_not(said):
    assert understand(said) is None


def test_one_answer_comes_back(make):
    it = make()
    assert it.handle("send the legion to compare five days in Rome, Athens and Istanbul") == "Sending the legion, sir. They'll be back with one answer in a few minutes."
    settle(it)
    job = it.jobs[0]
    assert job["state"] == "done" and sorted(n for n, _ in it.claude.tasks) == sorted(NAMES) and len(it.claude.joins) == 1
    assert job["report"] == "**Athens** wins [1], as all say [2]." and [(s["title"], s["url"]) for s in job["sources"]] == [("Athens only", "https://athens.example/prices"), ("Shared", "https://all.example/")]
    assert job["searches"] == 3 and job["pages"] == 3 and not any("found" in p for p in job["pieces"]) and "talk" not in job
    said = []
    it.announce = lambda text, card=None: said.append((text, card))
    it.tell()
    assert said[0][0] == "The legion's back, sir. Athens is your best bet. It is cheapest. Say open the legion's report for the rest."
    assert said[0][1]["title"] == "Five days in October"
    assert it.handle("open the report").startswith("Here's the report")
    assert it.to_read("read me the legion's report").parts == [("", job["report"])] and it.to_read("read me the report") is None


def test_they_are_out_together_and_know_only_their_own_piece(make):
    it = make(Claude(wait=True), where=lambda: "Amman, Jordan", recent=lambda: [("my sister Zq is ill", "Sorry to hear it")], spoke_at=time.time)
    it.handle("send the legion to compare them")
    it.claude.wait_for(3)  # all three before any is back
    assert "Zq" in it.claude.splits[0]
    for name, prompt in it.claude.tasks:
        assert "Zq" not in prompt and "compare them" not in prompt and "Amman" in prompt and prompt.startswith(f"Do this one piece of a bigger job: Price five days in {name}.")
    assert "3 still out, sir: Mark 1 on Rome, Mark 2 on Athens and Mark 3 on Istanbul." in it.status()
    it.claude.go.set()
    settle(it)


def test_a_plain_question_takes_one_and_no_joining(make):
    it = make(Claude(names=("Rome",)))
    it.start("what does Rome cost")
    settle(it)
    assert it.jobs[0]["answer"] == "Rome is fine." and not it.claude.joins and len(it.jobs[0]["sources"]) == 2


def test_never_more_than_were_allowed(make):
    it = make(Claude(names=[f"Place{c}" for c in "abcdefgh"]), pieces=9)
    it.start("compare eight places")
    settle(it)
    assert len(it.claude.tasks) == 6


def test_called_off(make):
    it = make(Claude(wait=True))
    it.start("compare them")
    it.claude.wait_for(3)
    assert it.handle("call off the legion") == "I've called them off, sir."
    settle(it)
    assert sorted(it.claude.stopped) == sorted(NAMES) and not it.jobs and not it.claude.joins
    assert it.handle("stand down") is None  # they are in, so it is about something else
    assert it.handle("stop Legion") is None and it.handle("stop the legion") == "The legion isn't out, sir."


def test_stand_down_is_only_for_them_when_they_were_just_spoken_of(make):
    talk = [("play some music", "Playing.")]
    it = make(Claude(wait=True), recent=lambda: talk)
    it.start("compare the cities")
    it.claude.wait_for(3)
    assert it.handle("stand down") is None and len(it.jobs) == 1
    talk.append(("how's the legion doing", "3 still out, sir."))
    assert it.handle("stand down") == "I've called them off, sir."
    settle(it)


def test_what_was_said_before_goes_only_where_it_is_needed(make):
    it = make(recent=lambda: [("my sister Zq is ill", "Sorry to hear it")], spoke_at=time.time)
    it.handle("send the legion to compare Rome and Athens in October")
    settle(it)
    assert "Zq" not in it.claude.splits[0]


def test_a_failed_joining_sends_nobody_out_again(make):
    it = make()
    think, it.think = it.think, lambda prompt, schema: it.claude.think(prompt, schema) if schema is PLAN else (_ for _ in ()).throw(ClaudeError("slow", "timeout"))
    it.start("compare the cities")
    settle(it)
    assert it.jobs[0]["state"] == "failed"
    it.think = think
    it.claude.tasks.clear()
    assert "with what they had already" in it.handle("send the legion again")
    settle(it)
    assert it.jobs[0]["state"] == "done" and not it.claude.tasks and len(it.claude.splits) == 1


def test_a_trip_called_off_counts_too(make):
    it = make(per_day=1)
    it.start("compare the cities")
    it.cancel()
    settle(it)
    assert "been out once today" in it.start("compare the hotels")


def test_one_is_recalled_and_the_rest_go_on(make):
    it = make(Claude(wait=True))
    it.start("compare them")
    it.claude.wait_for(3)
    assert it.handle("recall Mark 2") == "Mark 2 is coming back, sir."
    assert it.handle("recall Mark 2") == "Mark 2 isn't out, sir."
    assert it.claude.stopped == ["Athens"]
    it.claude.go.set()
    settle(it)
    assert "Athens" in it.claude.joins[0].split("say what is missing:")[1].splitlines()[0]
    assert "I've nothing on Athens, though." in it.status()


def test_all_recalled_one_by_one(make):
    it = make(Claude(wait=True))
    it.start("compare them")
    it.claude.wait_for(3)
    said = [it.recall(n) for n in (1, 2, 3)]
    settle(it)
    assert said[2].endswith("there'll be no answer.") and not it.jobs and not it.claude.joins


def test_one_that_fails_is_missed_not_fatal(make):
    it = make(Claude(errors={"Rome": ClaudeError("slow", "timeout")}))
    it.start("compare them")
    settle(it)
    assert it.jobs[0]["state"] == "done" and "I've nothing on Rome, though." in it.status()


def test_all_that_fail(make):
    it = make(Claude(errors={n: ClaudeError("slow", "timeout") for n in NAMES}))
    it.start("compare them")
    settle(it)
    assert it.status() == "The legion came back empty-handed on compare them, sir: it took longer than 8 minutes. Say send the legion again if you'd like another go."
    assert it.handle("send the legion again").startswith("Sending the legion")
    settle(it)
    assert it.jobs[0]["state"] == "done"


def test_a_used_up_plan_costs_nobody_a_second_trip(make):
    it = make(Claude(errors={"Rome": ClaudeError("limit", "limit")}))
    it.start("compare them")
    settle(it)
    assert it.jobs[0]["state"] == "waiting" and it.jobs[0]["put_off"] == "limit" and "goes back out" in it.status()
    it.claude.tasks.clear()
    assert it.handle("send the legion again").startswith("Sending them back out")
    settle(it)
    assert [n for n, _ in it.claude.tasks] == ["Rome"] and it.jobs[0]["state"] == "done" and len(it.claude.splits) == 1


def test_closed_in_the_middle_and_back(make, tmp_path):
    it = make(Claude(wait=True))
    it.start("compare them")
    it.claude.wait_for(3)
    it.close()
    settle(it)
    kept = json.loads((tmp_path / "legion.json").read_text(encoding="utf-8"))
    kept[0]["pieces"][0].update(state="done", found={k: v for k, v in found("Rome").items() if k != "title"})
    (tmp_path / "legion.json").write_text(json.dumps(kept), encoding="utf-8")
    again = make()
    again.resume()
    settle(again)
    assert again.jobs[0]["state"] == "done" and sorted(n for n, _ in again.claude.tasks) == ["Athens", "Istanbul"] and not again.claude.splits


def test_he_asks_before_a_big_bite_of_the_plan(make):
    it = make(used=lambda: 80.0)
    assert it.handle("send the legion to compare them all") == "80 percent of your Claude allowance is used already, and the legion takes a good bite of it, sir. Shall I send them anyway?"
    assert not it.jobs and it.handle("no") is None and it.handle("yes") is None  # the question is over
    it.handle("send the legion to compare them all")
    assert it.handle("yes, go ahead").startswith("Sending the legion")
    settle(it)


def test_and_after_a_few_trips_a_day(make):
    it = make(per_day=1)
    it.start("compare them")
    settle(it)
    assert it.start("something else entirely").startswith("The legion has been out once today")


def test_what_for(make):
    it = make(recent=lambda: [("what's the best way to get to Petra from Amman", "By car.")], spoke_at=time.time)
    assert it.handle("send the legion") == "They're ready, sir. What shall I send them to do?" and it.waiting
    assert it.handle("never mind") == "Very good, sir. They'll stay in." and not it.waiting
    it.handle("send the legion")
    assert it.handle("open Spotify please") is None and not it.jobs and not it.waiting
    it.handle("send the legion")
    assert it.handle("compare three cities for October").startswith("Sending") and it.jobs[0]["topic"] == "compare three cities for October"
    settle(it)
    it.handle("send the legion on that")
    assert it.jobs[1]["topic"] == "what's the best way to get to Petra from Amman"
    settle(it)


def test_what_none_of_them_can_do(make):
    it = make(Claude(names=(), left="They can't send messages."))
    it.start("text everyone")
    settle(it)
    assert it.status() == "That's nothing for the legion, sir. They can't send messages."
    it = make(Claude(left="I haven't bought it."))
    it.jobs.clear()
    it.start("find and buy it")
    settle(it)
    assert "I haven't bought it." in it.status()


def test_without_claude(make):
    it = make()
    it.ask = None
    assert "neither can look things up" in it.start("anything")


def test_sources_are_joined_and_only_real_ones_kept():
    pieces = [{"found": {"report": "a [1, 2] b [9]", "sources": [{"title": "x", "url": "https://a.com/1"}, {"title": "y", "url": "https://b.com"}]}},
              {"found": {"report": "c [1] d [2]", "sources": [{"title": "y", "url": "https://www.b.com/"}, {"title": "z", "url": ""}]}}]
    sources, reports = gathered(pieces)
    assert reports == ["a [1][2] b ", "c [2] d [3]"] and [s["title"] for s in sources] == ["x", "y", "z"]
    assert cited("z first [3], then [1]. [7]", sources) == ("z first [1], then [2]. ", [sources[2], sources[0]])


def test_on_the_display(make):
    it = make(Claude(wait=True))
    helpers = Helpers(SimpleNamespace(legion=it, deeds=None))
    told = []
    it.on_jobs = lambda: told.append(1)
    it.start("compare them")
    it.claude.wait_for(3)
    rows = helpers.snapshot()
    assert [(r["kind"], r["mark"], r["title"], r["detail"]) for r in rows] == [("legion", i + 1, n, "1 search · 1 page read") for i, n in enumerate(NAMES)] and told
    assert helpers.stop(rows[1]["id"], confirmed=True)
    for _ in range(200):
        if it.claude.stopped:
            break
        time.sleep(0.005)
    assert it.claude.stopped == ["Athens"] and [r["title"] for r in helpers.snapshot()] == ["Rome", "Istanbul"]
    it.claude.go.set()
    settle(it)
    rows = helpers.snapshot()
    assert [(r["mark"], r["state"]) for r in rows] == [(None, "done")]


def test_a_later_report_is_the_one_meant(make):
    it = make()
    it.start("compare them")
    settle(it)
    it.rival = lambda: SimpleNamespace(jobs=[{"state": "done", "ended": (NOW + timedelta(minutes=1)).isoformat()}])
    assert it.handle("open the report") is None and it.handle("open the legion's report")
