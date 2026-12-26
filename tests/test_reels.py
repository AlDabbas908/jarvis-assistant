"""The week's highlight reel (reels.py), its cut (reel_video.py) and its music (reel_music.py). The clips are made here, and no model is asked."""
import json
import os
import time
import types
from datetime import datetime
from fractions import Fraction
from pathlib import Path

import numpy as np
import pytest

from jarvis import clip_video, reel_music, reel_video
from jarvis.actions.pc import ActionError
from jarvis.reel_music import RATE
from jarvis.reels import Reels, understand
from jarvis.replays import _Later

NOW = datetime(2026, 12, 25, 18, 0)  # a Friday


def make(tmp_path, **k):
    k.setdefault("work", Work())
    return Reels(folder=tmp_path / "Highlight reels", small=tmp_path / "small", homes=lambda: [tmp_path / "Videos"], songs=tmp_path / "Music", path=tmp_path / "reels.json", now=lambda: NOW, **k)


class Work:
    """In place of the video program."""

    def __init__(self):
        self.looked, self.made, self.before = [], [], lambda what: None

    def __call__(self, args):
        self.before(args[0])
        if args[0] == "look":
            self.looked.append(Path(args[1]).name)
            if "broken" in args[1]:
                raise ValueError("no")
            return {"seconds": 30.0, "from": 0.0, "moments": [{"at": 20.0, "score": 1.0}]}
        job = json.loads(Path(args[1]).read_text(encoding="utf-8"))
        self.made.append(job)
        Path(args[2]).write_bytes(b"reel")
        return {"seconds": float(job["target"]), "shots": [{"path": m["path"], "at": m["at"]} for m in job["moments"]]}


def saved(tmp_path, game="Rocket League", day=24, hour=21, folder=None, month=12):
    at = datetime(2026, month, day, hour, 3, 11)
    path = tmp_path / "Videos" / (game if folder is None else folder) / f"{game} {at:%Y-%m-%d %H.%M.%S}.mp4"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"clip")
    os.utime(path, (at.timestamp(),) * 2)
    return path


def finished(it, seconds=5):
    end = time.time() + seconds
    while it.busy() and time.time() < end:
        time.sleep(.01)
    return it.jobs[-1]


# ---------- what is asked for ----------
@pytest.mark.parametrize("said, wanted", [
    ("make my highlight reel", {}), ("make this week's highlight reel", {"when": "week"}), ("make a montage of my best clips", {}), ("cut my best clips together", {}),
    ("make me a one minute highlight reel of last week with calm music", {"long": 60, "when": "before", "mood": "calm"}), ("turn this week's clips into a montage", {"when": "week"}),
    ("make a highlight reel of my Rocket League clips from last week", {"game": "Rocket League", "when": "before"}), ("create a highlight reel to Believer", {"song": "Believer"}),
    ("make me a highlight reel without the game sound", {"quiet": True}), ("make my highlight reel without music", {"mute": True}), ("make a highlight reel with this song", {"picked": True}),
    ("make a weekly highlight reel cut to the beat of heavy music", {"when": "week", "mood": "heavy"}), ("make my highlight reel and send it to Omar", {"send": True})])
def test_he_understands(said, wanted):
    got = understand(said)
    assert got and {k: v for k, v in got.items() if k not in ("sure", "clips", "beat") and v} == wanted


@pytest.mark.parametrize("said", ["make me a reel", "make a video about cats", "show me the highlights", "get me the match highlights", "make my week better", "put my clips in a folder", "clip that",
                                  "break down my last clip", "make me slides about the week's highlights", "make it shorter", "send it to Omar", "play something calmer"])
def test_other_things_are_left_alone(tmp_path, said):
    it = make(tmp_path)
    assert understand(said) is None and it.handle(said) is None


def test_a_montage_of_something_else_is_not_his(tmp_path):
    it = make(tmp_path)
    saved(tmp_path)
    assert it.handle("make a montage of my holiday photos") is None and not it.jobs
    assert "Rocket League" in it.handle("make a Rocket League montage")


