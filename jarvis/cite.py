""" "Cite this page": a reference for the web page in front, on the clipboard, in MLA, APA, Harvard or Chicago.

The page's address comes from the browser. The page is then loaded once more, as anyone could without signing in (page_look.py), and what it
tells search engines and libraries gives the author, date, site and journal. No model is asked, so nothing in a reference is ever made up:
what the page doesn't say is left out, and he says which parts those are. If the site won't let him look, there is still a reference from
the title and the address.

"Now in APA" does the same page again, and "use APA from now on" is kept in workspace/.jarvis_citations.json.
"""
from __future__ import annotations

import html
import json
import re
import threading
import time
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urljoin, urlsplit, urlunsplit

from .actions.pc import ActionError
from .page_look import _BLOCKED, _SIGN_IN, Looker, Trouble, _kinds, _Page, _things
from .personality import normalize

STYLES = {"mla": "MLA", "apa": "APA", "harvard": "Harvard", "chicago": "Chicago"}
WAIT = 7.0          # seconds for the page. After that its title and address will have to do
AGAIN = 15 * 60     # how long "now in APA" is about the page just done
MONTHS = "January February March April May June July August September October November December".split()

# ---------- what is asked ----------
_LEAD = re.compile(r"^(?:(?:please|ok|okay|so|and|now|can you|could you|would you|will you|i need you to|jarvis|quickly) )+")
_TAIL = re.compile(r"(?: (?:please|for me|now|jarvis|sir|thanks|thank you|properly))+$")
_STYLE = r"(?P<{}>mla|m l a|apa|a p a|harvard|chicago)(?: (?:style|format|referencing|7|7th(?: edition)?|9|9th(?: edition)?))*"
_IN = rf"(?: (?:in|as|using|with|into) (?:an? )?{_STYLE.format('s')}(?: (?:citation|reference))?)?"
_THING = (r"(?:this|the)(?: (?:web ?)?(?:page|site|website|article|source|link|paper|journal|video|url|tab))?(?: (?:i'm|i am) (?:on|reading|looking at))?|(?:this|the) (?:web ?)?page in front(?: of me)?|"
          r"(?:the|this|that) (?P<copied>(?:link|url|address|page) (?:that )?(?:i|i've|i have)(?: just)? copied|copied (?:link|url|address))|it")
_KIND = r"(?:citation|reference|bibliography entry|works cited entry|references? entry)"
_CITE = (
    re.compile(rf"(?:cite|reference) (?:{_THING}){_IN}"),
    re.compile(rf"(?:make|give|get|write|create|do|generate|copy|i need|i want)(?: me)? (?:a|an|the)(?: {_STYLE.format('s2')})? {_KIND}(?: (?:for|of|to|from) (?:{_THING}))?{_IN}"),
    re.compile(rf"(?:how (?:do|would|should|can) i|what's the right way to) (?:cite|reference) (?:{_THING}){_IN}"),
)
_NOW_IN = re.compile(rf"(?:(?:and|what about|how about|also|again|same|the same|make it|make that|change it|change that|do it|do that|cite it|try|put it|put that|give it to me)(?: again)? )?(?:in|to|into)? ?{_STYLE.format('s')}(?: (?:instead|too|as well))?")
_FROM_NOW_ON = (
    re.compile(rf"(?:always )?(?:use|cite in|cite (?:everything|things|pages|my sources) in|do (?:my )?(?:citations|references) in|switch to) {_STYLE.format('s')}(?: (?:for|in) (?:my |all my |the )?(?:citations|references|citing|referencing))?(?P<on> (?:from now on|by default|always|every time))?"),
    re.compile(rf"(?:set )?my (?:citation|referencing|reference) style(?: is|'s| to)? {_STYLE.format('s')}(?P<on>)"),
)
_WHICH = re.compile(r"(?:which|what) (?:citation|referencing|reference) style (?:do you use|are you using|is it|am i using|do i use)|what(?:'s| is) my (?:citation|referencing|reference) style")


@dataclass
class Source:
    """What is known of a page. Nothing here is a guess."""
    url: str
    title: str = ""
    authors: list[tuple[str, str]] = field(default_factory=list)  # (first names, surname), or ("", whole name) for an organisation
    site: str = ""
    when: tuple[int, int, int] | None = None                      # (year, month, day), with 0 for what isn't known
    journal: str = ""
    volume: str = ""
    issue: str = ""
    pages: str = ""
    doi: str = ""
    read: bool = False                                            # whether the page itself was read


