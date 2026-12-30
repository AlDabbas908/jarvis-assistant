"""ChatGPT and Claude side by side: which one takes a request, and what happens if it can't.

The route says how demanding a request is and names a model for it on each service. This picks
between the two: the route's preferred service, unless its plan is running low and the other has
more left. If a service fails (limit reached, signed out, not installed), the other one answers.

Fable is on some Claude plans only and has a weekly limit of its own there. Where it is missing or running low, a lighter
Claude model stands in for it (Services._claude_for).
"""
from __future__ import annotations

import re
import threading
import time
from dataclasses import dataclass, replace
from datetime import datetime

from . import model_answers, online, slow_internet, working_on
from .codex_backend import NOT_WANTED, CodexError
from .config import Config, Route
from .usage import CHATGPT, CLAUDE, Meter, Pacing

REFRESH_SECONDS = 600
# How long to leave a service alone after it fails this way. (After a limit, its meters take over.)
_REST = {"limit": 900, "login": 300, "missing": 3600, "model": 3600, "down": 90}

_CLAUDE = r"(?:claude|claud|clawd|cloud(?=\s+(?:to|what|who|why|how|if|for|about)\b))"  # Whisper hears "cloud"
_GPT = r"(?:chat ?gpt|chat g ?p ?t|gpt|codex)"
_EITHER = rf"(?:(?P<claude>{_CLAUDE})|(?P<gpt>{_GPT}))"
_ONE = rf"(?:(?P<claude>claude|claud)|(?P<gpt>{_GPT}))"  # where nothing else shows that "cloud" is meant as a name
_START = (r"^(?:(?:hey|ok|okay|so|and|now|then|actually|well|jarvis|please|just|maybe|let's|(?:can|could|would|will) you|"
          r"i(?: want|'d like| would like| need) you to|i want to)[,.!]? )*")
_ASK = re.compile(rf"{_START}(?P<verb>ask|use|have|let|get|make) {_EITHER}[,:]?"
                  rf"(?: (?:to|(?:answer |do |for )(?:this|that|it)(?: one)?[,:]|for this(?: one)?|and))? (?P<rest>.+)$", re.IGNORECASE)
_NAMED = re.compile(rf"{_START}{_ONE}[,:] (?P<rest>.+)$", re.IGNORECASE)  # "ChatGPT, what is entropy?"
_END = r"(?: (?:instead|please|this time|for (?:this|that|it)(?: one)?|to do (?:it|that|this)))*[.!?]?$"
_NOT_A_JOB = r"(?!how|what|why|who|when|where|is|are|can i|should|do i|do you|does|did|i |i'|we |he |she |they |my |the |people |stop |start |quit |keep |not |"
_USING = re.compile(rf"{_START}{_NOT_A_JOB}message |text |tell |remind |play |open |search |remember )(?P<rest>.+?),? "
                    rf"(?:using|via|by asking) {_ONE}{_END}", re.IGNORECASE)
_WITH = re.compile(rf"{_START}(?P<rest>(?:write|explain|make|draft|plan|solve|translate|summari[sz]e|answer|build|code|think|work|look into|research|check|rewrite|"
                   rf"brainstorm|create|come up with|figure|calculate|do|try|redo|give me|help me|tell me)\b.+?),? with {_ONE}{_END}", re.IGNORECASE)
_AND_USE = re.compile(rf"{_START}(?P<rest>.+?)(?:[,.?!;:]+(?: (?:and|but|please))?| and| but) (?:please )?(?:use|ask) {_ONE}{_END}", re.IGNORECASE)
_THINKS = re.compile(rf"{_START}what (?:does|would|do) {_ONE} (?:think|say|reckon)(?: (?:of|about) (?P<rest>.+?))?[.!?]*$", re.IGNORECASE)
# "Ask ChatGPT instead", "try that with Claude": the last question again.
_AGAIN = re.compile(rf"{_START}(?:(?:ask|use|try|do it with|try it with|let) {_ONE}(?: (?:instead|(?:for|about|on|with|answer) (?:this|that|it)(?: one)?|(?:about )?the same(?: thing| question)?|again|as well|too|now|then|please|try|have a go))*|"
                    rf"(?:try|do|ask|answer|redo|run) (?:that|this|it)(?: one)?(?: again)? (?:with|using|via|on|by asking) {_ONE.replace('<claude>', '<claude2>').replace('<gpt>', '<gpt2>')}{_END[:-1]})[.!?]*$", re.IGNORECASE)
