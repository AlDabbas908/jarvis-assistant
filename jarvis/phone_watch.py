"""Talking to Jarvis from an Apple Watch: raise the wrist and say "Hey Siri, ask Jarvis".

A watch shows no web page and has no Tailscale. But it runs the user's shortcuts, and while the iPhone is near, all it sends goes
out through that, and so through the iPhone's Tailscale. So this is a third shortcut (tools/make_shortcut.py watch), which goes as
the one for the car does (phone_car.py): Siri asks and listens, and is told what comes next. Without the iPhone near it, the watch
can't reach him, and nothing here can change that: his line is never opened to the internet for it.

It differs in two things. Siri reads the answers, as Apple doesn't say whether a watch plays a sound from a shortcut. And he knows
that they are on their watch, not driving."""
from __future__ import annotations

import re

from .hud import STATIC
from .personality import normalize
from .phone_button import kind
from .phone_car import Car

FILE = STATIC / "phone" / "jarvis-watch.shortcut"  # signed by Apple's tool on a Mac, as an iPhone takes no other. It holds no key
NAME = "/Ask%20Jarvis.shortcut"  # not the car's name: with both on the iPhone, Siri has to know which one is meant

_WATCH = r"(?:(?:my |the |an? )?(?:apple |i)?watch|my wrist)"
_YOU = r"(?:you|yourself|jarvis)"
_WANT = r"(?:help me |let me |i want to |can you |can i |how do i |how can i )?"
_ASKED = re.compile(rf"(?:please )?{_WANT}(?:(?:set {_YOU} up|(?:set up|add|connect|put|get|use|install) {_YOU}) (?:on|to|with|for|through|from) {_WATCH}|(?:set up|connect|pair|link|add) (?:my |the )?(?:apple |i)?watch(?: (?:to|with) {_YOU})?)(?: please)?|"
                    rf"(?:let me |i want to |can i |how (?:do|can) i )(?:call|talk to|speak to|reach|ask|use) {_YOU} (?:from|on|through|with|using|by) {_WATCH}")
_OFF = re.compile(r"(?:please )?(?:(?:disconnect|unpair|unlink|forget|lock out) (?:my |the )?(?:old |lost )?(?:apple |i)?watch|(?:take|get) yourself off my (?:apple |i)?watch)(?: please)?|(?:i(?:'ve| have)? lost|someone (?:stole|has|took)) my (?:apple |i)?watch")


class Watch(Car):
    KIND = "watch"
    HOW = {"wrist": True}

    @staticmethod
    def there() -> bool:
        return FILE.is_file()

    def _own(self) -> bool:
        return False

    def handle(self, text: str) -> str | None:
        """What to say to "set yourself up on my Apple Watch" or "disconnect my watch", else None."""
        t, phone = normalize(text.replace("’", "'")), self.phone
        if _OFF.fullmatch(t):
            return self.disconnect()
        if not _ASKED.fullmatch(t):
            return None
        if not self.there():
            return f"This version of me can't do that yet, {phone.user}."
        if not any(not p.get("button") and p["name"] not in ("iPad", "tablet") for p in phone.phones):  # a watch belongs to an iPhone
            return f"Your iPhone has to be connected first, {phone.user}, as your watch reaches me through it. Say connect my phone, then ask me again."
        self._asked = phone.clock()
        return f"Open me on your iPhone, {phone.user}. The steps are there."

    def disconnect(self) -> str:
        phone = self.phone
        with phone._lock:
            left = [p for p in phone.phones if kind(p) != self.KIND]
            if len(left) == len(phone.phones):
                return f"Your watch isn't connected to me, {phone.user}."
            phone.phones = left
            phone._save()
        phone.did("disconnected your watch", why="say “set yourself up on my Apple Watch” to let it back in")
        return f"Done, {phone.user}. Your watch can't reach me any more."
