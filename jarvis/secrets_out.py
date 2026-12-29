"""Passwords, card numbers, keys and codes, taken out of what is written to the debug log.

He still hears, says and types them: this is only about what is kept. Where it could be either, it is taken out, as a gap in the
log does no harm. Names, times, amounts and phone numbers stay, or the log would be no use for finding out what went wrong.
"""
from __future__ import annotations

import re

GONE = "(secret, left out)"

_KEYS = re.compile(
    r"\bsk-[\w-]{16,}|\b(?:gh[pousr]|github_pat)_\w{16,}|\bglpat-[\w-]{16,}|\b(?:AKIA|ASIA)[A-Z0-9]{16}\b|\bAIza[\w-]{30,}|\bya29\.[\w.-]{20,}|\bxox[a-z]-[\w-]{10,}|"
    r"\bhf_[A-Za-z0-9]{20,}|\b[rs]k_(?:live|test)_\w{12,}|\btskey-[\w-]{12,}|\beyJ[\w-]{8,}\.[\w-]{8,}(?:\.[\w-]*)?|\b[MNO][\w-]{22,27}\.[\w-]{6,7}\.[\w-]{27,}|-----BEGIN [A-Z ]*PRIVATE KEY-----.*?(?:-----END [A-Z ]*PRIVATE KEY-----|\Z)",
    re.S)
_IN_A_LINK = re.compile(r"(?P<keep>[?&#](?:access_token|refresh_token|id_token|token|api_?key|key|secret|password|passwd|pwd|sig|signature|auth|code)=)[^&\s\"'<>]+|(?P<who>://[^/\s:@]+:)[^/\s@]+(?=@)", re.I)
_BEARER = re.compile(r"\b(?P<keep>(?:bearer|basic) )[\w.~+/-]{16,}=*", re.I)
_CARD = re.compile(r"(?<![\d.])\d(?:[ -]?\d){12,18}(?![\d])")
_IBAN = re.compile(r"\b[A-Z]{2}\d{2}(?: ?[A-Z0-9]{4}){2,7}(?: ?[A-Z0-9]{1,4})?\b")

_SECRET = (r"(?:pass ?words?|pass ?codes?|pass ?phrases?|pin(?: codes?| numbers?)?|(?:cvv|cvc|security|verification|confirmation|log-?in|sign-?in|one[- ]time|2fa|two[- ]factor|"
           r"authentication|recovery|backup|unlock|door|gate|alarm) (?:codes?|numbers?|keys?)|cvv|cvc|otp|(?:api|secret|private|access|licen[cs]e|product|wi-?fi) (?:keys?|tokens?)|access tokens?)")
# "My Netflix password is blue horse seven." The rest of the sentence goes, as a password can be any words.
_TOLD = re.compile(rf"(?P<keep>\b{_SECRET}(?: (?:for|to|of|on|at)(?: \w[\w'’.-]*){{1,5}}?)?(?:,)? ?(?:(?:is|are|was|will be|should be|to|as)(?: now| set to| going to be)?\b:?|[:=]) ?)(?P<it>[^\n\"“”]+)", re.I)
_NOT_ONE = re.compile(r"(?:wrong|right|correct|incorrect|the same|saved|not|on|in|too|expired|weak|strong|required|needed|missing|invalid|changed|get|open|unlock|log|sign|be|what|enter|out of date)\b", re.I)
_VALUE = re.compile(r"(?=\S*\d)\S{3,}|\b(?:\w\W){3,}\w\b")
_CODE = re.compile(rf"(?P<keep>\b(?:{_SECRET}|(?:your|the|a|my) (?:(?!error|status|exit|country|area|post|zip|dialling|dialing|colou?r)[\w-]+ ){{0,3}}?code)\b\D{{0,30}}?)(?P<it>\d(?:[ -]?\d){{3,9}})\b", re.I)
_STRAIGHT_ON = re.compile(rf"(?P<keep>\b{_SECRET} )(?=[^\s]*\d)(?P<it>[^\s\"“”,]{{4,}})", re.I)  # "the password Tiger2024"
_CODE_FIRST = re.compile(rf"\b(?P<it>(?:[A-Z]-)?\d(?:[ -]?\d){{3,7}})(?P<keep> is (?:your|the|my) (?:[\w-]+ ){{0,4}}?(?:code|pin|otp|{_SECRET})\b)", re.I)


# The number of a passport or another document: "my passport number is ...", "passport no. ...".
_PAPER = re.compile(r"(?P<keep>\b(?:passport|visa|residence permit|permit|iqama|(?:national |identity )?id(?: card)?|identity card|driv(?:ing|er'?s) licen[cs]e|licen[cs]e|document|policy)"
                    r"(?:,? (?:(?:with |its |the )*(?:document )?(?:numbers?|no\b\.?|#)(?:'s| is)?:?))? ?)(?P<it>(?! ?\d{4}-\d\d?-\d\d?\b| ?\d\d?-\d\d?-\d{2,4}\b)(?=(?:[A-Z]{0,3}[ -]?\d){6})[A-Z]{0,3}[ -]?\d[\dA-Z]*(?:[ -]\d[\dA-Z]*)*)\b", re.I)


def _luhn(digits: str) -> bool:
    total = 0
    for i, d in enumerate(reversed(digits)):
        n = int(d) * (2 if i % 2 else 1)
        total += n - 9 if n > 9 else n
    return total % 10 == 0


def _a_card(m: re.Match) -> str:
    digits = re.sub(r"\D", "", m[0])
    return GONE if len(set(digits)) > 1 and _luhn(digits) else m[0]


def _an_iban(m: re.Match) -> str:
    raw = m[0].replace(" ", "")
    return GONE if 15 <= len(raw) <= 34 and int("".join(str(int(c, 36)) for c in raw[4:] + raw[:4])) % 97 == 1 else m[0]


def _told(m: re.Match) -> str:
    """What follows "my password is": gone up to the end of the sentence, unless it only talks about it ("is wrong")."""
    it = m["it"]
    if _NOT_ONE.match(it) and not _VALUE.search(re.split(r"[.!?](?:\s|$)", it)[0]):
        return m[0]
    end = re.search(r"[.!?](?=\s+[A-Z]|\s*$)", it)
    return f"{m['keep']}{GONE}{it[end.start():] if end else ''}"


def without_secrets(text: str) -> str:
    text = _KEYS.sub(GONE, text)
    if len(text) < 4:
        return text
    text = _IN_A_LINK.sub(lambda m: f"{m['keep'] or m['who']}{GONE}", text)
    text = _BEARER.sub(lambda m: f"{m['keep']}{GONE}", text)
    text = _TOLD.sub(_told, text)
    text = _STRAIGHT_ON.sub(lambda m: f"{m['keep']}{GONE}", text)
    text = _CODE_FIRST.sub(lambda m: f"{GONE}{m['keep']}", text)
    text = _CODE.sub(lambda m: f"{m['keep']}{GONE}", text)
    text = _PAPER.sub(lambda m: f"{m['keep']}{GONE}", text)
    text = _IBAN.sub(_an_iban, text)
    return _CARD.sub(_a_card, text)
