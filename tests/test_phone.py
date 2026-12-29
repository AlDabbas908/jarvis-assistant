"""The user's own phone: who gets in (nobody else, whatever they try) and what it can do. Nothing here touches the real Tailscale."""
import base64
import gzip
import http.client
import json
import socket
import struct
import sys
import threading
import time
import types
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pytest
import together

import jarvis.main as jmain
from jarvis import phone as ph
from jarvis.aloud import Narrator
from jarvis.hud import EventBus
from jarvis.phone import Phone, PhoneSpeaker, Tailscale
from jarvis.qr import qr
from jarvis.voice_out import SilentSpeaker, StreamingSpeaker

NAME, ME = "tower.tail1234.ts.net", "me@example.com"


class FakeTailscale(Tailscale):
    """Tailscale's program, as far as it is used."""

    def __init__(self, login=ME, state="Running", names=True):
        super().__init__(self.run)
        self.names = names
        self.login, self.state, self.web, self.public, self.calls, self.refuse = login, state, {}, {}, [], None

    def run(self, *args, timeout=15):
        self.calls.append(args)
        if args == ("status", "--json"):
            return 0, json.dumps({"BackendState": self.state, "CurrentTailnet": {"MagicDNSEnabled": self.names}, "Self": {"DNSName": NAME + ".", "UserID": 7},
                                  "User": {"7": {"LoginName": self.login}, "8": {"LoginName": "friend@example.com"}}})
        if args == ("serve", "status", "--json"):
            return 0, json.dumps({"TCP": {a.rpartition(":")[2]: {"HTTPS": True} for a in self.web},
                                  "Web": {a: {"Handlers": {"/": {"Proxy": to}}} for a, to in self.web.items()}, "AllowFunnel": self.public})
        if args[:2] == ("serve", "--bg"):
            if self.refuse:
                return 1, self.refuse
            self.web[f"{NAME}:{args[2].partition('=')[2]}"] = args[3]
            return 0, ""
        if args[0] == "serve" and args[-1] == "off":
            self.web.pop(f"{NAME}:{args[1].partition('=')[2]}")
            return 0, ""
        raise AssertionError(args)


def line(folder, net=None, answer=lambda text, sound: None):
    p = Phone(folder / "phone.json", tailscale=net or FakeTailscale(), local=0)
    p.answer, p.speaker = answer, PhoneSpeaker(SilentSpeaker())
    return p


class Card:
    """The HUD's display, as far as it is used."""
    card = None

    def put_up(self, title, text, kind="note", **more):
        self.card = {"title": title, "text": text, "kind": kind, **more}


class Voice(StreamingSpeaker):
    sample_rate = 24000

    def synth(self, sentence, pace=1.0):
        return np.full(2400, 0.5, dtype=np.float32)


@pytest.fixture
def phone(tmp_path):
    p = line(tmp_path)
    p.stage = Card()
    yield p
    p.close()


def ask(p, method, path, body=None, **headers):
    """What a request comes to, by default one Tailscale passes on from the user's own phone. None leaves a header out."""
    at = f"{NAME}:{p.port}"
    out = {"Host": at, "Tailscale-User-Login": ME, "Content-Type": "application/json", **({"Origin": f"https://{at}"} if method == "POST" else {})}
    out.update({k.replace("_", "-"): v for k, v in headers.items()})
    c = http.client.HTTPConnection("127.0.0.1", p.local, timeout=10)
    c.putrequest(method, path, skip_host=True)
    data = body if isinstance(body, bytes) else json.dumps(body or {}).encode() if method == "POST" else b""
    for k, v in out.items():
        for one in v if isinstance(v, list) else [v]:
            if one is not None:
                c.putheader(k, one)
    if method == "POST":
        c.putheader("Content-Length", str(len(data)))
    c.endheaders(data)
    r = c.getresponse()
    got = r.status, r.read(), r.headers
    c.close()
    return got


def code_of(p):
    return p.stage.card["text"].split("**")[1]


def connected(p):
    p.connect()
    status, body, _ = ask(p, "POST", "/api/pair", {"code": code_of(p)}, User_Agent="Mozilla/5.0 (iPhone; CPU iPhone OS 27_1)")
    assert status == 200
    return {"Authorization": "Bearer " + json.loads(body)["key"]}


def lines(body):
    return [json.loads(x) for x in body.decode().split("\n") if x.strip()]


# ---------- connecting ----------
def test_nothing_listens_until_a_phone_is_asked_for(phone):
    phone.start()
    assert phone.server is None and phone.net.calls == []


