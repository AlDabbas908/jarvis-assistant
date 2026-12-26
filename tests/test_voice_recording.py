"""A voice read to him: what starts it, what counts as a line, and what is kept. Nothing is downloaded, and no real voice is needed."""
import random
import struct
import threading
import time

import numpy as np
import pytest

from jarvis import recorded_voice as rv
from jarvis import voice_recording as vr
from jarvis.brain import Brain
from jarvis.config import load_config
from jarvis.known_as import name
from jarvis.voice_recording import VoiceRecording, as_read, quality

from test_voice_loop import talk

RATE = rv.HEARD_AT


def speech(seconds=4.0, loud=0.12, noise=0.0005):
    t = np.arange(int(seconds * RATE)) / RATE
    words = (np.sin(2 * np.pi * 1.5 * t) > -0.6) * np.sin(2 * np.pi * 180 * t) * loud * 1.4
    return (words + np.random.default_rng(0).normal(0, noise, len(t))).astype(np.float32)


class Voice:
    """Stands in for a RecordedVoice."""

    def __init__(self, tmp_path):
        self.folder, self.here, self.learnt, self.made, self.unwanted = tmp_path / "recorded", False, [], 0.0, threading.Event()
        self.go, self.added, self.fetches = threading.Event(), False, 0
        self.go.set()

    def fetch(self):
        self.fetches += 1
        self.added = True

    def fetched(self):
        return 0.4

    def learn(self, sound):
        self.go.wait(5)
        self.learnt.append(sound)
        self.here, self.made = True, time.time() + 1

    def forget(self):
        self.here = False

    def rest(self):
        self.rested = True


@pytest.fixture
def it(tmp_path, monkeypatch):
    monkeypatch.setattr(vr, "cannot", lambda folder: "")
    r = VoiceRecording(Voice(tmp_path), "sir", pick=random.Random(1))
    r.hears, r.shows, r.told, r.shown, r.chosen = (lambda: True), (lambda: True), [], [], []
    r.tell, r.show = r.told.append, lambda *what: r.shown.append(what)
    r.choose = lambda voice: r.chosen.append(voice) or (True, "yours")
    return r


def begin(it):
    assert "Shall I begin?" in it.handle("Record a voice for you")
    assert "first" in it.handle("Yes, please")
    assert it.reading and it.listen.is_set()


def done(it):
    until = time.time() + 5
    while it.state and time.time() < until:
        time.sleep(0.01)
    time.sleep(0.05)


@pytest.mark.parametrize("text", ["Record a voice for you", "Jarvis, I want to record a voice for you", "Can I record my own voice for you to use?", "Let me record you a new voice", "Clone my voice",
                                  "Can you copy my voice?", "Can you use my voice?", "Use my own voice as yours", "Can you sound like me?", "Change your voice to mine", "Make a custom voice for you", "Record my voice"])
def test_what_starts_it(it, text):
    assert "read live" in it.handle(text) and it.state == "asked" and not it.listen.is_set()


@pytest.mark.parametrize("text", ["Record my screen", "Do you know my voice?", "Forget my voice", "Learn my voice", "Record a voice note for Omar", "Copy my voice note to the desktop", "Use Emma's voice", "Yes", "Stop",
                                  "Again", "Use a deeper voice", "Send my voice recording to Omar", "Use your own voice", "Clone the repository", "Can I give you a recording of my voice?", "Record a voice memo"])
def test_what_does_not(it, text):
    assert it.handle(text) is None and not it.state


def test_a_yes_counts_only_straight_away(it):
    it.handle("Record a voice for you")
    assert it.handle("What's the weather?") is None and it.handle("Yes") is None and not it.state
    it.handle("Record a voice for you")
    assert "As you like" in it.handle("No thanks") and not it.state


