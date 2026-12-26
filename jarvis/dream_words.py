"""What is said to have a world built, and to move about in the one that is up (dream.py). No model reads any of this."""
from __future__ import annotations

import re

from .dream_ready import READY
from .turning import plain

# ---------- one to be built ----------
_NOUN = r"(?:world|planet|realm|kingdom|landscape|dreamscape|dream ?land|wonderland|land)"
_A = r"(?:(?:me|us) )?(?:(?:a|an|another|some|one|my|the|your)(?: (?:whole|entire|complete|new|little|small|tiny|big|huge))* )?"
_BUILD = r"(?:i want you to |let's |i(?:'d| would) (?:like|love) you to |i want |i(?:'d| would) like )?(?:build|make|create|dream up|dream|imagine|invent|design|conjure(?: up)?|generate|come up with)"
_SHOW = r"(?:show|give|take me (?:in)?to|take us (?:in)?to|bring me to|open)"
_I = r"(?:(?:i(?:'d| would) (?:like|love|want) to|i want to|i wanna|let me|let's|can i|could i|let us|can we) )"
_THROUGH = r"(?:through|over|around|across|above|about in|round|inside)"
_PREP = r"(?:of|with|where|made|that|in|on|full|under|at|covered|by|which|when|from|inside|like|above|below|during|after|beneath|underneath|over|behind|between|among|without|so|and|for me|to fly|i can|we can)"
_FREE = r"(?:(?!(?:of|the|to|in|for|about|is|on|with)\b)[\w'-]+ )"
_NATURE = (r"(?:forests?|woods|jungles?|mountains?|valleys?|islands?|deserts?|oceans?|seas?|reefs?|lakes?|rivers?|city|cities|towns?|villages?|castles?|palaces?|temples?|gardens?|beach(?:es)?|canyons?|volcano(?:e?s)?|caves?|cliffs?|swamps?|meadows?|fields?|hills?|"
           r"ruins|moon|mars|place|space station|harbou?rs?|coast|glaciers?|waterfalls?|labyrinth|maze|dunes)")
# "World" in these is something else, or they belong to another of his features.
_ELSE = re.compile(r"\b(?:minecraft|roblox|fortnite|terraria|blender|unity|unreal|obsidian|vaults?|notes?|maps?|globe|world (?:cup|war|wars|bank|record|records|news|cities|leaders?|economy|championship|trade|health|book|clock|time|population|series|of warcraft)|"
                   r"pictures?|photos?|images?|videos?|clips?|films?|movies?|songs?|music|playlist|soundtrack|stor(?:y|ies)|poems?|essays?|presentation|slides?|document|poster|logo|quiz|wallpaper|spreadsheet|diagram|graph|model|3d ?print\w*|printer|hologram|"
                   r"trip|holiday|flights?|tickets?|hotel|directions|route|traffic|restaurants?|cafe|gym|mall|website|app|emails?|messages?|remind(?:er)?|calendar|alarm|timer|tool|calculator|mission|podcast|episode|memory palace)\b")
_THEN = re.compile(r"\b(?:and|then) (?:then )?(?:send|email|message|text|call|remind|play|search|google|tell)\b")
_ASKS = re.compile(r"(?:what|why|who|when|how|is|are|does|did|would|will|should|do|explain|tell)\b")

