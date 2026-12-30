"""One press on the iPhone, and he listens: the Action button, a double tap on its back, or "Siri, Jarvis".

A web page can't do that: an iPhone opens it without the microphone, and asks for that again each time. Apple's own Shortcuts
app can. The shortcut (tools/make_shortcut.py) takes what is said as text, sends it here, plays his voice, and listens again
if he asked something. It comes in by the same line as the page (phone.py), past the same checks, with a key of its own that
does nothing but this: it can't read the conversation, change the alerts or let another phone in. It is made by a phone that
is in already, and goes with the rest at "disconnect my phone".

The Shortcuts app gives up on an answer after about a minute. What takes longer is still done, and follows as an alert."""
from __future__ import annotations

import io
import json
import re
import secrets
import threading
import wave

import numpy as np

from .hud import STATIC
from .personality import normalize

FILE = STATIC / "phone" / "jarvis.shortcut"  # signed by Apple's tool on a Mac, as an iPhone takes no other. It holds no key
PATIENCE = 40.0        # seconds the phone is kept waiting, his voice included in the making of it
SHOWN_FOR = 600.0      # seconds "set up my iPhone button" waits for the page to be opened
OTHERS = ("car", "watch", "share", "place")  # shortcuts with a key of their own, next to the button's

_IT = r"(?:(?:my|the|your|an?) )?(?:i ?phone(?:'s)? )?(?:action button|button(?: on my i ?phone)?|shortcut(?: on my i ?phone)?)"
_ASKED = re.compile(rf"(?:please )?(?:(?:help me |let me |i want to |can you |how do i )?(?:set up|add|connect|make|get|use|put you on|install)) (?=.*(?:i ?phone|action button)){_IT}"
                    r"(?: (?:to (?:call|talk to|reach) you|for you))?(?: please)?|"
                    r"(?:let me |i want to |can i |how do i )(?:call|talk to|reach) you (?:with|from|by pressing|using) (?:(?:one press|one tap|the press of a button)(?: on my i ?phone)?|(?=.*(?:i ?phone|action button))" + _IT + ")")


def supports(name: str, what: str) -> bool:
    if what == "place":
        return name == "iPhone"
    return name in ("iPhone", "iPad") if what == "share" else name not in ("iPad", "tablet")


def kind(p: dict) -> str:
    """What the key of this entry of Phone.phones is for: "button", one of OTHERS, or "" for the page itself."""
    return next((k for k in OTHERS if p.get(k)), "button") if p.get("button") else ""


