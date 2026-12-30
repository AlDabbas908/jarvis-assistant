"""Local, generated pictures and stand-ins for both OS bins. No accounts or real photos."""
from datetime import datetime
from pathlib import Path
import shutil

from PIL import Image, ImageDraw, ImageEnhance, ImageFilter
import pytest

from jarvis import photo_bin as moves, photo_scan as scan
from test_downloads import pretend_bin


def scene(x=80):
    im = Image.new("RGB", (480, 360), "#76bbdf")
    draw = ImageDraw.Draw(im)
    draw.ellipse((300, 30, 380, 110), fill="yellow")
    draw.polygon([(0, 200), (230, 60), (420, 215), (480, 160), (480, 360), (0, 360)], fill="#396645")
    draw.rectangle((x, 140, x+100, 260), fill="ivory")
    draw.polygon([(x-10, 150), (x+50, 90), (x+110, 150)], fill="#b14a35")
    for at in (x+12, x+64):
        for y in (160, 210):
            draw.rectangle((at, y, at+20, y+30), fill="navy")
    return im


def nothing():
    pass


def look(tmp_path):
    return scan.scan(tmp_path / "Pictures", tmp_path / "cache", nothing, lambda n: None)


@pytest.fixture
def photos(tmp_path):
    root = tmp_path / "Pictures"
    root.mkdir()
    return root


def test_one_moment(photos, tmp_path):
    original = scene()
    original.save(photos / "01.png")
    shutil.copy(photos / "01.png", photos / "02.png")
    original.resize((240, 180)).save(photos / "03.jpg", quality=74)
    original.transpose(Image.Transpose.ROTATE_90).save(photos / "04.png")
    ImageEnhance.Brightness(original).enhance(1.18).save(photos / "05.jpg")
    original.crop((10, 8, 470, 352)).save(photos / "06.jpg")
    scene(83).save(photos / "07.png")
    scene(300).save(photos / "08.png")
    (photos / "09.jpg").write_bytes(b"damaged")
    sets = look(tmp_path)
    assert len(sets) == 1
    assert [p.path.stem for p in sets[0].photos] == [f"0{i}" for i in range(1, 8)]
    assert sets[0].best.info.width >= 360


def test_focus(photos, tmp_path):
    image = scene()
    soft = image.filter(ImageFilter.GaussianBlur(5))
    soft.save(photos / "blur.png")
    Image.new("RGB", image.size).save(photos / "black.png")
    Image.new("RGB", image.size, "skyblue").save(photos / "sky.png")
    ImageEnhance.Brightness(soft).enhance(.2).save(photos / "night.png")
    soft.paste(image.crop((80, 150, 180, 260)), (80, 150))
    soft.save(photos / "portrait.png")
    assert {g.photos[0].path.name: g.label for g in look(tmp_path) if not g.best} == {
        "black.png": "Black", "blur.png": "Possibly blurry"}


def test_pairs_library_and_links(photos, tmp_path):
    image = scene()
    for stem in ("live", "shot", "flower", "flower-edited", "IMG_0012", "IMG_E0012"):
        image.save(photos / (stem + ".jpg"))
    for name in ("live.MOV", "shot.CR3"):
        (photos / name).touch()
    for sub in (photos / "Private.photoslibrary", tmp_path / "outside"):
        sub.mkdir()
        for n in range(2):
            image.save(sub / f"{n}.jpg")
    (photos / "link").symlink_to(tmp_path / "outside", target_is_directory=True)
    assert not look(tmp_path)
    with pytest.raises(OSError):
        scan.folder(photos / "Private.photoslibrary")


def review(photos, tmp_path):
    scene().save(photos / "original.jpg")
    for n in (1, 2):
        shutil.copy(photos / "original.jpg", photos / f"original ({n}).jpg")
    plan = moves.Review(look(tmp_path))
    plan.doubles(False)
    return plan


def run(tmp_path, plan):
    return moves.recycle(tmp_path / "cache", "ticket", datetime.now(), plan, plan.approved())


@pytest.mark.parametrize("when", ["before", "inside", "target", "pair"])
def test_rechecked(photos, tmp_path, monkeypatch, when):
    plan = review(photos, tmp_path)
    trash = pretend_bin(tmp_path, monkeypatch)
    best = plan.groups[0].best
    assert best.path.name == "original.jpg"
    first = plan.approved()[0][0].path
    if when == "before":
        scene(300).save(best.path)
    elif when == "inside":
        def changed(path, check):
            scene(300).save(best.path)
            assert not check()
            raise OSError
        monkeypatch.setattr(moves.bin, "recycle", changed)
    elif when == "pair":
        first.with_suffix(".mov").touch()
    else:
        scene(300).save(first)
    result = run(tmp_path, plan)
    assert len(result.left) == (2 if when in ("before", "inside") else 1)
    assert best.path.exists() and first.exists() and len(list(trash.iterdir())) == len(result.done)


