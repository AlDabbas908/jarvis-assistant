"""Pick which route (and so which ChatGPT model) handles a request."""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Callable

from .config import Config
from .conversation import about_others

# Signature of the function that sends a prompt to a model. Injected so tests
# can run without the Codex CLI.
AskFn = Callable[..., str]


@dataclass
class Decision:
    route: str
    reason: str
    service: str = ""      # "ChatGPT" or "Claude" if the user asked for one by name
    chosen: object = None  # the Route with its service and model settled (Brain.chosen)
    base: object = None    # the Route itself, when it isn't one from config.yaml (a quiz)


QUICK = "quick question"  # why a short remark goes to chat: only that nothing else fits it

# Phrases that point at a route. Each match scores 1 (a strong phrase scores 2).
# Routes in config.yaml with these names get scored; other routes rely on the router.
_JOB = r"((hey|please|can you|could you|will you|would you|now|then|and|also|just|jarvis|okay|ok|quickly|go and)[ ,]+)*"  # said in front of one
SIGNALS: dict[str, list[tuple[str, int]]] = {
    "coding": [
        (r"\b(code|script|function|class|method|bug|debug|compile|stack ?trace|traceback|regex|sql|api|"
         r"json|yaml|html|css|javascript|typescript|python|java|c\+\+|c#|rust|golang|kotlin|swift|"
         r"powershell|bash|terminal|command line|git|github|repo|npm|pip|excel formula|spreadsheet formula|vba|macro)\b", 1),
        (r"\b(write|fix|refactor|debug|explain) (a |the |this |my )?(code|script|function|program|bug|error)", 2),
        (r"\b(error|exception) (message|code)?\b", 1),
    ],
    "writing": [
        (r"\b(email|e-mail|letter|essay|paragraph|cover letter|caption|tweet|post|poem|story|speech|"
         r"message|reply|text to|bio|summary|summari[sz]e|paraphrase|rephrase|rewrite|reword|proofread|"
         r"translate this|make (this|it) sound)\b", 1),
        (r"\b(write|draft|compose|rewrite|polish) (me |up )?(an? |the |my |this )?(quick |short |formal |polite )?(email|letter|message|text|essay|reply|post|speech|poem|story|cover letter)", 2),
        (r"\bdraft\b", 1),
    ],
    "pc": [
        # A command at the start: "open spotify", "close chrome", "type hello", "turn the volume up".
        (r"^(please |can you |could you |would you |go and |just )*(open|launch|start up|fire up|close|quit|"
         r"switch to|go to|pull up|bring up|minimi[sz]e|maximi[sz]e|type|press|mute|unmute|lock|"
         r"turn (the )?volume|turn (it|the sound) (up|down)|pause|skip|take a screen ?shot|shut down|restart)\b", 3),
        (r"\b(send (an? |the |that )?(e-?mail|reply|message (on|in) outlook)|e-?mail (him|her|them|my \w+|\w+ (and|saying|that|about|to say))|"
         r"reply to (the |that |his |her |their |my )?(latest |last )?(e-?mail|message from)|my inbox|unread|new e-?mails?|"
         r"check (my )?(?:e-?mails?|(?:new |unread )?mail)|read (me )?(my |the )?(latest |last |new )?e-?mails?|outlook|calendar|meetings?|appointments?|"
         r"schedule (a|an) \w+|remind me|wake me|set (a|an|my) (\w+ )?(timer|alarm|reminder))\b", 3),
        # Where sound comes out.
        (r"^((hey|please|can you|could you|now|and|just|jarvis|okay|ok|go)[ ,]+)*((put|switch|change|move|send|swap|play|set)\b.{0,40}? (on|to|onto|through)|back to|use) "
         r"(the |my )?([\w-]+ ){0,3}?(speakers?|headset|headphones?|earphones?|earbuds|airpods)\b", 3),
        # Music, settings and the calendar, asked for the way people do.
        (r"^((hey|please|can you|could you|now|and|just|jarvis|okay|ok)[ ,]+)*(play|put on) (?!(a |the |another )?(game|round|quiz|along|"
         r"chess|trivia|twenty|20|devil|dead)\b)\w|^(what's|what is|which|what) (song|track|music) (is |'s )?(this|playing|that|on)\b|"
         r"\b(stop|turn off|turn on) (the |my |some )?music\b|"
         r"\b(turn|switch) (on|off|up|down) (the |my )?(bluetooth|wi-?fi|brightness|dark mode|night light|airplane mode|hotspot)\b|"
         r"\b(turn|switch|put) (the |my )?(bluetooth|wi-?fi|brightness|dark mode|night light|airplane mode|hotspot) (on|off|up|down)\b|"
         r"\b(raise|lower|increase|decrease|reduce|dim) (the |my )?(volume|sound|brightness|screen)\b", 3),
        (r"^(so |and |jarvis,? )?(am i (free|busy)|what do i have (on )?(this|next|on|today|tomorrow)|do i have (anything|something) (on|planned))\b|"
         r"\b(cancel|move|reschedule|push back) (my|the) .*\b(appointment|meeting|event|lesson|session|dentist|doctor)\b", 3),
        (r"^(please |can you |could you |okay |and )*(forward|delete|archive|reply to) (it|that|this|the|to|his|her|their|my|\w+'s)\b", 3),
        # "Did that email send?" is looked up in Outlook, not guessed.
        (r"\b(did|has|was|is|(if|whether)) (the|that|my) e-?mail\b.*\b(send|sent|go|goes|gone|went|through|leave|left)\b|"
         r"\bwhat happened (to|with) (the|that|my) e-?mail\b", 3),
        # "Write an email to Omar" is an email to open in Outlook, not just words to read out, so it
        # has to beat everything the writing route scores for it.
        (r"(?<!how do i )(?<!how to )(?<!how should i )(?<!how would you )\b(write|draft|compose|prepare|start|make|create|do) "
         r"(me |up |us )?(an? |another |the |my )?((new|quick|short|formal|polite|nice|friendly) )*e-?mail\b"
         r"(?! (template|address|subject|signature|parser|script|function|regex|validator|client|app|list|newsletter))", 7),
        (r"^((yes|yeah|okay|ok|then|please|just|can you|could you|and)[ ,]+)*(send|e-?mail) (it|that|this)\b", 3),
        # Jarvis's own display.
        (r"\b((on|to|from|off) (the |your |my )?(hud|display)|(the|your) (hud|display|interface|panels?)|"
         r"put .+ (up )?on (the |my )?screen)\b", 3),
        # Things only the mouse and a look at the screen can do.
        (r"\b(click|scroll (up|down|to|through)|fill (in|out) (the|this|that|my)|"
         r"(look at|see|read|on) (my|the|this) screen|use (my|the) (pc|computer|mouse|screen))\b", 3),
        # Jobs asked for in few words. A chat model would only hand these over, seconds later.
        (rf"^{_JOB}((text|message|whats ?app|dm) (?!me\b|us\b|you\b|to\b|an?\b|the\b|size|messages?|files?|editor|box|is\b|in\b|from\b|received)(my )?[\w']+ \w|"
         r"tell (?!me\b|us\b|you|them all|an?\b|the (truth|time|difference|story)|jokes?|stories|jarvis|ultron|friday)(my )?[\w']+ \w|"
         r"ask (?!me\b|us\b|you|an?\b|again|away|claude|chat ?gpt|jarvis|ultron|friday)(my )?[\w']+ (if|whether|what|when|where|how|who|why|to|for|about)\b)", 3),
        (rf"^{_JOB}((read|check|open|show)( me)? (my |the )?(new |latest |last |unread )?(whats ?app )?messages?|(do i have |have i got |are there )?any (new |unread )?(messages|texts))\b", 3),
        (rf"^{_JOB}(add|put) .+ (on|for|at) ((next |this )?(mon|tues|wednes|thurs|fri|satur|sun)day|today|tonight|tomorrow|the \d{{1,2}}(st|nd|rd|th)?)\b", 3),
        (rf"^{_JOB}((print|rename|save|copy|duplicate|zip|send|share|attach|delete|move) (this|that|it|my|the|these|those)\b(?!.*\b(python|java|javascript|code|script|function|loop|variable|column|sql)\b)|"
         r"(call|phone|ring|facetime) (?!me\b|it\b|us\b|you|of\b|an?\b|the\b|for\b)(my )?[\w']+( \w+)?$|"
         r"(make|create) (me )?(an? |another )?(new )?folder|cancel (everything|all)\b|clear my \w+day|mark (it|that|them|all|every\w*) |put (this|that|the) song on)", 3),
        (r"\b(on (my|the) (pc|computer|laptop|screen)|desktop|downloads folder|documents folder|window)\b", 1),
    ],
    "reasoning": [
        (r"\b(plan|strategy|compare|comparison|pros and cons|trade-?offs?|should i(?! (?:bring|wear|take|pack|need)\b)|which is better|decide|decision|"
         r"analy[sz]e|analysis|calculate|solve|prove|proof|equation|integral|derivative|probability|statistics|"
         r"optimi[sz]e|budget|schedule|timetable|itinerary|roadmap|step by step|puzzle|riddle|logic|estimate)\b", 1),
        (r"\b(think (hard|carefully|it through)|work (it|this) out|reason (it|this) through|in depth|detailed analysis)\b", 2),
        (r"\d+\s*[-+*/x^]\s*\d+", 1),
    ],
}


