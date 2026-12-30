"""Talking to Jarvis in another language than English, or in two at once, and being answered the same way.

Everything he can do is understood in English, so what was said in another language is put into English first, and then goes the
way of any other request. The common ones are looked up; the rest takes one short call to a model. What is to be sent,
written down or searched for stays in the user's own words.

For as long as that request lasts, the models are asked to answer in that language, and his own ready-made lines are put into
it on their way out (Speaker and Bus below). The next request in English gets English again.

An Interpreter is one language: Arabic (arabic.py), and those in tongues/. Tongues is all of them that are switched on.
"""
from __future__ import annotations

import json
import random
import re
import threading
from collections import OrderedDict

from . import personality
from .conversation import _UNKEPT, shown

MODELS = {"model": "gpt-6-luna", "effort": "low", "claude": {"model": "sonnet", "effort": "low"}, "prefer": "claude"}
_SCHEMA = {"type": "object", "properties": {"text": {"type": "string"}}, "required": ["text"], "additionalProperties": False}
_IS_TIME = re.compile(r"It's (\d{1,2}):(\d\d) ([AP])M, .+\.")


class Said(str):
    """A request put into English. `original` is what was really said, `tongue` the language of that ("ar")."""
    original = ""
    tongue = ""

    def __new__(cls, english: str, original: str, tongue: str = "ar"):
        it = super().__new__(cls, english)
        it.original, it.tongue = original, tongue
        return it


class Heard(str):
    """What was heard, where the sound told which language it was in."""
    tongue = ""

    def __new__(cls, text: str, tongue: str):
        it = super().__new__(cls, text)
        it.tongue = tongue
        return it


class Line(str):
    """Something to say in another language: `by` is the Interpreter, which knows the voice for it."""
    by = None

    def __new__(cls, text: str, by):
        it = super().__new__(cls, text)
        it.by = by
        return it


def original(text) -> str:
    """What was really said, if it wasn't in English, else ""."""
    return getattr(text, "original", "")


