"""Words that start or stop live subtitles. Loaded on a subtitle, caption or translation request. Nothing is kept."""
import re

from .subtitles import _IT, _KIND, _LANG

_FILM = r"(?:videos?|films?|movies?|streams?|livestreams?|shows?|series|episodes?|anime|clips?|cutscenes?|broadcast|dramas?|documentary)"
_THIS = (rf"(?:(?:this|that|the|my|these|any|every)(?: (?:whole|other|{_LANG}))? {_KIND}|{_KIND}|this|that|it|everything|anything|whatever(?: is|'s)? (?:playing|on)(?: (?:my|the) (?:screen|pc|computer))?|"
         r"what(?:'s| is| i'm| i am) (?:playing|watching|on)(?: (?:my|the) (?:screen|pc|computer))?|what i(?:'m| am) (?:watching|playing|listening to))")
_FROM = rf"(?:(?:from|for the) (?:{_LANG})(?: (?:in)?to english)?|(?:in|into|to) (?:{_LANG})|(?:which is |it's |its |it is |that's |they(?:'re| are) (?:speaking |talking )?)(?:in )?(?:{_LANG}))"
_TAIL = rf"(?:(?: (?:for|on|to|over|onto|in|of))? {_THIS}| {_FROM}| (?:now|live|please|again|on|as it plays|as i watch|on (?:my|the) screen|at the bottom))*"
_ADJ = rf"(?:(?:the|some|your|my|live|english|real ?time|automatic|translated|a few|{_LANG}) )*"
_THINGS = rf"(?:{_ADJ}subtitles|{_ADJ}live captions)"
_START = r"(?:turn on|switch on|start|put on|put|show(?: me)?|give me|get me|get|add|enable|use|bring up|bring back|i want|i need|i'd like|can i (?:have|get)|may i have)"
_ON = re.compile(rf"(?:{_START} {_THINGS}|(?:turn|switch|put) {_THINGS} (?:back )?on|{_THINGS}(?: on)?|"
                 rf"{_START} {_ADJ}captions (?:for|on|over|to) (?:this|the|that) {_FILM}|"
                 rf"(?:live )?(?:subtitle|caption) {_THIS}|start (?:live )?(?:subtitling|captioning)(?: {_THIS})?){_TAIL}|"
                 rf"translate (?:this|that|the) (?:(?:whole|{_LANG}) )?{_FILM}(?: (?:in)?to english)?|"
                 rf"translate (?:(?:this|that|the|my) (?:{_KIND}|(?:{_LANG}) {_KIND})|whatever(?:'s| is) playing|what(?:'s| is| i'm| i am) (?:playing|watching))(?: (?:in)?to english)?(?: (?:for me|live|as it plays|as i watch|while i watch))+|"
                 rf"translate what (?:they|he|she|people|everyone)(?:'re| are|'s| is)? (?:say|says|saying|talking about) (?:in|on) (?:this|that|the|my) {_KIND}(?: (?:in)?to english)?")
_MINE = re.compile(rf"(?:add|put) {_THINGS} (?:to|on|in|into) my {_FILM}{_TAIL}")  # a file of theirs, to be edited
_INTO = re.compile(rf"\b(?!english)(?:{_LANG}) (?:live )?(?:subtitles|captions)\b|\b(?:subtitles|captions)(?: (?!it's|its|it|that's|they|which|from)\S+)* (?:in|into|to) (?!english)(?:{_LANG})\b")
_OFF = re.compile(rf"(?:(?:turn|switch) off {_IT}|(?:turn|switch) {_IT} off|(?:stop|end|hide|remove|close|get rid of|lose|kill|cancel|disable|take off|no more)(?: (?:showing|putting)(?: me)?)? {_IT}){_TAIL}|{_IT} off|"
                  rf"stop (?:subtitling|captioning)(?: {_THIS})?|(?:no|i don't (?:need|want)) {_IT}(?: any ?more| now)?|take {_IT} (?:off|away|down)")


def switch(text: str) -> str:
    if _OFF.fullmatch(text):
        return "off"
    if _ON.fullmatch(text) and not _MINE.fullmatch(text):
        return "into" if _INTO.search(text) else "on"
    return ""
