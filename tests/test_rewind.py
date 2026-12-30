"""The screen as it was (rewind.py) and what may be in a picture of it (rewind_eyes.py). Drawn screens and made-up windows only."""
import json
import types
import urllib.error
import urllib.request
from datetime import datetime

import pytest
from PIL import Image, ImageDraw

from jarvis.actions.windows import Page, Screen, Window
from jarvis.config import load_config
from jarvis.hud import Hud
from jarvis.hud.stage import Stage
from jarvis.rewind import FEW, KEEP, Frame, Hour, Rewind, seconds_of
from jarvis.rewind_eyes import RewindEyes, showing
from jarvis.shown_watch import Spot

NOON = datetime(2026, 11, 3, 15, 22, 0).timestamp()


def drawn(words="", size=(960, 540)):
    img = Image.new("RGB", size, "white")
    ImageDraw.Draw(img).text((40, 60), words, fill="black", font_size=40)
    return img


class Clock:
    def __init__(self):
        self.t = NOON

    def __call__(self):
        return self.t


class Bus:
    def publish(self, *a, **k):
        pass


def live(tmp_path=None, on=True, stage=True, minutes=20):
    """One who has kept a different screen every minute for the last twenty."""
    clock = Clock()
    seen = {"now": None}
    r = Rewind(types.SimpleNamespace(see=lambda: seen["now"]), file=tmp_path and tmp_path / ".jarvis_rewind.json", folder=lambda: tmp_path, clock=clock)
    r.seen, r.begin = seen, lambda: None  # no thread: the tests look
    r.stage = Stage(Bus()) if stage else None
    if on:
        r.turn(True)
        for n in range(minutes, 0, -1):
            clock.t = NOON - n * 60
            page = drawn(f"Page {n} of the essay")
            for _ in range(6):
                seen["now"] = page.copy(), "Essay - Word" if n > 5 else "Moles - Google Chrome"
                r.look()
                clock.t += 10
        clock.t = NOON
    return r


def up(r):
    return next(f for f in r.hour.now() if f.id == r.shown)


# ---------- the hour ----------
def test_the_same_screen_is_kept_once_and_a_few_letters_make_it_another():
    h = Hour()
    for i in range(5):
        h.add(drawn("Dear Omar"), "Letter", 1000 + i * 10)
    assert len(h.now()) == 1 and (h.now()[0].at, h.now()[0].until) == (1000, 1040)
    h.add(drawn("Dear Omar, I am"), "Letter", 1050)
    h.add(drawn("Dear Omar, I am"), "Another", 1060)
    assert [f.until for f in h.now()] == [1040, 1050, 1060] and [f.stretch for f in h.now()] == [1, 1, 2]


def test_a_clock_in_the_corner_is_no_change():
    a, b = drawn("Hello"), drawn("Hello")
    ImageDraw.Draw(b).text((930, 525), "3:15", fill="black", font_size=11)
    h = Hour()
    h.add(a, "x", 0)
    h.add(b, "x", 10)
    assert len(h.now()) == 1 and FEW


def test_what_changes_little_by_little_is_kept_in_the_end():
    h = Hour()
    for i in range(40):
        img = drawn("Hello")
        ImageDraw.Draw(img).rectangle((40, 300, 40 + i * 4, 303), fill="black")
        h.add(img, "x", i * 10)
    assert 2 < len(h.now()) < 40


def test_an_hour_and_no_more_and_never_too_much():
    h = Hour(most=1000)
    h.frames = [Frame(i, i, i, b"x" * 100, "", 1) for i in range(20)]
    h.sweep(20)
    left = [f.id for f in h.now()]
    assert sum(len(f.data) for f in h.now()) <= 1000 and left[0] < 5 and left[-3:] == [17, 18, 19]
    assert h.sweep(KEEP + 18) and [f.id for f in h.now()] == [18, 19]


