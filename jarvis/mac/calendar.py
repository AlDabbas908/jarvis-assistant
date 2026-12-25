"""The calendar on a Mac: whatever accounts the Calendar app has. Email goes through Outlook on the web (web_mail.py).

It is Outlook's own calendar code (actions/outlook.py) with macOS's events in the place of Outlook's, so
finding, moving and cancelling an event work and sound the same.
"""
from __future__ import annotations

import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta

from ..actions.outlook import NOT_DONE, Outlook, _when
from ..actions.pc import ActionError, NotSent
from . import ask_to_allow

NO_MAIL = "I need Google Chrome on this Mac to read or send your email."
NO_DELETE = "I can't delete email on a Mac: Outlook on the web would delete the whole conversation, not just that one. You can delete it there."
ANSWER_WAIT = 20  # seconds for the user to answer macOS's own question


def _local(when: datetime) -> datetime:
    return when.astimezone().replace(tzinfo=None) if when.tzinfo else when


class _Event:
    """One of macOS's events, with the names Outlook's have."""

    def __init__(self, store, event):
        self._store, self._e, self._length = store, event, None

    def _date(self, d) -> datetime:
        return datetime.fromtimestamp(d.timeIntervalSince1970())

    EntryID = property(lambda s: f"{s._e.eventIdentifier()} {s._e.startDate().timeIntervalSince1970():.0f}")
    Location = property(lambda s: str(s._e.location() or ""), lambda s, v: s._e.setLocation_(v))
    IsRecurring = property(lambda s: bool(s._e.hasRecurrenceRules()))
    MeetingStatus = property(lambda s: int(bool(s._e.hasAttendees())))
    AllDayEvent = property(lambda s: bool(s._e.isAllDay()), lambda s, v: s._e.setAllDay_(v))
    Body = property(lambda s: str(s._e.notes() or ""), lambda s, v: s._e.setNotes_(v))
    End = property(lambda s: s._date(s._e.endDate()))

    @property
    def Subject(self) -> str:
        return str(self._e.title() or "")

    @Subject.setter
    def Subject(self, title: str):
        self._e.setTitle_(title)

    @property
    def Start(self) -> datetime:
        return self._date(self._e.startDate())

    @Start.setter
    def Start(self, when: datetime):
        length = self.Duration
        self._e.setStartDate_(self._store.date(when.replace(tzinfo=None)))  # _for_outlook labels a local time UTC
        self.Duration = length

    @property
    def Duration(self) -> int:
        if self.AllDayEvent:  # its end is just before midnight
            return 1440 * max(1, round((self._e.endDate().timeIntervalSince1970() - self._e.startDate().timeIntervalSince1970()) / 86400))
        return round((self._e.endDate().timeIntervalSince1970() - self._e.startDate().timeIntervalSince1970()) / 60)

    @Duration.setter
    def Duration(self, minutes: int):
        # macOS counts the day an all-day event ends on, so it mustn't be the next one.
        self._e.setEndDate_(self._store.date(self.Start + timedelta(minutes=int(minutes) - self.AllDayEvent)))

    def Save(self):
        self._store.save(self._e)

    def Delete(self):
        self._store.remove(self._e)

    @property
    def Parent(self) -> "_Series":
        """Of an event that repeats, all of it from this one on."""
        return _Series(self._store, self._e)

    def weekly(self, until: datetime):
        self._store.weekly(self._e, until)


class _Series(_Event):
    def Delete(self):
        self._store.remove(self._e, all_of_it=True)


