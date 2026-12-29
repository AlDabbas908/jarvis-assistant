"""Splitting bills with friends: "I paid 40 for dinner with Omar and Sara", "Omar paid 12 for the taxi with me", "Omar paid me back", "who owes me?".

- Who paid, how much, for what and who shared it. From that he works out who owes the user, and whom the user owes. What two others owe each
  other isn't kept.
- "With Omar and Sara" counts the user in, so 40 is split in three. "For Omar and Sara" is for the two of them alone. He says the shares each
  time, so that a wrong guess is heard at once.
- Every currency is counted by itself; nothing is converted. An amount with no currency is in the one from config.yaml, else in that of the
  user's own country, else in the last one used.
- No model is asked, and he pays nothing: he only keeps count of what the user says.
- Reminders are drafts. Each is read out word for word and goes to one person after a yes of its own, also while "always allow" is on. They go
  the way of any other message (messages.py). Nothing is brought up by itself.
- Money only: "who owes what?" is about the jobs of a group project (group_projects.py), and "what does Omar owe me?" about promises (people.py).

Kept in workspace/.jarvis_bills.json, and the same on both computers where his memory is shared.
"""
from __future__ import annotations

import json
import re
import secrets
import threading
import time
import unicodedata
from collections import Counter
from datetime import date, datetime, timedelta
from pathlib import Path

from .request_words import after_preface
from .actions.pc import ActionError
from .actions.runner import Action, confirm_reply
from .group_projects import _NO_ANSWER, _NO_NAME
from .messages import named
from .page_look import CURRENCIES, MONEY, _NUMBER, amount, currency
from .trackers import _and, _cap, _clean, _rx, _stems

ME = "me"
MOST = 2000            # bills and payments kept
MOST_HEADS = 20        # people on one bill
LONGEST = 60           # letters of a name, or of what it was for
MOST_MONEY = 10 ** 9   # hundredths
JUST_NOW = 180         # seconds "it was 45" is about the last bill
ASKED = 90             # and "just the two of us" answers his question
ANY_WORDS = 43200      # seconds in which any message to them is taken for that reminder put another way, so it needs the user's own yes

