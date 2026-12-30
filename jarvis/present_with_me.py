"""Live presenting. No model, recording, transcript or general command handling in the room."""
from __future__ import annotations

import math
import queue
import re
import threading
import time

from .request_words import after_preface
from . import presenting, reckon
from .actions.pc import ActionError
from .actions.powerpoint import BLACK, FRONT, RUNNING, WHITE, PowerPoint, activity
from .actions.runner import plain
from .conversation import shown, unkept
from .mac import IS_MAC
from .teleprompter import Teleprompter

START_SECONDS = 45
_ORDERS = {"next slide": "next", "go back": "back", "black screen": "black", "end the show": "end",
           "resume the show": "resume", "back to the show": "resume",
           "previous slide": "back", "white screen": "white", "show the slides": "resume", "back to the slides": "resume",
           "how long have i been speaking": "time", "how much time do i have left": "time", "how much time have i got left": "time",
           "how long have i been talking": "time", "how much time is left": "time", "how much is left": "time",
           "how long do i have left": "time", "how long have i got left": "time", "how long have i got": "time",
           "move on when i'm ready": "auto", "move on when i am ready": "auto",
           "stop moving on": "manual"}
_ABOUT = re.compile(r"go to the (?:one|slide) about ([\w'-]+(?: [\w'-]+){0,7})")
_START = re.compile(r"(?:present with me|start (?:(?:the |my )show|(?:the |my |a )?(?:slide ?show|presentation)))(?: (.+))?")
_FROM = re.compile(r"\bfrom (?:the beginning|the start|slide one|slide 1|(?:the )?first(?: slide)?|(?:the )?current slide|this slide|the slide i'm on|the slide i am on)\b")
_NUMBER = r"(\d{1,5}|[a-z]+(?:[ -][a-z]+){0,6}?)"
_JUMP = re.compile(rf"(?:go to )?slide (?:number )?{_NUMBER}")
_BACK = re.compile(rf"go back {_NUMBER}(?: slides?)?")


def request(text, default=5):
    """Only the words for preparing or starting a talk belong outside the live loop."""
    if not re.search(r"present|show", text, re.I):
        return None
    t = plain(after_preface(text)).lower()
    if t == "get ready to present":
        return "check", None
    if not (m := _START.fullmatch(t)):
        return None
    rest, start = m[1] or "", None
    if at := _FROM.search(rest):
        if at.start() and at.end() != len(rest):
            return None
        start = "first" if re.search("beginning|first|start|slide (?:one|1)", at[0]) else "current"
        rest = (rest[:at.start()] + rest[at.end():]).strip()
    if not rest:
        return start, default
    if length := presenting.minutes(rest):
        return start, length


def minutes(text):
    asked = request(text)
    return asked[1] if asked else None


