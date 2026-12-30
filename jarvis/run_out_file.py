"""The day something runs out, found in a file the user names: a scan of a passport, a receipt with a warranty, a letter from school.

It is read on this computer and nowhere else: the words of a PDF or a Word file as they are, a photo or a scan by the computer's own text reader
(the one screenshot_brain.py uses). No model sees it, as it can hold a passport's number and photo. What comes out is dates and nothing more:
no word of the file is kept, said or logged.

A date counts only by what stands with it ("Date of expiry", "valid until", "return by"), by the two lines at the foot of a passport, whose check
digit has to fit, or by a length of warranty and the day of purchase. Anything less sure is for the user to settle.
"""
from __future__ import annotations

import re
import tempfile
from datetime import date, datetime
from pathlib import Path

from . import file_io
from .run_out import Unsure, later, the_day

KINDS = {".pdf", ".docx", ".txt", ".md", ".jpg", ".jpeg", ".png", ".webp", ".heic", ".heif", ".bmp", ".tif", ".tiff"}
MOST_BYTES = 60 * 1024 * 1024
MOST_PAGES = 12      # pictures of pages read
NEAR = 60            # letters from "Date of expiry" to its date

_MONTH = r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sept?(?:ember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)"
_NAMES = ("january", "february", "march", "april", "may", "june", "july", "august", "september", "october", "november", "december")
_DAY = re.compile(rf"(?<![\w/.-])(?:(?P<iso>(?:19|20)\d\d-\d\d-\d\d)|(?P<num>\d\d?[/.-]\d\d?[/.-](?:(?:19|20)\d\d|\d\d))|"
                  rf"(?P<d>\d\d?)(?:st|nd|rd|th)?[ .,/-]{{0,2}}(?:of )?(?P<m>{_MONTH})\.?(?: ?/ ?[^\W\d_]{{3,9}}\.?)?[ .,/-]{{0,2}}(?P<y>(?:19|20)\d\d|\d\d)|"
                  rf"(?P<m2>{_MONTH})\.? (?P<d2>\d\d?)(?:st|nd|rd|th)?,? (?P<y2>(?:19|20)\d\d))(?![\w/-])", re.I)
_ENDS = re.compile(r"\b(?:date of expir(?:y|ation)|(?:expir(?:y|ation)|exp\.?) ?(?:date)?|expires?(?: on)?|valid (?:until|till|to|thru|through)|valid(?:ity)? (?:ends|end date)|(?:good|covered|cover|warranty|guarantee|guaranteed|insured|lease|contract|policy|tenancy) "
                   r"(?:is valid )?(?:until|till|to|ends(?: on)?|end date|expires(?: on)?)|end date|date d['’ ]expiration|ends on)\b", re.I)
_BACK = re.compile(r"\b(?:(?:please )?(?:return(?:ed)?|hand(?:ed)? in|bring back|submit(?:ted)?|sign(?:ed)? and return(?:ed)?|sent back|back)(?: \w+){0,6}? (?:by|before|no later than|on or before)|no later than|due(?: date| back)?(?: by| on)?|deadline(?: is)?|reply by|return by)\b", re.I)
_OTHER = re.compile(r"\b(?:date of (?:issue|birth)|issue date|issued(?: on)?|date de (?:délivrance|naissance)|born|dob|valid from|start date|from|purchase(?:d)?(?: date| on)?|date of purchase|invoice date|order date|bought(?: on)?)\b", re.I)
_BOUGHT = re.compile(r"\b(?:date of purchase|purchase(?:d)?(?: date| on)?|invoice date|order date|receipt date|bought(?: on)?|date of invoice|date)\b\W{0,3}", re.I)
_MANY = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "ten": 10, "twelve": 12}
_LENGTH = re.compile(rf"\b(?P<n>\d\d?|{'|'.join(_MANY)})(?: ?\(\d+\))?[- ](?P<unit>month|year)s?['’]?s?(?: \w+){{0,2}}? (?:warranty|guarantee)\b|\b(?:warranty|guarantee)(?: period| length)?(?: is| of| for|:| lasts)*\s+(?P<n2>\d\d?|{'|'.join(_MANY)})(?: ?\(\d+\))? (?P<unit2>month|year)s?\b", re.I)
# The foot of a passport (44 letters a line) and of an ID card or a visa: birth, its check digit, sex, expiry, its check digit.
_FOOT = re.compile(r"(?<!\d)\d{6}\d[MFX<](?P<on>\d{6})(?P<check>\d)")


def _digit(said: str) -> int:
    return sum(int(c) * (7, 3, 1)[i % 3] for i, c in enumerate(said)) % 10


def _foot(text: str) -> list[date]:
    out = []
    for line in text.splitlines():
        line = re.sub(r"\s", "", line).upper().replace("«", "<<")
        if "<" not in line and len(line) < 28:
            continue
        for m in _FOOT.finditer(line):
            if _digit(m["on"]) == int(m["check"]):
                try:
                    out.append(date(2000 + int(m["on"][:2]), int(m["on"][2:4]), int(m["on"][4:])))
                except ValueError:
                    pass
    return out


def _days(m: re.Match) -> list[date]:
    """The day, or both that 03/04/2031 can be."""
    try:
        if m["iso"] or m["num"]:
            got = the_day(m["iso"] or m["num"], date.today())
            return [got[0]] if got else []
        month = next(i for i, n in enumerate(_NAMES, 1) if n.startswith((m["m"] or m["m2"]).lower()[:3]))
        y = int(m["y"] or m["y2"])
        return [date(y + 2000 if y < 100 else y, month, int(m["d"] or m["d2"]))]
    except Unsure as e:
        return list(e.args)
    except (ValueError, StopIteration):
        return []


