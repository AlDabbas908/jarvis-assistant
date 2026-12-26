"""What changed? "My PC was fine yesterday", "what changed on my PC this week?", "did Windows update last night?"

He looks over how the PC is set up when he starts and every few hours (pc_state.py), and writes down what is different from the time before:
programs, drivers, Windows updates, what starts with it, and the settings that are felt. For the days before his first look there is only what
Windows dated itself, and he says so. No model is asked.

The ones most likely to be felt come first. That is a reason to look there, not proof, and he puts it so. What is safe to put back he offers to
(changed_back.py), one at a time and only after a yes. Kept in workspace/.jarvis_pc_changes.json: names and versions, for two months.
"""
from __future__ import annotations

import json
import re
import threading
import time
from dataclasses import replace
from datetime import datetime, timedelta
from pathlib import Path

from . import files
from .actions.pc import ActionError
from .actions.runner import plain
from .changed_back import PAGES, Back, question, where
from .pc_state import IS_MAC, Change, make_state, same_mode
from .with_computer import _PC as _WITH

KEEP = timedelta(days=60)
MOST = 1500
LOOK_EVERY = 6 * 3600
SETTLE = 180           # seconds after he starts: the PC is still busy starting too
SOON = timedelta(days=2)  # a program gone and back within this was only being updated
SAID = 3               # changes said aloud; the rest are on the display
ROWS = 25              # of each kind on the display
KEY = "pc-changes"
FELT = 60              # a change that is worth suspecting

# ---------- what was asked ----------
_PC = r"(?:(?:my|the|this|your) )?(?:pc|computer|laptop|machine|system|mac|macbook|windows)"
_GAMES = r"(?:(?:all )?(?:my|the) games?|my game|gaming)"
_NET = r"(?:(?:my|the|our) )?(?:internet|wi ?fi|network|connection)"
_SOUND = r"(?:my|the) (?:sound|audio|speakers?|headset|headphones|mic|microphone)"
_SCREEN = r"(?:my|the) (?:screen|monitor|display)s?"
_THING = rf"(?P<thing>{_PC}|{_GAMES}|{_NET}|{_SOUND}|{_SCREEN}|everything|it|this)"
_GOOD = r"(?:(?:working|running|going|doing|perfectly|just|totally|completely|all|absolutely|still|really|so) )*(?:fine|ok|okay|good|great|fast|faster|quick|perfect|perfectly|normal|normally|smooth|smoothly|well|alright|right)\b"
_BAD = (r"(?:(?:been|being|getting|acting|running|so|really|very|all|a bit|kind of|just|started|keeps?|kept) )*(?:slow(?:er|ly|ing down)?|lagg?(?:y|ing)|weird|strange|odd|up|broken|crash(?:ing|es|ed)?|freez(?:ing|es)|"
        r"stutter(?:y|ing|s)?|bad|worse|terrible|sluggish|funny|unstable|noisy|loud|not working|messed up)\b")
