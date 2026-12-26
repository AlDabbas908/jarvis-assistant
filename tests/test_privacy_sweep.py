"""Who may use the camera, microphone and location, and turning it off, with a made-up registry and a made-up Mac list. No real switch is touched."""
import plistlib
import re
import sqlite3
import types
from datetime import datetime, timedelta

import pytest

from jarvis.actions.pc import ActionError
from jarvis.mac.privacy import MacSwitches
from jarvis.privacy_sweep import PrivacySweep, understand
from jarvis.privacy_switches import DESKTOP, WindowsSwitches, app_name, each_has_one, store_name

NOW = datetime(2026, 12, 26, 15, 0)
ROOT = r"Software\Microsoft\Windows\CurrentVersion\CapabilityAccessManager\ConsentStore"
ME, CHROME, DISCORD = r"C:\Jarvis\venv\Scripts\python.exe", r"C:\Google\chrome.exe", r"C:\Discord\app-{}\Discord.exe"
MIC, CAMERA, WHERE = "microphone", "webcam", "location"


def ft(days):
    return int(((NOW - timedelta(days=days)).timestamp() + 11_644_473_600) * 10_000_000)


class Registry:
    def __init__(self):
        self.keys, self.whole, self.stuck, self.writes = {}, {}, set(), []
        for thing in (MIC, CAMERA, WHERE):
            self.put(thing, "", Value="Allow")
            self.put(thing, DESKTOP, Value="Allow")
            self.put(thing, "MSTeams_8wekyb3d8bbwe", Value="Allow")
        self.put(CAMERA, "ROBLOX.ROBLOX_55nm5eh3cm0pr", Value="Allow")
        self.put(CAMERA, "Zoom.Zoom_abc", Value="Allow", LastUsedTimeStart=ft(3), LastUsedTimeStop=ft(2.9))
        self.put(MIC, "Zoom.Zoom_abc", Value="Allow", LastUsedTimeStart=ft(3), LastUsedTimeStop=ft(2.9))
        self.put(MIC, "Microsoft.Office.OneNote_8wekyb3d8bbwe", Value="Prompt")
        self.program(MIC, ME, 0.1, 0)
        self.program(MIC, CHROME, 1, 0.9)
        self.program(CAMERA, CHROME, 1, 0.9)
        for i, stop in ((1, None), (2, 40), (3, 5)):  # the first was updated while it was open, so it looks as if it never stopped
            self.program(MIC, DISCORD.format(i), 200 if stop is None else stop, 0 if stop is None else stop)
        self.program(CAMERA, DISCORD.format(3), 5, 5)

    def program(self, thing, path, start, stop):
        self.put(thing, DESKTOP + "\\" + path.replace("\\", "#"), LastUsedTimeStart=ft(start), LastUsedTimeStop=stop and ft(stop))

    def put(self, thing, key, **values):
        self.keys["\\".join(p for p in (ROOT, thing, key) if p)] = values

    def value(self, path, name, whole=False):
        return (self.whole if whole else self.keys).get(path, {}).get(name)

    def below(self, path):
        return list(dict.fromkeys(k[len(path) + 1:].split("\\")[0] for k in self.keys if k.startswith(path + "\\")))

    def write(self, path, name, to):
        if path not in self.keys or path in self.stuck:
            raise PermissionError
        self.writes.append(path)
        if to is None:
            del self.keys[path][name]
        else:
            self.keys[path][name] = to

    def of(self, thing, key=""):
        return self.value("\\".join(p for p in (ROOT, thing, key) if p), "Value")


@pytest.fixture
def jarvis(tmp_path):
    from live_tasks import make

    b = make(tmp_path, "claude", ask=lambda *a, **k: pytest.fail("no model for this"))[0]
    pages = []
    pc = types.SimpleNamespace(apps=lambda: [{"Name": "Microsoft Teams", "AppID": "MSTeams_8wekyb3d8bbwe!MSTeams"}], _start=pages.append)
    b.opened, b.registry = pages, Registry()
    switches = WindowsSwitches(pc, b.registry, running=lambda: {ME.casefold(), CHROME.casefold()}, mine={ME.casefold()}, version=(19045, 7943), describe=lambda p: "")
    b.privacy = PrivacySweep(b, switches, now=lambda: NOW)
    return b


def say(b, text):
    r = b.instant(text)
    assert r is not None, text
    return r.text


