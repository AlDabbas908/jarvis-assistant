"""Reading and pressing what is inside other apps on a Mac: Discord, Spotify, web pages and Office, against stand-in windows."""
import types
from types import SimpleNamespace
from urllib.parse import quote

import pytest

from jarvis import games, own_chrome, readings
from jarvis.actions.discord import Discord
from jarvis.actions.pc import ActionError
from jarvis.health import Health
from jarvis.mac import games as mac_games
from jarvis.mac import music, native, office, reach, spotify
from jarvis.mac.discord import MacDiscordWindow
from jarvis.mac.front_text import MacFrontText, file_of
from jarvis.nowplaying import Track


class Box(dict):
    """A thing in a window: el("AXButton", "Play", ...inside)."""
    __hash__ = object.__hash__
    __eq__ = object.__eq__


def el(role, name="", *inside, press=None, **more):
    return Box({"AXRole": role, "AXTitle": name, "AXChildren": list(inside), "press": press,
                **{{"id": "AXDOMIdentifier", "sub": "AXSubrole", "value": "AXValue"}.get(k, k): v for k, v in more.items()}})


def text(words):
    return Box({"AXRole": "AXStaticText", "AXValue": words, "AXChildren": []})


@pytest.fixture
def apps(monkeypatch):
    """Windows by app. The first app named is in front."""
    open_ = {}
    monkeypatch.setattr(native, "ax", lambda: None)
    monkeypatch.setattr(native, "running_apps", lambda: [(i + 10, n, f"/Applications/{n}.app") for i, n in enumerate(open_)])
    monkeypatch.setattr(native, "on_screen", lambda: [{"id": i + 1, "pid": i + 10, "app": n, "title": w["AXTitle"], "rect": (0, 0, 1440, 900)} for i, (n, w) in enumerate(open_.items())])
    monkeypatch.setattr(native, "main_window", lambda pid: list(open_.values())[pid - 10])
    monkeypatch.setattr(native, "ax_windows", lambda pid: {pid - 9: list(open_.values())[pid - 10]})
    monkeypatch.setattr(native, "describe_yourself", lambda pid: None)
    monkeypatch.setattr(native, "several", lambda e, names: [e.get(n) for n in names])
    monkeypatch.setattr(native, "get", lambda e, name: e.get(name))
    monkeypatch.setattr(native, "raise_window", lambda e, pid=0: None)
    monkeypatch.setattr(native, "act", lambda e, what: bool(e["press"]) and (e["press"](), True)[1])
    monkeypatch.setattr(native, "set_flag", lambda e, name, v: (e.__setitem__(name, v), True)[1])
    clock = types.SimpleNamespace(t=0.0)
    fake = types.SimpleNamespace(monotonic=lambda: clock.t, time=lambda: clock.t, sleep=lambda s: setattr(clock, "t", clock.t + s))
    for module in (reach, spotify):
        monkeypatch.setattr(module, "time", fake)
    return open_


# ---------- Discord ----------
class DiscordApp:
    """The parts of Discord's page that are looked at, and what its keys do."""

    def __init__(self):
        self.window = el("AXWindow", "Friends - Discord")
        self.query, self.chat, self.searching, self.box = "", "", False, el("AXTextArea", "")
        self.draw()

    def draw(self):
        page = [el("AXGroup", "Servers", id="guildsnav"), el("AXList", "Direct Messages")]
        if self.searching:
            page.append(el("AXComboBox", "Quick switcher", value=self.query))
            page += [el("AXStaticText", f"{n}, User, {u}", id=f"quick-switcher-{u}", press=lambda n=n: self.go(n))
                     for n, u in (("Omar", "omar_k"), ("Omar S", "omar.s")) if self.query == "@omar"]
        if self.chat:
            self.box["AXTitle"] = f"Message @{self.chat}"
            page.append(self.box)
        self.window["AXChildren"] = [el("AXWebArea", "", *page)]

    def go(self, name):
        self.chat, self.searching = name, False
        self.draw()

    def press(self, combo):
        if combo == "ctrl+k":
            self.searching = True
        elif combo == "esc":
            self.searching = False
        self.draw()

    def type_text(self, words):
        if self.searching:
            self.query += words
        else:
            assert self.box.get("AXFocused")
            self.box["AXValue"] = (self.box.get("AXValue") or "") + words
        self.draw()


