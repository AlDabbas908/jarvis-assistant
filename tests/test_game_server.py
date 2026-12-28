"""A Minecraft server for friends (game_server.py): who is asked, who gets in, and that whatever a friend's Jarvis sends can't do more than it should."""
import json
import re
import threading
from datetime import datetime, timedelta

import pytest
import together
from test_friend_talk import Both

from jarvis import game_server as gs
from jarvis.actions.pc import ActionError
from jarvis.game_server import KIND, GameServer, spoken_name, understand
from jarvis.minecraft_files import Player, Trouble, Version

RELAY = "https://euc1-1.relay.n0.iroh.link./"
WAY = {"host": "ab" * 32, "relay": RELAY}
PEOPLE = {n.lower(): Player(n, f"{i:032x}") for i, n in enumerate(("LinaMC", "Omar_K", "Zoe"), 1)}


class Files:
    """Stands in for minecraft_files.Files."""

    def __init__(self, folder):
        self.folder, self.server, self.calls, self.world, self.kept, self.newest = folder, folder / "server", [], False, [], "26.4.1"
        self.listed, self.fails = [], None

    def version(self, wanted=""):
        if self.fails:
            raise self.fails
        return Version(wanted or self.newest, "java", "", "", 1)

    def fetch(self, v, at=None, stopped=None):
        return self.folder / "java" / "j-1" / "bin", self.folder / "server.jar"

    def tidy(self, v, java):
        pass

    def prepare(self, port, agreed):
        assert agreed
        self.world = True

    def allow(self, players, owner=None):
        self.listed = [p.name for p in players]

    def has_world(self):
        return self.world

    def copies(self):
        return self.kept

    def back_up(self, version="", *, restoring=None):
        self.calls.append("copy")

    def restore(self, copy):
        self.calls.append(f"restore {copy.name}")
        return "26.3"


class Keeper:
    def __init__(self, job, heard, kit=None):
        self.job, self.heard, self.sent, self.closed = job, heard, [], False

    def send(self, line):
        self.sent.append(line)

    def close(self):
        self.closed = True

    def wait(self, seconds):
        return True


class Now(threading.Thread):
    """What he would do beside everything else is done at once."""

    def start(self):
        self.run()


@pytest.fixture
def both(tmp_path, monkeypatch):
    b = Both(tmp_path)
    monkeypatch.setattr(gs, "threading", type("T", (), {"Thread": Now, "RLock": threading.RLock, "Event": threading.Event}))
    monkeypatch.setattr(gs, "free_port", lambda: 25565)
    for c, mine in ((b.lina, "LinaMC"), (b.omar, "Omar_K")):
        give(b, c, tmp_path / f"mc-{mine}", mine)
    return b


def give(b, c, folder, mine):
    c.keepers, c.at, c.far = [], True, False

    def launch(job, heard, kit=None):
        c.keepers.append(Keeper(job, heard, kit))
        return c.keepers[-1]
    c.files = Files(folder)
    c.g = GameServer(c.r, folder, folder / "state.json", c.t, lambda: c.at, lambda: c.far, now=lambda: c.t.now(), files=c.files, launch=launch,
                     lookup=lambda n: PEOPLE.get(n.lower()), mine=lambda: mine, kit=lambda: folder)
    c.asks = lambda text: c.r.answer_pending(text) or c.g.handle(text)


def hears(c):
    """The next thing about it that he says by himself."""
    found = c.g.due()
    if not found:
        return ""
    text, ask, heard = found
    heard()
    return f"{text} {ask() if ask else ''}".strip()


def up(b, way=True):
    b.lina.asks("host a Minecraft server for us")
    if b.lina.r.awaiting():
        b.lina.asks("yes")
    b.lina.keepers[-1].heard({"up": True})
    if way:
        b.lina.keepers[-1].heard({"way": WAY})
    return hears(b.lina)


def invited(b):
    up(b)
    b.lina.asks("invite Omar to the Minecraft server")
    b.lina.asks("yes")
    b.carry()
    hears(b.omar)
    b.omar.asks("yes")
    b.carry()


