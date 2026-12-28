"""Voice out (streaming, interrupting) and barge-in, with fake audio devices."""
import sys
import threading
import time
import types

import numpy as np
import pytest

from jarvis import voice_in
from jarvis.voice_in import BargeIn, FRAME, Transcriber, is_echo, record_utterance
from jarvis.voice_out import StreamingSpeaker, SystemSpeaker, split_sentences


def test_split_sentences_keeps_short_pieces():
    parts = split_sentences("Good evening, sir. The suit is ready! Shall I " + "a, " * 120 + "end.")
    assert parts[0] == "Good evening, sir."
    assert parts[1] == "The suit is ready!"
    assert all(len(p) <= 220 for p in parts)


class FakeStream:
    """Stands in for sounddevice.OutputStream: writing takes as long as the audio lasts."""
    written = 0
    latency = 0.02

    def __init__(self, samplerate, **_):
        self.rate = samplerate

    def __enter__(self):
        return self

    def __exit__(self, *a):
        pass

    def write(self, piece):
        FakeStream.written += len(piece)
        time.sleep(len(piece) / self.rate)

    def abort(self):
        pass


class ToneSpeaker(StreamingSpeaker):
    sample_rate = 8000

    def synth(self, sentence):
        return np.full(int(self.sample_rate * 0.5), 0.2, dtype=np.float32)  # 0.5 s per sentence


def _fake_sounddevice(monkeypatch):
    monkeypatch.setitem(sys.modules, "sounddevice", types.SimpleNamespace(OutputStream=FakeStream))


def test_interrupt_stops_speech_fast_and_mutes_the_rest(monkeypatch):
    _fake_sounddevice(monkeypatch)
    s = ToneSpeaker()
    t = threading.Thread(target=s.say, args=("One. Two. Three. Four. Five. Six.",))
    t.start()
    until = time.time() + 5  # a busy computer takes a while to say the first of it
    while s.out_level() <= 0.1 and time.time() < until:
        time.sleep(0.01)
    assert s.speaking.is_set() and s.out_level() > 0.1
    started = time.time()
    s.interrupt()
    t.join(1)
    assert not t.is_alive() and time.time() - started < 0.5  # of 3 s of speech
    assert not s.speaking.is_set()
    FakeStream.written = 0
    s.say("This should not be heard.")
    assert FakeStream.written == 0
    s.resume()
    s.say("Back again.")
    assert FakeStream.written > 0


class FakeMic:
    def __init__(self):
        self.lock = threading.Lock()
        self.noise_floor = 80.0
        self.taps = []
        self.flushed = 0

    def add_tap(self, fn):
        self.taps.append(fn)

    def feed(self, frame):
        with self.lock:
            for tap in self.taps:
                tap(frame)

    def flush(self):
        self.flushed += 1


class FakeSpeaker:
    def __init__(self, level):
        self.speaking = threading.Event()
        self.level = level
        self.interrupted = False

    def out_level(self, window=0.3):
        return self.level if self.speaking.is_set() else 0.0

    def interrupt(self):
        self.interrupted = True


def frame_at(level, seed=0):
    """An 80 ms frame of noise with RMS `level` (0 to 1)."""
    rng = np.random.default_rng(seed)
    x = rng.standard_normal(FRAME)
    return (x / np.sqrt(np.mean(x ** 2)) * level * 32768).clip(-32767, 32767).astype(np.int16)


def _run(barge, mic, frames, gap=0.005):
    for i, lvl in enumerate(frames):
        mic.feed(frame_at(lvl, i))
        time.sleep(gap)
    time.sleep(0.1)


def test_jarvis_own_echo_does_not_interrupt():
    mic, spk = FakeMic(), FakeSpeaker(level=0.15)
    barge = BargeIn(mic, spk)
    spk.speaking.set()
    # Speakers feed back about 40% of the output level for 4 seconds, with some wobble.
    _run(barge, mic, [0.06 * (1 + 0.2 * np.sin(i)) for i in range(50)])
    assert not barge.triggered.is_set() and not spk.interrupted
    assert 0.25 < barge.echo_gain < 0.6  # learnt from the room