def test_a_discord_message_is_typed_and_not_sent(apps):
    app = DiscordApp()
    apps["Discord"] = app.window
    d = Discord(app, MacDiscordWindow(), sleep=lambda s: None)
    assert d.search("omar") == [("Omar", "omar_k"), ("Omar S", "omar.s")]
    assert d.open_chat("omar.s") == "Omar S"
    d.fill("Padel at six")
    assert app.box["AXValue"] == "Padel at six" and app.chat == "Omar S"


def test_discord_signed_out_says_so(apps):
    apps["Discord"] = el("AXWindow", "Discord", el("AXWebArea", "", el("AXTextField", "Email"), el("AXButton", "Log In")))
    with pytest.raises(ActionError, match="signed in"):
        Discord(types.SimpleNamespace(), MacDiscordWindow(), sleep=lambda s: None).search("omar")


# ---------- Spotify ----------
class SpotifyApp:
    """Its bar, queue, song menu and playlists, by the names its page gives them."""

    def __init__(self, works=True):
        self.window, self.works = el("AXWindow", "Spotify"), works
        self.liked, self.menu, self.playlists, self.panel, self.notes, self.did = False, None, False, False, [], []
        self.draw()

    def set(self, **what):
        for k, v in what.items():
            setattr(self, k, v)
        self.draw()

    def done(self, note, **what):
        self.did.append(note)
        self.set(menu=None, playlists=False, notes=[*self.notes, note] if self.works else self.notes, **(what if self.works else {}))

    def draw(self):
        row = lambda song: el("AXButton", f"More options for {song}", press=lambda: self.set(menu=None if self.menu else song))
        page = [el("AXGroup", "Now playing bar", el("AXCheckBox", "Queue", value=int(self.panel), press=lambda: self.set(panel=not self.panel)))]
        if self.panel:
            page.append(el("AXGroup", "Queue", el("AXTable", "Now playing", el("AXButton", "Play Nights by Frank Ocean"), row("Nights by Frank Ocean")),
                           el("AXTable", "Next up", el("AXButton", "Play Pink + White by Frank Ocean, Beyoncé"), el("AXButton", "Play Ivy by Frank Ocean")), id="queue-panel"))
        if self.menu:
            page.append(el("AXMenu", "", el("AXMenuItem", "Add to playlist", press=lambda: self.set(playlists=True)),
                           el("AXMenuItem", "Remove from Liked Songs" if self.liked else "Add to Liked Songs", press=lambda: self.done("like", liked=not self.liked)),
                           el("AXMenuItem", "Add to queue", press=lambda: self.done("Added to queue"))))
        if self.playlists:
            page.append(el("AXMenu", "", el("AXMenuItem", "New playlist"), el("AXMenuItem", "Gym 💪", press=lambda: self.done("Added to Gym 💪")), el("AXMenuItem", "Late nights")))
        page += [text(n) for n in self.notes]
        self.window["AXChildren"] = [el("AXWebArea", "Spotify", *page)]


@pytest.fixture
def player(apps, monkeypatch):
    app = SpotifyApp()
    apps["Spotify"] = app.window
    monkeypatch.setattr(music, "now", lambda name: Track("Nights", "Frank Ocean", "Blonde", "Spotify", True))
    return app


