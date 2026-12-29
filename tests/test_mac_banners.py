"""His notifications on a Mac (mac/banners.py). Jarvis.app, macOS and the models are stand-ins. The HTTP server is real."""
import json
import re
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta
from types import SimpleNamespace as NS

import pytest

from jarvis import main, quick_ask
from jarvis.config import load_config
from jarvis.conversation import unkept
from jarvis.hud import Hud
from jarvis.mac import banners
from jarvis.quick_ask import Front
from jarvis.reminders import Reminder, Reminders


def send(h, **data):
    req = urllib.request.Request(h.url + "api/banner", json.dumps(data).encode(), headers={"X-Jarvis-App": h.window.app_key})
    try:
        with urllib.request.urlopen(req, timeout=5) as r:
            return r.status, json.load(r)
    except urllib.error.HTTPError as e:
        return e.code, {}


@pytest.fixture
def mac(monkeypatch):
    h = Hud(load_config(), port=0)
    monkeypatch.setattr("jarvis.hud.bar.locked", lambda: False)
    monkeypatch.setattr(banners, "current", None)
    h.window.app, h.window.covered, h.window.in_front = lambda: None, lambda: False, lambda: False
    h.quick.available, h.quick.front = True, lambda b: Front()
    h.start(open_window=False)
    h.brain = NS(guard=NS(guarding=False), remote=None, actions=NS(pending=None), reminders=Reminders(user="sir"),
                 screen_share=NS(on=False, _is_open=lambda text, asked, details, spoken: "mark" not in text))
    h.can_mute = {"voice": True, "mic": True}
    h.banners = banners.make_banners(h, h.brain)
    h.banners.available, h.bar.listening = True, 1
    h.banners.plain = lambda *a: h.plainly.append(a)
    h.plainly = []
    h.brain.reminders.put_off = h.banners.put_off
    yield h
    h.stop()


def up(h):
    return h.banners.scene().get("banners", [])


def rings(h, what="call mum", kind="reminder"):
    r = Reminder(datetime.now().isoformat(), kind, what)
    h.banners.said(h.brain.reminders.announcement(r), **({kind: True} if kind != "alarm" else {"alarm": True}))
    return r


def asks(h, question="Shall I send it?"):
    h.brain.actions.pending = NS(question=question, detail="To Adam: hello", expires=time.time() + 100, parked=False)
    return h.brain.actions.pending


def test_a_reminder_can_be_put_off_or_done(mac):
    rings(mac)
    (b,) = up(mac)
    assert b["kind"] == "reminder" and b["title"] == "Reminder" and "call mum" in b["body"]
    assert send(mac, do="shown", id=b["id"])[0] == 200 and not up(mac)  # once
    assert send(mac, do="snooze", id=b["id"])[0] == 200
    (again,) = mac.brain.reminders.items
    assert again.what == "call mum" and timedelta(minutes=9) < again.at - datetime.now() <= timedelta(minutes=10)
    assert b["id"] in mac.banners.scene()["gone"] and send(mac, do="snooze", id=b["id"])[0] == 409 and len(mac.brain.reminders.items) == 1
    mac.brain.reminders.items.clear()
    touched = []
    mac.banners.touched = lambda: touched.append(1)
    rings(mac, "take the washing out")
    assert send(mac, do="done", id=up(mac)[0]["id"])[0] == 200 and touched and not mac.brain.reminders.items and not up(mac)


def test_snoozed_by_voice_it_goes_from_the_screen(mac):
    rings(mac, "", "timer")
    b = up(mac)[0]
    assert b["title"] == "Timer"
    assert "more" in mac.brain.reminders.handle("snooze")
    assert not up(mac) and b["id"] in mac.banners.scene()["gone"]


def test_one_that_repeats_cannot_be_put_off(mac):
    mac.banners.said("A reminder, sir: water the plants.", reminder=True)
    (b,) = up(mac)
    assert b["kind"] == "repeat" and send(mac, do="snooze", id=b["id"])[0] == 409 and send(mac, do="done", id=b["id"])[0] == 200


def test_what_others_wrote_stays_off_it(mac):
    mac.banners.said("Mum wrote to you: " + unkept("the code for the gate is 4417") + " Shall I answer?")
    mac.banners.said(unkept("The parcel for Adam is at the door."))
    mac.banners.said("Your chemistry mark is in: 6.", short="A teacher has marked something.")
    seen = [b["body"] for b in up(mac)]
    assert seen == ["Mum wrote to you.", banners.WITHOUT, "A teacher has marked something."]
    mac.cfg.raw["mac_notifications"] = {"words": True}
    mac.banners.said("Dad wrote to you: " + unkept("see you at six"))
    assert up(mac)[-1]["body"] == "Dad wrote to you: see you at six"


def test_the_same_twice_is_shown_once(mac):
    mac.banners.said("The drive is nearly full.")
    mac.banners.said("The drive is nearly full.")
    assert len(up(mac)) == 1


