"""The power button on his screen once he is shut down (jarvis/off.py), without starting him for real."""
import http.client
import json
import re
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

from jarvis import off, supervisor
from jarvis.off import Off
from test_updates import two, world  # noqa: F401

HERE = Path(__file__).parent.parent


@pytest.fixture
def left():
    """One that has just been left, with little patience."""
    o = Off(free_port(), come=1.5, gone=0.4, look=0.05)
    got = []
    t = threading.Thread(target=lambda: got.append(o.wait()), daemon=True)
    t.start()
    wait_for(lambda: answers(o.port))
    o.ended = lambda seconds=5: (t.join(seconds), got[0] if got else None)[1]
    yield o
    o._over.set()
    t.join(5)


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def wait_for(true, seconds=10):
    end = time.monotonic() + seconds
    while not true():
        assert time.monotonic() < end
        time.sleep(0.02)


def answers(port):
    try:
        return ask(port, "GET", "/api/info")[0] == 503
    except OSError:
        return False


def ask(port, how, path, **headers):
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    c.request(how, path, body=b"{}" if how == "POST" else None, headers=headers)
    r = c.getresponse()
    body = r.read()
    c.close()
    return r.status, body


class Page:
    """His page, as far as this can tell."""

    def __init__(self, port, path="/events"):
        self.c = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
        self.c.request("GET", path)
        self.r = self.c.getresponse()

    def next(self):
        while True:
            line = self.r.fp.readline()
            if not line:
                return None
            if line.startswith(b"data: "):
                return json.loads(line[6:])

    def close(self):
        self.r.close()
        self.c.close()


def test_the_button_starts_him(left):
    page = Page(left.port)
    assert page.next() == {"event": "power", "on": False}
    assert left.ended(0.8) is None  # for as long as the window is open
    assert ask(left.port, "POST", "/api/power", Origin=f"http://127.0.0.1:{left.port}") == (200, b'{"ok": true}')
    assert page.next() == {"event": "power", "on": True}
    assert left.ended() is True
    with socket.socket() as s:  # his port is his again
        assert s.connect_ex(("127.0.0.1", left.port))


def test_it_goes_with_his_window(left):
    page = Page(left.port)
    page.next()
    page.close()
    assert left.ended() is False


def test_the_page_may_be_loaded_again(left):
    first = Page(left.port)
    first.next()
    first.close()
    time.sleep(0.1)
    status, body = ask(left.port, "GET", "/")
    assert status == 200 and b"power.js" in body and ask(left.port, "GET", "/power.js")[0] == 200
    again = Page(left.port)
    assert again.next() and left.ended(0.8) is None


def test_with_no_window_it_does_not_stay(left):
    wall = Page(left.port, "/events?wallpaper=1")  # his wallpaper has no button
    assert left.ended() is False
    wall.close()


@pytest.mark.parametrize("headers", [{"Origin": "https://example.com"}, {"Origin": "null"}, {"Host": "example.com"}, {"Origin": "http://127.0.0.1:1"}])
def test_no_web_site_can_start_him(left, headers):
    page = Page(left.port)
    for how, path in (("POST", "/api/power"), ("GET", "/events"), ("GET", "/api/info")):
        assert ask(left.port, how, path, **headers)[0] == 403
    assert not left.pressed and left.ended(0.3) is None
    page.close()


def test_it_can_do_nothing_else(left):
    page = Page(left.port)
    assert ask(left.port, "POST", "/api/ask")[0] == 404 and ask(left.port, "GET", "/api/lists")[0] == 404
    assert ask(left.port, "GET", "/../__init__.py")[0] == 404 and ask(left.port, "GET", "/../../../config.yaml")[0] == 404
    page.close()


def test_a_port_that_is_taken_ends_it():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        s.listen()
        if sys.platform != "win32":  # there two programs can have the same one
            assert Off(s.getsockname()[1]).wait() is False


# ---------- the supervisor ----------
GOODBYE = "(__import__('pathlib').Path('workspace/updates/request.json').write_text('{\"do\": \"off\", \"port\": 7}'))"


@pytest.mark.parametrize("presses, starts", [([False], 1), ([True, False], 2)])
def test_he_is_started_again_only_when_it_is_pressed(world, monkeypatch, presses, starts):  # noqa: F811
    (world.pc / "workspace/updates").mkdir()
    world.release("Shut down", version="2", once_up=GOODBYE)
    __import__("test_updates").git(world.pc, "pull", "-q")
    asked = []

    class Pressed:
        def __init__(self, port):
            asked.append(port)

        def wait(self):
            return presses.pop(0)

    monkeypatch.setattr(off, "Off", Pressed)
    code, ran = world.run(monkeypatch)
    assert code == 0 and len(ran) == starts and asked == [7] * starts and not (world.pc / "workspace/updates/request.json").exists()


def test_his_icon_presses_it(two, monkeypatch):  # noqa: F811
    monkeypatch.setattr(supervisor, "_alone", lambda root: False)
    asked = []
    monkeypatch.setattr(supervisor, "_page", lambda root: ("http://127.0.0.1:1/", {"off": True, "state": "offline"}))
    monkeypatch.setattr(supervisor, "_ask", lambda url, body=b"": asked.append(url))
    assert two.start() == 0 and two.did == [] and asked == ["http://127.0.0.1:1/api/power"]


def test_the_supervisor_sees_that_he_is_off(left, tmp_path):
    (tmp_path / "config.yaml").write_text(re.sub(r"(?m)^(  port:) \d+", rf"\1 {left.port}", (HERE / "config.yaml").read_text(encoding="utf-8")), encoding="utf-8")
    page = Page(left.port)
    url, info = supervisor._page(tmp_path)
    assert info == {"off": True, "state": "offline"}
    supervisor._ask(url + "api/power")
    assert left.ended() is True
    page.close()


@pytest.mark.parametrize("by, rests", [("1", False), ("2", False), ("3", True)])
def test_an_older_supervisor_is_not_asked_to_stay(tmp_path, by, rests):
    code = f"""import os, sys, types
os.environ[{supervisor.KEPT!r}] = {by!r}
from pathlib import Path
sys.modules["jarvis.main"] = types.SimpleNamespace(main=lambda: None)
import runpy; runpy.run_module("jarvis", run_name="__main__")
from jarvis.updates import rest
rest(7777, Path(sys.argv[1]))"""
    subprocess.run([sys.executable, "-c", code, str(tmp_path)], cwd=HERE, check=True)
    assert supervisor.read(tmp_path / "workspace/updates/request.json") == ({"do": "off", "port": 7777} if rests else {})


# ---------- the goodbye ----------
@pytest.mark.parametrize("watched", [True, False])
def test_only_a_goodbye_with_his_window_open_leaves_a_button(monkeypatch, watched):
    from types import SimpleNamespace as N
    from unittest.mock import MagicMock

    from jarvis import main as jmain
    from jarvis import updates

    asked = []
    monkeypatch.setattr(updates, "rest", asked.append)
    brain = MagicMock()
    brain.confirms.return_value = brain.stop_screen.return_value = False
    brain.cfg.raw = {}
    brain.repeats.items = brain.reminders.items = brain.later.items = []
    brain.tongues.dress = lambda text, speaker, bus: (speaker, bus)
    brain.actions.power.shutdown_set.return_value = ""
    brain.settings.hud = N(port=7777, bus=N(watched=lambda: watched))
    assert jmain.handle_command("quit", "goodbye", brain, MagicMock(), MagicMock())
    assert asked == ([7777] if watched else [])
