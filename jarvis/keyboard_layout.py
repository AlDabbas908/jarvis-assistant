"""Reading the keys someone pressed, without changing their input source.

The two Windows regional choices (Jordan and Saudi Arabia) use Arabic 101.
The Mac has both the PC arrangement and its own Arabic one. Keep physical
keys separate from deciding which words in a paragraph need changing.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from .arabic import PHRASES, same
from .plain_words import WORDS

# US keys, in row order. One position can produce two Unicode characters.
_KEYS = ("`1234567890-=", "qwertyuiop[]\\", "asdfghjkl;'", "zxcvbnm,./",
         "~!@#$%^&*()_+", "QWERTYUIOP{}|", 'ASDFGHJKL:"', "ZXCVBNM<>?")
_PC = ("ذ1234567890-=", "ضصثقفغعهخحجد\\", "شسيبلاتنمكط", (*"ئءؤر", "لا", *"ىةوزظ"),
       "ّ!@#$%^&*)(_+", (*"ًٌَُ", "لإ", *"إ‘÷×؛<>|"), (*"ٍِ][", "لأ", *'أـ،/:"'), (*"~ْ}{", "لآ", *"آ’.,؟"))
_MAC = ("ـ١٢٣٤٥٦٧٨٩٠-=", "ضصثقفغعهخحجة\\", "شسيبلاتنمك؛", "ظطذدزرو،./",
        "~!@#$٪^&*)(_+", "ًٌٍَُِّْ][}{|", '»«ىٰGآٱKL:"', "ZXئءأإؤ><؟")
_MAC_PC = ("ذ١٢٣٤٥٦٧٨٩٠-=", *_PC[1:4], "ّ!@#$٪^&*)(_+", *_PC[5:])
_DIGITS = "٠١٢٣٤٥٦٧٨٩"
_FORMS = str.maketrans({c: pair for c, pair in zip("ﻻﻼﻷﻸﻹﻺﻵﻶ", ("لا", "لا", "لأ", "لأ", "لإ", "لإ", "لآ", "لآ"))})


class Layout:
    def __init__(self, rows):
        pairs = {key: char for keys, row in zip(_KEYS, rows, strict=True) for key, char in zip(keys, row, strict=True)}
        self.arabic = str.maketrans(pairs)
        self.english = {char: key for key, char in pairs.items()}
        self.english.update(zip(_DIGITS, "0123456789"))
        self.english["٪"] = "%"
        if "لا" in self.english:
            self.english.update({"`": "U", "'": "M"})

    def to_arabic(self, keys: str) -> str:
        return keys.translate(self.arabic)

    def to_english(self, text: str) -> str:
        # "لا" may have been the single B key or G followed by H, as in
        # "right". Prefer the single key unless the word tells us otherwise.
        text = text.translate(_FORMS)
        if "ل" not in text or "لا" not in self.english:
            return "".join(self.english.get(c, c) for c in text)
        return re.sub(r"\S+", lambda m: self._word(m[0]), text)

    def _word(self, text: str) -> str:
        single = "".join(self.english.get(c, c) for c in text)
        double = re.sub(r"ل[اأإآ]|.", lambda m: self.english.get(m[0], m[0]), text)
        if single != double and _known(single) and not _known(double):
            return single
        return double


WINDOWS = Layout(_PC)
MAC = Layout(_MAC)
MAC_PC = Layout(_MAC_PC)
LAYOUTS = {"windows": WINDOWS, "jordan": WINDOWS, "saudi": WINDOWS, "mac": MAC, "mac_pc": MAC_PC}

# Shared everyday words plus a few that rarely come up in Jarvis commands.
_EN = WORDS | frozenset("""
a i me us him her them hi hey hello world how you're it's i'm don't we'll let's what's you've i'll can't i've didn't that's we're
there here okay ok fine dear friend friends everyone welcome greetings bye goodbye thanks thank very much
happy birthday nice meet morning evening afternoon tonight goodnight night see soon later lunch dinner coffee tea
reading school university office home house park market shop garden family book books table chair food water milk bread
weather sunny hot cold outside raining beautiful amazing lovely quick brown fox jumps over lazy dog cat
love like speak understand learning english arabic sentence sentences paragraph paragraphs wrong keyboard layout
test testing sample short long capitals light might night right high eight thought bright through enough
message today tomorrow yesterday meeting project ready please hello going doing waiting coming send help need
bring take visit walk call join before after near from until around together can will are where when at now
one two three four five six seven nine ten first second next last weekend friday monday well hope soon again
""".split())
_AR = frozenset(same(" ".join(PHRASES) + """
مرحبا مرحباً أهلا وسهلا كيف حالك حالكم حالنا كيفكم بخير تمام الحمد لله شكرا جزيلا عفوا صباح مساء الخير النور
السلام عليكم وعليكم ورحمة الله وبركاته إلى اللقاء مع السلامة معلم صديقي أصدقائي جميل جدا رائع طيب أهلا وسهلا
أنا انت أنت هو هي نحن أنتم هم يا في من على عند بعد قبل مع عن إلى هل ما أين هنا هناك متى لماذا ماذا هذا هذه
ذلك تلك نعم لا لم لن لكن أو كل حتى لي لك لكم أحب أحبك نحب أحبكم أريد أحتاج ممكن رجاء لو سمحت فضلك من فضلك
اليوم الليلة غدا غداً أمس الآن وقت الوقت الساعة صباحا مساء غد يوم الجمعة السبت الأحد الاثنين بعد قليل كل عام وأنت
العربية الإنجليزية اللغة لغة عربي انجليزي نص النص جملة الجملة فقرة الأولى الثانية اختبار تجربة لوحة المفاتيح
العالم بالعالم جميل الجو الطقس حار بارد مشمس المطر السماء الشمس بيت البيت المنزل المدرسة الجامعة المكتب العمل
المكتبة الحديقة السوق المطعم المطار الطريق السيارة الكتاب كتاب القهوة الشاي الماء الغداء العشاء الاجتماع الدرس
الرسالة رسالة بريد الملف المشروع الموعد الدفتر جاهز جاهزة جديد جديدة كبير صغيرة قصيرة طويل نذهب أذهب نلتقي أراك
سأراك ذاهب ذاهبة نلتقي سأذهب غدا موعدنا نرى ندرس نكتب نقرأ نتحدث نعمل معا هناك سنذهب أرسل اكتب أقرأ أعمل أدرس اتصل بي أرجوك أرجو تعال معي بسرعة وين شو بدك بدي بكرة هلا والله يلا إن شاء الله
عمان الأردن السعودية الرياض دبي عمان مساءكم سعيد سعيدة خير كل شيء كثير أحوالك اخبارك يا جماعة يا ناس
""").split())


def _known(word: str) -> bool:
    bare = word.strip(_EDGE).casefold()
    return bare in _EN or same(bare) in _AR


# Keep entire addresses and numbers out of consideration, including punctuation
# in a path, a decimal, a telephone number or the local part of an email.
_ADDRESS = re.compile(r"(?:[a-z]+://|www\.)|(?:[\w-]+\.)+[a-z]{2,}\b", re.I)
_ARABIC = re.compile(r"[\u0621-\u065f\ufef5-\ufefc÷×‘’»«]")
# A change of script can also occur without a space, especially at a comma.
_BOUNDARY = re.compile(r"\d[\d.,:/\-٫٬%٪]*|[—–]|(?<=[ء-يa-zA-Z])،(?=[ء-يa-zA-Z])|(?<=[a-zA-Z])[,،:;؛!?؟]*(?=[ء-ي])|(?<=[ء-ي])[,،:;؛!?؟]*(?=[a-zA-Z])")
_EDGE = ".,!?؟،؛:;()[]{}<>«»\"'“”‘’…"


@dataclass(frozen=True)
class Reading:
    text: str
    ask: bool = False
    changed: int = 0  # words recognised only on the other layout


def _other(word: str, layout: Layout) -> str:
    arabic = _ARABIC.search(word)
    turn = layout.to_english if arabic else layout.to_arabic
    other = turn(word)
    if _known(other):
        return other
    # Someone may already have switched back before the final full stop.
    core = word.strip(_EDGE)
    if core and core != word and _known(turn(core)):
        return word.replace(core, turn(core), 1)
    return other


def _pieces(text: str):
    """Non-space runs outside the protected spans, with their exact offsets."""
    for token in re.finditer(r"\S+", text):
        if "@" in token[0] or _ADDRESS.match(token[0].lstrip("(<[«“")):
            continue
        start = token.start()
        for boundary in _BOUNDARY.finditer(text, start, token.end()):
            if start < boundary.start():
                yield start, boundary.start()
            start = boundary.end()
        if start < token.end():
            yield start, token.end()


def read(text: str, layout: Layout = WINDOWS) -> Reading:
    """Correct clear mistakes. If there is no winner, offer the other reading."""
    clear, unsure, both = [], [], []
    for start, end in _pieces(text):
        word = text[start:end]
        if not any(c.isalpha() or c in "ًٌٍَُِّْ÷×" for c in word):
            continue
        other = _other(word, layout)
        if other == word:
            continue
        old, new = _known(word), _known(other)
        if old and not new:
            continue
        changes = both if old else clear if new else unsure
        changes.append((start, end, other))
    # An unknown word beside a clear correction may be a name. Leave it alone.
    edits = sorted(clear + both + ([] if clear else unsure))
    out, at = [], 0
    for start, end, new in edits:
        out.extend((text[at:start], new))
        at = end
    return Reading("".join(out) + text[at:], bool(both or (unsure and not clear)), len(clear))