def test_which_answers_are_worth_one(mac):
    long = "Enzymes are proteins. " * 20
    entry = lambda text, **more: {"text": "what are enzymes", "reply": text, "reply_s": 2, **more}  # noqa: E731
    mac.banners.answered(entry("Proteins."), "voice")
    mac.banners.answered(entry(long), "phone")
    mac.window.in_front = lambda: True
    mac.banners.answered(entry(long), "voice")
    assert not up(mac)
    mac.window.in_front = lambda: False
    mac.banners.answered(entry("Proteins.", reply_s=60), "voice")
    assert [b["body"] for b in up(mac)] == ["Proteins."]
    mac.banners.answered(entry("Your last mark was a 6. " * 20), "voice")  # the last one only
    assert [(b["kind"], b["body"]) for b in up(mac)] == [("answer", banners.ANSWER)]
    mac.bus.muted["voice"] = True
    mac.banners.answered(entry("Short."), "voice")
    assert up(mac)[0]["body"] == "Short."


def test_show_opens_that_answer(mac):
    mac.bus.publish("reply", text="x")
    mac.banners._number = 5
    mac.banners.answered({"text": "q", "reply": "word " * 100}, "voice")
    b = up(mac)[0]
    assert len(b["body"]) <= banners.MOST_WORDS + 1
    assert send(mac, do="show", id=b["id"]) == (200, {"ok": True, "answer": 5}) and mac.stage.focus == "log"


def test_a_yes_is_never_given_on_one(mac):
    p = asks(mac)
    mac.banners.answered({"text": "tell Adam hello", "reply": "word " * 100}, "voice")
    (b,) = up(mac)
    assert b["kind"] == "question" and "Adam" not in b["body"] and "send" not in b["body"].lower()
    assert send(mac, do="reply", id=b["id"], text="yes")[0] == 409 and mac.requests.empty()
    # Show opens the box with all of it, where Yes answers that question and no other.
    assert send(mac, do="show", id=b["id"])[0] == 200 and mac.quick.opened == 1
    box = "a" * 32
    got, _ = mac.quick.post({"do": "prepare", "box": box})
    assert got["pending"]["question"] == p.question and got["pending"]["detail"] == p.detail
    assert "pending" not in mac.quick.post({"do": "prepare", "box": "b" * 32})[0]
    assert mac.quick.post({"do": "ask", "box": box, "id": "c" * 32, "text": "yes", "answer": got["pending"]["quick"]})[1] == 200
    assert mac.requests.get_nowait().question is p


def test_a_question_that_is_over_goes_from_the_screen(mac):
    asks(mac)
    mac.banners.finished("Shall I tidy them?")
    b = up(mac)[0]
    mac.brain.actions.pending = None
    assert not up(mac) and b["id"] in mac.banners.scene()["gone"] and send(mac, do="show", id=b["id"])[0] == 409


def test_a_reply_under_a_reminder_never_answers_a_question(mac):
    rings(mac)
    b = up(mac)[0]
    asks(mac)
    assert send(mac, do="reply", id=b["id"], text="yes")[0] == 200
    assert mac.requests.empty() and mac.quick.opened == 1  # the box opens with the question instead
    assert "first" in mac.quick.post({"do": "prepare", "box": "a" * 32})[0]["notice"]


def test_a_reply_is_a_request_and_its_answer_comes_back(mac):
    mac.banners.said("The drive is nearly full.")
    assert send(mac, do="reply", id=up(mac)[0]["id"], text="what is on it?")[0] == 200
    req = mac.requests.get_nowait()
    assert req.text == "what is on it?" and req.source == "quick" and not req.speak and not req.question and not up(mac)
    with req.here():
        mac.banners.answered({"text": req.text, "reply": "Mostly films."}, "quick")
        mac.bus.publish("quick_done")
    assert [b["body"] for b in up(mac)] == ["Mostly films."]
    mac.banners.said("The fan is loud.")
    send(mac, do="reply", id=up(mac)[-1]["id"], text="stop")
    with mac.requests.get_nowait().here():
        mac.bus.publish("quick_done")
    assert [b["body"] for b in up(mac)] == ["Done."]


def test_off_and_only_reminders_by_voice(mac):
    raw = mac.cfg.raw
    def change(key, value):
        raw.setdefault("mac_notifications", {})[key.split(".")[1]] = value
        return "Done."
    choice = banners.Choice()
    say = lambda t: choice.handle(t, change, mac.banners.may)  # noqa: E731
    raw["mac_notifications"] = {}
    assert say("only for reminders") is None  # it could be about anything
    assert say("stop sending me notifications on my mac") and mac.banners.mode() == "off"
    rings(mac)
    assert not up(mac)
    assert say("only for reminders") and mac.banners.mode() == "reminders"
    mac.banners.said("The drive is nearly full.")
    assert not up(mac)
    rings(mac)
    assert len(up(mac)) == 1
    mac.banners.may = "no"
    assert "System Settings" in say("send me notifications on my mac") and mac.banners.mode() == "all"
    assert say("put the words in my mac notifications") and mac.banners.words()
    assert say("keep the words out of my mac notifications") and not mac.banners.words()
    for t in ("turn off notifications", "stop sending notifications to my phone", "show me my notifications"):  # the computer's own, or the phone's
        assert say(t) is None


