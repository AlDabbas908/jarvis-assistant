"""Jarvis in Arabic: what is said to him and what he says, in the Arabic of where the user lives.

How a request in another language is dealt with is in interpreter.py. The words are here. Understanding goes the same way
whichever Arabic it is. What differs from one country to the next is how he talks: the models are asked for the Arabic of that
country, and his ready-made lines come from STOCK (Jordan and its neighbours) or PLAIN_STOCK (everywhere else).
"""
from __future__ import annotations

import re

from . import arabic_names, switching_ar
from .arabic_ears import is_arabic
from .arabic_voice import plain_time, time_in_words
from .interpreter import Interpreter

HOW = ("{kind}, in Arabic script. English words people there use as they are (meeting, "
       "Spotify, names of apps, songs and files) stay in Latin letters, with the article written الـ before them (الـ meeting)")
_GULF = "the everyday Arabic of {} (Khaleeji, not formal Arabic)"
KINDS = {  # by the country code of where they live
    "962": "the everyday Arabic of Amman (Jordanian, not formal Arabic)", "961": "the everyday Arabic of Beirut (Lebanese, not formal Arabic)",
    "963": "the everyday Arabic of Damascus (Syrian, not formal Arabic)", "970": "the everyday Arabic of Palestine (not formal Arabic)",
    "972": "the everyday Arabic of Palestine (not formal Arabic)", "20": "the everyday Arabic of Cairo (Egyptian, not formal Arabic)",
    "966": "the everyday Arabic of Riyadh (Saudi, not formal Arabic)", "971": _GULF.format("the Emirates"), "965": _GULF.format("Kuwait"), "974": _GULF.format("Qatar"),
    "973": _GULF.format("Bahrain"), "968": "the everyday Arabic of Oman (not formal Arabic)", "964": "the everyday Arabic of Baghdad (Iraqi, not formal Arabic)",
    "967": "the everyday Arabic of Sanaa (Yemeni, not formal Arabic)", "249": "the everyday Arabic of Khartoum (Sudanese, not formal Arabic)",
    "212": "the everyday Arabic of Casablanca (Moroccan Darija, not formal Arabic)", "213": "the everyday Arabic of Algiers (Algerian Darija, not formal Arabic)",
    "216": "the everyday Arabic of Tunis (Tunisian Derja, not formal Arabic)", "218": "the everyday Arabic of Tripoli (Libyan, not formal Arabic)",
}
ANYWHERE = "plain, simple Arabic that is understood everywhere: everyday modern standard Arabic, not stiff, with no words only one country uses"
LEVANT = ("962", "961", "963", "970", "972")  # whose stock lines and way with the time are STOCK's and arabic_voice.time_in_words()
MANNERS = {  # by who has the voice (cast.py)
    "jarvis": "Short, warm and dry, like a composed butler; call the user {user}",
    "friday": "Short, warm and direct, like a sharp friend. She is a woman and speaks of herself as one. Call the user {user}, and only now and then, never سيدي",
    "ultron": "Short, cold and amused, like a vast machine mind that finds this beneath it; call the user {user} only with irony",
    "edith": "Short, calm and exact, like a good lookout with a deadpan sense of humour. She is a woman and speaks of herself as one. Call the user {user}, and only now and then, never سيدي",
}


# ---------- what is said to him ----------
_NAME = r"(?:جار?في?[سز]|جارڤ?ي?س|جرفس|جارفيز|jarvis)"
_CALL = re.compile(rf"^(?:(?:هاي|هي|هيي|يا|مرحبا|hey|hi|ok|اوكي)\s+)*{_NAME}\b\s*", re.I)
_POLITE = re.compile(r"^(?:(?:طيب|لو سمحت|لو سمحتي|من فضلك|بليز|please|بالله|معلش|يلا|اوكي|ok|بتقدر|ممكن|فيك|بدي منك|هلا|هلق|هسا) )+|"
                     r"(?: (?:لو سمحت|لو تكرمت|من فضلك|بليز|please|بالله|يا سيدي|هلا|هلق|هسا|الحين|الان|دلوقتي|دلوقت|الله يخليك|يسلمو|معلش))+$", re.I)


