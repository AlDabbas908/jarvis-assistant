"""Tricks straight from one Jarvis to another: "send my CAS hours trick to Omar" goes to Omar's Jarvis if the two are connected (friends.py),
and what Omar's Jarvis sends is brought up at a good moment, with what it does and whether to add it.

What travels is exactly what a file would hold (pipeline_files.py, tricks.py), so the same rules keep the private things in and the harmful
ones out. An app made of a little tool comes the same way (app_page.py). It is checked when it comes and again before it is offered. Nothing is added without the user's yes, and a friend can't have
more than a few waiting, or be heard more than a few times a day.

Kept in workspace/.jarvis_friend_tricks.json: what came and isn't settled, for a month at most.
"""
from __future__ import annotations

import json
import threading
from datetime import datetime, timedelta
from pathlib import Path

from .conversation import unkept
from .friends import NotSent
from .pipeline_files import NotThis, check
from .pipelines import own_words

KIND = "trick"
MOST_WAITING = 3    # from one friend
MOST_TOLD = 3       # brought up in a day, from one friend
KEEP = timedelta(days=30)


def _check(body: dict) -> dict:
    """The trick with only what counts, whatever else their program put in, or NotThis."""
    if "jarvis_app" in body:
        from . import app_page

        try:
            return app_page.body(*app_page.checked(body))
        except app_page.NotAnApp as e:
            raise NotThis(str(e)) from None
    if "jarvis_trick" in body:
        from . import tricks

        t = tricks.check(body)
        return {"jarvis_trick": 1, "name": t.name, "programs": t.programs, "steps": t.moves}
    name, say, steps = check(body)
    return {"jarvis_pipeline": 1, "name": name, "say": say, "steps": steps}


def _kind(body) -> str:
    return "an app" if isinstance(body, dict) and "jarvis_app" in body else "a trick"


