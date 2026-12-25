"""What went wrong in Jarvis himself, as fixes.py may know it: the kind of error and the places in his own code it came through.

A fault is noted from a traceback in his log, and nothing else of it is kept. What was asked, what he answered and the words of an error can hold an
email, a page or a message somebody wrote, and a fault ends up in front of a model that changes his code. So:

- A place counts only if his own code has it: a file of his, a function of that name in it, and that line inside the function.
- An error's own words are kept only where Python wrote them ("'NoneType' object has no attribute 'strip'"), and any name in them has to be one
  that stands in those files already.
- Everything else is dropped, not cleaned.

Errors that are not his doing (no internet, a full disk, a used-up plan) are no faults. One that may come from another program has to come twice.
"""
from __future__ import annotations

import ast
import builtins
import hashlib
import json
import re
import threading
from datetime import datetime, timedelta
from pathlib import Path

KEEP = 20                       # faults remembered
FORGET = timedelta(days=14)
MOST_TRIES = 2                  # nights spent on one
MOST_PLACES = 8                 # of the way an error took
# A mistake in the code, so once is enough. Any other may be Outlook's or Windows's, and has to come again.
CERTAIN = {"TypeError", "AttributeError", "KeyError", "IndexError", "ValueError", "NameError", "UnboundLocalError", "ZeroDivisionError", "AssertionError", "RecursionError", "UnicodeDecodeError",
           "UnicodeEncodeError", "JSONDecodeError", "StopIteration", "LookupError", "OverflowError", "NotImplementedError"}
# Not something a change to his code would help with.
NOT_HIS = {"ActionError", "MaybeSent", "CodexError", "ClaudeError", "GitHubError", "ServerDown", "ConnectionError", "ConnectionResetError", "ConnectionRefusedError", "ConnectionAbortedError", "BrokenPipeError",
           "TimeoutError", "TimeoutExpired", "URLError", "HTTPError", "RemoteDisconnected", "IncompleteRead", "SSLError", "SSLCertVerificationError", "gaierror", "MemoryError", "KeyboardInterrupt", "SystemExit",
           "ImportError", "ModuleNotFoundError", "SyntaxError", "IndentationError", "PermissionError", "Trouble"}
_PLACE = re.compile(r'^\s*File "([^"\n]+)", line (\d+), in (\S+)\s*$', re.M)
_NAME = re.compile(r"[A-Za-z_]\w{0,60}")
_WORD = r"[A-Za-z_]\w{0,60}"
# Python's own words. Whatever a group catches has to be a name his code has.
_PYTHONS = [re.compile(p) for p in (
    rf"'({_WORD})' object has no attribute '({_WORD})'", rf"'({_WORD})' object is not (?:callable|iterable|subscriptable|an iterator|a mapping)", rf"'({_WORD})' object does not support item (?:assignment|deletion)",
    rf"'({_WORD})' object cannot be interpreted as an integer", rf"module '(?:jarvis\.)?({_WORD})' has no attribute '({_WORD})'", rf"unsupported operand type\(s\) for [-+*/%|&^<>=]{{1,3}}: '({_WORD})' and '({_WORD})'",
    rf"'[<>=]{{1,2}}' not supported between instances of '({_WORD})' and '({_WORD})'", rf"argument of type '({_WORD})' is not (?:iterable|a container or iterable)", rf"cannot unpack non-iterable ({_WORD}) object",
    rf"can only concatenate str \(not \"({_WORD})\"\) to str", rf"expected string or bytes-like object, got '({_WORD})'", rf"object of type '({_WORD})' has no len\(\)", rf"(?:string|list) indices must be integers(?: or slices)?, not '?({_WORD})'?",
    rf"(?:{_WORD}\.)?({_WORD})\(\) missing \d+ required (?:positional|keyword-only) arguments?: '({_WORD})'(?:(?:,)?(?: and)? '({_WORD})')*", rf"(?:{_WORD}\.)?({_WORD})\(\) got an unexpected keyword argument '({_WORD})'",
    rf"(?:{_WORD}\.)?({_WORD})\(\) takes \d+ positional arguments? but \d+ (?:was|were) given", rf"(?:{_WORD}\.)?({_WORD})\(\) got multiple values for argument '({_WORD})'", rf"name '({_WORD})' is not defined",
    rf"cannot access local variable '({_WORD})' where it is not associated with a value", rf"'({_WORD})'", r"(?:list|tuple|string|pop from empty list|list assignment)(?: index out of range)?", r"pop from an? empty (?:list|deque|set)",
    r"(?:not enough|too many) values to unpack \(expected \d+(?:, got \d+)?\)", r"dictionary changed size during iteration", r"maximum recursion depth exceeded(?: (?:in comparison|while calling a Python object))?", r"(?:division by zero|integer division or modulo by zero|float division by zero)",
    r"(?:min|max)\(\) (?:arg is an empty sequence|iterable argument is empty)", r"Expecting value: line \d+ column \d+ \(char \d+\)", r"Invalid isoformat string", r"can't compare offset-naive and offset-aware datetimes",
    r"can't subtract offset-naive and offset-aware datetimes", r"day is out of range for month", r"I/O operation on closed file\.?", r"generator already executing", r"substring not found")]
