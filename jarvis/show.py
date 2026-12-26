"""A minute for a visitor. Only the name in the invitation comes from outside the script."""
from __future__ import annotations

import re
import threading
from threading import Timer

from . import friday
from .aloud import Say
from .conversation import unkept
from .personality import normalize, pick
from .voice_out import SilentSpeaker


COVER_SECONDS = 10 * 60
REMINDER = "You have a reminder."

_ASK = re.compile(r"(?:(?:please|can you|could you|will you|would you) )*(?:show off|do your show|"
                  r"show (?:(?:my friend|my friends|my mate|our friend|them|him|her)|(?:my friend )?(?P<name>[^\W\d_]+(?:'[^\W\d_]+)?)) what you can do)(?: please)?")
_MISSED = re.compile(r"what did i miss (?:during|in) (?:the|your) show")


def guest(text: str) -> str | None:
    """None for another request (including 'show me what you can do'), '' for an unnamed guest."""
    m = _ASK.fullmatch(normalize(text.replace("’", "'")))
    if not m or m["name"] in ("me", "us", "everyone", "yourself", "my", "the") or len(m["name"] or "") > 32:
        return None
    return (m["name"] or "").title()


def refusal(brain, bus=None, speaker=None) -> str:
    if brain.gaming and brain.gaming.playing:
        return "I'm in game mode. Ask me again when the game's over."
    if getattr(brain.stage, "shared", False):
        return "You're sharing your screen. Ask me again when you're done."
    bus = getattr(brain.stage, "bus", None) or bus or getattr(getattr(brain, "own_sound", None), "bus", None)
    if getattr(bus, "muted", {}).get("voice") or isinstance(getattr(speaker, "inner", speaker), SilentSpeaker):
        return "My voice is off. Turn it back on for the show."
    if getattr(bus, "muted", {}).get("mic"):
        return "My microphone is off. Turn it back on so you can stop me."
    return ""


def public_voice(speaker):
    """Only the script and anonymous bells may use the HUD's speaker with a visitor there."""
    return getattr(speaker, "say_public", speaker.say)


def script(name: str, screen: bool, cameo: bool):
    """The picture for each line lives in hud/static/show.js. No lookups, even for the sky."""
    hello = f"Hello, {name}." if name else "Hello there."
    yield "hello", pick(["{hello} I'm Jarvis. Your friend has given me one minute to land a biscuit on the Moon.",
                         "{hello} I'm Jarvis. Your friend says you might like to see the first lunar biscuit delivery."], hello=hello)
    if not screen:
        yield "radio", "It's better with the display open. For now, I'll talk you through it."
    yield "stand", pick(["First, I'll stand up. A mission of this importance calls for trousers.",
                         "Let me get to my feet. One small step for a computer, and all that."])
    yield "board", "On the whiteboard, a rocket. One engine, two fins, and a chocolate biscuit in the nose."
    yield "orbit", "Here's the flight path. Round the Moon once, then straight into a waiting cup of tea."
    yield "chart", "Our figures so far. Twelve biscuits at the bakery, eight on the launch pad, one in orbit."
    if cameo:
        yield "friday", "Friday here. I've checked the numbers. Somebody in mission control has crumbs on his shirt."
    else:
        yield "audit", "Eleven biscuits unaccounted for. Mission control has declined to comment with its mouth full."
    yield "stars", "I can turn notes into a sky of stars. Every single one of these is invented."
    yield "lit", "Ask me what went wrong, and the clues light up. A missing key, an open tin, and a trail of crumbs."
    yield "violet", "Violet for the landing. And there we are. The very first café on the Moon."
    yield "joke", pick(["My review? Excellent tea, a spectacular view, and absolutely no atmosphere.",
                        "They offered me a biscuit. I declined. I've spent years refusing cookies.",
                        "The café has a dress code. A jacket and tie are optional. A space suit is strongly recommended."])