def test_user_talking_over_jarvis_interrupts_and_keeps_their_words():
    mic, spk = FakeMic(), FakeSpeaker(level=0.15)
    barge = BargeIn(mic, spk)
    spk.speaking.set()
    _run(barge, mic, [0.06] * 30)            # echo only: learn the room
    _run(barge, mic, [0.06 + 0.25] * 6)      # the user starts talking, much louder than the echo
    assert barge.triggered.is_set() and spk.interrupted
    _run(barge, mic, [0.2] * 5)              # they keep talking while Jarvis goes quiet
    heard = barge.take()
    assert len(heard) >= 7                    # the start of their sentence is kept
    assert not barge.triggered.is_set() and mic.flushed == 1


def test_no_monitoring_while_jarvis_is_quiet():
    mic, spk = FakeMic(), FakeSpeaker(level=0.15)
    barge = BargeIn(mic, spk)
    _run(barge, mic, [0.4] * 10)  # loud room, but Jarvis isn't talking
    assert not barge.triggered.is_set()


def test_record_utterance_carries_on_from_a_barge_in(monkeypatch):
    class Mic:
        noise_floor = 50.0

        def frames(self):
            for _ in range(8):
                yield frame_at(0.15)
            while True:
                yield frame_at(0.0005)

        def flush(self):
            raise AssertionError("a barge-in recording must not drop what was heard")

    prefix = [frame_at(0.2) for _ in range(5)]
    audio = record_utterance(Mic(), silence_seconds=0.4, prefix=prefix)
    assert audio is not None and len(audio) >= (5 + 8) * FRAME
    assert np.abs(audio[:FRAME]).max() > 0.1  # starts with the prefix


def test_wakeword_wait_returns_when_barge_in_fires():
    class Mic:
        def flush(self):
            pass

        def frames(self):
            while True:
                time.sleep(0.01)
                yield frame_at(0.01)

    ww = voice_in.WakeWord.__new__(voice_in.WakeWord)
    ww.model = types.SimpleNamespace(reset=lambda: None, predict=lambda f: {"hey_jarvis": 0.0})
    ww.threshold = 0.5
    stop = threading.Event()
    threading.Timer(0.1, stop.set).start()
    assert ww.wait(Mic(), stop=stop) is False


def test_a_second_wake_word_hears_for_itself_with_the_same_models():
    from collections import deque

    class Sound:
        def __init__(self):
            self.raw_data_buffer, self.session = deque([1], maxlen=160000), object()

        def reset(self):
            self.raw_data_buffer.clear()

    class Model:
        def __init__(self):
            self.preprocessor, self.session = Sound(), object()

        def reset(self):
            self.preprocessor.reset()

    one = voice_in.WakeWord.__new__(voice_in.WakeWord)
    one.model, one.threshold, one.lead = Model(), 0.4, deque()
    two = one.twin()
    assert two.threshold == 0.4 and two.model.session is one.model.session and two.model.preprocessor.session is one.model.preprocessor.session
    assert list(one.model.preprocessor.raw_data_buffer) == [1] and not two.model.preprocessor.raw_data_buffer
    two.model.preprocessor.raw_data_buffer.append(2)
    assert list(one.model.preprocessor.raw_data_buffer) == [1] and two.model.preprocessor.raw_data_buffer.maxlen == 160000


def test_the_voice_gives_the_graphics_card_its_memory_back(monkeypatch):
    from jarvis import voice_out

    class Options(dict):
        add_run_config_entry = dict.__setitem__

    monkeypatch.setitem(sys.modules, "onnxruntime", types.SimpleNamespace(RunOptions=Options))
    asked = []
    s = voice_out._GivesBack(types.SimpleNamespace(run=lambda *a: asked.append(a), get_providers=lambda: ["CUDAExecutionProvider"]))
    s.run(None, {"tokens": 1})
    assert asked == [(None, {"tokens": 1}, {"memory.enable_memory_arena_shrinkage": "gpu:0"})] and s.get_providers() == ["CUDAExecutionProvider"]


