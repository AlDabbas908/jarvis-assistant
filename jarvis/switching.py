"""The ways to ask for Jarvis, Friday, Ultron, Edith or the user's own character ("own"), beyond what friday.py and ultron.py list: "yeah, alright, go Ultron mode",
"tag Friday in", "I've had enough of Ultron", "switch back". cast.py asks here, and decides what comes of it.

A request is brought down to its bones first: chatter around it goes, and the names, however they were heard, become words
of their own (tt: the one it may be for, oo: any other of them). What is left has to be one of the shapes below from its
first word to its last, so talk about them ("Ultron is my favourite film") is nobody's cue.
"""
from __future__ import annotations

import re
from functools import cache

from . import edith as edith_, friday, ultron

WHO = ("jarvis", "friday", "ultron", "edith")
SOMEBODY = ("own", "edith")  # whose name is likely that of somebody they know as well
MAX_WORDS = 16

# ---------- the names, as they are heard ----------
_STRICT = {
    "ultron": rf"(?:the )?{ultron.NAME}(?:'s|s)?",
    "friday": r"friday(?:'s)?|fri day|fry ?day",
    "edith": edith_.NAME + r"(?:'s|s)?",
    "jarvis": r"(?:jar?vis|jervis|jarv[aeiu]s|jovis|javi|jervy|charvis|garvis)(?:'s)?|(?:the|my) butler",
}
# Words of their own, so only where everything else says it is a name: "go outrun mode", "switch to Voltron".
_LOOSE = {
    "ultron": r"ultra on|ultr[aeiou]m|h?ultr[aeiou]ne?|[vb]oltron|electron|eltron|out ?run|al(?:l|t)?[ -]?(?:tron|run|turn)|(?:old|ol'?|ul|stole) ?tron|"
              r"(?:the )?evil(?: (?:one|guy|robot|jarvis|you))?|(?:the )?(?:bad guy|villain)",
    "friday": r"fridays|frida|fridae|fr[ie]+dy|(?:the )?(?:girl|lady|woman|female)(?: one)?",
    "jarvis": r"travis|davis|service|jarvie|darvish|harvis|marvis|sarvis|(?:the )?(?:normal|real|old|original|usual|regular|first|proper) (?:one|guy|you|assistant|version)",
}
_ANY = {who: re.compile(rf"(?<![\w'])(?:{names})(?![\w'])") for who, names in _STRICT.items()}
_NEAR = {who: re.compile(rf"(?<![\w'<])(?:{names})(?![\w'])") for who, names in _LOOSE.items()}
_VOICE = r"(?:voice|personality|persona|character|version|assistant|accent|attitude|side)"

# ---------- what is said around it ----------
_CHAT = (r"(?:hey|yo|ayo|hi|ya|yalla|habibi|you'll|i'll|go(?= (?:switch|swap|change|get|bring|wake|and))|yeah|yea|yep|yes|yup|ya|okay|ok|kay|alright|all right|aight|right|so|well|now|then|and|but|oh|ah|ha|hah|haha|huh|hm+|um+|uh+|erm|like|look|listen|dude|bro|bruh|man|mate|buddy|"
         r"please|pls|actually|just|quickly|quick|real quick|really|honestly|you know what|know what|screw it|forget it|never mind|nevermind|anyway|anyways|enough|sir|no|nah|wait|hold on|come on|let's see|go on|go ahead and|"
         r"i think|i guess|maybe|can you|could you|can we|could we|can i|could i|would you|will you|won't you|why don't you|why don't we|how about you|i want you to|i need you to|i'd like you to|i would like you to|"
         r"do me a favou?r and|for once|time to|it's time to|it is time to|let's|lets|let us|we should|you should|you can|you may|would you mind|do you mind|if you can|if you could|let's just|go and|try and|try to)")
_AFTER = (r"(?:please|pls|now|right now|then|thanks|thank you|bro|bruh|man|dude|mate|buddy|sir|again|instead|today|tonight|already|quickly|quick|real quick|really quick|for me|for us|for now|for once|if you can|will you|would you|"
          r"can you|could you|okay|ok|yeah|alright|right|for a (?:bit|while|sec|second|minute|moment|little|change)|for fun|for the (?:day|night|rest of the day)|this time|from now on|this instant|at once|immediately|asap|"
          r"and stuff|or something|come on|let's go|i'm bored|i said|ha|haha|lol|huh|over here|over there|here|so)")
