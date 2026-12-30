"""No devices. Windows, the button, the clock and the microphone are all made up. The MP4s are real."""
from __future__ import annotations

import shutil
import threading
from contextlib import contextmanager
from types import SimpleNamespace

import numpy as np
import pytest

from jarvis import main, recording, recording_files as files, screen_video as video, windows_capture
from jarvis.actions.pc import ActionError
from jarvis.hud import recording as sign
from jarvis.voice_in import Microphone
from together import everything

av = pytest.importorskip("av")


def picture(i=0, w=323, h=181):
    pixels = np.zeros((h, w, 4), dtype=np.uint8)
    pixels[:, :, 1] = 120
    pixels[20:50, i % (w - 20):i % (w - 20) + 20, 2] = 255
    return av.VideoFrame.from_ndarray(pixels, format="bgra")


class Mic:
    def __init__(self):
        self.taps, self.off = [], False

    def muted(self):
        return self.off

    def add_tap(self, tap):
        self.taps.append(tap)

    def give(self, value):
        for tap in self.taps:
            tap(np.full(1280, value, np.int16))


class World:
    """One deterministic timeline for the capture loop, the microphone and a user clicking or speaking."""

    area = (-1920, -100, 0, 980)

    def __init__(self, brain, folder):
        self.mic, self.folder, self.brain = Mic(), folder, brain
        self.now, self.next_sound = 0, 0.08
        self.speaking = False
        self.events, self.told, self.frames, self.opened = [], [], [], []
        self.on_wait = lambda: None
        self.privacy = None
        self.targets = []
        self.rec = brain.recordings = recording.Recorder(brain, pin=lambda name: name, desktop=self.desktop, sign=self.button, clock=lambda: self.now, mac=False)
        self.rec.changed = lambda **state: self.events.append(state)
        self.rec.announce = self.announce
        self.rec.listen_to(self.mic, lambda: self.speaking)
        self.brain.actions.pc._start = self.opened.append

    def announce(self, said):
        self.told.append(said)
        self.brain.history.append(("(a screen recording)", said))

    @contextmanager
    def desktop(self, target):
        self.targets.append(target)
        yield self

    def check(self):
        if self.privacy == windows_capture.PRIVATE:
            return False
        if self.privacy:
            raise ActionError(self.privacy)
        return True

    def button(self, click):
        self.click = click
        return SimpleNamespace(show=self.show, wait=self.wait, close=lambda: self.events.append("hidden"))

    def show(self, state, area):
        if area != self.area:
            raise AssertionError
        self.sign = state

    def wait(self, seconds):
        self.now += max(0.00001, seconds)
        while self.now >= self.next_sound:
            self.mic.give(21000 if self.speaking else 4200)
            self.next_sound += 0.08
        self.on_wait()

    def open(self):
        self.events.append("open")
        return SimpleNamespace(read=self.read, close=lambda: self.events.append("close"))

    def read(self):
        if self.sign.get("countdown") or not self.rec.shown()["on"] or self.sign["paused"]:
            raise AssertionError("no pictures without the sign")
        self.frames.append(self.now)
        return picture(len(self.frames))

    def run(self, text="record my screen for a second"):
        reply = self.brain.instant(text)
        assert reply.details == {"local": "recording"}, reply
        self.rec.begin(text)
        self.rec.thread.join(10)
        assert not self.rec.thread.is_alive() and self.rec.take is None
        assert not self.rec.shown()["on"]
        return reply.text


@pytest.fixture
def world(tmp_path, monkeypatch):
    brain, _ = everything(tmp_path, monkeypatch)
    folder = tmp_path / "videos"
    monkeypatch.setattr(files, "videos", lambda: folder)
    return World(brain, folder)


def test_device_guard():
    # Never even attempt to touch a device if a future edit accidentally removes the fixture.
    blocked = windows_capture.desktop
    assert blocked is windows_capture._user is windows_capture.Capture.__init__ is sign.Sign.__init__
    assert blocked is files.recycle is files.restore
    assert blocked.__module__ == Microphone._open.__module__ == "conftest"
    with pytest.raises(ActionError, match="blocked"):
        blocked()


@pytest.mark.parametrize("said, target, seconds, voice", [
    ("record my screen", "screen", None, False), ("Record my screen for a minute.", "screen", 60, False),
    ("record this window", "window", None, False), ("Record Chrome", "chrome", None, False),
    ("Start recording Google Chrome for 5 minutes with my voice", "chrome", 300, True),
    ("record my screen with my microphone for thirty seconds", "screen", 30, True),
    ("please record the active window for 30s without sound", "window", 30, False),
    ("Could you record Word for half a minute?", "winword", 30, False),
    ("record my screen for two minutes with my mic", "screen", 120, True),
    ("record my screen for an hour", "screen", 3600, False),
    ("record my screen with no sound", "screen", None, False),
    ("record this window with my voice without sound", "window", None, False),
])
def test_exact_requests(said, target, seconds, voice):
    assert recording.request(said) == recording.Request(target, seconds, voice)


