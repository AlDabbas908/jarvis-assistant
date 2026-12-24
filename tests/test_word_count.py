""" "How many words is this?" (word_count.py)."""
import types
import zipfile

import pytest
import test_ia
import test_selection
import together

from jarvis.word_count import WordCount, asked, in_text, in_word, limit

ESSAY = "One two three.\nFour five six seven.\nReferences\nSmith, J. A long book. Oxford."


def counting(text="", front=None, **kw):
    return WordCount(lambda: test_selection.Selection(test_selection.FakeDesk(text)), lambda: front, **kw)


def window(kind, key, title, text):
    return types.SimpleNamespace(look=lambda: types.SimpleNamespace(kind=kind, key=key, title=title, parts=[("", x) for x in text.split("\n")]))


@pytest.mark.parametrize("said, what", [
    ("How many words is this?", ""), ("how many words are in this document", ""), ("word count please", ""), ("What's the word count?", ""), ("count the words in this paragraph", ""), ("how many words have I written so far", ""),
    ("Am I over the word limit?", ""), ("how many words do I have left", ""), ("how many words is my physics IA", "my physics ia"), ("What's the word count of my TOK essay?", "my tok essay"), ("is my economics IA over the limit", "my economics ia"),
    ("how many words is it", None), ("how many words are there in English", None), ("what's the speed limit", None), ("count to ten", None), ("how many words can you type a minute", None), ("how many words should my essay be", None), ("am I over reacting", None)])
def test_what_is_asked(said, what):
    assert asked(said) == what


def test_highlighted_text_comes_first():
    c = counting("one two three", window("page", "a.com/x", "A", "a b"))
    assert c.handle("how many words is this?") == "What you've highlighted is 3 words, sir."
    assert counting("one").handle("word count") == "What you've highlighted is 1 word, sir."


def test_a_page_or_a_document_in_front():
    assert counting("", window("page", "a.com/x", "A", "a b c")).handle("how many words is this page") == "This page is 3 words, sir."
    said = counting("", window("document", "Untitled", "TOK essay draft", ESSAY)).handle("how many words is this")
    assert said.startswith("TOK essay draft is 14 words, sir, or about 7 without the reference list. The limit for a TOK essay is 1,600, so you have about 1,593 left.")


@pytest.mark.parametrize("front", [None, window("page", "docs.google.com/document/d/1", "Essay", "File Edit View")])
def test_what_he_cannot_see_he_does_not_guess(front):
    assert "Select it all" in counting("", front).handle("how many words is this?")


def test_a_password_manager_is_left_alone():
    s = test_selection.Selection(test_selection.FakeDesk("secret words", program="1Password.exe"))
    assert "Select it all" in WordCount(lambda: s).handle("how many words is this?") and not s.desk.looked


def test_without_the_references():
    c = in_text(ESSAY)
    assert (c.words, c.prose) == (14, 7) and in_text("a b\nc").prose is None


@pytest.mark.parametrize("named, most", [("my physics ia", 3000), ("Mhd - Chem IA V3.docx", 3000), ("TOK_essay", 1600), ("tok exhibition", 950), ("my extended essay", 4000), ("History IA", 2200), ("EE draft", 4000), ("see me", None),
                                         ("my maths ia", None), ("my economics ia", None), ("my english essay", None)])
def test_limits(named, most):
    assert (limit(named) or (None,))[0] == most


def test_a_word_file(tmp_path):
    def p(text, style=""):
        return f'<w:p>{f"""<w:pPr><w:pStyle w:val="{style}"/></w:pPr>""" if style else ""}<w:r><w:t>{text}</w:t></w:r></w:p>'

    w = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
    body = (p("My heading here", "Heading1") + p("The beam bent further each time that a heavier mass was hung from its free end.")
            + f"<w:tbl><w:tr><w:tc>{p('a')}</w:tc><w:tc>{p('b')}</w:tc></w:tr></w:tbl>" + p("Bibliography", "Heading1") + p("Smith, J. Book."))
    with zipfile.ZipFile(tmp_path / "x.docx", "w") as z:
        z.writestr("[Content_Types].xml", '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Override PartName="/word/document.xml" '
                                          'ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>')
        z.writestr("word/document.xml", f"<w:document {w}><w:body>{body}</w:body></w:document>")
        z.writestr("word/styles.xml", f'<w:styles {w}><w:style w:type="paragraph" w:styleId="Heading1"><w:name w:val="heading 1"/></w:style></w:styles>')
    c = in_word(tmp_path / "x.docx")
    assert (c.words, c.prose) == (25, 16)


def test_a_file_by_its_name(tmp_path, monkeypatch):
    brain, done = together.everything(tmp_path, monkeypatch)
    r = brain.instant("How many words is my physics IA?")
    assert r.details["local"] == "word_count" and "The limit for a science IA is 3,000" in r.text and not done.opened
    assert "800 for each commentary" in brain.instant("what's the word count of my economics IA").text
