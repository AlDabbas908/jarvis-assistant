"""Taking what is private out of something that anyone will be able to read (reports.py), and saying in its place what kind of thing it was.

Three ways, because there are three kinds of text:
- asked(): something the user said to Jarvis for another reason. They weren't thinking of a public page, so only everyday words
  he knows (plain_words.py) are left in, and a request that is about people, messages or themselves is left out whole.
- told(): something they said to be published. It stays as they put it, without names he knows, addresses, numbers and paths,
  nor the name after "my friend" or "my cousin", a street address or the name of a school. Names of apps stay.
- conversation(): what was said around a problem. Everyday words only, from both of them. An exchange that may be personal becomes
  a few words on its kind: "[asked him to do something about a message]". His answers stay where what was asked was harmless and
  nothing was read out, up to the first sentence that may be about someone.
What stands in place of something is always one of the fixed phrases below. It is never made from what was taken out, so it can't
give that away, and no model writes it. On health, feelings and money it says no more than "something personal".
Errors are never quoted, as Windows and Outlook put file names and people in them: failed_in() gives the kind and the place in the code.
"""
from __future__ import annotations

import getpass
import re
import socket

from .conversation import hidden
from .plain_words import LANGUAGES, MORE, PROGRAMS, WORDS
from .secrets_out import GONE as SECRET
from .secrets_out import without_secrets

GONE = "[left out]"         # taken out because the user said so
A_SCHOOL, AN_ADDRESS = "[a school]", "[an address]"
A_NAME, A_WORD, SOME_WORDS, A_NUMBER = "[a name]", "[a word]", "[some words]", "[a number]"
A_SECRET, UNSEEN = "[a password or a code]", "[words he read out]"
# What he did with tools like these says nothing about anyone. After any other, the user's words are left out.
_HARMLESS = {"open", "close_app", "close_window", "switch_to", "volume", "media", "display", "sound_output", "lights", "own_sound", "pc_health", "own_version", "power",
             "arrange_windows", "play_music", "press_keys", "game", "clip", "show_card", "spotify", "screenshot", "show_desktop", "lock_pc", "keep_awake", "full_control", "globe"}
# "Open", "turn up", "set a timer": an order to a computer. Anything else might be a question about themselves.
_ORDER = re.compile(r"(?:(?:hey|ok|okay|please|now|jarvis|friday|ultron|edith|just|go ahead and|no|and|then|can you|could you|will you|would you|i want you to|try to) )*"
                    r"(?:open|close|play|pause|resume|stop|start|skip|turn|set|switch|change|make|move|mute|unmute|minimi[sz]e|maximi[sz]e|restart|shut|lock|update|"
                    r"show|hide|clear|snooze|zoom|scroll|click|press|put|go|cancel|undo|repeat|connect|disconnect)\b")

