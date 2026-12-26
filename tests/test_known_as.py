""" "Call yourself Nova": he answers to it, says it and shows it, while everything inside goes on knowing him as Jarvis."""
import shutil
import threading
import types

import numpy as np
import pytest

from jarvis import known_as
from jarvis.brain import Brain
from jarvis.config import ROOT, load_config, read_settings, save_settings
from jarvis.hud import EventBus
from jarvis.hud.stage import Stage
from jarvis.own_name import after_name, calls, calls_last, fix_own_name
from jarvis.settings import Settings
from jarvis.style import COLOURS, MORE_COLOURS, VOICES, Style, colour_of, tones
from jarvis.voice_out import Sample, StreamingSpeaker


@pytest.fixture
def called():
    yield known_as.use
    known_as.use("Jarvis")


# ---------- the way in and the way out ----------
def test_nobody_who_kept_his_name_notices_anything():
    for text in ("Nova, open Word", "who plays Jarvis?", ""):
        assert known_as.heard(text) == text and known_as.said(text) == text
    data = {"text": "Jarvis"}
    assert known_as.shown(data) is data


@pytest.mark.parametrize("text, inside", [
    ("Nova, open my email", "Jarvis, open my email"), ("hey nova what's the time", "hey Jarvis what's the time"), ("Nova open Word", "Jarvis open Word"),
    ("Switch back to Nova", "Switch back to Jarvis"), ("Goodbye, Nova.", "Goodbye, Jarvis."), ("What do you think, Nova?", "What do you think, Jarvis?"),
    ("Is Nova listening?", "Is Jarvis listening?"), ("Nova's voice is nice", "Jarvis's voice is nice"),
    ("What's the weather in Nova Scotia?", "What's the weather in Nova Scotia?"), ("Text Nova that I'm late", "Text Nova that I'm late"),
    ("Who plays Jarvis in Iron Man?", "Who plays JARVIS in Iron Man?")])
def test_his_name_becomes_jarvis_inside_and_comes_back_out(called, text, inside):
    called("nova")
    assert known_as.heard(text) == inside
    assert known_as.said(inside).lower() == text.lower()


@pytest.mark.parametrize("text, inside", [
    ("Max, open Word", "Jarvis, open Word"), ("Max open Word", "Jarvis open Word"), ("Hey Max", "Hey Jarvis"), ("Thanks Max", "Thanks Jarvis"),
    ("Switch back to Max", "Switch back to Jarvis"), ("Max volume", "Max volume"), ("Set it to max", "Set it to max"), ("Turn it up to max.", "Turn it up to max."), ("Is it max?", "Is it max?")])
def test_a_name_that_is_also_a_word(called, text, inside):
    called("Max")
    assert known_as.heard(text) == inside


def test_paths_and_the_project_keep_the_real_name(called):
    called("Nova")
    text = r"Jarvis lives in C:\Me\Jarvis and /home/Jarvis/x. Ask the Jarvis project. Jarvis's page is on github.com/x/Jarvis."
    assert known_as.said(text) == r"Nova lives in C:\Me\Jarvis and /home/Jarvis/x. Ask the Jarvis project. Nova's page is on github.com/x/Jarvis."


def test_he_is_woken_by_it(called):
    called("Nova")
    assert [calls(t) for t in ("Nova", "yo Nova", "Nova, what's the", "good morning Nova", "I like Nova", "Omar, open the")] == ["name", "name", "asked", "greeted", "", ""]
    assert calls_last("What do you think, Nova?")
    assert after_name(fix_own_name("so anyway. Hey Nova, open Word", called=True)) == ("Jarvis, ", "open Word")
    assert fix_own_name("Hey Novah, open Word", called=True) == "Jarvis, open Word"  # misheard, and it is known that he was called
    assert fix_own_name("Novah, open Word") == "Novah, open Word"


def test_a_name_he_cannot_have():
    assert all(known_as.trouble(n) for n in ("Friday", "ultron", "Claude", "Al", "", "نوفا", "One Two Three", "R2D2"))
    assert not any(known_as.trouble(n) for n in (*known_as.SUGGESTED, "Mary Jane", "Alfred"))
    assert all(known_as.wakes(n)[0] == "good" for n in known_as.SUGGESTED)
    assert known_as.wakes("Athena")[0] == "poor" and known_as.wakes("Max")[0] == known_as.wakes("Alexa")[0] == known_as.wakes("Bob")[0] == "fair"


