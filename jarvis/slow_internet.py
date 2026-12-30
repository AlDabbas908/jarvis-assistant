"""Short, bounded waits for the internet. Only independent reads can outlive their caller.

A foreground exchange can lend the speaker to a bell while it waits. It keeps ownership of
the conversation (in particular any question about sending). Background polls stay silent.
"""
from __future__ import annotations

import http.client
import re
import socket
import ssl
import threading
import time
import urllib.error
import urllib.request
from concurrent.futures import Future, ThreadPoolExecutor
from contextlib import contextmanager
from contextvars import ContextVar, copy_context

NOTICE = "The internet is slow, I'm still looking."
STILL = "I'm still on it."
FAILED = "The connection is too slow to get an answer just now."
SIGN_IN = "The network wants you to sign in before I can get through."
AFTER = 3
AGAIN = 600  # seconds before another request may be told the internet is slow
LIMIT = 12
# getaddrinfo can outlast even the socket timeout. A bad resolver can't start unlimited threads.
_slots = threading.BoundedSemaphore(16)
_current = ContextVar("internet exchange", default=None)
_lock = threading.Lock()
_deadline = ContextVar("application deadline", default=None)
_waiting = set()
_bell = threading.Lock()
_said_at = None  # when the user was last told, by any request


class ReadPool(ThreadPoolExecutor):
    """Parallel feeds share the same notice, time settings and voice interruption."""
    def submit(self, fn, /, *args, **kwargs):
        return super().submit(copy_context().run, fn, *args, **kwargs)


class LoginPage(OSError):
    def __init__(self):
        super().__init__(SIGN_IN)


class _Exchange:
    def __init__(self, settings, tell, interrupted):
        self.tell = tell
        self.yielded = False
        self.interrupted = lambda: self.yielded or interrupted()
        self.answering = False
        self.after = max(0.1, min(10, float(settings.get("notice_seconds", AFTER))))
        self.limit = max(self.after + 1, min(30, float(settings.get("lookup_seconds", LIMIT))))
        self.active = True
        self.told = False
        self.waits = 0
        self.looks = 0  # those of them that aren't for a model
        self.fine = False  # the connection was checked during this request, and it isn't the internet
        self.timer = None
        self.failed = ""

    def notice(self):
        """A long wait alone says nothing about the internet: a model thinks for longer than this, and an app can be slow by
        itself. So the connection is checked before it is blamed, and it is blamed once in a while, not at every request."""
        global _said_at
        from . import online

        with _lock:
            if not self._waited():
                return
            lately = _said_at is not None and time.monotonic() - _said_at < AGAIN
        slow = not lately and not self.fine and online.slow()  # not under a lock: it takes up to two seconds
        with _lock:
            if not self._waited():
                return
            self.fine = self.fine or not lately and not slow
            line = NOTICE if slow else STILL if self.looks else ""
            if not line:  # a model is thinking, which has its own lines (main._fill_silence). A later look-up can still be told of
                self.timer = None
                return
            self.told = True
        with _bell:
            if self.active and self.waits and not self.answering and not self.interrupted():
                if slow:
                    _said_at = time.monotonic()
                self.tell(line)

    def _waited(self):
        return self.active and self.waits and not self.told and self.timer is threading.current_thread()


@contextmanager
def exchange(settings, tell, interrupted=lambda: False):
    turn = _Exchange(settings or {}, tell, interrupted)
    token = _current.set(turn)
    try:
        yield turn
    finally:
        with _lock:
            _waiting.discard(turn)
            turn.active = False
            if turn.timer:
                turn.timer.cancel()
        _current.reset(token)


@contextmanager
def waiting(*, model=False):
    """Also used for operations with their own deadlines and cancellation, e.g. Outlook COM. model: ChatGPT or Claude is
    thinking, which is only worth a word here when the internet really is slow."""
    turn = _current.get()
    if not turn or not turn.active or turn.answering:
        yield
        return
    with _lock:
        if turn.active and not turn.answering:
            _waiting.add(turn)
        turn.waits += 1
        turn.looks += not model
        if not turn.timer and not turn.told:
            turn.timer = threading.Timer(turn.after, turn.notice)
            turn.timer.daemon = True
            turn.timer.start()
    try:
        yield
    finally:
        with _lock:
            turn.waits -= 1
            turn.looks -= not model
            if not turn.waits:
                _waiting.discard(turn)
            if not turn.waits and turn.timer:
                turn.timer.cancel()
                turn.timer = None
        with _bell:  # let a notice or a timer finish before the answer
            pass


@contextmanager
def bell_during_wait(busy):
    """Only bells, never a question or another command. Also notices a wait that begins after the bell."""
    while True:
        if busy.acquire(timeout=0.025):
            gate = busy
            break
        with _lock:
            if _waiting and _bell.acquire(False):
                gate = _bell
                break
    try:
        yield gate is busy
    finally:
        gate.release()


def answering():
    """A speculative lookup may still be running when the actual answer starts."""
    if turn := _current.get():
        with _lock:
            turn.answering = True
            _waiting.discard(turn)
        with _bell:
            pass


def listening():
    """Let the wake word through during a wait. Only independent reads can be abandoned."""
    with _lock:
        for turn in _waiting:
            turn.yielded = True
        return bool(_waiting)


def foreground():
    turn = _current.get()
    return bool(turn and turn.active)


@contextmanager
def application(seconds=45):
    """Keep an app on its own thread. Check the same deadline before each browser operation."""
    token = _deadline.set(min(_deadline.get() or float("inf"), time.monotonic() + seconds))
    try:
        with waiting():
            yield
    finally:
        _deadline.reset(token)


