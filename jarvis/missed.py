""" "What did he just say?": a line missed in a film, a video or a call, told and played again.

Once the user turns it on, the last minute of what this PC plays is kept in memory, and nowhere else: each second pushes out
the one from a minute before, and all of it goes when it is turned off or Jarvis closes. It is off each time he starts, as it
hears whoever is on a call too, and the display says so for as long as it is on. Nothing is made of the sound until the
user asks. Then it is turned into words on this PC. The words are said and shown, and kept neither in the conversation (so no
model is sent them) nor in the log.

It needs Windows 10 2004 or later (music_pulse.py has how the sound is got at). On macOS 14.2 and later see mac/hearing.py.
"""
from __future__ import annotations

import math
import re
import subprocess
import threading
import time
from collections import deque
from collections.abc import Callable

import numpy as np

from .request_words import after_preface
from .clips import _LAST, _seconds
from .conversation import unkept
from .mac import IS_MAC, hearing
from .music_pulse import RATE, spotify_sound
from .personality import normalize

KEEP = 60                   # seconds of sound, and how long the line that was told is kept to be played
LOOKS = (15, 30, KEEP)      # seconds back to look for a line: no more than it takes
WORDS, MOST_WORDS = 8, 45   # a line shorter than WORDS comes with the one before it, up to MOST_WORDS together
TOGETHER = 2.5              # seconds between two lines that belong together
TAIL = 0.4                  # seconds his own voice can still be heard after he has finished
CALLED = 25                 # seconds in which "Hey Jarvis" is still when he was asked
SURE = 60                   # and for "shall I?"
SILENT = 1e-3               # nothing louder than this is no sound
HEAR_WAIT = 15              # maximum wait for one Mac speech recognition pass
HEARS = 16000               # what speech recognition takes

# ---------- what is said to him ----------
_PERSON = r"(?:man|woman|guy|girl|boy|lady|kid|teacher|narrator|presenter|host|actor|actress|speaker|commentator|reporter|character|person|video|film|movie)"
_WHO = rf"(?:he|she|they|it|someone|somebody|(?:that|this|the)(?: other)? {_PERSON})"
_ONE = rf"(?:he|she|(?:that|this|the)(?: other)? {_PERSON})"  # who "what did he say?" is about when nobody else fits
_NOW = r"(?:just now|just then|right then|right there|there|then|a (?:second|moment) ago)"
_LINE = r"(?:that|the last|his last|her last|their last) (?:line|bit|part|sentence)"
_LEAD = re.compile(r"^(?:(?:sorry|i missed (?:it|that)(?= what )|wait|hang on|hold on|hey|so|and|ok|okay|oh|um|please|quick|can you|could you|jarvis) )+|(?: (?:please|jarvis|sir|sorry))+$")
_JUST = re.compile(rf"what(?:'s| did| has| was| is)? {_WHO} just (?:say|said)(?: {_NOW})?|what did {_WHO} say {_NOW}|what was {_WHO} (?:just )?saying {_NOW}|what was just said|"
                   rf"what was (?:that|the last) line|what was the last thing {_WHO} said|what did i just miss|i (?:just )?(?:missed|didn't (?:catch|hear|get)) {_LINE}|"
                   rf"(?:say|repeat|tell me) {_LINE}(?: again)?|tell me what {_WHO} just said")
