"""The exact selection (or caret) in one editable field. No copy key, focus changes or cursor keys.

As in actions.boxes, ask the OS about secrets *before* asking for any text.
Unlike completing a message, we need both ends of one selection and an
identity for its field. If the app cannot give those, leave it alone.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from .actions.boxes import LONGEST, SECRET, Boxes
from .actions.pc import ActionError
from .rewind_eyes import VAULTS
from .selection import off_limits

_UNSAFE = re.compile(r"\b(?:terminal|powershell|command prompt|shell|console|git bash|passwords?|password manager|"
                     r"1password|bitwarden|keepass(?:xc)?|dashlane|lastpass|proton pass|nordpass|keychain access)\b", re.I)
_OTHER = {"terminal", "iterm", "iterm2", "wezterm", "wezterm-gui", "alacritty", "kitty", "ghostty", "warp", "hyper",
          "tabby", "putty", "conemu", "conemu64", "cmder", "windowsterminalpreview", "git-bash", "zsh", "sh", "fish",
          "passwords", "keychainaccess", "1password7", "1password8"}
UNAVAILABLE = "I can't verify an ordinary editable text box here. I've left it alone."
CHANGED = "The window, text or selection changed. I've left it alone."


@dataclass(frozen=True)
class Field:
    front: tuple
    key: object
    before: str
    selected: str
    after: str
    # Acts on this precise range. A native reference never travels to a later request.
    select_back: object = field(default=None, compare=False, repr=False)

    @property
    def value(self):
        return self.before + self.selected + self.after

    def same_box(self, other):
        # A document title can acquire an unsaved-changes mark after a paste.
        return self.front[0] == other.front[0] and self.front[2] == other.front[2] and self.key == other.key

    @property
    def stamp(self):
        # For one short-lived undo. No document text or title in the deed.
        return hash((self.front, self.key, self.before, self.selected, self.after))


def focused(desk) -> Field:
    front = desk.front()
    window, title, program = front
    name = program.lower().removesuffix(".exe").replace(" ", "")
    if not window or not name or off_limits(program) or name in VAULTS or name in _OTHER or _UNSAFE.search(title):
        raise ActionError(UNAVAILABLE)
    box = desk.keyboard_field(front)
    if box is None or len(box.value) > LONGEST or "\0" in box.value or desk.front() != front:
        raise ActionError(UNAVAILABLE)
    return box


def _lines(text):
    return text.replace("\r\n", "\n").replace("\r", "\n")


def windows_field(front):
    from .actions.front_text import FrontText

    u, m = FrontText(None)._start()
    e = u.GetFocusedElement()
    if not e or e.CurrentIsPassword or not e.CurrentIsEnabled or not e.CurrentHasKeyboardFocus:
        return None
    if e.CurrentControlType not in (m.UIA_EditControlTypeId, m.UIA_DocumentControlTypeId):
        return None
    name = e.CurrentName or ""
    if SECRET.search(name) or _UNSAFE.search(name) or _UNSAFE.search(e.CurrentClassName or ""):
        return None
    # A foreground window and a focused control from different windows
    # must never be combined, even when both belong to the same program.
    top, parent = u.ElementFromHandle(front[0]), e
    for _ in range(60):
        if not parent:
            return None
        if u.CompareElements(parent, top):
            break
        parent = u.RawViewWalker.GetParentElement(parent)
    else:
        return None
    key = tuple(e.GetRuntimeId())
    value, text = Boxes._as(e, m, "Value"), Boxes._as(e, m, "Text")
    if not key or not text or value and value.CurrentIsReadOnly:
        return None
    ranges = text.GetSelection()
    if not ranges or ranges.Length != 1:
        return None
    at = ranges.GetElement(0)
    if not value and at.GetAttributeValue(40015) is not False:  # UIA_IsReadOnlyAttributeId, including "unknown"
        return None
    start, end = m.TextPatternRangeEndpoint_Start, m.TextPatternRangeEndpoint_End
    left, right = text.DocumentRange, text.DocumentRange
    left.MoveEndpointByRange(end, at, start)
    right.MoveEndpointByRange(start, at, end)
    parts = [part.GetText(LONGEST + 1) for part in (left, at, right)]
    if any(p is None or len(p) > LONGEST for p in parts):
        return None
    before, selected, after = map(_lines, parts)
    if value and _lines(value.CurrentValue) != before + selected + after:
        return None  # the range belongs to a larger page, or changed while we read it

    def select_back(wanted):
        new = at.Clone()
        new.MoveEndpointByUnit(start, m.TextUnit_Character, -len(wanted))
        if _lines(new.GetText(-1)) != wanted:  # some apps count combining marks differently
            raise ActionError(CHANGED)
        new.Select()

    return Field(front, key, before, selected, after, select_back)


def mac_field(front):
    from .mac import native
    from .mac.boxes import _TYPED

    a = native.ax()
    e = native.get(a.AXUIElementCreateSystemWide(), "AXFocusedUIElement")
    if e is None:
        return None
    role, kind, title, about, hint = native.several(e, ("AXRole", "AXSubrole", "AXTitle", "AXDescription", "AXPlaceholderValue"))
    name = " ".join(str(v) for v in (title, about, hint) if v)
    if role not in _TYPED or kind == "AXSecureTextField" or SECRET.search(name) or _UNSAFE.search(name) or native.get(e, "AXProtectedContent"):
        return None
    window = native.get(e, "AXWindow")
    if window is None or native._window_id_call()(window, None) != (0, front[0]):
        return None
    for attribute in ("AXValue", "AXSelectedTextRange"):
        error, writable = a.AXUIElementIsAttributeSettable(e, attribute, None)
        if error or not writable:
            return None
    if len(native.get(e, "AXSelectedTextRanges") or []) > 1:
        return None
    pos = native.get(e, "AXSelectedTextRange")
    if pos is None:
        return None
    ok, (start, size) = a.AXValueGetValue(pos, a.kAXValueCFRangeType, None)
    if not ok or min(start, size) < 0:
        return None
    value = native.get(e, "AXValue")
    if not isinstance(value, str) or len(value) > LONGEST:
        return None
    # NSRange counts UTF-16 code units, not Python characters.
    data = value.encode("utf-16-le")
    first, last = 2 * start, 2 * (start + size)
    if last > len(data):
        return None
    before, selected, after = (_lines(s.decode("utf-16-le")) for s in (data[:first], data[first:last], data[last:]))

    def select_back(wanted):
        length = len(wanted.encode("utf-16-le")) // 2
        span = a.AXValueCreate(a.kAXValueCFRangeType, (start - length, length))
        if a.AXUIElementSetAttributeValue(e, "AXSelectedTextRange", span):
            raise ActionError(CHANGED)

    return Field(front, hash(e), before, selected, after, select_back)
