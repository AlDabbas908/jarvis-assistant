"""Putting the computer right (repairs.py, fix_pc.py) on a made-up computer. Nothing real is read, started, stopped or changed."""
import ast
import copy
import json
import re
from pathlib import Path

import pytest

from jarvis.actions.pc import ActionError
from jarvis.actions.runner import Action, Plan
from jarvis.fix_pc import KEY, prompt
from jarvis.readings import Net
from jarvis.repairs import AREAS, FINDINGS, FIXES, Repairs, StillGoing, area_of

CODE = Path(__file__).parent.parent / "jarvis"
PRINTER = {"name": "HP Envy", "driver": "HP", "default": True, "off": False, "paused": False, "wrong": [], "jobs": []}


class Side:
    """A computer where all is well, until a test says otherwise. Every change is kept in `did`."""
    can = set(FIXES)

    def __init__(self):
        self.did, self.off, self.there, self.works = [], set(), [copy.deepcopy(PRINTER)], True
        self.out, self.now, self.vol, self.mic = [("a", "Speakers"), ("b", "Headset")], "a", [40, False], [80, False]
        self.radio, self.internet = {"wifi": "on", "bluetooth": "on"}, Net(online=True, names=True, connected=True, ms=9, sign_in=False)
        self.internet.router = True
        self.through, self.bad, self.is_blocked, self.user_of, self.two = "", [], set(), "", (2, 2)
        self.an_app = {"name": "Spotify", "pids": [7], "windows": 1, "stuck": True, "crashes": 0}
        self.off_by, self.denied, self.adapter = 0.0, "", True

    def _do(self, *what):
        if self.denied:
            raise ActionError(self.denied)
        self.did.append(what)
        return self.works

    def service(self, name): return "stopped" if name in self.off else "running"
    def printers(self): return copy.deepcopy(self.there)
    def outputs(self): return self.out
    def output(self): return self.now
    def level(self): return tuple(self.vol)
    def mic_level(self): return self.mic and tuple(self.mic)
    def radios(self): return self.radio
    def has_bluetooth(self): return self.adapter
    def net(self): return self.internet
    def proxy(self): return self.through
    def proxy_answers(self, p): return False
    def adapters(self): return [{"name": "Wi-Fi", "index": 3, "disabled": False, "up": True, "wifi": True}]
    def devices(self, kind): return self.bad
    def blocked(self, what): return what in self.is_blocked
    def using(self, what): return self.user_of
    def screens(self): return self.two
    def app(self, what): return self.an_app and dict(self.an_app)
    def restart_waiting(self): return False
    def free_space(self): return 2 ** 40
    def clock_off(self): return self.off_by

    def restart(self, name):
        if self._do("restart", name):
            self.off.discard(name)

    def resume(self, name):
        if self._do("resume", name):
            self.there[0]["paused"] = False

    def clear(self, name, ids):
        if self._do("clear", name, tuple(ids)):
            self.there[0]["jobs"] = []

    def set_usual(self, name):
        self._do("usual", name)
        for p in self.there:
            p["default"] = p["name"] == name

    def mute(self, on):
        if self._do("mute", on):
            self.vol[1] = on

    def turn_up(self, to):
        if self._do("up", to):
            self.vol[0] = to

    def mute_mic(self, on):
        if self._do("mic", on):
            self.mic[1] = on

    def move_sound(self, to):
        if self._do("sound", to):
            self.now = to

    def radio_on(self, which):
        if self._do("radio", which):
            self.radio[which] = "on"

    def network(self, index, restart): self._do("network", index, restart)
    def flush_names(self): self._do("flush"); self.internet.names = self.works
    def set_proxy(self, on): self._do("proxy", on); self.through = "1.2.3.4:80" if on else ""
    def device(self, which, does): self._do("device", which, does); self.bad = []
    def find_devices(self): self._do("find")
    def extend(self): self._do("extend"); self.two = (2, 2)
    def restart_desktop(self): self._do("desktop")
    def end(self, pids): self._do("end", tuple(pids)); self.an_app.update(pids=[], stuck=False)
    def open_app(self, what): self._do("open", what); self.an_app.update(pids=[8], stuck=False)
    def set_clock(self): self._do("clock"); self.off_by = 0.0
    def open_settings(self, page): self._do("settings", page)


