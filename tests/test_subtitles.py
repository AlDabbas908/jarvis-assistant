"""Live subtitles (subtitles.py, subtitle_ears.py), with made-up sound and stand-ins for the model, the window and the program that listens."""
import io
import json
import subprocess
import sys
import threading
import time
import types

import numpy as np
import pytest

from jarvis import subtitle_ears as ears, subtitles
from jarvis.subtitles import LANGUAGES, SIZES, Subtitles, bare


# ---------- what is said ----------
class Proc:
    def __init__(self):
        self.stdin, self.lines, self.more, self.ended = io.BytesIO(), [], threading.Event(), False
        self.stdout = self
        self.stdin.close_ = self.stdin.close
        self.said = []
        proc = self

        class In:
            def write(self, b):
                proc.said.append(json.loads(b))

            def flush(self):
                pass

            def close(self):
                proc.end()
        self.stdin = In()

    def __iter__(self):
        while True:
            self.more.wait(5)
            while self.lines:
                yield json.dumps(self.lines.pop(0)).encode()
            if self.ended:
                return
            self.more.clear()

    def tell(self, **what):
        self.lines.append(what)
        self.more.set()

    def end(self):
        self.ended = True
        self.more.set()

    def wait(self, _):
        return 0

    def kill(self):
        self.end()


class Box:
    available = True

    def __init__(self):
        self.shown, self.hidden, self.closed = [], 0, False

    def _send(self, m):
        self.shown.append(m)

    def hide(self):
        self.hidden += 1

    def close(self):
        self.closed = True


class Game:
    def __init__(self):
        self.guarded, self.playing, self.captions = None, None, types.SimpleNamespace(allow=self.allow, anyway=set())

    def allow(self, game):
        assert game == self.guarded
        self.guarded = None

    def off_limits(self):
        return self.guarded


def make(tmp_path=None, **more):
    s = Subtitles(mac=False, ears=lambda: s.procs.append(Proc()) or s.procs[-1], screen=lambda: s.boxes.append(Box()) or s.boxes[-1], screens=lambda: 2,
                  file=tmp_path / "s.json" if tmp_path else None, **{"front": lambda: None, **more})
    s.procs, s.boxes, s.told = [], [], []
    s.tell = s.told.append
    return s


def until(what):
    end = time.monotonic() + 5
    while not what() and time.monotonic() < end:
        time.sleep(0.005)
    assert what()


def line(n, text, language="ja", done=True, sure=0.95, voice=3.0):
    return {"line": n, "text": text, "language": language, "done": done, "sure": sure, "voice": voice}


@pytest.mark.parametrize("said, want", [
    ("Turn on subtitles", "on"), ("Can you put English subtitles on this video, please?", "on"), ("Subtitle this anime", "on"), ("Translate this stream live", "on"),
    ("Translate what they're saying in this video", "on"), ("Subtitles from Japanese", "on"), ("Translate this Japanese film", "on"), ("Show captions for this video", "on"),
    ("Subtitles in Spanish", "into"), ("Turn on Arabic subtitles", "into"), ("Subtitles off", "off"), ("Turn off the subtitles", ""),  # none are on: the player's own
    ("Make the subtitles bigger", "bigger"), ("Put the subtitles on my other screen", "other"), ("Put the subtitles on this screen", "here"), ("Move the subtitles to the top", "top"),
    ("Subtitle the English too", "english"), ("Don't subtitle the English", "no english"), ("Why can't I see the subtitles?", "status"),
    # somebody else's
    ("Turn on captions", ""), ("Subtitles for your voice", ""), ("Turn on game captions", ""), ("Download subtitles for Dune", ""), ("Translate what he's saying", ""),
    ("Translate this page into French", ""), ("Translate this email", ""), ("Translate this", ""), ("Add subtitles to my video", ""), ("Put on a film with subtitles", ""),
    ("It's in Korean", ""), ("Show them anyway", ""), ("Interpret between English and Korean", ""), ("Make it bigger", ""),
])
def test_what_is_about_them(said, want):
    assert make()._wanted(bare(said)) == want


@pytest.mark.parametrize("said, want", [("Subtitles off", "off"), ("I don't need the subtitles anymore", "off"), ("Stop subtitling", "off"), ("It's all Greek", ""), ("It's Greek", "from el")])
def test_what_is_about_them_while_they_are_on(said, want):
    s = make()
    s.on = True
    assert s._wanted(bare(said)) == want


