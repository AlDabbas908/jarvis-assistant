""" "Save the file Omar sent me on WhatsApp" and "send Omar my physics IA on WhatsApp".

Taking one out opens the chat, so when something in it is new he asks first, as he does before reading one (chats.py). It goes in Downloads and is
never opened. Sending is read back first like any message, by way of what sends clips (clips.py). whatsapp_files.py does it in WhatsApp's page.
"""
from __future__ import annotations

import os
import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path

from . import phone_files, which_file
from .actions import noted
from .actions.pc import ActionError
from .actions.runner import Action, plain
from .clips import _APP, _GROUP, _WHO, _Sender, app_named
from .conversation import hidden, unkept
from .phone_outbox import private_question
from .downloads_fs import Stamp, downloads, stamp
from .files import TYPES, WRITING, File, words_in
from .messages import _or, pick
from .whatsapp_files import TOO_BIG, is_photo

_THIS = r"this (?:photo|picture|image|pic|file|document|pdf)"
_SEND = [re.compile(rf"send {form}{_APP}", re.I) for form in (
    rf"(?P<what>{_THIS}) to (?:my )?{_WHO}", rf"(?:my )?{_WHO} (?P<what>{_THIS})")]
_OTHER = re.compile(r"\b(?:and|or|then|by|on|in|at|via|to|with|from|using|over|through|e-?mail|discord|jarvis|phone|iphone|mobile|ipad|mac|pc|computer|laptop|"
                    r"me|him|her|them|that|this|saying|message|text|what'?s ?app|tomorrow|tonight|later)\b", re.I)


def asked(text: str) -> Action | None:
    """Only a direct request for the file in front. Leave messages, clips and transfers to other devices alone."""
    if re.search(r"\bjarvis\b", text, re.I):
        from .friend_talk import _LAST

        if _LAST.search(text):  # "Omar's Jarvis": plain() would take the last word for our own name
            return None
    said = plain(text.replace("’", "'"))
    for form in _SEND:
        m = form.fullmatch(said)
        if m and not _OTHER.search(m["who"]) and (not m["app"] or app_named(m["app"]) == "whatsapp"):
            return Action("whatsapp_file", m["what"].lower(), text="send", to=m["who"])
    return None


@dataclass(frozen=True)
class _File:
    path: Path
    workspace: Path
    mark: Stamp

    @property
    def called(self) -> str:
        return File(str(self.path), self.mark.modified / 1e9, self.mark.born / 1e9).kind()

    def __fspath__(self) -> str:
        """WhatsApp may take a while to load. Check the very path given to Chrome again at the drop."""
        if _mark(self.path, self.workspace, inspect=False) != self.mark:
            raise ActionError("That file has changed or is no longer there, so I've sent nothing.")
        return str(self.path)


class _FileSender(_Sender):
    """The usual clip sender. Only the read-back needs the name, never the plan, history or record of what went."""

    def quoted(self, text: str) -> str:
        return f"{text}{unkept(' called ' + self.clip.path.name)}."

    def _ask(self, question, run, about="", **options):
        options["allow"] = ""  # even after picking a contact or linking WhatsApp, only the user's yes counts
        super()._ask(hidden(question, ""), run, about, **options)
        self.runner.pending.whole = question
        private_question(self.runner.pending, question)
        return "ask", question


def act(runner, a: Action) -> tuple[str, str]:
    chats = runner.messages.chats
    who = a.to.strip() or chats._lately()
    if not who:
        raise ActionError("Whose WhatsApp chat? Tell me the name.")
    if a.text.strip().lower() == "send":
        return _send(runner, a.target.strip(), who)
    return chats._try(lambda: _find(runner, chats, who, a.target.strip()))


def check_recipient(who: str):
    if _GROUP.fullmatch(who):
        raise ActionError("I can only send it to one person at a time, not to a group. Who should get it?")


