"""What changed on the PC: two looks compared, dates out of Windows' own lists, and switches turned back in a made-up registry."""
import plistlib
import struct
from datetime import datetime, timedelta, timezone

import pytest

from jarvis import changed, pc_state
from jarvis.actions.pc import ActionError
from jarvis.changed import compare, understand, when
from jarvis.changed_back import Back, question
from jarvis.pc_state import _CLASS, _CV, _POWER, _PROXY, APPROVED, Change, Mac, Windows, label, nvidia, start_name, unnumbered, updates_in

NOW = datetime(2026, 1, 7, 15, 0)  # a Wednesday
BALANCED, SAVER = "381b4222-f694-41f0-9685-ff5bb260df2e", "a1841308-3541-4fab-bc81-f71556f20b4a"
SCREEN = r"\\.\DISPLAY1|GSM5B09"

DEVICE = SCREEN.partition("|")[0]


class Registry:
    """{(hive, key): {name: value}}"""

    def __init__(self):
        self.at, self.wrote, self.locked = {}, {}, set()

    def values(self, hive, key):
        return dict(self.at.get((hive, key), {}))

    def keys(self, hive, key):
        return sorted({k[len(key) + 1:].split("\\")[0] for h, k in self.at if h == hive and k.startswith(key + "\\")})

    def written(self, hive, key):
        return self.wrote.get(key.rsplit("\\", 1)[-1])

    def put(self, hive, key, name, value):
        if hive in self.locked:
            raise PermissionError
        self.set(hive, key, **{name: value})

    def set(self, hive, key, **values):
        d = self.at.setdefault((hive, key), {})
        for k, v in values.items():
            d.pop(k, None) if v is None else d.update({k: v})

    def program(self, sub, name, version, at, date="", **more):
        self.set("HKLM", rf"{_CV}\Uninstall\{sub}", DisplayName=name, DisplayVersion=version, InstallDate=date, **more)
        self.wrote[sub] = at


def pc(tmp_path):
    r = Registry()
    r.program("chrome", "Google Chrome", "150.0.1", NOW - timedelta(days=30), "20251208")
    r.program("{GPU}_Display.Driver", "NVIDIA Graphics Driver 600.10", "600.10", NOW - timedelta(days=30), "20251208")
    r.set("HKCU", _CV + r"\Run", Steam="x", Discord="y")
    r.set("HKCU", APPROVED + r"\Run", Discord=b"\x03" + bytes(11))
    r.set("HKLM", _POWER, ActivePowerScheme=BALANCED)
    r.set("HKCU", _PROXY, ProxyEnable=0)
    w = Windows(r, tmp_path / "INF")
    w.games = lambda: {"1": ["Raft", str(int((NOW - timedelta(days=20)).timestamp()))]}
    w.windows_updates = lambda since: list(w.updates)
    w._links = lambda: []
    w.updates = []
    return w


@pytest.fixture
def brain(tmp_path, monkeypatch):
    from live_tasks import make

    b = make(tmp_path, "claude", ask=lambda *a, **k: pytest.fail("no model for this"))[0]
    screens = {SCREEN: "2560 by 1440 at 165 hertz"}
    monkeypatch.setattr(pc_state, "screen_modes", lambda: dict(screens))
    c = b.changed
    c.state, c.clock = pc(tmp_path), NOW
    c.now = lambda: c.clock
    c.screens = screens

    def run(args, **k):
        assert args[:2] == ["powercfg", "/setactive"]
        c.state.registry.set("HKLM", _POWER, ActivePowerScheme=args[2])
    c.back = Back(c.state.registry, run=run, screens=lambda: dict(screens))
    return b


def say(b, text):
    answer = b.instant(text)
    assert answer is not None, text
    return answer.text


def watched(b, days=5):
    """He first looked some days ago."""
    b.changed.clock = NOW - timedelta(days=days)
    b.changed.look()
    b.changed.clock = NOW


