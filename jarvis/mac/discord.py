"""Discord's window on a Mac: the same methods as DiscordWindow, through macOS's accessibility tools."""
from __future__ import annotations

from ..actions.discord import parse_person
from ..actions.pc import ActionError
from .reach import App, Element, wait

BOXES = ("AXTextField", "AXTextArea", "AXComboBox", "AXSearchField")
NAMES = ("Discord", "Discord PTB", "Discord Canary")


class MacDiscordWindow:
    def __init__(self):
        self.app = App("Discord")

    def find(self) -> bool:
        for name in NAMES:
            if self.app.name != name:
                self.app = App(name)
            if self.app.find():
                return True
        return False

    def to_front(self) -> bool:
        return self.app.to_front()

    def in_front(self) -> bool:
        return self.app.in_front()

    def _all(self, like: str = "", role=BOXES, id: str = "") -> list[Element]:
        w = self.app.window()
        return list(w.every(like, role, id)) if w else []

    def ready(self) -> bool:
        """Past the loading screen, and signed in: the box for a message or the list of servers is there."""
        w = self.app.window()
        return bool(w and any(e.id.startswith(("guildsnav", "private-channels", "channels", "chat-messages")) or
                              e.name.lower() in ("servers", "servers sidebar", "direct messages") for e in w.inside()))

    def wait_ready(self):
        if not wait(self.ready, 8, 0.3):
            raise ActionError("Discord isn't showing me its window. Is it signed in?")

    def _switcher(self) -> Element | None:
        return next(iter(self._all("(?i)quick switcher")), None)

    def switcher_open(self) -> bool:
        return self._switcher() is not None

    def query(self) -> str:
        e = self._switcher()
        return e.text if e else ""

    def _items(self) -> list[Element]:
        return [e for e in self._all("", "", "quick-switcher") if parse_person(e.name) or e.role in ("AXStaticText", "AXRow", "AXCell", "AXButton")]

    def results(self) -> list[str]:
        return [e.name for e in self._items()]

    def chosen(self) -> str:
        return next((e.name for e in self._items() if e.get("AXFocused") or e.get("AXSelected")), "")

    def pick(self, username: str) -> bool:
        """Press the result for this person, which opens the chat with them."""
        e = next((e for e in self._items() if (parse_person(e.name) or ("", ""))[1].lower() == username.lower()), None)
        return bool(e and e.press())

    def _box(self) -> Element | None:
        return next(iter(self._all("(?i)^message ")), None)

    def box_name(self) -> str:
        e = self._box()
        return e.name if e else ""

    def box_focused(self) -> bool:
        e = self._box()
        return bool(e and e.get("AXFocused")) and self.in_front()

    def focus_box(self):
        e = self._box()
        if e and not e.get("AXFocused"):
            e.focus()

    def box_text(self) -> str:
        e = self._box()
        return e.text.strip("\ufeff\n") if e else ""
