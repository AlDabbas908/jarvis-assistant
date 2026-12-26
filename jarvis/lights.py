"""The lights inside and around the PC: "turn off my lights", "lights back on", "are my lights on?", "make my lights blue".

There are two ways to them, and never both at once, as two programs working the same lights get in each other's way.

The first is the user's own script (rgb.ps1), which Claude Code made on their PC. He only calls it: with `status`
to see how things are, which is quick, and with `on` or `off`, which takes up to ten seconds and brings Armoury Crate up for a
moment. So he answers at once, does that on a thread of its own, and speaks up again only if it didn't work.

That does on and off only. In a game he asks first, as Armoury Crate would come up over it, and with the PC locked it can't be done.

Where there is no such script it is OpenRGB (open_rgb.py), if the user has it running: on and off, colours, brightness and
effects, on most makes, at once and with nothing coming up. Where that isn't there either he says so, and offers to show how to
set it up, risks first. He never installs or starts anything for this, and never touches the lights without being asked.
No model calls.
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
import threading
import time
from pathlib import Path

from . import open_rgb
from .actions.pc import ActionError
from .mac import IS_MAC

SCRIPT = "~/.claude/tools/rgb/rgb.ps1"
WAIT = 90.0        # seconds for the script to switch them: its own waits come to 76
LOOK = 5.0         # and to say how they are, which takes it well under one
THEM = 180.0       # how long "turn them back on" still means the lights
SETTLE = 30.0      # how long other work waits for Armoury Crate to be out of the way

_LIGHTS = (r"(?:(?:all(?: of)? )?(?:the |my |your )?(?:(?:pc|computer|desktop|rgb|r g b|led|case|tower)(?:'s)? )?(?:lights|lighting|leds)|"
           r"(?:the |my )?(?:(?:pc|computer|case)(?:'s)? )?(?:rgb|r g b)(?:'?s)?)(?: (?:on|in|of) (?:the|my) (?:pc|computer|case))?")
_AGAIN = r"(?: again| back on again| now)?"
_SWITCH = r"(?:turn|switch|put|flick|flip|shut|power)"
_OFF = re.compile(rf"{_SWITCH} (?:back )?off {_LIGHTS}{_AGAIN}|{_SWITCH} {_LIGHTS} (?:back )?off{_AGAIN}|{_LIGHTS} (?:back )?off{_AGAIN}|"
                  rf"(?:kill|cut|douse) {_LIGHTS}|lights out|no more {_LIGHTS}")
_ON = re.compile(rf"{_SWITCH} (?:back )?on {_LIGHTS}{_AGAIN}|{_SWITCH} {_LIGHTS} (?:back )?on{_AGAIN}|{_LIGHTS} (?:back )?on{_AGAIN}|"
                 rf"(?:bring|give me) (?:back )?{_LIGHTS}(?: back)?(?: on)?")
_TOGGLE = re.compile(rf"(?:toggle|flip|switch) {_LIGHTS}")
_ASKS = re.compile(rf"(?:are|is) {_LIGHTS} (?:still )?(?:on|off)(?: or (?:on|off))?(?: right now)?|did {_LIGHTS} (?:go|come|turn) (?:back )?(?:on|off)|(?:what's|what is) the state of {_LIGHTS}")
_THEM = re.compile(rf"{_SWITCH} (?:them|those|all of them) (?:back )?(?P<a>on|off){_AGAIN}|{_SWITCH} (?:back )?(?P<b>on|off) (?:them|those){_AGAIN}|(?:and )?back (?P<c>on|off){_AGAIN}")


def asked(text: str) -> str | None:
    """on, off, toggle or status, if that is all that was said."""
    from .actions.runner import normalize

    t = normalize(text.replace("’", "'"))
    return next((how for how, said in (("off", _OFF), ("on", _ON), ("toggle", _TOGGLE), ("status", _ASKS)) if said.fullmatch(t)), None)

COLOURS = {
    "red": (255, 0, 0), "dark red": (110, 0, 0), "crimson": (220, 0, 30), "orange": (255, 80, 0), "dark orange": (200, 50, 0), "amber": (255, 110, 0), "gold": (255, 140, 0),
    "golden": (255, 140, 0), "yellow": (255, 200, 0), "lime": (120, 255, 0), "lime green": (120, 255, 0), "green": (0, 255, 0), "light green": (90, 255, 90), "dark green": (0, 90, 0),
    "mint": (60, 255, 140), "teal": (0, 160, 130), "turquoise": (0, 255, 180), "cyan": (0, 255, 255), "aqua": (0, 255, 255), "ice blue": (90, 200, 255), "sky blue": (40, 160, 255),
    "light blue": (70, 170, 255), "blue": (0, 0, 255), "dark blue": (0, 0, 90), "navy": (0, 0, 80), "navy blue": (0, 0, 80), "indigo": (60, 0, 200), "violet": (130, 0, 255),
    "purple": (150, 0, 255), "dark purple": (70, 0, 110), "light purple": (180, 90, 255), "lavender": (170, 110, 255), "magenta": (255, 0, 255), "pink": (255, 20, 110), "hot pink": (255, 0, 100),
    "light pink": (255, 90, 150), "rose": (255, 0, 90), "white": (255, 255, 255), "warm white": (255, 170, 90), "cool white": (200, 225, 255), "cold white": (200, 225, 255)}
# What he is asked for, and what the makers call it, the closest first.
EFFECTS = {
    "breathing": ("breathing", "breathe", "breath", "pulse", "pulsing", "fade"), "rainbow": ("rainbow", "rainbow wave", "spectrum cycle", "spectrum", "color cycle", "colour cycle"),
    "colour cycle": ("spectrum cycle", "color cycle", "colour cycle", "cycle", "cycling", "color shift", "rainbow"), "wave": ("wave", "rainbow wave", "color wave", "colour wave"),
    "flashing": ("flashing", "flash", "blinking", "blink", "strobe"), "still": ("static", "direct", "custom"), "reactive": ("reactive", "ripple"), "comet": ("comet", "meteor", "chase"),
    "starry night": ("starry night", "starry", "stars", "twinkle"), "music": ("music", "audio", "sound")}
_NAMED = {"breathing": "breathing", "breathe": "breathing", "pulse": "breathing", "pulsing": "breathing", "pulsate": "breathing", "rainbow": "rainbow", "rainbows": "rainbow", "rainbow wave": "rainbow",
          "colour cycle": "colour cycle", "color cycle": "colour cycle", "colour cycling": "colour cycle", "color cycling": "colour cycle", "cycle colours": "colour cycle", "cycle colors": "colour cycle",
          "cycle through colours": "colour cycle", "cycle through colors": "colour cycle", "change colours": "colour cycle", "change colors": "colour cycle", "spectrum": "colour cycle", "spectrum cycle": "colour cycle",
          "wave": "wave", "flash": "flashing", "flashing": "flashing", "blink": "flashing", "blinking": "flashing", "strobe": "flashing", "static": "still", "stay still": "still", "reactive": "reactive",
          "comet": "comet", "starry night": "starry night"}
_MINE = _LIGHTS.replace("|your ", "")  # "make your lights violet" is about his display
_ONE_OF = lambda names: "|".join(sorted(map(re.escape, names), key=len, reverse=True))
_MAKE = r"(?:make|turn|set|change|put|switch|paint|have)"
_COLOUR = rf"(?:to |all |into )?(?:a |an |the )?(?:nice )?(?:colou?r )?(?P<colour>{_ONE_OF(COLOURS)})(?: (?:please|now|instead))?"
_TO_COLOUR = re.compile(rf"{_MAKE} (?:{_MINE}|(?P<them>them|those)) {_COLOUR}|{_MAKE} the colou?r of {_MINE} {_COLOUR.replace('<colour>', '<c2>')}|"
                        rf"{_MAKE} {_MINE}(?:'s?)? colou?r {_COLOUR.replace('<colour>', '<c3>')}|{_MINE} {_COLOUR.replace('<colour>', '<c4>')}|(?:give me )?(?P<c5>{_ONE_OF(COLOURS)}) (?:pc |computer |rgb )?(?:lights|lighting)")
_PERCENT = r"(?P<n>\d{1,3}|half|full|max|maximum|minimum)(?: ?%| percent| per cent)?(?: brightness)?"
_TO_LEVEL = re.compile(rf"(?:{_MAKE}|dim|brighten|lower|raise|turn (?:up|down)) (?:the brightness of )?(?:{_MINE}|(?P<them>them|those))(?:'s?)?(?: brightness)?(?: (?:up|down))? (?:to|at) {_PERCENT}")
_BIT = r"(?: (?:a (?:little|bit|little bit|lot)|some|slightly))?(?: more)?"
_DIMMER = re.compile(rf"(?:dim|lower|turn down) (?:the brightness of )?(?:{_MINE}|(?P<them>them|those)){_BIT}|turn (?:{_MINE}|(?P<t2>them|those)) down{_BIT}|make (?:{_MINE}|(?P<t3>them|those)){_BIT} (?:dimmer|darker|less bright)")
_BRIGHTER = re.compile(rf"(?:brighten|raise|turn up) (?:up )?(?:the brightness of )?(?:{_MINE}|(?P<them>them|those)){_BIT}|turn (?:{_MINE}|(?P<t2>them|those)) up{_BIT}|make (?:{_MINE}|(?P<t3>them|those)){_BIT} brighter")
_TO_EFFECT = re.compile(rf"(?:{_MAKE}|let) (?:{_MINE}|(?P<them>them|those)) (?:to |on |in |do )?(?:a |an |the )?(?:slow )?(?P<effect>{_ONE_OF(_NAMED)})(?: (?:effect|mode|pattern|lighting))?|"
                        rf"{_MINE} (?:on |to )?(?P<e2>{_ONE_OF(_NAMED)})(?: (?:effect|mode))|rainbow lights|(?:pulse|flash|cycle) {_MINE}")
_WHICH = re.compile(rf"(?:what|which) (?:lighting |light )?(?:effects|modes|patterns)(?: (?:can|do|does) {_MINE} (?:do|have|know|show)| (?:are there )?for {_MINE})|what can {_MINE} do")

_SET_UP = """Nothing on this computer lets me work its lights yet. **I haven't installed anything, and won't.**