@pytest.fixture
def side():
    return Side()


@pytest.fixture
def brain(tmp_path, side):
    from live_tasks import make

    b = make(tmp_path, "claude", ask=lambda *a, **k: pytest.fail("no model for this"))[0]
    b.use_repairs(Repairs(side, settle=0, sleep=lambda s: None))
    b.pc_fixer.think = None
    return b


def say(brain, text):
    answer = brain.instant(text)
    assert answer is not None, text
    return answer.text


def app(name):
    return name in ("word", "spotify", "chrome", "discord")


@pytest.mark.parametrize("area, texts", {
    "printer": ["my printer won't work", "Jarvis, the printer is offline.", "why won't my printer print?", "fix my printer", "I can't print", "my HP printer isn't working, can you fix it?", "get my printer working again"],
    "sound": ["I have no sound", "there's no sound coming from my speakers", "I can't hear anything", "my speakers are crackling"],
    "microphone": ["nobody can hear me", "nobody can hear me on Discord", "people on Discord can't hear me", "they can't hear me", "my mic isn't working"],
    "camera": ["my webcam is not working", "my camera won't turn on"],
    "bluetooth": ["my headphones won't connect", "Bluetooth won't turn on"],
    "internet": ["my wifi keeps dropping", "help me fix my wifi", "my internet is down", "I can't connect to the internet"],
    "screen": ["my second monitor isn't showing up"], "device": ["my mouse is not working", "my USB stick isn't being recognised"],
    "desktop": ["the taskbar is frozen", "my start menu won't open"], "update": ["Windows Update is stuck"], "clock": ["my clock is wrong"],
    "app": ["Word is frozen", "Spotify won't open", "Discord keeps crashing", "fix Spotify"], "": ["fix my PC", "can you fix my computer"],
}.items())
def test_what_is_said_and_what_it_is_about(area, texts):
    for text in texts:
        assert (area_of(text, app) or ("none",))[0] == area, text


@pytest.mark.parametrize("text", ["is my internet down?", "is my wifi working?", "why is my PC slow?", "fix my essay", "fix this sentence", "my friend won't work", "print my essay", "turn up the sound", "mute my mic", "turn off bluetooth",
                                  "open the camera", "connect my headphones", "Omar's printer won't work", "my code won't work", "my alarm didn't go off", "my girlfriend is not responding", "Word", "close Spotify", "they can hear me", "everyone can hear me on Discord", "my friends can see me", "help me with Word", "have a look at Chrome",
                                  "fix the word", "sort my desktop", "fix settings", "the update is stuck",
                                  "I was fine yesterday", "the weather was fine yesterday", "my PC was fine yesterday", "my printer was fine", "my printer works fine now", "which printer worked yesterday?"])
def test_what_is_none_of_his_business_here(text):
    assert area_of(text, app) is None


@pytest.mark.parametrize("text", ["My printer was fine yesterday", "the printer worked yesterday", "Jarvis, my HP printer was working fine last night."])
def test_printer_used_to_work(brain, side, text):
    side.there[0]["paused"] = True
    assert "HP Envy is paused" in say(brain, text)
    assert side.did == []


def test_a_stuck_queue_from_the_first_word_to_the_last(brain, side):
    side.there[0]["jobs"] = [{"id": 4, "age": 600, "wrong": True, "printing": False}, {"id": 5, "age": 500, "wrong": False, "printing": False}]
    said = say(brain, "my printer won't work")
    assert "2 documents are stuck waiting for HP Envy" in said and "drops all 2" in said and said.endswith("Shall I clear what's waiting?")
    assert side.did == []
    assert say(brain, "yes") == "The queue is clear. Print it again now. Does it work now?"
    assert side.did == [("clear", "HP Envy", (4, 5))]
    assert "sorted" in say(brain, "yes, it works now, thanks")
    assert brain.pc_fixer.case is None
    assert "cleared what was waiting for HP Envy" in say(brain, "what did you do today?")