_WORLD = re.compile(rf"(?:{_BUILD}|{_SHOW}) {_A}(?P<a>{_FREE}{{0,6}}?)(?P<n>{_NOUN})(?P<b> {_PREP}\b.+)?")
_PLACE = re.compile(rf"{_BUILD} {_A}(?P<a>{_FREE}{{0,4}}?)(?P<n>place)(?P<b> {_PREP}\b.+)")
_DREAM = re.compile(rf"(?:(?:{_BUILD}|{_SHOW}) )?{_A}(?:new )?dream ?(?:world|place|land)s?(?: (?:mode|please))?(?:(?: of| with| where| about)?(?P<b> .+))?")
_DREAM_OF = re.compile(r"(?:dream (?:me |us )?up|conjure up|conjure) (?P<b>.+)")
_FLY = re.compile(rf"(?:{_I}(?:fly|soar|glide|float|walk) {_THROUGH}|(?:fly|soar) (?:me|us) {_THROUGH}|take (?:me|us) (?:flying|soaring|on a flight|for a fly|for a flight) {_THROUGH}) (?P<b>.+)")
_THAT = re.compile(rf"(?:{_BUILD}) {_A}(?P<b>.+?) (?:that |which |so (?:that )?)?(?:(?:i|we) can|for (?:me|us) to|to) (?:fly|soar|walk|float|explore|wander)(?: (?:through|over|around|across|in|round|about in|inside))?")
_IMAGINE = re.compile(rf"(?:imagine|picture|let's imagine|dream) (?P<b>(?:a|an|some|the|two|three|four|five|ten|a hundred|hundreds of|thousands of|endless|giant|huge|floating) (?:[\w'-]+ ){{0,6}}?{_NATURE}(?: {_PREP}\b.+)?)")
_ANY = re.compile(rf"(?:(?:{_BUILD}|{_SHOW}) (?:(?:me|us) )?(?:a|an|any|another|some|one of your|your favou?rite|a different|the next)(?: (?:random|new|nice|cool|beautiful|crazy|surprise|dream|different|whole|3 ?d))* ?(?:dream )?worlds?(?: (?:of your own|you like|please|to fly (?:through|in)|i can fly (?:through|in)|to explore|for me))*|"
                  r"(?:surprise me with|pick) (?:a|another|any) (?:new )?(?:dream )?world|(?:open |start |show me |enter )?(?:the |your )?dream worlds?|take me (?:somewhere|to somewhere|to a place) (?:magical|imaginary|out of this world|that (?:doesn't|does not) exist|unreal)|take me to (?:another|a different|a new) world)")
_GO_READY = re.compile(rf"(?P<v>{_BUILD}|take (?:me|us) (?:in)?to|take (?:me|us)|{_SHOW}) {_A}(?P<b>.+)")
_REAL = re.compile(r"egypt|pyramid|(?:the )?(?:sea|ocean|coral reefs?|deserts?)")   # "show me a coral reef" may as well be pictures
_POLISH = re.compile(r"^(?:a|an|the|some|of|about|with) |(?: (?:please|for me|(?:that |and |so )?(?:i can |let me |to |fly me )?(?:fly |walk )?(?:through|over|around)(?: it)?))+$")


def ready(what: str) -> dict | None:
    """The world he has ready that `what` asks for and nothing more."""
    what = _POLISH.sub("", _POLISH.sub("", what.strip()))
    return next((w for w in READY if re.fullmatch(w["says"], what) or what in (w["title"].lower(), w["title"].lower().removeprefix("the "))), None)


def asked(text: str) -> tuple[str, dict | None] | None:
    """(the place in the user's words, the ready world it is) if `text` asks for a world, else None. ("", None): any will do."""
    t = re.sub(r"^(?:so|and|also|then|well|right|now|hey) ", "", plain(text))
    if not t or len(t.split()) > 160 or _THEN.search(t) or _ELSE.search(t):
        return None
    if _ANY.fullmatch(t):
        return "", None
    m = _GO_READY.fullmatch(t)
    if m and (w := ready(m["b"])) and not (_REAL.match(re.sub(r"^(?:a|an|the) ", "", m["b"])) and not re.search(rf"{_BUILD}$", m["v"])):
        return m["b"], w
    for rx in (_DREAM, _WORLD, _PLACE, _FLY, _THAT, _DREAM_OF, _IMAGINE):
        m = rx.fullmatch(t)
        if not m:
            continue
        got = {k: v or "" for k, v in m.groupdict().items()}
        if rx is _WORLD and not got["b"] and (not got["a"].strip() or re.match(_SHOW, t) and not re.search(r"\b(?:a|an|another)\b", t)):
            continue  # "show me the world"
        what = (got.get("a", "") + got.get("n", "") + got["b"]).strip()
        if rx is _THAT and re.match(r"(?:it|this|that|them|me|sure|it so|a (?:drone|plane|bird|kite|paper plane))\b", what):
            continue
        if rx is _FLY and re.match(r"(?:it|this|that|there|here|them|my|the (?:notes?|list|day|plan|homework|answers?|questions?|steps?)|(?:the )?(?:world|globe|earth))\b", what):
            continue
        if not what or _ASKS.match(what):
            continue
        return what, ready(what)
    return None


