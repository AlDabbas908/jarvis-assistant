"""The phone as a trackpad and keyboard: who may, how it is turned on and ended, and what it is kept out of. No real mouse, keyboard or Tailscale."""
import hashlib
import json
import struct
import threading
import time
import types

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.hashes import SHA256
from test_hud import CFG, _post
from test_phone import NAME, Card, ask, code_of, connected, line

from jarvis import phone_remote as pr
from jarvis.actions.pc import ActionError
from jarvis.hud import Hud
from jarvis.phone_hands import WindowsHands, absolute, split
from jarvis.phone_remote import Remote, b64, combo_of, make_remote, unb64


class Pretend:
    """A mouse and keyboard that only write down what they were asked."""

    def __init__(self):
        self.done, self.at, self.esc, self.wrong = [], "notepad.exe", False, None

    def program(self, under):
        return self.at

    def escaped(self):
        was, self.esc = self.esc, False
        return was

    def __getattr__(self, name):
        def do(*args):
            if self.wrong:
                raise self.wrong
            self.done.append((name, *args))
        return do


class Pass:
    """A phone's passkey."""

    def __init__(self, host=NAME, port=None, flags=0b101, origin=None):
        self.key, self.host, self.flags, self.origin = ec.generate_private_key(ec.SECP256R1()), host, flags, origin or f"https://{host}:{port}"
        self.id = b64(b"credential-1")

    def _said(self, kind, challenge, **more):
        return json.dumps({"type": kind, "challenge": challenge, "origin": self.origin, "crossOrigin": False, **more}).encode()

    def _auth(self):
        return hashlib.sha256(self.host.encode()).digest() + bytes([self.flags]) + struct.pack(">I", 0)

    def make(self, challenge):
        der = self.key.public_key().public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)
        return {"do": "make", "client": b64(self._said("webauthn.create", challenge)), "auth": b64(self._auth() + b"\0" * 20), "key": b64(der), "id": self.id}

    def open(self, challenge, **more):
        client, auth = self._said("webauthn.get", challenge, **more), self._auth()
        return {"do": "open", "client": b64(client), "auth": b64(auth), "sig": b64(self.key.sign(auth + hashlib.sha256(client).digest(), ec.ECDSA(SHA256())))}


class Shown(Card):
    def forget_card(self, key):
        if self.card and self.card.get("key") == key:
            self.card = None


class Strip:
    says = ""

    def point(self, box, words):
        self.says = words

    def unpoint(self):
        self.says = ""


@pytest.fixture
def its(tmp_path):
    p = line(tmp_path)
    p.stage = Shown()
    key = connected(p)
    p.stage.card = None
    clock = types.SimpleNamespace(now=1000.0)
    remote = Remote(p, Pretend(), clock=lambda: clock.now, strip=Strip(), idle=lambda: 0.0)
    remote.stage, p.remote = p.stage, remote
    remote.pc = types.SimpleNamespace(volume=lambda how, n=0: remote.hands.done.append(("volume", how)), volume_now=lambda: (40, False), media=lambda what: remote.hands.done.append(("media", what)))

    def page(do, _key=key, **more):
        status, body, _ = ask(p, "POST", "/api/remote", {"do": do, **more}, **_key)
        return json.loads(body) if status == 200 else status

    def code():
        return code_of(p).replace(" ", "")

    def unlocked():
        """A phone that may, with the mouse in its hands: (its passkey, the session)."""
        assert "display" in remote.handle("use my phone as a remote")
        passkey = Pass(port=p.port)
        got = page("allow", code=code())
        got = page("make", **{k: v for k, v in passkey.make(got["make"]).items() if k != "do"})
        assert got["ok"]
        return passkey, got["s"]

    def opened(passkey, **more):
        return page(**passkey.open(page("look")["sign"], **more))
    n = [0]

    def hands(s, *acts):
        n[0] += 1
        return page("hands", s=s, n=n[0], acts=list(acts))
    yield types.SimpleNamespace(phone=p, key=key, remote=remote, hands=remote.hands, page=page, code=code, unlocked=unlocked, opened=opened, act=hands, clock=clock)
    remote.end("the test is over")
    p.close()


