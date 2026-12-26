"""Room ears (room_ears.py) with stand-ins for the two models: what is said to him, when he speaks up and when he keeps quiet."""
import json
import types

import numpy as np
import pytest

from jarvis import room_ears as r
from jarvis.room_ears import Listener, RoomEars, understand

BOTH = {"bell", "name"}


@pytest.mark.parametrize("said, want", [
    ("Tell me if the doorbell rings", ("on", {"bell"})), ("Hey Jarvis, can you listen out for the door please", ("on", {"bell"})), ("Let me know if someone's at the door", ("on", {"bell"})),
    ("Tell me when the doorbell goes off while I have my headphones on", ("on", {"bell"})), ("While I'm gaming, tell me if the doorbell rings", ("on", {"bell"})), ("Tell me if there's someone at the door", ("on", {"bell"})),
    ("Listen out for my name", ("on", {"name"})), ("Tell me if someone calls my name", ("on", {"name"})), ("Let me know if my mum calls me", ("on", {"name"})), ("Tell me if anyone is calling me", ("on", {"name"})),
    ("Tell me if the doorbell rings or someone calls my name", ("on", BOTH)), ("Listen for my name and the doorbell", ("on", BOTH)), ("Turn on room ears", ("on", BOTH)), ("Listen to the room", ("on", BOTH)),
    ("Stop listening for the doorbell", ("off", {"bell"})), ("Stop listening for my name", ("off", {"name"})), ("Stop listening to the room", ("off", BOTH)), ("Room ears off", ("off", BOTH)),
    ("Stop telling me when the doorbell rings", ("off", {"bell"})), ("Are you listening for the doorbell?", ("status", {"bell"})), ("Did the doorbell ring?", ("did", {"bell"})), ("Did someone call my name?", ("did", {"name"})),
    ("Learn my doorbell", ("learn", None)), ("This is what my doorbell sounds like", ("learn", None)), ("Can you hear my doorbell?", ("status", {"bell"})), ("Tell me if you hear the doorbell", ("on", {"bell"})), ("Dont listen for the doorbell", ("off", {"bell"})), ("Forget my doorbell", ("forget", None)),
    ("That wasn't the doorbell", ("wrong", None)), ("There's no one at the door", ("wrong", None)), ("Listen for the name Moe", ("also", "moe")), ("Stop listening for the name Moe", ("not also", "moe"))])
def test_what_is_asked(said, want):
    assert understand(said) == want


@pytest.mark.parametrize("said", [
    "Call my mum", "What's my name?", "Close the door in the game", "Tell me if Omar replies", "Play Doorbell by Tyler", "Listen to me", "Stop listening", "Listen to some music", "Tell me a story",
    "What is a doorbell?", "Remind me to fix the doorbell", "Tell me if it rains", "Turn on game mode", "Did Omar call me?", "How do I install a doorbell?", "Stop", "Never mind", "Is the door locked?", "Tell me when someone calls", "Let me know if my mum calls", "Listen people", "Listen for the name of this song"])
def test_what_is_about_something_else(said):
    assert understand(said) is None


def test_a_long_remark_takes_no_time():
    import time

    at = time.perf_counter()
    for start in ("tell me if ", "listen for ", "while i'm "):
        understand(start + "someone calls " * 11)
        understand(start + "the doorbell and " * 7)
    assert time.perf_counter() - at < 1


# ---------- the loop, with made-up sound ----------
QUIET, SOUND = np.full(1280, 20, np.int16), np.full(1280, 3000, np.int16)


def look(n: int, talk: float = -1.0) -> np.ndarray:
    v = np.random.default_rng(n).standard_normal(527).astype(np.float32)
    v[0] = talk
    return v


class Bell:
    """Sound that has a 7 in it is a bell."""
    def __init__(self):
        self.looks, self.sort = 0, look(1)

    def look(self, audio):
        self.looks += 1
        return self.sort

    def sure(self, v):
        return 0.9 if v is BELL else 0.0


BELL = look(7)


class Spotter:
    def __init__(self):
        self.seen, self.resets, self.at = 0, 0, None

    def reset(self):
        self.resets += 1

    def predict(self, frame):
        self.seen += 1
        return {"name": float(self.seen == self.at)}


def listener(told, **k):
    return Listener(k.pop("bell", None), k.pop("spotter", None), lambda: 100.0, lambda what, v: told.append(what), **k)


