"""What he says by himself, on the user's phone when they have left the computer. Nothing here reaches Apple."""
import base64
import http.server
import json
import threading
import time
import types

import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import encode_dss_signature
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.hashes import SHA256
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from test_phone import NAME, Card, ask, connected, jarvis, line, phone  # noqa: F401 (fixtures)
from test_shared import linked, two  # noqa: F401 (fixtures)

import jarvis.main as jmain
from jarvis import phone_alerts as pa
from jarvis.conversation import Conversation, unkept
from jarvis.headsup import HeadsUp

APPLE = "https://web.push.apple.com/"


class Handset:
    """A phone's browser: what it gives to be reached by, and reading what comes."""

    def __init__(self, name="one"):
        self.key, self.auth = ec.generate_private_key(ec.SECP256R1()), b"0123456789abcdef"
        self.gives = {"endpoint": APPLE + name, "expirationTime": None, "keys": {"p256dh": pa._b64(pa._open_half(self.key)), "auth": pa._b64(self.auth)}}

    def reads(self, body):
        salt, size, theirs, sealed = body[:16], body[20], body[21:86], body[86:]
        assert size == 65 and int.from_bytes(body[16:20], "big") == 4096 and len(body) <= 4096

        def derived(n, salt, info, secret):
            return HKDF(SHA256(), n, salt, info).derive(secret)
        secret = derived(32, self.auth, b"WebPush: info\0" + pa._open_half(self.key) + theirs, self.key.exchange(ec.ECDH(), ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), theirs)))
        plain = AESGCM(derived(16, salt, b"Content-Encoding: aes128gcm\0", secret)).decrypt(derived(12, salt, b"Content-Encoding: nonce\0", secret), sealed, None)
        return json.loads(plain.rstrip(b"\0")[:-1])


class Post:
    """Apple's end."""

    def __init__(self, answer=201):
        self.sent, self.answer = [], answer

    def __call__(self, url, body, headers):
        self.sent.append((url, body, headers))
        return self.answer(url) if callable(self.answer) else (self.answer, "")

    def words(self, handset):
        return [handset.reads(b)["notification"]["body"] for u, b, _ in self.sent if u == handset.gives["endpoint"]]


def until(done, seconds=3):
    end = time.time() + seconds
    while not done() and time.time() < end:
        time.sleep(0.01)
    assert done()


def allowed(p, post=None, handset=None, key=None):
    """A phone that takes alerts, with the first one ("this is how I'll reach you") out of the way."""
    key, handset, p.alerts.post = key or connected(p), handset or Handset(), post or p.alerts.post
    p.alerts.post = p.alerts.post if isinstance(p.alerts.post, Post) else Post()
    before = len(p.alerts.post.sent)
    assert ask(p, "POST", "/api/alerts", handset.gives, **key)[0] == 200
    until(lambda: len(p.alerts.post.sent) > before)
    p.alerts.post.sent.clear()
    return key, handset, p.alerts.post


# ---------- the envelope ----------
def test_the_example_in_the_standard():
    """RFC 8291, section 5."""
    d = pa._bytes
    key = ec.derive_private_key(int.from_bytes(d("yfWPiYE-n46HLnH0KqZOF1fJJU3MYrct3AELtAQ-oRw"), "big"), ec.SECP256R1())
    theirs = d("BCVxsr7N_eNgVRqvHtD0zTZsEc6-VV-JvLexhqUzORcxaOzi6-AYWXvTBHm4bjyPjs7Vd8pZGH6SRpkNtoIAiw4")
    assert pa._b64(pa.sealed(b"When I grow up, I want to be a watermelon", theirs, d("BTBZMqHH6r4Tts7J_aSIgg"), 0, key=key, salt=d("DGv6ra1nlYgDCS1FRnbzlw"))) == (
        "DGv6ra1nlYgDCS1FRnbzlwAAEABBBP4z9KsN6nGRTbVYI_c7VJSPQTBtkgcy27mlmlMoZIIgDll6e3vCYLocInmYWAmS6TlzAC8wEqKK6PBru3jl7A_"
        "yl95bQpu6cVPTpK4Mqgkf1CXztLVBSt2Ks3oZwbuwXPXLWyouBWLVWGNWQexSgSxsj_Qulcy4a-fN")