def test_nothing_while_the_screen_is_shared_locked_or_guarded(mac):
    rings(mac)
    mac.bus.muted.setdefault("mic", False)
    assert mac.bar.scene()["banners"]
    mac.bus.share = True
    assert "banners" not in mac.bar.scene() and mac.bar.scene()["state"] == "Private"
    mac.bus.share = False
    b = mac.bar.scene()["banners"][0]
    mac.brain.guard.guarding = True
    assert "banners" not in mac.bar.scene() and send(mac, do="done", id=b["id"])[0] == 409
    mac.brain.guard.guarding = False
    mac.banners.clock = lambda: time.time() + banners.FRESH + 1
    assert not up(mac)  # too old to be news


def test_without_leave_they_come_plainly_and_a_no_is_a_no(mac):
    rings(mac)
    assert send(mac, do="may", **{"is": "no"})[0] == 200 and not mac.plainly
    assert send(mac, do="may", **{"is": "never"})[0] == 200
    mac.banners.said("The drive is nearly full.")
    until = time.time() + 5
    while len(mac.plainly) < 2 and time.time() < until:
        time.sleep(0.01)
    assert sorted(t for t, _ in mac.plainly) == ["Jarvis", "Reminder"] and not up(mac)
    assert send(mac, do="may", **{"is": "maybe"})[0] == 409


def test_a_reminder_does_not_wait_for_the_answer_to_macos(mac):
    mac.banners.said("The drive is nearly full.")
    rings(mac)
    send(mac, do="may", **{"is": "asking"})
    assert len(up(mac)) == 2 and not mac.plainly  # they may be about to press Allow
    mac.banners.clock = lambda: time.time() + banners.UNANSWERED
    assert [b["kind"] for b in up(mac)] == ["news"]  # not a second time once they have
    until = time.time() + 5
    while not mac.plainly and time.time() < until:
        time.sleep(0.01)
    assert [t for t, _ in mac.plainly] == ["Reminder"]


def test_a_question_closed_with_the_app_is_told_once(mac):
    send(mac, do="may", **{"is": "lost"})
    until = time.time() + 5
    while not mac.plainly and time.time() < until:
        time.sleep(0.01)
    assert mac.plainly == [("Jarvis", banners.LOST)] and mac.banners.may == "never"
    send(mac, do="may", **{"is": "yes"})  # allowed in System Settings since
    rings(mac)
    assert [b["kind"] for b in up(mac)] == ["reminder"] and len(mac.plainly) == 1


def test_told_through_the_announcer_and_not_when_the_phone_has_it(mac, monkeypatch):
    monkeypatch.setattr(main, "_gone", lambda brain: False)
    said, sent = [], []
    phone = NS(alerts=NS(takes=lambda: False, ready=lambda: True, send=lambda *a: sent.append(a) or True, left=lambda: False))
    brain = NS(phone=phone, show_off=None, lessons=None, between=None, screen_share=None, gaming=None, stage=None, history=[], settings=NS(hud=mac),
               log=NS(write=lambda *a, **k: None), actions=None, moods=None)
    monkeypatch.setattr(main, "_as_usual", lambda b: quick_ask.nullcontext())
    announce = main.announcer(brain, NS(say=lambda t, **k: said.append(t), last_interrupted=False), mac.bus)
    announce("The post is here.")
    assert [b["body"] for b in up(mac)] == ["The post is here."] and said
    announce("Something about this Mac.", here=True)
    phone.alerts.takes = lambda: True
    announce("Your lesson is in ten minutes.")
    assert len(up(mac)) == 1 and sent


def test_watching_is_said_by_him_or_plainly(mac, monkeypatch):
    plain = []
    monkeypatch.setattr(banners, "osa", lambda script, *a: plain.append(a))
    banners.tell("Jarvis is watching what you do", "Say done.")
    assert up(mac)[0]["title"] == "Jarvis is watching what you do" and not plain
    mac.bar.listening = 0
    banners.tell("Jarvis is watching what you do", "Say done.")
    assert plain == [("Jarvis is watching what you do", "Say done.")]


def test_the_app_has_a_button_for_everything_it_posts():
    from jarvis.app_icon import ROOT, SWIFT

    swift = (ROOT / SWIFT).read_text(encoding="utf-8")
    kinds = dict(re.findall(r'\("(\w+)", \[([\w, ]+)\]\)', swift[swift.index("func notes()"):swift.index("func putUp")]))
    assert {k: v.split(", ") for k, v in kinds.items()} == {"reminder": ["done", "snooze", "reply"], "repeat": ["done", "reply"], "answer": ["show", "reply"], "question": ["show"], "news": ["reply"]}
    assert swift.count("options: [.authenticationRequired]") == 2 and '"Yes"' not in swift
