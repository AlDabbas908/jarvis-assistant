"""Scroll a private script using the live presentation microphone. No assistant turns or transcript."""
from __future__ import annotations

import re
import threading
import time
from collections import defaultdict
from pathlib import Path

from . import failures
from . import arabic, presenting
from .actions.front_text import file_text
from .actions.runner import plain
from .conversation import shown, unkept
from .request_words import after_preface

_START = re.compile(r"(?:scroll (?:my|the|this) (?:speech|script)|(?:start|open|show|turn on) (?:my |the |a )?(?:tele ?prompter|autocue)|(?:the |that )?thing that scrolls (?:my|the) (?:script|speech))"
                    r"(?: (?:from|using|with) (?:my |the |this )?(?:(?P<clip>clipboard|what i (?:just )?copied)|"
                    r"(?P<notes>(?:power ?point )?(?:speaker(?:'s)? )?notes|power ?point)|(?:selected |open )?(?:file|document)))?")
_CONTROLS = {"pause", "resume", "faster", "slower", "back a bit", "bigger", "stop"}
NOTICE = "I can't hear clearly. I'll scroll steadily. Check the microphone."


def request(text):
    if not re.search("scroll|tele ?prompter|autocue", text, re.I):
        return None
    if m := _START.fullmatch(plain(after_preface(text)).lower()):
        return "clipboard" if m["clip"] else "notes" if m["notes"] else "file"


def script(brain, source):
    """Only the explicitly chosen source. Never fall through to a recent file, a web page or the clipboard."""
    if source == "clipboard":
        from .copied import secret

        text = brain.selection.desk.copied() if brain.selection else ""
        if not text or secret(text):
            raise ValueError
    else:
        front = brain.file_jobs.in_front if brain.file_jobs else None
        kind, paths = front.look() if front else ("", None)
        if kind != "files" or not paths or len(paths) != 1:
            raise ValueError
        path = Path(paths[0])
        if path.suffix.lower() == ".pptx":
            from pptx import Presentation

            text = "\n".join(notes.text for slide in Presentation(str(path)).slides
                             if slide._element.get("show") not in ("0", "false") and slide.has_notes_slide
                             and (notes := slide.notes_slide.notes_text_frame) is not None)
        elif source == "notes":
            raise ValueError
        else:
            text = "\n".join(part[1] for part in file_text(str(path)).parts)
    return unkept(text)


class TooLong(ValueError):
    pass


