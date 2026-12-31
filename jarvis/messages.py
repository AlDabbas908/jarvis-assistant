"""Messages to people, by voice: "message Abbas on WhatsApp that padel is at six", and the same for Discord and Apple Messages.

- WhatsApp: Jarvis finds them by name in WhatsApp's own chats and contacts, reads back who it's for and what it says, and sends it after a yes (whatsapp.py).
- Discord doesn't allow programs to send from a personal account, so he opens the chat, types the message
  in its box and reads it back; the user presses Enter (actions/discord.py).

A name that fits two people is asked about once, never guessed (right_name.py). Who that was in each app is kept in contacts.md on
this PC, which is never put in a prompt. Jarvis adds to it as he goes, and the user can edit it.
"""
from __future__ import annotations

import re
import time
import unicodedata
from dataclasses import dataclass, replace
from datetime import datetime
from pathlib import Path

from . import arabic_names, file_io, slow_internet, unreadable
from .halfway import changed_mind
from .request_words import after_preface
from .actions.discord import Discord
from .actions.pc import ActionError, NotSent, WhichOne
from .actions.runner import Action, confirm_reply, normalize, plain, says_send
from .commands import ANOTHER_STEP, ONE_MORE
from .conversation import hidden, unkept
from .conversation import shown as shown_text
from .last_moment import Leaving
from .mac import IS_MAC
from .mac.messages import MacMessages, NO_MAC
from .secrets_out import without_secrets
from .later import say, time_of, timed
from .notes import TITLES, _letters
from .right_name import RightNames, check_names, exactly, named_instead, other_said, taught, taught_way, the_other
from .own_chrome import ChromeError
from .second_look import Going
from .whatsapp import HalfWritten, NotLinked, NotThere, WhatsApp

SAME_AGAIN = 600    # seconds in which the very same words to the same person are said to have gone already
LINK_SECONDS = 600  # how long a message waits while WhatsApp is being linked to his Chrome
MEANS = "means"  # the `target` of "when I say Omar, I mean Omar Haddad", which only the words themselves lead to
APPS = {"imessage": "Messages", "whatsapp": "WhatsApp", "discord": "Discord"}

@dataclass
class _Meaning(Action):
    """Only the local parser can issue one. A planned message has no authority to change a choice."""
    way: str = ""


# ---------- understanding ----------
_APP = r"(?P<app>what'?s ?app|what'?s up|whats ?up|discord|this ?cord|disc ?cord|i ?messages?|apple messages|messages)"
_ON = rf"(?:on|in|over|via|through|using|by) (?:my )?{_APP}"
_WHO = rf"(?P<who>[\w][\w{arabic_names.MARKS}() .'-]{{0,40}}?)"
_THAT = r"(?:[,:]? ?(?:that|saying(?: that)?|to say(?: that)?|and say(?: that)?|with the message)\b[,:]?|[,:])"
_NOTE = r"(?:an? |another )?(?:quick |new |short )?(?:message|text|dm|note|msg)"
_VERB = r"(?:message|text|dm|msg|ping)"
_FORMS = [re.compile(p + r" (?P<text>.+)", re.I | re.S) for p in (
    rf"{_VERB} {_WHO} {_ON} ?{_THAT}",
    rf"(?:send|write|drop) {_NOTE} to {_WHO} {_ON} ?{_THAT}",
    rf"(?:send|write|drop) {_WHO} {_NOTE} {_ON} ?{_THAT}",
    rf"(?:send|write|drop) (?:an? |another )?{_APP}(?: message| text| dm)? to {_WHO} ?{_THAT}",
    rf"(?:send|write|drop) {_WHO} (?:an? |another )?{_APP}(?: message| text| dm)? ?{_THAT}",
    rf"tell {_WHO} {_ON}(?: ?{_THAT})?",
    rf"(?P<app>what'?sapp|discord) {_WHO} ?{_THAT}",
)]
_LATE = [re.compile(p, re.I | re.S) for p in (  # the app said last: "text Abbas that padel is at six on WhatsApp"
    rf"{_VERB} {_WHO} ?{_THAT} (?P<text>.+) {_ON}",
    rf"tell {_WHO} (?:that )(?P<text>.+) {_ON}",
)]
_ABOUT = re.compile(rf"(?:{_VERB}|tell|ask|send|write|drop|let|say|reply|remind)\b.*\b{_ON}\b|(?:send|write|drop)\b.*\b{_APP} (?:message|text|dm|saying|that|to)\b|"
                    rf"(?:whatsapp|discord) (?!website|app\b|settings)(?:my )?[\w' -]{{2,40}} (?:that|saying|and|to|about)\b".replace("?P<app>", "?:"), re.I | re.S)
# Who that is depends on the conversation, so the model works it out.
_VAGUE = re.compile(r"\b(him|her|them|he|she|they|it|someone|everyone|everybody|both|and|group|chat|channel|server|back|the|messages?|texts?)\b", re.I)
# "That he should bring the ball": to be said to him as "you should", which takes the model.
_REWORD = re.compile(r"\b(he|he's|he'll|he'd|she|she's|she'll|she'd|him|her|his|hers|they|they're|they'll|them|their)\b", re.I)
_ANOTHER_PERSON = re.compile(r"\band (?:my )?(?!(?:say|i|we|it|he|she|they|you|so|not|is|was|hope|think|know|now)\b)[\w']+ (?:that|to say|saying)\b", re.I)  # "tell Adam I'm late and mum that I'm fine"
_ASKS = re.compile(r"(?:are|is|do|does|did|can|could|will|would|shall|should|have|has|what|when|where|who|why|how|which)\b", re.I)


_TEXTS = re.compile(r"(?:any (?:new |unread )?|(?:read|check)(?: me)? (?:my )?(?:new |unread )?|do i have (?:any )?(?:new |unread )?)(?:texts|text messages|i ?messages)", re.I)
_TEXT = re.compile(rf"(?:text|i ?message|send a text to) (?:my )?{_WHO}(?: (?:on|via|using) (?:apple |i ?)?messages?)?(?: ?{_THAT} (?P<body>.+))?", re.I | re.S)


def apple_request(text: str) -> Action | None:
    """Explicit one-person texts. Leave 'message', 'text back' and named apps alone."""
    said = plain(after_preface(text))
    # "Any texts?" already starts the general chat and WhatsApp follow-up.
    if _TEXTS.fullmatch(said) and said.lower() != "any texts":
        return Action("mac_texts")
    if re.search(r"\b(?:what'?s ?app|discord|this cord|disc cord)\b", said, re.I) or ONE_MORE.search(said) or _ANOTHER_PERSON.search(said):
        return None
    m = _TEXT.fullmatch(said)
    if not m or changed_mind(text):
        return None
    who = m["who"].strip()
    if _VAGUE.search(who) or len(who.split()) > 3 or re.search(r"\b(?:at|on|in|to|from|with|via|or|not|instead|saying|that|tomorrow|later|me|size|bigger|smaller)\b", who, re.I):
        return None
    if not m["body"] and re.search(r"\b(?:about|file|field|format|box|color|colour|style|editor|area|input|"
                                   r"haha|i|we|you|they|he|she|is|are|can|will|please)\b", who, re.I):
        return None  # "text Luma I'm late" doesn't name someone called "Luma I'm late"
    words = (m["body"][0].upper() + m["body"][1:]).strip() if m["body"] else ""
    if words and text.rstrip().endswith("?") and _ASKS.match(words):
        words += "?"
    return Action("message", "imessage", text=words, to=who)


def mac_request(text: str) -> str:
    """Only the original request travels. The Mac resolves contacts and owns the draft."""
    from .later import split_when

    if not re.search(r"\b(?:texts?|i ?messages?|messages)\b", text, re.I):
        return ""
    # A device named after "that" or "saying" is part of the message itself.
    separator = re.search(_THAT + " ", text, re.I)
    end = separator.start() if separator else len(text)
    request = re.sub(r" (?:on|using|through) (?:my |the )?mac(?:book)?[?.!]*$", "", text[:end], flags=re.I) + text[end:]
    rest, _ = split_when(request, datetime.now()) or (request, None)
    action = understand(rest)
    return request if action and (action.tool == "mac_texts" or action.target == "imessage") else ""


def app_named(said: str) -> str:
    """ "whatsapp", "discord", "imessage" or "" for however it was said or heard."""
    s = re.sub(r"[^a-z]", "", said.lower())
    if s in ("imessage", "imessages", "applemessages", "messages"):
        return "imessage"
    return "whatsapp" if s.startswith(("whatsa", "whatsu")) else "discord" if s.endswith("cord") else ""


def about_message(text: str) -> bool:
    """Requests for the messaging planner, including incoming attachments."""
    said = plain(after_preface(text))
    if _ABOUT.match(said) or apple_request(text):
        return True
    # A restart can change the recipient or the words. Keep the whole turn
    # for the planner without letting the Mac draft the first half.
    if (m := _TEXT.fullmatch(said)) and m["body"] and changed_mind(text):
        return True
    return bool(re.fullmatch(r"(?:get|download|fetch|save) (?:me )?(?:the |my )?[\w'-]+(?: [\w'-]+){0,5} "
                             r"(?:from [\w'’ -]+ chat|[\w'’ -]+ sent(?: me)?) (?:on|over|via) what'?s ?app", said, re.I))


def understand(text: str) -> Action | None:
    """The message, when it was given word for word and needs no model to write it."""
    said = plain(text)
    if ONE_MORE.search(said) or _ANOTHER_PERSON.search(said):
        return None
    if apple := apple_request(text):
        return apple
    m = next(filter(None, (rx.fullmatch(said) for rx in (*_LATE, *_FORMS))), None)
    if not m or _VAGUE.search(the_other(m["who"]) or m["who"]) or _REWORD.search(m["text"]):
        return None
    words = _worded(m["text"], text)
    if not words or _ABOUT.match(words):
        return None
    return Action("message", app_named(m["app"]), text=words, to=re.sub(r"^my ", "", m["who"].strip(), flags=re.I))


def _worded(words: str, text: str) -> str:
    """The message as it would be written, or "" if it's only said what it is about. text: the whole request."""
    words = words.strip(" ,:\"'")
    if not words or re.match(r"(if|whether|about|to)\b", words, re.I):
        return ""
    return words[0].upper() + words[1:] + ("?" if text.rstrip().endswith("?") and _ASKS.match(words) else "")


# A reply to the WhatsApp he was just told about.
_V = r"(?:reply|respond|write back|text back|message back|answer)"
_REPLY = [re.compile(p + rf"(?: {_ON.replace('?P<app>', '?:')})?", re.I | re.S) for p in (
    rf"{_V}(?: back)? to {_WHO} ?{_THAT} ?(?P<text>.+?)",
    rf"(?:{_V}(?: back)?(?: to)?|tell|text|message) (?:him|her|them)(?: back)?(?: ?{_THAT})? ?(?P<text>.+?)",
    rf"{_V}(?: back)? ?{_THAT} ?(?P<text>.+?)",
    r"(?:reply|respond|write back|text back)(?: back)? (?!to\b)(?P<text>.+?)",
)]
_BARE = re.compile(rf"(?:(?:i want to|i'd like to|let me|i'll|i will|can i|yes,?|yeah,?) )?(?:send an? )?{_V}(?: back)?(?:(?: to)? (?:him|her|them|it|that|this|(?:the|that) (?:message|text)))?(?: {_ON.replace('?P<app>', '?:')})?", re.I)
_SAYING = re.compile(rf"(?:(?:just |please )*(?:say|{_V}|tell (?:him|her|them)|text (?:him|her|them))(?: that| back)?)[,:]? (?=.)", re.I)


_DIGITS = {w: str(i) for i, w in enumerate("zero one two three four five six seven eight nine".split())} | {"oh": "0", "o": "0"}
_BESIDE = set("it's its is his her their number the a on whatsapp my and sir jarvis yes sure okay ok um uh so mobile phone cell plus try no".split())


