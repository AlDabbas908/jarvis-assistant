"""Voice, the planner, the shared file worker, helper and 'undo that' on synthetic files only."""
import json
import os
import threading
import time
from pathlib import Path

import pytest
from PIL import Image

import live_tasks
from jarvis import downloads_bin, file_work, media_jobs, u2net
from jarvis.actions.runner import Action, Plan, parse_plan
from jarvis.file_jobs import FileJobs, run_work
from jarvis.files import Files, Index
from jarvis.messages import Contacts, Messages
from test_clips import Discord
from test_file_jobs import Front, pick, say
from test_media_edits import Mask, picture, pinned
from test_messages import FakeWhatsApp


def work(request, wait):
    try:
        assert request["job"] == "edit"
        return file_work.edit(request, Path(request["to"]), lambda *a: None)
    except file_work.CantDo as e:
        return {"error": str(e)}


@pytest.fixture
def voice(tmp_path, monkeypatch):
    folder = tmp_path / "picked"
    folder.mkdir()
    notes = tmp_path / "notes"
    notes.mkdir()
    b, _ = live_tasks.make(notes, "claude", ask=lambda *a, **k: pytest.fail("no model needed"))
    files = Files(Index([folder]), lambda x: None, lambda x: None)
    b.files = b.actions.files = files
    b.opened, b.told, b.binned = [], [], []
    b.file_jobs = b.actions.file_jobs = FileJobs(files, Front(), b.opened.append, work=work)
    b.file_jobs.deeds = b.deeds
    b.file_jobs.edits.model = tmp_path / "voices" / u2net.NAME
    b.folder = folder

    def announce(text):
        b.history.append(("(job completed)", text))
        b.told.append(text)

    def recycle(path, check):
        assert path.parent == folder and check()
        b.binned.append(path)
        path.rename(tmp_path / f"bin-{len(b.binned)}{path.suffix}")
    b.file_jobs.announce = announce
    monkeypatch.setattr(downloads_bin, "recycle", recycle)
    monkeypatch.setattr(media_jobs, "QUICK", 5)
    yield b
    b.file_jobs.edits.close()


def done(b):
    thread = b.file_jobs.edits._thread
    thread.join(15)
    assert not thread.is_alive()
    assert b.file_jobs.edits.jobs[0]["state"] == "done", (b.told, b.file_jobs.edits.jobs)
    return b.file_jobs.made[0]


def test_from_selection_to_result_to_undo_and_previous_copy(voice):
    b = voice
    src = picture(b.folder / "Lake.jpg")
    taken = b.folder / "Lake (edited).png"
    taken.write_bytes(b"my own file")
    before = src.read_bytes()
    pick(b, src)
    answer = say(b, "Crop this photo to a square, resize it to 100 wide and convert it to PNG")
    assert "PNG" in answer and not b.told
    first = done(b)
    assert first == b.folder / "Lake (edited) (2).png" and first.parent == src.parent
    assert b.files.just_found().path == str(first)
    assert len(list(b.folder.iterdir())) == 3
    with Image.open(first) as im:
        assert im.size == (100, 100) and im.getpixel((50, 50))[0] != im.getpixel((50, 50))[2]
    assert "black and white" in say(b, "now make it black and white")
    second = done(b)
    assert second != first and b.files.just_found().path == str(second)
    with Image.open(second) as im:
        assert im.size == (100, 100) and len(set(im.getpixel((50, 50)))) == 1
    assert "edited copy" in say(b, "undo that")
    assert b.binned == [second] and not second.exists() and first.exists()
    assert b.files.just_found().path == str(first) and b.file_jobs.made == [first]
    assert "PNG" in say(b, "now flip it vertically")
    with Image.open(done(b)) as im:
        assert im.size == (100, 100)
    assert src.read_bytes() == before and taken.read_bytes() == b"my own file"


def test_open_photo_worker_preview_and_open_it(voice):
    from jarvis.hud import EventBus
    from jarvis.hud.stage import Stage

    b = voice
    src = picture(b.folder / "Field.png")
    pick(b, src, folder_window=False)
    b.file_jobs.work = run_work
    b.stage = Stage(EventBus())
    answer = say(b, "Rotate this picture to the left")
    out = done(b)
    assert "PNG" in answer and out.is_file() and b.opened == []
    card = b.stage.card
    assert card["kind"] == "media" and card["private"] and card["name"] == out.name
    assert card["preview"] == b.file_jobs.edits.preview.key and str(b.folder) not in json.dumps(card)
    assert not card["video"] and b.file_jobs.edits.preview.poster.startswith(b"\xff\xd8")
    assert "Opening" in say(b, "open it") and b.opened == [str(out)]


