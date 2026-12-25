"""Serve just the current private edit to the local display. A request never names a file."""
from __future__ import annotations

import base64
import os
import re
import uuid
from urllib.parse import parse_qs, urlsplit


class Preview:
    def __init__(self, path, stamp, image):
        self.key = uuid.uuid4().hex
        self.video = path if path.suffix == ".mp4" else None
        self.stamp = stamp
        self.mime = "image/png" if image.startswith("data:image/png;") else "image/jpeg"
        self.poster = base64.b64decode(image.partition(",")[2])

    def unchanged(self, file):
        s = os.fstat(file.fileno())
        return self.stamp == [s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns]


def _bytes(header, size):
    if not header:
        return 0, size - 1
    m = re.fullmatch(r"bytes=(\d{0,15})-(\d{0,15})", header)
    if not m or not (m[1] or m[2]):
        return None
    if not m[1]:
        return (max(0, size - int(m[2])), size - 1) if int(m[2]) else None
    start, end = int(m[1]), min(int(m[2]), size - 1) if m[2] else size - 1
    return (start, end) if start <= end else None


def _open(path):
    return path.open("rb")


def serve(request, hud):
    """The browser seeks with Range. A long video is never read into memory or put in the card."""
    edits = getattr(getattr(hud.brain, "file_jobs", None), "edits", None)
    view = getattr(edits, "preview", None)
    query = parse_qs(urlsplit(request.path).query)

    def showing():
        return (not hud.lock.up and hud.bus.show_number == request.show_number and not hud.bus.showcase
                and "card" in hud.stage.open and (hud.stage.card or {}).get("preview") == view.key and edits.preview is view)

    if not view or query.get("key") != [view.key] or not showing():
        return request._send(404, b"")
    if "video" not in query:
        return request._send(200, view.poster, view.mime, Cross_Origin_Resource_Policy="same-origin")
    if not view.video or view.video.is_symlink() or not view.video.is_file():
        return request._send(404, b"")
    size = view.stamp[2]
    header = request.headers.get("Range")
    interval = _bytes(header, size)
    if not interval:
        return request._send(416, b"", Content_Range=f"bytes */{size}")
    start, end = interval
    try:
        file = _open(view.video)
    except OSError:
        return request._send(404, b"")
    with file:
        if not view.unchanged(file) or not showing():
            return request._send(404, b"")
        file.seek(start)
        request.send_response(206 if header else 200)
        request.send_header("Content-Type", "video/mp4")
        request.send_header("Cache-Control", "no-store")
        request.send_header("Cross-Origin-Resource-Policy", "same-origin")
        request.send_header("Accept-Ranges", "bytes")
        request.send_header("Content-Length", str(end - start + 1))
        if header:
            request.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        request.end_headers()
        try:
            while start <= end and showing() and view.unchanged(file):
                chunk = file.read(min(128 * 1024, end - start + 1))
                if not chunk:
                    break
                request.wfile.write(chunk)
                start += len(chunk)
        except OSError:
            pass  # a seek or closing the panel ends this request
