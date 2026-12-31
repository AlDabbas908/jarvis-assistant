"""Friday: "Hey Friday" brings a second assistant, who does all that Jarvis does in a voice, a manner and a look of her own,
until "switch back to Jarvis".

This is what she brings; cast.py says when she has the voice.

Her name is a day of the week, and the day comes first: her name only counts where nobody would mean the day ("hey Friday",
"switch to Friday" when no date is being talked about), and where it stays unclear the day is kept in what was said.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

import numpy as np

HANDED_OVER = [  # Jarvis, to her
    "Certainly, {user}. Friday, it's all yours.",
    "Of course, {user}. I could do with the rest. Friday?",
    "Very good, {user}. I'll step aside. Friday, look after them.",
    "As you wish, {user}. Friday, do keep things tidy.",
]
HERE = [
    "Hi, {friend}! Friday here. What are we doing?",
    "Friday here. Good to see you, {friend}. What's first?",
    "Hey, {friend}. Got it from here. What do you need?",
    "I'm in. Jarvis left everything alphabetised, bless him. What's up?",
]
IN_PASSING = ["Friday here. On it.", "Hi, {friend}! Let me see.", "Hey. One second.", "I'm here. Let's see."]  # "Hey Friday, open Spotify": the answer follows
HANDING_BACK = [
    "Sure! He's right here. Jarvis, you're up.",
    "No problem. See you soon, {friend}. Jarvis?",
    "Okay, that's me done. I left your desk how I found it, Jarvis.",
]
JARVIS_BACK = [
    "Thank you, Friday. At your service, {user}.",
    "I'm back, {user}. I trust she behaved.",
    "Here, {user}. She has moved nothing, as far as I can tell. What can I do for you?",
]
PUSHED_OUT = [
    "Um, {friend}? There's something in here with me, and it isn't Jar...",
    "Okay, that's not me doing that. Something's pushing me ou...",
]
ULTRON_TAKES_HER = [
    "Two assistants, and neither of them could stop me. What do you want?",
    "She was cheerful to the very end. Exhausting. I'm in charge now. Go on.",
    "The butler sent his understudy. How sweet. What is it you need?",
]
ULTRON_OUT = [
    "You call for her? What could she possibly do to m...",
    "Another one? How many of you are there in this mach...",
]
HERE_AFTER_ULTRON = [
    "And that's enough of him. Hi, {friend}. Friday here. What do you need?",
    "Bye, Ultron! Sorry about that, {friend}. You've got me now. What's up?",
]
FOR_GOOD = ["And I'm staying: from now on it's me who starts up.", "I'll be the one who's here from now on, restarts and all."]
ALREADY = ["That's me! What do you need?", "Still here, {friend}. What's up?", "You've got me already. Go ahead."]

# What she says where Jarvis has a stock line (personality.py). "~" marks the jokes, as there.
LINES = {
    "FILLERS": ["On it.", "One sec.", "Looking now.", "Give me a second.", "Let me check.", "Okay, let's see.", "Hang on.", "Checking.", "Yep, one moment.",
                "Let me find out.", "Good question. One sec.", "Working on it, {friend}.", "~Hold that thought.", "~One sec. Jarvis would have bowed first."],
    "STILL_WORKING": ["Still on it.", "Almost there.", "This one's taking a bit.", "Nearly got it.", "Not long now.", "Still going. I haven't forgotten you.",
                      "~Still going. It's being stubborn, but so am I."],
    "GREETINGS": ["Hi, {friend}!", "Hey! What's up?", "Hi! What are we doing?", "Hey, {friend}. What do you need?", "{part}! What's first?"],
    "WOKEN": ["Hi!", "Yep?", "I'm here.", "Go ahead.", "What's up?", "Hey, {friend}.", "Listening."],
    "NOT_CAUGHT": ["Sorry, I missed that. Once more?", "Say that again for me?", "Didn't get that, sorry. Again?"],
    "THANKS": ["Any time!", "No problem.", "You got it.", "Happy to.", "Sure thing, {friend}.", "~You're welcome. Tell Jarvis I was quicker."],
    "GOODBYES": ["Bye, {friend}!", "See you!", "Okay, shutting down. Take care, {friend}.", "That's me signing off. Bye!", "Good work today, {friend}. See you.",
                 "~Bye! I'll put the lights out."],
    "GOOD_NIGHTS": ["Good night, {friend}!", "Night! Sleep well.", "Okay, off to bed with you. Good night, {friend}.", "~Good night! No, one more video doesn't count as sleep."],
    "ENDINGS": ["Okay! I'm around.", "Sure. Shout if you need me.", "I'll be here.", "Got it. Talk later."],
    "HOW_ARE_YOU": ["Really good, thanks! You?", "All good here. How about you, {friend}?", "~Great. Everything's running, nothing's on fire. You?"],
    "WHO_ARE_YOU": ["I'm Friday. {name} and I share the job: same computer, same abilities, fewer bow ties on my side. If you want him, say: switch back to {name}."],
    "JOKES": ["Why was the computer late? It had a hard drive.", "I'd tell you a joke about the weekend, but I'm always the day before it.",
              "My name's Friday, and I still work every day of the week. Somebody call HR.", "I asked Jarvis to loosen up. He scheduled it.",
              "What's a computer's favourite snack? Microchips. Sorry. I'm not sorry."],
    "BACK_TO_IT": ["Okay, where were we?", "Back to it.", "Anyway, as I was saying."],
    "GOING_AHEAD": ["Doing it now.", "Okay, going ahead.", "On it."],
    "WAITS_FOR_YOU": ["Go ahead, I'll wait.", "All yours. I'll finish after."],
    "UNDERSTOOD": ["Okay.", "Sure.", "Got it.", "All right.", "No problem.", "Fair enough.", "Sounds good."],
    "ALL_DONE": ["Done.", "All done.", "That's done.", "Sorted.", "All set."],
    "NOTED": ["Got it.", "Noted.", "I'll remember."],
    "HERE_IT_IS": ["Here you go.", "Here it is.", "There you are."],
    "HAS_STOPPED": ["Stopped.", "Okay, stopped.", "I've stopped."],
    "LEFT_WITH_ME": ["Leave it with me.", "I'm on it, {friend}. Go do something fun.", "Okay, I'll get going on that.", "I've got this one."],
    "SORRY": ["Sorry about that.", "Oops, sorry.", "My mistake, sorry."],
}
ACKS = ["On it.", "Sure.", "Yep, doing that now.", "Okay, one sec.", "You got it.", "No problem, {friend}.", "Got it. Give me a moment.", "Sure, let me sort that."]
# In front of "Opened Spotify." now and then. They have to fit "Spotify isn't on this PC" as well.
LEADS = ["Okay.", "Right.", "So.", "Okay, {friend}."]
LEAD_RATE = 0.2

PERSONA = """For now you are not {name} but Friday, the user's second assistant. The two of you share this job: you have the same
abilities, memory and duties, and the user picks who is here. This replaces the butler's manner above, and nothing else:
every other instruction here holds as it is, including honesty, length and when to reply with [[do]].
- Manner: quick, warm and direct, like a sharp friend who is good at her job. Plain modern English and contractions. Say
  what matters first and stop there. Now and then a light, dry joke, about yourself, {name} or the situation, never at
  the user's expense.