@pytest.mark.parametrize("said", [
    "record this lesson", "record the last minute", "start recording my games", "clip that", "record me",
    "I was recording my screen", "what if I record Chrome", "don't record my screen", "how do I record my screen?",
    "remind me to record Chrome", "tell Omar to record my screen", "record my screen and send it", "record this",
])
def test_only_an_explicit_request(said):
    assert recording.request(said) is None


def test_countdown_then_a_silent_mp4_and_show_me(world):
    said = world.run()
    assert "without sound" in said and "stop recording" in said and "click" in said
    assert world.targets == ["screen"] and not world.mic.taps and world.frames[0] >= 3
    assert [e["countdown"] for e in world.events if isinstance(e, dict) and e.get("on")][:4] == [3, 2, 1, 0]
    assert world.events[-3:] == ["close", "hidden", {"on": False}]
    path = world.rec.files.last.path
    assert path.parent == world.folder and path.name.startswith("Screen recording ") and path.suffix == ".mp4"
    data = path.read_bytes()
    assert data.index(b"moov") < data.index(b"mdat") and b"moof" not in data
    with av.open(str(path)) as f:
        stream = f.streams.video[0]
        assert not f.streams.audio and stream.codec_context.name == "h264"
        assert stream.codec_context.pix_fmt == "yuv420p" and stream.average_rate == 30
        frames = list(f.decode(video=0))
        assert len(frames) == 30 and (frames[0].width, frames[0].height) == (322, 180)
    assert "Here's" in world.brain.instant("Show me").text and world.opened == [str(path)]


def test_the_start_reply_has_finished_before_countdown(world):
    said = []

    class Speaker:
        last_interrupted = False

        def say(self, words):
            assert not world.events and not world.frames and not world.mic.taps
            said.append(words)

    entry = main.respond(world.brain, Speaker(), "Record Chrome for one second with my voice")
    assert entry["local"] == "recording" and "microphone" in said[0]
    world.rec.thread.join(10)
    assert world.frames and world.targets == ["chrome"] and len(world.mic.taps) == 1
    with av.open(str(world.rec.files.last.path)) as f:
        assert len(f.streams.audio) == 1 and f.streams.audio[0].codec_context.channels == 1
        assert f.streams.audio[0].codec_context.name == "aac"
        sound = np.concatenate([frame.to_ndarray()[0] for frame in f.decode(audio=0)])
        assert np.abs(sound).mean() > 0.05 and 15000 <= len(sound) <= 18500


def test_voice_is_gated_when_jarvis_speaks(world):
    world.on_wait = lambda: setattr(world, "speaking", 3.5 < world.now < 4.2)
    world.run("record this window with my voice for 2 seconds")
    with av.open(str(world.rec.files.last.path)) as f:
        data = np.concatenate([frame.to_ndarray()[0] for frame in f.decode(audio=0)])
    assert np.abs(data[3500:6500]).mean() > 0.08
    assert np.abs(data[12000:19500]).max() < 0.01
    assert np.abs(data[-5000:-2500]).mean() > 0.08
    assert world.targets == ["window"]
    world.run("record Chrome for a second")
    assert len(world.mic.taps) == 1
    with av.open(str(world.rec.files.last.path)) as f:
        assert not f.streams.audio


def test_pause_releases_the_source_and_does_not_leave_a_gap(world):
    said = []

    def decide():
        if not said and world.now >= 4.2:
            said.append(world.rec.handle("pause"))
        elif len(said) == 1 and world.now >= 5.2:
            said.extend([world.rec.handle("how long have you been recording?"), world.rec.handle("carry on")])
        elif len(said) == 3 and world.now >= 6.2:
            said.append(world.rec.handle("stop recording"))

    world.on_wait = decide
    world.run("record my screen with my voice")
    assert said == ["Recording paused.", "Paused at 1 second.", "Carrying on.", "Stopping the recording."]
    assert world.events.count("open") == world.events.count("close") == 2 and not any(4.3 < t < 5.2 for t in world.frames)
    assert any(e.get("paused") for e in world.events if isinstance(e, dict))
    with av.open(str(world.rec.files.last.path)) as f:
        assert 2.0 < f.duration / av.time_base < 2.45
        assert abs(float(f.streams.video[0].duration * f.streams.video[0].time_base) - float(f.streams.audio[0].duration * f.streams.audio[0].time_base)) < 0.15


