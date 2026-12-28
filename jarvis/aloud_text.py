"""Turning a page, PDF, note or document into lines worth hearing.

What the eye skips has to go before it is read out: page numbers, the header repeated on every page, links,
"[12]", dotted lines of a contents page, the list of references at the end. Words cut in two at the end of a
line are put together again, and lines of a PDF become sentences. Nothing here needs a model or Windows.
"""
from __future__ import annotations

import re
import statistics
from collections import Counter
from typing import NamedTuple

LONGEST = 240  # characters said in one go: the place is kept by line, and "go back" goes by them

# Emoji, with what makes one of several (a skin tone, a family, a flag, a number in a box). Not ♯ and ♭, which music has.
_PICTURE = "[\u231a\u231b\u23e9-\u23fa\u25b6\u25c0\u2600-\u266c\u2670-\u27bf\u2934\u2935\u2b05-\u2b55\U0001f000-\U0001faff]"
_JOINED = "\ufe0e\ufe0f\u200d\u20e3\U000e0020-\U000e007f"
_EMOJI = re.compile(f" ?{_PICTURE}(?:{_PICTURE}|[ {_JOINED}])*")
_EMOJI_LAST = re.compile(rf"\s*{_PICTURE}(?:{_PICTURE}|[\s{_JOINED}])*(?=[.,;:!?)]|$)")  # nothing comes after it


def no_emoji(text: str) -> str:
    """text without its emoji, as a voice would say their names."""
    return re.sub("[\ufe0e\ufe0f\u20e3]", "", _EMOJI.sub(" ", _EMOJI_LAST.sub("", text)))


class Line(NamedTuple):
    text: str     # a sentence, as shown
    para: int     # which paragraph it is in
    place: str    # the page, slide or heading it is under
    head: bool    # it is a heading itself
    who: str = ""        # whose line it is, in an episode of two (podcast.py)
    rest: float = 0.0    # seconds of silence after it, to think in


class Part(NamedTuple):
    place: str
    text: str
    head: bool = False


# ---------- lines into paragraphs ----------
_BULLET = re.compile(r"^\s*(?:[-*•▪◦●‣–]|\(?(?:\d{1,2}|[a-z]|[ivx]{1,4})[.)])\s+")
_ENDS = re.compile(r"[.!?:;…][\"'”’)\]]*$")
_CUT = re.compile(r"(?:[\x02\ufffe\u00ad]|(?<=[a-z])[-\u2010])$")
_TITLE = re.compile(r"(?:\d+(?:\.\d+)*[.)]?\s+)?[A-Z]")
_PAGE_NUMBER = re.compile(r"\W*(?:(?:page|pg\.?|p\.)\s*)?(?:\d{1,4}|[ivxl]{1,6})(?:\s*(?:of|/|\|)\s*\d{1,4})?\W*", re.I)


def unwrap(text: str) -> list[str]:
    """Paragraphs of a text whose lines were broken to fit a page. A new one starts after a blank or short line."""
    lines = [re.sub(r"[ \t\f\xa0]+", " ", x).strip() for x in text.replace("\r\n", "\n").replace("\r", "\n").split("\n")]
    lengths = sorted(len(x) for x in lines if x)
    width = lengths[int(len(lengths) * 0.8)] if lengths else 0
    wrapped = width >= 45 and len(lengths) > 2
    out: list[str] = []
    before = ""  # the line before, "" at the start of a paragraph
    for x in lines:
        if not x:
            before = ""
            continue
        goes_on = bool(before) and not _BULLET.match(x) and (
            bool(_CUT.search(before)) or (x[0].islower() and not _ENDS.search(before)) or (wrapped and len(before) >= 0.7 * width))
        if goes_on:
            out[-1] = _CUT.sub("", out[-1]) + x if _CUT.search(before) and x[0].islower() else f"{out[-1]} {x}"
        else:
            out.append(x)
        before = x
    return out


def _bare(line: str) -> str:
    """A line with its numbers taken out, to tell a header that only changes its page number."""
    return re.sub(r"\d+", "#", re.sub(r"\s+", " ", line).strip().lower())