def test_the_display_and_his_voice_use_it(called):
    called("Nova")
    bus = EventBus()
    q = bus.subscribe()
    bus.publish("reply", text="Jarvis at your service.", model="Jarvis")
    assert {k: v for k, v in q.get_nowait().items() if k in ("text", "model")} == {"text": "Nova at your service.", "model": "Jarvis"}

    class Speaker(StreamingSpeaker):
        def synth(self, sentence, pace=1.0):
            made.append(str(sentence))
            return np.zeros(1, np.float32)

    class ReadOut(str):
        pause = 0
    made, s = [], Speaker()
    s._made("Jarvis online.", 1.0), s._made(ReadOut("Jarvis is in this article."), 1.0)
    assert made == ["Nova online.", "Jarvis is in this article."]


def test_the_config_has_both(tmp_path):
    (tmp_path / "config.yaml").write_text("assistant_name: Jarvis\nroutes: {quick: {model: x}}\n", encoding="utf-8")
    assert load_config(tmp_path / "config.yaml").raw["known_as"] == "Jarvis"
    save_settings({"assistant_name": "Nova"}, tmp_path)
    raw = load_config(tmp_path / "config.yaml").raw
    assert (raw["known_as"], raw["assistant_name"]) == ("Nova", "Jarvis")
    save_settings({"known_as": "Atlas"}, tmp_path)  # what it is called now; the other one was there before
    assert load_config(tmp_path / "config.yaml").raw["known_as"] == "Atlas"


def test_the_settings_screen_has_them(style, tmp_path):
    shutil.copy(ROOT / "config.yaml", tmp_path)
    rows = {r["key"]: r for p in style.settings.picture()["pages"] if p["key"] == "style" for r in p["rows"]}
    assert rows["known_as"]["value"] == "Jarvis" and rows["known_as"]["more"]["how"] == "good" and "Nova" in rows["known_as"]["more"]["names"]
    assert set(rows["voice.kokoro_voice"]["more"]) == set(VOICES) and rows["hud.colour"]["kind"] == "colour"
    assert style.settings.change("known_as", " nova ") == {"ok": True, "waits": True} and style.name == "Nova" and style.settings.waiting() == ["known_as"]
    assert "Friday" in style.settings.change("known_as", "friday")["why"] and style.name == "Nova"
    assert style.settings.change("hud.colour", "#4FD67A")["ok"] and style.stage.colour == style.stage.usual_colour == "#4fd67a"
    assert not style.settings.change("hud.colour", "url(x)")["ok"] and not style.settings.change("hud.colour", {})["ok"]
    assert style.settings.reset("style") == {"ok": True} and style.name == "Jarvis" and style.stage.colour == "gold" and style.settings.waiting() == []


# ---------- choosing ----------
class Voice:
    speaking, muted = threading.Event(), staticmethod(lambda: False)

    def __init__(self):
        self.now, self.played = {}, []

    def has(self, voice):
        return True

    def take_voice(self, **what):
        self.now.update(what)
        return True

    def sample(self, *what):
        self.played.append(what)


@pytest.fixture
def style(tmp_path):
    """One whose settings.yaml is in a folder of its own. style.kept() is what is in it."""
    cfg = load_config()
    cfg.folder = tmp_path
    s = Style(Settings(cfg, types.SimpleNamespace(stage=Stage(EventBus()))))
    s.settings.speaker, s.stage, s.kept = Voice(), s.settings.brain.stage, lambda: read_settings(tmp_path)
    return s


@pytest.mark.parametrize("text", ["Call yourself Nova", "Can I call you Nova?", "Change your name to nova", "Jarvis, your name is now Nova", "I'll call you Nova from now on"])
def test_naming_him(style, text):
    assert "Nova it is" in style.handle(text) and "still Jarvis" in style.handle("call yourself Atlas")
    assert style.kept() == {"known_as": "Atlas"}
    assert "stay Jarvis" in style.handle("call yourself Jarvis") and style.kept() == {"known_as": "Jarvis"}


def test_going_back_to_jarvis_and_keeping_the_name(style, called):
    called("Nova")
    style.cfg.raw["known_as"] = "Nova"
    assert "Nova already" in style.handle(known_as.heard("Call yourself Nova")) and not style.kept()
    assert "Jarvis it is" in style.handle(known_as.heard("Call yourself Jarvis")) and style.kept() == {"known_as": "Jarvis"}


@pytest.mark.parametrize("text", ["Can I call you back?", "Can I call you later?", "Call Nova", "What's your name?", "Use the voice notes", "Talk slower music", "Make it green", "Go green",
                                  "Always be nice", "Make green tea", "Who is Emma?", "Listen to my voice"])
def test_what_is_about_something_else(style, text):
    assert style.handle(text) is None and not style.kept()


def test_a_name_he_refuses_changes_nothing(style):
    assert "Friday is the other" in style.handle("Call yourself Friday") and not style.kept()


