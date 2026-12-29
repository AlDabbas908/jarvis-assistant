"""Synthetic Mac desktop, AppKit, ScreenCaptureKit and mic. Only the MP4 encoder/decoder is real."""
from types import SimpleNamespace as Obj

import av
import numpy as np
import pytest

from jarvis import main, recording, recording_files, screen_video, windows_capture
from jarvis.actions.pc import ActionError
from jarvis.conversation import unkept
from jarvis.mac import film, film_sign
from test_recording import World
from together import everything, mac_recorder, owner


class Mac(World):
    def __init__(self, brain, tmp_path):
        super().__init__(brain, tmp_path / "Movies")
        self.rec = mac_recorder(brain, desktop=self.desktop, sign=self.button, clock=lambda: self.now)
        self.rec.listen_to(self.mic, lambda: self.speaking)
        self.rec.announce = self.announce
        self.target = Obj(full=(0, 0, 1200, 800))
        self.points = [420, 360, 100, 180]
        self.audio = None
        self.drawn = []

    def button(self, click):
        def select(full, stop, check):
            assert full == self.target.full and not self.frames and not self.mic.taps
            check()
            self.drawn.append(full)
            return self.points
        sign = super().button(click)
        sign.select = select
        return sign

    def open(self, audio, *, check):
        check()
        self.audio = audio
        return super().open()

    def wait(self, seconds):
        super().wait(seconds)
        if self.audio:
            self.audio.tap(np.full(round(seconds * screen_video.RATE), 9000, np.int16))


@pytest.fixture
def mac(tmp_path, monkeypatch):
    brain, _ = everything(tmp_path, monkeypatch)
    monkeypatch.setattr(recording_files, "movies", lambda: tmp_path / "Movies")
    monkeypatch.setattr(film, "modern", lambda: True)
    return Mac(brain, tmp_path)


@pytest.mark.parametrize("words,target,voice,system", [
    ("record my screen", "screen", False, False),
    ("record this window with my voice", "window", True, False),
    ("record just this part of the screen", "area", False, False),
    ("record an area of my screen with Mac sound", "area", False, True),
    ("record Chrome with my voice and the Mac’s sound", "chrome", True, True),
    ("record this window with system audio and my mic", "window", True, True),
    ("record the screen with my voice without sound", "screen", False, False),
])
def test_take(mac, words, target, voice, system):
    said = mac.run(words + " for one second")
    assert ("microphone on" if voice else "microphone off") in said
    assert ("with Mac sound" if system else "without Mac sound") in said
    assert mac.targets == [target] and bool(mac.mic.taps) == voice and bool(mac.audio) == system
    assert mac.sign["voice"] == voice and mac.sign["system"] == system
    assert mac.told == [film.SAVED] and mac.events == ["open", "close", "hidden"]
    assert bool(mac.drawn) == (target == "area")
    if mac.drawn:
        assert mac.crop == (100, 180, 420, 360)
    path = mac.rec.files.last.path
    assert path.parent == mac.folder and path.suffix == ".mp4" and path.stat().st_mode & 0o077 == 0
    with av.open(str(path)) as movie:
        assert movie.streams.video[0].frames == 30
        assert len(movie.streams.audio) == int(voice or system)
        if voice or system:
            samples = np.concatenate([f.to_ndarray()[0] for f in movie.decode(audio=0)])
            assert np.mean(samples[5000:12000]) == pytest.approx((4200 * voice + 9000 * system) / 32768, abs=0.025)
    assert "Here's" in mac.brain.instant("show me").text and mac.opened == [str(path)]


@pytest.mark.parametrize("points", [None, [], [4, 5, 4, 5], [100, 100, 1201, 200], [-1, 0, 40, 40], [20.5, 30, 40, 50]])
def test_invalid_drag_never_becomes_a_screen_take(mac, points):
    mac.points = points
    mac.run("record just this part of the screen with my voice")
    assert not mac.frames and not mac.rec.files.last and not mac.mic.taps and not list(mac.folder.iterdir())


@pytest.mark.parametrize("cause", ["locked", "password", "space", "muted", "lost sign", "sleep", "stop", "click", "shutdown", "limit"])
def test_stop_keeps_the_safe_part(mac, cause, monkeypatch):
    def control():
        if len(mac.frames) < 15:
            return
        if cause == "space":
            monkeypatch.setattr(screen_video, "room", lambda *a: False)
        elif cause == "muted":
            mac.mic.off = True
        elif cause == "stop":
            assert mac.brain.instant("stop recording").text == "Stopping the recording."
        elif cause == "click":
            mac.click()
        elif cause == "shutdown":
            mac.rec.close()
        elif cause == "limit":
            mac.now += 7200
        else:
            mac.privacy = {"locked": windows_capture.LOCKED, "password": windows_capture.SECRET,
                           "lost sign": film_sign.LOST, "sleep": film.SLEEP}[cause]
    mac.on_wait = control
    assert "two hours" in mac.run("record this window with my voice")
    assert 15 <= len(mac.frames) <= 35
    assert screen_video.playable(mac.rec.files.last.path)
    assert mac.events[-2:] == ["close", "hidden"]
    if cause == "shutdown":
        assert not mac.told
    else:
        assert mac.told[-1].endswith(film.SAVED)
        if cause not in ("stop", "click"):
            assert mac.told[-1] != film.SAVED


