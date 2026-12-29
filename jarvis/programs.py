"""The programs on this computer that the Start menu doesn't list, so that "open Moon Diggers" finds them too.

A program that was unzipped and never installed has no place in the Start menu. It is found by its icon on the desktop, in Windows' own list of what is
installed, or in the two lists Windows keeps of the programs the user has started. If it is in none of those, search() looks through the folders on this
computer's own drives for one by that name, and that one is only started once the user has said yes: it may be something they were sent.
All of it is only read, and nothing leaves the computer.
"""
from __future__ import annotations

import itertools
import os
import re
import sys
import time
import unicodedata
from pathlib import Path

from .request_words import after_preface
from .games import _spoken

IS_WINDOWS = sys.platform == "win32"
PROGRAM = "program:"  # before the path of one, where the Start menu's apps have their id
SEARCH_SECONDS = 3
DEEP, DEEPER = 2, 5  # how many folders down he looks: in any folder, and in one with the program's name
_MOST = 400  # folders in one folder. In a bigger one there is no program to be found, only files

# Parts of a program, and what puts one on or takes it off: never what is meant by "open it".
_HELPER = re.compile(r"^unins|setup|install|updat|patch|crash|redist|^vc_|^dxweb|dotnet|helper|report|handler|service$|^elevat|^(?:un)?rar$|^7z", re.I)
_NO_NAME = set("game app application main start run launch launcher client server play test program binary win64 win32 x64 x86 bin index new open temp "
               "link file folder page site tab window browser note notes document email mail message messages video music song photo photos picture pictures calendar settings".split())
_BUILD = re.compile(r"(?:[-_. ]*(?:win(?:dows)?(?:64|32)?|x64|x86|64 ?bit|32 ?bit|shipping|portable))+$", re.I)
_LEFT_OUT = {"windows", "windowsapps", "programdata", "$recycle.bin", "system volume information", "recovery", "perflogs", "appdata", "node_modules", "steamapps",
             "site-packages", "winsxs", "msocache", "$windows.~bt", "$windows.~ws", "windows.old"}


def joined(name: str) -> str:
    """ "Moon Diggers", "MoonDiggers" and "moon-diggers" are one name."""
    name = unicodedata.normalize("NFKD", re.sub(r"[™®©]", "", name.casefold().replace("&", " and ")))
    return re.sub(r"[\W_]+", "", re.sub(r"[\u0300-\u036f]", "", name))


def _parts(path: str) -> list[str]:
    return [p for p in re.split(r"[\\/]+", path) if p]


def _stem(path: str) -> str:
    return re.sub(r"\.\w{1,4}$", "", _parts(path)[-1]) if _parts(path) else ""


def called(path: str) -> str:
    """What to call the program at `path`, or "" if it's only a part of one."""
    stem = _stem(path)
    if _HELPER.search(stem):
        return ""
    name = re.sub(r"\s*\(\d+\)$", "", _BUILD.sub("", stem))  # "OCCT (1)" was downloaded twice
    return _spoken(name) if len(joined(name)) > 1 and joined(name) not in _NO_NAME else ""


def _here(path: str) -> bool:
    """Whether that is on one of this computer's drives, outside Windows' own folder and the temporary ones. Nothing on another computer is
    even looked at: that would send it the user's Windows sign-in."""
    if not re.match(r"[a-z]:[\\/]", path, re.I) and (IS_WINDOWS or not path.startswith("/") or path.startswith("//")):
        return False
    low = path.casefold().replace("/", "\\")
    away = [os.environ.get(v, "").casefold().rstrip("\\") for v in ("SystemRoot", "TEMP", "TMP")]
    return not any(a and low.startswith(a + "\\") for a in away) and "\\$recycle.bin\\" not in low


# ---------- where Windows writes them down ----------
def _values(root: str, key: str) -> list[tuple[str, object]]:
    import winreg

    try:
        with winreg.OpenKey(getattr(winreg, root), key) as k:
            return [winreg.EnumValue(k, i)[:2] for i in range(winreg.QueryInfoKey(k)[1])]
    except OSError:
        return []


def _started() -> list[tuple[str, str]]:
    """(path, what it calls itself) of the programs the user has started, as Windows remembers them."""
    found = [(path, "") for path, _ in _values("HKEY_CURRENT_USER", r"Software\Microsoft\Windows NT\CurrentVersion\AppCompatFlags\Compatibility Assistant\Store")]
    for name, value in _values("HKEY_CURRENT_USER", r"Software\Classes\Local Settings\Software\Microsoft\Windows\Shell\MuiCache"):
        if name.endswith(".FriendlyAppName"):
            found.append((name.removesuffix(".FriendlyAppName"), str(value)))
    return found


