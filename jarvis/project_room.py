"""A Claude project on the display: "open project Jarvis", "what threads are running?", "show me what suggestion two would look like".

What a project's screen shows is read from a copy of its conversation (projects.py) and kept in a file, so the screen opens at
once from what was last read, says how old that is, and brings itself up to date a moment later. While the computer is in use
the kept copies are renewed now and then too.

A preview is a drawing of an idea that isn't built: Claude writes a page that plays like a short film, with no code in it, and the
display shows it in a frame that can reach nothing (see PREVIEW_POLICY). Nothing is built until the user says yes, and then the
project is told so.

About permission. A message from here reaches a project marked as automated and never counts as the user's own approval, and a
prompt in a thread ("Allow this?") can only be answered in that thread. So a choice or an answer in words is passed on, and for
anything that takes the user's own press he opens the thread instead of pretending.
"""
from __future__ import annotations

import hashlib
import json
import re
import tempfile
import threading
import time
import webbrowser
from collections import Counter
from difflib import SequenceMatcher
from pathlib import Path

from . import file_io, model_answers
from .actions.pc import ActionError
from .actions.runner import Action, confirm_reply
from .codex_backend import CodexError
from .personality import normalize
from .projects import _SESSION, MaybeSent, _ago, _lead, _tidy, _when, _why

FRESH = 5 * 60              # seconds a reading is shown without another one
REFRESH_HOURS = 6           # how old a kept screen may get while the computer is in use
IN_USE = 2 * 3600           # seconds since he was last asked for anything
PLAN_LIMIT = 80             # percent of the plan used, from which he only reads when asked
DAY = 24 * 3600
RETRY = 30 * 60             # after a reading by himself failed
THREADS, NEXT, IDEAS = 40, 5, 5
OPEN = ("waiting", "review", "failed", "working")
ORDER = {s: i for i, s in enumerate((*OPEN, "done"))}
YES_SECONDS = 150           # how long a bare "yes" is about the preview
BUILD_SECONDS = 2 * 3600    # and "build it"
PREVIEWS = 40               # kept on disk
MAX_PAGE = 400_000

PREVIEW_POLICY = "sandbox; default-src 'none'; style-src 'unsafe-inline'; img-src data:; font-src data:"

READ = """That is the conversation of a Claude project called "{name}", up to now. Don't continue it. You are preparing the
screen on which {assistant}, a voice assistant, shows its owner how the project stands. Go only by the conversation. Leave out
what it doesn't say, and never guess. Write plainly for the owner: no markdown, no ids or file paths in the texts.

Write one JSON object and nothing else, in this form:
{{"latest": "date and time of the newest message there, such as 2026-01-31T14:05Z, leaving out this one and any spoken to {assistant}",
 "about": "what this project makes, in at most 12 words",
 "now": "how it stands, in one or two short sentences to be said aloud, starting with what waits on the owner if anything does",
 "look": "how the thing it makes looks: colours, type, style, what is on its main screen. Empty if the conversation doesn't say",
 "threads": [{{"title": "the thread's own title, word for word", "state": "waiting, review, failed, working or done",
   "note": "what it is doing or what came out of it, at most 12 words",
   "asks": "only when it waits on the owner: what they have to do or decide, at most 20 words",
   "press": true}}],
 "next": ["what comes next, at most 12 words each"],
 "ideas": [{{"title": "at most 6 words", "what": "what the owner would see or be able to do, one or two sentences", "from": "project or you"}}]}}

threads: every one that isn't finished, and those finished in the last 24 hours, newest first, at most {threads}. A thread counts as
done when its work has ended. "press" is true when only the owner can settle it in the app itself: a permission prompt, approving a merge
or a purchase, signing in. It is false for a choice or an answer that can be given in words. Leave out "asks" and "press" otherwise.
next: at most 4. ideas: up to 5 things not started and not turned down: first those already suggested in the conversation ("from": "project"),
then, if there are fewer than 3, your own ("from": "you"), each something that can be seen on a screen."""

DRAW = """Make a preview of something that has not been built yet, so that the owner can see what it might look like before deciding.

The project: {name}. {about}
{look}
The idea: {title}. {what}
{change}
Write one complete HTML page that plays like a short film of this idea in use: the real screen it would be on, with believable
made-up content, moving through two to four moments and then starting again (12 to 20 seconds in all). It should look like a finished,
well-designed product, not a wireframe, and make the idea clear with no explanation.

Rules, as the page is shown in a sealed frame:
- HTML, CSS and inline SVG only. No JavaScript, no links, no forms, nothing loaded from elsewhere: no web fonts or outside pictures.
- All movement with CSS animations (@keyframes, one shared duration, infinite). Use only transform and opacity where you can.
- The frame is always exactly 1280 by 720 pixels, and is then shown smaller. Lay it out in pixels for that size, with nothing outside it
  and no scrolling. Text is at least 20 pixels. A phone app is drawn as a phone, 660 pixels tall, in the middle of the frame.
- Give every text its own room. No two texts may touch or overlap at any moment, and none may be cut off: work out the widths and heights.
- With prefers-reduced-motion, show the most telling moment, still.
- Invent people and places. No real person's name, logo or photograph.
- Never write that it is finished, live or available, and no caption about it being a preview: that is said beside it."""
DRAWN = {"type": "object", "properties": {
    "said": {"type": "string", "description": "What the preview shows, in one short sentence to be said aloud, starting with a noun or 'It'"},
    "page": model_answers.HTML_PAGE},
    "required": ["said", "page"], "additionalProperties": False}

