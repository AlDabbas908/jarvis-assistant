"""Talking to him in the car: what the shortcut is told to do next, that nobody is left in silence, and the shortcut itself, played
action by action against his real server."""
import io
import json
import socket
import threading
import time
import wave

import numpy as np
import pytest
from test_phone import NAME, ask, connected, jarvis, phone  # noqa: F401
from test_phone_alerts import with_ipad
from test_phone_button import button, make_shortcut, press, results

from jarvis import phone_button as pb
from jarvis import phone_car as pc
from jarvis.known import _phone_rows


@pytest.fixture(autouse=True)
def shortcuts(tmp_path, monkeypatch):
    for module, name, where in ((pb, "jarvis.shortcut", "jarvis.phone.SHORTCUT"), (pc, "jarvis-car.shortcut", "jarvis.phone.CAR_SHORTCUT")):
        f = tmp_path / name
        f.write_bytes(b"AEA1 " + name.encode())
        monkeypatch.setattr(module, "FILE", f)
        monkeypatch.setattr(where, f)
    return tmp_path


def paste(p, key):
    status, body, _ = ask(p, "POST", "/api/button", {"car": True}, **key)
    assert status == 200
    return json.loads(body)["paste"]


def car(p, key):
    return {"Authorization": "Bearer " + json.loads(paste(p, key))["key"]}


@pytest.mark.parametrize("shortcut", [button, car])
def test_stop_on_the_phone_also_drops_its_waiting_shortcut(phone, shortcut, monkeypatch):
    page = connected(phone)
    key = shortcut(phone, page)
    waiting, asked, replies = threading.Event(), [], []
    monkeypatch.setattr(phone.speaker, "interrupt", waiting.set)
    phone.answer = lambda text, sound: asked.append(text)
    with phone._turn:
        request = threading.Thread(target=lambda: replies.append(press(phone, key, "hello")))
        request.start()
        assert waiting.wait(5)
        assert ask(phone, "POST", "/api/stop", {}, **page)[0] == 200
        request.join(5)
        assert replies and replies[0][1]["say"] == "Stopped."
    assert not asked


def more(p, key):
    status, body, _ = ask(p, "POST", "/api/press", {"text": "what was said before", "next": "wait"}, **key)
    return json.loads(body)


def heard(p, key):
    status, sound, _ = ask(p, "GET", "/api/voice", **key)
    assert status == 200
    with wave.open(io.BytesIO(sound)) as w:
        return w.getnframes()


class Slow:
    """Stands in for him: says what it is told to, when it is told to."""

    def __init__(self, p):
        self.p, self.go, self.asked = p, threading.Semaphore(0), []
        p.answer = self

    lines = ()

    def __call__(self, text, sound):
        self.asked.append((text, self.p.speaker.driving))
        for line in self.lines:
            self.go.acquire(timeout=20)
            self.p.tap("reply", {"text": line})
            self.p.speaker.say(line)


def soon(what):
    end = time.time() + 5
    while not what() and time.time() < end:
        time.sleep(0.01)
    assert what()


# ---------- one request ----------
def test_he_answers_in_his_own_voice_and_that_is_all(jarvis):  # noqa: F811
    p = jarvis.brain.phone
    key = car(p, jarvis.key)
    status, got = press(p, key, "What's 15 percent of 240?")
    assert status == 200 and "36" in got["say"] and got["voice"] and got["next"] == "end"
    assert heard(p, key) and not p.car._on


def test_a_question_is_listened_to(jarvis):  # noqa: F811
    p = jarvis.brain.phone
    key = car(p, jarvis.key)
    assert press(p, key, "Shut down my PC")[1]["next"] == "ask" and jarvis.brain.actions.awaiting()
    assert press(p, key, "no")[1]["next"] == "end" and not jarvis.brain.actions.awaiting()


def test_he_knows_they_are_driving_and_only_then(jarvis, monkeypatch):  # noqa: F811
    p, slow = jarvis.brain.phone, Slow(jarvis.brain.phone)
    press(p, car(p, jarvis.key), "hello")
    press(p, button(p, jarvis.key), "hello")
    assert [d for _, d in slow.asked] == [True, False]


def test_silence_asks_nothing_of_him(jarvis):  # noqa: F811
    p = jarvis.brain.phone
    p.answer = None
    got = press(p, car(p, jarvis.key), " ")[1]
    assert "didn't hear" in got["say"] and got["next"] == "end"