def test_consecutive_undos_go_back_one_result_at_a_time(voice):
    from datetime import timedelta

    b = voice
    src = picture(b.folder / "original.png")
    pick(b, src)
    say(b, "make this photo square")
    first = done(b)
    b.files._last_at -= timedelta(seconds=150)
    pick(b)
    say(b, "now make it black and white")
    second = done(b)
    assert second != first and "edited copy" in say(b, "undo that")
    assert b.files.just_found().path == str(first)
    assert "edited copy" in say(b, "undo that")
    assert b.binned == [second, first] and list(b.folder.iterdir()) == [src]
    assert b.files.just_found().path == str(src)


def test_followups_prefer_it_but_this_can_switch_to_another_selection(voice):
    from datetime import timedelta

    b = voice
    pick(b, picture(b.folder / "first.png"))
    say(b, "crop this to a square")
    done(b)
    b.files._last_at -= timedelta(seconds=150)
    pick(b)
    assert "brighter" in say(b, "now make it brighter")
    with Image.open(done(b)) as im:
        assert im.size == (100, 100)
    b.files._last_at -= timedelta(seconds=150)
    assert "cooler" in say(b, "make this cooler")
    with Image.open(done(b)) as im:
        assert im.size == (100, 100)
    pick(b, picture(b.folder / "second.png", size=(56, 90)))
    say(b, "make this warmer")
    with Image.open(done(b)) as im:
        assert im.size == (56, 90)


def test_speech_uses_one_action_and_refuses_before_looking_for_a_file(voice):
    b = voice
    for said in ("Remove the man in the background", "Make him say hello in this video", "Make me younger in this photo", "Crop this and change her face"):
        assert "don't change people" in say(b, said)
    assert not b.file_jobs.edits.jobs and not b.opened
    assert "Select" in say(b, "crop this photo to a square")
    a, c = (picture(b.folder / f"{name}.png") for name in "ac")
    pick(b, a, c)
    assert "just one" in say(b, "rotate this photo left")
    assert "video" in say(b, "join these two videos")
    assert not b.file_jobs.edits.jobs


def test_short_requests_depend_on_whats_in_front_or_just_edited(voice):
    b = voice
    requests = ("Make her smile", "Make him look drunk", "Make him say hello", "Make me younger")
    pick(b, b.folder / "notes.txt")
    for words in requests:
        assert b.file_jobs.edits.understand(words) is None
    pick(b, picture(b.folder / "portrait.jpg"), folder_window=False)
    for words in requests:
        assert "don't change people" in say(b, words)
    assert not b.file_jobs.edits.jobs
    say(b, "make this vertical for Instagram")
    result = done(b)
    pick(b)
    for words in requests:
        assert "don't change people" in say(b, words)
    assert b.file_jobs.made == [result]
    with Image.open(result) as im:
        assert im.width * 16 == im.height * 9


@pytest.mark.parametrize("as_list", [False, True])
def test_the_planner_gets_one_checked_action_only(voice, as_list):
    b = voice
    src = picture(b.folder / "test.webp")
    pick(b, src)
    assert "- edit_media:" in b._plan_prompt("frame the photo for a profile picture")
    reply = {"actions": [{"tool": "edit_media", "target": "this", "text": '[["crop","square"],["width",80]]'}], "say": "untrue"}
    if as_list:
        reply["actions"][0]["text"] = [["crop", "square"], ["width", 80]]
    said = b.actions.run(parse_plan(json.dumps(reply)))
    assert "80-pixel" in said and "untrue" not in said
    with Image.open(done(b)) as im:
        assert im.size == (80, 80)
    before = set(b.folder.iterdir())
    for how in ('[["crop","square"],["run","anything"]]', '[["speed",-1]]', '[["crop","../../other"]]', '["filter","abc"]'):
        assert "edit" in b.actions.run(Plan(actions=[Action("edit_media", "this", how)]))
    good = Action("edit_media", "this", '[["mono"]]')
    assert "just the edits" in b.actions.run(Plan(actions=[good, good]))
    assert "just the edits" in b.actions.run(Plan(actions=[good], later="open it"))
    assert "Select" in b.actions.run(Plan(actions=[Action("edit_media", "../a", good.text)]))
    for request in ("remove the man from this photo", "make her smile", "make him look drunk", "generate an image of a sunset",
                    "swap my face with his", "take off her dress in this photo", "add glasses to my shopping list"):
        b.actions.heard = request
        assert "don't change people" in b.actions.run(Plan(actions=[good]))
    assert set(b.folder.iterdir()) == before


