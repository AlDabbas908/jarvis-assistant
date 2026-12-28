import json
import os
import re
import threading
import shutil
import subprocess
import time
import urllib.error
from datetime import datetime, timedelta
import urllib.request
from pathlib import Path

import pytest

from jarvis.brain import Brain
from jarvis.config import load_config
from jarvis.hud import EventBus, Hud, HudSpeaker
from jarvis.model_names import job, model_name
from jarvis.own_chrome import OwnChrome
from jarvis.weather import parse_forecast, spoken_summary

from test_messages import CHROME

CFG = load_config()

FORECAST = {
    "current_units": {"temperature_2m": "°C"},
    "current": {"temperature_2m": 14.2, "apparent_temperature": 12.6, "relative_humidity_2m": 48,
                "weather_code": 2, "wind_speed_10m": 11.0, "is_day": 1},
    "daily": {"time": ["2026-12-21", "2026-12-22"], "weather_code": [61, 0],
              "temperature_2m_max": [15.6, 16.1], "temperature_2m_min": [7.9, 6.0],
              "precipitation_probability_max": [70, 5]},
}


def test_parse_forecast_and_summary():
    w = parse_forecast(FORECAST, {"name": "Amman", "country": "Jordan", "lat": 0, "lon": 0})
    assert w["text"] == "Partly cloudy" and w["icon"] == "partly"
    assert [d["icon"] for d in w["days"]] == ["rain", "clear"]
    s = spoken_summary(w)
    assert "Amman" in s and "14 degrees" in s and "70 percent" in s


def test_brain_adds_live_context_to_prompt():
    brain = Brain(CFG, ask=lambda *a, **k: "ok", context=lambda: "It is sunny in Amman.")
    assert "It is sunny in Amman." in brain.build_prompt("weather?")


def _speaker(bus, interrupted=False):
    said = []

    class Inner:
        last_interrupted = interrupted

        def say(self, text):
            said.append((text, bus.state, bus.voice, bus.mic["mode"]))
    return Inner(), said


def test_filler_while_thinking_keeps_thinking_state_and_shows_voice():
    bus = EventBus()
    inner, said = _speaker(bus)
    sp = HudSpeaker(inner, bus)
    sp.barge_armed = True
    bus.publish("state", state="thinking")
    bus.publish("mic", mode="off", why="heard you")
    sp.say("One moment, sir.")
    assert said == [("One moment, sir.", "thinking", True, "interrupt")]
    assert bus.state == "thinking" and not bus.voice and bus.mic["mode"] == "off"


def test_reply_shows_speaking_then_restores():
    bus = EventBus()
    inner, said = _speaker(bus)
    sp = HudSpeaker(inner, bus)
    bus.publish("state", state="idle")
    bus.publish("mic", mode="wake")
    sp.say("Hello.")
    assert said == [("Hello.", "speaking", True, "wake")]  # no barge-in: mic unchanged
    assert bus.state == "idle"


def test_interrupted_speech_leaves_listening_state_alone():
    bus = EventBus()
    inner, _ = _speaker(bus, interrupted=True)
    sp = HudSpeaker(inner, bus)
    sp.barge_armed = True
    bus.publish("state", state="idle")
    sp.inner.say = lambda text: (bus.publish("state", state="listening"), bus.publish("mic", mode="open"))
    sp.say("A long answer...")
    assert bus.state == "listening" and bus.mic["mode"] == "open"


def test_hud_server_serves_page_info_and_takes_typed_requests():
    hud = Hud(CFG, weather=None, port=0)
    url = hud.start(open_window=False)
    try:
        page = urllib.request.urlopen(url).read().decode()
        assert "<canvas id=\"holo\"" in page and "holo.js" in page
        info = json.loads(urllib.request.urlopen(url + "api/info").read())
        assert {r["name"] for r in info["routes"]} == set(CFG.routes)
        assert all(r["title"] and r["by"] and r["how"] and "_" not in r["title"] for r in info["routes"])
        assert "error" in json.loads(urllib.request.urlopen(url + "api/weather").read())

        req = urllib.request.Request(url + "api/ask", data=json.dumps({"text": "hello"}).encode(),
                                     headers={"Content-Type": "application/json"}, method="POST")
        assert json.loads(urllib.request.urlopen(req).read())["ok"]
        assert hud.requests.get(timeout=2) == "hello"

        # Pages on other sites can't send requests to Jarvis.
        req.add_header("Origin", "https://evil.example")
        try:
            urllib.request.urlopen(req)
            assert False, "cross-site request was accepted"
        except urllib.error.HTTPError as e:
            assert e.code == 403

        # Path traversal stays inside the static folder.
        try:
            urllib.request.urlopen(url + "../__init__.py")
        except urllib.error.HTTPError as e:
            assert e.code == 404
    finally:
        hud.stop()


