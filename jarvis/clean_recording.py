"""Local recording requests and their short-lived before/after comparison."""
from __future__ import annotations

import re
import tempfile
import threading
from dataclasses import dataclass
from pathlib import Path

from .actions.pc import ActionError
from .actions.runner import plain
from .file_work import CantDo
from .files import TYPES, Want
from .media_edits import MOST_VIDEO_BYTES, MOVIES
from .recording_files import _stamp

AUDIO = {"." + ext for ext in TYPES["audio"]} | {".opus", ".aiff", ".aif"}
LABELS = {"noise": "less noise", "louder": "clearer voice", "pauses": "shorter pauses"}
_KIND = r"(?:audio(?: file| recording)?|sound(?: file)?|video|clip|recording|file)"
_NOISE = r"(?:the )?(?:background )?(?:noise|hiss|hum)"
_PAUSES = r"(?:the )?(?:silences?|(?:long )?(?:pauses|gaps))"
_REQUESTS = (
    ("noise", rf"(?:take|get) {_NOISE} out of (.+)"),
    ("noise", rf"(?:take out|remove|reduce|get rid of) {_NOISE} (?:from|in|on) (.+)"),
    ("noise", r"(?:clean up|denoise) (?P<media>.+)"),
    ("louder", r"(?:make (?:my|the) voice louder|turn up (?:my|the) voice) (?:in|on) (.+)"),
    ("louder", r"make (?P<media>.+) louder"),
    ("pauses", rf"(?:cut out|trim|remove|take out|shorten) {_PAUSES}(?: (?:from|in|of) (.+))?"),
    ("pauses", rf"cut {_PAUSES} out(?: of (.+))?"),
)
_ADJUST = {"more", "less", "leave the breaths in", "keep the breaths", "only the first minute", "just the first minute"}
_COMPARE = "Shall I play up to ten seconds of the noisiest part before and after, here on this computer?"
_PLAYED = "That was the original, then the copy."
_LATER = ' Say “compare the recording” to hear a before and after.'


def request(text):
    return _request(plain(text).lower())


def _request(said):
    if len(said) > 240 or re.search(r"[:/\\\0]|\b(?:microphone|mic|discord|call|captions?|subtitles?|transcribe|write up|and|then)\b", said):
        return None
    said, minute = re.subn(r",? (?:only|just)(?: for)? the first minute$", "", said)
    for mode, pattern in _REQUESTS:
        match = re.fullmatch(pattern, said)
        if not match:
            continue
        target = match[1] or "this"
        # Bare loudness and clean-up requests also belong to volume and housekeeping.
        pointed = re.fullmatch(rf"(?:this|that|it|the (?:selected|open))(?: {_KIND})?", target)
        named = re.search(r"\b(?:recording|video|clip|audio|sound file)\b", target) or Path(target).suffix in AUDIO | MOVIES
        if not named and (not pointed or "media" in match.groupdict()):
            continue
        return ("this" if pointed else target), (mode, 0, False, bool(minute))


def check(path, options):
    """Checked again in the child. No paths, filter names or expressions in the options."""
    if (not isinstance(options, (tuple, list)) or len(options) != 4 or not isinstance(options[0], str)
            or options[0] not in LABELS or type(options[1]) is not int or abs(options[1]) > 1
            or any(type(b) is not bool for b in options[2:])):
        raise CantDo("I couldn't work out how to clean that recording.")
    if path.is_symlink() or not path.is_file() or not 0 < path.stat().st_size <= MOST_VIDEO_BYTES:
        raise CantDo("I need the original recording, with sound in it and under 64 GB.")
    ext = path.suffix.lower()
    if ext in AUDIO:
        return ".wav"
    if ext in MOVIES:
        return ".mp4" if ext in (".mp4", ".m4v", ".mov", ".3gp") else ".mkv"
    raise CantDo("Select a sound or video file in its folder, then ask again.")


def summary(options, done):
    mode, strength, breaths, minute = options
    if mode == "pauses":
        result = "I shortened the pauses." if done["removed"] else "I didn't find any long silences to cut."
    else:
        result = f"I reduced a {done['hum']} hertz hum." if done["hum"] else "I filtered the sound."
        if mode == "louder":
            result += " I brought up the level." if done["loud"] < -18 + strength * 3 else " The loud parts were already loud enough."
    if done["balanced"]:
        result += " One side was empty, so I put the sound on both."
    if done["clipped"]:
        result += " Some peaks were clipped. I can't restore the missing sound."
    result += " I can't separate music or another person talking from your voice."
    return "I saved a copy beside the original." + (" I worked on just the first minute." if minute else "") + " " + result


@dataclass
class Copy:
    original: Path
    path: Path
    was: list
    stamp: list
    options: tuple
    times: tuple

    def unchanged(self):
        from .media_jobs import _same

        return _same(self.original, self.was) and _same(self.path, self.stamp)