**Try this first, it has no risk.** Windows 11 can set colours itself for some keyboards, mice and strips: say "open dynamic lighting settings". If yours are listed there, use that. I can't work that page for you.

**OpenRGB** is a free program that knows most makes, and lets me ask it for on and off, colours, brightness and effects.

**The risks, before you decide**
- Makers don't publish how their lights work, so OpenRGB had to work it out. Its own page says some devices were damaged in the past. Look yours up first.
- Only one program can work the lights. The maker's own (Armoury Crate, iCUE, Synapse and the like) has to be off for good, with its background service. Two at once can confuse the hardware.
- For memory and some motherboards it needs a driver, PawnIO, and to be run as administrator. Some games with strict anti-cheat may refuse that.

**If you want it**
- [ ] Look your parts up at openrgb.org/devices
- [ ] Turn the maker's own lighting program off
- [ ] Get OpenRGB from openrgb.org/releases.html, nowhere else
- [ ] Open it and see that your lights are listed
- [ ] On its SDK Server tab, press Start Server, and leave it open
- [ ] Say "turn my lights blue"
"""


def _level(said: str) -> int:
    return {"half": 50, "full": 100, "max": 100, "maximum": 100, "minimum": 10}.get(said) or min(100, int(said))


def asked_more(text: str, them: bool = False) -> tuple[str, str, int] | None:
    """(colour, "blue", 0), (brightness, "down", 0), (brightness, "set", 40), (effect, "rainbow", 0) or (effects, "", 0). them: whether "them" is the lights."""
    from .actions.runner import normalize

    t = normalize(text.replace("’", "'").replace("%", " percent")).replace("-", " ")
    t = re.sub(r"[ ,]+", " ", t).strip()
    ok = lambda m: m and (them or not any(v for k, v in m.groupdict().items() if k in ("them", "t2", "t3")))
    if ok(m := _TO_COLOUR.fullmatch(t)):
        return "colour", next(v for k, v in m.groupdict().items() if v and k != "them"), 0
    if ok(m := _TO_LEVEL.fullmatch(t)):
        return "brightness", "set", _level(m["n"])
    if ok(_DIMMER.fullmatch(t)):
        return "brightness", "down", 0
    if ok(_BRIGHTER.fullmatch(t)):
        return "brightness", "up", 0
    if ok(m := _TO_EFFECT.fullmatch(t)):
        return "effect", _NAMED[m["effect"] or m["e2"] or re.match(r"rainbow|pulse|flash|cycle colours|cycle", t)[0].replace("cycle", "cycle colours")], 0
    return ("effects", "", 0) if _WHICH.fullmatch(t) else None


def colour(said: str) -> tuple[tuple, str]:
    """((r, g, b), what to call it) for a name or #RRGGBB."""
    s = re.sub(r"[\s-]+", " ", said.strip().lower())
    if re.fullmatch(r"#?[0-9a-f]{6}", s):
        return tuple(bytes.fromhex(s[-6:])), "that colour"
    if s not in COLOURS:
        raise ActionError(f"I don't know the colour \"{said.strip()[:40]}\". Try a plain one, like blue or warm white.")
    return COLOURS[s], s