_FRONT = re.compile(rf"^{_CHAT} (?=\S)")
_BACK = re.compile(rf"(?<=\S) {_AFTER}$")

# ---------- the shapes: tt is the one asked for, oo another of them ----------
_T = rf"(?:the )?tt(?: {_VOICE})?(?: mode| mood| protocol)?"
_ME = r"(?:me|us|it|this|that|things|yourself|your self|you|over|back|the (?:mic|mike|controls?|wheel|floor|pc|computer|voices?|persona|personality|character|assistants?)|control|your (?:voice|personality|persona|character)|assistants?|voices?|characters?|modes?|oo|off|out|around)"
_SELF = r"(?:yourself|your self|you|the (?:mic|mike|controls?|wheel|floor|voices?|persona|personality|character|assistants?)|control|your (?:voice|personality|persona|character)|assistants?|voices?|characters?|oo)"
_TURN = r"(?:switch|swap|change|flip|shift|turn|transform|morph|convert|go|move|jump|hop|revert|return|transfer|toggle|evolve|shapeshift)"
_HAND = r"(?:hand|pass|give|put|connect|patch|leave|transfer|throw|kick)"
_FETCH = (r"(?:bring|call|get|summon|fetch|invoke|activate|awaken|resurrect|revive|release|unleash|free|wake|rouse|boot|power|fire|load|start|launch|enable|engage|initiate|deploy|trigger|unlock|restore|reactivate|"
          r"reinstate|recall|tag|sub|drag|pull|beam|let|put|turn|switch|bust|crank|spin|page|hit up|buzz)")
_WAY = r"(?:in|up|on|out|back|forth|over|online|loose|here|down)"
_BACK_IN = rf"(?:{_WAY}|to me|to us|to life|for me|for us|on the (?:line|mic|phone|job|case|screen|display)|in here|out here|in charge|in control|back on|up and running|out of (?:bed|there|his (?:box|cage)))"
_DO = (r"(?:take (?:over|control|charge|the (?:wheel|mic|floor|stage)|it from here|this one|my call)|have a (?:go|turn|try)|do (?:it|this|that|the talking|his thing|her thing)|handle (?:it|this|that|things)|answer(?: me)?|talk(?: to me)?|speak(?: to me)?|"
       r"run (?:things|the show|this)|drive|cook|step in|jump in|come (?:in|out|back|on|here|over|online|through|play)|play|loose|free|help(?: me| out)?|out to play)")
_WANT = r"(?:i want|i wanna|i'd like|i would like|i'd love|i need|i'd rather|i would rather|i'd prefer|i prefer|i feel like|i miss|we want|we need|gimme|give me|get me|let me|let's|lemme|can i|could i|may i|bring me|show me)"
_TALK = r"(?:talk|speak|chat|talking|speaking|chatting|have a (?:word|chat)|converse|deal)"
_AM = r"(?:you're|you are|be|become|act like|act as|pretend to be|pretend you're|pretend you are|play|behave like|sound like|talk like|speak like|speak as|talk as|answer as|answer like|impersonate|channel)"

