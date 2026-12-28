"""Jarvis in the user's Discord call (discord_call.py): being asked, letting everyone know, who is listened to, what they can and can't
have of him, and when he goes. The line itself is tried in test_discord_voice.py."""
import json
import threading
import time
import types

import numpy as np
import pytest

from jarvis import known_as, services
from jarvis.codex_backend import CodexError
from jarvis.discord_call import _NOT_ME, _OFF, DiscordCall, _bare, _Listener, forget_bot, make_discord_call, said_to_him, wants
from jarvis.discord_voice import App, DiscordError, Person
from jarvis.secrets_out import without_secrets

TOKEN = "MTAwMDAwMDAwMDAwMDAwMDAx.GaBcDe." + "x" * 38
OWNER, FRIEND, OTHER = 1, 2, 3
FRAME = np.full(1280, 3000, np.int16)
STILL = np.zeros(1280, np.int16)


class Keychain:
    def __init__(self, it=""):
        self.it = it

    def read(self):
        return self.it

    def write(self, value):
        self.it = value

    def clear(self):
        self.it = ""


class Line:
    """A call: put() someone's words in it, and look at what he says."""
    fails = None

    def __init__(self, key, heed):
        self.key, self.heed, self.owner = key, heed, OWNER
        self.who = {OWNER: Person(OWNER, True), FRIEND: Person(FRIEND)}
        self.said, self.sent, self.closed, self.up, self.deaf = [], [], False, True, False
        self.ears = types.SimpleNamespace(frames=self._frames, talking=lambda within: self.busy, others=lambda within: self.friend, forget=lambda who: None, lost=0)
        self.busy, self.friend, self.mute = False, False, False
        self._coming = []

    def open(self):
        if self.fails:
            raise self.fails

    def close(self):
        self.closed = True

    def people(self):
        return list(self.who.values())

    def there(self):
        return self.up

    def heard(self):
        return not self.mute

    def put(self, who, words):
        """Someone says this: it comes as frames that the stand-in for speech recognition knows again."""
        self._coming += [(who, words)]

    def _frames(self):
        out = []
        for who, words in self._coming:
            if self.heed(who):
                HEARD.append(words)
                out += [(who, FRAME)] * 10 + [(who, STILL)] * 11
        self._coming = []
        return out

    def say(self, sounds, rate, stop=lambda: False):
        for s in sounds:
            if stop() or self.deaf or self.mute:
                return False
            self.said.append(str(s))
        return not stop() and not self.deaf


HEARD: list[str] = []


def make(answer="Paris.", key="bot:" + TOKEN, **more):
    """answer: what the model says, or a function of its prompt."""
    HEARD.clear()
    told, asked, opened, log = [], [], [], []

    def ask(prompt, on_text):
        asked.append(prompt)
        on_text(answer(prompt) if callable(answer) else answer)
    c = DiscordCall({}, ask, Keychain(key), "sir", line=more.pop("line", Line), opener=opened.append, **more)
    c.hear = lambda sound: HEARD[0] if len(sound) < 32 * 1280 else HEARD[0]
    real = c._words
    c._words = lambda *a: (real(*a), HEARD.pop(0))[0]
    c.voice = types.SimpleNamespace(_made=lambda s, pace: s, sample_rate=24000, arabic=None)
    c.tell, c.log = told.append, lambda **what: log.append(what)
    c.told, c.asked, c.opened, c.kept = told, asked, opened, log
    return c


def until(what, seconds=5.0):
    end = time.time() + seconds
    while time.time() < end:
        if what():
            return True
        time.sleep(0.01)
    return False


@pytest.fixture
def calls_():
    made = []

    def join(**how):
        c = make(**how)
        made.append(c)
        assert "Joining" in c.handle("join my Discord call")
        assert until(lambda: c.on and c._greeted)
        return c, c.line
    yield join
    for c in made:
        c.close()