# ---------- what is said ----------
@pytest.mark.parametrize("text, meant", [
    ("Host a Minecraft server for us", "host"), ("host a minecraft server for me and Omar", "host Omar"), ("Host a Minecraft server for Omar and Sara", "host Omar+Sara"),
    ("start the minecraft server on version 1.21.4", "host 1.21.4"), ("make us a minecraft world", "host"), ("we're done playing Minecraft", "stop"), ("shut the minecraft server down", "stop"),
    ("let Omar join the minecraft server", "invite Omar"), ("send Omar an invite to the Minecraft server", "invite Omar"), ("kick Omar off the minecraft server", "remove Omar"),
    ("get Omar off the minecraft server", "remove Omar"), ("get Omar on the minecraft server", "invite Omar"), ("don't let Omar on the minecraft server any more", "remove Omar"),
    ("who's on the minecraft server?", "state"), ("how do I join the minecraft server?", "where"), ("back up the minecraft world", "copy"), ("go back to yesterday's Minecraft world", "restore yesterday"),
    ("restore the last minecraft backup", "restore"), ("update the minecraft server", "update"), ("join Omar's Minecraft server", "join Omar"), ("leave Omar's server", "leave Omar"),
    ("my Minecraft name is Steve_12", "name Steve_12")])
def test_what_is_meant(text, meant):
    assert repr(understand(text)) == meant


@pytest.mark.parametrize("text", ["open Minecraft", "play Minecraft", "what is a minecraft server", "what's the best minecraft server", "how do I make a minecraft server?", "start the server", "invite Omar to dinner",
                                  "restore yesterday's essay", "make a Minecraft video", "start a minecraft server and open spotify", "leave Omar alone"])
def test_what_is_not(text):
    assert understand(text) is None


def test_a_spoken_name():
    assert spoken_name("it's Steve underscore 12") == "Steve_12" and spoken_name("Zoe") == "Zoe"
    assert not spoken_name("I don't know what it is called") and not spoken_name("a; op me")


# ---------- hosting ----------
def test_the_licence_is_the_users_to_accept(both):
    c = both.lina
    said = c.asks("host a Minecraft server for us")
    assert "accept Minecraft's licence yourself" in said and c.r.pending.themselves and not c.r.pending.allow
    assert "nothing was set up" in c.asks("no") and not c.keepers and not c.g.eula
    c.at = False
    assert "yours to accept" in c.asks("host a Minecraft server for us") and not c.r.awaiting()
    c.at = True
    c.asks("host a Minecraft server for us")
    c.at = False  # the yes comes from elsewhere
    assert "at this computer" in c.asks("yes") and not c.g.eula and not c.keepers


def test_up_and_down_again(both):
    c = both.lina
    said = up(both)
    assert "type localhost." in said and "In Minecraft 26.4.1" in said and "Nobody else can get in" in said
    job = c.keepers[0].job
    assert job["guests"] == [] and job["port"] == 25565 and 2048 <= job["memory"] <= 4096
    assert "nobody is on it" in c.asks("who's on the Minecraft server?")
    c.keepers[0].heard({"on": ["LinaMC"]})
    assert c.asks("who's on the Minecraft server?").startswith("You are on it")
    assert "up already" in c.asks("host a Minecraft server") and len(c.keepers) == 1
    c.asks("back up the Minecraft world")
    c.keepers[0].heard({"copied": True, "asked": True})
    assert "backed up" in hears(c) and {"copy": True} in c.keepers[0].sent
    c.asks("stop the Minecraft server")
    assert c.keepers[0].sent[-1] == {"stop": True} and c.g.busy()
    for line in ({"stopping": "asked"}, {"stopped": "asked", "clean": True}, {"gone": True}):
        c.keepers[0].heard(line)
    assert "the world is saved" in hears(c) and not c.g.busy()
    c.asks("host a Minecraft server")  # neither the licence nor the name is asked for again
    assert len(c.keepers) == 2


def test_what_goes_wrong_is_said(both):
    c = both.lina
    c.files.fails = Trouble("I can't reach Mojang just now")
    c.asks("host a Minecraft server"), c.asks("yes")
    assert hears(c) == "I couldn't get the Minecraft server going, sir. I can't reach Mojang just now." and not c.g.busy()
    c.files.fails = None
    up(both)
    c.keepers[0].heard({"gone": True})  # it fell over
    assert "stopped by itself" in hears(c) and not c.g.busy()


def test_the_name_is_asked_for(both):
    c = both.lina
    c.g.mine = lambda: ""
    c.asks("host a Minecraft server")
    assert "What's your name in Minecraft" in c.asks("yes")
    assert "nobody called Nope" in c.asks("Nope") and not c.keepers
    c.asks("Lina MC")
    assert c.g.me.name == "LinaMC" and c.keepers


