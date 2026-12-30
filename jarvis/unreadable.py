"""Preserve the original before any reader starts over. Never put the contents in a diagnostic."""
from __future__ import annotations

import json
import os
import stat
from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path

_notices = ContextVar("unreadable", default=None)


class CannotKeep(RuntimeError):
    """Stop loading before any writer gets to replace the only copy."""


@contextmanager
def collecting():
    token = _notices.set(set())
    try:
        yield
    finally:
        _notices.reset(token)


def notice() -> str:
    names = _notices.get()
    if not names:
        return ""
    # Only Jarvis's own labels, even for a file whose name was set by hand.
    what = ", ".join(sorted(names))
    names.clear()
    return f"I couldn't read all the saved data for {what}. I've kept the original files under new names ending in bad or unreadable."


def _label(path):
    return {".jarvis_reminders.json": "reminders", ".jarvis_repeats.json": "repeating jobs",
            ".jarvis_phone.json": "your phone", ".jarvis_memory.json": "memory", "pipelines.json": "routines",
            ".jarvis_recorded_voice.npz": "your recorded voice", "setup.json": "setup", "places.json": "bookmarks", ".jarvis_whatsapp.json": "WhatsApp alerts",
            "notes.md": "your notes", "My notes.txt": "your notes", "contacts.md": "contacts"}.get(path.name, "this copy of Jarvis")


def keep(path: Path, *, move=False, ending=".bad") -> Path:
    """Keep the first .bad or .unreadable forever. Reserve new names exclusively, including on Windows.
    move is for stores that start a fresh file. Settings and editable text stay in place for repair.
    """
    try:
        if not stat.S_ISREG(path.lstat().st_mode):
            raise OSError("not a regular file")
        first = path.with_suffix(ending) if ending == ".unreadable" else path.with_name(path.name + ending)
        data = None if move else path.read_bytes()
        copy, n = first, 1
        while True:
            try:
                fd = os.open(copy, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
                break
            except FileExistsError:
                if not move and stat.S_ISREG(copy.lstat().st_mode) and copy.read_bytes() == data:
                    return copy  # still waiting for the same file to be repaired
                n += 1
                copy = first.with_name(f"{first.stem}.{n}{ending}")
        try:
            with os.fdopen(fd, "wb") as f:
                if not move:
                    f.write(data)
            if move:
                os.replace(path, copy)
        except OSError:
            copy.unlink(missing_ok=True)
            raise
    except OSError:
        raise CannotKeep(f"I couldn't read {_label(path)} or save a spare copy. I've left the original alone. Check the file permissions and free space.") from None
    print(f"I couldn't read {_label(path)}. I've kept a spare copy. Check the saved file.")
    if (names := _notices.get()) is not None:
        names.add(_label(path))
    return copy


def plain(path: Path) -> str:
    """The two text formats also accepted for dictated notes, including Windows' Unicode text files."""
    raw = path.read_bytes()
    try:
        return raw.decode("utf-16" if raw[:2] in (b"\xff\xfe", b"\xfe\xff") else "utf-8-sig").replace("\r\n", "\n").replace("\r", "\n")
    except UnicodeDecodeError:
        keep(path)
        raise


def _restrictions(name: str, data: dict):
    """Catch malformed fields before starting a listener, resuming sharing, or hiding private windows."""
    if name == ".jarvis_guard.json":
        if data.get("pin") is not None and not isinstance(data["pin"], dict):
            raise ValueError
        if type(data.get("wrong", 0)) is not int or not isinstance(data.get("pin_from", 0), (int, float)):
            raise ValueError
        if type(data.get("locked", False)) is not bool or not isinstance(data.get("seen", []), list):
            raise ValueError
    elif name == ".jarvis_screen_share.json":
        if not all(isinstance(data.get(k, 0), (int, float)) for k in ("since", "seen", "boot")):
            raise ValueError
        for window, _ in data.get("away", []):
            int(window)
        set(data.get("theirs", []))
    elif name == ".jarvis_shared.json":
        link = data.get("link")
        if link is not None and not all(isinstance(link[k], str) for k in ("folder", "other", "name")):
            raise ValueError
        for records in data.get("records", {}).values():
            for record in records.values():
                if "v" not in record or not isinstance(record["t"], (int, float)):
                    raise ValueError
    elif name == ".jarvis_my_voice.json":
        from .my_voice import saved_voice

        saved_voice(data)
    if "on" in data and type(data["on"]) is not bool:
        raise ValueError


def check_workspace(folder: Path):
    """Check only Jarvis's registered JSON files before constructors run. Several caches are rewritten on open.
    Never turn an unreadable restriction or a record of earlier sends into the defaults for a new user.
    """
    from .known import KINDS, PLAIN

    names = set(PLAIN).union(*(k.files for k in KINDS))
    # These readers handle their own formats, including partial recovery, and may need the original in place.
    handled = {".jarvis_" + n + ".json" for n in ("memory", "guide", "reminders", "repeats", "phone", "later", "busy_replies",
               "hands_free", "one_jobs", "habits", "study", "reactions", "whatsapp", "trips", "corrections", "shown", "leaving",
               "trackers", "gadgets", "palaces", "group_projects")}
    restricted = {".jarvis_guard.json", ".jarvis_my_voice.json", ".jarvis_screen_share.json", ".jarvis_shared.json"}
    for name in sorted(names - handled):
        if not name.endswith(".json") or not name.startswith(".jarvis_") or name == ".jarvis_reports.json":
            continue
        path = folder / name
        try:
            if not path.is_file() or path.is_symlink():
                continue
            data = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(data, dict if name in restricted else (dict, list)):
                raise ValueError
            if name in restricted:
                _restrictions(name, data)
        except (OSError, ValueError, KeyError, TypeError, AttributeError, RecursionError, OverflowError):
            if name in restricted:
                copy = keep(path)
                raise CannotKeep(f"I couldn't read {name}. I've kept it as {copy.name}. Please repair it before starting me, so your privacy settings stay in force.") from None
            # These readers must see a failed read (never an empty queue or a deletion on another PC).
            if name in {".jarvis_offline.json", ".jarvis_group_questions.json", ".jarvis_reusable_texts.json"}:
                keep(path)
            else:
                keep(path, move=True)


def read_list(path, parse, *, recover):
    """A bad entry shouldn't silence later bells. Never recover an action from a damaged queue.
    Save the survivors at once so a second restart before the first bell still finds them.
    """
    if not path:
        return [], False
    try:
        rows = json.loads(path.read_text(encoding="utf-8-sig"))
        if not isinstance(rows, list):
            raise ValueError
    except FileNotFoundError:
        return [], False
    except (OSError, ValueError, RecursionError):
        keep(path, move=True, ending=".unreadable")
        return [], True
    good, damaged = [], False
    for row in rows:
        try:
            good.append(parse(row))
        except (TypeError, ValueError, KeyError, AttributeError, IndexError, OverflowError):
            damaged = True
    if damaged:
        good = [item for item in good if recover(item)]
        keep(path, move=not good, ending=".unreadable")
    return good, damaged
