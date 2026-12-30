"""Fix only a verified selection or the final mistyped run at the caret."""
from __future__ import annotations

import re
import time
from dataclasses import replace

from .request_words import after_preface
from .actions.pc import ActionError
from .conversation import unkept
from .keyboard_field import CHANGED, UNAVAILABLE, focused
from .keyboard_layout import LAYOUTS, MAC, MAC_PC, WINDOWS, read
from .mac import IS_MAC
from .selection import MAX_CHANGE, UNDO_SECONDS

_REQUEST = re.compile(r"fix the keyboard|(?:fix|correct) (?:the |my )?keyboard layout|"
                      r"i (?:just )?typed (?:that|this|it) (?:in|with|on) the wrong (?:language|keyboard|layout|keyboard layout)")
_AT_PC = "Ask me at this computer with the text box in front."
_FAILED = "I couldn't verify the paste. Check the text in that window."


def asked(text):
    from .actions.runner import plain

    return bool(_REQUEST.fullmatch(plain(after_preface(text)).lower()))


def last(before, layout):
    """Without a selection there's no typing history. Walk back only over
    consecutive mistakes, never over a good word, line or sentence boundary."""
    line = before.rsplit("\n", 1)[-1]
    words = list(re.finditer(r"\S+", line))
    if not words:
        return ""
    start = words[-1].start()
    if read(words[-1][0], layout).changed:
        for word in reversed(words[:-1]):
            if word[0].endswith((".", "!", "?", "؟")) or not read(word[0], layout).changed:
                break
            start = word.start()
    return line[start:]


def _done(text):
    return "Done." + (" " + unkept(text.strip()) if len(text) <= 60 else "")


class Keyboard:
    asked = staticmethod(asked)

    def __init__(self, brain, desk, layout="auto"):
        self.brain, self.desk = brain, desk
        self.offered = False
        self.layouts = (MAC, MAC_PC) if IS_MAC and layout == "auto" else (LAYOUTS.get(layout, WINDOWS),)

    def _here(self):
        return self.brain.at_unlocked_computer()

    def mistyped(self, text):
        """Only for a complete, clearly mistyped request in Jarvis's own
        box. Never reinterpret dictation or the answer to another question."""
        if self.offered or not 5 <= len(text) <= 120 or self.brain._mid_something() or self.brain.actions.awaiting():
            return ""
        for layout in self.layouts:
            result = read(text, layout)
            if result.changed and not result.ask and result.changed == len(text.split()) and all(read(word, layout).changed for word in text.split()):
                return result.text
        return ""

    def offer(self, reading):
        if not self._here() or self.brain.actions.awaiting() or self.brain._mid_something():
            return ""
        self.offered = True
        # A yes reads the letters back. Even a recovered command is only text.
        return self._ask("That looks like the wrong keyboard. Shall I read it back?",
                         lambda: unkept(reading) if self._here() else _AT_PC)

    def _ask(self, question, run):
        runner = self.brain.actions
        said = runner._ask(question, run, themselves=True)
        runner.bind_message()  # only a new reply here may reveal or change the text
        return said

    def _reading(self, box):
        def option(layout):
            old = box.selected or last(box.before, layout)
            return old, read(old, layout)

        return max(map(option, self.layouts), key=lambda pair: (pair[1].changed, not pair[1].ask))

    def fix(self, agreed=None):
        if not self._here():
            return _AT_PC
        with self.desk.busy:
            try:
                box = focused(self.desk)
                if agreed is not None and box.stamp != agreed:
                    return CHANGED
                old, reading = self._reading(box)
                if not old.strip() or len(old) > MAX_CHANGE:
                    return "Select the part you want me to fix."
                if reading.text == old:
                    return "I've left it as it was."
                if reading.ask and agreed is None:
                    # The pending question, its trace and the planner see no field text.
                    # A yes looks again, including at both ends of the selection.
                    stamp = box.stamp
                    question = self._ask("Shall I use the second reading?", lambda: self.fix(stamp))
                    return f"{unkept(f'“{old}” or “{reading.text}”')} {question}"
                return self._put(box, old, reading.text)
            except Exception:  # a closed control, denied access, etc. Never log an app's exception text.
                return UNAVAILABLE

    def _put(self, box, old, new):
        desk = self.desk
        now = focused(desk)
        if desk.closed_to_me():
            return UNAVAILABLE
        if now != box or not self._here():
            return CHANGED
        if not box.selected:
            now.select_back(old)
            box = replace(box, before=box.before[:-len(old)], selected=old)
            if focused(desk) != box:
                return CHANGED

        def check():
            if desk.copied() != new or not self._here() or focused(desk) != box:
                raise ActionError(CHANGED)

        try:
            desk.paste(new, check=check)
            after = focused(desk)
        except Exception:
            return _FAILED
        if not after.same_box(box) or after.value != box.before + new + box.after:
            return _FAILED
        self.brain.deeds.did("fixed text typed on the wrong keyboard",
                             {"do": "wrong_keyboard", "stamp": after.stamp, "was": hash(box.value), "until": time.monotonic() + UNDO_SECONDS},
                             kept=False, tag="wrong_keyboard")
        return _done(new)

    def undo(self, how):
        if not self._here() or time.monotonic() > how["until"]:
            raise ActionError("Use Undo in the app where you typed it.")
        with self.desk.busy:
            try:
                now = focused(self.desk)
                if now.stamp != how["stamp"]:
                    raise ActionError(CHANGED)
                how["until"] = 0  # never press Undo twice, even if the app is slow to report the result
                self.desk.undo()
                time.sleep(0.1)
                back = focused(self.desk)
                if back.same_box(now) and hash(back.value) == how["was"]:
                    return "Done."
            except Exception:
                pass
        raise ActionError("I couldn't verify that change. Check the text in the app.")


def make_keyboard(brain):
    options = brain.cfg.raw.get("wrong_keyboard") or {}
    if brain.selection and options.get("enabled", True):
        return Keyboard(brain, brain.selection.desk, options.get("layout", "auto"))
