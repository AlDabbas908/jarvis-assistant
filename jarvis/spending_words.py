"""Requests about receipts are understood here, from the user's own words. No planner can grant access."""
from __future__ import annotations

import re
from dataclasses import dataclass, replace
from datetime import date, timedelta

from .actions.runner import plain
from .orders import _ADDRESS
from .receipts import SORTS

SCOPE = "These are just receipts in one mailbox. Cash, other cards and other mailboxes may be missing."
_SORT = "|".join(SORTS)
_MONTHS = "january february march april may june july august september october november december".split()
_WHEN = re.compile(rf"\b(?:(this|last|previous) month|(?:in|for|during) ({'|'.join(_MONTHS)}))\b")
_BOX = re.compile(rf"(?:(?:look|check|search)(?: for)? (?:my )?(?:spending|receipts|purchases) (?:in|on|at|from|using) (?:my )?|use ){_ADDRESS}(?: for (?:my )?(?:spending|receipts|purchases))?")
_YES = re.compile(r"yes(?: please| use (?:it|that one|the same one))?|yeah|sure|go ahead|use (?:it|that one|the same (?:one|mailbox))")
_NO = re.compile(r"no(?: thanks)?|nope|don't|do not|never mind|no use another (?:one|mailbox)")
_WHERE = re.compile(r"where (?:did|does|has) (?:all )?my money (?:go|gone)|what (?:did i spend|have i spent) (?:all )?my money on|add up my receipts")
_SPENT = re.compile(r"(?:how much (?:money )?(?:did i spend|have i spent|i've spent|i spent)|what (?:did i spend|have i spent))"
                    rf"(?: (?:(?:on|for) (?:my )?(?P<sort>{_SORT})|(?:at|with|in|from) (?P<shop>[\w '&.-]{{1,48}})))?")
_SHOW = re.compile(r"(?:(?:show|tell|give|list|break down|what's|what is|what was)(?: me)? (?:a breakdown of )?)?(?:my )?(?:spending|purchases|spending breakdown|spending report|expenses)")
_BIG = re.compile(r"(?:what(?:'s| was| is)|show(?: me)?|which was) my (?:biggest|largest|most expensive) (?:purchase|payment|order)|what did i spend (?:the )?most on")
_COMPARE = re.compile(r"compare (?:it|that|this|this month|(?:my )?spending(?: this month)?) (?:with|to|and) last month|how does (?:it|that|my spending|this month) compare (?:with|to) last month")
_SHEET = re.compile(r"(?:put|save|export|write|turn) (?:my )?(?P<what>it|that|this|them|spending|expenses|purchases) (?:in|to|as|into) (?:an? )?(?:excel(?: spreadsheet| sheet)?|spreadsheet)")
_ALOUD = re.compile(r"(?:say|read|tell)(?: me)?(?: out)? (?:it|that|the (?:total|amount)s?|my spending)(?: to me)?(?: out loud| aloud)")
_UNIT = r"(?:[a-z]{3}|(?:\w+ )?(?:dollars?|euros?|pounds?|dinars?|riyals?|dirhams?|yen|francs?|rupees?|pesos?)|[$€£])"
_CONVERT = re.compile(r"(?:convert|change|put|show(?: me)?|give me|what(?:'s| is)|how much is) "
                      rf"(?P<what>it|that|this|those|the totals?|all of it|my spending|my expenses) (?:all )?(?:into|in|to) {_UNIT}")
_BAD = re.compile(r"(?:(?:should i|how (?:do|can) i|help me) (?:spend less|save (?:money|more)|reduce my spending|invest|cut (?:back on )?my spending)|"
                  r"(?:give me |any )?(?:financial|spending|investment|credit|saving) (?:tips|advice)|"
                  r"(?:pay|refund|return|cancel|dispute|reply to|open (?:a |the )?link (?:in|for)) (?:my |that |the )?(?:(?:biggest|last|largest) )?(?:purchase|receipt|charge)s?)\b.*")
_NUMBER = "first second third fourth fifth sixth seventh eighth ninth tenth".split()
_COUNT = "one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split()
_ROWS = {word: n for words in (_NUMBER, _COUNT) for n, word in enumerate(words, 1)}
for _i, _word in enumerate("twenty thirty forty fifty sixty seventy eighty ninety".split(), 2):
    _ROWS[_word] = _i * 10
    _ROWS.update({f"{_word} {w}": _i * 10 + n for n, w in enumerate(_COUNT[:9], 1)})
_ONE = rf"(?:the )?(?:number |row |purchase )?(?P<n>\d{{1,3}}|{'|'.join(_ROWS)})(?: one)?"
_EDIT = re.compile(rf"(?:(?:{_ONE}|that(?: one)?|it|this(?: one)?) ?(?:(?:is|was) ?(?:a )?|(?:'s|as) )?"
                   rf"(?P<change>{_SORT}|(?:wasn't|isn't|was not|is not) mine|(?:a )?(?:present|gift)(?: leave it out)?)|leave (?:it|that(?: one)?) out)")


