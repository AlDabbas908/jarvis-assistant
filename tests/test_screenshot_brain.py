"""Made-up screenshots, an in-memory reader and a stand-in opener. No screen, Pictures folder or OCR service."""
import threading
import time
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest

from jarvis import downloads_fs as fs, screenshot_reader, screenshot_words as words, version_fs
from jarvis.conversation import hidden
from jarvis.deeds import Deeds
from jarvis.screenshot_brain import ASK, COVERED, UNAVAILABLE, Screenshots


@pytest.fixture
def desk(tmp_path, monkeypatch):
    import live_tasks

    import psutil
    monkeypatch.setattr(psutil, "sensors_battery", lambda: None)
    monkeypatch.setattr("jarvis.screenshot_brain.sys", SimpleNamespace(platform="darwin"))
    brain, _ = live_tasks.make(tmp_path, "claude", ask=lambda *a: pytest.fail("no model"))
    root = tmp_path / "Captures"
    root.mkdir()
    clock = [datetime.now() - timedelta(seconds=10)]
    reads, scans, opened = [], [], []
    def folders():
        scans.append(True)
        return [root]
    def read(data):
        reads.append(data)
        return data.decode()
    brain.files.opener = opened.append
    brain.deeds = brain.actions.deeds = Deeds(brain, tmp_path / "deeds.json")
    def restart():
        brain.screenshots = Screenshots(brain, folders=folders, read=read, app=lambda: "Browser", now=lambda: clock[0])
        return brain.screenshots
    shots = restart()
    def say(text):
        result = brain.instant(text)
        return result.text if result else ""
    def on():
        assert say("sort my screenshots") == ASK
        assert "new screenshots" in say("yes")
        clock[0] = datetime.now() + timedelta(seconds=5)
    def make(n, text):
        path = root / f"Screenshot ({n}).png"
        path.write_text(text, encoding="utf-8")
        return path
    return SimpleNamespace(b=brain, s=shots, root=root, clock=clock, reads=reads, scans=scans, opened=opened,
                           say=say, on=on, make=make, restart=restart)


def test_consent_is_local_explicit_and_survives_restart(desk):
    d = desk
    assert not d.s.store.path.exists()
    assert d.s.poll() == "" and not d.scans
    assert d.say("sort my screenshots") == ASK
    assert d.b.actions.pending.themselves and not d.scans
    d.say("what time is it")
    d.say("yes")
    assert not d.s.since and not d.s.store.path.exists()
    d.on()
    assert d.restart().since == d.s.since
    assert "stopped" in d.say("stop sorting my screenshots")
    assert not d.restart().since
    assert not d.reads


@pytest.mark.parametrize("said", ["take a screenshot", "find my latest screenshot", "sort my Downloads", "sort my pictures",
                                  "sort my screenshots by size", "remind me to sort my screenshots", "message Omar the screenshot of the bus",
                                  "find the photo of the bus times", "what was that called before?", "the second one", "read that screenshot"])
def test_leaves_other_commands_alone(desk, said):
    assert desk.s.handle(said) is None
    assert not desk.scans


@pytest.mark.parametrize("name", ["Screenshot (14).png", "Screenshot 2026-12-26 at 11.30.45.png", "Screenshot 2026-12-26 123045.png",
                                  "Bildschirmfoto 2026-12-26 um 11.30.45.png", "Capture d’écran 2026-12-26 à 11.30.45.jpg"])
def test_system_names_only(name, tmp_path):
    assert screenshot_reader.system_named(tmp_path / name)
    assert not screenshot_reader.system_named(tmp_path / "Screenshot of my drawing.png")
    assert not screenshot_reader.system_named(tmp_path / "Screenshot (14).png.download")


