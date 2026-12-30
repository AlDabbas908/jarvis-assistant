"""Which program is meant by "OBS": looked up in the official lists, never on a web page.

On Windows that is the list winget itself goes by, kept by Microsoft, and then the Microsoft Store. On a Mac it is Homebrew's list of apps. The whole list is
fetched and looked through here, so nobody is told what the user is after. Only a name winget's list doesn't have is asked of the Store.

A list only says which names there are. The file itself is fetched and checked by winget or Homebrew (app_installer.py), from their own copy of the list.
"""
from __future__ import annotations

import json
import re
import sqlite3
import threading
import time
import urllib.request
import zipfile
from contextlib import closing
from dataclasses import dataclass, replace
from pathlib import Path

from . import slow_internet
from .actions.pc import ActionError
from .mac import IS_MAC

WINGET = "https://cdn.winget.microsoft.com/cache/source2.msix"
STORE = "https://storeedgefd.dsx.mp.microsoft.com/v9.0/manifestSearch"
BREW = "https://formulae.brew.sh/api/cask.json"
FRESH = 24 * 3600
MOST_BYTES = 200_000_000
WAIT = 60
STORE_ID = re.compile(r"9[A-Z0-9]{11}|XP[A-Z0-9]{12}")
_ID = {"winget": re.compile(r"[A-Za-z0-9][\w+\-]*(?:\.[\w+\-]+)+"), "msstore": STORE_ID, "brew": re.compile(r"[a-z0-9][a-z0-9@.+_\-]*")}
# Said one way and listed another.
ALIASES = {"obs": "obs studio", "vs code": "microsoft visual studio code", "visual studio code": "microsoft visual studio code", "code": "microsoft visual studio code", "chrome": "google chrome", "edge": "microsoft edge",
           "epic games": "epic games launcher", "epic": "epic games launcher", "zoom": "zoom workplace", "teams": "microsoft teams", "ms teams": "microsoft teams", "vlc player": "vlc media player", "seven zip": "7 zip",
           "vlc": "vlc media player", "whats app": "whatsapp", "g hub": "logitech g hub", "afterburner": "msi afterburner", "telegram": "telegram desktop", "paint dot net": "paint.net", "paint net": "paint.net"}
_MAC_ALIASES = {"zoom workplace": "zoom", "obs studio": "obs", "telegram desktop": "telegram", "epic games launcher": "epic games launcher"}
# Versions of a program that nobody means who doesn't say so.
_ODD = re.compile(r"\b(?:beta|alpha|nightly|canary|insiders?|preview|dev|developer|edition|ptb|legacy|lts|esr|arm64|x86|msix|portable|rc|experimental|unstable|snapshot|test)\b", re.I)


@dataclass(frozen=True)
class App:
    id: str               # "" when neither list has it, so it can't be installed from here
    source: str           # "winget", "msstore" or "brew"
    name: str = ""
    version: str = ""     # the one in the list, or for app_installer.installed() the one that is here
    publisher: str = ""
    password: bool = False  # on a Mac: its setup asks for the administrator's password

    @property
    def where(self) -> str:
        return {"winget": "Microsoft's app list", "msstore": "the Microsoft Store", "brew": "Homebrew"}.get(self.source, "")


def valid(app: App) -> bool:
    """Whether it is written like something from a list. What is handed to a program as an argument is never anything else."""
    return bool(app.source in _ID and _ID[app.source].fullmatch(app.id))


def norm(name: str) -> str:
    return re.sub(r"[^\w+#]|_", "", re.sub(r"\([^)]*\)", "", name.casefold()))


def _words(name: str) -> list[str]:
    return re.findall(r"[\w+#]+", name.casefold())


def _publisher(id: str) -> str:
    """ "BlenderFoundation.Blender" -> "Blender Foundation"."""
    return re.sub(r"(?<=[a-z])(?=[A-Z])", " ", id.split(".")[0])


def _fetch(url: str, to: Path):
    """The whole file or none of it."""
    part = to.with_name(to.name + ".part")
    to.parent.mkdir(parents=True, exist_ok=True)
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "Jarvis-voice/1.0"}), timeout=WAIT) as r, part.open("wb") as f:
            got = 0
            while piece := r.read(1 << 20):
                got += len(piece)
                if got > MOST_BYTES:
                    raise ValueError("far too big")
                f.write(piece)
        part.replace(to)
    finally:
        part.unlink(missing_ok=True)


def _ask_store(name: str) -> list[dict]:
    body = json.dumps({"MaximumResults": 10, "Query": {"KeyWord": name, "MatchType": "Substring"}}).encode()
    ask = urllib.request.Request(STORE, data=body, headers={"Content-Type": "application/json", "User-Agent": "Jarvis-voice/1.0"})
    return json.loads(slow_internet.fetch(ask, 15, 2_000_000, query=True)).get("Data") or []


