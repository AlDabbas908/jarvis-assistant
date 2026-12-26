"""A port on this computer that is his alone.

Windows lets a second program listen where one listens already if both say they don't mind, and Python's servers say so. With two copies of him
running, his window then reached either of them: it followed the one that wasn't spoken to, and stayed at whatever that one was doing. So here
nobody can share it. Elsewhere a port that is listened on can't be taken anyway.

Python's standard library only, as off.py is loaded with the supervisor.
"""
from __future__ import annotations

import os
import socket
import time

WAIT_SECONDS = 5  # how long the one before him may take to let go: a page that was connected to it can hold the port for a moment


class OwnPort:
    """Put before ThreadingHTTPServer."""
    allow_reuse_address, allow_reuse_port = os.name != "nt", False

    def server_bind(self):
        if os.name == "nt":
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        until = time.monotonic() + WAIT_SECONDS
        while True:
            try:
                return super().server_bind()
            except OSError:
                if time.monotonic() >= until:
                    raise
                time.sleep(0.1)