# What a request can be about that is nobody else's business, and what is said in its place. The most private first, as the first that fits is named.
_TOPICS = [(re.compile(rf"\b(?:{words})\b"), kind) for words, kind in (
    (r"sick|ill|illness|doctors?|dentist|hospital|therap\w+|feel\w*|felt|money|spend\w*|spent|salary|debts?|purchases?|receipts?|expenses?|refunds?|bank\w*|pay|pays|paying|paid|payments?|address|birthday|"
     r"coming (?:over|round)|come (?:over|round)|going out|(?:be|is|at) home|home (?:until|till|alone)|"
     r"love|loves|loved|hate|hates|hated|private|secrets?|lonely|cry|crying|cried|died|dying|break ?up|broke up|divorce\w*|dating", "something personal"),
    (r"pass ?words?|pass ?codes?|pin|(?:my|the|your|door|security) codes?|code is", "a password or a code"),
    (r"e ?mail\w*|mail|mails|mailbox|inbox|gmail|outlook", "an email"),
    (r"messag\w*|text|texts|texted|texting|whatsapp|discord|send\w*|sent|repl(?:y|ies|ied|ying)|(?:tell|ask) (?!(?:me|you|us|do|for|about|if|whether|what|how|why|when|again|it|a)\b)|write back", "a message"),
    (r"call|calls|called|calling|ring|rang|voicemail", "a call"),
    (r"calendar|appointments?|meetings?|meet|meets|events?|schedule|timetable|agenda", "their calendar"),
    (r"remind\w*", "a reminder"),
    (r"remember\w*|notes?|diary|journal", "their notes or what he remembers"),
    (r"write|writes|wrote|written|writing|dictat\w*|types?|typed|typing|essays?|homework|drafts?", "something they were writing"),
    (r"search\w*|google|googled|look(?:ed|ing)? up", "something to look up"),
    (r"he|she|him|her|his|hers|he's|she's|someone|somebody|friends?|family|mum|mom|dad|mother|father|parents?|brothers?|sisters?|sons?|daughters?|kids?|baby|wife|husband|girlfriend|boyfriend|"
     r"(?:will|may|mark) (?:is|was|said|says|wants)|said|ex|cousins?|uncle|aunt|boss|teachers?|classmates?|colleagues?|neighbou?rs?|says|contacts?", "someone they know"))]
THEMSELVES, OF_THEIRS, NAMED, ASKED, UNCLEAR = "themselves", "something of theirs", "someone or something they named", "what they asked, which may be personal", "something he can't tell is harmless"
# Ways of saying a harmless thing with one of those words, taken out before looking.
_THINGS = (r"(?:own |other |second |main |liked )?(?:voices?|downloads|accent|speech|screens?|computers?|pc|laptop|mac|phone|iphone|ipad|mic|microphone|keyboard|mouse|monitors?|headphones|headset|speakers?|printers?|volume|music|browser|desktop|settings?|"
           r"windows?|tabs?|wifi|internet|questions?|requests?|words|language|wake ?word|camera|webcam|last (?:question|request)|brightness|battery|disk|storage|connection|network|bluetooth|processor|graphics|programs?|timers?|playlists?|songs?|games?)\b")
_COMMAND = r"(?:open|close|play|pause|stop|skip|turn|set|switch|change|mute|unmute|restart|lock|show|hide|start)\b"
_FINE = re.compile(rf"\b(?:my {_THINGS}|(?:open|close|start|restart|launch|switch to|minimi[sz]e|maximi[sz]e) (?:whatsapp|discord|outlook|gmail)$|error messages?|google chrome|type of|"
                   r"(?:make|size of|bigger|smaller|larger) the text|text (?:size|bigger|smaller|larger)|what are you called|call me sir|excuse me|like mine$|"
                   r"(?:can|could|may|how do|how can|how could|how would|where do|where can) i(?= (?:give|teach|tell|ask|call|talk to|speak to|hear) you\b)|"
                   rf"(?:can|could|may|how do|how can|how could|how would|where do|where can) i(?= (?:change|set|turn|use|open|see|hear|get|make|switch|choose|pick|stop|start|try|add|play|move|close|fix|update|install|connect)(?: \w+)? (?:your|you|it|this|(?:the )?{_THINGS}))|"
                   rf"i(?: just| already| only| never)* (?:said|asked for|meant|mean)(?= (?:to )?(?:{_COMMAND}|(?:can|could|will|would) you\b))|i(?: just| already| only| never)* (?:asked|told|want|wanted|need|needed|would like|'d like|'d love) you to|i'd (?:like|love) you to|"
                   rf"i (?:want|need|like|prefer|don't (?:want|like))(?= (?:your|you|it|this one|that one|(?:the |a |an )(?:\w+ )?{_THINGS}))|(?:songs?|ones?|music|playlists?) i like|"
                   r"(?:what|that|as|when|if|did|didn't|have) i(?: just| already)* (?:say|said|ask|asked|asked for|talk|speak|spoke|mean|meant)|i didn't (?:say|ask|mean) (?:that|it|this)|"
                   r"(?:i|we)(?: can| could)?(?: barely| hardly| not| still)* (?:can't |cannot |couldn't )?hear you|"
                   r"i(?:'m| am| was| wasn't)(?: still| not| just)* (?:talking|speaking|trying to talk|trying to speak|asking you|telling you)(?: to you)?|"
                   r"i (?:do|don't|did|didn't|can't|see|think so)$|you(?: just)? (?:say|said)|(?:cut|cuts|cutting|interrupt|interrupts|interrupted|interrupting|ignore|ignored|ignoring|misheard|mishear|misunderstood)(?: off)? me|"
                   r"(?:show|give|tell|let|hear|understand|answer|(?:talk|talking|speak|listen|listening) to|(?:sound|sounds|speak|speaks|talk|talks) (?:just |exactly )?like) me|for me$|feel free)(?!\w)")
