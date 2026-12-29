""" "What did you hear?" and "that's not what I said": the words he heard, what he did with them, and the right ones instead.

"Open team." opened Teams. "That's not what I said." "I heard “open team”, and I opened Teams. What did you say?" "Open Steam."
That is then a request like any other: whatever it sends, buys or deletes is asked about again, and nothing that has gone goes a second time.
"That's not what I said, I said open Steam" does it in one go.

- A question of his that came of the wrong words is dropped, so that a later "yes" or "send it" can't be taken for it.
- What was misheard is learned where the two sound alike and only speech is ever changed by it: a person's name goes to heard_names.py; a word that
  was heard as a name of something ("Todel", with its capital) is put right wherever it is heard so; anything else ("open team") only when the very same sentence is heard
  again. "No, I said open team" takes it back.
- What was said last is held in memory only. What was learned is kept in the workspace on this computer, and is never put in a prompt.
"""
from __future__ import annotations

import json
import re
import threading
import time
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from pathlib import Path

from .notes import COMMON, PLACES, _letters, _similar
from .plain_words import WORDS
from .secrets_out import without_secrets

LATELY = 300        # seconds a request can still be asked about
ASKED = 60          # seconds "What did you say?" stays open
ALIKE = 0.5         # how near two words sound for one to have been misheard as the other
SAME_REQUEST = 0.6  # how near "no, I said ..." is to what was heard, when it isn't said that it was misheard
MOST, LONGEST = 200, 14  # things learned; words of a sentence that is

_LEAD = r"(?:(?:no|nope|nah|sorry|wait|hey|jarvis|sir|but|oh|well|hang on|hold on)\b[\s,.!-]*)*"
_NOT_IT = (r"(?:(?:that|this|it)(?:'s| is| was|s)?(?: not|n't| isn't| wasn't)(?: at all)? what i (?:just )?(?:said|asked(?: for)?|told you)|(?:that|this) (?:isn't|wasn't|is not|was not) what i (?:just )?(?:said|asked(?: for)?|told you)|"
           r"i (?:didn't|did not|never) (?:say|said|ask for) (?:that|this)|you(?:'ve| have)? (?:misheard|heard) (?:me|that|it) ?(?:wrong|wrongly)?|you misheard|you got (?:me|that) wrong)")
_WHAT = re.compile(rf"{_LEAD}(?:what (?:did|do|have) you (?:just |actually |think you )*hear(?:d)?(?: me say| from me| me saying)?|what (?:did|do) you think i (?:just )?said|(?:show|tell) me what you (?:just )?heard|what was it you heard)", re.I)
_WRONG = re.compile(rf"{_LEAD}{_NOT_IT}", re.I)
_INSTEAD = re.compile(rf"(?P<lead>{_LEAD}(?:(?P<wrong>{_NOT_IT})(?:\s*[,.;:!-]+\s*|\s+(?=(?:no|sorry|but|what i|i|it was|it's)\b)))?{_LEAD}(?P<said>(?:what )?i (?:actually |really )?said(?: was)?|i was saying|it was|it's)?[\s,:]*)(?P<right>.+)", re.I | re.S)
_ABOUT_IT = re.compile(r"\b(?:it|that|this|them|instead)\b", re.I)
_LEFT = re.compile(rf"{_LEAD}(?:never ?mind|forget (?:it|that|about it)|nothing|leave it|it doesn't matter|doesn't matter|don't worry(?: about it)?|no|stop|cancel)(?: (?:it|that|then|thanks|sir|jarvis))*", re.I)


def _plain(text: str) -> str:
    return " ".join(re.sub(r"[.!?]+$", "", text.replace("’", "'").strip()).split())


def misheard(text: str) -> bool:
    """Whether this says that he heard the last request wrong, whatever comes after it."""
    m = _INSTEAD.fullmatch(text.replace("’", "'").strip())
    return bool(_WRONG.fullmatch(_plain(text)) or m and m["wrong"])


