"""What he says or asks by himself: parcels, prices, messages, habits, the week and repeating jobs wait for the same bad moments, and for one another."""
import time
import types

import pytest
from together import everything

from jarvis import headsup
from jarvis import main as jmain


def watched(tmp_path, monkeypatch):
    """({what: whether it may speak up now}, brain, bus), wired as main.py does it, with the user at the computer."""
    brain, _ = everything(tmp_path, monkeypatch)
    bus = types.SimpleNamespace(state="idle", muted={"voice": False}, publish=lambda *a, **k: None)
    monkeypatch.setattr(headsup, "idle_seconds", lambda: 0.0)
    monkeypatch.setattr(jmain, "_to_phone", lambda brain: False)
    monkeypatch.setattr(jmain, "_last_request", [time.time() - 200])
    monkeypatch.setattr(jmain, "_last_phone", [0.0])
    brain.history.append(("hello", "Good evening, sir."))
    mail, chats = brain.actions.mail_alerts, brain.actions.messages.chats.alerts
    for it in (brain.orders, brain.pages, brain.habits, brain.repeats, mail, chats):
        monkeypatch.setattr(it, "run", lambda *a: None)
    announce, speaker = (lambda *a, **k: True), types.SimpleNamespace(last_interrupted=False)
    jmain._watch_messages(brain, speaker, bus, announce)
    jmain._watch_orders(brain, bus, announce)
    jmain._watch_pages(brain, speaker, bus, announce)
    jmain._run_repeats(brain, speaker, bus, announce)
    jmain._spot_habits(brain, speaker, bus, announce)
    from jarvis import mic_watch
    made = []
    monkeypatch.setattr(mic_watch.MicWatch, "run", lambda self, stop: made.append(self))
    jmain._watch_mic(types.SimpleNamespace(heard_anything=True, silent_for=lambda: 0.0, silences=0), brain, bus, announce)
    for _ in range(100):
        if made:
            break
        time.sleep(0.01)
    return lambda: {"the microphone": made[0].may(), "parcels": not brain.orders.quiet(), "prices": not brain.pages.quiet(), "emails": not mail.quiet(), "WhatsApp": not chats.quiet(),
                    "habits": brain.habits.free(), "jobs": brain.repeats.free(), "the week": jmain._free(brain, bus)}, brain, bus


def test_when_nothing_is_going_on_all_may(tmp_path, monkeypatch):
    may, _, _ = watched(tmp_path, monkeypatch)
    assert all(may().values()), may()


def test_a_welcome_pauses_only_those_that_can_be_in_it(tmp_path, monkeypatch):
    may, brain, _ = watched(tmp_path, monkeypatch)
    monkeypatch.setattr(brain.welcome_back, "holds", lambda: True)
    assert {name for name, free in may().items() if not free} == {"WhatsApp", "emails"}


def lesson(brain, bus):
    brain.lessons.handle("take notes on this lesson")
    brain.lessons.begin()


def sunrise(brain, bus):
    brain.wake_up.on = True


def debate(brain, bus):
    brain.debate.turns, brain.debate._last = [("Zoos are cruel", "Then who would save the oryx?")], time.time()


def question(brain, bus):
    brain.history.append(("(a habit of the user's he noticed)", "You open Spotify at five most days. Shall I do that by myself?"))
    jmain._last_request[0] = time.time()


def note(brain, bus):
    brain.instant("take a note")


def typing(brain, bus):
    brain.dictation.on = True


def speaking(brain, bus):
    bus.state = "speaking"


def starting(brain, bus):
    bus.state = "booting"


def email(brain, bus):
    brain.instant("message Abbas on WhatsApp that I'm late")
    brain.answer("message Abbas on WhatsApp that I'm late", brain.local_route("message Abbas on WhatsApp that I'm late"))
    assert brain.actions.awaiting()


@pytest.mark.parametrize("going_on", [lesson, sunrise, debate, question, note, typing, speaking, starting, email])
def test_none_of_them_break_in(tmp_path, monkeypatch, going_on, request):
    may, brain, bus = watched(tmp_path, monkeypatch)
    if going_on is lesson:
        request.addfinalizer(brain.lessons.close)  # don't leave the simulated lesson timing out in a later test
    going_on(brain, bus)
    assert not any(may().values()), may()


def test_and_not_while_he_deals_with_a_request(tmp_path, monkeypatch):
    may, _, _ = watched(tmp_path, monkeypatch)
    with jmain._busy:
        assert not any(may().values())