CLICK = {"do": "click", "which": "left"}


# ---------- turning it on ----------
def test_a_connected_phone_is_not_enough(its):
    assert its.page("look")["may"] is False and "sign" not in its.page("look")
    assert its.act("anything", CLICK) == {"on": False, "note": ""}
    assert "at the computer" in its.page("code")["note"] and its.phone.stage.card is None
    assert not its.page("without")["ok"] and not its.page("allow", code="123456")["ok"]
    its.remote.handle("use my phone as a remote")
    assert not its.page("without")["ok"] and not its.page(**Pass(port=its.phone.port).make("aaaa"))["ok"]  # the code is what counts
    assert its.hands.done == [] and its.remote.on is None


def test_it_is_only_turned_on_by_the_user_at_the_computer(its):
    for how in ({"here": False}, {"here": False, "on_phone": True}, {"here": True, "on_phone": True}):
        assert its.remote.handle("use my phone as a remote", **how) and its.phone.stage.card is None


def test_the_code_then_a_passkey(its, tmp_path):
    passkey, s = its.unlocked()
    assert its.phone.stage.card is None and its.remote.strip.says.startswith("Your ")
    assert its.act(s, {"do": "move", "x": 5, "y": -3}, CLICK) == {"on": True} and its.hands.done == [("move", 5.0, -3.0, False), ("click", "left")]
    kept = json.loads((tmp_path / "phone.json").read_text())
    assert "private" not in str(kept).lower() and b64(passkey.key.private_numbers().private_value.to_bytes(32, "big")) not in str(kept)


def test_each_time_after_that_its_owner_is_asked_for(its):
    passkey, s = its.unlocked()
    its.page("close", s=s)
    assert its.act(s, CLICK)["on"] is False
    again = its.opened(passkey)["s"]
    assert again != s and its.act(again, CLICK)["on"]


def test_the_code_is_a_strangers_guess_five_times_only(its):
    its.remote.handle("use my phone as a remote")
    right = its.code()
    for _ in range(pr.CODE_TRIES):
        assert not its.page("allow", code="000000" if right != "000000" else "111111")["ok"]
    assert its.phone.stage.card is None and not its.page("allow", code=right)["ok"]


def test_the_code_runs_out_and_works_once(its):
    its.remote.handle("use my phone as a remote")
    old = its.code()
    its.clock.now += pr.CODE_SECONDS + 1
    assert not its.page("allow", code=old)["ok"]
    its.remote.handle("use my phone as a remote")
    new = its.code()
    assert its.page("allow", code=new)["ok"] and not its.page("allow", code=new)["ok"]


def test_the_code_never_reaches_a_phone(its):
    its.remote.handle("use my phone as a remote")
    card = its.phone.stage.card
    assert card["private"] and its.phone._to_show(card) is None
    ask(its.phone, "POST", "/api/say", {"text": "what's on my screen?"}, **its.key)  # the answer could have it in it
    assert its.phone.stage.card is None and its.remote._code is None and its.remote.strip.says == ""


def test_no_code_while_a_phone_is_being_answered(its):
    with its.phone._turn:
        assert "busy" in its.remote.handle("use my phone as a remote")
    assert its.phone.stage.card is None


def test_a_phone_without_passkeys_needs_a_new_code_each_time(its):
    its.remote.handle("use my phone as a remote")
    assert its.page("allow", code=its.code())["make"]
    s = its.page("without")["s"]
    its.page("close", s=s)
    assert "id" not in its.page("look") and not its.page("allow", code="123456")["ok"]
    its.clock.now += 60
    assert its.page("code") == {"ok": True}
    assert its.act(its.page("allow", code=its.code())["s"], CLICK)["on"]


def by_code(its):
    """A phone without passkeys that may, and isn't using it now."""
    its.remote.handle("use my phone as a remote")
    its.page("allow", code=its.code())
    its.page("close", s=its.page("without")["s"])