def test_a_long_remark_takes_no_time():
    began = time.perf_counter()
    for t in ("put subtitles on this video please now live again " * 12 + "and tell Omar", "the live english subtitles " * 40, "translate this video " * 30, "put subtitles " + "on this " * 9 + "zz", "put subtitles " + "on this " * 40 + "zz"):
        make()._wanted(bare(t))
    assert time.perf_counter() - began < 1


def test_on_and_off():
    s = make()
    assert "coming up" in s.handle("subtitle this, it's in Japanese") and s.on and s.language == "ja"
    until(lambda: any(m.get("language") == "ja" for m in s.procs[0].said))
    assert "on their way" in s.handle("subtitles on")
    s.procs[0].tell(ready="large", on="cuda")
    until(lambda: s.ready and s.boxes)
    assert s.state() == {"on": True, "text": "Subtitles on"} and s.boxes[0].shown[0]["subtitle"] == "Subtitles on"
    assert s.handle("subtitles off") == "Subtitles off, sir."
    assert not s.on and s.procs[0].ended and s.boxes[0].closed and s.state() == {"on": False, "text": ""}
    time.sleep(0.05)
    assert not s.told  # turned off by the user: nothing to say about it
    assert s.handle("stop the subtitles") is None  # they may mean the player's own


def test_a_download_is_told_of_once():
    s = make()
    s.handle("subtitles on")
    s.procs[0].tell(getting=3.1)
    until(lambda: s.told)
    assert "3.1 gigabytes" in s.told[0] and "Downloading" in s.state_text and "still downloading" in s.handle("are the subtitles on?")
    s.procs[0].tell(ready="large", on="cuda")
    until(lambda: len(s.told) == 2)
    assert "ready" in s.told[1]
    s.close()


def test_what_goes_wrong_is_said():
    s = make()
    s.handle("subtitles on")
    s.procs[0].tell(failed="sound", why="OSError")
    s.procs[0].end()
    until(lambda: s.told)
    assert "can't hear what this PC plays" in s.told[0] and not s.on


def test_it_is_started_again_once_it_has_worked_for_a_while():
    now = [0.0]
    s = make(clock=lambda: now[0])
    s.handle("subtitles from Korean")
    s.procs[0].tell(ready="large", on="cuda")
    until(lambda: s.ready)
    now[0] = 100.0
    s.procs[0].end()
    until(lambda: len(s.procs) == 2 and s.procs[1].said)
    assert s.on and not s.told and s.procs[1].said[0] == {"language": "ko"}
    s.procs[1].end()  # and at once again: no more
    until(lambda: s.told)
    assert "have stopped" in s.told[0] and not s.on


def test_he_and_games_are_passed_on():
    game, talks = Game(), [False]
    s = make(gaming=lambda: game)
    s.talking = lambda: talks[0]
    s.handle("subtitles on")
    talks[0], game.playing = True, "Hades"
    until(lambda: {"talking": True} in s.procs[0].said or {"talking": True, "gaming": True} in s.procs[0].said)
    until(lambda: any(m.get("gaming") for m in s.procs[0].said))
    s.close()


def showing(**more):
    s = make(**more)
    s.on = s.ready = True
    return s


def test_lines_as_they_come():
    now = [0.0]
    s = showing(clock=lambda: now[0])
    s.take(line(1, "The goat's...", done=False))
    s.take(line(1, "", done=False))  # nothing made of it this time: what is up stays
    s.take(line(1, "The goats came first."))
    now[0] = 2
    s.take(line(2, "Then", done=False))
    now[0] = 20
    s.take(line(3, "Much later"))
    assert [(m["before"], m["subtitle"]) for m in s.boxes[0].shown] == [("", "The goat's"), ("", "The goats came first."), ("The goats came first.", "Then"), ("", "Much later")]


def test_english_is_written_out_until_another_language_is_heard():
    s = showing()
    s.take(line(1, "Good evening.", "en"))
    s.take(line(2, "Mumble", "cy", sure=0.8))       # Whisper takes unclear English for Welsh
    s.take(line(3, "Yes", "ja", voice=0.5))         # too short to go by
    s.take(line(4, "Welcome.", "en"))
    s.take(line(5, "Where were you?", "ja"))
    s.take(line(6, "Dude, look at this.", "en"))    # a friend on a call
    assert [m["subtitle"] for m in s.boxes[0].shown] == ["Good evening.", "Mumble", "Yes", "Welcome.", "Where were you?"]
    assert "write out the English" in s.handle("Subtitle the English too")
    s.take(line(7, "Look out.", "en"))
    assert s.boxes[0].shown[-1]["subtitle"] == "Look out."
    s.handle("leave out the English")
    s.take(line(8, "Not this.", "en"))
    assert s.boxes[0].shown[-1]["subtitle"] == "Look out."


