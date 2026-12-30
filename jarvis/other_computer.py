"""One computer asking the other: "open Spotify on my Mac", "send this file to my PC", "is my Mac on?".

It goes through the private Syncthing folder the two already share his memory in (shared.py), straight from one to the
other, and needs no more setting up. Each computer writes only its own files there and reads the other's:

- <id>.work.json: what it is asking, and its answers to what it was asked. A line stays until it has been dealt with.
- <id>.<token>.blob: a file on its way. It is taken out again as soon as it has arrived.

Whoever can write there can have Jarvis do things on this computer, so all of this is checked for every single request:
- The user has said yes to this on this computer too (link["work"]).
- Syncthing, asked at that moment, shares the folder with that one computer and nobody else.
- The line is sealed with a key only these two have. It is made of a half from each, swapped when they are first linked
  and then taken out of the folder, so a computer that gets into the folder later can neither make a line nor change one.
- It is for this computer, was asked in the last FRESH seconds and hasn't been dealt with before. So nothing is done late:
  a computer that was off does none of what it missed.

What is asked runs there as if it had been typed there, with the same questions first ("Shall I send it?"). Those come
back here, and a yes only counts for the question it was given to, while that is still the last thing said there.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
import secrets
import shutil
import threading
import time
import unicodedata
from functools import partial
from pathlib import Path

from .request_words import after_preface
from . import failures
from . import file_io
from .actions import power
from .actions.pc import ActionError
from .actions.runner import confirm_reply, revises, tidy
from .files import OPENABLE, usual_folders
from .hud.stage import MAX_CARD
from .keep_awake import asked as awake_asked
from .personality import normalize
from .shared import ALIVE, about_memory
from .syncthing import NoSyncthing

LOOK = 0.5            # seconds between looks at the other's file
FRESH = 25.0          # a request older than this when it is first seen isn't done
NO_ANSWER = 35.0      # with no sign from the other by then, it won't be done any more
HERE_FOR = 15.0       # how long the user waits for the answer before it becomes news for later
SAY_SO = 2.0          # and before "one moment"
MOST_WAIT = 1800.0    # nothing takes longer than this
ARRIVE = 900.0        # a file has this long
MOST_BYTES = 500_000_000   # while a file crosses, nothing else does
MOST_FILES = 20
MOST_TEXT = 200_000
ASKING = 110.0        # how long an answer to a question from there is taken for one: less than it is kept there
UNDO_FOR = 900.0
OFF_FOR = 24 * 3600.0
MISSED_FOR = 900.0    # how long "try now" may mean what couldn't be asked there
KINDS = ("ask", "page", "text", "file", "come", "party", "stop", "move")

_WORK = re.compile(r"([0-9a-f]{12})\.work\.json")
_BLOB = re.compile(r"([0-9a-f]{12})\.[0-9a-f]{16}\.blob")

# ---------- what was said ----------
_OTHER = r"(?:my|the) other (?:computer|laptop|machine|pc|mac(?: ?book)?)"
_MAC = rf"(?:(?:my|the) mac(?: ?book)?(?: (?:air|pro))?|{_OTHER})(?! (?:and cheese|mini|studio|address|version|app|apps|store))\b"
_PC = rf"(?:(?:my|the) (?:windows |gaming )?pc|(?:my|the) windows (?:computer|laptop|machine)|{_OTHER})\b"
_PLAINLY = re.compile(rf"\b(?:{_OTHER}|(?:my|the) windows (?:pc|computer|laptop|machine))\b")  # on a Mac, "my PC" may just mean this one
_OWN_PC, _OWN_MAC = r"(?:my|this|the) (?:pc|computer|laptop)", r"(?:my|this|the) (?:mac(?: ?book)?(?: (?:air|pro))?|computer|laptop)"
_AND_OPEN = r"(?P<open>,? and (?:then )?(?:open|show|play|pull up|display|put up) (?:it|them|that|this)(?: up)?(?: (?:there|here|for me))?)?"
_THIS_PAGE = re.compile(r"(?:(?:this|that|the|my|current)(?: current| open)? )+(?:page|tab|web ?page|web ?site|site|link|url|address|article)(?: (?:i'm on|i have open|that's open|that is open))?")
_THIS_FILE = re.compile(r"(?:(?:this|that|these|those|the|my) (?:open |current |selected |highlighted )?)(?:files?|documents?|docs?|pdfs?|photos?|pictures?|images?|presentations?|slides|spreadsheets?|essays?)"
                        r"(?: (?:i'm on|i(?:'ve| have) (?:open|selected)|that's open))?")
_THIS = re.compile(r"this|that|it|them|these|those|this one|what(?:'s| is) (?:on my screen|open|in front of me)|what i(?:'m| am) (?:looking at|reading|on)")
_COPIED = re.compile(r"(?:my |the |this )?clipboard|what i(?:'ve| have)?(?: just)? copied|(?:the |this |that )?text i(?:'ve| have)?(?: just)? copied")
_FOLDER = re.compile(r"(?:this|that|these|the|my)\b.*\bfolders?")
_NOT_TO_SEND = re.compile(r"(?:an? |the |another )?(?:new )?(?:message|e-?mail|text|whatsapp|reminder|note|memory|song|music|volume)\b|(?:your|my) (?:memory|brain)\b")
# These have words of the user's own in them, or are about a time to come, so "on my Mac" may be one of those words.
_OWN_WORDS = re.compile(r"(?:remind|remember|note|tell|text|message|e-?mail|whatsapp|write|draft|reply|say|type|dictate|forget|every|each|when|whenever|if|after|before|at|schedule|add|look into|research|"
                        r"search (?:the web |online |google )?for|i|i'm|i've|i'd|i'll|my|we|he|she|they|it|it's|no|yes|so|because|thanks?|thank you|compare|translate|explain|define|describe|quiz|teach)\b")
# And these ask how something is done, rather than for it.
_HOW_TO = re.compile(r"(?:how (?:do|can|would|could|should|does|to|come)|why|should|would|could i|can i|can you run|can it|is it (?:possible|safe|worth|ok|okay|normal|better)|is there (?:a|any) (?:way|app|shortcut|program)|are there|"
                     r"what(?:'s| is| are) (?:the |a |some )?(?:best|good|difference|point|shortcut|way|equivalent|fastest|easiest)|what (?:does|do|happens|should|would|can)|which .* (?:is|are|should|would)|does|do i need|will)\b")
_DO_TELL = r"(?:tell|ask|get|have|make|let)"
_ON_OFF = re.compile(r"(?:on|awake|asleep|off|running|online|offline|connected|reachable|there|up|working)")
_TOGETHER = re.compile(r"(?:let|have|get|make) (?:my |both |both my |my two |the )*computers (?:to )?(?:work (?:together|with each other)|(?:use|control|ask|help|reach) each other|do things for each other)|"
                       r"(?:let|allow) (?:my |the )?(?:other computer|mac(?: ?book)?|(?:windows )?pc) (?:to )?(?:use|control|ask|reach) (?:this (?:computer|pc|mac)|you|my computer|my pc|my mac)")
_APART = re.compile(r"(?:(?:stop|don't|do not|quit) (?:let(?:ting)?|hav(?:e|ing)) )(?:my |both |both my |my two |the )*computers (?:work(?:ing)? (?:together|with each other)|(?:use|control|ask|reach) each other|do(?:ing)? things for each other)(?: any ?more)?|"
                    r"(?:(?:stop|don't|do not|quit) (?:let(?:ting)?|allow(?:ing)?) )(?:my |the )?(?:other computer|mac(?: ?book)?|(?:windows )?pc) (?:to )?(?:use|control|ask|reach) (?:this (?:computer|pc|mac)|you|my computer|my pc|my mac)(?: any ?more)?")
_UNDO = re.compile(r"(?:please )?(?:undo (?:that|it|this)|take (?:that|it) back|put (?:that|it) back)(?: please)?")
# "Try now", once he has been started there. Only right after he said he couldn't.
_THERE = r"(?: (?:on it|there|over there|on (?:my|the) (?:mac(?: ?book)?(?: (?:air|pro))?|(?:windows )?pc|other computer|laptop)))?"
_IS_ON = rf"(?:(?:it's|it is|you're|you are|he's|he is|jarvis is|that's|(?:my|the) (?:mac(?: ?book)?|pc|other computer) is) (?:on|open|opened|running|up|started|awake|ready|there|connected)(?: and running)?{_THERE}|" \
         rf"i(?:'ve| have)?(?: just)? (?:started|opened|launched|turned|switched|woke|woken)(?: (?:you|it|him|jarvis))?(?: (?:on|up))?{_THERE})(?: (?:now|already|again))*"
_RETRY = r"(?:(?:can you |could you |please )*(?:try|retry|do|ask)(?: (?:it|that|him|this))?(?: (?:again|now|once more|one more time|please))*|(?:what about |how about |and )?(?:now|again)|one more time|once more)"
_AGAIN = re.compile(rf"(?:{_IS_ON}(?: (?:and |so |then |now )*{_RETRY})?|{_RETRY})")
_OPEN_QUESTION = re.compile(r"\b(?:which|what|who|whose|when|where|how (?:many|much|long|often)|say (?:the|which)|or)\b[^?]*\?|\bsay (?:the|which|one)\b", re.I)
_NEW_REQUEST = re.compile(r"(?:open|close|play|pause|stop|start|turn|set|show|find|search|look|send|tell|text|message|email|remind|note|add|read|check|make|write|go|put|move|undo|lock|restart|shut|"
                          r"what|what's|how|how's|why|when|where|who|who's|is|are|do|does|did|can|could|will|would|should|good (?:morning|night)|jarvis)\b")


# One request for both computers: "open Spotify on my Mac and Word on my PC".
_NAMED_APPS = re.compile(r"(?:open|launch|start|run|close|quit|play|show|pause|mute|unmute|pull up|bring up|put on)\b", re.I)  # said once, for both
_DOES = re.compile(rf"(?:{_NEW_REQUEST.pattern}|(?:launch|quit|run|mute|unmute|take|empty|minimi[sz]e|maximi[sz]e|update|sleep|wake|copy|get|fetch|share|skip|resume|increase|decrease|raise|lower|bring|pull|switch|connect|disconnect|type|save|delete|create|begin)\b)", re.I)
_WITH_IT = re.compile(r"(?:(?:then|also) )?(?:open|show|play|pull up|display|put up) (?:it|them|that|this)(?: up)?", re.I)
_BETWEEN = re.compile(r",? (?:and|while|but)(?: then| also)? |, (?:then )?| then ", re.I)
_A_TIME = re.compile(r"\b(?:at (?:\d|noon|midnight|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|half|quarter)|in (?:\d+|an?|half an?|one|two|three|five|ten|fifteen|twenty|thirty) (?:second|minute|hour|day|week)s?|tomorrow|tonight|every|when|whenever|until|unless|if|after|before|later)\b", re.I)
_BOTH = r"(?:(?:on )?both(?: of)?(?: my| the)? (?:computers|machines|laptops)|both(?: of)? (?:them|my computers))"


class Want:
    """What is asked of the other computer. kind: ask (do `text` there), this, file, text, folder, fetch, state."""
    def __init__(self, kind: str, text: str = "", open: bool = False):
        self.kind, self.text, self.open = kind, text, open

    def __repr__(self):
        return f"{self.kind}{'+open' if self.open else ''}: {self.text}"


_OPENERS = re.compile(r"(?:(?:alright|all right|right|okay|ok|so|well|yeah|yes|yep|sure|and|oh|um+|uh+|then|great|perfect|thanks|thank you|hey)\b[,.!]*\s+)+(?=\S)", re.I)


def _request(text: str) -> str:
    """What is asked for, without "Alright, well," in front: what starts it says whether it has words of the user's own in it."""
    t = tidy(text.replace("’", "'"))
    m = _OPENERS.match(t)
    return tidy(t[m.end():]) if m else t


