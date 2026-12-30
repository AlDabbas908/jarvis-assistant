"""Search keys only. Never use these for an address, a chat ID, a path or permission to act."""
from __future__ import annotations

import re
import unicodedata

MARKS = r"\u0610-\u061a\u064b-\u065f\u0670\u06d6-\u06dc\u06df-\u06e4\u06e7-\u06e8\u06ea-\u06ed"
_MARKS = re.compile(rf"[{MARKS}ـ]")
_ARABIC = re.compile(r"[\u0600-\u06ff\u0750-\u077f\u08a0-\u08ff\ufb50-\ufdff\ufe70-\ufefc]")
_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")
_SAME = str.maketrans("أإآٱٲٳٵىیةؤئگڤ", "اااااااييهويكف")
_WORD = re.compile(r"[^\W\d_]+")


def arabic(text: str) -> bool:
    return bool(_ARABIC.search(text))


def digits(text: str) -> str:
    return text.translate(_DIGITS)


def spelling(text: str) -> str:
    """Keep case and punctuation until the caller has split a filename or parsed a request."""
    if not arabic(text):
        return text
    # Normalise presentation forms without e.g. turning superscripts in a filename into digits.
    if re.search(r"[\ufb50-\ufdff\ufe70-\ufefc]", text):
        text = re.sub(r"[\ufb50-\ufdff\ufe70-\ufefc]+", lambda m: unicodedata.normalize("NFKC", m[0]), text)
    return digits(_MARKS.sub("", text).translate(_SAME))


# A small set of common spellings. No guessing from consonants or matching half a name.
_NAMES = {
    "محمد": "mohammed muhammad mohamed muhammed mohammad mohamad",
    "أحمد": "ahmad ahmed", "محمود": "mahmoud mahmud", "علي": "ali",
    "عمر": "omar umar", "يوسف": "yousef yusuf youssef", "خالد": "khaled khalid",
    "إبراهيم": "ibrahim ebrahim", "عبدالله": "abdullah abdallah", "حسن": "hasan hassan",
    "حسين": "hussein husain hussain", "عباس": "abbas", "حمزة": "hamza hamzah",
    "سارة": "sara sarah", "ليلى": "layla leila laila", "مريم": "maryam mariam",
    "فاطمة": "fatima fatimah", "نور": "noor nour", "هدى": "huda hoda",
    "زينب": "zainab zaynab", "مصطفى": "mustafa mostafa", "عائشة": "aisha ayesha",
}
_FORMS = {spelling(n): [n, *latin.split()] for n, latin in _NAMES.items()}
_KEYS = {spelling(w): k for k, forms in _FORMS.items() for w in forms}


def key(text: str) -> str:
    """Compare whole words across scripts, retaining separators and numbers."""
    return _WORD.sub(lambda m: _KEYS.get(m[0], m[0]), spelling(text).lower())


def spellings(word: str) -> list[str]:
    """Known forms of one search term, including its unmarked Arabic form."""
    return list(dict.fromkeys([word, spelling(word), *_FORMS.get(key(word), [])]))


def searches(name: str) -> list[str]:
    """WhatsApp filters server-side too. Try alternate scripts before giving up on a full name."""
    words = name.split()
    if not words:
        return []
    if len(words) == 1:
        return spellings(name)
    options = [_FORMS.get(key(w), [spelling(w)]) for w in words]
    variants = [" ".join(row[min(i, len(row) - 1)] for row in options) for i in range(max(map(len, options)))]
    seen = {}
    for variant in [name, spelling(name), *variants]:
        seen.setdefault(variant.casefold(), variant)
    return list(seen.values())


def variants(text: str) -> str:
    """Only additional tokens for the local full-text index. Marks can split a word in SQLite."""
    return " ".join(dict.fromkeys(w for w in re.findall(r"[^\W_]+", key(text)) if arabic(w) or w.isdigit()))


def different(asked: str, shown: str) -> bool:
    """Does this Arabic or transliterated result need a separate choice before a send?"""
    if not asked or asked.casefold() == shown.casefold():
        return False
    if arabic(asked + shown):
        return True
    # "Muhammad" found as "Mohammed Saleh", but not the usual "Omar" in "Omar Saleh".
    words = set(_WORD.findall(shown.casefold()))
    aliases = {_KEYS[w] for w in words if w in _KEYS}
    return any(w not in words and _KEYS.get(w) in aliases for w in _WORD.findall(asked.casefold()))
