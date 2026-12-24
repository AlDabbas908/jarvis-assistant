"""Easier to see and use: captions, larger text, stronger contrast, less movement, and everything from the keyboard."""
import json
import re
import time
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from jarvis.personality import normalize
from jarvis.config import load_config
from jarvis.hud import EventBus, Hud, HudSpeaker
from jarvis.hud.easy import CHOICES, Easy, checked
from jarvis.hud.stage import Stage
from jarvis.own_chrome import OwnChrome, _chrome
from jarvis.voice_out import StreamingSpeaker

STATIC = Path(__file__).parents[1] / "jarvis" / "hud" / "static"
CHROME = _chrome() or next((p for p in ["/opt/pw-browsers/chromium"] if Path(p).is_file()), None)
USUAL = {"captions": False, "text_size": 100, "contrast": "auto", "movement": "auto"}


@pytest.fixture
def kept(monkeypatch):
    got = []
    monkeypatch.setattr("jarvis.hud.easy.save_settings", got.append)
    return got


@pytest.mark.parametrize("said, what", [
    ("Make your text bigger", {"text_size": 125}), ("bigger text please", {"text_size": 125}), ("can you make the text bigger on your screen", {"text_size": 125}), ("your text is too small", {"text_size": 125}),
    ("I can't read your text", {"text_size": 125}), ("make your text 200 percent", {"text_size": 200}), ("text size 150", {"text_size": 150}),
    ("Turn on captions", {"captions": True}), ("captions on", {"captions": True}), ("turn your captions on", {"captions": True}), ("write what you say on your screen", {"captions": True}),
    ("High contrast", {"contrast": "more"}), ("turn on high contrast", {"contrast": "more"}), ("Move less", {"movement": "less"}), ("less movement", {"movement": "less"}), ("stop moving so much", {"movement": "less"})])
def test_ways_of_asking(kept, said, what):
    easy = Easy(EventBus())
    assert easy.command(normalize(said))
    assert easy.now() == {**USUAL, **what} and kept == [{"hud": {"easy": what}}]


@pytest.mark.parametrize("said, before, what", [
    ("smaller text", {"text_size": 150}, {"text_size": 125}), ("normal text size", {"text_size": 200}, {"text_size": 100}), ("captions off", {"captions": True}, {"captions": False}),
    ("turn off the captions", {"captions": True}, {"captions": False}), ("normal contrast", {"contrast": "more"}, {"contrast": "normal"}), ("move normally again", {"movement": "less"}, {"movement": "full"})])
def test_and_back(kept, said, before, what):
    easy = Easy(EventBus(), before)
    assert easy.command(normalize(said)) and easy.now() == {**USUAL, **what}


@pytest.mark.parametrize("said", [
    "make the text bigger", "make it bigger", "turn on subtitles", "show me the subtitles", "keyboard shortcuts for Excel", "what are the keyboard shortcuts in Word", "make the font bigger in my essay",
    "write a caption for this picture", "stop moving to the music", "stop moving", "move the window left", "game captions on", "text Omar", "text 150 to Omar", "what's the contrast between them", "don't move",
    "compare and contrast these two poems", "add captions to my video"])
def test_what_is_about_something_else(kept, said):
    assert Easy(EventBus()).command(normalize(said)) is None and not kept


def test_the_ends_of_the_sizes(kept):
    easy = Easy(EventBus(), {"text_size": 200})
    assert "as big as" in easy.command("bigger text") and easy.now()["text_size"] == 200
    easy = Easy(EventBus())
    assert "smallest" in easy.command("smaller text") and not kept


def test_what_is_in_the_settings_is_checked():
    assert checked(None) == checked("large") == USUAL == {k: v[0] for k, v in CHOICES.items()}
    assert checked({"text_size": 150, "contrast": "loud", "captions": 1, "movement": ["less"]}) == {**USUAL, "text_size": 150}
    assert checked(load_config().raw["hud"]["easy"]) == USUAL  # his look is as it was until someone asks


def test_it_lasts_only_until_a_restart_if_it_cannot_be_kept(monkeypatch):
    def full(more):
        raise OSError("disk full")
    monkeypatch.setattr("jarvis.hud.easy.save_settings", full)
    easy = Easy(EventBus())
    assert "until I restart" in easy.command("captions on") and easy.now()["captions"]


def test_the_models_display_action(kept):
    stage = Stage(EventBus())
    stage.easy = Easy(stage.bus)
    assert stage.act("text bigger") and stage.act("captions on") and stage.act("contrast more") and stage.act("movement less")
    assert stage.easy.now() == {"captions": True, "text_size": 125, "contrast": "more", "movement": "less"}
    with pytest.raises(ValueError):
        stage.act("text sideways")


def test_his_words_are_told_sentence_by_sentence():
    class Speaker(StreamingSpeaker):
        def synth(self, sentence, pace=1.0):
            import numpy as np
            return np.zeros(10, dtype="float32")

    bus = EventBus()
    inner = Speaker()
    HudSpeaker(inner, bus)
    page = bus.subscribe()
    inner.on_sentence("Your first lesson is Physics.")
    sent = page.get(timeout=2)
    assert (sent["event"], sent["text"]) == ("caption", "Your first lesson is Physics.")


