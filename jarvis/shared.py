"""One memory on two computers: what Jarvis knows about the user, their spoken notes and diary, reminders and repeating jobs.

How it travels: Syncthing keeps one private folder the same on both (syncthing.py). It goes straight from one to the
other, encrypted, and to no server, repository or vault. Each computer writes only its own two files there and reads the
other's, so there is never a conflict:

- <id>.json: everything shared, as records {part: {key: {t, by, v}}}. The newest t wins. v is None once it is gone, so
  what is forgotten on one computer is forgotten on the other, and its words are in neither file.
- <id>.beat.json: a sign of life once a minute, with when that computer was last used.

Nothing else in Jarvis has to report a change: every few seconds each part is compared with how it was (step).

Something that is due is said once, by the computer that was used last (turn), or once both have been left, by one that
can reach the user's phone (phone_alerts.py). Both work that out from the same signs of
life, 20 seconds old, so they agree. The other one waits, and speaks up after GRACE only if it hears of nobody having done
it: with no connection between them it may be said twice, which is better than not at all. A repeating job that does
something, rather than say something, runs only on the computer it was set on. So does a message set to go later (later.py).

Sign-ins, settings, names of contacts, learned pipelines and what is open on the screen are not shared.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import secrets
import shutil
import threading
import time
import uuid
from datetime import datetime
from pathlib import Path

from .request_words import after_preface
from . import unreadable
from .actions.runner import confirm_reply
from .mac import IS_MAC
from .personality import normalize
from .phone_alerts import LEFT_AFTER
from .syncthing import OURS, NoSyncthing, Syncthing

EVERY = 3.0             # seconds between looks
BEAT = 60.0             # and between signs of life
ALIVE = 150.0           # a sign of life older than this is no sign of life
AGREED = 20.0           # how old a sign of life has to be before both computers are sure to have it
GRACE = 30.0            # how long one waits for the other to say something first
SETTLE = 45.0           # after starting or waking up: time for the other's news to arrive
ASLEEP = 30.0           # a gap this long between looks means the computer slept
JUST_SET = 300.0        # what was set this shortly before it is due is said where it was set
CHECK = 60.0            # how often who the folder is shared with is looked at
KEEP_GONE = 180 * 86400.0
KEEP_SAID = 14 * 86400.0
ASKING = 90.0

_FILE = re.compile(r"([0-9a-f]{12})(\.beat)?\.json")
_IT = r"(?:(?:your|you're|my|the|our) )?(?:whole |entire )?(?:memory|memories|notes|reminders|notes and reminders|memory and reminders|memory,? notes and reminders|brain)|what you (?:know|remember)(?: about me)?|yourself|everything you know(?: about me)?"
_OTHER = r"(?:my |the |your )?(?:other )?(?:mac(?: ?book)?(?: air| pro)?|pc|computers?|laptop|windows(?: pc| computer)?|one|both(?: my)? computers)"
_COMPUTER = r"(?:(?:my |the |your )?(?:other )?(?:mac(?: ?book)?(?: air| pro)?|(?:windows )?pc|(?:windows )?computer|(?:windows )?laptop|one)|this (?:one|computer|pc|mac|laptop))"
_BOTH = r"(?:both )?(?:my |the )?(?:two )?(?:computers|laptops|macs)"
_SHARE = re.compile(rf"(?:(?:share|sync|synchroni[sz]e|link|connect) (?:{_IT})|sync) (?:with|to|on|onto|between|across|over)(?: both)? {_OTHER}|"
                    rf"(?:use|have) the same memory on (?:both|all)(?: of)?(?: my)? computers|(?:share|sync) (?:(?:your|you're|the) )?(?:memory|memories)|"
                    rf"(?:share|sync|synchroni[sz]e|link|connect) (?:(?:{_IT}) (?:between|across|on|over) )?(?:{_BOTH}|{_COMPUTER} (?:and|with|to) {_COMPUTER})(?: together| up)?")
_STOP = re.compile(rf"(?:stop|quit|end|no more|turn off|switch off) (?:sharing|syncing|synchroni[sz]ing|linking) (?:{_IT})(?: (?:with|to|on|between|across) {_OTHER})?|"
                   rf"(?:unlink|disconnect) (?:{_IT}) from {_OTHER}")
_STATUS = re.compile(rf"(?:is|are) (?:{_IT}) (?:shared|synced|linked|in sync)(?: (?:with|to|on|between|across) {_OTHER})?|are my(?: two)? computers (?:in sync|linked|synced)|"
                     rf"(?:do|are) you (?:share|sync|sharing|syncing) (?:{_IT})(?: (?:with|to|on|between|across) {_OTHER})?")
_NUMBERS = {w: i for i, ws in enumerate(("one first 1", "two second 2", "three third 3", "four fourth 4", "five fifth 5", "six sixth 6", "seven seventh 7", "eight eighth 8", "nine ninth 9")) for w in ws.split()}


# Said around it out loud: "Alright, I'll share your memory with my other computer". Any other word there may make it something else.
_AROUND = set("alright all right ok okay so well then now yes yeah yep sure fine good great um uh oh actually please just jarvis friday sir hey and go ahead again "
              "i i'll i'd i'm will would want wanna like need gonna going to you you'd can could should we we'll let let's lets me try have".split())
_AFTER = re.compile(r"(?: (?:please|now|jarvis|friday|sir|too|as well|then|again|for me|okay|ok|right now|thanks|thank you))+$")


def _bare(t: str) -> str:
    """What is asked for, without the words around it. t: normalized."""
    t = _AFTER.sub("", t)
    words = t.split()
    for i in range(min(len(words), 10)):
        rest = " ".join(words[i:])
        if any(p.fullmatch(rest) for p in (_SHARE, _STOP, _STATUS)):
            return rest
        if words[i] not in _AROUND:
            break
    return t


def about_memory(t: str) -> bool:
    """Whether this is about sharing what he knows, and so not about a file. t: normalized."""
    t = _bare(t)
    return any(p.fullmatch(t) for p in (_SHARE, _STOP, _STATUS))


def _key(*words: str) -> str:
    return hashlib.sha1("|".join(words).encode()).hexdigest()[:16]


# ---------- what is shared ----------
class Part:
    """One kind of thing. read() gives {key: value}, or None if it can't be told just now. write({key: value, or None for gone})."""
    def __init__(self, it):
        self.it = it

    def ready(self) -> bool:
        """Whether this is a moment to put changes in."""
        return True

    def apart(self, me: str):
        """The two computers no longer share: let go of what is the other one's to do."""