@pytest.mark.parametrize("said, do, things, who", [
    ("Do a privacy sweep", "look", 3, ()), ("Jarvis, check my privacy please", "look", 3, ()), ("Which apps can use my camera?", "look", 1, ()), ("what apps have access to my mic and camera", "look", 2, ()),
    ("which programs are allowed to use my microphone", "look", 1, ()), ("show me which apps can see my location", "look", 1, ()), ("What can watch me?", "look", 1, ()), ("which apps can hear me", "look", 1, ()),
    ("Is anything listening to me?", "now", 1, ()), ("what's using my camera right now", "now", 1, ()), ("is my camera on", "now", 1, ()), ("why is my webcam light on", "now", 1, ()),
    ("What used my microphone last?", "last", 1, ()), ("when was my camera last used", "last", 1, ()), ("which apps used my webcam today", "last", 1, ()),
    ("Stop Zoom using my camera", "off", 1, ("zoom",)), ("don't let Roblox use my mic or camera", "off", 2, ("roblox",)), ("block TikTok from my location", "off", 1, ("tiktok",)), ("stop Zoom from listening to me", "off", 1, ("zoom",)),
    ("turn off the camera for Zoom and Teams", "off", 1, ("zoom", "teams")), ("turn my mic off for Discord", "off", 1, ("discord",)), ("take away Zoom's camera access", "off", 1, ("zoom",)), ("remove camera access from Zoom", "off", 1, ("zoom",)),
    ("turn off my microphone for every app except Discord", "off", 1, ("discord",)), ("turn off my location", "off", 1, ()), ("stop yourself using my microphone", "off", 1, ("yourself",)),
    ("Let Zoom use my camera again", "on", 1, ("zoom",)), ("turn the camera back on for Zoom", "on", 1, ("zoom",)), ("give Zoom access to my camera", "on", 1, ("zoom",)), ("let yourself use the microphone", "on", 1, ("yourself",)), ("turn my location back on", "on", 1, ())])
def test_what_is_understood(said, do, things, who):
    ask = understand(said)
    assert ask and (ask.do, len(ask.things), ask.who) == (do, things, who)


@pytest.mark.parametrize("said", ["mute your mic", "turn off my mic", "mute my microphone", "turn off my camera", "let me use my camera", "what can you see", "can you see me", "are you listening to me", "open the camera", "stop Omar listening to music", "which camera should I buy",
                                  "what's my location", "what is a microphone", "stop using my camera", "is my mic on", "send Omar my location", "turn off my lights", "don't let me use my phone", "open your privacy settings", "what can use hydrogen as a fuel", "turn off your microphone for a minute", "turn the mic off for this call", "turn off my mic for 10 minutes", "stop sharing my location"])
def test_what_is_left_to_others(said):
    assert understand(said) is None


def test_the_sweep_tells_offers_and_puts_back(jarvis):
    said = say(jarvis, "Do a privacy sweep")
    assert "Google Chrome is using your microphone" not in said and "Discord" in said and "open to every desktop program" in said
    assert "Microsoft Teams and ROBLOX haven't used" in said and said.endswith("Shall I turn those off?")
    card = jarvis.stage.card
    assert card["private"] and "| Jarvis | yes, with all desktop programs | now |" in card["text"] and card["text"].count("Discord") == 2 and "| Office One Note" not in card["text"]
    assert jarvis.registry.writes == []
    assert "stopped" in say(jarvis, "yes")
    r = jarvis.registry
    assert r.of(CAMERA, "ROBLOX.ROBLOX_55nm5eh3cm0pr") == r.of(MIC, "MSTeams_8wekyb3d8bbwe") == "Deny" and r.of(MIC) == r.of(MIC, DESKTOP) == r.of(CAMERA, "Zoom.Zoom_abc") == "Allow"
    assert "as they were" in say(jarvis, "undo that") and r.of(CAMERA, "ROBLOX.ROBLOX_55nm5eh3cm0pr") == "Allow"


def test_one_app_is_done_at_once_and_only_that(jarvis):
    r = jarvis.registry
    assert say(jarvis, "Stop Zoom using my camera") == "I've stopped Zoom using your camera, sir."
    assert len(r.writes) == 1 and r.of(CAMERA, "Zoom.Zoom_abc") == "Deny" and r.of(MIC, "Zoom.Zoom_abc") == "Allow"
    assert "can't use your camera as it is" in say(jarvis, "Stop Zoom using my camera")
    assert "let Zoom use your camera" in say(jarvis, "let Zoom use my camera again") and r.of(CAMERA, "Zoom.Zoom_abc") == "Allow"
    assert "can't find an app called omar" in say(jarvis, "stop Omar using my camera").lower() and len(r.writes) == 2
    say(jarvis, "which apps can use my camera?")
    assert "stopped Zoom using your camera" in say(jarvis, "turn off Zoom")


