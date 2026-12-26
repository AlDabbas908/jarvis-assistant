"""The games installed on this computer, so that "open Elden Ring" opens it through Steam or Epic Games.

Both launchers keep a small file about each game they installed, and both open a game from an address. Nothing is asked of
either, and nothing leaves the computer. Games of other launchers (Riot, Xbox, GOG, EA...) are in the Start menu like any app.
"""
from __future__ import annotations

import base64
import difflib
import json
import os
import re
import sys
import unicodedata
from pathlib import Path
from urllib.parse import quote

from .games import _spoken

STEAM, EPIC = "steam://rungameid/", "com.epicgames.launcher://apps/"
MAC = Path.home() / "Library/Application Support"
_INSTALLED = 4  # one of the bits in Steam's StateFlags. An update may be waiting: Steam sees to that
_NOT_ONE = re.compile(r"Steamworks Common|Proton\b.*(?:\d|Experimental|Hotfix|Runtime)|Steam Linux Runtime", re.I)
_PAIR = re.compile(r'"((?:[^"\\]|\\.)*)"[ \t]+"((?:[^"\\]|\\.)*)"')


# ---------- what is installed ----------
def _pairs(file: Path) -> list[tuple[str, str]]:
    """The "key" "value" lines of one of Steam's files, top to bottom."""
    try:
        text = file.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return []
    return [(k.lower(), re.sub(r"\\(.)", r"\1", v)) for k, v in _PAIR.findall(text)]


