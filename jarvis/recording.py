"""“Record my screen.” Only an explicit local request can arm it. The voice loop starts it after the reply."""
from __future__ import annotations

import math
import re
import threading
import time
from contextlib import ExitStack, closing
from dataclasses import dataclass
from pathlib import Path

from . import failures, file_io
from .request_words import after_preface
from . import clips, recording_files, screen_video, windows_capture
from .actions.pc import ActionError, EXE_NAMES
from .actions.runner import tidy
from .hud.recording import Sign
from .mac import IS_MAC, film, film_sign, hearing, silent_film

LIMIT = 600
MAC_LIMIT = 2 * 60 * 60
COUNTDOWN = 3
FOCUS_GRACE = 2.0  # seconds without a reliable password check
DISK = "There isn't enough space left in Videos."
GAME = "I can't put a recording sign over that game."
SAVED = "I saved your screen recording in Videos."
_SCREEN = r"(?:(?:my|this|the|your|current) )?(?:(?:whole|entire) )?(?:screen|desktop|display)"
_WINDOW = r"(?:(?:this|the|my|current|active|front|a) )?(?:(?:active|current|front|frontmost) )?window"
_APPS = {**EXE_NAMES, "vs code": "code", **{name: name for name in "chrome firefox discord excel notepad brave opera spotify".split()}}
_AREA = rf"(?:just )?(?:(?:this|a|the|an) )?(?:part|area|section|portion|region) of {_SCREEN}"
_TARGET = rf"(?P<target>{_SCREEN}|{_WINDOW}|{_AREA}|(?:the )?(?:{'|'.join(_APPS)})(?: window)?)"
_VOICE = r"(?:my (?:voice|mic(?:rophone)?)|(?:the )?mic(?:rophone)?)"
_SYSTEM = r"(?:(?:my |the )?(?:system|computer|desktop|game|mac)(?:'s)? (?:own )?)?(?:sound|audio)"
_BOTH = rf"(?:{_VOICE} and {_SYSTEM}|{_SYSTEM} and {_VOICE})"
_SILENT = r"(?:without (?:sound|audio|my voice)|with no (?:sound|audio)|silently)"
_SOUND = rf"(?:with (?:{_BOTH}|{_VOICE}|{_SYSTEM})(?: {_SILENT})?|{_SILENT})"
_START = re.compile(rf"(?:(?:record|(?:start|begin) recording) {_TARGET}|screen record|(?:start|begin) (?:a )?screen recording)"
                    rf"(?:,? (?P<before>{_SOUND}))?(?:,? for (?:the next )?(?P<length>[\w -]{{1,45}}?))?(?:,? (?P<after>{_SOUND}))?")
_LENGTH = re.compile(r"(?:(?P<n>\d{1,5}|[a-z -]+?) ?)?(?P<unit>s|sec(?:ond)?s?|m|min(?:ute)?s?|hours?)")
_STOP = re.compile(r"(?:stop|finish|end|quit) (?:the |my |this )?(?:screen |window )?recording(?: (?:my |the )?(?:screen|window))?")
_PAUSE = re.compile(r"pause(?: (?:the |my )?(?:screen |window )?recording)?")
_RESUME = re.compile(r"(?:carry on|resume|continue|keep going)(?: (?:with )?(?:the |my )?(?:screen |window )?recording)?")
_STATUS = re.compile(r"how long (?:have you|have we|have i) been recording(?: (?:my |the )?(?:window|screen))?|"
                     r"how long (?:is|has) (?:the |my |this )?(?:screen )?recording(?: been going)?|are you (?:still )?recording(?: my screen)?")


@dataclass(frozen=True)
class Request:
    target: str
    seconds: int | None
    voice: bool
    system: bool = False


def _seconds(length: str) -> int:
    if length in ("half a minute", "half minute"):
        return 30
    m = _LENGTH.fullmatch(length)
    if not m:
        return 0
    n = (m["n"] or "one").strip()
    count = int(n) if n.isdigit() else clips._NUMBERS.get(n, 0)
    return count * {"s": 1, "m": 60, "h": 3600}[m["unit"][0]]


