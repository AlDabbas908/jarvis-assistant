"""Local video caption editor. The display can edit text, never the file name, times or a command."""
from __future__ import annotations

import re
import uuid
from pathlib import Path

from . import caption_lines, media_transcript as media, working_on
from .actions.pc import ActionError
from .conversation import unkept
from .file_work import CantDo
from .recording_notes import Recordings, Stopped
from .subtitles import LANGUAGES

CARD = "video-captions"
PAGE = 10
PICK = "Select one of your own videos or open it on this computer, then ask again."
READY = "The captions are ready to check. Edit the lines on screen, then choose SRT or a video copy."
_START = re.compile(r"(?:put|add) (?:(\w+) )?captions (?:on|to) (?:this |that |the |my )?"
                    r"(?:(selected|open|latest|newest|last|most recent) )?video(?: file)?(?: (?:named|called) (.{1,120}?))?(?: in (\w+))?")
_STYLE = {"bigger": ("big", True), "smaller": ("big", False), "yellow": ("yellow", True), "white": ("yellow", False),
          "at the top": ("top", True), "at the bottom": ("top", False)}


def request(t):
    m = _START.fullmatch(t)
    if not m or m[1] and m[4]:
        return None
    language = m[1] or m[4]
    if language and language not in LANGUAGES:
        return None
    return m[3] or (m[2] if m[2] not in ("open", "selected") else "") or "", language or ""


def changes(rows, start, edits, old, new):
    """Validate a whole edit first. Replace whole names literally, including in off-screen lines."""
    count = min(PAGE, len(rows) - start)
    if not isinstance(edits, list) or len(edits) != count or not all(isinstance(t, str) for t in [*edits, old, new]):
        raise ValueError
    out = [r.copy() for r in rows]
    for i, text in enumerate(edits, start):
        out[i][2] = media.clean(text)
    old, new = media.clean(old), media.clean(new)
    if bool(old) != bool(new) or max(len(old), len(new)) > 60:
        raise ValueError
    if old:
        pattern = re.compile(r"(?<!\w)" + re.escape(old) + r"(?!\w)", re.I)
        for row in out:
            row[2] = pattern.sub(lambda _: new, row[2])
    if any(not row[2] or len(row[2]) > 180 for row in out):
        raise ValueError
    return out


