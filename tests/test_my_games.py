"""Opening the games that are installed, through Steam and Epic Games."""
import base64
import json

import pytest

from jarvis import my_games
from jarvis.actions import pc as pc_mod
from jarvis.actions.pc import ActionError, WindowsPC
from jarvis.actions.runner import Action, ActionRunner, Plan
from jarvis.brain import Brain
from jarvis.config import load_config

NAMES = ("Elden Ring", "Grand Theft Auto V Enhanced", "Grand Theft Auto IV: The Complete Edition", "The Witcher 3: Wild Hunt", "Cyberpunk 2077", "Counter-Strike 2",
         "The Elder Scrolls V: Skyrim Special Edition", "Far Cry 5", "Red Dead Redemption 2", "God of War", "God of War Ragnarök", "No Man's Sky", "R.E.P.O.",
         "Heaven's Vault", "Hogwarts Legacy", "Call of Duty: Black Ops 6", "It Takes Two")
GAMES = [{"Name": n, "AppID": f"steam://rungameid/{i}"} for i, n in enumerate(NAMES, 1)]


# ---------- what is installed ----------
def acf(folder, appid, name, flags=4):
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"appmanifest_{appid}.acf").write_text(
        f'"AppState"\n{{\n\t"appid"\t\t"{appid}"\n\t"name"\t\t"{name}"\n\t"StateFlags"\t\t"{flags}"\n\t"UserConfig"\n\t{{\n\t\t"name"\t\t"other"\n\t}}\n}}\n', encoding="utf-8")


def test_steams_games_in_every_library(tmp_path):
    steam, other = tmp_path / "Steam", tmp_path / "Second drive"
    acf(steam / "steamapps", 1245620, "ELDEN RING")
    acf(steam / "steamapps", 228980, "Steamworks Common Redistributables")
    acf(steam / "steamapps", 1493710, "Proton Experimental")
    acf(steam / "steamapps", 570, "Dota 2", flags=1026)  # still downloading
    acf(other / "steamapps", 413150, "Stardew Valley", flags=6)  # an update is waiting
    (steam / "steamapps" / "appmanifest_9.acf").write_bytes(b"\x00\xff nothing")
    path = str(other).replace("\\", "\\\\")
    (steam / "steamapps" / "libraryfolders.vdf").write_text(
        f'"libraryfolders"\n{{\n\t"0"\n\t{{\n\t\t"path"\t\t"{str(steam)}"\n\t}}\n\t"1"\n\t{{\n\t\t"path"\t\t"{path}"\n\t}}\n\t"2"\n\t{{\n\t\t"path"\t\t"{tmp_path / "unplugged"}"\n\t}}\n}}', encoding="utf-8")
    assert my_games.steam(steam) == [{"Name": "ELDEN RING", "AppID": "steam://rungameid/1245620"}, {"Name": "Stardew Valley", "AppID": "steam://rungameid/413150"}]


def test_no_steam_and_no_epic(tmp_path):
    assert my_games.steam(tmp_path / "none") == [] == my_games.epic(tmp_path / "none")


def test_epics_games(tmp_path):
    def item(name, app, **more):
        (tmp_path / f"{app}.item").write_text(json.dumps({"DisplayName": name, "AppName": app, "CatalogNamespace": "ns", "CatalogItemId": "id", "MainGameAppName": app,
                                                          "AppCategories": ["public", "games", "applications"], "bIsIncompleteInstall": False, **more}), encoding="utf-8")
    item("Rocket League®", "Sugar")
    item("Fall Guys", "0a2d", CatalogNamespace="", CatalogItemId="")
    item("Extra Cars", "Cars", MainGameAppName="Sugar")
    item("Unreal Engine", "UE_5.4", AppCategories=["public", "engines"])
    item("Fortnite", "Fortnite", bIsIncompleteInstall=True)
    item("Odd & Co", "a b&c", CatalogNamespace="")
    (tmp_path / "broken.item").write_text("{", encoding="utf-8")
    (tmp_path / "list.item").write_text("[]", encoding="utf-8")
    assert {g["Name"]: g["AppID"] for g in my_games.epic(tmp_path)} == {
        "Rocket League": "com.epicgames.launcher://apps/ns%3Aid%3ASugar?action=launch&silent=true",
        "Fall Guys": "com.epicgames.launcher://apps/0a2d?action=launch&silent=true",
        "Odd & Co": "com.epicgames.launcher://apps/a%20b%26c?action=launch&silent=true"}