class PhoneButton:
    def __init__(self, phone):
        self.phone = phone
        self._voices: dict[str, bytes] = {}   # by the fingerprint of a button's key: what he said last, until it is fetched
        self._asked = float("-inf")           # when the steps were asked for by voice
        self.asks = lambda: False             # whether he waits for an answer, as in "Shut down the PC? Say yes to go ahead". Set by main

    @staticmethod
    def there() -> bool:
        return FILE.is_file()

    # ---------- setting it up ----------
    def handle(self, text: str) -> str | None:
        """What to say to "set up my iPhone button", else None."""
        if not _ASKED.fullmatch(normalize(text)):
            return None
        phone = self.phone
        if not self.there():
            return f"This version of me doesn't have the iPhone button yet, {phone.user}."
        if not any(not p.get("button") and p["name"] not in ("iPad", "tablet") for p in phone.phones):  # an iPad has no such button
            return f"Your phone has to be connected first, {phone.user}. Say connect my phone, then ask me again."
        self._asked = phone.clock()
        return f"Open me on your iPhone, {phone.user}. The steps are there."

    def shown(self, mark: str) -> str:
        """What the page of the phone with this fingerprint does about it: "show" the steps, "offer" them, or nothing ("set", "")."""
        if not self.there():
            return ""
        if self.phone.clock() - self._asked < SHOWN_FOR:
            return "show"
        return "set" if any(p.get("button") == mark and kind(p) == "button" for p in self.phone.phones) else "offer"

    def new_key(self, mark: str, what: str = "button") -> str | None:
        """What is pasted into the shortcut, for the phone with this fingerprint. One it had before for the same
        stops working. what: as kind() says it."""
        from .phone import _print_of

        phone, key = self.phone, secrets.token_urlsafe(32)
        with phone._lock:
            mine = next((p for p in phone.phones if p["key"] == mark and not p.get("button")), None)
            if mine is None or not supports(mine["name"], what):
                return None
            # In front: the phone used last is the last one
            phone.phones = [{"key": _print_of(key), "name": mine["name"], "since": phone.today(), "button": mark, **({what: True} if what in OTHERS else {})},
                            *(p for p in phone.phones if p.get("button") != mark or kind(p) != what)]
            phone._save()
        if what == "button":
            self._asked = float("-inf")
        if phone.log:
            phone.log.write("phone", button=mine["name"], what=what)
        return json.dumps({"at": f"https://{phone.host}:{phone.port}", "key": key})

    # ---------- a press ----------
    def press(self, text: str, mark: str, allowed) -> dict:
        """Deal with what was said, and give what the shortcut needs: "say" in words, "voice" when /api/voice has it as sound,
        "more" when he asked something. The last two are left out, not empty: that is what the shortcut can tell apart."""
        phone = self.phone
        self._voices.pop(mark, None)
        if not text:
            return {"say": f"I didn't hear anything, {phone.user}."}
        begun, late = threading.Event(), threading.Event()
        until = phone.clock() + PATIENCE

        def may() -> bool:  # called as its turn begins
            begun.set()
            if late.is_set():
                phone.speaker.gone = True
            return allowed()
        lines = phone.turn(text, None, True, may, ahead=float("inf"), mark=mark)
        said, sound, rate, done = "", [], getattr(phone.speaker.inner, "sample_rate", 24000), False
        private = False
        for raw in lines:
            e = json.loads(raw) if raw.strip() else {}
            done = bool(e.get("done"))
            if e.get("said", {}).get("who") in ("him", "fault"):
                private |= bool(e["said"].get("private"))
                said = e["said"]["text"]
            if "sound" in e:
                sound.append(e["sound"])
                rate = e["rate"]
            if done or phone.clock() > until:
                break
        if done and not begun.is_set():
            return {"say": "Stopped."}
        if not done:
            late.set()
            if begun.is_set():
                phone.speaker.gone = True  # the rest of it is done without his voice
            tells = phone.alerts.ready("phone")
            threading.Thread(target=self._later, args=(lines, tells), daemon=True).start()
            said = f"I'm still on it, {phone.user}. " + ("I'll let you know when it's done." if tells else "The answer will be on my page on your phone.")
        heard = [np.frombuffer(phone.bytes_of(s), "<i2") for s in sound]
        if not done and phone.speaker.can:
            try:
                heard.append((np.clip(np.ravel(phone.speaker._made(said, 1.0)), -1, 1) * 32767).astype("<i2"))
            except Exception as e:  # the phone reads the words itself
                print(f"(phone: no voice for the button: {e})")
                heard = []
        out = {"say": said or f"Done, {phone.user}."}
        if heard and not private:
            self._voices[mark] = as_wav(np.concatenate(heard), rate)
            out["voice"] = "yes"
        if done and (re.search(r"\?\s*$", said) or self.asks()):
            out["more"] = "yes"
        return out

    def _later(self, lines, tells: bool):
        """See the rest of a long one through. The locked screen only says that there is an answer, as anyone may be looking."""
        for _ in lines:
            pass
        if tells:
            self.phone.alerts.answered()

    def voice(self, mark: str) -> bytes | None:
        return self._voices.pop(mark, None)


def as_wav(sound: np.ndarray, rate: int) -> bytes:
    out = io.BytesIO()
    with wave.open(out, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(sound.astype("<i2").tobytes())
    return out.getvalue()
