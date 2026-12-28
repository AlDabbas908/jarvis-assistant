"""What a Minecraft server is made of (game_server.py): the server and its Java from Mojang, its settings, who is on its list, the world and copies of it.

- The server comes from Mojang's own list of versions, and Java from the list their launcher uses. Each file is checked against the sum given there, which
  goes back to the first list, so nothing from anywhere else is ever run.
- Versions before OLDEST aren't hosted: they have a known hole (Log4Shell) that let a player run programs on the host's computer.
- LOCKED is written again before every start, whatever was changed in the file: it only listens to this computer itself, only takes real Minecraft
  accounts, and only those on the list. The rest of server.properties is the user's own.

In workspace/minecraft: java/, versions/, server/ (with the world) and backups/.
"""
from __future__ import annotations

import hashlib
import json
import os
import platform
import re
import shutil
import sys
import tempfile
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path, PurePosixPath

VERSIONS = "https://piston-meta.mojang.com/mc/game/version_manifest_v2.json"
JAVAS = "https://piston-meta.mojang.com/v1/products/java-runtime/2ec0cc96c44e5a76b9c8b7c39df7210883d12871/all.json"
PEOPLE = "https://api.minecraftservices.com/minecraft/profile/lookup/name/"
EULA = "https://www.minecraft.net/eula"
HOSTS = ("piston-meta.mojang.com", "piston-data.mojang.com", "api.minecraftservices.com")
OLDEST = (1, 18, 2)
VERSION = re.compile(r"\d{1,2}(?:\.\d{1,2}){1,2}")
NAME = re.compile(r"[A-Za-z0-9_]{3,16}")
PORT = 25565
KEEP = 10                  # copies of the world
SPARE = 1 << 30            # bytes that stay free on the disk
LARGEST = 400 << 20        # of one file, whatever a list says
WORLD = "world"
MARK = "%Y-%m-%d %H-%M-%S"
LOCKED = {"server-ip": "127.0.0.1", "online-mode": "true", "white-list": "true", "enforce-whitelist": "true", "enable-rcon": "false", "enable-query": "false",
          "management-server-enabled": "false", "enable-jmx-monitoring": "false", "hide-online-players": "true", "accepts-transfers": "false", "level-name": WORLD}
FIRST = {"motd": "A server by Jarvis", "max-players": "10", "difficulty": "normal"}


def _publish(new: Path, to: Path):
    """Give a finished copy its name, without ever replacing another one: FileExistsError if there is one."""
    try:
        os.link(new, to)
    except FileExistsError:
        raise
    except OSError:  # an exFAT disk and some network drives know no links
        with open(new, "rb") as got, open(to, "xb") as out:
            try:
                shutil.copyfileobj(got, out, 1 << 20)
            except BaseException:
                out.close()
                to.unlink(missing_ok=True)  # half a copy mustn't look like one
                raise


class Trouble(Exception):
    """Speakable: why it can't be done."""


@dataclass(frozen=True)
class Version:
    id: str
    java: str          # which of Mojang's Javas it runs on
    url: str
    sha1: str
    size: int


@dataclass(frozen=True)
class Player:
    name: str
    uuid: str          # 32 hex digits


def key(version: str) -> tuple[int, ...]:
    return tuple(int(n) for n in version.split("."))


def _get(url: str, sha1: str = "", size: int = 0, most: int = 20 << 20, wait: float = 30) -> bytes:
    where = urllib.parse.urlsplit(url)
    if where.scheme != "https" or where.hostname not in HOSTS:
        raise Trouble("Mojang's list points somewhere else than to Mojang, so I've left it")
    most = min(size or most, LARGEST)
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "jarvis-voice"}), timeout=wait) as r:
            data = r.read(most + 1)
    except urllib.error.HTTPError:
        raise
    except OSError as e:
        raise Trouble("I can't reach Mojang just now") from e
    if len(data) > most or sha1 and hashlib.sha1(data).hexdigest() != sha1:
        raise Trouble("What came from Mojang isn't what their list says, so I've left it")
    return data


