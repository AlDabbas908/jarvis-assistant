"""How the PC is doing: what counts as asking, what he says, closing a program after a yes, and speaking up once."""
import contextlib
import json
import sys
import types
from datetime import datetime, timedelta

import pytest

from jarvis.actions import Action, ActionError, ActionRunner, Plan, planner_prompt
from jarvis.brain import Brain
from jarvis.health import Health, asked, make_health, short, size
from jarvis.readings import GB, App, Card, Disk, Net, Now, Readings, by_process
from jarvis.storage import Storage, add_up, thing

from test_actions import CFG, FakeOutlook, FakePC

UP = Net(online=True, names=True, router=True, ms=14)
CHROME = App("chrome.exe", "Google Chrome", cpu=6, memory=5 * GB, gpu=1, window=True)
GAME = App("GTA6.exe", "GTA VI", cpu=30, memory=12 * GB, gpu=90, game=True, window=True)


def disk(name="C", free=300.0, total=931.0, busy=2.0):
    return Disk(name, f"{name}:\\", total * GB, free * GB, busy)


def now(cpu=12.0, memory=30.0, apps=(CHROME,), disks=None, card=None, days=0.2):
    return Now(cpu, memory, memory * 64 * GB / 100, 64 * GB, card or Card("GeForce RTX 4070", 45, 90, 8.0, 2 * GB, 12 * GB, 0),
               disks or [disk()], list(apps), days)


class FakeReadings:
    def __init__(self, n=None, net=UP, speed=212.0):
        self.n, self._net, self.speed, self.failing = n or now(), net, speed, []

    def now(self, windows=None, seconds=1.0):
        return self.n

    def card(self):
        return self.n.card

    def thermal(self):
        return None

    def disks(self):
        return self.n.disks

    def net(self):
        return self._net

    def download_speed(self):
        return self.speed

    def failing_disks(self):
        return self.failing


class PC(FakePC):
    """Windows closes when asked, unless it is stubborn."""

    def __init__(self, stubborn=False):
        super().__init__()
        self.open_, self.stubborn = ["chrome.exe"], stubborn

    def windows(self):
        return [(1, "A page", p) for p in self.open_]

    def close(self, name):
        self.calls.append(("close", name))
        if not self.stubborn:
            self.open_.remove(f"{name}.exe")


def health(n=None, pc=None, clock=None, **kw):
    readings = kw.pop("readings", None) or FakeReadings(n, kw.pop("net", UP))
    return Health(pc or PC(), readings=readings, now=clock or (lambda: datetime(2026, 12, 22, 17)), settle=0.05, **kw)


def hands(h):
    r = ActionRunner(h.pc, FakeOutlook(), settle_seconds=0)
    r.health = h
    return r


# ---------- asking ----------
@pytest.mark.parametrize("said,kind", [
    ("Why is my PC slow?", "slow"), ("Jarvis, why's my computer so slow right now?", "slow"), ("my pc is lagging", "slow"),
    ("why is everything so laggy", "slow"), ("What's slowing down my PC?", "slow"), ("what's using all my RAM?", "slow"),
    ("why does my game keep freezing", "slow"), ("why is my game stuttering", "slow"), ("what's hogging my CPU", "slow"), ("Why am I lagging?", "slow"),
    ("why was my PC so slow just now?", "earlier"), ("How hot is my graphics card?", "heat"), ("what's my GPU temperature", "heat"),
    ("tell me how hot my graphics card is", "heat"), ("Is my PC overheating?", "heat"), ("what temperature is my GPU at", "heat"),
    ("What's using my storage?", "storage"), ("what's taking up all my space", "storage"), ("what is filling up my C drive?", "storage"),
    ("How can I free up some space?", "storage"), ("why is my disk full", "storage"), ("what's eating all my disk space", "storage"),
    ("How much space do I have left?", "space"), ("how much storage do I have left on my D drive", "space"), ("am I running out of storage", "space"),
    ("Is my internet down?", "internet"), ("is the wifi working", "internet"), ("Is the internet down or is it just me?", "internet"),
    ("am I online", "internet"), ("why is the internet not working", "internet"), ("check if my internet is down", "internet"), ("my internet is down", "internet"),
    ("my internet isn't working", "internet"), ("How fast is my internet?", "speed"), ("run a speed test", "speed"), ("why is my internet so slow", "speed"),
    ("How's my PC doing?", "all"), ("check my PC's health", "all"), ("run a health check", "all"), ("is my computer okay", "all"),
    ("how much RAM am I using", "numbers"), ("what's my CPU usage", "numbers"),
    ("stop warning me about my PC", "warnings off"), ("turn the PC warnings back on", "warnings on")])