def test_a_quiet_room_costs_nothing():
    bell, spotter = Bell(), Spotter()
    l = listener([], bell=bell, spotter=spotter)
    for _ in range(100):
        l.hear(QUIET)
    assert bell.looks == spotter.seen == 0


def test_a_bell_is_told_once_two_looks_agree():
    bell, told = Bell(), []
    l = listener(told, bell=bell)
    bell.sort = BELL
    for _ in range(r.STEP):
        l.hear(SOUND)
    assert told == []
    for _ in range(r.STEP):
        l.hear(SOUND)
    assert told == ["bell"]


def test_one_look_alone_is_not_enough():
    bell, told = Bell(), []
    l = listener(told, bell=bell)
    for n in range(20):
        bell.sort = BELL if n % 5 == 0 else look(2)
        for _ in range(r.STEP):
            l.hear(SOUND)
    assert told == []


def test_the_name_is_listened_for_from_a_little_before_it():
    spotter, told = Spotter(), []
    l = listener(told, spotter=spotter)
    for _ in range(20):
        l.hear(QUIET)
    spotter.at = r.LEAD + 3
    for _ in range(10):
        l.hear(SOUND)
    assert told == ["name"] and spotter.resets == 1


def test_a_computer_that_cannot_keep_up_leaves_sound_out():
    l = listener([])
    for _ in range(1000):
        l.tap(QUIET)
    assert l._q.qsize() <= 8 * r.FRAMES + 1


# ---------- the whole of it ----------
class Mic:
    noise_floor, room = 100.0, None


@pytest.fixture
def ears(tmp_path):
    e = RoomEars(names=["Mohammed"], file=tmp_path / "ears.json", bell=lambda f: Bell(), spotter=lambda n, f: Spotter(), clock=lambda: e.t, now=lambda: 1_800_000_000 + e.t)
    e.t, e.said, e.shown = 1000.0, [], []
    e.tell, e.changed = e.said.append, lambda **what: e.shown.append(what)
    e._threads = []
    e.listen_to(Mic())
    yield e
    e.close()


def wait(until):
    import time

    for _ in range(200):
        if until():
            return True
        time.sleep(0.01)
    return False


def test_off_until_asked_and_kept_after_that(ears, tmp_path):
    assert not ears.on and ears._listener is None and not ears.file.exists()
    said = ears.handle("Tell me if the doorbell rings or someone calls my name")
    assert said.startswith("I'm listening for the doorbell and your name, sir") and "learn my doorbell" in said
    assert wait(lambda: ears._listener) and ears.shown[-1] == {"on": True, "text": "Room ears on"}
    again = RoomEars(names=["Mohammed"], file=ears.file, bell=lambda f: Bell(), spotter=lambda n, f: Spotter())
    assert again.wants == BOTH
    assert ears.handle("Stop listening for my name") == "I've stopped listening for your name, sir. I still listen for the doorbell."
    ears.handle("Stop listening to the room")
    assert not ears.on and ears._listener is None and not ears.shown[-1]["on"] and json.loads(ears.file.read_text())["listens_for"] == []


def test_only_the_user_at_the_computer_starts_it(ears):
    for how in ({"away": True}, {"sure": False}):
        for said in ("Listen to the room", "Learn my doorbell", "Listen for the name Moe"):
            assert "only start listening" in ears.handle(said, **how)
    assert not ears.on and not ears._waiting()
    ears.handle("Listen to the room")
    assert "stopped" in ears.handle("Stop listening to the room", away=True)  # anyone may stop it


def test_what_he_says(ears):
    ears.turn_on()
    ears._told("bell", BELL)
    assert wait(lambda: ears.said == ["The doorbell just rang, sir."])
    ears._told("bell", BELL)  # still ringing
    ears.t += 30
    ears._told("bell", BELL)
    assert wait(lambda: ears.said[1:] == ["The doorbell again, sir."])
    ears._told("name", None)
    assert wait(lambda: ears.said[2:] == ["Someone just called your name, sir."])
    assert "I heard the doorbell at" in ears.handle("Did the doorbell ring?")


@pytest.mark.parametrize("what, how", [("bell", {"on_speaker": True}), ("bell", {"muted": True}), ("bell", {"not_now": True}), ("name", {"talking": True}), ("name", {"on_speaker": True})])
def test_when_he_keeps_quiet(ears, what, how):
    ears.turn_on()
    for k, v in how.items():
        setattr(ears, k, lambda v=v: v)
    ears._told(what, BELL)
    assert ears.heard == {} and not ears.said


