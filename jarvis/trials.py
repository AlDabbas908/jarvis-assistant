"""What he really does by himself when he tries himself out (self_test.py): the apps he reads, the sites he looks things up on, the screen, his voice
and ears, and the files he makes. rehearsal.py asks a copy of him everything else.

The rule for a try, which tests/test_self_test.py looks after:

- It sends nothing to anybody, plays no sound, touches neither mouse, keyboard nor clipboard, opens no chat, email or page of the user's, and changes nothing of
  theirs. What it makes goes in a folder of its own (Bench.folder), which is thrown away.
- What it read of theirs is counted and let go of. Neither the outcome nor an error may have a word of it.
- What it asks the internet is the same for everybody (a picture of Petra, the words of one old song), apart from the weather where they are.

It ends well, or raises NotHere, Unsure or Broken. Any other error is one in his own code.
"""
from __future__ import annotations

import json
import re
import time
from contextlib import nullcontext
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

from .mac import IS_MAC

SAID = "The train leaves at a quarter past nine."


class NotHere(Exception):
    """There is nothing to try on this computer, or it isn't set up. The text says which."""


class Unsure(Exception):
    """It couldn't be told tonight, which says nothing about whether it works."""


class Broken(Exception):
    """It doesn't work. The text goes on from its name: "finds nothing"."""


@dataclass(frozen=True)
class Trial:
    key: str
    name: str                  # as it is said: "the weather"
    covers: tuple[str, ...]    # the features in guide.py that stand on it
    run: object                # run(bench)
    online: bool = False
    seconds: float = 60


@dataclass
class Bench:
    """What a try has to work with."""
    brain: object
    folder: Path               # its own, empty, and gone afterwards
    speaker: object = None     # for his voice, which is only worked out here and never played
    hear: object = None        # the Transcriber
    wake: object = None        # a WakeWord nobody else listens with
    flags: tuple = ()          # for Chrome


def _has(value, why: str):
    if not value:
        raise NotHere(why)
    return value


def _windows_or_mac():
    import sys

    if not (IS_MAC or sys.platform == "win32"):
        raise NotHere("this is neither Windows nor a Mac")


# ---------- looking things up ----------
def _weather(t: Bench):
    from .weather import fetch, locate

    w = _has(t.brain.weather, "the weather is off")
    got = fetch(w.home() or locate(w.city), w.units)  # not what he still has from before
    if not got.get("days"):
        raise Broken("has no days in it")


def _videos(t: Bench):
    """The first video ever put on YouTube, which has captions. If they no longer come up, YouTube's page has changed (video_words.py)."""
    from .page_look import Trouble

    asks = getattr(t.brain, "ask_video", None)
    if asks is None or not asks.words.looker.chrome:
        raise NotHere("no browser to read them with")
    try:
        v = asks.words.read("https://www.youtube.com/watch?v=jNQXAC9IVRw")
    except Trouble as e:
        if e.why in ("unread", "none"):
            raise Broken("a video's captions didn't come up") from None
        raise Unsure("YouTube didn't let me look") from None
    if not v.lines:
        raise Broken("a video's captions came up empty")


def _pictures(t: Bench):
    from . import pictures

    try:
        found = pictures.from_wikipedia(pictures.fetch, "Petra")
    except pictures.Trouble as e:
        if str(e) == "gone":
            raise Broken("asks for something Wikipedia no longer has") from None
        raise Unsure("Wikipedia didn't answer") from None
    if not found:
        raise Broken("finds none")


def _lyrics(t: Bench):
    from .lyrics import find
    from .song_panel import Song

    got = find(Song("Bohemian Rhapsody", "Queen", duration=354.0))
    if got.state == "offline":
        raise Unsure("the site with the words didn't answer")
    if got.state != "timed":
        raise Broken("no longer finds the words of a song it knows")


def _news(t: Bench):
    from .news import gather

    got, failed = gather(["world", "technology"])
    if not got:
        raise Unsure("no paper answered") if failed else Broken("has no stories")


