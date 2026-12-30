"""One view of the user's unfinished work. The queues own their jobs, including the handle to stop one.

Only the first search for a page counts. Keeping watch afterwards is a standing instruction, like a
reminder. Quiz revision is a schedule, and a software update runs while Jarvis himself is closed.
"""
from __future__ import annotations

import re
import threading
import uuid
from datetime import datetime
from pathlib import Path
from statistics import median

from . import failures
from .conversation import hidden

QUEUES = {"research": "research", "legion": "legion", "skill": "skills", "plugin": "plugins", "lesson": "lessons", "replay": "replays", "errand": "errands", "vault": "vault_maker", "file": "maker", "design": "workshop", "tool": "gadgets", "episode": "podcasts", "palace": "palaces", "reel": "reels", "deal": "deals", "setup": "new_pc", "scam": "scam_check"}
LIVE = ("running", "waiting", "asking", "paused", "listening", "finishing", "cloud")
LINGER = {"done": 3, "failed": 60}  # seconds for the return flight, or to see what went wrong
OPENED = 900                         # and for a longer job that is over: to see how it went and open what it made


def _time(value):
    try:
        if isinstance(value, str):
            value = datetime.fromisoformat(value)
        return value.timestamp() if isinstance(value, datetime) else float(value)
    except (ValueError, TypeError, OSError, OverflowError):
        return None


def _usual(kind, job, past):
    """Only successful runs of the same kind. Time spent in line, interrupted or waiting for a reply doesn't count."""
    times = []
    for earlier in past:
        if earlier.get("state", "done" if kind == "preview" else None) != "done" or earlier.get("short") or earlier.get("tries", 1) != 1:
            continue
        if kind in ("skill", "plugin", "vault") and earlier.get("name") != job.get("name"):
            continue
        start, end = _time(earlier.get("began", earlier.get("at"))), _time(earlier.get("ended"))
        if start is not None and end is not None and end > start:
            times.append(end - start)
    return median(times) if times else None


def _brief(words):
    words = " ".join(hidden(str(words or ""), "").split())
    cut = " ".join(words.split()[:9])[:72]
    return cut + "…" if cut != words else cut