@dataclass(frozen=True)
class Query:
    month: date
    category: str = ""
    shop: str = ""
    biggest: bool = False
    compare: bool = False
    sheet: bool = False
    aloud: bool = False

    @property
    def previous(self):
        return (self.month - timedelta(days=1)).replace(day=1)


def said(text: str) -> str:
    return plain(text).lower().replace(", ", " ")


def permission(t: str, asked: bool) -> tuple[str, str] | None:
    if m := _BOX.fullmatch(t):
        if not t.startswith("use ") or " for " in t or asked:
            return "use", m["at"]
    if re.fullmatch(r"(?:stop|don't|do not) (?:checking|reading|looking (?:at|in|for)|using|tracking|counting) (?:my )?(?:(?:mail|email|mailbox|inbox) for (?:my )?)?(?:spending|receipts|purchases)", t):
        return "stop", ""
    if asked:
        if re.fullmatch(_ADDRESS, t):
            return "use", t
        if _YES.fullmatch(t) or _NO.fullmatch(t):
            return "answer", "yes" if _YES.fullmatch(t) else "no"
    return None


def correction(t: str):
    """An explicit line, or 0 for 'that one'. With more than one he can ask which."""
    t = t.replace("-", " ")
    if re.fullmatch(r"(?:that|it)(?:'s| is) (?:fine|right|okay|ok)", t):
        return 0, "fine"  # counts a receipt only when one has just been picked, as it may be said of the whole card
    if re.fullmatch(r"that one(?:'s| is) (?:fine|mine|right|okay|ok)|(?:that|it)(?:'s| is) mine|(?:count|include) (?:that(?: one)?|it|this(?: one)?)", t):
        return 0, "count"
    count = re.fullmatch(r"(?:count|include) (?:the )?([\w '&.]{1,48})", t)
    if count:
        t = count[1]
        if not re.fullmatch(_ONE, t):
            return (0, "count " + t.removesuffix(" one")) if t.endswith(" one") else None
    if m := _EDIT.fullmatch(t) or re.fullmatch(_ONE, t):
        n = m["n"]
        change = "count" if count else m.groupdict().get("change", "") or ("leave out" if "leave" in t else "")
        return (_ROWS[n] if n in _ROWS else (int(n) or -1) if n else 0), change
    return None


def understand(t: str, today: date, last: Query | None = None) -> Query | str | None:
    """A question or a refusal. Only a recent spending card gives 'it' a meaning."""
    t = t.lower()
    month = today.replace(day=1)
    if _BAD.fullmatch(t):
        return "I can only add up and compare your receipts."
    no_rate = "I don't convert currencies. I have no dated exchange rate I can check."
    if (m := _CONVERT.fullmatch(t)) and (last or m["what"].startswith("my ")):
        return no_rate
    if re.fullmatch(r"am i spending (?:more|less) than last month", t):
        return Query(month, compare=True)
    if _COMPARE.fullmatch(t):
        return replace(last or Query(month), month=month, compare=True, sheet=False, aloud=False)
    if last and re.fullmatch(r"make (?:it|that|this) (?:an? )?(?:excel )?spreadsheet", t):
        return replace(last, sheet=True, aloud=False)
    if m := _SHEET.fullmatch(t):
        if m["what"] in ("spending", "expenses", "purchases"):
            return replace(last or Query(month), sheet=True, aloud=False)
        return replace(last, sheet=True, aloud=False) if last else None
    if _ALOUD.fullmatch(t) and (last or "my spending" in t):
        return replace(last or Query(month), aloud=True, sheet=False)
    aloud = t.endswith((" out loud", " aloud"))
    t = re.sub(r"(?: out loud| aloud)$", "", t)
    t = re.sub(r"^(?:tell me |show me )(?=how much|where did)", "", t)
    when = _WHEN.search(t)
    if when:
        if when[2]:
            number = _MONTHS.index(when[2]) + 1
            month = date(today.year - (number > today.month), number, 1)
        elif when[1] != "this":
            month = (month - timedelta(days=1)).replace(day=1)
        t = " ".join((t[:when.start()] + t[when.end():]).split()).removesuffix(" for")
    q = Query(month, aloud=aloud)
    if _WHERE.fullmatch(t) or _SHOW.fullmatch(t):
        return q
    if _BIG.fullmatch(t):
        return replace(q, biggest=True)
    if re.fullmatch(rf"how much (?:did i spend|have i spent)(?: on (?:{_SORT}))? in {_UNIT}", t):
        return no_rate
    if m := _SPENT.fullmatch(t):
        if m["shop"] and re.search(r"\b(?:card|account|iban|password)\b|\d(?:[ -]?\d){3}", m["shop"]):
            return "I can check a shop by name only."
        return replace(q, category=m["sort"] or "", shop=m["shop"] or "")
    if last and t in ("and", "what about", "how about", "") and when:
        return replace(last, month=month, compare=False, sheet=False, aloud=False)
    if last and (m := re.fullmatch(rf"(?:and|how about|what about)(?: on)? ({_SORT})", t)):
        return Query(month if when else last.month, category=m[1])
    return None
