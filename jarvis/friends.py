"""Friends' copies of Jarvis reaching each other: who is connected, and a sealed letterbox between each two.

    friends.send(friend, "trick", {...})      it arrives there once, even if their computer is off just now
    friends.on("trick", handler)              handler(friend, body) for each that comes from someone connected

Two people connect once, with an invitation one gives the other however they like (friend_talk.py). Nobody can reach a Jarvis who hasn't
been connected, and nothing that arrives does anything by itself: a handler only puts it down, for the user to be asked about.

How it gets there: through ntfy.sh, a free public relay that needs no account, as neither computer can be reached from outside. It holds
a message for 12 hours. So everything is locked here for that one friend first (X25519, HKDF, AES-GCM):
- The relay sees that something came, when, from which internet address and roughly how long it is. Never what, or for whom by name.
- The invitation has half of a new key and a secret. The other half comes back locked with both, so whoever finds an old invitation can't
  read what was said later, and the relay can't put itself in between. It works once, for INVITED seconds. Whoever has it first is who
  gets connected, so it should go straight to the friend.
- Each message has a number and a time inside. One that comes twice, or late, or isn't from them, is let go.
- It is kept here and handed over again until their Jarvis says that it has arrived, for up to KEEP seconds.

Kept in workspace/.jarvis_friends.json, keys and all, on the computer it was connected on.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import re
import secrets
import struct
import threading
import time
import unicodedata
import urllib.error
import urllib.request
import zlib
from pathlib import Path

SERVER = "https://ntfy.sh"
MOST = 16_000              # bytes of JSON in one message to a friend
PART = 2_900               # of it in one of the relay's, which takes 4,096 characters
MOST_PARTS = 8
SIZES = (900, 2_990)       # what is locked is filled up to one of these, so that its length says little
HELD = 11 * 3600           # the relay lets go of it after twelve hours, so then it is handed over again
KEEP = 3 * 24 * 3600
INVITED = 3 * 24 * 3600
CLOCKS = 24 * 3600         # how wrong the other computer's clock may be
ANSWER_AGAIN = HELD - 3600  # one that comes twice is said to have arrived again after this, and not each time: each answer counts towards the relay's limit
REMEMBER = KEEP + 3 * CLOCKS  # how long the numbers of those that came are kept: longer than one of them could still be taken
MOST_FRIENDS = 30
MOST_HOURLY = 40           # from one friend. The rest waits there
MOST_WAITING = 100         # of ours, in all
PATIENCE = 15.0
QUIET = 150.0              # the relay says something every 45 seconds. This long without, and the line is dead
WAITS = (5, 15, 60, 300, 900)
AFTER_LIMIT = 3600.0       # the relay takes 250 messages a day from one address
MARK = "jarvis-friend:"
INVITATION = re.compile(rf"{MARK}\s*([A-Za-z0-9_-]{{64,240}})(?![A-Za-z0-9_-])")
KIND = re.compile(r"[a-z_]{2,20}")


class NotSent(Exception):
    """Speakable: why it can't go."""


class Refused(Exception):
    """The relay won't take it now. .wait: seconds to leave it alone for."""

    def __init__(self, why: str, wait: float = 0):
        super().__init__(why)
        self.wait = wait


# ---------- locking ----------
def _b64(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode("ascii")


def _bytes(s: str) -> bytes:
    return base64.b64decode(s + "=" * (-len(s) % 4), altchars=b"-_", validate=True)


def _new_key() -> tuple[bytes, bytes]:
    from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey  # not at the top: without it he only loses this
    from cryptography.hazmat.primitives.serialization import Encoding, NoEncryption, PrivateFormat, PublicFormat

    key = X25519PrivateKey.generate()
    return key.private_bytes(Encoding.Raw, PrivateFormat.Raw, NoEncryption()), key.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)


def _agree(ours: bytes, theirs: bytes) -> bytes:
    from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey, X25519PublicKey

    return X25519PrivateKey.from_private_bytes(ours).exchange(X25519PublicKey.from_public_bytes(theirs))  # ValueError for a key that is none


