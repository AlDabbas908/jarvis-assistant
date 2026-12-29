"""The hands-free part of live_windows_life.py, run by the installed Python in its disposable copy."""
import json
import os
import threading
import time
from contextlib import nullcontext
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

QUESTION = "tell me something nice about the sea"
CONTROL = Path("control")


def startup(wanted):
    """Have this copy make the actual Startup shortcut. Read back all three parts of its command."""
    import pythoncom
    from jarvis import app_icon, with_computer

    pythoncom.CoInitialize()
    try:
        with_computer.turn(wanted)
        path = with_computer._place()
        if not wanted:
            if path.exists():
                raise SystemExit(1)
            return
        link = app_icon._link(path)
        parts = [link.GetPath(0)[0], link.GetArguments(), link.GetWorkingDirectory()]
        (CONTROL / "shortcut").write_text(json.dumps(parts), encoding="utf-8")
    finally:
        pythoncom.CoUninitialize()


def email():
    """Use the registry on the runner. Neither Outlook nor a browser gets a chance to start."""
    from jarvis import actions, web_mail
    from jarvis.actions import outlook
    from jarvis.config import load_config

    if outlook._setup_problem() != outlook.NO_CLASSIC:
        raise SystemExit(2)
    chrome = SimpleNamespace(chrome="chrome", folder=CONTROL)
    page = SimpleNamespace(eval=lambda script: {"unread": 0, "rows": [], "known": True})
    with patch("jarvis.own_chrome.own_chrome", return_value=chrome), patch("win32com.client.Dispatch", side_effect=AssertionError) as dispatch:
        mail = actions.make_runner(load_config()).outlook
        if not isinstance(mail, web_mail.WebOutlook) or mail.has_calendar:
            raise SystemExit(3)
        with patch.object(mail.mail, "_page", return_value=nullcontext(page)):
            if "No unread emails" not in mail.unread():
                raise SystemExit(4)
        chrome.chrome = None
        try:
            actions.make_runner(load_config()).outlook.unread()
        except actions.ActionError as e:
            if str(e) == outlook.NO_CLASSIC and not dispatch.called:
                return
        raise SystemExit(5)


class Page(BaseHTTPRequestHandler):
    """What the launcher asks of his window. Record only a request to show it."""
    def do_GET(self):
        if self.path != "/api/info":
            return self.send_error(404)
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b'{"state":"standby"}')

    def do_POST(self):
        if self.path != "/api/window" or json.loads(self.rfile.read(int(self.headers["Content-Length"]))) != {"do": "open"}:
            return self.send_error(400)
        (CONTROL / "shown").touch()
        self.send_response(200)
        self.end_headers()

    def setup(self):
        self.request.settimeout(3)
        super().setup()


def main():
    """A typed conversation. Pause in the model, while respond() still has the request on disk."""
    from jarvis import supervisor
    from jarvis.brain import Brain
    from jarvis.config import load_config
    from jarvis.cut_off import make_doing
    from jarvis.main import respond
    from jarvis.own_port import OwnPort
    from jarvis.updates import mark
    from jarvis.voice_out import SilentSpeaker

    class Server(OwnPort, ThreadingHTTPServer):
        pass

    def answer(*args, **kw):
        (CONTROL / "answering").touch()
        time.sleep(30)
        return "The sea is blue."

    cfg = load_config()
    brain = Brain(cfg, ask=answer, claude=None, actions=None)
    brain.doing = doing = make_doing(cfg)
    said = doing.handle("did you crash") if doing.news else ""
    with Server(("127.0.0.1", cfg.raw["hud"]["port"]), Page) as server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        mark("started")
        pid = os.getpid()
        supervisor.write(CONTROL / f"up-{pid}.json", {
            "pid": pid, "login": supervisor.with_computer, "fell": supervisor.fell, "news": doing.fell,
            "recovered": QUESTION in said and doing.again() == QUESTION, "profile": Path.home() == Path.cwd().parent,
            "stayed": "4 times" in said and "stayed closed" in said,
        })
        end = time.monotonic() + 150
        while time.monotonic() < end:
            if (CONTROL / "ask").exists():
                (CONTROL / "ask").unlink()
                respond(brain, SilentSpeaker(), QUESTION, source="typed")
            if (CONTROL / "bye").exists():
                doing.close()
                mark("left")
                return
            time.sleep(0.05)
        raise TimeoutError
