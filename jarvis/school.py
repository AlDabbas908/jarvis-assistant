"""School terms speech recognition gets wrong: "Chemistry HL" comes out as "Chemistry at Shell".

"HL" and "SL" (IB Higher and Standard Level) are said as letters, which Whisper turns into
the nearest word. A word like Shell is only changed right after a school subject, so
"the Shell garage" and "electron shell" stay as they are.
"""
from __future__ import annotations

import re

HINTS = "Toddle, padel, IB, HL, SL"  # given to speech recognition as words to listen out for

_SUBJECT = (r"(?:chemistry|chem|physics|biology|bio|economics|econ|computer science|comp sci|"
            r"business management|business|english|arabic|french|spanish|psychology|history|"
            r"geography|global politics|design technology|visual arts|music|"
            r"(?:math|maths|mathematics)(?: (?:AA|AI))?)(?: (?:A|B|lit|literature|lang and lit))?")
# What may follow "Chemistry Shell" when it means the level, not "a chemistry shell model".
_AFTER = (r"(?=\s*(?:[.,;:!?]|$)|\s+(?:and|or|but|because|is|was|as|for|with|this|next|"
          r"ias?|exams?|papers?|class(?:es)?|teachers?|grades?|tests?|mocks?|homework|notes|"
          r"syllabus|students?|courses?)\b)")
_LETTERS = {"HL": r"(?:h[. -]?l\b\.?|(?:h|aitch|haitch) ?(?:ell|el)\b)", "SL": r"(?:s[. -]?l\b\.?|(?:s|ess) ?(?:ell|el)\b)"}
# Shell, Chad, Jal, jail, hell, gel, Hadd... all heard in place of "aitch ell".
_SOUNDS_LIKE_HL = r"(?:sh|ch|j|h|g)[aeiou]{1,2}(?:ll?u?|dd?)"
_REAL_WORDS = {"all", "hall", "hill", "hull", "had", "head", "god", "good", "hold", "end", "old", "bed", "eid", "ucl"}
_COMPANY = re.compile(r"\b(?:jobs?|work(?:s|ed|ing)?|intern\w*|careers?|oil|petrol|company|engineers?)\b", re.I)


# A one-word command, said on its own, as speech recognition has written it.
_ONE_WORD = {"skibb": "Skip", "skipp": "Skip", "stubb": "Stop", "staub": "Stop", "muuta": "Mute", "pose": "Pause",
             "shoutout": "Shut down", "shotdown": "Shut down", "qad": "Quit"}
# "Shut down" at the end of what was said, where nobody asks for this.
_SHUT_DOWN = re.compile(r"^(?P<lead>(?:\W*(?:al+ ?right|ok(?:ay)?|right|yeah|yes|so|well|now|jarvis|thanks|thank you|please)\b)*\W*)(?:chop|chopped|shop|shout|shuck|chuck|shot|shirt|sharp) down(?=\W*(?:jarvis\W*)?$)", re.I)
_APPS = r"(?:Chrome|Spotify|Word|Excel|PowerPoint|Outlook|Notepad|YouTube|WhatsApp|Discord|Edge|Steam|Teams)"


def _school_words(text: str) -> str:
    text = re.sub(r"\btod{1,2}[aeiu]?l\b", "Toddle", text, flags=re.I)
    text = re.sub(r"\b(TOK) ?SA\b", r"\1 essay", text)  # "TOK essay", run together
    return re.sub(r"\bTOK ?(?:SA|S-A|S\.A\.?|say|essay)\b", "TOK essay", text)  # "the TOKSA"


