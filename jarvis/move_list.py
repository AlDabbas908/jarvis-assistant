"""One live look for a move. Paths stay here. Only the numbered, filtered list can go to the linked computer."""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field
from functools import partial
from pathlib import Path
from urllib.parse import unquote, urlsplit

from . import downloads_fs
from .actions.pc import ActionError
from .actions.screen import OFF_LIMITS
from .actions.windows import BROWSERS, is_display
from .files import OPENABLE
from .held_place import _doc_name
from .other_computer import safe_name
from .scam_facts import _MACROS, _PROGRAM
from .tab_cleaner import label
from .tab_plan import address, sensitive_title
from .whats_open import Eyes, _OFFICE
from .workspaces import called

# A link or a file must pass on BOTH computers. In particular, don't use a web page's title
# to find a local file, nor anything supplied by the other computer as a command or app name.
_PRIVATE = re.compile(r"bank|\b(?:chase|hsbc|barclays|wellsfargo|citi|citibank|capitalone|natwest|revolut|monzo|lloyds|wise|paypal|venmo|stripe|"
                      r"log[\s+_-]*(?:in|on|out)|sign[\s+_-]*(?:in|on|out|up)|authenticate|authorize|passkeys?|passwords?|bitwarden|1password|"
                      r"lastpass|keepass\w*|dashlane|protonpass|nordpass|keepersecurity|keychain|private browsing|incognito|inprivate)\b", re.I)
_SECRET = re.compile(r"(?:token|session|credential|password|passcode|secret|bearer|magic[-_ ]?link|saml|oauth|jwt|"
                     r"(?:^|[/?&#;._-])(?:auth\w*|code|key|api[-_]?key|ticket|signature|sig|sid|pwd|otp|nonce|state|invite|reset|verify)(?:[=/?&#;._-]|$)|"
                     r"[a-zA-Z0-9_-]{32,}|[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12})", re.I)
_DOCS = (OPENABLE - {"htm", "html", "svg", "zip", "7z", "rar"})
_OFFICE_APPS = {**_OFFICE, "pages.exe": "Pages"}
_VIEWERS = {"notepad.exe", "wordpad.exe", "acrord32.exe", "acrobat.exe", "sumatrapdf.exe", "preview.exe",
            "textedit.exe", "numbers.exe", "keynote.exe", "soffice.bin", "soffice.exe", "libreoffice.exe"}
_CHANGED = re.compile(r"^[ *●]*[*●]|\*(?:\s*[-–—]|\s*$)|\b(?:unsaved|edited|untitled)\b", re.I)


def page(url, title=""):
    if not isinstance(title, str) or not address(url) or len(url) > 8000 or is_display(title) or title.startswith("Jarvis at work") or sensitive_title(title):
        return False
    host = urlsplit(url).hostname.rstrip(".")
    if not re.fullmatch(r"[a-z0-9.-]+\.[a-z][a-z0-9-]*", host) or host.endswith((".localhost", ".local")):
        return False
    if re.search(r"(?:^|\.)(?:pass|vault|secure|identity|idp|sso|auth0|accounts?)\.", host):
        return False
    decoded = url
    for _ in range(4):
        if re.search(r'[\x00-\x1f"<>\\]', decoded) or _PRIVATE.search(decoded) or _SECRET.search(decoded):
            return False
        if unquote(decoded) == decoded:
            return not _PRIVATE.search(title)
        decoded = unquote(decoded)
    return False


def document(name):
    return (isinstance(name, str) and safe_name(name) == name and not name.startswith("~")
            and Path(name).suffix[1:].lower() in _DOCS and not _PRIVATE.search(name)
            and not _MACROS.search(name) and not _PROGRAM.search(Path(name).stem))


def ordinary(path):
    """An openable extension on its own isn't enough for an executable renamed as a document."""
    stamp = downloads_fs.stamp(path)
    with open(path, "rb", opener=partial(downloads_fs.read_fd, in_use=True)) as f:
        if f.read(8).startswith((b"MZ", b"#!", b"\x7fELF", b"\xcf\xfa\xed\xfe", b"\xfe\xed\xfa\xcf", b"\xca\xfe\xba\xbe", b"L\0\0\0\x01\x14\x02\0")):
            raise OSError("not a document")
    if downloads_fs.stamp(path) != stamp:
        raise OSError("document changed")
    return stamp


def fingerprint(data):
    return hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()


def size(n):
    return f"{n / 1_000_000:.1f} MB" if n >= 1_000_000 else f"{max(1, (n + 999) // 1000)} KB"


@dataclass
class Work:
    items: list[dict] = field(default_factory=list)
    unsaved: list[str] = field(default_factory=list)
    missed: bool = False
    paths: dict = field(default_factory=dict)  # never part of the review sent back to the other computer

    def review(self):
        return dict(items=self.items, unsaved=self.unsaved, missed=self.missed)


