"""Guarding the computer: "guard my PC", and if someone touches it while the user is away he lights up and asks who they are, takes
a photo with the webcam, locks the computer and alerts the user's phone. The user's voice or a PIN calls him off.

    off -> leaving (until nobody has touched it for a moment) -> watching -> asking -> locked -> off

- He can never shut the user out. All he does is what Windows key + L does, once each time he guards, and signing in as usual
  calls him off. If he can't tell that the computer was really locked he stops guarding, rather than lock it again and again.
- The voice is checked more strictly here than elsewhere (MyVoice.surely), and "it's me" from a stranger does nothing. It still isn't
  a proof of who it is, as a good recording would pass. The PIN is typed, never said, as whatever is said is heard by others.
- Only a salted scrypt hash of the PIN is kept. After three wrong ones he locks the computer and takes no PIN for five minutes.
- No webcam, no phone or no PIN: that part is left out, and he says so.
- Photos are of whoever sat there, so they stay in a folder on this computer for thirty days, listed with a way to delete each on the page of
  what he keeps (known.py). The phone is told in words, and is shown the photo only when the user asks for it there. If he is called off,
  the photo is never written down.

While he watches, his window and his microphone take nothing from anyone but the user (main.py, hud/__init__.py). No model calls."""
from __future__ import annotations

import base64
import hashlib
import hmac
import io
import json
import os
import re
import secrets
import subprocess
import sys
import threading
import time
from datetime import datetime
from pathlib import Path

from .mac import IS_MAC
from .personality import normalize

LEFT_ALONE = 10.0         # seconds without a touch before he starts to watch
LOOK_EVERY = 0.25
TOUCHES, WITHIN = 2, 5.0  # a desk that is bumped moves the mouse once. Someone using it does so again within seconds
OWN_DOING = 3.0           # after he worked the mouse himself, or put something on the screen
NOBODY_KNOWN = 5.0        # seconds before he locks it if there is neither a voice nor a PIN to wait for
TAKES = 6.0               # seconds a lock may take to show
PIN = re.compile(r"[0-9]{4,8}")
TRIES, WAIT = 3, 300.0
KEEP_DAYS, KEEP_MOST = 30, 50
BACK_WITHIN = 300.0       # started again this soon after he stopped (an update, a crash), he goes on guarding

_IT = r"(?:my |the |this |our )?(?:pc|computer|laptop|mac(?:book)?|desktop|desk|machine)"
_WHILE = r"(?: (?:while|when|until|till|for me|from (?:others|other people|everyone|anyone|people|strangers)|i(?:'m| am))\b.*)?"
_LEAD = re.compile(r"^(?:(?:please|now|ok|okay|alright|right|so|and|hey|jarvis|can you|could you|will you|would you|i want you to|i need you to) )+")
_TAIL = re.compile(r"(?: (?:please|now|jarvis|again|sir|thanks|thank you))+$")
_START = re.compile(rf"(?:start |begin |keep )?guard(?:ing)? {_IT}{_WHILE}|(?:stand|keep) guard(?: (?:over|of|on) {_IT})?{_WHILE}|(?:turn|switch) on (?:the )?guard(?: mode)?|"
                    rf"(?:turn|switch) (?:the )?guard(?: mode)? on|(?:start |activate |enable )?guard mode(?: on)?|(?:don't|do not) let (?:anyone|anybody|people|others) (?:touch|use) {_IT}{_WHILE}")
_STOP = re.compile(rf"(?:stop|quit|end) guarding(?: {_IT})?|(?:turn|switch) off (?:the )?guard(?: mode)?|(?:turn|switch) (?:the )?guard(?: mode)? off|guard(?: mode)? off|"
                   rf"(?:stop|end|disable|deactivate) (?:the )?guard(?: mode)?|(?:you can |you may )?stop (?:standing|keeping) guard|(?:don't|do not) guard {_IT}(?: any ?more)?|{_IT} doesn't need guarding(?: any ?more)?")