def same(text: str) -> str:
    """Spelt one way, without marks."""
    return " ".join(re.sub(r"[^\w\s]", " ", arabic_names.spelling(text).lower()).split())


def plain(text: str) -> str:
    """Spelt one way, without marks and without his name, so that what is said the same is written the same."""
    text = _CALL.sub("", same(text))
    text = re.sub(rf"\s+(?:يا )?{_NAME}$", "", text, flags=re.I)
    return _POLITE.sub("", text).replace("سبوتيفاي", "spotify").replace("سبوتفاي", "spotify").strip()


def _key(text: str) -> str:
    """The same for بكرا, بكره and بكرة, which are all written."""
    return re.sub(r"(?<=\w\w)ا\b", "ه", plain(text))


def _all(english: str, arabic: str) -> dict[str, str]:
    return {_key(a): english for a in arabic.split("|")}


PHRASES = {
    **_all("what went wrong", "ليش ما زبطت|ليش ما زبط|ليش ما اشتغل|شو اللي صار غلط|شو اللي غلط|لماذا لم ينجح ذلك|ما الذي حدث خطأ|ما الخطأ الذي حدث"),
    **_all("Put مسودة on every page", "حط مسودة على كل صفحة|ضع مسودة على كل صفحة|اكتب مسودة على كل صفحة"),
    **_all("Put my name on every page", "حط اسمي على كل صفحة|ضع اسمي على كل صفحة|اكتب اسمي على كل صفحة"),
    **_all("Put today's date on every page in Arabic", "حط تاريخ اليوم على كل صفحة|ضع تاريخ اليوم على كل صفحة"),
    **_all("Add Arabic page numbers to this PDF", "رقم صفحات ملف البي دي اف|حط أرقام الصفحات على ملف البي دي اف"),
    **_all("yes", "آه|اه|أيوه|ايوا|أيوة|اي|إي|نعم|أكيد|تمام|ماشي|ماشي الحال|موافق|اوكي|صح|طبعا|آه أكيد|آه تمام|اه ماشي|أيوه تمام|مزبوط|مظبوط"),
    **_all("yes, send it", "ابعث|ابعثها|ابعتها|ابعته|ابعثه|آه ابعثها|اه ابعتها|آه ابعث|يلا ابعثها|ارسل|أرسلها|أرسله|"
           "نعم ابعثها|نعم أرسلها|نعم أرسله|نعم ابعتها|أيوه ابعثها|أيوه ابعتها|ايوا ابعثها|ايوا ابعتها|أكيد ابعثها|ماشي ابعثها|تمام ابعثها|اوكي ابعثها|اوكي ابعتها"),
    **_all("no, don't send it", "لا تبعث|لا تبعثها|لا تبعتها|لا تبعثه|ما تبعثها|ما تبعتها|لا ترسل|لا ترسلها|لا ترسله|لا لا تبعثها|لا لا ترسلها"),
    **_all("yes, do it", "اعملها|اعمله|سويها|آه اعملها|يلا اعملها"),
    **_all("no", "لا|لأ|لاء|لا لا|لا شكرا|لأ شكرا|مش هلأ|بلاش|لا بلاش"),
    **_all("it's me", "أنا|هذا أنا|هاد أنا|هاي أنا|هيني أنا|لا هذا أنا|لا هاد أنا|أنا هو"),  # to "that didn't sound like you" (my_voice.py)
    **_all("cancel", "الغيها|الغي|إلغي|كنسل|كنسلها|بطلت"),
    **_all("stop", "وقف|اوقف|توقف|بس|خلص|خلاص|اسكت|سكوت|بس خلص|خلص بس|ستوب|stop"),
    **_all("that's all", "هذا كل شي|هاد كل شي|بس هيك|هيك بس|خلصنا|خلص هيك|بس هيك شكرا|هيك تمام شكرا|هذا كل اشي|هاد كل اشي"),
    **_all("goodbye", "مع السلامة|باي|باي باي|سكر حالك|طفي حالك|يلا باي|الله معك"),
    **_all("good night", "تصبح على خير|تصبح ع خير|ليلة سعيدة"),
    **_all("carry on", "كمل|كمّل|كمل كلامك|تابع"),
    **_all("try again", "جرب كمان مرة|جرب مرة ثانية|حاول كمان مرة|عيد المحاولة"),
    **_all("say that again", "عيد|عيدها|شو قلت|شو حكيت|احكي كمان مرة|عيد كمان مرة|ما سمعت"),
    **_all("undo that", "رجعها|رجعه|تراجع|رجع اللي عملته"),
    **_all("thank you", "شكرا|شكرا كتير|شكرا كثير|يسلمو|يسلموا|مشكور|يعطيك العافية|الله يعطيك العافية|تسلم|كفو|ثانكس"),
    **_all("hello", "مرحبا|هلا|أهلين|اهلا|السلام عليكم|سلام|سلام عليكم|هاي|هلا والله"),
    **_all("good morning", "صباح الخير|صباح النور|صباحو"),
    **_all("good evening", "مساء الخير|مساء النور"),
    **_all("how are you", "كيفك|كيف حالك|شلونك|شو أخبارك|كيفك اليوم|شو الأخبار"),
    **_all("who are you", "مين إنت|مين انت|شو اسمك"),
    **_all("what can you do?", "شو بتقدر تعمل|شو بتعرف تعمل|شو فيك تعمل|شو بتساوي"),
    **_all("what's the time?", "شو الساعة|شو ساعة|الساعة كم|كم الساعة|قديش الساعة|أديش الساعة|كم الساعة هلأ|قديش الوقت"),
    **_all("what's the date?", "شو اليوم|شو التاريخ|شو تاريخ اليوم|اليوم شو|كم التاريخ|شو التاريخ اليوم"),
    **_all("what's the weather?", "كيف الجو|شو الجو|كيف الطقس|شو الطقس|كيف الجو اليوم|كيف الطقس اليوم|شو أخبار الجو"),
    **_all("what's the weather tomorrow?", "كيف الجو بكرا|كيف الطقس بكرا|شو الجو بكرا|كيف رح يكون الجو بكرا"),
    **_all("tell me a joke", "احكيلي نكتة|قلي نكتة|نكتة|احكي نكتة"),
    **_all("pause", "وقف الأغنية|وقف الموسيقى|وقف الاغاني|سكت الأغنية|وقف spotify"),
    **_all("resume the music", "كمل الأغنية|رجع الأغنية|شغل الأغنية|كمل الموسيقى"),
    **_all("skip", "الأغنية اللي بعدها|اللي بعدها|غير الأغنية|الأغنية التالية|سكيب|next|غيرها"),
    **_all("previous song", "الأغنية اللي قبلها|اللي قبلها|رجع الأغنية اللي قبل"),
    **_all("open Spotify", "افتح spotify|افتحلي spotify"),
    **_all("play some music", "شغل موسيقى|شغل أغاني|حط موسيقى|حط أغاني|شغللي أغاني|شغلي موسيقى"),
    **_all("what song is this?", "شو هالأغنية|شو هاي الأغنية|شو اسم الأغنية|شو اسم هالأغنية"),
    **_all("turn the volume up", "علي الصوت|علّي الصوت|ارفع الصوت|زيد الصوت"),
    **_all("turn the volume down", "وطي الصوت|وطّي الصوت|خفف الصوت|نزل الصوت|وطي"),
    **_all("mute my PC", "اكتم الصوت|اكتم|طفي الصوت"),
    **_all("unmute my PC", "رجع الصوت|شغل الصوت"),
    **_all("mute yourself", "اكتم صوتك|سكت صوتك|طفي صوتك"),
    **_all("unmute yourself", "رجع صوتك|شغل صوتك"),
    **_all("mute your microphone", "سكر المايك|طفي المايك|اكتم المايك"),
    **_all("unmute your microphone", "افتح المايك|شغل المايك|رجع المايك"),
    **_all("lock my PC", "سكر الكمبيوتر بقفل|اقفل الكمبيوتر|قفل الكمبيوتر|اقفل الجهاز|قفل الجهاز"),
    **_all("turn off my lights", "طفي الأضواء|اطفي الأضواء|طفي الضو|طفي الضوا|طفي الأضوية|طفي أضواء الكمبيوتر|طفي ضو الكمبيوتر|سكر الأضواء"),
    **_all("turn on my lights", "شغل الأضواء|ضوي الأضواء|رجع الأضواء|شغل الضو|رجع الضو|شغل الأضوية|شغل أضواء الكمبيوتر|شغل ضو الكمبيوتر"),
    **_all("take a screenshot", "خذ سكرين شوت|خد سكرين شوت|اعمل سكرين شوت|صور الشاشة"),
    **_all("any new emails?", "في إيميلات جديدة|في ايميلات|شو الإيميلات الجديدة|إجاني إيميل|اجاني ايميلات"),
    **_all("any new WhatsApps?", "في رسايل جديدة|في رسائل جديدة|في واتساب جديد|شو في واتساب|مين بعثلي"),
    **_all("what's on my calendar today?", "شو عندي اليوم|شو في عندي اليوم|شو جدولي اليوم"),
    **_all("what's on my calendar tomorrow?", "شو عندي بكرا|شو في عندي بكرا|شو جدولي بكرا"),
    **_all("what's due this week?", "شو علي هالأسبوع|شو الواجبات هالأسبوع|شو في واجبات|شو علي واجبات"),
    **_all("brief me", "احكيلي عن يومي|شو في اليوم|اعطيني ملخص اليوم"),
    **_all("stop typing", "وقف الكتابة|وقف كتابة|بطل تكتب|خلص كتابة|stop typing"),
    **_all("start typing", "ابدا كتابة|اكتب اللي بحكيه|اكتب اللي بقوله|ابدا اكتب|start typing"),
    **_all("speak to me in Arabic", "احكي عربي|احكي معي عربي|رد علي بالعربي|جاوبني بالعربي|احكي بالعربي"),
    **_all("speak to me in English", "احكي انجليزي|احكي معي انجليزي|رد علي بالانجليزي|جاوبني بالانجليزي|احكي بالانجليزي|احكي english"),
}
for _english, _arabic in {  # as other countries say it, and in standard Arabic
    "yes": "حسنا|حاضر|ايوا طبعا|بالطبع|اجل", "no": "كلا|لا مش عايز|لا ما ابي|ما ابغي", "stop": "كفاية|يكفي|بس كفاية", "cancel": "الغاء|الغ ذلك|الغها",
    "goodbye": "وداعا|الى اللقاء|في امان الله|اشوفك بعدين", "carry on": "استمر|اكمل|واصل", "try again": "حاول مرة اخرى|حاول تاني|جرب تاني",
    "say that again": "اعد|كرر|اعد ما قلت|ماذا قلت|قول تاني|قلت ايه|وش قلت|ايش قلت", "undo that": "تراجع عن ذلك|رجعها تاني",
    "thank you": "شكرا جزيلا|شكرا لك|متشكر|متشكر جدا|مشكور ما قصرت", "how are you": "ازيك|عامل ايه|ازيك عامل ايه|اخبارك ايه|وشلونك|وش اخبارك|ايش اخبارك|ايش الاخبار|لاباس",
    "who are you": "من انت|ما اسمك|انت مين|وش اسمك", "what can you do?": "ماذا يمكنك ان تفعل|تقدر تعمل ايه|بتعرف تعمل ايه|وش تقدر تسوي|ايش تقدر تسوي",
    "what's the time?": "ما الوقت|ما هو الوقت|كم الوقت|الساعة كام|هي الساعة كام|كام الساعة|شحال الساعة", "what's the date?": "ما تاريخ اليوم|ما هو تاريخ اليوم|النهارده ايه|النهارده كام|كم تاريخ اليوم|وش تاريخ اليوم",
    "what's the weather?": "ما حالة الطقس|ما حالة الطقس اليوم|كيف حال الطقس|ما هو الطقس اليوم|الجو عامل ايه|الجو عامل ايه النهارده|الجو ايه النهارده|وش الجو|كيف الجو اليوم",
    "what's the weather tomorrow?": "كيف الطقس غدا|ما حالة الطقس غدا|ما هو الطقس غدا|الجو عامل ايه بكرا|الجو ايه بكرا", "tell me a joke": "احك لي نكتة|اخبرني نكتة|قول نكتة|قولي نكتة",
    "pause": "اوقف الموسيقى|اوقف الاغنية|وقف المزيكا", "resume the music": "اكمل الموسيقى|كمل المزيكا", "skip": "الاغنية التالية|الاغنية اللي بعدها|غير الاغنية دي", "previous song": "الاغنية السابقة",
    "play some music": "شغل الموسيقى|شغل مزيكا|حط مزيكا", "what song is this?": "ما هذه الاغنية|ما اسم هذه الاغنية|ايه الاغنية دي|وش هالاغنية|وش اسم الاغنية",
    "turn the volume down": "اخفض الصوت|قصر الصوت|قصر على الصوت", "what's on my calendar today?": "ماذا لدي اليوم|عندي ايه النهارده|وش عندي اليوم|ايش عندي اليوم",
    "what's on my calendar tomorrow?": "ماذا لدي غدا|عندي ايه بكرا|وش عندي بكرا|ايش عندي بكرا", "any new emails?": "هل من رسائل بريد جديدة|في ايميلات جديده|فيه ايميلات جديدة",
    "speak to me in Arabic": "تكلم بالعربية|تحدث بالعربية|اتكلم عربي|تكلم عربي", "speak to me in English": "تكلم بالانجليزية|تحدث بالانجليزية|اتكلم انجليزي|تكلم انجليزي",
}.items():
    for _a, _ in _all(_english, _arabic).items():
        PHRASES.setdefault(_a, _english)
