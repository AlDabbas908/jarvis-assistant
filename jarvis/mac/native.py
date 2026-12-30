"""The few calls into macOS itself (through pyobjc): windows, keys, the mouse, the clipboard and how long since they were used.

Window positions are in points from the top left of the main screen, as macOS gives them. Seeing other
apps' window titles and pictures needs Screen Recording; pressing keys and moving windows needs
Accessibility. Both are the user's to allow, so nothing here asks for them: it says what is missing.
"""
from __future__ import annotations

import ctypes
import functools
import os
import re
import subprocess
import time

from .. import own_hand
from ..actions.pc import ActionError
from . import ask_to_allow

# macOS key codes (Carbon's kVK_...). Letters are where they are on an English keyboard, which is what shortcuts go by.
KEYS = {
    "a": 0, "s": 1, "d": 2, "f": 3, "h": 4, "g": 5, "z": 6, "x": 7, "c": 8, "v": 9, "b": 11, "q": 12, "w": 13, "e": 14, "r": 15,
    "y": 16, "t": 17, "1": 18, "2": 19, "3": 20, "4": 21, "6": 22, "5": 23, "=": 24, "9": 25, "7": 26, "-": 27, "8": 28, "0": 29,
    "]": 30, "o": 31, "u": 32, "[": 33, "i": 34, "p": 35, "enter": 36, "l": 37, "j": 38, "'": 39, "k": 40, ";": 41, "\\": 42,
    ",": 43, "/": 44, "n": 45, "m": 46, ".": 47, "tab": 48, "space": 49, "`": 50, "backspace": 51, "esc": 53,
    "delete": 117, "home": 115, "end": 119, "pageup": 116, "pagedown": 121, "left": 123, "right": 124, "down": 125, "up": 126,
    "f1": 122, "f2": 120, "f3": 99, "f4": 118, "f5": 96, "f6": 97, "f7": 98, "f8": 100, "f9": 101, "f10": 109, "f11": 103, "f12": 111,
}
MODIFIERS = {"cmd": (55, 0x100000), "shift": (56, 0x20000), "alt": (58, 0x80000), "ctrl": (59, 0x40000)}
_KEPT_FLAGS = 0x800000 | 0x200000  # arrows and F keys carry these themselves
HID = 1      # the real keyboard and mouse: what Jarvis presses himself doesn't count there
SESSION = 1  # where his own key presses go in


def _missing(e: ImportError):
    return ActionError("I'm missing a part I need for that. Run pip install -r requirements.txt, then restart me.")


def quartz():
    try:
        import Quartz
    except ImportError as e:
        raise _missing(e) from e
    return Quartz


def ax():
    """The Accessibility calls, once the user has allowed them."""
    try:
        import ApplicationServices as A
    except ImportError as e:
        raise _missing(e) from e
    if not A.AXIsProcessTrusted():
        raise ActionError(ask_to_allow("use the keyboard and other apps' windows", "Accessibility"))
    return A


def may_control() -> bool:
    try:
        ax()
        return True
    except ActionError:
        return False


def may_see() -> bool:
    try:
        return bool(quartz().CGPreflightScreenCaptureAccess())
    except ActionError:
        return False


# ---------- which windows ----------
# Mac apps by the program name the same app has on Windows, so everything that knows one knows the other.
_EXE = {
    "google chrome": "chrome.exe", "microsoft edge": "msedge.exe", "brave browser": "brave.exe", "firefox": "firefox.exe",
    "safari": "safari.exe", "arc": "arc.exe", "opera": "opera.exe", "vivaldi": "vivaldi.exe", "obsidian": "obsidian.exe",
    "finder": "explorer.exe", "microsoft word": "winword.exe", "microsoft excel": "excel.exe", "microsoft powerpoint": "powerpnt.exe",
    "microsoft outlook": "outlook.exe", "microsoft teams": "ms-teams.exe", "microsoft onenote": "onenote.exe", "code": "code.exe",
    "visual studio code": "code.exe", "steam": "steamwebhelper.exe",
    # Ones that run commands or hold passwords, by names the lists of what he keeps his hands off have.
    "terminal": "windowsterminal.exe", "iterm2": "windowsterminal.exe", "iterm": "windowsterminal.exe", "warp": "windowsterminal.exe",
    "ghostty": "windowsterminal.exe", "kitty": "windowsterminal.exe", "alacritty": "windowsterminal.exe", "wezterm": "windowsterminal.exe",
    "wezterm-gui": "windowsterminal.exe", "hyper": "windowsterminal.exe", "tabby": "windowsterminal.exe", "script editor": "powershell.exe",
    "automator": "powershell.exe", "shortcuts": "powershell.exe", "keychain access": "credentialuibroker.exe",
    "passwords": "credentialuibroker.exe", "securityagent": "credentialuibroker.exe", "coreautha": "credentialuibroker.exe",
    "universalaccessauthwarn": "credentialuibroker.exe", "usernotificationcenter": "credentialuibroker.exe",
    "installer": "mmc.exe", "disk utility": "mmc.exe", "directory utility": "mmc.exe", "migration assistant": "mmc.exe",
}


