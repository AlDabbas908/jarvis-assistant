"""Made-up desktop pixels, input and clipboard. No real screens, accounts, sound or controls."""
import ctypes
import sys
from types import SimpleNamespace

import pytest

import live_tasks
import together
from test_guide import everything  # noqa: F401  (fixture)
from jarvis import main
from jarvis.actions.pc import ActionError
from jarvis.conversation import hidden, shown
from jarvis.hud import EventBus
from jarvis.mac import native
from jarvis.mac.screen import MacEyes
from jarvis.screen_help import Eyes
from jarvis.selection import Selection
from jarvis.what_colour import name


@pytest.mark.parametrize("rgb,expected", [
    ((15, 76, 92), "dark teal"), ((0, 128, 128), "teal"), ((0, 0, 0), "black"), ((255, 255, 255), "white"),
    ((128, 125, 130), "grey"), ((255, 0, 0), "red"), ((0, 255, 0), "green"), ((0, 0, 255), "blue"),
    ((255, 255, 0), "yellow"), ((255, 165, 0), "orange"), ((255, 192, 203), "pink"), ((0, 255, 255), "cyan"),
])
def test_plain_names(rgb, expected):
    assert name(rgb) == expected


@pytest.fixture
def picker(tmp_path, monkeypatch):
    b, _ = together.everything(tmp_path, monkeypatch)
    copied, looked = [], []

    def copy(code, passing=False):
        assert passing
        copied.append(code)

    b.selection = Selection(SimpleNamespace(put_on_clipboard=copy))
    b.screen_help.eyes.colour_at_pointer = lambda pc: looked.append(pc) or (15, 76, 92)
    b.screen_help.eyes.look = b.screen_help.eyes.photo = lambda *a: pytest.fail("no screenshot")
    b.services.ask = lambda *a, **kw: pytest.fail("no model")
    yield b, copied, looked
    b.what_colour.forget()


def test_voice_patch_clipboard_and_follow_ups_are_private(picker, capsys):
    b, copied, looked = picker
    bus, speaker = EventBus(), live_tasks.Speaker()
    entries = []
    for words, spoken, code in (("What colour is this?", "dark teal", "#0F4C5C"),
                                ("In RGB", "15, 76, 92", "#0F4C5C"),
                                ("A bit lighter", "copied", "#2D6371"),
                                ("And in R G B?", "45, 99, 113", "#2D6371")):
        speaker.said.clear()
        entry = main.respond(b, speaker, words, bus)
        entries.append(entry)
        assert entry["local"] == "what_colour" and entry["model"] == "instant"
        assert spoken in " ".join(speaker.said) and all(isinstance(s, main.PrivateLine) for s in speaker.said)
        assert copied[-1] == code and looked == [b.actions.pc]
        card = b.stage.card
        assert card["private"] and card["kind"] == "what_colour" and code in card["text"]
        assert b.phone._to_show(card, fresh=True) is None
        kept = str((entries, bus.log, b.history, b.history.last(), b.stage.about(), b._plan_prompt("open an app"), capsys.readouterr()))
        for private in ("dark teal", "#0F4C5C", "#2D6371", "15, 76, 92", "45, 99, 113"):
            assert private not in kept
    assert copied == ["#0F4C5C", "#2D6371"]
    assert len([c for c in b.stage.cards if c.get("key") == "what_colour"]) == 1
    assert b.known.delete("what_colour")["ok"]
    assert not b.what_colour.recent and not b.stage.card and copied[-1] == "#2D6371"


@pytest.mark.parametrize("only", ["claude", "chatgpt"])
def test_no_service_needed(tmp_path, monkeypatch, only):
    b, _ = together.everything(tmp_path, monkeypatch, only=only)
    desk = b.copied.desk  # highlighted text is switched off
    b.copied.look()
    before = list(b.copied.items)
    b.services.ask = lambda *a, **kw: pytest.fail("no model")
    try:
        for words in ("What color is this?", "What colour is under my cursor?", "What colour am I pointing at?",
                      "Copy the color under my mouse", "Can you tell me what colour this is?"):
            reply = together.owner(b, words)
            assert reply.startswith("what_colour:") and "I copied" in reply
            assert desk.clip == ("text", "#0F4C5C") and desk.passing
            b.copied.look()
            b.copied.look()
            assert list(b.copied.items) == before
    finally:
        b.what_colour.forget()


