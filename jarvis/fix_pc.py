"""Fixing the computer with the user: "my printer won't work", "nobody can hear me", "Spotify is frozen", "fix my PC".

He looks (repairs.py), says the likeliest cause and offers the one thing that would put it right, or says what the user has to do by hand. Then
he asks whether it works now, and "no" takes him to the next cause. Nothing is changed without a yes to that very thing, and Windows itself still
asks for permission where it wants an administrator.

When every cause he knows is used up he offers to think harder: one question to a model, which hears the user's own words and in general ones what
was found and tried, with no names or numbers from this computer. It can only give advice to be said aloud. What can be done is in repairs.py's
list, and a model never picks from it.
"""
from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass, field

from .actions.pc import ActionError
from .actions.yes_no import confirm_reply
from .mac import IS_MAC
from .personality import normalize
from .repairs import AREAS, FINDINGS, FIXES, Finding, area_of, plainly

KEY = "putting this computer right"
LASTS = 1800          # seconds that saying the same thing again goes on from where they were
MOST_STEPS = 4
WORKS, DONE, WHICH = "Does it work now?", "Tell me when you've done that.", "What isn't working?"
_HAND = {"open_settings", "restart_desktop"}  # besides the ones Windows asks about: these are for someone who is at the computer
_LIGHT = {"unmute", "turn_up", "move_sound", "unmute_mic", "bluetooth_on", "wifi_on", "extend_screens", "open_app", "open_settings"}  # undone in a moment, so "you do it" will do for a yes

_FIXED = re.compile(r"(?:(?:yes|yeah|yep|ok|okay|great|nice|perfect|oh) )*(?:(?:it|that|this|everything)(?:'s| is| has)? )?(?:all )?(?:works?|working|worked|fixed(?: it)?|did it|did the trick|sorted(?: it)?|solved(?: it)?|(?<=s )(?:back|good|fine)|(?<=\bit )(?:prints|printed)|(?<=s )printing)(?: (?:now|again|fine|perfectly|great|good))*(?: (?:thanks|thank you|jarvis|sir))*")
_STILL = re.compile(r"(?:(?:no|nope|nah|sorry|and|but|well) )*(?:(?:it|that|this|they|i|nobody|he|she|we)(?:'s| is| has| are|'m)? )?(?:(?:still|just) )*(?:not(?: (?:working|fixed|really|yet|any better))?|(?<=still )(?:frozen|stuck|offline|crackling|cutting out|nothing|no)(?: [\w']+){0,3}|(?:not|can't|cannot) (?:[\w']+ ){0,2}[\w']+|nothing(?: (?:happened|changed))?|no(?: (?:good|luck|change|difference))?|broken|the same|(?:isn't|doesn't|won't|didn't|don't|does not|did not|hasn't)(?: \w+){0,3})(?: (?:still|either|again|sorry|sir|jarvis))*")
_NEXT = re.compile(r"(?:(?:ok|okay|so|and|well|no|nope) )*(?:what (?:else|now|next)(?: (?:can|could|should) (?:we|you|i) (?:try|do))?|what else is there|(?:is there |try |let's try )?(?:something|anything) else(?: (?:we|you|i) (?:can|could) try)?|(?:the )?next(?: one| thing)?|(?:try )?another (?:one|way|thing)|keep going|go on|and now)")
_DID = re.compile(r"(?:(?:ok|okay|right|yes|yeah|alright|so) )*(?:(?:i've|i have|i|that's|it's|all) (?:just )?(?:done|did|tried)(?: (?:it|that|all that|so))?|done(?: (?:it|that))?|i did|did (?:it|that))(?: (?:now|sir|jarvis))*")
_STOP = re.compile(r"(?:(?:no|ok|okay) )*(?:never ?mind|forget (?:about )?it|leave it(?: alone)?|stop|don't worry(?: about (?:it|that))?|(?:it |that )?(?:doesn't|does not) matter|(?:that |it )?won't be necessary|(?:there's )?no need|that's (?:all|enough)|i'll (?:do|fix|sort) it (?:myself|later))")
# What advice may not hold, whoever thought of it: it is for someone who may do just as they are told.
_NOT_ADVICE = re.compile(r"https?:|www\.|\b(?:command prompt|cmd|powershell|terminal|regedit|registry|script|sudo|bios|uefi|format(?:ting)?|factory reset|reset (?:this|the|your) (?:pc|computer|mac)|reinstall(?:ing)? windows|antivirus|anti-virus|defender|firewall|uac|"
                         r"download(?:s|ing)?|delet(?:e|es|ing)|erase|password|remote|call (?:the|this) number|open (?:up )?the (?:case|computer|pc))\b", re.I)

