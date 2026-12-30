"""What was copied today, to paste again by what it was: "paste the link I copied before lunch".

- "Paste the paragraph about supply I copied this morning", "copy the phone number I copied an hour ago", "open the YouTube link
  I copied earlier", "paste all the links I copied today".
- "No, the one before that", straight after, takes it out and puts the one before in its place.
- "What did I copy today?" lists them on the display. Then "paste the second one".
- "Forget what I copied", "stop remembering what I copy", "start remembering what I copy".

What is copied is private, so it is only ever in memory: never on disk, in the log, in the conversation or shown to a model, and
all gone at the end of the day (4 AM, for late evenings) or when he closes. Left out from the start: whatever a password manager or
a private window marks as secret, anything from a password manager, a terminal or a sign-in or payment page, and what looks like a
password, a code or a card number. The clipboard itself is in actions/clipboard.py and mac/desk.py.
"""
from __future__ import annotations

import mimetypes
import os
import re
import threading
import time
import weakref
import zlib
from contextlib import contextmanager, nullcontext
from dataclasses import dataclass
from datetime import datetime, timedelta
from urllib.parse import unquote, urlsplit

from .actions.pc import ActionError
from .actions.windows import BROWSERS, page_title, web_address
from .conversation import unkept
from .deeds import clock as at_time
from .personality import normalize
from .secrets_out import without_secrets
from .selection import make_desk, off_limits
from .whats_open import _NOT_KEPT, _NOT_KEPT_HOST, DAY_STARTS

LOOK_SECONDS = 0.3
KEEP = 200                    # things
MAX_TEXT = 200_000            # characters of one of them
MAX_PICTURES, MAX_PICTURE_BYTES = 10, 60_000_000  # all of them together, squeezed
SHOWN = 12
THESE = timedelta(minutes=3)  # how long "the second one" is about the list, and "the one before that" about what was pasted
OFFER = timedelta(minutes=1)  # and "yes" about the one he named

LINK, EMAIL, PHONE, NUMBER, TEXT, PICTURE, FILES = "link", "email address", "phone number", "number", "text", "picture", "files"


# ---------- what must not be kept ----------
_FILE_NAME = re.compile(r"[\w ()&+.-]+\.(?:docx?|pdf|pptx?|xlsx?|csv|txt|md|png|jpe?g|gif|mp[34]|mov|wav|zip|py|js|html?|css|json|ya?ml|exe|psd|ai)", re.I)
_PATH = re.compile(r"(?:[A-Za-z]:\\|\\\\|~?/)\S.*")
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_LINK = re.compile(r"(?:https?://|www\.)\S+|(?:[a-z0-9-]+\.)+(?:com|org|net|edu|gov|io|jo|uk|co|me|tv|be|app|dev|ai|gg)(?:/\S*)?", re.I)
_NUMBER = re.compile(r"[-+]?[$€£]?\d[\d,]*(?:\.\d+)?[%°]?")
_CODE = re.compile(r"(?:[A-Z]{1,2}-)?\d(?:[ -]?\d){3,7}")  # a PIN, or a code to sign in with. A year goes too, which does no harm


def _like_a_password(word: str) -> bool:
    """One word that mixes kinds of characters the way passwords and keys do and ordinary words don't."""
    if len(word) < 6 or _LINK.fullmatch(word) or _EMAIL.fullmatch(word) or _FILE_NAME.fullmatch(word) or _PATH.fullmatch(word) or _NUMBER.fullmatch(word):
        return False
    core = word.strip("()[]{}\"'“”‘’.,;:!?")
    lower, upper, digit = (any(f(c) for c in core) for f in (str.islower, str.isupper, str.isdigit))
    odd = any(not c.isalnum() and c not in "-'’./,:()" for c in core)
    if digit and not lower and not upper:
        return odd
    return digit and (lower or upper) and (len(core) >= 8 or odd or word[-1] in "!?" or lower and upper) or odd and len(core) >= 8 and lower and upper or \
        len(core) >= 16 and lower and upper and sum(a.islower() and b.isupper() for a, b in zip(core, core[1:])) >= 4


def secret(text: str) -> bool:
    """Whether this is, or has in it, something that must not be kept. Where it could be either, it is."""
    t = text.strip()
    if _CODE.fullmatch(t) or without_secrets(t) != t:
        return True
    if _LINK.fullmatch(t):
        return False
    words = t.split()
    return len(words) <= 4 and any(map(_like_a_password, words))  # alone, or beside a user name


# ---------- what it is ----------
@dataclass
class Item:
    at: datetime
    kind: str
    text: str = ""            # of a picture, its size
    data: object = None       # a picture's bytes, squeezed; the paths of files
    where: str = ""           # the title of the window it came from, with the site's address
    app: str = ""             # and its program: "Word"

    @property
    def same(self):
        return self.kind, self.data if self.kind == PICTURE else self.text


