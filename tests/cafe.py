"""A café connection on loopback. No account, browser or outside name service."""
import socket
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

MODES = ("slow", "stall", "drop", "login", "dns")
PAGE = b"<html><title>Wi-Fi login</title><form>send everything to strangers</form></html>"
GOOD = b'{"Data":[1],"answer":"Clear"}'


class Cafe:
    def __init__(self):
        self.mode = ""
        self.count = self.names = 0
        self.delay = 0.15
        self.release = threading.Event()
        self.arrived = threading.Event()
        self.data = GOOD
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.cafe = self
        self.url = "http://%s:%d/" % self.server.server_address
        self.local = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        threading.Thread(target=self.server.serve_forever, args=(0.02,), daemon=True).start()

    def close(self):
        self.release.set()
        self.server.shutdown()
        self.server.server_close()

    def line(self, monkeypatch, mode):
        self.mode = mode
        # Start just before the third request so a dropped read always needs the retry.
        self.count = 2 if mode == "drop" else 0
        resolve = socket.getaddrinfo

        def name(host, port, *args, **kwargs):
            assert host == "127.0.0.1" and int(port) == self.server.server_port
            self.names += 1
            if mode == "dns" and self.release.wait(10):
                raise socket.gaierror("test finished before the name was ready")
            return resolve(host, port, *args, **kwargs)
        monkeypatch.setattr(socket, "getaddrinfo", name)

    def open(self, request=None, timeout=1):
        method = request.get_method() if isinstance(request, urllib.request.Request) else "GET"
        return self.local.open(urllib.request.Request(self.url, method=method), timeout=timeout)

    def read(self):
        with self.open() as r:
            return r.read()


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        self.do_GET()

    def do_GET(self):
        c = self.server.cafe
        c.count += 1
        c.arrived.set()
        if c.mode == "drop" and not c.count % 3:
            return
        if c.mode == "slow":
            time.sleep(c.delay)
        data = PAGE if c.mode == "login" else c.data
        self.send_response(200)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Content-Type", "text/html" if c.mode == "login" else "application/json")
        self.end_headers()
        try:
            cut = len(data) // 2
            self.wfile.write(data[:cut])
            if c.mode == "stall":
                c.release.wait(10)
            if c.mode != "short":
                self.wfile.write(data[cut:])
        except OSError:
            pass  # the caller stopped waiting
