"""Identify system screenshots and read their pixels with the computer's own text reader. Nothing is saved here."""
from __future__ import annotations

import ctypes
import os
import plistlib
import re
import subprocess
from dataclasses import dataclass
from functools import lru_cache
import sys
from pathlib import Path

from . import downloads_fs as fs

# Snipping Tool, Print Screen and macOS (including Jarvis's own screencapture).
_NAME = re.compile(r"(?:screenshot|screen shot|bildschirmfoto|bildschirmaufnahme|capture d[’']écran|captura (?:de pantalla|de tela)|"
                   r"schermopname|schermata|скриншот|لقطة الشاشة|スクリーンショット|屏幕截图|螢幕截圖|스크린샷)"
                   r"[ _-]*(?:\(\d+\)|\d{4}[-_ .]?\d{2}[-_ .]?\d{2}(?:[ T_]+(?:at |um |à |a las |alle )?\d{1,2}[.:_-]?\d{2}[.:_-]?\d{2}"
                   r"(?:[ .]*(?:am|pm))?)?)(?: \(\d+\))?", re.I)
EXTENSIONS = {".png", ".jpg", ".jpeg", ".tif", ".tiff", ".heic", ".gif", ".bmp"}


def folders():
    if sys.platform == "darwin":
        from .mac.pc import screenshots
        return [screenshots()]
    if sys.platform == "win32":
        roots = [Path.home() / "Pictures" / "Screenshots", Path.home() / "OneDrive" / "Pictures" / "Screenshots"]
        for var in ("OneDrive", "OneDriveConsumer", "OneDriveCommercial"):
            if home := os.environ.get(var):
                roots.append(Path(home) / "Pictures" / "Screenshots")
        try:
            from win32com.shell import shell
            roots.append(Path(shell.SHGetKnownFolderPath("{B7BEDE81-DF94-4682-A7D8-57A52620B86F}", 0x4000, None)))
        except Exception:
            pass
        return list(dict.fromkeys(roots))
    return []


def system_named(path):
    if path.suffix.lower() not in EXTENSIONS:
        return False
    if _NAME.fullmatch(path.stem):
        return True
    if sys.platform == "darwin":
        # Finder writes a tiny property list even when the system uses a different language.
        value = ctypes.create_string_buffer(256)
        get = ctypes.CDLL(None).getxattr
        length = get(os.fsencode(path), b"com.apple.metadata:kMDItemIsScreenCapture", value, len(value), 0, 1)
        if length > 0:
            data = value.raw[:length]
            if data in (b"1", b"true"):
                return True
            try:
                return plistlib.loads(data) in (True, "1")
            except (ValueError, plistlib.InvalidFileException):
                pass
    return False


def is_one(path):
    """Whether a picture in a screenshot folder is a screenshot. On Windows the folder is for nothing else, so one the user renamed is too."""
    return path.suffix.lower() in EXTENSIONS and (sys.platform == "win32" or system_named(path))


def low_battery():
    try:
        import psutil
        battery = psutil.sensors_battery()
        return bool(battery and not battery.power_plugged and battery.percent <= 20)
    except (ImportError, OSError, NotImplementedError):
        return False


def background():
    """Only the watcher thread, leaving the voice loop at its ordinary priority."""
    if sys.platform == "darwin":
        ctypes.CDLL(None).pthread_set_qos_class_self_np(0x09, 0)  # QOS_CLASS_BACKGROUND
    elif sys.platform == "win32":
        ctypes.windll.kernel32.SetThreadPriority(ctypes.c_void_p(-2), -1)  # current thread, below normal


def front_app():
    if sys.platform == "darwin":
        from AppKit import NSWorkspace
        app = NSWorkspace.sharedWorkspace().frontmostApplication()
        return str(app.localizedName() or "") if app else ""
    if sys.platform == "win32":
        from .actions.screen import WindowsScreen
        return WindowsScreen().front_program().removesuffix(".exe")
    return ""