class _FakeInput:
    """sounddevice.InputStream stand-in: we push frames into the callback ourselves."""
    def __init__(self, callback, **_):
        self.callback = callback

    def start(self):
        pass

    def stop(self):
        pass

    def close(self):
        pass


def _mic_with(monkeypatch, room_frames):
    streams = []

    def make(**kw):
        streams.append(_FakeInput(**kw))
        return streams[-1]
    monkeypatch.setitem(sys.modules, "sounddevice", types.SimpleNamespace(InputStream=make))
    mic = voice_in.Microphone()
    push = lambda f: streams[0].callback(f.reshape(-1, 1), FRAME, None, None)
    for i, lvl in enumerate(room_frames):
        push(frame_at(lvl, i))
    return mic, push


def test_speaking_straight_away_is_heard(monkeypatch):
    """Regression: the noise floor used to be measured from the first 0.3 s of the
    recording, so talking at once made Jarvis take your voice for the room and go deaf."""
    mic, push = _mic_with(monkeypatch, [0.008] * 40)  # 3 s of a quiet room in standby
    assert mic.noise_floor < 400
    speech = [0.09] * 15 + [0.0005] * 30                # talk from 0.0 s, then pause

    def talk():
        time.sleep(0.05)  # recording has just started
        for i, lvl in enumerate(speech):
            push(frame_at(lvl, 100 + i))
            time.sleep(0.002)
    threading.Thread(target=talk, daemon=True).start()
    audio = record_utterance(mic, silence_seconds=0.6, start_timeout=1)
    assert audio is not None
    assert len(audio) >= 14 * FRAME  # nearly all of it, not just the end


def test_noise_floor_ignores_a_talker(monkeypatch):
    mic, _ = _mic_with(monkeypatch, [0.15] * 60)  # someone talking for 5 s
    assert mic.noise_floor <= voice_in.NOISE_CAP


def _speech(n, level, seed):
    """Loudness of n 80 ms frames of talking: syllables, with gaps between words and sentences."""
    rng = np.random.default_rng(seed)
    out = []
    while len(out) < n:
        out += list(level * rng.uniform(0.4, 1.0, rng.integers(3, 9))) + [0.0] * int(rng.integers(1, 6))
    return out[:n]


@pytest.mark.parametrize("seed", range(5))
@pytest.mark.parametrize("room", [0.1, 0.5, 1.2])
def test_echo_of_real_speech_with_gaps_never_interrupts(seed, room):
    barge = BargeIn(FakeMic(), FakeSpeaker(level=0.0))
    said, votes = _speech(400, 0.15, seed), []
    for i in range(5, 400):
        barge.speaker.speaking.set()
        barge.speaker.level = max(said[i - 4:i + 1])          # as out_level() does
        votes.append(barge._is_user(frame_at(said[i - 1] * room + 0.001, i), settling=i < 10))  # a frame late
        assert sum(votes[-6:]) < 3, i


@pytest.mark.parametrize("seed", range(5))
@pytest.mark.parametrize("room", [0.5, 1.0])
def test_a_louder_voice_gets_through_the_echo(seed, room):
    """The gaps between the user's words must not be learnt as a louder echo."""
    barge = BargeIn(FakeMic(), FakeSpeaker(level=0.0))
    barge.speaker.speaking.set()
    said, user, votes = _speech(200, 0.12, seed), _speech(200, 0.12 * room * 4, seed + 50), []
    for i in range(5, 72):  # the user starts at frame 60, so this gives them a second
        barge.speaker.level = max(said[i - 4:i + 1])
        level = np.hypot(said[i - 1] * room + 0.001, user[i - 60] if i >= 60 else 0)
        votes.append(barge._is_user(frame_at(level, i), settling=i < 10))
        if sum(votes[-6:]) >= 3:
            break
    assert i >= 60 and sum(votes[-6:]) >= 3


def test_a_false_alarm_teaches_it_the_room():
    barge = BargeIn(FakeMic(), FakeSpeaker(level=0.15))
    barge.speaker.speaking.set()
    barge.echo_gain = 0.1
    for i in range(4):
        barge._is_user(frame_at(0.12, i), False)
    barge._fire()
    assert barge.cut_in_levels["echo"] == pytest.approx(0.8, abs=0.05)
    barge.false_alarm()
    assert not barge._is_user(frame_at(0.12, 9), False)