class Speech:
    """The next word to read. Index only the script. A recognition result lives for one match."""
    def __init__(self, text, pace=125, clock=time.monotonic):
        if len(text) > 200_000:
            raise TooLong
        self.text, self.clock, self.pace = text, clock, pace
        self.words, self.display = [], []
        self.places = defaultdict(list)
        for i, word in enumerate(shown(text).split()):
            for key in arabic.same(word).split():
                self.places[key].append(len(self.words))
                self.words.append(key)
                self.display.append(i)
        if len(self.words) > presenting.MAX_WORDS:
            raise TooLong
        if not self.words:
            raise ValueError
        self.at = self.size = self.misses = 0
        self.paused = self.steady = False
        self.last = clock()
        self.notice_until = None

    def _match(self, heard):
        """Anchor on a phrase anywhere, breaking ties by proximity. A lone word must be right here."""
        best, end = (0, 0, 0), None
        for j in range(len(heard) - 1, -1, -1):
            for i in self.places.get(heard[j], ()):
                length = 1
                while length <= min(i, j) and self.words[i - length] == heard[j - length]:
                    length += 1
                start = i + 1 - length
                if length == 1 and (len(heard) != 1 or i != self.at):
                    continue
                if length == 2 and abs(start - self.at) > 12 and len(heard[j - 1] + heard[j]) < 7:
                    continue  # "of the" alone shouldn't jump a page
                score = length, j, -abs(start - self.at)
                if score > best:
                    best, end = score, i + 1
        return end

    def order(self, text):
        """Even a command on a line of its own is speech if those words occur in the script."""
        t = arabic.same(text)
        action = re.sub(r"^(?:hey )?jarvis ", "", t)
        if action in _CONTROLS:
            phrase = t.split()
            if not any(self.words[i:i + len(phrase)] == phrase for i in self.places.get(phrase[0], ())):
                return action

    def hear(self, text, controls=True):
        text = shown(text)
        if controls and (action := self.order(text)):
            return self.control(action)
        if self.paused:
            return
        heard = arabic.same(text).split()[-12:]
        end = self._match(heard)
        if end is not None:
            self.at, self.misses, self.steady = end, 0, False
        else:
            # Allow an aside. An empty recognition is stronger evidence than an unfamiliar phrase.
            self.misses += 1 if heard else 2
            if self.misses >= 6:
                self.fallback()

    def fallback(self):
        if not self.steady:
            self.steady, self.last = True, self.clock()
            if self.notice_until is None:
                self.notice_until = self.last + 5

    def control(self, action):
        self.tick()
        if action == "stop":
            return "stop"
        if action == "toggle":
            self.paused = not self.paused
        elif action in ("pause", "resume"):
            self.paused = action == "pause"
        elif action in ("faster", "slower"):
            self.pace = min(260, max(50, self.pace + (15 if action == "faster" else -15)))
        elif action == "back a bit":
            self.at = max(0, int(self.at) - 8)
        elif action == "bigger":
            self.size = min(4, self.size + 1)

    def tick(self):
        now = self.clock()
        if self.steady and not self.paused:
            self.at = min(len(self.words), self.at + (now - self.last) * self.pace / 60)
        self.last = now
        notice = NOTICE if self.notice_until and now < self.notice_until else ""
        mode = "Paused" if self.paused else "Steady" if self.steady else "Following"
        return self.display[min(int(self.at), len(self.words) - 1)], self.size, mode, self.pace, notice


