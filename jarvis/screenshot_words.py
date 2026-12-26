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
    ("Password", r"pass[\s_-]?(?:w[o0]rd|code|phrase)|passwd|pwd|contrase[ñn]a|mot de passe|passwort|kennwort|\bsenha\b|palavra-passe|wachtwoord|\bparola\b|[şs]ifre|hasło|пароль|密[码碼]|パスワード|비밀번호|كلمة (?:المرور|السر)|network (?:security )?key|wpa[23]?[ -]?psk|\bssid\b|"
                 r"[•●∙⬤*]{4,}|\blog-?in\s*(?::|is\b|for\b|details\b)|\b(?:sign|log)[ -]?in\b[\s\S]{0,200}\buser ?name\b|\buser ?name\b[\s\S]{0,200}\b(?:sign|log)[ -]?in\b"),
    ("Verification code", r"\b(?:otp|cvv|cvc|2fa|mfa)\b|\b(?:verification|security|login|one[ -]time|backup|recovery)\s+c[o0]des?\b|sicherheitscode|best[äa]tigungscode|c[oó]digo de (?:seguridad|verificaci[oó]n|seguran[cç]a|verifica[cç][aã]o)|code de (?:s[ée]curit[ée]|v[ée]rification)|codice di (?:sicurezza|verifica)|رمز (?:التحقق|التأكيد)"),
    ("Private key", r"\b(?:api|access|private|secret|recovery|license|licence|product|wifi|wi-fi)[\s_-]*(?:key|token)|\b(?:bearer|seed phrase|recovery phrase|(?:backup|recovery|seed) words)\b"),
    ("Payment card", r"\b(?:credit card|debit card|card number|iban)\b|(?<!\d)\d(?:[ -]?\d){12,18}(?!\d)"),
)
# Everyday words too ("promo code", "pin this chat"), so these count only with something like a code within two lines.
_MAYBE = (("Verification code", re.compile(r"\b(?:pin|c[o0]de)\b", re.I)), ("Private key", re.compile(r"\b(?:secret|token)\b|\bkey\s*[:=]", re.I)))
_CODELIKE = re.compile(r"(?<![\d:.,/-])\d(?:[ -]?\d){3,7}(?![\d:.,/-])|(?=\S*\d)(?=\S*[A-Za-z])[\w+/=-]{5,}")
_EMAIL = re.compile(r"[\w.+%-]+\s*@\s*[\w.-]+(?:\s*\.\s*[\w-]+)+")
_NUMBER = re.compile(r"(?<!\d)\d(?:[ -]?\d){3,}(?!\d)")
_TOKEN = re.compile(r"\S+")
_LINK = r"(?:with|about|of|showing|from when|where|(?:that|which) (?:says?|has|have|had|shows?|mentions?))"
_FIND = re.compile(
    rf"(?:(?:can|could) you )?(?:please )?(?:(?:find|show|get|open|pull up|bring up|look for|search for)(?: me)?|where is|where's|where are|where did i put|do i have|have i got) "
    rf"(?:(?:the|my|a|an|that|those|any) )?(?:old )?screen ?shots? (?:(?:that )?i (?:took|have|made|saved) )?{_LINK} (.+)|"
    rf"(?:the|that) screen ?shot {_LINK} (.+)|"
    r"which (?:one )?(?:of my )?screen ?shots? (?:has|have|had|shows?|says?|mentions?|(?:is|was) (?:about|of)) (.+)|"
    r"(?:search|look|check|go) (?:(?:through|in) )?(?:all )?(?:of )?my (?:old )?screen ?shots for (.+)|"
    r"(?:find|look for|search for) (.+) in my screen ?shots")
