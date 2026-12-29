"""Game clips: "clip that", what is kept, and getting one to a friend."""
import json
import sys
import time
import types
from pathlib import Path

import pytest
from test_messages import FakeWhatsApp

from jarvis import clip_video
from jarvis.actions.nvidia import NvidiaApp, NvidiaError
from jarvis.actions.runner import ActionRunner, Pending
from jarvis.brain import Brain
from jarvis.clips import Clips
from jarvis.config import load_config
from jarvis.messages import Contacts, Messages

APP = Path(__file__).with_name("nvidia_app.py")


class Video:
    """In place of clip_video."""

    def __init__(self, held=300):
        self.held, self.cuts, self.fails = held, [], False

    def length(self, path):
        return self.held

    def cut(self, src, dst, seconds, before_end):
        if self.fails:
            raise ValueError("no")
        self.cuts.append((seconds, before_end))
        dst.write_bytes(b"cut")
        return min(seconds, self.held)

    def shrink_quietly(self, src, dst, mb):
        if self.fails:
            raise ValueError("no")
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_bytes(b"small")


class Discord:
    def __init__(self):
        self.put, self.there = [], True

    def search(self, name):
        return [("Omar D", "omar_d")]

    def cancel_search(self): pass

    def open_chat(self, user):
        return "Omar D"

    def attach(self, file):
        self.put.append(file.name)

    def attached(self, shown, file):
        return self.there


class Runner:
    bind_message = ActionRunner.bind_message

    def __init__(self):
        self.message_turn = lambda: ("local", time.monotonic())
        self.pending, self.told, self.deeds, self.heard = None, [], types.SimpleNamespace(did=lambda what, **k: self.told.append(what)), ""

    def _ask(self, question, run, about="", sending=False, leaving=None, allow="", going=None):
        self.pending = Pending(question, run, 9e12, about, sending)
        return question


@pytest.fixture
def pc(tmp_path):
    (tmp_path / "raw.mp4").write_bytes(b"the lot")
    (tmp_path / "videos").mkdir()
    app = NvidiaApp(command=[sys.executable, str(APP), str(tmp_path)])
    app.folder = lambda: tmp_path / "videos"
    runner = Runner()
    runner.messages = Messages(runner, Contacts(tmp_path / "contacts.md"), FakeWhatsApp(people=["Omar Daoud"]), Discord())
    it = types.SimpleNamespace(game="Rocket League", now=1000.0, woken=0.0, opened=[], did=[], home=tmp_path, runner=runner, app=app)
    it.set = lambda **k: (tmp_path / "state.json").write_text(json.dumps(k))
    it.state = lambda: json.loads((tmp_path / "state.json").read_text())
    it.videos = lambda: sorted(p.name for p in (tmp_path / "videos").rglob("*.mp4"))
    it.clips = Clips(app, workspace=tmp_path / "ws", runner=runner, playing=lambda: it.game, opener=it.opened.append, did=lambda what, files: it.did.append((what, files)),
                     woken=lambda: it.woken, video=Video(), sleep=lambda s: None, clock=lambda: it.now, mac=False)
    return it


# ---------- the game is kept ready ----------
def test_replay_is_on_only_while_a_game_is(pc):
    pc.set(on=False)
    pc.clips._game("Rocket League")
    assert pc.state()["on"] is True
    pc.clips._game(None)
    assert pc.state()["on"] is False


def test_what_the_user_turned_on_himself_is_left_on(pc):
    pc.set(on=True)
    pc.clips._game("Rocket League")
    pc.clips._game(None)
    pc.clips.close()
    assert pc.state()["on"] is True


def test_clips_off_lasts(pc):
    pc.set(on=False)
    pc.clips._game("Rocket League")
    assert "stop keeping" in pc.clips.handle("clips off") and pc.state()["on"] is False
    again = Clips(pc.app, workspace=pc.home / "ws", playing=lambda: "X", mac=False)
    again._game("X")
    assert pc.state()["on"] is False
    assert "Clips are on" in again.handle("turn on clips") and pc.state()["on"] is True