# ---------- which clips ----------
def test_only_that_weeks_and_only_games(tmp_path):
    it = make(tmp_path)
    mine = [saved(tmp_path, day=20), saved(tmp_path, "Valorant", 24), saved(tmp_path, day=25, hour=1)]
    saved(tmp_path, day=15)
    saved(tmp_path, "Google Chrome", 24)
    saved(tmp_path, "Family video", 24, folder="")  # loose in the folder, so it could be anything
    span = it._span("week")
    assert it.clips(*span[:2]) == mine
    assert [p.parent.name for p in it.clips(*span[:2], "valorant")] == ["Valorant"]
    before = it._span("before")
    assert (before[0].day, before[1].day) == (14, 21) and [p.stem[-19:-9] for p in it.clips(*before[:2])] == ["2026-12-15", "2026-12-20"]
    assert [p.stem[-19:-9] for p in it.clips(*it._span("yesterday")[:2])] == ["2026-12-24", "2026-12-25"]  # one in the morning is still last night


def test_with_no_clips_he_says_so(tmp_path):
    it = make(tmp_path)
    assert "can't find any clips from this week" in it.handle("make my highlight reel") and not it.jobs
    assert "haven't made you a highlight reel" in it.handle("show me my highlight reel")


# ---------- from asking to having it ----------
@pytest.fixture
def ready(tmp_path):
    it = make(tmp_path)
    it.clips_there = [saved(tmp_path, day=22), saved(tmp_path, "Valorant", 23), saved(tmp_path, day=24)]
    it.opened, it.kept = [], []
    it.opener, it.did = it.opened.append, lambda what, files: it.kept.append((what, files))
    assert "your 3 clips from this week" in it.handle("make my highlight reel")
    finished(it)
    return it


def test_it_is_made_told_and_shown(ready):
    job = ready.jobs[0]
    assert job["state"] == "done" and Path(job["file"]).read_bytes() == b"reel" and Path(job["file"]).name == "Highlights of this week 2026-12-25.mp4"
    assert ready.work.looked == [p.name for p in ready.clips_there] and [p.read_bytes() for p in ready.clips_there] == [b"clip"] * 3
    said = []
    ready.announce = lambda text, card: said.append(text)
    ready.tell(), ready.tell()
    assert len(said) == 1 and "45 seconds, with 3 moments" in said[0]
    assert "Here's" in ready.handle("show me my highlight reel") and ready.opened == [job["file"]]
    assert ready.kept == [("made your highlight reel", [Path(job["file"])])]
    assert ready.handle("play it") is None and "Here's" in ready.handle("play it", fresh=True)


@pytest.mark.parametrize("said, check", [
    ("make it shorter", lambda j: j["target"] == 29), ("make it a minute long", lambda j: j["target"] == 60), ("make it 30 seconds", lambda j: j["target"] == 30), ("calmer music", lambda j: j["music"]["style"] == "calm"),
    ("different music", lambda j: j["music"]["style"] == "heavy"), ("without the game sound", lambda j: not j["game"]), ("no music", lambda j: j["music"]["none"] and j["game"]),
    ("leave out the second one", lambda j: [Path(m["path"]).parent.name for m in j["moments"]] == ["Rocket League"] * 2), ("take out the Valorant one", lambda j: len(j["moments"]) == 2)])
def test_changes(ready, said, check):
    assert ready.handle(said) is None  # not when something else was talked about
    first = Path(ready.jobs[0]["file"])
    assert "cut it again" in ready.handle(said, fresh=True)
    job = finished(ready)
    assert check(ready.work.made[-1]) and len(ready.work.looked) == 3  # it doesn't go through the clips again
    assert first.is_file() and Path(job["file"]).name.endswith("(2).mp4")


def test_what_a_change_cannot_do(ready):
    assert "only 3 shots" in ready.handle("leave out the eighth one", fresh=True) and "isn't in there" in ready.handle("take out the Minecraft clips", fresh=True)
    assert "in there already" in ready.handle("keep the game sound", fresh=True) and len(ready.jobs) == 1


def test_a_breakdown_says_what_was_good(tmp_path):
    it = make(tmp_path)
    a, b = saved(tmp_path, day=23), saved(tmp_path, day=24)
    it.replays = types.SimpleNamespace(clips=None, jobs=[{"state": "done", "name": str(a.resolve()), "moments": [{"at": 21.0, "kind": "good"}]}, {"state": "done", "name": str(b.resolve()), "moments": [{"at": 21.0, "kind": "mistake"}]}])
    it.handle("make my highlight reel")
    assert [m["score"] for m in finished(it)["moments"]] == [1.5, .6]


def test_a_clip_that_cannot_be_read_does_not_cost_the_rest(tmp_path):
    it = make(tmp_path)
    saved(tmp_path, "broken", 23), saved(tmp_path, day=24)
    it.handle("make my highlight reel")
    assert finished(it)["state"] == "done" and len(it.work.made[0]["moments"]) == 1