# ---------- what was asked ----------
_ON = r"(?: (?:up )?on (?:the |my |your )?(?:screen|display|hud))?"
_NAMED = r"(?:the |my |our |this )?(?:claude )?(?:project (?P<a>.+?)|(?P<b>.+?) project)"
_OPEN = re.compile(rf"(?:open(?: up)?|show(?: me)?|bring up|pull up|put up|load(?: up)?|go to|switch to|let's (?:open|work on|look at|see)) {_NAMED}(?:'s (?:screen|page|board))?{_ON}", re.I)
_OPEN_ALL = re.compile(rf"(?:open(?: up)?|show(?: me)?|bring up|pull up|put up) (?:all (?:of )?)?(?:my|the|our) (?:claude )?projects{_ON}", re.I)
_CLOSE = re.compile(rf"(?:close|put away|hide|take down) (?:{_NAMED}|(?:the |my |this |that )?(?:project(?: screen| board)?|preview)){_ON}", re.I)
_IN = r"(?: (?:in|on|for|of) (?P<where>.+?))?"
_THREADS = re.compile(
    rf"(?:(?:what|which)(?:'s| are| is)?(?: all)?(?: of)?(?: the| my)? (?:(?:running|open|active|working) )?threads? (?:is |are )?(?:running|working|open|active|going(?: on)?|there)(?: right now| now| at the moment)?|"
    rf"(?:show(?: me)?|open|bring up|pull up|put up|list)(?: all)?(?: of)?(?: the| my)? (?:(?:running|open|active|working|current) )?threads(?: (?:that are )?(?:running|open|working))?|"
    rf"how many threads (?:are|do i have) (?:running|open|working|going|active)(?: right now| now)?){_IN}{_ON}", re.I)
_WAITING = re.compile(r"(?:what|which threads?|who)(?:'s| is| are)? (?:waiting (?:for|on) me|needs? (?:me|my (?:permission|approval|answer|okay|ok)))(?: in (?P<where>.+? project|project .+?))", re.I)
_REFRESH = re.compile(r"refresh(?: (?:it|this|that|the (?:project|screen|threads|board)))?|(?:is (?:this|that) (?:up to date|current)|read it again)", re.I)
_OPEN_THREAD = re.compile(r"(?:open(?: up)?|go to|take me to|show(?: me)?|bring up|pull up) (?:the |that |my )?(?:thread (?:called |named |about |on )?(?P<a>.+)|(?P<b>.+?) thread)(?: in (?:the app|claude|my browser))?", re.I)
_TELL_THREAD = re.compile(r"(?P<verb>tell|ask|message|let|answer|reply to) (?:the |that |my )?(?P<t>[\w'’&. -]{2,60}?) thread(?: know)?[,:]? (?:to |that )?(?P<rest>.+)", re.I)
_GRANT = r"(?:permission|approval|the go[- ]ahead|a go[- ]ahead|the (?:okay|ok|green light)|my (?:permission|approval|okay|ok|yes|blessing)|a yes)"
_ALLOW = re.compile(
    rf"(?:(?:approve|allow|accept|okay|ok|green ?light|authori[sz]e)|(?:say |tell )?yes to|give(?: {_GRANT} to)?) (?:the |that |my )?(?P<a>.+?) threads?(?: {_GRANT})?(?: to (?P<do_a>.+))?|"
    rf"let (?:the |that |my )?(?P<b>.+?) threads? (?P<do_b>go ahead|proceed|carry on|continue|do it|merge.*)|"
    rf"(?:approve|allow|green ?light|okay|say yes to) (?P<all>everything|all of (?:them|it|those)|them all|all)(?: (?:that's |that is )?waiting(?: (?:for|on) me)?)?|"
    rf"give (?P<all2>them all|all of them|everyone|every thread|all (?:the |my )?threads) {_GRANT}(?: to (?P<do_c>.+))?", re.I)
_IDEA = r"(?:suggestion|idea|option|number|preview)"
_NUMBER = {"one": 1, "first": 1, "two": 2, "second": 2, "to": 2, "too": 2, "three": 3, "third": 3, "four": 4, "fourth": 4, "for": 4, "five": 5, "fifth": 5, "last": -1}
_LOOKS = re.compile(rf"(?:can (?:i|you) )?(?:show(?: me)?|see|let me see|draw(?: me)?) (?:what|how) (?P<x>.+?) (?:would|might|could|will|is going to)(?: be)? look(?:s|ing)?(?: like)?{_IN}{_ON}", re.I)
_PREVIEW = re.compile(rf"(?:show(?: me)? (?:a |the )?(?:preview|mock ?up) (?:of|for)|preview|mock ?up|make (?:me )?a (?:preview|mock ?up) (?:of|for)|generate a preview (?:of|for)) (?P<x>.+?){_IN}{_ON}", re.I)
_SHOW_IDEA = re.compile(rf"show(?: me)? (?P<x>(?:the )?(?:{_IDEA} (?:number )?\w+|\w+ {_IDEA}))", re.I)
_BUILD = re.compile(r"(?:(?:yes|yeah|yep|sure|ok|okay|perfect|great|nice|love it|i (?:love|like) it)[, ]+(?:please )?)*(?:(?:please )?(?:go ahead(?: and)? )?(?:build|make|start(?: building)?|do) (?:it|that|this)(?: one)?(?: then| now| please| for real| for me)?|"
                    r"start building(?: (?:it|that|this))?|have (?:them|claude|it) build (?:it|that|this)|build (?:it|that|this) in(?:to)? .+)", re.I)
_BUILD_IDEA = re.compile(rf"(?:build|start(?: building| on| with)?|go (?:ahead )?with|do) (?P<x>(?:the )?(?:{_IDEA} (?:number )?\w+|\w+ {_IDEA}))", re.I)
_DROP = re.compile(r"(?:no[, ]+)?(?:(?:don't|do not) (?:build|make|do|start) (?:it|that|this)|leave it|not (?:this|that) one|scrap (?:it|that|the preview)|not now|never ?mind|i don't (?:like|want) it)", re.I)
_AGAIN = re.compile(r"(?:draw|try|make|do) (?:it|that|the preview|another(?: one)?) (?:again|differently|another way)|(?:draw |try |make )?another version|play it again", re.I)
_CHANGE_IT = re.compile(r"(?:(?:yes|yeah|no|ok|okay|but|and)[, ]+)*(?:can you )?(?P<c>(?:make|try|change|turn|move|put|give) (?:it|the preview|the drawing)\b.{3,}|(?:same|the same|that) but .+)", re.I)
_LINK = re.compile(r"(?:link(?: up)?|connect|add)(?: (?:yourself|jarvis) to)? (?:the |my |our |this )?(?:claude )?(?:project (?P<a>.+?)|(?P<b>.+?) project)(?: (?:to|with) (?:you|yourself|jarvis))?", re.I)
# "Open project proposal" is a file, and Project Zomboid a game.
_NOT_ONE = re.compile(r"\b(?:proposal|plan|plans|folder|files?|documents?|docs?|report|zomboid|cars|gutenberg|brief|notes?|slides?|presentation|manager|settings)\b", re.I)


