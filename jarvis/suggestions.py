"""Jarvis suggesting improvements to himself: "Might I suggest this to the Jarvis project, sir?"

After each exchange, after() looks for signs that he got something wrong or got in the way: an unexpected
error, a complaint ("why do I have to say that?"), the user losing patience, himself going round in circles,
the same request again, a correction, "I can't". A crash, a complaint or a loop is enough by itself; the milder
signs take two within a few minutes. He then offers, once, and a yes sends the project a report. After a no he
leaves it for a good while, as being asked again is the last thing someone annoyed with him needs.

The report is only what happened, taken from the exchanges themselves: what was heard, what he did and
what he answered. No model writes it, so there is no guess at the cause to mislead whoever fixes it.
Spotting trouble needs no model call either. Nothing leaves the PC without a yes.

That is for a copy linked to its own project. One without, as a friend's is, reports to the public GitHub page instead: reports.py.
"""
from __future__ import annotations

import re
import time
from collections import deque
from dataclasses import dataclass, field
from difflib import SequenceMatcher

from .actions.pc import ActionError
from .actions.runner import _LEAD, confirm_reply, quick_actions
from .personality import choose

WINDOW = 300            # seconds in which signs of trouble add up
OFFER_SECONDS = 120     # how long a "yes" still answers the offer
AFTER_NO = 2 * 3600     # no other offer for this long once one was turned down
ENOUGH = 2
MAX_EXCHANGES = 6
MAX_CHARS = 400         # of each thing said, in the report

OFFERS = ["Might I suggest this to the {project} project, {user}?",
          "Shall I suggest a fix for this to the {project} project, {user}?",
          "Might I pass this on to the {project} project, {user}, so it can be improved?"]
LATE = "Might I suggest a fix for that earlier trouble to the {project} project, {user}?"

FED_UP, LOOPING = "The user lost patience with me.", "I kept saying the same thing."

# Each is looked for at the start of a sentence or clause, so "write to Sam that you didn't come" isn't one.
_COMPLAINT = re.compile(
    r"why (can't|cannot|won't|didn't|aren't) you|why do you (keep|always|never)|why (do|did|should) i (have|need) to|"
    r"i shouldn't have to|(that's|that is|that was) not what i|i (didn't|never) (say|said|ask|asked) (for )?(that|you)|"
    r"i('ve| have)? (already|just) (told|said|asked)|you('re| are) not (listening|working|helping)|"
    r"you (didn't|did not|still haven't|haven't) (do|send|hear|listen|open|answer|get|understand|finish|change|add)|"
    r"you (keep|misheard|got (it|that) wrong|always get)|"
    r"(this|that|you)('s| is|'re| are) (so |really |very )?(broken|annoying|frustrating|ridiculous|useless)")
# Out of patience with him. Said to him, it is enough by itself; let out in general, it may be about a game or the homework.
_FED_UP = re.compile(
    r"(?:how (?:many times|often) (?:do|must|will|did|have|am|should) i|for the (?:second|third|fourth|fifth|tenth|hundredth|last|millionth) time)\b|what(?:'s| is| the \w+ is) wrong with you|"
    r"are you (?:even listening|deaf|stupid|dumb|broken(?! up)|kidding me|serious(?:ly)? (?:right now|asking))|(?:god |man |bro |wow )?you(?:'re| are) (?:so |really |such |actually )*(?:a |an )?(?:stupid|dumb|useless|annoying|frustrating|idiot|broken|hopeless|terrible|no help)\b|"
    r"(?:stupid|dumb|useless|bloody|damn|fucking) (?:jarvis|thing|assistant|robot|bot|ai)$|i give up(?: on you)?$|(?:stop|quit) (?:repeating yourself|saying that|saying the same thing|asking me that)|"
    r"you(?:'re| are) (?:repeating yourself|going (?:round )?in circles|stuck|looping|in a loop)|you (?:just|already) said that|you(?:'ve| have) (?:just |already )?said that|(?:fuck|screw) you\b")
_HUFF = re.compile(r"(?:oh )?(?:ugh+|argh+|my god|for (?:god|goodness|heaven|christ|fuck)'?s? ?'?s?'? sake|jesus(?: christ)?|come on|wtf|what the (?:hell|fuck|heck)|damn it|dammit|bloody hell|fuck(?:'s sake| this)?|forget it|no no no|seriously)(?: (?:jarvis|man|bro|dude))?$")
_CORRECTION = re.compile(r"i (meant|said) |not that\b|(that's|that is|it's) (wrong|not right|not it)\b|"
                         r"(that|it|this) (didn't|doesn't|isn't|did not|does not|is not) (work|working|right)\b")
