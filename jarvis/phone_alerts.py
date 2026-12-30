"""What Jarvis says by himself (a reminder, a timer, an event about to start), on the user's phone when they have left the computer.

It goes out as a web push, which an iPhone takes from a page on its home screen (iOS 16.4 and later). That costs nothing
and needs no account, but it does pass through the phone maker's own server, as every notification does. So:
- What it says is encrypted here for that one phone (RFC 8291). Apple sees that something came, and when, and not what:
  every alert is padded to the same length, and nothing in it or around it says whose it is.
- Someone may be looking at the locked phone. An alert made of what other people wrote says only that something came; the
  rest is on Jarvis's own page, which opens for this phone alone. `phone.alert_text: false` does that to all of them.
- An alert goes to one place. At the computer, he says it there. Away from it, it goes to the phone used last (before an
  iPad, which mostly stays at home, unless it was asked for there) and he keeps quiet, unless it couldn't be sent. Only an alarm does both, as a phone on silent wakes nobody.
What someone writes on WhatsApp is not sent: the phone has WhatsApp, and has already said so. When he does what is main.py's (announcer)."""
from __future__ import annotations

import base64
import json
import os
import re
import threading
import time
import urllib.error
import urllib.request
from urllib.parse import urlsplit

from .personality import normalize

LEFT_AFTER = 5 * 60        # seconds without the mouse, the keyboard or a request before they count as gone
OWN_DOING = 5.0            # after something asked from the phone: this long, what moves the mouse here is him
SAME_LENGTH = 2048         # bytes, of every alert before it is encrypted
MOST_WORDS = 400
KEEP_TRYING = 12 * 3600    # seconds Apple holds on to one while the phone is off
PASS_LASTS, PASS_RENEWED = 12 * 3600, 6 * 3600  # Apple takes at most a day, and wants it kept for an hour or more
PATIENCE = 6.0
AFTER_TROUBLE = 300.0      # seconds he goes back to speaking after none could be sent
# Who may be sent to. The address comes from the phone, and Jarvis shouldn't be made to call just any computer.
SERVERS = re.compile(r"(?:[a-z0-9-]+\.)*push\.apple\.com|fcm\.googleapis\.com|updates\.push\.services\.mozilla\.com|(?:[a-z0-9-]+\.)*notify\.windows\.com")
# Apple insists on an address to write to if something is wrong. This one is nobody's, so it says nothing about the user.
SUBJECT = "mailto:jarvis@example.com"

_PHONE = r"(?:i ?phone|phone|mobile(?: phone)?|cell ?phone|i ?pad|tablet)"
_ONE = r"(?:my |your |the |all |any |all my |all your )?(?:alerts?|notifications?|reminders?|timers?|heads ?ups?)"
_THEM = rf"{_ONE}(?:(?:,| and|, and) {_ONE})*"
_TO = rf"(?:to|on|for|from) (?:my |the )?{_PHONE}"
_WHEN = r"(?: when(?:ever)? i(?:'?m| am) (?:away|out|not (?:here|home|there|at (?:the|my) (?:computer|pc|desk|mac))))?"
_ON = re.compile(rf"(?:(?:please |can you |could you |start )*(?:send|sending|push|pushing|forward|give|get|show|put)(?: me)? {_THEM} {_TO}|(?:turn|switch) (?:on |back on ){_THEM} {_TO}|(?:turn|switch) {_THEM} (?:back )?on (?:for|on) (?:my |the )?{_PHONE}|"
                 rf"(?:please |can you |could you )*(?:alert|notify) me on my {_PHONE}|(?:turn|switch) on (?:my )?{_PHONE} (?:alerts?|notifications?)){_WHEN}(?: again)?(?: please)?")
_OFF = re.compile(rf"(?:please )?(?:(?:stop|don't|no more|quit)(?: sending| send| pushing| push| giving| give)?(?: me)? {_THEM} {_TO}|(?:turn|switch) off {_THEM} {_TO}|(?:turn|switch) {_THEM} off (?:for|on) (?:my |the )?{_PHONE}|"
                  rf"(?:stop|don't) (?:alerting|notifying|alert|notify) me on my {_PHONE}|(?:turn|switch) off (?:my )?{_PHONE} (?:alerts?|notifications?)){_WHEN}(?: any ?more)?(?: please)?")
_TEST = re.compile(rf"(?:please |can you )*(?:test (?:my |the )?{_PHONE} (?:alerts?|notifications?)|test (?:the |my )?(?:alerts?|notifications?) {_TO}|(?:send|push)(?: me)? a test(?: alert| notification)? {_TO}|"
                   rf"(?:send|push)(?: me)? a test (?:alert|notification)|send (?:me )?an? (?:alert|notification) {_TO})(?: please)?")