def test_apple_learns_nothing_about_the_user_or_what_was_said(phone):
    _, handset, post = allowed(phone)
    assert phone.alerts.send("A reminder, sir: call mum.") and phone.alerts.send("x" * 5000) and phone.alerts.send("مراجعة الفيزياء " * 60)
    assert len({len(b) for _, b, _ in post.sent}) == 1  # not even how long it is
    url, body, headers = post.sent[0]
    seen = url + body.decode("latin-1") + json.dumps(headers)
    assert handset.reads(body)["notification"] == {"title": "Jarvis", "body": "A reminder, sir: call mum.", "navigate": f"https://{NAME}:7443/", "lang": "en"}
    leave, key = headers["Authorization"].removeprefix("vapid t=").split(", k=")
    head, claims, signed = leave.split(".")
    said = json.loads(pa._bytes(claims))
    assert said["aud"] == "https://web.push.apple.com" and said["sub"] == pa.SUBJECT and 3600 < said["exp"] - time.time() < 86400
    for private in ("mum", "example.com:", NAME, "me@example.com"):
        assert private not in seen + pa._bytes(claims).decode()
    raw = pa._bytes(signed)
    ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), pa._bytes(key)).verify(
        encode_dss_signature(int.from_bytes(raw[:32], "big"), int.from_bytes(raw[32:], "big")), f"{head}.{claims}".encode(), ec.ECDSA(SHA256()))
    assert json.loads(ask(phone, "GET", "/api/state", **_)[1])["alerts"] == key  # the one the phone was given
    assert len({h["Authorization"] for *_, h in post.sent}) == 1  # Apple wants it kept for a while


def test_it_goes_out_as_a_real_request():
    got = {}

    class Server(http.server.BaseHTTPRequestHandler):
        def do_POST(self):
            got.update(self.headers, body=self.rfile.read(int(self.headers["Content-Length"])))
            self.send_response(int(self.path[1:]))
            self.send_header("Content-Length", "2")
            self.end_headers()
            self.wfile.write(b"no")

        def log_message(self, *a):
            pass
    s = http.server.HTTPServer(("127.0.0.1", 0), Server)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    at = f"http://127.0.0.1:{s.server_address[1]}/"
    assert pa._post(at + "201", b"abc", {"TTL": "60"}) == (201, "") and got["Ttl" if "Ttl" in got else "TTL"] == "60" and got["body"] == b"abc"
    assert pa._post(at + "410", b"abc", {}) == (410, "no")
    s.shutdown()
    s.server_close()
    assert pa._post(at + "201", b"abc", {})[0] == 0


# ---------- which phones ----------
@pytest.mark.parametrize("to", ["https://192.168.1.1/x", "http://web.push.apple.com/x", "https://web.push.apple.com.evil.com/x", "https://evilpush.apple.com/x",
                                "https://web.push.apple.com@evil.com/x", "https://web.push.apple.com:8443/x", "file:///etc/passwd", ""])
def test_he_only_calls_the_servers_phones_use(phone, to):
    key, h = connected(phone), Handset()
    phone.alerts.post = Post()
    assert ask(phone, "POST", "/api/alerts", {**h.gives, "endpoint": to}, **key)[0] == 400
    assert ask(phone, "POST", "/api/alerts", {**h.gives, "keys": {"p256dh": "AAAA", "auth": "AAAA"}}, **key)[0] == 400
    assert not phone.alerts.ready() and not phone.alerts.post.sent


def test_only_a_phone_that_is_let_in_can_ask_for_them(phone):
    connected(phone)
    assert ask(phone, "POST", "/api/alerts", Handset().gives)[0] == 401
    assert not phone.alerts.ready()


def test_one_phone_and_the_one_used_last(phone):
    first, a, post = allowed(phone)
    second, b, _ = allowed(phone, handset=Handset("two"))
    phone.alerts.send("one")
    assert (post.words(a), post.words(b)) == ([], ["one"])
    ask(phone, "POST", "/api/say", {"text": "hello"}, **first)
    phone.alerts.send("two")
    assert (post.words(a), post.words(b)) == (["two"], ["one"])
    assert first and second


