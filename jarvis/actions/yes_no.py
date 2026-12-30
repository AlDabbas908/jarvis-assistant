"""What an answer to "Shall I send it?" means: yes, no, a change, or something not to be guessed at.

A wrong yes is worse than a missed one. So whatever isn't a plain yes in full never counts as one, and what only
sounds like one gets a short question back ("Yes or no, sir?").
"""
from __future__ import annotations

import re
from difflib import SequenceMatcher

YES = re.compile(r"^(yes|yeah|yep|yup|sure|ok|okay|go ahead|do it|send it|send|confirm|confirmed|please do|"
                 r"absolutely|of course|correct|affirmative|go for it|yes please|yes send it|close it|shut it down)\b")
NO = re.compile(r"^(no|nope|nah|cancel|don't|do not|stop|wait|hold on|never ?mind|not yet|leave it|abort|forget (?:about )?(?:it|that))\b")
# Words that may follow a yes or no without changing it: "yes please, send it now, sir".
# Anything else ("yes, but change the subject", "no, send it to Sarah") is a change, not an answer.
_ANSWER_WORDS = {
    "yes", "yeah", "yep", "yup", "sure", "ok", "okay", "go", "ahead", "do", "it", "send", "confirm", "confirmed",
    "please", "absolutely", "of", "course", "correct", "affirmative", "for", "close", "shut", "down", "that",
    "sir", "jarvis", "now", "thanks", "thank", "you", "right", "away", "alright", "then", "just", "the", "email",
    "mail", "message", "go", "on", "fine", "good", "great", "perfect", "looks", "sounds", "no", "nope", "nah",
    "cancel", "don't", "not", "yet", "leave", "abort", "never", "mind", "nevermind", "wait", "hold", "stop",
    "forget", "about", "delete", "discard", "bin", "and", "thing", "mate", "draft", "lets", "let's", "a",
}

# Any of these in a short answer means don't, however it starts: "okay, never mind", "yeah no".
_REFUSALS = {"no", "nope", "nah", "not", "don't", "never", "nevermind", "cancel", "stop", "wait", "hold", "leave",
             "abort", "forget", "delete", "discard", "bin"}


# "Yes, I did", "yes, I'm sure", and "yeah, I signed it", which is how "yeah, send it" is sometimes heard.
_YES_INDEED = re.compile(r"^((?:yes|yeah|yep|yup|sure|ok|okay)(?: yes| yeah)*) (?:i (?:did|do|am|said so|said yes|said it|signed it|sent it)|i'm sure|"
                         r"i am sure|definitely|certainly|exactly)\b")
# "Alright, send it", "perfect, go ahead": the first word alone is only a noise, so the rest has to say yes.
_WARM_UP = re.compile(r"^(?:(?:alright|all right|right|great|perfect|good|nice|cool|brilliant|lovely|awesome|thanks|thank you|well|um|uh|oh|hmm|and|so|now|please|just|"
                      r"(?:that |it |this )?(?:looks|sounds|seems)(?: really| pretty)? (?:good|great|fine|perfect|right)(?: to me)?|that's (?:good|great|fine|perfect|right)) )+"
                      r"(?=(?:yes|yeah|yep|yup|sure|ok|okay|go ahead|go for it|do it|send)\b)")
_LOOKS_GOOD = re.compile(r"(?:(?:yes|yeah|alright|ok|okay) )*(?:perfect|(?:that |it |this )?(?:looks|sounds) (?:good|great|fine|perfect)|that's (?:good|great|fine|perfect|it|right))(?: to me)?(?: thanks| thank you| jarvis| sir)*")
# "Well, yeah, send it", "sorry, no": what comes before a yes or no without changing it.
_BEFORE_IT = re.compile(r"^(?:(?:well|oh|ah|eh|uh+|um+|er|erm|so|sorry|right|alright) )+(?=(?:yes|yeah|yep|yup|sure|ok|okay|no|nope|nah)\b)")
# "Yes, send it" as speech recognition has written it: "Yes, andat", "Yeah, yeah, just subbed it", "Yeah, I send it".
# Only straight after a yes and with nothing else said, so "yes, send it to Sarah" and "yes, edit it" are changes.
_SEND_IT_MISHEARD = re.compile(
    r"^((?:yes|yeah|yep|yup|sure|ok|okay)(?: (?:yes|yeah|sure|please|sir|jarvis|just|go ahead and))*) (?:i |i just |and (?!it))?"
    r"(?:[shz]?[aei]n(?:d|t)+[aei][td]|sent|sand|scent|cent|senate|senator|"
    r"(?:sent|sand|scent|cent|and|end|ended|hand|lend|spend|signed|subbed|said|sense|sending) (?:it|et|its)|send (?:it|in|at|et|up))"
    r"((?: (?:please|now|sir|jarvis|thanks|thank you|then))*)$")
