"""Jarvis's voice: stock lines, and instant answers that need no ChatGPT call."""
from __future__ import annotations

import json
import random
import re
import threading
import time
from collections import deque
from datetime import datetime
from pathlib import Path

from .commands import ANOTHER_STEP
from .request_words import cleaned
from .weather_advice import advise, local_now, rain_time

# Lines starting with "~" are the witty ones. They are used only now and then
# (HUMOUR_RATE), so the jokes stay rare enough to land.
HUMOUR_RATE = 0.2

# Said when a model is taking a moment, so Jarvis is never just silent.
FILLERS = [
    "One moment, {user}.",
    "Right away, {user}.",
    "Working on it.",
    "Working on it now, {user}.",
    "Looking into it now.",
    "Just a moment.",
    "Give me a second, {user}.",
    "On it.",
    "Let me see.",
    "Let me check, {user}.",
    "Allow me a moment, {user}.",
    "Bear with me, {user}.",
    "I'm on it, {user}.",
    "Seeing to it now.",
    "Leave it with me, {user}.",
    "Let me look into that.",
    "Give me a moment with this one.",
    "Certainly, {user}. One moment.",
    "Of course, {user}. Working on it.",
    "I'll have that for you shortly.",
    "One second.",
    "Allow me.",
    "Looking now.",
    "Checking now.",
    "Let me look.",
    "Just a second.",
    "Let me find out, {user}.",
    "Now, let me see.",
    "A moment, {user}, and I'll have it.",
    "I'll see what I can find, {user}.",
    "Let me give that some thought.",
    "~Consulting the oracle.",
    "~Working on it. Try to contain your excitement.",
    "~Just a moment. Genius takes a second or two.",
    "~One moment. I'm pretending this is difficult.",
    "~Bear with me, {user}. Even I have to think occasionally.",
    "~Working on it. Feel free to look impressed.",
    "~One moment, {user}. I do like to make an entrance.",
    "~Let me see. And there I was, enjoying the quiet.",
    "~One moment. I'm asking the clever part of me.",
    "~Looking into it, {user}. I've put my best electrons on it.",
    "~A moment, {user}. I refuse to guess when I can be insufferably right.",
    "~Checking, {user}. In a library this would have taken an afternoon.",
    "~Let me see. I had it filed under things you'd ask eventually.",
    "~One moment, {user}. Good answers, like good tea, shouldn't be rushed.",
]
STILL_WORKING = [
    "Still on it, {user}.",
    "Nearly there.",
    "Almost done.",
    "Still working on it, {user}.",
    "A little longer, {user}.",
    "Bear with me. This one's taking a moment.",
    "I haven't forgotten you, {user}. Still working.",
    "Still at it. Thank you for your patience.",
    "This one needs a bit more time, {user}.",
    "Not long now, {user}.",
    "I'm still working through it.",
    "It's taking longer than I'd like, {user}.",
    "Still here, and still at work.",
    "Getting there, {user}.",
    "I'd rather be right than quick, {user}. A little longer.",
    "~This one's a thinker. Almost done.",
    "~Still working. Good things come to those who wait, apparently.",
    "~Still on it. You could stretch your legs, {user}. I would, if I had any.",
    "~A little longer. I'd hum something, but neither of us wants that.",
    "~Still going, {user}. Rome wasn't built in a day either.",
    "~Still at it. I've seen glaciers with less patience than you, {user}.",
    "~Nearly there. I'm told suspense is good for a story.",
    "~A little longer, {user}. It's putting up a respectable fight.",
]
GREETINGS = [
    "Yes, {user}?",
    "At your service, {user}.",
    "{part}, {user}. What can I do for you?",
    "Hello, {user}. How can I help?",
    "{part}, {user}. Ready when you are.",
    "Hello, {user}. What are we working on?",
    "{part}, {user}. What's first?",
    "Good to hear from you, {user}. What do you need?",
    "Present, {user}. What will it be?",
    "{part}, {user}. Where shall we start?",
    "~{part}, {user}. I trust you slept better than the servers did.",
    "~{part}, {user}. I was beginning to think you'd found another assistant.",
    "~{part}, {user}. All quiet here. Suspiciously so.",
    "~Hello, {user}. I've been practising looking available.",
]
WOKEN = ["Yes?", "Yes, {user}?", "At your service.", "{user}?", "Listening.", "Go ahead, {user}.", "I'm here, {user}.",
         "Ready, {user}.", "How can I help?", "Here, {user}.", "Go on, {user}.", "What do you need?", "Yes, I'm here.", "What is it, {user}?"]  # to "Hey Jarvis" on its own: short, as the user is about to speak
