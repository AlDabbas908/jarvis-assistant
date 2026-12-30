"""“Host a Minecraft server for us.” He sets one up on this computer, lets in the friends the user picked, copies the world and shuts it when they are done.

The server's files are minecraft_files.py's, and the program that runs it and the way in are minecraft_keeper.py's, where it says how friends get in and nobody else does.
Here is what is said, who is invited, and what the friends' Jarvises tell each other (friends.py):

    the host's Jarvis                                       the friend's
    invite {v}                       ->                     asks its user, and nothing is told if they don't want to
                                     <-                     join {name, key}: the name they play under, and the key they'll call with
    open {host, relay, v}            ->                     asks, or goes straight in just after that yes. Each time the server is up
    closed                           ->                     each time it shuts
    end                              ->                     they are off the list

- Minecraft's licence is accepted by the user, at this computer, or there is no server. "Always allow" doesn't cover that, nor an invitation.
- Each friend is invited by name, with a yes. What comes from someone who wasn't is let go. One friend has one Minecraft name.
- All that a friend's Jarvis sends is looked at letter by letter and only put down: a name, a key, a version, an address of iroh's own relays.
- Taking someone off the list needs no yes, and is done at once.

Kept in workspace/.jarvis_game_server.json, with the keys, and the world in workspace/minecraft.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import secrets
import socket
import subprocess
import sys
import tempfile
import threading
import urllib.request
import zipfile
from contextlib import contextmanager
from datetime import datetime, timedelta
from pathlib import Path

from . import failures
from .actions.pc import ActionError
from .actions.runner import plain
from .alerts import _and
from .friend_talk import people
from .friends import NotSent
from .minecraft_files import EULA, NAME, OLDEST, PORT, VERSION, Files, Player, Trouble, key, own_name, player
from .minecraft_keeper import RELAYS, _alone
from .reminders import say_when

KIND = "game_server"
MOST_GUESTS = 9
MOST_OFFERS = 5                   # from one friend in a day
MOST_TOLD = 12                    # things one friend may have said to the user in a day
STRAIGHT_IN = timedelta(hours=2)  # after a yes to the invitation, the first time it is up needs no second one
OPEN_FOR = timedelta(hours=12)    # that a server was up says nothing after this
HEX = re.compile(r"[0-9a-f]{64}")
AT_IT = "That's something I need you at this computer for."

# iroh (MIT and Apache-2.0), the way between two computers. It isn't in the lock files, as it has no build for older Macs and those would stop installing.
# From its page on PyPI, version 2.0.0: system -> size, SHA-256, where.
IROH = "2.0.0"
KIT = {
    "win-amd64": (6320551, "91c3bd322c344b1b348243749bbee4345cbd1c34d8638936647774b10bc80fe2", "c9/77/e03239294454376d40a42df636c7da2b6a281b1e99d3f6f7570ed37715a8/iroh-2.0.0-py3-none-win_amd64.whl"),
    "mac-arm64": (5942789, "7ffc22cc57573ba6ee11464d73c2986c29211ba03a87051613136cc81fede1e6", "ca/0c/a3612f2e14b807164a01f868f769878400e078785fcb44af2beb0d7a49e7/iroh-2.0.0-py3-none-macosx_11_0_arm64.whl"),
    "linux-x86_64": (7208451, "b7478b1583ea3f8d594a7ab3f9bc78d067f614ad6649ed2d2a14d793f3b72cf2", "ba/f0/eb5d4c238ebe3ff305db71c87e153948b673fde792e8624df94f4ae5c227/iroh-2.0.0-py3-none-manylinux_2_28_x86_64.whl"),
}
FROM = "https://files.pythonhosted.org/packages/"
HOSTS = ("piston-meta.mojang.com", "piston-data.mojang.com", "api.minecraftservices.com", "www.minecraft.net", "files.pythonhosted.org")

# ---------- what is said ----------
_LEAD = r"(?:(?:please|jarvis|can you|could you|will you|would you|i want you to|i need you to|i want to|i'd like (?:you )?to|let's|let us|go ahead and|go and|hey|just) )*"
_MC = r"(?:mine ?craft|mind craft)"
_OUR = r"(?:(?:the|my|our|this|that|a|an|his|her|their) )?(?:new |private |own |little )?"
_SERVER = rf"{_OUR}{_MC} (?:server|world|realm)"
_PLAYED = rf"{_OUR}{_MC} server"  # a world of the user's own can have mods (mods.py)
_MOD = r"(?:mods?|plugins?|mod ?packs?|data ?packs?|shaders?|sodium|lithium|iris|optifine|fabric|forge|paper|bukkit|spigot)"
_TAIL = r"(?: (?:please|now|again|for me|for tonight|tonight|right now|on (?:my|this|the) (?:pc|computer|laptop|mac)|back up))*"
_WHO = r"(?P<who>(?!(?:the|this|that|it|us|you|a|an|everyone|everybody|anyone|anybody|someone) ?\b)[\w][\w ,'&-]{0,80}?)"
_FORMS = [(kind, re.compile(p)) for kind, p in (
    ("name", r"(?:my (?:name (?:in|on) minecraft|minecraft (?:name|username|user name|gamertag|account)) is|(?:in|on) minecraft (?:i'm|i am|my name is)(?: called)?) (?P<name>.+)"),
    ("restore", rf"{_LEAD}(?:restore|go back to|bring back|roll back(?: to)?|load|put back) (?:(?:the|my|our|an?) )?(?:(?P<w1>yesterday)'?s? |(?P<w2>last|latest|previous|older|old|earlier) )?(?:(?:backup|copy) of )?(?:{_SERVER}|{_OUR}{_MC})?(?: (?:backup|copy|from the backup|to the (?:last |latest )?(?:backup|copy)))?(?: ?(?:from |to |of |as it was )?(?P<w3>yesterday|today|this morning|last night|an hour ago|(?:last )?(?:mon|tues|wednes|thurs|fri|satur|sun)day))?{_TAIL}"),
    ("mods", rf"{_LEAD}(?:(?:add|put|stick|get|use|load|set up) (?:.+ )?{_MOD}(?: .+)?|(?:install|download) .+) (?:to|on|onto|into|in|for|with) {_PLAYED}{_TAIL}|"
             rf"(?:can|could|does|will|would|may) (?:{_PLAYED} (?:have|take|use|run|support|get|work with)|(?:i|we|you) (?:add|put|install|use|have|play with)) (?:any |some |my |our )?{_MOD}(?: (?:to|on|onto|in|with) {_PLAYED})?"),
    ("copy", rf"{_LEAD}(?:back ?up|make a (?:backup|copy) of|save(?: a copy of)?|copy) {_SERVER}{_TAIL}"),
    ("update", rf"{_LEAD}(?:update|upgrade) {_SERVER}(?: to (?:the )?(?:(?:latest|newest)(?: version)?|(?:version )?(?P<v>\d[\d.]*)))?{_TAIL}"),
    ("leave", rf"{_LEAD}(?:leave|disconnect(?: me)? from|get off|quit|get me off) {_WHO}(?:'s|s') (?:{_MC} )?(?:server|world){_TAIL}"),
    ("join", rf"{_LEAD}(?:join|connect(?: me)? to|get me (?:on|in|into|onto)|let me (?:on|in|into|onto)|put me (?:on|in)|open) {_WHO}(?:'s|s') {_MC} (?:server|world){_TAIL}"),
    ("remove", rf"{_LEAD}(?:(?:remove|kick|ban|block) {_WHO}(?: (?:off|out|out of|from|off of))? {_SERVER}|(?:take|get|throw) {_WHO.replace('who', 'who3')} (?:off|out of|from|off of) {_SERVER}|(?:don't|do not|stop) (?:let|letting) {_WHO.replace('who', 'who2')} (?:on|in|into|onto|join|play on) {_SERVER}(?: any ?more)?){_TAIL}"),
    ("invite", rf"{_LEAD}(?:(?:invite|add|get|bring) {_WHO} (?:to|on|onto|into|in) {_SERVER}|(?:let|have) {_WHO.replace('who', 'who2')} (?:join|on|in|into|onto|play on|come on) {_SERVER}|(?:send|give) {_WHO.replace('who', 'who3')} (?:an? |the )?invit(?:e|ation) to {_SERVER}){_TAIL}"),
    ("stop", rf"{_LEAD}(?:(?:stop|shut|shut ?down|close|close down|end|turn off|switch off|kill|quit) (?:hosting )?{_SERVER}(?: down| off)?|(?:turn|shut|switch) {_SERVER} (?:off|down)|(?:we're|we are|i'm|i am) (?:done|finished) (?:with|playing(?: on)?|on) (?:{_SERVER}|{_MC})){_TAIL}"),
    ("where", rf"(?:how (?:do|can|does|will|should|would) (?:i|we|he|she|they|my friends?|people) (?:join|connect to|get (?:on|in|into|onto)|play on) {_SERVER}|what(?:'s| is) the (?:address|ip|ip address)(?: (?:of|for) {_SERVER})?(?<=server))"),
    ("state", rf"(?:(?:who(?:'s| is| are)|how many (?:people |friends |players )?are|is (?:any ?(?:one|body)|some ?(?:one|body))) (?:on|in|playing on|online on) {_SERVER}(?: (?:now|right now|just now))?|(?:is|how(?:'s| is)) {_SERVER} (?:up|on|running|open|ready|going|doing|still (?:up|on|running))(?: yet| now)?|"
              rf"who (?:is|have i|did i|can|may) (?:invited?|join|allowed|get)(?: (?:to|on|in|onto|into))? {_SERVER}|how(?:'s| is) {_SERVER})"),
    ("host", rf"{_LEAD}(?:host|start|start up|run|set up|set|make|make me|make us|create|open|open up|launch|spin up|put up|build|turn on|boot up|get)(?: up)?(?: (?:me|us))? {_SERVER}(?: (?:up|going|running|on))*(?: (?:on|with|in|running|for)(?: minecraft)?(?: version)? (?P<v>\d[\d.]*))?"
             rf"(?:(?: (?:for|with|so (?:that )?i can play with|to play (?:on )?with))(?: (?:us|me|my friends|friends|me and my friends|us all|all of us|(?:(?:me|us|myself) and )?{_WHO}(?: and (?:me|i))?)))?{_TAIL}"),
)]
_NOT_NAMES = re.compile(r"(?:me|us|myself|(?:my |some |our )?(?:friends?|mates?|class|family|group)|school|tonight|later|tomorrow|fun|free|the .+)", re.I)


class Asked:
    def __init__(self, kind: str, who=(), text: str = ""):
        self.kind, self.who, self.text = kind, list(who), text

    def __repr__(self):
        return " ".join(filter(None, (self.kind, "+".join(self.who), self.text)))


def understand(text: str) -> Asked | None:
    """What `text` wants of a Minecraft server, or None."""
    if not re.search(r"\bmine? ?d? ?craft\b", text, re.I):  # what isn't about it costs nothing
        # "Leave Omar's server" is only this when there is one; game_server.handle sees to that
        if not re.fullmatch(rf"{_LEAD}(?:leave|disconnect(?: me)? from) .+(?:'s|s') server[.!]?", text.strip(), re.I):
            return None
    said = " ".join(plain(text.replace("’", "'")).split()).strip(" .!?")
    low = said.casefold()
    if len(low.split()) > 25:
        return None
    for kind, rx in _FORMS:
        m = rx.fullmatch(low)
        if not m:
            continue
        got = m.groupdict()
        if kind == "name":
            return Asked(kind, text=said[m.start("name"):])
        if kind == "restore":
            return Asked(kind, text=got["w1"] or got["w3"] or "") if re.search(_MC, low) else None
        name = next((k for k in ("who", "who2", "who3") if got.get(k)), None)
        them = [n for n in people(said[m.start(name):m.end(name)]) if n and not _NOT_NAMES.fullmatch(n)] if name else []
        if name and not them and kind != "host":
            return None
        return Asked(kind, them, got.get("v") or "")
    return None


def _world_problem(error):
    if isinstance(error, zipfile.BadZipFile):
        return "That copy is damaged. Choose another copy."
    if isinstance(error, Trouble):
        return failures.advised(str(error), failures.recognise(str(error), failed=True))
    return failures.caught(error)


def spoken_name(said: str) -> str:
    """The Minecraft name in an answer: "it's Steve underscore 12" is Steve_12. "" if there's none."""
    t = re.sub(r"^(?:(?:it's|it is|i'm|i am|my name is|my name's|that's|that would be|called|yes|just|um|uh|the name is)[ ,]+)+", "", " ".join(said.split()).strip(" .!?"), flags=re.I)
    t = re.sub(r" ?\bunder ?scores?\b ?", "_", t, flags=re.I)
    if len(t.split()) > 4:
        return ""
    t = re.sub(r"[ -]", "", t)
    return t if NAME.fullmatch(t) else ""


