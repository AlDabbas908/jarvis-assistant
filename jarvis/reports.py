"""Reporting trouble, and ideas, to the public GitHub page Jarvis came from: for a copy with no Claude project of its own to tell.

He offers at the same signs of trouble as suggestions.py, and takes "report this", "report a problem" and "suggest that you ...".
What would be sent is put on the display, a yes opens GitHub's own form in the browser with that filled in, and the user presses
Create there. So it goes under their own GitHub name, with the sign-in their browser has. Nothing is public before that press.
If they have signed in to GitHub with him (github.py), the yes is enough and he posts it himself, as them. Without a display he can't show it
whole, so then it is always the form.

- Private things are left out by in_public.py. His own answers, the words of errors and all he read for the user are never in it.
- Before opening the form he looks whether the page has it already. He opens MOST_A_DAY at most.
- He looks now and then whether one was answered or closed, and says so. That needs no sign-in on a public page.
- What others write on the page is only ever compared, or shown on the display as their words. No model is given it and nothing in it
  is acted on. Only an answer from someone who runs the page counts as one.
"""
from __future__ import annotations

import json
import os
import platform
import random
import re
import threading
import time
import urllib.request
import webbrowser
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from pathlib import Path
from urllib.parse import quote_plus, urlencode

from . import in_public
from .actions.runner import _LEAD, quick_actions
from .conversation import unkept
from .github import DEVICE, JOIN, GitHub, GitHubError, make_github
from .in_public import GONE
from .suggestions import _AND_SAY, _PREVIEW, OFFER_SECONDS, Suggestions, _words

MOST_A_DAY = 3
OFFER_GAP = 60               # minutes at least between two offers
LONGEST = 2000               # of the address, with the whole report in it: Windows opens none much over that
LONGEST_WHAT, LONGEST_TITLE = 700, 70
KEEP = 50                    # reports remembered
WAIT = 8                     # seconds for GitHub to answer
LOOK_SOON, LOOK_LATER = 5 * 60, 6 * 3600
UNPRESSED = 3 * 86400        # not on the page by then: Create was never pressed
TEAM = {"OWNER", "MEMBER", "COLLABORATOR"}
_REPOSITORY = re.compile(r"[A-Za-z0-9][A-Za-z0-9-]*/[\w.-]+")

_WHOM = r"(?:github|the github(?: page)?|your (?:github(?: page)?|makers?|developers?|creators?|team)|the (?:makers?|developers?|creators?|team|jarvis (?:project|team|page|github))|whoever (?:makes|made) you|the people who (?:make|made) you|the user)"
_TO = rf"(?: (?:to|on|with) {_WHOM})?"
_BUG = r"(?:problem|bug|issue|fault|error)"
# "Report this", about what just happened.
_THIS = re.compile(rf"(?:report|flag) (?:this|that|it)(?: {_BUG})?{_TO}|(?:pass|send) (?:this|that|it) on to {_WHOM}|(?:report|suggest|send|tell) (?:this|that|it) to {_WHOM}|tell {_WHOM} about (?:this|that|it)")
# "Report a problem", "I have an idea for you": what it is comes after it, or is asked for.
_NEW = re.compile(rf"(?:(?:i(?:'d like| want| need) to |let me |let's )?(?:report|file|send in|open) (?:a|an|another|the) (?P<bug>(?:new )?{_BUG})(?: with (?:you|jarvis|yourself))?{_TO}|"
                  rf"(?:i(?:'d like| want) to |let me )?(?:make|send(?: in)?|have|give) (?:a|an|another) (?P<idea>(?:new )?(?:suggestion|idea|feature request))(?: (?:for|to) (?:you|jarvis|yourself|improve you))?{_TO}|"
                  rf"i(?: have|'ve got| got) (?:a|an|another) (?P<mine>suggestion|idea|feature request) (?:for|about) (?:you|jarvis|yourself|{_WHOM}))"
                  r"(?:(?:\s*[:,]\s*|\s+(?:that|which is(?: that)?)\s+)(?P<more>\S.*))?")
_SAID = re.compile(rf"report (?:to {_WHOM} )?that (?P<bug>(?!to\b|on\b)\S+(?: \S+){{2,}})|"
                   rf"(?:suggest|recommend|propose)(?: to {_WHOM})? that (?P<idea>(?:you|jarvis|he) (?:\S+ )+\S+)|(?:suggest|recommend|propose) to {_WHOM} (?:that )?(?P<also>(?:\S+ )+\S+)")