def pixels(path, mark):
    """Pin the local file for the read. Neither reader reopens a pathname."""
    if fs.stamp(path) != mark:
        raise OSError("file changed")
    with os.fdopen(fs.read_fd(path, os.O_RDONLY | getattr(os, "O_NONBLOCK", 0)), "rb") as f:
        st = os.fstat(f.fileno())
        if (st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns) != mark[:4] or fs.stamp(path) != mark:
            raise OSError("file changed")
        data = f.read(mark.size + 1)
        if len(data) != mark.size or fs.stamp(path) != mark:
            raise OSError("file changed")
        return data


def title_first(lines):
    """The text of (height, line) pairs, with the largest writing first. The top of a screen is mostly a menu bar, and a title is larger than that."""
    titles = [i for i, (_, text) in enumerate(lines) if len(re.findall(r"[^\W\d_]{2,}", text)) >= 2]
    if titles:
        lines = [lines[at := max(titles, key=lambda i: lines[i][0])], *lines[:at], *lines[at+1:]]
    return "\n".join(text for _, text in lines)


@lru_cache(maxsize=1)
def _vision_classes():
    import objc
    objc.loadBundle("Vision", {}, bundle_path="/System/Library/Frameworks/Vision.framework", scan_classes=False)
    # Without the optional Vision wrapper PyObjC needs the NSError out parameter's direction.
    objc.registerMetaDataForSelector(b"VNImageRequestHandler", b"performRequests:error:", {
        "retval": {"type": b"Z"}, "arguments": {3: {"type_modifier": b"o"}}})
    objc.registerMetaDataForSelector(b"VNRecognizedText", b"boundingBoxForRange:error:", {
        "arguments": {3: {"type_modifier": b"o"}}})
    return objc.lookUpClass("VNRecognizeTextRequest"), objc.lookUpClass("VNImageRequestHandler")


def _vision(data, size=None, language="", *, seen=None, boxes=False):
    import objc
    from Foundation import NSData, NSDictionary
    with objc.autorelease_pool():
        recognize, handle = _vision_classes()
        request = recognize.alloc().init()
        request.setPreferBackgroundProcessing_(True)
        if size:
            if language:
                request.setRecognitionLanguages_([language])
            elif hasattr(request, "setAutomaticallyDetectsLanguage_"):
                request.setAutomaticallyDetectsLanguage_(True)
            request.setUsesLanguageCorrection_(False)  # serial numbers and unfamiliar names
        handler = handle.alloc().initWithData_options_(NSData.dataWithBytes_length_(data, len(data)), NSDictionary.dictionary())
        ok, error = handler.performRequests_error_([request], None)
        if not ok:
            raise ValueError("Vision unavailable")
        if seen:
            return seen([(item.boundingBox(), str(best[0].string())) for item in request.results() if (best := item.topCandidates_(1))])
        if size:
            return list(_vision_words(request.results(), *size))
        if boxes:
            out = []
            for item in request.results():
                if best := item.topCandidates_(1):
                    rect = item.boundingBox()
                    x, y = rect.origin.x, rect.origin.y
                    out.append((str(best[0].string()), (x, y, x + rect.size.width, y + rect.size.height)))
            return out
        return title_first([(float(item.boundingBox().size.height), str(best[0].string())) for item in request.results() if (best := item.topCandidates_(1))])


