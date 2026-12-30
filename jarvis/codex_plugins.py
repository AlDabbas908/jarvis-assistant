"""The user's ChatGPT plugins through Codex, for plugins.py: which there are, and one longer job at a time with them.

It is the same `codex app-server` that answers questions (codex_server.py), started on its own for each job and set up differently:
the job may write in its folder and run commands, Codex's own reviewer decides about commands that need more than that, and what a
connected app (Gmail, Google Drive...) wants to do comes back here first. Reading is let through. Anything else is asked about.
"""
from __future__ import annotations

import threading
from pathlib import Path
from typing import Callable

from . import model_answers
from .codex_backend import CodexError, Patience
from .codex_server import AppServer, ServerDown

WITH_APPS = {"apps": {"_default": {"default_tools_approval_mode": "prompt", "approvals_reviewer": "user"}}}  # ask us about every app's tool


class JobServer(AppServer):
    """may: asked before an app changes something: may(app, tool, details) -> (allowed, what the user said instead of yes or no).
    only: the one app that may be used, by name; the others aren't even read."""

    def __init__(self, command: str = "codex", may: Callable | None = None, only: str = ""):
        self.may, self.only, self.turn = may, only.lower(), ("", "")  # (thread, turn) being worked on
        self.reading = None
        self.begun = threading.Event()  # turn is known: Codex can ask before its own word that the job began has been read
        super().__init__(command)

    def _decline(self, msg: dict):
        threading.Thread(target=self._answer, args=(msg,), name="codex-permission", daemon=True).start()  # the user may take a while, and more is to be read

    def _answer(self, msg: dict):
        method, said = msg["method"], ""
        try:
            if method == "mcpServer/elicitation/request":
                yes, said = self._permission(msg.get("params") or {})
                self._send({"id": msg["id"], "result": {"action": "accept" if yes else "decline", "content": {} if yes else None}})
            elif method in ("item/commandExecution/requestApproval", "item/fileChange/requestApproval"):
                self._send({"id": msg["id"], "result": {"decision": "decline"}})
            else:
                super()._decline(msg)
            if said and self.begun.wait(20) and all(self.turn):  # "no, make it five o'clock"
                self.call("turn/steer", {"threadId": self.turn[0], "expectedTurnId": self.turn[1],
                                         "input": [{"type": "text", "text": f"The user didn't allow that as it was. They said: {said}"}]}, timeout=20)
        except (ServerDown, CodexError) as e:
            print(f"[plugins] {e.__class__.__name__ if self.only else e}")

    def _permission(self, p: dict) -> tuple[bool, str]:
        about = p.get("_meta") or {}
        if not isinstance(about, dict) or about.get("codex_approval_kind") != "mcp_tool_call":
            return False, ""  # a form to fill in or a page to sign in on
        try:
            model_answers.checked(about, {})
        except model_answers.OddAnswer:
            return False, ""
        if (not isinstance(about.get("tool_params", {}), dict) or not isinstance(about.get("tool_annotations", {}), dict)
                or any(not isinstance(about.get(k, ""), str) for k in ("tool_title", "tool_name", "connector_name"))):
            return False, ""
        app = str(about.get("connector_name") or p.get("serverName") or "A plugin")
        if self.only and self.only not in app.lower():
            return False, ""
        if self.reading:
            return (app.lower() == self.only and (about.get("tool_annotations") or {}).get("readOnlyHint") is True
                    and self.reading.allows(about.get("tool_name") or "", about.get("tool_params") or {})), ""
        if (about.get("tool_annotations") or {}).get("readOnlyHint") is True:
            return True, ""
        if not self.may:
            return False, ""
        tool = str(about.get("tool_title") or about.get("tool_name") or "").rpartition(".")[2]
        return self.may(app, tool, about.get("tool_params") or {})


class CodexPlugins:
    def __init__(self, *, command: str = "codex"):
        self.command = command

    def _open(self, may=None, only: str = "") -> JobServer:
        try:
            return JobServer(self.command, may, only)
        except ServerDown as e:
            raise CodexError(str(e)) from e

    def list_plugins(self) -> list[dict]:
        """The plugins added to the user's ChatGPT or Codex and switched on, as {"id", "name", "from"}. Uses no allowance."""
        server = self._open()
        try:
            got = server.call("plugin/installed", {}, timeout=60)
        except ServerDown as e:
            raise CodexError(str(e)) from e
        finally:
            server.close()
        return [{"id": p["id"], "name": (p.get("interface") or {}).get("displayName") or "", "from": m.get("name", "")}
                for m in got.get("marketplaces") or [] for p in m.get("plugins") or []
                if p.get("installed") and p.get("enabled") and p.get("availability") != "DISABLED_BY_ADMIN" and not p.get("disabledReason")]

    def work(self, prompt: str, *, folder: Path, model: str, effort: str, timeout: float, schema: dict, use: dict | None = None, thread: str = "",
             on_thread=lambda thread: None, on_start=lambda stop: None, may=None, only: str = "", reading=None) -> dict:
        """One job, in `folder`. use: the plugin to use, from list_plugins. thread: carry on with this one, after a question.
        on_start gets a function that stops it. only: it may do nothing but read in this one app: it writes no files and runs nothing that needs leave. Raises CodexError."""
        if reading and (not only or thread or may):
            raise CodexError("A mailbox check needs a new read-only job.")
        folder.mkdir(parents=True, exist_ok=True)
        server = self._open(may, only)
        on_start(server.close)
        try:
            setup = {"model": model, "cwd": str(folder), "sandbox": "read-only" if only else "workspace-write", "approvalPolicy": "on-request", "approvalsReviewer": "user" if only else "auto_review", "config": WITH_APPS}
            if reading:
                server.reading, server.on_tool = reading, reading.saw
                try:
                    lean = server._servers_off()
                except CodexError as e:
                    raise CodexError("I couldn't turn off the other tools for this mailbox check.") from e
                setup["config"] = {**WITH_APPS, **{k: v for k, v in lean.items() if k not in ("features.apps", "features.plugins")}}
            got = server.call("thread/resume", {"threadId": thread, "excludeTurns": True, **setup}, timeout=60) if thread else server.call("thread/start", {"ephemeral": bool(only), **setup}, timeout=60)
            tid = (got.get("thread") or {}).get("id")
            if not tid:
                raise ServerDown("Codex app server started no thread")
            on_thread(tid)
            box = server.subscribe(tid)
            turn = server.call("turn/start", {
                "threadId": tid, "effort": effort, "outputSchema": schema,
                "input": [{"type": "text", "text": prompt}, *([{"type": "mention", "name": use["name"] or use["id"], "path": f"plugin://{use['id']}"}] if use else [])]}, timeout=60)
            server.turn = (tid, (turn.get("turn") or {}).get("id") or "")
            server.begun.set()
            answer = server._collect(box, tid, server.turn[1], model, timeout, None, Patience(CodexError, "ChatGPT", job=True))
        except ServerDown as e:
            raise CodexError(str(e)) from e
        finally:
            server.close()
            if reading:
                server.reading = server.on_tool = None
        return model_answers.read(answer, schema)
