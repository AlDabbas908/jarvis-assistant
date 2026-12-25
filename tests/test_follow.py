"""He follows the user from one screen to another: never to where he can't be seen, and never out of reach here."""
import json
import threading
import time

import pytest
import together
from test_other_computer import world  # noqa: F401  (a PC and a Mac that are linked)
from test_phone import Card, ask, code_of, line

import jarvis.main as jmain
from jarvis import follow as fw
from jarvis import other_computer as oc
from jarvis.conversation import unkept
from jarvis.follow import Follow
from jarvis.hud import EventBus
from jarvis.phone import _print_of
from jarvis.voice_out import SilentSpeaker

IPAD, IPHONE = "Mozilla/5.0 (Macintosh)", "Mozilla/5.0 (iPhone; CPU iPhone OS 27_1)"


def let_in(p, pad=False):
    p.connect("iPad" if pad else "phone")
    _, body, _ = ask(p, "POST", "/api/pair", {"code": code_of(p), **({"device": "iPad"} if pad else {})}, User_Agent=IPAD if pad else IPHONE)
    return json.loads(body)["key"]


class Page:
    """The page on a phone, open and waiting for news."""

    def __init__(self, p, key):
        self.p, self.head, self.mark, self.n, self.told, self.shows = p, {"Authorization": f"Bearer {key}"}, _print_of(key), 0, [], True
        self.on = True
        threading.Thread(target=self.wait, daemon=True).start()
        until(lambda: p.is_open(self.mark) and self.told)

    def wait(self):
        said = 0
        while self.on:
            try:
                status, body, _ = ask(self.p, "GET", f"/api/near?n={self.n}&after={said}", **self.head)
            except OSError:  # he has closed the line
                return
            if status != 200 or not self.on:
                return
            got = json.loads(body)
            said, moved, self.n = got["said"], got["n"] != self.n, got["n"]
            self.told.append(got)
            if moved and got["where"] == "coming" and self.shows:
                ask(self.p, "POST", "/api/arrived", {"n": self.n}, **self.head)

    def shut(self):
        self.on = False
        ask(self.p, "POST", "/api/away", {}, **self.head)


def until(true, seconds=5):
    end = time.time() + seconds
    while not true():
        assert time.time() < end
        time.sleep(0.01)


@pytest.fixture
def p(tmp_path):
    p = line(tmp_path)
    p.stage = Card()
    p.follow = Follow(p)
    p.follow.bus, p.follow.told = EventBus(), []
    p.follow.bus.taps.append(lambda event, data: p.follow.told.append(data["to"]) if event == "away" else None)
    p.sent = []
    p.alerts.send = lambda text, short="", lasts=0, to=None, counts=True: p.sent.append((short, [x["name"] for x in to])) or True
    yield p
    p.close()


# ---------- what is meant ----------
@pytest.mark.parametrize("said", ["Come to my iPad.", "Hey Jarvis, come over to my iPad please", "hop onto the iPad", "follow me to my iPad", "send yourself to my iPad", "let's continue this on my iPad",
                                  "carry on the conversation on my iPad", "switch to my iPad", "can you come with me to my iPad", "meet me on my iPad"])
def test_the_ways_of_asking_for_it(p, said):
    let_in(p, pad=True)
    assert "iPad" in p.follow.handle(said) and p.follow.going["kind"] == "pad"


@pytest.mark.parametrize("said", ["send this to my iPad", "send my alerts to my iPad", "connect my iPad", "move it to my iPad", "come back", "come here", "come to my house", "open Spotify on my Mac", "go to my email",
                                  "where are you", "is my iPad connected?", "remind me to come to my PC at 5", "stay here", "what's on my iPad", "go back", "return", "go home", "come back Jarvis"])
def test_what_is_about_something_else(p, said):
    let_in(p, pad=True)
    assert p.follow.handle(said) is None and p.follow.going is None


# ---------- going ----------
def test_he_leaves_only_once_the_page_shows_him(p):
    page = Page(p, let_in(p, pad=True))
    page.shows = False
    p.stage.put_up("Your week", "Three tests.")
    assert p.follow.handle("come to my iPad") == "On my way to your iPad, sir."
    until(lambda: page.told[-1]["where"] == "coming")
    assert page.told[-1]["card"]["text"] == "Three tests." and p.follow.away is None and p.follow.told == []
    ask(p, "POST", "/api/arrived", {"n": page.n}, **page.head)
    assert p.follow.told == ["iPad"] and p.follow.kind() == "pad"
    assert p.follow.handle("where are you?") == "On your iPad, sir."
    until(lambda: page.told[-1]["where"] == "here")


