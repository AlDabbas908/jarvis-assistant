"""Which WhatsApp voice message the user means. A bare 'both' or 'every word' needs a recent voice message."""
from __future__ import annotations

import re

from .actions.runner import Action, plain

_NOTE = r"(?:voice (?:messages?|notes?|memos?)|audio messages?)"
_WHO = r"(?P<who>[\w][\w .'&-]{0,40}?)"
_HOW = r"(?:(?:the |his |her |their |that |this )?(?:(?:most recent|last|latest|newest|previous|earlier|other|first|both|last two) )?)"
_BOTH = r"(?:both(?: of)?|the last two)"
_VERB = r"(?:hear|transcribe|summari[sz]e|read(?: me| out)?|show(?: me)?|what(?:'s| is| was) in|what about|tell me what(?:'s| is| was) in)"
_FORMS = [re.compile(form, re.I) for form in (
    rf"what (?:did|does) {_WHO} (?:say|ask|want|tell me) (?:in|on) (?:{_BOTH} )?{_HOW}{_NOTE}",
    rf"(?:{_VERB} )?(?:{_BOTH} )?{_WHO}'s? {_HOW}{_NOTE}",
    rf"(?:{_VERB} )?(?:{_BOTH} )?{_HOW}{_NOTE} (?:from|by) {_WHO}",
    rf"what (?:did|does) (?:{_BOTH} )?{_HOW}{_NOTE} from {_WHO} say",
    rf"what (?:did|does) {_WHO}'s? {_HOW}{_NOTE} say",
    rf"(?:{_VERB} )?(?:{_BOTH} )?{_HOW}{_NOTE}",
)]
_ALL = re.compile(r"(?:(?:show|read|give|tell)(?: me| out)? )?(?:every (?:single )?word|(?:the |that )?(?:whole|entire|full) (?:thing|message|voice (?:message|note)|transcript|transcription)|"
                  r"(?:the |a )?transcript|all (?:of )?it|it (?:all|in full|word for word))", re.I)
_BEFORE = re.compile(rf"(?:{_VERB} |what did (?:he|she|they) say in )?(?:the )?(?:one before(?: that| this| it)?|(?:earlier|previous|other) one)", re.I)
_AGAIN = re.compile(rf"(?:{_VERB} (?:it|that|that one)|what did (?:he|she|they) say(?: in (?:it|that))?|what did it say)", re.I)
_QUESTION = re.compile(r"(?:what|where|when|which|who|why|how|did|does|has|have)\b.{0,70}\b(?:say|said|ask|mean|mention|tell|want|suggest|need|meet|coming)\b.*", re.I)
_ELSEWHERE = re.compile(r"\b(?:discord|telegram|instagram|email|e-mail|outlook|teams|voicemail)\b", re.I)


def request(text: str, lately: str = "", focus: str = "") -> Action | None:
    """target is the chat, to is an optional speaker within a group, subject a question about the sound alone."""
    said = plain(re.sub(r"\blisten to\b", "hear", text, flags=re.I))
    if _ELSEWHERE.search(said):
        return None
    if focus:
        if _ALL.fullmatch(said):
            return Action("whatsapp_read", focus, text="voice words")
        if _BEFORE.fullmatch(said):
            return Action("whatsapp_read", focus, text="voice before")
        if re.fullmatch(rf"(?:{_VERB} )?{_BOTH}(?: them| ones)?", said, re.I):
            return Action("whatsapp_read", focus, text="voice both")
        if _AGAIN.fullmatch(said):
            return Action("whatsapp_read", focus, text="voice again")
        if not re.search(_NOTE, said, re.I) and _QUESTION.fullmatch(said) and re.search(r"\b(?:he|she|they|it|him|her|them)\b", said, re.I):
            return Action("whatsapp_read", focus, text="voice question", subject=said)
    if not re.search(_NOTE, said, re.I):
        return None
    said = re.sub(r"\b(?:(?:on|in) )?what'?s ?(?:app|up)\b *", "", said, flags=re.I).strip()
    group = re.search(rf"({_NOTE}.*?) in (?:the )?([\w .&'-]+?)(?: group(?: chat)?| chat)?$", said, re.I)
    if group:
        said = said[:group.end(1)]
    for rx in _FORMS:
        m = rx.fullmatch(said)
        if not m:
            continue
        name = (m.groupdict().get("who") or "").strip()
        if re.fullmatch(r"me|you|i|we|my|your|jarvis|this|that", name, re.I):
            return None
        if re.fullmatch(r"he|him|she|her|they|them", name, re.I):
            name = focus or lately
        kind = "both" if re.search(r"\b(?:both|last two)\b", said, re.I) else "before" if re.search(r"\b(?:previous|other|earlier|first)\b", said, re.I) else ""
        if not kind and re.match(r"transcribe|show", said, re.I):
            kind = "words"
        return Action("whatsapp_read", group[2] if group else name or focus or lately, text=("voice " + kind).strip(), to=name if group else "")
    return None


_SEND = re.compile(r"(?:send|record(?: and send)?) (?:(?P<before>[\w+][\w .'+&-]{0,48}?) )?"
                   r"(?:a |an |my )?(?:voice (?:message|note|memo)|audio message)(?: (?:to|for) (?P<after>[\w+][\w .'+&-]{0,48}))?", re.I)


def sending(text: str) -> str | None:
    """Just a request to record, never the words of a text, reminder or incoming note."""
    if not re.search(r"\b(?:voice|audio) (?:message|note|memo)\b", text, re.I) or _ELSEWHERE.search(text):
        return None
    said = re.sub(r"^what'?s ?app ", "send ", plain(text), flags=re.I)
    said = re.sub(r"\b(?:(?:on|in|via) )?what'?s ?app\b *", "", said, flags=re.I).strip()
    said = re.sub(r"[, ]+in my (?:own )?voice$", "", said, flags=re.I)
    m = _SEND.fullmatch(re.sub(r" +", " ", said))
    if not m:
        return None
    before = re.sub(r"^(?:a|an|my)$", "", m["before"] or "", flags=re.I)
    if before and m["after"]:
        return None
    who = (before or m["after"] or "").strip()
    if re.search(r"\b(?:that|saying|tell|about|said|from|message|send|read|his|her own|your|their|this|last|latest|tomorrow|later)\b|'s\b|(?:^| )the$|^me ", who, re.I):
        return None
    return who