def test_a_world_never_goes_back_a_version(both):
    c = both.lina
    up(both)
    c.g.close(), c.keepers[0].heard({"gone": True})
    assert "an older one can't open it" in c.asks("host a Minecraft server on version 1.20.1") and len(c.keepers) == 1


def test_another_version(both):
    c = both.lina
    up(both)
    assert "already" in c.asks("update the Minecraft server")
    c.files.newest = "26.5"
    assert "from 26.4.1 to 26.5" in c.asks("update the Minecraft server")
    c.asks("yes")
    assert len(c.keepers) == 1  # first it has to be down
    c.keepers[0].heard({"stopped": "asked", "clean": True}), c.keepers[0].heard({"gone": True})
    assert c.files.calls == ["copy"] and c.keepers[1].job["version"] == "26.5"


def test_an_earlier_world(both, tmp_path):
    c = both.lina
    up(both)
    now, old = c.t.now(), tmp_path / "old.zip"
    old.touch()
    c.files.kept = [(now - timedelta(minutes=5), tmp_path / "new.zip"), (now - timedelta(days=1), old)]
    assert "no copy from then" in c.asks("restore the Minecraft world from an hour ago") or c.r.awaiting()
    c.r.moved_on()
    assert "I'll keep a copy" in c.asks("go back to yesterday's Minecraft world")
    c.asks("yes")
    assert not c.files.calls
    c.keepers[0].heard({"stopped": "asked", "clean": True}), c.keepers[0].heard({"gone": True})
    assert c.files.calls == ["copy", "restore old.zip"] and c.g.version == "26.3"


# ---------- friends ----------
def test_a_friend_comes_in(both):
    b = both
    up(b)
    said = b.lina.asks("invite Omar to the Minecraft server")
    assert "Shall I invite Omar" in said and "internet address" in said and not b.lina.r.pending.allow
    assert "I've invited Omar" in b.lina.asks("yes") and b.lina.g._keys() == []
    b.carry()
    said = hears(b.omar)
    assert "Lina has a Minecraft server" in said and "Java Edition" in said and "Shall I say you're coming?" in said
    assert "as Omar_K" in b.omar.asks("yes") and not b.omar.keepers
    b.carry()
    assert "Omar can join your Minecraft server now, sir, as Omar_K" in hears(b.lina) and b.lina.files.listed == ["Omar_K"]
    let = b.lina.keepers[0].sent[-1]
    assert let["do"] == "whitelist reload" and len(let["guests"]) == 1 and len(let["guests"][0]) == 64
    b.carry()  # he said yes a moment ago, so he goes straight in
    job = b.omar.keepers[0].job
    assert job["what"] == "join" and (job["host"], job["relay"]) == (WAY["host"], RELAY)
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

    assert Ed25519PrivateKey.from_private_bytes(bytes.fromhex(job["secret"])).public_key().public_bytes_raw().hex() == let["guests"][0]
    b.omar.keepers[0].heard({"joined": 25565})
    assert "type localhost." in hears(b.omar)
    b.lina.keepers[0].heard({"on": ["Omar_K"]})
    assert "Omar is on it" in b.lina.asks("who's on the Minecraft server?")


def test_the_next_time_it_is_up(both):
    b = both
    invited(b)
    b.lina.keepers[0].heard({"stopping": "asked"})
    b.carry()
    assert b.omar.keepers[0].closed and "server is shut" in hears(b.omar)
    b.lina.keepers[0].heard({"stopped": "asked", "clean": True}), b.lina.keepers[0].heard({"gone": True})
    b.now += timedelta(hours=5)
    while hears(b.lina):
        pass
    up(b)
    assert len(b.lina.keepers[1].job["guests"]) == 1
    b.carry()
    assert "Shall I connect you" in hears(b.omar) and len(b.omar.keepers) == 1
    b.omar.asks("yes")
    assert len(b.omar.keepers) == 2


def test_a_no_tells_nothing(both):
    b = both
    up(b)
    b.lina.asks("invite Omar to the Minecraft server"), b.lina.asks("yes"), b.carry()
    hears(b.omar)
    before = b.kinds()
    assert "haven't told Lina" in b.omar.asks("no")
    b.carry()
    assert b.kinds() == before and not hears(b.omar) and b.lina.g._keys() == []


def test_taken_off_the_list(both):
    b = both
    invited(b)
    assert "can't get on" in b.lina.asks("remove Omar from the Minecraft server") and not b.lina.r.awaiting()
    assert b.lina.files.listed == [] and b.lina.keepers[0].sent[-2:] == [{"guests": [], "do": "whitelist reload"}, {"do": "kick Omar_K"}]
    b.carry()
    assert b.omar.keepers[0].closed and "not on the list" in hears(b.omar) and not b.omar.g.hosts


