"""Lights of any make through OpenRGB: "make my lights blue". Always against a stand-in server on a port of its own, never the real one."""
import json
import socket
import types

import pytest
import together
from fake_open_rgb import Device, FakeOpenRGB, mode
from test_lights import Switch

import jarvis.actions.runner as runner_py
import jarvis.lights as lights_py
from jarvis import open_rgb
from jarvis.actions import Action, ActionError, Plan
from jarvis.lights import Lights, Open, asked_more
from jarvis.pipeline_files import NotThis, step_of

BLUE = (0, 0, 255)


@pytest.fixture
def rgb():
    server = FakeOpenRGB()
    yield server
    server.close()
    assert not server.trouble


def use(brain, port, script=False, **k):
    brain.actions.lights = lights = Lights(Switch(here=script), other=Open(port=port, **{k_: v for k_, v in k.items() if k_ == "file"}), use=k.get("use", "auto"))
    if lights.other:
        lights.other.asleep = lambda: False
    return lights


@pytest.fixture
def brain(tmp_path, monkeypatch, rgb):
    monkeypatch.setattr(lights_py, "IS_MAC", False)  # these are about a PC, wherever they run
    b = together.everything(tmp_path, monkeypatch)[0]
    use(b, rgb.port, file=tmp_path / "lights.json")
    return b


def say(brain, text):
    r = brain.instant(text)
    return r.text if r else None


def nobody():
    """A port where nothing listens."""
    with socket.create_server(("127.0.0.1", 0)) as s:
        return s.getsockname()[1]


# ---------- what is meant ----------
@pytest.mark.parametrize("said, meant", [
    ("make my lights blue", ("colour", "blue", 0)), ("Turn the PC lights light blue, please", ("colour", "light blue", 0)), ("set my RGB to dark red", ("colour", "dark red", 0)),
    ("change the colour of my lights to purple", ("colour", "purple", 0)), ("change my lights color to green", ("colour", "green", 0)), ("lights red", ("colour", "red", 0)), ("give me warm white lights", ("colour", "warm white", 0)),
    ("dim my lights", ("brightness", "down", 0)), ("turn the lights down a bit", ("brightness", "down", 0)), ("make my lights brighter", ("brightness", "up", 0)), ("turn up the lights", ("brightness", "up", 0)),
    ("set my lights to 50%", ("brightness", "set", 50)), ("dim the lights to 20 percent", ("brightness", "set", 20)), ("set the brightness of my lights to 80", ("brightness", "set", 80)), ("turn my lights up to full", ("brightness", "set", 100)),
    ("set my lights to breathing", ("effect", "breathing", 0)), ("make my lights pulse", ("effect", "breathing", 0)), ("put my RGB on rainbow mode", ("effect", "rainbow", 0)), ("rainbow lights", ("effect", "rainbow", 0)),
    ("make the lights cycle through colours", ("effect", "colour cycle", 0)), ("what effects can my lights do?", ("effects", "", 0)), ("which effects do my lights have", ("effects", "", 0))])
def test_what_is_asked(said, meant):
    assert asked_more(said) == meant


@pytest.mark.parametrize("said", [
    "make your light violet", "make your lights blue", "make the display blue", "go blue", "turn down the brightness", "dim the screen", "set the brightness to 50", "play Red Lights", "why are traffic lights red?", "make them blue",
    "turn off my lights", "make my text blue", "make my Christmas lights red", "what can you do", "highlight it in yellow", "set the volume to 50 percent", "draw a rainbow", "green light", "turn it down"])
def test_not_about_them(said):
    assert asked_more(said) is None


def test_none_of_those_reach_them(brain, rgb):
    was = [d.packed() for d in rgb.devices]
    for said in ("make the display blue", "go gold", "turn down the brightness", "why are traffic lights red?", "make them blue"):
        brain.instant(said)
    assert [d.packed() for d in rgb.devices] == was


# ---------- doing it ----------
def test_a_colour_and_undo(brain, rgb):
    was = [d.packed() for d in rgb.devices]
    keyboard, memory, mouse = rgb.devices
    assert say(brain, "make my lights blue") == "Your lights are blue, sir."
    assert (keyboard.now["name"], keyboard.now["colours"], keyboard.now["source"]) == ("Static", [BLUE], 2)
    assert memory.now["name"] == "Direct" and memory.leds == [BLUE] * 2 and mouse.leds == [BLUE]
    assert say(brain, "make them blue") == "Your lights are blue already, sir."
    assert "turned your PC's lights blue" in say(brain, "what did you just do?")
    say(brain, "lights red")
    assert "as they were" in say(brain, "undo that") and mouse.leds == [BLUE]
    say(brain, "make my lights blue")
    assert was[1:] != [d.packed() for d in rgb.devices][1:]