_ALWAYS = (r"(?:from now on|from here on|for everything|for (?:all|everything) (?:of it|from now on)|by default|for now|all the time|always|"
           r"for the rest of (?:the day|today|tonight)|until i say otherwise)")
_STICK = re.compile(rf"{_START}(?:(?:only |always )(?:use|ask) {_ONE}|(?:use|ask|switch to|stick (?:to|with)|stay (?:on|with)) (?:only )?{_ONE.replace('<claude>', '<claude2>').replace('<gpt>', '<gpt2>')} {_ALWAYS}|"
                    rf"{_ALWAYS},? (?:only )?use {_ONE.replace('<claude>', '<claude3>').replace('<gpt>', '<gpt3>')})(?: {_ALWAYS})?(?: please)?[.!?]*$", re.IGNORECASE)
_LET_GO = re.compile(rf"{_START}(?:(?:choose|decide|pick)(?: (?:between them|which(?: one)?|the model))? (?:for )?yourself(?: again)?|use (?:both|either|whichever(?: one)?(?: .+)?)(?: (?:of them|again))?|"
                     rf"go back to (?:using both|choosing(?: (?:for )?yourself)?)|(?:stop|don't) (?:only |always )?us(?:e|ing) (?:only )?{_ONE}(?: {_ALWAYS})?)[.!?]*$", re.IGNORECASE)
_WHICH = re.compile(rf"{_START}(?:(?:was|is) (?:that|this|it) (?:from |by )?{_ONE}(?: or .+)?|(?:are|were) you (?:using|on|running on) {_ONE.replace('<claude>', '<claude2>').replace('<gpt>', '<gpt2>')}(?: or .+)?|"
                    r"(?:which|what) (?:model|ai|one|service)(?: (?:was that|is that|answered(?: that)?|did you (?:just )?use(?: for that)?|are you (?:using|on)|said that))|who answered that)(?: now| right now| just now| for that)*[.!?]*$", re.IGNORECASE)
_USAGE = re.compile(r"(?:(?:so |and )?(?:how much|what(?:'s| is)) (?:of )?(?:my |the )?(?:(claude|chat ?gpt) )?"
                    r"(?:usage|allowance)(?: (?:do i have |have i got |is |are )?(?:left|remaining|used|at))?|"
                    r"(?:check|show(?: me)?) (?:my |the )?(?:(claude|chat ?gpt) )?(?:usage|allowance|limits?)|"
                    r"how much (claude|chat ?gpt) (?:do i have|have i got|is) left)")


@dataclass
class Answer:
    text: str
    route: Route      # with the service and model that answered
    switched: str = ""  # why it wasn't the one first chosen


FABLE = "claude-fable"
SOL = "gpt-6.2-sol"  # the ChatGPT model for looking things up
LEAST = 20  # seconds: with less left than this, a look-up isn't begun again with the other one
LUNA = "gpt-6-luna"  # the ChatGPT model that every plan has, the free one included

# These sort, translate or read, and do nothing for the user in a way of their own, so what the user has corrected isn't put before them.
_NO_RULES = {"hands_free", "router", "memory", "corrections", "correction", "taste", "pipelines", "languages", "interpreting", "updates", "looked_up", "discord_call"}  # the last is asked by others, who mustn't learn them

SAME = "\0same"  # what asked_for gives when the last question is to go to the one they named


def _named(m: re.Match) -> str:
    return CLAUDE if any(v for k, v in m.groupdict().items() if k.startswith("claude")) else CHATGPT


def asked_for(text: str) -> tuple[str, str]:
    """("Claude", "write a poem") from "ask Claude to write a poem"; ("", text) if neither is named.
    ("Claude", SAME) for "try that with Claude"."""
    t = text.strip()
    m = _AGAIN.match(t) or _THINKS.match(t)
    if m:
        about = m.groupdict().get("rest")
        return _named(m), f"What do you think about {about}" if about else SAME
    m = _ASK.match(t) or _NAMED.match(t) or _USING.match(t) or _WITH.match(t) or _AND_USE.match(t)
    if not m:
        return "", text
    rest = m["rest"].strip()
    if rest.lower().startswith("about "):
        rest = f"Tell me {rest}"
    return _named(m), rest