def _without_margins(pages: list[Part]) -> list[Part]:
    """Pages without what is printed at the top or bottom of many of them, or their numbers."""
    split = [p.text.replace("\r\n", "\n").replace("\r", "\n").strip().split("\n") for p in pages]
    printed = [[x for x in lines if x.strip()] for lines in split]
    edges = Counter(b for lines in printed for b in {_bare(x) for x in lines[:2] + lines[-2:]})
    often = {b for b, n in edges.items() if n >= 3 and n >= 0.3 * len(pages)}
    out = []
    for p, lines in zip(pages, split):
        for end in (0, -1):
            for _ in range(6):
                if lines and (not lines[end].strip() or _bare(lines[end]) in often or _PAGE_NUMBER.fullmatch(lines[end])):
                    lines.pop(end)
        out.append(Part(p.place, "\n".join(lines)))
    return out


def _from_pages(pages: list[Part]) -> list[Part]:
    out: list[Part] = []
    for p in _without_margins(pages):
        for n, para in enumerate(unwrap(p.text)):
            last = out[-1] if out else None
            if n == 0 and last and last.place != p.place and not _ENDS.search(last.text) and (para[0].islower() or _CUT.search(last.text)):
                joined = _CUT.sub("", last.text) + para if _CUT.search(last.text) else f"{last.text} {para}"
                out[-1] = last._replace(text=joined)  # a sentence that runs over the page
                continue
            short = len(para) < 70 and len(para.split()) <= 9 and not _ENDS.search(para) and bool(_TITLE.match(para))
            out.append(Part(p.place, para, short))
    # A heading has a paragraph under it. A short line followed by another is a list.
    return [p._replace(head=p.head and n + 1 < len(out) and (len(out[n + 1].text) >= 70 or bool(re.match(r"\d", out[n + 1].text)) or bool(_LAST.fullmatch(p.text)))) for n, p in enumerate(out)]


def _from_markdown(parts: list[Part]) -> list[Part]:
    out, head = [], None
    for p in parts:
        if p.place and p.place != head:
            out.append(Part(p.place, p.place, True))
        head = p.place
        text = re.sub(r"%%.*?%%|<!--.*?-->", "", p.text, flags=re.DOTALL)
        text = re.sub(r"^```.*?^```[ \t]*$", "\n\nThere's some code here, which I'll skip.\n\n", text, flags=re.DOTALL | re.MULTILINE)
        text = re.sub(r"(?:^[ \t>]*\|.*\n?){2,}", "\n\nThere's a table here, which I'll leave to your eyes.\n\n", text, flags=re.MULTILINE)
        text = re.sub(r"^[ \t]*(?:>[ \t]*)+(?:\[![\w-]+\][+-]?[ \t]*)?", "", text, flags=re.MULTILINE)  # quotes and call-outs
        text = re.sub(r"\$\$(.+?)\$\$", lambda m: f"${' '.join(m[1].split())}$", text, flags=re.DOTALL)
        for block in re.split(r"\n\s*\n", text):
            rows: list[str] = []
            for row in block.split("\n"):
                if rows and row.strip() and not _BULLET.match(row):
                    rows[-1] += f" {row.strip()}"
                elif row.strip():
                    rows.append(row.strip())
            out += [Part(p.place, r) for r in rows]
    return out


# ---------- what isn't worth hearing ----------
_MATHS = {"alpha": "alpha", "times": "×", "div": "÷", "cdot": "×", "pm": "±", "leq": "≤", "le": "≤", "geq": "≥", "ge": "≥", "neq": "≠", "ne": "≠",
          "approx": "≈", "infty": "infinity", "rightarrow": "→", "to": "→", "Rightarrow": "→", "degree": "°", "circ": "°", "ldots": "...", "dots": "...",
          "partial": "partial", "sum": "the sum of", "int": "the integral of", "quad": " ", "left": "", "right": "", "displaystyle": ""}


def tex(s: str) -> str:
    """A formula in LaTeX, roughly as it would be written on a line."""
    s = re.sub(r"\\(?:text|mathrm|mathbf|mathit|ce|operatorname|vec|hat|bar|overline)\s*\{([^{}]*)\}", r"\1", s)
    for _ in range(4):  # from the inside out
        s = re.sub(r"\\[dt]?frac\s*\{([^{}]*)\}\s*\{([^{}]*)\}", lambda m: f" {_group(m[1])} over {_group(m[2])} ", s)
        s = re.sub(r"\\sqrt\s*\{([^{}]*)\}", r"√(\1)", s)
        s = re.sub(r"\^\s*\{([^{}]*)\}", r"^\1", re.sub(r"_\s*\{([^{}]*)\}", r" \1", s))
    s = re.sub(r"\\([A-Za-z]+)", lambda m: f" {_MATHS.get(m[1], m[1])} ", s)
    return re.sub(r"\s+", " ", re.sub(r"\\[,;:! ]|[{}$\\]", " ", s).replace("_", " ")).strip()