def _scores(t: Bench):
    from datetime import date

    from .scoreboard import _fetch, read

    read(_fetch(date.today()), date.today())


def _heavens(t: Bench):
    from .heavens import STATIONS, Track

    sky = _has(getattr(t.brain, "heavens", None), "the night sky is off")
    if Track(sky.get(STATIONS)).times[-1] < time.time():  # not the one he still has from before
        raise Broken("only has old days in it")


def _planes(t: Bench):
    from .planes import SOURCES, read

    sky = _has(getattr(t.brain, "planes", None), "the planes are off")
    for _, url in SOURCES:
        try:
            if read(sky.get(url.format(lat=51.5, lon=0.0, miles=80)), time.time()):
                return
        except (OSError, ValueError):
            continue
    raise Unsure("no plane tracker answered")


# ---------- this computer ----------
def _apps(t: Bench):
    _windows_or_mac()
    pc = t.brain.actions.pc
    if not IS_MAC and not pc.apps():
        raise Broken("comes back empty")
    if not pc.windows():
        raise Unsure("no window was open")


def _volume(t: Bench):
    _windows_or_mac()
    if t.brain.actions.pc.volume_now() is None:
        raise Broken("can't be read")


def _outputs(t: Bench):
    sound = _has(getattr(t.brain.actions, "sound", None), "moving the sound isn't set up")
    if not sound.windows.outputs():
        raise Broken("lists no speaker or headset")


def _playing(t: Bench):
    from .nowplaying import now_playing

    _windows_or_mac()
    now_playing()  # most nights nothing is


def _health(t: Bench):
    if not t.brain.actions.health.readings.light().disks:
        raise Broken("sees no disk")


def _repairs(t: Bench):
    side = _has(getattr(t.brain.actions, "repairs", None), "putting the computer right is off").side
    side.service("printing")  # only looks, like everything here
    side.printers()
    side.net()


def _files(t: Bench):
    index = _has(getattr(t.brain, "files", None), "finding files is off").index
    if not index.files(fresh=True):
        raise Broken("finds no file at all")