_STATUS = re.compile(rf"(?:are you|is jarvis) (?:still )?(?:guarding(?: {_IT})?|on guard)|is (?:the )?guard(?: mode)? on|is {_IT} (?:being )?guarded")
_WHO = re.compile(rf"(?:(?:show|tell) me )?who(?: has|'s)? (?:touched|used|was (?:on|at|using)|been (?:on|at|using)) {_IT}{_WHILE}|(?:did|has) (?:anyone|anybody|someone|somebody) (?:touch(?:ed)?|use[d]?|been (?:on|at)) {_IT}{_WHILE}|"
                  r"show me (?:the )?(?:guard|intruder) (?:photos?|pictures?)|show me who it was|show me the intruder")
_SET_PIN = re.compile(r"(?:set|change|choose|pick|make|create|give (?:me|you)|i want|set up) (?:a |my |the |your )?(?:new )?(?:guard(?:ing)?|pc|computer) ?(?:pin|code)(?: (?:code|number))?|"
                      r"(?:set|change) (?:a |my |the )?(?:new )?pin(?: (?:code|number))? for (?:guarding|the guard|guard mode)")
_DROP_PIN = re.compile(r"(?:forget|delete|remove|clear) (?:my |the )?(?:guard(?:ing)?|pc|computer) ?(?:pin|code)(?: (?:code|number))?")
_ME = re.compile(r"(?:(?:it's|it is|this is) (?:only |just )?me|(?:i'm|i am) (?:back|here|home)|call it off|at ease)")
_BACK = re.compile(r"(?:i'm|i am) (?:back|here|home)")
_CALM = re.compile(r"(?:it's|it is) (?:ok|okay|alright|fine)")  # only to his question, as it is said of anything
_DIGIT = r"(?:\d|zero|oh|one|two|three|four|five|six|seven|eight|nine)"
_SAID_PIN = re.compile(rf"\b{_DIGIT}(?:[ ,.-]*{_DIGIT}){{3,}}\b")


def _plain(text: str) -> str:
    return _TAIL.sub("", _LEAD.sub("", normalize(text.replace("’", "'"))))


def asked(text: str) -> str:
    """start, stop, status, who, set pin or drop pin. "" if it is about none of that."""
    t = _plain(text)
    return next((what for what, p in (("stop", _STOP), ("start", _START), ("status", _STATUS), ("who", _WHO), ("set pin", _SET_PIN), ("drop pin", _DROP_PIN)) if p.fullmatch(t)), "")


# ---------- the PIN ----------
def _hash(pin: str, salt: bytes) -> bytes:
    return hashlib.scrypt(pin.encode(), salt=salt, n=2 ** 14, r=8, p=1, dklen=32)


def sealed_pin(pin: str) -> dict:
    salt = secrets.token_bytes(16)
    return {"salt": salt.hex(), "hash": _hash(pin, salt).hex()}


def is_pin(pin: str, kept: dict | None) -> bool:
    try:
        return bool(kept) and hmac.compare_digest(_hash(pin, bytes.fromhex(kept["salt"])), bytes.fromhex(kept["hash"]))
    except (KeyError, TypeError, ValueError):
        return False


# ---------- the computer ----------
def locked() -> bool | None:
    """Whether the computer's own lock screen is up. None: it can't be told. Windows is asked about the session itself: the dark screen of
    "do you want to allow this app" looks like a lock to presence.py, and closing that is no signing in."""
    try:
        if IS_MAC:
            from .mac.native import session_state

            return bool(session_state()[0])
        if sys.platform != "win32":
            return None
        import ctypes

        wts, data, size = ctypes.WinDLL("wtsapi32"), ctypes.c_void_p(), ctypes.c_uint()
        wts.WTSQuerySessionInformationW.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_int, ctypes.POINTER(ctypes.c_void_p), ctypes.POINTER(ctypes.c_uint)]
        wts.WTSFreeMemory.argtypes, wts.WTSFreeMemory.restype = [ctypes.c_void_p], None
        if not wts.WTSQuerySessionInformationW(None, 0xFFFFFFFF, 25, ctypes.byref(data), ctypes.byref(size)):  # this session, WTSSessionInfoEx
            return None
        try:
            return told_locked(ctypes.string_at(data, size.value))
        finally:
            wts.WTSFreeMemory(data)
    except Exception as e:
        print(f"[guard] can't tell whether it is locked: {e.__class__.__name__}: {e}")
        return None