def test_no_goes_on_to_the_next_cause(brain, side):
    side.there[0]["paused"] = True
    assert "is paused" in say(brain, "my printer won't print")
    assert say(brain, "yes").endswith("Does it work now?")
    said = say(brain, "no")
    assert "restarting the printing service" in said and "Windows will ask for your permission" in said
    assert side.did == [("resume", "HP Envy")]
    assert say(brain, "go ahead").endswith("Does it work now?")
    assert "out of ideas" in say(brain, "it still doesn't work")


def test_no_to_an_offer_changes_nothing_and_there_is_more_to_try(brain, side):
    side.vol[1] = True
    assert say(brain, "I have no sound") == "This computer's sound is muted. Shall I unmute it?"
    assert "left it" in say(brain, "no")
    assert side.did == []
    assert "could go to Headset" in say(brain, "what else can we try?")
    assert "restarting the service" in say(brain, "what else?")  # over an offer that waits
    assert side.did == []


def test_what_the_user_has_to_do_and_that_he_looks_again(brain, side):
    side.there[0]["wrong"] = ["paper"]
    assert say(brain, "my printer isn't working") == "HP Envy is out of paper. Put paper in it. Tell me when you've done that."
    assert say(brain, "I've done it").startswith("From here it still looks the same.")
    say(brain, "no")
    brain.pc_fixer.case = None
    say(brain, "my printer isn't working")
    side.there[0]["wrong"] = []
    assert say(brain, "done") == "Nothing looks wrong from here now. Does it work now?"
    assert "sorted" in say(brain, "yes")


def test_fix_my_pc_asks_what(brain, side):
    assert say(brain, "fix my PC").endswith("What isn't working?")
    side.mic[1] = True
    assert "microphone is muted" in say(brain, "the microphone")


def test_an_answer_to_something_else_is_not_for_him(brain, side):
    side.vol[1] = True
    say(brain, "I have no sound")
    say(brain, "yes")
    brain.history.append(("how are you?", "Very well. Shall we go on?"))
    assert brain.pc_fixer.handle("yes") is None and brain.pc_fixer.handle("done") is None


def test_an_app_is_closed_only_by_a_yes_that_heard_the_cost(brain, side):
    said = say(brain, "Spotify is frozen")
    assert "Anything unsaved in Spotify is lost." in said and said.endswith("Shall I close Spotify by force and open it again?")
    say(brain, "yes")
    assert side.did == [("end", (7,)), ("open", "spotify")]


@pytest.mark.parametrize("text", ["they can hear me", "don't worry about it", "it doesn't matter", "that won't be necessary"])
def test_an_answer_that_is_no_complaint(brain, side, text):
    say(brain, "I have no sound")
    say(brain, "yes")
    answer = brain.pc_fixer.handle(text)
    assert answer is None or "if you want to go on" in answer


@pytest.mark.parametrize("text", ["it's still not printing", "still frozen", "I still can't hear anything", "they still can't hear me", "it's still the same", "nope, nothing", "that didn't help"])
def test_an_answer_that_is(brain, side, text):
    say(brain, "I have no sound")
    say(brain, "yes")
    assert "restarting the service" in brain.pc_fixer.handle(text)


def test_fine_is_no_word_that_the_paper_is_in(brain, side):
    side.there[0]["wrong"] = ["paper"]
    say(brain, "my printer won't print")
    assert "sorted" not in (brain.pc_fixer.handle("fine") or "")
    assert "it" in brain.pc_fixer.handle("I don't have any paper")


def test_an_offer_nobody_answered_is_made_again(brain, side):
    side.there[0]["paused"] = True
    say(brain, "my printer won't print")
    brain.actions.moved_on()
    brain.history.append(("what time is it?", "Noon."))
    assert "is paused" in say(brain, "my printer won't print")