def _notes(t: Bench):
    library = _has(getattr(t.brain, "vault", None), "there are no notes").library
    if not library.ready:
        raise NotHere("there are no notes, or they aren't read yet")
    names = list(dict.fromkeys(Path(path).stem for path, *_ in library.contents()))
    few = names[::max(1, len(names) // 8)][:8]
    if few and not any(library.search(name) for name in few):
        raise Broken("finds nothing, though there are notes")


def _printer(t: Bench):
    from . import printing

    _windows_or_mac()
    try:
        printing.pick(printing._cups() if IS_MAC else printing._windows())
    except printing.NoPrinter as e:
        raise NotHere("the printer is off or away" if str(e) else "there is no printer") from None


def _screen(t: Bench):
    from PIL import ImageGrab

    _windows_or_mac()
    if t.brain.actions.pc.locked():
        raise Unsure("the screen was locked")
    try:
        img = ImageGrab.grab()
    except OSError:  # how Windows says that it is locked, or that the display sleeps
        raise Unsure("the screen was locked or asleep") from None
    if all(low == high for low, high in img.convert("RGB").getextrema()):
        raise Unsure("the screen was off")


def _lights(t: Bench):
    lights = _has(getattr(t.brain.actions, "lights", None), "the lights aren't set up")
    if not lights.ready():
        raise NotHere("there are no lights I can reach")


# ---------- the user's accounts. Whether they are signed in is morning_check.py's to say ----------
def _signed_in(t: Bench, key: str, name: str):
    morning = getattr(t.brain, "morning", None)
    if morning is None or key not in morning.worked:
        raise NotHere(f"I haven't seen {name} signed in here")
    if key in morning.broken:
        raise Unsure("it isn't signed in, which the morning check looks after")


def _by_chrome(look):
    """What he reads in his own Chrome. Its errors are written to be said, and none has a word of what is on the page."""
    from .own_chrome import ChromeError, WindowOpen
    from .toddle import NotSignedIn
    from .whatsapp import NotLinked

    try:
        return look()
    except (NotSignedIn, NotLinked):
        raise Unsure("it isn't signed in, which the morning check looks after") from None
    except WindowOpen:
        raise Unsure("you had my Chrome open") from None
    except ChromeError as e:
        if isinstance(e.__cause__, WindowOpen):
            raise Unsure("you had my Chrome open") from None
        if re.search(r"\b(?:busy|internet|reach|stopped working|too long)\b", str(e)):
            raise Unsure("my Chrome or the site didn't answer") from None
        raise Broken(f"doesn't load ({str(e).rstrip('.')})") from None


def _toddle(t: Bench):
    toddle = _has(getattr(t.brain.actions, "toddle", None), "Toddle isn't set up")
    _signed_in(t, "toddle", "Toddle")

    def look():
        toddle.data(again=True, spare=True)
        toddle.due_items(7, wait=False), toddle.lessons(wait=False), toddle.tests(wait=False)
    _by_chrome(look)


def _whatsapp(t: Bench):
    app = _has(getattr(getattr(t.brain.actions, "messages", None), "whatsapp", None), "WhatsApp isn't set up")
    _signed_in(t, "whatsapp", "WhatsApp")
    _by_chrome(app.check)   # leaves a window the user has open alone
    _by_chrome(app.unread)  # the list alone: no chat is opened, so nothing is shown as read


def _outlook(t: Bench, look):
    """As he reads it for the user, but only if it is open: one that was closed stays closed."""
    from .actions.pc import ActionError
    from .headsup import _new_outlook

    outlook = _has(getattr(t.brain.actions, "outlook", None), "there is no Outlook")
    if getattr(outlook, "mail", None) or IS_MAC or not hasattr(outlook, "connection"):
        raise NotHere("email isn't read through Outlook here")
    _signed_in(t, "outlook", "Outlook")
    if _new_outlook():
        raise Unsure("it is the new Outlook, which the morning check looks after")
    try:
        got = look(outlook)
    except ActionError:
        raise Unsure("Outlook was busy or didn't answer") from None
    if got is None:
        raise Unsure("Outlook was closed")


def _email(t: Bench):
    _outlook(t, lambda outlook: outlook.unread_since(datetime.now() - timedelta(days=7), most=5, launch=False))


def _calendar(t: Bench):
    _outlook(t, lambda outlook: outlook.events(datetime.now(), datetime.now() + timedelta(days=7), launch=False))


def _model(service: str):
    def ask(t: Bench):
        from .codex_backend import CodexError

        services, route = t.brain.services, t.brain.cfg.routes.get("chat")
        chosen = services.options(route).get(service) if route else None
        if chosen is None:
            raise NotHere(f"you don't use {service}")
        if services.resting(chosen):
            raise Unsure("your plan is used up for now, or it is resting")
        try:
            said = services._send(chosen, "What is 17 plus 25? Answer with the number alone.")  # not ask(), which would go to the other one
        except CodexError as e:
            if e.kind != "other":  # signed out, used up, offline or down, which others look after
                raise Unsure({"limit": "your plan is used up for now", "login": "it isn't signed in"}.get(e.kind, "it didn't answer")) from None
            raise Broken("gives no answer") from None
        if "42" not in said and not re.search(r"forty[- ]two", said, re.I):
            raise Broken("answers, and wrongly")
    return ask


# ---------- his voice and ears, with no sound ----------
def _spoken(t: Bench, words: str):
    import numpy as np

    synth = getattr(t.speaker, "synth", None)
    if synth is None:
        raise NotHere("I use the computer's own voice, or none")
    with getattr(t.speaker, "_making", None) or nullcontext():  # one sentence at a time, whoever wants it
        sound = np.asarray(synth(words), dtype=np.float32)
    if not sound.size or float(np.abs(sound).max()) < 0.01:
        raise Broken("comes out silent")
    n = int(len(sound) * 16000 / t.speaker.sample_rate)
    return np.interp(np.linspace(0, len(sound) - 1, n), np.arange(len(sound)), sound).astype(np.float32)


def _voice(t: Bench):
    sound = _spoken(t, SAID)
    if t.hear is None:
        raise NotHere("I was started without my ears")
    words = lambda s: set(re.findall(r"[a-z]+", s.lower())) - {"a", "at", "the"}
    try:
        heard = t.hear._hear(sound, None)  # not plain(), which would move him to the processor for good if the graphics card is taken just now
    except RuntimeError:
        raise Unsure("the graphics card was busy") from None
    if len(words(heard) & words(SAID)) < 2:  # "9:15" is as good
        raise Broken("isn't understood by my own ears")


def _wake(t: Bench):
    import numpy as np

    from . import known_as
    from .voice_in import FRAME

    if t.wake is None:
        raise NotHere("I'm not listening for my name")
    sound = np.concatenate([np.zeros(16000), _spoken(t, f"Hey {known_as.name()}!"), np.zeros(16000)])
    frames = (np.clip(sound, -1, 1) * 32767).astype(np.int16)
    t.wake.forget()
    try:
        if not any([t.wake.heard(frames[i:i + FRAME]) for i in range(0, len(frames) - FRAME, FRAME)]):
            raise Unsure("I didn't wake to a voice like mine, and may well to yours")
    finally:
        t.wake.forget()


# ---------- his screen, in a Chrome of its own that nobody sees ----------
_WATCH = "window.broke = []; addEventListener('error', (e) => broke.push(e.message + ' in ' + String(e.filename).split('/').pop() + ' line ' + e.lineno)); " \
         "addEventListener('unhandledrejection', (e) => broke.push(String(e.reason && e.reason.message || e.reason)));"


class _Page:
    """A page of his like the one on the screen, with nothing of the user's in it. The real one would take this for a window that was opened."""

    def __init__(self, t: Bench):
        import websocket  # noqa: F401  its absence is a fault, and not a Chrome that is busy

        from .config import load_config
        from .hud import Hud
        from .rehearsal import put_settings

        self.t = t
        cfg = load_config(put_settings(t.brain.cfg.raw, t.folder))
        cfg.raw["hud"] = {**(cfg.raw.get("hud") or {}), "entrance": False, "wallpaper": False, "overlay": False, "panels": []}
        self.hud = Hud(cfg, port=0)
        self.url = self.hud.start(open_window=False)

    def __enter__(self):
        from .own_chrome import ChromeError, OwnChrome

        try:
            self._chrome = OwnChrome(self.t.folder / "chrome", flags=self.t.flags).page()
            self.page = self._chrome.__enter__()
        except ChromeError as e:
            self._put_away()
            raise Unsure(str(e).rstrip(".")) from None
        return self

    def __exit__(self, *wrong):
        try:
            self._chrome.__exit__(*wrong)
        finally:
            self._put_away()

    def _put_away(self):
        from .hud import WINDOWS

        self.hud.stop()
        self.hud.server.server_close()
        WINDOWS.pop(self.url, None)

    def open(self, more: str = ""):
        self.page.call("Page.enable")
        self.page.call("Page.addScriptToEvaluateOnNewDocument", source=_WATCH)
        self.page.go(self.url + more)

    def until(self, what: str, seconds: float) -> bool:
        from .own_chrome import PageError

        end = time.monotonic() + seconds
        while time.monotonic() < end:
            try:
                if self.page.eval(f"!!({what})"):
                    return True
            except PageError:  # it is only just opening
                pass
            time.sleep(0.2)
        return False

    def fine(self):
        if broke := self.page.eval("window.broke || []"):
            raise Broken(f"has an error in it: {str(broke[0])[:160]}")


def _hud(t: Bench):
    from .hud.stage import PANELS

    with _Page(t) as p:
        p.open()
        end = time.monotonic() + 30
        while not p.hud.bus.watched():  # it asks for what happens as soon as it is up
            if time.monotonic() > end:
                p.fine()
                raise Broken("doesn't come up")
            time.sleep(0.1)
        for name in PANELS:
            if name in ("card", "view"):
                continue
            p.hud.stage.show(name)
            if not p.until(f"document.querySelector('[data-panel={name}]')", 10):
                p.fine()
                raise Broken(f"doesn't show the {name} panel")
            p.hud.stage.hide(name)
        p.hud.stage.put_up("Self-test", "One, two, three.")
        if not p.until("(document.querySelector('[data-panel=card]') || {innerText: ''}).innerText.includes('One, two, three.')", 10):
            p.fine()
            raise Broken("doesn't show a card")
        p.fine()


def _solid(t: Bench):
    with _Page(t) as p:
        p.page.call("Emulation.setDeviceMetricsOverride", width=480, height=360, deviceScaleFactor=1, mobile=False)  # little to draw
        p.page.ws.settimeout(60)
        p.open("?demo=model")
        if not p.until("document.createElement('canvas').getContext('webgl2')", 10):
            raise Unsure("a Chrome nobody sees can't draw in 3D here")
        if not p.until("typeof solid !== 'undefined' && solid.paint && solid.kind === 'model' && solid.grown === 1", 60):
            p.fine()
            raise Unsure("it wasn't drawn within a minute")
        p.fine()


def _place(t: Bench):
    with _Page(t) as p:
        p.page.call("Emulation.setDeviceMetricsOverride", width=320, height=240, deviceScaleFactor=1, mobile=False)
        p.page.ws.settimeout(60)
        p.open("?demo=dream")
        if not p.until("document.createElement('canvas').getContext('webgl2')", 10):
            raise Unsure("a Chrome nobody sees can't draw in 3D here")
        if not p.until("typeof Place !== 'undefined' && Place.up() && Place.now.wave > 60", 90):
            p.fine()
            raise Unsure("it wasn't drawn in a minute and a half")
        p.fine()


_TOOL = {"body": '<p id="said">Ready</p><button id="go" type="button">Count</button>', "css": "p{font-size:1.2rem}",
         "js": 'const said = document.getElementById("said"); let n = 0;\nfunction press() { n += 1; said.textContent = `Counted to ${n}`; }\n'
               'document.getElementById("go").addEventListener("click", press);\nfunction check() { press(); return said.textContent === "Counted to 1" ? "" : "it does not count"; }'}


def _tool(t: Bench):
    import websocket  # noqa: F401

    from .gadget_page import CantUse, NoBrowser, read, try_out

    try:
        try_out(read(_TOOL), flags=t.flags)
    except NoBrowser as e:
        raise Unsure(str(e).rstrip(".") or "there is no Chrome") from None
    except CantUse as e:
        raise Broken(f"doesn't run ({e})") from None


# ---------- what he makes ----------
def _whole(path: Path, inside: str):
    """An Office file is a zip with its text in one part."""
    import zipfile

    with zipfile.ZipFile(path) as z:
        if z.testzip() or not any(inside in z.read(n).decode("utf-8", "replace") for n in z.namelist() if n.endswith(".xml")):
            raise Broken("has none of its words in it")


def _documents(t: Bench):
    from .making import document, sheet, slides

    word, deck, book = t.folder / "a.docx", t.folder / "b.pptx", t.folder / "c.xlsx"
    document.build({"title": "Lanterns", "subtitle": "", "short": "", "body": "## Light\nOil burns slowly.\n\n| Kind | Hours |\n|---|---|\n| Brass | 9 |"}, word)
    _whole(word, "Oil burns slowly")
    slide = {"kind": "points", "title": "Light", "subtitle": "", "points": [{"text": "Oil burns slowly", "detail": ""}], "columns": [], "table": {"head": [], "rows": []}, "chart": {}, "notes": "", "picture": ""}
    slides.build({"title": "Lanterns", "subtitle": "", "picture": "", "notes": "", "slides": [slide]}, deck)
    _whole(deck, "Oil burns slowly")
    col = {"unit": "", "formula": "", "total": "", "choices": []}
    made = {"title": "Lanterns", "sheets": [{"name": "Oil", "about": "", "inputs": [], "columns": [{**col, "name": "Kind", "kind": "text"}, {**col, "name": "Hours", "kind": "number", "total": "sum"}],
                                             "rows": [["Brass", "9"], ["Tin", "4"]], "empty_rows": 0, "summary": [], "chart": {"kind": "none", "names": "", "values": [], "title": ""}}]}
    if (wrong := sheet.check(made)) or (wrong := sheet.build(made, book)["problems"]):
        raise Broken(f"a spreadsheet comes out wrong ({wrong[0]})")
    _whole(book, "Brass")


def _pdfs(t: Bench):
    from pypdf import PdfReader, PdfWriter

    from .file_jobs import run_work

    for name in ("one", "two"):
        w = PdfWriter()
        w.add_blank_page(200, 200)
        w.write(t.folder / f"{name}.pdf")
    done = run_work({"job": "join", "files": [str(t.folder / "one.pdf"), str(t.folder / "two.pdf")], "to": str(t.folder / "both.pdf")}, 50)
    if done.get("error"):
        raise Broken(f"doesn't join two PDFs ({done['error']})")
    if len(PdfReader(t.folder / "both.pdf").pages) != 2:
        raise Broken("loses pages")


def _moves(t: Bench):
    from .file_moves import carry, pack, unpack

    a = t.folder / "things"
    a.mkdir()
    (a / "note.txt").write_text("Brass", encoding="utf-8")
    carry(a, t.folder / "moved")
    pack([t.folder / "moved"], t.folder / "moved.zip")
    (t.folder / "out").mkdir()
    home, n = unpack(t.folder / "moved.zip", t.folder / "out")
    if n != 1 or (home / "note.txt").read_text(encoding="utf-8") != "Brass":
        raise Broken("loses a file on the way")


def _design(t: Bench):
    from . import workshop_solid as solid
    from .workshop_library import READY

    try:
        built = solid.build(solid.tidy(READY[0]["design"]))
    except solid.NoKernel as e:
        raise ImportError(str(e), name="manifold3d") from None
    if wrong := solid.check(built):
        raise Broken(f"comes out unfit to print ({wrong[0]})")
    solid.write_stl(built, t.folder / "a.stl")
    solid.write_3mf(built, t.folder / "a.3mf")
    if (t.folder / "a.stl").stat().st_size < 1000:
        raise Broken("writes an empty file")


def _video(t: Bench):
    import av
    import numpy as np

    from .replay_video import look
    from .screen_video import Movie, playable

    path, movie = t.folder / "film.mp4", None
    try:
        movie = Movie(path, None)
        for i in range(60):
            picture = np.full((240, 320, 3), 40, np.uint8)
            picture[80:160, 4 * i:4 * i + 60] = 220
            movie.write(av.VideoFrame.from_ndarray(picture, format="rgb24"), i)
    finally:
        if movie:
            movie.close()
    if not playable(path):
        raise Broken("can't be played")
    (t.folder / "seen").mkdir()
    look(path, t.folder / "seen")


def _versions(t: Bench):
    from . import version_fs as fs
    from .version_store import Store

    doc = t.folder / "essay.txt"
    doc.write_text("First", encoding="utf-8")
    store = Store(t.folder / "kept")
    item = store.track(doc)
    copy = store.capture(item, fs.mark(doc))
    doc.write_text("Second, and longer", encoding="utf-8")
    if store.checked(copy).read_bytes() != b"First" or len(store.history(item.id)) != 1:
        raise Broken("doesn't give the first one back")


def _reminders(t: Bench):
    from .reminders import Reminders

    file = t.folder / "reminders.json"
    Reminders(file).add_at((datetime.now() + timedelta(hours=1)).isoformat(timespec="seconds"), "look at the lamp")
    if [r.what for r in Reminders(file).items] != ["look at the lamp"]:
        raise Broken("forgets one when I'm closed")


def _chess(t: Bench):
    from .chess_board import Board, Mind

    if not Mind().think(Board(), 0.5)[1]:
        raise Broken("has no move to make")


def _phone(t: Bench):
    import urllib.request

    phone = getattr(t.brain, "phone", None)
    if phone is None or phone.server is None:
        raise NotHere("no phone is connected")
    try:
        urllib.request.build_opener(urllib.request.ProxyHandler({})).open(f"http://127.0.0.1:{phone.local}/", timeout=5).close()
    except urllib.error.HTTPError as e:  # it lets in nobody but the user's own phones, which is an answer
        if e.code != 403:
            raise Broken("answers with an error") from None


TRIALS = (
    Trial("weather", "the weather", ("weather", "briefing"), _weather, online=True),
    Trial("pictures", "looking up pictures", ("pictures",), _pictures, online=True),
    Trial("videos", "reading what is said in a video", ("ask_video",), _videos, online=True, seconds=120),
    Trial("lyrics", "looking up lyrics", ("lyrics",), _lyrics, online=True),
    Trial("news", "the news", ("paper",), _news, online=True),
    Trial("scores", "the football scores", ("match",), _scores, online=True),
    Trial("heavens", "finding the space station", ("heavens",), _heavens, online=True),
    Trial("planes", "finding the planes above", ("planes",), _planes, online=True),
    Trial("chatgpt", "asking ChatGPT", ("answers",), _model("ChatGPT"), online=True, seconds=90),
    Trial("claude", "asking Claude", ("answers",), _model("Claude"), online=True, seconds=90),
    Trial("toddle", "reading Toddle", ("toddle",), _toddle, online=True, seconds=240),
    Trial("whatsapp", "the list of WhatsApp chats", ("whatsapp",), _whatsapp, online=True, seconds=300),
    Trial("email", "reading your email", ("inbox",), _email, online=True, seconds=90),
    Trial("calendar", "reading your calendar", ("calendar", "free"), _calendar, online=True, seconds=90),
    Trial("apps", "the list of your apps and windows", ("open", "windows"), _apps),
    Trial("volume", "the volume", ("volume",), _volume),
    Trial("outputs", "the list of speakers", ("sound",), _outputs),
    Trial("playing", "seeing which song is on", ("song",), _playing),
    Trial("health", "looking at how the computer is", ("health",), _health),
    Trial("repairs", "looking for what is wrong with the computer", ("fix_pc",), _repairs),
    Trial("files", "finding your files", ("files",), _files),
    Trial("notes", "searching your notes", ("vault",), _notes),
    Trial("printer", "finding the printer", ("paper",), _printer),
    Trial("screen", "seeing the screen", ("look",), _screen),
    Trial("lights", "reaching the lights", ("lights",), _lights),
    Trial("phone", "the page for your phone", ("phone",), _phone),
    Trial("voice", "my voice", ("answers",), _voice),
    Trial("wake", "waking to my name", (), _wake),
    Trial("hud", "my screen", ("display", "show"), _hud, seconds=180),
    Trial("solid", "things in 3D", ("model_3d",), _solid, seconds=150),
    Trial("place", "worlds to fly through", ("dream_world",), _place, seconds=180),
    Trial("tool", "little tools", ("little_tool",), _tool, seconds=120),
    Trial("documents", "making documents", ("make_file",), _documents),
    Trial("pdfs", "joining PDFs", ("file_job",), _pdfs),
    Trial("moves", "moving and zipping files", ("file_move",), _moves),
    Trial("design", "designing things to print", ("design_3d",), _design, seconds=120),
    Trial("video", "making and reading a video", ("recording", "replay"), _video, seconds=120),
    Trial("versions", "keeping old versions", ("versions",), _versions),
    Trial("reminders", "keeping reminders", ("reminders",), _reminders),
    Trial("chess", "playing chess", ("chess",), _chess),
)