class Teleprompter:
    def __init__(self, brain, active):
        from .hud.prompter import Window

        config = brain.cfg.raw.get("teleprompter") or {}
        self.enabled = config.get("enabled", True)
        pace = config.get("words_per_minute", 125)
        self.pace = pace if isinstance(pace, int) and 50 <= pace <= 260 else 125
        self.brain, self.active, self.window = brain, active, Window
        self.speech = None
        self.lock = threading.Lock()
        self.waiting = []
        self.done = threading.Event()

    def _private(self):
        b = self.brain
        return not (b.actions._locked() or b.guard and b.guard.guarding or b.remote and b.remote.at_it()
                    or b.screen_share and b.screen_share.on or getattr(b.stage, "presenting", False)
                    or b.recordings.take or b.discord_call and b.discord_call.busy() or b.walkie and b.walkie.on)

    def handle(self, text):
        b = self.brain
        source = request(text)
        if not source or self.active.is_set() or b.dictation and b.dictation.on or b.pipelines and (b.pipelines.match(text) or b.pipelines.teaching(text)):
            return None
        if not self.enabled:
            return "The teleprompter is off. Turn it on in my settings."
        if not b.at_unlocked_computer() or not self._private():
            return "Use the teleprompter here on your unlocked computer, outside a call, recording or screen share."
        if (b.actions.awaiting() or b.quizzing() or b.noting() or b.lessons and b.lessons.on or b.between and b.between.on
                or b.walk and b.walk.on or b.voice_recording.state in ("asked", "reading") or b.aloud and b.aloud.on):
            return "Finish what we're doing first, then ask me to scroll your speech."
        b.settle()
        try:
            speech = Speech(script(b, source), self.pace)
        except TooLong:
            return "That's too long for one speech. Try a shorter section."
        except Exception as e:  # no file names, contents or exception text in a reply
            if failures.kind(e) != "other":
                return failures.caught(e)
            if source == "clipboard":
                return "Copy the text of your speech first. I leave possible passwords alone."
            if source == "notes":
                return "Open or select one saved PowerPoint file with speaker notes first."
            return "Open or select one saved Word, text, Markdown or PDF file, or a PowerPoint with notes."
        if not self._private():
            return "I can't show the speech in public. Ask me at the unlocked computer in private."
        self.opening_error = ""
        self.done.clear()
        self.speech, self.listening = speech, time.monotonic()
        self.active.set()
        ready = threading.Event()
        self.worker = threading.Thread(target=self._run, args=(speech, ready), name="Teleprompter", daemon=True)
        self.worker.start()
        if not ready.wait(12):
            self.close()
            return "The teleprompter took too long to open. Try a shorter speech."
        if self.speech is speech and not self.done.is_set():
            return ""
        return self.opening_error or "The teleprompter closed. Check that the screen is private."

    def _run(self, speech, ready):
        try:
            with self.window(shown(speech.text)) as window:
                self.listening = time.monotonic()
                last = None
                while not self.done.is_set() and self._private():
                    with self.lock:
                        # A missing or stalled voice loop. Healthy silence still checks in.
                        if time.monotonic() - self.listening > 4:
                            speech.fallback()
                        state = speech.tick()
                    if state != last:
                        window.draw(state)
                        last = state
                    ready.set()
                    if key := window.key(.08):
                        with self.lock:
                            if speech.control(key) == "stop":
                                break
        except (EOFError, OSError, RuntimeError) as e:
            if not ready.is_set():
                self.opening_error = "I couldn't open the teleprompter window. " + failures.caught(e)
        finally:
            with self.lock:
                self.speech = None
                self.active.clear()
                waiting, self.waiting = self.waiting, []
            ready.set()
            for say in waiting:
                say()

    def hold(self, say):
        with self.lock:
            if self.speech is None:
                return False
            self.waiting.append(say)
            return True

    def hear(self, text, *, speech=None, controls=True):
        with self.lock:
            if self.speech is None or speech is not None and speech is not self.speech:
                return
            if self.speech.hear(unkept(text), controls) != "stop":
                return
        self.close()

    def listen(self, mic, transcribe, bus, shutdown):
        """Short pieces, including speech while the preceding piece was recognised. Silence is not a miss."""
        from .voice_in import SAMPLE_RATE, record_utterance

        speech = self.speech
        if speech is None:
            return

        def discard():
            return shutdown.is_set() or self.speech is not speech or self.done.is_set() or bus.muted["mic"] or getattr(bus, "voice", False)

        cut = False
        while self.speech is speech and not shutdown.is_set() and not self.done.is_set():
            self.listening = time.monotonic()
            # A noise gate can give digital silence during a perfectly ordinary pause.
            silent = not getattr(mic, "heard_anything", True) and mic.silent_for() > 5
            if bus.muted["mic"] or not getattr(mic, "there", True) or silent:
                with self.lock:
                    speech.fallback()
            if bus.muted["mic"] or getattr(bus, "voice", False):  # don't follow his own alarm
                if hasattr(mic, "flush"):
                    mic.flush()
                self.done.wait(.1)
                continue
            try:
                audio = record_utterance(mic, .32, 2, start_timeout=.7, keep=True, discard=discard, prepare=presenting.louder)
                if audio is None:
                    cut = False
                    continue
                # No clips cut out of a longer sentence can be voice commands.
                whole, cut = not cut, len(audio) > 2 * SAMPLE_RATE
                words = " ".join(s for _, _, s in transcribe.timed(audio)) if hasattr(transcribe, "timed") else transcribe(audio)
                controls = whole and not cut
                if controls and (order := speech.order(words)) and hasattr(transcribe, "careful"):
                    controls = speech.order(transcribe.careful(audio)) == order
                if discard():
                    continue
                if time.monotonic() - self.listening > 4:
                    # Neither jump back to an old line nor act on an old "stop".
                    mic.flush()
                    cut = True
                    with self.lock:
                        speech.fallback()
                else:
                    self.hear(words, speech=speech, controls=controls)
            except Exception:
                with self.lock:
                    speech.fallback()
                self.done.wait(.1)

    def close(self):
        if self.speech is not None:
            self.done.set()
            self.worker.join(2)