def score_routes(text: str, cfg: Config) -> dict[str, int]:
    from .actions.runner import plain

    t = plain(text).lower()  # "okay, so open Notepad and..." is still a command at the start
    scores = {name: 0 for name in cfg.routes}
    for name, patterns in SIGNALS.items():
        if name in scores:
            for pattern, weight in patterns:
                scores[name] += weight * len(re.findall(pattern, t))
    return scores


def local_route(text: str, cfg: Config) -> Decision | None:
    """Pick a route on this PC when the request makes it obvious. None means ask the router."""
    fallback = cfg.router.get("fallback_route", next(iter(cfg.routes)))
    words = re.sub(r"^(hey |ok )?jarvis[,.!]?\s*", "", text.strip().lower()).split()
    scores = score_routes(text, cfg)
    ranked = sorted(scores.items(), key=lambda kv: kv[1], reverse=True)
    (best, top), second = ranked[0], (ranked[1][1] if len(ranked) > 1 else 0)
    if top >= 2 and top - second >= 1:
        return Decision(best, f"sounds like {best}")
    if top == 0:
        # A short question can take twice as many words to ask politely. Count the question,
        # but leave the full request (including how short to make the answer) for the model.
        from .actions.runner import plain

        question = plain(text).lower()
        if re.match(r"^(?:what|who|when|where|why|how|which|explain|tell me)\b", question) and not re.search(r"\b(in detail|at length|thoroughly|in full)\b", question):
            brief = re.sub(r" in (?:a|one|two|1|2) (?:short )?sentences?[.!?]*$", "", question)
            words = (brief.removeprefix("explain ") if brief != question else question).split()
        short = int(cfg.router.get("short_request_words", 8) or 0)
        if short and len(words) <= short and fallback in cfg.routes:
            return Decision(fallback, QUICK)
    return None