def test_only_at_his_own_microphone(it):
    assert "own microphone" in it.handle("Record a voice for you", here=False) and not it.state
    it.handle("Record a voice for you")
    assert it.handle("yes", here=False) is None and not it.reading
    it.hears = lambda: False
    assert "microphone is off" in it.handle("Record a voice for you") and not it.state


def test_reading_all_of_them(it):
    begin(it)
    assert it.lines[0] in vr.CONSENT and len(set(it.lines)) == vr.COUNT
    for n in range(vr.COUNT):
        assert it.shown[-1] == (f"Read this aloud: line {n + 1} of {vr.COUNT}", it.lines[n])
        said = it.heard(speech(), it.lines[n])
    assert "all of them" in said and it.shown[-1] == ("", "") and not it.listen.is_set()
    done(it)
    assert len(it.voice.learnt[0]) > 15 * RATE and it.chosen == ["recorded"] and f"This is how {name()} sounds" in it.told[0]


def test_a_line_has_to_be_read_as_it_is(it):
    begin(it)
    first = it.lines[0]
    assert "as it's written" in it.heard(speech(), "Something else entirely, about the weather") and it.lines[0] == first
    for _ in range(4):
        it.heard(speech(), "no such words")
    assert it.lines[0] == first  # that it is their own voice is never left out
    it.heard(speech(), first)
    second = it.lines[1]
    for _ in range(vr.TRIES):
        said = it.heard(speech(), "no such words")
    assert "another one" in said and it.lines[1] != second
    assert "I've stopped" in it.heard(speech(), "no such words") and not it.state and not it.voice.learnt


def test_one_person_reads_them_all(it):
    who = [np.eye(4)[0]]
    it.prints = lambda: lambda audio: who[0]
    begin(it)
    until = time.time() + 5
    while not it._embed and time.time() < until:
        time.sleep(0.01)
    it.heard(speech(), it.lines[0])
    who[0] = np.eye(4)[1]
    assert "someone else" in it.heard(speech(), it.lines[1]) and len(it.takes) == 1


def test_stopping_and_silence(it):
    begin(it)
    assert "Nothing you read was kept" in it.heard(speech(1), "Stop") and not it.state and it.voice.unwanted.is_set() and it.heard(speech(), "x") is None
    begin(it)
    assert not it.voice.unwanted.is_set()
    assert "ready" in it.silence() and "ready" in it.silence() and "Nothing you read was kept" in it.silence() and not it.state


def test_going_back_returning_and_deleting(it):
    assert "no recorded voice" in it.handle("Delete my recorded voice")
    it.voice.here = it.voice.added = True
    assert it.handle("Use my recorded voice") == "yours" and it.chosen == ["recorded"]
    assert "Deleted" in it.handle("Delete my recorded voice") and it.chosen == ["recorded", ""] and not it.voice.here


def test_deleted_while_it_is_made(it):
    it.voice.go.clear()
    begin(it)
    for line in list(it.lines):
        it.heard(speech(), line)
    assert "stop there" in it.handle("Delete my recorded voice")
    it.voice.go.set()
    done(it)
    assert not it.voice.here and not it.told and "recorded" not in it.chosen


def test_it_says_so_when_it_did_not_work(it):
    it.voice.learn = lambda sound: 1 / 0
    begin(it)
    for line in list(it.lines):
        it.heard(speech(), line)
    done(it)
    assert "couldn't make that voice" in it.told[0] and not it.chosen and it.voice.rested


@pytest.mark.parametrize("audio, wrong", [(speech(), ""), (speech(1), "short"), (speech(loud=0.001), "quiet"), (np.clip(speech(loud=3), -1, 1), "loud"), (speech(noise=0.05), "noisy"), (np.zeros(RATE * 4), "quiet")])
def test_what_is_wrong_with_a_take(audio, wrong):
    assert quality(audio)[1] == wrong


def test_nearly_word_for_word_is_enough():
    line = vr.LINES[1]
    assert as_read(line, line.lower().replace("eight", "8")) > vr.LIKE_THE_LINE and as_read(line, vr.LINES[2]) < 0.4 and as_read(line, "") == 0