def test_disconnecting_the_friend_takes_them_off_too(both):
    b = both
    invited(b)
    b.lina.friends.drop(b.lina.friends.find("Omar")["id"])
    b.lina.g.forget_friend(b.lina.g.guests[0]["who"])
    assert b.lina.keepers[0].sent[-2]["guests"] == []


def test_an_invitation_needs_the_user_there(both):
    b = both
    up(b)
    b.lina.asks("invite Omar to the Minecraft server")
    b.lina.at, b.lina.far = False, True
    assert "at this computer" in b.lina.asks("yes") and not b.lina.g.guests


def test_someone_not_connected(both):
    assert "I'm not connected with Sara's Jarvis" in both.lina.asks("host a Minecraft server for Sara") and not both.lina.keepers


# ---------- what a stranger's program may send ----------
def came(c, body, name=None):
    c.g._came(c.friends.all()[0], body)


def test_nobody_joins_without_an_invitation(both):
    b = both
    up(b)
    came(b.lina, {"do": "join", "id": "ab" * 8, "n": 1, "name": "Omar_K", "key": "cd" * 32})
    assert not b.lina.g.guests and not b.lina.g._keys() and not b.lina.files.listed


@pytest.mark.parametrize("more", [{"name": "a\nop Omar_K"}, {"name": "x" * 17}, {"name": 3}, {"key": "zz" * 32}, {"key": "ab"}, {"key": None}, {"n": True}, {"n": -1}, {"id": "../x"}, {"do": "_load"}, {"do": "end"}, {"do": "open"}])
def test_an_odd_answer_is_let_go(both, more):
    b = both
    up(b)
    b.lina.asks("invite Omar to the Minecraft server"), b.lina.asks("yes")
    g = b.lina.g.guests[0]
    came(b.lina, {"do": "join", "id": g["id"], "n": 1, "name": "Omar_K", "key": "cd" * 32, **more})
    assert not b.lina.g._keys() and b.lina.g.guests[0]["m"] == 0


def test_not_under_someone_elses_name(both):
    b = both
    up(b)
    b.lina.asks("invite Omar to the Minecraft server"), b.lina.asks("yes")
    g = b.lina.g.guests[0]
    came(b.lina, {"do": "join", "id": g["id"], "n": 1, "name": "LinaMC", "key": "cd" * 32})  # the owner may do anything on the server
    assert not b.lina.g._keys() and "not with a name of their own" in hears(b.lina)
    came(b.lina, {"do": "join", "id": g["id"], "n": 2, "name": "NobodyAtAll", "key": "cd" * 32})
    assert not b.lina.g._keys()


def test_one_name_for_each(both):
    b = both
    invited(b)
    g = b.lina.g.guests[0]
    came(b.lina, {"do": "join", "id": g["id"], "n": 50, "name": "Zoe", "key": "cd" * 32})
    assert b.lina.files.listed == ["Zoe"] and b.lina.g._keys() == ["cd" * 32] and {"do": "kick Omar_K"} in b.lina.keepers[0].sent


@pytest.mark.parametrize("more", [{"relay": "https://evil.example/"}, {"relay": "https://x.relay.n0.iroh.link.evil.example/"}, {"relay": None}, {"host": "zz"}, {"v": "1; rm"}, {"at": "now"}, {"at": 10 ** 30}, {"n": 0}])
def test_an_odd_way_is_not_gone(both, more):
    b = both
    up(b, way=False)
    b.lina.asks("invite Omar to the Minecraft server"), b.lina.asks("yes"), b.carry(), hears(b.omar), b.omar.asks("yes")
    h = b.omar.g.hosts[0]
    fine = {"do": "open", "id": h["id"], "n": 9, "v": "26.4.1", **WAY, "at": int(b.omar.t.now().timestamp())}
    came(b.omar, {**fine, **more})
    assert not b.omar.keepers and h["open"] is None
    came(b.omar, fine)
    assert b.omar.keepers
    came(b.omar, {**fine, "do": "closed", "n": 8})  # an earlier one that comes late
    assert not b.omar.keepers[0].closed


def test_not_connected_before_a_yes(both):
    b = both
    came(b.omar, {"do": "invite", "id": "ab" * 8, "n": 1, "v": "26.4.1"})
    came(b.omar, {"do": "open", "id": "ab" * 8, "n": 2, "v": "26.4.1", **WAY, "at": int(b.omar.t.now().timestamp())})
    assert not b.omar.keepers and "invites you" in hears(b.omar)


