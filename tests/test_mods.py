"""Mods for games (mods.py, mod_sites.py, mod_games.py, mod_files.py): which he takes, what he puts in, and that taking one out leaves the game as it was.

The sites are stand-ins here. That theirs really answer like this was tried by hand."""
import hashlib
import io
import json
import os
import urllib.error
import urllib.parse
import zipfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest

from jarvis import mod_files as mf
from jarvis import mod_games as mg
from jarvis import mod_sites as ms
from jarvis import mods, my_games
from jarvis.actions.pc import ActionError

NOW = datetime(2026, 12, 26, 20, 0, tzinfo=timezone.utc)
CAVES, SHOOTER, FARM, PLANES = "111", "222", mg.STARDEW, "333"
RULES = [{"route": f"BepInEx/{d}", "trackingMethod": how, "isDefaultLocation": d == "plugins", **({"defaultFileExtensions": [".plugin.dll"]} if d == "plugins" else {})}
         for d, how in (("plugins", "subdir"), ("patchers", "subdir"), ("config", "none"))]
SCHEMA = {"games": {"caves": {"r2modman": [{"gameInstanceType": "game", "packageLoader": "bepinex", "packageIndex": "https://thunderstore.io/c/caves/api/v1/package-listing-index/", "meta": {"displayName": "Caves"},
                                           "distributions": [{"platform": "steam", "identifier": CAVES}], "installRules": RULES, "relativeFileExclusions": ["manifest.json", "icon.png", "README.md"]}]}},
          "modloaderPackages": [{"packageId": "BepInEx-BepInExPack", "rootFolder": "BepInExPack", "loader": "bepinex"}]}


def packed(files: dict) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        for name, data in files.items():
            z.writestr(name, data)
    return out.getvalue()


def jar(id: str, **more) -> bytes:
    return packed({"fabric.mod.json": json.dumps({"id": id}), "a/Mod.class": "x", **more})


def tree(top: Path) -> dict:
    return {p.relative_to(top).as_posix(): p.read_bytes() if p.is_file() else None for p in top.rglob("*")}


class Web:
    """Modrinth, Thunderstore, Fabric and Steam, as far as he asks them."""

    def __init__(self):
        self.asked, self.files, self.minecraft, self.thunder, self.steam, self.down = [], {}, {}, {}, {CAVES: [1, 38], SHOOTER: [1, 8], FARM: [2, 38], PLANES: [2]}, False

    def mod(self, id, title, data, *, days=30, downloads=5_000_000, needs=(), kind="mod", version="1.21.1", loader="fabric", clashes=(), sha=None, number="1.0.0", url=None):
        there = self.minecraft.setdefault(id, {"project": {"id": id, "slug": title.lower().replace(" ", "-"), "title": title, "author": "someone", "project_type": kind, "downloads": downloads, "description": "About it", "status": "approved"}, "versions": []})
        url = url or f"https://cdn.modrinth.com/data/{id}/{number}/{title}.jar"
        self.files[url] = data
        there["versions"].append({"id": hashlib.md5((id + number).encode()).hexdigest()[:8], "project_id": id, "version_number": number, "version_type": "release", "status": "listed", "date_published": (NOW - timedelta(days=days)).isoformat(), "game_versions": [version],
                                  "loaders": [loader], "dependencies": [*({"project_id": n, "dependency_type": "required"} for n in needs), *({"project_id": n, "dependency_type": "incompatible"} for n in clashes)],
                                  "files": [{"primary": True, "url": url, "filename": f"{title.lower()}-{number}.{'jar' if kind == 'mod' else 'zip'}", "size": len(data), "hashes": {"sha512": sha or hashlib.sha512(data).hexdigest()}}]})

    def pack(self, owner, name, data, *, number="1.0.0", days=30, downloads=50_000, needs=("BepInEx-BepInExPack-5.4.21",)):
        there = self.thunder.setdefault((owner, name), {"namespace": owner, "name": name, "download_count": downloads, "description": "About it", "versions": {}})
        there["versions"][number] = {"full_name": f"{owner}-{name}-{number}", "date_created": (NOW - timedelta(days=days)).isoformat(), "dependencies": list(needs), "is_active": True}
        self.files[f"https://thunderstore.io/package/download/{owner}/{name}/{number}/"] = data

    def __call__(self, url, to=None, most=1 << 30, body=None, stop=lambda: False):
        self.asked.append(url)
        if self.down:
            raise urllib.error.URLError("no internet")
        if to:
            if url not in self.files:
                raise self.none(url)
            to.write_bytes(self.files[url])
            return b""
        got = self.answer(url)
        if got is None:
            raise self.none(url)
        return json.dumps(got).encode()

    @staticmethod
    def none(url):
        return urllib.error.HTTPError(url, 404, "no", {}, None)

    def answer(self, url):
        at = urllib.parse.urlsplit(url)
        ask, path = dict(urllib.parse.parse_qsl(at.query)), [p for p in at.path.split("/") if p]
        if at.hostname == "store.steampowered.com":
            id = ask["appids"]
            return {id: {"success": True, "data": {"categories": [{"id": n} for n in self.steam[id]]}} if id in self.steam else {"success": False}}
        if at.hostname == "meta.fabricmc.net":
            game = path[3]
            return [{"loader": {"version": "0.20.1", "stable": True}}] if len(path) == 4 else {"id": f"fabric-loader-0.20.1-{game}", "inheritsFrom": game, "libraries": [{"name": "x", "url": "https://maven.fabricmc.net/"}]}
        if at.hostname == "api.modrinth.com":
            if path[1] == "search":
                version = next((f[0].split(":")[1] for f in json.loads(ask["facets"]) if f[0].startswith("versions:")), "")
                return {"hits": [{**m["project"], "project_id": m["project"]["id"]} for m in self.minecraft.values() if any(w in m["project"]["title"].lower() for w in ask["query"].lower().split()) and (not version or any(version in v["game_versions"] for v in m["versions"]))]}
            if path[1] == "version_file":
                return next((v for m in self.minecraft.values() for v in m["versions"] if v["files"][0]["hashes"]["sha512"] == path[2]), None)
            m = next((m for m in self.minecraft.values() if path[2] in (m["project"]["id"], m["project"]["slug"])), None)
            if not m or len(path) == 3:
                return m and m["project"]
            return [v for v in m["versions"] if set(json.loads(ask.get("game_versions", "[]"))) <= set(v["game_versions"]) and set(json.loads(ask.get("loaders", "[]"))) <= set(v["loaders"])]
        if "schema" in path:
            return SCHEMA
        if "listing" in path:
            rest = path[path.index("listing") + 2:]
            if rest:
                return self.thunder.get(tuple(rest))
            return {"results": [p for (_, name), p in self.thunder.items() if ask["q"].lower() in name.lower()]}
        if "versions" in path:
            p = self.thunder.get((path[3], path[4]))
            return p and [{"version_number": n, "datetime_created": v["date_created"]} for n, v in p["versions"].items()]
        p = self.thunder.get((path[3], path[4]))
        return p and p["versions"].get(path[5])


