"""The games mods can go into (mods.py): where each is, how mods go in, where its saves are, and whether an anti-cheat watches it.

He puts mods into
- Minecraft: Java Edition, for its own launcher and for Prism Launcher
- games on Thunderstore whose mods BepInEx loads (Lethal Company, Valheim, R.E.P.O...), on Windows, in the folder of the game itself
- Stardew Valley, once SMAPI is there
- games made with Unreal Engine that only need a .pak file

A ban can't be undone, so whatever can't be told counts as watched.
"""
from __future__ import annotations

import json
import os
import re
import sys
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from pathlib import Path

from . import games, my_games
from .game_tuner import _ANTICHEAT
from .mod_sites import VERSION

IS_WINDOWS = sys.platform == "win32"
MINECRAFT = "Minecraft"
STARDEW = "413150"
LOADERS = {"fabric": "Fabric", "quilt": "Quilt", "neoforge": "NeoForge", "forge": "Forge"}
# Watched from the game's own servers or by Steam, so that nothing in the folder gives it away.
WATCHED = {"counterstrike", "counterstrikeglobaloffensive", "counterstrikesource", "counterstrike2", "teamfortress2", "dota2", "deadlock", "left4dead2", "marvelrivals", "thefinals", "arcraiders", "worldofwarcraft", "diablo4",
           "overwatch2", "leagueoflegends", "teamfighttactics", "valorant", "fortnite", "roblox", "eldenring", "eldenringnightreign", "gta5", "grandtheftauto5", "grandtheftauto5enhanced", "reddeadonline", "deadbydaylight",
           "warthunder", "worldoftanks", "easportsfc26", "easportsfc25", "helldivers2", "huntshowdown1896", "battlefield6", "battlefield2042", "haloinfinite", "forzahorizon5", "destiny2", "warframe", "lostark", "newworldaeternum"}
_ONLINE = {8, 20, 36}   # Steam's numbers for Valve's anti-cheat, games of very many players, and playing against others online
_DEEP, _MANY = 4, 40_000
_NAME = re.compile(r"[^\\/:*?\"<>|\x00-\x1f]{1,120}")


@dataclass(frozen=True)
class Game:
    name: str
    kind: str              # "minecraft", "bepinex", "stardew", "unreal", or "" for one he can't put mods into
    folder: Path           # where its mods go in, under this
    key: str               # the same for the same game every time
    version: str = ""      # Minecraft's
    loader: str = ""       # and what loads mods there: one of LOADERS, or "" for none yet
    launcher: str = ""     # "official" or "prism"
    community: str = ""    # what Thunderstore calls it
    rules: tuple = ()      # and how its mods go in
    skip: tuple = ()       # files that stay behind
    appid: str = ""        # Steam's
    saves: tuple = ()
    why: str = ""          # for one he can't: what to say
    used: float = 0        # when it was last played, for choosing

    @property
    def said(self) -> str:
        return f"{self.name} {self.version}".strip() + (f" with {LOADERS[self.loader]}" if self.loader else "")


def _folder(name: str) -> Path:
    home = Path.home()
    return Path(os.environ.get(name) or home / {"APPDATA": "AppData/Roaming", "LOCALAPPDATA": "AppData/Local"}[name])