def test_liking_the_song_that_is_on(player):
    assert spotify.do(None, "like") == "Added Nights by Frank Ocean to your Liked Songs."
    assert player.liked and not player.panel and not player.menu  # everything put back
    assert spotify.do(None, "like") == "Nights by Frank Ocean is already in your Liked Songs."
    assert spotify.do(None, "unlike") == "Nights by Frank Ocean is out of your Liked Songs."
    assert not player.liked


def test_a_like_spotify_doesnt_show_isnt_claimed(player):
    player.works = False
    with pytest.raises(ActionError, match="didn't show that it worked"):
        spotify.do(None, "like")


def test_adding_to_a_playlist_by_its_heard_name(player):
    assert spotify.do(None, "add", "", "gym") == "Added Nights by Frank Ocean to Gym 💪."
    with pytest.raises(ActionError, match="can't find a playlist called"):
        spotify.do(None, "add", "", "opera classics")
    assert player.did == ["Added to Gym 💪"] and not player.menu


def test_whats_next(player):
    assert spotify.do(None, "next") == "Next is Pink + White by Frank Ocean and Beyoncé. Then Ivy by Frank Ocean."
    assert not player.panel


# ---------- what is in front ----------
def front(apps, window, exe, title, addresses=None):
    apps[title] = window
    w = types.SimpleNamespace(id=1, exe=exe, title=title, minimised=False)
    desktop = types.SimpleNamespace(front=lambda: 1, windows=lambda own=False: [w], addresses=lambda windows: addresses or {})
    return MacFrontText(desktop)


def test_a_web_page_is_read_without_its_menus(apps, monkeypatch):
    long = "Elasticity measures how much demand changes when the price does, and it matters to every firm that sets one."
    page = el("AXWebArea", "", el("AXGroup", "", el("AXLink", "Home", text("Home")), sub="AXLandmarkNavigation"),
              el("AXGroup", "", el("AXHeading", "Elasticity", text("Elasticity")), el("AXGroup", "", text(long)), el("AXGroup", "", text(long)), sub="AXLandmarkMain"))
    found = front(apps, el("AXWindow", "Elasticity", page), "chrome.exe", "Elasticity - Google Chrome", {1: "https://example.com/elasticity"}).look()
    assert found.title == "Elasticity" and found.key == "example.com/elasticity?"
    assert [p[1] for p in found.parts] == ["Elasticity", long, long]


def test_a_file_is_read_from_the_disk(apps, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)  # on Windows the path below has no drive letter, so it means the drive this runs on
    f = tmp_path / "My essay.md"
    f.write_text("# Claim\n\nKnowledge needs doubt.", encoding="utf-8")
    window = el("AXWindow", "My essay.md", AXDocument="file://" + quote(f.as_posix().split(":")[-1]))  # as a Mac writes it, also when this runs on Windows
    assert "doubt" in str(front(apps, window, "textedit.exe", "My essay.md").look().parts)
    assert file_of("https://example.com/a.pdf") == "" and file_of("file:///Users/me/An%20essay.pdf") == "/Users/me/An essay.pdf"


def test_the_terminal_isnt_read(apps):
    with pytest.raises(ActionError, match="don't read"):
        front(apps, el("AXWindow", "zsh"), native.exe_of("Terminal"), "zsh").look()


# ---------- saved documents ----------
def test_what_word_has_open(monkeypatch):
    monkeypatch.setattr(native, "running_apps", lambda: [(5, "Microsoft Word", "")])
    monkeypatch.setattr(office, "osa", lambda script, timeout=0: "TOK.docx\tMacintosh HD:Users:me:TOK.docx\tfalse\ttrue\nDocument1\tDocument1\tfalse\tfalse\n")
    a, b = office.MacOffice().open_now()
    assert (a.path, a.changed, a.front) == ("/Users/me/TOK.docx", True, True) and b.path == ""


def test_a_word_that_doesnt_answer(monkeypatch):
    monkeypatch.setattr(native, "running_apps", lambda: [(5, "Microsoft Word", "")])

    def no(*a, **k):
        raise ActionError("macOS didn't answer.")
    monkeypatch.setattr(office, "osa", no)
    o = office.MacOffice()
    assert o.open_now() == [] and o.silent == ["Word"]