def keyword_route(text: str, cfg: Config) -> Decision | None:
    lowered = text.lower()
    for route in cfg.routes.values():
        for kw in route.keywords:
            if kw and kw in lowered:
                return Decision(route.name, f'heard "{kw}"')
    return None


def build_router_prompt(text: str, cfg: Config, waiting: str = "", recent=()) -> str:
    """recent: the last few (user, answer) exchanges, so "the second one" can be understood."""
    lines = [
        "You are the request router for a voice assistant. Do not answer the request",
        "and do not run any commands. Choose the single best route for it.",
        "",
        "Routes:",
    ]
    for r in cfg.routes.values():
        lines.append(f"- {r.name}: {r.description}")
    lines += [
        "",
        "Guidance: pick chat for anything a quick, friendly answer handles, even if it",
        "mentions a topic like maths or writing in passing. Pick a stronger route only when",
        "the request clearly needs it (real code, a full piece of writing, multi-step thinking).",
        "Pick pc whenever the user wants something done on the computer or in Outlook (open,",
        "type, send or read email, calendar), even if it also involves writing.",
        *([waiting] if waiting else []),
        *(["", "The conversation just before, only to understand what the request is about:",
           *[f"User: {said[:300]}\nAssistant: {answered[:300]}" for said, answered in recent], *about_others(answered for _, answered in recent)] if recent else []),
        "",
        "Reply with JSON only, shaped as {\"route\": \"<name>\", \"reason\": \"<a few words>\"}.",
        "",
        f"Request: {text}",
    ]
    return "\n".join(lines)