# ---------- names, dates and addresses ----------
_BEFORE = {"de", "van", "von", "der", "den", "bin", "ibn", "al", "el", "della", "di", "da", "la", "le", "du", "dos", "abu", "ter"}
_AFTER = re.compile(r"(?:jr|sr|ii|iii|iv)\.?", re.I)
_GROUP = re.compile(r"\b(?:staff|editors?|editorial|team|news(?:room)?|contributors?|foundation|organi[sz]ation|institute|university|ministry|department|agency|association|society|council|committee|"
                    r"bank|press|inc|ltd|llc|group|company|centre|center|office|bureau|service|network|media|museum|library|college|school|union|commission|fund|board|authority|the|of|for|and)\b|[&.]\w{2,3}$|\d", re.I)
_NOBODY = re.compile(r"(?:admin(?:istrator)?|user|author|guest|anonymous|unknown|none|null|undefined|root|webmaster|editor|staff|by)\W*", re.I)


def _flat(said) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[\x00-\x1f\u200b-\u200f\u202a-\u202e\ue000-\uf8ff]", " ", html.unescape(str(said or "")))).strip()


def name(said: str, group: bool = False) -> tuple[str, str] | None:
    """("Mary Jane", "Smith") from "Mary Jane Smith" or "Smith, Mary Jane". ("", "World Bank") for an organisation."""
    said = re.sub(r"^(?:by|written by|posted by)\s+", "", _flat(said), flags=re.I).strip(" ,;|")
    if not said or len(said) > 90 or "@" in said or "://" in said or _NOBODY.fullmatch(said):
        return None
    if group:
        return "", said
    if said.count(",") == 1:
        last, first = (x.strip() for x in said.split(","))
        if last and first and not _AFTER.fullmatch(first):
            return first, last
    if _GROUP.search(said):
        return "", said
    words = said.replace(",", "").split()
    if len(words) == 1 or len(words) > 6:
        return "", said
    end = words.pop() if _AFTER.fullmatch(words[-1]) and len(words) > 2 else ""
    at = next((i for i, w in enumerate(words) if i and w.lower() in _BEFORE), len(words) - 1)
    return " ".join(words[:at]), " ".join([*words[at:], *([end] if end else [])])


def names(said: str) -> list[tuple[str, str]]:
    """Everyone in "Ann Lee, Omar Haddad and Sara Khoury"."""
    said = _flat(said)
    if said.count(",") == 1 and not re.search(r" (?:and|&) |;", said) and any(len(x.split()) == 1 for x in said.split(",")):
        return [n for n in [name(said)] if n]  # "Smith, John"
    parts = re.split(r"\s*;\s*|\s*,?\s+(?:and|&)\s+", said) if re.search(r";| (?:and|&) ", said) and not re.search(r"\b(?:of|for|the)\b", said, re.I) else [said]
    if ";" not in said:
        parts = [x for p in parts for x in (re.split(r"\s*,\s*", p) if not _GROUP.search(p) else [p])]
    return [n for n in map(name, parts) if n]


def day(said) -> tuple[int, int, int] | None:
    """The date in "2024-05-03T10:00:00Z", "2024/5", "3 May 2024", "May 3, 2024" or "2024". Not one that can be read two ways: "03/05/2024" is only 2024."""
    said = _flat(said)
    m = re.match(r"(\d{4})(?:[-/.](\d{1,2})(?:[-/.](\d{1,2}))?)?(?!\d)", said) or re.match(r"(\d{4})(\d\d)(\d\d)(?!\d)", said)
    if m:
        got = int(m[1]), int(m[2] or 0), int(m[3] or 0)
    else:
        month = next((i for i, x in enumerate(MONTHS, 1) if re.search(rf"\b{x[:3]}(?:{x[3:]}|t)?\b", said, re.I)), 0)
        year, number = re.search(r"\b(1[5-9]\d\d|20\d\d)\b", said), re.search(r"\b([0-3]?\d)(?:st|nd|rd|th)?\b(?!:)", said)
        if not year:
            return None
        got = int(year[1]), month, int(number[1]) if number and month else 0
    y, mo, d = got
    try:
        date(y, mo or 1, d or 1)
    except ValueError:
        got = y, 0, 0
    return got if 1500 <= y <= date.today().year + 1 else None


