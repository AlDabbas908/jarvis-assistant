"""The circle that shows where to click, on a Mac: what `python -m jarvis.hud.overlay` runs there (see hud/overlay.py).

Two borderless panels above everything else, on every space, that clicks pass straight through. macOS is asked to leave them
out of pictures of the screen, but newer versions may not listen, so show_how.py takes the circle down before it looks.
"""
from __future__ import annotations

import json
import queue
import sys
import threading

GOLD, DARK, PAPER = (0.97, 0.71, 0.28), (0.08, 0.06, 0.04), (0.965, 0.925, 0.86)


def panel(rect):
    """An empty, see-through window at an AppKit rect."""
    import AppKit as K

    p = K.NSPanel.alloc().initWithContentRect_styleMask_backing_defer_(rect, K.NSWindowStyleMaskBorderless | K.NSWindowStyleMaskNonactivatingPanel, K.NSBackingStoreBuffered, False)
    p.setLevel_(K.NSScreenSaverWindowLevel)
    p.setOpaque_(False)
    p.setBackgroundColor_(K.NSColor.clearColor())
    p.setHasShadow_(False)
    p.setIgnoresMouseEvents_(True)
    p.setHidesOnDeactivate_(False)
    if "--seen" not in sys.argv:  # a test takes its picture
        p.setSharingType_(K.NSWindowSharingNone)
    p.setCollectionBehavior_(K.NSWindowCollectionBehaviorCanJoinAllSpaces | K.NSWindowCollectionBehaviorFullScreenAuxiliary | K.NSWindowCollectionBehaviorStationary)
    return p


def presenter_area(program):
    """Never assume the main display is private. No fallback with mirroring or unknown window titles."""
    from . import native

    screens = native.screens()
    if len(screens) < 2 or len({s["full"] for s in screens}) != len(screens):
        return None
    titles = {"powerpoint presenter view", "presenter view", "presenter display", "keynote presenter display"}
    windows = [w for w in native.on_screen() if w["app"] == program]
    matches = [s for s in screens if any(w["rect"] == s["full"] and w["title"].casefold() in titles for w in windows)]
    if len(matches) == 1:
        return matches[0]["work"]


def main():
    import AppKit as K
    import objc
    from PyObjCTools import AppHelper

    from ..hud.overlay import beside, outline

    app = K.NSApplication.sharedApplication()
    app.setActivationPolicy_(K.NSApplicationActivationPolicyAccessory)  # nothing in the Dock

    def colour(c, alpha=1.0):
        return K.NSColor.colorWithSRGBRed_green_blue_alpha_(*c, alpha)

    class Ring(K.NSView):
        def isFlipped(self):
            return True

        def drawRect_(self, _):
            path = K.NSBezierPath.bezierPath()
            path.setLineJoinStyle_(1)
            for i, p in enumerate(getattr(self, "points", ())):
                (path.lineToPoint_ if i else path.moveToPoint_)(p)
            for c, wide in ((DARK, 7.0), (GOLD, 4.0)):
                path.setLineWidth_(wide)
                colour(c).set()
                path.stroke()

    circle, words = panel(K.NSMakeRect(0, 0, 10, 10)), panel(K.NSMakeRect(0, 0, 10, 10))
    ring = Ring.alloc().initWithFrame_(K.NSMakeRect(0, 0, 10, 10))
    circle.setContentView_(ring)
    back = K.NSView.alloc().initWithFrame_(K.NSMakeRect(0, 0, 10, 10))
    back.setWantsLayer_(True)
    back.layer().setBackgroundColor_(colour(DARK, 0.96).CGColor())
    back.layer().setBorderColor_(colour(GOLD).CGColor())
    back.layer().setBorderWidth_(1)
    back.layer().setCornerRadius_(8)
    note = K.NSTextField.wrappingLabelWithString_("")
    note.setTextColor_(colour(PAPER))
    note.setFont_(K.NSFont.systemFontOfSize_(15))
    back.addSubview_(note)
    words.setContentView_(back)

    def flipped(x, y, w, h):
        """From the top left of the main screen, as the mouse goes, to AppKit's bottom left."""
        return K.NSMakeRect(x, K.NSScreen.screens()[0].frame().size.height - y - h, w, h)

    def screen(box):
        from . import native

        x, y = (box[0] + box[2]) // 2, (box[1] + box[3]) // 2
        all_ = native.screens()
        return next((s["work"] for s in all_ if s["full"][0] <= x < s["full"][2] and s["full"][1] <= y < s["full"][3]), all_[0]["work"])

    def point(box, text, area=None):
        if box:
            m, w, h = 16, box[2] - box[0], box[3] - box[1]
            ring.points = outline(w, h, m)
            circle.setFrame_display_(flipped(box[0] - m, box[1] - m, w + 2 * m, h + 2 * m), True)
            ring.setNeedsDisplay_(True)
            circle.orderFrontRegardless()
        else:
            circle.orderOut_(None)
        if not text:
            return words.orderOut_(None)
        note.setStringValue_(text)
        size = note.cell().cellSizeForBounds_(K.NSMakeRect(0, 0, 420, 1000))
        w, h = round(size.width) + 26, round(size.height) + 16
        at = area or screen(box or (0, 0, 2, 2))
        x, y = beside(box, (w, h), at, 14) if box else ((at[0] + at[2] - w) // 2, at[1] + 40)
        note.setFrame_(K.NSMakeRect(13, 8, w - 24, h - 16))
        words.setFrame_display_(flipped(x, y, w, h), True)
        words.orderFrontRegardless()

    # Keep a clock on screen only while the presenter window can still be identified.
    # A delayed Apple event or a screen swap mustn't leave a stale panel on the projector.
    clock_update = 0

    def expire(update):
        if update == clock_update:
            words.orderOut_(None)

    told: queue.Queue = queue.Queue()

    def deal():
        nonlocal clock_update
        with objc.autorelease_pool():
            while not told.empty():
                m = told.get()
                if m is None:
                    return app.terminate_(None)
                clock_update += 1
                if "presenter" in m:
                    try:
                        area = presenter_area(m["presenter"])
                        if area:
                            point(None, m["text"], area)
                            AppHelper.callLater(.75, expire, clock_update)
                        else:
                            words.orderOut_(None)
                    except Exception:
                        words.orderOut_(None)
                elif "circle" in m:
                    point(m["circle"], m.get("text") or "")
                elif m.get("uncircle"):
                    circle.orderOut_(None)
                    words.orderOut_(None)

    def read():
        for line in sys.stdin:
            try:
                told.put(json.loads(line))
            except ValueError:
                continue
            AppHelper.callAfter(deal)
        told.put(None)  # Jarvis has gone
        AppHelper.callAfter(deal)

    threading.Thread(target=read, daemon=True).start()
    AppHelper.runEventLoop(installInterrupt=False)
