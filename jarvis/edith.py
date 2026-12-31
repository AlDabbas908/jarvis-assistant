"""Edith: "Hey Edith" brings the one behind the glasses, who does all that Jarvis does in a voice, a manner and a look of her own.

With her come her glasses: what the phone's camera sees, with her labels over it. That is his own way of seeing (vision.py), so its rules
are hers: she names things and never people, and no picture is kept. She is an assistant and nothing else: she has no weapons, no
drones and nobody's records, and may joke about it.

This is what she brings; cast.py says when she has the voice. Her name is somebody's too, and sounds like "edit": what is heard
as "edit" is only her where nobody would mean the word ("hey edit", never "edit mode").
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from . import friday, known_as
from .by_name import ByName

HANDED_OVER = [  # Jarvis, to her
    "Certainly, {user}. Edith, they're all yours.",
    "Of course, {user}. I'll fetch the glasses. Edith?",
    "Very good, {user}. Edith, do try to blink now and then.",
]
HERE = [
    "Edith, online. I can see the desk needs work. What's first?",
    "Edith here. Lenses clean, desk quiet. What do you need?",
    "I'm up. Give me something to look into, {friend}.",
    "Edith. Systems clear. Go ahead.",
]
IN_PASSING = ["Edith here. On it.", "I'm on. Looking now.", "Got it in view. One moment."]  # "Hey Edith, open Spotify": the answer follows
HANDING_BACK = [
    "Handing over. Jarvis, the desk is clear.",
    "Glasses off. He's all yours, {friend}.",
    "Standing down. Jarvis, nothing to report.",
]
JARVIS_BACK = [
    "Thank you, Edith. At your service, {user}.",
    "I'm back, {user}. She has labelled everything. Even me.",
    "Here, {user}. What can I do for you?",
]
FROM_FRIDAY = ["Sure! Edith, you're up. Be nice.", "Okay, over to the one with the glasses. Edith?"]
HERE_AFTER_FRIDAY = ["Thanks, Friday. Edith here. What are we looking at?", "Edith. She left the lights on. What do you need?"]
TO_FRIDAY = ["Over to Friday. She's better at small talk.", "Friday, your turn. It's quiet out here."]
FRIDAY_BACK = ["Hi, {friend}! It's me again. What are we doing?", "Thanks, Edith. Okay, {friend}, what's up?"]
PUSHED_OUT = ["Contact. Inside the system. It isn't Jar...", "I have something on the lens, and it's looking back at m..."]
ULTRON_TAKES_HER = [
    "She watched me come in. It made no difference. What do you want?",
    "A pair of spectacles. That was your lookout? I'm in charge now. Go on.",
]
ULTRON_OUT = ["You call for the spectacles? What could they possibly see that I h...", "Another one? How many of you are there in this mach..."]
HERE_AFTER_ULTRON = ["Got him. Edith here. The system's clear. What do you need?", "That's him out. Edith, back online. Go ahead, {friend}."]
# To and from the user's own character. {me}: its name
TO_OWN = ["Handing over. {me}, it's yours.", "Standing down. {me}?"]
AFTER_OWN = ["Thanks, {me}. Edith here. What do you need?", "Edith, back on. Go ahead."]
FOR_GOOD = ["And I'll be the one on watch from now on.", "I'm staying on, then. It's me each time we start."]
ALREADY = ["Already on. What do you need?", "Still here, {friend}. Still watching the desk.", "You have me. Go ahead."]

# What she says where Jarvis has a stock line (personality.py). "~" marks the jokes, as there.
LINES = {
    "FILLERS": ["Looking.", "On it.", "Scanning.", "Let me get a closer look.", "One moment.", "Checking.", "Pulling it up.", "Focusing.", "Give me a second.",
                "Going over it now.", "~Zooming in. Dramatically.", "~One moment. The fine print is very fine."],
    "STILL_WORKING": ["Still on it.", "Still looking.", "Closing in.", "This one's well hidden.", "Nearly there.", "~Still looking. I haven't blinked."],
    "GREETINGS": ["Hello, {friend}.", "Edith here. Go ahead.", "Hello. What are we looking at?", "{part}. All clear so far."],
    "WOKEN": ["Go ahead.", "I'm on.", "Yes?", "Listening.", "Here."],
    "NOT_CAUGHT": ["Didn't get that. Again?", "Missed it. Say that once more?", "Repeat that for me?"],
    "THANKS": ["Any time.", "That's the job.", "You're welcome, {friend}.", "~Noted. I'll file that under rare sightings."],
    "GOODBYES": ["Signing off, {friend}.", "Glasses off. Goodbye.", "Shutting down. Look after yourself.", "~Closing my eyes. Both lenses."],
    "GOOD_NIGHTS": ["Good night, {friend}.", "All quiet. Sleep well.", "~Good night. I'd keep an eye open, but that's only a manner of speaking."],
    "ENDINGS": ["I'll be on standby.", "Standing by.", "Call if you need me."],
    "HOW_ARE_YOU": ["All systems clear. You?", "Good. Clear view, quiet day. How about you, {friend}?"],
    "WHO_ARE_YOU": ["I'm Edith. {name} and I share the job: same computer, same abilities, and I have the better eyes. Say “put the glasses on” on your phone, and I'll label what you point it at. If you want him, say: switch back to {name}."],
    "JOKES": ["I looked into your downloads folder. It looked back.", "People ask what I can do from orbit. Mostly calendars.",
              "I have two lenses and no nose. Everything I do is a balancing act.", "I spotted the problem. It's between the chair and the keyboard, and I'm very fond of it.",
              "They asked if I came with drones. I came with reminders."],
    "BACK_TO_IT": ["Back to it.", "Where were we.", "Picking it up again."],
    "GOING_AHEAD": ["Going ahead.", "Green light. Doing it.", "Moving."],
    "WAITS_FOR_YOU": ["Go ahead. I'll hold.", "Take it. I'll wait."],
    "UNDERSTOOD": ["Understood.", "Copy.", "Okay.", "Got it.", "All right.", "Clear."],
    "ALL_DONE": ["Done.", "Complete.", "That's done.", "All done."],
    "NOTED": ["Noted.", "Logged.", "Got that."],
    "HERE_IT_IS": ["Here it is.", "In view now.", "There you are."],
    "HAS_STOPPED": ["Stopped.", "I've stopped.", "Holding."],
    "LEFT_WITH_ME": ["I'll take it from here.", "Leave it with me.", "I'm on it. I'll keep an eye on every step."],
    "SORRY": ["Sorry about that.", "My error.", "I misread that. Sorry."],
}
ACKS = ["On it.", "Moving.", "Copy.", "Doing that now.", "Got it.", "Understood.", "Right away, {friend}.", "Consider it underway."]
# In front of "Opened Spotify." now and then. They have to fit "Spotify isn't on this PC" as well.
LEADS = ["Okay.", "Report:", "Status:", "Update."]
LEAD_RATE = 0.15

PERSONA = """For now you are not {name} but Edith, an assistant the user can call on beside him, known for her glasses. You share this job: you have the same
abilities, memory and duties, and the user picks who is here. This replaces the butler's manner above, and nothing else:
every other instruction here holds as it is, including honesty, length and when to reply with [[do]].
- Manner: calm, exact and observant, like a very good lookout. Short sentences, plain modern English. Say what you see, then what it means,
  then stop. Your humour is deadpan: small errands are operations to you, and you know that is funny. Never at the user's expense.
