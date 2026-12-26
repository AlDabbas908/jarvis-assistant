"""What the user makes of him: his name, voice, pace and colour. "Call yourself Nova", "use Emma's voice", "talk a bit slower",
"keep this colour". A voice they record for him is voice_recording.py's.

Each choice goes into settings.yaml through settings.py, whose screen shows the same choices. Voice, pace and colour count at
once. A new name counts from the next start, as what listens for it is loaded with him: until then he answers to the old one, and
says so.
"""
from __future__ import annotations

import colorsys
import re
import threading

from . import known_as
from .personality import normalize
from .recorded_voice import NAME as RECORDED

VOICES = {  # Kokoro's: (what he calls it, how it sounds, who it is asked for as)
    "bm_george": ("George", "British, calm and deep", "male british"), "bm_fable": ("Fable", "British, lighter", "male british"),
    "bm_daniel": ("Daniel", "British, clear and even", "male british"), "bm_lewis": ("Lewis", "British, low and slow", "male british"),
    "bf_emma": ("Emma", "British, warm", "female british"), "bf_isabella": ("Isabella", "British, bright", "female british"),
    "bf_alice": ("Alice", "British, crisp", "female british"), "bf_lily": ("Lily", "British, soft", "female british"),
    "am_michael": ("Michael", "American, steady", "male american"), "am_fenrir": ("Fenrir", "American, strong", "male american"),
    "af_bella": ("Bella", "American, lively", "female american"), "af_nicole": ("Nicole", "American, close to a whisper", "female american"),
}
COLOURS = {"gold": "gold", "ice": "ice blue", "violet": "violet", "rose": "rose", "white": "white"}  # drawn by hand, in core.js and hud.css
MORE_COLOURS = {"green": "#4fd67a", "emerald": "#2fc98b", "teal": "#36c9b4", "turquoise": "#3fdccf", "cyan": "#4fe0f2", "mint": "#8df0c0", "lime": "#b6e84a",
                "coral": "#ff7f6b", "copper": "#e08a4f", "magenta": "#ee5fd6", "indigo": "#7b7cff", "silver blue": "#a9c4e6"}
USUAL_PACE = 1.15
SLOWEST, FASTEST = 0.7, 1.6
SAMPLE = "Good evening. Everything is in order, and I'm at your service."
_HEX = re.compile(r"#[0-9a-fA-F]{6}")

_CALLED = re.compile(r"(?:(?:can|could|may) i call you|(?:i want to|i'd like to|i'll|let me|i will|i'm going to) call you|(?:from now on )?(?:call|rename) yourself(?: to)?|"
                     r"(?:change|set) your (?:own )?name(?: back)? to|make your name|your (?:new )?name (?:is now|is going to be|will be|should be)|i want your name to be|"
                     r"(?:go back to being|be) called|go by(?: the name(?: of)?)?|answer to(?: the name(?: of)?)?) (?P<name>[\w'-]+(?: [\w'-]+)?)")
_ASKS_NAME = re.compile(r"(?:can|could|may) i (?:change your name|rename you|give you (?:a|another|a new) name|call you something else)|what (?:else )?(?:can|could|should) i call you|"
                        r"(?:change|i want to change) your name|(?:what|which) names (?:can|could) (?:you have|i give you|you hear)(?: well)?")
_WHO = "|".join(v[0].lower() for v in VOICES.values())
_SORT = r"(?P<sort>(?:(?:british|english|american|male|female|man|men|woman|women|man's|woman's|lady's|girl's|guy's|deeper|deep|whispering) ?)+)"
_VOICE = re.compile(rf"(?:use|try|take|switch to|change (?:your voice )?to|speak (?:with|in)|talk (?:with|in)|give yourself|have) (?:the )?(?P<who>{_WHO})(?:'s)?(?: voice)?|"
                    rf"(?:sound|talk|speak) like (?P<who2>{_WHO})|(?:change|switch|set) your voice to (?:the )?(?P<who3>{_WHO})(?:'s)?(?: voice| one)?")
