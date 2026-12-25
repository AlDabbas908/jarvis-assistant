"""One press on the iPhone: what its key is good for, what the shortcut gets back, and the shortcut itself."""
import io
import json
import plistlib
import sys
import threading
import time
import wave
from pathlib import Path

import numpy as np
import pytest
from test_phone import ME, NAME, ask, connected, jarvis, phone  # noqa: F401

from jarvis import phone_button as pb

sys.path.insert(0, str(Path(__file__).parents[1] / "tools"))
import make_shortcut  # noqa: E402


@pytest.fixture(autouse=True)
def shortcut(tmp_path, monkeypatch):
    f = tmp_path / "jarvis.shortcut"
    f.write_bytes(b"AEA1 signed")
    monkeypatch.setattr(pb, "FILE", f)
    monkeypatch.setattr("jarvis.phone.SHORTCUT", f)
    return f


def button(p, key):
    status, body, _ = ask(p, "POST", "/api/button", **key)
    assert status == 200
    paste = json.loads(json.loads(body)["paste"])
    assert paste["at"] == f"https://{NAME}:{p.port}"
    return {"Authorization": "Bearer " + paste["key"]}


def press(p, key, text, **more):
    status, body, _ = ask(p, "POST", "/api/press", {"text": text}, **key, **more)
    return status, json.loads(body)


def test_he_answers_in_his_own_voice(jarvis):  # noqa: F811
    p = jarvis.brain.phone
    key = button(p, jarvis.key)
    status, got = press(p, key, "What's 15 percent of 240?")
    assert status == 200 and "36" in got["say"] and got["voice"] and "more" not in got
    status, sound, headers = ask(p, "GET", "/api/voice", **key)
    with wave.open(io.BytesIO(sound)) as w:
        assert w.getframerate() == 24000 and np.frombuffer(w.readframes(10), "<i2")[0] == 16383
    assert status == 200 and headers["Content-Type"] == "audio/wav"
    assert ask(p, "GET", "/api/voice", **key)[0] == 404  # once


def test_a_question_keeps_it_listening(jarvis):  # noqa: F811
    p = jarvis.brain.phone
    key = button(p, jarvis.key)
    assert press(p, key, "Shut down my PC")[1]["more"] and jarvis.brain.actions.awaiting()
    assert "more" not in press(p, key, "no")[1] and not jarvis.brain.actions.awaiting()


def test_silence_asks_nothing_of_him(jarvis):  # noqa: F811
    p = jarvis.brain.phone
    key = button(p, jarvis.key)
    p.answer = None
    assert "didn't hear" in press(p, key, "  ")[1]["say"]


def test_the_key_is_for_the_button_alone(phone):  # noqa: F811
    page = connected(phone)
    key = button(phone, page)
    for method, path in (("GET", "/api/state"), ("POST", "/api/say"), ("POST", "/api/again"), ("POST", "/api/alerts"), ("POST", "/api/stop"), ("POST", "/api/button")):
        assert ask(phone, method, path, {"text": "hello"}, **key)[0] == 401
    assert press(phone, page, "hello")[0] == 401 and ask(phone, "GET", "/api/voice", **page)[0] == 404  # nor the page's for this
    assert "set it up again" in press(phone, {"Authorization": "Bearer x"}, "hello")[1]["say"]
    assert key["Authorization"][7:] not in phone.file.read_text()


@pytest.mark.parametrize("who", [{"Tailscale_User_Login": "friend@example.com"}, {"Tailscale_User_Login": None}, {"Tailscale_User_Login": [ME, ME]},
                                 {"Tailscale_Funnel_Request": "?1"}, {"Host": "evil.example"}, {"Origin": "https://evil.example"}, {"Origin": None}])
def test_strangers_get_nothing_even_with_the_key(phone, who):  # noqa: F811
    key = button(phone, connected(phone))
    phone.answer = lambda *a: pytest.fail("he was asked")
    assert press(phone, key, "hello", **who)[0] == 403
    if who.get("Origin", "") is not None:
        assert ask(phone, "GET", "/api/voice", **key, **who)[0] == 403


def test_a_new_key_ends_the_last_and_disconnecting_ends_all(phone):  # noqa: F811
    page = connected(phone)
    first, second = button(phone, page), button(phone, page)
    assert press(phone, first, "hello")[0] == 401 and press(phone, second, "hello")[0] == 200
    assert phone.status().count("iPhone") == 1 and "button" not in phone.phones[-1]
    phone.disconnect()
    assert phone.phones == [] and not phone.knows(second["Authorization"][7:], button=True)


