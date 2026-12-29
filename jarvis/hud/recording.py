"""The small stop button on the monitor being recorded. It must be up before there's a single frame."""
from __future__ import annotations

from ..actions.pc import ActionError


def picture(label: str, voice: bool, scale: float, *, system: bool = False):
    from PIL import Image, ImageDraw
    from .float_pictures import _finished, font

    def px(n):
        return round(n * scale * 2)

    image = Image.new("RGBA", (px(246), px(42)))
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle((1, 1, px(246) - 2, px(42) - 2), px(21), fill="#360f1b", outline="#ff8183", width=px(1))
    draw.ellipse((px(14), px(16), px(24), px(26)), fill="#ff6167")
    draw.text((px(32), px(21)), label, fill="white", font=font(px(12 if len(label) > 11 else 15), 650), anchor="lm")
    sound = ("BOTH" if voice else "MAC") if system else ("MIC ON" if voice else "SILENT")
    draw.text((px(144), px(21)), sound, fill="#ffc6c7", font=font(px(11), 600), anchor="mm")
    draw.rounded_rectangle((px(174), px(6), px(239), px(36)), px(15), fill="#ff8183")
    draw.rectangle((px(185), px(17), px(193), px(25)), fill="#360f1b")
    draw.text((px(199), px(21)), "Stop", fill="#360f1b", font=font(px(14), 650), anchor="lm")
    return _finished(image.resize((px(246) // 2, px(42) // 2), Image.Resampling.LANCZOS))


class Sign:
    def __init__(self, stop):
        from .float_windows import Screen

        self.screen = Screen(own_process=False)
        self.pane = self.screen.pane(click=lambda x, y: stop(), require_exclusion=False)  # visible even if it must be in the movie
        self.last = None

    def show(self, state, area):
        from .float_windows import user

        if self.last != (state, area):
            left, top, right, bottom = area
            scale = max(1.0, (bottom - top) / 1040)
            image = picture(state["label"], state["voice"], scale)
            if not self.pane.show(image, right - image.shape[1] - 16, top + 16, 1.0):
                raise ActionError("I couldn't show the recording sign.")
            self.last = state, area
        if not user.IsWindowVisible(self.pane.hwnd):
            raise ActionError("I lost the recording sign, so I stopped.")

    def wait(self, seconds):
        self.screen.pump(seconds)

    def close(self):
        self.pane.close()