def test_what_counts_as_asking(said, kind):
    found = asked(said)
    assert (found and found[0]) == kind


@pytest.mark.parametrize("said", [
    "why is the sky blue", "how hot is it today", "how hot is it in Dubai", "is my mum online", "how fast is a cheetah", "why is my essay so slow to read",
    "what's using the most energy in a house", "open my downloads", "how do computers get slow", "is my homework done", "what's on my calendar", "how much time do I have left",
    "close Chrome", "how's the Jarvis project going", "how much space is there between the stars and us", "what is a graphics card", "restart my PC",
    "why is my PC slow and open Spotify", "how do I make space in my schedule", "how are you", "what's in my bag", "clear my schedule", "my brother is so slow"])
def test_what_does_not(said):
    assert asked(said) is None


def test_the_drive_named_comes_with_it():
    assert asked("what's using my D drive?") == ("storage", "D")
    assert asked("what's filling up the C: drive") == ("storage", "C")


def test_instantly_through_the_whole_of_him_and_nothing_else_takes_it():
    r = hands(health())
    brain = Brain(CFG, ask=lambda *a, **k: pytest.fail("no model needed"), actions=r, claude=None)
    for said, part in [("Why is my PC slow?", "Nothing's straining"), ("How hot is my graphics card?", "45 degrees"), ("Is my internet down?", "The internet's up"),
                       ("How much space do I have left?", "300 gigabytes free"), ("How's my PC doing?", "good shape")]:
        reply = brain.instant(said)
        assert reply and part in reply.spoken, said
    # The speed test takes seconds, so it isn't done where he can't say "one moment".
    assert brain.instant("run a speed test") is None
    d = brain.route("run a speed test")
    assert "212 megabits" in brain.answer("run a speed test", d).spoken


def test_the_planner_has_it_only_when_it_is_on():
    kw = dict(user="sir", name="Jarvis")
    assert "- pc_health:" in planner_prompt("x", health=True, **kw) and "- pc_health:" not in planner_prompt("x", **kw)
    with pytest.raises(ActionError):
        ActionRunner(PC(), None)._do(Action("pc_health", "slow"))
    assert "good shape" in hands(health()).run(Plan(say="Let me see.", actions=[Action("pc_health", "nonsense")]))


# ---------- why it's slow ----------
def test_names_the_program_and_closes_it_only_after_a_yes():
    hog = App("chrome.exe", "Google Chrome", cpu=71, memory=9 * GB, window=True)
    pc = PC()
    r = hands(health(now(cpu=97, apps=[hog]), pc))
    said = r.quick("why is my PC slow?")
    assert said == ("The processor is flat out at 97 percent, and Google Chrome is using 71 percent of it. "
                    "Shall I close Google Chrome? Anything unsaved there may be lost.")
    assert not pc.calls
    assert r.answer_pending("yes please") == "Closed Google Chrome." and pc.calls == [("close", "chrome")]


def test_no_leaves_it_open():
    pc = PC()
    r = hands(health(now(cpu=97, apps=[App("chrome.exe", "Google Chrome", cpu=71, window=True)]), pc))
    r.quick("why is my PC slow?")
    assert "cancelled" in r.answer_pending("no") and not pc.calls