_TRACKING = re.compile(r"utm_\w+|fbclid|gclid|dclid|msclkid|igshid|mc_[ce]id|_ga|_gl|ref_src|ref_url|cmpid|srsltid|si|feature|pp", re.I)


def clean(url: str) -> str:
    """The address without what only follows the reader about."""
    u = urlsplit(url.strip())
    asked = [(k, v) for k, v in parse_qsl(u.query, keep_blank_values=True) if not _TRACKING.fullmatch(k)]
    query = u.query if len(asked) == len(parse_qsl(u.query, keep_blank_values=True)) else urlencode(asked)
    return urlunsplit((u.scheme, u.netloc, u.path, query, "" if ":~:" in u.fragment or not re.match(r"[!/]", u.fragment) else u.fragment))


def host(url: str) -> str:
    return (urlsplit(url).hostname or "").removeprefix("www.")


# ---------- what the page says of itself ----------
class _Told(_Page):
    """The page's own description, with every author and not only the first."""

    def __init__(self):
        super().__init__()
        self.all: dict[str, list[str]] = {}
        self.canonical = ""

    def handle_starttag(self, tag, attrs):
        a = {k: v or "" for k, v in attrs}
        if tag in ("meta", "link"):
            for key in {(a.get("property") or a.get("name") or "").lower(), "item:" + a.get("itemprop", "").lower()} - {"", "item:"}:
                self.all.setdefault(key, []).append(a.get("content", ""))
        if tag == "link" and a.get("rel", "").lower() == "canonical":
            self.canonical = a.get("href", "")
        super().handle_starttag(tag, attrs)

    def first(self, *keys: str) -> str:
        return next((x for k in keys for v in self.all.get(k, ()) if (x := _flat(v))), "")


_WRITTEN = {"Article", "NewsArticle", "BlogPosting", "ScholarlyArticle", "Report", "TechArticle", "MedicalScholarlyArticle", "AnalysisNewsArticle", "OpinionNewsArticle", "ReportageNewsArticle",
            "ReviewNewsArticle", "BackgroundNewsArticle", "WebPage", "AboutPage", "VideoObject", "LearningResource", "Review", "Recipe", "CreativeWork"}


def _whose(said, named: dict) -> list[tuple[str, str]]:
    """The people in a schema.org author: a name, a thing with a name, or a list of those."""
    out = []
    for x in said if isinstance(said, list) else [said]:
        if isinstance(x, dict):
            x = named.get(str(x.get("@id")), x) if len(x) <= 2 and x.get("@id") else x
            kinds, called = _kinds(x), x.get("name")
            called = called if isinstance(called, list) else [called]
            out += [n for c in called if isinstance(c, str) for n in ([name(c, group=True)] if "Organization" in "".join(kinds) else names(c)) if n]
        elif isinstance(x, str):
            out += names(x)
    return out


def _title_of(said: str, site: str, url: str) -> str:
    """A title without the site's name on either end."""
    parts = re.split(r"(\s+[|–—·»-]\s+|\s*:: ?)", _flat(said))
    same = lambda x: re.sub(r"\W", "", x.lower())
    own = {same(site), same(host(url)), same(host(url).split(".")[0])} - {""}
    if len(parts) > 2 and same(parts[-1]) in own:
        parts = parts[:-2]
    elif len(parts) > 2 and same(parts[0]) in own:
        parts = parts[2:]
    return "".join(parts).strip()[:300]