def exe_of(app: str) -> str:
    n = app.lower().strip()
    if re.match(r"1password|bitwarden|keepass|lastpass|dashlane", n):
        return re.match(r"1password|bitwarden|keepassxc|keepass|lastpass|dashlane", n)[0] + ".exe"
    return _EXE.get(n, f"{n}.exe" if n else "")


_filed: dict[tuple[int, str], str] = {}


def _own_name(app: str, pid: int) -> str:
    """macOS gives Apple's apps in its own language: "Passwörter". The app's file keeps the name the lists above know."""
    if not app or exe_of(app) != f"{app.lower().strip()}.exe":
        return app
    if (pid, app) not in _filed:
        try:
            from AppKit import NSRunningApplication

            a = NSRunningApplication.runningApplicationWithProcessIdentifier_(pid)
            file = str(a.bundleURL().path()).rsplit("/", 1)[-1].rsplit(".", 1)[0]
        except (ImportError, AttributeError):  # no such app, or not one with a file of its own
            file = app
        _filed[pid, app] = file if exe_of(file) != f"{file.lower()}.exe" else app
    return _filed[pid, app]


def on_screen(*, layers=False) -> list[dict]:
    """The ordinary windows showing on this desktop, front to back: id, pid, app, title, rect (left, top, right, bottom)."""
    Q = quartz()
    rows = Q.CGWindowListCopyWindowInfo(Q.kCGWindowListOptionOnScreenOnly | Q.kCGWindowListExcludeDesktopElements, Q.kCGNullWindowID) or []
    out = []
    for r in rows:
        b = r.get("kCGWindowBounds") or {}
        x, y, w, h = (int(b.get(k, 0)) for k in ("X", "Y", "Width", "Height"))
        layer = int(r.get("kCGWindowLayer", 0))
        if r.get("kCGWindowAlpha", 1) == 0 or not layers and (layer != 0 or w < 40 or h < 40):
            continue
        out.append({"id": int(r["kCGWindowNumber"]), "pid": int(r["kCGWindowOwnerPID"]), "app": _own_name(str(r.get("kCGWindowOwnerName") or ""), int(r["kCGWindowOwnerPID"])),
                    "title": str(r.get("kCGWindowName") or ""), "rect": (x, y, x + w, y + h)})
        if layers:  # rewind must see small windows, panels and password prompts too
            out[-1]["layer"] = layer
    return out


@functools.lru_cache(1)
def _secure_input():
    import ctypes

    check = ctypes.CDLL("/System/Library/Frameworks/Carbon.framework/Carbon").IsSecureEventInputEnabled
    check.argtypes, check.restype = [], ctypes.c_bool
    return check


def secure_input() -> bool:
    """Secure Event Input can be on even if the focused app reports an ordinary text box."""
    return _secure_input()()


def at_point(x: float, y: float) -> str:
    """The app whose window is at a point, whatever kind of window it is (a password prompt floats above the rest)."""
    Q = quartz()
    for r in Q.CGWindowListCopyWindowInfo(Q.kCGWindowListOptionOnScreenOnly | Q.kCGWindowListExcludeDesktopElements, Q.kCGNullWindowID) or []:
        b = r.get("kCGWindowBounds") or {}
        app = str(r.get("kCGWindowOwnerName") or "")
        if r.get("kCGWindowAlpha", 1) == 0 or app in ("Window Server", "Dock"):  # they cover the whole screen, unseen
            continue
        if b and b["X"] <= x < b["X"] + b["Width"] and b["Y"] <= y < b["Y"] + b["Height"]:
            return _own_name(app, int(r.get("kCGWindowOwnerPID") or 0))
    return "Finder"  # the desktop