_CANT = re.compile(r"\bi(?:'m afraid i)? (can't|cannot|couldn't)\b|\bi(?:'m| am) (unable|not able|not sure how) to\b|"
                   r"\bi have no (tool|way)\b|\bi don't know how to\b|didn't quite manage")

# "Suggest that to the project", "report this problem": asked for outright.
_ASKED = re.compile(
    r"(?:(?:i|i've|i have) (?:(?:just|already) )?(?:told|asked) you to |i (?:said|meant) (?:to )?)?(?:"
    r"(suggest|report|flag|pass on|raise)( (this|that|it|a fix|an improvement|the problem|a problem|(this|that) (problem|bug|issue)))"
    r"( on)?( (to|with|in|for) (the |your |my )?((?P<which>\w+) )?(project|project chat|chat)| to (?P<who>\w+))?|"
    r"(pass|send) (this|that|it) on to (the |your |my )?(\w+ )?project( chat)?|"
    r"(send|take|give) (this|the|our) (chat|chat ?log|log|conversation)( \w+){0,2} to (the |your |my )?(\w+ )?project\b.*)"
    r"(?: (?:now|right now|right away|already|again|for me|as soon as .+|the (?:second|moment|minute) .+|when(?:ever)? you can))?")
_TOLD_YOU = re.compile(r"(?:i|i've|i have) (?:(?:just|already) )?(?:told|asked) you to |i (?:said|meant) ")
# "Pass it on", as it is sometimes heard. Only straight after he offered to, and not with "already", "just" or "myself" in it.
_PASS_IT_ON = re.compile(r"(?:(?:yes|yeah|ok|okay|sure|and|please|i) )*(?:pass (?:it|this|that)|(?:passed|past) it) on(?: (?:please|then|now|sir|jarvis))*")

_WISH = re.compile(r"(?!.*\b(?:want|need) you to (?:understand|listen|hear|know|stop)\b)\b(?:should|want|need|needs|make|add|let|instead|so that|be able)\b.*\w+ \w+")
_YES_TOO = {"please", "please do", "yes please do", "by all means", "you may", "yes you may", "be my guest", "go on",
            "go on then", "suggest it", "suggest that", "if you like", "if you want", "why not"}
_NO_TOO = {"not now", "don't bother", "later", "maybe later", "not this time"}
_SUGGEST = re.compile(r"\b(?:suggest|report|pass|share)(?: (?:it|this|that))?(?: on)?\b")  # all of them mean "send it"
# Said when he goes on talking instead of doing. A report can't be taken back, so this is about what they asked for, not a yes to one.
_THEIR_REQUEST = re.compile(r"(?:(?:please|just|now|then|jarvis|can you|could you|will you|would you|you|go and) )*(?:do|fix) (?:it|that|this)(?: (?:for me|please|now|then|already|jarvis|sir))*")
_TO_THEM = re.compile(r" (?:to|with) (?:them|claude|(?:the |that |this |my )?(?:jarvis |claude )?(?:project|chat))\b")
_AND_SAY = re.compile(r"^(?:yes|yeah|yep|sure|ok|okay|go ahead|please)\b[, ]*(?:(?:please|and|but|also|do)[, ]+)*"
                      r"(?:say|mention|add|include|tell them|ask them|let them know)(?: that| to)? (?P<more>.+)$", re.IGNORECASE)
_PREVIEW = re.compile(r"(suggest |send |report )?what( exactly)?|what (exactly )?(would|will|are|do) you .*"
                      r"(say|send|suggest|report|tell)\w*( them| it| there| exactly)*|show me( it| that| first| the suggestion)*|"
                      r"read it( out| to me)*")

# Failures an improvement to Jarvis wouldn't help with: a usage limit, being signed out, a slow answer.
_NOT_HIS_FAULT = {"offline", "down", "limit", "login", "missing", "timeout"}
# What these answer with is read out of the user's mailbox or calendar, so it stays out of the report.
_PRIVATE = {"email_unread", "email_search", "email_read", "calendar", "whatsapp_read", "whatsapp_file", "reply_owed", "reply_ideas", "inbox_sort", "person_brief", "find_time", "get_answer", "busy_replies", "hands_free"}


def going_round(reply: str) -> bool:
    """Whether he says one thing over and over inside a single answer."""
    said = [_words(p) for p in re.split(r"(?<=[.!?])\s+|\n+", reply)]
    return any(len(a.split()) > 3 and a == b == c for a, b, c in zip(said, said[1:], said[2:]))