class Interpreter:
    """One language, and what he needs to be spoken to in it. The words themselves are in the classes made from this one."""

    code = ""      # "es"
    language = ""  # "Spanish"
    users: dict[str, str] = {}                        # "sir", in this language
    stock: dict[str, list[str]] = {}                  # his lines, by the list in personality.py that the English is picked from
    acks: list[str] = []
    scenes: dict[tuple[str, int], list[str]] = {}     # when one makes way for another (cast.SCENES): by who comes, what the one who goes says (0) and the one who comes (1)
    never_left: list[str] = []
    already: list[str] = []
    manners: dict[str, str] = {}                      # by who has the voice (cast.py)
    no_user = r"(?:\s|,)*\{user\}"                    # taken out of a line when there is nothing to call them

    def __init__(self, options: dict, ask=None, user: str = "sir", names=lambda: (), recent=lambda: (), acks=()):
        """ask(prompt, model=, effort=, output_schema=): one of the models. names: the people in the user's notes.
        recent: the last exchanges, as (what they said, what he answered)."""
        self.options, self.ask, self.names, self.recent = options, ask, names, recent
        self._user = self.users.get(user.lower(), user)
        self._cast = None             # who has the voice (cast.py)
        self._made_by = "jarvis"      # whose lines `_made` holds
        self._ready_made = self._all_ready_made(user, acks)
        self.voice = None             # what speaks it, with `ready`, warm() and make(). Set by main when he has a voice at all
        self.now: str | None = None   # what is being answered in this language at the moment, as it was said
        self.asked = False            # and whether that was in this language too
        self._made: OrderedDict[str, str] = OrderedDict()  # his English lines and what they became
        self._lock = threading.Lock()

    # ---------- for each language to say ----------
    def is_it(self, text: str) -> bool:
        """Whether `text` is in this language."""
        raise NotImplementedError

    def quick(self, text: str) -> str | None:
        """The English for a common request, looked up, or None."""
        raise NotImplementedError

    def called(self, text: str) -> tuple[str, str]:
        """Someone else called before a request: ("Friday", the rest), or ("", "")."""
        return "", ""

    def for_him(self, text: str) -> bool:
        """Said in a room full of people talking, when he has just mentioned that someone wrote: whether it is for him."""
        return self.quick(text) is not None

    def needs(self, text: str) -> bool:
        """Whether some of `text` still has to be put into this language."""
        raise NotImplementedError

    def left_in_english(self, text: str) -> bool:
        """Whether one sentence of his stayed English after all, so that it is for his own voice."""
        return self.needs(text)

    def the_time(self, hour: int, minute: int) -> str:
        """hour: 0 to 23. With {user} in it."""
        raise NotImplementedError

    def polished(self, line: str) -> str:
        return line

    @property
    def spoken_as(self) -> str:
        """For a model: which kind of the language, and how it is written."""
        raise NotImplementedError

    reads = ""       # for a model: what it was written down as
    rules: tuple[str, ...] = ()  # and what else to know when it is put into English

    # ---------- who is speaking ----------
    def _all_ready_made(self, user: str, acks) -> dict[str, list[str]]:
        """Each of his ready-made English lines, and those that do for it."""
        lists = [(getattr(personality, name), own) for name, own in self.stock.items()] + [(acks, self.acks)]
        return {shape: own for lines, own in lists for shape in _shapes(lines, user)}

    def join(self, cast):
        """Have the others' stock lines ready too, or each would wait for a model."""
        from .cast import NEVER_LEFT, OTHERS, SCENES

        self._cast = cast
        coming = [(lines, self.scenes[to, i]) for (_, to), (_, *said) in SCENES.items() for i, lines in enumerate(said) if (to, i) in self.scenes]
        coming += [(NEVER_LEFT, self.never_left)] + [(them.ALREADY, self.already) for them in OTHERS.values()]
        for lines, own in coming:
            for shape in _shapes([line.replace("{name}", cast.name) for line in cast._lines(lines)], cast.user):
                self._ready_made.setdefault(shape, own)
        for them in OTHERS.values():
            lists = [(them.LINES.get(name, []), own) for name, own in self.stock.items()] + [(them.ACKS, self.acks)]
            for lines, own in lists:
                for shape in _shapes(cast._lines(lines), cast.user):
                    self._ready_made.setdefault(shape, own)

    @property
    def who(self) -> str:
        return self._cast.who if self._cast else "jarvis"

    @property
    def user(self) -> str:
        """What the user is called. Friday and Edith call nobody sir, and the user's own character has a word of its own."""
        if self.who == "own":
            return self._cast.others["own"].calls_them
        return self._cast.friend if self.who in ("friday", "edith") else self._user

    @property
    def how(self) -> str:
        if self.who == "own":  # the user made it up, so nobody has put its manner into this language
            d = self._cast.others["own"].design
            manner = f"Like a character the user made up, called {d['name']}: {d['trait']}. {d['manner']} Call the user {self.user or 'by no name'}"
        else:
            manner = self.manners[self.who].format(user=self.user or "by no name")
        return f"{self.spoken_as}. {manner}"

    # ---------- what the user says ----------
    def quickly(self, text: str) -> str:
        """`text`, put into English if it is one of the common requests. No model is asked."""
        got = self.quick(text)
        return Said(got, text, self.code) if got else text

    def english(self, text: str, known: bool = False) -> str:
        """`text`, put into English if it is in this language. That is a Said, which knows the original. known: it is, for certain."""
        if original(text) or not (known or self.is_it(text)):
            return text
        got = self.quick(text)
        if got is None:
            try:
                called, rest = self.called(text)
                got = self._model(self._to_english(rest or text))
                if called:
                    got = f"Hey {called}, {got}"
            except Exception as e:  # the models that answer read it too, so it goes on as it is
                print(f"[{self.language}] couldn't put that into English ({e.__class__.__name__}: {e}).")
        return Said(got or text, text, self.code)

    def _to_english(self, text: str) -> str:
        names = ", ".join(self.names())[:3000]
        lately = "\n".join(f"User: {a}\nAssistant: {b[:300]}" for a, b in list(self.recent())[-2:])
        return "\n".join(filter(None, [
            f"Put this request to a voice assistant into English, the way the user would have said it to him in English. It is {self.reads}, "
            "maybe with English words, written down by speech recognition, so a word may be misheard: go by what makes sense.",
            "- Plain and short. A command stays a command (\"Open Spotify\", \"Remind me at 5 to call Omar\"), a question a question, a yes or no a yes or no.",
            "- Leave nothing out, add nothing, and don't answer it.",
            f"- Words that are to be sent to someone, written down, typed, put in a note, a reminder or an event, or searched for stay in {self.language}, exactly as "
            f"said. Only change who is speaking where the sense needs it: {self.example}.",
            *self.rules,
            "- Times and numbers in digits. Names of people, apps, songs and places in Latin letters, as they are usually spelt.",
            f"- People the user knows, spelt like this: {names}" if names else "",
            f"The conversation so far, only to understand it by:\n{lately}" if lately else "",
            f"The request:\n{text}"]))

    example = ""

    def _model(self, prompt: str) -> str:
        o = {**MODELS, **{k: v for k, v in self.options.items() if k in MODELS}}
        reply = self.ask(prompt, model=o["model"], effort=str(o["effort"]), sandbox="read-only", output_schema=_SCHEMA)
        found = re.search(r"\{.*\}", reply, re.S)
        return str(json.loads(found[0] if found else reply)["text"]).strip()

    # ---------- what he says ----------
    @property
    def can_speak(self) -> bool:
        """Until his voice for it is there, he answers in English. With no voice at all he only writes, and can write anything."""
        return self.voice is None or self.voice.ready

    def about(self) -> str:
        """For the prompt of a model that writes the answer."""
        if self.now is None:
            return ""
        said = f"The user said this in {self.language}: \"{self.now}\". The request you are given is that, put into English. " if self.asked else ""
        return (f"{said}Write everything that is said to the user in {self.how}. Write times in words. That is only for what you say to them: "
                "names, commands and the like stay as they have to be, and what is to be sent, typed or noted down is in the user's own words, in "
                "the language they said it in, unless they ask for another.")

    def line(self, text: str) -> str:
        """One of his lines, in this language. As it was if it is already, or if it can't be done."""
        if not text or not text.strip() or not (self.needs(text) or _shape(text) in self._ready_made):
            return text
        if self._made_by != self.who:  # the same English isn't the same in another's mouth
            with self._lock:
                self._made.clear()
                self._made_by = self.who
        out = self.as_said(text)
        if out != text or text in self._made:
            return out
        out = self._stock(text)
        if out is None:
            try:
                out = self._model(f"Say this, which a voice assistant is about to tell the user, in {self.how}. Keep all of it, with every name, "
                                  f"number, link and ⟦mark⟧, and the same lines. What is in {self.language} already stays exactly as it is. Write times in words."
                                  f"\n\n{text}") or text
            except Exception as e:
                print(f"[{self.language}] couldn't say that ({e.__class__.__name__}: {e}).")
                out = text
        self._keep(text, out)
        return out

    def _keep(self, text: str, out: str):
        with self._lock:
            self._made[text] = self._made[out] = out
            while len(self._made) > 200:
                self._made.popitem(last=False)

    def _stock(self, text: str) -> str | None:
        lines = self._ready_made.get(_shape(text))
        if lines:
            return self._calling(random.choice(lines))
        m = _IS_TIME.fullmatch(text)
        return self._calling(self.the_time(int(m[1]) % 12 + 12 * (m[3] == "P"), int(m[2]))) if m else None

    def _calling(self, line: str) -> str:
        """`line` with what the user is called, or without that part when there is nothing to call them."""
        line = line.format(user=self.user) if self.user else re.sub(self.no_user, "", line)
        return self.polished(line)

    def reply(self, text: str, spoken: str) -> tuple[str, str]:
        """An answer as shown and as spoken. What other people wrote in it (conversation.unkept) goes to no model."""
        from .brain import clean_for_speech as clean

        kept: list[str] = []

        def put_by(m):
            kept.append(m[0])
            return f"⟦{len(kept)}⟧"

        def put_back(t: str) -> str:
            return re.sub(r"⟦(\d+)⟧", lambda m: kept[int(m[1]) - 1] if int(m[1]) <= len(kept) else "", t)

        def turned(t: str) -> str:
            kept.clear()
            bare = _UNKEPT.sub(put_by, t)
            out = self.line(bare)
            if any(out.count(f"⟦{i + 1}⟧") != 1 for i in range(len(kept))):
                out = bare  # one of them got lost: better in English than without it
            out = put_back(out)
            seen = shown(out)
            self._keep(shown(t), seen)  # so nothing of it is ever sent on by line()
            return seen
        if text == spoken:
            text = spoken = turned(text)
        elif len(text) <= 700 and clean(text) == spoken:
            was = shown(spoken)
            text = turned(text)
            spoken = clean(text)
            self._keep(was, spoken)
        else:
            text, spoken = shown(text), turned(spoken)
            self._keep(text, text)  # long, or with details to look at: shown as it is
        return text, spoken

    def as_said(self, text: str) -> str:
        """A line of his as the user heard it."""
        with self._lock:
            return self._made.get(text, text)


