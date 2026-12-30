"""A Codex of Jarvis's own, for the longer jobs on ChatGPT (codex_worker.py).

Those need Codex 0.179 or newer. The one on the computer may be older, and it is the user's: other things of theirs may count on it staying
as it is, so it isn't updated here. Instead the same program is fetched once into Jarvis's own folder and used for those jobs only.

- It comes from where `npm install -g @openai/codex` gets it, and must be what the registry says it is (sha512), or nothing of it is kept.
- It signs in with what is there already (~/.codex), so there is nothing for the user to do.
- 160 MB to fetch, about 500 on the disk. The one before goes once a newer one is there.
"""
from __future__ import annotations

import base64
import hashlib
import http.client
import json
import platform
import re
import shutil
import sys
import tarfile
import tempfile
import threading
import time
import urllib.request
from pathlib import Path

REGISTRY = "https://registry.npmjs.org/@openai/codex/"
MOST, ROOM = 400_000_000, 1_500_000_000  # bytes: the most that is fetched, and what has to be free on the disk
AGAIN = 6 * 3600                         # seconds until it is tried again after it couldn't be fetched
_LEAVE_OUT = re.compile(r"/voice/")      # its own microphone part, which nothing here uses


class NotFetched(RuntimeError):
    """Why there is no Codex of his own, to say."""


def kind_of_computer() -> str:
    system = {"win32": "win32", "darwin": "darwin"}.get(sys.platform, "linux")
    return f"{system}-{'arm64' if platform.machine().lower() in ('arm64', 'aarch64') else 'x64'}"


def _read(address: str) -> dict:
    with urllib.request.urlopen(address, timeout=30) as r:
        return json.loads(r.read(5_000_000))


def _program(home: Path) -> Path | None:
    path = home / "bin" / ("codex.exe" if sys.platform == "win32" else "codex")
    try:
        if any(p.is_symlink() or p.is_junction() for p in (home, path.parent, path)):
            return None
        if path.is_file() and path.stat().st_size:
            return path
    except OSError:
        pass
    return None


class OwnCodex:
    def __init__(self, folder: Path, read=_read, open_=urllib.request.urlopen):
        self.folder, self._get, self._open = Path(folder), read, open_
        self._one = threading.Lock()
        self._came = False  # whether all of it was fetched, so that trying again at once would only fetch it again
        self._failed: tuple[float, str] | None = None  # (when, why)

    def there(self) -> str:
        """The program, or "" while there is none."""
        found = [p for home in self.folder.glob("*") if re.fullmatch(r"\d+(?:\.\d+)*", home.name) and (p := _program(home))]
        return str(max(found, key=lambda p: [int(n) for n in p.parent.parent.name.split(".")])) if found else ""

    def fetch(self) -> str:
        """The newest one, fetched if it isn't there yet. Raises NotFetched."""
        with self._one:
            if self._failed and time.monotonic() - self._failed[0] < AGAIN:
                raise NotFetched(self._failed[1])
            self._came = False
            try:
                got = self._fetch()
            except NotFetched as e:
                self._failed = time.monotonic(), str(e)
                raise
            except (OSError, ValueError, KeyError, TypeError, tarfile.TarError, http.client.HTTPException) as e:  # no connection, or not what was expected
                if self._came:
                    self._failed = time.monotonic(), f"I couldn't put a newer one in place: {e.__class__.__name__}."
                raise NotFetched(f"I couldn't get a newer one: {e.__class__.__name__}.") from e
            self._failed = None
            return got

    def _fetch(self) -> str:
        version = str(self._get(REGISTRY + "latest")["version"])
        if not re.fullmatch(r"\d+(?:\.\d+)*", version):
            raise NotFetched("I couldn't tell which one is the newest.")
        home = self.folder / version
        if home.is_dir() and Path(self.there() or ".").is_relative_to(home):
            return self.there()
        dist = self._get(f"{REGISTRY}{version}-{kind_of_computer()}")["dist"]
        address, right = str(dist["tarball"]), re.match(r"sha512-([\w+/=]+)", str(dist["integrity"]))
        if not address.startswith(REGISTRY) or not right:
            raise NotFetched("What I was offered wasn't it.")
        self.folder.mkdir(parents=True, exist_ok=True)
        if shutil.disk_usage(self.folder).free < ROOM:
            raise NotFetched("There isn't enough room on the disk for a newer one.")
        print(f"[errand] getting Codex {version} for the jobs on ChatGPT")
        with tempfile.TemporaryDirectory(dir=self.folder, prefix="new ", ignore_cleanup_errors=True) as at:
            packed, size, sums = Path(at) / "codex.tgz", 0, hashlib.sha512()
            with self._open(address, timeout=60) as r, packed.open("wb") as out:
                while piece := r.read(1 << 20):
                    size += len(piece)
                    if size > MOST:
                        raise NotFetched("What I was offered wasn't it.")
                    sums.update(piece)
                    out.write(piece)
            self._came = True
            if base64.b64encode(sums.digest()).decode() != right[1]:
                raise NotFetched("What came wasn't what OpenAI put there, so I threw it away.")
            with tarfile.open(packed) as t:
                for m in t:
                    m.name = re.sub(r"^package/", "", m.name)
                    if m.isfile() and m.name.startswith("vendor/") and not _LEAVE_OUT.search(m.name):
                        t.extract(m, Path(at) / "out", filter="data")
            whole = next((p for p in (Path(at) / "out" / "vendor").iterdir() if _program(p)), None)
            if whole is None:
                raise NotFetched("What came wasn't it.")
            shutil.rmtree(home, ignore_errors=True)  # something is there without the program, as a virus scanner may leave it
            for wait in (0, 1, 3, 10):  # Windows looks through a new program before it lets go of it
                time.sleep(wait)
                try:
                    whole.replace(home)
                    break
                except OSError:
                    if wait == 10:
                        raise
        for old in self.folder.iterdir():
            if old.is_dir() and old != home and re.fullmatch(r"\d+(?:\.\d+)*", old.name):
                shutil.rmtree(old, ignore_errors=True)  # one that is at work on Windows stays until the next time
        return self.there()