# ---------- his own Chrome ----------
def test_a_chrome_with_no_windows_counts_as_closed(monkeypatch, tmp_path):
    ended = []
    c = own_chrome.OwnChrome(tmp_path, chrome="/x/Google Chrome")
    c._window = types.SimpleNamespace(poll=lambda: None, pid=7, terminate=lambda: ended.append(7), wait=lambda s: 0)
    monkeypatch.setattr(own_chrome.sys, "platform", "darwin")
    monkeypatch.setattr(own_chrome, "IS_WINDOWS", False)  # or on Windows it really ends a process
    monkeypatch.setattr(native, "ax_windows", lambda pid: {1: "window"})
    with pytest.raises(own_chrome.ChromeError):
        c._close_window()
    assert not ended
    monkeypatch.setattr(native, "ax_windows", lambda pid: {})
    c._close_window()
    assert ended == [7] and c._window is None


# ---------- health and games ----------
def test_a_chrome_still_closing_isnt_called_open(monkeypatch, tmp_path):
    chrome, tries, running = own_chrome.OwnChrome(tmp_path, chrome="Google Chrome"), [], []
    monkeypatch.setattr(own_chrome, "_main_processes", lambda image: running)
    monkeypatch.setattr(own_chrome.time, "sleep", lambda s: None)
    monkeypatch.setattr(chrome, "_start", lambda *a: SimpleNamespace(poll=lambda: 0))

    def target(p, port_file):
        tries.append(p)
        if len(tries) == 1:
            raise own_chrome.ChromeError(own_chrome.OPEN_ALREADY)
        return "ws://it"
    monkeypatch.setattr(chrome, "_target", target)
    assert chrome._launch()[1] == "ws://it"

    tries.clear()  # a window of his that really is open
    running.append(SimpleNamespace(pid=1, info={"cmdline": ["Google Chrome", f"--user-data-dir={tmp_path}"]}))
    monkeypatch.setattr(own_chrome, "_no_windows", lambda p: False)
    with pytest.raises(own_chrome.ChromeError, match="is open"):
        chrome._launch()
    assert len(tries) == 1


def test_how_hot_a_mac_is(tmp_path):
    h = Health.__new__(Health)
    h.user, h.readings = "Mohammed", types.SimpleNamespace(card=lambda: None, thermal=lambda: 2)
    assert h._heat() == "It's hot, so it's slowing itself down, Mohammed. A Mac doesn't share its temperature in degrees, only how it's coping."


@pytest.mark.parametrize("said, router", [("   gateway: 192.168.1.1\n interface: en0", "192.168.1.1"), ("route: writing to routing socket: not in table", ""), ("  interface: utun4", None)])
def test_a_macs_router(monkeypatch, said, router):
    monkeypatch.setattr(readings, "IS_MAC", True)
    monkeypatch.setattr(readings.subprocess, "run", lambda *a, **k: types.SimpleNamespace(stdout=said, stderr=""))
    assert readings._gateway() == router


def test_games_on_a_mac(apps, monkeypatch):
    monkeypatch.setattr(native, "screens", lambda: [{"full": (0, 0, 1440, 900)}])
    monkeypatch.setattr(mac_games, "_says_game", lambda path: "Chess" in path)
    monkeypatch.setattr(games, "IS_MAC", True)
    apps["Google Chrome"] = el("AXWindow", "YouTube")
    assert games.front_game((), ()) is None and games.running_game((), ()) is None
    apps["Chess"] = el("AXWindow", "Chess")
    assert games.running_game((), ()) == "Chess" and games.front_game((), ()) is None  # it isn't the one in front
    del apps["Google Chrome"]
    assert games.front_game((), ()) == "Chess" and games.front_game((), ("Chess",)) is None