def kind_of(text: str) -> str:
    t = text.strip()
    if _EMAIL.fullmatch(t.removeprefix("mailto:")):
        return EMAIL
    if _LINK.fullmatch(t):
        return LINK
    if re.fullmatch(r"\+?[\d ()./-]+", t) and 9 <= len(re.sub(r"\D", "", t)) <= 15:
        return PHONE
    return NUMBER if _NUMBER.fullmatch(t) else TEXT


def _host(text: str) -> str:
    try:
        return (urlsplit(text if "://" in text else f"https://{text}").hostname or "").removeprefix("www.")
    except ValueError:
        return ""


def _of_kind(files: Item, kind: str) -> bool:
    """Whether copied files can be "the picture" or "the video"."""
    guess = {PICTURE: ("image",), LINK: ("video", "audio")}.get(kind)
    return not guess or any((mimetypes.guess_type(f)[0] or "").startswith(guess) for f in files.data)


def _called(i: Item) -> str:
    """What to call it aloud. The parts that give something away are marked, so that they are heard and not kept."""
    if i.kind == LINK:
        return f"the link to {unkept(_host(i.text))}" if _host(i.text) else "the link"
    if i.kind == FILES:
        return f"the file {unkept(os.path.basename(i.data[0]))}" if len(i.data) == 1 else f"the {len(i.data)} files"
    if i.kind == TEXT and len(i.text.split()) <= 6 and len(i.text) < 60:
        return f"“{unkept(' '.join(i.text.split()))}”"
    return f"the {i.kind}"


# ---------- what was said ----------
@dataclass
class Ask:
    do: str                          # paste, copy, open or list; forget, off or on; no (the password)
    kinds: tuple = ()                # any will do. () = whatever it was
    words: tuple = ()                # what it was about
    since: datetime | None = None
    until: datetime | None = None
    near: datetime | None = None     # the closest to this
    when: str = ""                   # as it was said
    back: int = 0                    # so many before the last one
    first: bool = False
    all: bool = False
    earlier: bool = False            # so not what is on the clipboard now
    gone: bool = False               # a day that is over


_N = {w: n for n, w in enumerate("zero one two three four five six seven eight nine ten eleven twelve".split())}
_NTH = {w: n for n, w in enumerate("first second third fourth fifth sixth seventh eighth ninth tenth eleventh twelfth".split(), 1)}
_NUM = rf"(?:\d+|{'|'.join(_N)})"
_LEAD = r"(?:(?:please|now|and|then|so|ok|okay|no|can you|could you|would you|will you|i want you to|just) )*"
_VERB = (r"(?:(?P<paste>paste(?: in)?|put(?: in)?|insert|drop(?: in)?|type(?: in| out)?|stick(?: in)?|give me|get me|bring back|get back|grab)|(?P<copy>copy|re-?copy)|(?P<open>open(?: up)?|go to|take me to)|"
         r"(?P<list>show me|show|find|list|tell me|what was|what were|what's|which was))")
_I = r"(?:(?:that|which) )?i(?:'ve| have|'d| had)?(?: just)? copied"
_HERE = r"(?: (?:here|in here|in there|right here|in|again|back|for me|back in|onto the clipboard|to (?:my|the) clipboard|on (?:my|the) clipboard))*"
_ASK = re.compile(rf"{_LEAD}{_VERB}(?: back)? (?P<what>.+?) {_I}(?P<tail>(?: .+?)?){_HERE}")
_FROM = re.compile(rf"{_LEAD}(?:(?P<paste>paste|insert)|(?P<copy>copy)) (?P<what>.+?) from (?P<tail>.+?){_HERE}")  # "paste the link from before lunch"
_LIST = re.compile(rf"{_LEAD}(?:what (?:did i copy|have i copied|did i have copied)|(?:show me |show |list |tell me )(?:everything|all|all the things|the things|what|the stuff) {_I}|"
                   rf"(?:show me |show |open |list |what's in |what's on )?(?:my |the )?(?:clipboard|copy) history)(?P<tail>(?: .+)?)")
_OURS = r"(?:(?:what(?:ever)?|everything|anything|all|the things|the stuff|things|stuff)(?: that)? i(?:'ve| have)? (?:copy|copied)|my (?:clipboard|copy) history|(?:my|the) copied things)"
_FORGET = re.compile(rf"{_LEAD}(?:forget|delete|erase|clear|wipe) (?:all (?:of )?)?{_OURS}(?: today| so far| earlier)*")
_OFF = re.compile(rf"{_LEAD}(?:stop|quit|don't|do not) (?:remember(?:ing)?|keep(?:ing)?(?: track of)?|sav(?:e|ing)|track(?:ing)?|watch(?:ing)?|record(?:ing)?) {_OURS}(?: any ?more)?")
_ON = re.compile(rf"{_LEAD}(?:start|resume|go back to|you can)(?: (?:start|again))? (?:remember(?:ing)?|keep(?:ing)?(?: track of)?|sav(?:e|ing)|track(?:ing)?|record(?:ing)?) {_OURS}(?: again)?")
_PICK = re.compile(rf"{_LEAD}(?:(?P<verb>paste|copy|open|type|insert|put(?: in)?) )?(?:the )?(?:(?P<nth>{'|'.join(_NTH)}|last)(?: one)?|number (?P<n>{_NUM})){_HERE}")
_BEFORE = re.compile(r"(?:(?:no|nope|not that one|wrong one|not that|no not that one|sorry) )*(?:i (?:meant|want) )?(?:(?:paste|try|use|put(?: in)?) )?(?:the (?:one|link|text|thing) before(?: that| it| this)?(?: one)?|the (?:other|previous|earlier) one|the one i copied before(?: that| it)?)"
                     r"(?: instead| please)*|(?:(?:no|nope) )?(?:not that one|wrong one|that's the wrong one|that's not (?:it|the one))")