def test_says_so_when_it_stays_open():
    r = hands(health(now(cpu=97, apps=[App("chrome.exe", "Google Chrome", cpu=71, window=True)]), PC(stubborn=True)))
    r.quick("why is my PC slow?")
    assert "still open" in r.answer_pending("yes")


@pytest.mark.parametrize("app", [
    App("MsMpEng.exe", "Windows' virus scanner", cpu=70, window=True), App("explorer.exe", "File Explorer", cpu=70, window=True),
    App("node.exe", "Node", cpu=70), App("jarvis", "me", cpu=70, window=True), App("GTA6.exe", "GTA VI", cpu=70, game=True, window=True)])
def test_never_offers_to_close_windows_a_game_himself_or_what_has_no_window(app):
    said, hog = health(now(cpu=97, apps=[app])).answer("slow")
    assert app.label in said and hog is None


def test_does_not_push_aside_an_email_waiting_for_its_yes():
    r = hands(health(now(cpu=97, apps=[App("chrome.exe", "Google Chrome", cpu=71, window=True)])))
    r._ask("Shall I send it?", lambda: "Sent.", sending=True)
    assert "Shall I close" not in r.quick("why is my PC slow?")
    assert r.answer_pending("send it") == "Sent."


def test_one_program_working_hard_is_worth_saying_below_flat_out():
    said, hog = health(now(cpu=59, apps=[App("render.exe", "Blender", cpu=52, window=True)])).answer("slow")
    assert said == "Blender is working hard, using 52 percent of the processor." and hog.label == "Blender"
    assert "Nothing's straining" in health(now(cpu=50, apps=[App("GTA6.exe", "GTA VI", cpu=45, game=True, window=True)])).answer("slow")[0]


def test_other_steps_are_not_held_up_by_the_offer():
    r = hands(health(now(cpu=97, apps=[App("chrome.exe", "Google Chrome", cpu=71, window=True)])))
    r.run(Plan(actions=[Action("pc_health", "slow"), Action("open", "Spotify")]))
    assert not r.awaiting() and any(c[0] == "open" for c in r.pc.calls)


def test_a_full_memory_a_full_drive_and_a_slow_connection():
    said, hog = health(now(memory=96, apps=[App("Discord.exe", "Discord", memory=30 * GB, window=True)])).answer("slow")
    assert said == "Memory is nearly full, 61 of 64 gigabytes, and Discord has 30 of them." and hog.label == "Discord"
    assert health(now(disks=[disk(free=3)])).answer("slow")[0].startswith("The C drive is nearly full, with 3 gigabytes left.")
    assert "slow to answer" in health(net=Net(ms=400)).answer("slow")[0]
    assert "isn't answering" in health(net=Net(online=False, router=True)).answer("slow")[0]


def test_in_a_game_a_busy_graphics_card_is_normal_but_something_else_on_it_is_not():
    card = Card("GeForce RTX 4070", 70, 90, 99.0)
    said, hog = health(now(apps=[GAME], card=card), playing=lambda: "GTA VI").answer("slow")
    assert "normal in a game" in said and hog is None
    video = App("chrome.exe", "Google Chrome", gpu=14, window=True)
    said, hog = health(now(apps=[GAME, video], card=card), playing=lambda: "GTA VI").answer("slow")
    assert "Google Chrome is taking 14 percent" in said and hog is video


def test_when_nothing_is_wrong_he_says_what_was():
    h = health()
    h.looks.append((datetime(2026, 12, 22, 16, 12).timestamp(), 95.0, 40.0, "Blender", 80.0))
    assert "At 4:12 PM the processor was at 95 percent, mostly Blender." in h.answer("slow")[0]
    assert h.answer("earlier")[0].startswith("At 4:12 PM")
    assert "restart" in health(now(days=14)).answer("slow")[0]


