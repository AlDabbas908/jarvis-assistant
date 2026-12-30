"""Which of the two the user wants a longer job done by, from their own words: "use ChatGPT Astra for the job", "do it with Claude instead" (errands.py).

Seen on 30 December 2026: Claude's limit was hit, he said the job waits, and "I said use ChatGPT Astra" was only passed on to Claude as news of the job."""
from __future__ import annotations

import re

from .services import CHATGPT, CLAUDE

_MODEL = r"(?:(?: |-)(?:gpt|chat ?gpt|astra|sol|opus|sonnet|fable|model|plan|\d(?:[. ]\d)?))*"
# "The sonnet" and "the fable" are what a school job is about, so a model's name alone counts only without one of those before it.
_NAME = (r"(?:(?:my |the )?(?:(?P<gpt{0}>chat ?gpt|chat g ?p ?t|gpt|codex|open ?ai)|(?P<claude{0}>claude|claud))|(?:(?P<gptb{0}>astra|sol)|(?P<claudeb{0}>opus|sonnet|fable)))"
         + _MODEL.replace("{", "{{").replace("}", "}}"))
# What may stand before "use ChatGPT" when he is the one who is to do it. "How to use Claude" and "a deck on people who use ChatGPT" are what a job is about.
_LEAD = (r"(?:^|[.,;:!?] ?|\b(?:and|but|so|then|please|just|instead|now|ok|okay|no|jarvis|actually|also|well) |"
         r"\b(?:i said|i told you|i(?: want| need|'d like| would like) you|(?:can|could|would|will|should) you|(?<!what )(?<!how )(?<!that )(?<!things )you (?:can|could|should|have to|must)|why (?:don't you|not)|let's|make sure you|remember) (?:to )?(?:please |just )?)")
_JOB = r"(?:it|this|that|them|the (?:job|task|work|whole thing|rest))"
_DOES = (rf"(?:(?:use|try|ask|have|let|get|put|switch(?: {_JOB})?(?: over)? to|change(?: {_JOB})? to|(?:switch|go|change)(?: {_JOB})? back to|(?:move|give|hand|pass) {_JOB} (?:over |back )?to|put {_JOB} (?:on|over to)|"
         rf"(?:go on|carry on|continue|resume|run|do|finish|make|try|start|write|build)(?: (?:with )?{_JOB})?(?: all)? (?:with|on|using|via|through)))")
# What may come after the name. "Use ChatGPT as an example" and "use Codex docs" are about something else.
_THEN = (r"(?=\s*(?:$|[.,;:!?]|(?:and|but|for|instead|now|please|this|because|since|then|from|if|when|it|rather|take|takes|finish|do|does|right|on|not|again|so|today|sir|until|while|till|with|here|there)\b|"
         r"to (?:do|finish|write|make|complete|run|carry|go|continue|build|research|take)\b))")
_ASKS = re.compile(rf"{_LEAD}{_DOES} {_NAME.format(1)}{_THEN}|^(?:no|i said|i told you),? {_NAME.format(2)}[.!?]*$|"
                   rf"(?:^|[.,;] ?){_NAME.format(3)} (?:should|must|can|has to|could) (?:do|finish|take|make|write) {_JOB}|\bcan {_NAME.format(5)} (?:do|finish|take|make|write) {_JOB}", re.I)
_AT_END = re.compile(rf", ?(?:using|via|with) {_NAME.format(6)}(?: (?:please|instead|this time|for {_JOB}))*[.!?]*$", re.I)  # "make a table of it, using ChatGPT"
_NOT = re.compile(rf"\b(?:don't|do not|never|stop|without|(?<!why )not|instead of|rather than)(?: (?:use|using|on|with|via))? {_NAME.format(4)}(?![\w'])", re.I)
_WHY = re.compile(r"\b(?:because|since|cause|cuz|as claude|as my|don't wait|do not wait|take(?:s)? (?:it )?over)\b.*$", re.I)
_SMALL = re.compile(r"[\s.,!?;:]|\b(?:i|said|told|you|to|please|just|no|ok|okay|jarvis|hey|so|and|but|then|now|instead|actually|for|on|the|this|that|it|its|job|jobs|task|work|do|go|carry|continue|start|with|"
                    r"right|away|already|again|can|could|would|will|want|need|rather|well|from here|sir|yes|yeah|finish|run|get|back|resume|why|don't|not|should|rest)\b", re.I)


def _tidy(text: str) -> str:
    return " ".join(text.replace("’", "'").split())


def _which(m: re.Match) -> str:
    return CHATGPT if any(v for k, v in m.groupdict().items() if k.startswith("gpt")) else CLAUDE


def wanted(text: str, new: bool = False) -> str:
    """The one they want it done by, or "" when they don't say. The last one named counts. new: it is what a job is begun with, where ", using ChatGPT" at the end says it too."""
    text = _tidy(text)
    no = [m for m in _NOT.finditer(text)]
    yes = [m for m in [*_ASKS.finditer(text), *(_AT_END.finditer(text) if new else ())] if not any(n.start() < m.end() and m.start() < n.end() for n in no)]
    if yes:
        return _which(yes[-1])
    return {CHATGPT: CLAUDE, CLAUDE: CHATGPT}[_which(no[-1])] if no and re.search(r"\b(?:don't|do not|never|stop) (?:use|using)\b|\b(?:instead of|rather than)\b", no[-1][0], re.I) else ""


def rest(text: str) -> str:
    """What else they say, "" when it was only that."""
    left = _ASKS.sub(" ", _NOT.sub(" ", _tidy(text)))
    return left.strip(" ,.;") if _SMALL.sub("", _WHY.sub("", left)) else ""
