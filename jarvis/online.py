"""Is the internet there at all? A quick connection check, and a stricter one for recovery.py.

Claude Code and Codex both keep trying by themselves when they can't get through: Claude Code for some minutes, Codex for
ever, without a word to say so. So whoever waits for them asks here (Patience in codex_backend.py).
"""
from __future__ import annotations

import http.client
import queue
import socket
import threading
import time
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
        end = time.monotonic() + seconds
        return any(answers.get(timeout=max(0, end - time.monotonic())) for _ in places)
    except queue.Empty:
        return False


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None  # don't visit a hotel's sign-in page


_CHECKS = (("https://connectivitycheck.gstatic.com/generate_204", 204, b""),
           ("http://www.msftconnecttest.com/connecttest.txt", 200, b"Microsoft Connect Test"))


def slow(seconds: float = 2.0) -> bool:
    """Whether neither of two tiny pages, normally here in a fraction of a second, has answered by then. An answer of any kind
    counts, a refusal or having no connection at all too: that isn't slowness, and is told of elsewhere."""
    answers = queue.Queue()

    def look(url):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"Cache-Control": "no-cache"}), timeout=seconds) as r:
                r.read(100)
        except TimeoutError:
            return
        except (OSError, ValueError, http.client.HTTPException) as e:
            if isinstance(getattr(e, "reason", None), TimeoutError):
                return
        answers.put(True)
    for url, _, _ in _CHECKS:
        threading.Thread(target=look, args=(url,), name="online", daemon=True).start()
    try:
        return not answers.get(timeout=seconds)
    except queue.Empty:
        print("  -> the internet is slow: neither connection check answered in time")
        return True


def verified(seconds: float = 3.0) -> bool:
    """A known page, whole, including behind a proxy. No cookies, search, model or user data. Either independent check is enough.
    Microsoft's has no certificate of its own name, so it is asked for without: a hotel's sign-in page still isn't those words."""
    if not reachable():
        return False
    from jarvis import slow_internet

    opener = urllib.request.build_opener(_NoRedirect())

    def matches(url, status, expected):
        with opener.open(urllib.request.Request(url, headers={"Cache-Control": "no-cache"}), timeout=seconds) as r:
            return r.status == status and r.geturl() == url and r.read(len(expected) + 1) == expected

    for url, status, expected in _CHECKS:
        try:
            if slow_internet.lookup(lambda u=url, s=status, e=expected: matches(u, s, e), seconds, retry=False):
                return True
        except (OSError, ValueError, http.client.HTTPException):
            pass
    return False
