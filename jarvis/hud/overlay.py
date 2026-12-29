"""A slim strip over other windows while Jarvis has the mouse and the HUD is minimised.

It says what he is doing and how to stop him, and rings the spot he is about to click. Clicks
pass straight through it, it never takes the focus, and Windows leaves it out of screenshots,
so neither the user's work nor Jarvis's own view of the screen is disturbed. If Windows can't
leave it out (before Windows 10 version 2004), it isn't shown at all.

It also draws the circle that shows the user where to click themselves (point and unpoint, for show_how.py). That stays
until it is taken down, whatever else comes and goes here, and is all of this that a Mac has (mac/overlay.py).

It runs as its own small process (python -m jarvis.hud.overlay), told what to show as lines of
JSON on stdin, so nothing that goes wrong in it can reach Jarvis. It ends when Jarvis does.
"""
from __future__ import annotations

import json
import math
import subprocess
import sys
import threading


class Overlay:
    """Jarvis's end of it. Every call is safe to make anywhere: off Windows they do nothing."""

    def __init__(self, command: list[str] | None = None):
        self.command = command or [sys.executable, "-m", "jarvis.hud.overlay"]
        self.available = command is not None or sys.platform == "win32"
        self.can_point = self.available or sys.platform == "darwin"
        self._proc: subprocess.Popen | None = None
        self._lock = threading.Lock()
        self.keep_off = lambda: False  # true over a game with an anti-cheat: nothing new is drawn then (see gaming.py)

    def say(self, text: str, x: float | None = None, y: float | None = None, hint: str = ""):
        """x, y: the spot to ring, as shares of the main monitor's width and height. hint: what to say instead of how to stop him."""
        self._send({"text": text[:140], "x": x, "y": y, **({"hint": hint} if hint else {})})

    def hide(self):
        if self._proc:
            self._send({"hide": True})

    def point(self, box, text: str = ""):
        """Circle a place on the screen until unpoint(), with a few words beside it. box: left, top, right and bottom, as the mouse goes, on
        any monitor. None: only the words, at the top of the main one."""
        if self.can_point:
            self._send({"circle": [round(v) for v in box] if box else None, "text": text[:160]}, pointing=True)

    def presenter(self, program: str, clock: str):
        """On Mac, only on a positively identified presenter display."""
        self._send({"presenter": program, "text": clock}, pointing=True)

    def unpoint(self):
        if self._proc:
            self._send({"uncircle": True}, pointing=True)

    def _send(self, message: dict, pointing: bool = False):
        if not (self.available or pointing and self.can_point):
            return
        if not ("hide" in message or "uncircle" in message) and self.keep_off():
            return
        with self._lock:
            try:
                if self._proc is None:
                    flags = {"creationflags": subprocess.CREATE_NO_WINDOW} if sys.platform == "win32" else {}
                    self._proc = subprocess.Popen(self.command, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
                                                  stderr=subprocess.DEVNULL, **flags)
                self._proc.stdin.write((json.dumps(message) + "\n").encode("utf-8"))
                self._proc.stdin.flush()
            except (OSError, ValueError):  # it couldn't start, or has gone: carry on without
                self.available = self.can_point = False

    def close(self):
        """End the process that draws. It is started again if there is something to show."""
        with self._lock:
            proc, self._proc = self._proc, None
            if proc:
                try:
                    proc.stdin.close()
                    proc.wait(3)
                except (OSError, ValueError, subprocess.TimeoutExpired):
                    proc.kill()


def outline(w: float, h: float, pad: float) -> list[tuple[float, float]]:
    """The points of a ring round a w by h box whose top left corner is at (pad, pad): a circle round a small thing, longer with round ends round a wide one."""
    w, h, grow = w + pad * 1.2, h + pad * 1.2, pad * 0.4
    r = min(w, h) / 2
    points = []
    for cx, cy, start in ((w - r, h - r, 0), (r, h - r, 90), (r, r, 180), (w - r, r, 270)):
        points += [(grow + cx + r * math.cos(math.radians(start + a)), grow + cy + r * math.sin(math.radians(start + a))) for a in range(0, 91, 6)]
    return points + points[:1]