# ---------- amounts ----------
_UNITS = {w: n for n, w in enumerate("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split())}
_TENS = {w: n * 10 for n, w in enumerate("twenty thirty forty fifty sixty seventy eighty ninety".split(), 2)}
_WORD = "|".join([*_UNITS, *_TENS, "hundred", "thousand"])
_SPOKEN = rf"(?:a (?=hundred|thousand))?(?:{_WORD})(?:(?:[ -]| and )(?:{_WORD}))*(?: and a half| point (?:{_WORD})(?: (?:{_WORD}))?)?"
_FIGURES = _NUMBER  # use the same decimal and grouping separators as amount()
# A number that counts something else than money.
_COUNTS = r"(?!\w)(?!\.\d)(?! ?(?:%|percent\b|per cent\b|[ap]\.?m\b|o'clock|:\d)|[ -](?:ways?|of us|friends?|people|persons?|others|mates|guys|girls|boys|kids|times?|minutes?|hours?|days?|weeks?|months?|years?|million|billion|k|kilos?|km|" \
          r"jan\w*|feb\w*|mar(?:ch)?|apr\w*|may|june?|july?|aug\w*|sep\w*|oct\w*|nov\w*|dec\w*)\b)"
_AMOUNT = _rx(rf"(?<![\w.:-])(?:(?P<pre>{MONEY}) ?)?(?:(?P<n>{_FIGURES})|(?P<w>{_SPOKEN}))(?:[ -]?(?P<post>{MONEY})(?!\w))?{_COUNTS}")
_AMT = r"¤(?P<amt>\d+)"  # an amount, once `_marked` has put them aside
_TIP = _rx(r",? ?\b(?:(?:and|plus|with|adding|then)(?: a| an)? )+(?P<n>\d{1,2}(?:\.\d)?) ?(?:%|percent|per cent)(?: (?:for )?(?:the |a )?(?:tip|service(?: charge)?|tax))?\b(?! off)")

# ---------- people ----------
_FAMILY = _rx(r"my (?=(?:mum|mom|dad|mother|father|brother|sister|uncle|aunt|cousin|grandma|grandpa|wife|husband|girlfriend|boyfriend|roommate|flatmate)\b)")
_RELATED = re.compile(r"[Mm]y (?:friend|mate|brother|sister|uncle|aunt|cousin|wife|husband|girlfriend|boyfriend|roommate|flatmate) (?=[A-Z])")  # "my brother Khalid"
_KIN = _rx(r"(?:mum|mom|dad|mother|father|brother|sister|uncle|aunt|cousin|grandma|grandpa|wife|husband|girlfriend|boyfriend|roommate|flatmate)")
_HOW_PAID = _rx(r"(?:(?:my|the|a) )?(?:credit |debit |bank |gift )?(?:card|cash|visa|master ?card|amex|apple(?: pay)?|google pay|paypal|cliq|zain cash|points|voucher|wallet|phone|own money|money)")
_UNNAMED = _rx(r"(?:(?:me|us|[A-Z]\w+)(?:,| and|, and) )?(?:my |the |some |a (?:few|couple of) |\w+ )?(?:other )?(?:friends?|others|people|mates|classmates|guys|girls|boys|kids|family|parents|cousins|team)")
_NO_ONE = _rx(r"(?:alright|understood|nope|nah|yep|yup|exactly|hmm+|oh|wow|whatever|friday|ultron|edith|jarvis|no worries|got it|noted)\b.*")  # no name, as an answer to "who else was there?"
_US = _rx(r"(?:us|(?:both|the two|two|all) of us|us both|us two|me and (?:him|her|them)|both)")
_THEM = _rx(r"(?:he|she|they|him|her|them)")
_ALL = r"(?:everyone|everybody|they(?: all|'ve all)?|all of them|them all|the others)"

# ---------- what is said ----------
_REMEMBER = _rx(r"^(?:remember|note|keep in mind|don't forget|make a note|write down|put down)(?: that)? (?=\S)")
_DAYS = "monday|tuesday|wednesday|thursday|friday|saturday|sunday"
_ON = _rx(rf",? ?\b(?:(?P<back>yesterday|last night)|(?:on |last |on last )(?P<wd>{_DAYS})(?: night| evening| morning| afternoon)?|(?:earlier )?today|tonight|just now|earlier|this (?:morning|afternoon|evening)|the other day)\b")
_VERB = r"(?:paid|payed|covered|spent|put down|put in|bought|forked out|shelled out)"
_PAID = _rx(rf"(?P<by>.+?)(?:'ve|'s| have| has)?(?: just| already| only)* {_VERB}(?: for)?,? (?P<rest>.*¤.*|.+)")
_SPLIT = _rx(r"(?:i |we |i've |let's |i want to |i need to )?(?:split|divide|share)(?: up)? (?P<rest>.+)")
_COST = _rx(r"(?P<what>(?:the |our |my )?[\w' &-]+?) (?:was|were|cost|came to|is|costs)(?: us)?(?: a total of)? (?P<amt>¤\d+)(?: in total| altogether| in all| total)?(?:,| and| so|\.)* (?:(?P<by>i|[A-Z][\w'-]*(?: [A-Z][\w'-]*)?) (?:paid|covered|got)(?: for)?(?: it| that)?(?:,| and| so|\.)* )?(?P<rest>(?:split|divide|share) .+|with .+)")
_OWN = _rx(r"(?:,| but| and|;|\.)* ?\b(?P<who>mine|my (?:share|part|half|bit)|i|[^\W\d_][\w'-]*?)(?P<s>'s)?(?: (?:share|part|half|bit))? (?:was|is|had|has|came to|have|only had|just had|owes me|owes) ¤(?P<amt>\d+)")
_FILLER = _rx(r"(?:,| and|;|\.)* ?\b(?:it|that|which|this|the (?:bill|total|whole thing))(?:'s| was| came to| comes to| cost| is|,)*(?: us)?(?: a total of)?(?= ¤)")
_SPLIT_IT = _rx(r"(?:,| and| so|;|\.|to be)* ?\b(?:split(?:ting)?|share[ds]?|sharing|divided?|dividing)(?: (?:it|that|this|the (?:bill|cost|total)))?(?: (?:up|evenly|equally|fairly|\w+ ways|in \w+|in half))*(?=,? (?:with|between|among|amongst)\b|$)")
_WHOLE = r"(?: in total| altogether| in all| total| overall)?"
_EACH = r"(?: each| a head| per person| apiece| per head)"

_FOR = r"(?:,? (?:for|from|on) (?P<what>.+?))?"
_BACK = r"(?P<back> back)?"
_JUST = r"(?:'s|'ve| has| have)?(?: just| already| now| finally)*"
_OWES = (  # (what is said, whether it is the user who is owed)
    (_rx(rf"(?P<who>.+?)(?: still)? owes? me(?: back)? {_AMT}(?P<each>{_EACH})?{_FOR}"), True), (_rx(rf"i(?:'ve| have)?(?: just)? (?:lent|loaned|lend) (?P<who>.+?) {_AMT}(?P<each>{_EACH})?{_FOR}"), True),
    (_rx(rf"i(?:'ve| have)?(?: just)? (?:lent|loaned) {_AMT}(?P<each>{_EACH})? to (?P<who>.+?){_FOR}"), True), (_rx(rf"(?P<who>.+?){_JUST} borrowed {_AMT}(?P<each>{_EACH})? (?:from|off) me{_FOR}"), True),
    (_rx(rf"i(?: still)? owe (?P<who>.+?) {_AMT}(?P<each>{_EACH})?{_FOR}"), False), (_rx(rf"(?P<who>.+?){_JUST} (?:lent|loaned) me {_AMT}{_FOR}"), False),
    (_rx(rf"i(?:'ve| have)?(?: just)? borrowed {_AMT}(?: from| off) (?P<who>.+?){_FOR}"), False),
)
_SENT = r"(?:paid|payed|gave|given|sent|transferred|returned|handed)"
_SETTLED = (
    (_rx(rf"(?P<who>.+?){_JUST} {_SENT} me{_BACK}(?: {_AMT})?(?P<each>{_EACH})?(?P<back2> back)?{_FOR}"), True), (_rx(rf"(?P<who>.+?){_JUST} {_SENT}{_BACK} {_AMT}(?P<back2> back)?(?: to me)?"), True),
    (_rx(rf"(?P<who>.+?){_JUST} (?:given|gave|sent|paid|returned) me (?:back )?(?:(?:my|the) money|what (?:he|she|they) owed(?: me)?|everything)(?P<back2> back)?{_FOR}"), True),
    (_rx(rf"i(?:'ve| have)?(?: just)? (?:got|gotten|received) (?:{_AMT}|(?:my|the) money)(?P<back> back)? (?:from|off) (?P<who>.+?){_FOR}"), True),
    (_rx(rf"i(?:'ve| have)?(?: just| already| now)* {_SENT} (?P<back>back )?(?P<who>.+?)(?P<back2> back)?(?: {_AMT})?(?P<back3> back)?{_FOR}"), False),
    (_rx(rf"i(?:'ve| have)?(?: just| already| now)* {_SENT} {_AMT} (?:back )?to (?P<who>.+?){_FOR}"), False),
)
_EVEN = tuple(map(_rx, (
    r"(?P<who>.+?) and (?:i|me) are(?: all| now)* (?:even|square|quits|settled(?: up)?)", r"(?:i'm|i am|we're|we are)(?: all| now)* (?:even|square|quits|settled(?: up)?) with (?P<who>.+)", r"(?:me|i) and (?P<who>.+?) are(?: all| now)* (?:even|square|quits|settled(?: up)?)",
    rf"i(?:'ve| have)?(?: just)? settled(?: up)? with (?P<who>.+)", rf"(?P<who>.+?){_JUST} settled up(?: with me)?", r"(?:call it|call us|make us) (?:even|quits|square) with (?P<who>.+)", r"mark (?P<who>.+?) (?:as )?(?:paid|settled)(?: up)?",
)))
_LET_OFF = tuple(map(_rx, (
    r"(?P<who>.+?) (?:doesn't|don't|does not|do not) (?:have to|need to) pay me(?: back)?(?: any ?more)?", r"(?:forget|clear|cancel|wipe|write off|drop) (?:about )?(?:what (?P<who>.+?) owes? me|(?P<who2>.+?)'s? (?:debt|tab))",
)))
_WHO_OWES = _rx(r"who(?:'s| is| does| all| else)*(?: still)? (?:owes?|owing) me(?: (?:any )?(?:money|cash)| anything| what| how much)?|(?:does|do) (?:anyone|anybody|people)(?: still)? owe me(?: any)?(?: money| anything)?|am i(?: still)? owed(?: any)?(?: money| anything)|"
                r"(?:how much|what) am i(?: still)? owed|how much (?:money )?(?:do|does) (?:people|everyone|everybody|my friends|they(?: all)?) owe me|who(?: still)? (?:hasn't|has not) paid me(?: back)?(?: yet)?|who (?:still )?(?:has|needs|have) to pay me(?: back)?")
_I_OWE = _rx(r"who do i(?: still)? owe(?: (?:any )?money| anything| cash)?(?: to)?|how much (?:money )?do i(?: still)? owe(?: (?:everyone|people|everybody|my friends))?(?: in total| altogether)?|do i(?: still)? owe (?:anyone|anybody|people)(?: any)?(?: money| anything)?|who do i (?:have|need) to pay back")
_ONE_OWES = (
    _rx(r"how much (?:money )?(?:does|do) (?P<who>.+?)(?: still)? owe me(?: now| for .+)?"), _rx(r"how much (?:money )?do i(?: still)? owe (?P<who>.+?)(?: now| for .+)?"), _rx(r"(?:does|do) (?P<who>.+?)(?: still)? owe me(?: any)? (?:money|cash)"),
    _rx(r"do i(?: still)? owe (?P<who>.+?)(?: any)? (?:money|cash)"), _rx(r"(?:has|have|did) (?P<who>.+?) (?:paid|pay) me(?: back)?(?: yet)?"), _rx(r"(?:are|is) (?P<who>.+?) and (?:i|me) (?:even|square|quits|settled(?: up)?)"), _rx(r"am i (?:even|square|settled(?: up)?) with (?P<who>.+)"),
)
_SHOW = _rx(r"(?:show me|show|list|open|what are|go through|read me) (?:all )?(?:(?:my|the|our) )?(?:(?:shared|split) (?:bills|expenses|costs)|debts|ious|bills (?:with|between) (?:my )?friends)|who owes (?:who|whom)(?: (?:money|what|how much))?")
_WAS = _rx(rf"(?:no,? |wait,? |sorry,? |actually,? |i mean,? )*(?:it was|it came to|make (?:it|that)|that was|change (?:it|that) to|the (?:bill|total) was)(?: actually| only| really)? {_AMT}(?P<each>{_EACH})?(?:,? (?:not|instead of) ¤\d+)?{_WHOLE}")
_THERE = (_rx(r"(?:no,? |wait,? |oh,? |and )*(?P<who>.+?)(?: was| were| came)(?: there| in on it| with us)?,? (?:too|as well|also)"), _rx(r"(?:also )?add (?P<who>.+?)(?: to (?:it|that|(?:that|the) (?:last )?(?:bill|one)))?"))
_NOT_THERE = (_rx(r"(?:no,? |wait,? )*(?P<who>.+?) (?:wasn't|weren't|was not|were not|didn't come)(?: there| in on it| with us)?"), _rx(r"(?:take|remove|drop) (?P<who>.+?) (?:off|from|out of) (?:it|that|(?:that|the) (?:last )?(?:bill|one))"))
_DROP = _rx(r"(?:delete|remove|scrap|forget|cancel|drop)(?: about)? (?:(?P<last>(?:that|the last)(?: bill| payment)?)|(?:the |that )?(?P<what>.+?) bill)")
_PAY_UP = r"(?:to (?:pay(?: up)?|pay me(?: back)?|pay (?:his|her|their) (?:share|part|half)|give me (?:my|the) money(?: back)?|settle up(?: with me)?|send me (?:my|the) money)|(?:that )?(?:he|she|they) owes? me(?: (?:money|¤\d+))?|(?:about|for) (?:(?:my|the) money(?: (?:he|she|they) owes? me)?|(?:what|the money) (?:he|she|they)(?: still)? owes?(?: me)?|(?:his|her|their) (?:debt|share)|paying(?: me)?(?: back)?))"
_WHOEVER = r"(?:(?:every(?:one|body)|who(?:ever)?|all the people|people|those|anyone)(?: who| that)?(?: still)? owes? me(?: money| anything)?)"
_REMIND = (
    _rx(rf"(?:remind|nudge|chase(?: up)?|poke|message|text|tell) (?P<all>{_WHOEVER})(?: (?:{_PAY_UP}|about it|for it))?"), _rx(rf"(?:remind|nudge|chase(?: up)?|poke|message|text|tell) (?P<who>.+?) {_PAY_UP}"), _rx(rf"ask (?P<all>{_WHOEVER}) (?:for (?:my|the) money(?: back)?|{_PAY_UP})"),
    _rx(rf"ask (?P<who>.+?) (?:for (?:my|the) money(?: back)?|{_PAY_UP})"), _rx(rf"(?:draft|write|send|prepare)(?: me)? (?:a |the |some )?(?:reminders?|nudges?|messages?) (?:to|for) (?P<all>{_WHOEVER})"),
    _rx(rf"send (?P<all>{_WHOEVER}) a (?:reminder|nudge|message)"), _rx(rf"(?:draft|write|send|prepare)(?: me)? (?:a |the )?(?:reminder|nudge|message) (?:to|for) (?P<who>.+?) {_PAY_UP}"), _rx(r"(?:remind|nudge|chase(?: up)?|poke) (?P<who>.+?) (?:about|for) (?P<what>.+)"),
)


def _in_words(said: str) -> float | None:
    """ "a hundred and twenty five", "twelve and a half", or None for what is no one number ("twelve fifty")."""
    said = said.lower().replace("-", " ")
    said, half = re.subn(r" and a half$", "", said)
    said, _, after = said.partition(" point ")
    total, group, room, hundred = 0, 0, 1000, False
    for w in said.split():
        if w in ("a", "and"):
            continue
        if w == "hundred":
            if group > 9 or hundred:
                return None
            group, room, hundred = (group or 1) * 100, 100, True
        elif w == "thousand":
            if total:
                return None
            total, group, room, hundred = (group or 1) * 1000, 0, 1000, False
        else:
            n = _TENS.get(w) or _UNITS[w]
            if w in _TENS and room < 100 or w in _UNITS and room <= (9 if n > 9 else 1):
                return None
            group, room = group + n, 10 if w in _TENS else 1
    digits = ""
    for w in after.split():
        n = {**_UNITS, **_TENS}.get(w)
        if n is None:
            return None
        digits = str(int(digits) + n) if len(digits) == 2 and digits.endswith("0") and n < 10 else digits + str(n)
    return total + group + (float(f"0.{digits}") if digits else 0) + (0.5 if half else 0)


def _marked(t: str) -> tuple[str, list[tuple[int, str]]]:
    """The text with "¤0", "¤1" for its amounts, and those: (hundredths, currency code or "")."""
    # Never pick up the unsigned tail of "-$10", "minus ten" or "-1,234".
    if re.search(rf"(?<!\w)(?:[-−–]|minus\b|negative\b|سالب) *(?:(?:{MONEY}) *)?(?:\d|(?:{_WORD})\b)", t, re.I):
        return t.replace("¤", " "), []
    found: list[tuple[int, str]] = []

    def one(m):
        coin = currency(m["pre"] or m["post"] or "")
        if m["pre"] and m["post"] and coin != currency(m["post"]):
            return m[0]
        n = amount(m["n"]) if m["n"] else _in_words(m["w"])
        if not n or m["w"] and not coin and n < 2 or not 0 < round(n * 100) <= MOST_MONEY:
            return m[0]
        found.append((round(n * 100), coin))
        return f"¤{len(found) - 1}"
    return _AMOUNT.sub(one, t.replace("¤", " ").replace("٫", ".").replace("٬", ",")), found


def money(c: int, coin: str) -> str:
    """ "13.33 dinars"."""
    n = f"{c // 100:,}" if c % 100 == 0 else f"{c / 100:,.2f}"
    called = CURRENCIES[coin][0] if coin in CURRENCIES else coin
    return f"{n} {called[:-1] if c == 100 and called.endswith('s') else called}".strip()


def shares(e: dict) -> dict[str, int]:
    """What each on a bill has to pay for. What can't be split evenly is for whoever paid, where they are on it."""
    out = dict(e["own"])
    rest, left = [h for h in e["heads"] if h not in out], e["total"] - sum(out.values())
    if rest:
        step = 100 if e["coin"] == "JPY" else 1
        each = left // len(rest) // step * step
        out.update(dict.fromkeys(rest, each))
        over = left - each * len(rest)
        if e["by"] in rest:
            out[e["by"]] += over
        else:
            for h in rest:
                more = min(step, over)
                out[h] += more
                over -= more
            out[rest[0]] += over
    return out


def owed(e: dict) -> dict[str, int]:
    """{name: what this adds to what they owe the user}. Below zero: the user owes them."""
    if e["kind"] == "paid":
        return {e["to"]: e["total"]} if e["by"] == ME else {e["by"]: -e["total"]}
    got = shares(e)
    return {h: c for h, c in got.items() if h != ME} if e["by"] == ME else {e["by"]: -got.get(ME, 0)}


def describe(was: dict, now: dict) -> tuple[str, str]:
    """What was done, and what to say once it is taken back. was, now: {id: what is kept, or None}, for what changed."""
    new, gone = [v for k, v in now.items() if v and not was[k]], [v for k, v in was.items() if v and not now[k]]
    if new and not gone:
        bills = [e for e in new if e["kind"] == "bill"]
        if bills:
            return "noted a shared bill", "That bill is off the count again."
        return "noted that a debt was paid back", "That payment is off the count again."
    if gone and not new:
        return ("deleted a shared bill" if len(gone) == 1 else f"deleted {len(gone)} shared bills"), "It's back on the count." if len(gone) == 1 else "They're back on the count."
    return "changed a shared bill", "That bill is as it was."


def _plain(value: str) -> bool:
    """No direction overrides, log delimiters or markup that changes the readback."""
    return isinstance(value, str) and not any(unicodedata.category(c).startswith("C") for c in value) and not re.search(r"https?://|[\[\]`*]", value, re.I)


class _Say(Exception):
    """What to say in place of doing it."""


class Bills:
    PRIVATE = "(private bill)"
    BLOCKED = "I can only discuss bills with you in private. Nothing changed."

    def __init__(self, file: Path | None = None, user: str = "sir", coin: str = "", now=datetime.now, clock=time.time):
        """file: where it is kept; None: not at all. coin: the currency of an amount said without one, as a code, or ""."""
        self.file, self.user, self.coin, self.now, self.clock = file, user, coin, now, clock
        self.runner = None
        self.standalone = True  # the ledger alone, without the voice or phone interface
        self.messages = lambda: None   # a Messages (messages.py), or None; set by Brain
        self.private = lambda: True  # a direct request on a private device
        self.home = lambda: ""         # the currency of the user's own country, likewise
        self.ambiguous = lambda name: False
        self.known = lambda name: False  # whether that is someone the user has a contact for, likewise
        self.still = lambda said: True   # whether `said` was the last thing he said, so that "make it 6" can be about it, likewise
        self.card: dict | None = None
        self._said = ""                # what he last said about money
        self._lock = threading.RLock()
        self._recent = ("", 0.0)       # the last bill noted, and when
        self._person = ("", 0.0)       # the one person last talked about: "he paid me back"
        self._asked: tuple[dict | None, float] = (None, 0.0)  # a bill he has just asked about: who shared it, or how much it was
        self._drafts: dict[str, tuple[float, str, str]] = {}  # {name: (when, words, debtor)} of reminders he wrote that haven't gone
        # {id: {"kind": "bill", "by", "total", "coin", "what", "day", "heads": [names], "own": {name: a share that was said}}
        #    or {"kind": "paid", "by", "to", "total", "coin", "what", "day"}}. "me" is the user, amounts are in hundredths, ids sort by time.
        self.kept: dict[str, dict] = {}
        self._saved = {}
        try:
            self.take_in(json.loads(file.read_text(encoding="utf-8")).get("kept") or {} if file else {}, save=False)
        except FileNotFoundError:
            pass
        except (OSError, ValueError, AttributeError) as e:
            print(f"(bills: {file.name} couldn't be read: {e.__class__.__name__})")
            try:  # the user's own, so it is put aside, not written over
                from .other_computer import _free

                file.replace(_free(file.parent, file.with_suffix(".unreadable").name))
            except OSError:
                pass

    # ---------- what is kept ----------
    def shareable(self) -> dict[str, dict]:
        with self._lock:
            return json.loads(json.dumps(self.kept))

    def take_in(self, changes: dict, save: bool = True):
        """From the other computer, from the file, or to undo something. None: it is gone."""
        def sum_(v):
            if isinstance(v, bool) or not isinstance(v, int) or not 0 <= v <= MOST_MONEY * MOST_HEADS:
                raise ValueError
            return v
        def name(v):
            if not _plain(v) or not v.strip() or len(v) > LONGEST or not re.fullmatch(r"[\w'. -]+", v):
                raise ValueError
            return v
        with self._lock:
            for key, v in changes.items():
                if not isinstance(key, str) or not re.fullmatch(r"[0-9]{1,16}(?:-[0-9a-f]{2,20})?", key):
                    continue
                if v is None:
                    self.kept.pop(key, None)
                    continue
                try:
                    e = {"kind": v["kind"], "by": name(v["by"]), "total": sum_(v["total"]), "coin": v.get("coin") or "", "what": v.get("what") or "", "day": date.fromisoformat(v["day"]).isoformat()}
                    if not e["total"] or not re.fullmatch(r"(?:[A-Z]{3})?", e["coin"]) or not _plain(e["what"]):
                        continue
                    e["what"] = e["what"][:LONGEST]
                    if e["kind"] == "paid":
                        e["to"] = name(v["to"])
                        if (e["by"] == ME) == (e["to"] == ME):
                            continue
                    elif e["kind"] == "bill":
                        if not isinstance(v["heads"], list) or not 0 < len(v["heads"]) <= MOST_HEADS:
                            continue
                        e["heads"] = list(dict.fromkeys(name(h) for h in v["heads"]))
                        e["own"] = {name(h): sum_(c) for h, c in (v.get("own") or {}).items() if name(h) in e["heads"]}
                        if len(e["heads"]) != len(v["heads"]) or (e["by"] != ME and ME not in e["heads"]) or e["heads"] == [e["by"]] or not set(v.get("own") or {}) <= set(e["heads"]):
                            continue
                        self._checked(e)
                    else:
                        continue
                    self.kept[key] = e
                except (KeyError, TypeError, ValueError, AttributeError, _Say):
                    continue
            self.kept = dict(sorted(self.kept.items()))
            if save:
                self._save()
            else:
                self._saved = self.kept.copy()

    def _save(self):
        if self.file:
            try:
                self.file.parent.mkdir(parents=True, exist_ok=True)
                new = self.file.with_name(self.file.name + ".new")
                new.write_text(json.dumps({"kept": self.kept}, ensure_ascii=False, indent=1), encoding="utf-8")
                new.replace(self.file)
                self._saved = self.kept.copy()
            except (OSError, UnicodeError) as e:
                self.kept = self._saved.copy()
                raise ActionError("I couldn't save that change. Check the bill before trying again.") from e

    def _keep(self, *new: dict, names=()) -> str:
        """Write these down, and give the id of the last."""
        if len(self.kept) + len(new) > MOST:
            raise _Say(f"I'm keeping {MOST:,} bills already, {self.user}. Delete some under what I know about you first.")
        self._in_full(names)
        key = ""
        last = max((int(prefix) for k in self.kept if (prefix := k.partition("-")[0]).isdecimal()), default=0)
        for e in new:
            last = max(int(self.clock() * 1000), last + 1)
            key = f"{last:013d}-{secrets.token_hex(2)}"
            self.kept[key] = e
        self._save()
        return key

    def names(self) -> list[str]:
        return list(dict.fromkeys(n for e in self.kept.values() for n in owed(e)))

    def balances(self) -> dict[str, dict[str, int]]:
        """{name: {currency: what they owe the user}}, below zero where the user owes them. Only what is open."""
        sums: dict[str, Counter] = {}
        for e in self.kept.values():
            for n, c in owed(e).items():
                sums.setdefault(n, Counter())[e["coin"]] += c
        out = {n: {coin: c for coin, c in s.items() if c} for n, s in sums.items()}
        return {n: s for n, s in out.items() if s}

    def _open(self, name: str, entries=None) -> list[tuple[dict, int]]:
        """The bills and payments with someone since they were last even, each with what it added."""
        since: dict[str, list] = {}
        balance = Counter()
        if entries is None:
            entries = ((e, owed(e).get(name)) for e in self.kept.values())
        for e, c in entries:
            if c:
                coin = e["coin"]
                mine = since.setdefault(coin, [])
                balance[coin] += c
                if not balance[coin]:
                    mine.clear()
                    continue
                # Allocate a named repayment only against earlier, matching bills.
                if e["kind"] == "paid" and (words := set(_stems(e["what"]))):
                    for i, (bill, left) in enumerate(mine):
                        if bill["kind"] == "bill" and left * c < 0 and words <= set(_stems(bill["what"])):
                            paid = min(abs(left), abs(c)) * (1 if c > 0 else -1)
                            mine[i] = bill, left + paid
                            c -= paid
                            if not c:
                                break
                if c:
                    mine.append((e, c))
        return [(e, c) for mine in since.values() for e, c in mine if c]

    # ---------- people ----------
    def _names(self, said: str, sure: bool = True, typed: bool = True) -> list[str]:
        """ "me, Omar and my mum" -> ["me", "Omar", "Mum"], [] if one of them is no name. sure: a name nobody has heard before counts, with its capital.
        typed: also without one, where nothing has any."""
        out, small = [], typed and said == said.lower()
        for part in re.split(r"\s*,\s*(?:and\s+)?|\s+(?:and|&)\s+", said.strip(" .,:")):
            part = _RELATED.sub("", re.sub(r"^(?:just |also |only |both )", "", part.strip(), flags=re.I))
            kin, part = part, _FAMILY.sub("", part)
            if re.fullmatch(r"me|i|myself", part, re.I):
                name = ME
            elif not part or re.match(r"(?:send|delete|ignore|submit|buy)\b", part, re.I) or _HOW_PAID.fullmatch(part) or re.search(r"'s$", part) or not re.fullmatch(r"[^\W\d_][\w'.-]*(?: [^\W\d_][\w'.-]*){0,2}", part):
                return []
            else:
                name = self._who(part)
                if not name:
                    if _NO_NAME.search(part) or not (_KIN.fullmatch(part) or self.known(part) or sure and (small or all(w[0].isupper() or not w[0].islower() for w in part.split()))):
                        return []
                    name = f"your {part.lower()}" if kin != part and not re.fullmatch(r"mum|mom|dad", part, re.I) else " ".join(w[:1].upper() + w[1:] for w in part.split())[:LONGEST]
            if name not in out:
                out.append(name)
        return out[:MOST_HEADS]

    def _who(self, said: str) -> str:
        """The name someone has here, or "". Raises _Say where it could be two of them."""
        said = _FAMILY.sub("", said.strip())
        if _THEM.fullmatch(said):
            return self._person[0] if self.clock() - self._person[1] < JUST_NOW else ""
        want, have = said.lower().split(), self.names()
        same = [n for n in have if n.lower().split() == want]
        part = [n for n in have if want and set(want) <= set(n.lower().split())]
        if len(part) > 1:
            raise _Say(f"Which {part[0].split()[0]}, {self.user}: {' or '.join(part)}? Say it again with the whole name.")
        return (same or part or [""])[0]

    def _in_full(self, names: list[str]):
        """ "Omar Khalil", where there was only an "Omar" until now: he is the same one, under his whole name from here on."""
        for name in names:
            short = [n for n in self.names() if n != name and set(n.lower().split()) < set(name.lower().split())]
            if len(short) == 1 and name not in self.names() and not self.ambiguous(short[0]):
                swap = lambda n: name if n == short[0] else n
                for key, old in self.kept.items():
                    e = self.kept[key] = old.copy()  # leave the last saved version intact
                    e["by"] = swap(e["by"])
                    if e["kind"] == "paid":
                        e["to"] = swap(e["to"])
                    else:
                        e["heads"], e["own"] = [swap(h) for h in e["heads"]], {swap(h): c for h, c in e["own"].items()}

    # ---------- what is said ----------
    def handle(self, text: str) -> str | None:
        """What to say if `text` is about money between the user and their friends and can be done at once, else None. See `asked` for the rest."""
        self.card = None
        with self._lock:
            try:
                do = self._heard(text)
                if do is not None and not self.private():
                    return self.BLOCKED
                if do is None or isinstance(do, Action):
                    return None
                self._asked = (None, 0.0)
                self._said = do()
            except (_Say, ActionError) as said:
                self._said = str(said) if self.private() else self.BLOCKED
            return self._said

    def asked(self, text: str) -> Action | None:
        """The action for a reminder, as it takes a while to find someone to write to."""
        with self._lock:
            try:
                do = self._heard(text)
            except _Say:
                return None
            return do if isinstance(do, Action) else None

    def _heard(self, text: str):
        """What `text` wants: something to call that says what came of it, an Action for a reminder, or None."""
        if not _plain(text):
            return None
        t = _REMEMBER.sub("", _clean(text))
        if not t or len(t.split()) > 60 or re.search(r"\b(?:said|says|texted|wrote|messaged|emailed) (?:i|we|he|she|they)\b", t, re.I):
            return None
        question = after_preface(t)
        if _WHO_OWES.fullmatch(question):
            return self._everyone
        if _I_OWE.fullmatch(question):
            return lambda: self._everyone(mine=True)
        if _SHOW.fullmatch(question):
            return self._show
        tip = _TIP.search(t)
        if tip:
            t = f"{t[:tip.start()]}{t[tip.end():]}"
        t, found = _marked(t)
        first = lambda rxs: (m for rx in rxs if (m := rx.fullmatch(t)))
        if answer := self._answered(t, found):
            return None if self.runner else answer  # the runner checks which device answered
        if found and (m := _WAS.fullmatch(t)) and (key := self._last()):
            return lambda: self._was(key, *found[int(m["amt"])], bool(m["each"]))
        if self.kept:
            if ask := self._reminder(t):
                return ask
            for m in first(_ONE_OWES):
                if who := self._who(m["who"]):
                    return lambda: self._one(who)
            for m in first(_EVEN):
                if who := self._all_here(m["who"]):
                    return lambda: self._even(who)
            for m in first(_LET_OFF):
                if who := self._all_here(m["who"] or m["who2"]):
                    return lambda: self._even(who, let_off=True)
            if (m := _DROP.fullmatch(t)) and (key := self._last() if m["last"] else self._bill_for(m["what"])):
                return lambda: self._remove(key) if self.standalone else self._ask_remove(key)
            if key := self._last():
                for rxs, there in ((_THERE, True), (_NOT_THERE, False)):
                    for m in first(rxs):
                        who = self._names(m["who"], sure=there, typed=False)
                        if who and (there or set(who) <= set(self.kept[key].get("heads", ()))) and self.kept[key]["kind"] == "bill":
                            return lambda: self._change(key, who, there)
        for m in first(_ONE_OWES[:4]):  # someone he has never heard of
            if who := self._names(m["who"], sure=True):
                return lambda: f"Nothing that I know of, {self.user}: you haven't told me of any money between you and {'them' if len(who) > 1 else who[0]}."
        for rx, theirs in _OWES:
            if (m := rx.fullmatch(t)) and (who := [n for n in self._names(m["who"]) if n != ME]):
                c, coin = found[int(m["amt"])]
                many = c * len(who)
                what = self._thing(m["what"])
                return (lambda: self._bill(ME, who, many, coin, what)) if theirs else (lambda: self._many([(n, [ME], c, coin, what) for n in who]))
        for rx, theirs in _SETTLED:
            m = rx.fullmatch(t)
            if m and (settled := self._settling(m, theirs, found)):
                return settled
        return self._shared(t, found, tip and float(tip["n"])) if found or self._asks_how_much(t) else None

    def _all_here(self, said: str) -> list[str]:
        """The people meant, if all of them are here: "everyone" is whoever owes the user."""
        if re.fullmatch(_ALL, said, re.I) and not (self._person[0] and _THEM.fullmatch(said)):
            return [n for n, s in self.balances().items() if any(c > 0 for c in s.values())]
        parts = re.split(r"\s*,\s*(?:and\s+)?|\s+(?:and|&)\s+", said.strip())
        who = [self._who(p) for p in parts]
        return list(dict.fromkeys(who)) if all(who) else []

    def _last(self) -> str:
        """The bill noted a moment ago, or ""."""
        key, at = self._recent
        return key if key in self.kept and self.clock() - at < JUST_NOW and self.still(self._said) else ""

    def _thing(self, said: str | None) -> str:
        """What it was for, to go after "for"."""
        said = re.sub(r"\s+", " ", re.sub(r"¤\d+", "", said or "")).strip(" .,:;\"'")
        said = re.sub(r"^(?:my|our) ", "the ", said, flags=re.I)
        return "" if re.fullmatch(r"(?:it|that|this|the bill|a bill|bill|them|everyone|everybody|all of it)?", said, re.I) else said[:LONGEST]

    def _bill_for(self, what: str) -> str:
        """The newest bill for that."""
        words = set(_stems(self._thing(what)))
        return next((k for k, e in reversed(self.kept.items()) if words and e["kind"] == "bill" and words <= set(_stems(e["what"]))), "")

    def _coin(self, coin: str, who: str = "") -> str:
        """The currency of an amount: the one that was said, what is open with `who` where that is one, or the usual one."""
        if coin:
            return coin
        have = list(self.balances().get(who, ())) if who else []
        if len(have) == 1:
            return have[0]
        return self.coin or self.home() or next((e["coin"] for e in reversed(self.kept.values())), "")

    def _asks_how_much(self, t: str) -> bool:
        return bool(re.fullmatch(r"(?:let's )?split the (?:[\w-]+ )?(?:bill|check|cheque|cost) (?:with|between) .+", t, re.I))

    def _shared(self, t: str, found: list, tip: float | None):
        """A bill somebody paid, that others had a part in."""
        by, what, named_ = ME, "", True
        if m := _COST.fullmatch(t):
            what, by, rest = m["what"], m["by"] or "i", f"{m['amt']} {m['rest']}"
        elif m := _PAID.fullmatch(t):
            by, rest = m["by"], m["rest"]
        elif m := _SPLIT.fullmatch(t):
            by, rest, named_ = "i", m["rest"], False
        else:
            return None
        if re.search(r"\?|\b(?:if|when|would|should|could|how|why|what|who)\b", by, re.I) or len(by.split()) > 3:
            return None
        who = self._names(by)
        if len(who) != 1:
            return None
        by = who[0]
        # what one of them had to themselves
        own: dict[str, int] = {}

        def had(m):
            said = re.sub(r"'s$", "", m["who"])
            if re.fullmatch(r"it|that|which|this|what|bill|total|dinner|lunch|breakfast|food|he|she|they", said, re.I):
                return m[0]
            n = [ME] if re.fullmatch(r"mine|my .+|i", said, re.I) else self._names(said)
            if len(n) != 1:
                return m[0]
            if n[0] in own:
                raise _Say("I heard two shares for the same person. I haven't noted that bill.")
            own[n[0]] = found[int(m["amt"])][0]
            return ""
        rest = _OWN.sub(had, f" {rest}") if len(found) > 1 else f" {rest}"
        rest = _FILLER.sub("", rest)
        left = re.findall(r"¤(\d+)", rest)
        if len(left) > 1 or not left and not self._asks_how_much(t):
            return None
        each = bool(re.search(rf"¤\d+{_EACH}\b", rest, re.I))
        rest = re.sub(rf"(?:,| and)*(?: (?:a|the|of))? ?¤\d+(?:{_EACH}|{_WHOLE})(?! \w+ (?:each))", " ", rest, flags=re.I)
        rest = _SPLIT_IT.sub(" ", rest)
        day = self.now().date()
        if on := _ON.search(rest):
            if on["back"]:
                day -= timedelta(days=1)
            elif on["wd"]:
                day -= timedelta(days=(day.weekday() - _DAYS.split("|").index(on["wd"].lower())) % 7 or 7)
            rest = f"{rest[:on.start()]}{rest[on.end():]}"
        # "for dinner", "with Omar and Sara", "between us"
        bits = re.split(r"[\s,]*\b(with|between|among|amongst|for|on|at)\b\s+", f" {re.sub(r'\s+', ' ', rest).strip(' ,.')} ")
        what, heads, unnamed = self._thing(what) or self._thing(re.sub(r"^(?:the )?(?:bill|check|cheque)$", "", bits[0].strip(), flags=re.I)), [], False
        if named_ and re.match(r"(?:me|us|him|her|them)\b", bits[0].strip(), re.I) or bits[0].strip() and bits[0].strip()[:1].isupper() and self._names(bits[0], sure=False):
            return None  # "Omar paid me 10": money that changed hands, not a bill
        for prep, chunk in zip(bits[1::2], bits[2::2]):
            prep, chunk = prep.lower(), re.sub(r"^(?:,|and|so)\s+|[\s,]+(?:and|so)?$", "", chunk.strip()).strip()
            if not chunk or prep == "with" and heads and _THEM.fullmatch(chunk):
                continue
            if prep in ("on", "at"):
                what = f"{what} {prep} {chunk}".strip() if what else chunk if prep == "on" else f"something at {chunk}"
                continue
            if _US.fullmatch(chunk) and prep != "with":
                if by == ME:
                    unnamed = True
                heads += [by, ME]
                continue
            people = [ME if _US.fullmatch(p) else p for p in self._names(re.sub(r"^us\b", "me", chunk, flags=re.I))]
            if prep == "for":
                theirs = re.fullmatch(r"(?P<who>.+?)'s? (?P<what>[a-z].*)", chunk)
                one = self._names(theirs["who"], sure=False) if theirs else []
                if one:
                    heads, what = [*heads, *one], what or f"the {theirs['what']}"
                elif people and (len(people) > 1 or people == [ME] or self._names(chunk, sure=False)) and not (len(people) == 1 and people != [ME] and re.search(r"\b(?:with|between) ", rest, re.I)):
                    heads += people
                elif _UNNAMED.fullmatch(chunk):
                    unnamed = True
                else:
                    what = what or self._thing(chunk)
            elif people:
                heads += people + ([by, ME] if prep == "with" else [])
            elif _UNNAMED.fullmatch(chunk):
                unnamed = True
            elif not _HOW_PAID.fullmatch(chunk):
                if prep != "with" or not what:
                    return None  # shared with something that isn't a person
                what = f"{what} with {chunk}"
        heads = list(dict.fromkeys(heads))
        if unnamed:
            return lambda: f"Tell me their names, {self.user}, and I'll keep count. Say, for one: I paid 40 for dinner with Omar and Sara."
        c, coin = found[int(left[0])] if left else (0, "")
        if own and any(unit and unit != self._coin(coin) for _, unit in found):
            raise _Say("The shares and the total need to be in the same currency. I haven't noted that bill.")
        c = round(c * (1 + (tip or 0) / 100))
        if not heads:
            if by == ME or not self._who(by) and not self.known(by):
                return None  # they are only saying what something cost
            return lambda: self._ask_who(by, c, coin, what, own, day)
        if by != ME and ME not in heads or heads == [by]:
            return None  # between others
        if by == ME and heads == [ME]:
            return None
        if not left:
            return lambda: self._ask_much(by, heads, what, day)
        return lambda: self._bill(by, heads, c * len(heads) if each else c, coin, what, own, day)

    # ---------- a question of his ----------
    def _ask_who(self, by: str, c: int, coin: str, what: str, own: dict, day: date) -> str:
        self._asked = ({"by": by, "total": c, "coin": coin, "what": what, "own": own, "day": day}, self.clock())
        return self._detail(f"Was that just you and {by}, {self.user}, or who else was there?")

    def _ask_much(self, by: str, heads: list[str], what: str, day: date) -> str:
        self._asked = ({"by": by, "heads": heads, "what": what, "day": day}, self.clock())
        return self._detail(f"How much was it, {self.user}?")

    def _detail(self, question):
        if self.standalone:
            return question
        if not self.runner:
            self._asked = (None, 0.0)
            return "Say the bill again with the amount and everyone who shared it."
        pending = self._asked

        def answer(text):
            with self._lock:
                if not self.private() or self._asked is not pending or not _plain(text):
                    return None
                try:
                    do = self._answered(*_marked(_clean(text)))
                except _Say as e:
                    return lambda message=str(e): message
                if not do:
                    return None

            def record():
                with self._lock:
                    if not self.private() or self._asked is not pending:
                        return self.BLOCKED
                    self._asked = (None, 0.0)
                    try:
                        self._said = do()
                    except _Say as e:
                        self._said = str(e)
                    return self._said
            return record

        self.runner._ask(question, None, about=self.PRIVATE)
        self.runner.bind_message()
        self.runner.pending.needs, self.runner.pending.answer = True, answer
        return question

    def _answered(self, t: str, found: list):
        """An answer to what he has just asked."""
        b, at = self._asked
        if b is None or self.clock() - at > ASKED:
            return None
        if not self.still(self._said):
            # The quick box removed the private read-back from conversation history.
            from .quick_ask import may_agree
            p = self.runner and self.runner.pending
            if not (p and p.quick_id and p.about == self.PRIVATE and p.question == self._said and may_agree(p)):
                return None
        if "heads" in b:
            m = re.fullmatch(rf"(?:it was |it's |about |it came to |just )?{_AMT}(?P<each>{_EACH})?{_WHOLE}", t, re.I)
            if not m:
                return None
            c, coin = found[int(m["amt"])]
            return lambda: self._bill(b["by"], b["heads"], c * len(b["heads"]) if m["each"] else c, coin, b["what"], {}, b["day"])
        if re.fullmatch(r"(?:yes,? |yeah,? )?(?:it was )?(?:just |only )?(?:us|me|(?:the )?(?:two|both) of us|us two|(?:him|her|them) and me|me and (?:him|her|them)|nobody(?: else)?|no ?one(?: else)?)(?: two)?", t, re.I):
            who = []
        else:
            said = re.sub(r"^(?:and |also |just |with |it was |there was )+|(?: (?:was|were) there)?(?: too| as well)?$", "", t, flags=re.I)
            who = [n for n in self._names(said, typed=" and " in said) if n not in (ME, b["by"])]
            if not who or len(who) < 2 and len(said.split()) > 3 or _NO_ANSWER.match(said) or _NO_ONE.match(said):
                return None
        return lambda: self._bill(b["by"], [b["by"], ME, *who], b["total"], b["coin"], b["what"], b["own"], b["day"])

    # ---------- noting it ----------
    def _checked(self, e: dict):
        own, rest = sum(e["own"].values()), [h for h in e["heads"] if h not in e["own"]]
        if any(h not in e["heads"] for h in e["own"]):
            other = next(h for h in e["own"] if h not in e["heads"])
            raise _Say(f"You gave yourself a share, {self.user}, without being on the bill. Say it again with everyone who was there." if other == ME else
                       f"You gave {other} a share, {self.user}, but didn't say they were on the bill. Say it again with everyone who was there.")
        if own > e["total"] or not rest and own != e["total"]:
            raise _Say(f"Those shares come to {money(own, e['coin'])}, {self.user}, and the bill was {money(e['total'], e['coin'])}. Say it again and I'll note it.")

    def _bill(self, by: str, heads: list[str], c: int, coin: str, what: str = "", own: dict | None = None, day: date | None = None) -> str:
        e = {"kind": "bill", "by": by, "total": c, "coin": self._coin(coin), "what": what, "day": (day or self.now().date()).isoformat(), "heads": heads, "own": own or {}}
        self._checked(e)
        key = self._keep(e, names=[by, *heads])
        return self._noted(key)

    def _many(self, given: list[tuple]) -> str:
        """What the user owes several people."""
        key = self._keep(*[{"kind": "bill", "by": by, "total": c, "coin": self._coin(coin), "what": what,
                            "day": self.now().date().isoformat(), "heads": heads, "own": {}} for by, heads, c, coin, what in given])
        return self._noted(key) if len(given) == 1 else f"Noted, {self.user}. {self._tell(mine=True)}"

    def _noted(self, key: str) -> str:
        """What a bill comes to, and what is open in all with someone where that isn't the same."""
        e = self.kept[key]
        self._recent = (key, self.clock())
        got, coin = owed(e), e["coin"]
        self._about(list(got))
        self.card = self._as_card()
        lent = len(e["heads"]) == 1  # nothing was shared
        said = f"Noted, {self.user}{': ' + e['what'] if e['what'] and not lent else ''}. "
        if e["by"] != ME:
            said += f"You owe {e['by']} {money(-got[e['by']], coin)}{' for ' + e['what'] if e['what'] and lent else ''}."
            if any(h not in (ME, e["by"]) for h in e["heads"]):
                said += f" That's your share of {money(e['total'], coin)} between {len(e['heads'])}."
        elif len(set(got.values())) == 1 and len(got) > 1:
            said += f"{_cap(_and(list(got)))} owe you {money(next(iter(got.values())), coin)} each."
        else:
            said += f"{_cap(_and([f'{n} owes you {money(c, coin)}' for n, c in got.items()]))}."
            if lent and e["what"]:
                said = f"{said[:-1]} for {e['what']}."
        now = self.balances()
        more = [n for n, c in got.items() if now.get(n, {}).get(coin, 0) != c]
        return said + (f" With what was open before, {'; '.join(self._sum(n) for n in more[:3])}." if more else "")

    def _about(self, names: list[str]):
        self._person = (names[0], self.clock()) if len(names) == 1 else ("", 0.0)

    def _was(self, key: str, c: int, coin: str, each: bool) -> str:
        e = self.kept[key]
        new = {**e, "total": c * len(e.get("heads", (1,))) if each else c, "coin": coin or e["coin"]}
        if e["kind"] == "paid":
            self.kept[key] = new
            self._save()
            who = e["to"] if e["by"] == ME else e["by"]
            self.card = self._as_card()
            return f"{_cap(money(new['total'], new['coin']))} then, {self.user}. {self._left(who)}"
        self._checked(new)
        self.kept[key] = new
        self._save()
        return self._noted(key)

    def _change(self, key: str, who: list[str], there: bool) -> str:
        """Someone was there too, or wasn't."""
        e = self.kept[key]
        heads = list(dict.fromkeys([*e["heads"], *who])) if there else [h for h in e["heads"] if h not in who]
        if heads == e["heads"]:
            return f"I've got them on it already, {self.user}."
        if not [h for h in heads if h != e["by"]] or e["by"] != ME and ME not in heads:
            return f"Then there's nobody left to share it with, {self.user}. Say delete that bill if it shouldn't count at all."
        new = {**e, "heads": heads[:MOST_HEADS], "own": {h: c for h, c in e["own"].items() if h in heads}}
        self._checked(new)
        self.kept[key] = new
        self._save()
        return self._noted(key)

    def _ask_remove(self, key: str) -> str:
        if not self.runner:
            return "I can't ask for confirmation with actions off. Nothing deleted."
        before = self.shareable()[key]
        approved = False

        def answer(said):
            nonlocal approved
            approved = self.runner.pending is p and not p.parked and bool(re.fullmatch(r"yes(?:,? please)?[.!]?", said, re.I))

        def remove():
            nonlocal approved
            with self._lock:
                if not approved or p.question != question:
                    return "Nothing deleted. Ask again and say yes to that bill."
                approved = False
                if not self.private() or self.kept.get(key) != before:
                    return "That bill is no longer available as read. Nothing deleted."
                return self._remove(key)

        question = self.runner._ask(f"{self.line(before)}. Shall I take that off the count?", remove, about=self.PRIVATE)
        self.runner.bind_message()
        p = self.runner.pending
        p.adjust = answer
        return question

    def _remove(self, key: str) -> str:
        e = self.kept.pop(key)
        self._save()
        self.card = self._as_card()
        return f"I've taken {money(e['total'], e['coin'])}{' for ' + e['what'] if e['what'] else ''} off the count, {self.user}. Say undo that to bring it back."

    # ---------- paying back ----------
    def _settling(self, m, theirs: bool, found: list):
        """ "Omar paid me back", "I paid Sara 10": only where there is something open, or it says "back"."""
        got = lambda k: m.groupdict().get(k)
        who = self._all_here(got("who")) if self.kept else []
        if not who:
            return None
        back, sign, now = bool(got("back") or got("back2") or got("back3")), 1 if theirs else -1, self.balances()
        due = [n for n in who if any(c * sign > 0 for c in now.get(n, {}).values())]
        if not got("amt") and not back and not re.search(r"\b(?:paid|money|owed|everything)\b", m[0], re.I) or not due and not back:
            return None
        if not due:
            return lambda: f"{self._sum(who[0], cap=True)}, {self.user}, so there was nothing to pay back. I haven't changed anything."
        if not got("amt"):
            return lambda: self._cleared(due, sign, got("what"))
        if len(who) > 1 and not got("each"):
            return lambda: f"How much was from each of them, {self.user}? Tell me one at a time."
        c, coin = found[int(got("amt"))]
        return lambda: self._paid(who, sign, c, coin, self._thing(got("what")))

    def _payment(self, who: str, sign: int, c: int, coin: str, what: str = "") -> dict:
        return {"kind": "paid", "by": who if sign > 0 else ME, "to": ME if sign > 0 else who, "total": c, "coin": coin, "what": what, "day": self.now().date().isoformat()}

    def _paid(self, who: list[str], sign: int, c: int, coin: str, what: str = "") -> str:
        key = self._keep(*[self._payment(n, sign, c, self._coin(coin, n), what) for n in who])
        return self._told(key, who)

    def _cleared(self, who: list[str], sign: int, what: str | None = None) -> str:
        """All that is open one way, or what one bill was."""
        thing, new, now = self._thing(what), [], self.balances()
        for n in who:
            open_ = {coin: c * sign for coin, c in now[n].items() if c * sign > 0}
            if thing:
                words = set(_stems(thing))
                for e, c in self._open(n):
                    if e["kind"] == "bill" and words <= set(_stems(e["what"])) and c * sign > 0 and open_.get(e["coin"]):
                        new.append(self._payment(n, sign, min(c * sign, open_[e["coin"]]), e["coin"], e["what"]))
                        open_[e["coin"]] -= new[-1]["total"]
            else:
                new += [self._payment(n, sign, c, coin) for coin, c in open_.items()]
        if not new:
            return f"I have nothing open for {thing} with {_and(who)}, {self.user}. {'; '.join(self._sum(n, cap=not i) for i, n in enumerate(who))}."
        return self._told(self._keep(*new), who, sum(e["total"] for e in new) if len({e["coin"] for e in new}) == 1 else 0, new[0]["coin"])

    def _told(self, key: str, who: list[str], c: int = 0, coin: str = "") -> str:
        self._recent = (key, self.clock()) if len(who) == 1 else ("", 0.0)
        self._about(who)
        self.card = self._as_card()
        return f"Noted, {self.user}{', ' + money(c, coin) if c else ''}. {' '.join(self._left(n) for n in who[:4])}"

    def _left(self, who: str) -> str:
        return f"{self._sum(who, still=True, cap=True)}." if who in self.balances() else f"You and {who} are even."

    def _even(self, who: list[str], let_off: bool = False) -> str:
        """Nothing is open any more, whichever way it was. let_off: only what they owe the user."""
        now = self.balances()
        new = [self._payment(n, 1 if c > 0 else -1, abs(c), coin) for n in who for coin, c in now.get(n, {}).items() if c > 0 or not let_off]
        if not new:
            return f"{self._sum(who[0], cap=True)}, {self.user}." if who else f"Nobody owes you anything, {self.user}."
        self._keep(*new)
        self._recent = ("", 0.0)
        self._about(who)
        self.card = self._as_card()
        was = "; ".join(self._sum(n, of=now[n]) for n in who if n in now)
        return f"Done, {self.user}: nothing is open with {_and(who)} any more. It was: {was}. Say undo that if you didn't mean it." if not let_off else f"That's kind of you, {self.user}. {' '.join(self._left(n) for n in who)}"

    # ---------- telling ----------
    def _sum(self, who: str, still: bool = False, cap: bool = False, of: dict | None = None) -> str:
        """ "Omar owes you 20 dinars", "you owe Omar 5 euros", or that they are even."""
        now = self.balances().get(who, {}) if of is None else of
        still_ = " still" if still else ""
        theirs, mine = ([money(abs(c), coin) for coin, c in now.items() if c * s > 0] for s in (1, -1))
        said = " and ".join(x for x in (f"{who}{still_} owes you {_and(theirs)}" if theirs else "", f"you{still_} owe {who} {_and(mine)}" if mine else "") if x) or f"you and {who} are even"
        return _cap(said) if cap else said

    def _fors(self, who: str) -> str:
        whats = list(dict.fromkeys(e["what"] for e, c in self._open(who) if e["what"] and e["kind"] == "bill"))
        return f" for {_and([*whats[-3:]])}" if whats and len(whats) < 4 else ""

    def _tell(self, mine: bool = False) -> str:
        """Everyone who owes the user, or (mine) whom the user owes, most first."""
        sign = -1 if mine else 1
        found = [(n, {coin: c * sign for coin, c in s.items() if c * sign > 0}) for n, s in self.balances().items()]
        found = sorted(((n, s) for n, s in found if s), key=lambda x: -max(x[1].values()))
        if not found:
            return ""
        say = [f"{f'{n} owes you' if not mine else f'you owe {n}'} {_and([money(c, coin) for coin, c in s.items()])}{self._fors(n)}" for n, s in found[:5]]
        coins = {coin for _, s in found for coin in s}
        said = _cap("; ".join(say[:5])) + (f"; and {len(found) - 5} more, on your screen" if len(found) > 5 else "") + "."
        return said + (f" That's {money(sum(s[c] for _, s in found for c in s), next(iter(coins)))} in all." if len(found) > 1 and len(coins) == 1 else "")

    def _everyone(self, mine: bool = False) -> str:
        if not self.kept:
            return f"Nobody that I know of, {self.user}. Tell me when you pay for something, such as: I paid 40 for dinner with Omar and Sara." if not mine else f"Nobody that I know of, {self.user}. Tell me when somebody pays for you, such as: Omar paid 12 for the taxi with me."
        self.card = self._as_card()
        asked, other = self._tell(mine), self._tell(not mine)
        return (asked or (f"You don't owe anyone anything, {self.user}." if mine else f"Nobody owes you anything, {self.user}.")) + (f" {other}" if other else "")

    def _show(self) -> str:
        if not self.kept:
            return self._everyone()
        self.card = self._as_card()
        return " ".join(x for x in (self._tell(), self._tell(mine=True)) if x) or f"Everyone's even, {self.user}."

    def _one(self, who: str) -> str:
        self._about([who])
        self.card = self._as_card()
        return f"{self._sum(who, cap=True)}{self._fors(who) if who in self.balances() else ''}, {self.user}."

    def _on(self, day: str) -> str:
        d = date.fromisoformat(day)
        return f"{d.day} {d:%B}" + (f" {d.year}" if d.year != self.now().year else "")

    def _as_card(self) -> dict:
        now, lines = self.balances(), []
        entries = {n: [] for n in now}
        for e in self.kept.values():
            for n, c in owed(e).items():
                if n in entries:
                    entries[n].append((e, c))
        for n in sorted(now, key=lambda n: -max(now[n].values())):
            lines.append(f"### {self._sum(n, cap=True, of=now[n])}")
            for e, c in self._open(n, entries[n]):
                what = f"{_cap(e['what'] or 'Lent')}" if e["kind"] == "bill" else f"{'You' if e['by'] == ME else n} paid back"
                lines.append(f"- {what}, {self._on(e['day'])}: {'' if c > 0 else '−'}{money(abs(c), e['coin'])}")
        return {"title": "Who owes whom", "text": "\n".join(lines) or "Everyone's even", "key": "bills", "private": True, "about": self.PRIVATE}

    def line(self, e: dict) -> str:
        """A bill or a payment in one line, for the page of what he knows (known.py)."""
        by, c = "You" if e["by"] == ME else e["by"], money(e["total"], e["coin"])
        if e["kind"] == "paid":
            return f"{by} paid {'you' if e['to'] == ME else e['to']} back {c}"
        return f"{by} paid {c}{' for ' + e['what'] if e['what'] else ''}, shared by {_and(['you' if h == ME else h for h in e['heads']])}"

    # ---------- the planner's step ----------
    def act(self, a: Action) -> tuple[str, str]:
        """A step of a plan: (kind, what to say). Raises ActionError."""
        self.card = None
        if not self.private():
            raise ActionError(self.BLOCKED)
        what = a.target.strip().lower()
        if what == "nudge":
            return self._nudge(a)
        with self._lock:
            if what == "remind":
                try:
                    names = self._all_here(a.text) if a.text.strip().lower() not in ("", "all") else []
                except _Say as e:
                    raise ActionError(str(e)) from e
                return "data", self._nobody(names[0] if names else a.text if a.text.strip().lower() != "all" else "")
            pending = self.runner and self.runner.pending
            said = self.handle(a.text) or (self._everyone() if what == "show" else "")
            if self.runner and self.runner.pending is not pending:
                return "ask", said
        if not said:
            raise ActionError("I didn't catch who paid what. Say it like this: I paid 40 for dinner with Omar and Sara, or Omar owes me 15.")
        return "data", said

    def spelled_out(self, actions: list[Action]) -> list[Action]:
        """Reminders to several people are a step each, so that each is heard and gets a yes or a no of its own."""
        out = []
        for a in actions:
            if a.tool == "split_bill" and a.target.strip().lower() not in ("remind", "nudge") and (asks := self.asked(a.text)):
                a = asks  # a model that put "remind Omar to pay me back" down as something to note
            if a.tool != "split_bill" or a.target.strip().lower() != "remind":
                out.append(a)
                continue
            with self._lock:
                owing = [n for n, s in self.balances().items() if any(c > 0 for c in s.values())]
                try:
                    who = owing if a.text.strip().lower() in ("", "all") else [n for n in self._all_here(a.text) if n in owing]
                except _Say:
                    who = []  # act asks which one
            out += [Action("split_bill", "nudge", text=n, count=len(who) if not i else 0) for i, n in enumerate(who)] or [a]
        return out

    # ---------- reminders ----------
    def _reminder(self, t: str) -> Action | None:
        for rx in _REMIND:
            m = rx.fullmatch(t)
            if not m:
                continue
            got = m.groupdict()
            if got.get("all"):
                return Action("split_bill", "remind", text="all")
            who = self._all_here(got["who"])
            if who and (not got.get("what") or self._bill_for(got["what"]) and any(c > 0 for n in who for c in self.balances().get(n, {}).values())):
                return Action("split_bill", "remind", text=", ".join(who))
        return None

    def _nobody(self, who: str) -> str:
        """There is nobody to write to: why."""
        if who in self.names():
            return f"{self._sum(who, cap=True)}, {self.user}, so there's nothing to remind them of."
        return f"I don't have any money between you and {who}, {self.user}." if who else f"Nobody owes you anything that I know of, {self.user}."

    def letter(self, who: str) -> str:
        """A reminder in the user's own voice. Days are said whole, as it may be sent or read later."""
        due = {coin: c for coin, c in self.balances().get(who, {}).items() if c > 0}
        sums = [money(c, coin) for coin, c in due.items()]
        bills = [e for e, c in self._open(who) if e["kind"] == "bill" and e["coin"] in due and c > 0 and e["what"]]
        day = date.fromisoformat(bills[0]["day"]) if len(bills) == 1 else None
        whats = list(dict.fromkeys(e["what"] for e in bills))
        about = f" for {_and(whats)}" if 0 < len(whats) < 4 else ""
        if about and day and day < self.now().date():
            about += f" on {day:%A} {day.day} {day:%B}"
        return f"Hey{'' if who.startswith('your ') else ' ' + who.split()[0]}, just a little reminder about the {_and(sums)}{about}. Whenever you get the chance. Thanks!"

    def _nudge(self, a: Action) -> tuple[str, str]:
        who = a.text
        with self._lock:
            if not any(c > 0 for c in self.balances().get(who, {}).values()):
                return "data", self._nobody(who)
            text = self.letter(who)
            self._about([who])
            before = f"That's {a.count} to write to, one at a time. " if a.count > 1 else ""
            hands = self.messages()
            if hands is None:
                self.card = {"title": "Bill reminder", "text": text, "private": True, "about": self.PRIVATE}
                return "data", f"I can't send messages here, so this is for you to send {who}: \"{text}\""
            to = who.removeprefix("your ")  # "your brother" is Brother in their contacts
            self._drafts[to] = (self.clock(), text, who)
        try:
            kind, said = hands.act(Action("message", "", text=text, to=to))
        except ActionError:
            self._drafts.pop(to, None)
            raise
        p = hands.runner.pending
        if p is not None and p.sending:
            p.about = self.PRIVATE
        if p is not None and p.sending and not p.refused:
            p.refused = lambda: self._drafts.pop(to, None) and None
        return kind, before + said

    def protect(self, person, text):
        """Guard the final question, including after a choice of contact or a revision."""
        with self._lock:
            key = self._draft_for(person.name, str(text))
            if not key:
                return
            draft = self._drafts[key]
            _, original, who = draft
        messages = self.messages()
        contacts = messages.contacts.find(key)
        runner = messages.runner
        p = runner.pending
        p.about = self.PRIVATE
        send, adjust, question, until = p.run, p.adjust, p.question, p.expires
        approved = False

        def answer(said):
            nonlocal approved
            approved = False
            if adjust and (changed := adjust(said)) is not None:  # keep the Apple source check
                return changed
            if runner.pending is p and not p.parked and confirm_reply(said, True, question) == "yes":
                approved = not re.search(r"\b(?:e[ -]?mail|i am|we are|it is)\b", said, re.I)

        def checked():
            nonlocal approved
            with self._lock:
                if not approved or not self.private() or p.question != question or p.parked or time.time() > until:
                    raise ActionError("Nothing sent. Ask me for a fresh reminder.")
                approved = False
                if contacts != messages.contacts.find(key):
                    raise ActionError("That contact has changed. Nothing sent. Check the number and ask me again.")
                if (self._drafts.get(key) is not draft or not any(c > 0 for c in self.balances().get(who, {}).values())
                        or self.letter(who) != original):
                    raise ActionError("The bill has changed. Nothing sent. Ask me for a fresh reminder.")
                try:
                    return send()
                except ActionError:
                    raise
                except Exception as e:  # delivery may have succeeded before the connection broke
                    raise ActionError("I'm not sure whether the reminder went. Check the chat. I won't try again.") from e

        p.adjust, p.run, p.allow, p.keep = answer, checked, "", None  # scheduled messages cannot check the balance at delivery

    def _draft_for(self, name: str, text: str) -> str:
        now = self.clock()
        self._drafts = {k: v for k, v in self._drafts.items() if now - v[0] < ANY_WORDS}
        # Two people with the same first name and equal shares can have word-for-word identical reminders.
        for k in self._drafts:
            if k.casefold() == name.casefold():
                return k
        return next((k for k, v in self._drafts.items() if v[1] == text or named(name, k) or named(k, name)), "")

    def asks_first(self, name: str, text: str) -> bool:
        """Whether a message to `name` is a reminder of his own wording, or may be that put another way: nobody but the user says yes to it (messages.py)."""
        with self._lock:
            return bool(self._draft_for(name, text))

    def went(self, name: str, text: str):
        """A message to `name` has gone."""
        with self._lock:
            key = self._draft_for(name, text)  # first, as it puts a new dict there
            self._drafts.pop(key, None)


def make_bills(cfg, brain, keep: bool = True) -> Bills | None:
    """From `bills:` in config.yaml (on when it's missing). Call it after make_group_projects, whose say in messages it keeps."""
    raw = cfg.raw.get("bills") or {}
    if not raw.get("enabled", True):
        return None
    it = Bills(cfg.path(cfg.codex.get("workspace", "./workspace")) / ".jarvis_bills.json" if keep else None, str(cfg.raw.get("user_name", "sir")), currency(str(raw.get("currency") or "")))
    hands = brain.actions
    it.runner, it.standalone = hands, False
    it.messages = lambda: hands.messages if hands else None

    def private():
        if brain.show_off and brain.show_off.covered or brain.screen_share and brain.screen_share.on or getattr(brain.stage, "presenting", False):
            return False
        if hands:
            return bool(brain._apple_source())
        from .guard import locked
        return not (brain.perhaps_not_me or brain._from_elsewhere() or brain.always_allow.standing_in) and locked() is False
    it.private = private

    def home() -> str:
        from .missions import AT_HOME

        missions = getattr(brain, "missions", None)
        return AT_HOME.get(((missions._home() if missions else None) or {}).get("code", ""), "")
    it.home = home
    if hands and hands.messages:
        m = hands.messages
        it.known = lambda name: bool(m.contacts.find(name))
        it.ambiguous = lambda name: len(m.contacts.find(name)) > 1
        m.bill_draft, m.protect_bill = it.asks_first, it.protect
        asks, went = m.asks_first, m.went
        m.asks_first = lambda name, text: asks(name, text) or it.asks_first(name, text)

        def gone(name, text):
            went(name, text)
            it.went(name, text)
        m.went = gone
    return it
