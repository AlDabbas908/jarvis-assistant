""" His settings: changed on his screen or by voice, kept in settings.yaml, and counting at once where they can."""
import json
import shutil
import sys
import types
import urllib.error
import urllib.request

import pytest
import yaml

import together
from jarvis import personality
from jarvis.brain import Brain
from jarvis.config import ROOT, load_config, read_settings
from jarvis.hud import Hud
from jarvis.hud.stage import COLOURS
from jarvis.settings import PAGES, Settings
from jarvis.supervisor import Supervisor
from jarvis.weather import WeatherService


@pytest.fixture
def his(tmp_path, monkeypatch):
    """A Jarvis with a config folder of his own, and his screen. brain.settings is what is tested."""
    monkeypatch.setattr(personality, "HUMOUR_RATE", personality.HUMOUR_RATE)
    shutil.copy(ROOT / "config.yaml", tmp_path)
    cfg = load_config(tmp_path / "config.yaml")
    cfg.raw["user_name"] = "sir"
    cfg.raw.setdefault("codex", {})["workspace"] = str(tmp_path / "workspace")
    brain = Brain(cfg, ask=lambda *a, **k: pytest.fail("no model is needed"))
    brain.weather = WeatherService()
    hud = Hud(cfg, weather=None, port=0)
    hud.brain = brain
    brain.show_on(hud.stage)
    brain.settings.hud = hud
    return brain


def kept(brain):
    return read_settings(brain.cfg.folder)


def rows(settings):
    return {r["key"]: r for p in settings.picture()["pages"] for r in p["rows"]}


# ---------- the list ----------
def test_every_setting_is_one_that_config_yaml_has():
    raw = yaml.safe_load((ROOT / "config.yaml").read_text(encoding="utf-8"))
    everything = [s for p in PAGES for s in p.settings]
    assert len({s.key for s in everything}) == len(everything) and len({p.key for p in PAGES}) == len(PAGES)
    for s in everything:
        if s.kind in ("action", "open"):
            assert s.say and s.button, s.key
            continue
        if s.key in ("rewind.on", "room_ears.bell", "room_ears.name"):  # off until the user turns it on, and then as they left it, in a file of its own (rewind.py, room_ears.py)
            assert s.read and s.there and s.default is False
            continue
        if s.kept:  # it is part of the character the user made up (own_character.py), in a file of its own
            assert s.read and s.there and s.key.startswith("own_character.")
            continue
        if s.key == "always.with_computer":  # what counts is what the computer starts, not a file of his
            assert s.read and s.default is False
            continue
        at = raw
        for part in s.key.split("."):
            at = at.get(part, {}) if isinstance(at, dict) else {}
        assert at not in ({}, None), f"{s.key} isn't in config.yaml"
        if s.kind == "slider":
            assert s.low <= at <= s.high, s.key
        if s.kind == "choice" and at != {}:
            nobody = types.SimpleNamespace(brain=types.SimpleNamespace(cast=types.SimpleNamespace(own_picture=None)))  # "Who is there" lists a character of the user's own too
            assert at in [o[0] for o in (s.options(nobody) if callable(s.options) else s.options)], s.key


def test_the_colours_are_the_ones_he_has():
    assert {o[0] for p in PAGES for s in p.settings if s.key == "hud.colour" for o in s.options if not o[0].startswith("#")} == set(COLOURS)


def test_the_page_gets_all_it_needs_to_draw(his):
    picture = his.settings.picture()
    json.dumps(picture)
    assert [p["key"] for p in picture["pages"]][:2] == ["you", "style"] and picture["waiting"] == 0


# ---------- changing one ----------
def test_a_change_is_kept_and_counts_at_once(his):
    voice = types.SimpleNamespace(inner=types.SimpleNamespace(speed=1.1, voice="bm_george", take_voice=lambda **what: vars(voice.inner).update(what) or True))
    his.settings.speaker = voice
    told = []
    his.settings.changed = lambda: told.append(1)
    assert his.settings.change("voice.speech_speed", 1.3) == {"ok": True, "waits": False}
    assert voice.inner.speed == 1.3 and kept(his) == {"voice": {"speech_speed": 1.3}} and told
    assert load_config(his.cfg.folder / "config.yaml").voice["speech_speed"] == 1.3
    his.settings.change("personality.humour", 0.8)
    assert his.humour == personality.HUMOUR_RATE == 0.8
    his.settings.change("hud.form", "figure")
    assert his.stage.form == "figure" and kept(his)["hud"] == {"form": "figure"}