def _read(file: Path):
    try:
        return json.loads(file.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return None


# ---------- anti-cheat ----------
def by_name(name: str) -> bool:
    return my_games._joined(name) in WATCHED | {my_games._joined(g) for g in games.GUARDED}


def watched(name: str, folder: Path, says: set[int] | None = None, strict: bool = False) -> bool:
    """Whether an anti-cheat watches this game. says: what Steam says of it. strict: it isn't a game known for its mods, so playing against others online counts too."""
    if by_name(name):
        return True
    if says is not None and says & (_ONLINE if strict else {8, 20}):
        return True
    seen, todo = 0, [(folder, 0)]
    try:
        while todo:
            at, deep = todo.pop()
            with os.scandir(at) as found:
                for f in found:
                    seen += 1
                    if _ANTICHEAT.search(f.name):
                        return True
                    if deep < _DEEP and f.is_dir(follow_symlinks=False):
                        todo.append((Path(f.path), deep + 1))
            if seen > _MANY:
                return True  # not all of it was looked at
    except OSError:
        return True
    return False


# ---------- Minecraft ----------
def minecraft_folder() -> Path:
    if sys.platform == "darwin":
        return Path.home() / "Library/Application Support/minecraft"
    return _folder("APPDATA") / ".minecraft" if IS_WINDOWS else Path.home() / ".minecraft"


PROFILES = ("launcher_profiles.json", "launcher_profiles_microsoft_store.json")


def _loaded(id: str) -> tuple[str, str]:
    """(Minecraft's version, what loads mods) out of what a launcher calls a version: "fabric-loader-0.16.10-1.21.1", "1.20.1-forge-47.2.0", "neoforge-21.1.77"."""
    if m := re.fullmatch(r"(fabric|quilt)-loader-[\w.+-]+?-(\d[\w.]*)", id):
        return m[2], m[1]
    if m := re.fullmatch(r"(\d[\d.]*)-forge-?[\w.-]+", id):
        return m[1], "forge"
    if m := re.fullmatch(r"neoforge-(\d+)\.(\d+)(?:\.(\d+))?(?:\.\d+)?(?:-\w+)*", id):
        major, minor, patch = int(m[1]), m[2], m[3]
        if major >= 26:  # since then its numbers begin with Minecraft's own
            return f"{major}.{minor}" + (f".{patch}" if patch and patch != "0" else ""), "neoforge"
        return f"1.{major}" + (f".{minor}" if minor != "0" else ""), "neoforge"
    return (id, "") if VERSION.fullmatch(id) else ("", "")


def _when(said) -> float:
    try:
        return datetime.fromisoformat(str(said).replace("Z", "+00:00")).astimezone(timezone.utc).timestamp()
    except (ValueError, OSError, OverflowError):
        return 0.0


def minecrafts(folder: Path | None = None, prism: Path | None = None) -> list[Game]:
    """Every way Minecraft is played here, the last one played first."""
    folder, out = folder or minecraft_folder(), []
    listed = _read(folder / "versions" / "version_manifest_v2.json")
    newest = str(((listed or {}).get("latest") or {}).get("release") or "")
    for file in PROFILES:
        d = _read(folder / file)
        for p in ((d or {}).get("profiles") or {}).values() if isinstance((d or {}).get("profiles"), dict) else ():
            if not isinstance(p, dict):
                continue
            id = str(p.get("lastVersionId") or "")
            version, loader = _loaded(newest if id == "latest-release" else id)
            at = Path(str(p.get("gameDir") or folder))
            if version and at.is_dir():
                out.append(Game(MINECRAFT, "minecraft", at, f"minecraft:{at}", version, loader, "official", saves=(at / "saves",), used=_when(p.get("lastUsed"))))
    prism = prism or (_folder("APPDATA") / "PrismLauncher" if IS_WINDOWS else Path.home() / "Library/Application Support/PrismLauncher")
    try:
        instances = sorted((prism / "instances").iterdir())
    except OSError:
        instances = []
    uids = {"net.fabricmc.fabric-loader": "fabric", "org.quiltmc.quilt-loader": "quilt", "net.neoforged": "neoforge", "net.minecraftforge": "forge"}
    for i in instances:
        parts = {str(c.get("uid")): str(c.get("version") or "") for c in (_read(i / "mmc-pack.json") or {}).get("components") or [] if isinstance(c, dict)}
        at, version = next((i / n for n in (".minecraft", "minecraft") if (i / n).is_dir()), i / ".minecraft"), parts.get("net.minecraft", "")
        if VERSION.fullmatch(version):
            try:
                last = re.search(r"^lastLaunchTime=(\d+)", (i / "instance.cfg").read_text(encoding="utf-8", errors="replace"), re.M)
            except OSError:
                last = None
            out.append(Game(MINECRAFT, "minecraft", at, f"minecraft:{at}", version, next((k for u, k in uids.items() if u in parts), ""), "prism", saves=(at / "saves",), used=int(last[1]) / 1000 if last else 0))
    return sorted(out, key=lambda g: -g.used)


def which_minecraft(found: list[Game], version: str = "", loaders=None) -> Game | None:
    """The one a mod is for: the last one played that loads mods, or else the last one played. loaders: those the mod is made for."""
    found = [g for g in found if not version or g.version == version]
    return next((g for g in found if g.loader and (not loaders or g.loader in loaders)), None) or next(iter(found), None)


def add_profile(folder: Path, profile: dict, plays_in: Path):
    """Put Fabric's profile where Minecraft's own launcher finds it. plays_in: the folder of the game, whose mods it is to load."""
    id = profile["id"]
    at = folder / "versions" / id
    at.mkdir(parents=True, exist_ok=True)
    (at / f"{id}.json").write_text(json.dumps(profile), encoding="utf-8")
    (at / f"{id}.jar").touch()  # as Fabric's own installer does: the launcher looks for one, whatever is in it
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")
    key = f"fabric-loader-{profile['inheritsFrom']}"
    for name in PROFILES:
        d = _read(folder / name)
        if isinstance(d, dict) and isinstance(d.get("profiles"), dict) and key not in d["profiles"]:
            d["profiles"][key] = {"created": now, "icon": "Furnace", "lastUsed": now, "lastVersionId": id, "name": key, "type": "custom", **({} if plays_in == folder else {"gameDir": str(plays_in)})}
            _write(folder / name, d)



def drop_profile(folder: Path, id: str):
    """Take that profile out of the launcher again."""
    for name in PROFILES:
        d = _read(folder / name)
        if isinstance(d, dict) and isinstance(d.get("profiles"), dict):
            left = {k: p for k, p in d["profiles"].items() if not (isinstance(p, dict) and p.get("lastVersionId") == id and p.get("type") == "custom")}
            if len(left) != len(d["profiles"]):
                _write(folder / name, {**d, "profiles": left})


def _write(file: Path, d: dict):
    part = file.with_name(file.name + ".jarvis")
    try:
        part.write_text(json.dumps(d, indent=2, ensure_ascii=False), encoding="utf-8")
        part.replace(file)
    finally:
        part.unlink(missing_ok=True)


# ---------- the others ----------
def _on_thunderstore(schema: dict, name: str, appid: str) -> tuple[str, dict] | None:
    """(what Thunderstore calls it, how its mods go in) for a game on its list."""
    q = my_games._joined(name)
    for entry in (schema.get("games") or {}).values():
        for r in entry.get("r2modman") or [] if isinstance(entry, dict) else ():
            if not isinstance(r, dict) or r.get("gameInstanceType") != "game":
                continue
            steams = {str(d.get("identifier")) for d in r.get("distributions") or [] if isinstance(d, dict) and d.get("platform") == "steam"}
            if appid in steams if appid and steams else my_games._joined(str((r.get("meta") or {}).get("displayName") or "")) == q:
                m = re.search(r"/c/([a-z0-9-]+)/", str(r.get("packageIndex") or ""))
                if m:
                    return m[1], r
    return None


def _unreal(folder: Path) -> str:
    """The project's name, if the game is made with Unreal Engine: <folder>/<name>/Content/Paks."""
    try:
        found = [f.name for f in folder.iterdir() if f.name.lower() != "engine" and (f / "Content" / "Paks").is_dir() and any((f / "Content" / "Paks").glob("*.pak"))]
    except OSError:
        return ""
    return found[0] if len(found) == 1 else ""


def _unity_saves(folder: Path) -> list[Path]:
    """Where a game made with Unity keeps what is saved: AppData/LocalLow/<who made it>/<game>, as it says itself."""
    out = []
    try:
        for f in folder.glob("*_Data/app.info"):
            who = [x.strip() for x in f.read_text(encoding="utf-8", errors="replace").splitlines()[:2]]
            if len(who) == 2 and all(_NAME.fullmatch(x) and x.strip(". ") for x in who):
                out.append(_folder("LOCALAPPDATA").parent / "LocalLow" / who[0] / who[1])
    except OSError:
        pass
    return out


def _steam_saves(appid: str) -> list[Path]:
    """What Steam itself keeps for the game, for every account here."""
    try:
        return [f for f in sorted((my_games._folders()[0] / "userdata").glob(f"*/{int(appid)}/remote")) if f.is_dir()]
    except (OSError, ValueError):
        return []


def of(name: str, address: str, folder: Path, schema: dict | None) -> Game:
    """What he can do with an installed game. schema: Thunderstore's list, or None where it can't be read."""
    appid = address.removeprefix(my_games.STEAM) if address.startswith(my_games.STEAM) else ""
    game = Game(name, "", folder, address, appid=appid, saves=tuple(_steam_saves(appid) if appid else ()))
    if appid == STARDEW or my_games._joined(name) == "stardewvalley":
        mac = sys.platform == "darwin"
        inside = folder / "Contents" / "MacOS"  # where SMAPI is on a Mac, and looks for its mods
        return replace(game, kind="stardew", folder=inside if mac and inside.is_dir() else folder, saves=((Path.home() / ".config" if mac else _folder("APPDATA")) / "StardewValley" / "Saves", *game.saves))
    if on := _on_thunderstore(schema or {}, name, appid):
        community, r = on
        rules = tuple(x for x in r.get("installRules") or [] if isinstance(x, dict))
        fine = rules and all(x.get("trackingMethod") in ("subdir", "state", "none") and not x.get("subRoutes") and re.fullmatch(r"BepInEx(?:/[\w-]+)+", str(x.get("route"))) for x in rules)
        if r.get("packageLoader") == "bepinex" and fine and IS_WINDOWS:
            return replace(game, kind="bepinex", community=community, rules=rules, skip=tuple(str(x).lower() for x in r.get("relativeFileExclusions") or ()), saves=(*_unity_saves(folder), *game.saves))
        why = f"Mods for {name} need a loader I don't know how to put in. The Thunderstore app can do it." if IS_WINDOWS else f"I only put mods into {name} on a Windows PC."
        return replace(game, why=why)
    if (project := _unreal(folder)) and not IS_WINDOWS:
        return replace(game, why=f"I only put mods into {name} on a Windows PC.")
    if project:
        return replace(game, kind="unreal", folder=folder / project, saves=(_folder("LOCALAPPDATA") / project / "Saved" / "SaveGames", *game.saves))
    return replace(game, why=f"I don't know how mods go into {name}. If it has a Workshop on Steam, press Subscribe there and Steam does the rest.")


def manager_has(game: Game) -> str:
    """The mod manager that looks after this game already, or "". Two of them would get in each other's way."""
    if game.kind != "bepinex":
        return ""
    names = [f.name for f in ((game.folder / "BepInEx").iterdir() if (game.folder / "BepInEx").is_dir() else ())]
    base = _folder("APPDATA")
    for who, at in (("r2modman", base / "r2modmanPlus-local"), ("the Thunderstore app", base / "Thunderstore Mod Manager" / "DataFolder")):
        try:
            if not names and any(my_games._joined(f.name) == my_games._joined(game.name) and any((f / "profiles").glob("*/BepInEx/plugins/*")) for f in at.iterdir()):
                return who
        except OSError:
            continue
    return ""


def running(game: Game) -> bool:
    """Whether it is open now."""
    import psutil

    if game.kind == "minecraft":
        for p in psutil.process_iter(["exe", "name", "cmdline"]):
            if (p.info.get("name") or "").lower() in ("java", "java.exe", "javaw.exe") and re.search(r"minecraft|prismlauncher|knot|quilt|cpw\.mods|forge", " ".join(p.info.get("cmdline") or []) or p.info.get("exe") or "", re.I):
                return True
        return False
    try:
        root = str(game.folder.resolve()).lower().rstrip("\\/") + os.sep
    except OSError:
        root = str(game.folder).lower() + os.sep
    return any((p.info.get("exe") or "").lower().startswith(root) for p in psutil.process_iter(["exe"]))


def launcher_open() -> bool:
    """Whether Minecraft's own launcher is open: it writes its list of profiles again when it closes."""
    import psutil

    return any((p.info.get("name") or "").lower() in ("minecraftlauncher.exe", "minecraft.exe", "minecraft launcher", "launcher") for p in psutil.process_iter(["name"]))