def described(page: str, url: str, shown: str = "") -> Source | None:
    """What the page's source says. None if what came back isn't the page (a robot check, or a sign-in). shown: its title in the browser."""
    p = _Told()
    p.feed(page)
    p.close()
    if _BLOCKED.search(_flat(p.title)) or (sum(map(len, p.lines)) < 3000 and (p.password or _BLOCKED.search(" ".join(p.lines)[:1500]))):
        return None
    things = []
    for block in p.data:
        try:
            things += _things(json.loads(re.sub(r"[\x00-\x1f]", " ", block.strip().removeprefix("<!--").removesuffix("-->"))))
        except (ValueError, RecursionError):
            pass
    named = {str(d["@id"]): d for d in things if d.get("@id") and len(d) > 2}
    written = [d for d in things if _kinds(d) & _WRITTEN]
    main = max(written, key=lambda d: (bool(d.get("author")) + bool(d.get("datePublished")), not _kinds(d) & {"WebPage", "CreativeWork"}), default={})
    s = Source(url, read=True)
    if p.canonical:
        try:
            better = urljoin(url, p.canonical)
            if host(better) == host(url) and len(urlsplit(better).path) > 1:
                s.url = clean(better)
        except ValueError:
            pass
    publisher = main.get("publisher")
    publisher = named.get(str(publisher.get("@id")), publisher) if isinstance(publisher, dict) else {}
    s.journal = p.first("citation_journal_title", "prism.publicationname")
    s.site = s.journal or p.first("og:site_name", "application-name") or _flat(publisher.get("name") if isinstance(publisher.get("name"), str) else "")
    s.title = _title_of(p.first("citation_title") or p.first("og:title") or _flat(main.get("headline") if isinstance(main.get("headline"), str) else "") or p.first("dc.title", "dcterms.title") or p.title or shown, s.site, url)
    s.authors = [n for a in p.all.get("citation_author", ()) for n in ([name(a)] if a.count(",") <= 1 else names(a)) if n] or _whose(main.get("author"), named) or \
        [n for key in ("author", "article:author", "dc.creator", "dcterms.creator", "parsely-author", "sailthru.author", "byl") for a in p.all.get(key, ()) for n in names(a)]
    s.when = next((d for x in (p.first("citation_publication_date", "citation_date", "citation_online_date", "prism.publicationdate"), main.get("datePublished"), p.first(
        "article:published_time", "og:article:published_time", "item:datepublished", "item:uploaddate", "dc.date", "dcterms.date", "dcterms.issued", "dc.date.issued", "parsely-pub-date", "sailthru.date", "pubdate", "date"))
        if isinstance(x, str) and (d := day(x))), None)
    if host(url) == "youtube.com" and not s.authors:  # the channel
        s.authors = [("", x) for x in p.all.get("item:name", ())[-1:] if x and x != s.title]
    if host(url).endswith("wikipedia.org"):  # it has no one author, and its first date is the day the article was begun
        s.authors, s.when, s.site = [], day(main.get("dateModified")), "Wikipedia"
        s.title = re.sub(r" [-–—] Wikipedia.*$", "", s.title)
    s.authors = list(dict.fromkeys(s.authors))
    s.volume, s.issue = p.first("citation_volume", "prism.volume"), p.first("citation_issue", "prism.number")
    first, last = p.first("citation_firstpage", "prism.startingpage"), p.first("citation_lastpage", "prism.endingpage")
    s.pages = f"{first}–{last}" if first and last and first != last else first
    doi = re.search(r"10\.\d{4,9}/[^\s\"<>]+", p.first("citation_doi", "prism.doi", "dc.identifier"))
    s.doi = doi[0] if doi else ""
    return s


# ---------- writing it ----------
# Text in *stars* is in italics: in the card as it stands, on the clipboard through `rich`.
def _safe(said: str) -> str:
    return said.replace("*", "")


def _stop(said: str) -> str:
    return said if re.search(r"[.?!][”’*]*$", said) else said + "."


def _initials(first: str) -> str:
    return " ".join("-".join(f"{p[0].upper()}." for p in w.split("-") if p) for w in first.replace(".", ". ").split() if w.strip("."))


def _and(items: list[str], last: str) -> str:
    return items[0] if len(items) == 1 else f"{', '.join(items[:-1])}{last}{items[-1]}"


def _on(when, style: str) -> str:
    y, m, d = when
    month = MONTHS[m - 1] if m else ""
    if style == "mla":
        month = month if len(month) <= 4 else "Sept." if m == 9 else f"{month[:3]}."
        return " ".join(str(x) for x in (d or "", month, y) if x)
    return f"{month} {d}, {y}" if d else f"{month} {y}".strip()


def _quoted(title: str, end: str = ".") -> str:
    """The title in quotation marks, with the full stop inside. One quoted in it changes to single ones."""
    title = re.sub(r"[“\"]([^”\"]*)[”\"]", r"‘\1’", title)
    return f"“{title if title[-1:] in '?!' else title.rstrip('.') + end}”"