class _Store:
    """macOS's calendars (EventKit)."""

    def __init__(self):
        try:
            import EventKit
        except ImportError as e:
            raise ActionError("I'm missing a part I need for that. Run pip install -r requirements.txt, then restart me.") from e
        self.kit, self.store = EventKit, EventKit.EKEventStore.alloc().init()
        self._ask()

    def _ask(self):
        """Full access, asking the first time. 3: allowed."""
        if self.kit.EKEventStore.authorizationStatusForEntityType_(0) == 3:
            return
        done, box = threading.Event(), {}

        def answered(ok, _wrong):
            box["ok"] = bool(ok)
            done.set()
        if self.store.respondsToSelector_("requestFullAccessToEventsWithCompletion:"):
            self.store.requestFullAccessToEventsWithCompletion_(answered)
        else:  # before macOS 14
            self.store.requestAccessToEntityType_completion_(0, answered)
        if not done.wait(ANSWER_WAIT) or not box["ok"]:
            raise ActionError(ask_to_allow("see your calendar", "Calendars"))
        self.store.reset()

    @staticmethod
    def date(when: datetime):
        from Foundation import NSDate

        return NSDate.dateWithTimeIntervalSince1970_(when.timestamp())

    def between(self, start: datetime, end: datetime) -> list[_Event]:
        self.store.refreshSourcesIfNecessary()
        rows = self.store.eventsMatchingPredicate_(self.store.predicateForEventsWithStartDate_endDate_calendars_(self.date(start), self.date(end), None))
        return sorted((_Event(self, e) for e in rows or []), key=lambda e: e.Start)

    def new(self) -> _Event:
        e = self.kit.EKEvent.eventWithEventStore_(self.store)
        home = self.store.defaultCalendarForNewEvents()
        if home is None:
            raise ActionError("There's no calendar on this Mac to add it to.")
        e.setCalendar_(home)
        return _Event(self, e)

    def save(self, event):
        ok, wrong = self.store.saveEvent_span_commit_error_(event, 0, True, None)  # 0: of a repeating event, only this one
        if not ok:
            print(f"[mac] {wrong}")
            raise ActionError("Your calendar wouldn't take that. It may be one you can only read.")

    def weekly(self, event, until: datetime):
        """Have it every week, up to and including that day. 1: weekly."""
        end = self.kit.EKRecurrenceEnd.recurrenceEndWithEndDate_(self.date(until + timedelta(days=1, seconds=-1)))
        event.addRecurrenceRule_(self.kit.EKRecurrenceRule.alloc().initRecurrenceWithFrequency_interval_end_(1, 1, end))

    def remove(self, event, all_of_it: bool = False):
        ok, wrong = self.store.removeEvent_span_commit_error_(event, int(all_of_it), True, None)  # 1: this one and those after it
        if not ok:
            print(f"[mac] {wrong}")
            raise ActionError("Your calendar wouldn't let me cancel that. It may be one you can only read.")