def fix_commands(text: str) -> str:
    """Short commands heard as something else: "OpenToddle", "Claude's Chrome", "Vol. 30"."""
    text = re.sub(r"^(Open|Close|Play|Start|Launch)([A-Z][a-z]\w*)", r"\1 \2", text)
    text = _school_words(text)
    text = re.sub(rf"^(?:Claude['’]?s|Clothes) (?={_APPS}\b\W*$)", "Close ", text)
    # Toddle, the school site: "Todel" and "Todl" aren't words. Taldun is a town, so only when opening it.
    text = re.sub(r"\b(?:cz|ch)e(?:ch|ck|k) ?t[ao]d{1,2}(?:le?|el)\b", "Check Toddle", text, flags=re.I)  # "Czechtoddle"
    text = re.sub(r"\b((?:open|launch|go to|check|pull up|bring up)(?: up| my)?) Tald[aeiou]n\b", r"\1 Toddle", text, flags=re.I)
    text = re.sub(r"\b((?:to|on|onto|into|through) (?:my|the)) handset\b", r"\1 headset", text, flags=re.I)
    text = re.sub(r"\bmorning (?:breathing|breeding|grieving|briefings?|beefing|breathe|reefing|briefly)(?=\W*$)", "morning briefing", text, flags=re.I)
    text = re.sub(r"\b(?:i|e)a[sz]ar\b", "IAs", text, flags=re.I)  # "what IAs are..."
    text = re.sub(r"\b(all |of )?my A(?:'s|’s|s)(?= (?:are |is )?(?:going|doing|coming)\b)", r"\1my IAs", text)
    text = re.sub(r"\b((?:progress|update|status|state) (?:of|on|with|for)(?: all)?(?: of)? my) (?:eye(?:'s|’s| is| as)?|eyes|ice)\b(?! (?:test|exam|doctor|appointment))", r"\1 IAs", text, flags=re.I)
    text = re.sub(r"\b(?:backs?|mac?ks?|maxed|max'?s|wax|mask|packs?) (?:it )?out (the volume|the sound|spotify)\b", r"max out \1", text, flags=re.I)
    text = re.sub(r"^((?:\W*(?:jarvis|yeah|ok(?:ay)?|al+ ?right|now)\b)*\W*)go ?f\w{1,6} ?scr?ee(?:d|n|m|t)s?(?=\W*$)", r"\1go full screen", text, flags=re.I)  # "GoFundScreed"
    text = re.sub(r"^my music(?=\W*$)", "Play my music", text, flags=re.I)  # "play" was said while "Hey Jarvis" was still being noticed
    text = re.sub(r"^((?:\W*(?:jarvis|yeah|ok(?:ay)?|al+ ?right|now|go|switch to)\b)*\W*)ultra (?=mode\W*$)", r"\1Ultron ", text, flags=re.I)
    text = _SHUT_DOWN.sub(lambda m: f"{m['lead']}shut down", text)
    text = re.sub(r"^Vol\. (?=\d)", "Volume ", text)
    text = re.sub(r"^Cancelled(?=\W*$)", "Cancel", text)
    text = re.sub(r"^(?:A|Ar|Uh|Odd),? ?(?:J|j)[ae]r?v[aeiou]s\b,?", "Jarvis,", text)  # "Uh, Jarvis" as "Arjavas" or "A Jarvis"
    text = re.sub(r"^(\w+)(?=\W*$)", lambda m: _ONE_WORD.get(m[0].lower(), m[0]), text)
    return re.sub(r"^(Un)?[Mm]uted\W*$", lambda m: "Unmute" if m.group(1) else "Mute", text)


def fix_levels(text: str, names=(), dictating: bool = False) -> str:
    """'a 7 in Chemistry at Shell' -> 'a 7 in Chemistry HL'. names: people from the notes,
    so a real Chad is left alone. dictating: it is to be written down, so no command is looked for in it."""
    text = _school_words(text) if dictating else fix_commands(text)
    text = re.sub(r"\b([HS])-L\b", r"\1L", text)  # "Just H-L, you misheard"
    text = re.sub(r"\b(AA|AI)(HL|SL)\b", r"\1 \2", text)  # "Math AASL"
    for level, said in _LETTERS.items():
        text = re.sub(rf"\b({_SUBJECT}) (?:at (?:an? )?)?{said}(?!\w)", rf"\1 {level}", text, flags=re.I)
        text = re.sub(rf"\b{said}(?= {_SUBJECT}\b)", level, text, flags=re.I)
    if _COMPANY.search(text):
        return text  # "a job in chemistry at Shell" is the company
    keep = _REAL_WORDS | {w.lower() for n in names for w in n.split()}

    def level_or_same(m):
        word = m.group("word").lower()
        return m.group(0) if word in keep else f"{m.group('subject')} HL"

    # "aitch ell" is heard as "at Shell", "at Jal", "8 shell" or ", 8-shell".
    text = re.sub(rf"\b(?P<subject>{_SUBJECT})(?: at (?:an? )?|,? (?:8|eight|age|each|h)[ -]?)(?P<word>{_SOUNDS_LIKE_HL})\b(?!['’])",
                  level_or_same, text, flags=re.I)
    # "a 7 in Chemistry at ..." is almost always the level, so any short word ending in l or d will do.
    text = re.sub(rf"(?P<subject>\b[1-7] in {_SUBJECT}) at (?:an? )?(?P<word>[a-z]{{0,3}}(?:l|ll|d|dd))\b(?!['’])",
                  level_or_same, text, flags=re.I)
    return re.sub(rf"\b(?P<subject>{_SUBJECT}) (?P<word>shell)\b(?!['’]){_AFTER}", level_or_same, text, flags=re.I)
