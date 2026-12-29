"""Offline snapshot of old requests, one isolated first turn at a time.

Run MESSY_OUT=before python -m pytest -q -n4 tests/old_talks.py and repeat
with MESSY_OUT=after MESSY_COMPARE=before. Keep the same input file for dates
in the old talks. Compare the JSON files in .pytest_cache/<name> by number, ignoring wording,
paths, clocks and other reply details that can change between runs.
"""
import ast
import json
import os
from pathlib import Path

import pytest

import test_guide
import live_everyday
import live_newcomer
import live_tasks
import test_messy_day
import test_messy_new
import test_together
import together
from test_guide import everything, understood  # noqa: F401

from jarvis import abilities
from jarvis.guide import FEATURES, shown_by


def requests():
    for f in FEATURES:
        yield from f.say
        if abilities.known_words_only(f) and f.key not in abilities._OF_THE_CAST:
            yield abilities.example(f)
    for talks in (live_tasks.TALKS, live_newcomer.TALKS):
        for turns in talks.values():
            for words, *_ in turns:
                if isinstance(words, str):
                    yield words
    for words, *_ in live_everyday.CASES.values():
        yield words
    for words, _ in together.WHATSAPP_LAST:
        yield words
    for module in (test_together, test_messy_new, test_messy_day):
        for test in vars(module).values():
            for mark in getattr(test, "pytestmark", ()):
                if mark.name != "parametrize":
                    continue
                keys, rows = mark.args[:2]
                for row in rows:
                    if keys == "talk":
                        for words, *_ in row:
                            yield words
                    elif "said" in keys or "first" in keys:
                        fields = [k.strip() for k in keys.split(",")]
                        for k, words in zip(fields, row if len(fields) > 1 else [row]):
                            if k in ("said", "first", "then"):
                                yield words


def other_examples():
    """The small inline tables and single requests next to the parametrized tests."""
    argument = {"owner": 1, "say": 1, "ask": 1, "understood": 1, "wont_play": 1, "jmain.respond": 2,
                **dict.fromkeys(("parse", "parse_remember", "understand", "wanted", "confirm_reply",
                                 "changed_mind", "classify", "dj.asked", "brain.instant", "brain.local_route",
                                 "brain.answer", "b.instant", "jarvis.instant"), 0)}
    for module in (test_together, test_messy_day, test_messy_new, test_guide):
        for node in ast.walk(ast.parse(Path(module.__file__).read_text(encoding="utf-8"))):
            if isinstance(node, ast.For) and isinstance(node.iter, (ast.List, ast.Tuple)):
                target = ast.unparse(node.target)
                if target in ("said", "(said, whose)"):
                    for row in node.iter.elts:
                        word = row if target == "said" else row.elts[0]
                        if isinstance(word, ast.Constant) and isinstance(word.value, str):
                            yield word.value
            if isinstance(node, ast.Call):
                i = argument.get(ast.unparse(node.func))
                if i is not None and i < len(node.args):
                    value = node.args[i]
                    if isinstance(value, ast.Constant) and isinstance(value.value, str):
                        yield value.value


CACHE = Path(".pytest_cache")
SPOKEN = CACHE / "old-talks.json"
CACHE.mkdir(exist_ok=True)
if not SPOKEN.exists():
    # Several pytest workers may collect the same tests.
    temp = SPOKEN.with_suffix(f".{os.getpid()}")
    temp.write_text(json.dumps(sorted(set(requests()))), encoding="utf8")
    temp.replace(SPOKEN)
WORDS = json.loads(SPOKEN.read_text(encoding="utf8"))
WORDS.extend(sorted(set(other_examples()) - set(WORDS)))


@pytest.mark.parametrize("i", range(len(WORDS)))
def test_old(i, everything):
    words = WORDS[i]
    command = everything.command(words)
    if command:
        result = {"command": command}  # understood requires a non-command
    else:
        entry = understood(everything, words)
        result = dict(route=entry["route"], local=entry.get("local"), features=shown_by(entry),
                      tools=[s.get("tool") for s in entry.get("steps", ())])
    out = CACHE / os.environ.get("MESSY_OUT", "old")
    out.mkdir(exist_ok=True)
    row = [words, result]
    (out / f"{i}.json").write_text(json.dumps(row), encoding="utf8")
    if previous := os.environ.get("MESSY_COMPARE"):
        assert row == json.loads((CACHE / previous / f"{i}.json").read_text(encoding="utf8"))
