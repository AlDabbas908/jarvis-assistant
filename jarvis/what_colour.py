"""A single pixel at the pointer, and a short-lived colour for the next question."""
from __future__ import annotations

import colorsys
import re
import threading

from .request_words import after_preface
from . import failures
from .actions.pc import ActionError
from .conversation import hidden, unkept
from .personality import normalize
from .picture_reader import POINT
from .selection import make_desk

_ASK = re.compile(
    r"(?:please )?(?:(?:can|could|would) you (?:tell me )?|tell me )?"
    rf"(?:what colou?r is (?:this|that)(?: pixel)?(?: (?:here|on (?:my|the) screen|{POINT}))?"
    r"|what colou?r (?:this|that) is"
    rf"|what colou?r (?:is )?{POINT}|what colou?r am i pointing (?:at|to)"
    rf"|what(?:'s| is) the colou?r (?:of this pixel|{POINT})"
    rf"|(?:pick|copy|name|sample) (?:this colou?r|the colou?r {POINT}))(?: please)?")
_FOLLOW = re.compile(
    r"(?:and |now )?(?:(?:what(?:'s| is) (?:that|it) )?in r ?g ?b"
    r"|(?P<lighter>(?:make (?:it|that) )?(?:a bit |a little |slightly )?lighter))(?: please)?")
PRIVATE = "Ask me at this computer while it's unlocked and in private."
_KEY = "what_colour"


def name(rgb: tuple[int, int, int]) -> str:
    """Everyday names. Treat nearly neutral colours separately, where hue is unreliable."""
    hue, light, saturation = colorsys.rgb_to_hls(*(c / 255 for c in rgb))
    if max(rgb) < 17:
        return "black"
    if min(rgb) > 244:
        return "white"
    if max(rgb) - min(rgb) < 12 or saturation < .09:
        return "dark grey" if light < .35 else "light grey" if light > .68 else "grey"
    degrees = hue * 360
    if 12 <= degrees < 46 and light < .39:
        return "brown"
    if (degrees < 12 or degrees >= 340) and light > .68:
        return "pink"
    if 170 <= degrees < 190 and light >= .44:
        return "cyan"
    shades = ((12, "red"), (43, "orange"), (70, "yellow"), (92, "lime"), (160, "green"),
              (197, "teal"), (255, "blue"), (285, "purple"), (318, "magenta"), (345, "pink"), (360, "red"))
    shade = next(word for end, word in shades if degrees < end)
    return ("dark " if light < .24 else "light " if light > .7 else "") + shade


class WhatColour:
    def __init__(self, brain):
        self.brain = brain
        self.recent = self.timer = None
        self.turn = -1
        self.lock = threading.RLock()

    @property
    def enabled(self):
        return (self.brain.cfg.raw.get(_KEY) or {}).get("enabled", True)

    def forget(self, turn=None):
        with self.lock:
            if self.recent is None or turn is not None and turn != self.turn:
                return
            self.timer.cancel()
            self.recent = self.timer = None
            if self.brain.stage:
                self.brain.stage.forget_card(_KEY)

    def _here(self):
        b = self.brain
        return b.at_unlocked_computer() and not (
            b.screenshots.covered() or b.show_off.on or b.show_off.covered or b.house_party and b.house_party.on
            or getattr(b.stage, "party", False) or getattr(getattr(b.stage, "bus", None), "showcase", None)
            or getattr(b.actions._job, "on", False))

    def handle(self, text):
        b = self.brain
        words = normalize(after_preface(text).replace("’", "'"))
        with self.lock:
            rgb = self.recent
            follow = rgb and self.turn + 1 == b.deeds.turn and _FOLLOW.fullmatch(words)
            if not follow:
                self.forget()
                if not _ASK.fullmatch(words):
                    return
            if b._mid_something() or b.circling and b.circling.waiting or b.pipelines and (b.pipelines.match(text) or b.pipelines.teaching(text)):
                self.forget()
                return
            if not self.enabled or not b.actions or not b.screen_help:
                self.forget()
                return self._reply(text, "Picking colours or screen access is switched off. Check my settings.")
            if not self._here():
                self.forget()
                return self._reply(text, PRIVATE)
            if not follow:
                try:
                    rgb = b.screen_help.eyes.colour_at_pointer(b.actions.pc)
                except ActionError as e:
                    return self._reply(text, str(e))
                except Exception as e:
                    why = failures.caught(e) if failures.kind(e) != "other" else "I don't know why. I'll wait. Try pointing somewhere else."
                    return self._reply(text, "I couldn't see the colour there. " + why)
                if not self._here():
                    return self._reply(text, PRIVATE)
            elif follow["lighter"]:
                # Mix in one eighth white. Round up so even very pale colours reach white.
                rgb = tuple(c + (255 - c + 7) // 8 for c in rgb)
            return self._show(text, rgb, follow)

    def _show(self, text, rgb, follow):
        b = self.brain
        code = "#%02X%02X%02X" % rgb
        shade, values = name(rgb), ", ".join(map(str, rgb))
        if follow and not follow["lighter"]:
            said = f"RGB {values}."
        elif follow and rgb == self.recent:
            said = "That's already white."
        else:
            try:
                desk = getattr(b.selection, "desk", None) or getattr(b.copied, "desk", None) or make_desk(b.actions.pc)
                from .copied import changing
                with changing(desk):
                    desk.put_on_clipboard(code, passing=True)  # leave the code out of clipboard history
                said = f"That's {shade}. I copied the hex code."
            except Exception as e:
                failures.note_error(b, e)  # the reply itself stays private, including the colour
                why = failures.caught(e) if failures.kind(e) != "other" else "I don't know why. I'll wait. Copy it from the card."
                said = f"That's {shade}. I couldn't copy the colour. {why}"
        if self.timer:
            self.timer.cancel()
        self.recent, self.turn = rgb, b.deeds.turn
        self.timer = threading.Timer(60, self.forget, args=(self.turn,))
        self.timer.daemon = True
        self.timer.start()
        card = dict(title="Colour", kind=_KEY, key=_KEY, private=True,
                    text=unkept(f"{shade.capitalize()}\n{code}\nRGB {values}"))
        return self._reply(text, unkept(f"{said} {code}"), unkept(said), card)

    def _reply(self, text, answer, spoken=None, card=None):
        from .brain import Decision, Reply

        self.brain.history.append((text, hidden(answer, "I showed you a colour.")))
        return Reply(answer, spoken or answer, Decision("instant", "colour under the pointer"), "instant",
                     details={"local": "what_colour"}, card=card)