_OPEN_WORK = r"(?:what i(?:'m| am) (?:doing|working on)|what i (?:have|had) open|everything i have open|my (?:open (?:work|tabs and files)|work|session))"
_RESUME = re.compile(r"(?:resume|continue|finish|retry) (?:the|my|that) move")


def move_request(t, mac):
    """Only moving open work. Single files and conversation handoff keep their own words."""
    t = after_preface(t)
    them = _PC if mac else _MAC
    if re.fullmatch(rf"(?:move|transfer|take) {_OPEN_WORK} (?:over )?to {them}|(?:carry on|pick up where i left off)(?: with {_OPEN_WORK})? on {them}", t):
        return "move"
    if re.fullmatch(rf"(?:bring(?: back)?|restore|reopen|pick up) {_OPEN_WORK}(?: back)? (?:from|on) {them}(?: here)?", t):
        return "bring"
    if _RESUME.fullmatch(t):
        return "resume"


def parse(text: str, mac: bool = False, linked: bool = True) -> Want | None:
    """What `text` wants of the other computer, or None if it isn't about that. mac: whether this one is the Mac."""
    raw = _request(text)
    t = raw.lower()
    them, own = (_PC, _OWN_MAC) if mac else (_MAC, _OWN_PC)
    here = rf"(?: (?:over )?(?:to |on(?:to)? )?(?:here|me|this (?:mac|machine|one)|{own}))?"
    opened = rf"{_AND_OPEN}{here}"
    if move_request(t, mac) in ("move", "bring"):
        return Want("move")  # never turn this into a file search or a command to be planned there
    if not mac and linked and (a := awake_asked(raw)) and a[2]:  # "turn on keep awake with Vorssaint": that is only on the Mac
        return Want("ask", re.sub(rf"\b{them}", "the computer", raw, flags=re.I))
    if not re.search(rf"\b{them}", t) or (mac and not linked and not _PLAINLY.search(t)) or len(t.split()) > 60:
        return None

    def full(pattern: str, words: str = raw):
        return re.fullmatch(pattern, words, re.I)

    m = full(rf"(?:is|are) {them}(?: (?:turned|switched|still|even|currently))* (?P<how>[a-z]+)(?: (?:right now|at the moment|or (?:off|not|asleep)))*") or \
        full(rf"(?P<how>reach|see|hear from) {them}")
    if m and (_ON_OFF.fullmatch(m["how"].lower()) or m["how"].lower() in ("reach", "see", "hear from")):
        return Want("state")

    # Working it from here: with a job, that is what is asked, and else whether he can.
    m = full(rf"(?:(?:take|get)(?: over)?(?: (?:full|complete|total))? control of|take over|control|use|go (?:on|to|onto|into)|get on|hop on) {them}(?:'s)?(?: (?:screen|mouse|keyboard|desktop))?(?:,? (?:and|to|then) (?:then )?(?P<what>.+))?")
    if m and m["what"]:
        return Want("ask", m["what"])
    if m and re.match(r"take|get(?! on)|control", t) or full(rf"(?:can you|are you able to|are you allowed to) (?:fully )?(?:control|use|take control of) {them}(?:'s)?(?: (?:screen|mouse|keyboard))?"):
        return Want("ask", "take control of the computer")
    m = full(rf"(?P<verb>keep|stop keeping|don't keep|don't let|do not let|stop|let|is) {them}(?:'s (?:screen|display))? (?P<rest>(?:being )?(?:kept )?(?:awake|on|from (?:going to sleep|sleeping)|go to sleep|sleep|going to sleep|sleeping)(?: .+)?)")
    if m and awake_asked(f"{m['verb']} the computer {m['rest']}"):
        return Want("ask", f"{m['verb']} the computer {m['rest']}")

    m = full(rf"(?:look|search|go|check|dig) (?:through|in|on|around|around in)(?: (?:everything|my stuff|my things|my files|the files))?(?: on| in)? {them} (?:for|and find|to find) (?P<what>.+)")
    if m:
        return Want("ask", f"find {m['what']}")

    # From there to here.
    m = full(rf"(?P<verb>send|copy|get|fetch|bring|grab|pull|move|transfer|open|show)(?: me)? (?P<what>.+?) (?:that's |that is |which is )?(?:from|off) {them}{here}{opened}") or \
        full(rf"(?P<verb>open|show|bring up|pull up)(?: me)? (?P<what>.+?) (?:that's |that is |which is |i have )?(?:open )?on {them} (?:over )?(?:here|on this (?:computer|pc|mac|machine|one)){_AND_OPEN}")
    if m and not _NOT_TO_SEND.match(m["what"].lower()):
        return Want("fetch", m["what"], bool(m["open"]) or m["verb"].lower() in ("open", "show", "bring up", "pull up"))

    # From here to there.
    plain = re.sub(rf" (?:that's )?(?:from|on|off) {own}\b(?=.* (?:to|onto|on|with) {them})", "", raw, flags=re.I)
    m = full(rf"(?:send|copy|move|transfer|air ?drop|beam|share|push|pass|give|throw|get) (?P<what>.+?)(?: over| across)? (?:to|onto|over to|across to|with) {them}{_AND_OPEN}", plain) or \
        full(rf"(?:put|get|throw|drop|stick) (?P<what>.+?) (?:on|onto|over on) {them}{_AND_OPEN}", plain) or \
        full(rf"(?:send|give) {them} (?P<what>.+?){_AND_OPEN}")
    put = bool(m) and bool(re.match(r"(?:put|get|throw|drop|stick)\b", t))
    if m and not _NOT_TO_SEND.match(m["what"].lower()):
        want = _thing(m["what"], bool(m["open"]))
        if want.kind != "file" or not put or re.search(r"\b(?:files?|documents?|docs?|pdfs?|photos?|pictures?|images?|slides|presentations?|spreadsheets?|essays?|ia|ee|notes?|booklet|papers?)\b", want.text.lower()):
            return want  # "put jazz on my Mac" is a request like any other
    m = full(rf"(?:open|show|pull up|bring up|put up|continue|carry on with|look at)(?: me)? (?P<what>.+?)(?: up)? (?:on|over on) {them}")
    if m:
        want = _thing(m["what"], True)
        if want.kind != "file":
            return want  # "open this on my Mac". One of its own files, or an app, is a request like any other

    # Anything else to be done there.
    m = full(rf"(?:on|over on) {them},? (?P<what>.+)") or full(rf"{_DO_TELL} (?:jarvis on |yourself on )?{them} (?:to )?(?P<what>.+)")
    if m:
        what = tidy(m["what"])
        return None if _HOW_TO.match(what.lower()) else Want("ask", what)
    m = full(rf"(?P<verb>restart|reboot|shut ?down|shut|turn off|switch off|lock|unlock|sleep|put|send|mute|unmute|update|wake(?: up)?) {them}(?:'s (?:screen|display))?(?P<rest>(?: (?:down|to sleep|off|up))?(?: (?:in|at) .+)?)")
    if m:
        return Want("ask", f"{m['verb']} the computer{m['rest'] or ''}")
    if _HOW_TO.match(t) or _OWN_WORDS.match(t):
        return None
    m = re.search(rf",? \b(?:over )?on {them}(?:'s (?P<part>speakers?|screen|display))?(?= and | then |, |$)", raw, re.I)
    if m:
        rest = re.sub(r"\s+", " ", f"{raw[:m.start()]}{raw[m.end():]}").strip(" ,")
        return Want("ask", rest) if rest and not re.fullmatch(r"(?:what|who|where)(?:'s| is| are)?", rest, re.I) else None
    m = full(rf"(?P<lead>(?:what's|what is|how's|how is|check) )(?:the )?{them}'s (?P<what>.+)")
    return Want("ask", f"{m['lead']}the {m['what']}") if m else None