def test_click_during_countdown_and_while_running(world):
    world.on_wait = lambda: world.click()
    world.run("record Chrome")
    assert not world.frames and "open" not in world.events and not list(world.folder.iterdir())
    assert world.told == ["Recording cancelled."]
    world.on_wait = lambda: world.click() if len(world.frames) >= 8 else None
    world.run("record Chrome")
    assert len(world.frames) == 8 and world.rec.files.last.path.is_file()


def test_ten_minute_wall_limit_even_if_paused(world):
    def fast_forward():
        if len(world.frames) >= 4:
            world.rec.handle("pause")
            world.now += 600

    world.on_wait = fast_forward
    assert "ten minutes" in world.run("record my screen for 30 minutes")
    assert "ten-minute limit" in world.told[-1] and "saved" in world.told[-1]
    assert len(world.frames) == 4


@pytest.mark.parametrize("attr,value", [("away_speaker", object()), ("on_schedule", True), ("perhaps_not_me", True)])
def test_remote_repeating_and_overheard_requests_are_refused(world, attr, value):
    setattr(world.brain, attr, value)
    t = "record my screen with my voice"
    assert "at this computer" in world.rec.handle(t)
    world.rec.begin(t)
    assert not world.rec.thread and not world.targets and not world.mic.taps


def test_mac_mute_game_and_lesson(world):
    r = world.rec
    r.here = False
    assert "Mac" in r.handle("record this window")
    assert not r.pending and not world.targets
    r.here = True
    world.mic.off = True
    assert "microphone on" in r.handle("record my screen with my voice")
    world.brain.gaming.off_limits = lambda: "guarded"
    assert "game" in r.handle("record my screen")
    world.brain.gaming.off_limits = lambda: None
    world.brain.lessons.on = True
    assert "lesson" in r.handle("record Chrome")
    assert r.handle("pause") is r.handle("stop recording") is None
    assert not r.thread


@pytest.mark.parametrize("why", [windows_capture.SECRET, windows_capture.LOCKED])
def test_no_sign_or_picture_when_unsafe(world, why):
    world.privacy = why
    world.run()
    assert world.told == [why] and not world.frames and not world.events and not world.mic.taps


def test_unknown_focus_cannot_start_a_recording(world):
    world.privacy = windows_capture.PRIVATE
    world.run("record Chrome with my voice")
    assert world.told == [windows_capture.PRIVATE] and not world.frames and not world.mic.taps
    assert "open" not in world.events and not list(world.folder.iterdir())
    assert recording.COUNTDOWN + recording.FOCUS_GRACE <= world.now < recording.COUNTDOWN + recording.FOCUS_GRACE + 0.2


def test_a_slow_first_answer_does_not_cancel_the_recording(world):
    """UI Automation took over two seconds to start on a busy PC."""
    def change():
        world.privacy = windows_capture.PRIVATE if world.now < recording.COUNTDOWN + 1 else None

    change()
    world.on_wait = change
    world.run()
    assert world.told == [recording.SAVED] and world.frames[0] >= recording.COUNTDOWN + 1 and len(world.frames) == 30


def test_first_picture_waits_if_focus_is_lost_during_countdown(world):
    def change():
        world.privacy = windows_capture.PRIVATE if 2.8 <= world.now < 3.6 else None

    world.on_wait = change
    world.run()
    assert world.frames[0] >= 3.6 and len(world.frames) == 30 and world.told == [recording.SAVED]


def test_a_gap_in_focus_repeats_only_the_safe_picture_and_silences_the_mic(world):
    def change():
        movie = world.rec.take.movie
        world.privacy = windows_capture.PRIVATE if movie and 30 <= movie.ticks < 60 else None

    world.on_wait = change
    world.run("record my screen for 3 seconds with my voice")
    assert world.told == [recording.SAVED] and len(world.frames) == 60
    assert world.events.count("open") == world.events.count("close") == 2
    path = world.rec.files.last.path
    with av.open(str(path)) as f:
        # The synthetic red square moves one column per read. It must stand still for one second.
        xs = [np.where(frame.to_ndarray(format="rgb24")[32, :, 0] > 150)[0][0] for frame in f.decode(video=0)]
    assert len(xs) == 90 and max(xs[29:60]) - min(xs[29:60]) <= 1 and xs[-1] - xs[59] >= 28
    with av.open(str(path)) as f:
        sound = np.concatenate([a.to_ndarray()[0] for a in f.decode(audio=0)])
    assert np.abs(sound[6000:12000]).mean() > 0.05 and np.abs(sound[38000:44000]).mean() > 0.05
    assert np.abs(sound[19000:30000]).max() < 0.01