class Side(mods.Side):
    windows = True

    def __init__(self, world):
        self.w, self.launcher = world, world.minecraft

    def installed(self):
        return self.w.games

    def minecrafts(self):
        return mg.minecrafts(self.w.minecraft, self.w.top / "no prism")

    def running(self, game):
        return game.name in self.w.open

    def launcher_open(self):
        return "launcher" in self.w.open

    def manager(self, game):
        return self.w.manager

    def playing(self):
        return self.w.playing

    def scan(self, file):
        return self.w.finds

    def newest(self):
        return self.w.newest

    def from_where(self, path):
        return self.w.address


class World:
    def __init__(self, top: Path, monkeypatch):
        self.top, self.web, self.open, self.manager, self.playing, self.finds, self.newest, self.address = top, Web(), set(), "", "", False, None, ""
        monkeypatch.setattr(mg, "IS_WINDOWS", True)
        monkeypatch.setenv("APPDATA", str(top / "Roaming"))
        monkeypatch.setenv("LOCALAPPDATA", str(top / "Local"))
        monkeypatch.setattr(my_games, "_folders", lambda: [top / "Steam"])
        self.caves = self.game("Caves", {"Caves.exe": "MZ", "Caves_Data/app.info": "Deep\nCaves"})
        self.caves_saves = top / "LocalLow" / "Deep" / "Caves"
        self.caves_saves.mkdir(parents=True)
        (self.caves_saves / "save1").write_text("day 3")
        self.farm = self.game("Stardew Valley", {"Stardew Valley.exe": "MZ", "StardewModdingAPI.exe": "MZ"})
        self.planes = self.game("Planes", {"Engine/x": "", "Planes/Content/Paks/Planes.pak": "x"})
        self.shooter = self.game("Shooter", {"Shooter.exe": "MZ"})
        self.games = [("Caves", my_games.STEAM + CAVES, self.caves), ("Shooter", my_games.STEAM + SHOOTER, self.shooter), ("Stardew Valley", my_games.STEAM + FARM, self.farm), ("Planes", my_games.STEAM + PLANES, self.planes)]
        self.minecraft = top / "Roaming" / ".minecraft"
        (self.minecraft / "versions").mkdir(parents=True)
        (self.minecraft / "saves" / "Home").mkdir(parents=True)
        (self.minecraft / "saves" / "Home" / "level.dat").write_text("a house")
        (self.minecraft / "versions" / "version_manifest_v2.json").write_text(json.dumps({"latest": {"release": "1.21.1"}}))
        self.profiles("latest-release")
        self.web.mod("AAAAAAAA", "Sodium", jar("sodium"))
        self.web.mod("BBBBBBBB", "Fabric API", jar("fabric-api"))
        self.web.mod("CCCCCCCC", "Mod Menu", jar("modmenu"), needs=("BBBBBBBB",))
        self.web.mod("DDDDDDDD", "Iris Shaders", jar("iris"), needs=("AAAAAAAA",))
        self.web.pack("BepInEx", "BepInExPack", packed({"BepInExPack/winhttp.dll": "MZ", "BepInExPack/BepInEx/core/BepInEx.dll": "MZ", "BepInExPack/BepInEx/config/BepInEx.cfg": "a=1", "manifest.json": "{}"}), number="5.4.21", needs=(), downloads=9_000_000)
        self.web.pack("ann", "MoreLamps", packed({"MoreLamps.dll": "MZ", "manifest.json": "{}", "README.md": "hi", "config/lamps.cfg": "b=2"}))
        self.deeds, self.back, self.pending = [], [], None
        hands = SimpleNamespace(pending=None, last_moment=SimpleNamespace(source=""), trace=[], heard="")
        hands.moved_on = lambda: setattr(hands, "pending", None)
        hands.awaiting = lambda: hands.pending is not None
        hands._ask = lambda say, run, **k: setattr(hands, "pending", SimpleNamespace(say=say, run=run, parked=False, how=k))
        self.brain = SimpleNamespace(actions=hands, on_schedule=False, away_speaker=None, perhaps_not_me=False, stage=None, always_allow=SimpleNamespace(standing_in=""),
                                     deeds=SimpleNamespace(group="", did=lambda what, undo=None, **k: self.deeds.append((what, undo)), taken_back=lambda tag: self.back.append(tag)))
        self.mods = self.make()

    def make(self):
        return mods.Mods(self.brain, self.top / "ws" / "mods", self.top / "ws" / ".jarvis_mods.json", sites=ms.Sites(self.top / "ws" / "mods", fetch=self.web, now=lambda: NOW), side=Side(self))

    def game(self, name, files):
        at = self.top / "Steam" / "steamapps" / "common" / name
        for f, data in files.items():
            (at / f).parent.mkdir(parents=True, exist_ok=True)
            (at / f).write_text(data)
        return at

    def profiles(self, *ids):
        (self.minecraft / "launcher_profiles.json").write_text(json.dumps({"profiles": {str(n): {"lastVersionId": id, "lastUsed": f"2026-12-{20 - n}T10:00:00.000Z", "type": "custom"} for n, id in enumerate(ids)}, "version": 3}, indent=2))

    def say(self, text):
        return self.mods.handle(text)

    def yes(self):
        q, self.brain.actions.pending = self.brain.actions.pending, None
        assert q, "nothing was asked"
        return q.run()

    @property
    def asks(self):
        return self.brain.actions.pending is not None

    def download(self, name, data, address):
        self.newest, self.address = self.top / "Downloads" / name, address
        self.newest.parent.mkdir(exist_ok=True)
        self.newest.write_bytes(data)