def test_undo_leaves_what_the_user_changed_since(jarvis):
    say(jarvis, "stop Zoom using my camera")
    jarvis.registry.put(CAMERA, "Zoom.Zoom_abc", Value="Prompt")
    assert "changed since" in say(jarvis, "undo that") and jarvis.registry.of(CAMERA, "Zoom.Zoom_abc") == "Prompt"


@pytest.mark.parametrize("asked", ["stop Discord using my microphone", "stop yourself using my microphone", "turn off my mic for Discord"])
def test_he_never_deafens_himself_on_a_yes(jarvis, asked):
    r = jarvis.registry
    assert "turn it off for you too" in say(jarvis, asked) and r.writes == []
    assert "A yes isn't enough" in say(jarvis, "yes") and "A yes isn't enough" in say(jarvis, "yes, do it") and r.writes == []
    assert "won't hear you" in say(jarvis, "turn it off for you too")
    assert r.of(MIC, DESKTOP) == "Deny" and "let yourself use the microphone" in jarvis.stage.card["text"]
    assert "again" in say(jarvis, "let yourself use the microphone") and r.of(MIC, DESKTOP) == "Allow"
    assert "for me too" in say(jarvis, "undo that") and r.of(MIC, DESKTOP) == "Allow"


def test_the_words_alone_or_later_do_nothing(jarvis):
    jarvis.instant("turn it off for you too")
    say(jarvis, "stop Discord using my microphone")
    say(jarvis, "what used my camera last?")
    jarvis.instant("turn it off for you too")
    say(jarvis, "stop Discord using my microphone")
    say(jarvis, "no")
    jarvis.instant("turn it off for you too")
    assert jarvis.registry.writes == []


def test_the_microphone_for_everything_leaves_him_his(jarvis):
    r = jarvis.registry
    said = say(jarvis, "turn off my microphone for everything")
    assert "couldn't hear you" in said and "Zoom" in said and r.writes == []
    say(jarvis, "yes")
    assert r.of(MIC, "Zoom.Zoom_abc") == r.of(MIC, "MSTeams_8wekyb3d8bbwe") == "Deny" and r.of(MIC) == r.of(MIC, DESKTOP) == "Allow"
    say(jarvis, "undo that")
    assert "Teams" not in say(jarvis, "turn off my microphone for every app except Teams").partition("Desktop")[0]


def test_the_camera_is_one_switch_for_desktop_programs(jarvis):
    r = jarvis.registry
    said = say(jarvis, "stop Discord using my camera")
    assert "one switch" in said and "Google Chrome" in said and "hand gestures" in said and r.writes == []
    say(jarvis, "yes")
    assert r.of(CAMERA, DESKTOP) == "Deny" and r.of(CAMERA) == "Allow"
    assert "Shall I let them all" in say(jarvis, "let Discord use my camera") and r.of(CAMERA, DESKTOP) == "Deny"
    say(jarvis, "yes")
    assert r.of(CAMERA, DESKTOP) == "Allow"
    say(jarvis, "turn off my camera for all apps")
    say(jarvis, "yes")
    assert r.of(CAMERA) == "Deny" and r.of(MIC) == "Allow"


def test_both_at_once_never_takes_the_microphone_with_the_camera(jarvis):
    said = say(jarvis, "don't let Discord use my camera or microphone")
    assert "left it on" in said and said.endswith("Shall I turn it off for all of them?")
    say(jarvis, "yes")
    assert jarvis.registry.of(CAMERA, DESKTOP) == "Deny" and jarvis.registry.of(MIC, DESKTOP) == "Allow"


def test_location(jarvis):
    r = jarvis.registry
    assert "off for every app" in say(jarvis, "turn off my location") and r.of(WHERE) == "Deny"
    assert "off for every app" in say(jarvis, "which apps can see my location?")
    assert "on again" in say(jarvis, "turn my location back on") and r.of(WHERE) == "Allow"
    r.whole[ROOT + "\\" + WHERE] = {"Value": "Deny"}
    assert "administrator" in say(jarvis, "turn my location on") and jarvis.opened == ["ms-settings:privacy-location"]