def _clean(name: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[™®©]", "", name)).strip()


def steam(folder: Path) -> list[dict]:
    """The games in every library of the Steam in `folder`, as {"Name", "AppID"} like the Start menu's apps."""
    libraries = [folder, *(Path(v) for k, v in _pairs(folder / "steamapps" / "libraryfolders.vdf") if k == "path")]
    found: dict[str, dict] = {}
    for library in libraries:
        try:
            files = sorted((library / "steamapps").glob("appmanifest_*.acf"))
        except OSError:
            continue
        for file in files:
            game: dict[str, str] = {}
            for k, v in _pairs(file):
                game.setdefault(k, v)  # the first is the game's own
            id, name, state = game.get("appid", ""), _clean(game.get("name", "")), game.get("stateflags", "")
            if id.isdecimal() and name and state.isdecimal() and int(state) & _INSTALLED and not _NOT_ONE.match(name):
                found.setdefault(id, {"Name": name, "AppID": STEAM + id})
    return list(found.values())


def _epic_address(space: str, item: str, app: str) -> str:
    return EPIC + quote(f"{space}:{item}:{app}" if space and item else app, safe="") + "?action=launch&silent=true"


def _json(file: Path, coded: bool = False):
    """What is in one of Epic's files, or None. Its catalogue is base64."""
    try:
        raw = file.read_bytes()
        return json.loads((base64.b64decode(raw) if coded else raw).decode("utf-8", errors="replace"))
    except (OSError, ValueError):
        return None


def _dict(d) -> dict:
    return d if isinstance(d, dict) else {}


def _rows(d) -> list[dict]:
    return [r for r in d if isinstance(r, dict)] if isinstance(d, list) else []


def epic(folder: Path) -> list[dict]:
    """The games Epic's launcher installed, from the folder with its manifests and from its own list."""
    found, known = [], set()
    try:
        files = sorted(folder.glob("*.item"))
    except OSError:
        files = []
    for file in files:
        d = _dict(_json(file))
        name, app, kinds = _clean(str(d.get("DisplayName") or "")), str(d.get("AppName") or ""), d.get("AppCategories") or []
        known.add(app)
        extra = str(d.get("MainGameAppName") or app) != app  # something added to another game
        if not name or not app or extra or d.get("bIsIncompleteInstall") or (kinds and "games" not in kinds):
            continue
        found.append({"Name": name, "AppID": _epic_address(str(d.get("CatalogNamespace") or ""), str(d.get("CatalogItemId") or ""), app)})
    return found + _epics_list(folder, known)


def _epics_list(folder: Path, known: set[str]) -> list[dict]:
    """The games in the launcher's list that have no manifest: it can lose those, and still open the games.

    The list has no names. They are in the launcher's catalogue of what the user owns, or else the game's folder has to do."""
    rows = _rows(_dict(_json(folder.parent.parent.parent / "UnrealEngineLauncher" / "LauncherInstalled.dat")).get("InstallationList"))
    owned = {str(i.get("id")): i for i in _rows(_json(folder.parent / "Catalog" / "catcache.bin", coded=True))} if rows else {}
    found, known = [], set(known)
    for row in rows:
        where, space, item, app = (str(row.get(k) or "") for k in ("InstallLocation", "NamespaceId", "ItemId", "AppName"))
        if not where or not app or app in known or not os.path.isdir(where):
            continue
        entry = owned.get(item, {})
        main = str(_dict(entry.get("mainGameItem")).get("id") or "")
        if main and main != item:  # a part of a game, such as Fortnite's: the game itself is opened
            entry = owned.get(main, {})
            space, item, app = str(entry.get("namespace") or ""), main, _app_of(entry)
            if not app or app in known:
                continue
        kinds = {str(c.get("path")) for c in _rows(entry.get("categories"))}
        # The catalogue has a question mark where a name had a ® or ™.
        name = _clean(re.sub(r"\?(?=\s|$)", "", str(entry.get("title") or ""))) or _spoken(re.split(r"[\\/]", where.rstrip("\\/"))[-1])
        if not name or (kinds and "games" not in kinds) or app.startswith("UE_"):
            continue
        known.add(app)
        found.append({"Name": name, "AppID": _epic_address(space, item, app)})
    return found


def _app_of(entry: dict) -> str:
    """What the launcher calls the game in its catalogue on this kind of computer."""
    releases = [r for r in _rows(entry.get("releaseInfo")) if r.get("appId")]
    here = "Windows" if sys.platform == "win32" else "Mac"
    return str(next((r for r in releases if here in (r.get("platform") or [])), releases[0] if releases else {}).get("appId") or "")


def _registry(root: str, key: str, name: str) -> str:
    import winreg

    try:
        with winreg.OpenKey(getattr(winreg, root), key) as k:
            return str(winreg.QueryValueEx(k, name)[0])
    except OSError:
        return ""


def _folders() -> tuple[Path, Path]:
    """Where Steam is, and where Epic keeps its manifests."""
    if sys.platform != "win32":
        return MAC / "Steam", MAC / "Epic/EpicGamesLauncher/Data/Manifests"
    s = _registry("HKEY_CURRENT_USER", r"Software\Valve\Steam", "SteamPath") or os.path.join(os.environ.get("ProgramFiles(x86)") or r"C:\Program Files (x86)", "Steam")
    e = _registry("HKEY_LOCAL_MACHINE", r"SOFTWARE\WOW6432Node\Epic Games\EpicGamesLauncher", "AppDataPath") or \
        os.path.join(os.environ.get("ProgramData") or r"C:\ProgramData", r"Epic\EpicGamesLauncher\Data")
    return Path(s), Path(e) / "Manifests"


def installed() -> list[dict]:
    s, e = _folders()
    return steam(s) + epic(e)


def folders() -> list[tuple[str, str, Path]]:
    """(name, address, folder) of every installed game whose folder its launcher tells."""
    s, e = _folders()
    known, found = {g["AppID"]: g["Name"] for g in steam(s)}, []
    for library in dict.fromkeys([s, *(Path(v) for k, v in _pairs(s / "steamapps" / "libraryfolders.vdf") if k == "path")]):
        for id, name in known.items():
            there = dict(reversed(_pairs(library / "steamapps" / f"appmanifest_{id.removeprefix(STEAM)}.acf"))).get("installdir", "")
            if there and not re.search(r"[\\/:]|^\.+$", there) and (at := library / "steamapps" / "common" / there).is_dir():
                found.append((name, id, at))
    here = {g["Name"]: g["AppID"] for g in epic(e)}
    listed = _rows(_dict(_json(e.parent.parent.parent / "UnrealEngineLauncher" / "LauncherInstalled.dat")).get("InstallationList"))
    try:
        manifests = [_dict(_json(f)) for f in sorted(e.glob("*.item"))]
    except OSError:
        manifests = []
    for row in [*manifests, *listed]:
        at = str(row.get("InstallLocation") or "")
        name = _clean(str(row.get("DisplayName") or "")) or _spoken(re.split(r"[\\/]", at.rstrip("\\/"))[-1])
        if name in here and at and Path(at).is_dir() and not any(n == name and i == here[name] for n, i, _ in found):
            found.append((name, here[name], Path(at)))
    return found


def with_games(apps: list[dict]) -> list[dict]:
    """The Start menu's apps, and the games. A game that is in both is opened by its launcher's address."""
    try:
        games = installed()
    except Exception as e:  # the apps matter more
        print(f"[games] couldn't look for games: {e.__class__.__name__}: {e}")
        return apps
    names, ids = {_joined(g["Name"]) for g in games}, {g["AppID"] for g in games}
    return [a for a in apps if a.get("AppID") not in ids and _joined(a.get("Name") or "") not in names] + games


def is_game(target: str) -> bool:
    return target.startswith((STEAM, EPIC))


# ---------- which one is meant ----------
_NUMBERS = {w: str(n) for n, words in enumerate(("one", "two ii", "three iii", "four iv", "five v", "six vi", "seven vii", "eight viii", "nine ix", "ten x",
                                                 "eleven xi", "twelve xii", "thirteen xiii", "fourteen xiv", "fifteen xv", "sixteen xvi"), 1) for w in words.split()}
_EDITION = set("the a game of year goty edition enhanced legacy complete definitive special deluxe ultimate standard gold remastered remake anniversary directors cut "
               "online demo".split())


def words(name: str) -> list[str]:
    """ "The Witcher® III" -> ["the", "witcher", "3"], and "G.T.A. V" -> ["gta", "5"]."""
    name = unicodedata.normalize("NFKD", _clean(name).lower().replace("&", " and "))
    name = re.sub(r"[’'‘`.]|[\u0300-\u036f]", "", name)
    out = [_NUMBERS.get(w, w) for w in re.sub(r"[\W_]+", " ", re.sub(r"\b(\w) (?=\w\b)", r"\1", name)).split()]
    return out


def _joined(name: str) -> str:
    return "".join(words(name))


def _numbers(ws) -> set[str]:
    return set(re.findall(r"\d+", " ".join(ws)))


def _called(name: str) -> dict[str, int]:
    """What people call a game, without spaces, and how far that is from its whole name: "gta5", "witcher3", "skyrim"."""
    out: dict[str, int] = {_joined(name): 0}

    def add(ws, far):
        if ws and len("".join(ws)) >= 3 and not all(w in _EDITION or w.isdigit() for w in ws):
            out.setdefault("".join(ws), far)
    for part in [name, *re.split(r"\s*:\s*|\s+[-–—]\s+", name)]:
        ws = words(part)
        while len(ws) > 1 and ws[-1] in _EDITION:  # "Hogwarts Legacy", "Skyrim Special Edition"
            add(ws, 1)
            ws = ws[:-1]
        bare = ws[:-1] if len(ws) > 1 and ws[-1].isdigit() else ws
        letters, number = "".join(w[0] for w in bare if not w.isdigit()), ws[-1] if bare is not ws else ""
        for some in (ws, bare):
            add(some, 1 if some is ws else 2)
            if some[:1] == ["the"]:
                add(some[1:], 1 if some is ws else 2)
        if len(letters) >= 2 and number:
            add([letters + number], 1)
        if len(letters) >= 3:
            add([letters], 2)
    return out


def find(said: str, apps: list[dict]) -> dict | None:
    """The installed game called that, or None. Another part of a series is never meant: "GTA 6" isn't GTA V."""
    q = _joined(said)
    hits = [(_called(a["Name"])[q], a) for a in apps if is_game(a.get("AppID") or "") and q in _called(a["Name"])] if q else []
    if not hits:
        return None
    # Just "GTA", with two of them here: the later one.
    return min(hits, key=lambda h: (h[0], -max(map(int, _numbers(words(h[1]["Name"]))), default=0), len(h[1]["Name"])))[1]


def nearly(said: str, apps: list[dict]) -> dict | None:
    """The game whose name has these words in it, or is spelt almost so. For when a game is meant for certain."""
    ws, games = words(said), [a for a in apps if is_game(a.get("AppID") or "")]
    if len("".join(ws)) < 4:
        return None
    named = [(words(a["Name"]), a) for a in games if _numbers(ws) <= _numbers(words(a["Name"]))]
    inside = [(len(n), a) for n, a in named if f" {' '.join(ws)} " in f" {' '.join(n)} "]
    if inside:
        return min(inside, key=lambda t: t[0])[1]
    close = difflib.get_close_matches(" ".join(ws), [" ".join(n) for n, _ in named], n=1, cutoff=0.82)
    return next((a for n, a in named if close and " ".join(n) == close[0]), None)


_OPEN = re.compile(r"(?:(?:i want to|i wanna|i'd like to|let's|lets|let us) )?(?:open|launch|start|run|load|boot|fire up|play|hop on|get on|pull up|bring up)(?: up)? "
                   r"(?:(?:the|my) )?(?:game )?(?P<what>.+?)(?: game)?(?P<where> (?:on|in|from|through|via|with|using) (?:my )?(?:steam|epic(?: games?)?)(?: (?:launcher|store|library|account))?)?", re.I)


def asked(text: str, apps: list[dict]) -> str | None:
    """The game's name for "open Elden Ring" or "let's play GTA 5", if it is installed, or if it's said to be on Steam or Epic."""
    m = _OPEN.fullmatch(text.strip(" .!?"))
    if not m:
        return None
    game = find(m["what"], apps) or (nearly(m["what"], apps) if m["where"] else None)
    return game["Name"] if game else m["what"] if m["where"] and len(m["what"].split()) < 7 and not re.search(r"\b(?:and|then)\b", m["what"], re.I) else None