# "Your screen" in an answer of his. Any other "your ..." may be something he knows of them.
_FINE_YOURS = re.compile(rf"\b(?:your {_THINGS}|your (?:display|side|choice|yes|go ahead|permission|say|own|ears?|recordings?)\b|if you(?:'ve| have| had| are)|(?:do|did|have|would|should|could|can) you (?:have|want|mean)|"
                         r"i'd (?:love|like) to|say so|just say|(?:you )?(?:can |could |only have to )?(?:say|tell me|ask me|ask for)|call me|send (?:a |the )?reports?|feel free)(?!\w)")
_OF_YOU = re.compile(r"\b(?:your|you(?:'ve| have|'d| had| were| went| said| told| asked| mentioned| wrote| met| saw| live| work)|you(?:'re| are) (?:at|in|going|meeting|seeing|with|from|on))\b")

_LINK = re.compile(r"\b(?:https?|file|ftp)://\S+|\bwww\.\S+", re.I)
_MAIL = re.compile(r"[\w.+-]+\s?@\s?[\w-]+(?:\.[\w-]+)+|\b[\w.+-]+ at [\w-]+ dot (?:com|net|org|edu|\w{2})\b", re.I)
_PATH = re.compile(r"(?:\b[A-Za-z]:[\\/]|\\\\|~[\\/]|(?<![\w/])/(?:Users|home|Volumes|mnt|tmp|var|private|Applications|Library)/)[^\n\"'“”<>|?*]*")
_FILE = re.compile(r"[\w-]+(?:[ ][A-Z\d][\w-]*)*\.(?i:(?:docx?|xlsx?|pptx?|pdf|txt|md|csv|jpe?g|png|heic|mp[34]|mov|zip|py|json|ya?ml|exe|lnk|msg|eml|pages|key|numbers)\b)")
_NUMBER = re.compile(r"(?<![\w.])\+?\d(?:[\s().-]?\d){5,}(?!\w)")
_IP = re.compile(r"\b\d{1,3}(?:\.\d{1,3}){3}\b")
_AT_NAME = re.compile(r"(?<!\w)@\w[\w.-]*")
_FRAME = re.compile(r'File "[^"]*?[\\/]jarvis[\\/]((?:\w+[\\/])*\w+\.py)", line (\d+), in (<?\w+>?)')


# Everything that can stand in place of a few words. Brackets the user typed themselves are none of these.
_KIND = re.compile(r"\[(?:left out|a name|a school|a word|some words|a number|a password or a code|words he read out|a link|an email address|a file|an address|a username)\]")


def straight(text: str) -> str:
    return " ".join(str(text).replace("’", "'").split())


