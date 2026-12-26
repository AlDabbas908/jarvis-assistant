"""Asking for Jarvis, Friday, Ultron or Edith in Arabic: "رجعلي جارفيس", "صحي ألترون", "يا فرايدي، شو الساعة؟".

Like the rest of what arabic.py knows without a model, it comes out as the English that means the same, which cast.py takes
from there. The day is الجمعة, so فرايدي is always her. Written in English in the middle of Arabic it may be the day.
"""
from __future__ import annotations

import re

_ULTRON = r"(?:ا?و?لت[يا]?ر[او]{1,2}ن|او?لتران|ultron)"
_FRIDAY = r"(?:ف[ري]{1,2}ا?ي ?دا?ي|فرايديه?|friday)"
_JARVIS = r"(?:[جغ]ار?في?[سز]|جاري?في?[سز]|جرفي?س|جارفز|jarvis)"
_EDITH = r"(?:ايدي?ث|اديث|ايديت|edith)"
_WHO = {"ultron": _ULTRON, "friday": _FRIDAY, "jarvis": _JARVIS, "edith": _EDITH}
_CALLED = {"ultron": "switch to Ultron", "friday": "Hey Friday", "jarvis": "switch back to Jarvis", "edith": "Hey Edith"}
_GONE = {"ultron": "get rid of Ultron", "friday": "dismiss Friday", "jarvis": None, "edith": "get rid of Edith"}
_FIND = {who: re.compile(rf"(?<!\w)(و?)((?:لل|ال|[لعب])?)(?:{name})(?!\w)") for who, name in _WHO.items()}

_CHAT = (r"(?:يلا|طيب|اوكي|ok|okay|خلص|خلاص|بس|اه|ايوه|ايوا|تمام|ماشي|لو سمحت|من فضلك|بليز|please|بالله(?: عليك)?|معلش|ممكن|بتقدر|بقدر|فيك|فيني|هلا|هلق|هلقيت|هسا|الان|يا (?:زلمه|رجل|حبيبي|معلم|سيدي|اخي)|زلمه|حبيبي|اسمع|اسمعني|والله|"
         r"هاي|هي|هيي|مرحبا|hey|hi|yo|bro|لا|اذا بتريد|يا|شوي|عنجد|كمان مره|مره (?:تانيه|ثانيه)|من جديد|مكانك|بدالك|الله يخليك|عاد|يعني|فورا|بسرعه|و)")
_FRONT, _BACK = re.compile(rf"^{_CHAT} (?=\S)"), re.compile(rf"(?<=\S) {_CHAT}$")
_LINK = r"(?:(?:الصوت|صوتك|حالك|نفسك|الشخصيه|شخصيتك|المساعد|الحكي|علي|الي|ل|ع|عند|لعند|مع|زي|مثل|متل|مود|لمود|وضع|لوضع|الوضع|المود|لصوت|بصوت|صوت|شخصيه|لشخصيه|mode|هو|كانك|لعندي|لي|الي) )*"
_SO = r"(?: (?:مود|mode|يحكي|تحكي|يجي|تيجي|يرد|ترد|يستلم|تستلم|يطلع|تطلع|يرجع|ترجع|يشتغل|تشتغل|يساعدني|تساعدني|يمسك|تمسك|لهون|هون|معي|علي الخط|عالخط|بدل \w+|محل \w+|مكان \w+))*"
_VERB = (r"(?:حول|حولي|حولني|حوللي|غير|غيرلي|بدل|بدلي|بدللي|اقلب|روح|انتقل|رجعني|ارجع|نرجع|خلينا نرجع|وصلني|سلم|سلمها|سلمه|حط|حطلي|حطيلي|شغل|شغللي|شغلي|فعل|فعللي|صحي|صحيلي|صحيه|فيق|فيقلي|جيب|جيبلي|هات|هاتلي|رجع|رجعلي|نادي|ناديلي|"
         r"نادي لي|انده|اندهلي|طلع|طلعلي|خلي|اعطيني|عطيني|اعطي|عطي|ابعتلي|ابعثلي|استدعي|اطلق|فك|كون|كن|صير|تحول|اتحول|احكي|احكيلي|رد علي|افتح|افتحلي|دخل|فوت|ادخل)")