def test_what_is_in_use_and_what_was(jarvis):
    r = jarvis.registry
    assert say(jarvis, "is anything listening to me?") == "Only I am using your microphone, sir."
    assert "No app is using your camera" in say(jarvis, "what's using my camera?")
    assert say(jarvis, "what used my camera last?").startswith("Google Chrome used your camera last, yesterday. Before that, Zoom on Wednesday")
    r.program(CAMERA, CHROME, 0.1, 0)
    assert "Google Chrome is using your camera right now" in say(jarvis, "is my camera on?")


def test_a_change_windows_refuses_is_not_said_to_be_done(jarvis):
    r = jarvis.registry
    r.stuck.add("\\".join((ROOT, MIC, "Zoom.Zoom_abc")))
    assert "wouldn't let me" in say(jarvis, "don't let Zoom use my camera or microphone")
    assert r.of(CAMERA, "Zoom.Zoom_abc") == "Allow"  # and the half that worked is taken back


def test_a_switch_for_each_program_on_the_newest_windows(jarvis):
    r = jarvis.registry
    jarvis.privacy.switches.version = (26340, 9300)
    key = DESKTOP + "\\" + CHROME.replace("\\", "#")
    r.put(CAMERA, key, Value="Allow", LastUsedTimeStart=ft(1), LastUsedTimeStop=ft(1))
    said = say(jarvis, "stop Chrome using my camera")
    assert "look at the page" in said and r.of(CAMERA, key) == "Deny" and r.of(CAMERA, DESKTOP) == "Allow" and jarvis.opened
    assert each_has_one(26220, 9836) and not each_has_one(26220, 9000) and not each_has_one(26200, 9999) and not each_has_one(19045, 7943)


def test_always_allow_does_not_answer_for_the_user(jarvis):
    say(jarvis, "stop Discord using my microphone")
    assert jarvis.actions.pending.themselves and not jarvis.actions.pending.allow


def test_names():
    assert app_name(r"C:\x\Ride-Win64-Shipping.exe") == "Ride" and app_name("discord.exe") == "Discord" and app_name("x.exe", "OBS") == "OBS"
    assert store_name("Microsoft.WindowsCamera_8wekyb3d8bbwe", []) == "Windows Camera"


# ---------- a Mac ----------
def mac(tmp_path, rows, readable=True):
    apps = []
    for name, bundle in (("zoom.us", "us.zoom.xos"), ("Discord", "com.hnc.Discord"), ("Terminal", "com.apple.Terminal")):
        inside = tmp_path / f"{name}.app" / "Contents"
        inside.mkdir(parents=True)
        (inside / "Info.plist").write_bytes(plistlib.dumps({"CFBundleIdentifier": bundle}))
        apps.append({"Name": name, "AppID": str(inside.parent)})
    file, asked, opened = tmp_path / "TCC.db", [], []
    if readable:
        db = sqlite3.connect(file)
        db.execute("CREATE TABLE access (service TEXT, client TEXT, client_type INTEGER, auth_value INTEGER)")
        db.executemany("INSERT INTO access VALUES (?, ?, 0, ?)", rows)
        db.commit()
        db.close()

    def reset(service, bundle):
        asked.append((service, bundle))
        if readable:
            db = sqlite3.connect(file)
            db.execute("DELETE FROM access WHERE service = ? AND client = ?", ("kTCCService" + service, bundle))
            db.commit()
            db.close()
        return True
    pc = types.SimpleNamespace(apps=lambda: apps, _open=lambda *a: opened.append(a))
    return MacSwitches(pc, lists=(file,), reset=reset, mine={"com.apple.Terminal"}), asked, opened


ROWS = [("kTCCServiceCamera", "us.zoom.xos", 2), ("kTCCServiceCamera", "com.hnc.Discord", 0), ("kTCCServiceMicrophone", "com.apple.Terminal", 2), ("kTCCServiceMicrophone", "us.zoom.xos", 2)]


