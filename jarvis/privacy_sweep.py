"""“Do a privacy sweep”, “which apps can use my camera?”, “stop Zoom using my microphone”, “let Zoom use it again”.

The switches are the system's own (privacy_switches.py for Windows, mac/privacy.py for a Mac), read afresh each time. Nothing is kept and no
model is asked. What he turns off he can turn on again: “undo that”.

He hears through the microphone himself, and on Windows by the very switch that Discord and every other desktop program go by. So nothing he
is asked in the ordinary way turns that one off: not a list, not “for everything”, and not a yes. He says what would happen, and only
“turn it off for you too”, said straight after, does it.
"""
from __future__ import annotations

import difflib
import re
from dataclasses import dataclass
from datetime import datetime, timedelta

from .actions.apps import APP_ALIASES
from .actions.pc import ActionError
from .actions.runner import plain
from .actions.yes_no import confirm_reply
from .privacy_switches import ALL, DESKTOP, HIMSELF, THINGS, App, Thing

_KEY = "privacy-sweep"
UNUSED = timedelta(days=90)
# What they are for: not to be offered as unused, though they may be.
_MADE_FOR_IT = {"camera", "sound recorder", "voice recorder", "windows sound recorder", "maps", "weather"}
_PATIENCE = "I've left it as it was."

_CAMERA, _MIC, _WHERE = r"(?:web ?cam(?:era)?s?|cameras?)", r"(?:mics?|microphones?)", r"locations?"
_THING = rf"(?:(?:my|the|this pc's) )?(?:{_CAMERA}|{_MIC}|{_WHERE})"
_THINGS = rf"(?P<things>{_THING}(?:(?:,? (?:and|or) |, ?| ){_THING})*)"
_APPS = r"(?:apps?|programs?|applications?|software|things?|games?)"
_USE = r"(?:use|see|access|get(?: at| to| into)?|reach|read|know|open|turn on|look through|hear(?: through)?|have(?: access to)?)"
_USING = r"(?:using|seeing|accessing|getting(?: at| to| into)?|reaching|reading|knowing|opening|turning on|looking through|hearing(?: through)?|having(?: access to)?)"
_WATCH = {"camera": r"(?:watch|see|spy on|look at|film)(?: on)? me", "microphone": r"(?:hear|listen to|listen in on|eavesdrop on|record) me", "location": r"(?:track(?: me)?|follow me|see where i am|know where i am|locate me)"}
_WATCHING = {"camera": r"(?:watching|seeing|spying on|looking at|filming) me", "microphone": r"(?:hearing|listening to|listening in on|eavesdropping on|recording) me", "location": r"(?:tracking(?: me)?|following me|seeing where i am|knowing where i am|locating me)"}
_NOW = r"(?: (?:right now|now|at the moment|currently))?"
_WHEN = r"(?: (?:today|yesterday|lately|recently|last|this week|this month|last week|last night|most recently))?"

_SWEEP = re.compile(r"(?:(?:do|run|start|give me|make|can i have) (?:me )?)?(?:a |the |my )?(?:full |quick )?privacy (?:sweep|check(?: ?up)?|scan|audit)(?: (?:of|on) (?:my|this) (?:pc|computer|laptop))?|(?:check|sweep|scan) my privacy")
_WHICH = re.compile(rf"(?:(?:show me|tell me|list|see) )?(?:(?:which|what)(?: of my)? {_APPS}|what|(?:all )?(?:the )?{_APPS}(?: that)?) (?:can|could|may|have|has|are|is)(?: all)? ?(?:allowed(?: to)?|able to|access to|permission(?: to| for)?)? ?(?:{_USE} )?{_THINGS}")
_IN_USE = re.compile(rf"(?:(?:which|what) {_APPS}(?: is| are|'s)|what(?:'s| is)|(?:is|are) (?:any|some) ?{_APPS}|is (?:anything|something)) (?:currently )?{_USING} {_THINGS}{_NOW}|"
                     rf"is (?P<light>(?:my |the )?{_CAMERA}) (?:on|in use|being used|recording){_NOW}|why is (?P<why>(?:my |the )?{_CAMERA})(?: light)? on{_NOW}")