class Open:
    """Lights of any make, through OpenRGB. Each change is done when it returns, so there is nothing to wait for."""

    STEP = .25
    LEAST = .1  # "dimmer" never puts them out

    def __init__(self, file: Path | None = None, port: int = open_rgb.PORT):
        self.file, self.port = file, port
        self.kept: list[dict] = []  # how they were before he put them out, for "lights on"
        self.seen = False           # whether OpenRGB has ever answered here
        self._lock = threading.RLock()
        try:
            d = json.loads(file.read_text(encoding="utf-8")) if file and file.exists() else None
            if isinstance(d, dict):
                self.seen, self.kept = True, [k for k in d.get("kept") or [] if isinstance(k, dict)]
        except (OSError, ValueError):
            pass

    def _keep(self, kept: list[dict] | None = None):
        if self.seen and kept is None:
            return
        self.seen, self.kept = True, self.kept if kept is None else kept
        if self.file:
            try:
                self.file.parent.mkdir(parents=True, exist_ok=True)
                self.file.write_text(json.dumps({"kept": self.kept}), encoding="utf-8")
            except OSError as e:
                print(f"[lights] not saved: {e}")

    def _talk(self):
        return open_rgb.Talk(port=self.port)

    def there(self) -> bool:
        try:
            with self._talk():
                self._keep()
                return True
        except open_rgb.NotRunning:
            return False
        except ActionError:
            return True  # it answers, and what is wrong comes out when it is asked for something

    def asleep(self) -> bool:
        """It is open, with its server off."""
        import psutil

        return any((p.info["name"] or "").lower() in ("openrgb.exe", "openrgb") for p in psutil.process_iter(["name"]))

    def _devices(self, talk) -> list:
        found = [d for d in talk.devices() if d.modes]
        if not found:
            raise ActionError("OpenRGB is running, but it doesn't see any lights on this computer.")
        return found

    def state(self) -> str:
        with self._lock, self._talk() as talk:
            return "on" if any(d.lit() for d in self._devices(talk)) else "off"

    def effects(self) -> list[str]:
        with self._lock, self._talk() as talk:
            found = dict.fromkeys(m.name for d in self._devices(talk) for m in d.modes)
        return [n for n in found if n.lower() not in ("direct", "custom", "off", "static")]

    def _change(self, do) -> tuple[list, list, list]:
        """do(talk, device) -> whether it could. (how they were, how they are, names of those that couldn't)."""
        with self._lock, self._talk() as talk:
            devices = self._devices(talk)
            before = open_rgb.scene(devices)
            missed = [d.name for d in devices if not do(talk, d)]
            if len(missed) == len(devices):
                return before, before, missed
            wanted, now = open_rgb.scene(devices), open_rgb.scene(self._devices(talk))
        if now == before != wanted:
            raise ActionError("I asked OpenRGB, but nothing changed.")
        return before, now, missed

    def off(self):
        before, now, missed = self._change(open_rgb.put_out)
        if now != before:
            self._keep(before)
        return before, now, missed

    def on(self):
        def light(talk, d):
            if d.lit():
                return True
            open_rgb.put_back(talk, [d], self.kept)
            return d.lit() or open_rgb.show(talk, d, COLOURS["white"])
        return self._change(light)

    def colour(self, rgb: tuple):
        return self._change(lambda talk, d: open_rgb.show(talk, d, rgb))

    def effect(self, names):
        return self._change(lambda talk, d: open_rgb.move(talk, d, names))

    def party(self, name: str, still: bool = False):
        """Slowly round the colours, or all in this one where they can't, or if still (house_party.py)."""
        return self._change(lambda talk, d: not still and open_rgb.move(talk, d, EFFECTS["colour cycle"], pace=.25) or open_rgb.show(talk, d, COLOURS[name]))

    def brightness(self, how: str, percent: int = 0):
        def level(talk, d):
            now = open_rgb.level(d)
            if not now or not d.lit():
                return False
            to = percent / 100 if how == "set" else min(1.0, now + self.STEP) if how == "up" else max(min(now, self.LEAST), now - self.STEP)
            return open_rgb.dim(talk, d, to)
        return self._change(level)

    def back(self, to: list[dict], now: list[dict]):
        """Undo: back to `to`, if they are still as he left them."""
        with self._lock, self._talk() as talk:
            devices = self._devices(talk)
            if open_rgb.scene(devices) != now:
                raise ActionError("The lights have been changed since, so I've left them.")
            if not open_rgb.put_back(talk, devices, to) or open_rgb.scene(self._devices(talk)) == now != to:
                raise ActionError("I couldn't put your lights back as they were.")