def _key(text: str) -> str:
    return " ".join(re.findall(r"[^\W_]+(?:'\w+)?", text.replace("’", "'").lower()))


@dataclass
class Heard:
    raw: str        # what speech recognition wrote, or what was typed
    text: str       # the same with names and the like put right
    did: list = field(default_factory=list)  # finishes "I ...", for each thing done
    spoken: bool = True
    began: float = 0.0
    at: float = 0.0
    back: bool = False  # it can be undone


class WhatHeard:
    def __init__(self, path: Path | None = None, names=None, runner=None, user: str = "sir", clock=time.time):
        """names: heard_names.py, which learns people's names. runner: the ActionRunner, for the question that waits."""
        self.path, self.names, self.runner, self.user, self.clock = path, names, runner, user, clock
        self.last: Heard | None = None
        self.card: dict | None = None
        self.learned: dict[str, str] = {}    # an unusual word -> what it was
        self.sentences: dict[str, str] = {}  # a whole sentence, as _key has it -> what it was
        self._asked = 0.0                    # when he asked what was really said
        self._lock = threading.RLock()
        try:
            saved = json.loads(path.read_text(encoding="utf-8")) if path else {}
            for into, part in ((self.learned, "words"), (self.sentences, "sentences")):
                into.update({k: v for k, v in (saved.get(part) or {}).items() if isinstance(k, str) and isinstance(v, str)})
        except (OSError, ValueError, AttributeError):
            pass

    # ---------- using what was learned ----------
    def fix(self, text: str) -> str:
        """Speech recognition's text with what was learned put right."""
        with self._lock:
            if not (self.learned or self.sentences) or self._takes_back(text):
                return text
            if whole := self.sentences.get(_key(text)):
                return whole
            for wrong, right in self.learned.items():
                text = re.sub(self._alone(wrong), lambda m: right if m[0][0].isupper() else m[0], text, flags=re.I)
            return text

    @staticmethod
    def _alone(word: str) -> str:
        return rf"(?<=[\w,;:] )(?<!['-]){re.escape(word)}(?![\w-])"

    def _takes_back(self, text: str) -> bool:
        """Whether this is "no, I said open team", of what has just been turned into something else."""
        return bool(self._recent() and self.last.raw != self.last.text and self._right_words(text) and _key(self._right_words(text)[0]) == _key(self.last.raw))

    # ---------- what was heard ----------
    def note(self, raw: str, text: str, did: list[str], spoken: bool = True, began: float = 0.0, back: bool = False):
        """A request was answered."""
        self.last = Heard(raw, text, did, spoken, began or self.clock(), self.clock(), back)

    def forget_turn(self):
        """Forget the conversation without removing separately learned corrections."""
        self.last = self.card = None
        self._asked = 0.0

    def _recent(self) -> bool:
        return self.last is not None and self.clock() - self.last.at < LATELY

    def asking(self) -> bool:
        return bool(self._asked) and self.clock() - self._asked < ASKED

    def answers(self, text: str) -> bool:
        """Whether this, heard with nobody calling him, is for him."""
        return self.asking() or self._recent() and bool(_WHAT.fullmatch(_plain(text)) or _WRONG.fullmatch(_plain(text)))

    def handle(self, text: str) -> str | None:
        """ "What did you hear?", "that's not what I said", and "never mind" to his question."""
        self.card, t = None, _plain(text)
        if self.asking() and _LEFT.fullmatch(t):
            self._asked = 0.0
            return f"Very well, {self.user}."
        wrong = _WRONG.fullmatch(t)
        if not wrong and not _WHAT.fullmatch(t):
            return None
        if not self._recent():
            return f"I haven't heard anything from you just now, {self.user}. What was it?" if wrong else f"Nothing just now, {self.user}."
        h = self.last
        lines = [f"I heard: “{h.raw}”"] + ([f"I took it as: “{h.text}”"] if _key(h.raw) != _key(h.text) else []) + [f"I {d}" for d in h.did or ["answered that, and did nothing else"]]
        self.card = {"title": "What I heard", "text": "\n".join(f"- {x}" for x in lines), "key": "what_heard"}
        took = f", which I took as “{h.text}”" if _key(h.raw) != _key(h.text) else ""
        said = f"I {'heard' if h.spoken else 'read'} “{h.raw}”{took}, and I {_and(h.did[:3]) or 'answered that'}."
        if not wrong:
            return said
        dropped = self._drop_question()
        self._asked = self.clock()
        said += " I have dropped what I asked you, and nothing was sent." if dropped == "sent" else " I have dropped what I asked you." if dropped else ""
        return f"{said} Say “undo that” if you want it taken back. What did you say?" if h.back and not dropped else f"{said} What did you say?"

    def _drop_question(self) -> str:
        """Let go of the question that came of the wrong words. One they only changed ("send it to Madam") stays, for the right change, but
        a stray yes no longer answers it."""
        r = self.runner
        if not r or not r.awaiting() or not self.last or r.pending.asked < self.last.began:
            return ""
        if _ABOUT_IT.search(self.last.raw):
            r.pending.parked = True
            return ""
        sends = r.pending.sending
        r._drop_pending()
        return "sent" if sends else "asked"

    # ---------- the right words ----------
    def _right_words(self, text: str) -> tuple[str, bool] | None:
        """(what they say they said, whether they said that he had it wrong), or None."""
        m = _INSTEAD.fullmatch(text.replace("’", "'").strip())
        if not m or not (m["wrong"] or m["said"]) or m["said"] and re.match(r"it", m["said"], re.I) and not m["wrong"]:
            return None
        right = re.sub(r",? (?:and )?not (?:“[^”]*”|\"[^\"]*\"|[\w' ]{1,40})[.!]*$", "", m["right"].strip(" ,\"“”"))
        return (right, bool(m["wrong"])) if right else None

    def put_right(self, text: str) -> tuple[str, str]:
        """(the request to go on with, what to say of what was learned). The text as it came when it corrects nothing."""
        if not self._recent():
            return text, ""
        from .actions.yes_no import confirm_reply

        got = self._right_words(text)
        if got and confirm_reply(got[0]):
            return text, ""  # "I said yes" is weighed like any other yes
        if self.asking():
            if self.handles(text) or confirm_reply(text):
                return text, ""
            right = got[0] if got else re.sub(rf"^{_LEAD}", "", text.strip(), flags=re.I) or text
        elif got:
            right, plainly = got
            near = SequenceMatcher(None, _key(self.last.raw), _key(right)).ratio()
            if len(right.split()) < 2 or not plainly and (near < SAME_REQUEST or self.runner and self.runner.awaiting() and _ABOUT_IT.search(right)):
                return text, ""  # "no, I said Abbas" and "I said six" change one thing in it, which others see to
        else:
            return text, ""
        self._asked = 0.0
        self._drop_question()
        right = right[:1].upper() + right[1:]
        return right, self.learn(self.last, right)

    def handles(self, text: str) -> bool:
        t = _plain(text)
        return bool(_LEFT.fullmatch(t) or _WHAT.fullmatch(t) or _WRONG.fullmatch(t))

    def learn(self, h: Heard, right: str) -> str:
        """Learn from the two sentences what was misheard, if it was. What to say of it."""
        from .actions.yes_no import confirm_reply

        if not h.spoken or _key(h.raw) == _key(right):
            if h.spoken and _key(h.raw) != _key(h.text):  # he had changed it, wrongly
                return self._unlearn(h)
            return ""
        a, b = (re.findall(r"[\w'’-]+", x) for x in (h.raw, right))
        if without_secrets(right) != right or not 2 <= len(a) <= LONGEST or len(b) > LONGEST or confirm_reply(h.raw) or confirm_reply(right):
            return ""
        parts = [p for p in SequenceMatcher(None, [w.lower() for w in a], [w.lower() for w in b], autojunk=False).get_opcodes() if p[0] != "equal"]
        if len(parts) != 1 or parts[0][0] != "replace":
            return ""
        _, i, j, k, n = parts[0]
        wrong, meant = " ".join(a[i:j]), " ".join(b[k:n])
        if j - i > 3 or n - k > 3 or _similar(wrong, meant) < ALIKE:
            return ""  # they changed their mind, or it was heard so badly that it won't be heard like that again
        if self.names and any(meant.lower() == p.lower() for p in self.names._people()):
            return self.names.correct(f"No, I said {meant}") or ""
        with self._lock:
            if j - i == 1 and i and wrong[0].isupper() and len(_letters(wrong)) >= 4 and _letters(wrong) not in WORDS and _letters(wrong) not in COMMON | PLACES and not (self.names and self.names._known(wrong)):
                self.learned.pop(wrong.lower(), None)
                self.learned[wrong.lower()] = meant
            else:
                self.sentences.pop(_key(h.raw), None)
                self.sentences[_key(h.raw)] = right
            self._save()
        return f"{meant[:1].upper()}{meant[1:]}. I'll know next time."

    def _unlearn(self, h: Heard) -> str:
        with self._lock:
            gone = self.sentences.pop(_key(h.raw), None)
            for w in [w for w in self.learned if re.search(self._alone(w), h.raw, re.I)]:
                gone = self.learned.pop(w)
            if gone:
                self._save()
        return "I won't change that again." if gone else ""

    def rows(self) -> list[tuple[str, str]]:
        return [(f"word {k}", f"“{k}” is {v}") for k, v in self.learned.items()] + [(f"sentence {k}", f"“{k}” is “{v}”") for k, v in self.sentences.items()]

    def drop(self, keys):
        with self._lock:
            for k in keys:
                kind, _, what = k.partition(" ")
                (self.learned if kind == "word" else self.sentences).pop(what, None)
            self._save()

    def _save(self):
        for kept in (self.learned, self.sentences):
            for k in list(kept)[:-MOST]:
                del kept[k]
        if not self.path:
            return
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            new = self.path.with_suffix(".tmp")
            new.write_text(json.dumps({"words": self.learned, "sentences": self.sentences}, indent=1, ensure_ascii=False), encoding="utf-8")
            new.replace(self.path)
        except OSError:
            pass  # still remembered until he's closed