_UNDOES = {"delete": {"delete", "discard", "bin", "get", "rid"}, "cancel": {"cancel"}, "empty": {"empty"}, "move": {"move"}}

_LITTLE = {"the", "a", "an", "that", "this", "it", "i", "you", "to", "of", "for", "on", "in", "and", "do", "go", "about", "your", "my"}

# ---------- the many ways people say it ----------
_SURE = r"(?:(?:yes|yeah|yep|yup|sure|ok|okay) go|yes|yeah|yep|yup|yea|yah|ya|ye|yessir|aye|sure thing|sure|ok|okay|absolutely|definitely|certainly|of course|affirmative|correct|confirmed|confirm|i'm sure|i am sure|i confirm)"
_GO = r"(?:(?:yes|yeah|yep|go ahead) anyways?|go ahead|go for it|go on then|please do|let's do it|do it|do that|ship it|fire away|off it goes|off you go|away you go|fire it off|get (?:it|that) sent)"
_FILL = r"(?:sir|jarvis|please|now|then|just|already|thanks|thank you|bro|man|mate|dude|well|uh+|um+|oh|ah|eh|er|erm|hmm+|so|and|right|alright|all right|perfect|great|nice|cool|good|lovely|fine|right away|for me|i said|go ahead and|go on)"
# "That's it, send it", "yep, that one too". Only for sending: "okay, that's it" to "Shut down the PC?" is being finished with him.
_THAT_ONE = r"(?:that's it|that's the one|(?:(?:and|to) )?(?:that|this|the other)(?: one)? (?:too|as well|also)|and (?:that|this|the other) one)"
_THEM = r"(?:him|her|them)"
_WHAT = r"(?:it|that|this|them both|them all|them|both(?: of (?:them|those))?|all of them|the messages|the (?:e ?mail|mail|message|text|draft|reply|whatsapp))"
_SEND = (rf"(?:(?:you|we) (?:can|may|should|could) |(?:i want|i'd like|i would like|i need) you to |(?:can|could|would|will) you |let's )?(?:just |please |go ahead and )*"
         rf"send(?: (?:{_WHAT}(?: to {_THEM})?|{_THEM} {_WHAT}))?(?: (?:off|over|through|as it is|as is|like that|like this|the way it is|anyways?|all the same|again))*")
# "And then you send it": only with "then" before it, as "you send it" may be the end of "don't you send it".
_THEN_SEND = r"then you send (?:it|them)"
_FINE = (r"(?:(?:it|that|this|all|everything)(?:'s| is| looks| sounds| seems)?(?: (?:all|really|pretty|just))? (?:good to go|good|fine|great|perfect|right|correct|okay|ok)(?: to (?:me|go))?"
         r"|(?:looks|sounds) (?:good|great|fine|perfect)(?: to me)?|good to go|(?:it|that|this) works|that'll do|that will do|it is|as it is|like that)")
_AS_ASKED = r"(?:close it|shut (?:it )?down|shut it|send it|send)"  # to "Close Word?", "Shut down the PC?" and other questions
_YES_SEND = re.compile(rf"(?:(?:{_SURE}|{_GO}|{_THEN_SEND}|{_SEND}|{_FINE}|{_FILL}|{_THAT_ONE}) )+")
_A_YES = re.compile(rf"(?:(?:{_SURE}|{_GO}|{_AS_ASKED}|{_FILL}) )+")
# They leave it to him: "I don't know, can you just do it?". It only counts for a question that says so (Pending.lightly), as it may well be about something else.
_YOU_DO_IT = re.compile(r"(?:(?:i (?:don't|do not) know(?: (?:what (?:that|it|this)(?: is| means)?|how(?: to do (?:that|it|this))?))?|(?:i have )?no idea|i'm not sure|whatever(?: you think)?|yes|yeah|ok|okay|sure|well|so|just|then|please|jarvis) )*"
                        r"(?:(?:can|could|will|would) you |you |(?:i want|i need) you to )?(?:(?:just|please|go and|go ahead and) )*(?:do|fix|sort|handle|try|install|get|set up|connect|move|change|switch) (?:it|that|this)(?: (?:up|out|on))?(?: yourself)?(?: (?:for me|please|then|now|sir|jarvis))* ")