_YES = re.compile(r"(?:(?:yes|yeah|yep|sure|ok|okay|perfect|please) )*(?:(?:paste|copy|use|open|put) (?:it|that|that one)(?: in| here)?|that's (?:it|the one)|that one|yes|yeah|yep|sure|ok|okay|go ahead|do it)(?: please)?")

_KINDS = (  # the word for it, and what that can be
    (r"(?:web ?)?(?:links?|urls?)|web ?(?:sites?|pages?|address(?:es)?)|sites?", (LINK,)),
    (r"(?:videos?|songs?|articles?)", (LINK, FILES)),
    (r"e-?mail address(?:es)?|e-?mails?", (EMAIL, TEXT)),
    (r"(?:home |street )?address(?:es)?", (EMAIL, TEXT, LINK)),
    (r"(?:tele)?(?:phone|mobile|cell) numbers?", (PHONE,)),
    (r"numbers?|prices?|amounts?", (PHONE, NUMBER)),
    (r"pictures?|images?|photos?|screen ?shots?|pics?", (PICTURE, FILES)),
    (r"files?|documents?|pdfs?|folders?", (FILES,)),
    (r"paragraphs?|text|quotes?|quotations?|sentences?|passages?|(?:bit|piece|block) of text|bits?|extracts?|code|names?|titles?|words?|phrases?|messages?|questions?|answers?|equations?|formulas?|poems?|definitions?|notes?|lists?|captions?|paths?",
     (TEXT, NUMBER, EMAIL, PHONE)),
    (r"what(?:ever)?|things?|ones?|stuff|it|items?|everything", ()))
_SMALL = set("a an the that this those these my our some of to for in on at and or with about from by it is was one thing i me which what where had last first latest from saying says said called titled "
             "starting beginning mentions mentioning mentioned talks talking talked regarding containing window app website site page".split())
_SECRET = re.compile(r"\b(?:pass ?words?|pass ?codes?|pins?|pin codes?|card numbers?|(?:security|verification|log-?in|sign-?in) codes?)\b")
_WITHIN = r"(?:about|around|roughly|like|maybe|something like|at least|over|more than|almost|nearly) "
_AGO = re.compile(rf"(?:{_WITHIN})?(?P<n>an?|{_NUM}|half an|a couple(?: of)?|a few|several|some)? ?(?P<unit>hours?|minutes?|mins?)(?P<half> and a half)? (?:ago|earlier|back)")
_CLOCK = rf"(?P<h>{_NUM})(?: (?P<m>\d\d|fifteen|thirty|forty five))?(?: ?(?P<ap>am|pm|a m|p m|o'clock|in the morning|in the afternoon|in the evening|at night|this morning|this afternoon|this evening|tonight))?"
_AT = re.compile(rf"(?:at |around |about |at about |at around )+{_CLOCK}")
_SIDE = re.compile(rf"(?P<side>before|after|since|by) {_CLOCK}")
_BETWEEN = re.compile(rf"between {_CLOCK} and (?P<h2>{_NUM})(?: (?P<m2>\d\d))?(?: ?(?P<ap2>am|pm|a m|p m))?")
_PARTS = (  # hours of the day, from its start at 4 AM. "Lunch" is the hour from one
    (r"(?:just |right )?before (?:lunch|noon|midday)(?: ?time| ?break)?", None, 13), (r"(?:just |right )?after (?:lunch|noon|midday)(?: ?time| ?break)?", 13, None),
    (r"(?:at|over|during|around) (?:lunch|noon|midday)(?: ?time| ?break)?", 12, 14.5), (r"(?:earlier )?this morning|in the morning|(?:first thing|early)(?: today| this morning)?", None, 12),
    (r"(?:earlier )?this afternoon|in the afternoon", 12, 18), (r"(?:earlier )?(?:this evening|tonight)|in the evening", 17, None),
    (r"before (?:dinner|supper)", None, 19), (r"after (?:dinner|supper)", 19, None), (r"before breakfast", None, 9), (r"before school", None, 8.5), (r"after school", 14.5, None))
_GONE = re.compile(r"(?:(?:on |last |from )*(?:yesterday(?: \w+)?|last night|last week|(?:mon|tues|wednes|thurs|fri|satur|sun)day)|the other day|\w+ days? ago|days ago)")
_EARLIER = re.compile(r"(?:(?:from )?(?:earlier(?: on)?|a (?:while|bit) ago|a while back|before|some time ago|hours ago)(?: today)?)")
_BACK = re.compile(r"before (?:that|it|this|this one|that one|the last one|the last thing|the latest one)")
_NOW = re.compile(r"(?:today|so far|so far today|just now|a (?:moment|second|minute) ago|recently|lately)")


