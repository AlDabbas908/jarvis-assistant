"""Watching a video together with a friend, each at home: "watch this with Omar". A pause, play or jump on one side does the same on the other.

Nobody's video is sent anywhere. Each plays it from their own source, and only this goes between the two Jarvises, over their direct line (friend_line.py): which video
is meant, once, and then where it is and whether it runs. How the two are kept in step is watch_step.py.
- A YouTube video plays on Jarvis's own screen on both sides, so there is nothing for the friend to look for.
- Anything else, as on Netflix or in a file, each has to open themselves. "I'm ready" says that it is. That takes Windows, whose media controls he goes by (watch_players.py).

Both say yes first, to what it is, and "always allow" doesn't cover it. A no tells the other side nothing. What a friend's copy can then do is to stop, start and
move that one video, and nothing else: once something else is on, it is over, and they aren't told what. The name of a video is a stranger's words: said and shown as
theirs, never given to a model. That of a YouTube video is asked of YouTube, so nobody can call it something it isn't.

Nothing is kept: an offer is good for half an hour, and gone when he is closed.
"""
from __future__ import annotations

import json
import re
import secrets
import threading
import time
import urllib.parse
from contextlib import suppress
from dataclasses import dataclass, field

from . import failures
from .actions.pc import ActionError
from .actions.runner import plain
from .ask_video import aloud
from .conversation import unkept
from .friend_line import LineLost, possible
from .friend_talk import _LAST, _NOT_WHO, clean_words, people
from .friends import NotSent
from .pictures import OEMBED, unfit
from .video_words import tube_id
from .watch_players import Controls, OwnPlayer, TubePlayer, possible as can_own, video
from .watch_step import LONGEST, Step, number

KIND = "watch"
KEEP = 1800.0              # seconds an offer is good for
EARLY = 600.0              # and how far the clocks of two computers may be apart
MOST_TOLD = 6              # offers from one friend that he brings up in a day
AGAIN = (0, 4, 10, 20, 40, 60)   # seconds before the line is tried once more, longer each time
GIVE_UP = 300.0            # without a line for this long
OPENING = 900.0            # for the user to open it, too
ENDS = 60.0                # after the video is over, in case someone says "again"
BEAT = 4.0
SILENT = 20.0              # without a word, and the line is taken for gone
MOST_WORDS = 300           # from the other side in ten seconds
TICK = 0.1
_ID = re.compile(r"[0-9a-f]{16}")
_TUBE = re.compile(r"[\w-]{11}")

# ---------- understanding ----------
_POLITE = r"(?:(?:please|can you|could you|will you|can we|could we|let's|let us|i want to|i'd like to|i wanna|me and|and|then|now|so|ok|okay|help me) )*"
_FILM = r"(?:video|film|movie|episode|show|series|documentary|clip|trailer|stream|match|lecture|youtube video|anime|one)"
_IT = rf"(?P<what>it|this|that|(?:this|that|the|my)(?: \w+)? {_FILM}|(?:what|whatever)(?:'s| is) (?:on|playing|open)|what i(?:'m| am) watching|(?:netflix|disney ?(?:plus|\+)?|prime(?: video)?|youtube|vlc|crunchyroll))"
_HERE = r"(?P<own> (?:in|on) (?:my|the|this) (?:browser|tab|player|media player)| (?:in|on) (?:chrome|edge|firefox|netflix|vlc|disney ?(?:plus|\+)?|prime(?: video)?)| (?:right )?where it is)?"
_WHO = r"(?P<who>[\w][\w .,'&-]{0,70}?)"
_J = r"(?:'s|s'|')? (?:jarvis|computer|pc)"
_START = [re.compile(p, re.I) for p in (
    rf"{_POLITE}watch {_IT}{_HERE}(?: together)?(?: in (?:sync|step))? with {_WHO}(?:{_J})?{_HERE.replace('own', 'own2')}(?: together)?(?: in (?:sync|step))?",
    rf"{_POLITE}(?:play|put on|keep|see) {_IT}{_HERE}(?: together(?: in (?:sync|step))?| in (?:sync|step)) with {_WHO}(?:{_J})?", rf"{_POLITE}(?:play|put on|see) {_IT}{_HERE} with {_WHO}{_J}",
    rf"{_POLITE}(?:watch|start watching) (?:it )?(?:together )?with {_WHO}{_J}", rf"{_POLITE}(?:start|have|host|make|do) a watch ?(?:-| )?party with {_WHO}(?:{_J})?",
    rf"{_POLITE}(?:sync|synchroni[sz]e) {_IT} with {_WHO}(?:{_J})?")]