_STATUS = re.compile(rf"(?:(?:are|is|do|will|can) ){_THEM} (?:(?:turned |switched )?on|go(?:ing)?|come|sent|work(?:ing)?|coming) {_TO}{_WHEN}|(?:do|will|are) you (?:send|sending)(?: me)? {_THEM} {_TO}{_WHEN}|(?:are|is) (?:my )?{_PHONE} (?:alerts?|notifications?) (?:on|working)")


KINDS = ("phone", "pad")


def _kind(phone: dict) -> str:
    return "pad" if phone.get("name") in ("iPad", "tablet") else "phone"


def _b64(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode("ascii")


def _bytes(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


# ---------- the envelope ----------
def _curve():
    from cryptography.hazmat.primitives.asymmetric import ec  # not at the top: without it he only loses this

    return ec


def _open_half(key) -> bytes:
    from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

    return key.public_key().public_bytes(Encoding.X962, PublicFormat.UncompressedPoint)


def sealed(words: bytes, theirs: bytes, auth: bytes, length: int = SAME_LENGTH, *, key=None, salt: bytes | None = None) -> bytes:
    """`words` so that only the phone with that key can read them (RFC 8291, in one record). key and salt: new each time, but for a test."""
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    from cryptography.hazmat.primitives.hashes import SHA256
    from cryptography.hazmat.primitives.kdf.hkdf import HKDF

    ec = _curve()
    key, salt = key or ec.generate_private_key(ec.SECP256R1()), salt or os.urandom(16)
    ours = _open_half(key)

    def derived(size: int, salt: bytes, info: bytes, secret: bytes) -> bytes:
        return HKDF(SHA256(), size, salt, info).derive(secret)
    secret = derived(32, auth, b"WebPush: info\0" + theirs + ours, key.exchange(ec.ECDH(), ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), theirs)))
    body = AESGCM(derived(16, salt, b"Content-Encoding: aes128gcm\0", secret)).encrypt(
        derived(12, salt, b"Content-Encoding: nonce\0", secret), words + b"\2" + b"\0" * max(0, length - len(words)), None)
    return salt + (4096).to_bytes(4, "big") + bytes([len(ours)]) + ours + body


def _pass(key, server: str, until: float) -> str:
    """Says to `server` that this comes from whoever the phone allowed (RFC 8292)."""
    from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature
    from cryptography.hazmat.primitives.hashes import SHA256

    ec = _curve()
    said = ".".join(_b64(json.dumps(part, separators=(",", ":")).encode()) for part in
                    ({"typ": "JWT", "alg": "ES256"}, {"aud": server, "exp": int(until), "sub": SUBJECT}))
    r, s = decode_dss_signature(key.sign(said.encode("ascii"), ec.ECDSA(SHA256())))
    return f"vapid t={said}.{_b64(r.to_bytes(32, 'big') + s.to_bytes(32, 'big'))}, k={_b64(_open_half(key))}"


def _post(url: str, body: bytes, headers: dict) -> tuple[int, str]:
    """(the answer's number, what went wrong). 0 when there was no answer."""
    try:
        with urllib.request.urlopen(urllib.request.Request(url, body, headers, method="POST"), timeout=PATIENCE) as r:
            return r.status, ""
    except urllib.error.HTTPError as e:
        return e.code, e.read(300).decode("utf-8", "replace")
    except (OSError, ValueError) as e:
        return 0, e.__class__.__name__


def address(d) -> dict | None:
    """What a phone's browser gave to reach it by, if it is what it should be."""
    try:
        to, keys = str(d["endpoint"]), d["keys"]
        at, theirs, auth = urlsplit(to), _bytes(str(keys["p256dh"])), _bytes(str(keys["auth"]))
        if at.scheme != "https" or at.port not in (None, 443) or at.username or not SERVERS.fullmatch(at.hostname or "") or len(to) > 1000 or len(auth) != 16:
            return None
        ec = _curve()
        ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), theirs)
        return {"to": to, "key": _b64(theirs), "auth": _b64(auth)}
    except (KeyError, TypeError, ValueError, ImportError):
        return None


