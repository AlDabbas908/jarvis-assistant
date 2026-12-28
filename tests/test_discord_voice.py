"""The line into a Discord call (discord_voice.py), with the real discord.py and davey against a Discord of our own."""
import sys
import threading
import time
from pathlib import Path

import numpy as np
import pytest

pytest.importorskip("discord")
pytest.importorskip("davey")
sys.path.insert(0, str(Path(__file__).parent / "stand_ins"))
from discord_server import BOT, CHANNEL, FRIEND, KEY, LATER, OWNER, Discord, tone

from jarvis import discord_voice as dv


def opus(sound, rate=24000) -> list[bytes]:
    m = dv.Mouth(rate)
    m.add(sound)
    m.end()
    return list(iter(m.read, b""))


def pitch(sound, rate) -> float:
    return float(np.argmax(np.abs(np.fft.rfft(sound))) * rate / len(sound))


def gather(line, seconds, talk=None) -> dict:
    """What is heard for so long, or from the start of `talk` (a thread) until so long after its end."""
    out, until = {}, time.time() + seconds
    if talk:
        talk.start()
    while time.time() < until:
        until = time.time() + seconds if talk and talk.is_alive() else until
        for who, frame in line.ears.frames():
            out.setdefault(who, []).append(frame)
        time.sleep(0.04)
    return {who: np.concatenate(f) for who, f in out.items()}


@pytest.fixture
def server(monkeypatch):
    made = []

    def make(**how):
        made.append(Discord(monkeypatch, **how))
        return made[-1]
    yield make
    for d in made:
        d.close()


@pytest.fixture
def joined(server):
    lines = []

    def join(heed=lambda who: True, **how):
        d, line = server(**how), dv.Line(KEY, heed)
        lines.append(line)
        line.open()
        assert d.ready.wait(5)
        return d, line
    yield join
    for line in lines:
        line.close()


def test_the_key_says_whose_bot_it_is_and_where_to_let_it_in(server):
    server()
    app = dv.look_up(KEY)
    assert (app.name, app.owner, app.servers) == ("Jarvis", OWNER, 1)
    assert f"client_id={BOT}" in app.invite and "scope=bot" in app.invite and f"permissions={1 << 10 | 1 << 20 | 1 << 21}" in app.invite


def test_a_wrong_key(server):
    server()
    with pytest.raises(dv.DiscordError) as e:
        dv.look_up(KEY[:-1] + "y")
    assert e.value.kind == "key" and KEY[:20] not in str(e.value)


@pytest.mark.parametrize("encrypted", [True, False])
def test_a_friend_is_heard_and_hears_him(joined, encrypted):
    d, line = joined(encrypted=encrypted)
    assert d.offered == 1  # he can do end-to-end encryption, which Discord insists on
    assert d.identified["intents"] == 1 | 1 << 7  # servers and who is in which channel. Never what anyone writes
    assert line.place == "Lounge" and line.owner == OWNER
    assert {(p.id, p.owner, p.hears) for p in line.people()} == {(OWNER, True, True), (FRIEND, False, True)}
    got = gather(line, 0.7, threading.Thread(target=d.talks, args=(opus(tone(440, 1)),)))
    assert line.ears.talking(3)
    assert set(got) == {FRIEND} and line.ears.lost == 0
    assert abs(pitch(got[FRIEND][4000:14000], 16000) - 440) < 5 and np.sqrt(np.mean(got[FRIEND][4000:14000].astype(float) ** 2)) > 8000
    assert not got[FRIEND][-4000:].any()  # silence once they have stopped
    assert line.say([tone(600, 0.6), tone(600, 0.6)], 24000)
    ears = dv._Voice()
    for i, p in enumerate(d.heard):
        ears.add(i, p, 0.0)
    sound = np.concatenate([ears.take(9) for _ in range(12)])
    assert abs(pitch(sound[4000:14000], 16000) - 600) < 5


def test_greeting_waits_for_voice_protection_and_a_gap_stops_speech(server, monkeypatch):
    from discord.voice_state import VoiceConnectionState

    original = VoiceConnectionState.can_encrypt
    checks = []

    def ready(state):
        checks.append(True)
        return len(checks) > 2 and original.__get__(state)

    monkeypatch.setattr(VoiceConnectionState, "can_encrypt", property(ready))
    d, line = server(), dv.Line(KEY)
    try:
        line.open()
        assert len(checks) > 2
        monkeypatch.setattr(VoiceConnectionState, "can_encrypt", property(lambda state: False))
        assert not line.say([tone(600, 0.1)], 24000)
        assert not d.heard
    finally:
        line.close()


