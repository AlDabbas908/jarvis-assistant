"""The user's iPad as a table of light: "open the holo table", or lay it flat with his page open.

A thing in 3D (solids.py) or a design of theirs (workshop.py) stands on it. Fingers turn it, two of them spread it apart, a part that is
held can be pulled out, and a flick sends it to his display on this computer. The page is hud/static/phone/table.js, and it draws as
solid.js does. This file is what the table can have on it, the flick at this end, and what is said there: while a request comes from
an iPad this is where solids.py puts things up, in place of his own display (hud/stage.py), so it takes the same calls."""
from __future__ import annotations

import json
import math
import re
from urllib.parse import unquote

from .solid_shapes import CantBuild
from .turning import plain

MOST_DESIGNS = 8


def angle(said, otherwise: float) -> float:
    """A number the page sent, or the usual one if it isn't one."""
    try:
        got = float("nan" if isinstance(said, bool) else said)
    except (TypeError, ValueError, OverflowError):
        return otherwise
    return round(got, 3) if math.isfinite(got) else otherwise


_TABLE = r"(?:(?:my |the |your |a )?holo(?:gram|graphic)? ?table|(?:my|the|your) 3 ?d table|tony(?: stark)?'s table)"  # "a 3D table" is a table to be built
_OPEN = re.compile(rf"(?:(?:open(?: up)?|show(?: me)?|bring up|start|give me|switch on|turn on|be) {_TABLE}|{_TABLE}|(?:turn|make) (?:(?:my |the |this )?(?:i ?pad|tablet)|your ?self)(?: into| in to)? {_TABLE}|become {_TABLE})")
_CLOSE = re.compile(rf"(?:close|leave|put away|switch off|turn off|exit) (?:{_TABLE}|the table)")
_IT = r"(?:it|this|that|(?:the|this|that) (?:model|hologram|thing|design|one))"
_THERE = r"(?:(?:my|the|your) )?(?:big |main |other )?(?:pc|computer|mac|laptop|screen|display|monitor|desktop)(?:(?:'s)? (?:screen|display|monitor))?"
_SEND = re.compile(rf"(?:put|send|throw|flick|show|move|pass|get|push) {_IT} (?:over )?(?:on|to|onto|on to|over to|up on) {_THERE}")
_BACK = re.compile(rf"(?:bring|get) (?:me )?{_IT} back(?: (?:here|to me))?|(?:bring|get|take|send|put|give) {_IT} back (?:on|to|onto) (?:the |my )?(?:holo ?)?(?:table|i ?pad)")