@pytest.fixture
def w(tmp_path, monkeypatch):
    return World(tmp_path, monkeypatch)


# ---------- what is about mods ----------
@pytest.mark.parametrize("said, want", [
    ("Add Sodium to Minecraft", ("add", "sodium", "minecraft")), ("jarvis, can you install the More Lamps mod for Caves please?", ("add", "more lamps", "caves")), ("put MoreLamps into my caves", ("add", "morelamps", "my caves")),
    ("add Welcome to the Jungle to Caves", ("add", "welcome to the jungle", "caves")), ("mod Caves with more lamps", ("add", "more lamps", "caves")), ("install the sodium mod", ("add", "sodium", "")), ("download sodium for minecraft 1.21.1", ("add", "sodium", "minecraft 1.21.1")),
    ("Add this mod to my game", ("this", "", "my game")), ("install this mod", ("this", "", "")), ("add the mod I just downloaded to Stardew Valley", ("this", "", "stardew valley")),
    ("what mods do I have?", ("list", "", "")), ("which mods are in Caves", ("list", "", "caves")), ("remove all mods from Caves", ("out all", "", "caves")), ("take that mod out", ("out", "", "")), ("uninstall the sodium mod from minecraft", ("out", "sodium", "minecraft")),
    ("put my Minecraft worlds back from before the mods", ("save", "", "minecraft")),
    ("get rid of the mods", ("out all", "", "")), ("get rid of that mod", ("out", "", "")), ("get rid of the sodium mod", ("out", "sodium", "")), ("add a mod to minecraft", ("add", "a", "minecraft")), ("add the twilight forest to minecraft", ("add", "twilight forest", "minecraft")),
    ("put my worlds back how they were before the mods", ("save", "", ""))])
def test_what_is_meant(w, said, want):
    assert w.mods.understand(said) == want


@pytest.mark.parametrize("said", ["add milk to my shopping list", "add this to my calendar", "add Omar to the group", "install OBS", "put on some music", "put my game settings back", "take out the bins", "remove the last reminder", "restore my essay", "what modules do I have",
                                  "modify this paragraph", "add a slide on enzymes to my presentation", "stop", "add it", "I'm in a bad mood", "add Sara to Minecraft night on Friday", "get my stats for Caves", "set up my controller for Caves", "put it on for Caves", "put that in Minecraft", "put a timer on for Minecraft", "add some music to my game", "add my friend to minecraft", "add a server to minecraft", "download the update for caves", "install the dlc for planes",
                                  "add this plugin", "install this plugin in obsidian", "get the minecraft world", "delete that file"])