def test_undo_puts_an_effect_back(brain, rgb):
    keyboard, memory, _ = rgb.devices
    say(brain, "make my lights blue")
    assert "as they were" in say(brain, "undo that")
    assert keyboard.now["name"] == "Rainbow Wave" and keyboard.now["bright"][2] == 3 and memory.leds == [(9, 9, 9)] * 2
    say(brain, "make my lights blue")
    memory.leds = [(1, 1, 1)] * 2  # from OpenRGB's own window
    assert "changed since" in say(brain, "undo that") and memory.leds == [(1, 1, 1)] * 2


def test_off_and_back_on_as_they_were(brain, rgb, tmp_path):
    keyboard, memory, mouse = rgb.devices
    assert say(brain, "turn off my lights") == "Your lights are off, sir."
    assert keyboard.now["name"] == memory.now["name"] == "Off" and mouse.leds == [(0, 0, 0)]
    assert say(brain, "are my lights on?") == "They're off, sir, going by OpenRGB." and say(brain, "lights off") == "Your lights are off already, sir."
    use(brain, rgb.port, file=tmp_path / "lights.json")  # he has been restarted in between
    assert say(brain, "lights back on") == "Your lights are on, sir."
    assert keyboard.now["name"] == "Rainbow Wave" and memory.leds == [(9, 9, 9)] * 2 and mouse.leds == [(9, 9, 9)]
    assert say(brain, "undo that") and keyboard.now["name"] == "Off"


def test_on_with_nothing_to_go_back_to(brain, rgb):
    for d in rgb.devices:
        d.active, d.leds = len(d.modes) - 1, [(0, 0, 0)] * len(d.leds)
    say(brain, "lights on")
    assert all(d.leds == [(255, 255, 255)] * len(d.leds) for d in rgb.devices[1:]) and rgb.devices[0].now["colours"] == [(255, 255, 255)]


def test_brightness(brain, rgb):
    keyboard, _, mouse = rgb.devices
    say(brain, "make my lights blue")
    assert say(brain, "dim my lights") == "Dimmer, sir." and mouse.leds == [(0, 0, 191)] and keyboard.now["bright"][2] == 3
    assert say(brain, "set them to 50 percent") == "Your lights are at 50 percent, sir." and mouse.leds == [(0, 0, 128)] and keyboard.now["bright"][2] == 2
    for _ in range(6):
        said = say(brain, "make the lights dimmer")
    assert "as dim as" in said and mouse.leds != [(0, 0, 0)]
    say(brain, "turn my lights up to full")
    assert mouse.leds == [BLUE] and say(brain, "make them brighter") == "They're as bright as they go, sir."
    say(brain, "lights off")
    assert "Turn them on first" in say(brain, "make my lights brighter")
    assert say(brain, "set my lights to 0%") == "Your lights are off already, sir."


def test_effects(brain, rgb):
    keyboard, memory, mouse = rgb.devices
    assert say(brain, "what effects can my lights do?") == "By OpenRGB, they can do Breathing, Rainbow Wave and Rainbow."
    assert say(brain, "make my lights pulse") == "Your lights are on breathing, sir. All but Memory and Mouse: OpenRGB can't do that on them."
    assert keyboard.now["name"] == "Breathing"
    assert say(brain, "rainbow lights") == "Your lights are on rainbow, sir. All but Mouse: OpenRGB can't do that on it."
    assert keyboard.now["name"] == "Rainbow Wave" and memory.now["name"] == "Rainbow"
    assert say(brain, "set my lights to comet mode") == "None of your lights has comet. They can do Breathing, Rainbow Wave and Rainbow."
    assert keyboard.now["name"] == "Rainbow Wave"


def test_what_a_model_asks_for(brain, rgb):
    do = lambda *a, **k: brain.actions._do(Action("lights", *a, **k))
    assert do("color", "#102030")[0] == "done" and rgb.devices[2].leds == [(16, 32, 48)]
    assert do("effect", "Rainbow Wave")[0] == "done" and rgb.devices[0].now["name"] == "Rainbow Wave"
    assert do("brightness", "", count=40)[0] == "done"
    for bad in (("colour", "elephant"), ("colour", ""), ("sideways", ""), ("effect", ""), ("brightness", "")):
        with pytest.raises(ActionError):
            do(*bad) if bad != ("brightness", "") else do("brightness", "purple")


def test_a_game_or_a_locked_pc_is_no_trouble(brain, rgb):
    brain.actions.lights.playing = lambda: "Rocket League"
    brain.actions._locked = lambda: True
    assert say(brain, "lights off") == "Your lights are off, sir."
    assert say(brain, "undo that")


def test_when_nothing_changed_he_does_not_say_it_did(brain, rgb):
    rgb.deaf = True
    assert "nothing changed" in say(brain, "make my lights blue")
    assert not any("lights" in d.did for d in brain.deeds.items)