def named_at(x: float, y: float) -> tuple[str, tuple[int, int, int, int]] | None:
    """The name of the button, menu or box at a point, and where it is. None if it has none."""
    A = ax()
    wrong, e = A.AXUIElementCopyElementAtPosition(A.AXUIElementCreateSystemWide(), x, y, None)
    if wrong or e is None:
        return None
    name = next((str(v).strip() for v in several(e, ("AXTitle", "AXDescription", "AXValue", "AXPlaceholderValue")) if isinstance(v, str) and v.strip()), "")
    return (name, rect_of(e)) if name and len(name) < 80 else None


@functools.lru_cache(1)
def _window_id_call():
    """The one call macOS has no public version of: an Accessibility window's number. Every window manager uses it."""
    import objc
    from Foundation import NSBundle

    found: dict = {}
    b = NSBundle.bundleWithPath_("/System/Library/Frameworks/ApplicationServices.framework")
    objc.loadBundleFunctions(b, found, [("_AXUIElementGetWindow", b"i^{__AXUIElement=}o^I")])
    return found["_AXUIElementGetWindow"]


def _get(element, name: str):
    wrong, value = ax().AXUIElementCopyAttributeValue(element, name, None)
    return None if wrong else value


def get(element, name: str):
    """One attribute of an element, or None."""
    return _get(element, name)


def several(element, names) -> list:
    """Several attributes in one go, which is many times faster than asking for each. None for those it hasn't got."""
    A = ax()
    wrong, values = A.AXUIElementCopyMultipleAttributeValues(element, list(names), 0, None)
    if wrong or values is None:
        return [None] * len(names)
    # One that is missing comes as an AXValue holding the error.
    error = A.kAXValueAXErrorType
    return [None if _kind(A, v) == error else v for v in values]


def _kind(A, value):
    try:
        return A.AXValueGetType(value) if "AXValue" in type(value).__name__ else 0
    except (TypeError, ValueError):
        return 0


def act(element, what: str) -> bool:
    return not ax().AXUIElementPerformAction(element, what)


def describe_yourself(pid: int):
    """Browsers, and apps built like one, only say what is on their page once a program that reads screens asks."""
    A = ax()
    app = A.AXUIElementCreateApplication(pid)
    A.AXUIElementSetMessagingTimeout(app, 2.0)
    if A.AXUIElementSetAttributeValue(app, "AXManualAccessibility", True):  # apps like Discord. Chrome and Spotify know the older way
        A.AXUIElementSetAttributeValue(app, "AXEnhancedUserInterface", True)


def main_window(pid: int):
    app = ax().AXUIElementCreateApplication(pid)
    return _get(app, "AXMainWindow") or _get(app, "AXFocusedWindow") or next(iter(_get(app, "AXWindows") or []), None)


def ax_windows(pid: int) -> dict[int, object]:
    """An app's windows by number, minimised ones too."""
    A = ax()
    app = A.AXUIElementCreateApplication(pid)
    A.AXUIElementSetMessagingTimeout(app, 1.0)  # a stuck app mustn't hold him up
    out = {}
    for w in _get(app, "AXWindows") or []:
        wrong, n = _window_id_call()(w, None)
        if not wrong:
            out[int(n)] = w
    return out


def described(window) -> dict:
    """Title, whether it is minimised or full screen, and whether it is a real window rather than a dialog."""
    away = bool(_get(window, "AXMinimized"))  # macOS calls every minimised window a dialog
    return {"title": str(_get(window, "AXTitle") or ""), "minimised": away,
            "full": bool(_get(window, "AXFullScreen")), "standard": away or _get(window, "AXSubrole") in (None, "AXStandardWindow"),
            "rect": rect_of(window)}


def rect_of(window) -> tuple[int, int, int, int]:
    A = ax()
    at, size = _get(window, "AXPosition"), _get(window, "AXSize")
    if at is None or size is None:
        return 0, 0, 0, 0
    _, p = A.AXValueGetValue(at, A.kAXValueCGPointType, None)
    _, s = A.AXValueGetValue(size, A.kAXValueCGSizeType, None)
    return int(p.x), int(p.y), int(p.x + s.width), int(p.y + s.height)


