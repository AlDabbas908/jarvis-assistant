""" "Save the file Omar sent me on WhatsApp" and "send Omar my physics IA on WhatsApp".

Taking one out opens the chat, so when something in it is new he asks first, as he does before reading one (chats.py). It goes in Downloads and is
never opened. Sending is read back first like any message, by way of what sends clips (clips.py). whatsapp_files.py does it in WhatsApp's page.
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from . import which_file
from .actions import noted
from .actions.pc import ActionError
from .actions.runner import Action
from .downloads_fs import downloads
from .messages import _or, pick
from .whatsapp_files import TOO_BIG, is_photo


@dataclass
class _File:
    path: Path
    called: str


def act(runner, a: Action) -> tuple[str, str]:
    chats = runner.messages.chats
    who = a.to.strip() or chats._lately()
    if not who:
        raise ActionError("Whose WhatsApp chat? Tell me the name.")
    if a.text.strip().lower() == "send":
        return _send(runner, a.target.strip(), who)
    return chats._try(lambda: _find(runner, chats, who, a.target.strip()))


def _send(runner, said: str, who: str) -> tuple[str, str]:
    from .clips import _GROUP, send_clip

    if _GROUP.fullmatch(who):
        raise ActionError("I can only send it to one person at a time, not to a group. Who should get it?")
    if not said:
        raise ActionError("I didn't catch which file to send.")
    f = which_file.one(said, runner.files, runner.ias)
    if f is None:
        raise ActionError(f"I couldn't find {said} among your files, so I've sent nothing. What is the file called?")
    if os.path.getsize(f.path) > TOO_BIG:
        raise ActionError(f"{f.name} is too big for me to send on WhatsApp, at {os.path.getsize(f.path) // 1_000_000} megabytes.")
    path = Path(f.path)
    said = send_clip(runner, _File(path, f.name), who, "whatsapp", lambda: path, lambda: False)
    return "ask" if runner.awaiting() else "data", said


def _find(runner, chats, who: str, words: str) -> tuple[str, str]:
    found, _ = chats.find(who, "voice")  # which looks for the chat and opens nothing
    if not found:
        raise ActionError(f"I can't find {who} in your WhatsApp.")
    if len(found) == 1:
        return _open(runner, chats, found[0], words)
    names = [r["name"] for r in found]

    def answer(said: str):
        i = pick(said, names)
        return None if i is None else lambda: chats._try(lambda: _open(runner, chats, found[i], words))[1]
    question = f"Which {who}: {_or(names if len(names) <= 4 else [*names[:3], 'someone else'])}?"
    runner._ask(question, None, about=f"Saving a file out of a WhatsApp chat. You asked whose: {', '.join(names)}.")
    runner.pending.answer, runner.pending.needs = answer, True
    return "ask", question


def _open(runner, chats, row: dict, words: str) -> tuple[str, str]:
    if not row["unread"]:
        return "data", _save(runner, chats, row, words)
    question = f"To save that I have to open the chat, which shows {'them' if row['group'] else row['name']} you've read it. Shall I?"
    runner._ask(question, lambda: chats._try(lambda: ("data", _save(runner, chats, row, words)))[1],
                about=f"Opening the WhatsApp chat with {row['name']} to save a file from it.", allow="read")
    runner.bind_message()  # as before any other read receipt (chats.py)
    return "ask", question


def _save(runner, chats, row: dict, words: str) -> str:
    chats._on(row["name"], row["group"])
    got = chats.whatsapp.files(row, words, downloads())
    if not got:
        raise ActionError(f"I see no {'photo' if is_photo(words) else 'file'}{f' called {words}' if words and not is_photo(words) else ''} in your chat with {row['name']}, as far back as I can look.")
    saved, missed = [path for _, path in got if path], sum(path is None for _, path in got)
    if not saved:
        raise ActionError(f"I found {'it' if missed == 1 else 'them'} in your chat with {row['name']}, but WhatsApp wouldn't let me download {'it' if missed == 1 else 'them'}. You can still save {'it' if missed == 1 else 'them'} there yourself.")
    noted.saved(runner, saved)
    names = [p.name for p in saved]
    what = names[0] if len(names) == 1 else f"{len(names)} files, {', '.join(names[:-1])} and {names[-1]}," if len(names) < 5 else f"{len(names)} files"
    return f"Saved {what} to your Downloads, from your chat with {row['name']}." + (f" {missed} more wouldn't download." if missed else "")
