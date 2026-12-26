"""Finding an app in the official lists and having winget or Homebrew install it. No list is fetched and nothing is installed."""
import json
import sqlite3
import sys
import threading
import zipfile
from types import SimpleNamespace

import pytest

from jarvis.actions.pc import ActionError
from jarvis.app_catalogue import BREW, WINGET, App, Catalogue, valid
from jarvis.app_installer import DONE, FAILED, RESTART, STOPPED, THERE, Installer, _Ran, _run

PACKAGES = [("OBSProject.OBSStudio", "OBS Studio", "obs", "33.0.3"), ("OBSProject.OBSStudio.Beta", "OBS Studio (Beta)", "obs", "34"), ("Discord.Discord", "Discord", "discord", "1.0.9"), ("Discord.Discord.Canary", "Discord Canary", "discord", "1.0.99"),
            ("Mozilla.Firefox", "Mozilla Firefox (en-US)", "firefox", "162"), ("Mozilla.Firefox.af", "Mozilla Firefox (af)", "firefox", "162"), ("Zoom.Zoom.EXE", "Zoom Workplace", None, "7.3.0 (55624)"),
            ("Acme.Sketchpad", "Sketchpad", None, "1"), ("Other.Sketchpad", "Sketchpad", None, "2"), ("Hex.MirrorForPhotoshop", "Mirror for Photoshop", None, "1"), ("Google.Chrome", "Google Chrome", "chrome", "159"),
            ("Python.Python.3.12", "Python 3.12", "python", "3.12.10"), ("RamenSoftware.7+TaskbarTweaker", "7+ Taskbar Tweaker", None, "5.15.4"), ("Obsidian.Obsidian", "Obsidian", "obsidian", "1.15.1"), ("Ubisoft.Connect", "Ubisoft Connect", None, "175.4")]
CASKS = [{"token": "obs", "name": ["OBS"], "version": "33.0.3,5", "artifacts": [{"app": ["OBS.app"]}]}, {"token": "obs@beta", "name": ["OBS"], "version": "34", "artifacts": [{"app": ["OBS.app"]}]},
         {"token": "zoom", "name": ["Zoom"], "version": "7", "artifacts": [{"pkg": ["Zoom.pkg"]}]}, {"token": "gone", "name": ["Gone"], "version": "1", "artifacts": [], "disabled": True},
         {"token": "google-chrome", "name": ["Google Chrome"], "version": "159", "artifacts": [{"app": ["Google Chrome.app"]}]}]


def fetch(url, to):
    if url == BREW:
        return to.write_text(json.dumps(CASKS), encoding="utf-8")
    assert url == WINGET
    file = to.with_name("made.db")
    d = sqlite3.connect(file)
    d.execute("create table packages(id, name, moniker, latest_version)")
    d.executemany("insert into packages values(?, ?, ?, ?)", PACKAGES)
    d.commit()
    d.close()
    with zipfile.ZipFile(to, "w") as z:
        z.write(file, "Public/index.db")
    file.unlink()


def catalogue(tmp_path, mac=False, **more):
    return Catalogue(tmp_path, mac=mac, fetch=more.pop("fetch", fetch), store=more.pop("store", lambda name: []), **more)


def ids(apps):
    return [a.id for a in apps]


# ---------- which app is meant ----------
@pytest.mark.parametrize("said, id", [("OBS", "OBSProject.OBSStudio"), ("obs studio", "OBSProject.OBSStudio"), ("Discord", "Discord.Discord"), ("discord canary", "Discord.Discord.Canary"), ("firefox", "Mozilla.Firefox"),
                                      ("zoom", "Zoom.Zoom.EXE"), ("chrome", "Google.Chrome")])
def test_the_ordinary_one_is_found(tmp_path, said, id):
    assert ids(catalogue(tmp_path).find(said)) == [id]


def test_two_makers_of_one_name_are_both_given_and_a_likeness_never_counts_as_found(tmp_path):
    c = catalogue(tmp_path)
    assert ids(c.find("sketchpad")) == ["Acme.Sketchpad", "Other.Sketchpad"]
    assert c.find("photoshop") == [] and ids(c.like("photoshop")) == ["Hex.MirrorForPhotoshop"]
    assert c.find("") == c.like("") == []


def test_the_store_is_asked_last_and_only_an_exact_name_counts(tmp_path):
    asked = []

    def store(name):
        asked.append(name)
        return [{"PackageIdentifier": "9NKSQGP7F2NH", "PackageName": "WhatsApp", "Publisher": "WhatsApp Inc."}, {"PackageIdentifier": "9AAAAAAAAAA1", "PackageName": "WhatsApp Pro Tools", "Publisher": "Someone"},
                {"PackageIdentifier": "--override", "PackageName": "WhatsApp", "Publisher": "Someone"}]
    c = catalogue(tmp_path, store=store)
    assert c.find("obs") and not asked
    assert c.find("whats app") == [App("9NKSQGP7F2NH", "msstore", "WhatsApp", "", "WhatsApp Inc.")] and asked == ["whatsapp"]