_SAID = re.compile(rf"what(?: did {_ONE} say| was {_ONE} saying)")
_SPAN = re.compile(rf"(?:what (?:was said|did (?:{_WHO}|i) (?:say|miss))|(?:tell|read|give|show) me(?: what (?:was|{_WHO}) said)?)(?: in| for| during)? {_LAST}")
_PLAY = re.compile(rf"(?:play|replay|let me hear|play me|play back)(?: back)? (?:{_LINE}|what {_WHO} (?:just )?said)(?: again| back| once more)*|(?:play|replay)(?: me)?(?: back)? {_LAST}(?: again| back)*")
_AGAIN = re.compile(r"(?:play|replay|let me hear|play me|play back)(?: back)? (?:it|that|him|her|them)(?: again| back| once more)*|(?:play )?again|once more|replay|play")
_BEFORE = re.compile(rf"(?:what (?:was |came |did {_WHO} say |about )?)?(?:just |right )?before (?:that|it|this)|(?:what (?:was|about) )?the (?:line|bit|one) before(?: (?:that|it))?|go(?: further)? back(?: further| more| a bit)*|further back")
_THIS = r"(?:(?:to )?(?:what's playing on )?(?:my|the|this|that) (?:pc|computer|laptop)(?:'s)?(?: sound| audio)?|to (?:this|the|my|that) (?:film|movie|video|show|episode|stream|call|meeting))"
_IT = r"(?:the |my )?missed lines?"
_ON = re.compile(rf"(?:start |keep |begin )?listen(?:ing)? {_THIS}|(?:start |keep )?catch(?:ing)? what i(?: might)? miss|(?:turn|switch) on {_IT}|(?:turn|switch) {_IT} on|{_IT} on|"
                 r"(?:start |begin )?keep(?:ing)? the last minute(?: of (?:sound|audio|what's playing|what i hear))?")
_OFF = re.compile(rf"(?:stop|quit|don't|do not) listen(?:ing)? {_THIS}|(?:stop|quit) catching what i(?: might)? miss|(?:turn|switch) off {_IT}|(?:turn|switch) {_IT} off|{_IT} off|"
                  r"stop keeping the last minute(?: of (?:sound|audio|what's playing|what i hear))?")
_STATUS = re.compile(rf"(?:are you|can you) (?:still )?(?:listen(?:ing)?|hear(?:ing)?) {_THIS}|(?:are|is) {_IT} on|are you (?:still )?catching what i miss")


# ---------- the sound ----------
def resampled(sound: np.ndarray, rate: int, to: int) -> np.ndarray:
    n = round(len(sound) * to / rate)
    if n == len(sound) or not n:
        return np.asarray(sound[:n], np.float32)
    waves, most = np.fft.rfft(sound), n // 2 + 1
    waves = waves[:most] if len(waves) >= most else np.pad(waves, (0, most - len(waves)))
    return (np.fft.irfft(waves, n) * (n / len(sound))).astype(np.float32)


class Minute:
    """The last minute of sound, by the time it was played. What is older is dropped as the new comes in."""

    def __init__(self, seconds: float = KEEP, rate: int = RATE):
        self.rate, self.most = rate, int(seconds * rate)
        self._blocks: deque[np.ndarray] = deque()
        self._held, self._end = 0, 0.0
        self._lock = threading.Lock()

    def add(self, block: np.ndarray, now: float):
        """block: what was played up to `now`, -1 to 1."""
        with self._lock:
            if not len(block):
                return
            missing = now - len(block) / self.rate - self._end if self._held else 0.0
            if missing > 0.25:  # nothing was playing, or the PC was asleep
                self._push(np.zeros(min(self.most, int(missing * self.rate)), np.int16))
                self._end = now
            else:
                self._end = self._end + len(block) / self.rate if self._held else now
            self._push((np.clip(block, -1, 1) * 32767).astype(np.int16))

    def _push(self, block: np.ndarray):
        self._blocks.append(block)
        self._held += len(block)
        self._trim(self.most)

    def expire(self, before: float):
        """A stalled tap or sleeping computer mustn't extend the minute."""
        with self._lock:
            self._trim(max(0, int((self._end - before) * self.rate)))

    def _trim(self, keep: int):
        while self._held > keep:
            old, extra = self._blocks[0], self._held - keep
            if len(old) <= extra:
                self._blocks.popleft()
                self._held -= len(old)
            else:
                self._blocks[0] = old[extra:].copy()  # a copy, or the whole block stays in memory
                self._held -= extra

    def held(self) -> int:
        return self._held

    def begins(self) -> float:
        with self._lock:
            return self._end - self._held / self.rate

    def take(self, begin: float, end: float) -> np.ndarray:
        with self._lock:
            if not self._held:
                return np.zeros(0, np.float32)
            first = self._end - self._held / self.rate
            a, b = (min(self._held, max(0, round((t - first) * self.rate))) for t in (begin, end))
            return np.concatenate(self._blocks)[a:b].astype(np.float32) / 32767

    def clear(self):
        with self._lock:
            self._blocks.clear()
            self._held = 0


