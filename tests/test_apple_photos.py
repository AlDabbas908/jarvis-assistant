"""A stand-in Mac, PhotoKit and library. No system dialogs, accounts, real photos or automation."""
from contextlib import closing
from dataclasses import replace
from datetime import date
import io
from pathlib import Path
import sqlite3
from types import SimpleNamespace

from PIL import Image
import numpy as np
import pytest

from jarvis import photo_finder as finder, photo_index as index, photo_model
from jarvis.mac import photos
from jarvis.phone import Phone
from test_photo_finder import desk, Encoder, offline, photo

APP = "Find the beach in my Photos app"
SCOPE = index.Filters(source="library")


def asset(n=0):
    return photos.Asset(f"synthetic-{n}/L0/001", 2., date(2025, 5, 1), (29.53, 35.01, ""))


class Library:
    def __init__(self, count=1):
        self.access = True
        self.count = count
        self.hidden = set()
        self.cloud = set()
        self.requests = []
        self.prompts = []
        self.deleted = set()
        buffer = io.BytesIO()
        Image.new("RGB", (320, 320), (226, 16, 20)).save(buffer, "JPEG")
        self.data = buffer.getvalue()

    def allowed(self, prompt=False):
        self.prompts.append(prompt)
        return self.access

    def items(self, wait):
        for n in range(self.count):
            wait()
            a = asset(n)
            if a not in self.deleted | self.hidden:
                yield a, a

    def current(self, a):
        if not self.access:
            raise PermissionError
        if a in self.deleted | self.hidden:
            raise FileNotFoundError
        return a

    def jpeg(self, item, size, network=False):
        self.requests.append((item, network))
        if item in self.cloud and not network:
            raise photos.InCloud
        return self.data

    def original(self, item, network=False):
        return self.jpeg(item, 0, network), "jpg"


@pytest.fixture
def mac(monkeypatch):
    library = Library()
    monkeypatch.setattr(finder, "IS_MAC", True)
    monkeypatch.setattr(photos, "Library", lambda: library)
    monkeypatch.setattr(photos, "osa", lambda *a: pytest.fail("no real Apple events"))
    return library


def search(db, library, scope=SCOPE, root=None):
    return index.search(db, root, "the beach", scope, Encoder(), lambda: None, library)


def test_routing_and_windows(tmp_path, mac, monkeypatch):
    import together

    b, _ = together.everything(tmp_path, monkeypatch)
    together.library_requests(b)
    assert finder.request(APP) == ("the beach", SCOPE)
    assert finder.request("Find my pictures of the boats in Aqaba in my Photos app")[1].place[0] == "aqaba"
    assert finder.request("Find the beach in my photos") == ("the beach", None)
    monkeypatch.setattr(finder, "IS_MAC", False)
    assert b.instant(APP).text == finder.MAC_ONLY
    assert not b.actions.awaiting() and not mac.prompts


@pytest.mark.parametrize("only", ["chatgpt", "claude"])
def test_permission_stays_local(tmp_path, mac, only, monkeypatch):
    b = desk(tmp_path, only)
    assert b.instant(APP).text == finder.ASK_LIBRARY and b.actions.pending.themselves
    b.instant("no")
    assert not mac.prompts and not b.photo_finder.folder.exists()
    b.away_speaker = object()
    assert b.photo_finder.handle(APP) == finder.HERE
    b.away_speaker = None
    assert b.instant(APP).text == finder.ASK_LIBRARY
    monkeypatch.setattr(b.actions, "_locked", lambda: True)
    b.instant("yes")
    assert not mac.prompts and not b.photo_finder.folder.exists()
    assert "beach" not in str(b.history)