def test_nothing_in_the_clips(tmp_path):
    it = make(tmp_path, work=lambda args: {"seconds": 9, "from": 0, "moments": []})
    saved(tmp_path)
    it.handle("make my highlight reel")
    assert finished(it)["state"] == "failed" and "stood out" in it._tell(it.jobs[0]) and it.handle("make it shorter", fresh=True) is None


# ---------- games come first ----------
def test_it_waits_for_the_game(tmp_path):
    it = make(tmp_path)
    saved(tmp_path)
    it.game = lambda: "Valorant"
    assert "once you're out of the game" in it.handle("make my highlight reel")
    it._due()
    assert it.jobs[0]["state"] == "waiting" and not it.work.looked
    it.game = lambda: ""
    it._due()
    assert finished(it)["state"] == "done"


def test_a_game_that_starts_puts_it_off(tmp_path):
    it = make(tmp_path)
    saved(tmp_path)

    def starts(what):
        if what == "make" and not it.game():
            it.game = lambda: "Valorant"
            raise _Later()
    it.work.before = starts
    it.handle("make my highlight reel")
    job = finished(it, 1)
    assert job["state"] == "waiting" and job["tries"] == 0 and job["moments"] and not list((tmp_path / "Highlight reels").glob("*"))


def test_cancelling(tmp_path):
    it = make(tmp_path)
    it._go = lambda: None
    saved(tmp_path)
    it.handle("make my highlight reel")
    assert "already cutting" in it.handle("make a highlight reel of last week") or "can't find" in it.handle("make a highlight reel of last week")
    assert "dropped" in it.handle("cancel the highlight reel") and not it.jobs and "not cutting" in it.handle("cancel the highlight reel")


# ---------- getting it to somebody ----------
def test_it_is_sent_only_when_asked_and_after_a_yes(ready, monkeypatch):
    asked = []
    monkeypatch.setattr("jarvis.reels.send_clip", lambda runner, clip, who, app, small, playing: asked.append((clip.called, who, app, small().read_bytes())) or "Shall I send it?")
    ready.video = types.SimpleNamespace(shrink_quietly=lambda src, dst, mb: (dst.parent.mkdir(parents=True, exist_ok=True), dst.write_bytes(b"small")))
    assert "switched off" in ready.handle("send my highlight reel to Omar")
    ready.runner = types.SimpleNamespace(messages=True)
    assert ready.handle("send it to Omar") is None and not asked
    assert ready.handle("send my highlight reel to Omar on WhatsApp") == "Shall I send it?" and ready.handle("send it to Sara", fresh=True)
    assert asked == [("your highlight reel", "Omar", "whatsapp", b"small"), ("your highlight reel", "Sara", "", b"small")]
    assert "one person" in ready.handle("send my highlight reel to the boys") and "Who to" in ready.handle("post my highlight reel on TikTok") and len(asked) == 2


def test_make_it_and_send_it_does_not_send_it(tmp_path, monkeypatch):
    monkeypatch.setattr("jarvis.reels.send_clip", lambda *a, **k: pytest.fail("sent"))
    it = make(tmp_path)
    saved(tmp_path)
    assert "won't send it by myself" in it.handle("make my highlight reel and send it to Omar") and finished(it)["state"] == "done"


# ---------- songs of their own ----------
def test_a_song_by_name(tmp_path):
    it = make(tmp_path)
    saved(tmp_path)
    assert "Spotify's songs can't" in it.handle("make a highlight reel to Night Drive") and not it.jobs
    (tmp_path / "Music" / "Some Band").mkdir(parents=True)
    song = tmp_path / "Music" / "Some Band" / "03 Night Drive.mp3"
    song.write_bytes(b"")
    assert it.handle("make a highlight reel to Night Drive") and finished(it)["music"] == {"file": str(song)}
    with pytest.raises(ActionError):
        it._music({"picked": True})


# ---------- the cut ----------
def moments(n, at=20.0, seconds=30.0):
    return [{"path": str(i), "at": at, "score": 1 - i / 100, "from": 0.0, "seconds": seconds, "made": -i} for i in range(n)]


