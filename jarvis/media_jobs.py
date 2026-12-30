"""The editing verbs of FileJobs. Only the worker sees pixels. The parent owns the last, cancellable save."""
from __future__ import annotations

import json
import os
import re
import tempfile
import threading
import time
from pathlib import Path

from . import clean_recording, deed_files, downloads_fs, file_io, media_words, photo_collage, u2net
from .conversation import UNSEEN, hidden, unkept
from .actions.pc import ActionError
from .file_work import CantDo, publish
from .mac import IS_MAC
from .media_edits import MOVIES, PHOTOS, check_size, checked, ending
from .media_preview import Preview
from .other_computer import _free, safe_name
from .recording_files import Recording, Recordings, _stamp

QUICK = 1.0  # a small photo usually finishes in time to answer at once
CARD = "edited-media"


def _same(path, stamp):
    return not path.is_symlink() and path.is_file() and _stamp(path) == stamp


def _line(ops, done, ext):
    if ext == ".gif":
        length = done["seconds"]
        said = f"I saved a {length:g}-second GIF beside the video."
        if done["shortened"]:
            return f"{said} I had to shorten it to keep it under 8 MB."
        if done["short_source"]:
            return f"{said} That's all the video had for that stretch."
        return said
    shape = ops.get("crop", "").replace(":", " by ")
    detail = next((word for op, word in (("mono", "black and white"), ("rotate", "rotated"), ("flip", "flipped"),
                                         ("straighten", "straightened"), ("edge", "cropped"), ("sharpen", "sharpened")) if op in ops), "")
    if not detail:
        if "brightness" in ops:
            detail = "brighter" if ops["brightness"] > 1 else "darker" if ops["brightness"] < 1 else ""
        elif "contrast" in ops:
            detail = "higher contrast" if ops["contrast"] > 1 else "lower contrast" if ops["contrast"] < 1 else ""
        elif ops.get("warmth"):
            detail = "warmer" if ops["warmth"] > 0 else "cooler"
    blurred = f" with the {ops['blur']} blurred" if "blur" in ops else ""
    if ext == ".mp4":
        length = round(done["seconds"], 2)
        shape = " ".join(filter(None, (shape, detail)))
        what = "joined " if "join" in ops else "smaller " if "smaller" in ops else ""
        speed = f" at {ops['speed']:g} times the original speed" if "speed" in ops else ""
        sound = " without sound" if ops.get("sound") == "off" else ""
        if done.get("silent"):
            sound = " without sound because I couldn't keep the pitch at that speed"
        if done.get("not_lighter"):
            return f"I saved a {done['width']} by {done['height']} video{speed}{sound}, but the file isn't any smaller."
        return f"I saved a {what}{length:g}-second {shape + ' ' if shape else ''}video{speed}{blurred}{sound}."
    colour = ops.get("background")
    background = " with a transparent background" if colour == "clear" else f" with a {colour} background" if colour else ""
    kind = " ".join(filter(None, (shape, detail, "still" if "still" in ops else "copy")))
    return f"I saved the {kind} as a {done['width']}-pixel-wide {'JPEG' if ext == '.jpg' else 'PNG'}{background}{blurred}."


