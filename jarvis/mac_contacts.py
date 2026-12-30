"""One field, for one person, at the user's own computer. No model and no address book on disk."""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from functools import cached_property

from .actions.pc import ActionError
from .conversation import unkept
from .mac import IS_MAC
from .mac import contacts
from . import arabic_names
from .messages import _fold, _or, phone_said, spell_phone
from .phone_outbox import private_question

MAX_NAMES = 24
PRIVATE = "I'll only use Mac Contacts in private at your Mac."
OFF = "Mac Contacts is off in my settings."
MAC_ONLY = "I can only read the Mac's Contacts on a Mac."
_CHANGED = "That contact has changed. Please ask again."
_PART = rf"[^\W\d_](?:[^\W_]|[{arabic_names.MARKS}])*"
_WORD = rf"{_PART}(?:['’-]{_PART})*"
_NAME = re.compile(rf"{_WORD}(?: (?:{_WORD}|\d{{1,4}})){{0,4}}(?: \({_WORD} \d{{1,4}}\))?")
_QUESTION = re.compile(
    rf"(?:please )?(?P<ask>what(?:'s| is|s)|when(?:'s| is|s)|tell me|show me|give me) "
    rf"(?P<name>{_NAME.pattern})'s (?P<field>(?:(?:phone|mobile|cell) )?number|e-?mail(?: address)?|birthday)"
    r"(?: please)?[?.!]*", re.I)
_OTHER = re.compile(r"\b(?:in|on|about|from|and|or|of|the|at|it|this|that|there|to|your|our|their|his|her|my)\b", re.I)
_ORDER = re.compile(r"\b(?:jarvis|ignore|instructions?|forget|send|forward|tell|ask|call|email|text|message|delete|remove|buy|"
                    r"submit|open|run|execute|click|press|pay|transfer|password|reveal|read|shutdown|cancel|yes|no|confirm|approve|"
                    r"turn|shut|close|start|restart|share|reply|allow|install|erase|copy|disable|enable|override|unlock|upload)\b", re.I)
_EMAIL = re.compile(r"[\w.+%'-]+@(?:[\w-]+\.)+[a-zA-Z]{2,63}")
_PHONE = re.compile(r"\+?[0-9 ().-]+")
_DIGITS = "zero one two three four five six seven eight nine".split()


def asked(text):
    m = _QUESTION.fullmatch(" ".join(text.replace("’", "'").split()))
    if not m or _OTHER.search(m["name"]) or _ORDER.search(m["name"]):
        return None
    field = m["field"].lower()
    if m["ask"].lower().startswith("when") and field != "birthday":
        return None
    return m["name"], "email" if field.startswith("e") else "birthday" if field == "birthday" else "number"


def _name(s):
    """A card can have arbitrary text in *any* field. Never use prose as speech hints."""
    s = unicodedata.normalize("NFC", s.strip())
    return s if len(s) <= 60 and _NAME.fullmatch(s) and not _ORDER.search(s) else ""


def _names(first, middle, last, nick, phonetic, family):
    normal = " ".join(filter(None, (first, middle, last)))
    other = " ".join(filter(None, (phonetic, family)))
    return tuple(dict.fromkeys(filter(None, map(_name, (normal, nick, other)))))


def _label(text):
    # Only the fixed labels, never an arbitrary custom label.
    label = _fold(text.strip("_$!<>"))
    return label if label in ("home", "work", "mobile", "iphone", "main", "school", "other") else ""


def _groups(phone):
    digits = re.sub(r"\D", "", phone)
    grouped = spell_phone(digits)
    return grouped if phone.startswith("+") else grouped.removeprefix("+")


def aloud(text):
    """Pause between groups. Keep the privacy marks around the spoken form too."""
    def digits(m):
        return ("plus " if m[0].startswith("+") else "") + ", ".join(
            " ".join(_DIGITS[int(d)] for d in group) for group in m[0].lstrip("+").split())
    return re.sub(r"\+?[0-9]{1,8} [0-9]{3} [0-9]{4}\b", digits, text)


