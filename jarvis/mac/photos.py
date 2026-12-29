"""Read the current still of a PhotoKit asset. Never resolve a library path."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from functools import cache
import hashlib
import os
from pathlib import Path
import threading

from . import ask_to_allow, osa
from .. import downloads_fs as fs, version_fs
from ..pictures import SMALLEST

DENIED = ask_to_allow("read your photos", "Photos")
UNAVAILABLE = "I couldn't read Photos on this Mac. Check Privacy and Security, Photos."
GONE = "That picture is no longer available in Photos. Try another search."
MARKER = "library-approved"
READ = 2  # PHAccessLevelReadWrite is the only level allowing reads. No performChanges calls.
IMAGE = 1
SCREENSHOT = 1 << 2
ALLOWED = (3, 4)  # authorized, limited
FORMATS = {"public.jpeg": "jpg", "public.png": "png", "public.heic": "heic", "public.heif": "heif",
           "public.tiff": "tiff", "public.avif": "avif", "com.compuserve.gif": "gif"}


class InCloud(Exception):
    """The image manager has no local copy of the requested rendition."""


@dataclass(frozen=True)
class Asset:
    identifier: str
    modified: float
    day: date | None
    location: tuple[float | None, float | None, str]

    @property
    def key(self):
        return hashlib.sha256(f"Photos:{self.identifier}:{self.modified}".encode()).hexdigest()


@cache
def _framework():
    """As for Vision in screenshot_reader, use the PyObjC already installed on macOS."""
    import objc
    import AppKit  # register NSImage, NSSize and NSBitmapImageRep

    bundle = objc.loadBundle("Photos", {}, bundle_path="/System/Library/Frameworks/Photos.framework", scan_classes=False)
    keys = {}
    objc.loadBundleVariables(bundle, keys, [(k, b"@") for k in (
        "PHImageResultIsInCloudKey", "PHImageErrorKey", "PHImageCancelledKey", "PHImageResultIsDegradedKey")])

    # The runtime doesn't describe the selectors' completion blocks. The first argument is the block.
    def handler(cls, selector, *types):
        block = {"retval": {"type": b"v"}, "arguments": {i: {"type": t} for i, t in enumerate((b"^v", *types))}}
        objc.registerMetaDataForSelector(cls, selector, {
            "arguments": {selector.count(b":") + 1: {"type": b"@?", "callable": block}}})

    handler(b"PHPhotoLibrary", b"requestAuthorizationForAccessLevel:handler:", b"q")
    handler(b"PHImageManager", b"requestImageForAsset:targetSize:contentMode:options:resultHandler:", b"@", b"@")
    handler(b"PHImageManager", b"requestImageDataAndOrientationForAsset:options:resultHandler:", b"@", b"@", b"I", b"@")
    return keys


def describe(item):
    """Ordinary image fetches exclude Recently Deleted. A Live Photo is one image asset."""
    if item.mediaType() != IMAGE or item.isHidden() or item.mediaSubtypes() & SCREENSHOT:
        return None
    if min(item.pixelWidth(), item.pixelHeight()) < SMALLEST:
        return None
    created, changed = item.creationDate(), item.modificationDate()
    day = date.fromtimestamp(created.timeIntervalSince1970()) if created else None
    point = item.location()
    location = (None, None, "")
    if point:
        lat, lon = point.coordinate()
        location = round(lat, 2), round(lon, 2), ""
    return Asset(str(item.localIdentifier()), changed.timeIntervalSince1970() if changed else 0, day, location)


class Library:
    def __init__(self):
        import objc

        self.keys = _framework()
        self.photos = objc.lookUpClass("PHPhotoLibrary")
        self.assets = objc.lookUpClass("PHAsset")
        self.requests = objc.lookUpClass("PHImageRequestOptions")
        self.options = objc.lookUpClass("PHFetchOptions").new()
        self.options.setIncludeHiddenAssets_(False)
        self.manager = objc.lookUpClass("PHImageManager").defaultManager()

    def allowed(self, prompt=False):
        status = self.photos.authorizationStatusForAccessLevel_(READ)
        if status == 0 and prompt:
            done = threading.Event()
            self.photos.requestAuthorizationForAccessLevel_handler_(READ, lambda status: done.set())
            if not done.wait(90):
                raise TimeoutError
            status = self.photos.authorizationStatusForAccessLevel_(READ)
        return status in ALLOWED

    def items(self, wait):
        import objc

        result = self.assets.fetchAssetsWithMediaType_options_(IMAGE, self.options)
        for i in range(result.count()):
            wait()
            with objc.autorelease_pool():
                item = result.objectAtIndex_(i)
                if asset := describe(item):
                    yield asset, item

    def current(self, asset):
        if not self.allowed():
            raise PermissionError
        result = self.assets.fetchAssetsWithLocalIdentifiers_options_([asset.identifier], self.options)
        if result.count() and describe(item := result.objectAtIndex_(0)) == asset:
            return item
        raise FileNotFoundError

    def _get(self, item, network, size=None):
        opts = self.requests.new()
        opts.setSynchronous_(True)
        opts.setNetworkAccessAllowed_(network)
        opts.setDeliveryMode_(1)  # high quality, no degraded placeholder
        result = []
        if size:
            self.manager.requestImageForAsset_targetSize_contentMode_options_resultHandler_(
                item, (size, size), 0, opts, lambda image, info: result.append((image, None, info)))
        else:
            self.manager.requestImageDataAndOrientationForAsset_options_resultHandler_(
                item, opts, lambda data, uti, orientation, info: result.append((data, uti, info)))
        if not result:
            raise OSError
        data, uti, info = result[-1]
        info = info or {}
        if not data or info.get(self.keys["PHImageResultIsDegradedKey"]):
            if info.get(self.keys["PHImageResultIsInCloudKey"]):
                raise InCloud
            raise OSError
        if info.get(self.keys["PHImageErrorKey"]) or info.get(self.keys["PHImageCancelledKey"]):
            raise OSError
        return data, uti

    def jpeg(self, item, size, network=False):
        from AppKit import NSBitmapImageRep, NSBitmapImageFileTypeJPEG

        image, _ = self._get(item, network, size)
        bitmap = NSBitmapImageRep.imageRepWithData_(image.TIFFRepresentation())
        data = bitmap and bitmap.representationUsingType_properties_(NSBitmapImageFileTypeJPEG, {})
        if not data:
            raise OSError
        return bytes(data)

    def original(self, item, network=False):
        data, uti = self._get(item, network)
        if str(uti) not in FORMATS:
            raise OSError
        return bytes(data), FORMATS[str(uti)]


def open_item(asset):
    # Only the PhotoKit identifier goes into argv. No album, caption, filename or query.
    answer = osa('''
        set wanted to item 1 of argv
        tell application "Photos"
            try
                set chosen to media item id wanted
                spotlight chosen
                activate
                return "shown"
            on error
                return "missing"
            end try
        end tell
    ''', asset.identifier)
    if answer != "shown":
        raise FileNotFoundError


def desktop_copy(data, suffix):
    """Exclusive create inside the checked Desktop. No user- or asset-supplied file name."""
    folder = Path.home() / "Desktop"
    if suffix not in FORMATS.values():
        raise ValueError
    version_fs.parents(folder)
    with fs.guard(folder, fs.directory(folder)) as directory:
        for n in range(1, 1001):
            name = f"Photo {n}.{suffix}"
            try:
                fd = os.open(name, os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_NOFOLLOW, 0o600, dir_fd=directory)
            except FileExistsError:
                continue
            with os.fdopen(fd, "wb") as dest:
                dest.write(data)
            return name
    raise OSError
