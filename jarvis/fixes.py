"""Jarvis putting himself right: when something in his own code fails, he works out why at night and has a tested fix waiting for the user's yes.

    "Fix yourself", "fix that yourself tonight", "show me your fix", "put your fix in", "take your fix out", "what have you fixed?", "stop fixing yourself at night"

1. faults.py notes an error in his code: its kind and the places it came through, and never a word of what was asked, read or answered. So nothing that
   somebody wrote in an email, a page or a message can reach the model that changes his code.
2. When nobody is there he makes a copy of the version he is, in a folder of its own, and has Claude write a test in which the error happens, and the
   smallest change that puts it right. Claude, as it can be given files and nothing to run: ChatGPT's Codex would have commands. Nights are off until the user has said yes to them once, as they use their plan.
3. A program looks at what was written before any of it runs (fix_rules.py), and what runs is shut in: no network, and nothing outside its folder (fix_guard.py). Then the new test has to fail without the change, by that same error, and pass with it,
   and the tests that have to do with those files may find nothing new.
4. He says so when the user is there, with every line on the display. Only their own yes, at this computer, puts it in: supervisor.py makes the swap as it does for
   an update, and undoes it if he doesn't start. "Take your fix out" does the same later on.

A fix lives in this copy only. An update puts its own files in its place, and if the error is still in there he starts again. "Pass your fix on" gives it to the
Jarvis project or, in a friend's copy, offers it on the public GitHub page after another yes (changes.py).
"""
from __future__ import annotations

import hashlib
import json
import re
import shutil
import subprocess
import time
import traceback
import uuid
from datetime import datetime, timedelta
from pathlib import Path

from . import failures
from .background import Background
from .changes import MINUTES, TOLD, Trouble, _quiet, _told_by, added, as_diff, changed, download, get_pytest, kept_from_him, run_tests, tests_for, unpack
from .faults import Faults
from .fix_rules import MOST_FILES, MOST_LINES, objections, objections_to_test, out_of_bounds
from .hud.stage import MAX_CARD
from .suggestions import _words
from .supervisor import read, write

ROUNDS = 3                              # one go, and two to put right what was found
TEST_MINUTES = 90                       # he has all night, and one of his larger files has to do with nearly every test
A_NIGHT = 2                             # faults worked on without being asked, in one night
ALONE_AT_NIGHT, ALONE_BY_DAY = 20 * 60, 90 * 60  # seconds nobody has touched the computer
BACK = 120                              # touched since then, and somebody is there
PAUSE = 5
SENT = 12_000                           # letters of a fix that go to the project

_YOURSELF = r"(?:yourself|your(?:self'?s)? (?:own )?(?:bugs?|faults?|errors?|mistakes|problems?|code))"
_HIMSELF = r"(?:yourself|your(?:self'?s)? own (?:bugs?|faults?|errors?|mistakes|problems?|code)|your code)"  # "fix your mistakes" may be about an essay he wrote
_NIGHTLY = r"(?:at night|every night|each night|overnight from now on|while (?:i'm asleep|i sleep|i am asleep|i'm away))"
_FIX = r"(?:your (?:own |last )?fix)"  # "the fix" is one for their own code
_ON = re.compile(rf"(?:(?:you can|you may|start|always) )?(?:fix|fixing|repair|repairing) {_YOURSELF} {_NIGHTLY}")
_OFF = re.compile(rf"(?:stop|don't|do not|never|quit) (?:fix|fixing|repair|repairing) {_YOURSELF}(?: {_NIGHTLY}| any ?more| tonight)*")
_NOW = re.compile(rf"(?:fix|repair) (?:{_HIMSELF}|(?P<that>(?:that|this|it) in yourself)|(?:that|this|it) yourself(?= tonight| overnight| while)|what went wrong (?:in|with) you(?:rself)?)(?P<when> now| right now| tonight| overnight| while i(?:'m out|'m away| sleep|'m asleep))?")
_SHOW = re.compile(rf"(?:show me|what(?:'s| is)|what does|let me see|open|explain) {_FIX}(?: do| again| you made)?|have you got a fix for yourself")
_IN = re.compile(rf"(?:put|take) {_FIX} in|put in {_FIX}|(?:use|apply|install) {_FIX}")
_OUT = re.compile(rf"(?:take|put) {_FIX} (?:back )?out(?: again)?|take out {_FIX}|(?:undo|remove|reverse|revert) {_FIX}")
_DROP = re.compile(rf"(?:drop|forget|throw away|leave|cancel|stop(?: working on)?|delete) {_FIX}")
_ON_TO = re.compile(rf"(?:pass|send|give|offer|report) {_FIX}(?: on)?(?: to (?:the |your |my )?(?:\w+ )?(?:project|github|makers?|developers?|team|people who (?:make|made) you))?")
_WHAT = re.compile(rf"(?:what|which (?:bugs|faults|errors)) (?:have you|did you) (?:fix|fixed|repair|repaired)(?: (?:in|about) yourself| yourself)(?: (?:last night|overnight|lately|so far|tonight))?|have you fixed (?:{_HIMSELF}|anything in yourself)(?: (?:last night|lately))?|"
                   rf"how(?:'s| is) {_FIX} (?:going|coming along|coming|doing)|what(?:'s| is) broken in you(?:rself)?|are you (?:fixing yourself|working on a fix)")

