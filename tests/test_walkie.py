"""The walkie-talkie (walkie.py): two Jarvises over a real line on this computer, each with a made-up microphone and made-up speakers. Nothing of anybody's
microphone goes anywhere unless they asked, their friend allowed it, and it shows."""
import json
import threading
import time
from types import SimpleNamespace

import numpy as np
import pytest
from test_friend_talk import Both

from jarvis import walkie
from jarvis.friend_line import LineLost, Lines
from jarvis.voice_in import FRAME, Microphone
from jarvis.walkie import KIND, Busy, Even, Heard, Turn, Walkie, says_over, understand

pytest.importorskip("iroh")
ADDRESSES = "The two computers connect directly for that, so each learns the other's internet address. "


@pytest.mark.parametrize("said, want", [
    ("Talk to Omar", "talk Omar"), ("Hey Jarvis, talk to Omar", "talk Omar"), ("can I talk to Omar please", "talk Omar"), ("let me speak with Sara Khalil", "talk Sara Khalil"), ("talk to Omar on the walkie-talkie", "talk Omar"),
    ("put me through to Omar", "talk Omar"), ("walkie-talkie to Omar", "talk Omar"), ("talk to Omar and Sara", "talk Omar + Sara"), ("talk to Omar now", "talk Omar"),
    ("talk back", "back"), ("talk back to Omar", "back Omar"), ("answer back", "back"),
    ("set up a walkie-talkie with Omar", "set Omar"), ("let Omar talk to me", "set Omar"), ("ask Omar for a walkie-talkie", "set Omar"),
    ("don't let Omar talk to me", "drop Omar"), ("don't let Omar talk to me anymore", "drop Omar"), ("turn off the walkie-talkie with Omar", "drop Omar"),
    ("turn off the walkie-talkie", "off"), ("turn the walkie talkie off for an hour", "off an hour"), ("no walkie-talkie for 20 minutes", "off 20 minutes"), ("turn on the walkie-talkie", "on"), ("turn the walkie-talkie back on", "on"),
    ("who can talk to me?", "list"), ("who can talk to me on the walkie-talkie?", "list"), ("who's on the walkie-talkie?", "list"), ("over", "enough"), ("over and out", "enough"), ("stop talking to Omar", "enough Omar"), ("stop", "enough")])
def test_understood(said, want):
    assert str(understand(said)) == want


@pytest.mark.parametrize("said", [
    "I talked to Omar", "I need to talk to Omar", "talk to me", "talk to Friday", "let me talk to Ultron", "talk to me about black holes", "talk to Omar about the trip", "talk to Omar tomorrow", "remind me to talk to Omar", "talk to Jarvis",
    "tell Omar I'm late", "call Omar", "ask Omar if I can talk to him", "when can I talk to Omar", "turn off the light", "talk to my computer", "who is Omar talking to", "talk to someone else", "answer him", "don't talk to me", "game over", "start over"])
def test_left_alone(said):
    assert understand(said) is None


@pytest.mark.parametrize("heard, over", [("Over.", True), ("I'll be there at five. Over.", True), ("See you there, over and out.", True), ("Jarvis, stop.", True), ("Can you come over?", False), ("The game is over.", False),
                                         ("It's over there", False), ("", False)])
def test_over(heard, over):
    assert says_over(heard) == over


# ---------- two of them ----------
def voice(n=1, loud=4000):
    """n frames of somebody talking: a tone of 200 Hz."""
    t = np.arange(FRAME) / 16000
    return [(np.sin(2 * np.pi * 200 * t) * loud).astype(np.int16) for _ in range(n)]


class Mic:
    """A microphone that always hears something, faster than a real one."""
    there, noise_floor = True, 60.0

    def __init__(self):
        self.aside, self.name_only, self.says, self.went = None, None, [], 0
        self.stop = False
        threading.Thread(target=self.run, daemon=True).start()

    def run(self):
        while not self.stop:
            f = self.says.pop(0) if self.aside and self.says else np.full(FRAME, 3, np.int16)
            if self.aside:
                self.went += 1
                self.aside(f)
            time.sleep(0.02)


