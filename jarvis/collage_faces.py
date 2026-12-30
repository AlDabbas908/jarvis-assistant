"""Optional system face rectangles on small upright copies. No identities, model downloads or saved thumbnails."""
from __future__ import annotations

import base64
import io
import subprocess
import sys

from . import screenshot_reader
from .file_work import NO_WINDOW


def _sample(im):
    small = im.copy()
    small.thumbnail((480, 480))
    small.info.clear()
    data = io.BytesIO()
    small.convert("L").save(data, "PNG")
    return data.getvalue()


def _mac(photos):
    import objc
    from Foundation import NSData, NSDictionary

    _, handler = screenshot_reader._vision_classes()
    detect = objc.lookUpClass("VNDetectFaceRectanglesRequest")
    found = {}
    for i, photo in enumerate(photos):
        with objc.autorelease_pool():
            data = _sample(photo)
            request = detect.alloc().init()
            reader = handler.alloc().initWithData_options_(NSData.dataWithBytes_length_(data, len(data)), NSDictionary.dictionary())
            ok, _ = reader.performRequests_error_([request], None)
            if ok:
                for face in request.results():
                    rect = face.boundingBox()
                    x, y = rect.origin.x, 1 - rect.origin.y
                    found.setdefault(i, []).append((x, y - rect.size.height, x + rect.size.width, y))
    return found


# One process and one detector for the batch. Only base64 PNGs on stdin, never names or commands.
_FACES = screenshot_reader._WINRT_BITMAP + r"""
$detector = [Windows.Media.FaceAnalysis.FaceDetector,Windows.Media.FaceAnalysis,ContentType=WindowsRuntime]
$face = [Windows.Media.FaceAnalysis.DetectedFace,Windows.Media.FaceAnalysis,ContentType=WindowsRuntime]
$format = [Windows.Graphics.Imaging.BitmapPixelFormat,Windows.Graphics.Imaging,ContentType=WindowsRuntime]
$reader = Await ($detector::CreateAsync()) $detector
$i = 0
while ($null -ne ($line = [Console]::ReadLine())) {
  $bytes = [IO.MemoryStream]::new([Convert]::FromBase64String($line))
  $stream = [System.IO.WindowsRuntimeStreamExtensions]::AsRandomAccessStream($bytes)
  $image = Await ($decoder::CreateAsync($stream)) $decoder
  $pic = Await ($image.GetSoftwareBitmapAsync()) $bitmap
  $gray = $bitmap::Convert($pic, $format::Gray8)
  $faces = Await ($reader.DetectFacesAsync($gray)) ([System.Collections.Generic.IList[Windows.Media.FaceAnalysis.DetectedFace]])
  foreach ($item in $faces) {
    $b = $item.FaceBox
    "$i $($pic.PixelWidth) $($pic.PixelHeight) $($b.X) $($b.Y) $($b.Width) $($b.Height)"
  }
  $gray.Dispose()
  $pic.Dispose()
  $stream.Dispose()
  $i++
}
"""


def _windows(photos):
    data = b"".join(base64.b64encode(_sample(im)) + b"\n" for im in photos)
    result = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", _FACES],
                            input=data, capture_output=True, timeout=10, check=True, creationflags=NO_WINDOW)
    found = {}
    for line in result.stdout.splitlines():
        i, w, h, x, y, width, height = map(int, line.split())
        found.setdefault(i, []).append((x / w, y / h, (x + width) / w, (y + height) / h))
    return found


def find(photos):
    try:
        if sys.platform == "darwin":
            return _mac(photos)
        if sys.platform == "win32":
            return _windows(photos)
    except Exception:
        pass  # Some machines lack the system detector or cannot run it cheaply.
    return {}