def _and(items: list[str]) -> str:
    return f"{', '.join(items[:-1])} and {items[-1]}" if len(items) > 1 else "".join(items)


def done(entry: dict, deeds: list) -> list[str]:
    """What an exchange came to, each to finish "I ...". deeds: what was written down for it (deeds.py), which says it best."""
    from .actions.runner import Action
    from .actions.steps import label

    if deeds:
        return [d.did for d in deeds]
    out = []
    for s in entry.get("steps") or []:
        a = Action.from_dict({k: s[k] for k in ("tool", "target", "text", "to", "subject", "count") if k in s}) if isinstance(s, dict) and s.get("tool") else None
        if a:
            what = label(a)
            out.append(f"tried to {what}, which didn't work" if s.get("error") else f"asked you before I {what}" if s.get("result") == "ask" else f"went to {what}")
    return out


def what_came_of_it(entry: dict, deeds, before: str) -> tuple[list[str], bool]:
    """(what he did, whether it can be undone). before: the group of the request before it."""
    group = getattr(deeds, "group", "")
    mine = [d for d in deeds.items if d.group == group and not d.undone] if group and group != before else []
    return done(entry, mine), any(d.how and not d.small for d in mine)


def make_what_heard(cfg, names=None, runner=None, keep: bool = True) -> WhatHeard | None:
    """From `what_heard:` in config.yaml. keep: also between runs."""
    if not (cfg.raw.get("what_heard") or {}).get("enabled", True):
        return None
    path = cfg.path(cfg.codex.get("workspace", "./workspace")) / ".jarvis_heard_words.json" if keep else None
    return WhatHeard(path, names, runner, str(cfg.raw.get("user_name", "sir")))