@pytest.mark.parametrize("model,said", [("claude-opus", "Claude Opus"), ("claude-sonnet-5-6", "Claude Sonnet 5.6"), ("gpt-6.2-sol", "GPT-6.2 Sol"), ("my-own", "my-own"),
                                        ("claude-opus-5-20260101", "Claude Opus 5")])
def test_models_have_names_people_use(model, said):
    assert model_name(model) == said


def test_the_models_panel_cuts_nothing_off():
    """Every line used to stop after 80 letters, in the middle of a word."""
    from jarvis.config import Route

    long = "Anything about the garden, the plants in it, when each was watered last and what the soil was like. More for the router."
    assert job(Route("garden_help", long, "gpt-6-luna", "low")) == {"title": "Garden help", "about": long.partition(".")[0], "by": "GPT-6 Luna", "how": "Answers quickly"}
    panel = (Path(__file__).parent.parent / "jarvis/hud/static/panels.js").read_text(encoding="utf-8")
    assert "slice(" not in panel[panel.index("  models() {"):panel.index("  log() {")]


def test_events_stream_delivers_published_events():
    hud = Hud(CFG, weather=None, port=0)
    url = hud.start(open_window=False)
    try:
        stream = urllib.request.urlopen(url + "events", timeout=5)
        for _ in range(50):  # wait for the stream to subscribe
            if hud.bus._clients:
                break
            time.sleep(0.05)
        hud.bus.publish("route", route="coding", model="gpt-6.2-sol", effort="medium", reason="x")
        assert stream.readline().startswith(b"retry: ") and not stream.readline().strip()  # how soon to look for him again
        line = stream.readline().decode()
        assert line.startswith("data: ") and json.loads(line[6:])["route"] == "coding"
        stream.close()
    finally:
        hud.stop()


def test_weather_failure_is_not_retried_on_every_request(monkeypatch):
    import jarvis.weather as wx
    calls = []

    def boom(city):
        calls.append(city)
        raise OSError("offline")
    monkeypatch.setattr(wx, "locate", boom)
    svc = wx.WeatherService("Nowhere")
    assert svc.latest() is None and svc.latest() is None
    assert len(calls) == 1 and "offline" in svc.error


def test_ip_location_falls_back_to_second_service(monkeypatch):
    import jarvis.weather as wx

    def fake(url, params=None, timeout=8):
        if "ipinfo" in url:
            raise OSError("403")
        return {"city": "Amman", "country_name": "Jordan", "latitude": 31.9, "longitude": 35.9}
    monkeypatch.setattr(wx, "_get_json", fake)
    assert wx.locate("")["name"] == "Amman"


def test_final_answer_after_thinking_is_shown_as_speaking():
    from types import SimpleNamespace
    from jarvis.main import _deliver
    bus = EventBus()
    inner, said = _speaker(bus)
    sp = HudSpeaker(inner, bus)
    bus.publish("state", state="thinking")
    reply = SimpleNamespace(text="It's 21 degrees.", spoken="It's 21 degrees.", model="gpt-6.3-astra")
    _deliver(reply, "chat", time.time(), sp, bus)
    assert said[0][:2] == ("It's 21 degrees.", "speaking")
    assert bus.state == "idle"