def derive(secret: bytes, what: str, *parts: bytes, salt: bytes = b"") -> bytes:
    from cryptography.hazmat.primitives.hashes import SHA256
    from cryptography.hazmat.primitives.kdf.hkdf import HKDF

    return HKDF(SHA256(), 32, salt or None, b"|".join([b"jarvis friends 1", what.encode(), *parts])).derive(secret)


def lock(key: bytes, topic: str, words: bytes) -> str:
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    size = next((s for s in SIZES if len(words) + 4 <= s), None)
    if size is None:
        raise ValueError("too long for one part")
    nonce = os.urandom(12)
    return _b64(nonce + AESGCM(key).encrypt(nonce, (struct.pack(">I", len(words)) + words).ljust(size, b"\0"), topic.encode()))


def unlock(key: bytes, topic: str, sealed: str) -> bytes | None:
    from cryptography.exceptions import InvalidTag
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    try:
        raw = _bytes(sealed)
        words = AESGCM(key).decrypt(raw[:12], raw[12:], topic.encode())
        return words[4:4 + struct.unpack(">I", words[:4])[0]]
    except (InvalidTag, ValueError, struct.error):
        return None


def topic_of(secret: bytes) -> str:
    return "jv" + secret[:20].hex()


# ---------- names ----------
def clean_name(name) -> str:
    """A person's name as it may be said and shown, or "". It may come from someone else."""
    name = re.sub(r"\s+", " ", "".join(c for c in unicodedata.normalize("NFC", str(name or "")) if c in " '-." or unicodedata.category(c)[0] in "LM")).strip(" '-.")
    return name[:40] if name and len(name.split()) <= 4 else ""


def _same(a: str, b: str) -> bool:
    return a.casefold() == b.casefold()


# ---------- the relay ----------
class Relay:
    """ntfy.sh, or a server of one's own that speaks the same (`friends: server:`)."""

    def __init__(self, server: str = SERVER):
        self.server = server.rstrip("/")

    def post(self, topic: str, sealed: str):
        ask = urllib.request.Request(f"{self.server}/{topic}", sealed.encode("ascii"), {"User-Agent": "jarvis-voice", "Firebase": "no", "Content-Type": "text/plain"}, method="POST")
        try:
            with urllib.request.urlopen(ask, timeout=PATIENCE) as r:
                r.read(10_000)
        except urllib.error.HTTPError as e:
            raise Refused(f"the relay answered {e.code}", AFTER_LIMIT if e.code == 429 else 0) from None
        except OSError as e:
            raise Refused(f"no relay: {e.__class__.__name__}") from None

    def open(self, topics: list[str], since: str):
        """A line on which what comes for these topics is told, beginning with what came `since`."""
        import websocket  # websocket-client

        return websocket.create_connection(f"{re.sub('^http', 'ws', self.server)}/{','.join(topics)}/ws?since={since}", timeout=QUIET, header=["User-Agent: jarvis-voice"], enable_multithread=True)