@pytest.mark.parametrize("text,said,echo", [
    ("Right away", ["Right away, sir."], True), ("Righto-", ["Right away, sir."], True),
    ("send it", ["It's ready.", "Shall I send it?"], True), ("Yes", ["Yes, sir?"], False),
    ("no", ["Now or later?"], False), ("What about tomorrow?", ["It's 18 degrees today."], False),
    ("Haddad,", ["Petra is forecast to be around 5 degrees."], False), ("Right away", [], False),
])
def test_jarvis_recognises_his_own_words(text, said, echo):
    assert is_echo(text, said) is echo


def test_a_noise_does_not_become_a_name_from_the_notes():
    t = Transcriber.__new__(Transcriber)
    t.hotwords, calls = lambda: "Jarvis, Haddad, Dina", []
    t._hear = lambda audio, hot, before="": calls.append(hot) or ("Haddad," if hot else "")
    assert t._transcribe(None) == "" and len(calls) == 2
    t._hear = lambda audio, hot, before="": "Email Dina"
    assert t._transcribe(None) == "Email Dina"


def test_muting_mid_sentence_goes_quiet_and_unmuting_brings_him_back(monkeypatch):
    _fake_sounddevice(monkeypatch)
    s, muted = ToneSpeaker(), threading.Event()
    s.muted = muted.is_set
    FakeStream.written = 0
    t = threading.Thread(target=s.say, args=("One. Two. Three. Four. Five. Six.",))
    t.start()
    time.sleep(0.3)
    muted.set()
    t.join(1)
    assert not t.is_alive() and 0 < FakeStream.written < 0.6 * s.sample_rate  # of 3 s
    assert not s.last_interrupted  # muting isn't cutting in: the answer still counts as given
    muted.clear()
    FakeStream.written = 0
    s.say("Back again.")
    assert FakeStream.written > 0


def test_a_streamed_answer_is_still_written_out_while_muted(monkeypatch):
    _fake_sounddevice(monkeypatch)
    s, seen, made = ToneSpeaker(), [], []
    s.muted = lambda: True
    s.synth = lambda sentence: made.append(sentence) or np.zeros(80, dtype=np.float32)
    FakeStream.written = 0
    s.say(seen.append(p) or p for p in ["One.", "Two.", "Three."])
    assert seen == ["One.", "Two.", "Three."]
    assert not made and FakeStream.written == 0


def test_the_windows_voice_stops_at_the_next_sentence_when_muted(monkeypatch):
    engine = SystemEngine()
    s, said = system_voice(monkeypatch, engine), engine.words
    s.muted = lambda: len(said) >= 1
    try:
        s.say("One. Two. Three.")
    finally:
        s.close()
    assert said == ["One."]


def test_a_muted_microphone_passes_on_nothing_you_say(monkeypatch):
    mic, push = _mic_with(monkeypatch, [0.008] * 40)
    room, tapped = mic.noise_floor, []
    mic.add_tap(tapped.append)
    mic.muted = lambda: True
    mic.flush()
    for i in range(80):
        push(frame_at(0.2, i))
    assert not any(f.any() for f in tapped + mic.recent())
    assert mic._q.qsize() == 80 and not mic._q.get().any()  # silence keeps coming, so nothing waits for ever
    assert mic.noise_floor == room  # and isn't learnt as the room


def test_muting_while_talking_throws_away_what_was_said(monkeypatch):
    mic, push = _mic_with(monkeypatch, [0.008] * 40)
    muted = threading.Event()
    mic.muted = muted.is_set

    def talk():
        time.sleep(0.05)
        for i in range(60):
            if i == 10:
                muted.set()
            push(frame_at(0.2 if i < 30 else 0.0005, i))
            time.sleep(0.002)
    threading.Thread(target=talk, daemon=True).start()
    assert record_utterance(mic, silence_seconds=0.6, start_timeout=1) is None