class Web:
    """Looking things up in the background for some minutes (research.py and others), by whichever of the two is there: with one plan alone it is that one."""

    def __init__(self, services: "Services"):
        self.services = services
        self.on = ""  # the one that did the last

    def _there(self) -> dict:
        """What can do it, by service, Claude first as it reads more of each page."""
        s = self.services
        found = {CLAUDE: s.claude, CHATGPT: s._codex() if s.chatgpt else None}
        return {name: it for name, it in found.items() if hasattr(it, "research")}

    def public_answer(self, prompt, models, **options):
        """A visitor gets search alone. Never use research's personalised prompt or page fetcher."""
        ask = self.services.ask_fn(models, "guest")
        options.update(only_web=True, sandbox="read-only", personalize=False)
        return ask(prompt, **options)

    def plan(self) -> str:
        """The one the next look-up would use, by name."""
        return next(iter(self._order(self._there())), CLAUDE)

    def _order(self, there: dict) -> list[str]:
        s, now = self.services, time.time()
        rested = [n for n in there if s._resting.get((n, ""), 0) <= now] or list(there)
        if s.only in rested:
            return [s.only, *(n for n in rested if n != s.only)]
        return sorted(rested, key=lambda n: s.used(n) >= s.switch_at)

    def resets_at(self) -> float | None:
        """When one of those that can do it has some of its plan again. None if that isn't known."""
        return min((at for n in self._there() if (at := self.services.resets_at(n))), default=None)

    def used(self, model: str = "") -> float:
        name = self.plan()
        return self.services.used(name, model if name == CLAUDE else SOL)

    @slow_internet.waiting(model=True)
    def research(self, prompt: str, *, model: str, effort: str, schema: dict, timeout: float, on_message=None, on_start=None, service: str = "") -> dict:
        """model: Claude's. For the other it is SOL, or LUNA while the plan won't have that.
        For an independent answer, service pins it to that plan and the exact model, without personal corrections."""
        s, there = self.services, self._there()
        left = self._order(there) if not service else [service] if service in there else []
        ends = time.time() + timeout
        if approved := s.pacing.approved_web():
            if approved not in there or s.only and s.only != approved:
                raise CodexError("The plan you agreed to for this lookup isn't available.")
            left = [approved]
        light, tries = s._resting.get((CHATGPT, SOL), 0) > time.time(), 0
        while left:
            name = left.pop(0)
            named = model if service or name == CLAUDE else LUNA if light else SOL
            if tries and (fresh := getattr(on_message, "fresh", None)):
                fresh()  # what the first one looked up doesn't count for the next
            tries += 1
            try:
                with s.pacing.using(name):
                    got = there[name].research(prompt, model=named, effort=effort, schema=schema, timeout=max(1.0, ends - time.time()), on_message=on_message, on_start=on_start,
                                           **({"personalize": False} if service and name == CLAUDE else {}))
            except CodexError as e:
                e.service = name  # whose plan or sign-in it was, for what he says of it
                s._failed(Route("research", "", named, effort, service=name), e)
                if not service and name == CHATGPT and e.kind == "model" and not light:
                    left.append(CHATGPT)  # the free plan has a lighter one only
                    light = True
                if s.pacing.measuring(name):
                    left = [other for other in left if other == name]  # the user agreed to this plan only
                if e.kind == "down" and tries == 1 and not left and not working_on.left():
                    left.append(name)  # one service alone, and web research can only read
                if not left or e.kind not in _REST or ends - time.time() < LEAST or working_on.left():
                    raise
                print(f"  -> {name} couldn't look it up ({e.kind}), asking {left[0]}")
            else:
                self.on = name
                s._worked(name)
                if approved and not schema and got is None:
                    return {}  # usage measurement only, with no answer requested
                return model_answers.checked(got, schema)
        raise CodexError("Neither ChatGPT nor Claude is here to look it up.", "missing")

    def __call__(self, prompt: str, *, model: str, effort: str, output_schema: dict) -> str:
        """The same two, without the web or any other tool: an answer in JSON to what came of it."""
        ask = self.services.ask_fn({"claude": {"model": model, "effort": effort}, "prefer": "claude"}, "looked_up")
        return ask(prompt, model=SOL, effort=effort, sandbox="read-only", no_tools=True, output_schema=output_schema)