@pytest.mark.parametrize("headers,ok", [
    ({}, True), ({"Origin": "http://127.0.0.1:{port}"}, True), ({"Origin": "http://localhost:{port}"}, True),
    ({"Origin": "http://127.0.0.1.evil.example"}, False), ({"Origin": "http://127.0.0.1:{port}.evil.example"}, False),
    ({"Origin": "null"}, False), ({"Host": "evil.example:{port}"}, False),
])
def test_only_this_pcs_own_page_can_talk_to_jarvis(headers, ok):
    hud = Hud(CFG, port=0)
    hud.start(open_window=False)
    try:
        for path, body in (("/api/info", None), ("/api/status", None), ("/api/ask", b'{"text": "hi"}')):
            req = urllib.request.Request(f"http://127.0.0.1:{hud.port}{path}", data=body)
            for k, v in headers.items():
                req.add_header(k, v.replace("{port}", str(hud.port)))
            try:
                code = urllib.request.urlopen(req, timeout=5).status
            except urllib.error.HTTPError as e:
                code = e.code
            assert code == (200 if ok else 403)
    finally:
        hud.stop()


def _post(hud, path, body, **headers):
    req = urllib.request.Request(f"http://127.0.0.1:{hud.port}{path}", data=json.dumps(body).encode(), headers=headers)
    try:
        return urllib.request.urlopen(req, timeout=5).status
    except urllib.error.HTTPError as e:
        return e.code


def test_mute_buttons_switch_voice_and_microphone_separately():
    hud = Hud(CFG, port=0)
    hud.start(open_window=False)
    try:
        info = lambda: json.loads(urllib.request.urlopen(f"http://127.0.0.1:{hud.port}/api/info").read())
        assert info()["muted"] == {"voice": False, "mic": False}
        page = hud.bus.subscribe()
        assert _post(hud, "/api/mute", {"what": "voice", "on": True}) == 200
        assert info()["muted"] == {"voice": True, "mic": False}  # a page opened later is right too
        sent = page.get(timeout=2)
        assert sent["event"] == "mute" and sent["voice"] is True and sent["mic"] is False
        assert _post(hud, "/api/mute", {"what": "mic", "on": True}) == 200
        assert _post(hud, "/api/mute", {"what": "voice", "on": False}) == 200
        assert hud.bus.muted == {"voice": False, "mic": True}
        for bad in ({"what": "pc", "on": True}, {"what": "mic"}, {"what": "mic", "on": "no"}, {"what": ["mic"], "on": True}):
            assert _post(hud, "/api/mute", bad) == 400
        assert _post(hud, "/api/mute", {"what": "mic", "on": False}, Origin="https://evil.example") == 403
        assert hud.bus.muted["mic"]
    finally:
        hud.stop()


def test_status_says_what_jarvis_is_doing_but_nothing_that_was_said():
    hud = Hud(CFG, port=0)
    hud.start(open_window=False)
    try:
        hud.bus.publish("heard", text="email the secret plan", source="voice")
        hud.bus.publish("mic", mode="open", why="request")
        hud.bus.publish("state", state="speaking", text="The secret plan is sent.")
        hud.bus.publish("voice", on=True, text="The secret plan is sent.")
        raw = urllib.request.urlopen(f"http://127.0.0.1:{hud.port}/api/status", timeout=5).read().decode()
        assert json.loads(raw) == {"app": "jarvis", "name": "Jarvis", "state": "speaking", "mic": "open",
                                   "speaking": True, "muted": {"voice": False, "mic": False}}
        assert "secret" not in raw
    finally:
        hud.stop()


def test_the_voice_button_mutes_the_real_speaker():
    bus = EventBus()
    inner, _ = _speaker(bus)
    HudSpeaker(inner, bus)
    assert not inner.muted()
    bus.mute("voice", True)
    assert inner.muted()


class _Diary:
    def __init__(self, events):
        self.found, self.reads = events, 0

    def events(self, start, end, launch=True):
        assert not launch and end - start == timedelta(days=1)
        self.reads += 1
        return self.found


def _home(events):
    from types import SimpleNamespace as NS

    from jarvis.usage import Meter

    hud, diary = Hud(CFG), _Diary(events)
    pipes = [NS(name="Mail", triggers=["email {person}"], steps=[1], runs=9, last_used=1),
             NS(name="School", triggers=["open {x}", "school time"], steps=[1, 2], runs=2, last_used=1)]
    services = NS(meters={"ChatGPT": [Meter("session", 34.4)], "Claude": []},
                  claude=NS(meters={"a": Meter("weekly_all", 21), "b": Meter("weekly", 90, model="Opus")}))
    hud.brain = NS(actions=NS(outlook=diary), pipelines=NS(active=lambda: pipes), services=services)
    return hud, diary


