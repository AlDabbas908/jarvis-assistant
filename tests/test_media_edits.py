"""Only ordinary edits. All inputs, including the foreground mask, are made here."""
import base64
import hashlib
import io
import json
import struct
from contextlib import nullcontext
from types import SimpleNamespace

import numpy as np
import pytest
from PIL import Image, ImageDraw

from jarvis import file_work, media_edits, media_words, u2net
from jarvis.file_jobs import run_work
from jarvis.file_work import CantDo
from jarvis.media_edits import checked


@pytest.mark.parametrize("words,expected", [
    ("Remove the background", {"background": "clear"}),
    ("Remove the background from this photo", {"background": "clear"}),
    ("Remove the background from this photo and make it white", {"background": "white"}),
    ("Make the background a solid white", {"background": "white"}),
    ("Take the background off this photo", {"background": "clear"}),
    ("Cut the background out of this photo", {"background": "clear"}),
    ("Add some contrast to this photo", {"contrast": 1.15}),
    ("Make the background white", {"background": "white"}),
    ("Remove the background and make it white", {"background": "white"}),
    ("Remove the background, crop it to a square and turn it into a PNG", {"background": "clear", "crop": "square", "format": "png"}),
    ("Brighten this by 20 percent", {"brightness": 1.2}),
    ("Keep the sound on", {"sound": "on"}),
    ("Make its background white", {"background": "white"}),
    ("Give it a blue background", {"background": "blue"}),
    ("Crop this photo to a square and make it brighter", {"crop": "square", "brightness": 1.15}),
    ("Crop this to 16:9", {"crop": "wide"}),
    ("Crop this to four by five", {"crop": "4:5"}),
    ("Take a bit off the left", {"edge": ("left", 5)}),
    ("Rotate it 90 degrees counterclockwise and flip it horizontally", {"rotate": -90, "flip": "horizontal"}),
    ("Rotate clockwise 90 degrees", {"rotate": 90}),
    ("Flip this picture vertically", {"flip": "vertical"}),
    ("Straighten it", {"straighten": 0}),
    ("Straighten it by two degrees to the left", {"straighten": -2}),
    ("Resize this image to 1200 wide", {"width": 1200}),
    ("1200 wide", {"width": 1200}),
    ("Make it a 1200 pixel wide JPEG", {"width": 1200, "format": "jpeg"}),
    ("Make it a little darker and give it more contrast", {"brightness": .85, "contrast": 1.15}),
    ("Increase the contrast", {"contrast": 1.15}),
    ("Make this photo warmer", {"warmth": 15}),
    ("Make it cooler", {"warmth": -15}),
    ("Now make it black and white", {"mono": True}),
    ("Turn this into a JPEG", {"format": "jpeg"}),
    ("Convert this to P N G", {"format": "png"}),
    ("Sharpen this photo and blur the top left corner", {"sharpen": True, "blur": "top left"}),
    ("Trim this to 10 seconds and make it vertical", {"first": 10, "crop": "vertical"}),
    ("Make this vertical for Instagram", {"crop": "vertical"}),
    ("Make this vertical for a story", {"crop": "vertical"}),
    ("Make this vertical for TikTok", {"crop": "vertical"}),
    ("Trim it to 10 seconds and make it vertical for Tik Tok", {"first": 10, "crop": "vertical"}),
    ("Make this vertical for a story and keep all of it", {"crop": "vertical", "keep": True}),
    ("Post this on Instagram", None), ("Make this vertical for TikTok and post it", None),
    ("Trim this from 0:20 to 0:35", {"range": (20, 35)}),
    ("Keep the last fifteen seconds", {"last": 15}),
    ("Cut the first 5 seconds", {"cut": 5}),
    ("Cut the first half minute off", {"cut": 30}),
    ("Trim it to one minute and twenty seconds", {"first": 80}),
    ("Make it vertical keeping all of it", {"crop": "vertical", "keep": True}),
    ("Make this video square, but keep all of it", {"crop": "square", "keep": True}),
    ("Make it vertical and keep all of it", {"crop": "vertical", "keep": True}),
    ("Rotate this video right and mute it", {"rotate": 90, "sound": "off"}),
    ("Remove the sound from this video", {"sound": "off"}),
    ("Remove audio from this clip", {"sound": "off"}),
    ("Speed this video up", {"speed": 2}),
    ("Slow this video down", {"speed": .5}),
    ("Make it 1.5x faster", {"speed": 1.5}),
    ("Make this video smaller", {"smaller": True}),
    ("Join these two videos and make it wide", {"join": True, "crop": "wide"}),
    ("Take a still from this video at 1:20", {"still": 80}),
    ("Save a frame at 2.5 seconds", {"still": 2.5}),
    ("Mute", None), ("Make it louder", None), ("Turn the volume down", None), ("Hide them", None), ("Delete them", None),
    ("Join these PDFs", None), ("Rotate the monitor", None), ("Change my wallpaper", None),
    ("Show me a picture of a cat", None), ("Play the last 15 seconds of the song", None),
    ("Mute yourself", None), ("Open this photo", None), ("Make the room warmer", None),
    ("Crop this and send it to Mira", None), ("Convert this to PNG and do something else", None),
])
def test_spoken(words, expected):
    result = media_words.understand(words)
    if expected is None:
        assert result is None
    else:
        action, _ = result
        assert action.tool == "edit_media" and checked(action.text) == expected