@pytest.mark.parametrize("readable", [True, False])
def test_on_a_mac(jarvis, tmp_path, readable):
    jarvis.privacy.switches, asked, opened = mac(tmp_path / "mac", ROWS, readable)
    said = say(jarvis, "which apps can use my camera?")
    assert ("1 app may use your camera: zoom.us" in said) if readable else ("to itself" in said and "Privacy_Camera" in opened[0][0])
    assert "ask you again" in say(jarvis, "stop Zoom using my camera") and asked == [("Camera", "us.zoom.xos")]
    assert "only you can let an app in" in say(jarvis, "undo that")
    assert "Only you can let" in say(jarvis, "let Zoom use my camera again") and "Privacy_Camera" in opened[-1][0]
    assert "Mute your mic" in say(jarvis, "stop yourself using my microphone")
    assert "Only you" in say(jarvis, "turn off my location")
    if readable:
        assert "Shall I" in say(jarvis, "turn off my microphone for everything")
        say(jarvis, "yes")
        assert asked[1:] == [("Microphone", "us.zoom.xos")]  # and not the one he hears by
    else:
        say(jarvis, "turn off my microphone for everything")
        say(jarvis, "stop Terminal using my microphone")
        assert len(asked) == 1


def test_a_mac_is_never_asked_to_reset_every_app(tmp_path):
    switches, asked, _ = mac(tmp_path / "mac", ROWS)
    for keys in ((), ("",)):
        with pytest.raises(ActionError):
            switches.set("microphone", keys, False)
    assert asked == []


def test_from_the_phone_no_page_is_opened_at_home(jarvis):
    jarvis.registry.whole[ROOT + "\\" + WHERE] = {"Value": "Deny"}
    jarvis.away_speaker = types.SimpleNamespace(computer=False)
    assert re.search("Windows' settings", say(jarvis, "turn my location on")) and jarvis.opened == []


@pytest.mark.parametrize("who", ["model", "schedule", "overheard", "phone", "computer"])
def test_only_the_user_at_the_computer_can_deafen_him(jarvis, who):
    say(jarvis, "stop Discord using my microphone")
    if who == "model":
        jarvis.always_allow.standing_in = "whatever"
    jarvis.on_schedule, jarvis.perhaps_not_me = who == "schedule", who == "overheard"
    if who in ("phone", "computer"):
        jarvis.away_speaker = types.SimpleNamespace(computer=who == "computer")
    jarvis.instant("turn it off for you too")
    said = jarvis.instant("stop Discord using my microphone")
    jarvis.instant("turn it off for you too")
    assert jarvis.registry.writes == [] and "for you too" not in (said.text if said else "")


def test_words_that_may_not_be_theirs_change_nothing_without_a_yes(jarvis):
    r = jarvis.registry
    jarvis.on_schedule = True
    assert "ask me yourself" in say(jarvis, "stop Zoom using my camera")
    jarvis.on_schedule, jarvis.perhaps_not_me = False, True
    r.put(CAMERA, "Zoom.Zoom_abc", Value="Deny")
    assert say(jarvis, "let Zoom use my camera").startswith("Shall I let zoom use") and "Shall I stop" in say(jarvis, "stop Zoom using my microphone") and r.writes == []
    jarvis.perhaps_not_me = False
    assert "stopped Zoom" in say(jarvis, "yes") and r.of(CAMERA, "Zoom.Zoom_abc") == "Deny"


def test_undo_leaves_his_own_switch_on_the_newest_windows(jarvis):
    jarvis.privacy.switches.version = (26340, 9300)
    key = DESKTOP + "\\" + ME.replace("\\", "#")
    jarvis.registry.put(MIC, key, Value="Deny")
    say(jarvis, "let yourself use the microphone")
    assert "for me too" in say(jarvis, "undo that") and jarvis.registry.of(MIC, key) == "Allow"


@pytest.mark.parametrize("said", ["turn off the music", "turn off the camera", "turn off the pc", "turn off the timer", "turn off party mode", "turn off subtitles", "turn off game mode", "turn the volume off"])
def test_after_the_list_other_things_are_still_turned_off(jarvis, said):
    say(jarvis, "which apps can use my camera?")
    assert jarvis.privacy.handle(said) is None


@pytest.mark.parametrize("said", ["let Omar see my location", "give Omar my location", "block Omar from my location"])
def test_a_person_is_not_an_app(jarvis, said):
    assert jarvis.privacy.handle(said) is None


def test_a_message_that_waits_is_not_lost(jarvis):
    for asked in ("do a privacy sweep", "stop Discord using my microphone", "stop Discord using my camera"):
        jarvis.actions._ask("Shall I send it?", lambda: "Sent.", sending=True)
        say(jarvis, asked)
        assert jarvis.actions.pending.sending and jarvis.actions.pending.parked, asked
    assert jarvis.registry.writes == []