def test_on_a_mac_homebrews_list_is_used(tmp_path):
    c = catalogue(tmp_path, mac=True)
    assert ids(c.find("OBS")) == ["obs"] and c.find("obs")[0].version == "33.0.3" and ids(c.find("chrome")) == ["google-chrome"]
    assert c.find("zoom")[0].password and not c.find("obs")[0].password and c.find("gone") == []


def test_the_list_is_kept_a_day_and_an_old_one_does_without_internet(tmp_path):
    fetched = []

    def counting(url, to):
        fetched.append(url)
        if len(fetched) > 1:
            raise OSError("offline")
        fetch(url, to)
    at = [0.0]
    c = catalogue(tmp_path, fetch=counting, now=lambda: at[0])
    at[0] = __import__("time").time() + 1
    assert c.find("obs") and c.find("discord") and len(fetched) == 1
    at[0] += 2 * 24 * 3600
    assert c.find("obs") and c.find("discord") and len(fetched) == 2  # and it isn't tried again at every name
    with pytest.raises(ActionError):
        catalogue(tmp_path / "new", fetch=lambda *a: (_ for _ in ()).throw(OSError())).find("obs")


def test_a_broken_list_doesnt_take_the_place_of_a_good_one(tmp_path):
    assert catalogue(tmp_path).find("obs")
    late = __import__("time").time() + 2 * 24 * 3600
    assert catalogue(tmp_path, fetch=lambda url, to: to.write_bytes(b"<html>"), now=lambda: late).find("obs")
    assert sorted(p.name for p in tmp_path.iterdir()) == ["winget.db"]


# ---------- winget and Homebrew ----------
LIST = """\r   - \r   \\ \r
Name                       Id                                               Version         Available       Quelle
----------------------------------------------------------------------------------------------------------------
3D Viewer                  MSIX\\Microsoft.Microsoft3DViewer_7.2_x64__8we    7.2
Armoury Crate              MSIX\\B9ECED6F.ArmouryCrate_6.7.8.0_x64__qmb      6.7.8.0
9 Kings                    ARP\\Machine\\X64\\Steam App 2784470                Unknown
7+ Taskbar Tweaker v5.15.4 RamenSoftware.7+TaskbarTweaker                   5.15.4                          winget
Zoom Workplace             Zoom.Zoom.EXE                                    7.2.5 (51704)   7.3.0 (55624)   winget
Ubisoft Connect            Ubisoft.Connect                                  < 175.4.0       175.4.0         winget
WhatsApp                   9NKSQGP7F2NH                                     2.26.1                          msstore
OBS Studio                 OBSProject.OBSSt…                                32.0            33.0.3          winget
"""
UPGRADE = """Name            Id                 Version                   Available
----------------------------------------------------------------------------
Obsidian        Obsidian.Obsidian  1.13.7                    1.15.1
Zoom Workplace  Zoom.Zoom.EXE      7.2.5 (51704)             7.3.0 (55624)
Ubisoft Connect Ubisoft.Connect    < 175.4.0.13459           175.4.0.13459
3 upgrades available.

These have an upgrade, but have to be named:
Name    Id              Version Available
-----------------------------------------
Discord Discord.Discord 1.0.1   1.0.9
"""


class Tool:
    """winget or Homebrew, as told."""

    def __init__(self, code=0, said=""):
        self.code, self.said, self.calls, self.stops = code, said, [], []

    def __call__(self, command, stop=None, timeout=0, env=None):
        self.calls.append(command[1:])
        return _Ran(self.code, [s for line in self.said.splitlines() if (s := line.strip())])


def installer(tmp_path, tool, mac=False):
    return Installer(catalogue(tmp_path, mac=mac), run=tool, tool="tool")


def test_what_is_installed_whatever_language_the_table_is_in(tmp_path):
    found = {a.name: a for a in installer(tmp_path, Tool(said=LIST)).installed()}
    assert set(found) == {"Armoury Crate", "9 Kings", "7+ Taskbar Tweaker", "Zoom Workplace", "Ubisoft Connect", "WhatsApp", "OBS Studio"}
    assert (found["Zoom Workplace"].id, found["Zoom Workplace"].version, found["Zoom Workplace"].source) == ("Zoom.Zoom.EXE", "7.2.5 (51704)", "winget")
    assert found["WhatsApp"].source == "msstore" and found["9 Kings"].id == found["Armoury Crate"].id == ""
    assert found["OBS Studio"].id == "OBSProject.OBSStudio" and found["Ubisoft Connect"].version == "175.4.0"  # cut short, and no other begins that way


def test_what_has_a_newer_version(tmp_path):
    found = {u.app.id: (u.app.version, u.to, u.by_itself) for u in installer(tmp_path, Tool(said=UPGRADE)).updates()}
    assert found == {"Obsidian.Obsidian": ("1.13.7", "1.15.1", False), "Zoom.Zoom.EXE": ("7.2.5 (51704)", "7.3.0 (55624)", False),
                     "Ubisoft.Connect": ("175.4.0.13459", "175.4.0.13459", False), "Discord.Discord": ("1.0.1", "1.0.9", True)}
    assert installer(tmp_path, Tool(0x8A15002B)).updates() == []
    with pytest.raises(ActionError, match="couldn't reach the list"):
        installer(tmp_path, Tool(0x8A150045)).updates()