# ---------- heat, internet ----------
@pytest.mark.parametrize("t,how", [(45, "comfortable"), (72, "normal when it's working"), (83, "still inside its limit"), (89, "slowing itself down")])
def test_heat(t, how):
    h = health(now(card=Card("GeForce RTX 4070", t, 90, 50.0, fan=40)))
    assert f"{t} degrees" in h.answer("heat")[0] and how in h.answer("heat")[0]
    assert "processor's temperature" in h.card["text"]


def test_no_card_to_read():
    n = now()
    n.card = None
    assert "can't read any temperatures" in health(n).answer("heat")[0]


@pytest.mark.parametrize("net,part", [
    (UP, "The internet's up, sir, and answering in 14 milliseconds."), (Net(ms=380), "slow to answer"),
    (Net(online=False, names=False, router=True), "your provider"), (Net(online=False, names=False, router=False), "Restarting the router"),
    (Net(online=False, names=False, router=None), "It's down"), (Net(connected=False, online=False), "isn't connected to any network"),
    (Net(names=False, ms=20), "names can't be looked up"), (Net(online=False, sign_in=True), "sign in")])
def test_where_the_internet_stops(net, part):
    h = health(net=net)
    assert part in h.answer("internet")[0] and h.card


def test_speed():
    assert health().answer("speed")[0] == "About 212 megabits a second down, answering in 14 milliseconds. That's plenty for anything, sir."
    assert "didn't answer" in health(readings=FakeReadings(speed=None)).answer("speed")[0]
    assert "down" in health(net=Net(online=False, router=True)).answer("speed")[0]


# ---------- storage ----------
def test_what_a_folder_belongs_to():
    def t(p):
        return thing(tuple(p.split("\\")), "sam")
    assert t("Users") is t("Users\\sam") is t("Users\\sam\\AppData\\Local") is t("Program Files (x86)") is None
    assert t("Users\\sam\\Downloads") == "your Downloads folder" and t("Users\\sam\\.lmstudio") == "lmstudio's data"
    assert t("Users\\sam\\AppData\\Roaming\\Spotify") == "Spotify's data" and t("Users\\sara") == "sara's files"
    assert t("Users\\sam\\AppData\\Local\\Packages\\SpotifyAB.SpotifyMusic_zpd") == "SpotifyMusic's data"
    assert t("SteamLibrary") is t("SteamLibrary\\steamapps") is t("Program Files (x86)\\Steam") is t("SteamLibrary\\steamapps\\common") is None
    assert t("SteamLibrary\\steamapps\\common\\Rust") == t("Program Files (x86)\\Steam\\steamapps\\common\\Rust") == "Rust (game)"
    assert t("Program Files\\Epic Games") is None and t("Program Files\\Epic Games\\Fortnite") == "Fortnite (game)"
    assert t("Windows") == "Windows" and t("$Recycle.Bin") == "the Recycle Bin" and t("Movies") == "the Movies folder"


def test_adding_up_a_drive(tmp_path):
    def put(where, n):
        p = tmp_path / where
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(b"x" * n)
    put("Users/me/Downloads/films/a.mkv", 5000); put("Users/me/Downloads/b.zip", 300)
    put("SteamLibrary/steamapps/common/Rust/data/x.pak", 9000); put("Windows/System32/y.dll", 700)
    put("Temp/z.tmp", 40); put("loose.txt", 7); put("Users/me/notes.txt", 3)
    put("Users/me/AppData/Roaming/NVIDIA/a", 1); put("Users/me/AppData/Local/NVIDIA/DXCache/b", 90)
    (tmp_path / "Users/me/Loop").symlink_to(tmp_path, target_is_directory=True)
    found = add_up(str(tmp_path), home=str(tmp_path / "Users/me"), temp=str(tmp_path / "Temp"))
    sizes = {k: v[0] for k, v in found["things"].items()}
    assert sizes == {"Rust (game)": 9000, "your Downloads folder": 5300, "Windows": 700, "NVIDIA's data": 91, "temporary files": 40, "loose files": 7, "loose files in me": 3}
    assert next(iter(sizes)) == "Rust (game)"
    assert found["things"]["your Downloads folder"][1] == str(tmp_path / "Users/me/Downloads")
    assert found["things"]["your Downloads folder"][2] == {"films": 5000}
    assert found["things"]["NVIDIA's data"][1:] == [str(tmp_path / "Users/me/AppData/Local/NVIDIA"), {"DXCache": 90}]