def test_the_same_phone_let_in_again_is_told_once(phone):
    _, h, post = allowed(phone)
    again = connected(phone)
    assert ask(phone, "POST", "/api/alerts", h.gives, **again)[0] == 200
    time.sleep(0.05)
    assert post.sent == [] and sum("push" in p for p in phone.phones) == 1
    assert "push" in phone.phones[-1]


def test_a_phone_that_took_it_back_is_forgotten_and_the_next_one_tried(phone):
    _, a, _ = allowed(phone)
    _, b, post = allowed(phone, handset=Handset("two"))
    post.answer = lambda url: (410, "Unregistered") if url.endswith("two") else (201, "")
    assert phone.alerts.send("hello") and post.words(a) == ["hello"]
    assert ["push" in p for p in phone.phones] == [True, False]


def test_after_trouble_he_speaks_for_a_while(phone):
    _, h, post = allowed(phone)
    now = [time.time()]
    phone.alerts.clock, phone.alerts.left = lambda: now[0], lambda: True
    post.answer = 0
    assert phone.alerts.takes() and not phone.alerts.send("x") and not phone.alerts.takes()
    now[0] += pa.AFTER_TROUBLE + 1
    assert phone.alerts.takes()


def test_kept_over_a_restart_and_gone_once_disconnected(tmp_path, phone):
    allowed(phone)
    key = phone.alerts.offered()
    again = line(tmp_path)
    assert again.alerts.ready() and again.alerts.offered() == key
    phone.disconnect()
    assert not phone.alerts.ready() and not line(tmp_path).alerts.ready()


def test_by_voice(phone):
    said = phone.alerts.handle
    assert "No phone is connected" in said("Test my phone alerts.")
    key = connected(phone)
    assert "Turn on alerts" in said("send my reminders to my phone when I'm out")
    _, h, post = allowed(phone, key=key)
    assert said("Send me a test notification on my phone").startswith("Sent") and "test" in post.words(h)[0]
    assert said("are my alerts on for my phone?").startswith("Yes")
    assert "No more alerts" in said("Stop sending alerts to my phone")
    assert not phone.alerts.ready() and phone.alerts.offered() == "" and "are off" in said("test my phone alerts")
    assert "go to your phone" in said("send my alerts to my phone") and phone.alerts.ready()
    post.answer = 403
    assert "couldn't" in said("test my phone alerts")
    for other in ("send this to my phone", "remind me on my phone to call mum at 5", "stop the WhatsApp heads-ups", "what alerts do I have"):
        assert said(other) is None


def test_the_worker_is_served_and_says_what_came(phone):
    connected(phone)
    status, body, headers = ask(phone, "GET", "/sw.js")
    assert status == 200 and headers["Content-Type"].startswith("text/javascript") and b"showNotification" in body


# ---------- who hears it ----------
class Room:
    interruptible, last_interrupted = False, False

    def __init__(self):
        self.said = []

    def say(self, text, *a):
        self.said.append(text)


@pytest.fixture
def out(tmp_path, monkeypatch):
    """Jarvis with a phone that takes alerts. idle: how long the mouse has been still."""
    monkeypatch.setattr(jmain, "_last_request", [time.time() - 86400])
    monkeypatch.setattr(jmain, "_last_phone", [0.0])
    monkeypatch.setattr(jmain, "ALARM_GAP", 0.05)
    it = types.SimpleNamespace(idle=3600.0, phone=line(tmp_path), room=Room(), shown=[])
    monkeypatch.setattr("jarvis.headsup.idle_seconds", lambda: it.idle)
    it.phone.stage = Card()
    _, it.handset, it.post = allowed(it.phone)
    it.brain = types.SimpleNamespace(phone=it.phone, stage=None, gaming=None, history=Conversation(8), log=types.SimpleNamespace(write=lambda *a, **k: None))
    it.phone.alerts.left = lambda: jmain._gone(it.brain)
    bus = jmain.NullBus()
    bus.publish = lambda event, **d: it.shown.append((event, d.get("text")))
    it.announce = jmain.announcer(it.brain, it.room, bus)
    it.sent = lambda: it.post.words(it.handset)
    yield it
    it.phone.close()