def _shape(text: str) -> str:
    """A line without its punctuation, to know it by."""
    return re.sub(r"\W+", " ", text.lower()).strip()


def _shapes(lines, user: str) -> set[str]:
    return {_shape(line.removeprefix("~").replace("{user}", user).replace("{part}", part))
            for line in lines for part in ("Good morning", "Good afternoon", "Good evening")}


# ---------- all of them ----------
_TO_ME = r"(?:speak|talk|answer|reply|respond)(?: to)?(?: me)?(?: only)?(?: back)?(?: in)?"
_FOLLOW = "whichever language i use|the language i use|both(?: languages)?"
_WHICH = (r"(?:(?:hey |ok |okay )?jarvis )?(?:(?:please|can you|could you|from now on|always|only) )*"
          rf"(?:{_TO_ME}|(?:switch|go back|change) to) (?P<lang>%s|{_FOLLOW})(?: (?:please|from now on|again|now|only|always|jarvis))*")
_LEARN = (r"(?:(?:hey |ok |okay )?jarvis )?(?:(?:please|can you|could you|i want you to|i'd like you to|will you) )*"
          r"(?:(?:learn|start (?:speaking|understanding|using)|turn on|switch on)(?: to (?:speak|understand))?|(?P<off>stop (?:speaking|understanding|using)|turn off|switch off|forget)) (?P<lang>%s)(?: (?:please|too|as well|now|jarvis))*")