# National lengths of fixed and mobile numbers (libphonenumber, PhoneNumberMetadata.xml).
# Only needed for a bare number starting with the user's own calling code.
_LENGTHS = {code: sizes for sizes, codes in (
    ((5,), "247 500 682"), ((6,), "298 299 672 681 687"),
    ((7,), "238 239 246 248 269 291 297 501 592 673 674 679 680 691 692 960"),
    ((8,), "45 47 65 216 222 223 226 227 228 232 235 236 253 257 266 268 350 356 357 370 371 373 374 382 386 389 502 503 504 505 506 509 591 598 689 852 853 965 968 973 974 993"),
    ((9,), "33 34 41 56 61 93 94 211 212 218 221 233 237 240 242 244 245 249 251 255 256 260 261 262 263 351 375 380 420 590 594 596 966 992 994 995 996 998"),
    ((10,), "1 7 30 52 58 90 91 225 229 234"), ((7, 8), "230 241 267 372 507 599 670 675 961 975"),
    ((8, 9), "32 36 51 66 213 224 250 258 264 355 377 385 387 593 855 886 962 963 970 971"),
    ((9, 10), "44 81 84 92 881"), ((10, 11), "54 55"), ((7, 9), "48 220 265 354 423"), ((8, 10), "57 378 850 977"),
    ((7, 8, 9), "46 231 254 595 967"), ((8, 9, 10), "20 60 64 856 964 976"), ((6, 9), "40 376 508"), ((5, 7), "676 677 678"),
    (range(6, 11), "95 880"), (range(6, 10), "252 359"), (range(7, 11), "243 353"), (range(7, 13), "62 381"),
    (range(4, 14), "43"), (range(5, 11), "358"), (range(7, 12), "86"), ((6, 7, 8, 10), "53"), (range(5, 16), "49"),
    ((8, 9, 11, 12), "972"), ((6, 7, 10), "98"), (range(6, 13), "39"), ((5, 8), "686"), ((5, 6, 8, 9, 10), "82"),
    (range(4, 12), "352"), ((9, 11), "31"), ((4, 7), "683"), ((6, 8, 9, 10), "63"), ((4, 5), "290"), ((6, 7, 9), "421"),
    ((6, 7), "597"), (range(4, 8), "690"), ((5, 6, 7), "688"), ((5, 6, 7, 10), "685"), (range(8, 13), "383"),
    (range(5, 10), "27"), ((9, 12), "870"), ((7, 8, 9, 10, 12), "882"),
) for code in codes.split()}


def _numbers(text: str, country: str) -> tuple[str, ...]:
    """If both readings fit, the local one comes first."""
    text = arabic_names.digits(text)
    if arabic_names.arabic(text):
        return ()  # a name followed by digits is not itself a phone number
    out, times, plus = "", 1, bool(re.search(r"\+|\bplus\b", text, re.I))
    for w in re.findall(r"\d+|[a-z']+", re.sub(r"(?<=\d)[ ().-]+(?=\d)", " ", text.lower().replace("’", "'"))):
        if w in ("double", "triple"):
            times = 2 if w == "double" else 3
            continue
        d = w if w.isdigit() else _DIGITS.get(w)
        if d is None:
            if w in _BESIDE:
                continue
            return ()
        out, times = out + d[0] * (times - 1) + d, 1
    if out.startswith("00"):
        out, plus = out[2:], True
    if not plus and out.startswith("0"):
        if not country:
            return ()
        out = country + out[1:]
    elif not plus and country:
        if out.startswith(country):
            lengths = _LENGTHS.get(country, range(6, 16))
            return tuple(n for n in (country + out, out) if len(n) <= 15 and len(n) - len(country) in lengths)
        out = country + out
    return (out,) if 9 <= len(out) <= 15 else ()


def phone_said(text: str, country: str = "") -> str | None:
    """Only a number we can read one way."""
    numbers = _numbers(text, country)
    return numbers[0] if len(numbers) == 1 else None


def _choices(numbers):
    return [(f"+{numbers[0]}", "local"), (f"+{numbers[1]}", "international")]


def spell_phone(phone: str, country: str = "") -> str:
    """As people here write it: 079 123 4567."""
    n = "0" + phone[len(country):] if country and phone.startswith(country) else "+" + phone
    return f"{n[:-7]} {n[-7:-4]} {n[-4:]}"


# ---------- people ----------
@dataclass(frozen=True)
class Person:
    name: str
    phone: str = ""
    discord: str = ""
    whatsapp: str = ""  # their name just as WhatsApp shows it
    unclear: str = ""  # bare digits that could include the country code or not
    chat_id: str = ""  # WhatsApp row key when available, also for a scheduled send


@dataclass(frozen=True)
class Recipient:
    person: Person
    requested: str  # the name as first asked, which can be shorter than the one on WhatsApp
    new: bool       # read back the number too
    near: str       # keep any warning about a near match
    choice: tuple[str, list[Person], int, bool] | None = None  # name, options, index, still to learn


def _words(name: str) -> list[str]:
    name = unicodedata.normalize("NFKD", name)  # "𝓐𝓫𝓫𝓪𝓼" and "Zoë", as people write themselves on Discord
    # Keep every part of a mixed name. Dropping Arabic could turn e.g. two classmates into just "Lab".
    return [w for w in (re.sub(r"[^a-z\d\u0621-\u064a\u066e-\u06d3]", "", p.lower())
                        for p in re.split(r"[\s-]+", name)) if w and w not in TITLES]


def _lookup(name: str) -> list[str]:
    """For discovery only. Keep _fold, saved identities and checks before delivery literal."""
    return _words(re.sub(r"[()\[\]،,]", " ", arabic_names.key(name)))


def _spoken(name: str) -> list[str]:
    """The name as typed in a search: "Mr Abbas Hourani" without the Mr."""
    return [p for p in name.split() if _words(p)] or name.split()


def _fold(name: str) -> str:
    return " ".join(re.sub(r"[^\w ]+", " ", unicodedata.normalize("NFKC", name)).lower().split())


def same_contact(shown: str, asked: str) -> bool:
    """A chat identity check must never accept a spelling suggested by search."""
    if arabic_names.arabic(shown + asked):
        return bool(asked.strip()) and asked.casefold() == shown.casefold()
    want = _words(asked)
    return set(want) <= set(_words(shown)) if want else bool(_fold(asked)) and _fold(asked) in _fold(shown)


def called_just(found: list[dict], name: str) -> list[dict]:
    """The chats called `name` and nothing more, or all of them. An accent or a sign in the name as it is shown is no other name."""
    return [r for r in found if _fold(r["name"]) == _fold(name)] or [r for r in found if _words(name) and _words(r["name"]) == _words(name)] or found


def named(shown: str, asked: str) -> bool:
    """Whether someone WhatsApp shows as `shown` fits the name asked for. Names in Arabic letters are compared whole."""
    want = _lookup(asked)
    return set(want) <= set(_lookup(shown)) if want else bool(_fold(asked)) and _fold(asked) in _fold(shown)


START = """<!-- Who Jarvis can message. One person a line; any part can be left out:
- Sam Smith: +962 79 123 4567, whatsapp "Sam S", discord samsmith
This file stays on this PC: it is never committed, and never sent to ChatGPT or Claude. -->

"""


_SHOWN = re.compile(r'\bwhatsapp[ :]+"((?:[^"\\]|\\.)*)"', re.I)


class Contacts:
    """contacts.md, plus the names in the user's notes, so two people of one name are noticed."""

    def __init__(self, path: Path, notes=None, country: str = ""):
        self.path, self.notes, self.country = Path(path), notes, country

    def all(self, *, one_number=False) -> list[Person]:
        try:
            text = re.sub(r"<!--.*?-->", "", unreadable.plain(self.path), flags=re.S)
        except (OSError, UnicodeDecodeError):
            text = ""
        out = []
        for line in text.splitlines():
            m = re.match(r"\s*[-*]\s+([^:]+?)\s*:\s*(.*)", line)
            if m:
                shown = _SHOWN.search(m[2])
                rest = _SHOWN.sub("", m[2])
                user = re.search(r"\bdiscord[ :]+@?([^\s,]+)", rest, re.I)
                numbers = list(re.finditer(r"\+?\d[\d ().-]{6,}", re.sub(r"\bdiscord[ :]+\S+", "", rest, flags=re.I)))
                number = numbers[0] if numbers and (not one_number or len(numbers) == 1) else None
                person = Person(m[1].strip(), "", user[1] if user else "",
                                re.sub(r"\\(.)", r"\1", shown[1]) if shown else "")
                out.append(self._with_number(person, number[0]) if number else person)
        return out

    def _with_number(self, person: Person, text: str) -> Person:
        numbers = _numbers(text, self.country)
        if len(numbers) == 2:
            return replace(person, unclear=numbers[1])
        return replace(person, phone=numbers[0]) if numbers else person

    def find(self, name: str, *, all_matches: bool = False) -> list[Person]:
        """Everyone the name fits. Someone called exactly that comes before anyone it is only part of."""
        want = _lookup(name)
        if not want:
            return []
        known = self.all()

        def saved(n):
            return any(n.casefold() == p.name.casefold() if arabic_names.arabic(n + p.name)
                       else _words(n) == _words(p.name) for p in known)

        people = known + [self._with_number(Person(n), self._noted(n)) for n in (self.notes.names() if self.notes else []) if not saved(n)]
        exact = [p for p in people if p.name.casefold() == name.casefold()]
        return (exact if not all_matches else []) or [p for p in people if set(want) <= set(_lookup(p.name))]

    def apple(self, name: str) -> list[Person]:
        """Keep digits, titles, accents and non-Latin names. A short exact match
        must not hide another person with that first name."""
        want = _fold(arabic_names.key(name)).split()
        people = self.all(one_number=True)
        known = {_fold(p.name) for p in people}
        if self.notes:
            # A number mentioned in prose could belong to somebody else.
            people += [Person(n) for n in self.notes.names() if _fold(n) not in known]
        return [p for p in people if want and all(w in _fold(arabic_names.key(p.name)).split() for w in want)]

    def _noted(self, name: str) -> str:
        """The number in the notes, after "remember that Abbas's number is 079 ..."."""
        for line in self.notes.text().splitlines():
            m = re.search(r"\b(?:number|phone|mobile|whatsapp)\b\D{0,20}(\+?\d[\d ().-]{6,})", line, re.I)
            whose = re.search(r"(\w+)['’]s (?:\w+ ){0,2}$", line[:m.start()]) if m else None  # "Sara - mum's number is ..." is not Sara's
            if whose and whose[1].lower() not in ("it", "that", "here") and not set(_words(whose[1])) & set(_words(name)):
                continue
            if m and arabic_names.arabic(name):
                # Never borrow a number from a different spelling or a longer name.
                if not re.fullmatch(rf"\s*[-*]\s+{re.escape(name)}(?:['’]s|[ :–—-])*\s*", line[:m.start()], re.I):
                    continue
            if m and set(_words(name)) <= set(_words(line[:m.start()])):
                return m[1]
        return ""

    def save(self, person: Person):
        """Add them, or bring their line up to date."""
        check_names(ids(person))
        same = [p for p in self.all() if _fold(p.name) == _fold(person.name)]
        if len(same) > 1:
            return  # the name alone can't tell which line to replace
        old = same[0] if same else None
        if old and old.phone and person.phone and old.phone != person.phone:
            return  # e.g. a scheduled send to the number before it changed
        if old:
            person = Person(old.name, person.phone or old.phone, person.discord or old.discord, person.whatsapp or old.whatsapp, "" if person.phone else old.unclear)
            if person == old:
                return
        parts = [f"+{person.phone}" if person.phone else person.unclear,
                 'whatsapp "' + re.sub(r'(["\\])', r"\\\1", person.whatsapp) + '"' if person.whatsapp else "", f"discord {person.discord}" if person.discord else ""]
        line = f"- {person.name}: {', '.join(p for p in parts if p)}"
        text = unreadable.plain(self.path) if self.path.exists() else START
        head, end = (text[:text.rfind("-->") + 3], text[text.rfind("-->") + 3:]) if "-->" in text else ("", text)
        if old:
            end = re.sub(rf"(?m)^\s*[-*]\s+{re.escape(old.name)}\s*:.*$", lambda _: line, end, count=1)
        else:
            end = f"{end.rstrip()}\n{line}\n" if end.strip() else f"\n\n{line}\n"
        self.path.parent.mkdir(parents=True, exist_ok=True)
        file_io.write(self.path, head + end, replace=True)