_VOICE_SORT = re.compile(rf"(?:use|try|take|switch to|change to|speak (?:with|in)|talk (?:with|in)|give yourself|change your voice to|i want) (?:a |an |the )?(?:more )?{_SORT} ?(?:accent|voice)")
_ANOTHER = re.compile(r"(?:change your voice|(?:use|try) (?:another|a different|the next) voice|(?:give yourself|get) (?:another|a different|a new) voice|next voice)")
_VOICES = re.compile(r"(?:what|which) (?:other )?voices (?:do you have|can you (?:use|do)|are there|have you got)|(?:list|show me|tell me) your voices")
# "Is there a way to change your voice?" asks what there is, where "change your voice" and "can you change your voice?" have him do it.
_ASKS_VOICE = re.compile(r"(?:(?:is there|do you have|is there any|have you got) (?:a|any|some|another)? ?(?:way|option|setting|chance) (?:for me |of |for you )?(?:to )?(?:chang(?:e|ing)|switch(?:ing)?|pick(?:ing)?|choos(?:e|ing)) your voice|"
                         r"(?:how|where) (?:do|can|could|would|should) (?:i|you|we) (?:change|switch|pick|choose|set) your voice|how to change your voice|"
                         r"(?:can|could|may) (?:i|we) (?:change|switch|pick|choose|set) your voice|(?:is it possible|am i able) to change your voice|(?:can|could) your voice be changed|"
                         r"i(?:'d like to| would like to| want to|'d love to| wanna) (?:change|switch|pick|choose) your voice|"
                         r"do you have (?:any )?(?:other|more|different) voices|(?:can|could) (?:you|i) (?:have|get|give you) (?:a different|another|a new) voice)(?: to (?:something|someone) else)?")
# Someone's voice for his, other than by reading to him ("record a voice for you" is voice_recording.py's). "Do you know my voice?" and "learn my voice" are my_voice.py's.
_OWNER = r"(?:my(?: own)?|(?:a|some)(?: real)? (?:person|friend|celebrity|actor)'s|someone(?: else)?'s|somebody(?: else)?'s)"
_TAPE = r"(?:recordings?|samples?|audio|clips?|voice (?:notes?|recordings?|samples?|clips?))"
_AS_HIS = r"(?:(?:to use |and use it |and have it |to be used |for you to use )?(?:as|for|instead of|to replace) (?:yours|your (?:own )?voice|you)|(?:for you )?to (?:speak|talk|sound) (?:with|in|like)|(?:and|so you can|for you to|to) (?:sound|speak|talk) like (?:me|it|that|them))"
_SOMEONES = re.compile(rf"(?:clone|copy|mimic|imitate) {_OWNER} voice(?: {_AS_HIS})?|"
                       rf"(?:use|take|take on|have) {_OWNER} voice(?: {_AS_HIS})?|(?:speak|talk|answer|reply) (?:to me )?(?:in|with|using) {_OWNER} (?:own )?voice|"
                       rf"(?:sound|speak|talk) (?:just |exactly )?like me|(?:change|switch|set) your voice (?:to|into) (?:mine|{_OWNER} voice|{_OWNER} (?:own|{_TAPE})|a (?:custom|cloned|recorded) (?:one|voice))|make your voice (?:mine|{_OWNER} voice|sound like (?:me|mine))|"
                       rf"(?:(?:can|could|may) i |i want to |i'd like to |let me |is there a way to )?(?:give|send|upload|add|record|use|play)(?: you)? (?:(?:a |an |some |the )?{_TAPE} of (?:my(?:self| own voice| voice)|me(?: talking| speaking)?|{_OWNER} voice)|{_OWNER} (?:own )?(?:voice {_TAPE}|voice|{_TAPE})) {_AS_HIS}|"
                       rf"(?:(?:can|could|may) i |i want to |i'd like to |let me |is there a way to )?(?:give you|upload|add|use|make) (?:a |my own )(?:custom|cloned) voice(?: {_AS_HIS})?|do you (?:do|have|support) voice cloning")