class MediaJobs:
    def __init__(self, owner):
        self.owner, self.now = owner, owner.now
        self.model = Path("voices") / u2net.NAME
        self.preview = None
        self.cleanup = clean_recording.Cleanup(self)
        self.collages = photo_collage.Collages(self)
        self.jobs = []
        self.on_jobs = lambda: None
        self._lock = threading.RLock()
        self._thread = self._process = self._delivery = None
        self._bad_model = False

    @property
    def brain(self):
        return getattr(self.owner.deeds, "brain", None)

    def _current(self, target):
        """'This' prefers the selection. 'It' stays with the last copy as long as 'open it' does."""
        last = self.owner.made
        recent = len(last) == 1 and self.owner.just_made()
        if recent and not (self.owner.files and self.owner.files.just_found()):
            if target in ("it", "that"):
                return last
            try:
                return self.owner._these(target)
            except ActionError:
                return last
        return self.owner._these(target)

    def _with_media(self):
        """Only a current picture or video can make a short request like 'make her smile' an edit."""
        last = self._delivery and self._delivery.last
        if last and self.owner.made == [last.path] and self.owner.just_made() and _same(last.path, last.stamp):
            return True
        try:
            kind, paths = self.owner.in_front.look() if self.owner.in_front else ("", None)
            return kind == "files" and bool(paths) and len(paths) == 1 and Path(paths[0]).suffix.lower() in MOVIES | PHOTOS
        except (ActionError, OSError):
            return False

    def understand(self, text):
        got = media_words.understand(text, with_media=self._with_media)
        if not got:
            return None
        action, sure = got
        if sure:
            return action
        try:
            paths = self._current(action.target)
        except ActionError:
            return None
        return action if len(paths) == 1 and paths[0].suffix.lower() in (MOVIES if "smaller" in action.text else MOVIES | PHOTOS) else None

    def act(self, target, words, runner):
        from .actions.runner import tidy

        try:
            ops = checked(words)
            target = tidy(target) or "this"
            if len(target) > 240 or re.search(r"[:/\\\0\r\n]", target):
                raise CantDo("Select the photo or video in its folder and ask me again.")
            if "gif" in ops:
                if not self.owner.gifs:
                    raise CantDo("Making GIFs is switched off under file_jobs in config.yaml.")
                clips = getattr(self.brain, "clips", None)
                last = clips.last.path if clips and clips.last else None
                if target.lower() in ("last clip", "my last clip", "the last clip"):
                    if not last or not last.is_file():
                        raise CantDo("I don't have a saved clip. Open or select a video first.")
                    paths = [last]
                elif target.lower() in ("this", "it", "that"):
                    paths = self.owner._these(target.lower(), fallback=last)
                else:
                    raise CantDo("Open or select one video, or ask for my last clip.")
                return self._prepare(paths, words, ops, runner)
            if target.lower() in ("this", "it", "that"):
                return self._prepare(self._current(target.lower()), words, ops, runner)
            return self.owner._find(target, lambda paths: self._prepare(paths, words, ops, runner))
        except CantDo as e:
            raise ActionError(str(e)) from e
        except OSError as e:
            raise ActionError(file_io.message(e)) from e

    def cut_recording(self, video, words):
        """Only the recent take, regardless of what's now selected in Finder."""
        try:
            ops = checked(words)
            if set(ops) != {"cut"}:
                raise ActionError("Give me the length to cut from the start.")
            video.check()
            return self._prepare([video.path], words, ops, self.brain.actions)
        except CantDo as e:
            raise ActionError(str(e)) from e

    def requested(self, group):
        """An error or refusal mustn't make 'send it' refer to an older result."""
        return bool(self.jobs and self.jobs[0]["group"] == group and self.jobs[0]["state"] in ("running", "done"))

    def _prepare(self, paths, words, ops, runner):
        paths = list(dict.fromkeys(Path(os.path.abspath(p)) for p in paths))
        try:
            ext = ending(paths, ops)
            for path in paths:
                file_io.ready(path)
            check_size(paths)
            stamps = [_stamp(p) for p in paths]
            if "background" in ops:
                if not u2net.configured():
                    raise CantDo("The background model isn't ready for download in this version.")
                if self._bad_model or not self.model.is_file() or self.model.stat().st_size != u2net.SIZE:
                    size = f"about {u2net.SIZE / 1e6:.0f} MB" if u2net.SIZE >= 1e6 else f"{u2net.SIZE:,} bytes"
                    ask = f"Removing backgrounds needs U2-Net, a one-time download of {size}. Your photo stays on this computer. Shall I download it?"
                    return runner._ask(ask, lambda: self._start(paths, stamps, words, ops, ext, download=True))
            return self._start(paths, stamps, words, ops, ext)
        except CantDo as e:
            raise ActionError(str(e)) from e

    def _start(self, paths, stamps, words, ops, ext, download=False):
        original = downloads_fs.stamp(paths[0]) if "gif" in ops else None
        if not self.owner._videos.acquire(blocking=False):
            raise ActionError("I'm still working on another file. Let me finish it first.")
        video = ext in (".mp4", ".gif") and "cleanup" not in ops
        job = {"state": "running", "began": self.now(), "title": "Editing a video" if video else "Taking a still" if "still" in ops else "Editing a photo",
               "detail": "Checking the files", "group": getattr(self.owner.deeds, "group", ""), "background": video or download}
        if "cleanup" in ops:
            job["title"] = "Cleaning a recording"
        if "collage" in ops:
            job["title"] = "Making a photo collage"
        if "gif" in ops:
            job.update(title="Making a GIF", original=original)
        with self._lock:
            self.jobs = [job]
            self._thread = threading.Thread(target=self._work, args=(job, paths, stamps, words, ops, ext, download), name="media edit", daemon=True)
            try:
                self._thread.start()
            except RuntimeError as e:
                self.jobs, self._thread = [], None
                self.owner._videos.release()
                raise ActionError("I couldn't start the edit.") from e
        self.on_jobs()
        if not job["background"]:
            self._thread.join(QUICK)
            with self._lock:
                if "said" in job:
                    if item := job.get("comparison"):
                        return self.cleanup.offer(job["said"], item, background=False)
                    return job["said"]
                job["background"] = True
        if "cleanup" in ops:
            return "I'm cleaning the recording. I'll tell you when the copy is ready."
        if "collage" in ops:
            return "I'm making the collage. I'll tell you when it's ready."
        if "gif" in ops:
            start = " from the first 6 seconds" if len(ops) == 1 else ""
            return f"I'm making a GIF{start}. I'll tell you when it's ready."
        return "I'm editing the video. I'll tell you when it's ready." if video else "I'm working on the picture. I'll tell you when it's ready."

    def _progress(self, detail, fraction=None):
        with self._lock:
            job = self.jobs[0]
            if job["state"] == "stopped":
                raise CantDo("Stopped.")
            job.update(detail=detail, progress=fraction)
        self.on_jobs()

    def follow(self, process, request, wait):
        """Time out a stalled decoder. Hours of steady progress on a long video are fine."""
        with self._lock:
            if self.jobs[0]["state"] == "stopped":
                process.kill()
                raise CantDo("Stopped.")
            self._process = process
        finished, expired = threading.Event(), threading.Event()
        last = time.monotonic()

        def watch():
            left = wait
            while not finished.wait(left):
                left = wait - (time.monotonic() - last)
                if left <= 0:
                    expired.set()
                    process.kill()
                    return

        result = {"error": "I couldn't finish that edit"}
        try:
            threading.Thread(target=watch, name="file timeout", daemon=True).start()
            process.stdin.write(request)
            process.stdin.close()
            for line in process.stdout:
                try:
                    item = json.loads(line)
                except ValueError:
                    continue
                if "progress" in item:
                    last = time.monotonic()
                    self._progress(item["detail"], item["progress"])
                else:
                    result = item
            process.wait()
            return {"error": "It took too long"} if expired.is_set() else result
        finally:
            finished.set()
            if process.poll() is None:
                process.kill()
            with self._lock:
                self._process = None

    def _work(self, job, paths, stamps, words, ops, ext, download):
        from .file_jobs import VIDEO_WAIT, WAIT, _Job

        source = paths[0]

        def unchanged():
            return all(_same(p, s) for p, s in zip(paths, stamps)) and ("gif" not in ops or downloads_fs.stamp(source) == job["original"])

        label = "joined" if "join" in ops else "still" if "still" in ops else "edited"
        cleanup = ops.get("cleanup")
        collage = ops.get("collage")
        if cleanup:
            label = clean_recording.LABELS[cleanup[0]]
        said = "I couldn't finish that edit."
        try:
            if download:
                self._progress("Starting the background model download")
                u2net.fetch(self.model, self._progress)
                self._bad_model = False
            self._progress("Reading the original")
            if not unchanged():
                raise CantDo("The original changed, so I've left it alone.")
            suffix = "" if ext == ".gif" else f" ({label})"
            dst = _free(source.parent, "Collage.jpg" if collage else safe_name(f"{source.stem[:110]}{suffix}{ext}"))
            with tempfile.TemporaryDirectory(dir=source.parent, prefix=".jarvis-") as folder:
                # Even after a forced stop, the parent can remove everything the child was writing.
                part = Path(folder) / ("copy" + ext)
                if cleanup:
                    done = self.owner._run("clean", paths, part, WAIT, watch=self, cleanup=cleanup)
                    said = clean_recording.summary(cleanup, done)
                elif collage:
                    done, said = self.collages.render(paths, part, ops)
                else:
                    done = self.owner._run("edit", paths, part, VIDEO_WAIT if source.suffix.lower() in MOVIES else WAIT,
                                           watch=self, edits=words, model=str(self.model.absolute()) if "background" in ops else "")
                    said = _line(ops, done, ext)
                if not unchanged():
                    raise CantDo("The original changed while I was editing, so I've left it alone.")
                stamp = _stamp(part)
                with self._lock:
                    if job["state"] == "stopped":
                        return
                    if collage and not self.collages.private():
                        raise CantDo("I stopped before saving the collage. Ask me again in private.")
                    publish(part, dst)
                    job["state"] = "done"
            how = {"do": "edit_media", "path": str(dst), "stamp": stamp, "output_mark": deed_files.marks([(dst, None)])}
            if not collage:
                how.update(before=str(source), was=stamps[0])
            if collage:
                how["collage"] = True
                self.owner._made([dst], "made a photo collage", _Job("collage"), said, edit=how, group=job["group"])
                self.collages.remember(paths, stamps, collage, dst, stamp, done)
            elif cleanup:
                how["cleanup"] = True
                self.owner._made([dst], "cleaned a recording", _Job("edit"), said, edit=how, group=job["group"])
                self._remember(None, None)
                job["comparison"] = self.cleanup.last = clean_recording.Copy(source, dst, stamps[0], stamp, cleanup, (done["before"], done["after"]))
            else:
                what = "edited a video" if ext == ".mp4" else "edited a photo"
                if ext == ".gif":
                    what, how["gif"] = "made a GIF", True
                    how["version"] = list(downloads_fs.stamp(dst))
                self.owner._made([dst], what, _Job("edit"), said, edit=how, group=job["group"])
                self._remember(dst, stamp, done)
        except (ActionError, CantDo) as e:
            said = str(e).rstrip(".") + "."
            if cleanup or collage or ext == ".gif":
                said = unkept(said)
            if said == u2net.FAILED:
                self._bad_model = True
        except Exception as e:
            said = "I saved the edited copy but couldn't show it." if job["state"] == "done" else file_io.message(e, "I couldn't save the edited copy beside the original.")
        finally:
            with self._lock:
                stopped = job["state"] == "stopped"
                if job["state"] == "running":
                    job["state"] = "failed"
                job["ended"] = self.now()
                job["said"] = "Stopped." if stopped else said
                tell = job["background"] and not stopped
            self.owner._videos.release()
            self.on_jobs()
        if tell:
            if item := job.get("comparison"):
                self.cleanup.offer(said, item, background=True)
            elif collage and self.collages.announce:
                self.collages.announce(said)
            else:
                self.owner.announce(said)
            history = getattr(self.brain, "history", None)
            if job["state"] == "done" and history and history[-1][1].startswith(hidden(said, UNSEEN) if collage else said):
                self.brain._after_files = history[-1]

    def _remember(self, path, stamp, done=None, *, title=""):
        if not self.brain:
            return
        if self._delivery is None:
            self._delivery = Recordings(self.brain, lambda said: self.owner.announce(said))
        self._delivery.last = self.preview = None
        if path and _same(path, stamp):
            what = {".gif": "GIF", ".mp4": "edited video"}.get(path.suffix, "edited photo")
            file = Recording(path, round((done or {}).get("seconds", 0)), what=what)
            if file.stamp == stamp:
                self._delivery.last = file
        stage = getattr(self.brain, "stage", None)
        if stage and done and self._delivery.last and hasattr(stage, "put_up"):
            self.preview = Preview(path, stamp, done["preview"])
            stage.put_up(title or what[0].upper() + what[1:], f"{done['width']} × {done['height']}",
                         kind="media", private=True, key=CARD, preview=self.preview.key, video=bool(self.preview.video), name=path.name)
        elif stage and hasattr(stage, "forget_card"):
            stage.forget_card(CARD)

    def send(self, text):
        from .actions.runner import tidy

        said = tidy(text)
        if not self._delivery or not self._delivery.last or self.owner.made != [self._delivery.last.path] or not self.jobs or self.jobs[0]["state"] != "done":
            return None
        if not re.match(r"(?:send|share|forward|drop) (?:it|that|this) (?:to|with) ", said, re.I):
            return None
        try:
            return self._delivery.handle(said, fresh=True)
        except ActionError as e:
            return str(e)

    def stop_job(self, job):
        job["state"] = "stopped"
        self.on_jobs()
        return self._process.kill if self._process else None

    def close(self):
        self.cleanup.stop.set()
        with self._lock:
            stop = self.stop_job(self.jobs[0]) if self.jobs and self.jobs[0]["state"] == "running" else None
        if stop:
            stop()
        if self._thread:
            self._thread.join(2)


