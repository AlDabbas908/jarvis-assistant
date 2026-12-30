"""Debug log of every exchange: one JSON line per event in a daily file under ./logs.

What goes in: what Jarvis heard (text only, never audio), the route and model it chose and why,
local commands (shut down, stop, name fixes, PC actions), the reply, timings, and errors with
their tracebacks. What doesn't: passwords, card numbers, keys and codes (secrets_out.py), and what emails and
messages from other people say (conversation.hidden). Files are local and gitignored. Old days are deleted after keep_days, a day's
file starts a new part past max_file_mb, and the whole folder is kept under max_total_mb.
"""
from __future__ import annotations

import json
import re
import threading
import time
import traceback
import uuid
from datetime import date, datetime, timedelta
from pathlib import Path

from .conversation import hidden
from .secrets_out import GONE, without_secrets

_NAME = re.compile(r"^jarvis-(\d{4}-\d{2}-\d{2})(?:\.(\d+))?\.jsonl$")
FORGOTTEN = "(forgotten, as you asked)"
_KEPT = {"ts", "session", "event", "source", "route", "model", "effort", "local", "command", "transcribe_s", "instant_s", "route_s", "answer_s", "reply_s", "total_s"}
MAX_FIELD_CHARS = 20000  # one huge reply shouldn't swallow the day's budget


def _error(exc: BaseException) -> dict:
    return {"error": f"{exc.__class__.__name__}: {exc}", "traceback": "".join(traceback.format_exception(type(exc), exc, exc.__traceback__))}


def _tell(noticed, event: str, data: dict):
    try:
        noticed(event, data)
    except Exception as e:
        print(f"[faults] {e.__class__.__name__}: {e}")


def _private(log, event, data):
    """At the mic this runs before dispatch. Never pass a private traceback to the fault learner."""
    from .off_record import command, private

    record = getattr(log, "record", None)
    if record and event == "heard" and command(str(data.get("text") or "")):
        return True
    return private() or (record and record.on and event in ("heard", "command", "exchange", "transcribe", "crash",
                                                           "phone", "guard", "always_allow")
                         and data.get("source") != "schedule")


class NullLog:
    """Stands in when debug logging is off."""
    enabled = False
    session = ""
    noticed = staticmethod(lambda event, data: None)  # told of everything that is written, for faults.py

    def write(self, event: str, **data):
        if _private(self, event, data):
            return
        _tell(self.noticed, event, data)

    def error(self, event: str, exc: BaseException, **data):
        self.write(event, **data | _error(exc))

    def _files(self) -> list:
        return []

    def scrub(self, concerns, *, details=False) -> int:
        return 0


class ConversationLog:
    enabled = True  # False on one of them: switched off in his settings while he runs
    noticed = staticmethod(lambda event, data: None)

    def __init__(self, folder: Path, max_file_mb: float = 5, keep_days: int = 14, max_total_mb: float = 50,
                 today=date.today):
        self.folder = Path(folder)
        self.max_file = int(max_file_mb * 1024 * 1024)
        self.keep_days = int(keep_days)
        self.max_total = int(max_total_mb * 1024 * 1024)
        self.today = today
        self.session = uuid.uuid4().hex[:8]  # tells runs apart within one day's file
        self._lock = threading.Lock()
        self._day: date | None = None
        self._part = 1
        self._warned = False

    # ---------- writing ----------
    def write(self, event: str, **data):
        """Append one event. Never raises: a full disk mustn't stop Jarvis talking."""
        if _private(self, event, data):
            if event not in ("guard", "phone", "always_allow", "crash"):
                return
            data = {"private": True}
        else:
            _tell(self.noticed, event, data)
        if not self.enabled:
            return
        record = {"ts": datetime.now().isoformat(timespec="microseconds"), "session": self.session,
                  "event": event, **_clean({k: v for k, v in data.items() if v is not None})}
        line = json.dumps(record, ensure_ascii=False, default=str) + "\n"
        with self._lock:
            try:
                path = self._file(len(line.encode("utf-8")))
                with open(path, "a", encoding="utf-8") as f:
                    f.write(line)
            except OSError as e:
                if not self._warned:
                    self._warned = True
                    print(f"(debug log couldn't be written: {e})")

    def error(self, event: str, exc: BaseException, **data):
        # An entry may already hold an earlier error (a model call failed, then the apology did too):
        # keep it under earlier_* rather than lose this one.
        for key in ("error", "traceback"):
            if key in data:
                data[f"earlier_{key}"] = data.pop(key)
        self.write(event, **_error(exc), **data)

    # ---------- files ----------
    def _path(self, day: date, part: int) -> Path:
        suffix = f".{part}" if part > 1 else ""
        return self.folder / f"jarvis-{day.isoformat()}{suffix}.jsonl"

    def _file(self, adding: int) -> Path:
        day = self.today()
        if day != self._day:  # first write, or past midnight: pick up where today's file left off
            self.folder.mkdir(parents=True, exist_ok=True)
            self._day = day
            self._part = max([p for d, p, _ in self._files() if d == day] or [1])
            self.prune()
        path = self._path(day, self._part)
        if path.exists() and path.stat().st_size + adding > self.max_file:
            self._part += 1
            path = self._path(day, self._part)
            self.prune()
        return path

    def _files(self) -> list[tuple[date, int, Path]]:
        found = []
        for p in self.folder.glob("jarvis-*.jsonl"):
            m = _NAME.match(p.name)
            if m:
                try:
                    found.append((date.fromisoformat(m.group(1)), int(m.group(2) or 1), p))
                except ValueError:
                    pass
        return sorted(found)

    def scrub(self, concerns, *, details=False) -> int:
        """Take the words out of every entry for which concerns(entry) is true. What kind of request it was, and how long it took, stay.
        How many there were."""
        gone = 0
        with self._lock:
            for _, _, path in self._files():
                try:
                    lines, changed = path.read_text(encoding="utf-8", errors="replace").splitlines(), 0
                    for i, line in enumerate(lines):
                        try:
                            e = json.loads(line)
                        except ValueError:
                            continue
                        if isinstance(e, dict) and (details or _worded(e)) and concerns(e):
                            lines[i] = json.dumps({k: v for k, v in e.items() if k in ({"ts", "session", "event"} if details else _KEPT) and not isinstance(v, (dict, list))} | {"text": FORGOTTEN}, ensure_ascii=False)
                            changed += 1
                    if changed:
                        new = path.with_name(path.name + ".new")
                        new.write_text("\n".join(lines) + "\n", encoding="utf-8")
                        new.replace(path)
                        gone += changed
                except OSError as e:
                    if details:
                        raise
                    print(f"({path.name} couldn't be changed: {e})")
        return gone

    def prune(self):
        """Delete days older than keep_days, then the oldest files until under max_total_mb."""
        files = self._files()
        cutoff = self.today() - timedelta(days=max(self.keep_days, 1) - 1)
        current = self._path(self._day, self._part) if self._day else None
        kept = []
        for d, p, path in files:
            if d < cutoff and path != current:
                path.unlink(missing_ok=True)
            else:
                kept.append(path)
        sizes = {p: p.stat().st_size for p in kept if p.exists()}
        total = sum(sizes.values())
        for path in kept:  # oldest first
            if total <= self.max_total:
                break
            if path == current:
                continue
            path.unlink(missing_ok=True)
            total -= sizes.get(path, 0)


