"""WhatsApp heads-ups: "tell me when Abbas messages me", and Jarvis says so when it happens.

- Nobody is watched until the user picks them, by voice. While someone is, WhatsApp's list of chats stays open in
  Jarvis's own Chrome with no window (whatsapp.py, `watch`). It is let go of whenever something else needs that Chrome,
  and closed during a game. Nothing is opened, so nobody sees that a message was read.
- A message is said a few seconds after it came, several in a row in one go. One read on the phone meanwhile isn't said.
  It waits while the user is away, has muted him, is in a game, a quiz or a study session, or has the PC locked.
- What someone picked wrote is summed up like any chat (chats.py), just before it is said, by a model with no tools. Nobody
  else's messages go to one. What it says is marked `unkept` (conversation.py). After it, "reply that I'm on my way" is read
  back and sent after a yes, like any message (messages.py).
"""
from __future__ import annotations

import json
import re
import threading
import time
from pathlib import Path

from . import unreadable
from .actions.pc import ActionError
from .actions.runner import Action, plain
from .aloud_text import no_emoji
from .chats import LONGEST, _dot, _short
from .conversation import unkept, whole
from .messages import _fold, _or, _spoken, named, pick
from .own_chrome import ChromeError
from .whatsapp import NotLinked

SETTLE = 4          # seconds without another one before it is said
AFTER_OTHERS = 20   # seconds before Chrome is taken back from whatever else needed it
RETRY = 60          # and after it failed, twice as long each time
LONGEST_RETRY = 1800
LONGEST_FOR_SOMEBODY = 30  # while somebody who writes is to get an answer (hands_free.py, busy_replies.py)
TOGETHER = 60       # chats told about this close together: "reply" could be to either
TEACH = 2           # how often he says how to reply

# ---------- understanding ----------
_WHO = r"(?P<who>[\w][\w .,'&-]{0,60}?)"
_WA = r"(?:what'?s ?app|what'?s up|whats ?up)"
_ONWA = rf"(?: (?:on|in|over|via) {_WA})?"
_NOTE = rf"(?:(?:an? |any |some |another |new )*(?:{_WA} )?(?:messages?|texts?|{_WA}s?))"
_WRITES = (rf"(?:(?:messages?|messaged|texts?|texted|writes?|{_WA}s?)(?: (?:to )?me)?(?: again)?|(?:sends?|sent) (?:me )?{_NOTE}(?: to me)?)")
_REPLIES = r"(?:repl(?:y|ies)|answers?|responds?|writes? back|texts? back|messages? back|gets? back)(?: to)?(?: me)?"
_TELL = r"(?:tell me|let me know|notify me|alert me|warn me|ping me|speak up|say so|give me a (?:heads.?up|shout)|i want to know)"
_ALERTS = rf"(?:(?:{_WA}|message|text) (?:heads.?ups?|alerts?|notifications?|warnings?)|heads.?ups? (?:about|for|on) (?:my )?(?:{_WA}s?|messages|texts)(?: messages)?)"
_WHEN = r"(?:when(?:ever)?|if|as soon as|every ?time|any ?time|each time|the moment|once)"
_ON = [re.compile(p, re.I) for p in (
    rf"{_TELL}(?: straight away| right away)? {_WHEN} (?:i get |there'?s |i have )?{_NOTE} (?:from|by) {_WHO}{_ONWA}",
    rf"{_TELL}(?: straight away| right away)? {_WHEN} {_WHO} {_WRITES}{_ONWA}",
    rf"(?:watch|look out|listen(?: out)?|keep an eye out|wait) for {_NOTE} from {_WHO}{_ONWA}",
    rf"{_TELL} about {_NOTE} from {_WHO}{_ONWA}",
    rf"(?:turn on|switch on|start|enable|give me|i want) {_ALERTS} (?:for|from|about) {_WHO}",
    rf"add {_WHO} to (?:my |the |your )?{_ALERTS}",
)]
_ONCE = [re.compile(rf"{_TELL}(?: straight away| right away)? {_WHEN} {_WHO} {_REPLIES}{_ONWA}", re.I)]
_OFF = [re.compile(p, re.I) for p in (
    rf"(?:stop|don'?t|do not|quit|no need to) (?:tell|telling|notify|notifying|alert|alerting|warn|warning|let|letting) me (?:know )?{_WHEN} {_WHO} {_WRITES}{_ONWA}(?: any ?more)?",
    rf"(?:stop|don'?t|do not|quit|no need to) (?:tell|telling|notify|notifying|alert|alerting|warn|warning|let|letting) me (?:know )?about {_NOTE} from {_WHO}{_ONWA}(?: any ?more)?",
    rf"(?:stop|don'?t|quit) (?:watch|watching|listen|listening|look|looking)(?: out)? for {_NOTE} from {_WHO}{_ONWA}(?: any ?more)?",
    rf"(?:turn off|switch off|stop|no more|disable|cancel)(?: the| my)? {_ALERTS}(?: (?:for|from|about) {_WHO})?",
    rf"turn(?: the| my)? {_ALERTS}(?: (?:for|from|about) {_WHO})? off",
    rf"(?:take|remove) {_WHO} (?:off|from) (?:my |the |your )?{_ALERTS}",
)]
_LIST = re.compile(rf"(?:who(?:se messages)? (?:do you|are you|will you|would you)(?: going to)? (?:tell(?:ing)? me about|watch(?:ing)?(?: for)?|listen(?:ing)?(?: out)? for|look(?:ing)? out for)(?: messages from)?{_ONWA}|"
                   rf"(?:what|which|who(?:'s| is) (?:on|in)) (?:are )?(?:my |the |your )?{_ALERTS}(?: (?:do i have|are on|are there))?)", re.I)