@pytest.fixture
def epics(tmp_path):
    """Epic's folders, with a list of what is installed, and no manifests."""
    data = tmp_path / "Epic/EpicGamesLauncher/Data"
    for f in ("Manifests", "Catalog"):
        (data / f).mkdir(parents=True)
    (tmp_path / "Epic/UnrealEngineLauncher").mkdir()

    def write(installed, catalogue=()):
        rows = []
        for folder, item, app in installed:
            if folder != "Gone":
                (tmp_path / folder).mkdir(exist_ok=True)
            rows.append({"InstallLocation": str(tmp_path / folder), "NamespaceId": "ns", "ItemId": item, "ArtifactId": app, "AppVersion": "1", "AppName": app})
        (tmp_path / "Epic/UnrealEngineLauncher/LauncherInstalled.dat").write_text(json.dumps({"InstallationList": rows}), encoding="utf-8")
        if catalogue:
            (data / "Catalog/catcache.bin").write_bytes(base64.b64encode(json.dumps(list(catalogue)).encode()))
        return data / "Manifests"
    return write


def entry(id, title, kind="games", main="", app="", platform="Windows"):
    return {"id": id, "namespace": "ns", "title": title, "categories": [{"path": kind}, {"path": "applications"}], "mainGameItem": {"namespace": "ns" if main else "", "id": main},
            "releaseInfo": [{"appId": app + "Mac", "platform": ["Mac"]}, {"appId": app, "platform": [platform]}] if app else []}


def epic_address(item, app):
    return f"com.epicgames.launcher://apps/ns%3A{item}%3A{app}?action=launch&silent=true"


def test_epics_games_without_manifests(epics, monkeypatch):
    """The launcher can lose its manifests: its own list still has the games, and its catalogue their names."""
    monkeypatch.setattr(my_games.sys, "platform", "win32")
    folder = epics([("AW2", "w", "abc1"), ("fallguys", "r", "abc2"), ("Fortnite", "content", "abc3"), ("UE_5.4", "u", "UE_5.4"), ("UE_5.5", "u5", "UE_5.5"), ("Gone", "a", "abc4")],
                   [entry("w", "Alan Wake 2"), entry("r", "Fall Guys?"), entry("content", "Fortnite Content", "hidden", main="f"), entry("f", "Fortnite", app="Fortnite"),
                    entry("u", "Unreal Engine", "engines"), entry("a", "Hades")])
    assert {g["Name"]: g["AppID"] for g in my_games.epic(folder)} == {
        "Alan Wake 2": epic_address("w", "abc1"), "Fall Guys": epic_address("r", "abc2"), "Fortnite": epic_address("f", "Fortnite")}


def test_epics_games_without_a_catalogue_are_called_by_their_folder(epics):
    folder = epics([("RocketLeague", "r", "Sugar"), ("UE_5.4", "u", "UE_5.4")])
    assert my_games.epic(folder) == [{"Name": "Rocket League", "AppID": epic_address("r", "Sugar")}]
    assert my_games.find("rocket league", my_games.epic(folder))


def test_an_epic_game_in_both_lists_is_there_once(epics, monkeypatch):
    monkeypatch.setattr(my_games.sys, "platform", "win32")
    folder = epics([("RocketLeague", "r", "Sugar"), ("RocketLeague", "extra", "Cars"), ("Fortnite", "f", "Fortnite")], [entry("extra", "Extra Cars", "addons", main="r"), entry("r", "Rocket League", app="Sugar")])
    for name, app, half in (("Rocket League®", "Sugar", False), ("Fortnite", "Fortnite", True)):
        (folder / f"{app}.item").write_text(json.dumps({"DisplayName": name, "AppName": app, "bIsIncompleteInstall": half}), encoding="utf-8")
    assert [g["Name"] for g in my_games.epic(folder)] == ["Rocket League"]  # and not the half installed one