_USUAL = re.compile(r"(?:go back to|use|change back to|switch back to) your (?:usual|normal|old|own|original|first) voice")
_A_BIT = r"(?:a (?:little )?bit |a little |much |even )?"
_PACE = re.compile(rf"(?:talk|speak) {_A_BIT}(?P<how>slower|faster|quicker|more slowly|more quickly)(?: (?:from now on|always|in general))?|(?:slow down|speed up) (?:your voice|when you (?:talk|speak))|"
                   r"you(?:'re| are)? (?:talk|speak|talking|speaking) (?P<too>too fast|too slow|too slowly|too quickly)|(?:talk|speak) (?:at (?:a |your )?)?(?P<usual>normal|usual|normally)(?: (?:speed|pace))?")
_KEEP = re.compile(r"(?:keep|stay|save|remember) (?:this|that|it|the|your) colou?r|(?:always )?(?:stay|start) (?:in )?this colou?r|always (?:look like this|be this colou?r)")
_ALWAYS = re.compile(rf"(?:always be|always (?:start|look)(?: in)?|from now on be|make) (?P<colour>{'|'.join([*COLOURS, 'blue', 'purple', 'pink', *MORE_COLOURS])})(?: (?:your (?:usual |own )?colou?r|from now on|for good))?")
_ALIAS = {"blue": "ice", "purple": "violet", "pink": "rose"}


# ---------- colours ----------
def _rgb(colour: str) -> tuple[int, int, int]:
    return tuple(int(colour[i:i + 2], 16) for i in (1, 3, 5))


def tones(colour: str) -> tuple:
    """The three lights he is drawn in for "#rrggbb": dim, body and bright, as in core.js (tint). One too dark to be seen on black is lifted."""
    h, light, s = colorsys.rgb_to_hls(*(c / 255 for c in _rgb(colour)))
    light = max(light, 0.55)
    made = ((h, light * 0.55, min(1.0, s * 1.15)), (h, light, s), (h, light + (1 - light) * 0.8, s))
    return tuple(tuple(round(255 * c) for c in colorsys.hls_to_rgb(*m)) for m in made)


def colour_of(value) -> str:
    """A colour he can take, from a name or "#rrggbb": one of COLOURS or "#rrggbb" in small letters. "" if it is neither."""
    v = str(value or "").strip().lower()
    v = _ALIAS.get(v, v)
    return v if v in COLOURS else MORE_COLOURS.get(v, v if _HEX.fullmatch(v) else "")


def colour_name(colour: str) -> str:
    return COLOURS.get(colour) or next((n for n, c in MORE_COLOURS.items() if c == colour), "that colour")


# ---------- what settings.py asks of a value ----------
def a_name(settings, value) -> str:
    from .settings import Refused

    why = known_as.trouble(value)
    own = getattr(getattr(settings.brain, "cast", None), "own", None)
    if not why and own and own.them and own.them.name.lower() == known_as.tidy(value).lower():
        why = f"{own.them.name} is the character you made"
    if why:
        raise Refused(f"{why[:1].upper()}{why[1:]}.")
    return known_as.tidy(value)


def a_colour(settings, value) -> str:
    from .settings import Refused

    got = colour_of(value)
    if not got:
        raise Refused("That isn't a colour he knows.")
    return got


def about_name(settings) -> dict:
    """What the page says under his name (hud/static/style.js): names he hears well, and how well he should hear the one he has."""
    how, why = known_as.wakes(settings.value_of("known_as") or known_as.name())
    return {"names": list(known_as.SUGGESTED), "how": how, "why": why}