def beside(box, size: tuple[int, int], screen, gap: int) -> tuple[int, int]:
    """Where the words go: under the circle, or over it when there is no room, and all on the screen."""
    left, top, right, bottom = screen
    x = min(max(left + gap, (box[0] + box[2] - size[0]) // 2), right - size[0] - gap)
    y = box[3] + 2 * gap
    if y + size[1] > bottom - gap:
        y = max(top + gap, box[1] - 2 * gap - size[1])
    return round(x), round(y)


def main():
    if sys.platform == "darwin":
        from ..mac.overlay import main as on_a_mac

        return on_a_mac()
    if sys.platform != "win32":
        return
    windows()


def windows():
    """Drawn with Windows' own calls. Tk takes the focus for a moment as it makes a window, which closes an open menu: the very thing the user
    was just told to click in."""
    import ctypes
    import queue
    from ctypes import wintypes as w

    LRESULT, HANDLE, n = ctypes.c_ssize_t, ctypes.c_void_p, ctypes.c_int
    PROC = ctypes.WINFUNCTYPE(LRESULT, HANDLE, w.UINT, ctypes.c_size_t, ctypes.c_ssize_t)

    class Kind(ctypes.Structure):  # WNDCLASSW
        _fields_ = [("style", w.UINT), ("proc", PROC), ("extra", n), ("window_extra", n), ("instance", HANDLE), ("icon", HANDLE),
                    ("cursor", HANDLE), ("brush", HANDLE), ("menu", w.LPCWSTR), ("name", w.LPCWSTR)]

    class Monitor(ctypes.Structure):  # MONITORINFO
        _fields_ = [("size", w.DWORD), ("all", w.RECT), ("work", w.RECT), ("flags", w.DWORD)]

    class Paint(ctypes.Structure):  # PAINTSTRUCT
        _fields_ = [("dc", HANDLE), ("erase", w.BOOL), ("rect", w.RECT), ("restore", w.BOOL), ("update", w.BOOL), ("reserved", ctypes.c_byte * 32)]

    u, g = ctypes.WinDLL("user32"), ctypes.WinDLL("gdi32")

    def call(dll, name, result, *arguments):
        f = getattr(dll, name)
        f.restype, f.argtypes = result, arguments
        return f
    rect, points = ctypes.POINTER(w.RECT), ctypes.POINTER(w.POINT)
    default = call(u, "DefWindowProcW", LRESULT, HANDLE, w.UINT, ctypes.c_size_t, ctypes.c_ssize_t)
    create = call(u, "CreateWindowExW", HANDLE, w.DWORD, w.LPCWSTR, w.LPCWSTR, w.DWORD, n, n, n, n, HANDLE, HANDLE, HANDLE, HANDLE)
    place = call(u, "SetWindowPos", w.BOOL, HANDLE, HANDLE, n, n, n, n, w.UINT)
    post = call(u, "PostMessageW", w.BOOL, HANDLE, w.UINT, ctypes.c_size_t, ctypes.c_ssize_t)
    timer, no_timer = call(u, "SetTimer", ctypes.c_size_t, HANDLE, ctypes.c_size_t, w.UINT, HANDLE), call(u, "KillTimer", w.BOOL, HANDLE, ctypes.c_size_t)
    again = call(u, "InvalidateRect", w.BOOL, HANDLE, rect, w.BOOL)
    inside = call(u, "GetClientRect", w.BOOL, HANDLE, rect)
    write, fill = call(u, "DrawTextW", n, HANDLE, w.LPCWSTR, n, rect, w.UINT), call(u, "FillRect", n, HANDLE, rect, HANDLE)
    begin, end = (call(u, f, r, HANDLE, ctypes.POINTER(Paint)) for f, r in (("BeginPaint", HANDLE), ("EndPaint", w.BOOL)))
    see_through = call(u, "SetLayeredWindowAttributes", w.BOOL, HANDLE, w.DWORD, w.BYTE, w.DWORD)
    leave_out = call(u, "SetWindowDisplayAffinity", w.BOOL, HANDLE, w.DWORD)
    monitor_of, about = call(u, "MonitorFromRect", HANDLE, rect, w.DWORD), call(u, "GetMonitorInfoW", w.BOOL, HANDLE, ctypes.POINTER(Monitor))
    font = call(g, "CreateFontW", HANDLE, *[n] * 5, *[w.DWORD] * 8, w.LPCWSTR)
    pen, brush = call(g, "CreatePen", HANDLE, n, n, w.DWORD), call(g, "CreateSolidBrush", HANDLE, w.DWORD)
    use, drop = call(g, "SelectObject", HANDLE, HANDLE, HANDLE), call(g, "DeleteObject", w.BOOL, HANDLE)
    line, ink, bare = call(g, "Polyline", w.BOOL, HANDLE, points, n), call(g, "SetTextColor", w.DWORD, HANDLE, w.DWORD), call(g, "SetBkMode", n, HANDLE, n)
    like, page = call(g, "CreateCompatibleDC", HANDLE, HANDLE), call(g, "CreateCompatibleBitmap", HANDLE, HANDLE, n, n)
    copy, no_dc = call(g, "BitBlt", w.BOOL, HANDLE, n, n, n, n, HANDLE, n, n, w.DWORD), call(g, "DeleteDC", w.BOOL, HANDLE)
    call(u, "SetProcessDpiAwarenessContext", w.BOOL, HANDLE)(HANDLE(-4))  # real pixels, as in screen.py

    wide, high = u.GetSystemMetrics(0), u.GetSystemMetrics(1)
    scale = max(1.0, high / 1080)
    HIDE = 0x80 | 0x1 | 0x2 | 0x10  # not moved, not activated
    CLEAR, DARK, GOLD, WHITE, GREY, UNDER = 0x030201, 0x080A0D, 0x48B5F7, 0xDCECF6, 0x8CA4B3, 0x0A1014  # blue, green, red. CLEAR is see-through
    TOLD, PAINT, TIMER = 0x8001, 0x0F, 0x113
    clear, dark, gold = brush(CLEAR), brush(DARK), brush(GOLD)
    plain, bold, small = (font(-round(size * scale), 0, 0, 0, weight, 0, 0, 0, 1, 0, 0, 5, 0, "Bahnschrift") for size, weight in ((17, 400), (17, 700), (14, 400)))
    pad, edge = round(12 * scale), max(1, round(scale))
    d = round(64 * scale)
    told: queue.Queue = queue.Queue()
    drawn: dict = {}  # window: what is drawn in it, ("ring", points, widths) or ("words", [(text, font, colour, where, how)])
    beat = [0]
    memory = like(None)  # to measure words in

    def size_of(text, f, width=0):
        r = w.RECT(0, 0, width, 0)
        old = use(memory, f)
        write(memory, text, -1, ctypes.byref(r), how(text, width) | 0x400)  # only measured
        use(memory, old)
        return r.right - r.left, r.bottom - r.top

    def how(text, width):
        first = next((c for c in text if c.isalpha()), "")
        right = 0x2 | 0x20000 if "\u0600" <= first <= "\u06ff" else 0  # Arabic, from the right
        return 0x800 | right | (0x10 | 0x2000 if width else 0x20)  # "&" as it is, and wrapped or on one line

    def paint(window):
        p, r = Paint(), w.RECT()
        dc = begin(window, ctypes.byref(p))
        inside(window, ctypes.byref(r))
        back, sheet = like(dc), page(dc, max(1, r.right), max(1, r.bottom))  # drawn aside and copied, so that it never flickers
        old = use(back, sheet)
        what = drawn.get(window)
        fill(back, ctypes.byref(r), gold if what and what[0] == "words" else clear)
        if what and what[0] == "words":
            fill(back, ctypes.byref(w.RECT(edge, edge, r.right - edge, r.bottom - edge)), dark)
            bare(back, 1)
            for text, f, colour, where, manner in what[1]:
                before = use(back, f)
                ink(back, colour)
                write(back, text, -1, ctypes.byref(w.RECT(*where)), manner)
                use(back, before)
        elif what:
            at = (w.POINT * len(what[1]))(*[(round(x), round(y)) for x, y in what[1]])
            for width, colour in what[2]():
                stroke = pen(0, width, colour)
                before = use(back, stroke)
                line(back, at, len(at))
                use(back, before)
                drop(stroke)
        copy(dc, 0, 0, r.right, r.bottom, back, 0, 0, 0xCC0020)
        use(back, old)
        drop(sheet)
        no_dc(back)
        end(window, ctypes.byref(p))

    def show(window, x, y, width, height):
        again(window, None, False)
        place(window, HANDLE(-1), round(x), round(y), round(width), round(height), 0x10 | 0x40)  # above everything, shown, never activated

    def hide(*those):
        for window in those:
            place(window, None, 0, 0, 0, 0, HIDE)

    def swelling():
        swell = 0.5 + 0.5 * math.sin(beat[0] / 24 * 2 * math.pi)
        return (round((7 + 3 * swell) * scale), UNDER), (round((3 + 3 * swell) * scale), GOLD)  # the dark one is for a white page

    def point(box, text):
        if box:
            m = round(16 * scale)
            width, height = box[2] - box[0], box[3] - box[1]
            drawn[circle] = ("ring", outline(width, height, m), swelling)
            show(circle, box[0] - m, box[1] - m, width + 2 * m, height + 2 * m)
            timer(circle, 1, 60, None)
        else:
            no_timer(circle, 1)
            hide(circle)
        if not text:
            return hide(words)
        width, height = size_of(text, plain, round(420 * scale))
        drawn[words] = ("words", [(text, plain, WHITE, (pad, pad // 2, pad + width, pad // 2 + height), how(text, width))])
        size = width + 2 * pad, height + 2 * (pad // 2)
        x, y = (wide - size[0]) // 2, round(56 * scale)
        if box:
            info = Monitor(size=ctypes.sizeof(Monitor))
            found = about(monitor_of(ctypes.byref(w.RECT(*box)), 2), ctypes.byref(info))
            r = info.work
            x, y = beside(box, size, (r.left, r.top, r.right, r.bottom) if found else (0, 0, wide, high), round(14 * scale))
        show(words, x, y, *size)

    def say(m):
        text, parts, x = m.get("text") or "", [], pad
        for piece, f, colour, after in (("Jarvis", bold, GOLD, pad), (text[:90] + ("..." if len(text) > 90 else ""), plain, WHITE, pad * 2),
                                        (m.get("hint") or "Esc stops me. Move the mouse to pause me", small, GREY, pad)):
            width, height = size_of(piece, f)
            parts.append((piece, f, colour, [x, 0, x + width, height], how(piece, 0) | 0x4))  # in the middle, up and down
            x += width + after
        tall = max(p[3][3] for p in parts) + 2 * (pad // 2)
        for p in parts:
            p[3][3] = tall
        drawn[strip] = ("words", parts)
        show(strip, (wide - x) // 2, 10 * scale, x, tall)
        if m.get("x") is not None and m.get("y") is not None:
            show(ring, m["x"] * wide - d // 2, m["y"] * high - d // 2, d, d)
            timer(ring, 1, 900, None)

    def happened(window, what, a, b):
        if what == PAINT:
            paint(window)
        elif what == TIMER and window == circle:
            beat[0] = (beat[0] + 1) % 24
            again(window, None, False)
        elif what == TIMER:
            no_timer(window, 1)
            hide(window)
        elif what == TOLD:
            while not told.empty():
                m = told.get()
                if m is None:  # Jarvis has gone
                    u.PostQuitMessage(0)
                elif "circle" in m:
                    point(m["circle"], m.get("text") or "")
                elif m.get("uncircle"):
                    no_timer(circle, 1)
                    hide(circle, words)
                elif m.get("hide"):
                    hide(strip, ring)
                else:
                    say(m)
        else:
            return default(window, what, a, b)
        return 0

    strip = ring = circle = words = None
    proc = PROC(happened)  # kept, as Windows calls it
    kind = Kind(proc=proc, name="JarvisAtWork")
    u.RegisterClassW(ctypes.byref(kind))

    def window(alpha: float):
        # From the start: on top, clicks pass through, not in the taskbar, layered, never activated. No frame.
        made = create(0x8 | 0x20 | 0x80 | 0x80000 | 0x08000000, "JarvisAtWork", "Jarvis at work", 0x80000000, 0, 0, 1, 1, None, None, None, None)
        if not made:
            sys.exit(1)
        see_through(made, CLEAR, round(255 * alpha), 1 | 2)
        if "--seen" not in sys.argv and not leave_out(made, 0x11):  # WDA_EXCLUDEFROMCAPTURE. --seen: a test takes its picture
            sys.exit(1)
        return made
    strip, ring, circle, words = window(0.94), window(0.9), window(1.0), window(0.96)
    r = d / 2 - 4
    drawn[ring] = ("ring", [(d / 2 + r * math.cos(math.radians(a)), d / 2 + r * math.sin(math.radians(a))) for a in range(0, 361, 6)],
                   lambda: ((max(3, round(3 * scale)), GOLD),))

    def read():
        for text in sys.stdin:
            try:
                told.put(json.loads(text))
            except ValueError:
                continue
            post(strip, TOLD, 0, 0)
        told.put(None)
        post(strip, TOLD, 0, 0)
    threading.Thread(target=read, daemon=True).start()
    message = w.MSG()
    while u.GetMessageW(ctypes.byref(message), None, 0, 0) > 0:
        u.DispatchMessageW(ctypes.byref(message))


if __name__ == "__main__":
    main()
