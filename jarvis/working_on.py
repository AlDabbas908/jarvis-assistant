"""What a model is doing while the user waits for its answer, in a few plain words for the screen: "Looking up “buses to Aqaba”".

Only what really happens is told: the two programs that run the models (codex_server.py, claude_backend.py) say what they begin, and
whoever waits for the answer hears of it (main._Answer). Work in the background uses the same programs, on threads nobody listens to.

The other way round, whoever waited can leave: then the model is stopped as well, instead of going on unseen and using up the plan.
"""
from __future__ import annotations

import re
import threading
from contextlib import contextmanager
from urllib.parse import urlsplit

_here = threading.local()
MOST = 60  # letters of a search that are shown

THINKS, WRITES, LOOKS_UP = "Working it out", "Writing the answer", "Searching the web"
_CLAUDE = {"WebSearch": LOOKS_UP, "web_search": LOOKS_UP, "WebFetch": "Reading a page", "web_fetch": "Reading a page", "Read": "Reading a file",
           "Grep": "Looking through files", "Glob": "Looking through files", "Write": "Writing a file", "Edit": "Writing a file"}
_CODEX = {"reasoning": THINKS, "agentMessage": WRITES, "webSearch": LOOKS_UP, "commandExecution": "Working on this computer",
          "fileChange": "Writing a file", "imageView": "Looking at a picture"}


class Waiting:
    """Someone who waits for an answer, on any thread: told of what is done for it, until they leave."""

    def __init__(self, tell=lambda line: None):
        self.tell, self.gone = tell, False
        self._lock, self._stops = threading.Lock(), []

    def leave(self):
        """The answer isn't wanted any more: whatever is at work on it is stopped, and nothing more is begun."""
        with self._lock:
            self.gone, stops, self._stops = True, self._stops, []
        for stop in stops:
            try:
                stop()
            except Exception as e:  # it had ended by itself
                print(f"[left] {e.__class__.__name__}: {e}")


@contextmanager
def heard_by(who):
    """Within this, on this thread, a Waiting is told each new line (or a function is called with it)."""
    before = getattr(_here, "who", None)
    _here.who = who = who if isinstance(who, Waiting) else Waiting(who)
    try:
        yield who
    finally:
        _here.who = before


def left() -> bool:
    """Whether whoever waits for what this thread does has left."""
    who = getattr(_here, "who", None)
    return bool(who and who.gone)


@contextmanager
def until_left(stop):
    """Within this, `stop` is called, on another thread, if whoever waits for it leaves."""
    who = getattr(_here, "who", None)
    if who:
        with who._lock:
            gone = who.gone
            if not gone:
                who._stops.append(stop)
        if gone:
            stop()
    try:
        yield
    finally:
        if who:
            with who._lock:
                if stop in who._stops:
                    who._stops.remove(stop)


def teller():
    """say(), for this thread's Waiting, from any other thread."""
    who = getattr(_here, "who", None)
    return who.tell if who else lambda line: None


def say(line: str):
    who = getattr(_here, "who", None)
    if who and line and not who.gone:
        who.tell(line)


def _search(query) -> str:
    query = re.sub(r"\s+", " ", str(query or "")).strip()
    if not query:
        return LOOKS_UP
    return f"Looking up “{query if len(query) <= MOST else query[:MOST].rsplit(' ', 1)[0] + '…'}”"


def _page(url) -> str:
    try:
        host = urlsplit(str(url or "")).hostname or ""
    except ValueError:
        host = ""
    return f"Reading {host.removeprefix('www.')}" if host else "Reading a page"


def codex(method: str, item: dict):
    """One of the Codex app server's messages about an item it works on."""
    kind = item.get("type")
    if kind == "webSearch" and method in ("item/started", "item/completed"):  # often it only knows at the end what it looked for
        if method == "item/started" or item.get("query"):
            say(_search(item.get("query")))
    elif method != "item/started" or kind == "agentMessage" and item.get("phase") == "commentary":
        return
    elif kind == "mcpToolCall":
        say(f"Using {item['server']}" if item.get("server") else "Using an app")
    else:
        say(_CODEX.get(kind, ""))


def claude(msg: dict):
    """One of Claude Code's messages."""
    if msg.get("type") == "stream_event":
        event = msg.get("event") or {}
        if event.get("type") == "content_block_start":
            kind = (event.get("content_block") or {}).get("type")
            say({"thinking": THINKS, "text": WRITES}.get(kind, ""))
    elif msg.get("type") == "assistant":
        for block in (msg.get("message") or {}).get("content") or []:
            if not isinstance(block, dict) or block.get("type") not in ("tool_use", "server_tool_use"):
                continue
            name, given = block.get("name"), block.get("input") if isinstance(block.get("input"), dict) else {}
            line = _CLAUDE.get(name, "")
            say(_search(given.get("query")) if line == LOOKS_UP else _page(given.get("url")) if line == "Reading a page" else line)


def trouble(service: str):
    say(f"{service} isn't answering. Trying again")