def _short(text, limit: int) -> str:
    text = " ".join(str(text or "").split())
    return text if len(text) <= limit else text[:limit].rsplit(" ", 1)[0].rstrip(",;:.") + "..."


def _dicts(value) -> list[dict]:
    return [v for v in value if isinstance(v, dict)] if isinstance(value, list) else []


def read_copy(copy: str) -> dict:
    """What has to be exact, from the copy of the conversation itself: the project's id, when it last heard anything, and its threads."""
    said = []
    for line in copy.splitlines():
        try:
            content = (json.loads(line).get("message") or {}).get("content")
        except (ValueError, AttributeError):
            continue
        for b in [{"type": "text", "text": content}] if isinstance(content, str) else _dicts(content):
            inner = b.get("content") if b.get("type") == "tool_result" else b.get("text")
            said += [inner] if isinstance(inner, str) else [str(x.get("text", "")) for x in _dicts(inner)]
    text = "\n".join(said)
    threads = {}
    for m in re.finditer(r'\{[^{}]*"thread_id":\s*"cmsg_\w+"[^{}]*\}', text):  # each time the project looked at its list. The last one counts
        try:
            t = json.loads(m[0])
        except ValueError:
            continue
        if t.get("title") and t.get("state"):
            threads[t["thread_id"]] = t
    ids, times = Counter(re.findall(r'<project id="(chan_\w+)"', text)), [_when(t) for t in re.findall(r'current-time="([^"]+)"', text)]
    return {"chan": ids.most_common(1)[0][0] if ids else "", "latest": max((t for t in times if t), default=None), "threads": list(threads.values()),
            "links": {title: tid for title, tid in re.findall(r"\[([^\]\n]{3,90})\]\(#(cmsg_\w+)(?:/cmsg_\w+)?\)", text)}}


def _alike(a: str, b: str) -> float:
    return SequenceMatcher(None, a.lower(), b.lower()).ratio()


def read_out(said: str, exact: dict, now: float) -> dict:
    """The reading in a model's answer, with everything in it checked and cut to size. exact is from read_copy.
    ValueError if there is no reading."""
    if not isinstance(said, str):
        raise ValueError("no reading in the answer")
    fence = re.fullmatch(r"(?:Here it is:\s*)?```(?:json)?\s*(.*?)\s*```", said.strip(), re.S)
    try:
        raw = model_answers.read(fence[1] if fence else said, {})
    except model_answers.OddAnswer:
        raise ValueError("no reading in the answer") from None
    if not isinstance(raw, dict) or not (raw.get("now") or raw.get("threads")):
        raise ValueError("no reading in the answer")
    known, threads, seen = list(exact.get("threads") or ()), [], set()
    for t in _dicts(raw.get("threads"))[:THREADS]:
        title, state = _short(t.get("title"), 80), str(t.get("state", "")).lower().strip()
        if not title or state not in ORDER or title.lower() in seen:
            continue
        seen.add(title.lower())
        real = max(known, key=lambda k: _alike(title, k["title"]), default=None)
        if real and _alike(title, real["title"]) >= 0.85:
            known.remove(real)
        else:  # its address may still be in a link someone wrote
            links = exact.get("links") or {}
            near = max(links, key=lambda name: _alike(title, name), default="")
            real = {"thread_id": links[near]} if near and _alike(title, near) >= 0.9 else {}
        mine = state in ("waiting", "review", "failed")
        threads.append({"title": title, "id": real.get("thread_id", ""), "state": state, "note": _short(t.get("note"), 110),
                        "asks": _short(t.get("asks"), 180) if mine else "", "press": mine and t.get("press") is not False,
                        "at": _when(str(real.get("last_activity_at", "")))})
    for k in known:  # finished lately, and left out of the answer
        at = _when(str(k.get("last_activity_at", "")))
        if k["state"] == "done" and at and now - at < DAY and len(threads) < THREADS and k["title"].lower() not in seen:
            threads.append({"title": _short(k["title"], 80), "id": k["thread_id"], "state": "done", "note": "", "asks": "", "press": False, "at": at})
    threads.sort(key=lambda t: (ORDER[t["state"]], -(t["at"] or 0)))
    ideas = [{"title": _short(i.get("title"), 60), "what": _short(i.get("what"), 260), "own": i.get("from") == "you"}
             for i in _dicts(raw.get("ideas")) if i.get("title")][:IDEAS]
    latest = exact.get("latest") or _when(str(raw.get("latest", "")))
    following = raw.get("next") if isinstance(raw.get("next"), list) else []
    return {"chan": exact.get("chan", ""), "latest": min(latest, now) if latest else None, "read": now,
            "about": _short(raw.get("about"), 120), "now": _short(raw.get("now"), 400), "look": _short(raw.get("look"), 700), "threads": threads,
            "next": [_short(n, 110) for n in following if isinstance(n, str) and n.strip()][:NEXT], "ideas": ideas}


# ---------- the preview, made safe to show ----------
_CODE = re.compile(r"<script\b.*?(?:</script\s*>|\Z)|<(?:meta|link|base|iframe|object|embed|form|foreignObject)\b[^>]*>|\son\w+\s*=\s*(?:\"[^\"]*\"|'[^']*'|[^\s>]+)", re.I | re.S)