# Nobody says these of a day.
CLEAR = [
    rf"{_TURN}(?: (?:{_ME}|to|from))*? (?:into|in to|over to|to|for|with) (?:being |be )?{_T}",
    rf"{_HAND} (?:(?:{_ME}) )*(?:over |back |through |on )*(?:to|with) {_T}",
    rf"(?:replace|swap|trade|exchange|switch|change|ditch|drop|sub|tag|kick|throw|toss)(?: out)? {_SELF}(?: out)? (?:with|for|by|to|into) {_T}",
    rf"(?:make|turn) {_SELF} (?:into |be |become |to )?{_T}",
    rf"{_FETCH} (?:me |us )?(?:{_WAY} )?{_T}(?: {_BACK_IN})*",
    rf"(?:let|have|make) {_T} {_DO}(?: (?:from here|for a bit))?",
    rf"{_WANT} (?:(?:to|for) )?{_TALK} (?:to|with|at) {_T}",
    rf"{_WANT} (?:to )?(?:hear|hear from|listen to|work with|use|try|have|see|be with|go with|get) {_T}(?: {_BACK_IN})*",
    rf"{_WANT} (?:have )?{_T}(?: {_BACK_IN})*(?: (?:to )?{_DO})?(?: instead of (?:you|oo|him|her))?",
    rf"(?:{_TALK}) (?:to|with|as|like|in) {_T}",
    rf"(?:use|try|put on|go with|do|give|choose|pick|select|open|open up|enter|begin|run|load|go|give it to|let's hear from|let's hear|say hi to|say hello to|ask for|connect|tag in|bring on|send in|send for|send over|cue|enter the|play with) {_T}(?: {_BACK_IN})?",
    rf"{_AM} {_T}",
    rf"(?:it's |it is |time for |now it's )*{_T}(?:'s)?(?: turn| time)(?: to (?:shine|talk|speak|play|answer))?",
    rf"(?:it's |it is )?(?:time for|over to|back to) {_T}",
    rf"{_T} (?:mode|mood)(?: on| activated?| activate| engaged?| engage| now)?",
    rf"{_T} (?:instead|rather|not you|not oo)(?: of (?:you|oo|him|her))?",
    rf"(?:not you|not oo|no oo) {_T}", r"the tt back",
    rf"(?:oo out tt in|out with oo (?:and )?in with tt|less oo more tt|bye oo (?:hi|hey|hello) tt|(?:shut up|go away|leave|move over|step aside|thanks|thank you|bye|sorry) oo (?:i want|get me|give me|bring|bring back|bring in|let) {_T}(?: {_BACK_IN}| {_DO})*)",
    rf"{_T} (?:wake up|waky waky|wakey wakey|rise(?: and shine)?|awake|awaken|arise|come (?:in|out|back|here|on out|online|to me|over|forth|on in|play|on)(?: here| to me)?|get (?:in|out|over|back|up)(?: in)?(?: here)?|"
    rf"take (?:over|control|charge|the (?:wheel|mic|floor|stage)|it from here|it away)|you're (?:up|on|in|needed|in charge)|your turn|it's your turn|step (?:in|up|forward)|jump in|show (?:yourself|up)|return|appear|"
    rf"i (?:summon|choose|need|want|miss) you(?: back)?|i call upon you|assemble|activate|go|online|power (?:up|on)|boot up|start up|on|in|are you (?:there|awake|up|around|home)|you there|you up|you awake|where are you)(?: {_BACK_IN})?",
    rf"(?:wake up|wakey wakey|come (?:in|out|back|here|on out|online|to me|over|forth|on in|on)(?: here| to me)?|get (?:in|out|over|back|up)(?: in)? here|take over|take it away|show yourself|rise|arise|your turn|you're up|return|appear|"
    rf"are you (?:there|awake|up|around)|you there|you up|you awake|where are you|where you at|i (?:summon|choose|need|miss) you) {_T}",
    rf"(?:is|where's|where is|where did|what happened to) {_T}(?: (?:there|around|awake|up|here|in|home|online|go|at))?",
    rf"(?:can|could|would|will|should|may) {_T} (?:please )?{_DO}(?: instead)?",
    rf"i (?:choose|pick|summon|call upon|call|call for|request|demand|invoke|vote(?: for)?) {_T}",
]
# These may be meant for the day where they are about Friday: "I want Friday". And some always are.
_OF_A_DAY = [re.compile(p) for p in (
    r"(?:switch|swap|flip|go|jump|hop|move|change|return|turn|shift|revert)(?: (?:back|over|off|around))* (?:to|for|into) (?:the )?tt",
    r"(?:i want|i wanna|i'd like|i would like|i'd love|i need|i'd rather|i would rather|i'd prefer|i prefer|we want|we need|gimme|give me|get me|bring me|i miss|let's|can i|could i)(?: (?:to )?(?:have|use|try|see|get|go with))? tt(?: (?:back|here|in|over|for me))?",
    r"(?:give|give me|back to|use|try|get|bring|call|call for|request|where's|where is|is|need|want|pick|choose|select|i pick|i choose|go with) tt(?: (?:here|there|around|up|over|back))?",
    r"come (?:back|here|over|in|on) tt|you're up tt|are you (?:there|around|awake|up) tt|get back here tt",
    r"tt (?:come (?:over|here)|it's your turn|on|you're (?:in|on))",
)]
_ALWAYS_THE_DAY = [re.compile(p) for p in (
    r"(?:switch|swap|flip|go|jump|move|change|shift|turn|hand|pass|give|put|leave|transfer|return|connect|throw|kick|convert)(?: (?:me|us|it|this|that|things|you|over|off|out|around|back))* (?:it|this|that|things|off|out|around)(?: (?:back|over))* (?:to|for|with|into) (?:the )?tt",
    r"(?:change|move|move over|move back|go|turn|shift|jump|return|convert|revert|leave|put|give) (?:to|for|with|into) (?:the )?tt",
    r"(?:switch|swap|change|trade|sub)(?: out)? (?:you) (?:with|for|by|to|into) tt",
    r"(?:start|launch|load|run|open|begin|enter|do|connect|play|free|pull|put on|say hi to|enable|page|call|show|recall|release|trigger|restore|unlock|let|put|sub|drag|turn|switch|go|send for|cue|ask for|tag|beam|deploy|wake|power|fire) (?:me |us )?(?:up |on |out |in |back |over |down )?tt(?: (?:in|up|on|out|over|back|here|down))*",
    r"(?:it's |it is |time for |now it's )*(?:tt time|over to tt|time for tt)", r"tt (?:in|go|rather|instead|not you|on|up)(?: of .*)?", r"(?:not you|not oo|no oo) tt",
    r"(?:is|where did|what happened to) tt(?: \w+)?", r"(?:can|could|would|will|should|may) tt (?:please )?(?:play|come through|help|work|do).*", r"(?:you're|you are|be|become|play|channel) tt", r"i (?:request|demand|vote(?: for)?|call|call for) tt",
    r"i miss tt", r"show me tt.*",
)]
# "Wake up Friday", "put Friday on": as clear as it gets, though it looks like one of those.
_HER_ALL_THE_SAME = [re.compile(p) for p in (
    r"(?:wake|boot|power|fire|start) up tt", r"(?:wake|boot|power) tt up", r"(?:put|get|bring|call|tag|sub|pull|drag) tt (?:back )?(?:in|on|on the .*|back|online|in here|back in|back on)", r"tag in tt", r"let tt .*", r"send in tt",
    r"(?:bring|call|get|tag|sub) (?:in|back|out|up) tt", r"(?:be|become|play) tt now",
)]
_THE_VOICE = re.compile(rf"\btt (?:{_VOICE}|mode|mood)\b")


