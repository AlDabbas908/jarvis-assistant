"""A week on one desk. JARVIS_WEEK=1 python -m pytest -qs tests/test_week_without_restart.py
runs 150 requests per day with daily measurements. The ordinary test takes one round each day.
"""
import gc
import json
import os
import statistics
import threading
import time
import urllib.request
from contextlib import ExitStack
from datetime import datetime, timedelta

import psutil
import pytest

import test_phone
import test_research
import together
from jarvis import brain, cache, convlog, main, personality, phone, recovery, services
from jarvis.hud import STATIC, WINDOWS
from jarvis.own_chrome import OwnChrome
from test_messages import CHROME

FULL = os.getenv("JARVIS_WEEK") == "1"
SUM = "What's 15 percent of 240?"
ROUNDS = 10 if FULL else 1
MORNINGS = ("What's the weather tomorrow?", "What's my last question?", "What's the date today?",
            "How many notes do I have?", "What did you just do?", "Is my phone connected?",
            "What's on my calendar tomorrow?", "What time is it?", "How many hours in a week?")
LATER = ("How's the research going?", "What's my last note?", "What can you do?", "What is my last question?",
         "How many reminders do I have?", "Are you online?", "How many notes do I have?",
         "What did you just do?", "What day is it?", "What's the date tomorrow?")


class Clock(test_research.Clock):
    """Only Jarvis's clocks jump. Timeouts on real sockets, workers and the stopwatch do not."""
    def time(self):
        return self.at.timestamp()

    monotonic = time

    def __getattr__(self, name):
        return getattr(time, name)


def set_clock(monkeypatch):
    clock = Clock()
    clock.at = datetime(2026, 12, 21, 7)
    for module in (brain, cache, main, recovery, services):
        monkeypatch.setattr(module, "time", clock)
    monkeypatch.setattr(main, "_last_request", [0.0])
    monkeypatch.setattr(main, "_last_phone", [0.0])

    class Today(datetime):
        @classmethod
        def now(cls, tz=None):
            return cls.fromtimestamp(clock.time(), tz)

    for module in (convlog, personality):
        monkeypatch.setattr(module, "datetime", Today)
    return clock


TIMERS = """
if (window !== top) Object.defineProperty(navigator, "userAgent", {value:"iPhone"});
const intervals = new Set(), timeouts = new Set();
const every = window.setInterval, once = window.setTimeout, cancel = window.clearTimeout;
window.setInterval = (...args) => { const id = every(...args); intervals.add(id); return id; };
window.setTimeout = (fn, ms, ...args) => {
  const id = once(() => { timeouts.delete(id); fn(...args); }, ms);
  timeouts.add(id); return id;
};
window.clearInterval = window.clearTimeout = id => { intervals.delete(id); timeouts.delete(id); cancel(id); };
"""


def pages(stack, folder, hud):
    chrome = OwnChrome(folder, chrome=CHROME, flags=["--no-sandbox", "--disable-background-networking", "--disable-webgl"])
    page = stack.enter_context(chrome.page())
    page.call("Page.enable")
    page.call("Page.addScriptToEvaluateOnNewDocument", source=TIMERS)
    page.call("Emulation.setEmulatedMedia", features=[{"name": "prefers-reduced-motion", "value": "reduce"}])
    page.go(hud.url)
    # Render the phone's own scripts in a second document. Only the test client below
    # has the pairing key and supplies the lines returned by the authenticated server.
    html = (STATIC / phone.PAGES["/"]).read_text(encoding="utf-8")
    for path, file in phone.PAGES.items():
        html = html.replace(f'"{path}"', f'"/{file}"')
    page.eval(f"""new Promise(resolve => {{
        const frame = document.createElement("iframe");
        frame.hidden = true; frame.onload = () => {{ window.mobile = frame.contentWindow; resolve(true); }};
        frame.srcdoc = {json.dumps(html)}; document.body.append(frame);
    }})""")
    assert page.eval("typeof mobile.add === 'function'")
    for _ in range(100):
        if hud.bus.watched():
            break
        time.sleep(0.05)
    assert hud.bus.watched()
    page.eval("""mobile.eval(`follow.on = true; look = async () => {};
        call = async () => new Response("{}"); outbox.open = async () => {};`)""")
    return page


