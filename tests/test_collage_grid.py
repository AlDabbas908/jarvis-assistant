"""Synthetic pictures only. No camera, native reader or photo library."""
import base64
import io
import struct
from contextlib import nullcontext
from types import SimpleNamespace

import pytest
from PIL import Image, ImageDraw

from jarvis import collage_faces, collage_grid, file_work
from jarvis.file_jobs import run_work
from jarvis.file_work import CantDo
from test_media_edits import picture


@pytest.mark.parametrize("size", list(collage_grid.SIZES.values()))
def test_grid_fills_every_pixel_between_even_gaps_for_2_to_30(size):
    gap = round(min(size) / 180)
    for n in range(2, 31):
        sizes = ([(400, 270), (240, 400), (400, 300), (157, 113), (1000, 100)] * 6)[:n]
        boxes = collage_grid.grid(sizes, size, gap)
        assert len(boxes) == n
        # Extending every tile by one gutter on two sides must tile the entire inside exactly.
        area = 0
        for i, (x, y, a, b) in enumerate(boxes):
            assert gap <= x < a <= size[0] - gap and gap <= y < b <= size[1] - gap
            assert all(a + gap <= l or b + gap <= t or r + gap <= x or d + gap <= y for l, t, r, d in boxes[:i])
            area += (a - x + gap) * (b - y + gap)
        assert area == (size[0] - gap) * (size[1] - gap)


def test_two_portraits_beside_one_another_and_two_wide_shots_above_one_another():
    for w, h in [(200, 100), (100, 200)]:
        x, y, r, b = collage_grid.grid([(w, h)] * 2, (1000, 1000), 6)[0]
        assert (r - x) / (b - y) == pytest.approx(w / h, rel=.02)
    boxes = collage_grid.grid([(50, 100), (50, 100), (100, 50)], (1000, 1500), 6)
    assert boxes[0][1] == boxes[1][1] and boxes[2][2] == 994


def test_face_at_the_edge_and_faces_too_far_apart_to_crop():
    photo = Image.new("RGB", (150, 100), "white")
    pen = ImageDraw.Draw(photo)
    pen.rectangle((0, 20, 9, 70), fill="red")
    pen.rectangle((140, 20, 149, 70), fill="blue")
    size = (100, 100)
    right = (.93, .2, 1, .7)
    assert collage_grid.tile(photo, size, []).getpixel((99, 50)) == (255, 255, 255)
    assert collage_grid.tile(photo, size, [right]).getpixel((99, 50)) == (0, 0, 255)
    both = collage_grid.tile(photo, size, [(0, .2, .07, .7), right])
    assert both.getpixel((2, 50))[1] < 5 and both.getpixel((97, 50))[0] < 5
    vertical = Image.linear_gradient("L").resize((100, 150))
    assert 20 < collage_grid.tile(vertical, size, []).getpixel((50, 0)) < 36
    assert collage_grid.tile(vertical, size, [(.3, 0, .6, .3)]).getpixel((50, 0)) < 2


def test_windows_face_rectangles_use_one_batch_of_small_metadata_free_copies(monkeypatch):
    def detect(command, **kwargs):
        assert "DetectFacesAsync" in command[-1]
        samples = kwargs["input"].splitlines()
        assert len(samples) == 2
        for data in samples:
            with Image.open(io.BytesIO(base64.b64decode(data))) as im:
                assert im.size == (480, 240) and not im.getexif()
        return SimpleNamespace(stdout=b"1 480 240 240 60 120 60\r\n")
    monkeypatch.setattr(collage_faces.subprocess, "run", detect)
    original = Image.new("RGB", (1000, 500))
    original.info["exif"] = b"private"
    assert collage_faces._windows([original] * 2) == {1: [(.5, .25, .75, .5)]}


def test_mac_face_rectangles_count_from_the_top(monkeypatch):
    rect = SimpleNamespace(origin=SimpleNamespace(x=.6, y=.75), size=SimpleNamespace(width=.25, height=.125))
    request = SimpleNamespace(results=lambda: [SimpleNamespace(boundingBox=lambda: rect)])
    cls = SimpleNamespace(alloc=lambda: SimpleNamespace(init=lambda: request))
    reader = SimpleNamespace(performRequests_error_=lambda *args: (True, None))
    handler = SimpleNamespace(alloc=lambda: SimpleNamespace(initWithData_options_=lambda *args: reader))
    import sys
    monkeypatch.setitem(sys.modules, "objc", SimpleNamespace(lookUpClass=lambda name: cls, autorelease_pool=nullcontext))
    monkeypatch.setitem(sys.modules, "Foundation", SimpleNamespace(NSData=SimpleNamespace(dataWithBytes_length_=lambda data, n: data),
                                                                 NSDictionary=SimpleNamespace(dictionary=dict)))
    monkeypatch.setattr(collage_faces.screenshot_reader, "_vision_classes", lambda: (None, handler))
    assert collage_faces._mac([Image.new("RGB", (100, 40))]) == {0: [(.6, .125, .85, .25)]}