def test_with_a_passkey_no_code_is_a_way_round_it(its):
    _, s = its.unlocked()
    its.page("close", s=s)
    its.clock.now += 60
    assert not its.page("code")["ok"] and its.phone.stage.card is None
    its.remote.handle("use my phone as a remote")  # at the computer it can be set up anew, and then with a passkey again
    got = its.page("allow", code=its.code())
    assert got["make"] and "s" not in got and its.remote.on is None


def test_guessing_goes_on_over_no_more_codes(its):
    by_code(its)
    for _ in range(pr.CODE_TRIES):
        its.clock.now += 60
        assert its.page("code")["ok"]
        its.page("allow", code="000000" if its.code() != "000000" else "111111")
    its.clock.now += 60
    assert not its.page("code")["ok"]
    its.remote.handle("use my phone as a remote")
    assert its.page("allow", code=its.code())["ok"]


def test_a_code_one_phone_asked_for_is_not_for_another(its):
    by_code(its)
    other = connected(its.phone)
    its.clock.now += 60
    assert its.page("code")["ok"]
    assert not its.page("allow", other, code=its.code())["ok"]


@pytest.mark.parametrize("wrong", [{"host": "evil.example.com"}, {"flags": 0b001}, {"flags": 0b100}, {"origin": "https://evil.example.com"}, {"origin": f"http://{NAME}"}])
def test_a_passkey_that_isnt_quite_right(its, wrong):
    passkey, s = its.unlocked()
    its.page("close", s=s)
    bad = Pass(**{"port": its.phone.port, **wrong})
    bad.key = passkey.key
    if "host" in wrong:
        bad.origin = passkey.origin
    assert not its.opened(bad)["ok"] and its.remote.on is None


def test_another_key_an_old_answer_or_another_kind(its):
    passkey, s = its.unlocked()
    its.page("close", s=s)
    assert not its.opened(Pass(port=its.phone.port))["ok"]
    good = passkey.open(its.page("look")["sign"])
    assert its.page(**good)["ok"]
    assert not its.page(**good)["ok"]  # once
    late = passkey.open(its.page("look")["sign"])
    its.clock.now += pr.ASK_SECONDS + 1
    assert not its.page(**late)["ok"]
    assert not its.opened(passkey, crossOrigin=True)["ok"] and not its.opened(passkey, type="webauthn.create")["ok"]
    for junk in ({"client": "!!"}, {"client": 5}, {"auth": ""}, {"sig": "aaaa"}, {"client": b64(b"[]")}):
        assert not its.page(**{**passkey.open(its.page("look")["sign"]), **junk})["ok"]


def test_one_phones_passkey_does_nothing_for_another(its):
    passkey, s = its.unlocked()
    other = connected(its.phone)
    assert its.page("look", other)["may"] is False
    assert not its.page(_key=other, **passkey.open(its.page("look")["sign"]))["ok"]
    assert its.page("hands", other, s=s, n=99, acts=[CLICK]) == {"on": False, "note": ""} and its.hands.done == []


def test_the_key_of_a_button_is_never_enough(its):
    _, s = its.unlocked()
    its.phone.phones[-1]["button"] = True
    status, _, _ = ask(its.phone, "POST", "/api/remote", {"do": "hands", "s": s, "n": 5, "acts": [CLICK]}, **its.key)
    assert status != 200 and its.hands.done == []


# ---------- how it ends ----------
def ended(its):
    end = time.monotonic() + 3
    while its.remote.on and time.monotonic() < end:
        time.sleep(0.02)
    return its.remote.on is None


def test_esc_at_the_computer_ends_it(its):
    _, s = its.unlocked()
    time.sleep(0.1)
    its.hands.esc = True
    assert ended(its) and "Esc" in its.act(s, CLICK)["note"] and its.hands.done == []


def test_its_own_esc_doesnt_but_hides_no_real_one(its):
    _, s = its.unlocked()
    press = its.hands.__getattr__("key")
    its.hands.key = lambda combo: (press(combo), setattr(its.hands, "esc", True))
    esc = {"do": "key", "key": "esc", "mods": []}
    assert its.act(s, esc, esc) == {"on": True}
    time.sleep(0.2)
    assert its.remote.on and its.hands.done == [("key", "esc")] * 2
    with its.remote._esc:  # it was pressed just before, and _watch hasn't seen it
        its.hands.esc = True
        at = threading.Thread(target=its.act, args=(s, esc))
        at.start()
    assert ended(its)
    at.join()


