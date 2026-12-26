"""Group ordinary tabs locally. Only exact, keepable addresses can match, and a repeat always has a named copy to keep."""
from __future__ import annotations

import re
from collections import Counter, defaultdict
from dataclasses import dataclass
from urllib.parse import unquote, urlsplit

from .actions.windows import is_display
from .whats_open import VIDEO, _NOT_KEPT, _NOT_KEPT_HOST

_SECRET = re.compile(r"[?&#](?:api[_-]?key|client_secret|samlresponse|x-(?:amz|goog)-(?:credential|signature|security-token))=", re.I)
_BUSY = re.compile(r"\b(?:forms?|surveys?|drafts?|compose|unsaved|editing|edit|uploads?|check[ -]?out|basket|cart|calls?|meetings?|join|conferences?|recording|presenting|sharing|new message|reply)\b", re.I)
_BUSY_HOST = re.compile(r"(?:^|\.)(?:docs|sheets|slides|drive|forms|onedrive|meet|teams|mail|outlook|webmail|zoom|office|officeapps|sharepoint|microsoft365|cloud\.microsoft)(?:\.|$)", re.I)
_GROUPS = (
    ("Mail and chat", r"mail|inbox|outlook|chat|slack|teams|discord|whatsapp"),
    ("Shopping", r"shop(?:ping)?|store|amazon|ebay|etsy|cart|basket|buy|price|sale"),
    ("School", r"school|classroom|homework|lesson|revision|physics|chemistry|maths?|biology|toddle(?:app)?|assignment|lecture|course|university"),
    ("Videos", r"videos?|watch|films?|youtube|netflix|vimeo|twitch"),
)


def address(url):
    """Never guess a scheme for matching. Refuse credentials, hidden separators and the same private addresses as WhatsOpen."""
    if not isinstance(url, str) or not re.fullmatch(r"https?://[^\s\\]+", url) or any(ord(c) < 32 or ord(c) == 127 for c in url):
        return ""
    try:
        parts = urlsplit(url)
        host = parts.hostname
        decoded = unquote(url)
        if not host or parts.netloc.startswith("[") or "@" in parts.netloc or "%" in parts.netloc or _NOT_KEPT_HOST.search(host):
            return ""
        if _NOT_KEPT.search(decoded) or _SECRET.search(decoded):
            return ""
        parts.port  # reject a malformed port
    except ValueError:
        return ""
    return url


def sensitive_title(title):
    return bool(_NOT_KEPT.search(title) or any(not address(u) for u in re.findall(r"https?://[^\s]+", title)))


@dataclass(frozen=True)
class Tab:
    browser: str
    window: int
    slot: int                    # one-based within this window
    identity: str                # browser tab ID or accessibility runtime ID
    title: str
    url: str = ""
    front: bool = True           # selected in its window
    pinned: bool | None = None
    audible: bool | None = None

    @property
    def site(self):
        return (urlsplit(address(self.url)).hostname or "").removeprefix("www.")

    @property
    def group(self):
        words = self.site + " " + self.title.casefold()
        return next((name for name, pattern in _GROUPS if re.search(r"\b(?:" + pattern + r")\b", words)),
                    "Videos" if VIDEO.search(self.site) else "Work on " + self.site if self.site else "Other tabs")

    @property
    def closable(self):
        return (bool(address(self.url) and self.identity and self.title) and not is_display(self.title) and self.front is False
                and self.pinned is False and self.audible is False and not _BUSY_HOST.search(self.site)
                and not _BUSY.search(unquote(self.url) + " " + self.title) and not sensitive_title(self.title))


def settled(tab):
    """Whether nothing is lost if this tab goes with its window and is opened again by its address. A site for writing or calls never is."""
    return (bool(address(tab.url)) and tab.pinned is not True and tab.audible is not True and not _BUSY_HOST.search(tab.site)
            and not _BUSY.search(unquote(tab.url) + " " + tab.title) and not sensitive_title(tab.title))


def plan(tabs, rest=False, leave=()):
    """Return (tab to close, copy that must still exist, or None for a single). Keep a protected copy when possible."""
    copies = defaultdict(list)
    for tab in tabs:
        if address(tab.url):
            copies[tab.url].append(tab)
    proposed = []
    for siblings in copies.values():
        keeper = max(siblings, key=lambda t: (t.front or t.pinned is True, not t.closable)) if len(siblings) > 1 else None
        proposed.extend((t, keeper) for t in siblings if t.closable and t != keeper and t.group not in leave and (keeper or rest))
    return sorted(proposed, key=lambda pair: (pair[0].browser, pair[0].window, -pair[0].slot))


def counts(tabs):
    return ", ".join(f"{group} ({n})" for group, n in Counter(t.group for t in tabs).items())