def test_guide_examples_really_copy_without_touching_selected_text(everything):
    b = everything
    desk = b.selection.desk
    try:
        feature = next(f for f in b.guide.features() if f.key == "what_colour")
        for words in feature.say:
            desk.clip = ""
            assert "I copied" in b.instant(words).spoken
            assert desk.clip == "#0F4C5C" and desk.passing and not desk.looked and not desk.pasted
        b.cfg.raw["what_colour"]["enabled"] = False
        assert feature not in b.guide.features()
    finally:
        b.what_colour.forget()


def test_a_pick_does_not_answer_a_waiting_send(picker):
    b, copied, _ = picker
    question = b.actions._ask("Send the message to Nila?", lambda: pytest.fail("never send"), sending=True)
    b.history.append(("Message Nila", question))
    assert "I copied" in b.instant("What colour is this?").spoken
    assert b.actions.pending.parked and not b.settles("yes")
    assert "RGB" in b.instant("In RGB").spoken and copied == ["#0F4C5C"]
    assert b.actions.pending.parked and not b.settles("yes")


def test_lock_during_a_pick_leaves_clipboard_and_display_alone(picker):
    b, copied, _ = picker

    def lock(pc):
        b.actions._locked = lambda: True
        return 15, 76, 92

    b.screen_help.eyes.colour_at_pointer = lock
    reply = b.instant("What colour is this?")
    assert "unlocked" in reply.text and not reply.card
    assert not copied and b.what_colour.recent is None


def test_private_through_delivery_and_no_card_on_the_lock_screen(picker):
    import time
    from test_lock import locked, shown as on_lock
    from jarvis.interpreter import Bus, Speaker

    b, _, _ = picker
    bus, speaker = EventBus(), live_tasks.Speaker()
    reply = b.instant("What colour is this?")
    main._deliver(reply, "instant", time.time(), Speaker(speaker, object()), Bus(bus, object(), ""))
    assert "dark teal" in " ".join(speaker.said) and "teal" not in str(bus.log)
    hud = locked("everything")
    hud.stage.answered("", reply)
    assert "#0F4C5C" not in on_lock(hud)
    speaker.said.clear()
    speaker.far = True
    main._deliver(reply, "instant", time.time(), speaker, bus)
    assert "in private" in " ".join(speaker.said) and "teal" not in str(speaker.said)


def test_only_immediately_after_a_colour(picker):
    b, copied, looked = picker
    assert b.what_colour.handle("in RGB") is None
    b.instant("What colour is this?")
    b.instant("What time is it?")
    assert not b.what_colour.recent
    for words in ("A bit lighter", "What colour is grass?", "What colour is my mouse?", "Make my lights a bit lighter",
                  "What colour is this dress?", "What colour is your display?", "What's RGB?", "Don't copy this colour",
                  "Save this colour", "Change your colour", "Send Mum this colour", "What colour is this and send it"):
        assert b.what_colour.handle(words) is None
    assert looked == [b.actions.pc] and copied == ["#0F4C5C"]


def test_timer_removes_only_this_colour(picker):
    b, copied, _ = picker
    reply = b.instant("What colour is this?")
    b.stage.answered("", reply)
    first = b.what_colour.timer
    assert first.interval == 60
    b.stage.answered("", b.instant("Make it a little lighter"))
    first.function(*first.args)
    assert b.what_colour.recent == (45, 99, 113)
    b.stage.put_up("Something else", "A later card")
    timer = b.what_colour.timer
    timer.function(*timer.args)
    assert not b.what_colour.recent and b.what_colour.handle("in RGB") is None
    assert b.stage.card["title"] == "Something else" and len(b.stage.cards) == 1
    assert copied[-1] == "#2D6371"


