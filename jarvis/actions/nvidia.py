"""Asking the NVIDIA app to do things, through the local server it has for assistants like Jarvis.

NVIDIA's app comes with a small program that passes requests on to it (MCP, over its input and output), with tools to
turn Instant Replay on and off and to save what it holds: https://github.com/NVIDIA/nvidia-app-skills. So the game itself
is never touched: nothing is put into it, and no keys are pressed in it.
"""
from __future__ import annotations

import json
import os
import queue
import re
import subprocess
import threading
import time
from pathlib import Path

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
BRIDGE = r"NVIDIA Corporation\NVIDIA app\McpServer\NvAppMcpServer.exe"
WAIT = 12  # seconds for an answer


class NvidiaError(RuntimeError):
    """code: "missing" (no NVIDIA app, or an old one), "closed" (it isn't answering), or NVIDIA's own word for it, like
    "overlay_not_available"."""

    def __init__(self, code: str, said: str = ""):
        super().__init__(said or code)
        self.code = code


class NvidiaApp:
    def __init__(self, bridge: Path | None = None, command: list[str] | None = None):
        self.bridge = bridge or Path(os.environ.get("ProgramFiles", r"C:\Program Files"), *BRIDGE.split("\\"))
        self.command = command or [str(self.bridge)]
        self._given = command is not None

    def ask(self, tool: str, **arguments) -> dict:
        """Use one of its tools. Returns what it tells back, or {"said": ...} when that is only words. It takes only a few
        requests in a row, and says how long to wait."""
        for _ in range(4):
            try:
                return self._ask(tool, arguments)
            except NvidiaError as e:
                busy = re.search(r"rate limited.*?(?:in (\d+) ?s|$)", str(e), re.I | re.S)
                if not busy:
                    raise
                time.sleep(min(10, int(busy[1] or 2)) + 0.3)
        return self._ask(tool, arguments)

    def _ask(self, tool: str, arguments: dict) -> dict:
        if not self._given and not self.bridge.is_file():
            raise NvidiaError("missing")
        try:
            p = subprocess.Popen(self.command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, creationflags=NO_WINDOW)
        except OSError as e:
            raise NvidiaError("closed", str(e)) from e
        lines: queue.Queue = queue.Queue()

        def read():
            for line in p.stdout:
                lines.put(line)
            lines.put(None)
        threading.Thread(target=read, daemon=True).start()

        def send(method: str, params: dict, n: int = 0):
            p.stdin.write((json.dumps({"jsonrpc": "2.0", "method": method, "params": params, **({"id": n} if n else {})}) + "\n").encode())
            p.stdin.flush()

        def answer(n: int) -> dict:
            while True:
                line = lines.get(timeout=WAIT)
                if line is None:
                    raise NvidiaError("closed")
                try:
                    m = json.loads(line)
                except ValueError:
                    continue
                if isinstance(m, dict) and m.get("id") == n:
                    if "error" in m:
                        raise NvidiaError("refused", str(m["error"].get("message")))
                    return m.get("result") or {}
        try:
            send("initialize", {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "jarvis", "version": "1"}}, 1)
            answer(1)
            send("notifications/initialized", {})
            send("tools/call", {"name": tool, "arguments": arguments}, 2)
            got = answer(2)
        except (OSError, queue.Empty) as e:
            raise NvidiaError("closed", str(e)) from e
        finally:
            p.kill()
            p.wait()
        said = " ".join(c.get("text", "") for c in got.get("content") or [] if c.get("type") == "text").strip()
        if got.get("isError"):
            raise NvidiaError(str((got.get("_meta") or {}).get("error_code") or "refused"), said)
        if isinstance(got.get("structuredContent"), dict):
            return got["structuredContent"]
        try:
            told = json.loads(said)
        except ValueError:
            told = None
        return told if isinstance(told, dict) else {"said": said}

    # ---------- Instant Replay ----------
    def replaying(self) -> bool:
        """Whether it is keeping the last minutes of the game."""
        return bool(self.ask("nvapp_overlay_get_status").get("instantReplayEnabled"))

    def replay(self, on: bool):
        self._capture(action="toggle_instant_replay", enable=on)

    def save_replay(self):
        self._capture(action="save_instant_replay")

    def _capture(self, **arguments):
        """What it couldn't do here comes as an ordinary answer: "I couldn't start recording. Launch a supported game." """
        said = str(self.ask("nvapp_overlay_capture", **arguments).get("said", ""))
        if re.search(r"\b(?:couldn.?t|could not|can.?t|cannot|unable|failed)\b", said, re.I):
            raise NvidiaError("nothing", said)

    @staticmethod
    def folder() -> Path:
        """Where it keeps its videos."""
        try:
            import winreg

            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"SOFTWARE\NVIDIA Corporation\Global\ShadowPlay\NVSPCAPS") as k:
                value = winreg.QueryValueEx(k, "DefaultPathW")[0]
            path = Path((value.decode("utf-16-le") if isinstance(value, bytes) else str(value)).strip("\0 "))
            if path.is_dir():
                return path
        except (ImportError, OSError, UnicodeDecodeError):
            pass
        return Path.home() / "Videos"