def test_denied_remembered_and_changed_in_settings(tmp_path, mac, monkeypatch):
    import psutil

    mac.access = False
    marker = tmp_path / photos.MARKER
    marker.write_text(photo_model.REVISION)
    sent = []
    monkeypatch.setattr(psutil, "Process", lambda: SimpleNamespace(nice=lambda value: None))
    pipe = SimpleNamespace(send=sent.append, close=lambda: None)
    for _ in range(2):
        index.worker(pipe, SimpleNamespace(is_set=lambda: False), None, tmp_path, "the beach", SCOPE, True)
    assert sent == [(photos.DENIED, [])] * 2 and "Privacy and Security, Photos" in sent[0][0]
    assert mac.prompts == [True, False] and marker.read_text() == "denied"
    assert not index.authorized(tmp_path, replace(SCOPE, source="both"))
    assert not mac.requests and not (tmp_path / index.DATABASE).exists()
    mac.access = True
    assert index.authorized(tmp_path, SCOPE) is mac
    assert marker.read_text() == photo_model.REVISION and mac.prompts[-1] is False


def test_merged_search_and_no_package_access(tmp_path, mac):
    root = tmp_path / "Pictures"
    photo(root / "first.png", 240)
    photo(root / "Library.photoslibrary" / "originals" / "private.png", 255)
    photo(root / "Another.PHOTOLIBRARY" / "Recently Deleted" / "private.png", 255)
    with closing(sqlite3.connect(":memory:")) as db:
        page = search(db, mac, replace(SCOPE, source="both"), root)
        assert len(page) == 2 and page.assets == [None, asset()] and page.source == "both"
        assert len(search(db, mac, replace(SCOPE, place=("aqaba", 29.53, 35.01)))) == 1
        assert not search(db, mac, replace(SCOPE, month=7))
        assert "synthetic" not in str(list(db.iterdump()))
        mac.deleted.add(asset())
        assert not search(db, mac)
        assert db.execute("SELECT count(*) FROM library").fetchone() == (0,)


def test_live_photo_one_still_and_hidden_never_appears():
    # PHAssetMediaSubtypePhotoLive. Neither motion resources nor filenames are requested.
    item = SimpleNamespace(mediaType=lambda: 1, mediaSubtypes=lambda: 8, isHidden=lambda: False,
                           pixelWidth=lambda: 2048, pixelHeight=lambda: 1536, creationDate=lambda: None,
                           modificationDate=lambda: None, localIdentifier=lambda: "madeup/L0/001", location=lambda: None)
    assert photos.describe(item).identifier == "madeup/L0/001"
    item.isHidden = lambda: True
    assert photos.describe(item) is None
    item.isHidden, item.mediaType = lambda: False, lambda: 2
    assert photos.describe(item) is None
    item.mediaType, item.mediaSubtypes = lambda: 1, lambda: 4
    assert photos.describe(item) is None


def test_picture_disappeared_while_scanning(tmp_path, mac, monkeypatch):
    def deleted(a):
        raise FileNotFoundError
    monkeypatch.setattr(mac, "current", deleted)
    with closing(sqlite3.connect(":memory:")) as db:
        assert not search(db, mac)
        assert len(mac.requests) == 1  # no preview


def test_cloud_count_yes_is_only_for_the_items_asked_about(tmp_path, mac, monkeypatch):
    mac.count = 13
    mac.cloud = {asset(i) for i in range(1, 13)}
    with closing(sqlite3.connect(":memory:")) as db:
        page = search(db, mac)
        assert len(page) == 1 and page.cloud == {a.key for a in mac.cloud}
        assert not any(network for a, network in mac.requests)
        b = desk(tmp_path)
        f = b.photo_finder
        f.query = finder.request(APP)
        starts = []
        monkeypatch.setattr(f, "start", lambda q: starts.append(q) or "Looking.")
        said = f.show(0, "", page)
        assert "Photos app" in said and "12 more are only in iCloud" in said and b.actions.pending.themselves
        b.instant("no")
        assert not starts
        f.show(0, "", page)
        b.instant("yes")
        assert starts == [("the beach", replace(SCOPE, fetch=page.cloud))]
        mac.count += 1
        mac.cloud.add(asset(13))
        again = search(db, mac, starts[0][1])
        assert len(again) == 9 and again.cloud == {asset(13).key}
        assert {a.key for a, network in mac.requests if network} == page.cloud
        assert "iCloud" in f.show(0, "", again) and not b.actions.awaiting()