def request(text: str) -> Request | None:
    m = _START.fullmatch(tidy(text.replace("’", "'")).lower())
    if not m:
        return None
    name = m["target"] or "screen"
    if re.fullmatch(_SCREEN, name):
        target = "screen"
    elif re.fullmatch(_AREA, name):
        target = "area"
    elif re.fullmatch(_WINDOW, name):
        target = "window"
    else:
        target = _APPS[name.removeprefix("the ").removesuffix(" window")]
    sound = [s for s in (m["before"], m["after"]) if s]
    silent = any(re.search(_SILENT, s) for s in sound)
    voice = not silent and any(re.search(_VOICE, s) for s in sound)
    system = not silent and any(re.search(_SYSTEM, s) for s in sound)
    return Request(target, _seconds(m["length"]) if m["length"] else None, voice, system)


def _duration(seconds: int) -> str:
    if seconds >= 3600 and seconds % 3600 == 0:
        return "an hour" if seconds == 3600 else f"{seconds // 3600} hours"
    minutes, rest = divmod(seconds, 60)
    if minutes:
        return ("a minute" if minutes == 1 else f"{minutes} minutes") + (f" and {_duration(rest)}" if rest else "")
    return f"{rest} second{'' if rest == 1 else 's'}"


class Take:
    def __init__(self, want: Request):
        self.want = want
        self.stop = threading.Event()
        self.paused = False
        self.seconds = 0.0
        self.count = COUNTDOWN
        self.check_space = 0.0
        self.unknown_since = None
        self.ready = 0.0  # when the countdown ends
        self.movie = None
        self.voice = None

    def shown(self):
        minutes, seconds = divmod(int(self.seconds), 60)
        label = f"REC in {self.count}" if self.count else f"{'Paused' if self.paused else 'REC'} {minutes:02}:{seconds:02}"
        return dict(on=True, label=label, paused=self.paused, countdown=self.count, voice=self.want.voice, system=self.want.system, seconds=int(self.seconds))


