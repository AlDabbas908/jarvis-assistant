"""What the documents, slides and spreadsheets have in common: their colours and fonts, how wide words are, and numbers as people write them."""
from __future__ import annotations

import re
import sys
import unicodedata
from datetime import date, datetime
from functools import lru_cache
from pathlib import Path

HEAD, BODY = "Georgia", "Calibri"  # both come with Office, on Windows and on a Mac


class Look:
    """One set of colours. deep: behind white words. soft: behind dark ones. All of them are readable on each other (tests/test_making.py)."""

    def __init__(self, deep: str, accent: str, second: str, soft: str, ink: str = "1F2428", grey: str = "5C6670", line: str = "D5DADE"):
        self.deep, self.accent, self.second, self.soft, self.ink, self.grey, self.line = deep, accent, second, soft, ink, grey, line

    def series(self) -> list[str]:
        """The colours of a chart, most important first."""
        return [self.accent, self.second, self.deep, "8A949C", "B9A26B", "7C6A8E"]


LOOKS = {
    "ocean": Look("12344D", "1F6F9F", "D08A2E", "E9F1F6"),
    "forest": Look("1E4034", "2F7657", "C27B35", "EAF2ED"),
    "clay": Look("5A2A1F", "AC4B2F", "2F6E78", "F8EEE9"),
    "plum": Look("3F2747", "804A86", "BD7B2C", "F3ECF4"),
    "graphite": Look("2A2F36", "4C5F73", "B5662C", "EEF0F2"),
}


def look(name: str) -> Look:
    return LOOKS.get(str(name or "").lower(), LOOKS["ocean"])


def right_to_left(text: str) -> bool:
    """Whether most of its letters are Arabic or Hebrew."""
    letters = [unicodedata.bidirectional(c) for c in text[:4000] if c.isalpha()]
    return sum(b in ("R", "AL") for b in letters) * 2 > len(letters) if letters else False


def starts_rtl(text: str, default: bool = False) -> bool:
    """Unicode paragraph direction. Skip quotes, brackets and numbers before the first strong letter."""
    for c in text:
        direction = unicodedata.bidirectional(c)
        if direction in ("R", "AL", "L"):
            return direction != "L"
    return default


# ---------- how wide words are ----------
_FILES = {
    (BODY, False): ("calibri.ttf", "Calibri.ttf", "Carlito-Regular.ttf"), (BODY, True): ("calibrib.ttf", "Calibri Bold.ttf", "Calibrib.ttf", "Carlito-Bold.ttf"),
    (HEAD, False): ("georgia.ttf", "Georgia.ttf", "Gelasio-Regular.ttf"), (HEAD, True): ("georgiab.ttf", "Georgia Bold.ttf", "Gelasio-Bold.ttf"),
}
_WIDTH = {(BODY, False): 0.50, (BODY, True): 0.52, (HEAD, False): 0.55, (HEAD, True): 0.61}  # of a letter, on a computer without the font


@lru_cache(maxsize=None)
def _font(name: str, bold: bool):
    from PIL import ImageFont

    if sys.platform == "win32":
        folders = ["C:/Windows/Fonts"]
    elif sys.platform == "darwin":
        folders = ["/System/Library/Fonts/Supplemental", "/Library/Fonts", "/Applications/Microsoft PowerPoint.app/Contents/Resources/DFonts", "/Applications/Microsoft Word.app/Contents/Resources/DFonts"]
    else:
        folders = ["/usr/share/fonts/truetype/crosextra", "/usr/share/fonts/truetype/gelasio"]
    for folder in folders:
        for file in _FILES[name, bold]:
            try:
                return ImageFont.truetype(str(Path(folder, file)), 100)
            except OSError:
                pass
    return None


def width(text: str, size: float, font: str = BODY, bold: bool = False) -> float:
    """How wide a line of text is, in the unit `size` is in."""
    f = _font(font, bold)
    if f is None or right_to_left(text) or any(ord(c) > 0x2E80 for c in text):  # a font of another script takes over: allow more
        return sum(1.0 if ord(c) > 0x2E80 else _WIDTH[font, bold] for c in text) * size
    return f.getlength(text) * size / 100