def undo_edit(brain, how):
    """Use the same recycle-only operation on Windows and Mac, checking the exact file one last time."""
    from . import downloads_bin
    from .file_jobs import _file

    path = Path(how["path"])

    def check():
        deed_files.check_parents([path])
        try:
            return (bool(how.get("output_mark")) and _same(path, how["stamp"])
                    and deed_files.marks([(path, None)]) == how["output_mark"]
                    and (not how.get("gif") or list(downloads_fs.stamp(path)) == how.get("version")))
        except OSError:
            return False

    if not check():
        raise ActionError("That copy has changed or gone, so I've left it alone.")
    bin_name = "Trash" if IS_MAC else "the Recycle Bin"
    try:
        downloads_bin.recycle(path, check)
    except OSError as e:
        raise ActionError(f"I couldn't put that copy in {bin_name}, so I've left it alone.") from e
    jobs = brain.file_jobs
    if jobs:
        jobs.made, jobs._made_at = [], jobs.now()
        previous = None
        if how.get("collage"):
            jobs.edits.collages.last = None
        elif _same(before := Path(how["before"]), how["was"]):
            jobs.made = [before]
            if jobs.files:
                jobs.files.found(_file(before))
            for deed in reversed(brain.deeds.items):
                if not deed.undone and deed.how and deed.how.get("do") == "edit_media" and deed.how.get("path") == str(before) and deed.how.get("stamp") == how["was"]:
                    previous = before
                    brain.deeds.carry_on(deed.group)
                    break
        jobs.edits._remember(None if how.get("cleanup") else previous, how.get("was"))
        if jobs.files:
            jobs.files.index.refresh()
    return f"I put the edited copy in {bin_name}."