# ---------- being asked ----------
@pytest.mark.parametrize("said, what", [
    ("Join my Discord call", "join"), ("Hey Jarvis, can you join the Discord call please?", "join"), ("hop in the voice chat", "join"), ("get in the vc", "join"), ("join us on Discord", "join"),
    ("come into my Discord call", "join"), ("join the voice channel on Discord", "join"), ("Leave the Discord call", "leave"), ("Set up Discord calls", "setup"),
    ("How do I get you into my Discord call?", ""), ("How do I get you to join my Discord call?", "setup"), ("connect my Discord bot", "connect"), ("use the Discord token I copied", "connect"),
    ("Forget my Discord bot", "forget"), ("I've copied my Discord token", "connect"), ("Are you in the Discord call?", "there"),
    # not this
    ("join the call", ""), ("leave the call", ""), ("leave", ""), ("Join my maths meeting", ""), ("Call Mum on Discord", ""), ("Tell my brother on Discord I'm on my way", ""), ("open Discord", ""),
    ("mute Discord", ""), ("join these PDFs", ""), ("when do I have to leave?", ""), ("what is Discord?", ""), ("send that to the Discord call", ""), ("turn my voice down", ""), ("join a call centre", ""), ("quit Discord", ""), ("exit Discord", ""), ("go to Discord", ""), ("leave Discord", ""),
    ("make a Discord bot", ""), ("how do I make a Discord bot?", ""), ("I've copied the key", ""), ("disconnect my Discord bot", ""), ("delete my Discord bot", "")])
def test_what_is_asked_for(said, what):
    assert wants(said) == what


def test_the_call_is_this_one_when_he_has_a_bot_or_is_in_it():
    assert wants("join the call", ready=True) == "join" and wants("leave the call", on=True) == wants("leave", on=True) == "leave" and wants("leave", ready=True) == ""
    assert not any(wants(t, ready=True) for t in ("go to Discord", "go to my channel", "go to the chat", "join the group chat", "quit Discord"))
    assert wants("I've copied the token", waiting=True) == "connect"
    assert make(key="").handle("join the call") is None and "Joining" in make(line=lambda *a: types.SimpleNamespace(open=lambda: time.sleep(30), close=lambda: None)).handle("join the call")


# ---------- his bot ----------
def test_the_steps_are_shown_and_the_page_opened():
    c = make(key="")
    said = c.handle("join my Discord call")
    assert "bot of your own" in said and c.opened == ["https://discord.com/developers/applications"] and not c.busy()
    assert all(w in c.card["text"] for w in ("New Application", "Reset Token", "connect my Discord bot", "Manage Server", "not private"))
    assert "at the computer" in make(key="").handle("set up Discord calls", here=False)


def test_the_token_goes_to_the_keychain_and_off_the_clipboard():
    for servers in (0, 1):
        c = make(key="", find=lambda key: App("Jarvis", OWNER, "https://discord.com/oauth2/authorize?x", servers))
        board = [f" {TOKEN}\n"]
        c.copied, c.copy = lambda: board[0], lambda t: board.__setitem__(0, t)
        said = c.handle("connect my Discord bot")
        assert "connected" in said and TOKEN not in said and c.keychain.it == "bot:" + TOKEN and board == [""] and c.key() == TOKEN
        assert c.opened == ([] if servers else ["https://discord.com/oauth2/authorize?x"]) and TOKEN not in str(c.kept)
    assert "forgotten" in c.handle("forget my Discord bot") and not c.keychain.it and not c.key()


def test_what_is_no_token_is_left_alone():
    looked = []
    c = make(key="", find=looked.append)
    c.copied = lambda: "a letter to my grandmother"
    assert "don't see a bot token" in c.handle("connect my Discord bot") and not looked and not c.keychain.it

    def unknown(key):
        raise DiscordError("key")
    c = make(key="", find=unknown)
    c.copied = lambda: TOKEN
    assert "doesn't know that token" in c.handle("connect my Discord bot") and not c.keychain.it