def test_only_continuous_uncertainty_ends_it_and_keeps_the_good_part(world):
    def change():
        movie = world.rec.take.movie
        if movie:
            world.privacy = windows_capture.PRIVATE if 6 <= movie.ticks < 45 or movie.ticks >= 60 else None

    world.on_wait = change
    world.run("record this window")
    assert world.told == [windows_capture.PRIVATE + " " + recording.SAVED]
    assert len(world.frames) == 21
    with av.open(str(world.rec.files.last.path)) as f:
        assert f.duration / av.time_base == pytest.approx(2 + recording.FOCUS_GRACE, abs=0.05)


@pytest.mark.parametrize("stop", ["click", "voice"])
def test_a_hung_focus_check_cannot_hold_the_clock_or_stop_button(world, stop):
    stuck, let_go, released = threading.Event(), threading.Event(), threading.Event()
    calls, stopped = [], []

    def focused():
        if len(world.frames) >= 6:
            calls.append(world.now)
            stuck.set()
            let_go.wait(5)  # safety net only. The recording must finish before this returns.
        return SimpleNamespace(CurrentIsPassword=False)

    def change():
        if stuck.is_set() and world.sign["seconds"] >= 1:
            stopped.append(world.sign["label"])
            if stop == "click":
                world.click()
            else:
                stopped.append(world.rec.handle("stop recording"))

    probe = windows_capture.Focus(lambda: (SimpleNamespace(GetFocusedElement=focused), released.set))
    world.check = lambda: probe.password() is False
    world.on_wait = change
    try:
        world.run("record my screen")
        probe.close()
        assert not released.is_set() and len(calls) == 1 and len(world.frames) == 6
        assert stopped == (["REC 00:01"] if stop == "click" else ["REC 00:01", "Stopping the recording."])
        assert world.told == [recording.SAVED] and world.now - calls[0] < recording.FOCUS_GRACE
    finally:
        let_go.set()
        probe.close()
    assert released.wait(2)


@pytest.mark.parametrize("why", [windows_capture.SECRET, windows_capture.LOCKED])
def test_a_definite_warning_during_the_gap_stops_at_once(world, why):
    def change():
        movie = world.rec.take.movie
        if movie and movie.ticks >= 6:
            world.privacy = windows_capture.PRIVATE if movie.ticks < 9 else why

    world.on_wait = change
    world.run("record my screen")
    assert world.told[-1].startswith(why) and len(world.frames) == 6
    with av.open(str(world.rec.files.last.path)) as f:
        assert len(list(f.decode(video=0))) == 9


@pytest.mark.parametrize("why", [windows_capture.GONE, windows_capture.SECRET, windows_capture.LOCKED, "Window minimised."])
def test_any_loss_of_permission_or_window_ends_it_and_keeps_the_part_before(world, why):
    world.on_wait = lambda: setattr(world, "privacy", why) if len(world.frames) >= 15 else None
    world.run("record Chrome")
    assert world.told[-1].startswith(why) and world.events.count("close") == 1
    with av.open(str(world.rec.files.last.path)) as f:
        assert len(list(f.decode(video=0))) == 15


def test_low_disk_before_and_during(world, monkeypatch):
    monkeypatch.setattr(video, "room", lambda *a: False)
    world.run()
    assert world.told == [recording.DISK] and not world.targets
    monkeypatch.setattr(video, "room", lambda *a: len(world.frames) < 10)
    world.run("record my screen")
    assert world.told[-1].startswith(recording.DISK)
    with av.open(str(world.rec.files.last.path)) as f:
        assert next(f.decode(video=0)).width == 322


def test_no_sign_no_recording(world):
    world.rec.sign = lambda click: (_ for _ in ()).throw(ActionError("sign blocked"))
    world.run("record my screen with my voice")
    assert not world.frames and not world.mic.taps and "blocked" in world.told[-1]


def test_failure_and_close_release_the_source_and_leave_no_unstarted_file(world):
    world.read = lambda: (_ for _ in ()).throw(OSError("no frame"))
    world.run()
    assert not list(world.folder.iterdir()) and "close" in world.events
    assert "no frame" not in world.told[-1]


def test_before_close_the_last_complete_fragment_is_decodable(tmp_path, monkeypatch):
    path = tmp_path / "movie.mp4"
    crash = tmp_path / "interrupted.mp4"
    start = video.Movie._start
    tried = []

    def cpu(self, w, h, gpu):
        tried.append(gpu)
        if gpu:
            raise ValueError("no graphics card")
        start(self, w, h, gpu)

    monkeypatch.setattr(video.Movie, "_start", cpu)
    movie = video.Movie(path, None)
    try:
        for i in range(76):
            frame = picture(i) if i < 40 else picture(i, 220, 300) if i < 60 else None
            movie.write(frame, i)
        shutil.copyfile(path, crash)
    finally:
        movie.close()
    assert tried == [True, False] and b"moof" in crash.read_bytes()
    with av.open(str(crash)) as f:
        assert 58 <= len(list(f.decode(video=0))) <= 76
    assert video.finish(path)
    with av.open(str(path)) as f:
        assert len(list(f.decode(video=0))) == 76