@pytest.mark.parametrize("away,after", [(False, pr.IDLE + 1), (True, pr.PUT_AWAY + 1)])
def test_it_ends_by_itself(its, away, after):
    _, s = its.unlocked()
    its.act(s, CLICK)
    if away:
        its.page("away", s=s)
    its.clock.now += after
    assert ended(its) and its.act(s, CLICK)["on"] is False


@pytest.mark.parametrize("say,left", [("stop the remote", True), ("don't let my phone control my computer any more", False), ("remove the remote", False)])
def test_it_is_ended_by_asking(its, say, left):
    _, s = its.unlocked()
    assert its.remote.handle(say, here=False)
    assert its.act(s, CLICK)["on"] is False and its.page("look")["may"] is left


def test_disconnecting_the_phone_ends_it(its):
    _, s = its.unlocked()
    its.phone.handle("disconnect my phone")
    assert ended(its) and "error" in its.remote.ask("any", {"do": "hands", "s": s, "n": 50, "acts": [CLICK]}) and its.hands.done == []


def test_a_held_button_is_let_go(its):
    _, s = its.unlocked()
    its.act(s, {"do": "down", "which": "left"})
    its.clock.now += pr.LET_GO + 0.1
    time.sleep(0.3)
    assert its.hands.done == [("button", "left", True), ("button", "left", False)]
    its.act(s, {"do": "down", "which": "left"})
    its.page("close", s=s)
    assert its.hands.done[-1] == ("button", "left", False)


# ---------- what it is kept out of ----------
def test_never_while_guarding_locked_or_in_a_guarded_game(its):
    passkey, s = its.unlocked()
    for name, on in (("locked", lambda: True), ("game", lambda: "Fortnite")):
        was = getattr(its.remote, name)
        setattr(its.remote, name, on)
        assert its.act(s, CLICK)["note"] and its.hands.done == [] and its.page("look")["why"] and "sign" not in its.page("look")
        assert not its.page("code")["ok"]
        setattr(its.remote, name, was)
    its.remote.guard = types.SimpleNamespace(on=True)
    assert its.act(s, CLICK).get("note") or its.act(s, CLICK)["on"] is False
    assert ended(its) and its.hands.done == []
    assert "guarding" in its.remote.handle("use my phone as a remote")


@pytest.mark.parametrize("program", ["powershell.exe", "WindowsTerminal.exe", "cmd.exe", "1Password.exe"])
def test_terminals_and_password_managers(its, program):
    _, s = its.unlocked()
    its.hands.at = program
    for a in (CLICK, {"do": "down", "which": "left"}, {"do": "text", "text": "hi"}, {"do": "key", "key": "enter", "mods": []}):
        assert "terminals" in its.act(s, a)["note"]
    assert its.hands.done == []


def test_which_keys_there_are():
    assert combo_of({"key": "T", "mods": ["shift", "ctrl"]}) == "ctrl+shift+t" and combo_of({"key": "win"}) == "win"
    for bad in ({"key": "volume_up"}, {"key": "ctrl"}, {"key": "a", "mods": ["hyper"]}, {"key": 3}, {"key": "é"}, {"key": "a", "mods": "ctrl"}, {}):
        with pytest.raises(ValueError):
            combo_of(bad)
    for key in "rxhu":
        with pytest.raises(ActionError):
            combo_of({"key": key, "mods": ["win"]})


def test_no_command_lines_not_even_letter_by_letter(its):
    _, s = its.unlocked()
    for c in "cmd /c":
        got = its.act(s, {"do": "text", "text": c})
    assert "command lines" in got["note"] and "command lines" in its.act(s, {"do": "text", "text": "hi\npowershell -c x"})["note"]
    its.act(s, {"do": "key", "key": "enter", "mods": []})
    assert its.act(s, {"do": "text", "text": "the red -ish cat"}) == {"on": True}


