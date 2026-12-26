"""The house party protocol: "house party protocol" wakes every screen he is on, with lights and music. "Party's over" ends it.

- Screens: this one comes up in party mode (hud/static/party.js) and fills the window. The user's other computer does the same,
  asked over the sealed way the two have (other_computer.py). A phone or iPad with his page open lights up (hud/static/phone/party.js),
  and one with the page shut is sent an alert that opens it.
- Lights: the PC's own (lights.py). Through OpenRGB they go slowly round the colours, or take one colour where they can't or where
  the user has asked for less movement. The user's own switch only does on and off, so there it turns them on. Never a flash.
- Music: only on the computer that was asked, as two would play over each other. What is playing already stays on. How loud
  it is isn't touched.

At the end each of these is put back as it was, but for what the user has changed since: that stays. Lights that were changed are
kept in a file too, so that a Jarvis who was closed in the middle puts them back when he next starts. A song that was paused before
can't be: Spotify has moved on to the party's. No model calls."""
from __future__ import annotations

import json
import re
import threading
from pathlib import Path

from .actions import dj
from .actions.pc import ActionError
from .other_computer import CantDo
from .personality import normalize
from .syncthing import NoSyncthing

COLOUR = "violet"         # of the lights that can't go round the colours, or shouldn't
ALERT_LASTS = 600         # seconds an alert is worth having on a phone
TRY_AGAIN, TRIES = 60.0, 60   # the other computer couldn't be told that it is over: so often, and so many times

_LEAD = re.compile(r"^(?:(?:please|now|ok|okay|alright|right|so|and|then|hey|jarvis|can you|could you|will you|would you|let's|let us) )+")
_TAIL = re.compile(r"(?: (?:please|now|then|jarvis|for me|everywhere|on (?:all|every)(?: (?:of )?(?:my|the|your))? screens?))+$")
_GO = r"(?:activate|initiate|engage|start|begin|launch|run|execute|enable|deploy|trigger|commence|turn on|switch on|fire up)"
_START = re.compile(rf"(?:(?:{_GO}|throw|do|have|it's time for|time for|give me) )?(?:the |a |my |our )?house party protocol(?: on)?|{_GO} (?:the )?house party(?: mode)?|house party(?: mode)?(?: on)?")
_STOP = r"(?:end|stop|cancel|abort|deactivate|disengage|disable|shut down|terminate|finish|close|kill|turn off|switch off|call off|wrap up)"
_END = re.compile(rf"{_STOP} (?:the |my |our |this )?house party(?: protocol| mode)?|(?:the )?house party(?: protocol| mode)?(?:(?:'s| is))? (?:over|off|done|finished)")
_END_IT = re.compile(rf"(?:the |this )?party(?:(?:'s| is))? (?:over|off|done|finished)|{_STOP} (?:the |this )?party(?: mode)?|party mode off|(?:turn|switch) party mode off|(?:turn|switch) off party mode|stand down|everyone (?:go )?home")


def asked(text: str, on: bool = False) -> str | None:
    """start or end, if that is all that was said. on: there is one, so that "the party's over" is about it."""
    t = _TAIL.sub("", _LEAD.sub("", normalize(text.replace("’", "'"))))
    return "end" if _END.fullmatch(t) or on and _END_IT.fullmatch(t) else "start" if _START.fullmatch(t) else None