def test_stability_identity_and_non_screenshots(desk, monkeypatch):
    d = desk
    d.on()
    src = d.make(1, "unfinished")
    (d.root / "Holiday.png").write_text("holiday")
    (d.root / "Screenshot (2).png").symlink_to(d.root / "Holiday.png")
    d.s.poll()
    src.write_text("Bus times, line 12")
    d.s.poll()
    assert not d.reads
    d.b.gaming = SimpleNamespace(playing="A game")
    d.s.poll()
    d.b.gaming.playing = ""
    monkeypatch.setattr(version_fs, "saving_power", lambda: True)
    d.s.poll()
    assert not d.reads
    monkeypatch.setattr(version_fs, "saving_power", lambda: False)
    monkeypatch.setattr("psutil.sensors_battery", lambda: SimpleNamespace(power_plugged=False, percent=10))
    d.s.poll()
    assert not d.reads
    monkeypatch.setattr("psutil.sensors_battery", lambda: SimpleNamespace(power_plugged=True, percent=10))
    d.s.poll()
    assert d.reads == [b"Bus times, line 12"] and not src.exists()
    row, = d.s.store.entries()
    dest = Path(row["path"])
    assert dest.name.startswith("Bus times, line 12 - ") and dest.parent.name == "Web"
    assert dest.read_bytes() == d.reads[0] and (d.root / "Holiday.png").exists()


def test_old_confirmed_snapshot_and_restart_undo(desk):
    d = desk
    src = d.make(1, "Chemistry homework")
    d.clock[0] = datetime.now() + timedelta(seconds=3)
    d.on()
    d.s.poll()
    assert not d.reads
    assert "1 older screenshot" in d.say("sort my old screenshots too")
    d.make(2, "Not in the snapshot")
    d.s.poll()
    assert not d.reads
    d.say("yes")
    d.s.poll()
    d.s.poll()
    assert d.reads == [b"Chemistry homework"]
    row, = d.s.store.entries()
    assert Path(row["path"]).parent.name == "School"
    # Simulate a crash before the ordinary deed list was saved.
    d.b.deeds.path.unlink(missing_ok=True)
    d.b.deeds = d.b.actions.deeds = Deeds(d.b, d.b.deeds.path)
    s = d.restart()
    assert "old name" in d.say("what was that called before?")
    assert src.name in s.card["text"]
    assert "undo" in d.say("undo that").lower()
    assert "back" in d.say("yes").lower()
    assert src.read_text() == "Chemistry homework" and not s.rows()


def test_collisions_undo_and_deleted_rows(desk):
    d = desk
    d.on()
    original = [d.make(n, "Receipt for a ticket") for n in (1, 2)]
    for _ in range(3):
        d.s.poll()
    entries = d.s.store.entries()
    assert len(entries) == 2 and len({r["path"] for r in entries}) == 2
    assert all(Path(r["path"]).parent.name == "Receipts" for r in entries)
    original[0].write_text("someone else owns this name")
    assert "left 1" in d.say("put my screenshots back")
    assert original[0].read_text() == "someone else owns this name"
    assert original[1].read_text() == "Receipt for a ticket"
    entry, = d.s.store.entries()
    Path(entry["path"]).unlink()
    assert not d.s.rows()
    original[0].unlink()
    d.s.poll()
    d.s.poll()
    assert d.reads == [b"Receipt for a ticket"] * 2


@pytest.mark.parametrize("raw,secret", [
    ("Wi-Fi password\nblue flower", "blue flower"), ("violet\nWi-Fi password", "violet"),
    ("Code: 835912", "835912"), ("Receipt\n4111 1111 1111 1111", "4111"),
    ("Email sara@example.com", "example.com"), ("API key\nmade-up-secret", "made-up-secret"),
    ("sk-abcdefghijk123456789", "abcdefgh"), ("482951 is your login code", "482951"),
])
def test_credentials_leave_neither_search_text_nor_names(raw, secret):
    parts = words.describe(raw, "Browser")
    assert secret not in " ".join(parts)
    if "Wi-Fi" in raw:
        assert parts[0] == parts[2] == "Wi-Fi password"


def test_secret_not_in_journal_or_history_and_read_only_on_request(desk):
    d = desk
    d.on()
    d.make(1, "Wi-Fi password\nblue flower")
    d.s.poll()
    d.s.poll()
    row, = d.s.store.entries()
    assert "Wi-Fi password -" in row["name"]
    assert b"blue flower" not in d.s.store.path.read_bytes()
    assert d.say("find the screenshot with the Wi-Fi password") == "Shall I open that screenshot?"
    assert not d.opened and d.s.card["private"] and row["name"] in d.s.card["text"]
    speech = d.say("read that screenshot")
    assert "Wi-Fi password" in speech and "Wi-Fi password" not in hidden(speech)
    assert "Wi-Fi password" not in d.b.history[-1][1]
    assert not d.opened