SCHEMA = {"type": "object", "additionalProperties": False, "required": ["cause", "steps"],
          "properties": {"cause": {"type": "string"}, "steps": {"type": "array", "items": {"type": "string"}}}}


def prompt(area: str, heard: str, found: list[str], tried: list[str], mac: bool = IS_MAC) -> str:
    return (f"Something on a person's {'Mac' if mac else 'Windows PC'} doesn't work: {AREAS[area]}. They said, by voice, so a word may be misheard: {json.dumps(heard)}\n"
            f"What was seen on the computer: {' '.join(found) or 'nothing wrong.'}\n"
            f"What has been tried already, without success: {'; '.join(tried) or 'nothing'}.\n\n"
            "They aren't technical and are listening, not reading. Give the likeliest cause that is left, in one short sentence, and up to "
            f"{MOST_STEPS} things for them to try by hand, likeliest first, each one or two short sentences to be said aloud, with nothing that has been tried already.\n"
            "Only harmless things that are easy to go back on: cables, switches, batteries, an app's own settings, the computer's settings, a restart. Never a command, the registry, the start-up settings, "
            "anything downloaded, anything deleted or reset, and never switching off security. If it is most likely broken and needs a repair, say so as the last step. Plain sentences, no markdown.")


@dataclass
class Case:
    area: str
    what: str
    heard: str
    at: float
    tried: set = field(default_factory=set)     # (cause, what it is about, fix) that has been offered or said
    seen: dict = field(default_factory=dict)    # every cause found so far, in general words
    fixed: list = field(default_factory=list)   # what was done, in general words
    steps: list | None = None                   # what a model thought of, still to be said
    offer: tuple = ()                           # the one that waits for a yes
    waits: str = ""                             # "works", "done" or "which": what the last thing he said asks


def _key(f: Finding, fix: str) -> tuple:
    return f.id, str(f.on.get("printer") or f.on.get("device") or f.on.get("to") or f.on.get("index") or ""), fix