def test_an_old_way_says_nothing(both):
    b = both
    up(b, way=False)
    b.lina.asks("invite Omar to the Minecraft server"), b.lina.asks("yes"), b.carry(), hears(b.omar), b.omar.asks("yes")
    came(b.omar, {"do": "open", "id": b.omar.g.hosts[0]["id"], "n": 9, "v": "26.4.1", **WAY, "at": int((b.omar.t.now() - timedelta(days=1)).timestamp())})
    assert not b.omar.keepers


def test_invitations_without_end(both):
    b = both
    for i in range(20):
        came(b.omar, {"do": "invite", "id": f"{i:016x}", "n": 1, "v": "26.4.1"})
    assert len(b.omar.g.hosts) == 1 and int(b.omar.g.hosts[0]["id"], 16) == gs.MOST_OFFERS - 1


def test_a_friends_jarvis_cant_go_on_and_on(both):
    b = both
    up(b)
    b.lina.asks("invite Omar to the Minecraft server"), b.lina.asks("yes")
    g, asked = b.lina.g.guests[0], []
    b.lina.g.lookup = lambda n: asked.append(n)
    for n in range(1, 60):
        came(b.lina, {"do": "join", "id": g["id"], "n": n, "name": f"Nobody{n}", "key": "cd" * 32})
    assert len(b.lina.g.news) == len(asked) < gs.MOST_TOLD


def test_another_relay_leaves_the_game_alone(both):
    b = both
    invited(b)
    h, k = b.omar.g.hosts[0], b.omar.keepers[0]
    k.heard({"joined": 25565})
    relay = "https://aps1-1.relay.n0.iroh.link./"
    more = {"do": "open", "id": h["id"], "v": "26.4.1", "at": int(b.omar.t.now().timestamp())}
    came(b.omar, {**more, "n": 50, "host": WAY["host"], "relay": relay})
    assert not k.closed and k.sent == [{"relay": relay}] and len(b.omar.keepers) == 1
    came(b.omar, {**more, "n": 51, "host": "ba" * 32, "relay": relay})  # started again: that is another
    assert k.closed and b.omar.keepers[1].job["host"] == "ba" * 32
    b.omar.keepers[1].heard({"joined": 25565}), b.omar.keepers[1].heard({"failed": "gone"})
    while "lost the connection" not in (said := hears(b.omar)):
        assert said
    assert not b.omar.g.lanes and "I'm connecting" in b.omar.asks("join Lina's Minecraft server")


def test_an_old_version_is_not_joined(both):
    came(both.omar, {"do": "invite", "id": "ab" * 8, "n": 1, "v": "1.12.2"})
    assert not both.omar.g.hosts


def test_only_the_user_says_who_they_are(both):
    b = both
    up(b)
    b.lina.at = False
    assert "at this computer" in b.lina.asks("my Minecraft name is Zoe") and b.lina.g.me.name == "LinaMC"
    b.lina.asks("invite Omar to the Minecraft server")
    assert "at this computer" in b.lina.asks("yes") and not b.lina.g.guests


def test_nothing_stays_half_begun(both):
    c = both.lina
    c.files.fails = KeyError("java")
    c.asks("host a Minecraft server"), c.asks("yes")
    assert "couldn't get the Minecraft server going" in hears(c) and not c.g.busy() and c.g.shut(1)


def test_down_by_itself_just_then(both):
    c, did = both.lina, []
    up(both)
    c.keepers[0].heard({"stopped": "empty", "clean": True}), c.keepers[0].heard({"gone": True})
    c.g.shut(after=lambda: did.append(1) or "")
    assert did == [1] and not c.g._after


def test_the_one_before_is_still_saving(both, tmp_path):
    from jarvis.minecraft_keeper import _alone

    c = both.lina
    up(both)
    c.keepers[0].heard({"stopped": "asked", "clean": True}), c.keepers[0].heard({"gone": True})
    with _alone(c.g.folder, 0):
        assert "still saving" in c.asks("back up the Minecraft world") and not c.files.calls
    assert "is backed up" in c.asks("back up the Minecraft world")


def test_what_is_kept(both):
    b = both
    invited(b)
    for c in (b.lina, b.omar):
        kept = json.loads(c.g.path.read_text())
        again = GameServer(c.r, c.g.folder, c.g.path, None, files=c.files)
        assert again.guests == kept["guests"] == c.g.guests and again.hosts == c.g.hosts and again.me == c.g.me
    b.lina.g.forget()
    assert not b.lina.g.rows() and b.lina.files.listed == []


