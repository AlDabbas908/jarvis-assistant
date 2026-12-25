"""Small synthetic videos with independent picture and sound markers. No player, GPU or recording device."""
from fractions import Fraction

import numpy as np
import pytest
from PIL import Image, ImageDraw

av = pytest.importorskip("av")

from jarvis import file_work, media_filters, media_photo, media_sound, media_video
from jarvis.file_work import CantDo
from jarvis.media_edits import checked, ending


def video(path, *, size=(192, 128), seconds=3, fps=10, rate=44100, rotate=0, variable=False, solid=None, offset=0, delay=0, split=.99, stereo=False):
    """Blue changes to red and a calibration tone starts one second in. Side bars identify the crop."""
    with av.open(str(path), "w") as out:
        v = out.add_stream("libx264", rate=fps, options={"preset": "veryfast", "threads": "1", "g": str(fps)})
        c = v.codec_context
        c.width, c.height, c.pix_fmt = *size, "yuv420p"
        c.time_base = Fraction(1, 1000)
        if rotate:
            v.set_display_rotation(rotate)
        layout = "stereo" if stereo else "mono"
        a = out.add_stream("aac", rate=rate, layout=layout) if rate else None
        for n in range(seconds * fps):
            t = n / fps
            if not variable or n % 10 not in (1, 2, 4, 7):
                image = Image.new("RGB", size, solid or ("red" if t >= split else "blue"))
                if not solid:
                    draw = ImageDraw.Draw(image)
                    draw.rectangle((0, 0, size[0] // 8, size[1]), fill="white")
                    draw.rectangle((size[0] * 7 // 8, 0, size[0], size[1]), fill="black")
                picture = av.VideoFrame.from_image(image)
                picture.time_base, picture.pts = c.time_base, round((t + offset) * 1000)
                out.mux(v.encode(picture))
            if a:
                at = round((t + offset + delay) * rate)
                values = np.arange(rate // fps, dtype=np.float32) + at
                values = np.sin(values * (2 * np.pi * 620 / rate)) * (.4 if 1 <= t < 2 else 0)
                samples = np.stack((values, values * 0)) if stereo else values[None]
                sound = av.AudioFrame.from_ndarray(samples, "fltp", layout)
                sound.time_base, sound.pts, sound.sample_rate = Fraction(1, rate), at, rate
                out.mux(a.encode(sound))
        out.mux(v.encode())
        if a:
            out.mux(a.encode())
    return path


@pytest.fixture(autouse=True)
def processor(monkeypatch):
    actual = media_video._write
    attempts = []

    def choose(dst, parts, size, ops, codec, report):
        attempts.append(codec)
        if codec == "h264_nvenc":
            dst.write_bytes(b"abandoned encoder")
            raise ValueError("no graphics card")
        return actual(dst, parts, size, ops, codec, report)

    monkeypatch.setattr(media_video, "_write", choose)
    return attempts


def edit(paths, edits):
    paths = paths if isinstance(paths, list) else [paths]
    dst = paths[0].with_name("result" + ending(paths, checked(edits)))
    progress = []
    result = file_work.edit({"files": [str(p) for p in paths], "edits": edits}, dst, lambda *a: progress.append(a))
    assert result["preview"].startswith("data:image/")
    if dst.suffix == ".mp4":
        assert any("Encoding" in p[0] and len(p) == 2 and 0 <= p[1] < 1 for p in progress)
    return dst, result


def tracks(path):
    with av.open(str(path)) as f:
        v = f.streams.video[0]
        assert v.codec_context.name == "h264" and v.codec_context.pix_fmt == "yuv420p"
        duration = float(v.duration * v.time_base)
        frames = list(f.decode(video=0))
        assert frames[0].time == 0
        assert all(a.time < b.time for a, b in zip(frames, frames[1:]))
        if not f.streams.audio:
            return duration, frames, None
    with av.open(str(path)) as f:
        a = f.streams.audio[0]
        assert a.codec_context.name == "aac" and a.codec_context.sample_rate == 48000
        assert abs(float(a.duration * a.time_base) - duration) < .025
        samples = np.concatenate([frame.to_ndarray()[0] for frame in f.decode(audio=0)])
        return duration, frames, samples


def colour(frame):
    return frame.to_image().getpixel((frame.width // 2, frame.height // 2))


def marker(frames, samples, when):
    red = next(frame.time for frame in frames if colour(frame)[0] > 200)
    tone = np.argmax(abs(samples) > .07) / 48000
    assert red == pytest.approx(when, abs=.015)
    assert abs(red - tone) < .06
    section = samples[round((when + .1) * 48000):round((when + .35) * 48000)]
    peak = np.argmax(abs(np.fft.rfft(section))) * 48000 / len(section)
    assert peak == pytest.approx(620, abs=6)


def test_variable_rate_trim_from_between_frames_with_sound(tmp_path, processor):
    src = video(tmp_path / "test.mp4", variable=True)
    before = src.read_bytes()
    out, done = edit(src, [["range", .15, 2.43], ["crop", "vertical"]])
    assert processor == ["h264_nvenc", "libx264"]
    duration, frames, samples = tracks(out)
    assert duration == pytest.approx(2.28, abs=.002)
    assert frames[0].width * 16 == frames[0].height * 9 and done["audio"]
    assert [frame.time for frame in frames[:4]] == pytest.approx([0, .15, .35, .45], abs=.001)
    marker(frames, samples, .85)
    assert src.read_bytes() == before and b"abandoned encoder" not in out.read_bytes()


@pytest.mark.parametrize("speed", [.5, 1.4, 2])
def test_pitch_and_sync_are_kept_at_a_different_speed(tmp_path, speed):
    src = video(tmp_path / "test.mp4", rate=48000, variable=True)
    out, result = edit(src, [["speed", speed]])
    duration, frames, samples = tracks(out)
    assert not result["silent"] and duration == pytest.approx(3 / speed, abs=.005)
    marker(frames, samples, 1 / speed)


@pytest.mark.parametrize("stereo", [False, True])
def test_keep_the_channels_at_a_different_speed(tmp_path, stereo):
    src = video(tmp_path / "test.mp4", stereo=stereo)
    dst, _ = edit(src, [["speed", 1.5]])
    with av.open(str(dst)) as f:
        sound = np.concatenate([frame.to_ndarray() for frame in f.decode(audio=0)], axis=1)
        assert sound.shape[0] == (2 if stereo else 1)
        assert abs(sound[0]).max() > .2
        if stereo:
            assert abs(sound[1]).max() < .01


def test_smaller_reduces_pixels_and_bytes_and_reports_when_it_cannot(tmp_path):
    from jarvis.media_jobs import _line
    src = tmp_path / "noise.mp4"
    with av.open(str(src), "w") as f:
        v = f.add_stream("libx264", rate=10, options={"threads": "1", "crf": "15"})
        v.codec_context.width, v.codec_context.height = 320, 240
        for _ in range(10):
            f.mux(v.encode(av.VideoFrame.from_image(Image.effect_noise((320, 240), 50).convert("RGB"))))
        f.mux(v.encode())
    dst, info = edit(src, [["smaller"]])
    assert dst.stat().st_size < src.stat().st_size and info["width"] < 320 and info["height"] < 240
    assert not info.get("not_lighter")
    assert "isn't any smaller" in _line({"smaller": True}, dict(info, not_lighter=True), ".mp4")


def test_tell_the_user_when_the_pitch_filter_is_missing(tmp_path, monkeypatch):
    def missing(speed, layout):
        raise ValueError("not installed")
    monkeypatch.setattr(media_sound, "_tempo", missing)
    dst, result = edit(video(tmp_path / "in.mp4"), [["speed", 2]])
    assert result["silent"] and tracks(dst)[2] is None
    from jarvis.media_jobs import _line
    assert "without sound" in _line({"speed": 2}, result, ".mp4")


@pytest.mark.parametrize("edits,length,red", [
    ([["first", .5]], .5, False), ([["last", 1.3]], 1.3, True),
    ([["cut", 1.2]], 1.8, True), ([["range", .5, 1.5]], 1, False),
    ([["first", 10]], 3, False), ([["last", 30]], 3, False),
])
def test_intervals_and_mute(tmp_path, edits, length, red):
    src = video(tmp_path / "in.mp4")
    out, info = edit(src, edits + [["sound", "off"]])
    seconds, frames, sound = tracks(out)
    assert seconds == pytest.approx(length, abs=.002)
    assert (colour(frames[0])[0] > 180) == red
    assert sound is None and not info["audio"] and not info["silent"]


def test_phone_orientation_before_manual_rotation_and_still(tmp_path):
    if not hasattr(av.video.stream.VideoStream, "set_display_rotation"):
        pytest.skip("PyAV cannot write display matrices in this version")
    src = video(tmp_path / "phone.mov", rotate=-90, rate=None)
    out, result = edit(src, [["still", 1.65]])
    with Image.open(out) as im:
        assert im.size == (128, 192) and im.getpixel((50, 88))[0] > 200
        assert min(im.getpixel((50, 4))) > 200 and max(im.getpixel((50, 180))) < 30
    out, result = edit(src, [["first", 1]])
    _, frames, sound = tracks(out)
    assert sound is None and frames[0].width == 128 and frames[0].height == 192
    assert not frames[0].rotation
    out, result = edit(src, [["rotate", -90]])
    _, frames, _ = tracks(out)
    assert frames[0].width == 192 and min(frames[0].to_image().getpixel((4, 80))) > 220


def test_keep_everything_in_front_of_a_blurred_copy(tmp_path):
    src = video(tmp_path / "test.mp4", rate=None)
    out, _ = edit(src, [["crop", "square"]])
    _, frames, _ = tracks(out)
    assert max(frames[0].to_image().getpixel((3, 60))[:2]) < 25
    out, _ = edit(src, [["crop", "square"], ["keep"]])
    _, frames, _ = tracks(out)
    im = frames[0].to_image()
    assert im.width == im.height
    assert min(im.getpixel((3, im.height // 2))) > 220 and max(im.getpixel((im.width - 5, im.height // 2))) < 25
    assert im.getpixel((im.width // 2, 4))[2] > 200  # blue backdrop, no black bars


@pytest.mark.parametrize("edits", [
    [["crop", "vertical"]], [["crop", "vertical"], ["keep"]], [["crop", "vertical"], ["keep"], ["width", 180]],
    [["crop", "square"], ["keep"], ["flip", "horizontal"]], [["crop", "wide"], ["rotate", 90], ["flip", "vertical"]],
    [["flip", "vertical"], ["contrast", 1.15]], [["rotate", -90], ["brightness", .85], ["crop", "square"]],
    [["rotate", 180], ["mono"]], [["brightness", 1.15]], [["contrast", .85]], [["brightness", 2]],
    [["brightness", 1.6], ["mono"]], [["warmth", 15], ["mono"], ["crop", "wide"]],
])
def test_filtered_frames_match_the_picture_edit(edits):
    """Gradients show changes to colour and two unequal marks reveal an incorrect crop, rotation or flip."""
    y, x = np.indices((360, 640))
    rgb = np.stack((x * 255 // 639, y * 255 // 359, (x + y) * 255 // 998), axis=2).astype(np.uint8)
    rgb[20:70, 50:150], rgb[-65:-15, -160:-80] = [255, 220, 12], [25, 105, 245]
    src = av.VideoFrame.from_ndarray(rgb, "rgb24").reformat(format="yuv420p")
    ops = checked(edits)
    reference = media_photo.transform(src.to_image(), ops, video=True)
    w, h = media_video._even(reference.size, ops)
    before = av.VideoFrame.from_image(reference).reformat(width=w, height=h, format="yuv420p")
    filters = media_filters.Frames((w, h), media_video.TICK)
    after = filters.apply(src, -ops.get("rotate", 0) % 360, ops, 321)
    assert after is not None and (after.width, after.height) == (w, h)
    after = after.reformat(format="yuv420p")
    delta = abs(before.to_ndarray(format="rgb24").astype(int) - after.to_ndarray(format="rgb24"))
    assert delta.mean() < 4 and np.quantile(delta, .95) < 10


@pytest.mark.parametrize("more", [[], [["keep"]], [["keep"], ["flip", "horizontal"], ["brightness", 1.15]],
                                  [["rotate", 90], ["contrast", 1.15]], [["mono"]]])
def test_the_preview_is_the_only_picture_edit_in_a_vertical_video(tmp_path, monkeypatch, more):
    src = video(tmp_path / "moving.mp4", size=(320, 180), seconds=2, variable=True)
    transform = media_photo.transform
    calls = []

    def counted(im, *args, **kwargs):
        calls.append(im.size)
        return transform(im, *args, **kwargs)

    monkeypatch.setattr(media_photo, "transform", counted)
    out, _ = edit(src, [["crop", "vertical"], *more])
    _, frames, samples = tracks(out)
    assert calls == [(320, 180)]
    assert len(frames) == 12 and samples is not None
    assert frames[0].width * 16 == frames[0].height * 9


def test_missing_blur_filter_falls_back_without_losing_frames(tmp_path, monkeypatch):
    src = video(tmp_path / "moving.mp4", seconds=2)
    build = media_filters.Frames._after
    attempts = []

    def no_blur(self, previous, name, *args, **kwargs):
        if name == "gblur":
            attempts.append(name)
            raise ValueError("filter missing")
        return build(self, previous, name, *args, **kwargs)

    monkeypatch.setattr(media_filters.Frames, "_after", no_blur)
    out, _ = edit(src, [["crop", "square"], ["keep"]])
    _, frames, samples = tracks(out)
    assert attempts == ["gblur"] and len(frames) == 20 and samples is not None
    assert frames[0].to_image().getpixel((96, 4))[2] > 200


def test_join_different_shapes_rates_and_missing_track_on_one_clock(tmp_path):
    first = video(tmp_path / "a.mp4", seconds=1, rate=None, solid="yellow")
    second = video(tmp_path / "b.mp4", fps=20, rate=44100, size=(128, 192), variable=True)
    out, result = edit([first, second], [["join"], ["range", .5, 3.5], ["crop", "square"]])
    length, frames, samples = tracks(out)
    assert length == pytest.approx(3, abs=.01)
    assert min(colour(frames[0])[:2]) > 220
    assert colour(next(f for f in frames if f.time >= .5))[2] > 220
    assert np.max(np.abs(samples[:20000])) < .01
    marker([f for f in frames if f.time >= .5], samples, 1.5)


def test_an_offset_in_the_file_does_not_become_a_gap(tmp_path):
    src = video(tmp_path / "test.mp4", offset=3, rate=48000)
    out, result = edit(src, [["cut", .4], ["smaller"]])
    length, frames, samples = tracks(out)
    assert length == pytest.approx(2.6, abs=.01)
    assert result["width"] < 192 and result["height"] < 128
    marker(frames, samples, .6)


def test_a_delayed_sound_track_keeps_its_delay(tmp_path):
    src = video(tmp_path / "offset.mp4", delay=.3, split=1.29)
    out, _ = edit(src, [["range", .15, 2.65]])
    length, frames, samples = tracks(out)
    assert length == pytest.approx(2.5, abs=.01)
    marker(frames, samples, 1.15)


def test_an_hour_of_timestamps_and_a_seek_to_the_last_fifteen_seconds(tmp_path):
    src = video(tmp_path / "long.mp4", seconds=3600, fps=1, rate=None, split=3585, size=(64, 48))
    out, info = edit(src, [["last", 15]])
    length, frames, _ = tracks(out)
    assert length == pytest.approx(15, abs=.002)
    assert len(frames) == 15 and all(colour(frame)[0] > 220 for frame in frames)
    out, info = edit(src, [["sound", "off"]])
    with av.open(str(out)) as f:
        assert f.duration / av.time_base == 3600 and sum(1 for _ in f.decode(video=0)) == 3600


@pytest.mark.parametrize("ext,codec", [("mkv", "libx264"), ("webm", "libvpx"), ("avi", "mpeg4"), ("mpg", "mpeg2video"), ("ts", "mpeg2video")])
def test_other_video_containers(tmp_path, ext, codec):
    if codec not in av.codecs_available:
        pytest.skip("This PyAV can't generate that test input")
    src = tmp_path / ("source." + ext)
    with av.open(str(src), "w") as movie:
        v = movie.add_stream(codec, rate=25, options={"threads": "1"})
        v.codec_context.width, v.codec_context.height, v.codec_context.pix_fmt = 160, 96, "yuv420p"
        for i in range(50):
            frame = av.VideoFrame.from_image(Image.new("RGB", (160, 96), "red" if i >= 25 else "blue"))
            frame.pts = i
            movie.mux(v.encode(frame))
        movie.mux(v.encode())
    out, info = edit(src, [["last", 1]])
    length, frames, _ = tracks(out)
    assert length == pytest.approx(1, abs=.01) and colour(frames[0])[0] > 200


def test_no_sound_track_and_times_outside_the_file(tmp_path):
    src = video(tmp_path / "test.mp4", seconds=1, rate=None)
    for ops in ([["still", 1]], [["cut", 2]], [["range", 1, 2]], [["sound", "on"]]):
        with pytest.raises(CantDo):
            edit(src, ops)


def test_bad_video_and_different_endings(tmp_path):
    src = video(tmp_path / "test.mp4", seconds=1, rate=None)
    for ext in (".avi", ".mkv", ".webm", ".mov", ".jpg"):
        fake = tmp_path / ("other" + ext)
        fake.write_bytes(src.read_bytes())
        with pytest.raises(CantDo):
            edit(fake, [["mono"]])
    src.write_bytes(b"#EXTM3U\nhttps://example.com/movie.mp4")
    with pytest.raises(CantDo):
        edit(src, [["last", 1]])
    src.write_bytes(b"\x00\x00\x00\x14ftypisom" + b"\x00" * 24)
    with pytest.raises(CantDo):
        edit(src, [["last", 1]])
    assert not (tmp_path / "result.mp4").exists()


def test_the_encoder_stops_before_it_fills_the_disk(tmp_path, monkeypatch):
    src = video(tmp_path / "short.mp4", seconds=1, rate=None)
    monkeypatch.setattr(media_video, "RESERVE", 10**24)
    with pytest.raises(CantDo, match="free space"):
        edit(src, [["sound", "off"]])