def test_cloud_cannot_replace_another_question_or_survive_forget(tmp_path, mac, monkeypatch):
    b = desk(tmp_path)
    f = b.photo_finder
    f.query = finder.request(APP)
    page = index.Page()
    page.source, page.cloud = "library", frozenset({asset().key})
    b.actions._ask("A different question?", lambda: "no")
    f.show(0, "", page)
    assert b.actions.pending.question == "A different question?"
    b.actions.moved_on()
    f.show(0, "", page)
    monkeypatch.setattr(f, "start", lambda q: pytest.fail("stale consent"))
    f.forget()
    b.instant("yes")
    assert not f.query and not f.assets


def test_open_and_exclusive_copy_and_phone(tmp_path, mac, monkeypatch):
    b = desk(tmp_path)
    f = b.photo_finder
    f.query = finder.request(APP)
    mac.count = 2
    with closing(sqlite3.connect(":memory:")) as db:
        page = search(db, mac)
    assert "the Photos app" in f.show(0, "", page)
    assert "synthetic" not in str(b.stage.card) and Phone._to_show(None, b.stage.card) is None
    assert "Choose" in b.instant("Open it in Photos").text
    assert b.instant("the second one")
    chosen = page.assets[1]
    calls = []
    monkeypatch.setattr(photos, "osa", lambda script, identifier: calls.append((script, identifier)) or "shown")
    assert "Opening" in b.instant("Open it in Photos").text
    assert calls[0][1] == chosen.identifier and "synthetic" not in calls[0][0]
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    desktop = tmp_path / "Desktop"
    desktop.mkdir()
    (desktop / "Photo 1.jpg").write_bytes(b"kept")
    assert "Photo 2.jpg" in b.instant("Copy that one to my Desktop").text
    assert (desktop / "Photo 1.jpg").read_bytes() == b"kept"
    assert (desktop / "Photo 2.jpg").read_bytes() == mac.data
    mac.hidden.add(chosen)
    assert b.instant("Open it in Photos").text == photos.GONE and len(calls) == 1
    b.away_speaker = object()
    assert f.handle("copy that one to my desktop") == finder.HERE
    assert "synthetic" not in str(b.history)


def test_stop_and_resume_large_library(tmp_path, mac, monkeypatch):
    """Exercise actual SQLite commits and pruning. Only the model and PhotoKit are stand-ins."""
    class Stop(Exception):
        pass

    mac.count = 30_000
    calls = 0
    vector = np.zeros(512, dtype="<f4")
    vector[0] = 1
    net = SimpleNamespace(vector=lambda **kw: vector)
    def check():
        nonlocal calls
        calls += 1
        if calls == 15_001:
            raise Stop
    def run(db, wait):
        return index.search(db, None, "the beach", SCOPE, net, wait, mac)

    path = tmp_path / index.DATABASE
    with closing(sqlite3.connect(path)) as db:
        mac.count = 1
        run(db, lambda: None)
        mac.deleted.add(asset())
        mac.count = 30_000
        with pytest.raises(Stop):
            run(db, check)
    with closing(sqlite3.connect(path)) as db:
        assert 14_950 < db.execute("SELECT count(*) FROM library").fetchone()[0] < 15_001
        assert db.execute("SELECT id FROM library WHERE id=?", (asset().key,)).fetchone()
        page = run(db, lambda: None)
        assert len(page) == 9 and page.before
        assert db.execute("SELECT count(*) FROM library").fetchone()[0] == 29_999
        assert len(mac.requests) < 30_050
        mac.requests.clear()
        assert len(run(db, lambda: None)) == 9 and len(mac.requests) == 9