class Inventory:
    def __init__(self, brain, other):
        self.desktop = brain.workspaces.desktop if brain.workspaces else None
        self.browser = brain.tab_cleaner.browser if brain.tab_cleaner else None
        self.office = brain.actions.saved.office if brain.actions.saved else None
        self.place = brain.whats_open.eyes.office if brain.whats_open else None
        self.eyes = Eyes(self.desktop, brain.files)
        self.other = other
        self.workspace = Path(brain.cfg.path(brain.cfg.codex.get("workspace", "./workspace"))).resolve()
        self.config = (brain.cfg.raw.get("move_to_other") or {}).get("shared_folders") or {}

    def roots(self):
        """Only Syncthing folders with this peer, or the user's explicit pairs of folders, e.g. two OneDrive paths."""
        sync = self.other.shared.syncthing()
        folders = sync.common(self.other.link["other"]) if hasattr(sync, "common") else {}
        roots = {f"sync/{key}": Path(path).expanduser() for key, path in folders.items()}
        roots.update({f"pair/{key}": Path(path).expanduser() for key, path in self.config.items() if path})
        return {key: root.resolve() for key, root in roots.items() if root.is_absolute() and root.is_dir() and root.parent != root}

    def allowed(self, path):
        return (path.is_absolute() and not str(path).startswith(("//", "\\\\")) and document(path.name)
                and not path.resolve().is_relative_to(self.workspace) and not path.resolve().is_relative_to(self.other.folder.resolve())
                and not any(p.casefold().startswith(".jarvis") or _PRIVATE.search(p) for p in path.parts))

    def shared_file(self, item, roots):
        root = roots.get(item["root"])
        if not root:
            raise ActionError("I can't find that shared folder here.")
        path = root
        for part in item["relative"].split("/"):
            if safe_name(part) != part or not part:
                raise ActionError("That isn't a shared file.")
            path = downloads_fs.child(path, part)
        if path.name != item["name"] or not path.resolve().is_relative_to(root) or not self.allowed(path):
            raise ActionError("That isn't a shared file.")
        ordinary(path)
        return path

    def look(self):
        work = Work()
        windows = self.desktop.windows() if self.desktop else []
        front = self.desktop.front() if self.desktop else 0
        active = next((w for w in windows if w.id == front), None)
        if self.browser:
            tabs, notes = self.browser.scan()
            work.missed = bool(notes)
            for tab in tabs:
                if not tab.identity or sensitive_title(tab.title) or _PRIVATE.search(tab.title):
                    continue
                if not tab.url and not tab.front and self.browser.may_select:
                    # Only during this explicit request for all open pages. read verifies the
                    # ordinary window and tab again, and restores the previous selection.
                    tab = self.browser.read(tab)
                if not tab or not page(tab.url, tab.title):
                    work.missed = True
                    continue
                here = active and tab.front and (tab.window == front if not self.other.shared.mac else
                    tab.identity.split(".")[0] == str(active.pid) and active.title.startswith(tab.title))
                work.items.append(dict(url=tab.url, title=label(tab.title)[:240], app=called_browser(tab.browser),
                                       front=bool(here), version=fingerprint([tab.identity, tab.window, tab.slot])))
        elif any(w.exe in BROWSERS | {"safari.exe"} for w in windows):
            work.missed = True
        self._documents(work, windows, active)
        return work

    @staticmethod
    def _edited(w):
        from .mac import IS_MAC

        if IS_MAC:
            from .mac import native

            window = native.ax_windows(w.pid).get(w.id)
            return window is not None and bool(native.get(window, "AXEdited"))
        return False

    def _documents(self, work, windows, active):
        docs = self.office.open_now() if self.office else []
        dirty, saved = set(), []
        for doc in docs:
            if doc.program not in _OFFICE_APPS.values() or _PRIVATE.search(doc.name):
                continue
            if doc.path and Path(doc.path).is_absolute() and not self.allowed(Path(doc.path)):
                continue
            if doc.changed or not doc.path:
                work.unsaved.append(f"{label(doc.name)} in {doc.program}")
                if doc.path:
                    dirty.add(Path(doc.path).resolve())
            else:
                front = bool(doc.front and active and _OFFICE_APPS.get(active.exe) == doc.program)
                place = 0
                if front and self.place:
                    path, spot = self.place.front(doc.program)
                    if path and Path(path) == Path(doc.path):
                        place = spot
                saved.append((Path(doc.path), doc.program, front, place))
        for w in windows:
            exe = w.exe.casefold()
            if exe.removesuffix(".exe") in OFF_LIMITS or exe in BROWSERS or _PRIVATE.search(w.title):
                continue
            program = _OFFICE_APPS.get(exe)
            if program:
                if not any(d.program == program for d in docs):
                    work.missed = True
                    work.unsaved.append(f"{program} (save status unknown)")
                continue
            if exe not in _VIEWERS:
                continue
            if _CHANGED.search(w.title) or self._edited(w):
                work.unsaved.append(f"{label(_doc_name(w.title))} in {called(w)}")
                continue
            path, place = self.eyes._document(w)
            if path:
                saved.append((Path(path), called(w), w == active, place))
            else:
                work.missed = True
        roots, seen = self.roots() if saved else {}, {}
        for path, app, front, place in saved:
            try:
                if not self.allowed(path) or path.resolve() in dirty:
                    continue
                stamp = ordinary(path)
                key = stamp.device, stamp.inode
                if key in seen:
                    if front:
                        seen[key].update(front=True, place=place, app=app)
                    continue
                path = path.resolve()
                root = next((k for k, p in roots.items() if path.is_relative_to(p)), "")
                relative = path.relative_to(roots[root]).as_posix() if root else ""
                version = fingerprint([str(path), stamp])
                item = dict(name=path.name, app=app, size=stamp.size, root=root, relative=relative,
                            version=version, place=place, front=front)
                seen[key] = item
                work.items.append(item)
                work.paths[version] = path
            except (OSError, ValueError):
                work.missed = True


def called_browser(exe):
    return {"msedge.exe": "Edge", "chrome.exe": "Chrome"}.get(exe, exe.removesuffix(".exe").capitalize())