WHY = {
    "limit": "the plan's limit was reached", "login": "I've been signed out of {service}", "missing": "I can't find {service} on this computer", "timeout": "it took too long", "closed": "I was closed before it was done",
    "offline": "I couldn't reach GitHub", "nothing": "I couldn't find what to change", "his": "it needs a part of me I don't change by myself", "far": "every way I found of doing it reached further than a fix should",
    "big": "it grew bigger than a fix should be", "again": "I couldn't make it happen again in a test, so I couldn't be sure", "tests": "it broke something that worked before", "untested": "I couldn't test it on this computer",
    "source": "my files here aren't quite the ones I was made with", "start": "I didn't start properly with it, so I took it out again", "moved": "I've changed version since"}

PROMPT = """You are putting right an error in Jarvis, a voice assistant written in Python. The folder you are in is a copy of its whole source, only for this. Nobody is there to ask. This is all that is known of the error:

{fault}

It happened {times} in {doing}. Nothing else was kept, because what the user said or read is private: work out from the code how it can come about.

1. Read the code on that way, and what calls it. Find the cause, not only the line it surfaced on.
2. Make the smallest change that puts it right, in the style of the code around it. If a value can rightly be missing there, handle that as the code around it does. Don't hide the error with a bare try and except.
3. Write one new test file, {test}, in which this same error happens in the code as it was. It has to go through {last}, and pass with your change. Look at a test in tests/ that has to do with this code for how things are set up there.

A program checks this afterwards, and refuses a fix that goes further:
- Work only inside this folder, and read nothing outside it. You can't run anything; the test is run after you, with and without your change.
- Change only .py files that are in jarvis/ already, at most {files} of them and {lines} lines, and add only that one test. Leave every other test as it is.
- Reach no further than the code does now: no new files, programs, network, keys, packages, addresses or commands, and nothing sent, pressed or opened that wasn't before. Take out nothing that asks the user, waits, or holds something back.
- A function that sends, asks, opens, writes or starts something has to stay word for word as it is. Put the error right around it.
- Leave long texts alone, among them what models are told.
- The test touches no files, programs or network: hand the function what it needs, with made-up values, and use monkeypatch for the rest.

If you can't tell the cause, or it isn't a mistake in this code, change nothing and say so. That is a good answer too: a guess is worse than none.

When you are done, write {told} in the top folder: {{"title": "at most 60 letters, what is put right", "wrong": "one or two plain sentences for someone who doesn't program: what went wrong, and when it does", "summary": "one or two plain sentences: what is different now, and anything he does less well", "cannot": "only if you changed nothing: why, in one sentence"}}"""
PUT_RIGHT = """You are putting right an error in Jarvis, a voice assistant written in Python. The folder you are in is a copy of its source in which a first try at it was just made. This is all that is known of the error:

{fault}

This was found when the try was checked:

{trouble}

Put that right with the smallest change, inside this folder only. You can't run anything. Change only .py files that are in jarvis/ already, and the new test {test}. Leave every other test as it is, and reach no further than the code did before. If it can't be done that way, put the files back as they were and say why. Then write {told} in the top folder again: {{"title": "...", "wrong": "...", "summary": "...", "cannot": "only if there is nothing left of it"}}. It was:

{said}"""


def _plain(data: bytes) -> bytes:
    return data.replace(b"\r\n", b"\n")


def _sum(data: bytes) -> str:
    return hashlib.sha256(_plain(data)).hexdigest()