_ON = rf"(?: (?:on|with|in|about|to) {_PC})"
_PUT = r"(?:install(?:ed)?|updated)"
_ASKS = tuple((kind, re.compile(rx)) for kind, rx in (
    ("fine", rf"(?:but )?{_THING} (?:was|were|worked|ran|used to be|used to run|used to work)(?: {_GOOD})?(?P<when>.*?)(?:,? (?:but|and|so) .+)?"),
    ("fine", rf"(?P<when>.+?),? {_THING} (?:was|were|worked|ran) {_GOOD}(?:,? (?:but|and|so) .+)?"),
    ("fine", rf"(?:why (?:has|is|have|are|does) )?{_THING}(?:'s| has| have| is| are)? {_BAD}(?P<when> (?:since|for) .+)"),
    ("all", rf"what(?:'s| has| have| is| did)?(?: been| all)? (?:changed?|different)(?P<when> since .+?)?{_ON}(?P<when2>.*)"),
    ("all", rf"(?:has|did|have|is)(?: there)? (?:anything|something|any settings?)(?: been)? (?:changed?|different)(?P<when> since .+?)?{_ON}(?P<when2>.*)"),
    ("all", rf"(?:show me |list |tell me )(?:the )?(?:recent )?(?:changes|what(?:'s| has)? changed|everything that changed){_ON}(?P<when>.*)"),
    ("bare", r"what(?:'s| has| have)?(?: been)? changed(?P<when>.*)"),
    ("program", rf"what(?: (?:programs|apps|software))?(?:(?:'s| has| have) (?:been|got)(?: just| recently| newly)?|(?: was| were| got)(?: just| recently| newly)?| (?:did|have) (?:i|we|someone|somebody)(?: just| recently)?) {_PUT}(?: itself)?{_ON}?(?P<when>.*)"),
    ("program", rf"(?:what|which) (?:(?:new )?(?:programs|apps|software)(?: (?:have i|did i|were|was|have been|has been|got))(?: (?:just|recently|newly))?|(?:programs|apps|software) are (?:recently|newly)) {_PUT}{_ON}?(?P<when>.*)|what new (?:programs|apps|software) (?:are there|are|do i have){_ON}?(?P<when2>.*)"),
    ("program", rf"(?:did|has|have) (?:i|anything|something|any (?:programs|apps|software))(?: been| got| get)? {_PUT}(?: itself)?{_ON}?(?P<when>.*)"),
    ("windows", rf"(?:did|has|have) windows(?: just)? (?:updated?|been updated|install(?:ed)? (?:an |any )?updates?)(?: itself)?(?P<when>.*)"),
    ("windows", rf"(?:what|which) windows updates? (?:have i got|did i get|were installed|was installed|have been installed|came|got installed|installed)(?P<when>.*)|what did windows (?:update|install|change)(?P<when2>.*)"),
    ("last", r"when (?:did windows (?:last |just )?update|was (?:my |the )?(?:last |latest )windows update|was windows (?:last )?updated)(?: last)?"),
    ("driver", rf"(?:did|have|has|were) (?:any|my|the)(?: graphics?| gpu| nvidia| amd| sound)?(?: card)? drivers?(?: been| get| got)? (?:changed?|updated?|installed)(?P<when>.*)|(?:what|which) drivers? (?:changed|(?:were |was |have been |got )?(?:updated|installed))(?P<when2>.*)"),
    ("starts", rf"what(?:'s| has| is)?(?: new| newly)? (?:started|starting)(?: up)? {_WITH}(?P<when>.*)|what(?:'s| is) new (?:at|in|on) start ?up(?P<when2>.*)"),
))
_STOP = tuple(re.compile(rx) for rx in (
    rf"(?:stop|prevent|keep|block) (?P<name>.+?) (?:from )?(?:starting|opening|launching|running|booting|coming up)(?: up)?(?: (?:by itself|on its own))? {_WITH}",
    rf"(?:don't|do not) let (?P<name>.+?) (?:start|open|launch|run)(?: up)? {_WITH}",
    r"(?:turn|switch) (?:off )?(?P<name>.+?) (?:off )?(?:at|on|in|from) (?:the )?start ?up|(?:take|remove) (?P<name2>.+?) (?:off|out of|from) (?:the |my )?start ?up(?: (?:list|programs|apps))?"))
_BACK = re.compile(r"(?:put|change|set|switch|turn) (?:my |the )?(?P<what>power plan|(?:screen|monitor|display) (?:resolution|mode|refresh rate)|screen|resolution|refresh rate|proxy) (?:back|off(?: again)?)(?: (?:to )?(?:how|what|the way) it was)?")
_HIM = re.compile(r"(?:yourself|you|jarvis|me|it|this|that|friday|ultron|music|spotify playing)")
_RECENT = re.compile(r"(?:recently|lately|these days|of late|in the last (?:few|couple of) days|(?:over|in) the (?:last|past) (?:few|couple of) days|a few days ago|just now|now)?")
_LAST = re.compile(r"(?:in|over|during|within|for|since)?\s*(?:the )?(?:last|past)?\s*(?P<n>\d+|an?|one|two|three|four|five|six|seven|ten|few|couple of) (?P<unit>hour|day|week|month)s?")
_NUMBERS = {"a": 1, "an": 1, "one": 1, "two": 2, "couple of": 2, "three": 3, "few": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "ten": 10}


def when(text: str, now: datetime) -> tuple[datetime, str] | None:
    """(from when, how to say it) for "since yesterday", "on Monday", "in the last 3 days"; None if it says something else."""
    t = " ".join(re.sub(r"[?!.,]", " ", text.casefold()).split())
    today = now.replace(hour=0, minute=0, second=0, microsecond=0)
    if _RECENT.fullmatch(t):
        return today - timedelta(days=7), "in the last week"
    m = re.fullmatch(r"(?:since |before |until |till )?(?:the |last )?weekend", t)
    if m:
        return today - timedelta(days=(today.weekday() - 4) % 7 or 7), "since the weekend"  # it starts on Friday, as in Amman
    m = _LAST.fullmatch(re.sub(r"^((?:in|over|during|within) the (?:last|past)) (?=hour|day|week|month)", r"\1 one ", t))
    if m:
        n = int(m["n"]) if m["n"].isdigit() else _NUMBERS[m["n"]]
        if not 0 < n <= 400:
            return None
        gone = timedelta(**{"hours": n} if m["unit"] == "hour" else {"days": n * {"day": 1, "week": 7, "month": 30}[m["unit"]]})
        said = f"in the last {m['unit']}" if n == 1 else f"in the last {n} {m['unit']}s"
        return (now - gone if m["unit"] == "hour" else today - gone), said
    t = re.sub(r"^(?:since|until|till|before|up to|from) ", "", t)
    if t in files._DAYS:
        t = f"on {t}"
    found = files._dates(t, now)
    if not found or re.sub(r"\b(?:on|from|in|since|only|just|even|the|morning|afternoon|evening|night)\b", "", found[3]).strip():
        return None
    since, _, said, _ = found
    return since, said if said in ("today", "tonight", "this morning", "this afternoon", "this evening", "this week", "this month", "this year") else f"since {said}"