def test_a_word_said_over_and_over_is_heard_again_without_the_names():
    """Whisper went round in circles on "Abbas!": "Abbas, Al-Saleh, Abba, Abba, Abba, ..." """
    said = {"Jarvis, Abbas": "Abbas, Al-Saleh, " + "Abba, " * 60, None: "Abbas!"}
    t = Transcriber.__new__(Transcriber)
    t.hotwords, t._hear = lambda: "Jarvis, Abbas", lambda audio, hot, before="": said[hot]
    assert t._transcribe(None) == "Abbas!"
    said[None] = "Go " + "Abba, " * 60 + "now"
    assert t._transcribe(None) == "Go Abba, now"
    said["Jarvis, Abbas"] = "No, no, no, stop"
    assert t._transcribe(None) == "No, no, no, stop"


def test_a_shush_stops_him_while_he_talks():
    from test_shush import frames, noise
    mic, spk = FakeMic(), FakeSpeaker(level=0.05)
    barge = BargeIn(mic, spk, wake=types.SimpleNamespace(heard=lambda f: False, name_said=False, forget=lambda: None, score=0.0), mode="wakeword")
    spk.speaking.set()
    _run(barge, mic, [0.001] * 10)
    for f in frames(noise(0.8, 1800, 7500, 0.08)):
        mic.feed(f)
        time.sleep(0.005)
    time.sleep(0.1)
    assert barge.shushed and barge.triggered.is_set() and spk.interrupted


def test_a_graphics_card_that_fails_does_not_make_him_deaf_to_his_name(monkeypatch):
    """Without NVIDIA's libraries it only fails once something is heard, and the first thing heard is his name."""
    t = voice_in.Transcriber.__new__(voice_in.Transcriber)
    t.device, t.model = "auto", "card"

    def hear(audio, hot, before=""):
        if t.model == "card":
            raise RuntimeError("Library cublas64_12.dll is not found")
        return "Jarvis"
    t._hear, t._load = hear, lambda device: "processor"
    assert t.plain(np.zeros(10)) == "Jarvis" and t.device == "cpu"


class SystemEngine:
    """Like the built-in voice, it has to be driven from the thread that opened it."""
    def __init__(self, hold=False):
        self.hold, self.busy = hold, False
        self.started, self.stopped = threading.Event(), threading.Event()
        self.calls, self.words = [], []

    def record(self):
        self.calls.append(threading.get_ident())

    def getProperty(self, key):
        self.record()
        return 160

    def setProperty(self, key, value):
        self.record()
        self.rate = value

    def say(self, words):
        self.record()
        self.words.append(words)
        self.busy = True
        self.started.set()

    def startLoop(self, driver):
        self.record()
        assert driver is False

    def iterate(self):
        self.record()
        self.busy = self.hold

    def isBusy(self):
        self.record()
        return self.busy

    def stop(self):
        self.record()
        self.stopped.set()
        self.busy = False

    def endLoop(self):
        self.record()

    def runAndWait(self):
        self.record()
        if self.hold:
            self.stopped.wait(2)


def system_voice(monkeypatch, *engines):
    given = iter(engines)

    def open_one():
        engine = next(given)
        engine.record()
        return engine
    monkeypatch.setitem(sys.modules, "pyttsx3", types.SimpleNamespace(init=open_one, Engine=open_one))
    return SystemSpeaker(speed=1.25)


def test_system_voice_has_one_owner_for_setup_and_concurrent_callers(monkeypatch):
    engine = SystemEngine()
    s = system_voice(monkeypatch, engine)
    try:
        jobs = [threading.Thread(target=s.say, args=(word,)) for word in ("First.", "Second.")]
        for job in jobs:
            job.start()
        for job in jobs:
            job.join(3)
            assert not job.is_alive()
        assert sorted(engine.words) == ["First.", "Second."] and engine.rate == 200
        assert len(set(engine.calls)) == 1 and engine.calls[0] not in [threading.get_ident(), *(t.ident for t in jobs)]
    finally:
        s.close()


