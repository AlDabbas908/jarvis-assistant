"""The words of a reusable text. Keep only visible words, bold and web links, never a page's markup."""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, datetime
from html import escape
from html.parser import HTMLParser
from itertools import groupby
from urllib.parse import urlsplit

from . import copied, memory, secrets_out, trips
from .actions.boxes import SECRET
from .conversation import shown
from .selection import MAX_CHANGE

_CREDENTIAL = re.compile(rf"\b(?:{memory._CREDENTIALS}|{secrets_out._SECRET}|sign in code|key is|مفتاح الدخول|رمز (?:التحقق|الدخول))\b", re.I)
_NUMERIC = r"(?:\d{4}-\d\d-\d\d|\d{1,2}[/.-]\d{1,2}[/.-]\d{4})"


def unsafe(text: str) -> bool:
    """Use the copy and memory checks for credentials, including inside longer messages.
    Other private subjects (e.g. being ill in an absence email) are fine here."""
    if not text.strip() or len(text) > MAX_CHANGE or shown(text) != text or "\0" in text:
        return True
    if re.fullmatch(r"(?:19|20)\d{2}-\d\d-\d\d", text):
        try:
            date.fromisoformat(text)
            return False
        except ValueError:
            return True
    if copied.secret(text) or _CREDENTIAL.search(text) or SECRET.search(text):
        return True
    rest = re.sub(rf"\b{_NUMERIC}\b", " ", text)
    return bool(memory._DIGITS.search(rest) or any(copied.secret(line) for line in rest.splitlines())
                or any(copied._like_a_password(w) for w in rest.split()))


def safe_link(link: str) -> bool:
    try:
        u = urlsplit(link)
        return (len(link) <= 2048 and u.scheme in ("http", "https") and bool(u.hostname)
                and u.username is None and not re.search(r"[\s\\\x00-\x1f]", link) and not unsafe(link))
    except ValueError:
        return False


class _Styles(HTMLParser):
    """Line up style information with the plain copy. If the words disagree, use plain alone."""
    def __init__(self):
        super().__init__()
        self.styles = []
        self.stack = []
        self.skip = ""
        self.style = False, ""

    def handle_starttag(self, tag, attrs):
        if self.skip:
            return
        if tag in ("head", "style", "script"):
            self.skip = tag
        elif tag in ("a", "b", "strong", "span"):
            self.stack.append((tag, self.style))
            attrs = dict(attrs)
            bold, link = self.style
            if tag == "a":
                url = attrs.get("href") or ""
                link = url if safe_link(url) else ""
            weight = re.search(r"font-weight:\s*(bold|[6-9]00)\b", attrs.get("style") or "", re.I)
            self.style = bold or tag in ("b", "strong") or bool(weight), link

    def handle_endtag(self, tag):
        if self.skip:
            if tag == self.skip:
                self.skip = ""
            return
        if self.stack and self.stack[-1][0] == tag:
            _, self.style = self.stack.pop()

    def handle_data(self, data):
        if self.skip:
            return
        if len(self.styles) + len(data) > 2 * MAX_CHANGE:
            raise ValueError("Too much markup for the plain copy")
        self.styles.extend((c, self.style) for c in data if not c.isspace())


def _styles(text, html):
    plain = [(False, "")] * len(text)
    if not html:
        return plain
    # Windows CF_HTML has a header, often the URL and surrounding page too.
    _, mark, fragment = html.partition("<!--StartFragment-->")
    if mark:
        html = fragment.partition("<!--EndFragment-->")[0]
    parser = _Styles()
    try:
        parser.feed(html)
        parser.close()
    except (ValueError, AssertionError):
        return plain
    if "".join(c for c, _ in parser.styles) != "".join(text.split()):
        return plain
    styles = iter(parser.styles)
    result, current = [], (False, "")
    for c in text:
        if not c.isspace():
            _, current = next(styles)
        result.append(current)
    # A link ending before a space shouldn't extend into the next word.
    for i in range(len(text) - 1, -1, -1):
        if text[i].isspace() and (i + 1 == len(text) or result[i] != result[i + 1]):
            result[i] = (False, "")
    return result


# An open gap is stored in place of the original name/date, so it isn't kept here or on the other PC.
@dataclass(frozen=True)
class Gap:
    start: int
    end: int
    label: str


