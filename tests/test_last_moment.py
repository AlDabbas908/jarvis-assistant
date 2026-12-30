"""The few seconds in which a send can still be stopped: nothing goes before they are over, and nothing goes if it was stopped."""
import threading
import time

import numpy as np
import pytest

from jarvis.actions import ActionRunner, Plan
from jarvis.actions.runner import Action
from jarvis.hud import EventBus
from jarvis.last_moment import LastMoment, Leaving, takes_back
from jarvis.main import _frames, listen_for_undo
from jarvis.messages import Contacts, Messages
from tests.test_messages import PHONE, FakeWhatsApp


class Outlook:
    """An email he wrote, waiting to go."""
    has_draft, out_of_sight = False, True

    def __init__(self):
        self.sent = []

    def draft(self, to, subject, body, again=False, *show):
        self.has_draft, self.to, self.subject = True, to, subject
        return f"To {to}. Shall I send it?"

    def addressed(self):
        return {"to": self.to, "subject": self.subject}

    def send_draft(self):
        self.sent.append(self.subject)
        self.has_draft = False
        return "Sent."

    def last_sent(self):
        return None

    def sent_since(self, seconds):
        return False

    def discard_draft(self):
        self.has_draft = False


def ready(seconds=0.4, source="typed", outlook=None):
    r = ActionRunner(None, outlook)
    r.last_moment = LastMoment(seconds)
    r.last_moment.bus, r.last_moment.source = EventBus(), source
    r.last_moment.bus.events = []
    r.last_moment.bus.taps.append(lambda e, d: r.last_moment.bus.events.append((e, d)))
    return r


@pytest.fixture
def whatsapp(tmp_path):
    r = ready()
    wa = FakeWhatsApp()
    (tmp_path / "contacts.md").write_text(f"- Omar: +{PHONE}\n", encoding="utf-8")
    r.messages = Messages(r, Contacts(tmp_path / "contacts.md"), wa, None)
    r.run(Plan(actions=[Action("message", "whatsapp", text="Running late", to="Omar")]))
    assert r.awaiting()
    return r, wa


def answer(r, text="yes, send it"):
    """Say yes on another thread, and wait until the seconds are running. The function it gives waits for what he says."""
    got = []
    t = threading.Thread(target=lambda: got.append(r.answer_pending(text)))
    t.start()
    until = time.time() + 3
    while not r.last_moment.on and t.is_alive() and time.time() < until:
        time.sleep(0.005)
    return lambda: (t.join(5), got[0])[1]


# ---------- what stops it ----------
@pytest.mark.parametrize("said", ["Undo", "undo that", "Wait!", "wait wait wait", "No.", "no no no, don't", "Don't send it", "don't send that", "Stop", "stop it", "Cancel.",
                                  "Hold on", "actually no", "oh no", "cancel the message", "Never mind", "take it back", "please don't send it yet", "stop, stop", "unsend it",
                                  "wait, that's the wrong Omar", "Yes, wait"])
def test_takes_it_back(said):
    assert takes_back(said)


@pytest.mark.parametrize("said", ["Yes", "send it", "thanks", "stop the music", "cancel my alarm", "what's the weather?", "yes please", "play some jazz", "now open Spotify",
                                  "is it raining?", "don't forget to remind me at six"])
def test_is_about_something_else(said):
    assert not takes_back(said)


# ---------- the wait ----------
def test_nothing_goes_before_the_seconds_are_over(whatsapp):
    r, wa = whatsapp
    said = answer(r)
    assert r.last_moment.on and wa.sent == []
    on = dict(r.last_moment.bus.events)["leaving"]
    assert on == {"on": True, "who": "Omar", "words": "Running late", "app": "WhatsApp", "seconds": 0.4, "page": True}
    assert "Omar" in said() and len(wa.sent) == 1
    assert r.last_moment.bus.events[-1] == ("leaving", {"on": False, "undone": False})
    assert not r.last_moment.undo()  # too late, and it says so