def test_the_page_offers_it_until_it_is_there(phone, shortcut):  # noqa: F811
    page = connected(phone)

    def shown():
        return json.loads(ask(phone, "GET", "/api/state", **page)[1])["button"]
    assert shown() == "offer"
    assert "Open me on your iPhone" in phone.handle("Set up my iPhone button") and shown() == "show"
    button(phone, page)
    assert shown() == "set"
    assert ask(phone, "GET", "/Jarvis.shortcut")[:2] == (200, b"AEA1 signed")
    assert ask(phone, "GET", "/Jarvis.shortcut", Tailscale_User_Login=None)[0] == 403
    shortcut.unlink()
    assert shown() == "" and "doesn't have" in phone.handle("Set up my iPhone button") and ask(phone, "POST", "/api/button", **page)[0] == 404


@pytest.mark.parametrize("said", ["Set up my iPhone button", "Set up the action button", "Can you set up the shortcut on my iPhone?", "Connect my iPhone's action button",
                                  "Let me call you with one press on my iPhone", "How do I talk to you from my iPhone button?", "Help me set up the button on my iPhone"])
def test_ways_of_asking(phone, said):  # noqa: F811
    assert "has to be connected first" in phone.handle(said)


@pytest.mark.parametrize("said", ["Set up a shortcut", "Make a button", "Press the button", "Use my iPhone", "Add a shortcut to my desktop", "Get my iPhone"])
def test_other_things_are_left_alone(phone, said):  # noqa: F811
    assert phone.button.handle(said) is None


@pytest.mark.parametrize("alerts", [True, False])
def test_what_takes_long_is_finished_and_follows(jarvis, monkeypatch, alerts):  # noqa: F811
    p, go_on, sent = jarvis.brain.phone, threading.Event(), []
    key = button(p, jarvis.key)
    monkeypatch.setattr(pb, "PATIENCE", 0.3)
    p.alerts.ready, p.alerts.send = lambda *_: alerts, lambda text, short="", **_: sent.append(short) or True
    done = threading.Event()

    def answer(text, sound):
        p.speaker.say("One moment.")
        go_on.wait(20)
        p.speaker.say("The secret answer.")
        done.set()
    p.answer = answer
    status, got = press(p, key, "a long one")  # what is waited for is looked at every five seconds
    assert status == 200 and "still on it" in got["say"] and got["voice"] and "more" not in got
    assert ("let you know" in got["say"]) == alerts and not sent
    go_on.set()
    assert done.wait(5)
    end = time.time() + 5
    while alerts and not sent and time.time() < end:
        time.sleep(0.02)
    assert len(sent) == alerts and "secret" not in str(sent)


def test_still_on_it_is_said_at_the_pace_of_his_own_voice(jarvis, monkeypatch):  # noqa: F811
    p, go_on = jarvis.brain.phone, threading.Event()
    key = button(p, jarvis.key)
    p.speaker.inner.sample_rate = 22050  # as most of his voices are
    monkeypatch.setattr(pb, "PATIENCE", 0.3)
    p.answer = lambda text, sound: go_on.wait(20)
    assert press(p, key, "a long one")[1]["voice"]
    go_on.set()
    with wave.open(io.BytesIO(ask(p, "GET", "/api/voice", **key)[1])) as w:
        assert w.getframerate() == 22050


def test_the_shortcut_holds_together():
    got = plistlib.loads(plistlib.dumps(make_shortcut.build()))
    made, depth = set(), []
    for a in got["WFWorkflowActions"]:
        more = a["WFWorkflowActionParameters"]
        used = [r["OutputUUID"] for r in results(more)]
        assert set(used) <= made
        made.add(more["UUID"])
        if "WFControlFlowMode" in more:
            mode = more["WFControlFlowMode"]
            if mode == 0:
                depth.append(more["GroupingIdentifier"])
            assert depth[-1] == more["GroupingIdentifier"]
            if mode == 2:
                depth.pop()
    ask_for = got["WFWorkflowImportQuestions"][0]
    first = got["WFWorkflowActions"][ask_for["ActionIndex"]]
    assert not depth and first["WFWorkflowActionIdentifier"].endswith("gettext") and first["WFWorkflowActionParameters"][ask_for["ParameterKey"]] == ""
    assert "Bearer \ufffc" in str(got) and "ts.net" not in str(got)


def results(x):
    if isinstance(x, dict):
        if x.get("Type") == "ActionOutput":
            yield x
        for k, v in x.items():
            if k == "attachmentsByRange":
                assert all(place.endswith(", 1}") for place in v)
            yield from results(v)
    elif isinstance(x, list):
        for v in x:
            yield from results(v)