# ---------- in him ----------
def test_through_the_voice_loop(monkeypatch, tmp_path):
    monkeypatch.setattr(vr, "cannot", lambda folder: "")
    monkeypatch.setattr(vr, "quality", lambda audio: (speech(), ""))
    made, voice = [], Voice(tmp_path)

    def make(cfg, _):
        r = VoiceRecording(voice, pick=random.Random(1))
        made.append(r)
        return r
    monkeypatch.setattr(vr, "make_voice_recording", make)

    def line(*a, **k):
        assert made[0].reading
        return made[0].lines[len(made[0].takes)]
    said, _, brain = talk(monkeypatch, ["record a voice for you", "yes", "what a lovely day it is", *[line] * vr.COUNT], one_breath=[True])
    assert "Shall I begin?" in said[0] and "Say after me" in said[1] and "as it's written" in said[2]
    assert sum(s.startswith("Good.") for s in said) == vr.COUNT - 1 and any("all of them" in s for s in said)
    done(made[0])
    assert len(voice.learnt) == 1 and not any("lovely" in q for q, _ in brain.history)


def test_the_brain_knows_it():
    got = Brain(load_config(), ask=lambda *a, **k: "Fine.").instant("Record a voice for you")
    assert got.details["local"] == "recorded_voice"


# ---------- his speaking in it ----------
def gguf(path, rows=(3, 2)):
    """A file laid out as the model's: a value, two voices, and the numbers after them."""
    def text(s):
        return struct.pack("<Q", len(s)) + s.encode()
    head = b"GGUF" + struct.pack("<IQQ", 3, 3, 1) + text("a.b") + struct.pack("<I", 8) + text("c")
    at = 0
    for name_, n in ((f"voice.{rv.SLOT}", rows[0]), ("voice.next", rows[1]), ("other", 1)):
        head += text(name_) + struct.pack("<IQQIQ", 2, rv.WIDTH, n, 0, at)
        at += n * rv.WIDTH * 4
    head += bytes(-len(head) % 32)
    numbers = np.arange(sum(rows) + 1, dtype="<f4").repeat(rv.WIDTH)
    path.write_bytes(head + numbers.tobytes())
    return len(head)


def test_the_voice_is_written_into_the_model_and_nothing_else_moves(tmp_path):
    file = tmp_path / "m.gguf"
    begins = gguf(file)
    size = file.stat().st_size
    for value in (7.5, 8.5):  # a second one goes to the same place
        rv.write_voice(file, np.full(rv.WIDTH, value, np.float32))
        data = file.read_bytes()
        assert len(data) == size and rv._sound_begins(data) == begins
        numbers = np.frombuffer(data[begins:], "<f4").reshape(-1, rv.WIDTH)[:, 0]
        assert numbers.tolist() == [value, 1, 2, 3, 4, 5]
        at = data.index(b"voice.next") + len(b"voice.next")
        assert struct.unpack_from("<IQQIQ", data, at) == (2, rv.WIDTH, 4, 0, rv.WIDTH * 4)
    with pytest.raises(ValueError):
        rv.write_voice(file, np.zeros(3))


def test_what_is_kept_comes_back_and_goes(tmp_path):
    file = tmp_path / "w" / "v.npz"
    v = rv.RecordedVoice(tmp_path / "r", file)
    assert not v.here
    v._voice = {"row": np.ones(rv.WIDTH, np.float32), "gain": 1.5, "made": 5.0}
    v._save()
    again = rv.RecordedVoice(tmp_path / "r", file)
    assert again.here and again.made == 5.0 and again._voice["gain"] == 1.5 and not again.ready
    again.forget()
    assert not again.here and not file.exists() and not rv.RecordedVoice(tmp_path / "r", file).here


