"""Where mods come from (mods.py): Modrinth for Minecraft, Thunderstore for the many games it has, and Fabric, which loads mods into Minecraft.

- Those can be asked without an account and say who made a mod, how many use it and what it needs. Nexus and CurseForge only give files to someone in a
  browser, so from there he takes what the user downloaded, going by the address the browser left with the file (scam_files.came_from).
- He fetches only from HOSTS, however an address was come by, and a site that sends him on may only send him to one of those.
- Accounts of well-known makers have been stolen before to put something bad in a new version. That is found within days, so the newest version that has been out
  for SETTLED days is taken, and where there is none the user is told how new it is.
"""
from __future__ import annotations

import hashlib
import json
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path

from . import slow_internet
from .actions.pc import ActionError
from .my_games import words

MODRINTH, THUNDER, FABRIC, STEAM = "https://api.modrinth.com/v2", "https://thunderstore.io/api", "https://meta.fabricmc.net/v2/versions/loader", "https://store.steampowered.com/api/appdetails"
HOSTS = ("api.modrinth.com", "cdn.modrinth.com", "thunderstore.io", "ccdn.thunderstore.io", "gcdn.thunderstore.io", "meta.fabricmc.net", "store.steampowered.com")
# Whose downloads he takes from the Downloads folder, by the end of the address they came from.
KNOWN = {"modrinth.com": "Modrinth", "thunderstore.io": "Thunderstore", "nexusmods.com": "Nexus Mods", "nexus-cdn.com": "Nexus Mods", "curseforge.com": "CurseForge", "forgecdn.net": "CurseForge"}
SETTLED = timedelta(days=7)
LARGEST = 1 << 30          # bytes of one mod
MOST = 40                  # mods one of them may bring along
FRESH = 24 * 3600          # seconds Thunderstore's list of games is good for
WAIT = 20

_PART = re.compile(r"[A-Za-z0-9_]{1,128}")
_NUMBER = re.compile(r"\d{1,9}\.\d{1,9}\.\d{1,9}")
_ID = re.compile(r"[A-Za-z0-9_!@$()`.+,\"\-']{1,64}")
VERSION = re.compile(r"\d{1,2}(?:\.\d{1,2}){1,2}")
NOWHERE = "I can't reach {} just now, so I've put nothing in."


@dataclass(frozen=True)
class Mod:
    site: str              # "Modrinth" or "Thunderstore"
    id: str                # Modrinth's own, or "owner-name"
    name: str
    owner: str = ""
    downloads: int = 0
    about: str = ""
    kind: str = "mod"      # or "resourcepack" or "shader", which are only looks


@dataclass(frozen=True)
class Release:
    mod: Mod
    version: str
    id: str
    url: str
    out: datetime
    size: int = 0
    sha512: str = ""       # only Modrinth gives one
    file: str = ""
    needs: tuple = ()      # Modrinth: (project, version or ""). Thunderstore: ("owner-name", at least this version)
    clashes: tuple = ()    # projects it can't be used with

    def young(self, now: datetime) -> bool:
        return now - self.out < SETTLED


@dataclass(frozen=True)
class Plan:
    """One mod with everything it needs, the needed ones first."""
    main: Release
    also: tuple = ()
    left: tuple = ()       # what it needs and is there already

    @property
    def all(self) -> tuple:
        return (*self.also, self.main)


def host_of(url: str) -> str:
    try:
        at = urllib.parse.urlsplit(url)
        return (at.hostname or "").lower().rstrip(".") if at.scheme == "https" and at.username is None and at.port in (None, 443) else ""
    except ValueError:
        return ""


def known_site(url: str) -> str:
    """Which of the mod sites this address is on, or ""."""
    host = host_of(url)
    return next((name for end, name in KNOWN.items() if host == end or host.endswith("." + end)), "")


def joined(name: str) -> str:
    return "".join(words(name))


def plain(text, most: int = 60) -> str:
    """Something a stranger wrote, as it may be said and shown."""
    return re.sub(r"\s+", " ", re.sub(r"[^\w .,:;&'’!+()/-]", " ", str(text or ""))).strip()[:most].strip()


