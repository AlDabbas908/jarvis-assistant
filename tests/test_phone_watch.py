"""Talking to him from an Apple Watch: Siri reads every answer, he knows that they see nothing, who gets in, and the shortcut itself,
played action by action against his real server."""
import json
import threading
from types import SimpleNamespace

import pytest
from test_phone import ask, connected, jarvis, phone  # noqa: F401
from test_phone_button import button, make_shortcut, press, results
from test_phone_car import IPhone, Slow, car, more

from jarvis import phone_button as pb
from jarvis import phone_car as pc
from jarvis import phone_watch as pw
from jarvis.known import _phone_rows


@pytest.fixture(autouse=True)
def shortcuts(tmp_path, monkeypatch):
    for module, name, where in ((pb, "jarvis.shortcut", "SHORTCUT"), (pc, "jarvis-car.shortcut", "CAR_SHORTCUT"), (pw, "jarvis-watch.shortcut", "WATCH_SHORTCUT")):
        f = tmp_path / name
        f.write_bytes(b"AEA1 " + name.encode())
        monkeypatch.setattr(module, "FILE", f)
        monkeypatch.setattr(f"jarvis.phone.{where}", f)


def paste(p, key):
    status, body, _ = ask(p, "POST", "/api/button", {"watch": True}, **key)
    assert status == 200
    return json.loads(body)["paste"]


def watch(p, key):
    return {"Authorization": "Bearer " + json.loads(paste(p, key))["key"]}


# ---------- one request ----------
def test_siri_reads_it_whatever_is_set_for_the_car(jarvis):  # noqa: F811
    p = jarvis.brain.phone
    key = watch(p, jarvis.key)
    assert p.car.own_voice()
    got = press(p, key, "What's 15 percent of 240?")[1]
    assert "36" in got["say"] and "voice" not in got and got["next"] == "end"
    assert ask(p, "GET", "/api/voice", **key)[0] == 404


def test_a_question_is_listened_to(jarvis):  # noqa: F811
    p = jarvis.brain.phone
    key = watch(p, jarvis.key)
    assert press(p, key, "Shut down my PC")[1]["next"] == "ask" and jarvis.brain.actions.awaiting()
    assert press(p, key, "no")[1]["next"] == "end" and not jarvis.brain.actions.awaiting()


def test_he_knows_it_is_the_watch_and_only_then(jarvis):  # noqa: F811
    p, how = jarvis.brain.phone, []
    p.answer = lambda *a: how.append((p.speaker.wrist, p.speaker.driving))
    for key in (watch(p, jarvis.key), car(p, jarvis.key), button(p, jarvis.key)):
        press(p, key, "hello")
    assert how == [(True, False), (False, True), (False, False)]


def test_he_doesnt_interpret_or_read_aloud_there(jarvis):  # noqa: F811
    p = jarvis.brain.phone
    key = watch(p, jarvis.key)
    if jarvis.brain.between:
        assert "Your watch can't do that" in press(p, key, "Interpret between English and Spanish")[1]["say"]


def test_what_takes_long_is_told_and_then_follows_as_an_alert(jarvis, monkeypatch):  # noqa: F811
    p, slow, sent = jarvis.brain.phone, Slow(jarvis.brain.phone), []
    monkeypatch.setattr(pc, "PATIENCE", 0.1)
    monkeypatch.setattr(pc, "GIVE_UP", 0.0)
    alerted = threading.Event()
    p.alerts.ready, p.alerts.send = lambda *_: True, lambda text, short="", **_: sent.append(text + short) or alerted.set() or True
    slow.lines = ("The secret answer.",)
    got = press(p, watch(p, jarvis.key), "a long one")[1]
    assert "take a while" in got["say"] and got["next"] == "end"
    slow.go.release()
    assert alerted.wait(5) and "secret" not in sent[0]


# ---------- who gets in ----------
def test_the_key_is_for_the_watch_alone_and_apart_from_the_others(phone):  # noqa: F811
    page = connected(phone)
    keys = its_button, its_car, its_watch = button(phone, page), car(phone, page), watch(phone, page)
    for method, path in (("GET", "/api/state"), ("POST", "/api/say"), ("POST", "/api/again"), ("POST", "/api/button"), ("POST", "/api/stop")):
        assert ask(phone, method, path, {"text": "hello"}, **its_watch)[0] == 401
    assert [press(phone, k, "hello")[0] for k in keys] == [200] * 3
    assert {r["text"] for r in _phone_rows(phone)} == {"iPhone", "iPhone, its button", "iPhone, in the car", "iPhone, on the watch"}
    new = watch(phone, page)
    assert press(phone, its_watch, "hello")[0] == 401 and [press(phone, k, "hello")[0] for k in (its_button, its_car, new)] == [200] * 3
    assert "can't reach me" in phone.handle("Disconnect my watch") and "isn't connected" in phone.handle("Disconnect my Apple Watch")
    assert press(phone, new, "hello")[0] == 401 and [press(phone, k, "hello")[0] for k in (its_button, its_car)] == [200] * 2
    last = watch(phone, page)
    phone.disconnect()
    assert phone.phones == [] and last


