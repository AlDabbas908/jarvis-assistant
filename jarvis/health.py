"""How this PC is doing: "why is my PC slow?", "how hot is my graphics card?", "what's using my storage?",
"is my internet down?". Answered in a sentence or two on this PC, with the details on the display. No model calls.

If one program is hogging the PC he offers to close it, and does so only after a yes, the way its X would, so it
can still ask about unsaved work. He never deletes files.

He also speaks up by himself, once, when something is really wrong: a drive nearly full, memory full for minutes on
end, a graphics card at its limit, or a disk that says it is failing. That waits while the user is away, has muted
his voice, is in a game or it's late, and isn't said again until the trouble has gone and come back.
"""
from __future__ import annotations

import json
import re
import threading
import time
from collections import deque
from datetime import datetime, timedelta
from pathlib import Path

from .readings import GB, ME, SYSTEM, App, Disk, Net, Now, Readings, _share
from .storage import Storage, spoken

LOOK_EVERY = 60.0
REMEMBERED = 60                 # looks kept, for "why was my PC slow just now?"
BUSY, FULL = 85, 88             # percent: the processor or graphics card is flat out; memory is nearly full
HOT = 85                        # degrees, for a graphics card that doesn't say where its limit is
HALF = 40                       # percent of the processor for one program: worth saying though it isn't flat out
HOG = 20                        # percent of something, before a program is worth closing
SLOW_ANSWER = 150               # milliseconds
LONG_ON = 10                    # days without a restart
RECOUNT_AFTER, TOO_OLD = 3600, 7 * 86400   # seconds: storage totals this old are redone behind the answer, or before it
MEMORY_LOOKS, HEAT_LOOKS = 5, 3  # so many looks running before he says so
CHECK_DISKS_EVERY = timedelta(days=1)

KINDS = ("slow", "earlier", "numbers", "heat", "storage", "space", "internet", "speed", "all", "warnings on", "warnings off")