_VERBS = {"install", "connect", "move", "change", "switch"}
_SAYS_YES = re.compile(rf"\b(?:{_SURE}|{_GO}|{_AS_ASKED})\b")
_SAYS_SEND = re.compile(rf"\b(?:{_SURE}|{_GO}|{_SEND}|{_FINE})\b")
_A_NO = re.compile(
    rf"(?:(?:{_SURE}|{_FILL}|actually|but|sorry|no|nope|nah|naw|on second thoughts?|(?:let me|i) think) )*(?:"
    r"no way|not (?:now|yet|today|right now|really|that one|just yet|this time)|(?:(?:wait|hang on|hold on|give me) )?(?:a|one) (?:second|sec|minute|min|moment|bit)|hang on|hold (?:on|off)(?: on (?:it|that))?|"
    r"(?:definitely|certainly|absolutely|of course|obviously|maybe|probably|better|please|let's) not|(?:please )?(?:don't|do not)(?: you dare| bother)?(?: (?:send|do) (?:it|that|this|them|anything))?|"
    r"never(?: send (?:it|that))?|(?:i|you) (?:don't|do not|can't|cannot|shouldn't|must not) (?:(?:want|need) (?:you )?to )?(?:send|do) (?:it|that|this|them)|i (?:don't|do not) want (?:to|you to|it|that)|"
    r"(?:maybe |perhaps )?later|i'll (?:do|send) (?:it|that)(?: (?:myself|later))+|leave it|no|nope|nah|naw"
    r")(?: (?:yet|now|today|for now|please|sir|jarvis|thanks|thank you|then|bro|man|mate|just yet))* ")
_THROW_AWAY = re.compile(rf"(?:(?:{_FILL}|actually|no|nope|nah) )*(?:scrap|bin|delete|discard|drop|trash|cancel|get rid of) (?:{_WHAT}|that one)(?: (?:please|sir|jarvis|then|now|for now))* ")
# His own question, when they talked over the end of it and it was recorded with the answer.
_HIS_QUESTION = re.compile(r"^(?:shall|should) i (?:have )?send(?: it| them)? (?=\S)")
_HIS_OTHER_QUESTION = re.compile(r"^(?:shall|should) i hand (?:it )?in (?=\S)")


# "Yes, hand it in" to "Shall I hand it in?" (hand_in.py) is a "send it" like any other, but it is no answer to a question about an email.
HANDING_IN = "Shall I hand it in?"
_HAND_IT_IN = re.compile(r"\b(?:(?:hand|turn|send) (?:it|that|this) in|submit (?:it|that|this))(?: (?:on|to) toddle)?\b|\b(?:hand in|submit)(?= please\b|$)")


def _as_send(said: str) -> str:
    return _HAND_IT_IN.sub("send it", _HIS_OTHER_QUESTION.sub("", said))


def _words(text: str) -> str:
    said = re.sub(r"^(?:hey |ok |okay )?jarvis\b[,.!]?\s*", "", text.strip().lower().replace("\u2019", "'"))
    said = " ".join(re.sub(r"[^a-z' ]+", " ", said).split())
    return said


def asks_again(text: str) -> bool:
    """A request to double-check. Never consent, even to a question taking a free-form answer."""
    from ..personality import normalize

    return bool(re.fullmatch(r"(?:please )?(?:are you (?:really )?sure(?: about that)?|is that really right|"
                             r"(?:(?:can|could|would) you )?(?:please )?check that again)(?: please| jarvis)?", normalize(text)))