def _wait(check):
    end = time.time() + 3
    while not check() and time.time() < end:
        time.sleep(0.01)
    assert check()


def test_home_screen_shows_the_day_routines_and_plan_usage():
    hud, diary = _home([{"id": "1", "subject": "Chemistry", "start": datetime(2026, 12, 22, 8), "end": datetime(2026, 12, 22, 9),
                          "location": "Lab 2", "all_day": False}])
    hud.lists()  # never waits for Outlook
    _wait(lambda: hud.lists()["events"] ==
          [{"start": "2026-12-22T08:00:00", "end": "2026-12-22T09:00:00", "all_day": False, "title": "Chemistry", "where": "Lab 2"}])
    assert diary.reads == 1
    hud.stage.calendar_changed.set()
    hud.lists()
    _wait(lambda: diary.reads == 2)
    got = hud.lists()
    assert [(p["name"], p["run"]) for p in got["pipelines"]] == [("Mail", ""), ("School", "school time")]
    assert [(u["service"], u["period"], u["used"]) for u in got["usage"]] == \
        [("ChatGPT", "this session", 34), ("Claude", "this week", 21)]


def test_home_screen_does_without_outlook():
    hud, diary = _home(None)
    hud.lists()
    _wait(lambda: diary.reads == 1)
    assert hud.lists()["events"] is None
    hud.home = False
    hud._events_at = 0
    assert hud.lists()["events"] is None and diary.reads == 1


def test_core_click_and_cards_over_http():
    hud = Hud(CFG, port=0)
    url = hud.start(open_window=False)

    def post(path, data):
        req = urllib.request.Request(url + path, json.dumps(data).encode(), {"Content-Type": "application/json"})
        return json.load(urllib.request.urlopen(req))
    try:
        assert post("api/talk", {}) == {"ok": False} and not hud.bus.call.is_set()  # no wake word mode
        hud.can_call = True
        hud.bus.mute("mic", True)
        assert post("api/talk", {}) == {"ok": False}
        hud.bus.mute("mic", False)
        assert post("api/talk", {}) == {"ok": True} and hud.bus.call.is_set()
        assert post("api/talk", {"on": False}) == {"ok": False} and not hud.bus.enough.is_set()  # he isn't listening
        hud.bus.publish("state", state="listening")
        assert post("api/talk", {"on": False}) == {"ok": True} and hud.bus.enough.is_set() and not hud.bus.call.is_set()
        hud.stage.put_up("List", "- [ ] socks")
        assert post("api/card", {"do": "tick", "n": 0}) == {"ok": True} and hud.stage.card["text"] == "- [x] socks"
        assert post("api/card", {"do": "turn", "n": -1}) == {"ok": False}
        with pytest.raises(urllib.error.HTTPError):
            post("api/card", {"do": "tick", "n": "0"})
    finally:
        hud.stop()


def test_voice_loudness_reaches_the_hud():
    import numpy as np

    from jarvis.voice_out import StreamingSpeaker

    bus, sp = EventBus(), StreamingSpeaker()
    q = bus.subscribe()
    HudSpeaker(sp, bus)
    sp._note_level(np.full((10, 1), 0.2, dtype=np.float32))
    assert (e := q.get_nowait())["event"] == "voice_level" and e["value"] == 0.2 and sp.out_level() > 0.19


def test_shutting_down_plays_his_end_but_updating_does_not():
    from types import SimpleNamespace as NS
    from jarvis import main
    from jarvis.interpreter import Tongues

    sent, said = [], []
    bus = NS(publish=lambda event, **kw: sent.append((event, kw)))
    brain = NS(cfg=CFG, log=NS(write=lambda *a, **kw: None), confirms=lambda t: False, stop_screen=lambda: False,
               reminders=None, actions=None, tongues=Tongues([]))
    assert main.handle_command("quit", "goodbye", brain, NS(say=said.append), bus)
    assert sent[-1] == ("state", {"state": "offline", "goodbye": True})  # only once he has finished speaking
    assert ("partial", {"text": said[0]}) in sent

    updates = NS(job={"do": "update"}, leave=lambda: None)
    main._shutdown.clear()
    main._change_version(NS(actions=NS(updates=updates), log=brain.log), bus)
    main._shutdown.clear()
    assert sent[-1] == ("state", {"state": "offline"})