@cache
def _clear():
    """Compiled only once someone has actually named a voice."""
    return tuple(map(re.compile, CLEAR))


# Whoever is there (cc) is to go, which brings Jarvis back.
_GO = (r"(?:go away|go home|go(?: back)? to (?:sleep|bed|hell|your (?:room|cage|box))|go back(?: to where you came from| to your cage| in your box)?|go(?: now)?|leave(?: us| me)?(?: alone| now)?|get (?:out|lost|off)(?: of (?:here|there|my (?:pc|computer|system)))?|begone|be gone|"
       r"beat it|scram|shoo|buzz off|piss off|(?:fuck|sod|bugger) off|step (?:aside|down|back|off|out)|move(?: over| aside)?|stand down|make way|back off|shut ?down|shut yourself down|power (?:down|off)|turn (?:yourself )?off|switch (?:yourself )?off|"
       r"deactivate|sleep|off|out|over|disappear|vanish|you can (?:go|leave|rest|stop|sleep)(?: now| home)?|you're (?:dismissed|done|finished|fired|off duty|annoying me|out)|your time is (?:up|over)|(?:your )?(?:time|shift|fun|game) is over|"
       r"take (?:a (?:break|rest|nap|hike|seat)|five|the day off|the rest of the day off)|that'?s (?:enough|all)(?: (?:of|from) you)?|i'm (?:done|finished|tired|bored) (?:with|of) you|i don't (?:want|need|like) you(?: any ?more)?|"
       r"give me (?:back )?(?:oo|him|her)(?: back)?|let (?:him|her|oo) (?:go|out|back|back in|take over|talk)|bring (?:him|her|oo) back)")