class Catalogue:
    def __init__(self, folder: Path, mac: bool = IS_MAC, fetch=_fetch, store=_ask_store, now=time.time):
        self.mac, self.fetch, self.store, self.now = mac, fetch, store, now
        self.file = Path(folder) / ("homebrew.json" if mac else "winget.db")
        self._lock = threading.RLock()
        self._rows: list[tuple[App, str]] = []  # (app, the short name it goes by in the list, or on a Mac its .app)
        self._read_at = 0.0
        self._tried = float("-inf")

    # ---------- the list ----------
    def rows(self) -> list[tuple[App, str]]:
        """The whole list, a day old at most. An older one does when there is no internet."""
        with self._lock:
            try:
                age = self.now() - self.file.stat().st_mtime
            except OSError:
                age = None
            if (age is None or not 0 <= age < FRESH) and self.now() - self._tried > 60:
                self._tried = self.now()
                try:
                    self._update()
                    age, self._rows = 0, []
                except (OSError, ValueError, KeyError, TypeError, sqlite3.Error, zipfile.BadZipFile):
                    pass  # with the older one, if there is one
            if not self._rows and age is not None:
                try:
                    self._rows = self._read(self.file)
                except (OSError, ValueError, KeyError, TypeError, sqlite3.Error):
                    self.file.unlink(missing_ok=True)
            if not self._rows:
                raise ActionError("I couldn't get the list of apps just now. Check the internet and ask me again.")
            return self._rows

    def _update(self):
        self.file.parent.mkdir(parents=True, exist_ok=True)
        fetched, new = self.file.with_name("fetched.tmp"), self.file.with_name("new.tmp")
        try:
            self.fetch(BREW if self.mac else WINGET, fetched)
            if self.mac:
                new.write_text(json.dumps([_cask(c) for c in json.loads(fetched.read_text(encoding="utf-8")) if not c.get("disabled")], ensure_ascii=False), encoding="utf-8")
            else:
                with zipfile.ZipFile(fetched) as z:
                    if z.getinfo("Public/index.db").file_size > MOST_BYTES:
                        raise ValueError("far too big")
                    new.write_bytes(z.read("Public/index.db"))
            if not self._read(new):
                raise ValueError("nothing in it")
            new.replace(self.file)
        finally:
            fetched.unlink(missing_ok=True)
            new.unlink(missing_ok=True)

    def _read(self, file: Path) -> list[tuple[App, str]]:
        if self.mac:
            return [(App(c["id"], "brew", c["name"], c["version"], "", c["password"]), c["app"]) for c in json.loads(file.read_text(encoding="utf-8"))]
        with closing(sqlite3.connect(file)) as d:
            return [(App(i, "winget", n, v or "", _publisher(i)), m or "") for i, n, m, v in d.execute("select id, name, moniker, latest_version from packages")]

    def by_id(self) -> dict[str, App]:
        return {a.id: a for a, _ in self.rows()}

    def by_bundle(self) -> dict[str, App]:
        """On a Mac: "OBS.app" -> its entry, the ordinary one where several share it."""
        found: dict[str, App] = {}
        for app, bundle in sorted(self.rows(), key=lambda r: ("@" in r[0].id, len(r[0].id))):
            if bundle:
                found.setdefault(bundle.casefold(), app)
        return found

    # ---------- a name someone said ----------
    def find(self, said: str) -> list[App]:
        """The app of that name. Several when different makers have one called that, none when no list has it."""
        said = " ".join(said.split())
        for name in dict.fromkeys((ALIASES.get(said.casefold(), said), said)):
            if found := self._called(_MAC_ALIASES.get(name, name) if self.mac else name):
                return found
        return [] if self.mac else self._in_store(ALIASES.get(said.casefold(), said))

    def _called(self, said: str) -> list[App]:
        want, odd = norm(said), bool(_ODD.search(said))
        if not want:
            return []
        scored = []
        for app, short in self.rows():
            named = norm(app.name) == want
            brief = norm(app.id if self.mac else short) == want
            if not (named or brief):
                continue
            whole = app.name if self.mac else f"{app.name} {app.id.replace('.', ' ')}"
            strange = bool(_ODD.search(whole)) and not odd or self.mac and "@" in app.id and not odd
            scored.append(((strange, -(named + brief), "(" in app.name, app.id.count("."), len(app.id)), app))
        scored.sort(key=lambda s: (s[0], s[1].id))
        best = [a for s, a in scored if s[:2] == scored[0][0][:2]]
        if not self.mac:  # a short name of its own doesn't put one before another maker's of the same name
            best += [a for s, a in scored if a not in best and s[0] == scored[0][0][0] and norm(a.name) == norm(best[0].name)]
        if self.mac:
            return best[:1]
        makers: dict[str, App] = {}  # one for each maker: Git.Git, and Microsoft.Git beside it
        for a in best:
            makers.setdefault(a.publisher.casefold(), a)
        return list(makers.values())[:3]

    def _in_store(self, said: str) -> list[App]:
        """One of exactly that name. The Store is full of others that only look like it."""
        try:
            there = self.store(said)
            found = [App(str(d["PackageIdentifier"]), "msstore", str(d["PackageName"]), "", str(d.get("Publisher") or "")) for d in there if _words(str(d["PackageName"])) and "".join(_words(str(d["PackageName"]))) == norm(said)]
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            return []
        return [a for a in found if valid(a)][:3]

    def like(self, said: str) -> list[App]:
        """Up to three with every word of it in their name, the shortest first. Never taken without asking: one of them needn't be what was meant."""
        want = _words(said)
        if not want or len("".join(want)) < 3:
            return []
        found = [a for a, _ in self.rows() if set(want) <= set(_words(a.name)) and (_ODD.search(said) or not _ODD.search(a.name))]
        found.sort(key=lambda a: (len(_words(a.name)), "(" in a.name, len(a.id), a.id))
        one_each: dict[str, App] = {}
        for a in found:
            one_each.setdefault(norm(a.name), a)
        return list(one_each.values())[:3]


def _cask(c: dict) -> dict:
    kinds = [k for a in c.get("artifacts") or [] for k in a]
    bundle = next((x for a in c.get("artifacts") or [] for x in a.get("app") or [] if isinstance(x, str) and x.endswith(".app")), "")
    return {"id": c["token"], "name": (c.get("name") or [c["token"]])[0], "version": str(c.get("version") or "").split(",")[0], "app": bundle.rsplit("/", 1)[-1],
            "password": "pkg" in kinds or "installer" in kinds}


def as_installed(app: App, version: str) -> App:
    return replace(app, version=version)