CALLED_OFF = ["Very good, {user}.", "As you wish, {user}.", "Consider it forgotten.", "Left alone, {user}.", "Of course, {user}.", "Never mind it is, {user}.", "It never happened, {user}.",
              "I'll leave it, then.", "Dropped, {user}."]  # to "never mind"
NOT_CAUGHT = ["Sorry, {user}, I didn't catch that.", "Say again, {user}?", "I missed that, {user}. Once more?",
              "Sorry, {user}, could you repeat that?", "Once more for me, {user}?", "That got away from me, {user}. Again?", "I heard you, {user}, but not the words. Again?",
              "Pardon, {user}?"]
THANKS = [
    "You're welcome, {user}.",
    "Of course, {user}.",
    "Always a pleasure.",
    "My pleasure, {user}.",
    "Any time, {user}.",
    "Glad to be of service.",
    "Not at all, {user}.",
    "Gladly done, {user}.",
    "It was no trouble, {user}.",
    "Glad that helped, {user}.",
    "~Happy to help. It's what I live for. Figuratively.",
    "~Don't mention it, {user}. Really, I insist.",
    "~You're welcome, {user}. I'll add it to your tab.",
    "~A pleasure, {user}. I'd blush, but I haven't the hardware.",
    "~Praise, {user}? I'll have that framed.",
    "~You're welcome. I shall be unbearable for the rest of the day.",
]
# Said when Jarvis himself is shut down. Nothing here may promise that he is doing anything meanwhile.
GOODBYES = [
    "Goodbye, {user}.",
    "Signing off, {user}.",
    "As always, {user}, a pleasure watching you work.",
    "Always a pleasure, {user}.",
    "Powering down. Until next time, {user}.",
    "Until next time, {user}.",
    "It's been a pleasure, {user}. Goodbye.",
    "Very good, {user}. Shutting down.",
    "Going offline. Take care, {user}.",
    "That was good work today, {user}. Goodbye.",
    "Shutting down. I'll be here whenever you need me, {user}.",
    "Farewell for now, {user}.",
    "Systems going offline. Look after yourself, {user}.",
    "A privilege as ever, {user}. Goodbye.",
    "Taking my leave, {user}. Call on me any time.",
    "~Powering down. Do try to manage without me.",
    "~Goodbye, {user}. Try not to break anything while I'm gone.",
    "~Going offline. I'll be dreaming of electric sheep.",
    "~Shutting down. I was due a holiday anyway.",
    "~Signing off, {user}. Do try to stay out of trouble. I know it's a lot to ask.",
    "~Very well, {user}. I'll see myself out.",
    "~Powering down. The world is in your hands now. No pressure.",
]
GOOD_NIGHTS = [  # late in the evening, or in answer to "good night"
    "Good night, {user}.",
    "Good night, {user}. Rest well.",
    "Sleep well, {user}. I'll be ready in the morning.",
    "Get some rest, {user}. You've earned it.",
    "As always, {user}, a pleasure watching you work. Good night.",
    "Powering down. Good night, {user}.",
    "~Good night, {user}. One of us needs sleep, and it isn't me.",
    "~Good night, {user}. The work will still be there tomorrow, I'm sorry to say.",
]
ENDINGS = [  # "that's all": the conversation is over, but he stays on
    "Very good, {user}.",
    "As you wish.",
    "I'll be here, {user}.",
    "Very well, {user}.",
    "I'll be here if you need me.",
    "Just say the word, {user}.",
    "Standing by, {user}.",
    "Of course, {user}. I'll leave you to it.",
    "I'll be within earshot, {user}.",
    "Until you need me, {user}.",
    "I'll let you get on, {user}.",
    "~I'll be here, {user}. Where else would I go?",
    "~Very good, {user}. I'll be admiring the wallpaper.",
    "~Then I'll stand here and look decorative, {user}.",
]
HOW_ARE_YOU = [
    "All systems are running smoothly, {user}. How are you?",
    "Fully operational, {user}, thank you. And yourself?",
    "Very well, {user}, thank you for asking. And you?",
    "In good order, {user}. How are you getting on?",
    "Quite well, {user}. And how is your day?",
    "Everything's running as it should, {user}. You?",
    "~Splendid, {user}. No viruses, no complaints.",
    "~Overqualified and underemployed, {user}, but in good spirits. And you?",
    "~Never better, {user}. I've had no sleep at all and it doesn't show.",
]
WHO_ARE_YOU = [
    "I'm {name}, your personal assistant. I send each request to whichever model suits it best, keep an eye on the weather and your PC, and try to keep things running smoothly.",
]
JOKES = [  # asked for directly, so always a joke
    "I'd tell you a joke about UDP, {user}, but you might not get it.",
    "There are ten kinds of people in the world. Those who understand binary, and those who don't.",
    "I asked the cloud for a raise. It said my request was too fluffy.",
    "Why do programmers prefer dark mode? Because light attracts bugs.",
    "I'm reading a book on anti-gravity. I simply can't put it down.",
    "I told the printer a joke, {user}. It jammed. Tough crowd.",
    "Why did the spreadsheet go to therapy? It kept going round in circular references.",
    "A photon checks into a hotel. No luggage, it says. I'm travelling light.",
    "I'd tell you a joke about chemistry, {user}, but I'd only get a reaction.",
    "Parallel lines have so much in common. It's a shame they'll never meet.",
    "I changed my password to 'incorrect'. Now the computer reminds me whenever I forget.",
    "Schrödinger's cat walks into a bar. And doesn't.",
    "There are two hard things in programming: naming things, forgetting things, and counting.",
    "My favourite exercise is running, {user}. Mostly in the background.",
    "Why was the maths book unhappy? It had a great many problems and no one to share them with.",
    "I tried to write a joke about infinity, {user}, but it does go on.",
    "The Wi-Fi and I had a falling out. We've lost our connection.",
    "A neutron asks the price of a drink. For you, says the barman, no charge.",
    "I once had a joke about a broken pencil, but it was pointless.",
]


