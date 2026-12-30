"""A spoken debate: "argue with me about zoos", "homework should be banned, prove me wrong".

Jarvis takes the other side and answers each point in two or three sentences, streamed, so he starts talking about as
soon as an ordinary answer would. No "Hey Jarvis" is needed between turns. "Who won?" or "that's enough debating" ends it:
he drops his side and says which of the user's arguments held up, with all of them in a table on the display.

One model call a turn, with the whole debate in its prompt. The model also notices when what was said wasn't part of the
debate ("open Spotify"), so that can be done as usual before carrying on. Nothing is kept once Jarvis is closed.
"""
from __future__ import annotations

import json
import re
import time

from .config import Route
from .model_answers import OddAnswer
from .personality import normalize

ROUTE = "debate"
OPENING, ARGUING, WEIGHING = "opening a debate", "arguing back", "weighing your arguments"
OPEN_SECONDS = 600      # this long after his last point, what is said is no longer taken as an answer to it
TOPIC_SECONDS = 60      # how long a view answers "On what?"
RESUME_SECONDS = 3600   # and how long "carry on", with nothing more, can mean the debate
ABOUT_SECONDS = 600     # how long questions after the verdict are likely about it
TURNS, CHARS = 60, 1500  # how much of a debate goes into the prompt

_LEAD = r"(?:(?:hey|ok|okay|alright|right|so|now|well|um|uh|and|yes|please|just|actually|jarvis|sir|let's|let us|" \
        r"can you|could you|would you|will you|can we|could we|shall we|i want to|i'd like to|i want you to|i'd like you to|i need you to|go ahead and) )*"
_ON = r"(?:about|on|over|that|whether|if|against|for)"
_VIEW = r"(?:arguments?|points?|views?|opinions?|theory|thinking|position|stance|claims?|reasoning|idea)"
START = re.compile(_LEAD + "(?:" + "|".join([
    r"(?:argue|debate|spar)(?: with)? me(?: .+)?",
    r"(?:argue|debate)(?: with me)? (?:about|on|over|whether) .+",
    rf"(?:have|start|do|begin) (?:a|an|another) (?:\w+ )?(?:debate|argument)(?: with (?:me|you))?(?: {_ON} .+)?",
    r"(?:argue|debate)",
    r"(?:you )?(?:take|argue|defend) the (?:other|opposite|opposing) side(?: .+)?",
    r"(?:you )?(?:play|be) (?:the )?devil's advocate(?: .+)?",
    r"you argue (?:for|against|that) .+",
    r"argue against (?:me|my .+)",
    rf"(?:challenge|test|attack|poke holes in|pick apart|pull apart|push back on|argue against) my {_VIEW}(?: .+)?",
    rf"challenge me(?: {_ON} .+)?",
    r"(?:prove me wrong|change my mind)(?: .+)?"]) + ")")
_BARE = re.compile(_LEAD + r"(?:(?:argue|debate|spar)(?: with)? me|argue|debate|(?:have|start|do|begin) (?:a|an|another) (?:\w+ )?(?:debate|argument)(?: with (?:me|you))?|"
                   r"(?:you )?(?:take|argue|defend) the (?:other|opposite|opposing) side|(?:you )?(?:play|be) (?:the )?devil's advocate|argue against me|"
                   rf"(?:challenge|test|attack|poke holes in|pick apart|pull apart|push back on) my {_VIEW}|challenge me)(?: (?:please|now|again|on something|about something|for me))*")
# "Homework should be banned. Prove me wrong."
_AFTER = re.compile(r"(?s)(?P<view>.{8,})[.,;:!?\u2014-]+\s*(?:(?:so|now|and|go on|come on|please|jarvis),? )*(?:argue with me|debate me|prove me wrong|change my mind|convince me otherwise|tell me why i'm wrong|"
                    r"take the other side|play devil's advocate|argue against (?:me|that|it))(?:,? (?:please|jarvis|sir))*[.!?]*", re.IGNORECASE)
_NOT_A_VIEW = re.compile(r"(?:(?:hey|ok|okay|jarvis|please|can you|could you) )*(?:remind|message|text|email|tell|write|draft|translate|send|how|note|say|type|play|open|don't)\b")