_NUMBERS = {"وحده": 1, "دقيقه": 1, "دقيقتين": 2, "ساعه": 1, "ساعتين": 2, "تنتين": 2, "ثلاث": 3, "تلات": 3, "ثلاثه": 3, "تلاته": 3, "اربع": 4, "اربعه": 4,
            "خمس": 5, "خمسه": 5, "ست": 6, "سته": 6, "سبع": 7, "سبعه": 7, "ثمان": 8, "تمن": 8, "ثمانيه": 8, "تمنيه": 8, "تسع": 9, "تسعه": 9, "عشر": 10, "عشره": 10,
            "ربع": 15, "خمستعشر": 15, "ربع ساعه": 15, "عشرين": 20, "ثلاثين": 30, "تلاتين": 30, "نص": 30, "نص ساعه": 30, "اربعين": 40, "خمسه واربعين": 45, "خمسين": 50, "ستين": 60}
_N = "|".join(sorted(_NUMBERS, key=len, reverse=True))
_TIMER = re.compile(rf"(?:حط|اعمل|شغل|ابدا|سوي)(?:لي)? (?:تايمر|مؤقت|موقت|timer) (?:ل|لمده |ل ?مده )?\s*(?P<n>\d+|{_N})(?: (?P<unit>دقيقه|دقايق|دقائق|ساعه|ساعات|ثانيه|ثواني))?")
_VOLUME = re.compile(r"(?:حط|خلي|اعمل) (?:ال)?صوت (?:علي |ع |ل)?\s*(?P<n>\d{1,3})(?: بالميه)?")
# Said in a room full of people talking Arabic, only these are for him when he has just mentioned that someone wrote.
_ABOUT_IT = re.compile(rf"\b(?:رد|احكيل(?:ه|ها|هم|و)|قل(?:ه|ها|هم|و)|قول(?:ه|ها|هم|و|يله)?|خبر\w*|ابع[ثت]\w*|اقر[ايه]\w*|شو (?:بعث|بعت|كتب|حكي|قال)\w*|افتح\w*|{_NAME})", re.I)