# ---------- those there are ----------
MINE = re.compile(r"(?:(?:show|list|tell)(?: me)? |what are |which are |open )?(?:all )?(?:my|your|the) (?:dream )?worlds(?: list)?(?: (?:you(?:'ve| have) (?:built|made)|there are))?|"
                  r"(?:what|which) (?:dream )?worlds (?:do you have|do i have|have you (?:got|built|made)(?: for me)?|did you (?:build|make)(?: for me)?|are there|can you (?:show me|take me to|build)|can i (?:go to|fly through|see))")
BACK_TO = re.compile(r"(?:(?:take|bring|fly) (?:me|us) (?:back )?(?:in)?to|(?:let's )?go (?:back )?(?:in)?to|open|show me|bring back|bring up|put up|return to|back to|i want to go (?:back )?to)(?: (?:the|my|our|that))? (?P<w>.+?)(?P<sure> (?:dream )?world)?(?: again)?")
FORGET = re.compile(r"(?:delete|forget|remove|throw away|get rid of|scrap)(?: (?:the|my|that))? (?P<w>.+?) (?:dream )?world")
AGAIN = re.compile(r"(?:open|show me|bring back|bring up|put up|(?:go |take me )?back (?:in)?to) (?:that|the|my)(?: last)? (?:dream )?world(?: again)?|take me back (?:there|in)")