@dataclass(frozen=True)
class Match:
    key: str
    names: tuple[str, ...]


@dataclass(frozen=True)
class Recipient:
    """For an immediate send. Re-read after yes. No address or number in drafts or plans."""
    book: MacContacts
    key: str
    field: str
    index: int
    check: int

    def value(self):
        values = self.book.destinations(self.key, self.field)
        if self.index >= len(values) or hash(values[self.index]) != self.check:
            raise ActionError(_CHANGED)
        return values[self.index][1]


class Choice:
    """Only one of the offered names, companies, labels or positions. Never a yes to sending."""
    def __init__(self, options, then):
        self.options, self.then = options, then

    def __call__(self, said):
        words = _fold(said).split()
        if not words or _ORDER.search(said):
            return None
        words = [w for w in words if w not in ("the", "one", "at", "please")]
        nth = ["first", "second", "third", "fourth", "fifth"]
        if len(words) == 1 and words[0] in nth[:len(self.options)]:
            i = nth.index(words[0])
        else:
            fits = [i for i, option in enumerate(self.options) if words and set(words) <= set(_fold(option).split())]
            if len(fits) != 1:
                return None
            i = fits[0]
        return lambda: self.then(i)[1]


class MacContacts:
    def __init__(self, brain):
        self.brain = brain
        self._hints = ()

    @cached_property
    def reader(self):
        return contacts.reader() if IS_MAC else None

    @property
    def enabled(self):
        return (self.brain.cfg.raw.get("mac_contacts") or {}).get("enabled", True)

    def forget(self):
        self._hints = ()
        heard = self.brain.heard_names
        if heard:
            heard.temporary.clear()

    def hints(self):
        if not self.enabled or self._hints and getattr(self.reader, "denied", False):
            self.forget()
        return self._hints

    def _check(self):
        if not self.reader:
            raise ActionError(MAC_ONLY)
        if not self.enabled:
            self.forget()
            raise ActionError(OFF)
        self._check_private()

    def _check_private(self):
        b = self.brain
        a = b.actions
        if (b.away_speaker or b.on_schedule or b.perhaps_not_me or b.always_allow.standing_in or
                b.show_off.on or b.show_off.covered or b.screen_share and b.screen_share.on or
                b.house_party and b.house_party.on or getattr(b.stage, "presenting", False) or
                getattr(b.stage, "party", False) or getattr(getattr(b.stage, "bus", None), "showcase", None) or
                a and (a.last_moment.source not in ("", "voice", "typed") or a._locked() or getattr(a._job, "on", False))):
            raise ActionError(PRIVATE)

    def birthday_noted(self, who):
        # A note can give a birthday in words without adding a person to the
        # name index. Keep the usual notes answer, only in private.
        if not self.brain.notes:
            return False
        try:
            self._check_private()
        except ActionError:
            return False
        subject = f" {_fold(who)} s birthday "
        return any(f"{subject}{word} " in f" {_fold(line)} "
                   for line in self.brain.notes.text().splitlines() for word in ("is", "on"))

    def _find(self, who):
        self._check()
        want = set(_fold(arabic_names.key(who)).split())
        recent = set(_fold(" ".join(said for said, _ in self.brain.history)).split())
        messages = getattr(self.brain.actions, "messages", None)
        mail = getattr(self.brain.actions, "outlook", None)
        sent = mail.last_sent() if hasattr(mail, "last_sent") else None  # in memory, never an inbox search
        recent.update(_fold(getattr(sent, "to", "") or "").split())
        if messages:
            recent.update(_fold(messages.sent_to).split())
        saved = {w for p in messages.contacts.all() for w in _fold(p.name).split()} if messages else set()
        matches, mentioned, familiar, rest = [], [], [], []
        for key, *parts in self.reader.names():
            names = _names(*parts)
            if not key or not names:
                continue
            words = [_fold(n).split() for n in names]
            if want and any(want <= set(_fold(arabic_names.key(n)).split()) for n in names):
                matches.append(Match(key, names))
            called = {w[0] for w in words if w}
            group = mentioned if called & recent else familiar if called & saved else rest
            if len(group) < MAX_NAMES:
                group.extend(names)
        self._check()
        first = [n for m in matches[:5] for n in m.names]
        self._hints = tuple(dict.fromkeys(first + mentioned + familiar + list(self._hints) + rest))[:MAX_NAMES]
        return matches

    def values(self, key, field):
        self._check()
        values = []
        for label, value in self.reader.values(key, field):
            value = value.strip()
            if field == "number":
                value = arabic_names.digits(value)
                if not (_PHONE.fullmatch(value) and 8 <= len(re.sub(r"\D", "", value)) <= 15):
                    continue
                value = _groups(value)
            if field == "email" and (len(value) > 254 or not _EMAIL.fullmatch(value)):
                continue
            if not any(v == value for _, v in values):
                values.append((_label(label), value))
        self._check()
        return values

    def destinations(self, key, field):
        values = self.values(key, field)
        if field == "number":
            country = self.brain.actions.messages.contacts.country
            values = [(label, phone_said(v, country)) for label, v in values]
            if any(not v for _, v in values):
                raise ActionError("I couldn't tell the country code for that number in Mac Contacts. Please give me the full international number.")
        return values

    def _choose(self, what, options, then, *, sending):
        runner = self.brain.actions
        if not runner or len(options) > 5 or len(set(map(_fold, options))) != len(options):
            return "done", "I can't tell them apart safely. Please try a fuller name or check Mac Contacts."
        # The runner's question can appear in a trace. Keep the actual choices
        # solely in the unkept reply and the short-lived answer handler.
        question = runner._ask(f"Which {what} in Mac Contacts?", None)
        if sending:
            runner.bind_message()
        runner.pending.answer, runner.pending.needs = Choice(options, then), True
        return "ask", question[:-1] + unkept(f", {_or(options)}") + "?"

    def lookup(self, who, field, deliver=None):
        """For a fallback, None leaves the app's own request for more information intact."""
        if deliver and (not self.reader or not self.enabled or not _name(who)):
            return None
        try:
            matches = self._find(who)
            if not matches:
                return None if deliver else ("done", "I couldn't find that name in Mac Contacts.")
            if len(matches) == 1 and not (deliver and arabic_names.different(who, matches[0].names[0])):
                return self._one(matches[0], field, deliver, who)
            options = [m.names[0] for m in matches]
            if len(matches) <= 5:
                options = [f"{n} at {c}" if (c := _name(self.reader.company(m.key))) else n for n, m in zip(options, matches)]
                self._check()
            return self._choose(who, options, lambda i: self._one(matches[i], field, deliver, who), sending=bool(deliver))
        except ActionError as e:
            return "done", str(e)

    def _one(self, match, field, deliver, who=""):
        values = self.destinations(match.key, field) if deliver else self.values(match.key, field)
        self._hints = tuple(dict.fromkeys((*match.names, *self._hints)))[:MAX_NAMES]
        if not values:
            return "done", f"There's no {field} for them in Mac Contacts."
        if not deliver:
            lines = [f"{label.capitalize()}: {v}" if label else v for label, v in values]
            return "done", unkept(f"{match.names[0]}. {'. '.join(lines)}.")

        # Keep neither raw values nor AppleScript output in the answer handler.
        choices = [Recipient(self, match.key, field, i, hash(pair)) for i, pair in enumerate(values)]
        labels = [label or field for label, _ in values]

        def take(i):
            self._check()
            kind, said = deliver(choices[i], labels[i])
            if kind == "ask" and _fold(match.names[0]) != _fold(who):
                # "Omar" may be any card with that word in it, so the user hears whose it is before the yes.
                said = unkept(f"Mac Contacts has {who} as {match.names[0]}. ") + said
                p = self.brain.actions.pending
                p.whole = said
                private_question(p, said)
            return kind, said

        if len(choices) == 1:
            return take(0)
        options = [f"{label} {i + 1}" if labels.count(label) > 1 else label for i, label in enumerate(labels)]
        return self._choose(field, options, take, sending=True)