def test_connecting_shows_a_code_and_a_picture_of_it(phone):
    said = phone.handle("Hey Jarvis, connect my phone.")
    card = phone.stage.card
    assert "camera at the code" in said and card["kind"] == "phone" and card["private"]  # never on the lock screen
    assert phone.net.web == {f"{NAME}:7443": f"http://127.0.0.1:{phone.local}"}
    assert card["qr"] == qr(f"https://{NAME}:7443/?pair={code_of(phone).replace(' ', '')}")
    assert phone.server.server_address[0] == "127.0.0.1"


def test_what_others_have_in_tailscale_is_left_alone(phone):
    phone.net.web = {f"{NAME}:443": "http://127.0.0.1:8096", f"{NAME}:7443": "http://127.0.0.1:3000", f"{NAME}:8443": "http://127.0.0.1:3000"}
    before = dict(phone.net.web)
    phone.connect()
    assert phone.port == 7444 and before.items() <= phone.net.web.items()
    phone.disconnect()
    until = time.time() + 5
    while phone.net.web != before and time.time() < until:
        time.sleep(0.01)
    assert phone.net.web == before


def test_a_public_port_is_never_used(phone):
    phone.connect()
    phone.net.public = {f"{NAME}:7443": True}
    phone.connect()
    assert phone.port == 7444


@pytest.mark.parametrize("net,said", [
    (FakeTailscale(state="Stopped"), "switched off or signed out"), (FakeTailscale(login=""), "switched off or signed out"),
    (FakeTailscale(state="NeedsLogin"), "sign in with the account"), (FakeTailscale(state="NeedsMachineAuth"), "waiting for this computer to be approved"),
    (FakeTailscale(names=False), "MagicDNS is off")])
def test_when_tailscale_is_not_ready_he_says_so(tmp_path, net, said):
    p = line(tmp_path, net)
    assert said in p.connect() and p.server is None and not p.file.exists()


def test_when_tailscale_wants_something_allowed_the_link_is_shown(phone):
    phone.net.refuse = "Serve is not enabled on your tailnet.\nTo enable, visit:\n\n   https://login.tailscale.com/f/serve?node=abc\n"
    assert "on my display" in phone.connect() and "https://login.tailscale.com/f/serve?node=abc" in phone.stage.card["text"]


def test_without_tailscale_he_says_how_to_get_it(tmp_path, monkeypatch):
    monkeypatch.setattr(Tailscale, "program", staticmethod(lambda: None))
    p = line(tmp_path, Tailscale())
    p.stage = Card()
    assert "I need Tailscale" in p.connect() and "tailscale.com/download" in p.stage.card["text"]


@pytest.mark.parametrize("said", ["Connect my phone", "pair my iPhone please", "let me talk to you from my phone", "how do I talk to you on my phone", "Link a new phone to you", "show me the phone code",
                                  "Do the first step of connecting my phone for me", "help me connect my phone", "can you set up my phone", "How do I connect my phone?", "set up Tailscale", "help me set up Tailscale on my phone"])
def test_ways_of_asking(phone, said):
    assert "Tailscale on your phone" in phone.handle(said)


@pytest.mark.parametrize("said", ["connect to my phone", "find my phone", "call my phone", "remind me to connect my phone", "what's my phone number", "put the song on my phone",
                                  "disconnect my phone from the wifi", "which phone is best for school", "message Omar that I lost my phone"])
def test_other_things_about_phones_are_left_alone(phone, said):
    assert phone.handle(said) is None


# ---------- who gets in ----------
def test_a_code_works_once_and_only_its_fingerprint_is_kept(phone):
    key = connected(phone)
    code = phone.new_code()
    assert ask(phone, "GET", "/api/state", **key)[0] == 200
    assert ask(phone, "POST", "/api/pair", {"code": code.lower()})[0] == 200 and ask(phone, "POST", "/api/pair", {"code": code})[0] == 401
    kept = phone.file.read_text()
    assert key["Authorization"].split()[1] not in kept and code not in kept
    assert phone.status() == "Yes, sir, your iPhone and your browser. Nobody else can reach me."


def test_a_code_runs_out(tmp_path):
    now = [1000.0]
    p = line(tmp_path)
    p.clock = lambda: now[0]
    code = p.new_code()
    now[0] += ph.CODE_SECONDS + 1
    assert p.let_in(code, "iPhone") is None and p.phones == []


def test_guessing_ends_the_code(phone):
    phone.connect()
    code = code_of(phone)
    for _ in range(ph.CODE_TRIES):
        assert ask(phone, "POST", "/api/pair", {"code": "AAAAABBBBB"})[0] == 401
    assert ask(phone, "POST", "/api/pair", {"code": code})[0] == 401 and phone.phones == []