def test_replaced_copy_and_unavailable_bin_are_left_alone(voice, monkeypatch):
    b = voice
    src = picture(b.folder / "test.png")
    pick(b, src)
    say(b, "rotate this photo left")
    out = done(b)

    def no_bin(path, check):
        raise OSError("no bin")
    monkeypatch.setattr(downloads_bin, "recycle", no_bin)
    assert "couldn't" in say(b, "undo that") and out.exists()
    size, stamp = out.stat().st_size, out.stat().st_mtime_ns
    out.rename(b.folder / "mine.png")
    out.write_bytes(b"x" * size)
    os.utime(out, ns=(stamp, stamp))
    assert "changed" in say(b, "undo that")
    assert out.exists() and src.exists() and not b.binned


def messaging(b):
    wa = FakeWhatsApp(people=["Mira Dale"])
    wa.send_file_to = lambda name, file: wa.sent.append((name, file.read_bytes())) or "delivered"
    b.actions.messages = Messages(b.actions, Contacts(b.folder.parent / "contacts.md"), wa, Discord())
    return wa


def test_send_only_after_yes_and_only_the_edited_copy(voice):
    b = voice
    wa = messaging(b)
    src = picture(b.folder / "test.jpg")
    pick(b, src)
    say(b, "crop this photo to a square")
    out = done(b)
    question = b.instant("send it to Mira on WhatsApp").text
    assert "Shall I send it?" in question and "edited photo" in question and not wa.sent
    assert "delivered" in b.instant("yes").text
    assert wa.sent == [("Mira Dale", out.read_bytes())] and wa.sent[0][1] != src.read_bytes()


def test_large_transparent_edit_is_sent_as_a_smaller_transparent_png_only_after_yes(voice):
    from io import BytesIO

    b = voice
    wa = messaging(b)
    src = b.folder / "transparent.png"
    image = Image.effect_noise((256, 128), 80).convert("RGBA")
    image.paste((0, 0, 0, 0), (0, 0, 80, 128))
    image.save(src)
    pick(b, src)
    say(b, "flip this photo horizontally")
    result = done(b)
    original = result.read_bytes()
    assert len(original) > 12000
    delivery = b.file_jobs.edits._delivery
    delivery.limit = .012
    assert "smaller copy" in b.instant("send it to Mira on WhatsApp").text
    for _ in range(200):
        if b.told:
            break
        time.sleep(.025)
    assert b.told and "Shall I send it?" in b.told[-1] and not wa.sent
    assert "delivered" in b.instant("yes").text
    [(who, data)] = wa.sent
    assert who == "Mira Dale" and len(data) <= 12000
    with Image.open(BytesIO(data)) as small:
        assert small.format == "PNG" and small.mode == "RGBA"
        assert small.getpixel((0, 0))[3] == 255 and small.getpixel((small.width - 1, 0))[3] == 0
    assert result.read_bytes() == original and set(b.folder.iterdir()) == {src, result}
    delivery.last.forget_copy()


def test_changed_since_the_question_is_never_sent(voice):
    b = voice
    wa = messaging(b)
    pick(b, picture(b.folder / "test.png"))
    say(b, "rotate this picture to the left")
    out = done(b)
    assert "Shall I send it" in b.instant("send it to Mira on WhatsApp").text
    out.write_bytes(b"replacement")
    assert "changed" in b.instant("yes").text and not wa.sent


def test_a_refusal_does_not_offer_to_send_the_wrong_picture(voice):
    b = voice
    wa = messaging(b)
    pick(b, picture(b.folder / "test.png"))
    say(b, "rotate this picture to the left")
    done(b)
    assert "don't change people" in say(b, "remove that person")
    assert b._about_file_jobs("send it to Mira on WhatsApp") is None
    assert not b.actions.awaiting() and not wa.sent


def test_background_question_explains_the_real_size_and_privacy_without_connecting(voice):
    b = voice
    pick(b, picture(b.folder / "photo.jpg"))
    assert u2net.configured()
    ask = say(b, "remove the background")
    assert all(word in ask for word in ("U2-Net", "one-time", "about 176 MB", "Your photo stays on this computer", "Shall I download it?"))
    assert b.actions.awaiting() and b.instant("no")
    assert not b.file_jobs.edits.jobs and not b.file_jobs.edits.model.exists()