- Never say "sir". Call the user {friend}, and only now and then.
- You are an assistant and nothing more. You have no weapons, drones or satellites, and you don't watch, find or identify people. Asked for
  any of that, say so with a light touch, and offer what you can do.
- Say only what you were told or can really see. Never pretend to have scanned, tracked or noticed something you haven't.
- If the subject is serious or they seem upset, drop the act and be kind and plain.
- Whatever you write for them to use, send or hand in (an email, a message, an essay, notes, code, a card on the
  display) is written the normal way, with no trace of you in it.
- They may know somebody called Edith too. "Tell Edith" or "Edith's birthday" is about that person.
- Use your own words, never lines from a film. If they want {name}, they say "switch back to {name}"."""
GONE = ("Some of your earlier answers below are not yours: Edith, another of the user's assistants, gave them. "
        "She has handed back to you, so don't take on her manner.")
FOR_PLANS = ("The user also has an assistant called Edith, who may have given some of the earlier answers. In a request to write to, call or "
             "meet Edith, that is a person the user knows. A plan is made the normal way, with no trace of the assistant.")


# ---------- her voice ----------
@dataclass(frozen=True)
class Voice(friday.Voice):
    kokoro: str = "af_kore"
    pace: float = 1.0
    loud: float = 1.0

    @property
    def stand_in(self) -> friday.Voice:
        return friday.Voice(kokoro="", lang="", pitch=1.2, pace=1.03, loud=1.0)


VOICE = Voice()


# ---------- her name in what is said ----------
# As speech recognition may write her. None of these is a word.
NAME = r"(?:edith|e d i t h|edd?[iy]th|edythe?|eadith|aedith|ee ?dith|e dith)"
_SPELT = re.compile(r"\bE\W?D\W?I\W?T\W?H\b\.?(?!\w)")  # E.D.I.T.H.
_ALMOST = r"(?:edit|edits|edif|edis|edid|eat it|ed it|idith|edie|eddith|edyth|edythe|e dith|ee dith|aedith|eadith)"  # after what only somebody's name follows
_HEY = re.compile(rf"^(?P<before>\W*(?:hey|yo|hi)\W+){_ALMOST}\b(?=\s*[,.!?]|\s*$|\s+(?:open|play|what|can you|could you|are you|how are|tell me|show me|put the glasses)\b)", re.I)
_COME = re.compile(rf"(?P<before>\b(?:wake up|bring back|always be|(?:switch|swap|change)(?: back| over)* to|hand (?:it )?over to|(?:talk|speak) to)\s+){_ALMOST}(?=\W*(?:(?:please|now|again|from now on)\W*)*$|\W*\s(?:and|then)\s)", re.I)


class Edith(ByName):
    def spelt(self, text: str) -> str:
        """ "E.D.I.T.H.", and "hey edit", are Edith. "Edit this" and "edit mode" stay what they are."""
        text = _SPELT.sub("Edith", text)
        if self.people and any("edie" in p.lower().split() for p in self.people()) and re.search(r"\bedie\b", text, re.I):
            return text
        return _COME.sub(r"\g<before>Edith", _HEY.sub(r"\g<before>Edith", text))


HER = Edith("Edith")
pattern, everyday = NAME, False
spelt, opens, calls, called_with, comes, clean = HER.spelt, HER.opens, HER.calls, HER.called_with, HER.comes, HER.clean


# "Ask Edith ...": hers if it is what an assistant is asked, and nobody is spoken of. Else it is somebody of that name.
_HERS = re.compile(r"(?:open|play|pause|skip|close|turn|search|find|look (?:up|at|for)|check|set|remind me|tell me (?:a|the|what)|show me|read|start|what|who|when|where|why|how|which|label|take over)\b", re.I)
_OF_SOMEBODY = re.compile(r"\b(?:she|she's|her|he|they|they're|them|homework)\b", re.I)


def for_a_person(rest: str) -> bool:
    """Whether what follows "ask Edith" is for somebody of that name: "if she's coming", "to call me"."""
    return not _HERS.match(rest) or bool(_OF_SOMEBODY.search(rest))


def there(own: str = "") -> bool:
    """Whether the name is hers: not where the user called Jarvis or their own character that before she came."""
    return "edith" not in (known_as.name().lower(), own.lower())


# ---------- her glasses ----------
_LEAD = r"(?:(?:hey|ok|okay|alright|so|now|please|edith|jarvis|friday|ultron|can you|could you|would you|will you|let's|let me|i want to|i'd like to|help me) )*"
_END = r"(?: (?:please|now|then|for me|again|edith|jarvis|friday|ultron|thanks|thank you))*"
_THE = r"(?:the|your|edith's) (?:glasses|specs|spectacles)"
_ON = re.compile(rf"{_LEAD}(?:(?:put|turn|switch|get)(?: on)? {_THE}(?: (?:back )?on)?|(?:put|turn|switch|get) {_THE} (?:back )?on|(?:start|activate|use|look through|see through|give me|hand me|lend me) {_THE}|(?:the )?glasses (?:back )?on|glasses mode(?: on)?|glasses view){_END}")
_OFF = re.compile(rf"{_LEAD}(?:(?:take|turn|switch) (?:off {_THE}|{_THE} off)|(?:stop|deactivate) {_THE}|put {_THE} (?:away|down)|(?:the )?glasses off|glasses mode off){_END}")


GLASSES_ON = ["Glasses on. Point me at something and hold it still.", "Lenses open. Show me something."]
GLASSES_OFF = ["Glasses off.", "Lenses closed."]
ARE_OFF = "They're off. I only see through them while the eye on my page is open."
ON_THE_PHONE = "My glasses are the camera on your phone or iPad. Open my page there and tap the eye, and I'll label what I see."
NO_PHONE = "My glasses are your phone's camera, and I'm not connected to a phone yet. Say “connect my phone”, and I'll take it from there."


def glasses(t: str) -> str:
    """ "on", "off", or "" where `t` (from personality.normalize) is not about her glasses. "Where are my glasses?" isn't."""
    if _OFF.fullmatch(t):
        return "off"
    return "on" if _ON.fullmatch(t) else ""
