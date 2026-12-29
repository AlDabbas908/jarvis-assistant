"""Live presenting. No model, recording, transcript or general command handling in the room."""
from __future__ import annotations

import math
import queue
import re
import threading
import time

from .request_words import after_preface
from . import presenting
from .actions.pc import ActionError
from .actions.powerpoint import BLACK, FRONT, RUNNING, PowerPoint, activity
from .actions.runner import plain

START_SECONDS = 45
_ORDERS = {"next slide": "next", "go back": "back", "black screen": "black", "end the show": "end",
           "how long have i got": "time", "move on when i'm ready": "auto", "move on when i am ready": "auto",
           "stop moving on": "manual"}
_ABOUT = re.compile(r"go to the (?:one|slide) about ([\w'-]+(?: [\w'-]+){0,7})")


def minutes(text):
    if "present with me" not in text.lower():
        return None
    t = plain(after_preface(text)).lower()
    if t == "present with me":
        return 5
    if t.startswith("present with me "):
        return presenting.minutes(t.removeprefix("present with me "))


def order(text):
    t = re.sub(r"^(?:hey )?jarvis[ ,]+", "", text.lower().replace("’", "'").strip()).rstrip(" ?!.,")
    if t in _ORDERS:
        return _ORDERS[t], ""
    if m := _ABOUT.fullmatch(t):
        return "about", m[1]
    return None


def _words(text):
    return " ".join(re.findall(r"\w+", text.casefold()))


def _about(slides, topic):
    """Prefer a unique title. Slide text is only data to search, never a command."""
    target = f" {_words(topic)} "
    for field in ("title", "body"):
        found = [s.number for s in slides if target in f" {_words(getattr(s, field))} "]
        if found:
            return found[0] if len(found) == 1 else None


def _finished(point, said):
    # Only a complete last point followed by a pause, never a single word in the room.
    words = _words(point).split()
    return len(words) >= 2 and _words(said).split()[-len(words):] == words


