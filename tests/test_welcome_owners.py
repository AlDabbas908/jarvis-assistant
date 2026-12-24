"""Each queue under the ordinary rules and with welcomes on. One clock, no system, phone or app calls."""
import threading
from types import SimpleNamespace as NS

import pytest

from jarvis import headsup, presence
from jarvis.later import Receipt
from test_welcome_back import Desk, SECRET


# On 9d8107b, which owners wait, including those that put the news into a game?
# A fresh lock and 20 minutes of idle time are different. No phone is available in this table.
WA, MAIL, CAL, SCHOOL, JOB, PROJECT, LATE, GAME = "WhatsApp", "email", "calendar", "schoolwork", "jobs", "projects", "late messages", "game news"
WAIT = {
    "locked": {WA, MAIL},
    "away": {WA, MAIL, SCHOOL, JOB, LATE},
    "just back": set(),
    "muted": {WA, MAIL, SCHOOL, JOB},
    "quiet hours": {SCHOOL, JOB},
    "on a call": set(),
    "in a game": {WA, MAIL, SCHOOL, JOB, PROJECT, LATE, GAME},
    "switched off": set(),
    "check failing": set(),
}
MARKER = {WA: "Omar", MAIL: "Sara", CAL: "Physics", SCHOOL: "Chemistry", JOB: "research", PROJECT: "Website", LATE: "Hana", GAME: "clip"}


def _prepare(d, owner):
    """Queue the same piece of news main would see. A project and a game speak at the change itself."""
    if owner == WA:
        d.chat.chats._on = lambda *a: None
        d.chat_from()
    elif owner == MAIL:
        d.email()
    elif owner == CAL:
        d.event(12)  # within this owner's lead time but not the welcome's urgent ten minutes
        d.h.settings["minutes"] = 15
    elif owner == SCHOOL:
        d.h.school_time = headsup._clock("12:00")
        work = dict(id="2", subject="Chemistry", due=d.t + headsup.LAST_CALL, title="Worksheet")
        d.h.due_items = lambda: [work]
        d.b.needs = NS(_toddle=lambda refresh: NS(due_items=lambda days, wait: [work]))
    elif owner == JOB:
        d.job()
    elif owner == LATE:
        d.later._news.append(Receipt(d.t, "Hana", "sent", "Your message to Hana went through."))


def _tell(d, owner, state, *, first):
    """One pass of the ordinary owner. Count delivery to the announcer, even when the output device is muted."""
    if owner == WA:
        if w := d.chat.due():
            d.chat.say(d.chat.words(w), "WhatsApp")
    elif owner == MAIL:
        if mails := d.mail.due():
            d.mail.say(d.mail.words(mails), "email")
    elif owner in (CAL, SCHOOL):
        if line := (d.h.event_line if owner == CAL else d.h.school_line)():
            d.announce(line, keep=owner == SCHOOL)
    elif owner == JOB:
        d.jobs.tell()
    elif owner == LATE:
        d.later._tell_news()
    elif owner == PROJECT and first:
        stop = threading.Event()
        stop.wait = lambda seconds: d.step(6)  # one turn of its own waiting thread
        d.projects._answer("Website", stop, SECRET)
    elif owner == GAME and first:
        d.game.playing = "Darts"
        assert d.game.hold("Your clip is ready.")
        if state != "in a game":
            d.game._set(None)


def _waiting(d, owner):
    if d.game._news:
        return any(MARKER[owner] in line for line in d.game._news)
    if owner == WA:
        return "Omar" in d.chat._waiting
    if owner == MAIL:
        return d.mail._waiting and "a" not in d.mail.told
    if owner == CAL:
        return headsup._event_key(d.h.events[0]) not in d.h.said
    if owner == SCHOOL:
        return headsup._work_key(d.h.due_items()[0]) not in d.h.said
    if owner == JOB:
        return not d.jobs.jobs[0]["told"]
    if owner == LATE:
        return bool(d.later._news)
    return False


@pytest.mark.parametrize("enabled", [False, True], ids=["ordinary", "opted-in"])
@pytest.mark.parametrize("state", WAIT)
@pytest.mark.parametrize("owner", MARKER)
def test_each_owner_keeps_or_delivers_its_news(tmp_path, monkeypatch, owner, state, enabled):
    d = Desk(tmp_path, monkeypatch)
    if not enabled:
        d.w.switch(False)
    d.away()
    _prepare(d, owner)
    d.step(5)
    d.locked = d.lock.up = state == "locked"
    d.bus.muted["voice"] = state == "muted"
    d.call = state == "on a call"
    if state == "quiet hours":
        d.w.quiet_from = d.h.quiet_from = d.jobs.quiet_from = headsup._clock("15:00")
    if state == "in a game":
        d.game.playing = "Darts"
    if state != "away":
        d.step(1, 0)
    if state == "switched off":
        d.w.switch(False)
    if state == "check failing" and enabled:
        with monkeypatch.context() as patch:
            patch.setattr(presence, "session", lambda: 1 / 0)
            with pytest.raises(ZeroDivisionError):
                d.w.check()
            assert not d.w.holds()
    if state == "quiet hours":
        d.step(6)  # nothing urgent in this table
    if enabled and state == "just back":
        assert d.w.holds()
    else:
        assert not d.w.holds()

    _tell(d, owner, state, first=True)
    if state == "just back" and enabled:
        if owner != PROJECT:  # the project watcher already let the clock run
            assert not d.voice and _waiting(d, owner)
            d.step(6)
        d.game.check()
    waiting = owner in WAIT[state] or (enabled and owner == GAME and state in {"locked", "muted", "on a call"})
    assert len(d.voice) == int(not waiting)
    assert bool(_waiting(d, owner)) == waiting
    assert not d.w._more
    if enabled and state == "just back" and owner != GAME:
        assert d.voice[0].startswith("Welcome back") and SECRET not in d.voice[0]

    # Let the condition clear, then exercise every possible second route, including an explicit question.
    d.locked = d.lock.up = d.call = d.bus.muted["voice"] = False
    d.w.quiet_from = d.h.quiet_from = d.jobs.quiet_from = headsup._clock("23:00")
    d.game._set(None)
    d.step(1, 0)
    d.step(6)
    for _ in range(2):
        _tell(d, owner, state, first=False)
        d.game.check()
    assert len(d.voice) == 1 and MARKER[owner] in d.voice[0]
    assert not _waiting(d, owner)
    assert MARKER[owner] not in (d.w.handle("What did I miss?", d.game) or "")
    assert not d.game.news()