def test_siri_can_read_it_instead(jarvis):  # noqa: F811
    p = jarvis.brain.phone
    key = car(p, jarvis.key)
    assert "Siri will read" in p.handle("Use Siri's voice in the car.")
    got = press(p, key, "What's 15 percent of 240?")[1]
    assert "36" in got["say"] and "voice" not in got and ask(p, "GET", "/api/voice", **key)[0] == 404
    assert press(p, button(p, jarvis.key), "What's 15 percent of 240?")[1]["voice"]  # the button keeps his
    p.handle("Use your own voice in the car")
    assert press(p, key, "What's 15 percent of 240?")[1]["voice"]


# ---------- what takes long ----------
def test_nobody_is_left_in_silence_and_nothing_is_said_twice(jarvis, monkeypatch):  # noqa: F811
    p, slow = jarvis.brain.phone, Slow(jarvis.brain.phone)
    monkeypatch.setattr(pc, "PATIENCE", 0.3)
    key = car(p, jarvis.key)
    slow.lines = ("Looking now.", "It is at five.")
    got = press(p, key, "when is padel")[1]
    assert "One moment" in got["say"] and got["voice"] and got["next"] == "wait"
    assert [more(p, key) for _ in range(3)] == [{"next": "wait"}] * 3
    assert "Still on it" in more(p, key)["say"]
    slow.go.release()
    got = more(p, key)
    assert got["say"] == "Looking now." and got["voice"] and got["next"] == "wait"
    slow.go.release()
    got = more(p, key)
    assert got["say"] == "It is at five." and got["voice"] and got["next"] == "end"
    assert [t for t, _ in slow.asked] == ["when is padel"]


def test_siri_reads_what_there_is_so_far(jarvis, monkeypatch):  # noqa: F811
    p, slow = jarvis.brain.phone, Slow(jarvis.brain.phone)
    monkeypatch.setattr(pc, "PATIENCE", 0.3)
    p.handle("use siri's voice in the car")
    key = car(p, jarvis.key)
    slow.lines = ("Looking now.", "It is at five.")
    slow.go.release()
    assert press(p, key, "when is padel")[1] == {"say": "Looking now.", "next": "wait"}
    slow.go.release()
    assert more(p, key) == {"say": "It is at five.", "next": "end"}


def test_what_takes_far_too_long_follows_as_an_alert(jarvis, monkeypatch):  # noqa: F811
    p, slow, sent = jarvis.brain.phone, Slow(jarvis.brain.phone), []
    monkeypatch.setattr(pc, "PATIENCE", 0.1)
    monkeypatch.setattr(pc, "GIVE_UP", 0.0)
    p.alerts.ready, p.alerts.send = lambda *_: True, lambda text, short="", **_: sent.append(text + short) or True
    slow.lines = ("The secret answer.",)
    got = press(p, car(p, jarvis.key), "a long one")[1]
    assert "take a while" in got["say"] and got["next"] == "end" and not sent
    slow.go.release()
    soon(lambda: sent)
    assert "I have your answer" in sent[0] and "secret" not in sent[0]


@pytest.mark.parametrize("in_time", [True, False])
def test_a_phone_that_hangs_up_gets_an_alert(jarvis, monkeypatch, in_time):  # noqa: F811
    p, slow, sent = jarvis.brain.phone, Slow(jarvis.brain.phone), []
    monkeypatch.setattr(pc, "PATIENCE", 0.1)
    monkeypatch.setattr(pc, "GONE", 0.5)
    p.alerts.ready, p.alerts.send = lambda *_: True, lambda text, short="", **_: sent.append(short) or True
    slow.lines = ("There you are.",)
    key = car(p, jarvis.key)
    assert press(p, key, "a long one")[1]["next"] == "wait"
    slow.go.release()
    if in_time:
        got = more(p, key)
        while got["next"] == "wait":
            got = more(p, key)
        assert got["say"] == "There you are."
        time.sleep(2.5)
        assert not sent
    else:
        soon(lambda: sent)


def test_he_was_started_again_meanwhile(jarvis):  # noqa: F811
    p = jarvis.brain.phone
    p.answer = lambda *a: pytest.fail("the old words were taken for new ones")
    got = more(p, car(p, jarvis.key))
    assert "lost track" in got["say"] and got["next"] == "ask"