_LAST = re.compile(rf"(?:(?:which|what) {_APPS}|what)(?: (?:have|has)|'ve|'s)? (?:last )?(?:used|accessed|opened|turned on|been using) {_THINGS}{_WHEN}|when (?:was|were) (?P<when>{_THING}) (?:last )?used(?: last)?")
_FOR = r"(?:for|from|in|to|on)"
_X = r"(?P<x>.+?)"
_TAKE = [re.compile(p) for p in (
    rf"(?:stop|prevent|block|keep|ban|forbid) {_X} (?:from )?{_USING} {_THINGS}",
    rf"(?:block|ban|keep|lock|kick) {_X} (?:from|off|out of|away from) {_THINGS}",
    rf"(?:don't|do not|never) (?:let|allow) {_X} (?:to )?{_USE} {_THINGS}",
    rf"(?:turn|switch) off (?:access to )?{_THINGS}(?: access| permissions?)? {_FOR} {_X}", rf"(?:turn|switch) {_THINGS}(?: access| permissions?)? off {_FOR} {_X}",
    rf"(?:take away|take|remove|revoke|block|disable) (?:access to )?{_THINGS}(?: access| permissions?| away)* {_FOR} {_X}",
    rf"(?:take away|take|remove|revoke|turn off|switch off|block|disable) {_X}(?:'s|s'|') (?:access to )?{_THINGS}(?: access| permissions?)?(?: away| off)?")]
_GIVE = [re.compile(p) for p in (
    rf"(?:let|allow) {_X} (?:to )?{_USE} {_THINGS}(?: again)?", rf"give {_X} (?:back )?(?:access to )?{_THINGS}(?: access| permissions?)?(?: back| again)*",
    rf"(?:turn|switch) (?:back )?on (?:access to )?{_THINGS}(?: access| permissions?)?(?: back| again)* {_FOR} {_X}(?: again)?", rf"(?:turn|switch) {_THINGS}(?: access)? (?:back )?on(?: again)? {_FOR} {_X}(?: again)?")]
_WATCHERS = r"(?:(?:which|what) " + _APPS + r"|what)"
_PLACE = re.compile(rf"(?:turn|switch) (?:(?P<off>off)|(?:back )?on) (?:my |the )?location(?: services| tracking)?(?: again)?|(?:turn|switch) (?:my |the )?location(?: services| tracking)? (?:(?P<off2>off)|(?:back )?on)(?: again)?|(?P<off3>stop) tracking my location")
_MORE = re.compile(r"(?P<all>(?:turn|switch) (?:off )?(?:them|those|these)(?: all)?(?: off)?)|(?:turn|switch) off (?P<x>.+)|(?:turn|switch) (?P<y>.+) off")
_EVERYTHING = re.compile(r"(?:(?:all|every|any)(?: (?:of )?(?:my|the|these|those|other))? ?" + _APPS + r"|every(?:thing|one|body)|any(?:thing|one|body)|all of them|them all|them|all|" + _APPS + r")(?: else)?")
_BUT = re.compile(r"^(.+?),? (?:except(?: for)?|but(?: not)?|apart from|other than|besides) (.+)$")
_OLD = re.compile(rf"(?:all )?(?:the |those |any )?(?:ones?|{_APPS})(?: that)? (?:i |that )?(?:never|don't|do not|haven't|no longer) (?:ever )?(?:use|used|need)(?: (?:it|them|any ?more))*")
_ME = {"yourself", "you", "jarvis", "you too", "yourself too"}
_PEOPLE = {"me", "i", "us", "him", "her", "it", "my", "that", "this", "people"}
_A_WHILE = re.compile(r"(?:an?|this|the next|the rest|\d+|one|two|three|five|ten|half|now|tonight|today|while|until) .*|now|tonight|today|good|\d+")  # "for a minute", "for this call"
_NOT_AN_APP = re.compile(rf"(?:the|my|your|this) .+|{_THING}")   # "turn off the music", though there may be an app called Music
_MEANT = re.compile(r"(?:(?:yes|yeah|ok|okay|sure) )?(?:and )?(?:(?:turn|switch) (?:it|that|the microphone|my microphone|the mic|my mic) off|(?:turn|switch) off (?:it|the microphone|my microphone|the mic|my mic)) for you too")


@dataclass(frozen=True)
class Ask:
    do: str                          # look, now, last, off or on
    things: tuple[str, ...]
    who: tuple[str, ...] = ()        # as they were said
    all: bool = False                # every app, but for `who`
    unused: bool = False
    follow: bool = False             # said of what was just told


