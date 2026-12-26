"""What the user has typed into the window in front, and the boxes there to fill in (Windows; the Mac's are in mac/boxes.py).

For finishing what they left half done (finish_this.py). Text is only ever added where they stopped, and a box is only ever filled while it
is empty, so nothing they wrote can be lost here. Nothing is pressed that sends, submits or goes to another page: there is no way to in here.
Boxes for passwords, codes and cards are never read.
"""
from __future__ import annotations

import re
import time
from dataclasses import dataclass, field

from .pc import ActionError
from .screen import OFF_LIMITS
from .windows import BROWSERS

MOST = 120        # boxes of one page
LONGEST = 40_000  # letters read of what is typed
WAIT = 3.0        # seconds for a browser to describe its page: it only starts once asked
# Never read, never filled in. The user does these.
SECRET = re.compile(r"\b(?:pass ?(?:word|code|phrase)|pin(?: (?:code|number))?|cvv|cvc|security (?:code|number|answer|question)|card (?:number|no|holder)|credit card|debit card|expiry|expiration|iban|swift|bic|"
                    r"account (?:number|no)|sort code|routing number|one[- ]time|otp|verification code|2fa|captcha|social security|ssn)\b|كلمة (?:المرور|السر)|contraseña|mot de passe|passwort", re.I)
SEARCH = re.compile(r"^\W*(?:search|find|address and search bar|suche|buscar|rechercher|بحث)\b", re.I)


@dataclass
class Box:
    """One box of a form."""
    name: str
    value: str = ""
    choice: bool = False                              # to be picked from a list
    options: list[str] = field(default_factory=list)  # what is in it, if that can be told
    needed: bool = False
    nth: int = 0                                      # among those with the same name
    ref: object = None


@dataclass
class Typing:
    """The box the user is typing in."""
    before: str = ""  # what stands in front of the cursor
    after: str = ""   # and behind it
    first: str = ""   # a key to press before anything is put there, so that it goes behind the words and never over them
    name: str = ""

    @property
    def text(self) -> str:
        return self.before + self.after


@dataclass
class Seen:
    window: int
    title: str
    exe: str
    typing: Typing | None = None
    boxes: list[Box] = field(default_factory=list)
    hidden: int = 0  # boxes for passwords and the like


def flat(text: str) -> str:
    return re.sub(r"\r\n?", "\n", text or "").replace("\ufffc", "")


def cut_at(value: str, before: str, after: str) -> int | None:
    """Where in `value` the cursor is. before and after: the text on either side of it, which in a browser may run on into the rest of the page.
    None if it can't be told."""
    if len(value) > LONGEST:  # going through all of it would take minutes
        return len(value) if before.endswith(value) else None
    # From the back: the user stops at the end far more often than anywhere else.
    return next((k for k in range(len(value), -1, -1) if before.endswith(value[:k]) and after.startswith(value[k:])), None)


def typed(value: str | None, before: str, after: str, chosen: bool, end: str, right: str = "right") -> Typing | None:
    """What is typed and where it goes on. value: all that is in the box, None if only the text around the cursor is known. chosen: some of it is
    highlighted. end: the key that goes to the end of it."""
    value, before, after = None if value is None else flat(value), flat(before), flat(after)
    if value is not None:
        at = cut_at(value, before, after) if before or after else None
        if at is None:
            return Typing(value, "", end) if value.strip() else None
        before, after = value[:at], value[at:]
    if not (before + after).strip():
        return None
    return Typing(before, after, right if chosen else "")


def number(boxes: list[Box]) -> list[Box]:
    """Two boxes with one name are told apart by which comes first."""
    seen: dict[str, int] = {}
    for b in boxes:
        b.nth = seen.get(b.name, 0)
        seen[b.name] = b.nth + 1
    return boxes