@pytest.mark.parametrize("who", [{"Tailscale_User_Login": "friend@example.com"}, {"Tailscale_User_Login": None}, {"Tailscale_Funnel_Request": "?1"}, {"Origin": None}])
def test_strangers_get_nothing_even_with_the_key(phone, who):  # noqa: F811
    key = watch(phone, connected(phone))
    phone.answer = lambda *a: pytest.fail("he was asked")
    assert press(phone, key, "hello", **who)[0] == 403


def test_an_ipad_has_no_watch(phone):  # noqa: F811
    page = connected(phone)
    phone.phones[0]["name"] = "iPad"
    assert ask(phone, "POST", "/api/button", {"watch": True}, **page)[0] == 404
    assert "has to be connected first" in phone.handle("Set up my Apple Watch")


# ---------- setting it up ----------
def test_the_page_shows_the_steps_when_asked(phone):  # noqa: F811
    page = connected(phone)

    def shown():
        got = json.loads(ask(phone, "GET", "/api/state", **page)[1])
        return got["watch"], got["car"], got["button"]
    assert shown() == ("offer",) * 3
    assert "Open me on your iPhone" in phone.handle("Set yourself up on my Apple Watch") and shown() == ("show", "offer", "offer")
    watch(phone, page)
    assert shown() == ("set", "offer", "offer")
    assert ask(phone, "GET", pw.NAME)[:2] == (200, b"AEA1 jarvis-watch.shortcut") and ask(phone, "GET", pc.NAME)[1] == b"AEA1 jarvis-car.shortcut"
    assert ask(phone, "GET", pw.NAME, Tailscale_User_Login=None)[0] == 403
    pw.FILE.unlink()
    assert shown() == ("", "offer", "offer") and "can't do that yet" in phone.handle("Set up my watch")
    assert ask(phone, "GET", pw.NAME)[0] == 404 and ask(phone, "POST", "/api/button", {"watch": True}, **page)[0] == 404


@pytest.mark.parametrize("said", ["Set yourself up on my Apple Watch", "Set up my Apple Watch", "Connect my watch", "Can I talk to you on my watch?", "Put yourself on my watch",
                                  "How do I use you on my Apple Watch?", "Let me talk to you from my wrist", "Pair my Apple Watch with you", "Add Jarvis to my watch"])
def test_ways_of_asking(phone, said):  # noqa: F811
    assert "has to be connected first" in phone.handle(said)


@pytest.mark.parametrize("said", ["Watch me", "Watch this page", "Get my watch", "Put on something to watch", "Set a timer on my watch", "Add the watch to my list", "Find my watch", "What watch should I buy?",
                                  "Connect my headset", "Forget what I said about the watch"])
def test_other_things_are_left_alone(phone, said):  # noqa: F811
    assert phone.watch.handle(said) is None


def test_it_is_only_listed_where_the_shortcut_is(phone):  # noqa: F811
    from jarvis.guide import FEATURES, Guide
    can, brain = next(f for f in FEATURES if f.key == "watch"), SimpleNamespace(phone=phone)
    assert Guide.missing(SimpleNamespace(brain=brain), can) is None
    pw.FILE.unlink()
    assert Guide.missing(SimpleNamespace(brain=brain), can) is not None


# ---------- the shortcut, played as the watch would ----------
def test_the_shortcut_asks_answers_and_ends(jarvis):  # noqa: F811
    p = jarvis.brain.phone
    log = IPhone(p, paste(p, jarvis.key), ["What's 15 percent of 240?"], make_shortcut.build_watch).run()
    assert log[0] == "listens" and "36" in log[1] and len(log) == 2
    log = IPhone(p, paste(p, jarvis.key), ["Shut down my PC", "no"], make_shortcut.build_watch).run()
    assert [x == "listens" for x in log] == [True, False, True, False]


def test_the_shortcut_waits_for_what_takes_long(jarvis, monkeypatch):  # noqa: F811
    p, slow = jarvis.brain.phone, Slow(jarvis.brain.phone)
    monkeypatch.setattr(pc, "PATIENCE", 0.2)
    slow.lines = ("It is at five.",)
    threading.Timer(0.5, slow.go.release).start()
    log = IPhone(p, paste(p, jarvis.key), ["when is padel"], make_shortcut.build_watch).run()
    assert log[0] == "listens" and "One moment" in log[1] and log[-1] == "It is at five." and len(log) == 3


def test_the_shortcut_says_when_it_is_no_longer_let_in(jarvis):  # noqa: F811
    p = jarvis.brain.phone
    old = paste(p, jarvis.key)
    paste(p, jarvis.key)
    assert "set it up again" in IPhone(p, old, ["hello"], make_shortcut.build_watch).run()[1]


def test_the_shortcut_shows_on_the_watch_and_plays_no_sound():
    got = make_shortcut.build_watch()
    does = {a["WFWorkflowActionIdentifier"].rpartition(".")[2] for a in got["WFWorkflowActions"]}
    assert got["WFWorkflowTypes"] == ["Watch"] and "ts.net" not in str(got) and not does & {"playsound", "dictatetext"} and list(results(got))
    assert pw.NAME == "/" + got["WFWorkflowName"].replace(" ", "%20") + ".shortcut" != pc.NAME


def test_he_was_started_again_meanwhile(jarvis):  # noqa: F811
    p = jarvis.brain.phone
    p.answer = lambda *a: pytest.fail("the old words were taken for new ones")
    assert "lost track" in more(p, watch(p, jarvis.key))["say"]