class Facts(Part):
    """What he has picked up about the user (memory.py)."""
    name = "facts"

    def read(self):
        return self.it.shareable()

    def write(self, changes):
        self.it.take_in(changes)

    def ready(self):
        return self.it.settled()


class Corrected(Part):
    """What the user has corrected (corrections.py)."""
    name = "corrections"

    def read(self):
        return self.it.shareable()

    def write(self, changes):
        self.it.take_in(changes)

    def ready(self):
        return self.it.settled()


class Liked(Corrected):
    """How the user likes things written (taste.py)."""
    name = "taste"

    def ready(self):
        return True


class NoteLines(Part):
    """The lines of notes.md, each with its heading. Its comments and the order of the lines aren't shared."""
    name = "notes"

    def __init__(self, it, ready=lambda: True):
        super().__init__(it)
        self.ready = ready  # "forget that" and "put that back" swap in the whole file

    @staticmethod
    def lines(raw: str):
        """(index, heading, line) of each that says something."""
        heading, comment = "", False
        for i, line in enumerate(raw.splitlines()):
            comment = comment or "<!--" in line
            if comment:
                comment = "-->" not in line
            elif line.startswith("#"):
                heading = line.lstrip("# ").strip()
            elif line.strip():
                yield i, heading, line.strip()

    def read(self):
        try:
            raw = unreadable.plain(self.it.path)
        except FileNotFoundError:
            return {}
        except (OSError, UnicodeDecodeError):
            return None
        return {_key(h.lower(), line): {"under": h, "line": line} for _, h, line in self.lines(raw)}

    def write(self, changes):
        raw = self.it._raw()
        there = {_key(h.lower(), line): i for i, h, line in self.lines(raw)}
        gone = {there[k] for k, v in changes.items() if v is None and k in there}
        lines = [line for i, line in enumerate(raw.splitlines()) if i not in gone]
        for k, v in changes.items():
            if v is None or k in there:
                continue
            under, line = " ".join(str(v["under"]).split()), " ".join(str(v["line"]).split())
            head = next((i for i, x in enumerate(lines) if x.startswith("#") and x.lstrip("# ").strip().lower() == under.lower()), None) if under else -1
            if head is None:
                lines += ["", f"# {under}", "", line]
                continue
            end = next((i for i in range(head + 1, len(lines)) if lines[i].startswith("#")), len(lines))
            last = max((i for i in range(head + 1, end) if lines[i].strip()), default=head)
            lines[last + 1:last + 1] = ["", line] if last == head and head >= 0 else [line]
        new = "\n".join(lines) + "\n"
        if new != raw:
            self.it.put(new)
            self.it._before = None  # what "forget that" would put back is no longer how it was