class Boxes:
    """Looks at the window in front. What look() gave may only be used on the thread that asked for it."""
    END, RIGHT = "ctrl+end", "right"

    def __init__(self, desktop, front):
        """desktop: windows.Desktop. front: front_text.FrontText, for its way to the accessibility tools and to the words on a page."""
        self.desktop, self.front = desktop, front

    # ---------- looking ----------
    def look(self) -> Seen:
        front = self.desktop.front()
        w = next((w for w in self.desktop.windows() if w.id == front), None)
        if w is None:
            raise ActionError("I can't see anything open to finish.")
        if w.exe.lower().removesuffix(".exe").replace(" ", "") in OFF_LIMITS:
            raise ActionError("I keep my hands off that program.")
        seen = Seen(w.id, w.title, w.exe.lower())
        if not self._on_top(w.id):  # the request was typed to Jarvis, so the cursor is in his window
            self.desktop.use(w.id)
            time.sleep(0.2)
        until = time.monotonic() + WAIT
        while True:
            self._read(seen)
            if seen.typing or seen.boxes or time.monotonic() > until:
                return seen
            time.sleep(0.3)

    def _on_top(self, window: int) -> bool:
        """Whether it is the one that keys go to."""
        import win32gui

        return win32gui.GetForegroundWindow() == window

    def in_front(self, seen: Seen) -> bool:
        return self.desktop.front() == seen.window

    def words(self) -> str:
        """The words around it: the messages above, the questions of a form. "" if there are none to be read."""
        try:
            found = self.front.look()
        except ActionError:
            return ""
        return "\n".join(p[1] for p in found.parts if p[1].strip()) if found else ""

    def address(self, seen: Seen) -> str:
        return self.front._address(seen.window) if seen.exe in BROWSERS else ""

    def now_typed(self, seen: Seen) -> str | None:
        """What is in the box the user is typing in now, None if that can't be told."""
        now = Seen(seen.window, seen.title, seen.exe)
        self._read(now, boxes=False)
        return now.typing.text if now.typing else None

    def _read(self, seen: Seen, boxes: bool = True):
        import comtypes

        try:
            u, m = self.front._start()
            seen.typing = self._typing(u, m, seen)
            if boxes:
                seen.boxes, seen.hidden = self._boxes(u, m, seen)
        except (comtypes.COMError, OSError, ValueError):  # the page changed under it
            pass

    @staticmethod
    def _as(e, m, pattern: str):
        p = e.GetCurrentPattern(getattr(m, f"UIA_{pattern}PatternId"))
        return p.QueryInterface(getattr(m, f"IUIAutomation{pattern}Pattern")) if p else None

    def _typing(self, u, m, seen: Seen) -> Typing | None:
        e = u.GetFocusedElement()
        if not e or e.CurrentIsPassword:
            return None
        name = e.CurrentName or ""
        if SECRET.search(name) or SEARCH.search(name) or (e.CurrentAccessKey or "").lower() == "ctrl+l":
            return None
        value, text = self._as(e, m, "Value"), self._as(e, m, "Text")
        if value and value.CurrentIsReadOnly or not (value or text):
            return None
        before = after = ""
        chosen = False
        if text:
            whole = text.DocumentRange
            if not value and whole.GetAttributeValue(40015) is True:  # UIA_IsReadOnlyAttributeId
                return None
            picked = text.GetSelection()
            if picked and picked.Length:
                at = picked.GetElement(0)
                chosen = bool(at.GetText(1))
                a, b = whole.Clone(), whole.Clone()
                a.MoveEndpointByRange(m.TextPatternRangeEndpoint_End, at, m.TextPatternRangeEndpoint_End)
                b.MoveEndpointByRange(m.TextPatternRangeEndpoint_Start, at, m.TextPatternRangeEndpoint_End)
                before, after = a.GetText(-1), b.GetText(LONGEST)
            elif not value:
                got = Typing(flat(whole.GetText(LONGEST)), "", self.END, name)
                return got if got.text.strip() else None
        got = typed(value.CurrentValue if value else None, before or "", after or "", chosen, self.END, self.RIGHT)
        if got:
            got.name = name
        return got

    def _boxes(self, u, m, seen: Seen) -> tuple[list[Box], int]:
        is_ = lambda kind: u.CreatePropertyCondition(m.UIA_ControlTypePropertyId, kind)
        top = u.ElementFromHandle(seen.window)
        places = [top]
        if seen.exe in BROWSERS:  # the page, not the browser's own bars
            pages = top.FindAll(m.TreeScope_Descendants, is_(m.UIA_DocumentControlTypeId))
            places = [pages.GetElement(i) for i in range(min(pages.Length, 1))]  # the first is the whole page, frames included
        found, hidden = [], 0
        for place in places:
            every = place.FindAll(m.TreeScope_Descendants, u.CreateOrCondition(is_(m.UIA_EditControlTypeId), is_(m.UIA_ComboBoxControlTypeId)))
            for i in range(min(every.Length, MOST)):
                e = every.GetElement(i)
                name = re.sub(r"\s+", " ", e.CurrentName or "").strip()
                if e.CurrentIsPassword or SECRET.search(name):
                    hidden += 1
                    continue
                value = self._as(e, m, "Value")
                if not value or value.CurrentIsReadOnly or not e.CurrentIsEnabled or SEARCH.search(name):
                    continue
                choice = e.CurrentControlType == m.UIA_ComboBoxControlTypeId
                options = []
                if choice:
                    items = e.FindAll(m.TreeScope_Descendants, is_(m.UIA_ListItemControlTypeId))
                    options = [items.GetElement(j).CurrentName or "" for j in range(min(items.Length, 60))]
                found.append(Box(name, flat(value.CurrentValue), choice, [o for o in options if o], bool(e.CurrentIsRequiredForForm), ref=value))
        return number(found), hidden

    # ---------- putting something there ----------
    def go_on(self, seen: Seen, text: str, paste) -> bool:
        """Put `text` where the user stopped. paste(text) does it. False if they have moved on or written more since, or nothing came of it."""
        was = self.now_typed(seen)
        if not self._on_top(seen.window) or was != seen.typing.text:
            return False
        if seen.typing.first:
            self.desktop.pc.press(seen.typing.first)
            time.sleep(0.05)
        paste(text)
        for _ in range(5):  # some programs take a moment to say so
            if self.now_typed(seen) != was:
                return True
            time.sleep(0.2)
        return False

    def fill(self, box: Box, text: str) -> bool:
        """Only if it is still empty."""
        try:
            if not blank(Box(box.name, self._value(box), box.choice)):
                return False
            self._set(box, text)
            return same(self._value(box), text)
        except Exception as e:  # it went away, or takes nothing
            print(f"(a box wouldn't take its answer: {e.__class__.__name__})")
            return False

    def empty(self, box: Box, text: str) -> bool:
        """Only if it still holds what he put there."""
        try:
            if not same(self._value(box), text):
                return False
            self._set(box, "")
            return not self._value(box).strip()
        except Exception as e:
            print(f"(a box wouldn't be emptied: {e.__class__.__name__})")
            return False

    def _value(self, box: Box) -> str:
        return flat(box.ref.CurrentValue)

    def _set(self, box: Box, text: str):
        box.ref.SetValue(text)
        time.sleep(0.05)


def blank(box: Box) -> bool:
    """Whether nothing is in it yet. A list often shows "Select..." until something is picked."""
    v = box.value.strip()
    return not v or box.choice and bool(re.match(r"(?:-+|(?:please )?(?:select|choose|pick)\b.*|none selected)", v, re.I))


def same(a: str, b: str) -> bool:
    return re.sub(r"\s+", " ", a).strip().casefold() == re.sub(r"\s+", " ", b).strip().casefold()


def make_boxes(pc, files=None) -> Boxes | None:
    """None when neither on Windows nor on a Mac."""
    from ..mac import IS_MAC
    from .front_text import make_front_text

    front = make_front_text(pc, files)
    if front is None:
        return None
    if IS_MAC:
        from ..mac.boxes import MacBoxes as Boxes_
    else:
        Boxes_ = Boxes
    return Boxes_(front.desktop, front)