STRANGERS = {
    "someone the computer is shared with": {"Tailscale_User_Login": "friend@example.com"},
    "another program, or the internet through Funnel": {"Tailscale_User_Login": None},
    "Funnel": {"Tailscale_Funnel_Request": "?1"},
    "two names at once": {"Tailscale_User_Login": ["friend@example.com", ME]},
    "two names in one": {"Tailscale_User_Login": f"{ME}, friend@example.com"},
    "a web page that points its own name here": {"Host": "evil.example"},
    "this computer's own browser": {"Host": "127.0.0.1:7788"},
    "a web page elsewhere": {"Origin": "https://evil.example"},
    "another program served under the same name": {"Origin": f"https://{NAME}:8443"},
}


@pytest.mark.parametrize("who", STRANGERS)
def test_strangers_get_nothing_even_with_a_key(phone, who):
    asked = []
    phone.answer = lambda text, sound: asked.append(text)
    key = connected(phone)
    code = phone.new_code()
    for method, path, body in [("GET", "/", None), ("GET", "/phone.js", None), ("GET", "/api/state", None), ("POST", "/api/pair", {"code": code}),
                               ("POST", "/api/say", {"text": "shut down the PC"}), ("POST", "/api/stop", {}), ("POST", "/api/again", {})]:
        status, got, _ = ask(phone, method, path, body, **{**key, **STRANGERS[who]})
        assert (status, json.loads(got)) == (403, {"error": "not for you"}), path
    assert asked == [] and len(phone.phones) == 1


def test_the_users_account_without_a_key_only_gets_the_page(phone):
    asked = []
    phone.answer = lambda text, sound: asked.append(text)
    connected(phone)
    assert ask(phone, "GET", "/")[0] == 200
    for bad in ({}, {"Authorization": "Bearer "}, {"Authorization": "Bearer nonsense"}, {"Authorization": "Bearer " + phone.phones[0]["key"]}):  # the fingerprint is no key
        assert ask(phone, "GET", "/api/state", **bad)[0] == 401
        for path in ("/api/say", "/api/stop", "/api/again"):
            assert ask(phone, "POST", path, {"text": "hello"}, **bad)[0] == 401
    assert asked == []


def test_a_post_says_which_page_it_is_from(phone):
    key = connected(phone)
    assert ask(phone, "POST", "/api/say", {"text": "hello"}, Origin=None, **key)[0] == 403


def test_only_the_pages_files_are_there(phone):
    phone.connect()
    for path in ph.PAGES:
        status, body, headers = ask(phone, "GET", path)
        assert status == 200 and body and "default-src 'none'" in headers["Content-Security-Policy"]
    for path in ("/index.html", "/hud.js", "/../config.yaml", "/%2e%2e/config.yaml", "/phone/index.html", "/events", "/api/info", "/api/ask"):
        assert ask(phone, "GET", path)[0] == 404
    assert ask(phone, "POST", "/api/ask", {"text": "hi"})[0] == 401


def test_disconnecting_locks_every_phone_out(phone):
    key = connected(phone)
    phone.handle("I've lost my phone")
    assert phone.phones == [] and phone.server is None and not phone.knows(key["Authorization"].split()[1])
    phone.connect()
    assert ask(phone, "GET", "/api/state", **key)[0] == 401


def test_a_phone_is_still_known_after_a_restart_but_not_under_another_account(tmp_path, phone):
    key = connected(phone)
    phone.close()
    again = line(tmp_path, phone.net)
    again.local = phone.local
    again.start()
    assert ask(again, "GET", "/api/state", **key)[0] == 200
    again.close()
    other = line(tmp_path, FakeTailscale(login="new@example.com"))
    other.stage = Card()
    other.connect()
    assert other.phones == []
    other.close()


def test_a_damaged_file_lets_nobody_in(tmp_path):
    (tmp_path / "phone.json").write_text('{"host": "x", "login": "y", "port": 1, "phones": "all"}')
    assert line(tmp_path).phones == []


def test_too_much_is_refused(phone):
    key = connected(phone)
    c = http.client.HTTPConnection("127.0.0.1", phone.local, timeout=5)
    c.request("POST", "/api/say", headers={"Content-Length": str(ph.MOST_SOUND + 1)})
    assert c.getresponse().status == 413
    for bad in (b"[1]", b"{", b"\xff"):
        assert ask(phone, "POST", "/api/say", bad, **key)[0] == 400
    assert ask(phone, "POST", "/api/say", b"\0" * 100, **{**key, "Content_Type": "application/octet-stream"})[0] == 400


def test_the_page_comes_packed_and_only_when_it_is_new(phone):
    connected(phone)
    status, whole, _ = ask(phone, "GET", "/phone.js")
    status, packed, headers = ask(phone, "GET", "/phone.js", Accept_Encoding="gzip, br")
    assert status == 200 and gzip.decompress(packed) == whole and len(packed) < len(whole) / 2 and headers["Cache-Control"] == "no-cache"
    status, nothing, _ = ask(phone, "GET", "/phone.js", If_None_Match=f'W/{headers["ETag"]}')
    assert status == 304 and not nothing
    assert ask(phone, "GET", "/api/state", **{"If_None_Match": headers["ETag"]})[0] == 401
    assert phone.server.request_queue_size > len(ph.PAGES)  # Windows refuses what doesn't fit