def memory() -> int:
    """MB for the server: a quarter of the computer's, between 2 and 4 GB."""
    try:
        import psutil

        return max(2048, min(4096, psutil.virtual_memory().total // (4 << 20)))
    except Exception:
        return 2048


def _system() -> str:
    import platform

    arm = platform.machine().lower() in ("arm64", "aarch64")
    return ("win-" if sys.platform == "win32" else "mac-" if sys.platform == "darwin" else "linux-") + ("arm64" if arm else "amd64" if sys.platform == "win32" else "x86_64")


def _own_kit() -> Path | None:
    """The folder of the iroh he came with (friend_line.py needs it too), if it is the same version."""
    import importlib.metadata
    import importlib.util

    try:
        spec = importlib.util.find_spec("iroh")
        return Path(spec.origin).resolve().parent.parent if spec and spec.origin and importlib.metadata.version("iroh") == IROH else None
    except (importlib.metadata.PackageNotFoundError, ValueError):
        return None


def fetch_kit(folder: Path) -> Path:
    """Where iroh is, brought here if it isn't yet."""
    there = folder / f"iroh-{IROH}"
    if there.is_dir():
        return there
    if own := _own_kit():
        return own
    if _system() not in KIT:
        raise Trouble("This computer is too old a kind for the way friends come in, so only you can play on it")
    size, sha, where = KIT[_system()]
    folder.mkdir(parents=True, exist_ok=True)
    try:
        with urllib.request.urlopen(FROM + where, timeout=30) as r:
            data = r.read(size + 1)
    except OSError as e:
        raise Trouble("I couldn't fetch the part that lets friends in") from e
    if len(data) != size or hashlib.sha256(data).hexdigest() != sha:
        raise Trouble("The part that lets friends in isn't what it should be, so I've left it")
    with tempfile.TemporaryDirectory(dir=folder, prefix=".new-") as part:
        file = Path(part) / "kit.whl"
        file.write_bytes(data)
        with zipfile.ZipFile(file) as z:
            z.extractall(Path(part) / "kit")
        (Path(part) / "kit").replace(there)
    return there


def free_port(first: int = PORT) -> int:
    for port in (first, 0):
        with socket.socket() as s:
            if sys.platform != "win32":
                s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                s.bind(("127.0.0.1", port))
                return s.getsockname()[1]
            except OSError:
                continue
    raise Trouble("I can't find a free port")


class Keeper:
    """minecraft_keeper.py, running. heard(line) gets each thing it tells, and {"gone": True} at the end."""

    def __init__(self, job: dict, heard, kit: Path | None = None):
        root = Path(__file__).resolve().parent.parent
        env = {**os.environ, "PYTHONPATH": os.pathsep.join(str(p) for p in (root, kit) if p), "PYTHONIOENCODING": "utf-8"}
        self.p = subprocess.Popen([sys.executable, "-P", "-m", "jarvis.minecraft_keeper"], cwd=root, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                  start_new_session=os.name != "nt",  # Ctrl-C where Jarvis runs isn't for it: it stops by itself, in order
                                  creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        self._writing = threading.Lock()
        self.send(job)
        threading.Thread(target=self._read, args=(heard,), name="minecraft", daemon=True).start()

    def _read(self, heard):
        for raw in self.p.stdout:
            try:
                d = json.loads(raw)
            except ValueError:
                continue
            if isinstance(d, dict):
                heard(d)
        self.p.wait()
        heard({"gone": True})

    def send(self, line: dict):
        try:
            with self._writing:
                self.p.stdin.write(json.dumps(line).encode() + b"\n")
                self.p.stdin.flush()
        except (OSError, ValueError):  # it has gone. _read tells
            pass

    def close(self):
        """Its input ends, and it sees to the rest by itself."""
        try:
            with self._writing:
                self.p.stdin.close()
        except (OSError, ValueError):
            pass

    def wait(self, seconds: float) -> bool:
        try:
            self.p.wait(seconds)
            return True
        except subprocess.TimeoutExpired:
            return False


class GameServer:
    def __init__(self, runner, folder: Path, path: Path | None, talk=None, here=lambda: False, away=lambda: False, user: str = "sir", empty: float = 30, now=datetime.now,
                 files: Files | None = None, launch=Keeper, lookup=player, mine=own_name, kit=None):
        """talk: the FriendTalk, or None when there's no way to friends. here(): whether the user themselves is speaking at this computer.
        away(): whether what is said comes from elsewhere. empty: minutes without anybody after which it shuts."""
        self.runner, self.folder, self.path, self.talk, self.here, self.away, self.user, self.empty, self.now = runner, folder, path, talk, here, away, user, empty, now
        self.needs = lambda mb: None  # told how much memory the server is about to take, and 0 when it is down. Set by the brain
        self.files, self.launch, self.lookup, self.mine = files or Files(folder, now), launch, lookup, mine
        self.kit = kit or (lambda: fetch_kit(folder / "iroh"))
        self.ready = None       # says what came of something slow, once he is free (main.py)
        self.deeds = None
        self.eula, self.me, self.version = "", None, ""
        self.guests: list[dict] = []   # ours: {who, id, name, uuid, key, n, m, told}, name "" until they've said yes
        self.hosts: list[dict] = []    # theirs: {who, id, v, state (offered, no, in), secret, name, n, m, tell, open: {host, relay, at}, yes}
        self._offers: dict[str, list] = {}
        self._said: dict[str, list] = {}
        self.state = ""                # fetching, starting, up, stopping
        self.part = 0.0
        self.on: list[str] = []
        self.port, self.way, self.keeper = PORT, None, None
        self.lanes: dict[str, dict] = {}  # friend -> {"keeper", "port"}
        self.news: list[str] = []
        self._after: list = []         # what else to do once it is down
        self._wanted: list[str] = []   # whom they named when they had it set up
        self._asked_stop = False
        self._lock, self._down = threading.RLock(), threading.Event()
        self._down.set()
        self._load()
        if talk:
            talk.friends.on(KIND, self._came)
            talk.more.append(self.due)
            talk.forgotten.append(self.forget_friend)

    # ---------- what is kept ----------
    def _load(self):
        try:
            d = json.loads(self.path.read_text(encoding="utf-8")) if self.path and self.path.exists() else {}
            self.version = str(d.get("version") or "")
            try:
                accepted = datetime.strptime(d["eula"], "%Y-%m-%dT%H:%M:%S")
                self.eula = accepted.isoformat() if accepted <= self.now() else ""
            except (KeyError, ValueError, TypeError):
                self.eula = ""  # only the time written after a yes counts
            self.me = Player(**d["me"]) if d.get("me") else None
            def known(row, *fields):
                return (isinstance(row, dict) and all(isinstance(row.get(k), str) for k in ("who", "id", "name", *fields))
                        and all(type(row.get(k)) is int for k in ("n", "m")))

            self.guests = [g for g in d.get("guests") or [] if known(g, "uuid", "key")]
            self.hosts = [h for h in d.get("hosts") or [] if known(h, "v", "state", "secret", "tell", "yes")
                          and h["state"] in ("offered", "no", "in") and "open" in h
                          and (h["open"] is None or isinstance(h["open"], dict) and all(isinstance(h["open"].get(k), str) for k in ("host", "relay", "at")))]
        except (OSError, ValueError, TypeError, AttributeError, RecursionError) as e:
            print(f"(the game server: starting afresh, it couldn't be read: {e.__class__.__name__})")

    def _save(self):
        """Raises OSError if it can't."""
        if not self.path:
            return
        with self._lock:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            new = self.path.with_suffix(".new")
            with os.fdopen(os.open(new, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="utf-8") as f:  # it has keys in it
                json.dump({"eula": self.eula, "version": self.version, "me": vars(self.me) if self.me else None, "guests": self.guests, "hosts": self.hosts}, f, ensure_ascii=False)
            new.replace(self.path)

    def _keep(self):
        try:
            self._save()
        except OSError as e:
            print(f"(the game server: couldn't write it down: {e.__class__.__name__})")

    def forget_friend(self, who: str = ""):
        """That friend is gone, or everyone: they can't get in any more either."""
        with self._lock:
            had = [g for g in self.guests if not who or g["who"] == who]
            self.guests = [g for g in self.guests if g not in had]
            self.hosts = [h for h in self.hosts if who and h["who"] != who]
            lanes = [self.lanes.pop(k) for k in list(self.lanes) if not who or k == who]
            self._keep()
        for lane in lanes:
            lane["keeper"].close()
        if had:
            self._let_in(kick=[g["name"] for g in had if g["name"]])

    def rows(self) -> list[tuple[str, str]]:
        """For the page of what he keeps (known.py): the names, not the world."""
        return [*([("me", f"You play as {self.me.name}")] if self.me else []), *([("licence", "You accepted Minecraft's licence")] if self.eula else []),
                *[(g["id"], f"{self._called(g['who'])} may join yours{', as ' + g['name'] if g['name'] else ', once they say yes'}") for g in self.guests],
                *[(h["id"], f"{self._called(h['who'])} invited you to theirs" + (", and you didn't want to" if h["state"] == "no" else "")) for h in self.hosts]]

    def forget(self, ids=None):
        """These of its rows, or all."""
        with self._lock:
            gone = lambda id: ids is None or id in ids  # noqa: E731
            had, theirs = [g for g in self.guests if gone(g["id"])], [h for h in self.hosts if gone(h["id"])]
            self.guests, self.hosts = [g for g in self.guests if g not in had], [h for h in self.hosts if h not in theirs]
            lanes = [self.lanes.pop(h["who"]) for h in theirs if h["who"] in self.lanes]
            self.eula, self.me = "" if gone("licence") else self.eula, None if gone("me") else self.me
            self._save()
        for lane in lanes:
            lane["keeper"].close()
        self._let_in(kick=[g["name"] for g in had if g["name"]])
        for g in had:
            self._try_send(g, {"do": "end"})

    # ---------- what the user says ----------
    def busy(self) -> bool:
        return bool(self.state)

    def _friend(self, name: str) -> dict:
        if not self.talk:
            raise ActionError(f"The way to your friends' Jarvises is switched off, {self.user}, and that's how I'd let them in.")
        f = self.talk.friends.find(name)
        if not f:
            raise ActionError(f"I'm not connected with {name}'s Jarvis, {self.user}, and that's how I'd let them in safely. Say, connect me with {name}'s Jarvis, and I'll make an invitation.")
        return f

    def _called(self, who: str) -> str:
        return ((self.talk.friends.get(who) if self.talk else None) or {"name": "A friend"})["name"]

    def handle(self, text: str) -> str | None:
        """What to say to it, or None if it isn't about a Minecraft server. It may be a question, which then waits for its answer."""
        w = understand(text)
        if w is None or w.kind == "leave" and not (self.talk and (f := self.talk.friends.find(w.who[0])) and f["id"] in self.lanes):
            return None
        self.runner.moved_on()
        try:
            return getattr(self, "_" + w.kind)(w)
        except (ActionError, NotSent, Trouble) as e:
            return str(e) if isinstance(e, ActionError) else f"{str(e).rstrip('.')}, {self.user}."

    def _host(self, w: Asked) -> str:
        def restart():
            # The saved world still needs its version checked after shutdown.
            try:
                return self._host(w)
            except ActionError as e:
                return str(e)

        with self._lock:
            stopping = self.state == "stopping"
            if stopping:
                self._after = [restart]
        if stopping:
            return f"It's still saving the world, {self.user}. I'll start it again straight after."
        if self.state in ("fetching", "starting"):
            return self._state(w)
        if self.state == "up":
            if w.who:
                return self._invite(w)
            return f"It's up already, {self.user}. {self._how()}"
        if w.text and not VERSION.fullmatch(w.text):
            raise ActionError(f"I didn't catch which version of Minecraft you mean, {self.user}.")
        if w.text and self.version and self.files.has_world() and key(w.text) < key(self.version):
            raise ActionError(f"Your world was made in Minecraft {self.version}, {self.user}, and an older one can't open it. A copy from before may do: say, restore the Minecraft world from yesterday.")
        for n in w.who:  # better now than after the wait
            self._friend(n)
        return self._agree(w)

    def _agree(self, w: Asked) -> str:
        """Minecraft's licence first, which is the user's to accept and not his."""
        if self.eula:
            return self._who_am_i(w)
        if not self.here():
            return f"{AT_IT} Minecraft's licence is yours to accept, {self.user}, before I can host a server."
        try:
            self.runner.pc.open(EULA)
            seen = "I've opened it for you"
        except (ActionError, OSError, AttributeError):
            seen = "It's at minecraft.net/eula"

        def yes() -> str:
            if not self.here():
                raise ActionError(AT_IT)
            self.eula = self.now().isoformat(timespec="seconds")
            self._save()
            return self._who_am_i(w)
        q = self.runner._ask(f"To host one, you have to accept Minecraft's licence yourself, {self.user}. {seen}. Have you read it, and do you accept it?", yes, about="Accepting Minecraft's licence", themselves=True)
        self.runner.pending.refused = lambda: f"Very well, {self.user}. Then I can't host one, and nothing was set up."
        return q

    def _who_am_i(self, w: Asked) -> str:
        """The name they play under, or they couldn't get on their own server."""
        if self.me:
            return self._begin(w)
        return self._find_me(self.mine(), lambda: self._begin(w))

    def _find_me(self, name: str, then) -> str:
        found = self.lookup(name) if name else None
        if found:
            self.me = found
            self._keep()
            return then()
        lead = f"Mojang knows nobody called {name}. " if name else ""

        def answer(heard: str):
            got = spoken_name(heard)
            return (lambda: self._find_me(got, then)) if got else None
        q = self.runner._ask(f"{lead}What's your name in Minecraft, {self.user}? You can type it to me.", lambda: "", about="Your name in Minecraft")
        self.runner.pending.answer, self.runner.pending.needs = answer, True
        return q

    def _name(self, w: Asked) -> str:  # "my Minecraft name is ..."
        if not self.here():  # whoever has it may do anything on the server
            return AT_IT
        name = spoken_name(w.text)
        found = self.lookup(name) if name else None
        if not found:
            return f"Mojang knows nobody called {name or 'that'}, {self.user}. You can type it to me."
        self.me = found
        self._save()
        self._let_in()
        return f"Then you're {found.name}, {self.user}."

    def _begin(self, w: Asked) -> str:
        """Bring what isn't here yet, and start it. It is said when it's up."""
        with self._lock:
            if self.state:
                return self._state(w)
            self.state, self.part, self.on, self.way, self._asked_stop = "fetching", 0.0, [], None, False
            self._wanted = list(w.who)
            self._down.clear()
        first = not self.files.has_world()
        threading.Thread(target=self._bring, args=(w.text,), name="minecraft files", daemon=True).start()
        return f"I'm setting up your Minecraft server, {self.user}, from Mojang's own files. I'll tell you when it's ready." if first else f"I'm starting your Minecraft server, {self.user}. I'll tell you when it's up."

    def _bring(self, wanted: str):
        try:
            def at(part):
                self.part = part
            v = self.files.version(wanted or (self.version if self.files.has_world() else ""))
            java, jar = self.files.fetch(v, at, lambda: self._asked_stop)
            port = free_port()
            self.files.prepare(port, bool(self.eula))
            with self._lock:
                self.version, self.port = v.id, port
                self.files.allow(self._players(), self.me)
                self._save()
            self.files.tidy(v, java)
            kit = self._kit() if self.guests or self._wanted else None
            with self._lock:
                if self._asked_stop:
                    raise Trouble("I've stopped")
                self.state = "starting"
                self.needs(memory())
                self.keeper = self.launch({"what": "host", "folder": str(self.folder.resolve()), "java": str(java.resolve()), "jar": str(jar.resolve()), "version": v.id, "port": port, "memory": memory(),
                                           "guests": self._keys(), "empty": self.empty * 60}, self._heard, kit or self._kit_there())
        except Exception as e:  # whatever it was, it must not stay half begun
            why = str(e) if isinstance(e, Trouble) else failures.caught(e) if isinstance(e, OSError) else "Something in Mojang's files wasn't as I know it"
            print(f"(the game server: {e.__class__.__name__} while getting it ready)")
            asked = self._asked_stop
            for do in self._is_down():
                self._say(do)
            if not asked:
                self._say(lambda: f"I couldn't get the Minecraft server going, {self.user}. {why}.")

    def _kit(self) -> Path | None:
        """What friends come in by. Without it the server is only for the user."""
        try:
            return self.kit()
        except (Trouble, OSError, zipfile.BadZipFile) as e:
            self.news.append(f"{str(e) if isinstance(e, Trouble) else 'I could not set up the way in for your friends'}, {self.user}.")
            return None

    def _kit_there(self) -> Path:
        return self.folder / "iroh" / f"iroh-{IROH}"  # for a friend who is invited later

    def _say(self, finish):
        """Something that comes of itself: said once he is free."""
        if self.ready:
            self.ready(finish)
        elif said := finish():
            self.news.append(said)

    # ---------- what the keeper tells ----------
    def _heard(self, d: dict):
        """On the thread that reads it, one at a time."""
        if d.get("up"):
            with self._lock:
                self.state = "up"
            self._say(self._up)
        elif "on" in d:
            self.on = [n for n in d["on"] if isinstance(n, str) and NAME.fullmatch(n)]
        elif isinstance(d.get("way"), dict):
            self.way = d["way"]
            for g in list(self.guests):
                self._tell_open(g)
        elif d.get("trouble") == "way":
            self._say(lambda: f"The Minecraft server is up, {self.user}, but I can't open the way in for your friends.")
        elif "copied" in d:
            if d.get("asked") or not d["copied"]:
                self._say(lambda: f"The Minecraft world is backed up, {self.user}." if d["copied"] else f"I couldn't back up the Minecraft world, {self.user}. {str(d.get('error') or 'It was not saved in time')}.")
        elif "stopping" in d:
            with self._lock:
                self.state = "stopping"
            self._tell_closed()
        elif "stopped" in d:
            self._stopped = d
        elif d.get("gone"):
            d, self._stopped = getattr(self, "_stopped", None) or {"stopped": "fell", "clean": False}, None
            if self.way:
                self._tell_closed()
            after = self._is_down()
            why = d["stopped"]
            line = {"empty": f"Nobody was on the Minecraft server any more, {self.user}, so I've saved the world and shut it.",
                    "asked": "" if after else f"The Minecraft server is shut, {self.user}, and the world is saved.",
                    "closed": "", "busy": f"The Minecraft server from before is still shutting, {self.user}. Try again in a minute.",
                    "slow": f"The Minecraft server took too long to start, {self.user}, so I've shut it."}.get(why, f"The Minecraft server stopped by itself, {self.user}. Its world was last saved a few minutes ago at most.")
            if not d.get("clean", True) and why in ("asked", "empty"):
                line = f"The Minecraft server wouldn't shut, {self.user}, so I ended it. Its world was last saved a few minutes ago at most."
            if line:
                self._say(lambda: line)
            for do in after:
                self._say(do)

    def _is_down(self) -> list:
        with self._lock:
            self.state, self.on, self.way, self.keeper = "", [], None, None
            after, self._after = self._after, []
        self._down.set()
        self.needs(0)
        return after

    def _how(self) -> str:
        return f"In Minecraft {self.version}, choose Multiplayer, then Direct Connection, and type localhost{'' if self.port == PORT else f':{self.port}'}."

    def _up(self) -> str:
        if self.state != "up":  # it was shut again meanwhile
            return ""
        names, self._wanted = self._wanted, []
        said = f"Your Minecraft server is up, {self.user}. {self._how()}"
        coming = [self._called(g["who"]) for g in self.guests if g["name"]]
        said += f" {_and(coming)} can join too." if coming else " Nobody else can get in."
        if names:
            try:
                said += " " + self._invite(Asked("invite", names))
            except (ActionError, NotSent, Trouble) as e:
                said += f" {e}"
        elif not coming and self.talk:
            said += " To invite someone, say their name and: to the Minecraft server."
        return said

    # ---------- who may come ----------
    def _players(self) -> list[Player]:
        return [Player(g["name"], g["uuid"]) for g in self.guests if g["name"]]

    def _keys(self) -> list[str]:
        return [g["key"] for g in self.guests if g["name"]]

    def _let_in(self, kick=()):
        """The list as it is now, to the server and to the way in."""
        with self._lock:
            if self.version or self.files.server.is_dir():
                self.files.allow(self._players(), self.me)
            keeper = self.keeper
        if keeper:
            keeper.send({"guests": self._keys(), "do": "whitelist reload"})
            for name in kick:
                keeper.send({"do": f"kick {name}"})

    def _invite(self, w: Asked) -> str:
        them = [self._friend(n) for n in w.who]
        there = [f for f in them if any(g["who"] == f["id"] and g["name"] for g in self.guests)]
        them = [f for f in them if f not in there]
        if not them:
            return f"{_and([f['name'] for f in there])} can join already, {self.user}."
        if not self.eula or not self.version:
            raise ActionError(f"You have no Minecraft server yet, {self.user}. Say, host a Minecraft server for {_and([f['name'] for f in them])}.")
        if len(self.guests) + len(them) > MOST_GUESTS:
            raise ActionError(f"{MOST_GUESTS} friends is as many as I can let in, {self.user}.")
        names = _and([f["name"] for f in them])

        def go() -> str:
            if not self.here():
                raise ActionError(AT_IT)
            for f in them:
                g = {"who": f["id"], "id": secrets.token_hex(8), "name": "", "uuid": "", "key": "", "n": 0, "m": 0}
                with self._lock:
                    self.guests = [x for x in self.guests if x["who"] != f["id"]] + [g]
                try:
                    self._send(g, {"do": "invite", "v": self.version})
                except NotSent:
                    with self._lock:
                        self.guests = [x for x in self.guests if x is not g]
                    raise
            if self.keeper:  # it may have begun without the way in
                threading.Thread(target=self._kit, name="iroh", daemon=True).start()
            return f"I've invited {names}, {self.user}. I'll let {'them' if len(them) > 1 else names} in once {'they say' if len(them) > 1 else 'their Jarvis says'} yes."
        return self.talk._question(f"Shall I invite {names} to your Minecraft server? {'They' if len(them) > 1 else names} can play on it whenever it's up, until you say otherwise, and can find out your internet address.", go,
                                   about=f"Inviting {names} to your Minecraft server", to=names, words="an invitation to your Minecraft server")

    def _remove(self, w: Asked) -> str:
        them = [self._friend(n) for n in w.who]
        had = [g for g in self.guests if g["who"] in {f["id"] for f in them}]
        if not had:
            return f"{_and([f['name'] for f in them])} {'isn' if len(them) == 1 else 'aren'}'t on the list of your Minecraft server, {self.user}."
        with self._lock:
            self.guests = [g for g in self.guests if g not in had]
            self._keep()
        self._let_in(kick=[g["name"] for g in had if g["name"]])  # first of all, whether they can be told or not
        for g in had:
            self._try_send(g, {"do": "end"})
        return f"{_and([self._called(g['who']) for g in had])} can't get on your Minecraft server any more, {self.user}."

    # ---------- the rest of what can be said ----------
    def _mods(self, w: Asked) -> str:
        more = " One that only changes your own game does work there, such as Sodium: say, add Sodium to Minecraft." if getattr(getattr(self.runner, "brain", None), "mods", None) else ""
        return f"The server I host is Mojang's own, {self.user}, and takes no mods or plugins.{more}"

    def _state(self, w: Asked) -> str:
        if self.state == "fetching":
            return f"I'm still getting the Minecraft server ready, {self.user}: {int(self.part * 100)} percent of its files are here."
        if self.state == "starting":
            return f"The Minecraft server is starting, {self.user}. The first time it has to make the world."
        if self.state == "stopping":
            return f"The Minecraft server is saving the world and shutting, {self.user}."
        if not self.state:
            may = [self._called(g["who"]) for g in self.guests if g["name"]]
            return f"The Minecraft server isn't running, {self.user}." + (f" {_and(may)} can join when it is." if may else "")
        waiting = [self._called(g["who"]) for g in self.guests if not g["name"]]
        on = [next((self._called(g["who"]) for g in self.guests if g["name"] == n), "you" if self.me and n == self.me.name else n) for n in self.on]
        said = f"{_and(on)} {'is' if len(on) == 1 and on != ['you'] else 'are'} on it, {self.user}." if on else f"It's up, {self.user}, and nobody is on it just now."
        return said[:1].upper() + said[1:] + (f" {_and(waiting)} {'has' if len(waiting) == 1 else 'have'}n't answered the invitation yet." if waiting else "")

    def _where(self, w: Asked) -> str:
        if self.state != "up":
            return self._state(w)
        return f"{self._how()} Your friends come in through their own Jarvis, {self.user}: invite them by name."

    def _stop(self, w: Asked) -> str:
        if not self.state:
            return f"The Minecraft server isn't running, {self.user}."
        others = [n for n in self.on if not self.me or n != self.me.name]
        self.shut()
        return f"I'm saving the world and shutting the Minecraft server, {self.user}." + (f" {len(others)} of your friends {'was' if len(others) == 1 else 'were'} still on it." if others else "")

    def shut(self, wait: float = 0, after=None) -> bool:
        """Save and stop it, and then after(). Whether it is down, after that many seconds at most."""
        with self._lock:
            up, keeper = bool(self.state), self.keeper
            self._asked_stop, self._after = True, [after] if after and up else []
            if self.state == "fetching":
                self.state = "stopping"
        if keeper:
            keeper.send({"stop": True})
        if after and not up:  # it went down by itself just now
            self._say(after)
        return self._down.wait(wait) if wait else not self.state

    def _copy(self, w: Asked) -> str:
        if self.state == "up":
            self.keeper.send({"copy": True})
            return f"I'm backing up the Minecraft world, {self.user}. You can play on."
        if self.state:
            return self._state(w)
        with self._still():
            self.files.back_up(self.version)
        return f"The Minecraft world is backed up, {self.user}."

    @contextmanager
    def _still(self):
        """The world with nobody at it: a server from before he was started again may be saving it yet."""
        held = _alone(self.folder, 0)
        if not held:
            raise Trouble("The Minecraft server from before is still saving its world. Try again in a minute")
        with held:
            yield

    def _restore(self, w: Asked) -> str:
        copies, now = self.files.copies(), self.now()
        if not copies:
            return f"There's no copy of your Minecraft world yet, {self.user}."
        day = {"today": now.date(), "this morning": now.date(), "yesterday": now.date() - timedelta(days=1), "last night": now.date() - timedelta(days=1)}.get(w.text)
        names = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
        if (d := w.text.removeprefix("last ")) in names:
            day = now.date() - timedelta(days=(now.weekday() - names.index(d)) % 7 or 7)
        before = now - timedelta(hours=1) if w.text == "an hour ago" else None
        found = next(((at, p) for at, p in copies if (day is None or at.date() == day) and (before is None or at <= before)), None)
        if not found:
            return f"I have no copy from then, {self.user}. The newest is from {say_when(copies[0][0], now)}, and the oldest from {say_when(copies[-1][0], now)}."
        at, copy = found

        def put() -> str:
            with self._still():
                if self.files.has_world():
                    self.files.back_up(self.version, restoring=copy)
                v = self.files.restore(copy)
            with self._lock:
                self.version = v if VERSION.fullmatch(v) else self.version
                self._keep()
            return f"The Minecraft world is as it was {say_when(at, now)}, {self.user}. Say, start the Minecraft server, to play."

        def go() -> str:
            if self.away():
                raise ActionError(AT_IT)
            if not copy.exists():
                raise ActionError(f"That copy isn't there any more, {self.user}.")
            try:
                if not self.state:
                    return put()
            except (Trouble, OSError, zipfile.BadZipFile) as e:
                raise ActionError(f"The world is as it was, {self.user}. {_world_problem(e)}") from e
            self.shut(after=lambda: self._put_later(put))
            return f"I'm shutting the server first, {self.user}. I'll tell you when the world is back."
        return self.runner._ask(f"Shall I put the Minecraft world back to how it was {say_when(at, now)}? What was built since then goes, but I'll keep a copy of it.", go, about="Putting back a copy of the Minecraft world")

    def _put_later(self, put) -> str:
        try:
            return put()
        except (Trouble, OSError, zipfile.BadZipFile) as e:
            return f"I couldn't put the Minecraft world back, {self.user}, so it is as it was. {_world_problem(e)}"

    def _update(self, w: Asked) -> str:
        if not self.version or not self.files.has_world():
            return f"You have no Minecraft server yet, {self.user}. A new one gets the newest version."
        v = self.files.version(w.text)
        if key(v.id) <= key(self.version):
            return f"Your Minecraft server is on {self.version} already, {self.user}." + ("" if key(v.id) == key(self.version) else " A world can't go back to an older version.")

        def go() -> str:
            if self.away():
                raise ActionError(AT_IT)

            def on() -> str:
                try:
                    with self._still():
                        self.files.back_up(self.version)
                except (Trouble, OSError) as e:
                    return f"I couldn't copy the Minecraft world first, {self.user}, so I've updated nothing. {_world_problem(e)}"
                return self._begin(Asked("host", text=v.id))
            if not self.state:
                return on()
            self.shut(after=on)
            return f"I'm shutting it first, {self.user}, and then it comes back in Minecraft {v.id}."
        return self.runner._ask(f"Shall I update your Minecraft server from {self.version} to {v.id}? Everyone needs that version then, and the world can't go back, though I'll copy it first.", go, about="Updating the Minecraft server")

    # ---------- between friends' Jarvises ----------
    def _send(self, it: dict, body: dict):
        """it: a guest, or a host. Raises NotSent."""
        with self._lock:
            it["n"] += 1
            self._save()
        self.talk.friends.send(it["who"], KIND, {**body, "id": it["id"], "n": it["n"]})

    def _try_send(self, it: dict, body: dict):
        try:
            self._send(it, body)
        except (NotSent, OSError, AttributeError) as e:
            print(f"(the game server: a friend wasn't told: {e.__class__.__name__})")

    def _tell_open(self, g: dict):
        if self.way and g["name"] and self.state == "up":
            self._try_send(g, {"do": "open", "v": self.version, **self.way, "at": int(self.now().timestamp())})

    def _tell_closed(self):
        with self._lock:
            way, self.way = self.way, None
            them = [g for g in self.guests if g["name"]] if way else []
        for g in them:
            self._try_send(g, {"do": "closed"})

    def _came(self, friend: dict, body: dict):
        """From the letterbox. Anything may be in it. What isn't exactly as it should be is let go."""
        do, id, n = body.get("do"), body.get("id"), body.get("n")
        if not isinstance(id, str) or not re.fullmatch(r"[0-9a-f]{16}", id) or type(n) is not int or not 0 < n < 1_000_000 or not isinstance(do, str):
            return
        who, mine = friend["id"], do == "join"
        with self._lock:
            it = next((x for x in (self.guests if mine else self.hosts) if x["who"] == who and x["id"] == id), None)
            if it and n <= it["m"]:  # an earlier one that comes after a later one
                return
            if do == "invite" and not it:
                it = self._offered(who, id, body.get("v"))
            if not it:
                return
            was = dict(it)
            it["m"] = n
            fine = getattr(self, f"_it_{do}", lambda it, body: False)(it, body) if do in ("join", "open", "closed", "end") else do == "invite"
            if fine is False:
                it.update(was)
                return
            self._save()  # if this fails, it comes again
        if callable(fine):
            threading.Thread(target=fine, name="a friend's game", daemon=True).start()

    def _offered(self, who: str, id: str, v) -> dict | None:
        """Someone connected asks the user to their server."""
        now = self.now()
        times = self._offers[who] = [t for t in self._offers.get(who, []) if now - t < timedelta(days=1)]
        if not isinstance(v, str) or not VERSION.fullmatch(v) or key(v) < OLDEST or len(times) >= MOST_OFFERS:
            return None
        times.append(now)
        h = {"who": who, "id": id, "v": v, "state": "offered", "secret": "", "name": "", "n": 0, "m": 0, "tell": "invite", "open": None, "yes": ""}
        self.hosts = [x for x in self.hosts if x["who"] != who] + [h]
        return h

    # to the host
    def _it_join(self, g: dict, body: dict):
        name, their_key = body.get("name"), body.get("key")
        if not isinstance(name, str) or not NAME.fullmatch(name) or not isinstance(their_key, str) or not HEX.fullmatch(their_key):
            return False
        if name == g["name"] and their_key == g["key"]:
            return None
        if not self._may_tell(f"join {g['who']}", True):  # each one is a question to Mojang and a thing said to the user
            return False
        return lambda: self._joined(g, name, their_key)

    def _joined(self, g: dict, name: str, their_key: str):
        try:
            found = self.lookup(name)
        except Trouble as e:
            self.news.append(f"{self._called(g['who'])} wants to join your Minecraft server, {self.user}, but {str(e)[:1].lower()}{str(e)[1:]}. Invite them again later.")
            return
        with self._lock:
            if not any(x is g for x in self.guests):  # taken off meanwhile
                return
            if not found or self.me and found.uuid == self.me.uuid or any(x["uuid"] == found.uuid or x["key"] == their_key for x in self.guests if x is not g):
                if not g["name"]:
                    self.news.append(f"{self._called(g['who'])} said yes to your Minecraft server, {self.user}, but not with a name of their own that Mojang knows. Ask them, and invite them again.")
                return
            had = g["name"]
            g.update(name=found.name, uuid=found.uuid, key=their_key)
            self._keep()
        self._let_in(kick=[had] if had and had != found.name else [])
        if not had:
            self.news.append(f"{self._called(g['who'])} can join your Minecraft server now, {self.user}, as {found.name}.")
        self._tell_open(g)

    # to the friend
    def _age(self, stamp: str) -> timedelta:
        """A missing, damaged or future time can't stand for a recent answer."""
        if stamp:
            try:
                age = self.now() - datetime.strptime(stamp, "%Y-%m-%dT%H:%M:%S")
                if age >= timedelta(0):
                    return age
            except ValueError:
                pass
        return timedelta.max

    def _it_open(self, h: dict, body: dict):
        host, relay, v, at = (body.get(k) for k in ("host", "relay", "v", "at"))
        if h["state"] != "in" or not isinstance(host, str) or not HEX.fullmatch(host) or not isinstance(relay, str) or not RELAYS.fullmatch(relay) or not isinstance(v, str) or not VERSION.fullmatch(v) or key(v) < OLDEST or type(at) is not int:
            return False
        now = self.now()
        try:
            if not timedelta(-1) < now - datetime.fromtimestamp(at) < OPEN_FOR:
                return None
        except (OverflowError, OSError, ValueError):
            return False
        again, was = self.lanes.get(h["who"]), h["open"]
        h.update(v=v, open={"host": host, "relay": relay, "at": now.isoformat(timespec="seconds")})
        straight = self._age(h["yes"]) < STRAIGHT_IN
        h["yes"] = ""
        if again and "keeper" in again and was and was["host"] == host:  # the same server by another relay: whoever plays stays on
            h["tell"] = ""
            again["keeper"].send({"relay": relay})
            return None
        if again or straight:
            h["tell"] = ""
            return lambda: self._go_in(h, quiet=bool(again))
        h["tell"] = "open"

    def _it_closed(self, h: dict, body: dict):
        h["open"], h["tell"] = None, "" if h["tell"] == "open" else h["tell"]
        lane = self.lanes.pop(h["who"], None)
        if lane:
            self.news.append(f"{self._called(h['who'])}'s Minecraft server is shut, {self.user}.")
            return lane["keeper"].close

    def _it_end(self, h: dict, body: dict):
        self.hosts = [x for x in self.hosts if x is not h]
        lane = self.lanes.pop(h["who"], None)
        if h["state"] == "in":
            self.news.append(f"You're not on the list of {self._called(h['who'])}'s Minecraft server any more, {self.user}.")
        return lane["keeper"].close if lane else None

    # ---------- the friend's side ----------
    def _with(self, name: str) -> tuple[dict, dict | None]:
        f = self._friend(name)
        return f, next((h for h in self.hosts if h["who"] == f["id"]), None)

    def _join(self, w: Asked) -> str:
        f, h = self._with(w.who[0])
        if not h:
            return f"{f['name']} hasn't invited you to a Minecraft server, {self.user}. They can tell their Jarvis: invite you to the Minecraft server."
        if h["state"] != "in":
            return self._accept(h)
        if f["id"] in self.lanes:
            return self._there(h)
        if not h["open"]:
            h["yes"] = self.now().isoformat(timespec="seconds")
            self._keep()
            return f"{f['name']}'s Minecraft server isn't up just now, {self.user}. I'll connect you if it opens in the next two hours, and tell you if it does later."
        return self._go(h)

    def _leave(self, w: Asked) -> str:
        f, h = self._with(w.who[0])
        lane = self.lanes.pop(f["id"], None)
        if lane:
            lane["keeper"].close()
        return f"You're off {f['name']}'s Minecraft server, {self.user}."

    def _accept(self, h: dict) -> str:
        name = self._called(h["who"])

        def join(mine: str) -> str:
            found = self.lookup(mine) if mine else None
            if not found:
                q = self.runner._ask(f"{f'Mojang knows nobody called {mine}. ' if mine else ''}What's your name in Minecraft, {self.user}? You can type it to me.", lambda: "", about="Your name in Minecraft")
                self.runner.pending.answer = lambda heard: (lambda: go(got)) if (got := spoken_name(heard)) else None
                self.runner.pending.needs = True
                return q
            from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
            from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

            if not any(x is h for x in self.hosts):
                raise ActionError(f"{name} has taken that back, {self.user}.")
            secret = secrets.token_bytes(32)
            public = Ed25519PrivateKey.from_private_bytes(secret).public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)
            with self._lock:
                self.me = found
                h.update(state="in", secret=secret.hex(), name=found.name, tell="", yes=self.now().isoformat(timespec="seconds"))
            self._send(h, {"do": "join", "name": found.name, "key": public.hex()})
            return f"I've told {name}'s Jarvis that you're coming, as {found.name}. I'll connect you when it lets you in, {self.user}."

        def go(mine: str = "") -> str:
            if not self.here():
                raise ActionError(AT_IT)
            try:
                return join(mine or (self.me.name if self.me else self.mine()))
            except (Trouble, NotSent) as e:
                raise ActionError(f"{str(e).rstrip('.')}, {self.user}.") from e

        def no():
            h.update(state="no", tell="")
            self._keep()
            return f"Very well, {self.user}. I haven't told {name} anything."
        return self.talk._question(f"{name} invites you to their Minecraft server. It's Minecraft {h['v']}, the Java Edition, and {name} would learn your Minecraft name and could find out your internet address. Shall I say you're coming?", go,
                                   about=f"Joining {name}'s Minecraft server", refused=no, to=name, words="that you're joining, with your Minecraft name")

    def _go(self, h: dict) -> str:
        if self.away():
            raise ActionError(AT_IT)
        threading.Thread(target=self._go_in, args=(h,), name="to a friend's game", daemon=True).start()
        return f"I'm connecting you to {self._called(h['who'])}'s Minecraft server, {self.user}."

    def _go_in(self, h: dict, quiet: bool = False):
        name, way = self._called(h["who"]), h["open"]
        try:
            kit = self.kit()
        except (Trouble, OSError, zipfile.BadZipFile) as e:
            why = e if isinstance(e, Trouble) else 'A part of it could not be fetched'  # said later, when e is gone
            self._say(lambda: f"I can't connect you to {name}'s Minecraft server, {self.user}. {why}.")
            return
        lane: dict = {"port": 0}

        def heard(d: dict):
            now = self.lanes.get(h["who"]) is lane
            if d.get("joined") and now:
                lane["port"] = d["joined"]
                if not quiet:
                    self._say(lambda: self._there(h))
            elif "failed" in d and now:
                self.lanes.pop(h["who"], None)
                if lane["port"]:  # it did work, so the way may yet
                    self._say(lambda: f"I've lost the connection to {name}'s Minecraft server, {self.user}. To try again, say: join {name}'s Minecraft server.")
                    return
                h["open"] = None
                self._keep()
                self._say(lambda: f"I couldn't get through to {name}'s Minecraft server, {self.user}. It may be shut by now.")
            elif d.get("gone") and now:
                self.lanes.pop(h["who"], None)
        old = self.lanes.pop(h["who"], None)
        if old and "keeper" in old:
            old["keeper"].close()
            old["keeper"].wait(8)  # it has the port
        with self._lock:
            if not way or not h["open"] or h["open"]["host"] != way["host"] or h["who"] in self.lanes or not any(x is h for x in self.hosts):
                return
            self.lanes[h["who"]] = lane
            lane["keeper"] = self.launch({"what": "join", "host": way["host"], "relay": way["relay"], "secret": h["secret"], "port": (old or {}).get("port") or PORT}, heard, kit)

    def _there(self, h: dict) -> str:
        lane = self.lanes.get(h["who"])
        if not lane:
            return ""
        if not lane["port"]:
            return f"I'm still connecting you, {self.user}."
        return f"You're connected to {self._called(h['who'])}'s Minecraft server, {self.user}. In Minecraft {h['v']}, choose Multiplayer, then Direct Connection, and type localhost{'' if lane['port'] == PORT else ':' + str(lane['port'])}."

    # ---------- by himself ----------
    def _may_tell(self, who: str, spend: bool = False) -> bool:
        now = self.now()
        told = self._said[who] = [t for t in self._said.get(who, []) if now - t < timedelta(days=1)]
        if spend:
            told.append(now)
        return len(told) < MOST_TOLD

    def due(self) -> tuple | None:
        """As FriendTalk.due: the next thing to tell the user about it."""
        if self.news:
            text = self.news[0]
            return text, None, lambda: self.news.remove(text) if text in self.news else None
        for h in list(self.hosts):
            if not h["tell"] or not self._may_tell(h["who"]):
                continue
            name, tell = self._called(h["who"]), h["tell"]
            if tell == "open" and h["open"] and self._age(h["open"]["at"]) > OPEN_FOR:
                h["tell"], h["open"] = "", None
                continue

            def heard(h=h, tell=tell):
                self._may_tell(h["who"], True)
                h["tell"] = "" if h["tell"] == tell else h["tell"]
                self._keep()
            if tell == "invite":
                return f"{name} has a Minecraft server and wants you on it, {self.user}.", lambda h=h: self._accept(h), heard
            return f"{name}'s Minecraft server is up, {self.user}.", lambda h=h, name=name: self.runner._ask(f"Shall I connect you to {name}'s Minecraft server?", lambda: self._go(h), about=f"{name}'s Minecraft server"), heard
        return None

    def before_off(self) -> str:
        """What a shutdown of the computer would do to it, for the question (actions/power.py)."""
        return " Your Minecraft server is up, and I'll save its world and shut it first." if self.state in ("starting", "up", "stopping") else ""

    def close(self):
        """He closes. The keepers see to the world by themselves."""
        with self._lock:
            keeper, lanes = self.keeper, list(self.lanes.values())
            self._asked_stop = True
            self.lanes = {}
        if self.way:
            self._tell_closed()
        for k in [keeper, *(x["keeper"] for x in lanes)]:
            if k:
                k.close()


def make_game_server(cfg, brain, native: bool = True) -> GameServer | None:
    """From the `game_server:` section of the config. On when there is no such section."""
    set_ = cfg.raw.get("game_server") or {}
    if not set_.get("enabled", True) or not brain.actions:
        return None
    folder = Path(cfg.path(cfg.codex.get("workspace", "./workspace")))
    here = lambda: not (brain.away_speaker or brain.on_schedule or brain.perhaps_not_me or brain.always_allow.standing_in or brain.actions.last_moment.source == "computer")  # noqa: E731
    return GameServer(brain.actions, folder / "minecraft", folder / ".jarvis_game_server.json" if native else None, brain.friend_talk, here,
                      lambda: bool(brain.away_speaker or brain.on_schedule), str(cfg.raw.get("user_name", "sir")), float(set_.get("empty_minutes", 30)))