_STOP = re.compile(rf"(?:stop|quit|leave|end|cancel|finish)(?: (?:watching(?: (?:it|this))?(?: together)?(?: with {_WHO})?|(?:the|our|this) watch ?(?:-| )?party(?: with (?P<who2>[\w][\w .'-]{{0,40}}?))?))", re.I)
_READY = re.compile(r"(?:(?:ok|okay|yes|yep|right|now|and) )*(?:(?:i'm|i am|we're|it's|it is) ready(?: now)?|it(?:'s| is) open(?: now)?|ready(?: when you are)?|i(?:'ve| have)? (?:opened it|got it (?:open|up|on)|have it (?:open|up)|it open))", re.I)
_LEVEL = re.compile(r"(?:(?:we're|we are|it's|it is|the videos? (?:is|are)|he's|she's|they're) (?:all )?(?:out of (?:sync|step)|not in (?:sync|step))(?: (?:again|now))?|(?:get|put|bring) (?:us|it|them) (?:back )?(?:in(?:to)? (?:sync|step)|level)(?: again)?|re-?sync(?: (?:it|us|the videos?))?|sync (?:us|it)(?: up)?(?: again)?)", re.I)
_WHY = re.compile(r"(?:who|why)(?: did (?:it|you|the video)| has|'s)? (?:paused?|stop(?:ped)?|skip(?:ped)?|moved?)(?: (?:it|the video|that|this|there))?", re.I)
_STILL = re.compile(rf"(?:is|has) {_WHO} (?:still (?:there|watching|on)|watching|joined|here|there|in)(?: (?:yet|with me|it|now))*|(?:are we )(?:still )?(?:in (?:sync|step)|watching together)", re.I)
_JOIN = re.compile(rf"(?:join|watch (?:it|that|along) with|watch what) {_WHO}(?:'s (?:watch ?party|video)| (?:sent|offered|asked|wants to watch|is watching))?", re.I)
_LATER = re.compile(r"\b(?:to(?:night|morrow|day)|later|after|before|on|at|this|next|every|\w+day|weekend|soon)$|\b(?:on|at|this|next|every|after|before|in) \w+", re.I)  # that is a plan, not this video now
_ELSE = re.compile(rf"{_POLITE}(?:watch|put on|play) (?P<what>.{{2,60}}?) (?:together )?with {_WHO}{_J}", re.I)


@dataclass
class Asked:
    kind: str           # start, stop, ready, level, why, still, join or else
    who: list = field(default_factory=list)
    own: bool = False   # where they have it open, not on Jarvis's screen

    def __repr__(self):
        return f"{self.kind} {' + '.join(self.who)}{' own' if self.own else ''}".strip()


def understand(text: str) -> Asked | None:
    text = text.replace("’", "'")
    said = " ".join(plain(text).split())
    if (m := _LAST.search(text)) and not re.search(r"\bjarvis$", said, re.I):  # "watch this with Omar's Jarvis"
        said = f"{said} {m[1]}"
    if not said or len(said.split()) > 20:
        return None

    def who(name) -> list[str]:
        them = [] if not name or re.match(r"(?:the|your|this|that|our|a|an)\b", name, re.I) else people(name)
        return [] if not all(them) or any(_NOT_WHO.fullmatch(n) or _LATER.search(n) or len(n.split()) > 3 for n in them) else them
    for rx in _START:
        if m := rx.fullmatch(said):
            d = m.groupdict()
            own = bool(d.get("own") or d.get("own2")) or bool(re.match(r"(?:netflix|disney|prime|vlc|crunchyroll)", d.get("what") or "", re.I))
            return Asked("start", who(m["who"]), own) if who(m["who"]) else None
    if m := _STOP.fullmatch(said):
        return Asked("stop", who(m["who"] or m["who2"]))
    for kind, rx in (("ready", _READY), ("level", _LEVEL), ("why", _WHY)):
        if rx.fullmatch(said):
            return Asked(kind)
    for kind, rx in (("still", _STILL), ("join", _JOIN), ("else", _ELSE)):
        if m := rx.fullmatch(said):
            if m["who"] and not who(m["who"]):
                continue
            return Asked(kind, who(m["who"]))
    return None


def read_offer(body: dict) -> dict | None:
    """What another Jarvis offers to watch, or None if that isn't an offer."""
    tube, title, at, asked = body.get("tube"), body.get("title"), number(body.get("at"), 0, LONGEST), number(body.get("asked"), 0, 1e11)
    if not isinstance(tube, str) or tube and not _TUBE.fullmatch(tube) or not isinstance(title, str) or at is None or asked is None:
        return None
    return {"tube": tube, "title": clean_words(title, 100), "at": at, "asked": asked}


def _from(url: str) -> float:
    """Where a YouTube address starts: "t=95", "t=95s" or "t=1m35s"."""
    m = re.search(r"[?&#](?:t|start)=(?:(\d{1,2})h)?(?:(\d{1,3})m)?(?:(\d{1,6})s?)?(?:&|$)", url)
    return sum(int(x or 0) * by for x, by in zip(m.groups(), (3600, 60, 1))) * 1.0 if m else 0.0