_AWAY = [re.compile(p) for p in (
    rf"(?:hey |ok |okay )?cc(?: mode)? {_GO}",
    r"(?:get|go) (?:rid of|away|lost|out of here|out|off|home) cc|(?:begone|be gone|scram|shoo|buzz off|leave|leave me alone|get out(?: of here)?|you can go|you're (?:fired|dismissed|done)|step aside|stand down|take a break|power down|shut ?down) cc",
    r"(?:get rid of|send|kick|throw|toss|boot|put|take|turn|switch|shut|drive|chase|lock|banish|dismiss|remove|delete|disable|deactivate|kill|destroy|defeat|beat|end|exit|quit|leave|close|fire|ditch|drop|lose|cancel|uninstall|exorcise|unplug|bench|retire|evict|expel) "
    r"(?:out |off |away |down |back |up )?(?:being |using |talking to |with )?cc(?: mode)?(?: (?:out|off|away|down|back|home|up|to (?:bed|sleep|hell|his (?:room|cage)|her room)|(?:back )?in (?:his|a|the) (?:cage|box)|out of (?:here|there|my (?:pc|computer|system))|go))?",
    r"(?:no more|enough|enough of|enough with|and done with|that's enough|that's enough of|that is enough of|i've had enough of|had enough of|i'm done with|i am done with|done with|i'm finished with|i'm tired of|i'm sick of|i'm bored of|i'm bored with|i'm over|sick of|tired of|bored of|"
    r"i don't want|i don't need|i don't like|i don't want to (?:talk|speak) to|don't want|i hate|i can't stand|stop being|quit being|don't be|you're not) (?:using |being |talking to )?cc(?: mode)?(?: (?:any ?more|either|no more))?",
    r"stop (?:the )?cc mode", r"cc(?: mode)? (?:off|over|deactivated?|disengage|disabled?|out)",
)]
# With nobody named: only while someone else is there.
_BACK_AGAIN = [re.compile(p) for p in (
    r"(?:switch|swap|change|flip|shift|revert|turn yourself)(?: (?:it|this|yourself|me|over|the voice|voices|assistants?))* back(?: (?:over|round|around))?", r"undo (?:the|that) (?:switch|swap|change)",
    r"(?:go|switch|change|turn|swap|revert|return|get)(?: yourself)?(?: back)? to (?:(?:being )?(?:normal|yourself|your ?self)|normal mode|default|how (?:you|it|things) (?:were|was)(?: before)?|who you were(?: before)?|"
    r"(?:the|your|my) (?:old|original|normal|usual|default|regular|first|real|other|previous) (?:voice|assistant|self|one|guy|mode|you|personality))",
    r"(?:be|act) (?:normal|yourself)", r"(?:back to )?(?:normal|default) (?:mode|voice)", r"back to normal", r"(?:(?:use|talk in|speak in|give me|i want|bring back|put back) )?(?:back )?(?:the|your) (?:old|original|normal|usual|default|regular|real) (?:voice|self|assistant|personality)(?: back)?",
)]
WHICH = re.compile(r"(?:switch|swap|change)(?: (?:the|your|to|another|a different|other|between|between the|to another|to a different|to the other))* (?:assistants?|persona|personas|personality|personalities|characters?)|"
                   r"(?:i want|give me|get me|i'd like|switch to|change to|let me talk to|bring in) (?:someone|somebody|anyone) else|(?:switch|change|swap) (?:to )?(?:who's|who is) (?:here|talking|in charge)|"
                   r"who else is (?:there|here|in there|around)|who else can i (?:talk|speak) to|(?:what|which) (?:other )?(?:assistants|characters|personalities) (?:are there|do (?:i|you|we) have|can i (?:talk to|use|have|pick from))")


def plain(text: str) -> str:
    text = re.sub(r"[^\w\s']", " ", text.lower().replace("\u2019", "'"))
    text = re.sub(r"^p ultron", "hey ultron", " ".join(text.split()))
    return re.sub(r"^(?:hay|pay) (?=ultron)", "hey ", text).replace("takeover", "take over")