# ---------- sending ----------
class PhoneAlerts:
    def __init__(self, phone, words: bool = True, post=_post, clock=time.time):
        """phone: the Phone (phone.py) that knows which phones there are, and keeps what is kept.
        words: whether an alert says what it is about."""
        self.phone, self.words, self.post, self.clock = phone, words, post, clock
        self.off: set[str] = set()     # where the user has switched them off: "phone", "pad"
        self.first = "phone"           # which of the two is tried first
        self.on_it = lambda: ""        # which of the two he is on, if he was called over there (follow.py): that one goes first. Set by main
        self.left = lambda: False      # whether the user has gone from this computer. Set by main
        self._private = ""             # what he signs with, made the first time it is needed
        self._key = None
        self._passes: dict[str, tuple[float, str]] = {}
        self._trouble = 0.0            # until when he speaks instead, as sending failed
        self._lock = threading.Lock()

    # ---------- what is kept, in the phone's file ----------
    def load(self, d: dict):
        self.off = {k for k in KINDS if k in (d.get("off") or ())} if d.get("on", True) else set(KINDS)
        self.first, self._private = "pad" if d.get("first") == "pad" else "phone", str(d.get("key", ""))

    def kept(self) -> dict:
        return {"on": self.on, "off": sorted(self.off), "first": self.first, "key": self._private}

    @property
    def on(self) -> bool:
        """Whether they go to any of them."""
        return self.off != set(KINDS)

    @on.setter
    def on(self, on: bool):
        self.off = set() if on else set(KINDS)

    def _signs(self):
        with self._lock:
            if self._key is None:
                ec = _curve()
                try:
                    self._key = ec.derive_private_key(int.from_bytes(_bytes(self._private), "big"), ec.SECP256R1())
                except ValueError:  # none yet
                    self._key = ec.generate_private_key(ec.SECP256R1())
                    self._private = _b64(self._key.private_numbers().private_value.to_bytes(32, "big"))
            return self._key

    def offered(self, mark: str = "") -> str:
        """The key the phone with this fingerprint needs to allow them, or "" when there is nothing to allow."""
        with self.phone._lock:
            mine = next((p for p in self.phone.phones if p["key"] == mark), {})
        kind = _kind(mine)
        if kind in self.off or kind == "pad" and self.first != "pad" and not mine.get("push") and any(_kind(p) == "phone" for p in self._phones()):
            return ""  # an iPad isn't asked to when the phone has them already
        try:
            return _b64(_open_half(self._signs()))
        except ImportError:
            return ""

    # ---------- which phones ----------
    def allow(self, mark: str, given) -> bool:
        """The phone whose key has this fingerprint says how to reach it."""
        at = address(given)
        if at is None:
            return False
        self._signs()  # kept along with it: what the phone allowed is this key
        with self.phone._lock:
            mine = next((p for p in self.phone.phones if p["key"] == mark), None)
            if mine is None:
                return False
            new = not any((p.get("push") or {}).get("to") == at["to"] for p in self.phone.phones)
            if mine.get("push") != at:
                for p in self.phone.phones:  # the same phone, let in a second time
                    if (p.get("push") or {}).get("to") == at["to"]:
                        del p["push"]
                mine["push"] = at
                self.phone._save()
        if new:
            self._trouble = 0.0
            threading.Thread(target=self._to, args=(mine, f"This is how I'll reach you when you're away from the computer, {self.phone.user}."), daemon=True).start()
        return True

    def _phones(self) -> list[dict]:
        """Those that take alerts, in the order they are tried: a phone before an iPad or the other way round, and of each the one used last."""
        with self.phone._lock:
            if getattr(getattr(self.phone, "guest", None), "on", False):
                return []
            there = [p for p in reversed(self.phone.phones) if p.get("push") and _kind(p) not in self.off]
        first = self.on_it() or self.first
        return sorted(there, key=lambda p: _kind(p) != first)

    def ready(self, kind: str = "") -> bool:
        """Whether one can be sent now. kind: to a "phone", or a "pad", and not just to any of them."""
        return bool(self.on and self.clock() >= self._trouble and any(kind in ("", _kind(p)) for p in self._phones()))

    def takes(self) -> bool:
        """Whether something said now should go to the phone."""
        return self.ready() and bool(self.left())

    # ---------- sending ----------
    def send(self, text: str, short: str = "", lasts: int = KEEP_TRYING, to: list[dict] | None = None, counts: bool = True) -> bool:
        """Whether a phone was sent it: one is enough. to: only these. counts: whether failing means that alerts are said here for a while. short: what to say where others may see it."""
        text = short or (text if self.words else f"I have something for you, {self.phone.user}. Open me to see it.")
        if any(self._to(p, text, lasts) for p in (self._phones() if to is None else to)[:3]):
            return True
        if counts:
            self._trouble = self.clock() + AFTER_TROUBLE
        return False

    def answered(self) -> bool:
        """What was asked with the iPhone's button or in the car is done. It goes to the phone, even when the rest goes to an
        iPad, as that is what they have with them. It only says that there is an answer, as anyone may be looking."""
        return self.send("", short=f"I have your answer, {self.phone.user}. Open me to see it.", to=[p for p in self._phones() if _kind(p) == "phone"])

    def _to(self, phone: dict, text: str, lasts: int = KEEP_TRYING) -> bool:
        push = phone.get("push")
        if getattr(getattr(self.phone, "guest", None), "on", False):
            return False
        if not push:
            return False
        if len(text) > MOST_WORDS:
            text = text[:MOST_WORDS].rsplit(" ", 1)[0] + "…"
        page = f"https://{self.phone.host}:{self.phone.port}/"
        # As an iPhone shows it by itself from 18.4 on. sw.js does the same for the rest.
        words = {"web_push": 8030, "notification": {"title": self.phone.name, "body": text, "navigate": page, "lang": "en"}}
        try:
            at = urlsplit(push["to"])
            code, why = self.post(push["to"], sealed(json.dumps(words, ensure_ascii=False).encode("utf-8"), _bytes(push["key"]), _bytes(push["auth"])),
                                  {"TTL": str(lasts), "Urgency": "high", "Content-Encoding": "aes128gcm", "Content-Type": "application/octet-stream",
                                   "Authorization": self._leave(f"{at.scheme}://{at.netloc}")})
        except Exception as e:  # nothing here may keep a reminder from being said
            code, why = 0, f"{e.__class__.__name__}: {e}"
        if 200 <= code < 300:
            return True
        print(f"(phone alerts: not sent, {code or 'no answer'} {why})")
        if self.phone.log:
            self.phone.log.write("phone_alert", failed=code, why=why[:200])
        if code in (404, 410):  # taken back on the phone, or the app is gone from it
            with self.phone._lock:
                if phone.get("push") == push:
                    del phone["push"]
                    self.phone._save()
        return False

    def _leave(self, server: str) -> str:
        now = self.clock()
        made, leave = self._passes.get(server, (0.0, ""))
        if not leave or not 0 <= now - made < PASS_RENEWED:
            leave = _pass(self._signs(), server, now + PASS_LASTS)
            self._passes[server] = now, leave
        return leave

    # ---------- by voice ----------
    def handle(self, text: str) -> str | None:
        """What to say to "send my reminders to my phone", "stop sending alerts to my phone" and the like, else None."""
        t, user = normalize(text), self.phone.user
        kind = "pad" if (pad := re.search(r"\bi ?pad|\btablet", t)) else "phone"
        called = "phone" if not pad else "tablet" if pad[0] == "tablet" else "iPad"
        mine = lambda: [p for p in self._phones() if _kind(p) == kind]
        if _ON.fullmatch(t):
            self._switch(kind, True)
            return f"Very good, {user}. When you're away from the computer, my alerts go to your {called}." if mine() else self._how(kind, called)
        if _OFF.fullmatch(t):
            self._switch(kind, False)
            other = "phone" if pad else "iPad"
            return f"No more alerts on your {called}, {user}. I'll {f'send them to your {other}' if self._phones() else 'say them here'}."
        if _TEST.fullmatch(t):
            there = mine() if re.search(_PHONE, t) else self._phones()
            if not there:
                return self._how(kind, called)
            self._trouble = 0.0
            called = "iPad" if _kind(there[0]) == "pad" and not pad else called
            return f"Sent, {user}. It should be on your {called} now." if self.send(f"This is a test, {user}. Nothing needs doing.", to=there) else \
                f"I couldn't get one to your {called}, {user}. Open me on it, and see that alerts are still on there."
        if _STATUS.fullmatch(t):
            if not mine():
                return self._how(kind, called)
            if _kind(self._phones()[0]) != kind:
                return f"Only when I can't get one to your {'phone' if pad else 'iPad'}, {user}. Say, send my alerts to my {called}, and it comes first."
            return f"Yes, {user}. When you're away from the computer, my alerts go to your {called} instead."
        return None

    def _how(self, kind: str = "phone", called: str = "phone") -> str:
        user = self.phone.user
        if kind in self.off:
            return f"Alerts on your {called} are off, {user}. Say, send my alerts to my {called}."
        if not any(_kind(p) == kind for p in self.phone.phones):
            return f"No {called} is connected yet, {user}. Say connect my {called} first."
        if kind == "pad" and self.first != "pad" and self._phones():
            return f"They go to your phone, {user}. Say, send my alerts to my {called}, if you'd rather have them there."
        return f"Your {called} hasn't allowed that yet, {user}. Open me from its home screen, and tap Turn on alerts."

    def _switch(self, kind: str, on: bool):
        with self.phone._lock:
            self.off = self.off - {kind} if on else self.off | {kind}
            if on:
                self.first = kind
            elif self.first == kind:
                self.first = "phone"
            if self.phone.host:
                self.phone._save()