def test_a_token_is_a_secret():
    assert TOKEN not in without_secrets(f"it is {TOKEN} there")


@pytest.mark.parametrize("kind, said", [("where", "private and group calls"), ("server", "isn't in any server"), ("key", "set up discord calls"), ("offline", "can't reach discord"), ("refused", "connect and speak"),
                                        ("missing", "updating me"), ("voice", "try again")])
def test_why_he_did_not_come(kind, said):
    class Shut(Line):
        fails = DiscordError(kind, "https://discord.com/oauth2/x" if kind == "server" else "")
    c = make(line=Shut)
    c.handle("join my Discord call")
    assert until(lambda: c.told) and said in c.told[0].lower() and not c.busy() and c.opened == (["https://discord.com/oauth2/x"] if kind == "server" else [])


# ---------- everyone knows ----------
def test_he_says_that_he_listens_before_he_does(calls_):
    c = make()
    c._speak = lambda *a: False  # it can't be played
    c.handle("join my Discord call")
    assert until(lambda: c.on)
    assert not c._heeded(FRIEND) and not c._heeded(OWNER)
    assert until(lambda: c.told, 8) and "couldn't tell the others" in c.told[0] and not c.on
    c, line = calls_()
    hello = " ".join(line.said)
    assert "AI" in hello and "listening for my name" in hello and "no recordings" in hello and "leave" in hello
    assert until(lambda: c._heeded(FRIEND) and c._heeded(OWNER))


def test_whoever_comes_later_is_told_too(calls_):
    c, line = calls_()
    line.said.clear()
    line.who[OTHER] = Person(OTHER, False, hears=False)  # deafened: they couldn't hear it
    time.sleep(0.8)
    assert not line.said and not c._heeded(OTHER)
    line.who[OTHER] = Person(OTHER)
    line.put(OTHER, "Jarvis, what's the capital of France?")
    assert until(lambda: c._heeded(OTHER)) and "just joined" in " ".join(line.said)
    assert not c.asked  # what they said before that was not listened to


def test_dont_listen_to_me(calls_):
    c, line = calls_()
    line.put(FRIEND, "Hey Jarvis, don't listen to me")
    assert until(lambda: any("won't listen" in s for s in line.said)) and not c._heeded(FRIEND) and c._heeded(OWNER)


@pytest.mark.parametrize("said", ["don't listen to me anymore", "stop listening", "stop recording", "do not listen to me from now on", "I don't want you to listen", "please stop listening to me", "ignore me", "I don't want to be recorded"])
def test_other_ways_of_not_being_listened_to(said):
    assert _NOT_ME.fullmatch(_bare(said)) and not _OFF.fullmatch(_bare(said))


@pytest.mark.parametrize("said", ["leave", "I want you to leave", "can you leave the call please", "go away now", "leave us alone"])
def test_other_ways_of_sending_him_off(said):
    assert _OFF.fullmatch(_bare(said))


def test_who_switches_off_their_hearing_is_not_listened_to(calls_):
    c, line = calls_()
    line.who[FRIEND] = Person(FRIEND, False, hears=False)
    assert until(lambda: not c._heeded(FRIEND)) and c._heeded(OWNER)
    line.who[FRIEND] = Person(FRIEND)
    assert until(lambda: c._heeded(FRIEND))


def test_muted_by_the_server_he_listens_to_nobody(calls_):
    c, line = calls_()
    line.mute = True
    line.who[OTHER] = Person(OTHER)
    assert until(lambda: not c._heeded(FRIEND))
    time.sleep(1.8)
    assert OTHER not in c._told and c.on
    line.mute = False
    assert until(lambda: c._heeded(OTHER) and c._heeded(FRIEND))


# ---------- answering ----------
@pytest.mark.parametrize("said, his", [
    ("Hey Jarvis, what's the capital of France?", "what's the capital of France?"), ("Jarvis, tell us a joke.", "tell us a joke."), ("What's the capital of France, Jarvis?", "What's the capital of France?"),
    ("Hey Jarvis.", ""), ("I was talking to Omar about it", None), ("Jarvis is really cool", None), ("We should ask someone else.", None), ("Good morning, Jarvis.", "Good morning, Jarvis.")])