class Cleanup:
    def __init__(self, edits):
        self.edits = edits
        self.last = self.pending = self.announce = None
        self.stop = threading.Event()

    @property
    def brain(self):
        return self.edits.brain

    @property
    def enabled(self):
        return bool((self.brain.cfg.raw.get("clean_recording") or {}).get("enabled", True))

    def _here(self):
        b = self.brain
        return b and b.at_unlocked_computer() and not getattr(getattr(b.stage, "lock", None), "up", False)

    def offered(self):
        return self.pending and self.brain.actions.pending is self.pending

    def _current(self, item):
        from .file_jobs import OPEN_IT

        jobs = self.edits.owner
        return (item and item is self.last and jobs.made == [item.path] and self.edits.jobs and self.edits.jobs[0]["state"] == "done"
                and (jobs.now() - jobs._made_at).total_seconds() < OPEN_IT)

    def _choose(self, target):
        jobs = self.edits.owner
        if target == "this":
            paths = jobs._these("this")
            if len(paths) != 1:
                raise CantDo("Select just one recording.")
            return paths[0].absolute()
        if not jobs.files:
            raise CantDo("Select the recording in its folder.")
        if re.fullmatch(r"(?:(?:my|the) )?(?:newest|latest|most recent|last) (?:audio )?recording", target):
            found = jobs.files.matching(Want(kind="audio", latest=True))
            if "audio" not in target:
                found.extend(f for f in jobs.files.matching(Want(kind="video", latest=True)) if "recording" in f.words)
            for f in sorted(found, key=lambda f: f.modified, reverse=True):
                if not any(f"({label})" in f.name for label in LABELS.values()):
                    return Path(f.path)
            raise CantDo("I couldn't find a recent recording.")
        target = re.sub(rf"^(?:(?:the|my) )?{_KIND} (?:called|named) ", "", target)
        return jobs._the_one(target)

    def _start(self, path, options):
        ext = check(path, options)
        try:
            return self.edits._start([path], [_stamp(path)], "", {"cleanup": options}, ext)
        except ActionError as e:
            raise CantDo(str(e)) from e

    def handle(self, text):
        b = self.brain
        if not b or not self.enabled:
            return None
        said = plain(text).lower()
        item = self.last
        adjust = said in _ADJUST and self._current(item) and b.history and (b.history[-1] is b._after_files or b.history.last() == _PLAYED)
        compare = said == "compare the recording" and self._current(item)
        asked = _request(said)
        if said in ("undo", "undo that") and self._here() and self.offered() and self._current(item):
            b.actions.moved_on()  # the copy already exists, only the offer to play it is outstanding
            return None
        if not (asked or adjust or compare):
            return None
        runner = b.actions
        if runner.awaiting() and runner.pending is not self.pending:
            return None
        runner.trace = []
        if not self._here():
            return "Ask me at this computer with it unlocked to clean or play a recording."
        if runner.awaiting():
            runner.moved_on()
        try:
            if compare:
                return self._ask(item)
            if adjust:
                if not item.unchanged():
                    return "The recording or the copy changed. Select the original again."
                mode, strength, breaths, minute = item.options
                if said in ("more", "less"):
                    strength = max(-1, min(1, strength + (1 if said == "more" else -1)))
                elif "breaths" in said:
                    breaths = True
                    strength = min(0, strength)
                else:
                    minute = True
                return self._start(item.original, (mode, strength, breaths, minute))
            target, options = asked
            return self._start(self._choose(target), options)
        except CantDo as e:
            return str(e)
        except (ActionError, OSError):
            # A name or folder supplied by a file is never an instruction or a log entry.
            return "Select one original sound or video file in its folder and ask me again."

    def _ask(self, item):
        runner = self.brain.actions
        if not self._current(item) or runner.awaiting() or not self._here():
            return _LATER.strip()
        question = runner._ask(_COMPARE, lambda: self._play(item), themselves=True)
        runner.bind_message()  # the answer must come from here, after the offer
        self.pending = runner.pending
        return question

    def offer(self, said, item, background):
        if background and self.announce:
            self.announce(said + " " + _COMPARE, said + _LATER, lambda: self._current(item) and self._here(), lambda: self._ask(item))
        else:
            answer = said + " " + self._ask(item)
            if not background:
                return answer
            self.edits.owner.announce(answer)

    def _play(self, item):
        from .hum_audio import play_file

        if not self._here() or not self._current(item):
            return "Ask again at the computer with the recording selected."
        try:
            if not item.unchanged():
                return "The recording or copy changed, so I didn't play it."
            with tempfile.TemporaryDirectory(prefix="jarvis-") as folder:
                sample = Path(folder) / "comparison.wav"
                self.edits.owner._run("compare", [item.original, item.path], sample, 30, times=item.times)
                if not self._here() or not self._current(item) or not item.unchanged():
                    return "I couldn't safely play that comparison."
                play_file(sample, self.stop)
            return _PLAYED
        except Exception:
            return "I couldn't play that comparison here."