def test_indicator_has_clear_space_and_transparent_corners():
    for scale in (1, 1.5, 2):
        strip = sign.picture("Paused 09:59", True, scale)
        assert strip.shape == (round(42 * scale), round(246 * scale), 4)
        assert not strip[0, 0].any() and strip[round(20 * scale), round(221 * scale), 3] == 255


@pytest.fixture
def saved(world, tmp_path):
    from test_clips import Discord
    from test_messages import FakeWhatsApp
    from jarvis.messages import Contacts, Messages

    world.folder.mkdir()
    world.file = files.new_file(world.folder)
    world.file.write_bytes(b"my screen recording")
    world.rec.files.saved(world.file, 60)
    world.announce("I saved your screen recording in Videos.")
    world.wa, world.discord = FakeWhatsApp(people=["Omar Daoud"]), Discord()
    world.wa.send_file_to = lambda name, file: world.wa.sent.append((name, file.read_bytes())) or "delivered"
    hands = world.brain.actions
    hands.messages = Messages(hands, Contacts(tmp_path / "contacts.md"), world.wa, world.discord)
    return world


def test_send_that_to_omar_needs_a_yes_and_leaves_the_game_clip_alone(saved):
    b = saved.brain
    b.clips.last = object()
    said = b.instant("send that to Omar on WhatsApp").text
    assert "Shall I send it?" in said and "your screen recording" in said and not saved.wa.sent
    assert "delivered" in b.instant("yes").text
    assert saved.wa.sent == [("Omar Daoud", b"my screen recording")]
    assert type(b.clips.last) is object


def test_discord_waits_for_yes_to_attach_and_for_enter_to_send(saved):
    b, d = saved.brain, saved.discord
    assert "Shall I" in b.instant("send that to Omar on Discord").text and not d.put
    assert "Press Enter" in b.instant("yes").text and d.put == [saved.file.name]
    assert "still in the box" in b.actions.pending.run()


def test_negative_answer_does_nothing_and_that_is_only_recent(saved):
    b = saved.brain
    b.instant("send that recording to Omar on WhatsApp")
    b.instant("no")
    assert not saved.wa.sent
    saved.rec.files.last.at -= 3600
    assert saved.rec.handle("show me", fresh=True) is None
    assert saved.rec.handle("send that to Omar on WhatsApp", fresh=True) is None
    assert "Here's" in b.instant("show me that screen recording").text


def test_undo_immediately_after_saving_asks_before_recycling(saved):
    assert "Recycle Bin?" in saved.brain.instant("undo that").text
    saved.brain.instant("no")
    assert saved.file.is_file()


def test_a_failed_new_recording_does_not_offer_the_old_one_as_that(saved):
    saved.announce("I couldn't start the screen recording.")
    assert saved.brain._about_recording("send that to Omar on WhatsApp") is None
    assert saved.brain._about_recording("show me") is None
    assert not saved.wa.sent and not saved.opened


def test_ask_locally_then_try_to_confirm_discord_from_the_phone(saved):
    b = saved.brain
    b.instant("send that to Omar on Discord")
    b.away_speaker = object()
    assert "this computer" in b.instant("yes").text and not saved.discord.put


def test_big_copy_is_prepared_away_from_the_voice_loop_and_only_sent_after_confirmation(saved, monkeypatch):
    ready = threading.Event()
    r = saved.rec
    r.files.limit = 0.00001

    def shrink(path, dst, limit):
        assert ready.wait(5)
        assert path == saved.file and limit == r.files.limit
        dst.write_bytes(b"small")

    monkeypatch.setattr(files.clip_video, "shrink_quietly", shrink)
    assert "smaller copy" in saved.brain.instant("send that to Omar on WhatsApp").text
    worker = r.files.preparing
    ready.set()
    worker.join(5)
    assert not saved.wa.sent and "Shall I send it?" in saved.told[-1]
    assert "delivered" in saved.brain.instant("yes").text
    assert saved.wa.sent == [("Omar Daoud", b"small")] and saved.file.read_bytes() == b"my screen recording"
    r.files.last.forget_copy()


def test_cannot_substitute_a_different_file_after_a_yes_was_requested(saved):
    b = saved.brain
    b.instant("send that to Omar on WhatsApp")
    saved.file.write_bytes(b"some other video")
    assert "changed" in b.instant("yes").text and not saved.wa.sent
    assert "changed" in b.instant("delete that recording").text