def test_his_entrance_is_played_once_each_time_he_starts(monkeypatch):
    from jarvis import hud as jhud

    def post(url):
        req = urllib.request.Request(url + "api/entrance", data=b"{}", headers={"Content-Type": "application/json"}, method="POST")
        return json.loads(urllib.request.urlopen(req).read())["ok"]

    def due(url):
        return json.loads(urllib.request.urlopen(url + "api/info").read())["entrance"]
    monkeypatch.setattr(jhud, "hud_there", lambda: False)
    hud = Hud(CFG, port=0)
    url = hud.start(open_window=False)
    try:
        assert due(url) and hud.bus.entrance
        assert post(url) and not post(url) and not due(url)  # a second window, or the page loaded again
        hud._entrance = time.time() - 1
        assert not due(url) and not post(url)  # opened long after he was started
    finally:
        hud.stop()
    off = load_config()
    off.raw["hud"] = {**off.raw["hud"], "entrance": False}
    for cfg, returning in ((CFG, True), (off, False)):  # back from an update, or switched off
        hud = Hud(cfg, port=0)
        url = hud.start(open_window=False, returning=returning)
        try:
            assert not due(url) and not post(url) and not hud.bus.entrance
        finally:
            hud.stop()


def test_a_window_left_open_with_his_wreck_is_used_again(monkeypatch):
    from jarvis import hud as jhud

    opened, waited = [], []
    monkeypatch.setattr(jhud, "open_app_window", opened.append)
    monkeypatch.setattr(Hud, "_open_unless_back", lambda self, url: waited.append(url))
    for there in (True, False):
        monkeypatch.setattr(jhud, "hud_there", lambda: there)
        hud = Hud(CFG, port=0)
        hud.start()
        hud.stop()
        time.sleep(0.05)
        assert (len(waited), len(opened)) == ((1, 0) if there else (1, 1))


def test_he_can_be_seen_on_a_mac():
    """macOS shows nothing of a canvas whose colours have no alpha, so there every light he is made of gets some."""
    static = Path(__file__).parent.parent / "jarvis/hud/static"
    assert "solid: MAC," in (static / "core.js").read_text(encoding="utf-8")
    for file in ("holo.js", "ultron.js", "friday.js", "figure.js"):
        lights = [x for x in (static / file).read_text(encoding="utf-8").splitlines() if x.strip().startswith("colour = vec4(")]
        assert lights and all("solid * max(" in x for x in lights)


def test_the_weathers_labels_leave_the_whiteboard_alone():
    """Both call their parts .mark. The weather's rules once moved the whole drawing off its card."""
    css = (Path(__file__).parent.parent / "jarvis/hud/static/hud.css").read_text(encoding="utf-8")
    assert re.search(r"\.curve \.mark\b", css) and not re.search(r"(?m)(?:^|[},]\s*)\.mark\b", css)


@pytest.mark.parametrize("path", ["/", "/api/info", "/api/nothing"])
def test_no_other_site_can_put_his_display_in_a_frame(path):
    hud = Hud(CFG, port=0)
    url = hud.start(open_window=False)
    try:
        try:
            got = urllib.request.urlopen(url.rstrip("/") + path, timeout=5)
        except urllib.error.HTTPError as e:
            got = e
        assert got.headers["X-Frame-Options"] == "SAMEORIGIN"
        assert "frame-ancestors 'self'" in ", ".join(got.headers.get_all("Content-Security-Policy"))
    finally:
        hud.stop()


def _slow_voice():
    from jarvis.voice_out import PLAYING
    from test_voice import ToneSpeaker

    class Slow(ToneSpeaker):
        def _play(self, q, left, began=None):
            with PLAYING:
                while not self._stop.is_set() and (item := q.get()) is not None:
                    self.said.append(item[0])
                    self._stop.wait(0.4)
    inner = Slow()
    inner.said = []
    return inner