# As in nowplaying.py, wait for WinRT's async operations in Windows PowerShell.
_WINRT_BITMAP = r"""
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [Text.Encoding]::UTF8
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$as = [System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object { $_.Name -eq 'AsTask' -and
  $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' } | Select-Object -First 1
function Await($op, $type) { $t = $as.MakeGenericMethod($type).Invoke($null, @($op)); $t.Wait(); $t.Result }
$decoder = [Windows.Graphics.Imaging.BitmapDecoder,Windows.Graphics.Imaging,ContentType=WindowsRuntime]
$bitmap = [Windows.Graphics.Imaging.SoftwareBitmap,Windows.Graphics.Imaging,ContentType=WindowsRuntime]
"""
_START = _WINRT_BITMAP + r"""
$ocr = [Windows.Media.Ocr.OcrEngine,Windows.Foundation,ContentType=WindowsRuntime]
$engine = $ocr::TryCreateFromUserProfileLanguages()
$result = [Windows.Media.Ocr.OcrResult,Windows.Foundation,ContentType=WindowsRuntime]
$bytes = New-Object IO.MemoryStream
[Console]::OpenStandardInput().CopyTo($bytes)
$bytes.Position = 0
$stream = [System.IO.WindowsRuntimeStreamExtensions]::AsRandomAccessStream($bytes)
$image = Await ($decoder::CreateAsync($stream)) $decoder
$pic = Await ($image.GetSoftwareBitmapAsync()) $bitmap
"""
_RECOGNIZE = "$r = Await ($engine.RecognizeAsync($pic)) $result\n"
_ENGINE = _START + _RECOGNIZE
_OCR = _ENGINE + r"""
if ($env:JARVIS_WHERE) {
  $r.Lines | ForEach-Object { $_.Words | ForEach-Object { $b = $_.BoundingRect; "$([int]$b.X)`t$([int]$b.Y)`t$([int]$b.Width)`t$([int]$b.Height)`t$($_.Text)" } }
  exit
}
"""
_TITLES = r"""
$r.Lines | ForEach-Object { $tall = 0; $_.Words | ForEach-Object { $tall = [Math]::Max($tall, $_.BoundingRect.Height) }; "$([int]$tall)`t$($_.Text)" }
"""


_LINES = r"""
$r.Lines | ForEach-Object {
  $words = @($_.Words | ForEach-Object {
    $b = $_.BoundingRect
    @{text=$_.Text; x=$b.X; y=$b.Y; w=$b.Width; h=$b.Height}
  })
  ConvertTo-Json -InputObject $words -Compress
}
"""


def _windows(data, what=_TITLES, **more):
    result = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", _OCR + what], input=data, env={**os.environ, **more},
                            capture_output=True, timeout=35, check=True, creationflags=subprocess.CREATE_NO_WINDOW | subprocess.BELOW_NORMAL_PRIORITY_CLASS)
    return result.stdout.decode("utf-8-sig", "replace").splitlines()


def locate(data, size):
    """Lines of (word, pixel box), in reading order. An unavailable reader is different from an empty page."""
    if sys.platform == "darwin":
        w, h = size  # Vision's origin is at bottom left. Keep the entire line when only a line is known.
        return _vision(data, size, seen=lambda found: [[(text, (b.origin.x * w, (1 - b.origin.y - b.size.height) * h, (b.origin.x + b.size.width) * w, (1 - b.origin.y) * h))]
                                                       for b, text in found])
    if sys.platform == "win32":
        import json
        return [[(b["text"], (b["x"], b["y"], b["x"] + b["w"], b["y"] + b["h"])) for b in json.loads(row)]
                for row in _windows(data, _LINES) if row.strip()]
    raise ValueError("No local text reader")


def where(data, width, height):
    """The text in a picture of that many pixels and where it stands: (text, left, top, width, height), each a part of the picture from its top left
    corner. Word by word on Windows, line by line on a Mac."""
    if sys.platform == "darwin":
        return _vision(data, seen=lambda found: [(text, float(b.origin.x), 1 - float(b.origin.y) - float(b.size.height), float(b.size.width), float(b.size.height)) for b, text in found])
    if sys.platform == "win32":
        rows = (line.split("\t", 4) for line in _windows(data, JARVIS_WHERE="1"))
        return [(r[4], int(r[0]) / width, int(r[1]) / height, int(r[2]) / width, int(r[3]) / height) for r in rows if len(r) == 5 and all(n.lstrip("-").isdigit() for n in r[:4])]
    raise ValueError("No local text reader")


def read(data):
    if sys.platform == "darwin":
        return _vision(data)
    if sys.platform == "win32":
        lines = (line.partition("\t") for line in _windows(data))
        return title_first([(int(tall), text) for tall, tab, text in lines if tab and tall.isdigit()])
    raise ValueError("No local text reader")


@dataclass(frozen=True)
class Word:
    """In pixels from the top left, on either system. WinRT doesn't report confidence."""
    text: str
    x: float
    y: float
    w: float
    h: float
    confidence: float | None = None

    @property
    def right(self):
        return self.x + self.w

    @property
    def middle(self):
        return self.y + self.h / 2