def test_an_open_page_hears_of_it_at_once(p):
    Page(p, let_in(p, pad=True))
    began = time.time()
    p.follow.handle("come to my iPad")
    until(lambda: p.follow.away)
    assert time.time() - began < 1 and p.sent == []


def test_a_shut_page_gets_an_alert_and_he_waits_here(p):
    page = Page(p, let_in(p, pad=True))
    page.shut()
    assert p.follow.handle("come to my iPad") == "Open me on your iPad, sir, and I'm there."  # it takes no alerts
    p.phones[-1]["push"] = {"to": "x"}
    assert "sent word to your iPad" in p.follow.handle("come to my iPad")
    until(lambda: p.sent)
    assert p.sent == [("I'm here, sir. Tap to carry on.", ["iPad"])] and p.follow.away is None
    p.clock = p.follow.clock = lambda: time.time() + fw.WAITS + 1  # it was never opened
    assert p.follow.handle("where are you") is None and p.follow.going is None


def test_a_page_that_only_seemed_open_gets_the_alert_after_all(p, monkeypatch):
    monkeypatch.setattr(fw, "KNOCK_AFTER", 0.1)
    page = Page(p, let_in(p, pad=True))
    page.shows, p.phones[-1]["push"] = False, {"to": "x"}
    p.follow.handle("come to my iPad")
    until(lambda: p.sent)


def test_only_the_one_he_was_sent_to_can_have_him(p):
    pad, phone = let_in(p, pad=True), let_in(p)
    p.follow.handle("come to my iPad")
    arrive = lambda key, n: json.loads(ask(p, "POST", "/api/arrived", {"n": n}, Authorization=f"Bearer {key}")[1])
    assert arrive(phone, p.follow.n) == {"ok": False} and arrive(pad, p.follow.n - 1) == {"ok": False} and p.follow.away is None
    assert arrive(pad, p.follow.n) == {"ok": True} and p.follow.away["mark"] == _print_of(pad)


def test_nobody_else_hears_where_he_is(p):
    let_in(p)
    for path, method in (("/api/near", "GET"), ("/api/arrived", "POST"), ("/api/away", "POST")):
        assert ask(p, method, path)[0] == 401
        assert ask(p, method, path, Tailscale_User_Login="friend@example.com")[0] == 403


def test_none_is_connected_yet(p):
    assert p.follow.handle("come to my iPad") == "No iPad is connected yet, sir. Say connect my iPad first."
    assert p.follow.handle("put yourself on my iPad") is None  # which asks to connect one
    assert "Say connect my phone" in p.follow.handle("come with me")


def test_come_with_me_takes_the_page_that_is_open(p):
    pad, _ = let_in(p, pad=True), let_in(p)
    page = Page(p, pad)
    p.follow.handle("come with me")
    until(lambda: p.follow.away)
    assert p.follow.away["mark"] == page.mark


# ---------- coming back ----------
def there(p, pad=True):
    page = Page(p, let_in(p, pad))
    p.follow.handle(f"come to my {'iPad' if pad else 'phone'}")
    until(lambda: p.follow.away)
    return page


def test_called_back_from_the_ipad(p):
    page, greeted = there(p), threading.Event()
    p.follow.greet = greeted.set
    assert p.follow.handle("come back to my computer", on_phone=True) == "On my way back to your computer, sir."
    assert greeted.wait(2) and p.follow.told == ["iPad", ""] and p.follow.kind() == ""
    until(lambda: page.told[-1]["where"] == "left")


def test_from_the_ipad_on_to_the_phone(p):
    there(p)
    phone = Page(p, let_in(p))
    p.follow.handle("come to my phone", on_phone=False)
    until(lambda: p.follow.away and p.follow.away["mark"] == phone.mark)
    assert p.follow.told == ["iPad", "phone"]


def test_come_here_said_on_the_phone(p):
    page = Page(p, let_in(p))
    assert p.follow.handle("come here", on_phone=True) == "Here, sir."
    until(lambda: p.follow.away and p.follow.away["mark"] == page.mark)
    assert p.follow.handle("come here", on_phone=True) == "I'm right here, sir."


