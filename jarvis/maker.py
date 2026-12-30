"""Finished files from one request: "make me slides about the water cycle", "turn these notes into a Word document", "go through these invoices and
put them in a spreadsheet", "compare three dryers and write it up". Then "open it", "make it shorter", "add a slide about costs", "turn it into
slides", "make it a PDF".

The work is in making/ (write.py says how it goes about it). Here is what the user says and hears. It is done in the background, one at a time.
He asks nothing on the way: what he had to assume, and what the user should check, he says at the end. A new file every time, never over an old
one, and nothing is sent anywhere. The files given are only read.

make() is the same work for another part of him that has a bigger job in hand (it waits until the file is there).
"""
from __future__ import annotations

import re
import sys
import tempfile
import time
from datetime import datetime, timedelta
from pathlib import Path

from . import failures
from . import file_io
from .request_words import PDF, after_preface
from .background import Background
from .codex_backend import CodexError
from .conversation import unkept
from .files import usual_folders
from .given_files import find, shared_file
from .making.sources import KINDS as READ
from .making.write import LOOKUPS, MOST_FILES, Stopped, Writer

MINUTES, PLAN_LIMIT, ASK_FILES = 12, 90, 60
QUEUE = 5
SURE_SECONDS, ABOUT_SECONDS = 120, 60
RECENT = timedelta(minutes=30)     # how long "make it shorter" is about the last one
KEPT = timedelta(days=7)           # how long "open the slides I had you make" finds it
CALLED = {"document": "document", "slides": "slides", "sheet": "spreadsheet", "form": "form", "translation": "translation"}
TRIES = 2

# ---------- what is said ----------
_POLITE = re.compile(r"^(?:(?:hey|ok|okay|so|and|now|then|please|jarvis|sir|just|alright|right|can you|could you|would you|will you|i want you to|i'd like you to|i need you to|"
                     r"go ahead and)[,.!]? )+|(?:,? (?:please|jarvis|sir|thanks|thank you|for me))+$", re.I)
_LATER = re.compile(r"[, ]+(?:and |then )?(?:have (?:it|them|that) ready(?: (?:for me|when .+|by .+))?|(?:let me know|tell me) when (?:it's|it is|they're|you're) (?:done|ready|finished)|"
                    r"(?:while|whilst) (?:i|i'm) .{2,40}|in the background|take your time)$", re.I)
_SLIDES = r"(?:(?:power ?point|google) )?(?:slides|slide ?(?:show|deck)|presentation|deck)|power ?point"
_SHEET = r"(?:excel |google )?(?:spread ?sheet|work ?book)|excel(?: (?:sheet|file|table))?"
_WORD = r"(?:word|written) (?:doc(?:ument)?|file)|word doc(?:ument)?|document|doc"
_PAPER = r"report|hand ?out|leaflet|fact ?sheet|brief(?:ing paper)?|white ?paper|proposal|write[- ]up|cover letter|cv|résumé|resume|one[- ]pager|study guide|revision (?:sheet|guide|notes)|cheat ?sheet|user guide|manual"
_ADJ = r"(?:(?:quick|short|simple|proper|full|nice|good|new|detailed|brief|long|little|basic|professional|one[- ]page|two[- ]page|(?:\d+|ten|five|six|seven|eight|twelve|fifteen|twenty|three|four)[- ](?:page|slide|minute|word)s?) )*"
_KIND = rf"(?P<slides>{_SLIDES})|(?P<sheet>{_SHEET})|(?P<document>{_WORD}|{_PAPER})"
_MADE = r"(?:make|create|build|prepare|put together|draw up|produce|generate|write(?: up)?|draft|knock up)"
_MAKE = re.compile(rf"(?:{_MADE}|get me|do me|i(?:'ll| will)? (?:need|want)|i'd like)(?: me| us)?(?: up)? (?:an? |some |the |my )?(?:set of )?{_ADJ}(?P<what>(?:[\w'-]+ ){{0,3}}?)(?:{_KIND})s?(?P<rest>(?:[,:]? .+)?)", re.I)
_TURN = re.compile(rf"(?:turn|make|convert|change|put|get|write up|type up|summari[sz]e|organi[sz]e|collect|gather) (?P<src>.+?) (?:up )?(?:in ?to|as|in) (?:an? |some |the |my )?{_ADJ}(?:{_KIND})s?(?P<rest>(?:[,:]? .+)?)", re.I)
_PILE = re.compile(r"(?:go|look|read|work) through (?P<src>.+?)(?:,? (?:and|then|to) (?P<rest>.+))", re.I)
_WRITE_UP = re.compile(rf"(?P<topic>(?:compare|research|look into|find(?: out)?|investigate|work out|plan) .+?),? (?:and |then )+(?:{_MADE}|put|turn)(?: (?:me|it|that|them|the results?|what you find|everything))*(?: up)?(?: in(?:to)?| as)? (?:an? |the )?{_ADJ}(?:{_KIND})s?", re.I)
_AS_ONE = re.compile(rf"(?:{_MADE}|plan|outline) (?:me |us )?(?P<topic>(?:an? |my |the )?.+?),? (?:as|in) an? (?:new )?{_ADJ}(?:{_KIND})", re.I)
_FROM = re.compile(r"(?:^|.*?\s)(?:from|out of|of|using|based on|with|on) (?P<src>(?:this|these|those|my|the|all|everything in|[A-Za-z]:[\\/]|[~/]).*)", re.I)
_FILES = r"(?:files?|folders?|documents?|docs?|pdfs?|notes|slides?|presentations?|photos?|pictures?|scans?|images?|invoices?|receipts?|statements?|papers?|articles?|essays?|cvs?|résumés?|resumes?|forms?|reports?|spreadsheets?|sheets?|contracts?|letters?|pages?|bills?|quotes?|surveys?|applications?|recordings?|chapters?|lessons?|handouts?|worksheets?|transcripts?|minutes)"
_THESE = re.compile(rf"(?:all )?(?:(?:of )?(?:this|these|those|that|the (?:selected|highlighted|open))(?: (?:\w+ )?{_FILES})?|(?:the )?(?:\w+ )?{_FILES} (?:here|(?:that )?i(?:'ve| have)? (?:selected|highlighted|got open))|(?:this|that) one|it)", re.I)
_MINE = re.compile(rf"(?:all |all of |everything in )?(?:my|the) (?:.+? )?(?:{_FILES}|downloads|desktop)(?: (?:in|on|from|inside|called|about) .+)?|everything in .+", re.I)
_SAID = re.compile(r"(?:that|this|it|what you(?:'ve| have)? (?:just )?(?:said|told me|found|wrote)|your (?:last )?answer|this conversation|what we(?:'ve| have)? (?:just )?(?:said|talked about|discussed))", re.I)
_RESEARCH = re.compile(r"(?:the|that|your|my|this) (?:last |latest )?(?:research|findings)(?: (?:report|results?))?|what you (?:found|looked up)", re.I)