_NEWS = re.compile(rf"(?:(?:is there |are there |have you got |do you have )?any (?:news|updates?|answers?|word) (?:on|about|to|from) my (?:{_BUG} )?(?:github )?(?P<a>reports?|issues?|suggestions?)|"
                   rf"(?:what(?:'s| is| has)? (?:happened|happening|going on)|how(?:'s| is| are)) (?:to|with )?\s?my (?:(?:{_BUG}|github) )?(?P<b>reports?|issues|suggestions)(?: doing| going| coming along)?|"
                   rf"(?:has|have|was|were|did) (?:anyone |they |you )?(?:answer(?:ed)?|fix(?:ed)?|see|seen|read) my (?:(?:{_BUG}|github) )?(?P<c>reports?|issues?|suggestions?)(?: yet)?|"
                   rf"(?:has|have|was|were) my (?:(?:{_BUG}|github) )?(?P<d>reports?|issues?|suggestions?) (?:been )?(?:answered|fixed|seen|read)(?: yet)?|"
                   rf"(?:show|list)(?: me)? my (?:{_BUG}|github) (?:reports|issues))")
_GITHUB = r"(?:to |into |in to |of |from |on )?(?:my |your |the )?github(?: account| page)?"
_SIGN_IN = re.compile(rf"(?:(?:i(?:'d like| want| need) to |let me |let's |help me )?(?:sign|log)(?: me| us| yourself)?(?: back)? ?in(?:to)? {_GITHUB}|(?:connect|link|set up) {_GITHUB}(?: sign ?in)?)(?: (?:to|with) (?:you|jarvis))?")
_SIGN_OUT = re.compile(rf"(?:(?:sign|log)(?: me| us| yourself)? ?out {_GITHUB}|(?:disconnect|unlink) {_GITHUB}|(?:forget|delete|remove) my github (?:sign ?in|log ?in|account))")
_WHO = re.compile(rf"(?:am i|are you|are we) (?:signed|logged) ?in(?:to)? {_GITHUB}|(?:which|what) github account (?:am i|are you|do you)\b.*|who am i on github")
_ANYWAY = re.compile(r"(?:(?:yes|no|well|but|please|just) )*(?:report|send|open|post|add) (?:it|mine|that|this) (?:anyway|anyhow|all the same|as well|too)|(?:it's|mine is|that's) (?:different|not the same|another one|something else)")
_OUT = re.compile(r"(?:(?:yes|ok|okay|no|please|but|and|can you|could you) )*(?:(?:leave|take|cut) out (?P<a>.+)|(?:leave|take|cut) (?P<b>.+) out|(?:remove|delete|hide) (?P<c>.+?)(?: from (?:it|that|there|the report))?)")
_MY_WORDS = re.compile(r"(?:what i (?:said|asked|asked for)|my (?:own )?(?:words|request|question)|the (?:quote|first line))")
_LITTLE = frozenset("a an the to of for on in and or is it that you jarvis should could would i my me with when he please be can".split())

OFFERS = ["Shall I report that on my GitHub page, {user}? It's public, so",
          "Might I report that, {user}, so it can be fixed? My GitHub page is public, so"]
LATE = "Shall I report that earlier trouble on my GitHub page, {user}? It's public, so"


@dataclass
class Draft:
    kind: str                      # problem or suggestion
    what: str = ""                 # what the user wants said, or asked for, cleaned
    own: bool = False              # `what` was said to be published
    notes: list[str] = field(default_factory=list)  # from Jarvis's own record
    code: str = ""                 # what failed and where, the same on every computer
    name: str = ""                 # what it was about, when `what` doesn't say
    ref: str = field(default_factory=lambda: os.urandom(4).hex())
    expires: float = 0
    asking: bool = False           # he has asked what went wrong, and waits to hear
    same: dict | None = None       # the one like it on the page, once the user has heard of it

    @property
    def empty(self) -> bool:
        """Nothing in it says what went wrong: that has to come from the user."""
        return not (self.what or self.code or self.name)

    @property
    def title(self) -> str:
        about = self.what if self.own or not self.name else self.name
        about = re.split(r"(?<=[.!?])\s", about)[0].rstrip(".")
        if len(about) > LONGEST_TITLE:
            about = about[:LONGEST_TITLE].rsplit(" ", 1)[0].rstrip(",;:") + "..."
        return f"{self.kind.capitalize()}: {about}"

    def fields(self) -> dict[str, str]:
        """What GitHub's form is filled in with. The names are those of the forms' own fields (.github/ISSUE_TEMPLATE)."""
        what = self.what if self.own or not self.what else f'I asked: "{self.what}"'
        lines = [*self.notes, *([f"Code: {self.code}"] if self.code else []), f"Reference: {self.ref}"]
        return {"template": f"{self.kind}.yml", "title": self.title, "what": what or "(What I asked is left out, as it may be personal.)", "details": "\n".join(f"- {x}" for x in lines)}

    def as_posted(self) -> dict[str, str]:
        """The same, as the form lays it out."""
        f = self.fields()
        first = "What happened?" if self.kind == "problem" else "What's the idea?"
        return {"title": f["title"], "body": f"### {first}\n\n{f['what']}\n\n### What Jarvis noted\n\n{f['details']}"}

    def fit(self, page: "Page"):
        """Make it short enough to go in an address, before it is shown."""
        self.what = self.what if len(self.what) <= LONGEST_WHAT else self.what[:LONGEST_WHAT].rstrip() + "..."
        while len(page.form(self)) > LONGEST:
            if len(self.notes) > 1:
                self.notes.pop()
            elif len(self.what) > 40:
                self.what = self.what[:int(len(self.what) * 0.85)].rstrip(". ") + "..."
            else:
                break


