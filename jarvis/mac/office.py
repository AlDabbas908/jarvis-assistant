"""What Word, Excel, PowerPoint and Pages have open on a Mac, and whether it is saved. Asks only the ones already running."""
from __future__ import annotations

from ..actions.pc import ActionError
from ..saved import Office, Open
from . import native, osa

APPS = {"Word": ("Microsoft Word", "documents", "active document"), "Excel": ("Microsoft Excel", "workbooks", "active workbook"),
        "PowerPoint": ("Microsoft PowerPoint", "presentations", "active presentation")}


def disk_path(full: str) -> str:
    """A path as the rest of Jarvis writes it. Some Office apps still say "Macintosh HD:Users:me:essay.docx"."""
    if ":" in full and "/" not in full:
        return "/" + full.partition(":")[2].replace(":", "/")
    return full if "/" in full else ""  # only a name: never saved


class MacOffice(Office):
    def _running(self) -> list[str]:
        try:
            names = {name for _, name, _ in native.running_apps()}
        except ActionError:
            return []
        return [p for p, (app, _, _) in APPS.items() if app in names] + (["Pages"] if "Pages" in names else [])

    def _ask(self, program: str) -> list[Open]:
        if program == "Pages":
            rows = osa('set out to ""\nset sep to character id 9\ntell application "Pages"\nrepeat with d in documents\nset p to ""\n'
                       'try\nset p to POSIX path of (file of d as alias)\nend try\nset out to out & (name of d) & sep & p & sep & (not (modified of d)) & sep & '
                       '(id of d is id of front document) & linefeed\nend repeat\nend tell\nreturn out', timeout=self.wait)
        else:
            app, docs, front = APPS[program]
            rows = osa(f'set out to ""\nset sep to character id 9\ntell application "{app}"\nset f to ""\ntry\nset f to full name of {front}\nend try\n'
                       f"repeat with i from 1 to count of {docs}\nset d to item i of {docs}\nset out to out & (name of d) & sep & (full name of d) & sep & (saved of d) & sep & "
                       "((full name of d) is f) & linefeed\nend repeat\nend tell\nreturn out", timeout=self.wait)
        found = []
        for row in rows.splitlines():
            name, path, saved, is_front = (row.split("\t") + [""] * 4)[:4]
            if name:
                found.append(Open(program, name, disk_path(path), saved != "true", is_front == "true"))
        return found


def word_text() -> tuple[str, str, str] | None:
    """(name, path, text) of the document in front in Word."""
    try:
        out = osa('tell application "Microsoft Word"\nset d to active document\nreturn (name of d) & linefeed & (full name of d) & linefeed & '
                  "(content of text object of d)\nend tell", timeout=20)
    except ActionError:
        return None
    name, path, text = (out.split("\n", 2) + ["", ""])[:3]
    return (name, disk_path(path) or name, text) if text.strip() else None