def without_names(text: str, names) -> str:
    """Each of `names`, and each part of one. A name that is also a word ("Will") only goes when it has its capital."""
    parts = {p for n in names for p in [str(n), *re.split(r"[\s.]+", str(n))] if len(p) > 1 and not p.isdigit()}
    for p in sorted(parts, key=len, reverse=True):
        if p.lower() in PROGRAMS or p.lower() in {"ms", "mr", "mrs", "miss", "dr", "sir", "madam", "the", "of", "and", "al", "el"}:
            continue
        text = re.sub(rf"(?<!\w){re.escape(p)}(?:'s)?(?!\w)", A_NAME, text, flags=0 if p.lower() in MORE else re.I)
    return text


# "My friend Tariq", "her cousin Dr. Zaina Haddad", "my brother is called omar", "my cousin zaina's party". In small letters only where it can't be anything else.
_RELATED = (r"\b(?i:my|our|his|her|their)(?: (?i:best|good|old|close|little|big|older|younger|elder|new|school))* (?i:friends?|mates?|buddy|cousins?|brothers?|sisters?|sons?|daughters?|kids?|wife|husband|girlfriend|boyfriend|"
            r"partner|fianc[eé]e?|uncle|aunt|aunty|auntie|nephew|niece|mum|mom|dad|mother|father|grand(?:ma|pa|mother|father)|teacher|tutor|boss|manager|colleague|classmate|roommate|flatmate|neighbou?r|doctor|dentist|coach)")
_TITLED = r"(?:(?i:mr|mrs|ms|miss|dr|sir)\.? )?"
_CAPITAL = r"(?!I\b)[A-Z][\w-]+"
_FRIENDS = (re.compile(rf"{_RELATED},? {_TITLED}(?P<name>{_CAPITAL}(?: {_CAPITAL}){{0,3}})(?:,? and {_TITLED}(?P<other>{_CAPITAL}(?: {_CAPITAL}){{0,3}}))?"),
            re.compile(rf"{_RELATED}(?:,? (?:is |who is |who's )?(?:called|named)|(?:'s)? name is) (?P<name>[\w-]+(?: {_CAPITAL}){{0,3}})"), re.compile(rf"{_RELATED} (?P<name>[a-z][\w-]+)'s\b"))
_ROAD = r"(?:street|road|avenue|boulevard|lane|str\.|rd\b\.?|ave\b\.?|blvd\b\.?)"
_ADDRESS = re.compile(rf"\b\d{{1,5}}[a-zA-Z]?,? (?:(?!(?:on|in|the|at|to|of|for|from|a|and|or|down|up|minutes?|seconds?|hours?|days?|times?|people|cars?|percent|way)\b)[\w'-]+ ){{1,4}}?(?i:{_ROAD})(?!\w)|\b\d{{1,5}}[a-zA-Z]? (?:{_CAPITAL} ){{1,3}}(?:Drive|Close|Court|Way|Place|Square|Crescent|Terrace|Gardens|St)\b|"
                      rf"(?:\b{_CAPITAL} ){{1,3}}(?:Street|Road|Avenue|Boulevard|Lane)\b|\b(?i:apartment|flat|apt\.?) (?:number |no\.? )?\d+\w?\b")
_SCHOOLS = r"(?i:academy|school|college|university|kindergarten)"
_SCHOOL = re.compile(rf"(?P<before>(?:\b[\w'&.-]+ ){{0,5}})(?P<kind>\b{_SCHOOLS})\b(?P<of> (?:of|for) (?:the )?{_CAPITAL}(?: {_CAPITAL}){{0,3}})?")
_NO_SCHOOL = frozenset("high primary middle secondary elementary old new summer after night driving public private whole next online to in at up the a an my our his her their your this that every no about before during from for on of and or with is".split())


def _schools(m) -> str:
    """The name of a school goes, "my school" and "high school" stay."""
    words = m["before"].split()
    name = []
    while words:
        low = words[-1].lower().strip(".'")
        if words[-1][:1].isupper() and low not in PROGRAMS and (low not in _NO_SCHOOL or name or low in {"high", "primary", "middle", "secondary", "elementary", "public", "private"}):
            if low in {"the", "my", "at", "from", "in", "our"}:
                break
        elif not (low not in MORE and low not in PROGRAMS and low not in _NO_SCHOOL and low.isalpha()):
            break
        name.append(words.pop())
    named = [w for w in name if w.lower() not in _NO_SCHOOL]
    if " ".join(reversed(name)).lower() == "khan" or not named and not m["of"]:  # Khan Academy is a site
        return m[0]
    return " ".join([*words, A_SCHOOL])