@pytest.mark.parametrize("broken", [b"", b"{", b"[]", b'{"InstallationList": 5}', b'{"InstallationList": [5, {}]}', b"\xff\xfe"])
def test_epics_broken_files_are_no_games(epics, broken):
    folder = epics([("RocketLeague", "r", "Sugar")])
    (folder.parent / "Catalog/catcache.bin").write_bytes(broken)
    assert len(my_games.epic(folder)) == 1
    (folder.parent.parent.parent / "UnrealEngineLauncher/LauncherInstalled.dat").write_bytes(broken)
    assert my_games.epic(folder) == []


def test_a_game_is_listed_once(monkeypatch):
    monkeypatch.setattr(my_games, "installed", lambda: [{"Name": "The Witcher 3: Wild Hunt", "AppID": "steam://rungameid/292030"}])
    start = [{"Name": "The Witcher 3 Wild Hunt", "AppID": "steam://rungameid/292030"}, {"Name": "Word", "AppID": "word"}, {"Name": "Balatro", "AppID": "steam://rungameid/2"}]
    assert [a["Name"] for a in my_games.with_games(start)] == ["Word", "Balatro", "The Witcher 3: Wild Hunt"]


def test_trouble_with_the_games_leaves_the_apps(monkeypatch):
    monkeypatch.setattr(my_games, "installed", lambda: 1 / 0)
    assert my_games.with_games([{"Name": "Word", "AppID": "word"}]) == [{"Name": "Word", "AppID": "word"}]


# ---------- which one is meant ----------
@pytest.mark.parametrize("said,name", [
    ("elden ring", "Elden Ring"), ("EldenRing", "Elden Ring"), ("GTA 5", "Grand Theft Auto V Enhanced"), ("gta five", "Grand Theft Auto V Enhanced"), ("G.T.A. V", "Grand Theft Auto V Enhanced"),
    ("g t a 5", "Grand Theft Auto V Enhanced"), ("Grand Theft Auto 4", "Grand Theft Auto IV: The Complete Edition"), ("gta", "Grand Theft Auto V Enhanced"),
    ("witcher 3", "The Witcher 3: Wild Hunt"), ("the witcher three", "The Witcher 3: Wild Hunt"), ("cyberpunk", "Cyberpunk 2077"), ("CS2", "Counter-Strike 2"), ("counter strike", "Counter-Strike 2"),
    ("skyrim", "The Elder Scrolls V: Skyrim Special Edition"), ("far cry", "Far Cry 5"), ("Far Cry® five", "Far Cry 5"), ("rdr2", "Red Dead Redemption 2"), ("god of war", "God of War"),
    ("god of war ragnarok", "God of War Ragnarök"), ("no mans sky", "No Man's Sky"), ("repo", "R.E.P.O."), ("hogwarts", "Hogwarts Legacy"), ("black ops 6", "Call of Duty: Black Ops 6"),
    ("GTA 6", None), ("grand theft auto 6", None), ("far cry 6", None), ("heaven", None), ("legacy", None), ("war", None), ("the", None), ("", None), ("5", None), ("spotify", None)])
def test_what_people_call_a_game(said, name):
    assert (my_games.find(said, GAMES) or {}).get("Name") == name


# ---------- through Jarvis ----------
@pytest.fixture
def pc(monkeypatch):
    p = WindowsPC()
    p._apps = [{"Name": "Word", "AppID": "word"}, {"Name": "Spotify", "AppID": "spotify"}, *GAMES]
    p.started, p.played = [], []
    monkeypatch.setattr(p, "_listed", lambda: p._apps)
    monkeypatch.setattr(p, "refresh_apps", lambda: p._apps)
    monkeypatch.setattr(p, "_need_windows", lambda: None)
    monkeypatch.setattr(p, "_start", p.started.append)
    monkeypatch.setattr(p, "play_music", lambda what, *hint: p.played.append(what) or f"Playing {what}.")
    monkeypatch.setattr(p, "windows_now", lambda: {"all": {1}, "front": 1})
    monkeypatch.setattr(p, "missing", lambda apps, was, wait: list(apps))
    monkeypatch.setattr(pc_mod.subprocess, "Popen", lambda args, **k: p.started.append(args[-1]))
    return p