class VideoCaptions(Recordings):
    NAME, NOUN = "video_captions", "video captions"

    def _active(self):
        return next((j for j in self.jobs if j["state"] in ("waiting", "running")), None)

    def _draft(self):
        return next((j for j in reversed(self.jobs) if j.get("cues") and j["state"] == "done"), None)

    def _visible(self, stage):
        job = self._draft()
        card = job and stage and "card" in stage.open and stage.card
        return job if job and card and card.get("kind") == CARD and card.get("revision") == job["revision"] else None

    def _page(self, job, start=0):
        job["revision"] = uuid.uuid4().hex
        job["start"] = start
        self._save()
        rows = job["cues"]
        snippets = [[caption_lines.clock(a), caption_lines.clock(b), text] for a, b, text in rows[start:start + PAGE]]
        self.card = dict(kind=CARD, key=CARD, title="Video captions", text=unkept("Private caption editor"), private=True,
                         revision=job["revision"], start=start, total=len(rows), lines=snippets, style=job["style"].copy(),
                         language=job.get("language", ""), languages=sorted(LANGUAGES))

    def from_page(self, stage, sent):
        """Only this local, currently displayed revision. No user or video text goes to the request box."""
        with self._lock:
            job = self._visible(stage)
            if not job or self._active() or sent.get("revision") != job["revision"]:
                return {"ok": False, "message": "Reopen the latest captions and try again."}
            action = sent.get("do")
            lang, style = sent.get("language", ""), sent.get("style")
            if (action not in ("edit", "back", "next", "srt", "burn", "translate") or
                    not isinstance(style, dict) or style.keys() != job["style"].keys() or any(type(v) is not bool for v in style.values())
                    or action == "translate" and (not isinstance(lang, str) or lang not in LANGUAGES)):
                return {"ok": False, "message": "Check your caption settings."}
            try:
                rows = changes(job["cues"], job["start"], sent.get("lines"), sent.get("old", ""), sent.get("new", ""))
            except ValueError:
                return {"ok": False, "message": "Fill both name fields or neither, and keep each caption between 1 and 180 characters."}
            before = [job["cues"], job["style"], job["start"]]
            job.update(cues=rows, style=style)
            message = self._apply(job, action, lang)
            if before[:2] != [rows, style] and (deeds := getattr(self.files, "deeds", None)):
                from .deed_changes import _fingerprint
                deeds.change("edited video captions", {"do": "captions", "was": before,
                              "left": _fingerprint([job["asked"], rows, style])}, kept=False, back="Your earlier captions are back.")
            card = self.card
        if card:
            stage.put_up(**card)
        return {"ok": True, "message": message}

    def _apply(self, job, action, lang=""):
        self.card = None
        if action in ("edit", "next", "back"):
            start = job["start"] + {"next": PAGE, "back": -PAGE, "edit": 0}[action]
            self._page(job, max(0, min(start, (len(job["cues"]) - 1) // PAGE * PAGE)))
            return "Updated the captions."
        # Preserve the reviewed draft until a complete translation or export has succeeded.
        pending = dict(source=job["source"], stamp=job["stamp"], asked=self.now().isoformat(), state="waiting", tries=0, told=False,
                       operation=action, cues=job["cues"], style=job["style"], language=lang if action == "translate" else job.get("language", ""),
                       phase="I'm translating the captions." if action == "translate" else "I'm saving your captions.")
        job["revision"] = uuid.uuid4().hex  # do not accept a second click on an old page
        self.jobs.append(pending)
        self._save()
        self._go()
        return pending["phase"]

    def handle(self, text, here=True, stage=None):
        self.card = None
        t = text.lower().strip().rstrip(".!?")
        want = request(t)
        if not here:
            return "Ask me at this computer to caption a video." if want else None
        with self._lock:
            active = self._active()
            if active and t in ("stop captioning", "stop the video captions", "cancel video captions", "stop making captions"):
                stop = self.stop_job(active)
            elif active:
                return self.status(active) if want or t in ("how far are you", "how far are you with the captions", "how are the video captions going") else None
            elif want:
                try:
                    path = media.source(self.files, want[0], media.MOVIES)
                except (OSError, CantDo, ActionError):
                    return PICK
                started = self.start(path, language=want[1], style=dict(big=False, yellow=False, top=False))
                if self.hear:
                    return "I'll prepare captions here for you to check." + (" Only the words go to the translator." if want[1] else "")
                return started
            elif t in ("show my video captions", "edit my video captions"):
                job = self._draft()
                if not job:
                    return "No video captions to edit yet."
                self._page(job, job.get("start", 0))
                return READY
            elif job := self._visible(stage):
                return self._follow(job, t)
            else:
                return None
        if stop:
            stop()
        return "Stopped. I left your original video alone."

    def _follow(self, job, t):
        style = re.fullmatch(r"(?:(?:make|put|move) (?:them|the captions) )?(bigger|smaller|yellow|white|at the top|at the bottom)", t)
        if style:
            key, value = _STYLE[style[1]]
            job["style"][key] = value
            return self._apply(job, "edit")
        if t.replace(".srt", "srt") in ("save an srt", "save an srt file", "save the srt", "save as srt", "srt", "an srt file"):
            return self._apply(job, "srt")
        if t in ("burn them in", "burn them into a copy", "burn in the captions", "burn the captions in", "save a captioned copy", "make a captioned copy"):
            return self._apply(job, "burn")
        match = re.fullmatch(r"(?:translate (?:them|the captions) (?:to|into)|captions in|make them) (\w+)", t)
        if match and match[1] in LANGUAGES:
            return self._apply(job, "translate", match[1])
        if t in ("next captions", "previous captions"):
            return self._apply(job, "next" if t.startswith("next") else "back")

    def _do(self, job):
        if not job.get("operation"):
            return super()._do(job)
        try:
            with working_on.heard_by(working_on.Waiting()) as waiting:
                self._stopper(job)(waiting.leave)
                self.unchanged(job)
                if job["operation"] == "translate":
                    self.finish(job)
                else:
                    self._export(job)
        except Stopped:
            pass

    def finish(self, job):
        rows = job.get("cues") or caption_lines.cues(job["rows"])
        if not rows:
            raise CantDo("I couldn't find any timed lines in the video.")
        if job["language"]:
            job["phase"] = "I'm translating the captions."
            try:
                rows = caption_lines.translate(rows, job["language"].title(), self.ask, lambda: self.check(job))
            except Stopped:
                raise
            except Exception:
                job["language"] = ""
                job["untranslated"] = True
        with self._lock:
            self.unchanged(job)
            for old in self.jobs:
                if old is not job:
                    old.pop("cues", None)
            job.update(cues=rows, revision=uuid.uuid4().hex, start=0)
            self.complete(job)

    def _export(self, job):
        path = Path(job["source"])
        burn = job["operation"] == "burn"
        name = path.stem + (" - captioned.mp4" if burn else ".srt")

        def progress(what, fraction=None):
            self.check(job)
            if fraction is not None:
                job["phase"] = f"The captioned copy is {round(fraction * 100)} percent done."

        def save(part, dst):
            # The last cancellation check and publication must be indivisible to the voice thread.
            with self._lock:
                self.unchanged(job)
                media.publish(part, dst)
                job.pop("cues", None)
                job["file"] = str(dst)
                if deeds := getattr(self.files, "deeds", None):
                    deeds.finished("saved a captioned video" if burn else "saved subtitles", [dst])
                self.complete(job)

        with media.output(path.parent, name, save=save) as (part, dst):
            if burn:
                caption_lines.burn(path, part, job["cues"], job["style"], progress)
            else:
                part.write_text(caption_lines.srt(job["cues"]), encoding="utf-8")

    def _failed(self, job, e):
        with self._lock:
            if not self._closing:
                job.pop("cues", None)
            super()._failed(job, e)

    def _tell(self, job):
        if job["state"] == "failed":
            return super()._tell(job)
        job["told"] = True
        if job.get("file"):
            self._save()
            self.card = dict(title="Saved captions", kind="voice", key=CARD, private=True, text=unkept(job["file"]))
            return "I saved the captioned copy beside the video." if job["operation"] == "burn" else "I saved the SRT beside the video."
        if job.get("cues"):
            self._page(job)
        return ("I couldn't finish the translation, so I kept the previous words. " if job.get("untranslated") else "") + READY