def test_a_reminder_stopped_by_typing_does_not_leave_him_speaking():
    """What he says and sends by himself waits while his state is "speaking", so it would have waited until the next request."""
    from jarvis.main import _hush

    bus, inner = EventBus(), _slow_voice()
    sp = HudSpeaker(inner, bus)
    sp.barge_armed = True
    bus.publish("state", state="standby")
    bus.publish("mic", mode="wake")
    t = threading.Thread(target=sp.say, args=("Your pasta is ready.",))
    t.start()
    while not inner.said:
        time.sleep(0.01)
    assert bus.state == "speaking"
    _hush(sp)
    t.join(2)
    assert bus.state == "standby" and bus.mic["mode"] == "wake"


def test_two_things_said_at_once_come_one_after_the_other():
    """The end of the first used to switch off "he is talking" for the second, which he then heard and took for the user."""
    bus, inner = EventBus(), _slow_voice()
    sp, during = HudSpeaker(inner, bus), []
    first = threading.Thread(target=sp.say, args=("Yes, sir?",))
    second = threading.Thread(target=sp.say, args=("Your pasta is ready.",))
    first.start()
    while not inner.said:
        time.sleep(0.01)
    second.start()
    first.join(2)
    while len(inner.said) < 2:
        time.sleep(0.01)
    during.append((bus.voice, inner.speaking.is_set(), bus.state))
    second.join(2)
    assert during == [(True, True, "speaking")] and not bus.voice and bus.state == "idle"


@pytest.mark.skipif(not CHROME, reason="needs Chrome")
def test_a_long_link_stays_inside_its_card(tmp_path):
    """The end of an email that is waiting for its yes was outside the card."""
    pytest.importorskip("websocket")
    link = "https://example.org/" + "apagewithalongaddress" * 12
    hud = Hud(CFG, port=0)
    url = hud.start(open_window=False)
    try:
        hud.stage.put_up("Email to Sam", f"See {link}", kind="email", to="sam@example.org", subject=link)
        with OwnChrome(tmp_path / "b", chrome=CHROME, flags=["--no-sandbox"]).page() as page:
            page.go(url)
            body = "document.querySelector('[data-panel=card] .body')"
            for _ in range(50):
                if page.eval(f"!!{body}"):
                    break
                time.sleep(0.1)
            assert page.eval(f"{body}.scrollWidth <= {body}.clientWidth")
    finally:
        hud.stop()


@pytest.mark.skipif(not shutil.which("node"), reason="needs node")
@pytest.mark.parametrize("days,dated", [(3, False), (21, True)])
def test_a_reminder_weeks_away_shows_its_date(days, dated):
    """ "Thu 09:00" is this Thursday to whoever reads it."""
    due = datetime.now().replace(hour=9, minute=0, second=0, microsecond=0) + timedelta(days=days)
    code = "const vm = require('vm'), fs = require('fs'); vm.runInThisContext(fs.readFileSync(process.argv[1], 'utf8') + ';globalThis.left = left'); console.log(left(process.argv[2]))"
    static = Path(__file__).parent.parent / "jarvis/hud/static"
    said = subprocess.run(["node", "-e", code, str(static / "panels.js"), due.isoformat()], capture_output=True, text=True, check=True, env={**os.environ, "LC_ALL": "en_US.UTF-8"}).stdout
    assert due.strftime("%a") in said and (due.strftime("%b") in said) == dated


def test_a_page_that_was_asleep_starts_over():
    """It takes nothing in meanwhile. What didn't fit in the queue was lost, and it went on showing how things were hours ago."""
    hud = Hud(CFG, port=0)
    url = hud.start(open_window=False)
    try:
        page = urllib.request.urlopen(url + "events", timeout=5)
        for _ in range(50):
            if hud.bus._clients:
                break
            time.sleep(0.05)
        for _ in range(1000):
            hud.bus.publish("partial", text="x" * 20000)
        hud.bus.publish("state", state="listening")
        page.read()  # it ends, so the page connects again and asks how things are. It would time out
    finally:
        hud.stop()