# ---------- among everything else ----------
def test_shutting_the_computer_down_saves_the_world_first():
    from types import SimpleNamespace

    from jarvis.actions.power import Power

    did = []
    game = SimpleNamespace(busy=lambda: True, shut=lambda wait=0: did.append(f"shut {wait}"), before_off=lambda: " Zq.")
    hands = SimpleNamespace(brain=SimpleNamespace(game_server=game, apps=None, new_pc=None), lights=None, pc=SimpleNamespace(power=lambda what: did.append(what)), heard="", user="sir",
                            _ask=lambda q, run, allow="": q)
    p = Power(hands)
    assert "Zq." in p.ask_now("restart")
    p._go("restart")
    assert did == ["shut 100", "restart"]


def test_among_everything_else(tmp_path, monkeypatch):
    brain = together.everything(tmp_path, monkeypatch)[0]
    r = brain.instant("Host a Minecraft server for us")
    assert r.details["local"] == "game_server" and "licence" in r.text
    assert brain.actions.pending.themselves
    assert brain.instant("open Minecraft") is None or brain.instant("open Minecraft").details.get("local") != "game_server"


def test_restoring_the_oldest_world_does_not_rotate_it_away(both):
    from jarvis.minecraft_files import Files as WorldFiles, KEEP

    c = both.lina
    now = c.t.now()
    f = c.g.files = WorldFiles(c.g.folder, lambda: at)
    data = f.server / "world" / "level.dat"
    data.parent.mkdir(parents=True)
    for i in range(KEEP):
        at = now - (timedelta(days=1) if i == 0 else timedelta(seconds=KEEP - i))
        data.write_text(str(i))
        f.back_up()
    at = now
    data.write_text("current")
    assert "I'll keep a copy" in c.asks("go back to yesterday's Minecraft world")
    assert data.read_text() == "current"
    c.asks("yes")
    assert data.read_text() == "0"
    f.restore(f.copies()[0][1])
    assert data.read_text() == "current"


def test_request_during_shutdown_cannot_downgrade_the_world(both):
    c = both.lina
    up(both)
    c.keepers[0].heard({"stopping": "asked"})
    c.asks("host a Minecraft server on version 1.20.1")
    c.keepers[0].heard({"stopped": "asked", "clean": True})
    c.keepers[0].heard({"gone": True})
    assert len(c.keepers) == 1 and c.g.version == "26.4.1"


def test_broken_guest_and_host_rows_cannot_block_the_server(tmp_path):
    path = tmp_path / "server.json"
    path.write_text(json.dumps({"guests": [None, {}], "hosts": ["wrong", {"state": "in"}]}))
    server = GameServer(None, tmp_path, path)
    assert not server.rows() and not server._players()


def test_a_damaged_licence_answer_is_not_a_yes(both):
    c = both.lina
    c.g.path.parent.mkdir(parents=True, exist_ok=True)
    c.g.path.write_text(json.dumps({"eula": "no"}))
    c.g._load()
    assert "do you accept it?" in c.asks("host a Minecraft server") and c.r.awaiting()
    assert not c.keepers


@pytest.mark.parametrize("stamp", ["tomorrow", "2026-01-01T01:00:00+03:00", "2099-01-01T00:00:00"])
def test_a_bad_invitation_time_cannot_count_as_a_recent_yes(both, stamp):
    c = both.omar
    h = c.g._offered("ben", "ab" * 8, "26.4.1")
    h.update(state="in", yes=stamp)
    c.g._save()
    c.g._load()
    h = c.g.hosts[0]
    assert c.g._it_open(h, {**WAY, "v": h["v"], "at": int(c.t.now().timestamp())}) is None
    assert h["tell"] == "open" and not c.keepers


def test_a_bad_server_opening_time_cannot_block_notifications(both):
    c = both.omar
    h = c.g._offered("ben", "ab" * 8, "26.4.1")
    h.update(state="in", tell="open", open={**WAY, "at": "tomorrow"})
    c.g._save()
    c.g._load()
    assert c.g.due() is None


def test_future_licence_answer_is_not_consent(both):
    c = both.lina
    c.g.path.parent.mkdir(parents=True, exist_ok=True)
    c.g.path.write_text(json.dumps({"eula": "2099-01-01T00:00:00"}))
    c.g._load()
    assert not c.g.eula
