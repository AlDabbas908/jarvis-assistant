"""The front app's menu bar. Read closed menus and press a leaf directly, never by shortcut or position on screen."""
from __future__ import annotations

import re
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import unquote, urlsplit

from .. import working_on
from ..actions.pc import ActionError
from ..actions.screen import OFF_LIMITS
from . import native, reach

SECONDS = 1.85  # leave room for the waiting thread to wake up within two seconds
PANEL_WAIT = .45
_CHANGED = "The app or its menus changed. I left it alone."
_SLOW = "The app didn't answer in time. I couldn't verify what happened."
_ATTRS = ("AXRole", "AXTitle", "AXChildren", "AXEnabled", "AXMenuItemMarkChar", "AXMenuItemCmdChar",
          "AXMenuItemCmdModifiers", "AXMenuItemCmdVirtualKey", "AXMenuItemCmdGlyph", "AXHidden", "AXIdentifier")


@dataclass(frozen=True)
class Front:
    pid: int
    name: str
    bundle: str
    file: str


def front() -> Front:
    from AppKit import NSWorkspace

    app = NSWorkspace.sharedWorkspace().frontmostApplication()
    if not app or not app.bundleIdentifier() or not app.bundleURL():
        raise ActionError("I couldn't tell which app was in front.")
    return Front(int(app.processIdentifier()), str(app.localizedName() or ""), str(app.bundleIdentifier()),
                 Path(str(app.bundleURL().path())).stem)


# Refuse the whole app, including when its name is localised or the user is looking at a different pane.
_PRIVATE = re.compile(r"1password|passwords|passwordmanager|keychain|bitwarden|keepass|lastpass|dashlane|protonpass|nordpass|enpass|keepersecurity|"
                      r"strongbox|agilebits|roboform|safeincloud|buttercup|passbolt|passwarden|secretsapp|zohovault|passkeys?|"
                      r"systempreferences|systemsettings|terminal|iterm2|ghostty|wezterm")


def _private(name):
    return _PRIVATE.search(re.sub(r"[^a-z0-9]", "", name.casefold())) or name.casefold() in ("keeper", "secrets", "pass", "safe +")


def _allowed(app: Front):
    if not app.pid or not app.bundle or not app.name or not app.file or any(
        native.exe_of(n).removesuffix(".exe") in OFF_LIMITS or "password" in n.casefold() or _private(n) for n in (app.name, app.file, app.bundle)
    ):
        raise ActionError("I leave the menus in that app to you.")


@dataclass(frozen=True)
class Item:
    path: tuple[str, ...]
    place: tuple[int, ...]  # including unnamed AXMenu containers and separators
    enabled: bool = True
    mark: str = ""
    shortcut: str = ""
    identifier: str = ""


def _shortcut(char, modifiers, key, glyph):
    if not char and key:
        char = next((n for n, code in native.KEYS.items() if code == key), "")
    if not char and glyph:
        char = f"glyph {glyph}"
    if not char:
        return ""
    m = int(modifiers or 0)
    return "".join(symbol for bit, symbol in ((4, "⌃"), (2, "⌥"), (1, "⇧")) if m & bit) + ("" if m & 8 else "⌘") + str(char).upper()


