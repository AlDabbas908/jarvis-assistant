"""File arrivals go straight to a fixed operation, never through a planner or the words in a file."""
from __future__ import annotations

import os
import re
import uuid
from collections import deque
from pathlib import Path

from .request_words import after_preface
from . import downloads_fs as fs, file_moves, version_fs
from .actions.pc import ActionError
from .actions.runner import plain
from .actions.yes_no import confirm_reply
from .file_jobs import taken
from .file_work import PICTURES, TO_PDF
from .files import _PASSING
from .other_computer import safe_name
from .reactions import MOST, Rule, _COMING

STILL = 4
AWAY = 60  # seconds a folder may be out of reach before its rule is dropped
_FILTERS = {
    "pdf": {".pdf"}, "scan": PICTURES | {".pdf"}, "photo": PICTURES, "picture": PICTURES, "image": PICTURES,
    "word document": {".docx"}, "presentation": {".pptx"}, "spreadsheet": {".xlsx", ".csv"},
    "text file": {".txt", ".md"}, "file": None, "csv": {".csv"}, "zip": {".zip"},
}
_KIND = "|".join(_FILTERS)
_ARRIVAL = re.compile(rf"(when|whenever|every time|each time) (?:a |an |any |new |another )*({_KIND})s?(?: file)? "
                      r"(?:lands?|arrives?|appears?|shows? up|is (?:saved|added|downloaded|put)) (?:in|into|to|on) "
                      r"(?:the |my )?([^,]+?)(?:, *| (?=(?:then |please )?(?:move|copy|rename|sort|turn|convert|delete|open|send|run|upload|print)\b))"
                      r"(?:then |please )?(.+)", re.I)
_EVERY = re.compile(rf"(rename|sort|move|copy|convert|turn) every (?:new )?({_KIND})(?: in (?:the |my )?(.+?))? (by .+|to .+|into .+)", re.I)
_PUT = re.compile(r"(move|copy) (?:it|them|the file) (?:to|into|in) (?:my |the )?(.+?)(?: folder)?", re.I)
_DATE = re.compile(r"rename (?:it|them|the file) (?:by|using|to) (?:its |their |the )?date", re.I)
_RENAME = re.compile(r"rename (?:it|them|the file) to (.+)", re.I)
_MONTH = re.compile(r"sort (?:it|them|the file) by month", re.I)
_PDF = re.compile(r"(?:turn|convert) (?:it|them|the file) (?:into|to) (?:a )?pdf", re.I)
_UNSAFE = re.compile(r"\b(?:and|then|delete|open|overwrite|replace|run|execute|send|email|upload|submit|share)\b|[^\w '()-]", re.I)
LIMITS = "A folder rule can only move, copy, rename, sort by month or make a PDF. I haven't set one."


def parse(text):
    t = plain(after_preface(text)).strip(" .!?")
    if m := _ARRIVAL.fullmatch(t):
        return m[1].lower() != "when", m[2].lower(), m[3], m[4]
    if m := _EVERY.fullmatch(t):
        return True, m[2].lower(), m[3] or "Downloads", f"{m[1]} it {m[4]}"


def _fits(kind, path):
    ext = path.suffix.lower()
    return (kind in _FILTERS and (not _FILTERS[kind] or ext in _FILTERS[kind])
            and (kind != "scan" or path.stem.lower().startswith("scan")))


def _key(folder):
    return list(version_fs.folder_key(folder))