class MissingLanguage(ValueError):
    pass


def _vision_words(observations, width, height):
    for item in observations:
        best = item.topCandidates_(1)
        if not best:
            continue
        line = best[0]
        text = str(line.string())
        for match in re.finditer(r"\S+", text):
            # NSString uses UTF-16 offsets, including both halves of a supplementary character.
            start = len(text[:match.start()].encode("utf-16-le")) // 2
            length = len(match[0].encode("utf-16-le")) // 2
            result = line.boundingBoxForRange_error_((start, length), None)
            box = result[0] if isinstance(result, tuple) else result
            if box:
                r = box.boundingBox()
                yield Word(match[0], r.origin.x * width, (1 - r.origin.y - r.size.height) * height,
                           r.size.width * width, r.size.height * height, float(line.confidence()))


_PLACES = r"""
if ($lang) {
  $installed = $ocr::AvailableRecognizerLanguages | Where-Object {
    $_.LanguageTag -eq $lang -or $_.LanguageTag -like "$lang-*"
  } | Select-Object -First 1
  if (!$installed) { 'missing'; exit }
  $engine = $ocr::TryCreateFromLanguage($installed)
}
if (!$engine) { 'missing'; exit }
""" + _RECOGNIZE + r"""
foreach ($line in $r.Lines) {
  foreach ($word in $line.Words) {
    $b = $word.BoundingRect
    "$([int]$b.X)`t$([int]$b.Y)`t$([int]$b.Width)`t$([int]$b.Height)`t$($word.Text)"
  }
}
"""


def words(data: bytes, size, language="") -> list[Word]:
    """Read in place. The screenshot index's title-first order would lose paragraphs."""
    if not re.fullmatch(r"(?:[a-zA-Z]{2,3}(?:-[a-zA-Z0-9]{2,8})*)?", language):
        raise ValueError("Invalid OCR language")
    if sys.platform == "darwin":
        return _vision(data, size, language)
    if sys.platform != "win32":
        raise ValueError("No local text reader")
    script = _START + f"$lang = '{language}'\n" + _PLACES
    result = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", script], input=data,
                            capture_output=True, timeout=35, check=True, creationflags=subprocess.CREATE_NO_WINDOW)
    output = result.stdout.decode("utf-8-sig", "replace")
    if output.strip() == "missing":
        raise MissingLanguage
    found = []
    for row in output.splitlines():
        x, y, w, h, text = row.split("\t", 4)
        if text.strip() and int(w) > 0 and int(h) > 0:
            found.append(Word(text.strip(), int(x), int(y), int(w), int(h)))
    return found

_BOXES = _ENGINE + r"""
$r.Lines | ForEach-Object { $_.Words | ForEach-Object {
  $b = $_.BoundingRect
  ConvertTo-Json -Compress -InputObject @($_.Text, ($b.X/$pic.PixelWidth), (1-($b.Y+$b.Height)/$pic.PixelHeight), (($b.X+$b.Width)/$pic.PixelWidth), (1-$b.Y/$pic.PixelHeight))
} }
"""


def positions(data):
    """Words or Vision lines and their boxes as fractions of the image, measured from bottom left."""
    import json

    if sys.platform == "darwin":
        return _vision(data, boxes=True)
    if sys.platform == "win32":
        result = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", _BOXES], input=data,
                                capture_output=True, timeout=35, check=True, creationflags=subprocess.CREATE_NO_WINDOW)
        return [(word, box) for word, *box in map(json.loads, result.stdout.decode("utf-8-sig").splitlines())]
    # On Linux, use Tesseract only if it is already installed.
    result = subprocess.run(["tesseract", "stdin", "stdout", "tsv"], input=data, capture_output=True, timeout=35, check=True)
    out = []
    for line in result.stdout.decode().splitlines()[1:]:
        cells = line.split("\t", 11)
        x, y, w, h = map(int, cells[6:10])
        if cells[0] == "1":
            width, height = w, h
        elif cells[0] == "5" and cells[-1]:
            out.append((cells[-1], (x / width, 1 - (y + h) / height, (x + w) / width, 1 - y / height)))
    return out