class Several(str):
    """Messages to one person that were asked for together: read back in one question, and one yes sends each once.
    left: those that haven't gone. It is one list for as long as they are talked about, so that whatever comes in between
    (linking WhatsApp, a new name, "carry on"), none that went is there to be sent again."""
    left: list[str]

    def __new__(cls, texts: list[str]):
        made = super().__new__(cls, "\n\n".join(texts))
        made.left = list(texts)
        return made


def each_of(text: str) -> list[str]:
    """The messages in `text` that are still to go."""
    return text.left if isinstance(text, Several) else [text]


_EDIT = re.compile(
    r"(?:(?:and |then )?(?:add|send|write) (?P<add>a second|another|one more) (?:message|text) (?:saying|that)"
    r"|(?:change|replace) (?:the )?(?:(?P<which>first|second|last) )?(?:message|text|wording) (?:to(?: say)?|with)|make (?:the )?(?:message|text) say)"
    r"[,:]? (?P<words>.+)", re.I)


def _edited(text: str, said: str) -> str | None:
    """Only literal words for the message being read back. Leave rewording and other steps to the planner."""
    # Cleaning the whole turn as a command would turn "wait for me" into "wait".
    said = after_preface(said)
    m = _EDIT.fullmatch(" ".join(said.split()).rstrip(".,! ?")) or _EDIT.fullmatch(plain(said))
    if not m or changed_mind(said) or ONE_MORE.search(m["words"]) or _REWORD.search(m["words"]) or _ABOUT.match(m["words"]):
        return None
    words = _worded(m["words"], said)
    if not words:
        return None
    parts = each_of(text).copy()
    if m["add"]:
        if m["add"].lower() == "a second" and len(parts) != 1:
            return None
        parts.append(words)
    else:
        if not m["which"] and len(parts) != 1:
            return None
        at = _NTH[(m["which"] or "first").lower()]
        if at >= len(parts):
            return None
        parts[at] = words
    return Several(parts) if len(parts) > 1 else parts[0]


_OLD = r"(?:it|that|this|them|the (?:old|other|unsent|half written) (?:one|message|text)|the draft|the old draft)"
_NEW = r"(?:it|mine|yours|my (?:message|one|text)|your (?:message|one)|the new one|the new message)"
_THROW_IT = re.compile(rf"(?:(?:yes|yeah|yep|sure|ok|okay|please|just|go ahead and|you can) )*(?:(?:(?:throw|chuck|toss) {_OLD} (?:away|out)|(?:throw (?:away|out)|delete|discard|bin|scrap|clear|remove|erase|get rid of) {_OLD})"
                       rf"(?: and(?: then)? send {_NEW})?|send (?!it){_NEW})(?: (?:please|now|then|instead|thanks|jarvis|sir))*")
_THE_OLD_ONE = re.compile(r"\bsend (?:that|this|both|them|the (?:old|other|unsent|first) (?:one|message)|the draft)\b")


def _whole(text: str) -> str:
    return "\n\n".join(each_of(text))


# "They're one and the same person", to "I can't find Omar Nasser in your WhatsApp, but there's Omar".
_ALIKE = r"(?:(?:both|all|just|actually|literally|exactly) )*(?:(?:one and )?the same(?: (?:person|guy|girl|man|woman|one|contact))?|same (?:person|guy|girl|man|woman|one|contact)|one person)"
_ONE_PERSON = re.compile(rf"(?:(?:yes|yeah|yep|yup|no|well|but|jarvis|sir) )*(?:(?:(?:they|he|she|it|that|both|those|these|those two|these two)(?:'re|'s| are| is) |(?P<a>.+?) (?:and|is) (?P<b>.+?) (?:are |is )?)?{_ALIKE}"
                         rf"|(?:that|it)(?:'s| is) (?:him|her|the right one)|(?P<c>.+?) is (?P<d>.+))(?: (?:sir|jarvis|man|bro))*(?P<rest> .+)?")


def one_person(said: str, names: tuple[str, str]) -> str | None:
    """What was said after "they're the same person" ("" for nothing), or None if that isn't said of these two names."""
    t = " ".join(re.findall(r"[\w']+", said.lower().replace("’", "'")))
    m = None if said.rstrip().endswith("?") else _ONE_PERSON.fullmatch(t)
    if not m or re.fullmatch(r"(?:(?:yes|yeah|no|well|but) )*(?:both )?(?:the same|one person)", t):
        return None
    for a, b in ((m["a"], m["b"]), (m["c"], m["d"])):
        if a and sorted(map(_words, (a, b))) != sorted(map(_words, names)):
            return None
    rest = (m["rest"] or "").strip()
    return rest if not rest or says_send(rest) else None


_NTH = {"first": 0, "1st": 0, "second": 1, "2nd": 1, "third": 2, "3rd": 2, "fourth": 3, "last": -1}
_POSITION = re.compile(rf"(?:(?:no|sorry|wait|actually|i meant|i mean|use|send|go with|yes|yeah) )*(?:the )?({'|'.join(_NTH)})(?: one)?(?: instead| please)*")


def position(text: str) -> int | None:
    """A whole choice, never 'the first file', 'first or second' or a number in the message itself."""
    m = _POSITION.fullmatch(_fold(text)) if shown_text(text) == text else None
    return _NTH[m[1]] if m else None


def unclear_choice(text: str) -> bool:
    t = _fold(text)
    return t in ("that one", "this one", "it", "the one", "no the other one", "the other one") or \
        bool(re.fullmatch(rf"(?:the )?({'|'.join(_NTH)})(?: one)? or (?:the )?({'|'.join(_NTH)})(?: one)?", t))


_AROUND_A_NAME = set("just only plain simply yes yeah yep no nope i i'm im mean meant want said say it it's its is that that's thats the one called named to for with please thanks thank you jarvis sir".split())


def one_name(text: str, names: list[str]) -> int | None:
    """Which of `names` was said in full and nothing but it, also twice or with "just": "Faris. Just Faris." beside Abu Faris. None: none, or not for sure."""
    said = re.findall(r"[^\W_]+(?:'[^\W_]+)*", unicodedata.normalize("NFKC", text).replace("\u2019", "'").lower())
    for read in (_fold, lambda n: " ".join(_words(n))):  # as it is written, and then without its accents and "Mr"
        full = [read(n).split() for n in names]
        fits = set()
        for i, name in enumerate(full):
            if not name:
                continue
            others = sorted((n for j, n in enumerate(full) if j != i and n and n != name), key=len, reverse=True)
            at, times = 0, 0
            words = said if read is _fold else [w for s in said for w in (_words(s) or [s])]
            while at < len(words):
                if words[at:at + len(name)] == name:
                    at, times = at + len(name), times + 1
                elif words[at] == "not" and (no := next((n for n in others if words[at + 1:at + 1 + len(n)] == n), None)):  # "Faris, not Abu Faris"
                    at += 1 + len(no)
                elif words[at] in _AROUND_A_NAME:
                    at += 1
                else:
                    times = 0
                    break
            if times:
                fits.add(i)
        if fits:
            return fits.pop() if len(fits) == 1 else None
    return None


def pick(text: str, names: list[str]) -> int | None:
    """Which of `names` an answer to "Which one?" means, or None."""
    if (exact := one_name(text, names)) is not None:
        return exact
    said = _words(normalize(text))
    nth = next((n for w, n in _NTH.items() if re.search(rf"\b{w}\b", text.lower())), None)
    if nth is not None and nth < len(names) and len(said) <= 5:
        return nth % len(names)
    has = [set(_words(n)) for n in names]
    fits = [sum(w in h for w in said) for h in has]
    best = max(fits)
    if best and fits.count(best) == 1 and len(said) <= 8:
        return fits.index(best)
    ends = re.findall(r"\d{2,}", re.sub(r"(?<=\d) (?=\d)", "", text))  # "the one ending 567"
    ending = [i for i, n in enumerate(names) if ends and re.sub(r"\D", "", n).endswith(ends[-1])]
    if len(ending) == 1:
        return ending[0]
    just = [i for i, n in enumerate(names) if re.search(r"\b(?:just|only|plain)\b", text, re.I) and _words(n) and set(_words(n)) <= set(said)]  # "just Omar", beside Omar Haddad
    return min(just, key=lambda i: len(_words(names[i]))) if best and len(said) <= 5 and just else None


def pick_person(text: str, names: list[str]) -> int | None:
    """An answer that will be remembered must be a choice in full, never just a word in another request."""
    if shown_text(text) != text:
        return None
    if (one := one_name(text, names)) is not None:
        return one
    if arabic_names.arabic(text):
        exact = [i for i, n in enumerate(names) if n.casefold() == text.strip().casefold()]
        if len(exact) == 1:
            return exact[0]
    said = _fold(normalize(text))
    if m := re.fullmatch(r"(?:the )?(\w+)(?: one)?", said):
        if m[1] in _NTH:
            n = _NTH[m[1]]
            # For longer lists the fourth option is "someone else", not a person.
            return n % len(names) if names and n < len(names) and (len(names) <= 4 or 0 <= n < 3) else None
    if m := re.fullmatch(r"(?:the one )?(?:ending (?:in )?)?(\d[\d ]+)", said):
        return pick(m[1], names)
    if not said or confirm_reply(text) in ("yes", "no"):
        return None
    said = re.sub(r"^(?:to|for) | (?:thanks|thank you|please)$", "", said)
    said = re.sub(r"^the (.+) one$", r"\1", said)
    words = re.sub(r"^(?:i mean |it s |only |plain )?(?:mr |mrs |ms |miss |dr )?", "", said).split()
    fits = [i for i, name in enumerate(names) if set(words) <= set(_fold(name).split())]
    if len(fits) > 1 and re.search(r"\b(?:just|only|plain)\b", text, re.I):
        fits = [i for i in fits if _fold(names[i]).split() == words]
    return fits[0] if len(fits) == 1 else None


def _fits(found: list[tuple[str, str]], want: list[str]) -> list[tuple[str, str]]:
    """The people on Discord a name fits: by the name they show, or failing that by their username."""
    return [p for p in found if all(w in _words(p[0]) for w in want)] or \
        [p for p in found if all(w in _words(p[0]) or _letters(p[1]).startswith(w) for w in want)]


def _or(names: list[str]) -> str:
    return f"{', '.join(names[:-1])} or {names[-1]}"


def ids(p: Person) -> list[str]:
    """All that tells this person from another of the name (right_name.py)."""
    return [x for x in (p.name, p.whatsapp, p.discord, p.phone, p.chat_id) if x]


def apart(people: list[Person]) -> list[str]:
    """What to call each when asking which: the name, with the end of the number or the username where two have the same one."""
    def label(person):
        same = [p for p in people if _fold(p.name) == _fold(person.name)]
        if len(same) > 1:
            if person.phone:
                return f"{person.name}, whose number ends in {_ending(person, same)}"
            if person.discord:
                return f"{person.name}, {person.discord} on Discord"
        return person.name
    return [label(p) for p in people]


def _ending(person: Person, same: list[Person]) -> str:
    for width in range(3, len(person.phone) + 1):
        end = person.phone[-width:]
        if sum(p.phone.endswith(end) for p in same) == 1:
            return end
    return person.phone