class Friends:
    def __init__(self, path: Path | None, relay=None, name: str = "", clock=time.time):
        """name: the user's own, for the invitation. "" when he doesn't know it."""
        self.path, self.relay, self.name, self.clock = path, relay or Relay(), clean_name(name), clock
        self.friends: dict[str, dict] = {}   # id -> {name, secret, ours, theirs, since, sure, join}
        self.invites: list[dict] = []        # {name, key, pub, secret, until}
        self.out: list[dict] = []            # {id, to, kind, body, at, tried, next, times}
        self.byes: list[dict] = []           # {id, key, topic, at, tried, next, times}: goodbyes to those who aren't here any more
        self.seen: dict[str, float] = {}     # numbers of what has come, and when that was last said back
        self.heard = 0.0                     # when something last came, by the relay's clock
        self.log = lambda **what: None
        self.connected = lambda friend: None              # both ends are there now
        self.ended = lambda friend, why: None             # "bye", or "late" when an invitation came to nothing
        self.unknown = lambda friend, kind: None          # their Jarvis is too old for what was sent
        self._handlers, self._parts, self._hourly = {}, {}, {}
        self._lock, self._wake, self._stop = threading.RLock(), threading.Event(), threading.Event()
        self._line, self._threads = None, []
        self._rest = 0.0                     # the relay wants to be left alone until then
        self._load()

    # ---------- what is kept ----------
    def _load(self):
        try:
            d = json.loads(self.path.read_text(encoding="utf-8")) if self.path and self.path.exists() else {}
            self.friends, self.invites, self.out = dict(d.get("friends") or {}), list(d.get("invites") or []), list(d.get("out") or [])
            self.byes = list(d.get("byes") or [])
            self.seen, self.heard = dict(d.get("seen") or {}), float(d.get("heard") or 0)
        except (OSError, ValueError, TypeError, AttributeError) as e:
            print(f"(friends: the file couldn't be read, so nobody is connected: {e.__class__.__name__})")

    def _save(self):
        """Raises OSError if it can't."""
        if not self.path:
            return
        now = self.clock()
        self.seen = {k: t for k, t in self.seen.items() if now - t < REMEMBER}
        self.path.parent.mkdir(parents=True, exist_ok=True)
        new = self.path.with_suffix(".new")
        with os.fdopen(os.open(new, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="utf-8") as f:  # it has keys in it
            json.dump({"friends": self.friends, "invites": self.invites, "out": self.out, "byes": self.byes, "seen": self.seen, "heard": self.heard}, f, ensure_ascii=False)
        new.replace(self.path)

    # ---------- who ----------
    def all(self) -> list[dict]:
        """{"id", "name", "sure"} of each, sure: their Jarvis has answered."""
        with self._lock:
            return [{"id": k, "name": f["name"], "sure": bool(f.get("sure"))} for k, f in self.friends.items()]

    def find(self, name: str) -> dict | None:
        them, name = self.all(), clean_name(name)
        found = []
        for heard in (name, name.removesuffix("s")):  # "Omars Jarvis"
            want = set(heard.casefold().split())
            found = found or [f for f in them if _same(f["name"], heard)] or [f for f in them if want and want <= set(f["name"].casefold().split())]
        return found[0] if len(found) == 1 else None

    def get(self, id: str) -> dict | None:
        return next((f for f in self.all() if f["id"] == id), None)

    def _add(self, name: str, root: bytes, ours: bytes, theirs: bytes, **more) -> str:
        id = hashlib.sha256(b"".join(sorted((ours, theirs)))).hexdigest()[:12]
        self.friends[id] = {"name": name, "secret": _b64(root), "ours": _b64(ours), "theirs": _b64(theirs), "since": self.clock(), **more}
        return id

    def _ways(self, f: dict, mine: bool) -> tuple[bytes, str]:
        """(key, topic) for what goes from us to them, or from them to us."""
        root, sender = _bytes(f["secret"]), _bytes(f["ours" if mine else "theirs"])
        return derive(root, "key", sender), topic_of(derive(root, "topic", sender))

    # ---------- connecting ----------
    def invite(self, name: str) -> str:
        """An invitation for one friend, to be given to them by the user."""
        name = clean_name(name)
        if not name:
            raise NotSent("I didn't catch whose Jarvis that is.")
        with self._lock:
            if any(_same(f["name"], name) for f in self.friends.values()):
                raise NotSent(f"You're connected with {name}'s Jarvis already.")
            if len(self.friends) >= MOST_FRIENDS:
                raise NotSent(f"You're connected with {MOST_FRIENDS} already, which is as many as I can keep up with.")
            key, pub = _new_key()
            secret = os.urandom(16)
            self.invites = [i for i in self.invites if not _same(i["name"], name)][-9:]  # a new one takes the place of the one before
            self.invites.append({"name": name, "key": _b64(key), "pub": _b64(pub), "secret": _b64(secret), "until": self.clock() + INVITED})
            self._save()
        self._changed()
        return MARK + _b64(pub + secret + self.name.encode())

    def read(self, text: str) -> dict | None:
        """The invitation in `text`: {"pub", "secret", "name", "mine"}, name as they gave it, mine if it was made here."""
        if (text or "").count(MARK) != 1:
            return None
        m = INVITATION.search(text or "")
        try:
            raw = _bytes(m[1]) if m else b""
        except ValueError:
            return None
        if len(raw) < 48:
            return None
        pub = raw[:32]
        with self._lock:
            mine = any(_bytes(i["pub"]) == pub for i in self.invites) or any(_bytes(f["ours"]) == pub for f in self.friends.values())
        return {"pub": pub, "secret": raw[32:48], "name": clean_name(raw[48:].decode("utf-8", "replace")), "mine": mine}

    def accept(self, invitation: dict, name: str) -> str:
        """Connect with whoever gave this invitation, after the user's yes. The friend's id; their Jarvis still has to answer."""
        name = clean_name(name)
        with self._lock:
            if not name:
                raise NotSent("I didn't catch whose Jarvis that is.")
            if any(_bytes(f["theirs"]) == invitation["pub"] for f in self.friends.values()):
                raise NotSent("You've used that invitation already.")
            if any(_same(f["name"], name) for f in self.friends.values()):
                raise NotSent(f"You're connected with a {name} already. Disconnect that one first.")
            if len(self.friends) >= MOST_FRIENDS:
                raise NotSent(f"You're connected with {MOST_FRIENDS} already, which is as many as I can keep up with.")
            key, pub = _new_key()
            try:
                root = self._root(_agree(key, invitation["pub"]), invitation["secret"], invitation["pub"], pub)
            except ValueError:
                raise NotSent("That invitation is damaged. Ask for a new one.") from None
            id = self._add(name, root, pub, invitation["pub"], sure=False, join={"secret": _b64(invitation["secret"]), "next": 0, "times": 0, "tried": 0, "until": self.clock() + INVITED})
            try:
                self._save()
            except OSError:
                self.friends.pop(id)
                raise NotSent("I couldn't write it down, so nothing was done.") from None
        self._changed()
        return id

    @staticmethod
    def _root(shared: bytes, secret: bytes, inviter: bytes, joiner: bytes) -> bytes:
        return derive(shared, "root", inviter, joiner, salt=secret)

    def _joins(self, invite: dict, sealed: str) -> bool:
        """Whether this is the friend who was given that invitation, who is then connected."""
        raw, dot, proof = sealed.partition(".")
        try:
            theirs = _bytes(raw)
            if len(theirs) != 32 or not dot:
                return False
            ours, secret = _bytes(invite["pub"]), _bytes(invite["secret"])
            root = self._root(_agree(_bytes(invite["key"]), theirs), secret, ours, theirs)
        except ValueError:
            return False
        if not hmac.compare_digest(proof, _b64(derive(root, "join"))):
            return False
        if self.clock() > invite["until"]:
            return False
        with self._lock:
            if invite not in self.invites:
                return False
            self.invites.remove(invite)
            id = self._add(invite["name"], root, ours, theirs, sure=True)
            self._save()
        self.log(friend="connected")
        self.send(id, "hi", {})
        if not self._twice(id):
            self.connected(self.get(id))
        self._changed()
        return True

    def _twice(self, id: str) -> bool:
        """Whether this one was let go because the user is connected with that name twice: each had used the other's invitation.
        Of two, both ends keep the same one."""
        with self._lock:
            them = [k for k, f in self.friends.items() if f.get("sure") and _same(f["name"], self.friends[id]["name"])] if id in self.friends else []
        for k in sorted(them)[1:]:
            self.drop(k)
        return id not in self.friends

    def drop(self, id: str, tell: bool = True):
        """Not connected any more. Their Jarvis is told, for as long as anything is handed over again."""
        with self._lock:
            f = self.friends.pop(id, None)
            self.out = [m for m in self.out if m["to"] != id]
            if f and tell:
                key, topic = self._ways(f, True)
                self.byes.append({"id": secrets.token_hex(8), "key": _b64(key), "topic": topic, "at": self.clock(), "next": 0, "times": 0, "tried": 0})
            self._save()
        self._changed()

    def forget_all(self):
        with self._lock:
            ids = list(self.friends)
            self.invites, self.out = [], []
        for id in ids:
            self.drop(id)
        with self._lock:
            self._save()
        self._changed()

    # ---------- sending ----------
    def send(self, friend, kind: str, body: dict) -> str:
        """Have it reach that friend's Jarvis (an id, or what `find` gives). The message's number. Raises NotSent if it can't even set off."""
        id = friend["id"] if isinstance(friend, dict) else friend
        if not KIND.fullmatch(kind) or kind in ("got", "bye"):
            raise ValueError(kind)
        if len(json.dumps(body, ensure_ascii=False).encode()) > MOST:
            raise NotSent("It's too long for me to send to another Jarvis.")
        with self._lock:
            if id not in self.friends:
                raise NotSent("You aren't connected with that Jarvis any more.")
            if len(self.out) >= MOST_WAITING:
                raise NotSent("Too much is waiting to go to other Jarvises already.")
            m = {"id": secrets.token_hex(8), "to": id, "kind": kind, "body": body, "at": self.clock(), "next": 0, "times": 0, "tried": 0}
            try:
                self._parts_of(m["id"], kind, body, m["at"])
            except ValueError:
                raise NotSent("It's too long for me to send to another Jarvis.") from None
            self.out.append(m)
            try:
                self._save()
            except OSError:
                self.out.remove(m)
                raise NotSent("I couldn't write it down, so nothing was sent.") from None
        self._wake.set()
        return m["id"]

    def on_its_way(self, id: str) -> str:
        """How far a message got: "waiting" (it hasn't left here), "left" (their Jarvis hasn't fetched it yet) or "" (it is there, or was given up)."""
        with self._lock:
            m = next((m for m in self.out if m["id"] == id), None)
            return "" if not m else "left" if m["times"] else "waiting"

    def take_back(self, id: str):
        """Don't hand it over again."""
        with self._lock:
            self.out = [m for m in self.out if m["id"] != id]
            self._save()

    @staticmethod
    def _parts_of(id: str, kind: str, body: dict, at: float) -> list[bytes]:
        whole = zlib.compress(json.dumps(body, ensure_ascii=False, separators=(",", ":")).encode(), 9)
        cuts = [whole[i:i + PART] for i in range(0, len(whole), PART)]
        if len(cuts) > MOST_PARTS:
            raise ValueError("too long")
        return [json.dumps({"i": id, "k": kind, "t": int(at), "n": n, "of": len(cuts)}, separators=(",", ":")).encode() + b"\n" + c for n, c in enumerate(cuts)]

    def _sealed(self, key: bytes, topic: str, id: str, kind: str, body: dict, at: float | None = None) -> list[str]:
        return [lock(key, topic, p) for p in self._parts_of(id, kind, body, self.clock() if at is None else at)]

    def tend(self) -> float:
        """Hand over what is due. The seconds until something is due again."""
        now, nothing = self.clock(), 3600.0
        with self._lock:
            before = len(self.invites), len(self.out), len(self.byes)
            self.byes = [b for b in self.byes if now - b["at"] <= KEEP]
            self.invites = [i for i in self.invites if i["until"] > now]
            old = [m for m in self.out if now - m["at"] > KEEP]
            self.out = [m for m in self.out if m not in old]
            late = [(k, f) for k, f in self.friends.items() if f.get("join") and f["join"]["until"] < now]
            told = [self.get(k) for k, _ in late]
            for k, _ in late:
                self.friends.pop(k)
            if late or before != (len(self.invites), len(self.out), len(self.byes)):
                self._save()
            jobs = [(f["join"], k, None) for k, f in self.friends.items() if f.get("join")] + [(m, m["to"], m) for m in self.out] + [(b, "", None) for b in self.byes]
        for f in told:
            self.ended(f, "late")
        if now < self._rest:
            return self._rest - now
        soonest = now + nothing
        for job, to, m in sorted(jobs, key=lambda j: j[2]["at"] if j[2] else 0):
            if job["next"] <= now and not self._stop.is_set():
                f = self.friends.get(to)
                if to and not f:
                    continue
                try:
                    if not to:
                        for sealed in self._sealed(_bytes(job["key"]), job["topic"], job["id"], "bye", {}, job["at"]):
                            self.relay.post(job["topic"], sealed)
                    elif m:
                        key, topic = self._ways(f, True)
                        for sealed in self._sealed(key, topic, m["id"], m["kind"], m["body"], m["at"]):
                            self.relay.post(topic, sealed)
                    else:
                        root = _bytes(f["secret"])
                        self.relay.post(self._door(_bytes(job["secret"])), f"{f['ours']}.{_b64(derive(root, 'join'))}")
                    job["times"], job["tried"], job["next"] = job["times"] + 1, 0, now + HELD
                except Refused as e:
                    job["tried"] = job.get("tried", 0) + 1
                    job["next"] = now + max(e.wait, WAITS[min(job["tried"], len(WAITS)) - 1])
                    if job["tried"] == 1 or e.wait:
                        print(f"[friends] not handed over yet: {e}")
                    if e.wait:
                        self._rest = now + e.wait
                        break
                finally:
                    with self._lock:
                        self._save()
            soonest = min(soonest, job["next"])
        return max(1.0, soonest - self.clock())

    @staticmethod
    def _door(secret: bytes) -> str:
        """Where whoever has an invitation knocks."""
        return topic_of(derive(secret, "door"))

    # ---------- what comes ----------
    def on(self, kind: str, handler):
        """handler(friend, body): friend is {"id", "name", "sure"}. It is called on the letterbox's own thread, once for each. If it
        raises, the message isn't taken as arrived, and comes again."""
        self._handlers[kind] = handler

    def topics(self) -> dict[str, tuple]:
        with self._lock:
            now = self.clock()
            return {**{self._ways(f, False)[1]: ("friend", k) for k, f in self.friends.items()}, **{self._door(_bytes(i["secret"])): ("invite", i) for i in self.invites if i["until"] > now}}

    def came(self, topic: str, sealed: str):
        """One message from the relay. Anybody can have put it there."""
        where = self.topics().get(topic)
        if not where or len(sealed) > 4_200:
            return
        if where[0] == "invite":
            self._joins(where[1], sealed)
            return
        id, f = where[1], self.friends.get(where[1])
        words = unlock(self._ways(f, False)[0], topic, sealed) if f else None
        head, _, part = (words or b"").partition(b"\n")
        try:
            h = json.loads(head)
            number, kind, at, n, of = h["i"], h["k"], h["t"], h["n"], h["of"]
            fine = re.fullmatch(r"[0-9a-f]{16}", number) and KIND.fullmatch(kind) and all(type(x) is int for x in (at, n, of)) and 0 <= n < of <= MOST_PARTS
        except (ValueError, KeyError, TypeError):
            return
        now = self.clock()
        if not fine or not now - KEEP - CLOCKS < at < now + CLOCKS:
            return
        if f"{id} {number}" in self.seen:  # our "got" may have been lost
            if n == of - 1 and kind not in ("got", "bye") and now - self.seen[f"{id} {number}"] > ANSWER_AGAIN:
                self.seen[f"{id} {number}"] = now
                self._say_got(id, number, True)
            return
        with self._lock:
            mine = self._parts.setdefault(id, {})
            got = mine.setdefault(number, {})
            got[n] = part
            while len(mine) > 6:  # begun and never finished
                mine.pop(next(iter(mine)))
            if len(got) < of:
                return
            mine.pop(number, None)
        try:
            z = zlib.decompressobj()
            whole = z.decompress(b"".join(got[i] for i in range(of)), MOST * 2)
            body = json.loads(whole) if z.eof else None
        except (zlib.error, ValueError, KeyError, RecursionError):
            body = None
        if isinstance(body, dict):
            self._arrived(id, number, kind, body)

    def _arrived(self, id: str, number: str, kind: str, body: dict):
        now, first = self.clock(), False
        with self._lock:
            f = self.friends.get(id)
            if not f:
                return
            if not f.get("sure"):
                f["sure"], first = True, True
                f.pop("join", None)
            if kind != "got":
                hour = self._hourly[id] = [t for t in self._hourly.get(id, []) if now - t < 3600]
                if len(hour) >= MOST_HOURLY:
                    return  # not said to have arrived, so it comes again
                hour.append(now)
        friend, known = self.get(id), True
        if kind == "got":
            done = str(body.get("i"))
            with self._lock:
                m = next((m for m in self.out if m["id"] == done and m["to"] == id), None)
                self.out = [o for o in self.out if o is not m]
            if m and body.get("ok") is False:
                self.unknown(friend, m["kind"])
        elif kind == "bye":
            self.drop(id, tell=False)
            self.ended(friend, "bye")
            return
        elif kind != "hi":
            known = kind in self._handlers
            if known:
                self._handlers[kind](friend, body)
        with self._lock:
            self.seen[f"{id} {number}"] = now
            self._save()
        self.log(friend="came", kind=kind, known=known)
        if kind != "got":
            self._say_got(id, number, known)
        if first and not self._twice(id):
            self.connected(friend)

    def _say_got(self, id: str, number: str, ok: bool):
        f = self.friends.get(id)
        if not f:
            return
        try:
            key, topic = self._ways(f, True)
            for sealed in self._sealed(key, topic, secrets.token_hex(8), "got", {"i": number, "ok": ok}):
                self.relay.post(topic, sealed)
        except Refused as e:  # it comes again, and is answered then
            print(f"[friends] couldn't say it arrived: {e}")

    # ---------- all the time ----------
    def _changed(self):
        self._wake.set()
        line, self._line = self._line, None
        if line:  # the listener opens another, with the right topics. Closing waits for the relay's answer, so not on the caller's time
            threading.Thread(target=self._hang_up, args=(line,), name="friends hang up", daemon=True).start()

    @staticmethod
    def _hang_up(line):
        try:
            line.close()
        except Exception as e:
            print(f"[friends] {e.__class__.__name__}")

    def _listen(self):
        tries = 0
        while not self._stop.is_set():
            topics = self.topics()
            if not topics:
                self._stop.wait(2)
                continue
            line = None
            try:
                line = self.relay.open(list(topics), str(int(self.heard) - 60) if self.heard else "all")
                self._line = line
                if self.topics().keys() != topics.keys():  # changed meanwhile
                    continue
                for said in iter(line.recv, ""):
                    tries = 0
                    d = json.loads(said)
                    if d.get("event") == "message":
                        self._one(d)
                    if self._stop.is_set() or self._line is not line:
                        break
                if self._line is line:
                    raise ConnectionError("the relay hung up")
            except Exception as e:  # a line that drops is nothing out of the ordinary
                if self._line is line and not self._stop.is_set():
                    tries += 1
                    if tries == 3:
                        print(f"[friends] can't reach the relay: {e.__class__.__name__}")
                    self._stop.wait(WAITS[min(tries, len(WAITS)) - 1])
            finally:
                if line:
                    try:
                        line.close()
                    except Exception:
                        pass

    def _one(self, d: dict):
        try:
            self.came(str(d.get("topic")), str(d.get("message") or ""))
            at = d.get("time")
            if isinstance(at, int) and at > self.heard:
                self.heard = float(at)
        except Exception as e:
            print(f"[friends] {e.__class__.__name__}: {e}")

    def _send_all(self):
        while not self._stop.is_set():
            self._wake.clear()
            try:
                wait = self.tend()
            except Exception as e:
                print(f"[friends] {e.__class__.__name__}: {e}")
                wait = 60.0
            self._wake.wait(min(wait, 3600))

    def start(self):
        for run in (self._listen, self._send_all):
            t = threading.Thread(target=run, name="friends", daemon=True)
            t.start()
            self._threads.append(t)

    def close(self):
        self._stop.set()
        self._changed()


def make_friends(cfg, keep: bool = True) -> Friends | None:
    """From `friends:` in config.yaml. On when it's missing; nothing goes anywhere until the user has connected someone."""
    f = cfg.raw.get("friends") or {}
    if not f.get("enabled", True):
        return None
    server = str(f.get("server") or SERVER).strip()
    if not re.fullmatch(r"https?://[\w.-]+(?::\d+)?/?", server):
        print("(friends: the server in config.yaml isn't an address, so the usual one is used)")
        server = SERVER
    folder = cfg.path(cfg.codex.get("workspace", "./workspace"))
    return Friends(folder / ".jarvis_friends.json" if keep else None, Relay(server), str(cfg.raw.get("user_real_name") or ""))