def test_system_voice_stops_on_its_own_thread_even_if_resumed_at_once(monkeypatch):
    engine, fresh = SystemEngine(hold=True), SystemEngine()
    s = system_voice(monkeypatch, engine, fresh)
    captions, began = [], []
    s.on_sentence = captions.append
    job = threading.Thread(target=s.say, args=("First. Left over.", began.append))
    job.start()
    try:
        assert engine.started.wait(3) and s.interruptible and s.speaking.is_set()
        s.interrupt()
        assert s.last_interrupted
        s.say("Muted.")
        s.resume()
        job.join(1)
        assert engine.stopped.is_set() and not job.is_alive() and not s.speaking.is_set()
        s.say("Back.", began.append)
        # Windows tells late that the cut sentence is over. On the same engine the next one would take that for its own end.
        assert engine.words == ["First."] and fresh.words == ["Back."] and captions == began == ["First.", "Back."]
        assert len(set(engine.calls + fresh.calls)) == 1
    finally:
        engine.stopped.set()
        job.join(3)
        s.close()


def test_stopping_one_caller_cancels_other_speech_already_queued(monkeypatch):
    engine = SystemEngine(hold=True)
    s = system_voice(monkeypatch, engine)
    queued = threading.Event()
    first = threading.Thread(target=s.say, args=("One.",))
    second = threading.Thread(target=s.say, args=("Two.",))
    first.start()
    try:
        assert engine.started.wait(3)
        put = s._queue.put

        def enqueue(job):
            put(job)
            queued.set()

        monkeypatch.setattr(s._queue, "put", enqueue)
        second.start()
        assert queued.wait(3)
        s.stop()
        s.resume()
        first.join(2)
        second.join(2)
        assert not first.is_alive() and not second.is_alive()
        assert engine.words == ["One."] and engine.stopped.is_set()
    finally:
        s.close()


def test_stuck_system_voice_is_reopened_for_the_next_sentence(monkeypatch):
    from jarvis import voice_out

    first, second = SystemEngine(hold=True), SystemEngine()
    clock = [0]
    monkeypatch.setattr(voice_out, "time", types.SimpleNamespace(monotonic=lambda: clock[0]))
    first.iterate = lambda: clock.__setitem__(0, clock[0] + 120)
    s = system_voice(monkeypatch, first, second)
    try:
        s.say("First. Next.")
        assert first.stopped.is_set() and first.words == ["First."] and second.words == ["Next."]
    finally:
        s.close()


def test_stalled_write_gives_up_the_stream_before_reopening(monkeypatch):
    from jarvis import voice_out

    events, released = [], threading.Event()
    monkeypatch.setattr(voice_out, "OUTPUT_GRACE", 0.05, raising=False)

    class Blocked(FakeStream):
        def __enter__(self):
            self.bad = not events
            events.append("open")
            return self

        def write(self, piece):
            if self.bad:
                released.wait(2)
                self.bad = False
            else:
                events.append(len(piece))

        def abort(self):
            events.append(("abort", voice_out.PLAYING.locked()))
            released.set()

        def __exit__(self, *args):
            events.append(("closed", voice_out.PLAYING.locked()))

    monkeypatch.setitem(sys.modules, "sounddevice", types.SimpleNamespace(OutputStream=Blocked))
    s = ToneSpeaker()
    s.use_mic(lambda: events.append("restart"))
    started = []
    s.say("One. Two.", started.append)
    assert events[:4] == ["open", ("abort", True), ("closed", True), "open"]
    assert "restart" not in events and not voice_out.PLAYING.locked()
    assert started == ["One.", "Two."] and sum(n for n in events if isinstance(n, int)) == s.sample_rate


def test_slow_sentence_reopens_without_replaying_completed_blocks(monkeypatch):
    from jarvis import voice_out

    clock, opened, written = [0], [], []
    monkeypatch.setattr(voice_out, "time", types.SimpleNamespace(monotonic=lambda: clock[0], time=time.time))

    class Slow(FakeStream):
        def __enter__(self):
            opened.append(self)
            return self

        def write(self, piece):
            written.append(len(piece))
            clock[0] += 1 if len(opened) == 1 else len(piece) / self.rate
    monkeypatch.setitem(sys.modules, "sounddevice", types.SimpleNamespace(OutputStream=Slow))
    speaker = ToneSpeaker()
    speaker.say("One. Two.")
    assert len(opened) == 2 and sum(written) == speaker.sample_rate