class Services:
    def __init__(self, cfg: Config, codex, claude=None, *, keep=False):
        """codex: a function returning the ChatGPT ask function; claude: a ClaudeCode, or None if off."""
        self.cfg, self._codex, self.claude = cfg, codex, claude
        self.chatgpt = bool(cfg.codex.get("enabled", True)) or not claude  # False: Claude answers everything
        self.pacing = Pacing(cfg.path(cfg.codex.get("workspace", "./workspace")) / ".jarvis_pacing.json" if keep else None,
                             enabled=(getattr(cfg, "raw", {}).get("pacing") or {}).get("enabled", True))
        self.switch_at = float(cfg.claude.get("switch_at", 80))
        self.meters: dict[str, list[Meter]] = {CHATGPT: [], CLAUDE: []}
        self._resting: dict[tuple[str, str], float] = {}  # (service, model or "") -> until when
        self._kinds: list[tuple[Route, dict]] = []  # the kinds of request a Claude is kept waiting for
        self._waiting: list[dict] = []  # and what each of those was started with
        self._read_at = 0.0
        self._lock = threading.Lock()
        self.only = ""  # "use ChatGPT from now on", until they say otherwise or Jarvis is closed
        self.answered = ""  # which one gave the last answer
        self.trouble: dict[str, tuple[str, float]] = {}  # service -> (what is wrong with it, since when), until it answers again
        self.offline_since = 0.0  # when the internet was found to be gone, 0 while it is there
        self.watching = False  # while Recovery verifies a return, one quick connection can't clear an outage
        self.check_connection = lambda: online.reachable()
        self.on_offline = lambda: None  # called when that is found out
        self.rules = lambda: ""  # what the user has corrected, for the front of each prompt (corrections.py). Set by Brain
        self.taste = lambda: ""  # how the user likes things written (taste.py), for the prompts of the routes in `writes`. Set by Brain
        self.writes: set[str] = set()
        self.on_usage = lambda: None  # called once the usage has been read, as that can change which one is picked

    @property
    def web(self) -> Web | None:
        """What looks things up in the background, or None when neither of the two can."""
        web = Web(self)
        return web if web._there() else None

    # --- choosing ------------------------------------------------------------
    def options(self, route: Route) -> dict[str, Route]:
        out = {CHATGPT: self._chatgpt_for(route)} if self.chatgpt else {}
        if self.claude and (route.claude_model or not self.chatgpt):
            name = route.claude_model or ("sonnet" if route.effort == "low" else "opus")
            if not route.claude_model:
                route = replace(route, claude_effort=route.effort)
            out[CLAUDE] = replace(route, service=CLAUDE, effort=route.claude_effort, fast=False,
                                  model=self._claude_for(name if name.startswith("claude-") else f"claude-{name}", route.claude_effort))
        return out

    def _claude_for(self, model: str, effort: str) -> str:
        """The model itself, or what stands in for Fable while it can't be used or `switch_at` percent of it is gone:
        Sonnet where a quick answer matters most (low effort), else Opus."""
        if "haiku" in model.lower():
            return "claude-sonnet"
        if not model.startswith(FABLE):
            return model
        if self._resting.get((CLAUDE, model), 0) <= time.time() and self.used(CLAUDE, model) < self.switch_at:
            return model
        return "claude-sonnet" if effort == "low" else "claude-opus"

    def _chatgpt_for(self, route: Route) -> Route:
        """The route itself, or on Luna while the plan won't have its model and there is no Claude to ask."""
        if self.claude or route.model == LUNA or self._resting.get((CHATGPT, route.model), 0) <= time.time():
            return route
        return replace(route, model=LUNA, fast=False)

    def used(self, service: str, model: str = "") -> float:
        """Percent used of whichever of the service's limits is closest."""
        meters = list(self.claude.meters.values()) if service == CLAUDE and self.claude else self.meters[service]
        return max((m.now() for m in meters if m.covers(model)), default=0.0)

    def resting(self, r: Route) -> bool:
        return any(self._resting.get((r.service, k), 0) > time.time() for k in ("", r.model))

    def choose(self, route: Route, asked: str = "", stay: bool = False) -> tuple[Route, str]:
        """The route with its service and model settled, and why if it isn't the preferred one.
        stay: keep to the preferred one however much of its plan is used, as long as it answers."""
        options = self.options(route)
        if len(options) == 1:
            return next(iter(options.values())), ""
        if asked:
            return options.get(asked, route), f"you asked for {asked}"
        if self.only in options and not self.resting(options[self.only]):
            return options[self.only], f"you asked for only {self.only}"
        used = {s: self.used(s, r.model) for s, r in options.items()}
        first = {"claude": CLAUDE, "chatgpt": CHATGPT}.get(route.prefer) or min(used, key=used.get)
        other = CLAUDE if first == CHATGPT else CHATGPT
        if self.resting(options[other]):
            return options[first], ""
        if self.resting(options[first]):
            return options[other], f"{first} isn't available just now"
        if not stay and used[first] >= self.switch_at and used[other] < used[first]:
            return options[other], f"{first} is {used[first]:.0f}% used"
        return options[first], ""

    def for_request(self, chosen: Route, text: str) -> Route:
        """Only standalone small talk, trivia and tiny creative requests. Internal callers
        (including checks that reuse chat), actions and marked work never opt in."""
        if chosen.name not in ("chat", "writing") or chosen.sandbox != "read-only" or not self.pacing.active(chosen.service):
            return chosen
        from .personality import normalize

        small = re.fullmatch(r"(?:(?:can you|please|could you) )*(?:how are you(?: today)?|what's up|"
                             r"(?:tell|give) me (?:a |another )?(?:fun fact|joke|pun|riddle)|"
                             r"(?:what(?:'s| is) the capital of|who wrote|who painted|how tall is) [a-z ]{1,32}|"
                             r"(?:write|make up|tell)(?: me)? a (?:short |little |silly |funny )?(?:poem|rhyme|joke|limerick)"
                             r"(?: about [a-z ]{1,32})?)(?: please)?", normalize(text))
        if not small or re.search(r"\b(?:safe\w*|check|mark\w*|grad\w*|school\w*|homework|assign\w*|exam\w*|submit|send|email|"
                                  r"pay\w*|money|finance|bank\w*|cost\w*|buy\w*|price\w*|sell\w*|credit|debt|invest\w*)\b", text, re.I):
            return chosen
        return replace(chosen, model=LUNA if chosen.service == CHATGPT else "claude-sonnet", effort="low", fast=False)

    def defer(self, name: str) -> bool:
        """Learning from the last conversation can wait. Leave it in its existing queue."""
        if not self.pacing.active():
            return False
        section = getattr(self.cfg, "raw", {}).get(name) or {"claude": {"model": "opus" if name == "diary" else "sonnet"}, "prefer": "claude"}
        c = section.get("claude") or {}
        route = Route(name, "", section.get("model", LUNA), claude_model=c.get("model", ""), prefer=section.get("prefer", "chatgpt"))
        return self.pacing.active(self.choose(route)[0].service)

    def lacks(self, asked: str) -> str:
        """What to say first when they named one that isn't on this PC at all."""
        if asked == CHATGPT and not self.chatgpt:
            return "ChatGPT isn't set up on this PC, so Claude is on this one."
        return "Claude isn't set up on this PC, so ChatGPT is on this one." if asked == CLAUDE and not self.claude else ""

    def about_choice(self, text: str) -> str | None:
        """What to say to "use ChatGPT from now on", "choose for yourself" and "was that Claude?", or None if it's none of those."""
        t = text.strip()
        m = _LET_GO.match(t)
        if m:
            if not self.only and not re.search(r"yourself|both|either|whichever", t, re.I):
                return None
            self.only = ""
            return "Very well. I'll use whichever of ChatGPT and Claude suits each request."
        m = _STICK.match(t)
        if m:
            one = _named(m)
            if one == CLAUDE and not self.claude:
                return "Claude isn't set up on this PC, so it has to be ChatGPT."
            if one == CHATGPT and not self.chatgpt:
                return "ChatGPT isn't set up on this PC, so it has to be Claude."
            self.only = one
            return f"{one} it is, for everything it can do, until you say choose for yourself."
        if _WHICH.match(t):
            if not self.claude:
                return "ChatGPT. Claude isn't set up here."
            if not self.chatgpt:
                return "Claude. ChatGPT isn't set up on this PC."
            last = f"The last answer was from {self.answered}. " if self.answered else ""
            return last + (f"I'm using only {self.only}, as you asked." if self.only else "I use both, whichever suits. Say ask ChatGPT or ask Claude to choose.")
        return None

    # --- asking --------------------------------------------------------------
    def can_stream(self, r: Route) -> bool:
        return r.service == CLAUDE or bool(getattr(self._codex(), "streams", False))

    def _send(self, r: Route, prompt: str, on_text=None, no_tools: bool = False, only_web: bool = False, **kw) -> str:
        """only_web: for someone who isn't the user. The model may search the web, and gets no other tool."""
        if only_web and (no_tools or kw.get("output_schema") is not None or kw.get("sandbox") != "read-only"):
            raise CodexError("A stranger's question is answered read-only, in words.")
        if no_tools and (kw.get("output_schema") is None or kw.get("sandbox") != "read-only"):
            raise CodexError("A private question needs a read-only JSON answer.")
        if r.service == CLAUDE:
            ask = self.claude  # an output schema gives Claude an empty tool list, and a read-only answer in words the web search alone
        else:
            ask = self._codex()
            if no_tools:
                ask = getattr(ask, "without_tools", None)
                if ask is None:
                    raise CodexError("I couldn't ask without tools just now.")
            elif only_web:
                ask = getattr(ask, "only_web", None)
                if ask is None:
                    raise CodexError("I couldn't ask without tools just now.")
            if r.fast and self.cfg.codex.get("fast_mode", True):
                kw["service_tier"] = "fast"
        if on_text:
            kw["on_text"] = on_text
        with self.pacing.using(r.service):
            return ask(prompt, model=r.model, effort=r.effort, **kw)

    def _request(self, r: Route, prompt: str, on_text=None, no_tools=False, only_web=False, *, retry_allowed=True, **kw) -> str:
        """One checked answer. Only a cheap, read-only request may go over the transport twice."""
        schema = kw.get("output_schema")
        cheap = (r.name == "router" or r.name == "chat" and not schema) and (
            kw.get("sandbox") == "read-only" and not (only_web or no_tools or kw.get("images")))
        retry = retry_allowed and cheap and (getattr(self.cfg, "raw", {}).get("speed") or {}).get("retry_odd_answers", True)
        for first in (True, False):
            stream = model_answers.Stream(on_text, cheap and schema is None, structured=bool(schema)) if on_text else None
            kw["on_text"] = stream.feed if stream else None
            raw = None
            try:
                raw = self._send(r, prompt, no_tools=no_tools, only_web=only_web, **kw)
                text = model_answers.answer(raw, schema)
                if stream:
                    stream.finish(text)
                return text
            except model_answers.OddAnswer as e:
                e.service = r.service
                unexpected_tool = not schema and isinstance(raw, str) and raw.lstrip().startswith(("{", "["))
                if not first or not retry or unexpected_tool or stream and stream.sent or working_on.left():
                    raise
            except CodexError as e:
                if not first:
                    e.retried = True
                if stream and stream.seen:
                    e.partial = True
                raise

    def still_offline(self) -> bool:
        """Whether there is no internet, looked at again if there was none before. False costs nothing."""
        if self.offline_since and not self.watching and self.check_connection():
            self.offline_since = 0.0
        return bool(self.offline_since)

    def _worked(self, service: str):
        if not self.watching:
            self.offline_since = 0.0
        self.trouble.pop(service, None)
        self._resting.pop((service, ""), None)

    def _failed(self, chosen: Route, e: CodexError):
        """Remember what is wrong, so the next request doesn't have to find out again."""
        if e.kind == "offline":
            if not self.offline_since:
                self.offline_since = time.time()
                self.on_offline()
            return
        if e.kind not in _REST:
            return
        # Fable's own weekly limit leaves the rest of the Claude plan as it was.
        only_it = e.kind == "model" or (e.kind == "limit" and chosen.model.startswith(FABLE) and self.used(CLAUDE) < 100)
        self._resting[(chosen.service, chosen.model if only_it else "")] = time.time() + _REST[e.kind]
        if only_it:
            self._keep_waiting()
            return
        was = self.trouble.get(chosen.service)
        self.trouble[chosen.service] = (e.kind, was[1] if was and was[0] == e.kind else time.time())
        if e.kind == "limit":
            e.resets_at = self.resets_at(chosen.service)

    def resets_at(self, service: str) -> float | None:
        """When a plan that is used up can be used again: the last of its full limits to start over. None if that isn't known."""
        meters = list(self.claude.meters.values()) if service == CLAUDE and self.claude else self.meters[service]
        return max((m.resets_at for m in meters if not m.model and m.resets_at and m.now() >= 99), default=None)

    @slow_internet.waiting(model=True)
    def ask(self, route: Route, chosen: Route, prompt: str, *, asked: str = "", on_text=None, fallback: bool = True, **kw) -> Answer:
        """Send the prompt to `chosen`, or to the route's other service if that one can't answer."""
        if working_on.left():
            raise CodexError(NOT_WANTED, "left")
        if self.still_offline():
            raise CodexError("There is no internet connection.", "offline")
        if kw.pop("personalize", True) and route.name not in _NO_RULES:
            prompt = f"{self.rules()}{self.taste() if route.name in self.writes else ''}{prompt}"
        sent = []

        def relay(piece: str):
            sent.append(piece)
            on_text(piece)

        try:
            text = self._request(chosen, prompt, relay if on_text else None, **kw)
            self._worked(chosen.service)
            self._refresh_if_old()
            return Answer(text, chosen)
        except CodexError as e:
            if working_on.left():  # nothing is wrong with the service, and the other one isn't wanted either
                raise
            self._failed(chosen, e)
            if not fallback or e.kind == "odd" or getattr(e, "partial", False) or getattr(e, "retried", False):  # asking the original model again wouldn't be an independent answer
                raise
            options = self.options(route)
            other = next((r for s, r in options.items() if s != chosen.service), None)
            same = options.get(chosen.service)
            if same and same.model != chosen.model and not self.resting(same):  # a lighter model of the same plan
                other = same
            # A timeout has already kept the user waiting, and a job that writes files may be half done.
            unsafe = e.kind in ("timeout", "offline") or (e.kind in ("other", "down") and e.begun and kw.get("sandbox") == "workspace-write")
            # With only one plan, a lost read can get the same single second chance.
            if e.kind == "down" and not other and not sent and kw.get("sandbox", "read-only") == "read-only":
                working_on.trouble(chosen.service)
                try:
                    text = self._request(chosen, prompt, relay if on_text else None, retry_allowed=False, **kw)
                except CodexError as again:
                    self._failed(chosen, again)
                    raise
                self._worked(chosen.service)
                self._refresh_if_old()
                return Answer(text, chosen)
            if sent or unsafe or e.kind == "portal" or other is None or (other.service != chosen.service and self.pacing.measuring(chosen.service)):
                raise
            on_plan = other.service == chosen.service
            why = f"{chosen.model if on_plan else chosen.service} failed ({e.kind})"
            print(f"  -> {why}, asking {other.model if on_plan else other.service} instead")
            working_on.say(f"{chosen.service} isn't answering. Asking {'a lighter model' if on_plan else other.service} instead")
            # They asked for one by name, so say that the other is answering. (Not inside a JSON reply.)
            note = f"{asked} isn't available, so I asked {other.service}. " if asked and not on_plan and "output_schema" not in kw else ""
            stream = on_text if on_text and self.can_stream(other) else None
            if stream and note:
                def with_note(piece):
                    nonlocal prefix
                    on_text(prefix + piece)
                    prefix = ""

                prefix, stream = note, with_note
            try:
                text = self._request(other, prompt, stream, retry_allowed=False, **kw)
            except CodexError as again:
                self._failed(other, again)
                again.before = None if on_plan else e
                raise
            self._worked(other.service)
            if on_text and not stream:
                on_text(note + text)
            self._refresh_if_old()
            return Answer(note + text, other, why)

    def ask_fn(self, section: dict, name: str, stay: bool = False):
        """An ask function for one of Jarvis's own calls (the router, learning a pipeline)."""
        c = section.get("claude") or {}

        def ask(prompt: str, *, model: str, effort: str = "low", service_tier=None, answered=None, **kw) -> str:
            route = Route(name, "", model, effort, fast=service_tier == "fast", claude_model=c.get("model", ""),
                          claude_effort=str(c.get("effort", "low")), prefer=str(section.get("prefer", "chatgpt")))
            got = self.ask(route, self.choose(route, stay=stay)[0], prompt, **kw)
            if answered:
                answered(got.route)
            return got.text
        return ask

    # --- usage ---------------------------------------------------------------
    def warm(self, keep_ready: list[tuple[Route, dict]] = ()):
        codex = self._codex() if self.chatgpt else None
        if hasattr(codex, "warm"):
            codex.warm()
        if self.claude:
            self._kinds = [(route, kw) for route, kw in keep_ready if route.claude_model and route.prefer != "chatgpt"]
            self._keep_waiting()
        self._refresh_if_old()

    def _keep_waiting(self):
        """Have a Claude waiting for each of those kinds of request, on the model that would take it now."""
        wanted = [{"model": r.model, "effort": r.effort, **kw} for route, kw in self._kinds if (r := self.options(route).get(CLAUDE))]
        before, self._waiting = self._waiting, wanted
        for kind in wanted:
            if kind not in before:
                self.claude.keep_ready(**kind)
        for kind in before:
            if kind not in wanted:
                self.claude.let_go(**kind)

    def _refresh_if_old(self):
        if time.time() - self._read_at < REFRESH_SECONDS:
            return
        self._read_at = time.time()
        threading.Thread(target=self.refresh, name="usage", daemon=True).start()

    def available(self) -> list[str]:
        return ([CHATGPT] if self.chatgpt else []) + ([CLAUDE] if self.claude else [])

    def refresh(self, names=None):
        """Read the requested plans, at no cost. Never quote a cached balance after a failed read."""
        with self._lock:
            for service in self.available() if names is None else names:
                fresh, signed_out = [], False
                try:
                    client = self._codex() if service == CHATGPT and self.chatgpt else self.claude if service == CLAUDE else None
                    if read := getattr(client, "read_usage", None):
                        fresh = read() or []
                except CodexError as e:
                    signed_out = e.kind == "login"
                    if names is None and e.kind in ("login", "missing"):
                        self._resting[(service, "")] = time.time() + _REST[e.kind]
                    print(f"[usage] {service}: {e.kind}")
                except Exception as e:
                    print(f"[usage] {service}: {type(e).__name__}")
                self.meters[service] = fresh
                self.pacing.observe(service, fresh, signed_out=signed_out)
        if names is None:
            self._keep_waiting()
            self.on_usage()

    def pacing_reply(self, normalized: str) -> str | None:
        return self.pacing.handle(normalized, self.available(), self.refresh)

    def notice(self) -> str:
        names = self.pacing.names()
        if names:
            self.refresh(names)
            return self.pacing.report(names, automatic=True)
        return ""

    def usage_reply(self, normalized: str) -> str | None:
        """The answer to "how much usage do I have left?", or None if that isn't the question."""
        m = _USAGE.fullmatch(normalized)
        if not m:
            return None
        name = next((g for g in m.groups() if g), "")
        wanted = [CLAUDE if name.startswith("claude") else CHATGPT] if name else self.available()
        if name and wanted[0] not in self.available():
            return f"{wanted[0]} isn't set up here."
        self.refresh()
        return " ".join(self.pacing.report([s]) or self._spoken_usage(s) for s in wanted)

    def _spoken_usage(self, service: str) -> str:
        meters = [m for m in self.meters[service] if not m.model and (not m.resets_at or m.resets_at > time.time())]
        if not meters:
            return f"I can't read your {service} usage just now."
        parts = [f"{m.now():.0f}% used for {'this week' if m.kind.startswith('weekly') else 'this session'}"
                 for m in meters]
        top = max(meters, key=Meter.now)
        when = ""
        if top.resets_at and top.now() >= 50:
            at = datetime.fromtimestamp(top.resets_at)
            when = f", and resets {'today' if at.date() == datetime.now().date() else 'on ' + at.strftime('%A')} at {at:%H:%M}"
        return f"{service} is {' and '.join(parts)}{when}."

    def close(self):
        for s in (self._codex(), self.claude):
            if hasattr(s, "close"):
                s.close()