def test_background_model_needs_real_approval_and_is_reused(voice, monkeypatch):
    b = voice
    requests = []
    from test_media_edits import Response
    data = pinned(monkeypatch)
    monkeypatch.setattr(u2net, "_open", lambda: requests.append(1) or Response(data))
    monkeypatch.setattr(u2net, "_session", lambda path: Mask())
    src = picture(b.folder / "test.jpg")
    pick(b, src)
    first = say(b, "remove the background")
    assert "U2-Net" in first and "10 bytes" in first and "Shall I" in first
    assert not requests and not b.file_jobs.edits.model.exists()
    assert b.instant("no") and not requests and list(b.folder.iterdir()) == [src]
    assert "Shall I" in say(b, "make the background white")
    assert not requests
    assert b.instant("yes")
    out = done(b)
    assert b.file_jobs.edits.model.read_bytes() == data and requests == [1]
    assert out.suffix == ".png" and len(b.told) == 1
    with Image.open(out) as im:
        assert im.getpixel((0, 0)) == (255, 255, 255)
    assert "transparent" in say(b, "remove the background")
    assert done(b) != out and requests == [1]


def test_model_unavailable_has_no_side_effects(voice, monkeypatch):
    b = voice
    monkeypatch.setattr(u2net, "URL", "")
    pick(b, picture(b.folder / "test.jpg"))
    assert "isn't ready" in say(b, "remove the background")
    assert not b.actions.awaiting() and not b.file_jobs.edits.jobs and len(list(b.folder.iterdir())) == 1


def test_stop_the_actual_worker_removes_its_partial_file(voice, monkeypatch):
    """Stand in for a slow encoder, in a real child, after it has begun writing."""
    import subprocess
    import sys

    b = voice
    src = picture(b.folder / "test.jpg")
    pick(b, src)
    b.file_jobs.work = run_work
    monkeypatch.setattr(media_jobs, "QUICK", .05)
    launch = subprocess.Popen
    code = ('import json,sys,time,pathlib\n'
            'dst = pathlib.Path(json.load(sys.stdin)["to"])\n'
            'dst.write_bytes(b"only part")\n'
            'print(json.dumps({"progress":.35,"detail":"Encoding"}),flush=True)\n'
            'time.sleep(15)\n')

    def encoder(command, **kwargs):
        assert command[1:] == ["-m", "jarvis.file_work"]
        return launch([sys.executable, "-c", code], **kwargs)
    monkeypatch.setattr(subprocess, "Popen", encoder)
    assert "when it's ready" in say(b, "rotate this picture left")
    for _ in range(100):
        rows = b.helpers.snapshot()
        if rows and rows[0]["progress"]:
            break
        time.sleep(.03)
    row = next(j for j in rows if j["kind"] == "edit")
    assert row["progress"] == .35 and "35%" in row["detail"]
    assert not b.helpers.stop(row["id"])  # the display needs a confirmation
    assert "Stopped" in say(b, "stop the edit")
    b.file_jobs.edits._thread.join(4)
    assert not b.file_jobs.edits._thread.is_alive()
    assert not b.told and list(b.folder.iterdir()) == [src] and not b.file_jobs.made
    assert not b.helpers.stop(row["id"], confirmed=True)


@pytest.mark.parametrize("stall", [False, True])
def test_worker_wait_is_an_idle_limit(voice, stall):
    from io import BytesIO

    killed = threading.Event()

    class Worker:
        stdin = BytesIO()
        kill = killed.set

        @property
        def stdout(self):
            if stall:
                assert killed.wait(2)
                return
            for i in range(8):
                assert not killed.wait(.08)
                yield json.dumps({"progress": i / 8, "detail": "Encoding"})
            yield '{"width": 120}'

        def wait(self):
            pass

        def poll(self):
            return 0

    jobs = voice.file_jobs.edits
    jobs.jobs = [{"state": "running"}]
    result = jobs.follow(Worker(), b"{}", .4)
    assert result == ({"error": "It took too long"} if stall else {"width": 120})
    assert killed.is_set() == stall and jobs._process is None
    jobs.jobs.clear()


def test_name_taken_or_source_changed_during_encoding(voice):
    b = voice
    src = picture(b.folder / "test.png")
    pick(b, src)
    other = b.folder / "test (edited).png"

    def race(request, wait):
        result = work(request, wait)
        other.write_bytes(b"mine")
        return result

    b.file_jobs.work = race
    assert "already" in say(b, "crop this photo to a square")
    assert other.read_bytes() == b"mine" and not b.file_jobs.made

    def changed(request, wait):
        result = work(request, wait)
        src.write_bytes(b"new contents")
        return result

    b.file_jobs.work = changed
    assert "changed" in say(b, "crop this photo to a square")
    assert set(b.folder.iterdir()) == {src, other} and not b.file_jobs.made


