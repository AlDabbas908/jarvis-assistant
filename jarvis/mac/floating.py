"""The see-through windows hud/floating.py draws in, on a Mac: panels that never take the keyboard. Esc is watched, not taken, so it
reaches the app in front as well. Newer versions of macOS may show them in a picture of the screen all the same."""
from __future__ import annotations

import os
import time
from types import SimpleNamespace

from ..actions.pc import ActionError
from . import native


def hud_minimised() -> bool:
    from .screen import hud_windows

    try:
        windows = hud_windows()
    except ActionError:  # not allowed to look at other apps' windows
        return False
    return all(native.get(window, "AXMinimized") for window, _ in windows)


def something_fills_the_screen() -> bool:
    front = next(iter(native.on_screen()), None)
    over = [s for s in native.screens() if front and _covers(front["rect"], s["full"])]
    # Where the menu bar and the Dock hide themselves, an ordinary window made as large as it goes covers it all too.
    return bool(over) and (any(s.get("work") != s["full"] for s in over) or native.full_screen())


def _covers(window, screen) -> bool:
    """All of the screen, to the dot or a little over, menu bar included. A window made as large as it goes leaves that free."""
    return window[0] <= screen[0] and window[1] <= screen[1] and window[2] >= screen[2] and window[3] >= screen[3]


def _panel_class():
    import objc
    from AppKit import NSPanel, NSView

    class JarvisFloatingPanel(NSPanel):
        def canBecomeKeyWindow(self):
            return False

        def canBecomeMainWindow(self):
            return False

    class JarvisFloatingView(NSView):
        click = objc.ivar()

        def acceptsFirstMouse_(self, event):
            return True

        def isFlipped(self):
            return True

        def mouseDown_(self, event):
            p = self.convertPoint_fromView_(event.locationInWindow(), None)
            if self.click:
                self.click(p.x, p.y)
    return JarvisFloatingPanel, JarvisFloatingView


class Pane:
    classes = None

    def __init__(self, screen, click=None):
        from AppKit import NSBackingStoreBuffered, NSColor, NSMakeRect, NSWindowStyleMaskBorderless, NSWindowStyleMaskNonactivatingPanel

        Pane.classes = Pane.classes or _panel_class()
        panel, view = Pane.classes
        self.screen, self.up = screen, False
        p = self.panel = panel.alloc().initWithContentRect_styleMask_backing_defer_(
            NSMakeRect(0, 0, 10, 10), NSWindowStyleMaskBorderless | NSWindowStyleMaskNonactivatingPanel, NSBackingStoreBuffered, False)
        p.setOpaque_(False)
        p.setBackgroundColor_(NSColor.clearColor())
        p.setHasShadow_(False)
        p.setLevel_(25)  # above ordinary windows, as the menu bar's own are
        p.setIgnoresMouseEvents_(click is None)
        p.setHidesOnDeactivate_(False)
        if not os.environ.get("JARVIS_FLOATING_SEEN"):  # for a test that looks at the screen
            p.setSharingType_(0)
        p.setCollectionBehavior_(1 | 16 | 64)  # on every desktop, staying put, and out of the window switcher
        self.view = view.alloc().initWithFrame_(NSMakeRect(0, 0, 10, 10))
        self.view.click = click
        self.view.setWantsLayer_(True)
        p.setContentView_(self.view)

    def show(self, picture, x: float, y: float, seen: float):
        import Quartz as Q
        from AppKit import NSMakeRect

        high, wide = picture.shape[:2]
        data = Q.CGDataProviderCreateWithCFData(picture.tobytes())
        image = Q.CGImageCreate(wide, high, 8, 32, wide * 4, Q.CGColorSpaceCreateDeviceRGB(),
                                Q.kCGImageAlphaPremultipliedFirst | Q.kCGBitmapByteOrder32Little, data, None, False, Q.kCGRenderingIntentDefault)
        w, h = wide / self.screen.dots, high / self.screen.dots
        self.panel.setFrame_display_(NSMakeRect(x, self.screen.tall - y - h, w, h), False)  # macOS counts up from the bottom
        Q.CATransaction.begin()
        Q.CATransaction.setDisableActions_(True)
        self.view.layer().setContents_(image)
        Q.CATransaction.commit()
        self.panel.setAlphaValue_(max(0.0, min(1.0, seen)))
        if not self.up:
            self.panel.orderFrontRegardless()
            self.up = True

    def hide(self):
        if self.up:
            self.panel.orderOut_(None)
            self.up = False


class Screen:
    scale, top_gap = 1.0, 0

    def __init__(self):
        from AppKit import NSApplication, NSScreen

        self.app = NSApplication.sharedApplication()
        self.app.setActivationPolicy_(1)  # no icon in the Dock
        self.app.finishLaunching()
        main = NSScreen.screens()[0]
        self.dots, self.tall = main.backingScaleFactor(), main.frame().size.height
        self._undo, self._was_down = None, False

    def pane(self, click=None) -> Pane:
        return Pane(self, click)

    def area(self):
        s = next(s for s in native.screens() if s["main"])
        self.tall, self.top_gap = s["full"][3] - s["full"][1], s["work"][1] - s["full"][1]  # under the menu bar
        return SimpleNamespace(full=s["full"], work=s["work"])

    def mouse(self) -> tuple[int, int]:
        return native.pointer()

    def escape(self, undo):
        self._undo, self._was_down = undo, True

    def pump(self, seconds: float):
        from AppKit import NSDate

        until = time.monotonic() + seconds
        while True:
            left = until - time.monotonic()
            event = self.app.nextEventMatchingMask_untilDate_inMode_dequeue_(0xFFFFFFFFFFFFFFFF, NSDate.dateWithTimeIntervalSinceNow_(max(0.0, left)), "kCFRunLoopDefaultMode", True)
            if event is not None:
                self.app.sendEvent_(event)
            if self._undo:
                down = native.esc_down()
                if down and not self._was_down:
                    self._undo()
                self._was_down = down
            if left <= 0:
                return