def test_what_makes_him_easier_to_see(his, monkeypatch):
    """Those rows and his own words for them ("bigger text") are one and the same."""
    saved = []
    monkeypatch.setattr("jarvis.hud.easy.save_settings", saved.append)
    assert rows(his.settings)["hud.easy.text_size"]["value"] == 100
    assert his.settings.change("hud.easy.text_size", 150)["ok"] and his.settings.hud.easy.now()["text_size"] == 150
    his.stage.command("captions on")
    now = rows(his.settings)
    assert (now["hud.easy.text_size"]["value"], now["hud.easy.captions"]["value"]) == (150, True)


def test_parts_that_hold_the_config_see_the_change(his):
    voice = his.cfg.voice
    his.settings.change("voice.silence_seconds", 2.0)
    assert voice["silence_seconds"] == 2.0


@pytest.mark.parametrize("key,value", [
    ("voice.speech_speed", 9), ("voice.speech_speed", "1.2"), ("voice.speech_speed", True), ("voice.speech_speed", float("nan")), ("voice.barge_in", "yes"), ("voice.barge_in", 1),
    ("hud.colour", "beige"), ("hud.colour", ["gold"]), ("headsup.quiet_from", "25:00"), ("headsup.quiet_from", "late"), ("user_name", "  "), ("codex.path", "evil.exe"), ("restart", True), ("nothing", 1)])
def test_what_makes_no_sense_changes_nothing(his, key, value):
    before = json.dumps(his.cfg.raw, default=str)
    done = his.settings.change(key, value)
    assert not done["ok"] and done["why"]
    assert json.dumps(his.cfg.raw, default=str) == before and not (his.cfg.folder / "settings.yaml").exists()


def test_words_are_made_harmless(his):
    his.settings.change("hud.city", "  New\nYork {x}<b> ")
    assert his.cfg.raw["hud"]["city"] == "New York x b" and his.weather.city == "New York x b"


def test_a_setting_that_needs_a_new_start_says_so(his):
    done = his.settings.change("past_conversations.enabled", False)
    assert done == {"ok": True, "waits": True} and his.settings.picture()["waiting"] == 1 and rows(his.settings)["past_conversations.enabled"]["waits"]
    assert his.settings.change("past_conversations.enabled", True) == {"ok": True, "waits": False}
    assert his.settings.picture()["waiting"] == 0


def test_one_that_cannot_be_kept_isnt_changed(his):
    (his.cfg.folder / "settings.yaml").write_text("voice: [", encoding="utf-8")
    done = his.settings.change("voice.silence_seconds", 2.5)
    assert not done["ok"] and "settings.yaml" in done["why"] and his.cfg.voice["silence_seconds"] != 2.5
    assert (his.cfg.folder / "settings.yaml").read_text(encoding="utf-8") == "voice: ["


def test_somebody_is_left_to_ask(his):
    his.cfg.raw["codex"]["enabled"], his.cfg.raw["claude"]["enabled"] = True, False
    assert "Claude" not in his.settings.change("codex.enabled", False)["why"] and his.cfg.raw["codex"]["enabled"]


def test_his_other_settings_stay(his):
    (his.cfg.folder / "settings.yaml").write_text("voice:\n  echo: 1\ncountry_code: '44'\n", encoding="utf-8")
    his.settings.change("voice.barge_in", False)
    assert kept(his) == {"voice": {"echo": 1, "barge_in": False}, "country_code": "44"}


def test_a_page_goes_back_as_it_came(his):
    came = his.cfg.voice["silence_seconds"]
    his.settings.change("voice.silence_seconds", 3)
    his.settings.change("hud.city", "Paris")
    assert his.settings.reset("voice") == {"ok": True}
    assert his.cfg.voice["silence_seconds"] == came and kept(his) == {"hud": {"city": "Paris"}}
    assert not his.settings.reset("nothing")["ok"]