def remaining(seconds):
    end = _deadline.get()
    return min(seconds, max(0, end - time.monotonic())) if end is not None else seconds


def told():
    turn = _current.get()
    return bool(turn and turn.told)


def failure():
    turn = _current.get()
    return turn.failed if turn else ""


def transient(error):
    if isinstance(error, urllib.error.HTTPError):
        return error.code in (408, 502, 503, 504) and not (error.headers and error.headers.get("Retry-After"))
    if isinstance(error, urllib.error.URLError):
        error = error.reason
    return isinstance(error, (ConnectionError, TimeoutError, socket.gaierror, http.client.IncompleteRead, ssl.SSLEOFError))


def _once(read, seconds):
    if not _slots.acquire(False):
        raise TimeoutError(FAILED)
    result = Future()

    def work():
        try:
            result.set_result(read())
        except BaseException as e:
            result.set_exception(e)
        finally:
            _slots.release()

    thread = threading.Thread(target=copy_context().run, args=(work,), name="internet read", daemon=True)
    try:
        thread.start()
    except RuntimeError:
        _slots.release()
        raise
    turn = _current.get()
    end = time.monotonic() + seconds
    while not result.done():
        left = end - time.monotonic()
        if left <= 0 or turn and turn.interrupted():
            raise TimeoutError(FAILED)
        try:
            return result.result(timeout=min(left, 0.1) if turn else left)
        except TimeoutError:
            pass
    return result.result()


def lookup(read, seconds=LIMIT, *, retry=True):
    """A whole read, including DNS and the last byte. Never pass a send, click, or file write here."""
    turn = _current.get()
    budget = min(seconds * (2 if retry else 1), turn.limit if turn else LIMIT)
    end = time.monotonic() + budget
    with waiting():
        for attempt in range(2 if retry else 1):
            left = end - time.monotonic()
            try:
                if left <= 0 or turn and turn.interrupted():
                    raise TimeoutError(FAILED)
                return _once(read, left / 2 if retry and not attempt else left)
            except (OSError, http.client.HTTPException) as e:
                if not attempt and retry and transient(e) and not (turn and turn.interrupted()):
                    if isinstance(e, urllib.error.HTTPError):
                        e.close()
                    continue
                if isinstance(e, urllib.error.HTTPError):
                    raise
                if turn:
                    turn.failed = SIGN_IN if isinstance(e, LoginPage) else FAILED
                if isinstance(e, LoginPage):
                    raise
                if isinstance(e, TimeoutError):
                    raise TimeoutError(FAILED) from None
                raise OSError(FAILED) from None


_LOGIN = re.compile(rb"<(?:!doctype html|html|head|form|title)\b", re.I)
_PORTAL = re.compile(rb"(?:sign[ -]?in|log[ -]?in|password|captive portal|connect to (?:the )?wi-?fi)", re.I)


def login_page(data, *, html=False):
    start = data[:8192]
    if not html:
        return bool(_LOGIN.match(start.lstrip()))
    # A perfectly ordinary article or shop can have a sign-in link in the header.
    title = re.search(rb"<title[^>]*>([^<]*)", start, re.I)
    return bool(title and _PORTAL.search(title[1]) or
                re.search(rb"<form\b", start, re.I) and
                re.search(rb"captive portal|(?:wi-?fi|network|hotspot) (?:access|log[ -]?in|sign[ -]?in)", start, re.I))


def check_page(data, *, html=False):
    if login_page(data, html=html):
        raise LoginPage()


def body(response, most, *, html=False):
    data = response.read(most)
    # HTTPResponse.read(n) silently returns a prefix when the socket closes early.
    length = getattr(response, "length", None)
    if isinstance(length, int) and length > 0 and len(data) < most:
        raise http.client.IncompleteRead(data, length)
    check_page(data, html=html)
    return data


def fetch(request, seconds, most, *, opener=None, html=False, query=False):
    """Keep each site's redirect rules. Only known read-only searches may retry a POST."""
    def read():
        with (opener.open if opener else urllib.request.urlopen)(request, timeout=seconds) as response:
            return body(response, most, html=html)
    return lookup(read, seconds, retry=query or request.get_method() in ("GET", "HEAD"))


def unsure(runner, where, check=None):
    """A yes can check an acknowledgement, never run the original send or the rest of its plan."""
    if not foreground() or runner.pending or getattr(runner._job, "on", False):
        return ""
    question = (f"I'm not sure it went. Shall I check {where}?" if check else
                f"I'm not sure it went and I haven't tried again. Can you check {where}?")
    leave = "I'll leave it with you and won't send it again."
    said = runner._ask(question, check or (lambda: leave), about="delivery check")
    runner.bind_message()
    runner.pending.refused = lambda: leave
    return said


def outlook_send(runner, send=None):
    """The mailer remembers an attempt before pressing Send. An older email proves nothing."""
    from .actions.pc import ActionError
    from .conversation import unkept

    previous = runner._last_sent()
    try:
        said = (send or runner.outlook.send_draft)()
    except ActionError:
        last = runner._last_sent()
        if last is previous or getattr(last, "state", "") != "unknown" or not foreground():
            raise
        said = "I'm not sure the email went."
    last = runner._last_sent()
    if last is not previous and getattr(last, "state", "") == "unknown":
        def check():
            if runner._last_sent() is not last:
                return "There's been another email since then, so please check Sent Items."
            return unkept(runner.outlook.email_status())
        return unsure(runner, "Sent Items and the Outbox", check) or said
    return said