def told_locked(info: bytes) -> bool | None:
    """From Windows' WTSINFOEXW: its level, and from byte 8 the session, its state and its flags. 0 is locked, 1 is not."""
    if len(info) < 20 or int.from_bytes(info[:4], "little") != 1:
        return None
    return {0: True, 1: False}.get(int.from_bytes(info[16:20], "little"))


class Camera:
    """The webcam, through a program of its own (guard_camera.py), so that it is always let go of."""

    def __init__(self, name: str = ""):
        self.name = name

    def _run(self, *args, patience: float) -> bytes:
        try:
            done = subprocess.run([sys.executable, "-m", "jarvis.guard_camera", *args, *(["--camera", self.name] if self.name else [])], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                  stderr=subprocess.DEVNULL, timeout=patience, cwd=Path(__file__).resolve().parents[1], creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            return done.stdout if done.returncode == 0 else b""
        except (OSError, subprocess.SubprocessError):
            return b""

    def there(self) -> bool:
        """Whether there is one. It isn't switched on for this."""
        return bool(self._run("--there", patience=6))

    def photo(self) -> bytes:
        """A JPEG, or b"" if there is none to be had."""
        got = self._run(patience=12)
        return got if got.startswith(b"\xff\xd8") else b""


class Guard:
    """Belongs to a Brain. `run` is a thread of its own."""

    def __init__(self, brain, folder: Path | None = None, *, user: str = "sir", seconds: float = 20, photos: bool = True, camera=None, idle=None, locked=locked, clock=time.monotonic, now=time.time):
        """folder: the workspace, None to keep nothing. seconds: how long someone has to say who they are."""
        from .headsup import idle_seconds

        self.brain, self.user, self.seconds, self.photos = brain, user, max(5.0, seconds), photos
        self.file, self.folder = (folder / ".jarvis_guard.json", folder / ".jarvis_guard_photos") if folder else (None, None)
        self.camera, self.idle, self.locked, self.clock, self.now = camera or Camera(), idle or (lambda: idle_seconds(unknown=None)), locked, clock, now
        self.pause = time.sleep
        self.state = "off"
        self.panel = ""                           # "set": his window asks for a new PIN
        self.say = lambda text, listen=False: None  # out loud here. listen: for an answer, without his name. Set by main
        self.own = lambda: False                  # whether he is at the mouse himself. Set by main
        self.hears = lambda: True                 # whether his microphone is on. Set by main
        self.monitor_on = lambda: None            # set by main
        self.pin: dict | None = None
        self.wrong, self.pin_from = 0, 0.0        # wrong PINs in a row, and from when one is taken again
        self.seen: list[dict] = []                # {"id", "at", "locked", "photo"}: who touched it, the last one last
        self._told = False                        # he has explained it once
        self._until = 0.0                         # when he locks it, by clock()
        self._input: float | None = None          # when it was last touched, by clock()
        self._touches: list[float] = []
        self._was_locked = False
        self._covered = False                     # the user's own lock screen (hud/lock.py) was up
        self._own_at = -OWN_DOING
        self._shot: dict = {}                     # the photo being taken: "done" (an Event) and "jpeg"
        self._screen: dict | None = None          # how his window was
        self._beat = 0.0
        self._lock = threading.RLock()
        self._wake, self._closed = threading.Event(), False
        self._load()

    @property
    def on(self) -> bool:
        return self.state != "off"

    @property
    def guarding(self) -> bool:
        """Whether nobody but the user is to be listened to. Not yet while they are still leaving."""
        return self.state in ("watching", "asking", "locked")

    # ---------- what is kept ----------
    def _load(self):
        try:
            d = json.loads(self.file.read_text(encoding="utf-8")) if self.file else {}
            stopped = self.file.stat().st_mtime if self.file else 0.0
        except (OSError, ValueError):
            return
        if not isinstance(d, dict):
            return
        self.pin = d["pin"] if isinstance(d.get("pin"), dict) else None
        self.wrong, self.pin_from, self._told = int(d.get("wrong") or 0), float(d.get("pin_from") or 0), bool(d.get("told"))
        self.seen = [s for s in d.get("seen") or [] if isinstance(s, dict) and re.fullmatch(r"[0-9a-f]{16}", str(s.get("id"))) and isinstance(s.get("at"), (int, float))]
        signed_in = d.get("locked") and self.locked() is False  # it was locked when he stopped, and somebody has opened it since
        if d.get("on") and not signed_in and 0 <= self.now() - stopped < BACK_WITHIN and not self._signed_in_since(stopped):
            self.state = "watching"
        self._tidy()

    def _signed_in_since(self, at: float) -> bool:
        """The computer was started since, so whoever is there has signed in."""
        try:
            import psutil

            return psutil.boot_time() > at
        except Exception:
            return True

    def _save(self):
        if not self.file:
            return
        try:
            self.file.parent.mkdir(parents=True, exist_ok=True)
            new = self.file.with_suffix(".new")
            new.write_text(json.dumps({"on": self.guarding, "locked": self.guarding and (self._was_locked or self.state == "locked"), "pin": self.pin, "wrong": self.wrong, "pin_from": self.pin_from, "told": self._told, "seen": self.seen}), encoding="utf-8")
            os.replace(new, self.file)
        except OSError as e:
            print(f"[guard] not saved: {e}")

    def _tidy(self):
        """Old photos go by themselves."""
        old = [s["id"] for i, s in enumerate(reversed(self.seen)) if i >= KEEP_MOST or self.now() - s["at"] > KEEP_DAYS * 86400]
        if old:
            try:
                self.forget(old)
            except OSError as e:  # open somewhere. Another time
                print(f"[guard] an old photo couldn't be deleted: {e}")

    def forget(self, ids=None):
        """Delete these (None: all of them), photos too. Raises OSError if a photo can't be."""
        with self._lock:
            for s in [s for s in self.seen if ids is None or s["id"] in ids]:
                if self.folder:
                    (self.folder / f"{s['id']}.jpg").unlink(missing_ok=True)
                self.seen.remove(s)
            self._save()

    def photo(self, id: str) -> bytes:
        """One of those photos. Nobody is shown any while he guards, but on the user's phone (small)."""
        return b"" if self.guarding else self._photo(id)

    def _photo(self, id: str) -> bytes:
        if not self.folder or not any(s["id"] == id and s["photo"] for s in self.seen):
            return b""
        try:
            return (self.folder / f"{id}.jpg").read_bytes()
        except OSError:
            return b""

    def small(self, id: str) -> list[str]:
        """The photo for the user's phone, as an address that holds it."""
        try:
            from PIL import Image

            image = Image.open(io.BytesIO(self._photo(id)))
            image.thumbnail((900, 900))
            out = io.BytesIO()
            image.convert("RGB").save(out, "JPEG", quality=80)
            return ["data:image/jpeg;base64," + base64.b64encode(out.getvalue()).decode()]
        except Exception:  # there was none
            return []

    # ---------- what the user says ----------
    def handle(self, text: str, far: bool = False) -> str | None:
        """What to say if `text` is about this, else None. far: it was asked on their phone or their other computer. While he guards, main.py
        lets through only what the user said."""
        what = asked(text)
        if not what and self.on and (_ME.fullmatch(_plain(text)) or self.state in ("asking", "locked") and _CALM.fullmatch(_plain(text))):
            what = "stop"
        if not what:
            return None
        return {"start": self._start, "stop": self._stop, "status": self._status, "who": self._who, "set pin": self._ask_pin, "drop pin": self._drop_pin}[what](far)

    def came_back(self, text: str) -> bool:
        """Whether they said so in words that others go by too, such as "I'm back", which also brings their windows back (held_place.py)."""
        held = getattr(getattr(self.brain, "workspaces", None), "held", None)
        return bool(held and held.place and _BACK.fullmatch(_plain(text)))

    def _it(self) -> str:
        return "your Mac" if IS_MAC else "your PC"

    def _sign_in(self) -> str:
        return "signing in to your Mac" if IS_MAC else "signing in to Windows"

    def _knows_voice(self) -> bool:
        whose = getattr(self.brain, "my_voice", None)
        return bool(whose and whose.known and self.hears())

    def answerable(self) -> bool:
        """Whether another try at saying who they are could still help."""
        return self._knows_voice() and self.clock() < self._until

    def _phone(self) -> bool:
        phone = getattr(self.brain, "phone", None)
        return bool(phone and phone.alerts.ready())

    def _start(self, far: bool) -> str:
        if self.on:
            return f"I'm guarding it already, {self.user}."
        stage = self.brain.stage
        if stage and stage.presenting:
            return f"You're sharing your screen, {self.user}. Tell me when you're done, and ask me again." if stage.shared else f"Not in the middle of the show, {self.user}."
        if self.brain.gaming and self.brain.gaming.playing and not far:
            return f"Ask me again once you're out of {self.brain.gaming.playing}, {self.user}."
        no_camera = self.photos and not self.camera.there()
        with self._lock:
            self.panel, self._input, self._touches, self._was_locked, self._covered = "", None, [], False, False
            self._shot, first, self._told = {}, not self._told, True
            self.state = "leaving"
            self._save()
        self._show()
        self._wake.set()
        ways = [w for w, has in (("your voice", self._knows_voice()), ("your PIN", bool(self.pin))) if has]
        off = f"{_cap(' or '.join(ways))} calls me off, and so does {self._sign_in()}." if ways else \
            f"{_cap(self._sign_in())} calls me off. For a PIN as well, say set a guard PIN before you go."
        does = ["ask who they are", *(["take a photo"] if self.photos and not no_camera else []), "lock it", *(["alert your phone"] if self._phone() else [])]
        said = f"I'll guard {self._it()}, {self.user}, from the moment you leave it alone. "
        if first:
            said += f"If anyone touches it, I {_and(does)}. "
        if no_camera:
            said += "I can't find a webcam, so there won't be a photo. "
        if first and not self._phone():
            said += "Your phone doesn't take my alerts yet, so I'll tell you when you're back. "
        return said + off

    def _stop(self, far: bool) -> str:
        return f"I've stopped guarding {self._it()}, {self.user}." if self.call_off() else f"I'm not guarding it, {self.user}."

    def _status(self, far: bool) -> str:
        last = f" Someone touched it {_when(self.seen[-1]['at'], self.now())}." if self.on and self.seen and self.state == "locked" else ""
        return f"Yes, {self.user}, I'm guarding {self._it()}.{last}" if self.on else f"No, {self.user}. Say guard my {'Mac' if IS_MAC else 'PC'}, and I will."

    def _who(self, far: bool) -> str:
        if not self.seen:
            return f"Nobody has while I was guarding it, {self.user}."
        last, more = self.seen[-1], len(self.seen) - 1
        when = _when(last["at"], self.now())
        has = last["photo"] and (far or self.brain.stage is not None)
        if has:
            self.brain.stage and self.brain.stage.put_up("Who touched " + self._it(), _cap(when) + ".", kind="touched", shot=last["id"], far=far)
        said = f"Someone touched it {when}, {self.user}. " + ("Here's the photo." if has else "I have no photo of it.")
        return said + (f" There {'is one more' if more == 1 else f'are {more} more'} on the page of what I keep about you." if more else "")

    def _ask_pin(self, far: bool) -> str:
        if far or not self.brain.stage:
            return f"I only take a new PIN on my screen at the computer itself, {self.user}."
        if self.guarding:
            return f"Call me off first, {self.user}."
        self.panel = "set"
        self._show()
        self.brain.stage.window("front")
        return f"Type it on my screen, {self.user}: four to eight digits. I keep only a scrambled form that can't be read back."

    def _drop_pin(self, far: bool) -> str:
        if not self.pin:
            return f"You have no guard PIN, {self.user}."
        self.forget_pin()
        return f"Your guard PIN is gone, {self.user}."

    def forget_pin(self):
        with self._lock:
            self.pin, self.wrong, self.pin_from = None, 0, 0.0
            self._save()
        self._show()

    # ---------- what anyone says or types while he guards ----------
    def voice(self, text: str, heard, to_him: bool) -> str | None:
        """Someone spoke. None: it is the user (or he isn't guarding), so go on with it. Else what to say, "" for nothing, and leave it at that.
        heard: whose voice it is (my_voice.Heard). to_him: he was called by name."""
        if not self.guarding:
            return None
        whose = getattr(self.brain, "my_voice", None)
        mine = whose.surely(heard) if whose and heard is not None else None
        state = self.state
        if mine:
            what = asked(text)
            if state == "watching" and what != "stop" and not _ME.fullmatch(_plain(text)):
                return None  # from across the room
            self.call_off()
            return None if what in ("who", "status") else f"Welcome back, {self.user}. I've stopped guarding {self._it()}."
        if state != "asking":
            return "I'm guarding this computer, so I only listen to its owner." if to_him else ""
        if _SAID_PIN.search(text.lower()):
            return "Type the PIN on my screen. Don't say it out loud."
        if mine is False:
            self._until = 0.0
            self._wake.set()
            return "I don't know that voice. I'm locking this computer."
        return "I can't tell from that who you are. " + ("Say a whole sentence" + (", or type the PIN." if self.pin else ".") if self._knows_voice() else "Type the PIN." if self.pin else "")

    def from_page(self, sent: dict) -> dict:
        """His window sent a PIN: {"do": "try" or "set", "pin"}, or {"do": "close"} for the panel that asks for a new one."""
        do, pin = sent.get("do"), str(sent.get("pin") or "")
        if do == "close" and not self.guarding:
            self.panel = ""
            self._show()
            return {"ok": True}
        if do == "set":
            if self.guarding or self.panel != "set":
                return {"ok": False, "said": "Ask me for a new PIN first."}
            if not PIN.fullmatch(pin):
                return {"ok": False, "said": "Use four to eight digits."}
            with self._lock:
                self.pin, self.wrong, self.pin_from, self.panel = sealed_pin(pin), 0, 0.0, ""
                self._save()
            self._show()
            return {"ok": True}
        if do == "try" and self.guarding:
            return self._try(pin)
        return {"ok": False, "said": ""}

    def _try(self, pin: str) -> dict:
        with self._lock:  # one at a time, or many could be tried at once
            if not self.pin:
                return {"ok": False, "said": "There is no PIN."}
            if self.now() < self.pin_from:
                return {"ok": False, "said": "Too many wrong PINs. I take none for a few minutes."}
            if not is_pin(pin, self.pin):
                self.wrong += 1
                over = self.wrong >= TRIES
                if over:
                    self.wrong, self.pin_from, self._until = 0, self.now() + WAIT, 0.0
                    if self.state == "watching":
                        self._alarm(ask=False)
                self._save()
                self._wake.set()
                left = TRIES - self.wrong
                return {"ok": False, "said": "That's not it either. I'm locking this computer." if over else f"That's not it. {'One try' if left == 1 else f'{left} tries'} left."}
        self.call_off()
        self._aloud(f"Welcome back, {self.user}.")
        return {"ok": True}

    def call_off(self, signed_in: bool = False) -> bool:
        """The user is back. False if he wasn't guarding."""
        with self._lock:
            if not self.on:
                return False
            was, self.state, self.panel, self._shot = self.state, "off", "", {}
            self.wrong, self.pin_from = 0, 0.0
            screen, self._screen = self._screen, None
            self._save()
        self._show()
        if screen:
            threading.Thread(target=self._screen_back, args=(screen,), daemon=True).start()
        if signed_in and was == "locked" and self.seen:
            last = self.seen[-1]
            self._aloud(f"Welcome back, {self.user}. Someone touched {self._it()} {_when(last['at'], self.now())}, so I locked it." + (" Say show me who it was, for the photo." if last["photo"] else ""))
        return True

    # ---------- watching ----------
    def run(self):
        """For ever, on its own thread."""
        while not self._closed:
            if self.on:
                try:
                    self.tick()
                except Exception as e:
                    print(f"[guard] {e.__class__.__name__}: {e}")
            self._wake.wait(LOOK_EVERY if self.on else None)
            self._wake.clear()

    def tick(self):
        now, state = self.clock(), self.state
        is_locked = self.locked()
        if self.on and is_locked is False and self._was_locked:
            self.call_off(signed_in=True)
            return
        self._was_locked = is_locked is True
        if self.guarding and now - self._beat > 60:
            self._beat = now
            self._save()  # when he was last at it, for _load
        if state == "asking":
            if self._was_locked or now >= self._until:
                self._shut()
            return
        if state == "locked" or self._was_locked:
            return
        if state == "leaving":
            idle = self.idle()
            if idle is None:  # he would never notice anyone, and listen to nobody
                self.call_off()
                self._aloud(f"I can't guard {self._it()}, {self.user}. It won't tell me when it is touched.")
            elif idle >= LEFT_ALONE:
                with self._lock:
                    if self.state != "leaving":
                        return
                    self.state, self._input = "watching", now - idle
                    self._save()
                self._own_at = now  # his window changes
                self._show()
        elif state == "watching" and self._touched(now):
            self._alarm()

    def _touched(self, now: float) -> bool:
        """Whether someone is using it."""
        lock = getattr(self.brain.stage, "lock", None)
        covered, was_covered = bool(lock and lock.up), self._covered
        self._covered = covered
        idle = self.idle()
        at = None if idle is None else now - idle
        before, self._input = self._input, at if at is not None else self._input
        if self.own():
            self._own_at = now
        if covered or at is None:
            self._touches = []
            return False
        if was_covered:  # it was taken away, and by a hand
            return True
        if before is None or at <= before + 0.1 or at < self._own_at + OWN_DOING:
            return False
        self._touches = [t for t in self._touches if now - t < WITHIN] + [now]
        return len(self._touches) >= TOUCHES

    def _alarm(self, ask: bool = True):
        with self._lock:
            if self.state != "watching":
                return
            self.state, self._touches = "asking", []
            knows = self._knows_voice()
            self._until = self.clock() + (self.seconds if knows or self.pin else NOBODY_KNOWN) if ask else 0.0
            shot = self._shot = {"done": threading.Event(), "jpeg": b"", "at": self.now()}
        self._show()
        threading.Thread(target=self._take, args=(shot,), name="guard photo", daemon=True).start()
        threading.Thread(target=self._light_up, name="guard screen", daemon=True).start()
        if ask:
            how = "Say something, so that I know your voice, or type the PIN." if knows and self.pin else "Say something, so that I know your voice." if knows else \
                "Type the PIN." if self.pin else "I'm about to lock it."
            self._aloud(f"This computer is guarded. Who are you? {how}", listen=knows)

    def _take(self, shot: dict):
        try:
            if self.photos:
                shot["jpeg"] = self.camera.photo()
        except Exception as e:
            print(f"[guard] no photo: {e.__class__.__name__}: {e}")
        finally:
            shot["done"].set()

    def _aloud(self, text: str, listen: bool = False):
        """On a thread of its own, as he may be in the middle of something."""
        threading.Thread(target=self.say, args=(text, listen), name="guard voice", daemon=True).start()

    def _shut(self):
        """Nobody has said who they are: lock it, once, and tell the user."""
        with self._lock:
            if self.state != "asking":
                return
            self.state, shot = "locked", self._shot
        did = self._was_locked or self._lock_it(shot)
        shot["done"].wait(13)
        with self._lock:  # the user may have called him off meanwhile, and even have him guard again
            if not self._still(shot):
                return
            seen = self._keep(shot, did)
        self._tidy()
        self._alert(seen)
        with self._lock:
            if did or not self._still(shot):
                return
            self.call_off()  # it isn't locked, or that can't be told. Trying again and again might keep the user out

    def _still(self, shot: dict) -> bool:
        return self.state == "locked" and self._shot is shot

    def _keep(self, shot: dict, did: bool) -> dict:
        """Write down that someone was here, with the photo."""
        seen = {"id": secrets.token_hex(8), "at": shot["at"], "locked": did, "photo": False}
        if shot["jpeg"] and self.folder:
            try:
                self.folder.mkdir(parents=True, exist_ok=True)
                (self.folder / f"{seen['id']}.jpg").write_bytes(shot["jpeg"])
                seen["photo"] = True
            except OSError as e:
                print(f"[guard] the photo couldn't be kept: {e}")
        self.seen.append(seen)
        self._was_locked = did and self._was_locked
        self._save()
        self._show()
        return seen

    def _lock_it(self, shot: dict) -> bool:
        """Whether it is known to be locked now."""
        for _ in range(2):
            if not self._still(shot):
                return False
            try:
                self.brain.actions.pc.lock()
            except Exception as e:
                print(f"[guard] couldn't lock it: {e.__class__.__name__}: {e}")
                return False
            until = self.clock() + TAKES / 2
            while self.clock() < until and not self._closed:
                now = self.locked()
                if now:
                    self._was_locked = True
                    return True
                if now is None:
                    return False
                self.pause(0.1)
        return False

    def _alert(self, seen: dict):
        phone = getattr(self.brain, "phone", None)
        if not phone:
            return
        it = self._it()
        text = f"Someone touched {it} at {datetime.fromtimestamp(seen['at']):%H:%M} and didn't say who they were. " + ("I've locked it" if seen["locked"] else "I tried to lock it, but can't tell that it worked") + \
            (", and I have a photo. Ask me who it was." if seen["photo"] else ".")
        try:
            if phone.alerts.on:
                phone.alerts.send(text, short=f"Someone touched {it}. " + ("I've locked it." if seen["locked"] else "It may not be locked."))
        except Exception as e:
            print(f"[guard] the phone couldn't be told: {e.__class__.__name__}: {e}")

    # ---------- his window ----------
    def picture(self) -> dict | None:
        """What his window shows of it."""
        if self.panel == "set" and not self.guarding:
            return {"state": "set"}
        if not self.on:
            return None
        asking = self.state == "asking"
        return {"state": self.state, "pin": bool(self.pin), "voice": asking and self._knows_voice(), "left": max(0, round(self._until - self.clock())) if asking else 0}

    def _show(self):
        if self.brain.stage:
            self.brain.stage.hold_guard(self.picture())

    def _light_up(self):
        """His window comes up over whatever is there, and fills the screen."""
        stage = self.brain.stage
        try:
            self.monitor_on()
            if not stage:
                return
            w, shut = stage.own_window, not stage.bus.watched()
            with self._lock:
                if self.state != "asking":
                    return
                self._screen = {"full": bool(w and w.full), "away": shut or bool(w and w.away)}
            if shut and self.brain.own_sound:
                self.brain.own_sound.show()
            else:
                stage.window("front")
            if w and not w.full and w.mine():
                w.fill(True)
                if not self.on:  # called off meanwhile
                    w.unfill()
        except Exception as e:
            print(f"[guard] {e.__class__.__name__}: {e}")

    def _screen_back(self, was: dict):
        try:
            stage, w = self.brain.stage, self.brain.stage.own_window
            if w and not was["full"]:
                w.unfill()
            if was["away"]:
                stage.window("minimise")
        except Exception as e:
            print(f"[guard] {e.__class__.__name__}: {e}")

    def close(self):
        """He is being closed. In the middle of asking, whoever is there doesn't get rid of him that way."""
        self._closed = True
        with self._lock:
            asking = self.state == "asking"
            self._was_locked = self._was_locked or asking
            self._save()
        self._wake.set()
        if asking:
            try:
                self.brain.actions.pc.lock()
            except Exception as e:
                print(f"[guard] couldn't lock it: {e.__class__.__name__}: {e}")


def _cap(s: str) -> str:
    return s[:1].upper() + s[1:]


def _and(does: list[str]) -> str:
    return does[0] if len(does) == 1 else f"{', '.join(does[:-1])} and {does[-1]}"


def _when(at: float, now: float) -> str:
    """ "at 15:12", "yesterday at 15:12" or "on 24 December at 15:12"."""
    then = datetime.fromtimestamp(at)
    days = (datetime.fromtimestamp(now).date() - then.date()).days
    return ("" if days == 0 else "yesterday " if days == 1 else f"on {then.day} {then:%B} ") + f"at {then:%H:%M}"


def make_guard(cfg, brain, keep: bool = True) -> Guard | None:
    c = cfg.raw.get("guard") or {}
    if not c.get("enabled", True) or not brain.actions:
        return None
    folder = cfg.path(cfg.codex.get("workspace", "./workspace")) if keep else None
    camera = str(c.get("camera") or (cfg.raw.get("gestures") or {}).get("camera") or "")
    return Guard(brain, folder, user=cfg.raw.get("user_name", "sir"), seconds=float(c.get("seconds") or 20), photos=bool(c.get("photo", True)), camera=Camera(camera))