def halves(text: str, mac: bool = False, linked: bool = True) -> tuple[str, str] | None:
    """What to do on the other computer and what on this one, if `text` plainly asks for something on each, else None.
    What names neither goes with the computer named before it: "open Spotify on my Mac and play some jazz" is all for there."""
    raw = _request(text)
    t = raw.lower()
    them, own = (_PC, _OWN_MAC) if mac else (_MAC, _OWN_PC)
    if (mac and not linked and not _PLAINLY.search(t)) or len(t.split()) > 60 or _HOW_TO.match(t):
        return None
    told = re.fullmatch(rf"{_DO_TELL} (?P<a>{them}|{own}) (?:to )?(?P<x>.+?),? and (?:{_DO_TELL} )?(?P<b>{them}|{own}) to (?P<y>.+)", raw, re.I)
    if told:
        raw = f"{told['x']} on {told['a']} and {told['y']} on {told['b']}"
        t = raw.lower()
    if _OWN_WORDS.match(t) or _A_TIME.search(t):
        return None  # in words of the user's own, or later: not to be taken apart
    there, here = re.compile(rf"\b{them}", re.I), re.compile(rf"\b(?:over )?(?:on|to) {own}\b|\b(?:over )?here$", re.I)

    # The same on both.
    m = re.search(rf"\b(?:{_BOTH}|{them},? and (?:on )?{own}|{own},? and (?:on )?{them})", raw, re.I)
    if m:
        on = "on " if m.group().lower().startswith("on ") else ""
        a, b = (f"{raw[:m.start()]}{on}{x}{raw[m.end():]}" for x in ("my other computer", "this computer"))
        want = parse(a, mac, True)
        if not want or want.kind != "ask" or there.search(b):
            return None
        return a, _without(b, here)

    on_itself = re.compile(rf"(?:lock|unlock|restart|reboot|shut ?down|turn off|switch off|sleep|mute|unmute|update) {own}", re.I)

    def is_here(part: str) -> bool:
        return bool(here.search(part) or on_itself.fullmatch(part))

    found = None
    for cut in _BETWEEN.finditer(raw):
        first, second = raw[:cut.start()], raw[cut.end():]
        for other, mine in ((first, second), (second, first)):
            if there.search(other) and not is_here(other) and is_here(mine) and not there.search(mine):
                break
        else:
            continue
        lead = _NAMED_APPS.match(re.sub(rf"^(?:over )?on (?:{them}|{own}),? ", "", first, flags=re.I))
        parts = []
        for part in (other, mine):
            bare = _without(part, there if part is other else here)
            if not _DOES.match(bare):
                if part is first or not lead:
                    break
                part = f"{lead.group()} {bare}" + (part[len(bare):] if part.startswith(bare) else f" on {there.search(part).group()}" if part is other else "")
            parts.append(part)
        if len(parts) == 2 and not _WITH_IT.fullmatch(_without(second, here)) and parse(parts[0], mac, True):
            found = parts[0], parts[1] if _OWN_WORDS.match(parts[1].lower()) else _without(parts[1], here)
    return found


def _without(part: str, named) -> str:
    """`part` without where it is to be done, unless that is what it is about ("lock this computer")."""
    m = named.search(part)
    start = re.search(r"\b(?:over )?on $", part[:m.start()], re.I) if m else None
    if m and not start and not re.match(r"(?:over )?(?:on|here)\b", m.group(), re.I):
        return part
    left = f"{part[:start.start() if start else m.start()]}{part[m.end():]}" if m else part
    return re.sub(r"\s+", " ", left).strip(" ,") or part


def _thing(what: str, open: bool) -> Want:
    w = what.lower().strip()
    if _COPIED.fullmatch(w):
        return Want("text")
    if _THIS_PAGE.fullmatch(w):
        return Want("this", "page", True)  # a page is of no use there unless it is opened
    if _THIS_FILE.fullmatch(w):
        return Want("this", "file", open)
    if _THIS.fullmatch(w):
        return Want("this", "", open)
    if _FOLDER.fullmatch(w):
        return Want("folder")
    return Want("file", what, open)


def safe_name(name: str) -> str:
    """A file's name as either computer can keep it. It never says where to."""
    name = re.split(r"[\\/]", unicodedata.normalize("NFC", str(name)))[-1]
    name = "".join("_" if c in '<>:"|?*' else c for c in name if unicodedata.category(c)[0] != "C").strip().strip(".").rstrip(" .")
    stem, dot, ext = name.rpartition(".")
    if not dot:
        stem, ext = name, ""
    if re.fullmatch(r"con|prn|aux|nul|com\d|lpt\d", stem.split(".")[0].strip(), re.I):
        stem = f"_{stem}"
    return (stem[:150] + (f".{ext[:20]}" if ext else "")) or "file"


def _free(folder: Path, name: str) -> Path:
    """Where to put it without going over anything that is there."""
    path = folder / name
    n = 2
    while os.path.lexists(path):
        path = folder / f"{Path(name).stem} ({n}){Path(name).suffix}"
        n += 1
    return path


class CantDo(Exception):
    """Speakable: why it isn't being done."""


class Offline(CantDo):
    """Linked, but asleep or Jarvis isn't running there."""