# ---------- doing it ----------
# How far a WhatsApp message got. He never sends one again by himself.
_GOT = {
    "read": "Sent to {}, and they've read it.",
    "delivered": "Sent to {}, and it's been delivered.",
    "sent": "Sent to {}. It hasn't reached their phone yet, which is normal if it's off or offline.",
    "waiting": "It's in your chat with {}, but it hasn't left this PC yet. WhatsApp should send it once it's connected, so don't send it again.",
    "failed": "WhatsApp says it couldn't send that to {}. It's in your chat with them, marked as not sent.",
    "": "I pressed send, but I can't find the message in {}'s chat, so I don't know if it went. I haven't tried again. Check WhatsApp first.",
}
# The same for several of them, by the one that got least far.
_ALL_GOT = {
    "waiting": "They're in your chat with {}, but they haven't all left this PC yet. WhatsApp should send them once it's connected, so don't send them again.",
    "sent": "{all} sent to {}. They haven't all reached their phone yet, which is normal if it's off or offline.",
    "delivered": "{all} sent to {}, and they've been delivered.",
    "read": "{all} sent to {}, and they've been read.",
}
# After "scan it, then say done".
_LINKED = re.compile(r"(?:(?:ok|okay|yes|right|alright|jarvis) )*(?:(?:i(?:'ve| have)?|it's|it is|that's|they're|my chats are|the chats are|all|should be|it should be|that should be) )?(?:just )?"
                     r"(?:done|linked|scanned|ready|connected|up|there|showing|loaded)(?: it| that| now| up| the code)?")
# After "What name are they saved under?"
_SAVED = re.compile(r"(?:no )?(?:(?:i think |i have |i saved |i've got )?(?:he's|she's|they're|it's|he is|she is|they are|it is|him|her|them)? ?(?:saved |down |listed )?(?:as|under|called)"
                    r"|(?:try|search(?: for)?|look for)) (?:the name )?(.{2,40})", re.I)


def _fingerprint(text):
    # Guard against sending a message twice, without holding another copy of it.
    from hashlib import sha256

    return int.from_bytes(sha256(str(text).encode("utf-8")).digest()[:8])  # a number, as only words can be said again