def test_what_a_page_may_not_send(its):
    _, s = its.unlocked()
    for a in ({"do": "move", "x": "5", "y": 0}, {"do": "move", "x": True, "y": 0}, {"do": "text", "text": "a" * 501}, {"do": "click", "which": "middle"}, {"do": "run"}, "x", {"do": "move", "x": 1e400, "y": 0}):
        assert its.act(s, a) == 400
    assert its.page("hands", s=s, n=900, acts=[CLICK] * 61) == 400 and its.page("nonsense") == 400
    assert its.hands.done == []


def test_nothing_is_done_twice_or_late(its):
    _, s = its.unlocked()
    assert its.page("hands", s=s, n=7, acts=[CLICK])["on"] and its.page("hands", s=s, n=7, acts=[CLICK])["on"] and its.page("hands", s=s, n=6, acts=[CLICK])["on"]
    assert its.hands.done == [("click", "left")]


def test_words_go_as_they_are(its):
    _, s = its.unlocked()
    its.act(s, {"do": "text", "text": "Café \x07مرحبا 😀" + "a" * 30})
    assert "".join(w for _, w in its.hands.done) == "Café مرحبا 😀" + "a" * 30


def test_what_the_computer_doesnt_take_is_said(its):
    _, s = its.unlocked()
    its.hands.wrong = OSError("no")
    assert its.act(s, CLICK) == {"on": True, "note": pr.ONLY_THERE}


# ---------- it isn't the user at the computer ----------
def test_after_the_remote_the_last_hand_was_not_here(its):
    assert not its.remote.at_it()
    _, s = its.unlocked()
    its.act(s, CLICK)
    assert its.remote.at_it()
    its.remote.idle = lambda: 5.0
    assert its.remote.at_it()  # all the while it is open
    its.remote.idle = lambda: 0.0
    its.page("close", s=s)
    assert its.remote.at_it()  # however it ended
    its.remote.acted = time.monotonic() - 60
    its.remote.idle = lambda: 5.0  # touched here since
    assert not its.remote.at_it()
    its.remote.idle = lambda: None  # it can't be told
    assert its.remote.at_it()
    assert its.phone.used_at


def test_nobody_is_taken_to_be_here_because_of_it(its, monkeypatch):
    from jarvis import headsup, own_hand

    monkeypatch.setattr(own_hand, "phone", float("-inf"))
    monkeypatch.setattr(headsup, "input_seconds", lambda unknown=0.0: 0.0)
    assert headsup.idle_seconds() == 0.0
    its.remote.idle = lambda: 900.0  # nobody has been here for a quarter of an hour
    _, s = its.unlocked()
    its.act(s, CLICK)
    assert headsup.idle_seconds() >= 899
    monkeypatch.setattr(headsup, "input_seconds", lambda unknown=0.0: None)
    assert headsup.idle_seconds(None) is None
    monkeypatch.setattr(own_hand, "phone", time.monotonic() - 60)
    monkeypatch.setattr(headsup, "input_seconds", lambda unknown=0.0: 5.0)
    assert headsup.idle_seconds() == 5.0


def test_a_lost_request_lets_go(its):
    _, s = its.unlocked()
    its.page("hands", s=s, n=100, acts=[{"do": "down", "which": "left"}])
    its.page("hands", s=s, n=102, acts=[{"do": "move", "x": 5, "y": 5}])
    assert its.hands.done == [("button", "left", True), ("button", "left", False), ("move", 5.0, 5.0, False)]


def test_a_new_code_never_hides_that_it_is_in_use(its):
    _, s = its.unlocked()
    assert not its.remote.new_code("") and "mouse and keyboard" in its.remote.strip.says


def test_his_own_window_takes_nothing_from_it(its):
    asked = []
    hud = Hud(CFG, port=0)
    hud.brain, hud.on_ask = types.SimpleNamespace(remote=its.remote, guard=None), asked.append
    hud.start(open_window=False)
    try:
        _, s = its.unlocked()
        its.act(s, CLICK)
        for path in ("/api/ask", "/api/settings", "/api/known", "/api/helpers", "/api/thread", "/api/gadget", "/api/needs", "/api/mute", "/api/talk"):
            assert _post(hud, path, {"text": "yes"}) == 409, path
        assert "own window" in its.act(s, CLICK)["note"]
        assert asked == []
        assert _post(hud, "/api/remote", {}) == 200 and its.remote.on is None
    finally:
        hud.stop()


