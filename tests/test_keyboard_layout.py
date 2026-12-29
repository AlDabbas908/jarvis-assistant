"""No keyboard, network, or model. Compare the letters themselves, including spaces and marks."""
import pytest

from jarvis.keyboard_layout import LAYOUTS, MAC, MAC_PC, WINDOWS, read


@pytest.mark.parametrize("name", ["windows", "jordan", "saudi", "mac_pc"])
def test_pc_positions(name):
    layout = LAYOUTS[name]
    assert layout.to_arabic("hello world") == "اثممخ صخقمي"
    assert layout.to_arabic("lvpfh ;dt phg;?") == "مرحبا كيف حالك؟"
    assert layout.to_arabic("b G T B") == "لا لأ لإ لآ"
    assert layout.to_english("لا لأ لإ لآ ﻻ ﻷ ﻹ ﻵ") == "b G T B b G T B"
    assert layout.to_arabic("QWER Y IOP AS HJK NX") == "ًٌَُ إ ÷×؛ ٍِ أـ، آْ"
    assert layout.to_english("٠١٢٣٤٥٦٧٨٩ ٪ ؛ ، ؟") == "0123456789 % P K ?"
    assert layout.to_arabic("123") == ("١٢٣" if layout is MAC_PC else "123")


def test_mac_positions():
    assert MAC.to_arabic("hello lnpfh zxcvbnm,./") == "اثممخ مرحبا ظطذدزرو،./"
    assert MAC.to_arabic("QWERTYUI D H CVBNM ?") == "ًٌٍَُِّْ ى آ ئءأإؤ ؟"
    assert MAC.to_english("١٢٣، مرحبا؟") == "123, lnpfh?"
    assert MAC.to_english("لا لأ لإ لآ") == "gh gB gN gH"


# Ten requests and ten endings in each language. Each of the 200 sentences
# goes both ways on each layout, including a check of the automatic reading.
ENGLISH = [a + " " + b for a in (
    "Please call me", "Will you come home", "We will meet", "I will see you", "Please bring the book",
    "I will send the file", "Can you help me", "I will be there", "We will have coffee", "Please visit us",
) for b in ("today", "tomorrow", "tonight", "later", "soon", "after school", "before lunch", "at eight", "on Friday", "next week")]
ARABIC = [a + " " + b for a in (
    "هل نذهب", "أريد الكتاب", "أراك في المدرسة", "نلتقي في المكتب", "أرسل الملف",
    "سأذهب إلى البيت", "هل أنت هنا", "سأراك في الجامعة", "تعال معي", "اتصل بي",
) for b in ("اليوم", "غدا", "الآن", "بعد قليل", "بعد الدرس", "قبل الغداء", "بعد العشاء", "يوم الجمعة", "قبل الاجتماع", "الليلة")]


@pytest.mark.parametrize("layout", [WINDOWS, MAC, MAC_PC])
def test_a_hundred_sentences_each_way(layout):
    for sentences, wrong, back, question in ((ENGLISH, layout.to_arabic, layout.to_english, "?"),
                                             (ARABIC, layout.to_english, layout.to_arabic, "؟")):
        assert len(set(sentences)) == 100
        for sentence in sentences:
            original = sentence + (question if sentence.startswith(("Will", "Can", "هل")) else ".")
            mistaken = wrong(original)
            assert mistaken != original
            assert back(mistaken) == original
            assert read(mistaken, layout).text == original


@pytest.mark.parametrize("original", ["Hello, World!", "HELLO", "I LOVE YOU", "Good night.", "The quick brown fox jumps over the lazy dog.",
                                      "Hello, how are you?", "right", "light", "go", "ok", "no"])
def test_capitals_punctuation_and_short_words(original):
    wrong = WINDOWS.to_arabic(original)
    assert WINDOWS.to_english(wrong) == original
    answer = read(wrong)
    assert answer.text == original and not answer.ask


def test_mixed_and_protected():
    keep = "Hello مرحبا 079 555 0134 ١٢٣٫٤٥٪ https://example.test/lvpfh?q=اثممخ lvpfh@example.test www.example.test/اثممخ"
    text = f"اثممخ  {keep}\n\nlvpfh ;dt phg;?  "
    assert read(text).text == f"hello  {keep}\n\nمرحبا كيف حالك؟  "
    assert read(keep).text == keep


def test_both_or_neither_make_sense():
    for word, other in [("اه", "hi"), ("hi", "اه"), ("zqx", "ئضء"), ("ظظ", "//")]:
        assert read(word).ask and read(word).text == other
    assert read("مرحبا hello").text == "مرحبا hello"


def test_mixed_on_either_side_of_punctuation():
    text = "اثممخ،lvpfh | hello،lvpfh  اثممخ،مرحبا  اثممخ—lvpfh"
    assert read(text).text == "hello،مرحبا | hello،مرحبا  hello،مرحبا  hello—مرحبا"