def alike(a: str, b: str) -> bool:
    a, b = _words(a), _words(b)
    return len(a.split()) > 3 and len(b.split()) > 3 and SequenceMatcher(None, a, b).ratio() > 0.9


def _words(text: str) -> str:
    return " ".join(re.sub(r"[^a-z0-9' ]+", " ", text.lower().replace("’", "'")).split())


def _clip(text: str) -> str:
    text = " ".join(str(text).split())
    return text if len(text) <= MAX_CHARS else text[:MAX_CHARS].rstrip() + "..."


@dataclass
class Trouble:
    at: float
    weight: int
    what: str     # for the report, in Jarvis's words
    key: str = ""  # an unexpected error, so the same one isn't offered twice
    n: int = 0     # the exchange it was in


@dataclass
class Offer:
    report: str
    why: list[str]
    count: int
    expires: float


@dataclass
class Exchange:
    at: float
    entry: dict = field(default_factory=dict)
    n: int = 0  # counts up from 1; times can be equal on Windows


def complained(text: str, worked: bool) -> tuple[int, str] | None:
    """The sign alone, without making or offering a report."""
    clauses = [_LEAD.sub("", c.strip()) for c in re.split(r"[.?!,;]+", text.lower().replace("’", "'"))]
    if any(_COMPLAINT.match(c) for c in clauses):
        return 2, "The user complained about how I handled it."
    if any(_FED_UP.match(c) for c in clauses):
        return 2, FED_UP
    if any(_HUFF.fullmatch(c) for c in clauses):
        return 1, FED_UP
    if not worked and any(_CORRECTION.match(c) for c in clauses):
        return 1, "The user had to correct me."


def asked_again(text: str, last: Exchange, now: float) -> bool:
    said = _words(text)
    return (now - last.at < 120 and len(said.split()) > 2 and not last.entry.get("local")
            and last.entry.get("error_kind") not in _NOT_HIS_FAULT and SequenceMatcher(None, said, _words(str(last.entry.get("text", "")))).ratio() > 0.8)