def goes_back(t: str) -> bool:
    """"Switch back", "back to normal", with nobody named. t: from plain()."""
    return any(p.fullmatch(b) for b in bones(t) for p in _BACK_AGAIN)


def bones(t: str, ever: bool = False) -> list[str]:
    """`t` as it is, and with the chatter taken off its front and its end, a word or two at a time. ever: "from now on" isn't chatter."""
    out, last = [t], None
    while t != last:
        last = t
        t = _FRONT.sub("", t)
        out.append(t)
    front = list(dict.fromkeys(out))
    for t in front:
        last = None
        while t != last:
            last = t
            t = _BACK.sub("", t) if not (ever and t.endswith(" from now on")) else t
            out.append(t)
    return list(dict.fromkeys(out))


class Names:
    def __init__(self, own: str = "Jarvis"):
        """own: what Jarvis is called in the config."""
        self.who, self.everyday = WHO, False
        self.strict, self.near = dict(_ANY), dict(_NEAR)
        if own.lower() != "jarvis":
            self.strict["jarvis"] = re.compile(rf"\b(?:{re.escape(own.lower())}(?:'s)?|(?:the|my) butler)\b")
            self.near["jarvis"] = re.compile(_LOOSE["jarvis"].split("|", 7)[-1])

    def know(self, pattern: str, everyday: bool = False, edith: bool = True):
        """The name of the one the user made up, as a pattern in small letters, or "" for none. everyday: it is a word as well.
        edith: whether that name is Edith's."""
        self.strict = {who: p for who, p in {**self.strict, "edith": _ANY["edith"]}.items() if who != "own" and (edith or who != "edith")}
        there = tuple(who for who in WHO if edith or who != "edith")
        self.who, self.everyday = (*there, "own") if pattern else there, everyday
        if pattern:
            self.strict = {"own": re.compile(rf"(?<![\w'<])(?:{pattern})(?:'s)?(?![\w'>])"), **self.strict}

    def put(self, t: str, near: bool) -> str:
        """The names in `t` each written one way. near: words that only sound like one as well."""
        for who, names in self.strict.items():
            t = names.sub(f"<{who}>", t)
        if near:
            for who, names in self.near.items():
                t = names.sub(f"<{who}>", t)
        return t


def _as(t: str, who: str, me: str) -> str:
    return re.sub(r"<(\w+)>", lambda m: me if m[1] == who else "oo", t)


def _addressed(t: str) -> list[str]:
    """Without whoever is being spoken to at its start or end: "Ultron, switch to Friday"."""
    out = [t]
    if t.count("oo"):
        out += [re.sub(r"^(?:(?:hey|hi|yo|ok|okay|thanks|thank you|sorry|listen) )?oo (?=.*\btt\b)", "", t), re.sub(r"(?<=tt) oo$", "", t), re.sub(r"(?<=\w) oo$", "", t)]
    return list(dict.fromkeys(out))


def asked_for(text: str, names: Names, here: str) -> tuple[str, bool] | None:
    """Who `text` asks for, and whether that is beyond doubt (False: "Friday" could be the day). here: who has the voice."""
    got = _asked(text, names, here)
    if got:
        return got[:2]
    parts = [p for p in re.split(r"[.,!?;:]+", text) if plain(p)]
    if not 1 < len(parts) <= 5:
        return None
    if any(_ONLY_A_NAME.fullmatch(names.put(plain(a), False)) and _LEAVE.fullmatch(plain(b)) for a, b in zip(parts, parts[1:])):
        return None  # "Ultron, go away": not to bring him
    found = None
    for part in parts:  # "That's enough, Ultron. Give me Jarvis back."
        got = _asked(part, names, here)
        if got and _YES.match(plain(text)) and _ONLY_A_NAME.fullmatch(names.put(plain(part), False)):
            return None  # "No thanks, Ultron"
        if got and got[1]:
            found = got if not found or found[2] else found if got[2] else got
        elif not _says_nothing(part, names, here):
            return None
    return found[:2] if found else None