def test_a_locked_out_ipad_doesnt_keep_him(p):
    there(p)
    p.disconnect("iPad")
    assert p.follow.away is None and p.follow.told == ["iPad", ""]


def test_left_alone_he_is_back_by_himself(p):
    page = there(p)
    p.follow.clock = lambda: time.time() + fw.LEFT_ALONE + 60
    p.follow.look()
    assert p.follow.away  # the page is still in sight
    page.shut()
    p.follow.look()
    assert p.follow.away is None


def test_his_alerts_go_where_he_is(p):
    let_in(p), let_in(p, pad=True)
    for x in p.phones:
        x["push"] = {"to": x["name"]}
    p.alerts.on_it = p.follow.kind
    assert [x["name"] for x in p.alerts._phones()] == ["iPhone", "iPad"]
    p.follow.away = {"to": "iPad", "mark": p.phones[-1]["key"], "since": time.time()}
    assert [x["name"] for x in p.alerts._phones()] == ["iPad", "iPhone"]


def test_said_on_the_phone_come_back_is_only_his_when_he_has_gone(p):
    let_in(p)
    assert [p.follow.handle(said, on_phone=True) for said in ("come back jarvis", "go back", "return")] == [None] * 3


def test_stay_here_leaves_him_where_he_is(p):
    page = there(p)
    let_in(p)
    p.follow.handle("come to my phone", on_phone=True)
    assert p.follow.handle("stay here", on_phone=True) == "I'll stay on your iPad, sir." and p.follow.away["mark"] == page.mark and not p.follow.going


def test_the_ipad_put_away_and_this_computer_used_he_is_back(p):
    page = there(p)
    now, idle = [time.time()], [9999.0]
    p.follow.clock, p.follow.idle = lambda: now[0], lambda: idle[0]
    page.shut()
    now[0] += 400
    assert p.follow.kind() == "pad" and not p.follow.with_them()  # nobody has touched anything: the usual rule says where they are
    idle[0] = 380.0  # that was as he went
    assert p.follow.kind() == "pad"
    idle[0] = 5.0
    assert p.follow.kind() == "" and p.follow.away is None


def test_no_alert_where_they_are_switched_off_and_a_failed_one_changes_nothing(p):
    let_in(p, pad=True)
    p.phones[-1]["push"] = {"to": "x"}
    p.alerts.off = {"pad"}
    assert p.follow.handle("come to my iPad").startswith("Open me on your iPad")
    del p.alerts.send
    p.alerts.off, p.alerts._to = set(), lambda *a: False
    assert not p.alerts.send("", short="x", to=p.phones, counts=False) and p.alerts.ready("pad")
    assert not p.alerts.send("x") and not p.alerts.ready("pad")


def test_a_show_doesnt_leave_the_screen_wrong():
    bus = EventBus()
    bus.publish("away", to="iPad")
    bus.showcase = {"panels": []}
    bus.publish("away", to="")
    assert bus.away == ""


# ---------- with all of him ----------
@pytest.fixture
def him(tmp_path, monkeypatch):
    brain, _ = together.everything(tmp_path, monkeypatch)
    (tmp_path / "line").mkdir()
    p = line(tmp_path / "line")
    p.stage, bus = Card(), EventBus()
    brain.phone, brain.follow.phone, p.follow = p, p, brain.follow
    voice = SilentSpeaker()
    voice.said = []
    voice.say = lambda text, *a, **k: voice.said.append(text)
    jmain._follow(brain, voice, bus)
    jmain._open_the_line(brain, voice, bus, lambda *a, **k: None)
    brain.bus_, brain.voice_ = bus, voice
    yield brain
    p.close()


def test_the_conversation_and_an_open_question_come_along(him):
    page = Page(him.phone, let_in(him.phone, pad=True))
    him.history.append(("which is bigger, Jupiter or Saturn?", "Jupiter, sir."))
    ran = []
    him.actions._ask("Shut down the PC?", lambda: ran.append(1) or "Going, sir.")
    before = list(him.history)
    jmain.respond(him, him.voice_, "come to my iPad", him.bus_, source="typed")
    until(lambda: him.follow.away)
    assert him.bus_.away == "iPad" and list(him.history) == before and him.actions.awaiting()
    ask(him.phone, "POST", "/api/say", {"text": "yes"}, **page.head)
    assert ran == [1] and him.bus_.away == "iPad"  # asked from there, so he stays there