def order(text):
    raw = text.lower().replace("’", "'").strip().rstrip(" ?!.,")
    t = re.sub(r"^(?:hey )?jarvis[ ,]+", "", raw)
    if t == "next" and t != raw:  # a single word in the audience is never enough
        return "step", ""
    if t in _ORDERS:
        return _ORDERS[t], ""
    if m := _ABOUT.fullmatch(t):
        return "about", m[1]
    for pattern, action in ((_BACK, "back"), (_JUMP, "number")):
        if m := pattern.fullmatch(t):
            n = reckon.number(m[1])
            if n and 0 < n <= 99999:
                return action, int(n)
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
    def __init__(self, brain, connect=None, clock=time.monotonic, last_input=activity):
        config = brain.cfg.raw.get("live_show") or {}
        self.enabled = config.get("enabled", True)
        minutes = config.get("minutes", 5)
        self.minutes = minutes if isinstance(minutes, (float, int)) and 0 < minutes <= 600 else 5
        self.open_decks = None
        if connect is None and IS_MAC:
            from .mac.native import presses
            from .mac.presentations import MacShow, open_decks

            connect, self.open_decks, last_input = MacShow, open_decks, presses
        self.choice = None
        connect = connect or PowerPoint
        self.brain, self.connect, self.clock, self.last_input = brain, connect, clock, last_input
        self.active, self.closed = threading.Event(), threading.Event()
        self.prompter = Teleprompter(brain, self.active)  # same exclusive microphone, wake and phone guards
        self.auto = self.current = None
        self.slides = []

    @property
    def on(self):
        return self.active.is_set()

    def choosing(self):
        hands = self.brain.actions
        return bool(self.choice and hands and hands.awaiting() and hands.pending is self.choice)

    def handle(self, text):
        b = self.brain
        if self.on:
            if not (b.on_schedule or b.away_speaker):
                self.hear(text)
            return ""
        if b.dictation and b.dictation.on:
            return None
        if self.choosing():
            if b.on_schedule or b.away_speaker:
                return None
            if self.choice.answer(text):
                return b.actions.answer_pending(text)
        else:
            self.choice = None
        if (asked := request(text, self.minutes)) and not (b.pipelines and b.pipelines.match(text)):
            return self.start(asked[1], asked[0])

    def _choose(self, choices, length, start):
        hands = self.brain.actions
        labels = [f"{i}. {d.app}, {unkept(d.name)}" for i, d in enumerate(choices, 1)]

        def answer(text):
            said = plain(text).lower()
            match = re.fullmatch(rf"(?:number )?{_NUMBER}", said)
            n = reckon.number(match[1]) if match else None
            if not n and re.fullmatch(r"(?:the )?(?:first|second|third|fourth|last)(?: one)?", said):
                from .messages import pick

                index = pick(said, [d.app for d in choices])
                n = index + 1 if index is not None else None
            found = [d for i, d in enumerate(choices, 1) if i == n or said == d.app.lower()]
            if len(found) == 1:
                return lambda: self.start(length, start, found[0])

        # Keep file names out of the pending question, which can also reach the planner.
        question = hands._ask("Which presentation? Say its number.", None)
        self.choice = hands.pending
        self.choice.answer, self.choice.needs = answer, True
        return question + " " + ". ".join(labels)

    def start(self, length, start=None, chosen=None):
        b = self.brain
        if not self.enabled:
            return "Live presentations are off. Turn them on in my settings."
        if worker := getattr(self, "worker", None):
            worker.join(1)  # it answers just before it has ended
            if worker.is_alive():
                return "The presentation is still busy."
        if not b.screen_share or not b.at_unlocked_computer():
            return "I need control of this computer and screen sharing available here."
        if (b.lessons and b.lessons.on or b.between and b.between.on or b.recordings.take or b.voice_recording.state in ("asked", "reading")
                or b.walk and b.walk.on or b.dictation and b.dictation.on or b.actions.awaiting() or b.quizzing() or b.noting()):
            return "Finish what we're doing first, then ask me to present with you."
        self.choice = None
        if self.open_decks:
            try:
                if not b.screen_share.desktop or not b.screen_share._stage():
                    return "I need my display and access to the windows on this Mac first."
                choices = self.open_decks()
                if start == "check":
                    b.screen_share.desktop.windows()
                    for document in choices:
                        self.connect(document).close()
                    return ("Ready. No show is running. Turn on Do Not Disturb in Control Centre, "
                            "then say present with me.")
                if chosen is None:
                    if len(choices) > 1:
                        return self._choose(choices, length, start)
                    chosen = choices[0]
                elif chosen not in choices:
                    return "That presentation changed. Please start again."
            except ActionError as e:
                return str(e)
        elif start == "check":
            try:
                self.connect().close()
                return "Ready. No show is running. Say present with me."
            except Exception:
                return FRONT
        b.settle()
        self.commands = queue.Queue()
        self.current, self.auto, self.popup = None, None, 0
        self.error = ""
        self.closed.clear()
        self.active.set()
        ready = threading.Event()
        self.starting = threading.Event()
        self.expired = threading.Event()
        self.worker = threading.Thread(target=self._run, args=(length, ready, chosen, start), name="Live slides", daemon=True)
        self.worker.start()
        if not ready.wait(START_SECONDS):
            self.expired.set()
            if not self.starting.is_set():
                self.active.clear()
                return "The presentation took too long. I didn't start the show."
            # The start command may already have taken effect. Keep room speech isolated.
            return ""
        return self.error

    def _run(self, length, ready, chosen, start):
        """The deck and presenter display stay on this thread. Restore only a screen share we started."""
        share = self.brain.screen_share
        own, deck, started = False, None, False
        try:
            deck = self.connect(chosen) if chosen else self.connect()
            if self.expired.is_set() or self.closed.is_set():
                return
            own = not share.on
            share.projecting = True
            if own:
                share.start()
            if (not share.on or getattr(share, "_blind", False) or getattr(share, "_stuck", False)
                    or chosen and (share._unread or self.brain.actions._locked())):
                raise ActionError("I couldn't hide private windows. I left the slides alone.")
            self.starting.set()
            if self.expired.is_set() or self.closed.is_set():
                return
            if start:
                deck.begin(start)
            else:
                deck.begin()
            self.began = self.clock()
            self.until = self.began + length * 60
            self.slides = deck.slides
            self.current = deck.where()
            if self.current is None:
                raise ActionError("The show isn't running. Check the presentation and try again.")
            started = True
            ready.set()
            self._control(deck)
        except Exception as e:
            if not ready.is_set():
                self.error = str(e) if isinstance(e, ActionError) else ("I couldn't start that presentation." if chosen else FRONT)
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

    def timing(self):
        if self.on and self.current:
            now = self.clock()
            return {"elapsed": presenting._clock(max(0, now - self.began)),
                    "left": presenting._clock(max(0, math.ceil(self.until - now)))}

    def _control(self, deck):
        draw_at = 0
        while not self.closed.is_set():
            here = deck.where()
            if not here:
                break  # Esc or the presenting app ended the show
            if here != self.current:
                self.current, draw_at = here, 0
            if self.auto is not None:
                try:
                    if self.last_input() != self.auto:
                        self.auto = None
                except Exception:
                    self.auto = None
            later = next((s for s in self.slides if here[0] and s.number > here[0]), None)
            if self.clock() >= draw_at:
                times = self.timing()
                try:
                    deck.elapsed = times["elapsed"]
                    deck.draw(times["left"], shown(later.title) if later else "", self.clock() < self.popup)
                except Exception:
                    pass  # a monitor may have gone away
                draw_at = self.clock() + .25
            try:
                action, target, seen, done = self.commands.get(timeout=.25 if self.open_decks else .08)
            except queue.Empty:
                continue
            try:
                if action == "end":
                    deck.end()
                    continue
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
            elif action == "white":
                deck.white(state != WHITE)
            elif action == "resume" and state in (BLACK, WHITE):
                deck.black(False)
            elif action == "step":
                deck.step()
            elif action in ("about", "number") and target and any(s.number == target for s in self.slides):
                deck.go(target)
            elif action == "back":
                before = [s.number for s in self.slides if s.number < n]
                steps = target or 1
                if len(before) >= steps:
                    deck.go(before[-steps])
            elif action == "next" and later:
                deck.go(later.number)
            elif action == "ready" and later and state == RUNNING and self.auto is not None and self.last_input() == self.auto:
                deck.go(later.number)

    def hear(self, text, seen=None):
        """Pass only an action and a slide number to the presentation thread. Don't retain speech."""
        if self.prompter.speech is not None:
            return self.prompter.hear(text)
        seen = seen or self.current
        if not self.on or not seen:
            return
        match = order(text)
        if match:
            action, topic = match
            target = _about(self.slides, topic) if action == "about" else topic or None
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

        if self.prompter.speech is not None:
            return self.prompter.listen(mic, transcribe, bus, shutdown)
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
        if self.prompter.speech is not None:
            return self.prompter.close()
        if self.on:
            self.worker.join(2)