def test_voices(style):
    assert "Emma" in style.handle("Use Emma's voice") and style.settings.speaker.now == {"voice": "bf_emma"} and style.kept() == {"voice": {"kokoro_voice": "bf_emma"}}
    assert "Bella" in style.handle("Use an American accent")  # she stays a woman
    assert "Michael" in style.handle("Speak with a male voice")
    assert "George" in style.handle("Use your usual voice") and "Fable" in style.handle("Change your voice")
    assert "Isabella" in style.handle("What voices do you have?")
    assert style.hear("bm_lewis")["ok"] and style.settings.speaker.played[-1][0] == "bm_lewis" and style.voice == "bm_fable" and not style.hear("nobody")["ok"]
    style.settings.speaker = StreamingSpeaker()  # one with no choice of voices
    assert "can't change" in style.handle("Use Emma's voice") and style.voice == "bm_fable"


@pytest.mark.parametrize("text", ["Is there a way to change your voice?", "Jarvis, how do I change your voice?", "Can I change your voice?", "Can your voice be changed?",
                                  "I want to change your voice", "Do you have any other voices?", "Is there any way of changing your voice?"])
def test_asking_whether_his_voice_can_change_tells_the_choice(style, text):
    """Issue 1 of the public page: it went to a model, which didn't have to know."""
    said = style.handle(text)
    assert "12 voices" in said and "use Emma's voice" in said and not style.kept()


@pytest.mark.parametrize("text", ["Can you use my voice?", "Can you use my own voice as yours?", "Clone my voice", "Could you talk in my voice?", "Can you sound like me?", "Change your voice to mine",
                                  "Can I give you a recording of my own voice to use as yours?", "I want to upload a voice recording of me for you to use as your voice", "Can I send you my voice recording so you can sound like me?",
                                  "Can I give you a custom voice?", "Do you support voice cloning?"])
def test_someones_voice_only_as_it_is_read_to_him(style, text):
    said = style.handle(text)
    assert "read to me here, live" in said and "I don't take recordings" in said and "record a voice for you" in said and not style.kept()


@pytest.mark.parametrize("text", ["Do you know my voice?", "Learn my voice", "Forget my voice", "Use my voice note as the reminder", "Write it like me", "Send my voice recording to Omar", "Use your own voice in the car",
                                  "Can you copy my voice note to the desktop?", "Upload a recording of my voice to Drive", "Talk to me", "Can I change your colour?"])
def test_other_things_about_voices_are_left_alone(style, text):
    assert style.handle(text) is None and not style.kept()


def test_the_choice_where_there_is_only_one_voice(style, monkeypatch):
    monkeypatch.setattr(style.settings, "find", lambda key: None)
    assert "only the one" in style.handle("Is there a way to change your voice?")


def test_pace(style):
    style.handle("Talk a bit slower")
    assert style.pace == 1.05 and style.settings.speaker.now == {"speed": 1.05}
    style.handle("You talk too slowly"), style.handle("Speak faster from now on")
    assert style.pace == 1.25
    assert style.set_pace(9)[0] and style.pace == 1.6
    style.handle("Talk normally")
    assert style.pace == 1.15


def test_colours(style):
    assert style.stage.command("go green") == "Green it is." and style.stage.colour == MORE_COLOURS["green"] and not style.kept()  # only until he restarts
    style.handle("Keep this colour")
    assert style.kept() == {"hud": {"colour": MORE_COLOURS["green"]}} and style.stage.command("go default") and style.stage.colour == MORE_COLOURS["green"]
    assert "ice blue" in style.handle("Always be blue") and style.stage.colour == "ice"
    assert style.set_colour("#ABCDEF")[0] and style.stage.colour == "#abcdef"
    assert not style.set_colour("url(x)")[0] and colour_of("#12345") == "" and all(colour_of(c) == c for c in COLOURS)
    dim, body, bright = tones("#000040")
    assert sum(dim) < sum(body) < sum(bright) and body[2] > 200  # dark blue is lifted until it can be seen


def test_every_voice_on_the_list_is_one_kokoro_has():
    assert all(v[:3] in ("bm_", "bf_", "am_", "af_") for v in VOICES) and "af_heart" not in VOICES  # that is Friday
    assert Sample("Hello", "bf_emma", 9).speed == 2.0


def test_the_whole_of_it_through_brain(called):
    brain = Brain(load_config(), ask=lambda *a, **k: "Fine.")
    got = brain.instant("Call yourself Nova")
    assert got.details["local"] == "style" and "Nova it is" in got.text
    called("Nova")
    prompt = brain.build_prompt("who are you?")
    assert "You are Nova" in prompt and "[[become: jarvis]]" in prompt and "Jarvis," not in prompt


@pytest.mark.parametrize("text, part", [("Is there a way to change your voice?", "12 voices"), ("Can you use a recording of my own voice as your voice?", "read to me here, live")])
def test_a_question_about_his_voice_needs_no_model(text, part):
    got = Brain(load_config(), ask=lambda *a, **k: "Fine.").instant(text)
    assert got.details["local"] == "style" and part in got.text