class Script:
    """The user's own switch."""

    def __init__(self, path: Path, run=subprocess.run):
        self.path, self._run = path, run

    def there(self) -> bool:
        return sys.platform == "win32" and not IS_MAC and self.path.is_file()

    def _call(self, how: str, wait: float) -> str:
        try:
            out = self._run(["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", str(self.path), how], stdin=subprocess.DEVNULL,
                            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=wait, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except subprocess.TimeoutExpired:
            raise ActionError("The switch took too long.") from None
        except OSError as e:
            raise ActionError(f"The switch wouldn't start: {e.strerror or e.__class__.__name__}.") from None
        said = (out.stdout or "").strip()
        if out.returncode or not said.startswith("RGB is"):
            print(f"(the lights: {said or (out.stderr or '').strip()[:300] or f'exit code {out.returncode}'})")
            raise ActionError(self._why(said))
        return said.rsplit(" ", 1)[-1]

    @staticmethod
    def _why(said: str) -> str:
        if "already running" in said:
            return "The switch is already busy with them."
        if "Armoury Crate to open" in said:
            return "Armoury Crate didn't open."
        if "Aura Effects page" in said:
            return "Armoury Crate didn't get to its lighting page. It may be updating itself."
        if "to save the" in said:
            return "I pressed the button in Armoury Crate, but it didn't take."
        if "no effect button" in said:
            return "Armoury Crate no longer has the effect they were on."
        return "The switch gave an error."

    def state(self) -> str:
        """on, off or unknown: what Armoury Crate has saved, not what the lights really do."""
        try:
            return self._call("status", LOOK)
        except ActionError:
            return "unknown"

    def set(self, how: str):
        try:
            got = self._call(how, WAIT)
        except ActionError:
            if self.state() != how:  # it may have been done, only not in time
                raise
            return
        if got != how:
            raise ActionError("Armoury Crate still has them the way they were.")


class Lights:
    """Belongs to an ActionRunner. switcher: what really switches them, see Script."""

    def __init__(self, switcher, user: str = "sir", clock=time.monotonic, other: Open | None = None, use: str = "auto"):
        """use: script, openrgb, or auto for the script where there is one and OpenRGB where there isn't."""
        self.switcher, self.user, self.clock = switcher, user, clock
        self.other, self.use = other if use != "script" else None, use
        self.did = None                  # what the last change through OpenRGB was, for "undo that": (what he did, how it was, how it is)
        self.playing = lambda: None      # the game that is on, set by main
        self.announce = None             # says something later: announce(text), set by main
        self.failed = lambda tag: None   # told of a switch that didn't work after all, with its tag; set by Brain
        self.tag = ""                    # of the last one, for its place among his deeds (actions/noted.py)
        self.missed = ""                 # and of the last that didn't work
        self._goal = ""                  # how they are to be, while that is being seen to
        self._last: float | None = None  # when they were last talked about
        self._lock = threading.Lock()
        self._idle = threading.Event()
        self._idle.set()

    def open(self) -> Open | None:
        """OpenRGB, where that is the way to them."""
        return None if self.other is None or self.use == "auto" and self.switcher.there() else self.other

    def ready(self) -> bool:
        """Whether he can work them now."""
        other = self.open()
        return other.there() if other else self.switcher.there()

    @property
    def offered(self) -> bool:
        """Whether to listen for them at all. Without asking OpenRGB, which takes a moment where it isn't running."""
        other = self.open()
        return (not IS_MAC or other.seen) if other else self.switcher.there()

    @property
    def here(self) -> bool:
        """For the guide."""
        other = self.open()
        return other.seen if other else self.switcher.there()

    @property
    def colours(self) -> bool:
        other = self.open()
        return bool(other and other.seen)

    def asked(self, text: str) -> str | None:
        how = asked(text)
        if not how and self._them():
            from .actions.runner import normalize

            m = _THEM.fullmatch(normalize(text))
            how = m and (m["a"] or m["b"] or m["c"])
        return how if how and (self.offered or IS_MAC) else None  # on a Mac he says that he can't, or finds OpenRGB there after all

    def asked_more(self, text: str) -> tuple[str, str, int] | None:
        more = asked_more(text, self._them())
        return more if more and (self.offered or IS_MAC) else None

    def _them(self) -> bool:
        return self._last is not None and self.clock() - self._last < THEM

    # ---------- through OpenRGB ----------
    def change(self, how: str, value: str = "", count: int = 0) -> tuple[str, str]:
        """("done" or "data", what to say) for any target of the tool."""
        self._last, self.did = self.clock(), None
        other, value = self.open(), value.strip().lower()
        if how == "status":
            return "data", f"They're {other.state()}, {self.user}, going by OpenRGB."
        if how == "effects":
            names = other.effects()
            return "data", f"By OpenRGB, they can do {_and(names[:12])}." if names else "Only plain colours, sir. OpenRGB lists no effects for them.".replace("sir", self.user)
        if how == "toggle":
            how = "off" if other.state() == "on" else "on"
        if how == "brightness" and value not in ("up", "down", "set"):
            value = "set" if count else value
        if how == "brightness" and value == "set" and count <= 0:
            how = "off"
        if how in ("on", "off"):
            before, now, missed = getattr(other, how)()
            same, did, said = f"Your lights are {how} already", f"turned your PC's lights {how}", f"Your lights are {how}"
        elif how == "colour":
            rgb, name = colour(value)
            before, now, missed = other.colour(rgb)
            same, did, said = f"Your lights are {name} already", f"turned your PC's lights {name}", f"Your lights are {name}"
        elif how == "brightness" and value in ("up", "down", "set"):
            before, now, missed = other.brightness(value, min(100, count))
            did = {"up": "turned your PC's lights up", "down": "turned your PC's lights down"}.get(value, f"set your PC's lights to {min(100, count)} percent")
            same = {"up": "They're as bright as they go", "down": "They're as dim as I'd make them. Say off for the rest"}.get(value, "They're at that already")
            said = {"up": "Brighter", "down": "Dimmer"}.get(value, f"Your lights are at {min(100, count)} percent")
        elif how == "effect" and value:
            before, now, missed = other.effect(EFFECTS.get(_NAMED.get(value, value), (value,)))
            same, did, said = "They're doing that already", f"set your PC's lights to {value}", f"Your lights are on {value}"
        else:
            raise ActionError("I can turn the lights on or off, or change their colour, brightness or effect.")
        if missed and len(missed) == len(now):
            raise ActionError(self._why_none(how, value, other))
        rest = f" All but {_and(missed[:3])}{f' and {len(missed) - 3} more' if len(missed) > 3 else ''}: OpenRGB can't do that on {'it' if len(missed) == 1 else 'them'}." if missed else ""
        if now == before:
            return "data", f"{same}, {self.user}.{rest}"
        self.did = (did, before, now)
        return "done", f"{said}, {self.user}.{rest}"

    @staticmethod
    def _why_none(how: str, value: str, other: Open) -> str:
        if how == "effect":
            names = other.effects()
            return f"None of your lights has {value}. " + (f"They can do {_and(names[:8])}." if names else "OpenRGB lists only plain colours for them.")
        if how == "brightness":
            return "They're off, so there's nothing to set. Turn them on first." if other.state() == "off" else "OpenRGB can't change how bright these are, as they are now."
        return "OpenRGB sees your lights, but can't do that on any of them."

    def nothing(self) -> str:
        """Why there is no way to them, if that is quickly put right."""
        if self.other is not None and self.other.asleep():
            return "OpenRGB is open, but I can't reach it. On its SDK Server tab, press Start Server, then ask me again."
        return ""

    # ---------- through the script ----------
    def state(self) -> str:
        with self._lock:
            goal = self._goal
        return goal or self.switcher.state()

    def busy(self) -> bool:
        return not self._idle.is_set()

    def settle(self, wait: float = SETTLE):
        """Before a key, a click or the lock screen: until Armoury Crate is out of the way."""
        self._idle.wait(wait)

    def about(self) -> str:
        """ "Are my lights on?" """
        self._last = self.clock()
        now = self.state()
        return f"I can't tell, {self.user}. Armoury Crate doesn't say." if now == "unknown" else f"They're {now}, {self.user}, going by Armoury Crate."

    def wish(self, how: str) -> tuple[str, str]:
        """(on or off, how they are now) for on, off or toggle."""
        now = self.state()
        self._last = self.clock()
        if how == "toggle":
            if now == "unknown":
                raise ActionError("I can't tell whether they're on. Say on or off and I'll do that.")
            how = "off" if now == "on" else "on"
        if how not in ("on", "off"):
            raise ActionError("I can only turn the lights on or off.")
        return how, now

    def switch(self, how: str) -> str:
        """Begin turning them on or off. What to say at once."""
        with self._lock:
            going = bool(self._goal)
            self._goal, self.tag = how, f"lights {time.time_ns()}"
            if not going:
                self._idle.clear()
                threading.Thread(target=self._work, name="lights", daemon=True).start()
        return f"Turning your lights {how if how == 'off' else 'back on'}, {self.user}."

    def _work(self):
        while True:
            with self._lock:
                how, tag = self._goal, self.tag
            trouble = ""
            try:
                self.switcher.set(how)
            except ActionError as e:
                trouble = str(e)
            except Exception as e:
                trouble = f"Something went wrong: {e.__class__.__name__}."
            with self._lock:
                if self._goal != how:
                    continue  # they have thought better of it since
                self._goal = ""
                self.missed = tag if trouble else self.missed
                self._idle.set()
            if trouble:
                self._tell(how, tag, trouble)
            return

    def _tell(self, how: str, tag: str, trouble: str):
        try:
            self.failed(tag)
            said = f"I couldn't turn your lights {how}, {self.user}. {trouble}"
            self.announce(said) if self.announce else print(f"\nJarvis: {said}\n")
        except Exception as e:
            print(f"[lights] {e.__class__.__name__}: {e}")


def _and(names: list[str]) -> str:
    return names[0] if len(names) == 1 else f"{', '.join(names[:-1])} and {names[-1]}" if names else "nothing"


def make_lights(cfg) -> Lights | None:
    s = cfg.raw.get("lights") or {}
    if not s.get("enabled", True):
        return None
    use = str(s.get("use") or "auto").strip().lower()
    if use not in ("auto", "script", "openrgb"):
        print(f"[lights] `use: {use}` isn't one of auto, script and openrgb. Using auto.")
        use = "auto"
    kept = cfg.path((getattr(cfg, "codex", None) or {}).get("workspace", "./workspace")) / ".jarvis_lights.json" if hasattr(cfg, "path") else None
    return Lights(Script(Path(str(s.get("script") or SCRIPT)).expanduser()), cfg.raw.get("user_name", "sir"), other=Open(kept, int(s.get("port") or open_rgb.PORT)), use=use)