_BLANK = r"(?:form|application(?: form)?|questionnaire|survey|paperwork|registration|worksheet)"
_FORM = re.compile(r"(?P<do>fill|complete)(?: in| out| up)? (?P<form>(?:this|that|it|the|my|a|an)(?: (?!(?:in|out)$).*?)?)(?: in| out)?(?: (?:with|using|from|out of|based on) (?P<src>.+))?", re.I)
_OF_THEM = re.compile(r"(?:my (?:own )?(?:details|info(?:rmation)?|data|particulars)|what you know(?: about me)?|everything you know(?: about me)?)", re.I)

_IT = r"(?:it|that|them|this|those)"
_THING = rf"(?:(?:the|that|this|my|those|these) (?:new |last )?(?:(?:{_SLIDES}|{_SHEET}|{_WORD}|{_PAPER}|file|form|translation)s?|speaker notes))"
_OPEN = re.compile(rf"(?:open|show me|show|bring up|pull up|let me see|let's see)(?: up)? (?P<it>{_IT}|{_THING})(?: up)?(?: (?:you|i had you) (?:just )?(?:made|make|wrote|write))?", re.I)
_WHERE = re.compile(rf"where(?:'s| is| are| did you (?:put|save)) (?P<it>{_IT}|{_THING})(?: (?:saved|kept))?", re.I)
_STATUS = re.compile(rf"(?:how(?:'s| is| are)|is|are|what about) (?P<it>{_IT}|{_THING})(?: (?:going|coming(?: along| on)?|doing|getting on|done|ready|finished|yet))+", re.I)
_CANCEL = re.compile(rf"(?:stop|cancel|forget|drop|never mind|scrap)(?: (?:making|working on|writing|about))? (?P<it>{_THING})", re.I)
_AGAIN = re.compile(rf"(?:try|do|make|start) (?P<it>{_THING}) again", re.I)
_CHECK = re.compile(r"what (?:do i (?:need|have) to (?:check|fill in|do)|(?:should|must) i check|(?:did you|have you) (?:assume|assumed|leave out|left out)|needs? checking)(?: (?:in|on|with) (?:it|that|them))?", re.I)
_CHANGE = re.compile(
    rf"(?:make {_IT} (?P<how>(?:a (?:bit|little|lot) |much |even )?(?:short|long|simpl|more |less |fewer |clear|formal|friendl|brief|two |one |three |\d|in (?!my|the)|easier|sound).*)|"
    rf"(?:shorten|lengthen|simplify|expand|translate|rewrite|reword|tighten|trim) (?:{_IT}|{_THING})(?: (?:in|to|into|so|by|for|with|as|a|and|down|up|from|using)\b.*)?|"
    r"(?:add|insert|put in|include) (?:an?|another|some|more|two|three|my|the) (?:.+? )?(?:slides?|sections?|paragraphs?|columns?|rows?|tables?|charts?|graphs?|pages?|headings?|summary|conclusion|introduction|quotes?|pictures?|notes?)\b.*|"
    r"(?:take out|remove|drop|cut|delete|get rid of|leave out|change|fix|move|swap|split|merge|replace|update|redo) (?:the |that )?(?:.+? )?(?:slides?|sections?|paragraphs?|columns?|rows?|tables?|charts?|pages?|headings?|title|intro(?:duction)?|conclusion|summary|sources?|pictures?)\b.*)", re.I)
_CONVERT = re.compile(rf"(?:turn|make|convert|save|export|give me|get me|i (?:want|need)) (?P<it>{_IT}|{_THING}) (?:(?:in ?to|as|to) )?(?:an? |some )?(?:(?P<pdf>pdf)|{_KIND})s?(?: (?:instead|too|as well))?", re.I)
_NOT_A_TOPIC = re.compile(r"(?:what|who|when|where|why|how(?= (?:is|are|was|do|does|did|can|could|long|much|many|about|old|far|come|to)\b|'s|$)|no|nope|never|cancel|stop|play|pause|skip|open|close|tell|turn|set|nothing|forget|remind|email|e-mail|text|message|send|call|add|put|remember|note|show|find|search|look|start|"
                          r"go|come|wake|good (?:night|morning|evening)|goodbye|bye|thanks|thank|cheers|yes|yeah|yep|ok|okay|sure|wait|hold on|hang on|sorry|never mind|is|are|do|does|did|can|could|should|will|would|have|has|am|"
                          r"i'm|i am|i'll|i don't|don't|let's|make|create|give|get|take|read|write|draw|move|delete|undo|mute|be quiet|shut)\b", re.I)
_ELSEWHERE = re.compile(r"\b(?:downloads|desktop|folders?|songs?|tracks?|playlist|albums?|e-?mails?|messages?|calendar|reminders?|website|web ?page|tabs?|windows?|browser|wallpaper|obsidian|vault)\b|\b(?:to|in|from|on|of|into) my\b(?! (?:talk|presentation|document|report)$)|"
                        r"\b(?:to|in|from|into) (?:the|his|her|their|our) (?!(?:start|end|top|bottom|middle|beginning|front|back|left|right|first|last|second|third|title|intro\w*|conclusion|summary|table|slides?|document|report|presentation|sheet|spreadsheet)\b)|"
                        r"\bnotes? (?:to my notes|that)\b", re.I)  # "add a row to my budget spreadsheet" isn't about the file he has just made
_TOPIC = re.compile(r"[,:]? ?(?:for me )?(?:about|on|of|for|to|that|which|with|from|comparing|explaining|showing|listing|describing|to help|using|based|out of|called|and|so|where|saying|telling|covering|in|we|i) ?.+|[,:] ?.+", re.I)
_OTHER = re.compile(r"\b(?:to[- ]?do|reminder|note to self|alarm|playlist|vault|skill|pipeline)\b", re.I)