# ---------- making one ----------
@pytest.mark.parametrize("said, seconds", [
    ("Clip that", 30), ("Clip that.", 30), ("Can you clip that please?", 30), ("clip it", 30), ("Clip this", 30), ("clip that one", 30), ("Clip the last minute", 60),
    ("clip the last 2 minutes", 120), ("clip the last two minutes", 120), ("Clip the last 45 seconds", 45), ("save the last 30 seconds", 30),
    ("Save the last forty five seconds of the game", 45), ("make a clip of that", 30), ("make a clip of the last minute", 60), ("get a clip", 30), ("save the replay", 30),
    ("record the last half a minute", 30), ("click that", 30), ("Flip that.", 30), ("clip the last 90 minutes", 1200),
])
def test_what_is_asked_for(pc, said, seconds):
    pc.set(on=True)
    pc.clips.video.held = 5000
    assert pc.clips.handle(said).startswith("Clipped the last")
    assert pc.clips.video.cuts[0][0] == seconds


@pytest.mark.parametrize("said", ["what's a clip?", "record that meeting on Friday", "paper clips", "clip my nails", "send it to Omar", "open the file", "what's the last 30 seconds of the song?",
                                  "save that", "remind me to clip that in an hour", "play that", "show me that", "get the last minute tickets"])
def test_what_is_not(pc, said):
    assert pc.clips.handle(said) is None


def test_click_that_is_only_taken_for_it_in_a_game(pc):
    pc.game = None
    assert pc.clips.handle("click that") is None


def test_only_the_end_is_kept_and_not_the_request(pc):
    pc.set(on=True)
    (pc.home / "videos" / "Mine.mp4").write_bytes(b"mine")
    pc.woken = pc.now - 3
    assert pc.clips.handle("clip that") == "Clipped the last 30 seconds."
    assert pc.clips.video.cuts == [(30, 4.0)]
    names = pc.videos()
    assert len(names) == 2 and names[0] == "Mine.mp4" and names[1].startswith("Rocket League 2") and "DVR" not in names[1]
    assert pc.did[0][0] == "saved a clip of Rocket League" and pc.did[0][1][0].is_file()


def test_a_shorter_one_is_said_to_be(pc):
    pc.set(on=True)
    pc.clips.video.held = 12
    assert pc.clips.handle("clip that") == "Clipped, but only the last 12 seconds, as that's all there was."


def test_one_that_cannot_be_cut_is_kept_whole(pc):
    pc.set(on=True)
    pc.clips.video.fails = True
    assert "longer than you asked" in pc.clips.handle("clip that")
    assert pc.videos() == ["Rocket League 2026.12.23 - 18.33.08.02.DVR.mp4"]


def test_what_can_be_in_the_way(pc):
    pc.set(on=False)
    assert "missed that one" in pc.clips.handle("clip that") and pc.state()["on"] is True
    pc.set(on=True, lost=True)
    assert "no clip turned up" in pc.clips.handle("clip that")
    pc.set(overlay=False)
    assert "In-Game Overlay" in pc.clips.handle("clip that")
    pc.set(on=False)
    pc.game = None
    assert "don't see a game" in pc.clips.handle("clip that") and pc.state()["on"] is False
    pc.clips.mac = True
    assert "Windows PC" in pc.clips.handle("clip that")


def test_when_nvidia_sees_no_game_he_says_so_at_once(pc):
    pc.set(on=True, nogame=True)
    assert "nothing to save" in pc.clips.handle("clip that") and not pc.videos()


def test_he_waits_when_nvidia_says_too_fast(pc, monkeypatch):
    waited = []
    monkeypatch.setattr("jarvis.actions.nvidia.time", types.SimpleNamespace(sleep=waited.append))  # only its own waits
    pc.set(on=False, limited=2)
    pc.clips._game("Rocket League")
    assert pc.state()["on"] is True and waited == [1.3, 1.3]


