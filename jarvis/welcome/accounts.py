"""Their own ChatGPT and their own Claude, in the first-run setup: put the maker's own tool on this computer, have them sign in
in the browser, and see that it answers. Account is also what every other sign-in of the setup is made of (places.py, github.py).

Jarvis never sees a password. The sign-in is between the browser and OpenAI or Anthropic, whose tools (Codex and Claude Code) keep
it, as they would without him. Both come from the makers' own addresses, with the installers they publish, and need no administrator.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

from .. import online
from ..codex_backend import CodexError, find_codex

WINDOWS = sys.platform == "win32"
SIGN_IN_SECONDS = 900
INSTALL_SECONDS = 900
LINK = re.compile(r"https://[^\s\"'<>\x1b]+")
ESCAPES = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]|\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)")


class Account:
    """Something to sign in to. state: checking, missing (its tool isn't here), installing, out (signed out), waiting (for the
    browser), trying (one short question), ready or failed. note says more, in words for them."""

    key = name = made_by = ""
    needs = ""
    asks = ""       # what he says as its page opens, and once it is signed in. Without them he says something general (lines.py)
    thanks = ""
    join = ""       # where a new account is made
    size = 0        # about how many bytes its installer downloads, for the bar. 0: there is no telling
    confirms = False  # whether they have to say themselves that they are signed in, as he can't see it
    hosts: tuple[str, ...] = ()  # the only places a sign-in link may lead
    windows = unix = ""

    def __init__(self, run=subprocess.run, start=subprocess.Popen, ask=None):
        self.state, self.note, self.link, self.wants_code = "checking", "", "", False
        self.show_code = ""  # one they have to type on the page that is open
        self.installed_here = False  # whether the setup put its tool here, for the uninstaller
        self.has_sign_in = False  # whether its tool has said that they are signed in, though it may not have answered yet
        self._run, self._start, self._ask = run, start, ask
        self._lock, self._login, self._turn = threading.RLock(), None, 0

    def shown(self) -> dict:
        return {"state": self.state, "note": self.note, "link": self.link, "wants_code": self.wants_code, "show_code": self.show_code, "join": self.join, "name": self.name,
                "needs": self.needs, "confirms": self.confirms, "progress": self._progress() if self.state == "installing" else None}

    def _progress(self) -> int | None:
        """How far its download is. It is never said to be done before it is."""
        return min(95, round(100 * bytes_in(self.arriving()) / self.size)) if self.size else None

    def arriving(self) -> Path:
        """The folder its installer downloads into."""
        return _scratch() / f"{self.key}-installer"

    @property
    def ready(self) -> bool:
        return self.state == "ready"

    # ---------- each has its own ----------
    def find(self) -> str:
        raise NotImplementedError

    def signed_in(self, exe: str) -> bool:
        raise NotImplementedError

    def login(self, exe: str) -> list[str]:
        raise NotImplementedError

    def ask(self):
        """One short question, to see that their plan really lets him ask."""
        raise NotImplementedError

    # ---------- buttons ----------
    def look(self):
        """How things are now, without changing anything."""
        self._begin(self._look, "checking")

    def connect(self):
        """Whatever it still takes: install, sign in, try it."""
        self._begin(self._connect, "checking")

    def cancel(self):
        with self._lock:
            self._turn += 1
            self._stop_login()
        self.look()

    def code(self, text: str):
        """The code a browser shows when it can't hand the sign-in back by itself."""
        text = re.sub(r"\s", "", text)[:2000]
        login = self._login
        if text and login and login.stdin:
            try:
                login.stdin.write(text + "\n")
                login.stdin.flush()
            except (OSError, ValueError):
                pass

    def confirm(self):
        """They say that they are signed in."""

    def close(self):
        with self._lock:
            self._turn += 1
            self._stop_login()

    # ---------- doing it ----------
    def _begin(self, what, state: str):
        with self._lock:
            self._turn += 1
            self._stop_login()
            self.has_sign_in = False
            self.state, self.note, self.link, self.wants_code, self.show_code = state, "", "", False, ""
            threading.Thread(target=self._guarded, args=(what, self._turn), daemon=True, name=self.key).start()

    def _guarded(self, what, turn: int):
        try:
            what(turn)
        except Exception as e:  # nothing here may end the setup
            print(f"[setup] {self.name}: {e.__class__.__name__}: {e}")
            self._now(turn, "failed", f"That didn't work ({e.__class__.__name__}). Try again.")

    def _now(self, turn: int, state: str, note: str = "") -> bool:
        """Say how it stands, unless they have pressed something else since."""
        with self._lock:
            if turn != self._turn:
                return False
            self.state, self.note = state, note
            if state != "waiting":
                self.link, self.wants_code, self.show_code = "", False, ""
            return True

    def _here(self) -> str:
        try:
            return self.find()
        except CodexError:
            return ""

    def _look(self, turn: int):
        exe = self._here()
        if not exe:
            self._now(turn, "missing")
        elif not self.signed_in(exe):
            self._now(turn, "out")
        else:
            self._try(turn)

    def _connect(self, turn: int):
        exe = self._here()
        if not exe:
            if not self._now(turn, "installing"):
                return
            trouble = self._install()
            exe = self._here()
            if not exe:
                print(f"[setup] {self.name} wasn't installed: {trouble}")
                self._now(turn, "failed", f"{self.made_by}'s installer didn't finish. {self._why(trouble)}")
                return
            self.installed_here = True
        if not self.signed_in(exe):
            if not self._now(turn, "waiting"):
                return
            if not self._sign_in(turn, exe):
                self._now(turn, "out", "The sign-in wasn't finished. You can start it again.")
                return
        self._try(turn)

    @staticmethod
    def _why(trouble: str) -> str:
        """What to do about an installer that failed, from what it said."""
        if re.search(r"no space|not enough (?:disk )?space|disk (?:is )?full", trouble, re.I):
            return "This computer's disk is full. Make some room, then try again."
        if not online.reachable():
            return "There's no internet just now. Check your connection, then try again."
        if re.search(r"virus|unwanted software|access (?:is |to the path .{0,200} is )?denied|blocked|execution of scripts is disabled|group policy", trouble, re.I):
            return "Something on this computer stopped it, such as its antivirus or a school's or company's rules. Allow it there, then try again."
        return "Try again in a minute."

    def _install(self) -> str:
        if WINDOWS:
            args = ["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command",
                    f"$ProgressPreference='SilentlyContinue'; [Net.ServicePointManager]::SecurityProtocol='Tls12'; irm {self.windows} | iex"]
        else:
            args = ["/bin/bash", "-c", f"set -o pipefail; curl -fsSL {self.unix} | bash"]
        room = _scratch() / f"{self.key}-installer"  # its temporary files go here, so that the bar can tell how far it is
        shutil.rmtree(room, ignore_errors=True)
        room.mkdir(parents=True, exist_ok=True)
        try:
            done = self._run(args, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=INSTALL_SECONDS, stdin=subprocess.DEVNULL,
                             env={**os.environ, "CODEX_NON_INTERACTIVE": "1", **dict.fromkeys(("TMP", "TEMP", "TMPDIR"), str(room))}, **_quiet())
        except (OSError, subprocess.SubprocessError) as e:
            return str(e)
        finally:
            shutil.rmtree(room, ignore_errors=True)
        return "" if done.returncode == 0 else (done.stderr or done.stdout or f"code {done.returncode}").strip()[-600:]

    def _sign_in(self, turn: int, exe: str) -> bool:
        with self._lock:
            if turn != self._turn:
                return False
            login = self._login = self._start([exe, *self.login(exe)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                              text=True, encoding="utf-8", errors="replace", bufsize=1, **_quiet())
        threading.Thread(target=self._read, args=(turn, login), daemon=True).start()
        until = time.monotonic() + SIGN_IN_SECONDS
        while login.poll() is None and time.monotonic() < until and turn == self._turn:
            time.sleep(0.2)
        with self._lock:
            if login is self._login:
                self._stop_login()
        return turn == self._turn and self.signed_in(exe)

    def _read(self, turn: int, login):
        """What the sign-in prints: a link, for when no browser opened, and whether it waits for a code. Read letter by letter, as
        a question has no line of its own."""
        said = ""
        while piece := login.stdout.read(1):
            said = (said + piece)[-6000:]
            if piece not in "\n >:":
                continue
            plain = ESCAPES.sub("", said)
            link = next((x for x in LINK.findall(plain) if x.split("/")[2] in self.hosts), "")
            with self._lock:
                if turn == self._turn and self.state == "waiting":
                    # A link is whole once something has come after it.
                    self.link = link if link and not plain.endswith(link) else self.link
                    self.wants_code = self.wants_code or bool(re.search(r"paste (?:the |your )?code", plain, re.I))

    def _stop_login(self):
        login, self._login = self._login, None
        if login and login.poll() is None:
            if WINDOWS:
                self._run(["taskkill", "/T", "/F", "/PID", str(login.pid)], capture_output=True, **_quiet())
            else:
                login.kill()

    def _try(self, turn: int):
        if not self._now(turn, "trying"):
            return
        self.has_sign_in = True
        try:
            (self._ask or self.ask)()
        except CodexError as e:
            print(f"[setup] {self.name}: {e}")
            if turn == self._turn and e.kind in ("login", "model", "other"):
                self.has_sign_in = False
            self._now(turn, *self.trouble(e.kind))
            return
        self._now(turn, "ready")

    def trouble(self, kind: str) -> tuple[str, str]:
        if kind == "limit":  # signed in, and it will answer again
            return "ready", f"You're signed in, but this plan's limit is used up for now. {self.name} answers again once it resets."
        if kind == "login":
            return "out", "The sign-in has run out. Sign in once more."
        if kind == "offline":
            return "failed", "You're signed in, but there's no internet just now. Check your connection, then try again."
        if kind in ("down", "timeout"):
            return "ready", f"You're signed in, but {self.name} was slow to answer just now. I'll ask it again when I need it."
        return "failed", f"You're signed in, but {self.name} didn't answer. {self.needs}"


def bytes_in(folder: Path) -> int:
    total = 0
    for p in Path(folder).rglob("*"):
        try:
            total += p.stat().st_size if p.is_file() and not p.is_symlink() else 0
        except OSError:
            pass  # renamed just now, as a finished download is
    return total


def _quiet() -> dict:
    return {"creationflags": subprocess.CREATE_NO_WINDOW} if WINDOWS else {}


class ChatGPT(Account):
    key, name, made_by = "chatgpt", "ChatGPT", "OpenAI"
    needs = "Any ChatGPT account works. A free one runs out sooner and gives simpler answers."
    hosts = ("auth.openai.com", "chatgpt.com")
    size = 200_000_000
    windows, unix = "https://chatgpt.com/codex/install.ps1", "https://chatgpt.com/codex/install.sh"

    def find(self) -> str:
        return find_codex()

    def signed_in(self, exe: str) -> bool:
        return self._run([exe, "login", "status"], capture_output=True, timeout=60, stdin=subprocess.DEVNULL, **_quiet()).returncode == 0

    def login(self, exe: str) -> list[str]:
        return ["login"]

    def ask(self):
        from ..codex_backend import run_codex
        from ..services import LUNA

        run_codex("Reply with the word yes.", model=LUNA, effort="low", workdir=_scratch(), timeout=90)


class Claude(Account):
    key, name, made_by = "claude", "Claude", "Anthropic"
    needs = "This needs a paid Claude plan, Pro or higher. The free one doesn't include it."
    hosts = ("claude.ai", "claude.com", "platform.claude.com", "console.anthropic.com")
    size = 330_000_000
    windows, unix = "https://claude.ai/install.ps1", "https://claude.ai/install.sh"

    def arriving(self) -> Path:
        return Path.home() / ".claude" / "downloads"

    def find(self) -> str:
        from ..claude_backend import find_claude

        return find_claude()

    def signed_in(self, exe: str) -> bool:
        done = self._run([exe, "auth", "status"], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60, stdin=subprocess.DEVNULL, **_quiet())
        try:
            return bool(json.loads(done.stdout).get("loggedIn"))
        except (ValueError, AttributeError):
            return False

    def login(self, exe: str) -> list[str]:
        return ["auth", "login"]

    def ask(self):
        from ..claude_backend import ClaudeCode

        claude = ClaudeCode(workdir=_scratch(), timeout=90)
        try:
            claude("Reply with the word yes.", model="claude-sonnet", effort="low")
        finally:
            claude.close()


def _scratch() -> Path:
    import tempfile

    at = Path(tempfile.gettempdir()) / "jarvis-setup"
    at.mkdir(exist_ok=True)
    return at