def test_native_photo_requests_are_offline_by_default():
    """Drive the native selectors, including PhotoKit's degraded iCloud reply."""
    kit = photos.Library.__new__(photos.Library)
    status = 0
    def authorize(level, answer):
        nonlocal status
        assert level == photos.READ
        status = 4  # limited access
        answer(status)

    kit.photos = SimpleNamespace(authorizationStatusForAccessLevel_=lambda level: status,
                                 requestAuthorizationForAccessLevel_handler_=authorize)
    assert not kit.allowed()
    assert kit.allowed(prompt=True)
    kit.keys = {name: name for name in ("PHImageResultIsInCloudKey", "PHImageResultIsDegradedKey",
                                         "PHImageCancelledKey", "PHImageErrorKey")}
    options = {}
    kit.requests = SimpleNamespace(new=lambda: SimpleNamespace(
        setNetworkAccessAllowed_=lambda value: options.update(network=value),
        setSynchronous_=lambda value: options.update(sync=value),
        setDeliveryMode_=lambda value: options.update(mode=value)))

    def preview(item, size, mode, opts, done):
        assert options == {"network": False, "sync": True, "mode": 1} and size == (512, 512)
        done("degraded", {"PHImageResultIsInCloudKey": True, "PHImageResultIsDegradedKey": True})

    def original(item, opts, done):
        if options["network"]:
            done(b"image", "public.heic", 1, {})
        else:
            done(None, None, 1, {"PHImageResultIsInCloudKey": True})

    kit.manager = SimpleNamespace(requestImageForAsset_targetSize_contentMode_options_resultHandler_=preview,
                                  requestImageDataAndOrientationForAsset_options_resultHandler_=original)
    with pytest.raises(photos.InCloud):
        kit._get(asset(), False, 512)
    with pytest.raises(photos.InCloud):
        kit.original(asset())
    assert kit.original(asset(), True) == (b"image", "heic")


def test_explicit_permission_then_plain_search_and_stop(tmp_path, monkeypatch, mac):
    b = desk(tmp_path)
    f = b.photo_finder
    jobs = []
    stops = []
    def process(**kwargs):
        jobs.append(kwargs["args"])
        return SimpleNamespace(start=lambda: None, terminate=lambda: stops.append(True), join=lambda: None)
    ctx = SimpleNamespace(Event=lambda: None, Pipe=lambda duplex: (None, SimpleNamespace(close=lambda: None)), Process=process)
    monkeypatch.setattr(finder.multiprocessing, "get_context", lambda method: ctx)
    monkeypatch.setattr(finder, "paused", lambda brain: False)
    monkeypatch.setattr(f, "watch", lambda *a: None)
    assert b.instant("find my photos of boats").text == finder.ASK
    b.instant("yes")
    assert index.filters(jobs[-1][-2]).source == "folders"
    assert b.instant("stop the photo search").text == "I stopped the photo search."
    assert b.instant(APP).text == finder.ASK_LIBRARY
    b.instant("yes")
    assert jobs[-1][-2].source == "library"
    f.close()
    assert "Pictures and the Photos app" in b.instant("find my photos of boats").text
    assert jobs[-1][-2].source == "both"
    f.forget()
    assert not f.folder.exists() and len(stops) == 3


def test_copy_needs_its_own_yes_if_original_is_in_icloud(tmp_path, monkeypatch, mac):
    b = desk(tmp_path)
    f = b.photo_finder
    f.query = finder.request(APP)
    with closing(sqlite3.connect(":memory:")) as db:
        f.show(0, "", search(db, mac))
    mac.cloud.add(asset())
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    folder = tmp_path / "Desktop"
    folder.mkdir()
    assert "iCloud" in b.instant("copy that one to my Desktop").text
    b.instant("no")
    assert not any(flag for item, flag in mac.requests) and not list(folder.iterdir())
    assert "iCloud" in b.instant("copy that one to my Desktop").text
    b.instant("yes")
    assert mac.requests[-1] == (asset(), True)
    assert (folder / "Photo 1.jpg").read_bytes() == mac.data


def test_desktop_link_cannot_write_elsewhere(tmp_path, monkeypatch):
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    (tmp_path / "other").mkdir()
    (tmp_path / "Desktop").symlink_to(tmp_path / "other", target_is_directory=True)
    with pytest.raises(OSError):
        photos.desktop_copy(b"image", "jpg")
    assert not list((tmp_path / "other").iterdir())
