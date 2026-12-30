"""Which files are meant: "these files", "my bio notes folder", "the invoices in my downloads", a path. For jobs that are given files to work
from (vault_maker.py, maker.py)."""
from __future__ import annotations

import re
from contextvars import ContextVar
from pathlib import Path

from . import file_io
from .files import _PLACES, usual_folders, words_in

# Only the phone turn that brought it (and its answer worker) may use this selection.
shared_file: ContextVar[Path | None] = ContextVar("shared_file", default=None)

shared_check = ContextVar("shared_check", default=None)  # the page and file must still be the ones that asked

_THIS = re.compile(r"(?:(?:this|these|that|those|the) )?(?:(?:selected|highlighted|open) )?(?:files?|folders?|documents?|pdfs?|notes|slides?|presentations?|ones?)?(?: (?:here|(?:that )?i(?:'ve| have)? (?:selected|highlighted|got open)))?|what i(?:'ve| have) (?:selected|highlighted)", re.I)
_FOLDER = re.compile(r"(?:(?:the |a )?folder (?:called|named) (?P<x>.+?)|(?:my |the )?(?P<y>.+?) folder)(?: (?:in|on|from|inside) (?:my |the )?(?P<at>[\w ]+?)(?: folder)?)?", re.I)
_STUFF = re.compile(r"(?:my |the )?(?P<y>.+?) (?:files|notes|stuff|documents|material|things)", re.I)
_PATH = re.compile(r"(?:[A-Za-z]:[\\/]|[\\/~])")


def _listed(names: list[str]) -> str:
    return names[0] if len(names) == 1 else f"{', '.join(names[:-1])} and {names[-1]}"


def find(src: str, here: bool, *, files, selected, user: str, now, kinds, again, not_in: Path | None = None, many: bool = False) -> tuple[list[Path], str | None]:
    """(the files and folders meant, or [], what to say if he knows why there are none). kinds: the file types that are of use. again(one): how to ask again, for
    a "folder" or "files". not_in: a folder of his own that isn't looked in. many: "the invoices in my downloads" may be several."""
    said = src.strip().strip("'\"")
    if _PATH.match(said):
        paths = [Path(p.strip().strip("'\"")).expanduser() for p in said.split(";") if p.strip()]
        try:
            for path in paths:
                path.stat()
        except FileNotFoundError:
            return [], "There's nothing at that location, so select the file where it is now."
        except OSError as e:
            return [], file_io.message(e)
        return paths, None
    if _THIS.fullmatch(said):
        from .quick_ask import current

        if shared := shared_file.get():
            return [shared], None
        if request := current.get():
            kind, found = request.look()
            paths = [Path(p) for p in found] if here and kind == "files" else []
        else:
            paths = [Path(p) for p in selected()] if here else []
        return paths, None if paths else f"Select the files or their folder in its window first, {user}, then ask me again."
    place = re.fullmatch(rf"(?:my |the )?(?P<at>{'|'.join(_PLACES)})(?: folder)?", said, re.I)
    if place:
        at = next((f for f in usual_folders() if _PLACES[place["at"].lower()] in f.name.lower() and f.is_dir()), None)
        return ([at], None) if at else ([], None)
    if not files:
        return [], None
    m = _FOLDER.fullmatch(said) or _STUFF.fullmatch(said)
    if m:
        asked = m.groupdict()
        found = _folders(files, not_in, asked.get("x") or asked["y"], asked.get("at") or "")
        if len(found) > 1:
            return [], f"There are {len(found)} folders like that, {user}: {_listed([f'one in {p.parent.name}' for p in found[:3]])}. Select the right one in its window and {again('folder')}."
        if found:
            return found, None
    from .files import parse

    want = parse(re.sub(r"^(?:my|the) ", "", said), now(), told=True)
    if want is None or want.kind == "folder" or not want.words:
        return [], None
    fits = [f for f in files.matching(want) if not f.folder and Path(f.path).suffix.lower() in kinds and not_in not in Path(f.path).parents]
    if len(fits) > 1 and not many:
        return [], f"I found {len(fits)} files like that, {user}. Select the ones you mean in their window and {again('files')}."
    return [Path(f.path) for f in fits], None


def _folders(files, not_in: Path | None, name: str, at: str = "") -> list[Path]:
    """The folders that go by this name, those called just that before those with it in their name."""
    want, near = words_in(name), words_in(at)
    if not want:
        return []
    exact, partly = [], []
    for f in files.index.files():
        if not f.folder or f.code or not_in in (p := Path(f.path)).parents or p == not_in:
            continue
        have = words_in(p.name)
        if near and not all(any(w in part.lower() for part in p.parts[:-1]) for w in near):
            continue
        if have == want:
            exact.append(p)
        elif set(want) <= set(have):
            partly.append(p)
    found = exact or partly
    return [p for p in found if not any(q in p.parents for q in found)]