def test_it_is_put_right_whenever_tailscale_comes_back(phone):
    connected(phone)
    waits = []

    def pause(seconds):
        waits.append(seconds)
        if len(waits) == 1:
            phone.net.state = "Stopped"
        elif len(waits) == 8:  # signed in again hours later, and what it was told is gone
            phone.net.state, phone.net.web = "Running", {}
        elif len(waits) == 10:
            phone.close()
    phone.pause, there = pause, dict(phone.net.web)
    phone._see_to_it((0, 20))
    assert phone.net.web == there and waits == [0, 20] + [ph.LOOK_AGAIN] * 8


def test_another_tailscale_account_for_a_while_only_waits(phone):
    connected(phone)
    waits = []

    def pause(seconds):
        waits.append(seconds)
        phone.net.login = "work@example.com" if len(waits) < 3 else ME
        if len(waits) == 3:
            phone.net.web = {}
        elif len(waits) == 4:
            assert phone.server is not None and phone.net.web
            phone.close()
    phone.pause = pause
    phone._see_to_it(())
    assert len(waits) == 4


# ---------- talking ----------
@pytest.fixture
def jarvis(tmp_path, monkeypatch):
    """All of him, with a phone connected to him and a voice."""
    brain, done = together.everything(tmp_path, monkeypatch)
    bus = EventBus()
    monkeypatch.setattr(jmain, "_last_request", [0.0])
    monkeypatch.setattr(jmain, "_last_phone", [0.0])
    jmain._end_conversation.clear()
    brain.phone.close()
    brain.phone = line(tmp_path, answer=None)
    brain.phone.stage = Card()
    jmain._open_the_line(brain, Voice(), bus, lambda *a, **k: None, lambda audio: heard[0])
    heard = ["what time is it"]
    key = connected(brain.phone)

    def say(text=None, sound=None, **more):
        if text is not None:
            status, body, _ = ask(brain.phone, "POST", "/api/say", {"text": text}, **key, **more)
        else:
            heard[0] = sound
            status, body, _ = ask(brain.phone, "POST", "/api/say", b"\1\0" * 16000, **{**key, "Content_Type": "application/octet-stream"}, **more)
        assert status == 200
        return lines(body)
    yield types.SimpleNamespace(brain=brain, bus=bus, say=say, done=done, key=key)
    brain.phone.close()


def words(got, who="him"):
    return [e["said"]["text"] for e in got if e.get("said", {}).get("who") == who]


def test_a_question_is_answered_on_the_phone(jarvis):
    got = jarvis.say("What's 15 percent of 240?")
    assert words(got, "you") == ["What's 15 percent of 240?"] and "36" in words(got)[0] and got[-1] == {"done": True}
    sound = [e for e in got if "sound" in e]
    assert sound and sound[0]["rate"] == 24000 and np.frombuffer(base64.b64decode(sound[0]["sound"]), "<i2")[0] == 16383


def test_speech_is_understood_too(jarvis):
    got = jarvis.say(sound="What's 10 percent of 50?")
    assert words(got, "you") == ["What's 10 percent of 50?"] and "5" in words(got)[0]


def test_a_noise_is_not_a_request(jarvis):
    got = jarvis.say(sound="Hm.")
    assert words(got, "you") == [] and len(words(got)) == 1


def test_the_voice_can_be_off(jarvis):
    got = jarvis.say("What's 15 percent of 240?", X_Voice="off")
    assert words(got) and not [e for e in got if "sound" in e]


def test_the_room_stays_quiet_and_he_does_not_think_anyone_is_there(jarvis):
    jarvis.say("What's 15 percent of 240?")
    assert jmain._last_request[0] == 0.0 and jmain._last_phone[0] > 0 and jarvis.brain.away_speaker is None


def test_goodbye_from_the_phone_leaves_him_on(jarvis):
    got = jarvis.say("Goodbye Jarvis")
    assert "I'll stay on" in words(got)[0] and not jmain._shutdown.is_set()


def test_thats_all_does_not_end_a_conversation_in_the_room(jarvis):
    assert words(jarvis.say("That's all")) and not jmain._end_conversation.is_set()


def test_dictation_is_for_the_computer(jarvis):
    assert "at the computer" in words(jarvis.say("Start typing"))[0] and not jarvis.brain.dictation.on