@pytest.mark.skipif(not CHROME, reason="needs Chrome")
def test_a_page_that_could_not_ask_at_first_asks_again(tmp_path):
    pytest.importorskip("websocket")
    hud = Hud(CFG, port=0)
    url, info, asked = hud.start(open_window=False), hud.info, []

    def once_lost():
        asked.append(1)
        if len(asked) == 1:
            raise ConnectionResetError
        return info()
    hud.info = once_lost
    try:
        hud.stage.put_up("Two", "words")
        with OwnChrome(tmp_path / "b", chrome=CHROME, flags=["--no-sandbox"]).page() as page:
            page.go(url)
            for _ in range(50):
                if up := page.eval("!!document.querySelector('[data-panel=card]')"):
                    break
                time.sleep(0.1)
            assert up
    finally:
        hud.stop()


@pytest.mark.skipif(not CHROME, reason="needs Chrome")
@pytest.mark.parametrize("scene", ["model", "chess", "mission"])
def test_what_is_in_3d_comes_back_after_the_graphics_card_was_reset(tmp_path, scene):
    pytest.importorskip("websocket")
    hud = Hud(CFG, port=0)
    url = hud.start(open_window=False)

    def until(page, what):
        """Asked again and again. A busy computer without a graphics card can take seconds over each picture, and it comes up
        in fifteen of them, so it has failed when many were drawn, not only when much time went by."""
        page.eval("window.pictures = 0, window.count ||= (function next() { pictures += 1; requestAnimationFrame(next); return true; })()")
        began = time.monotonic()
        while not (yes := page.eval(f"!!({what})")) and (took := time.monotonic() - began) < 300 and (took < 90 or page.eval("pictures") < 200):
            time.sleep(0.1)
        return yes
    try:
        with OwnChrome(tmp_path / "b", chrome=CHROME, flags=["--no-sandbox", "--enable-unsafe-swiftshader"]).page() as page:
            page.ws.settimeout(90)  # and it answers nothing while it is at one
            page.call("Emulation.setDeviceMetricsOverride", width=480, height=360, deviceScaleFactor=1, mobile=False)  # little to draw
            page.go(f"{url}?demo={scene}")
            up = f"solid.paint && solid.kind === '{scene}' && solid.grown === 1"
            if not until(page, up):
                pytest.skip("no WebGL here")
            page.eval("window.shrank = false, window.watch = setInterval(() => { shrank = shrank || solid.grown < 1; }, 20), 0")
            page.eval("window.gl = solid.canvas.getContext('webgl2'), window.reset = gl.getExtension('WEBGL_lose_context'), reset.loseContext(), setTimeout(() => reset.restoreContext(), 300), 0")
            assert until(page, "shrank") and until(page, f"shrank && {up}"), page.eval("JSON.stringify([solid.kind, solid.grown, !!solid.paint, gl.isContextLost(), pictures])")
            assert not page.eval("new Promise((ok) => requestAnimationFrame(() => requestAnimationFrame(() => ok(gl.getError()))))")  # nothing from before the reset is drawn with
    finally:
        hud.stop()


@pytest.mark.skipif(not CHROME, reason="needs Chrome")
def test_the_strip_about_a_message_goes_with_its_time(tmp_path):
    """He was stopped while it was up, so he never said that it was over."""
    pytest.importorskip("websocket")
    hud = Hud(CFG, port=0)
    url = hud.start(open_window=False)
    try:
        with OwnChrome(tmp_path / "b", chrome=CHROME, flags=["--no-sandbox"]).page() as page:
            page.go(url)
            for _ in range(50):
                if hud.bus._clients:
                    break
                time.sleep(0.1)
            hud.bus.publish("leaving", on=True, who="Sam", words="Hello", app="WhatsApp", seconds=2, page=True)
            time.sleep(0.5)
            assert not page.eval("document.getElementById('leaving').hidden")
            time.sleep(3)
            assert page.eval("document.getElementById('leaving').hidden")
            # A paused animation cannot extend the time to undo, or leave private text behind.
            page.eval("""setLeaving({on: true, who: 'Sam', words: 'Hello', page: true, seconds: 1});
                         document.getElementById('leaving-left').getAnimations()[0].pause(); true""")
            assert not page.eval("document.getElementById('leaving').hidden")
            time.sleep(2)
            assert page.eval("document.getElementById('leaving').hidden")
            assert page.eval("['leaving-who', 'leaving-words'].every(id => !document.getElementById(id).textContent)")
    finally:
        hud.stop()