def test_the_keys_change_when_someone_comes(joined):
    d, line = joined()
    d.one_more()
    for who, hertz in ((FRIEND, 440), (LATER, 700)):
        got = gather(line, 0.6, threading.Thread(target=d.talks, args=(opus(tone(hertz, 0.8)), who)))
        assert abs(pitch(got[who][3000:11000], 16000) - hertz) < 5
    assert len(line.people()) == 3
    n = len(d.heard)
    assert line.say([tone(600, 0.3)], 24000) and len(d.heard) > n + 10


def test_who_is_not_heeded_is_not_even_unlocked(joined, monkeypatch):
    d, line = joined(heed=lambda who: False)
    monkeypatch.setattr(line.ears, "_unlock", lambda *a: pytest.fail("listened to someone who hasn't been told"))
    d.talks(opus(tone(440, 0.3)))
    assert line.ears.talking(1) and line.ears.frames() == [] and line.ears.lost == 0


def test_sound_nobody_locked_is_not_taken_in_an_encrypted_call(joined):
    d, line = joined()
    d.talks(opus(tone(440, 0.3)), locked=False)
    assert line.ears.got == 0 and line.ears.lost > 5
    assert line.ears.talking(1)  # it may still come out of the speakers here


def test_someone_nobody_has_named_yet_is_talking_all_the_same(joined):
    d, line = joined()
    d.talks(opus(tone(440, 0.2)), known=False)
    assert line.ears.talking(1) and line.ears.frames() == []


def test_the_user_is_told_from_the_others(joined):
    """After a click on him the microphone here takes the user, and nobody else in the call."""
    d, line = joined()
    d.talks(opus(tone(440, 0.2)), who=OWNER)
    assert line.ears.talking(1) and not line.ears.others(1)
    d.talks(opus(tone(440, 0.2)), who=FRIEND)
    assert line.ears.others(1)


def test_muted_by_the_server(joined):
    d, line = joined()
    assert line.heard()
    d.moves(BOT, mute=True)
    time.sleep(0.2)
    assert not line.heard() and not line.say([tone(600, 0.3)], 24000)


def test_who_comes_goes_and_deafens(joined):
    d, line = joined()
    d.moves(FRIEND, self_deaf=True)
    time.sleep(0.2)
    assert {p.id: p.hears for p in line.people()} == {OWNER: True, FRIEND: False}
    d.moves(OWNER, None)
    time.sleep(0.2)
    assert [p.id for p in line.people()] == [FRIEND]


def test_he_is_cut_off_and_leaves(joined):
    d, line = joined()
    began = time.time()
    assert not line.say([tone(600, 5)], 24000, stop=lambda: time.time() - began > 0.4)
    assert time.time() - began < 1.5 and d.in_call
    line.close()
    time.sleep(0.2)
    assert not d.in_call and not line.there()


def test_put_out_by_someone_else(joined):
    d, line = joined()
    d.moves(BOT, None)
    until = time.time() + 5
    while line.there() and time.time() < until:
        time.sleep(0.05)
    assert not line.there()


def test_a_whole_call(server):
    """All of him but speech recognition and the model: he comes, says that he listens, is asked something, answers, and is sent off."""
    import types

    from jarvis.discord_call import DiscordCall

    d = server()
    call = DiscordCall({}, lambda prompt, on_text: on_text("It is Paris."), types.SimpleNamespace(read=lambda: "bot:" + KEY))
    said, words = [], iter(["Hey Jarvis, what's the capital of France?", "Jarvis, leave the call."])
    call.hear = lambda sound: next(words)
    call.voice = types.SimpleNamespace(_made=lambda s, pace: said.append(str(s)) or tone(600, 0.1), sample_rate=24000, arabic=None)

    def until(what):
        end = time.time() + 8
        while not what() and time.time() < end:
            time.sleep(0.02)
        assert what()
    call.handle("join my Discord call")
    until(lambda: call.on and call._heeded(FRIEND))
    assert "listening for my name" in " ".join(said)
    d.talks(opus(tone(440, 0.8)))
    until(lambda: "It is Paris." in said and not call.speaking)
    assert len(d.heard) > 20
    d.talks(opus(tone(440, 0.8)))
    until(lambda: not call.on and not d.in_call)
    assert "Goodbye, everyone." in said


@pytest.mark.parametrize("how, kind", [({"owner_there": False}, "where"), ({"may": 1 << 10}, "refused"), ({"guilds": False}, "server")])
def test_why_he_cannot_come(server, how, kind):
    d, line = server(**how), dv.Line(KEY)
    with pytest.raises(dv.DiscordError) as e:
        line.open()
    assert e.value.kind == kind and not d.in_call and not line.there()