# ---------- what was asked ----------
_PC = r"(?:(?:my|the|this|your) )?(?:pc|computer|laptop|machine|system)"
_GPU = r"(?:graphics? cards?|gpu|video card)"
_CPU = r"(?:cpu|processor)"
_NET = r"(?:(?:my|the|our|this) )?(?:internet|wi ?fi|network|connection|internet connection|wifi connection|broadband)"
_SO = r"(?:(?:so|really|very|super|running|going|being|getting|acting|a bit|this|kind of|still|all|suddenly|just) )*"
_SLOW = r"(?:slow(?:ly|er)?(?: down)?|lagg?(?:y|ing)|sluggish|freezing(?: up)?|frozen|stutter(?:y|ing)|chugging|choppy|unresponsive|struggling|hanging)"
_WHAT = r"(?:what(?:'s| is| has been)?|which (?:app|program|thing)(?:'s| is)?)"
_NOW = r"(?: (?:right now|at the moment|today|currently|all of a sudden|these days|lately|again|then))*"
_DISK = r"(?:storage(?: space)?|disk space|hard ?drive(?: space)?|hard disk|disk|ssd|space|(?:[a-z] )?drive(?: space)?|room)"
_ANY = r"(?:(?:all|up|of|my|the|that|this|so much|most|on|in) )*"
_ASKS = {
    "earlier": rf"why (?:was|did) (?:{_PC}|everything|my game) (?:{_SO}{_SLOW}|lag|freeze|slow down|stutter|hang)(?: just now| earlier| before| a (?:minute|moment|second) ago| back then)?",
    "slow": rf"why(?:'s| is| does| are)? (?:{_PC}|everything|my game|this game|the game|my games) (?:keeps? )?{_SO}(?:{_SLOW}|lag|freeze){_NOW}|"
            rf"why am i {_SO}lagging{_NOW}|(?:{_PC}|everything|my game|this game)(?:'s| is| keeps| seems| feels) {_SO}{_SLOW}{_NOW}|"
            rf"{_WHAT} (?:slowing|making) (?:down )?(?:{_PC}|everything|my game)(?: down| {_SO}{_SLOW})?{_NOW}|"
            rf"{_WHAT} (?:hogging|using|eating|taking|hammering) {_ANY}(?:{_CPU}|memory|ram|{_GPU}|{_PC}){_NOW}|"
            rf"is (?:anything|something) (?:slowing down|hogging) {_PC}(?: down)?{_NOW}",
    "numbers": rf"(?:what(?:'s| is)|how(?:'s| is)) (?:my |the )?(?:{_CPU}|memory|ram|{_GPU}|{_PC}) (?:usage|use|load){_NOW}|"
               rf"how much (?:memory|ram|{_CPU}|{_GPU}) (?:am i using|is (?:being )?(?:used|in use|free|left)|do i have (?:left|free)|is {_PC} using){_NOW}|"
               rf"how (?:busy|full) is (?:my |the )?(?:{_CPU}|memory|ram|{_GPU}|{_PC}){_NOW}",
    "heat": rf"how (?:hot|warm|cool) (?:is|are) (?:(?:my|the) )?(?:{_GPU}|{_CPU}|{_PC})(?: running| getting)?{_NOW}|"
            rf"what(?:'s| is| are) (?:my |the )?(?:{_GPU}|{_CPU}|{_PC})(?:'s)? (?:temps?|temperatures?){_NOW}|"
            rf"what(?:'s| is) the (?:temps?|temperature) of (?:my |the )?(?:{_GPU}|{_CPU}|{_PC}){_NOW}|"
            rf"what (?:temps?|temperature) is (?:my |the )?(?:{_GPU}|{_CPU}|{_PC})(?: at| running at)?{_NOW}|(?:check )?(?:my |the )?(?:{_GPU}|{_CPU}) (?:temps?|temperature)|"
            rf"is (?:my |the )?(?:{_GPU}|{_CPU}|{_PC}) {_SO}(?:too |over)?(?:hot|heating|overheating|warm|okay temperature)(?: up)?{_NOW}",
    "storage": rf"{_WHAT} (?:using|taking|eating|filling|hogging|on|in) {_ANY}{_DISK}(?: up)?{_NOW}|(?:where (?:has|did) all my|where's (?:all )?my) {_DISK}(?: go(?:ne)?)?|"
               rf"why (?:is|'s) (?:my |the )?{_DISK} {_SO}(?:nearly |almost )?full{_NOW}|(?:how (?:do|can) i |help me )?(?:free up|clear|make)(?: up| some)* (?:some )?(?:more )?(?:storage|space|disk space|room)(?: on (?:{_PC}|my (?:[a-z] )?drive))?|"
               rf"what are (?:my|the) (?:biggest|largest) (?:files|folders|games|apps)(?: on {_PC})?|(?:clean up|show me|check) my (?:storage|disk|drive|(?:[a-z] )drive)",
    "space": rf"how much {_DISK} (?:do i have|have i got|is|is there)(?: left| free| remaining| available)*(?: on (?:{_PC}|(?:my |the )?(?:[a-z] )?drive))?|how full (?:is|are) my {_DISK}s?|"
             rf"am i (?:running (?:out of|low on)|low on|out of) {_DISK}|do i have (?:enough |any )?(?:storage|space|disk space)(?: left)?",
    "speed": rf"how fast(?:'s| is) {_NET}{_NOW}|what(?:'s| is) (?:my )?(?:internet|wi ?fi|connection|download) speed{_NOW}|(?:run|do|start|give me) an? (?:internet )?speed ?test|"
             rf"(?:test|check|measure) {_NET}(?:'s)? speed|speed ?test|why(?:'s| is) {_NET} {_SO}{_SLOW}{_NOW}|(?:is )?{_NET}(?:'s| is)? {_SO}slow{_NOW}",
    "internet": rf"(?:is|are) {_NET} {_SO}(?:down|up|out|ok|okay|working|connected|alright|dead|gone|back|fine|on|broken)(?: or (?:is it|what|down|not|something))?(?: just me)?{_NOW}|"
                rf"(?:am i|are we) (?:online|offline|connected|still connected)(?: to the (?:internet|wi ?fi))?{_NOW}|(?:do i|have i|do we) (?:have|got) (?:any )?(?:internet|wi ?fi|a connection){_NOW}|"
                rf"why(?:'s| is| isn't|'s) {_NET} (?:not )?{_SO}(?:down|out|working|dead|broken){_NOW}|{_NET}(?:'s| is| has)? {_SO}(?:not working|down|out|gone|dead|dropped|broken|isn't working|stopped working|keeps dropping){_NOW}|"
                rf"(?:check|test) {_NET}|what(?:'s| is) my ping{_NOW}|{_NET} isn't working{_NOW}|what(?:'s| is) wrong with {_NET}{_NOW}",
    "all": rf"how(?:'s| is) {_PC}(?: doing| running| holding up| feeling)?{_NOW}|(?:check|run a check on|look over|diagnose) {_PC}(?:'s)?(?: health| status)?|(?:check )?(?:pc|computer|system) health(?: check)?|"
           rf"(?:run|do|give me) an? (?:pc |system |computer )?(?:health check|diagnostics?|check ?up)(?: on {_PC})?|is {_PC} (?:ok|okay|healthy|alright|fine|in good shape|running (?:ok|okay|well|fine)){_NOW}|"
           rf"is (?:anything|something|there anything) wrong with {_PC}|what(?:'s| is) wrong with {_PC}{_NOW}|how healthy is {_PC}|{_PC} health",
    "warnings off": rf"(?:stop|don't|no more|quit) (?:warn(?:ing|ings)?|telling|tell|nagging|nag|bugging)(?: me)? (?:about |when )?(?:{_PC}|(?:my |the )?(?:{_DISK}|memory|{_GPU}))(?:'s)?(?: health| being full| is full)?(?: any ?more)?|"
                    r"(?:turn|switch) off (?:the |your )?(?:pc|computer|health|storage) warnings|(?:stop|no more) (?:the )?(?:pc|computer|health|storage) warnings|(?:turn|switch) (?:the |your )?(?:pc|computer|health|storage) warnings off",
    "warnings on": rf"(?:turn|switch) (?:back )?on (?:the |your )?(?:pc|computer|health|storage) warnings|(?:turn|switch) (?:the |your )?(?:pc|computer|health|storage) warnings (?:back )?on|"
                   rf"warn me (?:about |if |when )(?:something's wrong with )?(?:{_PC}|my {_DISK})(?:'s| is)?(?: health| full| nearly full| in trouble)?",
}
_ASKS = {k: re.compile(v) for k, v in _ASKS.items()}


