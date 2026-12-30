"""How Claude, at work on an errand (errands.py), uses what Jarvis can do: a small MCP server on this computer.

It listens on this computer only, at a port nobody knows beforehand, answers only to a password made for this one errand, and is there
only while an errand is being worked on. It knows nothing of errands: it is given the tools, and one function that is called for each use.
"""
from __future__ import annotations

import hmac
import json
import re
import secrets
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit

from . import model_answers

NAME = "jarvis"
_LOOKS = set("get list search read find fetch query check view show lookup describe count download retrieve browse".split())
_CHANGES = set("""send reply forward create add make new write update edit change set put delete remove trash move archive mark label share post publish submit buy order pay
    book cancel accept decline respond invite upload import copy rename replace apply run execute start stop play pause save insert append comment react merge close open toggle lock unlock enable disable
    approve grant revoke reset schedule call trigger confirm transfer turn install""".split())


def looks_only(tool: str) -> bool:
    """Whether a connector's tool only reads, going by its name: "search_files" does, "update_file" and "get_and_delete" don't."""
    words = [w.lower() for w in re.findall(r"[A-Z]?[a-z]+|[A-Z]+(?![a-z])", tool.rpartition("__")[2])]
    return bool(set(words) & _LOOKS) and not set(words) & _CHANGES


class _Quiet(ThreadingHTTPServer):
    def handle_error(self, request, client_address):
        """Claude ends without a goodbye, which is nothing to print."""


class Door:
    def __init__(self, tools: dict, use):
        """tools: name -> (description, JSON schema of what it takes). use(name, arguments) does it and gives what to say back; whatever it
        raises is told to Claude as an error."""
        self.tools, self.use, self.key = tools, use, secrets.token_urlsafe(32)
        door = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"
            timeout = 3600

            def log_message(self, *a):
                pass

            def _answer(self, code: int, body: bytes = b""):
                self.send_response(code)
                if body:
                    self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self):
                self._answer(405)
            do_DELETE = do_GET

            def do_POST(self):
                try:
                    body = self.rfile.read(min(int(self.headers.get("Content-Length") or 0), 4_000_000))
                    if not hmac.compare_digest((self.headers.get("Authorization") or "").encode(), f"Bearer {door.key}".encode()):
                        return self._answer(401)
                    asked = json.loads(body)
                    if not isinstance(asked, dict):
                        return self._answer(400)
                    if "id" not in asked:  # only news, nothing to answer
                        return self._answer(202)
                    self._answer(200, json.dumps({"jsonrpc": "2.0", "id": asked["id"], "result": door._result(asked.get("method"), asked.get("params") or {})}).encode())
                except (ValueError, OSError) as e:
                    print(f"[errand] {e.__class__.__name__}: {e}")
        self._server = _Quiet(("127.0.0.1", 0), Handler)
        self._server.daemon_threads = True
        threading.Thread(target=self._server.serve_forever, args=(0.05,), name="errand door", daemon=True).start()

    def _result(self, method: str, params: dict) -> dict:
        if method == "initialize":
            return {"protocolVersion": params.get("protocolVersion") or "2025-06-18", "capabilities": {"tools": {}}, "serverInfo": {"name": NAME, "version": "1"}}
        if method == "tools/list":
            return {"tools": [{"name": n, "description": about, "inputSchema": {"type": "object", **takes}} for n, (about, takes) in self.tools.items()]}
        if method != "tools/call":
            return {}
        name, given = params.get("name"), params.get("arguments")
        try:
            if name not in self.tools:
                raise ValueError("There is no such tool.")
            model_answers.checked(given, self.tools[name][1])
            said, wrong = self.use(name, given), False
        except Exception as e:
            said, wrong = str(e) or e.__class__.__name__, True
        return {"content": [{"type": "text", "text": said}], "isError": wrong}

    # ---------- for ClaudeCode.work ----------
    @property
    def servers(self) -> dict:
        return {NAME: {"type": "http", "url": f"http://127.0.0.1:{self._server.server_port}/", "headers": {"Authorization": "Bearer ${JARVIS_ERRAND_KEY}"}}}

    @property
    def env(self) -> dict:
        # Without the first it starts before the tools are there, and sees none.
        return {"JARVIS_ERRAND_KEY": self.key, "MCP_CONNECTION_NONBLOCKING": "false", "MCP_TOOL_TIMEOUT": "3600000"}

    def close(self):
        self._server.shutdown()
        self._server.server_close()

    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.close()


_CHROME = "mcp__claude-in-chrome__"
_SEEING = {"read_page", "find", "get_page_text", "navigate", "tabs_context_mcp", "tabs_create_mcp", "tabs_close_mcp", "read_console_messages", "read_network_requests", "select_browser", "switch_browser",
           "list_connected_browsers", "resize_window"}
_HANDS_OFF = {"screenshot", "scroll", "scroll_to", "wait", "zoom", "hover", "mouse_move"}  # what the computer tool does without pressing
# Where a press could send something as the user, or spend their money: Jarvis sends by himself, and nobody pays on an errand.
_NOT_THERE = re.compile(r"(?:^|\.)(?:mail\.google|gmail|outlook\.(?:live|office|office365|cloud\.microsoft)|mail\.yahoo|mail\.proton|icloud|whatsapp|web\.telegram|telegram|messenger|discord|slack|teams\.(?:microsoft|live)|messages\.google|"
                        r"paypal|wise|revolut|checkout\.stripe|pay\.google|pay\.amazon)(?:\.[a-z]+)*$", re.I)


def _chrome(name: str, given: dict, press: bool) -> str:
    if name == "browser_batch":
        steps = [x for k in ("actions", "calls", "steps", "tools") for x in (given.get(k) if isinstance(given.get(k), list) else []) if isinstance(x, dict)]
        said = [_chrome(str(x.get("name") or x.get("tool") or "").rpartition("__")[2], x.get("input") or x.get("arguments") or x.get("args") or {}, press) for x in steps]
        return next((s for s in said if s), "") if steps else "Do these one at a time."
    if name == "navigate":
        url = str(given.get("url") or "")
        host = urlsplit(url if "//" in url else f"https://{url}").hostname or ""
        return "Mail, chats and payments are not opened in Chrome on an errand. Use the send and look tools, and leave paying to the user." if _NOT_THERE.search(host) else ""
    if name in _SEEING or name == "computer" and given.get("action") in _HANDS_OFF:
        return ""
    if name in ("computer", "form_input"):
        return "" if press else "On this errand Chrome is only for reading: open pages by their address. If the job can't be done without pressing something there, leave that step to the user, with progress state waiting."
    return "That isn't used on an errand. Read the page, or leave this step to the user with progress state waiting."


def may(tool: str, given: dict, press: bool = False) -> str:
    """What Claude may use on an errand besides files, scripts and the web, which its own auto mode decides on: "", or why not.
    press: the job itself, as the user gave it, needs things pressed or filled in on a website."""
    if tool.startswith(_CHROME):
        return _chrome(tool.removeprefix(_CHROME), given, press)
    if tool.startswith(f"mcp__{NAME}__") or tool.startswith("mcp__") and looks_only(tool):
        return ""
    if tool == "AskUserQuestion":
        return "Nobody is there. Ask with the ask_user tool, and carry on with the rest."
    if tool.startswith("mcp__"):
        return "On an errand this connector may only be read from. Get it ready and leave this step to the user, with progress state waiting."
    return "The user isn't there to allow this. Find another way, or leave this step to them with progress state waiting."