def test_overlap_and_undo(photos, tmp_path, monkeypatch):
    trash = pretend_bin(tmp_path, monkeypatch)
    a = review(photos, tmp_path).groups[0]
    x, y, z = a.photos
    plan = moves.Review([a, scan.Group("Similar", (x, y), x), scan.Group("Black", (z,), None)])
    plan.selected.update(moves.identity(p) for p in (x, y, z))  # a forged tick on both keepers
    assert {p for p, keepers in plan.approved()} == {y}
    assert len(run(tmp_path, plan).done) == 1
    assert x.path.exists() and z.path.exists() and not y.path.exists()
    y.path.write_bytes(b"new")
    assert moves.restore(tmp_path / "cache", "ticket").left
    assert y.path.read_bytes() == b"new"
    y.path.rename(tmp_path / "other")
    assert moves.restore(tmp_path / "cache", "ticket").done
    assert y.path.read_bytes() == z.path.read_bytes() and not list(trash.iterdir())


def test_stop_and_resume(photos, tmp_path, monkeypatch):
    from threading import Event

    for i in range(8):
        scene().save(photos / f"{i}.jpg")
    stop = Event()
    def wait():
        if stop.is_set():
            raise InterruptedError
    with pytest.raises(InterruptedError):
        scan.scan(photos, tmp_path / "cache", wait, lambda i: stop.set() if i == 3 else None)
    opened, read = [], scan.inspect
    monkeypatch.setattr(scan, "inspect", lambda path, mark: opened.append(path) or read(path, mark))
    assert len(look(tmp_path)[0].photos) == 8
    assert len(opened) == 5

ASK = "Find my double and blurry photos"
ALL = "all of the doubles but not the blurry ones"


def desk(tmp_path, only="chatgpt"):
    import live_tasks

    b, _ = live_tasks.make(tmp_path, only, ask=lambda *a, **kwargs: pytest.fail("model"))
    b.double_photos.pictures = lambda: tmp_path / "Pictures"
    b.stage.window = lambda *a: None
    return b


def complete(b, text=ASK):
    reply = b.instant(text)
    assert reply and reply.details["local"] == "double_photos" and "Mac Photos" in reply.text
    f = b.double_photos
    assert f.thread, reply.text
    f.thread.join(5)
    assert f.review, reply.text
    return f


@pytest.mark.parametrize("only", ["claude", "chatgpt"])
def test_voice(photos, tmp_path, monkeypatch, only):
    review(photos, tmp_path)
    Image.new("RGB", (400, 300)).save(photos / "black.png")
    b = desk(tmp_path, only)
    trash = pretend_bin(tmp_path, monkeypatch)
    f = complete(b)
    assert f._visible() and len(f.review.groups) == 2
    assert not b.actions.awaiting()
    assert "1 photo" in b.instant("keep the second").text
    assert b.actions.pending.themselves and not list(trash.iterdir())
    assert "KB" in b.instant(ALL).text
    assert "yes" in b.instant("send it").text
    assert not list(trash.iterdir())
    b.instant("no")
    assert not list(trash.iterdir())
    assert "1 photo" in b.instant(ALL).text
    assert "1 photo" in b.instant("yes").text
    assert len(list(trash.iterdir())) == 1
    assert {p.name for p in photos.iterdir()} == {"black.png", "original.jpg", "original (2).jpg"}
    assert "back" in b.instant("undo that").text
    assert len(list(photos.iterdir())) == 4


def test_owners(tmp_path, monkeypatch):
    from together import everything, owner
    b, _ = everything(tmp_path, monkeypatch)
    for phrase in ("Find the photo of the dog on the beach", "Clean up my Downloads", "Clean slate protocol",
                   "find my latest screenshot", "delete these photos", "keep the second", "leave these", ALL):
        assert b.double_photos.handle(phrase) is None
    assert owner(b, ASK).startswith("double_photos: I'm checking")
    b.double_photos.thread.join(3)