def _plain(text: str) -> str:
    t, was = re.sub(r"\s+", " ", text.replace("’", "'")).strip(" .!?,"), None
    while t != was:
        was, t = t, _LATER.sub("", _POLITE.sub("", t)).strip(" .!?,")
    return t


_TRANSLATE = re.compile(r"translate (?:this|that|the|my|these|those) (?:whole |entire |open |selected )?"
                        rf"(?:word(?: doc(?:ument)?| file)?|docx?|document|file|{PDF}(?: file| document)?|pptx?|power ?point(?: presentation| file| slides)?|presentation|slides|slide deck)"
                        r" (?:in|to|into) (?P<language>[a-z]+)", re.I)


def language(text: str) -> str:
    """Only a whole request about a file. 'Translate this' is still about the selection."""
    m = _TRANSLATE.fullmatch(_plain(after_preface(text)))
    if not m:
        return ""
    from .between import CODES, OTHERS

    name = m["language"].lower()
    return name.title() if name in CODES or name in OTHERS else ""


def _which(m) -> str:
    g = m.groupdict()
    return next((k for k in CALLED if g.get(k)), "")


def understand(text: str) -> tuple[str, str, str] | None:
    """(kind or "", what it is to be made from as it was said or "", the topic or "") if `text` asks for a file to be made, else None.
    What is meant by the user's own files is looked for later; a request with several other steps is left for the planner."""
    t = _plain(text)
    if not t or len(t) > 1500 or _OTHER.search(t[:60]):
        return None
    m = _TURN.fullmatch(t)
    if m and not (re.match(r"(?:put|get|change|collect|gather)\b", t, re.I) and re.search(r"\b(?:in|into|as) (?:the|my) [^,]*$", t[m.start("src"):m.end() - len(m["rest"])], re.I)):  # "put these in my documents" is a folder
        src = m["src"]
        if _THESE.fullmatch(src) or _MINE.fullmatch(src) or _SAID.fullmatch(src) or _RESEARCH.fullmatch(src):
            return _which(m), src, m["rest"].strip(" ,:")
    if m := _PILE.fullmatch(t):
        if _THESE.fullmatch(m["src"]) or _MINE.fullmatch(m["src"]):
            rest, made = m["rest"], re.search(rf"\b(?:{_KIND})s?\b", m["rest"], re.I)
            if not made and (re.fullmatch(r"(?:this|that|it|the|my)(?: \w+)?", m["src"], re.I) and not re.search(r"(?:s|folder|downloads|desktop)$", m["src"].replace("this", ""), re.I) or
                             re.search(r"\b(?:biggest|largest|smallest|newest|oldest|latest)\b", rest, re.I)):
                return None  # one thing to read and tell about is an answer, not a file
            if made or re.match(r"(?:pull|pick|take|get|list|find|write|make|collect|gather|summari[sz]e|note|extract|tell me)\b", rest, re.I):
                if re.search(r"\b(?:rename|move|delete|sort|email|send)\b", rest, re.I):
                    return None
                return (_which(made) if made else ""), m["src"], rest
    if m := _WRITE_UP.fullmatch(t):
        return _which(m), "", m["topic"]
    if (m := _AS_ONE.fullmatch(t)) and not re.search(r"\b(?:folder|copy|back ?up|shortcut|version|email|message|table|row|column|cell|page|files?|these|those|this|that|it|them)\b", m["topic"].split(" about ")[0], re.I):
        return _which(m), "", m["topic"]
    if m := _MAKE.fullmatch(t):
        rest = m["rest"]
        if re.match(r"(?:get|do|i\b)", t, re.I) and not re.match(r"(?:get me|do me|i(?:'ll| will)? (?:need|want)|i'd like)(?: up)? (?:an?|some|\d+|two|three|four|five|six|seven|eight|ten|twelve)\b|(?:get me|i(?:'ll| will)? (?:need|want)|i'd like) (?!the\b|my\b)", t, re.I):
            return None  # "get me the report" is one there is already
        if re.search(r"\b(?:about|for|of|on|from|to|in|with|that|this|these|those)\b", m["what"], re.I):
            return None  # "write a note about the presentation"
        if re.fullmatch(r",? ?(?:on|in|to) (?:my|the) (?:desktop|documents|downloads|[\w' ]{1,30} folder)", rest, re.I):
            return None  # an empty one there, with nothing said of what goes in it
        if rest and not _TOPIC.fullmatch(rest.strip()):
            return None
        if re.search(r"\b(?:folder|copy|back ?up|shortcut|list of my|version)\b|\b(?:in|to|on|from|into)(?: the| my)? ?$", m["what"], re.I) or re.match(r" (?:called|named) ", rest) and " in " in rest and not _FROM.match(rest):
            return None
        f = _FROM.match(rest)
        src = re.split(r",? (?:and|so|that|which|for|about|to|with) ", f["src"], maxsplit=1)[0].strip(" ,") if f else ""
        src = src if src and (_THESE.fullmatch(src) or _MINE.fullmatch(src) or _RESEARCH.fullmatch(src) or re.match(r"[A-Za-z]:[\\/]|[~/]", src)) else ""
        if src and re.search(rf"\b(?:for|to|on) {re.escape(src)}", rest) and not re.search(rf"\b(?:from|using|out of|based on|with) {re.escape(src)}", rest) and not re.search(rf"\b{_FILES}\b", src, re.I):
            src = ""
        return _which(m), src, f"{m['what']}{rest}".strip(" ,:")
    return None


def _many(n: int, one: str) -> str:
    return f"{n} {one}{'' if n == 1 else 's'}"


