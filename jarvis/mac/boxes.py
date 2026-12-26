"""What the user has typed into the window in front, and the boxes there to fill in, on a Mac: the same as boxes.py, with macOS's ways of finding it out."""
from __future__ import annotations

import re

from ..actions.boxes import LONGEST, MOST, SEARCH, SECRET, Box, Boxes, Seen, Typing, flat, number, typed
from . import native
from .reach import Element

_TYPED = ("AXTextField", "AXTextArea", "AXComboBox")


class MacBoxes(Boxes):
    END, RIGHT = "cmd+down", "right"

    def _on_top(self, window: int) -> bool:
        return next((w["id"] for w in native.on_screen()), 0) == window

    def address(self, seen: Seen) -> str:
        w = next((w for w in self.desktop.windows() if w.id == seen.window), None)
        return self.desktop.addresses([w]).get(seen.window, "") if w else ""

    def _read(self, seen: Seen, boxes: bool = True):
        top, pid = self.front._window(seen.window)
        if top is None:
            return
        native.describe_yourself(pid)
        at = native.get(native.ax().AXUIElementCreateApplication(pid), "AXFocusedUIElement")
        seen.typing = self._typing_in(Element(at)) if at is not None else None
        if boxes:
            seen.boxes, seen.hidden = self._boxes_in(top)

    def _typing_in(self, e: Element) -> Typing | None:
        if e.subrole in ("AXSecureTextField", "AXSearchField") or e.role not in _TYPED or SECRET.search(e.name) or SEARCH.search(e.name) or not self._may_change(e):
            return None
        value, at, chosen = flat(e.text)[:LONGEST], None, False
        A = native.ax()
        try:
            ok, (start, many) = A.AXValueGetValue(e.get("AXSelectedTextRange"), A.kAXValueCFRangeType, None)
            # It counts as UTF-16 does, in which most emoji are two letters.
            at, chosen = (len(value.encode("utf-16-le")[:2 * (start + many)].decode("utf-16-le", "ignore")) if ok and start >= 0 else None), bool(ok and many)
        except (TypeError, ValueError):  # it doesn't say where the cursor is
            pass
        if at is None:
            got = typed(value, "", "", False, self.END, self.RIGHT)
        else:
            got = typed(None, value[:at], value[at:], chosen, self.END, self.RIGHT)
        if got:
            got.name = e.name
        return got

    @staticmethod
    def _may_change(e: Element) -> bool:
        wrong, can = native.ax().AXUIElementIsAttributeSettable(e.ref, "AXValue", None)
        return not wrong and bool(can)

    def _boxes_in(self, top: Element) -> tuple[list[Box], int]:
        page = next((e for e in top.inside(400) if e.role == "AXWebArea"), top)
        found, hidden = [], 0
        for e in page.inside():
            if e.role not in (*_TYPED, "AXPopUpButton"):
                continue
            name = re.sub(r"\s+", " ", e.name or str(e.get("AXPlaceholderValue") or "")).strip()
            if e.subrole == "AXSecureTextField" or SECRET.search(name):
                hidden += 1
            elif e.role == "AXPopUpButton":  # its list only opens under the mouse, so it is left to the user
                found.append(Box(name, flat(e.text), True, ref=e))
            elif e.subrole != "AXSearchField" and not SEARCH.search(name) and self._may_change(e):
                found.append(Box(name, flat(e.text), needed=bool(e.get("AXRequired")), ref=e))
            if len(found) >= MOST:
                break
        return number(found), hidden

    def _value(self, box: Box) -> str:
        return flat(str(box.ref.get("AXValue") or ""))

    def _set(self, box: Box, text: str):
        box.ref.write(text)