def _labelled(text: str, label: re.Pattern) -> list[date]:
    """The dates that stand with this label: straight after it, or under it where the labels are a row and the dates the next."""
    out, lines = [], text.splitlines()
    for i, line in enumerate(lines):
        marks = sorted([(m.start(), m.end(), True) for m in label.finditer(line)] + [(m.start(), m.end(), False) for m in _OTHER.finditer(line)])
        marks = [x for x in marks if not any(o is not x and o[0] <= x[0] and x[1] <= o[1] and (o[:2] != x[:2]) for o in marks)]
        for n, (_, end, ours) in enumerate(marks):
            if not ours:
                continue
            stop = marks[n + 1][0] if n + 1 < len(marks) else len(line)
            here = _DAY.search(line[:stop], end)
            if here and here.start() - end <= NEAR:
                out += _days(here)
                continue
            if _DAY.search(line):
                continue  # the dates on this line go with other words
            under = next(((j, found) for j in range(i + 1, min(i + 4, len(lines))) if (found := list(_DAY.finditer(lines[j])))), None)
            if not under or any(label.search(x) or _OTHER.search(x) for x in lines[i + 1:under[0] + 1]):
                continue
            row = under[1]
            if len(row) == len(marks):
                out += _days(row[n])
            else:  # which goes with which can't be told
                out += [d for m in row for d in _days(m)]
    return out


def dates_in(text: str, kind: str = "") -> list[date]:
    """The days this could run out, one where it is clear. kind: what it is, as run_out.kind_of says."""
    text = text.replace("\u00a0", " ")
    if foot := _foot(text):
        return sorted(set(foot))
    found = _labelled(text, _ENDS) or (_labelled(text, _BACK) if kind in ("", "form") else [])
    if not found and kind in ("", "warranty"):
        spans = {(_MANY.get(n.lower()) or int(n)) * (12 if unit.lower() == "year" else 1) for m in _LENGTH.finditer(text) for n, unit in [(m["n"] or m["n2"], m["unit"] or m["unit2"])]}
        starts = {d for m in _BOUGHT.finditer(text) if (at := _DAY.match(text, m.end())) for d in _days(at)}
        found = [later(d, n) for n in spans for d in starts]
    return sorted(set(found))[:3]


def _kind(text: str) -> str:
    return next((k for k, rx in (("passport", r"\bpassport\b|^P<"), ("warranty", r"\b(?:warranty|guarantee)\b"), ("form", r"\b(?:consent|permission) (?:form|slip)\b")) if re.search(rx, text, re.I | re.M)), "")


def words_of(path: Path, by_eye=None):
    """The file's text, a piece at a time: its own words first, then what the computer's text reader makes of its pictures. by_eye(bytes) -> text."""
    from .making import sources

    if by_eye is None:
        from .screenshot_reader import read as by_eye
    with tempfile.TemporaryDirectory(prefix="jarvis-dates-") as folder:
        got = sources.read([path], Path(folder))[0]
        if got.why in file_io.MESSAGES:
            raise file_io.Problem(got.why)
        if own := "\n".join(text for _, text in got.parts):
            yield own
        seen = []
        for shot in got.pictures[:MOST_PAGES]:
            try:
                seen.append(by_eye(shot.read_bytes()))
            except Exception as e:  # no text reader here, or it couldn't
                print(f"[run-out dates] a picture couldn't be read: {e.__class__.__name__}")
        if any(seen):
            yield "\n".join(seen)


class Reader:
    """read(what the user called the file, what it is about): (the dates, the file's name, what it is), or what to say instead."""

    def __init__(self, brain, user: str = "sir", now=datetime.now, by_eye=None):
        self.brain, self.user, self.now, self.by_eye = brain, user, now, by_eye

    def __call__(self, said: str, kind: str = ""):
        from .given_files import find
        from .phone_files import private

        b = self.brain
        if b.on_schedule or b.away_speaker or b.perhaps_not_me or b.actions and b.actions._locked():
            return f"Ask me that at this computer, {self.user}: I only open your papers while you're here."
        said = re.sub(r"^(?:my |the )?(?:file|document|scan|photo|picture) (?:called|named) ", "", said.strip(" .\"'"), flags=re.I)
        said = re.sub(r"^(?:this|that|the) (?:photo|picture|scan|receipt|form|letter)$", "this file", said, flags=re.I)
        found, why = find(said, True, files=b.files, selected=b._picked, user=self.user, now=self.now, kinds=KINDS, again=lambda one: "ask me again")
        if not found:
            return why or f"I couldn't find that file, {self.user}. Select it in its window and say, it's in this file."
        path = Path(found[0])
        if len(found) > 1 or path.is_dir():
            return f"One file at a time, {self.user}. Select the one with the date in it."
        if path.suffix.lower() not in KINDS:
            return f"I can look in a PDF, a photo, a Word document or a text file, {self.user}."
        try:
            if private(path.name) or path.stat().st_size > MOST_BYTES:
                return f"I'd rather not open that one, {self.user}. Tell me the date instead."
            about = kind
            for text in words_of(path, self.by_eye):
                about = about or _kind(text)
                if days := dates_in(text, kind):
                    return days, path.name, about
        except OSError as e:
            return file_io.message(e)
        return [], path.name, about