def previous_session(log, fell: dict):
    """Look back to the last start or goodbye. Loading this run may already have written a new part."""
    if not log.enabled:
        return
    from . import supervisor

    try:
        for _, _, file in reversed(log._files()):
            for line in reversed(file.read_text(encoding="utf-8", errors="replace").splitlines()):
                if '"session_start"' not in line and '"session_end"' not in line:
                    continue
                try:
                    entry = json.loads(line)
                except ValueError:  # cut off while writing
                    continue
                if not isinstance(entry, dict) or entry.get("session") == log.session:
                    continue
                if entry.get("event") == "session_end":
                    return
                if entry.get("event") == "session_start":
                    code = None
                    for exit_info in (fell, supervisor.read(log.folder / "last-exit.json")):
                        try:
                            if float(exit_info.get("at", 0)) >= datetime.fromisoformat(entry["ts"]).timestamp():
                                code = int(exit_info["code"])
                                break
                        except (KeyError, ValueError, TypeError, OverflowError):
                            pass
                    log.write("missing_session_end", previous_session=entry.get("session"), code=code)
                    return
    except OSError:  # an old log he cannot read must not keep him from starting
        return


def _worded(entry: dict) -> bool:
    return entry.get("text") != FORGOTTEN and any(entry.get(k) for k in ("text", "reply", "misheard", "said"))


_SAYS_SO = re.compile(r"pass(?:word|code|phrase|wd)|secret|(?:api|access|private)_?(?:key|token)|token|pin|cvv|otp", re.I)


def _clean(value):
    """As it may be written down: cut to a length, without secrets or other people's words."""
    if isinstance(value, str):
        return without_secrets(_trim(hidden(value)))  # cutting through an unkept quotation would lose its closing mark
    if isinstance(value, dict):
        return {k: GONE if isinstance(v, str) and v and _SAYS_SO.fullmatch(str(k)) else _clean(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_clean(v) for v in value]
    return value


def _trim(value: str) -> str:
    return value[:MAX_FIELD_CHARS] + f"... [{len(value) - MAX_FIELD_CHARS} more characters]" if len(value) > MAX_FIELD_CHARS else value


def make_log(cfg) -> ConversationLog | NullLog:
    spec = cfg.raw.get("debug_log") or {}
    if not spec.get("enabled", False):
        return NullLog()
    return ConversationLog(cfg.path(str(spec.get("folder", "./logs"))),
                           max_file_mb=float(spec.get("max_file_mb", 5)),
                           keep_days=int(spec.get("keep_days", 14)),
                           max_total_mb=float(spec.get("max_total_mb", 50)))


class Timer:
    """Seconds since start, rounded for the log."""
    def __init__(self):
        self.start = time.perf_counter()

    def __call__(self) -> float:
        return round(time.perf_counter() - self.start, 3)