class Tongues:
    """Every language he is spoken to in, besides English."""

    def __init__(self, on: list[Interpreter], known=(), turn=None):
        """known: the names of all those there are ("Spanish"). turn(name, on): switch one on or off in the user's settings,
        from the next start, and say so."""
        self.on, self.known, self.turn = on, tuple(known), turn
        self.stay = ""   # "ar", or "en": asked for, whatever the user speaks
        self.current: Interpreter | None = None  # the one that is being answered in at the moment
        self._last = ""  # the one last spoken, where a word could be either ("sí" and "sì")
        self.practising = lambda: False  # what is said is for a language to be practised (partner.py): it stays as it is, and so does what he says
        names = "|".join(["english", *(n.lower() for n in self.known), *(t.language.lower() for t in on if t.language not in self.known)])
        self._which, self._learn = re.compile(_WHICH % names), re.compile(_LEARN % names)

    def __iter__(self):
        return iter(self.on)

    def by(self, code: str) -> Interpreter | None:
        return next((t for t in self.on if t.code == code), None)

    def join(self, cast):
        for t in self.on:
            t.join(cast)

    # ---------- what the user says ----------
    def of(self, text) -> Interpreter | None:
        """Whose language `text` is in, or was before it was put into English. None: English, or none he has."""
        if not text or self.practising():
            return None
        told = self.by(getattr(text, "tongue", ""))
        if told or original(text):
            return told
        fits = [t for t in self.on if t.is_it(text)]
        if len(fits) > 1:
            from .tongues import closest

            fits = closest(text, fits, self._last)
        return fits[0] if fits else None

    def foreign(self, text) -> bool:
        """It isn't English, and hasn't been put into it yet, or won't be."""
        return self.practising() or not original(text) and self.of(text) is not None

    def quickly(self, text: str) -> str:
        t = None if original(text) else self.of(text)
        return t.quickly(text) if t else text

    def english(self, text: str) -> str:
        t = None if original(text) else self.of(text)
        if t is None:
            return text
        self._last = t.code
        return t.english(text, known=True)

    def for_him(self, text: str) -> bool:
        t = self.of(text)
        return t is None or t.for_him(original(text) or text)

    # ---------- what he says ----------
    @property
    def now(self) -> str | None:
        return self.current.now if self.current else None

    def answers_in(self, text) -> Interpreter | None:
        """The language the answer to `text` is to be in, if that isn't English."""
        if self.practising():
            return None
        t = self.by(self.stay) if self.stay else self.of(text) if original(text) else None
        return t if t and t.can_speak else None

    def begin(self, text):
        """What is said from here on is in the language of the answer to `text`."""
        self.current = self.answers_in(text)
        if self.current:
            self.current.now = original(text) or str(text)
            self.current.asked = self.of(text) is self.current

    def end(self):
        for t in self.on:
            t.now = None
        self.current = None

    def dress(self, text, speaker, bus):
        """The speaker and the bus to answer `text` with."""
        t = self.answers_in(text)
        if t:
            if t.voice is not None:
                t.voice.warm()
            return Speaker(speaker, t), Bus(bus, t, original(text) or text)
        return speaker, Bus(bus, None, original(text)) if original(text) else bus

    def about(self) -> str:
        return self.current.about() if self.current else ""

    def as_said(self, text: str) -> str:
        """A line of his as the user heard it."""
        return next((said for t in self.on if (said := t.as_said(text)) != text), text)

    # ---------- being told which to use ----------
    def handle(self, text: str) -> str | None:
        """What to say to "speak to me in Arabic", or None if that isn't what was asked."""
        t = re.sub(r"[^\w\s']", "", text.lower()).strip()
        m = self._learn.fullmatch(t)
        if m and self.turn and m["lang"] != "english":
            here = next((x for x in self.on if x.language.lower() == m["lang"]), None)
            if m["off"]:
                return self.turn(m["lang"].title(), False) if here else f"I don't use {m['lang'].title()} as it is."
            return f"I understand {here.language} already. Just talk to me in it." if here else self.turn(m["lang"].title(), True)
        m = self._which.fullmatch(t)
        if not m or m["lang"] == "english" and not self.on:
            return None
        name = m["lang"].title()
        if re.fullmatch(_FOLLOW, m["lang"]):
            self.stay = ""
            return "Very well. I'll answer in whichever language you use."
        if m["lang"] == "english":
            self.stay = "en"
            others = " or ".join(x.language for x in self.on[-2:]) if len(self.on) < 3 else "another language"
            return f"English it is, until you ask for {others}."
        it = next((x for x in self.on if x.language == name), None)
        if it is None:
            return self.turn(name, True) if self.turn else f"I don't speak {name} yet."
        self.stay = it.code
        if not it.can_speak:
            return f"My {name} voice isn't ready yet. I'll use it as soon as it is."
        return f"{name} it is, until you ask for English."


