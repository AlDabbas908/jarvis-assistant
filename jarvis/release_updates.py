"""Updates for a copy of Jarvis put in place by the installer: "update yourself", and all the rest that updates.py knows.

It takes finished releases from the repository it came from, and nothing else: GitHub's "latest release" is never a draft,
a trial version or whatever is on main. A release is one zip file (installer/build.py). GitHub says what its hash
must be, and its own release.json says so for every file in it. No git and no sign-in are needed.

As with git, he works out here what an update brings and then closes, supervisor.py swaps the files and starts him again, and
a version that doesn't work is undone. Settings changed by hand in config.yaml move to settings.yaml first. Nothing of the
user's is touched: only files listed in a release.json are ever written or deleted.
"""
from __future__ import annotations

import hashlib
import json
import platform
import re
import shutil
import sys
import time
import urllib.error
import urllib.request
import zipfile
from datetime import datetime
from importlib import metadata
from pathlib import Path

from . import release, supervisor
from .supervisor import read, write
from .updates import Newer, Trouble, Updates

LATEST = "https://api.github.com/repos/{}/releases/latest"
FILES = "jarvis-app.zip"
LARGEST = 200 * 1024 * 1024  # far more than he is
REACHED = ("https://github.com/", "https://api.github.com/")


def _get(url: str, limit: int = LARGEST) -> bytes:
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "Jarvis"}), timeout=60) as r:
        got = r.read(limit + 1)
    if len(got) > limit:
        raise OSError("the file is far too large")
    return got


