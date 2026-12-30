"""A web page as numbered lines, prices, tables and star ratings included, and how to have the browser itself mark some of them. For ask_page.py.

aloud_text.page_parts leaves out what isn't worth hearing. This keeps what is worth comparing: a line for each run of words on the page.

Marking is the browser's own "link to highlight": an address that ends in #:~:text=some%20words scrolls to those words and marks them, in Chrome,
Edge, Brave, Safari and Firefox. As only what comes after the # changes, the page isn't loaded again, and the browser keeps that part from the site.
It keeps what it marked until the page is loaded again, whatever the address says next. It marks the first place where the words stand, so words that also come earlier are given with what stands beside them, or not marked at all.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from urllib.parse import quote

from .aloud_text import Node

MARK = ":~:"          # where the browser's part of an address starts
LONG = 160            # characters of a line that are named whole. Of a longer one its start and end are
MOST_TEXT = 60_000    # characters of a page a model gets
MOST_LINE = 600

_LEFT_OUT = {"navigation", "banner", "contentinfo", "menu", "menubar", "menuitem", "toolbar", "search", "tooltip", "tablist"}  # around the page rather than on it: a model isn't shown these
_NEVER = {"edit", "combobox", "scrollbar", "slider", "progressbar"}  # what is typed in a box is the user's, and not part of the page
_IN_A_LINE = {"text", "link", "strong", "emphasis", "code", "mark", "subscript", "superscript", "inline", "time", "math"}
_BULLET = re.compile(r"\s*(?:[•◦▪‣■○●–-]|\(?(?:\d{1,3}|[a-z])[.)])\s*")
_HIDDEN = re.compile("[\u00ad\u200b-\u200f\u202a-\u202e\u2060-\u2069\ufeff\U000e0000-\U000e007f]")  # letters nobody sees, which could carry a message past the user


def flat(text: str) -> str:
    return re.sub(r"\s+", " ", _HIDDEN.sub("", text)).strip()


@dataclass
class PageLine:
    text: str
    head: bool = False
    shown: bool = True                                # a model is shown it
    pieces: list[str] = field(default_factory=list)   # the runs of words it is made of, as they stand on the page. None: it is a picture's description, which can't be marked
    joined: bool = True                               # those runs stand together with nothing left out between them, as far as can be told
    rest: str = field(default="", repr=False)        # past MOST_LINE, for readers that work through the whole chapter


def page_lines(page: Node) -> list[PageLine]:
    """Every line of a page, in order."""
    out: list[PageLine] = []

    def pieces(n: Node) -> list[tuple[str, bool]]:
        if n.role in _NEVER:
            return []
        if n.inside:
            got = [p for c in n.inside for p in pieces(c)]
            if got:
                return got
        return [(n.name, n.role == "text")] if n.name.strip() else []

    def put(got: list[tuple[str, bool]], head: bool, shown: bool):
        whole = "".join(t for t, _ in got)
        apart = "".join(t + (" " if t[-1:].isalnum() and after[:1].isalnum() else "") for (t, _), (after, _) in zip(got, [*got[1:], ("", True)]))  # "Battery" and "18 hours" in two boxes
        text = flat(apart)
        if text:
            runs = [flat(t) for t, real in got if real and flat(t)] if all(real for _, real in got) else []
            out.append(PageLine(text[:MOST_LINE], head, shown, runs, whole == apart, rest=text[MOST_LINE:]))

    def walk(n: Node, shown: bool):
        if n.role in _NEVER:
            return
        shown = shown and n.role not in _LEFT_OUT
        if n.role == "heading" or not n.inside:
            put(pieces(n), n.role == "heading", shown)
            return
        row: list[tuple[str, bool]] = []
        inside = n.inside
        if n.role == "listitem" and len(inside) > 1 and inside[0].role == "text" and _BULLET.fullmatch(inside[0].name):
            inside = inside[1:]  # the dot or number the browser draws, which isn't in the page's words
        for c in inside:
            if c.role in _IN_A_LINE and not _blocks(c):
                row += pieces(c)
            else:
                put(row, False, shown)
                row = []
                walk(c, shown)
        put(row, False, shown)
    walk(page, True)
    return out


def _blocks(n: Node) -> bool:
    """Whether a link, as around a whole product, holds more than words in a line."""
    return any(c.role not in _IN_A_LINE or _blocks(c) for c in n.inside)


def as_parts(page: Node) -> list[tuple]:
    """For FrontText.shape: (place, text, whether it is a heading, the line)."""
    return [("", x.text, x.head, x) for x in page_lines(page)]


def numbered(lines: list[PageLine], most: int = MOST_TEXT) -> tuple[str, bool]:
    """(the page for a model, whether the end of it is left out)."""
    out, size = [], 0
    for n, x in enumerate(lines):
        if not x.shown:
            continue
        row = f"[{n}] {'# ' if x.head else ''}{re.sub(r'={4,}', '===', x.text)}"
        size += len(row) + 1
        if size > most:
            return "\n".join(out), True
        out.append(row)
    return "\n".join(out), False


# ---------- marking ----------
def _has(text: str, words: str) -> bool:
    """Whether the browser would find `words` in `text`: whole words, capitals or not."""
    return bool(re.search(rf"(?<!\w){re.escape(words.lower())}(?!\w)", text.lower()))


def _safe(words: str) -> str:
    return quote(words, safe="").replace("-", "%2D")


def _named(words: str) -> str:
    if len(words) <= LONG:
        return _safe(words)
    w = words.split(" ")
    return f"{_safe(' '.join(w[:6]))},{_safe(' '.join(w[-6:]))}" if len(w) >= 14 else _safe(words)


def mark(lines: list[PageLine], n: int) -> str:
    """What marks line n and no other: the part after "text=". "" if it can't be told from an earlier one."""
    line = lines[n]
    if not line.pieces:
        return ""
    first = lambda words: not any(_has(x.text, words) for x in lines[:n])
    if len(line.pieces) > 1:  # they may stand in boxes of their own, across which only a start and an end can be given
        a, b = line.pieces[0], line.pieces[-1]
        if first(a) and not any(_has(p, b) for p in line.pieces[:-1]):
            return f"{_safe(a)},{_safe(b)}"
        longest = max(line.pieces, key=len)
        if len(longest) >= 8 and first(longest):
            return _named(longest)
        if not line.joined:
            return ""
    words = line.pieces[0] if len(line.pieces) == 1 else line.text
    if first(words):
        return _named(words)
    beside = [i for i, x in enumerate(lines) if x.pieces]
    at = beside.index(n)
    before, after = (lines[beside[i]].pieces if 0 <= i < len(beside) else [] for i in (at - 1, at + 1))
    alike = [i for i in beside[:at] if _has(lines[i].text, words)]
    left = lambda i: lines[beside[beside.index(i) - 1]].pieces[-1:] if beside.index(i) else []
    right = lambda i: lines[beside[beside.index(i) + 1]].pieces[:1]
    if before and all(left(i) != before[-1:] for i in alike):
        return f"{_safe(before[-1])}-,{_safe(words)}"
    if after and all(right(i) != after[:1] for i in alike):
        return f"{_safe(words)},-{_safe(after[0])}"
    if before and after and all((left(i), right(i)) != (before[-1:], after[:1]) for i in alike):
        return f"{_safe(before[-1])}-,{_safe(words)},-{_safe(after[0])}"
    return ""


def bare(url: str) -> str:
    """An address without what marks words in it."""
    url = url.partition(MARK)[0]
    return url[:-1] if url.endswith("#") else url


def marked(url: str, marks: list[str]) -> str:
    """The address of the same page with those marked. The browser goes to the first."""
    url = bare(url)
    return url + ("" if "#" in url else "#") + MARK + "&".join(f"text={m}" for m in marks)