def _doing(kind, owner, j):
    """A few words for the display, and completed steps out of a known total if there is one."""
    if kind in ("research", "deal"):
        searches, pages = j.get("searches", 0), j.get("pages", 0)
        detail = f"{searches} search{'es' if searches != 1 else ''} · {pages} page{'s' if pages != 1 else ''} read" if searches or pages else "Looking on the web" if kind == "research" else "Looking through the shops"
        return j.get("topic"), detail, 0, 0
    if kind == "legion" and "mark" not in j:
        return j.get("title") or j["topic"], "Putting it all together" if j["stage"] == "joining" else "Splitting it up between them", 0, 0
    if kind == "legion":
        searches, pages = j["searches"], j["pages"]
        return j["name"], f"{searches} search{'es' if searches != 1 else ''} · {pages} page{'s' if pages != 1 else ''} read" if searches or pages else "On its way", 0, 0
    if kind in ("skill", "plugin"):
        from .skills import spoken

        name = spoken(j.get("name") or "")
        return j.get("request") or name, f"Using {name}" if name else f"Choosing a {kind}", 0, 0
    if kind == "scam":
        return f"Is {j['topic']} real?", "Checking it", 0, 0
    if kind == "vault":
        return f"{j['subject']} vault", "Writing the notes" if j.get("of") else "Reading the files", j.get("done", 0), j.get("of", 0)
    if kind == "file":
        return j.get("title") or j["heard"], (at := j.get("at") or "getting started")[:1].upper() + at[1:], 0, 0
    if kind == "errand" and j["state"] == "cloud":
        return j["title"], "In the cloud" if (j.get("cloud") or {}).get("sent") else "Going up to the cloud", 0, 0
    if kind == "tool":
        return j["name"], f"{'Changing it' if j['change'] else 'Building it'}: {j.get('at') or 'getting started'}", 0, 0
    if kind == "design":
        return j["name"], f"{'Changing it' if j['change'] else 'Scanning it' if j.get('scan') else 'Designing it'}: {j.get('at') or 'getting started'}", 0, 0
    if kind == "episode":
        said, of = j.get("heard") or (0, 0)
        detail = j.get("at") or "getting started"
        return j.get("title") or j["topic"], detail[:1].upper() + detail[1:], said, of
    if kind == "palace":
        detail = j.get("at") or "getting started"
        return f"Memory palace: {j.get('title') or j['topic']}", detail[:1].upper() + detail[1:], 0, 0
    if kind == "edit":
        return j["title"], j["detail"], 0, 0
    if kind == "errand":
        now = next((p for p in j["parts"] if p["state"] == "doing"), None)
        return j["title"], _brief(now["what"]) if now else "Checking it over" if all(p["state"] not in ("todo", "doing") for p in j["parts"]) else "Working on it", \
            sum(p["state"] not in ("todo", "doing", "skipped") for p in j["parts"]), sum(p["state"] != "skipped" for p in j["parts"])
    if kind == "lesson":
        detail = {"listening": "Paused" if owner.paused else "Listening", "finishing": "Catching the last words"}.get(j["state"], "Writing up the notes")
        return j.get("subject") or "Lesson notes", detail, 0, 0
    if kind == "replay":
        at = j.get("step", 0)
        return j["title"][:1].upper() + j["title"][1:], ("Watching the clip", "Finding the moments that mattered", "Looking closer at those", "Working out what to say")[at], at, 4
    if kind == "reel":
        return j["title"], "Putting it together" if j.get("step") else "Going through your clips", j.get("seen", 0) if not j.get("step") else len(j["clips"]), len(j["clips"]) + 1
    if kind == "setup":
        apps = j.get("apps") or []
        return j["title"], f"Installing {j['at']}" if j.get("at") else "Waiting" if apps else "Looking at your apps", sum(a["state"] != "todo" for a in apps), len(apps)
    if kind == "watch":
        n = len(j["done"])
        return j["called"], f"Answered {n} time{'s' if n != 1 else ''}" if n else "Watching", 0, 0
    if kind == "page":
        return j.get("name"), "Checking the page" if j.get("checking") else "Finding the page", int(bool(j.get("checking"))), 2
    if kind == "storage":
        from .health import size

        return "Disk space", f"{size(owner.seen)} counted", j["finished"], j["total"]
    return j["title"], "Drawing the preview", 0, 0


def _jobs(kind, owner):
    if kind == "legion":
        return owner.rows()
    if kind in QUEUES or kind == "edit":
        return owner.jobs
    if kind == "watch":
        return owner.items
    if kind == "page":
        searches = [j for j in owner.items if j.get("finding")]
        if owner.search and owner.search["state"] in LINGER:
            searches.append(owner.search)
        return searches
    job = owner.scan if kind == "storage" else owner._drawing
    return [job] if job else []


def _asks(owner, job):
    """What a job has to know from the user before it can go on."""
    q = owner._open_question(job)
    return {"id": q["id"], "q": q["q"][:600]} if q else None


def _came_of(owner, job):
    """How it went and what it made, once it is over."""
    if job["state"] not in LINGER:
        return {"said": "", "files": [], "where": ""}
    from .thread_page import file_id

    files = owner.results(job)[:8]
    return {"said": hidden(str(job.get("say") or ""), "")[:900], "files": [Path(f).name for f in files],
            "fileIds": [file_id(f) for f in files], "where": owner._in(job)}