@pytest.mark.parametrize("area, change, cause", [
    ("internet", lambda s: (setattr(s.internet, "online", False), setattr(s.internet, "router", False)), "router_silent"), ("internet", lambda s: setattr(s.internet, "online", False), "provider_down"),
    ("sound", lambda s: setattr(s, "out", []), "no_output"), ("microphone", lambda s: setattr(s, "mic", None), "no_mic"), ("bluetooth", lambda s: s.radio.pop("bluetooth"), "no_bluetooth"),
    ("bluetooth", lambda s: (s.radio.pop("bluetooth"), s.off.add("bluetooth"), setattr(s, "adapter", False)), "no_bluetooth"), ("bluetooth", lambda s: s.off.add("bluetooth"), "bluetooth_service_off"),
    ("internet", lambda s: s.internet.__dict__.update(connected=False, online=False), "no_network"), ("internet", lambda s: setattr(s.internet, "names", False), "names_failing"), ("internet", lambda s: setattr(s.internet, "sign_in", True), "sign_in_page"),
    ("internet", lambda s: setattr(s, "through", "1.2.3.4:80"), "proxy_dead"), ("screen", lambda s: setattr(s, "two", (1, 2)), "one_screen"), ("clock", lambda s: setattr(s, "off_by", 300.0), "clock_wrong"), ("printer", lambda s: setattr(s, "there", []), "no_printer"),
    ("printer", lambda s: s.there[0].update(off=True), "printer_offline"), ("camera", lambda s: s.is_blocked.add("webcam"), "camera_blocked"), ("sound", lambda s: s.vol.__setitem__(0, 0), "sound_low")])
def test_each_trouble_is_found_first(side, area, change, cause):
    change(side)
    f = Repairs(side).look(area)[0]
    assert f.id == cause and f.words and (f.fixes or f.you)


def test_helpers_come_and_go_but_an_app_opened_again_is_another(side):
    side.an_app.update(pids=[7, 8, 9], mains=[7])
    r = Repairs(side, settle=0, sleep=lambda s: None)
    f = r.look("app", "spotify")[0]
    side.an_app["pids"] = [7, 8, 10]
    assert r.run(f, "restart_app").result == "worked" and side.did[0] == ("end", (7, 8, 10))


def test_still_going_is_waited_for(brain, side):
    side.off.add("printing")
    say(brain, "my printer won't work")

    def slow(name):
        raise StillGoing("Windows is still busy with that.")
    side.restart = slow
    assert say(brain, "yes") == "Windows is still busy with that. Give it a minute, then tell me whether it works."
    side.off.clear()
    assert "sorted" in say(brain, "it works now")


def test_left_alone_when_it_has_changed_since(side):
    r = Repairs(side, settle=0, sleep=lambda s: None)
    side.there[0]["jobs"] = [{"id": 4, "age": 600, "wrong": True, "printing": False}]
    f = r.look("printer")[0]
    side.there[0]["jobs"].append({"id": 9, "age": 1, "wrong": False, "printing": False})
    assert r.run(f, "clear_queue").result == "couldnt"
    a = r.look("app", "spotify")[0]
    side.an_app["pids"] = [99]
    assert r.run(a, "restart_app").result == "couldnt"
    side.there[0]["jobs"] = []
    assert r.run(f, "clear_queue").result == "couldnt"
    assert r.run(f, "restart_app").result == "couldnt"  # not one of its own
    assert side.did == []


def test_a_fix_that_changed_nothing_is_owned_up_to(brain, side):
    side.off.add("printing")
    side.works = False
    say(brain, "my printer won't work")
    assert "it hasn't changed anything" in say(brain, "yes")


def test_permission_refused_in_windows(brain, side):
    side.off.add("sound")
    say(brain, "I have no sound")
    side.denied = "Windows didn't get your permission, so nothing has changed."
    assert say(brain, "yes").startswith(side.denied)


def test_undo(brain, side):
    say(brain, "I have no sound")
    say(brain, "yes")
    assert side.now == "b"
    assert "back where it was" in say(brain, "undo that")
    assert side.now == "a"


def test_from_the_phone_nothing_that_needs_someone_there(brain, side):
    side.off.add("printing")
    brain.away_speaker = object()
    assert "at the computer" in say(brain, "my printer won't work")
    assert not brain.actions.awaiting()


def test_a_yes_from_the_phone_to_what_needs_someone_there(brain, side):
    side.off.add("printing")
    say(brain, "my printer won't work")
    brain.away_speaker = object()
    assert "at the computer" in say(brain, "yes") and not side.did


@pytest.mark.parametrize("text", ["my wifi isn't working", "my Wi-Fi was fine this morning", "my wifi was fine yesterday", "the wi fi worked fine last night"])
def test_wifi_off_while_a_cable_is_in(brain, side, text):
    side.radio["wifi"] = "off"
    assert "cable" in say(brain, text)
    assert side.did == []
    say(brain, "yes")
    assert ("radio", "wifi") in side.did