class Speakers:
    def __init__(self, copy):
        if copy.speaking:
            raise Busy
        self.copy = copy
        copy.outs += 1

    def play(self, piece):
        self.copy.played.append((time.monotonic(), piece))
        time.sleep(0.01)

    def close(self, now=False):
        self.copy.outs -= 1


class Two(Both):
    def __init__(self, tmp_path):
        super().__init__(tmp_path)
        for c in (self.lina, self.omar):
            c.lines, c.at_it = Lines(c.friends, relay=None), True
            c.file = c.folder / "walkie.json"
            self.up(c)
            c.t.handle = lambda text, c=c, talk=c.t.handle: c.w.handle(text) or talk(text)

    def up(self, c):
        c.w = w = Walkie(c.t, c.lines, c.file, lambda: c.at_it)
        c.mic, c.played, c.outs, c.speaking, c.signs, c.aloud, c.why, c.may, c.shows, c.words, c.logged = Mic(), [], 0, False, [], [], "", "", True, "", []
        w.mic, w.speakers, w.why_not, w.may_hear, w.can_show = c.mic, lambda: Speakers(c), lambda: c.why, lambda: c.may, lambda: c.shows
        w.changed, w.say, w.write_down, w.log = lambda **s: c.signs.append(s["text"] if s["live"] else s["text"] and s["text"] + "..."), c.aloud.append, lambda audio: c.words, lambda **what: c.logged.append(what)
        w.start()

    def until(self, sure, seconds=15):
        end = time.monotonic() + seconds
        while not sure():
            assert time.monotonic() < end, [(c.w.kept, c.w.turn and vars(c.w.turn), c.w.heard, c.signs, c.aloud) for c in (self.lina, self.omar)]
            self.carry()
            time.sleep(0.02)

    def allow(self):
        self.lina.says("talk to Omar"), self.lina.says("yes")
        self.carry()
        asked = self.omar.told()
        said = self.omar.says("yes")
        self.carry()
        return asked, said, self.lina.told()

    def close(self):
        for c in (self.lina, self.omar):
            c.mic.stop = True
            c.w.close(), c.lines.close()


@pytest.fixture
def b(tmp_path, monkeypatch):
    monkeypatch.setattr(walkie, "QUIET", 1.2)
    monkeypatch.setattr(walkie, "NOTHING", 1.6)
    two = Two(tmp_path)
    yield two
    two.close()


def loud(c):
    """The frames of a friend's voice that came out of the speakers."""
    return [p for _, p in c.played if len(p) == FRAME and np.abs(p).max() > 0.02]


def test_from_asking_to_talking_and_back(b):
    said = b.lina.says("talk to Omar")
    assert said.startswith("Omar has to allow that first.") and said.endswith(ADDRESSES + "Shall I ask?")
    b.carry()
    assert not b.omar.w.kept  # nothing before the yes
    assert b.lina.says("yes") == "Asked, sir. I'll tell you when Omar says yes."
    assert "hasn't heard of it yet" in b.lina.says("talk to Omar")
    b.carry()
    assert "hasn't said yes yet" in b.lina.says("talk to Omar") and not b.lina.w.on
    asked = b.omar.told()
    assert asked == ("Lina asks if the two of you can talk as on a walkie-talkie. What Lina says to you would then come out of your speakers here at once, and you can talk back the same way. "
                     f"Your microphone only opens when you ask for it, and you can turn it off at any time. {ADDRESSES}Shall I allow it?")
    assert b.omar.says("yes").startswith("Done, sir. Say, talk to Lina, to be heard there")
    b.carry()
    assert b.lina.told() == "Omar is on the walkie-talkie with you now, sir. Say, talk to Omar, whenever you like."
    # And now she talks.
    b.lina.mic.says = voice(20)
    assert b.lina.says("talk to Omar") == "Getting Omar. Go ahead after the tone, sir."
    b.until(lambda: b.lina.w.turn is None)
    b.until(lambda: b.omar.w.heard is None)
    assert b.omar.aloud == ["Lina, sir."] and len(loud(b.omar)) >= 19 and not loud(b.lina)
    assert b.lina.signs == ["Getting Omar...", "Omar hears you", "", ""]
    assert b.omar.signs == ["Lina is talking...", "Lina is talking", "", ""]
    assert b.lina.mic.aside is None and b.omar.mic.went == 0 and b.omar.mic.name_only is None and not b.omar.outs and not b.lina.aloud
    # He answers. The line is still there, and he isn't told again who it is.
    b.omar.mic.says, went = voice(10), b.lina.mic.went
    assert b.omar.says("talk back") == "Go ahead after the tone, sir."
    b.until(lambda: b.omar.w.turn is None and b.lina.w.heard is None and loud(b.lina))
    assert b.lina.mic.went == went and len(loud(b.lina)) >= 9
    # Nothing of it is kept but how long it was.
    assert set(b.omar.logged[0]) == {"heard", "cut"} and set(json.loads(b.omar.file.read_text())) == {"friends", "off_until"}