# ---------- asking ----------
@pytest.mark.parametrize("said, minutes", [
    ("Show me what was on my screen 10 minutes ago", 10), ("what was on my screen ten minutes ago?", 10), ("Hey Jarvis, can you show me my screen from about five minutes ago please", 5),
    ("What was on my screen a couple of minutes ago", 2), ("what did my screen look like a quarter of an hour ago", 15), ("rewind my screen 12 minutes", 12), ("rewind my screen by 12 minutes", 12),
    ("Rewind my screen", 1), ("what was just on my screen", 1), ("Show me what was on my screen at 3:15", 7), ("what was on my screen at 3.15 pm", 7), ("rewind my screen to 3:15", 7), ("go back 10 minutes on my screen", 10),
    ("take me back to my screen 5 minutes ago", 5), ("show me what I had on my screen eight minutes ago", 8), ("what was on the screen 600 seconds ago", 10)])
def test_every_way_of_asking(said, minutes):
    r = live()
    assert r.handle(said).startswith("Your screen at 3:"), r.handle(said)
    f = up(r)
    assert f.at <= NOON - minutes * 60 + 31 and f.until >= NOON - minutes * 60 - 30
    assert r.stage.card["kind"] == "rewind" and r.stage.card["private"] and r.stage.card["at"] == f.id and "Word" not in str(r.stage.card)


@pytest.mark.parametrize("said", [
    "what's on my screen", "look at my screen", "record my screen", "keep my screen on", "clear the screen", "rewind", "rewind 30 seconds", "show me my screen", "read my screen", "what was I looking at 10 minutes ago", "earlier", "at 3:15",
    "what was on the news 10 minutes ago", "save that picture", "split my screen", "remind me what was on my screen in 10 minutes", "turn off my screen", "move this to my other screen", "delete that", "close it", "go back"])
def test_what_is_for_someone_else(said):
    assert live().handle(said, fresh=True) is None


def test_longer_ago_than_an_hour():
    r = live()
    for said in ("what was on my screen yesterday", "show me what was on my screen two hours ago", "what was on my screen at 9 am", "what was on my screen last night"):
        assert r.handle(said) == "I only keep the last hour of your screen, sir." and r.shown is None


def test_going_on_from_there():
    r = live()
    r.handle("show me what was on my screen 10 minutes ago")
    first = up(r)
    go = lambda said: (r.handle(said, fresh=True), up(r))  # noqa: E731
    assert go("a minute earlier")[1].at == first.at - 60
    assert go("later")[1].id == first.id
    assert go("no, three minutes later")[0] is None  # not a way of saying it he knows
    assert go("three minutes later")[1].at == first.at + 180
    assert go("go back 5 minutes")[1].at == first.at - 120
    assert go("what about at 3:20")[0] == "Your screen at 3:20 PM, 2 minutes ago."
    assert go("half an hour earlier")[0] == "That's the furthest back I have, sir." and r.shown == r.hour.now()[0].id
    assert go("earlier")[0] == "That's the furthest back I have, sir."
    assert r.handle("earlier") is None  # something else has been said since
    assert r.handle("close it", fresh=True) == "Closed."
    assert r.stage.card is None and r.handle("earlier", fresh=True) is None


def test_a_time_with_nothing_kept_says_so_and_shows_the_nearest():
    r = live()
    r.forget(lambda f: NOON - 660 <= f.at <= NOON - 420)
    assert r.handle("what was on my screen 9 minutes ago") == "I kept nothing at 3:13 PM, sir. This is the nearest, from 3:10 PM."


def test_saving_one(tmp_path):
    r = live(tmp_path)
    did = []
    r.did = did.append
    r.handle("show me what was on my screen 10 minutes ago")
    for _ in range(2):
        assert r.handle("save that picture", fresh=True).startswith("Saved in your Pictures")
    kept = sorted((tmp_path / "Screen rewind").iterdir())
    assert len(kept) == 2 and kept[0].read_bytes() == up(r).data and len(did) == 2