def _view(kind, owner, job, now):
    state = job["state"]
    ended = _time(job.get("ended"))
    stays = OPENED if kind == "errand" else LINGER.get(state, 0)
    if state not in LIVE and (state not in LINGER or ended is None or not 0 <= now - ended < stays or job.get("why") == "stopped"):
        return None
    since = _time(job.get("began")) if state != "waiting" else None
    if since is None:
        since = _time(job.get("asked", job.get("made", job.get("at"))))
    if since is None:
        return None
    title, detail, finished, total = _doing(kind, owner, job)
    if state in ("listening", "finishing", "cloud"):
        state = "running"
    elapsed = max(0, (ended if state in LINGER else now) - since)
    duration = None
    if state == "running" and job["state"] == "running":
        if kind in QUEUES:
            duration = _usual(kind, job, owner.jobs if kind != "legion" else owner.flights() if "mark" in job else [])
        elif kind == "preview":
            duration = _usual(kind, job, owner.previews)
    progress = None
    if state == "waiting":
        detail, progress = {"limit": f"Waiting for your {job.get('on') or 'Claude'} plan", "offline": "Waiting for the internet", "trouble": "Trying again soon"}.get(job.get("put_off"), "Waiting for a turn"), 0
    elif state == "paused":
        detail = "Paused"
    elif state == "asking":
        detail = "Waiting for permission" if job.get("permit") else "Waiting for your answer"
    elif state == "failed":
        detail = {"closed": "I restarted. Check what finished.", "little": "Too little sound. Check the microphone."}.get(
            job.get("why"), failures.explain(job.get("why")))
    elif state == "done":
        detail, progress = "Finished", 1
    elif kind == "edit" and job.get("progress") is not None:
        progress, total = min(.99, max(0, job["progress"])), 100
        detail = f"{detail} · {int(progress * 100)}%"
    elif total:
        progress = min(.95, finished / total)
        detail = f"{detail} · Step {min(total, finished + 1)} of {total}" if finished < total else "Saving the result"
    elif duration:
        progress = min(.95, elapsed / duration)
    if "_helper" not in job:
        job["_helper"] = uuid.uuid4().hex
    return {"id": job["_helper"], "kind": kind, "state": state, "title": _brief(title) or kind.capitalize(), "detail": detail,
            "mark": job.get("mark"), "since": since, "elapsed": elapsed, "duration": duration, "progress": progress, "steps": total, "listening": job["state"] == "listening",
            **({"plan": [{"what": _brief(p["what"]), "state": p["state"]} for p in job["parts"]], "now": [{"at": n["at"], "what": hidden(n["what"], "")} for n in reversed((job.get("_now") or [])[-4:])] if state == "running" else [], "ask": _asks(owner, job), **_came_of(owner, job)} if kind == "errand" else {}),
            "left": stays - (now - ended) if state in LINGER else None}