def set_rect(window, rect) -> tuple[int, int, int, int]:
    """Move and size a window. Returns where it ended up: some have a smallest size."""
    A = ax()
    at = A.AXValueCreate(A.kAXValueCGPointType, (float(rect[0]), float(rect[1])))
    size = A.AXValueCreate(A.kAXValueCGSizeType, (float(rect[2] - rect[0]), float(rect[3] - rect[1])))
    for name, value in (("AXSize", size), ("AXPosition", at), ("AXSize", size)):  # sized twice: the first may be held back by its old screen
        wrong = A.AXUIElementSetAttributeValue(window, name, value)
    if wrong and rect_of(window)[:2] != tuple(rect[:2]):
        raise ActionError("macOS won't let me move that one.")
    return rect_of(window)


def set_flag(window, name: str, on: bool) -> bool:
    return not ax().AXUIElementSetAttributeValue(window, name, on)


def raise_window(window, pid: int = 0):
    """Above its app's other windows, and with a pid, that app in front and given the keyboard."""
    A = ax()
    A.AXUIElementPerformAction(window, "AXRaise")
    if pid:
        A.AXUIElementSetAttributeValue(window, "AXMain", True)
        A.AXUIElementSetAttributeValue(A.AXUIElementCreateApplication(pid), "AXFrontmost", True)


def press_close(window) -> bool:
    button = _get(window, "AXCloseButton")
    return bool(button) and not ax().AXUIElementPerformAction(button, "AXPress")


# ---------- running apps ----------
def _processes() -> list[tuple[int, str]]:
    """(pid, program) of everything running."""
    out = subprocess.run(["ps", "-axo", "pid=,comm="], capture_output=True, text=True, errors="replace", timeout=10).stdout
    return [(int(pid), path) for pid, _, path in (line.strip().partition(" ") for line in out.splitlines()) if pid.isdigit()]


def running_apps() -> list[tuple[int, str, str]]:
    """(pid, name, path) of the apps with a Dock icon. NSWorkspace's own list only changes in a program with
    a Mac event loop, which this isn't, so each app is asked for by its process."""
    try:
        from AppKit import NSRunningApplication
    except ImportError as e:
        raise _missing(e) from e
    out = []
    for pid, program in _processes():
        if not re.search(r"\.app/Contents/MacOS/[^/]+$", program):
            continue
        a = NSRunningApplication.runningApplicationWithProcessIdentifier_(pid)
        if a is not None and a.activationPolicy() == 0 and not a.isTerminated():
            url = a.bundleURL()
            out.append((pid, str(a.localizedName() or ""), str(url.path()) if url else ""))
    return out


def quit_app(pid: int) -> bool:
    """Ask an app to quit, as Command Q does, so it can still offer to save."""
    from AppKit import NSRunningApplication

    a = NSRunningApplication.runningApplicationWithProcessIdentifier_(pid)
    return bool(a and a.terminate())


def full_screen() -> bool:
    """Whether macOS's own full screen is showing, or the app in front has put the menu bar or the Dock away. Needs no permission.
    True if macOS won't say, so that nothing comes up over a film."""
    try:
        import objc
        from AppKit import NSApplication

        if NSApplication.sharedApplication().currentSystemPresentationOptions():
            return True
        sky = ctypes.CDLL("/System/Library/PrivateFrameworks/SkyLight.framework/SkyLight")
        sky.CGSCopyManagedDisplaySpaces.restype, sky.CGSCopyManagedDisplaySpaces.argtypes = ctypes.c_void_p, [ctypes.c_int]
        got = sky.CGSCopyManagedDisplaySpaces(sky.CGSMainConnectionID())
        spaces = objc.objc_object(c_void_p=got)
        ctypes.CDLL("/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation").CFRelease(ctypes.c_void_p(got))  # spaces holds it now
        return any(d["Current Space"]["type"] != 0 for d in spaces)  # an ordinary desktop is 0
    except Exception:
        return True