def test_a_headset_half_that_was_switched_off_on_purpose_is_no_cause(side):
    side.bad = [{"id": r"BTHHFENUM\X\1", "name": "Hands-Free AG Audio", "code": 22}, {"id": r"HDAUDIO\Y", "name": "Realtek", "code": 22}]
    assert [f.words for f in Repairs(side).look("sound") if f.id == "device_off"] == ["Realtek is switched off in Windows."]


def test_thinking_harder_gives_advice_and_nothing_else(brain, side):
    asked = []

    def think(p, schema):
        asked.append(p)
        return json.dumps({"cause": "The cover may be closed", "steps": ["Run powershell as administrator.", "Slide the cover open.", "Download a new driver.", "Restart the computer"]})
    brain.pc_fixer.think = think
    side.user_of = "Zoom of Alice"
    say(brain, "my camera isn't working")
    say(brain, "still not working")
    assert say(brain, "no").endswith("Shall I think harder about it?")
    assert not asked
    assert say(brain, "yes") == "My best guess: The cover may be closed. Slide the cover open. Tell me if that does it."
    assert "Alice" not in asked[0] and "Another app is using the camera." in asked[0]
    assert "Restart the computer." in say(brain, "no")
    assert "out of ideas" in say(brain, "still not working")
    assert side.did == []


def test_no_model_to_be_had(brain, side):
    def think(*a):
        raise OSError("no internet")
    brain.pc_fixer.think = think
    for text in ("my camera isn't working", "no"):
        said = say(brain, text)
    assert said.endswith("Shall I think harder about it?")
    assert "couldn't get any further" in say(brain, "yes")


def test_the_tool_for_words_he_does_not_know(brain, side):
    side.vol[1] = True
    assert brain.actions.run(Plan(actions=[Action("fix_pc", "sound")])).endswith("Shall I unmute it?")
    assert brain.actions.pending.about == KEY and brain.actions.pending.themselves
    brain.actions._drop_pending()
    said = brain.actions.run(Plan(actions=[Action("fix_pc", "sound"), Action("open", "Spotify")]))
    assert "muted" in said and not brain.actions.awaiting()
    assert "isn't something I know" in brain.actions.run(Plan(actions=[Action("fix_pc", "the registry")]))
    assert side.did == []


def test_switched_off(brain):
    brain.use_repairs(None)
    assert brain._about_broken("my printer won't work") is None
    assert "switched off" in brain.actions.run(Plan(actions=[Action("fix_pc", "printer")]))


def test_every_cause_and_fix_can_be_said_and_done(side):
    code = (CODE / "repairs.py").read_text(encoding="utf-8")
    for fix in FIXES:
        assert hasattr(Repairs, f"_do_{fix}"), fix
        assert f'"{fix}"' in code.split("def _worst_code")[1], fix  # some cause leads to it
    for area in AREAS:
        assert hasattr(Repairs, f"_{area}")
        for f in Repairs(side).look(area, "spotify"):
            assert f.id in FINDINGS and f.words and (f.fixes or f.you)
            for fix in f.fixes:
                assert Repairs(side).question(f, fix).count("Shall I") == 1 and Repairs(side).question(f, fix).endswith("?")


def test_nothing_deletes_a_file_or_installs_or_touches_security():
    for name in ("repairs", "fix_windows", "fix_mac", "fix_pc"):
        tree = ast.parse((CODE / f"{name}.py").read_text(encoding="utf-8"))
        used = {n.attr for n in ast.walk(tree) if isinstance(n, ast.Attribute)}
        assert not used & {"unlink", "rmtree", "remove", "rmdir"}, name
        said = " ".join(n.value for n in ast.walk(tree) if isinstance(n, ast.Constant) and isinstance(n.value, str)) if name != "fix_pc" else ""
        assert not re.search(r"Remove-Item|\bdel /|Set-MpPreference|advfirewall|NetFirewall|Invoke-Expression|\biex\b|Install-|winget|net user|DownloadString", said, re.I), name


def test_what_the_model_is_told():
    p = prompt("printer", 'my printer won\'t "work"', ["The printer is paused."], ["let it carry on"], mac=False)
    assert "Never a command" in p and "let it carry on" in p