class Maker(Background):
    NAME, NOUN, START = "making", "what I'm making", {"at": ""}

    def __init__(self, writer: Writer | None, *, path: Path | None = None, user: str = "sir", files=None, opener=None, selected=lambda: [], research=lambda: None, talk=lambda: [], used=lambda: 0.0,
                 plan: str = "ChatGPT or Claude", quiet_from="23:00", quiet_until="07:00", now=datetime.now, clock=time.time, pdf=None, speaker_notes=True):
        """writer does the work. files: files.Files, to find what is meant by name. selected: the files and folders the user has picked in the window in front.
        research: the last research job, or None. talk: the last few (said, answered). used: percent of the plan used. pdf(path, to) makes a PDF of one."""
        super().__init__(path=path, user=user, quiet_from=quiet_from, quiet_until=quiet_until, now=now)
        self.jobs = [j for j in self.jobs if "request" in j]
        self.writer, self.files, self.opener, self.selected, self.research, self.talk, self.used, self.plan, self.clock, self.pdf = writer, files, opener, selected, research, talk, used, plan, clock, pdf
        self._sure: tuple | None = None     # (job, until): "Shall I?" was asked
        self._topic: tuple | None = None    # (kind, until): "What about?" was
        self.finished = lambda path, how, of: None  # told of each file he has written; how and of: what was to change, and in which one. Set by Brain (taste.py)
        self._mine = False                  # the last thing said was about what he made, so "it" is that
        self.speaker_notes, self.runner, self.practice = speaker_notes, None, lambda: None

    # ---------- by voice ----------
    def handle(self, text: str, here: bool = True, busy: bool = False) -> str | None:
        """What to say if `text` is about making a file, or about one he has made, else None. here: the user is at this computer.
        busy: something else has been asked since, which is what a "yes" is for."""
        self.card = None
        t, now = _plain(text), self.clock()
        sure, self._sure = self._sure, None
        topic, self._topic = self._topic, None
        mine, self._mine = self._mine, False
        said = self._answer(text, t, here, sure if sure and now < sure[1] and not busy else None, topic if topic and now < topic[1] and not busy else None, mine and not busy)
        self._mine = bool(said)
        return said

    def _answer(self, text, t, here, sure, topic, mine) -> str | None:
        if sure:
            from .actions.runner import confirm_reply

            answer = confirm_reply(text)
            if answer == "yes":
                return self._add(sure[0])
            if answer == "no":
                return f"Very good, {self.user}. I've left it."
        if language(t):
            return self.start(text, "translation", "", "", here=here)
        if "speaker" in t.lower() or "presenter" in t.lower():
            from .making import speaker_notes

            if request := speaker_notes.asked(text):
                return speaker_notes.begin(self, text, request, here)
        last = self._last(mine)
        for asks, do in ((_OPEN, lambda j: self._open(j, here)), (_WHERE, self._whereabouts), (_STATUS, lambda j: self._status(j)), (_CANCEL, lambda j: self.cancel(j)), (_AGAIN, self._try_again)):
            m = asks.fullmatch(t)
            if m:
                job = self._meant(m["it"], mine)
                if job and job.get("kind") == "speaker_notes":
                    if not here or not self.notes_here():
                        return "Ask me at the computer where you selected your PowerPoint."
                    said = do(job)
                    return unkept(said) if said else None
                return do(job) if job else None
        if last and _CHECK.fullmatch(t):
            return self._to_check(last)
        m = _CONVERT.fullmatch(t)
        if m and (job := self._meant(m["it"], mine)) and job["state"] == "done" and job.get("made"):
            if m["pdf"]:
                return self._as_pdf(job, here)
            if _which(m) != job["kind"]:
                return self._begin(f"Turn this into {'a ' if _which(m) != 'slides' else ''}{CALLED[_which(m)]}, keeping what matters: {job['title']}", _which(m), [job["files"][0]], text)
        if last and last["state"] == "done" and last.get("made") and _CHANGE.fullmatch(t) and not _ELSEWHERE.search(t.split(" about ")[0]) and self._age(last) < RECENT:
            return self.change(t, last)
        if (m := _FORM.fullmatch(t)) and (said := self._form(text, m, here)):
            return said
        got = understand(text)
        if got:
            return self.start(text, *got, here=here)
        if topic and len(t.split()) <= 60 and not _NOT_A_TOPIC.match(t):
            return self.start(f"Make {'a ' if topic[0] != 'slides' else ''}{CALLED[topic[0]]} about {t}", topic[0], "", t, here=here)
        return None

    def decline(self) -> str | None:
        """ "Never mind" to a question of his. None if nothing was asked."""
        asked = [x for x in (self._sure, self._topic) if x and self.clock() < x[1]]
        self._sure = self._topic = None
        return f"Very good, {self.user}." if asked else None

    def act(self, kind: str, request: str, where: str = "", here: bool = True) -> str:
        """The planner's `make_file` action. request: what to make, in full. where: the files to work from, as the user said it."""
        self.card = None
        kind = {"word": "document", "report": "document", "powerpoint": "slides", "presentation": "slides", "excel": "sheet", "spreadsheet": "sheet"}.get(kind.strip().lower(), kind.strip().lower())
        said = self.start(request, kind if kind in CALLED else "", where.strip(), request, here=here)
        self._mine = True
        return said

    def start(self, request: str, kind: str, src: str, topic: str, *, here: bool = True) -> str:
        """Begin on it. request: the user's own words, which is what the work goes by."""
        if self.writer is None:
            return f"I need ChatGPT or Claude for that, {self.user}, and neither is set up."
        if kind == "translation":
            paths = [Path(p) for p in self.selected()] if here else []
            if not language(request) or len(paths) != 1 or not paths[0].is_file() or paths[0].suffix.lower() not in (".docx", ".pptx", ".pdf"):
                return f"Open or select one saved Word document, PowerPoint presentation or PDF on this computer first, {self.user}."
            return self._begin(request, kind, paths, request)
        paths, texts = [], []
        if kind == "form":  # the form, then what has the answers
            for one in filter(None, (x.strip() for x in src.split(";"))):
                if paths and _OF_THEM.fullmatch(one):
                    continue
                more, said, problem = self._given(one, here)
                if problem:
                    return problem
                paths, texts = [*paths, *more], [*texts, *said]
            if not paths or Path(paths[0]).suffix.lower() not in (".pdf", ".docx"):
                return f"I can fill in PDF and Word forms, {self.user}. Select the form in its folder, then ask me again."
        elif src:
            paths, texts, problem = self._given(src, here)
            if problem:
                return problem
        elif not topic.strip():
            self._topic = (kind or "document", self.clock() + ABOUT_SECONDS)
            return f"What should {'they' if kind == 'slides' else 'it'} be about, {self.user}?"
        return self._begin(request, kind, paths, request, texts)

    def _form(self, text: str, m, here: bool) -> str | None:
        """ "Fill in the application form in my downloads with my CV". None if no such file is meant: a form on the screen is for the mouse and keyboard."""
        said, src = m["form"].strip(), (m["src"] or "").strip()
        if not re.search(rf"\b{_BLANK}\b", said, re.I) and not re.fullmatch(r"(?:this|that|it)(?: (?:pdf|file|document|one))?", said, re.I):
            return None
        if m["do"].lower() == "complete" and not re.search(rf"\b(?:{_BLANK}|pdf)\b", said, re.I):
            return None  # "complete this" is as likely a sentence or a task
        if re.fullmatch(rf"(?:this|that|it|the)(?: (?:pdf|file|document|one|{_BLANK}))?", said, re.I):
            paths, _, _ = self._given("this file", here)
        else:
            paths, problem = find(said, here, files=self.files, selected=self.selected, user=self.user, now=self.now, kinds={".pdf", ".docx"}, again=lambda one: "ask me again, with this form")
            if problem and len(paths) != 1:
                return problem
        paths = [p for p in paths if Path(p).suffix.lower() in (".pdf", ".docx")]
        if len(paths) != 1:
            return None
        texts = []
        if src and not _OF_THEM.fullmatch(src):
            more, texts, problem = self._given(re.sub(rf"^{_OF_THEM.pattern} and ", "", src, flags=re.I), here)
            if problem:
                return problem
            paths += [p for p in more if str(p) != str(paths[0])]
        return self._begin(text, "form", paths, text, texts)

    def _given(self, src: str, here: bool) -> tuple[list[str], list, str | None]:
        """(files, texts, what to say if they can't be found) for "these invoices", "my bio notes folder", "that research", "that"."""
        last = self.research()
        if _RESEARCH.fullmatch(src):
            if not last:
                return [], [], f"I haven't any research to work from, {self.user}."
            return [], [_as_text(last)], None
        if _THESE.fullmatch(src) or _SAID.fullmatch(src):
            from .given_files import shared_file

            picked = [str(shared)] if (shared := shared_file.get()) else [str(p) for p in self.selected()] if here else []
            if picked and not re.match(r"(?:what|your)\b", src, re.I):
                return picked, [], None
            just = self.files.just_found() if self.files and not re.match(r"(?:what|your|these|those)\b", src, re.I) else None
            if just and not just.folder and Path(just.path).suffix.lower() in READ:
                return [just.path], [], None
            if _SAID.fullmatch(src):
                talk = [f"User: {a}\nAssistant: {b}" for a, b in list(self.talk())[-3:] if b]
                if talk:
                    return [], [("What you and the user just said to each other", "\n\n".join(talk))], None
            return [], [], f"I can't tell which files you mean, {self.user}. Select them in their folder, then ask me again."
        inside = re.sub(r"^(?:all (?:of )?|everything in )", "", src, flags=re.I)
        paths, problem = find(inside, here, files=self.files, selected=self.selected, user=self.user, now=self.now, kinds=READ, many=True, again=lambda one: f"ask me again, with {'this folder' if one == 'folder' else 'these files'}")
        if not paths:
            return [], [], problem or f"I couldn't find {re.sub('^my ', 'your ', src, flags=re.I)}, {self.user}. Select the files or their folder in its window, then ask me again."
        return [str(p) for p in paths[:MOST_FILES + 1]], [], None

    def _begin(self, request: str, kind: str, paths: list, heard: str, texts=()) -> str:
        from .making.sources import in_folders

        names, others = in_folders(paths, MOST_FILES) if paths else ([], [])
        if paths and not names:
            return f"There's nothing there I can read, {self.user}. It needs to be Word, PowerPoint, Excel, PDF, text or pictures."
        if len(names) > MOST_FILES:
            return f"That's over {MOST_FILES} files, {self.user}, more than I can do in one go. Give me some of them at a time."
        job = {"request": request, "heard": heard, "kind": kind, "given": [str(Path(p).absolute()) for p in paths], "texts": [list(t) for t in texts], "count": len(names)}
        if kind == "translation":
            from .making.translate import source_stamp
            try:
                job["source_stamp"] = source_stamp(file_io.ready(job["given"][0]))
            except OSError as e:
                return file_io.message(e)
            if not job["source_stamp"]:
                return "Please select an ordinary local document without credentials."
        return self._queue(job)

    def _queue(self, job: dict) -> str:
        if self.budget and (question := self.budget.ask(self, lambda: self._add(job))):
            return question
        used, count = self.used(), job["count"]
        if used >= PLAN_LIMIT or count > ASK_FILES:
            question = (f"{used:.0f} percent of your {self.plan} plan is used already, {self.user}. Shall I do it anyway?" if used >= PLAN_LIMIT else
                        f"That's {count} files, {self.user}, which will use a fair bit of your {self.plan} plan. Shall I go ahead?")
            if job["kind"] == "speaker_notes":
                from .usage import ABOUT

                return self.runner._ask(question, lambda: self._add(job), about=ABOUT, themselves=True) if self.runner else "I've left that for when you have more usage."
            self._sure = (job, self.clock() + SURE_SECONDS)
            return question
        return self._add(job)

    def notes_here(self):
        return not shared_file.get() and (not self.runner or self.runner.brain.at_unlocked_computer())

    def _add(self, job: dict) -> str:
        if job["kind"] == "speaker_notes" and not self.notes_here():
            return "Ask me at the unlocked computer where you selected your PowerPoint."
        with self._lock:
            going = [j for j in self.jobs if j["state"] in ("waiting", "running")]
            if any(j["request"].lower() == job["request"].lower() and j["given"] == job["given"] and not job.get("before") for j in going):
                return f"I'm already on that, {self.user}."
            if len(going) >= QUEUE:
                return f"I've {len(going)} things to make already, {self.user}. Ask me again once one is done."
            self.jobs.append({"state": "waiting", "asked": self.now().isoformat(timespec="seconds"), "tries": 0, "told": False, **job})
            self._save()
            self._go()
        what = {"document": "the document", "slides": "the slides", "sheet": "the spreadsheet", "form": "the form"}.get(job["kind"], "it")
        if job.get("before"):
            return f"Changing {'them' if job['kind'] == 'slides' else 'it'} now, {self.user}. You'll have a new file, and the first one stays."
        if going:
            return f"I'll start on that as soon as the last one is done, {self.user}."
        if job["kind"] == "translation":
            return f"I'll translate the saved file into {language(job['request'])}, {self.user}, and put a copy beside the original."
        if job["kind"] == "speaker_notes":
            return "I'll write the speaker notes in a copy beside the saved PowerPoint."
        given = "" if job["kind"] == "form" else f" I'll go through {'all ' if job['count'] > 2 else ''}{_many(job['count'], 'file')} for it." if job["count"] > 1 else ""
        late = " It's late, so I won't speak up when it's done. Just ask me for it." if self._late() else " I'll tell you when it's ready."
        return f"I'm on {what}, {self.user}.{given}{late}"

    def change(self, how: str, job: dict | None = None) -> str | None:
        """ "Make it shorter", about the last one."""
        job = job or self._last(True)
        if not job or not job.get("made"):
            return None
        return self._add({"request": how, "heard": how, "kind": job["kind"], "given": [], "texts": [], "count": 0, "before": job["made"], "of": job["files"][0], "mark": job.get("mark")})

    # ---------- which one ----------
    def _last(self, mine: bool) -> dict | None:
        """The one "it" is: the newest, if it was just talked about."""
        job = next((j for j in reversed(self.jobs) if j["state"] in ("running", "waiting", "done", "failed")), None)
        return job if job and (mine or job["state"] in ("done", "failed") and job["told"] and self._told_lately(job)) else None

    def _told_lately(self, job: dict) -> bool:
        try:
            return self.now() - datetime.fromisoformat(job.get("said") or job.get("ended") or job["asked"]) < timedelta(minutes=5)
        except ValueError:
            return False

    def _meant(self, it: str, mine: bool) -> dict | None:
        """The job "it" or "the slides" is about."""
        if re.fullmatch(_IT, it, re.I):
            return self._last(mine)
        kind = _which(re.search(rf"(?:{_KIND})", it, re.I) or re.match("", "")) if re.search(rf"(?:{_KIND})", it, re.I) else ""
        kind = kind or ("form" if re.search(r"\bform\b", it, re.I) else "")
        if re.search(r"\btranslation\b", it, re.I):
            kind = "translation"
        if re.search(r"\bspeaker notes\b", it, re.I):
            kind = "speaker_notes"
        found = self.research() if re.search(r"\breport\b", it, re.I) else None
        for j in reversed(self.jobs):
            if found and str(found.get("ended")) > str(j.get("ended") or "9"):
                return None  # the report is the research's (research.py), as that came later
            if (not kind or j.get("kind") == kind) and (j["state"] in ("waiting", "running") or self._age(j) < KEPT):
                # "the presentation" may well be one of the user's own, unless one of these was made or talked about lately
                return j if mine or j["state"] in ("waiting", "running") or not j["told"] or self._age(j) < (timedelta(minutes=15) if re.match("my ", it, re.I) else timedelta(hours=3)) else None
        return None

    # ---------- about one ----------
    def _open(self, job: dict, here: bool) -> str | None:
        if job["state"] in ("waiting", "running"):
            return self._status(job)
        if job["state"] == "failed":
            return self._tell(job)
        path = Path(job["files"][0])
        if not path.exists():
            return f"{path.name} isn't where I put it any more, {self.user}."
        if not here:
            return f"It's {path.name}, {self._where(path)}, {self.user}. I can only open it at that computer."
        if job["kind"] == "speaker_notes":
            from .making.translate import source_stamp
            if not source_stamp(path) or not job.get("mark") or _mark(path) != job["mark"]:
                return "That copy changed. Please check it in its folder."
        job["told"] = True
        self._save()
        try:
            self.opener(str(file_io.ready(path, check_office=False)))
        except OSError as e:
            return file_io.message(e)
        except Exception as e:
            print(f"[making] {e.__class__.__name__}")
            return f"It wouldn't open, {self.user}. It's {path.name}, {self._where(path)}."
        return f"Here {'they are' if job['kind'] == 'slides' else 'it is'}, {self.user}."

    @staticmethod
    def _where(path: Path) -> str:
        return f"in the folder {path.parent.name} in your {path.parent.parent.name}"

    def _whereabouts(self, job: dict) -> str:
        if job["state"] != "done":
            return self._status(job)
        path = Path(job["files"][0])
        return f"It's called {path.stem}, {self._where(path)}, {self.user}." if path.exists() else f"{path.name} isn't where I put it any more, {self.user}."

    def _status(self, job: dict) -> str:
        if job["state"] == "running":
            since = round((self.now() - datetime.fromisoformat(job["began"])).total_seconds() / 60)
            return f"I'm {job.get('at') or 'just starting on it'}, {self.user}" + (f", {_many(since, 'minute')} in." if since else ".")
        if job["state"] == "waiting":
            return f"It's next in line, {self.user}."
        return self._tell(job)

    def cancel(self, job: dict) -> str | None:
        with self._lock:
            if job["state"] not in ("waiting", "running"):
                return None
            stop = self.stop_job(job)
        if stop:
            stop()
        return f"I've stopped, {self.user}."

    def cancel_last(self, request: str = "") -> str:
        """For "undo that"."""
        job = next((j for j in reversed(self.jobs) if j["state"] in ("waiting", "running") and (not request or j["request"] == request)), None)
        return (self.cancel(job) if job else None) or f"That's finished already, {self.user}."

    def _try_again(self, job: dict) -> str | None:
        if job["state"] != "failed":
            return None
        with self._lock:
            job.update(state="waiting", told=False, tries=0)
            self._save()
            self._go()
        return f"I'll have another go, {self.user}."

    def _to_check(self, job: dict) -> str:
        if job["kind"] == "translation" and job["state"] == "done":
            self.card = self._as_card(job)
            return job["say"]
        missing = job.get("missing") or []
        if not missing:
            return f"Nothing that I know of, {self.user}."
        self.card = self._as_card(job)
        return " ".join(missing[:3]) + (f" And {len(missing) - 3} more, on the screen." if len(missing) > 3 else "")

    def _as_pdf(self, job: dict, here: bool) -> str:
        from .making.write import free

        path = Path(job["files"][0])
        if path.suffix.lower() == ".pdf":
            return f"It's a PDF already, {self.user}."
        if job["kind"] == "sheet":
            return f"I can only make PDFs of documents and slides, {self.user}. In Excel it's under File, Export."
        if not path.exists():
            return f"{path.name} isn't where I put it any more, {self.user}."
        if self.pdf is None:
            return f"I can only make a PDF of it where Word or PowerPoint is installed, {self.user}."
        to = free(path.parent, path.stem, ".pdf")
        problem = self.pdf(path, to)
        if problem:
            return f"{problem}, {self.user}."
        self._show(to)
        self.did(f"made a PDF of {path.name}", [str(to)])
        return f"Done, {self.user}. The PDF is beside it, called {to.stem}."

    def about(self) -> str:
        """For the planner."""
        done = [j for j in self.jobs if j["state"] == "done" and j.get("kind") != "speaker_notes" and self._age(j) < KEPT][-3:]
        return "Files you have made for the user lately with make_file: " + "; ".join(f"{Path(j['files'][0]).name} ({j['files'][0]})" for j in done) + "." if done else ""

    def _show(self, path: Path):
        """So that "email it to Sara" and the user's own search know the new file."""
        if self.files:
            try:
                from .file_jobs import _file

                self.files.index.refresh()
                self.files.found(_file(path))
            except Exception as e:
                print(f"[making] the new file isn't in the list of files yet: {e}")

    # ---------- the work ----------
    def make(self, request: str, kind: str = "", files=(), web: bool | None = None, on_progress=lambda what: None, on_start=lambda stop: None) -> dict:
        """The same, for a bigger job he has in hand: it returns when the file is there. {"files": [path], "say", "missing": [...]}.
        Raises CodexError if it can't be done. It sends, deletes and replaces nothing."""
        if self.writer is None:
            raise CodexError("Neither ChatGPT nor Claude is set up.")
        try:
            got = self.writer.make(request, kind, files, web, on_progress=on_progress, on_start=on_start)
        except Stopped as e:
            raise CodexError("It was stopped.", "stopped") from e
        with self._lock:  # so that "open it" and "make it shorter" work on it too
            now = self.now().isoformat(timespec="seconds")
            self.jobs.append({"state": "done", "asked": now, "ended": now, "tries": 1, "told": True, "request": request, "heard": request, "given": [str(f) for f in files], "texts": [], "count": len(files), **_kept(got)})
            self._save()
        self._written(got)
        return {k: got[k] for k in ("files", "say", "missing")}

    def _written(self, got: dict, how: str = "", of=None):
        if got["kind"] in ("document", "slides"):  # a form is somebody else's words
            try:
                self.finished(got["files"][0], how, of)
            except Exception as e:  # the file is there all the same
                print(f"[making] {e.__class__.__name__}")

    def _do(self, job: dict):
        def progress(what: str):
            job["at"] = what
            self.on_jobs()
        started, changing = self._stopper(job), bool(job.get("before"))
        if job["kind"] == "translation":
            from .making.translate import translate

            got = translate(Path(job["given"][0]), language(job["request"]), self.writer, self.pdf, progress, started, expected=job.get("source_stamp", []))
        elif job["kind"] == "speaker_notes":
            from .making import speaker_notes

            got = speaker_notes.run(self, job, progress, started)
        elif changing:
            got = self.writer.change(job["request"], job["before"], on_progress=progress, on_start=started)
            if job.get("mark") and _mark(job.get("of")) not in ("", job["mark"]):
                got["missing"].insert(0, f"I worked from my own copy, so what you changed in {Path(job['of']).name} since isn't in the new one.")
        else:
            got = self.writer.make(job["request"], job["kind"], job["given"], texts=[tuple(t) for t in job["texts"]], on_progress=progress, on_start=started)
        with self._lock:
            if not any(j is job for j in self.jobs) or self._closing:
                return
            job.pop("before", None)
            job["texts"] = []
            job.update(state="done", ended=self.now().isoformat(timespec="seconds"), **_kept(got))
            for old in [j for j in self.jobs if j.get("made")][:-5]:  # what a file was made from is a lot to keep
                old.pop("made", None)
            self._save()
        self._written(got, *((job["request"], job.get("of")) if changing else ()))
        job["group"] = self.did("wrote your speaker notes" if job["kind"] == "speaker_notes" else f"made you {Path(job['files'][0]).name}", job["files"])
        self._save()
        if job["kind"] != "speaker_notes":
            self._show(Path(job["files"][0]))

    def _failed(self, job: dict, e: Exception):
        with self._lock:
            if isinstance(e, Stopped) or not any(j is job for j in self.jobs) or self._closing:
                return
            print(f"[making] {e.__class__.__name__}")
            job.update(state="failed", ended=self.now().isoformat(timespec="seconds"), why=file_io.reason(e) or failures.kind(e),
                       problem=str(e) if getattr(e, "kind", "") == "unreadable" else "")
            self._save()

    def _tell(self, job: dict) -> str:
        job.update(told=True, said=self.now().isoformat(timespec="seconds"))
        self._save()
        kind = job.get("kind")
        what = "speaker notes" if kind == "speaker_notes" else CALLED.get(kind, "file")
        if job["state"] == "failed":
            if job.get("why") in file_io.MESSAGES:
                return file_io.MESSAGES[job["why"]]
            why = {"limit": f"your {self.plan} plan has reached its limit", "login": "I've been signed out", "timeout": "it took too long", "full": "the disk is full", "too_many": "that is more than I can read in one go",
                   "too_much": "it was turning into far too much reading", "offline": "there's no internet", "too_long": "it has too many rows for me to write again. Tell me what you want from the start instead",
                   "missing": "I can't reach ChatGPT or Claude"}.get(job.get("why"), failures.reason(job.get("why")))
            if job.get("problem") and not failures.technical(job["problem"]):
                why = job["problem"].rstrip(".")
            return f"I couldn't make your {what}, {self.user}: {why}. Say try the {what} again if you'd like another go."
        self._mine = True
        self.card = self._as_card(job)
        missing = job.get("missing") or []
        only = missing[0] if len(missing) == 1 and len(missing[0]) < 160 else ""
        if only:
            check = f" One thing for you to check: {only if re.match(r'I[ ’\']|[A-Z]{2}|[^A-Z]', only) else only[:1].lower() + only[1:]}"
        else:
            check = f" There {'is one thing' if len(missing) == 1 else f'are {len(missing)} things'} for you to check. Say what should I check." if missing else ""
        ready = "is filled in" if kind == "form" else "are ready" if kind in ("slides", "speaker_notes") else "is ready"
        return f"Your {what} {ready}, {self.user}. {job['say']}{'' if not job['say'] or job['say'][-1] in '.!?' else '.'}{check} Say open it to see {'them' if kind == 'slides' else 'it'}.".replace("  ", " ")

    def _as_card(self, job: dict) -> dict:
        path = Path(job["files"][0])
        if job.get("kind") == "speaker_notes":
            return {"title": "Speaker notes", "text": unkept(f"{job['say']}\n\n{path.name}"), "private": True}
        missing = "\n".join(f"- {m}" for m in job.get("missing") or [])
        return {"title": job.get("title") or path.stem, "text": f"{job['say']}\n\n**{path.name}**, {self._where(path)}" + (f"\n\n**For you to check**\n{missing}" if missing else "")}

    def resume(self):
        """After a restart: begin again on what was cut off, unless that has been tried enough or it's old."""
        with self._lock:
            for j in self.jobs:
                if j["state"] in ("waiting", "running"):
                    if j["tries"] < TRIES and self._age(j) < timedelta(days=1):
                        j["state"] = "waiting"
                    else:
                        j.update(state="failed", why="other", ended=self.now().isoformat(timespec="seconds"))
            self._save()
            if self.writer and any(j["state"] == "waiting" for j in self.jobs):
                self._go()