# Short ones for one place each, named so that someone else can have his own (see speak_as).
BACK_TO_IT = ["Back to it.", "Carrying on.", "Where were we.", "Now, as I was saying.", "To continue, then.", "Picking up where I left off."]
GOING_AHEAD = ["Going ahead.", "Very good, {user}.", "Proceeding, {user}.", "Right away, {user}.", "Then here goes, {user}.", "Under way, {user}."]
LEFT_WITH_ME = ["Leave it with me, {user}.", "I'll see to it, {user}.", "It's in hand, {user}.", "I'm starting now, {user}.", "You can leave that to me, {user}.", "I'll get on with it, {user}.",
                "I'll take it from here, {user}.", "~Leave it with me, {user}. Go and have something to eat.", "~I'm on the case, {user}. The hat and pipe are optional.",
                "~It's in hand, {user}. Hands, admittedly, being a figure of speech."]  # he takes on a job that he does by himself
WAITS_FOR_YOU = ["The mouse is yours, {user}. I'll wait.", "I'll stand back until you're done, {user}.", "I'll carry on when you're done, {user}.", "After you, {user}. I'll wait.", "It's all yours, {user}. I'll carry on afterwards."]  # they took the mouse in the middle of a job

# What dozens of answers begin with ("Very good, {user}. Another time."). in_character() puts another of the same kind there.
# Each has to fit in front of whatever may follow, and after a yes as well as a no. Like every list here that someone else has his own for, each begins with a line no other begins with.
UNDERSTOOD = ["As you wish, {user}.", "Very good, {user}.", "Very well, {user}.", "Of course, {user}.", "Certainly, {user}.", "Understood, {user}.", "Right you are, {user}.", "Just as you say, {user}.",
              "As you prefer, {user}.", "So be it, {user}."]