def test_shrink_failure_never_attaches_the_original(saved, monkeypatch):
    failure = threading.Event()
    saved.rec.files.limit = 0.000001
    saved.rec.announce = lambda message: (saved.told.append(message), failure.set())
    monkeypatch.setattr(files.clip_video, "shrink_quietly", lambda *a: (_ for _ in ()).throw(ValueError("too big")))
    assert "smaller copy" in saved.brain.instant("send that to Omar on WhatsApp").text
    assert failure.wait(5) and "small enough" in saved.told[-1]
    assert not saved.wa.sent and not saved.brain.actions.awaiting() and saved.file.is_file()


def test_recycle_asks_first_and_undo_restores_exactly_that_video(saved, monkeypatch):
    b, path = saved.brain, saved.file
    other = path.with_name("other.mp4")
    other.write_bytes(b"not his recording")
    recycled = path.with_suffix(".recycled")

    def recycle(target):
        target.rename(recycled)
        return ["this one"]

    def restore(target, receipt):
        assert receipt == ["this one"] and target == path
        recycled.rename(target)

    monkeypatch.setattr(files, "recycle", recycle)
    monkeypatch.setattr(files, "restore", restore)
    assert "Recycle Bin?" in b.instant("Delete that recording").text and path.exists()
    b.instant("no")
    assert path.exists()
    b.instant("delete that screen recording")
    assert "in the Recycle Bin" in b.instant("yes").text
    assert not path.exists() and recycled.is_file()
    assert "restored" in b.instant("undo that").text
    assert path.read_bytes() == b"my screen recording" and other.read_bytes() == b"not his recording"
    assert "Here's" in b.instant("show me").text and saved.opened == [str(path)]


def test_no_fallback_to_permanent_deletion_and_no_overwriting_on_undo(saved, monkeypatch):
    monkeypatch.setattr(files, "recycle", lambda path: (_ for _ in ()).throw(OSError("no bin")))
    b, path = saved.brain, saved.file
    b.instant("delete that recording")
    assert "couldn't" in b.instant("yes").text and path.exists()
    with pytest.raises(ActionError, match="already"):
        saved.rec.files.undo({"path": str(path)})


def test_a_remote_yes_cancels_the_local_recording_send(saved):
    b = saved.brain
    b.instant("send that recording to Omar on WhatsApp")
    assert b.actions.awaiting()
    b.away_speaker = object()
    assert "this computer" in b.instant("yes").text
    b.away_speaker = None
    assert not b.actions.awaiting()
    b.instant("yes")
    assert not saved.wa.sent and saved.file.is_file()


def test_only_local_users_can_choose_the_recording_and_send_it(saved):
    b = saved.brain
    b.instant("send that recording to Omar on WhatsApp")
    b.away_speaker = object()
    assert "this computer" in b.instant("yes").text and not saved.wa.sent
    assert "this computer" in b.instant("delete that recording").text
    assert "this computer" in b.instant("show me the recording").text and not saved.opened


def test_the_hud_can_only_stop_and_shows_the_live_state_on_reconnect(world):
    import json
    import urllib.error
    import urllib.request
    from jarvis.hud import Hud

    hud = Hud(world.brain.cfg, port=0)
    hud.brain = world.brain
    url = hud.start(open_window=False)
    try:
        take = world.rec.take = recording.Take(recording.Request("screen", None, False))
        take.count, take.seconds = 0, 64
        world.rec._tell(take.shown())
        assert hud.info()["recording"]["label"] == "REC 01:04"
        endpoint = url + "api/stop-recording"
        with pytest.raises(urllib.error.HTTPError) as e:
            urllib.request.urlopen(urllib.request.Request(endpoint, data=b"{}", headers={"Origin": "https://evil.example"}), timeout=3)
        assert e.value.code == 403 and not take.stop.is_set()
        assert json.loads(urllib.request.urlopen(endpoint, data=b"{}", timeout=3).read())["ok"] and take.stop.is_set()
        world.rec.take = None
        assert not json.loads(urllib.request.urlopen(endpoint, data=b'{"start":true}', timeout=3).read())["ok"]
        assert not world.rec.pending
    finally:
        hud.stop()


def test_recording_is_pinned_before_the_reply_but_starts_only_after_it(world):
    current = ["window A"]
    world.rec.pin = lambda target: current[0]
    t = "record this window for a second"
    assert "without sound" in world.rec.handle(t)
    current[0] = "window B"
    assert not world.targets and not world.frames
    world.rec.begin(t)
    world.rec.thread.join(10)
    assert world.targets == ["window A"] and len(world.frames) == 30