@pytest.mark.parametrize("n, seconds", [(1, 45), (3, 45), (8, 45), (30, 45), (5, 15), (40, 180)])
def test_the_plan(n, seconds):
    for beat in (60 / s.bpm for s in reel_music.STYLES.values()):
        shots = reel_video.plan(moments(n), seconds, beat)
        assert shots and sum(s.beats for s in shots) * beat <= seconds * 1.12
        assert shots[-1].path == "0" and (n == 1 or shots[0].path == "1")  # the best last, the next best first
        assert [int(s.path) for s in shots[1:-1]] == sorted((int(s.path) for s in shots[1:-1]), reverse=True)  # the rest as they were played
        assert [s.first for s in shots] == [sum(x.beats for x in shots[:i]) for i in range(len(shots))]
        for s in shots:
            assert abs(s.start + s.lead * beat - s.peak) < 1e-6 and s.start >= -.01 and s.start + s.beats * beat <= 30.01


def test_moments_near_the_ends_and_in_one_clip():
    beat = 60 / 128
    for at in (1.0, 29.3):
        s = reel_video.plan(moments(1, at), 45, beat)[0]
        assert 0 <= s.start + .01 and s.start + s.beats * beat <= 30.01
    same = [{**m, "path": "a", "at": at} for m, at in zip(moments(2), (10.0, 20.0))]
    one, two = sorted(reel_video.plan(same, 45, beat), key=lambda s: s.start)
    assert one.start + one.beats * beat <= two.start + 1e-6  # nothing is seen twice
    assert reel_video.plan(moments(1, .5, 1.0), 45, beat) == []


# ---------- the music ----------
@pytest.mark.parametrize("style", reel_music.STYLES)
def test_the_beat_of_his_tunes(style):
    sound, times = reel_music.tune(style, 7, 48, [8, 40])
    beat = 60 / reel_music.STYLES[style].bpm
    assert len(times) == 49 and abs(times[-1] - 48 * beat) < 1e-6 and .3 < np.abs(sound).max() < 1 and np.isfinite(sound).all()

    def level(a, b):
        return np.sqrt((sound[int(times[a] * RATE):int(times[b] * RATE)] ** 2).mean())
    assert level(8, 12) > 1.25 * level(4, 8) and level(40, 44) > 1.25 * level(36, 40)  # it builds up to both
    assert not np.array_equal(sound, reel_music.tune(style, 8, 48, [8, 40])[0]) and np.array_equal(sound, reel_music.tune(style, 7, 48, [8, 40])[0])
    heard, levels = reel_music.hear_beats(sound)
    assert abs(np.median(np.diff(heard)) - beat) < .01 and len(levels) == len(heard) - 1


def test_the_beat_of_a_song():
    song, times = reel_music.tune("fast", 3, 96, [32, 80])
    late = .37
    heard, levels = reel_music.hear_beats(np.concatenate([np.zeros((int(late * RATE), 2), np.float32), song]))
    off = [min(abs(h - late - t) for t in times) for h in heard]
    assert np.percentile(off, 90) < .025
    first = reel_music.best_part(levels, 32, 8)
    assert min(abs(heard[first + 8] - late - times[d]) for d in (32, 80)) < .05  # it starts eight beats before the song opens up
    with pytest.raises(ValueError):
        reel_music.hear_beats(np.zeros((RATE * 20, 2), np.float32))
    with pytest.raises(ValueError):
        reel_music.best_part(levels, 500, 8)