def pending_readback(runner) -> str | None:
    """Check the same pairing and share permissions without deciding or cancelling anything."""
    from ..quick_ask import may_agree

    if runner.last_moment.on:  # said yes to already: a doubt in the seconds before it goes stops it
        return "Stopping it." if runner.last_moment.undo() else None
    p = runner.pending
    if not p or p.parked or not may_agree(p) or runner._message_blocked(p) or (p.shared_check and not p.shared_check(runner.brain)):
        return "I can't repeat that here. Ask again on the original device."
    return getattr(p, "whole", "") or p.question  # whole: with what the log and the planner don't get


def _plainly(said: str, sending: bool, text: str) -> str | None:
    """"yes" or "no" if that is all that was said, in any of the usual ways."""
    t = said + " "
    if re.search(r"\d", text) or said.endswith(" and"):
        return None
    if _A_NO.fullmatch(t) or sending and _THROW_AWAY.fullmatch(t):
        return "no"
    if sending:
        return "yes" if _YES_SEND.fullmatch(t) and _SAYS_SEND.search(said) else None
    return "yes" if _A_YES.fullmatch(t) and _SAYS_YES.search(said) else None


def _means_it(said: str, asked: str) -> bool:
    """Whether this repeats what was asked, as "yes, cancel it" does for "Cancel padel?"."""
    t = said.split()
    named = re.findall(r"[a-z']+", asked.split("?")[0].lower())
    undoes = _UNDOES.get(named[0], set()) if named else set()
    rest = re.sub(r"^((yes|yeah|yep|yup|sure|ok|okay|please|just|go ahead and|do) )+", "", said)
    # "Cancel" alone is still a no, whatever was asked.
    if not set(t) & (({*named} | undoes) - _LITTLE):
        return False  # "okay, about that" repeats nothing
    return bool((rest != said or len(t) > 1) and (YES.match(said) or t and t[0] in undoes) and not set(t) & (_REFUSALS - undoes)
                and all(w in _ANSWER_WORDS or w in named or w in undoes for w in t))


def unrelated_yes(text: str) -> bool:
    """An instruction to send, close or power off cannot approve an unrelated change."""
    return confirm_reply(text) == "yes" and bool(re.search(r"\b(send|ship|sent|fire|close|shut)\b", _words(text)))


def confirm_reply(text: str, sending: bool = False, asked: str = "", lightly: str = "") -> str | None:
    """How a reply answers "Shall I ...?": "yes", "no", "change" (yes/no plus a change), or None.
    sending: the question was about sending an email, where "close it" is not a yes.
    asked: the question, as "yes, cancel it" is a yes to "Cancel padel?" and a no to most others.
    lightly: whether "you do it" is a yes as well: "any", "yes" with a yes in front ("okay, fix it"), or "" for never (see Pending.lightly)."""
    if asks_again(text):
        return None
    # English confirmation must not discard a second language, a direction
    # override or the markers around somebody else's words.
    if re.search(r"[^\x00-\x7f\W]|[\u202a-\u202e\u2066-\u2069\ue000-\ue003]", text):
        # A qualified yes may be an edit to a file selection. Keep the
        # correction path open without allowing the English prefix to act.
        return "change" if not sending and YES.match(_words(text)) else None
    said = _words(text)
    if HANDING_IN in asked:
        said = _as_send(said)
    if sending or "send" in asked.lower():
        said = _HIS_QUESTION.sub("", said)
    if (sending or "send" in asked.lower()) and _LOOKS_GOOD.fullmatch(said):
        return "yes"
    plainly = _plainly(said, sending, text)
    if plainly:
        return plainly if plainly == "yes" or sending or not _means_it(said, asked) else "yes"
    if lightly and not sending and (lightly != "yes" or YES.match(said)) and _YOU_DO_IT.fullmatch(said + " ") and set(said.split()) & _VERBS <= set(_words(asked).split()):
        return "yes"
    said = _YES_INDEED.sub(r"\1", _WARM_UP.sub("", _BEFORE_IT.sub("", said)))
    if sending:
        said = _SEND_IT_MISHEARD.sub(r"\1 send it\2", said)
    t = said.split()
    if asked and not sending and _means_it(said, asked):
        return "yes"
    if not (YES.match(said) or NO.match(said)):
        return None
    if sending and t[-1] == "and" and not set(t) & _REFUSALS:
        return "change"  # "yes, and...": cut off before the change
    if all(w in _ANSWER_WORDS for w in t) and not re.search(r"\d", text):  # "no, 9" is another time
        refused = set(t) & (_REFUSALS | ({"close", "shut"} if sending else set()))
        # "Okay, go away" and "okay, about that" are made of the same words as a yes, and aren't one.
        return "no" if refused else _plainly(said, sending, text) or "change"
    return "change"


