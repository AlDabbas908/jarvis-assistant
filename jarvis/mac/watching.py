"""What sees the user's hands on a Mac, for "watch me" (shown_watch.py): the same methods as WindowsLook.

macOS shows a program each click and key press as it goes by, once the user has allowed that. He only listens: nothing is held
up or changed. In a password box macOS itself keeps the keys back from everyone.
"""
from __future__ import annotations

import io
import tempfile
import threading
from pathlib import Path

from ..actions.pc import ActionError
from ..actions.windows import BROWSERS, HIS_APP, Window, is_display
from ..shown_watch import MOST_VALUE, Front, Spot
from . import ask_to_allow, native, osa

LEFT_DOWN, LEFT_UP, RIGHT_DOWN, RIGHT_UP, KEY, WHEEL = 1, 2, 3, 4, 10, 22
_NAMES = {code: name for name, code in native.KEYS.items()}
_SPECIAL = {"enter", "tab", "esc", "backspace", "delete", "home", "end", "pageup", "pagedown", "up", "down", "left", "right", *(f"f{i}" for i in range(1, 13))}
_KINDS = {"AXButton": "button", "AXMenuButton": "button", "AXPopUpButton": "combobox", "AXLink": "link", "AXMenuItem": "menuitem", "AXMenuBarItem": "menuitem", "AXCheckBox": "checkbox",
          "AXRadioButton": "radio", "AXComboBox": "combobox", "AXTextField": "edit", "AXTextArea": "edit", "AXImage": "image", "AXStaticText": "text", "AXRow": "row", "AXCell": "row",
          "AXSlider": "slider", "AXWebArea": "document", "AXDisclosureTriangle": "button"}
_PRESSED = {"button", "link", "menuitem", "checkbox", "radio", "combobox", "edit", "row", "slider"}
_ASKED = ("AXRole", "AXSubrole", "AXTitle", "AXDescription", "AXPlaceholderValue")


def pressed(code: int, flags: int) -> tuple | None:
    """What a key press comes to: ("key", "cmd+s"), ("key", "enter") or ("text",). As Keys on Windows."""
    with_ = [name for name, (_, flag) in native.MODIFIERS.items() if flags & flag]
    name = _NAMES.get(code, "")
    if name in _SPECIAL:
        return "key", "+".join([*with_, {"pageup": "page up", "pagedown": "page down"}.get(name, name)])
    if {"cmd", "ctrl"} & set(with_):  # Option with a letter types one
        return ("key", "+".join([*with_, name])) if name else None
    return ("text",)