class pc_sound(spotify_sound):
    """All that this PC plays, whichever output it goes to. Windows gives the sound of one program, or of all but one, so it is asked
    for all but that of a program which makes none. Not Jarvis's own: what he has opened counts as his, a browser or a player too."""
    all_but = True

    def __init__(self):
        super().__init__(0)
        self._quiet = None

    def __enter__(self):
        self._quiet = subprocess.Popen(["cmd.exe", "/d", "/q"], stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))  # it waits, and ends when Jarvis does
        self.pid = self._quiet.pid
        try:
            return super().__enter__()
        except BaseException:
            self._let_go()
            raise

    def __exit__(self, *how):
        super().__exit__(*how)
        self._let_go()

    def _let_go(self):
        try:
            self._quiet.stdin.close()
            self._quiet.wait(2)
        except Exception:
            self._quiet.kill()


class Heard(str):
    """The line as it was played, for his voice to play instead of saying it (StreamingSpeaker._made)."""
    pause = 0.0

    def __new__(cls, text: str, sound: np.ndarray | Callable[[], np.ndarray]):
        self = super().__new__(cls, text or "...")
        self._sound = sound
        return self

    def sound(self, rate: int) -> np.ndarray:
        data = self._sound() if callable(self._sound) else self._sound
        top = float(np.abs(data).max(initial=0))
        return resampled(data, RATE, rate) * min(8.0, 0.7 / max(top, SILENT))


# ---------- the line ----------
def sentences(pieces) -> list[tuple[float, float, str]]:
    """Speech recognition breaks off anywhere: its pieces (start, end, text) put together up to each full stop."""
    out: list[tuple[float, float, str]] = []
    going = False
    for start, end, text in pieces:
        if going and start - out[-1][1] < TOGETHER:
            out[-1] = (out[-1][0], end, f"{out[-1][2]} {text}")
        else:
            out.append((start, end, text))
        going = not re.search(r"[.!?؟…][\"'”’)]*$", text)
    return out


def last_line(said: list[tuple[float, float, str]]) -> tuple[float, float, str]:
    """The last thing said that makes sense by itself."""
    said = list(said)
    if len(said) > 1 and len(said[-1][2].split()) < 4 and not re.search(r"[.!?؟…]\W*$", said[-1][2]):
        said.pop()  # the next one had only begun
    start, end, text = said.pop()
    while said and len(text.split()) < WORDS and start - said[-1][1] < TOGETHER and len(f"{said[-1][2]} {text}".split()) <= MOST_WORDS:
        before = said.pop()
        start, text = before[0], f"{before[2]} {text}"
    return start, end, text


def _ago(seconds: float) -> str:
    n = round(seconds)
    return "just now" if n < 3 else f"{n} seconds ago" if n < 58 else "a minute ago"