def _says_nothing(part: str, names: Names, here: str) -> bool:
    """"Okay", "bro", "I'm bored", or only the name of whoever is there."""
    t = names.put(plain(part), False)
    t = re.sub(rf"<{here}>|<jarvis>", "", t).strip()
    return not t or bool(re.fullmatch(rf"(?:(?:{_CHAT}|{_AFTER}|hey|hi|hello|yo|thanks|thank you|sorry|bye|that's enough|stop|shut up|be quiet|go away|leave|i'm (?:bored|done|tired)|you're (?:boring|annoying|fired))(?: |$))+", t))


_THEN = re.compile(r"\s*(?:[.,!?;:]+\s*(?:and\s+)?(?:then\s+)?|\s+and\s+(?:then\s+)?|\s+then\s+)", re.I)

_LEAVE = re.compile(r"(?:please )?(?:go away|leave|stop|shut up|be quiet|bye|goodbye|that's enough)(?: .*)?")
_ONLY_A_NAME = re.compile(rf"(?:{_CHAT} |hey |hi )*<\w+>")  # "Ultron, leave": friday.py and ultron.py know what to make of those


def with_a_job(text: str, names: Names, here: str) -> tuple[str, str] | None:
    """ "Wake up Ultron and open Spotify", "ask Ultron to tell me a joke": who comes, and what is left for them to do."""
    m = re.match(r"^\W*(?:(?:hey|yo|ok|okay|alright|so|please|can you|could you|jarvis)\W+)*(?:(?P<verb>ask|get|tell|have|let) (?P<who>[\w']+) (?P<rest>.+))$", text, re.I | re.S)
    if m:
        who = next((w for w, p in names.strict.items() if p.fullmatch(plain(m["who"]))), None)
        rest, to = re.subn(r"^to\s+", "", m["rest"], flags=re.I)
        verb = m["verb"].lower()
        if who and who != here and (to or verb == "ask" and re.match(r"(?:what|who|when|where|why|how|if|whether|for|about)\b", rest, re.I) or verb in ("have", "let") and who == "ultron") and len(rest.split()) > 1:
            return (who, rest) if not _asked(text, names, here) else None
    for m in _THEN.finditer(text):
        head, rest = text[:m.start()], text[m.end():].strip()
        if len(re.findall(r"\w+", rest)) < 2 or _says_nothing(rest, names, here) or _ONLY_A_NAME.fullmatch(names.put(plain(head), False)):
            continue
        got = _asked(head, names, here)
        if got and got[1] and not got[2] and got[0] != here:
            return None if got[0] == "friday" and re.match(r"(?:the|a|an|at|not|or|on|in|this|next)\b", rest, re.I) else (got[0], rest)
    return None


def _asked(text: str, names: Names, here: str) -> tuple[str, bool, bool] | None:
    """As asked_for(), for all of `text`, and whether nobody was asked for but someone sent away."""
    t = plain(friday.spelt(text))
    if not t or len(t.split()) > MAX_WORDS:
        return None
    for near in (False, True):
        named = re.sub(r"^((?:\w+ )?)you(?:r|'re)? (?=<ultron> )", r"\1", names.put(t, near))  # "Yo Ultron"
        if near and named == names.put(t, False):
            break
        for who in names.who:
            if f"<{who}>" not in named:
                continue
            for b in bones(_as(named, who, "tt")):
                for s in _addressed(b):
                    got = _matches(s, who, near, here, bool(_YES.match(t)), who == "own" and names.everyday)
                    if got is not None:
                        return who, got, False
        if here != "jarvis" and f"<{here}>" in named:
            for b in bones(_as(named, here, "cc")):
                if any(p.fullmatch(b) for p in _AWAY) and not (here == "friday" and _DAY_OFF.fullmatch(b)):
                    return "jarvis", here != "friday" or not _MAYBE_DAY_OFF.fullmatch(b), True
    if here != "jarvis":
        for b in bones(re.sub(r"^(?:(?:hey|hi|yo|ok|okay) )?oo |(?<=\w) oo$", "", _as(names.put(t, False), "", ""))):
            if any(p.fullmatch(b) for p in _BACK_AGAIN):
                return "jarvis", True, False
    return None