def _json(url: str, sha1: str = "") -> dict:
    try:
        got = json.loads(_get(url, sha1))
    except (ValueError, urllib.error.HTTPError) as e:
        raise Trouble("Mojang's list of versions can't be read just now") from e
    return got


def _system() -> str:
    arm = platform.machine().lower() in ("arm64", "aarch64")
    return ("windows-arm64" if arm else "windows-x64") if sys.platform == "win32" else ("mac-os-arm64" if arm else "mac-os") if sys.platform == "darwin" else "linux"


def player(name: str) -> Player | None:
    """The Minecraft account of that name, or None if there is none. Raises Trouble if Mojang can't be asked."""
    if not NAME.fullmatch(name):
        return None
    try:
        d = json.loads(_get(PEOPLE + name, most=10_000, wait=8))
    except urllib.error.HTTPError as e:
        if e.code in (204, 404):
            return None
        raise Trouble("Mojang won't tell me about Minecraft names just now") from e
    except ValueError:
        return None
    return Player(d["name"], d["id"]) if isinstance(d, dict) and NAME.fullmatch(str(d.get("name"))) and re.fullmatch(r"[0-9a-f]{32}", str(d.get("id"))) else None


def launcher_folder() -> Path:
    if sys.platform == "win32":
        return Path(os.environ.get("APPDATA") or Path.home()) / ".minecraft"
    return Path.home() / "Library/Application Support/minecraft" if sys.platform == "darwin" else Path.home() / ".minecraft"


def own_name(folder: Path | None = None) -> str:
    """The name the user plays under, from Minecraft's launcher on this computer, or "". Nothing but the name is taken from its file."""
    for file in ("launcher_accounts_microsoft_store.json", "launcher_accounts.json"):
        try:
            d = json.loads(((folder or launcher_folder()) / file).read_text(encoding="utf-8"))
            name = d["accounts"][d["activeAccountLocalId"]]["minecraftProfile"]["name"]
        except (OSError, ValueError, KeyError, TypeError):
            continue
        if isinstance(name, str) and NAME.fullmatch(name):
            return name
    return ""