@pytest.mark.parametrize("words", [
    "draw me a picture of a cat", "make me a picture of a red car", "generate an image of a sunset",
    "make a presentation with a picture on each slide", "create a new background for my slides", "make him a cup of tea a reminder",
    "make them wait", "remove him from the group", "add her to the call", "add mum to the chat", "take a picture of my screen",
    "take a photo", "put the video on the tv", "put some music on", "get my mum on the phone", "make a clip of that",
    "play the video of the man singing", "show me a picture of people dancing", "give me a picture of the eiffel tower",
    "cut my hair at five tomorrow", "remove the eye doctor appointment", "change my voice", "change your voice",
    "make your voice older", "add a dress to my shopping list", "add glasses to my shopping list",
    "change the arms race paragraph in my essay", "fix the head of department's name in the letter", "move my files into a folder",
    "copy the picture of her into my essay", "put that picture in my presentation", "send this photo to dad", "make the video bigger",
    "turn the video into a word document", "make a video of my essay", "get the kids to bed at eight", "let him know i'm late",
    "show me how to make a clip", "rotate my wallpaper", "change my wallpaper to a beach", "set the background to a beach",
    "make my desktop background black", "make the background darker", "delete the photo of him", "delete that video",
    "move the photos of her to a folder", "find the picture where i'm wearing glasses", "turn off the video", "put the kids video on",
    "make everyone a copy", "replace the word people with persons", "add people to the invite", "edit the paragraph about the body",
    "make a drawing of a heart",
    "make a video call to dad",
    "add music to this video", "add a transition to the video", "add captions to the clip", "add background music to this video",
    "remove her from the video call", "change the name of the man in this video script",
    "add him to the video call", "remove her from the video chat", "make a video call to my brother",
    "change the background on slide three", "make a picture book for the kids", "take a picture of the people at the door",
    "copy the photo of my face to the desktop", "delete the video of the man in the red shirt", "add a picture of her to my notes",
    "move the picture of him to the photo album", "put the clip of the dancers on the TV", "find my photo with the man behind me",
    "make the words in this document bigger", "edit the body of my email", "replace the header in my letter",
    "change the time of my eye appointment", "add two shirts to the packing list", "remove the kids from the invitation",
    "put my glasses on the shopping list", "change my voice settings",
])
def test_leave_unrelated_requests_to_their_own_handlers(words):
    assert media_words.understand(words) is None
    assert media_words.understand(words, with_media=lambda: True) is None


@pytest.mark.parametrize("words", [
    "Make me look thinner in this photo", "Swap my face with his", "Remove the man behind me", "Put me on a beach",
    "Change his shirt in this picture", "Take off her dress in this photo", "Make him look drunk in the photo",
])
def test_unmistakable_edits_of_people_need_no_context(words):
    action, sure = media_words.understand(words)
    assert sure and action.tool == "edit_media"
    with pytest.raises(CantDo, match="don't change people"):
        checked(action.text)


