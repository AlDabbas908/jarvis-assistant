"""Resolve just two local files, preserving ties and asking which came first."""
from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from . import which_file
from .actions.runner import plain
from .document_diff import KINDS
from .in_front import make_in_front
from .version_words import Match, matching, pick

_BOTH = re.compile(r"(?:(?:these|those|the|both|my) )?(?:(?:two|2|both|selected|open) ){0,3}(?:files|documents|word files|word documents|pdfs|drafts|contracts|essays|text files)(?: i (?:selected|have open))?|(?:these|those) (?:two|2)|(?:the )?(?:two|2) (?:i have open|i selected|selected|open)")
_FILE = re.compile(r"\b(?:files?|documents?|contracts?|agreements?|essays?|drafts?|reports?|papers?|assignments?|ia|pdfs?|docx?|docm|txt|markdown|md)\b")
_THIS = re.compile(r"this(?: one| file| document| pdf| draft| contract)?|(?:the )?(?:open (?:one|file|document|pdf|draft)|(?:one|file|document) (?:i have open|in front(?: of me)?))")
_RETURNED = re.compile(r"(?:(?:the|my) )?(?:one|copy|draft|essay|file|document) (?:that )?(?:(?:the|my) )?teacher (?:sent back|returned|marked|gave back)")
_PRODUCTS = re.compile(r"\b(?:prices?|products?|cheapest|cheaper|best|better|buy|deals?|phones?|laptops?|tumble dryers?|shops?)\b|\b(?:write|put|send|make|save) (?:me |it |them |that )")
_SPLIT = re.compile(r" (?:and|with|against|to|vs\.?|versus) ")


def clean(text):
    return " ".join(plain(text).casefold().strip(" .?!,").split())


def request(text, files=None):
    t = clean(text)
    m = re.fullmatch(r"(?:compare|diff|what(?:'s| has)? changed between|what(?:'s| is) different between|(?:show me |tell me )?(?:the )?differences? between|what(?:'s| is) the difference between) (.+)", t)
    if not m or _PRODUCTS.search(t) or re.search(r"\bsince\b", t):
        return None
    what = m[1]
    if _BOTH.fullmatch(what):
        return ("", "")
    pair = _SPLIT.split(what, maxsplit=1)
    if len(pair) != 2:
        return None
    if _FILE.search(what) or _RETURNED.fullmatch(pair[1]) or all(re.fullmatch(r'".+"', name) for name in pair):
        return tuple(pair)
    # Bare names are also products and places. Only recognise them with local evidence.
    if hasattr(getattr(files, "index", None), "listed"):
        need = {name for name in pair if not _THIS.fullmatch(name)}
        if need:
            for f in files.index.listed():
                if not f.folder and f.stem.casefold() in need and "." + f.ext in KINDS:
                    need.remove(f.stem.casefold())
                    if not need:
                        return tuple(pair)


@dataclass
class Question:
    ask: str
    options: list[Match]
    answer: Callable   # text -> pair of names, picked paths, or None for a different request


def _options(paths):
    return [Match(p) for p in dict.fromkeys(map(Path, paths)) if p.suffix.lower() in KINDS and not p.name.startswith("~$")]


def _which(text, options):
    t = clean(text)
    exact = [m for m in options if t.strip('"') in (m.path.stem.casefold(), m.path.name.casefold())]
    return exact[0] if len(exact) == 1 else pick(t, options)


def _order(options, names):
    """The order mentioned, the selection order and modification times aren't evidence of age."""
    a, b = options
    if _RETURNED.fullmatch(names[1]) and "draft" in names[0]:
        return a.path, b.path
    for i, (one, other) in enumerate(((a, b), (b, a))):
        left, right = [m.path.stem.casefold().replace("_", " ") for m in (one, other)]
        if re.search(r"\b(?:original|old|older|before|draft)\b", left) and re.search(r"\b(?:new|newer|after|final|revised|returned|marked)\b", right):
            return one.path, other.path
        if re.search(r"\b(?:older|original)\b", names[i]) and re.search(r"\b(?:newer|revised|final)\b", names[1 - i]):
            return one.path, other.path

    def answer(text):
        t = re.sub(r" (?:is|was) (?:the )?(?:older|oldest|original|earlier)(?: one)?$", "", clean(text))
        if chosen := _which(t, options):
            return (a.path, b.path) if chosen == a else (b.path, a.path)
    return Question("Which file is older? Say first or second.", options, answer)