def test_a_short_line_is_cut_at_the_breath():
    r = rv.MADE_AT
    word, quiet = np.full(int(0.5 * r), 0.2, np.float32), np.zeros(int(0.3 * r), np.float32)
    end = rv.breath(np.concatenate([quiet[:r // 10], word, quiet, word]), 0.1, 1.5)
    assert 0.55 * r < end < 0.85 * r
    assert rv.breath(np.tile(word, 8), 0.1, 1.5) is None and rv.breath(word, 0.1, 1.5) == 0


def test_too_little_memory_or_the_wrong_computer(monkeypatch, tmp_path):
    monkeypatch.setattr(rv.platform, "machine", lambda: "sparc")
    assert "Apple chip" in rv.cannot(tmp_path)


def test_an_engine_that_cannot_says_so_before_anything_is_read(it):
    it.able = lambda: False
    assert "Kokoro" in it.handle("Record a voice for you") and not it.state


@pytest.mark.parametrize("text", ["Delete your recorded voice", "Remove my recorded voice from this computer", "Forget the voice I recorded"])
def test_ways_to_delete_it(it, text):
    it.voice.here = it.voice.added = True
    assert "Which one" in it.handle("Delete my voice") and it.voice.here
    assert "Deleted" in it.handle(text) and not it.voice.here


def test_deleted_from_the_page_while_reading(it):
    begin(it)
    it.forget()
    assert not it.state and not it.listen.is_set()


def test_nobody_else_is_spoken_to_in_it():
    from jarvis.discord_call import _Words
    from jarvis.voice_out import StreamingSpeaker

    class Ready:
        ready = True

        def say(self, *a):
            return "copied"
    sp = StreamingSpeaker.__new__(StreamingSpeaker)
    sp.recorded, sp.in_recorded, sp.sample_rate = Ready(), True, 24000
    assert sp._in_recorded("Hello", 1.0) == "copied" and sp._in_recorded(_Words("Hello"), 1.0) is None


# ---------- an extra: only for those who ask for it ----------
def test_nothing_is_downloaded_before_a_yes_that_knew_the_price(it):
    said = it.handle("Record a voice for you")
    assert "2 gigabytes to download" in said and "gigabytes of memory" in said and "extra" in said
    it.handle("no")
    it.handle("Record a voice for you")
    it.handle("What's the weather?")
    assert not it.voice.fetches
    begin(it)
    until = time.time() + 5
    while not it.voice.fetches and time.time() < until:
        time.sleep(0.01)
    assert it.voice.fetches == 1


def test_gone_from_the_computer_it_is_asked_about_again(it):
    it.voice.here = True
    said = it.handle("Use my recorded voice")
    assert "gigabytes to download" in said and not it.chosen and not it.voice.fetches
    assert "Downloading" in it.handle("yes")
    done(it)
    assert it.voice.fetches == 1 and it.chosen == ["recorded"] and not it.voice.learnt and it.told


def test_starting_him_neither_downloads_nor_runs_anything(tmp_path, monkeypatch):
    """Not for those who never recorded a voice, nor for those who did and no longer have what speaks in it."""
    from jarvis.voice_out import KokoroSpeaker, StreamingSpeaker

    monkeypatch.setattr(rv.RecordedVoice, "fetch", lambda self: pytest.fail("a download"))
    monkeypatch.setattr(rv.RecordedVoice, "_start", lambda self: pytest.fail("a program"))
    for row in ({}, {"row": np.ones(rv.WIDTH, np.float32), "gain": 1.0, "made": 1.0}):
        v = rv.RecordedVoice(tmp_path / "r", None)
        v._voice = row
        sp = KokoroSpeaker.__new__(KokoroSpeaker)
        StreamingSpeaker.__init__(sp)
        for now in (False, True):
            sp.use_recorded(v, now)
        v.start()
        time.sleep(0.05)
        assert not sp.in_recorded and v._server is None and not v.folder.exists()