def make_tongues(cfg, ask, notes=None, recent=lambda: ()) -> Tongues:
    """The languages that are switched on: `arabic:` and `languages:` in config.yaml. ask(options): asks the model those settings name."""
    from .arabic import Arabic
    from .tongues import ALL, Tongue

    arabic, others = cfg.raw.get("arabic") or {}, cfg.raw.get("languages") or {}
    country = re.sub(r"\D", "", str(others.get("country") or (cfg.raw.get("messages") or {}).get("country_code") or ""))
    acks = [line for r in cfg.routes.values() for line in (getattr(r, "ack", None) or [])]
    given = (str(cfg.raw.get("user_name", "sir")), lambda: notes.names() if notes else (), recent, acks)
    on: list[Interpreter] = [Arabic(arabic, ask(arabic), *given, country=country)] if arabic.get("enabled", False) else []
    names = asked_for(others)
    on += [Tongue(m, others, ask(others), *given, country=country) for m in ALL.values() if m.LANGUAGE.lower() in names]
    known = ["Arabic", *(m.LANGUAGE for m in ALL.values())]

    def turn(name: str, is_on: bool) -> str:
        from .config import save_settings

        if name == "Arabic":
            save_settings({"arabic": {"enabled": is_on}})
        else:
            now = asked_for(cfg.raw.get("languages") or {})
            now = [n for n in now if n != name.lower()] + [name.lower()] * is_on
            cfg.raw.setdefault("languages", {})["speak"] = now  # so that a second one doesn't undo the first
            save_settings({"languages": {"speak": now}})
        return (f"I'll have {name} ready the next time I start. I download a voice for it first, so give me a minute then." if is_on
                else f"I'll leave {name} alone from the next time I start.")
    return Tongues(on, known, turn)