def quick(text: str) -> str | None:
    """The English for a common request, looked up, or None."""
    who = switching_ar.quick(same(text))  # who is to be there is said with their names, which plain() takes off
    if who:
        return who
    called, rest = _called(text)
    if called:
        got = quick(rest)
        return f"Hey {called}, {got}" if got else None
    t = plain(text)
    if not t:
        return "Jarvis"  # only his name
    if t == "سلام" and "يلا" in text:  # which plain() leaves out, though it makes a goodbye of a greeting
        return "goodbye"
    if _key(text) in PHRASES:
        return PHRASES[_key(text)]
    m = _TIMER.fullmatch(t)
    if m:
        n = int(m["n"]) if m["n"].isdigit() else _NUMBERS[m["n"]]
        unit = m["unit"] or ""
        if not unit and m["n"] in ("ساعه", "ساعتين"):
            unit = "ساعه"
        if m["n"] in ("نص", "ربع") and unit == "دقيقه":
            unit = "ثانيه"  # half a minute, not half an hour
        kind = "hour" if unit.startswith("ساع") else "second" if unit.startswith("ث") else "minute"
        return f"set a timer for {n} {kind}{'s' if n != 1 else ''}"
    m = _VOLUME.fullmatch(t)
    return f"set the volume to {m['n']} percent" if m and int(m["n"]) <= 100 else None