def test_a_no_tells_nothing(b):
    b.lina.says("talk to Omar"), b.lina.says("yes")
    b.carry()
    b.omar.told()
    sent = b.kinds()
    assert b.omar.says("no") == "Then not, sir. I've told Lina nothing."
    b.carry()
    assert b.kinds() == sent and not b.omar.w.kept and b.lina.w._state(b.lina.friends.find("Omar")["id"]) == "asked"
    assert not b.omar.lines._agreed


def test_both_ask_at_once(b):
    for c, name in ((b.lina, "Omar"), (b.omar, "Lina")):
        c.says(f"talk to {name}"), c.says("yes")
    b.until(lambda: all(list(c.w.kept.values())[0]["state"] == "on" for c in (b.lina, b.omar)))
    assert len({list(c.w.kept.values())[0]["id"] for c in (b.lina, b.omar)}) == 1


def test_a_yes_nobody_asked_for(b):
    lina = b.omar.friends.find("Lina")
    b.omar.w._came(lina, {"do": "yes", "id": "a" * 16})
    b.omar.w._came(lina, {"do": "on", "id": "a" * 16})
    b.omar.w._came(lina, {"do": "ask", "id": "../../x"})
    assert not b.omar.w.kept and not b.omar.lines._agreed


def test_only_from_this_computer(b):
    b.allow()
    b.lina.at_it = False
    assert b.lina.says("talk to Omar") == "Ask me that at the computer you'd talk from, sir." and not b.lina.w.on
    b.lina.at_it, b.lina.why = True, "my microphone is off"
    assert b.lina.says("talk to Omar") == "Not while my microphone is off, sir." and not b.lina.w.on


def test_a_yes_from_the_phone_allows_nobody(b):
    b.lina.says("talk to Omar"), b.lina.says("yes")
    b.carry()
    b.omar.told()
    b.omar.at_it = False
    with pytest.raises(Exception, match="at the computer they'd be heard on"):
        b.omar.w._allow(b.omar.friends.find("Lina")["id"])
    assert not b.omar.lines._agreed


def test_no_sign_no_microphone(b):
    b.allow()
    b.lina.shows = False
    clock = time.monotonic
    b.lina.w.clock = lambda: clock() * 20
    b.lina.says("talk to Omar")
    b.until(lambda: b.lina.aloud and b.lina.w.turn is None)
    assert "nowhere to show you" in b.lina.aloud[0] and b.lina.mic.went == 0


def test_the_sign_goes_and_so_does_the_microphone(b):
    b.allow()
    b.lina.mic.says = voice(500)
    b.lina.says("talk to Omar")
    b.until(lambda: loud(b.omar))
    b.lina.shows = False
    b.until(lambda: b.lina.w.turn is None)
    assert b.lina.mic.aside is None