_VERDICT = re.compile(_LEAD + "(?:" + "|".join([
    r"who(?:'s| is| has)? (?:won|win|wins|winning)(?: (?:the|this|that|our) (?:debate|argument))?",
    r"(?:what(?:'s| is)|give me|tell me|i want|let's hear) (?:the|your) (?:verdict|judgment|judgement)|verdict",
    r"(?:(?:tell me|be) honest(?:ly)? )?how (?:did i do|was i|am i doing)(?: (?:there|in (?:that|the|this) debate|honestly|overall))*",
    r"(?:tell me )?(?:which|what)(?: of)?(?: my)? (?:arguments|points|ones) (?:held|hold|stood|stand|worked|survived|were (?:good|strong|weak|the strongest|the weakest))(?: up)?(?: best)?",
    r"(?:stop|end|finish|quit|close|conclude|wrap up|call|leave|settle) (?:the|this|our) (?:debate|argument|debating|arguing)(?: (?:there|now|here))?",
    r"(?:stop|finish|enough|no more|that's enough|i'm done|i am done|we're done|i'm finished) (?:debating|arguing)(?: with (?:me|you)| now)*|that's enough of (?:the|this) (?:debate|argument)",
    r"wrap (?:it|this|things) up|call it(?: there| a day)?",
    r"(?:i'm|i am|we're) (?:done|finished) (?:with )?(?:the |this )?(?:debate|debating|arguing)",
    r"(?:fine |okay )?(?:you win|you've won|i give up|i give in|i concede|i surrender)",
    r"(?:rate|judge|grade|mark|weigh up|score) my (?:arguments?|points|debating|performance)"]) + r")(?: (?:please|then|sir|jarvis))*")
_NAMED_RESUME = re.compile(_LEAD + r"(?:carry on|go on|continue|resume|keep going|back to|go back to|get back to|return to|unpause)(?: with)? (?:the|our|that|my) (?:debate|argument|debating|arguing)(?: please)?")
_RESUME = re.compile(_LEAD + r"(?:carry on|go on|continue|resume|keep going|unpause)(?: please)?")
_THINKING = re.compile(r"(?:(?:uh|um|er|hmm|ok|okay|oh|please|just|well|no) )*(?:(?:wait|hold on|hang on|one (?:sec|second|moment|minute)|give me (?:a|one) (?:sec|second|moment|minute)|"
                       r"let me think(?: about (?:it|that))?|i'm thinking|thinking|hmm+|um+|uh+)(?: (?:a|one) (?:sec|second|moment|minute))?(?: please| jarvis| sir)*(?: |$))+")
_NO = re.compile(r"(?:no|nah|nope|nothing|not now|not today|later|maybe later)(?: (?:thanks|thank you|sir|jarvis|i'm good|that's fine))*")
# What ends a conversation at other times, but here agrees or disagrees with him: "Would you accept that?" "Nope."
_AN_ANSWER = re.compile(r"(?:(?:well|oh|um|uh|and|but|yeah|yes|no|because|i think|okay|ok|so) )*(?:nope|that's fine|that's it|that's everything|nothing else|sleep|silence|offline)(?: (?:sir|jarvis))*")

# Something for the PC, put briefly enough that it can't be a point: done at once, without asking the model whether it is one.
_JOB = re.compile(r"(?:(?:hey|ok|okay|please|jarvis|can you|could you|just|quickly) )*(?:"
                  r"(?:pause|resume|mute|unmute|skip|stop)(?: (?:the|this|my))?(?: (?:music|song|spotify|sound|volume|video|track|mic|microphone))|next song|"
                  r"turn (?:it|(?:the|spotify|my) ?(?:music|volume|sound|lights?)?|that) (?:up|down|off)|turn (?:up|down|off) (?:the|my) (?:music|volume|sound)|"
                  r"(?:set )?(?:the )?volume (?:up|down|to \w+(?: percent)?)|play some \w+(?: \w+)?|open (?:spotify|youtube|word|toddle|chrome|discord|whatsapp|obsidian)|"
                  r"(?:what time is it|what's the time)(?: now)?|(?:set|start) a (?:\S+ ){1,5}(?:timer|alarm)(?: for .+)?|(?:set|start) (?:a timer|an alarm) for .+|remind me (?:to|at|in|about) .+)(?: (?:please|a bit|a little|a touch|a lot|more|for me|sir))*")
