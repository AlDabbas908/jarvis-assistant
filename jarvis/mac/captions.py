"""The box with Jarvis's answers over a game on a Mac (see hud/captions.py). It runs in a process of its own."""
from __future__ import annotations

import threading

from ..hud.captions import PLACES, corner, listen


def run():
    import AppKit as A
    from PyObjCTools import AppHelper

    app = A.NSApplication.sharedApplication()
    app.setActivationPolicy_(A.NSApplicationActivationPolicyAccessory)  # no Dock icon, never in front

    def colour(r, g, b, a=1.0):
        return A.NSColor.colorWithSRGBRed_green_blue_alpha_(r / 255, g / 255, b / 255, a)

    panel = A.NSPanel.alloc().initWithContentRect_styleMask_backing_defer_(
        A.NSMakeRect(0, 0, 100, 40), A.NSWindowStyleMaskBorderless | A.NSWindowStyleMaskNonactivatingPanel, A.NSBackingStoreBuffered, False)
    panel.setLevel_(A.NSScreenSaverWindowLevel)  # lower ones stay under an app that is full screen
    panel.setCollectionBehavior_(A.NSWindowCollectionBehaviorCanJoinAllSpaces | A.NSWindowCollectionBehaviorFullScreenAuxiliary
                                 | A.NSWindowCollectionBehaviorStationary | A.NSWindowCollectionBehaviorIgnoresCycle)
    panel.setHidesOnDeactivate_(False)
    panel.setIgnoresMouseEvents_(True)
    panel.setSharingType_(A.NSWindowSharingNone)  # left out of pictures of the screen, where macOS still goes by it
    panel.setOpaque_(False)
    panel.setBackgroundColor_(A.NSColor.clearColor())
    view = panel.contentView()
    view.setWantsLayer_(True)
    view.layer().setBackgroundColor_(colour(13, 10, 8, 0.9).CGColor())
    view.layer().setBorderColor_(colour(247, 181, 72).CGColor())
    view.layer().setBorderWidth_(1)
    view.layer().setCornerRadius_(8)

    def label(size, ink):
        field = A.NSTextField.wrappingLabelWithString_("")
        field.setFont_(A.NSFont.systemFontOfSize_(size))
        field.setTextColor_(ink)
        view.addSubview_(field)
        return field

    heard, said = label(12, colour(179, 164, 140)), label(15, colour(246, 236, 220))
    turn = [0]

    def show(m: dict):
        pad, wide, y, sizes = 12, 340, 10, []
        for field, key in ((said, "text"), (heard, "heard")):  # from the bottom up, as macOS measures
            text = m.get(key) or ""
            field.setHidden_(not text)
            if text:
                field.setStringValue_(text)
                size = field.cell().cellSizeForBounds_(A.NSMakeRect(0, 0, wide, 2000))
                field.setFrame_(A.NSMakeRect(pad, y, size.width, size.height))
                sizes.append(size.width)
                y += size.height + 4
        w, h = max(sizes, default=0) + 2 * pad, y + 6
        f = (A.NSScreen.mainScreen() or A.NSScreen.screens()[0]).frame()
        area = (f.origin.x, 0, f.origin.x + f.size.width, f.size.height)
        x, top = corner(m.get("place") or PLACES[0], area, (w, h), 40)
        panel.setFrame_display_(A.NSMakeRect(x, f.origin.y + f.size.height - top - h, w, h), True)
        panel.orderFrontRegardless()
        turn[0] += 1
        AppHelper.callLater(m.get("for", 8), lambda mine=turn[0]: panel.orderOut_(None) if mine == turn[0] else None)

    def take(m: dict | None):
        if m is None:
            AppHelper.stopEventLoop()
        elif m.get("hide"):
            panel.orderOut_(None)
        else:
            show(m)

    threading.Thread(target=listen, args=(lambda m: AppHelper.callAfter(take, m),), daemon=True).start()
    AppHelper.runEventLoop()