def _group(s: str) -> str:
    s = s.strip()
    return f"({s})" if re.search(r"\s[-+]\s|\w[-+]\w", s) else s


def tidy(text: str, markdown: bool = False) -> str:
    """A paragraph without links, footnote marks and the like. "" if nothing worth reading is left."""
    if markdown:
        text = re.sub(r"\$([^$\n]+)\$", lambda m: tex(m[1]), text)
        text = re.sub(r"!\[\[[^\]]*\]\]|!\[[^\]]*\]\([^)]*\)", "", text)
        text = re.sub(r"\[\[(?:[^\]|]*\|)?([^\]]*)\]\]", r"\1", text)
        text = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", text)
        text = re.sub(r"^\s*(?:#+|[-*+]|\d+[.)])\s+(?:\[[ xX]\]\s+)?", "", text)
        text = re.sub(r"<[a-zA-Z/][^>]*>", " ", text)
        text = re.sub(r"==([^=]+)==|~~([^~]+)~~|`([^`]*)`", lambda m: m[1] or m[3] or "", text)
        text = re.sub(r"\*{1,3}([^*\n]+)\*{1,3}", r"\1", text)
        text = re.sub(r"(?<!\w)_{1,3}([^_\n]+)_{1,3}(?!\w)", r"\1", text)
        text = re.sub(r"(?:^|(?<=\s))#[A-Za-z][\w/-]*|\s\^[\w-]+$", "", text)
    text = re.sub(r"\[\^[^\]]*\]|\[(?:edit|citation needed|note \d+|\d{1,3}(?:\s*[,–-]\s*\d{1,3})*)\]", "", text, flags=re.I)
    text = re.sub(r"[(<\[]?\b(?:https?://|www\.)[^\s>)\]]+[)>\]]?|\bdoi:\s*\S+", "", text, flags=re.I)
    text = re.sub(r"/(?=[^/\s]*[^\x00-\x7f])[^/\s]{2,30}/", "", text)  # how a word is pronounced
    text = re.sub(r"\(\s*[,;]?\s*\)", "", text)
    text = re.sub(r"[\x00-\x08\x0b-\x1f\u00ad\u200b-\u200f\ufeff\ufffe\ufffd\ue000-\uf8ff\U0001F000-\U0001FAFF]", "", text)
    text = re.sub(r"^\s*[•▪◦●‣]\s*", "", text)
    text = re.sub(r"\s+([.,;:!?)])", r"\1", re.sub(r"\s+", " ", text)).strip()
    if not re.search(r"[^\W\d_]", text) and not re.search(r"\d\s*[-+×÷=<>≤≥/]\s*\d", text):
        return ""  # a page number, a line of dashes
    if re.search(r"(?:\.\s?){5,}\s*\d*$|_{5,}", text) or re.match(r"(?:©|copyright\b|\(c\) \d{4}|isbn\b|all rights reserved|table of contents$)", text, re.I):
        return ""
    return text


_LAST = re.compile(r"(?:\d+[.)]?\s*)?(?:references?(?: list)?|bibliography|works? cited|citations|external links|see also|further reading|sources|footnotes|"
                   r"related(?: \w+)*|recommended(?: \w+)*|more from .*|you (?:may|might) also like.*|read (?:more|next)|comments?(?: \(\d+\))?|share this.*)\W*", re.I)


def _without_references(parts: list[Part], paged: bool) -> list[Part]:
    """Up to the list of references. After it, only an appendix, or on a page or in a note the next section."""
    out, skipping = [], False
    for n, p in enumerate(parts):
        if p.head:
            if _LAST.fullmatch(p.text.strip()) and (not paged or n > 0.5 * len(parts)):
                skipping = True
                continue
            if skipping:
                skipping = paged and not re.match(r"appendi(?:x|ces)\b", p.text, re.I)
        if not skipping:
            out.append(p)
    return out