def test_away_it_goes_to_the_phone_and_the_room_stays_quiet(out):
    out.announce("A reminder, sir: call mum.")
    assert out.sent() == ["A reminder, sir: call mum."] and out.room.said == []
    assert ("reply", "A reminder, sir: call mum.") in out.shown and not any(e == "alert" for e, _ in out.shown)  # to be read, with no sound
    assert "call mum" in out.brain.history.last()


def test_here_it_is_said_and_the_phone_stays_quiet(out):
    out.idle = 20.0
    out.announce("Time's up, sir.")
    assert out.sent() == [] and out.room.said == ["Time's up, sir."]


def test_one_they_are_waiting_for_buzzes_the_phone_while_they_are_here(out):
    out.idle = 20.0
    out.announce("Your match is ready, sir.", buzz=True)
    assert out.sent() == ["Your match is ready, sir."] and out.room.said == ["Your match is ready, sir."]


def test_an_alarm_sounds_here_too(out):
    out.announce("It's 7:00 AM, sir. This is your alarm.", alarm=True)
    until(lambda: len(out.room.said) == jmain.ALARM_TIMES)
    assert len(out.sent()) == 1


def test_one_that_cant_be_sent_is_said(out):
    out.post.answer = 503
    out.announce("Time's up, sir.")
    assert out.room.said == ["Time's up, sir."]


def test_one_that_would_have_waited_still_does(out, monkeypatch):
    out.post.answer = 0
    monkeypatch.setattr(jmain.time, "sleep", lambda s, real=time.sleep: real(min(s, 0.02)))
    out.announce("Your research is ready, sir.", keep=True)
    time.sleep(0.1)
    assert out.room.said == []
    out.idle = 0.0
    until(lambda: out.room.said == ["Your research is ready, sir."])


def test_what_others_wrote_is_not_on_the_locked_screen(out):
    out.announce(f"Mr Tamer has emailed you, about {unkept('your grade')}.", short="An email you were waiting for is here, sir.")
    assert out.sent() == ["An email you were waiting for is here, sir."]
    assert any("your grade" in (t or "") for _, t in out.shown)  # his own page has it


def test_none_says_what_it_is_about_when_set_so(out):
    out.phone.alerts.words = False
    out.announce("A reminder, sir: see the doctor.")
    assert "doctor" not in out.sent()[0] and "Open me" in out.sent()[0]


def test_who_has_gone(out):
    gone = lambda: jmain._gone(out.brain)  # noqa: E731
    assert gone()
    out.brain.gaming = types.SimpleNamespace(playing="GTA")  # with a controller
    assert not gone()
    out.phone.used_at = time.time()  # but if they have used their phone since
    assert gone()
    out.brain.gaming, out.idle = None, 2.0
    assert gone()  # what moved the mouse was him, doing what the phone asked
    out.phone.used_at, out.idle = time.time() - 60, 2.0
    assert not gone()  # and this is them
    out.brain.stage = types.SimpleNamespace(lock=types.SimpleNamespace(up=True))
    assert gone()
    jmain._last_request[0] = time.time()
    assert not gone()


def test_schoolwork_goes_to_the_phone_instead_of_waiting():
    from datetime import datetime, timedelta

    now, phone = datetime(2026, 12, 23, 19, 5), [False]
    h = HeadsUp(due_items=lambda: [{"id": "1", "title": "Lab report", "due": now + timedelta(hours=20)}], now=lambda: now, away=lambda: True, muted=lambda: True, phone=lambda: phone[0])
    assert h.school_line() is None
    phone[0] = True
    assert "Lab report" in h.school_line()