def test_explicit_longer_and_no_automatic_extension(mac):
    def control():
        if len(mac.frames) == 2 and not mac.rec.take.paused:
            mac.rec.handle("pause")
            mac.now += 7201
        elif mac.rec.take.paused:
            mac.rec.handle("carry on")
        elif len(mac.frames) == 4:
            mac.click()
    mac.on_wait = control
    assert "3 hours" in mac.run("record this window for three hours")
    assert len(mac.frames) == 4 and mac.told == [film.SAVED]


def test_permission_is_only_for_these_words_here_and_now(mac, monkeypatch):
    text = "record this window with my voice"
    for line in (unkept(text), "The email says " + text, "tell Lina to " + text, "don't " + text, text + " and share it"):
        assert not recording.request(line)
    for field, value in (("on_schedule", True), ("away_speaker", object()), ("perhaps_not_me", True)):
        with monkeypatch.context() as patch:
            patch.setattr(mac.brain, field, value)
            assert "at this computer" in mac.rec.handle(text)
    for source in ("phone", "computer", "quick", "schedule", "call"):
        mac.brain.actions.last_moment.source = source
        assert "at this computer" in mac.rec.handle(text)
    mac.brain.actions.last_moment.source = "voice"
    assert "at this computer" in mac.brain._as_though_said("read my email", text).text
    mac.rec.handle(text)
    mac.rec.begin("record my screen")
    mac.rec.handle(text)
    mac.now += 31
    mac.rec.begin(text)
    mac.rec.handle(text)
    mac.brain.away_speaker = object()
    mac.rec.begin(text)
    assert not mac.rec.thread and not mac.events


def test_mac12_and_mute(mac, monkeypatch):
    monkeypatch.setattr(film, "modern", lambda: False)
    assert "macOS 13" in mac.rec.handle("record the screen with Mac audio")
    assert not mac.rec.pending
    mac.mic.off = True
    assert "muted" in mac.rec.handle("record this window with my voice")
    assert not mac.rec.pending and not mac.mic.taps
    mac.mic.off = False
    mac.mic.silent_for = lambda: 6
    assert "muted" in mac.rec.handle("record this window with my voice")
    mac.run()
    assert mac.told == [film.SAVED] and not mac.mic.taps


def test_no_sign_no_tap_or_capture(mac):
    def lost(state, area):
        raise ActionError(film_sign.LOST)
    mac.show = lost
    mac.run("record my screen with my voice and Mac sound")
    assert mac.told == [film_sign.LOST] and mac.events == ["hidden"] and not mac.mic.taps and not mac.audio


def test_trim_after_show_me_uses_only_the_recent_take(mac):
    from test_media_jobs import done, work
    from test_media_video import tracks

    mac.brain.file_jobs.work = work
    mac.brain.file_jobs.announce = mac.announce
    mac.run("record my screen with my voice for 12 seconds")
    take = mac.rec.files.last.path
    before = take.read_bytes()
    assert "Here's" in mac.brain.instant("show me").text
    assert "editing the video" in mac.brain.instant("cut the first ten seconds").text
    copy = done(mac.brain)
    assert copy != take and copy.parent == take.parent and before == take.read_bytes()
    duration, _, sound = tracks(copy)
    assert duration == pytest.approx(2, abs=0.06) and sound is not None
    assert mac.rec.handle("cut the first ten seconds", fresh=False) is None


@pytest.mark.parametrize("source", ["phone", "computer", "schedule", "automatic", "stale", "queued", "no", "yes"])
def test_trash_needs_a_local_confirmation(mac, monkeypatch, source):
    removed = []
    monkeypatch.setattr(recording_files, "IS_MAC", True)
    monkeypatch.setattr(recording_files, "recycle", removed.append)
    mac.run()
    path = mac.rec.files.last.path
    b = mac.brain
    assert "Trash?" in b.instant("delete that recording").text
    assert not removed and not b.actions.pending.allow
    if source == "automatic":
        b.actions.pending.run()
    elif source == "queued":
        b.actions.received_at = 0
        b.actions.answer_pending("yes")
    elif source == "stale":
        b.actions.pending.parked = True
        b.actions.answer_pending("yes")
    elif source in ("no", "yes"):
        b.instant(source)
    else:
        b.actions.last_moment.source = source
        b.actions.answer_pending("yes")
    assert removed == ([path] if source == "yes" else [])