def worker(paths, dst, shape="square", colour="white"):
    return {"job": "collage", "files": list(map(str, paths)), "to": str(dst), "collage": [shape, colour, 0]}


def test_camera_turn_gps_new_jpeg_and_no_overwrite(tmp_path):
    exif = Image.Exif()
    exif[274], exif[34853], exif[272] = 6, {1: "N", 3: "W"}, "Fictional camera"
    src = picture(tmp_path / "turned.jpg", size=(200, 100), exif=exif)
    before = src.read_bytes()
    dst = tmp_path / "new.jpg"
    job = worker([src, picture(tmp_path / "sibling.png", size=(100, 200))], dst, colour="navy")
    result = run_work(job, 30)
    assert result["skipped"] == []
    with Image.open(io.BytesIO(base64.b64decode(result["preview"].split(",")[1]))) as thumb:
        assert thumb.size == (640, 640) and not thumb.getexif()
    with Image.open(dst) as im:
        assert im.format == "JPEG" and im.size == (2160, 2160)
        assert not im.getexif() and not ({"xmp", "comment", "icc_profile"} & im.info.keys())
        assert im.getpixel((500, 50))[0] > 235 and im.getpixel((500, 2020))[2] > 235
        for x in (4, 1079, 2156):
            assert im.getpixel((x, 300)) == pytest.approx((0, 0, 128), abs=5)
    saved = dst.read_bytes()
    assert "already" in run_work(job, 30)["error"]
    assert src.read_bytes() == before and dst.read_bytes() == saved


def test_iphone_converter_when_available_else_only_indices_leave_the_child(tmp_path, monkeypatch):
    src, converted, dst = tmp_path / "from phone.heic", picture(tmp_path / "converted.jpg"), tmp_path / "new.jpg"
    src.write_bytes(b"\x00\x00\x00\x18ftypheic" + bytes(12) + b"\x00\x00\x00\x14ispe" + bytes(4) + struct.pack(">II", 160, 100))
    monkeypatch.setattr(Image, "registered_extensions", lambda: {})
    monkeypatch.setattr(collage_faces, "find", lambda _: {})
    job = worker([src, picture(tmp_path / "other.jpg")], dst, "a4")
    def unavailable(path):
        raise CantDo("Cannot read HEIC")
    monkeypatch.setattr(file_work, "_as_jpeg", unavailable)
    assert file_work._single(job, lambda *a: None) == {"skipped": [0]}
    assert not dst.exists()
    monkeypatch.setattr(file_work, "_as_jpeg", lambda path: nullcontext(converted))
    assert file_work._single(job, lambda *a: None)["skipped"] == []
    with Image.open(dst) as im:
        assert im.size == (2480, 3508) and im.info["dpi"] == (300, 300)


@pytest.mark.parametrize("n", [1, 30, 31])
def test_bounds_and_mixed_orientations(tmp_path, monkeypatch, n):
    paths = [picture(tmp_path / f"p{i}.png", size=(157, 113) if i % 3 else (50, 80)) for i in range(n)]
    monkeypatch.setattr(collage_faces, "find", lambda _: {})
    dst = tmp_path / "copy.jpg"
    job = worker(paths, dst, "phone")
    if n == 30:
        assert file_work._single(job, lambda *a: None)["skipped"] == []
        with Image.open(dst) as im:
            assert im.size == (1080, 1920)
    else:
        with pytest.raises(CantDo):
            file_work._single(job, lambda *a: None)
        assert not dst.exists()


def test_other_still_formats_and_an_animated_image(tmp_path, monkeypatch):
    monkeypatch.setattr(collage_faces, "find", lambda photos: {})
    stills = [picture(tmp_path / f"also.{suffix}") for suffix in ("bmp", "tiff", "gif")]
    animated = tmp_path / "moving.gif"
    Image.new("RGB", (4, 4), "red").save(animated, save_all=True, append_images=[Image.new("RGB", (4, 4), "blue")])
    job = worker([*stills, animated], tmp_path / "copy.jpg")
    assert file_work._single(job, lambda *a: None)["skipped"] == [3]
