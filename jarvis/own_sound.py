"""Jarvis's own voice and his own hearing, switched off and on by asking: "mute yourself", "mute your mic for ten minutes".

They are the two mute buttons on his screen (EventBus.mute), and nothing to do with the volume of the computer ("mute the sound")
or with what other programs hear. With his microphone off he can't be told to switch it on again, so whenever he switches it off he
says how else it is done: the button, typing "unmute", or by itself after the time that was asked for.
"""
from __future__ import annotations

import re
from datetime import timedelta

from .reminders import _SPAN, say_length, span, tidy

LONGEST = timedelta(hours=24)
WHAT = {"voice": ("voice",), "mic": ("mic",), "both": ("voice", "mic")}

_MIC = r"(?:mic|mike|microphone|ears|hearing)"
_VOICE = r"(?:voice|sound|audio|speech|volume|speaker)"
_THINGS = rf"(?P<both>(?:your )?{_VOICE} and (?:(?:your|the) )?{_MIC}|(?:your )?{_MIC} and (?:(?:your|the) )?{_VOICE}|yourself and (?:your|the) {_MIC}|both(?: of them)?)|" \
          rf"(?P<mic>(?:your(?: own)?|the|my) {_MIC})|(?P<voice>yourself|your(?: own)? {_VOICE}|you)"
_FOR = rf"(?: for (?:the next |another )?(?P<span>{_SPAN}))?"
_OFF = re.compile(rf"(?:mute|silence|(?:turn|switch) off) (?:{_THINGS}){_FOR}")
_OFF_AFTER = re.compile(rf"(?:turn|switch) (?:{_THINGS}) off{_FOR}")
_ON = re.compile(rf"(?:unmute|un mute|(?:turn|switch) (?:back )?on) (?:{_THINGS})(?: again)?|(?:turn|switch) (?:{_THINGS.replace('?P<', '?P<b_')}) (?:back )?on(?: again)?")
_DEAF = re.compile(rf"(?:stop|quit) listening(?: to me)?{_FOR}|(?:don't|do not) listen(?: to me)?{_FOR.replace('span', 'span2')}")
_HEAR = re.compile(r"(?:(?:start|resume) listening|(?:you can )?listen)(?: to me)? again|you can (?:hear|listen to) me again")
_DUMB = re.compile(rf"(?:go silent|silent mode(?: on)?|(?:don't|do not|stop) (?:talk|talking|speak|speaking|answer|answering) (?:out loud|aloud)){_FOR}|"
                   rf"(?:be|stay|keep|go) (?:quiet|silent) for (?:the next )?(?P<span2>{_SPAN})")
_TALK = re.compile(r"(?:you can )?(?:talk|speak)(?: to me)?(?: out loud| aloud)? again|silent mode off|(?:turn|switch) off silent mode")
_BY_NAME = re.compile(r"\W*(?P<un>un-?)?mute (?:jarvis|friday|ultron|edith)\W*(?:please\W*)?", re.I)


def parse(text: str, muted: dict | None = None) -> tuple[str, str, timedelta] | None:
    """(mute or unmute, voice, mic or both, for how long: zero is until told), or None if it isn't about that.
    muted: what is off now, as "unmute" by itself is about him only if something of his is."""
    m = _BY_NAME.fullmatch(text)
    if m:  # "Mute, Jarvis" is about the computer, like "mute"
        return ("unmute", _off_now(muted) or "voice", timedelta()) if m["un"] else ("mute", "voice", timedelta())
    t = re.sub(r"[?!.,]+", " ", tidy(text).replace("un mute", "unmute"))
    t = re.sub(r"\s+", " ", t).strip()
    t = re.sub(r"^(?:(?:please|can you|could you|would you|will you|i want you to|go and|just|now) )+", "", t)
    t = re.sub(r"(?: (?:please|now|jarvis|for now|for me|for a (?:while|bit|moment)))+$", "", t)
    if t in ("unmute", "unmute it", "unmute everything", "unmute again"):
        what = _off_now(muted)
        return ("unmute", what, timedelta()) if what else None
    for do, pattern, what in (("mute", _OFF, ""), ("mute", _OFF_AFTER, ""), ("unmute", _ON, ""), ("mute", _DEAF, "mic"), ("unmute", _HEAR, "mic"),
                              ("mute", _DUMB, "voice"), ("unmute", _TALK, "voice")):
        m = pattern.fullmatch(t)
        if not m:
            continue
        got = {k: v for k, v in m.groupdict().items() if v}
        if got.get("voice", got.get("b_voice")) == "you" and "mute" not in t:
            return None  # "turn you off" is for closing him
        if not what and "yourself" in t and "mute" not in t and "both" not in got and "b_both" not in got:
            return None  # and so is "switch yourself off"
        what = what or next(k.removeprefix("b_") for k in got if k.removeprefix("b_") in WHAT)
        length = got.get("span") or got.get("span2")
        return do, what, span(length) if length else timedelta()
    return None


def _off_now(muted: dict | None) -> str:
    off = [k for k in ("voice", "mic") if (muted or {}).get(k)]
    return "both" if len(off) == 2 else "".join(off)


class OwnSound:
    def __init__(self, bus, user: str = "sir", can: dict | None = None, show=lambda: None, far=lambda: False):
        """can: which of the two there are. show: brings his screen up if no page of it is open.
        far: whether this is asked from the phone or the other computer."""
        self.bus, self.user, self.show, self.far = bus, user, show, far
        self.can = can if can is not None else {"voice": True, "mic": True}

    def asked(self, text: str) -> tuple[str, str, timedelta] | None:
        return parse(text, self.bus.muted)

    def handle(self, text: str) -> str | None:
        """Do what `text` asks, and what to say. None if it isn't about his own sound."""
        want = self.asked(text)
        return self.act(*want) if want else None

    def act(self, do: str, what: str = "voice", length: timedelta = timedelta()) -> str:
        """Raises ValueError if it is none of these."""
        if do not in ("mute", "unmute") or what not in WHAT:
            raise ValueError(f"{do} {what}")
        names = [w for w in WHAT[what] if self.can.get(w, True)]
        if not names:
            return f"I'm only reading what you type, {self.user}, so there's no microphone to switch {'off' if do == 'mute' else 'on'}." if what == "mic" else \
                f"I was started without a voice, {self.user}, so my answers are only on my screen."
        if do == "unmute":
            were = [w for w in names if self.bus.muted[w]]
            for w in names:
                self.bus.mute(w, False)
            if not were:
                return f"I'm not muted, {self.user}." if len(names) > 1 or names == ["voice"] else f"My microphone is on already, {self.user}."
            return f"I can hear you again, {self.user}." if were == ["mic"] else f"I'm back, {self.user}."
        length = min(max(length, timedelta()), LONGEST)
        for w in names:
            self.bus.mute(w, True, length.total_seconds())
        both, here = len(names) == 2, " on the computer" if self.far() else ""
        time = f" for {say_length(length)}" if length else ""
        if "mic" not in names:
            back = "" if length else " Say “unmute yourself” when you want it back."
            return f"My voice is off{here}{time}, {self.user}. My answers will be on my screen.{back}"
        if not self.bus.watched():
            self.show()  # the button to switch it on again has to be somewhere
        how = "To have me back sooner" if length else "When you want me back"
        return f"My {'voice and microphone are' if both else 'microphone is'} off{here}{time}, {self.user}. {how}, press Unmute mic on my screen, or type “unmute” there. " \
               "Other apps can still hear you."
