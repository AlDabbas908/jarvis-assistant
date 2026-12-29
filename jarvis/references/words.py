"""Only words fetched from an open source can verify a quotation. Never use a search snippet."""
from __future__ import annotations

import re
from difflib import SequenceMatcher

from .essay import MISSING, RIGHT, UNKNOWN, WRONG, Change, Finding

_WORD = re.compile(r"\w+(?:[’'-]\w+)*")
_EDIT = re.compile(r"…|\. *\. *\.|\[[^\]]*\]")


def _near(wanted, words):
    """Compare short windows around shared words, with room for an insertion or omission."""
    if not 3 <= len(wanted) <= 150:
        return None
    offsets = {}
    for i, word in enumerate(wanted):
        offsets.setdefault(word, []).append(i)
    votes = {}
    for i, word in enumerate(words):
        for j in offsets.get(word, ())[:8]:
            at = i - j
            if at >= 0:
                votes[at] = votes.get(at, 0) + 1
    best, choices = 0, set()
    for at in sorted(votes, key=votes.get, reverse=True)[:12]:
        for start in (at, at - 1, at + 1):
            if start < 0:
                continue
            for n in (len(wanted), len(wanted) - 1, len(wanted) + 1):
                part = words[start:start+n]
                # At least one shared edge. Don't change words around an unanchored match.
                if len(part) < n or (part[0] != wanted[0] and part[-1] != wanted[-1]):
                    continue
                if n != len(wanted) and (part[0] != wanted[0] or part[-1] != wanted[-1]):
                    continue
                match = SequenceMatcher(None, wanted, part, autojunk=False)
                score = match.ratio()
                if score < max(best, .66):
                    continue
                if score > best:
                    choices.clear()
                best = score
                choices.add(tuple(part))
    if len(choices) == 1:
        return list(choices.pop())


def compare(q, source, where):
    def result(status, why, change=None):
        return Finding("Quote", q.label, status, f"{why} ({where})", change)

    words = _WORD.findall(source)
    tokens = list(_WORD.finditer(q.words))
    wanted = [w[0] for w in tokens]
    if not words or not wanted:
        return result(UNKNOWN, "No readable words to compare.")
    # Compare whole words, case and order included. Ignore layout and surrounding punctuation.
    line = " " + " ".join(words) + " "
    if _EDIT.search(q.words):
        parts = [" ".join(_WORD.findall(s)) for s in _EDIT.split(q.words)]
        start = 0
        for part in filter(None, parts):
            at = line.find(" " + part + " ", start)
            if at < 0:
                return result(MISSING, "I couldn't find all the quoted portions in order in the available text.")
            start = at + len(part) + 1
        return result(UNKNOWN, "The visible portions occur in order. Check the omission or bracketed change in context." if any(parts)
                      else "No unedited words to compare.")
    if " " + " ".join(wanted) + " " in line:
        return result(RIGHT, "I compared every word in order.")
    near = _near(wanted, words)
    if not near:
        return result(MISSING, "I couldn't locate these words in the available text.")
    differences, change = [], None
    for tag, a, b, i, j in SequenceMatcher(None, wanted, near, autojunk=False).get_opcodes():
        if tag == "equal":
            continue
        old, new = " ".join(wanted[a:b]), " ".join(near[i:j])
        if tag == "replace":
            differences.append(f"“{old}” → “{new}”")
            if b == a + 1 and j == i + 1 and len(new) <= 60:
                change = Change(q.at + tokens[a].start(), old, new)
        else:
            position = f"after “{wanted[a-1]}”" if a else "at the start"
            differences.append(f"extra “{old}” {position}" if old else f"missing “{new}” {position}")
    return result(WRONG, "Closest passage differs. " + ", ".join(differences), change if len(differences) == 1 else None)