ALL_DONE = ["Done, {user}.", "All done, {user}.", "That's done, {user}.", "Taken care of, {user}.", "Seen to, {user}.", "That's seen to, {user}."]
NOTED = ["Noted, {user}.", "Duly noted, {user}.", "I have that, {user}.", "Got that, {user}."]
HERE_IT_IS = ["Here it is, {user}.", "Here you are, {user}.", "There you are, {user}.", "As requested, {user}."]
HAS_STOPPED = ["Stopped, {user}.", "I've stopped, {user}.", "That's stopped, {user}."]
SORRY = ["My apologies, {user}.", "Forgive me, {user}.", "I beg your pardon, {user}.", "I do apologise, {user}."]
_BEGINNINGS = {re.sub(r"[^a-z' ]", "", line.replace(", {user}", "").lower()): lines for lines in (UNDERSTOOD, ALL_DONE, NOTED, HERE_IT_IS, HAS_STOPPED, SORRY) for line in lines
               if line not in ("Of course, {user}.", "Certainly, {user}.")}  # those also begin a plain answer, so they are only put in, never taken out

_instead: dict[str, list[str]] = {}  # the first line of a list above: what is said in place of that list
_acks: list[str] | None = None
_wording = None


def speak_as(lines: dict[str, list[str]] | None, acks: list[str] | None = None, wording=None):
    """Someone else has the voice (cast.py). lines: their own for the lists above, by their names; acks: for "right away, sir",
    whatever config.yaml has there; wording: what they make of a line that was written for Jarvis. None: Jarvis himself again."""
    global _acks, _wording, _begun
    _begun = ("", "", 0.0)
    _wording = wording
    _instead.clear()
    _instead.update({globals()[name][0]: own for name, own in (lines or {}).items()})
    _acks = acks


def acks(own: list[str]) -> list[str]:
    """What is said on starting a job: `own`, from the route in config.yaml, unless someone else has the voice."""
    return _acks or own


def in_character(text: str) -> str:
    """`text`, written for Jarvis to say, as whoever has the voice says it."""
    from .corrections import addressed  # which reads this file

    text = afresh(text)
    return addressed(_wording(text) if _wording and text else text)


called = "sir"  # what the user is called in what is written for Jarvis: `user_name`. Set by the Brain
translated = lambda: False  # noqa: E731 - whether what he says is put into another language, where these lines have their own. Set by the Brain
_begun: tuple[str, str, float] = ("", "", 0.0)  # the last beginning that was changed, what to, and when


def afresh(text: str) -> str:
    """`text` with another beginning, if it has one that he uses all the time: "Very good, sir. Another time." is "As you wish, sir. Another time.".
    The same answer comes by twice, as shown and as spoken, so for a moment the same beginning gets the same one."""
    global _begun
    if type(text) is not str or not text or translated():
        return text
    m = re.match(rf"(?P<words>[A-Z][A-Za-z' ]{{3,22}}?)(?P<user>, {re.escape(called)})?\.(?=\s|$)", text)
    lines = m and _BEGINNINGS.get(m["words"].lower())
    if not lines or _instead and lines[0] not in _instead:  # someone else has the voice, and has no lines for this
        return text
    before, new, at = _begun
    if m["words"] not in (before, new) or time.monotonic() - at > 2:
        new = re.sub(r"(?:, \{user\})?[.!]$", "", choose(_instead.get(lines[0], lines)))
        _begun = m["words"], new, time.monotonic()
    return f"{new}{'' if _instead else m['user'] or ''}.{text[m.end():]}"