def test_whatsapp_waits_and_email_goes(out, monkeypatch):
    watcher = lambda: types.SimpleNamespace(run=lambda: None)  # noqa: E731
    chats, mail = watcher(), watcher()
    actions = types.SimpleNamespace(messages=types.SimpleNamespace(chats=types.SimpleNamespace(alerts=chats)), mail_alerts=mail, awaiting=lambda: False)
    b = out.brain
    b.actions, b.quizzing, b.dictation, b.focus, b.cfg = actions, lambda: False, None, None, types.SimpleNamespace(raw={})
    jmain._offered.clear()
    jmain._watch_messages(b, out.room, jmain.NullBus(), out.announce)
    for out.idle in (400.0, 3600.0):
        assert chats.quiet() and not mail.quiet()
    mail.say("Mr Tamer has emailed you.", "Mr Tamer emailed the user")
    assert "Tamer" not in out.sent()[0] and out.room.said == [] and not jmain._offered.is_set()
    out.phone.alerts.on = False
    assert chats.quiet() and mail.quiet()
    out.idle = 0.0
    assert not chats.quiet() and not mail.quiet()


# ---------- two computers ----------
def test_once_both_are_left_the_one_with_the_phone_sends_it(linked):  # noqa: F811
    w = linked
    w.pc.shared.phone = lambda: True
    w.pc.used, w.mac.used = w.t - 1000, w.t - 500  # the Mac was used last, but has no way to the phone
    w.go(120)
    w.pc.reminders.handle("remind me to call mum in 10 minutes")
    w.go(700)
    assert [c for c, _ in w.said] == ["pc"]


def test_someone_at_the_mac_is_told_there(linked):  # noqa: F811
    w = linked
    w.pc.shared.phone = lambda: True
    w.go(120)
    w.pc.reminders.handle("remind me to call mum in 10 minutes")
    for _ in range(14):
        w.mac.used = w.t
        w.go(50)
    assert [c for c, _ in w.said] == ["mac"]


# ---------- an iPad next to the phone ----------
def with_ipad(p):
    first, a, _ = allowed(p)
    second, b, post = allowed(p, handset=Handset("two"))
    next(x for x in p.phones if x["push"]["to"].endswith("two"))["name"] = "iPad"
    post.sent.clear()
    return a, b, post, second


def test_the_phone_comes_before_an_ipad_even_when_that_was_used_last(phone):
    a, b, post, key = with_ipad(phone)
    phone.in_use(key["Authorization"].split()[1])
    phone.alerts.send("one")
    assert (post.words(a), post.words(b)) == (["one"], [])
    post.answer = lambda url: (0, "") if url.endswith("one") else (201, "")
    assert phone.alerts.send("two") and post.words(b) == ["two"]


def test_an_ipad_by_voice(phone, tmp_path):
    a, b, post, _ = with_ipad(phone)
    said = phone.alerts.handle
    assert "Only when I can't get one to your phone" in said("are my alerts on for my iPad?")
    assert said("send me a test alert on my iPad").endswith("on your iPad now.") and post.words(a) == [] and len(post.words(b)) == 1
    assert "go to your iPad" in said("send my alerts to my iPad")
    phone.alerts.send("one")
    assert post.words(a) == [] and post.words(b)[-1] == "one" and line(tmp_path).alerts.first == "pad"
    assert "send them to your phone" in said("stop sending alerts to my iPad")
    phone.alerts.send("two")
    assert post.words(a) == ["two"] and phone.alerts.ready() and line(tmp_path).alerts.off == {"pad"}
    assert "say them here" in said("stop sending alerts to my phone") and not phone.alerts.ready() and not phone.alerts.on


def test_an_ipad_is_not_asked_to_take_them_when_the_phone_does(phone):
    connected(phone)
    phone.phones[0]["name"] = "iPad"
    mark = phone.phones[0]["key"]
    assert phone.alerts.offered(mark)
    allowed(phone)
    assert phone.alerts.offered(mark) == "" and "send my alerts to my iPad" in phone.alerts.handle("test my iPad alerts")
    phone.alerts.handle("send my alerts to my iPad")
    assert phone.alerts.offered(mark)


def test_switched_off_before_there_were_ipads_is_still_off(phone):
    phone.alerts.load({"on": False, "key": ""})
    assert phone.alerts.off == {"phone", "pad"} and not phone.alerts.on