class SpokenNotes(Part):
    """ "Note this down" (my_notes.py). Only the notes themselves: the file stays where each computer has it."""
    name = "my_notes"

    def read(self):
        from .actions.pc import ActionError

        try:
            return self.it.snapshot()
        except ActionError:
            return None

    def write(self, changes):
        for at, text in changes.items():
            # The other computer can have restored this text from a file. The
            # shared format contains only the words, so treat them as data here too.
            self.it.put(at, text, restored=True)


class Once(Part):
    """Timers, alarms and reminders that come once. A shutdown that is set, or the end of a study session, is this computer's own."""
    name = "reminders"
    KINDS = ("timer", "alarm", "reminder")

    @staticmethod
    def key(r) -> str:
        return _key(r.kind, r.instant or r.due, r.what)

    def read(self):
        return {self.key(r): {"due": r.due, "kind": r.kind, "what": r.what, **({"instant": r.instant} if r.instant else {}), **({"restored": True} if r.restored else {})} for r in list(self.it.items) if r.kind in self.KINDS and not r.private}

    def write(self, changes):
        from .reminders import Reminder

        new = [Reminder(str(v["due"]), str(v["kind"]), str(v["what"]), instant=str(v.get("instant", "")), restored=v.get("restored") is True) for v in changes.values() if v and v["kind"] in self.KINDS]
        self.it.take_in([r for r in new if r.at], lambda r: not r.private and r.kind in self.KINDS and self.key(r) in changes)


class Jobs(Part):
    """The jobs that repeat. When each is next due is worked out on each computer."""
    name = "jobs"

    def __init__(self, it, me: str):
        super().__init__(it)
        self.me = me

    def read(self):
        return self.it.shareable(self.me)

    def write(self, changes):
        self.it.take_in(changes)

    def apart(self, me):
        self.it.only(me)


class LaterMessages(Part):
    """Messages set to go at a later time (later.py). Only the computer one was set on sends it, and only that one has the number or address."""
    name = "later"

    def __init__(self, it, me: str):
        super().__init__(it)
        self.me = me

    def read(self):
        return self.it.shareable(self.me)

    def write(self, changes):
        self.it.take_in(changes, self.me)

    def apart(self, me):
        self.it.only_mine()


class Said(Part):
    """Heads-ups that have been given, so the other computer doesn't give them too."""
    name = "said"

    def read(self):
        return dict(self.it.said)

    def write(self, changes):
        self.it.take_in({k: str(v) for k, v in changes.items() if v})


class Places(Part):
    """Where home and the other places he works out drives to are (leaving.py). The key for the traffic isn't shared."""
    name = "places"

    def read(self):
        return {k: dict(v) for k, v in list(self.it.places.items())}

    def write(self, changes):
        self.it.take_in(changes)


class SchoolBag(Part):
    """What is packed for which lesson or day (school_bag.py)."""
    name = "bag"

    def read(self):
        return self.it.shareable()

    def write(self, changes):
        self.it.take_in(changes)


class TrackerList(Part):
    """What he tracks for the user, such as uni applications (trackers.py)."""
    name = "trackers"

    def read(self):
        return self.it.shareable()

    def write(self, changes):
        self.it.take_in(changes)


class RunOutDates(Part):
    """When the user's passport, warranties and forms run out (run_out.py)."""
    name = "run_out"

    def read(self):
        return self.it.shareable()

    def write(self, changes):
        self.it.take_in(changes)


class StoredTexts(Part):
    """One record per named text, including its open gaps and formatting."""
    name = "reusable_texts"

    def read(self):
        return self.it.shareable()

    def write(self, changes):
        self.it.take_in(changes)


class TeamWork(Part):
    """Who does what in the user's group projects (group_projects.py)."""
    name = "group_projects"

    def read(self):
        return self.it.shareable()

    def write(self, changes):
        self.it.take_in(changes)