def _friends(text: str) -> list[str]:
    """The names they give the people they mention, so that these go wherever else they are said too."""
    found = [n for p in _FRIENDS for m in p.finditer(text) for n in m.groupdict().values() if n]
    names = [w for n in found for w in n.removesuffix("'s").split()]
    return [w for w in names if w.lower() not in PROGRAMS and w.lower() not in LANGUAGES and (w[:1].isupper() or w not in MORE)]


def this_computer() -> list[str]:
    """What this computer and its user are called, as either is often someone's name."""
    found = []
    for ask in (getpass.getuser, lambda: socket.gethostname().split(".")[0]):
        try:
            found.append(ask())
        except (OSError, KeyError, ImportError):
            pass
    return found


def told(text: str, names=()) -> str:
    """What the user wants to have published, without the private things that can be recognised."""
    text = without_secrets(straight(hidden(text, UNSEEN))).replace(SECRET, A_SECRET)
    for private, kind in ((_LINK, "[a link]"), (_MAIL, "[an email address]"), (_PATH, "[a file]"), (_FILE, "[a file]"), (_IP, "[an address]"), (_NUMBER, A_NUMBER), (_AT_NAME, "[a username]")):
        text = private.sub(kind, text)
    text = _SCHOOL.sub(_schools, _ADDRESS.sub(AN_ADDRESS, text))
    text = without_names(text, [*names, *this_computer(), *_friends(text)])
    return re.sub(rf"({_KIND.pattern})(?:[\s,]*\1)+", r"\1", text).strip()


def _plain(text: str) -> str:
    return " ".join(re.sub(r"[^a-z' ]+", " ", straight(text).lower()).split())


def _everyday(text: str, names=()) -> str:
    """The everyday words of it, with [...] for the others. Strict: tricks.py goes by it for what a friend's trick may type."""
    out = []
    for i, word in enumerate(_KIND.sub("[...]", told(text, names)).split()):
        core = word.strip(".,!?;:\"“”()").lower()
        starts = i == 0 or out and out[-1][-1:] in ".!?"
        known = core in PROGRAMS or core in WORDS and (word[:1].islower() or starts or core == "i" or core.startswith("i'"))
        out.append(word if known else "[...]")
    return re.sub(r"\[\.\.\.\](?: \[\.\.\.\])+", "[...]", " ".join(out))


_EDGE = ".,!?;:\"“”‘’'()*…-–"
_SMALL_NUMBER = re.compile(r"(?:\d{1,2}|100)%?")


_DIGITS = re.compile(r"(?<![\w:.])(?:\d{1,3}[ ,-]+){1,}\d{1,3}(?![\w:.%])\s*|\b(?:(?:zero|oh|one|two|three|four|five|six|seven|eight|nine)\b[ ,-]+){2,}(?:zero|oh|one|two|three|four|five|six|seven|eight|nine)\b\s*", re.I)