def title(text, most: int = 60) -> str:
    """A name a stranger gave something, without the sentences that may follow it: he says it in the middle of his question."""
    return re.split(r"(?<=\w{3})[.!;](?= )", plain(text, most))[0]


class _Within(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if host_of(newurl) not in HOSTS:
            raise ActionError("That site wanted to send me somewhere else for the file, so I've left it.")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


_open = urllib.request.build_opener(_Within)


def fetch(url: str, to: Path | None = None, most: int = 30 << 20, body: bytes | None = None, stop=lambda: False) -> bytes:
    """What is at the address, or b"" when it goes into the file `to`. Raises urllib's HTTPError for a site that says no."""
    if host_of(url) not in HOSTS:
        raise ActionError("That file isn't on a mod site I trust, so I've left it.")
    ask = urllib.request.Request(url, body, {"User-Agent": "jarvis-voice", **({"Content-Type": "application/json"} if body else {})})
    if to is None:
        data = slow_internet.fetch(ask, WAIT, most + 1, opener=_open, query=True, html=True)
        if len(data) > most:
            raise ActionError("That site sent far more than it should, so I've left it.")
        return data
    with _open.open(ask, timeout=WAIT) as r:
        size = 0
        with to.open("wb") as f:
            while part := r.read(1 << 18):
                size += len(part)
                if stop():
                    raise ActionError("I've stopped, and put nothing in.")
                if size > most:
                    raise ActionError("That file is far bigger than it should be, so I've left it.")
                f.write(part)
    return b""


def _time(said) -> datetime:
    """When it came out. What can't be read counts as just now, the careful way round."""
    try:
        t = datetime.fromisoformat(str(said).replace("Z", "+00:00"))
        return t if t.tzinfo else t.replace(tzinfo=timezone.utc)
    except ValueError:
        return datetime.now(timezone.utc)


def _count(n) -> int:
    return n if isinstance(n, int) and n > 0 else 0


def settled(found: list[Release], now: datetime) -> Release | None:
    """The newest that has been out for a while, or else the one that has been out longest."""
    old = [r for r in found if not r.young(now)]
    return max(old, key=lambda r: r.out) if old else min(found, key=lambda r: r.out, default=None)


def best(said: str, found: list[Mod]) -> tuple[Mod | None, bool]:
    """(the mod that is meant, whether it is really called that). Of several with one name the one most people have: copies of a mod carry its name too."""
    q = joined(said)
    if not q:
        return None, False
    exact = [m for m in found if joined(m.name) == q or joined(m.id.split("-", 1)[-1]) == q and m.site == "Thunderstore"]
    if exact:
        return max(exact, key=lambda m: m.downloads), True
    near = [m for m in found if q in joined(m.name) or joined(m.name) in q and len(joined(m.name)) > 4]
    return (max(near, key=lambda m: m.downloads), False) if near else (None, False)


@dataclass
class Sites:
    folder: Path
    fetch: object = fetch
    now: object = field(default=lambda: datetime.now(timezone.utc))

    def __post_init__(self):
        self._games: dict | None = None
        self._lock = threading.Lock()

    def _json(self, url: str, whose: str, body: bytes | None = None, missing=None):
        try:
            return json.loads(self.fetch(url, body=body))
        except urllib.error.HTTPError as e:
            if e.code in (400, 404, 410):
                return missing
            raise ActionError(f"{whose} won't answer just now, so I've put nothing in.") from e
        except (OSError, ValueError) as e:
            raise ActionError(NOWHERE.format(whose)) from e

    # ---------- Minecraft: Modrinth ----------
    def _modrinth(self, path: str, **ask):
        query = urllib.parse.urlencode({k: json.dumps(v, separators=(",", ":")) if isinstance(v, list) else v for k, v in ask.items()})
        return self._json(f"{MODRINTH}/{path}" + (f"?{query}" if query else ""), "Modrinth")

    @staticmethod
    def _project(p: dict) -> Mod | None:
        id, kind = str(p.get("project_id") or p.get("id") or ""), str(p.get("project_type") or "")
        if not re.fullmatch(r"[A-Za-z0-9]{8}", id) or kind not in ("mod", "resourcepack", "shader"):
            return None
        return Mod("Modrinth", id, title(p.get("title")) or id, plain(p.get("author"), 40), _count(p.get("downloads")), plain(p.get("description"), 160), kind)

    def find_minecraft(self, name: str, version: str) -> list[Mod]:
        facets = [["project_type:mod", "project_type:resourcepack", "project_type:shader"], *([[f"versions:{version}"]] if version else [])]
        got = self._modrinth("search", query=name[:80], facets=facets, limit=20) or {}
        return [m for h in got.get("hits") or [] if isinstance(h, dict) and (m := self._project(h))]

    def minecraft(self, project: str) -> Mod | None:
        """The mod with this id, or this name in its page's address."""
        if not _ID.fullmatch(project):
            return None
        p = self._modrinth(f"project/{urllib.parse.quote(project, safe='')}")
        return self._project(p) if isinstance(p, dict) and p.get("status") in ("approved", "archived", "unlisted") else None

    def releases_minecraft(self, mod: Mod, loader: str, version: str) -> list[Release]:
        ask = {"include_changelog": "false", **({"game_versions": [version]} if version else {}), **({"loaders": [loader]} if loader and mod.kind == "mod" else {})}
        rows = [v for v in self._modrinth(f"project/{mod.id}/version", **ask) or [] if isinstance(v, dict)]
        rows = [v for v in rows if v.get("version_type") == "release"] or rows  # a try-out only where there is nothing else
        return [r for v in rows if (r := self._release(mod, v))]

    @staticmethod
    def _release(mod: Mod, v: dict) -> Release | None:
        files = [f for f in v.get("files") or [] if isinstance(f, dict)]
        f = next((f for f in files if f.get("primary")), files[0] if files else None)
        if not f or v.get("status") not in (None, "listed", "archived", "unlisted") or host_of(str(f.get("url"))) != "cdn.modrinth.com":
            return None
        sha, needs = str((f.get("hashes") or {}).get("sha512") or ""), [d for d in v.get("dependencies") or [] if isinstance(d, dict)]
        if not re.fullmatch(r"[0-9a-f]{128}", sha):
            return None
        return Release(mod, plain(v.get("version_number"), 40), str(v.get("id")), str(f["url"]), _time(v.get("date_published")), _count(f.get("size")), sha, str(f.get("filename") or ""),
                       tuple((str(d.get("project_id") or ""), str(d.get("version_id") or "")) for d in needs if d.get("dependency_type") == "required"),
                       tuple(str(d["project_id"]) for d in needs if d.get("dependency_type") == "incompatible" and d.get("project_id") and not d.get("version_id")))

    def of_file(self, sha512: str) -> Release | None:
        """The mod on Modrinth this file is, whatever it is called."""
        v = self._modrinth(f"version_file/{sha512}", algorithm="sha512")
        mod = self.minecraft(str(v.get("project_id") or "")) if isinstance(v, dict) else None
        return self._release(mod, v) if mod else None

    def _exactly(self, mod: Mod, id: str, loader: str, version: str) -> Release | None:
        v = self._modrinth(f"version/{id}") if re.fullmatch(r"[A-Za-z0-9]{8}", id) else None
        fits = isinstance(v, dict) and v.get("project_id") == mod.id and version in (v.get("game_versions") or ()) and (mod.kind != "mod" or loader in (v.get("loaders") or ()))
        return self._release(mod, v) if fits else None

    def plan_minecraft(self, main: Release, loader: str, version: str, there: set[str], stop=lambda: False) -> Plan:
        """Everything it needs for this version of Minecraft. there: the projects he put in already."""
        also, left, seen, todo = [], [], {main.mod.id}, list(main.needs)
        while todo:
            if stop():
                raise ActionError("I've stopped, and put nothing in.")
            project, exact = todo.pop(0)
            if not project and exact:
                v = self._modrinth(f"version/{exact}") if re.fullmatch(r"[A-Za-z0-9]{8}", exact) else None
                project = str((v or {}).get("project_id") or "")
            if project in seen and project:
                continue
            seen.add(project)
            mod = self.minecraft(project) if project else None
            if not mod:
                raise ActionError(f"{main.mod.name} needs another mod that Modrinth doesn't have, so I've put nothing in.")
            if mod.id in there:
                left.append(mod.name)
                continue
            release = (self._exactly(mod, exact, loader, version) if exact else None) or settled(self.releases_minecraft(mod, loader, version), self.now())
            if not release:
                raise ActionError(f"{main.mod.name} needs {mod.name}, and that isn't out for Minecraft {version}{f' with {loader.capitalize()}' if loader else ''}. So I've put nothing in.")
            also.insert(0, release)
            todo += release.needs
            if len(also) > MOST:
                raise ActionError(f"{main.mod.name} brings more than {MOST} other mods along, which is more than I'd put in at once.")
        both = {r.mod.id for r in also} | there
        if clash := [c for r in (*also, main) for c in r.clashes if c in both]:
            other = self.minecraft(clash[0])
            raise ActionError(f"{main.mod.name} doesn't work together with {other.name if other else 'another mod you have'}, so I've put nothing in.")
        return Plan(main, tuple(also), tuple(left))

    # ---------- Fabric ----------
    def fabric(self, version: str) -> dict:
        """The profile with which Minecraft's own launcher starts this version with Fabric."""
        if not VERSION.fullmatch(version):
            raise ActionError("I can't tell which version of Minecraft that is.")
        found = self._json(f"{FABRIC}/{version}", "Fabric", missing=[]) or []
        loader = next((str(f["loader"]["version"]) for f in found if f.get("loader", {}).get("stable")), "")
        if not re.fullmatch(r"\d+\.\d+\.\d+", loader):
            raise ActionError(f"Fabric, which loads mods, isn't out for Minecraft {version} yet.")
        d = self._json(f"{FABRIC}/{version}/{loader}/profile/json", "Fabric")
        libraries = (d or {}).get("libraries")
        if not isinstance(libraries, list) or d.get("id") != f"fabric-loader-{loader}-{version}" or d.get("inheritsFrom") != version or \
                any(host_of(str(x.get("url") or "https://libraries.minecraft.net/")) not in ("maven.fabricmc.net", "libraries.minecraft.net") for x in libraries):
            raise ActionError("What Fabric's site sent isn't what it should be, so I've put nothing in.")
        return d

    # ---------- Thunderstore ----------
    def games(self) -> dict:
        """Thunderstore's own list: which games it has, how mods go into each, and what loads them."""
        with self._lock:
            if self._games:
                return self._games
            file, kept = self.folder / "games.json", None
            try:
                kept = json.loads(file.read_text(encoding="utf-8"))
                old = time.time() - file.stat().st_mtime > FRESH
            except (OSError, ValueError):
                old = True
            if old:
                try:
                    got = self._json(f"{THUNDER}/experimental/schema/dev/latest/", "Thunderstore")
                    if isinstance(got, dict) and isinstance(got.get("games"), dict):
                        kept = {"games": got["games"], "modloaderPackages": got.get("modloaderPackages") or []}
                        self.folder.mkdir(parents=True, exist_ok=True)
                        part = file.with_suffix(".tmp")
                        part.write_text(json.dumps(kept), encoding="utf-8")
                        part.replace(file)
                except ActionError:
                    if not kept:
                        raise
            if not kept:
                raise ActionError(NOWHERE.format("Thunderstore"))
            self._games = kept
            return kept

    def _package(self, p: dict) -> Mod | None:
        owner, name = str(p.get("namespace") or ""), str(p.get("name") or "")
        if not _PART.fullmatch(owner) or not _PART.fullmatch(name):
            return None
        return Mod("Thunderstore", f"{owner}-{name}", name.replace("_", " "), owner, _count(p.get("download_count")), plain(p.get("description"), 160))

    def find_thunder(self, community: str, name: str) -> list[Mod]:
        found: dict[str, Mod] = {}
        for ask in dict.fromkeys((name[:80], joined(name), name.replace(" ", "_")[:80])):  # it looks for the letters as they are, so "more company" doesn't find MoreCompany
            got = self._json(f"{THUNDER}/cyberstorm/listing/{urllib.parse.quote(community, safe='')}/?{urllib.parse.urlencode({'q': ask, 'ordering': 'most-downloaded'})}", "Thunderstore", missing={}) or {}
            for p in got.get("results") or []:
                if isinstance(p, dict) and not p.get("is_nsfw") and not p.get("is_deprecated") and (m := self._package(p)):
                    found.setdefault(m.id, m)
        return list(found.values())

    def thunder(self, community: str, id: str) -> Mod | None:
        """This mod as Thunderstore lists it for this game."""
        owner, _, name = id.partition("-")
        if not _PART.fullmatch(owner) or not _PART.fullmatch(name):
            return None
        p = self._json(f"{THUNDER}/cyberstorm/listing/{urllib.parse.quote(community, safe='')}/{owner}/{name}/", "Thunderstore")
        return self._package(p) if isinstance(p, dict) and not p.get("is_nsfw") else None

    def release_thunder(self, mod: Mod, version: str) -> Release | None:
        owner, name = mod.id.split("-", 1)
        if not _NUMBER.fullmatch(version):
            return None
        d = self._json(f"{THUNDER}/experimental/package/{owner}/{name}/{version}/", "Thunderstore")
        if not isinstance(d, dict) or not d.get("is_active", True) or d.get("full_name") != f"{mod.id}-{version}":
            return None
        needs = []
        for n in d.get("dependencies") or []:
            m = re.fullmatch(r"([A-Za-z0-9_]+-[A-Za-z0-9_]+)-(\d+\.\d+\.\d+)", str(n))
            if not m:
                raise ActionError(f"I can't make out what {mod.name} needs, so I've put nothing in.")
            needs.append((m[1], m[2]))
        return Release(mod, version, d["full_name"], f"https://thunderstore.io/package/download/{owner}/{name}/{version}/", _time(d.get("date_created")), file=f"{mod.id}-{version}.zip", needs=tuple(needs))

    def newest_thunder(self, mod: Mod, least: str = "") -> Release | None:
        """The newest that has been out for a while, and no older than `least`."""
        owner, name = mod.id.split("-", 1)
        got = self._json(f"{THUNDER}/cyberstorm/package/{owner}/{name}/versions/", "Thunderstore", missing=[])
        rows = got.get("results") if isinstance(got, dict) else got
        found = [Release(mod, str(v.get("version_number")), "", "", _time(v.get("datetime_created"))) for v in rows or [] if isinstance(v, dict) and _NUMBER.fullmatch(str(v.get("version_number")))]
        # by its number, as an old line of versions can still get a new one
        old, number = [r for r in found if not r.young(self.now())], lambda r: tuple(map(int, r.version.split(".")))
        pick = max(old, key=number, default=None) or min(found, key=lambda r: r.out, default=None)
        if least and (not pick or number(pick) < tuple(map(int, least.split(".")))):
            return self.release_thunder(mod, least)
        return self.release_thunder(mod, pick.version) if pick else None

    def plan_thunder(self, main: Release, community: str, loaders: set[str], there: set[str], has_loader: bool, stop=lambda: False) -> Plan:
        """Everything it needs. loaders: the packages that load mods. there: what he put in already."""
        also, left, seen, todo = [], [], {main.mod.id}, list(main.needs)
        while todo:
            if stop():
                raise ActionError("I've stopped, and put nothing in.")
            id, least = todo.pop(0)
            if id in seen:
                continue
            seen.add(id)
            if id in there or id in loaders and has_loader:
                left.append(id.split("-", 1)[1].replace("_", " "))
                continue
            owner, name = id.split("-", 1)
            mod = self.thunder(community, id) or (Mod("Thunderstore", id, name.replace("_", " "), owner) if id in loaders else None)
            if not mod:
                raise ActionError(f"{main.mod.name} needs {name.replace('_', ' ')}, which Thunderstore doesn't list for this game, so I've put nothing in.")
            release = self.newest_thunder(mod, least)
            if not release:
                raise ActionError(f"{main.mod.name} needs {mod.name}, which Thunderstore no longer has, so I've put nothing in.")
            also.insert(0, release)
            todo += release.needs
            if len(also) > MOST:
                raise ActionError(f"{main.mod.name} brings more than {MOST} other mods along, which is more than I'd put in at once.")
        if not has_loader and not any(r.mod.id in loaders for r in (*also, main)):
            near = [m for m in self.find_thunder(community, "BepInExPack") if m.id in loaders]
            release = self.newest_thunder(max(near, key=lambda m: m.downloads)) if near else None
            if not release:
                raise ActionError(f"{main.mod.name} needs something that loads mods into the game, and Thunderstore has none for it. So I've put nothing in.")
            also.insert(0, release)
        first = [r for r in also if r.mod.id in loaders]
        return Plan(main, (*first, *(r for r in also if r not in first)), tuple(left))

    # ---------- Steam ----------
    def steam_says(self, appid: str) -> set[int] | None:
        """The numbers of what Steam's shop says of a game (8: Valve's anti-cheat, 20: very many players, 36: against others online), or None if it doesn't."""
        d = self._json(f"{STEAM}?appids={int(appid)}&filters=categories", "Steam", missing={})
        d = (d or {}).get(str(int(appid))) or {}
        return {c.get("id") for c in (d.get("data") or {}).get("categories") or []} if d.get("success") and isinstance(d.get("data"), dict) else None

    # ---------- the file ----------
    def download(self, r: Release, folder: Path, stop=lambda: False) -> Path:
        """The file itself, which is only kept if it is what the site said it would be."""
        folder.mkdir(parents=True, exist_ok=True)
        to = folder / (hashlib.sha256(f"{r.mod.site} {r.id}".encode()).hexdigest()[:24] + (".jar" if r.file.lower().endswith(".jar") else ".zip"))
        try:
            self.fetch(r.url, to=to, most=min(r.size or LARGEST, LARGEST), stop=stop)
        except urllib.error.HTTPError as e:
            to.unlink(missing_ok=True)
            raise ActionError(f"{r.mod.site} no longer has that version of {r.mod.name}, so I've put nothing in.") from e
        except OSError as e:
            to.unlink(missing_ok=True)
            raise ActionError(NOWHERE.format(r.mod.site)) from e
        except ActionError:
            to.unlink(missing_ok=True)
            raise
        if r.sha512:
            with to.open("rb") as f:
                same = hashlib.file_digest(f, "sha512").hexdigest() == r.sha512
            if not same:
                to.unlink(missing_ok=True)
                raise ActionError(f"The file for {r.mod.name} isn't the one {r.mod.site} says it is, so I've thrown it away and put nothing in.")
        return to


def from_page(url: str) -> tuple[str, str, str] | None:
    """(site, game's community or "", mod) for the page of one mod on Modrinth or Thunderstore."""
    site, path = known_site(url), [urllib.parse.unquote(p) for p in urllib.parse.urlsplit(url).path.split("/") if p] if host_of(url) else []
    if site == "Modrinth" and len(path) > 1 and path[0] in ("mod", "resourcepack", "shader") and _ID.fullmatch(path[1]):
        return site, "", path[1]
    if site == "Thunderstore" and len(path) > 4 and path[0] == "c" and path[2] == "p" and re.fullmatch(r"[a-z0-9-]{1,80}", path[1]) and _PART.fullmatch(path[3]) and _PART.fullmatch(path[4]):
        return site, path[1], f"{path[3]}-{path[4]}"
    if site == "Thunderstore" and len(path) > 2 and path[0] == "package" and _PART.fullmatch(path[1]) and _PART.fullmatch(path[2]):
        return site, "", f"{path[1]}-{path[2]}"
    return None
