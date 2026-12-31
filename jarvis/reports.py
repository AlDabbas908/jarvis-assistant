"""Reporting trouble, and ideas, to the public GitHub page Jarvis came from: for a copy with no Claude project of its own to tell.

He offers at the same signs of trouble as suggestions.py, and takes "report this", "report a problem" and "suggest that you ...".
Nobody has to know GitHub or what a report looks like. A few rough words are enough: he writes the title, what happened and how to
make it happen again (report_writer.py), and adds the part of the conversation that is about it, with private things taken out.
All of that is put on the display and a yes posts it, as them, with their sign-in (github.py). Not signed in yet? Then the yes opens
the sign-in, once, and it is posted as soon as they are in. "Use the form" opens GitHub's own form in the browser instead, filled in,
and so does a copy without a sign-in or a display: they press Create there. The conversation goes along only if it fits in the address.

- It is a problem or a suggestion. What they call it counts. When they don't say, he goes by what happened: a wish for something he can't do
  is a suggestion. He says which it is, aloud and on the display, before it goes, and "it's a suggestion" or "it's a problem" changes it.
- Private things are left out by in_public.py, which says in a few fixed words what kind of thing each was. The words of errors and all
  he read for the user are never in it, and his own answers only where what was asked was harmless.
- Before opening the form he looks whether the page has it already. He opens MOST_A_DAY at most.
- He looks now and then whether one was answered or closed, and says so. That needs no sign-in on a public page.
- What others write on the page is only ever compared, or shown on the display as their words. No model is given it and nothing in it
  is acted on. Only an answer from someone who runs the page counts as one.
"""
from __future__ import annotations

import json
import os
import platform
import re
import threading
import time
import urllib.request
import webbrowser
from collections import deque
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from pathlib import Path
from urllib.parse import quote_plus, urlencode

from . import in_public, report_writer
from .actions.runner import _LEAD, quick_actions
from .conversation import unkept
from .personality import choose
from .github import DEVICE, JOIN, GitHub, GitHubError, make_github
from .in_public import GONE
from .suggestions import _AND_SAY, _CANT, _COMPLAINT, _CORRECTION, _FED_UP, _HUFF, _PREVIEW, _THEIR_REQUEST, FED_UP, LOOPING, OFFER_SECONDS, Suggestions, _words, alike

MOST_A_DAY = 3
OFFER_GAP = 60               # minutes at least between two offers
LONGEST = 2000               # of the address, with the whole report in it: Windows opens none much over that
LONGEST_WHAT, LONGEST_TITLE = 700, 70
DESCRIBE_SECONDS = 600                # how long he waits to be told what went wrong: it may be typed, and thought about
LONGEST_LOG, MOST_SAID, REMEMBER = 4000, 6, 12  # of the conversation: letters, exchanges in a report, exchanges he can look back on
STILL_ABOUT = 5 * 60         # seconds back that what they report is likely to be about, when no model says
KEEP = 50                    # reports remembered
WAIT = 8                     # seconds for GitHub to answer
LOOK_SOON, LOOK_LATER = 5 * 60, 6 * 3600
UNPRESSED = 3 * 86400        # not on the page by then: Create was never pressed
TEAM = {"OWNER", "MEMBER", "COLLABORATOR"}
_REPOSITORY = re.compile(r"[A-Za-z0-9][A-Za-z0-9-]*/[\w.-]+")