def lines(text: str, size: float, room: float, font: str = BODY, bold: bool = False) -> int:
    """How many lines it takes in a box this wide."""
    n = 0
    for para in str(text).split("\n") or [""]:
        used, n = 0.0, n + 1
        for word in para.split(" "):
            w = width(word + " ", size, font, bold)
            if used and used + w - width(" ", size, font, bold) > room:
                n, used = n + 1, 0.0
            while w > room > 0:  # a word longer than the line is broken
                n, w = n + 1, w - room
            used += w
    return n


# ---------- numbers and dates ----------
_MONEY = r"(?:(?-i:[A-Z]{2,3})|Rs[.]?|kr|[$£€¥₹₪₺₩])"
_NUMBER = re.compile(rf"\(?\s*[-+−]?\s*{_MONEY}?\s*[-−]?\s*(?P<n>(?:\d{{1,3}}(?:[, '\u00a0\u202f]\d{{3}})+|\d{{1,2}}(?:,\d\d)+,\d{{3}}|\d+)(?:\.\d+)?|\.\d+)"
                     r"(?P<k>k|(?-i:M)|bn|\s*(?:million|billion|thousand)\b)?(?![^\W_]*\d)\s*(?P<p>%)?\s*(?:°?[^\W\d_]{1,4}|[$£€¥₹₪₺₩°])?\s*\)?", re.I)
_TIMES = {"k": 1e3, "thousand": 1e3, "m": 1e6, "million": 1e6, "bn": 1e9, "billion": 1e9}


def number(said) -> float | None:
    """ "1,234.50 JOD", "(20)", "45%" (0.45) or 12 as a number. None if it isn't one."""
    if isinstance(said, bool) or said is None:
        return None
    if isinstance(said, (int, float)):
        return float(said)
    t = str(said).strip().translate(str.maketrans("٫٬٪", ".,%"))
    m = _NUMBER.fullmatch(t)
    if not m:
        return None
    digits = re.sub(r"[,'\s\u00a0\u202f]", "", m["n"])
    try:
        v = float(digits)
    except ValueError:
        return None
    v *= _TIMES.get((m["k"] or "").strip().lower(), 1)
    if m["p"]:
        v /= 100
    before = t[:m.start("n")]
    return -v if "-" in before or "−" in before or (t.startswith("(") and t.endswith(")")) else v


def day(said) -> date | None:
    """2026-05-03, 3 May 2026 or May 3, 2026 as a date. 03/05/2026 isn't guessed at, as it depends on the country."""
    t = re.sub(r"(\d)(?:st|nd|rd|th)\b", r"\1", str(said or "").strip().replace(",", ""))
    for how in ("%Y-%m-%d", "%Y-%m-%dT%H:%M", "%Y-%m-%d %H:%M", "%Y/%m/%d", "%d %B %Y", "%d %b %Y", "%B %d %Y", "%b %d %Y", "%A %d %B %Y", "%a %d %b %Y"):
        try:
            return datetime.strptime(t, how).date()
        except ValueError:
            pass
    return None


def plain(text) -> str:
    """One line of a model's words, without markdown, for a place that has none."""
    t = re.sub(r"\s+", " ", str(text or "")).strip()
    t = re.sub(r"\[([^\]]+)\]\([^)\s]*\)", r"\1", t)
    t = re.sub(r"\*\*(.+?)\*\*|`([^`]+)`", lambda m: m[1] or m[2], t)
    return re.sub(r"^(?:[-*•]|#{1,6}) +", "", t)


LINK = re.compile(r"\[([^\[\]\n]+)\]\((https?://[^\s()<>]+(?:\([^\s()<>]*\)[^\s()<>]*)*)\)", re.I)  # [its name](its address)


def site(url: str) -> str:
    """The name of the site an address leads to, as a reader can check it, or "" for one that is made to be misread."""
    from urllib.parse import urlsplit

    try:
        host = (urlsplit(url).hostname or "").removeprefix("www.")
        return host if "@" not in urlsplit(url).netloc and re.fullmatch(r"[a-z0-9-]+(\.[a-z0-9-]+)+", host) and "xn--" not in host else ""
    except ValueError:
        return ""


def clean(text) -> str:
    """Without the characters a file of this kind can't hold."""
    return "".join(c for c in str(text or "") if c in "\n\t" or unicodedata.category(c) not in ("Cc", "Cs") and c not in "\ufffe\uffff")