class Fixes(Background):
    NAME, NOUN, TO_SAY = "fixes", "the repairs to myself", ("asking", "failed")

    def __init__(self, faults: Faults, updates, *, root: Path, folder: Path, edit, service=lambda: "Claude", source=None, test=run_tests, tools=get_pytest, minutes: float = MINUTES, awake=None, **kw):
        """updates: what changes his files (updates.py). source(to): puts the version he is, as it was made, in a zip file there. awake: keeps the computer up meanwhile."""
        super().__init__(**kw)
        self.faults, self.updates, self.root, self.folder, self.edit, self.service = faults, updates, Path(root), folder, edit, service
        self.source, self.test, self.tools, self.minutes, self.awake = source or self._source, test, tools, minutes, awake
        self.nights = lambda: "ask"          # ask, always or never: the setting, and what changes it. Both set by Brain
        self.set_nights = lambda how: None
        self.idle = lambda: 0.0              # seconds since anybody was at the computer. This and the next four are set by main
        self.engaged = lambda: True          # whether a game or something else of his is going on
        self.plugged = lambda: True
        self.free = lambda: False            # whether he may speak up now
        self.say = lambda text, card, yes, no: True  # says it, and has the next yes do `yes`. Whether it was said
        self.unattended = lambda: False      # a yes now wouldn't be the user's own, at this computer. Set by Brain
        self.pass_to = lambda job, files, diff: ""  # the same
        self.where = lambda: ""              # and whom that would be
        self.others = lambda: False          # whether "fix yourself" can mean something else (changes.py)
        self._unsettled = False              # he has just come back with a fix, and may still be put back
        self._up = None                      # what keeps the computer up for the running job

    # ---------- when ----------
    def _alone(self, since: datetime) -> bool:
        """Whether this is a time to work on something nobody is waiting for."""
        if self.engaged() or not self.plugged():
            return False
        idle = self.idle()
        return idle >= ALONE_AT_NIGHT if self._late() else idle >= ALONE_BY_DAY and since.date() < self.now().date()

    def _ready(self, job: dict) -> bool:
        return super()._ready(job) and (job.get("asked_for") == "now" or self._alone(datetime.fromisoformat(job["asked"])))

    def _cannot(self) -> str:
        """Why a fix couldn't be put in here, so there is no use in making one."""
        from .updates import Clash
        from .updates import Trouble as Cannot

        try:
            self.updates.can_fix()
        except (Cannot, Clash) as e:
            return str(e)
        except OSError as e:
            return failures.caught(e)
        return ""

    def _due(self):
        if self._unsettled:
            self.settle()
        with self._lock:
            if self._closing or self._worker:
                return
            if not any(j["state"] == "waiting" for j in self.jobs) and self.nights() == "always" and self._tonight() < A_NIGHT:
                f = self.faults.next(self._seen_to())
                if f and self._alone(datetime.fromisoformat(f["last"])) and not self._cannot():
                    self._take(f)
            if any(self._ready(j) for j in self.jobs):
                self._go()

    def _tonight(self) -> int:
        since = (self.now() - timedelta(hours=16)).isoformat()
        return sum(not j.get("asked_for") and j["asked"] >= since for j in self.jobs)

    def _seen_to(self) -> set[str]:
        """The faults there is a fix for, or work on one."""
        return {j["fault"]["code"] for j in self.jobs if j["state"] in ("waiting", "running", "asking", "going") or j["state"] == "in" and self.in_place(j)}

    def _take(self, f: dict, asked_for: str = ""):
        self.jobs.append({"state": "waiting", "asked": self.now().isoformat(timespec="seconds"), "told": False, "tries": 0, "fault": dict(f), "version": self.faults.version, "ref": uuid.uuid4().hex[:8], **({"asked_for": asked_for} if asked_for else {})})
        self._save()

    # ---------- noticing ----------
    def seen(self, event: str, data: dict):
        """For the log: see Faults.seen. A fault that comes back although its fix is in is told to the user."""
        was = {f["code"]: f["times"] for f in self.faults.items}
        self.faults.seen(event, data)
        self._again(was)

    def went_wrong(self, e: BaseException):
        if getattr(e, "kind", None) is None:
            was = {f["code"]: f["times"] for f in self.faults.items}
            self.faults.note(f"{type(e).__name__}: {e}", "".join(traceback.format_exception(e)), "a job in the background")
            self._again(was)

    def _again(self, was: dict[str, int]):
        new = {f["code"] for f in self.faults.items if f["times"] > was.get(f["code"], 0)}
        if not new:
            return
        with self._lock:
            for j in self.jobs:
                if j["state"] == "in" and j["fault"]["code"] in new and "again" not in j and self.in_place(j):
                    j["again"] = False  # not told yet
                    self._save()

    # ---------- speaking up ----------
    def tell(self):
        if self._late() or not self.free():
            return
        with self._lock:
            ready = next((j for j in self.jobs if j["state"] == "asking" and not j["told"]), None)
            failed = next((j for j in self.jobs if j["state"] == "failed" and not j["told"]), None)
            back = next((j for j in self.jobs if j["state"] == "in" and j.get("again") is False), None)
            if ready and ready["version"] != self.faults.version:
                return self._too_old(ready)
            asks = not ready and not back and not failed and self.nights() == "ask" and not self._wondering() and self.faults.next(self._seen_to())
            if not (ready or back or failed or asks) or asks and self._cannot():
                return
        if ready:
            said, job, key, value = self._offer(ready, f"I found out what went wrong in me, {self.user}, and I have a fix."), ready, "told", True
        elif back:
            said = self.say(f"The fix I made for myself hasn't held, {self.user}: {_begin(back['title'])}. The same thing went wrong again. Shall I take it out? I'd be gone for a minute or so.", self._card(back), lambda: self.take_out(back), None)
            job, key, value = back, "again", True
        elif failed:
            said, job, key, value = self.say(self._why(failed), None, None, None), failed, "told", True
        else:
            if self.say(f"Something in my own code went wrong, {self.user}. Shall I look for the cause at night from now on, when that happens? It uses some of your {self.service()} plan, and I change nothing in myself without another yes.",
                        None, self._from_now_on, self._not_at_night):
                self._keep("asked", self.now().isoformat(timespec="seconds"))
            return
        if said:  # else he couldn't speak just then, and does it later
            with self._lock:
                job[key] = value
                self._save()

    def _wondering(self) -> bool:
        """He has asked about nights lately, and got no answer."""
        at = self._kept().get("asked")
        return bool(at and datetime.fromisoformat(at) > self.now() - timedelta(days=3))

    def _kept(self) -> dict:
        try:
            got = json.loads((self.folder / "asked.json").read_text(encoding="utf-8"))
            return got if isinstance(got, dict) else {}
        except (OSError, ValueError):
            return {}

    def _keep(self, key: str, value):
        try:
            self.folder.mkdir(parents=True, exist_ok=True)
            (self.folder / "asked.json").write_text(json.dumps({**self._kept(), key: value}), encoding="utf-8")
        except OSError as e:
            print(f"[fixes] {e}")

    def _from_now_on(self) -> str:
        if self.unattended():
            return self._come_here()
        self.set_nights("always")
        return f"Very good, {self.user}. I'll look into it when you're not here, and show you what I'd change. Say \"stop fixing yourself at night\" to end that."

    def _not_at_night(self) -> str:
        self.set_nights("never")
        return f"Very well, {self.user}. I won't. Say \"fix yourself at night\" if you think again."

    def _come_here(self) -> str:
        return f"I'll need you at your computer for that, {self.user}, where you can see it."

    def _offer(self, job: dict, first: str) -> bool:
        return self.say(f"{first} {self._about(job)} Shall I put it in? I'd be gone for a minute or so.", self._card(job), lambda: self.put_in(job), lambda: self._refused(job))

    def _about(self, job: dict) -> str:
        return f"{_begin(job['wrong'])}. {_begin(job['summary'])}. I tested it in a copy, and every line is on your display."

    def _refused(self, job: dict) -> str:
        return f"Very well, {self.user}. I'll keep it. Say \"put your fix in\" if you want it after all."

    def _why(self, job: dict) -> str:
        why = WHY.get(job.get("why"), failures.reason(job.get("why"))).format(service=job.get("by") or self.service())
        return f"I couldn't put that right myself, {self.user}: {why}.{' ' + _begin(job['said']) + '.' if job.get('said') else ''} Nothing in me has changed."

    def _card(self, job: dict) -> dict:
        try:
            diff = (self.folder / job["ref"] / "change.diff").read_text(encoding="utf-8").replace("```", "'''")
        except OSError:
            diff = "(the lines can't be read any more)"
        text = (f"**{job['title']}**\n\n**What went wrong.** {job['wrong']}\n\n**What is different.** {job['summary']}\n\n**How it was tested.** {job['checked']}\n\nWritten by {job['by']}. No programmer has looked at it. It changes only this copy of me, "
                f"“take your fix out” undoes it, and my next update puts its own files in its place.\n\n**Every line, in {len(job['files'])} file{'s' if len(job['files']) > 1 else ''} and a new test that isn't put in:**\n\n")
        room = MAX_CARD - len(text) - 400
        return {"title": "A fix for myself", "key": "fix", "text": text + (f"```\n{diff}\n```" if len(diff) <= room else f"This is the first part. All of it is in {self.folder / job['ref'] / 'change.diff'}\n\n```\n{diff[:room]}\n```")}

    # ---------- what they say ----------
    def handle(self, text: str) -> tuple[str, dict | None, object, object] | None:
        """(what to say, a card, what a yes does, what a no does), or None if it isn't about this."""
        said = re.sub(r"^(?:(?:hey|ok|okay|yes|so|and|please|jarvis|can you|could you|would you|will you|i want you to|go ahead and) )+", "", _words(text))
        said = re.sub(r"(?: (?:jarvis|please|sir|for me|then|again))+$", "", said)
        plain = lambda s: (s, None, None, None)
        if _OFF.fullmatch(said):
            self.set_nights("never")
            return plain(f"Very well, {self.user}. I won't work on myself any more unless you ask.")
        if _ON.fullmatch(said):
            return plain(self._from_now_on())
        if (m := _NOW.fullmatch(said)) and not (m["that"] and self.others()):  # that is a change of theirs then (changes.py)
            return self._asked_to(m["when"] or "")
        if _WHAT.fullmatch(said):
            return plain(self._state())
        if not any(p.fullmatch(said) for p in (_SHOW, _IN, _OUT, _DROP, _ON_TO)):
            return None
        if _IN.fullmatch(said) and self.unattended():
            return plain(self._come_here())
        ready = next((j for j in reversed(self.jobs) if j["state"] == "asking"), None)
        there = self.there()
        if _OUT.fullmatch(said):
            return plain(self.take_out(there[-1]) if there else f"There's no fix of mine in me, {self.user}.")
        if _SHOW.fullmatch(said) or _IN.fullmatch(said) and ready and not ready["told"]:  # nothing goes in that they haven't been told of
            if ready:
                ready["told"] = ready["told"] or not self.unattended()
                return f"{self._about(ready)} Shall I put it in? I'd be gone for a minute or so.", self._card(ready), lambda: self.put_in(ready), lambda: self._refused(ready)
            return (f"This one is in already, {self.user}. {_begin(there[-1]['summary'])}.", self._card(there[-1]), None, None) if there else plain(self._state())
        if _IN.fullmatch(said):
            return plain(self.put_in(ready)) if ready else plain(self._state())
        if _ON_TO.fullmatch(said):
            return plain(self._pass_on(ready or there[-1])) if ready or there else plain(f"I have no fix to pass on, {self.user}.")
        return plain(self._drop())

    def _asked_to(self, when: str) -> tuple | None:
        live = next((j for j in reversed(self.jobs) if j["state"] in ("waiting", "running", "asking", "going")), None)
        if live and live["state"] == "asking":
            return f"I have a fix already, {self.user}. {self._about(live)} Shall I put it in? I'd be gone for a minute or so.", self._card(live), lambda: self.put_in(live), lambda: self._refused(live)
        f = self.faults.next(self._seen_to(), asked=True)
        if live and live["state"] == "running" or not f and live:
            if live["state"] == "running" and when.strip() in ("", "now", "right now") and not self.unattended():
                live["asked_for"] = "now"  # it needn't wait for them to leave
            return f"I'm on it, {self.user}. I'll tell you when I know more.", None, None, None
        if not f:
            return None if self.others() else (f"I don't know of an error in my own code, {self.user}. If I got something wrong without one, tell me what it was, and say \"report this\".", None, None, None)
        if self.unattended():
            return self._come_here(), None, None, None
        if cannot := self._cannot():
            return cannot, None, None, None
        later = when.strip() not in ("", "now", "right now")
        with self._lock:
            for j in [j for j in self.jobs if j["state"] == "waiting" and j["fault"]["code"] == f["code"]]:
                self.jobs.remove(j)
            self._take(f, "later" if later else "now")
            if not later:
                self._go()
        return (f"I'll work on it once you've left the computer, {self.user}. Leave it on and plugged in, and I'll have something to show you." if later else
                f"I'm looking into it, {self.user}, in a copy of myself. It may take half an hour, and uses your {self.service()} plan. Carry on as usual."), None, None, None

    def _state(self) -> str:
        if not self.jobs:
            return f"Nothing so far, {self.user}." + (" I know of something that went wrong in me, though. Say \"fix yourself\" and I'll look into it." if self.faults.next(asked=True) else " I know of no error in my own code.")
        job = self.jobs[-1]
        if job["state"] in ("waiting", "running"):
            return f"I'm {job.get('at') or 'about to look for the cause'}, {self.user}." if job["state"] == "running" else f"I have something to look into once you've left the computer, {self.user}."
        if job["state"] == "asking":
            return f"I have a fix waiting for your yes, {self.user}: {_begin(job['title'])}. Say \"show me your fix\"."
        there = self.there()
        if job["state"] == "failed":
            return self._why(job)
        return f"{'One fix of mine is' if len(there) == 1 else f'{len(there)} fixes of mine are'} in now, {self.user}. The last: {_begin(there[-1]['title'])}." if there else f"There's no fix of mine in me now, {self.user}."

    def _drop(self) -> str:
        with self._lock:
            job = next((j for j in reversed(self.jobs) if j["state"] in ("waiting", "running", "asking")), None)
            if not job:
                return f"I'm not working on a fix, {self.user}."
            self.jobs.remove(job)
            self.faults.give_up(job["fault"]["code"])
            stop = self._stops.get(id(job)) if job["state"] == "running" else None
            self._save()
        if stop:
            stop()
        else:
            self._clear(job)
        return f"Dropped, {self.user}. I stay as I am."

    def _pass_on(self, job: dict) -> str:
        if self.unattended():
            return self._come_here()
        work = self.folder / job["ref"]
        try:
            files = {n: (work / "after" / n).read_bytes() for n in [*job["files"], job["test"]]}
            return self.pass_to(job, files, (work / "change.diff").read_text(encoding="utf-8"))
        except OSError:
            return f"I can't find the lines of that fix any more, {self.user}."

    # ---------- his own files ----------
    def _mine(self, name: str) -> bytes:
        try:
            return (self.root / name).read_bytes()
        except OSError:
            return b""

    def there(self) -> list[dict]:
        """The fixes that are in his files now, the last one put in last. Told by the files themselves: an update, or going back, changes them without asking here."""
        view, found = {}, []
        done = sorted((j for j in self.jobs if j.get("put_in") and j.get("files")), key=lambda j: j["put_in"])
        for j in reversed(done):
            now = {n: view.get(n) or _sum(self._mine(n)) for n in j["files"]}
            if all(now[n] == f["after"] for n, f in j["files"].items()):
                found.append(j)
                view.update({n: f["before"] for n, f in j["files"].items()})
        return found[::-1]

    def in_place(self, job: dict) -> bool:
        return any(j is job for j in self.there())

    def settle(self):
        """After a start: see what came of the fix he closed for. For the first minute it may still be undone, so it is asked again until that is over."""
        with self._lock:
            going = [j for j in self.jobs if j["state"] == "going"]
            self._unsettled = bool(going) and read(self.updates.dir / "state.json").get("step") in ("switching", "trying")
            if not going or self._unsettled:
                return
            news = read(self.updates.dir / "news.json")
            for j in going:
                if self.in_place(j):
                    j["state"] = "in"
                    continue
                j.pop("put_in", None)
                if news.get("kind") == "failed" and news.get("do") == "fix" and news.get("from"):
                    j.update(state="failed", why="start", told=True)  # updates.news says so
                    self.faults.tried(j["fault"]["code"])
                else:  # it was never tried: he was cut off before that
                    j.update(state="asking", told=False)
            self._save()

    def resume(self):
        lost = self._unread()
        with self._lock:
            for j in self.jobs:
                if j["state"] == "running":
                    self._clear(j)
                    if j["tries"] < 2:
                        j["state"] = "waiting"
                    else:
                        j.update(state="failed", why="closed", told=not j.get("asked_for"), ended=self.now().isoformat(timespec="seconds"))
                        self.faults.tried(j["fault"]["code"])
            for j in [j for j in self.jobs if j["state"] == "waiting" and j["version"] != self.faults.version]:
                self.jobs.remove(j)
            self._save()
        if lost:
            return  # the way back of a fix may be among them
        known = {j["ref"] for j in self.jobs}
        for left in self.folder.glob("*") if self.folder.is_dir() else ():
            if re.fullmatch(r"[0-9a-f]{8}", left.name) and left.name not in known:
                shutil.rmtree(left, ignore_errors=True)

    def _unread(self) -> bool:
        """The list of them is there, and couldn't be read."""
        try:
            return not isinstance(json.loads(self.path.read_text(encoding="utf-8")), list) if self.path and self.path.exists() else False
        except (OSError, ValueError):
            return True

    def _put_down(self, rows: list[dict]):
        write(self.path, rows)  # to the disk for certain: without the list there is no way back

    def _too_old(self, job: dict) -> str:
        with self._lock:
            if job in self.jobs:
                self.jobs.remove(job)
                self._save()
        self._clear(job)
        return f"I've changed version since I made that fix, {self.user}, so I've dropped it. If the same thing goes wrong again I'll start afresh."

    def _hand_edited(self, job: dict, which: str) -> str:
        return next((n for n, f in job["files"].items() if _sum(self._mine(n)) != f[which]), "")

    def _swap(self, do: str, job: dict, which: str, says: str) -> str:
        """Have the supervisor put the files of a fix in, or those from before it. main.py closes him once this has been said."""
        from .updates import Clash
        from .updates import Trouble as Cannot

        work, files = self.folder / job["ref"] / which, {}
        for n, f in job["files"].items():
            data = (work / n).read_bytes()
            if _sum(data) != f[which]:
                return f"The copy of my fix isn't as I left it, {self.user}, so I haven't touched anything."
            files[n] = _plain(data).replace(b"\n", b"\r\n") if b"\r\n" in self._mine(n) else _plain(data)
        try:
            change = self.updates.with_files(do, files)
            self.updates.note_fix(files)
        except (Cannot, Clash) as e:
            return str(e)
        self.updates.job = {**change, "says": says}
        return ""

    def put_in(self, job: dict) -> str:
        if self.unattended():
            return self._come_here()
        with self._lock:
            if job not in self.jobs or job["state"] != "asking":
                return self._state()
            if job["version"] != self.faults.version:
                return self._too_old(job)
            if odd := self._hand_edited(job, "before"):
                return f"{odd} has been changed since I made that fix, {self.user}, so I've left it alone. Say \"drop your fix\" and then \"fix yourself\", and I'll start afresh."
            on = f" Say \"pass your fix on\" and {self.where()} can put it in for good." if self.where() else ""
            try:
                trouble = self._swap("fix", job, "after", f"If anything seems off, say \"take your fix out\".{on}")
            except OSError as e:
                trouble = f"Nothing has changed. {failures.caught(e)}"
            if trouble:
                return trouble
            job.update(state="going", told=True, put_in=self.now().isoformat())
            self._save()
        return f"Putting it in now, {self.user}. I'll be back in a minute or so."

    def take_out(self, job: dict) -> str:
        if self.unattended():
            return self._come_here()
        there = self.there()
        if not there or there[-1] is not job:
            return f"That fix isn't in me any more, {self.user}." if job not in there else f"I put another fix in after that one, {self.user}. Say \"take your fix out\" for the last one first."
        try:
            trouble = self._swap("unfix", job, "before", "Everything is as it was before it.")
        except OSError as e:
            trouble = f"Nothing has changed. {failures.caught(e)}"
        if trouble:
            return trouble
        self.faults.give_up(job["fault"]["code"])
        return f"Taking it out, {self.user}. I'll be back in a minute or so."

    # ---------- making one ----------
    def _make_way(self, job: dict):
        """The user is back, or a game has started: what nobody asked for now waits between two steps until they have gone again."""
        waiting = False
        while job.get("asked_for") != "now" and (self.engaged() or self.idle() < BACK or not self.plugged()) and job in self.jobs and not self._closing:
            if not waiting and self._up:
                self._up.off()
            waiting = True
            time.sleep(PAUSE)
        if waiting and self._up:
            self._up.on()

    def _at(self, job: dict, doing: str):
        self._make_way(job)
        with self._lock:
            job["at"] = doing
            if job not in self.jobs or self._closing:
                raise Trouble("closed")
            self._save()

    def _source(self, to: Path):
        """The version he is, tests and all: out of git, or from the page an installed copy was released on."""
        from . import release

        got = release.installed(self.root)
        if got:
            return download(got["repository"], f"refs/tags/v{got['version']}", to)
        done = subprocess.run([self.updates.git or "git", "-C", str(self.root), "archive", "--format=zip", "--prefix=jarvis/", "-o", str(to), "HEAD"], capture_output=True, timeout=120, stdin=subprocess.DEVNULL, **_quiet())
        if done.returncode:
            raise Trouble("source", done.stderr.decode("utf-8", "replace")[-200:])

    def _copy(self, job: dict, work: Path, name: str) -> tuple[Path, dict[str, str]]:
        """A copy of him as he is here, with the fixes that are in."""
        copy = work / name
        unpack(work / "before.zip", copy)
        with self._lock:
            fixed = {n for j in self.there() for n in j["files"]}
        for n in fixed:
            (copy / n).write_bytes(_plain(self._mine(n)))
        # What is on that way has to be what runs here, or the places say nothing, and it would be put right in the wrong code.
        if odd := next((p["file"] for p in job["fault"]["places"] if not (copy / p["file"]).is_file() or _sum((copy / p["file"]).read_bytes()) != _sum(self._mine(p["file"]))), None):
            raise Trouble("source", odd)
        return copy, {at.relative_to(copy).as_posix(): hashlib.sha256(at.read_bytes()).hexdigest() for at in copy.rglob("*") if at.is_file()}

    def _do(self, job: dict):
        up = self._up = self.awake() if self.awake and job.get("asked_for") != "now" else None
        try:
            if up:
                up.on()
            self._make(job)
        finally:
            self._up = None
            if up:
                up.off()

    def _make(self, job: dict):
        if job["version"] != self.faults.version:
            raise Trouble("moved")
        self._clear(job)
        if (self.folder / job["ref"]).exists():  # Windows keeps what a program still holds
            job["ref"] = uuid.uuid4().hex[:8]
        work = self.folder / job["ref"]
        work.mkdir(parents=True)
        self._at(job, "making a copy of myself to work in")
        self.source(work / "before.zip")
        copy, sums = self._copy(job, work, "jarvis")
        was, _ = self._copy(job, work, "before")

        def old(name: str) -> bytes:
            return (was / name).read_bytes() if name in sums else b""
        told, files, diff, checked = self._write(job, work, copy, was, sums, old)
        test = self._test_of(job)
        mine = {n: d for n, d in files.items() if n != test}
        olds = {n: old(n) for n in mine}
        for n in ("jarvis", "before", "home"):
            shutil.rmtree(work / n, ignore_errors=True)
        for which, what in (("after", files), ("before", olds)):
            for n, d in what.items():
                (work / which / n).parent.mkdir(parents=True, exist_ok=True)
                (work / which / n).write_bytes(d)
        (work / "before.zip").unlink(missing_ok=True)
        (work / "change.diff").write_text(diff, encoding="utf-8")
        words = lambda key, most: re.sub(r"[`*_#\[\]<>]|https?://\S+", "", " ".join(str(told.get(key) or "").split()))[:most]
        with self._lock:
            if job not in self.jobs or self._closing:
                raise Trouble("closed")
            job.update(state="asking", told=False, ended=self.now().isoformat(timespec="seconds"), title=words("title", 70) or "An error in my own code", wrong=words("wrong", 400) or "Something in my own code failed",
                       summary=words("summary", 400) or "It no longer fails there", files={n: {"before": _sum(olds[n]), "after": _sum(d)} for n, d in mine.items()}, test=test, checked=checked)
            self._save()

    @staticmethod
    def _test_of(job: dict) -> str:
        return f"tests/test_fix_{job['ref']}.py"

    def _write(self, job: dict, work: Path, copy: Path, was: Path, sums: dict, old):
        """Have it made, looked at, tested and put right. (what the model says of it, the files, the difference, how it was tested)."""
        fault, test, last = job["fault"], self._test_of(job), job["fault"]["places"][-1]
        shown = self.faults.told(fault)
        prompt = PROMPT.format(fault=shown, times="once" if fault["times"] == 1 else f"{fault['times']} times", doing=fault["doing"], test=test, last=f"{last['in']} in {last['file']}", files=MOST_FILES, lines=MOST_LINES, told=TOLD)
        why = "nothing"
        for go in range(ROUNDS):
            self._at(job, "looking for the cause" if not go else "putting right what the tests found")
            job["by"] = self.service()
            self.edit(prompt, copy, 60 * self.minutes, self._stopper(job))
            told = _told_by(copy)
            files = changed(copy, sums, old)
            if not set(files) - {test}:
                raise Trouble("nothing", str(told.get("cannot") or ""))
            why, trouble = self._looked_at(files, test, old, self._extra(copy, sums, files))
            if not trouble:
                self._at(job, "testing it")
                why, trouble, checked = self._tested(job, work, copy, was, files, test)
                if not trouble:
                    return told, files, as_diff(files, old), checked
            for left in self._extra(copy, sums, files):  # by the tests
                (copy / left).unlink(missing_ok=True)
            prompt = PUT_RIGHT.format(fault=shown, trouble=trouble, test=test, told=TOLD, said=json.dumps({k: told.get(k) for k in ("title", "wrong", "summary")}, ensure_ascii=False))
        raise Trouble(why)

    @staticmethod
    def _extra(copy: Path, sums: dict, files) -> set[str]:
        """What `changed` passes over, such as a compiled file, which Python would load all the same."""
        return {n for at in copy.rglob("*") if at.is_file() or at.is_symlink() for n in [at.relative_to(copy).as_posix()] if n not in sums and n not in files and n != TOLD}

    @staticmethod
    def _looked_at(files: dict[str, bytes | None], test: str, old, extra=()) -> tuple[str, str]:
        """(why it can't be taken as it is, all of it in words for the model). Before anything of it runs."""
        mine = {n: d for n, d in files.items() if n != test}
        if odd := [n for n, d in mine.items() if d is None or not old(n) or out_of_bounds(n, kept_from_him)]:
            return "his", f"These are not yours to change, add or delete. Put them back as they were: {', '.join(odd[:10])}"
        if extra:
            return "his", f"These were not there before. Take them out again: {', '.join(sorted(extra)[:10])}"
        lines = sum(x.startswith(("+", "-")) and not x.startswith(("+++ ", "--- ")) for x in as_diff(mine, old).splitlines())
        if len(mine) > MOST_FILES or lines > MOST_LINES or len(added(as_diff(files, old)).splitlines()) > 4 * MOST_LINES:
            return "big", f"It changes {len(mine)} files and {lines} lines of the program, which is more than a fix may."
        if not files.get(test):
            return "again", f"There is no {test}. Write the test in which the error happens."
        found = [x for n, d in mine.items() for x in objections(n, old(n), d)] + objections_to_test(test, files[test], kept_from_him)
        return ("far", "\n".join(found)) if found else ("", "")

    def _tested(self, job: dict, work: Path, copy: Path, was: Path, files: dict, test: str) -> tuple[str, str, str]:
        tools = self.folder / "pytest"
        self.tools(tools)
        run = lambda at, tests, how="strict": self.test(at, tests, tools, minutes=TEST_MINUTES, on_start=self._stopper(job), guard=(how, self.root))
        fault, last = job["fault"], job["fault"]["places"][-1]
        (was / test).write_bytes(files[test])
        try:
            failed, said = run(was, [test])
        finally:
            try:
                (was / test).unlink()
            except OSError:
                pass
        if not failed or (fault["kind"] != "Error" and fault["kind"] not in said) or last["file"].rpartition("/")[2] not in said:
            what = "it passes there" if not failed else f"it fails there in another way:\n{said[-3000:]}"
            return "again", f"Without your change, {test} should fail by this same {fault['kind']} coming through {last['in']} in {last['file']}, but {what}", ""
        failed, said = run(copy, [test])
        if failed:
            return "again", f"With your change, {test} still fails:\n{said[-4000:]}", ""
        tests = [t for t in tests_for(copy, files) if t != test]
        failed, said = run(copy, tests, "loose") if tests else (set(), "")
        already = run(was, sorted({t.split("::")[0] for t in failed}), "loose")[0] if failed else set()  # some may fail on this computer whatever is changed
        if new := sorted(failed - already):
            return "tests", "These tests passed before and fail now:\n" + "\n".join(new[:20]) + f"\n\nThe end of what they said:\n{said}", ""
        return "", "", (f"In a copy, a new test made the same error happen, and with the fix it doesn't. {len(tests)} test files that have to do with it were run as well"
                        + (f"; {len(failed)} of their tests fail on this computer without the fix too, and no others do." if failed else ", and found nothing wrong."))

    def _failed(self, job: dict, e: Exception):
        kind = getattr(e, "kind", "") or ""
        print(f"[fixes] {e.__class__.__name__} {kind}: {str(e)[:300]}")
        if job in self.jobs and not self._closing and self._wait_out(job, e):
            self._clear(job)
            return
        with self._lock:
            if self._closing and job in self.jobs:
                return  # resume sees to it
            if job in self.jobs:
                self.faults.tried(job["fault"]["code"])
                job.update(state="failed", told=not job.get("asked_for"), ended=self.now().isoformat(timespec="seconds"), why=kind or failures.kind(e),
                           said=" ".join(re.sub(r"[`*_#\[\]<>]", "", str(e)).split())[:200] if kind == "nothing" and str(e) != kind else "")
                self._save()
        self._clear(job)

    def _clear(self, job: dict):
        shutil.rmtree(self.folder / job["ref"], ignore_errors=True)


