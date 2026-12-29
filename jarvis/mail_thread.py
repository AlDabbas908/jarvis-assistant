"""The parts of a sent email needed to recognise an answer. No message bodies, including in the saved list."""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime

_AUTOMATIC = re.compile(r"^(?:(?:re|fw|fwd)\s*:\s*)*(?:automatic (?:reply|response)|auto[- ]?(?:reply|response)|out of (?:the )?office|ooo|vacation (?:reply|response))\b", re.I)
_AWAY = re.compile(r"^(?:(?:hi|hello|dear)\b.{0,35}?[,!]\s*)?(?:(?:thank you|thanks) for (?:your (?:e-?mail|message)|contacting me)[.! ]+)?"
                   r"(?:i(?:'m| am) (?:currently )?(?:out of (?:the )?office|on (?:annual leave|vacation))|this is an auto(?:matic|mated)[ -](?:reply|response))\b", re.I)


def automatic(subject: str, start: str = "", headers: str = "") -> bool:
    """Look at the start only, never at the quoted conversation."""
    return bool(_AUTOMATIC.match(subject.strip()) or _AWAY.match(" ".join(start[:300].split()).replace("’", "'"))
                or re.search(r"^auto-submitted:\s*auto-(?:replied|generated)\b", headers, re.I | re.M))


@dataclass(frozen=True)
class Sent:
    conversation: str
    who: str
    address: str
    subject: str
    sent: str                  # local ISO time
    entry: str = ""            # classic Outlook's Sent Items id. On the web the row is the conversation.

    @property
    def at(self) -> datetime:
        return datetime.fromisoformat(self.sent)

    @property
    def label(self) -> str:
        return f"{self.who}, about {self.subject or 'no subject'}, sent {self.at:%d %b at %H:%M}"

    @property
    def reply_subject(self) -> str:
        return "Re: " + re.sub(r"^(?:re:\s*)+", "", self.subject, flags=re.I)