def test_no_nvidia_app(tmp_path):
    with pytest.raises(NvidiaError) as e:
        NvidiaApp(tmp_path / "none.exe").ask("x")
    assert e.value.code == "missing"
    with pytest.raises(NvidiaError) as e:
        NvidiaApp(command=[sys.executable, "-c", ""]).ask("x")
    assert e.value.code == "closed"
    assert "Install it" in Clips(NvidiaApp(tmp_path / "none.exe"), workspace=tmp_path, playing=lambda: "X", mac=False).handle("clip that")


def test_a_clip_another_program_has_open_does_not_stop_him(pc, monkeypatch):
    pc.set(on=True)
    monkeypatch.setattr(Path, "replace", lambda self, to: (_ for _ in ()).throw(PermissionError(32, "in use")))
    monkeypatch.setattr(Path, "unlink", lambda self, missing_ok=False: (_ for _ in ()).throw(PermissionError(32, "in use")))
    assert "longer than you asked" in pc.clips.handle("clip that")


# ---------- afterwards ----------
def clipped(pc):
    pc.set(on=True)
    pc.clips.handle("clip that")
    return pc.clips


def test_showing_it(pc):
    assert "haven't made a clip" in pc.clips.handle("show me the clip")
    c = clipped(pc)
    assert c.handle("Show me the clip") == "Here's your Rocket League clip." and pc.opened == [str(c.last.path)]
    assert c.handle("where's the clip?").startswith("It's in your Rocket League folder")


def test_clip_question_is_bound_to_this_computer(pc):
    c = clipped(pc)
    before = time.monotonic()
    c.handle("send that clip to Omar on WhatsApp")
    source, asked = pc.runner.pending.message_source
    assert source == "local" and before <= asked <= time.monotonic()
    assert not pc.runner.messages.whatsapp.sent


def test_whatsapp_waits_for_a_yes(pc):
    c, w = clipped(pc), pc.runner.messages.whatsapp
    w.send_file_to = lambda name, file: w.sent.append((name, file.read_bytes())) or "delivered"
    assert c.handle("send that clip to Omar on WhatsApp") == "To Omar Daoud on WhatsApp: your Rocket League clip. Shall I send it?"
    assert not w.sent and pc.runner.pending.sending
    assert "been delivered" in pc.runner.pending.run()
    assert w.sent == [("Omar Daoud", b"small")] and pc.runner.told == ["sent Omar Daoud your Rocket League clip on WhatsApp"]
    assert pc.runner.messages.sent_to == "Omar Daoud"


def test_discord_leaves_enter_to_the_user_and_asks_before_leaving_the_game(pc):
    c, d = clipped(pc), pc.runner.messages.discord
    assert "leave your game" in c.handle("send Omar the clip on Discord") and not d.put
    pc.runner.pending.run()
    assert d.put == [c.last.small.name] and "Press Enter" in pc.runner.pending.question
    pc.game = None
    said = c.handle("share that clip with Omar on Discord")
    assert "Omar D, username omar_d: your Rocket League clip. Press Enter to send it." in said
    assert "still in the box" in pc.runner.pending.run()
    d.there = False
    assert pc.runner.pending.run() == "Good, it's gone."


def test_send_it_means_the_clip_only_just_after(pc):
    c = clipped(pc)
    assert c.handle("send it to Omar on WhatsApp") is None
    assert "Shall I send it?" in c.handle("send it to Omar on WhatsApp", fresh=True)
    pc.now += 3600
    assert c.handle("send it to Omar on WhatsApp", fresh=True) is None


def test_clip_and_send_in_one(pc):
    pc.set(on=True)
    assert pc.clips.handle("Clip that and send it to Omar on WhatsApp") == \
        "Clipped the last 30 seconds. To Omar Daoud on WhatsApp: your Rocket League clip. Shall I send it?"


def test_what_sending_cannot_do(pc):
    assert "haven't made a clip" in pc.clips.handle("send that clip to Omar")
    c = clipped(pc)
    assert "Who to" in c.handle("send the clip")
    assert "one person at a time" in c.handle("send the clip to the boys")
    c.video.fails, pc.runner.messages.whatsapp.send_file_to = True, None
    c.handle("send that clip to Omar on WhatsApp")
    with pytest.raises(Exception, match="small enough"):
        pc.runner.pending.run()


