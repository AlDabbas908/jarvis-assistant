"""The parts of a sent email needed to recognise an answer. No message bodies, including in the saved list."""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime

from .page_lines import flat

_AUTOMATIC = re.compile(r"^(?:(?:re|fw|fwd)\s*:\s*)*(?:automatic (?:reply|response)|auto[- ]?(?:reply|response)|out of (?:the )?office|ooo|vacation (?:reply|response)|رد تلقائي|réponse automatique)(?=\s*(?:$|[:\-–]))", re.I)
_AWAY = re.compile(r"^(?:(?:hi|hello|dear)\b.{0,35}?[,!]\s*)?(?:(?:thank you|thanks) for (?:your (?:e-?mail|message)|contacting me)[.! ]+)?"
                   r"(?:i(?:'m| am) (?:currently )?(?:out of (?:the )?office|on (?:annual leave|vacation))|this is an auto(?:matic|mated)[ -](?:reply|response))\b(?!\s*,?\s*but\b)", re.I)


def automatic(subject: str, start: str = "", headers: str = "") -> bool:
    """Look at the start only, never at the quoted conversation."""
    if re.search(r"^(?:auto-submitted:\s*auto-(?:replied|generated)|x-auto-?reply:\s*(?:yes|true))\b", headers, re.I | re.M):
        return True
    if re.search(r"^auto-submitted:\s*no\b", headers, re.I | re.M):
        return False
    return bool(_AUTOMATIC.match(subject.strip()) or _AWAY.match(" ".join(start[:300].split()).replace("’", "'")))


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
        return flat(f"{self.who}, about {self.subject or 'no subject'}, sent {self.at:%d %b at %H:%M}")

    @property
    def reply_subject(self) -> str:
        # Private conversation delimiters must never get into an outgoing subject.
        subject = re.sub(r"[\ue000-\ue003]", " ", self.subject)
        return "Re: " + re.sub(r"^(?:re:\s*)+", "", subject, flags=re.I)