def test_undone_it_never_goes_and_send_it_sends_it_after_all(whatsapp):
    r, wa = whatsapp
    said = answer(r)
    assert r.last_moment.undo()
    assert "Nothing was sent" in said()
    time.sleep(0.5)
    assert wa.sent == []
    assert r.answer_pending("yes") is None and wa.sent == []  # a stray yes means something else by now
    assert "Omar" in answer(r, "send it")() and len(wa.sent) == 1


def test_sending_it_again_during_the_wait_hurries_it(whatsapp):
    r, wa = whatsapp
    r.last_moment.seconds = 5
    said, began = answer(r), time.time()
    assert r.last_moment.heard("send it") == "go"
    assert "Omar" in said() and time.time() - began < 2 and len(wa.sent) == 1


def test_a_change_stops_it_and_is_then_made(whatsapp):
    r, wa = whatsapp
    said = answer(r)
    assert r.last_moment.heard("no, make it ten minutes") == "change"
    assert "Nothing was sent" in said()
    assert r.answer_pending("no, make it ten minutes") is None
    assert "Running late" in r.changing and wa.sent == []


def test_a_no_from_elsewhere_during_the_wait_stops_it(whatsapp):
    """A wave, or anything else that answers the question on another thread, mustn't leave it to go all the same."""
    r, wa = whatsapp
    said = answer(r)
    r.answer_pending("cancel")
    assert "Nothing was sent" in said() and wa.sent == []


def test_dropped_from_elsewhere_during_the_wait_it_does_not_go(whatsapp):
    r, wa = whatsapp
    said = answer(r)
    r._drop_pending()
    said()
    assert wa.sent == []


def test_an_email_waits_too_and_is_kept():
    ol = Outlook()
    r = ready(outlook=ol)
    r.run(Plan(actions=[Action("email_draft", to="Omar Haddad <omar@example.com>; Sara", subject="Lab report", text="Here it is.")]))
    said = answer(r)
    assert dict(r.last_moment.bus.events)["leaving"]["who"] == "Omar Haddad and 1 more"
    assert dict(r.last_moment.bus.events)["leaving"]["words"] == "Lab report" and ol.sent == []
    r.last_moment.undo()
    assert "Nothing was sent" in said() and ol.sent == [] and ol.has_draft
    assert answer(r, "send it")() == "Sent." and ol.sent == ["Lab report"]


def test_the_rest_of_the_request_waits_with_it():
    ol = Outlook()
    r = ready(outlook=ol)
    done = []
    r.pc = type("PC", (), {"lock": lambda self: done.append("lock"), "__getattr__": lambda self, n: lambda *a, **k: None})()
    r.run(Plan(actions=[Action("email_draft", to="Omar", subject="Late", text="Hi"), Action("lock_pc")]))
    said = answer(r)
    r.last_moment.undo()
    said()
    assert ol.sent == [] and [a.tool for a in r.still_to_do()] == ["lock_pc"]


# ---------- when there is no wait ----------
@pytest.mark.parametrize("change", [{"seconds": 0}, {"source": "phone"}, {"source": "computer"}, {"source": ""}, {"bus": None}])
def test_no_wait_where_nobody_could_stop_it(change):
    m = LastMoment(5)
    m.bus, m.source = EventBus(), "typed"
    vars(m).update(change)
    began = time.time()
    assert m.hold(Leaving("Omar")) and time.time() - began < 0.5


def test_other_questions_do_not_wait():
    r = ready(seconds=5)
    r._ask("Empty the recycle bin?", lambda: "Done.")
    began = time.time()
    assert r.answer_pending("yes") == "Done." and time.time() - began < 0.5