def test_main_voice_never_borrows_the_setup_threads_cached_engine(monkeypatch):
    cached, fresh = SystemEngine(), SystemEngine()
    monkeypatch.setitem(sys.modules, "pyttsx3", types.SimpleNamespace(init=lambda: cached, Engine=lambda: fresh))
    s = SystemSpeaker()
    try:
        s.say("Ready.")
        assert not cached.calls and fresh.words == ["Ready."]
    finally:
        s.close()


def test_a_missing_system_voice_still_falls_back_to_text(monkeypatch):
    from jarvis.voice_out import SilentSpeaker, make_speaker

    def unavailable():
        raise OSError("no voice")

    monkeypatch.setitem(sys.modules, "pyttsx3", types.SimpleNamespace(init=unavailable, Engine=unavailable))
    assert isinstance(make_speaker({"tts_engine": "system"}, str), SilentSpeaker)


def test_portaudio_waits_until_a_stalled_output_is_closed_and_other_sounds_are_over(monkeypatch):
    from jarvis import voice_out

    events = []

    class Device(FakeStream):
        def __enter__(self):
            events.append("open")
            return self

        def write(self, piece):
            raise TimeoutError("stalled")

        def __exit__(self, *args):
            events.append("close")
    monkeypatch.setitem(sys.modules, "sounddevice", types.SimpleNamespace(OutputStream=Device))
    s = ToneSpeaker()
    s.use_mic(lambda: events.append(("restart", voice_out.PLAYING.locked())))
    with voice_out.HIS.playing():
        s.say("One.")
    assert events == ["open", "close"] * 2
    events.clear()
    s._looked = -1e9
    s.say("Two.")
    assert events == ["open", "close"] * 2 + [("restart", True), "open", "close"]


def test_interrupted_system_voice_does_not_wait_for_another_word(monkeypatch):
    s = system_voice(monkeypatch, SystemEngine())
    try:
        words = iter(["Wait."])
        s.stop()
        s.say(words)
        assert list(words) == ["Wait."]
    finally:
        s.close()


def test_system_voice_pumps_mac_completion_events_on_the_speaking_thread(monkeypatch):
    from jarvis import voice_out

    engine, pumped = SystemEngine(hold=True), []
    clock = [0]

    def pump(until):
        pumped.append(threading.get_ident())
        engine.busy = False

    loop = types.SimpleNamespace(runUntilDate_=pump)
    foundation = types.SimpleNamespace(NSRunLoop=types.SimpleNamespace(currentRunLoop=lambda: loop),
                                       NSDate=types.SimpleNamespace(dateWithTimeIntervalSinceNow_=float))
    monkeypatch.setitem(sys.modules, "Foundation", foundation)
    monkeypatch.setattr(voice_out, "IS_MAC", True)
    monkeypatch.setattr(voice_out, "time", types.SimpleNamespace(monotonic=lambda: clock[0]))
    engine.iterate = lambda: clock.__setitem__(0, clock[0] + 2)
    s = system_voice(monkeypatch, engine)
    try:
        s.say("Ready.")
        assert pumped == [engine.calls[0]] and not engine.stopped.is_set()
    finally:
        s.close()


@pytest.mark.parametrize("during", ["open", "say"])
def test_native_voice_call_cannot_hold_the_caller(monkeypatch, during):
    from jarvis import voice_out

    gate = threading.Event()
    monkeypatch.setattr(voice_out, "OUTPUT_GRACE", 0.05)
    engine = SystemEngine()
    try:
        if during == "open":
            monkeypatch.setattr(SystemSpeaker, "_open", lambda self: gate.wait(2) or engine)
            with pytest.raises(TimeoutError):
                SystemSpeaker()
        else:
            engine.iterate = lambda: gate.wait(2)
            s = system_voice(monkeypatch, engine)
            try:
                s.say("X")
                assert s.last_interrupted
            finally:
                gate.set()
                s.close()
    finally:
        gate.set()
