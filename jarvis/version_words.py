"""Requests about a saved copy, not about when a file was downloaded or Jarvis's own version."""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from . import files
from .actions.runner import plain
from .version_store import Item

_KEEP = re.compile(r"(?:start )?(keep|save|stop keeping|stop saving|delete|forget|remove) (?:all )?(?:the |my )?(?:old(?:er)? |saved |past )?versions (?:of|for) (.+)")
_LIST = re.compile(r"what (?:files |folders |files and folders )?(?:are you keeping|do you keep|are you saving) versions of|(?:show me|list) (?:the )?(?:files |folders )?you keep versions of")
_SHOW = re.compile(r"(?:show(?: me)?|open|pull up|let me see) (.+)|how did (.+?) look(?: like)?(.*)|what did (.+?) look like(.*)")
_DIFF = re.compile(r"(?:what(?:'s| has)? changed|what did i change)(?: (?:in|to|on) (.+?))?(?: (?:since|from) (.+))?|(?:show me )?(?:the )?changes (?:in|to) (.+)")
_BACK = re.compile(r"(?:bring|put) (.+) back|(?:bring back|restore) (.+)")
_FILE = re.compile(r"\b(?:ia|internal assessment|essay|draft|report|assignment|document|file|workbook|paper|notes|slides|presentation|spreadsheet|budget|pdf|word|powerpoint|excel|markdown|docx?|txt|md|xlsx?|pptx?)\b")
_IT = re.compile(r"(?:(?:the|this|that|my) )?(?:it|this|that|one|file|document|draft|copy|version|same one)")
_VERSION = re.compile(r"^(?:a |an |the |my |that )?(?:(?:last|saved|old|older|latest|previous|earlier) )?version(?: of| for)?\b")
_PREVIOUS = re.compile(r"(?:the )?(?:version|one) before (?:this|that|it)(?: one)?|(?:the )?(?:previous|earlier) version")
_HAD_OPEN = re.compile(r"\bi (?:was|had|(?:have )?(?:read|opened|looked at|saw))\b")  # by when it was open, not how it was then (had_open.py)
_FOLDER = re.compile(r"(?:everything|(?:all )?(?:the |my )?files) (?:in|under|inside) (.+)")


@dataclass(frozen=True)
class Request:
    action: str
    name: str = ""
    until: datetime | None = None
    when: str = ""
    previous: bool = False
    folder: bool = False
    original: bool = False


def understand(text, now, titles=()):
    t = " ".join(plain(text).casefold().replace("’", "'").strip(" .?!,").split())
    if _LIST.fullmatch(t):
        return Request("list")
    if m := _KEEP.fullmatch(t):
        action = "stop" if m[1].startswith("stop") else "keep" if m[1] in ("keep", "save") else "delete"
        name = m[2]
        folder = _FOLDER.fullmatch(name)
        return Request(action, folder[1] if folder else name, folder=bool(folder or name.endswith(" folder")))
    if m := re.fullmatch(r"(?:show me|list|what are) (?:all )?(?:the |my )?(?:saved |old )?versions of (.+)", t):
        return Request("history", m[1])
    original = t.endswith((" where it was", " to its original folder", " where it used to be"))
    t = re.sub(r" (?:where it (?:used to be|was)|to its original folder)$", "", t)
    if _PREVIOUS.fullmatch(t):
        return Request("show", previous=True)
    if m := _BACK.fullmatch(t):
        action, name = "restore", m[1] or m[2]
    elif m := _DIFF.fullmatch(t):
        action, name = "diff", m[1] or m[3] or ""
        if m[2]:
            name += " from " + m[2]
    elif m := _SHOW.fullmatch(t):
        action, name = "show", m[1] or "".join(g or "" for g in m.groups()[1:])
        if _HAD_OPEN.search(name) or files._ELSEWHERE.search(name) or files._DID.search(name) or re.search(r"\b(?:download|downloads|your version|jarvis)\b", name):
            return None
    else:
        return None
    identified = action == "diff" or _FILE.search(name) or "version" in name or action == "restore" and _IT.fullmatch(name)
    if not identified and not titles:
        return None
    name = re.sub(r"\bsince ", "from ", name)
    name = re.sub(r"^(?=(?:" + "|".join(files._DAYS) + r")'s\b)", "from ", name)
    date = files._dates(name, now)
    if not date and action != "restore" and not re.search(r"\b(?:version|draft before)\b", name):
        return None
    if date:
        name = " ".join(date[3].split())
    previous = bool(_PREVIOUS.fullmatch(name) or re.search(r"\b(?:previous|earlier) version\b", name))
    name = "" if _PREVIOUS.fullmatch(name) else _VERSION.sub("", name).strip()
    name = re.sub(r"^(?:of|for) | (?:from|on|as of)$", "", name).strip()
    if not identified and re.sub(r"^(?:my|the) ", "", name) not in titles:
        return None
    return Request(action, "" if _IT.fullmatch(name) else name, date[1] if date else None,
                   date[2] if date else "", previous, original=original)


@dataclass(frozen=True)
class Match:
    path: Path
    item: Item | None = None
    original: Path | None = None
    detail: str = ""

    def label(self):
        at = self.original or self.path
        return f"{at.name} in {self.detail or at.parent.name}"


def matching(name, options, now, folder=False):
    """Rank as Files does, without merging identical names or favouring the newest one."""
    if not name or _IT.fullmatch(name):
        return options
    bare = re.sub(r"^(?:my|the|this|that) ", "", name)
    if folder:
        bare = bare.removesuffix(" folder")
    want = files.parse(bare, now, told=True)
    ranked = []
    for option in options:
        path = option.original or option.path
        f = files.File(str(path), 0, 0, folder)
        if bare in (f.name.casefold(), f.stem.casefold()):
            rank = 10
        elif not want or not want.words or not all(w in f.within for w in want.place):
            continue
        elif want.ext and want.ext != f.ext or want.kind in files.TYPES and f.ext not in files.TYPES[want.kind]:
            continue
        else:
            rank = files.score(want, f)
        if rank:
            ranked.append((rank, option))
    top = max((n for n, _ in ranked), default=0)
    return [m for n, m in ranked if n >= top - .1]


def pick(text, options):
    t = plain(text).casefold().strip(".!? ")
    m = re.fullmatch(r"(?:(?:the|number|option) )?(first|second|third|fourth|fifth|one|two|three|four|five|last|\d{1,3})(?: one)?", t)
    if m:
        word = m[1]
        order = "first second third fourth fifth one two three four five".split()
        n = int(word) if word.isdigit() else len(options) if word == "last" else order.index(word) % 5 + 1
        return options[n - 1] if 1 <= n <= len(options) else None
    words = set(files.words_in(t)) - {"the", "one", "in", "1", "folder", "from", "my"}
    hits = [o for o in options if words and words <= set(files.words_in(o.label()))]
    return hits[0] if len(hits) == 1 else None