class Messages:
    can_wait = True  # what is sent can be set to go later (later.py)

    def __init__(self, runner, contacts: Contacts, whatsapp=None, discord=None, default: str = "whatsapp", imessage=None):
        """runner: the ActionRunner, which holds the question while it waits for a yes."""
        self.runner, self.contacts, self.whatsapp, self.discord = runner, contacts, whatsapp, discord
        self.default, self.imessage = default, imessage
        self.apple_source = lambda: None if runner._locked() else "here"
        self.right: RightNames = getattr(runner, "right_names", None) or RightNames()
        self.chats = None  # reads WhatsApp when asked (chats.py)
        self.sent_to, self.sent_at = "", 0.0  # the last WhatsApp, for "did it arrive?"
        self.bill_draft = lambda name, text: False
        self.protect_bill = lambda person, text: None  # check the balance again when a reminder leaves
        self.asks_first = lambda name, text: False  # whether nobody but the user may say yes to a message to them (group_projects.py)
        self.went = lambda name, text: None         # told of each that has gone, likewise
        self._can_redirect = False
        self._gone: list[tuple[float, Person, str | int, str]] = []  # when, to whom, the words, how far they got
        self._typed: dict[str, str] = {}  # what was typed for each person on Discord, to replace when it's changed

    def together(self, actions: list[Action], tied=()) -> list[Action]:
        """The steps of a plan, with WhatsApps to one person that follow each other as one step (Several)."""
        out: list[Action] = []
        for a in actions:
            if out and self._goes_with(out[-1], a) and not any(x in (id(a), id(out[-1])) for pair in tied for x in map(id, pair)):  # what rests on another step stays as it is
                out[-1] = replace(out[-1], text=Several([t.strip() for t in (*each_of(out[-1].text), a.text)]))
            else:
                out.append(a)
        return out

    def _goes_with(self, a: Action, b: Action) -> bool:
        if not self.whatsapp or any(x.tool != "message" or x.target == MEANS or x.subject.strip() or not x.text.strip() for x in (a, b)) or \
                a.to.strip().lower() != b.to.strip().lower() or app_named(a.target) != app_named(b.target):
            return False
        found = self.contacts.find(b.to)
        told = self.chats.replying_to() if self.chats else ""  # "tell him ..." may be for whoever has just written
        names = [b.to.strip(), *(p.name for p in found), *([told, self.someone(told).name] if told else [])]
        return (app_named(b.target) or self._usual(found)) == "whatsapp" and \
            not any(self.asks_first(name, t) for name in names for t in (*each_of(a.text), b.text))

    def act(self, a: Action) -> tuple[str, str]:
        """Start on a message. Returns the (kind, words) of ActionRunner._do."""
        if a.target == MEANS:
            if not isinstance(a, _Meaning):
                raise ActionError("Tell me yourself which name you mean.")
            return self._means(a.to.strip(), a.text.strip(), a.way)
        who, at = a.to.strip(), self._when(a.subject)
        text = a.text if isinstance(a.text, Several) else timed(a.text.strip(), at)
        if not who:
            raise ActionError("I didn't catch who that's for.")
        if app_named(a.target) == "imessage":
            if not self.imessage:
                return "data", NO_MAC
            return self._apple_to(who, text, at)
        previous = None
        if self.can_wait:  # clips and files never inherit an addressee from a change of wording
            previous, self.runner.revising_message = self.runner.revising_message, None
        if app_named(a.target) != "discord" and self.whatsapp:
            if previous and text and who.casefold() in {
                    n.casefold() for n in (previous.requested, previous.person.name, previous.person.whatsapp)}:
                a.target = "whatsapp"
                asked = self._check(previous.person, text, previous.new, previous.near, previous.requested, previous.choice)
                self.runner.pending.allow = ""
                return asked
            both = self.chats.alerts.together() if self.chats and self.chats.alerts else []
            if both and who == " or ".join(both):
                def chosen(said: str):
                    i = pick_person(said, both)
                    if i is None:
                        return None
                    self.chats._on(both[i])
                    return lambda: self._reply(self._just_told(both[i]), text, at)[1]
                self.runner._ask(f"To {_or(both)}?", None)
                self.runner.bind_message()
                self.runner.pending.answer, self.runner.pending.needs = chosen, True
                return "ask", self.runner.pending.question
            person = None if self.bill_draft(who, text) or self.right.has("whatsapp", who) or len(self.contacts.find(who)) > 1 else self._just_told(who)
            if person:
                a.target = "whatsapp"
                return self._reply(person, text, at)
        if not text:
            raise ActionError(f"What should I say to {who}? Tell me the whole thing, like: message {who} that I'm on my way.")
        other = the_other(who)
        found = self.contacts.find(other or who, all_matches=len(_words(other or who)) == 1)
        app = app_named(a.target) or self._usual(found)
        if not getattr(self, app):
            raise ActionError(f"{APPS[app]} messages are switched off in my settings.")
        a.target = app
        if app == "imessage":
            return self._apple_to(who, text, at)
        if other:
            return self._other(other, app, text)
        remembered = self.right.has(app, who)
        if remembered:
            # A successful send can leave just one line in contacts.md. That is
            # not the whole list the next time we ask WhatsApp or Discord.
            found = self.contacts.find(who, all_matches=True)
            if app == "whatsapp" and found:
                try:
                    there = self.whatsapp.find([who], named)[1]
                except NotLinked:
                    there = []
                except ChromeError as e:
                    raise ActionError(str(e)) from e
                found = self._with_chats(found, there)
            elif app == "discord" and len(found) == 1 and _fold(found[0].name) == _fold(who):
                found = []  # the saved short name would search for just the old username
        if len(found) > 1 or found and remembered:
            if self.bill_draft(who, text) and len({_fold(p.name) for p in found}) < len(found):
                return "data", "More than one contact has that name. Give each a different name in contacts first."
            return self._settle(who, app, found, lambda i: self._to(app, found[i], text, who), text,
                                picked=lambda i: self._to(app, found[i], text, found[i].name if arabic_names.different(who, found[i].name) else who))
        return self._or_other(self._to(app, found[0] if found else Person(who), text, who), who, app, found, 0, text)

    # ---------- two of one name (right_name.py) ----------
    def _settle(self, who: str, app: str, people: list[Person], go, text: str, names: list[str] | None = None, *, search=False, picked=None) -> tuple[str, str]:
        """Go on with the one of `people` the user means by `who`, asking which if they haven't said so before."""
        check_names(x for person in people for x in ids(person))

        def on(i: int, asked: bool) -> tuple[str, str]:
            if asked and not search:
                self.right.learn(app, who, [ids(p) for p in people], i, people[i].name)
            # A choice made just now identifies the recipient. A remembered choice still needs checking.
            result = picked(i) if asked and picked else go(i)
            return self._or_other(result, who, app, people, i, text, names=names, go=go, tentative=asked and search)
        i = self._best(app, who, people)
        if i is not None:
            return on(i, False)
        return self._which(who, names or apart(people), lambda i: on(i, True), app, text,
                           correction=None if search else lambda i: on(i, False))

    def _best(self, app: str, who: str, people: list[Person]) -> int | None:
        i = self.right.best(app, who, [ids(p) for p in people])
        return exactly(who, [p.name for p in people]) if i is None and not self.right.rule(who) else i

    def whom(self, who: str, people: list[Person]) -> int | None:
        """Which of these on WhatsApp the user means by `who`: whom they said before, or the one called just that. For the features that find people themselves."""
        return self._best("whatsapp", who, people)

    def just(self, who: str, rows: list[dict], looked_for: str = "") -> list[dict]:
        """The one of these chats that `who` means without a question, or all of them. looked_for: their name in full, as contacts.md may have it."""
        i = self.right.settled("whatsapp", who, [r["name"] for r in rows]) if len(rows) > 1 else None
        return [rows[i]] if i is not None else called_just(rows, looked_for) if looked_for and not self.right.rule(who) else rows

    def is_whom(self, who: str, people: list[Person], i: int):
        """They have just said that it is people[i]."""
        self.right.learn("whatsapp", who, [ids(p) for p in people], i, people[i].name)

    def _or_other(self, asked: tuple[str, str], who: str, app: str, people: list[Person], i: int, text: str,
                  names: list[str] | None = None, go=None, tentative=False) -> tuple[str, str]:
        """`asked` is the question before it goes to people[i]. "No, the other Omar" to that asks about the other one."""
        p = self.runner.pending
        if asked[0] != "ask" or not p or p.run is None or not p.sending:
            return asked
        if len(people) > 1 or self.right.has(app, who):
            p.private_names = True
            p.about = p.about.replace(people[i].name, who, 1) if people else p.about
            p.allow = ""  # choosing or changing a person never grants permission to send
        before = p.answer
        if getattr(before, "who", "") == who:
            return asked
        if app == "whatsapp" and p.recipient and len(people) > 1:
            p.recipient = replace(p.recipient, choice=(who, people, i, tentative))
            p.allow = ""  # a change of recipient must be read back before it goes
        now = people[i] if people else Person(p.whom[-1], whatsapp=p.whom[0]) if p.whom else Person(who)

        def instead(j: int) -> tuple[str, str]:
            self.right.learn(app, who, [ids(x) for x in people], j, people[j].name)
            kind, asked = self._or_other(go(j) if go else self._to(app, people[j], text, who), who, app, people, j, text, names=names, go=go)
            return kind, self._left_in_box(app, people[i]) + asked

        def answer(said: str):
            other = other_said(said)
            if p.parked and p.read_again and other == "":
                return None  # another list may have been shown since. "The other Nila" still names the person.
            if other is not None and (not other or _fold(other) and set(_fold(other).split()) <= set(_fold(who).split())):
                left = [n for n in range(len(people)) if n != i]
                if len(left) > 1:
                    some = [people[n] for n in left]
                    return lambda: self._which(who, names and [names[n] for n in left] or apart(some), lambda n: instead(left[n]), app, text)[1]
                return (lambda: instead(left[0])[1]) if left else lambda: self._other(who, app, text, now)[1]
            n = position(said) if not p.parked and 1 < len(people) <= 4 else None
            if n is not None:
                if n >= len(people):
                    return lambda: self._which(who, names or apart(people), instead, app, text)[1]
                return lambda: instead(n % len(people))[1]
            j = named_instead(said, [x.name for x in people], i) if len(people) > 1 else None
            if j is None:
                return before(said) if before else None

            return lambda: instead(j)[1]
        answer.who = who
        if p.offline and p.offline[1] is before:
            # This is still the same readback. Choosing another person replaces run.
            send, _, message = p.offline
            p.offline = send, answer, message
        p.answer = answer
        return asked

    def _left_in_box(self, app: str, person: Person) -> str:
        return f"The words are still in the box of your Discord chat with {person.name}, so clear those. " if app == "discord" else ""

    def _other(self, who: str, app: str, text: str, now: Person | None = None) -> tuple[str, str]:
        """It is for the other one of that name: not `now`, or else not whoever `who` has meant so far."""
        people = self.contacts.find(who)
        people += [p for p in self.contacts.all() if named(p.name, who) and p not in people]  # "Omar" alone is found before Omar Haddad
        if app == "whatsapp":  # there may be one there who has never been written to
            try:
                there = self.whatsapp.find([who], named)[1]
            except NotLinked:
                there = []
            except ChromeError as e:
                raise ActionError(str(e)) from e
            people = self._with_chats(people, there)
        else:
            there = _fits(self.discord.search(who), _words(who))
            self.discord.cancel_search()
            alone = who if any(_words(p.name) == _words(who) for p in people) else ""  # they are kept as just "Omar", so that is who it is from now on
            people += [Person(alone or shown, discord=user) for shown, user in there if user.lower() not in [p.discord.lower() for p in people]]
            shown_as = {user: f"{shown}, username {user}" for shown, user in there}
        check_names(x for person in people for x in ids(person))
        if not people or not now and len(people) < 2:
            raise ActionError(f"I only know of one {who} on {APPS[app]}." if people else f"I don't know of any {who} on {APPS[app]} yet.")
        if now:
            last = people.index(now) if now in people else next((i for i, p in enumerate(people) if set(map(_fold, ids(p))) & set(map(_fold, ids(now)))), None)
        else:
            last = self.right.best(app, who, [ids(p) for p in people])
            if last is None and time.time() - self.sent_at < SAME_AGAIN:
                last = next((i for i, p in enumerate(people) if self.sent_to in (p.name, p.whatsapp)), None)
        left = [i for i in range(len(people)) if i != last]
        if not left:
            raise ActionError(f"The only {who} I can find is {people[0].name}, so nothing is sent. Tell me the other one's full name.")
        box = self._left_in_box(app, now) if now else ""

        def on(i: int) -> tuple[str, str]:
            self.right.learn(app, who, [ids(p) for p in people], i, people[i].name)
            kind, said = self._or_other(self._to(app, people[i], text, who), who, app, people, i, text)
            return kind, box + said
        if len(left) == 1:
            return on(left[0])
        some = [people[i] for i in left]
        names = apart(some) if app == "whatsapp" else [shown_as.get(p.discord, p.name) for p in some]
        return self._which(who, names, lambda n: on(left[n]), app, text)

    def _means(self, who: str, name: str, app: str) -> tuple[str, str]:
        """ "When I say Omar, I mean Omar Haddad", or (with no name) "forget which Omar I mean"."""
        if not name:
            return "done", f"I'll ask you which {who} the next time." if self.right.forget(who) else f"I had nothing about which {who} you mean."
        known = [p.name for p in self.contacts.find(name)]
        name = known[0] if len(known) == 1 else name
        self.right.mean(who, name, app)
        return "done", f"{who} is {name} from now on. I still say who it's for before anything goes."

    def quoted(self, text: str) -> str:
        """What is being sent, as he reads it back. clips.py sends something other than words."""
        return " Then: ".join(f'"{t}"' for t in each_of(text))

    def replying(self, text: str) -> Action | None:
        """ "Reply that I'm on my way", after a WhatsApp was read out, or None. One to be put another way is left to the model.
        Also "when I say Omar, I mean Omar Haddad", and "no, the other Omar" to one that has just gone."""
        again = self.meaning(text) or self._for_the_other(text)
        if again:
            return again
        to = self.chats.replying_to() if self.chats else ""
        if not to:
            return None
        both = self.chats.alerts.together() if self.chats.alerts else []
        to, said = " or ".join(both) if to in both else to, plain(text.replace("’", "'"))
        if _BARE.fullmatch(said):
            return Action("message", "whatsapp", to=to)
        if ANOTHER_STEP.search(said):
            return None
        for m in filter(None, (rx.fullmatch(said) for rx in _REPLY)):
            who, words = m.groupdict().get("who") or "", _worded(m["text"], text)
            if not words or _REWORD.search(words) or _VAGUE.fullmatch(who):
                return None
            return Action("message", "whatsapp", text=words, to=who or to)
        return None

    def meaning(self, text: str) -> Action | None:
        """ "When I say Omar, I mean Omar Haddad", of someone he knows, and "forget which Omar I mean"."""
        told = taught(text)
        return _Meaning("message", MEANS, text=told[1], to=told[0], way=taught_way(text)) if told and (not told[1] or self.contacts.find(told[1])) else None

    def _for_the_other(self, text: str) -> Action | None:
        """ "No, the other Omar", straight after a message to one of them went. The other one is asked about like any other message."""
        other = other_said(text) if self._can_redirect and self._gone else None
        if other is None or time.time() - self.sent_at > LINK_SECONDS:
            return None
        at, to, words, got = self._gone[-1]
        if got not in ("sent", "delivered", "read") or time.time() - at >= SAME_AGAIN:
            return None
        name = _spoken(self.sent_to)[0]
        if time.time() - at > SAME_AGAIN or self.sent_to != to.name or other and not (_fold(other) and set(_fold(other).split()) <= set(_fold(self.sent_to).split())):
            return None
        return Action("message", "whatsapp", text=words, to=f"the other {other or name}")

    def _just_told(self, who: str) -> Person | None:
        """Whoever wrote the WhatsApp he was just told about, if that's who is meant: by the name WhatsApp has for them."""
        shown = self.chats.replying_to() if self.chats else ""
        if not shown or arabic_names.different(who, shown) or not (who == shown or named(shown, who)):
            return None
        if (rule := self.right.rule(who)) and _fold(shown) in map(_fold, rule[1]):
            return None  # "never Abu Faris"
        if who != shown and (known := self.contacts.find(who)):
            if len(known) != 1 or shown not in (known[0].whatsapp, known[0].name):
                return None  # reading Lina Dar must not override an explicit address for Lina
        if self.chats.group:
            raise ActionError("I can only write to one person at a time, so not to a group.")
        return self.someone(shown)

    def _with_chats(self, people: list[Person], there: list[str]) -> list[Person]:
        """Include new matches, and compare saved chats by their current ID too."""
        by_name = {str(n): n for n in there}
        people = [self.someone(by_name[p.whatsapp]) if p.whatsapp in by_name and not p.phone else p for p in people]
        return people + [self.someone(n) for n in by_name.values() if not any(n in (p.name, p.whatsapp) for p in people)]

    def someone(self, shown: str, chat_id: str = "") -> Person:
        """Whoever WhatsApp has by exactly this name."""
        saved = next((p for p in self.contacts.all() if p.whatsapp == shown), None)
        person = saved or Person(" ".join(re.sub(rf"[^\w{arabic_names.MARKS}' -]+", " ", shown).split()) or str(shown), whatsapp=str(shown))
        return replace(person, chat_id=chat_id or getattr(shown, "chat_id", ""))

    def _when(self, said: str) -> datetime | None:
        """When it is to go, from the action's `subject`. None for now."""
        if not said.strip():
            return None
        if not self.can_wait or self.runner.later is None:
            raise ActionError("I can't set that to go later, so nothing is sent.")
        at = self.runner.later.time(said)
        if not at:
            raise ActionError("I didn't catch when that should go, or the time has gone by, so nothing is set.")
        return at

    def _reply(self, person: Person, text: str, at: datetime | None = None) -> tuple[str, str]:
        if text:
            return self._check(person, text)

        def answer(said: str):
            words = timed(_worded(_SAYING.sub("", plain(said), count=1), said), at)
            return (lambda: self._check(person, words)[1]) if words and confirm_reply(said) != "no" else None
        question = f"What should I say to {person.name}?"
        self.runner._ask(question, None)
        self.runner.bind_message()
        self.runner.pending.answer, self.runner.pending.needs = answer, True
        return "ask", question

    def _usual(self, found: list[Person]) -> str:
        """The app for someone when none was named."""
        if self.whatsapp and self.discord and len(found) == 1 and bool(found[0].phone or found[0].unclear or found[0].whatsapp) != bool(found[0].discord):
            return "discord" if found[0].discord else "whatsapp"
        return self.default if getattr(self, self.default) else "discord" if self.discord else "whatsapp" if self.whatsapp else "imessage"

    def _to(self, app: str, person: Person, text: str, requested: str = "") -> tuple[str, str]:
        from .off_record import private

        if private() and (app != "whatsapp" or time_of(text)):
            return "done", "That needs a draft. Nothing was sent."
        if app == "imessage":
            return self._apple(person, text, time_of(text))
        if app == "discord" and arabic_names.different(requested, person.name):
            question = f"Did you mean {unkept(person.name)} on Discord?"
            self.runner._ask(question, lambda: self._to(app, person, text)[1])
            self.runner.bind_message()
            self.runner.pending.private_names = True
            return "ask", question
        if app == "discord" and time_of(text):
            self._wrote(person, text)
            return self._for_later("discord", person, person.name, text)
        return self._whatsapp(person, text, requested) if app == "whatsapp" else self._discord(person, text)

    def _for_later(self, app: str, person: Person, shown: str, text: str, number: str = "", near: str = "", requested: str = "") -> tuple[str, str]:
        """Read back who, when and every word. After a yes it is kept until then (later.py)."""
        later, at = self.runner.later, time_of(text)
        about = f"A {APPS[app]} message to {person.name}, not sent yet, to go at {at:%Y-%m-%dT%H:%M} (keep that as the message action's subject, unless they change the time), saying: {text}"
        asked = self._ask(f"{near}To {shown}{number} on {APPS[app]}, {say(at, later.now())}: {self.quoted(text)} Shall I send it then?",
                          lambda: later.add_message(app, person, text, at), about, allow="" if app == "imessage" or near or arabic_names.different(requested, shown) or self.asks_first(person.name, str(text)) else "message", going=self._going(app, person, shown, text))
        self.runner.pending.keep = lambda new: later.add_message(app, person, text, new)
        self.runner.pending.whom = (shown,) if near else (shown, person.name)
        pending = self.runner.pending
        same_person = self._if_one_person(person, text, pending.run) if near else None
        if app == "whatsapp" and self.can_wait:
            def answer(said):
                changed = _edited(text, said)
                if changed and not isinstance(changed, Several):
                    return self._revision(pending, person, timed(changed, at), bool(number), near, requested)
                return same_person(said) if same_person and not pending.parked else None

            pending.answer = answer
        else:
            pending.answer = same_person
        return asked

    def _if_one_person(self, person: Person, text: str, send):
        """Takes "they're the same person" where whom it is for was a guess: kept in contacts.md, and he asks again without the guess.
        It says who, not that it may go, so nothing goes unless they said that too."""
        def answer(said: str):
            rest = one_person(said, (person.name, person.whatsapp))
            if rest is None:
                return None

            def noted() -> str:
                kept = self._keep(person)
                if rest:
                    return send()
                asked = self._check(person, text)[1]
                self.runner.pending.allow = ""  # "always allow" is no yes to this either
                return ("I'll remember that. " if kept else "") + asked
            noted.sends = bool(rest)
            return noted
        return answer

    def whose(self, name: str) -> dict:
        """Who on WhatsApp is meant, as send_kept takes them, with nothing asked or sent. Raises WhichOne, or an ActionError when nobody fits."""
        if not self.whatsapp:
            raise ActionError("WhatsApp is switched off in my settings.")
        numbers = _numbers(name, self.contacts.country)
        if len(numbers) == 2:
            raise WhichOne("number", _choices(numbers))
        if numbers:
            return {"name": name, "phone": numbers[0], "whatsapp": ""}
        known = self.contacts.find(name)
        if len(known) > 1:
            i = self.right.settled("whatsapp", name, [p.name for p in known])
            if i is None:
                raise WhichOne(name, [(p.name, p.name) for p in known])
            known = [known[i]]
        person = known[0] if known else Person(name)
        if person.unclear:
            raise WhichOne("number", _choices(_numbers(person.unclear, self.contacts.country)))
        if not (person.phone or person.whatsapp):
            said = _spoken(person.name)
            try:
                found = self.whatsapp.find(arabic_names.searches(" ".join(said)), named)[1]
            except NotLinked as e:
                raise ActionError("WhatsApp isn't linked to me yet.") from e
            except ChromeError as e:
                raise ActionError(str(e)) from e
            found = [n for n in found if n.casefold() == " ".join(said).casefold()] or found
            if not found:
                raise ActionError(f"I can't find {name} in your WhatsApp. What name are they saved under, or what's their number?")
            if len(set(found)) != len(found):
                raise ActionError(f"There is more than one {name} on WhatsApp. Please give me their number.")
            if len(found) > 1 and (i := self.right.settled("whatsapp", name, [str(n) for n in found])) is not None:
                found = [found[i]]
            if len(found) > 1:
                raise WhichOne(name, [(n, n) for n in found])
            person = replace(person, whatsapp=str(found[0]), chat_id=getattr(found[0], "chat_id", ""))
        shown = person.whatsapp or person.name
        if arabic_names.different(name, shown) and name != person.name:
            raise WhichOne(name, [(person.name, person.name)])
        if not known and arabic_names.different(name, shown):
            raise WhichOne(name, [(shown, shown)])
        return {"name": person.name, "phone": person.phone, "whatsapp": person.whatsapp,
                **({"chat_id": person.chat_id} if person.chat_id else {})}

    @staticmethod
    def as_person(kept: dict) -> Person:
        return Person(**{k: str(v) for k, v in kept.items() if k in Person.__dataclass_fields__})

    def _deliver(self, person: Person, text: str) -> str:
        self._can_redirect = False
        if person.phone:
            return self.whatsapp.send(person.phone, text)
        if person.chat_id:
            return self.whatsapp.send_to(person.whatsapp, text, still=lambda r: r["id"] == person.chat_id and not r["group"])
        return self.whatsapp.send_to(person.whatsapp, text)

    def send_kept(self, kept: dict, text: str, *, private: bool = False, files=()) -> str:
        """Send a WhatsApp that was agreed to earlier, to that very person. How far it got, as WhatsApp.send says. Raises NotSent when nothing has gone.
        files: paths that go before the words."""
        from .whatsapp_files import PartlyGone, send_with

        person = self.as_person(kept)
        if not (person.phone or person.whatsapp):
            raise NotSent(f"I no longer have which {person.name} it was for.", again=False)
        try:
            if files:
                got = send_with(self.whatsapp, person.phone, person.whatsapp, text, files, (lambda r: r["id"] == person.chat_id) if person.chat_id else None)
            else:
                got = self._deliver(person, text)
        except PartlyGone:
            raise
        except NotLinked as e:
            raise NotSent("WhatsApp isn't linked to me any more. Say “any new WhatsApps?” to link it.", again=False) from e
        except NotThere as e:
            raise NotSent(str(e), again=False) from e
        except ChromeError as e:  # these all say that nothing was sent
            raise NotSent(str(e)) from e
        self.sent_to, self.sent_at = person.name, time.time()
        self._keep(person)
        self._can_redirect = False
        if private:  # A one-use invitation must not enter follow-ups or repeat-message history.
            return got
        self._went(person, text, got)
        if got in ("read", "delivered", "sent", "waiting"):
            self.went(person.name, text)
        return got

    def _went(self, person: Person, text: str, got: str):
        self._can_redirect = False
        if self.can_wait and got != "failed":
            now = time.time()
            from .off_record import private as unkept

            # A private bill, or talk off the record, may warn about a duplicate, never supply words for another person or a read-back.
            private = unkept() or self.bill_draft(person.name, text)
            words = _fingerprint(text) if private else str(text)
            self._can_redirect = not private and got in ("read", "delivered", "sent")
            self._gone = [*(g for g in self._gone if now - g[0] < SAME_AGAIN), (now, person, words, got)]

    def _went_already(self, person: Person, text: str) -> bool:
        """Whether these very words have just gone to them, or may have."""
        names = {person.phone, person.whatsapp, person.name} - {""}
        return any(time.time() - at < SAME_AGAIN and words in (str(text), _fingerprint(text)) and names & {to.phone, to.whatsapp, to.name}
                   for at, to, words, _ in self._gone)

    def last_sent(self, who: str) -> str:
        """Only words known to have left this computer, for one unambiguous addressee."""
        known = self.contacts.find(who)
        if len(known) > 1:
            return ""
        for at, to, words, got in reversed(self._gone):
            if not 0 <= time.time() - at < SAME_AGAIN:
                continue
            if known:
                person = known[0]
                if person.phone != to.phone or person.whatsapp != to.whatsapp or person.name != to.name:
                    continue
            elif who.casefold() != to.name.casefold():
                continue
            return words if isinstance(words, str) and got in ("sent", "delivered", "read") else ""
        return ""

    def _keep(self, person: Person) -> bool:
        """In contacts.md. A message is sent or typed by now, so that file being locked or full mustn't look as if it wasn't."""
        from .off_record import private

        if private():
            return False
        try:
            self.contacts.save(person)
            return True
        except (ActionError, OSError) as e:
            print(f"(contacts.md couldn't be changed: {e})")
            return False

    def _ask(self, question: str, run, about: str = "", answer=None, needs: bool = False, seconds: float = 0, leaving=None, allow: str = "", going=None) -> tuple[str, str]:
        said = self.runner._ask(question, run, about=about, sending=True, leaving=leaving, allow=allow, going=going)
        p = self.runner.pending
        self.runner.bind_message()
        p.answer, p.needs = answer, needs
        if seconds:
            p.expires = time.time() + seconds
        return "ask", said

    def _going(self, app: str, person: Person, shown: str, text: str) -> Going | None:
        """For a second look at it (second_look.py). None for what clips.py sends."""
        who = tuple(dict.fromkeys(n for n in (shown, person.name, person.whatsapp) if n))
        return Going(APPS[app], who, _whole(text), asked=self.runner.heard, at=time_of(text)) if self.can_wait else None

    def _wrote(self, person: Person, text: str):
        """For what he learns of how they like things written (taste.py). Not what clips.py sends."""
        from .off_record import private

        if self.can_wait and not private() and not self.bill_draft(person.name, text):
            for t in each_of(text):
                self.runner.taste.wrote("message", person.name, str(t), self.runner.reworded())

    def _which(self, who: str, names: list[str], go, app: str, text: str, *, correction=None) -> tuple[str, str]:
        check_names(names)

        def answer(said: str):
            i = pick_person(said, names)
            if i is None and (n := position(said)) is not None:
                # A restarted ordinal can select this draft, never teach a
                # preferred identity or approve a send. Require a fresh readback.
                if (correction and not self.runner.pending.parked and 1 < len(names) <= 4 and n < len(names)
                        and re.match(r"^(?:no |sorry |actually |i meant? )", _fold(said))):
                    return lambda: correction(n % len(names))[1]
                return lambda: self._which(who, names, go, app, text, correction=correction)[1]
            return None if i is None else lambda: go(i)[1]
        few = names if 1 < len(names) <= 4 else [*names[:3], "someone else"]
        asked = self._ask(f"Which {who}: {_or(few)}?", None, answer=answer, needs=True,
                          about=f'A message on {APPS[app]} saying "{_whole(text)}", to {who}. You asked which.')
        self.runner.pending.private_names = True
        return asked

    def _did(self, who: str, app: str, gone: bool):
        """For the list of what he did: whom it went to, never what it says."""
        who = "a friend" if self.bill_draft(who, "") else self.right.spoken(app, who)
        self.runner.deeds.did(f"sent {who} a message on {APPS[app]}" if gone else f"sent {who} a message on {APPS[app]}, though it hadn't left this PC yet",
                              why=f"it's {APPS[app]}'s to take back: you can delete it there for everyone, or I can send another to put it right")

    # ---------- Apple Messages ----------
    def protect_apple(self, unchanged=lambda: True):
        """Bind the question to its source. Check again after the Undo interval.
        Neither automatic approvals nor a parked message can use this callback."""
        runner = self.runner
        p, owner = runner.pending, self.apple_source()
        if owner != "linked" and p.message_source is None:
            runner.bind_message()
        run, approved, until = p.run, False, p.expires
        refusal = "Please ask again from the same device with the computer unlocked."

        def current():
            return owner and owner == self.apple_source() and not p.parked and time.time() <= until and unchanged()

        def check(said):
            nonlocal approved
            approved = False
            if p.parked:
                p.keep = None
                return None  # a new request may be starting
            if runner.pending is not p or not current():
                if runner.pending is p:
                    runner._drop_pending()
                return refusal
            approved = confirm_reply(said, p.sending, p.question, p.lightly) == "yes"  # what counts as a yes everywhere else

        def go():
            nonlocal approved
            if not approved or not current():
                return refusal
            approved = False
            return run()

        p.adjust, p.allow, p.mac_question = check, "", True
        if run:
            p.run = go

    def _apple_ask(self, *args, **kwargs):
        result = self._ask(*args, **kwargs)
        if self.apple_source() == "linked":
            self.runner.pending.message_source = None  # that is for this computer and its phones: protect_apple ties it to the linked one
        self.protect_apple()
        return result

    def read_texts(self):
        if not self.imessage:
            return "data", NO_MAC
        source = self.apple_source()
        if not source:
            return "data", "Please ask with the computer unlocked."

        def read():
            answer = self.imessage.unread(self.contacts)
            return answer if self.apple_source() == source else "Please ask again from the original device."

        # A linked PC can itself relay a phone. The Mac cannot tell whether the
        # next request came from the same page, so permission there is one-use.
        if self.imessage.reading and source != "linked" and self.imessage.reader == source:
            return "data", read()

        def allow():
            self.imessage.reading, self.imessage.reader = True, source
            return read()

        question = "Reading texts needs Full Disk Access for Terminal on your Mac. Sending works without it. "
        question += ("May I read one-to-one texts once and verify outgoing messages this session?" if source == "linked" else
                     "May I read one-to-one texts and check outgoing messages for this session?")
        self.runner._ask(question, allow)
        self.protect_apple()
        return "ask", question

    def _apple_to(self, who, text, at):
        if not self.apple_source():
            return "data", "Please ask with the computer unlocked."
        if _VAGUE.search(who) or re.search(r"[,;&/]|\b(?:or|and)\b", who, re.I) or not _fold(who):
            raise ActionError("Messages is for one person at a time.")
        found = self.contacts.apple(who)
        if len(found) < 2 and not (found and arabic_names.different(who, found[0].name)):
            return self._apple(found[0] if found else Person(who), text, at)
        if len({_fold(p.name) for p in found}) != len(found):
            return "data", "More than one contact has that name. Give each a different name in contacts first."

        i = self.right.settled("whatsapp", who, [p.name for p in found]) if len(found) > 1 else None
        if i is not None:
            return self._apple(found[i], text, at)

        def choose(said):
            i = one_name(said, [p.name for p in found])
            matches = [p for p in found if _fold(p.name) == _fold(said)] or ([] if i is None else [found[i]])
            if len(matches) == 1 and self.contacts.apple(who) == found:
                return lambda: self._apple(matches[0], text, at)[1]

        names = _or([p.name for p in found[:4]])
        private = arabic_names.arabic(names + who) or len(found) == 1
        question = f"Which {who}: {unkept(names) if private else names}? Say the full name."
        asked = self._apple_ask(question, None, answer=choose, needs=True)
        if private:
            self.runner.pending.private_names = True
        return asked

    def _same_apple_contact(self, person):
        matches = [p for p in self.contacts.apple(person.name) if _fold(p.name) == _fold(person.name)]
        if len(matches) > 1 or matches and matches[0].phone and matches[0].phone != person.phone:
            raise ActionError("That contact changed. Check the number and ask me again.")

    def _apple(self, person: Person, text: str, at=None):
        if not self.imessage:
            return "data", NO_MAC
        if not text:
            def words(said):
                if confirm_reply(said) == "no":
                    return None
                body = _SAYING.sub("", plain(said), count=1).strip()
                return (lambda: self._apple(person, timed(body, at), at)[1]) if body else None
            return self._apple_ask(f"What should I text {person.name} on Messages?", None, answer=words, needs=True)
        if without_secrets(str(text)) != str(text):  # their own words: a time or "the bank" is no secret
            raise ActionError("That may contain a private code. I won't read it out or send it.")
        if not person.phone:
            def number(said):
                phone = phone_said(said, self.contacts.country)
                if phone:
                    return lambda: self._apple(replace(person, phone=phone), text, at)[1]
            return self._apple_ask(f"What's {person.name}'s phone number for Messages?", None, answer=number, needs=True)
        number = f", {spell_phone(person.phone, self.contacts.country)},"
        self._wrote(person, text)
        def later(when):
            return self._apple(person, timed(str(text), when), when)[1]

        if at:
            scheduled = self.runner.later
            def add():
                self._same_apple_contact(person)
                return scheduled.add_message("imessage", person, text, at)
            question = f"To {person.name}{number} on Messages, {say(at, scheduled.now())}: {self.quoted(text)} Shall I send it then?"
            asked = self._apple_ask(question, add, f"A Messages draft for {person.name}.", going=self._going("imessage", person, person.name, text))
            self.runner.pending.keep = later
            return asked

        source = self.apple_source()
        found = self.contacts.apple(person.name)

        def go():
            self._same_apple_contact(person)
            got = self.imessage.send(person.phone, text, ready=lambda: (
                source and self.apple_source() == source and self.contacts.apple(person.name) == found))
            if self.runner.later:
                self.runner.later.went("imessage", person.name)
            if got == "sent":
                self._did(person.name, "imessage", True)
                self.went(person.name, str(text))
                return f"Messages confirms it was sent to {person.name}."
            if got == "failed":
                return "Messages reports a send error. I won't try again."
            if got == "again":
                return f"I gave Messages those same words for {person.name} a few minutes ago, so I haven't sent them twice."
            if got == "given":
                self._did(person.name, "imessage", True)
                self.went(person.name, str(text))
                return f"I've given it to Messages to send to {person.name}. I can't see there whether it arrived."
            return "I can't confirm whether it went. I won't send it again. Check Messages on your Mac."

        asked = self._apple_ask(f"To {person.name}{number} on Messages: {self.quoted(text)} Shall I send it?", go,
                          f"A message on Apple Messages to {person.name}, not sent yet, saying: {text}",
                          leaving=lambda: Leaving(person.name, str(text), "Messages"), going=self._going("imessage", person, person.name, text))
        self.runner.pending.whom = (person.name,)
        if self.runner.later:
            self.runner.pending.keep = later
        self.protect_bill(person, text)
        return asked

    # ---------- WhatsApp ----------
    def _whatsapp(self, person: Person, text: str, requested: str = "") -> tuple[str, str]:
        if not (person.phone or person.whatsapp) or person.unclear:
            numbers = _numbers(person.unclear or person.name, self.contacts.country)
            if numbers:
                return self._by_number(person, text, numbers, requested)
            return self._look(person, text, _spoken(person.name), requested)
        return self._check(person, text, requested=requested)

    def _by_number(self, person, text, numbers, requested=""):
        def chosen(i):
            return self._check(replace(person, phone=numbers[i], unclear=""), text, new=True, requested=requested)
        if len(numbers) == 1:
            return chosen(0)
        names = [f"{kind} {number}" for number, kind in _choices(numbers)]
        return self._which("number", names, chosen, "whatsapp", text)

    def _look(self, person: Person, text: str, name: list[str], requested: str = "") -> tuple[str, str]:
        """Find them in WhatsApp's own chats and contacts, by `name`, or failing that by their first name."""
        about = f"A WhatsApp message to {person.name}, not sent yet, saying: {_whole(text)}"
        queries = [" ".join(name)] + ([name[0]] if len(name) > 1 else [])
        try:
            tried, found = self.whatsapp.find(queries, named)
            # A full name from notes may have fallen back to exactly the name the user said.
            if not found or (tried and not any(n.casefold() == requested.casefold() for n in found)):
                alternatives = arabic_names.searches(queries[0])[1:]
                if alternatives and (others := self.whatsapp.find(alternatives, named)[1]):
                    tried, found = 0, others
        except NotLinked:
            again = lambda: self._look(person, text, name, requested)[1]
            return self._link(f"I can't look for {person.name} yet, because WhatsApp isn't linked to me.", "say done", again, about,
                              lambda said: again if _LINKED.fullmatch(re.sub(r"[^\w' ]", "", normalize(said))) else None)
        except ChromeError as e:
            raise ActionError(str(e)) from e
        if self.bill_draft(person.name, text):
            # A recent chat, a first-name fallback, or part of an Arabic word is not enough.
            want = _fold(" ".join(name)).split()
            found = [n for n in found if want and set(want) <= set(_fold(n).split())
                     and not any(unicodedata.category(c).startswith("C") for c in n)]
        if tried == 0 and len(name) > 1:  # the full name, over someone it's only part of
            found = [n for n in found if n.casefold() == queries[0].casefold()] or found
        if not found:
            book = getattr(self.runner.brain, "mac_contacts", None)
            if book and self.can_wait and not time_of(text) and name == _spoken(person.name) and not self.bill_draft(person.name, text):
                def chosen_number(recipient, label):
                    source = "number" if label == "number" else f"{label} number"
                    return self._check(person, text, requested=requested, recipient=recipient, source=f"I found the {source} in Mac Contacts. ")
                if result := book.lookup(person.name, "number", chosen_number):
                    return result
            return self._number(person, text, f"I can't find {person.name} in your WhatsApp. What name are they saved under, or what's their number?", requested)

        def chosen(i: int, picked=False) -> tuple[str, str]:
            shown = found[i]
            if found.count(shown) > 1:
                return self._number(person, text, f"There's more than one {shown} in your WhatsApp. What's the number of the one you mean?", requested)
            who = replace(person, whatsapp=str(shown), chat_id=getattr(shown, "chat_id", ""))
            fuller = re.sub(rf"[^\w{arabic_names.MARKS}' -]+", " ", shown)
            if not arabic_names.different(person.name, shown) and tried == 0 and _words(fuller) and name == _spoken(person.name) and not any(_words(p.name) == _words(person.name) for p in self.contacts.all()):
                who = replace(who, name=" ".join(fuller.split()))  # "Abbas" is kept as Abbas Hourani
            near = f"I can't find {person.name} in your WhatsApp, but there's {shown}. " if tried else ""
            return self._check(who, text, near=near, requested=requested, verified=picked and arabic_names.different(requested, shown))
        names = list(dict.fromkeys(found))
        if len(names) > 1 and tried and (i := self.right.settled("whatsapp", requested or person.name, [str(n) for n in names])) is not None:
            return chosen(found.index(names[i]))
        if len(names) > 1 and tried:  # none of them has the name that was said, so nothing is learned about it
            return self._which(person.name, names, lambda i: chosen(found.index(names[i]), True), "whatsapp", text)
        if len(names) > 1 or self.right.has("whatsapp", person.name):
            return self._settle(person.name, "whatsapp", [self.someone(n) for n in names], lambda i: chosen(found.index(names[i])),
                                text, search=True, picked=lambda i: chosen(found.index(names[i]), True))
        return chosen(0)

    def _number(self, person: Person, text: str, question: str, requested: str = "") -> tuple[str, str]:
        def answer(said: str):
            numbers = _numbers(said, self.contacts.country)
            if numbers:
                return lambda: self._by_number(person, text, numbers, requested)[1]
            m = _SAVED.fullmatch(normalize(said))
            return (lambda: self._look(person, text, _spoken(m[1]), requested)[1]) if m and _spoken(m[1]) else None
        return self._ask(question, None, answer=answer, needs=True,
                         about=f"A WhatsApp message to {person.name} saying \"{_whole(text)}\". You asked for their number.")

    def _link(self, why: str, then: str, run, about: str, answer=None) -> tuple[str, str]:
        try:
            self.whatsapp.link()
        except ChromeError as e:
            raise ActionError(str(e)) from e
        return self._ask(f"{why} I've opened its code on your screen. On your phone, go to Linked devices in WhatsApp and scan it. "
                         f"Once your chats show up, {then}.", run, about, answer=answer, seconds=LINK_SECONDS)

    @staticmethod
    def in_the_way(left: HalfWritten, shown: str) -> str:
        words = left.words.split()
        few = " ".join(words)
        if len(few) > 200:
            few = few[:200].rsplit(" ", 1)[0]
            few += f"\u2026 and so on, {len(words)} words in all."
        return f"Something unsent is already in my WhatsApp window for {shown}: {unkept(chr(0x201c) + few + chr(0x201d))}"

    def _thrown_away(self, left: HalfWritten, shown: str, go, leaving, about: str) -> str:
        """There is something unsent in that chat already. It may be the user's, so it goes only once they have heard it and said yes."""
        def clear():
            self.whatsapp.may_clear(left)
            try:
                return go()
            finally:
                self.whatsapp.may_clear(None)  # for this one message, not for the next that goes there

        def again():
            return self._thrown_away(left, shown, go, leaving, about)

        def answer(said: str):
            waiting, said_plainly = self.runner.pending, " ".join(normalize(said).replace(",", " ").split())
            run = waiting.run  # with what a recording's own check has put around it
            yes = lambda: run()
            yes.sends = True  # so there are the usual seconds to stop it
            if _THROW_IT.fullmatch(said_plainly):
                return yes
            if _THE_OLD_ONE.search(said_plainly):
                return again  # "send that" may well mean what was just read out
            return yes if confirm_reply(said, True) == "yes" and (not waiting.parked or says_send(said)) else None

        question = f"{self.in_the_way(left, shown)} Shall I throw that away and send yours?"
        self._ask(hidden(question), clear, about + "\nSomething else, never sent, is in the way in that chat.", answer=answer, needs=True, leaving=leaving)
        self.runner.pending.whole = question
        return question

    def _check(self, person: Person, text: str, new: bool = False, near: str = "", requested: str = "", choice=None, *, recipient=None, source="", verified=False) -> tuple[str, str]:
        check_names(ids(person))
        shown = person.name if person.phone or recipient else person.whatsapp
        if not verified and requested and arabic_names.different(requested, shown):
            # Choosing the person is never the yes that sends, even with a standing permission.
            def chosen():
                return self._check(person, text, new, "", requested, choice, recipient=recipient, source=source, verified=True)[1]

            question = f"Did you mean {unkept(shown)} on WhatsApp?"
            self.runner._ask(question, chosen)
            self.runner.bind_message()
            self.runner.pending.private_names = True
            return "ask", question
        again = twice = ""
        if isinstance(text, Several) and (there := [t for t in text.left if self._went_already(person, t)]) and len(there) < len(text.left):
            text.left[:] = [t for t in text.left if t not in there]  # planned once more along with what is new
            again = f"{self.quoted(there[0]) if len(there) == 1 else 'Some of that'} has gone already. "
        elif any(self._went_already(person, t) for t in each_of(text)):
            twice = "That has just gone to them, so this would be a second time. "
        self._wrote(person, text)
        number = f", {spell_phone(person.phone, self.contacts.country)}," if new else ""
        ending = ""
        if person.phone and not new:
            same = [p for p in self.contacts.find(person.name) if _fold(p.name) == _fold(person.name)]
            if len(same) > 1:
                ending = f", number ending {_ending(person, same)}"
        if time_of(text):
            return self._for_later("whatsapp", person, shown, text, number or (ending + "," if ending else ""), near, requested)
        self.whatsapp.get_ready()  # it loads while he decides
        left, asked_for = each_of(text), len(each_of(text))
        got_to: list[str] = []  # how far each that has gone got
        leaving = lambda: Leaving(shown, _whole(text), "WhatsApp")

        def about() -> str:
            if len(left) < 2:
                return f"A WhatsApp message to {person.name}, not sent yet, saying: {_whole(text)}"
            return f"{len(left)} WhatsApp messages to {person.name}, none sent yet, each a message action of its own:\n" + "\n".join(f"{n}. {t}" for n, t in enumerate(left, 1))

        def before() -> str:
            """Said first when something came in between: what has gone by then."""
            return "" if not got_to else "The first one has gone. " if len(got_to) == 1 else f"The first {len(got_to)} have gone. "

        def go() -> str:
            while left:
                try:
                    if recipient:  # their own address book, read again after the yes
                        self._can_redirect = False
                        got = self.whatsapp.send(recipient.value(), left[0])
                    else:
                        got = self._deliver(person, left[0])
                except OSError:
                    got = ""  # the link may have failed on the way back
                except NotLinked:
                    if self.bill_draft(person.name, text):
                        raise ActionError("WhatsApp isn't linked. Nothing sent. Link it and ask for a fresh reminder.")
                    question = self._link("WhatsApp isn't linked to me yet.", "say send it", go, about())[1]
                    self.runner.pending.leaving, self.runner.pending.whom = leaving, (shown, person.name)
                    self.runner.pending.answer, self.runner.pending.recipient = answer, p.recipient
                    return before() + question
                except NotThere as e:
                    if person.chat_id or not any(p.whatsapp == shown for p in self.contacts.all()):
                        raise ActionError(before() + str(e)) from e
                    return before() + self._look(replace(person, whatsapp=""), text, _spoken(person.name))[1]  # saved under another name since
                except HalfWritten as e:  # in his own WhatsApp window, which they don't see
                    if self.bill_draft(person.name, text):
                        raise ActionError(before() + str(e)) from e
                    question = self._thrown_away(e, shown, go, leaving, about())
                    self.runner.pending.whom, self.runner.pending.recipient = (shown, person.name), p.recipient
                    return before() + question
                except ChromeError as e:
                    raise ActionError(before() + str(e)) from e
                said = str(left[0])
                if isinstance(text, Several):
                    left.pop(0)  # whatever comes of it, it is never sent again by himself
                from .off_record import private

                # A choice from a WhatsApp search belongs to the draft until it goes.
                if not private() and p.recipient and p.recipient.choice and got in ("sent", "delivered", "read"):
                    who, people, index, tentative = p.recipient.choice
                    if tentative:
                        self.is_whom(who, people, index)
                self._went(person, said, got)
                if private():
                    if got in ("read", "delivered", "sent", "waiting"):
                        self._did(person.name, "whatsapp", got != "waiting")
                    return _GOT[got].format(shown)
                if not recipient:
                    self._keep(person)
                self.sent_to, self.sent_at = person.name, time.time()
                if self.can_wait and self.runner.later:
                    self.runner.later.went("whatsapp", shown)
                if got in ("read", "delivered", "sent", "waiting"):
                    self._did(person.name, "whatsapp", got != "waiting")
                    self.went(person.name, said)
                if not got and (check := slow_internet.unsure(self.runner, "the WhatsApp chat")):
                    return before() + ("I stopped before the next message. " if isinstance(text, Several) and left else "") + check
                if not isinstance(text, Several):
                    return _GOT[got].format(shown)
                if got not in _ALL_GOT:  # the next may depend on it
                    return before() + _GOT[got].format(shown) + (f" So I haven't sent {'the second' if asked_for == 2 else 'the rest'}." if left else "")
                got_to.append(got)
            if len(got_to) < 2:
                return _GOT[got_to[0]].format(shown)
            return next(words for got, words in _ALL_GOT.items() if got in got_to).format(shown, all="Both" if len(got_to) == 2 else f"All {len(got_to)}")
        many = len(left) > 1
        asked = self._ask(f"{source}{near}{again}To {shown}{number} on WhatsApp{ending}{f', {len(left)} messages' if many else ''}: {self.quoted(text)} {twice}Shall I send {'them' if many else 'it'}{' again' if twice else ''}?", go, about(), leaving=leaving,
                          allow="" if verified or recipient or near or again or twice or any(self.asks_first(person.name, str(t)) for t in left) else "message", going=self._going("whatsapp", person, shown, text))  # near: whom it is for is a guess
        p = self.runner.pending
        if verified:
            p.private_names = True
            p.about = p.about.replace(person.name, requested, 1)
        p.whom = (shown,) if near else (shown, person.name)  # a name that wasn't found is the one in doubt
        same_person = self._if_one_person(person, text, go) if near else None

        def answer(said: str):
            waiting = self.runner.pending
            changed = _edited(text, said) if self.can_wait else None
            if changed is None:
                return same_person(said) if same_person and not waiting.parked else None

            return self._revision(waiting, person, changed, new, near, requested, recipient, source)

        p.answer = answer
        if self.can_wait and not recipient:
            p.recipient = Recipient(person, requested, new, near)
            if choice:
                who, people, index, tentative = choice
                self._or_other(asked, who, "whatsapp", people, index, text, tentative=tentative)
        if self.can_wait and self.runner.later and not recipient:
            p.keep = lambda at: self._keep_for(person, text, at)
            if not (verified or many or twice or again or near):
                p.offline = go, p.answer, self.runner.later.message("whatsapp", person, text)
        self.protect_bill(person, text)
        return asked

    def _revision(self, waiting, person, changed, new, near, requested, recipient=None, source=""):
        def revised():
            question = self._check(person, changed, new, near, requested, waiting.recipient and waiting.recipient.choice,
                                   recipient=recipient, source=source)[1]
            # "Carry on" after a failed send must retry only the revised, unsent parts.
            if waiting.rest:
                plan, at = waiting.rest
                action = plan.actions[at - 1]
                if action.tool == "message":
                    action.text = changed
            self.runner.pending.allow = ""  # the change itself never agrees to sending
            return question
        return revised

    def _keep_for(self, person: Person, text: str, at: datetime) -> str:
        """ "Send them at six". One that is set is no longer among those to go, as when it is sent."""
        left, said, many = each_of(text), "", len(each_of(text)) > 1
        for t in list(left):
            try:
                said = self.runner.later.add_message("whatsapp", person, t, at)
            except ActionError as e:
                raise ActionError(f"{'Only the first of them is set. ' if many and said else ''}{e}") from e
            if many:
                left.remove(t)
        return said.replace("It goes to", "They go to", 1) if many else said

    # ---------- Discord ----------
    def _discord(self, person: Person, text: str) -> tuple[str, str]:
        d, loose = self.discord, False
        found = d.search(person.discord or person.name)
        check_names(x for pair in found for x in pair)
        if person.discord:
            found = [p for p in found if p[1].lower() == person.discord.lower()]
        else:
            want, known = _words(person.name), found
            found = _fits(known, want)
            if not found and len(want) > 1:  # few people use their full name there
                d.cancel_search()
                first = person.name.split()[-len(want)]
                found, loose = _fits(d.search(first), want[:1]), True
        if not found:
            d.cancel_search()

            def answer(said: str):
                name = normalize(said).strip().lstrip("@")
                name = re.sub(r"^(?:it's|its|it is|they're|he's|she's|try|search(?: for)?|under|called|as) ", "", name)
                return (lambda: self._discord(Person(person.name, person.phone, name.replace(" ", "")), text)[1]) \
                    if re.fullmatch(r"[\w.]{2,32}( [\w.]+)?", name) and name not in ("yes", "yeah", "no", "stop") and not person.discord else None
            if person.discord:
                raise ActionError(f"I couldn't find {person.discord} on Discord. {person.name}'s Discord name is in contacts.md if it needs changing.")
            return self._ask(f"I can't find {person.name} on Discord. What's their username there?", None, answer=answer, needs=True,
                             about=f"A Discord message to {person.name} saying \"{text}\". You asked for their username.")
        if len(found) > 1 or not person.discord and self.right.has("discord", person.name):
            d.cancel_search()
            people = [Person(shown, discord=user) for shown, user in found]
            return self._settle(person.name, "discord", people, lambda i: self._discord(replace(person, discord=found[i][1]), text), text, [f"{shown}, username {user}" for shown, user in found])
        if loose:
            d.cancel_search()
            shown, user = found[0]
            go = lambda: self._discord(replace(person, discord=user), text)[1]
            them = re.compile(r"((yes|yeah|yep|yup)( sir)? )?((it|that)(('s| is) (him|her|them|right|the one)| is)|the same( one)?|he is|she is)")
            return self._ask(f"The nearest I can find on Discord is {shown}, username {user}. Is that {person.name}?", go,
                             answer=lambda said: go if them.fullmatch(re.sub(r"[^a-z' ]+", " ", normalize(said)).strip().replace("  ", " ")) else None,
                             about=f"A Discord message to {person.name} saying \"{text}\". You asked if {user} is them.")
        self._wrote(person, text)
        shown = d.open_chat(found[0][1])
        d.fill(text, replacing=self._typed.get(shown, ""))
        self._typed[shown] = text
        if person.discord:
            self._keep(person)
        about = f"A Discord message to {shown}, typed in the box of their chat and not sent, saying: {text}"

        def check() -> str:
            still = d.waiting(shown, text)
            if still:
                return self._ask("It's still in the box. Discord doesn't let me press send for you, so that Enter is yours.", check, about,
                                 answer=done)[1]
            if still is None:
                return f"I can't see your chat with {shown} just now, so I can't tell whether it went. If it's still in the box there, press Enter to send it."
            self._typed.pop(shown, None)
            self._did(person.name, "discord", True)
            self.went(person.name, str(text))
            return "Good, it's gone."

        def done(said: str):
            return check if re.fullmatch(r"(it's |i(?:'ve| have)? |that's |all )?(just )?(done|sent|pressed|hit|gone)( it| that| enter| send)?", normalize(said)) else None
        who = shown if shown.lower() == found[0][1].lower() else f"{shown}, username {found[0][1]}"
        asked = self._ask(f"It's in your Discord chat with {who}: {self.quoted(text)} Press Enter to send it.", check, about, answer=done, going=self._going("discord", person, shown, text))
        if self.can_wait and self.runner.later:
            def keep(at) -> str:
                said = self.runner.later.add_message("discord", person, text, at)
                return f"{said} The words are still in the box there, so don't press Enter now."
            self.runner.pending.keep = keep
        return asked