# ---------- the video itself ----------
def film(path, seconds, bang, width=320, height=180, fps=30, sound=True):
    """A clip in which the picture goes white and something is loud at `bang`."""
    import av

    with av.open(str(path), "w") as f:
        v = f.add_stream("libx264", rate=fps, options={"preset": "ultrafast"})
        c = v.codec_context
        c.width, c.height, c.pix_fmt = width, height, "yuv420p"
        a = f.add_stream("aac", rate=RATE, layout="stereo") if sound else None
        for n in range(int(seconds * fps)):
            y = np.full((height * 3 // 2, width), 128, np.uint8)
            y[:height] = 230 if 0 <= n / fps - bang < .2 else 40 + (np.arange(width) + n) % 40
            frame = av.VideoFrame.from_ndarray(y, format="yuv420p")
            frame.pts, frame.time_base = n, Fraction(1, fps)
            f.mux(v.encode(frame))
        f.mux(v.encode())
        if a:
            t = np.arange(int(seconds * RATE)) / RATE
            noise = np.random.default_rng(1).standard_normal(len(t)) * (.01 + .25 * (t >= bang) * np.exp(-5 * np.maximum(0, t - bang)))
            wave = np.stack([noise, noise]).astype(np.float32)
            for i in range(0, len(t) - 1023, 1024):
                piece = av.AudioFrame.from_ndarray(np.ascontiguousarray(wave[:, i:i + 1024]), format="fltp", layout="stereo")
                piece.sample_rate, piece.pts, piece.time_base = RATE, i, Fraction(1, RATE)
                f.mux(a.encode(piece))
            f.mux(a.encode())


@pytest.fixture(scope="module")
def films(tmp_path_factory):
    folder = tmp_path_factory.mktemp("films")
    out = [(folder / "a.mp4", 9.0, {}), (folder / "b.mp4", 11.5, {"fps": 60}), (folder / "c.mp4", 7.0, {"width": 240, "sound": False})]
    for path, bang, k in out:
        film(path, 14, bang, **k)
    return [(p, bang) for p, bang, _ in out]


def test_he_finds_what_happened(films):
    for path, bang in films:
        found = reel_video.look(path)["moments"]
        assert abs(found[0]["at"] - bang) < (.2 if path.stem == "c" else .05), path.name


@pytest.mark.parametrize("own", [True, False])
def test_each_moment_lands_on_the_beat(films, tmp_path, own):
    import av

    music = {"style": "fast", "seed": 4}
    if not own:  # a song file, whose beat he has to hear
        song = clip_song(tmp_path / "song.wav")
        music = {"file": str(song)}
    before = [p.read_bytes() for p, _ in films]
    job = {"moments": [{"path": str(p), "at": bang, "score": 1.0, "from": 0.0, "seconds": 14.0, "made": 0} for p, bang in films], "target": 15, "music": music, "game": True}
    made = reel_video.make(job, tmp_path / "reel.mp4")
    assert 10 < made["seconds"] < 17 and len(made["shots"]) == 3 and [p.read_bytes() for p, _ in films] == before
    with av.open(str(tmp_path / "reel.mp4")) as f:
        v = f.streams.video[0]
        assert (v.codec_context.width, v.codec_context.height, float(v.average_rate)) == (640, 360, 60) and v.codec_context.name == "h264"
        light = [(frame.time, float(frame.to_ndarray()[:frame.height, 200:440].mean())) for frame in f.decode(v)]
    assert abs(len(light) / 60 - made["seconds"]) < .1 and light[0][1] < 30 and light[-1][1] < 30  # up from black, and down to it
    flashes = [t for (t, y), (_, was) in zip(light[1:], light) if y - was > 80]
    sound = reel_music.read(tmp_path / "reel.mp4")
    assert len(flashes) == 3 and abs(len(sound) / RATE - made["seconds"]) < .1 and np.sqrt((sound ** 2).mean()) > .05
    if own:
        assert all(abs(t / (60 / 128) - round(t / (60 / 128))) * 60 / 128 < .025 for t in flashes)


def clip_song(path):
    import wave

    sound, _ = reel_music.tune("fast", 9, 64, [16, 48])
    with wave.open(str(path), "wb") as w:
        w.setparams((2, 2, RATE, 0, "NONE", ""))
        w.writeframes((sound * 32767).astype("<i2").tobytes())
    return path


def test_the_program_as_he_runs_it_and_the_copy_that_is_sent(films, tmp_path):
    it = make(tmp_path, work=None)
    for i, (path, _) in enumerate(films[:2]):
        to = saved(tmp_path, day=23 + i)
        to.write_bytes(path.read_bytes())
        os.utime(to, (datetime(2026, 12, 23 + i, 20).timestamp(),) * 2)
    it.handle("make a 15 second highlight reel")
    job = finished(it, 60)
    assert job["state"] == "done", job
    assert clip_video.length(Path(job["file"])) > 8
    it.send_mb = .8
    small = it._small(Path(job["file"]))
    assert small.stat().st_size <= 800_000 and clip_video.length(small) > 8 and it._small(Path(job["file"])) == small


def test_a_clip_of_another_shape_gets_black_beside_it():
    import av

    picture = np.zeros((180, 240, 3), np.uint8)
    picture[:, :120], picture[:, 120:] = (255, 0, 0), (0, 0, 255)
    out = reel_video._Fit(640, 360)(av.VideoFrame.from_ndarray(picture, format="rgb24")).to_ndarray(format="rgb24").astype(int)
    for x, colour in ((20, (0, 0, 0)), (200, (255, 0, 0)), (440, (0, 0, 255)), (620, (0, 0, 0))):
        assert np.abs(out[[5, 180, 355], x] - colour).max() < 12


def test_every_sunday():
    from jarvis.repeats import Repeats

    jobs = Repeats(now=lambda: NOW)
    assert jobs.handle("every Sunday at 6, make my highlight reel") and understand(jobs.items[0].what)
