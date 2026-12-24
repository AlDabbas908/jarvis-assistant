"""Who has the voice: Jarvis, Friday (friday.py) or Ultron (ultron.py).

Only the manner changes. What gets done, what is asked first and what counts as a yes are the same code whoever is there:
each of them brings other stock lines (personality.py), a few words more in the prompt for a spoken answer, another voice
(voice_out.py) and another figure on the HUD (core.js). What is written for the user, such as an email, stays as it was.
Whoever is called stays until another is, or until the next start. Who is there then is `starts_as` in the config, Jarvis unless
the user chose another of them for good ("always be Ultron", or in his settings): their home, as it is called here.
"""
from __future__ import annotations

import random
import re
import time

from . import friday, personality, switching, ultron
from .chess import against

OTHERS = {"friday": friday, "ultron": ultron}
AFTER_SECONDS = 2 * 3600  # how long someone's answers may still be in the conversation
DAYS_SECONDS = 3 * 60     # and how long what was last said still decides what "Friday" means
NEVER_LEFT = ["I'm already here, {user}.", "Here as ever, {user}. I never left.", "You have me already, {user}."]
FOR_GOOD = ["From now on it's me each time I start.", "And I'm here for good, then."]  # "always be Jarvis"
NOT_KEPT = "That couldn't be saved, though, so it's only until the next start."
WHO_ELSE = "There's Friday, there's Ultron, and there's {name}. Who would you like?"  # "switch assistants"

# (from, to): the seconds into the scene on the HUD (core.js) before the one who comes speaks,
# what the one who goes says first, and what the one who comes says then.
SCENES = {
    ("jarvis", "ultron"): (6.2, ultron.TAKING_OVER, ultron.TAKEN),
    ("ultron", "jarvis"): (4.4, ultron.LEAVING, ultron.BACK),
    ("jarvis", "friday"): (2.2, friday.HANDED_OVER, friday.HERE),
    ("friday", "jarvis"): (2.2, friday.HANDING_BACK, friday.JARVIS_BACK),
    ("friday", "ultron"): (3.6, friday.PUSHED_OUT, friday.ULTRON_TAKES_HER),
    ("ultron", "friday"): (3.0, friday.ULTRON_OUT, friday.HERE_AFTER_ULTRON),
}
_POLITE = re.compile(r"^(?:(?:so|well|right|now|please|ok|okay|alright|hey|can you|could you|would you) )+|(?: (?:please|now|then|for me|sir))+$")
_BACK = re.compile(r"(?:(?:ok|okay|now|please|can you|alright|jarvis|friday|ultron) )*(?:(?:bring|get|call|put|give me|i want|switch|swap|change|go)(?: back)?(?: to)? (?:(?P<her>her)|him|(?P<other>the other (?:one|guy|assistant)))(?: back)(?: (?:in|on|now|please|again))*|"
                   r"(?:bring|switch|swap|change|go) back(?: to)? (?:(?P<her2>her)|him|(?P<other2>the other (?:one|guy|assistant)))(?: (?:now|please|again))*|(?:switch|swap|change) to (?P<other3>the other (?:one|guy|assistant))(?: (?:now|please))*)")
# "Always be Ultron", "use Friday from now on", "make Ultron the default": who is there from here on, also after a restart.
_WHOM = r"(?:the )?<(?P<who>jarvis|friday|ultron)>(?: mode| voice| personality)?"
_EVER = r"(?:always|from now on|for good|for ?ever|permanently|by default|all the time|every time(?: (?:you|i) start(?: you)?(?: up)?)?|as (?:the|my|your) default|even after (?:a|you) restart)"
_ROLE = r"(?:(?:the|my|your) )?(?:(?:main|usual|permanent|new) )?default(?: (?:assistant|one|voice|personality|character|persona))?"
_USE = (r"(?:be|become|stay|stay as|remain|keep|use|have|start(?: up)?(?: as| with)?|boot(?: up)?(?: as| with)?|run as|act as|talk as|speak as|go with|bring|wake up|(?:switch|change|go|swap)(?: back)?(?: over)?(?: to)?|back to|"
        r"(?:i want|i'd like|i'd rather have|i prefer|let me have|let's have|let's use|give me)(?: to (?:use|have|talk to|keep))?|(?:i want|i'd like) you to (?:be|stay|start as))")