# ---------- on, off and forgetting ----------
def test_off_until_it_is_turned_on_and_as_it_was_left(tmp_path):
    r = live(tmp_path, on=False)
    assert not r.on and "Shall I keep" in r.handle("show me what was on my screen 10 minutes ago")
    r.seen["now"] = drawn("x"), "x"
    r.look()
    assert not r.hour.now()
    assert r.handle("yes", fresh=True).startswith("I'll keep the last hour") and r.on
    assert live(tmp_path, on=False).on
    r.look()
    assert r.hour.now() and r.handle("stop keeping my screen") == "I've stopped keeping your screen, sir, and what I had is gone."
    assert not r.hour.now() and not live(tmp_path, on=False).on
    assert [p.name for p in tmp_path.iterdir()] == [".jarvis_rewind.json"] and json.loads((tmp_path / ".jarvis_rewind.json").read_text()) == {"on": False}


def test_a_yes_to_something_else_does_not_turn_it_on():
    r = live(on=False)
    r.handle("rewind my screen")
    assert r.handle("yes") is None and not r.on and r.handle("yes", fresh=True) is None


def test_nobody_far_away_sees_it_or_turns_it_on_but_they_can_stop_it():
    r = live()
    assert "at the PC itself" in r.handle("what was on my screen 5 minutes ago", away=True) and r.shown is None
    assert r.handle("stop keeping my screen", away=True) and not r.on
    assert "at the PC itself" in r.handle("keep my screen", away=True) and not r.on


def test_turned_off_while_it_looked():
    r = live()

    def see():
        r.turn(False)
        return drawn("secret"), "x"
    r.eyes.see = see
    r.look()
    assert not r.hour.now()


def test_forgetting_the_last_minutes_takes_the_picture_down_too():
    r = live()
    r.handle("show me what was on my screen 3 minutes ago")
    card = r._card
    assert r.picture(card, r.shown)
    assert "the last 10 minutes" in r.handle("forget the last 10 minutes of my screen")
    assert max(f.until for f in r.hour.now()) < NOON - 600 and r.on and r.stage.card is None and not r.stage.cards and not r.picture(card, r.hour.now()[0].id)
    r.drop(lambda text: "Essay" in text)
    assert not r.hour.now()


def test_an_old_picture_leaves_the_display_by_itself():
    r = live()
    r.handle("show me what was on my screen 19 minutes ago")
    r.busy = lambda: True  # in a game, where nothing new is kept
    r.clock.t = NOON + KEEP - 600
    r.look()
    assert r.stage.card is None and r.hour.now()


def test_nothing_in_a_game_or_with_nobody_there():
    r = live(minutes=1)
    had = len(r.hour.now())
    r.busy = lambda: True
    r.seen["now"] = drawn("Score 3"), "Star Rally"
    r.look()
    assert len(r.hour.now()) == had


def test_on_a_mac_he_says_so():
    r = Rewind(None, windows=False)
    assert r.handle("keep my screen") == "I can only do that on a Windows PC, sir." and not r.on


@pytest.mark.parametrize("said, seconds", [("ten minutes", 600), ("twenty five minutes", 1500), ("an hour", 3600), ("half an hour", 1800), ("a few minutes", 180), ("90 secs", 90), ("banana minutes", None), ("minutes", 60)])
def test_lengths(said, seconds):
    assert seconds_of(said) == seconds


# ---------- what may be in a picture ----------
ONE, TWO = Screen("1", (0, 0, 1920, 1080), (0, 0, 1920, 1040), True), Screen("2", (1920, 0, 3840, 1080), (1920, 0, 3840, 1040), False)


class Desk:
    def __init__(self, *windows, pages=None):
        self.all, self.pages, self.pc = list(windows), pages or {}, None

    def windows(self, own=False):
        assert own is None, "his own window has to be seen, or it would be in the picture"
        return list(self.all)

    def screens(self):
        return [ONE, TWO]

    def page(self, w):
        return self.pages.get(w.id)


