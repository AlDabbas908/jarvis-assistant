"""Reading and pressing what is inside another app's window, through macOS's accessibility tools.

Browsers and apps built like one (Discord, Spotify) describe what they show only once something asks for it,
so `App` asks first. Nothing here moves the mouse. Needs Accessibility to be allowed, as moving windows does.
"""
from __future__ import annotations

import re
import time

from . import native

MOST = 12_000  # elements looked at in one go
_ASKED = ("AXRole", "AXSubrole", "AXTitle", "AXDescription", "AXValue", "AXDOMIdentifier", "AXChildren", "AXRoleDescription")


def _word(v) -> str:
    return v if isinstance(v, str) else ""


class Element:
    """One thing in a window, as it was when it was read."""
    __slots__ = ("ref", "role", "subrole", "title", "about", "value", "id", "refs", "kind")

    def __init__(self, ref):
        got = native.several(ref, _ASKED)
        self.ref = ref
        self.role, self.subrole, self.title, self.about = (_word(v) for v in got[:4])
        self.value, self.id, self.refs, self.kind = got[4], _word(got[5]), list(got[6] or []), _word(got[7])

    @property
    def name(self) -> str:
        """What it is called. Text has its words as its value."""
        return self.title or self.about or (_word(self.value) if self.role in ("AXStaticText", "AXHeading") else "")

    @property
    def text(self) -> str:
        return _word(self.value)

    @property
    def on(self) -> bool:
        """For a switch or a checkbox."""
        return bool(self.value) and str(self.value) not in ("0", "False")

    def get(self, name: str):
        return native.get(self.ref, name)

    def press(self) -> bool:
        return native.act(self.ref, "AXPress")

    def menu(self) -> bool:
        return native.act(self.ref, "AXShowMenu")

    def focus(self) -> bool:
        return native.set_flag(self.ref, "AXFocused", True)

    def write(self, text: str) -> bool:
        return native.set_flag(self.ref, "AXValue", text)

    def inside(self, most: int = MOST):
        """Everything in it, in reading order."""
        left, waiting = most, list(reversed(self.refs))
        while waiting and left > 0:
            left -= 1
            e = Element(waiting.pop())
            yield e
            waiting.extend(reversed(e.refs))

    def find(self, like: str = "", role: str | tuple = "", id: str = "", exact: str | None = None) -> "Element | None":
        return next(self.every(like, role, id, exact), None)

    def every(self, like: str = "", role: str | tuple = "", id: str = "", exact: str | None = None):
        """like: a pattern for its name. exact: its whole name. id: how its id in the page starts."""
        roles = (role,) if isinstance(role, str) else role
        for e in self.inside():
            if (not role or e.role in roles) and (not id or e.id.startswith(id)) and \
                    (exact is None or e.name == exact) and (not like or re.search(like, e.name)):
                yield e


class App:
    """A running app's front window."""

    def __init__(self, name: str):
        self.name, self.pid, self.woken = name, 0, 0

    def find(self) -> bool:
        self.pid = next((pid for pid, name, _ in native.running_apps() if name == self.name), 0)
        if self.pid and self.woken != self.pid:
            native.describe_yourself(self.pid)
            self.woken = self.pid
        return bool(self.pid and self.window())

    def window(self) -> Element | None:
        """Its main window, minimised or not."""
        found = native.main_window(self.pid) if self.pid else None
        return Element(found) if found is not None else None

    def in_front(self) -> bool:
        top = next(iter(native.on_screen()), None)
        return bool(top and top["pid"] == self.pid)

    def to_front(self) -> bool:
        w = self.window()
        if w is None:
            return False
        if w.get("AXMinimized"):
            native.set_flag(w.ref, "AXMinimized", False)
        native.raise_window(w.ref, self.pid)
        for _ in range(20):
            if self.in_front():
                return True
            time.sleep(0.1)
        return False


def wait(what, seconds: float = 3, every: float = 0.15):
    """what() as soon as it gives something, else its last answer."""
    stop = time.monotonic() + seconds
    while True:
        got = what()
        if got or time.monotonic() > stop:
            return got
        time.sleep(every)