def test_he_says_whom_it_goes_to_and_leaves_time_after():
    m, said = LastMoment(0.3), []
    m.bus, m.source = EventBus(), "typed"
    m.say = lambda line: (said.append(line), time.sleep(0.3))
    began = time.monotonic()
    assert m.hold(Leaving("Omar")) and said == ["Sending it to Omar."]
    assert time.monotonic() - began >= 0.59


# ---------- by voice ----------
class Mic:
    """Gives silence, and one stretch of talking after `after` frames."""
    noise_floor = 0.0

    def __init__(self, after=2, long=6):
        self.n, self.after, self.long = 0, after, long

    def flush(self):
        pass

    def frames(self):
        while True:
            time.sleep(0.005)
            self.n += 1
            loud = self.after < self.n <= self.after + self.long
            yield np.full(1280, 6000 if loud else 0, dtype=np.int16)


def by_voice(said, **kw):
    m = LastMoment(0.4)
    m.bus, m.source = EventBus(), "voice"
    m.listen, left = listen_for_undo(Mic(**kw), lambda audio: said, m.bus)
    return m.hold(Leaving("Omar")), left, m


def test_said_aloud_it_stops():
    went, left, m = by_voice("Wait, no.")
    assert not went and left == [] and m.bus.mic == {"mode": "off"}


def test_something_else_said_is_kept_for_after():
    went, left, _ = by_voice("What's the weather tomorrow?")
    assert went and len(left) == 1
    frames = _frames(left[0])
    assert all(len(f) == 1280 for f in frames) and frames[-1].dtype == np.int16 and max(abs(f).max() for f in frames) > 5000


def test_a_change_said_aloud_stops_it_and_is_kept():
    went, left, _ = by_voice("No, make it seven.")
    assert not went and len(left) == 1


def test_a_noise_does_not_stop_it():
    assert by_voice("")[0] is True


def test_what_cannot_be_made_out_stops_it():
    m = LastMoment(0.4)
    m.bus, m.source = EventBus(), "voice"
    m.listen, _ = listen_for_undo(Mic(), lambda audio: 1 / 0, m.bus)
    assert not m.hold(Leaving("Omar"))


def test_muted_or_with_music_on_it_only_waits():
    m = LastMoment(0.2)
    m.bus, m.source = EventBus(), "voice"
    m.listen, _ = listen_for_undo(Mic(), lambda audio: "wait", m.bus, noisy=lambda: True)
    assert m.hold(Leaving("Omar"))


# ---------- where it meets sending later (later.py) and the ways of saying no (yes_no.py) ----------
@pytest.mark.parametrize("said", ["Actually, send it at 6", "wait, send it at six", "send it tomorrow at 9", "send it later", "send it to Sarah instead"])
def test_another_time_or_person_during_the_wait_stops_it_and_is_then_done(whatsapp, said):
    r, wa = whatsapp
    done = answer(r)
    assert r.last_moment.heard(said) == "change"
    assert "Nothing was sent" in done() and not wa.sent and r.awaiting()


@pytest.mark.parametrize("said", ["leave it", "later", "I'll send it later", "scrap it", "not now", "hang on"])
def test_every_way_of_saying_no_stops_it(whatsapp, said):
    r, wa = whatsapp
    done = answer(r)
    assert r.last_moment.heard(said) == "undo"
    assert "Nothing was sent" in done() and not wa.sent


@pytest.mark.parametrize("answer_from", ["phone A", "phone B", "unsure", "linked", "schedule"])
def test_an_outlook_yes_belongs_to_the_device_that_asked(answer_from):
    ol = Outlook()
    r = ready(seconds=0, outlook=ol)
    r.message_turn = lambda: ("phone A", time.monotonic())
    r.run(Plan(actions=[Action("email_draft", to="Luma", subject="Notes", text="At six")]))
    r.message_turn = lambda: (answer_from, time.monotonic())
    r.answer_pending("yes")
    assert ol.sent == (["Notes"] if answer_from == "phone A" else [])
    assert ol.has_draft == (answer_from != "phone A")