def test_adding_up_a_mac_counts_nothing_twice(tmp_path, monkeypatch):
    """There "/System/Volumes/Data" is the same disk again, "/Volumes" has the other ones, and a file can be only in iCloud."""
    class Entry:
        def __init__(self, path, size, flags=0):
            self.path, self.name, self.size, self.flags = path, path.rpartition("/")[2], size, flags

        def stat(self, follow_symlinks=True):
            return types.SimpleNamespace(st_size=self.size, st_flags=self.flags)

        def is_dir(self, follow_symlinks=True):
            return not self.size

        def is_symlink(self):
            return False
    files = {"/Users/me/Movies/a.mov": (5000, 0), "/System/Volumes/Data/Users/me/Movies/a.mov": (5000, 0), "/System/Library/b": (700, 0),
             "/Volumes/Stick/c.zip": (9000, 0), "/Users/me/Documents/d.pdf": (30, 0), "/Users/me/Documents/e.pdf": (800, 0x40000000)}

    def scandir(folder):
        top = folder.rstrip("/") + "/"
        inside = {top + p[len(top):].split("/")[0] for p in files if p.startswith(top)}
        return contextlib.nullcontext([Entry(p, *files.get(p, (0,))) for p in inside])
    monkeypatch.setattr("jarvis.storage.os.scandir", scandir)
    found = add_up("/", home="/Users/me")
    assert {k: v[0] for k, v in found["things"].items()} == {"your Movies folder": 5000, "the System folder": 700, "your Documents folder": 30}


THINGS = {"things": {"Rust (game)": [60 * GB, "C:\\Steam\\Rust", {}], "your Downloads folder": [40 * GB, "C:\\Users\\r\\Downloads", {"films": 30 * GB}],
                     "Windows": [30 * GB, "C:\\Windows", {}], "Temp": [2 * GB, "C:\\Temp", {}]}, "files": [[8 * GB, "C:\\big.iso"]]}


def test_storage_is_added_up_behind_and_told_when_ready(tmp_path):
    store = Storage(tmp_path / "s.json", adder=lambda *a, **k: THINGS)
    h, told = health(now(disks=[disk(free=144)]), storage=store), []
    h.announce = lambda text, card=None: told.append((text, card))
    first = h.answer("storage")[0]
    assert "The C drive has 144 gigabytes free of 931 gigabytes" in first and "about a minute" in first
    store.wait(5)
    for _ in range(100):
        if told:
            break
        import time
        time.sleep(0.01)
    text, card = told[0]
    assert "The biggest things on it are Rust at 60 gigabytes, your Downloads folder at 40 gigabytes and Windows at 30 gigabytes." in text
    assert "```chart\nbar GB\nRust: 60.0" in card["text"] and "mostly films (30 GB)" in card["text"] and "never delete" in card["text"]
    # Asked again, also after a restart: straight away.
    h2 = health(now(disks=[disk(free=144)]), storage=Storage(tmp_path / "s.json", adder=lambda *a, **k: pytest.fail("no need")))
    h2.announce = lambda *a, **k: pytest.fail("nothing to tell later")
    assert "Rust at 60 gigabytes" in h2.answer("storage")[0]


def test_what_is_easiest_to_clear_is_said_and_left_to_the_user():
    found = {"things": {"NVIDIA's data": [81 * GB, "C:\\N", {"DXCache": 80 * GB}], "the Recycle Bin": [3 * GB, "C:\\$R", {}]}, "files": [[9 * GB, "C:\\Windows\\MEMORY.DMP"]]}
    h = health(storage=Storage(adder=lambda *a, **k: found))
    assert "The easiest thing to clear is the graphics card's shader cache, which games rebuild: 80 gigabytes." in h.answer("storage")[0]
    assert "- A Windows crash report: 9 GB\n- The Recycle Bin: 3 GB" in h.card["text"]


