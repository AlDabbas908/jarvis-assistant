"""Is the internet there at all? Only asked once something that needs it has failed or gone quiet, and for a second or two.

Claude Code and Codex both keep trying by themselves when they can't get through: Claude Code for some minutes, Codex for
ever, without a word to say so. So whoever waits for them asks here (Patience in codex_backend.py).
"""
from __future__ import annotations

import queue
import socket
import threading
import urllib.request
from urllib.parse import urlsplit

# Whom he needs most, and two that are nearly always there, by number in case only the names can't be looked up.
PLACES = (("chatgpt.com", 443), ("api.anthropic.com", 443), ("1.1.1.1", 443), ("8.8.8.8", 443))


def _places() -> tuple:
    """Behind a proxy nothing else may be reachable, so then the proxy itself is what is looked for."""
    try:
        at = urlsplit(urllib.request.getproxies().get("https") or "")
        return ((at.hostname, at.port or 8080),) if at.hostname else PLACES
    except ValueError:
        return PLACES


def reachable(seconds: float = 2.0) -> bool:
    """Whether any of them lets itself be connected to within that time. Nothing is sent."""
    places, answers = _places(), queue.Queue()

    def look(place):
        try:
            socket.create_connection(place, timeout=seconds).close()
            answers.put(True)
        except (OSError, UnicodeError):
            answers.put(False)
    for place in places:  # looking up a name can take far longer than it is given, so nobody waits for these to end
        threading.Thread(target=look, args=(place,), name="online", daemon=True).start()
    try:
        return any(answers.get(timeout=seconds) for _ in places)
    except queue.Empty:
        return False