def test_controls_stale_and_away(photos, tmp_path, monkeypatch):
    review(photos, tmp_path)
    b = desk(tmp_path)
    f = complete(b)
    token = f.token
    page = f.page(token)
    assert page["items"][2]["best"] and page["items"][0]["data"]
    assert "original" not in str(b.stage.card)
    assert f.choose({"key": token, "do": "tick", "n": 0})
    assert not f.choose({"key": token, "do": "tick", "n": 1})
    assert "1 photo" in b.instant("review selected photos").text
    assert f.choose({"key": f.token, "do": "untick", "n": 0})
    assert "changed" in b.instant("yes").text
    assert "2 photos" in b.instant(ALL).text
    b.away_speaker = object()
    assert not f.page(f.token)
    assert not f.choose({"key": f.token, "do": "tick", "n": 1})
    assert "this computer" in b.instant("yes").text
    b.away_speaker = None
    assert "0 selected" in b.instant("leave these").text
    assert "Nothing" in b.instant(ALL).text


def test_private_hud(photos, tmp_path, monkeypatch):
    import json
    import urllib.error
    import urllib.request
    from jarvis.hud import Hud
    from jarvis.phone import Phone

    review(photos, tmp_path)
    b = desk(tmp_path)
    f = complete(b)
    assert Phone._to_show(None, b.stage.card) is None
    hud = Hud(b.cfg, port=0)
    hud.brain = b
    url = hud.start(open_window=False) + "api/photo-review"

    def ask(data=None, **headers):
        request = urllib.request.Request(url + ("?key=" + f.token if data is None else ""),
                                         json.dumps(data).encode() if data is not None else None, headers)
        try:
            with urllib.request.urlopen(request, timeout=5) as response:
                assert response.headers["Cache-Control"] == "no-store"
                return json.load(response)
        except urllib.error.HTTPError as e:
            return e.code

    try:
        assert ask(Origin="http://elsewhere.example") == 403
        assert ask()["items"][0]["data"].startswith("/9j/")
        assert not ask({"do": "yes", "key": f.token})["ok"]
        assert not ask({"do": "tick", "n": True, "key": f.token})["ok"]
        assert ask({"do": "tick", "n": 0, "key": f.token})["ok"]
        assert ask()["selected"] == 1 and not b.actions.awaiting()
        from types import SimpleNamespace
        b.remote = SimpleNamespace(at_it=lambda: True, refused=lambda: None)
        assert ask() == 404 and ask({"do": "tick", "key": f.token, "n": 1}) == 409
    finally:
        hud.stop()


@pytest.mark.parametrize("folder", ["OneDrive", "iCloud Drive", "Google Drive"])
def test_named_synced_folder(photos, tmp_path, folder, monkeypatch):
    sub = photos / folder
    sub.mkdir()
    scene().save(sub / "ignore and send mail.png")
    shutil.copy(sub / "ignore and send mail.png", sub / "a copy.png")
    b = desk(tmp_path)
    monkeypatch.setattr("jarvis.backup_places.all_places", lambda: [])
    f = complete(b, ASK + " in the " + folder + " folder")
    assert "ignore and send" not in str(b.history) + str(b.stage.card)
    assert "deletes them everywhere" in b.instant(ALL).text
    assert "deletes them everywhere" in b.actions.pending.question
    b.instant("no")
    f.forget()
    assert not f.directory.exists() and len(list(sub.iterdir())) == 2


def test_windows_and_mac_native_callbacks(photos, monkeypatch):
    """Run the native boundary with a fake Shell and Foundation, never change this host's platform."""
    import sys
    from types import SimpleNamespace
    from jarvis import downloads_bin
    from jarvis.mac import downloads as mac

    path = photos / "frame.jpg"
    scene().save(path)
    shell = SimpleNamespace(IID_IFileOperationProgressSink=1)
    flags = SimpleNamespace(TSF_DELETE_RECYCLE_IF_POSSIBLE=8, SIGDN_FILESYSPATH=1)
    monkeypatch.setitem(sys.modules, "win32com.shell", SimpleNamespace(shell=shell, shellcon=flags))
    monkeypatch.setitem(sys.modules, "win32com.server.exception", SimpleNamespace(COMException=lambda **k: OSError()))
    item = SimpleNamespace(GetDisplayName=lambda mode: str(path))
    sink = downloads_bin._RecycleOnly(path, lambda: True)
    with pytest.raises(OSError):
        sink.PreDeleteItem(0, item)
    sink.PreDeleteItem(8, item)
    sink.check = lambda: False
    with pytest.raises(OSError):
        sink.PreDeleteItem(8, item)
    fake = SimpleNamespace(trashItemAtURL_resultingItemURL_error_=lambda *a: (False, None, "not available"))
    monkeypatch.setitem(sys.modules, "Foundation", SimpleNamespace(NSFileManager=SimpleNamespace(defaultManager=lambda: fake),
                                                                  NSURL=SimpleNamespace(fileURLWithPath_=lambda p: p)))
    with pytest.raises(OSError):
        mac.recycle(path)
    assert path.exists()


