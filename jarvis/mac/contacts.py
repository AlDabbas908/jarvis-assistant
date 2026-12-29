"""Read-only access to Contacts. pyttsx3 normally brings PyObjC on a Mac."""
from __future__ import annotations

import json
import threading
from contextlib import contextmanager
from datetime import date

from . import ask_to_allow, osa
from ..actions.pc import ActionError

# A handful of Apple events for the whole book, not one per field per person.
# JSON preserves commas, quotes and line breaks. Neither data nor error messages
# from Contacts may reach osa's diagnostic print. Only the error number crosses.
_READ = """
use framework "Foundation"
use scripting additions

on column(xs)
    set out to {}
    repeat with x in xs
        if contents of x is missing value then
            set end of out to ""
        else
            set end of out to contents of x as text
        end if
    end repeat
    return out
end column

on run argv
    set fieldName to item 1 of argv
    try
        tell application "Contacts"
            if fieldName is "names" then
                set rows to {my column(id of every person), my column(first name of every person), ¬
                    my column(middle name of every person), my column(last name of every person), ¬
                    my column(nickname of every person), my column(phonetic first name of every person), ¬
                    my column(phonetic last name of every person)}
                if item 1 of rows is not (get id of every person) then return "changed"
            else
                set who to item 2 of argv
                set p to person id who
                if fieldName is "company" then
                    set rows to my column({organization of p})
                else if fieldName is "birthday" then
                    set born to birth date of p
                    if born is missing value then return "[]"
                    set rows to {month of born as integer, day of born}
                else if fieldName is "number" then
                    set rows to {my column(label of every phone of p), my column(value of every phone of p)}
                else if fieldName is "email" then
                    set rows to {my column(label of every email of p), my column(value of every email of p)}
                else
                    return "unknown"
                end if
            end if
        end tell
        set buf to current application's NSJSONSerialization's dataWithJSONObject:rows options:0 |error|:(missing value)
        return (current application's NSString's alloc()'s initWithData:buf encoding:4) as text
    on error number n
        return "error " & n
    end try
end run
"""

DENIED = ("macOS hasn't allowed me to read Contacts. In System Settings, Privacy & Security, "
          "open Automation and allow Terminal to use Contacts. Check Contacts there too, then restart me.")
UNAVAILABLE = "I couldn't read Mac Contacts just now."


class AppleScript:
    def __init__(self):
        # macOS keeps the user's decision across launches. Don't even try again
        # this session after a refusal. A restart picks up a change in Settings.
        self.denied = False

    def _read(self, field, *args):
        if self.denied:
            raise ActionError(DENIED)
        try:
            result = osa(_READ, field, *args, own_handler=True, timeout=45)
        except ActionError as exc:
            if "Automation" not in str(exc):
                raise ActionError(UNAVAILABLE) from None
            result = "error -1743"
        if result in ("error -1743", "error -10004", "error -128"):
            self.denied = True
            raise ActionError(DENIED)
        try:
            data = json.loads(result)
            if isinstance(data, list):
                return data
        except ValueError:
            pass
        raise ActionError(UNAVAILABLE)

    def _columns(self, count, field, *args):
        cols = self._read(field, *args)
        if len(cols) != count or any(not isinstance(c, list) or not all(isinstance(s, str) for s in c) for c in cols) or len(set(map(len, cols))) != 1:
            raise ActionError(UNAVAILABLE)
        return zip(*cols)

    def names(self):
        """Rows of ID, given, middle, family, nickname and the two phonetic names."""
        return self._columns(7, "names")

    def company(self, key):
        data = self._read("company", key)
        return data[0] if data and isinstance(data[0], str) else ""

    def values(self, key, field):
        if field == "birthday":
            data = self._read(field, key)
            if not data:
                return []
            return _birthday(data)
        return list(self._columns(2, field, key))


def _birthday(data):
    try:
        born = date(2000, *data)  # only month and day, including February 29
    except (ValueError, TypeError, OverflowError):
        raise ActionError(UNAVAILABLE) from None
    return [("", f"{born.day} {born:%B}")]


def reader():
    """Choose once, before touching the store. Never try a second route around a refusal."""
    try:
        import Contacts
    except ImportError:
        return AppleScript()
    return Framework(Contacts)


class Framework:
    def __init__(self, kit):
        self.kit = kit
        self.denied = self.requested = False
        self.lock = threading.Lock()

    @contextmanager
    def _store(self):
        """Check macOS's saved answer on every read. Only 'not determined' can prompt."""
        kit = self.kit
        try:
            with self.lock:
                kind = kit.CNEntityTypeContacts
                status = kit.CNContactStore.authorizationStatusForEntityType_(kind)
                if status == kit.CNAuthorizationStatusNotDetermined and not self.requested:
                    done = threading.Event()
                    self.requested = True

                    def answered(allowed, error):
                        self.denied = not allowed
                        done.set()

                    store = kit.CNContactStore.alloc().init()
                    store.requestAccessForEntityType_completionHandler_(kind, answered)
                    if not done.wait(45):
                        raise ActionError("I'm still waiting for macOS to allow Contacts. Ask again after you've answered it.")
                    status = kit.CNContactStore.authorizationStatusForEntityType_(kind)
                self.denied = status not in (kit.CNAuthorizationStatusAuthorized, getattr(kit, "CNAuthorizationStatusLimited", 4))
                if self.denied:
                    raise ActionError(ask_to_allow("read your contacts", "Contacts"))
            yield kit.CNContactStore.alloc().init()
        except ActionError:
            raise
        except Exception:
            # A framework exception can quote the record it couldn't read.
            raise ActionError(UNAVAILABLE) from None

    def names(self):
        with self._store() as store:
            k = self.kit
            keys = [k.CNContactIdentifierKey, k.CNContactGivenNameKey, k.CNContactMiddleNameKey, k.CNContactFamilyNameKey,
                    k.CNContactNicknameKey, k.CNContactPhoneticGivenNameKey, k.CNContactPhoneticFamilyNameKey]
            request = k.CNContactFetchRequest.alloc().initWithKeysToFetch_(keys)
            rows = []

            def found(p, stop):
                rows.append(tuple(str(s or "") for s in (p.identifier(), p.givenName(), p.middleName(), p.familyName(),
                                                         p.nickname(), p.phoneticGivenName(), p.phoneticFamilyName())))
                return False  # the out parameter 'stop'

            ok, _ = store.enumerateContactsWithFetchRequest_error_usingBlock_(request, None, found)
            if not ok:
                raise ActionError(UNAVAILABLE)
            return rows

    def _one(self, store, key, field):
        person, _ = store.unifiedContactWithIdentifier_keysToFetch_error_(key, [field], None)
        if person is None:
            raise ActionError(UNAVAILABLE)
        return person

    def company(self, key):
        with self._store() as store:
            p = self._one(store, key, self.kit.CNContactOrganizationNameKey)
            return str(p.organizationName() or "")

    def values(self, key, field):
        with self._store() as store:
            if field == "birthday":
                born = self._one(store, key, self.kit.CNContactBirthdayKey).birthday()
                return _birthday((born.month(), born.day())) if born else []
            if field == "email":
                emails = self._one(store, key, self.kit.CNContactEmailAddressesKey).emailAddresses()
                return [(str(v.label() or ""), str(v.value())) for v in emails]
            phones = self._one(store, key, self.kit.CNContactPhoneNumbersKey).phoneNumbers()
            return [(str(v.label() or ""), str(v.value().stringValue())) for v in phones]
