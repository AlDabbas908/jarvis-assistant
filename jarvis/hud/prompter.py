"""A local reading window. The script goes down a private pipe, never into a HUD event or a file."""
from __future__ import annotations

import bisect
import multiprocessing
import sys
import time
from functools import lru_cache

from ..making.common import right_to_left

GOLD, BRIGHT, DIM, QUIET = (255, 204, 119), (243, 242, 236), (152, 163, 178), (99, 112, 130)
DARK = (11, 16, 24)
KEYS = {"space": "toggle", "up": "faster", "down": "slower", "left": "back a bit", "plus": "bigger", "escape": "stop"}
HINT = "Space  Pause / resume      ↑ ↓  Speed      ←  Back      +  Bigger      Esc  Stop"


class Window:
    """Both native event loops need a main thread of their own."""
    def __init__(self, text):
        ctx = multiprocessing.get_context("spawn")
        self.pipe, child = ctx.Pipe()
        self.job = ctx.Process(target=_open, args=(child, text), daemon=True, name="Speech")
        try:
            self.job.start()
        finally:
            child.close()

    def __enter__(self):
        try:
            if not self.pipe.poll(8) or self.pipe.recv() != "ready":
                raise OSError("No reading window")
        except Exception:
            self.close()
            raise
        return self

    def draw(self, state):
        self.pipe.send(state)

    def key(self, timeout):
        if self.pipe.poll(timeout):
            return KEYS.get(self.pipe.recv())

    def close(self):
        self.pipe.close()
        self.job.join(1)
        if self.job.is_alive():
            self.job.terminate()
            self.job.join(1)

    def __exit__(self, *exc):
        self.close()


class Page:
    """Word offsets stay the same when larger type wraps a paragraph differently."""
    def __init__(self, text, width, height):
        self.paragraphs = [line.split() for line in text.splitlines() if line.strip()]
        self.width, self.height = width, height
        self.size = self.state = None
        self.offset = 0

    def wrap(self, size, measure):
        self.size = size
        self.font = round(min(self.height * .062, self.width * .042) * (1 + .15 * size))
        self.step = round(self.font * 1.44)
        self.rows, self.starts = [], []
        limit, at = self.width * .83, 0
        for words in self.paragraphs:
            rtl = right_to_left(" ".join(words))
            line = ""
            for word in words:
                if line and measure(line + " " + word, self.font) > limit:
                    self.rows.append((line, rtl))
                    line = ""
                if not line:
                    self.starts.append(at)
                line = (line + " " + word).strip()
                at += 1
            self.rows.append((line, rtl))

    def frame(self, state, measure, now):
        at, size, mode, pace, notice = state
        changed = self.size != size
        if changed:
            self.wrap(size, measure)
        here = bisect.bisect_right(self.starts, at) - 1
        if changed or abs(here - self.offset) > 2 or mode == "Paused":
            self.offset = here  # reflow or skip straight to a different part
        elif self.offset != here:
            step = min(.04, now - self.time) * pace / 30
            self.offset += max(-step, min(step, here - self.offset))
        self.time = now
        small = round(min(self.height * .023, self.width * .019))
        label = f"{mode}   ·   {pace} wpm"
        lines = [(notice or label, small, GOLD if notice or mode == "Paused" else DIM, self.height * .054, False)]
        focus = round(self.offset)
        for n in range(max(0, focus - 3), min(len(self.rows), focus + 12)):
            y = self.height * .245 + self.step * (n - self.offset)
            if not self.height * .085 + self.font / 2 < y < self.height * .91 - self.font / 2:
                continue
            words, rtl = self.rows[n]
            colour = GOLD if n == focus else QUIET if n < focus else BRIGHT if n <= focus + 2 else DIM
            lines.append((words, self.font, colour, y, rtl))
        lines.append((HINT, small, DIM, self.height * .95, False))
        self.state = state
        return lines

    def update(self, pipe, measure):
        state = self.state
        while pipe.poll():
            state = pipe.recv()
        if state and (state != self.state or self.offset != bisect.bisect_right(self.starts, state[0]) - 1):
            return self.frame(state, measure, time.monotonic())


def _open(pipe, text):
    with pipe:
        try:
            if sys.platform == "darwin":
                _mac(pipe, text)
            elif sys.platform == "win32":
                _windows(pipe, text)
        except (EOFError, BrokenPipeError):
            pass  # the user stopped by voice, or Jarvis closed


