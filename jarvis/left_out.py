"""Asked for something they left out in the setup, such as "check my email" where email was never ticked: he says that it isn't connected,
and how to connect it, at once. Left to a model, that costs a request and ends in "I'm not sure how to do that", or in an answer
that is made up.

Only what is plainly about their own mail, calendar, chats or school site. "Write an email to the landlord" is still written, and
"what is WhatsApp?" is still answered.
"""
from __future__ import annotations

import re
import sys

from .personality import normalize

_LOOK = r"(?:check|read|open|show|search|see|look (?:at|in|through)|go through|get|sum up|summari[sz]e|do i have|have i got|did i get|are there|is there|any|how many|what'?s in|what is in|what are|who)"
_EMAIL = re.compile(rf"(?!.*\b(?:how to|write|draft|example|template|address|between)\b){_LOOK}\b.*\b(?:my|new|unread|any|the|last|latest|many|me|todays)\b.*\b(?:e ?mails?|inbox|mail)(?: (?:today|now|yet|lately|from .+))?|any (?:new |unread )?(?:e ?mails?|mail)\b.*|(?:my )?(?:e ?mails?|inbox)|"
                    r"(?:e ?mail) (?!address|account|signature|marketing|etiquette)(?:my |the )?[a-z]+(?: [a-z]+)? (?:that|to|and|about|saying)\b.*|send (?:an? |the )?(?:e ?mail)\b.*|send (?:my |the )?[a-z]+(?: [a-z]+)? an? e ?mail\b.*|"
                    r"reply to (?:the |that |my )?(?:last |latest )?e ?mail\b.*")
_CALENDAR = re.compile(r"(?:what(?:'?s| is| do i have| have i got)|anything|is there anything|show(?: me)?|check|open|read(?: me)?|add|put|move|delete|cancel|do i have)\b.*\bmy (?:calendar|agenda|diary)\b.*|"
                       r"(?:am i|when am i|are we) free\b.*|(?:when|what)(?:'?s| is) my next (?:meeting|appointment|event)|(?:my )?calendar")
_WHATSAPP = re.compile(r"(?!open\b|close\b|launch\b|start\b|what is\b|how (?:do|does|can|to)\b).*\bwhats ?apps?(?: messages?| chats?)?\b.*")
_DISCORD = re.compile(r"(?:message|text|tell|send|write|reply|dm)\b.*\b(?:on|over|in|through) discord\b.*")
_MESSAGE = re.compile(r"(?:message|text) (?!me\b|editor|file|box|to speech)(?:my )?[a-z]+(?: [a-z]+)? (?:that|to|and|about|saying)\b.*|any (?:new |unread )?messages|(?:check|read) my messages|send (?:my )?[a-z]+ a (?:text|message)\b.*")
_SCHOOL = re.compile(r".*\btoddle\b.*|what(?:'?s| is) due(?: (?:today|tomorrow|this week|next week|soon))?|(?:do i have|have i got|is there)(?: any| some)? homework\b.*|any homework\b.*|"
                     r"what (?:lessons|classes) do i have\b.*|what(?:'?s| is) my (?:next (?:lesson|class)|timetable)\b.*")
MOST_WORDS = 25


def _on(raw: dict, section: str, key: str = "enabled") -> bool:
    return bool((raw.get(section) or {}).get(key, True))


def _kinds(raw: dict, mac: bool):
    """(what is left out, how it is asked for, what he says). The apps by name go before what could be in any of them."""
    whatsapp, discord = (_on(raw, "messages") and _on(raw, "messages", k) for k in ("whatsapp", "discord"))
    if not whatsapp:
        yield "whatsapp", _WHATSAPP, "Your WhatsApp isn't connected"
    if not discord:
        yield "discord", _DISCORD, "Discord isn't connected"
    if not (whatsapp or discord):
        yield "messages", _MESSAGE, "Neither WhatsApp nor Discord is connected, and I send messages through those"
    if not (_on(raw, "actions", "email") and _on(raw, "actions", "outlook")):
        yield "email", _EMAIL, "Your email isn't connected"
    if not _on(raw, "actions", "outlook"):
        yield "calendar", _CALENDAR, "Your calendar isn't connected" if mac else "Your calendar isn't connected. It comes with your email"
    if not _on(raw, "toddle"):
        yield "school", _SCHOOL, "I read schoolwork from Toddle, and it isn't connected"


def about(text: str, raw: dict, mac: bool = sys.platform == "darwin") -> tuple[str, str] | None:
    """(what is left out, what to say), or None if this isn't for something that is."""
    t = re.sub(r"[^\w' ]", " ", normalize(text)).replace("e-mail", "email")
    t = re.sub(r"\s+", " ", re.sub(r"^(?:(?:please|can you|could you|will you|would you|jarvis) )+|(?: (?:please|thanks|jarvis|sir))+$", "", t.strip())).strip()
    if not t or len(t.split()) > MOST_WORDS:
        return None
    for key, asks, says in _kinds(raw, mac):
        if asks.fullmatch(t):
            user = str(raw.get("user_name") or "sir")
            return key, f"{says}, {user}. Say \"run your setup\" if you'd like to add it."
    return None
