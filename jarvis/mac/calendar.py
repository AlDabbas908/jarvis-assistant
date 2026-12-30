"""The calendar on a Mac: whatever accounts the Calendar app has. Email uses Outlook on the web or Mail.app.

It is Outlook's own calendar code (actions/outlook.py) with macOS's events in the place of Outlook's, so
finding, moving and cancelling an event work and sound the same.
"""
from __future__ import annotations

import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta

from .. import clock
from ..actions.outlook import NOT_DONE, Outlook, _when
from ..actions.pc import ActionError
from ..web_mail import OnTheWeb
from . import ask_to_allow

NO_MAIL = "I need Google Chrome on this Mac to read or send your email."
NO_DELETE = "I can't delete email on a Mac: Outlook on the web would delete the whole conversation, not just that one. You can delete it there."
ANSWER_WAIT = 20  # seconds for the user to answer macOS's own question


def _local(when: datetime) -> datetime:
    return clock.local(when)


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
        length = timedelta(minutes=int(minutes) - self.AllDayEvent)
        end = self.Start + length if self.AllDayEvent else clock.local(clock.fixed(self.Start, length))
        self._e.setEndDate_(self._store.date(end))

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
        return sorted((_Event(self, e) for e in rows or []), key=lambda e: e.Start.timestamp())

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


class MacCalendar(OnTheWeb, Outlook):
    no_mail, no_delete = NO_MAIL, NO_DELETE

    def __init__(self, timeout: float = 25, show: bool = False, store=None, mail=None, apple=None):
        """Use an existing Outlook sign-in first. A Chrome profile alone may just be for WhatsApp."""
        self.web = self.mail = mail
        self.apple = apple
        if self.apple and self._uses_outlook():
            self.apple = None
        self.wants_outlook = False  # this request names Outlook, which is then opened to sign in to
        self._choosing = threading.Lock()
        super().__init__(timeout, show)
        self._pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="calendar")
        self._store, self._new_store = store, _Store

    def _uses_outlook(self):
        web = self.web
        return bool(web and web.chrome.chrome and (getattr(web, "_asked_to_sign_in", False) or getattr(web, "_kind", lambda: "")()))

    @property
    def apple_mail(self):
        """Only offer Mail once we know there's an enabled account."""
        return self.apple if self.apple and self.mail is self.apple and self.apple.accounts else None

    def _mail(self, launch=True):
        if self.apple:
            if not self._choosing.acquire(timeout=1):
                raise ActionError("I'm still checking Mail.")
            try:
                if self.apple is None:
                    return super()._mail()
                if self._uses_outlook() and not (self.mail is self.apple and self.apple.has_draft):
                    self.apple, self.mail = None, self.web
                elif self.wants_outlook:
                    self.mail = self.web
                    return super()._mail()
                elif self.apple.check(launch):
                    self.mail = self.apple
                    return self.mail
                else:
                    raise ActionError("I can't see an enabled account in Mail. Check Mail's accounts or sign in to Outlook.")
            finally:
                self._choosing.release()
        return super()._mail()

    def unread_since(self, since, most=40, launch=True):
        try:
            launch = launch and not self.apple  # a look in the background never opens Mail
            return self._mail(launch).unread_since(since, most, launch)
        except ActionError:
            return None

    def find_email(self, query=""):
        if self.apple:
            raise ActionError("I don't delete email on this Mac.")
        return super().find_email(query)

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
                 if e.Start.timestamp() < end.timestamp() and e.End.timestamp() > start.timestamp() and all(re.search(rf"\b{re.escape(w)}", e.Subject.lower()) for w in words)]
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