def typed(hud, page, text):
    if page:
        page.eval(f'$("ask-input").value = {json.dumps(text)}; $("ask").requestSubmit()')
    else:
        request = urllib.request.Request(hud.url + "api/ask", json.dumps({"text": text}).encode(), {"Content-Type": "application/json"})
        with urllib.request.urlopen(request, timeout=5) as reply:
            assert json.load(reply)["ok"]
    assert hud.requests.get(timeout=5) == text


def sample(folder, b, page, times):
    if page:
        page.call("HeapProfiler.collectGarbage")
        js = page.eval("""({typed:asked.length, lines:mobile.eval('shownLines.size'),
                intervals:intervals.size, timeouts:timeouts.size, mobileTimers:mobile.eval('intervals.size + timeouts.size')})""")
        js["heap"] = page.call("Runtime.getHeapUsage")["usedSize"]
    else:
        js = {}
    gc.collect()
    p = psutil.Process()
    files = {str(f.relative_to(folder)): f.stat().st_size for f in folder.rglob("*") if f.is_file()}
    connections = getattr(p, "net_connections", None) or p.connections
    return dict(rss=p.memory_info().rss, threads=p.num_threads(), open=len(p.open_files()),
                sockets=len(connections()), children=len(p.children(recursive=True)),
                timers=len(b.stage._timers), turns=len(b.deeds._turns), deeds=len(b.deeds.items), cache=len(b.cache._items), disk=sum(files.values()),
                ms=round(statistics.median(times) * 1000, 3), **js), files


def check_growth(results):
    # Allow a poll in flight, a typewriter tick and some allocator / scheduler noise.
    first = results[0]
    for row in results:
        for name in ("threads", "open", "sockets", "children"):
            assert row[name] <= first[name] + 2, results
        assert row["rss"] <= first["rss"] + 32 * 1024**2, results
        assert row["turns"] <= 2 and row["timers"] == 0, row
        if "heap" in row:
            assert row["typed"] <= 60 and row["lines"] <= 80, row
            assert row["mobileTimers"] == first["mobileTimers"], row
            assert row["intervals"] <= first["intervals"] + 1 and row["timeouts"] <= first["timeouts"] + 3, row
    times = [r["ms"] for r in results]
    assert statistics.median(times[-3:]) < max(250, 5 * statistics.median(times[:3])), times


