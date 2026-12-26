"""Requests about second copies: "are my IAs backed up?", "back up my essay to my USB stick", "I lost my physics IA"."""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime

from . import files
from .actions.runner import plain
from .backup_places import SPOKEN
from .version_words import _FILE, _IT

_ALL = (r"(?:(?:all |all of )?(?:my |the )?(?:important |school )?(?:files|stuff|work|things)|everything(?: important)?|(?:all )?my (?:files and ias|ias and (?:other )?(?:important )?files)|"
        r"(?:all |all of )?(?:my |the )?(?:ias?|internal assessments?))")
_IAS = re.compile(r"(?:all |all of )?(?:my |the )?(?:ias?|internal assessments?)")
_WHERE = rf"(?: (?:to|on|onto|in|with) (?P<place>(?:my |the |a )?{SPOKEN}))?"
_COPY = r"(?:back ?up|make (?:a |another )?(?:backup|second copy) of|(?:keep|have) (?:a |another )?(?:backups?|second copy|second copies) of|take a backup of)"
_ADD = re.compile(rf"(?:start )?(?:{_COPY}|backing up|keeping (?:a )?(?:backups?|second copy|second copies) of) (?P<name>.+?){_WHERE}(?: (?:now|right now|again|too|as well|from now on))?|"
                  rf"make sure (?P<name2>.+?) (?:is|are|gets?|stays?) backed up")
_NOW = re.compile(rf"(?:do|run|make|start|take) (?:a |the |my |another )?backups?(?: now| again)?|back ?up(?: now| to (?P<place>(?:my |the |a )?{SPOKEN}))|start backing up(?: again)?")
_DROP = re.compile(r"(?:stop|quit) (?:backing up|keeping (?:a )?(?:backups?|second copy|second copies) of)(?: (?P<name>.+))?|(?:don't|do not|never) back ?up (?P<name2>.+)|(?:leave|take|keep) (?P<name3>.+) out of (?:my |the )?backups?")
_OFF = re.compile(r"(?:turn|switch) (?:off (?:my |the |your )?backups|(?:my |the |your )?backups off)|(?:stop|no more) (?:my |the )?(?:backups?|backing up)")
_ON = re.compile(r"(?:turn|switch) (?:(?:my |the )?backups (?:back )?on|(?:back )?on (?:my |the )?backups)(?: again)?")
_PLACE = re.compile(rf"(?:keep|put|make|store|move|save) (?:my |the |your )?(?:backups?|second copies|copies) (?:on|in|to|onto) (?P<place>(?:my |the |a )?{SPOKEN})(?: instead| from now on)?|"
                    rf"use (?P<place2>(?:my |the |a )?{SPOKEN}) (?:for|to keep) (?:my |the |your )?(?:backups?|second copies)(?: instead| from now on)?")
_CHECK = re.compile(r"(?:is|are) (?P<name>.+?) (?:safely |all |still )?backed up(?: (?:anywhere|somewhere|now|yet|properly|(?:to|on|in) .+))?|(?:do|does) (?P<name2>.+?) have (?:a )?(?:second cop(?:y|ies)|backups?)|"
                    r"(?:do i have|is there|have i got) (?:a )?(?:backups?|second copy) of (?P<name3>.+)|(?:(?:have|did) you (?:already )?back(?:ed)? ?up|are you backing up) (?P<name4>.+)|"
                    r"when (?:did you last back ?up (?P<name5>.+)|was (?P<name6>.+?) (?:last )?backed up)")
_LIST = re.compile(r"what(?:'s| is| are you| do you|'s being| is being| files are you| files do you)? (?:back(?:ing|ed)? ?up)|(?:check|show me|how are|how's|open|list) (?:on )?(?:my |the |your )?backups?|(?:are|is) (?:my |the )?backups? (?:working|up to date|ok|okay|running)|"
                   r"when was (?:my |the |your )?last backup|where are my backups|what(?:'s| is) in my backups?")
_FROM = rf" from (?:my |the |your )?(?:backups?|second cop(?:y|ies)|(?:backup )?{SPOKEN})"
_BACK = re.compile(rf"(?:get|bring|put|restore|recover|fetch|give me|retrieve|rescue|pull)(?: back)? (?P<name>.+?)(?: back)?{_FROM}")
_LOST = re.compile(r"i(?:'ve| have| think i(?:'ve| have)?)? (?:just |accidentally |somehow |already )*(?:lost|deleted|erased) (?P<name>.+?)(?: by accident| by mistake| accidentally)?|"
                   r"(?P<name2>(?:my|the) .+?)(?:'s| is| has| got| was)? (?:just )?(?:gone|disappeared|vanished|gone missing|been deleted|deleted|lost|missing)(?: from .+)?|"
                   r"(?:recover|rescue|retrieve|get back) (?P<name3>.+)|(?:can you )?(?:find|get) (?P<name4>.+?) back,? (?:i|it) .*(?:lost|deleted|gone).*")