@pytest.mark.usefixtures("on_a_pc")
def test_what_he_shuts_down_is_asked_about_first(jarvis):
    got = jarvis.say("Shut down my PC")
    assert "Shut down the PC?" in words(got)[0] and jarvis.brain.actions.awaiting()
    assert words(jarvis.say("no")) and not jarvis.brain.actions.awaiting()


def test_reading_aloud_goes_to_the_phone_and_not_to_the_room(jarvis, monkeypatch):
    brain = jarvis.brain
    brain.aloud.voice = lambda: brain.phone.speaker.heard()
    room = types.SimpleNamespace(said=[], say=lambda text, began=None, pace=1.0: room.said.append(text))
    brain.narrator = Narrator(brain.aloud, room, brain.history)
    got = jarvis.say("Read this page to me")
    brain.narrator.run()
    assert [e["partial"] for e in got if "partial" in e] and [e for e in got if "sound" in e] and room.said == []
    with jmain._speaking_to(brain, None):
        assert brain.aloud.on_phone is False


def test_a_phone_that_comes_back_hears_what_it_missed(jarvis):
    before = json.loads(ask(jarvis.brain.phone, "GET", "/api/state", **jarvis.key)[1])["n"]
    jarvis.bus.publish("reply", text="Your timer is done, sir.")
    got = json.loads(ask(jarvis.brain.phone, "GET", f"/api/state?after={before}", **jarvis.key)[1])
    assert [x["text"] for x in got["said"]] == ["Your timer is done, sir."] and not got["busy"]


def test_a_new_request_cuts_him_off_and_is_answered(jarvis):
    phone, going, go_on = jarvis.brain.phone, threading.Event(), threading.Event()
    real = phone.answer

    def answer(text, sound):
        if text == "long":
            going.set()
            go_on.wait(5)
            return phone.speaker.say("One. Two.")
        return real(text, sound)
    phone.answer = answer
    first = []
    t = threading.Thread(target=lambda: first.extend(jarvis.say("long")))
    t.start()
    going.wait(5)
    second = []
    u = threading.Thread(target=lambda: second.extend(jarvis.say("What's 15 percent of 240?")))
    u.start()
    time.sleep(0.2)
    go_on.set()
    t.join(5), u.join(5)
    assert not [e for e in first if "sound" in e] and "36" in words(second)[0] and [e for e in second if "sound" in e]


def test_a_page_opened_again_still_hears_him(jarvis):
    p, begun, go_on = jarvis.brain.phone, threading.Event(), threading.Event()

    def answer(text, sound):
        if text == "the first":
            begun.set()
            go_on.wait(20)
        else:
            time.sleep(0.3)  # by now it is known that the page of the first has gone
            p.speaker.say("Here I am.")
    p.answer, turn = answer, p.turn

    def slow(*a, **k):
        inner = turn(*a, **k)
        try:
            for line in inner:
                time.sleep(0.1 * (b"done" in line))  # the second has begun when this line can't be written
                yield line
        finally:
            inner.close()
    p.turn = slow
    old = socket.create_connection(("127.0.0.1", p.local))
    body, at = b'{"text": "the first"}', f"{NAME}:{p.port}"
    old.sendall("\r\n".join(["POST /api/say HTTP/1.1", f"Host: {at}", f"Origin: https://{at}", f"Tailscale-User-Login: {ME}", "Content-Type: application/json",
                             f"Authorization: {jarvis.key['Authorization']}", f"Content-Length: {len(body)}", "", ""]).encode() + body)
    assert begun.wait(5)
    old.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("hh" if sys.platform == "win32" else "ii", 1, 0))
    old.close()
    threading.Timer(0.2, go_on.set).start()
    assert any("sound" in e for e in jarvis.say("the second"))


def test_a_phone_that_hung_up_stops_his_voice_not_the_job(jarvis):
    s = jarvis.brain.phone.speaker
    s.new_turn(True)
    s.gone = True
    sent = []
    s.send = sent.append
    s.say("Hello. There.")
    assert sent == [] and not s.last_interrupted


def test_he_is_not_far_ahead_of_what_is_heard():
    s = PhoneSpeaker(Voice())
    s.new_turn(True)
    s._until = time.time() + ph.AHEAD + 0.4
    sent = []
    s.send = lambda e: sent.append(time.time())
    start = time.time()
    s.say("Hello.")
    assert sent[0] - start >= 0.35


def test_a_voice_that_cant_be_sent_leaves_the_words(tmp_path):
    s = PhoneSpeaker(SilentSpeaker())
    s.new_turn(True)
    s.say("Hello.")
    assert not s.heard()


def test_what_waits_when_the_phone_is_disconnected_is_not_done(jarvis):
    phone, asked, going, go_on = jarvis.brain.phone, [], threading.Event(), threading.Event()

    def answer(text, sound):
        asked.append(text)
        going.set()
        go_on.wait(5)
    phone.answer = answer
    threads = [threading.Thread(target=lambda t=t: jarvis.say(t)) for t in ("first", "second")]
    threads[0].start()
    going.wait(5)
    threads[1].start()
    time.sleep(0.3)
    phone.disconnect()
    go_on.set()
    for t in threads:
        t.join(5)
    assert asked == ["first"]