class HoloTable:
    def __init__(self, solids=None, workshop=None, *, user: str = "sir"):
        self.solids, self.workshop, self.user = solids, workshop, user
        self.stage = None              # his display on this computer
        self.game = lambda: ""         # the game that is on, if one is
        self.pads = lambda: False      # whether an iPad is connected
        self.card: dict | None = None  # what is on the table, as a card of the display
        self.open: dict = {}           # as Stage has it: "card" is in it while something is up
        self._name = ""                # what the page calls it
        self._send = None              # takes a line for the page, while a request from an iPad is dealt with
        self._sent = ""                # what the page has just sent to the display, and may be called back
        self._held = (-0.55, 0.32)     # how it stands on the table: turned, and tilted
        self._key = ""                 # the design on it, if that is what it is
        self.here = lambda: True       # whether what he is dealing with now was asked from there. Someone may be talking to him at the computer
        self._version = None
        if solids:
            solids.table = self

    # ---------- what can stand on it ----------
    def shelf(self) -> list[dict]:
        """What there is, the user's own first. A thing of light comes whole, so that the page can draw it small. A design is fetched when it is wanted."""
        out = []
        if self.workshop:
            for key, it in list(reversed(list(self.workshop.designs.items())))[:MOST_DESIGNS]:
                out.append({"id": f"design:{key}", "title": it["name"]})
        if self.solids:
            for name in self.solids.ones():
                thing = self.solids.one(name)
                out.append({"id": name, "title": thing["title"], "model": thing["model"]})
        return out

    def thing(self, name: str) -> dict | None:
        """One of them with all the page needs, or None if it isn't there any more."""
        kind, _, key = name.partition(":")
        if kind == "design":
            it = self.workshop.designs.get(key) if self.workshop else None
            drawn = self.workshop.drawn(key) if it else b""
            return {"id": name, "title": it["name"], "text": self.workshop._now(it)["design"]["about"], "v": it["v"], "design": json.loads(drawn)} if drawn else None
        thing = self.solids.one(name) if self.solids else None
        return {"id": name, "title": thing["title"], "text": thing["about"], "how": [list(h) for h in thing["how"]], "model": thing["model"]} if thing else None

    # ---------- the flick ----------
    def throw(self, name: str, yaw: float = -0.55, pitch: float = 0.32, apart: bool = False) -> str:
        """Put it on this computer's display, held as it was on the table. "" when it is there, else why it isn't, to be read."""
        if self.stage is None or getattr(self.stage, "presenting", False):
            return "My display is off just now."
        thing, how = self.thing(name), {"apart": bool(apart), "pose": {"yaw": yaw, "pitch": pitch}}
        if thing is None:
            return "That isn't there any more. Pick another."
        if name.startswith("design:"):
            try:
                self.workshop._put_up(name.partition(":")[2], thrown=how)
            except CantBuild:
                return "That design can't be built any more."
        else:
            self.solids._put_up(self.solids.one(name), how["apart"], pose=how["pose"])
        return ""

    def back(self, name: str) -> bool:
        """Take it off the display again, if it is what is up there."""
        card, up = (self.stage.card or {}) if self.stage and "card" in self.stage.open else {}, self.solids._on.get("") if self.solids else None
        mine = card.get("key") == name if name.startswith("design:") else bool(up and card.get("key") == up.key and up.thing["title"] == (self.solids.one(name) or {}).get("title"))
        if mine:
            self.stage.hide("card")
        return mine

    # ---------- while something is asked from an iPad ----------
    def begin(self, on, send):
        """on: how the page's table is, or None if what asks can't be one. "-" is an empty one, "~" and a name what it has sent to the display, and else
        it is what stands there: its name, whether it is apart (1 or 0), how far it is turned and tilted. send(line): to the page."""
        name, apart, yaw, pitch = ((on or "") + ";;;").split(";")[:4]
        name, gone = unquote(name)[:200], name.startswith("~")
        self._sent, name = name[1:] if gone else "", "" if gone or name == "-" else name
        self._held = angle(yaw, -0.55) % (2 * math.pi), max(-1.5, min(1.5, angle(pitch, 0.32)))
        self._send = send if on is not None else None
        thing = self.thing(name) if self._send and name and name != self._name else None
        if not name or self._send is None:
            self.card, self.open, self._name = None, {}, ""
        elif name != self._name or self.card is None:
            self._name = name
            self.card, self.open = ({"id": name, "title": thing["title"], "key": name, "kind": "design" if "design" in thing else "model"}, {"card": {}}) if thing else (None, {})
            if thing and "model" in thing and self.solids:  # picked there by hand, so "take it apart" is about it
                from .solids import Up

                self.solids._on["table"] = Up(self.solids.one(name), key=name)
        if self.card and apart:
            self.card["apart"] = apart == "1"  # fingers may have done that since
        key = self._key = name.partition(":")[2] if self.card and name.startswith("design:") else ""
        self._version = self.workshop.designs[key]["v"] if key and key in self.workshop.designs else None

    def end(self):
        """The request is dealt with. A design that was changed by it is sent again."""
        try:
            if self._version is not None and self._send and self.card:
                it = self.workshop.designs.get(self._name.partition(":")[2])
                if it and it["v"] != self._version and (thing := self.thing(self._name)):
                    self._send({"card": {**thing, "kind": "model"}})
        finally:
            self._send = None

    def asked(self) -> bool:
        return self._send is not None and self.here()

    # the calls of the display that solids.py makes
    def paper_away(self):
        pass

    def window(self, what: str):
        pass

    def put_up(self, title: str, text: str, kind: str = "model", **more):
        thing = self.solids._on["table"].thing
        ones = self.solids.ones()
        self._name = next((n for n, x in ones.items() if x is thing), "") or next((n for n, x in ones.items() if x["title"] == thing["title"]), "")
        self.card, self.open = {"id": self._name, "title": title, "text": text, "kind": kind, **more}, {"card": {}}
        self._line({"card": {"id": self._name, "title": title, "text": thing["about"], "how": [list(h) for h in thing["how"]], "kind": kind, "model": more["model"], "apart": more["apart"], "part": more["part"]}})

    def change_card(self, key: str, seconds: float, **new):
        if new and self.card and self.card.get("key") == key:  # sent also when it seems to be so already: fingers change it too
            self.card = {**self.card, **new}
            self._line({"table": {k: v["do"] if k == "order" else v for k, v in new.items()}})

    def hide(self, what: str):
        self.card, self.open, self._name = None, {}, ""
        self._line({"table": {"clear": True}})

    def _line(self, line: dict):
        if self._send:
            self._send(line)

    # ---------- by voice ----------
    def handle(self, text: str) -> str | None:
        """What to say to "open the holo table", and at the table to "put it on my screen", "bring it back" or "close the table". None: something else."""
        t = plain(text)
        if self._key and self.asked():
            self.workshop._about(self._key)  # so "make it wider" is about that one
        if _OPEN.fullmatch(t):
            if self.asked():
                self._line({"table": {"open": True}})
                return f"Here it is, {self.user}."
            if not self.pads():
                return f"That's for your iPad, {self.user}. Say connect my iPad first, then open my page there and lay it flat."
            return f"Open my page on your iPad, {self.user}, and tap Holo table. After that, laying it flat is enough."
        if not self.asked():
            return None
        if _CLOSE.fullmatch(t):
            self._line({"table": {"close": True}})
            return "Table's away."
        if self.card and _SEND.fullmatch(t):
            wrong = self.throw(self._name, *self._held, apart=bool(self.card.get("apart")))
            if wrong:
                return wrong
            self._line({"table": {"sent": True}})
            self.card, self.open, self._name = None, {}, ""
            return "It's on your screen." if not self.game() else "It's on my screen, for when you're out of the game."
        if not self.card and self._sent and _BACK.fullmatch(t) and (thing := self.thing(self._sent)):
            self.back(self._sent)
            self._line({"card": {**thing, "kind": "model"}})
            return "Here it is."
        return None