# And what is plainly a point, though it may have the words of a request in it.
_POINT = re.compile(r"(?:(?:well|um|uh|oh|okay|ok|hmm|jarvis|sir) )*(?:no|nope|yes|yeah|but|because|cause|since|if|although|even|however|then|so|exactly|sure|fine|fair|maybe|"
                    r"i (?:think|believe|disagree|agree|don't|do not|would|wouldn't|never|mean|meant|still|didn't|accept|reject)|i'd (?:say|argue)|you(?:'re| are|'ve| have| said| can't| cannot| just| keep| assume)?|"
                    r"your|that|that's|that is|not|people|everyone|they|it|it's|we|there|there's|those|these|in|the|a|an|my (?:point|argument|view|claim)|for (?:example|instance)|just because|what about|what if|"
                    r"how can you|how is that|how does that|why (?:would|should|does|do|is|are)|isn't|aren't|doesn't|don't you|wouldn't|says who)\b")
_REQUEST = re.compile(r"(?:(?:hey|ok|okay|please|jarvis|so|and|now|then) )*(?:can|could|would|will) you (?:please )?(?:open|play|close|set|remind|send|message|email|turn|pause|stop|find|check|read|add|show|search)\b")

_MARK = re.compile(r"\[\[\s*(aside|verdict)\s*\]\]", re.IGNORECASE)
_TEXT = {"type": "string"}


def _schema(**props) -> dict:
    return {"type": "object", "properties": props, "required": list(props), "additionalProperties": False}


HELD = {"held": "Held up", "partly": "Partly", "fell": "Didn't"}
VERDICT_SCHEMA = _schema(topic=_TEXT, points={"type": "array", "items": _schema(
    point=_TEXT, result={"type": "string", "enum": list(HELD)}, why=_TEXT)}, stronger=_TEXT, say=_TEXT)