class FolderRules:
    def __init__(self, brain, reactions):
        self.brain, self.r = brain, reactions
        self.results = deque(maxlen=2048)  # file identities survive a move and an undo
        self._lost = {}  # rule id -> since when its folder is out of reach

    def _here(self):
        b = self.brain
        return not (b.actions._locked() or b.away_speaker or b.on_schedule or b.perhaps_not_me or b.always_allow.standing_in or b.actions.last_moment.source == "computer")

    def _place(self, name, near=None):
        if not name or len(name) > 80 or _UNSAFE.search(name):
            raise ActionError(LIMITS)
        name = re.sub(" folder$", "", name, flags=re.I)
        if name.lower() == "downloads":
            return fs.downloads()
        return self.brain.file_moves._place(name, near)

    def handle(self, text):
        wanted = parse(text)
        if not wanted:
            return
        if not self._here() or not self.brain.file_moves or not self.brain.file_jobs:
            return "Please set folder rules here with file jobs switched on."
        try:
            return self._offer(*wanted)
        except ActionError as e:
            return str(e)
        except (OSError, version_fs.Unsafe):
            return "I can only watch an ordinary local folder. I haven't set that rule."

    def _offer(self, each, kind, source, do):
        if len(self.r.rules) >= MOST:
            return "Cancel one of the existing rules first."
        folder = self._place(source)
        dest, verb, name = folder, "", ""
        if m := _PUT.fullmatch(do):
            verb, dest = m[1].lower(), self._place(m[2], folder)
            if os.path.samefile(folder, dest):
                return "That would feed the rule its own results. I haven't set it."
        elif _DATE.fullmatch(do):
            verb = "rename"
        elif (m := _RENAME.fullmatch(do)) and not _UNSAFE.search(m[1]) and safe_name(m[1]) == m[1]:
            verb, name = "rename", m[1]
        elif _MONTH.fullmatch(do):
            verb = "month"
        elif _PDF.fullmatch(do) and kind != "pdf":
            verb = "pdf"
        else:
            return LIMITS
        root_key, dest_key = _key(folder), _key(dest)
        if verb == "move" and root_key[0] != dest_key[0]:
            return "I only move files on the same drive in a folder rule."
        self.brain.file_moves._may_fill(dest)
        spec = dict(root=str(folder), root_key=root_key, dest=str(dest), dest_key=dest_key, verb=verb, name=name)
        rule = Rule(uuid.uuid4().hex[:8], "file", do, self.r.now().isoformat(), folder.name, kind, each, folder=spec)
        more = f" The destination is {dest}." if dest != folder else ""
        match = " I'll look for a PDF or picture whose name starts with scan." if kind == "scan" else ""
        question = f"{self.r._line(rule)} I'll watch {folder}.{more}{match} Existing files stay as they are. Shall I set that rule?"

        def yes():
            if not self._here():
                return "Please answer on this computer."
            try:
                with self.r._lock:
                    if any(r.folder == spec and r.about == kind for r in self.r.rules):
                        return "That folder rule is already set."
                    if _key(folder) != root_key or _key(dest) != dest_key:
                        raise OSError
                    self.r._was[rule.id] = dict.fromkeys(os.listdir(folder))
                    return self.r._keep(rule)
            except (OSError, version_fs.Unsafe):
                return "That folder changed. I haven't set the rule."

        def adjust(reply):
            if confirm_reply(reply, asked=question) == "yes" and not re.fullmatch(r"yes(?: please)?|yeah|yep|sure|ok(?:ay)?|go ahead", plain(reply), re.I):
                return question

        self.brain.actions._ask(question, yes, themselves=True)
        self.brain.actions.pending.adjust = adjust
        self.brain.actions.bind_message()
        return question

    def poll(self, rule):
        spec = rule.folder
        try:
            root, dest = Path(spec["root"]), Path(spec["dest"])
            if _key(root) != spec["root_key"] or _key(dest) != spec["dest_key"]:
                raise ValueError
            names = set(os.listdir(root))
            self._lost.pop(rule.id, None)
        except OSError:  # a disk that is waking up or was knocked loose is back in a moment
            if self.r.clock() - self._lost.setdefault(rule.id, self.r.clock()) < AWAY:
                return
            self._lost.pop(rule.id, None)
            self.r.forget({rule.id})
            self.r._tell_later("A folder changed or is unavailable, so I stopped its file rule.")
            return
        except (KeyError, ValueError, TypeError, version_fs.Unsafe):
            self.r.forget({rule.id})
            self.r._tell_later("A folder changed or is unavailable, so I stopped its file rule.")
            return
        # On restart leave everything already there alone, including anything restored while away.
        seen = self.r._was.setdefault(rule.id, dict.fromkeys(names))
        for gone in seen.keys() - names:
            del seen[gone]
        partial = {Path(name).stem.casefold() for name in names if _COMING.search(name) or name.lower().endswith(".tmp")}
        for name in sorted(names):
            if name in seen and seen[name] is None:
                continue
            path = root / name
            if _PASSING.search(name) or _COMING.search(name) or not _fits(rule.about, path):
                seen[name] = None
                continue
            if name.casefold() in partial:
                seen.pop(name, None)
                continue
            try:
                mark = fs.stamp(path)
                if not mark.size:
                    continue
                was = seen.get(name)
                if not was or was[0] != mark:
                    seen[name] = (mark, self.r.clock())
                    continue
                if self.r.clock() - was[1] < STILL:
                    continue
                fs.available(path)
            except OSError:
                seen.pop(name, None)
                continue
            with self.r._lock:
                if rule not in self.r.rules:
                    return
                seen[name] = None
                if mark[:2] in self.results:
                    continue
            try:  # without the lock: a long copy or a PDF takes minutes, and every request he hears needs it
                result = self._apply(rule, path, mark, dest)
            except (ActionError, OSError, ValueError, version_fs.Unsafe):
                self.r._tell_later("I couldn't safely finish a folder rule. I've left the original alone.")
                continue
            if result:
                with self.r._lock:
                    if not path.exists():
                        seen.pop(name, None)  # another download can take the same name before the next look
                    self.results.append(mark[:2])
                    if not rule.each:
                        self.r.forget({rule.id})
                self.r._tell_later("I've applied your folder rule. Say undo that to put it back.")
                return

    def _apply(self, rule, path, mark, dest):
        spec, moves = rule.folder, self.brain.file_moves
        verb, name, made = spec["verb"], path.name, []
        key = tuple(spec["dest_key"])
        if verb == "pdf":
            if path.suffix.lower() not in TO_PDF - {".pdf", ".docm", ".pptm"}:
                return False
            name = safe_name(path.stem + ".pdf")
        elif verb == "rename":
            stem = spec.get("name") or f"{taken(path):%Y-%m-%d %H.%M}"
            name = safe_name(stem + path.suffix)
            if name == path.name:
                return False
        elif verb == "month":
            month = dest / f"{taken(path):%Y-%m}"
            with fs.guard(dest, key):
                if not os.path.lexists(month):
                    made.append(str(moves._mkdir(month)))
                dest, key = month, tuple(_key(month))
        if self.brain.deeds._busy:  # wait while an undo is changing files
            self.r._was.get(rule.id, {}).pop(path.name, None)
            return False
        result = moves.for_rule(path, mark, tuple(spec["root_key"]), dest, key, verb, name, made)
        self.results.append(fs.stamp(result)[:2])
        return True