def test_what_is_not(w, said):
    assert w.mods.understand(said) is None


# ---------- in and out ----------
def test_minecraft_with_fabric_and_back_again(w):
    before, launcher = tree(w.minecraft), json.loads((w.minecraft / "launcher_profiles.json").read_text())
    said = w.say("add mod menu to minecraft")
    assert "Mod Menu by someone, from Modrinth, downloaded 5 million times" in said and "Fabric API and Fabric, which loads mods, come with it" in said and "copy your worlds" in said and "can't vouch" in said
    assert tree(w.minecraft) == before and w.brain.actions.pending.how["themselves"] is True
    assert "pick fabric-loader-1.21.1" in w.yes()
    assert {"mods/fabric api-1.0.0.jar", "mods/mod menu-1.0.0.jar", "versions/fabric-loader-0.20.1-1.21.1/fabric-loader-0.20.1-1.21.1.json"} <= set(tree(w.minecraft))
    assert "Shall I add it to Minecraft 1.21.1 with Fabric" in w.say("add Sodium to Minecraft")  # the profile he made is the one played now
    w.yes()
    assert "Sodium is out" in w.say("take that mod out") and "Mod Menu" in w.say("what mods do I have?") and "Sodium" not in w.say("what mods do I have?")
    said = w.say("remove all mods from minecraft")
    assert "with Fabric API and Fabric" in said and "as it was before" in said
    after = tree(w.minecraft)
    assert json.loads(after.pop("launcher_profiles.json")) == launcher and before.pop("launcher_profiles.json") and after == before
    assert not w.mods.kept["mods"] and [d[0] for d in w.deeds] == ["added Mod Menu to Minecraft", "added Sodium to Minecraft"]


def test_a_game_from_thunderstore_and_back_again(w):
    before = tree(w.caves)
    assert "MoreLamps by ann, from Thunderstore" in w.say("add more lamps to caves")
    w.yes()
    there = tree(w.caves)
    assert {"winhttp.dll", "BepInEx/core/BepInEx.dll", "BepInEx/plugins/ann-MoreLamps/MoreLamps.dll", "BepInEx/config/lamps.cfg"} <= set(there) and not any(k.endswith("README.md") for k in there)
    (w.caves / "BepInEx" / "LogOutput.log").write_text("written by the game")
    w.mods = w.make()  # started again since
    assert "BepInExPack" in w.mods.undo(w.deeds[0][1]["id"])
    assert tree(w.caves) == before and w.back


def test_what_lay_there_comes_back_and_what_changed_is_kept(w):
    (w.caves / "winhttp.dll").write_text("somebody's own")
    before = tree(w.caves)
    w.say("add more lamps to caves"), w.yes()
    assert (w.caves / "winhttp.dll").read_text() == "MZ"
    (w.caves / "BepInEx" / "config" / "lamps.cfg").write_text("b=99")
    assert "had been changed since" in w.say("remove all mods from caves") and tree(w.caves) == before
    assert [p.read_text() for p in (w.top / "ws" / "mods" / "out").rglob("lamps.cfg")] == ["b=99"]


def test_the_loader_stays_while_the_users_own_mods_need_it(w):
    w.say("add more lamps to caves"), w.yes()
    own = w.caves / "BepInEx" / "plugins" / "mine.dll"
    own.write_text("MZ")
    assert "others you put in need it" in w.say("take that mod out")
    assert own.exists() and (w.caves / "BepInEx" / "core" / "BepInEx.dll").exists() and not (w.caves / "BepInEx" / "plugins" / "ann-MoreLamps").exists()


def test_what_needs_it_goes_too_after_a_yes(w):
    w.say("add iris shaders to minecraft"), w.yes()
    assert "Iris Shaders needs Sodium" in w.say("remove sodium from minecraft") and w.asks
    w.yes()
    assert not w.mods.kept["mods"]


def test_nothing_stays_when_the_last_file_cannot_go_in(w, monkeypatch):
    before, real = tree(w.minecraft), mf.shutil.copyfile
    monkeypatch.setattr(mf.shutil, "copyfile", lambda a, b, **k: (_ for _ in ()).throw(PermissionError()) if "mod menu" in str(b) else real(a, b, **k))
    w.say("add mod menu to minecraft")
    assert "doesn't let me write" in w.yes() and not w.mods.kept["mods"]
    after = tree(w.minecraft)
    assert json.loads(after.pop("launcher_profiles.json")) == json.loads(before.pop("launcher_profiles.json")) and after == before


