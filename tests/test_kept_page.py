"""WhatsApp's page staying open between requests: quicker, with no chat left open, and out of the way of everything else."""
import threading
import time

import pytest

from jarvis import own_chrome
from jarvis.whatsapp import LEFT, NotLinked
from test_messages import CHROME, FakeWhatsApp, browser, fits, make, say, site  # noqa: F401

pytestmark = pytest.mark.skipif(not CHROME, reason="needs Chrome")


@pytest.fixture
def opened(tmp_path, site, monkeypatch):  # noqa: F811
    """opened(page) -> a WhatsApp on that page of the stand-in site; starts: each time Chrome was started; loads: each page loaded."""
    made, starts, loads = [], [], []
    start, go = own_chrome.OwnChrome._start, own_chrome.Page.go
    monkeypatch.setattr(own_chrome.OwnChrome, "_start", lambda self, *a: (starts.append(a), start(self, *a))[1])
    monkeypatch.setattr(own_chrome.Page, "go", lambda self, url: (loads.append(url), go(self, url))[1])

    def open_(page="list", **more):
        made.append(browser(tmp_path, f"{site[0]}/{page}", **more))
        return made[-1]
    open_.starts, open_.loads, open_.sent = starts, loads, site[1]
    yield open_
    for w in made:
        w.chrome.let_go()


def left(w):
    return w.chrome._kept.page.eval(LEFT)


def test_found_then_sent_without_loading_it_again(opened):
    w = opened()
    assert w.find(["Abbas Khalil"], fits) == (0, ["Abbas Khalil"])
    assert left(w)["query"] == ""
    assert w.send_to("Abbas Khalil", "On my way") == "delivered"
    assert w.send_to("Omar Daoud", "You too?") == "delivered"
    assert [(n, t.strip()) for n, t in opened.sent] == [("Abbas Khalil", "On my way"), ("Omar Daoud", "You too?")]
    assert len(opened.starts) == len(opened.loads) == 1


def test_no_chat_is_left_open(opened):
    w = opened("news")
    _, found, _ = w.look(["Abbas"], fits)
    assert w.read(found[0], lambda ids: True)
    assert not left(w)["chat"] and not left(w)["query"] and len(opened.loads) == 1
    assert len(w.unread()) == 4  # the whole list again, not what was searched for


def test_a_click_that_is_lost_is_made_again(opened, monkeypatch):
    """The list can move just as he clicks, and then nothing opens."""
    from jarvis.own_chrome import Page

    w, call, clicks = opened(), Page.call, []

    def lossy(self, method, *args, **kw):
        if method == "Input.dispatchMouseEvent" and kw.get("type") in ("mousePressed", "mouseReleased"):
            clicks.append(kw["type"])
            if len(clicks) <= 2:
                return {}
        return call(self, method, *args, **kw)

    monkeypatch.setattr(Page, "call", lossy)
    assert w.send_to("Abbas Khalil", "On my way") == "delivered"
    assert len(clicks) >= 4 and [(n, t.strip()) for n, t in opened.sent] == [("Abbas Khalil", "On my way")]


def test_a_chat_that_does_not_close_is_left_by_loading_again(opened):
    w = opened("stuck")
    assert w.send_to("Abbas Khalil", "On my way") == "delivered"
    assert len(opened.loads) == 2 and not left(w)["chat"]


def test_sent_is_still_said_when_the_page_breaks_afterwards(opened, monkeypatch):
    w = opened()
    key = w._key
    monkeypatch.setattr(w, "_key", lambda page, name, *a, **k: page.ws.close() if name == "Escape" else key(page, name, *a, **k))
    assert w.send_to("Abbas Khalil", "On my way") == "delivered"
    assert w.chrome._kept is None


def test_loaded_ahead(opened):
    w = opened()
    w.get_ready(); w.get_ready()
    assert w.find(["Abbas Khalil"], fits)[1] == ["Abbas Khalil"]
    assert len(opened.starts) == len(opened.loads) == 1 and not opened.sent


def test_loading_ahead_leaves_a_sign_in_window_alone(opened):
    w = opened()
    window = w.chrome._window = type("Window", (), {"poll": lambda self: None})()
    w.get_ready()
    assert w._readying.acquire(timeout=10) and not opened.starts and w.chrome._window is window
    w.chrome._window = None


def test_not_kept_when_it_went_wrong(opened):
    w = opened("unlinked")
    with pytest.raises(NotLinked):
        w.find(["Abbas"], fits)
    assert w.chrome._kept is None


def test_it_closes_by_itself_and_for_others(opened, monkeypatch):
    w = opened()
    monkeypatch.setattr(own_chrome, "KEEP_SECONDS", 0.5)
    w.find(["Abbas"], fits)
    p = w.chrome._kept.process
    assert p.wait(10) is not None
    monkeypatch.setattr(own_chrome, "KEEP_SECONDS", 60)
    w.find(["Abbas"], fits)
    p = w.chrome._kept.process
    with w.chrome.page() as page:  # Toddle, say
        assert not page.kept and p.poll() is not None
    assert w.chrome._kept is None and len(opened.starts) == 3


@pytest.mark.parametrize("gone", ["killed", "too old", "offline"])
def test_one_that_is_no_use_any_more_is_replaced(opened, monkeypatch, gone):
    w = opened()
    w.find(["Abbas"], fits)
    kept = w.chrome._kept
    if gone == "killed":
        kept.process.kill(); kept.process.wait()
    elif gone == "too old":  # the PC slept
        kept.until = time.time() - 1
    else:
        kept.page.eval("Object.defineProperty(navigator, 'onLine', {get: () => false}), 0")
    assert w.find(["Abbas Khalil"], fits)[1] == ["Abbas Khalil"] and len(opened.starts) == 2


def test_whoever_is_watching_hands_it_over(opened):
    w, seen, stop = opened("news"), [], threading.Event()
    t = threading.Thread(target=w.watch, args=(seen.append, stop.is_set)); t.start()
    until = time.time() + 20
    while not seen and time.time() < until:
        time.sleep(0.05)
    assert len(w.unread()) == 4 and len(opened.starts) == len(opened.loads) == 1
    t.join(5)
    stop.set()
    w.watch(seen.append, stop.is_set)
    assert w.chrome._kept is None and len(opened.starts) == 1  # told to stop, as for a game: closed


def test_it_loads_while_he_decides(tmp_path):
    wa = FakeWhatsApp()
    say(make(tmp_path, whatsapp=wa, known='- Abbas: whatsapp "Abbas"\n'), "whatsapp", "Abbas")
    assert wa.readied == 1 and not wa.sent


def test_nothing_hidden_is_left_running_when_jarvis_closes(opened, monkeypatch):
    w = opened()
    w.find(["Abbas"], fits)
    p = w.chrome._kept.process
    monkeypatch.setattr(own_chrome, "_made", {"his": w.chrome})
    own_chrome.let_go()
    assert p.poll() is not None