def screens() -> list[dict]:
    """Each screen: name, full and work (without the menu bar and Dock) as (left, top, right, bottom), and whether it's the main one."""
    try:
        from AppKit import NSScreen
    except ImportError as e:
        raise _missing(e) from e
    all_ = list(NSScreen.screens() or [])
    if not all_:
        raise ActionError("I can't see your screens just now.")
    top = all_[0].frame().size.height  # AppKit counts up from the bottom of the main screen

    def rect(r):
        return (int(r.origin.x), int(top - r.origin.y - r.size.height), int(r.origin.x + r.size.width), int(top - r.origin.y))
    return [{"name": str(s.localizedName()), "full": rect(s.frame()), "work": rect(s.visibleFrame()), "main": i == 0} for i, s in enumerate(all_)]


# ---------- keys ----------
def press(keys: list[str]):
    """Press keys together, modifiers first: ["cmd", "shift", "s"]."""
    ax()
    Q = quartz()
    held, flags = [], 0

    def post(code, down, flags, own=False):
        e = Q.CGEventCreateKeyboardEvent(None, code, down)
        Q.CGEventSetFlags(e, flags | (Q.CGEventGetFlags(e) & _KEPT_FLAGS if own else 0))
        own_hand.moved()
        Q.CGEventPost(SESSION, e)
    try:
        for k in keys:
            if k in MODIFIERS:
                code, flag = MODIFIERS[k]
                flags |= flag
                post(code, True, flags)
                held.append((code, flag))
            else:
                post(KEYS[k], True, flags, own=True)
                time.sleep(0.01)
                post(KEYS[k], False, flags, own=True)
    finally:
        for code, flag in reversed(held):
            flags &= ~flag
            post(code, False, flags)