class Files:
    def __init__(self, folder: Path, now=datetime.now):
        self.folder, self.now = folder, now
        self.server, self.backups = folder / "server", folder / "backups"

    # ---------- the server and its Java ----------
    def version(self, wanted: str = "") -> Version:
        """That version, or the newest one that isn't a try-out."""
        listed = _json(VERSIONS)
        wanted = wanted or str(listed.get("latest", {}).get("release"))
        if not VERSION.fullmatch(wanted):
            raise Trouble("I can't tell which version of Minecraft is the newest")
        if key(wanted) < OLDEST:
            raise Trouble(f"Minecraft {wanted} has a hole that lets a player take over the computer it is hosted on, so I won't host anything older than {'.'.join(map(str, OLDEST))}")
        entry = next((v for v in listed.get("versions", ()) if v.get("id") == wanted and v.get("type") == "release"), None)
        if not entry:
            raise Trouble(f"There is no Minecraft {wanted}")
        try:
            d = _json(entry["url"], entry["sha1"])
            jar = d["downloads"]["server"]
            return Version(wanted, d["javaVersion"]["component"], jar["url"], jar["sha1"], int(jar["size"]))
        except (KeyError, TypeError, ValueError) as e:
            raise Trouble(f"Mojang has no server for Minecraft {wanted}") from e

    def fetch(self, v: Version, at=lambda part: None, stopped=lambda: False) -> tuple[Path, Path]:
        """(java, the server) for it, brought here if they aren't yet. at(part) says how far, from 0 to 1."""
        jar = self.folder / "versions" / v.id / "server.jar"
        if not (jar.is_file() and hashlib.sha1(jar.read_bytes()).hexdigest() == v.sha1):
            self._room(v.size)
            data = _get(v.url, v.sha1, v.size)
            jar.parent.mkdir(parents=True, exist_ok=True)
            new = jar.with_suffix(".new")
            new.write_bytes(data)
            new.replace(jar)
        at(.3)
        return self._java(v.java, lambda part: at(.3 + .7 * part), stopped), jar

    def _java(self, component: str, at, stopped) -> Path:
        try:
            listed = _json(JAVAS)[_system()][component][0]
            name, manifest = str(listed["version"]["name"]), listed["manifest"]
        except (KeyError, IndexError, TypeError) as e:
            raise Trouble("Mojang has no Java for this kind of computer") from e
        if not re.fullmatch(r"[\w.+-]{1,60}", component) or not re.fullmatch(r"[\w.+-]{1,60}", name) or ".." in component + name:
            raise Trouble("Mojang's list of Javas can't be read just now")
        there = self.folder / "java" / f"{component}-{name}"
        exe = there / ("bin/java.exe" if sys.platform == "win32" else "jre.bundle/Contents/Home/bin/java" if sys.platform == "darwin" else "bin/java")
        if exe.is_file():  # it is only put there whole
            return exe
        files = _json(manifest["url"], manifest["sha1"]).get("files", {})
        for path in files:
            p = PurePosixPath(path)
            if p.is_absolute() or ".." in p.parts or "\\" in path or ":" in path:
                raise Trouble("Mojang's list of Java's files can't be right, so I've left it")
        wanted = [(p, f) for p, f in files.items() if f.get("type") == "file"]
        whole = sum(f["downloads"]["raw"]["size"] for _, f in wanted) or 1
        self._room(whole)
        there.parent.mkdir(parents=True, exist_ok=True)
        done = 0
        with tempfile.TemporaryDirectory(dir=there.parent, prefix=".new-") as part:
            root = Path(part) / "java"

            def one(path: str, f: dict) -> int:
                if stopped():
                    raise Trouble("I've stopped")
                raw, to = f["downloads"]["raw"], root / path
                to.parent.mkdir(parents=True, exist_ok=True)
                to.write_bytes(_get(raw["url"], raw["sha1"], raw["size"]) if raw["size"] else b"")
                if f.get("executable"):
                    to.chmod(0o755)
                return raw["size"]

            with ThreadPoolExecutor(8) as pool:
                for size in pool.map(lambda x: one(*x), wanted):
                    done += size
                    at(done / whole)
            for path, f in files.items():  # links are only to licences, but a Mac wants its bundle whole
                if f.get("type") == "link" and sys.platform != "win32":
                    to = root / path
                    to.parent.mkdir(parents=True, exist_ok=True)
                    if not (to.parent / str(f["target"])).resolve().is_relative_to(root.resolve()):
                        raise Trouble("Mojang's list of Java's files can't be right, so I've left it")
                    to.symlink_to(f["target"])
            root.replace(there)
        return exe

    def _room(self, size: int):
        self.folder.mkdir(parents=True, exist_ok=True)
        if shutil.disk_usage(self.folder).free < size + SPARE:
            raise Trouble("There isn't enough room on the disk for it")

    def tidy(self, v: Version, java: Path):
        """What another version ran on isn't needed any more, and can be brought again."""
        for kind, mine in (("versions", v.id), ("java", java.relative_to(self.folder / "java").parts[0])):
            for old in (self.folder / kind).glob("*"):
                if old.name != mine:
                    shutil.rmtree(old, ignore_errors=True)

    # ---------- how it is set ----------
    def settings(self) -> dict[str, str]:
        try:
            lines = (self.server / "server.properties").read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            return {}
        return {k.strip(): v for k, eq, v in (line.partition("=") for line in lines if not line.lstrip().startswith(("#", "!"))) if eq}

    def prepare(self, port: int, agreed: bool):
        """Everything as it must be before a start. agreed: the user has accepted Minecraft's licence themselves."""
        if not agreed:
            raise Trouble("Minecraft's licence hasn't been accepted")
        self.server.mkdir(parents=True, exist_ok=True)
        had = self.settings()
        # A name can be written with escapes that Java undoes ("online\-mode"), and the last one counts, so whatever isn't plain is left out.
        now = {**FIRST, **{k: v for k, v in had.items() if re.fullmatch(r"[a-z0-9.-]+", k)}, **LOCKED, "server-port": str(port)}
        self._put("server.properties", "".join(f"{k}={v}\n" for k, v in now.items() if not v.endswith("\\")))
        self._put("eula.txt", "eula=true\n")

    def allow(self, players: list[Player], owner: Player | None = None):
        """Who may be on it, and nobody else."""
        dashed = lambda u: f"{u[:8]}-{u[8:12]}-{u[12:16]}-{u[16:20]}-{u[20:]}"  # noqa: E731
        everyone = {p.uuid: p for p in [*([owner] if owner else []), *players]}
        self.server.mkdir(parents=True, exist_ok=True)
        self._put("whitelist.json", json.dumps([{"uuid": dashed(p.uuid), "name": p.name} for p in everyone.values()]))
        self._put("ops.json", json.dumps([{"uuid": dashed(owner.uuid), "name": owner.name, "level": 4, "bypassesPlayerLimit": True}] if owner else []))

    def _put(self, name: str, text: str):
        new = self.server / (name + ".new")
        new.write_text(text, encoding="utf-8")
        new.replace(self.server / name)

    # ---------- the world, and copies of it ----------
    def has_world(self) -> bool:
        return (self.server / WORLD).is_dir()

    def copies(self) -> list[tuple[datetime, Path]]:
        """Newest first."""
        found = []
        for p in self.backups.glob("*.zip"):
            if p.is_symlink() or not re.fullmatch(rf"(?:\.\d{{6}})?(?: Minecraft {VERSION.pattern})?", p.stem[19:]):
                continue
            try:
                found.append((datetime.strptime(p.stem[:19], MARK), p))
            except ValueError:
                continue
        return sorted(found, reverse=True)

    def back_up(self, version: str = "", *, restoring: Path | None = None) -> Path:
        """A copy of the world. A server that is running must have saved it and be holding still."""
        world = self.server / WORLD
        files = [p for p in world.rglob("*") if p.is_file() and not p.is_symlink() and p.name != "session.lock"]
        if not files:
            raise Trouble("There's no world to copy yet")
        self._room(sum(p.stat().st_size for p in files))
        self.backups.mkdir(parents=True, exist_ok=True)
        stamp = self.now().strftime(MARK)
        if version and not VERSION.fullmatch(version):
            raise Trouble("Unknown world version")
        suffix = f" Minecraft {version}.zip" if version else ".zip"
        with tempfile.TemporaryDirectory(dir=self.backups) as scratch:
            new = Path(scratch) / "world.zip"
            with zipfile.ZipFile(new, "w", zipfile.ZIP_DEFLATED, compresslevel=1) as z:
                for p in files:
                    z.write(p, p.relative_to(self.server).as_posix())
            for n in range(1_000_000):
                to = self.backups / (stamp + (f".{n:06d}" if n else "") + suffix)
                try:
                    _publish(new, to)
                    break
                except FileExistsError:
                    continue
            else:
                raise Trouble("Too many copies at that time")
        for _, old in self.copies()[KEEP:]:
            if old != restoring:  # the safety copy mustn't evict the one about to be restored
                old.unlink(missing_ok=True)
        return to

    def restore(self, copy: Path) -> str:
        """Put that copy in the world's place. The version of Minecraft it was made with, or ""."""
        with tempfile.TemporaryDirectory(dir=self.folder, prefix=".new-") as part:
            with zipfile.ZipFile(copy) as z:
                self._room(sum(i.file_size for i in z.infolist()))
                z.extractall(part)  # which leaves out ".." and drives
            new, world, aside = Path(part) / WORLD, self.server / WORLD, Path(part) / "was"
            if not new.is_dir():
                raise Trouble("That copy has no world in it")
            if world.exists():
                world.replace(aside)
            try:
                new.replace(world)
            except OSError:
                if aside.exists():
                    aside.replace(world)
                raise
        m = re.search(r" Minecraft ([\d.]+)$", copy.stem)
        return m[1] if m else ""