@pytest.mark.parametrize("words", [
    "Make her smile", "Make him look drunk",
    "Make me look younger", "Make her thinner", "Make him taller", "Make my face smoother", "Smooth her skin",
    "Change his shirt to red", "Remove the red eye from this photo",
    "Change her clothes", "Remove a person from this picture", "Remove that person", "Remove the man behind me",
    "Take the girl out", "Remove all the people", "Add a person", "Put me in the photo", "Add someone to the background",
    "Make the woman in this video wave", "Make them dance", "Make him say hello", "Change what he's saying",
    "Replace the background with a beach", "Crop this to a square and change his face", "Trim this and swap faces",
    "Swap the faces in these photos", "Make it brighter and add a second person to the photo",
    "Put a different dress on her", "Make the video show her dancing", "Make it look like he is waving",
    "Give her a mustache", "Make me skinny", "Remove my glasses", "Make the man in this photo disappear",
    "Turn my photo into a cartoon", "Turn her into a princess",
    "Make my friend dance", "Remove the background from this photo and add a person", "Add some contrast and erase Mika from the photo",
])
def test_people_and_invented_scenes_are_out(words):
    assert media_words.forbidden(words)
    action, sure = media_words.understand(words, with_media=lambda: True)
    assert sure and action.tool == "edit_media"
    with pytest.raises(CantDo, match="don't change people"):
        checked(action.text)


@pytest.mark.parametrize("words", [
    "Generate a new background", "Generate a picture of a village", "Draw me a picture of a cat",
    "Make me a picture of a red car", "Make him look drunk", "Make her smile", "Change her clothes",
])
def test_strict_planner_guard_is_independent_of_local_recognition(words):
    assert media_words.understand(words) is None
    assert media_words.forbidden(words)


@pytest.mark.parametrize("edits", [
    "", "null", "[]", {}, {"op": "rotate"}, [[]], [None], [["rotate"]], [["rotate", 360]],
    [["rotate", True]], [["mono", "yes"]], [["format", "svg"]], [["crop", "file:secret"]],
    [["edge", "top", -1]], [["edge", "left", 100]], [["blur", "face"]], [["blur", "everywhere"]],
    [["warmth", float("inf")]], [["speed", float("nan")]], [["speed", 0]], [["speed", "2"]],
    [["speed", 5]], [["width", 2.5]], [["width", 65536]], [["width", True]], [["brightness", 12]],
    [["sound", 1]], [["crop", ["square"]]], [["background", "https://example.com/photo"]],
    [["filter", "scale=1:1"]], [["exec", "oops"]], [["crop", "wide"], ["replace", "face"]],
    [["first", 1000000]], [["range", 20, 10]], [["cut", 4], ["last", 5]], [["keep"]],
    [["rotate", 90], ["rotate", -90]], [["join"], ["still", 3]], [["still", 1], ["sound", "on"]],
    [["background", "clear"], ["format", "jpeg"]], '[["mono"]]' + " " * 2100, "[" * 1200,
])
def test_nothing_outside_the_list(edits):
    with pytest.raises(CantDo):
        checked(edits)