_TITLE = r"(?i:Mr|Mrs|Miss|Ms|Dr|Prof)\.?"
_PERSON = r"(?:[A-ZÀ-Þ][^\W\d_]*|[\u0621-\u064a]+)(?:['’-][^\W\d_]+)*"
_CANDIDATE = re.compile(
    rf"\[(?P<label>[\w][\w '’-]{{0,39}})\]|"
    rf"\b(?P<day>{_NUMERIC}|(?i:{trips._DAY})(?:,? \d{{4}})?)\b|"
    rf"(?:\b(?i:dear|hey|hi|hello|مرحبا|عزيزي|عزيزتي)[ ,،]+|(?=\b{_TITLE} ))"
    rf"(?P<name>(?:{_TITLE} )?{_PERSON}(?: (?!(?i:{trips._WD})\b){_PERSON})?)\b")


def offers(text: str) -> dict[str, list[Gap]]:
    """Repeated placeholders are one question. Separate dates or people may have different answers."""
    out, labels = {}, {}
    for match in _CANDIDATE.finditer(text):
        if match["name"] and match["name"].lower() in ("there", "all", "everyone", "team", "sir", "madam"):
            continue
        base = match["label"].lower().strip() if match["label"] else "date" if match["day"] else "name"
        start = match.start() if match["label"] else match.start(match.lastgroup)
        word = text[start:match.end()].casefold()
        if word not in labels:
            label, n = base, 1
            while label in out:
                n += 1
                label = f"{base} {n}"
            labels[word] = label
        label = labels[word]
        out.setdefault(label, []).append(Gap(start, match.end(), label))
    return out


def pieces(text: str, html: str, gaps: list[Gap]) -> list[dict]:
    """One piece per style run or answer. An answer takes the style of its first character."""
    styles, out = _styles(text, html), []
    at = 0
    for gap in [*sorted(gaps, key=lambda g: g.start), Gap(len(text), len(text), "")]:
        for (bold, link), run in groupby(range(at, gap.start), key=styles.__getitem__):
            out.append(dict(text="".join(text[i] for i in run), bold=bold, link=link))
        if gap.label:
            bold, link = styles[gap.start]
            out.append(dict(gap=gap.label, bold=bold, link=link))
        at = gap.end
    return out


def render(parts: list[dict], answers: dict) -> tuple[str, str]:
    words, rich, formatted = [], [], False
    for part in parts:
        value = answers[part["gap"]] if "gap" in part else part["text"]
        words.append(value)
        marked = escape(value).replace("\n", "<br>")
        if part["bold"]:
            formatted = True
            marked = f"<strong>{marked}</strong>"
        if part["link"]:
            formatted = True
            marked = f'<a href="{escape(part["link"])}">{marked}</a>'
        rich.append(marked)
    return "".join(words), "".join(rich) if formatted else ""


def is_date(label: str) -> bool:
    return bool(re.search(r"\b(?:day|date|when|تاريخ)\b", label))


def _short_date(day: date) -> str:
    """Python's default C locale doesn't reflect the user's regional settings."""
    from .actions.pc import IS_WINDOWS
    from .mac import IS_MAC

    if IS_WINDOWS:
        import ctypes

        result = ctypes.create_unicode_buffer(128)
        fields = (ctypes.c_ushort * 8)(day.year, day.month, 0, day.day)
        if ctypes.windll.kernel32.GetDateFormatEx(None, 1, fields, None, result, len(result), None):  # DATE_SHORTDATE
            return result.value
    elif IS_MAC:
        from Foundation import NSDate, NSDateFormatter, NSDateFormatterShortStyle

        fmt = NSDateFormatter.alloc().init()
        fmt.setDateStyle_(NSDateFormatterShortStyle)
        midday = datetime(day.year, day.month, day.day, 12)
        return str(fmt.stringFromDate_(NSDate.dateWithTimeIntervalSince1970_(midday.timestamp())))
    return day.strftime("%x")


def as_date(said: str, today: date, style: str) -> str:
    """The user's date style for 'Tuesday', 'the 5th of January' and full dates."""
    t = said.lower().strip(" .,!?")
    m = re.fullmatch(rf"({trips._DAY})(?:,? (\d{{4}}))?", t)
    try:
        if re.fullmatch(_NUMERIC, t):
            if re.match(r"\d{4}-", t):
                day = date.fromisoformat(t)
            else:
                a, b, year = map(int, re.split(r"[/.-]", t))
                if style == "mdy" or b > 12:
                    a, b = b, a
                day = date(year, b, a)
                if style == "system":
                    return t  # keep an already written local date as given
        elif m:
            day = trips._day(m[1], date(int(m[2]), 1, 1) if m[2] else today)
        else:
            return ""
        if not day:
            return ""
        if style == "long":
            return f"{day.day} {day:%B %Y}"
        fmt = {"iso": "%Y-%m-%d", "dmy": "%d/%m/%Y", "mdy": "%m/%d/%Y"}.get(style)
        return day.strftime(fmt) if fmt else _short_date(day)
    except (ValueError, OverflowError):
        return ""