@pytest.mark.parametrize("only", ["chatgpt", "claude"])
def test_week(tmp_path, monkeypatch, only):
    clock = set_clock(monkeypatch)
    start = clock()
    folder = tmp_path / "desk"
    folder.mkdir()
    b, hud, speaker = together.week_desk(folder, monkeypatch, clock, only)
    with ExitStack() as stack:
        stack.callback(b.subtitles.close)
        stack.callback(b.phone.close)
        stack.callback(b.research.close)
        stack.callback(hud.stop)
        stack.callback(b.stage.hide)
        hud.start(open_window=False)
        key = test_phone.connected(b.phone)
        page = pages(stack, tmp_path / "browser", hud) if CHROME else None

        def mobile(method, path, body=None):
            status, data, _ = test_phone.ask(b.phone, method, "/api/" + path, body, X_Voice="off", **key)
            assert status == 200
            return data

        def ask(text, source="typed"):
            if source == "typed":
                typed(hud, page, text)
            entry = main.respond(b, speaker, text, hud.bus, source=source)
            assert "error" not in entry and entry.get("reply"), entry
            return entry

        results = []
        for day in range(7):
            morning = start + timedelta(days=day)
            times = []
            clock.at = morning
            for turn in range(ROUNDS):
                if turn:
                    clock.at += timedelta(minutes=47)
                if page:
                    page.eval(f"Date.now = () => {int(clock.time() * 1000)}; mobile.Date.now = Date.now")
                    if turn == 0:  # the same Safari tab pairs again
                        page.eval("""mobile.eval('pairing(); kept.key = "stand-in"; open()')""")
                mobile("GET", "near?after=0")
                notes = f"Pack the blue folder {day + 1}"
                if turn == 0:
                    ask("Note this down: " + notes)
                    ask("Look into padel rackets under 100 dinars")
                else:
                    ask(MORNINGS[turn - 1])
                    ask(f"What's {day * 10 + turn} plus 12?", "voice")
                ask("Set a timer for one minute")
                test_research.settle(b.research)
                assert b.research.jobs[-1]["state"] == "done"
                clock.at += timedelta(hours=2) if day in (1, 5) and turn == 0 else timedelta(minutes=2)
                due = b.reminders.take_due()
                assert len(due) == 1 and not b.reminders.take_due()
                if turn == 0 and day == 3:
                    monkeypatch.setattr("jarvis.online.reachable", lambda: False)
                    assert "down" in ask("Are you online?")["reply"]
                else:
                    ask("What time is it?", "voice")
                lines = test_phone.lines(mobile("POST", "say", {"text": SUM}))
                assert "36" in test_phone.words(lines)[0] and lines[-1] == {"done": True}
                if turn == 0 and day == 3:
                    assert b.services.offline_since
                    monkeypatch.setattr("jarvis.online.reachable", lambda: True)
                    for _ in range(3):
                        clock.at += timedelta(seconds=5)
                        b.recovery.poll(lambda text: None, lambda: False, threading.Event())
                    assert not b.services.offline_since
                for text in ("Open Calculator", "What's the weather?", "Read my notes", "Show the log", "Hide the log",
                             "What's on my calendar today?", LATER[turn], "How many minutes in two hours?",
                             f"Explain how mist forms in valley {day * 10 + turn}"):
                    clock.at += timedelta(minutes=4)
                    ask(text)
                before = time.perf_counter()
                entry = ask(SUM, "voice")
                times.append(time.perf_counter() - before)
                assert "36" in entry["reply"]
                state = json.loads(mobile("GET", "state"))
                if page:
                    page.eval(f'{json.dumps(state["said"])}.forEach(mobile.add)')
                mobile("POST", "away")
                assert not b.phone.is_open(b.phone.phones[0]["key"])
            clock.at = morning + timedelta(hours=16)
            b.stage.hide()
            assert {n.text for n in b.my_notes.notes()} == {f"Pack the blue folder {n + 1}" for n in range(day + 1)}
            assert len(list(b.research.folder.glob("*.html"))) == day + 1
            log = (folder / "logs" / f"jarvis-{clock().date()}.jsonl").read_text(encoding="utf-8")
            assert sum(json.loads(line)["event"] == "exchange" for line in log.splitlines()) == 15 * ROUNDS
            assert test_research.FOUND["answer"] not in log
            assert len(hud.bus.log) <= 40 and len(b.phone.said) <= 40
            assert not b.phone._waiting and not b.research._stops
            saved = json.loads(b.cache.path.read_text(encoding="utf-8"))
            assert saved and max(v["at"] for v in saved.values()) - min(v["at"] for v in saved.values()) < b.cache.ttl
            row, files = sample(folder, b, page, times)
            results.append(row)
            print(only, day + 1, json.dumps(row), flush=True)
            if FULL:
                print(json.dumps(files))
    assert hud.server.fileno() == -1 and hud.url not in WINDOWS
    for _ in range(100):
        if not b.phone._kept_up and not hud.bus.watched():
            break
        time.sleep(0.02)
    assert not b.phone._kept_up and not hud.bus.watched()
    check_growth(results)