@pytest.mark.parametrize("source", ["iPhone", "computer", "whatsapp", "locked", "schedule", "overheard", "model", "sharing", "off", "no_screen"])
def test_no_pixel_or_follow_up_away_or_disabled(picker, source):
    b, copied, looked = picker
    b.instant("What colour is this?")
    if source == "iPhone":
        b.away_speaker = SimpleNamespace(computer=False, page=True)
    elif source == "locked":
        b.actions._locked = lambda: True
    elif source == "model":
        b.always_allow.standing_in = "a paraphrase"
    elif source == "sharing":
        b.screen_share.on = True
    elif source == "off":
        b.cfg.raw["what_colour"]["enabled"] = False
    elif source == "no_screen":
        b.screen_help = None
    elif source == "overheard":
        b.perhaps_not_me = True
    else:
        b.actions.last_moment.source = source
    for words in ("In RGB", "What colour is this?"):
        reply = b.instant(words)
        assert reply and reply.details["local"] == "what_colour" and not reply.card
        assert "15, 76, 92" not in reply.text and not b.what_colour.recent
    assert looked == [b.actions.pc] and copied == ["#0F4C5C"]


def test_clipboard_failure_and_no_stale_sample(picker):
    b, copied, looked = picker

    def busy(*args, **kwargs):
        raise OSError("private error")

    b.selection.desk.put_on_clipboard = busy
    reply = b.instant("What colour is this?")
    assert "couldn't copy" in reply.spoken and "dark teal" in reply.spoken and "#0F4C5C" in shown(reply.text)
    assert "teal" not in hidden(reply.text) and "private" not in reply.text
    assert "Copy it from the card" in reply.spoken
    assert b.went_wrong.last == ("other", "", "")
    b.screen_help.eyes.colour_at_pointer = busy
    reply = b.instant("What colour is this?")
    assert "couldn't see" in reply.text and not reply.card and not b.what_colour.recent
    assert looked == [b.actions.pc] and not copied


def test_white_stays_white(picker):
    b, copied, _ = picker
    b.screen_help.eyes.colour_at_pointer = lambda pc: (255, 255, 255)
    assert "white" in b.instant("What colour is this?").spoken
    assert "already white" in b.instant("A bit lighter").spoken
    assert copied == ["#FFFFFF"]


class Windows:
    """The second display has a different scale. In the previous context the cursor is virtualised."""
    def __init__(self, scale, origin):
        self.calls, self.context = [], 31
        self.physical = tuple(start + int(100 * scale) for start in origin)
        self.colour = 0x5C4C0F

    def install(self, monkeypatch):
        def change(context):
            old, self.context = self.context, context.value
            return old

        monkeypatch.setattr(ctypes, "WinDLL", lambda name: SimpleNamespace(SetThreadDpiAwarenessContext=change), raising=False)
        monkeypatch.setitem(sys.modules, "win32gui", self)

    def GetCursorPos(self):
        return self.physical if self.context == ctypes.c_void_p(-4).value else (100, 100)

    def GetDC(self, window):
        assert window == 0
        return 123

    def GetPixel(self, dc, x, y):
        self.calls.append((dc, x, y, self.context))
        return self.colour

    def ReleaseDC(self, window, dc):
        self.calls.append(("release", window, dc))


@pytest.mark.parametrize("origin", [(0, 0), (-2560, 0), (0, -1440)])
@pytest.mark.parametrize("scale", [1.25, 1.5, 2])
def test_windows_one_physical_pixel_and_restore_thread(monkeypatch, origin, scale):
    desktop = Windows(scale, origin)
    desktop.install(monkeypatch)
    assert Eyes.colour_at_pointer(SimpleNamespace(_need_windows=lambda: None)) == (15, 76, 92)
    assert desktop.calls == [(123, *desktop.physical, ctypes.c_void_p(-4).value), ("release", 0, 123)]
    assert desktop.context == 31