def test_in_a_conversation(pc, tmp_path):
    cfg = load_config()
    brain = Brain(cfg, object(), cache=None, notes=None, actions=None)
    brain.clips, pc.clips.runner = pc.clips, None
    pc.set(on=True)
    r = brain.instant("Clip that")
    assert r.text == "Clipped the last 30 seconds." and r.details == {"local": "clip"}
    assert "switched off" in brain.instant("send it to Omar").text  # it knows the clip is meant
    cfg.raw["clips"] = {"enabled": False}
    assert Brain(cfg, object(), cache=None, notes=None, actions=None).clips is None


# ---------- real video ----------
def recording(path, seconds=20, fps=60, size=(1920, 1080)):
    av = pytest.importorskip("av")
    import numpy as np

    with av.open(str(path), "w") as f:
        v = f.add_stream("libx264", rate=fps, options={"preset": "ultrafast", "g": str(fps)})
        c = v.codec_context
        c.width, c.height, c.pix_fmt = *size, "yuv420p"
        a = f.add_stream("aac", rate=48000, layout="stereo")
        picture = np.random.default_rng(1).integers(0, 255, (size[1] // 8, size[0] // 8, 3), np.uint8).repeat(8, 0).repeat(8, 1)
        for i in range(seconds):
            for k in range(fps):
                if k % 6 == 0:
                    shown = np.roll(picture, (i * fps + k) * 8, 1)
                frame = av.VideoFrame.from_ndarray(shown, "rgb24")
                frame.pts = i * fps + k
                f.mux(v.encode(frame))
            sound = av.AudioFrame.from_ndarray(np.zeros((2, 48000), np.float32), "fltp", "stereo")
            sound.sample_rate, sound.pts = 48000, i * 48000
            f.mux(a.encode(sound))
        f.mux(v.encode())
        f.mux(a.encode())


def test_cutting_and_shrinking_real_video(tmp_path):
    av = pytest.importorskip("av")
    raw, clip, small = tmp_path / "raw.mp4", tmp_path / "clip.mp4", tmp_path / "s" / "small.mp4"
    recording(raw, size=(1280, 800))
    assert 7.9 <= clip_video.cut(raw, clip, 8, before_end=3) <= 9.2
    assert 7.9 <= clip_video.length(clip) <= 9.3
    with av.open(str(clip)) as f:
        frames = list(f.decode(video=0))
        assert frames[0].time < 0.05 and len(frames) >= 475 and len(f.streams.audio) == 1
        want = 20 - 3 - clip_video.length(clip)
    with av.open(str(raw)) as f:  # its first picture is the one from there
        import numpy as np

        near = [g for g in f.decode(video=0) if abs(g.time - want) < 0.2]
        first = frames[0].to_ndarray(format="gray").astype(int)
        assert min(np.abs(g.to_ndarray(format="gray").astype(int) - first).mean() for g in near) < 1
    clip_video.shrink_quietly(clip, small, 2)
    assert small.stat().st_size <= 2_000_000
    with av.open(str(small)) as f:
        assert f.streams.video[0].height == 720 and 7.9 < f.duration / av.time_base < 9.4 and f.streams.audio
    with pytest.raises(ValueError):
        clip_video.shrink_quietly(tmp_path / "none.mp4", small, 2)


def test_recording_he_could_not_stop_is_stopped_the_next_time(pc):
    """The NVIDIA app didn't answer as the game ended. It must not go on recording for good."""
    pc.set(on=False)
    pc.clips._game("Rocket League")
    replay = pc.clips.app.replay

    def silent(on):
        raise NvidiaError("closed")
    pc.clips.app.replay = silent
    pc.clips._game(None)
    pc.clips.app.replay = replay
    assert pc.state()["on"] is True
    pc.clips.close()
    assert pc.state()["on"] is False