# ---------- what is asked ----------
@pytest.mark.parametrize("text, kind, days", [
    ("What changed on my PC since yesterday?", "all", 1), ("Jarvis, what's changed on my computer this week?", "all", 3), ("My PC was fine yesterday", "fine", 1),
    ("My PC was working perfectly fine on Monday but now it's slow", "fine", 2), ("Why has my PC been so slow since yesterday?", "fine", 1),
    ("my games were running smoothly last week", "fine", 10), ("yesterday my internet was fine", "fine", 1), ("My computer has been laggy for 3 days", "fine", 3),
    ("Did Windows update last night?", "windows", 1), ("Has Windows updated recently?", "windows", 7), ("What was installed since Monday?", "program", 2),
    ("Did anything install itself yesterday?", "program", 1), ("Did my graphics drivers update this week?", "driver", 3), ("what changed since tuesday on my pc", "all", 1),
    ("what has been installed on my pc in the last two weeks", "program", 14), ("what apps were installed yesterday", "program", 1), ("everything was fine yesterday but now my pc is slow", "fine", 1), ("When did Windows last update?", "last", 60), ("my pc was fine before the weekend", "fine", 5)])
def test_understood(text, kind, days):
    got = understand(text, NOW)
    assert got and got[0] == kind and NOW.date() - got[1].date() == timedelta(days=days), got


@pytest.mark.parametrize("text", [
    "I was fine yesterday", "the weather was fine yesterday", "my printer was fine yesterday", "the printer worked yesterday",
    "What changed?", "what changed in my essay since yesterday", "it was fine yesterday", "my day was fine yesterday", "What did you change today?", "why is my PC slow?",
    "my PC was fine", "Install OBS", "update all my apps", "what's new in this version", "my computer science IA was fine yesterday", "my pc was fine until omar broke it",
    "did omar update you yesterday", "what changed in my revision plan", "my pc was stolen yesterday", "update windows", "my game was yesterday", "what was added to my calendar yesterday",
    "what apps are installed on my computer", "what's installed on my pc", "what was added yesterday", "everything was fine yesterday", "everything was great today"])
def test_left_to_others(text):
    assert understand(text, NOW) is None


def test_times():
    assert when("", NOW)[1] == "in the last week"
    assert when("since yesterday", NOW) == (datetime(2026, 1, 6), "since yesterday")
    assert when("in the last 3 days", NOW) == (datetime(2026, 1, 4), "in the last 3 days")
    assert when("in the last hour", NOW)[0] == NOW - timedelta(hours=1)
    assert when("since the football", NOW) is None


# ---------- reading ----------
def test_names_out_of_the_registry():
    assert unnumbered("NVIDIA App 11.0.9.603", "11.0.9.603") == "NVIDIA App" and unnumbered("7-Zip 25.01 (x64)", "25.01") == "7-Zip"
    assert start_name("GoogleChromeAutoLaunch_4E45AB") == "Google Chrome" and start_name("EpicGamesLauncher") == "Epic Games Launcher" and start_name("OneDrive") == "OneDrive"
    assert nvidia("32.0.16.2147") == "621.47" and nvidia("10.1.46.5") != "" and nvidia("1.4.6") == "1.4.6"
    assert label("Bad\u202ename | `x` <b>\n") == "Bad name x b" and label("Intel(R) Wi-Fi®") == "Intel Wi-Fi"
    assert len(label("word " * 40)) <= 60


def test_windows_updates_leave_out_the_daily_lists():
    rows = [{"t": "Security Intelligence Update for Microsoft Defender Antivirus - KB2267602", "d": "2026-01-06T10:00:00", "o": 1, "r": 2},
            {"t": "9NBLGGH4NNS1-Microsoft.DesktopAppInstaller", "d": "2026-01-06T10:00:00", "o": 1, "r": 2},
            {"t": "2026-01 Cumulative Update for Windows 10 Version 22H2 for x64-based Systems (KB5143583)", "d": "2026-01-06T10:00:00", "o": 1, "r": 2},
            {"t": "2026-01 Cumulative Update for .NET Framework 3.5 (KB5139773)", "d": "2026-01-06T10:00:00", "o": 1, "r": 4}, {"t": "Half", "d": "2026-01-06T10:00:00", "o": 1, "r": 1}]
    found = updates_in(rows)
    assert [(c.name, c.what) for c in found] == [("the January Windows update", "added"), ("the January .NET update", "failed")]
    assert found[0].when == datetime(2026, 1, 6, 10, tzinfo=timezone.utc).astimezone().replace(tzinfo=None)