def type_text(text: str):
    ax()
    Q = quartz()
    for ch in text.replace("\r\n", "\n"):
        if ch in "\n\t":
            press(["enter" if ch == "\n" else "tab"])
            continue
        for down in (True, False):
            e = Q.CGEventCreateKeyboardEvent(None, 0, down)
            Q.CGEventSetFlags(e, 0)
            Q.CGEventKeyboardSetUnicodeString(e, len(ch.encode("utf-16-le")) // 2, ch)
            own_hand.moved()
            Q.CGEventPost(SESSION, e)
        time.sleep(0.004)


def media_key(which: str):
    """The play, next and previous keys, for whatever player macOS has in charge."""
    from AppKit import NSEvent

    ax()
    Q = quartz()
    code = {"play_pause": 16, "next": 17, "previous": 18}[which]
    for state in (0xA, 0xB):  # down, up
        e = NSEvent.otherEventWithType_location_modifierFlags_timestamp_windowNumber_context_subtype_data1_data2_(
            14, (0, 0), state << 8, 0, 0, None, 8, (code << 16) | (state << 8), -1)
        own_hand.moved()
        Q.CGEventPost(0, e.CGEvent())


# ---------- the mouse ----------
def pointer() -> tuple[int, int]:
    Q = quartz()
    p = Q.CGEventGetLocation(Q.CGEventCreate(None))
    return int(p.x), int(p.y)


HELD_NAMES = {"control": "ctrl", "command": "cmd", "option": "alt"}


def mouse(kind: int, x: float, y: float, button: int = 0, clicks: int = 0, held: tuple = ()):
    ax()
    Q = quartz()
    e = Q.CGEventCreateMouseEvent(None, kind, (x, y), button)
    if held:  # the click itself says which keys are down, so none is really pressed
        Q.CGEventSetFlags(e, sum(MODIFIERS[k][1] for k in {HELD_NAMES.get(k, k) for k in held}))
    if clicks:
        Q.CGEventSetIntegerValueField(e, 1, clicks)  # which click of a double click this is
    own_hand.moved()
    Q.CGEventPost(SESSION, e)


def scroll(lines: int):
    ax()
    Q = quartz()
    own_hand.moved()
    Q.CGEventPost(SESSION, Q.CGEventCreateScrollWheelEvent(None, 1, 1, lines))


# ---------- the user's own hands ----------
def session_state() -> tuple[bool, bool]:
    """(locked, away from the console), including fast user switching."""
    q = quartz()
    session = q.CGSessionCopyCurrentDictionary() or {}
    console = session.get(getattr(q, "kCGSessionOnConsoleKey", "kCGSSessionOnConsoleKey"))
    logged_in = session.get(getattr(q, "kCGSessionLoginDoneKey", "kCGSSessionLoginDoneKey"))
    remote = session.get("kCGSSessionRemoteKey") or session.get("kCGSessionRemoteKey")
    return bool(session.get("CGSSessionScreenIsLocked")), not (console and logged_in) or bool(remote)


def idle_seconds() -> float:
    """Since the real keyboard, mouse or trackpad was last used."""
    return float(quartz().CGEventSourceSecondsSinceLastEventType(HID, 0xFFFFFFFF))


def esc_down() -> bool:
    return bool(quartz().CGEventSourceKeyState(HID, KEYS["esc"]))


def key_down(key: str) -> bool:
    return bool(quartz().CGEventSourceKeyState(HID, KEYS[key]))


def button_down() -> bool:
    Q = quartz()
    return any(Q.CGEventSourceButtonState(HID, b) for b in (0, 1))


def clicks() -> int:
    """How many real clicks there have been, to compare with an earlier count."""
    Q = quartz()
    return sum(int(Q.CGEventSourceCounterForEventType(HID, kind)) for kind in (1, 3))


def presses() -> int:
    """How many real key presses and clicks there have been, to compare with an earlier count."""
    Q = quartz()
    return sum(int(Q.CGEventSourceCounterForEventType(HID, kind)) for kind in (1, 3, 10, 25))


# ---------- the clipboard ----------
TEXT = "public.utf8-plain-text"
PNG, TIFF, FILE = "public.png", "public.tiff", "public.file-url"
PASSING = "org.nspasteboard.TransientType"  # clipboard histories leave this out
SECRET = {PASSING, "org.nspasteboard.ConcealedType", "org.nspasteboard.AutoGeneratedType", "com.agilebits.onepassword", "com.typeit4me.clipping",
          "de.petermaurer.TransientPasteboardType", "Pasteboard generator type"}  # and these, as password managers mark what they copy


def _board():
    try:
        from AppKit import NSPasteboard
    except ImportError as e:
        raise _missing(e) from e
    return NSPasteboard.generalPasteboard()


def clip_count() -> int:
    return int(_board().changeCount())


def clip_text() -> str:
    return str(_board().stringForType_(TEXT) or "")


def clip_open() -> bool:
    """Whether the clipboard can be read without macOS asking the user each time (from macOS 15.4). One that has never asked is
    read once, which puts Jarvis on the list in System Settings."""
    board = _board()
    return not hasattr(board, "accessBehavior") or int(board.accessBehavior()) in (0, 2)  # default, ask, always allow, always deny


def clip_kinds() -> list[str]:
    return [str(kind) for item in _board().pasteboardItems() or [] for kind in item.types()]


def clip_data(kind: str) -> bytes:
    data = _board().dataForType_(kind)
    return bytes(data) if data is not None else b""


def clip_each(kind: str) -> list[str]:
    """What each thing on the clipboard has of this kind, as text."""
    return [str(s) for item in _board().pasteboardItems() or [] if (s := item.stringForType_(kind))]


def clip_save(most: int) -> list[dict]:
    """Everything on the clipboard, item by item, as {kind: bytes}."""
    out, size = [], 0
    for item in _board().pasteboardItems() or []:
        kept = {}
        for kind in item.types():
            data = item.dataForType_(kind)
            if data is not None:
                kept[str(kind)] = bytes(data)
                size += len(kept[str(kind)])
            if size > most:
                raise ActionError("There's too much on the clipboard to keep it safe.")
        out.append(kept)
    return out


def clip_write(items: list[dict]):
    from AppKit import NSPasteboardItem
    from Foundation import NSData

    made = []
    for kept in items:
        item = NSPasteboardItem.alloc().init()
        for kind, data in kept.items():
            item.setData_forType_(NSData.dataWithBytes_length_(data, len(data)), kind)
        made.append(item)
    board = _board()
    board.clearContents()
    if made and not board.writeObjects_(made):
        raise ActionError("macOS wouldn't let me use the clipboard.")
    return int(board.changeCount())


# ---------- locking ----------
def lock():
    """The lock screen at once. macOS has no public call for it; this is the one its own menu uses."""
    import ctypes

    ctypes.CDLL("/System/Library/PrivateFrameworks/login.framework/Versions/Current/login").SACLockScreenImmediate()


def mine(pid: int) -> bool:
    return pid == os.getpid()
