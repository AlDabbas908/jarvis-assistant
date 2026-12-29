"""Apple Notes. Only argv carries data. An undo snapshot lives in memory for this run of Jarvis."""
from __future__ import annotations

import html
import json

from . import osa
from ..actions.pc import ActionError
from ..conversation import unkept

_SCRIPT = '''
use framework "Foundation"
use scripting additions

on packed(rows)
    set data_ to current application's NSJSONSerialization's dataWithJSONObject:rows options:0 |error|:(missing value)
    return (current application's NSString's alloc()'s initWithData:data_ encoding:4) as text
end packed

on same(a, b)
    set s to current application's NSString's stringWithString:a
    return (s's isEqualToString:b) as boolean
end same

on run argv
    set {job, arg} to items 1 thru 2 of argv
    try
        tell application "Notes"
            if job is "make" then
                make new note at default folder of default account with properties {body:arg}
                return "ok"
            end if
            if job is "find" or job is "title" then
                set found to {}
                repeat with n in (every note whose password protected is false)
                    if password protected of n is false then
                        set title_ to name of n
                        set hit to title_ contains arg
                        if job is "find" and not hit then set hit to (plaintext of n contains arg)
                        if hit then set end of found to {id of n, title_, name of container of n}
                    end if
                end repeat
                return my packed(found)
            end if
            set n to note id arg
            if password protected of n is not false then return "locked"
            if job is "read" then return my packed({plaintext of n})
            if (shared of n is true) or ((count of attachments of n) > 0) then return "protected"
            set oldBody to body of n
            if job is "append" then
                if not (my same(name of n, item 3 of argv)) then return "changed"
                if not (my same(name of container of n, item 4 of argv)) then return "changed"
                if not (my same(body of n, oldBody)) then return "changed"
                set newBody to oldBody & (item 5 of argv)
                if (count of characters of newBody) > 22000 then return "large"
                set body of n to newBody
                return my packed({oldBody, body of n, (modification date of n) as text})
            else if job is "undo" then
                if not (my same((modification date of n) as text, item 3 of argv)) then return "changed"
                if not (my same(body of n, item 4 of argv)) then return "changed"
                set body of n to item 5 of argv
                return "ok"
            end if
        end tell
    on error errText number errNum
        if errNum is -1743 then error "Not authorized to send Apple events to Notes." number -1743
        return "failed"
    end try
    return "failed"
end run
'''


def _notes(*args):
    # Stay below macOS's limit on arguments, also when putting a note back.
    if any("\0" in s for s in args) or sum(len(s.encode()) for s in args) > 190_000:
        raise ActionError("That note is too large or contains text I can't safely pass to Notes.")
    result = osa(_SCRIPT, *args, own_handler=True, timeout=25)
    if result == "ok":
        return
    if result == "locked":
        raise ActionError("I leave locked notes alone.")
    if result == "changed":
        raise ActionError("That note has changed, so I've left it alone.")
    if result == "large":
        raise ActionError("That note is too large to undo the change safely, so I've left it alone.")
    if result == "protected":
        raise ActionError("I leave shared notes and notes with attachments as they are.")
    try:
        data = json.loads(result)
        if isinstance(data, list):
            return data
        raise ValueError
    except ValueError:
        raise ActionError("I couldn't do that in Apple Notes. Check that Terminal can control Notes under Automation.") from None


def _text(text):
    return "<div>" + html.escape(text).replace("\r\n", "\n").replace("\r", "\n").replace("\n", "<br>") + "</div>"


def make(text):
    _notes("make", _text(text))
    return "I made a new note in Apple Notes."


def find(query, choose, ask, deeds, addition=""):
    matches = _notes("title" if addition else "find", query)
    if not matches:
        return "I found no unlocked note like that in Apple Notes."
    exact = [row for row in matches if row[1].casefold() == query.casefold()]

    def selected(row):
        identifier, title, folder = row
        if not addition:
            content, = _notes("read", identifier)
            return "In Apple Notes, " + unkept(content[:4000]) + ("… Open Notes for the rest." if len(content) > 4000 else "")

        def append():
            was, now, changed = _notes("append", identifier, title, folder, _text(addition))
            deeds.did("added text to an Apple note", {"do": "apple_note", "id": identifier, "was": was, "now": now, "changed": changed}, kept=False)
            return "I added it at the end of the note."

        if len(title) + len(folder) > 1000:
            return "The note's name is too long to read back safely."
        return ask(f"Add the highlighted text at the end of “{unkept(title)}” in {unkept(folder)} in Apple Notes?", append)

    return choose(exact or matches, lambda row: f"{row[1]} in {row[2]}", selected)


def undo(how):
    _notes("undo", how["id"], how["changed"], how["now"], how["was"])
    return "I took back the text I added in Apple Notes."