class ReleaseUpdates(Updates):
    def __init__(self, *args, get=_get, **kw):
        super().__init__(*args, **kw)
        self.get = get
        self.versions = self.dir / "versions"

    # ---------- GitHub ----------
    def _here(self) -> dict:
        got = release.installed(self.root)
        if not got:
            raise Trouble(f"I can't tell which version I am, {self.user}. Running my installer again puts that right.")
        return got

    def _newest(self, repository: str) -> dict:
        try:
            got = json.loads(self.get(LATEST.format(repository)))
        except urllib.error.HTTPError as e:
            if e.code == 404:
                raise Trouble(f"I can't find any releases of me, {self.user}, so there's nothing to update to.") from None
            raise Trouble(f"GitHub won't tell me just now, {self.user}. Try me again in an hour.") from None
        except (OSError, ValueError) as e:
            print(f"[updates] GitHub couldn't be reached: {e}")
            raise Trouble(f"I can't reach GitHub just now, {self.user}, so I can't tell.") from None
        if not isinstance(got, dict) or got.get("draft") or got.get("prerelease") or not release.number(got.get("tag_name")):
            raise Trouble(f"The newest release isn't one I can use, {self.user}, so I've left things as they are.")
        return got

    # ---------- answering ----------
    def _forward(self, go: bool) -> tuple[str, str]:
        here = self._here()
        newest = self._newest(here["repository"])
        version = newest["tag_name"].lstrip("v")
        if release.number(version) <= release.number(here["version"]):
            return f"I'm up to date, {self.user}. This is version {here['version']}.", ""
        changes = _changes(newest.get("body"))
        self.card = self._changes_card(changes)
        if read(self.dir / "state.json").get("bad") == version and not go:
            return (f"There's a newer version, {self.user}, but it's the one that wouldn't start here. I'd wait for the next. "
                    "Say \"update yourself\" to try it again."), ""
        self._can_restart()
        says = self._in_words(version, changes)
        if not go:
            return f"There is, {self.user}: version {version}. {says} Shall I update? I'd be gone for a minute or so.", "update"
        self._fetch_release(newest, version, here["repository"])
        self.job = {**self._swap("update", here["version"], version), "says": says, "card": self.card}
        return f"Updating now, {self.user}, to version {version}. I'll be back in a minute or so.", ""

    def _newer(self) -> Newer | None:
        here = self._here()
        newest = self._newest(here["repository"])
        version = newest["tag_name"].lstrip("v")
        if release.number(version) <= release.number(here["version"]):
            return None
        return Newer(version, f"version {version}", _changes(newest.get("body")))

    def _back(self, go: bool) -> tuple[str, str]:
        here = self._here()["version"]
        state = read(self.dir / "state.json")
        versions = state.get("versions") or []
        if state.get("step") == "trying":  # only just updated: the supervisor is still watching how it goes
            job = state.get("job") or {}
            versions = versions[:-1] if job.get("do") == "back" else versions if job.get("do") in supervisor.FIXES else [*versions, job]
        before = str(versions[-1].get("from")) if versions else ""
        if not release.number(before) or before == here or not release.whole(self.versions / before):
            return f"I don't have an earlier version to go back to, {self.user}. I keep one each time I update myself.", ""
        self._can_restart()
        if not go:
            return f"I can go back to version {before}, {self.user}. Shall I? I'd be gone for a minute or so.", "back"
        self.job = {**self._swap("back", here, before, versions[-1]), "says": f"This is version {before}."}
        return f"Going back to version {before}, {self.user}. I'll be a minute or so.", ""

    def _whats_new(self) -> str:
        here = self._here()["version"]
        news = read(self.dir / "last.json")
        if news.get("to") == here and news.get("says"):
            self.card = news.get("card")
            return f"I'm on version {here}, {self.user}. {news['says']}"
        return f"I'm on version {here}, {self.user}, the one you installed."

    # ---------- getting ready ----------
    def _fetch_release(self, newest: dict, version: str, repository: str):
        """Download a version, check it, and unpack it into versions, ready for the supervisor."""
        to = self.versions / version
        asset = next((a for a in newest.get("assets") or [] if a.get("name") == FILES), None)
        wanted = re.fullmatch(r"sha256:([0-9a-f]{64})", str((asset or {}).get("digest") or ""))
        url = str((asset or {}).get("browser_download_url") or "")
        if not wanted or not url.startswith(REACHED):
            raise Trouble(f"The new version isn't complete on GitHub, {self.user}, so I've left things as they are.")
        try:
            got = self.get(url)
        except OSError:
            raise Trouble(f"The new version wouldn't download, {self.user}. Try me again in a bit.") from None
        if hashlib.sha256(got).hexdigest() != wanted[1]:
            raise Trouble(f"The new version didn't arrive as it should have, {self.user}, so I haven't touched it.")
        shutil.rmtree(to, ignore_errors=True)
        to.mkdir(parents=True)
        packed = to.parent / f"{version}.zip"
        packed.write_bytes(got)
        try:
            with zipfile.ZipFile(packed) as z:
                for i in z.infolist():
                    if i.is_dir():
                        continue
                    if i.filename != release.NAME and not release.safe(i.filename):
                        raise Trouble(f"The new version has a file where it shouldn't, {self.user}, so I've left it alone.")
                    (to / i.filename).parent.mkdir(parents=True, exist_ok=True)
                    (to / i.filename).write_bytes(z.read(i))
        except zipfile.BadZipFile:
            raise Trouble(f"The new version didn't unpack, {self.user}, so I've left things as they are.") from None
        finally:
            packed.unlink(missing_ok=True)
        inside = release.read(to)
        if not inside or inside["version"] != version or not release.whole(to):
            shutil.rmtree(to, ignore_errors=True)
            raise Trouble(f"The new version isn't complete, {self.user}, so I've left things as they are.")

    def _swap(self, do: str, here: str, to: str, before: dict | None = None) -> dict:
        """The job for the supervisor, once all it needs is on this computer."""
        new = self.versions / to
        # A file of the user's own, where the other version has one too: his stays, so the update can't.
        known = self._here()["files"]
        for n in release.read(new)["files"]:
            if n not in known and (self.root / n).exists() and release.hash_of(self.root / n) != release.hash_of(new / n):
                raise Trouble(f"There's a file called {n} in my folder that isn't mine, {self.user}. Move it, and I can change version.")
        state = read(self.dir / "state.json")
        needed = {here, to, *(str(v.get("from")) for v in state.get("versions") or []), str((state.get("job") or {}).get("from"))}
        for old in self.versions.glob("*"):
            if old.name not in needed:
                shutil.rmtree(old, ignore_errors=True)
        release.copy(self.root, self.versions / here)
        return {"do": do, "release": True, "from": here, "to": to, "install": wanted_packages(new) if do == "update" else [],
                "packages": (before or {}).get("replaced") or [], "lock": lock_file()}

    def can_fix(self):
        self._here()
        self._can_fix()

    def with_files(self, do: str, files: dict[str, bytes]) -> dict:
        self.can_fix()
        got = self._here()
        if odd := next((n for n in files if n not in got["files"]), None):
            raise Trouble(f"{odd} isn't one of my own files, {self.user}, so I've left it alone.")
        trying = read(self.dir / "state.json").get("job") or {}  # the last one may still be undone
        for old in [*self.versions.glob("*-was-*"), *self.versions.glob("*-with-*")]:
            if old.name not in (trying.get("from"), trying.get("to")):
                shutil.rmtree(old, ignore_errors=True)
        stamp = int(time.time())
        was, new = self.versions / f"{got['version']}-was-{stamp}", self.versions / f"{got['version']}-with-{stamp}"
        release.copy(self.root, was)
        shutil.copytree(was, new)
        for n, b in files.items():
            (new / n).write_bytes(b)
        own = release.read(new)
        write(new / release.NAME, {**own, "files": {**own["files"], **{n: release.hash_of(new / n) for n in files}}})
        return {"do": do, "release": True, "from": was.name, "to": new.name}

    def leave(self):
        """The very last thing before he closes, so nothing has been moved if he is told to wait."""
        moved = release.keep_edits(self.root)
        if moved:
            print(f"Your own settings are now in settings.yaml: {', '.join(moved)}")
        super().leave()


def _changes(body) -> list[tuple[str, str]]:
    """The lines of a release's notes that are in a list, as updates.py has the changes."""
    lines = re.findall(r"^\s*[-*]\s+(.+?)\s*$", str(body or "")[:20_000], re.M)
    return [(re.sub(r"\*\*|`", "", x)[:200], "") for x in lines]


# ---------- packages ----------
def lock_file() -> str:
    """The exact packages this computer needs."""
    if sys.platform == "win32":
        try:
            metadata.version("onnxruntime-gpu")
            return "installer/windows-nvidia.txt"
        except metadata.PackageNotFoundError:
            return "installer/windows.txt"
    return "installer/mac.txt" if platform.machine() == "arm64" else "installer/mac-intel.txt"


def wanted_packages(version: Path, have=None) -> list[str]:
    """What has to be installed for this version, as name==version."""
    try:
        text = (version / lock_file()).read_text(encoding="utf-8")
    except OSError:
        return []
    pins = re.findall(r"^([A-Za-z0-9][\w.-]*)==([\w.!+-]+)", text, re.M)
    return [f"{n}=={v}" for n, v in pins if (have or _have)(n) != v]


def _have(name: str) -> str:
    try:
        return metadata.version(name)
    except metadata.PackageNotFoundError:
        return ""