# ---------- sentences ----------
_SHORT_FORM = re.compile(r"(?:^|[\s(\"“])(?:(?:Dr|Mr|Mrs|Ms|Prof|St|Sr|Jr|vs|v|e\.g|i\.e|cf|al|approx|c|ca|[Ff]igs?|[Ee]qs?|[Nn]os?|pp?|[Cc]h|[Vv]ols?|[Ss]ec|Mt|Gen|Col|"
                         r"Jan|Feb|Mar|Apr|Aug|Sept?|Oct|Nov|Dec)|[A-Z](?:\.[A-Z])*)\.$")


def sentences(text: str, *, whole=False) -> list[str]:
    pieces = re.split(r"(?<=[.!?…])\s+(?=[\"'“‘(\[]*[^\W_a-z])|(?<=[.!?…][\"'”’)\]])\s+(?=[\"'“‘(\[]*[^\W_a-z])", text.strip())
    joined: list[str] = []
    for p in pieces:
        if joined and re.fullmatch(r"\(?(?:\d{1,3}(?:\.\d+)*|[a-zA-Z]|[ivx]+)[.)]", joined[0]) and len(joined) == 1:
            joined[-1] += f" {p}"  # "3. The market"
        elif joined and _SHORT_FORM.search(joined[-1]):
            joined[-1] += f" {p}"
        else:
            joined.append(p)
    if whole:  # a quotation for the display mustn't be shortened to fit a breath
        return [s for s in joined if s]
    out = []
    for s in joined:
        while len(s) > LONGEST:
            cut = max((s.rfind(mark, 60, LONGEST - 20) + 1 for mark in ("; ", ": ", " – ", " — ", ", ")), default=0) or s.rfind(" ", 60, LONGEST) + 1 or LONGEST
            out.append(s[:cut].strip())
            s = s[cut:].strip()
        if s:
            out.append(s)
    return out


def lines_of(parts, kind: str) -> list[Line]:
    """parts: (place, text) or (place, text, whether it is a heading). kind: pdf, note, slides, page, document or text."""
    parts = [Part(*p) for p in parts]
    paged = kind == "pdf"
    if paged:
        parts = _from_pages(parts)
    elif kind == "note":
        parts = _from_markdown(parts)
    elif kind == "text":
        parts = [Part(p.place, t, p.head) for p in parts for t in ([p.text] if p.head else unwrap(p.text))]
    else:  # each line is a paragraph
        parts = [Part(p.place, t, p.head) for p in parts for t in re.split(r"[\r\n\v]+", p.text) if t.strip()]
    out, para = [], 0
    for p in _without_references(parts, paged):
        text = tidy(p.text, markdown=kind == "note")
        if not text:
            continue
        out += [Line(s, para, p.place, p.head) for s in ([text] if p.head and len(text) <= LONGEST else sentences(text))]
        para += 1
    return out


# ---------- how it is said ----------
_SAY = {"²": " squared", "³": " cubed", "√": " the square root of ", "≤": " is at most ", "≥": " is at least ", "≠": " is not equal to ", "≈": " is about ", "±": " plus or minus ",
        "×": " times ", "÷": " divided by ", "→": " to ", "⇒": " so ", "∞": " infinity ", "Δ": " delta ", "∆": " delta ", "π": " pi ", "θ": " theta ", "λ": " lambda ",
        "μ": " mu ", "α": " alpha ", "β": " beta ", "γ": " gamma ", "σ": " sigma ", "ω": " omega ", "Ω": " ohms ", "ρ": " rho ", "∑": " the sum of ", "∫": " the integral of ",
        "°C": " degrees Celsius", "°F": " degrees Fahrenheit", "°": " degrees", "&": " and ", "•": ", ", "|": ", ",
        **{a: b for a, b in zip("₀₁₂₃₄₅₆₇₈₉", "0123456789")}}
_SAID = re.compile("|".join(map(re.escape, sorted(_SAY, key=len, reverse=True))))


def pronounce(text: str) -> str:
    """The line for the voice, with its symbols in words."""
    t = _SAID.sub(lambda m: _SAY[m[0]], text)
    t = re.sub(r"\^\(?2\)?(?!\d)", " squared", t)
    t = re.sub(r"\^\(?3\)?(?!\d)", " cubed", t)
    t = re.sub(r"\^\(?([-−]?[\w.]+)\)?", r" to the power of \1", t)
    t = re.sub(r"\s=\s|(?<=\w)=(?=[\w-])", " equals ", t)
    t = re.sub(r"(?<=\s)\+(?=\s)", "plus", t)
    t = re.sub(r"\be\.g\.,?", "for example,", t)
    t = re.sub(r"\bi\.e\.,?", "that is,", t)
    t = re.sub(r"\s+", " ", t).strip()
    return t if _ENDS.search(t) or t.endswith(",") else f"{t}."