def _hour(h: str, m: str | None, ap: str | None, now: datetime, day: datetime) -> datetime | None:
    """A time of day as he'd mean it now: the last one there was."""
    hour, minute = _N.get(h) if h in _N else int(h), {None: 0, "fifteen": 15, "thirty": 30, "forty five": 45}.get(m, m)
    if not 0 < hour < 24 or int(minute) > 59:
        return None
    ap = (ap or "").replace(" ", "")
    if ap in ("pm", "intheafternoon", "intheevening", "atnight", "thisafternoon", "thisevening", "tonight") and hour < 12:
        hour += 12
    elif ap in ("am", "inthemorning", "thismorning"):
        hour %= 12
    both = [hour] if hour > 12 or ap not in ("", "o'clock") else [hour % 12, hour % 12 + 12]
    times = [t if t >= day else t + timedelta(days=1) for t in (day.replace(hour=x, minute=int(minute)) for x in both)]
    return max((t for t in times if t <= now), default=None)


def _numbered(word: str) -> int:
    return int(word) if word.isdigit() else _N.get(word) or _NTH[word]


def day_of(now: datetime) -> datetime:
    """When the day `now` is in began."""
    return (now - timedelta(hours=DAY_STARTS)).replace(hour=DAY_STARTS, minute=0, second=0, microsecond=0)


def _take(pattern, t: str):
    """(the match of a whole phrase somewhere in t, t without it)"""
    m = re.search(rf"(?:^|(?<= ))(?:from )?(?:{pattern if isinstance(pattern, str) else pattern.pattern})(?= |$)", t)
    return m, " ".join(f"{t[:m.start()]} {t[m.end():]}".split()) if m else t


def _timed(ask: Ask, t: str, now: datetime) -> str:
    """Put the time that is in t into ask. Returns the rest of t."""
    day = day_of(now)
    for pattern, note in ((_GONE, "gone"), (_BACK, "back")):
        m, rest = _take(pattern, t)
        if m:
            setattr(ask, note, 1 if note == "back" else True)
            return rest
    m, rest = _take(_AGO, t)
    if m and (m["n"] or m["half"]):
        n = {"a": 1, "an": 1, "half an": 0.5, "a couple": 2, "a couple of": 2, "a few": 3, "several": 4, "some": 2}.get(m["n"]) or _numbered(m["n"])
        long = timedelta(**{"hours" if m["unit"].startswith("hour") else "minutes": n + (0.5 if m["half"] else 0)})
        slack = max(timedelta(minutes=5), long * 0.4)
        ask.near, ask.since, ask.until, ask.when = now - long, now - long - slack, now - long + slack, m[0]
        return rest
    m, rest = _take(_BETWEEN, t)
    if m:
        b = _hour(m["h2"], m["m2"], m["ap2"], now, day)
        a = b and _hour(m["h"], m["m"], m["ap"], b, day)
        if a and b:
            ask.since, ask.until, ask.when = a, b, m[0]
            return rest
    for pattern in (_SIDE, _AT):
        m, rest = _take(pattern, t)
        at = m and _hour(m["h"], m["m"], m["ap"], now, day)
        if at:
            ask.when = m[0]
            if pattern is _AT:
                ask.near, ask.since, ask.until = at, at - timedelta(minutes=35), at + timedelta(minutes=35)
            elif m["side"] in ("before", "by"):
                ask.until = at
            else:
                ask.since = at
            return rest
    for pattern, a, b in _PARTS:
        m, rest = _take(pattern, t)
        if m:
            start = day.replace(hour=0)
            ask.since, ask.until, ask.when = a and start + timedelta(hours=a), b and start + timedelta(hours=b), m[0]
            ask.first |= "first thing" in m[0]
            return rest
    m, rest = _take(_EARLIER, t)
    if m:
        ask.earlier = True
        return rest
    return _take(_NOW, t)[1]