def _words(text: str) -> str:
    t = re.sub(r"[^\w' ,-]+", " ", plain(text).casefold().replace("’", "'"))
    t = re.sub(r"^(?:(?:hey|ok|okay|so|and|but|well|jarvis|please|tell me|can you|could you|do you know|any idea|weird|strange|man|bro|dude|see|find out|check)[, ]+)+", "", " ".join(t.split()).strip(" ,"))
    return re.sub(r"(?:[, ]+(?:jarvis|please|sir|for me|bro|man|dude|do you know))+$", "", t)


def understand(text: str, now: datetime, about_it: bool = False) -> tuple[str, datetime, str, str] | None:
    """(kind, since, how to say that, what it was about) of a question about what changed.
    about_it: the talk is about the PC already, so "it" and "what changed?" mean the PC."""
    t = _words(text)
    if not t or len(t.split()) > 24:
        return None
    for kind, rx in _ASKS:
        m = rx.fullmatch(t)
        if not m:
            continue
        g = m.groupdict()
        thing, asked = g.get("thing") or "", " ".join(g[k].strip() for k in ("when", "when2") if g.get(k)).strip()
        if kind == "bare" and not about_it or thing in ("it", "this") and not about_it or thing == "everything" and not about_it and not re.search(rf"\b{_PC}\b", t):
            continue
        if kind == "fine" and (not asked or not re.search(rf"\b{_GOOD}\b|\b{_BAD}\b", t)):
            continue
        if kind == "last":
            return kind, now - KEEP, "in the last two months", ""
        since = when(asked, now)
        if not since or kind == "program" and not asked and not re.search(rf"{_ON}|\b(?:recently|newly|new|itself)\b", t):
            continue
        return kind, *since, _subject(thing)
    return None


def _subject(thing: str) -> str:
    return next((name for name, rx in (("games", _GAMES), ("internet", _NET), ("sound", _SOUND), ("screen", _SCREEN)) if re.fullmatch(rx, thing)), "")


# ---------- comparing two looks ----------
def _same(key: str, a: str, b: str) -> bool:
    if key.startswith("screen "):
        return same_mode(a, b)
    return a == b


def compare(before: dict, now: dict, after: str, at: str) -> list[Change]:
    """What is different. Only lists that were read both times are compared."""
    found = []

    def add(kind, what, name, key, was="", new="", when_=at):
        found.append(Change(kind, what, name, when_, was, new, key, after if when_ == at else ""))
    for section, kind in (("programs", "program"), ("apps", "app"), ("games", "game"), ("drivers", "driver"), ("starts", "starts"), ("services", "service"), ("settings", "setting")):
        if section not in before or section not in now:
            continue
        old, new = before[section], now[section]
        for key, (name, value) in new.items():
            was = old.get(key)
            if section == "starts":
                if key.endswith("|Jarvis.lnk") or value == (was[1] if was else "off"):
                    continue
                add(kind, value, name, key, was[1] if was else "", value)
            elif was is None:
                if section != "settings":
                    k = "driver" if section == "programs" and re.search(r"\bdrivers?\b", name, re.I) else kind
                    add(k, "added", name, key, new="" if section in ("games", "services") else value)
            elif _same(key, was[1], value) or not value or not was[1] and section != "settings":
                continue
            elif section == "games":
                late = datetime.fromtimestamp(int(value)).isoformat() if value.isdecimal() and int(value) > int(was[1] or 0) else at
                add(kind, "updated", name, key, when_=late if after <= late <= at else at)
            else:
                k = "driver" if section == "programs" and re.search(r"\bdrivers?\b", name, re.I) else kind
                add(k, value if value in ("on", "off") else "changed" if section == "settings" else "updated", name, key, was[1], value)
        if section in ("programs", "apps", "games", "starts"):
            for key, (name, value) in old.items():
                if key not in new and not (section == "starts" and value == "off"):
                    add(kind, "off" if section == "starts" else "removed", name, key, "on" if section == "starts" else "")
    return found


def _whole(before: dict, now: dict) -> dict:
    """`now` without a list that suddenly lost more than half: that is a look that went wrong, not a PC that did."""
    return {k: v for k, v in now.items() if not (len(before.get(k, ())) > 10 and len(v) * 2 < len(before[k]))}


