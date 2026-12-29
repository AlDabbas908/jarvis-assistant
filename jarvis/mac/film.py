"""Pin a Mac display or a single window. No titles, pictures or sound go to the conversation."""
from __future__ import annotations

import os
import platform
import re
import time
from contextlib import contextmanager
from dataclasses import dataclass

from ..actions.pc import ActionError
from ..actions.windows import is_display
from ..windows_capture import GONE, LOCKED, PRIVATE, SECRET
from . import ask_to_allow, native

SAVED = "I saved your screen recording in Movies."
PERMISSION = ask_to_allow("record the screen", "Screen Recording")
NO_SOUND = "I need macOS 13 or later and ScreenCaptureKit for Mac sound. You can still ask for just your microphone."
SLEEP = "The Mac went to sleep or stopped responding, so I stopped."
_CHANGED = "The main screen changed, so I stopped."
_PASSWORD = re.compile(r"\b(?:passwords?|passcodes?|keychain access|1password|keepass(?:xc)?|lastpass|bitwarden|dashlane)\b", re.I)


def modern():
    version = platform.mac_ver()[0].partition(".")[0]
    return version.isdigit() and int(version) >= 13


def excluded(name, pid):
    return pid == os.getpid() or name.casefold().replace(" ", "") in {
        "jarvis", "notificationcenter", "usernotificationcenter", "python", "python3"}


def _private(app, title):
    return native.exe_of(app) in {"credentialuibroker.exe", "1password.exe", "bitwarden.exe", "keepass.exe",
                                  "keepassxc.exe", "lastpass.exe", "dashlane.exe"} or _PASSWORD.search(title)


@dataclass(frozen=True)
class Target:
    display: int
    full: tuple
    window: int = 0
    pid: int = 0


def _display():
    q = native.quartz()
    display = q.CGMainDisplayID()
    rect = q.CGDisplayBounds(display)
    return display, (0, 0, int(rect.size.width), int(rect.size.height))


def pin(name):
    if not native.may_see():
        raise ActionError(PERMISSION)
    display, full = _display()
    if name in ("screen", "area"):
        target = Target(display, full)
    else:
        row = next((w for w in native.on_screen() if name == "window" or native.exe_of(w["app"]) == name + ".exe"), None)
        if not row or excluded(row["app"], row["pid"]) or is_display(row["title"]):
            raise ActionError("Bring the window you want to the front first.")
        if _private(row["app"], row["title"]):
            raise ActionError(SECRET)
        target = Target(display, full, row["id"], row["pid"])
    Desk(target).check()
    return target


def rectangle(points, full):
    if not isinstance(points, list) or len(points) != 4 or not all(type(v) is int for v in points):
        raise ActionError("Recording cancelled.")
    x, y, a, b = points
    left, right = sorted((x, a))
    top, bottom = sorted((y, b))
    if (left < 0 or top < 0 or right > full[2] or bottom > full[3] or right - left < 8 or bottom - top < 8):
        raise ActionError("Drag a rectangle inside the main screen to record it.")
    return left, top, right, bottom


class Desk:
    def __init__(self, target):
        self.target = target
        self.crop = self.area = target.full
        self.last = time.time()
        self.allowed = []
        self.sign_pid = self.omitted = None
        self.modern = modern()

    def check(self):
        import objc

        with objc.autorelease_pool():
            self._check()
        return True

    def _check(self):
        now = time.time()
        if not 0 <= now - self.last < 5:
            raise ActionError(SLEEP)
        self.last = now
        if any(native.session_state()):
            raise ActionError(LOCKED)
        q, t = native.quartz(), self.target
        if not native.may_see():
            raise ActionError(PERMISSION)
        if _display() != (t.display, t.full):
            raise ActionError(_CHANGED)
        if q.CGDisplayIsAsleep(t.display):
            raise ActionError(SLEEP)
        system = native.ax().AXUIElementCreateSystemWide()
        element = native.get(system, "AXFocusedUIElement")
        role, subrole = native.several(element, ("AXRole", "AXSubrole")) if element is not None else (None, None)
        if subrole == "AXSecureTextField" or role == "AXSecureTextField":
            raise ActionError(SECRET)
        if not role:
            raise ActionError(PRIVATE)

        rows = q.CGWindowListCopyWindowInfo(q.kCGWindowListOptionOnScreenOnly, q.kCGNullWindowID)
        if not rows:
            raise ActionError(PRIVATE)
        allowed = []
        for row in rows:
            pid, window = int(row["kCGWindowOwnerPID"]), int(row["kCGWindowNumber"])
            app = str(row.get("kCGWindowOwnerName") or "")
            title = str(row.get("kCGWindowName") or "")
            if t.window and (window, pid) != (t.window, t.pid):
                continue
            if excluded(app, pid) or pid == self.sign_pid or title == "Jarvis Quick Ask" or is_display(title):
                if not t.window and self.modern:
                    if is_display(title) and not excluded(app, pid):
                        raise ActionError("Close my browser display before recording the screen.")
                    # A newly launched app isn't in the stream's original exclusion filter.
                    if self.omitted is not None and pid not in self.omitted and pid != self.sign_pid:
                        raise ActionError("I couldn't keep a private window out, so I stopped.")
                continue
            if _private(native._own_name(app, pid), title):
                raise ActionError(SECRET)
            allowed.append(window)
        if t.window and t.window not in allowed:
            raise ActionError(GONE)
        if not allowed:
            raise ActionError(PRIVATE)
        self.allowed = allowed

    def open(self, sound=None, *, check=None):
        if self.modern:
            from .film_stream import Stream

            try:
                return Stream(self, sound, check or self.check)
            except ImportError:
                raise ActionError("I couldn't load the Mac screen recording frameworks.") from None
        if sound:
            raise ActionError(NO_SOUND)
        return Pictures(self)


@contextmanager
def desktop(target):
    if not native.may_see():
        raise ActionError(PERMISSION)
    desk = Desk(target)
    desk.area = next(s["work"] for s in native.screens() if s["main"])
    yield desk


class Pictures:
    """macOS 12, including before ScreenCaptureKit. Composite only those window IDs just checked."""

    def __init__(self, desk):
        self.desk = desk

    def read(self):
        import av
        import numpy as np
        import objc

        q = native.quartz()
        with objc.autorelease_pool():
            left, top, right, bottom = self.desk.crop
            rect = q.CGRectNull if self.desk.target.window else q.CGRectMake(left, top, right - left, bottom - top)
            image = q.CGWindowListCreateImageFromArray(rect, self.desk.allowed,
                                                      q.kCGWindowImageBoundsIgnoreFraming | q.kCGWindowImageNominalResolution)
            if image is None or q.CGImageGetBitsPerPixel(image) != 32:
                raise ActionError("I couldn't get a picture from that screen or window.")
            width, height, stride = q.CGImageGetWidth(image), q.CGImageGetHeight(image), q.CGImageGetBytesPerRow(image)
            data = q.CGDataProviderCopyData(q.CGImageGetDataProvider(image))
            pixels = np.ndarray((height, width, 4), np.uint8, buffer=data, strides=(stride, 4, 1))
            return av.VideoFrame.from_ndarray(pixels, format="bgra")

    def close(self):
        pass