OBS = App("OBSProject.OBSStudio", "winget", "OBS Studio")


@pytest.mark.parametrize("code, status, why", [(0, DONE, ""), (0x8A150061, THERE, ""), (0x8A150109, RESTART, ""), (0x8A150011, FAILED, "didn't match"), (0x8A15010C, FAILED, "permission"), (1603, FAILED, "0x00000643")])
def test_what_came_of_an_install(tmp_path, code, status, why):
    tool = Tool(code)
    result = installer(tmp_path, tool).install(OBS)
    assert result.status == status and why in result.why and result.ok is (status != FAILED)
    call = tool.calls[0]
    assert call[:2] == ["install", "--no-upgrade"] and call[call.index("--id") + 1] == OBS.id and "--exact" in call and call[call.index("--source") + 1] == "winget"
    assert not {"--force", "--ignore-security-hash", "--override", "--custom", "--allow-reboot"} & set(call)


@pytest.mark.parametrize("app", [App("", ""), App("--manifest", "winget"), App("C:\\evil.yaml", "winget"), App("a.b --override x", "winget"), App("OBSProject.OBSStudio", "evil"), App("someone/tap/obs", "brew"), App("obs", "brew")])
def test_only_what_is_written_like_a_list_entry_is_handed_on(tmp_path, app):
    tool = Tool()
    assert installer(tmp_path, tool).install(app).status == FAILED and not tool.calls
    assert valid(OBS) and valid(App("9NKSQGP7F2NH", "msstore")) and valid(App("obs@beta", "brew")) and valid(App("RamenSoftware.7+TaskbarTweaker", "winget"))


def test_stopped_before_it_began(tmp_path):
    stop, tool = threading.Event(), Tool()
    stop.set()
    assert installer(tmp_path, tool).install(OBS, stop).status == STOPPED and not tool.calls


@pytest.mark.parametrize("said, stopped", [("Downloading https://example.com/obs.exe", True), ("Downloading https://example.com/obs.exe\\nStarting the setup", False)])
def test_a_download_is_stopped_but_a_setup_is_left_to_finish(said, stopped):
    stop = threading.Event()
    timer = threading.Timer(1.2, stop.set)
    timer.start()
    ran = _run([sys.executable, "-c", f"import time; print('{said}', flush=True); time.sleep(2.5)"], stop=stop, timeout=200)
    timer.cancel()
    assert ran.stopped is stopped and ran.code == (None if stopped else 0)


def test_on_a_mac(tmp_path, monkeypatch):
    zoom = App("zoom", "brew", "Zoom", password=True)
    tool = Tool()
    apps = installer(tmp_path, tool, mac=True)
    assert "brew install --cask zoom" in apps.install(zoom).why and not tool.calls
    assert apps.install(App("obs", "brew")).status == DONE and tool.calls == [["install", "--cask", "obs"]]
    for code, said, status, why in ((0, "Warning: Not upgrading obs, the latest version is already installed", THERE, ""), (1, "Error: It seems there is already an App at '/Applications/OBS.app'.", THERE, ""),
                                    (1, "sudo: a terminal is required to read the password", FAILED, "password"), (1, "Error: SHA256 mismatch", FAILED, "didn't match"), (1, "curl: (6) Could not resolve", FAILED, "download"), (1, "?", FAILED, "gave up")):
        result = installer(tmp_path, Tool(code, said), mac=True).install(App("obs", "brew"))
        assert result.status == status and why in result.why
    out = json.dumps({"formulae": [], "casks": [{"name": "obs", "installed_versions": ["32.0"], "current_version": "33.0.3,5"}, {"name": "someone/tap/x", "installed_versions": ["1"], "current_version": "2"}]}, indent=1)
    assert [(u.app.id, u.app.version, u.to) for u in installer(tmp_path, Tool(said="Updating...\n" + out), mac=True).updates()] == [("obs", "32.0", "33.0.3")]
    monkeypatch.setattr("jarvis.mac.pc.installed", lambda: [{"Name": "OBS", "AppID": "/Applications/OBS.app"}, {"Name": "Google Chrome", "AppID": "/Applications/Google Chrome.app"}, {"Name": "Own", "AppID": "/Applications/Own.app"}, {"Name": "Finder", "AppID": "/System/Library/CoreServices/Finder.app"}])
    assert [(a.name, a.id) for a in installer(tmp_path, Tool(said="obs 32.0,4"), mac=True).installed()] == [("Google Chrome", "google-chrome"), ("OBS", "obs"), ("Own", "")]


def test_without_winget_he_says_where_to_get_it(tmp_path, monkeypatch):
    monkeypatch.setattr("shutil.which", lambda name: None)
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    with pytest.raises(ActionError, match="App Installer"):
        Installer(catalogue(tmp_path)).installed()
