"""The question in the user's own words, and the exact people it could go to on WhatsApp."""
from __future__ import annotations

import re
from dataclasses import dataclass

from .actions.pc import ActionError
from .conversation import unkept
from .gather import names_in
from .messages import Person, _spoken, named, same_contact

_LEAD = re.compile(r"(?:(?:hey )?jarvis[, ]+)?(?:(?:can|could|would) you )?(?:please )?ask\s+", re.I)
_WHERE = re.compile(r"\s+(?:on|via|over) what'?s ?app$", re.I)
_START = re.compile(r"\s+(?=(?:who|what|when|which|where|why|how|can|could|will|would|do|does|did|is|are|if|whether|should)\s)", re.I)
_LIST = re.compile(r"(?:the|my|our) (?:[\w'-]+ ){0,2}(?:[\w'-]+s|family|team|crew)", re.I)
_PEOPLE = re.compile(r"[\w][\w .,’'&-]*")
_OTHER = re.compile(r"\b(?:jarvis(?:es)?|claude|chat ?gpt|discord|e-?mail|projects?|bills?|outlook|teams|toddle)\b", re.I)
_UNSAFE = re.compile(r"[\x00-\x1f\u202a-\u202e\u2066-\u2069\ue000-\ue003]|\[\[")


@dataclass(frozen=True)
class Request:
    who: str
    words: str


def asked(text: str) -> Request | None:
    """Only lists. Keep the question intact, including its punctuation and capitalisation."""
    text = text.strip()
    lead = _LEAD.match(text)
    if not lead:
        return None
    rest = text[lead.end():]
    split = re.search(r"\s*:\s*", rest) or _START.search(rest)
    if not split:
        return None
    who = _WHERE.sub("", rest[:split.start()].strip(" ,"))
    words = rest[split.end():].strip()
    if not words or not _PEOPLE.fullmatch(who) or _OTHER.search(who):
        return None
    if not (_LIST.fullmatch(who) or re.search(r",|&|\band\b", who, re.I)):
        return None
    return Request(who, words)


def _names(text: str) -> list[str]:
    return names_in(re.sub(r"\s*(?:&|\bAND\b)\s*", " and ", text, flags=re.I))


def members(who: str, notes) -> tuple[str, ...]:
    """Read only an explicit definition. Notes.remember can store either order of 'the boys are ...'."""
    if _LIST.fullmatch(who) and not re.search(r"\band\b", who, re.I):
        label = re.escape(who)
        definition = re.compile(rf"{label}(?:\s*[:=-]\s*|\s+are\s+)(.+)|(.+?)\s+-\s+{label}", re.I)
        lines = notes.text().splitlines() if notes else []
        found = [m[1] or m[2] for line in lines if (m := definition.fullmatch(line.strip(" -*.")))]
        if len(found) != 1 or not _PEOPLE.fullmatch(found[0]):
            raise ActionError(f"I need a single list for {who}. Say “remember that {who} are” followed by their names, then ask again.")
        who = found[0]
    names = _names(who)
    if any(_LIST.fullmatch(n) for n in names):
        raise ActionError("Give me the individual names, or one list on its own.")
    if not 2 <= len(names) <= 10 or any(len(n.split()) > 5 for n in names):
        raise ActionError("Give me two to ten different people to ask. I haven't sent anything.")
    return tuple(names)


@dataclass(frozen=True)
class Contact:
    said: str          # the user's name for this person
    name: str          # in contacts.md, if there
    whatsapp: str      # the complete name that goes with this chat ID
    id: str
    phone: str = ""

    @property
    def label(self) -> str:
        both = self.name if self.name == self.whatsapp else f"{self.name} ({self.whatsapp})"
        return f"{both}, number ending {self.phone[-4:]}" if self.phone else both

    def matches(self, row: dict) -> bool:
        return not row["group"] and self.id == row["id"] and self.whatsapp == row["name"]


def choices(messages, who: str) -> tuple[Contact, ...]:
    """Unlike a single message, we need a stable private chat ID both to deduplicate and to follow the answer."""
    # A short definition in notes.md can itself be listed as a name ("Omar And Dad").
    known = [p for p in messages.contacts.find(who) if len(_names(p.name)) == 1]
    out = []
    for person in known or [Person(who)]:
        if person.unclear:
            raise ActionError("I need the number saved with its country code first. I haven't sent anything.")
        query = person.whatsapp or " ".join(_spoken(person.name))
        # Search by a saved number where possible. Never substitute a namesake for that number.
        if person.phone:
            _, rows, _ = messages.whatsapp.look([person.phone], lambda name, _: True)
            rows = [r for r in rows if r["id"] == person.phone + "@c.us" or
                    (r["id"].endswith("@lid") and (r["name"] == person.whatsapp if person.whatsapp else same_contact(r["name"], query)))]
        else:
            _, rows, _ = messages.whatsapp.look([query], named)
            if person.whatsapp:
                rows = [r for r in rows if r["name"] == person.whatsapp]
        people = [r for r in rows if not r["group"] and r["id"].endswith(("@lid", "@c.us"))]
        if not people or any(not r["group"] and r not in people for r in rows):
            raise ActionError(f"I can't verify a private WhatsApp chat for {unkept(person.name)}. I haven't sent anything.")
        for r in people:
            phone = person.phone
            if not phone and r["id"].endswith("@c.us") and sum(o["name"] == r["name"] for o in people) > 1:
                phone = r["id"].partition("@")[0]
            p = Contact(who, person.name if known else r["name"], r["name"], r["id"], phone)
            if not p.whatsapp or len(p.label) > 160 or _UNSAFE.search(p.label):
                raise ActionError("I can't read a contact name back safely. I haven't sent anything.")
            if p not in out:
                out.append(p)
    return tuple(out)


def changed(request: Request, text: str, people: tuple[Contact, ...]) -> Request | None:
    """Literal edits only. A new request goes through all the name checks again."""
    text = re.sub(r"^(?:yes|no)[, ]+(?:but )?", "", text.strip(), flags=re.I)
    if new := asked(text):
        return new
    m = re.fullmatch(r"(?:say|ask them|make (?:it|the question)|change (?:it|the question) to)[: ]+(.+?)(?: instead)?", text, re.I)
    if m:
        return Request(request.who, m[1])
    m = re.fullmatch(r"(?:change|replace|swap) (.+?) (?:to|with|for) (.+)", text, re.I)
    instead = re.fullmatch(r"(?:ask |use )?(.+?) instead of (.+)", text, re.I)
    if not m and not instead:
        return None
    old, new = m.groups() if m else (instead[2], instead[1])
    names = [p.said for p in people]
    which = [i for i, p in enumerate(people) if old.casefold() in {s.casefold() for s in (p.said, p.name, p.whatsapp)}]
    word = re.compile(rf"(?<!\w){re.escape(old)}(?!\w)", re.I)
    if len(which) == 1 and not word.search(request.words) and _PEOPLE.fullmatch(new):
        names[which[0]] = new
        return Request(", ".join(names), request.words)
    if not which and len(word.findall(request.words)) == 1:
        return Request(request.who, word.sub(lambda _: new, request.words))
    return None
