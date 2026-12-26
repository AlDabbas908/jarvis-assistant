"""The links in an email's HTML: the words shown, and where each really goes. Nothing in it is run or fetched."""
from __future__ import annotations

import re
from html.parser import HTMLParser
from urllib.parse import urljoin

MOST = 200


class _Links(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.found: list[tuple[str, str]] = []
        self._to, self._words, self._base = "", "", ""

    def _whole(self, to: str | None) -> str:
        """The whole address, also of one that leaves out http or the site, or ""."""
        to = re.sub(r"[\t\r\n]", "", to or "").strip()  # as browsers do
        try:
            to = urljoin(self._base, to) if self._base else to
        except ValueError:
            return ""
        return f"https:{to}" if to.startswith("//") else to if re.match(r"https?:", to, re.I) else ""

    def _done(self):
        if self._to:
            self.found.append((re.sub(r"\s+", " ", self._words).strip()[:300], self._to))
        self._to, self._words = "", ""

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "base" and not self._base:
            self._base = self._whole(a.get("href"))
        elif tag in ("a", "area"):
            self._done()
            self._to = self._whole(a.get("href"))
        elif tag == "form" and (to := self._whole(a.get("action"))):
            self.found.append(("", to))

    def handle_endtag(self, tag):
        if tag == "a":
            self._done()

    def handle_data(self, data):
        if self._to:
            self._words += data


def links(page: str) -> list[tuple[str, str]]:
    it = _Links()
    it.feed(page[:2_000_000])
    it._done()
    return list(dict.fromkeys(it.found))[:MOST]