class Helpers:
    def __init__(self, brain):
        self.brain = brain
        self._shown = {}
        self.visible = True
        self.changed = lambda: None

    def _sources(self):
        b = self.brain
        if getattr(getattr(b, "guest", None), "on", False):
            return
        if edits := getattr(getattr(b, "file_jobs", None), "edits", None):
            yield "edit", edits
        for kind, name in {**QUEUES, "watch": "on_watch", "page": "pages", "preview": "room"}.items():
            source = getattr(b, name, None)
            if source and hasattr(source, "on_jobs"):
                yield kind, source
        storage = getattr(getattr(getattr(b, "actions", None), "health", None), "storage", None)
        if storage and hasattr(storage, "scan"):
            yield "storage", storage

    def attach(self, stage):
        # A notification only. The HTTP thread reads the queues one by one, outside the worker's lock.
        stage.helpers = self
        self.visible = getattr(stage, "show_work", True)
        self.changed = lambda: stage.bus.publish("helpers")
        for _, owner in self._sources():
            owner.on_jobs = self.changed
        if hands := self._hands():
            hands.on_jobs = self.changed
        self.changed()

    def _hands(self):
        return getattr(getattr(self.brain, "actions", None), "hands_free", None)

    def company(self):
        """Who may talk to him on WhatsApp (hands_free.py). Not a job, so only his display has it beside them."""
        hands = self._hands()
        return hands.lights() if hands and not getattr(getattr(self.brain, "guest", None), "on", False) else []

    def show(self, visible):
        self.visible = visible
        self.changed()

    def snapshot(self):
        rows = []
        for kind, owner in self._sources():
            with owner._lock:
                now = _time(owner.clock() if kind in ("storage", "page") else owner.now())
                shown = {}
                for job in _jobs(kind, owner):
                    row = _view(kind, owner, job, now)
                    if row:
                        if ids := tuple(row.pop("fileIds", ())):
                            # A stale button must still fail after a newer list has been drawn.
                            if self._shown.get(row["id"]) != ids:
                                row["id"] = job["_helper"] = uuid.uuid4().hex
                            shown[row["id"]] = ids
                        rows.append(row)
                if kind == "errand":
                    self._shown = shown
        return sorted(rows, key=lambda r: (r["state"] in LINGER, r["state"] == "waiting", r["since"]))

    def answer(self, key, question, text):
        """What the user typed under a job's question. False if it has been answered since, or the job is over."""
        text, errands = text.strip(), getattr(self.brain, "errands", None)
        if not self.visible or not text or not errands or getattr(getattr(self.brain, "guest", None), "on", False):
            return False
        with errands._lock:
            job = next((j for j in errands.jobs if j.get("_helper") == key), None)
            q = job and errands._open_question(job)
            if not q or q["id"] != question:
                return False
            errands._answered(job, q, text)
        self.changed()
        return True

    def open(self, key, n):
        """The nth file that a finished job made, on this computer."""
        errands = getattr(self.brain, "errands", None)
        if not self.visible or not errands or getattr(getattr(self.brain, "guest", None), "on", False):
            return False
        with errands._lock:
            job = next((j for j in errands.jobs if j.get("_helper") == key and j["state"] in LINGER), None)
            files = errands.results(job)[:8] if job else []
            from .thread_page import file_id

            ids = self._shown.get(key, ())
            if not 0 <= n < min(len(files), len(ids)) or not ids[n] or file_id(files[n]) != ids[n]:
                return False
        return errands.open_file(files[n])

    def stop(self, key, confirmed=False, *, from_page=False):
        """Find the exact job again under its own lock. A queued job may already have started."""
        if not isinstance(key, str) or not re.fullmatch(r"[0-9a-f]{32}", key) or from_page and not self.visible:
            return False
        for kind, owner in self._sources():
            with owner._lock:
                job = next((j for j in _jobs(kind, owner) if j.get("_helper") == key), None)
                if not job:
                    continue
                state = job["state"]
                if state not in LIVE or state != "waiting" and confirmed is not True:
                    return False
                stop = None
                if kind in QUEUES or kind == "edit":
                    stop = owner.stop_job(job)
                elif kind == "page":
                    owner.items.remove(job)
                    owner._save()
                    owner.on_jobs()
                else:
                    job["state"] = "stopped"
                    owner.on_jobs()
            if stop:
                threading.Thread(target=_stop, args=(stop,), name="stop-helper", daemon=True).start()
            if kind in ("tool", "design", "episode"):
                owner.stopped(job)
            if kind == "preview":
                owner.stage.renew(f"preview:{job['key']}", state="stopped")
            deeds = getattr(self.brain, "deeds", None)
            if deeds and (kind != "page" or from_page):
                why = "the lesson has ended" if state == "listening" else "that request has left the queue" if state == "waiting" else "starting it again could repeat work it already did"
                deeds.did(f"stopped the {kind} job", why=why, alone=from_page)
            return True
        return False


def _stop(stop):
    try:
        stop()  # closing the worker can take seconds
    except Exception:
        print("(I couldn't close the stopped job's worker.)")