def test_asking_here_has_him_back(him):
    Page(him.phone, let_in(him.phone, pad=True))
    jmain.respond(him, him.voice_, "come to my iPad", him.bus_, source="typed")
    until(lambda: him.follow.away)
    assert jmain._gone(him)
    jmain.respond(him, him.voice_, "what's the time?", him.bus_, source="typed")
    assert him.bus_.away == "" and him.follow.away is None


def test_sent_back_from_the_ipad_he_speaks_up_here(him):
    page = Page(him.phone, let_in(him.phone, pad=True))
    jmain.respond(him, him.voice_, "come to my iPad", him.bus_, source="typed")
    until(lambda: him.follow.away)
    him.voice_.said.clear()
    jmain._offered.clear()
    ask(him.phone, "POST", "/api/say", {"text": "come back"}, **page.head)
    until(lambda: jmain._offered.is_set())
    assert him.voice_.said == ["Here, sir. Do go on."] and him.bus_.away == ""
    jmain._offered.clear()


def test_ultron_still_gives_way_to_come_back(him):
    jmain.respond(him, him.voice_, "wake up Ultron", him.bus_, source="typed")
    assert him.cast.on
    assert jmain.respond(him, him.voice_, "Jarvis, come back", him.bus_, source="typed").get("local", "").startswith("cast") and not him.cast.on


# ---------- the other computer ----------
def pair(world):  # noqa: F811
    out = []
    for side in (world.pc, world.mac):
        f = side.follow = Follow()
        side.talk, side.card, side.greeted = [], None, threading.Event()
        f.other, f.mac, f.bus = side.other, side.name == "mac", EventBus()
        f.talk, f.card, f.greet = (lambda s=side: s.talk), (lambda s=side: s.card), side.greeted.set
        f.take_up = lambda talk, card, s=side: (s.talk.extend(talk), setattr(s, "card", card))
        side.other.came = f.came
        out.append(side)
    return out


def test_to_the_mac_with_what_was_said(world):  # noqa: F811
    pc, mac = pair(world)
    pc.talk = [("who wrote Dune?", "Frank Herbert, sir."), ("read it out", f"Omar says: {unkept('meet me at the gate')}")]
    pc.card = {"title": "Dune", "text": "A desert planet.", "kind": "note"}
    assert pc.follow.handle("come to my Mac") == "I'm on your Mac, sir."
    assert mac.talk[0] == ("who wrote Dune?", "Frank Herbert, sir.") and mac.card == {"title": "Dune", "text": "A desert planet."}
    assert "gate" not in str(mac.talk) and "gate" not in str([f.read_text() for f in world.folder.glob("*.work.json")])
    assert mac.greeted.wait(2) and pc.follow.bus.away == "Mac"
    assert mac.follow.handle("come to my PC") == "I'm on your Windows PC, sir."
    assert pc.follow.away is None and pc.greeted.wait(2) and mac.follow.bus.away == "Windows PC"


def test_he_stays_when_the_mac_cant_have_him(world):  # noqa: F811
    pc, mac = pair(world)
    pc.follow.question = lambda: "Shall I send it?"
    assert "Shall I send it?" in pc.follow.handle("come to my Mac") and pc.follow.away is None
    pc.follow.question = lambda: ""
    mac.other.busy = lambda: "is busy with something else"
    assert pc.follow.handle("come to my Mac") == "Your Mac is busy with something else, sir, so I've left it." and pc.follow.away is None
    world.on["mac"] = False
    assert "is off, asleep" in pc.follow.handle("come to my Mac") and pc.follow.away is None


def test_a_mac_that_is_slow_to_say_so(world, monkeypatch):  # noqa: F811
    pc, mac = pair(world)
    monkeypatch.setattr(oc, "HERE_FOR", 0.3)
    take_up = mac.follow.take_up
    mac.follow.take_up = lambda *a: (time.sleep(1.5), take_up(*a))
    assert "working on it" in pc.follow.handle("come to my Mac") and pc.follow.away is None
    until(lambda: pc.follow.away)
    assert pc.follow.away["to"] == "Mac"


def test_what_comes_from_there_is_looked_at(world):  # noqa: F811
    pc, _ = pair(world)
    for talk in (None, [["one"]], [[1, 2]], [["a", "b"]] * 7):
        with pytest.raises(oc.CantDo):
            pc.follow.came(talk, None)
