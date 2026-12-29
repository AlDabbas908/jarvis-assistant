"""What he was in the middle of when he was cut off by a crash or a power cut, so that he can say so once he is back:
"I stopped unexpectedly, sir, and I'm back. I was cut off at "what's the weather". Say try again, and I'll do it."

While he answers something, what was asked is in workspace/.jarvis_doing.json, with whatever else is going on (a quiz, something read aloud).
It is gone as soon as he is done, and when he is closed as usual. supervisor.py starts him again and says so in workspace/updates/fell.json.

- Nothing is done again by itself. "Try again" does it, except for a message that was going out: it may have gone, so the user is asked to look.
- What has a list of its own says itself that it was cut off, or carries on: research, skills, lessons, vaults, messages to send later, timers.
- Said once, when the user is there. With nothing cut off he only mentions it to someone who was there to miss him.
"""
from __future__ import annotations

import json
import re
import sys
import threading
import time
from pathlib import Path

from .secrets_out import without_secrets

TOO_OLD = 24 * 3600       # seconds after which what he was doing is no news
WAITS = 12 * 3600         # how long he waits for a good moment to say what was cut off
WAITS_FOR_NOTHING = 120   # and that he was gone for a moment, with nothing cut off
LONG = 90                 # characters of a request that are said again
LOOK_EVERY = 3
# Not every message waits for a yes, and one asked for in the same breath may have gone too: none of these is offered again.
_SENDS = re.compile(r"\b(?:send|sends|sending|reply|replies|forward|message|text|tell|ask|let|say|write|submit|hand|turn in|post|share|invite|buy|order|book|pay|call|delete|move)\b(?! (?:me|us)\b)", re.I)
# "Tell me" can be answered again. "Buy me" and "send me" may already have taken effect.
_MAY_HAVE_ACTED = re.compile(r"\b(?:buy|purchase|order|book|pay|send|forward|mail|e-?mail|message|text|post|share|invite|submit|delete|remove|move)\b", re.I)

_ASKED = re.compile(r"(?:did you (?:just )?(?:crash|restart|die|stop working|shut down|go down|close)(?: just now| again| by yourself| on me)*|have you (?:just )?(?:crashed|restarted)(?: again)?|"
                    r"why did you (?:just )?(?:crash|restart|die|disappear|stop working|shut down|go down|close)(?: just now| again| by yourself| on me)*|"
                    r"what (?:was|got) (?:cut off|interrupted)|what were you (?:doing|in the middle of|working on) when you (?:crashed|stopped|died|were cut off|went down|disappeared|closed))")

_all: list[Doing] = []


def may_send(text: str) -> bool:
    """Even a partly completed request like this mustn't be repeated blindly."""
    return bool(_SENDS.search(text))