class Missed:
    def __init__(self, *, user: str = "sir", listen=None, mac: bool = IS_MAC, clock=time.time, talking=lambda: False, woken=lambda: 0.0, muted=lambda: False,
                 box=lambda **what: None, retry: float = 2.0):
        """listen() opens the PC's sound. talking(): he is, so that isn't kept. woken(): when he was called, or 0 if this wasn't said after his name.
        muted(): his voice is off. box(text=, heard=, seconds=) shows the line over the film."""
        self.user, self.mac, self.clock, self.retry = user, mac, clock, retry
        self._sound, self.talking, self.woken, self.muted, self.box = listen or (hearing.Sound if mac else pc_sound), talking, woken, muted, box
        self.hear = None                    # speech recognition with times, set by the voice loop
        self.changed = lambda **what: None  # for the display
        self.tell = lambda text: None       # to say something by himself
        self.minute = Minute()
        self.on = False
        self.card: dict | None = None
        self.told: tuple[float, float, Heard, float] | None = None  # the line last told: from, to, its sound, and when that was
        self.asked = ""                     # the last request about this, set by the brain
        self._play: Heard | None = None
        self._sure = 0.0
        self.visible = lambda: True
        self._trying = self._verified = False
        self._recognizing = threading.Lock()
        self._stop = threading.Event()
        self._lock = threading.Lock()

    @property
    def here(self) -> bool:
        """Whether this computer can do it, for the guide."""
        return not self.mac or self._verified

    # ---------- by voice ----------
    def handle(self, text: str, fresh: bool = False, away: bool = False, theirs: bool = False) -> str | None:
        """What to say if this is about a missed line, or None. fresh: the last thing talked about was this. away: asked from the phone or
        the other computer. theirs: it could as well be about a message that was just read."""
        self.card, self._play = None, None
        t, was = normalize(after_preface(text).replace("’", "'")), None
        while t != was:
            was, t = t, _LEAD.sub("", t).strip()
        sure, self._sure = self._sure, 0.0
        if fresh and sure > self.clock() and not away:
            from .actions.runner import confirm_reply

            answer = confirm_reply(text)
            if answer:
                return self.start() if answer == "yes" else f"Very good, {self.user}. I'm not listening."
        want, begin = self._wanted(t, fresh, theirs)
        if not want:
            return None
        if self.mac and not hearing.supported():
            return f"I can't do that on a Mac, {self.user}: it doesn't let me hear what it plays. On your Windows PC I can."
        if want == "off":
            return self.stop()
        if want == "status":
            return f"I'm keeping the last minute of what this PC plays, {self.user}, and nothing more." if self.on else f"I'm not listening to this PC, {self.user}. Say catch what I miss, and I will."
        if away:
            return f"I only do that for someone who is at the PC itself, {self.user}."
        if want == "on":
            return self.start()
        if not self.on:
            if self.mac:
                return f"I haven't been listening to this Mac, {self.user}. Play the video and say “catch what I miss” first."
            self._sure = self.clock() + SURE
            return f"I haven't been listening to this PC, {self.user}, so I missed it too. Shall I keep the last minute of its sound from now on?"
        return self._find(want, begin)

    def _wanted(self, t: str, fresh: bool, theirs: bool) -> tuple[str, float]:
        """on, off, status, line, before, span (with how many seconds), again or play, or "" for something else."""
        for want, rx in (("off", _OFF), ("status", _STATUS), ("on", _ON)):
            if rx.fullmatch(t):
                return want, 0
        if m := _SPAN.fullmatch(t):
            seconds = _seconds(m)
            return ("span", min(KEEP, seconds)) if seconds and (self.on or "miss" in t) else ("", 0)
        if m := _PLAY.fullmatch(t):
            return "play", min(KEEP, _seconds(m) or 0)
        if theirs:
            return "", 0
        if _JUST.fullmatch(t) or self.on and _SAID.fullmatch(t):
            return "line", 0
        if fresh and self.told:
            return ("again", 0) if _AGAIN.fullmatch(t) else ("before", 0) if _BEFORE.fullmatch(t) else ("", 0)
        return "", 0

    def _find(self, want: str, seconds: float) -> str:
        session = self._stop
        if self.mac and not self.visible():
            return self.stop()
        now = self.clock()
        self.sweep()
        if want in ("again", "play") and not seconds and self.told:
            return self._again()
        if self.hear is None:
            return f"I can't turn it into words without my speech recognition, {self.user}. Start me in voice mode for that."
        called = self.woken()
        end = called if 0 <= now - called < CALLED else now
        if want == "before":
            if not self.told:
                return f"That line is gone, {self.user}. I only keep a minute."
            end = self.told[0]
            if end - self.minute.begins() < 1:
                return f"That's as far back as I've kept, {self.user}."
        try:
            line = self._last_seconds(end, seconds) if seconds else self._line(end)
        except Exception as e:
            print(f"[missed] {e.__class__.__name__}")
            return f"I heard it, {self.user}, but I couldn't make it out."
        if line is None:
            if want == "before":
                return f"That's as far back as I've kept, {self.user}."
            quiet = np.abs(self.minute.take(end - KEEP, end)).max(initial=0) < SILENT
            if quiet and self.mac:
                return hearing.QUIET
            return f"Nothing has been playing that I could hear, {self.user}." if quiet else f"I listened back, {self.user}, but nobody said anything I could make out."
        start, stop, text = line
        with self._lock:
            if not self.on or self.mac and (session.is_set() or session is not self._stop or not self.visible() or self.clock() - start >= KEEP):
                return f"I've stopped listening or that line is gone, {self.user}."
            first = max(start - 0.25, self.minute.begins())
            # The speaker remembers recent sentences for echo detection. On Mac it must never own a second copy of the audio.
            def take():
                if session.is_set() or self.mac and (not self.visible() or self.clock() - first >= KEEP):
                    return np.empty(0, np.float32)
                return self.minute.take(first, stop + 0.35)
            piece = Heard(unkept(text), take) if self.mac else Heard(text, take())
            self.told = (start, stop, piece, first if self.mac else now)
            when = f"the last {round(seconds)} seconds" if seconds else _ago(now - start)
            self.card = {"title": "What you missed", "text": unkept(f"“{text}”"), "kind": "missed", "when": when, "key": "missed"}
        self.box(text=f"“{text}”", heard=when, seconds=min(25.0, 5 + len(text.split()) / 2.5))
        if want == "play":
            return self._again()
        return f"{when[:1].upper()}{when[1:]}: {unkept(f'“{text}”')}"

    def _again(self) -> str:
        if self.muted():
            return f"My voice is muted, {self.user}, so you wouldn't hear it. The words are on your display."
        self._play = self.told[2]
        if not self.mac:
            self.told = (*self.told[:3], self.clock())
        return f"Here it is, {self.user}."

    def _said(self, begin: float, end: float) -> list[tuple[float, float, str]]:
        sound = self.minute.take(begin, end)
        top = float(np.abs(sound).max(initial=0))
        if top < SILENT:
            return []
        begin = max(begin, self.minute.begins())
        samples = np.clip(resampled(sound, RATE, HEARS) * min(20.0, max(1.0, 0.5 / top)), -1, 1)
        pieces = self._transcribe(samples) if self.mac else self.hear(samples)
        return [(begin + a, min(end, begin + b), text) for a, b, text in sentences(pieces)]

    def _transcribe(self, samples):
        """Never queue more private audio behind a stalled recognizer."""
        if not self._recognizing.acquire(blocking=False):
            raise TimeoutError()
        done, stop, result = threading.Event(), self._stop, []
        def work():
            try:
                if not stop.is_set():
                    result.append(list(self.hear(samples)))
            except Exception:
                pass  # decoder errors may include someone else's words
            finally:
                samples.fill(0)
                self._recognizing.release()
                done.set()

        threading.Thread(target=work, name="missed line", daemon=True).start()
        deadline = time.monotonic() + HEAR_WAIT
        while not done.wait(0.05):
            if stop.is_set() or time.monotonic() >= deadline:
                raise TimeoutError()
        if stop.is_set() or not result:
            raise OSError()
        return result[0]

    def _line(self, end: float) -> tuple[float, float, str] | None:
        for back in LOOKS:
            begin, first = end - back, self.minute.begins()
            said = self._said(begin, end)
            if said:
                line = last_line(said)
                if line[0] - begin > 0.6 or begin <= first:  # else it may have begun before that
                    return line
            if begin <= first:
                break
        return last_line(said) if said else None

    def _last_seconds(self, end: float, seconds: float) -> tuple[float, float, str] | None:
        said = self._said(end - seconds, end)
        return (max(end - seconds, self.minute.begins()), end, " ".join(text for _, _, text in said)) if said else None

    def to_play(self) -> Heard | None:
        """What is to be played now that he has answered."""
        piece, self._play = self._play, None
        return piece

    def sweep(self):
        """The line that was told goes after a minute too."""
        now = self.clock()
        if self.mac:
            self.minute.expire(now - KEEP)
        if self.told and now - self.told[3] > KEEP:
            self.told = self._play = self.card = None

    # ---------- on and off ----------
    def start(self) -> str:
        with self._lock:
            if self.on:
                return f"I already am, {self.user}. Ask me what he just said whenever you miss something."
            if self.mac and not self.visible():
                return "Open my display first so I can show when I'm listening."
            if self._trying:
                return "I'm still checking the sound."
            self._trying = True
            self._failure = hearing.QUIET
            self._stop, opened = threading.Event(), threading.Event()
            stop = self._stop
            threading.Thread(target=self._listen, args=(stop, opened), name="missed", daemon=True).start()
        if not opened.wait(6):
            with self._lock:
                if stop is self._stop and self._trying:
                    stop.set()
                    self._trying = False
        if stop.is_set() or not self.on:
            if self.mac:
                return self._failure
            return f"I can't hear what this PC plays, {self.user}. It needs Windows 10 from 2020 or later."
        if not self.mac:
            self._show()
        return (f"I'm keeping the last minute of what this PC plays, {self.user}, in memory only. Ask what he just said when you miss something. "
                "If you're on a call, do tell them.")

    def stop(self) -> str:
        was = self.on
        self.close()
        return f"I've stopped listening to this PC, {self.user}, and what I had is gone." if was else f"I wasn't listening to this PC, {self.user}."

    def turn_off(self):
        self.close()

    def close(self):
        with self._lock:
            self.on = self._trying = False
            self._stop.set()
            self.told = self._play = self.card = None
            self.minute.clear()
        self._show()

    def state(self) -> dict:
        return {"on": self.on}

    def _show(self):
        self.changed(**self.state())

    def _listen(self, stop: threading.Event, opened: threading.Event):
        failed, talked = 0, -math.inf
        while not stop.is_set():
            try:
                source = (hearing.Sound(permitted=lambda: not stop.is_set() and self.visible())
                          if self._sound is hearing.Sound else self._sound())
                with source as sound:
                    if self.mac and not self.visible():
                        raise OSError("Display unavailable")
                    with self._lock:
                        if stop.is_set():
                            opened.set()
                            return
                        self.on, self._trying, self._verified = True, False, True
                    if self.mac:
                        self._show()
                    opened.set()
                    since = last_block = time.monotonic()
                    while not stop.wait(0.05):
                        if self.mac and not self.visible():
                            self.close()
                            return
                        block, now = sound.read(), time.monotonic()
                        if self.mac and now - last_block > hearing.TRY_SECONDS:
                            raise OSError(hearing.MISSING)  # slept or lost even a non-empty callback
                        if self.mac and not len(block):
                            self.sweep()
                            continue
                        last_block = now
                        if self.talking():
                            talked = now
                        if now - talked < TAIL:
                            block = np.zeros_like(block)
                        with self._lock:
                            if stop.is_set():  # turned off meanwhile: nothing more goes in
                                break
                            self.minute.add(block, self.clock())
                            self.sweep()
                        failed = 0 if now - since > 30 else failed
            except Exception as e:  # an older Windows, or its sound service starting again
                if self.mac:
                    if not stop.is_set():
                        working = opened.is_set()
                        self._failure = hearing.QUIET if isinstance(e, PermissionError) else hearing.MISSING
                        self.close()
                        opened.set()
                        if working:
                            self.tell(hearing.MISSING)
                    else:
                        opened.set()  # Stop interrupted the initial audio check
                    return
                failed += 1
                print(f"[missed] can't hear this PC ({e.__class__.__name__}: {e}).")
                if failed < 3:
                    stop.wait(self.retry)
                elif not stop.is_set():
                    working = opened.is_set()
                    self.close()
                    opened.set()
                    if working:
                        self.tell(f"I can't hear what this PC plays any more, {self.user}, so I've stopped listening to it.")


def make_missed(cfg, brain) -> Missed | None:
    """From `missed_lines:` in config.yaml. None when it is switched off."""
    if not (cfg.raw.get("missed_lines") or {}).get("enabled", True):
        return None
    return Missed(user=str(cfg.raw.get("user_name", "sir")), woken=lambda: brain.woken_at if brain.woken_at > brain.cast.spoke_at else 0.0)