def write(s: Source, style: str, today: date) -> tuple[str, str]:
    """(the reference, how it goes in the text). Italics are in *stars*."""
    title, site, journal = _safe(s.title) or host(s.url), _safe(s.site) or host(s.url), _safe(s.journal)
    people = [(_safe(f), _safe(l)) for f, l in s.authors]
    bare = lambda x: re.sub(r"\W", "", x.lower())
    itself = len(people) == 1 and not people[0][0] and bare(people[0][1]) == bare(site)  # the site is its own author
    short = " ".join(re.split(r"[:–—?]", title)[0].split()[:4]).rstrip(",.") or title
    link = f"https://doi.org/{s.doi}" if s.doi else s.url.replace("*", "%2A")
    seen, year = f"{today.day} {MONTHS[today.month - 1]} {today.year}", str(s.when[0]) if s.when else ""
    last = [l for _, l in people]
    turned = lambda p: f"{p[1]}, {p[0]}" if p[0] else p[1]
    straight = lambda p: f"{p[0]} {p[1]}".strip()
    if style == "mla":
        by = [] if itself else people
        who = "" if not by else turned(by[0]) if len(by) == 1 else f"{turned(by[0])}, and {straight(by[1])}" if len(by) == 2 else f"{turned(by[0])}, et al."
        bits = [f"*{journal or site}*"]
        if journal:
            bits += [f"vol. {s.volume}"] * bool(s.volume) + [f"no. {s.issue}"] * bool(s.issue)
        if s.when:
            bits.append(_on(s.when, style))
        if journal and s.pages:
            bits.append(f"{'pp' if '–' in s.pages else 'p'}. {s.pages}")
        bits.append(link if s.doi else re.sub(r"^https?://", "", link))
        looked = "" if s.doi else f" Accessed {_on((today.year, today.month, today.day), style)}."
        text = f"{_stop(who) + ' ' if who else ''}{_quoted(title)} {_stop(', '.join(bits))}{looked}"
        inside = f"({last[0] if len(by) == 1 else f'{last[0]} and {last[1]}' if len(by) == 2 else f'{last[0]} et al.'})" if by else f"({_quoted(short, '')})"
        return text, inside
    if style == "apa":
        by = [f"{l}, {_initials(f)}" if f else l for f, l in people]
        who = "" if not by else _and(by, ", & " if len(by) > 1 else "") if len(by) <= 20 else f"{', '.join(by[:19])}, . . . {by[-1]}"
        y, m, d = s.when or (0, 0, 0)
        on = "n.d." if not s.when else str(y) if journal or not m else f"{y}, {MONTHS[m - 1]}{f' {d}' if d else ''}"
        where = f"*{journal}*" + (f", *{s.volume}*" if s.volume else "") + (f"({s.issue})" if s.issue else "") + (f", {s.pages}" if s.pages else "") if journal else "" if itself else site
        name_ = title if journal else f"*{title}*"
        from_ = "" if s.when else f"Retrieved {MONTHS[today.month - 1]} {today.day}, {today.year}, from "
        text = " ".join(x for x in (_stop(who) if who else "", *((f"({on}).", _stop(name_)) if who else (_stop(name_), f"({on}).")), _stop(where) if where else "", from_ + link) if x)
        inside = f"({last[0] if len(last) == 1 else f'{last[0]} & {last[1]}' if len(last) == 2 else f'{last[0]} et al.'}, {year or 'n.d.'})" if last else f"({_quoted(short, ',')[:-1]}” {year or 'n.d.'})"
        return text, inside
    if style == "harvard":
        by = [f"{l}, {_initials(f).replace(' ', '')}" if f else l for f, l in people]
        who = "" if not by else _and(by, " and ") if len(by) <= 3 else f"{by[0]} *et al.*"
        on = f"({year or 'no date'})"
        if journal:
            where = f"*{journal}*" + (f", {s.volume}" if s.volume else "") + (f"({s.issue})" if s.issue else "") + (f", {'pp' if '–' in s.pages else 'p'}. {s.pages}" if s.pages else "")
            head = f"{who} {on} ‘{title}’, {where}." if who else f"‘{title}’ {on} {where}."
        else:
            head = f"{who} {on} {_stop(f'*{title}*')}" if who else f"*{title}* {on}."
        text = f"{head} Available at: {link} (Accessed: {seen})."
        inside = f"({_and(last, ' and ') if len(last) <= 3 else f'{last[0]} et al.'}, {year or 'no date'})" if last else f"(*{title}*, {year or 'no date'})"
        return text, inside
    by = [turned(p) if i == 0 else straight(p) for i, p in enumerate(people)]
    who = "" if not by else _and(by, ", and ") if len(by) <= 6 else f"{', '.join(by[:3])}, et al."
    if journal:
        where = f"*{journal}*" + (f" {s.volume}" if s.volume else "") + (f", no. {s.issue}" if s.issue else "") + (f" ({year})" if year else "") + (f": {s.pages}" if s.pages else "")
    else:
        seen = f"Accessed {MONTHS[today.month - 1]} {today.day}, {today.year}"
        where = ", ".join([site] * (not itself) + [_on(s.when, style)]) if s.when else seen if itself else f"{_stop(site)} {seen}"
    return f"{_stop(who) + ' ' if who else ''}{_quoted(title)} {_stop(where)} {link}.", ""