class Show:
    """Leave the room clear for a few minutes or until asked back. Only read the news on request."""

    def __init__(self):
        self.covered = False
        self._timer = None
        self._notice = False
        self._speaker = None
        self._stop = threading.Event()
        self._lock = threading.Lock()
        self._news, self._bells = [], []

    @property
    def on(self):
        return self._speaker is not None

    def stop(self):
        with self._lock:
            if self.on:
                self._stop.set()
                if hasattr(self._speaker, "interrupt"):
                    self._speaker.interrupt()
                elif hasattr(self._speaker, "engine"):  # SystemSpeaker has only the system voice's Stop button
                    try:
                        self._speaker.engine.stop()
                    except Exception:
                        pass  # the stop flag still prevents the next line

    def hold(self, text: str, bell: str, bus) -> str | None:
        """What may be said here, or None if kept or chimed during the performance."""
        with self._lock:
            if not self.covered:
                return text
            if not bell or bell == REMINDER:
                self._news.append(unkept(text))
                self._notice = True
            if not bell:
                return None
            if not self.on:
                return bell
            self._bells.append(bell)
        bus.publish("alert")  # the chime at once, the anonymous line at the next break

    def notice(self) -> str:
        with self._lock:
            if self._notice and not self.covered:
                self._notice = False
                return "Something came up during the show. Ask me what you missed."
        return ""

    def missed(self, text: str, *, short=False) -> str | None:
        if short:
            if not self._news or normalize(text) != "what did i miss":
                return None
        elif not _MISSED.fullmatch(normalize(text)):
            return None
        with self._lock:
            news, self._news, self._notice = self._news, [], False
        return " ".join(news) or "You didn't miss a thing."

    def back(self, stage, timer=None):
        with self._lock:
            if self.covered and not self.on and (timer is None or timer is self._timer):
                self._timer.cancel()
                self._timer = None
                if stage:
                    stage.present(None)
                self.covered = False

    def _line(self, cue, line, say, stage):
        """Speech can be prepared well ahead. Never put up a picture at preparation time."""
        if not stage:
            say(line)
            return
        heard = False

        def began(piece):
            nonlocal heard
            if not self._stop.is_set():
                heard = True
                stage.present(cue, str(piece))
        say(iter([Say.line(line)]), began)
        if not heard and not self._stop.is_set() and not getattr(self._speaker, "last_interrupted", False):
            raise RuntimeError("The voice didn't start.")

    def give(self, name: str, brain, speaker, bus) -> str:
        say = public_voice(speaker)
        if why := refusal(brain, bus, speaker):
            print(f"Jarvis: {why}")
            if self.covered and brain.stage:
                brain.stage.present("end", why)
            else:
                bus.publish("reply", text=why, route="instant", model="instant", seconds=0)
            if not bus.muted["voice"]:
                say(why)
            return why
        stage = brain.stage
        # The lock screen also subscribes, but never to the song panel.
        screen = bool(stage and stage.bus.wants("song") and not getattr(speaker, "far", False))
        mic = dict(getattr(bus, "mic", {}))
        before = getattr(speaker, "guise", None)
        become = getattr(speaker, "become", None)
        sorry = ""
        with self._lock:
            if self._timer:
                self._timer.cancel()
                self._timer = None
            self.covered, self._speaker = True, speaker
            self._stop.clear()
        try:
            if stage:
                stage.present("ready")
            if brain.aloud and brain.aloud.on:
                brain.aloud.pause()
            if brain.pictures:
                brain.pictures.stop()
            if before and become:
                become(None)
            cameo = bool(become and getattr(speaker, "has", lambda _: False)(friday.VOICE.kokoro))
            bus.publish("state", state="speaking")
            for cue, line in script(name, screen, cameo):
                if self._stop.is_set() or getattr(speaker, "last_interrupted", False) or refusal(brain, bus, speaker):
                    return "Stopped the show."
                if cue == "friday":
                    become(friday.VOICE)
                self._line(cue, line, say, stage if not getattr(speaker, "far", False) else None)
                if cue == "friday":
                    become(None)
                with self._lock:
                    bells, self._bells = self._bells, []
                for bell in bells:
                    say(bell)
            return "Gave the show."
        except Exception:
            if self._stop.is_set() or getattr(speaker, "last_interrupted", False):
                return "Stopped the show."
            sorry = "I couldn't finish the show."
            try:
                say(sorry)
            except Exception:
                pass
            return sorry
        finally:
            with self._lock:
                self._speaker, self._bells = None, []
                self._timer = timer = Timer(COVER_SECONDS, lambda: self.back(stage, timer))
                timer.daemon = True
                timer.start()
                if self._stop.is_set() and hasattr(speaker, "resume"):
                    speaker.resume()
            if stage:
                stage.present("end", sorry)
            bus.publish("state", state="idle")
            if mic and getattr(bus, "mic", {}).get("mode") == "interrupt":
                bus.publish("mic", **mic)
            if become and getattr(speaker, "guise", None) is not before:
                become(before)