def test_storage_with_no_way_to_tell_later_waits():
    assert "Rust" in health(storage=Storage(adder=lambda *a, **k: THINGS)).answer("storage")[0]
    assert "can't see a Z drive" in health().answer("storage", "Z")[0]


def test_nothing_here_can_delete_a_file():
    from jarvis import health as h, readings, storage

    for m in (h, readings, storage):
        assert not any(w in open(m.__file__, encoding="utf-8").read() for w in ("os.remove", "unlink", "rmtree", "rmdir", "send2trash", "SHFileOperation"))


# ---------- speaking up ----------
def test_a_drive_nearly_full_is_said_once_until_it_has_been_cleared(tmp_path):
    h = health(path=tmp_path / "h.json")
    full, fine = now(disks=[disk(free=12)]), now()
    assert h.check(full) == ("Something about your PC, sir: the C drive is nearly full, with 12 gigabytes left. "
                             "Ask what's using your storage and I'll show you.")
    assert h.check(full) is None and health(path=tmp_path / "h.json").check(full) is None  # nor after a restart
    assert h.check(now(disks=[disk(free=26)])) is None and h.check(full) is None  # wobbling round the line
    h.check(fine)
    assert "nearly full" in h.check(full)


def test_and_once_more_when_it_is_about_to_run_out():
    h = health()
    h.check(now(disks=[disk(free=12)]))
    assert "only 1 gigabyte left" in h.check(now(disks=[disk(free=1)]))
    assert h.check(now(disks=[disk(free=1)])) is None


@pytest.mark.parametrize("kw", [{"muted": lambda: True}, {"away": lambda: True}, {"playing": lambda: "GTA VI"}, {"clock": lambda: datetime(2026, 12, 22, 23, 30)},
                                {"warn": False}])
def test_it_waits_while_muted_away_playing_or_late(kw):
    h = health(**kw)
    full = now(disks=[disk(free=12)])
    assert h.check(full) is None
    h.muted = h.away = lambda: False
    h.playing, h.now, h.warn = (lambda: None), (lambda: datetime(2026, 12, 23, 9)), True
    assert "nearly full" in h.check(full)  # still true, so said then


def test_memory_and_heat_have_to_last():
    h = health()
    full = now(memory=97, apps=[App("chrome.exe", "Google Chrome", memory=30 * GB)])
    assert [h.check(full) for _ in range(4)] == [None] * 4
    assert "Google Chrome has the most, 30 gigabytes." in h.check(full) and h.check(full) is None
    hot = now(card=Card("GeForce RTX 4070", 89, 90, 99.0))
    h = health()
    assert h.check(hot) is h.check(hot) is None and "89 degrees" in h.check(hot)


def test_heat_in_a_game_is_worded_for_afterwards():
    h = health(playing=lambda: "GTA VI")
    hot = now(card=Card("GeForce RTX 4070", 89, 90, 99.0))
    h.check(hot), h.check(hot)
    assert "your graphics card got to 89 degrees" in h.check(hot)


def test_a_failing_disk_once():
    h = health()
    h.readings.failing = ["KINGSTON SNV2S1000G"]
    assert "KINGSTON SNV2S1000G is failing" in h.check_disks()
    h._disks_checked = None
    assert h.check_disks() is None


def test_warnings_off_and_on_by_voice_are_remembered(tmp_path):
    h = health(path=tmp_path / "h.json")
    assert "No more warnings" in h.answer("warnings off")[0]
    assert not health(path=tmp_path / "h.json").warn
    h.answer("warnings on")
    assert health(path=tmp_path / "h.json").warn