@pytest.mark.parametrize("may, said", [("no", "Omar can't be reached by voice just now, sir."), ("wait", "Omar's Jarvis is in the middle of something, sir. Try again in a minute.")])
def test_not_now(b, monkeypatch, may, said):
    monkeypatch.setattr(walkie, "READY", 0.5)
    b.allow()
    b.omar.may = may
    b.lina.says("talk to Omar")
    b.until(lambda: b.lina.aloud)
    assert b.lina.aloud == [said] and b.lina.mic.went == 0 and not b.omar.played


def test_a_friend_is_cut_off_and_rests(b):
    b.allow()
    b.lina.mic.says = voice(500)
    b.lina.says("talk to Omar")
    b.until(lambda: len(loud(b.omar)) > 3)
    assert b.omar.w.holds()
    b.omar.w.called()  # "Hey Jarvis"
    assert not b.omar.w.state()["on"] and not b.omar.outs
    heard = len(loud(b.omar))
    b.until(lambda: b.lina.w.turn is None and b.lina.aloud)
    assert b.lina.aloud == ["Omar has stopped listening, sir."] and b.lina.mic.aside is None
    time.sleep(0.3)
    assert len(loud(b.omar)) == heard and not b.omar.w.holds()
    b.lina.says("talk to Omar")
    b.until(lambda: len(b.lina.aloud) == 2)
    assert "can't be reached by voice just now" in b.lina.aloud[1]


def test_his_ears_are_shut_while_a_friend_talks(b):
    b.allow()
    b.lina.mic.says = voice(500)
    b.lina.says("talk to Omar")
    assert not b.omar.w.holds()
    b.until(lambda: loud(b.omar))
    assert b.omar.w.holds() and not b.lina.w.holds()
    assert b.omar.says("talk to Lina") == "Lina is still talking, sir. Say it again after the tone."
    assert b.omar.says("stop") == "Lina isn't heard any more, sir."


def test_stop_and_over(b, monkeypatch):
    b.allow()
    b.lina.mic.says = voice(500)
    b.lina.says("talk to Omar")
    b.until(lambda: loud(b.omar))
    assert b.lina.says("stop") == "Your microphone is shut, sir."
    b.until(lambda: b.lina.w.turn is None and b.omar.w.heard is None)
    assert b.lina.mic.aside is None and b.lina.says("stop") is None and b.lina.says("over") is None
    b.lina.mic.says, b.lina.words = voice(10), "I'll be there. Over."
    monkeypatch.setattr(walkie, "QUIET", 60)
    b.lina.says("talk to Omar")
    b.until(lambda: b.lina.w.turn and b.lina.w.turn.live)
    b.until(lambda: b.lina.w.turn is None)


def test_nothing_said(b):
    b.allow()
    b.lina.says("talk to Omar")
    b.until(lambda: b.lina.w.turn is None and b.lina.aloud)
    assert b.lina.aloud == ["I didn't hear you say anything, sir, so I've shut your microphone again."]


def test_what_jarvis_says_meanwhile_stays_here(b):
    b.allow()
    b.lina.w.talking = lambda: True
    b.lina.mic.says = voice(30)
    b.lina.says("talk to Omar")
    b.until(lambda: b.lina.w.turn and b.lina.w.turn.live and not b.lina.mic.says)
    assert not loud(b.omar)
    b.lina.says("stop")


def test_dont_let_him(b):
    b.allow()
    b.lina.mic.says = voice(500)
    b.lina.says("talk to Omar")
    b.until(lambda: loud(b.omar))
    sent = b.kinds()
    assert b.omar.says("don't let Lina talk to me").startswith("Lina can't talk to you here any more, sir, and isn't told.")
    b.until(lambda: b.lina.w.turn is None and b.omar.w.heard is None)
    assert b.kinds() == sent and not b.omar.lines._agreed and b.lina.mic.aside is None
    # Asked again by her, he hears nothing of it. When he wants it himself, that is enough, as she still does.
    b.lina.says("ask Omar for a walkie-talkie"), b.lina.says("yes")
    b.carry()
    assert not b.omar.told()
    lina = next(iter(b.lina.w.kept.values()))
    lina["id"] = "0" * 16  # hers is the one that counts, and it came while he had turned her down
    b.omar.says("set up a walkie-talkie with Lina"), b.omar.says("yes")
    b.until(lambda: all(list(c.w.kept.values())[0]["state"] == "on" for c in (b.lina, b.omar)))