@dataclass
class Room:
    """One video with one friend."""
    id: str
    who: str            # the friend's id
    mine: bool          # the user asked, the friend was asked
    tube: str           # YouTube's id for it, or "" for one each has open
    title: str          # "" if it has none
    at: float
    since: float        # when it was asked, by this computer's clock
    by: str = ""
    state: str = "asked"        # asked, opening (the user still has to have it open), starting, on
    msg: str = ""               # the offer, on its way
    told: bool = False
    looked: bool = False        # YouTube was asked what it is called
    fixed: bool = False
    player: object = None
    step: Step | None = None
    line: object = None
    lost: float | None = None   # since when there is no line
    tried: int = 0
    next: float = 0.0
    ringing: bool = False
    label: str = ""
    joined: bool = False
    opened: float = 0.0


class WatchTogether:
    def __init__(self, talk, lines, pictures=None, front=lambda: None, controls=Controls, own=can_own, here=lambda: True, game=lambda: "", clock=time.monotonic, wall=time.time):
        """talk: the FriendTalk. lines: friend_line.Lines. pictures: pictures.Pictures, his own screen's player, or None. front(): (address, title) of the web page in front, or None.
        controls(): opens Windows' media controls. here(): it is the user, at this computer. game(): the one that is on."""
        self.talk, self.lines, self.pictures, self.front, self.controls, self.own, self.here, self.game, self.clock, self.wall = talk, lines, pictures, front, controls, own, here, game, clock, wall
        self.room: Room | None = None          # what the user takes part in, or has asked for
        self.offers: list[Room] = []           # what friends have asked for
        self.known: set[str] = set()           # friends of whom the user knows that the two computers see each other's address
        self._told: dict[str, list[float]] = {}
        self._lock, self._stop = threading.RLock(), threading.Event()
        talk.friends.on(KIND, self._came)
        talk.more.append(self.due)
        talk.forgotten.append(self.forget)

    # ---------- words ----------
    @property
    def user(self) -> str:
        return self.talk.user

    def _name(self, r: Room) -> str:
        return (self.talk.friends.get(r.who) or {"name": "your friend"})["name"]

    @staticmethod
    def _what(r: Room) -> str:
        return unkept(f"“{r.title}”") if r.title else "a video"

    def _addresses(self, id: str) -> str:
        return "" if id in self.known else "The two computers connect directly for that, so each learns the other's internet address. "

    CANNOT = "This computer can't open a direct line to another, {user}. That needs a Windows PC, or a Mac with Apple's own chip."

    # ---------- what the user says ----------
    def handle(self, text: str) -> str | None:
        """What to say to it, or None if it isn't about watching with a friend."""
        w = understand(text)
        if w is None:
            return None
        them = [self.talk.friends.find(n) for n in w.who]
        r = self.room
        try:
            if w.kind in ("start", "join"):
                offered = next((o for o in self.offers if them and them[0] and o.who == them[0]["id"]), None)
                if offered and (w.kind == "join" or not self._found(w.own)):
                    self.talk.runner.moved_on()
                    return self._bring(offered)
                return self._start(w, them, text) if w.kind == "start" else None
            if w.kind == "else":
                return f"Put it on first, {self.user}, in front of you or on my screen, and then say, watch this with {them[0]['name']}." if them[0] else None
            if r is None and w.kind == "stop" and None not in them and (them or re.search(r"\b(?:together|party)\b", text, re.I)):
                return f"You're not watching anything with {them[0]['name'] if them else 'anyone'}, {self.user}."
            if r is None or None in them or them and them[0]["id"] != r.who:
                return None
            if w.kind == "stop":
                self.talk.runner.moved_on()
                name, asked = self._name(r), r.state == "asked"
                self._end(r, "left")
                return f"I've taken it back, {self.user}." if asked else f"You're watching on your own again, {self.user}. {name}'s goes on without you."
            if w.kind == "ready":
                return self._ready(r) if r.state == "opening" else None
            if w.kind == "still":
                return self._stands(r)
            if r.state != "on" or not r.step:
                return None
            if w.kind == "why":
                p = r.step.now_at
                if r.step.theirs:
                    return f"It's waiting for {self._name(r)}'s video to load, {self.user}."
                return None if not p else f"{'You' if p.mine else self._name(r)} did, {self.user}." if p.done else f"{'Yours' if p.mine else self._name(r) + chr(39) + 's'} was a little behind, {self.user}, so I brought them level."
            return f"There, {self.user}. {self._name(r)}'s goes to where yours is." if r.line and r.step.level() else f"I can't just now, {self.user}. {self._stands(r)}"
        except (ActionError, NotSent) as e:
            return str(e) if isinstance(e, ActionError) else f"{str(e).rstrip('.')}, {self.user}."

    def _stands(self, r: Room) -> str:
        name = self._name(r)
        if r.state == "asked":
            on_its_way = self.talk.friends.on_its_way(r.msg)
            return f"{name}'s Jarvis hasn't heard of it yet, {self.user}. Their computer is probably off." if on_its_way else f"{name} hasn't said yes yet, {self.user}."
        if r.state == "starting":
            return f"{name} is just coming, {self.user}."
        if r.state == "opening":
            return f"I'm waiting for you, {self.user}. Open {self._what(r)}, and say, I'm ready."
        if not r.line:
            return f"I've lost {name}'s computer, {self.user}, and I'm trying to get it back."
        s = r.step
        if s and (s.waiting or s.theirs):
            return f"{name} is there, {self.user}. It's waiting for {'yours' if s.waiting else 'theirs'} to be ready."
        return f"{name} is with you, {self.user}, and the two are in step."

    # ---------- asking a friend ----------
    def _found(self, own: bool) -> Room | None:
        """The video that is meant, as a Room without a friend."""
        def room(tube="", title="", at=0.0, by="", fixed=False):
            return Room("", "", True, tube, title, at, 0.0, by, fixed=fixed)
        up = self.pictures.showing() if self.pictures else None
        if up and up.kind == "video" and not own:
            v = up.items[up.at or 0]
            return room(v["id"], v["title"], 0.0, v["by"])
        page = None
        try:
            page = self.front()
        except Exception as e:  # not allowed to look, or the window has just closed
            print(f"[watching together] {e.__class__.__name__}: {e}")
        url, title = page or ("", "")
        if (it := tube_id(url)) and not own and self.pictures and self.pictures.stage:
            return room(it, title, _from(url))
        if not self.own():
            return None
        c = self.controls()
        try:
            seen = video(c.look())
        finally:
            c.close()
        host = (urllib.parse.urlsplit(url if "://" in url else f"https://{url}").hostname or "") if url else ""
        return room("", seen.title, seen.at, fixed="netflix." in host) if seen else None

    def _covered(self) -> str:
        """Why nothing can play on his own screen just now: the curtain that is up for a visitor (show.py), or for a screen that is shared (screen_share.py)."""
        stage = self.pictures.stage if self.pictures else None
        return "" if not getattr(stage, "presenting", False) else "you're sharing your screen" if stage.shared else "I have the show up"

    def _start(self, w: Asked, them: list, text: str) -> str | None:
        if None in them:
            name = next(n for n, f in zip(w.who, them) if f is None)
            if not re.search(r"\b(?:jarvis|party|together|sync|step)\b", text, re.I):
                return None  # they may only be saying what they'll do tonight
            self.talk.runner.moved_on()
            return f"I'm not connected with {name}'s Jarvis, {self.user}. Say, connect me with {name}'s Jarvis, and I'll make an invitation."
        self.talk.runner.moved_on()
        if len(them) > 1:
            return f"I can only keep it in step with one friend at a time, {self.user}. Who shall it be?"
        if not self.here():
            return f"Ask me that at the computer the video is on, {self.user}."
        if not possible():
            return self.CANNOT.format(user=self.user)
        friend = them[0]
        if self.room:
            if self.room.who == friend["id"] and self.room.state != "asked":
                return f"You're watching with {friend['name']} already, {self.user}. Say, stop watching together, and I'll ask again with this one."
            if self.room.state != "asked":
                return f"You're still watching with {self._name(self.room)}, {self.user}. Say, stop watching together, first."
        got = self._found(w.own)
        if got is None:
            return (f"I don't see a video, {self.user}. Put a YouTube video on my screen or in front of you" + (", or start one in your browser or the Media Player," if self.own() else "") +
                    f" and say, watch this with {friend['name']}." + ("" if self.own() else " On a Mac it has to be one from YouTube."))
        if got.tube and (why := self._covered()):
            return f"Not while {why}, {self.user}: my screen is covered, and that's where it would play. Ask me again afterwards."
        self._name_it(got)
        got.title = clean_words(got.title, 100)
        got.id, got.who = secrets.token_hex(8), friend["id"]
        how = "It plays on my screen, on both sides" if got.tube else f"{friend['name']} has to open it too, on their computer"
        hard = " Netflix doesn't let me move it, so when one of you skips, the other does that by hand." if got.fixed else ""
        wait = "" if friend["sure"] else f"{friend['name']} hasn't used your invitation yet, so it waits until then. "
        return self.talk._question(f"I'd ask {friend['name']} to watch {self._what(got)} with you. {how}, and a pause, play or skip on one does the same on the other.{hard} {wait}{self._addresses(friend['id'])}Shall I ask?",
                                   lambda: self._go(got, friend), f"Asking {friend['name']}'s Jarvis to watch a video together.", to=f"{friend['name']}'s Jarvis", words=got.title or "a video", asked=text)

    def _name_it(self, r: Room) -> bool:
        """What YouTube calls it. False if there is no such video any more."""
        if not r.tube or r.looked or not self.pictures:
            return True
        try:
            d = json.loads(self.pictures.get(f"{OEMBED}?{urllib.parse.urlencode({'format': 'json', 'url': f'https://www.youtube.com/watch?v={r.tube}'})}", 100_000))
            r.title, r.by = clean_words(str(d.get("title") or ""), 100), clean_words(str(d.get("author_name") or ""), 60)
        except Exception as e:
            print(f"[watching together] no name for it: {e.__class__.__name__}")
            if getattr(e, "why", "") == "gone":
                return False
            if not r.mine:
                r.title = ""  # only the friend's word for it
        r.looked = True
        return True

    def _go(self, r: Room, friend: dict) -> str:
        """After the yes."""
        if self.room:
            self._end(self.room, "left")
        r.since = self.clock()
        self._agree(r)
        with self._lock:
            self.room = r
        try:
            r.msg = self.talk.friends.send(friend, KIND, {"do": "offer", "id": r.id, "tube": r.tube, "title": r.title, "at": round(r.at, 1), "asked": round(self.wall())})
        except (NotSent, OSError) as e:
            self._end(r, "")
            why = str(e) if isinstance(e, NotSent) else failures.caught(e, "message")
            raise ActionError(f"Nobody was asked, {self.user}. {why}") from e
        self.known.add(friend["id"])
        self.talk._did(f"asked {friend['name']} to watch a video together")
        return f"Asked, {self.user}. It starts once {friend['name']} is there, {'on my screen' if r.tube else 'where you have it open'}. Say, stop watching together, to take it back."

    # ---------- being asked ----------
    def _came(self, friend: dict, body: dict):
        """From the letterbox."""
        id, do = body.get("id"), body.get("do")
        if not isinstance(id, str) or not _ID.fullmatch(id):
            return
        if do == "stop":
            with self._lock:
                gone = next((o for o in self.offers if o.id == id and o.who == friend["id"]), None)
                self.offers = [o for o in self.offers if o is not gone]
            if self.room and self.room.id == id and self.room.who == friend["id"]:
                self._over(self.room, "failed" if body.get("why") == "failed" else "left")
            elif gone and gone.told:
                self.talk._note(f"{friend['name']} has called off watching together, {self.user}.")
            return
        got = read_offer(body) if do == "offer" else None
        age = self.wall() - got["asked"] if got else 0
        if not got or not -EARLY < age < KEEP or self.room and self.room.id == id or any(o.id == id for o in self.offers):
            return
        with self._lock:  # a friend's newer one takes the place of the older
            self.offers = [o for o in self.offers if o.who != friend["id"]] + [Room(id, friend["id"], False, got["tube"], got["title"], got["at"], self.clock() - max(0.0, age))]

    def _asks(self, r: Room) -> str:
        name = self._name(r)
        there = self._name_it(r)
        said = f"{name} asks if you'd watch {self._what(r)}{'' if not r.tube else unkept(f', by {r.by}') + ' on YouTube,' if r.by else ', on YouTube,'} with them{f', from {aloud(r.at)} in' if r.at > 30 else ''}. "
        if not there:
            return said + f"But YouTube doesn't have it any more, {self.user}."
        if unfit(f"{r.title} {r.by}"):
            return f"{name} asks if you'd watch something with them that I'd rather not put on, {self.user}."
        if not possible():
            return said + "But " + self.CANNOT.format(user=self.user)[0].lower() + self.CANNOT.format(user=self.user)[1:]
        if r.tube and not (self.pictures and self.pictures.stage):
            return said + f"But my display is switched off, {self.user}, and that's where it would play."
        if not r.tube and not self.own():
            return said + f"But on a Mac I can only keep YouTube videos in step, {self.user}."
        how = "I'd put it on my screen" if r.tube else "You'd open it yourself, and I'd keep the two in step"
        return said + f"{how}, and a pause, play or skip on one does the same on the other. {self._addresses(r.who)}Shall we?"

    def _bring(self, r: Room) -> str:
        text = self._asks(r)
        if text.endswith("?"):
            self._ask(r, text)
        else:
            self._forget_offer(r)
        return text

    def _forget_offer(self, r: Room):
        with self._lock:
            self.offers = [o for o in self.offers if o is not r]

    def _ask(self, r: Room, text: str):
        def no() -> str:
            self._forget_offer(r)
            return f"Then not, {self.user}. I've told {self._name(r)} nothing."
        self.talk._question(text, lambda: self._take(r), f"{self._name(r)} asks the user to watch a video together, through their Jarvis. Joining.", refused=no)

    def _take(self, r: Room) -> str:
        """After the yes."""
        if r not in self.offers or self.clock() - r.since > KEEP:
            self._forget_offer(r)
            raise ActionError(f"That was a while ago, {self.user}, and it's gone. Ask {self._name(r)} again.")
        if not self.here():
            raise ActionError(f"Say that at the computer you'd watch it on, {self.user}. I'll keep it for half an hour.")
        if r.tube and self.game():
            raise ActionError(f"I won't start a video while you're in {self.game()}, {self.user}. Say, join {self._name(r)}, once you're out.")
        if r.tube and (why := self._covered()):
            raise ActionError(f"Not while {why}, {self.user}: my screen is covered, and that's where it plays. Say, join {self._name(r)}, afterwards.")
        if self.room:
            if self.room.state == "on":
                raise ActionError(f"You're still watching with {self._name(self.room)}, {self.user}. Say, stop watching together, and then, join {self._name(r)}.")
            self._end(self.room, "left")
        self._forget_offer(r)
        self.known.add(r.who)
        with self._lock:
            self.room = r
            r.state, r.opened = "opening", self.clock()
        if r.tube:
            return self._join(r, f"On my screen, {self.user}. It starts when both are ready.")
        page = self._found(True)
        if page and page.title and r.title and clean_words(page.title, 100).lower() == r.title.lower():
            return self._ready(r)
        return f"Open {self._what(r)} here, {self.user}, start it or not, as you like, and say, I'm ready."

    def _ready(self, r: Room) -> str:
        """The user has it open."""
        self.talk.runner.moved_on()
        if not self._open_own(r):
            return f"I don't see it yet, {self.user}. Press play on it once, so that Windows knows of it, and say, I'm ready."
        same = not r.title or not r.player.title or clean_words(r.player.title, 100).lower() == r.title.lower()
        return self._join(r, f"There, {self.user}. It starts when both are ready." if same else f"What's open here is called {unkept(f'“{r.player.title}”')}, {self.user}, so I'll keep that one in step.")

    def _join(self, r: Room, said: str) -> str:
        if r.tube:
            r.player = TubePlayer(self.pictures, r.tube, r.title, r.by, r.at, self.clock)
        r.state, r.lost, r.tried, r.next = "on", self.clock(), 0, 0.0
        self._steps(r)
        self._agree(r)
        self._label(r)
        return said

    def _open_own(self, r: Room) -> bool:
        page = None
        with suppress(Exception):
            page = self.front()
        c = self.controls()
        seen = video(c.look())
        if not seen:
            c.close()
            return False
        r.player = OwnPlayer(c, seen, r.fixed or bool(page and "netflix." in page[0]), self.clock)
        r.at = seen.at
        return True

    # ---------- the line ----------
    def _agree(self, r: Room):
        self.lines.agree(r.who, KIND, r.id, lambda line: self._over_the_line(r, line))

    def _steps(self, r: Room):
        def send(words: dict):
            line = r.line
            if line:
                try:
                    line.say(words, timeout=5)
                except (LineLost, ValueError):
                    line.close()
        r.step = Step(r.player, r.mine, send, lambda at: self.talk._note(f"{self._name(r)} went to {aloud(at)}, {self.user}. I can't move yours there, so do that yourself. {self._name(r)}'s waits."),
                      lambda: self.talk._note(f"Your player wouldn't go where {self._name(r)} went, {self.user}, so theirs came back to you."), self.clock)

    def _over_the_line(self, r: Room, line):
        """On the line's own thread, for as long as it is open."""
        with self._lock:
            if self.room is not r or r.state not in ("asked", "on"):
                return
            began = r.state == "asked"
            if began:
                r.state = "starting"
        ready = not began or self._begin(r)  # it takes a while, so not under the lock
        with self._lock:
            ready = ready and self.room is r
            if ready:
                r.state, r.line, r.lost, r.tried = "on", line, None, 0
        if not ready:
            if r.player:
                r.player.close()  # it was called off just then
            with suppress(LineLost):
                line.say({"do": "bye", "why": "left"}, timeout=3)
                self._gone(line)
            return self.lines.over(KIND, r.id)
        if not r.joined:
            r.joined = True
            if r.mine:
                self.talk._note(f"{self._name(r)} is there, {self.user}. Enjoy it.")
        ahead: list = [None, 99.0]  # how far their clock is ahead of this one, and how long the way took when that was found
        threading.Thread(target=self._beat, args=(line,), name="watching together", daemon=True).start()
        if began:
            r.step.begin(r.at)
        r.step.again()
        count, since = 0, self.clock()
        try:
            while True:
                m = line.hear(SILENT)
                now = self.clock()
                count, since = (count + 1, since) if now - since < 10 else (1, now)
                if not isinstance(m, dict) or count > MOST_WORDS:
                    raise LineLost("not what was agreed")
                do = m.get("do")
                if do == "ping":
                    line.say({"do": "pong", "t": number(m.get("t"), -1e12, 1e12) or 0.0, "now": now})
                elif do == "pong":
                    t, theirs = number(m.get("t"), -1e12, 1e12), number(m.get("now"), -1e12, 1e12)
                    if t is not None and theirs is not None and 0 <= now - t <= ahead[1]:
                        ahead[:] = [theirs - (t + now) / 2, now - t]
                    ahead[1] += 0.01  # clocks drift, so an old one doesn't count for ever
                elif do == "bye":
                    return self._over(r, "over" if m.get("why") == "over" else "failed" if m.get("why") == "failed" else "left")
                elif self.room is not r:
                    continue  # it is over here, whatever they still say
                elif do in ("is", "wait"):
                    t = number(m.get("t"), -1e12, 1e12)
                    r.step.heard(m, now - line.delay / 2 if t is None or ahead[0] is None else t - ahead[0])
        finally:
            with self._lock:
                if r.line is line:
                    r.line, r.lost, r.next = None, self.clock(), self.clock() + AGAIN[1]
                    r.step.alone()

    def _beat(self, line):
        n = 0
        while not line.closed:
            try:
                line.say({"do": "ping", "t": self.clock()}, timeout=5)
            except LineLost:
                return
            n += 1
            if self._stop.wait(0.3 if n < 6 else BEAT):
                return

    def _begin(self, r: Room) -> bool:
        """The friend has come: the one who asked puts it on, too."""
        if r.tube:
            game, covered = self.game(), self._covered()
            if game or covered or not self.here() or not (self.pictures and self.pictures.stage):
                self._close(r)
                self.talk._note(f"{self._name(r)} came to watch, {self.user}, but {'you were in ' + game if game else 'my screen was covered' if covered else 'you were away'}, so I didn't start it.")
                return False
            up = self.pictures.showing()
            had = up and up.kind == "video" and up.items[up.at or 0]["id"] == r.tube
            if not had:
                r.at = self._place_in_tab(r)
            r.player = TubePlayer(self.pictures, r.tube, r.title, r.by, r.at, self.clock)
            if had:  # it has been going on meanwhile, and only the page knows how far
                until = time.monotonic() + 2
                while (now := r.player.read()) is None and time.monotonic() < until:
                    time.sleep(0.05)
                r.at = now.at if now and not now.over else 0.0
        elif not self._open_own(r) or clean_words(r.player.title, 100) != r.title:
            self._close(r)
            self.talk._note(f"{self._name(r)} came to watch, {self.user}, but {self._what(r)} isn't open here any more, so we didn't start.")
            return False
        self._steps(r)
        return True

    def _place_in_tab(self, r: Room) -> float:
        """How far the video in the user's own tab has come, if Windows knows, and that one is stopped: his screen goes on with it."""
        if not self.own():
            return r.at
        c = self.controls()
        try:
            seen = video(c.look())
            if not seen or not seen.title or seen.title.lower() not in r.title.lower() and r.title.lower() not in seen.title.lower():
                return r.at
            c.tell("pause", seen.app, seen.title)
            time.sleep(0.3)
            return seen.at
        finally:
            c.close()

    # ---------- while it goes on ----------
    def tick(self):
        """Ten times a second."""
        now, r = self.clock(), self.room
        for o in [o for o in self.offers if now - o.since > KEEP]:
            self._forget_offer(o)
        if r is None:
            return
        if r.state == "asked":
            if now - r.since > KEEP:
                self.talk._note(f"{self._name(r)} never came to watch, {self.user}, so I've let it go.")
                self._end(r, "left")
            return
        if r.state != "on":
            if r.state == "opening" and now - r.opened > OPENING:
                self._end(r, "left")
            return
        if r.tube and (why := self._covered()):  # the curtain takes the video off the page, and the friend would wait for it
            self._end(r, "left")
            self.talk._note(f"I stopped watching with {self._name(r)}, {self.user}, as {why} and that covers mine.")
            return
        r.step.tick()
        if gone := r.player.gone:
            if gone == "closed" and r.step.over_since:  # its card went by itself, once it was over
                return self._end(r, "over")
            self._end(r, "failed" if gone == "failed" else "left")
            name = self._name(r)
            self.talk._note(f"That one only plays on YouTube itself, {self.user}. Open it there, on both sides, and say, watch this in my browser with {name}." if gone == "failed" else
                            f"You're not watching with {name} any more, {self.user}: {'the video was closed' if gone == 'closed' else 'something else is on in your player'}.")
            return
        if r.step.over_since and now - r.step.over_since > ENDS:
            return self._end(r, "over")
        if r.line is None and r.lost is not None:
            if now - r.lost > GIVE_UP:
                self.talk._note(f"I couldn't get {self._name(r)}'s computer back, {self.user}, so you're watching on your own.")
                self._end(r, "left")
                return
            if not r.mine and now >= r.next and not r.ringing:  # the one who joined does the ringing
                r.ringing = True
                threading.Thread(target=self._ring, args=(r,), name="watching together, ringing", daemon=True).start()
        self._label(r)

    def _ring(self, r: Room):
        try:
            self.lines.ring(r.who, KIND, r.id)
        except NotSent as e:
            print(f"[watching together] {e}")
        finally:
            r.tried += 1
            r.next, r.ringing = self.clock() + AGAIN[min(r.tried, len(AGAIN) - 1)], False

    def _label(self, r: Room):
        if not r.tube or not r.player or r.player.gone:
            return
        name, s = self._name(r), r.step
        p = s.now_at
        text = f"Getting through to {name}" if not r.line else f"{name} is watching too"
        if r.line and s.waiting:
            text = "Waiting for this one. Press play on it if it doesn't start"
        elif r.line and s.theirs:
            text = f"Waiting for {name}'s"
        elif r.line and p and not p.on:
            text = f"{'You' if p.mine else name} paused it"
        if text != r.label:
            r.label = text
            r.player.label(text)

    # ---------- the end ----------
    def _close(self, r: Room):
        with self._lock:
            if self.room is r:
                self.room = None
        player, line, r.line = r.player, r.line, None
        if player:
            if r.step:
                r.step._steady()
            player.close()
        return line

    @staticmethod
    def _gone(line):
        """They close it once they have heard. What is still on its way would be lost."""
        until = time.monotonic() + 2
        while not line.closed and time.monotonic() < until:
            time.sleep(0.02)

    def _end(self, r: Room, why: str):
        """From this side. why: left, over, failed, or "" if they never heard of it."""
        line = self._close(r)

        def tell():
            told = False
            if line:
                with suppress(LineLost):
                    line.say({"do": "bye", "why": why}, timeout=3)
                    self._gone(line)
                    told = True
            self.lines.over(KIND, r.id)
            if not told and why:
                if r.msg and self.talk.friends.on_its_way(r.msg) == "waiting":
                    with suppress(OSError):
                        return self.talk.friends.take_back(r.msg)
                with suppress(NotSent, OSError):
                    self.talk.friends.send(r.who, KIND, {"do": "stop", "id": r.id, "why": why})
        threading.Thread(target=tell, name="watching together, over", daemon=True).start()

    def _over(self, r: Room, why: str):
        """The other side has ended it."""
        name, was = self._name(r), r.state
        if self.room is not r:
            return
        line = self._close(r)
        if line:
            line.close()
        self.lines.over(KIND, r.id)
        if why == "failed":
            self.talk._note(f"That one only plays on YouTube itself, {self.user}. Open it there, on both sides, and say, watch this in my browser with {name}.")
        elif why == "left":
            self.talk._note(f"{name} has stopped watching with you, {self.user}." + (" Yours goes on." if was == "on" else ""))

    def forget(self, id: str = ""):
        """That friend is gone, or everyone."""
        with self._lock:
            self.offers = [o for o in self.offers if id and o.who != id]
            self.known = {k for k in self.known if id and k != id}
            r = self.room
        if r and (not id or r.who == id):
            line = self._close(r)
            if line:
                line.close()
            self.lines.over(KIND, r.id)

    # ---------- by himself ----------
    def due(self) -> tuple | None:
        """As FriendTalk.due: what a friend asks."""
        if self.room and self.room.state == "on":
            return None
        now = self.clock()
        for r in list(self.offers):
            told = [t for t in self._told.get(r.who, []) if now - t < 86400]
            if r.told or now - r.since > KEEP or len(told) >= MOST_TOLD:
                continue
            text = self._asks(r)
            over = not text.endswith("?")
            return text, None if over else lambda r=r, text=text: self._ask(r, text), lambda r=r, over=over, told=told: self._heard(r, over, told)
        return None

    def _heard(self, r: Room, over: bool, told: list):
        r.told = True
        self._told[r.who] = [*told, self.clock()]
        if over:
            self._forget_offer(r)

    def run(self):
        while not self._stop.wait(TICK if self.room and self.room.state == "on" else 1.0):
            try:
                self.tick()
            except Exception as e:
                print(f"[watching together] {e.__class__.__name__}: {e}")

    def start(self):
        threading.Thread(target=self.run, name="watching together, keeping step", daemon=True).start()

    def close(self):
        self._stop.set()
        r = self.room
        if r:
            line = self._close(r)
            if line:
                with suppress(LineLost):
                    line.say({"do": "bye", "why": "left"}, timeout=1)


def make_watch_together(brain, here) -> WatchTogether | None:
    """With `friends:` in config.yaml, on the line that files go over too (friend_beam.py)."""
    if not brain.friend_talk or not brain.friend_beam:
        return None
    return WatchTogether(brain.friend_talk, brain.friend_beam.lines, getattr(brain, "pictures", None), brain._page_in_front, here=here, game=lambda: (brain.gaming.playing if brain.gaming else None) or "")
