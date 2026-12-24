"""Nothing private in the code: no sign-ins, addresses, phone numbers, home folders or private links, in any file git has.

This repository is public, so what is committed stays readable for good. Your own things belong in files git leaves out:
notes.md, contacts.md, settings.yaml, workspace/ and logs/. In a test, use made-up names, example.com addresses and
079 123 4567.
"""
import re
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
MADE_UP_USERS = "you|me|someone|x|r|sam|sara|user|name|public|runner"
MADE_UP_NUMBERS = re.compile(r"(?:962|0)?(?:79(?:1234567|1123456|123456|555\d{4}|1111111|9999999|0000\d{3})|788888888)")  # after the spaces are taken out
PRIVATE = {
    "a sign-in key": re.compile(r"\bsk-(?:ant-|proj-)?[\w-]{24,}|\bgh[pousr]_\w{30,}|\bgithub_pat_\w{30,}|\bAKIA[A-Z0-9]{16}\b|\bAIza[\w-]{30,}|\bya29\.[\w.-]{30,}|"
                                r"\bxox[abp]-[\w-]{20,}|\bpk\.eyJ[\w.-]{30,}|\btskey-\w+-\w{10,}|-----BEGIN [A-Z ]*PRIVATE KEY-----"),
    "a link to a private conversation": re.compile(r"\b(?:session|cse|chan|cmsg)_01[A-Za-z0-9]{20,}"),
    "somebody's home folder": re.compile(rf"(?:\b[A-Za-z]:[\\/]+Users[\\/]+|/Users/)(?!(?:{MADE_UP_USERS})\b)[A-Za-z][\w.-]*", re.I),
    "a personal email address": re.compile(r"(?<![\w.+-])(?!(?:name|new|other|someone|some\.one\+shop|shop|aramex)@)[\w.+-]+@(?:gmail|hotmail|outlook|live|icloud|yahoo|proton(?:mail)?|me)\.(?:com|me|co\.uk)\b", re.I),
}
PHONE = re.compile(r"(?<![\w.])(?:\+?962[ -]?|0)7[789](?:[ -]?\d){7}(?!\d)")
MADE_UP = "abcdefghij"  # in what a key looks like, in the tests that keep keys out of the log


def private_in(text: str) -> list[tuple[int, str]]:
    """(line, what it looks like) for everything in `text` that shouldn't be public."""
    found = []
    for i, line in enumerate(text.splitlines(), 1):
        found += [(i, what) for what, looks in PRIVATE.items() if any(MADE_UP not in m[0] for m in looks.finditer(line))]
        found += [(i, "a phone number") for m in PHONE.finditer(line) if not MADE_UP_NUMBERS.fullmatch(re.sub(r"\D", "", m[0]))]
    return found


def test_nothing_private_is_in_the_code():
    done = subprocess.run(["git", "ls-files", "-z"], cwd=ROOT, capture_output=True)
    if done.returncode:
        pytest.skip("not a git checkout")
    files = [ROOT / f for f in done.stdout.decode().split("\0") if f]
    read = [(f, f.read_bytes()) for f in files if f.is_file()]
    found = [f"{f.relative_to(ROOT)}:{i}: {what}" for f, data in read if b"\0" not in data[:4000] for i, what in private_in(data.decode("utf-8", "replace"))]
    assert not found, "Take these out before they are public:\n" + "\n".join(found)


@pytest.mark.parametrize("line, what", [
    ("key = 'sk-ant-" + "a1" * 20 + "'", "a sign-in key"), ("https://claude.ai/code/session" + "_01" + "Ab3" * 8, "a link to a private conversation"),
    ("C:\\Users\\" + "jsmith\\Desktop", "somebody's home folder"), ("j.smith" + "@gmail.com", "a personal email address"), ("call 079" + " 876 5432", "a phone number"),
])
def test_it_finds_them(line, what):
    assert private_in(line) == [(1, what)]


@pytest.mark.parametrize("line", ["C:\\Users\\you\\Vaults", "someone@gmail.com", "079 123 4567", "+962 79 123 4567", "session_0123abc"])
def test_made_up_ones_are_fine(line):
    assert private_in(line) == []