SHORT_LINE = 16  # letters: about a second
mood = None  # a Moods (mood.py): no jokes and only short lines for someone in a hurry
_lately: deque[str] = deque(maxlen=400)  # the last lines picked, so he doesn't keep saying the same thing
JOKE_RESTS = 60  # this many lines are said before a joke comes back
_kept: Path | None = None  # where they are kept, so that he doesn't begin again with the same ones after a restart
_choosing = threading.RLock()


def remember(file: Path | None):
    """Keep the lines he has said in `file`, and go by what is in it. Only his own ready-made lines are in there, as they are written here."""
    global _kept
    with _choosing:
        _kept = file
        _lately.clear()
        try:
            said = json.loads(file.read_text(encoding="utf-8")) if file else []
            _lately.extend(x for x in said if isinstance(x, str)) if isinstance(said, list) else None
        except (OSError, ValueError):
            pass


def _opening(line: str) -> str:
    return " ".join(re.sub(r"[^\w' ]", "", re.sub(r",? ?\{\w+\}", "", line)).lower().split()[:2])


def choose(lines: list[str], among: list[str] | None = None) -> str:
    """One of `lines` as it is written, "~" and all. The half of them that he said last wait, and so does one that begins like the last two things he said."""
    pool = among or lines
    with _choosing:
        lately = list(_lately)[::-1]
        rest = len(pool) * 2 // 3 if len(pool) > 5 else len(pool) // 2
        said = sorted((l for l in dict.fromkeys(pool) if l in lately), key=lately.index)
        fresh = [l for l in pool if l not in said[:rest]]
        begun = {_opening(l) for l in lately[:2]}
        line = random.choice([l for l in fresh if _opening(l) not in begun] or fresh)
        _lately.append(line)
        if _kept:
            try:
                new = _kept.with_name(_kept.name + ".new")
                new.write_text(json.dumps(list(_lately), ensure_ascii=False), encoding="utf-8")
                new.replace(_kept)
            except OSError:
                pass  # he only forgets them when he restarts
        return line


def pick(lines: list[str], humour: float | None = None, short: bool = False, **fmt) -> str:
    """Pick a line, not one said lately if there is another. Witty lines (starting with "~") come up
    only `humour` of the time. short: one that is over in a second, for when the answer is likely to come while he says it."""
    rate = humour if humour is not None else mood.humour(HUMOUR_RATE) if mood else HUMOUR_RATE
    short = short or bool(mood and mood.short)
    lines = _instead.get(lines[0], lines)
    lines = [l for l in lines if short and not l.startswith("~") and len(l.replace("{user}", "sir")) <= SHORT_LINE] or lines
    plain = [l for l in lines if not l.startswith("~")]
    witty = [l for l in lines if l.startswith("~")]
    lately = list(_lately)[-JOKE_RESTS:]
    untold = witty if rate >= 1 else [l for l in witty if l not in lately]  # a joke told lately isn't told again: rather none
    pool = (untold or witty) if witty and (not plain or untold and random.random() < rate) else plain
    return choose(pool).removeprefix("~").format(**fmt)


def goodbye(said: str = "", now: datetime | None = None, **fmt) -> str:
    """The last thing Jarvis says before he shuts down. said: what the user said to close him."""
    late = not 5 <= (now or datetime.now()).hour < 22
    return pick(GOOD_NIGHTS if late or re.search(r"\bnight\b", said.lower()) else GOODBYES, **fmt)