def _kept(got: dict) -> dict:
    return {"files": got["files"], "say": got["say"], "missing": got["missing"], "kind": got["kind"], "title": got["title"], "made": got["made"], "mark": _mark(got["files"][0])}


def _mark(path) -> str:
    """Changes when the file does."""
    import hashlib

    try:
        return hashlib.sha1(Path(path).read_bytes()).hexdigest()
    except (OSError, TypeError):
        return ""


def _as_text(research: dict) -> tuple[str, str]:
    sources = "\n".join(f"[{n}] {s['title']} {s['url']}" for n, s in enumerate(research.get("sources") or [], 1))
    return f"Research on {research['topic']}"[:100], f"{research.get('answer', '')}\n\n{research.get('report', '')}\n\nIts sources:\n{sources}"


def documents() -> Path:
    return next((f for f in usual_folders() if "document" in f.name.lower() and f.is_dir()), Path.home() / "Documents")


def make_maker(cfg, services, files=None, opener=None, selected=lambda: [], research=None, weather=None, talk=lambda: [], pictures=None, memory=lambda: None) -> Maker | None:
    """From config.yaml's `making:` section; on when it's missing, None when switched off."""
    from .research import confirmed, follow
    from .services import CHATGPT, CLAUDE

    c = cfg.raw.get("making") or {}
    if not c.get("enabled", True):
        return None
    model, effort = str(c.get("model", "gpt-6.3-astra")), str(c.get("effort", "medium"))
    if "haiku" in str((c.get("claude") or {}).get("model")).lower():
        c = {**c, "claude": {**c["claude"], "model": "sonnet"}}
    ask_ = services.ask_fn({"claude": {"model": "opus", "effort": "medium"}, "prefer": "claude", **c}, "making")
    claude, web, theirs = services.claude, services.web, (c.get("claude") or {})
    searcher = str(theirs.get("model") or "opus").lower()
    searcher = "claude-sonnet" if "haiku" in searcher else searcher if searcher.startswith("claude-") else f"claude-{searcher}"  # Sonnet and up only

    def ask(prompt, **kw):
        from .making import speaker_notes
        from .making.translate import _WORDS, _PAGE
        schema = kw.get("output_schema")
        if schema in (_WORDS, _PAGE, speaker_notes._NOTES, speaker_notes._CHECK, speaker_notes._DESCRIBE):
            kw["personalize"] = False
        if schema in (speaker_notes._NOTES, speaker_notes._DESCRIBE) and (style := services.taste()):
            prompt = f"Use these preferences for wording only. {unkept(style)}\n{prompt}"
        return ask_(prompt, model=model, effort=effort, sandbox="read-only", no_tools=True, **kw)  # what a file says must have nothing to work with

    def look_up(prompt, schema, on_start):
        on_message, links = follow(2 * LOOKUPS)
        got = web.research(prompt, model=searcher, effort="medium", schema=schema, timeout=60 * int(c.get("minutes", MINUTES)), on_message=on_message, on_start=on_start)
        return got, confirmed(got.get("sources"), links)

    def where() -> str:
        home = getattr(weather, "_place", None) or {}  # only what is known already
        return ", ".join(str(home[k]) for k in ("name", "country") if home.get(k))

    def last_research() -> dict | None:
        return next((j for j in reversed(research.jobs) if j["state"] == "done" and j.get("report")), None) if research else None

    def facts(request: str) -> str:
        return "\n".join(x for x in (memory().about(request) if memory() else "").split("\n") if x.startswith("- "))
    from .making.pictures import make_finder

    folder = cfg.path(str(c["folder"])) if c.get("folder") else documents() / "Made for you"
    writer = Writer(ask, folder, look_up=look_up if web else None, picture=make_finder(pictures, ask) if pictures and c.get("pictures", True) else None,
                    user=str(cfg.raw.get("user_real_name") or ""), where=where, facts=facts)
    quiet, there = cfg.raw.get("headsup") or {}, [CHATGPT, CLAUDE] if claude else [CHATGPT]
    return Maker(writer, path=cfg.path(cfg.codex.get("workspace", "./workspace")) / ".jarvis_making.json", user=str(cfg.raw.get("user_name", "sir")), files=files, opener=opener, selected=selected,
                 research=last_research, talk=talk, used=lambda: min(services.used(s) for s in there), plan=" or ".join(there), pdf=_office_pdf,
                 quiet_from=quiet.get("quiet_from", "23:00"), quiet_until=quiet.get("quiet_until", "07:00"), speaker_notes=c.get("speaker_notes", True))


def pages(path: Path, pdf=None) -> int:
    """How many pages a Word document prints on, by Word itself out of sight, or 0 where that can't be known. On a Mac Word would come up in front of them."""
    if path.suffix.lower() not in (".docx", ".pdf") or pdf is None and path.suffix.lower() == ".docx" and sys.platform != "win32":
        return 0
    try:
        import pypdfium2 as pdfium

        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as scratch:
            to = path
            if path.suffix.lower() == ".docx":
                to = Path(scratch) / "pages.pdf"
                if problem := (pdf or _office_pdf)(path, to):
                    print(f"[maker] its pages weren't counted: {problem}")
                    return 0
            there = pdfium.PdfDocument(to)
            try:
                return len(there)
            finally:
                there.close()
    except Exception as e:  # only a help: the document is there all the same
        print(f"[maker] its pages weren't counted: {type(e).__name__}")
        return 0


def _office_pdf(path: Path, to: Path) -> str:
    """"" once it is made, else why not."""
    from .file_jobs import WAIT, run_work

    got = run_work({"job": "join", "files": [str(path)], "to": str(to)}, WAIT)
    return got.get("error", "")
