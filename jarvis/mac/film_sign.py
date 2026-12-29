"""A non-activating AppKit panel, in its own main thread. No picture or audio capture in this process."""
from __future__ import annotations

import json
import os
import select
import subprocess
import sys
import time

from ..actions.pc import ActionError

LOST = "I lost the recording sign, so I stopped."


class Sign:
    """Wait for a visible Stop button before the first frame and regularly check that it's still there."""

    def __init__(self, stop):
        self.stop, self.label, self.again = stop, None, 0
        self.child = subprocess.Popen([sys.executable, "-m", "jarvis.mac.film_sign"], stdin=subprocess.PIPE,
                                      stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, bufsize=0)

    def _send(self, data):
        try:
            self.child.stdin.write((json.dumps(data) + "\n").encode("ascii"))
        except OSError:
            raise ActionError(LOST) from None

    def _answer(self, wait):
        if select.select([self.child.stdout], [], [], wait)[0]:
            # Never block on the rest of a partial line.
            data = os.read(self.child.stdout.fileno(), 256)
            if b"stop\n" in data:
                self.stop()
                return "stop"
            if not data.endswith(b"\n"):
                raise ActionError(LOST)
            return data.decode("ascii").strip()
        if self.child.poll() is not None:
            raise ActionError(LOST)
        return ""

    def select(self, bounds, cancelled, check):
        self._send(dict(select=bounds))
        until = time.monotonic() + 45
        while not cancelled.is_set() and time.monotonic() < until:
            check()
            reply = self._answer(0.08)
            if reply == "stop":
                break
            if reply:
                return json.loads(reply)
        raise ActionError("Recording cancelled.")

    def show(self, state, area):
        now = time.monotonic()
        changed = self.label != state["label"] or now >= self.again
        if changed:
            self.label, self.again = state["label"], now + 0.35
            self._send(dict(label=self.label, voice=state["voice"], sound=state.get("system", False), area=area))
        answer = self._answer(3 if changed and state["countdown"] else 0.7 if changed else 0)
        if answer != "stop" and answer != ("shown" if changed else ""):
            raise ActionError(LOST)

    def wait(self, seconds):
        time.sleep(seconds)

    def close(self):
        self.child.stdin.close()
        try:
            self.child.wait(1)
        except subprocess.TimeoutExpired:
            self.child.kill()
            self.child.wait(1)
        finally:
            self.child.stdout.close()


def _select(screen, bounds, stop, cancelled):
    """Drag on the main display. No screenshot, file or clipboard needed to pick an area."""
    import AppKit as K
    import objc

    points, done = [], []

    def at(view, event):
        p = view.convertPoint_fromView_(event.locationInWindow(), None)
        return [round(p.x), round(p.y)]

    class JarvisRecordingArea(K.NSView):
        def isFlipped(self):
            return True

        def acceptsFirstMouse_(self, event):
            return True

        def resetCursorRects(self):
            self.addCursorRect_cursor_(self.bounds(), K.NSCursor.crosshairCursor())

        def drawRect_(self, rect):
            K.NSColor.colorWithSRGBRed_green_blue_alpha_(0, 0, 0, 0.28).set()
            K.NSRectFillUsingOperation(self.bounds(), K.NSCompositingOperationCopy)
            if points:
                (x, y), (a, b) = points
                box = K.NSMakeRect(min(x, a), min(y, b), abs(x - a), abs(y - b))
                K.NSColor.clearColor().set()
                K.NSRectFillUsingOperation(box, K.NSCompositingOperationCopy)
                K.NSColor.whiteColor().set()
                K.NSBezierPath.strokeRect_(box)
            else:
                hint = K.NSAttributedString.alloc().initWithString_attributes_(" Drag to record • Esc to cancel ", {
                    K.NSFontAttributeName: K.NSFont.systemFontOfSize_(18), K.NSForegroundColorAttributeName: K.NSColor.whiteColor(),
                    K.NSBackgroundColorAttributeName: K.NSColor.blackColor()})
                hint.drawAtPoint_(((self.bounds().size.width - hint.size().width) / 2, 48))

        def mouseDown_(self, event):
            points[:] = [at(self, event)] * 2

        def mouseDragged_(self, event):
            if points:
                points[1] = at(self, event)
                self.setNeedsDisplay_(True)

        def mouseUp_(self, event):
            if points:
                done.extend([*points[0], *at(self, event)])

        def rightMouseDown_(self, event):
            stop()

    pane = screen.pane(click=stop)
    panel = pane.panel
    frame = K.NSMakeRect(0, 0, bounds[2], bounds[3])
    panel.setFrame_display_(frame, False)
    panel.setLevel_(K.NSScreenSaverWindowLevel)
    panel.setCollectionBehavior_(panel.collectionBehavior() | K.NSWindowCollectionBehaviorFullScreenAuxiliary)
    panel.setContentView_(JarvisRecordingArea.alloc().initWithFrame_(frame))
    panel.orderFrontRegardless()
    screen.escape(stop)
    while not done:
        with objc.autorelease_pool():
            screen.pump(0.04)
            if cancelled() or not panel.isVisible() or select.select([sys.stdin], [], [], 0)[0]:
                return False
    panel.orderOut_(None)
    print(json.dumps(done), flush=True)
    return True


def _button():
    import AppKit as K
    import objc

    from ..hud.recording import picture
    from .floating import Screen

    screen = Screen()
    stopped = False

    def stop(*_):
        nonlocal stopped
        if not stopped:
            stopped = True
            print("stop", flush=True)

    center = K.NSWorkspace.sharedWorkspace().notificationCenter()
    observers = [center.addObserverForName_object_queue_usingBlock_(name, None, None, stop)
                 for name in (K.NSWorkspaceWillSleepNotification, K.NSWorkspaceScreensDidSleepNotification,
                              K.NSWorkspaceSessionDidResignActiveNotification)]
    pane = screen.pane(click=stop)
    pane.panel.setLevel_(K.NSScreenSaverWindowLevel)
    pane.panel.setCollectionBehavior_(pane.panel.collectionBehavior() | K.NSWindowCollectionBehaviorFullScreenAuxiliary)
    last = None
    while not stopped:
        with objc.autorelease_pool():
            if select.select([sys.stdin], [], [], 0)[0]:
                line = sys.stdin.readline()
                if not line:
                    return
                data = json.loads(line)
                if "select" in data:
                    if not _select(screen, data["select"], stop, lambda: stopped):
                        return
                    continue
                if data != last:
                    _, top, right, _ = data["area"]
                    pane.show(picture(data["label"], data["voice"], screen.dots, system=data["sound"]), right - 262, top + 16, 1.0)
                    last = data
                screen.pump(0.01)
                if not pane.panel.isVisible() or not pane.panel.occlusionState() & K.NSWindowOcclusionStateVisible:
                    return
                print("shown", flush=True)
            screen.pump(0.03)
            if last and not pane.panel.isVisible():
                return
    # Keep the panel visible while the parent closes the capture source after a click.
    while last and sys.stdin.readline():
        pass
    for observer in observers:
        center.removeObserver_(observer)


if __name__ == "__main__":
    _button()