class Recorder:
    def __init__(self, brain, *, pin=None, desktop=None, sign=None, clock=time.monotonic, mac=IS_MAC):
        self.brain, self.mac, self.clock = brain, mac, clock
        settings = brain.cfg.raw.get("screen_recording") or {}
        self.enabled = settings.get("enabled", True)
        self.silent_only = mac and settings.get("mac_silent_only", False)
        self.here = self.enabled and not self.silent_only
        if self.silent_only:
            pin, desktop, sign = pin or self._mac_target, desktop or silent_film.desktop, sign or silent_film.Sign
        elif mac:
            pin, desktop, sign = pin or film.pin, desktop or film.desktop, sign or film_sign.Sign
        self.pin, self.desktop, self.sign = pin or windows_capture.pin, desktop or windows_capture.desktop, sign or Sign
        self.files = recording_files.Recordings(brain, lambda text: self.announce(text))
        self.changed, self.announce = lambda **data: None, lambda text: None
        self.mic, self.speaking, self._tapped = None, lambda: False, False
        self.take: Take | None = None
        self.pending = None
        self.thread = None
        self.closing = False
        self._checking = None
        self._shown = {"on": False}

    def _mac_target(self, name):
        """Authorize the native preflight before any system sound reaches the recorder.
        A successful check never arms the screen. That needs a new request."""
        display = silent_film.pin(name)
        if hearing.heard.is_set():
            return display
        runner = self.brain.actions
        if not runner:
            raise ActionError("Play a video and say catch what I miss to check system audio first.")
        question = ("Before the first silent recording I need to check system audio. This can include calls. "
                    "May I listen for up to three seconds without saving the sound?")
        approved = False

        def check(text):
            nonlocal approved
            approved = runner.pending is pending and self._local() and tidy(text).lower() in ("yes", "yes please")

        def test():
            nonlocal approved
            if not approved or not self._local() or self.closing or self.take or time.time() > pending.expires:
                return "I haven't checked the sound."
            approved = False
            self._safe()
            silent_film.Desk(display).check()
            self._checking = threading.Event()
            try:
                self._tell({"on": True, "label": "Checking system audio", "checking": True})
                return hearing.try_sound(self._checking) or "The sound check worked. Ask me again to start the silent recording."
            finally:
                self._checking = None
                self._tell({"on": False})

        runner._ask(question, test, themselves=True)
        runner.bind_message()
        pending = runner.pending
        pending.adjust = check
        return None

    def listen_to(self, mic, speaking):
        self.mic, self.speaking, self._tapped = mic, speaking, False

    def _private(self):
        record = getattr(self.brain, "record", None)
        return bool(record and record.on)

    def _tap(self, samples):
        if self._private():
            return
        take = self.take
        if take and take.want.voice and take.voice and not take.paused and not take.stop.is_set():
            take.voice.tap(samples)

    def shown(self):
        return self._shown

    def _tell(self, state):
        if state != self._shown:
            self._shown = state
            self.changed(**state)

    def _safe(self):
        lock = getattr(self.brain.stage, "lock", None)
        if lock and lock.up:
            raise ActionError(windows_capture.LOCKED)
        if self.brain.gaming and self.brain.gaming.off_limits():
            raise ActionError(GAME)

    def _local(self):
        b = self.brain
        return recording_files.local(b) and not (b.actions and b.actions._locked())

    def _microphone(self):
        if not self.mic or not getattr(self.mic, "_there", True):
            return "I need the microphone on to record your voice."
        if self.mic.muted() or self.mac and getattr(self.mic, "silent_for", lambda: 0)() > 5:
            return "Your microphone is muted. I need the microphone on to record your voice."

    def handle(self, text: str, fresh: bool = False):
        try:
            return self._handle(tidy(after_preface(text).replace("’", "'")), fresh)
        except ActionError as e:
            return str(e)
        except OSError:
            return "I couldn't get to the recording."

    def _handle(self, said, fresh):
        t = said.lower()
        want, take = request(t), self.take
        away = self.brain.on_schedule or self.brain.away_speaker is not None
        lesson = self.brain.lessons and self.brain.lessons.on
        if want:
            self.pending = None
            if not self._local():
                return "Ask me by name at this computer to record the screen."
            if not self.enabled or not (self.here or self.silent_only):
                return "Screen recording is off for Windows and Mac. Turn it on in config.yaml."
            if self.silent_only:
                if not hearing.supported():
                    return "I can't record the screen on a Mac."
                if want.target != "screen" or want.voice or want.system:
                    return silent_film.ONLY
            if want.target == "area" and not self.mac:
                return "I can record a selected area on a Mac. Here, ask for a screen or window."
            if want.system and not self.mac:
                return "I can only include the microphone. Say “record my screen with my voice”."
            if want.system and not film.modern():
                return film.NO_SOUND
            if lesson:
                return "Finish your lesson notes before starting a screen recording."
            if self.closing or take:
                return "I'm already recording." if take and not take.stop.is_set() else "I'm still saving the last recording."
            if want.seconds == 0:
                return "Give the recording length in seconds, minutes or hours."
            if want.voice and (why := self._microphone()):
                return why
            self._safe()
            try:
                target = self.pin(want.target)
                if self.silent_only:
                    if target is None:
                        return self.brain.actions.pending.question
                    if why := hearing.try_sound():
                        return why
                    self.here = True
                self._requested_at = self.clock()
                self.pending = want, target, self._requested_at
            except ActionError:
                raise
            except Exception:
                return "I couldn't find the screen or window to record."
            what = "the screen under your pointer" if want.target == "screen" else "that window"
            if self.silent_only:
                what = "the main screen"
            how = "with your microphone" if want.voice else "without sound"
            length = f" for {_duration(want.seconds)}" if want.seconds and want.seconds <= LIMIT else ""
            if self.mac and not self.silent_only:
                what = {"screen": "the main screen", "area": "the area you drag on the main screen"}.get(want.target, "that window")
                how = "microphone on" if want.voice else "microphone off"
                how += ", with Mac sound, which can include calls" if want.system else ", without Mac sound"
                length = f" for {_duration(want.seconds)}" if want.seconds else " for up to two hours"
            elif want.seconds and want.seconds > LIMIT:
                length = " for ten minutes at most"
            return f"I'll record {what}{length}, {how}. Say “stop recording” or click the red sign."
        if not lesson and _STOP.fullmatch(t):
            return "Stopping the recording." if self.stop() else "I'm not recording your screen."
        if not lesson and _STATUS.fullmatch(t):
            if not take:
                return "I'm not recording your screen."
            if take.count:
                return "I'm counting down."
            return f"{'Paused at' if take.paused else 'Recording for'} {_duration(int(take.seconds))}."
        if take and (_PAUSE.fullmatch(t) or _RESUME.fullmatch(t)):
            if away or not self._local():
                return "Ask me at this computer to change the recording."
            if self.silent_only:
                return "I can't pause this silent recording. Say “stop recording” to finish it."
            if take.stop.is_set():
                return "I'm saving the recording."
            if take.count:
                return "I'm still counting down."
            take.paused = bool(_PAUSE.fullmatch(t))
            return "Recording paused." if take.paused else "Carrying on."
        if take and recording_files.mentions(said, fresh):
            return "Wait until I've saved the recording."
        if fresh and t == "undo that" and self.brain.history.last().endswith(film.SAVED if self.mac else SAVED):
            return self.files.handle("delete that recording", True)
        return self.files.handle(said, fresh)

    def begin(self, text: str):
        """After the spoken answer. Only this exchange's original words can start the countdown."""
        pending, self.pending = self.pending, None
        if not pending or self.closing or self.take or not self.here or not self._local():
            return
        want, target, at = pending
        if request(text) != want or not 0 <= self.clock() - at <= 30:
            return
        self.take = Take(want)
        self.thread = threading.Thread(target=self._run, args=(self.take, target), name="screen recording", daemon=True)
        self.thread.start()

    def stop(self):
        trial = self._checking
        if trial:
            trial.set()
        take = self.take
        if take:
            take.stop.set()
        pending, self.pending = self.pending, None
        return bool(take or pending or trial)

    def close(self):
        self.closing = True
        self.stop()
        if self.thread and self.thread is not threading.current_thread():
            self.thread.join(5)

    def _run(self, take, target):
        why = ""
        try:
            if take.stop.is_set():
                raise ActionError("Recording cancelled.")
            folder = recording_files.movies() if self.mac else recording_files.videos()
            folder.mkdir(parents=True, exist_ok=True)
            if not screen_video.room(folder, 32 * 1024**2):
                raise ActionError("There isn't enough space left in Movies." if self.mac else DISK)
            self._safe()
            with self.desktop(target) as desk:
                self._permitted(take, desk)
                with closing(self.sign(take.stop.set)) as sign:
                    if self.mac and not self.silent_only:
                        desk.sign_pid = getattr(getattr(sign, "child", None), "pid", None)
                        if take.want.target == "area":
                            points = sign.select(desk.target.full, take.stop, desk.check)
                            desk.crop = film.rectangle(points, desk.target.full)
                    why = self._record(take, desk, sign, folder)
        except ActionError as e:
            why = str(e)
        except Exception as e:
            where = "Screen recording stopped unexpectedly." if take.movie and take.movie.ticks else "I couldn't start the screen recording."
            why = f"{where} {failures.caught(e)}"
        finally:
            take.stop.set()
            try:
                self._tell({"on": False})
            except Exception:
                pass  # even a broken display mustn't cost him the file
        try:
            said = self._saved(take, why)
        except Exception as e:
            said = f"I couldn't finish saving the recording. {failures.caught(e)}"
        self.take = None
        if not self.closing:
            self.announce(said)

    def _saved(self, take, why):
        movie = take.movie
        if not movie:
            return why or "Recording cancelled."
        try:
            movie.close()
        except Exception:
            why = "I ran out of room." if not screen_video.room(movie.path.parent) else "I couldn't save the end."
        if not movie.in_place():
            return "The recording file changed. I left it alone."
        if not movie.ticks:
            movie.path.unlink(missing_ok=True)
            return why or "Recording cancelled."
        try:
            indexed = screen_video.finish(movie.path)
        except ActionError as e:
            return str(e)
        except Exception:
            indexed = False
        if not indexed and not screen_video.playable(movie.path):
            return "I couldn't save a playable recording."
        saved = recording_files.new_file(movie.path.parent, source=movie.path)
        self.files.saved(saved, round(movie.ticks / screen_video.FPS))
        return (why + " " if why else "") + (film.SAVED if self.mac else SAVED)

    def _permitted(self, take, desk):
        asked = self.clock()
        if desk.check():
            take.unknown_since = None
            return True
        if self.mac:
            raise ActionError(windows_capture.PRIVATE)
        if take.unknown_since is None:
            take.unknown_since = asked
            if take.movie:
                take.movie.mute()
        if self.clock() - max(take.unknown_since, take.ready) >= FOCUS_GRACE:  # the first answer can take seconds, and has the countdown too
            raise ActionError(windows_capture.PRIVATE)
        return False

    def _check(self, take, desk, sign, folder):
        self._safe()
        safe = self._permitted(take, desk) and not self._private()
        if self.clock() >= take.check_space:
            if not screen_video.room(folder):
                raise ActionError("There isn't enough space left in Movies." if self.mac else DISK)
            take.check_space = self.clock() + 1
        if self.mac and take.want.voice and (why := self._microphone()):
            raise ActionError(why)
        if take.want.voice and not getattr(self.mic, "_there", True):
            raise ActionError("I lost the microphone, so I stopped.")
        state = take.shown()
        sign.show(state, desk.area)
        self._tell(state)
        return safe

    def _record(self, take, desk, sign, folder: Path):
        ready = take.ready = self.clock() + COUNTDOWN
        while not take.stop.is_set() and (self.clock() < ready or take.unknown_since is not None):
            take.count = max(1, math.ceil(ready - self.clock()))
            self._check(take, desk, sign, folder)
            sign.wait(0.08)
        if take.stop.is_set():
            return ""
        take.count = 0
        if self.silent_only:
            return silent_film.capture(self, take, desk, sign, folder, LIMIT)
        if take.want.system and take.want.voice:
            from .mac.film_stream import Mix
            take.voice = Mix(self.speaking, self.clock)
        elif take.want.voice or take.want.system:
            take.voice = screen_video.Voice(self.speaking if take.want.voice else lambda: False, self.clock)
        if take.want.voice and not self._tapped:
            self.mic.add_tap(self._tap)
            self._tapped = True
        take.movie = screen_video.Movie(recording_files.new_file(folder, staging=True), take.voice)
        deadline = self.clock() + (max(MAC_LIMIT, take.want.seconds or 0) if self.mac else LIMIT)
        while not take.stop.is_set():
            if self.clock() >= deadline:
                if self.mac:
                    return "I stopped at the two-hour limit." if not take.want.seconds or take.want.seconds <= MAC_LIMIT else ""
                return "I stopped at the ten-minute limit."
            if take.want.seconds and take.seconds >= take.want.seconds:
                break
            if take.paused:
                self._check(take, desk, sign, folder)
                sign.wait(0.08)
            else:
                with ExitStack() as live:
                    try:
                        self._film(take, desk, sign, live, deadline)
                    finally:
                        if take.voice:
                            take.voice.listen(None)
        return ""

    def _film(self, take, desk, sign, live, deadline):
        """A pause cuts time out. Uncertain focus keeps time but repeats only the last safe picture."""
        movie, fps = take.movie, screen_video.FPS
        source = since = None
        while not take.stop.is_set() and not take.paused and self.clock() < deadline:
            safe = self._check(take, desk, sign, movie.path.parent)
            if take.stop.is_set() or take.paused or self.clock() >= deadline:
                break
            if safe and source is None:
                if self.mac:
                    def pulse():
                        self._check(take, desk, sign, movie.path.parent)
                        if take.stop.is_set() or take.paused or self.clock() >= deadline:
                            raise ActionError("Recording stopped.")
                    sound = getattr(take.voice, "system", take.voice) if take.want.system else None
                    source = live.enter_context(closing(desk.open(sound, check=pulse)))
                else:
                    source = live.enter_context(closing(desk.open()))
                first_by = self.clock() + 3
            elif not safe and source is not None:
                live.close()  # discard the frame pool too, so no queued private picture can slip through on recovery
                source = None
            frame = source.read() if safe else None
            if self._private():
                frame = None
            if self.mac and safe:
                # Don't commit a picture acquired during a lock, a secure prompt or a lost sign.
                self._check(take, desk, sign, movie.path.parent)
            if since is None:
                if frame is None:
                    if safe and self.clock() > first_by:
                        raise ActionError("I couldn't get a picture from that screen or window.")
                    sign.wait(0.005 if safe else 1 / fps)
                    continue
                movie.prepare(frame)
                since = self.clock() - movie.ticks / fps
            if safe and take.voice and take.voice.since is None:
                take.voice.listen(since)
            if take.stop.is_set() or take.paused or self.clock() >= deadline:
                break
            tick = max(movie.ticks, int((self.clock() - since) * fps))  # skip late frames instead of falling behind
            if take.want.seconds and tick >= take.want.seconds * fps:
                take.seconds = take.want.seconds
                break
            movie.write(frame, tick)
            take.seconds = movie.ticks / fps
            sign.wait(max(0, since + take.seconds - self.clock()))
            if take.want.seconds and take.seconds >= take.want.seconds:
                break