_WHOM = r"(?:github|the github(?: page)?|your (?:github(?: page)?|makers?|developers?|creators?|team)|the (?:makers?|developers?|creators?|team|jarvis (?:project|team|page|github))|whoever (?:makes|made) you|the people who (?:make|made) you|the user)"
_TO = rf"(?: (?:to|on|with) {_WHOM})?"
_BUG = r"(?:problem|bug|issue|fault|error)"
_WISHED = r"(?:suggestion|idea|feature(?: request| suggestion| idea)?|improvement)"
_AS = rf"(?: as (?:a|an) (?:(?P<as_bug>{_BUG})|(?P<as_idea>{_WISHED})))?"
# "Report this", about what just happened.
_THIS = re.compile(rf"(?:report|flag|suggest|send in|file) (?:this|that|it) as (?:a|an) (?:(?P<a_bug>{_BUG})|(?P<an_idea>{_WISHED})){_TO}|(?:report|flag) (?:this|that|it)(?: (?P<bug>{_BUG}))?{_TO}{_AS}|(?P<idea>suggest (?:this|that|it) to {_WHOM})|(?:pass|send) (?:this|that|it) on to {_WHOM}|(?:report|send|tell) (?:this|that|it) to {_WHOM}|tell {_WHOM} about (?:this|that|it)")
# "Report a problem", "I have an idea for you": what it is comes after it, or is asked for.
_NEW = re.compile(rf"(?:(?:i(?:'d like| want| need) to |let me |let's )?(?:report|file|send in|open) (?:a|an|another|the) (?P<bug>(?:new )?{_BUG})(?: with (?:you|jarvis|yourself))?{_TO}|"
                  rf"(?:i(?:'d like| want) to |let me )?(?:make|send(?: in)?|have|give) (?:a|an|another) (?P<idea>(?:new )?(?:suggestion|idea|feature request))(?: (?:for|to) (?:you|jarvis|yourself|improve you))?{_TO}|"
                  rf"(?:(?:i(?:'d like| want| need) to|let me|(?:can|could|may) i) )?(?:(?:report|file|submit|send in) (?:a|an|another) (?P<filed>(?:new )?{_WISHED})|(?:suggest|request) (?:a|an|another) (?P<feature>(?:new )?feature))(?: (?:for|to) (?:you|jarvis|yourself))?{_TO}|"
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
_THE_LOG = re.compile(r"(?:the |our |my |all of the |that )?(?:whole )?(?:conversation|chat|chat ?log|log|transcript|what we said)")
_FORM = re.compile(r"(?:(?:yes|no|but|please|just|ok|okay) )*(?:use|open|show me|give me|i'd rather use|i'll use|with|in|on)(?: it| that)?(?: in| with| as)? (?:the |my |a |github's )?(?:(?:github )?form|browser)(?: instead| please)*|(?:no )?(?:without|don't) (?:signing|sign) in(?: please)?")
_DUNNO = re.compile(r"(?:i )?(?:don't|do not) (?:really )?know(?: how to (?:say|explain|describe) (?:it|that))?|(?:i'm )?not (?:really )?sure|no idea|(?:i )?can't (?:explain|describe)(?: it| that)?|dunno|idk|"
                    r"(?:just )?(?:everything|all of it|what just happened|that just now|you (?:saw|heard|know)(?: it| what)?|you tell me|figure it out|work it out(?: yourself)?|look at (?:the|our) (?:chat|conversation|log))")
# "It's a suggestion", "no, I meant it as an idea, not a problem", "it's not a bug", "I was suggesting a feature": which kind it is.
_IT_IS = r"(?:(?:it|that|this)(?:'s| is| was| should be)|(?:make|call|mark) (?:it|that|this)|(?:post|send|report|file|put|list|open) (?:it|that|this)(?: down| in)? as|(?:change|switch|turn) (?:it|that|this) (?:in)?to|i mean|i meant(?: (?:it|that|this))?(?: as| to be)?|as)"
_NOT_IT = r"(?:(?:it|that|this)(?:'s| is| was) not|(?:it|that|this) (?:isn't|wasn't))"
_SORT = re.compile(rf"(?:(?:no|yes|yeah|well|but|oh|wait|actually|sorry|please|ok|okay|sure|jarvis|sir|and|only) )*(?:"
                   rf"(?:(?:{_NOT_IT}|not) (?:a|an) {_BUG} (?:but )?)?(?:{_IT_IS} )?(?:(?:actually|really|just|more|only|meant|supposed|to be|of|like) )*(?:(?:a|an) )?(?:(?:new )?(?P<idea>{_WISHED})|(?P<bug>{_BUG})(?: report)?)"
                   rf"(?: (?:and )?(?:not|rather than|instead of) (?:a |an )?(?:{_BUG}|{_WISHED}))?|"
                   rf"{_NOT_IT} (?:(?:really|actually) )?(?:a|an) (?:(?P<no_bug>{_BUG})|(?P<no_idea>{_WISHED}))|"
                   rf"i(?:'m| am| was) (?:(?:just|only|actually|really) )*(?:(?P<suggesting>suggesting|making a suggestion|requesting|asking for)|(?P<reporting>reporting))(?: (?:it|this|that|something|(?:a|an) (?:new )?(?:{_WISHED}|{_BUG})))?(?: (?:and )?not (?:reporting|suggesting)\b.*)?"
                   r")(?: (?:instead|though|actually|please|really|then))*")
_CALL_OFF = re.compile(r"(?:(?:actually|no|ok|okay|please|jarvis) )*(?:(?:cancel|stop|drop|forget|scrap|never ?mind) (?:(?:the|my|that) )?(?:report|sign ?in)(?: that)?|(?:don't|do not) (?:send|post|report) (?:it|that|the report))")
_LITTLE = frozenset("a an the to of for on in and or is it that you jarvis should could would i my me with when he please be can".split())

OFFERS = ["Shall I report that as a problem on my GitHub page, {user}? It's public, so",
          "Might I report that as a problem, {user}, so it can be fixed? My GitHub page is public, so"]
SORRY = ["I'm sorry, {user}, I'm not doing well here. Shall I report it as a problem, so it gets fixed? My GitHub page is public, so"]
LATE = "Shall I report that earlier trouble as a problem on my GitHub page, {user}? It's public, so"
IDEAS = ["I can't do that yet, {user}. Shall I pass it on as a suggestion? My GitHub page is public, so",
         "Shall I put that on my GitHub page as a suggestion, {user}, so I might learn it? It's public, so"]
# A wish for something he can't do is no fault of his. "I couldn't" is not here: he can, and it went wrong.
_CANT_YET = re.compile(r"\bi(?:'m afraid i)? (?:can't|cannot)\b|\bi(?:'m| am) (?:unable|not able) to\b|\bi have no (?:tool|way)\b|\bi don't know how to\b")
_COULD_YOU = re.compile(r"(?:(?:no|ok|okay|so|and|but|well|hey|jarvis|i mean|i meant) )*(?:is there (?:a|any|some) way|is it possible|would it be possible|can (?:you|i|we)|could (?:you|i|we)|are you able|do you (?:have|support)|"
                        r"i(?:'d| would) (?:like|love) (?:it if|you to be able|to be able)|i wish|it would be|you should be able|will you (?:ever )?be able)\b")
CANT = "I said I couldn't do something."
UNABLE = "Something Jarvis can't do yet"
MEANT = {"problem": "something he did wrong", "suggestion": "something he should be able to do, or do better"}
# What a report is called when all there is to go by is how it went. The first that fits.
_CALLED = ((LOOPING, "Jarvis kept repeating himself"), ("The user had to ask for the same thing again.", "Jarvis had to be asked twice"), (FED_UP, "Jarvis got something wrong and it was frustrating"),
           ("The user complained about how I handled it.", "Jarvis handled a request badly"), ("The user had to correct me.", "Jarvis had to be corrected"),
           (CANT, "Jarvis couldn't do something he was asked"), ("The model I asked failed to answer.", "Jarvis got no answer from the model"))
UNSAID = "Something went wrong with Jarvis"


@dataclass
class Draft:
    kind: str                      # problem or suggestion
    sure: bool = False             # they said themselves which of the two it is
    what: str = ""                 # what the user wants said, or asked for, cleaned
    own: bool = False              # `what` was said to be published
    notes: list[str] = field(default_factory=list)  # from Jarvis's own record
    code: str = ""                 # what failed and where, the same on every computer
    name: str = ""                 # what it was about, when `what` doesn't say
    ref: str = field(default_factory=lambda: os.urandom(4).hex())
    expires: float = 0
    form: bool = False             # they'd rather have GitHub's form in the browser
    asking: bool = False           # he has asked what went wrong, and waits to hear
    headline: str = ""             # a title a model wrote for it
    words: str = ""                # what they said themselves, when a model has written `what`
    steps: list[str] = field(default_factory=list)  # how to make it happen again
    log: list[str] = field(default_factory=list)    # the conversation around it, one text for each exchange
    why: set[str] = field(default_factory=set)      # the signs of trouble it was made for
    left: str = ""                 # what stands for the request when that is left out: the kind of thing it was
    vague: bool = False            # `name` only says how it went, so another of that name need not be the same
    same: dict | None = None       # the one like it on the page, once the user has heard of it

    @property
    def empty(self) -> bool:
        """Nothing in it says what went wrong: that has to come from the user."""
        return not (self.what or self.code or self.name)

    @property
    def called(self) -> bool:
        """Whether its name says what it is about. How it went does not, and a suggestion is named after what they wanted."""
        return not self.vague or bool(self.kind == "suggestion" and self.what)

    @property
    def title(self) -> str:
        wish = self.kind == "suggestion" and self.vague
        about = self.headline or (self.what if self.own or not self.name or wish and self.what else UNABLE if wish else self.name)
        about = re.split(r"(?<=[.!?])\s", about)[0].rstrip(".")
        if len(about) > LONGEST_TITLE:
            about = about[:LONGEST_TITLE].rsplit(" ", 1)[0].rstrip(",;:") + "..."
        return f"{self.kind.capitalize()}: {about}"

    def story(self) -> str:
        """What happened, in words."""
        if self.headline:
            return self.what + (f'\n\nIn their own words: "{self.words}"' if self.words else "")
        what = self.what if self.own or not self.what else f'I asked: "{self.what}"'
        return what or "(What I asked is left out, as it may be personal" + (f": {self.left}" if self.left else "") + ".)"

    def noted(self) -> str:
        return "\n".join(f"- {x}" for x in [*self.notes, *([f"Code: {self.code}"] if self.code else []), f"Reference: {self.ref}"])

    def _parts(self) -> list[tuple[str, str]]:
        return [*([("How to make it happen again", "\n".join(f"{n}. {s}" for n, s in enumerate(self.steps, 1)))] if self.steps else []), ("What Jarvis noted", self.noted()),
                *([("The conversation around it", "Private things were taken out. [Brackets] say what kind of thing was there.\n\n```text\n" + "\n".join(self.log) + "\n```")] if self.log else [])]

    def fields(self) -> dict[str, str]:
        """What GitHub's form is filled in with. The names are those of the forms' own fields (.github/ISSUE_TEMPLATE)."""
        return {"template": f"{self.kind}.yml", "title": self.title, "what": self.story(),
                "details": "\n\n".join(text if at == "What Jarvis noted" else f"{at}:\n\n{text}" for at, text in self._parts())}

    def as_posted(self) -> dict[str, str]:
        """The same as an issue, as the form would lay it out."""
        first = "What happened?" if self.kind == "problem" else "What's the idea?"
        return {"title": self.title, "body": "\n\n".join(f"### {at}\n\n{text}" for at, text in [(first, self.story()), *self._parts()])}

    def trim(self):
        self.what = self.what if len(self.what) <= LONGEST_WHAT else self.what[:LONGEST_WHAT].rstrip() + "..."
        self.words = self.words if len(self.words) <= LONGEST_WHAT else self.words[:LONGEST_WHAT].rstrip() + "..."
        while len("\n".join(self.log)) > LONGEST_LOG:
            self.log.pop(0)

    def fit(self, page: "Page"):
        """Make it short enough to go in an address."""
        while len(page.form(self)) > LONGEST:
            if self.log:
                self.log.pop(0)
            elif self.headline and self.words:
                self.words = ""
            elif self.steps:
                self.steps.pop()
            elif len(self.notes) > 1:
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
    if not draft.called and not draft.code:
        return None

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
        self.write = None              # asks a model to write a report up, set by Brain (report_writer.py)
        self.holding = None            # says that this takes a moment, while a request is being answered
        self._held: Draft | None = None  # approved, and posted once they have signed in
        self._recent = deque(maxlen=REMEMBER)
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
        offer = super().after(entry, hold=hold or self.far() or self._held is not None)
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
        if draft.kind == "suggestion":
            offer = choose(IDEAS).format(user=self.user)
        elif draft.why & {FED_UP, LOOPING} and offer != self.late.format(user=self.user):
            offer = choose(SORRY).format(user=self.user)
        return f"{offer} {self._shown()}"

    def _shown(self) -> str:
        """The end of the offer. What would be sent is on the display by then."""
        if self.offer.empty:
            return "I'd only send what you tell me."
        if self._show():
            return "what I'd send is on your display, with private things left out." + self._or_else() + ("" if self.posts or not self.can_sign_in else " You'd sign in to GitHub once first.")
        return "I'd leave private things out, and GitHub shows you all of it before it goes." + self._or_else()

    def _or_else(self) -> str:
        """How to say that it is the other kind. After a crash, or when they said which it is, there is nothing to ask."""
        d: Draft = self.offer
        return "" if d.sure or d.code else f" If it's {'an idea' if d.kind == 'problem' else 'a problem'} instead, just say so."

    def _make(self, since: int, why: list[str]):
        """A draft of what happened from exchange `since` on, with nothing in it that may be private."""
        names, draft = self._names(), Draft("problem", expires=time.time() + OFFER_SECONDS, why=set(why))
        draft.notes = [w for w in dict.fromkeys(why) if w != "The user asked me to report this."]
        about = in_public.topics([x.entry for x in self._recent], names, grumble=_grumble)
        for x, topic in ((x, topic) for x, (topic, _) in zip(self._recent, about) if x.n >= since):
            steps = [s for s in x.entry.get("steps") or [] if isinstance(s, dict)]
            said = str(x.entry.get("text", ""))
            if said and not draft.what and not _grumble(said):  # a complaint is in the conversation, and isn't what they wanted done
                draft.what = in_public.asked(said, names=names, topic=topic)
            if said and not draft.left and (topic or not _grumble(said)):
                draft.left = in_public.kind_of(said, topic)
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
        if not (draft.code or draft.name):
            draft.name = next((called for sign, called in _CALLED if sign in why), "")
            draft.vague = bool(draft.name)
            if self._wished(since, set(why)):
                draft.kind = "suggestion"
        recent = list(self._recent)
        first = next((i for i, x in enumerate(recent) if x.n >= since), len(recent))
        draft.log = self._log(recent[max(0, first - 1):][-MOST_SAID:], names)  # from just before it began
        self._finish(draft)

    def _wished(self, since: int, why: set[str]) -> bool:
        """Whether all that happened is that they asked for something he can't do."""
        asked = [x.entry for x in self._recent if x.n >= since and _COULD_YOU.match(_words(str(x.entry.get("text", ""))))
                 and not x.entry.get("steps") and _CANT_YET.search(str(x.entry.get("reply", "")).lower().replace("’", "'"))]
        return bool(asked) and why <= {CANT, "The user had to ask for the same thing again.", LOOPING}

    def _log(self, exchanges, names) -> list[str]:
        first = min((x.n for x in exchanges), default=0)
        return in_public.conversation([(x.at, x.entry) for x in exchanges], names, before=[x.entry for x in self._recent if x.n < first],
                                      same=alike, cant=lambda reply: bool(_CANT.search(reply.lower())), grumble=_grumble)

    def _write_up(self, d: Draft, said: str = ""):
        """Have a model turn it into a report. It gets what may be public and nothing else. Without one the draft stays as it is."""
        names, recent = self._names(), list(self._recent)
        log = d.log or ([] if d.kind == "suggestion" else self._log(recent, names))
        got = report_writer.write(self.write, d.kind, said, d.notes, log, names, meanwhile=self.holding, sure=d.sure or bool(d.code))
        if got:
            d.kind = got.kind or d.kind
            d.headline, d.what, d.own, d.steps, d.words, d.vague = got.title, got.what, True, got.steps, said, False
        if d.log or d.kind == "suggestion":
            return
        if got:  # the exchanges it says this is about, and those in between, as they were numbered for it
            about = [n for n in got.about if 0 < n <= len(recent)]
            chosen = recent[min(about) - 1:max(about)][-MOST_SAID:] if about else []
        else:
            chosen = [x for x in recent if time.time() - x.at < STILL_ABOUT][-3:]
        d.log = self._log(chosen, names)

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
        draft.trim()
        if not draft.empty and not (self.posts or self.can_sign_in):  # it goes as an address, and he shows what goes
            draft.fit(self.page)
        self.offer = draft

    def _names(self) -> list[str]:
        try:
            return [str(n) for n in self.names() if n]
        except Exception as e:  # a file of theirs that can't be read
            print(f"[reports] {e.__class__.__name__}: {e}")
            return []

    def _text(self) -> str:
        f = self.offer.as_posted()
        how = f"as {self.github.login}, where anyone can read it. It is posted when you say yes." if self.posts else \
            (f"where anyone can read it. You aren't signed in to GitHub yet: on your yes I open that, once, and post this as soon as you're in. An account is free, at {JOIN}\n\n"
             "Say “use the form” to send it from your browser without signing in here.") if self.can_sign_in else \
            "under your GitHub name, where anyone can read it. You can change it there before you press Create."
        kind, other = self.offer.kind, "suggestion" if self.offer.kind == "problem" else "problem"
        return (f"**This is filed as a {kind}**: {MEANT[kind]}. If it's {MEANT[other]}, say “it's a {other}”.\n\nThis would go to github.com/{self.page.repository}, {how} "
                f"Say “leave out ...” to take something out now{', “leave out the conversation” to send it without that,' if self.offer.log else ''} or “yes, and say ...” to add to it."
                f"\n\n---\n\n**{f['title']}**\n\n{f['body']}")

    @property
    def posts(self) -> bool:
        """Whether a yes posts it, rather than opening the form. Only what they have seen whole is posted."""
        return bool(self.stage and self.github and self.github.login)

    @property
    def can_sign_in(self) -> bool:
        """Whether a yes can lead to a sign-in, and then to it being posted."""
        return bool(self.stage and self.github and self.github.available and not self.github.login)

    def _show(self) -> bool:
        if self.stage:
            self.stage.put_up("Problem report" if self.offer.kind == "problem" else "Suggestion", self._text(), key="report")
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
        if self._held and _CALL_OFF.fullmatch(_words(text)):
            self._held = None
            self.github.stop()
            return f"Very good, {self.user}. I won't post it."
        held, sort = self._held, _sort(text)
        if held and sort:
            held.kind, held.sure = sort, True
            return f"I'll post it as a {sort} then, {self.user}, once you're signed in."
        said = re.sub(r"^(?:(?:hey|ok|okay) )?jarvis\b[,:]? ?|[.?!]+$", "", " ".join(text.replace("’", "'").split()), flags=re.I)
        said = said[len(said) - len(_LEAD.sub("", said.lower())):]  # "can you", "please"
        plain = _words(said)
        if _NEWS.fullmatch(plain):
            return self._news(plain)
        said_of_it = self._about_sign_in(plain)
        if said_of_it:
            return said_of_it
        new, told = _NEW.fullmatch(said.lower()), _SAID.fullmatch(said.lower())
        this = _THIS.fullmatch(plain)
        if not (new or told or this):
            return None
        if self.far():
            return f"I'll need you at your computer for that, {self.user}. GitHub opens in the browser there."
        if self._full():
            return f"I've opened {MOST_A_DAY} reports today, {self.user}, which is as many as I do in a day, so the page stays useful. Tell me again tomorrow."
        if told or new:
            m, by = told or new, (told or new).groupdict()
            idea = any(by.get(k) for k in ("idea", "mine", "also", "filed", "feature"))
            at = next((k for k in (("more",) if new else ("bug", "idea", "also")) if by.get(k)), None)
            self._finish(Draft("suggestion" if idea else "problem", sure=True))
            if at:
                return self._told(said[m.start(at):m.end(at)])
            return self._what()
        if not self._recent:
            return f"There's nothing to report yet, {self.user}. Nothing has happened since I started."
        by = this.groupdict()
        return self._from_the_log("suggestion" if by["idea"] or by["an_idea"] or by["as_idea"] else "problem" if by["bug"] or by["a_bug"] or by["as_bug"] else "")

    def _from_the_log(self, kind: str = "", unsaid: bool = False) -> str:
        """A report of what just happened, with nothing more from them. kind: what they called it, if they did.
        unsaid: they can't say what it was, so it goes all the same."""
        if not self._recent:
            return self._what()
        self._make(self._troubles[0].n if self._troubles else self._recent[-1].n, [t.what for t in self._troubles])
        self._troubles = []
        d: Draft = self.offer
        d.kind, d.sure = kind or d.kind, bool(kind)
        if d.empty and unsaid:
            d.name, d.vague = UNSAID, True
        if d.empty:
            return self._what()
        if d.code or any(in_public.tells(x) for x in d.log):  # else there is nothing to write from
            self._write_up(d)
        self._finish(d)
        return self._ready()

    def _what(self) -> str:
        self.offer.expires, self.offer.asking = time.time() + DESCRIBE_SECONDS, True
        if self.offer.kind == "suggestion":
            return f"What's the idea, {self.user}?"
        return f"What went wrong, {self.user}? Roughly is fine, I'll work out the rest."

    def _told(self, text: str) -> str:
        """They have said what to report, in words meant for it."""
        d: Draft = self.offer
        d.what, d.own, d.asking = in_public.told(text, self._names()), True, False
        d.what = d.what[:1].upper() + d.what[1:]
        self._write_up(d, d.what)
        self._finish(d)
        return self._ready()

    def _ready(self, first: str = "") -> str:
        self.offer.expires = time.time() + OFFER_SECONDS
        kind = self.offer.kind
        where = f"I've put it down as a {kind}, and what I'd send is on your display" if self._show() else f"I'd send this as a {kind}: {self.offer.title.partition(': ')[2]}"
        where += "." + self._or_else()
        if self.can_sign_in:
            return f"{first}{where} My GitHub page is public, {self.user}, and you'd sign in to GitHub once first. Shall I open that, and post it when you're in?"
        return f"{first}{where} My GitHub page is public, {self.user}. Shall I {f'post it there as {self.github.login}' if self.posts else 'open it there, filled in'}?"

    def _answer(self, text: str) -> str | None:
        d: Draft = self.offer
        said = _words(text)
        sort = _sort(text)
        if sort:
            return self._sorted(sort)
        if _THEIR_REQUEST.fullmatch(said):  # what they had asked for, and nothing to put on a public page
            return None
        kind = self._yes_or_no(said)
        if d.asking:
            if d.kind == "problem" and _DUNNO.fullmatch(said):
                return self._from_the_log("problem", unsaid=True)
            if _NEW.fullmatch(re.sub(r"^(?:(?:no|sorry|wait|actually|well|oh)\b[, ]*)+|[.!]+$", "", text.lower().replace("’", "'"))):
                return None  # "no, I have an idea for you": a new one
            if kind == "no":
                return self.decline()
            if kind == "yes" or len(said.split()) < 2:
                return self._what()
            if text.rstrip().endswith("?") or len(said.split()) < 6 and quick_actions(text):
                return None  # they went on to something else
            return self._told(text)
        if _FORM.fullmatch(said) and not d.empty:
            d.form = True
            return self._go(sure=d.same is not None)
        if _ANYWAY.fullmatch(said) and d.same is not None:
            return self._go(sure=True)
        if _PREVIEW.fullmatch(said):
            if d.empty:
                return f"Only what you tell me, {self.user}. Shall I report it?"
            return self._ready() if self.stage else f"I'd send this: {d.title}. {d.story()} Shall I?"
        out = _OUT.fullmatch(said)
        if out:
            return self._leave_out(next(v for v in out.groupdict().values() if v))
        if re.search(r"\b(e-?mail|mail|draft)\b", said):
            return None
        more = _AND_SAY.match(" ".join(text.split()))
        if more:
            d.what = f"{d.what if d.headline else d.story() if d.what else ''} {in_public.told(more['more'], self._names())}".strip()
            d.own = True
            self._finish(d)
            return self._ready("I've added that. ")
        if kind == "yes":
            return self._go(sure=d.same is not None)
        return self.decline() if kind == "no" else None

    def _sorted(self, kind: str) -> str:
        """They have said which of the two it is. Nothing goes on that alone: he asks again."""
        d: Draft = self.offer
        already, d.kind, d.sure = d.kind == kind, kind, True
        if d.empty:
            return self._what()
        if not already:
            d.same = None  # what is like it is looked for among the others of its kind
        self._finish(d)
        return self._ready()

    def _leave_out(self, what: str) -> str:
        """ "Leave out Omar", "take out what I asked"."""
        d: Draft = self.offer
        if _THE_LOG.fullmatch(what):
            d.log = []
        elif _MY_WORDS.fullmatch(what):
            if d.own and not d.words or not (d.code or d.name or d.words):
                self._finish(Draft(d.kind, d.sure))
                return self._what()
            d.what, d.words, d.log = d.what if d.words else "", "", []
        else:
            whole = lambda: (d.what, d.headline, d.words, *d.notes, *d.steps, *d.log)
            was = whole()
            cut = lambda text: re.sub(rf"(?<!\w){re.escape(what)}(?!\w)", GONE, text.replace("’", "'"), flags=re.I)
            d.what, d.headline, d.words = cut(d.what), cut(d.headline), cut(d.words)
            d.notes, d.steps, d.log = ([cut(x) for x in part] for part in (d.notes, d.steps, d.log))
            if was == whole():
                d.expires = time.time() + OFFER_SECONDS
                return f"I can't find “{what}” in it, {self.user}. {'Shall I send it as it is?' if self.posts or self.can_sign_in else 'You can change anything on the GitHub page before it goes. Shall I open it?'}"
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
        if self.can_sign_in and not d.form:
            return first + self._sign_in_and_post(d)
        if self.posts and not d.form:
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
                return f"{first}It's posted as a {d.kind}, {self.user}, number {n}. I'll tell you when it's answered or {'fixed' if d.kind == 'problem' else 'done'}."
        d.fit(self.page)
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

    def _sign_in_and_post(self, d: Draft) -> str:
        """They have seen it and said yes: post it as soon as they are signed in."""
        self.offer, self._held = None, d
        return self.sign_in()

    def _post_held(self) -> str:
        d, self._held = self._held, None
        if d is None:
            return ""  # called off meanwhile
        self.offer = d
        return self._go(sure=True)

    def _form_for_held(self) -> str:
        d, self._held = self._held, None
        if d is None:
            return ""
        self.offer, d.form, d.expires = d, True, time.time() + OFFER_SECONDS
        return "Your report isn't sent yet. Shall I open it as a form in your browser instead?"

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
        """Show the code, open GitHub's page and wait there. then: what to do once they are in, which gives what to say. Without it that is
        posting the report that waits for this, if there is one."""
        g, failed = self.github, lambda: ""
        if then:
            self._held = None
        elif self._held:
            then, failed = self._post_held, self._form_for_held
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
            instead = failed()
            return (f"I can't reach GitHub just now, {self.user}. {instead or 'Try me again later.'}" if e.kind == "offline" else
                    f"GitHub isn't taking sign-ins for this version of me, {self.user}. {instead or 'Reports still work through your browser.'}")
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
                    said = f"{said} {then()}".strip()
            except GitHubError as e:
                if str(e) == "stopped":
                    return
                instead = failed()
                said = {"late": f"The GitHub code ran out, {self.user}. Say sign in to GitHub for a new one.",
                        "unsafe": f"This computer has nowhere safe to keep your GitHub sign-in, {self.user}, so I haven't kept it."}.get(e.kind, f"The GitHub sign-in wasn't finished, {self.user}.")
                if instead:
                    said = f"{said.removesuffix(' Say sign in to GitHub for a new one.')} {instead}"
            except Exception as e:
                print(f"[github] {e.__class__.__name__}: {e}")
                said = f"Something went wrong with the GitHub sign-in, {self.user}. {failed()}".strip()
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


def _sort(text: str) -> str:
    """Which of the two kinds they say it is, or ""."""
    m = _SORT.fullmatch(_words(text))
    if not m:
        return ""
    return "suggestion" if m["idea"] or m["no_bug"] or m["suggesting"] else "problem"


def _grumble(text: str) -> bool:
    """Whether they are complaining about him."""
    clauses = [_LEAD.sub("", c.strip()) for c in re.split(r"[.?!,;]+", str(text).lower().replace("’", "'"))]
    return any(p.match(c) for c in clauses for p in (_COMPLAINT, _CORRECTION, _FED_UP, _HUFF))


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
