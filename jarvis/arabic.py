"""Talking to Jarvis in Arabic, or in Arabic and English mixed, and being answered the same way.

Everything he can do is understood in English, so what was said in Arabic is put into English first, and then goes the way
of any other request. The common ones ("شو الساعة؟", "وقف", "آه") are looked up here; the rest takes one short call to a
model. What is to be sent, written down or searched for stays in the user's own words.

For as long as that request lasts, the models are asked to answer in Arabic, and his own ready-made lines are put into
Arabic on their way out (Speaker and Bus below). The next request in English gets English again. English never comes
near any of this: it costs one look for an Arabic letter.
"""
from __future__ import annotations

import json
import random
import re
import threading
from collections import OrderedDict

from . import personality, switching_ar
from .arabic_ears import is_arabic
from .arabic_voice import time_in_words
from .conversation import _UNKEPT, shown

MODELS = {"model": "gpt-6-luna", "effort": "low", "claude": {"model": "sonnet", "effort": "low"}, "prefer": "claude"}
_SCHEMA = {"type": "object", "properties": {"text": {"type": "string"}}, "required": ["text"], "additionalProperties": False}
HOW = ("the everyday Arabic of Amman (Jordanian, not formal Arabic), in Arabic script. English words people there use as they are (meeting, "
       "Spotify, names of apps, songs and files) stay in Latin letters, with the article written الـ before them (الـ meeting). {manner}")
MANNERS = {  # by who has the voice (cast.py)
    "jarvis": "Short, warm and dry, like a composed butler; call the user {user}",
    "friday": "Short, warm and direct, like a sharp friend. She is a woman and speaks of herself as one. Call the user {user}, and only now and then, never سيدي",
    "ultron": "Short, cold and amused, like a vast machine mind that finds this beneath it; call the user {user} only with irony",
}


class Said(str):
    """A request put into English. `original` is what was really said."""
    original = ""

    def __new__(cls, english: str, original: str):
        it = super().__new__(cls, english)
        it.original = original
        return it


def original(text) -> str:
    """What was really said, if it was in Arabic, else ""."""
    return getattr(text, "original", "")


# ---------- what is said to him ----------
_MARKS = re.compile("[\u0610-\u061a\u064b-\u065f\u0670\u0640]")
_SAME = str.maketrans({"أ": "ا", "إ": "ا", "آ": "ا", "ٱ": "ا", "ى": "ي", "ة": "ه", "ؤ": "و", "ئ": "ي", "گ": "ك", "ڤ": "ف",
                       **{chr(0x660 + i): str(i) for i in range(10)}})
_NAME = r"(?:جار?في?[سز]|جارڤ?ي?س|جرفس|جارفيز|jarvis)"
_CALL = re.compile(rf"^(?:(?:هاي|هي|هيي|يا|مرحبا|hey|hi|ok|اوكي)\s+)*{_NAME}\b\s*", re.I)
_POLITE = re.compile(r"^(?:(?:طيب|لو سمحت|لو سمحتي|من فضلك|بليز|please|بالله|معلش|يلا|اوكي|ok|بتقدر|ممكن|فيك|بدي منك|هلا|هلق|هسا) )+|"
                     r"(?: (?:لو سمحت|من فضلك|بليز|please|بالله|يا سيدي|هلا|هلق|هسا|الله يخليك|يسلمو|معلش))+$", re.I)