def _send(runner, said: str, who: str) -> tuple[str, str]:
    check_recipient(who)
    if not said:
        raise ActionError("I didn't catch which file to send.")
    brain = runner.brain
    workspace = brain.cfg.path(brain.cfg.codex.get("workspace", "./workspace")) if brain else Path("workspace")
    if re.fullmatch(_THIS, said, re.I):
        if brain and (not runner._plain or not runner._alone or asked(runner.heard) != Action("whatsapp_file", said.lower(), text="send", to=who)):
            raise ActionError("Ask me directly to send the file you have selected.")
        return _this(runner, said.lower(), who, workspace)
    # The planner may have read a message or a page. Only the user can name the file.
    heard = (brain and brain.always_allow.standing_in) or runner.heard
    if heard and (asked(heard) or not set(words_in(said)) <= set(words_in(heard))):
        raise ActionError("Tell me the name of the file yourself, or select it and say “send this file”.")
    f = which_file.one(said, runner.files, runner.ias)
    if f is None:
        raise ActionError(f"I couldn't find {said} among your files, so I've sent nothing. What is the file called?")
    return _offer(runner, _file(Path(f.path), workspace), who)


def _mark(path: Path, workspace: Path, *, inspect=True) -> Stamp | None:
    if not path.is_absolute() or path.drive.startswith("\\\\") or any(unicodedata.category(c).startswith("C") for c in path.name):
        return None
    try:
        # Include the Windows change time even if an edit left the size and modification time alone.
        mark = stamp(path)
        if phone_files.allowed(path, workspace, inspect=inspect):
            return mark
    except (OSError, ValueError):
        return None


def _file(path: Path, workspace: Path) -> _File:
    mark = _mark(path, workspace)
    if not mark:
        raise ActionError("I can't send that. Choose an ordinary file outside my workspace, without sign-ins or passwords.")
    if mark.size > TOO_BIG:
        raise ActionError(f"That file is too big for me to send on WhatsApp, at {mark.size // 1_000_000} megabytes.")
    return _File(path, workspace, mark)


def _source(runner) -> str:
    """A direct request here, or the same paired page throughout, as for a file offered to the phone."""
    b = runner.brain
    if not b:
        return ""
    mark = getattr(b.away_speaker, "page_mark", "")
    if b.on_schedule or b.always_allow.standing_in or runner.last_moment.source == "computer" or b.away_speaker and not mark:
        raise ActionError("Ask me directly from this computer or your paired phone. Nothing sent.")
    return mark


def _this(runner, said: str, who: str, workspace: Path) -> tuple[str, str]:
    source = _source(runner)
    front = runner.file_jobs.in_front if runner.file_jobs else None
    kind, paths = front.look(sending=True) if front else ("", None)
    noun = said.removeprefix("this ")
    want = "picture" if is_photo(noun) else noun
    fits = [Path(p) for p in paths] if kind == "files" else []
    if want != "file":
        fits = [p for p in fits if p.suffix[1:].lower() in TYPES[want]]
    # Take every identity now, before either a file or a contact needs choosing.
    choices = [_file(p, workspace) for p in fits] if len(fits) <= 4 else []
    if len(choices) == 1:
        return _offer(runner, choices[0], who, source)
    names = [f.path.name for f in choices]
    if not names or len({n.casefold() for n in names}) != len(names):
        question = f"Which {want} should I send? Select just one in its folder and ask me again."
        runner._ask(question, None)
    else:
        question = f"Which {want} should I send, {_or([unkept(n) for n in names])}?"
        runner._ask(f"Which selected {want} should I send?", None)

        def answer(words):
            # pick knows "the second one". Match file words too, including digits and Arabic.
            wanted = set(words_in(words)) - {"the", "file"}
            by_name = [i for i, n in enumerate(names) if wanted and wanted <= set(words_in(n))]
            i = by_name[0] if len(by_name) == 1 else pick(words, [f.path.stem for f in choices])
            return None if i is None else lambda: _offer(runner, choices[i], who, source)[1]
        runner.pending.answer = answer
    runner.pending.needs = True
    return "ask", question


def _offer(runner, file: _File, who: str, source: str | None = None) -> tuple[str, str]:
    def checked():
        if source is not None and _source(runner) != source:
            raise ActionError("Ask again from the same place. Nothing sent.")
        if source is not None and file.path.suffix[1:].lower() in WRITING and runner.file_jobs.unsaved(str(file.path)):
            raise ActionError("That document has unsaved changes. Save it, then ask me again.")
        os.fspath(file)  # after the user's yes and the time to undo, before opening the chat
        return file

    sender = _FileSender(runner.messages, checked(), checked)
    return sender.act(Action("message", "whatsapp", text=file.called, to=who))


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