class LiveShow:
    def __init__(self, brain, connect=PowerPoint, clock=time.monotonic, last_input=activity):
        self.brain, self.connect, self.clock, self.last_input = brain, connect, clock, last_input
        self.active, self.closed = threading.Event(), threading.Event()
        self.auto = self.current = None
        self.slides = []

    @property
    def on(self):
        return self.active.is_set()

    def start(self, length):
        b = self.brain
        if getattr(self, "worker", None) and self.worker.is_alive():
            return "PowerPoint is still busy."
        if not b.screen_share or not b.actions or b.actions._locked() or b.away_speaker or b.on_schedule:
            return "I need PowerPoint and screen sharing available here on this PC."
        if (b.lessons and b.lessons.on or b.between and b.between.on or b.recordings.take or b.voice_recording.state in ("asked", "reading")
                or b.walk and b.walk.on or b.dictation and b.dictation.on or b.actions.awaiting() or b.quizzing() or b.noting()):
            return "Finish what we're doing first, then ask me to present with you."
        b.settle()
        self.commands = queue.Queue()
        self.current, self.auto, self.popup = None, None, 0
        self.error = ""
        self.closed.clear()
        self.active.set()
        ready = threading.Event()
        self.starting = threading.Event()
        self.expired = threading.Event()
        self.worker = threading.Thread(target=self._run, args=(length, ready), name="PowerPoint show", daemon=True)
        self.worker.start()
        if not ready.wait(START_SECONDS):
            self.expired.set()
            if not self.starting.is_set():
                self.active.clear()
                return "PowerPoint took too long. I didn't start the show."
            # Run may already be inside Office. Keep room speech isolated.
            return ""
        return self.error

    def _run(self, length, ready):
        """COM and the strip stay on this thread. Restore only a screen share we started."""
        share = self.brain.screen_share
        own, deck, started = False, None, False
        try:
            deck = self.connect()
            if self.expired.is_set() or self.closed.is_set():
                return
            own = not share.on
            share.projecting = True
            if own:
                share.start()
            if not share.on or getattr(share, "_blind", False) or getattr(share, "_stuck", False):
                raise ActionError("I couldn't hide private windows. I left the slides alone.")
            self.starting.set()
            if self.expired.is_set() or self.closed.is_set():
                return
            deck.begin()
            started = True
            self.until = self.clock() + length * 60
            self.slides = deck.slides
            self.current = deck.where()
            if self.current is None:
                raise ActionError("The show has already ended.")
            ready.set()
            self._control(deck)
        except Exception as e:
            if not ready.is_set():
                self.error = str(e) if isinstance(e, ActionError) else FRONT
            # A COM disconnect doesn't prove the audience can no longer see the screen.
            if started or getattr(deck, "show", None) is not None:
                own = False
        finally:
            try:
                if deck:
                    deck.close()
            finally:
                try:
                    if own and share.on and not self.closed.is_set():
                        share.stop()
                finally:
                    share.projecting = False
                    self.current = self.auto = None
                    self.slides = []
                    self.active.clear()
                    ready.set()

    def _control(self, deck):
        draw_at = 0
        while not self.closed.is_set():
            here = deck.where()
            if not here:
                break  # Esc or PowerPoint itself ended the show
            if here != self.current:
                self.current, draw_at = here, 0
            if self.auto is not None and self.last_input() != self.auto:
                self.auto = None
            later = next((s for s in self.slides if here[0] and s.number > here[0]), None)
            if self.clock() >= draw_at:
                left = presenting._clock(max(0, math.ceil(self.until - self.clock())))
                try:
                    deck.draw(left, later.title if later else "", self.clock() < self.popup)
                except Exception:
                    pass  # a monitor may have gone away
                draw_at = self.clock() + .25
            try:
                action, target, seen, done = self.commands.get(timeout=.08)
            except queue.Empty:
                continue
            try:
                if action == "end":
                    deck.end()
                    break
                self._do(deck, action, target, seen, later)
                self.current, draw_at = deck.where(), 0
                if not self.current:
                    break
            except Exception:
                # A rejected command mustn't turn the normal assistant back on in the room.
                self.auto = None
                self.current = deck.where()
                if not self.current:
                    break
            finally:
                done.set()

    def _do(self, deck, action, target, seen, later):
        n, state = seen
        if action == "time":
            self.popup = self.clock() + 4
        elif action == "manual":
            self.auto = None
        elif action == "auto":
            self.auto = self.last_input()
        elif n and self.current == seen and deck.where() == seen:
            if action == "black":
                deck.black(state != BLACK)
            elif action == "about" and target:
                deck.go(target)
            elif action == "back":
                before = next((s for s in reversed(self.slides) if s.number < n), None)
                if before:
                    deck.go(before.number)
            elif action == "next" and later:
                deck.go(later.number)
            elif action == "ready" and later and state == RUNNING and self.auto is not None and self.last_input() == self.auto:
                deck.go(later.number)

    def hear(self, text, seen=None):
        """Pass only an action and a slide number to the Office thread. Don't retain speech."""
        seen = seen or self.current
        if not self.on or not seen:
            return
        match = order(text)
        if match:
            action, topic = match
            target = _about(self.slides, topic) if action == "about" else None
        elif self.auto is not None and seen[1] == RUNNING:
            slide = next((s for s in self.slides if s.number == seen[0]), None)
            if not slide or not _finished(slide.last, text):
                return
            action, target = "ready", None
        else:
            return
        done = threading.Event()
        self.commands.put((action, target, seen, done))
        done.wait(3)
        if action == "end":
            self.worker.join(3)

    def listen(self, mic, transcribe, bus, shutdown):
        from .voice_in import record_utterance

        seen = self.current
        if not seen or bus.muted["mic"]:
            time.sleep(.08)
            return
        audio = record_utterance(mic, .8, 20, start_timeout=1.2, discard=lambda: shutdown.is_set() or not self.on)
        if audio is not None and self.on and not bus.muted["mic"]:
            try:
                words = getattr(transcribe, "careful", transcribe)(audio)
                if not bus.muted["mic"] and not shutdown.is_set():
                    self.hear(words, seen)
            except Exception:
                pass  # no spoken error, retry on the next turn

    def close(self):
        self.closed.set()
        if self.on:
            self.worker.join(2)