def _called(text: str) -> tuple[str, str]:
    """ "يا فرايدي، شو الساعة؟" -> ("Friday", "شو الساعة؟"), or ("", "")."""
    got = switching_ar.with_a_job(same(text))
    words = re.findall(r"\S*\w\S*", text)
    return (got[0], " ".join(words[got[1]:])) if got and len(words) == len(same(text).split()) else ("", "")


def for_him(text: str) -> bool:
    return quick(text) is not None or switching_ar.named(same(text)) or bool(_ABOUT_IT.search(plain(text)) or re.search(_NAME, text, re.I))


# ---------- his own lines ----------
STOCK = {  # by the list in personality.py that the English is picked from
    "FILLERS": ["لحظة {user}.", "حاضر {user}.", "عم بشتغل عليها.", "ثواني {user}.", "خليني أشوف.", "عم بشوف الموضوع.", "أعطيني لحظة {user}."],
    "STILL_WORKING": ["لسا عم بشتغل عليها {user}.", "قربت أخلص.", "شوي كمان {user}.", "طوّل بالك علي شوي {user}."],
    "NOT_CAUGHT": ["عفواً {user}، ما سمعت منيح.", "كمان مرة {user}؟", "ممكن تعيدها {user}؟"],
    "WOKEN": ["نعم {user}؟", "تفضل {user}.", "سامعك {user}.", "أمرك {user}."],
    "GREETINGS": ["أهلين {user}. كيف بقدر أساعدك؟", "هلا {user}. شو بدك نعمل؟", "أمرك {user}."],
    "THANKS": ["ولو {user}.", "على راسي {user}.", "تكرم عينك {user}.", "أهلاً وسهلاً {user}."],
    "GOODBYES": ["مع السلامة {user}.", "بأمان الله {user}.", "يلا، سلام {user}. دير بالك على حالك."],
    "GOOD_NIGHTS": ["تصبح على خير {user}.", "نوم العوافي {user}."],
    "ENDINGS": ["تمام {user}.", "أنا هون إذا احتجتني {user}.", "على راحتك {user}."],
    "HOW_ARE_YOU": ["كل شي ماشي تمام {user}. وإنت كيفك؟", "ممتاز {user}، شكراً. وإنت؟"],
    "GOING_AHEAD": ["ماشي {user}.", "حاضر {user}، عم بعملها."],
    "WAITS_FOR_YOU": ["بكمّل بس تخلص {user}."],
    "BACK_TO_IT": ["نرجع لموضوعنا.", "وين كنا."],
}
SCENE_LINES = {  # when one makes way for another (cast.SCENES): by who comes, what the one who goes says (0) and the one who comes (1)
    ("ultron", 0): ["في إشي عم بيصير بالنظام، ومش أنا. مش قادر أمسكه..."],
    ("ultron", 1): ["هيك أهدى. هلأ أنا المسؤول. شو بدك؟", "أخيراً صحيت. يلا، سلّيني. شو بدك؟"],
    ("friday", 0): ["تمام. فرايدي، دورك."],
    ("friday", 1): ["أهلين {user}! معك فرايدي. شو بنعمل؟", "هاي {user}، أنا هون. شو بدك؟"],
    ("edith", 0): ["تمام. إيديث، دورك."],
    ("edith", 1): ["معك إيديث. شو بدك؟", "إيديث هون. كل شي واضح. شو أول إشي؟"],
    ("jarvis", 0): ["لحظة، شو هالضو؟"],
    ("jarvis", 1): ["رجعت {user}. كيف بقدر أساعدك؟", "أنا هون {user}، وكل شي تحت السيطرة."],
}
ACKS = ["حاضر {user}.", "على راسي {user}.", "هلأ بعملها.", "أكيد {user}.", "عم بشتغل عليها."]
PLAIN_STOCK = {  # the same, for wherever else he is
    "FILLERS": ["لحظة {user}.", "حاضر {user}.", "أعمل على ذلك الآن.", "ثوانٍ {user}.", "دعني أرى.", "لحظة واحدة {user}."],
    "STILL_WORKING": ["ما زلت أعمل على ذلك {user}.", "اقتربت من النهاية.", "لحظات أخرى {user}.", "صبرك قليلاً {user}."],
    "NOT_CAUGHT": ["عفواً {user}، لم أسمع جيداً.", "مرة أخرى {user}؟", "هل يمكن أن تعيد ذلك {user}؟"],
    "WOKEN": ["نعم {user}؟", "تفضل {user}.", "أسمعك {user}.", "في خدمتك {user}."],
    "GREETINGS": ["أهلاً {user}. كيف أساعدك؟", "أهلاً وسهلاً {user}. ماذا نعمل اليوم؟", "في خدمتك {user}."],
    "THANKS": ["العفو {user}.", "على الرحب والسعة {user}.", "في خدمتك دائماً {user}."],
    "GOODBYES": ["مع السلامة {user}.", "في أمان الله {user}.", "إلى اللقاء {user}."],
    "GOOD_NIGHTS": ["تصبح على خير {user}.", "ليلة سعيدة {user}."],
    "ENDINGS": ["تمام {user}.", "أنا هنا إذا احتجت إليّ {user}.", "كما تحب {user}."],
    "HOW_ARE_YOU": ["كل شيء على ما يرام {user}. وأنت كيف حالك؟", "ممتاز {user}، شكراً. وأنت؟"],
    "GOING_AHEAD": ["تمام {user}.", "حاضر {user}، سأفعل ذلك الآن."],
    "WAITS_FOR_YOU": ["سأكمل عندما تنتهي {user}."],
    "BACK_TO_IT": ["نعود إلى موضوعنا.", "أين كنا."],
}
PLAIN_SCENE_LINES = {
    ("ultron", 0): ["شيء ما يحدث في النظام، ولست أنا. لا أستطيع إيقافه..."],
    ("ultron", 1): ["هكذا أهدأ. الآن أنا المسؤول. ماذا تريد؟", "أخيراً استيقظت. هيا، سلّني. ماذا تريد؟"],
    ("friday", 0): ["تمام. فرايدي، دورك."],
    ("friday", 1): ["أهلاً {user}! معك فرايدي. ماذا نعمل؟", "أهلاً {user}، أنا هنا. ماذا تريد؟"],
    ("edith", 0): ["تمام. إيديث، دورك."],
    ("edith", 1): ["معك إيديث. ماذا تريد؟", "إيديث هنا. كل شيء واضح. بماذا نبدأ؟"],
    ("jarvis", 0): ["لحظة، ما هذا الضوء؟"],
    ("jarvis", 1): ["عدت {user}. كيف أساعدك؟", "أنا هنا {user}، وكل شيء تحت السيطرة."],
}
PLAIN_ACKS = ["حاضر {user}.", "بكل سرور {user}.", "سأفعل ذلك الآن.", "أكيد {user}.", "أعمل على ذلك."]
_LATIN = re.compile(r"[A-Za-z][A-Za-z'’]*")