def clean_page(page: str) -> str:
    """The page a model drew, with nothing live in it. The frame it is shown in allows none of that either. ValueError if it is no page."""
    page = re.sub(r"\A\s*```(?:html)?\s*|\s*```\s*\Z", "", page)
    page = _CODE.sub(" ", page)
    if not re.search(r"<(?:body|main|div|svg|section)\b", page, re.I) or not 400 < len(page) < MAX_PAGE:
        raise ValueError("that isn't a page")
    page = re.sub(r"(<head\b[^>]*>)", r'\1<meta charset="utf-8">', page, count=1, flags=re.I)
    return page if re.match(r"\s*<!doctype", page, re.I) else f"<!DOCTYPE html>\n{page}"


# ---------- in words ----------
def _count(n: int, thing: str) -> str:
    return f"{_NUMBERS[n] if n < len(_NUMBERS) else n} {thing}{'' if n == 1 else 's'}"


_NUMBERS = ("no", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven", "twelve")
STATE = {"waiting": "Waiting for you", "review": "Ready for you to look at", "failed": "Went wrong", "working": "Working", "done": "Finished"}


def progress(threads: list[dict], now: float) -> tuple[int, int]:
    """(finished lately, those and the ones still open)."""
    done = sum(t["state"] == "done" and (not t["at"] or now - t["at"] < DAY) for t in threads)
    return done, done + sum(t["state"] in OPEN for t in threads)


def in_words(name: str, shot: dict) -> str:
    """The screen as plain text, for his other answers and for the phone."""
    lines = [shot["now"], ""]
    if shot["latest"]:
        lines += [f"Last news in the project: {_ago(shot['latest'])}.", ""]
    for state in ("waiting", "review", "failed", "working", "done"):
        some = [t for t in shot["threads"] if t["state"] == state]
        if some:
            lines += [f"### {STATE[state]}", *(f"- {t['title']}{': ' + (t['asks'] or t['note']) if t['asks'] or t['note'] else ''}" for t in some), ""]
    if shot["next"]:
        lines += ["### Next", *(f"- {n}" for n in shot["next"]), ""]
    if shot["ideas"]:
        lines += ["### Suggestions", *(f"{n}. {i['title']}: {i['what']}" for n, i in enumerate(shot["ideas"], 1))]
    return "\n".join(lines).strip()


class Room:
    """The projects' screens and previews. say what is asked with handle(); what is slow is done on a thread of its own."""

    def __init__(self, projects, claude, *, folder: Path | None = None, link=lambda name, session: None, user: str = "sir", assistant: str = "Jarvis",
                 refresh_hours: float = REFRESH_HOURS, model: str = "claude-opus", effort: str = "medium", opener=webbrowser.open,
                 used=lambda: 0.0, now=time.time):
        """link(name, session) links another project and gives the Projects from then on. used: percent of the Claude plan used."""
        self.projects, self.claude, self.link, self.user, self.assistant = projects, claude, link, user, assistant
        if folder is None:
            self._own_folder = tempfile.TemporaryDirectory(prefix="jarvis-previews-", ignore_cleanup_errors=True)
            folder = self._own_folder.name
        self.folder, self.path = Path(folder) / "previews", Path(folder) / ".jarvis_projects.json"
        self.refresh_hours, self.model, self.effort, self.opener, self.used, self.now = refresh_hours, model, effort, opener, used, now
        self.stage = None
        self.announce = None             # announce(text, why=, urgent=), set by main
        self.last_request = lambda: 0.0  # when he was last asked for anything, set by main
        self.playing = lambda: False     # a game is on
        self.on_sent = lambda name, message: None  # told of a message that has gone, set by Brain
        self.action: Action | None = None  # what the last request comes to, for the action runner to ask about and do
        self.current = ""                # the project last on the screen
        self.offer: dict | None = None   # the preview he asked about building, with "until" for a bare yes
        self._reading: set[str] = set()
        self._tried: dict[str, float] = {}
        self._drawing: dict | None = None
        self.on_jobs = lambda: None
        self._lock = threading.RLock()
        self.shots: dict[str, dict] = {}
        self.previews: list[dict] = []   # oldest first
        self.links: dict[str, str] = {}
        try:
            kept = json.loads(self.path.read_text(encoding="utf-8"))
            self.shots = {n: s for n, s in kept["shots"].items() if {"now", "threads", "read", "ideas", "next", "latest", "chan"} <= set(s)}
            self.previews = [p for p in kept["previews"] if (self.folder / f"{p['key']}.html").exists()]
            self.links = kept["links"]
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            pass

    def _save(self):
        with self._lock:
            try:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                part = self.path.with_suffix(".part")
                part.write_text(json.dumps({"shots": self.shots, "previews": self.previews, "links": self.links}, ensure_ascii=False), encoding="utf-8")
                part.replace(self.path)
            except OSError as e:
                print(f"(your projects' screens couldn't be kept: {e})")

    # ---------- understanding ----------
    def handle(self, text: str, asking: bool = False) -> str | None:
        """What to say, or None if `text` is about something else or comes to self.action. asking: another question of his waits for a yes or no."""
        self.action = None
        t = _lead(_tidy(text))
        said = self._link(t)
        if said:
            return said
        said = None if asking else self._answer(t)
        if said:
            return said
        m = _OPEN.fullmatch(t)
        if m:
            return self._open_named(m["a"] or m["b"], plainly=bool(m["a"]))
        if _OPEN_ALL.fullmatch(t):
            return self._open_all()
        if not self.projects:
            return None
        m = _CLOSE.fullmatch(t)
        if m and self._up():
            self.stage.hide("card")
            return "Gone."
        if _REFRESH.fullmatch(t) and self._up("project"):
            self._read_soon(self.current, asked=True)
            return "Having another look. It takes about a minute."
        m = _THREADS.fullmatch(t) or _WAITING.fullmatch(t)
        if m:
            return self._show_threads(m["where"])
        return self._about_idea(t) or self._about_thread(t)

    def answers(self, text: str) -> bool:
        """Whether `text`, heard straight after he said a preview is ready, is about that."""
        t = _lead(_tidy(text))
        return bool(self._bare(t) or self.offer and any(p.fullmatch(t) for p in (_BUILD, _DROP, _CHANGE_IT, _AGAIN)))

    def _bare(self, t: str) -> str | None:
        o = self.offer
        return confirm_reply(t) if o and self.now() < o["until"] else None

    def _project(self, name: str | None):
        """The one named, else the one on the screen, else his own, else the only one."""
        if not self.projects:
            return None
        if name:
            return self.projects.find(re.sub(r"^project | project$", "", name.strip(), flags=re.I))
        return self.projects.find(self.current) if self.current else self.projects.find(self.assistant) or self.projects.projects[0]

    def _up(self, *kinds) -> bool:
        s = self.stage
        return bool(s and "card" in s.open and (s.card or {}).get("kind") in (kinds or ("project", "preview")))

    # ---------- opening ----------
    def _open_named(self, name: str, plainly: bool) -> str | None:
        p = self.projects.find(name) if self.projects else None
        if p:
            return self.open(p)
        # "Open my physics project" is schoolwork. "Open project ShopApp" is one of these.
        if not plainly or _NOT_ONE.search(name) or len(name.split()) > 3 or not self.claude:
            return None
        return self._how_to_link(name)

    def _how_to_link(self, name: str) -> str:
        name = name[:1].upper() + name[1:]
        if self.stage:
            self.stage.put_up(f"Link the {name} project", f"1. Open the {name} project in the Claude app.\n2. Ask there: “What is the session link of this conversation?”\n"
                              f"3. Copy the link. Here, type `link project {name}`, paste the link after it, and press Enter.\n\n"
                              "I only read from it, and ask you before I send anything.", by="user")
        return f"I'm not linked to a project called {name} yet, {self.user}. " + ("What to do is on the display. It takes a minute, once." if self.stage else
               f"Ask Claude in that project for its session link, then type: link project {name}, and paste the link after it.")

    def _link(self, t: str) -> str | None:
        m = _LINK.fullmatch(re.sub(r"[\s,:]*(?:https?://)?\S*(?:session|cse)_\w+\S*$", "", t))
        if not m or not self.claude:
            return None
        name, found = m["a"] or m["b"], _SESSION.search(t)
        if _NOT_ONE.search(name) or len(name.split()) > 3:
            return None
        if not found:
            return self._how_to_link(name) if m["a"] or self.projects and self.projects.find(name) else None
        p = self.projects.find(name) if self.projects else None
        name = p.name if p else name[:1].upper() + name[1:]
        self.links[name] = found[1]
        self.projects = self.link(name, found[1])
        self.shots.pop(name, None)
        self._save()
        self.current = name
        self._show(name)
        self._read_soon(name, asked=True)
        return f"Linked. I'm reading the {name} project now. It takes about a minute."

    def open(self, p) -> str:
        self.current, shot = p.name, self.shots.get(p.name)
        if not shot:
            self._show(p.name)
            self._read_soon(p.name, asked=True)
            return f"I haven't had the {p.name} project up before, {self.user}. Give me a minute to read it."
        self._show(p.name)
        self._read_soon(p.name)
        return f"The {p.name} project, {self.user}. {shot['now']}{self._how_old(shot)}"

    def _how_old(self, shot: dict) -> str:
        return "" if self.now() - shot["read"] < 15 * 60 else f" That was {_ago(shot['read'])}. I'm bringing it up to date."

    def _open_all(self) -> str | None:
        if not self.projects or not self.stage:
            return None
        if len(self.projects.projects) == 1:
            return self.open(self.projects.projects[0])
        lines = []
        for p in self.projects.projects:
            shot = self.shots.get(p.name)
            lines += [f"### {p.name}", f"{shot['now']} (read {_ago(shot['read'])})" if shot else "Not read yet.", f"Say “open project {p.name}”.", ""]
        self.stage.put_up("Your projects", "\n".join(lines), by="user", private=True)
        return f"You have {_count(len(self.projects.projects), 'project')}, {self.user}. Which one shall I open?"

    def _show(self, name: str):
        if self.stage:
            self.stage.put_up(name, **self._card(name), by="user")

    def _card(self, name: str) -> dict:
        shot = self.shots.get(name)
        done, of = progress(shot["threads"], self.now()) if shot else (0, 0)
        return {"kind": "project", "key": f"project:{name}", "private": True, "text": in_words(name, shot) if shot else "Reading the project.",
                "project": {**{k: shot[k] for k in ("about", "now", "latest", "read", "threads", "next", "ideas")}, "done": done, "of": of,
                            "drawn": [bool(self._kept(name, i["title"])) for i in shot["ideas"]]} if shot else None,
                "reading": name in self._reading, "trouble": ""}

    def _renew(self, name: str, **more):
        if self.stage:
            self.stage.renew(f"project:{name}", **{**{k: v for k, v in self._card(name).items() if k != "key"}, **more})

    # ---------- reading ----------
    def _read_soon(self, name: str, asked: bool = False) -> bool:
        """Read it again, unless that has just been done or is being done."""
        shot = self.shots.get(name)
        with self._lock:
            if name in self._reading or (shot and not asked and self.now() - shot["read"] < FRESH):
                return False
            self._reading.add(name)
        self._renew(name)
        threading.Thread(target=self._read, args=(name, asked and not shot), name="project-screen", daemon=True).start()
        return True

    def _read(self, name: str, waited: bool = False):
        """waited: the user asked for it and has nothing to look at until it is here."""
        trouble, p = "", self.projects.find(name)
        try:
            exact: dict = {}
            said = self.claude.ask_session(self.projects._session(p), READ.format(name=name, assistant=self.assistant, threads=THREADS), model=self.projects.model,
                                           timeout=240, on_copy=lambda copy: exact.update(read_copy(copy)))
            before = {t["title"]: t["id"] for t in (self.shots.get(name) or {}).get("threads", ()) if t["id"]}
            exact["links"] = before | (exact.get("links") or {})
            self.shots[name] = read_out(said, exact, self.now())
            self._save()
        except ActionError as e:
            trouble = str(e)
        except CodexError as e:
            trouble = _why(e, p)
        except Exception as e:  # what the model wrote made no sense
            print(f"[projects] {name}: {e.__class__.__name__}: {e}")
            trouble = f"I couldn't make sense of the {name} project just now."
        with self._lock:
            self._reading.discard(name)
            self._tried[name] = self.now()
        self._renew(name, trouble=trouble)
        if waited and self.announce:
            self.announce(trouble or f"The {name} project is up, {self.user}. {self.shots[name]['now']}", why=f"the {name} project has been read", urgent=False)

    def look(self):
        """Renew the screen that has got oldest, while the computer is in use and the plan can spare it. Called every minute."""
        if not self.projects or not self.refresh_hours or self.playing() or self._reading or self.now() - self.last_request() > IN_USE or self.used() >= PLAN_LIMIT:
            return
        for p in self.projects.projects:
            read = (self.shots.get(p.name) or {}).get("read", 0)
            if self.now() - read > self.refresh_hours * 3600 and self.now() - self._tried.get(p.name, 0) > RETRY:
                self._read_soon(p.name)
                return

    # ---------- threads ----------
    def _show_threads(self, where: str | None) -> str | None:
        p = self._project(where)
        if not p:
            return None
        shot = self.shots.get(p.name)
        if not shot:
            return self.open(p)
        self.current = p.name
        self._show(p.name)
        self._read_soon(p.name)
        by = {s: [t for t in shot["threads"] if t["state"] == s] for s in ORDER}
        said = f"{_count(len(by['working']), 'thread').capitalize()} {'is' if len(by['working']) == 1 else 'are'} working in the {p.name} project"
        mine = by["waiting"] + by["failed"]
        said += (f", and {_count(len(mine), 'thread')} {'needs' if len(mine) == 1 else 'need'} you: {mine[0]['title']}{' first' if len(mine) > 1 else ''}." if mine
                 else f", and {_count(len(by['review']), 'thread')} {'is' if len(by['review']) == 1 else 'are'} ready for you to look at." if by["review"] else ". None of them needs you.")
        return said + self._how_old(shot)

    def _thread(self, said: str) -> tuple | None:
        """(project, thread) for what the user called it: words from its title, or "the one that's waiting"."""
        said = re.sub(r"^(?:the|that|my) |[.?!]+$", "", normalize(said).strip())
        names = [self.current, *(n for n in self.shots if n != self.current)] if self.shots else []
        first = re.fullmatch(r"(?:one )?(?:(?:that's |that is )?(?:waiting|blocked|stuck)(?: (?:for|on) me)?|first)", said)
        best, score = None, 0.0
        for name in filter(self.shots.get, names):
            p = self.projects.find(name)
            for t in self.shots[name]["threads"] if p else ():
                if first:
                    if t["state"] in ("waiting", "failed") or said == "first":
                        return p, t
                    continue
                title = normalize(t["title"])
                words = [w for w in said.split() if w not in _SMALL]
                have = [w for w in title.split() if w not in _SMALL]
                hit = sum(max((SequenceMatcher(None, w, h).ratio() for h in have), default=0) >= 0.8 for w in words)
                s = max(_alike(said, title), 0.75 + 0.2 * hit / max(len(have), 1) if words and hit == len(words) else 0)
                if s > score:
                    best, score = (p, t), s
        return best if score >= 0.75 else None

    def _about_thread(self, t: str) -> str | None:
        m = _ALLOW.fullmatch(t)
        if m:
            threads = m["a"] and re.fullmatch(r"(?:all|every|both|each)(?: (?:of )?(?:the|my))?", m["a"], re.I) or m["all2"] and "thread" in m["all2"].lower()
            if m["all"] or m["all2"] or threads:
                return self._allow_all() if self.projects and (self._up("project") or threads) else None
            found = self._thread(m["a"] or m["b"])
            return self._allow(*found, more=m["do_a"] or m["do_b"] or "") if found else None
        m = _TELL_THREAD.fullmatch(t)
        found = self._thread(m["t"]) if m else None
        if found:
            rest = m["rest"].strip()
            if confirm_reply(rest) == "yes" or re.match(r"go ahead|proceed|carry on|continue|merge\b", rest, re.I):
                return self._allow(*found, more="" if confirm_reply(rest) == "yes" else rest)
            verb = "Question" if m["verb"].lower() == "ask" and re.match(r"what|whether|if|how|why|when|which|who|where|is|are|has|have|did|does|do\b", rest, re.I) else "Message"
            return self._pass_on(*found, f"{verb} from me: {rest[:1].upper()}{rest[1:]}")
        m = _OPEN_THREAD.fullmatch(t)
        found = self._thread(m["a"] or m["b"]) if m else None
        return self._go_to(*found) if found else None

    def _pass_on(self, p, thread: dict, message: str) -> None:
        self.action = Action("project_send", p.name, text=f"For the thread “{thread['title']}”. {message}")

    def _allow(self, p, thread: dict, more: str = "") -> str | None:
        """A yes for a thread. One that only counts from the user's own hand is theirs to press: he takes them there."""
        if thread["press"] or re.match(r"merge|delete|buy|pay|publish|deploy|send|install", more, re.I):
            return f"That one has to come from you, {self.user}: a yes through me doesn't count for {_what(thread, more)}. {self._go_to(p, thread, 'I have opened it for you to press')}"
        return self._pass_on(p, thread, f"My answer is yes, go ahead{': ' + more if more and not re.match('go ahead|proceed|do it|continue|carry on', more, re.I) else ''}."
                             + (f" (You asked: {thread['asks']})" if thread["asks"] else ""))

    def _allow_all(self) -> str | None:
        shot = self.shots.get(self.current)
        mine = [t for t in shot["threads"] if t["state"] in ("waiting", "review", "failed")] if shot else []
        p = self._project(None)
        if not mine:
            return f"Nothing in {f'the {self.current} project' if self.current else 'your Claude projects'} is waiting for a yes, {self.user}."
        words = [t for t in mine if not t["press"]]
        if not words:
            return self._allow(p, mine[0]) + (f" There are {_count(len(mine) - 1, 'more').removesuffix('s')} after it." if len(mine) > 1 else "")
        self.action = Action("project_send", p.name, text="My answer is yes, go ahead, for these threads: " + "; ".join(f"“{t['title']}”{' (' + t['asks'] + ')' if t['asks'] else ''}" for t in words))
        return None

    def _go_to(self, p, thread: dict, said: str = "Opening it") -> str:
        chan = self.shots[p.name]["chan"]
        if chan and thread["id"]:
            self.opener(f"https://claude.ai/code/project/{chan}?thread={thread['id']}")
            return f"{said}."
        if chan or self.projects._session(p):
            self.opener(f"https://claude.ai/code/project/{chan}" if chan else f"https://claude.ai/code/{p.session}")
        return f"I couldn't find that thread's own address, so I've opened the {p.name} project. It's called “{thread['title']}”."

    # ---------- previews ----------
    def _kept(self, name: str, title: str) -> dict | None:
        return next((v for v in reversed(self.previews) if v["project"] == name and v["title"].lower() == title.lower()), None)

    def _idea(self, x: str, p) -> dict | None:
        """The suggestion meant by "suggestion two", "the last one" or words from it."""
        ideas = (self.shots.get(p.name) or {}).get("ideas") or []
        said = re.sub(rf"\b(?:the|that|this|your|{_IDEA[3:-1]})\b", " ", normalize(x)).split()
        if len(said) == 1 and (said[0].isdigit() or said[0] in _NUMBER):
            n = int(said[0]) if said[0].isdigit() else _NUMBER[said[0]]
            return ideas[-1] if n == -1 and ideas else ideas[n - 1] if 0 < n <= len(ideas) else None
        words = [w for w in said if w not in _SMALL]
        if not words:
            return None
        best = max(ideas, key=lambda i: _hits(words, i["title"]), default=None)
        return best if best and _hits(words, best["title"]) >= max(1, len(words) * 0.6) else None

    def _about_idea(self, t: str) -> str | None:
        up = self._up()
        m = _BUILD_IDEA.fullmatch(t)
        if m and up:
            p = self._project(None)
            idea = self._idea(m["x"], p)
            if idea:
                self.action = Action("project_send", p.name, text=_build_message(idea))
            return None
        m = _SHOW_IDEA.fullmatch(t) or _LOOKS.fullmatch(t) or _PREVIEW.fullmatch(t)
        if not m:
            return None
        where = m.groupdict().get("where")
        p = self._project(where)
        told = bool(re.search(_IDEA, m["x"], re.I)) or _PREVIEW.fullmatch(t)
        counted = bool(re.search(rf"\b(?:suggestion|idea) (?:number )?(?:\d|{'|'.join(_NUMBER)})\b", m["x"], re.I))
        if not p or not (up or where or counted or told and self.current):
            return None
        if counted and p.name not in self.shots:
            return self.open(p)
        idea = self._idea(m["x"], p)
        if not idea:
            if _SHOW_IDEA.fullmatch(t):
                n = len((self.shots.get(p.name) or {}).get("ideas") or [])
                return f"I have {_count(n, 'suggestion')} for the {p.name} project, {self.user}. Say its number." if up else None
            title = re.sub(r"^(?:the|a|an) ", "", m["x"].strip(), flags=re.I)
            idea = {"title": _short(title[:1].upper() + title[1:], 60), "what": title}
        return self.draw(p.name, idea)

    def draw(self, name: str, idea: dict, change: str = "", again: bool = False) -> str:
        kept = None if change or again else self._kept(name, idea["title"])
        if not self.stage:
            return "I need my display for that, and it isn't open."
        if kept:
            self._put_up(kept)
            self._offer(kept)
            return f"{kept['said']} Shall I have it built?"
        with self._lock:
            if self._drawing and self._drawing["state"] == "running":
                return f"I'm still drawing {self._drawing['title']}. One at a time, {self.user}."
            job = {"project": name, "title": idea["title"], "what": idea["what"], "change": change, "at": self.now(),
                   "key": hashlib.sha1(f"{name}{idea['title']}{self.now()}".encode()).hexdigest()[:12]}
            job["state"] = "running"
            self._drawing, self.offer = job, None
        self.stage.put_up(idea["title"], **self._preview_card(job, "drawing"), by="user")
        self.on_jobs()
        threading.Thread(target=self._draw, args=(job,), name="project-preview", daemon=True).start()
        return f"Let me draw it, {self.user}. It takes two or three minutes."

    def _preview_card(self, v: dict, state: str) -> dict:
        return {"text": f"A preview of an idea for the {v['project']} project that is not built: {v['what']}\n\n{v.get('said', '')}".strip(), "kind": "preview",
                "key": f"preview:{v['key']}", "private": True, "state": state, "page": v["key"], "project_name": v["project"], "since": v["at"]}

    def _put_up(self, v: dict):
        self.stage.put_up(v["title"], **self._preview_card(v, "ready"), by="user")

    def _draw(self, job: dict):
        if job["state"] == "stopped":
            return
        said = None
        try:
            shot, before = self.shots.get(job["project"]) or {}, self._kept(job["project"], job["title"])
            change = f"Make this change to the page you drew before, and keep the rest: {job['change']}\nThe page as it was:\n{self.page(before['key'])}\n" if job["change"] and before else \
                "You have drawn this before. Try a different approach this time.\n" if before else ""
            answer = self.claude(DRAW.format(name=job["project"], about=shot.get("about", ""), look=f"How it looks: {shot['look']}" if shot.get("look") else _OWN_LOOK if
                                             job["project"].lower() == self.assistant.lower() else "", title=job["title"], what=job["what"], change=change),
                                 model=self.model, effort=self.effort, output_schema=DRAWN)
            drawn = model_answers.read(answer, DRAWN)
            page = clean_page(str(drawn["page"]))
            v = {**{k: job[k] for k in ("project", "title", "what", "key", "at")}, "said": _short(drawn["said"], 220)}
            with self._lock:
                if job["state"] == "stopped":
                    return
                self.folder.mkdir(parents=True, exist_ok=True)
                file_io.write(self.folder / f"{v['key']}.html", page, replace=True)
                v["ended"] = self.now()
                self.previews.append(v)
                for old in self.previews[:-PREVIEWS]:
                    (self.folder / f"{old['key']}.html").unlink(missing_ok=True)
                self.previews = self.previews[-PREVIEWS:]
                job.update(state="done", ended=v["ended"])
            self._save()
            self._put_up(v)
            said = f"There it is, {self.user}. {v['said']} Shall I have it built?"
            self._offer(v)
        except CodexError as e:
            said = {"limit": "We've hit your Claude plan's usage limit, so I couldn't draw it.", "login": "I'm signed out of Claude, so I couldn't draw it.",
                    "timeout": "That took too long to draw, so I stopped."}.get(e.kind, "I couldn't draw that just now.")
            print(f"[projects] preview: {e}")
        except Exception as e:
            said = f"The drawing didn't come out, {self.user}. Ask me again and I'll have another go."
            print(f"[projects] preview: {e.__class__.__name__}: {e}")
        finally:
            with self._lock:
                if job["state"] == "running":
                    job.update(state="failed", ended=self.now())
                self.on_jobs()
        if job["state"] == "stopped":
            return
        if not self.offer:
            self.stage.renew(f"preview:{job['key']}", state="failed")
        self._renew(job["project"])
        if self.announce:
            self.announce(said, why="a preview the user asked for", urgent=False)
            if self.offer:
                self.offer["until"] = self.now() + YES_SECONDS  # from when he has finished saying so

    def _offer(self, v: dict):
        self.offer = {**v, "until": self.now() + YES_SECONDS, "ends": self.now() + BUILD_SECONDS}

    def page(self, key: str) -> str:
        """The page of a preview, for its frame on the display. "" if there is none."""
        if not re.fullmatch(r"[0-9a-f]{12}", key or ""):
            return ""
        try:
            return (self.folder / f"{key}.html").read_text(encoding="utf-8")
        except OSError:
            return ""

    # ---------- yes or no ----------
    def _answer(self, t: str) -> str | None:
        o = self.offer
        if not o:
            return None
        if self.now() > o["ends"]:
            self.offer = None
            return None
        showing, bare = self._up("preview") and self.stage.card.get("page") == o["key"], self._bare(t)
        fresh = self.now() < o["until"]
        idea = {"title": o["title"], "what": o["what"]}
        m = _CHANGE_IT.fullmatch(t)
        if m and (showing or fresh):
            return self.draw(o["project"], idea, change=m["c"])
        if _AGAIN.fullmatch(t) and (showing or fresh):
            return self.draw(o["project"], idea, again=True)
        if bare == "yes" or _BUILD.fullmatch(t) and (showing or fresh):
            return self._build(o)
        if bare == "no" or _DROP.fullmatch(t) and (showing or fresh):
            self.offer = None
            if showing:
                self.stage.hide("card")
            return f"Very good, {self.user}. I'll leave it."
        return None

    def _build(self, o: dict) -> str:
        self.offer = None
        message = _build_message(o, seen=o["said"])

        def work():
            try:
                self.projects.send(o["project"], message)
                self.on_sent(o["project"], message)
                self.stage and self.stage.renew(f"preview:{o['key']}", state="sent")
            except MaybeSent as e:
                if self.announce:
                    self.announce(str(e), why="a message to a Claude project may not have gone", urgent=False)
            except ActionError as e:
                self._offer(o)
                if self.announce:
                    self.announce(f"I couldn't tell the {o['project']} project. {e} Say “build it” to try again.", why="a message to a Claude project didn't go", urgent=False)
        threading.Thread(target=work, name="project-build", daemon=True).start()
        return f"Right away, {self.user}. I'm telling the {o['project']} project to build it, and I'll say when they answer."


_SMALL = {"the", "a", "an", "my", "your", "of", "on", "in", "to", "for", "with", "and", "that", "this", "one", "thing", "me", "it", "about", "new"}
_OWN_LOOK = ("How it looks: a dark, nearly black window (#04060b) with a glowing golden hologram sphere made of fine strokes, warm gold (#f7b548) lines and cream (#f6ecdc) "
             "text in a wide, light sans serif, thin rules, and panels that grow out of the sphere. Calm, precise and cinematic.")


def _hits(words: list[str], title: str) -> int:
    have = normalize(title).split()
    return sum(any(SequenceMatcher(None, w, h).ratio() >= 0.8 for h in have) for w in words)


def _what(thread: dict, more: str) -> str:
    return "a merge" if "merge" in f"{more} {thread['asks']}".lower() else "this one"


def _build_message(idea: dict, seen: str = "") -> str:
    return (f"Please build this: {idea['title']}. {idea['what']}" + (f" I've seen a preview of it on my display and said yes to building it. The preview showed: {seen}" if seen else "")).strip()


def _workspace(cfg) -> Path:
    return cfg.path(cfg.codex.get("workspace", "./workspace"))


def make_room(cfg, projects, claude, link, services, opener, keep: bool = True) -> Room | None:
    """From `projects:` in config.yaml. None without Claude Code. keep=False: nothing is read or kept (tests)."""
    c = cfg.raw.get("projects") or {}
    if claude is None or not hasattr(claude, "ask_session") or not c.get("screens", True):
        return None
    draw = c.get("preview") or {}
    model = str(draw.get("model", "opus")).lower()
    return Room(projects, claude, folder=_workspace(cfg) if keep else None, link=link, user=str(cfg.raw.get("user_name", "sir")), assistant=str(cfg.raw.get("assistant_name", "Jarvis")),
                refresh_hours=float(c.get("refresh_hours", REFRESH_HOURS)), model=model if model.startswith("claude-") else f"claude-{model}",
                effort=str(draw.get("effort", "medium")), opener=opener or webbrowser.open, used=lambda: services.used("Claude"))


def kept_links(cfg) -> dict[str, str]:
    """The projects the user linked by telling him so."""
    try:
        return dict(json.loads((_workspace(cfg) / ".jarvis_projects.json").read_text(encoding="utf-8")).get("links") or {})
    except (OSError, ValueError, AttributeError):
        return {}