@pytest.mark.parametrize("failure", [-1, 0xFFFFFFFF])
def test_unreadable_is_not_white(monkeypatch, failure):
    desktop = Windows(1.5, (0, 0))
    desktop.install(monkeypatch)
    desktop.colour = failure
    with pytest.raises(ActionError):
        Eyes.colour_at_pointer(SimpleNamespace(_need_windows=lambda: None))
    assert desktop.calls[-1] == ("release", 0, 123) and desktop.context == 31


def test_no_pixel_when_dpi_awareness_failed(monkeypatch):
    desktop = Windows(1.5, (-2560, 0))
    desktop.install(monkeypatch)
    desktop.context = None
    with pytest.raises(ActionError, match="scaling"):
        Eyes.colour_at_pointer(SimpleNamespace(_need_windows=lambda: None))
    assert not desktop.calls


class Quartz:
    kCGWindowListOptionOnScreenOnly, kCGNullWindowID, kCGWindowImageBestResolution = 1, 0, 8
    kCGColorSpaceSRGB, kCGImageAlphaPremultipliedLast, kCGBitmapByteOrder32Big = "sRGB", 1, 0x4000

    def __init__(self, point, scale):
        self.point, self.scale = SimpleNamespace(x=point[0], y=point[1]), scale
        self.grabs = []

    def CGEventCreate(self, source):
        return self.point

    def CGEventGetLocation(self, event):
        return event

    def CGRectMake(self, *args):
        return args

    def CGWindowListCreateImage(self, rect, options, window, resolution):
        self.grabs.append((rect, options, window, resolution))
        return self.scale

    def CGImageGetWidth(self, image):
        return image

    CGImageGetHeight = CGImageGetWidth

    def CGImageCreateWithImageInRect(self, image, rect):
        self.crop = rect
        return bytes((15, 76, 92, 255))

    def CGColorSpaceCreateWithName(self, name):
        return name

    def CGBitmapContextCreate(self, data, w, h, bits, stride, space, layout):
        assert (w, h, bits, stride, space, layout) == (1, 1, 8, 4, "sRGB", 0x4001)
        return data

    def CGContextDrawImage(self, data, rect, image):
        data[:] = image


@pytest.mark.parametrize("point,scale,origin,pixel", [
    ((100, 200), 1, (100, 200), (0, 0)),
    ((-0.5, 75), 2, (-1, 75), (1, 0)),
    ((80.25, -100.25), 2, (80, -101), (0, 1)),
])
def test_mac_one_global_point_at_this_displays_resolution(monkeypatch, point, scale, origin, pixel):
    q = Quartz(point, scale)
    monkeypatch.setattr(native, "may_see", lambda: True)
    monkeypatch.setattr(native, "quartz", lambda: q)
    assert MacEyes.colour_at_pointer(None) == (15, 76, 92)
    assert q.grabs == [((*origin, 1, 1), 1, 0, 8)]
    assert q.crop == (*pixel, 1, 1)


def test_mac_permission_before_even_the_pointer(monkeypatch):
    monkeypatch.setattr(native, "may_see", lambda: False)
    monkeypatch.setattr(native, "quartz", lambda: pytest.fail("no screen access"))
    with pytest.raises(ActionError, match="System Settings.*Screen Recording.*Terminal.*restart"):
        MacEyes.colour_at_pointer(None)


def test_mac_refusal_then_allowed_and_revoked(picker, monkeypatch):
    b, copied, _ = picker
    b.screen_help.eyes = MacEyes()
    q = Quartz((-0.5, 30), 2)
    permission = iter([False, True, False])
    monkeypatch.setattr(native, "quartz", lambda: q)
    q.CGPreflightScreenCaptureAccess = lambda: next(permission)
    assert "Screen Recording" in b.instant("What colour is this?").spoken
    assert not q.grabs and not copied
    assert "dark teal" in b.instant("What colour is this?").spoken
    assert "Screen Recording" in b.instant("What colour is this?").spoken
    assert len(q.grabs) == 1 and copied == ["#0F4C5C"] and b.what_colour.recent is None