def seconds(lines, pace: float = 1.0) -> float:
    """How long they take to say, at the usual speed of 1.15 times `pace`."""
    return sum(len(x.text) / 15.5 / pace + 0.25 + x.rest for x in lines)


def english(lines) -> bool:
    """Whether it is in letters the voice can read."""
    letters = [c for x in lines[:200] for c in x.text if c.isalpha()]
    return not letters or sum(c < "\u0250" for c in letters) >= len(letters) / 2


# ---------- a web page, from what Windows' accessibility tools see of it ----------
class Node:
    """An element of a page: its role ("text", "link", "heading", "paragraph", "navigation" ...), its words and what is in it."""
    __slots__ = ("role", "name", "inside")

    def __init__(self, role: str, name: str = "", inside=()):
        self.role, self.name, self.inside = role, name, list(inside)


_NOT_READ = {"navigation", "banner", "contentinfo", "complementary", "search", "form", "button", "menu", "menubar", "menuitem", "toolbar", "tablist", "tab", "tooltip", "dialog",
             "alertdialog", "alert", "status", "image", "img", "edit", "combobox", "checkbox", "slider", "progressbar", "scrollbar", "table", "grid", "tree", "doc-endnotes",
             "doc-bibliography", "radio", "switch", "note", "figure"}
_IN_A_LINE = {"text", "link", "strong", "emphasis", "code", "mark", "subscript", "superscript", "inline", "time", "math"}


def _words(n: Node) -> str:
    if n.role in _NOT_READ:
        return ""
    if n.role == "text" or not n.inside:
        return n.name
    return "".join(map(_words, n.inside)) or (n.name if n.role in ("link", "heading") else "")


def _linked(n: Node) -> int:
    return len(_words(n)) if n.role == "link" else 0 if n.role in _NOT_READ else sum(map(_linked, n.inside))


def _reading_part(page: Node) -> Node:
    """The article on the page, or its main part, if the page says which that is and it holds most of the text."""
    found: list[Node] = []

    def look(n: Node):
        for c in n.inside:
            if c.role in ("main", "article"):
                found.append(c)
            if c.role not in _NOT_READ:
                look(c)
    look(page)
    whole = len(_words(page)) or 1
    size = {id(n): len(_words(n)) for n in found}
    mains = [n for n in found if n.role == "main" and size[id(n)] > 0.3 * whole]
    root = max(mains, key=lambda n: size[id(n)]) if mains else page
    articles = [n for n in found if n.role == "article" and size[id(n)] > 0.5 * (size.get(id(root)) or whole)]
    return max(articles, key=lambda n: size[id(n)]) if articles else root


def page_parts(page: Node) -> list[Part]:
    """What there is to read on a page, in order, with its headings."""
    out: list[Part] = []
    place = [""]

    def put(nodes: list[Node], least: int = 25):
        text = re.sub(r"\s+", " ", "".join(map(_words, nodes))).strip()
        if not text:
            return
        if sum(map(_linked, nodes)) > 0.6 * len(text) and len(text) < 200:
            return  # a menu, "related stories", a tag
        if len(text) < least and not _ENDS.search(text):
            return  # "5 min read", "Share", a label
        out.append(Part(place[0], text))

    def walk(n: Node):
        if n.role in _NOT_READ:
            return
        if n.role == "heading":
            text = re.sub(r"\s+", " ", _words(n)).strip()
            if text:
                place[0] = re.sub(r"\s*\[edit\]$", "", text)
                out.append(Part(place[0], text, True))
            return
        if n.role in ("paragraph", "listitem", "blockquote") and not any(c.role in ("list", "paragraph", "heading") for c in n.inside):
            put([n], 25 if n.role == "paragraph" else 3)
            return
        row: list[Node] = []  # words side by side make a paragraph, whatever holds them
        for c in n.inside:
            if c.role in _IN_A_LINE:
                row.append(c)
            else:
                put(row)
                row = []
                walk(c)
        put(row)
    walk(_reading_part(page))
    # Headings with nothing under them headed something left out.
    return [p for p, after in zip(out, [*out[1:], None]) if not p.head or (after is not None and not (after.head and _LAST.fullmatch(p.text)))]