def test_every_switch_there_is_can_be_turned_both_ways(tmp_path, monkeypatch):
    """With all of him there: none of them fails, and each shows what was just chosen."""
    brain, _ = together.everything(tmp_path, monkeypatch)
    brain.cfg.folder = tmp_path
    settings = brain.settings
    settings.brain.stage.wallpaper = settings.brain.stage.floating = None
    for key, row in rows(settings).items():
        if row["kind"] != "switch" or key in ("codex.enabled", "claude.enabled"):
            continue
        for value in (not row["value"], row["value"]):
            done = settings.change(key, value)
            assert done["ok"], (key, done)
            if key != "my_voice.enabled":  # he may not know it yet
                assert rows(settings)[key]["value"] is value, key


# ---------- by voice ----------
@pytest.mark.parametrize("said,page", [
    ("Show me your settings", ""), ("Jarvis, open your settings please", ""), ("Open your privacy settings", "privacy"), ("Where are your settings?", ""), ("Change your settings", ""),
    ("Take me to your listening settings", "voice"), ("Show me your notification settings", "alerts"), ("Open the settings page", "")])
def test_he_opens_them(his, said, page):
    reply = his.instant(said)
    assert reply and reply.details["local"] == "settings" and his.stage.snapshot()["settings"] == {"page": page} and "settings" in his.stage.snapshot()["panels"]
    assert his.instant("Close your settings") and "settings" not in his.stage.snapshot()["panels"]


@pytest.mark.parametrize("said", ["Open settings", "Open the settings", "Show me the sound settings", "Turn off the lights", "Set a timer to 5 minutes", "Turn on dark mode", "Open my Chrome settings",
                                  "Set the volume to 30", "What are your thoughts on privacy settings?", "Restart the computer", "Change the name to Final draft"])
def test_and_leaves_the_rest_alone(his, said):
    assert his.settings.handle(said) is None and not kept(his)


@pytest.mark.parametrize("said,key,value", [
    ("Set your pace to 1.3", "voice.speech_speed", 1.3), ("Set your humour to 80 percent", "personality.humour", 0.8), ("Turn off your entrance", "hud.entrance", False), ("Set your quiet hours from to 10 pm", "headsup.quiet_from", "22:00"),
    ("Change the weather city to new york", "hud.city", "New York"), ("Set the undo time to 10 seconds", "messages.undo_seconds", 10), ("Turn the listening tones off", "hud.sounds", False)])
def test_he_changes_one(his, said, key, value):
    his.actions = his.actions or types.SimpleNamespace()
    if key == "messages.undo_seconds" and key not in rows(his.settings):
        pytest.skip("no messages in this one")
    assert his.settings.handle(said).startswith("Done") and his.settings.value_of(key) == value


def test_out_of_range_he_says_what_would_do(his):
    assert "0.7 to 1.6" in his.settings.handle("Set your pace to 5")


# ---------- starting again ----------
def test_he_starts_again_only_where_something_starts_him(his):
    his.actions = types.SimpleNamespace(updates=types.SimpleNamespace(job=None))
    assert "Close me" in his.settings.handle("Restart yourself") and his.actions.updates.job is None
    his.settings.can_restart = lambda: True
    assert his.settings.handle("Restart yourself") and his.actions.updates.job == {"do": "restart"}


def test_the_supervisor_starts_him_again_with_nothing_changed(tmp_path, monkeypatch):
    sup, starts = Supervisor(["--typed"], root=tmp_path), []

    class Child:
        def wait(self):
            starts.append((list(sup.argv), sup.returning))
            if len(starts) == 1:
                sup.request_file.parent.mkdir(parents=True, exist_ok=True)
                sup.request_file.write_text('{"do": "restart"}', encoding="utf-8")
            return 0
    monkeypatch.setattr(sup, "_start", Child)
    monkeypatch.setattr(sup, "_change", lambda job: pytest.fail("nothing is to be changed"))
    assert sup.run() == 0 and starts == [(["--typed"], False), (["--typed"], True)]