_FOR_GOOD = [re.compile(p) for p in (
    rf"{_USE} {_WHOM}(?: (?:here|on|back|around|there))? {_EVER}(?: {_EVER})?", rf"{_EVER} {_USE} {_WHOM}(?: {_EVER})?", rf"i always want (?:to (?:use|have|talk to) )?{_WHOM}", rf"{_WHOM} {_EVER}",
    rf"(?:make|set|choose|pick|have|use|want|i want) {_WHOM} (?:to be |be |as )?{_ROLE}", rf"(?:make|set|change|switch) {_ROLE} (?:to )?(?:be )?{_WHOM}", rf"{_ROLE} (?:is|should be|will be) {_WHOM}",
    rf"{_WHOM} (?:is|should (?:always )?be|will be) {_ROLE}", rf"{_WHOM} should (?:always (?:be (?:here|there|the one|on)|start(?: up)?|answer)|start(?: up)? {_EVER})", rf"default to {_WHOM}", rf"start (?:up )?as {_WHOM}",
)]
_THIS_FOR_GOOD = re.compile(rf"(?:(?:stay|keep|remain)(?: (?:like|as) (?:this|you are|that)| this way| here| around)?|i want (?:you|her|him|to keep (?:you|her|him))|keep (?:her|him|using (?:her|him|you))) {_EVER}|always (?:stay|be|start) like this")
_PLAINLY_HER = re.compile(r"default (?:assistant|one|voice|personality|character|persona)|\b(?:be|become|stay|start(?: up)?|boot(?: up)?|run|act|talk|speak)(?: as| with)? <friday>")  # where it can't be the day
_JOBS = {"quick_command", "reminder", "display", "windows", "pipeline", "file"}  # done on the PC, so a remark can go in front


_OFF = r"(?:shut ?down|shut yourself down|power (?:yourself )?(?:down|off)|(?:turn|switch) (?:yourself )?off)"