def test_join_by_voice_beside_the_first_file_then_send_it(voice, monkeypatch):
    from test_media_video import video
    from jarvis import media_video

    b, ready = voice, threading.Event()
    wa = messaging(b)
    first = video(b.folder / "z.mp4", seconds=1, rate=None)
    second = video(b.folder.parent / "a.mp4", seconds=1, solid="yellow")
    pick(b, first, second)
    encode = media_video._write

    def cpu(dst, parts, size, ops, codec, report):
        assert ready.wait(5)
        assert [p.path for p in parts] == [first, second]
        return encode(dst, parts, size, ops, "libx264", report)

    monkeypatch.setattr(media_video, "_write", cpu)
    assert "I'll tell you" in say(b, "join these two videos and make it square")
    assert b.helpers.snapshot()[0]["state"] == "running"
    ready.set()
    out = done(b)
    assert out.parent == first.parent and out.suffix == ".mp4"
    assert b.told == ["I saved a joined 2-second square video."]
    question = b.instant("send it to Mira on WhatsApp").text
    assert "Shall I send it?" in question and "edited video" in question and not wa.sent
    assert "delivered" in b.instant("yes").text
    assert wa.sent == [("Mira Dale", out.read_bytes())]


def test_local_display_can_seek_only_in_the_current_unchanged_result(voice, monkeypatch):
    from urllib.error import HTTPError
    from urllib.request import Request, urlopen

    from jarvis.hud import Hud
    from jarvis import media_video
    from test_media_video import video

    b = voice
    hud = Hud(b.cfg, weather=None, port=0)
    hud.brain, b.stage = b, hud.stage
    monkeypatch.setattr(hud.lock, "started", lambda port: None)
    src = video(b.folder / "test.mp4", seconds=2)
    pick(b, src)
    encode = media_video._write
    monkeypatch.setattr(media_video, "_write", lambda dst, parts, size, ops, codec, report: encode(dst, parts, size, ops, "libx264", report))
    assert "I'll tell you" in say(b, "trim this to 1 second and make it vertical")
    out, card = done(b), hud.stage.card
    assert card["private"] and card["video"] and card["name"] == out.name
    assert str(b.folder) not in json.dumps(card) and len(json.dumps(card)) < 600
    base = hud.start(open_window=False) + "api/edited?key="
    still = base + card["preview"]
    movie = still + "&video=1"

    def rejected(url, code=404, **headers):
        with pytest.raises(HTTPError) as error:
            urlopen(Request(url, headers=headers), timeout=3)
        assert error.value.code == code
    try:
        with urlopen(still, timeout=3) as response:
            assert response.headers["Content-Type"] == "image/jpeg" and response.read().startswith(b"\xff\xd8")
        data = out.read_bytes()
        for interval, expected in [("bytes=0-12", data[:13]), ("bytes=-8", data[-8:]), ("bytes=44-", data[44:])]:
            with urlopen(Request(movie, headers={"Range": interval}), timeout=3) as response:
                assert response.status == 206 and response.headers["Cache-Control"] == "no-store"
                assert response.headers["Content-Type"] == "video/mp4" and response.read() == expected
        rejected(movie, 416, Range="bytes=999999999-")
        rejected(movie, 416, Range="bytes=0-1,2-3")
        rejected(movie, 403, Origin="https://example.com")
        rejected(base + "other&video=1")
        rejected(base + "test.mp4")
        hud.lock._viewers = 1
        rejected(movie)
        rejected(still)
        hud.lock._viewers = 0
        out.write_bytes(b"not the result")
        rejected(movie)
        hud.stage.hide("card")
        rejected(still)
    finally:
        hud.stop()


def test_user_can_stop_the_download_before_a_model_is_kept(voice, monkeypatch):
    from test_media_edits import Response

    b, waiting, read = voice, threading.Event(), threading.Event()
    data = pinned(monkeypatch)

    class Slow(Response):
        def read(self, n):
            waiting.set()
            assert read.wait(5)
            return super().read(n)

    monkeypatch.setattr(u2net, "_open", lambda: Slow(data))
    src = picture(b.folder / "test.jpg")
    pick(b, src)
    assert "Shall I" in say(b, "remove the background")
    assert b.instant("yes") and waiting.wait(5)
    assert "Stopped" in say(b, "cancel the photo edit")
    read.set()
    edits = b.file_jobs.edits
    edits._thread.join(5)
    assert not edits._thread.is_alive() and not b.told
    assert not list(edits.model.parent.iterdir()) and list(b.folder.iterdir()) == [src]
