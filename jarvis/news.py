"""Headlines for the newspaper (paper.py), straight from the feeds that newspapers publish for anyone to read.

No model has a hand in it: a headline, its summary, who published it and when are printed as they came, or left out. A story
with no link, no publisher or no time isn't used, and neither is an old one. What a feed says is only ever text.
"""
from __future__ import annotations

import html
import re
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime

BBC = "https://feeds.bbci.co.uk/news/{}/rss.xml"
SECTIONS = {  # what can be named in config.yaml: heading, publisher, feed
    "world": ("World", "BBC News", BBC.format("world")),
    "middle east": ("Middle East", "BBC News", BBC.format("world/middle_east")),
    "technology": ("Technology", "BBC News", BBC.format("technology")),
    "science": ("Science", "BBC News", BBC.format("science_and_environment")),
    "business": ("Business", "BBC News", BBC.format("business")),
    "football": ("Football", "BBC Sport", "https://feeds.bbci.co.uk/sport/football/rss.xml"),
}
HOME = {"JO": ("Jordan", "Jordan News", "https://www.jordannews.jo/rss")}  # by the country the user is in
ABOUT = "https://news.google.com/rss/search?"  # finds what any publisher wrote on a topic, and names the publisher
OLDEST = timedelta(hours=36)
WAIT = 8.0
BIGGEST = 3_000_000
LONGEST = 260  # of a summary; past it, whole sentences are kept


@dataclass(frozen=True)
class Story:
    title: str
    source: str
    link: str
    at: datetime         # here, with no time zone, like every other time in Jarvis
    summary: str = ""


def _words(text: str | None) -> str:
    """The plain words of something that may have HTML in it."""
    text = html.unescape(re.sub(r"<[^>]*>", " ", html.unescape(text or "")))
    return re.sub(r"\s+", " ", re.sub(r"[\x00-\x1f\x7f]", " ", text)).strip()


def _shorter(text: str) -> str:
    """Whole sentences of it, as published. "" if not even the first fits: half a sentence can say the opposite."""
    if len(text) <= LONGEST:
        return text
    kept = ""
    for sentence in re.split(r"(?<=[.!?])\s+", text):
        if len(kept) + len(sentence) >= LONGEST:
            break
        kept = f"{kept} {sentence}".strip()
    return kept


def read(feed: bytes, publisher: str = "", now: datetime | None = None) -> list[Story]:
    """The stories in an RSS feed, in its own order. publisher: whose feed it is; "" when each story names its own."""
    if b"<!ENTITY" in feed:  # no real feed has them, and they can be made to fill the memory
        raise ValueError("a feed with entities")
    now, found = now or datetime.now(), []
    for item in ET.fromstring(feed).iter("item"):
        title, link = _words(item.findtext("title")), (item.findtext("link") or "").strip()
        source = publisher or _words(item.findtext("source"))
        summary = _words(item.findtext("description")) if publisher else ""  # a search's is only the headline again
        if not publisher and source:
            title = title.removesuffix(f" - {source}").strip()
        try:
            at = parsedate_to_datetime(item.findtext("pubDate") or "")
        except (TypeError, ValueError):
            continue
        at = (at if at.tzinfo else at.replace(tzinfo=timezone.utc)).astimezone().replace(tzinfo=None)
        if not title or not source or not re.fullmatch(r"https?://[^\s\"'<>]+", link) or not now - OLDEST <= at <= now + timedelta(hours=1):
            continue
        found.append(Story(title, source, link, at, "" if summary.lower() == title.lower() else _shorter(summary)))
    return found


def _get(url: str) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": "jarvis-voice"})
    until = time.monotonic() + WAIT
    with urllib.request.urlopen(request, timeout=WAIT) as r:
        got = b""
        while piece := r.read(65536):
            got += piece
            if len(got) > BIGGEST or time.monotonic() > until:
                raise ValueError("the feed is too big or too slow")
    return got


def _search(topic: str) -> str:
    where = {"hl": "ar", "gl": "EG", "ceid": "EG:ar"} if re.search(r"[\u0600-\u06ff]", topic) else {"hl": "en-US", "gl": "US", "ceid": "US:en"}
    return ABOUT + urllib.parse.urlencode({"q": f"{topic} when:1d", **where})


def _same(a: str, b: str) -> bool:
    """Whether two headlines tell the same story."""
    a, b = ({w for w in re.findall(r"\w+", t.lower()) if len(w) > 3} for t in (a, b))
    return bool(a and b) and len(a & b) / min(len(a), len(b)) > 0.6


def gather(sections=("home", "world", "technology"), topics=(), country: str = "", feeds: dict | None = None, now: datetime | None = None,
           get=_get, most: int = 8) -> tuple[list[tuple[str, list[Story]]], list[str]]:
    """([(heading, its stories)], the headings that couldn't be read). What the user follows comes first. sections: names from
    SECTIONS, or "home" for the country they are in. feeds: more of them, by name. All are looked up at once."""
    wanted = [(t, "", _search(t)) for t in topics]
    for name in sections:
        section = HOME.get(country.upper()) if name.lower() == "home" else SECTIONS.get(name.lower())
        if section:
            wanted.append(section)
    wanted += [(str(name), str(name), str(url)) for name, url in (feeds or {}).items()]

    def look(one):
        heading, publisher, url = one
        try:
            return read(get(url), publisher, now)
        except Exception as e:  # one paper being down mustn't cost the others
            print(f"[news] {heading}: {e.__class__.__name__}: {e}")
            return None
    if not wanted:
        return [], []
    with ThreadPoolExecutor(len(wanted)) as pool:
        got = list(pool.map(look, wanted))
    out, seen = [], []
    for (heading, _, _), stories in zip(wanted, got):
        kept = []
        for s in stories or ():
            if len(kept) < most and not any(_same(s.title, t) for t in seen):
                seen.append(s.title)
                kept.append(s)
        if kept:
            out.append((heading, kept))
    return out, [heading for (heading, _, _), stories in zip(wanted, got) if stories is None]