def link(name):
    return next(g["AppID"] for g in GAMES if g["Name"] == name)


@pytest.mark.parametrize("said,name", [
    ("open Elden Ring", "Elden Ring"), ("Hey Jarvis, can you open Elden Ring for me please?", "Elden Ring"), ("launch the Witcher 3", "The Witcher 3: Wild Hunt"), ("fire up GTA 5", "Grand Theft Auto V Enhanced"),
    ("play Cyberpunk", "Cyberpunk 2077"), ("let's play Elden Ring", "Elden Ring"), ("I want to play Skyrim", "The Elder Scrolls V: Skyrim Special Edition"), ("open Elden Ring on Steam", "Elden Ring"),
    ("start Far Cry 5 from Epic Games", "Far Cry 5"), ("open the game Hogwarts Legacy", "Hogwarts Legacy"), ("play It Takes Two", "It Takes Two"), ("open Heaven's Vault", "Heaven's Vault")])
def test_opens_it_with_no_model(pc, said, name):
    b = Brain(load_config(), ask=lambda *a, **k: pytest.fail("asked a model"), actions=ActionRunner(pc, None, settle_seconds=0))
    assert b.instant(said).text == f"Opening {name}." and pc.started == [link(name)] and not pc.played


@pytest.mark.parametrize("said", ["play Heaven", "play Elden Ring on Spotify", "play the Elden Ring soundtrack", "play some Drake"])
def test_music_is_still_music(pc, said):
    ActionRunner(pc, None, settle_seconds=0).quick(said)
    assert pc.played and not pc.started


@pytest.mark.parametrize("said", ["open Elden Ring and Discord", "when does Elden Ring 2 come out", "open the Elden Ring wiki", "close Elden Ring", "open GTA 6", "remind me to play Elden Ring tonight"])
def test_opens_nothing_for_anything_else(pc, said):
    ActionRunner(pc, None, settle_seconds=0).quick(said)
    assert not pc.started


def test_apps_open_as_before(pc):
    assert ActionRunner(pc, None, settle_seconds=0).quick("open Word") == "Opening Word." and pc.started == ["shell:AppsFolder\\word"]


def test_one_that_is_not_here_is_not_swapped_for_another(pc):
    r = ActionRunner(pc, None, settle_seconds=0)
    said = r.run(Plan(actions=[Action("game", "Hades")]))
    assert "couldn't find" in said and "Hades" in said and not pc.started
    with pytest.raises(ActionError):
        pc.open("Grand Theft Auto 6")
    assert not pc.started


def test_a_plan_with_a_game_and_music(pc):
    """A game takes its time to come up, so nothing is said about not seeing it yet."""
    r = ActionRunner(pc, None, settle_seconds=0)
    said = r.run(Plan(say="Opening Elden Ring with your gym playlist.", actions=[Action("game", "elden ring"), Action("play_music", "gym playlist")]))
    assert pc.started == [link("Elden Ring")] and pc.played == ["gym playlist"] and "no sign" not in said


def test_open_works_for_a_game_too(pc):
    """In a pipeline or a mode of the user's: "when I say game time, open Elden Ring and Word"."""
    said = ActionRunner(pc, None, settle_seconds=0).run(Plan(actions=[Action("open", "Elden Ring"), Action("open", "GTA 5")]))
    assert pc.started == [link("Elden Ring"), link("Grand Theft Auto V Enhanced")] and "no sign" not in said


def test_on_a_mac(monkeypatch):
    from jarvis.mac import pc as mac_pc

    opened = []
    monkeypatch.setattr(mac_pc, "installed", lambda: [])
    monkeypatch.setattr(my_games, "installed", lambda: GAMES)
    monkeypatch.setattr(mac_pc.MacPC, "_open", lambda self, *a: opened.append(a))
    assert mac_pc.MacPC().open("elden ring") == "Elden Ring" and opened == [(link("Elden Ring"),)]