class SharedBills(Part):
    """Who owes whom between the user and their friends (bills.py). Each bill is a thing of its own, so what is noted on both computers adds up."""
    name = "bills"

    def read(self):
        return self.it.shareable()

    def write(self, changes):
        self.it.take_in(changes)


class Setups(Part):
    """Which apps and settings each computer has (new_pc.py). Each looks at itself."""
    name = "setups"

    def read(self):
        return self.it.shareable()

    def write(self, changes):
        self.it.take_in(changes)


class DiaryDays(Part):
    """The few lines about each day (diary.py). Each computer writes its own."""
    name = "diary"

    def read(self):
        return self.it.shareable()

    def write(self, changes):
        self.it.take_in(changes)


class Rang(Part):
    """The times a repeating reminder has been said. it: a dict, {job and time: when it was said}."""
    name = "rang"

    def read(self):
        return dict(self.it)

    def write(self, changes):
        self.it.update({k: v for k, v in changes.items() if v})


FOR_GOOD = ("said", "rang")  # in these, being there is what matters, and they are dropped in time


class Shared:
    def __init__(self, path: Path, folder: Path, user: str = "sir", *, syncthing=Syncthing, clock=time.time, mac: bool = IS_MAC):
        """path: what is kept on this computer only. folder: the one that is the same on both."""
        self.path, self.folder, self.user, self.syncthing, self.clock, self.mac = Path(path), Path(folder), user, syncthing, clock, mac
        self.parts: list = []
        self.used = lambda: 0.0        # when this computer was last used by the user; set by main
        self.phone = lambda: False     # whether alerts go to the user's phone from here; set by main
        self.lock = threading.Lock()   # held while a request is dealt with: nothing is put in meanwhile. Set by main
        self.rang = Rang({})
        self.card: dict | None = None
        self.trouble = ""              # speakable: why nothing is being shared though it should be
        self.records: dict = {}
        self.theirs: dict[str, dict] = {}  # the other computer's records, and signs of life
        self.beats: dict[str, dict] = {}
        self.me, self.link = uuid.uuid4().hex[:12], None  # link: {folder, other, name}
        self._read: dict[str, tuple] = {}
        self._reaches = False          # the phone, as was last said there
        self._mine: list = []          # signs of life given: [when, last used]
        self._first = True
        self._unsent = False
        self._since = self._ticked = self._checked = 0.0
        self._open: tuple | None = None  # a question of his: (until, what it is, about what)
        self._guard = threading.RLock()
        self._wake, self._stop = threading.Event(), threading.Event()
        self._load()

    # ---------- what is kept ----------
    def _load(self):
        try:
            d = json.loads(self.path.read_text(encoding="utf-8")) if self.path.exists() else {}
            if re.fullmatch(r"[0-9a-f]{12}", str(d.get("me", ""))):
                self.me = d["me"]
            self.link, self.records = d.get("link") or None, dict(d.get("records") or {})
            self._unsent = True  # he may have been closed before the last change was passed on
        except (OSError, ValueError, TypeError, AttributeError, RecursionError, OverflowError):
            unreadable.keep(self.path, move=True)
            self.link, self.records = None, {}

    def _save(self):
        self._put(self.path, {"me": self.me, "link": self.link, "records": self.records})

    def _put(self, path: Path, d) -> bool:
        """Written beside our own file and swapped in whole, so the other computer never gets half of one."""
        new = self.path.with_name(f"{self.path.name}.new")
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            new.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
            os.replace(new, path)
            return True
        except OSError as e:  # Syncthing may be reading it: tried again at the next look
            print(f"(shared memory: {path.name} couldn't be written: {e})")
            return False

    @property
    def on(self) -> bool:
        return bool(self.link)

    # ---------- keeping the two the same ----------
    def step(self):
        """Pass on what has changed here, and take in what has changed there."""
        with self._guard:
            if not self.link:
                return
            now = self.clock()
            if now - self._ticked > ASLEEP:
                self._since = now
            self._ticked = now
            if now - self._checked >= CHECK:
                self._checked = now
                self._check()
            if self.trouble:
                return
            changed = self._look_here(now)
            self._look_there()
            if self._news() and self.lock.acquire(blocking=False):
                try:
                    changed |= self._look_here(now)  # before anything is put in, or a change made meanwhile would be lost
                    changed |= self._take_in()
                finally:
                    self.lock.release()
            self._first = False
            changed |= self._tidy(now)
            if changed:
                self._save()
            if changed or self._unsent:
                self._unsent = not self._put(self.folder / f"{self.me}.json", {"records": self.records})
            if not self._mine or now - self._mine[-1][0] >= BEAT:
                self._beat(now)

    def _check(self):
        """That the folder is still shared with the user's other computer and nobody else."""
        try:
            st = self.syncthing()
            if not self.beats:
                # He was asked on both computers before either had heard from the other: the first folder by name is the one.
                offer = next((o for o in st.offered() if o["id"] == self.link["other"] and o["folder"] < self.link["folder"]), None)
                if offer:
                    st.drop(self.link["folder"])
                    st.share(offer["folder"], self.folder, offer["id"])
                    self.link["folder"] = offer["folder"]
                    self._save()
            whom = st.with_whom(self.link["folder"])
        except NoSyncthing:
            self.trouble = ""  # it isn't running, so nothing is going anywhere
            return
        if whom == [self.link["other"]]:
            self.trouble = ""
            return
        self.trouble = ("the folder has been taken out of Syncthing" if whom is None else "the folder isn't shared with it any more" if not whom
                        else "Syncthing has that folder shared with some other computer too, so I've stopped")
        print(f"(shared memory: {self.trouble})")
        if whom:
            for name in (f"{self.me}.json", f"{self.me}.beat.json"):
                (self.folder / name).unlink(missing_ok=True)
            self._unsent, self._mine = True, []

    def forgot(self, name: str):
        """The user has just deleted some of this on the page of what he knows (known.py). Noted now, not at the next look: closing him
        straight after, or sharing that has stopped for the moment, mustn't bring it back from the records."""
        with self._guard:
            if not self.link:
                return
            if self._look_here(self.clock(), name):
                self._unsent = True
                self._save()
        self.soon()

    def _look_here(self, now: float, deleted: str = "") -> bool:
        """deleted: look at this part only, where what is missing is what the user deleted."""
        changed = False
        for part in self.parts:
            if deleted and part.name != deleted:
                continue
            there = part.read()
            if there is None:
                continue
            kept = self.records.setdefault(part.name, {})
            live = {k: r["v"] for k, r in kept.items() if r["v"] is not None}
            if self._first and not deleted and part.name in ("facts", "reminders", "jobs") and getattr(part.it, "unreadable", False):
                # Surviving rows (including a pause on learning) aren't a request to delete the rest on both PCs.
                missing = {k: v for k, v in live.items() if k not in there}
                if missing:
                    if part.name == "jobs":
                        # A damaged queue may have contained a pause. Don't restart actions from the other copy.
                        missing = {k: v if v.get("kind") in ("reminder", "alarm") else dict(v, paused=True) for k, v in missing.items()}
                    part.write(missing)
                    continue
            if live and not there and not deleted and (self._first or part.name in ("notes", "my_notes") and not part.it.path.exists()):
                part.write(live)  # a file that was lost isn't the user forgetting it all, on both computers
                continue
            for k, v in there.items():
                if k not in live or live[k] != v:
                    kept[k] = self._record(kept.get(k), now, v)
                    changed = True
            for k in live.keys() - there.keys():
                kept[k] = self._record(kept[k], now, None)
                changed = True
        return changed

    def _record(self, old: dict | None, now: float, v) -> dict:
        return {"t": max(now, old["t"] + 0.001 if old else 0.0), "by": self.me, "v": v}

    def _look_there(self):
        """Read the other computer's files, if they have changed."""
        try:
            files = list(self.folder.iterdir())
        except OSError:
            return
        for f in files:
            m = _FILE.fullmatch(f.name)
            if not m or m[1] == self.me:
                continue
            try:
                s = f.stat()
                stamp = (s.st_mtime_ns, s.st_size)
                if self._read.get(f.name) == stamp:
                    continue
                d = json.loads(f.read_text(encoding="utf-8"))
                if m[2]:
                    self.beats[m[1]] = {"beats": [(float(a), float(u)) for a, u in d["beats"]], "open": bool(d["open"]), "mac": bool(d.get("mac")), "phone": bool(d.get("phone"))}
                else:
                    self.theirs[m[1]] = {str(p): {str(k): {"t": float(r["t"]), "by": str(r["by"]), "v": r["v"]} for k, r in rs.items()} for p, rs in d["records"].items()}
                self._read[f.name] = stamp
            except (OSError, ValueError, KeyError, TypeError, AttributeError) as e:
                print(f"(shared memory: {f.name} couldn't be read: {e.__class__.__name__})")

    @staticmethod
    def _newer(a: dict, b: dict | None) -> bool:
        return b is None or (a["t"], a["by"]) > (b["t"], b["by"])

    @staticmethod
    def _over(part: str, r: dict, now: float) -> bool:
        if part == "diary":  # it goes back years, and so may a computer that was off when some of it was deleted
            return False
        return now - r["t"] > (KEEP_SAID if part in FOR_GOOD else KEEP_GONE) and (part in FOR_GOOD or r["v"] is None)

    def _news(self) -> list[tuple]:
        """What is newer there: (part, key, record)."""
        now = self.clock()
        limit = now + 86400  # a clock that is far ahead over there mustn't win for ever
        best: dict = {}
        for theirs in self.theirs.values():
            for part in self.parts:
                kept = self.records.get(part.name, {})
                for k, r in theirs.get(part.name, {}).items():
                    if k not in kept and self._over(part.name, r, now):
                        continue  # dropped here in time, by a computer that has been off since
                    if r["t"] < limit and self._newer(r, best.get((part.name, k)) or kept.get(k)):
                        best[part.name, k] = r
        return [(p, k, r) for (p, k), r in best.items()]

    def _take_in(self) -> bool:
        news, changed = self._news(), False
        for part in self.parts:
            mine = {k: r for p, k, r in news if p == part.name}
            if not mine or not part.ready():
                continue
            kept = self.records.setdefault(part.name, {})
            there = part.read()
            if there is None:
                continue
            changes = {k: r["v"] for k, r in mine.items() if there.get(k) != r["v"]}
            try:
                if changes:
                    part.write(changes)
            except Exception as e:  # tried again at the next look
                print(f"(shared memory: {part.name} couldn't be changed: {e.__class__.__name__}: {e})")
                continue
            kept.update(mine)
            changed = True
        return changed

    def _tidy(self, now: float) -> bool:
        changed = False
        for name, kept in self.records.items():
            old = [k for k, r in kept.items() if self._over(name, r, now)]
            for k in old:
                del kept[k]
                if name == "rang":
                    self.rang.it.pop(k, None)
                changed = True
        return changed

    def _beat(self, now: float, open: bool = True):
        self._mine, self._reaches = [*self._mine[-4:], [now, float(self.used())]], bool(self.phone())
        self._put(self.folder / f"{self.me}.beat.json", {"beats": self._mine, "open": open, "mac": self.mac, "phone": self._reaches})

    # ---------- saying things once ----------
    def turn(self, part: str, key: str, due: datetime) -> str:
        """Whether to say what is due: "now", "wait" (ask again in a second), or "never" (the other computer has)."""
        with self._guard:
            if not self.link or self.trouble or not self.beats:
                return "now"
            now, at = self.clock(), due.timestamp()
            newest = None
            for records in (self.records, *self.theirs.values()):
                r = records.get(part, {}).get(key)
                if r and self._newer(r, newest):
                    newest = r
            if newest and (newest["v"] is None) != (part in FOR_GOOD):
                return "never"
            if now - self._ticked > ASLEEP:  # just woken up, and the other's news hasn't been read
                return "wait" if self._running() else "now"
            fresh = bool(newest and part not in FOR_GOOD and at - newest["t"] < JUST_SET)
            if fresh and newest["by"] == self.me:
                return "now"
            asked = max(at, self._since + SETTLE)
            if now < asked:
                return "wait"
            who = newest["by"] if fresh and self._alive(newest["by"], now) else self._last_used(asked)
            return "now" if who == self.me or now >= asked + GRACE else "wait"

    def _running(self) -> bool:
        return any(t.name == "shared memory" and t.is_alive() for t in threading.enumerate())

    def _alive(self, id: str, now: float) -> bool:
        b = self.beats.get(id)
        return bool(b and b["open"] and b["beats"] and now - b["beats"][-1][0] < ALIVE)

    def _last_used(self, at: float) -> str:
        """Which computer the user was at last, as both could tell at that moment."""
        by = at - AGREED
        found = []
        for id, b in ((self.me, {"beats": self._mine, "open": True, "phone": self._reaches}), *self.beats.items()):
            known = [x for x in b["beats"] if x[0] <= by]
            if b["open"] and known and by - known[-1][0] < ALIVE:
                found.append((known[-1][1], id, b.get("phone", False)))
        if found:
            if all(by - used > LEFT_AFTER for used, *_ in found):  # nobody is at either
                found = [f for f in found if f[2]] or found
            return max(found)[1]
        return max([self.me, *(id for id in self.beats if self._alive(id, self.clock()))])

    def hears(self, id: str) -> bool:
        """Whether that computer is on, with Jarvis running, and heard from."""
        return id == self.me or self._alive(id, self.clock())

    def said(self, key: str):
        """A repeating reminder has been said here."""
        if self.link:
            self.rang.it[key] = self.clock()
            self.soon()

    def where(self, id: str) -> str:
        """ "" for this computer, else what to call the one a job runs on: "your Mac"."""
        if not self.link or not id or id == self.me:
            return ""
        b = self.beats.get(id)
        return "your other computer" if not b or b["mac"] == self.mac else "your Mac" if b["mac"] else "your Windows PC"

    # ---------- running ----------
    def soon(self):
        self._wake.set()

    def start(self):
        try:
            self.step()  # before anything that is due is looked at
        except Exception as e:
            print(f"[shared memory] {e.__class__.__name__}: {e}")
        threading.Thread(target=self._run, name="shared memory", daemon=True).start()

    def _run(self):
        while not self._stop.is_set():
            self._wake.wait(EVERY)
            self._wake.clear()
            if self._stop.is_set():
                return
            try:
                self.step()
            except Exception as e:
                print(f"[shared memory] {e.__class__.__name__}: {e}")

    def close(self):
        self._stop.set()
        self._wake.set()
        with self._guard:
            if self.link and not self.trouble:
                try:
                    self.step()
                    self._beat(self.clock(), open=False)
                    self.syncthing().scan(self.link["folder"])  # so the other knows at once that nobody is here
                except Exception as e:
                    print(f"[shared memory] {e.__class__.__name__}: {e}")

    # ---------- by voice ----------
    def handle(self, text: str) -> str | None:
        """What to say if `text` is about sharing his memory between computers, else None."""
        self.card = None
        t = _bare(normalize(text.replace("’", "'")))
        asked, self._open = self._open, None
        try:
            if asked and self.clock() < asked[0]:
                said = self._answer(asked, text, t)
                if said:
                    return said
            t = _bare(after_preface(t))
            if _STOP.fullmatch(t):
                return self._unlink() if self.link else f"I'm not sharing it with any computer, {self.user}."
            if _STATUS.fullmatch(t):
                return self._status()
            if _SHARE.fullmatch(t):
                return self._status() if self.link and not self.trouble else self._begin()
        except NoSyncthing as e:
            return f"{e}"
        return None

    def offer(self) -> str:
        """The question to ask when something needs the two linked and they aren't. A yes starts it."""
        return self._ask("begin", None, "Shall I link them now?")

    def _begin(self) -> str:
        st = self.syncthing()
        offers = st.offered()
        if len(offers) == 1:
            return self._ask("join", offers[0], f"{offers[0]['name']} is offering to share my memory with this computer, and to have each ask the other to do things. Is that your own computer, {self.user}?")
        there = offers or st.others()
        if not there:
            return f"Syncthing isn't connected to another computer yet, {self.user}. Add your other one in Syncthing first, then ask me again."
        kind = "join" if offers else "link"
        if len(there) == 1:
            return self._sure(kind, there[0])
        there = ([d for d in there if d.get("connected")] or there)[:9]  # it has to be on for this, and that makes the list short
        if len(there) == 1:
            return self._sure(kind, there[0])
        self.card = {"title": "Which one is yours?", "text": "\n".join(f"{i}. {d['name']}{' (connected)' if d.get('connected') else ''}" for i, d in enumerate(there, 1))}
        return self._ask("which", (kind, there), f"Which of these is your own other computer, {self.user}? " + ", ".join(f"{i}, {d['name']}" for i, d in enumerate(there, 1)) + ". Say the number.")

    def _ask(self, kind: str, about, question: str) -> str:
        self._open = (self.clock() + ASKING, kind, about)
        return question

    def _sure(self, kind: str, d: dict) -> str:
        return self._ask(kind, d, f"Everything I know about you, your notes and your reminders would go to {d['name']}, and each could ask the other to do things. Is that your own computer, {self.user}?")

    def _answer(self, asked: tuple, text: str, t: str) -> str | None:
        _, kind, about = asked
        answer = confirm_reply(text)
        if kind == "which":
            if answer == "no" or re.fullmatch(r"(?:none|neither)(?: of (?:them|these|those))?", t):
                return f"Very good, {self.user}. Nothing is shared."
            how, there = about
            words = t.split()
            named = [d for d in there if normalize(d["name"]) == t]
            said = {_NUMBERS[w] for w in words if w in _NUMBERS and (w != "one" or len(words) == 1 or words[words.index(w) - 1] in ("number", "it's"))} or {_NUMBERS[w] for w in words if w in _NUMBERS}
            n = said.pop() if len(said) == 1 and len(words) <= 7 else None
            d = named[0] if len(named) == 1 else there[n] if n is not None and n < len(there) else None
            return self._sure(how, d) if d else None
        if answer == "no" and kind == "begin":
            return f"Very good, {self.user}."
        if answer == "no":
            return f"Then I'll keep it to this computer, {self.user}."
        if answer != "yes":
            return None
        if kind == "begin":
            return self._begin()
        return self._link(about, about.get("folder") or f"{OURS}{uuid.uuid4().hex[:8]}", joining=kind == "join")

    def _link(self, d: dict, folder: str, joining: bool) -> str:
        with self._guard:
            self._empty()
            self.folder.mkdir(parents=True, exist_ok=True)
            self.syncthing().share(folder, self.folder, d["id"])
            self.link = {"folder": folder, "other": d["id"], "name": d["name"], "work": True, "half": secrets.token_hex(32)}  # the last two: see other_computer.py
            self.records, self.trouble, self._mine, self._first, self._checked, self._since = {}, "", [], True, 0.0, self.clock()
            self._save()
        self.soon()
        if joining:
            return f"Done, {self.user}. From now on I know the same things here and on {d['name']}. Sign-ins stay on each computer."
        return f"This side is ready, {self.user}. Now say “share your memory” to me on {d['name']}, and say yes there too."

    def _empty(self):
        """Clear the folder out: both computers' copies, here only."""
        if self.folder.is_dir():
            for f in self.folder.iterdir():
                if _FILE.fullmatch(f.name):
                    f.unlink(missing_ok=True)
        self.theirs, self.beats, self._read = {}, {}, {}

    def _unlink(self) -> str:
        with self._guard:
            name = self.link["name"]
            self.syncthing().drop(self.link["folder"])  # first, or the files being deleted here would be deleted there
            for part in self.parts:
                part.apart(self.me)
            self.link, self.records, self.trouble = None, {}, ""
            self._empty()
            shutil.rmtree(self.folder / ".stfolder", ignore_errors=True)
            self._save()
        return f"Stopped, {self.user}. Each computer keeps what it knows, and nothing more goes to or from {name}. Tell me the same there."

    def _status(self) -> str:
        if not self.link:
            return f"No, {self.user}, each computer has its own. Say “share your memory with my other computer” and I'll set it up."
        name = self.link["name"]
        if self.trouble:
            return f"Not just now, {self.user}: {self.trouble}. Say “stop sharing your memory”, then share it again."
        self.syncthing().me()  # says so if it isn't running
        last = max((b["beats"][-1][0] for b in self.beats.values() if b["beats"]), default=None)
        if last is None:
            return f"This side is ready, {self.user}, but I've heard nothing from {name} yet. Say “share your memory” to me there."
        minutes = int((self.clock() - last) // 60)
        if any(self._alive(id, self.clock()) for id in self.beats):
            return f"Yes, {self.user}, with {name}. I'm running there now, and we know the same things."
        ago = f"{minutes} minute{'s' * (minutes != 1)}" if minutes < 90 else f"{minutes // 60} hours" if minutes < 2880 else f"{minutes // 1440} days"
        return f"Yes, {self.user}, with {name}. I last heard from it {ago} ago, and it catches up when I'm running there."


def make_shared(cfg) -> Shared | None:
    """From `sharing:` in config.yaml; None when it's switched off. Nothing is shared until the user sets it up by voice."""
    c = cfg.raw.get("sharing") or {}
    if not c.get("enabled", True):
        return None
    workspace = cfg.path(cfg.codex.get("workspace", "./workspace"))
    return Shared(workspace / ".jarvis_shared.json", workspace / "shared-memory", str(cfg.raw.get("user_name", "sir")))