class HouseParty:
    """Belongs to a Brain."""

    def __init__(self, brain, file: Path | None = None, *, user: str = "sir", music: str = "", lights: bool = True, awake=None):
        """file: where the lights are kept while it is on. music: what to play, "" for one of the user's own party playlists or a party mix.
        awake: a KeepAwake of its own, so that what the user has asked for of that kind is left alone."""
        self.brain, self.file, self.user, self.play, self.with_lights, self.awake = brain, file, user, music, lights, awake
        self.party: dict | None = None        # what there is to put back, while it is on
        self.n = 0                            # goes up with each start and end, so that an open page knows
        self.tell = lambda text: print(f"\nJarvis: {text}\n")   # says something later. Set by main
        self.monitor_on = lambda: None        # set by main
        self._lock = threading.RLock()        # of what is known. Never held while something is being done
        self._work = threading.Lock()         # one thing at a time: an end waits until a start is through
        self._over = threading.Event()

    @property
    def on(self) -> bool:
        return self.party is not None

    # ---------- what the user says ----------
    def handle(self, text: str, from_computer: bool = False) -> str | None:
        """What to say if `text` is about this, else None. from_computer: it was asked on the user's other computer, for this one."""
        what = asked(text, self.on)
        if what is None:
            return None
        if what == "end":
            return f"Party's over, {self.user}. I'm putting everything back as it was." if self.end() else f"There's no house party on, {self.user}."
        if self.on:
            return f"The party is on already, {self.user}. Say party's over, and I'll put everything back."
        if why := self._not_here():
            return f"Not {why}, {self.user}. Ask me again after it."
        there, lit = self.start(there=from_computer), self._has_lights()
        extras = [x for x, has in (("your lights", lit), ("some music", not from_computer and self._can_play())) if has]
        if there:
            return f"House party protocol, {self.user}. I'm waking {_and(there)}{f', with {_and(extras)}' if extras else ''}."
        return f"House party protocol, {self.user}. {_cap(_and(['my screen', *extras]))}{' are' if extras else ' is'} coming on."

    def _not_here(self) -> str:
        """Why not now, to follow "not": a game or a show has the screen."""
        brain = self.brain
        game = brain.gaming.playing if brain.gaming else None
        if game:
            return f"in the middle of {game}"
        return "in the middle of the show" if brain.stage and brain.stage.presenting else ""

    # ---------- beginning ----------
    def start(self, there: bool = False) -> list[str]:
        """Begin it. The names of the other screens it goes to. there: the other computer asked, which sees to the rest."""
        with self._lock:
            if self.on:
                return []
            stage = self.brain.stage
            it = self.party = {"was": bool(stage and stage.party), "screens": [], "phones": {}, "lights": None, "music": False, "window": None, "other": False}
            self.n += 1
            if stage:
                it["screens"].append({"name": "this Mac" if self._mac() else "this PC", "state": "on"})
            other = None if there else self._other()
            if other:
                it["screens"].append({"name": _bare(other.them), "state": "asked"})
            shut = [] if there else self._phones(it)
            self._show(it)
        if self.brain.phone:
            self.brain.phone.stir()
        threading.Thread(target=self._begin, args=(it, there, other, shut), name="house party", daemon=True).start()
        return [f"your {s['name']}" for s in it["screens"] if not s["name"].startswith("this ") and s["state"] != "no"]

    def _begin(self, it: dict, there: bool, other, shut: list):
        with self._work:
            self._try(self._wake_screen, it)
            self._try(self._light, it)
            if shut and self.party is it:
                self._try(self.brain.phone.alerts.send, "", short=f"House party protocol, {self.user}. Tap to join in.", lasts=ALERT_LASTS, to=shut, counts=False)
            if other and self.party is it:
                it["other"] = True
                trouble = self._ask(other, True)
                self._mark(it, _bare(other.them), "no" if trouble else "on")
                if trouble:
                    it["other"] = False
                    self.tell(f"The party's on, {self.user}, but not on {other.them}. {trouble}")
            if not there:
                self._try(self._start_music, it)

    def _try(self, part, *args, **named):
        """No part of it keeps the others from being done."""
        try:
            return part(*args, **named)
        except Exception as e:
            print(f"[house party] {part.__name__}: {e.__class__.__name__}: {e}")

    def _mac(self) -> bool:
        return bool(getattr(self.brain.follow, "mac", False))

    def _other(self):
        """The user's other computer, if the two do things for each other."""
        other = getattr(self.brain, "other", None)
        return other if other and other.about() else None

    def _phones(self, it: dict) -> list[dict]:
        """Note down the phones and iPads that can be reached. Those whose page is shut, and that take alerts."""
        phone = self.brain.phone
        if not phone or phone.server is None:
            return []
        theirs, shut = [p for kind in ("pad", "phone") for p in self.brain.follow._theirs(kind)], []
        takes = [p["key"] for p in phone.alerts._phones()] if phone.alerts.on else []
        for p in theirs:
            is_open = phone.is_open(p["key"])
            if not is_open and p["key"] not in takes:
                continue
            name = "iPhone" if p["name"] == "phone" else p["name"]
            if not any(s["name"] == name for s in it["screens"]):
                it["screens"].append({"name": name, "state": "on" if is_open else "asked"})
            it["phones"][p["key"]] = name
            if not is_open:
                shut.append(p)
        return shut

    def _show(self, it: dict | None):
        """Tell his display here: party mode, and which screens there are."""
        if stage := self.brain.stage:
            stage.hold_house_party([dict(s) for s in it["screens"]] if it else None, party=None if it is None else True)

    def _mark(self, it: dict, name: str, state: str):
        with self._lock:
            s = next((s for s in it["screens"] if s["name"] == name), None)
            if s and s["state"] != state and self.party is it:
                s["state"] = state
                self.brain.stage and self.brain.stage.hold_house_party([dict(s) for s in it["screens"]])

    def _ask(self, other, on: bool) -> str:
        """Have the other computer begin or end it too. "" if it did, else why not."""
        try:
            return other.party(on)
        except (CantDo, NoSyncthing, ActionError) as e:
            return str(e)

    # this screen
    def _locked(self) -> bool:
        stage = self.brain.stage
        return bool(stage and stage.lock and stage.lock.up) or self.brain.actions is not None and self.brain.actions.pc.locked() is True

    def _wake_screen(self, it: dict):
        stage = self.brain.stage
        if not stage or self.party is not it:
            return
        self._try(self.monitor_on)
        if self.awake:
            self._try(self.awake._hold, 0)
        if self._locked():
            return  # it is there once they unlock it
        w, shut = stage.own_window, not stage.bus.watched()
        it["window"] = {"full": bool(w and w.full), "away": shut or bool(w and w.away)}
        if shut and self.brain.own_sound:
            self.brain.own_sound.show()  # his window was closed: it opens, and finds the party under way
        else:
            stage.window("front")
        if w and not w.full and w.mine():
            w.fill(True)

    def _screen_back(self, it: dict):
        stage, was = self.brain.stage, it["window"]
        if self.awake:
            self._try(self.awake._let_go)
        if not stage or not was:
            return
        w = stage.own_window
        if w and not was["full"]:
            w.unfill()
        if was["away"]:
            stage.window("minimise")  # what he came up over is in sight again

    # the lights
    def _lights(self):
        return getattr(self.brain.actions, "lights", None) if self.with_lights and self.brain.actions else None

    def _has_lights(self) -> bool:
        lights = self._lights()
        return bool(lights and lights.here and not (self._locked() and not lights.open()))

    def _calm(self) -> bool:
        easy = self.brain.stage.easy if self.brain.stage else None
        return bool(easy and easy.now()["movement"] == "less")

    def _light(self, it: dict):
        lights = self._lights()
        if self.party is not it or not self._has_lights() or not lights.ready():
            return
        if way := lights.open():
            before, now, _ = way.party(COLOUR, still=self._calm())
            if before != now:
                it["lights"] = {"to": before, "now": now}
        elif lights.state() == "off":
            lights.switch("on")
            it["lights"] = {"to": "off", "now": "on"}
        self._keep(it["lights"])

    def _lights_back(self, how: dict):
        """Raises ActionError if they have been changed since, or can't be reached."""
        lights = self._lights()
        if not lights or not lights.ready() or isinstance(how["to"], list) != bool(lights.open()):
            raise ActionError("I can't reach your lights any more.")
        if way := lights.open():
            way.back(how["to"], how["now"])
        else:
            lights.settle()
            if lights.state() == "on":
                lights.switch("off")

    def _keep(self, how: dict | None):
        if not self.file:
            return
        try:
            if how:
                self.file.parent.mkdir(parents=True, exist_ok=True)
                self.file.write_text(json.dumps(how), encoding="utf-8")
            else:
                self.file.unlink(missing_ok=True)
        except OSError as e:
            print(f"[house party] not saved: {e}")

    def mend(self):
        """At the start: put the lights back if he was closed in the middle of a party."""
        if not self.file or not self.file.exists():
            return
        try:
            how = json.loads(self.file.read_text(encoding="utf-8"))
            if isinstance(how, dict) and {"to", "now"} <= how.keys():
                self._lights_back(how)
        except (OSError, ValueError, ActionError) as e:
            print(f"[house party] the lights are left as they are: {e}")
        self._keep(None)

    # the music
    def _can_play(self) -> bool:
        return self.brain.actions is not None and not self._locked()

    def _playing(self) -> bool:
        from .nowplaying import now_playing

        track = now_playing()
        return bool(track and track.playing) or self.brain.actions.pc.spotify_playing()

    def _start_music(self, it: dict):
        if self.party is not it or not self._can_play() or self._playing():
            return
        if lights := self._lights():
            lights.settle()  # Armoury Crate's window would take the keys meant for Spotify
        pc = self.brain.actions.pc
        mine = None if self.play else dj.for_occasion("a party", pc.spotify_playlists())
        try:
            pc.play_music(self.play or (f"{mine} playlist" if mine else dj.SEARCH["a party"]))
        except ActionError as e:
            if self.party is it:
                self.tell(f"The party's on, {self.user}, but there's no music. {e}")
        finally:
            it["music"] = pc.spotify_playing()

    # ---------- the pages on phones ----------
    def for_page(self) -> dict:
        """What an open page there is told (phone.py)."""
        with self._lock:
            return {"id": self.n, "on": self.on}

    def joined(self, mark: str):
        """The page of the phone with this fingerprint shows it."""
        it = self.party
        if it and mark in it["phones"]:
            self._mark(it, it["phones"][mark], "on")

    # ---------- the end ----------
    def end(self) -> bool:
        """Put everything back. False if there was none."""
        with self._lock:
            it, self.party = self.party, None
            if it is None:
                return False
            self.n += 1
            if stage := self.brain.stage:
                stage.hold_house_party(None, party=it["was"] and stage.party)
        if self.brain.phone:
            self.brain.phone.stir()
        threading.Thread(target=self._finish, args=(it,), name="house party", daemon=True).start()
        return True

    def _finish(self, it: dict):
        with self._work:
            self._try(self._music_off, it)
            self._try(self._screen_back, it)
            if it["lights"]:
                try:
                    self._lights_back(it["lights"])
                except ActionError as e:
                    self.tell(f"Everything but your lights is back as it was, {self.user}. {e}")
                except Exception as e:
                    print(f"[house party] {e.__class__.__name__}: {e}")
            self._keep(None)
            other = self._other() if it["other"] else None
            trouble = self._ask(other, False) if other else ""
        if trouble:
            self.tell(f"The party is still going on {other.them}, {self.user}. {trouble} I'll keep trying for an hour.")
            for _ in range(TRIES):
                if self._over.wait(TRY_AGAIN) or self.on:
                    return
                if not self._ask(other, False):
                    return

    def _music_off(self, it: dict):
        pc = self.brain.actions.pc if self.brain.actions else None
        if it["music"] and pc.spotify_playing():
            pc.media("pause")

    # ---------- asked by the other computer ----------
    def from_there(self, on: bool):
        """The user's other computer begins or ends it here too."""
        if not on:
            self.end()
        elif not self.on:
            if why := self._not_here():
                raise CantDo(f"you're {why} there")
            self.start(there=True)

    def close(self):
        """He is being closed. What takes long isn't waited for: the lights are seen to at the next start."""
        self._over.set()
        with self._lock:
            it, self.party = self.party, None
        if it is None:
            return
        self._try(self._music_off, it)
        if it["lights"] and isinstance(it["lights"]["to"], list):
            self._try(self._lights_back, it["lights"])
            self._keep(None)
        if self.awake:
            self._try(self.awake._let_go)
        if it["other"] and (other := self._other()):
            telling = threading.Thread(target=self._ask, args=(other, False), daemon=True)
            telling.start()
            telling.join(4)


def _bare(them: str) -> str:
    return them.removeprefix("your ")


def _cap(s: str) -> str:
    return s[:1].upper() + s[1:]


def _and(names: list[str]) -> str:
    return names[0] if len(names) == 1 else f"{', '.join(names[:-1])} and {names[-1]}"


def make_house_party(cfg, brain, keep: bool = True) -> HouseParty | None:
    c = cfg.raw.get("house_party") or {}
    if not c.get("enabled", True):
        return None
    from .keep_awake import KeepAwake

    file = cfg.path(cfg.codex.get("workspace", "./workspace")) / ".jarvis_house_party.json" if keep else None
    return HouseParty(brain, file, user=cfg.raw.get("user_name", "sir"), music=str(c.get("music") or "").strip(), lights=bool(c.get("lights", True)), awake=KeepAwake())
