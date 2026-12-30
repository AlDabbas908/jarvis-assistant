"""The user's phone as a trackpad and keyboard for this computer: "use my phone as a remote".

A phone that can move the mouse and type can do anything here, so being connected (phone.py) isn't enough:
- It is turned on at this computer, by the user. "Use my phone as a remote" puts a code on this screen, and the phone it is typed on is the one
  that may. No other phone, and nothing on the phone itself, can turn it on.
- Each time, the phone asks for its owner: Face ID, Touch ID or its passcode, through a passkey. What is kept here is only the
  half that checks it. So a phone that was lost, or lent with his page open, isn't enough. A phone that has no passkeys gets a new code on
  this computer's screen each time instead: whoever can read that could reach the mouse too.
- It is over after a few minutes without a touch, soon after the page is put away, at once with Esc on this computer, and with "stop the remote" or
  "disconnect my phone".
- While it is used, this computer says so on top of everything else, and his window as long as it could be.
- It isn't the user at this computer. What is clicked or typed in his own window through it is refused (at_it, asked by hud/__init__.py), as some
  answers only count from someone who is here. It is shut out of terminals and password managers, as he is himself, and it does nothing while he
  guards the computer, on a lock screen, or in a game with an anti-cheat.

Play, skip and volume need none of that: a connected phone can ask him for those anyway."""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import math
import re
import secrets
import threading
import time

from . import own_hand
from .actions.pc import KEYS, ActionError
from .actions.screen import COMMAND_LINE, OFF_LIMITS
from .mac import IS_MAC
from .personality import normalize
from .phone_hands import ONLY_THERE

IDLE = 300.0          # seconds without a touch, and it is over
PUT_AWAY = 60.0       # and after the page was put away: long enough to answer a message
STRIP = 8.0           # how long the words over the other windows stay after the last touch, so that they aren't over a film
CODE_SECONDS, CODE_TRIES, CODE_EVERY = 300.0, 5, 15.0
ASK_SECONDS = 300.0   # how long what a passkey is to sign is good for. It is signed once
FRESH = 300.0         # after the right code: in which the phone may make its passkey
LET_GO = 1.5          # a button that is held is let go if nothing is heard of the phone for so long
MOST_ACTS, MOST_LETTERS, PIECE = 60, 500, 20
WATCH = 0.05
MEDIA = {"play_pause", "next", "previous", "up", "down", "mute"}
LOUDER = 4            # percent at a press
MODS = ("ctrl", "alt", "shift", "win")
PLAIN = {"enter", "tab", "esc", "backspace", "delete", "space", "up", "down", "left", "right", "home", "end", "pageup", "pagedown"} | {f"f{n}" for n in range(1, 13)}
WIN_WITH = {"d", "e", "i", "l", "m", "tab", "left", "right", "up", "down"}  # not R or X, which run any command, nor H, U or O: what is said or clicked there comes later, and from nobody
COMPUTER = "Mac" if IS_MAC else "computer"

_PHONE = r"(?:i ?phone|phone|mobile|i ?pad|tablet)"
_PC = r"(?:(?:this|my|the) )?(?:computer|pc|mac|laptop|mouse(?: and (?:the )?keyboard)?|screen)"
_ROLE = r"(?:remote(?: control)?|track ?pad|touch ?pad|mouse|keyboard)"
_POLITE = re.compile(r"^(?:(?:please|can you|could you|will you|i want to|i'd like to|let me|can i|could i) )+|(?: (?:please|now))+$")
_USE = re.compile(rf"(?:use|make|turn|set up) (?:my |this |the )?{_PHONE}(?: up)? (?:(?:as|into|be|to be) (?:a |my |the )?|(?:a |the )){_ROLE}(?: (?:for|of) {_PC})?|"
                  rf"(?:let|allow) (?:my |this |the )?{_PHONE} (?:to )?(?:control|work|use|move) {_PC}|"
                  rf"(?:control|use|work|move) {_PC} (?:from|with|on|using) (?:my |this |the )?{_PHONE}|"
                  rf"(?:open|show|start|set up|turn on)(?: me)? (?:the |my )?(?:{_PHONE} remote|remote(?: control)?)(?: on (?:my |this |the )?{_PHONE})?")