def same(text: str) -> str:
    """Spelt one way, without marks."""
    return " ".join(re.sub(r"[^\w\s]", " ", _MARKS.sub("", text).translate(_SAME).lower()).split())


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
    **_all("goodbye", "مع السلامة|باي|باي باي|سكر حالك|طفي حالك|سلام|يلا باي|يلا سلام|الله معك"),
    **_all("good night", "تصبح على خير|تصبح ع خير|ليلة سعيدة"),
    **_all("carry on", "كمل|كمّل|كمل كلامك|تابع"),
    **_all("try again", "جرب كمان مرة|جرب مرة ثانية|حاول كمان مرة|عيد المحاولة"),
    **_all("say that again", "عيد|عيدها|شو قلت|شو حكيت|احكي كمان مرة|عيد كمان مرة|ما سمعت"),
    **_all("undo that", "رجعها|رجعه|تراجع|رجع اللي عملته"),
    **_all("thank you", "شكرا|شكرا كتير|شكرا كثير|يسلمو|يسلموا|مشكور|يعطيك العافية|الله يعطيك العافية|تسلم|كفو|ثانكس"),
    **_all("hello", "مرحبا|هلا|أهلين|اهلا|السلام عليكم|هاي|هلا والله"),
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
    **_all("turn the volume up", "علي الصوت|علّي الصوت|ارفع الصوت|علي|زيد الصوت"),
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
    if _key(text) in PHRASES:
        return PHRASES[_key(text)]
    m = _TIMER.fullmatch(t)
    if m:
        n = int(m["n"]) if m["n"].isdigit() else _NUMBERS[m["n"]]
        unit = m["unit"] or ""
        if not unit and m["n"] in ("ساعه", "ساعتين"):
            unit = "ساعه"
        kind = "hour" if unit.startswith("ساع") else "second" if unit.startswith("ث") else "minute"
        return f"set a timer for {n} {kind}{'s' if n != 1 else ''}"
    m = _VOLUME.fullmatch(t)
    return f"set the volume to {m['n']} percent" if m and int(m["n"]) <= 100 else None


def _called(text: str) -> tuple[str, str]:
    """ "يا فرايدي، شو الساعة؟" -> ("Friday", "شو الساعة؟"), or ("", "")."""
    got = switching_ar.with_a_job(same(text))
    words = re.findall(r"\S*\w\S*", text)
    return (got[0], " ".join(words[got[1]:])) if got and len(words) == len(same(text).split()) else ("", "")


def quickly(text: str) -> str:
    """`text`, put into English if it is one of the common requests in Arabic. No model is asked."""
    got = quick(text) if is_arabic(text) else None
    return Said(got, text) if got else text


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
    "BACK_TO_IT": ["نرجع لموضوعنا.", "وين كنا."],
}
SCENE_LINES = {  # when one makes way for another (cast.SCENES): by who comes, what the one who goes says (0) and the one who comes (1)
    ("ultron", 0): ["في إشي عم بيصير بالنظام، ومش أنا. مش قادر أمسكه..."],
    ("ultron", 1): ["هيك أهدى. هلأ أنا المسؤول. شو بدك؟", "أخيراً صحيت. يلا، سلّيني. شو بدك؟"],
    ("friday", 0): ["تمام. فرايدي، دورك."],
    ("friday", 1): ["أهلين {user}! معك فرايدي. شو بنعمل؟", "هاي {user}، أنا هون. شو بدك؟"],
    ("jarvis", 0): ["لحظة، شو هالضو؟"],
    ("jarvis", 1): ["رجعت {user}. كيف بقدر أساعدك؟", "أنا هون {user}، وكل شي تحت السيطرة."],
}
ACKS = ["حاضر {user}.", "على راسي {user}.", "هلأ بعملها.", "أكيد {user}.", "عم بشتغل عليها."]
_IS_TIME = re.compile(r"It's (\d{1,2}):(\d\d) [AP]M, .+\.")
_LATIN = re.compile(r"[A-Za-z][A-Za-z'’]*")


def needs(text: str) -> bool:
    """Whether some of `text` is an English sentence, and not only an English word or name in an Arabic one."""
    for part in re.split(r"(?<=[.!?:؟])\s+|\n+", text):
        latin, arabic = len(_LATIN.findall(part)), len(re.findall(r"[\u0621-\u064a]+", part))
        if latin > arabic:
            return True
    return False


