"""The languages he speaks besides English and Arabic: Spanish, French, German, Italian and Portuguese.

How a request in one of them is dealt with is in interpreter.py. Each has a file here with nothing but its words:
- CODE, LANGUAGE; VOICES: his voice, and Friday's and Edith's, for tongue_voice.py
- KINDS: what to ask the models for, by the calling code of where the user lives, and ANYWHERE for everyone else
- USERS: "sir"; FORMAL, CLOSE: how Jarvis, and Friday and Edith, address the user; EXAMPLE: for the prompt that puts a request into English
- WORDS: common ones, without accents, to know the language by; PHRASES: common requests, by the English for each
- POLITE, CALLS: what may stand around a request; ASKS_FOR: what is meant for him when he has just said that someone wrote
- NUMBERS, TIMER, VOLUME: a timer and the volume; TIME, ONE: the time
- STOCK, ACKS, SCENES, NEVER_LEFT, ALREADY: his own lines (see interpreter.Interpreter)

To add one: a file like these, its name in ALL, and a look at how well it is heard and said (tests/live_tongues.py).
"""
from __future__ import annotations

import re
import unicodedata

from ..interpreter import Interpreter
from ..plain_words import WORDS as _PLAIN
from . import french, german, italian, portuguese, spanish

ALL = {m.CODE: m for m in (spanish, french, german, italian, portuguese)}
NAMES = {m.LANGUAGE: code for code, m in ALL.items()}

_APART = re.compile(r"[^\w]+")


def plain(text: str) -> str:
    """Without capitals, accents and punctuation: "¿Qué hora es?" -> "que hora es"."""
    t = unicodedata.normalize("NFKD", text.lower().replace("ß", "ss"))
    return " ".join(_APART.sub(" ", "".join(c for c in t if not unicodedata.combining(c))).split())


# Said the same way in English and in these.
ANYWHERE = frozenset("a no ok okay stop hi hey pc jarvis friday ultron edith sir pause computer email emails mail mails sms app apps spotify whatsapp screenshot timer internet video "
                     "photo application problem comment continue capture serve data fine fall van mit warm hat tag mon midi pasta piano logo ate com sara ali con al o s t d m e i y c l n".split())
ENGLISH = (frozenset(w for word in _PLAIN for w in plain(word).split() if len(w) > 1 or w == "i") | frozenset(
    "tell turn put my me you your what whats who where when why how the this that these those is are was were am be been do does did done will would can could should shall "
    "have has had not dont and or but if then than from of to in on at for with about play open close stop start find search show read write send text call remind set make give get go come let "
    "yes yeah yep nope okay please thanks thank morning evening afternoon night tomorrow today yesterday week month year hour minute song music weather time day name mean means said say says think know "
    "need want like love help work works really right good great bad new old big little more less much many some any all every just also still again never always maybe very too here there now".split())) - ANYWHERE
# "Omar's", an address, a file name and "Al-Saleh" say nothing about the language.
_NOT_WORDS = re.compile(r"(?<=\w)['’]s\b|\bal-(?=[a-z])|\S+@\S+|\b[\w-]+(?:\.[\w-]+)+\b", re.I)
_NAME = r"(?:jarvis|jarvi|yarvis|jarbis|charvis|javis|jervis|giarvis|dscharvis|djarvis)"