def asked_for(options: dict) -> list[str]:
    """The names in `languages: speak`, however they were written there."""
    speak = options.get("speak") or []
    return [str(x).strip().lower() for x in ([speak] if isinstance(speak, str) else speak)]


class Speaker:
    """His voice for an answer in another language. Everything else about the speaker is the real one's."""

    def __init__(self, inner, tongue: Interpreter):
        self.__dict__.update(_inner=inner, _tongue=tongue)

    def __getattr__(self, name):
        return getattr(self._inner, name)

    def __setattr__(self, name, value):
        setattr(self._inner, name, value)

    def line(self, text: str) -> str:
        return self._tongue.line(text)

    def reply(self, text: str, spoken: str) -> tuple[str, str]:
        return self._tongue.reply(text, spoken)

    def ready(self, text: str) -> str:
        """Already in this language. Neither the caption nor the voice should ask a model."""
        self._tongue._keep(text, text)
        return text

    def _said(self, text: str) -> str:
        return Line(self._tongue.line(text), self._tongue)

    def say(self, text, *a, **kw):
        if isinstance(text, str):
            return self._inner.say(self._said(text), *a, **kw)
        return self._inner.say((p if hasattr(p, "pause") else self._said(p) for p in text), *a, **kw)


class Bus:
    """The HUD's bus for the same: what was said as it was said, and his lines in that language."""

    def __init__(self, inner, tongue: Interpreter | None, said: str):
        self.__dict__.update(_inner=inner, _tongue=tongue, _said=said)

    def __getattr__(self, name):
        return getattr(self._inner, name)

    def __setattr__(self, name, value):
        setattr(self._inner, name, value)

    def publish(self, event, **data):
        if event == "heard":
            data["text"] = self._said
        elif self._tongue is None:  # asked in another language, answered in English
            pass
        elif event == "reply":
            data["text"] = self._tongue.line(data["text"])
        elif event in ("state", "partial") and data.get("text"):  # it is on its way to be said, so it has been done already
            data["text"] = self._tongue.as_said(data["text"])
        self._inner.publish(event, **data)