# ---------- while one is up ----------
IT = r"(?:it|that|this|(?:the|this|that|your|my) (?:dream )?(?:world|place|planet|land|dream)|dream world)"
_NAMED = IT.replace("it|that|this|", "", 1)
_BIT = r"(?: (?:a (?:bit|little)(?: more)?|some more|more|again|slightly|further|even|much|please|now))*"
_DEG = r"(?: (?:by )?(?P<n>\d{1,3}) degrees)?"
_MOVES = (  # (order for the page, how it is said, what he says)
    ("forward", rf"(?:(?:go|fly|move|head|walk|glide) (?:forwards?|ahead|straight(?: on| ahead)?|onwards?)|forwards?|straight (?:on|ahead)|onwards?|(?:start|keep|carry on) (?:flying|going|moving|walking)(?: forwards?| straight)?|(?:let's )?fly|full speed ahead|off we go|let's go){_BIT}", "Off we go."),
    ("back", rf"(?:(?:go|fly|move|walk) (?:backwards?|back a (?:bit|little))|backwards?|reverse|back (?:off|up)|pull back){_BIT}", "Backing away."),
    ("stop", r"(?:stop(?: (?:there|here|moving|flying|walking|turning|right there))?|hover(?: (?:here|there))?|(?:stay|hold|wait) (?:here|there|it there)|freeze|halt|hold on here)", "Holding here."),
    ("faster", rf"(?:(?:go|fly|move|walk|a bit|a little|much) )?(?:faster|quicker){_BIT}|speed (?:it )?up{_BIT}|pick up (?:the )?(?:speed|pace)|full speed", "Faster."),
    ("slower", rf"(?:(?:go|fly|move|walk|a bit|a little|much) )?(?:slower|more slowly){_BIT}|slow (?:it )?down{_BIT}|not so fast|too fast", "Slower."),
    ("left", rf"(?:turn|go|look|fly|bank|head|steer|move)(?: (?:to )?(?:the|your|my))? left{_BIT}{_DEG}|(?:to the )?left{_BIT}", "Left it is."),
    ("right", rf"(?:turn|go|look|fly|bank|head|steer|move)(?: (?:to )?(?:the|your|my))? right{_BIT}{_DEG}|to the right{_BIT}|a (?:bit|little) (?:to the )?right", "Right it is."),
    ("round", r"(?:turn|look|spin|go) a?round|look (?:back|behind (?:me|us|you))|what(?:'s| is) behind (?:me|us|you)|(?:turn|do) a 180|turn 180(?: degrees)?", "Turning round."),
    ("look up", rf"look (?:up|at the sky){_BIT}|show me the sky", "Up there."),
    ("look down", rf"look (?:down|at the ground|below){_BIT}|what(?:'s| is) (?:below|under|beneath|underneath)(?: (?:me|us))?", "Down there."),
    ("up", rf"(?:go|fly|move|climb|take me|get|head)(?: up(?:wards?)?| higher| up higher){_BIT}|(?:up|higher){_BIT}|climb|rise(?: up)?|gain height", "Climbing."),
    ("down", rf"(?:go|fly|move|climb|take me|get|head)(?: down(?:wards?)?| lower| down lower){_BIT}|(?:down|lower){_BIT}|descend|sink|dive(?: down)?|lose height", "Going down."),
    ("walk", r"land(?: (?:here|there|now|on the ground|me|us))?|touch down|(?:put|set) (?:me|us) down|let me (?:walk|land)|(?:let's |i want to )?walk(?: (?:around|about|here|on the ground))?|(?:start )?walking|on foot", "You're on the ground."),
    ("fly", r"take off(?: again)?|lift off|(?:start|back to) flying(?: again)?|(?:let me|i want to|let's) fly again|fly again|get (?:me|us) (?:up )?in the air", "Up we go."),
    ("start", r"(?:take me |go |fly )?back to (?:the (?:start|beginning)|where (?:i|we) (?:started|began|came in))|(?:take me )?to the (?:start|beginning)", "Back where you came in."),
)
LEAVE = re.compile(rf"leave(?: it)?|(?:leave|exit|quit|end|wake up from|get (?:me )?out of|take me out of|(?:i(?:'m| am) )?done with|stop) (?:{_NAMED}|the dream|dreaming|dream world)|(?:bring|take|get) me (?:back )?(?:to (?:the )?(?:real world|reality)|out of here)|back to (?:the )?(?:real world|reality)")
TOUR = re.compile(rf"show me (?:a?round|everything|the sights)|(?:give|take) (?:me|us) (?:a|the|on a|on the) (?:grand |guided |quick )?tour(?: of {IT})?|(?:a |the )?(?:guided )?tour(?: please)?|fly me (?:a?round|through (?:it|everything))|take me (?:a?round|through (?:it|everything))|show me a?round again")
WHERE = re.compile(rf"where (?:can|should|could) (?:i|we) (?:go|fly)(?: (?:here|to|next|in {IT}))?|what(?:'s| is|'s there| is there| are there| can (?:i|we)| else is there| else can (?:i|we))(?: (?:here|there|to see|see|to visit|visit|in {IT}|around(?: here| me)?|out there))+|what places are (?:there|here)")
NEXT = re.compile(r"(?:take me to |go to |show me |fly to )?the next (?:one|place|stop|spot|thing)|next (?:place|stop|spot)|where (?:next|to next)")
_TO = re.compile(r"(?:(?:take|fly|bring|walk) (?:me|us)|(?:let's |let us |can we |i want to )?(?:go|fly|head|walk|swim|sail|get)|land|let's see|let me see|i want to see|show me|look|zoom in|zoom|move|go and see)(?: (?:back|over|up|down|closer|on|out|across|near))*(?: (?:in|on|at|to|towards?|near|by|beside|round|around|over|behind|inside|into|through|above))* "
                 r"(?:the |that |a |one of the |some )?(?P<w>[\w' ]+?)(?: (?:again|over there|up close|from up close))*|(?:what about|how about|and) (?:the|that) (?P<w2>[\w' ]+)")
