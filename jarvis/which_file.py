"""One of the user's own files, from the way they say it ("my physics IA", "the lab report", "it"), for the parts of Jarvis that
do something with a file: putting it on an email.
"""
from __future__ import annotations

import os
import re

from .files import File, parse, score

_IT = re.compile(r"(?:it|that|this|(?:that|this|the) (?:file|document|one|draft))", re.I)


def one(said: str, files, ias=None) -> File | None:
    """The file they mean: the newest of those that fit best. None if there is none."""
    said = re.sub(r"\s+", " ", said).strip(" .\"'")
    if files is None or not said:
        return None
    if _IT.fullmatch(said):
        return files.just_found()
    draft = ias.draft_of(f"my {re.sub(r'^(?:my|the) ', '', said, flags=re.I)}") if ias is not None else None
    draft = draft[0] if draft and os.path.exists(draft[0].path) else None
    if draft and re.search(r"\b(?:ia|internal assessment|tok essay)\b", said, re.I) and not re.search(r"\b(?:pdf|v\d+|version \d|first|old\w*)\b", said, re.I):
        return draft
    want = parse(said, files.now(), told=True)
    if want is None or want.kind == "folder":
        return draft
    want.sure = True
    found = [f for f in files.matching(want) if not f.folder and os.path.exists(f.path)]
    if not found or want.latest:
        return found[0] if found else draft  # "my economics commentary", when no file is called that
    top = max(score(want, f) for f in found)
    return next(f for f in found if score(want, f) >= top - 0.1)
