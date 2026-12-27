"""Choosing his microphone and his speaker by asking: "use the webcam microphone", "talk through my headset", "which microphone are you using?".

"Use my headset" and "put it on the speaker" are about all of the computer's sound (actions/sound.py). These are about him alone (sound_devices.py),
so what could be either, or another program's, is left to others unless it names something that is connected.
"""
from __future__ import annotations

import re

from .actions.sound import _FILLER, _HEADPHONES, _SPEAKER, Output, _called, _words
from .reminders import tidy
from .sound_devices import HIS, KEYS, SoundDevices, _match, _spoken

_MIC = r"(?:mic|mike|microphone)"
_OUT = r"(?:speakers?|audio output|sound output|output)"
_NAME = r"(?:the |my |your )?(?P<name>[\w'. ]+?)"
_SET = r"(?:set|change|switch|move|swap)"
_TO_MIC = [re.compile(p) for p in (
    rf"use {_NAME} (?:as (?P<whose>your|the|my) {_MIC}|to (?:hear|listen to) me)",
    rf"(?:use|switch to|change to|swap to|go to|go back to|switch back to|listen (?:to me )?(?:through|with|on|over|using|from)|hear me (?:through|with|on|over)) {_NAME} {_MIC}(?: instead)?",
    rf"{_SET} (?P<whose>your|the|my) {_MIC} (?:back )?(?:over )?to {_NAME}(?: {_MIC})?",
    rf"(?:listen to me|hear me) (?:through|with|on|over|using) {_NAME}")]
_TO_VOICE = [re.compile(p) for p in (
    rf"{_SET} (?P<whose>your) {_OUT} (?:back )?(?:over )?to {_NAME}",
    rf"use {_NAME} (?:as (?P<whose>your) {_OUT}|for your voice|to (?:talk|speak) to me)",
    rf"(?:talk|speak)(?: to me)? (?:through|over|out of|from|on|via) {_NAME}",
    rf"(?:put|move|send|switch|play|keep) your (?:own )?voice (?:back )?(?:over )?(?:to|on|onto|through|out of|in) {_NAME}",
    rf"(?:go back to|switch back to|use) your (?P<name>usual|normal|default|regular) {_OUT}")]
_WHICH = re.compile(rf"(?:which|what) (?:(?P<mic>{_MIC}s?)|(?P<voice>{_OUT}s?)) (?:are you (?:using|on|listening (?:with|through|on)|talking (?:through|on|out of)|speaking (?:through|on|out of))|do you use|(?:do you have|are there|can you use|can i (?:choose|pick)(?: from)?|are connected))"
                    rf"|what are you (?:(?P<mic2>listening (?:to me )?(?:with|through|on))|(?P<voice2>(?:talking|speaking) (?:to me )?(?:through|on|out of)))|(?:list|show me) your (?:(?P<mic3>{_MIC}s)|(?P<voice3>{_OUT}))")
_USUAL = re.compile(r"(?:(?:computer|pc|mac|windows|system)(?:'?s)?(?: (?:own|usual|default|normal))?|usual|default|normal|regular|one (?:the |my )?(?:computer|pc|mac|windows) uses)(?: one)?")
_OF_A_COMPUTER = re.compile(r"\b(?:macbook|imac|built ?in|internal|array)\b", re.I)
_BUILT_IN = re.compile(r"\b(?:built ?in|internal|laptop(?:'?s)?|macbook(?:'?s)?)\b")
_PLAIN = re.compile(rf"\b(?:{_MIC}|speakers?|voice)\b")  # it is about how he hears or talks, whatever the name
# In the names of devices, but as often something else: "talk over the game", "hear me on the stream".
_COMMON = set("audio sound game games gaming chat stream streaming music video call phone voice digital high definition usb pro device computer pc".split())
_CAMERA = re.compile(r"\b(?:web ?cam|camera)\b", re.I)


def parse(text: str) -> tuple[str, str, bool] | None:
    """("mic" or "voice", the name said, whether it can be about nothing else), ("which", kind, True), or None."""
    t = re.sub(r"^(?:just|now|go and|i want you to|i'd like you to) |(?: (?:now|from now on|for me|instead))+$", "", tidy(text))
    if m := _WHICH.fullmatch(t):
        return "which", "mic" if m["mic"] or m["mic2"] or m["mic3"] else "voice", True
    for kind, patterns in (("mic", _TO_MIC), ("voice", _TO_VOICE)):
        for p in patterns:
            if m := p.fullmatch(t):
                return kind, m["name"].strip(), m.groupdict().get("whose") == "your" and not re.search(r"\byour output\b", t)  # "change your output to English"
    return None