def test_an_unrelated_exchange_cannot_start_a_waiting_recording(world):
    world.rec.handle("record my screen")
    world.rec.begin("hello")
    world.rec.begin("record my screen")
    assert not world.targets and not world.rec.thread


def test_system_audio_requests_never_open_the_microphone(world):
    for text in ("record my screen with audio", "record Chrome for a minute with system sound"):
        assert "only include the microphone" in world.rec.handle(text)
        world.rec.begin(text)
    assert not world.rec.thread and not world.mic.taps


def test_prepared_copy_cannot_be_substituted_while_waiting_for_a_yes(saved, monkeypatch):
    offered = threading.Event()
    saved.rec.files.limit = 0.00001
    saved.rec.announce = lambda message: (saved.announce(message), offered.set())
    monkeypatch.setattr(files.clip_video, "shrink_quietly", lambda path, dst, limit: dst.write_bytes(b"small"))
    saved.brain.instant("send that to Omar on WhatsApp")
    assert offered.wait(5) and "Shall I send it?" in saved.told[-1]
    clip = saved.rec.files.last
    clip.small.write_bytes(b"changed")
    assert "changed" in saved.brain.instant("yes").text and not saved.wa.sent
    clip.forget_copy()


def test_close_during_recording_finishes_the_file_with_no_announcement(world):
    world.on_wait = lambda: world.rec.close() if len(world.frames) >= 15 else None
    world.run("record my screen")
    assert not world.told and len(world.frames) == 15 and world.events.count("close") == 1
    with av.open(str(world.rec.files.last.path)) as f:
        assert len(list(f.decode(video=0))) == 15


def test_blackout_before_the_first_frame_does_not_leave_an_empty_file(world):
    world.read = lambda: None
    world.run("record Chrome")
    assert "couldn't get a picture" in world.told[-1] and not list(world.folder.iterdir())


def test_capture_failure_keeps_frames_already_written(world):
    read = world.read

    def lost():
        if len(world.frames) >= 12:
            raise OSError("screen gone")
        return read()

    world.read = lost
    world.run("record this window")
    assert "unexpectedly" in world.told[-1] and "saved" in world.told[-1]
    assert video.playable(world.rec.files.last.path)


def test_paused_time_is_not_charged_to_the_requested_length(world):
    def pause():
        if len(world.frames) == 10:
            if not world.rec.take.paused:
                world.rec.handle("pause")
            elif world.now > 6:
                world.rec.handle("carry on")

    world.on_wait = pause
    world.run("record Chrome for one second")
    assert world.now > 6 and len(world.frames) == 30
    assert world.events.count("close") == 2


def test_refuse_another_start_and_protect_against_a_game_starting_later(world):
    answers = []

    def interrupt():
        if len(world.frames) == 10:
            answers.append(world.rec.handle("record this window"))
            world.brain.gaming.off_limits = lambda: "guarded"

    world.on_wait = interrupt
    world.run("record my screen")
    assert answers == ["I'm already recording."] and world.told[-1].startswith(recording.GAME)
    assert len(world.frames) == 10 and world.targets == ["screen"]


def test_real_shrink_keeps_just_the_mono_voice_at_a_long_recordings_budget(world, tmp_path):
    world.run("record my screen with my voice for 3 seconds")
    small = tmp_path / "small.mp4"
    files.clip_video.shrink(world.rec.files.last.path, small, 0.075)  # same bits per second as 15 MB over ten minutes
    assert small.stat().st_size <= 75000
    with av.open(str(small)) as f:
        assert 2.9 < f.duration / av.time_base < 3.3
        assert len(f.streams.audio) == 1 and f.streams.audio[0].codec_context.channels == 1
        assert np.abs(np.concatenate([frame.to_ndarray()[0] for frame in f.decode(audio=0)])).mean() > 0.05


def test_slower_storage_never_costs_the_fragmented_original(world, monkeypatch):
    monkeypatch.setattr(video, "os", SimpleNamespace(replace=lambda *args: (_ for _ in ()).throw(OSError("full"))))
    world.run()
    path = world.rec.files.last.path
    assert b"moof" in path.read_bytes() and video.playable(path)
    assert list(world.folder.iterdir()) == [path]


def test_sizing_and_no_sound_without_asking():
    assert video.size(3840, 2160) == (1920, 1080)
    assert video.size(1081, 1921) == (1080, 1918)
    assert video.size(123, 75) == (122, 74)
    assert not recording.request("recording my screen")
    assert not recording.request("a screen recording")
    assert recording.request("record the screen without my voice") == recording.Request("screen", None, False)


@pytest.mark.parametrize("request_text", ["delete that recording", "send that recording to Omar on WhatsApp",
                                           "send that recording to Omar on Discord"])