def _ask_pair(options):
    def answer(text):
        parts = _SPLIT.split(clean(text).removeprefix("compare "), maxsplit=1)
        if len(parts) == 2:
            pair = [_which(name, options) for name in parts]
            if all(pair) and pair[0] != pair[1]:
                return _order(pair, parts)
            if not any(pair):
                return tuple(parts)
        if _BOTH.fullmatch(clean(text)):
            return ("", "")
    return Question("Which two files should I compare? Say both names or select them and say “these two”.", options[:12], answer)


def _resolve(choices, names):
    for i, group in enumerate(choices):
        if len(group) == 1:
            continue
        other = choices[1 - i]
        options = group[:12]

        def answer(text):
            if chosen := _which(text, options):
                selected = [[chosen], other] if i == 0 else [other, [chosen]]
                return _resolve(selected, names)
            if not options and clean(text) not in ("yes", "no", "cancel", "never mind"):
                return (clean(text), names[1]) if i == 0 else (names[0], clean(text))
        which = "first" if i == 0 else "second"
        return Question(f"Which file do you mean for the {which} one?", options, answer)
    pair = [c[0] for c in choices]
    return _order(pair, names) if pair[0] != pair[1] else _ask_pair(pair[:1])


def find(brain, names):
    files = brain.files
    front = brain.file_jobs.in_front if brain.file_jobs else make_in_front(brain.actions.pc, files)
    try:
        kind, paths = front.look() if front else ("", [])
    except Exception:
        if names == ("", "") or any(_THIS.fullmatch(name) for name in names):
            raise
        kind, paths = "", []  # a busy editor doesn't prevent a search by name
    selected = _options(paths) if kind == "files" else []
    if names == ("", ""):
        if kind == "files" and len(selected) < len(paths):
            return _ask_pair(selected)
        if len(selected) < 2 and front and hasattr(front, "open_documents"):
            selected = _options([m.path for m in selected] + front.open_documents())
        return _order(selected, names) if len(selected) == 2 else _ask_pair(selected)

    indexed = None

    def named(name):
        nonlocal indexed
        if _THIS.fullmatch(name):
            return selected
        if name in ("it", "that", "that one"):
            found = which_file.one(name, files, brain.ias)
            if found:
                return _options([found.path])
        returned = _RETURNED.fullmatch(name)
        generic_draft = name in ("the draft", "my draft", "draft")

        def match(options):
            if returned or generic_draft:
                pattern = r"\b(?:returned|marked|feedback|teacher)\b" if returned else r"\bdraft\b"
                return [p for p in options if re.search(pattern, p.path.stem.replace("_", " "), re.I)]
            # "A" at the end of "contract A" is a label, even though file search ignores articles.
            if label := re.search(r" (\w)(?:\.\w+)?$", name.strip('"')):
                options = [p for p in options if label[1] in re.findall(r"[^\W_]+", p.path.stem.casefold())]
            return matching(name.strip('"'), options, files.now())

        matches = match(selected)
        if matches:
            return matches
        if indexed is None:
            indexed = _options(f.path for f in files.index.files(fresh=True) if not f.folder and not f.code)
        matches = match(indexed)
        if not matches and re.search(r"\b(?:ia|internal assessment)\b", name):
            found = which_file.one(name, files, brain.ias)
            if found:
                return _options([found.path])
        return matches

    choices = [named(name) for name in names]
    if _RETURNED.fullmatch(names[1]) and len(selected) == 2 and len(choices[0]) == 1 and choices[0][0] in selected:
        choices[1] = [p for p in selected if p != choices[0][0]]
    return _resolve(choices, names)