# "Cancel Friday" is about what is on that day.
_DAY_OFF = re.compile(r"(?:cancel|drop|end|close|leave|delete|remove|lose|take|put|stop|beat|send|clear|kill|turn|switch|quit|exit|shut|lock) (?:out |off |away |down |back |up )?cc(?: (?:out|off|away|down|back|up))?|cc (?:off|out|over|go|stop|move|sleep|go (?:back )?to (?:sleep|bed)|(?:shut|power|turn|switch).*)|(?:done|i'm done|i'm finished|i'm over) (?:with )?cc|(?:enough|you're not|don't be) cc")
_MAYBE_DAY_OFF = re.compile(r"(?:no more|i don't want|i don't need|i don't like|i hate|don't want|i'm (?:tired|sick) of|i can't stand|get rid of) cc(?: any ?more)?")
_YES = re.compile(r"(?:yes|yeah|yep|no|nah|ok|okay|sure|please|thanks|thank)\b")  # "Yes, Ultron" answers something
# With Jarvis's name these only call him, which whoever is there answers to.
_ONLY_CALLS = re.compile(r"(?:tt (?:are you (?:there|awake|up|around|home)|you there|you up|you awake|on|go|in|get up|get in|step in|help|i need you|i want you)|(?:are you (?:there|awake|up|around)|you there|you up|i need you) tt|(?:is|go|do|run|open|try|play|enter|load|begin) tt(?: \w+)?|you're tt|you are tt)")


_NOT_FOR_IT = re.compile(r"(?:play|open|open up|run|launch|start|load|show me|call|call for|page|hit up|buzz|see|i want to see|let me see|is|where is|where's|what is|what's|what happened to|enter|do|pick|choose|select|connect|cue|enable|show)(?: up)? tt|(?:the )?tt (?:on|in|go|time)$|"
                         r"(?:i miss|i wanna see|i need to see|say hi to|say hello to|ask for|request|let's hear) tt|(?:can|could|would|will|should|may) tt|(?:over|back) to tt$|where did")

_HANDED_THINGS = re.compile(r"(?:give|pass|hand|leave|take|connect|throw|transfer) (?:it|this|that|these|those|things|back|(?:it|this|that) back) (?:back )?to tt")  # "give this to Edith"


def _matches(s: str, who: str, near: bool, here: str, yes: bool = False, everyday: bool = False) -> bool | None:
    """Whether `s` asks for tt: True for certain, False if it is the day unless nothing else was talked about, None if not."""
    if s.count("tt") != 1:
        return None
    if s == "tt" and who == "ultron" and not near and here != who and not yes:
        return True  # "Hah, Ultron": nothing else is called that
    if s == "tt" and who in SOMEBODY:
        return None if yes or everyday or here == who else who == "own"
    if not any(p.fullmatch(s) for p in _clear()):
        return None
    if who == "jarvis" and (_ONLY_CALLS.fullmatch(s) or here == "jarvis" and not re.match(r"(?:switch|swap|change|bring|go back|hand|turn|get|give me|i want)\b.*\b(?:back|to|into)\b", s)):
        return None
    if near and not (who == "jarvis" and s.endswith("tt back")) and re.match(r"(?:is|go tt$|where|what|play|open|run|do|pick|choose|select|try|use|give|load|say|show me|get me|i need|i want|i'd like|start|launch|call|talk|speak|let me|can i|tell)(?:\b|$)", s) and not _THE_VOICE.search(s):
        return None  # "play ultra", "open the service": the word itself will do there
    if who == "ultron" and re.match(r"(?:play|show me|what happened|where did|see|i want to see|is)\b", s) and not _THE_VOICE.search(s) and "with" not in s:
        return None  # there is a film
    if who in SOMEBODY and not _THE_VOICE.search(s):  # it is likely somebody's name, a song or a film too, and maybe a word
        if _NOT_FOR_IT.match(s) or everyday and not any(p.fullmatch(s) for p in _HER_ALL_THE_SAME) and any(p.fullmatch(s) for p in _ALWAYS_THE_DAY):
            return None
        if who == "edith" and _HANDED_THINGS.fullmatch(s):
            return None
        return True
    if who != "friday" or _THE_VOICE.search(s) or any(p.fullmatch(s) for p in _HER_ALL_THE_SAME):
        return True
    if any(p.fullmatch(s) for p in _ALWAYS_THE_DAY):
        return None
    return not any(p.fullmatch(s) for p in _OF_A_DAY)