def _installed() -> list[tuple[str, str]]:
    """(name, folder) from Windows' list of installed programs."""
    from .app_running import written_down

    return written_down()


def _desktops() -> list[Path]:
    from .files import usual_folders

    public = os.environ.get("PUBLIC")
    return [f for f in dict.fromkeys(usual_folders()) if f.name.casefold() == "desktop"] + ([Path(public) / "Desktop"] if public else [])


def _files(folder: Path) -> list[Path]:
    try:
        return sorted(p for p in folder.iterdir() if p.suffix.lower() in (".exe", ".lnk", ".url"))
    except OSError:
        return []


def _shortcut(file: Path) -> bool:
    """Whether an icon with an address in it is for a program, such as a game's launcher, and not a web page or a file somewhere."""
    try:
        m = re.search(r"^URL=([a-z][\w.+-]*):", file.read_text(encoding="utf-8", errors="replace"), re.I | re.M)
    except OSError:
        return False
    return bool(m) and m[1].lower() not in ("http", "https", "file", "javascript", "data", "ms-msdt", "search-ms")


def _of_an_installed_one(name: str, folder: str) -> str:
    """The program in an installed one's folder that has its name, or the only one there."""
    there = [str(p) for p in _files(Path(folder)) if p.suffix.lower() == ".exe" and called(str(p))] if _here(folder) else []
    q = joined(name)
    return next((p for p in there if joined(called(p)) == q), there[0] if len(there) == 1 else "")


def known() -> list[dict]:
    """The programs Windows knows of beside the Start menu's, as {"Name", "AppID"} like those. Of two by one name the surer place comes first, then the newer one."""
    if not IS_WINDOWS:
        return []
    found: dict[str, dict] = {}

    def add(name: str, path: str):
        if len(joined(name)) > 1:
            found.setdefault(joined(name), {"Name": name, "AppID": PROGRAM + path, "Key": joined(name)})
    opened = _started()
    before = {os.path.normcase(path) for path, _ in opened}
    for desktop in _desktops():
        for file in _files(desktop):
            # A program itself on the desktop, not an icon for one, can be something they were sent. One never started is left to search(), which asks.
            if file.suffix.lower() == ".exe" and os.path.normcase(str(file)) in before and called(str(file)):
                add(called(str(file)), str(file))
            elif file.suffix.lower() == ".lnk" or file.suffix.lower() == ".url" and _shortcut(file):
                if not _HELPER.search(file.stem):
                    add(file.stem, str(file))
    for name, folder in _installed():
        bare = re.sub(r"\s+(?:version |v)?\d+(?:\.\d+)+.*$|\s*\((?:x64|x86|64-bit|32-bit|user)\)$", "", name, flags=re.I)
        if not _HELPER.search(name) and (path := _of_an_installed_one(bare, folder)):
            add(bare, path)
    started = []
    for path, itself in opened:
        if path.lower().endswith(".exe") and _here(path) and called(path):
            try:
                started.append((os.stat(path).st_ctime, path, itself))  # one that is gone is left out
            except (OSError, ValueError):
                continue
    started.sort(reverse=True)
    for _, path, _ in started:
        add(called(path), path)
    for _, path, itself in started:
        if itself and not itself.lower().endswith(".exe") and not _HELPER.search(itself) and joined(itself) not in _NO_NAME:
            add(itself, path)
    return list(found.values())


def find(said: str, programs: list[dict]) -> dict | None:
    """The one called just that. Nothing that is only like it: these are all sorts of things, and the user may have meant a file."""
    q = joined(said)
    return next((p for p in programs if (p.get("Key") or joined(p["Name"])) == q), None) if len(q) > 1 else None


def at(target: str) -> str:
    """The path in a target, if there still is a program there, else ""."""
    path = target.removeprefix(PROGRAM)
    return path if target.startswith(PROGRAM) and _here(path) and path.lower().endswith((".exe", ".lnk", ".url")) and os.path.isfile(path) else ""