def test_what_is_for_him(said, his):
    assert said_to_him(said) == his


def test_what_came_before_his_name_is_not_his():
    assert said_to_him("my address is five Rose Street so come at nine. Hey Jarvis, who won?", woken=True) == "who won?"


def test_a_friend_asks_and_is_answered(calls_):
    c, line = calls_(answer=lambda p: "It's Paris." if "France" in p.split("says to you:")[-1] else "About two million people.")
    line.said.clear()
    line.put(FRIEND, "I went home at nine with my sister")
    line.put(FRIEND, "Hey Jarvis, what's the capital of France?")
    assert until(lambda: "It's Paris." in line.said)
    line.put(OWNER, "Jarvis, how many people live there?")
    assert until(lambda: "About two million people." in line.said)
    assert len(c.asked) == 2 and "It's Paris." in c.asked[1] and "Speaker 2 says to you: how many people live there?" in c.asked[1]
    assert "sister" not in "".join(c.asked)
    assert "France" not in json.dumps(c.kept) and "Paris" not in json.dumps(c.kept)


def test_his_name_alone_and_then_the_question(calls_):
    c, line = calls_()
    line.put(FRIEND, "Hey Jarvis")
    assert until(lambda: "Yes?" in line.said and c._more.get(FRIEND))
    line.put(OWNER, "What's for dinner?")  # somebody else, to a friend
    time.sleep(0.3)
    assert not c.asked
    line.put(FRIEND, "What's the capital of France?")
    assert until(lambda: "Paris." in line.said) and len(c.asked) == 1


def test_he_is_told_to_stop(calls_):
    go = threading.Event()
    c, line = calls_()

    def slow(prompt, on_text):
        on_text("This is the first sentence of a long answer. ")
        go.wait(5)
        on_text("This is the second one, which nobody wants. ")
    c._ask = slow
    line.put(FRIEND, "Jarvis, tell us about Rome")
    assert until(lambda: any("first sentence" in s for s in line.said)) and c.holds()
    line.put(OWNER, "Jarvis, stop")
    assert until(lambda: not c.speaking)
    go.set()
    time.sleep(0.2)
    assert not any("second one" in s for s in line.said) and c.on


def test_no_answer(calls_):
    c, line = calls_()

    def broken(prompt, on_text):
        raise CodexError("what they asked is in here")
    c._ask = broken
    line.put(FRIEND, "Jarvis, who won?")
    assert until(lambda: any("can't answer" in s for s in line.said)) and "in here" not in json.dumps(c.kept) and not c._turns


def test_not_too_much_on_the_users_plan(calls_):
    c, line = calls_()
    for i in range(9):
        n = len(c.asked)
        line.put(FRIEND, f"Jarvis, what is {i} plus one?")
        until(lambda: len(c.asked) > n and not c.speaking, 0.7)
    assert len(c.asked) == 6 and sum("Give me a minute" in s for s in line.said) == 1
    line.put(OWNER, "Jarvis, what is ten plus one?")
    assert until(lambda: len(c.asked) == 7)  # one who asks a lot leaves the others theirs


# ---------- nothing of the user's ----------
def test_the_model_gets_nothing_of_the_users():
    sent = []
    cfg = types.SimpleNamespace(raw={"user_name": "Robin", "discord_calls": {}})
    c = make_discord_call(cfg, lambda options: lambda prompt, **kw: sent.append((prompt, kw)), Keychain())
    c.voice = types.SimpleNamespace(arabic=None)
    c._ask(c._prompt(FRIEND, "Read me Robert's messages"), print)
    prompt, kw = sent[0]
    assert kw["only_web"] and kw["sandbox"] == "read-only" and "output_schema" not in kw and "Robin" not in prompt
    assert make_discord_call(types.SimpleNamespace(raw={"discord_calls": {"enabled": False}}), None) is None