def router_schema(cfg: Config) -> dict:
    return {
        "type": "object",
        "properties": {
            "route": {"type": "string", "enum": list(cfg.routes)},
            "reason": {"type": "string"},
        },
        "required": ["route", "reason"],
        "additionalProperties": False,
    }


def parse_router_reply(reply: str, cfg: Config) -> Decision | None:
    from .model_answers import OddAnswer, checked, decode

    if not isinstance(reply, str):
        return None
    match = re.fullmatch(r"([A-Za-z]{1,12}!\s*)?(\{.*\})", reply.strip(), re.DOTALL)
    if match:
        try:
            data = decode(match[2])
            route = data["route"].strip().lower()
            checked({**data, "route": route}, router_schema(cfg))
            if route in cfg.routes and (not match[1] or route in ("chat", "reasoning")):
                return Decision(route, str(data.get("reason", "")).strip())
        except (OddAnswer, AttributeError, KeyError, TypeError):
            return None
    # A bare name is never enough to choose a route that runs tools.
    for name in ("chat", "reasoning"):
        if name in cfg.routes and re.fullmatch(rf"(?:I'd pick )?{name}(?: here)?[.!]?", reply.strip(), re.I):
            return Decision(name, "router named it")
    return None


QUESTION = re.compile(r"^(what|who|when|where|why|how|is|are|am|do|does|did|will|should|which|whose|tell me|thank)\b")


def decide_locally(text: str, cfg: Config, waiting: str = "") -> Decision | None:
    """The route if it can be picked on this PC (keywords, obvious phrasing, rules mode),
    or None when the router model has to be asked.
    waiting: what the user may still be talking about (an email just drafted), for the router model.
    A short remark then may well be a correction to it, so it isn't taken for small talk."""
    forced = keyword_route(text, cfg)
    if forced:
        return forced

    fallback = cfg.router.get("fallback_route", next(iter(cfg.routes)))
    mode = cfg.router.get("mode", "hybrid")
    # hybrid: decide on this PC when it's obvious (instant), ask the router model when it isn't.
    if mode in ("hybrid", "rules"):
        local = local_route(text, cfg)
        said = re.sub(r"^(hey |ok |okay )?jarvis[,.!]?\s*", "", text.strip().lower())
        if local and waiting and mode == "hybrid" and local.route in ("chat", "writing") and \
                len(said.split()) > 2 and not QUESTION.match(said):
            return None
        if local:
            return local
        if mode == "rules":
            scores = score_routes(text, cfg)
            best = max(scores, key=scores.get)
            return Decision(best if scores[best] else fallback, "best keyword match" if scores[best] else "default route")
    return None


def choose_route(text: str, cfg: Config, ask: AskFn, waiting: str = "", recent=()) -> Decision:
    local = decide_locally(text, cfg, waiting)
    if local:
        return local

    fallback = cfg.router.get("fallback_route", next(iter(cfg.routes)))

    try:
        reply = ask(
            build_router_prompt(text, cfg, waiting, recent),
            model=cfg.router.get("model", "gpt-6-luna"),
            effort=str(cfg.router.get("effort", "low")),
            sandbox="read-only",
            output_schema=router_schema(cfg),
        )
    except Exception as e:  # router trouble should never stop Jarvis answering
        return Decision(fallback, f"router failed: {e.__class__.__name__}")
    return parse_router_reply(reply, cfg) or Decision(fallback, "router reply unclear")