# ---------- which way, and none ----------
def test_never_both(brain, rgb):
    was = [d.packed() for d in rgb.devices]
    lights = use(brain, rgb.port, script=True)
    assert "only does on and off" in say(brain, "make my lights blue")
    say(brain, "lights off")
    lights.settle(5)
    assert lights.switcher.asked == ["off"] and [d.packed() for d in rgb.devices] == was
    lights = use(brain, rgb.port, script=True, use="openrgb")
    assert say(brain, "make my lights blue") == "Your lights are blue, sir." and not lights.switcher.asked
    lights = use(brain, rgb.port, use="script")
    assert say(brain, "make my lights blue") is None


def test_a_deed_of_the_other_way_is_left(brain, rgb):
    say(brain, "make my lights blue")
    use(brain, rgb.port, script=True)
    assert "another way" in say(brain, "undo that")


def test_nothing_there_he_offers_to_help(brain):
    lights = use(brain, nobody())
    assert lights.offered and not lights.here
    assert "Shall I show you how?" in say(brain, "make my lights blue")
    assert "risks first" in say(brain, "yes")
    card = brain.stage.card
    assert "PawnIO" in json.dumps(card) and "damaged" in json.dumps(card)
    lights.other.asleep = lambda: True
    assert "SDK Server" in say(brain, "turn off my lights")


def test_help_without_a_display(brain):
    use(brain, nobody())
    opened = []
    brain.actions.display, brain.actions.pc.open_url = None, opened.append
    say(brain, "make my lights blue")
    assert "damaged" in say(brain, "yes") and opened == ["https://openrgb.org"]


def test_on_a_mac_only_where_openrgb_has_answered(brain, rgb, monkeypatch):
    monkeypatch.setattr(lights_py, "IS_MAC", True)
    monkeypatch.setattr(runner_py, "IS_MAC", True)
    lights = use(brain, nobody())
    assert not lights.offered and "can't work any lights from this Mac" in say(brain, "turn off my lights")
    assert "can't work any lights from this Mac" in say(brain, "make my lights blue") and not lights.offered
    lights = use(brain, rgb.port)
    assert not lights.offered and "blue" in say(brain, "make my lights blue") and lights.offered


def test_the_guide_knows_when_colours_work(brain, rgb):
    keys = lambda: {f.key for f in brain.guide.features()}
    use(brain, nobody())
    assert not {"lights", "light_colours"} & keys()
    use(brain, rgb.port).ready()
    assert {"lights", "light_colours"} <= keys()
    use(brain, rgb.port, script=True).other.there()
    assert "lights" in keys() and "light_colours" not in keys()


def test_the_settings(tmp_path, capsys):
    cfg = lambda **k: types.SimpleNamespace(raw={"lights": {"script": str(tmp_path / "none"), **k}}, codex={}, path=lambda p: tmp_path / p)
    assert lights_py.make_lights(cfg()).open().port == 6742
    assert lights_py.make_lights(cfg(use="script")).open() is None
    assert lights_py.make_lights(cfg(use="sideways", port=7000)).open().port == 7000 and "sideways" in capsys.readouterr().out


def test_steps_in_a_pipeline_file():
    assert step_of({"tool": "lights", "target": "colour", "text": "blue"})["text"] == "blue"
    assert step_of({"tool": "lights", "target": "off"})
    for bad in ({"target": "colour", "text": "blue; run x"}, {"target": "effect", "text": "rainbow"}, {"target": "off", "text": "everything"}):
        with pytest.raises(NotThis):
            step_of({"tool": "lights", **bad})


# ---------- the talking itself ----------
def test_what_is_wrong_at_the_other_end():
    with pytest.raises(open_rgb.NotRunning):
        open_rgb.Talk(port=nobody()).__enter__()
    for server, told in ((FakeOpenRGB(version=2), "too old"), (FakeOpenRGB(devices=[]), "doesn't see any")):
        with pytest.raises(ActionError, match=told):
            Open(port=server.port).colour(BLUE)
        server.close()


def test_two_of_the_same_name_are_told_apart():
    two = [Device("Stick", [mode("Direct", 0, 0x20, source=1)], 1) for _ in range(2)]
    server = FakeOpenRGB(two)
    with open_rgb.Talk(port=server.port) as t:
        found = t.devices()
        for i, d in enumerate(found):
            d.place = str(i)
            open_rgb.show(t, d, (i + 1, 0, 0))
        kept = open_rgb.scene(found)
        for d in found:
            open_rgb.put_out(t, d)
        assert open_rgb.put_back(t, found, kept[::-1]) == 2
        t.devices()
    assert [d.leds[0][0] for d in two] == [1, 2] and not server.trouble
    server.close()


def test_lights_dimmed_to_nothing_come_on_when_he_says_so(tmp_path):
    server = FakeOpenRGB([Device("Keyboard", [mode("Direct", 1, open_rgb.PER_LED | open_rgb.BRIGHTNESS, bright=(0, 100, 0), source=1)], leds=3)])
    try:
        lights = Open(tmp_path / "lights.json", port=server.port)
        assert lights.state() == "off"
        lights.on()
        assert lights.state() == "on"
    finally:
        server.close()