class OtherComputer:
    def __init__(self, shared, downloads: Path | None = None, clock=time.time):
        """shared: shared.Shared, which knows the other computer and keeps the link."""
        self.shared, self.user, self.clock = shared, shared.user, clock
        self.downloads = downloads
        self.log = lambda **what: None
        # Doing what is asked here. Set by main.
        self.move = None                       # MoveToOther, if enabled here
        self.do = None                         # do(text) -> {"said", "card", "asking", "private"}
        self.busy = lambda: ""                 # why nothing can be done here just now, speakable from there: "is busy with something else"
        self.came = None                       # came(talk, card): he was sent here from there, in the middle of a conversation (follow.py)
        self.party_here = None                 # party_here(on): the house party began or ended there (house_party.py)
        self.spoken = lambda: None             # the last thing said on this computer
        self.visiting = lambda: False
        self.stopped = lambda: None            # hands off the mouse and keyboard
        self.open_page = self.open_file = self.show_file = self.copy = lambda what: None
        self.did = lambda what, files=(): None
        self.done_here = lambda: None          # the last thing done on this computer that hasn't been taken back
        self.off_here = lambda: False          # whether this computer is about to be shut down, or that is set or being asked
        # What "this" is. Set by brain.
        self.in_front = None                   # in_front.InFront
        self.files = None
        self.copied = lambda: ""
        # Telling the user.
        self.wait_line = lambda: None          # says "one moment"
        self.announce = lambda text, card=None: None
        self.text_source = lambda: "here"
        self._text_id = ""
        self.before_text = lambda leaving: True  # the undo window runs where the user answered
        self.hold = lambda: False              # not now: something else is being said or asked
        self.card: dict | None = None
        self.last: dict = {}                   # for the debug log
        self.from_there = threading.local()    # .on: while this thread does what the other computer asked

        self._out: dict[str, dict] = {}        # lines of ours: id -> {body, sealed, since}
        self._seen: dict[str, float] = {}      # their requests that have been looked at
        self._got: dict[str, dict] = {}        # their answers: request id -> {kind: line}
        self._asked_here = ("", None, 0.0)     # the question last sent back: (id of that request, what spoken() was, when)
        self._open: tuple | None = None        # their question to the user: (until, request id, question)
        self._last_there: tuple | None = None  # (until, what done_here() was) for "undo that"
        self._missed: tuple | None = None      # what couldn't be asked there, as nobody was: (until, Want, what was said about it)
        self._off_there = 0.0                  # until when "cancel the shutdown" may mean one set there
        self._there: set[str] = set()          # the lines in their file when it was last read
        self._running: set[str] = set()        # requests of theirs being done
        self._waiting: dict[str, str] = {}     # ours that aren't finished: id -> kind
        self._came: list[str] = []             # what has arrived here since the last time it was asked for
        self._stamp = None
        self._written = ""
        self._cleaned = False
        self._news = threading.Condition()
        self._write, self._one = threading.RLock(), threading.Lock()
        self._stop = threading.Event()
        self._started = clock()

    # ---------- the link ----------
    @property
    def link(self) -> dict | None:
        return self.shared.link

    @property
    def me(self) -> str:
        return self.shared.me

    @property
    def _them(self) -> str:
        return (self.link or {}).get("peer") or ""

    @property
    def them(self) -> str:
        """What to call it: "your Mac"."""
        b = next(iter(self.shared.beats.values()), None)
        mac = b["mac"] if b else not self.shared.mac if re.search(r"mac", (self.link or {}).get("name", ""), re.I) else None
        return "your other computer" if mac is None or mac == self.shared.mac else "your Mac" if mac else "your Windows PC"  # as on a Mac "your PC" is said as "your Mac" (mac.said)

    def agree(self):
        """The user has said yes to the two asking each other for things."""
        with self.shared._guard:
            link = self.link
            link["work"] = True
            if not link.get("key") and not link.get("half"):
                link["half"] = secrets.token_hex(32)
            self.shared._save()
        self._written = ""

    def refuse(self):
        with self.shared._guard:
            for k in ("work", "half", "key", "peer", "sure"):
                self.link.pop(k, None)
            self.shared._save()
        if self.move:
            self.move.forget()
        self._out.clear()
        self.clear()

    def _swap(self, d: dict, peer: str):
        """Make the key, once the other's half is there. One that has been made is never changed: that would let anybody in who comes later."""
        link = self.link
        if link.get("key"):
            if link.get("half") and d.get("has") and peer == link["peer"]:
                with self.shared._guard:
                    link.pop("half")
                    self.shared._save()
                self._written = ""
            return
        theirs = str(d.get("half") or "")
        if not link.get("half") or not re.fullmatch(r"[0-9a-f]{64}", theirs) or not self._only_them():
            return
        halves = sorted([(self.me, link["half"]), (peer, theirs)])
        with self.shared._guard:
            link["key"] = hashlib.sha256("|".join(["jarvis", *(x for h in halves for x in h)]).encode()).hexdigest()
            link["peer"] = peer
            self.shared._save()
        self._written = ""

    def _seal(self, body: str) -> str:
        return hmac.new(bytes.fromhex(self.link["key"]), body.encode("utf-8"), hashlib.sha256).hexdigest()

    def _only_them(self) -> bool:
        """Asked of Syncthing itself, now: the folder goes to the user's other computer and to nobody else."""
        try:
            return not self.shared.trouble and self.shared.syncthing().with_whom(self.link["folder"]) == [self.link["other"]]
        except (NoSyncthing, TypeError):
            return False

    # ---------- the folder ----------
    @property
    def folder(self) -> Path:
        return self.shared.folder

    def _write_out(self):
        """Our file, as it should be now. Then Syncthing is told, rather than left to notice."""
        with self._write:
            if not self.link or not self.link.get("work"):
                return
            d = {"msgs": [{"body": m["body"], "seal": m["seal"]} for m in list(self._out.values())]}
            if self.link.get("half"):
                d["half"] = self.link["half"]
            d["has"] = bool(self.link.get("key"))
            raw = json.dumps(d, ensure_ascii=False)
            if raw == self._written:
                return
            new = self.shared.path.with_name(".jarvis_work.new")
            try:
                self.folder.mkdir(parents=True, exist_ok=True)
                new.write_text(raw, encoding="utf-8")
                os.replace(new, self.folder / f"{self.me}.work.json")
            except OSError as e:  # Syncthing may be reading it: tried again at the next look
                print(f"(other computer: couldn't write: {e})")
                return
            self._written, self._cleaned = raw, False
        self._scan()

    def _scan(self):
        try:
            self.shared.syncthing().scan(self.link["folder"])
        except (NoSyncthing, TypeError, AttributeError):
            pass  # it looks by itself every now and then

    def _put(self, kind: str, **more) -> str:
        id = secrets.token_hex(8)
        body = json.dumps({"id": id, "kind": kind, "from": self.me, "to": self._them, "t": self.clock(), **more}, ensure_ascii=False)
        with self._write:
            self._out[id] = {"body": body, "seal": self._seal(body), "since": self.clock(), "re": more.get("re", "")}
        self._write_out()
        return id

    def _drop(self, id: str):
        with self._write:
            self._out.pop(id, None)
            self._waiting.pop(id, None)
            self._got.pop(id, None)
        self._write_out()

    def clear(self):
        """Take what is ours out of the folder."""
        self._written = ""
        try:
            for f in list(self.folder.iterdir()):
                m = _WORK.fullmatch(f.name) or _BLOB.fullmatch(f.name)
                if m and (m[1] == self.me or not self.link):
                    f.unlink(missing_ok=True)
        except OSError:
            pass

    # ---------- looking ----------
    def step(self):
        """Look at what the other has written, and deal with it."""
        link = self.link
        if not link or not link.get("work") or self.shared.trouble:
            if not self._cleaned:
                self.clear()
                self._cleaned = True
            return
        self._write_out()
        for f in self._theirs():
            try:
                s = f.stat()
                stamp = f.name, s.st_mtime_ns, s.st_size
                if stamp == self._stamp and link.get("key") or s.st_size > 20_000_000:
                    continue
                d = json.loads(f.read_text(encoding="utf-8"))
                if not isinstance(d, dict):
                    continue
            except (OSError, ValueError):
                continue
            self._stamp = stamp
            peer = _WORK.fullmatch(f.name)[1]
            self._swap(d, peer)
            if link.get("key") and peer == self._them:
                self._read([m for m in (self._open_up(x) for x in d.get("msgs") or []) if m])
        with self._write:  # our answers have been read once what they answer is gone
            for id, m in list(self._out.items()):
                if m["re"] and m["re"] not in self._there or self.clock() - m["since"] > MOST_WAIT + 60:
                    del self._out[id]
        self._write_out()

    def _theirs(self) -> list[Path]:
        them = self._them
        if them:
            f = self.folder / f"{them}.work.json"
            return [f] if f.exists() else []
        try:
            return [f for f in self.folder.iterdir() if (m := _WORK.fullmatch(f.name)) and m[1] != self.me]
        except OSError:
            return []

    def _open_up(self, x) -> dict | None:
        """A line of theirs, if it really is one, and for us."""
        try:
            if not hmac.compare_digest(self._seal(x["body"]), str(x["seal"])):
                return None
            m = json.loads(x["body"])
            ok = isinstance(m, dict) and m["from"] == self._them and m["to"] == self.me and re.fullmatch(r"[0-9a-f]{16}", m["id"]) and isinstance(m["t"], (int, float))
            return m if ok else None
        except (KeyError, TypeError, ValueError, AttributeError):
            return None

    def _read(self, lines: list[dict]):
        there = self._there = {m["id"] for m in lines}
        for m in lines:
            if m.get("re") and m["kind"] not in KINDS:
                with self._news:
                    if m["re"] in self._waiting:
                        self._got.setdefault(m["re"], {})[m["kind"]] = m
                        self._news.notify_all()
            elif m["kind"] in KINDS and m["id"] not in self._seen:
                self._seen[m["id"]] = self.clock()
                self._take(m)
        for id in [id for id, at in self._seen.items() if id not in there and self.clock() - at > 2 * MOST_WAIT]:
            del self._seen[id]

    # ---------- asked by the other ----------
    def _take(self, m: dict):
        age = self.clock() - m["t"]
        if self.visiting():
            if m["kind"] != "stop" and abs(age) < FRESH and self._only_them():
                self._put("no", re=m["id"], why="is in guest mode")
            return
        if m["kind"] == "stop":
            if m.get("of") in self._running and abs(age) < FRESH and self._only_them():
                self.stopped()
            return
        why = "late" if not -FRESH < age < FRESH or m["t"] < self._started - 2 else "" if self._only_them() else "unsure"
        if not why and self.do is None:
            why = "can't be asked for things the way it was started"
        if not why and self._running:
            why = "is still doing the last thing you asked"
        if not why and (m["kind"] in ("ask", "come") or m["kind"] == "party" and m.get("on") is True):
            why = self._not_now(m)
        if not why and m["kind"] == "move":
            if not self.move:
                why = "isn't set up to move your work"
            elif not self.move.returning(m):
                why = self.busy()
        self.log(asked=m["kind"], text=m.get("text", "")[:300] if m["kind"] == "ask" else "", refused=why)
        if why:
            self._put("no", re=m["id"], why=why)
            return
        self._running.add(m["id"])
        self._put("got", re=m["id"])
        threading.Thread(target=self._job, args=(m,), name="for the other computer", daemon=True).start()

    def asked_here(self) -> bool:
        """Whether the last thing said here was a question for the other computer's user."""
        return bool(self._asked_here[0]) and self._asked_here[1] == self.spoken()

    def _not_now(self, m: dict) -> str:
        to = m.get("answers")
        if to:
            id, spoken, at = self._asked_here
            return "" if to == id and spoken == self.spoken() and self.clock() - at < ASKING + 5 else "gone"
        if (self._text_id and self._asked_here[0] == self._text_id and self.asked_here()
                and self.clock() - self._asked_here[2] < ASKING + 5):
            return "gone"  # an unrelated ask is never an answer to the Mac's question
        return self.busy()

    def _job(self, m: dict):
        self.from_there.on = True
        try:
            if self.visiting():
                raise CantDo("guest mode is on")
            done = {"ask": self._do_ask, "page": self._do_page, "text": self._do_text, "file": self._do_file, "come": self._do_come, "party": self._do_party, "move": self._do_move}[m["kind"]](m)
        except CantDo as e:
            done = {"said": str(e).rstrip("."), "failed": True}
        except (ActionError, OSError) as e:
            done = {"said": str(e).rstrip(".") if isinstance(e, ActionError) else failures.caught(e).rstrip("."), "failed": True}
        except Exception as e:
            print(f"[other computer] {e.__class__.__name__}: {e}")
            done = {"said": failures.caught(e).rstrip("."), "failed": True}
        finally:
            self.from_there.on = False
        self._running.discard(m["id"])
        if m["kind"] == "move" and (self._them != m["from"] or not self.link.get("work")):
            return
        if done.get("asking"):
            self._asked_here = m["id"], self.spoken(), self.clock()
            self._text_id = m["id"] if done.get("mac_question") else ""
        self._put("done", re=m["id"], **done)

    def _do_ask(self, m: dict) -> dict:
        text = str(m.get("text", "")).strip()[:20_000]
        if not text:
            raise CantDo("there was nothing to do")
        return self.do(text)

    def _do_page(self, m: dict) -> dict:
        url = str(m.get("url", ""))
        if not re.fullmatch(r"https?://[^\s\x00-\x1f\"<>]{1,8000}", url, re.I):
            raise CantDo("that isn't a web page")
        self.open_page(url)
        self._came.append("page")
        self.did("opened a page from your other computer")
        return {"said": ""}

    def _do_text(self, m: dict) -> dict:
        self.copy(str(m.get("text", ""))[:MOST_TEXT])
        self._came.append("text")
        return {"said": ""}

    def _do_come(self, m: dict) -> dict:
        if self.came is None:
            raise CantDo("I can't come over there")
        self.came(m.get("talk"), m.get("card"))
        return {"said": ""}

    def _do_party(self, m: dict) -> dict:
        if self.party_here is None:
            raise CantDo("the house party is switched off there")
        self.party_here(m.get("on") is True)
        return {"said": ""}

    def _do_move(self, m: dict) -> dict:
        return self.move.receive(m)

    def incoming(self, request, blob, size, until):
        """Wait for a file while the other computer is still asking for it to come."""
        there = self.folder / f"{self._them}.{blob}.blob"
        while not (there.is_file() and there.stat().st_size == size):
            if self.visiting():
                raise CantDo("guest mode is on")
            if self.clock() > until:
                raise CantDo("the file never arrived")
            if request not in self._there or self._stop.is_set():
                raise CantDo("it was called off")
            time.sleep(0.2)
        if self.visiting():
            raise CantDo("guest mode is on")
        return there

    def _do_file(self, m: dict) -> dict:
        """Wait for the files to come, then put them with the downloads."""
        coming = [(safe_name(f["name"]), int(f["size"]), str(f["sha"]), str(f["blob"])) for f in m["files"][:MOST_FILES]]
        if not coming or any(not re.fullmatch(r"[0-9a-f]{16}", blob) for *_, blob in coming) or sum(size for _, size, *_ in coming) > MOST_BYTES:
            raise CantDo("that can't be sent")
        into = self.downloads or next((p for p in usual_folders() if p.is_dir()), Path.home())
        if shutil.disk_usage(into).free < 2 * sum(size for _, size, *_ in coming) + 200_000_000:
            raise CantDo("there isn't enough room on its disk")
        until, put = self.clock() + ARRIVE, []
        try:
            for name, size, sha, blob in coming:
                there = self.incoming(m["id"], blob, size, until)
                part = _free(into, f".{blob}.part")
                try:
                    if self._copy(there, part) != sha:
                        raise CantDo("the file was damaged on the way")
                    if self.visiting():
                        raise CantDo("guest mode is on")
                    to = _free(into, name)
                    file_io.publish(part, to)
                finally:
                    part.unlink(missing_ok=True)
                put.append(to)
        except BaseException:
            for p in put:  # all of them or none
                p.unlink(missing_ok=True)
            raise
        names = [p.name for p in put]
        self.did(f"saved {names[0] if len(names) == 1 else f'{len(names)} files'} from your other computer in Downloads", put)
        shown = ""
        if m.get("open") and not self.visiting():
            for p in put[:3]:
                if p.suffix.lower().lstrip(".") in OPENABLE:
                    self.open_file(str(p))
                    shown = "open"
                else:  # a program is never started by being sent
                    self.show_file(str(p))
                    shown = shown or "shown"
        one = put[0].stem if len(put) == 1 else f"{len(put)} files"
        self._came.append(f"{one} {'is' if len(put) == 1 else 'are'} here, {self.user}, in {into.name}{', and open' if shown == 'open' else ''}.")
        return {"said": "", "names": names, "shown": shown, "where": into.name}

    @staticmethod
    def _copy(src: Path, dst: Path, *, checked_size=None) -> str:
        """Copy a file. Returns its fingerprint."""
        from .downloads_fs import read_fd

        h = hashlib.sha256()
        checked = checked_size is not None
        with open(file_io.ready(src), "rb", opener=partial(read_fd, in_use=True) if checked else None) as a, open(dst, "xb") as b:
            while chunk := a.read(1 << 20):
                if checked and b.tell() + len(chunk) > checked_size:
                    raise CantDo("The size changed during the move.")
                h.update(chunk)
                b.write(chunk)
            if checked and b.tell() != checked_size:
                raise CantDo("The size changed during the move.")
        return h.hexdigest()

    # ---------- asking the other ----------
    def ready(self):
        """Raises CantDo or NoSyncthing, saying why the other can't be asked now."""
        link, them = self.link, self.them
        if not link:
            raise CantDo(f"My two computers aren't linked yet, {self.user}. {self.shared.offer()}")
        if self.shared.trouble:
            raise CantDo(f"I've stopped talking to {them}, {self.user}: {self.shared.trouble}.")
        if not link.get("work"):
            raise CantDo(f"I may not ask {them} for things yet, {self.user}. Say “let my computers work together” to me here and there.")
        there = next((d for d in self.shared.syncthing().others() if d["id"] == link["other"]), None)
        name = them[0].upper() + them[1:]
        if not there or not there["connected"]:
            raise Offline(f"{name} is off, asleep or not on the internet, {self.user}, so I haven't done anything.")
        with self.shared._guard:
            self.shared._look_there()
        beats = [b for b in self.shared.beats.values() if b["beats"]]
        if not beats:
            raise CantDo(f"{name} is on, {self.user}, but I've heard nothing from myself there yet. Say “share your memory” to me on it first.")
        if not any(b["open"] and self.shared.clock() - b["beats"][-1][0] < ALIVE for b in beats):
            raise Offline(f"{name} is on, {self.user}, but I'm not running there. Start me on it, and I can.")
        if not link.get("key"):
            raise CantDo(f"I may not do things on {them} from here yet, {self.user}. Say “let my computers work together” to me there, once I'm up to date on it. If you just have, give it a minute.")
        if not self._only_them():
            raise CantDo(f"I'm not sure who I'd be talking to, {self.user}, so I've sent nothing. Say “is your memory shared?”")

    def _await(self, id: str, seconds: float, *kinds: str) -> dict | None:
        """The first of these answers to a request of ours to come in that time."""
        until = time.time() + seconds
        with self._news:
            while True:
                got = self._got.get(id, {})
                found = next((got[k] for k in kinds if k in got), None)
                left = until - time.time()
                if found or left <= 0 or self._stop.is_set():
                    return found
                self._news.wait(min(left, 1.0))

    def _send(self, kind: str, telling, blobs=(), quietly: bool = False, **more) -> str:
        """Ask it, and what to say about how that went. telling(answer): what to say once it is done. quietly: with no "one moment"."""
        wait_line = (lambda: None) if quietly else self.wait_line
        if not self._one.acquire(blocking=False):
            return f"I'm still waiting for {self.them} to finish the last thing, {self.user}."
        handed_over = False
        id = ""
        try:
            began = time.time()
            with self._write:
                id = self._put(kind, **more)
                self._waiting[id] = kind
            first = self._await(id, SAY_SO, "got", "no", "done")
            if not first:
                wait_line()
                first = self._await(id, NO_ANSWER - SAY_SO, "got", "no", "done")
            if not first:
                if kind == "move" and more.get("op") != "list":
                    return telling({"lost": True})
                return f"{self.them[0].upper()}{self.them[1:]} isn't answering, {self.user}. I've called it off, so nothing should happen there later."
            if first["kind"] == "no":
                return self._turned_down(first.get("why", ""))
            if kind == "move" and blobs:
                self.ready()  # still only that peer, even if its acknowledgement took a while
            for tmp, name in blobs:  # only now, as nothing else crosses while they do
                file_io.publish(tmp, self.folder / name)
            if blobs:
                self._scan()
            here_for = ARRIVE if getattr(self.from_there, "on", False) else HERE_FOR  # nobody here to tell later
            review = kind == "move" and more.get("op") == "list"
            if review:
                here_for = 90  # a review belongs to this turn, never an unsolicited question later
            left = here_for - (time.time() - began)
            done = first if first["kind"] == "done" else self._await(id, min(SAY_SO, left), "done")
            if not done and left > SAY_SO:
                if time.time() - began < SAY_SO * 2 + 1:
                    wait_line()
                done = self._await(id, here_for - (time.time() - began), "done")
            if done:
                return telling(done)
            if review:
                return "I couldn't get a list in time. Ask me again when both computers are ready."
            handed_over = True
            threading.Thread(target=self._later, args=(id, telling, blobs), name="waiting for the other computer", daemon=True).start()
            return f"It's on its way to {self.them}, {self.user}. I'll tell you when it's there." if blobs else f"I'm working on it on {self.them}, {self.user}. I'll tell you how it goes."
        finally:
            if not handed_over:
                self._finish(id, blobs)

    def _finish(self, id: str, blobs):
        for tmp, name in blobs:
            for p in (Path(tmp), self.folder / name):
                try:
                    p.unlink(missing_ok=True)
                except OSError:
                    pass  # Syncthing has it open: clear() gets it
        if id:
            self._drop(id)
        self._one.release()

    def _later(self, id: str, telling, blobs):
        """It takes a while: tell the user when it is done, at a moment that suits."""
        moving = self._waiting.get(id) == "move"
        try:
            done = self._await(id, MOST_WAIT, "done")
            if not done and moving:
                done = {"lost": True}
        finally:
            self._finish(id, blobs)
        if self._stop.is_set():
            return
        while self.hold() and not self._stop.wait(1.0):
            pass
        self._open = self.card = None
        said = telling(done) if done else f"I never heard back from {self.them} about what you asked, {self.user}, so I can't say whether it was done."
        if said:
            self.announce(said, self.card)

    def _turned_down(self, why: str) -> str:
        name = f"{self.them[0].upper()}{self.them[1:]}"
        if why == "late":
            return f"{name} got that too late to be sure you still want it, {self.user}, so it did nothing. If it happens again, one of the two clocks is wrong."
        if why == "gone":
            return f"That question has lapsed on {self.them}, {self.user}, so nothing was done. Ask me again."
        if why == "unsure":
            return f"{name} wasn't sure who was asking, {self.user}, so it did nothing. Say “is your memory shared?” to me there."
        return f"{name} {why}, {self.user}, so I've left it."

    # ---------- said by the user ----------
    def handle(self, text: str) -> str | None:
        """What to say if `text` is something for the other computer, else None."""
        self.card, self.last = None, {}
        t = normalize(text.replace("’", "'"))
        if getattr(self.from_there, "on", False):
            return self._for_the_asker(text, t)
        if _APART.fullmatch(t):
            if not self.link or not self.link.get("work"):
                return f"They don't, {self.user}."
            self.refuse()
            return f"Very well, {self.user}. Neither can ask the other for anything any more. They still share what I know."
        if _TOGETHER.fullmatch(t):
            return self._together()
        if self._last_there and _UNDO.fullmatch(t) and self.clock() < self._last_there[0] and self.done_here() == self._last_there[1]:
            return self._go(Want("ask", "undo that"))
        if self.clock() < self._off_there and not self.off_here() and (a := power.asked(text)) and a.target == "cancel":
            return self._go(Want("ask", text))
        if self._missed and self._just_missed() and _AGAIN.fullmatch(normalize(_OPENERS.sub("", text.strip(), count=1)).replace("’", "'")):
            return self._go(self._missed[1])
        want = None if about_memory(t) else parse(text, self.shared.mac, bool(self.link))
        if not self.shared.mac:
            from .messages import mac_request, NO_MAC

            request = mac_request(want.text if want and want.kind == "ask" else text)
            if request:
                self.last = {"other": "ask", "mac_texts": True}
                if self.them != "your Mac":
                    return NO_MAC
                try:
                    self.ready()
                except (CantDo, NoSyncthing) as e:
                    return f"{e} I can't reach Messages on your Mac. You can ask me to use WhatsApp instead."
                return self._ask(Want("ask", request), apple=True)
        if want and want.kind == "ask" and re.search(rf"\bon (?!the ){_OWN_MAC if self.shared.mac else _OWN_PC}\b", want.text, re.I):
            self.last = {"other": "both"}
            return f"Part of that is for {self.them} and part for this computer, {self.user}, and I can't tell which is which. Ask me for one at a time."
        return self._go(want) if want else None

    def for_both(self, text: str) -> tuple[str, str] | None:
        """If `text` asks for something on each computer, do the other's part. What to say about that, and what is left to do here:
        nothing, if the other has a question, as that has to be the last thing said."""
        if getattr(self.from_there, "on", False) or about_memory(normalize(text.replace("’", "'"))):
            return None
        two = halves(text, self.shared.mac, bool(self.link))
        if not two:
            return None
        self.card, self._open = None, None
        said = self._go(parse(two[0], self.shared.mac, True))
        if self.asking():
            return f"I haven't done “{two[1]}” here yet, {self.user}, so ask me again after this. {said}", ""
        return said, two[1]

    def _together(self) -> str:
        if not self.link:
            return f"First let me know the same things on both, {self.user}. Say “share your memory with my other computer”, and I'll ask about this too."
        if self._starts_over():
            self.refuse()  # our key is of no use any more: a new one is made with the half that is there
        if self.link.get("key"):
            return f"They already do, {self.user}. Try “open this page on {self.them.replace('your', 'my')}”."
        self.agree()  # asked for in so many words, of the computer whose use it allows
        return f"Done here, {self.user}. Say the same to me on {self.them}, unless you have already."

    def _starts_over(self) -> bool:
        """Whether the other was told to stop and then to work together again: it has a new half out and no key, and ours is from before."""
        if not self.link.get("key") or self.link.get("half"):
            return False
        for f in self._theirs():
            try:
                d = json.loads(f.read_text(encoding="utf-8"))
                return bool(d.get("half")) and not d.get("has")
            except (OSError, ValueError, AttributeError):
                pass
        return False

    def _for_the_asker(self, text: str, t: str) -> str | None:
        """Asked from there: a file or page can go back, and nothing goes any further than that."""
        if _TOGETHER.fullmatch(t) or _APART.fullmatch(t):
            return f"Tell me that on the computer it's about, {self.user}."
        want = parse(text, self.shared.mac, True)
        if want is None:
            return None
        if want.kind not in ("this", "file", "text", "folder"):
            return f"I'm already doing this for your other computer, {self.user}, so I won't pass it back."
        return self._go(want)

    def _go(self, want: Want) -> str:
        self.last = {"other": want.kind}
        if want.kind == "move":
            return "Ask me directly at one of your linked computers with moving work switched on."
        if want.kind == "folder":
            return f"I can only send files, {self.user}, not a whole folder. Select the files in it, or name one."
        missed, self._missed = self._missed if self._missed and self._just_missed() else None, None
        try:
            try:
                self.ready()
            except (CantDo, NoSyncthing) as e:
                if want.kind == "state":  # "is my Mac on?" in between
                    want_then = missed and missed[1]
                    said = str(e).replace(", so I haven't done anything", "")
                else:
                    want_then, said = want, str(e)
                if want_then and self.link and not getattr(self.from_there, "on", False):
                    self._missed = self.clock() + MISSED_FOR, want_then, said
                raise
            if want.kind == "state":
                if missed:
                    self._missed = self.clock() + MISSED_FOR, missed[1], f"Yes, {self.user}, {self.them} is on, and I'm running there."
                return f"Yes, {self.user}, {self.them} is on, and I'm running there."
            return {"ask": self._ask, "fetch": self._fetch, "this": self._this, "text": self._text, "file": self._file}[want.kind](want)
        except (CantDo, NoSyncthing, ActionError) as e:
            self.last["refused"] = str(e)
            if want.kind == "state" and isinstance(e, CantDo):
                return str(e).replace(", so I haven't done anything", "")
            return str(e)

    def _just_missed(self) -> bool:
        """Whether the last thing said here is that it couldn't be asked there."""
        last = self.spoken()
        return bool(last) and self._missed[2] in last[1] and self.clock() < self._missed[0]

    def about(self) -> str:
        """What to call the other computer when the models may use it, else "". With no word of it they say it can't be done."""
        on = self.link and self.link.get("work") and not getattr(self.from_there, "on", False)
        return self.them.replace("your", "the user's", 1) if on else ""

    def pass_on(self, text: str) -> str:
        """Have done there what a plan has for it: "pick my school profile", after something was opened there."""
        if not self.about():
            raise CantDo(f"I can't pass that on to another computer, {self.user}.")
        self.card = None
        text = tidy(text)
        want = parse(text, self.shared.mac, True) or Want("ask", text)
        from .mac.apple_apps import parse as apple_request

        if want.kind == "ask" and apple_request(want.text):
            raise CantDo("Ask me for that Mac feature directly.")  # pass_on takes a model's words
        return self._go(want)

    def come(self, talk: list, card: dict | None, there) -> str:
        """Go on with this conversation there (follow.py), and what to say. there() is called once he is, which may be later. Raises what ready() does."""
        self.card, self.last = None, {"other": "come"}

        def telling(done: dict) -> str:
            if not done.get("failed"):
                there()
            return self._how(done, f"I'm on {self.them}, {self.user}.")
        return self._send("come", telling, talk=talk, card=card)

    def party(self, on: bool) -> str:
        """Begin or end the house party there (house_party.py). "" once it has, else what to say. Raises what ready() does."""
        went = []

        def telling(done: dict) -> str:
            went.append(not done.get("failed"))
            return self._how(done, "")
        self.ready()
        said = self._send("party", telling, quietly=True, on=on)
        return "" if any(went) else said

    # what comes back
    def _its_words(self, done: dict) -> str:
        """What it said, with "the PC" still meaning that one: on a Mac, "the PC" is said as "the Mac" (mac.said)."""
        said = str(done.get("said") or "").strip()
        return re.sub(r"\b(the|this|your|my) PC\b", r"\1 Windows PC", said, flags=re.I) if self.shared.mac else said

    def _ask(self, want: Want, answers: str = "", *, apple=False) -> str:
        from .mac.apple_apps import parse as for_its_apps

        # However it was worded here, what goes there may run a shortcut or change its notes: only the user, at this computer, asks for that.
        its_apps = bool(for_its_apps(want.text))
        apple = apple or its_apps
        origin = self.text_source()
        if apple and not origin or its_apps and origin != "here":
            return "Please ask again with the computer unlocked."

        def telling(done: dict) -> str:
            said = self._its_words(done)
            if done.get("failed"):
                return f"That didn't work on {self.them}, {self.user}: {said}."
            card = done.get("card")
            if isinstance(card, dict) and card.get("text"):
                self.card = {"title": str(card.get("title") or "")[:80], "text": str(card["text"])[:MAX_CARD + 100]}
                if card.get("private"):  # as it was there: off the lock screen, and no model is told what it says
                    from .conversation import unkept

                    self.card |= {"text": unkept(self.card["text"]), "private": True}
            self._last_there = (self.clock() + UNDO_FOR, self.done_here())
            a = power.asked(want.text)
            if a and a.target == "cancel":
                self._off_there = 0.0
            elif a and a.text and a.target != "when":
                self._off_there = self.clock() + OFF_FOR
            if done.get("asking"):
                self._open = self.clock() + ASKING, done["re"], said, done.get("leaving")
                if apple or done.get("mac_question") or done.get("leaving"):
                    self._open += (origin,)
            said = f"On {self.them}: {said}" if said else f"Done on {self.them}, {self.user}."
            if done.get("private"):  # someone else's words: said and shown, and kept nowhere
                from .conversation import unkept

                return unkept(said)
            return said
        return self._send("ask", telling, text=want.text, **({"answers": answers} if answers else {}))

    def _fetch(self, want: Want) -> str:
        """Have the other computer send it here."""
        what = want.text
        if _THIS_PAGE.fullmatch(what.lower()) or re.fullmatch(r"(?:the |this |that )?(?:page|tab|web ?page|site|website)", what.lower()):
            what = "this page"
        elif _COPIED.fullmatch(what.lower()):
            what = "the clipboard"
        elif not re.match(r"(?:my|the|this|that|these|those|what)\b", what, re.I):
            what = f"the {what}"

        def telling(done: dict) -> str:
            said = self._its_words(done)
            if done.get("failed"):
                return f"That didn't work on {self.them}, {self.user}: {said}."
            if done.get("asking"):
                self._open = self.clock() + ASKING, done["re"], said
            if self._came:
                return {"page": f"It's open here, {self.user}.", "text": f"It's on the clipboard here, {self.user}."}.get(self._came[-1], self._came[-1])
            return f"From {self.them}: {said}"
        self._came.clear()
        return self._send("ask", telling, text=f"send {what} to my other computer{' and open it' if want.open else ''}")

    # what goes there
    def _this(self, want: Want) -> str:
        just = self.files.just_found() if self.files else None
        if just and not just.folder and want.text != "page":  # "find my physics IA", "send it to my Mac"
            return self._ship([just.path], want.open)
        if self.in_front is None:
            raise CantDo(f"I can't see what's in front on this computer, {self.user}.")
        kind, it = self.in_front.look()
        if kind == "page" and want.text != "file":
            return self._send("page", lambda done: self._how(done, f"It's open on {self.them}, {self.user}."), url=it)
        if kind == "files" and want.text != "page":
            return self._ship(it, want.open)
        if want.text == "page":
            raise CantDo(f"I can't see a web page in front, {self.user}. Click on it, then ask me again.")
        raise CantDo(f"I can't tell which file you mean, {self.user}. Select it in its folder, or say its name.")

    def _how(self, done: dict, well: str) -> str:
        return f"That didn't work on {self.them}, {self.user}: {self._its_words(done)}." if done.get("failed") else well

    def _text(self, want: Want) -> str:
        text = self.copied()
        if not text:
            raise CantDo(f"There's no text on the clipboard, {self.user}.")
        if len(text) > MOST_TEXT:
            raise CantDo(f"That's too much text to send, {self.user}. Save it as a file and I'll send that.")
        return self._send("text", lambda done: self._how(done, f"It's on the clipboard of {self.them}, {self.user}."), text=text)

    def _file(self, want: Want) -> str:
        said = self.files.to_send(want.text, lambda f: self._found(f.path, want.open)) if self.files else None
        return said or f"I couldn't find {want.text} in your folders, {self.user}, so I've sent nothing."

    def _found(self, path: str, open: bool) -> str:
        """The file was found, perhaps only once the user had said which of them."""
        try:
            self.ready()
            return self._ship([path], open)
        except (CantDo, NoSyncthing) as e:
            return str(e)

    def _ship(self, paths: list[str], open: bool) -> str:
        paths = [Path(p) for p in paths]
        if any(p.is_dir() for p in paths):
            raise CantDo(f"I can only send files, {self.user}, not a whole folder.")
        if len(paths) > MOST_FILES:
            raise CantDo(f"That's {len(paths)} files, {self.user}. I send up to {MOST_FILES} at a time.")
        blobs, files = [], []
        try:
            if sum(p.stat().st_size for p in paths) > MOST_BYTES:
                raise CantDo(f"That's too big for me to send, {self.user}. {MOST_BYTES // 1_000_000} megabytes is the most.")
            for p in paths:
                token = secrets.token_hex(8)
                tmp = self.shared.path.with_name(f".jarvis_{token}.blob")
                blobs.append((tmp, f"{self.me}.{token}.blob"))
                sha = self._copy(p, tmp)
                files.append({"name": p.name, "size": tmp.stat().st_size, "sha": sha, "blob": token})
        except (OSError, CantDo) as e:
            for tmp, _ in blobs:
                tmp.unlink(missing_ok=True)
            if isinstance(e, CantDo):
                raise
            raise CantDo(file_io.message(e)) from e
        what = paths[0].stem if len(paths) == 1 else f"{len(paths)} files"

        def telling(done: dict) -> str:
            if done.get("failed"):
                return self._how(done, "")
            one, shown = len(paths) == 1, done.get("shown")
            if shown == "open":
                return f"{what} {'is' if one else 'are'} open on {self.them}, {self.user}, and saved in {done.get('where') or 'Downloads'}."
            left = " I've shown it in its folder, and leave starting it to you." if shown else ""
            return f"{what} {'is' if one else 'are'} on {self.them}, {self.user}, in {done.get('where') or 'Downloads'}.{left}"
        return self._send("file", telling, blobs, files=files, open=open)

    # ---------- answering what it asked ----------
    def asking(self) -> bool:
        """Whether the last thing said was a question from the other computer."""
        return bool(self._open and self.clock() < self._open[0] and not getattr(self.from_there, "on", False))

    def confirms(self, text: str) -> bool:
        return self.asking() and confirm_reply(text, asked=self._open[2]) == "yes"

    def answers(self, text: str) -> bool:
        """Whether `text` answers it."""
        if not self.asking():
            return False
        question, t = self._open[2], normalize(text)
        if question.startswith("What should I text ") and question.endswith(" on Messages?"):
            return not _NEW_REQUEST.match(t)
        choice = _OPEN_QUESTION.search(question) and len(t.split()) <= 12 and not _NEW_REQUEST.match(t)
        return bool(confirm_reply(text, asked=question) or choice or "send" in question.lower() and revises(text))

    def answer(self, text: str) -> str | None:
        """What comes of `text` if it answers the other computer's question. Anything else ends the question on this side."""
        if not self.asking():
            return None
        self.card, self.last = None, {"other": "answer"}
        id, answers = self._open[1], self.answers(text)
        waiting = self._open
        apple = len(waiting) > 4
        def current():
            return (self._open is waiting and self.asking() and
                    (not apple or waiting[4] and self.text_source() == waiting[4]))

        if not current():
            self._open = None
            return "Please ask again from the same device with the computer unlocked."
        leaving = waiting[3] if len(waiting) > 3 else None
        if leaving and self.confirms(text):
            from .last_moment import Leaving

            if not self.before_text(Leaving(leaving["who"], leaving["words"], "Messages")):
                text = "no"  # cancel the pending question on the Mac too
        if not current():  # the undo interval can outlive the question
            if self._open is waiting:
                self._open = None
            return "Please ask again from the same device with the computer unlocked."
        self._open = None
        if not answers:
            return None
        try:
            self.ready()
            return self._ask(Want("ask", text), answers=id, apple=apple)
        except (CantDo, NoSyncthing) as e:
            return str(e)

    def decline(self) -> str | None:
        """ "Cancel" or "never mind" to that question."""
        return self.answer("no") if self.asking() else None

    def halt(self) -> bool:
        """ "Stop": the other lets go of the mouse and keyboard. False if it wasn't doing anything for us."""
        doing = [id for id, kind in list(self._waiting.items()) if kind == "ask"]
        for id in doing:
            self._put("stop", of=id)
        return bool(doing)

    # ---------- running ----------
    def start(self):
        self.clear()  # what is left from before is nobody's any more
        for f in self.shared.path.parent.glob(".jarvis_*.blob"):
            f.unlink(missing_ok=True)
        threading.Thread(target=self._run, name="other computer", daemon=True).start()

    def _run(self):
        while not self._stop.wait(LOOK if not self._waiting else LOOK / 2):
            try:
                self.step()
                if self.move:
                    self.move.check_later()
            except Exception as e:
                print(f"[other computer] {e.__class__.__name__}: {e}")

    def close(self):
        self._stop.set()
        with self._news:
            self._news.notify_all()
        if self.link and self.link.get("work") and not self._running:
            self._out.clear()
            self._write_out()


def make_other_computer(cfg, shared) -> OtherComputer | None:
    """From `sharing: work_together` in config.yaml. It does nothing until the two computers have been linked by voice."""
    if shared is None or not (cfg.raw.get("sharing") or {}).get("work_together", True):
        return None
    return OtherComputer(shared)