def test_stop_drops_only_requests_already_waiting_from_that_phone(phone, monkeypatch):
    key, pad = with_ipad(phone)
    asked, turn = [], phone.turn
    phone.answer = lambda text, sound: asked.append(text)
    queued = {text: threading.Event() for text in ("one", "two", "tablet", "after")}

    def observe(text, *args, **kw):
        for line in turn(text, *args, **kw):
            if b"Finishing what you asked before" in line:
                queued[text].set()
            yield line

    monkeypatch.setattr(phone, "turn", observe)
    with ThreadPoolExecutor(max_workers=4) as pool:
        replies = []
        with phone._turn:  # another request is still running
            for text in queued:
                if text == "after":
                    assert ask(phone, "POST", "/api/stop", {}, **key)[0] == 200
                replies.append(pool.submit(ask, phone, "POST", "/api/say", {"text": text}, **(pad if text == "tablet" else key)))
                assert queued[text].wait(5)
        assert all(lines(reply.result()[1])[-1] == {"done": True} for reply in replies)
    assert sorted(asked) == ["after", "tablet"]


# ---------- the code ----------
def test_the_code_has_what_cameras_look_for():
    rows = qr(f"https://{NAME}:7443/?pair=ABCDEFGHJK")
    n = len(rows)
    corner = ["1111111", "1000001", "1011101", "1011101", "1011101", "1000001", "1111111"]
    assert n == 29 and all(len(r) == n for r in rows)
    assert [r[:7] for r in rows[:7]] == corner == [r[-7:] for r in rows[:7]] == [r[:7] for r in rows[-7:]]
    assert rows[6][8:n - 8] == ("10" * n)[:n - 16]
    with pytest.raises(ValueError):
        qr("x" * 107)


# ---------- an iPad next to the phone ----------
MAC = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 Version/26.0 Safari/605.1.15"  # what an iPad says it is


def with_ipad(p):
    phone = connected(p)
    said = p.handle("connect my iPad")
    assert "Tailscale on your iPad" in said and p.stage.card["title"] == "Your iPad" and "on your iPad" in p.stage.card["text"]
    status, body, _ = ask(p, "POST", "/api/pair", {"code": code_of(p), "device": "iPad"}, User_Agent=MAC)
    assert status == 200 and "disconnect my iPad" in p.stage.card["text"]
    return phone, {"Authorization": "Bearer " + json.loads(body)["key"]}


def test_an_ipad_and_a_phone_are_both_let_in(phone):
    keys = with_ipad(phone)
    assert [ask(phone, "GET", "/api/state", **k)[0] for k in keys] == [200, 200]
    assert phone.handle("is my iPad connected?") == "Yes, sir, your iPad and your iPhone. Nobody else can reach me."
    assert phone.handle("which devices can reach you") is None and "your iPhone and your iPad" in phone.handle("which phones are connected")


@pytest.mark.parametrize("said,left", [("disconnect my iPad", [200, 401]), ("I lost my phone", [401, 200]), ("disconnect my phone", [401, 200]), ("someone stole my iPad", [200, 401])])
def test_each_is_locked_out_without_the_other(phone, said, left):
    keys = with_ipad(phone)
    code = phone.new_code(again=phone.phones[0]["key"])
    answer = phone.handle(said)
    assert [ask(phone, "GET", "/api/state", **k)[0] for k in keys] == left and "still can" in answer and phone.net.web
    assert ask(phone, "POST", "/api/pair", {"code": code})[0] == 401  # nor does a code it still had let it back in


def test_both_at_once(phone):
    with_ipad(phone)
    assert phone.handle("disconnect my phone and my iPad") == "Done, sir. No phone can reach me any more."
    assert phone.phones == [] and phone.server is None


def test_a_phones_button_goes_with_the_phone(phone):
    with_ipad(phone)
    phone.button.new_key(next(p["key"] for p in phone.phones if p["name"] == "iPhone"))
    phone.disconnect("phone")
    assert [p["name"] for p in phone.phones] == ["iPad"]


@pytest.mark.parametrize("what,left", [("phone", ["iPad"]), ("iPad", ["iPhone"])])
def test_what_did_not_say_what_it_is_goes_with_either(phone, what, left):
    with_ipad(phone)
    ask(phone, "POST", "/api/pair", {"code": phone.new_code()}, User_Agent=MAC)
    phone.disconnect(what)
    assert [p["name"] for p in phone.phones] == left


