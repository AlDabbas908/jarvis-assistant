"""An ordinary editable field with a clipboard, focus changes and a one-paste undo."""
import threading

from jarvis.keyboard_field import Field


class Desk:
    def __init__(self, selected="اثممخ", before="", after=""):
        self.busy = threading.RLock()
        self.window, self.program, self.title = 7, "notepad.exe", "My draft"
        self.key = 4
        self.parts = before, selected, after
        self.clip = {"picture": b"old picture", "text": "my clipboard"}
        self.pastes, self.selections, self.undos = [], [], 0
        self.during = lambda: None
        self.accept, self.secret = True, False

    def front(self):
        return self.window, self.title, self.program

    def keyboard_field(self, front):
        if not self.secret:
            return Field(front, self.key, *self.parts, self.select)

    def select(self, text):
        self.selections.append(text)
        before, selected, after = self.parts
        assert not selected and before.endswith(text)
        self.parts = before[:-len(text)], text, after

    def closed_to_me(self):
        return ""

    def copied(self):
        return self.clip["text"]

    def paste(self, text, *, check):
        saved, self.clip = self.clip, {"text": text}
        try:
            self.during()
            check()
            self.pastes.append(text)
            if self.accept:
                self.was = self.parts
                left, old, right = self.parts
                assert old
                self.parts = left + text, "", right
        finally:
            self.clip = saved

    def undo(self):
        self.undos += 1
        self.parts = self.was