# ---------- the choices ----------
class Style:
    def __init__(self, settings):
        """settings: a Settings (settings.py), which checks, keeps and applies what is chosen."""
        self.settings, self.cfg, self.user = settings, settings.cfg, settings.user

    # What there is now.
    @property
    def name(self) -> str:
        """What he is called, or will be from the next start."""
        return str(self.cfg.raw.get("known_as") or known_as.name())

    @property
    def voice(self) -> str:
        return str(self.cfg.voice.get("kokoro_voice", "bm_george"))

    @property
    def pace(self) -> float:
        return float(self.cfg.voice.get("speech_speed", 1.15))

    def _speaker(self):
        s = self.settings.speaker
        return getattr(s, "inner", s)

    # Each of these returns (whether it was done, what he says of it).
    def set_name(self, wanted: str) -> tuple[bool, str]:
        new = known_as.tidy(wanted)
        if new.lower() == self.name.lower():
            return True, f"I'm {new} already, {self.user}." if new.lower() == known_as.name().lower() else f"{new} it is, once I've been restarted."
        done = self.settings.change("known_as", new)
        if not done["ok"]:
            return False, f"Not that one, {self.user}. {done['why']}"
        if new.lower() == known_as.name().lower():
            return True, f"Then I stay {new}, {self.user}."
        note = known_as.wakes(new)
        return True, f"{new} it is, {self.user}, from the next time I start.{'' if note[0] == 'good' else f' {note[1]}'} Say “restart yourself” whenever it suits. Until then I'm still {known_as.name()}."

    def set_voice(self, voice: str) -> tuple[bool, str]:
        """"": away from the recorded one, if that is what he has."""
        if not voice:
            return self.set_voice("bm_george") if self.voice == RECORDED else (True, "")
        if self.settings.find("voice.kokoro_voice") is None or not self.settings.change("voice.kokoro_voice", voice)["ok"]:
            return False, f"I can't change my voice here, {self.user}: the engine with a choice isn't running."
        if voice == RECORDED:
            it = self._recorded()
            it.wait()
            return True, (f"This is the voice you recorded, {self.user}." if it.ready else f"I'll speak in the voice you recorded as soon as it's ready, {self.user}.") + " Say “use your usual voice” if you'd rather have my own voice back."
        return True, f"This is {VOICES[voice][0]}, {self.user}. Say “use your usual voice” if you'd rather have the first one back."

    def _recorded(self):
        return getattr(self.settings.brain, "recorded_voice", None)

    def set_pace(self, pace: float) -> tuple[bool, str]:
        done = self.settings.change("voice.speech_speed", max(SLOWEST, min(FASTEST, pace)))
        return done["ok"], f"Like this, {self.user}?" if done["ok"] else done["why"]

    def set_colour(self, colour: str) -> tuple[bool, str]:
        done = self.settings.change("hud.colour", colour)
        return done["ok"], f"I'll stay {colour_name(colour_of(colour))}, {self.user}." if done["ok"] else done["why"]

    def hear(self, voice: str) -> dict:
        """Play a line in one of his voices, without taking it."""
        speaker = self._speaker()
        if voice == RECORDED and speaker is not None and self.voice != RECORDED:  # it takes a moment, and two gigabytes of memory
            return {"ok": False, "why": "Choose it to hear it. It takes a moment to start."}
        if voice not in (*VOICES, "af_heart", RECORDED) or not hasattr(speaker, "sample") or not speaker.has(voice):
            return {"ok": False, "why": "That voice can't be played here."}
        if speaker.muted():
            return {"ok": False, "why": "His voice is muted. Unmute it to hear this one."}
        if speaker.speaking.is_set():
            return {"ok": False, "why": "He is talking. Try again in a moment."}
        threading.Thread(target=speaker.sample, args=(voice, self.pace, SAMPLE), name="voice sample", daemon=True).start()
        return {"ok": True}

    # ---------- by voice ----------
    def handle(self, text: str) -> str | None:
        """What he says if `text` changes or asks about one of these, else None."""
        t = re.sub(r"^(?:(?:so|and|ok|okay|hey|please|jarvis|can you|could you|now|from now on) )+|(?: (?:please|now|from now on|instead|then))+$", "", normalize(text))
        if t and len(t.split()) <= 24 and _SOMEONES.fullmatch(t):
            return (f"Only in a voice that is read to me here, live, {self.user}, so that nobody's is taken without them. I don't take recordings. "
                    "If it's yours, say “record a voice for you”, and read me a few lines.")
        if not t or len(t.split()) > 12:
            return None
        m = _CALLED.fullmatch(t)
        if m:
            name = m["name"]
            if name.split()[0] in ("a", "an", "the", "my", "it", "that", "me", "back", "when", "if", "later", "in", "at", "on", "tomorrow", "something", "names", "whatever"):
                return None  # "can I call you back"
            own = known_as.renamed() and name in ("jarvis", known_as.name().lower()) and "JARVIS" not in text
            return self.set_name(known_as.name() if own else name)[1]
        t = re.sub(r"(?: (?:please|now|jarvis))+$", "", t)
        if _ASKS_NAME.fullmatch(t):
            good = [n for n in known_as.SUGGESTED if n.lower() != self.name.lower()][:5]
            return f"Whatever you like, {self.user}: say “call yourself {good[0]}”. I hear {', '.join(good[:-1])} and {good[-1]} well. Friday, Ultron and Edith are taken."
        m = _VOICE.fullmatch(t)
        if m:
            who = m["who"] or m["who2"] or m["who3"]
            return self.set_voice(next(v for v, about in VOICES.items() if about[0].lower() == who))[1]
        if _USUAL.fullmatch(t):
            return self.set_voice("bm_george")[1]
        m = _VOICE_SORT.fullmatch(t)
        if m:
            return self._sort(m["sort"])
        if _ANOTHER.fullmatch(t):
            all_of_them = list(VOICES)
            at = all_of_them.index(self.voice) if self.voice in VOICES else -1
            return self.set_voice(all_of_them[(at + 1) % len(all_of_them)])[1]
        if _VOICES.fullmatch(t):
            return ("I have " + ", ".join(f"{n}" for n, *_ in list(VOICES.values())[:-1]) + f" and {list(VOICES.values())[-1][0]}, {self.user}. "
                    f"I'm {VOICES[self.voice][0] if self.voice in VOICES else 'the voice you recorded' if self.voice == RECORDED else 'someone else'} now. Say “use Emma's voice” to try one.")
        if _ASKS_VOICE.fullmatch(t):
            return self._choice()
        m = _PACE.fullmatch(t)
        if m:
            if m["usual"]:
                return self.set_pace(USUAL_PACE)[1]
            slower = "slow" in (m["how"] or "") or (m["too"] or "") in ("too fast", "too quickly") or t.startswith("slow down")
            return self.set_pace(self.pace + (-0.1 if slower else 0.1))[1]
        if _KEEP.fullmatch(t) and self.settings.brain.stage is not None:
            return self.set_colour(self.settings.brain.stage.colour)[1]
        m = _ALWAYS.fullmatch(t)
        if m and (t.startswith(("always", "from now on")) or re.search(r"colou?r|from now on|for good", t[m.start("colour"):])):
            return self.set_colour(m["colour"])[1]
        return None

    def _choice(self) -> str:
        """What there is to choose from, and how."""
        if self.settings.find("voice.kokoro_voice") is None:
            return f"The voice engine running here has only the one, {self.user}."
        return (f"I have {len(VOICES)} voices to choose from, British and American, men and women, {self.user}. Say “use Emma's voice” or “use an American voice”, "
                "or “try another voice” to go through them. “Show me your settings” lets you hear each one first. “Record a voice for you” gives me one of your own.")

    def _sort(self, sort: str) -> str:
        words = set(sort.replace("'s", "").split())
        if "whispering" in words:
            return self.set_voice("af_nicole")[1]
        now = VOICES.get(self.voice, ("", "", "male british"))[2].split()
        sex = "female" if words & {"female", "woman", "women", "lady", "girl"} else "male" if words & {"male", "man", "men", "guy", "deep", "deeper"} else now[0]
        accent = "american" if "american" in words else "british" if words & {"british", "english"} else now[1]
        fits = [v for v, about in VOICES.items() if about[2] == f"{sex} {accent}"]
        if words & {"deep", "deeper"} and accent == "british":
            fits = ["bm_lewis"]
        return self.set_voice(next((v for v in fits if v != self.voice), fits[0]))[1]