# ---------- what plays ----------
def test_what_plays_needs_only_a_connected_phone(its):
    assert its.page("media", what="up") == {"ok": True, "level": 40, "muted": False} and its.page("media", what="next") == {"ok": True}
    assert its.hands.done == [("volume", "up"), ("media", "next")] and its.page("media", what="shutdown") == 400


# ---------- words ----------
@pytest.mark.parametrize("said", ["Use my phone as a remote", "can you use my iPhone as a trackpad please", "make my phone a mouse", "let my phone control the computer", "control my PC from my phone",
                                  "turn my phone into a remote control", "open the remote", "use my iPad as a touchpad for my laptop", "move the mouse with my phone"])
def test_ways_to_ask(its, said):
    assert "type the code" in its.remote.handle(said)


@pytest.mark.parametrize("said", ["use my phone", "where is my phone", "connect my phone", "remote desktop", "find my TV remote", "stop", "control my lights", "turn on the TV", "open remote play", "call my phone"])
def test_what_isnt_about_it(its, said):
    assert its.remote.handle(said) is None


def test_no_phone_yet(tmp_path):
    p = line(tmp_path)
    assert "Connect your phone first" in Remote(p, Pretend()).handle("use my phone as a remote")
    assert "can't work the mouse" in Remote(p, None).handle("use my phone as a remote")
    p.close()


def test_asked_on_the_phone_the_page_opens(its):
    its.unlocked()
    its.phone.answer = lambda text, sound: its.remote.handle(text, here=False, on_phone=True)
    status, body, _ = ask(its.phone, "POST", "/api/say", {"text": "open the remote"}, **its.key)
    assert {"remote": "open"} in [json.loads(x) for x in body.decode().splitlines() if x.strip()]


def test_it_can_be_left_out():
    assert make_remote(types.SimpleNamespace(raw={"phone": {"remote": False}}), object()) is None and make_remote(types.SimpleNamespace(raw={}), None) is None
    assert make_remote(types.SimpleNamespace(raw={}), types.SimpleNamespace(phones=[])) is not None


# ---------- the mouse ----------
def test_small_movements_add_up():
    assert split(0.0, 0.6) == (0, 0.6) and split(0.6, 0.6)[0] == 1 and split(0.0, -1.5) == (-1, -0.5)


@pytest.mark.parametrize("desk", [(0, 0, 1920, 1080), (-2560, -200, 4480, 1640)])
def test_a_place_on_the_desk_comes_back_as_the_same_pixel(desk):
    left, top, wide, high = desk
    for x, y in ((left, top), (left + wide - 1, top + high - 1), (left + 777, top + 333), (left - 50, top + high + 50)):
        ax, ay = absolute(x, y, desk)
        assert ax * wide // 65536 + left == max(left, min(left + wide - 1, x)) and ay * high // 65536 + top == max(top, min(top + high - 1, y))


def test_scrolling_adds_up_to_parts_of_a_notch():
    hands, sent = WindowsHands(None, None), []
    hands._press = lambda flags, data=0, x=0, y=0: sent.append((flags, data))
    for _ in range(10):
        hands.scroll(0, 4)
    assert {f for f, _ in sent} == {0x0800} and sum(d for _, d in sent) == 60 and all(d % 30 == 0 for _, d in sent)


def test_base64url():
    assert unb64(b64(b"\xff\xfe\x00")) == b"\xff\xfe\x00"
    for bad in ("a+b", "a/b", None, "a" * 9000):
        with pytest.raises(ValueError):
            unb64(bad)


def test_two_at_once_are_done_one_after_the_other(its):
    _, s = its.unlocked()
    got = []
    all_ = [threading.Thread(target=lambda n=n: got.append(its.page("hands", s=s, n=n, acts=[CLICK]))) for n in range(1, 6)]
    [t.start() for t in all_]
    [t.join() for t in all_]
    assert all(g["on"] for g in got) and 1 <= len(its.hands.done) <= 5