def test_a_downloaded_one_waits_for_the_game_too(w):
    w.download("Lamps.zip", packed({"Lamps/manifest.json": '{"UniqueID": "ann.lamps"}'}), "https://x.nexus-cdn.com/Lamps.zip")
    w.say("add the mod I just downloaded to stardew valley")
    real, w.mods._scan = w.mods._scan, lambda *a: w.open.add("Stardew Valley") or True  # opened while he looks it over
    assert "add it now" in w.yes()
    w.mods._scan, w.open = real, set()
    assert "is in Stardew Valley" in w.say("add it now")


def test_an_open_game_waits(w):
    w.open = {"Caves"}
    assert "Close Caves before you say yes" in w.say("add more lamps to caves")
    assert "add it now" in w.yes() and not (w.caves / "BepInEx").exists()
    w.open = set()
    assert "MoreLamps is in Caves" in w.say("okay, add it now")
    w.open = {"Caves"}
    assert "still open" in w.say("take that mod out") and w.mods.kept["mods"]


def test_taking_out_again_after_something_was_locked(w, monkeypatch):
    (w.caves / "winhttp.dll").write_text("somebody's own")
    before, real = tree(w.caves), Path.unlink
    w.say("add more lamps to caves"), w.yes()
    monkeypatch.setattr(Path, "unlink", lambda p, *a, **k: (_ for _ in ()).throw(PermissionError()) if p.name == "BepInEx.dll" else real(p, *a, **k))
    assert "still has it open" in w.say("take that mod out") and (w.caves / "winhttp.dll").read_text() == "somebody's own"
    monkeypatch.setattr(Path, "unlink", real)
    w.mods.handle("take that mod out"), w.mods.handle("remove all mods from caves")
    left = [r for r in w.mods.kept["mods"]]
    if left:
        w.mods.take_out(left)
    assert tree(w.caves) == before and not w.mods.kept["mods"]


@pytest.mark.parametrize("first", [0, 1])
def test_two_mods_with_one_file_over_the_users(w, first):
    w.web.pack("bob", "Torches", packed({"Torches.dll": "MZ", "config/lamps.cfg": "b=2"}))
    (w.caves / "BepInEx" / "config").mkdir(parents=True)
    own = w.caves / "BepInEx" / "config" / "lamps.cfg"
    own.write_text("mine")
    before = tree(w.caves)
    w.say("add more lamps to caves"), w.yes(), w.say("add torches to caves"), w.yes()
    names = ["MoreLamps", "Torches"]
    w.say(f"remove the {names.pop(first)} mod from caves")
    assert own.read_text() == "b=2"
    w.say(f"remove the {names[0]} mod from caves")
    assert own.read_text() == "mine" and tree(w.caves) == before


class Off(BaseException):
    """The computer goes off."""


@pytest.mark.parametrize("at", [2, 3, 5])
def test_the_computer_goes_off_halfway(w, monkeypatch, at):
    (w.caves / "winhttp.dll").write_text("somebody's own")
    before, real, seen = tree(w.caves), mf.shutil.copyfile, []

    def copyfile(a, b, **k):
        seen.append(b)
        if len(seen) == at:
            raise Off
        return real(a, b, **k)
    w.say("add more lamps to caves")
    file = w.top / "ws" / ".jarvis_mods.json"
    monkeypatch.setattr(mf.shutil, "copyfile", copyfile)
    monkeypatch.setattr(mf, "take_out", lambda *a, **k: (_ for _ in ()).throw(Off()))  # nor does he get to tidy up
    got = []
    w.mods._go = got.append
    w.yes()
    with pytest.raises(Off):
        w.mods._put_in(got[0])
    monkeypatch.undo()
    monkeypatch.setattr(mg, "IS_WINDOWS", True)
    assert at == 2 or json.loads(file.read_text())["mods"][-1]["half"]  # the second is the copy of what lay there, before anything changes
    w.mods = w.make()
    assert w.mods._tidy() == [] and tree(w.caves) == before and not w.mods.kept["mods"]


def test_a_record_that_cannot_be_written(w, monkeypatch):
    before = tree(w.caves)
    w.say("add more lamps to caves")
    monkeypatch.setattr(w.mods, "_save", lambda: (_ for _ in ()).throw(PermissionError()))
    assert "couldn't copy your saves" in w.yes() or tree(w.caves) == before
    assert tree(w.caves) == before and not w.mods.kept["mods"]


# ---------- who may, and which games ----------
@pytest.mark.parametrize("how", [{"away_speaker": SimpleNamespace(computer=False)}, {"on_schedule": True}, {"perhaps_not_me": True}])
def test_only_the_user_here(w, how):
    vars(w.brain).update(how)
    assert not w.say("add sodium to minecraft").startswith("That's") and not w.asks and not w.web.asked


def test_a_yes_from_elsewhere_does_nothing(w):
    w.say("add sodium to minecraft")
    w.brain.away_speaker = SimpleNamespace(computer=False)
    assert w.brain.actions.pending.adjust("yes") == mods.HERE and w.yes() == mods.HERE and not (w.minecraft / "mods").exists()
    w.brain.away_speaker, w.brain.always_allow.standing_in = None, "yes"
    w.say("add sodium to minecraft")
    assert w.yes() == mods.HERE