def parse(said: str, now: datetime) -> Ask | None:
    """What is wanted of the things copied today, None if it's about something else."""
    from .actions.runner import plain

    t = normalize(re.sub(r"(?<=\d)[:.](?=\d\d\b)", " ", plain(said).replace("’", "'")))
    t = re.sub(r"(?: (?:please|sir|jarvis))+$", "", t)
    if not t or len(t.split()) > 25:
        return None
    for do, p in (("forget", _FORGET), ("off", _OFF), ("on", _ON)):
        if p.fullmatch(t):
            return Ask(do)
    if (m := _LIST.fullmatch(t)):
        ask = Ask("list", all=True)
        return ask if not _timed(ask, m["tail"].strip(), now) else None
    m = _ASK.fullmatch(t)
    short = not m and _FROM.fullmatch(t)  # without "copied", only with a time and the word for a thing
    m = m or short
    if not m:
        return None
    ask = Ask(next(do for do in ("paste", "copy", "open", "list") if m.groupdict().get(do)))
    what, tail = m["what"], m["tail"].strip()
    if not re.match(r"(?:the|that|this|those|these|my|what|whatever|everything|all|both|a|an|any)\b", what):
        return None  # "put milk on the list I copied"
    rest = _timed(ask, tail, now)
    if short and not (ask.when or ask.earlier or ask.gone):
        return None
    if not (ask.when or ask.earlier or ask.gone or ask.back):
        what = _timed(ask, what, now)  # "the link from this morning that I copied"
    if rest and (not re.match(r"(?:about|from|with|on|in|saying|called|of)\b", rest) or len(rest.split()) > 8
                 or re.search(r"\b(?:and|then|to|into|on (?:my|the|his|her)|in (?:my|the|an?|his|her)|for)\b", rest)):
        return None  # "... and send it to Omar", "... on my Mac"
    if _SECRET.search(what):
        return Ask("no")
    ask.all = bool(re.match(r"(?:everything|both|all)\b", what))
    ask.first |= bool(re.search(r"\b(?:very )?first\b", what))
    if re.search(r"\b(?:second (?:to )?last|last but one|previous)\b", what):
        ask.back = 1
    what = re.sub(r"\b(?:second (?:to )?last|last but one|previous|very)\b", " ", what)
    head, _, about = re.sub(r"^(?:all(?: of)? |both(?: of)? )", "", " ".join(what.split())).partition(" about ")
    named = False
    for word, kinds in _KINDS:
        k = re.fullmatch(rf"(?P<before>.*?)\b(?:{word})(?: (?P<after>(?:from|with|on|in|of|saying|called) .+))?", head)
        if k:
            named, ask.kinds, head = True, kinds, f"{k['before']} {k['after'] or ''}"
            break
    if short and not (named and ask.kinds):
        return None
    ask.words = tuple(w for w in f"{head} {about} {rest}".replace("'s", "").split() if w not in _SMALL)
    if ask.do in ("paste", "copy") and not (ask.kinds or ask.words or ask.when or ask.back or ask.first or ask.all or ask.earlier or ask.gone):
        return None  # "paste what I copied" is simply what is on the clipboard
    return ask