def asked(text: str) -> tuple[str, str] | None:
    """(kind, drive letter or "") if `text` is a plain question about this PC's health, else None."""
    t = re.sub(r"[^a-z0-9' ]+", " ", text.lower().replace("’", "'"))
    t = re.sub(r"\s+", " ", re.sub(r"\b([a-z]) ?: ?\\?", r"\1 ", t)).strip()
    t = re.sub(r"^(?:(?:hey|ok|okay|so|and|but|well|jarvis|please|tell me|can you|could you|do you know|any idea|check if|check whether|see if|bro|man|dude) )+", "", t)
    t = re.sub(r"(?: (?:jarvis|please|sir|for me|bro|man|dude|do you know|or what|can you tell|thanks))+$", "", t)
    if not t or len(t.split()) > 14:
        return None
    # "tell me how hot my card is", "check if my internet is down": the same words in another order
    m = re.fullmatch(rf"(how (?:hot|warm|full|fast|busy)|what's using|why) ((?:my |the )?(?:{_GPU}|{_CPU}|{_PC}|{_NET}|{_DISK}|everything)) is(?: (.+))?", t)
    if m:
        t = f"{m[1]} is {m[2]}{' ' + m[3] if m[3] else ''}"
    m = re.fullmatch(rf"({_NET}) is ((?:down|up|working|ok|okay)(?: or not)?)", t)
    if m:
        t = f"is {m[1]} {m[2]}".removesuffix(" or not")
    for kind, wanted in _ASKS.items():
        if wanted.fullmatch(t):
            drive = re.search(r"\b([a-z]) drive\b", t)
            return kind, drive[1].upper() if drive and kind in ("storage", "space") else ""
    return None


# ---------- words ----------
def size(n: float) -> str:
    """As Windows counts them: "12 gigabytes", "1.4 terabytes"."""
    if n >= 1000 * GB:
        t = n / GB / 1024
        return f"{t:.1f}".removesuffix(".0") + (" terabytes" if round(t, 1) != 1 else " terabyte")
    if n >= GB * 0.95:
        g = n / GB
        return f"{g:.1f}".removesuffix(".0") + " gigabytes" if g < 9.5 and round(g, 1) != 1 else f"{g:.0f} gigabyte" + ("s" if round(g) != 1 else "")
    return f"{max(1, round(n / 2 ** 20))} megabytes"


def short(n: float) -> str:
    return re.sub(r" (\w)\w+bytes?$", lambda m: f" {m[1].upper()}B", size(n))


def _list(names: list[str]) -> str:
    return names[0] if len(names) == 1 else f"{', '.join(names[:-1])} and {names[-1]}"


def _cap(s: str) -> str:
    return s[:1].upper() + s[1:]


def drive(d: Disk) -> str:
    return f"the {d.name} drive" if re.fullmatch("[A-Z]", d.name) else "the disk"


def low_on_space(d: Disk) -> bool:
    return d.free < min(d.total * 0.1, 25 * GB)


def _table(head: list[str], rows: list[list[str]]) -> str:
    clean = [[str(c).replace("|", "/").replace("\n", " ") for c in r] for r in rows]
    return "\n".join("| " + " | ".join(r) + " |" for r in [head, ["---"] * len(head), *clean])


def _clock(at: float) -> str:
    return datetime.fromtimestamp(at).strftime("%I:%M %p").lstrip("0")


class Trouble:
    """One thing wrong. score: how likely it is to be the cause."""

    def __init__(self, score: float, says: str, by: App | None = None, fix: str = ""):
        self.score, self.says, self.by, self.fix = score, says, by, fix