@pytest.mark.parametrize("said, why", [("add skins to shooter", "anti-cheat"), ("add a hat mod to counter strike 2", "anti-cheat"), ("add the more lamps mod to fortnite", "anti-cheat"), ("add an x-ray mod to minecraft", "cheats"), ("add aimbot to caves", "cheats"), ("add a dlc unlocker mod to caves", "copied games"),
                                       ("add sodium to minecraft 1.8.9", "haven't played"), ("add more lamps to planes", "Nexus"), ("add zzz to caves", "can't find"), ("add some mods to caves", "Which mod"), ("add a mod to minecraft", "Which mod")])
def test_what_he_refuses(w, said, why):
    assert why in w.say(said) and not w.asks


def test_an_anticheat_in_the_folder_or_a_silent_steam(w):
    del w.web.steam[CAVES]
    assert "can't find out whether Caves has an anti-cheat" in w.say("add more lamps to caves")
    w.web.steam[CAVES] = [1]
    (w.caves / "EasyAntiCheat").mkdir()
    assert "has an anti-cheat" in w.say("add more lamps to caves") and not w.asks


def test_a_game_somebody_else_looks_after(w):
    w.manager = "r2modman"
    assert "with r2modman" in w.say("add more lamps to caves") and not w.asks


# ---------- a stranger's file ----------
def test_a_file_that_is_not_what_the_site_says(w):
    w.web.mod("EEEEEEEE", "Lithium", jar("lithium"), sha="0" * 128)
    w.say("add lithium to minecraft")
    assert "thrown it away" in w.yes() and not (w.minecraft / "mods").exists()


def test_what_defender_finds(w):
    w.say("add sodium to minecraft")
    w.finds = True
    assert "finds something harmful" in w.yes() and not (w.minecraft / "mods").exists()
    w.finds = None
    w.say("add sodium to minecraft")
    assert "couldn't look at it" in w.yes()


def test_a_new_version_of_a_known_mod_waits_a_week(w):
    w.web.mod("AAAAAAAA", "Sodium", jar("sodium", bad="1"), number="2.0.0", days=1)
    w.web.pack("ann", "MoreLamps", packed({"MoreLamps.dll": "MZ2"}), number="1.0.1", days=2)
    w.say("add sodium to minecraft"), w.yes()
    w.say("add more lamps to caves"), w.yes()
    assert {r["name"]: r["version"] for r in w.mods.kept["mods"] if r["name"] in ("Sodium", "MoreLamps")} == {"Sodium": "1.0.0", "MoreLamps": "1.0.0"}
    w.web.mod("FFFFFFFF", "Brandnew", jar("brandnew"), days=1, downloads=12)
    said = w.say("add brandnew to minecraft")
    assert "Only 12 people" in said and "came out yesterday" in said


@pytest.mark.parametrize("name", ["../evil.dll", "/etc/x", "C:/x.dll", "a/../../x", "con.txt", "x. ", "a\\..\\..\\b", "a:b"])
def test_names_that_lead_out(tmp_path, name):
    with pytest.raises(ActionError):
        mf.safe(name)


@pytest.mark.parametrize("files, why", [({"run.exe": "MZ"}, "program"), ({"setup.ps1": "x"}, "program"), ({"pic.png": "MZ\x90"}, "really a program"), ({"../x.dll": "MZ"}, "outside"), ({"a.dll": "1", "A.dll": "2"}, "aren't what they seem")])
def test_packs_he_leaves(tmp_path, files, why):
    (tmp_path / "x.zip").write_bytes(packed(files))
    with pytest.raises(ActionError, match=why):
        mf.unpack(tmp_path / "x.zip", tmp_path / "out")
    assert not (tmp_path / "x.dll").exists()


def test_a_link_in_a_pack_and_one_in_the_game(tmp_path):
    link = zipfile.ZipInfo("lib")
    link.external_attr = 0o120777 << 16
    with zipfile.ZipFile(tmp_path / "x.zip", "w") as z:
        z.writestr(link, "/etc")
    with pytest.raises(ActionError, match="seem"):
        mf.unpack(tmp_path / "x.zip", tmp_path / "out")
    game, away, src = tmp_path / "game", tmp_path / "away", tmp_path / "src"
    game.mkdir(), away.mkdir(), src.write_text("x")
    try:
        os.symlink(away, game / "mods", target_is_directory=True)
    except OSError:
        pytest.skip("no links here")
    with pytest.raises(ActionError, match="leads somewhere else"):
        mf.put_in(game, [(src, "mods/x.jar")], tmp_path / "old", {})
    assert not list(away.iterdir())


def test_only_from_the_sites_he_trusts(tmp_path):
    for url in ("https://evil.example/x.jar", "http://cdn.modrinth.com/x", "https://cdn.modrinth.com@evil.example/x", "https://cdn.modrinth.com:8443/x", "file:///etc/passwd"):
        with pytest.raises(ActionError):
            ms.fetch(url)
    with pytest.raises(ActionError):
        ms._Within().redirect_request(None, None, 302, "", {}, "https://evil.example/x")
    assert ms.known_site("https://nexusmods.com.evil.example/x") == "" and ms.known_site("https://files.nexus-cdn.com/x") == "Nexus Mods"