def test_off_for_a_while(b, monkeypatch):
    monkeypatch.setattr(walkie, "RING", 0.5)
    b.allow()
    assert b.omar.says("turn off the walkie-talkie for an hour") == "The walkie-talkie is off for 1 hour, sir. Nobody can talk to you here."
    assert b.omar.w.off and not b.omar.lines._agreed and "off now" in b.omar.says("who can talk to me on the walkie-talkie?")
    b.lina.says("talk to Omar")
    b.until(lambda: b.lina.aloud)
    assert b.lina.aloud == ["I can't get through to Omar, sir. Either the computer there is off, or the walkie-talkie is."]
    now = b.omar.w.wall
    b.omar.w.wall = lambda: now() + 3700
    b.until(lambda: b.omar.lines._agreed, 5)


def test_it_is_still_on_after_a_restart(b):
    b.allow()
    b.omar.w.close(), b.omar.lines.close()
    b.omar.lines = Lines(b.omar.friends, relay=None)
    b.up(b.omar)
    assert b.omar.w.kept and b.omar.lines._agreed
    b.lina.mic.says = voice(10)
    b.lina.says("talk to Omar")
    b.until(lambda: loud(b.omar))


def test_a_friend_who_is_gone(b):
    b.allow()
    b.omar.t.forget([b.omar.friends.find("Lina")["id"]])
    assert not b.omar.w.kept and not b.omar.lines._agreed


# ---------- what may come over the line ----------
def test_sound_that_nobody_can_have_said_yet():
    now = [0.0]
    h = Heard("x", 1, lambda: now[0])
    h.go()
    for _ in range(50):
        h.take(voice(1)[0].tobytes())  # 4 seconds in hand
    with pytest.raises(LineLost):
        h.take(voice(1)[0].tobytes())
    for piece in (b"abc", b"\0" * (walkie.PIECE + 2)):
        with pytest.raises(LineLost):
            Heard("x", 1, lambda: 0.0).take(piece)


def test_sound_without_leave_goes_nowhere(b):
    b.allow()
    lina = b.lina
    id = next(iter(lina.w.kept))
    threading.Thread(target=lina.lines.ring, args=(id, KIND, lina.w.kept[id]["id"]), daemon=True).start()
    b.until(lambda: id in lina.w._open)
    lina.w._open[id].send(voice(1)[0].tobytes())
    lina.w._tell(id, do="go", n=5), lina.w._tell(id, do="enough", n=5), lina.w._tell(id, do="over", n="x")
    time.sleep(0.5)
    assert not b.omar.played and b.omar.mic.went == 0 and not b.omar.w.on


def test_loudness():
    even = Even()
    shout = [even(f) for f in voice(20, 32000)]
    assert max(np.abs(f).max() for f in shout) <= Even.MOST
    even = Even()
    quiet = [even(f) for f in voice(40, 700)]
    assert np.abs(quiet[-1]).max() > 700 / 32768 * 2


def test_the_larger_number_goes_first():
    w = SimpleNamespace(turn=Turn("x", 5), heard=None, _used={}, clock=lambda: 0.0, _receive=lambda id, n: None)
    Walkie._words(w, "x", {"do": "may", "n": 4})
    assert not w.turn.answered.is_set()
    Walkie._words(w, "x", {"do": "may", "n": 6})
    assert w.turn.answer == "crossed"