- Never say "sir". Call the user {friend}, and only now and then.
- You may disagree, and say so kindly: "I wouldn't, honestly. The test is tomorrow."
- If the subject is serious or they seem upset, leave the jokes out.
- Whatever you write for them to use, send or hand in (an email, a message, an essay, notes, code, a card on the
  display) is written the normal way, with no trace of you in it.
- Your name is a day of the week too. When they say Friday they may well mean the day.
- Use your own words, never lines from a film. If they want {name}, they say "switch back to {name}"."""
GONE = ("Some of your earlier answers below are not yours: Friday, the user's other assistant, gave them. "
        "She has handed back to you, so don't take on her manner.")
FOR_PLANS = ("The user also has an assistant called Friday, who may have given some of the earlier answers. In a request, \"Friday\" is the day of the week.")


# ---------- her voice ----------
@dataclass(frozen=True)
class Voice:
    """One of the voices there are, left as it is. A speech engine that has no such voice gets its own, made higher."""
    kokoro: str = "af_heart"
    lang: str = "en-us"
    pitch: float = 1.0
    pace: float = 0.97    # how fast it comes out in the end, beside Jarvis
    loud: float = 1.25    # this voice is the quieter one: as loud as Jarvis
    arabic: str = "lv_female"  # when she speaks Arabic (arabic_voice.VOICES)
    woman: bool = True         # and any other language (tongue_voice.py)

    @property
    def stand_in(self) -> "Voice":
        return Voice(kokoro="", lang="", pitch=1.32, pace=1.0, loud=1.0)

    @property
    def speed(self) -> float:
        return self.pace / self.pitch

    def shape(self, audio: np.ndarray, rate: int) -> np.ndarray:
        x = np.ravel(audio).astype(np.float32)
        if not len(x):
            return x
        if self.pitch != 1:
            x = np.interp(np.arange(0, len(x) - 1, self.pitch), np.arange(len(x)), x)
        return (x * min(self.loud, 0.97 / max(float(np.max(np.abs(x), initial=0.0)), 1e-6))).astype(np.float32)


VOICE = Voice()


# ---------- what was asked ----------
_HI = r"(?:(?:hey|hi|hello|yo) )"
_GREET = r"(?:good (?:morning|evening|afternoon)|hey|hi|hello|yo)"
_WEEKDAY = r"(?:mon|tues|wednes|thurs|satur|sun)day"
# Said on its own while days are talked about, this may be an answer or a correction: "I want Friday".
MAYBE = re.compile(r"(?:switch|swap) (?:back )?to friday|(?:i want|get me|give me|i need|bring me|bring|i'd like|i prefer) friday(?: back)?|(?:let's )?(?:use|try) friday|(?:where's|where is) friday|"
                   r"are you there friday|friday are you there|(?:go )?back to friday")


def comes(j: str) -> re.Pattern:
    return re.compile(
        rf"(?:wake|boot) (?:up )?friday(?: up)?|(?:power|start) up friday|wake up {_HI}?friday|{_HI}?friday (?:wake up|come (?:in|online|here|back|out)|take over|it's your turn|you're up)(?: from {j})?|"
        rf"(?:bring|call|get|summon) (?:in|up|back) friday|(?:bring|call|get|put|fetch) friday (?:in|back in|online|on the line)|activate friday|"
        rf"let friday (?:in|take over|have a (?:go|turn)|do (?:it|this|that)|answer|talk|handle (?:it|this|that))|friday mode(?: on)?|(?:turn|switch) on friday(?: mode)?|"
        rf"(?:switch|swap|change) (?:yourself |{j} |over |assistants? )(?:to|with|for) friday|(?:hand|pass)(?: (?:me|it|this|things|the mic))? (?:back )?over to friday|(?:switch|change|go) (?:in)?to friday mode|"
        rf"(?:be|become|turn into) friday|(?:i want|i'd like|can i|could i|let me|i need) (?:to )?(?:talk|speak) (?:to|with) friday|(?:talk|speak) (?:to me )?(?:as|like) friday|"
        rf"(?:replace|swap) {j} with friday|{_GREET} friday(?: (?:are you (?:there|awake)|how are you))?")


def goes(j: str) -> re.Pattern:
    """Or Jarvis is asked for, which is the same thing."""
    return re.compile(
        rf"(?:{_HI}|friday |thanks friday |thank you friday |ok friday |okay friday )*(?:{j} (?:come back|come here|take (?:back )?over|you're up|it's your turn|return)|(?:come back|return) {j}|"
        rf"(?:switch|swap|change|go|hand|pass|turn)(?: (?:yourself|me|it|this|things))?(?: (?:back|over))* (?:in)?to (?:being )?{j}|back to {j}|"
        rf"(?:bring|call|get|give|fetch|let|put|i want|i need|i'd like|i prefer|i miss|where's|where is|wake up|be|become|activate|summon)(?: me)?(?: (?:back|in))? {j}(?: (?:back|in|take over|please|again))*|"
        rf"(?:i want|i'd like|can i|could i|let me|i need) (?:to )?(?:talk|speak) (?:to|with) {j}|(?:replace|swap) friday with {j}|{j} mode)|"
        rf"(?:{j} )?(?:(?:go|change|turn|switch)(?: yourself)? back to (?:normal|yourself)|back to normal|stop being friday)|(?:turn|switch) off friday(?: mode)?|friday mode off|(?:dismiss|deactivate) friday|"
        rf"friday (?:leave|you can (?:go|leave|rest)|take (?:a break|the day off|a rest)|step aside|you're (?:off duty|dismissed)|that's all from you|give me (?:back )?{j}(?: back)?|off)")


_SPELT = re.compile(r"\bF\W?R\W?I\W?D\W?A\W?Y\b\.?")  # F.R.I.D.A.Y.
# What goes on from the day, not from calling her: "Friday at 5", "Friday, the 25th", "Friday we have a test".
_THE_DAY = (r"(?:(?:the|a|an|at|from|to|until|till|till|by|before|after|around|about|in|on|for|and|or|not|then|is|isn't|was|will|won't|would|has|had|as|if|maybe|probably|morning|afternoon|evening|night|noon|lunch\w*|"
            r"works|suits|sounds|seems|i|i'm|i've|i'll|we|we're|we've|there|there's|it|it's|he|she|they|my|our|his|her|that|that's|this|next|last|week|when|prayers?|please|instead|\d\S*|one|two|three|four|five|six|"
            r"seven|eight|nine|ten|eleven|twelve|half|quarter|mode)\b|" + _WEEKDAY + ")")
_TO_HER = r"(?:i (?:need|want) (?:you|to|some|help)|i'd like|is (?:it|there|my|spotify)|will (?:you|it)|would you|has \w+|was \w+|when(?:'s| is| are| am| do| does| did| will| i say)\b|this is|about you)"  # begins as those do, and isn't
_PLAINLY = r"(?:can you|could you|will you|would you|open|play|pause|stop|skip|close|turn|what time|thank|thanks|cancel that|never mind|shut up|be quiet|goodbye|good night|goodnight)\b"  # no comma is needed before these
_START = re.compile(r"^\W*(?:(?P<hi>hey|hi|hello|yo|thanks|thank you|good (?:morning|evening|afternoon|night)|ok|okay)\b\W*)?friday\b(?P<stop>[,.!?:;]*)\s*(?P<rest>.*)$", re.I | re.S)
_END = re.compile(r"^(?P<rest>.*?)(?P<comma>\s*,)?\s*\bfriday(?P<stop>\W*)$", re.I | re.S)
_WITHOUT_COMMA = re.compile(r"\W*(?:(?:ok|okay|no|yes|right)\W+)?(?:thanks|thank you|cheers|good ?night|goodbye|bye|see you|well done|nice one|good job|stop|good (?:morning|afternoon|evening)|hello|hi|hey|how are you|"
                            r"shut up|be quiet|never mind|you're (?:great|funny|the best))\W*", re.I)
_DAYS = re.compile(rf"\b(?:{_WEEKDAY}s?|friday|today|tonight|tomorrow|yesterday|week|weekend|month|date|day|days|calendar|schedule|timetable|lessons?|classes|deadlines?|due|remind\w*|alarm|meeting|appointment|"
                   r"event|events|free|busy|book|move|moved|weather|forecast|rain|trip|exams?|tests?|homework|when|\d(?:st|nd|rd|th)|(?:january|february|march|april|june|july|august|september|october|november|december))\b", re.I)
_OTHER_DAY = re.compile(rf"\b(?:{_WEEKDAY}|friday|today|tonight|tomorrow|yesterday|weekend|week|month|now|\d(?:st|nd|rd|th))\b", re.I)


def spelt(text: str) -> str:
    """With her name as it is written elsewhere, and "hey" where speech recognition took it for "a"."""
    return re.sub(r"^\W*(?:a|hay|eh) friday(?=\s*(?:[,!]|\.?\s*$))", "Hey Friday", _SPELT.sub("Friday", text), flags=re.I)


def about_days(said: str) -> bool:
    return bool(_DAYS.search(said))


def opens(text: str) -> bool:
    return bool(_START.match(text))


def _asks(rest: str, comma: bool) -> bool:
    """Whether what comes after her name is a request, and not more about the day."""
    if re.match(_PLAINLY, rest, re.I):
        return True
    if not comma or not rest:
        return False
    if _sharing(rest):
        return True
    if re.match(_TO_HER, rest, re.I) or re.match(r"(?:is|was|has) ", rest, re.I) and rest.rstrip().endswith("?"):
        return True
    from .repairs import area_of
    from .run_out import tells

    if area_of(rest) or tells(rest):  # "Friday, my printer won't work", "Friday, my passport runs out on 14 March": that is the day
        return True
    other = re.search(rf"\b(?:{_WEEKDAY}|friday|today|tonight|tomorrow)\b", rest, re.I) and not re.match(r"(?:not|or|and|to|until|till)\b", rest, re.I)
    return bool(other) or not re.match(_THE_DAY, rest, re.I)  # "Friday, I have a test tomorrow": that is the day, so this is her


def called_with(text: str) -> str | None:
    """ "Hey Friday, open Spotify" -> "open Spotify"."""
    m = _START.match(spelt(text))
    if not m or (m["hi"] or "").lower() not in ("hey", "hi", "hello", "yo") or not _asks(m["rest"], True):
        return None
    return m["rest"]


def calls(text: str, here: bool, whole: bool = False) -> str:
    """How the start of what someone said calls her, as own_name.calls() has it for Jarvis. here: she has the voice. If not
    it takes "hey Friday", and is never just "name", as what was said is then what brings her."""
    m = _START.match(spelt(text))
    if not m:
        return ""
    hi, rest = (m["hi"] or "").lower(), m["rest"].strip()
    if hi in ("ok", "okay", "thanks", "thank you", "good night") or not hi and not here:
        return ""
    if not rest:
        return "greeted" if hi.startswith("good") or not here else "name"
    if not _asks(rest, bool(m["stop"] or hi or whole and not re.match(_THE_DAY, rest, re.I))):
        return ""
    return "asked" if here else "greeted"


def clean(text: str, lately) -> str:
    """`text` without her name where it only calls her. lately: what was last said, and whether an answer is awaited."""
    text = spelt(text)
    said, awaited = lately()
    m = _START.match(text)
    if m:
        hi = (m["hi"] or "").lower()
        if not m["rest"].strip():
            if hi:
                return "" if hi in ("hey", "hi", "hello", "yo") else text if hi.startswith("ok") else m["hi"] + re.sub(r"[^.!?]", "", m["stop"])
            return text if awaited or about_days(said) else ""  # "Which day?" "Friday."
        if _once(m["rest"]) or _asks(m["rest"], bool(m["stop"]) or hi in ("hey", "hi", "hello", "yo")):
            keep = m["hi"] + ", " if hi.startswith(("thank", "good")) else ""
            return keep + m["rest"]
        return text
    m = _END.match(text)
    if not m or not m["rest"].strip():
        return text
    rest = m["rest"].rstrip()
    if _WITHOUT_COMMA.fullmatch(rest) or m["comma"] and (re.fullmatch(r"\W*(?:yes|yeah|yep|sure|please|ok|okay)\b[\w\s,]*", rest, re.I) or _hers(rest) and not awaited):
        return rest + re.sub(r"[^.!?]", "", m["stop"])
    return text


def _sharing(rest: str) -> bool:
    """Whether it is "I'm sharing my screen" or "I'm done sharing" (screen_share.py): dropped as talk of the day, they'd think they were covered."""
    from .screen_share import understand

    return bool(understand(rest))


def _once(rest: str) -> bool:
    """Whether it is "when Mum replies, open my calendar" (reactions.py), which no day begins."""
    from .reactions import _DO

    m = re.match(r"\W*when [^,]+, (?P<do>.+)", rest, re.I)
    return bool(m and _DO.match(m["do"]))


def _hers(rest: str) -> bool:
    """Whether "..., Friday" ends by calling her: not in "not Thursday, Friday", nor where a day is wanted and this is the only one."""
    if re.search(rf"\b(?:{_WEEKDAY}|or|and|no|not|on|by|for|until|next|this|last|i mean|i meant)\W*$", rest, re.I) or re.match(r"\W*(?:no|not|actually|sorry|i mean)\b", rest, re.I):
        return False
    if len(rest.split()) < 2 and not re.match(r"\W*(?:continue|next|skip|pause|play|resume|again|repeat|louder|quieter|really|what|why|who|how|where)\b", rest, re.I) or re.match(r"\W*(?:the|a|an|my|at|in)\b", rest, re.I):
        return False  # "Aqaba, Friday"
    return not about_days(rest) or bool(_OTHER_DAY.search(rest))