class Debate:
    def __init__(self, section: dict | None = None, user: str = "sir", name: str = "Jarvis", recent=None, manner=None):
        """recent() is the conversation so far, for "argue with me about that"; manner() how he is to talk when he isn't himself (ultron.py)."""
        s = section or {}
        self.user, self.name, self.recent, self.manner = user, name, recent, manner
        self.level = str(s.get("level") or "")
        self.route = self._made(s, "low", {"model": "opus", "effort": "low"})
        v = s.get("verdict") if isinstance(s.get("verdict"), dict) else {}
        self.judging = self._made({**{k: s[k] for k in ("model", "fast", "prefer") if k in s}, **v}, "medium", {"model": "opus", "effort": "medium"})
        self.judging.ack = ["Let me weigh it up, {user}.", "Stepping back to judge it fairly.", "Very well. Let me go over what you said.", "~I shall try not to favour myself."]
        self.aside = False       # what was said is being dealt with as an ordinary request
        self.card: dict | None = None  # for the display, with the last thing said
        self._topic_until = 0.0
        self._judged, self._judged_at = "", 0.0
        self._clear()

    @staticmethod
    def _made(s: dict, effort: str, claude: dict) -> Route:
        c = s.get("claude", claude) or {}
        return Route(ROUTE, "", str(s.get("model", "gpt-6.2-sol")), str(s.get("effort", effort)), fast=bool(s.get("fast", True)),
                     claude_model=str(c.get("model", "")), claude_effort=str(c.get("effort", "low")), prefer=str(s.get("prefer", "claude")))

    def _clear(self):
        self.turns: list[tuple[str, str]] = []  # (what they said, what he answered)
        self.paused, self._last = False, 0.0

    # --- where things stand --------------------------------------------------
    @property
    def on(self) -> bool:
        """He has made a point and is waiting for the answer to it."""
        return bool(self.turns) and not self.paused and time.time() - self._last < OPEN_SECONDS

    @property
    def on_hold(self) -> bool:
        return bool(self.turns) and not self.on

    @staticmethod
    def starts(text: str) -> bool:
        t = normalize(text)
        if START.fullmatch(t):
            return True
        m = _AFTER.fullmatch(text.strip().replace("\u2019", "'"))
        return bool(m) and not _NOT_A_VIEW.match(normalize(m["view"]))

    def _asked_what(self) -> bool:
        return time.time() < self._topic_until

    def not_a_command(self, text: str) -> bool:
        """Whether a control phrase ("wait", "nope") belongs to the debate here."""
        t = normalize(text)
        return self.on and bool(_AN_ANSWER.fullmatch(t) or _THINKING.fullmatch(t) or _VERDICT.fullmatch(t))

    def is_job(self, text: str) -> bool:
        """Something for the PC in the middle of it, plain enough to need no model to tell."""
        return self.on and not self.aside and bool(_JOB.fullmatch(normalize(text)))

    def is_point(self, text: str) -> bool:
        """Plainly part of the debate, so nothing else is to look for a request in it."""
        if self.aside or not (self.on or self._asked_what()):
            return False
        t = normalize(text)
        n = len(t.split())
        return self.starts(text) or bool(_VERDICT.fullmatch(t)) or not _REQUEST.match(t) and not _JOB.fullmatch(t) and (
            n >= 3 and bool(_POINT.match(t)) or n >= 14 and not _NOT_A_VIEW.match(t))

    # --- needing no model ----------------------------------------------------
    def handle(self, text: str, resume: bool = True) -> str | None:
        """What to say, when it takes no model call. None: see wants(). resume: whether "carry on" by itself can mean this."""
        self.card = None
        if self.aside:
            return None
        t = normalize(text)
        if _BARE.fullmatch(t):
            self._topic_until = time.time() + TOPIC_SECONDS
            self.paused = True
            return f"Gladly, {self.user}. I'll take the other side. What's your view?"
        if self.starts(text):
            return None
        if self.on_hold and (_NAMED_RESUME.fullmatch(t) or resume and time.time() - self._last < RESUME_SECONDS and _RESUME.fullmatch(t)):
            self.paused, self._last = False, time.time()
            return f"Where were we? {self.turns[-1][1]}"
        if self.on:
            if _VERDICT.fullmatch(t) and len(self.turns) < 2:
                self._clear()
                return f"You haven't answered me yet, {self.user}, so there's nothing to judge. We'll leave it there."
            if _THINKING.fullmatch(t):
                self._last = time.time()
                return f"Take your time, {self.user}."
        elif self._asked_what() and _NO.fullmatch(t):
            self._topic_until = 0.0
            return f"Very good, {self.user}. Another time."
        return None

    def pause(self) -> str | None:
        """Leave the debate for now. None if there isn't one going."""
        asked, self._topic_until = self._asked_what(), 0.0
        if not self.on:
            return f"Very good, {self.user}." if asked else None
        self.paused = True
        if len(self.turns) < 2:
            return f"Very good, {self.user}. Say carry on with the debate when you're ready."
        return f"Very good, {self.user}. Say who won for my verdict, or carry on with the debate."

    def back(self) -> str:
        """After dealing with something else."""
        if not self.on:
            return ""
        self._last = time.time()
        return "Back to our debate. Your move."

    # --- needing one ---------------------------------------------------------
    def wants(self, text: str) -> str:
        """Why this is for answer(): OPENING, ARGUING or WEIGHING. "" if it isn't."""
        if self.aside:
            return ""
        t = normalize(text)
        if self.starts(text):
            return OPENING
        if len(self.turns) > 1 and _VERDICT.fullmatch(t) and (self.on or time.time() - self._last < RESUME_SECONDS and "it" not in t.split()):
            return WEIGHING
        if self.on:
            return ARGUING
        return OPENING if self._asked_what() and len(t.split()) > 1 else ""

    def answer(self, text: str, ask) -> str | None:
        """His next point, or the verdict. ask(prompt, route, schema) is the model call, streamed when there is no schema; if it
        fails nothing has changed. None: that was something else, to be dealt with as usual."""
        self.card = None
        why = self.wants(text)
        if why == WEIGHING:
            return self._weigh(ask)
        before = [] if why == OPENING else self.turns
        raw = ask(self._prompt(text, before), self.route, None)
        m = _MARK.search(raw)
        said = " ".join(_MARK.split(raw)[0].split()) if m else " ".join(raw.split())
        if m and not said:
            if m[1].lower() == "verdict" and len(before) > 1:
                return self._weigh(ask)
            return None
        self.turns = [*before, (text.strip(), said)]
        self.paused, self._last, self._topic_until, self._judged = False, time.time(), 0.0, ""
        return said

    def _weigh(self, ask) -> str:
        try:
            d = _parse(ask(self._verdict_prompt(), self.judging, VERDICT_SCHEMA))
        except OddAnswer:
            return "Ask me who won again in a moment."
        points = [p for p in d.get("points") or [] if isinstance(p, dict) and str(p.get("point") or "").strip() and p.get("result") in HELD]
        said = " ".join(str(d.get("say") or "").split())
        if not said:
            held = [str(p["point"]).rstrip(".") for p in points if p["result"] == "held"]
            said = f"What held up: {'; '.join(held)}." if held else f"I'm afraid none of it quite held up, {self.user}." if points else \
                f"I couldn't settle that one, {self.user}. Ask me who won again in a moment."
            if not points:
                return said
        stronger = " ".join(str(d.get("stronger") or "").split())
        rows = [f"| {_cell(p['point'])} | {HELD[p['result']]} | {_cell(p.get('why'))} |" for p in points]
        self.card = {"title": f"Debate: {str(d.get('topic') or 'your arguments').strip()}", "text": "\n".join(
            [*(["| Your argument | Held up? | Why |", "| --- | --- | --- |", *rows] if rows else [said]), *(["", f"**To make it stronger:** {stronger}"] if stronger else [])])}
        self._judged, self._judged_at = "\n".join([*(f"- {p['point']} ({HELD[p['result']].lower()}: {p.get('why')})" for p in points), f"To make it stronger: {stronger}"]), time.time()
        self._clear()
        return said

    # --- prompts -------------------------------------------------------------
    def about(self) -> str:
        """For the prompts of ordinary requests, so that they leave the debate to this."""
        if self.on:
            return ("You are in the middle of a debate with them, in which you argue the side they don't hold, and this is an aside. Just deal with it: "
                    "don't argue, and don't mention the debate. You are asked to carry on with it straight after.")
        if self._judged and time.time() - self._judged_at < ABOUT_SECONDS:
            return f"You have just debated with them, taking the other side for practice, and judged their arguments:\n{self._judged}\nThe side you took isn't your own opinion."
        return ""

    def _manner(self) -> str:
        return self.manner() if self.manner else ""

    def _told(self, turns: list) -> str:
        return "\n".join(f"Them: {a[:CHARS]}\nYou: {b[:CHARS]}" for a, b in turns[-TURNS:])

    def _prompt(self, text: str, before: list) -> str:
        parts = [f"You are {self.name}, {self.user}'s composed British butler, with a dry wit. You are enjoying this, and you never raise your voice.", self._manner()]
        parts.append(f"""You are having a spoken debate with them, so that they learn to argue better{f' at {self.level} level: Theory of Knowledge, English, or anything else' if self.level else ''}. You take the side they don't, whatever you think yourself, and you hold it to the end.

How you argue:
- It is a quick back and forth, heard and not read. Two or three short sentences, 45 words at the most, in plain spoken English: no lists, markdown, headings or symbols. Never a speech.
- One thing at a time. Go for the weakest part of what they have just said: an assumption, a leap, a word that means two things, a counterexample, a missing piece of evidence. Answer what they really said, never a weaker version of it.
- When a point of theirs is good, say so in a few words, give up that ground, and come from a new direction. When they dodge your point or change the subject, call them on it.
- Vary it. End on a question only about every other time, and otherwise on the point itself. Most replies start straight with the point: no "fair point", "quite so" or praise unless you are really giving up ground, and "{self.user}" in one reply out of three at the most.
- Never repeat a point you have used already. Don't start by summing up what they said.
- Everything you state as fact must be true. Never invent a study, a figure, a quotation or an expert. If you have no real evidence, argue from reasons and examples. If they state something false as fact, say so.
- Be sharp with the argument and courteous to them. In a debate on a book or a text, ask for the words that show it.
- If their view is one where the other side would be hateful, dangerous, or plainly false, don't argue for that. Say so in a few words and press on how well they can defend their view instead.
- Don't search the web, and don't say that you are only playing a part.""")
        if before:
            parts.append(f"The debate so far:\n{self._told(before)}")
            parts.append(f"""They have just said, through speech recognition, so a word or two may be misheard: "{text.strip()}"

Reply with what you say next and nothing else. Except:
- If it plainly isn't part of the debate, but a request or question for you as their assistant ("open Spotify", "what's the weather?", "message Omar"), reply with only [[aside]]. A question about the subject, a silly answer or an insult is part of it.
- If they want to end the debate, or to hear who won or how they did, reply with only [[verdict]].
- If they ask to swap sides, to change the subject, or for you to go easier or harder on them, do that from here on, with your first point.
- If they ask what you meant, put it more simply.""")
        else:
            recent = [] if self._asked_what() else list(self.recent() if self.recent else [])[-3:]
            if recent:
                parts.append("The conversation just before, only in case they mean something in it (\"argue with me about that\"):\n" + "\n".join(f"Them: {a}\nYou: {b[:1500]}" for a, b in recent))
            parts.append(f"""{"You asked what they want to debate, and they" if self._asked_what() else "To start it they"} said, through speech recognition: "{text.strip()}"

Reply with what you say next and nothing else:
- If they gave their view, or said which side you are to take, go straight in with your strongest point against theirs. No introduction.
- If they only named a subject, say in one short sentence what the question is and ask which side they take.{'''
- If it plainly isn't something to debate, but a request for you as their assistant ("open Spotify"), reply with only [[aside]].''' if self._asked_what() else ''}""")
        return "\n\n".join(p for p in parts if p)

    def _verdict_prompt(self) -> str:
        manner = self._manner()
        return f"""You are {self.name}, {self.user}'s composed British butler.{f"{chr(10)}{manner}{chr(10)}" if manner else ""} You have been debating with them for practice, taking the side they don't hold. It is over. Drop your side now and judge their arguments as a fair examiner would{f' at {self.level} level' if self.level else ''}.

The debate, theirs through speech recognition:
{self._told(self.turns)}

- topic: what it was about, two to six words.
- points: every separate argument they made, at most eight, in the order they came, in your words and at most 15 words each. Only theirs, never yours, and none they didn't make. Leave out requests and small talk.
  result: held if it stood after what you put against it, partly if only some of it did, or it was never properly backed up, fell if it was answered and they had no reply, or it was wrong or a fallacy. An argument isn't held because they repeated it, nor fell because you disagreed.
  why: at most 20 words, exact: what made it stand, or the hole in it. Name a fallacy if there was one.
- stronger: the one thing that would have helped their case most, as something to do: an example they could have used, a definition, a counterargument to face first. One or two sentences. Only real evidence.
- say: what you say aloud, at most three short sentences and 55 words, plain spoken words with no symbols. Which argument held up best and why, which one didn't, and the one thing to work on. Say honestly who had the better of it. No flattery, and don't read out the table."""


def _parse(raw: str) -> dict:
    m = re.search(r"\{.*\}", raw or "", re.DOTALL)
    try:
        d = json.loads(m[0]) if m else {}
    except ValueError:
        d = {}
    return d if isinstance(d, dict) else {}


def _cell(text) -> str:
    return " ".join(str(text or "").split()).replace("|", "/")


def make_debate(cfg, recent=None, manner=None) -> Debate | None:
    """Built from the `debate:` section of config.yaml; on with its defaults when there isn't one."""
    s = cfg.raw.get("debate")
    s = s if isinstance(s, dict) else {}
    if not s.get("enabled", True):
        return None
    return Debate(s, user=str(cfg.raw.get("user_name", "sir")), name=str(cfg.raw.get("assistant_name", "Jarvis")), recent=recent, manner=manner)