_AN_APP = re.compile(r"(?:(?:no|nope|nah(?: mate)?|yes|yeah|well|but|actually|sorry|jarvis|sir)[\s,.!]+)*"
                     r"(?:(?:it'?s|it is|that'?s|this is|i mean|i meant|i'm talking about|(?:open|launch|start|run) it,? it'?s) )?(?:actually |just )?(?:an?|the|my) (?:installed |normal |desktop |windows |computer |pc |mac )?"
                     r"(?:app|application|program|programme|game|software)(?: (?:called|named) (?P<name>[^,.!?]{2,40}?))?(?:[\s,]+not an? [\w ]{2,20})?"
                     r"(?:[\s,]+(?:installed |that'?s )?on (?:my|this|the) (?:computer|pc|laptop|desktop|mac))?(?:[\s,]+(?:sir|jarvis|please))*", re.I)


def said_app(text: str) -> str | None:
    """For "it's an app", said when he couldn't find something: the name in it, or "" if there is none. None: it is something else."""
    m = _AN_APP.fullmatch(after_preface(text).strip(" .!?").replace("’", "'"))
    return (m["name"] or "").strip() if m else None


# ---------- looking for one ----------
def _roots() -> list[Path]:
    from .files import usual_folders

    if not IS_WINDOWS:
        return []
    import psutil

    own = [f for f in usual_folders()[:3]] + _desktops() + [Path(os.environ[v]) / more for v, more in
           (("LOCALAPPDATA", "Programs"), ("ProgramFiles", ""), ("ProgramFiles(x86)", "")) if os.environ.get(v)]
    try:
        drives = [Path(d.mountpoint) for d in psutil.disk_partitions() if "fixed" in d.opts]
    except OSError:
        drives = []
    return list(dict.fromkeys([*own, *drives]))


def search(said: str, roots: list[Path] | None = None, seconds: float = SEARCH_SECONDS) -> str:
    """The path of a program by that name in the folders of this computer's drives, or "". A folder with its name in it is looked through first, and further down."""
    q = joined(said)
    if len(q) < 3 or q in _NO_NAME:
        return ""
    words = [w for w in re.split(r"[\W_]+", said.casefold()) if w]
    until, near, seen = time.monotonic() + seconds, [], set()
    late = lambda: time.monotonic() >= until  # noqa: E731
    todo = [[(r, 0, False) for r in (_roots() if roots is None else roots)]]  # one list for each depth, and the folders with its name before them all
    promising: list = []
    while not late() and (promising or any(todo)):
        folder, depth, named = promising.pop(0) if promising else next(level for level in todo if level).pop(0)
        if os.path.normcase(str(folder)) in seen:
            continue
        seen.add(os.path.normcase(str(folder)))
        try:
            with os.scandir(folder) as entries:
                inside = sorted(itertools.takewhile(lambda e: not late(), entries), key=lambda e: e.name.casefold())  # one folder can hold a great many files
        except OSError:
            continue
        subs = []
        for e in inside:
            if late():
                break
            try:
                if e.is_dir(follow_symlinks=False):
                    if e.name.casefold() not in _LEFT_OUT and not e.name.startswith((".", "$")):
                        subs.append(e.name)
                elif e.name.lower().endswith(".exe") and (name := called(e.name)):
                    if joined(name) == q:
                        return os.path.join(folder, e.name)
                    if named:
                        near.append((depth, -e.stat().st_size, os.path.join(folder, e.name)))
            except OSError:
                continue
        for name in subs[:_MOST]:
            its = [w for w in re.split(r"[\W_]+", name.casefold()) if w]
            if named or its[:len(words)] == words or joined(name).startswith(q):
                if depth < DEEP + DEEPER:
                    promising.append((Path(folder) / name, depth + 1, named or its[:len(words)] == words or joined(name) == q))
            elif depth < DEEP:
                while len(todo) <= depth + 1:
                    todo.append([])
                todo[depth + 1].append((Path(folder) / name, depth + 1, False))
        if near and not promising:  # all of the folder with its name was looked through, and its program is called something else
            return min(near)[2]
    return min(near)[2] if near else ""


def where(path: str) -> str:
    """Where that is, to be said aloud: "in the Moon Diggers folder on your D drive"."""
    parts = _parts(path)
    drive = parts[0][0].upper() if parts and re.fullmatch(r"[a-z]:", parts[0], re.I) else ""
    folder = parts[-2] if len(parts) > 2 else ""
    return (f"in the {folder} folder" if folder else "") + (" " if folder and drive else "") + (f"on your {drive} drive" if drive else "")