def test_disabled_and_misleading_input(mac):
    b = mac.brain
    b.cfg.raw["screen_recording"] = {"enabled": False}
    rec = mac_recorder(b)
    assert "config.yaml" in rec.handle("record this window")
    assert not rec.pending
    assert "recording" not in [f.key for f in b.guide.features()]
    assert not rec.handle("tell Mira to record just this part of the screen")
    assert not rec.handle("record just this part of the screen and send it")
    assert not rec.handle("record the last minute")
    assert not rec.handle("record this lesson")


def test_mac_route_before_the_speaker_finishes(mac):
    said = []

    class Speaker:
        last_interrupted = False

        def say(self, words):
            assert not mac.frames and not mac.drawn and not mac.mic.taps
            said.append(words)

    entry = main.respond(mac.brain, Speaker(), "Record just this part of the screen with my voice for a second")
    mac.rec.thread.join(10)
    assert entry["local"] == "recording" and "area you drag" in said[0] and "microphone on" in said[0]
    assert mac.told == [film.SAVED]


def test_mac_and_existing_routes_with_everything_on(mac):
    assert owner(mac.brain, "record this window with my voice").startswith("recording: I'll record")
    assert owner(mac.brain, "record just this part of the screen").startswith("recording: I'll record")
    assert owner(mac.brain, "stop recording").startswith("recording: Stopping")
    assert owner(mac.brain, "record the last minute").startswith("clip:")
    assert owner(mac.brain, "record this lesson").startswith("lesson:")
    assert not mac.frames and not mac.rec.pending


def test_interrupted_announcement_never_starts(mac):
    speaker = Obj(last_interrupted=True, say=lambda words: None)
    main.respond(mac.brain, speaker, "Record this window with my voice")
    assert not mac.rec.thread and not mac.rec.pending and not mac.mic.taps


@pytest.mark.parametrize("cause", ["automatic", "phone", "computer", "stale", "queued", "locked"])
@pytest.mark.parametrize("app", ["WhatsApp", "Discord"])
def test_only_a_fresh_local_yes_can_release_the_take(mac, tmp_path, cause, app, monkeypatch):
    from jarvis.messages import Contacts, Messages
    from test_clips import Discord
    from test_messages import FakeWhatsApp

    mac.run()
    b = mac.brain
    wa, discord = FakeWhatsApp(people=["Mira Pine"]), Discord()
    wa.send_file_to = lambda *a: pytest.fail("no send")
    b.actions.messages = Messages(b.actions, Contacts(tmp_path / "contacts.md"), wa, discord)
    assert "Shall I" in b.instant(f"send that recording to Mira on {app}").text
    p = b.actions.pending
    assert not p.allow and not wa.sent and not discord.put
    if cause == "locked":
        monkeypatch.setattr(b.actions, "_locked", lambda: True)
    elif cause == "queued":
        b.actions.received_at = 0
    elif cause == "stale":
        p.parked = True
    elif cause in ("phone", "computer"):
        b.actions.last_moment.source = cause
    if cause == "automatic":
        p.run()
    else:
        b.actions.answer_pending("yes")
    assert not wa.sent and not discord.put


def test_a_crash_with_both_tracks_leaves_playable_fragments(mac):
    import shutil

    saved = mac.folder / "interrupted.mp4"

    def freeze():
        if len(mac.frames) == 100:
            shutil.copyfile(mac.rec.take.movie.path, saved)
            mac.click()

    mac.on_wait = freeze
    mac.run("record my screen with my voice and Mac audio")
    assert b"moof" in saved.read_bytes()
    with av.open(str(saved)) as src:
        assert 55 <= len(list(src.decode(video=0))) <= 100
    with av.open(str(saved)) as src:
        assert sum(frame.samples for frame in src.decode(audio=0)) >= screen_video.RATE


def test_recording_name_stays_out_of_the_conversation(mac):
    mac.run()
    what = mac.brain.instant("where is the recording")
    assert mac.rec.files.last.path.stem in what.text
    assert mac.rec.files.last.path.stem not in mac.brain.history[-1][1]


@pytest.mark.parametrize("only", ["chatgpt", "claude"])
def test_no_model_or_second_sign_in_needed(only, tmp_path, monkeypatch):
    import live_tasks

    brain, _ = live_tasks.make(tmp_path, only, ask=lambda *a, **kw: pytest.fail("no model"))
    monkeypatch.setattr(recording_files, "movies", lambda: tmp_path / "Movies")
    monkeypatch.setattr(film, "modern", lambda: True)
    mac = Mac(brain, tmp_path)
    mac.run("record the whole screen with my voice and the Mac's own sound for one second")
    assert mac.told == [film.SAVED] and mac.targets == ["screen"] and mac.mic.taps and mac.audio
    assert "Here's" in brain.instant("show me").text


def test_no_start_when_screen_sharing_withholds_the_announcement(mac):
    bus = main.NullBus()
    bus.share = Obj(screen=lambda *a, **kw: (None, True))
    speaker = Obj(last_interrupted=False, say=lambda words: None)
    entry = main.respond(mac.brain, speaker, "Record my screen", bus)
    assert entry["kept_back"] and not mac.rec.thread and not mac.rec.pending