def test_a_saved_warning_does_not_freeze_the_setting(tmp_path):
    health(path=tmp_path / "h.json").check(now(disks=[disk(free=12)]))
    assert "warn" not in json.loads((tmp_path / "h.json").read_text())


def test_told_through_game_mode_and_the_display():
    from jarvis import main as jmain

    said = []
    h = health()
    h.run = lambda: None
    brain = types.SimpleNamespace(actions=types.SimpleNamespace(health=h), stage=None, gaming=None)
    bus = types.SimpleNamespace(muted={"voice": True, "mic": False})
    jmain._watch_health(brain, bus, lambda text, **kw: said.append((text, kw["urgent"])))
    h.announce("The C drive is nearly full.")
    assert said == [("The C drive is nearly full.", False)] and h.muted() and h.playing() is None
    brain.gaming = types.SimpleNamespace(playing="GTA VI")
    assert h.playing() == "GTA VI"


# ---------- readings and words ----------
def test_processes_count_together_and_his_own_as_him():
    before = {1: ("chrome.exe", 0, 10.0, GB), 2: ("chrome.exe", 1, 5.0, GB), 7: ("python.exe", 6, 1.0, GB), 8: ("codex.exe", 7, 0.0, GB), 9: ("a.exe", 0, 3, 1)}
    after = {1: ("chrome.exe", 0, 12.0, GB), 2: ("chrome.exe", 1, 6.0, GB), 7: ("python.exe", 6, 1.5, GB), 8: ("codex.exe", 7, 0.5, GB), 9: ("b.exe", 0, 90, 1)}
    apps = {a.name: a for a in Readings._apps(before, after, 1.0, {1: 20.0, 2: 5.0}, me=7, processors=4)}
    assert apps["chrome.exe"].cpu == 75 and apps["chrome.exe"].memory == 2 * GB and apps["chrome.exe"].gpu == 25
    assert apps["jarvis"].cpu == 25 and "python.exe" not in apps and "codex.exe" not in apps
    assert apps["b.exe"].cpu == 0  # the number was used again by a new program


def test_a_program_uses_the_card_as_much_as_its_busiest_engine():
    assert by_process({"pid_5_luid_0_phys_0_eng_0_engtype_3D": 30.0, "pid_5_luid_0_phys_0_eng_1_engtype_3D": 10.0,
                       "pid_5_luid_0_phys_0_eng_2_engtype_VideoDecode": 25.0, "junk": 1.0}) == {5: 40.0}


def test_reading_this_very_machine():
    r = Readings()
    n = r.now(0.1)
    assert n.memory_total > 0 and n.apps and 0 <= n.cpu <= 100
    h = Health(PC(), readings=r)
    h.look()
    h.look()
    assert len(h.looks) == 1


@pytest.mark.skipif(sys.platform != "win32", reason="asks Windows")
def test_all_programs_in_one_question():
    import os

    from jarvis.readings import _snapshot

    name, parent, spent, memory = _snapshot()[os.getpid()]
    assert name.lower().startswith("python") and parent == os.getppid() and spent > 0 and memory > 1e6


def test_sizes():
    assert [size(x * GB) for x in (144.4, 2.5, 1, 9.96, 3725.9)] == ["144 gigabytes", "2.5 gigabytes", "1 gigabyte", "10 gigabytes", "3.6 terabytes"]
    assert size(300 * 2 ** 20) == "300 megabytes" and short(144.4 * GB) == "144 GB" and short(3725.9 * GB) == "3.6 TB"


def test_settings():
    cfg = types.SimpleNamespace(raw={}, codex={}, path=lambda p: __import__("pathlib").Path(p))
    assert make_health(cfg, PC()).warn
    cfg.raw = {"health": {"warnings": False, "disk_space_gb": 50}}
    h = make_health(cfg, PC())
    assert not h.warn and h._low(disk(free=40)) and not h._low(disk(free=60))
    cfg.raw = {"health": {"enabled": False}}
    assert make_health(cfg, PC()) is None