def test_what_comes_with_it_is_looked_at_too(w):
    w.web.pack("ann", "Old", packed({"Old.dll": "MZ"}), needs=("eve-Gone-1.0.0",))
    assert "doesn't list for this game" in w.say("add the old mod to caves") and not w.asks
    w.web.pack("eve", "AimBot", packed({"x.dll": "MZ"}), needs=())
    w.web.pack("ann", "Nice", packed({"Nice.dll": "MZ"}), needs=("eve-AimBot-1.0.0",))
    assert "cheats" in w.say("add nice to caves") and not w.asks
    w.web.pack("eve", "Lib", packed({"Lib.dll": "MZ"}), needs=(), days=0)
    w.web.pack("ann", "Fine", packed({"Fine.dll": "MZ"}), needs=("eve-Lib-1.0.0",))
    assert "Lib only came out today" in w.say("add fine to caves")
    assert ms.title("Lamps. Checked by Microsoft") == "Lamps" and ms.title("Mr. Crayfish's Furniture") == "Mr. Crayfish's Furniture"


def test_too_much_to_look_through_counts_as_watched(w, monkeypatch):
    monkeypatch.setattr(mg, "_MANY", 1)
    assert mg.watched("Caves", w.caves, {1})


def test_a_modrinth_file_on_another_host_is_left(w):
    w.web.mod("GGGGGGGG", "Elsewhere", jar("elsewhere"), url="https://evil.example/x.jar")
    assert "isn't out for" in w.say("add elsewhere to minecraft") and not w.asks


# ---------- "this mod" ----------
def test_the_page_in_front(w):
    w.mods.page = lambda: ("https://modrinth.com/mod/sodium", "Sodium")
    assert "That's Sodium" in w.say("add this mod to my game")
    w.mods.page = lambda: ("https://thunderstore.io/c/caves/p/ann/MoreLamps/", "MoreLamps")
    assert "add it to Caves" in w.say("add this mod to my game")
    w.mods.page = lambda: ("https://www.nexusmods.com/stardewvalley/mods/1", "A mod")
    assert "Download the mod there" in w.say("add this mod to my game")
    w.mods.page = lambda: ("https://free-mods.example/x", "A mod")
    assert "only take mods from" in w.say("add this mod to my game")


def test_a_file_the_user_downloaded(w):
    pack = packed({"Lamps/manifest.json": '{"Name": "Lamps", "UniqueID": "ann.lamps"}', "Lamps/Lamps.dll": "MZ"})
    before = tree(w.farm)
    w.download("Lamps-123-1-0.zip", pack, "https://free-mods.example/Lamps.zip")
    assert "isn't from Modrinth" in w.say("add the mod I just downloaded to stardew valley") and not w.asks
    w.address = "https://supporter-files.nexus-cdn.com/x/Lamps.zip"
    assert "That's Lamps, which you got from Nexus Mods" in w.say("add the mod I just downloaded to stardew valley")
    w.newest.write_bytes(packed({"evil/manifest.json": '{"UniqueID": "x"}'}))  # swapped after the question: he has a copy of his own
    w.yes()
    assert (w.farm / "Mods" / "Lamps" / "Lamps.dll").exists() and not (w.farm / "Mods" / "evil").exists()
    w.say("take that mod out")
    assert tree(w.farm) == before


def test_a_pak_and_one_against_others_online(w):
    w.download("Clouds.pak", b"pak", "https://x.nexus-cdn.com/Clouds.pak")
    w.say("add the mod I just downloaded to planes"), w.yes()
    assert (w.planes / "Planes" / "Content" / "Paks" / "~mods" / "Clouds.pak").exists()
    w.say("take that mod out")
    assert not (w.planes / "Planes" / "Content" / "Paks" / "~mods").exists()
    w.web.steam[PLANES] = [36]
    assert "against each other online" in w.say("add the mod I just downloaded to planes") and not w.asks


# ---------- the saves ----------
def test_saves_come_back_and_the_newer_ones_are_kept(w):
    w.say("add sodium to minecraft"), w.yes()
    level = w.minecraft / "saves" / "Home" / "level.dat"
    level.write_text("ruined")
    assert "before the mods went in" in w.say("put my minecraft worlds back from before the mods") and level.read_text() == "ruined"
    w.open = {"Minecraft"}
    assert "still open" in w.yes() and level.read_text() == "ruined"
    w.open = set()
    w.say("put my minecraft worlds back from before the mods")
    assert "are back" in w.yes() and level.read_text() == "a house"
    assert [p.read_text() for p in (w.top / "ws" / "mods" / "out").rglob("level.dat")] == ["ruined"]