def make_messages(cfg, runner, notes=None) -> Messages | None:
    """From `messages:` in config.yaml. None when it is switched off."""
    o = cfg.raw.get("messages") or {}
    if not runner or not o.get("enabled", True):
        return None
    from .own_chrome import own_chrome

    contacts = Contacts(cfg.path(o.get("contacts_file", "./contacts.md")), notes, re.sub(r"\D", "", str(o.get("country_code", "") or "")))
    whatsapp = WhatsApp(own_chrome(cfg), drafts=cfg.path(cfg.codex.get("workspace", "./workspace")) / ".jarvis_whatsapp_drafts.json") if o.get("whatsapp", True) else None
    discord = Discord(runner.pc) if o.get("discord", True) else None
    imessage = MacMessages(marks=cfg.path(cfg.codex.get("workspace", "./workspace")) / ".jarvis_text_attempts") if IS_MAC and o.get("imessage", True) else None
    if not (whatsapp or discord or imessage):
        return None
    made = Messages(runner, contacts, whatsapp, discord, app_named(str(o.get("default", ""))) or "whatsapp", imessage)
    if whatsapp and o.get("read", True):
        from .chats import Chats

        made.chats = Chats(made)
        from .alerts import make_alerts

        made.chats.alerts = make_alerts(cfg, made.chats)
    return made