class PcFixer:
    def __init__(self, brain, repairs, ask=None, now=time.time):
        self.brain, self.repairs, self.think, self.now = brain, repairs, ask, now
        self.case: Case | None = None
        self.said = ""  # how his last words on it ended
        self.user = brain.cfg.raw.get("user_name", "sir")

    # ---------- what is said ----------
    def handle(self, text: str) -> str | None:
        """What he says to it, or None if it isn't about this."""
        b = self.brain
        if b.on_schedule or b.quizzing() or b.noting() or b.pipelines and (b.pipelines.match(text) or b.pipelines.teaching(text)):
            return None
        said = self._answer(text) if self._asked() else None
        if said is not None:
            b.actions.trace = []
            return said
        about = self.about(text)
        if about is None:
            return None
        b.actions.moved_on()
        b.actions.trace, b.actions.heard = [], text
        return self.start(*about, text)

    def about(self, text: str) -> tuple[str, str] | None:
        return area_of(text, self._an_app)

    def _an_app(self, name: str) -> bool:
        pc = self.brain.actions.pc
        try:
            found = pc.resolve(name)
            return bool(found and found[0] in ("app", "builtin"))
        except Exception as e:  # the list of apps can't be read
            print(f"[fix_pc] {name}: {e.__class__.__name__}: {e}")
            return False

    def _asked(self) -> bool:
        """Whether the last thing said was his own, about this."""
        return bool(self.case and self.said and self.brain.history and self.now() - self.case.at < LASTS and self.brain.history.last().endswith(self.said))

    def _answer(self, text: str) -> str | None:
        """What to say to a reply. Offers of his own are answered in the runner; here come the other questions, and "what else?"."""
        t, waits, hands = plainly(normalize(text)), self.case.waits, self.brain.actions
        raw = " ".join(re.sub(r"[^\w' ]+", " ", normalize(text)).split())
        offered = hands.awaiting() and hands.pending.about == KEY
        if hands.awaiting() and not offered:
            return None
        if waits == "which":
            if re.fullmatch(r"(?:it's |it is |everything's |everything is |just )?(?:\w+ )?(?:slow|laggy|lagging)", raw):
                self.case = None
                return hands._pc_health(_action("pc_health", "slow"))[1]
            about = self.about(text) or self.about(f"fix {t}")
            return self.start(*about, text) if about and about[0] else None
        if _NEXT.fullmatch(raw) or offered and _STILL.fullmatch(raw) and len(raw.split()) > 2 and not _STOP.fullmatch(raw):  # "it still doesn't work", not a plain no
            if offered:
                self.case.tried.add(self.case.offer)
                hands.moved_on()
            return self._next()
        if offered:
            return None
        if _STOP.fullmatch(raw):
            return self._over(f"All right, {self.user}. Say so if you want to go on with it.")
        if waits == "done" and (_DID.fullmatch(raw) or confirm_reply(text) == "yes" and not _FIXED.fullmatch(raw)):
            return self._next(done=True)
        if _FIXED.fullmatch(raw) or waits == "works" and confirm_reply(text) == "yes":
            return self._over(f"Good. That's sorted, {self.user}.")
        if _STILL.fullmatch(raw) or waits == "done" and re.fullmatch(r"i (?:don't have|haven't got|can't|cannot)\b.*", raw) or confirm_reply(text) == "no":
            return self._next()
        return None

    # ---------- going through it ----------
    def start(self, area: str, what: str = "", heard: str = "") -> str:
        if area not in AREAS:
            self.case = Case("", "", heard, self.now())
            return self._say(f"Gladly, {self.user}. It could be the printer, the sound, the internet, or an app that's stuck. {WHICH}", "which", WHICH)
        c = self.case
        if not (c and (c.area, c.what) == (area, what) and self.now() - c.at < LASTS):
            self.case = Case(area, what, heard, self.now())
        elif not self._asked():  # they were on to something else since: what they were told to do may not have been done
            c.tried = {t for t in c.tried if t[2]}
        return self._next()

    def _say(self, words: str, waits: str, ends: str) -> str:
        self.case.waits, self.case.at, self.said = waits, self.now(), ends
        return words

    def _over(self, words: str) -> str:
        self.case, self.said = None, ""
        return words

    def _next(self, lead: str = "", done: bool = False) -> str:
        """The next cause that hasn't been gone into. done: they say they did what he asked."""
        c = self.case
        found = self.repairs.look(c.area, c.what)
        for f in found:
            c.seen.setdefault(f.id, FINDINGS[f.id].says)
        if done and any(f.sure and _key(f, "") in c.tried for f in found):
            lead = f"{lead} From here it still looks the same.".strip()
        elif done and not any(f.sure for f in found):
            lead = f"{lead} Nothing looks wrong from here now.".strip()
            return self._say(f"{lead} {WORKS}", "works", WORKS)
        for f in found:
            for fix in f.fixes:
                if _key(f, fix) not in c.tried:
                    return self._offer(f, fix, lead)
            if not f.fixes and _key(f, "") not in c.tried:
                c.tried.add(_key(f, ""))
                ends = DONE if f.sure else "Tell me if that does it."
                return self._say(" ".join(x for x in (lead, f.words, f.you, ends) if x), "done", ends)
        return self._harder(lead)

    def _offer(self, f: Finding, fix: str, lead: str) -> str:
        b, hands, it = self.brain, self.brain.actions, FIXES[fix]
        there = f"Someone has to be at the computer for what I'd do about it, so tell me again when you're there, {self.user}."
        by_hand = it.admin or fix in _HAND
        if b.away_speaker and by_hand:
            return self._over(" ".join(x for x in (lead, f.words, there) if x))
        key = self.case.offer = _key(f, fix)
        question = self.repairs.question(f, fix)
        words = " ".join(x for x in (lead, f.words, question) if x)
        case = self.case

        def run():
            if b.away_speaker and by_hand:  # asked at the computer, and answered from the phone
                return self._over(there)
            self.case = case
            case.tried.add(key)
            if fix == "move_sound":
                case.tried.add((f.id, str(f.on["was"]), fix))  # it didn't work there, so no going back to it
            return self._do(f, fix)

        def refused():
            self.case = case
            case.tried.add(key)
            return self._say("All right, I've left it. Ask me what else we can try, if you like.", "", "Ask me what else we can try, if you like.")
        hands._ask(words, run, about=KEY, themselves=True, lightly="any" if fix in _LIGHT else "")
        hands.pending.refused = refused
        return self._say(words, "", question)

    def _do(self, f: Finding, fix: str) -> str:
        came = self.repairs.run(f, fix)
        self.repairs.note(self.brain.deeds, came)
        if came.did:
            self.case.fixed.append(FIXES[fix].does)
        if came.result == "worked":
            if fix == "open_settings":
                return self._say(f"{came.words} {DONE}", "done", DONE)
            return self._say(f"{came.words} {WORKS}", "works", WORKS)
        if came.going:
            ends = "Give it a minute, then tell me whether it works."
            return self._say(f"{came.words} {ends}", "works", ends)
        if came.changed:
            self.case.tried.discard(_key(f, fix))
        return self._next(came.words)

    # ---------- when nothing is left to try ----------
    def _harder(self, lead: str) -> str:
        c, hands = self.case, self.brain.actions
        if c.steps is None and self.think:
            question = "Shall I think harder about it?"
            words = f"{lead} That's everything I know to check for {AREAS[c.area]}. {question}".strip()

            def run():
                self.case = c
                return self._thought()
            hands._ask(words, run, about=KEY)
            return self._say(words, "", question)
        if c.steps:
            ends = "Tell me if that does it."
            return self._say(" ".join(x for x in (lead, c.steps.pop(0), ends) if x), "done", ends)
        return self._over(f"{lead} I'm out of ideas for {AREAS[c.area]}, {self.user}. A restart of the computer is worth a try, and after that someone should look at it.".strip())

    def _thought(self) -> str:
        c = self.case
        c.steps = []
        try:
            got = json.loads(self.think(prompt(c.area, c.heard, list(c.seen.values()), c.fixed), SCHEMA))
            cause, steps = _aloud(got["cause"]), [_aloud(s) for s in got["steps"]]
        except Exception as e:  # no plan left, no connection (it may be the internet that is wrong), or an answer that isn't one
            print(f"[fix_pc] thinking: {e.__class__.__name__}: {e}")
            return self._over(f"I couldn't get any further with it just now, {self.user}. A restart of the computer is worth a try.")
        c.steps = [s for s in steps if s and not _NOT_ADVICE.search(s)][:MOST_STEPS]
        return self._harder(f"My best guess: {cause}" if c.steps and cause and not _NOT_ADVICE.search(cause) else "")

    # ---------- when a model plans it ----------
    def act(self, area: str, what: str, alone: bool, heard: str = "") -> tuple[str, str]:
        area = area.strip().lower()
        if area not in AREAS and area:
            raise ActionError("That isn't something I know how to put right on this computer.")
        if area == "app" and not self._an_app(what):
            raise ActionError(f"I can't find an app called {what or 'that'} on this computer.")
        if not alone:  # an offer mustn't hold up other steps, or push a question aside
            found = self.repairs.look(area, what) if area else []
            # What is found here may go to a model that plans the rest, so nothing on this computer is named.
            return "data", f"{FINDINGS[found[0].id].says} Ask me about {AREAS[area]} by itself, and we'll put it right." if found else "Ask me about what isn't working by itself, and I'll look into it."
        said = self.start(area, what if area in ("app", "printer") else "", heard)
        hands = self.brain.actions
        return ("ask" if hands.awaiting() and hands.pending.about == KEY else "data"), said


def _action(tool: str, target: str):
    from .actions.runner import Action

    return Action(tool, target)


def _aloud(text) -> str:
    t = re.sub(r"\s+", " ", re.sub(r"[*_`#<>|\[\]]", "", str(text or ""))).strip()[:300]
    return t if not t or t[-1] in ".!?" else t + "."


def make_pc_fixer(cfg, brain) -> PcFixer | None:
    """None when it is switched off (`fix_pc:` in config.yaml) or there is no computer to work on."""
    repairs = getattr(brain.actions, "repairs", None)
    if repairs is None:
        return None
    c = cfg.raw.get("fix_pc") or {}
    section = {"model": "gpt-6.2-sol", "effort": "low", "claude": {"model": "opus", "effort": "low"}, "prefer": "claude", **c}
    ask = None
    if getattr(brain, "services", None):
        fn = brain.services.ask_fn(section, "fix_pc")

        def ask(prompt_: str, schema: dict) -> str:
            return fn(prompt_, model=str(section["model"]), effort=str(section["effort"]), sandbox="read-only", output_schema=schema, no_tools=True)
    return PcFixer(brain, repairs, ask)