def settled(changes: list[Change]) -> list[Change]:
    """Of a switch or a setting that changed more than once, only what came of it; nothing if it is back as it was."""
    found, seen = [], {}
    for c in sorted(changes, key=lambda c: c.at):
        if c.kind not in ("starts", "setting"):
            found.append(c)
            continue
        first = seen.get((c.kind, c.key))
        seen[c.kind, c.key] = None if c.back else replace(c, was=first.was or ("off" if first.what == "on" else "on")) if first else c
    for c in filter(None, seen.values()):
        if not (c.was and _same(c.key, c.was, c.now)):
            found.append(c)
    return found


# ---------- saying it ----------
def score(c: Change, about: str = "") -> int:
    """How likely it is to be felt."""
    name = c.name.casefold()
    if re.search(r"runtime|redistributable|\bsdk\b|add-on|framework|webview", name):
        return 5
    n = {"windows": 85 if c.what == "added" else 60, "driver": 65 if c.what != "removed" else 40, "setting": 80, "starts": 70 if c.what == "on" else 15, "service": 50,
         "program": {"added": 60, "came": 40, "updated": 30}.get(c.what, 25), "app": 12, "game": 20 if c.what == "updated" else 10}[c.kind]
    if c.kind == "driver" and re.search(r"graphics|display|geforce|radeon|arc\b", name + c.key.casefold()):
        n = 95
    if c.kind == "setting" and c.key in ("browser", "microphone", "webcam"):
        n = 35
    if ".NET" in c.name or "recovery" in name:
        n = 25
    boost = {"games": c.kind == "game" and c.what == "updated" or c.key in ("power", "memory integrity", "gpu scheduling") or "display" in c.key,
             "internet": "proxy" in c.key or bool(re.search(r"network|wi-?fi|ethernet|\blan\b|vpn|warp|tailscale|nord|proton", name)),
             "sound": bool(re.search(r"audio|sound|realtek|headset|voicemeeter", name)) or c.key == "microphone",
             "screen": c.key.startswith(("screen ", "display"))}.get(about)
    return n + 45 if boost else n


def _value(v: str) -> str:
    return v.partition("|")[0]


def phrase(c: Change, pc: str = "PC") -> str:
    n = c.name
    if c.kind == "starts":
        return f"{n} now starts with your {pc}" if c.what == "on" else f"{n} no longer starts with your {pc}"
    if c.kind == "service":
        return f"{n} now runs in the background"
    if c.kind == "setting":
        if c.what in ("on", "off"):
            return f"{n} was switched {c.what}"
        return f"{n} went from {_value(c.was)} to {_value(c.now)}"
    if c.kind == "windows":
        return {"failed": f"{n} failed to install", "removed": f"{n} was taken out"}.get(c.what, f"{n} was installed")
    if c.kind == "driver":
        n = n if "driver" in n.casefold() else f"the {n} driver"
        n = re.sub(r"\b(?:Graphics )?Driver\b", lambda m: m[0].lower(), n)
        n = n if n.startswith("the ") else f"the {n}"
        if c.was and c.now:
            return f"{n} went from {c.was} to {c.now}"
        return f"{n} was removed" if c.what == "removed" else f"version {c.now} of {n} was installed" if c.now and len(c.now) < 8 else f"{n} was installed"
    return f"{n} was " + {"added": "installed", "came": "installed or updated", "removed": "removed"}.get(c.what, "updated")


def _cap(s: str) -> str:
    return s[:1].upper() + s[1:]


def told_when(c: Change, now: datetime, short: bool = False) -> str:
    at, days = c.when, (now.date() - c.when.date()).days
    day = "today" if days == 0 else "yesterday" if days == 1 else f"on {at:%A}" if days < 7 else f"on {at.day} {at:%B}"
    if c.after and at - datetime.fromisoformat(c.after) > timedelta(hours=8):
        first = datetime.fromisoformat(c.after)
        return f"between {first.day} {first:%b} and {at.day} {at:%b}" if short and first.date() != at.date() else "" if first.date() != at.date() else day
    clock = f"{at:%I:%M %p}".lstrip("0") if short else re.sub(":00", "", f"{at:%I:%M %p}").lstrip("0")
    return day if c.day or not short and days > 1 else f"{day} at {clock}"


_SECTIONS = (("Windows", ("windows",)), ("Drivers", ("driver",)), ("Settings", ("setting",)), ("Starts by itself", ("starts", "service")), ("Programs", ("program", "app")), ("Games on Steam", ("game",)))