class Arabic:
    def __init__(self, options: dict, ask=None, user: str = "sir", names=lambda: (), recent=lambda: (), acks=()):
        """ask(prompt, model=, effort=, output_schema=): one of the models. names: the people in the user's notes.
        recent: the last exchanges, as (what they said, what he answered)."""
        self.options, self.ask, self.names, self.recent = options, ask, names, recent
        self._user = {"sir": "سيدي", "ma'am": "سيدتي", "madam": "سيدتي", "boss": "معلم"}.get(user.lower(), user)
        self._cast = None             # who has the voice (cast.py)
        self._made_by = "jarvis"      # whose lines `_made` holds
        self._ready_made = _ready_made(user, acks)
        self.voice = None             # arabic_voice.ArabicVoice, set by main when he has a voice at all
        self.stay = ""                # "ar" or "en": asked for, whatever language the user speaks
        self.now: str | None = None   # what is being answered in Arabic at the moment, as it was said
        self._made: OrderedDict[str, str] = OrderedDict()  # his English lines and the Arabic they became
        self._lock = threading.Lock()

    # ---------- who is speaking ----------
    def join(self, cast):
        """Have the others' stock lines ready in Arabic too, or each would wait for a model."""
        from .cast import NEVER_LEFT, OTHERS, SCENES

        self._cast = cast
        coming = [(lines, SCENE_LINES[to, i]) for (_, to), (_, *said) in SCENES.items() for i, lines in enumerate(said) if (to, i) in SCENE_LINES]
        coming += [(NEVER_LEFT, ["أنا هون {user}، ما رحت لمحل."])] + [(them.ALREADY, ["أنا هون أصلاً."]) for them in OTHERS.values()]
        for lines, arabic in coming:
            for shape in _shapes([line.replace("{name}", cast.name) for line in cast._lines(lines)], cast.user):
                self._ready_made.setdefault(shape, arabic)
        for them in OTHERS.values():
            lists = [(them.LINES.get(name, []), arabic) for name, arabic in STOCK.items()] + [(them.ACKS, ACKS)]
            for lines, arabic in lists:
                for shape in _shapes(cast._lines(lines), cast.user):
                    self._ready_made.setdefault(shape, arabic)

    @property
    def who(self) -> str:
        return self._cast.who if self._cast else "jarvis"

    @property
    def user(self) -> str:
        """What the user is called. Friday calls nobody sir."""
        return self._cast.friend if self.who == "friday" else self._user

    @property
    def how(self) -> str:
        return HOW.format(manner=MANNERS[self.who].format(user=self.user or "by no name"))

    # ---------- what the user says ----------
    def english(self, text: str) -> str:
        """`text`, put into English if it is Arabic. That is a Said, which knows the original."""
        if not is_arabic(text) or original(text):
            return text
        got = quick(text)
        if got is None:
            try:
                called, rest = _called(text)
                got = self._model(self._to_english(rest or text))
                if called:
                    got = f"Hey {called}, {got}"
            except Exception as e:  # the models that answer read Arabic too, so it goes on as it is
                print(f"[arabic] couldn't put that into English ({e.__class__.__name__}: {e}).")
        return Said(got or text, text)

    def _to_english(self, text: str) -> str:
        names = ", ".join(self.names())[:3000]
        lately = "\n".join(f"User: {a}\nAssistant: {b[:300]}" for a, b in list(self.recent())[-2:])
        return "\n".join(filter(None, [
            "Put this request to a voice assistant into English, the way the user would have said it to him in English. It is Jordanian Arabic, "
            "maybe with English words, written down by speech recognition, so a word may be misheard: go by what makes sense.",
            "- Plain and short. A command stays a command (\"Open Spotify\", \"Remind me at 5 to call Omar\"), a question a question, a yes or no a yes or no.",
            "- Leave nothing out, add nothing, and don't answer it.",
            "- Words that are to be sent to someone, written down, typed, put in a note, a reminder or an event, or searched for stay in Arabic, exactly as "
            "said. Only change who is speaking where the sense needs it: \"قول لعباس إني متأخر\" is \"Message Abbas: أنا متأخر\".",
            "- جارفيس is Jarvis, ألترون is Ultron and فرايدي is Friday: the user's assistants. Asking for one of them to come is \"Switch to Ultron\" and the like. The day is الجمعة.",
            "- Times and numbers in digits. Names of people, apps, songs and places in Latin letters, as they are usually spelt.",
            f"- People the user knows, spelt like this: {names}" if names else "",
            f"The conversation so far, only to understand it by:\n{lately}" if lately else "",
            f"The request:\n{text}"]))

    def _model(self, prompt: str) -> str:
        o = {**MODELS, **{k: v for k, v in self.options.items() if k in MODELS}}
        reply = self.ask(prompt, model=o["model"], effort=str(o["effort"]), sandbox="read-only", output_schema=_SCHEMA)
        found = re.search(r"\{.*\}", reply, re.S)
        return str(json.loads(found[0] if found else reply)["text"]).strip()

    # ---------- what he says ----------
    def wants(self, text) -> bool:
        """Whether the answer to `text` is to be in Arabic."""
        if self.stay == "en" or (self.voice is not None and not self.voice.ready):
            return False
        return bool(self.stay == "ar" or original(text))

    def dress(self, text, speaker, bus):
        """The speaker and the bus to answer `text` with."""
        if self.wants(text):
            if self.voice is not None:
                self.voice.warm()
            return Speaker(speaker, self), Bus(bus, self, original(text) or text)
        return speaker, Bus(bus, None, original(text)) if original(text) else bus

    def about(self) -> str:
        """For the prompt of a model that writes the answer."""
        if self.now is None:
            return ""
        said = f"The user said this in Arabic: \"{self.now}\". The request you are given is that, put into English. " if is_arabic(self.now) else ""
        return (f"{said}Write everything that is said to the user in {self.how}. Write times in words. That is only for what you say to them: "
                "names, commands and the like stay as they have to be, and what is to be sent, typed or noted down is in the user's own words, in "
                "the language they said it in, unless they ask for another.")

    def line(self, text: str) -> str:
        """One of his lines, in Arabic. As it was if it is already, or if it can't be done."""
        if not text or not text.strip() or not needs(text):
            return text
        if self._made_by != self.who:  # the same English isn't the same Arabic in another's mouth
            with self._lock:
                self._made.clear()
                self._made_by = self.who
        out = self.as_said(text)
        if out != text or text in self._made:
            return out
        out = self._stock(text)
        if out is None:
            try:
                out = self._model(f"Say this, which a voice assistant is about to tell the user, in {self.how}. Keep all of it, with every name, "
                                  "number, link and ⟦mark⟧, and the same lines. What is in Arabic already stays exactly as it is. Write times in words."
                                  f"\n\n{text}") or text
            except Exception as e:
                print(f"[arabic] couldn't say that in Arabic ({e.__class__.__name__}: {e}).")
                out = text
        self._keep(text, out)
        return out

    def _keep(self, text: str, out: str):
        with self._lock:
            self._made[text] = self._made[out] = out
            while len(self._made) > 200:
                self._made.popitem(last=False)

    def _stock(self, text: str) -> str | None:
        lines = self._ready_made.get(_shape(text))
        if lines:
            return self._called(random.choice(lines))
        m = _IS_TIME.fullmatch(text)
        return self._called(f"الساعة {time_in_words(int(m[1]), int(m[2]))} {{user}}.") if m else None

    def _called(self, line: str) -> str:
        """`line` with what the user is called, or without that part when there is nothing to call them."""
        line = line.format(user=self.user) if self.user else re.sub(r"(?:\s|،)*\{user\}", "", line)
        return line.replace("سامعك", "سامعتك") if self.who == "friday" else line

    def reply(self, text: str, spoken: str) -> tuple[str, str]:
        """An answer as shown and as spoken. What other people wrote in it (conversation.unkept) goes to no model."""
        from .brain import clean_for_speech as clean

        kept: list[str] = []

        def put_by(m):
            kept.append(m[0])
            return f"⟦{len(kept)}⟧"

        def put_back(t: str) -> str:
            return re.sub(r"⟦(\d+)⟧", lambda m: kept[int(m[1]) - 1] if int(m[1]) <= len(kept) else "", t)

        def turned(t: str) -> str:
            kept.clear()
            bare = _UNKEPT.sub(put_by, t)
            out = self.line(bare)
            if any(out.count(f"⟦{i + 1}⟧") != 1 for i in range(len(kept))):
                out = bare  # one of them got lost: better in English than without it
            out = put_back(out)
            seen = shown(out)
            self._keep(shown(t), seen)  # so nothing of it is ever sent on by line()
            return seen
        if text == spoken:
            text = spoken = turned(text)
        elif len(text) <= 700 and clean(text) == spoken:
            was = shown(spoken)
            text = turned(text)
            spoken = clean(text)
            self._keep(was, spoken)
        else:
            text, spoken = shown(text), turned(spoken)
            self._keep(text, text)  # long, or with details to look at: shown as it is
        return text, spoken

    def as_said(self, text: str) -> str:
        """A line of his as the user heard it."""
        with self._lock:
            return self._made.get(text, text)

    # ---------- being told which to use ----------
    def handle(self, text: str) -> str | None:
        """What to say to "speak to me in Arabic", or None if that isn't what was asked."""
        m = _WHICH.fullmatch(re.sub(r"[^\w\s']", "", text.lower()).strip())
        if not m:
            return None
        if m["lang"] not in ("arabic", "english"):
            self.stay = ""
            return "Very well. I'll answer in whichever language you use."
        self.stay = "ar" if m["lang"] == "arabic" else "en"
        if self.stay == "en":
            return "English it is, until you ask for Arabic."
        if self.voice is not None and not self.voice.ready:
            return "My Arabic voice isn't ready yet. I'll use it as soon as it is."
        return "Arabic it is, until you ask for English."