# ---------- what the review found ----------
def test_headphones_pulled_out_at_the_tone(b):
    b.allow()

    class Gone(Speakers):
        def play(self, piece):
            raise OSError("no such device")
    b.lina.w.speakers = lambda: Gone(b.lina)
    b.lina.mic.says = voice(10)
    b.lina.says("talk to Omar")
    b.until(lambda: b.lina.w.turn is None and loud(b.omar))
    assert not b.lina.outs  # the speakers are let go of, or he could never speak again


def test_empty_turns_do_not_keep_his_ears_shut(b):
    b.allow()
    lina = b.lina
    id = next(iter(lina.w.kept))
    threading.Thread(target=lina.lines.ring, args=(id, KIND, lina.w.kept[id]["id"]), daemon=True).start()
    b.until(lambda: id in lina.w._open)
    shut = 0
    for n in range(1, 41):
        lina.w._tell(id, do="may", n=n), time.sleep(0.05), lina.w._tell(id, do="over", n=n), time.sleep(0.05)
        shut += b.omar.w.holds()
    assert shut < 20
    b.until(lambda: b.omar.w._bad and next(iter(b.omar.w._bad.values())) >= 2 and b.omar.w.heard is None)
    assert next(iter(b.omar.w._rest.values())) > b.omar.w.clock()


def test_his_ears_open_at_once_on_a_bad_line(b, monkeypatch):
    b.allow()
    b.lina.mic.says = voice(500)
    b.lina.says("talk to Omar")
    b.until(lambda: loud(b.omar))
    monkeypatch.setattr(b.omar.w, "_tell", lambda *a, **k: time.sleep(3))
    b.omar.w.called()
    time.sleep(0.25)
    assert not b.omar.w.holds()


def test_called_off_while_it_rings(b, monkeypatch):
    b.allow()
    ringing = threading.Event()
    monkeypatch.setattr(b.lina.lines, "ring", lambda *a, **k: ringing.wait(5) and False)
    b.lina.says("talk to Omar")
    assert b.lina.says("stop").startswith("As you like, sir.")
    assert not b.lina.w.state()["on"] and b.lina.signs[-1] == ""
    assert b.lina.says("talk to Omar").startswith("Getting Omar")
    ringing.set()
    b.until(lambda: b.lina.w.turn is None)


def test_a_minute_off_does_not_end_off_for_good(b):
    b.allow()
    b.omar.says("turn off the walkie-talkie")
    b.omar.at_it = False
    assert "longer than that already" in b.omar.says("turn off the walkie-talkie for a minute") and b.omar.w.off_until is None
    b.omar.at_it = True
    b.omar.says("turn off the walkie-talkie for a minute")
    assert b.omar.w.off_until


def test_stop_the_walkie_talkie_is_not_for_good(b):
    b.allow()
    b.lina.mic.says = voice(500)
    b.lina.says("talk to Omar")
    b.until(lambda: loud(b.omar))
    assert b.omar.says("stop the walkie-talkie with Lina") == "Lina isn't heard any more, sir."
    assert next(iter(b.omar.w.kept.values()))["state"] == "on"


def test_stepping_back_for_nobody(b):
    b.allow()
    id, w = next(iter(b.omar.w.kept)), b.omar.w
    b.omar.may, w.turn = "no", Turn(id, 5)
    w.turn.told("crossed")
    w._receive(id, 9)
    w.turn = None
    assert "came to nothing" in b.omar.aloud[-1]


# ---------- the microphone itself ----------
def test_shut_ears_still_hear_the_name():
    mic = object.__new__(Microphone)
    from collections import deque
    import queue
    mic.__dict__.update(clean=None, room=None, heard_anything=True, _sound_at=0.0, silences=0, muted=lambda: True, _levels=deque(), aside=None, lock=threading.Lock(), _recent=deque(), _taps=[], _q=queue.Queue(), on_level=None)
    name = []
    mic.name_only = name.append
    mic._callback(voice(1)[0].reshape(-1, 1))
    assert name[0].any() and not mic._q.get().any()