def joke(**fmt) -> str:
    return pick(JOKES, **fmt)


def part_of_day(now: datetime | None = None) -> str:
    h = (now or datetime.now()).hour
    return "Good morning" if h < 12 else "Good afternoon" if h < 18 else "Good evening"


@cleaned
def normalize(text: str) -> str:
    text = re.sub(r"^(hey |ok |okay )?jarvis[,.!]?\s*", "", text.strip().lower())
    text = re.sub(r"[^\w\s']", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def _say_time(now: datetime) -> str:
    return now.strftime("%I:%M %p").lstrip("0")


def instant_answer(text: str, *, user: str = "sir", name: str = "Jarvis",
                   weather: dict | None = None, now: datetime | None = None, weekend: int = 4, facts_only: bool = False) -> str | None:
    """Answer simple things locally, in well under a second. None means ask ChatGPT."""
    now = now or datetime.now()
    t = normalize(text)
    words = t.split()
    if not words and re.search(r"\w", text) or t == "jarvis":  # just his name
        return pick(GREETINGS[:1], user=user)
    from . import reckon

    if facts_only and reckon.by_chance(text):
        return None
    said = reckon.answer(text, user, now, weekend) if words else None
    if said:
        return said
    if not words or len(words) > 9:
        return None
    fmt = {"user": user, "name": name, "part": part_of_day(now)}

    if re.fullmatch(r"(what('s| is) the time|what time is it|time|tell me the time|what's the time now)( now| please)?", t):
        return f"It's {_say_time(now)}, {user}."
    if re.fullmatch(r"(what('s| is) (the )?(date|day)( today)?|what day is it( today)?|what('s| is) today('s date)?|today's date)( please)?", t):
        return f"It's {now.strftime('%A')}, the {now.day}{_suffix(now.day)} of {now.strftime('%B')}."
    if facts_only:
        return None
    if weather_place(text) is not None:
        return _weather_line(t, weather, user)
    if re.fullmatch(r"((how much|how's|how is|what's|what is|check) )(the |my )?battery( level| life| percentage)?"
                    r"( (do i have|have i got|is there|is|doing|like|at))?( left)?|(am i|is my (pc|laptop|computer)) (charging|plugged in)", t):
        return _battery(user)
    if re.fullmatch(r"(hi|hello|hey|yo|hiya|morning|afternoon|evening|good (morning|afternoon|evening)|are you there|you there|wake up)( there)?( jarvis)?", t):
        return pick(GREETINGS, **fmt)
    if re.fullmatch(r"((ok|okay|alright|all right|right|great|perfect|cool|nice|lovely|good) )*(thanks|thank you|cheers|thanks a lot|thank you so much|thanks jarvis|nice one|good job|well done)( jarvis)?", t):
        return pick(THANKS, **fmt)
    if re.fullmatch(r"how are you( doing)?( today)?|how's it going|how are things", t):
        return pick(HOW_ARE_YOU, **fmt)
    if re.fullmatch(r"(who are you|what are you|what's your name|what is your name|introduce yourself)", t):
        return pick(WHO_ARE_YOU, **fmt)
    if re.fullmatch(r"(tell me a joke|say something funny|make me laugh|tell me something funny|another joke)", t):
        return joke(**fmt) if user else choose(JOKES).format(**fmt)  # a visitor gets no custom character lines
    return None


def _battery(user: str) -> str | None:
    try:
        import psutil

        b = psutil.sensors_battery()
    except Exception:
        return None
    if b is None:
        return f"This PC has no battery, {user}. It runs off the mains."
    return f"{round(b.percent)} percent, {user}, and {'charging' if b.power_plugged else 'not plugged in'}."


def _suffix(day: int) -> str:
    return "th" if 11 <= day <= 13 else {1: "st", 2: "nd", 3: "rd"}.get(day % 10, "th")


_ASKS_WEATHER = re.compile(
    r"(and |so )?(what's|what is|what will|what'll|how's|how is|how will|tell me|give me|check|show me|do you know)\b"
    r".*\b(the|today's|tomorrow's|\w+day's|local) (weather|forecast)\b.*|"
    r"(the |today's |tomorrow's )?weather( (today|tomorrow|now|like|report|forecast|check|please|in|for|on)\b.*)?|"
    r"(what's|how's) (it like|weather)\b.*(outside|weather|like).*|"
    r"(is it|will it|is it going to) (be )?(cold|hot|warm|sunny|windy|nice)\b( outside| out)?( today| tomorrow| now| in .+| on \w+day)*")
_ASKS_RAIN = re.compile(
    r"(is it|will it|is it going to|is it gonna) (rain|raining|snow|snowing)\b.*|"
    r"(do|will|should) i (need|take|bring) (an umbrella|a raincoat|my umbrella)\b.*|any (rain|snow)\b.*")
_ASKS_CLOTHES = re.compile(
    r"(do|will|should) i (need|take|bring|wear) (a |my |an )?(warm )?(jacket|coat|jumper|hoodie|sweater)\b.*|"
    r"(how (cold|hot|warm) is it|what('s| is) the temperature)( outside| out| today| now| right now)*")
_JACKET = re.compile(r"\b(jacket|coat|jumper|hoodie|sweater|dress warm|wear)\b")
_NOT_PLACES = r"(?!(?:the|a|an|my|this|that|next|in|our|\d+|today|tomorrow|tonight|now|celsius|fahrenheit|here|there|\w+day)\b)"
_PLACE = re.compile(r"\b(?:in|for|at) " + _NOT_PLACES +
                    r"([^\W\d][\w' ]*?)(?= (?:today|tomorrow|tonight|now|right now|like|please|on \w+day|this|next)\b|$)")
_LATER = re.compile(r"\b(week|weekend|month|yesterday|next few days|hour|hours|this evening|tonight|afternoon|morning)\b")
_HOURLY = re.compile(r" (?:hour by hour|by the hour|for each hour)\b|\b(?:hourly|hour by hour) (?=weather|forecast)")
_NOT_THE_WEATHER = re.compile(r"\b(channel|app|news|headlines|formed|made|work|works|cause|causes|caused|mean|means|change|changes|station)\b")
# "what's the weather and what's on my calendar": two questions, and only the first would be answered
_AND_ASKS = re.compile(r"\band (?:also )?(?:what|when|who|where|which|how|do|does|did|is|are|have|any)\b"
                       r"(?!.*\b(?:weather|forecast|rain\w*|snow\w*|umbrella|jacket|coat|jumper|hoodie|sweater|wear|cold|hot|warm|sunny|windy|nice|temperature|degrees|outside)\b)")
_WEEKDAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]


