"""Names, folders and search terms made from screenshot text. Recognisable credentials are discarded before indexing."""
from __future__ import annotations

import re
import unicodedata
from difflib import SequenceMatcher

from .actions.screen import OFF_LIMITS
from .files import _dates
from .secrets_out import GONE, without_secrets

RULES = (
    ("Receipts", r"receipt|invoice|subtotal|order total|amount paid"),
    ("School", r"school|homework|lesson|assignment|worksheet|exam|revision|classroom|physics|chemistry"),
    ("Messages", r"messages?|whatsapp|discord|telegram|imessage|slack"),
    ("Games", r"game|scoreboard|leaderboard|level up|match results|steam"),
    ("Code", r"traceback|function|import|def|github|source code|visual studio"),
    ("Web", r"https?|www|browser|chrome|safari|firefox|website"),
)
# OCR can put the value before its label, on the next line, or in a different column.
# For credential screens use a category alone, without guessing which words belong to the value.
LABELS = (
    ("Password", r"pass[\s_-]?(?:w[o0]rd|code|phrase)|passwd|pwd|contrase[ñn]a|mot de passe|passwort|كلمة (?:المرور|السر)|network (?:security )?key|wpa[23]?[ -]?psk"),
    ("Verification code", r"\b(?:otp|cvv|cvc|2fa|mfa)\b|\b(?:verification|security|login|one[ -]time|backup|recovery)\s+c[o0]des?\b"),
    ("Private key", r"\b(?:api|access|private|secret|recovery|license|licence|product|wifi|wi-fi)[\s_-]*(?:key|token)|\b(?:bearer|seed phrase|recovery phrase)\b"),
    ("Payment card", r"\b(?:credit card|debit card|card number|iban)\b|(?<!\d)\d(?:[ -]?\d){12,18}(?!\d)"),
)
# Everyday words too ("promo code", "pin this chat"), so these count only with something like a code within two lines.
_MAYBE = (("Verification code", re.compile(r"\b(?:pin|c[o0]de)\b", re.I)), ("Private key", re.compile(r"\b(?:secret|token)\b|\bkey\s*[:=]", re.I)))
_CODELIKE = re.compile(r"(?<![\d:.,/-])\d(?:[ -]?\d){3,7}(?![\d:.,/-])|(?=\S*\d)(?=\S*[A-Za-z])[\w+/=-]{5,}")
_EMAIL = re.compile(r"[\w.+%-]+\s*@\s*[\w.-]+(?:\s*\.\s*[\w-]+)+")
_NUMBER = re.compile(r"(?<!\d)\d(?:[ -]?\d){3,}(?!\d)")
_TOKEN = re.compile(r"\S+")
_FIND = re.compile(r"(?:(?:(?:can you )?(?:find|show|get|open|pull up|bring up|look for)(?: me)?|where is|where's|where did i put) (?:the|my|a|that) screenshot|(?:the|that) screenshot) "
                   r"(?:with|about|of|showing|that (?:says|has|shows)) (.+)")
_COMMANDS = {"sort my screenshots": "on", "organise my screenshots": "on", "organize my screenshots": "on", "tidy my screenshots": "on", "turn on screenshot brain": "on",
             "turn off screenshot brain": "off", "stop sorting screenshots": "off", "stop sorting my screenshots": "off",
             "sort my old screenshots too": "old", "put my screenshots back": "undo", "what was that called before": "before",
             "what was that screenshot called before": "original", "read that screenshot": "read", "read the screenshot aloud": "read"}


def command(text):
    t = " ".join(text.casefold().strip(" .!?").split())
    if t in _COMMANDS:
        return _COMMANDS[t], ""
    if m := _FIND.fullmatch(t):
        return "find", m[1]
    if m := re.fullmatch(r"(?:the )?(first|second|third) one", t):
        return "pick", ("first", "second", "third").index(m[1])
    return "", ""


def blocked(app):
    return app.casefold().removesuffix(".exe").replace(" ", "") in OFF_LIMITS | {"terminal", "keychainaccess", "passwords", "iterm2"}


def describe(raw, app):
    text = unicodedata.normalize("NFKC", (raw or app)[:32000]).replace("\u2011", "-")
    folder = next((f for f, pattern in RULES if re.search(rf"\b(?:{pattern})\b", text + " " + app, re.I)), "Other")
    if re.search(r"\b(?:1password|bitwarden|keepass(?:xc)?|lastpass|dashlane|keychain access)\b", text, re.I):
        return "Password manager", "Other", "Password manager"
    for label, pattern in LABELS:
        if re.search(pattern, text, re.I):
            if label == "Password" and re.search(r"wi[ ‐-]?fi|wireless|network security", text, re.I):
                label = "Wi-Fi password"
            return label, folder, label
    said = text.splitlines()
    for label, pattern in _MAYBE:
        if any(pattern.search(line) and _CODELIKE.search("\n".join(said[max(0, i-2):i+3])) for i, line in enumerate(said)):
            return label, folder, label
    text = without_secrets(text)
    if "@" in text:
        text = _EMAIL.sub(" ", text)

    def keep_token(match):
        token = match[0]
        if "@" in token or len(token) >= 24 and not token.startswith(("https://", "http://")):
            return " "
        if len(token) >= 5 and any(c.isdigit() for c in token) and any(c.isalpha() for c in token):
            return " "
        return token

    text = _NUMBER.sub(" ", text.replace(GONE, " "))
    text = _TOKEN.sub(keep_token, text)
    text = re.sub(r"https?://([^/\s?#]+)[^\s]*", r"\1", text, flags=re.I)
    lines = [" ".join(line.split()) for line in text.splitlines()]
    kept = "\n".join(line for line in lines if line)[:6000]
    candidates = [line for line in lines if 3 <= len(line) <= 100 and re.search(r"[^\W\d_]{2}", line)]
    title = next((line for line in candidates if len(line.split()) >= 2), next(iter(candidates), "Screenshot"))
    title = re.sub(r"[^\w ,.'()&-]", " ", title)
    title = " ".join(title.split())[:55].strip(" ._-") or "Screenshot"
    if re.match(r"^(?:con|prn|aux|nul|(?:com|lpt)[1-9]) *\.", title, re.I):
        title = "Screenshot " + title
    return title, folder, kept if raw else ""


def matches(query, items, now):
    dates = _dates(query, now)
    start, end, rest = (dates[0].timestamp(), dates[1].timestamp(), dates[3]) if dates else (None, None, query)

    def tokens(s):
        return re.findall(r"[^\W_]+", s.casefold().replace("wi-fi", "wifi"))
    words = set(tokens(rest)) - {"a", "the", "my", "in", "on", "from", "of", "with", "it", "about"}
    scored = []
    for item in items:
        if start is not None and not start <= item["at"] < end:
            continue
        terms = set(tokens(item["name"] + " " + item["text"]))
        scores = [1 if w in terms else max((SequenceMatcher(None, w, t).ratio() for t in terms if abs(len(w) - len(t)) <= 2), default=0)
                  for w in words]
        if scores and min(scores) < .65 or not scores and start is None:
            continue
        scored.append((sum(scores), item["at"], item["ticket"]))
    return [key for _, _, key in sorted(scored, reverse=True)[:3]]