def test_what_windows_dated(tmp_path):
    w = pc(tmp_path)
    r = w.registry
    r.program("new", "OBS Studio", "32.0", NOW - timedelta(hours=3), NOW.strftime("%Y%m%d"))
    r.program("day", "Zoom", "7", NOW - timedelta(days=90), (NOW - timedelta(days=1)).strftime("%Y%m%d"))
    r.program("part", "Hidden part", "1", NOW, NOW.strftime("%Y%m%d"), SystemComponent=1)
    for i in range(3):  # a launcher going over its list
        r.program(f"epic{i}", f"Epic game {i}", "", NOW - timedelta(hours=1))
    r.set("HKCU", APPROVED + r"\Run", Steam=b"\x03\0\0\0" + struct.pack("<Q", int(((NOW - timedelta(hours=2)).astimezone() - datetime(1601, 1, 1, tzinfo=timezone.utc)).total_seconds()) * 10 ** 7))
    (tmp_path / "INF").mkdir()
    (tmp_path / "INF/oem3.inf").write_text('[Version]\nClass=Net\nProvider=%Me%\nDriverVer = 01/02/2026,24.1.2\n[Strings]\nMe = "Intel Corporation"\n', encoding="utf-16")
    found = {c.name: c for c in w.dated(NOW - timedelta(days=2))}
    assert set(found) == {"OBS Studio", "Zoom", "Steam", "Intel network driver"}
    assert found["Zoom"].day and not found["OBS Studio"].day and found["Steam"].what == "off" and found["Steam"].when == NOW - timedelta(hours=2)
    assert found["Intel network driver"].now == "24.1.2"


def test_a_list_that_cant_be_read_isnt_taken_for_gone(tmp_path):
    w = pc(tmp_path)
    before = w.look()
    w.registry.keys = lambda hive, key: (_ for _ in ()).throw(PermissionError("no"))
    after = w.look()
    assert "programs" not in after and compare(before, after, "2026-01-01T00:00:00", NOW.isoformat()) == []
    many = {"programs": {str(i): [str(i), "1"] for i in range(20)}}
    assert "programs" not in changed._whole(many, {"programs": {"1": ["1", "1"]}})


def test_drivers_and_services(tmp_path):
    w = pc(tmp_path)
    r = w.registry
    r.set("HKLM", _CLASS + r"\{4d36e968-e325-11ce-bfc1-08002be10318}\0000", DriverDesc="NVIDIA GeForce RTX 4070", ProviderName="NVIDIA", DriverVersion="32.0.16.2147")
    r.set("HKLM", _CLASS + r"\{x}\0001", DriverDesc="Generic", ProviderName="Microsoft", DriverVersion="10.0")
    assert list(w.drivers().values()) == [["NVIDIA GeForce RTX 4070", "621.47"]]
    base = r"SYSTEM\CurrentControlSet\Services"
    r.set("HKLM", rf"{base}\AnyDesk", Start=2, Type=16, ImagePath=r'"C:\Program Files\AnyDesk.exe" --service', DisplayName="AnyDesk Service")
    r.set("HKLM", rf"{base}\Upd160.0.1.2", Start=2, Type=16, ImagePath=r"C:\Program Files\u.exe", DisplayName="Updater")
    r.set("HKLM", rf"{base}\Dhcp", Start=2, Type=32, ImagePath=r"%SystemRoot%\system32\svchost.exe -k", DisplayName="@x,-1")
    r.set("HKLM", rf"{base}\Manual", Start=3, Type=16, ImagePath=r"C:\a.exe")
    assert set(w.services()) == {"anydesk", "upd"}


def test_a_mac(tmp_path):
    app = tmp_path / "Applications/Notion.app/Contents"
    app.mkdir(parents=True)
    (app / "Info.plist").write_bytes(plistlib.dumps({"CFBundleShortVersionString": "4.1"}))
    receipts = tmp_path / "Library/Receipts"
    receipts.mkdir(parents=True)
    (tmp_path / "Library/LaunchAgents").mkdir()
    (tmp_path / "Library/LaunchAgents/com.spotify.webhelper.plist").write_bytes(b"")
    at = datetime.now().replace(microsecond=0)
    utc = at.astimezone(timezone.utc).replace(tzinfo=None)
    (receipts / "InstallHistory.plist").write_bytes(plistlib.dumps([{"date": utc, "displayName": "macOS 26.2", "displayVersion": "26.2"}, {"date": utc, "displayName": "XProtectPlistConfigData"}]))
    m = Mac(tmp_path, tmp_path / "home")
    assert m.look() == {"programs": {"notion": ["Notion", "4.1"]}, "starts": {"all|LaunchAgents|com.spotify.webhelper": ["spotify webhelper", "on"]}}
    assert [(c.kind, c.name, c.when) for c in m.dated(at - timedelta(days=1))] == [("windows", "macOS 26.2", at)]