_MISSING = re.compile(r"(?:what(?:'s| is)|which files are|is anything) (?:missing|gone)(?: that (?:is|was))? (?:in|from) (?:my |the )?backups?|(?:have|did) i (?:lost|lose|delete|deleted) any(?:thing| files)?(?: important)?")
_NOT_FILES = re.compile(r"\b(?:phone|iphone|ipad|whatsapp|chats?|contacts?|yourself|your|you|tabs?|pipelines?|routines?|reminders?|settings|memory|clips?|recordings?|windows?|calendar|e-?mails?|inbox|playlists?|bit|little|seconds?|minutes?|game|save|keys?|wallet|car|truck|video|song|plan|claim|argument|point|passwords?)\b")
_OWN, _COPIES = re.compile(r"\b(?:my|folder|ias?)\b"), re.compile(r"\b(?:backups?|second cop(?:y|ies))\b")
_COMPUTER = re.compile(r"(?:my |the |this )?(?:whole |entire )?(?:pc|computer|laptop|mac(?:book)?|hard drive|c drive|system|windows)")


@dataclass(frozen=True)
class Request:
    action: str            # add, now, drop, off, on, place, check, list, back, missing or computer
    name: str = ""         # "" for all that is kept
    place: str = ""
    until: datetime | None = None
    ias: bool = False      # all of the IAs, by that word
    sure: bool = True      # it surely speaks of backups and files. Otherwise only a file that is really there counts
    it: bool = False       # "back it up": what was just found or spoken of


def _named(m, *names) -> str:
    return next((m[n] for n in names if m[n]), "").strip()


def understand(text: str, now: datetime) -> Request | None:
    t = " ".join(plain(text).casefold().replace("’", "'").strip(" .?!,").split())
    t = re.sub(r"\bback-up", "backup", re.sub(r"\bi\.? ?a\.?('?s)?(?=\W|$)", lambda m: "ias" if m[1] else "ia", t))
    t = re.sub(r"^back (it|this|that|them|these) up\b", r"back up \1", t)
    if len(t.split()) > 24:
        return None
    if _OFF.fullmatch(t):
        return Request("off")
    if _ON.fullmatch(t):
        return Request("on")
    if _MISSING.fullmatch(t):
        return Request("missing")
    if _LIST.fullmatch(t):
        return Request("list")
    if m := _NOW.fullmatch(t):
        return Request("now", place=m["place"] or "")
    if m := _PLACE.fullmatch(t):
        return Request("place", place=m["place"] or m["place2"])
    for action, rx, names in (("drop", _DROP, ("name", "name2", "name3")), ("check", _CHECK, ("name", "name2", "name3", "name4", "name5", "name6")), ("add", _ADD, ("name", "name2")), ("back", _BACK, ("name",)),
                              ("back", _LOST, ("name", "name2", "name3", "name4"))):
        m = rx.fullmatch(t)
        if not m:
            continue
        name = _named(m, *names)
        if not name:
            return Request("off") if action == "drop" else None
        if action == "check" and re.fullmatch(r"(?:my |the |your )?(?:last )?backups?", name):
            return Request("list")
        if _COMPUTER.fullmatch(name):
            return Request("computer") if action in ("add", "check") else None
        if _NOT_FILES.search(name) and not _FILE.search(name):
            return None
        # "back up a step", "is the sink backed up", "get my essay from my USB stick"
        sure = rx is not _LOST if action == "drop" else bool(_FILE.search(name) or _OWN.search(name)) if action in ("add", "check") else bool(rx is _BACK and _COPIES.search(t))
        place = (m.groupdict().get("place") or "") if action == "add" else ""
        if _IAS.fullmatch(name):
            return Request("missing" if action == "back" else action, place=place, ias=True, sure=sure)
        if re.fullmatch(_ALL, name):
            return Request({"add": "now", "drop": "off", "check": "list", "back": "missing"}[action], place=place)
        until = None
        if action == "back" and (date := files._dates(re.sub(r"(?<=\w)'s\b(?= version)", "", name), now)):
            name, until = " ".join(date[3].split()), date[1]
            name = re.sub(r"\bversion(?: of)?\b|\b(?:from|of)$", "", name).strip()
        if _IT.fullmatch(name) or name in ("them", "these"):
            return Request(action, place=place, until=until, it=True, sure=sure)
        return Request(action, name, place, until, sure=sure)
    return None