def win(id, title="Essay - Word", exe="winword.exe", rect=(0, 0, 900, 900), **more):
    return Window(id, title, exe, "", rect, **more)


FOCUS = Spot("Page 1", "document", ref=1)


def sees(*windows, pages=None, focus=FOCUS, front=None, during=None, **more):
    desk = Desk(*windows, pages=pages)

    def grab(box):
        if during:
            during(desk)
        return box
    return RewindEyes(desk, front=lambda: front or windows[0].id, focus=lambda: focus, grab=grab, unlocked=more.pop("unlocked", lambda: True), **more).see()


CHROME = win(2, "Moles - Google Chrome", "chrome.exe", (900, 0, 1800, 900))
MOLES = {2: Page("khanacademy.org/moles", "Moles")}


def test_ordinary_windows_are_seen_on_the_monitor_in_use():
    assert sees(win(1), CHROME, pages=MOLES) == (ONE.full, "Essay - Word")
    assert sees(win(1, rect=(2000, 0, 2900, 900)), CHROME) == (TWO.full, "Essay - Word")  # what is on the other one isn't in it


@pytest.mark.parametrize("beside", [
    win(2, "New tab - Google Chrome", "chrome.exe"), win(2, "Moles - Mozilla Firefox", "firefox.exe"),  # private, or it can't be told
    win(2, "Vault", "1password.exe"), win(2, "Proton Pass", "Proton Pass.exe"), win(2, "Enpass", "enpass.exe"), win(2, "Terminal", "WindowsTerminal.exe"),
    win(2, "passwords.txt - Notepad", "notepad.exe"), win(2, "Jarvis", "chrome.exe"), win(2, "Jarvis - Google Chrome", "chrome.exe")])
def test_nothing_is_kept_with_one_of_these_beside_it(beside):
    assert sees(win(1), beside) is None
    assert sees(win(1, maximised=True, rect=ONE.full), beside), "it is all behind this one"
    assert sees(win(1), types.SimpleNamespace(**{**vars(beside), "minimised": True})) and sees(win(1), types.SimpleNamespace(**{**vars(beside), "rect": (2000, 0, 2500, 500)}))


@pytest.mark.parametrize("address", ["accounts.google.com/signin", "https://shop.example/checkout", "mybank.example/home", "https://a.example/login?next=1", "chrome://password-manager/passwords", "", "https://me@a.example/", "https://site.example/reset?token=abc123"])
def test_nor_on_a_sign_in_or_payment_page(address):
    got = sees(CHROME, pages={2: Page(address, "Moles")})
    assert got is None or "token" in address  # ordinary pages have those too, and the address isn't kept


@pytest.mark.parametrize("focus", [None, Spot(), Spot("Password", "edit", secret=True, edit=True, ref=1), Spot("Password", "edit", edit=True, ref=1), Spot("Show password", "button", ref=1), Spot("PIN", "edit", edit=True, ref=1)])
def test_nor_with_the_cursor_in_a_password_box_or_where_that_cannot_be_told(focus):
    assert sees(win(1), focus=focus) is None


def test_nor_with_a_box_in_front_that_is_no_window_of_its_own_nor_while_locked():
    assert sees(win(1), front=99) is None
    assert sees(win(1), unlocked=lambda: False) is None


def test_nor_if_something_changed_while_it_was_taken():
    assert sees(win(1), during=lambda d: d.all.insert(0, win(3, "Bitwarden", "bitwarden.exe"))) is None
    assert sees(win(1), during=lambda d: d.all.__setitem__(0, win(1, "Diary - Word"))) is None
    assert sees(CHROME, pages=dict(MOLES), during=lambda d: d.pages.clear()) is None