class Tongue(Interpreter):
    no_user = r"(?:\s|,)*\{user\}"

    def __init__(self, module, options: dict, *a, country: str = "", **kw):
        """module: one of ALL. country: the calling code of where the user lives ("52")."""
        m = self.m = module
        self.country = str(country)
        self.code, self.language, self.users, self.example = m.CODE, m.LANGUAGE, m.USERS, m.EXAMPLE
        self.stock, self.acks, self.scenes, self.never_left, self.already = m.STOCK, m.ACKS, m.SCENES, m.NEVER_LEFT, m.ALREADY
        self.manners = {
            "jarvis": f"Short, warm and dry, like a composed butler, saying {m.FORMAL}; call the user {{user}}",
            "friday": f"Short, warm and direct, like a sharp friend, saying {m.CLOSE}. She is a woman and speaks of herself as one. Call the user {{user}}, and only now and then, never {m.USERS['sir']}",
            "ultron": f"Short, cold and amused, like a vast machine mind that finds this beneath it, saying {m.CLOSE}; call the user {{user}} only with irony",
            "edith": f"Short, calm and exact, like a good lookout with a deadpan sense of humour, saying {m.CLOSE}. She is a woman and speaks of herself as one. Call the user {{user}}, and only now and then, never {m.USERS['sir']}",
        }
        lines = [*m.PHRASES.values(), *(line for some in (*m.STOCK.values(), *m.SCENES.values(), m.ACKS, m.NEVER_LEFT, m.ALREADY) for line in some)]
        words = frozenset(plain(" ".join([m.WORDS, *lines]).replace("|", " ").replace("{user}", " ")).split()) - ANYWHERE
        self._own, self._english = words - ENGLISH, ENGLISH - words
        self._phrases = {plain(p): english for english, some in m.PHRASES.items() for p in some.split("|")}
        self._articles = _ARTICLES[m.CODE]
        polite = "|".join(sorted({re.escape(plain(p)) for p in m.POLITE.split("|")}, key=len, reverse=True))
        calls = "|".join(sorted({re.escape(plain(p)) for p in m.CALLS.split("|")}, key=len, reverse=True))
        self._around = re.compile(rf"^(?:(?:{polite}) )+(?=\S)|(?: (?:{polite}))+$")
        self._call = re.compile(rf"^(?:(?:{calls}) )*{_NAME}(?: |$)|(?<=\S) {_NAME}$")
        self._asks_for = re.compile(rf"(?:{'|'.join(re.escape(plain(p)) for p in '|'.join(m.ASKS_FOR).split('|'))})\b")
        number = rf"(?P<n>\d+|{'|'.join(sorted(m.NUMBERS, key=len, reverse=True))})"
        self._timer, self._volume = re.compile(m.TIMER.replace("{n}", number)), re.compile(m.VOLUME.replace("{n}", number))
        super().__init__(options, *a, **kw)

    # ---------- knowing it ----------
    def score(self, text: str) -> tuple[int, int]:
        """How many words of `text` can only be this language, and how many only English."""
        words = dict.fromkeys(self._bare(_NOT_WORDS.sub(" ", text)).split())
        own, english = [w for w in words if w in self._own], sum(w in self._english for w in words)
        first = next((w for w in words if w in self._own or w in self._english), "")
        if first in self._english or all(w in self._articles for w in own):  # "Play La Casa de Papel", "Los Angeles"
            return 0, english
        return len(own), english

    def is_it(self, text: str) -> bool:
        own, english = self.score(text)
        bare = self._bare(text)
        return own > english or bare in self._phrases and not set(bare.split()) <= ENGLISH | ANYWHERE

    def may_be(self, text: str) -> bool:
        """Whether it can be this language, for someone whose voice sounded like it: a few words that could be any."""
        return bool(self._bare(text)) and not set(self._bare(text).split()) & ENGLISH

    def _bare(self, text: str) -> str:
        return self._call.sub("", plain(text))

    # ---------- what is said to him ----------
    def quick(self, text: str) -> str | None:
        t = self._bare(text)
        if not t:
            return "Jarvis"  # only his name
        for t in dict.fromkeys((t, self._around.sub("", t), self._around.sub("", self._around.sub("", t)))):
            if t in self._phrases:
                return self._phrases[t]
            m = self._timer.fullmatch(t)
            if m:
                n, unit = self._number(m["n"]), "second" if m["s"] else "hour" if m["h"] else "minute"
                return f"set a timer for {n} {unit}{'s' if n != 1 else ''}"
            m = self._volume.fullmatch(t)
            if m and self._number(m["n"]) <= 100:
                return f"set the volume to {self._number(m['n'])} percent"
        return None

    def _number(self, n: str) -> int:
        return int(n) if n.isdigit() else self.m.NUMBERS[n]

    def for_him(self, text: str) -> bool:
        return self.quick(text) is not None or bool(re.search(rf"\b{_NAME}\b", plain(text)) or self._asks_for.match(self._around.sub("", self._bare(text))))

    # ---------- what he says ----------
    def needs(self, text: str) -> bool:
        """Whether some of `text` is an English sentence, and not only an English word or name in one of these."""
        return any(self._is_english(part) for part in re.split(r"(?<=[.!?:])\s+|\n+", text))

    def left_in_english(self, text: str) -> bool:
        words = plain(text).split()
        return sum(w in self._english for w in words) > sum(w in self._own for w in words)

    def _is_english(self, sentence: str) -> bool:
        words = plain(sentence).split()
        own, english = sum(w in self._own for w in words), sum(w in self._english for w in words)
        return english > own or not own and len(words) > 3 and plain(sentence) not in self._phrases  # "I found no emails matching"

    def the_time(self, hour: int, minute: int) -> str:
        return (self.m.ONE if hour == 1 and not minute else self.m.TIME).format(h=hour, m=minute)

    @property
    def spoken_as(self) -> str:
        return self.m.KINDS.get(self.country, self.m.ANYWHERE)

    @property
    def reads(self) -> str:
        return self.language


_ARTICLES = {"es": frozenset("el la los las lo de del y en con".split()), "fr": frozenset("le la les l de du des d et en au aux".split()),
             "de": frozenset("der die das von und den dem des".split()), "it": frozenset("il lo la i gli le di del della e".split()),
             "pt": frozenset("o a os as de do da dos das e em no na".split())}


def closest(text: str, fits: list[Interpreter], last: str = "") -> list[Interpreter]:
    """The likeliest first. Between two that fit as well, the one that was last spoken."""
    def how_well(t):
        own, english = t.score(text) if isinstance(t, Tongue) else (99, 0)
        return own - english, t.code == last
    return sorted(fits, key=how_well, reverse=True)


def told(text: str, on, chances: dict[str, float] | None, last: str = "") -> str:
    """The language of what the second model heard, as its code, or "" for English. on: the Tongues there are.
    chances: how likely each language is by the sound of it, or None if that can't be told.
    last: the one that was spoken a moment ago, if one was. "Ok" and a name on their own go with that."""
    sounds = sounds_like(on, chances)
    fits = closest(text, [t for t in on if t.is_it(text)], sounds or last)
    if fits:
        return fits[0].code
    return next((t.code for t in on if t.code == (sounds or last) and t.may_be(text)), "")


def sounds_like(on, chances: dict[str, float] | None) -> str:
    """Which of these it surely was by the sound of it, or ""."""
    return next((t.code for t in on if (chances or {}).get(t.code, 0.0) > 0.5), "")