# ---------- over HTTP ----------
@pytest.fixture
def hud(kept):
    hud = Hud(load_config(), port=0)
    hud.start(open_window=False)
    yield hud
    hud.stop()


def _post(hud, body, **headers):
    req = urllib.request.Request(f"{hud.url}api/easy", data=json.dumps(body).encode(), headers=headers)
    try:
        return urllib.request.urlopen(req, timeout=5).status
    except urllib.error.HTTPError as e:
        return e.code


def test_the_page_can_choose_too(hud, kept):
    page = hud.bus.subscribe()
    assert _post(hud, {"text_size": 150}) == 200
    sent = page.get(timeout=2)
    assert sent["event"] == "easy" and sent["text_size"] == 150 and kept == [{"hud": {"easy": {"text_size": 150}}}]
    assert json.loads(urllib.request.urlopen(hud.url + "api/info").read())["easy"]["text_size"] == 150  # a page opened later is right too
    for bad in ({}, {"text_size": 151}, {"text_size": "150"}, {"captions": 1}, {"colour": "red"}, {"self": 1}, {"contrast": ["more"]}, []):
        assert _post(hud, bad) == 400
    assert _post(hud, {"text_size": 100}, Origin="https://evil.example") == 403
    assert hud.easy.now()["text_size"] == 150 and len(kept) == 1


# ---------- the page itself ----------
def test_scripts_ask_him_whether_to_keep_still():
    """"Move less" has to reach every script, also on a computer that isn't set to it."""
    asks = [p.name for p in STATIC.glob("*.js") if "prefers-reduced-motion" in p.read_text(encoding="utf-8")]
    assert [n for n in asks if f'src="{n}"' in (STATIC / "index.html").read_text(encoding="utf-8")] == ["easy.js"]


@pytest.mark.skipif(not CHROME, reason="needs Chrome")
def test_everything_from_the_keyboard(hud, tmp_path):
    pytest.importorskip("websocket")
    hud.can_mute = {"voice": True, "mic": False}  # no microphone
    hud._entrance = 0
    codes = {"Enter": 13, "Escape": 27, "Tab": 9, "F6": 117, "ArrowRight": 39}

    def soon(page, what):
        until = time.time() + 15
        while not page.eval(what):
            assert time.time() < until, what
            time.sleep(0.05)

    def press(page, key):
        for kind in ("rawKeyDown", "char", "keyUp") if key == "Enter" else ("rawKeyDown", "keyUp"):
            page.call("Input.dispatchKeyEvent", type=kind, key=key, code=key, windowsVirtualKeyCode=codes.get(key, 0), **({"text": "\r"} if key == "Enter" else {}))

    def type_(page, text):
        for c in text:
            page.call("Input.dispatchKeyEvent", type="keyDown", key=c, text=c)
            page.call("Input.dispatchKeyEvent", type="keyUp", key=c)

    with OwnChrome(tmp_path / "b", chrome=CHROME, flags=["--no-sandbox"]).page() as page:
        page.go(hud.url)
        soon(page, "document.activeElement.id === 'ask-input'")  # with no microphone it is ready to be typed in
        usual = page.eval("parseFloat(getComputedStyle(document.getElementById('ask-input')).fontSize)")
        type_(page, "hello")
        press(page, "Enter")
        assert hud.requests.get(timeout=5) == "hello"

        hud.easy.set(text_size=150, captions=True, movement="less")
        soon(page, f"parseFloat(getComputedStyle(document.getElementById('ask-input')).fontSize) === {usual * 1.5}")
        assert page.eval("still.matches")
        hud.bus.publish("voice", on=True, text="Your first lesson is Physics. Then lunch.")
        hud.bus.publish("caption", text="Your first lesson is Physics.")
        soon(page, "document.getElementById('said-text').textContent === 'Your first lesson is Physics.' && document.getElementById('said').getClientRects().length > 0")

        type_(page, "?")
        soon(page, "document.getElementById('keys').open")
        press(page, "Escape")
        soon(page, "!document.getElementById('keys').open && document.activeElement.id === 'ask-input'")

        hud.bus.publish("voice", on=False)
        hud.stage.put_up("Buses", "- one\n- two")
        soon(page, "!!document.querySelector('.stage .panel')")
        press(page, "F6")
        soon(page, "document.activeElement.matches('.panel')")
        press(page, "Escape")  # closes the panel the keyboard is in, and the box is ready again
        soon(page, "!document.querySelector('.stage .panel') && document.activeElement.id === 'ask-input'")

        hud.easy.set(text_size=100, movement="auto", captions=False)  # and all of it goes back to just what it was
        soon(page, f"parseFloat(getComputedStyle(document.getElementById('ask-input')).fontSize) === {usual}")
        assert page.eval("document.getElementById('said').hidden && !still.matches")
