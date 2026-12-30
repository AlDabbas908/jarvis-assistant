"""A local photo collage, and “another way” immediately after it."""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from .request_words import after_preface
from .actions.pc import ActionError
from .actions.runner import plain
from .conversation import UNSEEN, hidden, unkept
from .file_work import CantDo, PICTURES
from .in_front import FOLDERS
from .media_edits import check_size
from .page_lines import flat
from .recording_files import _stamp

_PHOTOS = r"(?:photos|pictures|images|pics|files)"
_THESE = rf"(?:(?:these|those|them)(?: (?:selected |open )?{_PHOTOS})?|(?:the |my )?(?:(?:selected|open) {_PHOTOS}|{_PHOTOS} (?:that )?i (?:have open|selected)))"
_SHAPE = r"(?:square|a ?(?:4|four)|(?:my |a |the )?i?phone)"
_COLLAGE = rf"(?:an? )?(?:({_SHAPE}) )?(?:photo |picture )?collage"
_MAKE = re.compile(rf"(?:make|create|build|do)(?: me)? {_COLLAGE}(?: (?:of|from|with|out of) ({_THESE}))?")
_TURN = re.compile(rf"(?:make|turn|put|arrange) ({_THESE})(?: together)? (?:in|into) {_COLLAGE}")
_BORDER = re.compile(r" (?:with |and )(?:an? )?(?:thin )?([a-z]+(?:[ -][a-z]+){0,2}) (?:borders?|edges?|frame)\b")
_AGAIN = re.compile(r"(?:(?:try|do|make)(?: it| that)? )?(?:another way|a different way|another arrangement|another layout)")
CHOOSE = "Select or open 2 to 30 photos, then ask me for a collage."


def request(text):
    if "collage" not in text.lower() or len(text) > 220:
        return None
    from PIL import ImageColor

    said = plain(after_preface(text)).lower().replace(", ", " ")
    colour = "white"
    if border := _BORDER.search(said):
        colour = re.sub("[ -]", "", border[1])
        said = said[:border.start()] + said[border.end():]
    end = re.search(rf" (?:for |in |on )?({_SHAPE})$", said)
    if end:
        said = said[:end.start()]
    if match := _MAKE.fullmatch(said):
        shape, which = match.groups()
    elif match := _TURN.fullmatch(said):
        which, shape = match.groups()
    else:
        return None
    if (shape and end) or colour not in ImageColor.colormap:
        return None
    shape = shape or (end[1] if end else "square")
    shape = "phone" if "phone" in shape else "a4" if shape.startswith("a") else "square"
    source = "open" if "open" in (which or "") else "selected" if "selected" in (which or "") else ""
    return shape, colour, source


def _photos(front, source):
    """A selection takes precedence. Never add other windows to a folder or quick-box selection."""
    from .quick_ask import current

    if not front:
        return []
    kind, value = front.look()
    paths = [Path(p) for p in value] if kind == "files" else []
    if current.get() or source == "selected" or not hasattr(front, "open_documents"):
        return paths
    if source == "open":
        paths = []
    elif len(paths) >= 2:
        return paths
    elif paths and hasattr(front, "_window"):
        window = front._window()
        if window and window.exe.lower() in FOLDERS:
            return paths
    return paths + [Path(p) for p in front.open_documents() if Path(p).suffix.lower() in PICTURES]


def omitted(paths):
    if not paths:
        return ""
    return " I left out " + unkept(", ".join(flat(p.name) for p in paths)) + "."


@dataclass
class Batch:
    paths: list
    stamps: list
    options: tuple
    result: Path
    stamp: list


class Collages:
    def __init__(self, edits):
        self.edits = edits
        self.last = self.announce = None

    @property
    def enabled(self):
        return (self.edits.brain.cfg.raw.get("photo_collage") or {}).get("enabled", True)

    def _recent(self):
        b, owner = self.edits.brain, self.edits.owner
        if not self.last or not self.edits.jobs or not owner.just_made():
            self.last = None
            return False
        job = self.edits.jobs[0]
        return (b.history and b.history[-1] is b._after_files and owner.made == [self.last.result]
                and job.get("said") and job["state"] == "done" and b.history[-1][1].startswith(hidden(job["said"], UNSEEN)))

    def private(self):
        from .given_files import shared_file

        b = self.edits.brain
        return (b.at_unlocked_computer() and b._ways_here() and not shared_file.get()
                and not getattr(getattr(b.stage, "lock", None), "up", False))

    def handle(self, text):
        from .media_jobs import _same

        b = self.edits.brain
        if not b or not self.enabled or b.actions.awaiting():
            return None
        asked = request(text)
        again = not asked and self._recent() and _AGAIN.fullmatch(plain(text).lower())
        if not asked and not again:
            return None
        b.actions.trace = []
        if not self.private():
            return "Ask me at this computer in private with it unlocked."
        try:
            if again:
                last = self.last
                if not _same(last.result, last.stamp) or not all(_same(p, s) for p, s in zip(last.paths, last.stamps)):
                    return "One of the photos or the collage has changed. Select the originals again."
                shape, colour, variant = last.options
                paths, stamps, skipped = last.paths, last.stamps, []
                variant += 1
            else:
                shape, colour, source = asked
                variant = 0
                chosen = list(dict.fromkeys(_photos(self.edits.owner.in_front, source)))
                if len(chosen) > 30:
                    return CHOOSE
                paths, stamps, skipped = [], [], []
                for path in chosen:
                    try:
                        if not path.is_absolute() or str(path).startswith(("//", "\\\\")) or path.suffix.lower() not in PICTURES:
                            skipped.append(path)
                            continue
                        check_size([path])
                        stamps.append(_stamp(path))
                        paths.append(path)
                    except (OSError, CantDo):
                        skipped.append(path)
                if len(paths) < 2:
                    return CHOOSE + omitted(skipped)
        except (ActionError, OSError):
            return "I couldn't get those photos. Select them in their folder and try again."
        self.last = None
        try:
            return self.edits._start(paths, stamps, "", {"collage": (shape, colour, variant), "skipped": skipped}, ".jpg")
        except ActionError as e:
            return str(e)

    def render(self, paths, part, ops):
        from .file_jobs import WAIT

        done = self.edits.owner._run("collage", paths, part, WAIT, watch=self.edits, collage=ops["collage"])
        skipped = ops["skipped"] + [paths[i] for i in done["skipped"]]
        if "preview" not in done:
            raise CantDo(CHOOSE + omitted(skipped))
        count = len(paths) - len(done["skipped"])
        return done, f"I saved a JPEG collage of {count} photos beside the first one." + omitted(skipped)

    def remember(self, paths, stamps, options, dst, stamp, done):
        if not self.private():
            self.last = None
            self.edits._remember(None, None)
            return
        used = [i for i in range(len(paths)) if i not in done["skipped"]]
        self.last = Batch([paths[i] for i in used], [stamps[i] for i in used], options, dst, stamp)
        self.edits._remember(dst, stamp, done, title="Photo collage")
        if not self.edits.preview and self.edits.brain._ways_here():
            self.edits.owner._show([dst])