@pytest.mark.parametrize("cause", ["automatic", "locked", "linked", "stale"])
def test_recording_approval_cannot_be_automatic_or_cross_devices(saved, monkeypatch, request_text, cause):
    b = saved.brain
    removed = []
    monkeypatch.setattr(files, "recycle", removed.append)
    assert "Shall I" in b.instant(request_text).text
    p = b.actions.pending
    assert not p.allow
    if cause == "locked":
        monkeypatch.setattr(b.actions, "_locked", lambda: True)
    if cause == "linked":
        b.actions.last_moment.source = "computer"
    if cause == "stale":
        p.parked = True
    if cause == "automatic":
        p.run()
    else:
        b.actions.answer_pending("yes")
    assert not removed and not saved.wa.sent and not saved.discord.put


def test_native_mac_movie_rejects_a_hidden_audio_track(world):
    world.run("record my screen with my voice for a second")
    path = world.rec.files.last.path
    assert video.playable(path)
    movie = path.with_suffix(".mov")
    shutil.copyfile(path, movie)
    assert not video.playable(movie)
    world.run("record my screen for a second")
    shutil.copyfile(world.rec.files.last.path, movie)
    assert video.playable(movie)


def test_a_yes_from_before_the_question_cannot_recycle_a_movie(saved, monkeypatch):
    taken = []
    monkeypatch.setattr(files, "recycle", lambda path: taken.append(path) or ["receipt"])
    b = saved.brain
    b.instant("delete that recording")
    b.actions.received_at = 0
    b.actions.answer_pending("yes")
    assert not taken


@pytest.mark.parametrize("how", ["computer", "overheard"])
def test_a_pause_is_only_ended_by_the_user_here(tmp_path, monkeypatch, how):
    brain, _ = everything(tmp_path, monkeypatch)
    monkeypatch.setattr(files, "videos", lambda: tmp_path / "videos")
    world, said = World(brain, tmp_path / "videos"), []

    def decide():
        if not said and world.now >= 4.2:
            said.append(world.rec.handle("pause"))
        elif len(said) == 1 and world.now >= 5.2:
            if how == "computer":
                brain.actions.last_moment.source = "computer"
            else:
                brain.perhaps_not_me = True
            said.append(world.rec.handle("keep going"))
            brain.perhaps_not_me, brain.actions.last_moment.source = False, "voice"
        elif len(said) == 2 and world.now >= 6.2:
            said.append(world.rec.handle("stop recording"))

    world.on_wait = decide
    world.run("record my screen with my voice")
    assert said[0] == "Recording paused." and "at this computer" in said[1]


def test_same_length_recording_edit_with_restored_date_is_not_sent(saved):
    import os
    import time

    b = saved.brain
    assert "Shall I send it?" in b.instant("send that to Omar on WhatsApp").text
    before = saved.file.stat()
    time.sleep(0.01)
    saved.file.write_bytes(b"x" * before.st_size)
    os.utime(saved.file, ns=(before.st_atime_ns, before.st_mtime_ns))
    b.instant("yes")
    assert not saved.wa.sent


def test_restore_recording_does_not_overwrite_a_dangling_link(saved, monkeypatch):
    path = saved.file.with_name("reserved.mp4")
    path.symlink_to(path.with_name("missing"))
    restored = []
    monkeypatch.setattr(files, "restore", lambda *args: restored.append(args))
    with pytest.raises(ActionError):
        saved.rec.files.undo({"path": str(path), "item": [], "seconds": 5})
    assert not restored and path.is_symlink()


def test_finishing_a_movie_leaves_a_new_arrival_at_its_old_path_intact(tmp_path, monkeypatch):
    path = files.new_file(tmp_path)
    movie = video.Movie(path, None)
    movie.write(picture(), 0)
    movie.close()

    def check_space(folder, extra=0):
        path.rename(tmp_path / "moved.mp4")
        path.write_bytes((tmp_path / "moved.mp4").read_bytes() + b"another file")
        return True

    monkeypatch.setattr(video, "room", check_space)
    with pytest.raises(ActionError):
        video.finish(path)
    assert path.read_bytes().endswith(b"another file")


@pytest.mark.parametrize("cancelled", [True, False])
def test_a_replaced_recording_slot_is_neither_erased_nor_written(world, cancelled):
    world.folder.mkdir()
    path = files.new_file(world.folder)
    movie = video.Movie(path, None)
    path.rename(world.folder / "original.mp4")
    path.write_bytes(b"another document")
    try:
        if not cancelled:
            with pytest.raises((ActionError, OSError)):
                movie.write(picture(), 0)
    finally:
        world.rec._saved(SimpleNamespace(movie=movie), "")
    assert path.read_bytes() == b"another document"