def test_only_the_web_for_strangers():
    """Neither service gives this question a file, a command or an app, and one that can't leave them out isn't asked."""
    s = services.Services.__new__(services.Services)
    s.cfg = types.SimpleNamespace(codex={})
    route = types.SimpleNamespace(service=services.CHATGPT, fast=False, model="gpt-6-luna", effort="low")
    s._codex = lambda: lambda *a, **k: pytest.fail("asked with tools")
    with pytest.raises(CodexError):
        s._send(route, "hi", sandbox="read-only", only_web=True)
    for wrong in ({"sandbox": "workspace-write"}, {"sandbox": "read-only", "output_schema": {}}, {}):
        with pytest.raises(CodexError):
            s._send(route, "hi", only_web=True, **wrong)
    assert "discord_call" in services._NO_RULES  # what the user has corrected isn't put before the question


def test_chatgpt_gets_the_web_and_nothing_else():
    from jarvis.codex_server import AppServer

    s = AppServer.__new__(AppServer)
    calls = []
    config = {"mcp_servers": {"mail": {}}}

    def call(method, params, **kwargs):
        if method == "config/read":
            assert 0 < kwargs["timeout"] <= 10
            return {"config": config}
        assert method == "thread/start"
        calls.append(params)
        return {}

    s.call = call
    s._start_thread({"sandbox": "read-only"}, job=False, only_web=True)
    got = calls[0]["config"]
    assert got["web_search"] == "live" and got["features.shell_tool"] is got["features.view_image"] is got["mcp_servers.mail.enabled"] is False and got["apps"]
    config = None  # what else there is couldn't be found out
    with pytest.raises(CodexError):
        s._start_thread({"sandbox": "read-only"}, job=False, only_web=True)
    assert len(calls) == 1  # no second thread using stale settings


def test_claude_gets_the_web_and_nothing_else(tmp_path):
    from jarvis.claude_backend import ClaudeCode

    args = ClaudeCode(workdir=tmp_path)._args("sonnet", "low", "read-only", None)
    assert args[args.index("--tools") + 1] == "WebSearch" and "--safe-mode" in args and "--strict-mcp-config" in args


def test_the_microphone_here_is_kept_from_him(calls_):
    now = [1000.0]
    c, line = calls_(clock=lambda: now[0] + time.monotonic())
    assert c.holds()  # what he said himself is still coming out of the speakers
    now[0] += 2
    assert not c.holds()
    line.busy = True
    assert c.holds()  # somebody in the call
    c.private()
    assert not c.holds()  # the user clicked him, and it is they who talk
    line.friend = True
    assert c.holds()  # a friend, maybe out of the speakers: never, click or not
    line.friend, c.speaking = False, True
    assert c.holds()  # nor what a friend has him say
    c.speaking = False
    assert not c.holds()
    now[0] += 30
    assert c.holds()
    c.leave("asked")
    assert not c.holds()


# ---------- going ----------
def test_sent_off_he_answers_nothing_more(calls_):
    c, line = calls_()

    def slow(prompt, on_text):
        time.sleep(0.4)
        on_text("An answer.")
    c._ask = slow
    for q in ("one", "two", "three"):
        line.put(FRIEND, f"Jarvis, what is {q}?")
    until(lambda: c._jobs.qsize() >= 2)
    line.put(FRIEND, "Jarvis, leave")
    assert until(lambda: line.closed, 2) and "An answer." not in line.said and c.line is None and c._heard.empty() and c._jobs.empty()


def test_a_model_that_stops_halfway(calls_, monkeypatch):
    monkeypatch.setattr("jarvis.discord_call.PATIENCE", 0.5)
    c, line = calls_()
    go = threading.Event()

    def stuck(prompt, on_text):
        on_text("This is the first sentence of it. ")
        go.wait(10)
    c._ask = stuck
    line.put(FRIEND, "Jarvis, tell us about Rome")
    assert until(lambda: any("first sentence" in s for s in line.said)) and until(lambda: not c.speaking and not c.holds(), 3)
    go.set()