class MacCalendar(Outlook):
    def __init__(self, timeout: float = 25, show: bool = False, store=None, mail=None):
        """mail: a WebMail, for everything to do with email."""
        self.mail = mail
        super().__init__(timeout, show)
        self._pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="calendar")
        self._store, self._new_store = store, _Store

    def _outlook(self):
        raise ActionError(NO_MAIL)  # only its email needs the real one

    def _days(self):
        if self._store is None:
            self._store = self._new_store()
        return self._store

    def _running(self):
        return self._days()

    def _catch_up(self, *_, **__):
        pass

    def get_ready(self):
        pass

    def available(self) -> bool:
        return False

    # ---------- the calendar ----------
    def _events(self, start: datetime, end: datetime, words=(), most: int = 12) -> list:
        import re

        found = [e for e in self._days().between(start, end)
                 if e.Start < end and e.End > start and all(re.search(rf"\b{re.escape(w)}", e.Subject.lower()) for w in words)]
        return found[:most]

    def _made(self, subject: str, when: datetime, minutes: int, location: str, all_day: bool = False, until: datetime | None = None) -> _Event:
        e = self._days().new()
        e._e.setStartDate_(self._days().date(when))
        e.Subject, e.Duration = subject or "Event", int(minutes)
        if location:
            e.Location = location
        if all_day:
            e.AllDayEvent = True
            e.Duration = int(minutes)
        if until:
            e.weekly(until)
        self._acting()
        e.Save()
        return e

    def _add_event(self, subject, when: datetime, minutes: int, location: str, all_day: bool = False, until: datetime | None = None) -> str:
        when = _local(when)
        return self._added(self._made(subject, when, minutes, location, all_day, until), when, until)

    def undo_delete(self, e: dict) -> str:
        """macOS keeps no deleted events, so it is made again."""
        def back():
            until = datetime.fromisoformat(e["until"]) if e.get("until") else None
            self._made(e["subject"], datetime.fromisoformat(e["start"]), e["minutes"], e["location"], e["all_day"], until)
            return f"{e['subject']} is back on your calendar. I had to add it afresh" + (", so the notes that were in it are lost." if e["notes"] else ".")
        return self._call(back, undone=NOT_DONE)

    # ---------- email ----------
    def _mail(self):
        if self.mail is None or not self.mail.chrome.chrome:
            raise ActionError(NO_MAIL)
        return self.mail

    def unread(self, count: int = 5) -> str:
        return self._mail().unread(count)

    def unread_since(self, since: datetime, most: int = 40, launch: bool = True):
        return self.mail.unread_since(since, most, launch) if self.mail and self.mail.chrome.chrome else None

    def search(self, query: str, count: int = 5, where: str = "") -> str:
        return self._mail().search(query, count, where)

    def read(self, query: str = "") -> str:
        return self._mail().read(query)

    def find_email(self, query: str = "") -> str:
        raise ActionError(NO_DELETE)

    def delete_email(self) -> str:
        raise ActionError(NO_DELETE)

    attach = detach = property()  # not there, which is how he knows to say so before he writes the email

    def save_attachments(self, query: str, where: str = "", only: str = "", folder=None):
        return self._mail().save_attachments(query, where, only, folder)

    def draft(self, to: str, subject: str, body: str, again: bool = False, show: bool = False) -> str:
        return self._mail().draft(to, subject, body, again, show or self.show)

    def reply(self, query: str, body: str, everyone: bool = False, again: bool = False, show: bool = False, id: str = "") -> str:
        return self._mail().reply(query, body, everyone, again, show, id)

    def unanswered(self, since: datetime, most: int = 20) -> list[dict]:
        return self._mail().unanswered(since, most)

    def between(self, name: str, most: int = 4) -> list[dict]:
        return self._mail().between(name, most)

    def whole_inbox(self, since: datetime, most: int = 40) -> list[dict]:
        return self._mail().whole_inbox(since, most)

    def answer(self, mail: dict, body: str) -> str:
        return self._mail().answer(mail, body)

    def put_away(self, mails: list[dict], folder: str, go_on=lambda: True):
        return self._mail().put_away(mails, folder, go_on)

    def put_back(self, moved: list[dict], folder: str) -> list[dict]:
        return self._mail().put_back(moved, folder)

    def newest_email(self, query: str = "") -> dict | None:
        return self._mail().newest_email(query)

    @property
    def read_at(self) -> float:
        return self.mail.read_at if self.mail else 0.0

    @read_at.setter
    def read_at(self, _):
        pass  # the web mail keeps that itself

    @property
    def has_draft(self) -> bool:
        return bool(self.mail and self.mail.has_draft)

    @has_draft.setter
    def has_draft(self, _):
        pass  # the email itself says

    @property
    def out_of_sight(self) -> bool:
        return bool(self.mail and self.mail.out_of_sight)

    def show_draft(self) -> bool:
        return bool(self.mail and self.mail.show_draft())

    def bin_draft(self) -> bool:
        return bool(self.mail and self.mail.bin_draft())

    def shown_draft(self) -> dict | None:
        return self.mail.shown_draft() if self.mail else None

    def addressed(self) -> dict | None:
        return self.mail.addressed() if self.mail else None

    def open_draft(self) -> dict | None:
        return self.mail.open_draft() if self.mail else None

    def send_draft(self) -> str:
        return self._mail().send_draft()

    def keep_for_later(self) -> dict:
        return self._mail().keep_for_later()

    def send_kept(self, kept: dict) -> str:
        if self.mail is None:
            raise NotSent(NO_MAIL, again=False)
        return self.mail.send_kept(kept)

    def whose(self, name: str) -> tuple[str, str]:
        return self._mail().whose(name)

    def compose(self, to, subject: str, body: str, files=(), reply_to: str = "") -> dict:
        return self._mail().compose(to, subject, body, files, reply_to)

    def take_back(self, kept: dict):
        self._mail().take_back(kept)

    def discard_draft(self):
        if self.mail:
            self.mail.discard_draft()

    def last_sent(self):
        return self.mail.last_sent() if self.mail else None

    def sent_since(self, seconds: float) -> bool:
        return bool(self.mail and self.mail.sent_since(seconds))

    def email_status(self) -> str:
        return self._mail().email_status()

    def about_last(self) -> str:
        return self.mail.about_last() if self.mail else ""