def test_a_line_that_turns_out_to_be_english_goes():
    s = showing()
    s._other = True
    s.take(line(1, "Hey", "de", done=False))
    s.take(line(1, "Hey, did you see that?", "en", done=False))
    assert s.boxes[0].hidden == 1 and len(s.boxes[0].shown) == 1


def test_size_and_place_are_kept(tmp_path):
    s = showing()
    s.file = tmp_path / "s.json"
    s.handle("make the subtitles bigger")
    s.handle("move the subtitles to the top")
    assert s.boxes[0].shown[-1]["size"] == 1.25 and s.boxes[0].shown[-1]["place"] == "top"
    again = make(tmp_path)
    assert (again.size, again.place, again.english, again.on) == (1.25, "top", None, False)
    for _ in SIZES:
        said = s.handle("bigger subtitles")
    assert "as big as they go" in said
    assert "other screen" in s.handle("move the subtitles to the other screen") and s.boxes[0].shown[-2] == {"move": "other"} and "subtitle" in s.boxes[0].shown[-1]
    s._screens = lambda: 1
    assert "only see one screen" in s.handle("move the subtitles to the other screen")


def test_the_language_is_changed_as_they_run():
    s = make()
    s.handle("subtitles on")
    assert s.handle("it's in Korean") == "Korean it is, sir." and s.procs[0].said[-1]["language"] == "ko"
    s.handle("work out the language yourself")
    assert s.language == ""
    s.close()
    assert set(LANGUAGES.values()) <= set("af sq am ar hy az bn bs bg yue ca zh hr cs da nl en et fa tl fi fr ka de el gu he hi hu is id it ja kn kk ko lv lt mk ms ml mr mn ne "
                                          "no pl pt pa ro ru sr sk sl so es sw sv ta te th tr uk ur uz vi cy".split())  # as Whisper calls them


def test_not_over_an_anti_cheat_unless_he_is_told():
    game = Game()
    game.guarded = "Valorant"
    s = make(gaming=lambda: game)
    assert "anti-cheat" in s.handle("subtitles on") and not s.on and not s.procs
    assert "coming up" in s.handle("show them anyway") and s.on
    s.ready, game.guarded = True, "Fortnite"  # another one is started meanwhile
    s.take(line(1, "Hello"))
    assert not s.boxes or not s.boxes[0].shown
    s.close()


def test_the_rule_holds_in_the_real_program(monkeypatch, tmp_path):
    """Game mode is made after the subtitles are, so they have to look it up."""
    monkeypatch.setattr(subtitles.games, "guarded", lambda game: True)
    brain = types.SimpleNamespace(gaming=None)
    s = subtitles.make_subtitles(types.SimpleNamespace(raw={}, codex={}, path=lambda p: tmp_path), brain)
    s.mac, s._front = False, lambda: None
    assert not s._game()
    brain.gaming = Game()
    brain.gaming.guarded = "Valorant"
    assert "anti-cheat" in s.handle("subtitles on") and not s.on


def test_the_rule_holds_with_game_mode_off(monkeypatch):
    monkeypatch.setattr(subtitles.games, "guarded", lambda game: game == "Valorant")
    front, now = [None], [100.0]
    s = make(front=lambda: front[0], clock=lambda: now[0])
    s.handle("subtitles on")
    s.ready = True
    s.take(line(1, "Hello"))
    assert s.boxes[0].shown
    front[0], now[0] = ("Valorant", 1), 102.0
    until(lambda: s.boxes[0].hidden)  # the line that was up goes by itself
    now[0] = 104.0
    s.take(line(2, "Hello again"))
    assert s.boxes[0].shown[-1]["subtitle"] == "Hello"
    s.close()
    assert "anti-cheat" in s.handle("subtitles on") and "coming up" in s.handle("show them anyway") and not s._game()
    s.close()