class Cast:
    def __init__(self, name: str = "Jarvis", user: str = "sir", friend: str = "", now=time.time, home: str = "jarvis"):
        """user: what Jarvis calls the user, "sir". friend: their first name, which is what Friday calls them.
        now: the time. home: who is there from the start."""
        self.name, self.user, self.now = name, user, now
        self.friend = friend.split()[0] if friend.split() else ""
        self.home = home if home in OTHERS else "jarvis"
        self.who = self.home
        self.keep = None  # keep(who): make them the one who is there from the start (brain.py). False if that couldn't be saved
        self.lately = lambda: ("", False)  # the last exchange, and whether a question waits for its answer (see brain.py)
        self.spoke_at = 0.0  # when the last request had been dealt with (main.py)
        self._left: dict[str, float] = {}  # when each of the others last went
        j = re.escape(name.lower())
        j = rf"(?:{j}|jervis|javis|jarvis's)" if name.lower() == "jarvis" else j
        self._ultron_in, self._ultron_out = ultron.comes(j), ultron.goes(j)
        self._friday_in, self._friday_out = friday.comes(j), friday.goes(j)
        self._names = switching.Names(name)
        self._own = re.compile(rf"^(?:{ultron.HI}{j} )")
        self._sir = re.compile(rf"(?:,\s*{re.escape(user)}(?=\s*[.,!?;:]|\s*$)|(?:(?<=^)|(?<=[.!?] )){re.escape(user)},\s+)", re.I) if user else None
        self._speak()

    @property
    def on(self) -> bool:
        """Someone other than Jarvis has the voice."""
        return self.who != "jarvis"

    # ---------- coming and going ----------
    def wants(self, text: str) -> str | None:
        """"jarvis", "friday" or "ultron" if `text` asks for that one, else None."""
        if self._shut_down(text):
            return None  # commands.py: it closes the program, and whoever is there goes in their own way
        who = self.for_good(text) or self._wanted(text)
        if self.home != "jarvis" and self.who != self.home and who in (None, "jarvis"):
            t = switching.plain(text)
            if who and "<jarvis>" not in self._names.put(t, False) or not who and switching.goes_back(t):
                return self.home  # "Friday, you can go", "switch back": to whoever is usually there
        return who

    def for_good(self, text: str) -> str | None:
        """Who is to be there from now on, also after a restart: "always be Ultron", "make Friday my default assistant"."""
        t = switching.plain(friday.spelt(text))
        if not 1 < len(t.split()) <= switching.MAX_WORDS:
            return None
        t = self._names.put(t, False)
        for b in switching.bones(t, ever=True):
            for s in (b, re.sub(r"^(?:(?:hey|hi|ok|okay) )?<\w+> (?=.*<\w+>)", "", b), re.sub(r"(?<=\S) <\w+>$", "", b) if b.count("<") > 1 else b):
                m = next(filter(None, (p.fullmatch(s) for p in _FOR_GOOD)), None)
                if m:
                    return None if m["who"] == "friday" and self._about_days() and not _PLAINLY_HER.search(s) else m["who"]
        if self.who != self.home and any(_THIS_FOR_GOOD.fullmatch(b) for b in switching.bones(re.sub(rf"^(?:(?:hey|ok|okay) )?<{self.who}> | <{self.who}>$", "", t), ever=True)):
            return self.who
        return None

    def _wanted(self, text: str) -> str | None:
        who = self._listed(text)
        if who:
            return who
        got = switching.asked_for(text, self._names, self.who)
        if got:
            return got[0] if got[1] or not self._about_days() else None
        return self._by_the_way(switching.plain(text))

    def _shut_down(self, text: str) -> bool:
        """ "Ultron, shut down", said to whoever is there. "Ultron, go away" and "shut down Ultron" only send them off, and Jarvis is back."""
        name = {"friday": "friday", "ultron": ultron.NAME}.get(self.who)
        return bool(name) and bool(re.fullmatch(rf"\W*(?:(?:hey|hi|ok|okay)\W+)?(?:(?:please\W+)?{name}\b\W*(?:please\W+)?{_OFF}|{_OFF}(?:\s+please)?\s*,\s*{name})(?:\W+(?:please|now))*\W*", friday.spelt(text), re.I))

    def _by_the_way(self, t: str) -> str | None:
        """Who is meant without a name that says it: "bring her back", or "Friday" to "who would you like?"."""
        m = _BACK.fullmatch(t)
        if m:
            others = sorted(self._left, key=self._left.get)
            other = m["other"] or m["other2"] or m["other3"]
            if m["her"] or m["her2"]:
                return "friday" if "friday" in others and self.who != "friday" else None
            if self.on:
                return "ultron" if self.who == "friday" and others and others[-1] == "ultron" and not other else "jarvis"
            return next((who for who in reversed(others) if other or who == "ultron"), None)
        if WHO_ELSE.format(name=self.name) not in self._context()[0]:
            return None
        named = re.sub(r"^(?:(?:the|um|uh|i want|i'd like|give me|let's (?:have|go with)|bring in|switch to) )+|(?: (?:please|then|this time))+$", "", self._names.put(t, True))
        return named[1:-1] if named in ("<jarvis>", "<friday>", "<ultron>") else None

    def _listed(self, text: str) -> str | None:
        """As friday.py and ultron.py have it."""
        t = re.sub(r"\s+", " ", re.sub(r"[^\w\s'-]", " ", friday.spelt(text).lower().replace("\u2019", "'"))).strip()
        if not t or len(t.split()) > 12:
            return None
        while _POLITE.search(t):
            hey = t.startswith("hey ")  # it makes all the difference to "Friday"
            t = _POLITE.sub("", t)
            if hey and self._friday_in.fullmatch(f"hey {t}"):
                return "friday"
        bare = self._own.sub("", t)  # "Hey Jarvis, wake up Ultron"
        if self._friday_in.fullmatch(bare):
            return "friday"
        if friday.MAYBE.fullmatch(bare) and not self._about_days():
            return "friday"
        if self.who == "ultron" and self._ultron_out.fullmatch(t) or self.who == "friday" and self._friday_out.fullmatch(t):
            return "jarvis"
        return "ultron" if self._ultron_in.fullmatch(bare) and not (self.who == "ultron" and re.fullmatch(ultron.HI + ultron.NAME, bare)) else None

    def handle(self, text: str) -> tuple[str, dict] | None:
        """If one of them is called for: what is said in the end, and for the log and the scene who comes, and what the
        other one says first. Whoever is called is there from here on."""
        who = self.wants(text)
        if who is None:
            if any(switching.WHICH.fullmatch(t) for t in switching.bones(switching.plain(text))):
                return WHO_ELSE.format(name=self.name), {}
            return None
        if self.keep and self.for_good(text):
            return self._stay(who)
        if who == self.who:
            return self._say(OTHERS[who].ALREADY if self.on else NEVER_LEFT), {}
        return self._change(who)

    def _stay(self, who: str) -> tuple[str, dict]:
        """As handle(), for whoever is to be there from now on."""
        kept, (said, more) = self.keep(who), self._change(who) if who != self.who else ("", {})
        lines = OTHERS[who].FOR_GOOD if who in OTHERS else FOR_GOOD
        after = self._say(lines) if kept else NOT_KEPT
        if not said:  # they are there already
            after = after.removeprefix("And ")
        return f"{said} {after[:1].upper()}{after[1:]}".strip(), more

    def calls_over(self, text: str) -> tuple[str, dict, str] | None:
        """ "Hey Friday, open Spotify", while someone else is there: as handle(), and what is left to do once she is."""
        got = self.with_a_job(text)
        return (*self._change(got[0], {"friday": friday.IN_PASSING, "ultron": ultron.IN_PASSING}.get(got[0])), got[1]) if got else None

    def with_a_job(self, text: str) -> tuple[str, str] | None:
        """Who is called in `text`, and what for, if both are in it."""
        if self.wants(text):
            return None
        for who, them in OTHERS.items():
            rest = them.called_with(text) if self.who != who else None
            if rest:
                return who, rest
        rival = against(text)
        if rival and rival != self.who:  # "I want to play chess against Ultron"
            return rival, text
        return switching.with_a_job(text, self._names, self.who)

    def become(self, who: str) -> tuple[str, dict] | None:
        """As handle(), where a model understood who is asked for (brain.BECOME)."""
        return self._change(who) if who != self.who and who in ("jarvis", *OTHERS) else None

    def _change(self, who: str, then: list[str] | None = None) -> tuple[str, dict]:
        before, self.who = self.who, who
        self._left.pop(who, None)
        if before != "jarvis":
            self._left[before] = self.now()
        self._speak()
        wait, first, usual = SCENES[before, who]
        return self._say(then or usual), {"to": who, "first": self._say(first), "wait": wait}

    def _speak(self):
        """The stock lines of whoever is there."""
        them = OTHERS.get(self.who)
        personality.speak_as({k: self._lines(v) for k, v in them.LINES.items()} if them else None, self._lines(them.ACKS) if them else None,
                             self._no_sir if self.who == "friday" else None)

    def _lines(self, lines: list[str]) -> list[str]:
        """With the user's first name where a line has it, or without that part when it isn't known."""
        return [line.replace("{friend}", self.friend) if self.friend else re.sub(r",? \{friend\}", "", line) for line in lines]

    def _say(self, lines: list[str]) -> str:
        return random.choice(self._lines(lines)).format(user=self.user, name=self.name)

    @property
    def voice(self):
        return OTHERS[self.who].VOICE if self.on else None

    # ---------- "Friday" is a day as well ----------
    def _about_days(self) -> bool:
        """Whether the talk is of days, so that "Friday" may well be one."""
        said, awaited = self._context()
        return awaited or friday.about_days(said)

    def _context(self) -> tuple[str, bool]:
        said, awaited = self.lately()
        return said if self.now() - self.spoke_at < DAYS_SECONDS else "", awaited

    def called(self, text: str) -> str:
        """For own_name.calls(), which only knows Jarvis: how the start of what someone said calls one of the others."""
        got = switching.asked_for(text, self._names, self.who)
        if got and got[1] and got[0] != self.who:
            return "greeted"  # "switch to Ultron": that is all of it, or the start
        return friday.calls(text, self.who == "friday") or ultron.calls(text, self.who == "ultron")

    def overheard(self, text: str) -> bool:
        """Whether something that woke him by her name turns out to be about the day: "Friday we have a test", or about the film."""
        text = friday.spelt(text)
        if self.wants(text) or self.with_a_job(text):
            return False
        return ultron.opens(text) and not ultron.calls(text, self.who == "ultron") or friday.opens(text) and not self.wants(text) and not friday.calls(text, self.who == "friday", whole=True)

    # ---------- being there ----------
    def clean(self, text: str) -> str:
        """`text` without the name where it only calls whoever is there, as nothing else knows to look past it: "Ultron,
        open Spotify"."""
        if not self.on or self.wants(text):
            return text
        text = friday.clean(text, self._context) if self.who == "friday" else ultron.clean(text)
        return text if re.search(r"\w", text) else self.name  # only the name: whoever is there answers to it

    def _no_sir(self, text: str) -> str:
        """Friday calls nobody sir. What is quoted, such as an email, is left alone."""
        if not self._sir or re.search(r'["\u201c\n]', text):
            return text
        text = self._sir.sub("", text).strip()
        return text[:1].upper() + text[1:]

    def lead(self, reply, busy: bool = False) -> str:
        """A few words in front of what a job on the PC came to, now and then. busy: this is no moment for it."""
        said = reply.spoken.rstrip()
        if not self.on or busy or not said or "?" in said or (reply.details or {}).get("local") not in _JOBS or random.random() >= OTHERS[self.who].LEAD_RATE:
            return ""
        return personality.pick(OTHERS[self.who].LEADS)

    def about(self) -> str:
        """For the prompt of a spoken answer."""
        gone = [OTHERS[who].GONE for who in self._gone()]
        me = [OTHERS[self.who].PERSONA.format(name=self.name, user=self.user, friend=self.friend or "by no name")] if self.on else []
        return "\n\n".join(me + gone)

    def who_else(self) -> str:
        """For the same prompt: that the others exist, and what to do if one of them is asked for."""
        return (f"{self.name}, Friday and Ultron share this job, one at a time, and {self.name if not self.on else self.who.capitalize()} has it now. If the user is asking for another of them "
                "to take over, come back or be used, or for the one who is here to go, in any words, your whole reply must be exactly [[become: friday]], [[become: ultron]] or "
                "[[become: jarvis]]: it then happens at once. Not when they only talk about one of them, about the film, or mean Friday the day.")

    def about_plans(self) -> str:
        """For the prompt that plans jobs and writes emails, which is otherwise left as it is."""
        return "\n\n".join(them.FOR_PLANS for who, them in OTHERS.items() if who == self.who or who in self._gone())

    def _gone(self) -> list[str]:
        return [who for who, at in self._left.items() if self.now() - at < AFTER_SECONDS]
