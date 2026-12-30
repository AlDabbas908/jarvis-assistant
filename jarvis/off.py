"""What is left of Jarvis's page once he has been shut down: enough to hear its power button.

His window stays open with his wreck in it, but the page has nobody behind it then. So the program that started him (supervisor.py)
answers in his place, on his own port, until the button is pressed or the window is closed. It can do nothing else: it knows
nothing of the user, and only this computer's own page of his can ask it (as with his real page, hud/__init__.py).

Only a goodbye leads here. An update, a restart, an error, Ctrl+C or the computer shutting down doesn't.
Python's standard library only, as it is loaded with the supervisor.
"""
from __future__ import annotations

import json
import signal
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from .own_port import OwnPort

STATIC = Path(__file__).resolve().parent / "hud" / "static"
TYPES = {".html": "text/html; charset=utf-8", ".css": "text/css; charset=utf-8", ".js": "text/javascript; charset=utf-8", ".json": "application/json",
         ".svg": "image/svg+xml", ".woff2": "font/woff2", ".png": "image/png", ".ico": "image/x-icon", ".webp": "image/webp"}
COME_SECONDS = 15   # how long his page gets to find this after he has gone
GONE_SECONDS = 5    # and how long it may be away, as it is while it loads again, before his window counts as closed
LOOK_SECONDS = 1    # how often it is looked at whether the page is still there


class _Server(OwnPort, ThreadingHTTPServer):
    request_queue_size = 64  # as his own (hud.Server)
    daemon_threads = True


class Off:
    def __init__(self, port: int, *, come: float = COME_SECONDS, gone: float = GONE_SECONDS, look: float = LOOK_SECONDS):
        self.port, self.come, self.gone, self.look = port, come, gone, look
        self.pressed = False
        self._over = threading.Event()
        self._lock = threading.Lock()
        self._pages, self._seen = 0, None  # how many are open; when the last one went

    def wait(self) -> bool:
        """Until he is wanted again (True) or his window is closed (False)."""
        try:
            server = _Server(("127.0.0.1", self.port), self._handler())
        except (OSError, OverflowError) as e:
            print("The power button won't work while the window is disconnected. Open Jarvis from his icon.")
            return False
        self.port = server.server_address[1]
        before = None
        if threading.current_thread() is threading.main_thread():
            before = signal.signal(signal.SIGINT, lambda *a: self._over.set())  # the supervisor leaves Ctrl+C to him, and he isn't there
        threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.1}, daemon=True).start()
        began = time.monotonic()
        try:
            while not self._over.wait(0.1):
                with self._lock:
                    pages, seen = self._pages, self._seen
                if not pages and time.monotonic() > (began + self.come if seen is None else seen + self.gone):
                    break
        finally:
            self._over.set()
            server.shutdown()
            server.server_close()  # he needs the port
            if before is not None:
                signal.signal(signal.SIGINT, before)
        return self.pressed

    def power_on(self):
        self.pressed = True
        self._over.set()

    def _handler(self):
        off = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _send(self, code: int, body: bytes, ctype: str = "application/json"):
                self.send_response(code)
                for name, value in (("Content-Type", ctype), ("Content-Length", str(len(body))), ("Cache-Control", "no-store"),
                                    ("X-Frame-Options", "SAMEORIGIN"), ("Content-Security-Policy", "frame-ancestors 'self'")):
                    self.send_header(name, value)
                self.end_headers()
                self.wfile.write(body)

            def _trusted(self) -> bool:
                """Only his own page on this computer, as in hud/__init__.py: no web site can start him."""
                here = (f"127.0.0.1:{off.port}", f"localhost:{off.port}")
                origin = self.headers.get("Origin")
                return self.headers.get("Host", "").lower() in here and (not origin or origin.lower() in [f"http://{h}" for h in here])

            def do_GET(self):
                if not self._trusted():
                    return self._send(403, b"forbidden", "text/plain")
                path = self.path.split("?")[0]
                if path == "/events":
                    return self._events()
                if path == "/api/info":  # an error, so that his Mac app knows to start him when it is opened
                    return self._send(503, json.dumps({"off": True, "state": "offline"}).encode())
                file = (STATIC / ("index.html" if path == "/" else path.lstrip("/"))).resolve()
                if STATIC in file.parents and file.is_file():  # the page may be loaded again
                    return self._send(200, file.read_bytes(), TYPES.get(file.suffix, "application/octet-stream"))
                self._send(404, b"not found", "text/plain")

            def do_POST(self):
                try:
                    self.rfile.read(max(0, min(int(self.headers.get("Content-Length", 0)), 10_000)))  # or Windows drops the connection
                except ValueError:
                    pass
                if not self._trusted():
                    return self._send(403, b"forbidden", "text/plain")
                if self.path != "/api/power":
                    return self._send(404, b"not found", "text/plain")
                self._send(200, b'{"ok": true}')
                self.wfile.flush()
                off.power_on()

            def _events(self):
                """Tells the page that he is off, and by staying open that the page is there."""
                counts = "wallpaper=" not in self.path  # that one closes by itself, and has no button
                with off._lock:
                    off._pages += counts
                try:
                    self.send_response(200)
                    self.send_header("Content-Type", "text/event-stream")
                    self.send_header("Cache-Control", "no-store")
                    self.end_headers()
                    self.wfile.write(b'retry: 1000\n\ndata: {"event": "power", "on": false}\n\n')
                    self.wfile.flush()
                    while not off._over.wait(off.look):
                        self.wfile.write(b": still off\n\n")
                        self.wfile.flush()
                    if off.pressed:  # perhaps by his icon, and not on this page
                        self.wfile.write(b'data: {"event": "power", "on": true}\n\n')
                        self.wfile.flush()
                except OSError:
                    pass
                finally:
                    with off._lock:
                        off._pages -= counts
                        if counts:
                            off._seen = time.monotonic()

        return Handler