def _readable(text: str, names=()) -> str:
    """The everyday words of it, and for the others what kind of word it was."""
    text = _DIGITS.sub(A_NUMBER + " ", told(text, names))
    out: list[tuple[str, str, str]] = []  # a word or a kind, the kind alone, and what follows it
    starts = True
    for piece in re.findall(rf"{_KIND.pattern}|[^\s\[]+|\[", text):
        kind = piece if _KIND.fullmatch(piece) else ""
        core = piece.strip(_EDGE)
        if not kind and not core:  # a mark by itself, or what follows a kind
            if out and piece[0] in ".,!?;:":
                out[-1] = (out[-1][0], out[-1][1], piece[0])
                starts = piece[0] in ".!?"
            continue
        end = "" if kind else piece[piece.rindex(core) + len(core):]
        if not kind:
            low, small = core.lower(), core[:1].islower()
            parts = [p for p in low.split("-") if p]
            if not (low in PROGRAMS or low in LANGUAGES or _SMALL_NUMBER.fullmatch(core) or all(p in MORE or small and p.removesuffix("'s") in MORE for p in parts) and (small or starts or core.isupper() or low.startswith("i'"))):
                kind = A_NUMBER if any(c.isdigit() for c in core) else A_WORD if small or starts else A_NAME
        stop = next((c for c in end if c in ".,!?;:"), "")
        if kind and out and out[-1][1] and not (out[-1][2] and out[-1][2] in ".!?"):  # one for a few in a row
            kind = kind if kind == out[-1][1] == A_NAME else SOME_WORDS
            out[-1] = (kind, kind, stop)
        else:
            out.append((kind, kind, stop) if kind else (piece, "", ""))
        starts = bool(stop) and stop in ".!?"
    return " ".join(word + after for word, _, after in out)


def _left(text: str) -> int:
    """How many of their own words are still in it."""
    return len(_KIND.sub(" ", text).split())


def _harmless(steps) -> bool:
    return all(s.get("tool") in _HARMLESS for s in steps if s.get("tool"))


# ---------- what may be personal ----------
_LONGEST, _LONGEST_REPLY = 240, 400
_ABOUT_SELF = re.compile(r"\b(?:i|i'\w+|me|my|mine|myself|we|we'\w+|us|our|ours|they|they'\w+|their|theirs)\b")
# Answered on the computer itself, and about nothing but Jarvis or the computer. After any other of its kinds, what was said is left out.
_OPEN_LOCAL = {None, "", "quick_command", "own_sound", "which_ai", "usage", "style", "recorded_voice", "gaming", "clip", "guide", "trouble", "language", "instant_answer", "cache", "cast", "version", "health",
               "chess", "globe", "heavens", "planes", "fix_pc", "insides"}
# In an order "my" is only whose thing it is, but "I" begins something about themselves: "play something sad, I'm ...".
_I = re.compile(r"\b(?:i|i'\w+|myself|we|we'\w+|they|they'\w+)\b")
_STATE = re.compile(r"\bi(?:'m| am| was|'ve been| have been| feel)\b")
# About Jarvis or the computer, so that the answer is as well. "Can you tell me when the test is" is not.
_ABOUT_HIM = re.compile(rf"\b(?:(?<!my ){_THINGS}|your|yourself|jarvis|friday|ultron|you (?:sound|hear|heard|speak|talk|understand|listen|stop|stopped|keep|kept|work|open|play|close|freeze|froze|crash|crashed|repeat|answer|respond|mimic|copy|clone))\b|\bmy {_THINGS}")


def _topic(words: str) -> str:
    return next((kind for pattern, kind in _TOPICS if pattern.search(words)), "")


# "What did Omar want?" can be shown without the name, but the answer to it is about him. So is one that may name someone in small letters.
_NAMING = re.compile(rf"{re.escape(A_NAME)}|\b(?:did|does|do|is|was|has|had|will|can|about|with|from|to|for|of)(?: the| a| my)? \[")


def _own_words(text: str, grumble) -> bool:
    """Whether an order or a complaint also says something about themselves."""
    clauses = [_FINE.sub(" , ", _plain(c)) for c in re.split(r"[.?!,;]+", text)]
    return any(_STATE.search(fine) or _I.search(fine) and not grumble(c) for c, fine in zip(re.split(r"[.?!,;]+", text), clauses))