# ---------- on the page ----------
def _post(hud, body, path="/api/settings", **headers):
    r = urllib.request.Request(hud.url.rstrip("/") + path, data=json.dumps(body).encode(), headers={"Content-Type": "application/json", **headers})
    try:
        with urllib.request.urlopen(r, timeout=5) as got:
            return got.status, json.load(got)
    except urllib.error.HTTPError as e:
        return e.code, None


def test_the_page_reads_and_changes_them(his):
    hud = his.settings.hud
    hud.start(open_window=False)
    try:
        with urllib.request.urlopen(hud.url.rstrip("/") + "/api/settings", timeout=5) as r:
            assert json.load(r)["pages"][0]["key"] == "you"
        status, got = _post(hud, {"key": "voice.barge_in", "value": False})
        assert status == 200 and got["ok"] and got["settings"]["waiting"] == 1 and kept(his) == {"voice": {"barge_in": False}}
        status, got = _post(hud, {"key": "voice.speech_speed", "value": 40})
        assert status == 200 and not got["ok"] and got["why"] and got["settings"]["pages"]
        assert _post(hud, {"reset": "voice"})[1]["settings"]["waiting"] == 0
        assert _post(hud, {"key": ["x"], "value": 1})[0] == 400 and _post(hud, {"key": "hud.colour"})[0] == 400
        assert _post(hud, {"key": "voice.barge_in", "value": False}, Origin="https://example.com")[0] == 403
        assert _post(hud, {"panel": "settings", "do": "show", "page": "privacy"}, path="/api/stage")[0] == 200
        assert his.stage.snapshot()["settings"] == {"page": "privacy"}
    finally:
        hud.stop() if hasattr(hud, "stop") else None


@pytest.mark.parametrize("part", ["user_name", "voice"])
def test_a_part_of_the_config_left_blank_does_not_stop_him(tmp_path, part):
    import pathlib

    import yaml

    from jarvis.config import load_config

    raw = yaml.safe_load((pathlib.Path(__file__).parent.parent / "config.yaml").read_text(encoding="utf-8"))
    raw[part] = None
    (tmp_path / "config.yaml").write_text(yaml.safe_dump(raw), encoding="utf-8")
    cfg = load_config(tmp_path / "config.yaml")
    assert cfg.raw["user_name"] == "sir" and isinstance(cfg.voice, dict)


def test_mac_top_bar_words(his):
    s, bus = his.settings, his.settings.hud.bus
    s.mac_menu = True
    s.hud.window.by_app = True
    q = bus.subscribe()
    assert s.handle("Stay in the top bar").startswith("Done")
    assert kept(his)["hud"]["start_in"] == "top_bar" and q.get(timeout=1)["do"] == "close"
    assert s.handle("Hide your top bar icon") and not kept(his)["hud"]["top_bar"]
    assert s.handle("Show your top bar icon") and kept(his)["hud"]["top_bar"]
    assert s.change("hud.fullscreen", False)["ok"]
    assert s.handle("Open full screen when you start") and kept(his)["hud"]["start_in"] == "screen"
    assert kept(his)["hud"]["fullscreen"]
    assert s.handle("Show the top bar in my spreadsheet") is None


def test_quick_box_settings_and_words(his):
    from jarvis.quick_ask import shortcut

    s = his.settings
    s.mac_menu = s.hud.quick.available = True
    s.hud.window.covered = lambda: False
    assert shortcut("Option J") == {"key": "option j", "code": 38, "mods": 2048}
    assert not s.change("quick.key", "j")["ok"]
    assert s.handle("change the quick box shortcut to Option Space").startswith("Done")
    assert kept(his)["quick"]["key"] == "option space"
    assert s.hud.quick.scene()["code"] == 49
    assert s.handle("read out what I type too").startswith("Done")
    assert kept(his)["quick"]["speak_typed"]
    assert s.handle("open the quick box") and s.hud.quick.opened == 1
    assert s.handle("pin yourself in the corner") and s.hud.quick.scene()["pin"]
    assert s.handle("pin a photo in the corner") is None