def _words(text: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^\w' ,.+&-]+", " ", plain(text).casefold())).strip(" .,'")


def _things(said: str) -> tuple[str, ...]:
    return tuple(t for t, p in zip(THINGS, (_CAMERA, _MIC, _WHERE)) if re.search(rf"\b{p}\b", said))


def _who(said: str) -> dict | None:
    """Whom it is about, or None if that is nobody an app could be."""
    said = re.sub(r" (?:again|any ?more|please|for now)$", "", said.strip())
    if _OLD.fullmatch(said):
        return {"unused": True}
    but = _BUT.match(said)
    if but and _EVERYTHING.fullmatch(but[1]):
        return {"all": True, "who": _names(but[2])}
    if _EVERYTHING.fullmatch(said):
        return {"all": True}
    names = _names(said)
    return {"who": names} if names and len(names) <= 8 and not set(names) & _PEOPLE and not any(_A_WHILE.fullmatch(n) for n in names) and all(len(n.split()) <= 5 for n in names) else None


def _names(said: str) -> tuple[str, ...]:
    return tuple(dict.fromkeys(re.sub(r"^(?:the|both) |(?: the)? (?:app|program)$", "", n.strip()) for n in re.split(r",? and |, ?", said) if n.strip()))


def understand(text: str) -> Ask | None:
    t = _words(text)
    if not t or len(t.split()) > 24:
        return None
    if _SWEEP.fullmatch(t):
        return Ask("look", THINGS)
    for thing in THINGS:
        if re.fullmatch(rf"(?:is|are) (?:anything|something|any {_APPS}|some {_APPS}) {_WATCHING[thing]}{_NOW}|{_WATCHERS}(?:'s| is| are) {_WATCHING[thing]}{_NOW}", t):
            return Ask("now", (thing,))
        if re.fullmatch(rf"(?:show me |tell me )?{_WATCHERS} (?:can|could|is able to|are able to) {_WATCH[thing]}", t):
            return Ask("look", (thing,))
        m = re.fullmatch(rf"(?:stop|prevent|block|keep) {_X} (?:from )?{_WATCHING[thing]}|(?:don't|do not) (?:let|allow) (?P<y>.+?) (?:to )?{_WATCH[thing]}", t)
        if m and (who := _who(m["x"] or m["y"])):
            return Ask("off", (thing,), **who)
    if m := _PLACE.fullmatch(t):
        return Ask("off" if m["off"] or m["off2"] or m["off3"] else "on", ("location",), all=True)
    for do, asked in (("look", _WHICH), ("now", _IN_USE), ("last", _LAST)):
        if m := asked.fullmatch(t):
            if things := _things(" ".join(g for g in m.groupdict().values() if g)):
                return Ask(do, things)
    for do, asked in (("off", _TAKE), ("on", _GIVE)):
        for p in asked:
            if (m := p.fullmatch(t)) and (who := _who(m["x"])):
                return Ask(do, _things(m["things"]), **who)
    return None


def _more(text: str) -> Ask | None:
    """“Turn off Zoom and Roblox”, straight after he has told which apps there are."""
    m = _MORE.fullmatch(_words(text))
    if not m:
        return None
    if m["all"]:
        return Ask("off", (), unused=True, follow=True)
    if _NOT_AN_APP.fullmatch(m["x"] or m["y"]) and not _OLD.fullmatch(m["x"] or m["y"]):
        return None
    who = _who(m["x"] or m["y"])
    return Ask("off", (), follow=True, **who) if who else None


# ---------- words ----------
def _and(items, word: str = "and") -> str:
    items = list(dict.fromkeys(items))
    return items[0] if len(items) == 1 else f"{', '.join(items[:-1])} {word} {items[-1]}" if items else ""


def _some(names, most: int = 4) -> str:
    names = list(dict.fromkeys(names))
    return _and(names if len(names) <= most + 1 else [*names[:most], f"{len(names) - most} more"])


def _yours(things) -> str:
    return "your " + _and(things)


def ago(at: float, now: datetime) -> str:
    then = datetime.fromtimestamp(at)
    days = (now.date() - then.date()).days
    if days <= 0:
        return "today at " + then.strftime("%I:%M %p").lstrip("0")
    if days < 7:
        return "yesterday" if days == 1 else f"on {then:%A}"
    return f"on {then.day} {then:%B}" if days < 300 else f"in {then:%B %Y}"


def _norm(name: str) -> str:
    return re.sub(r"[^a-z0-9+]+", " ", name.casefold()).strip()


def match(said: str, names: list[str]) -> tuple[list[str], bool]:
    """The names that may be meant, and whether that is sure. One and not sure: it only sounds like it."""
    q, by = _norm(said), {n: _norm(n) for n in names}
    for want in dict.fromkeys((q, _norm(APP_ALIASES.get(q, q)))):
        for test in (lambda n: n == want, lambda n: n.startswith(want + " "), lambda n: re.search(rf"\b{re.escape(want)}\b", n)):
            if len(want) > 1 and (found := [n for n, x in by.items() if test(x)]):
                return found, True
    near = difflib.get_close_matches(q, list(by.values()), n=1, cutoff=0.8)
    return [n for n, x in by.items() if near and x == near[0]], False


class PrivacySweep:
    def __init__(self, brain, switches, now=datetime.now):
        self.brain, self.switches, self.now = brain, switches, now
        self._told, self._about = "", ()   # what he last said of them, and which of the three it was about

    # ---------- what is asked ----------
    def _last(self) -> str:
        return self.brain.history.last() if self.brain.history else ""

    def _mine(self):
        hands = self.brain.actions
        return hands.pending if hands and hands.pending and hands.pending.about == _KEY else None

    def _himself(self) -> bool:
        """Whether these are the user's own words, said to him by name or in answer, at this computer: not a model's wording of them, a
        repeating job's, or something overheard. Only then can the microphone he hears by be turned off."""
        b = self.brain
        return not (b.away_speaker or b.on_schedule or b.perhaps_not_me or b.always_allow.standing_in or b.actions.last_moment.source == "computer")

    def _sure(self) -> bool:
        """Whether one app may be let in, or stopped, without a question first."""
        return not (self.brain.perhaps_not_me or self.brain.always_allow.standing_in)

    def answers(self, text: str) -> bool:
        p = self._mine()
        return bool(p and self.brain.actions.awaiting() and self._last().endswith(p.question) and _MEANT.fullmatch(_words(text)))

    def begin(self, text: str):
        """Whatever is said next answers his question, or ends it."""
        p = self._mine()
        if p and not (self._last().endswith(p.question) and (_MEANT.fullmatch(_words(text)) or confirm_reply(text) in ("yes", "no"))):
            self.brain.actions.moved_on()

    def handle(self, text: str) -> str | None:
        ask = understand(text)
        if not ask and self._told and self._last() == self._told:
            ask = _more(text)
        if not ask or self.brain.quizzing() or self.brain.noting():
            return None
        if self.brain.pipelines and (self.brain.pipelines.match(text) or self.brain.pipelines.teaching(text)):
            return None
        try:
            state = self.switches.read() if self.switches else None
        except ActionError as e:
            return str(e)
        things = self._about if ask.follow else ask.things
        if state and ask.who and not ask.all and (ask.follow or "location" in things) and not any(n in _ME or match(n, [a.name for t in things for a in state[t].apps])[1] for n in ask.who):
            return None  # "turn off party mode", "let Omar see my location": nothing to do with apps
        self.brain.actions.moved_on()
        self._told = ""
        if not state:
            return "I can only see who may use them on Windows or a Mac, sir."
        if ask.do in ("off", "on") and self.brain.on_schedule:
            return "I only change those switches when you ask me yourself, sir."
        try:
            if ask.do in ("look", "now", "last"):
                said = {"look": self._look, "now": self._now, "last": self._last_times}[ask.do](state, ask.things)
                self._told, self._about = said, ask.things
                return said
            return self._change(state, ask, things)
        except ActionError as e:
            return str(e)

    # ---------- telling ----------
    def _far(self) -> bool:
        far = self.brain.away_speaker
        return bool(far) and not getattr(far, "computer", False)

    def _page(self, thing: str) -> str:
        """Opens the system's own page, if the user is there to see it."""
        if self._far():
            return f"You'll find it in {self.switches.system}' settings, under Privacy." if self.switches.system == "Windows" else "You'll find it in System Settings, under Privacy and Security."
        self.switches.open_page(thing)
        return "I've opened the page for it."

    def _card(self, title: str, text: str):
        stage = self.brain.stage
        if stage:
            stage.put_up(title=title, text=text, private=True, key=_KEY)

    def _unused(self, state, things) -> list[tuple[str, App]]:
        """Those with a switch of their own that have it and haven't used it for three months, or ever."""
        if not self.switches.tells_use:
            return []
        since = (self.now() - UNUSED).timestamp()
        return [(t, a) for t in things if state[t].on for a in state[t].apps
                if a.own and a.allowed and not a.me and not a.now and (a.last or 0) < since and _norm(a.name) not in _MADE_FOR_IT]

    def _look(self, state, things) -> str:
        parts, card, unlisted = [], [], [t for t in things if not state[t].listed]
        for t in things:
            it = state[t]
            if t in unlisted:
                continue
            may = [a for a in it.apps if a.allowed and not a.me]
            card += [f"## {t.capitalize()}", "", *self._rows(it), ""]
            if not it.on:
                parts.append(f"Your {t} is off for every app.")
                continue
            own, shared = [a for a in may if a.own], [a for a in may if not a.own]
            if it.desktop is None or not shared and not it.desktop:
                parts.append(f"{len(own)} {'app' if len(own) == 1 else 'apps'} may use your {t}: {_some(a.name for a in own)}." if own else f"No app may use your {t}.")
                continue
            recent = [a.name for a in may if a.last and a.last > (self.now() - timedelta(days=30)).timestamp()]
            line = f"Your {t} is open to every desktop program" if it.desktop else f"Your {t} is off for desktop programs"
            line += (f" and {len(own)} other {'app' if len(own) == 1 else 'apps'}" if it.desktop else f", and open to {len(own)} other {'app' if len(own) == 1 else 'apps'}") if own else ""
            parts.append(line + "." + (f" {_some(recent)} used it this past month." if recent else " None but me used it this past month." if t == "microphone" else " None used it this past month."))
        if card:
            if self.switches.tells_use:
                card += ["Desktop programs, me among them, share one switch for each. The list has those that have used it.", "",
                         "Windows can't promise to stop every desktop program. For the camera, a cover over the lens can."]
            self._card("Who can use what" if len(things) > 1 else f"Who can use your {things[0]}", "\n".join(card))
        if unlisted:
            what = _yours(unlisted) if len(unlisted) < 3 else "them"
            parts.append(f"macOS keeps the list of apps for {what} to itself. {self._page(unlisted[0])} You can still tell me to stop one using your camera or microphone.")
        if using := [f"{_some(a.name for a in state[t].apps if a.now and not a.me)} {'is' if sum(a.now and not a.me for a in state[t].apps) == 1 else 'are'} using your {t} right now." for t in things if any(a.now and not a.me for a in state[t].apps)]:
            parts = [*using, *parts]
        if (old := self._unused(state, things)) and not self._mail_waits():
            names = list(dict.fromkeys(a.name for _, a in old))
            it = "they're" if len(names) > 1 else "it's"
            have = "haven't" if len(names) > 1 else "hasn't"
            parts.append(f"{_some(names)} {have} used what {it} allowed for three months or more.")
            changes = self._keys(old)
            return " ".join(parts) + " " + self._ask(f"Shall I turn {'those' if len(names) > 1 else 'that one'} off?", lambda: self._turn_off(changes, old))
        return " ".join(parts)

    def _rows(self, it: Thing) -> list[str]:
        clean = lambda s: re.sub(r"[|`\n]", " ", s)
        when = lambda a: "now" if a.now else ago(a.last, self.now()).removeprefix("on ").removeprefix("in ") if a.last else "never"
        rows = [["App", "Allowed", "Last used"] if self.switches.tells_use else ["App", "Allowed"], ["---"] * (3 if self.switches.tells_use else 2)]
        for a in it.apps:
            allowed = ("yes" if a.allowed and it.on else "no") + ("" if a.own else ", with all desktop programs")
            rows.append([clean(a.name), allowed, *([when(a)] if self.switches.tells_use else [])])
        return ["| " + " | ".join(r) + " |" for r in rows] if it.apps else ["No app has asked for it."]

    def _now(self, state, things) -> str:
        if not self.switches.tells_use:
            return "macOS doesn't tell me which. Open Control Centre while the green or orange dot is by the clock, and it names the app."
        said = []
        for t in things:
            using, me = [a.name for a in state[t].apps if a.now and not a.me], any(a.now and a.me for a in state[t].apps)
            if using:
                said.append(f"{_some(using)} {'is' if len(set(using)) == 1 else 'are'} using your {t} right now{', and so am I' if me else ''}.")
            else:
                said.append(f"Only I am using your {t}, sir." if me else f"No app is using your {t} right now, as far as Windows knows.")
        return " ".join(said)

    def _last_used(self, it: Thing) -> str:
        used = sorted((a for a in it.apps if a.last and not a.me), key=lambda a: (not a.now, -a.last))[:3]
        if not used:
            return f"I can't see that anything has used your {it.name}, sir."
        when = lambda a: "right now" if a.now else ago(a.last, self.now())
        return f"{used[0].name} used your {it.name} last, {when(used[0])}." + (f" Before that, {_and(f'{a.name} {when(a)}' for a in used[1:])}." if used[1:] else "")

    def _last_times(self, state, things) -> str:
        if not self.switches.tells_use:
            return "macOS doesn't keep a note of when an app last used them, sir."
        return " ".join(self._last_used(state[t]) for t in things)

    # ---------- changing ----------
    def _mail_waits(self) -> bool:
        """A question of his would take the place of "Shall I send it?", and the message with it."""
        p = self.brain.actions.pending
        return bool(self.brain.actions.awaiting() and p.sending)

    def _ask(self, question: str, run) -> str:
        """themselves: “always allow” doesn't answer this one."""
        if self._mail_waits():
            return "Your message is still waiting to be sent, so settle that first and then ask me again."
        self.brain.actions._ask(question, run, about=_KEY, themselves=True)
        return question

    def _ask_if_meant(self, why: str, run) -> str:
        """For what would leave him deaf. Only the very words he gives here will do."""
        if not self._himself() or self._mail_waits():
            return why
        question = "If you really mean it, say “turn it off for you too”."

        def adjust(text):
            if _MEANT.fullmatch(_words(text)) and not self._himself():
                return "I only do that when you say it to me here at the computer, sir. I've left it on."
            if _MEANT.fullmatch(_words(text)):
                self.brain.actions._drop_pending()
                try:
                    return run()
                except ActionError as e:
                    return str(e)
            return f"A yes isn't enough for that one, sir, as I couldn't hear you take it back. {question}" if confirm_reply(text) == "yes" else None

        self._ask(question, run)
        self.brain.actions.pending.adjust = adjust
        return f"{why} {question}"

    @staticmethod
    def _keys(pairs) -> list[tuple[str, tuple[str, ...]]]:
        return [(t, a.keys) for t, a in pairs]

    def _apply(self, changes, on: bool, did: str):
        """changes: (which of the three, the switches). All of them, or none."""
        done = []
        try:
            for thing, keys in changes:
                done += self.switches.set(thing, keys, on)
        except ActionError:
            if done:
                self.switches.put_back(done)
            raise
        if done:
            self.brain.deeds.did(did, {"do": "privacy", "changes": done}, back="Those switches are as they were.")
        elif not self.switches.can_allow:
            self.brain.deeds.did(did, why="only you can let an app in on a Mac. Say yes when it asks again")

    def undo(self, how: dict) -> str | None:
        from .deeds_kept import CHANGED

        if not self.switches or not self.switches.same(how["changes"]):
            raise ActionError(CHANGED)
        ears = {ALL, DESKTOP, *(k for a in self.switches.read()["microphone"].apps if a.me for k in a.keys)}
        if any(t == "microphone" and key in ears and was == "Deny" for t, key, was, _ in how["changes"]):
            raise ActionError("That would turn off the microphone for me too, so I've left it on.")
        self.switches.put_back(how["changes"])
        return None

    def _turn_off(self, changes, pairs) -> str:
        by = {}
        for t, a in pairs:
            by.setdefault(a.name, []).append(t)
        same = {}
        for name, things in by.items():
            same.setdefault(tuple(dict.fromkeys(things)), []).append(name)
        what = _and(f"{_some(names)} using {_yours(things)}" for things, names in same.items())
        self._apply(changes, False, "stopped " + what)
        if not self.switches.can_allow:
            return f"I've stopped {what}, sir. {'It has' if len(by) == 1 else 'They have'} to ask you again, once closed and opened."
        said = f"I've stopped {what}, sir."
        if any(DESKTOP in k for _, a in pairs for k in a.keys):
            said += " Windows' switches for single desktop programs are new, so look at the page to be sure. " + self._page(pairs[0][0])
        if now := [a.name for _, a in pairs if a.now]:
            said += f" {_some(now)} had it open just now, so close {'it' if len(set(now)) == 1 else 'them'} to be certain."
        return said

    def _find(self, state, things, said: str) -> tuple[list[tuple[str, App]], str]:
        """The apps called that, or what to say instead."""
        everything = [a.name for t in things for a in state[t].apps if not a.me]
        found, sure = match(said, list(dict.fromkeys(everything)))
        if len(found) > 1:
            return [], f"Which one do you mean: {_and(found[:5], 'or')}?"
        if found and not sure:
            return [], f"I don't see {said} there. If you mean {found[0]}, say it with that name."
        if found:
            return [(t, a) for t in things for a in state[t].apps if a.name == found[0] and not a.me], ""
        if hasattr(self.switches, "find") and any(not state[t].listed for t in things):
            app = self.switches.find(said, lambda q, names: next(iter(match(q, names)[0]), None) if len(match(q, names)[0]) == 1 and match(q, names)[1] else None)
            if app:
                return [(t, app) for t in things if t != "location"], ""
        return [], f"I can't find an app called {said} among those that use {_yours(things)}, sir."

    def _change(self, state, ask: Ask, things) -> str:
        if ask.do == "on":
            return self._on(state, ask, things)
        if ask.unused:
            old = self._unused(state, things)
            if not old:
                return "I can't tell which ones you don't use on a Mac, sir. Name them and I'll take them off." if not self.switches.tells_use else "Every app with a switch of its own has used it these past three months, sir."
            changes = self._keys(old)
            return f"That's {_some((a.name for _, a in old), 8)}. " + self._ask("Shall I turn those off?", lambda: self._turn_off(changes, old))
        if ask.all:
            return self._all_off(state, things, ask.who)
        pairs, trouble, me = [], [], False
        for said in ask.who:
            if said in _ME:
                me = True
                continue
            found, why = self._find(state, things, said)
            me = me or any(a.me for _, a in found)  # Terminal on a Mac, by its own name
            pairs += [(t, a) for t, a in found if not a.me]
            trouble += [why] if why else []
        off, own, shared = [], [], []
        for t, a in pairs:
            (off if not a.allowed or not state[t].on else own if a.own else shared).append((t, a))
        said = []
        if me and "microphone" not in things:
            return "I share that switch with every desktop program, sir. Say which of them to turn off, or “turn off my camera for everything”." if self.switches.can_allow else "Only you can take me off, in System Settings, sir."
        if own and not self._sure():
            return self._ask(f"Shall I stop {_and(a.name for _, a in own)} using {_yours(dict.fromkeys(t for t, _ in own))}?", lambda: self._turn_off(self._keys(own), own))
        if own:
            said.append(self._turn_off(self._keys(own), own))
        if off and not own and not shared:
            t, a = off[0]
            said.append(f"{_and(a.name for _, a in off)} can't use {_yours(dict.fromkeys(t for t, _ in off))} as it is, sir.")
        said += trouble
        return " ".join([*said, *self._shared_off(state, shared, me)]) or _PATIENCE

    def _shared_off(self, state, shared, me: bool) -> list[str]:
        """What to say of the desktop programs, which can only be turned off all together. A question comes last."""
        said = []
        rest = [t for t in dict.fromkeys(t for t, _ in shared) if t != "microphone"]
        named = _and(a.name for _, a in shared)
        deaf = me or any(t == "microphone" for t, _ in shared)
        if deaf and self.switches.system != "Windows":
            return ["That's the switch I hear you by, sir. “Mute your mic” stops me listening for now, and System Settings, Privacy and Security, Microphone takes me off for good."]
        if deaf:
            why = ("That's the switch I hear you by, and every other desktop program with me. “Mute your mic” is gentler: it only stops me." if me else
                   f"Windows has one microphone switch for all desktop programs, so I can't turn off {named} alone. I'm one of them, and I'd stop hearing you. So I've left it on.")
            said.append(why if rest else self._ask_if_meant(why, self._deafen))
        if rest:
            also = _some([a.name for t in rest for a in state[t].apps if not a.own and not a.me and a.name not in {x.name for _, x in shared}])
            lose = " I'd lose hand gestures, and the photo when I guard your PC." if "camera" in rest else ""
            said.append(f"Windows has one switch for {_yours(rest)} for all desktop programs, so {named} can't be turned off alone." + (f" It would stop {also} as well." if also else "") + lose)
            said.append(self._ask("Shall I turn it off for all of them?" if len(rest) == 1 else "Shall I turn them off for all of those?", lambda: self._desktop_off(rest)))
        return said

    def _desktop_off(self, things) -> str:
        self._apply([(t, (DESKTOP,)) for t in things], False, f"stopped desktop programs using {_yours(things)}")
        return f"Desktop programs can't use {_yours(things)} any more, sir. Say “undo that” to have it back."

    def _deafen(self) -> str:
        self._card("I can't hear you", "You turned off the microphone for me and every other desktop program.\n\nTo have me hear you again, type “let yourself use the microphone” here, "
                   "or switch on “Let desktop apps access your microphone” in Windows' settings, Privacy, Microphone.")
        self._apply([("microphone", (DESKTOP,))], False, "turned off the microphone for myself and every desktop program")
        return "It's off, for me too. I won't hear you now. To bring me back, type “let yourself use the microphone”, or use the page in Windows' settings. " + self._page("microphone")

    def _all_off(self, state, things, but) -> str:
        spared, trouble = set(), []
        for said in but:
            if said in _ME:
                continue
            found, why = self._find(state, things, said)
            spared |= {a.name for _, a in found}
            trouble += [why] if why else []
        if trouble:
            return " ".join(trouble) + " I've changed nothing."
        if not self.switches.can_allow and "location" in things:
            return "Only you can change that on a Mac, sir. " + self._page("location")
        things = [t for t in things if state[t].on and state[t].listed]
        if not things:
            return "It's off for every app already, sir." if self.switches.tells_use else "macOS won't show me which apps there are, so name the ones to stop, sir."
        if things == ["location"] and not spared and self._sure():
            self._apply([("location", (ALL,))], False, "turned your location off for every app")
            return "Your location is off for every app, sir."
        changes, said, pairs = [], [], []
        for t in things:
            it = state[t]
            own = [(t, a) for a in it.apps if a.own and a.allowed and not a.me and a.name not in spared]
            shared = [a.name for a in it.apps if not a.own and not a.me]
            keeps = [n for n in shared if n in spared]
            if t != "microphone" and it.desktop is not None and not spared:
                changes.append((t, (ALL,)))
                said.append(f"That turns your {t} off for everything" + (f", {_some(shared)} included" if shared else "") + (". I'd lose hand gestures, and the photo when I guard your PC." if t == "camera" else "."))
                continue
            changes += self._keys(own)
            pairs += own
            if own:
                said.append(f"For your {t} that's {_some((a.name for _, a in own), 8)}.")
            if it.desktop and t == "microphone":
                said.append("Desktop programs" + (f" such as {_some(shared, 3)}" if shared else "") + " share one microphone switch with me, so I'd leave that on, or I couldn't hear you.")
            elif it.desktop and keeps:
                said.append(f"{_some(keeps)} shares one {t} switch with every desktop program, so those would stay on.")
            elif it.desktop:
                changes.append((t, (DESKTOP,)))
                said.append(f"All desktop programs would lose your {t} too.")
        if not changes:
            return " ".join([*said, "There's nothing else to turn off, sir."])

        def run():
            self._apply(changes, False, f"turned off {_yours(things)} for the apps you agreed to")
            return "Done, sir. " + ("They have to ask you again, once closed and opened." if not self.switches.can_allow else "Say “undo that” to have it all back.")
        return " ".join(said) + " " + self._ask("Shall I turn them off?" if len(changes) > 1 or pairs else "Shall I turn it off?", run)

    def _on(self, state, ask: Ask, things) -> str:
        whole = [t for t in things if state[t].whole]
        if not self.switches.can_allow:
            return "Only you can let an app in on a Mac, sir. " + self._page(things[0])
        if whole:
            return f"{_yours(whole).capitalize()} {'is' if len(whole) == 1 else 'are'} off for the whole computer, and that takes an administrator, sir. " + self._page(whole[0])
        if not self._sure() and ask.who and not ask.all:
            return self._ask(f"Shall I let {_and(ask.who)} use {_yours(things)}?", lambda: self._on(self.switches.read(), ask, things))
        if set(ask.who) & _ME and not ask.all:
            changes = [(t, (ALL, DESKTOP, *(k for a in state[t].apps if a.me and a.own for k in a.keys))) for t in things]
            if all(state[t].on and state[t].desktop and all(a.allowed for a in state[t].apps if a.me) for t in things):
                return f"I'm allowed {_yours(things)} already, sir."
            self._apply(changes, True, f"let myself and other desktop programs use {_yours(things)} again")
            return f"I may use {_yours(things)} again, sir, and so may other desktop programs. If I don't answer to my name, say “restart yourself”, or type it."
        if ask.unused or ask.who and ask.all:
            return "Tell me which ones to let in, sir."
        if ask.all:
            changes = [(t, (ALL,)) for t in things if not state[t].on]
            if not changes:
                return f"{_yours(things).capitalize()} {'is' if len(things) == 1 else 'are'} on already, sir. Tell me which app to let in."
            if things == ("location",):
                self._apply(changes, True, "turned your location back on")
                return "Your location is on again, sir, for the apps you had allowed."
            return self._ask(f"Shall I turn {_yours(t for t, _ in changes)} back on, for every app that had it before?", lambda: self._back_on(changes, things))
        pairs, trouble = [], []
        for name in ask.who:
            found, why = self._find(state, things, name)
            pairs += found
            trouble += [why] if why else []
        own, shared, said = [(t, a) for t, a in pairs if a.own and not a.allowed], [(t, a) for t, a in pairs if not a.own and not a.allowed], []
        if own:
            what = f"{_and(a.name for _, a in own)} use {_yours(dict.fromkeys(t for t, _ in own))}"
            self._apply(self._keys(own), True, "let " + what)
            said.append(f"I've let {what}, sir.")
        elif pairs and not shared:
            closed = [t for t in things if not state[t].on]
            if not closed:
                said.append(f"{_and(a.name for _, a in pairs)} may use {_yours(dict.fromkeys(t for t, _ in pairs))} already, sir.")
        said += trouble
        if closed := [t for t in dict.fromkeys(t for t, _ in pairs) if not state[t].on]:
            changes = [(t, (ALL, DESKTOP) if any(t == u for u, _ in shared) else (ALL,)) for t in closed]
            said += [f"{_yours(closed).capitalize()} {'is' if len(closed) == 1 else 'are'} off for every app.", self._ask(f"Shall I turn {'it' if len(closed) == 1 else 'them'} back on, for all that had it before?", lambda: self._back_on(changes, closed))]
        elif shared:
            each = tuple(dict.fromkeys(t for t, _ in shared))
            said += [f"Windows has one switch for all desktop programs, {_and(a.name for _, a in shared)} among them.",
                     self._ask(f"Shall I let them all use {_yours(each)} again?", lambda: self._back_on([(t, (DESKTOP,)) for t in each], each))]
        return " ".join(said) or _PATIENCE

    def _back_on(self, changes, things) -> str:
        self._apply(changes, True, f"turned {_yours(things)} back on")
        return f"{_yours(things).capitalize()} {'is' if len(things) == 1 else 'are'} on again, sir."


def make_privacy_sweep(cfg, brain, native: bool) -> PrivacySweep | None:
    if not (cfg.raw.get("privacy_sweep") or {}).get("enabled", True) or not brain.actions:
        return None
    switches = None
    if native:
        from .actions.pc import IS_WINDOWS
        from .mac import IS_MAC

        if IS_MAC:
            from .mac.privacy import MacSwitches

            switches = MacSwitches(brain.actions.pc)
        elif IS_WINDOWS:
            from .privacy_switches import WindowsSwitches

            switches = WindowsSwitches(brain.actions.pc)
    return PrivacySweep(brain, switches)