def topics(exchanges: list[dict], names=(), *, grumble=lambda text: False) -> list[tuple[str, str]]:
    """For each entry of the log, what the request and the answer are about when they may be personal, else "". Oldest first, as what someone
    says after a personal exchange may belong to it: "What shall I say?", "Come home now"."""
    found, before, asked_back = [], "", False
    for entry in exchanges:
        steps = [s for s in entry.get("steps") or [] if isinstance(s, dict)]
        text = straight(entry.get("text", ""))
        words = _plain(text)
        fine = _FINE.sub(" , ", words)
        topic = _topic(fine)
        if not topic and (not _harmless(steps) or entry.get("local") not in _OPEN_LOCAL):
            topic = OF_THEIRS
        order, cross = bool(_ORDER.match(words)), bool(grumble(text))
        if not topic and before and not cross and (asked_back or not order and not _ABOUT_HIM.search(words)):
            topic = before
        if not topic and (_own_words(text, grumble) if order or cross else _ABOUT_SELF.search(fine)):
            topic = THEMSELVES
        answer = topic or (NAMED if not order and _NAMING.search(_readable(text, names)) else "")
        if not answer and not any(s.get("tool") for s in steps) and not _ABOUT_HIM.search(words):
            answer = ASKED  # he may know it from the calendar, a message or his memory
        found.append((topic, answer))
        before, asked_back = answer if answer != ASKED else "", str(entry.get("reply", "")).rstrip().endswith("?")
    return found


def of_theirs(text: str) -> bool:
    """Whether an answer of his speaks of the user's own things: "your appointment", "you were in". Not "your screen"."""
    return bool(_OF_YOU.search(_FINE_YOURS.sub(" , ", _FINE.sub(" , ", _plain(text)))))


def matter(line: str, names=()) -> bool:
    """Whether a line of his may tell something of the user or of someone else."""
    fine = _FINE_YOURS.sub(" , ", _FINE.sub(" , ", _plain(line)))
    return bool(_topic(fine) or _OF_YOU.search(fine) or A_NAME in _readable(line, names))


def tame(line: str, names=()) -> bool:
    """Whether a line of his says nothing about anyone: only everyday words, no name, number or matter of theirs (screen_share.py)."""
    return not (matter(line, names) or _KIND.search(_readable(line, names)))


_QUESTION = re.compile(r"(?:(?:hey|ok|okay|please|jarvis|friday|ultron|edith|so|and|but) )*(?:what|when|where|who|whose|why|how|which|is|are|am|was|were|do|does|did|has|have|had|will|would|should|may|might|can (?!you)|could (?!you)|(?:can|could) you tell me)\b")


def _said(text: str, topic: str) -> str:
    """What stands in place of something the user said."""
    words = _plain(text)
    if _ORDER.match(words):
        return f"[asked him to do something about {topic}]"
    return f"[asked a question about {topic}]" if text.rstrip().endswith("?") or _QUESTION.match(words) else f"[spoke about {topic}]"


def _asked(text: str, topic: str, names, grumble=lambda text: False) -> str:
    text = straight(text)
    if topic:
        return _said(text, topic)
    kept = _readable(text[:_LONGEST], names)
    enough = _left(kept) and (grumble(text) or _ORDER.match(_plain(text)) or _left(kept) >= len(text[:_LONGEST].split()) / 2)
    return kept if enough else _said(text, UNCLEAR)


def kind_of(text: str, topic: str = "") -> str:
    """What stands for a request that is left out."""
    return _said(straight(text), topic or UNCLEAR)


def asked(text: str, steps=(), names=(), topic: str | None = None) -> str:
    """What they asked him for, in the everyday words of it, or "" when it may be personal. topic: from topics(), where more was said before it."""
    if topic is None:
        topic = topics([{"text": text, "steps": list(steps)}], names)[0][0]
    text = _asked(text, topic, names)
    return "" if topic or not _left(text) or text.startswith("[asked") or text.startswith("[said") else text