class Suggestions:
    offers, late = OFFERS, LATE

    def __init__(self, projects, project: str, *, assistant: str = "Jarvis", user: str = "sir",
                 wait_minutes: float = 10, log=None):
        self.projects, self.project = projects, project
        self.assistant, self.user, self.log = assistant, user, log
        self.wait = wait_minutes * 60
        self.stage = None  # the HUD's Stage, to show what would be sent
        self.offer: Offer | None = None
        self._count = 0  # exchanges so far
        self._recent: deque[Exchange] = deque(maxlen=MAX_EXCHANGES)
        self._troubles: list[Trouble] = []
        self._quiet_until = 0.0
        self._offered: set[str] = set()

    # --- noticing ------------------------------------------------------------
    def after(self, entry: dict, hold: bool = False) -> str | None:
        """Take in a finished exchange (its debug-log entry). Returns an offer to say, or None.
        hold: this isn't the moment (another question is waiting, say); it can be made after the next one."""
        if entry.get("local") in ("suggestion", "quiz", "leave", "debate", "presenting", "partner", "council", "chess", "mind_map", "paper_scan"):  # an answer like "it's wrong" is no complaint
            return None
        now = time.time()
        self._count += 1
        new = self._signs(entry, now)
        self._recent.append(Exchange(now, dict(entry), self._count))
        self._troubles = [t for t in self._troubles if now - t.at < WINDOW] + new
        if sum(t.weight for t in self._troubles) < ENOUGH or now < self._quiet_until:
            return None
        if hold or "?" in str(entry.get("reply", "")):
            return None  # one question at a time
        self._make(self._troubles[0].n, [t.what for t in self._troubles])
        self._offered.update(t.key for t in self._troubles if t.key)
        self._troubles, self._quiet_until = [], now + self.wait
        said = choose(self.offers) if new else self.late
        return said.format(project=self.project, user=self.user)

    def _signs(self, entry: dict, now: float) -> list[Trouble]:
        found: list[Trouble] = []
        if entry.get("error_kind") in _NOT_HIS_FAULT:
            return found
        if entry.get("not_for_me"):
            return found  # they were talking to someone else

        def add(weight: int, what: str, key: str = ""):
            if not key or key not in self._offered:
                found.append(Trouble(now, weight, what, key, self._count))

        text, local = str(entry.get("text", "")), entry.get("local")
        steps = [s for s in entry.get("steps") or [] if isinstance(s, dict)]
        worked = any(s.get("result") and not s.get("error") for s in steps)
        for s in steps:
            error = s.get("error")
            if not error or str(s.get("tool", "")).startswith("project_"):
                continue  # a project that can't be reached can't be told so either
            name = str(s.get("tool", "that")).replace("_", " ")
            if s.get("traceback"):
                add(2, f"Something I did failed unexpectedly ({name}).", f"{name}: {error}")
            else:
                add(1, f"I couldn't do what was asked ({name}).")
        if entry.get("error"):
            if entry.get("error_kind"):
                add(1, "The model I asked failed to answer.")
            else:
                add(2, "I hit an unexpected error while answering.", str(entry["error"]))

        if complaint := complained(text, worked):
            add(*complaint)
        again = self._said_again(entry, worked, now)
        if again:
            add(again, LOOPING)
        if local:
            return found  # done or answered on the PC: asking for "volume up" twice is no sign of trouble
        if not worked and self._recent and asked_again(text, self._recent[-1], now):
            add(1, "The user had to ask for the same thing again.")
        if not steps and _CANT.search(str(entry.get("reply", "")).lower().replace("’", "'")):
            add(1, "I said I couldn't do something.")
        return found

    def _said_again(self, entry: dict, worked: bool, now: float) -> int:
        """How bad a sign it is that he has said this before. "Volume up." twice is no loop: he did it twice."""
        reply = str(entry.get("reply", ""))
        if going_round(reply):
            return 2
        before = [x.entry for x in self._recent if now - x.at < WINDOW and x.entry.get("reply")]
        if worked or not before or not alike(reply, before[-1]["reply"]):
            return 0
        if len(before) > 1 and alike(reply, before[-2]["reply"]):
            return 2
        return 0 if entry.get("local") else 1

    # --- offering ------------------------------------------------------------
    def _make(self, since: int, why: list[str]):
        """Write the report: the exchanges from just before the trouble began."""
        all_ = list(self._recent)
        first = next((i for i, x in enumerate(all_) if x.n >= since), 0)
        chosen = all_[max(0, first - 1):]
        why = list(dict.fromkeys(why))
        lines = [f"A suggestion for improving {self.assistant}, sent by {self.assistant} after the user said yes. "
                 "Please look into it and improve how I handle this.", "", "What I noticed:",
                 *[f"- {w}" for w in why], "", "What happened, from my own record, oldest first:"]
        for n, x in enumerate(chosen, 1):
            lines += self._told(n, x)
        lines += ["", "I haven't looked into the cause, so none of this is a diagnosis."]
        if self.log is not None and getattr(self.log, "enabled", False):
            lines.append(f"The full record is in my debug log on this PC, session {self.log.session}.")
        self.offer = Offer("\n".join(lines), why, len(chosen), time.time() + OFFER_SECONDS)

    @staticmethod
    def _told(n: int, x: Exchange) -> list[str]:
        e = x.entry
        typed = e.get("source") == "typed"
        out = [f'{n}. {time.strftime("%H:%M", time.localtime(x.at))}, {"typed" if typed else "heard"}: "{_clip(e.get("text", ""))}"']
        if e.get("misheard"):
            out.append(f'   Speech recognition first gave: "{_clip(e["misheard"])}"')
        if e.get("route"):
            out.append(f"   Handled as: {e['route']}, {e.get('model', '')} ({e.get('reason', '')})")
        private = False
        for s in e.get("steps") or []:
            if not isinstance(s, dict) or not s.get("tool"):
                continue
            private = private or (s["tool"] in _PRIVATE and not s.get("error"))
            how = f"failed: {_clip(s['error'])}" if s.get("error") else \
                {"ask": "asked first", "data": "done", "done": "done"}.get(s.get("result"), "not finished")
            out.append(f"   Step {s['tool']}: {how}")  # not its text: that may be an email
        if e.get("error"):
            out.append(f"   Error: {_clip(e['error'])}")
        if e.get("reply"):
            out.append("   I answered with something from Outlook, left out here." if private
                       else f'   I answered: "{_clip(e["reply"])}"')
        return out

    # --- the user's answer -----------------------------------------------------
    def waiting(self) -> bool:
        if self.offer and time.time() > self.offer.expires:
            self.offer = None
        return self.offer is not None

    def handle(self, text: str) -> str | None:
        """What to say if `text` answers the offer or asks for a suggestion outright, else None."""
        if self.waiting():
            said = self._answer(text)
            if said:
                return said
        self.offer = None  # they moved on
        asked, more = self._asked_for(text)
        if asked:
            if not self._recent:
                return f"There's nothing to suggest yet, {self.user}. Nothing has happened since I started."
            since = self._troubles[0].n if self._troubles else self._recent[-1].n
            self._make(since, ["The user asked me to report this.", *(t.what for t in self._troubles)])
            if more:
                self.offer.report += f'\n\nThe user said: "{_clip(more)}"'
            self._troubles = []
            return f"I'll send the {self.project} project {self._contents()}. Shall I?"
        return None

    def _asked_for(self, text: str) -> tuple[bool, str]:
        """Whether one of the sentences asks for a suggestion, and what else was said ("you always do that.
        Can you suggest a fix?"). Not when the rest is a request of its own, or it's for another project."""
        said = re.split(r"(?<=[.?!])\s+", text.strip())
        for i, sentence in enumerate(said):
            m, beside = self._asks_in(sentence)
            if not m:
                continue
            ours = {self.project.lower(), self.assistant.lower(), "claude", "yourself", "them", "it"}
            named = m.group("which") or m.group("who")
            rest = said[:i] + beside + said[i + 1:]
            if (named and named not in ours) or any(quick_actions(r) for r in rest) or \
                    any(_WISH.search(_words(r)) for r in beside + said[i + 1:]):  # what to suggest was said: that is the message
                return False, ""
            return True, " ".join(rest)
        return False, ""

    @staticmethod
    def _asks_in(sentence: str):
        """(the match, what else is in the sentence) for "report a problem, you keep getting it wrong" and "you misheard, I told you to report it"."""
        m = _ASKED.fullmatch(_LEAD.sub("", _words(sentence)))
        if m:
            return m, []
        parts = [p for p in re.split(r"[,;:]\s+", sentence) if _words(p)]
        for n, part in enumerate(parts):
            asked = _LEAD.sub("", _words(part))
            if (n == 0 or _TOLD_YOU.match(asked)) and (m := _ASKED.fullmatch(asked)):
                return m, parts[:n] + parts[n + 1:]
        return None, []

    def _contents(self) -> str:
        n = self.offer.count
        return "the last thing you asked and how I handled it" if n == 1 else \
            f"the last {n} things you asked and how I handled them"

    def _answer(self, text: str) -> str | None:
        said = _words(text)
        if _PREVIEW.fullmatch(said):
            self.offer.expires = time.time() + OFFER_SECONDS
            if self.stage:
                self.stage.put_up("Suggestion", self.offer.report)
            return f"I'd send {self._contents()}{', which is on your display' if self.stage else ''}. Shall I?"
        if re.search(r"\b(e-?mail|mail|draft)\b", said):
            return None  # "send the email" is about the one that's open
        more = _AND_SAY.match(" ".join(text.split()))
        if more:
            return self._send(more["more"])
        if _PASS_IT_ON.fullmatch(_TO_THEM.sub("", said)):
            return self._send()
        kind = None if _THEIR_REQUEST.fullmatch(said) else self._yes_or_no(said)
        if kind == "yes":
            return self._send()
        return self.decline() if kind == "no" else None

    @staticmethod
    def _yes_or_no(said: str) -> str | None:
        return "yes" if said in _YES_TOO else "no" if said in _NO_TOO else \
            confirm_reply(_TO_THEM.sub("", _SUGGEST.sub("send it", said)), sending=True)

    def decline(self) -> str | None:
        """Drop the offer (what to say), or None if there wasn't one."""
        if not self.waiting():
            return None
        self.offer = None
        self._quiet_until = max(self._quiet_until, time.time() + AFTER_NO)
        return f"Very good, {self.user}. I'll leave it."

    def _send(self, more: str = "") -> str:
        report = self.offer.report + (f'\n\nThe user added: "{more.strip()}"' if more else "")
        try:
            said = self.projects.send(self.project, report)
        except ActionError as e:
            self.offer.report, self.offer.expires = report, time.time() + OFFER_SECONDS
            return f"{e} Shall I try sending it again?"
        self.offer = None
        return said


def make_suggestions(cfg, projects, log=None, **reports) -> Suggestions | None:
    """From `suggestions:` in config.yaml: to the assistant's own project when one is linked, else to the GitHub page this copy
    came from (reports.py, which `reports` is for), else None."""
    c = cfg.raw.get("suggestions") or {}
    if not c.get("enabled", True):
        return None
    name = str(cfg.raw.get("assistant_name", "Jarvis"))
    wanted = str(c.get("project") or name)
    p = projects.find(wanted) if projects else None
    if p:
        return Suggestions(projects, p.name, assistant=name, user=str(cfg.raw.get("user_name", "sir")),
                           wait_minutes=float(c.get("wait_minutes", 10)), log=log)
    if any(str(k).lower() == wanted.lower() for k in (cfg.raw.get("projects") or {}).get("links") or {}):
        return None  # it is linked but can't be reached: that is no reason to tell everyone instead
    from .reports import make_reports

    return make_reports(cfg, log, **reports)