_ANYONE = re.compile(r"(?:any ?one|any ?body|every ?one|every ?body|some ?one|some ?body|people|a friend|my friends|all of them)(?: at all| else)?", re.I)
_THEM = re.compile(r"(?:he|she|they|him|her|them)", re.I)
_NOT_WHO = re.compile(r"(?:i|you|we|it|this|that|there|claude|chatgpt|jarvis|toddle|the (?:game|timer|download|project).*)", re.I)
_ELSEWHERE = re.compile(r"\b(?:discord|e-?mails?|outlook|teams|toddle|instagram|project)\b", re.I)


def asked(text: str, lately: str = "") -> Action | None:
    """What `text` wants of the heads-ups, as an Action, or None. lately: who the talk is about, for "when he replies"."""
    said = plain(text.replace("’", "'"))
    if _ELSEWHERE.search(said):
        return None
    if _LIST.fullmatch(said):
        return Action("whatsapp_alerts", text="list")
    for kind, forms in (("off", _OFF), ("once", _ONCE), ("on", _ON)):
        for m in filter(None, (rx.fullmatch(said) for rx in forms)):
            who = re.sub(r"^(?:the|my) | (?:group|chat|group chat|ever)$", "", (m.groupdict().get("who") or "").strip(" ,"), flags=re.I)
            if _THEM.fullmatch(who):
                if not lately:
                    continue
                who = lately
            elif _NOT_WHO.fullmatch(who) or not who and kind != "off":
                continue
            return Action("whatsapp_alerts", who, text=kind)
    return None


def _each(who: str) -> list[str]:
    return [w.strip() for w in re.split(r"\s*,\s*(?:and\s+)?|\s+(?:and|or)\s+", who) if w.strip()]


def _and(names: list[str]) -> str:
    return names[0] if len(names) == 1 else f"{', '.join(names[:-1])} and {names[-1]}"


# What the list shows instead of a message, once it had one: nothing new was written.
_NO_MESSAGE = re.compile(r"(?:you )?reacted\b|(?:this message was|you) deleted", re.I)


