"""The front PowerPoint deck, used on one thread from start to finish. Nothing is saved."""
from __future__ import annotations

from dataclasses import dataclass

from .front_text import FrontText
from .pc import ActionError

FRONT = "Bring the PowerPoint presentation to the front first."
RUNNING, BLACK, WHITE, DONE = 1, 3, 4, 5  # PpSlideShowState


@dataclass(frozen=True)
class Slide:
    number: int
    title: str
    body: str
    last: str


def _read(slide):
    title = slide.Shapes.Title if slide.Shapes.HasTitle else None
    words = []
    for shape in slide.Shapes:
        if title is not None and shape.Id == title.Id:
            continue
        if shape.Type == 14 and shape.PlaceholderFormat.Type in (13, 15, 16):  # slide number, footer and date
            continue
        if shape.HasTextFrame and shape.TextFrame.HasText and shape.Visible:
            words.extend(t.strip() for t in shape.TextFrame.TextRange.Text.splitlines() if t.strip())
    heading = title.TextFrame.TextRange.Text.strip() if title is not None else ""
    return Slide(slide.SlideIndex, heading or (words[0] if words else ""), " ".join(words), words[-1] if words else "")


def activity():
    import win32api

    # No key names. A timestamp also catches keys pressed and released between polls.
    return win32api.GetLastInputInfo()


class PowerPoint:
    def __init__(self):
        import win32gui

        self.window = win32gui.GetForegroundWindow()
        if not self.window or win32gui.GetClassName(self.window) != "PPTFrameClass":
            raise ActionError(FRONT)
        self.app = FrontText._office("PowerPoint.Application")
        self._check()
        self.deck = self.app.ActivePresentation
        self.slides = [_read(s) for s in self.deck.Slides if not s.SlideShowTransition.Hidden]
        self.strip = self.shown = None

    def _check(self):
        import win32gui

        if self.window != self.app.HWND or self.app.SlideShowWindows.Count or win32gui.GetForegroundWindow() != self.window:
            raise ActionError(FRONT)

    def begin(self, start=None):
        self._check()  # they may have changed windows while private things were being put away
        if not self.slides or self.app.ActivePresentation.FullName != self.deck.FullName:
            raise ActionError(FRONT)
        n = self.app.ActiveWindow.View.Slide.SlideIndex if start == "current" else self.slides[0].number
        if start and not any(s.number == n for s in self.slides):
            raise ActionError("Choose a visible slide first.")
        self.show = self.deck.SlideShowSettings.Run()
        self.hwnd = self.show.HWND
        self.view = self.show.View
        if start:
            self.go(n)

    def where(self):
        import win32gui

        if not win32gui.IsWindow(self.hwnd):
            return None
        try:
            if not self.app.SlideShowWindows.Count:
                return None
            state = self.view.State
            # "End of slide show, click to exit" can still be on the projector.
            return (self.view.Slide.SlideIndex, state) if state != DONE else (0, DONE)
        except Exception:
            # During a transition PowerPoint may reject COM calls. Keep the room covered.
            return 0, None

    def go(self, n):
        self.view.State = RUNNING
        self.view.GotoSlide(n)

    def black(self, black):
        self.view.State = BLACK if black else RUNNING

    def white(self, white):
        self.view.State = WHITE if white else RUNNING

    def step(self):
        self.view.State = RUNNING
        self.view.Next()

    def end(self):
        self.view.Exit()

    def draw(self, time_left, title, asked):
        import win32api
        from ..hud.float_pictures import card
        from ..hud.float_windows import Screen

        audience = win32api.GetMonitorInfo(win32api.MonitorFromWindow(self.hwnd, 2))
        screens = [win32api.GetMonitorInfo(m) for m, _, _ in win32api.EnumDisplayMonitors()]
        other = next((m for m in screens if m["Device"] != audience["Device"]), None)
        if not other and not asked:
            if self.strip:
                self.strip.hide()
                self.shown = None
            return
        # With just one screen only a deliberately requested clock can appear over the slides.
        area = (other or audience)["Work"]
        clock = time_left + " left"
        if other and asked and getattr(self, "elapsed", ""):
            clock = f"{self.elapsed} elapsed    {clock}"
        lines = clock, ("Next   " + title if title else "Last slide") if other else ""
        if self.strip is None:
            self.screen = Screen(own_process=False)
            self.strip = self.screen.pane()
        self.screen.pump(0)
        if self.shown != (area, lines):
            picture = card(*lines, self.screen.scale)
            self.strip.show(picture, area[2] - picture.shape[1] - 18, area[1] + 18, 1.0)
            self.shown = area, lines

    def close(self):
        if self.strip:
            self.strip.close()