_IS = re.compile(r"(?:where(?:'s| is| are)|what(?:'s| is| are)|tell me about) (?:the |that |those )(?P<w>[\w' ]+)")

_TIMES = {"dawn": r"dawn|sunrise|(?:early )?morning", "day": r"day(?: ?time)?|noon|midday|afternoon|sunny|daylight", "sunset": r"sunset|golden hour|evening", "dusk": r"dusk|twilight|nightfall", "night": r"night(?: ?time)?|midnight|dark outside"}
_WHEN = "|".join(f"(?P<{k}>{v})" for k, v in _TIMES.items())
_TIME = re.compile(rf"(?:(?:make|turn|change|set|switch) (?:{IT}|the (?:sky|time(?: of day)?))(?: (?:to|in to|into|be))?|(?:i want|let) it (?:to )?(?:be|turn)|it should be|(?:show me|let me see|what does|what would|how does|how would) {IT}(?: look(?: like)?)?|what (?:about|if it (?:was|were))|how about) (?:at |the |a |in the )*(?:{_WHEN})(?: (?:please|now|instead|here))*|"
                   rf"(?:at |in the )(?:{_WHEN.replace('(?P<', '(?P<x')})")
_IN_AIR = {"snow": r"snow(?:ing|fall|y|flakes)?", "rain": r"rain(?:ing|y|fall)?", "embers": r"embers|ash(?:es)?", "fireflies": r"fireflies|glow ?worms", "petals": r"(?:falling )?petals", "leaves": r"falling leaves", "bubbles": r"bubbles", "dust": r"dust|sand ?storm", "sparks": r"(?:magic )?(?:sparks|sparkles|glitter|stardust)"}
_FALLS = "|".join(f"(?P<{k}>{v})" for k, v in _IN_AIR.items())
_OFF = r"(?:stop|no more|no|clear|get rid of|remove|turn off|take away|make it stop)(?: (?:the|all the|that))*"
_AIR = re.compile(rf"(?:make it|let it|let there be|add|start|give me|i want|bring|bring on|have it|can it|put in|put)(?: (?:some|a bit of|a little|more|lots of|heavy|light|the|start))* (?:{_FALLS})(?: (?:in here|here|again|please|now|harder|in the air|falling|to {IT}))*")
_STILL = re.compile(rf"{_OFF} (?:{_FALLS})|turn (?:the )?(?:{_FALLS.replace('(?P<', '(?P<x')}) off|clear (?:the )?(?:weather|air|skies)")
_FOG = re.compile(r"(?:make it|add|bring in|give me|let there be|i want|put in|roll in)(?: (?:some|a bit of|a little|more|thick|the|very|really))* (?:fog(?:gy|gier)?|mist(?:y|ier)?|haz[ey])(?: please)?")
_NO_FOG = re.compile(rf"{_OFF} (?:fog|mist|haze)|(?:clear|lift) (?:up )?the (?:fog|mist|haze)|let me see further")
_AURORA = re.compile(r"(?:add|give me|show me|turn on|let there be|i want|put)(?: (?:some|the|an|in))* (?:northern lights|aurora(?: borealis)?|southern lights)(?: (?:in|to) the sky)?")
_BIG_MOON = re.compile(r"(?:add|give me|make|i want|put)(?: (?:the|a|up))* (?:(?:huge|giant|big|bigger|enormous|full|massive) moon|moon (?:much |a lot )?(?:bigger|huge|giant|enormous))(?: in the sky)?")