# ---------- who gets in ----------
def test_the_key_is_for_the_car_alone_and_apart_from_the_buttons(phone):  # noqa: F811
    page = connected(phone)
    its_button, its_car = button(phone, page), car(phone, page)
    for method, path in (("GET", "/api/state"), ("POST", "/api/say"), ("POST", "/api/again"), ("POST", "/api/button"), ("POST", "/api/stop")):
        assert ask(phone, method, path, {"text": "hello"}, **its_car)[0] == 401
    assert "next" in press(phone, its_car, "hello")[1] and "next" not in press(phone, its_button, "hello")[1]
    new = car(phone, page)
    assert press(phone, its_car, "hello")[1]["next"] == "end" and press(phone, its_car, "hello")[0] == 401
    assert press(phone, new, "hello")[0] == press(phone, its_button, "hello")[0] == 200
    assert phone.status().count("iPhone") == 1 and {r["text"] for r in _phone_rows(phone)} == {"iPhone", "iPhone, its button", "iPhone, in the car"}
    phone.disconnect()
    assert phone.phones == []


@pytest.mark.parametrize("who", [{"Tailscale_User_Login": "friend@example.com"}, {"Tailscale_User_Login": None}, {"Tailscale_Funnel_Request": "?1"}, {"Origin": None}])
def test_strangers_get_nothing_even_with_the_key(phone, who):  # noqa: F811
    key = car(phone, connected(phone))
    phone.answer = lambda *a: pytest.fail("he was asked")
    assert press(phone, key, "hello", **who)[0] == 403


# ---------- setting it up ----------
def test_the_page_shows_the_steps_when_asked(phone, shortcuts):  # noqa: F811
    page = connected(phone)

    def shown():
        got = json.loads(ask(phone, "GET", "/api/state", **page)[1])
        return got["car"], got["button"]
    assert shown() == ("offer", "offer")
    assert "Open me on your iPhone" in phone.handle("Set yourself up in my car") and shown() == ("show", "offer")
    car(phone, page)
    assert shown() == ("set", "offer")
    assert ask(phone, "GET", pc.NAME)[:2] == (200, b"AEA1 jarvis-car.shortcut") and ask(phone, "GET", "/Jarvis.shortcut")[1] == b"AEA1 jarvis.shortcut"
    assert ask(phone, "GET", pc.NAME, Tailscale_User_Login=None)[0] == 403
    pc.FILE.unlink()
    assert shown() == ("", "offer") and "can't do that yet" in phone.handle("Set up CarPlay")
    assert ask(phone, "GET", pc.NAME)[0] == 404 and ask(phone, "POST", "/api/button", {"car": True}, **page)[0] == 404


@pytest.mark.parametrize("said", ["Set yourself up in my car", "Set up CarPlay", "Can I talk to you in my car?", "Put yourself in my car", "How do I talk to you in CarPlay?",
                                  "Connect my car", "Let me talk to you while I'm driving", "Add you to CarPlay", "I want to use you in the car"])
def test_ways_of_asking(phone, said):  # noqa: F811
    assert "has to be connected first" in phone.handle(said)


@pytest.mark.parametrize("said", ["Get my car", "Use the car", "Put it in the car", "Talk to Omar in the car", "How long does it take by car?", "Remind me when I'm driving", "Add the car to my list", "Use your own voice"])
def test_other_things_are_left_alone(phone, said):  # noqa: F811
    assert phone.car.handle(said) is None