_MORE = re.compile(r"(?:,| and| then|,? and then) (?:send|email|e-mail|message|text|whatsapp|share|delete|remove|move|copy|print|rename|put|paste|read|tell|summari[sz]e|explain|translate|remind|add)\b")
_COMMANDS = {"sort my screenshots": "on", "organise my screenshots": "on", "organize my screenshots": "on", "tidy my screenshots": "on", "turn on screenshot brain": "on",
             "turn off screenshot brain": "off", "stop sorting screenshots": "off", "stop sorting my screenshots": "off",
             "sort my old screenshots too": "old", "put my screenshots back": "undo", "what was that called before": "before",
             "search my screenshots": "look", "read my screenshots": "look", "look through my screenshots": "look",
             "stop reading my screenshots": "unlook", "stop searching my screenshots": "unlook", "stop looking through my screenshots": "unlook",
             "show me that screenshot": "found", "show that screenshot": "found", "show me the screenshot": "found", "show me the screenshot you found": "found",
             "what was that screenshot called before": "original", "read that screenshot": "read", "read the screenshot aloud": "read"}


def command(text):
    t = " ".join(text.casefold().strip(" .!?").split())
    if t in _COMMANDS:
        return _COMMANDS[t], ""
    if m := _FIND.fullmatch(t):
        what = re.sub(r"(?:,| and)? (?:open|show me) it$|(?: for me)?(?: please)?$", "", next(g for g in m.groups() if g))
        return ("", "") if not what or _MORE.search(what) else ("find", what)  # what else is to be done with it is the planner's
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
            if label == "Password" and re.search(r"wi[ ‐-]?fi|wireless|network security|\bssid\b", text, re.I):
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


# What is said of a picture with a secret in it. Only the label was kept, so "the Netflix password" can't be told from another.
_SECRET = (
    (r"pass ?(?:words?|codes?|phrases?)|log ?ins?", ("Password", "Wi-Fi password", "Password manager")),
    (r"(?:\w+ )?codes?|pins?|otp", ("Verification code",)),
    (r"(?:api|licen[cs]e|product|access|recovery|secret|private)? ?(?:keys?|tokens?)|seed phrase", ("Private key",)),
    (r"(?:bank|credit|debit|payment)? ?cards?|iban|bank (?:details|account)", ("Payment card",)),
)
_SMALL = {"a", "an", "the", "my", "in", "on", "from", "of", "with", "it", "about", "to", "for", "is", "was", "at", "and", "that", "says", "said", "i", "me", "some", "s"}


def with_secrets(query, items, now):
    """The newest pictures with the kind of secret that was asked for, when nothing else tells them apart."""
    labels = {label for pattern, kinds in _SECRET for label in kinds if re.search(rf"\b(?:{pattern})\b", query, re.I)}
    dates = _dates(query, now)
    return [i["ticket"] for i in sorted(items, key=lambda i: i["at"], reverse=True)
            if i["text"] in labels and (not dates or dates[0].timestamp() <= i["at"] < dates[1].timestamp())][:3]


def _likeness(word, vocabulary):
    """{term: how alike} for the terms that may be `word` as a text reader or a typist would get it wrong. Short words must be right: "us" isn't "bus"."""
    alike = {word: 1, word + "s": .95}
    if len(word) > 3:
        if len(word) > 4 and word.endswith("s"):
            alike[word[:-1]] = .95
        least, letters, m = .8 if len(word) == 4 else .7, set(word), SequenceMatcher(None, "", word)
        for t in vocabulary:
            if abs(len(t) - len(word)) <= 2 and len(letters.intersection(t)) * 2 > len(letters) and t not in alike:
                m.set_seq1(t)
                if m.real_quick_ratio() >= least and m.quick_ratio() >= least and (r := m.ratio()) >= least:
                    alike[t] = r
    return alike


def matches(query, items, now):
    dates = _dates(query, now)
    start, end, rest = (dates[0].timestamp(), dates[1].timestamp(), dates[3]) if dates else (None, None, query)

    def tokens(s):
        return re.findall(r"[^\W_]+", s.casefold().replace("wi-fi", "wifi"))
    words = set(tokens(rest)) - _SMALL
    if not words and start is None:
        return []
    items = [i for i in items if start is None or start <= i["at"] < end]
    terms = [set(tokens(i["name"] + " " + i["text"])) for i in items]
    alike = [_likeness(w, set().union(*terms)) for w in words]
    scored = []
    for item, has in zip(items, terms):
        scores = [max((a[t] for t in a.keys() & has), default=0) for a in alike]
        if all(scores):
            scored.append((sum(scores), item["at"], item["ticket"]))
    return [key for _, _, key in sorted(scored, reverse=True)[:3]]