class Access:
    """One request. A hung AX call can't hold the conversation up, or resume later and make a change."""

    def __init__(self, here):
        self.here = here
        self.left = SECONDS
        self.stop = threading.Event()

    def _within(self, job, *args):
        self.until = time.monotonic() + self.left
        result = []

        def work():
            try:
                result.append(job(*args))
            except ActionError as e:
                result.append(e)
            except Exception:  # an app can disappear, or return malformed attributes. Never repeat its words in an error.
                result.append(ActionError("I couldn't read that app's menus reliably."))

        with working_on.until_left(self.stop.set):
            thread = threading.Thread(target=work, name="Mac menus", daemon=True)
            thread.start()
            thread.join(max(0, self.until - time.monotonic()))
            self.left = self.until - time.monotonic()
            if not result:
                self.stop.set()
                raise ActionError(_SLOW)
        if isinstance(result[0], ActionError):
            raise result[0]
        return result[0]

    def _check(self):
        if self.stop.is_set() or time.monotonic() >= self.until:
            raise ActionError(_SLOW)

    def _same(self):
        if not self.here() or front() != self.app:
            raise ActionError(_CHANGED)
        self._check()

    def _root(self):
        self._same()
        a = native.ax()  # the usual Accessibility permission message
        root = a.AXUIElementCreateApplication(self.app.pid)
        a.AXUIElementSetMessagingTimeout(root, 0.5)
        return root

    def _items(self, root, wanted=None):
        """On the second read follow just the same indices, rebuilding every title along the way."""
        bar = native.get(root, "AXMenuBar")
        if not bar:
            return
        left = reach.MOST

        def walk(ref, path, place, enabled):
            nonlocal left
            self._check()
            left -= 1
            if left < 0 or len(place) > 32:
                raise ActionError("That menu is too large to check safely.")
            role, title, children, on, mark, char, modifiers, key, glyph, hidden, identifier = native.several(ref, _ATTRS)
            if not role:
                raise ActionError("I couldn't read the entire menu.")
            if hidden:
                return
            if role in ("AXMenuBarItem", "AXMenuItem"):
                if not isinstance(title, str) or not title.strip():
                    return  # separator
                # Password-manager extensions and Services may add their own commands to another app.
                if _private(title) or len(title) > 200 or re.search(r"[\x00-\x1f\u202a-\u202e\u2066-\u2069]", title):
                    return
                path += (str(title),)
                enabled = enabled and on == 1
                if role == "AXMenuItem" and not children and len(path) > 1:
                    yield Item(path, place, enabled, str(mark or ""), _shortcut(char, modifiers, key, glyph), str(identifier or "")), ref
                    return
            elif role not in ("AXMenuBar", "AXMenu"):
                return
            if wanted is None:
                for i, child in enumerate(children or ()):
                    yield from walk(child, path, place + (i,), enabled)
            elif len(place) < len(wanted.place):
                i = wanted.place[len(place)]
                if i < len(children or ()):
                    yield from walk(children[i], path, place + (i,), enabled)

        yield from walk(bar, (), (), True)

    def read(self) -> list[Item]:
        return self._within(self._read)

    def _read(self):
        self.app = front()
        _allowed(self.app)
        items = [item for item, ref in self._items(self._root())]
        self._same()
        return items

    def press(self, item: Item, name="", folder="") -> str:
        self.left = SECONDS  # the user took their time over the yes
        return self._within(self._press, item, name, folder)

    def _press(self, item, name, folder):
        root = self._root()
        if _dialog(root):
            raise ActionError("There's already a dialog open. I left it alone.")
        current, ref = next(self._items(root, item), (None, None))
        if current and current.path == item.path and not current.enabled:
            raise ActionError("It's greyed out now. The menu changed, so I left it alone.")
        if current != item:
            raise ActionError(_CHANGED)
        self._same()
        if not native.act(ref, "AXPress"):
            return "The app wouldn't press that menu item."
        # Never retry a press. A sheet may take a moment to arrive.
        until = min(self.until - .05, time.monotonic() + PANEL_WAIT)
        while True:
            if front() != self.app:
                return "I pressed it. Another app is in front now, so I stopped."
            if (dialog := _dialog(root)) is not None:
                return self._fill(root, dialog, name, folder)
            if time.monotonic() >= until:
                return "I pressed it."
            time.sleep(.05)

    def _fill(self, root, dialog, name, folder):
        """Only a save panel's own filename field and an exact, already visible, local sidebar destination."""
        said = "A dialog opened."
        if name or folder:
            fields, rows = [], []
            for n, e in enumerate(reach.Element(dialog).inside(301)):
                self._check()
                if n == 300:  # couldn't establish uniqueness
                    return said + " I've left it to you."
                if e.role == "AXTextField" and e.subrole != "AXSecureTextField" and (
                    e.get("AXIdentifier") in ("saveAsNameTextField", "NSSavePanelNameField", "NSNavSaveNameField")
                    or e.name.rstrip(":").casefold() == "save as"
                ):
                    fields.append(e)
                if folder and e.role == "AXRow" and _destination(e, folder):
                    rows.append(e)
            if len(fields) == 1:
                if name and self._still_open(root, dialog) and fields[0].write(name):
                    said += " I filled in the name."
                if folder and len(rows) == 1 and _destination(rows[0], folder) and self._still_open(root, dialog):
                    if native.set_flag(rows[0].ref, "AXSelected", True):
                        said += " I selected the folder."
        return said + " I've left the rest to you."

    def _still_open(self, root, dialog):
        same = _dialog(root) == dialog
        self._same()
        return same


def _dialog(root):
    window = native.get(root, "AXFocusedWindow") or native.get(root, "AXMainWindow")
    if window:
        role, kind, modal, children = native.several(window, ("AXRole", "AXSubrole", "AXModal", "AXChildren"))
        if role == "AXSheet" or kind in ("AXDialog", "AXSystemDialog") or modal:
            return window
        return next((e for e in children or () if native.get(e, "AXRole") == "AXSheet"), None)


def _destination(row, folder):
    url = urlsplit(str(row.get("AXURL") or ""))
    return url.scheme == "file" and not url.netloc and Path(unquote(url.path)) == Path.home() / folder