def test_what_waits_too_long_is_dropped():
    lines = ears.Lines(lambda x: np.zeros(len(x) // ears.CHUNK))
    lines._at = int(100 * ears.SECOND)
    for n, end in ((1, 40.0), (2, 70.0), (3, 95.0)):
        lines._ready.append(ears.Piece(n, np.zeros(ears.RATE * 12, np.float32), True, 9.0, end))
    assert lines.next().number == 3 and lines.next() is None


def test_where_they_cannot_be():
    mac = Subtitles(mac=True)
    assert mac.handle("turn on subtitles") is None  # the player's own
    assert "on a Mac" in mac.handle("put subtitles on this video") and not mac.here
    assert mac.handle("subtitles off") is None
    s = make()
    assert "ask me there" in s.handle("subtitles on", away=True) and not s.on
    assert "only write them in English" in s.handle("subtitles in French") and not s.on


def test_nothing_is_drawn_on_the_lock_screen():
    s = showing()
    s.covered = lambda: True
    s.take(line(1, "Hello"))
    assert not s.boxes


# ---------- the lines ----------
def spoken(*parts, step=ears.STEP):
    """Lines after (seconds, voice?) parts, and what the model was given: (when, piece). The voice detector goes by loudness."""
    lines, given = ears.Lines(lambda x: (np.abs(x.reshape(-1, ears.CHUNK)).max(1) > 0.1).astype(float), step), []
    for seconds, voice in parts:
        for _ in range(round(seconds * ears.SECOND)):
            lines.add(np.full(ears.CHUNK, 0.3 if voice else 0.0, np.float32))
            if piece := lines.next():
                given.append((lines.now, piece))
    return lines, given


def test_a_line_is_heard_as_it_grows_and_settled_at_a_pause():
    _, given = spoken((1, False), (3.5, True), (2, False))
    assert [p.done for _, p in given] == [False] * (len(given) - 1) + [True] and {p.number for _, p in given} == {1}
    assert given[0][0] == pytest.approx(1 + ears.FIRST - ears.LEAD + 0.03, abs=0.15)
    last_words, whole = given[-2], given[-1]
    assert last_words[0] == pytest.approx(4.5 + ears.BREATH, abs=0.1)  # what was said last, before it is known to be the end
    assert whole[0] == pytest.approx(5.2, abs=0.1) and whole[1].known  # so the model needn't hear it again
    assert whole[1].voice == pytest.approx(3.5, abs=0.1) and whole[1].end == pytest.approx(4.7, abs=0.1)


def test_a_cough_is_no_line():
    assert not [p for _, p in spoken((1, False), (0.15, True), (2, False))[1] if p.done]


def test_somebody_who_never_pauses():
    lines, given = spoken((30, True))
    done = [p for _, p in given if p.done]
    assert len(done) >= 2 and all(len(p.sound) <= ears.LONGEST * ears.RATE for p in done) and not any(p.known for p in done)
    whole = sum(len(p.sound) for p in done) + sum(map(len, lines._sound)) + len(lines._left)
    assert whole == pytest.approx(30 * ears.RATE, abs=ears.RATE)  # nothing is lost where it is cut


def test_lines_that_wait_are_heard_together():
    lines = ears.Lines(lambda x: (np.abs(x.reshape(-1, ears.CHUNK)).max(1) > 0.1).astype(float))
    for _ in range(6):
        lines.add(np.full(3 * ears.RATE, 0.3, np.float32))
        lines.add(np.zeros(ears.RATE, np.float32))
    first = lines.next()
    assert first.number == 6 and first.done and not first.known and len(first.sound) < ears.WHOLE * ears.RATE and lines.next() is None


def test_quiet_sound_is_made_louder_for_the_voice_detector():
    tops = []
    lines = ears.Lines(lambda x: tops.append(np.abs(x).max()) or np.zeros(len(x) // ears.CHUNK))
    for _ in range(10):
        lines.add(np.full(ears.CHUNK, 0.03, np.float32))
    assert tops[-1] == pytest.approx(0.5, abs=0.05)


# ---------- the model ----------
def piece(text, prob=-0.3, none=0.0, ratio=1.2):
    return types.SimpleNamespace(text=text, avg_logprob=prob, no_speech_prob=none, compression_ratio=ratio)


class Whisper:
    def __init__(self, likely, text="Hello."):
        self.likely, self.text, self.asked = likely, text, []

    def transcribe(self, sound, language=None, **options):
        self.asked.append(language)
        best = language or max(self.likely, key=self.likely.get)
        return iter([piece(self.text)]), types.SimpleNamespace(language=best, all_language_probs=None if language else list(self.likely.items()))


def test_the_language_spoken_until_now_is_believed_sooner():
    w = Whisper({"ja": 0.9, "ko": 0.05})
    t, sound = ears.Translator(w), np.zeros(ears.RATE)
    assert t(sound, True, 3) == ("Hello.", "ja", 0.9) and t.last == "ja"
    w.likely = {"ko": 0.5, "ja": 0.3}
    assert t(sound, False, 1)[1] == "ja" and w.asked == [None, None, "ja"]
    w.likely = {"ko": 0.95, "ja": 0.01}
    assert t(sound, True, 3)[1] == "ko" and t.last == "ko"
    t.language = "th"
    assert t(sound, True, 3)[1] == "th" and w.asked[-1] == "th"


@pytest.mark.parametrize("text, shown", [
    ("Thanks for watching!", ""), ("Please subscribe to the channel.", ""), ("[Music]", ""), ("♪ la la ♪", ""), ("...", ""), ("you", ""),
    ("Subtitles by the Amara.org community", ""), ("Thank you.", "Thank you."), ("You are late.", "You are late."), ("The end of the war came late, and nobody was ready for what it brought them all.", None),
    ("(laughs) Come in.", "Come in."), ("no, no, no, no, no", "no"), ("very, very good", "very, very good"),
])
def test_what_whisper_makes_up_is_left_out(text, shown):
    assert ears.tidy(text) == (text if shown is None else shown)


def test_circles_and_noise_are_left_out():
    assert ears.made_up(piece("a", ratio=3)) and ears.made_up(piece("a", prob=-2)) and ears.made_up(piece("a", prob=-1.2, none=0.9))
    assert not ears.made_up(piece("a", prob=-0.9, none=0.9))  # the first words of a line often look like this


@pytest.mark.parametrize("wanted, free, room, here, picked", [
    ("auto", 9000, 99, (), ("large", "cuda")), ("auto", 2000, 99, (), ("medium", "cuda")), ("auto", 1200, 99, (), ("small", "cuda")), ("auto", 0, 99, (), ("small", "cpu")),
    ("auto", 9000, 5, (), ("medium", "cuda")), ("auto", 9000, 5, ("large",), ("large", "cuda")), ("large", 0, 99, (), ("small", "cpu")), ("nonsense", 9000, 99, (), ("large", "cuda")),
])
def test_which_model(wanted, free, room, here, picked):
    assert ears.pick(wanted, free, room, lambda name: name in here) == picked


class Played:
    def __init__(self, *blocks):
        self.blocks = list(blocks)

    def read(self):
        return self.blocks.pop(0) if self.blocks else np.zeros(0, np.float32)


def test_silence_goes_on_when_windows_hands_nothing_over_and_he_is_left_out():
    now, stop, got = [0.0], threading.Event(), []
    lines = types.SimpleNamespace(add=got.append)
    turns = iter(range(100))

    class Stop:
        def wait(self, seconds):
            now[0] += 0.05
            return next(turns) >= 40
    ears.listen(Played(*[np.full(2205, 0.3, np.float32)] * 20), 44100, lines, threading.Lock(), Stop(), lambda: 0.2 < now[0] < 0.4, clock=lambda: now[0])
    sound = np.concatenate(got)
    assert len(sound) == pytest.approx(2 * ears.RATE, rel=0.12)  # two seconds, though only one was handed over
    at = lambda t: np.abs(sound[int(t * ears.RATE):int((t + 0.04) * ears.RATE)]).max()
    assert at(0.1) > 0.2 and at(0.3) < 0.01 and at(0.6) < 0.01 and at(0.9) > 0.2 and at(1.5) < 0.01


def test_a_piece_that_was_all_of_the_line_isnt_heard_twice():
    w, told, stop = Whisper({"ja": 0.9}), [], threading.Event()
    ready = [ears.Piece(1, np.zeros(ears.RATE), False, 2, 1), ears.Piece(1, np.zeros(ears.RATE), True, 2, 1, True)]
    lines = types.SimpleNamespace(next=lambda: ready.pop(0) if ready else stop.set(), _ready=[1], now=1.5)
    ears.work(lines, ears.Translator(w), threading.Lock(), stop, lambda **m: told.append(m))
    assert len(w.asked) == 1 and [m["done"] for m in told] == [False, True] and told[1]["text"] == "Hello." and told[0]["behind"] == 0.5


def test_the_program_sets_how_windows_sound_is_used_before_anything_imports_comtypes():
    """Without it the PC's sound never opens: "Cannot change thread mode after it is set" (seen on a real PC)."""
    code = ("import io, sys\n"
            "from jarvis import subtitle_ears as ears\n"
            "assert 'comtypes' not in sys.modules\n"
            "def load(*a): raise RuntimeError(f'flags {sys.coinit_flags}')\n"
            "ears.load, ears.Voices = load, lambda: None\n"
            "ears.main()\n")
    with subprocess.Popen([sys.executable, "-c", code], stdin=subprocess.PIPE, stdout=subprocess.PIPE) as ran:  # it ends once stdin does
        assert "flags 0" in json.loads(ran.stdout.readline())["why"]