# ---------- doing it ----------
class Alerts:
    def __init__(self, chats, path: Path | None = None, clock=time.time):
        """chats: a Chats (chats.py), which reads WhatsApp when asked."""
        self.chats, self.path, self.clock = chats, path, clock
        self.people: list[dict] = []   # {name, id, once}: whom to speak up for. id is "" until they are seen in the list
        self.anyone = False            # everyone who isn't muted, except groups
        self.taught = 0
        self.also = []                 # a Gather (gather.py), an Answers (get_answer.py) a Reactions (reactions.py) and a BusyReplies (busy_replies.py), which wait for messages of their own in the same list
        self.say = None                # say(text, why), which speaks; set by main
        self.quiet = lambda: False     # true while he should keep it to himself
        self.playing = lambda: False   # true during a game, when Chrome is closed too
        self._seen: dict[str, tuple] | None = None  # each chat's (unread, last, at), as last looked at
        self._waiting: dict[str, dict] = {}  # chat id -> {row, texts, count, at}: not said yet
        self.rows: list[dict] | None = None  # the list as it is now, while it is watched
        self._live = False             # whether the list is being watched now
        self._reporting = set()        # individual alerts currently being spoken in a welcome
        self._told: list[tuple[float, str]] = []  # when, and whose message was said
        self._lock = threading.RLock()
        self._stop, self._wake = threading.Event(), threading.Event()
        self._threads: list[threading.Thread] = []
        self._load()

    # ---------- what is remembered: names only, never a message ----------
    def _load(self):
        try:
            d = json.loads(self.path.read_text(encoding="utf-8")) if self.path and self.path.exists() else {}
            if type(d.get("anyone", False)) is not bool or not isinstance(d.get("people", []), list):
                raise ValueError
            people = []
            for p in d.get("people", []):
                if not isinstance(p["name"], str) or not isinstance(p.get("id", ""), str) or type(p.get("once", False)) is not bool:
                    raise ValueError
                people.append({"name": p["name"], "id": p.get("id", ""), "once": p.get("once", False)})
            self.anyone, self.taught = d.get("anyone", False), int(d.get("taught", 0))
            self.people = people
        except (OSError, ValueError, TypeError, KeyError, AttributeError, RecursionError, OverflowError):
            unreadable.keep(self.path, move=True)

    def _save(self):
        if not self.path:
            return
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            new = self.path.with_suffix(".tmp")
            new.write_text(json.dumps({"people": self.people, "anyone": self.anyone, "taught": self.taught}, ensure_ascii=False), encoding="utf-8")
            new.replace(self.path)
        except OSError as e:
            print(f"(WhatsApp heads-ups couldn't be saved: {e})")

    @property
    def on(self) -> bool:
        return bool(self.people or self.anyone or any([w.waiting() for w in self.also]))

    # ---------- by voice ----------
    def act(self, a: Action) -> tuple[str, str]:
        kind, who = a.text.strip().lower() or "on", a.target.strip()
        if kind == "list":
            return "data", self._list()
        if kind == "off":
            return "data", self._off(who)
        if not who:
            raise ActionError("Whose messages should I tell you about?")
        if _ANYONE.fullmatch(who):
            with self._lock:
                self.anyone = True
                self._save()
            self._wake.set()
            return "data", "I'll tell you whenever someone messages you on WhatsApp, apart from groups and muted chats."
        return self._add(_each(who), kind == "once", [])

    def _add(self, left: list[str], once: bool, done: list[str]) -> tuple[str, str]:
        """Pick each of `left`, asking which when a name fits two."""
        while left:
            who, left = left[0], left[1:]
            found = self._find(who)
            if len(found) > 1:
                names, rest = [r["name"] for r in found], left

                def answer(said: str):
                    i = pick(said, names)
                    return None if i is None else lambda: (self._pick(found[i], once), self._add(rest, once, [*done, found[i]["name"]]))[1][1]
                question = f"Which {who}: {_or(names if len(names) <= 4 else [*names[:3], 'someone else'])}?"
                runner = self.chats.runner
                runner._ask(question, None, about=f"Telling the user when someone messages them on WhatsApp. You asked which: {', '.join(names)}.")
                runner.pending.answer, runner.pending.needs = answer, True
                return "ask", question
            self._pick(found[0], once)
            done = [*done, found[0]["name"]]
        if once:
            return "data", f"I'll tell you when {_and(done)} {'replies' if len(done) == 1 else 'reply'}."
        return "data", f"I'll tell you whenever {_and(done)} {'messages' if len(done) == 1 else 'message'} you on WhatsApp."

    def _find(self, who: str) -> list[dict]:
        """Their chats: from the contacts kept on this PC, or by looking in WhatsApp."""
        known = self.chats.messages.contacts.find(who)
        person = known[0] if len(known) == 1 else None
        if person and person.whatsapp:
            return [{"name": person.whatsapp, "id": ""}]
        name = _spoken(person.name if person else who) or [who]
        queries = [" ".join(name)] + ([name[0]] if len(name) > 1 else [])
        try:
            _, found, _ = self.chats.whatsapp.look(queries, named)
        except NotLinked as e:
            raise ActionError("Your WhatsApp isn't linked to me yet. Ask me for new WhatsApps, and I'll show you its code to scan.") from e
        except ChromeError as e:
            raise ActionError(str(e).replace("nothing was sent", "I couldn't look")) from e
        found = self.chats.messages.just(who, found)
        found = found if self.chats.messages.right.rule(who) else [r for r in found if _fold(r["name"]) == _fold(queries[0])] or [r for r in found if r["at"]] or found
        if not found:
            raise ActionError(f"I can't find {who} in your WhatsApp.")
        return found

    def _pick(self, row: dict, once: bool):
        with self._lock:
            old = next((p for p in self.people if self._is(p, row)), None)
            if old:
                old["once"] = old["once"] and once
            else:
                self.people.append({"name": row["name"], "id": row["id"], "once": once})
            self._save()
        self._wake.set()

    @staticmethod
    def _is(person: dict, row: dict) -> bool:
        return person["id"] == row["id"] if person["id"] and row["id"] else _fold(person["name"]) == _fold(row["name"])

    def _off(self, who: str) -> str:
        with self._lock:
            if not who or _ANYONE.fullmatch(who):
                was, self.people, self.anyone = bool(self.people or self.anyone), [], False
                self._waiting.clear()
                self._save()
                self._wake.set()
                return "No more WhatsApp heads-ups." if was else "WhatsApp heads-ups are already off."
            gone = [p for p in self.people if any(named(p["name"], w) for w in _each(who))]
            if not gone:
                return f"I wasn't telling you about {who}'s messages." if not self.anyone else \
                    f"I tell you about everyone's messages. To leave out {who}, mute that chat in WhatsApp."
            self.people = [p for p in self.people if p not in gone]
            for key in [k for k, w in self._waiting.items() if any(self._is(p, w["row"]) for p in gone)]:
                del self._waiting[key]
            self._save()
        self._wake.set()
        return f"I won't tell you about {_and([p['name'] for p in gone])} any more."

    def _list(self) -> str:
        with self._lock:
            if self.anyone:
                groups = [p["name"] for p in self.people if p["id"].endswith("@g.us")]
                return f"Everyone on WhatsApp who isn't muted{', and ' + _and(groups) if groups else ', apart from groups'}."
            always, once = [p["name"] for p in self.people if not p["once"]], [p["name"] for p in self.people if p["once"]]
        said = [f"I tell you when {_and(always)} {'messages' if len(always) == 1 else 'message'} you on WhatsApp."] if always else []
        said += [f"I'm {'also ' if always else ''}waiting for a reply from {_and(once)}."] if once else []
        return " ".join(said) or "Nobody yet. Say, tell me when Abbas messages me."

    # ---------- noticing ----------
    def _wants(self, row: dict) -> bool:
        return any(self._is(p, row) for p in self.people) or (self.anyone and not row["group"] and not row["muted"])

    def look(self, rows: list[dict]):
        """The list of chats as it is now. What is new since the last time waits to be said."""
        self._wake.clear()  # whoever asked for a look has it
        with self._lock:
            first, seen = self._seen is None, dict(self._seen or {})
            again = not self._live  # some may have come, and been read, since it was last watched
            for r in rows:
                now, was = (r["unread"], r["last"], r["at"]), seen.get(r["id"])
                seen[r["id"]] = now
                for p in self.people:
                    if not p["id"] and r["id"] and self._is(p, r):
                        p["id"] = r["id"]
                        self._save()
                if not r["unread"] or r["mine"]:  # read on the phone, or answered
                    self._waiting.pop(r["id"], None)
                    continue
                if first or was == now or not self._wants(r):
                    continue
                more = r["unread"] - (was[0] if was else 0)
                if more <= 0 and not (again and r["last"] != was[1] and not _NO_MESSAGE.match(r["last"])):
                    continue
                w = self._waiting.setdefault(r["id"], {"row": r, "texts": [], "count": 0, "at": 0.0, "batch": object()})
                w["row"], w["at"] = r, self.clock()
                w["count"] += max(1, more)
                w["texts"].append(whole({**r, "text": r["last"]}))
            self._seen, self._live, self.rows = seen, True, rows
        for w in self.also:
            w.saw(rows)

    def heard(self, rows: list[dict]):
        """The user has just been told of these another way."""
        with self._lock:
            for r in rows:
                self._waiting.pop(r["id"], None)
                if self._seen is not None:
                    self._seen[r["id"]] = (r["unread"], r["last"], r["at"])

    @staticmethod
    def _notice(w):
        return w["row"]["id"], w["batch"], w["count"], len(w["texts"])

    def _in_welcome(self, w):
        # The same batch can grow during speech. Only after we subtract the part heard is the rest ready.
        return any(batch is w["batch"] for _, batch, _, _ in self._reporting)

    def pending_names(self, since: float):
        """Preview only the live list. No opening a chat, arming a reply or using up a one-off alert."""
        with self._lock:
            if not self._live:
                return []
            names = []
            for w in self._waiting.values():
                if w["at"] >= since and not self._in_welcome(w):
                    r = w["row"]
                    name = r.get("who") if r["group"] and w["count"] == 1 else None
                    names.append((self._notice(w), name or r["name"]))
            return names

    def welcomed(self, keys):
        with self._lock:
            rows = []
            for chat, batch, count, texts in keys:
                w = self._waiting.get(chat)
                if not w or w["batch"] is not batch:
                    continue
                rows.append(w["row"])
                if w["count"] == count:
                    del self._waiting[chat]
                else:  # another message arrived while speaking
                    w["count"] -= count
                    del w["texts"][:texts]
            if rows:
                self.people = [p for p in self.people if not (p["once"] and any(self._is(p, r) for r in rows))]
                self._save()

    def _ready(self) -> str | None:
        """Which chat is next, if this is a moment to speak."""
        if not (self._live and self._waiting) or self.quiet() or self.playing():
            return None
        return next((k for k, w in self._waiting.items() if self.clock() - w["at"] >= SETTLE and not self._in_welcome(w)
                     and not any(o.holds(w["row"]) for o in self.also if hasattr(o, "holds"))), None)

    def sum_up(self):
        """Get the next one ready. It keeps waiting meanwhile: it may be read on the phone, or another may come."""
        with self._lock:
            w = self._waiting.get(self._ready())
            texts = tuple(t for t in w["texts"] if t) if w else ()
            if not texts or w.get("gist", ((), ""))[0] == texts:
                return
            row = w["row"]
        gist = self.chats.gist_of(row, list(texts))
        with self._lock:
            w["gist"] = (texts, gist)

    def due(self) -> dict | None:
        """The next chat to speak up about, or None. Each is returned once."""
        with self._lock:
            key = self._ready()
            if key is None:
                return None
            w = self._waiting.pop(key)
            self.people = [p for p in self.people if not (p["once"] and self._is(p, w["row"]))]
            self._told = [t for t in self._told if self.clock() - t[0] < TOGETHER and t[1] != w["row"]["name"]] + [(self.clock(), w["row"]["name"])]
            w["teach"] = self.taught < TEACH and not w["row"]["group"]
            self.taught += w["teach"]
            self._save()
        self.chats._on(w["row"]["name"], w["row"]["group"])
        return w

    @staticmethod
    def words(w: dict) -> str:
        r, texts = w["row"], [t for t in w["texts"] if t]
        of, gist = w.get("gist", ((), ""))
        gist = gist if of == tuple(texts) else ""  # another came since
        texts = texts if gist else texts[-3:]
        whose = f"{r['who']} in {r['name']}" if r["group"] and r["who"] and w["count"] == 1 else r["name"]
        said = " ".join(_dot(_short(t, LONGEST)) for t in texts)
        if gist:
            last = "" if len(texts) == w["count"] else " The last one:" if len(texts) == 1 else f" The last {len(texts)}:"
            many = f"{w['count']} new in {whose} on WhatsApp." if r["group"] else f"{whose} sent {w['count']} on WhatsApp."
            text = ("On WhatsApp: " if w["count"] == 1 else f"{many}{last} ") + unkept(_dot(gist))
        elif not said:
            text = f"{whose} messaged you on WhatsApp."
        elif w["count"] == 1:
            text = f"{whose} on WhatsApp: {said}"
        else:
            last = "" if len(texts) == w["count"] else ", the last one" if len(texts) == 1 else f", the last {len(texts)}"
            text = f"{w['count']} new in {whose} on WhatsApp{last}: {said}" if r["group"] else f"{whose} sent {w['count']} on WhatsApp{last}: {said}"
        return no_emoji(text) + (" To answer, say reply, and what to say." if w.get("teach") else "")

    def together(self) -> list[str]:
        """The people just told about, when it's more than one."""
        names = [n for at, n in self._told if self.clock() - at < TOGETHER]
        return names if len(names) > 1 else []

    # ---------- running ----------
    def run(self):
        for target in (self._watch, self._speak):
            t = threading.Thread(target=target, name="whatsapp-alerts", daemon=True)
            t.start()
            self._threads.append(t)

    def close(self):
        """Stop watching, and wait for its Chrome to close."""
        self._stop.set()
        self._wake.set()
        for t in self._threads[:1]:
            t.join(12)

    def _shut(self) -> bool:
        """Whether Chrome is closed for a game. Not while somebody who writes during it is to get an answer."""
        return self.playing() and not self._somebody()

    def _somebody(self) -> bool:
        return any([w.in_game() for w in self.also if hasattr(w, "in_game")])

    def _done(self) -> bool:
        return self._stop.is_set() or not self.on or self._shut()

    def _watch(self):
        wait = RETRY
        while not self._stop.is_set():
            self._live = False
            self._wake.clear()
            if not self.on or self._shut():
                self._wake.wait(3)
                continue
            pause = AFTER_OTHERS
            try:
                self.chats.whatsapp.watch(self.look, self._done)
                wait = RETRY
            except Exception as e:  # offline, not linked, or its window is open
                print(f"[whatsapp heads-ups] {e.__class__.__name__}: {e}")
                if self._live:  # it had worked, so this is a new trouble and not the old one going on
                    wait = RETRY
                pause, wait = min(wait, LONGEST_FOR_SOMEBODY) if self._somebody() else wait, min(wait * 2, LONGEST_RETRY)
            with self._lock:
                self._live, self.rows = False, None
            if pause == AFTER_OTHERS:
                self._wake.clear()  # what was set while it was watched has been seen to
            if not self._done() and self._wake.wait(pause):
                wait = RETRY  # something new is to be waited for, so it is looked at now

    def _speak(self):
        """On a thread of its own, as it may have to wait for an answer that itself waits for Chrome."""
        while not self._stop.wait(1):
            try:
                if self.say:
                    self.sum_up()
                w = self.due() if self.say else None
                if w:
                    self.say(self.words(w), f"{w['row']['name']} wrote to the user on WhatsApp")
                for also in self.also if self.say and not w else ():
                    said = also.due(lambda: self.quiet() or self.playing())
                    if said:
                        got = self.say(said, getattr(also, "why", "someone who was asked something on WhatsApp has answered, or hasn't"))
                        if got is not False and hasattr(also, "told"):
                            also.told()
            except Exception as e:
                print(f"[whatsapp heads-ups] {e.__class__.__name__}")


def make_alerts(cfg, chats) -> Alerts | None:
    """From `messages: alerts:` in config.yaml. On when it's missing, though nothing is watched until someone is picked."""
    if chats is None or not (cfg.raw.get("messages") or {}).get("alerts", True):
        return None
    return Alerts(chats, cfg.path(cfg.codex.get("workspace", "./workspace")) / ".jarvis_whatsapp.json")