def _begin(sentence: str) -> str:
    """A sentence without its full stop."""
    return sentence.strip().rstrip(".")


def make_fixes(cfg, services, updates) -> Fixes | None:
    """From `fixes:` in config.yaml. None when it is off, or he can't change his own files."""
    from . import supervisor
    from .lessons import Awake
    from .services import CLAUDE
    from .updates import running

    c = cfg.raw.get("fixes") or {}
    route = cfg.routes.get(str(c.get("route") or "coding"))
    if updates is None or not c.get("enabled", True) or route is None:
        return None
    # Claude alone: what edits files for ChatGPT can run commands as well, before anybody has looked, and read his logs.
    pick = lambda: services.options(route).get(CLAUDE)
    if pick() is None:
        return None

    def edit(prompt: str, folder: Path, timeout: float, on_start):
        r = pick()
        if r is None:
            raise Trouble("missing")
        services.claude.edit(prompt, folder=folder, model=r.model, effort=r.effort, timeout=timeout, on_start=on_start)
    workspace, quiet = cfg.path(cfg.codex.get("workspace", "./workspace")), cfg.raw.get("headsup") or {}
    faults = Faults(supervisor.ROOT, workspace / ".jarvis_faults.json", version=running() or "", left_alone=lambda n: out_of_bounds(n, kept_from_him))
    it = Fixes(faults, updates, root=supervisor.ROOT, folder=workspace / "fixes", edit=edit, service=lambda: CLAUDE, minutes=float(c.get("minutes", MINUTES)), awake=Awake, path=workspace / ".jarvis_fixes.json",
               user=str(cfg.raw.get("user_name", "sir")), quiet_from=quiet.get("quiet_from", "23:00"), quiet_until=quiet.get("quiet_until", "07:00"))
    it.nights = lambda: str((cfg.raw.get("fixes") or {}).get("nights") or "ask").lower()
    it.settle()
    return it