def test_rank_date_and_the_second_one(desk):
    d = desk
    d.on()
    d.make(1, "Bus times, line 12\nWest station")
    d.make(2, "Bus times, line 9\nWest station")
    d.make(3, "School timetable")
    for _ in range(4):
        d.s.poll()
    d.clock[0] += timedelta(days=1)
    assert "open" in d.say("find the screenshot of the bus tirnes from yesterday")
    assert len(d.s.choices) == 2
    second = d.s.store.entries(d.s.choices[1])[0]
    assert "open" in d.say("the second one") and not d.opened
    assert d.say("yes").startswith("Opening") and d.opened == [second["path"]]
    d.clock[0] += timedelta(days=6)
    assert "open" in d.say("find the screenshot of the bus times from last week")
    d.clock[0] += timedelta(days=14)
    assert "couldn't find" in d.say("find the screenshot of the bus times from last week")


def test_cloud_busy_and_fallback(desk, monkeypatch):
    d = desk
    d.on()
    busy, cloud, good = [d.make(n, "Text") for n in (1, 2, 3)]
    original = fs.stamp
    def available(p):
        if p == busy:
            raise OSError("in use")
    def stamp(p, *args, **kwargs):
        if p == cloud:
            raise OSError("placeholder")
        return original(p, *args, **kwargs)
    monkeypatch.setattr(fs, "available", available)
    monkeypatch.setattr(fs, "stamp", stamp)
    def unavailable(data):
        d.reads.append(data)
        raise ValueError("OCR unavailable")
    d.s.read = unavailable
    d.s.poll()
    assert d.s.poll() == UNAVAILABLE
    row, = d.s.store.entries()
    assert row["name"].startswith("Browser - ") and busy.exists() and cloud.exists() and not good.exists()
    d.make(4, "Second")
    assert not d.s.poll() and not d.s.poll()
    assert d.reads == [b"Text", b"Second"]


def test_off_during_ocr_drops_result(desk):
    d = desk
    d.on()
    path = d.make(1, "School timetable")
    reading, finish = threading.Event(), threading.Event()
    def read(data):
        reading.set()
        assert finish.wait(4)
        return data.decode()
    d.s.read = read
    d.s.poll()
    thread = threading.Thread(target=d.s.poll)
    thread.start()
    try:
        assert reading.wait(4)
        assert "stopped" in d.say("stop sorting my screenshots")
    finally:
        finish.set()
        thread.join(4)
    assert path.exists() and not d.s.rows()


def test_off_limits_and_revalidation_after_ocr(desk):
    d = desk
    d.on()
    d.s.app = lambda: "1Password"
    private = d.make(1, "Private")
    d.s.poll()
    d.s.poll()
    assert not d.reads
    d.s.app = lambda: "Browser"
    changing = d.make(2, "First text")
    def edit(data):
        changing.write_text("Changed during OCR")
        return data.decode()
    d.s.read = edit
    d.s.poll()
    d.s.poll()
    assert private.exists() and changing.exists() and not d.s.store.entries()


def test_old_source_name_or_replaced_destination_cannot_be_opened(desk):
    d = desk
    d.on()
    d.make(1, "Receipt for books")
    d.s.poll()
    d.s.poll()
    assert "open" in d.say("find the screenshot about books")
    dest = Path(d.s.store.entries()[0]["path"])
    # A link with the old name is a different file, even if the old target still exists.
    dest.rename(dest.with_suffix(".old"))
    dest.symlink_to(dest.with_suffix(".old"))
    assert "no longer" in d.say("yes") and not d.opened


def test_does_not_move_through_a_link_or_read_readonly_files(desk, monkeypatch):
    import os

    d = desk
    d.on()
    protected = d.make(1, "School timetable")
    loose = d.make(2, "School timetable")
    elsewhere = d.root.parent / "elsewhere"
    elsewhere.mkdir()
    (d.root / "School").symlink_to(elsewhere, target_is_directory=True)
    access = os.access
    monkeypatch.setattr(os, "access", lambda path, mode: path != protected and access(path, mode))
    d.s.poll()
    d.s.poll()
    assert d.reads == [b"School timetable"]
    assert protected.exists() and loose.exists() and not list(elsewhere.iterdir())


