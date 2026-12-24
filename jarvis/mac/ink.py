"""Drawing round something on the screen, on a Mac: what `python -m jarvis.hud.ink` runs there (see hud/ink.py)."""
from __future__ import annotations

import json


def main(views: list[dict]):
    import AppKit as K
    from PyObjCTools import AppHelper

    from ..hud.ink import HINT, SECONDS

    app = K.NSApplication.sharedApplication()
    app.setActivationPolicy_(K.NSApplicationActivationPolicyAccessory)
    line, windows = [], []

    def finish(i: int = 0):
        drawn = {}
        if line:
            left, top, right, bottom = views[i]["rect"]
            drawn = {"view": i, "points": [[round(x / (right - left), 4), round(y / (bottom - top), 4)] for x, y in line]}
        print(json.dumps(drawn), flush=True)
        AppHelper.stopEventLoop()

    def leave():
        line.clear()
        finish()

    def at(view, e):
        p = view.convertPoint_fromView_(e.locationInWindow(), None)
        return p.x, p.y

    class Sheet(K.NSWindow):
        def canBecomeKeyWindow(self):
            return True

    class Page(K.NSView):
        def isFlipped(self):
            return True

        def acceptsFirstResponder(self):
            return True

        def acceptsFirstMouse_(self, _):
            return True

        def resetCursorRects(self):
            self.addCursorRect_cursor_(self.bounds(), K.NSCursor.crosshairCursor())

        def drawRect_(self, _):
            b = self.bounds()
            self.photo.drawInRect_fromRect_operation_fraction_respectFlipped_hints_(b, K.NSZeroRect, K.NSCompositingOperationSourceOver, 1.0, True, None)
            K.NSColor.colorWithSRGBRed_green_blue_alpha_(0, 0, 0, 0.28).set()
            K.NSRectFillUsingOperation(b, K.NSCompositingOperationSourceOver)
            words = K.NSAttributedString.alloc().initWithString_attributes_(HINT, {
                K.NSFontAttributeName: K.NSFont.systemFontOfSize_(18), K.NSForegroundColorAttributeName: K.NSColor.whiteColor(),
                K.NSBackgroundColorAttributeName: K.NSColor.blackColor()})
            words.drawAtPoint_(((b.size.width - words.size().width) / 2, 48))
            if self.drawing and len(line) > 1:
                path = K.NSBezierPath.bezierPath()
                path.setLineWidth_(4)
                path.setLineCapStyle_(1)
                path.setLineJoinStyle_(1)
                path.moveToPoint_(line[0])
                for p in line[1:]:
                    path.lineToPoint_(p)
                K.NSColor.colorWithSRGBRed_green_blue_alpha_(0.97, 0.71, 0.28, 1).set()
                path.stroke()

        def mouseDown_(self, e):
            line[:] = [at(self, e)]
            self.drawing = True

        def mouseDragged_(self, e):
            if line:
                line.append(at(self, e))
                self.setNeedsDisplay_(True)

        def mouseUp_(self, e):
            if line:
                AppHelper.callLater(0.25, finish, self.number)

        def rightMouseDown_(self, e):
            leave()

        def keyDown_(self, e):
            if e.keyCode() == 53:  # Esc
                leave()

    high = K.NSScreen.screens()[0].frame().size.height
    for i, v in enumerate(views):
        left, top, right, bottom = v["rect"]
        frame = K.NSMakeRect(left, high - bottom, right - left, bottom - top)
        w = Sheet.alloc().initWithContentRect_styleMask_backing_defer_(frame, K.NSWindowStyleMaskBorderless, K.NSBackingStoreBuffered, False)
        w.setLevel_(K.NSScreenSaverWindowLevel)
        w.setCollectionBehavior_(K.NSWindowCollectionBehaviorCanJoinAllSpaces | K.NSWindowCollectionBehaviorFullScreenAuxiliary)
        page = Page.alloc().initWithFrame_(K.NSMakeRect(0, 0, right - left, bottom - top))
        page.photo, page.number, page.drawing = K.NSImage.alloc().initWithContentsOfFile_(v["picture"]), i, False
        w.setContentView_(page)
        w.makeFirstResponder_(page)
        w.orderFrontRegardless()
        windows.append(w)
    app.activateIgnoringOtherApps_(True)
    windows[0].makeKeyWindow()

    def patience():
        if not line:
            leave()
    AppHelper.callLater(SECONDS, patience)
    AppHelper.runEventLoop(installInterrupt=False)