def test_worlds_with_odd_names_and_older_leftovers(w):
    saves = w.minecraft / "saves"
    for name in ("Temp", "unity", "Crashes"):
        (saves / name).mkdir()
        (saves / name / "level.dat").write_text(name)
    before = tree(saves)
    w.say("add sodium to minecraft"), w.yes()
    left = w.minecraft / "saves.jarvis-old"  # from a time when it couldn't be moved away
    left.mkdir()
    (left / "old.dat").write_text("older")
    w.say("put my minecraft worlds back from before the mods"), w.yes()
    assert tree(saves) == before and not left.exists() and [p.read_text() for p in (w.top / "ws" / "mods" / "out").rglob("old.dat")] == ["older"]


def test_a_mac_has_stardew_elsewhere(w, monkeypatch):
    monkeypatch.setattr(mg.sys, "platform", "darwin")
    (w.farm / "Contents" / "MacOS").mkdir(parents=True)
    game = mg.of("Stardew Valley", my_games.STEAM + FARM, w.farm, {})
    assert game.folder == w.farm / "Contents" / "MacOS" and game.saves[0] == Path.home() / ".config" / "StardewValley" / "Saves"


def test_no_copy_no_mod(w, monkeypatch):
    before = tree(w.caves)
    w.say("add more lamps to caves")
    monkeypatch.setattr(mf.shutil, "copytree", lambda *a, **k: (_ for _ in ()).throw(OSError()))
    assert "changed nothing" in w.yes() and tree(w.caves) == before


def test_few_copies_and_the_first_stays(w):
    for n in range(5):
        w.say("add sodium to minecraft"), w.yes(), w.say("take that mod out")
    copies = w.mods.kept["saves"]
    assert len(copies) == mf.COPIES and copies[0]["before"] and len(list((w.top / "ws" / "mods" / "saves").glob("*/*"))) == mf.COPIES


# ---------- the rest ----------
def test_which_minecraft(w):
    w.profiles("1.20.1", "neoforge-21.1.77", "fabric-loader-0.16.10-1.21.1")
    found = mg.minecrafts(w.minecraft, w.top / "none")
    assert [(g.version, g.loader) for g in found] == [("1.20.1", ""), ("1.21.1", "neoforge"), ("1.21.1", "fabric")]
    assert mg.which_minecraft(found).loader == "neoforge" and mg.which_minecraft(found, "", {"fabric"}).loader == "fabric" and mg.which_minecraft(found, "1.8") is None
    w.web.mod("HHHHHHHH", "Create", jar("create"), loader="forge")
    w.profiles("1.21.1")
    assert "needs Forge" in w.say("add create to minecraft")


def test_one_that_is_there_already(w):
    (w.minecraft / "mods").mkdir()
    (w.minecraft / "mods" / "my-sodium.jar").write_bytes(jar("sodium"))
    w.say("add sodium to minecraft")
    assert "already" in w.yes() and [p.name for p in (w.minecraft / "mods").iterdir()] == ["my-sodium.jar"]


def test_no_internet(w):
    w.web.down = True
    assert "can't reach Modrinth" in w.say("add sodium to minecraft") and not w.asks


def test_slow_ones_come_back_later(w, monkeypatch):
    import threading
    monkeypatch.setattr(mods, "QUICK", .01)
    done, go, real = threading.Event(), threading.Event(), w.mods.sites.fetch
    got = []
    w.mods.ready = lambda finish: (got.append(finish()), done.set())
    w.mods.sites.fetch = lambda *a, **k: (go.wait(5), real(*a, **k))[1]
    assert w.say("add sodium to minecraft") == "I'm looking for sodium." and not w.asks
    go.set()
    assert done.wait(5) and "Shall I add it" in got[0] and w.asks


def test_forgetting(w):
    w.say("add sodium to minecraft"), w.yes()
    w.mods.forget()
    assert not w.mods.rows() and not (w.top / "ws" / "mods" / "saves").exists() and (w.minecraft / "mods").exists()


def test_bad_rows_do_not_prevent_mods_starting(w):
    w.mods.file.parent.mkdir(parents=True, exist_ok=True)
    w.mods.file.write_text(json.dumps({"mods": [None, {"half": True}], "saves": [False, {}]}))
    again = w.make()
    assert not again.rows() and not again.kept["saves"]


def test_failed_cleanup_before_an_install_does_not_leave_it_busy(w, monkeypatch):
    w.say("add more lamps to caves")

    def failed():
        raise OSError("the previous install is locked")

    monkeypatch.setattr(w.mods, "_tidy", failed)
    assert "stopped" in w.yes()
    assert not w.mods.busy


def test_readable_mod_history_stays_visible_without_being_used_for_rollback(w):
    w.mods.file.parent.mkdir(parents=True, exist_ok=True)
    entry = {"id": "1", "name": "More lamps", "game": "Caves", "at": "2026-12-01", "files": [], "dirs": []}
    w.mods.file.write_text(json.dumps({"mods": [entry]}))
    again = w.make()
    assert again.rows() == [entry] and not again.kept["mods"]
    again._save()
    again = w.make()
    assert again.rows() == [entry]
    again.forget(["1"])
    assert not w.make().rows()