def test_windows_reader_passes_only_bytes_to_a_hidden_local_process(monkeypatch):
    import subprocess

    calls = []
    monkeypatch.setattr(screenshot_reader, "sys", SimpleNamespace(platform="win32"))
    monkeypatch.setattr(subprocess, "CREATE_NO_WINDOW", 1, raising=False)
    monkeypatch.setattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 2, raising=False)
    def run(args, **kwargs):
        calls.append((args, kwargs))
        return SimpleNamespace(stdout="9\tFile Edit View\n31\tBus times\nnoise\n12\tLine 12\n".encode())
    monkeypatch.setattr(subprocess, "run", run)
    assert screenshot_reader.read(b"made-up pixels") == "Bus times\nFile Edit View\nLine 12"
    (argv, kw), = calls
    assert argv[0] == "powershell" and "Windows.Media.Ocr" in argv[-1]
    assert kw["input"] == b"made-up pixels" and kw["creationflags"] == 3 and kw["check"]


def test_windows_folders_use_only_screenshot_locations(tmp_path, monkeypatch):
    monkeypatch.setattr(screenshot_reader, "sys", SimpleNamespace(platform="win32"))
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    for key in ("OneDrive", "OneDriveConsumer", "OneDriveCommercial"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("OneDrive", str(tmp_path / "Cloud"))
    # Mask the real Windows known-folder lookup, even if this test is running on Windows.
    import sys

    monkeypatch.setitem(sys.modules, "win32com.shell", None)
    assert set(screenshot_reader.folders()) == {base / "Pictures" / "Screenshots" for base in (tmp_path, tmp_path / "OneDrive", tmp_path / "Cloud")}


def test_watcher_sleeps_until_consent_then_stops(desk, monkeypatch):
    from jarvis import screenshot_brain

    d = desk
    monkeypatch.setattr(screenshot_brain, "POLL", .01)
    monkeypatch.setattr(screenshot_reader, "background", lambda: None)
    seen = threading.Event()
    d.s.folders = lambda: seen.set() or [d.root]
    d.s.start(lambda text: pytest.fail("nothing to announce"))
    assert d.s.thread is None and not seen.is_set()
    d.on()
    worker = d.s.thread
    try:
        assert seen.wait(2)
        d.say("stop sorting my screenshots")
        worker.join(2)
        assert not worker.is_alive()
    finally:
        d.s.close()


@pytest.mark.parametrize("raw,title", [("Summer sale\nUse the promo code at the till", "Summer sale"), ("Bus times\nPin this chat\nLine 12 at 08:15", "Bus times"),
                                       ("Parser notes\nnext token is read", "Parser notes")])
def test_everyday_words_are_no_secret(raw, title):
    name, _, text = words.describe(raw, "")
    assert name == title and raw.splitlines()[-1].split()[-1] in text


@pytest.mark.parametrize("raw,secret", [("Your PIN\n4821", "4821"), ("Your code is\nAB12-CD34", "AB12"), ("token: x9y8z7", "x9y8z7"), ("Backup codes\nsunset", "sunset")])
def test_everyday_words_beside_a_code_are(raw, secret):
    assert secret not in " ".join(words.describe(raw, ""))


@pytest.mark.parametrize("said,what", [("Find the screenshot with the Wi-Fi password", "find"), ("where's the screenshot of the bus times?", "find"),
                                       ("open the screenshot that says summer sale", "find"), ("organise my screenshots", "on"), ("turn off screenshot brain", "off")])
def test_other_ways_to_say_it(said, what):
    assert words.command(said)[0] == what


def test_code_titles_and_system_unsafe_names():
    assert words.describe("Visual Studio Code\nimport math", "")[1] == "Code"
    assert words.describe("Visual Studio Code\nOTP: sunset", "") == ("Verification code", "Code", "Verification code")
    assert not words.describe('CON.report <test> | *', "")[0].startswith("CON.")


def test_mac_bridge_uses_native_options_and_recognized_lines(monkeypatch):
    from contextlib import nullcontext
    import sys

    native_options = object()
    request = SimpleNamespace(setPreferBackgroundProcessing_=lambda value: None)
    def observation(line, tall):
        return SimpleNamespace(topCandidates_=lambda n: [SimpleNamespace(string=lambda: line)], boundingBox=lambda: SimpleNamespace(size=SimpleNamespace(height=tall)))
    request.results = lambda: [observation("Chrome File Edit View", .02), observation("Bus times", .06), observation("Line 12", .03)]
    def init(data, options):
        assert options is native_options and data == b"image"
        return SimpleNamespace(performRequests_error_=lambda requests, error: (requests == [request], None))
    handler = SimpleNamespace(alloc=lambda: SimpleNamespace(initWithData_options_=init))
    recognize = SimpleNamespace(alloc=lambda: SimpleNamespace(init=lambda: request))
    monkeypatch.setattr(screenshot_reader, "_vision_classes", lambda: (recognize, handler))
    monkeypatch.setitem(sys.modules, "objc", SimpleNamespace(autorelease_pool=nullcontext))
    monkeypatch.setitem(sys.modules, "Foundation", SimpleNamespace(NSData=SimpleNamespace(dataWithBytes_length_=lambda data, n: data[:n]),
                                                                  NSDictionary=SimpleNamespace(dictionary=lambda: native_options)))
    assert screenshot_reader._vision(b"image") == "Bus times\nChrome File Edit View\nLine 12"


# --- searching them where they are, without sorting ---

def aged(path, seconds):
    import os
    at = time.time() - seconds
    os.utime(path, (at, at))
    return path


def drain(d, most=20):
    return [line for _ in range(most) if (line := d.s.look())]


def test_finds_old_ones_without_moving_them(desk):
    d = desk
    bus = aged(d.make(1, "Bus times, line 12"), 9000)
    aged(d.make(2, "Chicken pasta recipe"), 500)
    (d.root / "Trip").mkdir()
    aged(d.make(3, "Hotel in Petra"), 700).rename(d.root / "Trip" / "Screenshot (3).png")
    (d.root / "Holiday.png").write_text("holiday")
    said = d.say("find the screenshot with the bus times")
    assert "your 3 screenshots" in said and "Nothing is moved" in said and d.b.actions.pending.themselves
    assert not d.s.look() and not d.reads
    assert "I'll tell you" in d.say("yes")
    line, = drain(d)
    assert line.startswith("I've found")
    assert d.reads == [b"Chicken pasta recipe", b"Hotel in Petra", b"Bus times, line 12"]  # the newest first, and each only once
    assert d.say("show me that screenshot") == "Shall I open that screenshot?" and bus.name in d.s.card["text"]
    assert d.say("yes").startswith("Opening") and d.opened == [str(bus)]
    assert bus.exists() and not d.s.since and not d.s.store.tickets()
    d.restart()
    assert "open" in d.say("do I have a screenshot of the hotel in Petra?") and not drain(d) and len(d.reads) == 3
    assert "haven't renamed" in d.say("what was that called before?")


def test_a_new_one_is_read_too_and_none_matching_is_said_once(desk):
    d = desk
    aged(d.make(1, "Bus times"), 100)
    d.say("find the screenshot about giraffes")
    d.say("yes")
    assert drain(d) == ["I've read all your screenshots, and none of them matches."]
    aged(d.make(2, "A tall giraffe"), 50)
    assert "is one I haven't read" in d.say("find the screenshot about giraffes")
    assert drain(d)[0].startswith("I've found")


def test_stopping_and_deleting(desk):
    d = desk
    aged(d.make(1, "Bus times"), 100)
    aged(d.make(2, "School lunch"), 90)
    d.say("search my screenshots")
    d.say("yes")
    drain(d)
    keys = {r["text"]: r["ticket"] for r in d.s.store.entries()}
    d.s.forget([keys["Bus times"]])
    d.s.seen = None
    assert not drain(d) and len(d.reads) == 2 and [r["text"] for r in d.s.store.entries()] == ["School lunch"]
    d.s.forget()
    assert not d.s.looking and not drain(d) and not d.s.rows()
    assert "Shall I" in d.say("find the screenshot about lunch")
    d.say("yes")
    drain(d)
    left = d.s.store.entries()[0]["ticket"]
    d.s.forget([left])
    assert "forgotten" in d.say("stop reading my screenshots")
    assert not d.s.rows() and len(list(d.root.iterdir())) == 2
    d.s = d.restart()
    assert not d.s.looking
    before = len(d.reads)
    d.say("search my screenshots")
    d.say("yes")
    drain(d)
    d.on()
    assert "1 older" in d.say("sort my old screenshots too")  # one of the two was deleted from the list by hand, so it stays out for good
    assert len(d.reads) == before + 1 and len(d.s.rows()) == 1


def test_a_secret_is_found_but_never_kept(desk):
    d = desk
    aged(d.make(1, "Netflix password\nblue flower"), 100)
    aged(d.make(2, "Bus times"), 90)
    d.say("search my screenshots")
    d.say("yes")
    drain(d)
    said = d.say("find the screenshot with my Netflix password")
    assert "can't tell which" in said and "Password (Screenshot (1).png)" in d.s.card["text"] and "Bus" not in d.s.card["text"]
    assert b"blue flower" not in d.s.store.path.read_bytes()
    assert "couldn't find" in d.say("find the screenshot with the zebra")


def test_nothing_is_put_up_or_opened_while_the_screen_is_shared(desk):
    d = desk
    aged(d.make(1, "Bus times"), 100)
    d.say("search my screenshots")
    d.say("yes")
    drain(d)
    assert "open" in d.say("find the screenshot with the bus times")
    d.b.screen_share = SimpleNamespace(on=True, handle=lambda *a, **k: None, ears=True)
    assert d.s.covered()
    assert d.b.actions.pending.run() == COVERED and not d.opened
    d.s._clear()
    assert d.s.handle("find the screenshot with the bus times") == COVERED and not d.s.card


def test_a_password_app_in_front_is_never_read(desk):
    d = desk
    aged(d.make(1, "Bus times"), 100)
    d.say("search my screenshots")
    d.say("yes")
    drain(d)
    d.s.app = lambda: "1Password"
    aged(d.make(2, "My vault"), 5)
    d.clock[0] = datetime.now()
    drain(d)
    d.clock[0] += timedelta(minutes=5)
    d.s.seen = None
    assert not drain(d) and d.reads == [b"Bus times"]


def test_reading_waits_for_a_game_and_gives_up_without_a_text_reader(desk):
    d = desk
    for n in range(4):
        aged(d.make(n, "Bus times"), 100 + n)
    d.b.gaming = SimpleNamespace(playing="A game")
    d.say("find the screenshot with the bus times")
    assert "out of the game" in d.say("yes") and not drain(d)
    d.b.gaming.playing = ""
    def broken(data):
        raise ValueError("no text reader")
    d.s.read = broken
    line, = drain(d)
    assert "text reader isn't working" in line and not d.s.rows()


def test_sorting_and_searching_side_by_side(desk):
    d = desk
    aged(d.make(1, "Bus times"), 100)
    d.say("search my screenshots")
    d.say("yes")
    drain(d)
    said = "sort my screenshots"
    d.say(said)
    assert "1 already there" in d.say("yes")
    d.clock[0] = datetime.now() + timedelta(seconds=5)
    new = d.make(2, "School timetable")
    d.s.seen = None
    drain(d)
    d.s.poll()
    d.s.poll()
    drain(d)
    assert not new.exists() and len(d.reads) == 2 and len(d.s.store.entries()) == 2
    d.say("sort my old screenshots too")
    d.say("yes")
    lines = [line for _ in range(4) if (line := d.s.poll())]
    assert len(lines) == 1 and "sorted 1 older screenshot." in lines[0]
    d.s.seen = None
    drain(d)
    assert len(d.s.store.entries()) == 2 and len(d.reads) == 3
    assert "stopped sorting" in d.say("stop sorting my screenshots") and d.s.looking
    assert "open" in d.say("find the screenshot with the bus times")


def test_older_ones_that_cannot_be_moved_are_counted(desk, monkeypatch):
    d = desk
    aged(d.make(1, "Bus times"), 100)
    aged(d.make(2, "Hotel"), 100)
    d.on()
    d.say("sort my old screenshots too")
    d.say("yes")
    monkeypatch.setattr(fs, "available", lambda p: (_ for _ in ()).throw(OSError("in use")) if "(2)" in p.name else None)
    line, = [line for _ in range(12) if (line := d.s.poll())]
    assert "sorted 1 older" in line and "left 1 where it was" in line


@pytest.mark.parametrize("said,what", [
    ("do I have a screenshot of the bus times?", "the bus times"), ("which screenshot has the Wi-Fi password", "the wi-fi password"),
    ("search my screenshots for chicken pasta", "chicken pasta"), ("find the bus times in my screenshots", "the bus times"),
    ("find my old screenshots about Petra", "petra"), ("where's the screenshot I took of the recipe", "the recipe"),
    ("Can you find the screenshot that mentions Omar please?", "omar"), ("find the screenshot of the recipe and open it", "the recipe"),
])
def test_ways_to_ask(said, what):
    assert words.command(said) == ("find", what)


@pytest.mark.parametrize("said", ["find the screenshot of the recipe and send it to Omar", "take a screenshot of the recipe",
                                  "delete the screenshot of the recipe", "find my screenshots", "show me that screenshot"])
def test_not_for_searching(desk, said):
    assert desk.s.handle(said) is None and not desk.reads


def test_short_words_must_be_right_and_a_misreading_is_forgiven():
    now = datetime(2026, 12, 26)
    def row(n, text):
        return {"ticket": str(n), "at": now.timestamp() - n, "name": "", "text": text}
    items = [row(1, "but us bug"), row(2, "the bus to town"), row(3, "Chemlstry homework")]
    assert words.matches("the bus", items, now) == ["2"]
    assert words.matches("chemistry homework", items, now) == ["3"]
    assert words.matches("the", items, now) == []


def test_a_thousand_screenshots_are_searched_quickly():
    import random
    rng, now = random.Random(1), datetime(2026, 12, 26)
    vocabulary = ["".join(rng.choices("abcdefghijklmnoprstuvw", k=rng.randint(3, 10))) for _ in range(20000)]
    items = [{"ticket": str(n), "at": n, "name": "", "text": " ".join(rng.choices(vocabulary, k=300))} for n in range(1000)]
    items[7]["text"] += " chemistry timetable"
    began = time.process_time()
    assert words.matches("chemistry timetable", items, now)[0] == "7"
    assert time.process_time() - began < 2


def test_what_cannot_be_read_ends_and_does_not_stop_the_rest_after_a_restart(desk):
    d = desk
    aged(d.make(9, "Bus times"), 50)
    def read(data):
        if data == b"broken":
            raise ValueError("not a picture")
        return data.decode()
    d.s.read = read
    for n in range(4):
        aged(d.make(n, "broken"), 100 + n)
    aged(d.make(5, ""), 200)
    d.say("find the screenshot with a zebra")
    d.say("yes")
    assert drain(d) == ["I've read all your screenshots, and none of them matches. There were 5 I couldn't read."]
    d.restart().read = read
    assert not drain(d) and not d.s.unable
    aged(d.make(6, "Dentist"), 20)
    drain(d)
    assert "open" in d.say("find the screenshot with the dentist")


def test_the_found_one_is_shown_once_and_a_date_that_cannot_be_is_said(desk):
    d = desk
    aged(d.make(1, "Bus times"), 50)
    assert "date" in d.say("find the screenshot of the bus from 99999999999 days ago")
    d.say("find the screenshot of the bus times")
    d.say("yes")
    drain(d)
    assert "open" in d.say("show me that screenshot")
    assert d.s.handle("show me that screenshot") is None


@pytest.mark.parametrize("raw,secret", [
    ("Kennwort\nSommerregen", "Sommerregen"), ("Senha\ngirassol", "girassol"), ("Wachtwoord zonnebloem", "zonnebloem"), ("Пароль\nподсолнух", "подсолнух"),
    ("密码 qwertyui", "qwertyui"), ("Şifre papatya", "papatya"), ("SSID Home\nKey sunflower-garden", "sunflower"), ("Sign in\nUsername moh\nBlueGiraffe!", "BlueGiraffe"),
    ("Email\n••••••••\nBlueGiraffe!", "BlueGiraffe"), ("my login for school\nBlueGiraffe!", "BlueGiraffe"), ("Backup words\n1 apple 2 river", "river"), ("Sicherheitscode Sonne", "Sonne")])
def test_secrets_in_old_pictures_with_other_labels(raw, secret):
    assert secret.casefold() not in " ".join(words.describe(raw, "")).casefold()


def test_a_sign_in_button_on_a_page_is_no_secret():
    assert "chicken" in words.describe("Chicken recipes\nSign in  Subscribe", "")[2].casefold()