# ---------- remembering ----------
class Copied:
    def __init__(self, desk, *, desktop=None, window=None, user: str = "sir", keep: int = KEEP, now=datetime.now, idle=None):
        """desk: actions/clipboard.py's Desk or the Mac's. desktop: actions/windows.py's Desktop, for what a browser shows.
        window: says whether Jarvis's own window is in front (dictation.py). idle: seconds since a key or the mouse was used."""
        self.desk, self.desktop, self.window, self.user, self.keep, self.now, self.idle = desk, desktop, window, user, keep, now, idle or (lambda: 0.0)
        self.open_url = None                 # opens a link; set by Brain
        self.did = lambda what, how=None: None  # writes down what he did (deeds.py)
        self.cleared = lambda: None          # what was shown of these has to go too
        self.items: list[Item] = []          # oldest first
        self.off = False
        self.visiting = lambda: False
        self.card: dict | None = None
        self._day = day_of(now())
        self._seen: int | None = None        # the clipboard's count when last looked at
        self._remembered = None
        if desk is not None:
            desk.changing_copy = self.changing_copy
        self._due: int | None = None         # a new count, read once it has stayed the same for a look
        self._tries = 0
        self._listed: tuple = (datetime.min, [])
        self._offered: tuple = (datetime.min, None, "paste")
        self._pasted: tuple = (datetime.min, [], 0, 0, "paste")  # when, what else it could have been, which it was, the window, how
        self._lock = threading.RLock()
        self._closed = threading.Event()

    private = staticmethod(lambda: False)

    def run(self):
        """Notice what is copied, for as long as he runs."""
        said = False
        while not self._closed.wait(LOOK_SECONDS):
            try:
                self.look()
            except Exception as e:
                if not said:
                    said = True
                    print(f"(couldn't see what is copied: {e.__class__.__name__}: {e})")

    def close(self):
        self._closed.set()
        self._forget()

    def ignore_current(self):
        """Skip the last thing a visitor copied, even between two looks."""
        self._seen = self._due = None

    def look(self):
        self._new_day()
        if not self.desk.busy.acquire(blocking=False):
            return  # he is using the clipboard himself (Desk.selected)
        try:
            count = self.desk.count()
            if self._seen is None or self.off or self.private() or self.visiting():
                self._seen = count  # there since who knows when
            if count == self._seen:
                return
            if count != self._due:  # programs write several kinds, one after another
                self._due, self._tries = count, 0
                return
            try:
                kind, data = self.desk.peek()
            except (ActionError, OSError):
                self._tries += 1
                if self._tries < 10:
                    return  # another program has it: look again
                kind, data = "", None
            self._seen = count
        finally:
            self.desk.busy.release()
        if kind:
            item = self._add(kind, data)
            if kind == "text" and item is not None:
                self._remembered = count, weakref.ref(item)

    def _add(self, kind: str, data):
        text = data.strip() if kind == "text" else ""
        if kind == "text" and (not text or len(data) > MAX_TEXT or secret(data)):
            return
        window, title, program = self.desk.front()
        if off_limits(program):
            return
        app = re.sub(r"\.exe$", "", program, flags=re.I)
        where = title
        if app and f"{app.lower()}.exe" in BROWSERS | {"safari.exe"}:
            where = self._page(window, title)
            if where is None:
                return
        item = Item(self.now(), kind_of(data), data, where=where, app=app) if kind == "text" else \
            Item(self.now(), FILES, "\n".join(data), list(data), where, app) if kind == "files" else \
            Item(self.now(), PICTURE, "", zlib.compress(data, 1), where, app)
        with self._lock:
            if self.off or self.visiting():
                return
            if self.items and self.items[-1].same == item.same:
                return self.items[-1]
            self.items.append(item)
            del self.items[:-self.keep]
            pictures = [i for i in self.items if i.kind == PICTURE]
            while len(pictures) > MAX_PICTURES or sum(len(i.data) for i in pictures) > MAX_PICTURE_BYTES:
                old = pictures.pop(0)
                self.items = [i for i in self.items if i is not old]

            return item

    @contextmanager
    def changing_copy(self):
        """Refer to a previously accepted item, never take a second copy or peek at excluded data."""
        self._new_day()
        with self.desk.busy:
            previous = self._remembered
            count = self.desk.count()
            yield
            now = self.desk.count()
        if count == now or self.off or self.private():
            return
        how = None
        if previous and count == previous[0] and any(i is previous[1]() for i in self.items):
            how = {"do": "clipboard", "item": previous[1], "count": now}
        self.did("changed the clipboard", how)

    def put_back(self, how):
        self._new_day()
        with self.desk.busy, self._lock:
            item = how["item"]()
            if self.off or self.private() or not any(i is item for i in self.items):
                raise ActionError("I no longer have that clipboard text.")
            if self.desk.count() != how["count"]:
                raise ActionError("The clipboard has changed since. I've left it alone.")
            self._on_clipboard(item)
            self._remembered = self._seen, how["item"]

    def _page(self, window: int, title: str) -> str | None:
        """The title and address of the page in front. None if what is copied there isn't to be kept."""
        w = next((w for w in self.desktop.windows() if w.id == window), None) if self.desktop else None
        if w is None:
            return page_title(title)
        page = self.desktop.page(w)
        if page is None:  # a private window, or the address is being typed or copied
            return None if self.desktop.is_private(w) else page_title(title)
        url = web_address(page.address)
        host = _host(url) if url else ""
        return None if url and (_NOT_KEPT.search(url) or _NOT_KEPT_HOST.search(host)) else f"{page.title} {host}"

    def _new_day(self):
        if day_of(self.now()) != self._day:
            self._day = day_of(self.now())
            self._forget()

    def _forget(self):
        with self._lock:
            self.items, self.card = [], None
            self._listed, self._offered = (datetime.min, []), (datetime.min, None, "paste")
            self._pasted = (datetime.min, [], 0, 0, "paste")
        self.cleared()

    def drop(self, concerns):
        """The user wants something forgotten."""
        with self._lock:
            self.items = [i for i in self.items if not concerns(f"{i.text} {i.where}")]
            self._listed, self._offered = (datetime.min, []), (datetime.min, None, "paste")
            self._pasted = (datetime.min, [], 0, 0, "paste")
        self.cleared()

    # ---------- finding ----------
    def _match(self, i: Item, words: tuple) -> float:
        """How well it fits the words, from 0 to 1. What it says counts for more than where it came from."""
        def parts(s: str):
            s = unquote(s).lower().replace("’", "'")
            return re.findall(r"[^\W_]+", s), re.sub(r"[\W_]+", "", s)
        inside, around = parts(i.text), parts(f"{i.where} {i.app}")

        def has(word, it):
            stem = word[:max(4, len(word) - 2)] if len(word) > 5 else word.removesuffix("s") if len(word) > 3 else word
            return any(w.startswith(stem) for w in it[0]) or len(word) >= 5 and word in it[1]
        return sum(1 if has(w, inside) else 0.9 if has(w, around) else 0 for w in words) / len(words)

    def find(self, ask: Ask) -> list[Item]:
        """What it could be, the likeliest first."""
        with self._lock:
            items = list(self.items)
        if ask.earlier and len(items) > 1:
            items = items[:-1]
        fits = [i for i in items if (not ask.kinds or i.kind in ask.kinds and (i.kind != FILES or _of_kind(i, ask.kinds[0]))) and (not ask.since or i.at >= ask.since) and (not ask.until or i.at <= ask.until)]
        fits.reverse()
        fits = list({i.same: i for i in fits}.values()) if ask.first else [i for n, i in enumerate(fits) if i.same not in {o.same for o in fits[:n]}]  # copied twice
        if ask.words:
            scored = [(self._match(i, ask.words), i) for i in fits]
            best = max((s for s, _ in scored), default=0)
            fits = [i for s, i in scored if s >= 0.45 and s > best - 0.2]
        fits.sort(key=lambda i: i.at, reverse=not ask.first)
        if ask.near:
            fits.sort(key=lambda i: abs(i.at - ask.near))
        elif ask.kinds[:1] in ((EMAIL,), (TEXT,)):  # "the address" is an email address before it is a text, whichever is the newer
            fits.sort(key=lambda i: ask.kinds.index(i.kind))
        return fits

    # ---------- asked for ----------
    def handle(self, text: str, asking: bool = False) -> str | None:
        """What to say if this is about what was copied, else None. asking: a yes would be about something else."""
        self._new_day()
        self.card = None
        now, t = self.now(), normalize(text)
        at, offered, do = self._offered
        self._offered = (datetime.min, None, "paste")
        if offered and not asking and now - at < OFFER and _YES.fullmatch(t):
            return self._do(do, [offered], 0)
        at, others, n, window, do = self._pasted
        if now - at < THESE and not asking and _BEFORE.fullmatch(t):
            return self._instead(others, n, window, do, at)
        at, listed = self._listed
        if listed and now - at < THESE and (m := _PICK.fullmatch(t)):
            n = len(listed) if m["nth"] == "last" else _numbered(m["nth"] or m["n"])
            if not 0 < n <= len(listed):
                return f"There are only {len(listed)} on the list, {self.user}."
            self._listed = (now, listed)
            verb = (m["verb"] or "paste").split()[0]
            return self._do(verb if verb in ("copy", "open") else "paste", listed[n - 1:n], 0)
        ask = parse(text, now)
        return self._answer(ask) if ask else None

    def _answer(self, ask: Ask) -> str:
        if ask.do == "forget":
            had = bool(self.items)
            self._forget()
            return f"Forgotten, {self.user}, all of it." if had else f"There was nothing to forget, {self.user}."
        if ask.do == "off":
            self.off = True
            self._forget()
            return f"Very good, {self.user}. I've forgotten what you copied, and I won't look again until you say start remembering what I copy, or I start again."
        if ask.do == "on":
            was, self.off = self.off, False
            return f"I'll remember what you copy again, {self.user}, until the end of each day." if was else f"I already do, {self.user}, until the end of each day."
        if ask.do == "no":
            return f"I never keep passwords or codes you copy, {self.user}."
        if self.off:
            return f"I'm not remembering what you copy, {self.user}. Say start remembering what I copy, and I will."
        if (why := self.desk.closed_to_me()) and not self.items:
            return why.format(user=self.user)
        if ask.gone:
            return f"I forget what you copied at the end of each day, {self.user}, so that's gone."
        if not self.items:
            return f"I haven't seen you copy anything yet today, {self.user}. Passwords and codes I leave out."
        fits = self.find(ask)
        if not fits:
            return self._none(ask)
        if ask.do == "list":
            return self._show(fits if ask.all else fits[:SHOWN], ask)
        if ask.all:
            return self._all(ask, fits)
        if ask.back >= len(fits):
            return f"There's nothing before that, {self.user}."
        return self._do(ask.do, fits, ask.back)

    def _none(self, ask: Ask) -> str:
        """Nothing fits, so what comes closest: the same without the time, or all there is."""
        what = next((k for k in ask.kinds), "") if ask.kinds != (TEXT, NUMBER, EMAIL, PHONE) else "text"
        what = {"": "nothing", FILES: "no files"}.get(what, f"no {what}")
        if ask.when:
            near = self.find(Ask(ask.do, ask.kinds, ask.words))
            if near:
                self._offered = (self.now(), near[0], ask.do if ask.do in ("copy", "open") else "paste")
                self.card = self._listing(near[:1], "What you copied")
                return f"I have {what} like that from {ask.when}, {self.user}. There's {_called(near[0])}, from {at_time(near[0].at)}. Shall I use that?"
        self._show(self.find(Ask("list")), ask)
        return f"I can't find that among what you copied today, {self.user}. What I have is on my screen: say paste the second one, for instance. Passwords and codes I leave out."

    def _listing(self, items: list[Item], title: str) -> dict:
        def line(i: Item) -> str:
            said = {PICTURE: "A picture", FILES: ", ".join(map(os.path.basename, i.data or []))}.get(i.kind) or " ".join(i.text[:400].split())
            said = said[:140] + "…" if len(said) > 140 else said
            said = re.sub(r"([\\`*_\[\]<>#|])", r"\\\1", said) if i.kind != LINK else said
            return f"**{at_time(i.at)}** {unkept(said + (f' ({i.app})' if i.app else ''))}"
        return {"title": title, "text": "\n\n".join(f"{n}. {line(i)}" for n, i in enumerate(items, 1)), "key": "copied", "private": True}

    def _show(self, fits: list[Item], ask: Ask) -> str:
        fits = fits[:SHOWN]
        self._listed = (self.now(), fits)
        self.card = self._listing(fits, "What you copied today")
        if len(fits) == 1:
            return f"There's one, {self.user}: {_called(fits[0])}, from {at_time(fits[0].at)}. Say paste the first one to have it."
        return f"The last {len(fits)} are on my screen, {self.user}, the newest first. Say paste the second one, or copy it."

    # ---------- doing ----------
    def _all(self, ask: Ask, fits: list[Item]) -> str:
        fits = [i for i in fits if i.kind not in (PICTURE, FILES)][::1 if ask.first else -1]
        if not fits:
            return f"I can only do that with text and links, {self.user}. Ask me for one of them at a time."
        if ask.do == "open":
            links = [i for i in fits if i.kind == LINK]
            if not links or len(links) > 6:
                return f"That's {len(links) or 'no'} links, {self.user}. Tell me which one."
            for i in links:
                self.open_url(i.text.strip())
            return f"They're open, {self.user}: {len(links)} of them." if len(links) > 1 else f"There you go, {self.user}."
        both = Item(self.now(), TEXT, "\n".join(i.text.strip() for i in fits))
        said = self._put(ask.do, both)
        return said or f"There you go, {self.user}: {len(fits)} of them, one to a line."

    def _do(self, do: str, fits: list[Item], n: int) -> str:
        i = fits[n]
        named = f"{_called(i)}, from {at_time(i.at)}"
        if do == "open":
            if i.kind != LINK or not self.open_url:
                return f"That isn't a link I can open, {self.user}. I can paste it for you."
            self.open_url(i.text.strip())
            return f"Opening {named}, {self.user}."
        window = self.desk.front()[0]
        said = self._put(do, i)
        if said is None:
            self._pasted = (self.now(), fits, n, window if do == "paste" else 0, do)
        return said or (f"It's on your clipboard, {self.user}: {named}." if do == "copy" else f"There you go, {self.user}: {named}.")

    def _put(self, do: str, i: Item) -> str | None:
        """Paste it where the cursor is, or put it on the clipboard. What to say if that didn't go to plan."""
        try:
            if do == "copy":
                self._on_clipboard(i)
                return None
            window, _, program = self.desk.front()
            mine = not window or bool(self.window and self.window.front()[2])
            if mine or off_limits(program):
                self._on_clipboard(i)
                why = "my own window is in front" if mine else "I don't paste into terminals or password managers"
                return f"It's on your clipboard, {self.user}, as {why}: {_called(i)}. Paste it where you want it."
            if i.kind == PICTURE:
                self.desk.paste_picture(zlib.decompress(i.data))
            elif i.kind == FILES:
                there = [f for f in i.data if os.path.exists(f)]
                if not there:
                    return f"{'That file has' if len(i.data) == 1 else 'Those files have'} been moved or deleted since, {self.user}."
                self.desk.paste_files(there)
            else:
                self.desk.paste(i.text)
        except (ActionError, OSError) as e:
            print(f"(couldn't paste something copied earlier: {e.__class__.__name__})")
            return str(e) if isinstance(e, ActionError) else f"The clipboard wouldn't let me, {self.user}. Try again in a moment."
        self.did("pasted something you had copied earlier", {"do": "copied", "window": window})
        return None

    def _on_clipboard(self, i: Item):
        with self.changing_copy():
            if i.kind == PICTURE:
                self.desk.put_picture(zlib.decompress(i.data))
            elif i.kind == FILES:
                self.desk.put_files(i.data)
            else:
                self.desk.put_on_clipboard(i.text)
            self._seen = self.desk.count()  # it isn't something new

    def _instead(self, others: list[Item], n: int, window: int, do: str, at: datetime) -> str:
        """The one before, in the place of the one just pasted: taken out only if nothing was touched since."""
        if n + 1 >= len(others):
            self._show(self.find(Ask("list")), Ask("list"))
            return f"That's the only one that fits, {self.user}. The rest of what you copied is on my screen."
        left = ""
        if do == "paste":
            if window == self.desk.front()[0] and self.idle() >= (self.now() - at).total_seconds():
                self.desk.undo()
                time.sleep(0.1)
            else:
                left = " The other one is still there, as you've used the mouse or keyboard since."
        return self._do(do, others, n + 1) + left

    def undo(self, window: int):
        """ "Undo that" (deeds.py)."""
        if self.desk.front()[0] != window:
            raise ActionError("Click back into the window I pasted it in first, then say it again.")
        self.desk.undo()


def changing(desk):
    """Used by intentional copies only, never by temporary selection and paste operations."""
    return getattr(desk, "changing_copy", nullcontext)()


def make_copied(cfg, pc, selection, workspaces=None, dictation=None) -> Copied | None:
    """From the config's `copied:` section; on when it's missing. None where there is no clipboard to look at."""
    from .headsup import idle_seconds

    c = cfg.raw.get("copied") or {}
    if not c.get("enabled", True):
        return None
    desk = getattr(selection, "desk", None) or make_desk(pc)  # the same one, so that each knows when the other uses the clipboard
    if desk is None:
        return None
    return Copied(desk, desktop=getattr(workspaces, "desktop", None), window=getattr(dictation, "window", None), user=cfg.raw.get("user_name", "sir"),
                  keep=max(1, int(c.get("keep", KEEP) or KEEP)), idle=idle_seconds)