_TO_ME = r"(?:speak|talk|answer|reply|respond)(?: to)?(?: me)?(?: only)?(?: back)?(?: in)?"
_WHICH = re.compile(rf"(?:(?:hey |ok |okay )?jarvis )?(?:(?:please|can you|could you|from now on|always|only) )*"
                    rf"(?:{_TO_ME}|(?:switch|go back|change) to) (?P<lang>arabic|english|whichever language i use|the language i use|both(?: languages)?)"
                    r"(?: (?:please|from now on|again|now|only|always|jarvis))*")


def _shape(text: str) -> str:
    """A line without its punctuation, to know it by."""
    return re.sub(r"\W+", " ", text.lower()).strip()


def _ready_made(user: str, acks) -> dict[str, list[str]]:
    """Each of his ready-made English lines, and the Arabic ones that do for it."""
    lists = [(getattr(personality, name), arabic) for name, arabic in STOCK.items()] + [(acks, ACKS)]
    return {shape: arabic for lines, arabic in lists for shape in _shapes(lines, user)}


def _shapes(lines, user: str) -> set[str]:
    return {_shape(line.removeprefix("~").replace("{user}", user).replace("{part}", part))
            for line in lines for part in ("Good morning", "Good afternoon", "Good evening")}


class Speaker:
    """His voice for an answer in Arabic. Everything else about the speaker is the real one's."""

    def __init__(self, inner, arabic: Arabic):
        self.__dict__.update(_inner=inner, _arabic=arabic)

    def __getattr__(self, name):
        return getattr(self._inner, name)

    def __setattr__(self, name, value):
        setattr(self._inner, name, value)

    def line(self, text: str) -> str:
        return self._arabic.line(text)

    def reply(self, text: str, spoken: str) -> tuple[str, str]:
        return self._arabic.reply(text, spoken)

    def say(self, text, *a, **kw):
        if isinstance(text, str):
            return self._inner.say(self._arabic.line(text), *a, **kw)
        return self._inner.say((p if hasattr(p, "pause") else self._arabic.line(p) for p in text), *a, **kw)


class Bus:
    """The HUD's bus for the same: what was said as it was said, and his lines in Arabic."""

    def __init__(self, inner, arabic: Arabic, said: str):
        self.__dict__.update(_inner=inner, _arabic=arabic, _said=said)

    def __getattr__(self, name):
        return getattr(self._inner, name)

    def __setattr__(self, name, value):
        setattr(self._inner, name, value)

    def publish(self, event, **data):
        if event == "heard":
            data["text"] = self._said
        elif self._arabic is None:  # asked in Arabic, answered in English
            pass
        elif event == "reply":
            data["text"] = self._arabic.line(data["text"])
        elif event in ("state", "partial") and data.get("text"):  # it is on its way to be said, so it has been done already
            data["text"] = self._arabic.as_said(data["text"])
        self._inner.publish(event, **data)


def make_arabic(cfg, ask, notes=None, recent=lambda: ()) -> Arabic | None:
    options = cfg.raw.get("arabic") or {}
    if not options.get("enabled", False):
        return None
    acks = [line for r in cfg.routes.values() for line in (getattr(r, "ack", None) or [])]
    return Arabic(options, ask, str(cfg.raw.get("user_name", "sir")), lambda: notes.names() if notes else (), recent, acks)
