"""What rewind.py sees of the screen: a picture of the monitor in use, or none at all if anything private could be on it.

It has to be sure of everything that shows there. A private window, a password manager, a sign-in or payment page, a browser whose
address can't be read, a box of some program's own in front, the cursor in a password box: any of them, and there is no picture.
Blacking out a part would be one mistake away from keeping it. All of it is asked again once the picture is taken.
"""
from __future__ import annotations

import threading

from .actions.front_text import local_file
from .actions.windows import BROWSERS, is_display, screen_of, web_address
from .shown_watch import SECRET, Front

VAULTS = {"protonpass", "enpass", "nordpass", "roboform", "keeper", "keeperpasswordmanager", "passwordsafe", "pwsafe", "authenticator", "authy", "authydesktop", "ledgerlive"}  # besides screen.OFF_LIMITS


def _overlap(a, b) -> bool:
    return min(a[2], b[2]) - max(a[0], b[0]) > 4 and min(a[3], b[3]) - max(a[1], b[1]) > 4


def showing(windows: list, screen) -> list:
    """The windows that can be seen on a monitor, the front one first. Only a maximised one surely hides what is behind it: others may
    have holes, or be see-through."""
    out = []
    for w in windows:
        if not w.minimised and _overlap(w.rect, screen.full):
            out.append(w)
            if w.maximised and not w.on_top:
                break
    return out


def safe_focus(spot) -> bool:
    return spot is not None and spot.ref is not None and not spot.is_secret and not SECRET.search(spot.name or "")


def hidden(w, leave_out, address="") -> bool:
    """Shared by Windows and Mac. A browser must positively identify a normal page."""
    if is_display(w.title) or SECRET.search(w.title):
        return True
    front = Front(w.id, w.title, w.exe)
    if front.program in VAULTS:
        return True
    if w.exe in BROWSERS:
        if not web_address(address) and not local_file(address):
            return True
        front.address = web_address(address)
    told = f"{w.title} {front.program} {address}".lower()
    return bool(front.hidden) or any(word in told for word in leave_out)


class RewindEyes:
    def __init__(self, desktop, *, front=None, focus=None, grab=None, unlocked=None, leave_out=()):
        """desktop: windows.Desktop. The rest are Windows' own unless a test gives them. leave_out: words in a title, a program or an address."""
        self.desktop, self.leave_out = desktop, [str(w).lower() for w in leave_out if str(w).strip()]
        self._front, self._focus = front or self._real_front, focus or self._real_focus
        self._grab, self._unlocked = grab or self._real_grab, unlocked or self._real_unlocked
        self._mine = threading.local()  # Windows' accessibility tools may only be used on the thread they were made on

    def see(self):
        """(a picture, the front window's title), or None if there is nothing to keep."""
        before = self._safe()
        if before is None:
            return None
        picture = self._grab(before[0])
        return (picture, before[1]) if picture is not None and self._safe() == before else None

    def _safe(self):
        """(where the monitor is, the front window's title, all that shows there), or None if something there isn't to be kept, or can't be told."""
        if not self._unlocked():
            return None
        windows = self.desktop.windows(own=None)
        front = next((w for w in windows if w.id == self._front() and not w.minimised), None)
        if front is None:  # the desktop, or a box a program or the browser has put up: a saved password, a permission
            return None
        screen = screen_of(front, self.desktop.screens())
        seen = showing(windows, screen)
        if front not in seen or any(self._hidden(w) for w in seen):
            return None
        spot = self._focus()
        if not safe_focus(spot):  # its "show password" button counts too
            return None
        return screen.full, front.title, tuple((w.id, w.title, w.rect) for w in seen)

    def _hidden(self, w) -> bool:
        page = self.desktop.page(w) if w.exe in BROWSERS else None
        return hidden(w, self.leave_out, page.address if page else "")

    # ---------- Windows ----------
    @staticmethod
    def _real_unlocked() -> bool:
        from .windows_capture import _unlocked

        return _unlocked()

    @staticmethod
    def _real_front() -> int:
        import win32gui

        return win32gui.GetForegroundWindow()

    def _real_focus(self):
        from .actions.watching import WindowsLook

        look = getattr(self._mine, "look", None)
        if look is None:
            look = WindowsLook(self.desktop.pc)
            look._uia, look._mod = look._see._start()
            self._mine.look = look
        return look.focus()

    def _real_grab(self, box):
        from PIL import ImageGrab

        with self.desktop._pixels():
            try:
                return ImageGrab.grab(bbox=box, all_screens=True).convert("RGB")
            except OSError:  # Windows is asking for a password or permission
                return None


def pictures_folder():
    """The user's Pictures, wherever Windows has it."""
    from pathlib import Path

    try:
        from win32com.shell import shell

        return Path(shell.SHGetKnownFolderPath(shell.FOLDERID_Pictures, 0, None))
    except Exception:
        return Path.home() / "Pictures"