def test_a_lost_phone_cannot_stay_in_as_an_ipad(phone):
    key, _ = with_ipad(phone)
    code = json.loads(ask(phone, "POST", "/api/again", {}, **key)[1])["code"]
    got = json.loads(ask(phone, "POST", "/api/pair", {"code": code, "device": "iPad"}, User_Agent=MAC)[1])["key"]
    phone.handle("I lost my phone")
    assert not phone.knows(got) and [p["name"] for p in phone.phones] == ["iPad"]


def test_all_my_phones_is_everything(phone):
    with_ipad(phone)
    phone.handle("disconnect all my phones")
    assert phone.phones == [] and phone.server is None


def test_asking_about_an_ipad_that_isnt_there(phone):
    key = connected(phone)
    assert phone.handle("disconnect my iPad") == "No iPad can reach me, sir. Your iPhone still can."
    assert phone.handle("is my iPad connected") == "No, sir. Only your iPhone. Say connect my iPad to change that."
    assert ask(phone, "GET", "/api/state", **key)[0] == 200


def test_the_home_screen_codes_of_two_devices_do_not_end_each_other(phone):
    keys = with_ipad(phone)
    codes = [json.loads(ask(phone, "POST", "/api/again", {}, **k)[1])["code"] for k in keys]
    assert [ask(phone, "POST", "/api/pair", {"code": c})[0] for c in codes] == [200, 200]


@pytest.mark.parametrize("agent,says,name", [(MAC, "iPad", "iPad"), (MAC, None, "browser"), (MAC, "<b>", "browser"), ("Mozilla/5.0 (iPhone; CPU iPhone OS 27_1)", "iPad", "iPhone"),
                                             ("Mozilla/5.0 (Linux; Android 16; SM-X710) Safari/537.36", None, "tablet"), ("Mozilla/5.0 (Linux; Android 16; Pixel 10) Mobile Safari/537.36", None, "phone")])
def test_what_a_device_is_called(agent, says, name):
    assert ph.device(agent, says) == name


def test_the_wide_page_gets_his_jobs_too(phone):
    key = connected(phone)
    phone.stage.task = {"title": "Booking a court", "state": "working", "steps": [{"label": "Open the site", "state": "done"}, {"label": "Pick the time", "state": "doing"}]}
    phone.stage.helpers = types.SimpleNamespace(snapshot=lambda: [{"id": "x", "title": "Heat pumps", "detail": "3 pages read", "state": "running", "progress": None}])
    phone.stage.centre = types.SimpleNamespace(done=lambda: [{"at": "12:41", "what": "Wrote an email"}])
    assert "jobs" not in json.loads(ask(phone, "GET", "/api/day", **key)[1]) and ask(phone, "GET", "/api/day?wall=1")[0] == 401
    got = json.loads(ask(phone, "GET", "/api/day?wall=1", **key)[1])
    assert got == {"today": None, "done": [{"at": "12:41", "what": "Wrote an email"}], "jobs": [
        {"title": "Booking a court", "detail": "Pick the time", "state": "running", "progress": 0.7}, {"title": "Heat pumps", "detail": "3 pages read", "state": "running", "progress": None}]}


def test_without_tailscale_he_offers_to_install_it(tmp_path, monkeypatch):
    """Issue 2 on the public page: asked to do that first step himself, he had nothing to say but an advert."""
    monkeypatch.setattr(Tailscale, "program", staticmethod(lambda: None))
    p = line(tmp_path, Tailscale())
    asked = []
    p.install = lambda *a: asked.append(a) or f"{a[1]} Shall I install it?"
    assert p.connect("iPad").endswith("Shall I install it?")
    assert asked[0][0] == "Tailscale" and "keeps me private" in asked[0][1] and "on your iPad too" in asked[0][2] and "“connect my iPad”" in asked[0][2]
    p.stage, p.install = Card(), lambda *a: None  # it can't be, from here
    assert "I need Tailscale" in p.connect() and "tailscale.com/download" in p.stage.card["text"]


def test_queued_request_expires_without_running_later(phone, monkeypatch):
    monkeypatch.setattr("jarvis.phone.TURN_WAIT", 0.01)
    asked = []
    phone.answer = lambda text, sound: asked.append(text)
    with phone._turn:
        with ThreadPoolExecutor(max_workers=1) as pool:
            reply = pool.submit(list, phone.turn("yes", None, False))
            result = reply.result(3)
            assert b"Still busy" in b"".join(result)
            assert not phone._waiting
    assert not asked