class MacLook:
    def __init__(self):
        self._loop = None
        self._thread: threading.Thread | None = None
        self._asked: set[int] = set()
        self.listing = False
        from .desktop import MacDesktop

        self.desktop = MacDesktop(None)

    # ---------- the hands ----------
    def start(self, put):
        native.ax()  # says what to allow, if it isn't
        started, wrong = threading.Event(), []
        self._thread = threading.Thread(target=self._listen, args=(put, started, wrong), name="event tap", daemon=True)
        self._thread.start()
        if not started.wait(5) or wrong:
            raise ActionError(ask_to_allow("see your clicks and shortcuts", "Input Monitoring"))
        try:
            finish = "do the rest" if self.listing else "done"
            osa(f'display notification "Say “Hey Jarvis, {finish}” when you have finished." with title "Jarvis is watching what you do"')
        except ActionError:
            pass  # his display and his voice say so too

    def stop(self):
        if self._loop is not None:
            native.quartz().CFRunLoopStop(self._loop)
            self._thread.join(2)

    def _listen(self, put, started: threading.Event, wrong: list):
        Q = native.quartz()
        tap = None

        def heard(proxy, kind, event, _):
            try:
                if kind in (0xFFFFFFFE, 0xFFFFFFFF):  # macOS switched it off, for being slow
                    Q.CGEventTapEnable(tap, True)
                elif kind == KEY:
                    if not Q.CGEventGetIntegerValueField(event, 8):  # a key held down says so again and again
                        what = pressed(Q.CGEventGetIntegerValueField(event, 9), Q.CGEventGetFlags(event))
                        if what:
                            put(*what)
                elif kind == WHEEL:
                    lines = Q.CGEventGetIntegerValueField(event, 11)
                    if lines:
                        put("wheel", -lines)
                else:
                    p = Q.CGEventGetLocation(event)
                    put("down" if kind in (LEFT_DOWN, RIGHT_DOWN) else "up", int(p.x), int(p.y), *({LEFT_DOWN: ["left"], RIGHT_DOWN: ["right"]}.get(kind, [])))
            except Exception as e:
                print(f"(watching: {e.__class__.__name__}: {e})")
            return event
        mask = sum(1 << k for k in (LEFT_DOWN, LEFT_UP, RIGHT_DOWN, RIGHT_UP, KEY, WHEEL))
        tap = Q.CGEventTapCreate(1, 1, 1, mask, heard, None)  # this session, after the others, only listening
        if tap is None:
            wrong.append("no tap")
            started.set()
            return
        self._loop = Q.CFRunLoopGetCurrent()
        Q.CFRunLoopAddSource(self._loop, Q.CFMachPortCreateRunLoopSource(None, tap, 0), Q.kCFRunLoopCommonModes)
        Q.CGEventTapEnable(tap, True)
        started.set()
        Q.CFRunLoopRun()
        Q.CGEventTapEnable(tap, False)

    # ---------- what is there ----------
    def ready(self):
        self.focus()

    def window(self, x: int | None = None, y: int | None = None) -> Front:
        from .pc import own_window

        there = native.on_screen()
        w = next((w for w in there if x is None or w["rect"][0] <= x < w["rect"][2] and w["rect"][1] <= y < w["rect"][3]), None)
        if x is not None:
            over = native.exe_of(native.at_point(x, y))  # a password prompt floats above the ordinary windows
            if not w or native.exe_of(w["app"]) != over:
                w = next((v for v in there if native.exe_of(v["app"]) == over), None)
                if not w:
                    return Front(0, "", over)
        if not w:
            return Front()
        exe = native.exe_of(w["app"])
        if w["pid"] not in self._asked and (exe in BROWSERS or exe in ("discord.exe", "slack.exe", "spotify.exe")):
            self._asked.add(w["pid"])
            native.describe_yourself(w["pid"])
        return Front(w["id"], w["title"], exe, own=own_window(w) or (exe in BROWSERS | {HIS_APP} and is_display(w["title"])))

    def page(self, front: Front) -> Front:
        if front.exe not in BROWSERS | {"safari.exe"} or front.address or front.private:
            return front
        page = self.desktop.page(Window(front.id, front.title, front.exe))
        front.private, front.address = page is None, page.address if page else ""
        return front

    def controls(self, window, kinds, limit):
        """Walk by role and children only. Don't request AXValue from a text field."""
        pid = next((w["pid"] for w in native.on_screen() if w["id"] == window), 0)
        top = native.ax_windows(pid).get(window) if pid else None
        waiting, seen, found = [top] if top is not None else [], 0, []
        while waiting:
            ref = waiting.pop()
            seen += 1
            if seen > 6000 or len(found) > limit:
                return []
            role, children = native.several(ref, ("AXRole", "AXChildren"))
            if _KINDS.get(role) in kinds:
                found.append(self._spot(ref))
            waiting.extend(reversed(children or []))
        return found

    def at(self, x: int, y: int) -> Spot:
        A = native.ax()
        wrong, e = A.AXUIElementCopyElementAtPosition(A.AXUIElementCreateSystemWide(), float(x), float(y), None)
        if wrong or e is None:
            return Spot()
        first = self._spot(e)
        spot = first
        for _ in range(5):  # the button a word is on, rather than the word
            if spot.kind in _PRESSED:
                return spot if spot.name else Spot(first.name, spot.kind, spot.secret, spot.edit, spot.key, spot.ref)
            e = native.get(e, "AXParent")
            if e is None:
                break
            spot = self._spot(e)
        return first

    def focus(self) -> Spot | None:
        A = native.ax()
        e = native.get(A.AXUIElementCreateSystemWide(), "AXFocusedUIElement")
        return self._spot(e) if e is not None else None

    def _spot(self, e) -> Spot:
        role, sub, title, about, hint = native.several(e, _ASKED)
        kind, secret = _KINDS.get(role or "", ""), sub == "AXSecureTextField"
        name = next((v for v in (title, about, hint, native.get(e, "AXValue") if role == "AXStaticText" else "") if isinstance(v, str) and v.strip()), "")
        return Spot(name, kind, secret, secret or kind == "edit" or role == "AXComboBox", hash(e), e)

    def value(self, spot: Spot) -> str | None:
        """What a box says. Never asked of a box for a password."""
        if spot.secret or native.get(spot.ref, "AXSubrole") == "AXSecureTextField":
            return None
        got = native.get(spot.ref, "AXValue")
        return got[:MOST_VALUE] if isinstance(got, str) else None

    def picture(self, x: int, y: int) -> bytes | None:
        from PIL import ImageDraw

        from .screen import _picture

        w, h = 280, 180
        with tempfile.TemporaryDirectory(prefix="jarvis-watch-") as tmp:
            try:
                img = _picture(Path(tmp) / "around.png", f"-R{max(0, x - w)},{max(0, y - h)},{2 * w},{2 * h}")
            except ActionError:
                return None
        scale = img.width / (2 * w)
        cx, cy = min(x, w) * scale, min(y, h) * scale
        ImageDraw.Draw(img).ellipse((cx - 22 * scale, cy - 22 * scale, cx + 22 * scale, cy + 22 * scale), outline=(255, 0, 0), width=4)
        out = io.BytesIO()
        img.save(out, "JPEG", quality=85)
        return out.getvalue()


def called_at(x: int, y: int) -> tuple[str, str]:
    """(name, kind) of what is at a point, as on Windows."""
    try:
        spot = MacLook().at(x, y)
        return spot.name, spot.kind
    except Exception:
        return "", ""