class Doing:
    def __init__(self, path: Path | None, fell_file: Path | None = None, now=time.time):
        """path: None keeps nothing. fell_file: where the supervisor says that he stopped by himself."""
        self.path, self.now, self.began = path, now, now()
        self.said = ""                      # what he told of it
        self._lock, self._now, self._going, self._written = threading.Lock(), None, [], None
        self.before = self._read(path)      # {"now": {...}, "going": [...]}, from the one before him
        if path and not self.before and path.exists():
            self._write()
        self.fell = self._read(fell_file)   # {"at", "code", "times", "stayed"}
        if fell_file:
            try:
                fell_file.unlink(missing_ok=True)
            except PermissionError as e:
                if getattr(e, "winerror", None) not in (5, 32):
                    raise
                # Windows can still have the note open. Losing the next start would be worse than saying it twice.
        if self.now() - float(self.fell.get("at") or 0) > TOO_OLD:
            self.fell = {}
        _all.append(self)

    def _read(self, path: Path | None) -> dict:
        """What there is, or {} without anything worth telling."""
        try:
            d = json.loads(path.read_text(encoding="utf-8")) if path and path.exists() else {}
            if not isinstance(d, dict):
                return {}
            if sys.platform == "win32" and path != self.path:
                # Only the supervisor's numeric exit record belongs in the log.
                if not (type(d.get("code")) is int and type(d.get("times")) is int and d["times"] > 0
                        and type(d.get("stayed")) is bool and type(d.get("at")) in (int, float)
                        and 0 <= self.now() - d["at"] < TOO_OLD):
                    return {}
                return {k: d[k] for k in ("at", "times", "code", "stayed")}
            if sys.platform != "win32" and ("code" in d or "stayed" in d):
                return d
            # He may have been cut off again before he could tell of the last time.
            d = d if d.get("now") or d.get("going") else d.get("before") or {}
            if sys.platform == "win32":
                was, going = d.get("now"), d.get("going", [])
                if was is not None and not (isinstance(was, dict) and isinstance(was.get("text"), str)
                                            and isinstance(was.get("source"), str) and type(was.get("sending")) is bool
                                            and type(was.get("sends")) is bool):
                    return {}
                if not isinstance(going, list) or not all(isinstance(g, str) for g in going):
                    return {}
            at = float(d.get("at") or 0)
            fresh = 0 <= self.now() - at < TOO_OLD
            return {k: d[k] for k in ("at", "now", "going") if d.get(k)} if fresh and (d.get("now") or d.get("going")) else {}
        except (OSError, ValueError, TypeError, AttributeError, OverflowError) as e:
            print(f"[cut off] {path.name} couldn't be read: {e.__class__.__name__}")
            return {}

    # ---------- while he works ----------
    def _write(self):
        """Only when something has changed, and quickly: this is in the way of every answer."""
        now = {"now": self._now, "going": self._going, "before": self.before if not self.said else None}
        if not self.path or now == self._written:
            return
        try:
            if any(now.values()):
                self.path.parent.mkdir(parents=True, exist_ok=True)
                new = self.path.with_suffix(".tmp")
                new.write_text(json.dumps({"at": self.now(), **now}, ensure_ascii=False), encoding="utf-8")
                new.replace(self.path)
            else:
                self.path.unlink(missing_ok=True)
            self._written = now
        except OSError as e:
            print(f"[cut off] {e.__class__.__name__}: {e}")

    def begin(self, text: str, source: str, *, private: bool = False, sending: bool = False):
        """He starts on a request. private: its words aren't kept. sending: it may be the yes that sends something."""
        with self._lock:
            self._now = {"text": "" if private else without_secrets(text)[:400], "source": source, "sending": sending, "sends": may_send(text)}
            self._write()

    def end(self):
        with self._lock:
            self._now = None
            self._write()

    def look(self, going: list[str]):
        """What else is going on, in words that fit after "I was"."""
        with self._lock:
            if going != self._going:
                self._going = list(going)
                self._write()

    def close(self):
        """He is closed as usual, so nothing was cut off that the user doesn't know of."""
        with self._lock:
            self._now, self._going = None, []
            self._write()
            self.path = None

    # ---------- once he is back ----------
    @property
    def news(self) -> bool:
        return bool(self.fell or self.before)

    @property
    def cut_off(self) -> bool:
        return bool(self.before)

    def again(self) -> str | None:
        """The request that "try again" may ask once more."""
        was = self.before.get("now") or {}
        if sys.platform == "win32" and _MAY_HAVE_ACTED.search(was.get("text") or ""):
            return None
        return was.get("text") or None if not was.get("sending") and not was.get("sends") and was.get("source") in ("voice", "typed") else None

    def tell(self, user: str = "sir") -> str:
        """What to say of it, or "" for nothing."""
        if not self.news:
            return ""
        times = int(self.fell.get("times") or 1)
        if self.fell.get("stayed"):
            said = [f"I stopped unexpectedly {times} times in a short while, {user}, so I stayed closed until you opened me."]
        elif self.fell:
            said = [f"I stopped unexpectedly{', again' if times == 2 else f' for the {_nth(times)} time' if times > 2 else ''}, {user}, and I'm back."]
        else:
            said = [f"Last time I was cut off without warning, {user}."]
        was, going = self.before.get("now") or {}, [str(g) for g in self.before.get("going") or []]
        words = str(was.get("text") or "").strip()
        words = words if len(words) <= LONG else words[:LONG].rsplit(" ", 1)[0] + "..."
        if was.get("source") == "signing":
            said.append("I'm not sure whether the signed copy was saved. Check beside the original before trying again.")
        elif was.get("sending"):
            said.append("Something may have been on its way to someone just then, and I can't tell whether it went. Have a look before you send it again.")
        elif was and was.get("source") == "schedule":
            said.append("I was in the middle of one of your repeating jobs.")
        elif words:
            said.append(f"I was cut off at \"{words.rstrip(' .?!')}\"." + (" Some of it may be done already. Say try again if you still want it." if self.again() else " Have a look whether it's done before you ask again."))
        elif was:
            said.append("I was in the middle of something you'd asked.")
        if going:
            said.append(f"I was {'also ' if was else ''}{' and '.join([', '.join(going[:-1]), going[-1]] if len(going) > 1 else going)}.")
        return " ".join(said)

    def told(self, said: str):
        with self._lock:
            self.said = said
            self._write()

    def handle(self, text: str, user: str = "sir") -> str | None:
        """ "Did you crash?", "what was cut off?" text: tidied, in small letters."""
        if not _ASKED.fullmatch(text):
            return None
        said = self.said or self.tell(user)
        if said:
            self.told(said)
            return said
        from .recovery import clock

        return f"Not that I know of, {user}. I've been here since {clock(self.began)}."


def _nth(n: int) -> str:
    return {3: "third", 4: "fourth"}.get(n, f"{n}th")


def going_on(brain) -> list[str]:
    """What he is in the middle of besides a request, of what doesn't come back by itself."""
    a, on = brain.actions, []
    if brain.debating():
        on.append(f"in the middle of practising {brain.partner.side.language} with you" if getattr(brain, "partner", None) and brain.partner.on else "in the middle of a debate with you")
    elif brain.quizzing():
        on.append("in the middle of your quiz")
    if brain.dictation and brain.dictation.on:
        on.append("typing what you said")
    if brain.aloud and brain.aloud.on:
        on.append("reading something aloud")
    if getattr(brain, "recordings", None) and brain.recordings.take:
        on.append("recording your screen")
    pending = a.pending if a and a.awaiting() else None
    if pending and pending.sending and not pending.parked:
        on.append("waiting for your yes to a message, which hasn't gone")
    return on


def close_all():
    """However he is closed (main.py), as long as it is on purpose."""
    for d in _all:
        d.close()


def make_doing(cfg) -> Doing:
    from . import supervisor

    return Doing(cfg.path(cfg.codex.get("workspace", "./workspace")) / ".jarvis_doing.json", supervisor.folder(supervisor.ROOT) / "fell.json")