# ---------- the shortcut, played as the iPhone would ----------
class IPhone:
    def __init__(self, p, pasted, answers, build=make_shortcut.build_car):
        self.p, self.answers, self.done, self.vars, self.log = p, list(answers), {}, {}, []
        self.actions = build()["WFWorkflowActions"]
        self.actions[0]["WFWorkflowActionParameters"]["WFTextActionText"] = pasted

    def of(self, x):
        """What a result or a named value is worth. None: nothing."""
        if isinstance(x, str):
            return x
        if x.get("Type") == "Variable" and "Variable" in x:
            return self.of(x["Variable"])
        if x.get("Type") == "Variable":
            return self.vars.get(x["VariableName"])
        if x.get("Type") == "ActionOutput":
            return self.done[x["OutputUUID"]]
        if x["WFSerializationType"] == "WFTextTokenAttachment":
            return self.of(x["Value"])
        if x["WFSerializationType"] == "WFDictionaryFieldValue":
            return {self.of(i["WFKey"]): self.of(i["WFValue"]) for i in x["Value"]["WFDictionaryFieldValueItems"]}
        words, at = x["Value"]["string"], x["Value"].get("attachmentsByRange", {})
        for place in sorted(at, key=lambda k: -int(k[1:].split(",")[0])):
            n = int(place[1:].split(",")[0])
            assert words[n] == make_shortcut.HOLE
            words = words[:n] + str(self.of(at[place]) or "") + words[n + 1:]
        return words

    def to(self, i, *modes):
        """The place of this block's next part."""
        group = self.actions[i]["WFWorkflowActionParameters"]["GroupingIdentifier"]
        return next(n for n in range(i + 1, len(self.actions)) if self.actions[n]["WFWorkflowActionParameters"].get("GroupingIdentifier") == group
                    and self.actions[n]["WFWorkflowActionParameters"]["WFControlFlowMode"] in modes)

    def fetch(self, m):
        at = f"https://{NAME}:{self.p.port}"
        url = self.of(m["WFURL"])
        assert url.startswith(at)
        status, body, headers = ask(self.p, m["WFHTTPMethod"], url[len(at):], self.of(m["WFJSONValues"]) if "WFJSONValues" in m else None, **self.of(m["WFHTTPHeaders"]))
        return body if headers["Content-Type"] == "audio/wav" else body.decode()

    def run(self):
        i, rounds = 0, 0
        while i < len(self.actions):
            a, m = self.actions[i]["WFWorkflowActionIdentifier"].rpartition(".actions.")[2], self.actions[i]["WFWorkflowActionParameters"]
            out, mode = None, m.get("WFControlFlowMode")
            if a == "gettext":
                out = self.of(m["WFTextActionText"])
            elif a == "detect.dictionary":
                out = json.loads(self.of(m["WFInput"]))
            elif a == "getvalueforkey":
                out = self.of(m["WFInput"]).get(m["WFDictionaryKey"])
            elif a == "setvariable":
                self.vars[m["WFVariableName"]] = self.of(m["WFInput"])
            elif a == "ask":
                self.log.append("listens")
                out = self.answers.pop(0)
            elif a == "downloadurl":
                out = self.fetch(m)
            elif a == "playsound":
                assert self.of(m["WFInput"])[:4] == b"RIFF"
                self.log.append("his voice")
            elif a == "speaktext":
                self.log.append(self.of(m["WFText"]))
            elif a == "exit":
                return self.log
            elif a == "conditional" and mode == 0:
                got = self.of(m["WFInput"])
                if not {100: got is not None, 101: got is None, 4: got == m.get("WFConditionalActionString")}[m["WFCondition"]]:
                    i = self.to(i, 1, 2)
            elif a == "conditional" and mode == 1:
                i = self.to(i, 2)
            elif a == "repeat.count" and mode == 0:
                start = i
            elif a == "repeat.count":
                rounds += 1
                if rounds < self.actions[start]["WFWorkflowActionParameters"]["WFRepeatCount"]:
                    i = start
            else:
                assert a == "conditional" and mode == 2, a
            self.done[m["UUID"]] = out
            i += 1
        return self.log


def test_the_shortcut_asks_answers_and_ends(jarvis):  # noqa: F811
    p = jarvis.brain.phone
    assert IPhone(p, paste(p, jarvis.key), ["What's 15 percent of 240?"]).run() == ["listens", "his voice"]
    assert IPhone(p, paste(p, jarvis.key), ["Shut down my PC", "no"]).run() == ["listens", "his voice"] * 2


def test_the_shortcut_waits_for_what_takes_long(jarvis, monkeypatch):  # noqa: F811
    p, slow = jarvis.brain.phone, Slow(jarvis.brain.phone)
    monkeypatch.setattr(pc, "PATIENCE", 0.2)
    p.handle("use siri's voice in the car")
    slow.lines = ("It is at five.",)
    threading.Timer(0.5, slow.go.release).start()
    log = IPhone(p, paste(p, jarvis.key), ["when is padel"]).run()
    assert log[0] == "listens" and "One moment" in log[1] and log[-1] == "It is at five." and len(log) == 3
    assert [t for t, _ in slow.asked] == ["when is padel"]


def test_the_shortcut_says_when_it_is_no_longer_let_in(jarvis):  # noqa: F811
    p = jarvis.brain.phone
    old = paste(p, jarvis.key)
    paste(p, jarvis.key)
    log = IPhone(p, old, ["hello"]).run()
    assert len(log) == 2 and "set it up again" in log[1]
    p.login = "friend@example.com"
    assert IPhone(p, old, ["hello"]).run() == ["listens", "I couldn't reach Jarvis."]