COLOURS = {"red": "#b8322e", "orange": "#dd7a2c", "yellow": "#e8c33c", "gold": "#d9a93f", "golden": "#d9a93f", "green": "#4c8f45", "blue": "#3a6fc0", "light blue": "#8fc3ea", "dark blue": "#203a78", "turquoise": "#34b3a8", "teal": "#1f8585", "purple": "#7b46b0", "violet": "#8a5cd0", "pink": "#ec86b4",
           "white": "#f0f0ee", "black": "#1f1f26", "grey": "#83878d", "gray": "#83878d", "silver": "#b9c2cc", "brown": "#7a5638"}
_COLOUR = re.compile(rf"(?:make|turn|paint|colou?r) (?:all )?(?:the |that |those )?(?P<w>[\w' ]+?) (?:to |into )?(?P<c>{'|'.join(sorted(COLOURS, key=len, reverse=True))})")
_BIGGER = r"bigger|larger|taller|huge|giant|enormous|twice as big"
_SIZE = re.compile(rf"make (?:all )?(?:the |that |those )?(?P<w>[\w' ]+?) (?:a (?:bit|little|lot) |much |even )?(?P<h>{_BIGGER}|smaller|tiny|shorter|half as big)|(?P<h2>shrink|enlarge) (?:the |that |those )?(?P<w2>[\w' ]+)")
_MANY = re.compile(r"(?:(?:add|make|give me|put in|plant|i want|let's have)(?: (?:some|a lot|a few|lots|many|even))* )?(?P<h>more|fewer|less|twice as many|half as many) (?P<w>[\w' ]+?)(?: please)?")
_GONE = re.compile(rf"(?:remove|delete|take away|get rid of|lose|take out|no more|i don't want)(?: (?:the|all|that|those|any|this|these))* (?P<w>[\w' ]+?)(?: (?:from|in|out of) {IT})?|(?:take|get) (?:the|that|those) (?P<w2>[\w' ]+?) (?:away|out)(?: of {IT})?")
UNDO = re.compile(r"undo(?: (?:it|that|this|the (?:last )?change))?|(?:go|change|put|take)(?: (?:it|that|this))? back(?: (?:one|a) step)?(?: to (?:how|what|the way) (?:it|that) was(?: before)?)?|(?:put|bring) (?:it|that|them) back(?: how it was)?|i liked it better before")

# What is said to change it goes to a model, if the whole of it can only be about a place: his other features have first call on the rest.
_CHANGE = re.compile(r"(?P<so>(?:(?:can (?:you|there|we)|could (?:you|there|we)|i want|i'd like|let there|now|what if (?:there (?:was|were)|it had)|there should) )*)(?P<v>add|put|build|place|fill|cover|surround|plant|give|have|be|replace|swap|turn|make|change|move|raise|lower|flood|freeze|set|grow|drop|light) (?P<x>.+)")
_NOT_HERE = re.compile(r"\b(?:lists?|calendar|remind(?:er|ers)?|timers?|alarms?|volume|music|songs?|playlists?|queue|spotify|emails?|messages?|whatsapp|notes?|documents?|essays?|files?|folders?|windows?|screen|monitor|brightness|homework|slides?|spreadsheet|cell|tabs?|vaults?|project|mission|"
                       r"budget|bag|appointment|meeting|event|class|my|lights? (?:on|off|down|up|to)|lamps?|keyboard|text|font|sound|voice|heating|yourself|your|tomorrow|today|tonight|o'clock|minutes?|hours?|percent|louder|quieter|sentence|paragraph|words?|sure|sense|joke|dinars?|dollars?)\b")
_LAND = r"(?:sky|skies|ground|land|sand|grass|water|sea|ocean|lake|river|lava|ice|sun|moon|stars|clouds?|mountains?|hills?|cliffs?|islands?|horizon|snow|air|fog|mist|haze|world|place|planet|forest|trees|city|desert|valley)"


def _stem(w: str) -> str:
    w = re.sub(r"'s$", "", w)
    if len(w) > 4 and w.endswith("ies"):
        return w[:-3] + "y"
    return re.sub(r"(?<=\w\w)(?:(?<=[sxh])es|(?<!s)s)$", "", w)


