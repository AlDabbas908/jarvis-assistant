"""Longer jobs Claude does while Jarvis carries on: one at a time (WORKERS), the rest wait their turn, and he says how each one went at a
good moment. research.py looks things up on the web this way, skills.py runs the user's own Claude skills.

A job is a dict, kept in a file: "state" is waiting, running, done or failed ("asking" for a skill that needs an answer),
"told" whether the user has heard how it went.
"""
from __future__ import annotations

import json
import tempfile
import threading
import time
import uuid
from contextlib import nullcontext
from datetime import datetime, timedelta
from pathlib import Path

KEEP = 30  # finished ones remembered


class Background:
    NAME, NOUN = "background", "the background work"  # in the console, and in a sentence there
    WORKERS = 1                         # how many are done at the same time
    START: dict = {}                    # what a job begins with
    TO_SAY = ("done", "failed")         # states the user is to hear about

    SLOW_TELL = False                   # telling how it went waits for other programs, so the queue isn't held meanwhile
    PAUSES = ("limit",)                 # what is waited out rather than counted as a failure (see _put_off)

    budget = None  # optional plan pacing (usage.py)
    deeds = None
    did = staticmethod(lambda what, files: None)  # told of a job that is done, and the files it made (deeds.py), set by Brain
    held = staticmethod(lambda job: False)  # whether a job is for later, and not to be begun yet (one_job.py)
    hush = staticmethod(lambda job: False)  # and whether how it went waits for the morning
    went_wrong = staticmethod(lambda e: None)  # told of an error that ended a job (faults.py)
    on_jobs = staticmethod(lambda: None)  # the display can take another look at the queue (helpers.py)

    def __init__(self, *, path: Path | None, user: str, quiet_from, quiet_until, now=datetime.now, away=lambda: False, muted=lambda: False):
        from .headsup import _clock

        self.path, self.user, self.now, self.away, self.muted = path, user, now, away, muted
        self.quiet_from, self.quiet_until = _clock(quiet_from), _clock(quiet_until)
        self.hold = lambda: False       # true while the user has something else to answer, or would take this for part of it
        self.announce = None            # says something later, set by main: announce(text, card=...)
        self.resets = lambda: None      # when a used-up Claude plan can be used again (a time as time.time() gives it), set by Brain
        self.plan = lambda: "Claude"  # whose plan the next one uses, by name (services.Web)
        self.card: dict | None = None   # what goes with the last answer
        self.jobs: list[dict] = []      # oldest first
        self._reporting = set()         # results in a welcome being spoken
        self._stops: dict[int, object] = {}  # what stops each job a worker has in hand, by id(job): None until its Claude has started
        self._closing = False
        self._workers: set[threading.Thread] = set()
        self._lock = threading.RLock()
        try:
            saved = json.loads(path.read_text(encoding="utf-8")) if path and path.exists() else []
            self._loaded_count = len(saved) if isinstance(saved, list) else None
            self.jobs = [j for j in saved if isinstance(j, dict) and {"state", "asked"} <= set(j)]
        except (OSError, ValueError, TypeError, RecursionError):
            self._loaded_count = None

    def _keep_jobs(self, jobs: list[dict]):
        """Resume saves the queue straight away. Keep the original if any of it was unreadable."""
        self.jobs = jobs
        if self.path and self._loaded_count != len(jobs):
            try:
                aside = self.path.with_name(self.path.name + f".{uuid.uuid4().hex[:8]}.bad")
                with aside.open("xb") as out:
                    out.write(self.path.read_bytes())
            except OSError:
                self.path = None  # don't write over the only copy

    @staticmethod
    def _saved_job(job: dict, *words: str) -> bool:
        """Check the fields needed to restart a job before it can hold up the queue."""
        if job["state"] not in ("waiting", "running", "done", "failed") or type(job.get("tries")) is not int or type(job.get("told")) is not bool:
            return False
        if not all(isinstance(job.get(k), str) for k in words):
            return False
        try:
            return all(datetime.fromisoformat(job[k]).tzinfo is None for k in ("asked", "ended", "not_before") if k in job)
        except (TypeError, ValueError):
            return False

    def _do(self, job: dict):
        """The work itself. It leaves the job in its next state, or raises."""
        raise NotImplementedError

    def _failed(self, job: dict, e: Exception):
        raise NotImplementedError

    def _tell(self, job: dict) -> str:
        """How it went, which then counts as said."""
        raise NotImplementedError

    def _whose(self, job: dict) -> str:
        """Whose plan or sign-in it stopped at, by name."""
        return job.get("whose") or self.plan()

    def _because(self, job: dict) -> str:
        """Why the other plan doesn't take it over, for the middle of that sentence."""
        return ""

    def _subject(self, job: dict) -> str:
        """What a job is called in the middle of a sentence."""
        return "what you asked for"

    def resume(self):
        """After a restart: see to what was cut off."""

    def _age(self, job: dict) -> timedelta:
        return self.now() - datetime.fromisoformat(job.get("ended") or job["asked"])

    def busy(self) -> bool:
        with self._lock:
            return any(j["state"] == "running" or j["state"] == "waiting" and not self.held(j) for j in self.jobs) or any(w.is_alive() for w in self._workers)

    @property
    def _worker(self) -> threading.Thread | None:
        """One that is at work, if any is."""
        return next(iter(self._workers), None)

    def _go(self):
        with self._lock:
            self._workers = {w for w in self._workers if w.is_alive()}
            if len(self._workers) < self.WORKERS:
                worker = threading.Thread(target=self._work, name=self.NAME, daemon=True)
                self._workers.add(worker)
                worker.start()

    def _pick(self) -> dict | None:
        """The next job to begin. One that was paused and is wanted again waits until the worker that had it has let go of it."""
        return next((j for j in self.jobs if self._ready(j) and id(j) not in self._stops), None)

    def _work(self):
        while True:
            with self._lock:
                job = None if self._closing else self._pick()
                if not job:
                    self._workers.discard(threading.current_thread())
                    return
                job.update(state="running", tries=job["tries"] + 1, began=self.now().isoformat(timespec="seconds"), **self.START)
                for k in ("ended", "not_before", "put_off", "said_off"):
                    job.pop(k, None)
                self._stops[id(job)] = None
            try:
                self._save()
                with self._lock:
                    if self._pick():
                        self._go()
                self.budget.run(self, job) if self.budget else self._do(job)
            except Exception as e:
                job["whose"] = getattr(e, "service", "")
                try:
                    self.went_wrong(e)
                except Exception as odd:
                    print(f"[faults] {odd.__class__.__name__}: {odd}")
                self._failed(job, e)
            finally:
                with self._lock:
                    self._stops.pop(id(job), None)

    # ---------- waiting for a better time ----------
    def _ready(self, job: dict) -> bool:
        return job["state"] == "waiting" and not self.held(job) and (not job.get("not_before") or datetime.fromisoformat(job["not_before"]) <= self.now())

    def _put_off(self, job: dict, until: datetime, why: str):
        """Have it wait until then, and go on by itself. The time it has had so far doesn't count as a try."""
        with self._lock:
            job.update(state="waiting", not_before=until.isoformat(timespec="seconds"), put_off=why, tries=max(0, job.get("tries", 1) - 1))
            job.setdefault("said_off", False)
            self._save()

    def _wait_out(self, job: dict, e: Exception) -> bool:
        """Whether this only means that the plan is used up for now. The job is then kept until it starts again."""
        if getattr(e, "kind", "") not in self.PAUSES:
            return False
        at = self.resets()
        until = datetime.fromtimestamp(at) + timedelta(minutes=1) if at else self.now() + timedelta(minutes=30)
        self._put_off(job, max(until, self.now() + timedelta(minutes=2)), "limit")
        return True

    def _hurry(self, wanted=lambda job: True) -> dict | None:
        """Start the job that was put off now, as the user has asked for it again. None if there is none."""
        with self._lock:
            job = next((j for j in reversed(self.jobs) if j["state"] == "waiting" and j.get("not_before") and not self.held(j) and wanted(j)), None)
            if job:
                for k in ("not_before", "put_off", "said_off"):
                    job.pop(k, None)
                self._save()
                self._go()
            return job

    def _until(self, job: dict) -> str:
        """ "at 3:30 AM", for a job that has been put off."""
        from .later import say

        return say(datetime.fromisoformat(job["not_before"]), self.now())

    def _due(self):
        """Start whatever was put off until now."""
        with self._lock:
            if not self._closing and any(j.get("not_before") and self._ready(j) for j in self.jobs):
                self._go()

    def _stopper(self, job: dict):
        """For Claude to hand over the function that stops it."""
        def on_start(stop):
            with self._lock:
                gone = not any(j is job for j in self.jobs) or self._closing
                if not gone:
                    self._stops[id(job)] = stop
            if gone:  # cancelled while it was starting
                stop()
        return on_start

    def stop_job(self, job: dict):
        """Called with the queue locked. Only a running job (or a live permission question) has a worker."""
        stop = self._stops.get(id(job)) if job["state"] == "running" or job.get("permit") else None
        if getattr(self, "_asked", None) and self._asked[0] is job:
            self._asked = None
        self.jobs.remove(job)
        self._save()
        return stop

    def _save(self):
        with self._lock:
            finished = [j for j in self.jobs if j["state"] in ("done", "failed")]
            for j in finished[:-KEEP]:
                self.jobs.remove(j)
            self.on_jobs()
            if not self.path:
                return
            try:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                self._put_down([{k: v for k, v in j.items() if k not in ("_helper", "_now")} for j in self.jobs])
            except OSError as e:
                print(f"({self.NOUN} couldn't be saved: {e})")

    def _put_down(self, rows: list[dict]):
        with tempfile.NamedTemporaryFile(dir=self.path.parent, delete_on_close=False) as part:
            part.write(json.dumps(rows, ensure_ascii=False).encode("utf-8", "backslashreplace"))
            part.close()
            Path(part.name).replace(self.path)

    def _late(self) -> bool:
        t, a, b = self.now().time(), self.quiet_from, self.quiet_until
        return a <= t or t < b if a > b else a <= t < b

    @staticmethod
    def _result(job):
        return id(job), job["state"], job.get("ended") or job.get("began") or job.get("asked")

    def _has_report(self, job):
        return self.NAME in ("errand", "research", "legion", "making") or (job.get("by") and self.NAME in ("skills", "vault"))

    def report(self, job):
        """Keep the usual answer and its results together with the checks, also on a later request."""
        from . import proof

        self.card = None
        said = self._tell(job)
        if self._has_report(job) and self.NAME != "errand" and job["state"] in ("done", "failed"):
            self.card = proof.background(self, job, said, self.card)
        return said

    def pending_results(self, since: float):
        """Preview the status alone. Only _tell can open a question for an answer."""
        with self._lock:
            found = []
            for job in self.jobs:
                if job["state"] not in self.TO_SAY or job.get("told"):
                    continue
                if self._has_report(job) and job["state"] in ("done", "failed"):
                    continue  # the short welcome would mark this heard without ever showing the report
                key = self._result(job)
                at = key[2]
                try:
                    old = at and datetime.fromisoformat(at).timestamp() < int(since)
                except (ValueError, TypeError, OverflowError, OSError):
                    continue
                if old and not (job["state"] == "asking" and job.get("permit")):  # a live permission request has no end time
                    continue
                found.append((key, job["state"], job.get("name") or ""))
            return found

    def welcomed(self, keys):
        """Saying that there is a question doesn't ask it or start the time for a yes."""
        with self._lock:
            finished = [j for j in self.jobs if j["state"] in ("done", "failed") and self._result(j) in keys]
            for job in finished:
                job["told"] = True
            if finished:
                self._save()

    def tell(self):
        """Say how one finished job went, if this is a good moment."""
        if not self.announce or self._late() or self.away() or self.muted() or self.hold():
            return
        with self._lock:
            job = next((j for j in self.jobs if j["state"] in self.TO_SAY and not j["told"] and not self.hush(j) and self._result(j) not in self._reporting), None)
            off = None if job else next((j for j in self.jobs if j.get("put_off") == "limit" and j["state"] == "waiting" and not j.get("said_off") and not self.hush(j)), None)
            if off:
                for j in self.jobs:
                    if j.get("put_off") == "limit" and j["state"] == "waiting":
                        j["said_off"] = True  # once is enough for all that wait for it
                self._save()
        if off:
            self.announce(f"Your Claude plan is used up for now, {self.user}, so {self._subject(off)} waits{self._because(off)}. I'll carry on with it by myself {self._until(off)}.", card=None)
            return
        if not job:
            return
        with self._lock if not self.SLOW_TELL else nullcontext():
            if job not in self.jobs:
                return
            before, self.card = self.card, None
            text, card = self.report(job), self.card
            self.card = before
        if self._aloud(job, text, card) is False:
            self.unheard(job)

    def _aloud(self, job: dict, text: str, card: dict | None):
        """Whether it was said (see main.announcer)."""
        return self.announce(text, card=card)

    def unheard(self, job: dict):
        """What was to be said of it now wasn't said aloud after all (a game, a shared screen), so what they say next is no answer to it."""

    def watch(self, every: float = 5):
        """Pick up where he left off, then speak up as each one is done, for ever, on a thread of its own."""
        def loop():
            self.resume()
            while True:
                try:
                    self._due()
                    self.tell()
                except Exception as e:
                    print(f"[{self.NAME}] {e.__class__.__name__}: {e}")
                time.sleep(every)
        threading.Thread(target=loop, name=f"{self.NAME}-news", daemon=True).start()

    def close(self):
        """Jarvis is closing: stop Claude now. What becomes of the job is seen to next time (resume)."""
        with self._lock:
            self._closing, stops = True, [stop for stop in self._stops.values() if stop]
        for stop in stops:
            stop()