def firmly(text: str) -> bool:
    """Whether a yes says so twice over, as "Yes, send it" and "Yeah, go ahead" do. One word or two can be what is left of
    something else: of his own question ("Send it."), of "Don't send it", or of "Not yet" ("Yes.")."""
    text = _as_send(_words(text))
    said = _HIS_QUESTION.sub("", text)
    return confirm_reply(text, sending=True) == "yes" and bool(re.search(rf"\b{_SURE}\b.* (?:send|go ahead|go for it|do it|do that)\b", said))


def refuses(text: str) -> bool:
    """Whether there is a "no" of any kind in it."""
    return bool(set(_words(text).split()) & (_REFUSALS | {"naw", "can't", "cannot", "later"}))


def last_of(text: str) -> str:
    """The last sentence of `text`."""
    return re.split(r"(?<=[.?!])\s+", text.strip())[-1]


def ends_with(whole: str, said: str) -> bool:
    """Whether `whole`, heard from a second earlier than `said`, ends with the same yes and has no "no" anywhere.
    "Send it." has to be a sentence there too, as "Now send it." may well have been "Don't"."""
    last, said = _as_send(_words(last_of(whole))), _as_send(_words(said))
    return not refuses(whole) and (last == _words(said) or firmly(last)
                                   or bool(re.search(rf"\b(?:{_SURE}|{_GO})$", _words(said))) and bool(re.search(rf"\b(?:{_SURE}|{_GO})$", last)))


# Any of these after a yes is a change, however short: "yes, but shorter", "yeah, more formal".
_CHANGE_WORDS = {"except", "instead", "with", "without", "to", "more", "less", "too", "shorter", "longer", "nicer", "formal",
                 "informal", "casual", "friendly", "friendlier", "warmer", "politer"}


def unclear_yes(text: str) -> bool:
    """A yes to "Shall I send it?" with a word or two after it that make no sense there ("Yes, Sunday"):
    most likely a misheard "send it", but not surely enough to send anything."""
    from .runner import revises

    if confirm_reply(text, sending=True) != "change" or re.search(r"\d", text) or revises(text):
        return False
    words = _BEFORE_IT.sub("", _words(text)).split()
    extra = [w for w in words if w not in _ANSWER_WORDS]
    return bool(YES.match(" ".join(words))) and not set(words) & (_REFUSALS | _CHANGE_WORDS | {"send"}) and len(extra) <= 2


# Noises and half answers that could be a yes, a no, or nothing: "Mm-hmm", "Good.", "Go on".
_COULD_BE = re.compile(rf"(?:(?:{_SURE}|{_FILL}|why not|let's go|indeed|i do|please|mm+|m+ ?h+m+|mhm|uh huh|exactly|i'll send (?:it|that)|i sent it|i send it|maybe|perhaps|not sure|i'm not sure|i guess(?: so)?|i suppose(?: so)?|i think so|probably) )+")


def _sounds_like_send(said: str) -> bool:
    """Whether a word or two that make no sense may be "send it": "Seddat.", "Sandit", "Zendit"."""
    letters = said.replace(" ", "").replace("'", "")
    if not 5 <= len(letters) <= 9 or len(said.split()) > 3:
        return False
    bones = re.sub(r"(.)\1+", r"\1", re.sub(r"[aeiouyhw]", "", letters).translate(str.maketrans("dzcm", "tssn")))
    return bones in ("snt", "sntt", "st", "nt") and letters[0] in "szc" or SequenceMatcher(None, letters, "sendit").ratio() >= 0.75


def half_heard(text: str) -> bool:
    """Whether `text`, said straight after "Shall I send it?", is most likely an answer that can't be made out.
    Then it is asked again in three words: nothing is sent, and it isn't taken for a new request."""
    said = _HIS_QUESTION.sub("", _as_send(_words(text)))
    if not said or re.search(r"\d", text) or confirm_reply(said, sending=True) in ("yes", "no"):
        return False
    return unclear_yes(text) or bool(_COULD_BE.fullmatch(said + " ")) or _sounds_like_send(said)