def stems(said: str) -> set[str]:
    return {_stem(w) for w in re.findall(r"[^\W_]+(?:'[a-z]+)?", said.lower()) if w not in ("the", "a", "an", "of", "my", "your", "that", "this", "those", "some", "all", "one", "big", "world")}


def one_of(said: str, names: list[str]) -> str:
    """Which of `names` is meant, "" if none is or two could be."""
    words = stems(said)
    fits = sorted((len(words ^ of), n) for n in names for of in [stems(n)] if words and of and (words <= of or of <= words and len(words) <= len(of) + 1))
    return fits[0][1] if fits and (len(fits) == 1 or fits[0][0] < fits[1][0] or fits[0][1].lower() == fits[1][1].lower()) else ""


def _key(m: re.Match | None) -> str:
    return next((k.lstrip("x") for k, v in m.groupdict().items() if v), "") if m else ""


def moves(t: str) -> tuple[str, str, int]:
    """(what the page is to do, what he says, by how many degrees) for "turn left", "faster", "land here"; "" if it is none of them."""
    for do, rx, says in _MOVES:
        if m := re.fullmatch(rx, t):
            return do, says, min(180, int(m.groupdict().get("n") or 0))
    return "", "", 0


def place(t: str) -> tuple[str, bool]:
    """(what "take me to the castle" names, whether it is only asked about)."""
    if m := _IS.fullmatch(t):
        return m["w"], True
    m = _TO.fullmatch(t)
    return ((m["w"] or m["w2"]), False) if m else ("", False)


def edit(t: str) -> tuple:
    """A change that needs no model: ("time", "night"), ("air", "snow" or ""), ("fog", True), ("aurora",), ("moon",), ("more", what, times), ("size", what, times),
    ("colour", what, colour), ("gone", what). () if it is none."""
    if when := _key(_TIME.fullmatch(t)):
        return "time", when
    if falls := _key(_AIR.fullmatch(t)):
        return "air", falls
    if _FOG.fullmatch(t) or _NO_FOG.fullmatch(t):
        return "fog", bool(_FOG.fullmatch(t))
    if m := _STILL.fullmatch(t):
        return "air", "", _key(m)
    if _AURORA.fullmatch(t):
        return ("aurora",)
    if _BIG_MOON.fullmatch(t):
        return ("moon",)
    if m := _MANY.fullmatch(t):
        return "more", m["w"], {"more": 1.8, "twice as many": 2, "half as many": 0.5}.get(m["h"], 0.5)
    if m := _SIZE.fullmatch(t):
        how = m["h"] or m["h2"]
        return "size", m["w"] or m["w2"], 2.2 if how in ("huge", "giant", "enormous") else 2 if how == "twice as big" else 1.5 if re.fullmatch(_BIGGER, how) or how == "enlarge" else 0.35 if how == "tiny" else 0.6
    if m := _COLOUR.fullmatch(t):
        return "colour", m["w"], m["c"]
    if m := _GONE.fullmatch(t):
        return "gone", m["w"] or m["w2"]
    return ()


def for_model(t: str, names: list[str]) -> bool:
    """Whether "add a dragon", "make the mountains purple" can only be about the world that is up."""
    m = _CHANGE.fullmatch(t)
    if not m or len(t.split()) > 60 or _NOT_HERE.search(t):
        return False
    first = re.split(r"\b(?:to|into|with|in|on|near|by|next|around|over|under|behind|that|which|where|and)\b", m["x"])[0].strip()
    if m["v"] in ("have", "be") and not m["so"]:
        return False  # "have a good night"
    if m["v"] in ("add", "put", "build", "plant", "place", "have", "be") and re.match(r"(?:a|an|some|another|more|two|three|four|five|six|ten|a few|lots|hundreds|giant|huge|the|\d+)\b", first):
        return True
    return bool(re.search(rf"\b{_LAND}\b", t) or one_of(first, names) or any(stems(n) and stems(n) <= stems(t) for n in names))