def test_a_window_that_could_be_see_through_hides_nothing():
    over = win(9, "NVIDIA Overlay", "overlay.exe", ONE.full, on_top=True, maximised=True)
    assert [w.id for w in showing([over, win(1), win(2)], ONE)] == [9, 1, 2]


def test_the_users_own_words_to_leave_out():
    assert sees(win(1, "Diary - Word"), leave_out=["diary"]) is None and sees(CHROME, pages=MOLES, leave_out=["KhanAcademy"]) is None and sees(win(1), leave_out=["diary", ""])


# ---------- the page ----------
def test_only_the_card_that_is_up_gets_its_pictures_and_the_page_can_only_turn_it_off(tmp_path):
    cfg = load_config()
    hud = Hud(cfg, port=0)
    r = live()
    r.stage = hud.stage
    hud.brain = types.SimpleNamespace(rewind=r)
    hud.start(open_window=False)
    base = f"http://127.0.0.1:{hud.port}"

    def ask(path, sent=None, **headers):
        try:
            with urllib.request.urlopen(urllib.request.Request(base + path, json.dumps(sent).encode() if sent is not None else None, headers), timeout=5) as got:
                return got.status, got.read(), got.headers
        except urllib.error.HTTPError as e:
            return e.code, b"", e.headers
    try:
        r.handle("show me what was on my screen 10 minutes ago")
        card, n = r.stage.card["show"], r.shown
        code, body, headers = ask(f"/api/rewind-picture?card={card}&n={n}")
        assert (code, body, headers["Cache-Control"]) == (200, up(r).data, "no-store")
        assert ask(f"/api/rewind-picture?card=other&n={n}")[0] == ask(f"/api/rewind-picture?card=&n={n}")[0] == ask(f"/api/rewind-picture?card={card}&n=x")[0] == 404
        assert ask(f"/api/rewind-picture?card={card}&n={n}", Origin="http://elsewhere.example")[0] == 403
        assert json.loads(ask("/api/rewind", {"card": card, "n": n + 1})[1])["ok"] and r.shown == n + 1
        assert ask("/api/rewind", {"on": True})[0] == 400
        assert ask("/api/rewind", {"off": True})[0] == 200 and not r.on and not r.hour.now()
        assert ask(f"/api/rewind-picture?card={card}&n={n}")[0] == 404
    finally:
        hud.stop()


# ---------- in all of him ----------
@pytest.fixture
def brain(tmp_path, monkeypatch):
    import together

    b = together.everything(tmp_path, monkeypatch)[0]
    b.rewind = live()
    return b


def test_it_reaches_him_and_no_model(brain):
    said = lambda text: brain._instant(text)  # noqa: E731
    r = said("Show me what was on my screen 10 minutes ago")
    assert r.details == {"local": "rewind"} and r.model == "instant" and brain.stage.card["kind"] == "rewind"
    assert said("a minute earlier").details == {"local": "rewind"}


def test_the_page_of_what_he_keeps_lists_and_deletes_it(brain):
    rows = brain.known.rows("rewind")["rows"]
    assert [r["text"].partition(": ")[2] for r in rows] == ["Moles - Google Chrome", "Essay - Word"]
    assert brain.known.delete("rewind", [rows[0]["id"]])["ok"]
    assert {f.title for f in brain.rewind.hour.now()} == {"Essay - Word"}
    assert brain.known.delete("rewind")["ok"] and not brain.rewind.hour.now() and brain.rewind.on


def test_what_is_to_be_forgotten_goes_from_it_too(brain):
    brain._drop(lambda text: "Moles" in text)
    assert {f.title for f in brain.rewind.hour.now()} == {"Essay - Word"}


def test_the_switch_in_his_settings(brain):
    rewind = brain.rewind
    assert brain.settings.change("rewind.on", False)["ok"] and not rewind.on and not rewind.hour.now()
    assert brain.settings.change("rewind.on", True)["ok"] and rewind.on