def test_the_bell_is_told_while_he_talks(ears):
    ears.turn_on()
    ears.talking = lambda: True
    ears._told("bell", BELL)
    assert "bell" in ears.heard


def test_the_users_own_voice_saying_their_name(ears):
    ears.turn_on()
    assert wait(lambda: ears._listener)
    ears._listener._sound.append(SOUND)
    ears.mine = lambda audio: True
    ears._told("name", None)
    assert not ears.heard
    ears.mine = lambda audio: None  # he can't tell: better said than missed
    ears._told("name", None)
    assert "name" in ears.heard


def test_nothing_is_heard_while_the_microphone_is_muted(ears):
    ears.turn_on()
    assert wait(lambda: ears._listener)
    got = []
    ears._listener.tap = got.append
    ears.muted = lambda: True
    ears._tap(SOUND)
    assert got == []
    ears.muted = lambda: False
    ears._tap(SOUND)
    assert len(got) == 1
    ears.muted = lambda: True
    assert "muted" in ears.handle("Are you listening for the doorbell?")


def test_a_sound_that_was_not_the_bell(ears):
    ears.turn_on()
    assert ears.handle("That wasn't the doorbell") is None  # nothing was said of one
    ears._told("bell", BELL)
    assert "leave that sound alone" in ears.handle("That wasn't the doorbell")
    ears.t += 60
    ears._told("bell", BELL + 0.01)
    assert ears._said_at["bell"] == 1000.0
    ears._told("bell", look(9))
    assert ears._said_at["bell"] == 1060.0


def test_learning_their_doorbell(ears):
    assert "I'll say when to ring" in ears.handle("Learn my doorbell")  # the model isn't loaded yet
    assert ears.state() == {"on": True, "text": "Ring your bell"} and wait(lambda: ears.said and "Ring your bell twice" in ears.said[-1])
    ears._rung([look(3, talk=9.0)])  # somebody talks
    ears._rung([look(4)])            # a door
    ears._rung([look(5)])
    assert not ears.bells and ears._waiting()
    ears._rung([look(5) + 0.05])
    assert len(ears.bells) == 2 and ears.wants == {"bell"} and not ears._waiting() and ears.said[-1].startswith("Got it")
    assert ears._known(look(5)) == 1.0 and ears._known(look(6)) == 0.0
    again = RoomEars(file=ears.file)
    assert len(again.bells) == 2 and again._known(look(5)) == 1.0
    assert "forgotten" in ears.handle("Forget my doorbell") and not ears.bells


def test_a_bell_that_never_comes_through(ears):
    ears.handle("Learn my doorbell")
    assert wait(lambda: ears.said)
    until = ears._teaching
    ears.t += r.TEACH_SECONDS + 1
    ears._give_up(until)
    assert "NVIDIA Broadcast" in ears.said[-1] and not ears.on
    ears.handle("Learn my doorbell")
    assert "stopped waiting" in ears.handle("Never mind")
    assert ears.handle("Never mind") is None


def test_names(ears):
    assert ears.handle("Listen for the name Moe") == "I'm listening for Mohammed and Moe, sir."
    assert "too short" in ears.handle("Listen for the name Al")
    assert "stopped listening for Moe" in ears.handle("Stop listening for the name Moe")
    nobody = RoomEars(spotter=lambda n, f: Spotter())
    nobody.listen_to(Mic())
    assert "I don't know your name yet" in nobody.handle("Listen out for my name") and not nobody.on


def test_a_model_that_will_not_load_is_told(ears):
    def broken(folder):
        raise OSError("no internet")
    ears._make_bell = broken
    ears.turn_on()
    assert wait(lambda: ears.said) and "can't listen for your doorbell yet" in ears.said[0]
    assert wait(lambda: ears._listener) and ears._listener.spotter and not ears._listener.bell


def test_a_broken_file_is_no_trouble(tmp_path):
    f = tmp_path / "ears.json"
    for text in ("[]", "{", '{"bell": [[1, 2]], "listens_for": "x", "names": null}', '{"bell": 3}'):
        f.write_text(text)
        assert not RoomEars(file=f).on