class Page:
    """The GitHub page: what is on it, read as anyone can, with no sign-in."""

    def __init__(self, repository: str, get=None):
        self.repository, self._get = repository, get or fetch
        self.api = f"https://api.github.com/repos/{repository}/issues"

    def form(self, draft: Draft) -> str:
        return f"https://github.com/{self.repository}/issues/new?{urlencode(draft.fields(), quote_via=quote_plus)}"

    def link(self, n: int) -> str:
        return f"https://github.com/{self.repository}/issues/{n}"

    def newest(self) -> list[dict]:
        found = []
        for page in (1, 2, 3):
            some = self._get(f"https://api.github.com/search/issues?q={quote_plus(f'repo:{self.repository} is:issue')}&sort=created&order=desc&per_page=100&page={page}")["items"]
            found += [i for i in map(_issue, some) if i]
            if len(some) < 100:
                break
        return found

    def one(self, n: int) -> dict:
        return _issue(self._get(f"{self.api}/{int(n)}")) or {}

    def answers(self, n: int, seen: int, now: int) -> list[str]:
        """What the people who run the page have written on it, after the first `seen` comments."""
        found = []
        for page in range(seen // 100 + 1, (now - 1) // 100 + 2)[-3:]:
            rows = self._get(f"{self.api}/{int(n)}/comments?per_page=100&page={page}")
            found += [str(c.get("body") or "") for at, c in enumerate(rows, (page - 1) * 100) if at >= seen and c.get("author_association") in TEAM]
        return found


def fetch(url: str):
    ask = urllib.request.Request(url, headers={"User-Agent": "jarvis-voice", "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(ask, timeout=WAIT) as r:
        return json.loads(r.read(8_000_000))


def _issue(raw: dict) -> dict | None:
    """The parts he needs of one, of the kinds they should be."""
    try:
        return {"n": int(raw["number"]), "title": str(raw.get("title") or ""), "body": str(raw.get("body") or ""), "open": raw.get("state") != "closed",
                "why": str(raw.get("state_reason") or ""), "merged": bool((raw.get("pull_request") or {}).get("merged_at")), "comments": int(raw.get("comments") or 0)}
    except (KeyError, TypeError, ValueError, AttributeError):
        return None


def _about(title: str) -> set[str]:
    return set(_words(re.sub(r"^\s*(?:problem|suggestion)\s*:", "", title, flags=re.I)).split()) - _LITTLE


def like(draft: Draft, issues: list[dict]) -> dict | None:
    """The one on the page that is about the same thing: an open one first, then the newest."""
    def same(i: dict) -> bool:
        if draft.code:
            return re.search(rf"^\W*Code: {re.escape(draft.code)}\s*$", i["body"], re.M) is not None
        if not i["title"].lower().startswith(draft.kind):
            return False
        ours, theirs = _about(draft.title), _about(i["title"])
        return len(ours) > 1 and (len(ours & theirs) / len(ours | theirs) >= 0.6 or SequenceMatcher(None, " ".join(sorted(ours)), " ".join(sorted(theirs))).ratio() > 0.85)
    found = [i for i in issues if i["why"] != "duplicate" and same(i)]
    return max(found, key=lambda i: (i["open"], i["n"]), default=None)


class Reports(Suggestions):
    offers, late = OFFERS, LATE

    def __init__(self, page: Page, *, version: str = "", opener=webbrowser.open, names=lambda: (), path: Path | None = None, github: GitHub | None = None, **kw):
        super().__init__(None, "GitHub", **kw)
        self.page, self.version, self.opener, self.names, self.path = page, version, opener, names, path
        self.github = github           # their own sign-in, if this copy has that at all
        self.changes = None            # changes he makes to himself when asked, set by Brain (changes.py)
        self.wait = max(self.wait, OFFER_GAP * 60)
        self.far = lambda: False       # they are talking to him from their phone
        self.quiet = lambda: False     # no moment to speak up by himself
        self.say = None                # says news
        self._lock = threading.RLock()
        self.sent: list[dict] = []     # reports opened or followed, oldest first
        self._load()

    # --- what is kept ----------------------------------------------------------
    def _load(self):
        try:
            kept = json.loads(self.path.read_text(encoding="utf-8")) if self.path and self.path.exists() else {}
            self.sent = [i for i in kept.get("sent", []) if isinstance(i, dict) and {"ref", "title", "kind", "at"} <= i.keys()]
            self._offered = {str(k) for k in kept.get("offered", [])}
        except (OSError, ValueError, AttributeError, TypeError) as e:
            print(f"(my list of reports couldn't be read: {e})")

    def _save(self):
        if not self.path:
            return
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            part = self.path.with_name(self.path.name + ".part")
            part.write_text(json.dumps({"sent": self.sent[-KEEP:], "offered": sorted(self._offered)[-200:]}, ensure_ascii=False), encoding="utf-8")
            part.replace(self.path)
        except OSError as e:
            print(f"(my list of reports couldn't be saved: {e})")

    def _full(self) -> bool:
        return sum(1 for i in self.sent if i.get("mine") and time.time() - i["at"] < 86400) >= MOST_A_DAY

    # --- noticing and offering ---------------------------------------------------
    def after(self, entry: dict, hold: bool = False) -> str | None:
        offer = super().after(entry, hold=hold or self.far())
        if not offer:
            return None
        if self.changes:
            self.changes.moved_on()
        draft: Draft = self.offer
        seen = f"code {draft.code}" if draft.code else ""
        if self._full() or seen and seen in self._offered:
            self.offer = None
            return None
        if seen:
            self._offered.add(seen)
            self._save()
        return f"{offer} {self._shown()}"

    def _shown(self) -> str:
        """The end of the offer. What would be sent is on the display by then."""
        if self.offer.empty:
            return "I'd only send what you tell me."
        if self._show():
            return "what I'd send is on your display, with private things left out."
        return "I'd leave private things out, and GitHub shows you all of it before it goes."

    def _make(self, since: int, why: list[str]):
        """A draft of what happened from exchange `since` on, with nothing in it that may be private."""
        names, draft = self._names(), Draft("problem", expires=time.time() + OFFER_SECONDS)
        draft.notes = [w for w in dict.fromkeys(why) if w != "The user asked me to report this."]
        for x in (x for x in self._recent if x.n >= since):
            steps = [s for s in x.entry.get("steps") or [] if isinstance(s, dict)]
            draft.what = draft.what or in_public.asked(x.entry.get("text", ""), steps, names)
            for s in steps:
                if s.get("traceback") and not draft.code:
                    self._failed(draft, str(s.get("tool") or "a step"), s.get("error", ""), s["traceback"])
                elif s.get("error") and s.get("tool"):
                    draft.name = draft.name or f"{_plain(s['tool'])} didn't work"
            if x.entry.get("error") and not x.entry.get("error_kind") and not draft.code:
                self._failed(draft, "answering", x.entry["error"], x.entry.get("traceback", ""))
            route = x.entry.get("route")
            if route and f"Handled as: {route}" not in draft.notes:
                draft.notes.append(f"Handled as: {route}")
        self._finish(draft)

    @staticmethod
    def _failed(draft: Draft, doing: str, error: str, traceback: str):
        kind, places = in_public.failed_in(error, traceback)
        last = places.split(" < ")[0]
        draft.code = f"{_plain(doing).replace(' ', '-')}/{kind}/{re.sub(r':[0-9]+ ', '/', last) if last else 'unknown'}"  # lines move, names don't
        draft.name = f"{_plain(doing)} failed ({kind})"
        if places:
            draft.notes.append(f"{kind} at {places}")

    def _finish(self, draft: Draft):
        where = f"{'Mac' if platform.system() == 'Darwin' else platform.system()} {platform.mac_ver()[0] or platform.release()}".strip()
        draft.notes = [n for n in draft.notes if not n.startswith("Jarvis ")]
        draft.notes.insert(0, f"Jarvis {self.version or '(version unknown)'} on {where}")
        draft.expires = time.time() + OFFER_SECONDS
        if not draft.empty:
            draft.fit(self.page)
        self.offer = draft

    def _names(self) -> list[str]:
        try:
            return [str(n) for n in self.names() if n]
        except Exception as e:  # a file of theirs that can't be read
            print(f"[reports] {e.__class__.__name__}: {e}")
            return []

    def _text(self) -> str:
        f = self.offer.fields()
        how = f"as {self.github.login}, where anyone can read it. It is posted when you say yes." if self.posts else \
            "under your GitHub name, where anyone can read it. You can change it there before you press Create."
        return (f"**{f['title']}**\n\n{f['what']}\n\n{f['details']}\n\n---\n\nThis would go to github.com/{self.page.repository}, {how} "
                "Say “leave out ...” to take something out now.")

    @property
    def posts(self) -> bool:
        """Whether a yes posts it, rather than opening the form. Only what they have seen whole is posted."""
        return bool(self.stage and self.github and self.github.login)

    def _show(self) -> bool:
        if self.stage:
            self.stage.put_up("Report" if self.offer.kind == "problem" else "Suggestion", self._text(), key="report")
        return bool(self.stage)

    # --- the user's answer ---------------------------------------------------------
    def waiting(self) -> bool:
        if self.offer and time.time() > self.offer.expires:
            self.offer = None
        return self.offer is not None

    def asking(self) -> bool:
        """Whether the next thing they say is what went wrong, or their idea."""
        return self.waiting() and self.offer.asking or bool(self.changes and self.changes.asking())

    def in_question(self) -> bool:
        """Whether a yes would be about a report, or about a change to himself."""
        return self.waiting() or bool(self.changes and self.changes.waiting())

    def handle(self, text: str) -> str | None:
        before = self.offer
        said = self.changes.handle(text) if self.changes else None
        if said:
            if self.offer is before:
                self.offer = None
            return said
        if self.waiting():
            said = self._answer(text)
            if said:
                return said
        self.offer = None  # they moved on
        said = re.sub(r"^(?:(?:hey|ok|okay) )?jarvis\b[,:]? ?|[.?!]+$", "", " ".join(text.replace("’", "'").split()), flags=re.I)
        said = said[len(said) - len(_LEAD.sub("", said.lower())):]  # "can you", "please"
        plain = _words(said)
        if _NEWS.fullmatch(plain):
            return self._news(plain)
        said_of_it = self._about_sign_in(plain)
        if said_of_it:
            return said_of_it
        new, told = _NEW.fullmatch(said.lower()), _SAID.fullmatch(said.lower())
        if not (new or told or _THIS.fullmatch(plain)):
            return None
        if self.far():
            return f"I'll need you at your computer for that, {self.user}. GitHub opens in the browser there."
        if self._full():
            return f"I've opened {MOST_A_DAY} reports today, {self.user}, which is as many as I do in a day, so the page stays useful. Tell me again tomorrow."
        if told or new:
            m, by = told or new, (told or new).groupdict()
            idea = any(by.get(k) for k in ("idea", "mine", "also"))
            at = next((k for k in (("more",) if new else ("bug", "idea", "also")) if by.get(k)), None)
            self._finish(Draft("suggestion" if idea else "problem"))
            if at:
                return self._told(said[m.start(at):m.end(at)])
            return self._what()
        if not self._recent:
            return f"There's nothing to report yet, {self.user}. Nothing has happened since I started."
        self._make(self._troubles[0].n if self._troubles else self._recent[-1].n, [t.what for t in self._troubles])
        self._troubles = []
        return self._what() if self.offer.empty else self._ready()

    def _what(self) -> str:
        self.offer.expires, self.offer.asking = time.time() + OFFER_SECONDS, True
        if self.offer.kind == "suggestion":
            return f"What's the idea, {self.user}?"
        return f"What went wrong, {self.user}, in a sentence or two?"

    def _told(self, text: str) -> str:
        """They have said what to report, in words meant for it."""
        d: Draft = self.offer
        d.what, d.own, d.asking = in_public.told(text, self._names()), True, False
        d.what = d.what[:1].upper() + d.what[1:]
        self._finish(d)
        return self._ready()

    def _ready(self, first: str = "") -> str:
        self.offer.expires = time.time() + OFFER_SECONDS
        where = "What I'd send is on your display" if self._show() else f"I'd send this: {self.offer.title}"
        return f"{first}{where}. My GitHub page is public, {self.user}. Shall I {f'post it there as {self.github.login}' if self.posts else 'open it there, filled in'}?"

    def _answer(self, text: str) -> str | None:
        d: Draft = self.offer
        said = _words(text)
        kind = self._yes_or_no(said)
        if d.asking:
            if kind == "no":
                return self.decline()
            if kind == "yes" or len(said.split()) < 2:
                return self._what()
            if text.rstrip().endswith("?") or len(said.split()) < 6 and quick_actions(text):
                return None  # they went on to something else
            return self._told(text)
        if _ANYWAY.fullmatch(said) and d.same is not None:
            return self._go(sure=True)
        if _PREVIEW.fullmatch(said):
            if d.empty:
                return f"Only what you tell me, {self.user}. Shall I report it?"
            return self._ready() if self.stage else f"I'd send this: {d.title}. {d.fields()['what']} Shall I?"
        out = _OUT.fullmatch(said)
        if out:
            return self._leave_out(next(v for v in out.groupdict().values() if v))
        if re.search(r"\b(e-?mail|mail|draft)\b", said):
            return None
        more = _AND_SAY.match(" ".join(text.split()))
        if more:
            d.what = f"{d.fields()['what'] if d.what else ''} {in_public.told(more['more'], self._names())}".strip()
            d.own = True
            self._finish(d)
            return self._ready("I've added that. ")
        if kind == "yes":
            return self._go(sure=d.same is not None)
        return self.decline() if kind == "no" else None

    def _leave_out(self, what: str) -> str:
        """ "Leave out Omar", "take out what I asked"."""
        d: Draft = self.offer
        if _MY_WORDS.fullmatch(what):
            if d.own or not (d.code or d.name):
                self._finish(Draft(d.kind))
                return self._what()
            d.what = ""
        else:
            was = (d.what, *d.notes)
            cut = lambda text: re.sub(rf"(?<!\w){re.escape(what)}(?!\w)", GONE, text.replace("’", "'"), flags=re.I)
            d.what, d.notes = cut(d.what), [cut(n) for n in d.notes]
            if was == (d.what, *d.notes):
                d.expires = time.time() + OFFER_SECONDS
                return f"I can't find “{what}” in it, {self.user}. {'Shall I post it as it is?' if self.posts else 'You can change anything on the GitHub page before it goes. Shall I open it?'}"
        self._finish(d)
        return self._ready("That's out. ")

    # --- sending ---------------------------------------------------------------
    def _go(self, sure: bool = False) -> str:
        """Open GitHub's form with it filled in, unless the page has it already. sure: they have heard that it does."""
        d: Draft = self.offer
        if d.empty:
            return self._what()
        if self.far():
            self.offer = None
            return f"GitHub opens on your computer, {self.user}, so tell me again when you're back at it."
        if self._full():
            self.offer = None
            return f"I've opened {MOST_A_DAY} reports today, {self.user}, which is as many as I do in a day. Tell me again tomorrow."
        first = ""
        if not sure:
            try:
                there = self.page.newest()
            except Exception as e:  # offline, busy, or not public yet
                print(f"[reports] {e.__class__.__name__}: {e}")
                first = "I couldn't check whether it's been reported before. "
            else:
                self._match(there)
                found = like(d, there)
                if found:
                    return self._there_already(d, found)
        if self.posts:
            try:
                got = self.github.call("POST", f"/repos/{self.page.repository}/issues", d.as_posted())
                n = int(got["number"])
            except (GitHubError, KeyError, TypeError, ValueError) as e:
                print(f"[reports] it couldn't be posted: {e.__class__.__name__} {getattr(e, 'kind', '')}")
                if getattr(e, "kind", "") == "offline":  # it may have arrived: posting it again without asking could make two
                    d.expires = time.time() + OFFER_SECONDS
                    return f"GitHub didn't answer, {self.user}, so I can't tell whether it arrived. Shall I try again?"
                first += "Your GitHub sign-in has ended. " if getattr(e, "kind", "") == "out" else "GitHub didn't let me post it. "
            else:
                self._keep(d, mine=True, n=n)
                self.offer = None
                return f"{first}It's posted, {self.user}, as number {n}. I'll tell you when it's answered or {'fixed' if d.kind == 'problem' else 'done'}."
        try:
            self.opener(self.page.form(d))
        except Exception as e:
            d.expires = time.time() + OFFER_SECONDS
            print(f"[reports] {e.__class__.__name__}: {e}")
            return f"I couldn't open your browser, {self.user}. Shall I try again?"
        new = not any(i.get("mine") for i in self.sent)
        self._keep(d, mine=True)
        self.offer = None
        return (f"{first}It's open in your browser, {self.user}, filled in. Nothing is public until you press Create."
                + (" It goes under your own GitHub account, which is free if you don't have one." if new else "")
                + (" Say sign in to GitHub, and next time your yes is enough." if new and self.github and self.github.available and not self.github.login else ""))

    # --- their sign-in -----------------------------------------------------------
    def _about_sign_in(self, said: str) -> str | None:
        if _SIGN_IN.fullmatch(said):
            return self.sign_in()
        if _SIGN_OUT.fullmatch(said):
            if not self.github or not self.github.login:
                return f"I'm not signed in to GitHub, {self.user}."
            if self.github.sign_out():
                return f"Signed out, {self.user}. I've deleted it here and GitHub has cancelled it. GitHub may email you about that."
            where = " The page is on your display." if self.stage else ""
            if self.stage:
                self.stage.put_up("GitHub", f"Remove Jarvis here to cancel it on GitHub as well:\n\n{self.github.settings}", key="github")
            return f"I've deleted the sign-in here, {self.user}, but couldn't have GitHub cancel it. You can do that in GitHub's settings.{where}"
        if _WHO.fullmatch(said):
            if self.github and self.github.login:
                return f"Yes, {self.user}, as {self.github.login}. I post nothing there without your yes."
            return f"No, {self.user}." + (" Say sign in to GitHub whenever you like." if self.github and self.github.available else "")
        return None

    def sign_in(self, then=None) -> str:
        """Show the code, open GitHub's page and wait there. then: what to do once they are in, which gives what to say."""
        g = self.github
        if not g or not g.available:
            return f"This version of me can't sign in to GitHub yet, {self.user}. Reports still work: I fill in the form in your browser, and you press Create."
        if g.login:
            return f"You're signed in to GitHub already, {self.user}, as {g.login}."
        if self.far():
            return f"I'll need you at your computer for that, {self.user}. GitHub's page opens there."
        try:
            code = g.begin()
        except GitHubError as e:
            print(f"[github] {e.kind}: {e}")
            return f"I can't reach GitHub just now, {self.user}. Try me again later." if e.kind == "offline" else \
                f"GitHub isn't taking sign-ins for this version of me, {self.user}. Reports still work through your browser."
        if self.stage:
            self.stage.put_up("Sign in to GitHub", f"# {code.shown}\n\nType this code at {DEVICE} and press **Authorize**. No account yet? A free one is at {JOIN}\n\n"
                              "GitHub will say I may write to your public repositories, as it has no smaller permission for this. I post nothing without your yes, "
                              "and “sign out of GitHub” ends it.", key="github")
        try:
            g.opener(DEVICE)
        except Exception as e:
            print(f"[github] the page couldn't be opened: {e.__class__.__name__}")

        def wait():
            try:
                said = f"You're signed in to GitHub, {self.user}, as {g.wait(code)}."
                if then:
                    said += f" {then()}"
            except GitHubError as e:
                if str(e) == "stopped":
                    return
                said = {"late": f"The GitHub code ran out, {self.user}. Say sign in to GitHub for a new one.",
                        "unsafe": f"This computer has nowhere safe to keep your GitHub sign-in, {self.user}, so I haven't kept it."}.get(e.kind, f"The GitHub sign-in wasn't finished, {self.user}.")
            except Exception as e:
                print(f"[github] {e.__class__.__name__}: {e}")
                said = f"Something went wrong with the GitHub sign-in, {self.user}."
            if self.stage:
                self.stage.put_up("GitHub", said, key="github")
            if self.say:
                self.say(said)
        threading.Thread(target=wait, name="github sign-in", daemon=True).start()
        spelled = ", ".join(" ".join(part) for part in code.shown.split("-"))
        return f"GitHub is open in your browser, {self.user}. Type the code {'on your display' if self.stage else spelled} there and press Authorize. I'll tell you when it's done."

    def _there_already(self, d: Draft, i: dict) -> str:
        d.same, d.expires = i, time.time() + OFFER_SECONDS
        mine = next((s for s in self.sent if s.get("n") == i["n"]), None)
        if not mine and i["open"]:
            self._keep(d, mine=False, n=i["n"], seen=i["comments"])
        if self.stage:  # its title is a stranger's words: on the display, and never to a model
            self.stage.put_up("Already reported", f"**Number {i['n']}:** {unkept(i['title'][:120])}\n\n{self.page.link(i['n'])}", key="report")
        whose = "You've reported that already" if mine and mine.get("mine") else "That's been reported already"
        if i["open"]:
            return f"{whose}, {self.user}. It's number {i['n']}, and I'll tell you when it's answered or fixed. Shall I add yours anyway?"
        how = "marked as fixed, so an update may be all I need" if i["why"] != "not_planned" else "closed without a change"
        return f"{whose}, {self.user}. It was number {i['n']}, {how}. Shall I report it again?"

    def decline(self) -> str | None:
        if self.changes and self.changes.waiting():
            self.changes.moved_on()
            return f"Very good, {self.user}."
        follows = self.waiting() and self.offer.same is not None and self.offer.same["open"]
        said = super().decline()
        return f"Very good, {self.user}. I'll keep an eye on that one." if said and follows else said

    def _keep(self, d: Draft, mine: bool, n: int | None = None, seen: int = 0):
        now = time.time()
        with self._lock:
            self.sent.append({"ref": d.ref, "title": d.title, "kind": d.kind, "code": d.code, "at": now, "mine": mine, "n": n, "seen": seen,
                              "state": "open" if n else "opened", "next": now + (LOOK_LATER if n else LOOK_SOON)})
            self._save()

    # --- what became of them -------------------------------------------------------
    def _match(self, there: list[dict]):
        """Find the reports whose Create was pressed, by the reference in them."""
        with self._lock:
            for s in self.sent:
                if s.get("n") is None and s["state"] == "opened":
                    found = min((i["n"] for i in there if re.search(rf"\bReference: {re.escape(s['ref'])}\b", i["body"])), default=None)
                    if found:
                        s.update(n=found, state="open", next=0)
                    elif time.time() - s["at"] > UNPRESSED:
                        s["state"] = "dropped"
            self._save()

    def look(self, now: bool = False) -> list[str]:
        """What's new about those still open, each only once. now: whether or not it is time to look again."""
        said, at = [], time.time()
        due = [s for s in self.sent if s["state"] in ("open", "opened") and (now or s.get("next", 0) <= at)]
        if any(s.get("n") is None for s in due):
            self._match(self.page.newest())
        for s in due:
            s["next"] = at + (LOOK_SOON if s.get("n") is None and at - s["at"] < 3600 else LOOK_LATER)
            if s.get("n") is None or s["state"] != "open":
                continue
            i = self.page.one(s["n"])
            if not i:
                continue
            answers = self.page.answers(s["n"], s.get("seen", 0), i["comments"]) if i["comments"] > s.get("seen", 0) else []
            s["seen"] = i["comments"]
            about = f"{ {'problem': 'Your report', 'change': 'The change you offered,'}.get(s['kind'], 'Your suggestion')} number {s['n']}" if s.get("mine") else f"Number {s['n']}, which you wanted to hear about,"
            if not i["open"]:
                s["state"] = "closed"
                s["how"] = "closed" if i["why"] in ("not_planned", "duplicate") else "done"
                if s["kind"] == "change":
                    s["how"] = "done" if i["merged"] else "closed"
                    said.append(f"{about}, was accepted, {self.user}. “Update yourself” gets you the version with it, once it's out." if i["merged"] else
                                f"{about}, was closed, {self.user}. It may have been put in by hand, or turned down.")
                elif s["how"] == "done":
                    said.append(f"{about} is {'fixed' if s['kind'] == 'problem' else 'done'}, {self.user}. “Update yourself” gets you the version with it, once it's out.")
                else:
                    said.append(f"{about} was closed without a change, {self.user}." if i["why"] != "duplicate" else f"{about} was the same as another one, {self.user}, so it's been closed.")
            elif answers:
                said.append(f"{about}{',' if s['kind'] == 'change' else ''} has an answer, {self.user}.")
            if answers and self.stage:
                self.stage.put_up(f"Answer to number {s['n']}", f"{unkept(answers[-1][:1500])}\n\n{self.page.link(s['n'])}", key=f"report {s['n']}")
                said[-1] += " The answer is on your display."
        with self._lock:
            self._save()
        return said

    def _news(self, asked: str) -> str | None:
        ours = [s for s in self.sent if s["state"] != "dropped"]
        if not ours:  # "my report" may be one for school
            return f"You haven't reported anything on my GitHub page, {self.user}." if re.search(rf"\b(?:github|{_BUG}|issues?|suggestions?)\b", asked) else None
        try:
            said = self.look(now=True)
        except Exception as e:
            print(f"[reports] {e.__class__.__name__}: {e}")
            return f"I can't reach GitHub just now, {self.user}, so I can't tell."
        if said:
            return " ".join(said)
        open_ = [s for s in ours if s["state"] == "open"]
        lines = [f"- [{'#' + str(s['n']) if s.get('n') else 'Not sent yet'}]({self.page.link(s['n'])}) {s['title']}: {_state(s)}" if s.get("n") else f"- {s['title']}: {_state(s)}" for s in reversed(ours[-15:])]
        if self.stage:
            self.stage.put_up("Your reports", "\n".join(lines), key="report")
        if open_:
            n = len(open_)
            return f"Nothing new, {self.user}. {'It is' if n == 1 else f'All {n} are'} still open, with no new answer."
        last = ours[-1]
        if last["state"] == "opened":
            return f"I don't see it on the page yet, {self.user}. It only goes once you press Create in your browser."
        return f"Nothing is open, {self.user}. The last one, number {last['n']}, was {_state(last)}."

    def run(self, every: float = 60):
        """Look now and then, for ever, on a thread of its own, and say what's new at a good moment."""
        def loop():
            while True:
                time.sleep(every)
                if self.say is None or self.quiet():
                    continue
                try:
                    for line in self.look():
                        self.say(line)
                except Exception as e:  # offline, most likely
                    print(f"[reports] {e.__class__.__name__}: {e}")
                    for s in self.sent:
                        s["next"] = max(s.get("next", 0), time.time() + LOOK_SOON)
        threading.Thread(target=loop, name="reports", daemon=True).start()


def _plain(tool: str) -> str:
    return re.sub(r"[^a-z0-9 ]", "", str(tool).lower().replace("_", " "))[:40].strip() or "a step"


def _state(s: dict) -> str:
    return {"open": "open", "opened": "waiting for you to press Create", "closed": ("accepted" if s["kind"] == "change" else "fixed") if s.get("how") == "done" else "closed" if s["kind"] == "change" else "closed without a change"}.get(s["state"], s["state"])


def installed(root: Path) -> dict:
    """release.json, which only a copy from a release has: its version and the repository it came from."""
    try:
        found = json.loads((root / "release.json").read_text(encoding="utf-8"))
        return found if isinstance(found, dict) else {}
    except (OSError, ValueError):
        return {}


def make_reports(cfg, log=None, keep: bool = True, opener=None, names=lambda: (), github: GitHub | None = None) -> Reports | None:
    """For a copy from a release, or one with `github:` under `suggestions:` in its config.yaml. Else None."""
    c = cfg.raw.get("suggestions") or {}
    release = installed(Path(__file__).resolve().parent.parent)
    repository = str(c.get("github") or release.get("repository") or "").strip()
    if not _REPOSITORY.fullmatch(repository):
        return None
    called = [str(cfg.raw.get(k) or "") for k in ("user_name", "user_real_name")]
    return Reports(Page(repository), version=re.sub(r"[^\w.+-]", "", str(release.get("version") or ""))[:30], opener=opener or webbrowser.open,
                   names=lambda: [*(n for n in called if n), *names()], path=cfg.path(cfg.codex.get("workspace", "./workspace")) / ".jarvis_reports.json" if keep else None,
                   github=github or (make_github(cfg, opener) if keep else None), assistant=str(cfg.raw.get("assistant_name", "Jarvis")), user=str(cfg.raw.get("user_name", "sir")),
                   wait_minutes=float(c.get("wait_minutes", 10)), log=log)
