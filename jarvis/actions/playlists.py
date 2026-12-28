"""Which of the user's own Spotify playlists they mean: "the TST3 playlist", "my gym playlist".

Names said aloud come back spelt in other ways ("test three", "T S T 3"), so they are compared by
sound as well as spelling. A number has to match: tst2 is never played for tst3.
"""
from __future__ import annotations

import json
import re
import unicodedata
from difflib import SequenceMatcher
from pathlib import Path

from ..notes import _sound

CLOSE = 0.75    # at least this alike to be the one that was meant
APART = 0.07    # and this much closer than the next one, or he asks
_NUMBERS = {w: str(n) for n, w in enumerate("zero one two three four five six seven eight nine ten".split())}
_RHYMES = str.maketrans("bcdegpvjhmfx", "tttttttkknss")  # letters said one by one: "T S D" for "T S T"
ROW_KIND = (r"(?: (?:Pinned|Fijada|Épinglée|Angepinnt|Fissata|Fixada|مثبتة))?"
            r"(?: (?:Download(?:ed|ing)|Descargada|Téléchargée|Heruntergeladen|Scaricata|Baixada|تم التنزيل))?"
            r" (?:Playlist|Lista de reproducción|Lista de reprodução|Wiedergabeliste|قائمة تشغيل) • ")
_ROW = re.compile(r"(?P<name>.+?)" + ROW_KIND + ".*", re.S)
_CALLED = re.compile(r"^(?:.*\b)?playlists? (?:called|named) ", re.I)


def names_in(rows: list[str]) -> list[str]:
    """The playlists among the rows of Spotify's library, which also has artists and albums."""
    return list(dict.fromkeys(m["name"].strip() for r in rows if (m := _ROW.fullmatch(r.strip()))))


def says_playlist(what: str) -> bool:
    return bool(re.search(r"\bplaylists?\b", what, re.I))


def bare(what: str) -> str:
    """ "the TST3 playlist" -> "TST3"; "my playlist called old iconic" -> "old iconic". """
    what = _CALLED.sub("", what.strip(" .!?"))
    what = re.sub(r"^(?:(?:the|my|our|a|that|one of my) )+", "", what, flags=re.I)
    return re.sub(r"\s+", " ", re.sub(r"\bplaylists?\b", " ", what, flags=re.I)).strip(" .,'\"")


def _words(name: str) -> list[str]:
    plain = "".join(c for c in unicodedata.normalize("NFKD", bare(name)) if not unicodedata.combining(c)).lower().replace("'", "")
    return [_NUMBERS.get(w, w) for w in re.findall(r"[^\W\d_]+|\d+", plain)]


def likeness(heard: str, name: str) -> float:
    a, b = _words(heard), _words(name)
    if not a or not b:
        return 0.0
    if "".join(a) == "".join(b):
        return 1.0
    numbers = [[w for w in x if w.isdigit()] for x in (a, b)]
    if numbers[0] and numbers[1] and numbers[0] != numbers[1]:
        return 0.0
    x, y = ("".join(w for w in z if not w.isdigit()) for z in (a, b))
    alike = lambda p, q: SequenceMatcher(None, p, q).ratio() if p and q else 0.0
    score = max(alike(x, y), 0.95 * alike(_sound(x), _sound(y)))
    if max(len(x), len(y)) <= 5 and not re.search("[aeiou]", x + y):  # letters, not a word
        score = max(score, 0.95 * alike(x.translate(_RHYMES), y.translate(_RHYMES)))
    if numbers[0] != numbers[1]:
        score *= 0.8 if numbers[0] else 0.9
    if set(a) <= set(b) or (len(x) >= 4 and x in y):  # "the Kanye playlist" for "Best of Kanye"
        score = max(score, 0.85)
    return min(score, 0.99)


def find(heard: str, names: list[str]) -> tuple[str | None, list[str]]:
    """(the playlist meant or None, the ones it could be). With none meant, no names means nothing is close."""
    ranked = sorted(((likeness(heard, n), n) for n in names), key=lambda x: -x[0])
    close = [(s, n) for s, n in ranked if s >= CLOSE]
    if not close:
        return None, []
    if close[0][0] == 1.0 or len(close) == 1 or close[0][0] - close[1][0] >= APART:
        return close[0][1], []
    return None, [n for s, n in close if close[0][0] - s < APART]


def nearest(heard: str, names: list[str]) -> str | None:
    """The one to mention when none is close enough to play."""
    no_number = lambda n: re.sub(r"\d", "", " ".join(_words(n)))
    alike = lambda n: max(likeness(heard, n), 0.9 * likeness(no_number(heard), no_number(n)))
    best = max(names, key=alike, default=None)
    return best if best and alike(best) >= 0.6 else None


def load(path: Path | None) -> list[str]:
    try:
        return [str(n) for n in json.loads(path.read_text(encoding="utf-8"))] if path else []
    except (OSError, ValueError, TypeError):
        return []


def save(path: Path | None, names: list[str]):
    try:
        if path and names:
            path.write_text(json.dumps(names, ensure_ascii=False), encoding="utf-8")
    except OSError as e:
        print(f"[spotify] playlists not saved: {e}")