def test_whatsapp_edits_through_the_connected_phone(jarvis):
    from test_messages import FakeNotes

    messages = jarvis.brain.actions.messages
    messages.contacts.notes = FakeNotes("Rami Fadel")
    wa = messages.whatsapp
    wa.people.append("Rami")

    def turn(said):
        reply = jarvis.say(sound=said, X_Voice="off")
        assert not any("sound" in e for e in reply)
        return " ".join(words(reply))

    def sent():
        return [c for c in jarvis.done.calls if c[0] == "whatsapp"]

    assert "can't find Rami Fadel" in turn("Message Rami on WhatsApp that the poster is ready")
    settled = turn("They're the same person")
    assert "Shall I send it?" in settled and "can't find" not in settled
    assert "Shall I send them?" in turn("Add a second message saying sorry for the wait")
    edited = turn("Change the second message to thanks for waiting")
    assert "Thanks for waiting" in edited and "Sorry for the wait" not in edited and not sent()
    assert "delivered" in turn("and then send it").lower()
    turn("yes")
    assert sent() == [("whatsapp", "Rami", "The poster is ready"), ("whatsapp", "Rami", "Thanks for waiting")]
    assert len(wa.searched) == 1
    assert "Thanks for waiting" in turn("Read my last WhatsApp to Rami")
    assert not wa.opened


def test_another_pairing_cannot_confirm_an_edited_whatsapp(jarvis):
    phone = jarvis.brain.phone
    jarvis.brain.actions.messages.whatsapp.people.append("Lina Dar")
    jarvis.say("Message Lina Dar on WhatsApp that we are leaving", X_Voice="off")
    assert "Shall I send it?" in " ".join(words(jarvis.say("Change the message to wait here", X_Voice="off")))
    other = "Bearer " + phone.let_in(phone.new_code(), "iPhone")
    status, body, _ = ask(phone, "POST", "/api/say", {"text": "yes"}, Authorization=other, X_Voice="off")
    assert status == 200 and b"Nothing sent" in body
    assert not jarvis.brain.actions.awaiting()
    assert not [c for c in jarvis.done.calls if c[0] == "whatsapp"]


def test_only_the_paired_owner_can_confirm_a_group_question(jarvis):
    from test_messages import chat

    app = jarvis.brain.actions.messages.whatsapp
    app.chats = [chat(n, "Old", at="10:00") for n in ("Mum", "Dad")]
    app.send = lambda n, t: app.sent.append((n, t)) or "sent"
    heard = words(jarvis.say("Ask Mum and Dad: pizza or burgers?", X_Voice="off"))
    assert any("Mum and Dad" in t and "pizza or burgers?" in t for t in heard)
    phone = jarvis.brain.phone
    assert ask(phone, "POST", "/api/say", {"text": "yes"})[0] == 401
    assert ask(phone, "POST", "/api/say", {"text": "yes"}, **jarvis.key, Tailscale_User_Login="stranger@example.com")[0] == 403
    assert not app.sent
    jarvis.say("yes", X_Voice="off")
    assert app.sent == [("Mum", "pizza or burgers?"), ("Dad", "pizza or burgers?")]


def test_group_send_cannot_be_approved_by_another_paired_phone(jarvis):
    from test_messages import chat

    phone = jarvis.brain.phone
    app = jarvis.brain.actions.messages.whatsapp
    app.chats = [chat(n, "Old", at="10:00") for n in ("Mum", "Dad")]
    app.send = lambda n, t: app.sent.append((n, t)) or "sent"
    assert "Shall I send" in " ".join(words(jarvis.say("Ask Mum and Dad: tea or juice?", X_Voice="off")))
    other = "Bearer " + phone.let_in(phone.new_code(), "iPhone")
    status, body, _ = ask(phone, "POST", "/api/say", {"text": "yes"}, Authorization=other, X_Voice="off")
    assert status == 200 and b"Nothing sent" in body
    assert not app.sent and not jarvis.brain.actions.awaiting()


def test_question_readback_stays_with_the_pairing_that_asked(jarvis):
    from test_messages import chat

    brain = jarvis.brain
    app = brain.actions.messages.whatsapp
    app.chats = [chat(n, "Old", at="10:00") for n in ("Mum", "Dad")]
    assert "lemonade" in " ".join(words(jarvis.say("Ask Mum and Dad: tea or lemonade?", X_Voice="off")))
    wait = brain.actions.pending
    other = "Bearer " + brain.phone.let_in(brain.phone.new_code(), "iPhone")
    status, body, _ = ask(brain.phone, "POST", "/api/say", {"text": "Are you sure?"}, Authorization=other, X_Voice="off")
    assert status == 200 and b"lemonade" not in body
    before = brain.phone.picture()["n"]
    assert "lemonade" in " ".join(words(jarvis.say("Are you sure?", X_Voice="off")))
    status, replay, _ = ask(brain.phone, "GET", f"/api/state?after={before}", Authorization=other)
    assert status == 200 and b"Are you sure?" in replay and b"lemonade" not in replay
    assert brain.actions.pending is wait and not wait.parked and not app.sent
