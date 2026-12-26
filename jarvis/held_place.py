"""“Hold my place” minimises the windows. “Bring it all back” puts them back, including after a restart.

One place, kept beside the saved layouts until restored or forgotten. Only window positions and what reopens
each ordinary window are kept. The same private things are left out as for “where was I?”. No document is saved.
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from threading import RLock
from types import SimpleNamespace
from uuid import uuid4

from .actions.pc import ActionError
from .actions.runner import plain
from .actions.windows import BROWSERS, fills, screen_of
from .whats_open import Eyes, WhatsOpen, _booted, _names, _OFFICE
from .workspaces import Want, _and, called

_HOLD = r"(?:hold|keep) my place"
_SWITCH = r"(?:i'm|i am) switching (?:over )?to "
_GOING = r"(?:i'm|i am) (?:going to|gonna|about to) "
_WHILE = r"(?: (?:for (?:a|one) (?:bit|sec|second|minute|moment|while)|for now))?"
_ACTIVITIES = {"play": "gaming", "play a game": "gaming", "game": "gaming", "gaming": "gaming",
               "watch a film": "film", "a film": "film", "watch a movie": "movie", "a movie": "movie",
               "film": "film", "movie": "movie", "do homework": "homework", "do my homework": "homework", "homework": "homework"}


def asked(text, ws, holding):
    t = re.sub(r"\s+", " ", plain(text).lower().replace(",", " ")).strip(" .!?")
    if t == "what are you holding":
        return "tell", ""
    if t == "forget my place":
        return "forget", ""
    if t == "bring it all back" and not holding and ws.whats_open and ws.whats_open.asked(t):
        return None  # following “what did I have open?”
    if t in ("pick up my place", "bring it all back") or holding and t in ("bring everything back", "i'm back", "i am back", "back to work", "where was i"):
        return "back", ""
    if re.fullmatch(_HOLD + _WHILE, t):
        return "hold", ""
    m = re.fullmatch(rf"(?:{_HOLD} (?:while |and )?(?:{_SWITCH}|{_GOING})|{_SWITCH})(.+)", t) or re.fullmatch(rf"(?:{_SWITCH}|{_GOING})(.+?) (?:so )?{_HOLD}", t)
    if m:
        name = re.sub(r"^(?:my|the) | (?:layout|mode)$", "", m[1])
        if name in ws.layouts or name in ws.modes or m[1] in _ACTIVITIES:
            return "hold", _ACTIVITIES.get(m[1], name)
    return None


def _tuples(value):
    """Window placement comes from the OS as nested tuples and comes off disk as lists."""
    return tuple(_tuples(v) for v in value) if isinstance(value, list) else value


def _doc_name(title):
    return re.split(r" [-–—] ", title, maxsplit=1)[0].strip(" *●")


class HeldPlace:
    def __init__(self, ws, file=None, *, booted=_booted):
        self.ws, self.desktop, self.file, self.booted = ws, ws.desktop, file, booted
        self.eyes = Eyes(ws.desktop)
        self.restore_focus = getattr(self.desktop, "restore_focus", self.desktop.use)
        self.document = lambda w: ("", 0)  # per-window lookup, never another document in front
        self.open_docs = lambda: []
        self._lock = RLock()
        self.place = {}
        self.unreadable = False
        self._aside = []  # private windows put away with the rest, only in memory: nothing of them is written down
        if file and file.exists():
            try:
                saved = json.loads(file.read_text(encoding="utf-8"))
                if not isinstance(saved, dict) or not saved.get("windows") or not all(
                        isinstance(e, dict) and all(k in e for k in ("id", "pid", "exe", "title", "name", "kind", "key", "spot", "native", "work", "minimised"))
                        for e in saved["windows"]):
                    raise ValueError
                self.place = saved
            except (OSError, ValueError, TypeError):
                self.unreadable = True

    def _keep(self, place):
        if self.file:
            new = self.file.with_suffix(".new")
            try:
                if place:
                    self.file.parent.mkdir(parents=True, exist_ok=True)
                    new.write_text(json.dumps(place, ensure_ascii=False), encoding="utf-8")
                    new.replace(self.file)
                else:
                    self.file.unlink(missing_ok=True)
            except OSError as e:
                raise ActionError("I couldn't update the file that holds your place.") from e
            finally:
                if new.is_file():
                    new.unlink(missing_ok=True)
        self.place, self.unreadable = place, False
        if not place:
            self._aside = []

    def forget(self):
        with self._lock:
            self._keep({})

    def undo(self, which):
        with self._lock:
            if self.place.get("id") != which:
                raise ActionError("I'm no longer holding that place.")
            said = self._back()
            if self.place:
                raise ActionError(said)
            return said

    def description(self):
        return _names(self.place["windows"]) if self.place else ""

    def handle(self, text):
        with self._lock:
            request = asked(text, self.ws, self.place or self.unreadable)
            if not request:
                return None
            if self.ws.whats_open:
                self.ws.whats_open.moved_on()
            what, name = request
            try:
                if self.unreadable and what != "forget":
                    return "I couldn't read your held place. Say forget my place to clear it."
                if what == "hold":
                    if self.place:
                        return f"I'm still holding your first place, {self.ws.user}. Bring it back or say forget my place first."
                    return self._hold(name)
                if not self.place and not self.unreadable:
                    return f"I'm not holding a place, {self.ws.user}."
                if what == "tell":
                    return f"I'm holding {_names(self.place['windows'])}."
                if what == "forget":
                    self.forget()
                    return "I've forgotten your place."
                return self._back()
            except ActionError as e:
                return str(e)
            except (OSError, ImportError, RuntimeError):
                return "I couldn't reach your windows just now, sir."

    def see(self):
        """Every window there is, and for each that can be brought back what is needed for that. Nothing is moved or written down."""
        screens, windows, front = self.desktop.screens(), self.desktop.windows(), self.desktop.front()
        if not screens:
            raise ActionError("I can't see your screens just now.")
        native = {row[0]: row for row in self.desktop.snapshot()}
        here = [w for w in windows if not fills(w, screen_of(w, screens))]
        folders = self.desktop.folders() if any(w.exe in ("explorer.exe", "finder.exe") for w in here) else {}
        docs = self._docs(here)
        entries, starred, papers = [], {}, {}
        for w in here:
            doc = papers[w.id] = self._office_doc(w, docs)
            seen = self._read(w, doc, folders)
            if not seen or w.id not in native:
                continue
            thing = seen.thing
            spot = self.ws._save_as(w, screens, {}, folders)
            title = _doc_name(w.title)
            name = thing.name if thing.kind != "app" else title or thing.app
            if w.exe not in BROWSERS and thing.kind not in ("page", "folder") and re.search(r"^\s*\*|\*(?:\s*[-–—]|\s*$)", w.title) and not doc:
                starred[w.id] = f"{title or name} in {thing.app}"
            entries.append(dict(id=w.id, pid=w.pid, exe=w.exe, title=w.title, kind=thing.kind, key=thing.key, name=name,
                                spot=spot, native=native[w.id], work=screen_of(w, screens).work, minimised=w.minimised, **seen.more))
        return SimpleNamespace(windows=windows, here=here, front=front, native=native, docs=docs, papers=papers, entries=entries, starred=starred, id=uuid4().hex)

    def keep(self, seen):
        """Write the place down, and note the windows that may only be kept in memory."""
        entries = seen.entries
        self._keep({"id": seen.id, "windows": entries, "boot": self.booted(), "front": next((e["id"] for e in entries if e["id"] == seen.front), 0)})
        ids = {e["id"] for e in entries}
        self._aside = [(w.pid, w.exe, seen.native[w.id]) for w in seen.here if not w.minimised and w.id not in ids and w.id in seen.native]

    def _hold(self, destination):
        seen = self.see()
        if not seen.entries:
            return "I couldn't find any ordinary windows I could keep, sir."
        unsaved = [f"{Path(doc.name).stem} in {doc.program}" for doc in seen.docs if doc.changed] + list(seen.starred.values())
        self.keep(seen)
        visible = [w for w in seen.here if not w.minimised]
        count = self.ws._minimise(visible)
        said = [f"I'm holding your place, {self.ws.user}."]
        if count < len(visible):
            said.append("Some windows wouldn't minimise.")
        if len(seen.entries) < len(seen.windows):
            said.append("I keep nothing of windows that are private, full screen or that I can't read, so a restart would lose them.")
        for item in dict.fromkeys(unsaved):
            said.append(f"{item} isn't saved.")
        if destination in self.ws.layouts or destination in self.ws.modes:
            try:
                said.append(self.ws.do(Want("open" if destination in self.ws.layouts else "mode", destination)))
            except ActionError as e:
                said.append(str(e))
        return " ".join(said)

    def _docs(self, windows):
        return self.open_docs() if any(w.exe in _OFFICE or w.exe == "pages.exe" for w in windows) else []

    def _read(self, w, doc, folders):
        return self.eyes.window(w, folders=folders, document=lambda win: (doc.path, 0) if doc else self.document(win), keep_app=True)

    @staticmethod
    def _office_doc(w, docs):
        program = _OFFICE.get(w.exe, "Pages" if w.exe == "pages.exe" else "")
        title = w.title.casefold().strip(" *●")
        matches = [d for d in docs if d.program == program and any(
            re.match(rf"{re.escape(name.casefold())}(?: *\*)?(?: [-–—] |$)", title) for name in (d.name, Path(d.name).stem))]
        return matches[0] if len(matches) == 1 else None

    def _back(self):
        windows, screens = self.desktop.windows(), self.desktop.screens()
        if not screens:
            raise ActionError("I can't see your screens just now.")
        front = self.desktop.front()
        if any(w.id == front and fills(w, screen_of(w, screens)) for w in windows):
            return "Come out of full screen first, sir. I'm still holding your place."
        entries = self.place["windows"]
        boot = self.booted()
        same_boot = boot and boot == self.place.get("boot")
        live = {w.id: w for w in windows if not fills(w, screen_of(w, screens))}
        used, missed, focus = set(), [], None
        # Reserve every surviving handle before trying to match a replacement window by its title.
        matches, targets = {}, {}
        docs = self._docs(windows)
        folders = self.desktop.folders() if any(e["kind"] == "folder" for e in entries) else {}

        def same_target(w, e, same_window=False):
            if e["kind"] == "app":
                return same_window or w.title == e["title"]
            if w.id not in targets:
                targets[w.id] = self._read(w, self._office_doc(w, docs), folders)
            seen = targets[w.id]
            if seen and seen.thing.kind != "app":
                return ((seen.thing.kind, seen.thing.key) == (e["kind"], e["key"])
                        and (not e.get("profile") or e["profile"] == seen.more.get("profile")))
            # Minimise can hide a browser's address bar or the path of an open file.
            return same_window and w.title == e["title"] and (w.minimised or e["kind"] != "page")

        for e in entries:
            w = live.get(e["id"])
            if same_boot and w and (w.exe, w.pid) == (e["exe"], e["pid"]) and same_target(w, e, True):
                matches[e["id"]] = w
                used.add(w.id)
        for pid, exe, row in self._aside:
            if any((w.id, w.pid, w.exe) == (row[0], pid, exe) for w in live.values()):
                self.desktop.put_back([row])
        self._aside = []
        for e in reversed(entries):
            try:
                w = matches.get(e["id"])
                if not w:
                    w = next((w for w in live.values() if w.id not in used and w.exe == e["exe"] and same_target(w, e)), None)
                if not w:
                    w = self._reopen(e)
                if fills(w, screen_of(w, screens)) or (w.id in used and e["id"] not in matches):
                    raise ActionError("That window is already in use.")
                used.add(w.id)
                spot = e["spot"]
                if any(s.name == spot["screen"] and tuple(s.work) == tuple(e["work"]) for s in screens):
                    if not self.desktop.put_back([(w.id, *_tuples(e["native"])[1:])]):
                        raise ActionError("That window wouldn't move.")
                else:
                    self.ws.put_at(w, spot)
                    if e["minimised"]:
                        self.desktop.minimise(w.id)
                if e["id"] == self.place.get("front") and not e["minimised"]:
                    focus = w.id
            except (ActionError, OSError):
                missed.append(e)
        focus_failed = False
        if focus:
            try:
                self.restore_focus(focus)
                focus_failed = self.desktop.front() != focus
            except (ActionError, OSError):
                focus_failed = True
        self._keep({**self.place, "windows": list(reversed(missed))} if missed else {})
        if missed:
            return f"I couldn't bring back {_and([e['name'] for e in reversed(missed)])}. I'm still holding those for you."
        if focus_failed:
            return "Your windows are back, but I couldn't bring the original one to the front."
        return f"Your windows are back where they were, {self.ws.user}."

    def _reopen(self, e):
        if e["kind"] != "app":
            return WhatsOpen._reopen([e, *({"key": url} for url in e.get("tabs", ()))], self.ws)  # tabs: the others of a window that was closed (clean_slate.py)
        # If only the program was identified, a new blank document isn't the window that was lost. One he closed himself was no document (clean_slate.py).
        w = self.ws._reopen(e["spot"])
        if not e.get("closed") and w.title != e["title"] and e["name"].casefold() != called(w).casefold():
            raise ActionError("I could only open the program.")
        return w
