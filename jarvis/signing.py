"""The name at the end of an email: the user's own, in the form they asked for.

Models sometimes sign with a name from the ChatGPT or Outlook account, so a name is only used if it
is in config.yaml or the notes, or the user said it. "Put my full name, Sam Smith, at the end" is
remembered in notes.md, so it holds for later emails too."""
from __future__ import annotations

import re

SIGNOFFS = (r"best|best regards|best wishes|kind regards|regards|warm regards|warmly|many thanks|thanks|"
            r"thanks again|thank you|cheers|sincerely|yours sincerely|yours faithfully|yours|all the best|"
            r"take care|speak soon|talk soon|see you soon|see you")
_SIGNOFF_LINE = re.compile(rf"^\s*({SIGNOFFS})\s*[,!.]?\s*(.*?)\s*$", re.IGNORECASE)
_NAME_LINE = re.compile(r"(?:[A-Z][\w'.-]*)(?: [A-Z][\w'.-]*){0,2}")  # "Mo", "MoSalem", "Mohammed Ali"


def _signoff_at(line: str) -> str | None:
    """ "Best," / "Thanks, MoSalem" -> "Best," / "Thanks,"; None if the line isn't a sign-off."""
    m = _SIGNOFF_LINE.match(line)
    if not m or (m.group(2) and not _NAME_LINE.fullmatch(m.group(2))):
        return None
    word = m.group(1)
    return word[0].upper() + word[1:] + ","


def sign(body: str, name: str = "", keep=None) -> str:
    """Make an email end "Sign-off,\n<name>" with the user's own name, whatever the model wrote.

    Models sometimes sign with a name from the ChatGPT or Outlook account (a nickname or a
    misspelling). Anything after the sign-off is replaced by `name`, or dropped if there is no
    name to use. keep(line), if given, says which other lines there the user asked for."""
    lines = (body or "").rstrip().splitlines()
    name, extra = (name or "").strip(), []
    for i in range(len(lines) - 1, max(-1, len(lines) - 5), -1):
        word = _signoff_at(lines[i])
        if word:
            extra = [l.strip() for l in lines[i + 1:] if keep and _flat(l) != _flat(name) and keep(l)]
            lines = lines[:i] + [word]
            break
    else:
        if not name:
            return "\n".join(lines)
        lines += ["", "Best,"]
    if name:
        lines.append(name)
    return "\n".join(lines + extra)


def name_after_signoff(body: str) -> str:
    """The name the model put at the end of an email, if it did."""
    lines = (body or "").rstrip().splitlines()
    for i in range(len(lines) - 1, max(-1, len(lines) - 5), -1):
        if _signoff_at(lines[i]):
            m = _SIGNOFF_LINE.match(lines[i])
            name = m.group(2) or next((l.strip() for l in lines[i + 1:] if l.strip()), "")
            return name if _NAME_LINE.fullmatch(name) else ""
    return ""


def fix_signoffs(text: str, name: str) -> str:
    """For free text that may hold an email among other lines (the writing route): wherever a
    sign-off is followed by a name, make that name `name`. Adds nothing new."""
    name = (name or "").strip()
    if not name:
        return text
    lines = text.split("\n")
    out, i = [], 0
    while i < len(lines):
        word = _signoff_at(lines[i])
        if word:
            m = _SIGNOFF_LINE.match(lines[i])
            nxt = lines[i + 1].strip() if i + 1 < len(lines) else ""
            if m.group(2):  # "Thanks, MoSalem"
                out.append(f"{word} {name}"); i += 1; continue
            if nxt and _NAME_LINE.fullmatch(nxt) and not _signoff_at(nxt):
                out += [lines[i], name]; i += 2; continue
        out.append(lines[i]); i += 1
    return "\n".join(out)


def _flat(text: str) -> str:
    return " ".join(re.sub(r"[^\w ]+", " ", str(text or "").casefold().replace("_", " ")).split())


def _within(part: str, whole: str) -> bool:
    return bool(_flat(part)) and f" {_flat(part)} " in f" {_flat(whole)} "


# "Always sign my emails Mo", as opposed to a name for just this one.
_LASTING = re.compile(r"\b(always|from now on|every e-?mail|(all )?my e-?mails|in future|every time)\b", re.IGNORECASE)


class Signer:
    def __init__(self, real_name: str = ""):
        self.real_name = (real_name or "").strip()
        self.notes = None  # a Notes, set by Brain
        self.said = lambda: ""  # everything the user has said lately, set by Brain
        self._once = ""  # a name for the email being written only

    def name(self) -> str:
        """What emails are signed with."""
        return self._once or (self.notes.signature() if self.notes else "") or self.real_name

    def new_email(self):
        self._once = ""

    def asked_for(self, text: str) -> bool:
        return _within(text, self.said())

    def hear(self, name: str, request: str = "", to: str = ""):
        """The model says the user wants emails signed `name`: use it if they really said it."""
        name = re.sub(r"\s+", " ", name or "").strip(" ,.\"'")
        if not name or len(name.split()) > 5 or _within(name, to) or not (self.asked_for(name) or _flat(name) == _flat(self.real_name)):
            return
        if name.islower():
            name = name.title()
        lasting = _within(self.real_name, name) if self.real_name else bool(self.notes)
        if self.notes and (lasting or _LASTING.search(request)):
            self._once = ""
            if name != self.name():
                self.notes.set_signature(name)
        else:
            self._once = name

    def sign(self, body: str, to: str = "", request: str = "") -> str:
        """The email ending with the user's name. A fuller form of it that they gave, and the model
        wrote, is taken up even if the model didn't point it out."""
        wrote = name_after_signoff(body)
        if wrote and self.real_name and _within(self.real_name, wrote) and _flat(wrote) != _flat(self.real_name) \
                and not _within(wrote, to):
            self.hear(wrote, request)
        name = self.name()
        return sign(body, name, keep=lambda line: self.asked_for(line) and not _within(line, to) and not _within(line, name))

    def fix(self, text: str) -> str:
        """The same for free text that may hold an email (the writing route)."""
        lines = text.split("\n")
        for w in dict.fromkeys(name_after_signoff("\n".join(lines[i:i + 2])) for i in range(len(lines))):
            if w and self.real_name and _within(self.real_name, w) and _flat(w) != _flat(self.real_name):
                self.hear(w)
        return fix_signoffs(text, self.name())