class FriendTricks:
    def __init__(self, talk, files, path: Path | None = None, put_up=lambda **card: None):
        """talk: the FriendTalk. files(): a PipelineFiles as things are now. put_up: shows a card."""
        self.talk, self.files, self.path, self.put_up = talk, files, path, put_up
        self.came: list[dict] = []  # {from, name, body, at, told}
        self._told: dict[str, list] = {}
        self._lock = threading.RLock()
        self._load()
        talk.friends.on(KIND, self._arrived)
        talk.more.append(self.due)
        talk.forgotten.append(self.forget)

    # ---------- what is kept ----------
    def _load(self):
        try:
            d = json.loads(self.path.read_text(encoding="utf-8")) if self.path and self.path.exists() else []
            for c in d:
                datetime.fromisoformat(c["at"]), c["from"], c["name"], c["body"], c["told"]
            self.came = d
        except (OSError, ValueError, TypeError, KeyError) as e:
            print(f"(friends' tricks: starting afresh, what came couldn't be read: {e.__class__.__name__})")

    def _save(self):
        if not self.path:
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        new = self.path.with_suffix(".new")
        new.write_text(json.dumps(self.came, ensure_ascii=False), encoding="utf-8")
        new.replace(self.path)

    def _set(self, came: list[dict]):
        """Raises, with everything as it was, if it can't be written down."""
        with self._lock:
            was, self.came = self.came, came
            try:
                self._save()
            except (OSError, ValueError, RecursionError):  # ValueError: half a letter, which no file can hold
                self.came = was
                raise

    def _drop(self, c: dict):
        with self._lock:
            self.came = [x for x in self.came if x is not c]
            self._keep()

    def _keep(self):
        try:
            self._save()
        except OSError as e:
            print(f"(friends' tricks: couldn't write it down: {e.__class__.__name__})")

    def forget(self, id: str = ""):
        """All that came from that friend, or from everyone."""
        with self._lock:
            self.came = [c for c in self.came if id and c["from"] != id]
            self._keep()

    def _waiting(self) -> list[dict]:
        """What came lately from someone who is still a friend, newest last."""
        now, friends = self.talk.now(), {f["id"] for f in self.talk.friends.all()}
        with self._lock:
            return [c for c in self.came if c["from"] in friends and now - datetime.fromisoformat(c["at"]) < KEEP]

    # ---------- sending ----------
    def offer(self, who: str, name: str, text: str, instead) -> str | None:
        """Ask whether to send this trick, the text of a file, to that friend's Jarvis. None if the two aren't connected.
        instead(): puts it in Downloads, and says so, for when it can't go."""
        friend = self.talk.friends.find(who)
        if not friend:
            return None
        whose = f"{friend['name']}'s Jarvis"

        def go() -> str:
            try:
                self.talk.friends.send(friend, KIND, json.loads(text))
            except NotSent as e:
                return f"{e} {instead()}"
            return f"Sent, {self.talk.user}. {friend['name']} gets to see what it does before adding it." if friend["sure"] else \
                f"It goes as soon as {friend['name']} has used your invitation, {self.talk.user}."
        return self.talk._question(f"Shall I send {name} to {whose}?", go, f"Sending {name if name.startswith('your ') else f'the trick {name}'} to {whose}.", to=whose, words=name)

    # ---------- receiving ----------
    def _arrived(self, friend: dict, body: dict):
        """From the letterbox: only put down. Raises OSError if that fails, and it comes again."""
        now, id = self.talk.now(), friend["id"]
        try:
            kind = _kind(body)
            body = _check(body)
        except NotThis:
            if self._may_tell(id, now):
                self.talk._note(f"{friend['name']}'s Jarvis sent me {kind}, {self.talk.user}, but I won't take it. It could do more than it says, or one of us needs the newest version.")
            return
        with self._lock:
            waiting = self._waiting()
            theirs = [c for c in waiting if c["from"] == id]
            if any(c["body"] == body for c in theirs):
                return
            again = [c for c in theirs if c["name"] == body["name"] and _kind(c["body"]) == kind]  # a newer one takes its place
            if not again and len(theirs) >= MOST_WAITING:
                old = next((c for c in theirs if c["told"]), None)
                if old is None:
                    return
                again = [old]
            self._set([*(c for c in waiting if not any(c is a for a in again)), {"from": id, "name": body["name"], "body": body, "at": now.isoformat(timespec="minutes"), "told": False}])

    def _may_tell(self, id: str, now: datetime, count: bool = True) -> bool:
        with self._lock:
            told = self._told[id] = [t for t in self._told.get(id, []) if now - t < timedelta(days=1)]
            if len(told) >= MOST_TOLD:
                return False
            if count:
                told.append(now)
            return True

    def due(self) -> tuple | None:
        """As FriendTalk.due: the next one to tell the user about."""
        now = self.talk.now()
        for c in self._waiting():
            if c["told"] or not self._may_tell(c["from"], now, count=False):
                continue
            found = self._offered(c)
            if found is None:
                continue
            said, card, yes = found
            name = self.talk.friends.get(c["from"])["name"]
            said = f"{name}'s Jarvis sent you {_kind(c['body'])}, {self.talk.user}. {unkept(said)}"
            return said, (lambda c=c, said=said, card=card, yes=yes: self._ask(c, said, card, yes)) if yes else None, lambda c=c, over=not yes: self._heard(c, over)
        return None

    def _offered(self, c: dict):
        """What PipelineFiles.offered gives for it, or None and it is gone, as it isn't fit to be taken after all."""
        friend = self.talk.friends.get(c["from"])
        try:
            said, card, yes = self.files().offered(c["body"], friend["name"], f"From {friend['name']}'s Jarvis.")
        except NotThis:
            self._drop(c)
            return None
        return said, card and {**card, "private": True}, yes and (lambda: self._add(c, yes))

    def _add(self, c: dict, yes) -> str:
        said = yes()
        self._drop(c)
        return unkept(said)

    def _ask(self, c: dict, said: str, card: dict | None, yes):
        if card:
            self.put_up(**card)

        def no() -> str:
            self._drop(c)
            return f"Then I've left it out, {self.talk.user}."
        self.talk._question(said, yes, f"Adding {_kind(c['body'])} a friend sent.", refused=no)

    def _heard(self, c: dict, over: bool):
        self._may_tell(c["from"], self.talk.now())
        with self._lock:
            c["told"] = True
            if over:  # there was nothing to ask, as when the user has one like it
                self.came = [x for x in self.came if x is not c]
            self._keep()

    def asked_for(self, name: str = "", who: str = "", apps: bool = False):
        """ "Add the trick Omar sent me": (what to say, a card, what a yes does) for the newest that fits, or None. apps: "the app Omar sent me"."""
        friend = self.talk.friends.find(who) if who else None
        if who and not friend:
            return None
        wanted = set(own_words(name)) - {"the", "a", "my", "new"}
        for c in reversed(self._waiting()):
            if ("jarvis_app" in c["body"]) == apps and (not friend or c["from"] == friend["id"]) and wanted <= set(own_words(c["name"])):
                found = self._offered(c)
                if found:
                    with self._lock:
                        c["told"] = True
                        self._keep()
                    return found
        return None