def plain(text: str) -> str:
    return text.replace("*", "")


def rich(text: str) -> str:
    """The same as HTML, so that a paste into Word keeps the italics."""
    return re.sub(r"\*([^*]+)\*", r"<i>\1</i>", html.escape(text, quote=False))


# ---------- doing it ----------
class Citer:
    def __init__(self, front, copied=lambda: "", put=None, looker: Looker | None = None, *, style: str = "mla", file: Path | None = None, user: str = "sir", today=date.today, clock=time.monotonic,
                 wait: float = WAIT):
        """front() gives (address, title) of the page being looked at, or None. put(plain, html) puts a reference on the clipboard, or raises ActionError."""
        self.front, self.copied, self.put, self.looker = front, copied, put, looker or Looker()
        self.file, self.user, self.today, self.clock, self.wait = file, user, today, clock, wait
        self.style = style if style in STYLES else "mla"
        self.told = False           # whether the user has heard which style is used, and how to change it
        self.card: dict | None = None
        self._last: tuple[float, Source] | None = None
        try:
            kept = json.loads(file.read_text(encoding="utf-8")) if file else {}
            self.style, self.told = kept["style"] if kept.get("style") in STYLES else self.style, bool(kept.get("told"))
        except (OSError, ValueError, AttributeError):
            pass

    def _keep(self):
        if self.file:
            try:
                self.file.parent.mkdir(parents=True, exist_ok=True)
                self.file.write_text(json.dumps({"style": self.style, "told": self.told}), encoding="utf-8")
            except OSError as e:
                print(f"[citations] not saved: {e}")

    def handle(self, text: str) -> str | None:
        """What to say if `text` asks for a reference, else None."""
        self.card = None
        t = _TAIL.sub("", _LEAD.sub("", normalize(text.replace("’", "'"))))
        for rx in _CITE:
            m = rx.fullmatch(t)
            if m:
                g = m.groupdict()
                return self._cite(_style(g.get("s") or g.get("s2")), bool(g.get("copied")))
        lately = self._last and self.clock() - self._last[0] < AGAIN
        for rx in _FROM_NOW_ON:
            m = rx.fullmatch(t)
            if m and (m["on"] is not None or re.search(r"\b(?:citations?|references?|citing|referencing|cite)\b", t)):
                self.style, self.told = _style(m["s"]), True
                self._keep()
                return f"{STYLES[self.style]} from now on, {self.user}."
        if _WHICH.fullmatch(t):
            return f"{STYLES[self.style]}, {self.user}. Say use APA for my citations, or any other, to change it."
        m = _NOW_IN.fullmatch(t) if lately else None
        return self._give(self._last[1], _style(m["s"])) if m else None

    def _cite(self, style: str, copied: bool) -> str:
        if copied:
            try:
                found = re.search(r"https?://[^\s<>\"]+", self.copied() or "")
            except (ActionError, OSError):
                found = None
            page = (found[0], "") if found else None
        else:
            try:
                page = self.front()
            except ActionError as e:  # macOS has to be told to allow it, say
                return str(e)
            except Exception as e:  # the window closed as it was looked at
                print(f"[citations] {e.__class__.__name__}: {e}")
                page = None
        if not page:
            return f"There's no link on your clipboard, {self.user}." if copied else f"I can't see a web page to cite, {self.user}. Bring it to the front, or copy its link and say cite the link I copied."
        return self._give(self.look(*page), style)

    def look(self, url: str, shown: str = "", *, allowed=None) -> Source:
        """A caller that supplies a privacy check gets no fallback reference for a private page."""
        blocked = threading.Event()
        url = clean(url)
        bare = Source(url, _title_of(shown, "", url))
        got: list[Source] = []

        def work():
            try:
                def check(address):
                    if allowed and not allowed(address):
                        raise Trouble("private")
                    return self.looker._may(address)

                check(url)
                at, kind, page = self.looker._get(url, check)
                if allowed and not allowed(at):
                    raise Trouble("private")
                if allowed and _SIGN_IN.search(urlsplit(at).path):
                    raise Trouble("sign_in")
                moved = _SIGN_IN.search(urlsplit(at).path) or len(urlsplit(url).path) > 1 and urlsplit(at).path in ("", "/")
                found = described(page, url, shown) if "html" in kind and not moved else None
                if found:
                    got.append(found)
            except Trouble as e:
                if allowed and e.why in ("private", "sign_in"):
                    blocked.set()
                    return
                print(f"[citations] {host(url)}: {e.why}")
            except Exception as e:  # a page that breaks the reading of it
                print(f"[citations] {host(url)}: {e.__class__.__name__}")
        t = threading.Thread(target=work, name="cite", daemon=True)
        t.start()
        t.join(self.wait)
        if blocked.is_set() or (allowed and t.is_alive()):
            raise Trouble("private")
        return got[0] if got else bare

    def _give(self, s: Source, style: str = "") -> str:
        style = style or self.style
        self._last = self.clock(), s
        text, inside = write(s, style, self.today())
        missing = [w for w, there in (("author", s.authors), ("date", s.when), ("title", s.title)) if not there]
        self.card = {"title": f"{STYLES[style]} reference", "text": "\n\n".join([
            text, *([f"**In your text:** {inside}"] if inside else []),
            *([f"**Not on the page:** {' or '.join(missing)}" if s.read else "**Only from its title and address.** The page wouldn't let me read the rest."] if missing else []),
            *(["APA wants the title in sentence case: capitals only for its first word and names."] if style == "apa" and _capitals(s.title) else [])])}
        where = "is on your display"
        try:
            if self.put:
                self.put(plain(text), rich(text))
                where = "is on your clipboard"
        except (ActionError, OSError) as e:
            print(f"[citations] the clipboard: {e}")
        said = f"The {STYLES[style]} reference for {host(s.url)} {where}, {self.user}."
        if not s.read:
            said += " The site didn't let me read the page, so it only has the title and address. Add the author and date if you can see them."
        elif missing:
            said += f" The page doesn't give {'an' if missing[0] == 'author' else 'a'} {' or '.join(missing)}, so have a look for {'them' if len(missing) > 1 else 'one'}."
        if not self.told and style == self.style:
            self.told = True
            self._keep()
            said += f" I use {STYLES[style]} unless you say otherwise."
        return said


def _style(said: str | None) -> str:
    return (said or "").replace(" ", "")


def _capitals(title: str) -> bool:
    words = [w for w in re.findall(r"[^\W\d_][\w'’]*", title)[1:] if len(w) > 3]
    return len(words) > 2 and sum(w[0].isupper() for w in words) > len(words) * 0.7


def make_citer(cfg, brain, keep: bool = True) -> Citer | None:
    """From `citations:` in config.yaml (on when it's missing)."""
    c = cfg.raw.get("citations") or {}
    if not c.get("enabled", True):
        return None
    desk = lambda: getattr(getattr(brain, "selection", None), "desk", None)

    def put(text, html_):
        d = desk()
        if d is None:
            raise ActionError("There is no clipboard here.")
        from .copied import changing
        with changing(d):
            getattr(d, "put_rich", lambda t, h: d.put_on_clipboard(t))(text, html_)
    return Citer(lambda: brain._page_in_front() if brain.actions else None, lambda: desk().copied() if desk() else "", put, style=str(c.get("style", "mla")).lower(),
                 file=cfg.path(cfg.codex.get("workspace", "./workspace")) / ".jarvis_citations.json" if keep else None, user=cfg.raw.get("user_name", "sir"))
