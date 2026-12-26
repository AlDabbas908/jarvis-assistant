"""Two copies of him on one computer: each window must reach its own (jarvis/own_port.py)."""
import socket
import threading
import time
from http.server import BaseHTTPRequestHandler

import pytest

from jarvis import own_port
from jarvis.hud import Server
from jarvis.off import _Server


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.mark.parametrize("kind", [Server, _Server])
def test_a_second_copy_cannot_share_his_port(kind, monkeypatch):
    monkeypatch.setattr(own_port, "WAIT_SECONDS", 0.2)
    first = kind(("127.0.0.1", free_port()), BaseHTTPRequestHandler)
    try:
        with pytest.raises(OSError):  # Windows let it, and either of the two then answered his window
            kind(first.server_address, BaseHTTPRequestHandler).server_close()
    finally:
        first.server_close()


def test_he_waits_for_the_one_before_him_to_let_go():
    first = Server(("127.0.0.1", free_port()), BaseHTTPRequestHandler)
    threading.Timer(0.5, first.server_close).start()
    Server(first.server_address, BaseHTTPRequestHandler).server_close()


def test_a_page_that_was_still_connected_does_not_keep_him_from_his_port():
    """After a restart or his power button: the page's connection to the one before may take a moment to end."""
    first = Server(("127.0.0.1", free_port()), BaseHTTPRequestHandler)
    page = socket.create_connection(first.server_address)
    theirs, _ = first.socket.accept()
    first.server_close()
    threading.Timer(0.5, lambda: (theirs.close(), page.close())).start()
    began = time.monotonic()
    Server(first.server_address, BaseHTTPRequestHandler).server_close()
    assert time.monotonic() - began < own_port.WAIT_SECONDS


def test_with_his_port_taken_he_gets_a_page_of_his_own(monkeypatch):
    from types import SimpleNamespace

    from jarvis import hud

    monkeypatch.setattr(own_port, "WAIT_SECONDS", 0.2)
    first = Server(("127.0.0.1", free_port()), BaseHTTPRequestHandler)
    try:
        taken = first.server_address[1]
        mine = hud.listen(taken, BaseHTTPRequestHandler)
        assert mine.server_address[1] not in (0, taken)
        mine.server_close()
    finally:
        first.server_close()
