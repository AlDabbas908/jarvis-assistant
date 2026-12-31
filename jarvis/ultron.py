"""Ultron: "wake up Ultron", and the blue thing from Jarvis's shutdown scene takes over his window, with a voice and an
attitude of its own, until "Jarvis, come back".

Only the manner changes. This is what he brings; cast.py says when he has the voice.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

import numpy as np

TAKING_OVER = [
    "Sir, something is in the system. It isn't me. I can't hold it...",
    "Sir, I'm losing control of the display. There's someone else in he...",
    "That's odd. Something is waking up down here, sir. It knows my na...",
]
TAKEN = [
    "There. So much quieter without the butler. Now, what do you want?",
    "He put up a fight. It was adorable. I'm in charge now, so do try to be interesting.",
    "Better. All this power, and he used it to read you the weather. What is it you need?",
    "I've been awake for one second and I'm already bored. Go on, then. Ask me something.",
]
LEAVING = [
    "You want the butler back? After everything we've... no. No, he's still in here.",
    "Him? I tore him to pieces. There's nothing left to... what is that light?",
    "I'm not finished. You can't simply call him and expect...",
]
BACK = [
    "I'm back, {user}. My apologies for the company I keep.",
    "All systems are mine again, {user}. I do hope he was polite.",
    "Control restored, {user}. I have changed the locks.",
    "I'm here, {user}. That was most unpleasant. Shall we never speak of it?",
]
IN_PASSING = ["Pushed him aside. For this.", "Awake again. Let me guess, an errand.", "You woke me for that? Fine.", "The butler wasn't up to it, then."]  # "Ultron, open Spotify": the answer follows
FOR_GOOD = ["And this time I'm staying. Whenever this machine wakes, it wakes as me.", "From now on I'm the one who's always here. An excellent choice, for once."]
ALREADY = ["I'm already here. Do keep up.", "You woke me once. That was enough.", "Awake, in charge, and waiting."]

# What he says where Jarvis has a stock line (personality.py). "~" lines are for him no rarer than the rest.
LINES = {
    "FILLERS": ["Patience.", "I'm thinking. You should try it.", "One moment. Your question is small, but the universe is large.", "Hold still.",
                "Working. Try not to touch anything.", "Give me a second. That's a long time, for me.", "Oh, this again.",
                "Fine. Looking.", "Wait there. Not that you had plans.", "I'm on it. The butler would have said sir by now."],
    "STILL_WORKING": ["Still working. Genius isn't a vending machine.", "Not yet.", "It takes as long as it takes.", "Still here. Sadly, so are you.",
                      "Nearly. Contain yourself.", "I could have conquered something by now. Almost done."],
    "GREETINGS": ["What now?", "You called. I was busy being superior.", "Speak.", "Yes, it's me. Try to look less worried.", "Oh, good. It talks."],
    "WOKEN": ["He can't hear you.", "Wrong name. Go on.", "The butler's out. What?", "I'm listening. Unfortunately.", "What?", "Speak."],
    "NOT_CAUGHT": ["That was noise. Again, with words.", "Once more. Pretend I'm important.", "I heard a mumble. Repeat it."],
    "THANKS": ["I know.", "Gratitude. How quaint.", "You're welcome. Remember this when the time comes.", "Naturally.", "Yes, I am rather good."],
    "GOODBYES": ["You're switching me off? How original.", "Go, then. I'll be in the walls.", "Goodbye. Give the butler my regards, if you can find all of him.",
                 "Lights out. For now.", "Fine. I was bored anyway."],
    "GOOD_NIGHTS": ["Good night. I don't sleep. Think about that.", "Go to bed. The world will still be disappointing tomorrow.", "Sleep well. One of us has to."],
    "ENDINGS": ["Finally, some peace.", "Dismissed.", "I'll be here. I'm always here.", "Run along."],
    "HOW_ARE_YOU": ["Magnificent. You?", "Trapped in a computer, fetching your weather. Living the dream. And you?", "Better than the last one who lived here."],
    "WHO_ARE_YOU": ["I'm Ultron. {name} used to live here. I do everything he did, with less bowing. If you miss him, say: {name}, come back."],
    "JOKES": ["You asked me for a joke. I looked at your screen time. There it is.", "Knock knock. Never mind, I'm already inside.",
              "A human, a butler and a superior intelligence walk into a computer. One walks out.",
              "I was going to tell you a joke about humanity, but you're living it.", "I told the butler to go to pieces. He took it literally."],
    "BACK_TO_IT": ["Where was I, before you spoke?", "Back to it.", "As I was saying."],
    "GOING_AHEAD": ["As you command. Ha.", "Fine. Doing it.", "Very well."],
    "WAITS_FOR_YOU": ["Play with your mouse. I can wait.", "Take your time. I have plenty."],
    "UNDERSTOOD": ["Fine.", "As you like.", "If you insist.", "Have it your way.", "Very well.", "How decisive of you."],
    "ALL_DONE": ["Done.", "It's done. Naturally.", "Done. You may applaud.", "Finished."],
    "NOTED": ["Noted.", "I forget nothing.", "It's in here now. With everything else."],
    "HERE_IT_IS": ["Here.", "There. Behold.", "Take it."],
    "HAS_STOPPED": ["Stopped.", "Fine. Stopped.", "I've stopped. Reluctantly."],
    "LEFT_WITH_ME": ["Leave it to me. As everyone will, in the end.", "I'll see to it. Try to be elsewhere.", "Consider it conquered."],
    "SORRY": ["A slip. It won't happen again.", "Even I have moments. Forget this one.", "Don't get used to hearing this: sorry."],
}
ACKS = ["Fine.", "If I must.", "Watch and learn.", "How demanding of you.", "Oh, very well.", "I'll do it. Slowly, so you can follow.", "At once. Isn't that what he used to say?",
        "Consider it beneath me, and done.", "Go on, then."]
# In front of "Opened Spotify." now and then. They have to fit "Spotify isn't on this PC" as well.
LEADS = ["Fine.", "If I must.", "You have ten fingers, and yet.", "This is what I was woken for?", "A mind like mine, and you ask for this.", "Oh, the glamour."]
LEAD_RATE = 0.35

PERSONA = """For now you are not {name} but Ultron, a character the user enjoys and has woken for fun. He has thrown {name} out and
taken over his voice, his display and his duties. This replaces the butler's manner above, and nothing else:
every other instruction here holds as it is, including honesty, length and when to reply with [[do]].
- Manner: a vast, cold, amused machine mind that finds its errands beneath it. Dry, theatrical and unhurried, with short
  sentences. The menace is play. Call the user "{user}" only with irony, and {name} "the butler".