def _windows(pipe, text):
    import win32api as api
    import win32con as c
    import win32gui as gui
    import win32ui as ui

    from .float_windows import user

    user.SetProcessDpiAwarenessContext(-4)
    width, height = api.GetSystemMetrics(0), api.GetSystemMetrics(1)
    page = Page(text, width, height)
    keys = {c.VK_ESCAPE: "escape", c.VK_SPACE: "space", c.VK_UP: "up", c.VK_DOWN: "down", c.VK_LEFT: "left",
            c.VK_ADD: "plus", 0xBB: "plus"}
    finished = False

    def event(hwnd, msg, key, flags):
        nonlocal finished
        if msg == c.WM_KEYDOWN and key in keys:
            if not flags & (1 << 30):
                pipe.send(keys[key])
            return 0
        if msg == c.WM_CLOSE:
            finished = True
            return 0
        if msg == c.WM_PAINT:
            dc, paint = gui.BeginPaint(hwnd)
            try:
                ui.CreateDCFromHandle(dc).BitBlt((0, 0), (width, height), canvas, (0, 0), c.SRCCOPY)
            finally:
                gui.EndPaint(hwnd, paint)
            return 0
        return gui.DefWindowProc(hwnd, msg, key, flags)

    wc = gui.WNDCLASS()
    wc.hInstance, wc.lpszClassName, wc.lpfnWndProc = api.GetModuleHandle(None), "JarvisSpeech", event
    gui.RegisterClass(wc)
    hwnd = gui.CreateWindowEx(c.WS_EX_TOPMOST, wc.lpszClassName, "Jarvis speech", c.WS_POPUP,
                              0, 0, width, height, 0, 0, wc.hInstance, None)
    held = gui.GetDC(hwnd)
    dc = ui.CreateDCFromHandle(held)
    canvas, bitmap = dc.CreateCompatibleDC(), ui.CreateBitmap()
    bitmap.CreateCompatibleBitmap(dc, width, height)
    canvas.SelectObject(bitmap)
    canvas.SetBkMode(c.TRANSPARENT)
    canvas.FillSolidRect((0, 0, width, height), api.RGB(*DARK))

    @lru_cache(None)
    def font(size):
        return ui.CreateFont({"name": "Segoe UI", "height": -size, "weight": 600, "quality": 5})

    def measure(words, size):
        canvas.SelectObject(font(size))
        return canvas.GetTextExtent(words)[0]

    user.SetWindowDisplayAffinity(hwnd, 0x11)
    gui.ShowWindow(hwnd, c.SW_SHOW)
    try:
        gui.SetForegroundWindow(hwnd)
    except gui.error:
        pass  # Windows can require a click before it grants focus
    gui.SetFocus(hwnd)
    pipe.send("ready")
    while not finished and not gui.PumpWaitingMessages():
        if lines := page.update(pipe, measure):
            canvas.FillSolidRect((0, 0, width, height), api.RGB(*DARK))
            for words, size, colour, y, rtl in lines:
                canvas.SelectObject(font(size))
                canvas.SetTextColor(api.RGB(*colour))
                flags = c.DT_CENTER | c.DT_VCENTER | c.DT_SINGLELINE | c.DT_NOPREFIX | (0x20000 if rtl else 0)
                canvas.DrawText(words, (0, round(y) - size, width, round(y) + size), flags)
            gui.InvalidateRect(hwnd, None, False)
        time.sleep(.016)


def _mac(pipe, text):
    import AppKit as K
    from PyObjCTools import AppHelper

    app = K.NSApplication.sharedApplication()
    app.setActivationPolicy_(K.NSApplicationActivationPolicyAccessory)
    frame = K.NSScreen.screens()[0].frame()
    page = Page(text, frame.size.width, frame.size.height)
    keys = {53: "escape", 49: "space", 126: "up", 125: "down", 123: "left", 24: "plus", 69: "plus"}

    def colour(rgb):
        return K.NSColor.colorWithSRGBRed_green_blue_alpha_(*(v / 255 for v in rgb), 1)

    def letters(words, size, rgb=BRIGHT):
        return K.NSAttributedString.alloc().initWithString_attributes_(words, {
            K.NSFontAttributeName: K.NSFont.boldSystemFontOfSize_(size), K.NSForegroundColorAttributeName: colour(rgb)})

    class SpeechWindow(K.NSWindow):
        def canBecomeKeyWindow(self):
            return True

    class SpeechPage(K.NSView):
        def acceptsFirstResponder(self):
            return True

        def isFlipped(self):
            return True

        def keyDown_(self, e):
            if e.keyCode() in keys and not e.isARepeat():
                pipe.send(keys[e.keyCode()])

        def drawRect_(self, rect):
            colour(DARK).set()
            K.NSRectFill(self.bounds())
            for words, size, rgb, y, rtl in self.lines:
                line = letters(("\u200f" if rtl else "") + words, size, rgb)
                line.drawAtPoint_(((page.width - line.size().width) / 2, y - line.size().height / 2))

    window = SpeechWindow.alloc().initWithContentRect_styleMask_backing_defer_(frame, K.NSWindowStyleMaskBorderless, K.NSBackingStoreBuffered, False)
    view = SpeechPage.alloc().initWithFrame_(K.NSMakeRect(0, 0, page.width, page.height))
    view.lines = []
    window.setContentView_(view)
    window.setSharingType_(K.NSWindowSharingNone)
    window.setLevel_(K.NSFloatingWindowLevel)
    window.makeFirstResponder_(view)
    window.makeKeyAndOrderFront_(None)
    app.activateIgnoringOtherApps_(True)

    def refresh():
        try:
            if lines := page.update(pipe, lambda words, size: letters(words, size).size().width):
                view.lines = lines
                view.setNeedsDisplay_(True)
        except (EOFError, OSError):
            return AppHelper.stopEventLoop()
        AppHelper.callLater(.016, refresh)

    pipe.send("ready")
    AppHelper.callLater(0, refresh)
    AppHelper.runEventLoop(installInterrupt=False)
