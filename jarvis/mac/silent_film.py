"""Silent main-display recording with Apple's screencapture and a separate, clickable AppKit sign."""
from __future__ import annotations

import os
import select
import signal
import subprocess
import sys
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path

from ..actions.pc import ActionError
from . import ask_to_allow, native

SAVED = "I saved your screen recording in Movies."
PERMISSION = ask_to_allow("record the screen", "Screen & System Audio Recording")
ONLY = "On this Mac I can record the main screen without sound. Say “record my screen for a minute”."


def pin(name):
    if name != "screen":
        raise ActionError(ONLY)
    if not native.may_see():
        raise ActionError(PERMISSION)
    display = native.quartz().CGMainDisplayID()
    Desk(display).check()
    return display


class Desk:
    area = None  # the sign process measures the main display itself

    def __init__(self, display):
        self.display = display

    def check(self):
        from ..windows_capture import LOCKED, PRIVATE, SECRET

        if any(native.session_state()):
            raise ActionError(LOCKED)
        if native.quartz().CGMainDisplayID() != self.display:
            raise ActionError("The main screen changed, so I stopped.")
        element = native.get(native.ax().AXUIElementCreateSystemWide(), "AXFocusedUIElement")
        if element is None:
            raise ActionError(PRIVATE)
        role, subrole = native.several(element, ("AXRole", "AXSubrole"))
        if subrole == "AXSecureTextField":
            raise ActionError(SECRET)
        if not role:
            raise ActionError(PRIVATE)
        return True


@contextmanager
def desktop(display):
    if not native.may_see():
        raise ActionError(PERMISSION)
    yield Desk(display)


class Sign:
    """AppKit needs its own main thread. Acknowledgement before filming, click or lost sign stops it."""
    def __init__(self, stop):
        self.stop, self.label = stop, None
        self.child = subprocess.Popen([sys.executable, "-m", "jarvis.mac.silent_film"], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                      stderr=subprocess.DEVNULL, bufsize=0)

    def show(self, state, area):
        child = self.child
        if child.poll() is not None:
            raise ActionError("I lost the recording sign, so I stopped.")
        changed = self.label != state["label"]
        if changed:
            self.label = state["label"]
            child.stdin.write((self.label + "\n").encode("ascii"))
        if select.select([child.stdout], [], [], 3 if changed else 0)[0]:
            # A partial line or a stalled helper must never block the safety checks.
            answer = os.read(child.stdout.fileno(), 128)
            if b"stop\n" in answer:
                self.stop()
                return
            if answer == b"shown\n":
                return
            raise ActionError("I lost the recording sign, so I stopped.")
        if changed:
            raise ActionError("I couldn't show the recording sign.")

    def wait(self, seconds):
        time.sleep(seconds)

    def close(self):
        self.child.stdin.close()
        try:
            self.child.wait(1)
        except subprocess.TimeoutExpired:
            self.child.kill()
            try:
                self.child.wait(1)
            except subprocess.TimeoutExpired:
                pass
        self.child.stdout.close()


def _button():
    import objc
    from AppKit import NSScreenSaverWindowLevel, NSWindowCollectionBehaviorFullScreenAuxiliary

    from ..hud.recording import picture
    from .floating import Screen

    screen = Screen()
    pane = screen.pane(click=lambda x, y: print("stop", flush=True))
    pane.panel.setLevel_(NSScreenSaverWindowLevel)
    pane.panel.setCollectionBehavior_(pane.panel.collectionBehavior() | NSWindowCollectionBehaviorFullScreenAuxiliary)
    shown = False
    while True:
        with objc.autorelease_pool():
            if select.select([sys.stdin], [], [], 0)[0]:
                label = sys.stdin.readline().strip()
                if not label:
                    return
                _, top, right, _ = screen.area().work
                pane.show(picture(label, False, screen.dots), right - 262, top + 16, 1.0)
                screen.pump(0.01)
                if not pane.panel.isVisible():
                    return
                shown = True
                print("shown", flush=True)
            screen.pump(0.05)
            if shown and not pane.panel.isVisible():
                return


def _finish(child):
    if child.poll() is None:
        try:
            child.send_signal(signal.SIGINT)  # let screencapture finish the movie index
            child.wait(3)
        except subprocess.TimeoutExpired:
            child.kill()
            try:
                child.wait(1)
            except subprocess.TimeoutExpired:
                pass
            raise ActionError("macOS couldn't finish the recording.")


def capture(recorder, take, desk, sign, folder, limit):
    """Never publish a take after losing the sign, focus or console. No pause by hiding a still-running capture."""
    from .. import recording_files, screen_video

    duration = min(limit, take.want.seconds or limit)

    def check():
        if not recorder._check(take, desk, sign, folder):
            raise ActionError("I couldn't check whether it's safe to record.")

    check()
    if take.stop.is_set():
        return "Recording cancelled."
    with tempfile.TemporaryDirectory(dir=folder, prefix=".jarvis-record-") as tmp:
        path = Path(tmp) / "screen.mov"
        child = subprocess.Popen(["/usr/sbin/screencapture", "-v", "-x", "-m", "-V", str(duration), str(path)],
                                 stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            start = recorder.clock()
            while child.poll() is None and not take.stop.is_set():
                take.seconds = recorder.clock() - start
                if take.seconds >= duration:
                    break
                check()
                sign.wait(0.1)
        finally:
            _finish(child)
        check()
        if (path.is_symlink() or not path.is_file() or path.stat().st_nlink != 1 or
                not screen_video.playable(path)):
            raise ActionError("I couldn't save a playable recording. Check Screen Recording for Terminal.")
        path.chmod(0o600)
        saved = recording_files.new_file(folder, source=path)
    # The temporary hard link is gone, so the saved movie now has its final change time.
    recorder.files.saved(saved, round(take.seconds))
    return ("I stopped at the ten-minute limit. " if take.seconds >= limit else "") + SAVED


if __name__ == "__main__":
    _button()