# ---------- telling ----------
def test_fine_yesterday(brain):
    watched(brain, 1)
    r = brain.changed.state.registry
    r.program("{GPU}_Display.Driver", "NVIDIA Graphics Driver 621.47", "621.47", NOW - timedelta(hours=5), NOW.strftime("%Y%m%d"))
    r.program("chrome", "Google Chrome", "151.0.0", NOW - timedelta(hours=4), NOW.strftime("%Y%m%d"))
    r.program("obs", "OBS Studio", "32.0", NOW - timedelta(hours=3), NOW.strftime("%Y%m%d"))
    r.set("HKCU", _CV + r"\Run", Overwolf="z")
    said = say(brain, "My PC was fine yesterday")
    assert said.startswith("Since yesterday, sir: The NVIDIA graphics driver went from 600.10 to 621.47 today at 10 AM. Overwolf now starts with your PC. ")
    assert "OBS Studio was installed today at 12 PM" in said and "One smaller thing is on your display" in said and "The first of those is where I'd look first" in said
    assert said.endswith("Shall I stop Overwolf starting with your PC?")
    card = brain.stage.card
    assert card["private"] and "Google Chrome was updated" in card["text"] and "Device Manager" in card["text"] and "| I can |" in card["text"]
    assert say(brain, "yes") == "I've stopped Overwolf starting with your PC, sir."
    assert r.values("HKCU", APPROVED + r"\Run")["Overwolf"][0] == 3 and "Put back" in changed.where(next(c for c in brain.changed.changes if c.name == "Overwolf"))
    assert "Overwolf" in say(brain, "what did you do today?")
    brain.changed.look()
    assert sum(c.name == "Overwolf" for c in brain.changed.changes) == 1  # his own doing isn't news
    say(brain, "undo that")
    assert "Overwolf" not in r.values("HKCU", APPROVED + r"\Run")
    brain.changed.look()
    assert sum(c.name == "Overwolf" for c in brain.changed.changes) == 1


def test_no_leaves_everything(brain):
    watched(brain)
    r = brain.changed.state.registry
    r.set("HKLM", _POWER, ActivePowerScheme=SAVER)
    said = say(brain, "why has my PC been slow since yesterday?")
    assert "Your power plan went from Balanced to Power saver" in said and said.endswith("Shall I go back to the Balanced plan?")
    say(brain, "no")
    assert r.values("HKLM", _POWER)["ActivePowerScheme"] == SAVER
    assert say(brain, "put the power plan back") == "I've put your power plan back to Balanced, sir." and r.values("HKLM", _POWER)["ActivePowerScheme"] == BALANCED


def test_one_at_a_time(brain):
    watched(brain)
    r = brain.changed.state.registry
    r.set("HKLM", _POWER, ActivePowerScheme=SAVER)
    r.set("HKCU", _PROXY, ProxyEnable=1)
    first = say(brain, "my internet was fine yesterday")
    assert first.endswith("Shall I switch the internet proxy off again?")
    assert say(brain, "yes").endswith("I can put your power plan back too: say, put the power plan back.") and not brain.actions.awaiting()
    assert r.values("HKCU", _PROXY)["ProxyEnable"] == 0 and r.values("HKLM", _POWER)["ActivePowerScheme"] == SAVER
    say(brain, "put the power plan back")
    assert r.values("HKLM", _POWER)["ActivePowerScheme"] == BALANCED


def test_a_setting_is_not_offered_back_when_nothing_is_wrong(brain):
    watched(brain)
    brain.changed.state.registry.set("HKLM", _POWER, ActivePowerScheme=SAVER)
    assert "Shall I" not in say(brain, "what changed on my PC this week?") and not brain.actions.awaiting()


def test_an_update_is_only_shown_where(brain):
    watched(brain)
    brain.changed.state.updates = [Change("windows", "added", "the January Windows update", (NOW - timedelta(hours=9)).isoformat())]
    opened = []
    brain.actions.pc._start = opened.append
    assert say(brain, "did Windows update last night?") == "Since last night, sir: The January Windows update was installed today at 6 AM."
    assert say(brain, "my PC was fine yesterday").endswith("Shall I open the page where you can take that update out?")
    say(brain, "yes")
    assert opened == ["ms-settings:windowsupdate-history"]