class Health:
    def __init__(self, pc=None, *, readings=None, storage: Storage | None = None, path: Path | None = None, user: str = "sir",
                 warn: bool = True, disk_gb: float | None = None, quiet_from="23:00", quiet_until="07:00", now=datetime.now,
                 away=lambda: False, muted=lambda: False, playing=lambda: None, settle: float = 4.0):
        """pc: closes programs and lists windows (actions/pc.py). readings: where the numbers come from.
        playing: the game being played, or None. disk_gb: warn when a drive has less than this left."""
        from .headsup import _clock as clock_time

        self.pc, self.readings, self.storage = pc, readings or Readings(), storage or Storage()
        self.path, self.user, self.now, self.settle, self.disk_gb = path, user, now, settle, disk_gb
        self.away, self.muted, self.playing = away, muted, playing
        self.quiet_from, self.quiet_until = clock_time(quiet_from), clock_time(quiet_until)
        self.announce = None  # says something later, set by main
        self.card: dict | None = None  # the details behind the last answer
        self.looks: deque = deque(maxlen=REMEMBERED)  # (when, processor, memory, the busiest program, its share)
        self.warn = warn
        self.said: dict[str, str] = {}  # trouble already mentioned -> when
        self._running: dict[str, int] = {}  # how many looks in a row something has been wrong
        self._last = None
        self._disks_checked: datetime | None = None
        try:
            d = json.loads(path.read_text(encoding="utf-8")) if path and path.exists() else {}
            self.said, self.warn = dict(d.get("said", {})), bool(d.get("warn", warn))
        except (OSError, ValueError, TypeError, AttributeError):
            pass

    # ---------- answering ----------
    def answer(self, kind: str, which: str = "") -> tuple[str, App | None]:
        """(what to say, a program worth offering to close or None). The details are left in self.card.
        which: a drive letter, for storage."""
        self.card = None
        kind = kind.strip().lower()
        if kind in ("warnings on", "warnings off"):
            self.warn = kind.endswith("on")
            self._save(choice=True)
            return (f"I'll speak up if something's really wrong with your PC, {self.user}." if self.warn else
                    f"No more warnings about your PC, {self.user}. You can still ask."), None
        if kind == "heat":
            return self._heat(), None
        if kind in ("storage", "space"):
            return self._storage(which, just_space=kind == "space"), None
        if kind == "internet":
            return self._internet(self.readings.net()), None
        if kind == "speed":
            return self._speed(), None
        if kind == "earlier":
            before = self._earlier()
            if before:
                return before, None
        if kind == "numbers":
            return self._numbers(), None
        return self._slow(everything=kind == "all", earlier=kind == "earlier")

    def _look(self) -> Now:
        return self.readings.now(windows=getattr(self.pc, "windows", None) or (lambda: []))

    def troubles(self, n: Now, net: Net | None = None) -> list[Trouble]:
        """What is wrong, worst first."""
        found, game = [], self.playing()
        top = {by: max(n.apps, key=lambda a: getattr(a, by), default=App("")) for by in ("cpu", "memory", "gpu")}
        if n.cpu >= BUSY:
            a = top["cpu"]
            found.append(Trouble(n.cpu, f"the processor is flat out at {n.cpu:.0f} percent" +
                                 (f", and {a.label} is using {'half' if 48 <= a.cpu <= 52 else f'{a.cpu:.0f} percent'} of it" if a.cpu >= HOG else ", spread over many programs"),
                                 a if a.cpu >= HOG else None))
        elif top["cpu"].cpu >= HALF and not top["cpu"].game:  # Windows keeps a program in the background to some of the cores
            a = top["cpu"]
            found.append(Trouble(75, f"{a.label} is working hard, using {a.cpu:.0f} percent of the processor", a))
        if n.memory >= FULL:
            a = top["memory"]
            big = n.memory_total and 100 * a.memory / n.memory_total >= HOG
            found.append(Trouble(n.memory + (5 if n.memory >= 95 else 0), f"memory is nearly full, {n.memory_used / GB:.0f} of {n.memory_total / GB:.0f} gigabytes" +
                                 (f", and {a.label} has {a.memory / GB:.0f} of them" if big else ", spread over many programs"), a if big else None))
        c = n.card
        if c and c.temperature is not None and c.temperature >= (c.limit or HOT + 2) - 2:
            found.append(Trouble(97, f"the graphics card is at {c.temperature} degrees, which is hot enough to slow itself down", None, "Better airflow round the case would help."))
        if c and c.load is not None and c.load >= 95 or top["gpu"].gpu >= 95:
            a = top["gpu"]
            if a.game or game:
                rest = max((x for x in n.apps if x is not a and not x.game), key=lambda x: x.gpu, default=App(""))
                found.append(Trouble(60, "the graphics card is flat out, which is normal in a game" +
                                     (f", but {rest.label} is taking {rest.gpu:.0f} percent of it" if rest.gpu >= 10 else ". Lower graphics settings would ease it"),
                                     rest if rest.gpu >= 10 else None))
            else:
                found.append(Trouble(80, "the graphics card is flat out" + (f", mostly with {a.label}" if a.gpu >= HOG else ""), a if a.gpu >= HOG else None))
        for d in n.disks:
            if low_on_space(d):
                found.append(Trouble(90 if d.free < 5 * GB else 70, f"{drive(d)} is nearly full, with {size(d.free)} left"))
            if d.busy is not None and d.busy >= 90:
                found.append(Trouble(85, f"{drive(d)} is working flat out, so anything that needs a file has to wait"))
        if net and not net.online:
            found.append(Trouble(88, "the internet isn't answering"))
        elif net and net.ms and net.ms > SLOW_ANSWER:
            found.append(Trouble(65 if not game else 86, f"the internet is slow to answer, {net.ms:.0f} milliseconds"))
        return sorted(found, key=lambda t: -t.score)

    def _slow(self, everything: bool = False, earlier: bool = False) -> tuple[str, App | None]:
        got: dict = {}
        asking = threading.Thread(target=lambda: got.update(net=self.readings.net()), daemon=True)
        asking.start()
        n = self._look()
        asking.join(4)
        net = got.get("net")
        found = self.troubles(n, net)
        self.card = self._vitals_card(n, net, found)
        c = n.card
        quick = f"the processor is at {n.cpu:.0f} percent and memory at {n.memory:.0f}"
        if c and c.load is not None and c.load >= 60:  # not wrong, but worth knowing
            a = max(n.apps, key=lambda a: a.gpu, default=App(""))
            quick = f"{quick.replace(' and', ',')}, and the graphics card at {c.load:.0f}{f', mostly with {a.label}' if a.gpu >= HOG else ''}"
        if not found:
            if everything:
                warm = f", the graphics card is at {c.temperature} degrees" if c and c.temperature is not None else ""
                full = max(n.disks, key=lambda d: d.percent, default=None)
                room = f", and {drive(full)} has {size(full.free)} free" if full else ""
                return f"Your PC's in good shape, {self.user}: {quick}{warm}{room}.", None
            lead = f"I didn't see anything earlier, and nothing's straining now, {self.user}" if earlier else f"Nothing's straining right now, {self.user}"
            before = "" if earlier else self._earlier()
            restart = f" It's been on for {n.days_on:.0f} days, so a restart may help." if n.days_on >= LONG_ON else ""
            return f"{lead}: {quick}.{' ' + before if before else ''}{restart or ('' if before else self._smallest(n))}", None
        first = found[0]
        said = f"{_cap(first.says)}."
        second = next((t for t in found[1:] if t.score >= 70), None)
        if second and not self.playing():
            said += f" {_cap(second.says)} too." if not second.says.endswith("wait") else f" Also, {second.says}."
        by = next((t.by for t in (first, second) if t and t.by and t.by.closeable), None)
        if first.fix and not by:
            said += f" {first.fix}"
        elif first.by and first.by.name == ME:
            said += " I'm sorry, that's me. Saying goodbye and starting me again would clear it."
        elif n.days_on >= LONG_ON and not by:
            said += f" It's been on for {n.days_on:.0f} days, so a restart may help."
        return said, by

    @staticmethod
    def _smallest(n: Now) -> str:
        """With nothing wrong: a program using a whole processor core may be slow by itself."""
        import os

        a = max((a for a in n.apps if a.name != ME and a.name.lower() not in SYSTEM), key=lambda a: a.cpu, default=None)
        one = 100 / (os.cpu_count() or 1)
        return f" The busiest program is {a.label}." if a and a.cpu >= max(0.8 * one, 3) else ""

    def _earlier(self) -> str:
        """The worst of the last hour, if it was bad."""
        bad = [x for x in self.looks if x[1] >= BUSY or x[2] >= FULL]
        if not bad:
            return ""
        at, cpu, memory, name, share = max(bad, key=lambda x: max(x[1], x[2]))
        what = f"the processor was at {cpu:.0f} percent" if cpu >= BUSY else f"memory was {memory:.0f} percent full"
        return f"At {_clock(at)} {what}{f', mostly {name}' if name and share >= HOG and cpu >= BUSY else ''}."

    def _numbers(self) -> str:
        n = self._look()
        self.card = self._vitals_card(n, None, [])
        c = n.card
        gpu = f" The graphics card is at {c.load:.0f} percent." if c and c.load is not None else ""
        return f"The processor is at {n.cpu:.0f} percent, and memory at {n.memory:.0f}: {n.memory_used / GB:.0f} of {n.memory_total / GB:.0f} gigabytes.{gpu}"

    def _vitals_card(self, n: Now, net: Net | None, found: list[Trouble]) -> dict:
        c, rows = n.card, [["Processor", f"{n.cpu:.0f}%"], ["Memory", f"{n.memory:.0f}% ({short(n.memory_used)} of {short(n.memory_total)})"]]
        if c:
            rows.append([f"Graphics card ({c.name})", ", ".join(x for x in (
                f"{c.load:.0f}%" if c.load is not None else "", f"{c.temperature} °C" if c.temperature is not None else "",
                f"{short(c.used)} of {short(c.total)}" if c.total else "") if x)])
        rows += [[_cap(drive(d)), f"{d.percent:.0f}% full, {short(d.free)} free"] for d in n.disks]
        if net:
            rows.append(["Internet", ("Up" + (f", answers in {net.ms:.0f} ms" if net.ms else "")) if net.online else "Not answering"])
        rows.append(["Last restarted", "today" if n.days_on < 1 else f"{n.days_on:.0f} day{'s' if n.days_on >= 1.5 else ''} ago"])
        parts = ["\n".join(f"- {_cap(t.says)}" for t in found), _table(["", "Now"], rows)]
        busy = sorted(n.apps, key=lambda a: -(a.cpu + a.gpu + (100 * a.memory / n.memory_total if n.memory_total else 0)))[:8]
        if busy:
            parts.append("### Using the most\n" + _table(["Program", "Processor", "Memory", "Graphics"], [
                [_cap("me, Jarvis" if a.name == ME else a.label), f"{a.cpu:.0f}%", short(a.memory), f"{a.gpu:.0f}%"] for a in busy]))
        return {"title": "How your PC is doing", "text": "\n\n".join(p for p in parts if p)}

    # ---------- heat ----------
    def _heat(self) -> str:
        c = self.readings.card()
        warm = self.readings.thermal() if not c else None
        if warm is not None:
            how = ("It isn't running hot at all", "It's a bit warm, which is normal when it's working", "It's hot, so it's slowing itself down",
                   "It's much too hot. Close what you can, and give it some air")[min(max(warm, 0), 3)]
            return f"{how}, {self.user}. A Mac doesn't share its temperature in degrees, only how it's coping."
        if not c or c.temperature is None:
            return (f"I can't read any temperatures here, {self.user}. Windows doesn't share the processor's, and I can only "
                    "read graphics cards made by NVIDIA.")
        limit, t = c.limit or HOT + 5, c.temperature
        how = "right at its limit, so it's slowing itself down" if t >= limit - 2 else "hot, but still inside its limit" if t >= limit - 10 else \
            "warm, which is normal when it's working" if t >= 65 else "comfortable"
        rows = [["Temperature", f"{t} °C"], ["Slows itself down at", f"{limit} °C"]]
        rows += [["Working at", f"{c.load:.0f}%"]] if c.load is not None else []
        rows += [["Fan", f"{c.fan}%" if c.fan else "stopped, it doesn't need it"]] if c.fan is not None else []
        self.card = {"title": f"Graphics card: {c.name}" if c.name else "Graphics card",
                     "text": _table(["", "Now"], rows) + "\n\nWindows doesn't share the processor's temperature, so I can only read the graphics card's."}
        return f"Your graphics card is at {t} degrees, {self.user}. That's {how}."

    # ---------- storage ----------
    def _storage(self, which: str = "", just_space: bool = False) -> str:
        disks = self.readings.disks()
        if which:
            found = [d for d in disks if d.name == which.upper()[:1]]
            if not found:
                return f"I can't see a {which.upper()[:1]} drive on this PC, {self.user}."
            disks = found
        if not disks:
            return f"I can't read this PC's disks, {self.user}."
        room = _list([f"{drive(d)} has {size(d.free)} free of {size(d.total)}" for d in disks])
        self.card = {"title": "Your storage", "text": self._drives_table(disks)}
        if just_space:
            low = [d for d in disks if low_on_space(d)]
            return f"{_cap(room)}.{' ' + _cap(_list([drive(d) for d in low])) + (' is' if len(low) == 1 else ' are') + ' nearly full.' if low else ''}"
        names = [d.name for d in disks]
        age = self.storage.age(names)
        if age is not None and age < TOO_OLD:
            if age > RECOUNT_AFTER and not self.playing():
                self.storage.start(disks, gently=True)  # so the next answer is newer
            return self._using(disks, age)
        if self.storage.busy.is_set():
            return f"I'm still adding it up, {self.user}: {size(self.storage.seen)} so far. {_cap(room)}."

        def tell():
            if self.announce:
                said = self._using(disks, 0)
                self.announce(f"I've been through your storage, {self.user}. {said}", card=self.card)
        self.storage.start(disks, tell if self.announce else None, gently=bool(self.playing()))
        if not self.announce:
            self.storage.wait(600)
            return self._using(disks, 0)
        return f"{_cap(room)}. I'm adding up what's using it, and I'll tell you in about a minute."

    def _drives_table(self, disks: list[Disk]) -> str:
        return _table(["Drive", "Full", "Free", "Size"], [[_cap(drive(d)), f"{d.percent:.0f}%", short(d.free), short(d.total)] for d in disks])

    def _using(self, disks: list[Disk], age: float) -> str:
        """The biggest things on the drive that is fullest, and every drive on the card."""
        counted = [d for d in disks if d.name in self.storage.drives]
        if not counted:
            return f"I couldn't add up what's on {drive(disks[0])}, {self.user}."
        parts = [self._drives_table(disks)]
        for d in sorted(counted, key=lambda d: -d.percent):
            found = self.storage.drives[d.name]
            top = list(found["things"].items())[:10]
            if not top:
                continue
            parts.append(f"### {_cap(drive(d))}\n```chart\nbar GB\n" + "\n".join(f"{_cap(spoken(k)).replace(':', ' ')[:40]}: {v[0] / GB:.1f}" for k, v in top) + "\n```")
            parts.append("\n".join(f"- {_cap(spoken(k))}: `{v[1]}`" + self._mostly(v) for k, v in top[:6]))
            easy = self._easy(found)
            if easy:
                parts.append("### Usually safe for you to clear\n" + "\n".join(f"- {_cap(k)}: {short(n)}" for k, n in easy))
            big = found["files"][:5]
            if big:
                parts.append("### Biggest single files\n" + _table(["File", "Size"], [[f"`{p}`", short(n)] for n, p in big]))
        parts.append("I never delete anything. To clear space yourself, say \"open storage settings\", or ask me to open one of these folders.")
        self.card = {"title": "What's using your storage", "text": "\n\n".join(parts)}
        d = max(counted, key=lambda d: d.percent)
        top = list(self.storage.drives[d.name]["things"].items())[:3]
        when = f" when I last looked, {_ago(age)}" if age > 3 * RECOUNT_AFTER else ""
        biggest = f"The biggest things on it{when} are {_list([f'{spoken(k)} at {size(v[0])}' for k, v in top])}." if top else ""
        easy = [e for e in self._easy(self.storage.drives[d.name]) if e[1] >= 5 * GB][:1]
        clear = f" The easiest thing to clear is {easy[0][0]}: {size(easy[0][1])}." if easy else ""
        return f"{_cap(drive(d))} is {d.percent:.0f} percent full, with {size(d.free)} free. {biggest}{clear}".strip()

    @staticmethod
    def _easy(found: dict) -> list[tuple[str, float]]:
        """Things that can go without being missed, and their size, biggest first."""
        t, easy = found["things"], []
        for name, says in (("the Recycle Bin", "the Recycle Bin"), ("temporary files", "temporary files"), ("the previous Windows", "the previous Windows"),
                           ("Steam's unfinished downloads", "Steam's unfinished downloads")):
            if name in t:
                easy.append((says, t[name][0]))
        cache = sum(n for v in t.values() for part, n in v[2].items() if part.lower() in ("dxcache", "glcache"))
        easy += [("the graphics card's shader cache, which games rebuild", cache),
                 ("a Windows crash report", sum(n for n, p in found["files"] if p.lower().endswith("memory.dmp")))]
        return sorted((e for e in easy if e[1] >= GB), key=lambda e: -e[1])

    @staticmethod
    def _mostly(v: list) -> str:
        name, n = next(iter(v[2].items()), ("", 0))
        return f", mostly {name} ({short(n)})" if len(name) > 2 and n > 0.4 * v[0] and n > GB else ""

    # ---------- the internet ----------
    def _internet(self, net: Net) -> str:
        rows = [["This PC is on a network", "yes" if net.connected else "no"],
                ["The router answers", {True: "yes", False: "no", None: "couldn't tell"}[net.router]],
                ["The internet answers", f"yes, in {net.ms:.0f} ms" if net.ms else "yes" if net.online else "no"],
                ["Site names can be looked up", "yes" if net.names else "no"]]
        self.card = {"title": "Your internet", "text": _table(["Check", ""], rows)}
        if net.sign_in:
            return f"You're on a network, {self.user}, but it wants you to sign in first. Open any page in your browser and it should ask."
        if not net.connected:
            return f"This PC isn't connected to any network, {self.user}. Check the Wi-Fi is on, or the cable is in."
        if not net.online:
            if net.router:
                return f"Yes, it's down, {self.user}. Your router is answering but nothing beyond it is, so the trouble is with the router's own line or your provider."
            if net.router is False:
                return f"It's down, {self.user}, and your router isn't answering either. Restarting the router is the thing to try."
            return f"It's down, {self.user}. Nothing outside is answering."
        if not net.names:
            return f"You're connected, {self.user}, but site names can't be looked up, so pages won't open. Restarting the router usually clears that."
        if net.ms and net.ms > SLOW_ANSWER:
            return f"The internet's up, {self.user}, but slow to answer: {net.ms:.0f} milliseconds, where under 50 is usual."
        return f"The internet's up, {self.user}{f', and answering in {net.ms:.0f} milliseconds' if net.ms else ''}. If one site won't open, the trouble is at their end."

    def _speed(self) -> str:
        net = self.readings.net()
        if not net.online or net.sign_in or not net.names:
            return self._internet(net)
        fast = self.readings.download_speed()
        if not fast:
            return f"The internet's up, {self.user}, but the speed test didn't answer. Ask me again in a minute."
        self.card = {"title": "Internet speed", "text": _table(["", ""], [["Download", f"{fast:.0f} Mbps"], ["Time to answer", f"{net.ms:.0f} ms" if net.ms else "-"]]) +
                     "\n\nMeasured on this PC with Cloudflare's speed test. Anything else downloading at the time takes its share."}
        good = "plenty for anything" if fast >= 100 else "fine for streaming and calls" if fast >= 25 else "enough for one video at a time" if fast >= 8 else "slow"
        return f"About {fast:.0f} megabits a second down{f', answering in {net.ms:.0f} milliseconds' if net.ms else ''}. That's {good}, {self.user}."

    # ---------- closing a program ----------
    def close(self, a: App) -> str:
        """Ask it to close, as its X does, and say what really happened."""
        name = re.sub(r"\.exe$", "", a.name, flags=re.I)
        self.pc.close(name)
        stop = time.monotonic() + self.settle
        while time.monotonic() < stop:
            if not self._windowed(a.name):
                return f"Closed {a.label}."
            time.sleep(0.25)
        return f"I've asked {a.label} to close, but it's still open. It may be asking you about something unsaved."

    def _windowed(self, name: str) -> bool:
        return name.lower() in {program.lower() for _, _, program in self.pc.windows()}

    # ---------- speaking up ----------
    def _quiet(self) -> bool:
        t, a, b = self.now().time(), self.quiet_from, self.quiet_until
        late = a <= t or t < b if a > b else a <= t < b
        return late or self.away() or self.muted()

    def _save(self, choice: bool = False):
        if not self.path:
            return
        try:
            old = json.loads(self.path.read_text(encoding="utf-8")) if self.path.exists() else {}
        except (OSError, ValueError):
            old = {}
        keep = {"warn": self.warn} if choice or "warn" in old else {}  # config.yaml decides until it is changed by voice
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text(json.dumps({"said": self.said, **keep}), encoding="utf-8")
        except OSError as e:
            print(f"(PC health couldn't be saved: {e})")

    def _held(self, key: str, wrong: bool, looks: int) -> bool:
        """Whether something has been wrong for so many looks in a row."""
        self._running[key] = self._running.get(key, 0) + 1 if wrong else 0
        return self._running[key] >= looks

    def _over(self, key: str):
        if self.said.pop(key, None):
            self._save()

    def _low(self, d: Disk) -> bool:
        return d.free < self.disk_gb * GB if self.disk_gb else low_on_space(d)

    def check(self, n: Now) -> str | None:
        """What to speak up about after this look, or None. Each trouble once, until it has gone away."""
        wrong: dict[str, str] = {}
        for d in n.disks:
            if self._low(d):
                wrong[f"space {d.name}"] = f"{drive(d)} is nearly full, with {size(d.free)} left. Ask what's using your storage and I'll show you."
            elif d.free > 1.5 * (self.disk_gb * GB if self.disk_gb else min(d.total * 0.1, 25 * GB)):
                self._over(f"space {d.name}")
            if d.free < 2 * GB and self._low(d):
                wrong[f"last {d.name}"] = f"{drive(d)} has only {size(d.free)} left. Windows and your apps can start failing at that point."
                wrong.pop(f"space {d.name}")
            elif d.free > 6 * GB:
                self._over(f"last {d.name}")
        if self._held("memory", n.memory >= 95, MEMORY_LOOKS):
            a = max(n.apps, key=lambda a: a.memory, default=None)
            who = f" {_cap(a.label)} has the most, {size(a.memory)}." if a and a.memory > 0.2 * n.memory_total and a.label else ""
            wrong["memory"] = f"its memory has been full for a few minutes, so things will be slow.{who} Ask why it's slow and I'll help you close something."
        elif n.memory < 80:
            self._over("memory")
        c, game = n.card, self.playing()
        if self._held("heat", bool(c and c.temperature is not None and c.temperature >= (c.limit or HOT + 5) - 2), HEAT_LOOKS):
            wrong["heat"] = (f"your graphics card got to {c.temperature} degrees, which is its limit" if game else
                             f"your graphics card has been at {c.temperature} degrees for a few minutes, which is its limit") + \
                ". It slows itself down to stay safe, but check nothing's blocking its fans."
        elif c and c.temperature is not None and c.temperature < 70:
            self._over("heat")
        wrong = {k: v for k, v in wrong.items() if k not in self.said}
        if not wrong or not self.warn or self._quiet():
            return None
        if game:  # said once the game is over (see announce's urgent=False); the rest is still true then
            wrong = {k: v for k, v in wrong.items() if k == "heat"}
            if not wrong:
                return None
        self.said.update(dict.fromkeys(wrong, self.now().isoformat()))
        self.said.update({f"space {k[5:]}": self.now().isoformat() for k in wrong if k.startswith("last ")})
        self._save()
        return f"Something about your PC, {self.user}: {' Also, '.join(wrong.values())}"

    def check_disks(self) -> str | None:
        """Once a day: a disk that says it is failing."""
        now = self.now()
        if not self.warn or self._quiet() or self.playing() or (self._disks_checked and now - self._disks_checked < CHECK_DISKS_EVERY):
            return None
        self._disks_checked = now
        bad = [name for name in self.readings.failing_disks() if f"failing {name}" not in self.said]
        if not bad:
            return None
        self.said.update({f"failing {name}": now.isoformat() for name in bad})
        self._save()
        return f"This one matters, {self.user}: Windows says your disk {_list(bad)} is failing. Copy anything you'd hate to lose off it soon."

    def look(self) -> str | None:
        """One look, kept for later, and what to speak up about. Doesn't go through the programs during a game."""
        import psutil

        times, at = psutil.cpu_times(), time.monotonic()
        programs = None if self.playing() else self.readings._processes()
        last, self._last = self._last, (times, at, programs)
        n = self.readings.light(_share(last[0], times) if last else 0.0)
        top = None
        if last and programs and last[2] and at - last[1] < 5 * LOOK_EVERY:  # not across a sleep
            n.apps = self.readings._apps(last[2], programs, at - last[1], {})
            top = max(n.apps, key=lambda a: a.cpu, default=None)
            self.readings._describe(n.apps, set(), most=1)
        if last:
            self.looks.append((time.time(), n.cpu, n.memory, top.label if top else "", top.cpu if top else 0.0))
        return self.check(n) or self.check_disks()

    def run(self, every: float = LOOK_EVERY):
        """Keep an eye on it, for ever, on a thread of its own."""
        def loop():
            time.sleep(every / 2)  # not while he's still starting
            while True:
                try:
                    said = self.look()
                    if said and self.announce:
                        self.announce(said)
                except Exception as e:
                    print(f"[health] {e.__class__.__name__}: {e}")
                time.sleep(every)
        threading.Thread(target=loop, name="health", daemon=True).start()


def _ago(seconds: float) -> str:
    hours = round(seconds / 3600)
    return f"{hours} hours ago" if hours < 24 else "yesterday" if hours < 48 else f"{hours // 24} days ago"


def make_health(cfg, pc) -> Health | None:
    """From config.yaml's `health:` section; on when it's missing, None when switched off."""
    c = cfg.raw.get("health") or {}
    if not c.get("enabled", True):
        return None
    workspace = cfg.path(cfg.codex.get("workspace", "./workspace"))
    quiet = cfg.raw.get("headsup") or {}  # the same hours as the other things he says unasked
    return Health(pc, storage=Storage(workspace / ".jarvis_storage.json"), path=workspace / ".jarvis_health.json",
                  user=cfg.raw.get("user_name", "sir"), warn=bool(c.get("warnings", True)),
                  disk_gb=float(c.get("disk_space_gb") or 0) or None,
                  quiet_from=quiet.get("quiet_from", "23:00"), quiet_until=quiet.get("quiet_until", "07:00"))