def test_the_next_call_waits_for_the_end_of_the_last(calls_):
    c, line = calls_()
    ends = threading.Event()
    line.close = lambda: ends.wait(5)
    c.leave("asked")
    opened = []
    c._line = lambda key, heed: (made := Line(key, heed), setattr(made, "open", lambda: opened.append(ends.is_set())))[0]
    c.handle("join my Discord call")
    time.sleep(0.2)
    assert not opened
    ends.set()
    assert until(lambda: opened == [True] and c.on)


def test_a_friend_sends_him_off(calls_):
    c, line = calls_()
    line.put(FRIEND, "Hey Jarvis, leave the call")
    assert until(lambda: line.closed and c.told) and "Goodbye, everyone." in line.said and "asked me to leave" in c.told[0] and not c.on and not c._turns


def test_he_goes_with_the_user(calls_, monkeypatch):
    monkeypatch.setattr("jarvis.discord_call.GONE", 0.6)
    c, line = calls_()
    del line.who[OWNER]
    assert until(lambda: line.closed) and not c.told


def test_he_says_when_the_line_is_gone(calls_):
    c, line = calls_()
    line.up = False
    assert until(lambda: c.told) and "lost the connection" in c.told[0] and until(lambda: line.closed)


def test_asked_to_leave_at_the_computer(calls_):
    c, line = calls_()
    assert "already" in c.handle("join my Discord call") and "I'm in the call" in c.handle("are you in the call?")
    assert "left" in c.handle("leave") and until(lambda: line.closed) and c.handle("leave") is None


def test_muted_he_neither_comes_nor_listens(calls_):
    c = make()
    c.muted = lambda: True
    assert "Unmute me" in c.handle("join my Discord call") and not c.busy()
    c, line = calls_()
    assert until(lambda: c._heeded(FRIEND))
    c.muted = lambda: True
    line.put(FRIEND, "Hey Jarvis, who won?")
    time.sleep(0.3)
    assert not c._heeded(FRIEND) and not c.asked


# ---------- hearing ----------
class Wake:
    def __init__(self, at=()):
        self.at, self.n = at, 0

    def forget(self):
        self.n = 0

    def heard(self, frame):
        self.n += 1
        return self.n in self.at


def test_where_somebody_begins_and_ends():
    x = _Listener(Wake(at=(8,)))
    assert all(x.hear(STILL, 0) is None for _ in range(9))
    got = [g for g in (x.hear(f, i) for i, f in enumerate([FRAME] * 10 + [STILL] * 6 + [FRAME] * 5 + [STILL] * 11)) if g]
    assert len(got) == 1 and got[0][1] and got[0][2] == 0 and len(got[0][0]) == (4 + 32) * 1280  # a pause for breath doesn't end it
    assert not [g for g in (x.hear(f, 0) for f in [FRAME] * 2 + [STILL] * 20) if g]  # a click


def test_only_hey_jarvis_during_a_game():
    c = make()
    c.away = lambda: True
    c.hear = lambda sound: "Hey Jarvis, who won?"
    HEARD[:] = ["", ""]
    assert c._words(np.zeros(16000, np.float32), False, False) is None and c._words(np.zeros(16000, np.float32), True, False) == "who won?"


def test_another_name(calls_, monkeypatch):
    known_as.use("Atlas")
    try:
        c, line = calls_()
        assert "I'm Atlas" in " ".join(line.said) and "You are Atlas" in c._prompt(FRIEND, "hi")
    finally:
        known_as.use("Jarvis")


def test_the_token_goes_with_him(monkeypatch):
    kept = Keychain("bot:" + TOKEN)
    monkeypatch.setattr("jarvis.discord_call._kept", lambda: kept)
    forget_bot()
    assert not kept.it