class Changed:
    def __init__(self, brain, state, path: Path | None = None, *, user: str = "sir", now=datetime.now, back=None):
        self.brain, self.state, self.path, self.user, self.now = brain, state, path, user, now
        self.back = back or (Back(state.registry) if hasattr(state, "registry") else None)
        self.pc = "Mac" if IS_MAC else "PC"
        self.lock = threading.RLock()
        self.first = self.at = ""        # his first look, and the last
        self.last: dict = {}             # how things were then
        self.changes: list[Change] = []
        self.lost: dict = {}             # lists that suddenly got much shorter at the last look
        self.said = ""                   # his last answer about this
        self._load()

    # ---------- kept on this computer ----------
    def _load(self):
        try:
            d = json.loads(self.path.read_text(encoding="utf-8")) if self.path and self.path.exists() else {}
            self.first, self.at, self.last = str(d.get("first") or ""), str(d.get("at") or ""), dict(d.get("last") or {})
            self.changes = [Change(**{k: v for k, v in r.items() if k in Change.__dataclass_fields__}) for r in d.get("changes") or []]
            [datetime.fromisoformat(x) for x in (self.first, self.at) if x] and [c.when for c in self.changes]
        except (OSError, ValueError, TypeError, AttributeError) as e:
            print(f"(what changed on this computer couldn't be read, so I start afresh: {e})")
            self.first = self.at = ""
            self.last, self.changes = {}, []

    def _save(self):
        if not self.path:
            return
        since = (self.now() - KEEP).isoformat()
        self.changes = [c for c in self.changes if c.at > since][-MOST:]
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            new = self.path.with_name(self.path.name + ".new")
            new.write_text(json.dumps({"first": self.first, "at": self.at, "last": self.last, "changes": [c.kept() for c in self.changes]}, ensure_ascii=False), encoding="utf-8")
            new.replace(self.path)
        except OSError as e:
            print(f"(what changed on this computer couldn't be saved: {e})")

    def rows(self) -> list[tuple[str, str, str]]:
        """(id, words, when) for the page of what he knows, the latest first."""
        return [("|".join((c.at, c.kind, c.key)), _cap(phrase(c, self.pc)), c.at) for c in reversed(self.changes)]

    def forget(self, ids):
        with self.lock:
            self.changes = [c for c in self.changes if "|".join((c.at, c.kind, c.key)) not in ids]
            self._save()

    def wipe(self):
        """All of it. The next look is his first again."""
        with self.lock:
            self.first = self.at = ""
            self.last, self.changes = {}, []
            if self.path:
                self.path.unlink(missing_ok=True)

    # ---------- looking ----------
    def look(self):
        """See how things are, and write down what is different from last time."""
        with self.lock:
            playing = bool(self.brain.gaming and self.brain.gaming.playing)
            now, at = self.state.look(playing), self.now().replace(microsecond=0).isoformat()
            if self.first:
                whole = _whole(self.last, now)
                lost = {k: sorted(v) for k, v in now.items() if k not in whole}
                now = {k: v for k, v in now.items() if k in whole or lost[k] == self.lost.get(k)}  # twice the same: it is so
                self.lost = lost
                found = compare(self.last, now, self.at, at)
                if any(c.kind in ("program", "driver") and c.what != "removed" for c in found):
                    dated = {(c.kind, c.key): c for c in self.state.dated(datetime.fromisoformat(self.at), updates=False)}
                    for c in found:
                        d = dated.get((c.kind, c.key))
                        if d and not d.day and self.at <= d.at <= c.at:
                            c.at, c.after = d.at, ""
                self._add(found)
            else:
                self.first = at
            now = {**self.last, **now}
            if "settings" in self.last:  # a screen that is off for now is still the screen it was
                now["settings"] = {**self.last["settings"], **now["settings"]}
            self.last, self.at = now, at
            self._save()

    def _add(self, found: list[Change]):
        for c in found:
            gone = next((x for x in reversed(self.changes) if x.what == "removed" and (x.kind, x.key) == (c.kind, c.key) and c.when - x.when < SOON), None) if c.what == "added" else None
            if gone:  # it was only being updated when he last looked
                self.changes.remove(gone)
                c.what = "updated"
            self.changes.append(c)

    def run(self, every: float = LOOK_EVERY, settle: float = SETTLE):
        """Look now and then, for ever, on a thread of its own."""
        if not self.state:
            return

        def loop():
            time.sleep(settle)
            while True:
                try:
                    if not (self.brain.gaming and self.brain.gaming.playing):
                        self.look()
                except Exception as e:
                    print(f"[what changed] {e.__class__.__name__}: {e}")
                time.sleep(every)
        threading.Thread(target=loop, name="what changed", daemon=True).start()

    def since(self, start: datetime) -> list[Change]:
        """Everything that changed after `start`, the likeliest to be felt first."""
        first_time = not self.first
        try:
            self.look()
        except Exception as e:
            print(f"[what changed] {e.__class__.__name__}: {e}")
        noticed = [c for c in self.changes if c.when >= start]
        known = {(c.kind, c.key, c.at) for c in noticed}
        for c in self.state.dated(start):
            # Once he keeps an eye on it himself, only Windows' own updates come from elsewhere.
            if c.kind == "windows" or first_time or c.at < self.first or c.day and c.at[:10] <= self.first[:10]:
                if (c.kind, c.key, c.at) not in known and not (c.day and any((x.kind, x.key) == (c.kind, c.key) for x in noticed)):
                    noticed.append(c)
        return noticed

    # ---------- answering ----------
    def _about_it(self) -> bool:
        """Whether the talk is about the PC already."""
        from .health import asked

        history = self.brain.history
        if not history or not history.last():
            return False
        return bool(self.said and history.last() == self.said or asked(history[-1][0]))

    def handle(self, text: str) -> str | None:
        b = self.brain
        if b.quizzing() or b.noting() or b.dictation and b.dictation.on or b.pipelines and (b.pipelines.match(text) or b.pipelines.teaching(text)):
            return None
        t = _words(text)
        try:
            said = self._stop(t) or self._put_back(t)
            if said is None:
                got = understand(text, self.now(), self._about_it())
                if not got:
                    return None
                if got[0] == "fine" and got[3] == "internet" and b.pc_fixer and b.pc_fixer.about(text) == ("internet", "wifi"):
                    return None  # "my wifi was fine yesterday" gets the Wi-Fi checks first
                b.actions.moved_on()
                b.actions.trace = []
                if not self.state:
                    raise ActionError(f"I can only see what changed on Windows or a Mac, {self.user}.")
                said = self.answer(*got)
        except ActionError as e:
            said = str(e)
        self.said = said
        return said

    def answer(self, kind: str, start: datetime, label: str, about: str = "") -> str:
        found = settled(self.since(start))
        if kind not in ("fine", "all", "bare"):
            found = [c for c in found if c.kind in {"program": ("program", "app"), "starts": ("starts", "service"), "last": ("windows",)}.get(kind, (kind,))]
        found.sort(key=lambda c: (-score(c, about), -c.when.timestamp()))
        early = bool(self.first) and start.date() < datetime.fromisoformat(self.first).date()
        blind = early and kind in ("fine", "all", "bare", "starts")
        gap = f" I only started watching settings and startup programs {self._first_day()}, so I can't tell about those before then." if blind and hasattr(self.state, "registry") else ""
        dark = self._dark(kind)
        if kind == "last":
            c = max((c for c in found if c.what == "added"), key=lambda c: c.at, default=None)
            if c:
                return f"{_cap(phrase(c))} {told_when(c, self.now())}, {self.user}."
        if dark:
            gap += f" I couldn't read {dark} just now, so there may be more."
        if not found and dark:
            return f"I couldn't read {dark} just now, {self.user}, so I can't say. Ask me again in a minute."
        if not found:
            what = {"program": "Nothing was installed or updated", "windows": "Windows hasn't installed any updates", "last": "Windows hasn't installed any updates", "driver": "No drivers have changed", "starts": f"Nothing new starts with your {self.pc}"}.get(kind)
            if what:
                return f"{what} {label}, {self.user}.{gap if kind == 'starts' else ''}"
            return f"Nothing I can see has changed on your {self.pc} {label}, {self.user}.{gap}" + (f" It may be something running right now. Ask why it's slow and I'll look." if kind == "fine" else "")
        self._show(found, label)
        lines, told = [], 0
        for c, n in self._gathered(found)[:SAID]:
            at = told_when(c, self.now())
            what = phrase(c, self.pc)
            if n > 1 and c.kind == "game":
                what = what.replace(" was ", f" and {self._count(n - 1)} other game{'s' if n > 2 else ''} were ", 1)
                at = ""  # each has its own
            lines.append(f"{_cap(what)}{' ' + at if at else ''}.")
            told += n
        more = len(found) - told
        other = "smaller thing" if kind in ("fine", "all", "bare") else "other"
        rest = "" if more <= 0 else f" {_cap(self._count(more))} {other}{'s are' if more > 1 else ' is'} on your display." if self.brain.stage else f" There {'are' if more > 1 else 'is'} {self._count(more)} {other}{'s' if more > 1 else ''} too."
        first = found[0]
        hunch = ""
        if kind == "fine" and score(first) >= FELT:
            hunch = " That's where I'd look first." if len(lines) == 1 else " The first of those is where I'd look first."
        said = f"{_cap(label)}, {self.user}: {' '.join(lines)}{rest}{hunch}{gap}"
        return f"{said} {ask}" if (ask := self._offer(found, kind == "fine")) else said

    def _dark(self, kind: str) -> str:
        """What couldn't be read, of what this question is about."""
        lists = {"programs": "the list of programs", "drivers": "the drivers", "starts": "what starts with it", "settings": "the settings", "updates": "Windows' update history"}
        of = {"program": ("programs",), "windows": ("updates",), "last": ("updates",), "driver": ("drivers", "programs"), "starts": ("starts",)}.get(kind, lists)
        missing = [lists[k] for k in of if k in self.state.failed]
        return missing[0] if len(missing) == 1 else f"{', '.join(missing[:-1])} or {missing[-1]}" if missing else ""

    def _first_day(self) -> str:
        at = datetime.fromisoformat(self.first)
        days = (self.now().date() - at.date()).days
        return "today" if days == 0 else "yesterday" if days == 1 else f"on {at.day} {at:%B}"

    @staticmethod
    def _count(n: int) -> str:
        return ("no one two three four five six seven eight nine".split() + [str(n)])[min(n, 10)]

    @staticmethod
    def _gathered(found: list[Change]) -> list[tuple[Change, int]]:
        """One line for things that belong together: a maker's drivers, one program that starts in two ways, a lot of games."""
        groups: dict = {}
        for c in found:
            key = (c.kind, c.name.split()[0].casefold()) if c.kind == "driver" else (c.kind, c.what) if c.kind == "game" else (c.kind, c.what, c.name.casefold())
            groups.setdefault(key, []).append(c)
        return [(g[0], len(g) if g[0].kind in ("driver", "game") else 1) for g in groups.values()]

    def _show(self, found: list[Change], label: str):
        stage = self.brain.stage
        if not stage:
            return
        parts = []
        for title, kinds in _SECTIONS:
            rows = sorted((c for c in found if c.kind in kinds), key=lambda c: c.at, reverse=True)
            if rows:
                lines = [f"### {title}", "| What | When | Putting it back |", "| --- | --- | --- |"]
                lines += [f"| {_cap(phrase(c, self.pc))} | {_cap(told_when(c, self.now(), short=True))} | {where(c) if self.back else ''} |" for c in rows[:ROWS]]
                parts.append("\n".join(lines) + (f"\n\nand {len(rows) - ROWS} more" if len(rows) > ROWS else ""))
        stage.put_up(title=f"What changed {label}", text="\n\n".join(parts), private=True, key=KEY)

    # ---------- putting it back ----------
    def _offer(self, found: list[Change], looking: bool) -> str:
        """The question after the answer, or "". looking: something is wrong, so a setting may be put back too, or a page opened."""
        if not self.back or self.brain.on_schedule:
            return ""
        hands = self.brain.actions
        for i, c in enumerate(found):
            ask = question(c)
            if ask and (looking or c.kind == "starts"):
                if c.key.startswith("screen "):
                    ask = f"Shall I set your screen back to {c.was}?"
                return hands._ask(ask, lambda c=c, rest=found[i + 1:]: self._put(c, rest, looking), about=KEY)
        top = found[0] if found else None
        if looking and top and score(top) >= FELT and top.what in ("added", "came", "updated") and top.kind in ("windows", "driver", "program") and not self.brain.away_speaker:
            place = {"windows": "the page where you can take that update out", "driver": "Device Manager, where you can roll that driver back", "program": f"the page where you can remove {top.name}"}[top.kind]
            return hands._ask(f"Shall I open {place}?", lambda: self._page(top), about=KEY)
        return ""

    def _page(self, c: Change) -> str:
        self.brain.actions.pc._start(PAGES[c.kind][0])
        return {"windows": "It's open, sir. Choose uninstall updates to take one out.", "driver": "Device Manager is open, sir. Open the device's properties, and it's roll back, under Driver.",
                "program": f"It's open, sir. {c.name} is in that list."}[c.kind].replace("sir", self.user)

    def _put(self, c: Change, rest: list[Change] = (), looking: bool = False) -> str:
        with self.lock:
            what, how = self.back.put(c)
            for x in self.changes:
                x.back = x.back or (x.kind, x.key) == (c.kind, c.key)
            self._now_is(c)
            self._save()
        self.brain.deeds.did(what, {"do": "pc_change", **how}, back="That's how it was again.", kept="proxy" not in how)
        self.said = f"I've {what}, {self.user}."
        # Not a question: a "yes" said twice would answer it too.
        after = next((x for x in rest if question(x) and (looking or x.kind == "starts")), None)
        if after:
            self.said += f" I can do the same for {after.name}: say, stop {after.name} starting with my PC." if after.kind == "starts" else f" I can put {after.name} back too: say, put {after.name.replace('your ', 'the ')} back."
        return self.said

    def _now_is(self, c: Change):
        """His own doing isn't news at the next look."""
        section = "starts" if c.kind == "starts" else "settings"
        if c.key in self.last.get(section, {}):
            self.last[section][c.key] = [c.name, "off" if c.kind == "starts" else c.was]

    def undo(self, how: dict):
        """ "Undo that", from deeds.py."""
        if not self.back:
            raise ActionError("I can't do that on this computer.")
        with self.lock:
            self.back.undo(how)
            key = how.get("start") or ("power" if "power" in how else f"screen {how['screen']}" if "screen" in how else "proxy script" if how["proxy"] == "AutoConfigURL" else "proxy")
            section = "starts" if "start" in how else "settings"
            if key in self.last.get(section, {}):
                self.last[section][key][1] = how.get("power") or (how["to"] if "screen" in how else "on")
            for c in self.changes:
                if c.key == key:
                    c.back = False
            self._save()

    def _himself(self) -> bool:
        """Whether the user said it, here: not a repeating job, a model's wording, another device or something overheard. Otherwise he asks first."""
        b = self.brain
        return not (b.away_speaker or b.on_schedule or b.perhaps_not_me or b.always_allow.standing_in)

    def _stop(self, t: str) -> str | None:
        """ "Stop Discord starting with my PC": said outright, so it is done at once."""
        m = next(filter(None, (rx.fullmatch(t) for rx in _STOP)), None)
        if not m or not self.back:
            return None
        name = re.sub(r"^(?:the|my) | (?:app|program)$", "", next(v for v in m.groupdict().values() if v))
        if _HIM.fullmatch(name) or name in ("app", "apps", "program", "programs", "everything", "anything", "things", "lights"):
            return None
        plainly = m.re is not _STOP[2]
        joined = lambda s: re.sub(r"[^a-z0-9]", "", s.casefold())
        starts = self.state.starts()
        starts = {k: v for k, v in starts.items() if not k.endswith("|Jarvis.lnk")}
        exact = {k: v for k, v in starts.items() if joined(v[0]) == joined(name)}
        found = exact or {k: v for k, v in starts.items() if len(joined(name)) > 2 and joined(name) in joined(v[0])}
        if not found and not plainly:
            return None  # "turn off the lights at startup"
        self.brain.actions.moved_on()
        if not found:
            return f"I can't find {name} among the things that start with your PC, {self.user}."
        names = sorted({v[0] for v in found.values()})
        if len(names) > 1:
            return f"Which one, {self.user}: {', '.join(names[:-1])} or {names[-1]}?"
        on = [k for k, v in found.items() if v[1] == "on"]
        if not on:
            return f"{names[0]} doesn't start with your PC, {self.user}. It's switched off already."
        if not exact or not self._himself():
            return self.brain.actions._ask(f"{'Do you mean ' + names[0] + '? ' if not exact else ''}Shall I stop {'it' if not exact else names[0]} starting with your PC?", lambda: self._stop_all(names[0], on), about=KEY)
        return self._stop_all(names[0], on)

    def _stop_all(self, name: str, on: list[str]) -> str:
        done, trouble = [], ""
        with self.lock:
            for key in sorted(on):
                try:
                    done.append((key, self.back.start(key, on=False)))
                except ActionError as e:
                    trouble = str(e)
                    continue
                self._now_is(Change("starts", "on", name, "", key=key))
                for c in self.changes:
                    c.back = c.back or c.key == key and c.what == "on"
            self._save()
        for _, how in done:
            self.brain.deeds.did(f"stopped {name} starting with your PC", {"do": "pc_change", **how}, back="It starts with your PC again.")
        if trouble:
            return f"{f'I have stopped one of the ways {name} starts. ' if done else ''}{trouble}"
        return f"I've stopped {name} starting with your PC, {self.user}."

    def _put_back(self, t: str) -> str | None:
        m = _BACK.fullmatch(t)
        if not m or not self.back:
            return None
        what = m["what"]
        wanted = (lambda k: k == "power") if what == "power plan" else (lambda k: k.startswith("proxy")) if what == "proxy" else (lambda k: k.startswith("screen "))
        self.look()
        c = next((c for c in sorted(settled(self.changes), key=lambda c: c.at, reverse=True) if c.kind == "setting" and wanted(c.key) and question(c)), None)
        if not c:
            return None  # it may be about something else
        self.brain.actions.moved_on()
        if self.now() - c.when > SOON or not self._himself():
            return self.brain.actions._ask(f"{_cap(phrase(c))} {told_when(c, self.now())}. {question(c)}".replace(" . ", ". "), lambda: self._put(c), about=KEY)
        return self._put(c)


def make_changed(cfg, brain, native: bool = True) -> Changed | None:
    """From config.yaml's `what_changed:` section; on when it's missing."""
    if not (cfg.raw.get("what_changed") or {}).get("enabled", True) or not brain.actions:
        return None
    return Changed(brain, make_state() if native else None, Path(cfg.path(cfg.codex.get("workspace", "./workspace"))) / ".jarvis_pc_changes.json", user=cfg.raw.get("user_name", "sir"))