def test_the_room_is_heard_through_a_call_but_not_when_muted():
    """Discord calls with him in them silence the microphone for him. The room is heard before that."""
    from jarvis.voice_in import Microphone

    m = Microphone.__new__(Microphone)
    import collections
    import queue
    import threading

    m.heard_anything, m._sound_at, m.silences, m.clean, m.aside, m.name_only, m.on_level = False, 0.0, 0, None, None, None, None
    m.muted, m._levels, m.lock, m._recent, m._taps, m._q = lambda: True, collections.deque(maxlen=75), threading.Lock(), collections.deque(maxlen=4), [], queue.Queue()
    got = []
    m.room = got.append
    m._callback(SOUND[:, None])
    assert got[0].any() and not m._q.get().any()


def test_the_layer_and_the_bands():
    """The part of doorbell.py that needs no download."""
    from jarvis import doorbell as d

    with np.load(d.WEIGHTS) as z:
        assert z["w"].shape == z["mean"].shape == z["spread"].shape == (527,) and (z["spread"] > 0).all()
    t = np.arange(32000) / 16000
    b = d.bands(np.sin(2 * np.pi * 1000 * t).astype(np.float32))
    assert b.shape == (64, 201) and b.dtype == np.float32
    centres = 700 * (10 ** (np.linspace(0, 2595 * np.log10(1 + 8000 / 700), 66)[1:-1] / 2595) - 1)
    assert abs(centres[b.mean(1).argmax()] - 1000) < 60
    assert d.alike(BELL, BELL) == pytest.approx(1) and abs(d.alike(BELL, look(8))) < 0.2


def test_the_switches_on_his_screen(ears):
    from jarvis.settings import Refused, _room

    s = types.SimpleNamespace(brain=types.SimpleNamespace(room_ears=ears))
    bell, name = _room("bell"), _room("name")
    assert bell["there"](s) and not bell["read"](s.brain)
    bell["apply"](s, True)
    assert bell["read"](s.brain) and not name["read"](s.brain)
    bell["apply"](s, False)
    assert not ears.on
    ears._names = []
    with pytest.raises(Refused):
        name["apply"](s, True)


def test_the_switch_by_voice_needs_the_user_here_too(ears):
    from jarvis.settings import PAGES, Settings

    s = Settings.__new__(Settings)
    s.brain = types.SimpleNamespace(room_ears=ears, _from_elsewhere=lambda: True, perhaps_not_me=False, always_allow=types.SimpleNamespace(standing_in=""))
    s.user = "sir"
    s.change = lambda key, value: pytest.fail("it was turned on from elsewhere") if value else {"ok": True, "waits": False}
    bell = next(x for p in PAGES for x in p.settings if x.key == "room_ears.bell")
    assert "at the computer" in s._say_changed(bell, True) and s._say_changed(bell, False) == "Done, sir."


def test_teaching_without_the_model_says_only_that(ears):
    def broken(folder):
        raise OSError("no internet")
    ears._make_bell = broken
    ears.handle("Learn my doorbell")
    assert wait(lambda: ears.said) and "didn't load" in ears.said[0] and not ears._waiting() and not ears.state()["on"]


def test_one_download_at_a_time(ears):
    import time

    busy, most = [], []

    def slow(folder):
        busy.append(1)
        most.append(len(busy))
        time.sleep(0.05)
        busy.pop()
        return Bell()
    ears._make_bell = slow
    ears.handle("Tell me if the doorbell rings")
    ears.handle("Learn my doorbell")
    assert wait(lambda: ears._listener and ears._listener.ring) and most == [1]


def test_closed_stays_closed(ears):
    ears.turn_on()
    ears.close()
    ears._begin()
    assert ears._listener is None


def test_status_is_true(tmp_path, ears):
    ears.file.write_text('{"listens_for": ["bell"]}')
    deaf = RoomEars(file=ears.file)  # no microphone this time
    assert "no microphone" in deaf.handle("Are you listening for the doorbell?") and not deaf.state()["on"]


def test_names_the_model_cannot_spell():
    e = RoomEars(names=["\u0645\u062d\u0645\u062f", "Jos\u00e9"], spotter=lambda n, f: Spotter())
    assert e.names == ["Jos\u00e9"]
    e.can_hear = True
    assert "Latin letters" in e._name("\u0633\u0627\u0631\u0629", True)


def test_when_he_cannot_tell_a_headset_from_a_speaker(ears):
    ears.where_unknown = lambda: True
    assert "can't tell whether" in ears.handle("Tell me if the doorbell rings")