# Python's words with a value after them: only the words.
_CUT = re.compile(r"(invalid literal for int\(\) with base \d+|could not convert string to float|Invalid isoformat string|time data|Unterminated string starting at|Extra data)\b.*", re.S)


def without_words(error: str, traceback: str) -> str:
    """The way an error came, without the error's own words at the end: those could be made to look like more of the way. "" if they aren't found there."""
    kind, _, message = error.partition(":")
    message, text = message.strip(), str(traceback).rstrip()
    for body in (text, re.sub(r"\. Did you (?:mean|forget)[^\n]*$", "", text)):  # Python's own guess comes after them
        if body.endswith(message) and (m := re.search(r"(?:^|\n)[\w.]*?" + re.escape(kind.strip().rpartition(".")[2]) + (r":\s*$" if message else r":?\s*$"), body[:len(body) - len(message)])):
            return body[:m.start()] + "\n"
    return ""


def parse(traceback: str) -> list[tuple[str, int, str]]:
    """Every (file, line, function) in the last of the errors it tells of, as it says them."""
    last = str(traceback).rpartition("Traceback (most recent call last):")[2]
    return [(f.replace("\\", "/"), int(line), name) for f, line, name in _PLACE.findall(last)]


class Code:
    """His own source: whether a place an error names is really there."""

    def __init__(self, root: Path):
        self.root, self._read = Path(root), {}

    def of(self, name: str) -> tuple[str, dict[str, list[tuple[int, int]]]] | None:
        """(the text of a file of his, where each function in it begins and ends)."""
        if not re.fullmatch(r"jarvis/(?:\w+/)*\w+\.py", name):
            return None
        at = self.root / name
        try:
            stamp = at.stat().st_mtime_ns
            if name not in self._read or self._read[name][0] != stamp:
                text = at.read_text(encoding="utf-8")
                spans: dict[str, list[tuple[int, int]]] = {}
                for n in ast.walk(ast.parse(text)):
                    if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
                        spans.setdefault(n.name, []).append((min([n.lineno, *(d.lineno for d in n.decorator_list)]), n.end_lineno))
                self._read[name] = stamp, (text, spans)
        except (OSError, ValueError, SyntaxError):
            return None
        return self._read[name][1]

    def _name(self, file: str) -> str:
        """What a file of his is called from his own folder, or ""."""
        top = self.root.as_posix().rstrip("/") + "/"
        return file[len(top):] if file.lower().startswith(top.lower()) else ""

    def place(self, file: str, line: int, function: str) -> dict | None:
        name = self._name(file)
        got = self.of(name) if name else None
        if not got:
            return None
        text, spans = got
        inside = function in ("<module>", "<lambda>", "<listcomp>", "<genexpr>", "<dictcomp>", "<setcomp>") and 0 < line <= text.count("\n") + 1
        return {"file": name, "line": line, "in": function} if inside or any(a <= line <= b for a, b in spans.get(function, ())) else None

    def words(self, names) -> set[str]:
        return {w for n in names if (got := self.of(n)) for w in _NAME.findall(got[0])}


def shape(message: str, words) -> str:
    """The words of an error, if they are Python's and name nothing his code doesn't, else ""."""
    message = message.strip()
    if m := _CUT.match(message):
        return m[1]
    message = message.split(". Did you mean")[0]
    m = next((m for p in _PYTHONS if (m := p.fullmatch(message))), None)
    known = lambda w: w in words or hasattr(builtins, w) or w in ("NoneType", "function", "method", "module", "generator")
    return message if m and all(known(w) for w in re.findall(rf"'({_WORD})'", message)) and all(known(w) for w in m.groups() if w) else ""