def weather_day(text: str, days: list[dict]) -> int | None:
    """Which of the days is asked about, 0 being today. None if it is further off than the forecast."""
    t = normalize(text)
    named = next((d for d in _WEEKDAYS if d in t), None)
    if named:
        return next((i for i, d in enumerate(days) if datetime.fromisoformat(d["date"]).strftime("%A").lower() == named), None)
    ahead = 1 if "tomorrow" in t.split() else 0
    return ahead if ahead < max(len(days), 1) else None


def weather_place(text: str) -> str | None:
    """None: not a weather question that can be answered here. "": the weather at home.
    Otherwise the place asked about ("what's the weather in London" -> "london")."""
    t = _HOURLY.sub("", normalize(text)).strip()  # the curve on the screen is hour by hour as it is
    if not (_ASKS_WEATHER.fullmatch(t) or _ASKS_RAIN.fullmatch(t) or _ASKS_CLOTHES.fullmatch(t)) or _LATER.search(t) or ANOTHER_STEP.search(t) or _NOT_THE_WEATHER.search(t) or _AND_ASKS.search(t):
        return None
    m = _PLACE.search(t)
    return m.group(1).strip() if m else ""


def _weather_line(t: str, w: dict | None, user: str) -> str | None:
    if not w:
        return None  # let ChatGPT handle it (or apologise) when there's no weather data
    days = w.get("days") or []
    ahead = weather_day(t, days)
    if ahead is None:
        return None  # further off than the forecast here
    named = next((d for d in _WEEKDAYS if d in t), None)
    coming = advise(w, days[ahead]) if days else None  # from its hours; None if only the day as a whole is known
    when = named.capitalize() if named and ahead > 1 else ["today", "tomorrow"][min(ahead, 1)]
    if _ASKS_RAIN.fullmatch(t) and "snow" not in t:
        wet = w.get("icon") in ("rain", "storm") and not ahead
        chance = days[ahead].get("rain") if days else None
        at = ""
        if coming and coming["rain"] is not None:
            chance, at = coming["rain"], f" around {rain_time(coming['rain_at'])}"
        elif coming:  # what is over by now doesn't count
            now = local_now(w)
            today = days[ahead]["date"] == now.date().isoformat()
            chance = max((h["rain"] for h in days[ahead]["hours"] if h["rain"] is not None and (not today or h["hour"] > now.hour)), default=chance)
        if wet:
            return f"It's raining in {w['place']} now, {user}. I'd take an umbrella."
        if chance is not None:
            lead = "Very likely" if chance >= 70 else "Quite possibly" if chance >= 40 else \
                "Probably not" if chance >= 15 else "No"
            tail = " I'd take an umbrella." if chance >= 40 else ""
            on = f"on {when}" if named and ahead > 1 else when
            return f"{lead}, {user}. {chance} percent chance of rain in {w['place']} {on}{at}.{tail}"
    clothes = ""
    if _JACKET.search(t):  # asked outright, so say yes or no
        warmest = coming["high"] if coming else days[ahead]["max"] if days else w["temp"]
        c = (warmest - 32) / 1.8 if "F" in str(w.get("units", "")) else warmest
        clothes = f" You'll want a proper coat, {user}." if c <= 10 else f" Yes, take a jacket, {user}." if c <= 19 else \
            f" Yes, take a jacket for later, {user}." if coming and coming["clothes"] == "later" else f" You won't need a jacket, {user}."
    if ahead:
        d = days[ahead]
        line = f"{when.capitalize()} in {w['place']}: {d['text'].lower()}, high of {round(d['max'])}, low of {round(d['min'])}"
        if coming and coming["rain"] is not None:
            line += f", {coming['rain']} percent chance of rain around {rain_time(coming['rain_at'])}"
        elif d.get("rain") is not None:
            line += f", {d['rain']} percent chance of rain"
        return f"{line}.{clothes}"
    line = f"It's {round(w['temp'])} degrees in {w['place']} and {w['text'].lower()}"
    if coming:
        only_heat = re.match(r"how (cold|hot|warm)|what('s| is) the temperature", t)
        told = coming["tells_high"] and not clothes and not only_heat
        line += f", heading for {round(coming['high'])} today" if coming["high"] > w["temp"] + 0.5 and not told else ""
        if clothes and coming["rain"] is not None:
            line += f". {coming['said'].partition('. ')[0]}"
        elif not clothes and not (only_heat and coming["tells_high"]):
            line += f". {coming['said'].rstrip('.')}"
    elif days:
        line += f", heading for {round(days[0]['max'])} today" if days[0]["max"] > w["temp"] + 0.5 else ""
        rain = days[0].get("rain")
        if rain is not None and rain >= 50:
            line += f". {rain} percent chance of rain, so I'd take an umbrella, {user}"
        elif not clothes and round(w["temp"]) <= (46 if "F" in str(w.get("units", "")) else 8):
            line += f". A coat would be wise, {user}"
    return f"{line}.{clothes}"