# ---------- with an iPad beside the phone ----------
def test_an_ipad_alone_has_no_car(phone):  # noqa: F811
    connected(phone)
    phone.phones[0]["name"] = "iPad"
    assert "has to be connected first" in phone.handle("Set yourself up in my car")
    connected(phone)
    assert "Open me on your iPhone" in phone.handle("Set yourself up in my car")


def test_a_lost_phone_takes_its_car_along_and_leaves_the_ipad(phone):  # noqa: F811
    page = connected(phone)
    its_car = car(phone, page)
    pad = connected(phone)
    phone.phones[-1]["name"] = "iPad"
    assert "Your iPad still can" in phone.handle("I lost my phone")
    assert press(phone, its_car, "hello")[0] == 401 and ask(phone, "GET", "/api/state", **pad)[0] == 200


def test_an_answer_from_the_road_goes_to_the_phone_even_when_alerts_go_to_the_ipad(phone):  # noqa: F811
    a, b, post, _ = with_ipad(phone)
    phone.alerts.handle("send my alerts to my iPad")
    phone.alerts.answered()
    assert "I have your answer" in post.words(a)[0] and post.words(b) == []


def test_an_answer_from_the_road_never_goes_to_an_ipad_at_home(phone):  # noqa: F811
    a, b, post, _ = with_ipad(phone)
    phone.alerts.handle("stop sending alerts to my phone")
    assert phone.alerts.ready() and not phone.alerts.ready("phone")
    phone.alerts.answered()
    assert post.words(a) == post.words(b) == []


def test_an_ipad_gets_no_key_for_a_button_or_a_car(phone):  # noqa: F811
    page = connected(phone)
    phone.phones[0]["name"] = "iPad"
    for what in ({}, {"car": True}):
        assert ask(phone, "POST", "/api/button", what, **page)[0] == 404
    assert len(phone.phones) == 1


def test_an_answer_the_phone_did_not_wait_for_follows_as_an_alert(jarvis):  # noqa: F811
    p, sent = jarvis.brain.phone, []
    p.alerts.ready, p.alerts.send = lambda *_: True, lambda text, short="", **_: sent.append(short) or True
    key, begun, go = car(p, jarvis.key), threading.Event(), threading.Event()

    def press_late(*a, **k):
        begun.set()
        go.wait(5)
        return {"say": "x" * 5_000_000, "next": "end"}  # more than the line holds, so that it is noticed at once
    p.car.press = press_late
    body = b'{"text": "a long one"}'
    line = socket.create_connection(("127.0.0.1", p.local))
    line.sendall((f"POST /api/press HTTP/1.1\r\nHost: {p.host}:{p.port}\r\nTailscale-User-Login: {p.login}\r\nOrigin: https://{p.host}:{p.port}\r\n"
                  f"Authorization: {key['Authorization']}\r\nContent-Type: application/json\r\nContent-Length: {len(body)}\r\n\r\n").encode() + body)
    assert begun.wait(5)
    line.close()
    go.set()
    soon(lambda: sent)
    assert "I have your answer" in sent[0]
    p.car.missed({"say": "One moment.", "next": "wait"})
    assert len(sent) == 1  # the rest of that one is still seen to


def test_it_is_only_listed_where_the_shortcut_is(phone):  # noqa: F811
    from types import SimpleNamespace

    from jarvis.guide import FEATURES, Guide
    from jarvis.settings import PAGES
    brain = SimpleNamespace(phone=phone)
    can = next(f for f in FEATURES if f.key == "car")
    voice = next(s for page in PAGES for s in page.settings if s.key == "phone.car_voice")
    lists = lambda: (Guide.missing(SimpleNamespace(brain=brain), can) is None, voice.there(SimpleNamespace(brain=brain)))
    assert lists() == (True, True)
    pc.FILE.unlink()
    assert lists() == (False, False)


def test_the_shortcut_holds_nothing_private():
    got = make_shortcut.build_car()
    assert "ts.net" not in str(got) and got["WFWorkflowName"] == "Talk to Jarvis" and list(results(got))
    assert pc.NAME == "/" + got["WFWorkflowName"].replace(" ", "%20") + ".shortcut"