_WANT = r"(?:بدي|بدنا|اريد|عايز|ابي|ابغي|محتاج|محتاجك|اشتقت|اشتقنا|حابب|حاب|خليني|خلينا|وين|فين|وينك|وينه|وينها)(?: (?:احكي|نحكي|اتكلم|اسمع|ارجع|نرجع|اشوف|اكلم|استخدم|اياه))?"
_COME = (r"(?:تعال|تعالي|اطلع|اطلعي|طلع|اصحي|اصحا|صحي|فيق|فيقي|قوم|قومي|ارجع|ارجعي|وينك|وين انت|وين انتي|استلم|استلمي|دورك|اجا دورك|انت هون|انتي هون|هون|رد|ردي|رد علي|ردي علي|احكي|امسك|امسكي|فوت|فوتي|ادخل|ادخلي|ساعدني|بحاجتك|بدي اياك|بدي ياك|اشتقتلك)")
_IN = [re.compile(p) for p in (rf"{_VERB} {_LINK}tt{_SO}", rf"{_WANT} {_LINK}tt{_SO}", rf"tt {_COME}(?: (?:انت|انتي|هون|لهون|بره|من جديد))?", rf"{_COME} (?:يا )?tt", r"(?:مود|وضع|صوت|mode) tt", r"tt (?:مود|mode)", r"tt (?:بدل|محل|مكان) \w+", rf"دور tt")]
_CALL_ONLY = re.compile(r"tt")
_AWAY = [re.compile(p) for p in (
    r"(?:اطفي|طفي|طفيلي|سكر|وقف|شيل|شيللي|اطرد|خلصني من|خلصنا من|بطل|ما بدي|مش بدي|ما عاد بدي|زهقت من|زهقت|زهقنا من|خلصت من|خلصنا من|مليت من|مليت|اقلع|طير|الغي|اقفل|يكفي|بيكفي|كفايه|قيم) (?:(?:مود|وضع|من|هاد|هذا|هاي|احكي مع|كون) )*tt(?: (?:مود|mode|من هون|بره|خلص))?",
    r"tt (?:روح|روحي|اطلع بره|اطلعي بره|اطلع برا|اطلعي برا|انقلع|انقلعي|امشي|اختفي|طفي|سكر|انصرف|انصرفي|حل عني|حلي عني|خلصت شغلك|ارتاح|ارتاحي|نام|نامي|روح من هون|روح نام)",
    r"(?:روح|روحي|انقلع|انقلعي|اطلع بره|امشي|اختفي|انصرف|حل عني|باي) (?:يا )?tt")]
_NORMAL = re.compile(r"(?:ارجع|رجع|رجعلي|رجعوا|روح|خليك) (?:(?:ل|لل|ال|علي|الي) ?)?(?:(?:زي|متل|مثل) (?:ما كنت|قبل|الاول|العاده|اول)|طبيعي|لطبيعتك|طبيعتك|للوضع الطبيعي|الوضع الطبيعي|القديم|للقديم|(?:ال|لل)?صوت(?:ك)? (?:القديم|الاول|العادي|الاصلي|الطبيعي))")
_REST = re.compile(r"^(?:(?:يا|هاي|هي|هيي|مرحبا|hey|hi|yo|ok|اوكي|طيب|يلا)\s+)*{name}\s*[،,.!؟?:]*\s+(?P<rest>\S.*)$".replace("{name}", rf"(?:(?P<ultron>{_ULTRON})|(?P<friday>{_FRIDAY})|(?P<edith>{_EDITH}))"), re.S | re.I)
_NOT_THE_DAY = re.compile(r"(?:حول|حولي|حولني|صحي|صحيلي|فيق|نادي|ناديلي|احكي|بدي (?:احكي|اتكلم)|خليني (?:احكي|اتكلم)|سلم|استدعي|تعالي|بدل)\b")


def _bare(t: str) -> list[str]:
    out, last = [t], None
    while t != last:
        last = t
        t = _FRONT.sub("", _BACK.sub("", t))
        out.append(t)
    return out


def quick(t: str, called: bool = False) -> str | None:
    """`t`: what was said, spelt one way (arabic.same). called: with something before it that calls, such as يا."""
    if _NORMAL.fullmatch(_bare(t)[-1]):
        return "go back to normal"
    for who, name in _FIND.items():
        if not name.search(t):
            continue
        s = " ".join(name.sub(lambda m: f"{m[1]} {'ل ' if m[2] in ('ل', 'لل') else ''}tt", t).split())
        for other, its in _FIND.items():
            if other != who:
                s = its.sub("oo", s)
        if s.count("tt") != 1:
            continue
        maybe_day = who == "friday" and re.search(r"(?<!\w)friday", t)
        for b in _bare(s):
            for c in (b, re.sub(r"^oo (?=.*tt)|(?<=tt) oo$", "", b)):
                if who != "jarvis" and _CALL_ONLY.fullmatch(c) and (not maybe_day or re.match(r"(?:يا|hey|hi|yo|هاي) ", t)) or any(p.fullmatch(c) for p in _IN) and not (maybe_day and not _NOT_THE_DAY.match(c)):
                    return _CALLED[who]
                if _GONE[who] and any(p.fullmatch(c) for p in _AWAY) and not maybe_day:
                    return _GONE[who]
    return None


def with_a_job(t: str) -> tuple[str, int] | None:
    """ "يا فرايدي، شو الساعة": who is called, and how many words of it that takes."""
    m = _REST.match(t)
    if not m or m["friday"] and m["friday"].lower() == "friday" and not re.match(r"(?:يا|hey|hi|yo|هاي) ", t, re.I):
        return None
    return ("Ultron" if m["ultron"] else "Edith" if m["edith"] else "Friday"), len(t[:m.start("rest")].split())


def named(t: str) -> bool:
    return bool(re.search(rf"(?<!\w)(?:{_ULTRON}|{_FRIDAY}|{_EDITH})(?!\w)", t))