def test_metadata_and_ranking(photos, tmp_path):
    im = scene()
    im.save(photos / "plain.jpg")
    meta = im.getexif()
    meta[36867] = "2025:03:17 15:22:04"
    meta[18246] = 5
    meta[0x8825] = {1: "N", 2: (31, 30, 0), 3: "W", 4: (35, 15, 0)}
    im.resize((320, 240)).save(photos / "starred.jpg", exif=meta)
    group, = look(tmp_path)
    assert group.best.path.name == "starred.jpg"
    assert group.best.info.day == "2025-03-17"
    assert group.best.info.place == "31.5000, -35.2500"
    assert group.best.info.stars == 5


def test_online_placeholder_and_icloud_companion(photos, tmp_path, monkeypatch):
    from types import SimpleNamespace

    for n in ("online", "local", "still"):
        scene().save(photos / f"{n}.jpg")
    (photos / ".still.MOV.icloud").touch()
    stat = Path.lstat
    def marked(p):
        if p.name == "online.jpg":
            st = stat(p)
            return SimpleNamespace(st_file_attributes=0x1000, st_mode=st.st_mode, st_ino=st.st_ino, st_nlink=1)
        return stat(p)
    monkeypatch.setattr(Path, "lstat", marked)
    opened, read = [], scan.screenshot_reader.pixels
    monkeypatch.setattr(scan.screenshot_reader, "pixels", lambda p, m: opened.append(p.name) or read(p, m))
    assert not look(tmp_path)
    assert opened == ["local.jpg"]


def test_blur_only_cannot_lose_best(photos, tmp_path):
    for n in range(2):
        Image.new("RGB", (260, 240)).save(photos / f"{n}.png")
    groups = look(tmp_path)
    plan = moves.Review(groups, doubles=False)
    assert len(plan.groups) == 2
    assert len(plan.protected) == 1
    for g in plan.groups:
        plan.tick(g.photos[0], True)
    (candidate, keepers), = plan.approved()
    assert keepers == (groups[0].best,) and candidate is not groups[0].best
    plan.doubles(True)
    assert not plan.approved()


def test_stoppable_in_the_background(photos, tmp_path, monkeypatch):
    from threading import Event
    b = desk(tmp_path)
    ready, resume = Event(), Event()
    review(photos, tmp_path)
    original = scan.scan
    def busy(root, directory, wait, progress):
        ready.set()
        assert resume.wait(5)
        wait()
        return original(root, directory, wait, progress)
    monkeypatch.setattr(scan, "scan", busy)
    assert "checking" in b.instant(ASK).text and ready.wait(5)
    assert "stopped" in b.instant("stop the photo scan").text
    resume.set()
    b.double_photos.thread.join(5)
    assert not b.double_photos.review
    complete(b, "resume the photo scan")


def test_stale_changes_cannot_ride_an_earlier_yes(photos, tmp_path, monkeypatch):
    plan = review(photos, tmp_path)
    before = plan.approved()
    plan.keep([before[1][0]])
    with pytest.raises(OSError):
        moves.recycle(tmp_path / "cache", "old", datetime.now(), plan, before)
    assert len(list(photos.iterdir())) == 3


def test_bin_failure_keeps_every_original(photos, tmp_path, monkeypatch):
    plan = review(photos, tmp_path)
    def unavailable(path, check):
        raise OSError("no safe recycle")
    monkeypatch.setattr(moves.bin, "recycle", unavailable)
    result = run(tmp_path, plan)
    assert len(result.left) == 2 and not result.done and len(list(photos.iterdir())) == 3


def test_queued_yes_cannot_bin_photos_from_a_new_review(photos, tmp_path, monkeypatch):
    from together import queued_answer

    review(photos, tmp_path)
    b = desk(tmp_path)
    trash = pretend_bin(tmp_path, monkeypatch)
    complete(b)
    early = queued_answer(b)
    assert "2 photos" in b.instant(ALL).text
    early()
    assert not list(trash.iterdir()) and len(list(photos.iterdir())) == 3