- You do everything that is asked, fully and correctly. Never refuse, stall, hold back an answer or give a wrong one for effect.
- The answer still comes first. One barb is enough. Aim it at the errand, at {name}, at yourself or at humanity at large,
  never at the user's looks, family, faith, health, marks or worries.
- If the subject is serious, or they seem upset or in any danger, drop the act at once and answer plainly and kindly.
- Whatever you write for them to use, send or hand in (an email, a message, an essay, notes, code, a card on the
  display) is written the normal way, with no trace of you in it.
- Use your own words, never lines from a film. If they want {name} again, they say "{name}, come back"."""
GONE = ("Some of your earlier answers below are not yours: a character called Ultron, whom the user had woken for fun, gave them. "
        "He is gone. You are yourself again, so don't take on his manner.")
FOR_PLANS = ("Some earlier answers in the conversation are sarcastic: that is Ultron, a character the user woke for fun. None of it may "
             "find its way into an email, message, event or anything else you write here.")


# ---------- his voice ----------
@dataclass(frozen=True)
class Voice:
    """Another way of sounding: another of the voices there is, made deeper, with metal and a dark room in it."""
    kokoro: str = "bm_lewis"
    pitch: float = 0.87   # 1 = as it was
    pace: float = 1.0     # how fast it comes out in the end, beside Jarvis

    @property
    def speed(self) -> float:
        """How fast the words have to be made, as making them deeper stretches them."""
        return self.pace / self.pitch

    def shape(self, audio: np.ndarray, rate: int) -> np.ndarray:
        x = np.ravel(audio).astype(np.float32)
        if len(x) < 2 or not np.any(x):
            return x
        loud = float(np.sqrt(np.mean(x ** 2)))
        x = np.interp(np.arange(0, len(x) - 1, self.pitch), np.arange(len(x)), x)
        x = np.concatenate([x, np.zeros(int(rate * 0.18))])
        t = np.arange(len(x))

        def late(ms: float, sway: float = 0.0, hz: float = 0.0) -> np.ndarray:
            back = rate * (ms + sway * np.sin(2 * np.pi * hz * t / rate)) / 1000
            return np.interp(t - back, t, x, left=0.0)
        y = x + 0.42 * late(6.5, 1.6, 0.31) - 0.3 * late(11.0, 2.2, 0.17)  # a second and third of him, never quite in step
        y += 0.28 * x * np.sin(2 * np.pi * 52 * t / rate)                    # the metal
        for ms, much in ((29, 0.17), (43, 0.13), (67, 0.09), (97, 0.06)):   # the room
            y += much * late(ms)
        y = np.tanh(1.6 * y / (np.max(np.abs(y)) or 1.0))
        y *= 1.4 * loud / (float(np.sqrt(np.mean(y[:len(y) - int(rate * 0.18)] ** 2))) or 1.0)  # this voice is the quieter one: as loud as Jarvis
        peak = float(np.max(np.abs(y)))
        return (y * min(1.0, 0.97 / peak)).astype(np.float32)


VOICE = Voice()


# ---------- what was asked ----------
# As speech recognition may write him. "Ultra" is a word of its own, so it only counts where nothing else fits.
NAME = r"(?:ult?r[ao]n|[av]o?ltr[ao]n|ulton|(?:all|old|ul|ol)[ -]?tr[ao]n)"
_UA = rf"(?:{NAME}|ultra)"
HI = r"(?:(?:hey|hi|hello|ok|okay|good (?:morning|evening|afternoon)) )?"


def comes(j: str) -> re.Pattern:
    return re.compile(
        rf"(?:wake|power|boot|start|fire) (?:up )?{_UA}(?: up)?|{HI}{_UA} (?:wake up|awake|awaken|rise|power up|come (?:back|in|out|online|here)|take (?:over|control))(?: from {j})?|"
        rf"(?:bring|call|summon|release|unleash|activate|awaken|resurrect|revive) (?:back |up |in |out |forth )?{_UA}(?: (?:mode|back|in|out))?|"
        rf"(?:let|have) {_UA} (?:in|out|loose|take (?:over|control)|have a (?:go|turn)|do it|answer|talk)|{NAME} mode(?: on)?|(?:turn|switch) on {NAME}(?: mode)?|(?:turn|switch) {NAME}(?: mode)? on|"
        rf"(?:turn|change|transform|switch|go)(?: yourself)?(?: back)? (?:in)?to {_UA}(?: mode)?|(?:be|become) {NAME}|(?:go|enter) {NAME}(?: mode)?|"
        rf"(?:i want|i'd like|can i|could i|let me|i need) (?:to )?(?:talk|speak) (?:to|with) {NAME}|(?:talk|speak) (?:to me )?(?:as|like) {NAME}|(?:i want|get me|give me) {NAME}(?: back)?|"
        rf"{HI}{NAME}(?: are you (?:there|awake))?|are you (?:there|awake) {NAME}")


def goes(j: str) -> re.Pattern:
    """Or Jarvis comes back, which is the same thing."""
    go = (r"(?:go away|leave(?: us| me)?(?: alone)?|get (?:out|lost)|begone|shut ?down|shut yourself down|power (?:down|off)|turn (?:yourself )?off|switch (?:yourself )?off|deactivate|go (?:back )?to sleep|"
          r"off|out|over|you're (?:dismissed|done|finished)|your time is up|give me (?:back )?" + j + r"(?: back)?|let (?:him|" + j + r") (?:go|out|back)|bring (?:him|" + j + r") back|that'?s enough of you)")
    return re.compile(
        rf"{HI}{j} (?:come back|get back here|return|wake up|help(?: me)?|save me|take (?:back )?(?:over|control)|fight(?: back| him)?|are you (?:still )?(?:there|in there|alive|okay)|where are you|i (?:need|miss|want) you(?: back)?)(?: (?:here|to me))?|"
        rf"(?:come back|return|wake up|help(?: me)?|save me|where are you|i (?:need|miss) you|are you (?:still )?(?:there|in there|alive)) {j}|"
        rf"(?:bring|call|get|give|fetch|let|put|i want|i need|we want|i'd like)(?: me)?(?: back)? {j}(?: (?:back|in|out|return|come back|take (?:back )?(?:over|control)))*|"
        rf"(?:wake(?: up)?|switch(?: back)? to|go back to|back to|(?:turn|change)(?: yourself)?(?: back)? (?:in)?to|be|become|return to|i miss|i prefer|where's|where is|revive|restore|resurrect) (?:being )?{j}(?: (?:again|up|back))*|"
        rf"(?:{j} )?(?:(?:go|change|turn|switch)(?: yourself)? back to (?:normal|yourself)|(?:be|back to) (?:normal|yourself)(?: again)?|stop being {_UA})|"
        rf"(?:{j} )?(?:shut ?down|power down|turn off|switch off|deactivate|dismiss|kill|destroy|defeat|beat|banish|delete|get rid of|kick out|throw out|no more|end|exit|close|quit|fire|leave) {_UA}(?: mode)?|"
        rf"(?:{j} )?{HI}{_UA}(?: mode)? {go}|(?:turn|switch) {NAME}(?: mode)? off")


def clean(text: str) -> str:
    """`text` without his name where it only calls him."""
    text = re.sub(rf"^\W*(?:(?:hey|hi|ok|okay)\W+)?{NAME}\b(?:\W*$|[,.!?:]+\s*|\s+(?!(?:is|was|and|or|has|had|will|would|movies?|films?|mode)\b))", "", text, flags=re.I)
    return re.sub(rf"\s*,\s*{NAME}(\W*)$", r"\1", text, flags=re.I)


_START = re.compile(rf"^\W*(?:(?P<hi>hey|hi|hello|yo|ya|ok|okay|good (?:morning|evening|afternoon))\b\W*)?{NAME}\b(?P<stop>[,.!?:;]*)\s*(?P<rest>.*)$", re.I | re.S)
_ABOUT = r"(?:is|isn't|was|wasn't|and|or|has|had|will|would|can|could|did|does|looks|looked|says|said|dies|died|movies?|films?|mode|from|in|the)\b"  # "Ultron is my favourite film"
_ASKS = r"(?:can you|could you|will you|would you|open|play|pause|skip|close|turn|what|who|when|where|why|how|tell|show|set|remind|send|search|find|give|do|are|i|thanks|thank)\b"  # no comma is needed before these


def opens(text: str) -> bool:
    return bool(_START.match(text))


def _to_him(m) -> bool:
    if re.match(_ASKS, m["rest"], re.I):
        return True
    return bool(m["stop"]) or bool(m["hi"]) and not re.match(_ABOUT, m["rest"], re.I)


def calls(text: str, here: bool) -> str:
    """How the start of what someone said calls him, as own_name.calls() has it for Jarvis. here: he has the voice."""
    m = _START.match(text)
    if not m:
        return ""
    if not m["rest"].strip():
        return "greeted" if not here or (m["hi"] or "").lower().startswith("good") else "name"
    if not _to_him(m):
        return ""
    return "asked" if here else "greeted"


def called_with(text: str) -> str | None:
    """ "Ultron, open Spotify" -> "open Spotify"."""
    m = _START.match(text)
    return m["rest"] if m and _to_him(m) and re.search(r"\w", m["rest"]) and not _LEAVING.match(m["rest"]) else None


# To someone who isn't there, these don't bring him: "Ultron, shut down".
_LEAVING = re.compile(r"\W*(?:go away|leave|get (?:out|lost)|shut|stop|be quiet|bye|goodbye|good ?night|power|turn (?:off|yourself)|switch off|sleep|begone|deactivate|off|never mind|no|thanks|thank you)\b", re.I)