def test_games_are_told_together(brain):
    brain.changed.state.games = lambda: {str(i): [f"Game {i}", str(int((NOW - timedelta(hours=i)).timestamp()))] for i in (1, 2, 3)}
    said = say(brain, "my games were fine yesterday")
    assert "Game 1 and two other games were updated." in said and "look first" not in said


def test_before_he_looked(brain):
    said = say(brain, "my PC was fine last week")
    assert "Nothing I can see has changed" in said and "startup programs today, so I can't tell" in said
    brain.changed.state.updates = [Change("windows", "added", "the January Windows update", (NOW - timedelta(days=2)).isoformat())]
    assert "The January Windows update was installed on Monday" in say(brain, "what changed on my pc in the last 3 days")


def test_a_repeating_job_asks_nothing(brain):
    watched(brain)
    brain.changed.state.registry.set("HKCU", _CV + r"\Run", Overwolf="z")
    brain.on_schedule = True
    assert "Shall I" not in brain.changed.answer("fine", NOW - timedelta(days=1), "since yesterday")


def test_what_changed_after_talk_of_the_pc(brain):
    watched(brain)
    say(brain, "what changed on my PC today?")
    assert "since yesterday" in say(brain, "it was fine yesterday")


def test_updated_while_he_looked_is_not_removed_and_added(brain):
    watched(brain)
    c, r = brain.changed, brain.changed.state.registry
    kept = r.at.pop(("HKLM", rf"{_CV}\Uninstall\chrome"))
    c.look()
    assert [x.what for x in c.changes] == ["removed"]
    r.at[("HKLM", rf"{_CV}\Uninstall\chrome")] = kept
    c.clock += timedelta(hours=6)
    c.look()
    assert [x.what for x in c.changes] == ["updated"]


# ---------- putting back ----------
def test_stop_starting(brain):
    r = brain.changed.state.registry
    assert say(brain, "Stop Steam from starting with my PC") == "I've stopped Steam starting with your PC, sir."
    assert say(brain, "stop discord opening when I turn on my pc") == "Discord doesn't start with your PC, sir. It's switched off already."
    assert "can't find zoom" in say(brain, "don't let Zoom start with my computer")
    r.set("HKLM", _CV + r"\Run", Corsair="x")
    r.locked.add("HKLM")
    assert "administrator" in say(brain, "stop Corsair starting with my PC")
    assert "Corsair" not in r.values("HKLM", APPROVED + r"\Run")


def test_never_himself(brain):
    assert brain.changed._stop("stop yourself starting with my pc") is None and brain.changed._stop("stop jarvis from starting with my pc") is None


def test_changed_again_since_is_left(brain):
    r, b = brain.changed.state.registry, brain.changed.back
    power = Change("setting", "changed", "your power plan", NOW.isoformat(), f"Balanced|{BALANCED}", f"Power saver|{SAVER}", "power")
    with pytest.raises(ActionError, match="again since"):
        b.put(power)  # it is Balanced already
    with pytest.raises(ActionError, match="again since"):
        b.start("HKCU|Run|Discord", on=False)
    how = b.start("HKCU|Run|Steam", on=False)
    r.set("HKCU", APPROVED + r"\Run", Steam=b"\x02" + bytes(11))
    with pytest.raises(ActionError, match="again since"):
        b.undo(how)


def test_screen_only_to_a_mode_it_had(brain, monkeypatch):
    c, set_ = brain.changed, []
    monkeypatch.setattr("jarvis.changed_back.set_screen", lambda d, w, h, hz: (set_.append((d, w, h, hz)), c.screens.update({SCREEN: f"{w} by {h} at {hz} hertz"})))
    watched(brain)
    c.screens[SCREEN] = "2560 by 1440 at 60 hertz"
    said = say(brain, "my games were fine yesterday")
    assert said.endswith("Shall I set your screen back to 2560 by 1440 at 165 hertz?")
    assert "I've set your screen back" in say(brain, "yes")
    say(brain, "undo that")
    assert set_ == [(DEVICE, 2560, 1440, 165), (DEVICE, 2560, 1440, 60)]


def test_one_hertz_off_is_the_same_mode(brain, monkeypatch):
    c = brain.changed
    monkeypatch.setattr("jarvis.changed_back.set_screen", lambda d, w, h, hz: c.screens.update({SCREEN: f"{w} by {h} at {hz - 1} hertz"}))
    watched(brain)
    c.screens[SCREEN] = "2560 by 1440 at 60 hertz"
    c.look()
    c.screens[SCREEN] = "2560 by 1440 at 59 hertz"
    say(brain, "my screen was fine yesterday")
    assert "I've set your screen back" in say(brain, "yes")