class Faults:
    def __init__(self, root: Path, path: Path | None, *, version: str = "", left_alone=lambda name: False, now=datetime.now):
        """version: which one of him this is: a fault of another is no longer his. left_alone(file): not one he may change himself."""
        self.code, self.path, self.version, self.left_alone, self.now = Code(root), path, version, left_alone, now
        self._lock = threading.RLock()
        self.items: list[dict] = []
        try:
            got = json.loads(path.read_text(encoding="utf-8")) if path and path.exists() else []
            self.items = [f for f in got if isinstance(f, dict) and {"code", "kind", "places", "last", "times", "tries", "version"} <= set(f)]
        except (OSError, ValueError, TypeError):
            pass

    def save(self):
        if not self.path:
            return
        with self._lock:
            try:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                part = self.path.with_suffix(".part")
                part.write_text(json.dumps(self.items, ensure_ascii=False), encoding="utf-8")
                part.replace(self.path)
            except OSError as e:
                print(f"(what went wrong couldn't be noted: {e})")

    # ---------- noticing ----------
    def seen(self, event: str, data: dict):
        """Something was written in his log. An exchange can hold an error in a step, one of its own, or none."""
        if data.get("traceback") and not data.get("error_kind"):
            self.note(str(data.get("error", "")), data["traceback"], {"exchange": "answering you", "transcribe": "listening to you", "wake word": "listening for my name", "crash": "running at all", "self_test": "trying myself out at night"}.get(event, "something in the background"))
        for s in data.get("steps") or []:
            if isinstance(s, dict) and s.get("traceback"):
                tool = str(s.get("tool") or "")
                self.note(str(s.get("error", "")), s["traceback"], f"a step called “{tool.replace('_', ' ')}”" if re.fullmatch(r"[a-z_]{2,30}", tool) else "something you asked for")

    def note(self, error: str, traceback: str, doing: str) -> dict | None:
        """Keep it, if it is a fault of his own."""
        kind, _, message = error.partition(":")
        kind = kind.strip().rpartition(".")[2]
        if not _NAME.fullmatch(kind) or kind in NOT_HIS:
            return None
        places = [p for f, line, name in parse(without_words(error, traceback)) if (p := self.code.place(f, line, name))][-MOST_PLACES:]
        if not places or self.left_alone(places[-1]["file"]):
            return None
        words = self.code.words({p["file"] for p in places})
        if not hasattr(builtins, kind) and kind not in words and kind not in ("com_error", "JSONDecodeError"):
            kind = "Error"
        last = places[-1]
        code = hashlib.sha256(f"{kind}|{last['file']}|{last['in']}".encode()).hexdigest()[:10]
        now = self.now().isoformat(timespec="seconds")
        with self._lock:
            f = self.get(code)
            if f is None:
                f = {"code": code, "first": now, "times": 0, "tries": 0, "version": self.version}
                self.items.append(f)
            f.update(kind=kind, says=shape(message, words), places=places, doing=doing, last=now, times=f["times"] + 1)
            self._tidy()
            self.save()
        return f

    def _tidy(self):
        old = (self.now() - FORGET).isoformat()
        self.items = [f for f in self.items if f["last"] >= old and f["version"] == self.version][-KEEP:]

    # ---------- choosing ----------
    def get(self, code: str) -> dict | None:
        return next((f for f in self.items if f["code"] == code and f["version"] == self.version), None)

    def sure(self, f: dict) -> bool:
        return f["kind"] in CERTAIN or f["times"] > 1

    def next(self, skip=(), asked: bool = False) -> dict | None:
        """The one to work on: what happens most first, or, when the user asks, what happened last."""
        with self._lock:
            self._tidy()
            left = [f for f in self.items if f["code"] not in skip and (asked or f["tries"] < MOST_TRIES and self.sure(f))]
            return max(left, key=lambda f: f["last"] if asked else (f["times"], f["last"]), default=None)

    def tried(self, code: str):
        with self._lock:
            if f := self.get(code):
                f["tries"] += 1
                self.save()

    def give_up(self, code: str):
        """The user doesn't want a fix for it. "Fix yourself" still gets one."""
        with self._lock:
            if f := self.get(code):
                f["tries"] = MOST_TRIES
                self.save()

    def told(self, f: dict) -> str:
        """All a model gets to see of it."""
        way = "\n".join(f"  {p['file']}:{p['line']} in {p['in']}" for p in f["places"])
        return f"{f['kind']}{': ' + f['says'] if f['says'] else ''}\nThe way it came, the place it was raised last:\n{way}"