def picture(path, size=(160, 100), **options):
    im = Image.new("RGB", size, "#325978")
    pen = ImageDraw.Draw(im)
    pen.rectangle((0, 0, size[0] // 3, size[1] - 1), fill="red")
    pen.rectangle((size[0] * 2 // 3, 0, size[0] - 1, size[1] - 1), fill="blue")
    im.save(path, **options)
    return path


def edit(src, edits, target=None):
    dst = target or src.with_name("copy" + media_edits.ending([src], checked(edits)))
    result = file_work.edit({"files": [str(src)], "edits": edits, "model": "tiny.onnx"}, dst, lambda *a: None)
    with Image.open(io.BytesIO(base64.b64decode(result["preview"].partition(",")[2]))) as preview:
        assert max(preview.size) <= 640 and not preview.getexif()
    return dst


@pytest.mark.parametrize("ending", ["jpg", "jpeg", "png", "webp"])
def test_the_camera_turned_before_we_cropped_and_its_location_stays_behind(tmp_path, ending):
    exif = Image.Exif()
    exif[274], exif[34853] = 6, {1: "N", 3: "W"}
    src = picture(tmp_path / f"test.{ending}", exif=exif)
    before = src.read_bytes()
    with Image.open(src) as original:
        assert original.getexif().get_ifd(34853)[1] == "N"
    out = edit(src, [["width", 50], ["format", "png"]])
    with Image.open(out) as im:
        assert im.size == (50, 80) and im.format == "PNG" and not im.getexif()
        assert im.getpixel((25, 3))[0] > 230 and im.getpixel((25, 75))[2] > 230
    assert src.read_bytes() == before


def test_crop_rotate_flip_and_convert_once(tmp_path):
    src = picture(tmp_path / "abc.png", size=(240, 160))
    edits = [["width", 80], ["crop", "4:5"], ["rotate", 90], ["flip", "vertical"], ["format", "jpeg"]]
    dst = edit(src, edits)
    assert dst.suffix == ".jpg"
    with Image.open(dst) as im:
        assert im.size == (80, 100) and im.format == "JPEG" and not im.getexif()
        assert im.getpixel((40, 4))[2] > 230 and im.getpixel((40, 96))[0] > 230
    assert len(list(tmp_path.iterdir())) == 2


def test_the_left_edge_only_and_colours(tmp_path):
    src = picture(tmp_path / "abc.png")
    with Image.open(edit(src, [["edge", "left", 25]])) as im, Image.open(src) as before:
        assert np.array_equal(np.array(im), np.array(before)[:, 40:])
    with Image.open(edit(src, [["brightness", 1.5], ["warmth", 10]])) as im:
        assert im.getpixel((80, 60)) == (85, 133, 170)
    with Image.open(edit(src, [["contrast", 1.6], ["mono"]])) as im:
        r, g, b = im.split()
        assert np.array_equal(r, g) and np.array_equal(g, b)
    with Image.open(edit(src, [["straighten", 8]])) as im:
        assert im.width < 160 and im.height < 100
        assert np.all(np.asarray(im).sum(axis=2) > 0)


@pytest.mark.parametrize("angle", [-12, -3, 0, 5, 13])
def test_automatic_straightening_actually_levels_the_lines(tmp_path, angle):
    src = tmp_path / "lines.png"
    im = Image.new("L", (500, 300), 255)
    for y in range(30, 270, 30):
        ImageDraw.Draw(im).line((0, y, 500, y), fill=0, width=2)
    im.rotate(angle, resample=Image.Resampling.BICUBIC, fillcolor=255).save(src)
    with Image.open(edit(src, [["straighten", 0]])) as out:
        row = np.asarray(out.convert("L"))
        assert (row.mean(axis=1) < 80).sum() >= 3
        if not angle:
            assert out.size == im.size


def test_blur_only_in_the_named_area_and_alpha_survives(tmp_path):
    src = tmp_path / "noise.png"
    im = Image.effect_noise((180, 120), 100).convert("RGBA")
    im.putalpha(130)
    im.save(src)
    with Image.open(edit(src, [["blur", "top left"]])) as out:
        assert np.array(out)[:40, :60, 0].std() < 15
        assert np.array_equal(np.array(im)[:, 60:], np.array(out)[:, 60:])
        assert np.array_equal(np.array(im)[40:], np.array(out)[40:])
        assert out.getchannel("A").getextrema() == (130, 130)
    with Image.open(edit(src, [["mono"], ["format", "jpeg"]])) as out:
        assert out.mode == "RGB" and out.getextrema()[0][0] > 115


@pytest.mark.parametrize("case", ["bad", "wrong", "huge", "large file", "large resize", "animated", "fake heic"])
def test_bad_photos_are_rejected_without_leaving_a_file(tmp_path, case, monkeypatch):
    src = tmp_path / ("test.heic" if case == "fake heic" else "test.png")
    if case in ("bad", "fake heic"):
        src.write_bytes(b"garbage")
    elif case == "wrong":
        picture(src, format="JPEG")
    elif case == "animated":
        Image.new("RGB", (32, 32), "red").save(src, save_all=True, append_images=[Image.new("RGB", (32, 32), "blue")])
    else:
        picture(src, (8, 200))
    if case == "huge":
        monkeypatch.setattr(media_edits, "PIXELS", 1000)
    if case == "large file":
        monkeypatch.setattr(media_edits, "MOST_BYTES", 10)
    with pytest.raises(CantDo):
        edit(src, [["width", 8000]] if case == "large resize" else [["mono"]])
    assert list(tmp_path.iterdir()) == [src]


def test_heic_checks_the_header_before_the_system_converter(tmp_path, monkeypatch):
    src = tmp_path / "phone.heic"
    original = picture(tmp_path / "converted.jpg")
    calls = []
    monkeypatch.setattr(file_work, "_as_jpeg", lambda file: calls.append(file) or nullcontext(original))
    monkeypatch.setattr(Image, "registered_extensions", lambda: {})
    header = b"\x00\x00\x00\x18ftypheic" + bytes(12) + b"\x00\x00\x00\x14ispe" + bytes(4)
    src.write_bytes(header + struct.pack(">II", 20000, 20000))
    with pytest.raises(CantDo, match="too large"):
        edit(src, [["mono"]])
    assert calls == []
    src.write_bytes(header + struct.pack(">II", 160, 100))
    with Image.open(edit(src, [["rotate", 90]])) as result:
        assert result.size == (100, 160)
    assert calls == [src]


class Mask:
    def get_inputs(self):
        return [SimpleNamespace(name="image")]

    def get_outputs(self):
        return [SimpleNamespace(name="mask")]

    def run(self, names, feed):
        assert names == ["mask"] and feed["image"].shape == (1, 3, 320, 320)
        assert feed["image"].dtype == np.float32 and np.isfinite(feed["image"]).all()
        return [np.array([[[[0, 1], [0, 1]]]], dtype=np.float32)]


@pytest.mark.parametrize("colour", ["clear", "white", "blue"])
def test_u2net_with_a_tiny_mask(tmp_path, monkeypatch, colour):
    monkeypatch.setattr(u2net, "_session", lambda path: Mask())
    src = picture(tmp_path / "abc.jpg")
    out = edit(src, [["background", colour]])
    with Image.open(out) as im:
        assert out.suffix == ".png" and im.size == (160, 100)
        if colour == "clear":
            assert im.mode == "RGBA" and im.getpixel((0, 10))[3] == 0 and im.getpixel((159, 10))[3] == 255
        else:
            assert im.getpixel((0, 10)) == ((255, 255, 255) if colour == "white" else (0, 0, 255))
        assert im.getpixel((155, 15))[2] > 240


def test_the_chosen_background_colour_survives_combined_edits(tmp_path, monkeypatch):
    monkeypatch.setattr(u2net, "_session", lambda path: Mask())
    src = picture(tmp_path / "test.png")
    out = edit(src, [["brightness", .75], ["background", "white"], ["warmth", 20]])
    with Image.open(out) as im:
        assert im.getpixel((0, 10)) == (255, 255, 255)
        assert im.getpixel((155, 15)) == (20, 0, 171)


class Response(io.BytesIO):
    status = 200

    def geturl(self):
        return u2net.URL


def pinned(monkeypatch, data=b"tiny model"):
    monkeypatch.setattr(u2net, "URL", "https://example.com/u2net.onnx")
    monkeypatch.setattr(u2net, "HOSTS", ("example.com", "store.example.com"))
    monkeypatch.setattr(u2net, "SIZE", len(data))
    monkeypatch.setattr(u2net, "SHA256", hashlib.sha256(data).hexdigest())
    monkeypatch.setattr(u2net, "_open", lambda: Response(data))
    return data


def test_only_the_pinned_file_can_be_kept(tmp_path, monkeypatch):
    data = pinned(monkeypatch)
    file = tmp_path / u2net.NAME
    progress = []
    u2net.fetch(file, lambda text, n: progress.append(n))
    assert file.read_bytes() == data and progress[-1] == 1
    assert u2net._verified(file) == data
    for bad in (data[:-1], data + b"x", bytes(len(data))):
        monkeypatch.setattr(u2net, "_open", lambda: Response(bad))
        with pytest.raises(CantDo, match="verify"):
            u2net.fetch(file, lambda *a: None)
        assert file.read_bytes() == data and list(tmp_path.iterdir()) == [file]
    file.write_bytes(bytes(len(data)))
    with pytest.raises(CantDo, match="verify"):
        u2net._verified(file)
    monkeypatch.setattr(u2net, "URL", "http://example.com/test")
    assert not u2net.configured()
    with pytest.raises(CantDo):
        u2net.fetch(file, lambda *a: None)


def test_three_redirects_to_the_file_store_still_require_the_pinned_bytes(tmp_path, monkeypatch):
    from urllib.request import Request

    data = pinned(monkeypatch)
    follows = u2net._Redirects()
    request = Request(u2net.URL)
    for hop in range(3):
        destination = f"https://store.example.com:443/asset?hop={hop}"
        request = follows.redirect_request(request, None, 302, "", {}, destination)
        assert request.full_url == destination
    with pytest.raises(CantDo):
        follows.redirect_request(request, None, 307, "", {}, "https://store.example.com/again")
    monkeypatch.setattr(Response, "geturl", lambda self: destination)
    file = tmp_path / u2net.NAME
    u2net.fetch(file, lambda *a: None)
    assert file.read_bytes() == data
    for corrupt in (data[:-1], bytes(len(data))):
        monkeypatch.setattr(u2net, "_open", lambda: Response(corrupt))
        with pytest.raises(CantDo, match="verify"):
            u2net.fetch(file, lambda *a: None)
        assert file.read_bytes() == data and list(tmp_path.iterdir()) == [file]


@pytest.mark.parametrize("url", [
    "http://store.example.com/a", "file:///a", "//store.example.com/a", "https://someone@store.example.com/a",
    "https://user:pass@store.example.com/a", "https://@store.example.com/a", "https://store.example.com@localhost/a",
    "https://127.0.0.1/a", "https://[::1]/a", "https://[::ffff:10.0.0.1]/a", "https://192.168.1.1/a", "https://203.0.113.5/a",
    "https://localhost/a", "https://localhost.localdomain/a", "https://printer.local/a", "https://2130706433/a",
    "https://store.example.com:444/a", "https://store.example.com.evil.example.com/a", "https://[bad/a",
])
def test_unsafe_redirects_are_rejected_before_the_next_request_and_at_the_response(monkeypatch, tmp_path, url):
    from urllib.request import Request

    pinned(monkeypatch)
    with pytest.raises(CantDo, match="verify"):
        u2net._Redirects().redirect_request(Request(u2net.URL), None, 302, "", {}, url)
    monkeypatch.setattr(Response, "geturl", lambda self: url)
    with pytest.raises(CantDo, match="verify"):
        u2net.fetch(tmp_path / u2net.NAME, lambda *args: None)
    assert not list(tmp_path.iterdir())


def test_real_file_worker_handles_one_copy_and_refuses_existing_destinations(tmp_path):
    src = picture(tmp_path / "sample.jpeg")
    dst = tmp_path / "out.png"
    request = {"job": "edit", "files": [str(src)], "to": str(dst), "edits": json.dumps([["crop", "square"], ["format", "png"]])}
    result = run_work(request, 30)
    assert result["width"] == result["height"] == 100 and result["preview"].startswith("data:image/")
    before = dst.read_bytes()
    assert "already" in run_work(request, 30)["error"] and before == dst.read_bytes()
    assert "edit" in run_work({**request, "edits": [["unknown"]]}, 30)["error"]
    assert sorted(tmp_path.iterdir()) == [dst, src]


@pytest.mark.parametrize("said", ["the first one", "the first two", "the last one", "first one please", "make it five", "2 to 3", "keep the first one"])
def test_a_bare_number_is_not_a_length(said):
    assert media_words.understand(said) is None


def test_a_length_with_its_word_or_unit_still_is():
    for said in ("trim this to 10", "keep the first 10 seconds", "the last 5 seconds", "make it 15 seconds", "0:10 to 0:20"):
        assert media_words.understand(said), said


@pytest.mark.parametrize("said", ["show everything", "keep all", "turn left", "vertical", "4 to 5"])
def test_a_bare_phrase_needs_a_photo_or_video_there(said):
    got = media_words.understand(said)
    assert got is None or not got[1]