def test_an_old_change_is_asked_about_first(brain):
    c, r = brain.changed, brain.changed.state.registry
    watched(brain, 40)
    c.clock = NOW - timedelta(days=30, hours=1)
    c.look()
    c.clock = NOW - timedelta(days=30)
    r.set("HKLM", _POWER, ActivePowerScheme=SAVER)
    c.look()
    c.clock = NOW
    assert say(brain, "put the power plan back").endswith("on 8 December. Shall I go back to the Balanced plan?")
    assert r.values("HKLM", _POWER)["ActivePowerScheme"] == SAVER
    say(brain, "yes")
    assert r.values("HKLM", _POWER)["ActivePowerScheme"] == BALANCED


def test_part_of_a_name_is_asked_about(brain):
    r = brain.changed.state.registry
    r.set("HKCU", _CV + r"\Run", WhatsApp="z")
    assert brain.changed._stop("stop the app starting with my pc") is None and brain.changed._stop("turn off the lights at startup") is None and brain.changed._stop("turn on discord at startup") is None
    assert say(brain, "stop whats starting with my PC").startswith("Do you mean WhatsApp?")
    assert "WhatsApp" not in r.values("HKCU", APPROVED + r"\Run")
    say(brain, "yes")
    assert r.values("HKCU", APPROVED + r"\Run")["WhatsApp"][0] == 3


def test_what_he_put_back_or_was_switched_off_again_is_over(brain):
    watched(brain)
    c, r = brain.changed, brain.changed.state.registry
    r.set("HKCU", _CV + r"\Run", Overwolf="z", Zoom="z")
    say(brain, "what changed on my PC today?")
    say(brain, "yes")
    r.set("HKCU", APPROVED + r"\Run", Zoom=b"\x03" + bytes(11), Overwolf=b"\x03" + bytes(11))
    assert say(brain, "what changed on my PC today?").startswith("Nothing I can see has changed")


def test_says_what_he_couldnt_read(brain):
    watched(brain)
    def broken(since):
        raise OSError("no answer")
    brain.changed.state.windows_updates = broken
    assert "couldn't read Windows' update history just now" in say(brain, "did Windows update last night?")
    assert "couldn't read Windows' update history just now" in say(brain, "what changed on my PC today?")


def test_when_windows_last_updated(brain):
    brain.changed.state.updates = [Change("windows", "added", "the December Windows update", (NOW - timedelta(days=20)).isoformat())]
    assert say(brain, "when did Windows last update?") == "The December Windows update was installed on 18 December, sir."


def test_a_list_that_stays_short_is_believed(brain):
    c = brain.changed
    c.state.games = lambda: {str(i): [f"Game {i}", "1700000000"] for i in range(12)}
    watched(brain)
    c.state.games = lambda: {str(i): [f"Game {i}", "1700000000"] for i in range(5)}
    c.look()
    assert not c.changes
    c.look()
    assert len(c.changes) == 7


def test_what_he_never_offers():
    at = NOW.isoformat()
    for c in (Change("program", "added", "OBS", at), Change("driver", "updated", "NVIDIA", at, "1", "2"), Change("windows", "added", "x", at), Change("starts", "on", "X", at, key="HKLM|Run|X"),
              Change("starts", "off", "X", at, key="HKCU|Run|X"), Change("setting", "off", "the internet proxy", at, "on", "off", "proxy"),
              Change("setting", "changed", "your power plan", at, "Odd|& calc", "Balanced|x", "power")):
        assert question(c) == ""


def test_kept_and_forgotten(brain):
    watched(brain)
    c = brain.changed
    c.state.registry.set("HKCU", _CV + r"\Run", Overwolf=r"C:\Users\someone\secret.exe --token=1")
    c.look()
    text = c.path.read_text(encoding="utf-8")
    assert "Overwolf" in text and "secret" not in text and "token" not in text
    again = changed.Changed(brain, c.state, c.path, now=lambda: NOW)
    assert again.first == c.first and [x.name for x in again.changes] == ["Overwolf"]
    again.forget({again.rows()[0][0]})
    assert not again.changes and again.first
    again.wipe()
    assert not c.path.exists()
    c.path.write_text('{"first": "nonsense", "changes": 3}')
    assert changed.Changed(brain, c.state, c.path).first == ""