def _and(names: list[str]) -> str:
    return ", ".join(names[:-1]) + " and " + names[-1] if len(names) > 1 else "".join(names)


class ByVoice:
    def __init__(self, change, devices: SoundDevices | None = None, user: str = "sir", far=lambda: False):
        """change(key, value): Settings.change. far: whether this is asked from the phone or the other computer."""
        self.change, self.his, self.user, self.far = change, devices or HIS, user, far

    def _find(self, kind: str, said: str) -> list[str]:
        """The connected ones that were meant."""
        names = self.his.connected(kind)
        exact = [w for w in _words(said) if w not in _FILLER and w not in ("mic", "microphone") and not _SPEAKER.fullmatch(w) and not _HEADPHONES.fullmatch(w)]
        if "airpods" in _words(said):
            exact.append("airpods")
        if _BUILT_IN.search(said):
            found = [n for n in names if _OF_A_COMPUTER.search(n)]
        elif kind == "mic" and _CAMERA.search(said) and not any(_called(Output("", n), " ".join(exact)) for n in names):
            found = [n for n in names if _CAMERA.search(n)]
        elif exact:
            found = [n for n in names if _called(Output("", n), " ".join(exact))]
        elif _HEADPHONES.search(said) or _SPEAKER.search(said):
            sort, own = (_HEADPHONES, "headphones") if _HEADPHONES.search(said) else (_SPEAKER, "speakers")
            theirs = self.his._sound.get(own) or []
            found = [n for mine in ([theirs] if isinstance(theirs, str) else theirs) for n in names if _called(Output("", n), str(mine))][:1] or [n for n in names if sort.search(n)]
        else:
            return []
        return [n for n in found if "hands-free" not in n.lower()] or found

    def handle(self, text: str) -> str | None:
        got = parse(text)
        if not got:
            return None
        kind, said, sure = got
        if kind == "which":
            return self._which(said)
        plain = sure or bool(_PLAIN.search(tidy(text)))
        if _USUAL.fullmatch(said):
            return self._set(kind, "") if plain or self.his.wanted(kind) else None  # "speak on the computer"
        if not plain and set(_words(said)) <= _COMMON | _FILLER:
            return None
        found = self._find(kind, said)
        if len(found) == 1:
            return self._set(kind, found[0])
        if not found and not sure:
            return None  # "talk on Tuesday", or another program's microphone
        what, names = "microphone" if kind == "mic" else "speaker or headset", [_spoken(n) for n in found or self.his.connected(kind)]
        if found:
            return f"There are {len(found)} of those, {self.user}: {_and(names)}. Say more of the name, or choose it under Sound in my settings."
        return f"I can't find a {what} called {said}, {self.user}. " + (f"There's {_and(names)}." if names else "None is connected.")

    def _set(self, kind: str, name: str) -> str:
        if self.his.alike(kind, name):
            return f"Windows gives two of yours the same name here, {self.user}, so I can't tell the {_spoken(name)} from the other. I'll stay on what I use now."
        done = self.change(f"voice.{KEYS[kind]}", name)
        if not done["ok"]:
            return done["why"]
        here = " at the computer" if self.far() else ""
        if kind == "mic":
            return f"I'll hear you{here} through the {_spoken(name)}, {self.user}. If I don't, choose another under Sound in my settings." if name else f"Back to the microphone your computer uses, {self.user}."
        return f"I'll talk to you{here} through the {_spoken(name)}, {self.user}. Everything else stays where it is." if name else f"My voice goes wherever your computer's sound does again, {self.user}."

    def _which(self, kind: str) -> str:
        wanted, names = self.his.wanted(kind), self.his.connected(kind)
        now = _match(wanted, names) if wanted else ""
        what = "microphone" if kind == "mic" else "speaker"
        if not wanted:
            said = f"The {what} your computer uses, {self.user}."
        elif now:
            said = f"The {_spoken(now)}, {self.user}."
        else:
            said = f"The {what} your computer uses, {self.user}, until the {_spoken(wanted)} is connected again."
        return said + (f" There's {_and([_spoken(n) for n in names])}." if names else "")
