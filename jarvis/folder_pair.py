"""Only requests about folders. Reuse the desktop, file index and mounted disks Jarvis already knows."""
from __future__ import annotations

import re
from pathlib import Path

from .request_words import after_preface
from . import arabic_names, backup_places, file_moves, folder_diff, version_fs
from .actions.pc import ActionError
from .actions.runner import plain

_OPEN = re.compile(r"(?:(?:these|those|my|both|the) )?(?:(?:two|2|open|both) ){0,3}folder(?: window)?s(?: (?:that )?i (?:have|have got) open)?", re.I)
_COMPARE = re.compile(r"(?:compare|diff|what(?:'s| is) (?:different|the difference) between|what(?:'s| has)? changed between|(?:show me )?(?:the )?differences? between) (.+)", re.I)
_MISSING = re.compile(r"(?:show me |tell me )?(?:what(?:'s| is)|which files are|what files are) missing (?:from|on|in) (.+?)(?: (?:compared (?:to|with)|that (?:is|are) (?:in|on)) (.+))?", re.I)
_SPLIT = re.compile(r" (?:and|with|against|to|vs\.?|versus) ", re.I)
_USB = rf"(?:(?=usb\b|\w+ (?:stick|drive|disk|key|hard drive)\b){file_moves._USB})"
_STICK = re.compile(rf"(?:(?:my|the|a) )?(?:{_USB}(?: (?:(?:called|named) )?(.+))?|(?:drive|stick) (.+)|(.+?) (?:{_USB}|stick|drive))", re.I)
_OTHER = re.compile(r"\b(?:google drive|one ?drive|i ?cloud|dropbox|phone|iphone|whatsapp|email|inbox|gmail)\b", re.I)
_FOLDER = re.compile(r"\bfolders?\b", re.I)
_FAILED = "I couldn't identify both folders. Open just those two folder windows or give me both folder names."
_NO_DRIVE = "I couldn't identify one USB stick. Plug it in and tell me its name or drive letter."


def request(text, files=None):
    if not re.search(r"\b(?:compare|between|missing|diff)\b", text, re.I):
        return None
    said = plain(after_preface(text))
    if _OTHER.search(said) or re.search(r"\b(?:and then|then|and (?:copy|move|delete|send|email|make|write))\b", said, re.I):
        return None
    if m := _MISSING.fullmatch(said):
        if _STICK.fullmatch(m[1]) or _FOLDER.search(m[1]):
            return m[2] or "here", m[1]
    m = _COMPARE.fullmatch(said)
    if not m:
        return None
    if _OPEN.fullmatch(m[1]):
        return "", ""
    what = re.sub(r"^(?:the )?(?:two )?folders (?:called |named )?", "", m[1], flags=re.I)
    names = _SPLIT.split(what, maxsplit=1)
    if len(names) != 2:
        return None
    if _FOLDER.search(m[1]) or any(_STICK.fullmatch(n) for n in names):
        return names[0], re.sub(r" folders$", "", names[1], flags=re.I)
    if all(Path(n).is_absolute() or re.sub(r"^(?:my|the) ", "", n.casefold()) in file_moves._USUAL for n in names):
        return tuple(names)
    # "Compare Cedar and Birch" could just as easily be about two products.
    if files and hasattr(getattr(files, "index", None), "listed"):
        need = {arabic_names.key(n.casefold()) for n in names}
        for f in files.index.listed():
            if f.folder:
                need.discard(arabic_names.key(f.name.casefold()))
            if not need:
                return tuple(names)


def drives():
    connected = [p for p in backup_places.all_places(writable=False) if p.kind == "drive"]
    if file_moves.IS_WINDOWS:
        # Some removable readers cannot report their physical disk number to the backup service.
        known = {p.root for p in connected}
        connected.extend(backup_places.Place("drive", "the drive " + p.drive[0], p)
                         for p in file_moves.removable() if p not in known)
    return connected


def _disk(name, places):
    if not (match := _STICK.fullmatch(name)):
        return None
    label = next((s for s in match.groups() if s), "")
    found = places()
    if label:
        # An unknown label must never silently select the sole connected drive.
        wanted = label.strip('"').casefold()
        found = [p for p in found if wanted in (p.name.casefold().removeprefix("the drive "), p.root.drive.casefold().rstrip(":"))]
    if len(found) != 1:
        raise ActionError(_NO_DRIVE)
    return found[0].root


def find(brain, names, places):
    front = brain.file_jobs.in_front
    moves = brain.file_moves or file_moves.FileMoves(brain.file_jobs)
    desktop = getattr(front, "desktop", None)

    def windows():
        return list(dict.fromkeys(Path(p) for p in desktop.folders().values() if p)) if desktop else []

    if names == ("", ""):
        both = windows()
        if len(both) != 2:
            raise ActionError(_FAILED)
        if (current := front.folder()) and Path(current) == both[1]:
            both.reverse()
        return tuple(both)

    def named(name):
        name = name.strip('"')
        if Path(name).is_absolute():
            version_fs.local(Path(name))
            return Path(name)
        if m := re.fullmatch(r"(.+?) (?:on|in) (.+)", name, re.I):
            if disk := _disk(m[2], places):
                called = re.sub(r"^(?:my |the )| folder$", "", m[1], flags=re.I)
                folder_diff.folder_key(disk)
                folder, missing = moves._child(disk, called)
                if missing:
                    raise ActionError(_FAILED)
                return folder
        if disk := _disk(name, places):
            return disk
        try:
            return moves._place(name)
        except ActionError:
            if not _FOLDER.search(name):
                matches = [p for p in places() if p.name.casefold().removeprefix("the drive ") == name.casefold()]
                if len(matches) == 1:
                    return matches[0].root
            raise ActionError(_FAILED) from None

    there = named(names[1])
    if names[0].lower() in ("here", "this folder", "the open folder"):
        current = front.folder() if front else ""
        if current and not Path(current).is_relative_to(there):
            return Path(current), there
        candidates = [p for p in windows() if not p.is_relative_to(there)]
        if len(candidates) != 1:
            raise ActionError(_FAILED)
        return candidates[0], there
    return named(names[0]), there