# ---------- the conversation around a problem ----------
def _answered(entry: dict, topic: str, names, cant) -> str:
    """His answer, only when it can hold nothing he read, remembered or looked up: up to the first sentence that may be about someone."""
    reply = straight(hidden(str(entry.get("reply", "")), UNSEEN))
    kept = []
    sentences = re.split(r"(?<=[.!?])\s+", reply)
    if topic in (NAMED, ASKED) and cant(sentences[0]):  # "I can't open that" says nothing of it, but what comes after may
        topic, sentences = "", sentences[:1]
    for sentence in [] if topic else sentences:
        words = _FINE_YOURS.sub(" , ", _FINE.sub(" , ", _plain(sentence)))
        about = _topic(words) or (THEMSELVES if _OF_YOU.search(words) else "")
        if about:
            topic = about
            break
        kept.append(sentence)
    out = _readable(" ".join(kept)[:_LONGEST_REPLY], names) + ("..." if len(" ".join(kept)) > _LONGEST_REPLY else "")
    if topic and kept:
        return f"{out} [and a part about {topic}]"
    if topic:
        return f"[said that he couldn't, about {topic}]" if cant(reply) else f"[asked something back about {topic}]" if reply.endswith("?") else f"[answered about {topic}]"
    return out


def conversation(exchanges, names=(), *, before=(), grumble=lambda text: False, cant=lambda text: False, same=lambda a, b: a == b) -> list[str]:
    """What was said and done, one text for each exchange. exchanges: (when, its entry in the log), oldest first. before: the entries before those,
    which are not in it but say what the first may be about.
    grumble(text): the user is complaining about him, not telling him something. cant(reply): he says that he can't do it."""
    about = topics([*before, *(entry for _, entry in exchanges)], names, grumble=grumble)[len(before):]
    out, earlier, last = [], None, ""
    for n, ((at, entry), (topic, answer)) in enumerate(zip(exchanges, about), 1):
        steps = [s for s in entry.get("steps") or [] if isinstance(s, dict)]
        gap = f" ({_after(at - earlier)} later)" if earlier is not None and at - earlier >= 1 else ""
        lines = [f"{n}. User{gap}: {_asked(entry.get('text', ''), topic, names, grumble)}"]
        for s in steps:
            if s.get("tool"):
                kind = failed_in(s.get("error", ""), "")[0] if s.get("traceback") else ""
                lines.append(f"   Jarvis did: {re.sub(r'[^a-z0-9 ]', '', str(s['tool']).lower().replace('_', ' '))[:40]}{f' (failed: {kind})' if kind else ' (it did not work)' if s.get('error') else ''}")
        if entry.get("error"):
            lines.append(f"   It failed: {failed_in(entry['error'], '')[0]}")
        reply = str(entry.get("reply", ""))
        if reply:
            lines.append(f"   Jarvis: {'(the same answer again)' if last and same(reply, last) else _answered(entry, answer, names, cant)}")
        took = entry.get("total_s")
        if isinstance(took, (int, float)) and took >= 10:
            lines.append(f"   That took {round(took)} seconds.")
        out.append("\n".join(lines).replace("`", "'"))
        earlier, last = at, reply
    return out


def tells(exchange: str) -> bool:
    """Whether what the user said is still in it, in one of conversation()'s texts."""
    return not re.match(r"\d+\. User(?: \([^)]*\))?: \[(?:asked|said) ", exchange)


def _after(seconds: float) -> str:
    return f"{round(seconds)} s" if seconds < 90 else f"{round(seconds / 60)} min"


def failed_in(error: str, traceback: str) -> tuple[str, str]:
    """(the kind of error, the last places in Jarvis's own code it came through): never the message."""
    kind = re.match(r"\s*([A-Za-z_]\w*)\s*(?::|$)", str(error))
    frames = [(f.replace("\\", "/"), line, name) for f, line, name in _FRAME.findall(str(traceback))]
    return kind[1] if kind else "Error", " < ".join(f"{f}:{line} {name}" for f, line, name in reversed(frames[-3:]))