_END = re.compile(rf"(?:stop|end|close|quit|turn off) (?:the |my )?(?:{_PHONE} )?remote(?: control)?|stop (?:my |the |this )?{_PHONE} (?:from )?(?:controlling|working|using|moving) {_PC}|(?:the )?remote off")
_FORGET = re.compile(rf"(?:don't|do not|never|no longer|stop) (?:let|letting|allow|allowing) (?:my |the |any )?{_PHONE}s? (?:to )?(?:control|work|use|move) {_PC}(?: any ?more| again)?|"
                     rf"(?:remove|forget|delete) (?:the |my )?(?:{_PHONE} )?remote(?: control)?(?: from (?:my |the )?{_PHONE})?|(?:don't|do not|stop) (?:use|using) (?:my |the )?{_PHONE} as (?:a |my |the )?{_ROLE}(?: any ?more)?")
_WHO = re.compile(rf"(?:is|are) (?:my |a |any |the )?{_PHONE}s? (?:controlling|working|using|moving) {_PC}(?: now)?|(?:who|what)(?:'s| is) (?:controlling|moving) {_PC}|is the remote on|can (?:my |a |any )?{_PHONE} (?:control|work|use) {_PC}")


def b64(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode("ascii")


def unb64(s) -> bytes:
    if not isinstance(s, str) or len(s) > 8000 or not re.fullmatch(r"[A-Za-z0-9_-]*", s):
        raise ValueError("not base64url")
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def _signed_here(client: bytes, auth: bytes, kind: str, asked: bytes, host: str, port: int):
    """Raises ValueError unless a passkey's answer is to what was just asked, on our own page, with its owner there (not only a touch)."""
    said = json.loads(client)
    if not isinstance(said, dict) or said.get("type") != kind or said.get("crossOrigin") is True or said.get("origin") != f"https://{host}:{port}":
        raise ValueError("another page")
    if not hmac.compare_digest(unb64(said.get("challenge")), asked):
        raise ValueError("another question")
    if len(auth) < 37 or not hmac.compare_digest(auth[:32], hashlib.sha256(host.encode("ascii")).digest()):
        raise ValueError("another site")
    if auth[32] & 0b101 != 0b101:  # someone was there, and it was the owner
        raise ValueError("its owner wasn't asked for")


def _public(der: bytes):
    from cryptography.hazmat.primitives.asymmetric import ec  # not at the top: without it only this is lost
    from cryptography.hazmat.primitives.serialization import load_der_public_key

    key = load_der_public_key(der)
    if not isinstance(key, ec.EllipticCurvePublicKey) or key.curve.name != "secp256r1":
        raise ValueError("another kind of key")
    return key


def _really_signed(der: bytes, sig: bytes, auth: bytes, client: bytes):
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.hazmat.primitives.hashes import SHA256

    try:
        _public(der).verify(sig, auth + hashlib.sha256(client).digest(), ec.ECDSA(SHA256()))
    except InvalidSignature as e:
        raise ValueError("not signed by it") from e


def combo_of(act: dict) -> str:
    """ "ctrl+shift+t" from what the page sent. ValueError for anything that isn't a key or a shortcut."""
    key, mods = act.get("key"), act.get("mods") or []
    if not isinstance(key, str) or not isinstance(mods, list) or any(m not in MODS for m in mods):
        raise ValueError("no such key")
    if key == "win" and not mods:
        return "win"
    if not (key in PLAIN and key in KEYS or len(key) == 1 and key.isascii() and key.isalnum()):
        raise ValueError("no such key")
    if not IS_MAC and "win" in mods and key.lower() not in WIN_WITH:
        raise ActionError("I keep the remote out of that shortcut.")
    return "+".join([*(m for m in MODS if m in mods), key.lower()])


def _far(v) -> float:
    """How far a finger went, in pixels."""
    if type(v) not in (int, float) or not math.isfinite(v):
        raise ValueError("no such distance")
    return max(-4000.0, min(4000.0, float(v)))


class Remote:
    def __init__(self, phone, hands, *, user: str = "sir", idle=None, clock=time.monotonic, strip=None):
        """phone: a Phone (phone.py). hands: a Hands (phone_hands.py), or None on a computer without. idle(): seconds since the mouse or keyboard
        was last used, None if that can't be told. strip: an Overlay (hud/overlay.py) for the words over the other windows."""
        from .headsup import input_seconds

        self.phone, self.hands, self.user, self.clock = phone, hands, user, clock
        self.idle = idle or (lambda: input_seconds(unknown=None))
        self.strip = strip
        self.stage = self.bus = None
        self.guard = None                       # a Guard (guard.py). Set by Brain
        self.pc = None                          # for the volume and what plays. Set by Brain
        self.locked = lambda: False             # whether a lock screen is up, the system's or MacLock. Set by main
        self.game = lambda: ""                  # a game with an anti-cheat that is being played. Set by main
        self.playing = lambda: ""               # what plays, for the page. Set by main
        self.did = lambda what, **how: None
        self.log = None
        self.on: dict | None = None             # who is using it now
        self.acted: float | None = None         # when it last did something here, by time.monotonic() as own_hand has it
        self.note = ""                          # for the page, with its next answer
        self._lock = threading.RLock()
        self._doing = threading.Lock()          # one thing at a time, in the order it came
        self._code: dict | None = None          # {"print", "until", "tries", "for"}: "for" is the phone that asked for one, "" for any that is connected
        self._made = float("-inf")
        self._asked: dict[tuple[str, str], tuple[bytes, float]] = {}  # (phone, what for): what its passkey is to sign, and until when
        self._fresh: dict[str, float] = {}      # phones that have just typed the right code
        self._wrong: dict[str, int] = {}        # wrong codes from each phone, over all the codes it asked for itself
        self._esc = threading.Lock()            # held while the remote presses an Esc of its own
        self._stop: dict | None = None          # who is to be stopped by an Esc that was seen elsewhere than in _watch
        self._up = ""                           # what the strip says

    # ---------- said ----------
    def handle(self, text: str, here: bool = True, on_phone: bool = False) -> str | None:
        """What to say about the remote, or None. here: it was the user, at this computer. on_phone: it was asked on the page of a connected phone."""
        t = _POLITE.sub("", normalize(text.replace("’", "'")))
        if _FORGET.fullmatch(t):
            return self.forget()
        if _END.fullmatch(t):
            self.no_code()
            return f"The remote is off, {self.user}." if self.end("asked") else f"No phone is using the remote, {self.user}."
        if _WHO.fullmatch(t):
            return self.status()
        if not _USE.fullmatch(t):
            return None
        if on_phone:
            self.tell({"remote": "open"})
            return f"Here it is, {self.user}." if any(p.get("remote") for p in self.phone.phones) else \
                f"The buttons for what's playing work already, {self.user}. For the mouse and keyboard, say “use my phone as a remote” to me at the {COMPUTER} first."
        if not here:
            return f"That's only for you to ask me at the {COMPUTER} itself, {self.user}."
        if self.hands is None:
            return f"I can't work the mouse on this {COMPUTER}, {self.user}."
        if not any(not p.get("button") for p in self.phone.phones):
            return f"Connect your phone first, {self.user}. Say connect my phone, and then ask me this again."
        if why := self.refuses():
            return why
        if self.watched():
            return f"Not while others can see your screen, {self.user}: the code would be on it. Ask me again when you're done."
        self.end("a new code")
        if not self.new_code(""):
            return f"I'm busy with your phone just now, {self.user}. Ask me again in a moment."
        return f"Open me on your phone, {self.user}, tap Remote, and type the code on my display. After that it only asks for your face or your passcode."

    def ends(self, text: str) -> bool:
        """Whether it is being used, and this is to end it."""
        t = _POLITE.sub("", normalize(text.replace("’", "'")))
        return bool(self.on and (_END.fullmatch(t) or _FORGET.fullmatch(t)))

    def tell(self, line: dict):
        """To the page that is asking just now."""
        if (now := self.phone._now) is not None:
            now.put(line)

    def status(self) -> str:
        if it := self.on:
            return f"Yes, {self.user}, your {it['name']} has the remote. Say stop the remote to end it."
        may = [p["name"] for p in self.phone.phones if p.get("remote")]
        return f"Not now, {self.user}. Your {' and your '.join(dict.fromkeys(may))} may, once you've unlocked it there." if may else f"No, {self.user}. No phone may."

    def forget(self) -> str:
        """No phone may any more. Allowed from anywhere, as it only takes something away."""
        with self._lock, self.phone._lock:
            had = [p for p in self.phone.phones if p.pop("remote", None)]
            self._asked, self._fresh = {}, {}
            if had:
                self.phone._save()
        self.no_code()
        self.end("taken away")
        return f"Done, {self.user}. No phone can work this {COMPUTER} any more. You can still talk to me on it." if had else f"No phone may do that, {self.user}."

    # ---------- whether it may ----------
    def refuses(self) -> str:
        """Why nobody may use it at all just now, or ""."""
        if getattr(getattr(self.phone, "guest", None), "on", False):
            return "End guest mode first."
        if self.guard and self.guard.on:
            return f"I'm guarding this {COMPUTER}. Tell me to stop guarding first."
        if self.locked():
            return f"This {COMPUTER} is locked. It can only be unlocked there."
        return f"I keep the remote out of {game}, because of its anti-cheat." if (game := self.game()) else ""

    def _mine(self, mark: str) -> dict | None:
        """The connected phone with this fingerprint. A button's key is never one."""
        return next((p for p in self.phone.phones if p["key"] == mark and not p.get("button")), None)

    def at_it(self) -> bool:
        """Whether it was the remote, and not a hand at this computer, that last touched the mouse or keyboard. What comes from his own window then
        isn't the user at this computer, however long ago that was."""
        return bool(self.on) or self.at_last()

    def at_last(self) -> bool:
        """The same, whether or not the remote is open now."""
        if self.acted is None:
            return False
        idle = self.idle()
        return idle is None or time.monotonic() - idle <= max(self.acted, own_hand.at()) + 0.5

    def _touched(self):
        self.acted = own_hand.phone = time.monotonic()

    # ---------- the code on this computer's screen ----------
    def watched(self) -> bool:
        """Whether that screen is shared, or there is a show on it (screen_share.py)."""
        return bool(getattr(self.stage, "presenting", False))

    def new_code(self, mark: str) -> bool:
        """Put one up. mark: the phone it is for, or "" for the first of the connected ones that has it. False if it can't be now."""
        with self._lock:
            if self.on or self.phone._turn.locked() or mark and (self.clock() - self._made < CODE_EVERY or self._wrong.get(mark, 0) >= CODE_TRIES):  # something asked from a phone could be reading this screen
                return False
            if not mark:
                self._wrong = {}
            code = f"{secrets.randbelow(10 ** 6):06d}"
            self._made = self.clock()
            self._code = {"print": hashlib.sha256(code.encode()).digest(), "until": self._made + CODE_SECONDS, "tries": 0, "for": mark}
        shown = f"{code[:3]} {code[3:]}"
        if self.stage:
            self.stage.put_up("Phone remote", f"Type **{shown}** on your phone, under Remote.\n\nWhoever types it there can work this {COMPUTER}. If that isn't you, say “stop the remote”.", key="remote", private=True)
        if self.strip:
            self.strip.point(None, f"Code for the phone remote: {shown}")
        gone = threading.Timer(CODE_SECONDS, lambda made=self._made: self.no_code(made))
        gone.daemon = True
        gone.start()
        return True

    def no_code(self, made: float | None = None):
        """Take it down. Also as soon as anything is asked from a phone, which could be "what's on my screen?"."""
        with self._lock:
            if self._code is None or made not in (None, self._made):
                return
            self._code, self._up = None, ""
        if self.stage:
            self.stage.forget_card("remote")
        if self.strip:
            self.strip.unpoint()

    def _right(self, mark: str, code) -> bool:
        with self._lock:
            it = self._code
            if not it or self.clock() > it["until"] or it["for"] not in ("", mark):
                return False
            it["tries"] += 1
            right = hmac.compare_digest(it["print"], hashlib.sha256(re.sub(r"\D", "", str(code)[:20]).encode()).digest())
            over = right or it["tries"] >= CODE_TRIES
            self._wrong[mark] = 0 if right else self._wrong.get(mark, 0) + 1
        if over:
            self.no_code()
        return right

    # ---------- the page ----------
    def ask(self, mark: str, sent: dict) -> dict:
        """What the page of the phone with this fingerprint wants. Everything here comes after phone.py's own checks."""
        do, mine = sent.get("do"), self._mine(mark)
        if mine is None:
            return {"error": "not connected"}
        if do == "hands":
            return self.act(mark, sent)
        if do == "media":
            return self.media(sent.get("what"))
        if do == "look":
            return self.picture(mark, mine)
        if do in ("away", "close"):
            with self._lock:
                it = self._its(mark, sent.get("s"))
                if it and do == "away":
                    it["until"] = min(it["until"], self.clock() + PUT_AWAY)
            if it and do == "close":
                self.end("closed")
            return {"ok": True}
        if self.hands is None or do not in ("code", "allow", "make", "without", "open"):
            return {"error": "not understood"}
        if why := self.refuses():
            return {"ok": False, "note": why}
        if do == "code":  # only for a phone that may already and has no passkey. With one, a code would be a way round it
            if not (mine.get("remote") or {}).get("code") or self._wrong.get(mark, 0) >= CODE_TRIES:
                return {"ok": False, "note": f"Say “use my phone as a remote” to me at the {COMPUTER} first."}
            if self.watched():
                return {"ok": False, "note": "Others can see its screen just now, and the code would be on it. Try again after that."}
            return {"ok": True} if self.new_code(mark) else {"ok": False, "note": "One moment, then try again."}
        if do == "allow":
            may = bool((mine.get("remote") or {}).get("code"))
            if not self._right(mark, sent.get("code")):
                return {"ok": False, "note": "That isn't the code on its screen." if self._code else f"That code is no good any more. {'Ask for a new one.' if may else f'Say “use my phone as a remote” to me at the {COMPUTER} for a new one.'}"}
            if may:
                return self._open(mark, mine)
            with self._lock:
                self._fresh[mark] = self.clock() + FRESH
            return {"ok": True, "make": self._to_sign(mark, "make"), "who": b64(hashlib.sha256(mark.encode()).digest()[:16])}
        if do == "without":  # this phone has no passkeys
            with self._lock:
                if self._fresh.pop(mark, 0.0) < self.clock():
                    return {"ok": False, "note": "That took too long. Start again."}
            return self._allow(mark, {"code": True})
        try:
            return self._passkey(mark, mine, do, sent)
        except Exception as e:  # what a stranger sent, or no cryptography here
            print(f"[remote] a passkey wasn't taken: {e.__class__.__name__}: {e}")
            return {"ok": False, "note": "I couldn't verify this phone. Unlock it and try again."}

    def picture(self, mark: str, mine: dict) -> dict:
        its = mine.get("remote") or {}
        out = {"there": self.hands is not None, "may": bool(its), "why": self.refuses(), "playing": str(self.playing() or "")[:120], "computer": COMPUTER, "mac": IS_MAC}
        if its.get("id") and not out["why"]:
            out.update(sign=self._to_sign(mark, "open"), id=its["id"])
        return out

    def _to_sign(self, mark: str, what: str) -> str:
        with self._lock:
            now = self.clock()
            self._asked = {k: v for k, v in self._asked.items() if v[1] > now}
            self._asked[mark, what] = secrets.token_bytes(32), now + ASK_SECONDS
            return b64(self._asked[mark, what][0])

    def _passkey(self, mark: str, mine: dict, do: str, sent: dict) -> dict:
        with self._lock:
            asked, until = self._asked.pop((mark, do), (b"", 0.0))
        if until < self.clock():
            return {"ok": False, "note": "That took too long. Try again."}
        client, auth = unb64(sent.get("client")), unb64(sent.get("auth"))
        _signed_here(client, auth, "webauthn.create" if do == "make" else "webauthn.get", asked, self.phone.host, self.phone.port)
        if do == "make":
            with self._lock:
                if self._fresh.pop(mark, 0.0) < self.clock():
                    return {"ok": False, "note": "That took too long. Start again."}
            key = unb64(sent.get("key"))
            _public(key)
            return self._allow(mark, {"id": b64(unb64(sent.get("id"))), "pass": b64(key)})
        its = mine.get("remote") or {}
        if not its.get("pass"):
            return {"ok": False, "note": "This phone may not do that."}
        _really_signed(unb64(its["pass"]), unb64(sent.get("sig")), auth, client)
        return self._open(mark, mine)

    def _allow(self, mark: str, how: dict) -> dict:
        with self._lock, self.phone._lock:
            mine = self._mine(mark)
            if mine is None:
                return {"error": "not connected"}
            mine["remote"] = {**how, "since": self.phone.today()}
            self.phone._save()
        if self.log:
            self.log.write("remote", allowed=mine["name"], passkey="pass" in how)
        self.did(f"let your {mine['name']} work the mouse and keyboard", why="say “remove the remote” to take that back")
        return self._open(mark, mine)

    # ---------- while it is used ----------
    def _open(self, mark: str, mine: dict) -> dict:
        self.end("again")
        with self._lock:
            now = self.clock()
            it = self.on = {"mark": mark, "s": secrets.token_urlsafe(24), "name": mine["name"], "until": now + IDLE, "began": now, "heard": now, "used": now, "n": 0, "held": "", "acts": 0, "line": ""}
        if self.log:
            self.log.write("remote", opened=it["name"])
        threading.Thread(target=self._watch, args=(it,), name="phone remote", daemon=True).start()
        self.show(it)
        return {"ok": True, "s": it["s"]}

    def shown(self) -> dict:
        """For the sign in his window."""
        it = self.on
        return {"on": bool(it), "name": it["name"] if it else ""}

    def show(self, it: dict | None):
        if self.bus:
            self.bus.publish("remote", **self.shown())
        want = f"Your {it['name']} has the mouse and keyboard. Press Esc to stop it." if it and self.clock() - it["used"] < STRIP else ""
        if self.strip and want != self._up and not (self._code and not want):
            self.strip.point(None, want) if want else self.strip.unpoint()
            self._up = want

    def _its(self, mark: str, token) -> dict | None:
        it = self.on
        return it if it and it["mark"] == mark and isinstance(token, str) and hmac.compare_digest(it["s"].encode(), token.encode()) else None

    def end(self, why: str) -> bool:
        with self._lock:
            it, self.on = self.on, None
        if not it:
            return False
        with self._doing:  # whatever is being done just now
            self._let_go(it)
        self.show(None)
        lasted = round(self.clock() - it["began"])
        if self.log:
            self.log.write("remote", ended=it["name"], why=why, seconds=lasted, acts=it["acts"])
        if it["acts"]:
            self.did(f"let your {it['name']} have the mouse and keyboard for {f'{lasted} seconds' if lasted < 90 else f'{round(lasted / 60)} minutes'}", small=True)
        return True

    def _let_go(self, it: dict):
        if it["held"]:
            which, it["held"] = it["held"], ""
            try:
                self.hands.button(which, False)
                self._touched()
            except Exception as e:
                print(f"[remote] {e}")

    def _watch(self, it: dict):
        """Until it is over: Esc at this computer, too long without a touch, and all that ends it."""
        try:
            self.hands.escaped()  # one from before doesn't count
        except Exception as e:
            print(f"[remote] Esc can't be seen: {e}")
        look = 0.0
        while self.on is it:
            time.sleep(WATCH)
            now = self.clock()
            try:
                with self._esc:
                    stop = self.hands.escaped() or self._stop is it
                if stop:
                    self.note = f"Stopped with Esc at the {COMPUTER}."
                    self.end("Esc")
                    return
                if now > it["until"]:
                    self.end("not used")
                    return
                if it["held"] and now - it["heard"] > LET_GO:
                    with self._doing:
                        self._let_go(it)
                if now - look > 0.5:
                    look = now
                    if self._mine(it["mark"]) is None or not self._mine(it["mark"]).get("remote") or self.guard and self.guard.on:
                        self.end("no longer allowed")
                        return
                    if bool(self._up) != (now - it["used"] < STRIP):
                        self.show(it)
            except Exception as e:  # never left on without anyone watching over it
                print(f"[remote] {e.__class__.__name__}: {e}")
                self.end("trouble")
                return

    def act(self, mark: str, sent: dict) -> dict:
        """Movements, clicks and keys, in the order they came. An older one that turns up late is left out."""
        acts, n = sent.get("acts"), sent.get("n")
        if not isinstance(acts, list) or len(acts) > MOST_ACTS or type(n) is not int:
            return {"error": "not understood"}
        with self._doing:
            it = self._its(mark, sent.get("s"))
            if it is None:
                note, self.note = self.note, ""
                return {"on": False, "note": note}
            if n <= it["n"]:
                return {"on": True}
            if n > it["n"] + 1:  # one was lost on the way, and it may have been the one that let go
                self._let_go(it)
            it["n"], it["heard"] = n, self.clock()
            if not acts:
                return {"on": True}
            if why := self.refuses():
                self._let_go(it)
                return {"on": True, "note": why}
            first = self.clock() - it["used"] >= STRIP or not self._up
            it["used"] = it["heard"]
            it["until"] = it["used"] + IDLE
            it["acts"] += len(acts)
            if first:
                self.show(it)  # before anything moves
            if not self.at_last():
                own_hand.hand_left(time.monotonic() - (self.idle() or 0.0))
            try:
                for a in acts:
                    if self.on is not it:
                        return {"on": False}
                    self._touched()  # before it too: his window may hear of the click before this does
                    self._one(it, a if isinstance(a, dict) else {})
            except ActionError as e:
                return {"on": True, "note": str(e)}
            except (ValueError, TypeError):
                return {"on": True, "error": "not understood"}
            except Exception as e:
                print(f"[remote] {e.__class__.__name__}: {e}")
                return {"on": True, "note": ONLY_THERE}
            finally:
                self._touched()
                self.phone.used_at = self.phone.clock()  # so nobody is taken to be at this computer (presence.py, phone_alerts.py)
            note, self.note = self.note, ""
            return {"on": True, **({"note": note} if note else {})}

    def _one(self, it: dict, a: dict):
        do, hands = a.get("do"), self.hands
        if do == "move":
            return hands.move(_far(a.get("x")), _far(a.get("y")), bool(it["held"]))
        if do == "scroll":
            return hands.scroll(_far(a.get("x")), _far(a.get("y")))
        if do == "up":
            return self._let_go(it)
        if do in ("click", "down"):
            which = a.get("which", "left")
            if which not in ("left", "right"):
                raise ValueError("no such button")
            self._allowed(True)
            self._let_go(it)
            it["line"] = ""
            if do == "click":
                return hands.click(which)
            it["held"] = which  # first: if it fails halfway, it is let go all the same
            return hands.button(which, True)
        if do == "text":
            words = a.get("text")
            if not isinstance(words, str) or len(words) > MOST_LETTERS:
                raise ValueError("no such words")
            words = "".join(c for c in words if c == "\n" or c.isprintable() or c in "\u200d\u200c")
            it["line"] = (it["line"] + words).rsplit("\n", 1)[-1][-MOST_LETTERS:]
            for at in range(0, len(words), PIECE):
                if self.on is it:  # Esc stops it in the middle
                    self._allowed(False)
                    if any(COMMAND_LINE.match(w) for w in (it["line"], *words.split("\n"))):  # into Start, or the bar above a folder
                        raise ActionError("I don't type command lines.")
                    hands.text(words[at:at + PIECE])
            return None
        if do == "key":
            combo = combo_of(a)
            self._allowed(False)
            it["line"] = it["line"][:-1] if combo == "backspace" else ""
            if combo.split("+")[-1] != "esc":
                return hands.key(combo)
            with self._esc:  # or it would count as one pressed here. One that really was, just before, still does
                real = hands.escaped()
                hands.key(combo)
                time.sleep(0.02)
                hands.escaped()
            if real:
                self.note = f"Stopped with Esc at the {COMPUTER}."
                self._stop = it  # _watch ends it, as end() waits for what is being done now
            return None
        raise ValueError("no such thing")

    def _allowed(self, under: bool):
        program = self.hands.program(under)
        if program.lower().removesuffix(".exe").replace(" ", "") in OFF_LIMITS:
            raise ActionError("I keep the remote out of terminals and password managers.")

    def refused(self):
        """Something was pressed or typed in his own window through it."""
        self.note = "In my own window I only listen to someone at the computer. Ask me here on the phone instead."

    # ---------- what plays ----------
    def media(self, what) -> dict:
        if what not in MEDIA or self.pc is None:
            return {"error": "not understood"}
        self.phone.used_at = self.phone.clock()
        try:
            if what in ("up", "down"):
                self.pc.volume(what, LOUDER)
            elif what == "mute":
                now = self.pc.volume_now()
                self.pc.volume("mute" if not (now and now[1]) else "unmute")
            else:
                self.pc.media(what)
            level = self.pc.volume_now() if what in ("up", "down", "mute") else None
        except ActionError as e:
            return {"ok": False, "note": str(e)}
        finally:
            self.phone.used_at = self.phone.clock()
        return {"ok": True, **({"level": level[0], "muted": level[1]} if level else {})}


def make_remote(cfg, phone) -> Remote | None:
    """From `phone: remote:` in config.yaml (on when it's missing, though no phone may until it is asked for at this computer)."""
    if not phone or not (cfg.raw.get("phone") or {}).get("remote", True):
        return None
    return Remote(phone, None, user=cfg.raw.get("user_name", "sir"))