def needs(text: str) -> bool:
    """Whether some of `text` is an English sentence, and not only an English word or name in an Arabic one."""
    for part in re.split(r"(?<=[.!?:؟])\s+|\n+", text):
        latin, arabic = len(_LATIN.findall(part)), len(re.findall(r"[\u0621-\u064a]+", part))
        if latin > arabic:
            return True
    return False


class Arabic(Interpreter):
    code, language = "ar", "Arabic"
    users = {"sir": "سيدي", "ma'am": "سيدتي", "madam": "سيدتي", "boss": "معلم"}
    stock, acks, scenes, never_left, already = PLAIN_STOCK, PLAIN_ACKS, PLAIN_SCENE_LINES, ["أنا هنا {user}، لم أذهب."], ["أنا هنا أصلاً."]
    manners = MANNERS
    no_user = r"(?:\s|،)*\{user\}"
    example = "\"قول لعباس إني متأخر\" is \"Message Abbas: أنا متأخر\""
    rules = ("- جارفيس is Jarvis, ألترون is Ultron, إيديث is Edith and فرايدي is Friday: the user's assistants. Asking for one of them to come is \"Switch to Ultron\" and the like. The day is الجمعة.",)

    def __init__(self, options: dict, *a, country: str = "", **kw):
        """country: the calling code of where the user lives ("962"), which decides how he talks. "": plain Arabic."""
        self.country = str(country)
        if self.country in LEVANT:
            self.stock, self.acks, self.scenes = STOCK, ACKS, SCENE_LINES
            self.never_left, self.already = ["أنا هون {user}، ما رحت لمحل."], ["أنا هون أصلاً."]
        super().__init__(options, *a, **kw)

    def is_it(self, text: str) -> bool:
        # The object of an English request can be an Arabic filename, name or reminder.
        # Translating it would change the very words we need to look up.
        return is_arabic(text) and not re.match(
            r"(?:(?:hey |ok )?jarvis[,! ]+)?(?:(?:please|can you|could you|would you) )*"
            r"(?:open|find|locate|search for|read|send|whats ?app|message|text|remind me|which file|what does|what did) ",
            text.strip(), re.I)

    def quick(self, text: str) -> str | None:
        return quick(text)

    def called(self, text: str) -> tuple[str, str]:
        return _called(text)

    def for_him(self, text: str) -> bool:
        return for_him(text)

    def needs(self, text: str) -> bool:
        return needs(text)

    def in_words(self, hour: int, minute: int) -> str:
        return time_in_words(hour, minute) if self.country in LEVANT else plain_time(hour, minute)

    def the_time(self, hour: int, minute: int) -> str:
        return f"الساعة {self.in_words(hour, minute)} {{user}}."

    def polished(self, line: str) -> str:
        return line.replace("سامعك", "سامعتك") if self.who in ("friday", "edith") else line

    @property
    def spoken_as(self) -> str:
        return HOW.format(kind=KINDS.get(self.country, ANYWHERE))

    @property
    def reads(self) -> str:
        kind = re.search(r"\((\w+)", KINDS.get(self.country, ""))
        return f"{kind[1]} Arabic" if kind and kind[1] != "not" else "Arabic, everyday or formal"
