"""Offline snapshot of old requests, one isolated first turn at a time.

Run MESSY_OUT=before python -m pytest -q -n4 tests/old_talks.py and repeat
with MESSY_OUT=after MESSY_COMPARE=before. Keep the same input file for dates
in the old talks. Compare the JSON files in .pytest_cache/<name> by number, ignoring wording,
paths, clocks and other reply details that can change between runs.

For a different checkout, copy this script and set MESSY_INPUT to the absolute
path to the first run's old-talks.json. This also works on 1.3.0, which predates
some of these tests. Generate the input on the newer checkout first.
"""
import ast
import json
import os
from pathlib import Path

import pytest

import test_guide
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
    import live_everyday
    import messy_since
    import test_messy_since

    yield from together.phrases()
    yield from messy_since.MODEL_ONLY.values()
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
    for module in (test_together, test_messy_new, test_messy_day, test_messy_since):
        for test in vars(module).values():
            for mark in getattr(test, "pytestmark", ()):
                if mark.name != "parametrize":
                    continue
                keys, rows = mark.args[:2]
                for row in rows:
                    if keys == "talk":
                        for words, *_ in row:
                            yield words
                    elif keys == "was, to, hour":
                        yield f"make it {row[1]}"
                    else:
                        fields = [k.strip() for k in keys.split(",")]
                        for k, words in zip(fields, row if len(fields) > 1 else [row]):
                            if k in ("said", "first", "then", "request_text", "start", "next_request"):
                                yield words


def other_examples():
    """The small inline tables and single requests next to the parametrized tests."""
    argument = {"owner": 1, "say": 1, "ask": 1, "understood": 1, "wont_play": 1, "jmain.respond": 2, "r.act": 1, "own_jobs._allowed": 1,
                **dict.fromkeys(("parse", "parse_remember", "understand", "wanted", "confirm_reply",
                                 "changed_mind", "classify", "dj.asked", "brain.instant", "brain.local_route",
                                 "brain.answer", "b.instant", "jarvis.instant", "r.handle", "after_preface", "ask_my_files.request",
                                 "word_edit.parse", "friend_talk.parse", "brain.offline_later.failed", "brain.ways.note",
                                 "brain.photos.answered"), 0)}
    import test_messy_since

    for module in (together, test_together, test_messy_day, test_messy_new, test_messy_since, test_guide):
        for node in ast.walk(ast.parse(Path(module.__file__).read_text(encoding="utf-8"))):
            if isinstance(node, ast.For) and isinstance(node.iter, (ast.List, ast.Tuple)):
                target = ast.unparse(node.target)
                if target in ("said", "text", "(said, whose)", "(words, expected)"):
                    for row in node.iter.elts:
                        word = row if target in ("said", "text") else row.elts[0]
                        if isinstance(word, ast.Constant) and isinstance(word.value, str):
                            yield word.value
            if isinstance(node, ast.Call):
                if ast.unparse(node.func) == "brain.history.append" and isinstance(node.args[0], ast.Tuple):
                    first = node.args[0].elts[0]
                    if isinstance(first, ast.Constant) and isinstance(first.value, str):
                        yield first.value
                i = argument.get(ast.unparse(node.func))
                if i is not None and i < len(node.args):
                    value = node.args[i]
                    if isinstance(value, ast.Constant) and isinstance(value.value, str):
                        yield value.value


CACHE = Path(".pytest_cache")
SPOKEN = Path(os.environ.get("MESSY_INPUT", CACHE / "old-talks.json"))
CACHE.mkdir(exist_ok=True)
if not os.environ.get("MESSY_INPUT") and not os.environ.get("MESSY_COMPARE"):
    # Several pytest workers may collect the same tests.
    temp = SPOKEN.with_suffix(f".{os.getpid()}")
    temp.write_text(json.dumps(sorted(set(requests()) | set(other_examples()))), encoding="utf8")
    temp.replace(SPOKEN)
WORDS = json.loads(SPOKEN.read_text(encoding="utf8"))


@pytest.mark.parametrize("i", range(len(WORDS)))
def test_old(i, everything):
    words = WORDS[i]
    # Pre-97b6acb1, the fake answered every app lookup with a string. Use
    # the same simulated inventory on both sides, even for a page watch.
    everything.actions.pc._app = lambda name: live_tasks.find_app(name, live_tasks.APPS)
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
