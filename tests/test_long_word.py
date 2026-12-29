"""Run the same 60 destinations and the same delayed Word boundary as the main comparison."""
import re
import time
from types import SimpleNamespace
from xml.sax.saxutils import escape

import together
from test_selection import FakeDesk, jarvis
from test_translate_document import picture
from test_word_edit import Range, Word

from jarvis import word_edit, word_outline

INTRO = "make the introduction shorter"
TOPICS = ["demand", "supply", "freight", "wages", "tax", "revenue", "firms", "exports", "rent", "sales"]
W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"


def essay(folder, rich=False):
    """60 forced pages of prose. The last page also has two of each kind of embedded material."""
    from docx import Document
    from docx.opc.packuri import PackURI
    from docx.opc.part import Part
    from docx.opc.constants import RELATIONSHIP_TYPE as RT
    from docx.oxml import parse_xml

    path = folder / ("rich.docx" if rich else "plain.docx")
    doc = Document()
    for i in range(60):
        heading = doc.add_heading({0: "Introduction", 59: "Conclusion"}.get(i, f"Section {i+1}"), level=1)
        heading.paragraph_format.page_break_before = bool(i)
        for j in range(5):
            end = TOPICS[i] if i < 10 and j == 3 else "growth"
            doc.add_paragraph(f"Sample {i+1} part {j+1} " + "a small change in the market " * 11 + f"indicates {end}.")
    lines = [p.text for p in doc.paragraphs]
    if rich:
        notes = ""
        for n in (1, 2):
            doc.add_table(rows=1, cols=1).cell(0, 0).text = f"Price {n}"
            p = doc.paragraphs[-n]
            p.add_run().add_picture(picture(folder))
            p.add_run()._r.append(parse_xml(f'<w:footnoteReference xmlns:w="{W}" w:id="{n}"/>'))
            notes += f'<w:footnote w:id="{n}"><w:p><w:r><w:t>Note {n}</w:t></w:r></w:p></w:footnote>'
        part = Part(PackURI("/word/footnotes.xml"), "application/vnd.openxmlformats-officedocument.wordprocessingml.footnotes+xml",
                    f'<w:footnotes xmlns:w="{W}">{notes}</w:footnotes>'.encode(), doc.part.package)
        doc.part.relate_to(part, RT.FOOTNOTES)
    doc.save(path)
    word = LongWord("\r".join(lines) + "\r")
    word.original, word.FullName = word.text, str(path)
    if rich:
        word.Tables.Count = word.Footnotes.Count = word.InlineShapes.Count = 2
    return word


class LiveRange(Range):
    @property
    def WordOpenXML(self):
        body = "".join('<w:p>' + ('<w:pPr><w:pStyle w:val="Heading1"/></w:pPr>' if i % 6 == 0 else "")
                       + f'<w:r><w:t>{escape(s)}</w:t></w:r></w:p>' for i, s in enumerate(self.Text.split("\r")[:-1]))
        return f'<w:document xmlns:w="{W}"><w:body>{body}</w:body></w:document>'

    @property
    def Sentences(self):
        return SimpleNamespace(Count=len(re.findall(r"[^.!?\r]+[.!?]?(?: +|\r)?", self.Text)))


class LongWord(Word):
    @property
    def Saved(self):
        return self.text == self.original

    def Range(self, a, b):
        return LiveRange(self, a, b)


class Boundary:
    """Charge once per Word property, assignment or method, never for Word's internal work."""
    def __init__(self, doc, calls, delay):
        self.__dict__.update(doc=doc, calls=calls, delay=delay)

    def tick(self, name):
        self.calls.append(name)
        if self.delay:
            time.sleep(self.delay)

    def wrap(self, value):
        return Boundary(value, self.calls, self.delay) if isinstance(value, (Range, Word, SimpleNamespace)) else value

    def __getattr__(self, name):
        self.tick(name)
        v = getattr(self.doc, name)
        return (lambda *a: self.wrap(v(*a))) if callable(v) else self.wrap(v)

    def __setattr__(self, name, value):
        self.tick(name)
        setattr(self.doc, name, value)


def measure(module, doc, locate=False, delay=0.0005):
    calls, prompts = [], []
    word = Boundary(doc, calls, delay)
    b, _ = jarvis(FakeDesk())
    editor = module.Editor(b)
    editor.front = lambda: (5, word, word)
    b.ask.without_tools = lambda prompt, **kw: prompts.append(prompt) or '{"text":"Markets change."}'
    now = time.perf_counter()
    if locate:  # same lookup even in the rich file, outside the editor's blanket refusal
        edit = module.parse(INTRO)
        if hasattr(module, "_locate"):
            outline = word_outline.read(word.FullName, None, "")
            first, matches, _, _ = module._locate(word, edit, outline)
            assert matches == 1
            found = [first]
        else:
            found = module._matches(list(module._parts(word, edit)), edit)
        assert [p.number for p in found] == [2]
    else:
        result = editor.handle(INTRO)
        if editor.waiting:
            result = editor.rewrite(editor.waiting)[0]
            assert result.startswith("Done") and len(doc.undo) == 1 and doc.selected == "Markets change."
        else:
            assert "safely" in result and not doc.undo and not prompts
    return len(calls), sum(map(len, prompts)), time.perf_counter()-now, calls, prompts


def test_sixty_pages(tmp_path):
    # Measured locally at 0.5 ms/call, counting the entire input to the writing stand-in.
    #                         main 5a7710ca           outline (calls / characters / seconds)
    # Rich refusal             8 /    0 / 0.006          8 /    0 / 0.005
    # Rich locator alone    1802 /    0 / 1.172          8 /    0 / 0.015
    # Editable saved        1899 / 1094 / 1.276        104 / 1171 / 0.076
    # Editable unsaved      1899 / 1094 / 1.202        110 / 1171 / 0.079
    # Main already sent only the passage. The extra 77 characters include its heading.
    rich = essay(tmp_path, True)
    refused = measure(word_edit, rich)
    lookup = measure(word_edit, rich, locate=True)
    saved = measure(word_edit, essay(tmp_path))
    dirty = essay(tmp_path)
    dirty.text = dirty.text.replace("growth", "output")
    live = measure(word_edit, dirty)
    print("refused, rich lookup, saved edit, unsaved edit", *(s[:3] for s in (refused, lookup, saved, live)))
    assert refused[0] <= 12 and not refused[1]
    assert lookup[0] <= 12 and lookup[1] == 0 and lookup[2] < 0.75
    for calls, letters, seconds, names, prompts in (saved, live):
        assert calls < 145 and 0 < letters < 1600 and seconds < 1.5
        assert "Sample 1 part 1" in prompts[0] and "part 2" not in prompts[0]
        assert "Introduction" in prompts[0] and names.count("Item") == 1
    assert saved[3].count("WordOpenXML") == 1  # post-edit undo guard only


def destinations():
    return ([(f"rewrite paragraph {i}", i) for i in range(2, 360, 18)]
            + [(f"shorten sentence {i}", i) for i in range(1, 301, 30)]
            + [(f"reword the paragraph about {t}", i*6+5) for i, t in enumerate(TOPICS)]
            + [(f"rewrite the paragraph under the {ordinal} heading", i*6+2) for i, ordinal in enumerate(
                "first second third fourth fifth sixth seventh eighth ninth tenth".split())]
            + [(f"{verb} the {place}", number) for verb in ("simplify", "reword", "shorten")
               for place, number in (("introduction", 2), ("conclusion", 356))]
            + [("shorten the last paragraph", 360), ("rewrite the last sentence", 360),
               ("shorten the second last sentence", 359), ("rewrite the penultimate paragraph", 359)])


def test_sixty_destinations(tmp_path):
    # Main found 48/60, missing ten headings and both penultimate requests. Now require 60/60.
    doc = essay(tmp_path)
    b, _ = jarvis(FakeDesk())
    editor = b.word_edit
    editor.front = lambda: (1, doc, doc)
    assert len(set(destinations())) == 60
    for request, number in destinations():
        assert editor.handle(request) is None and editor.waiting, request
        assert editor.waiting.part.number == number, request
    assert editor.handle("shorten the sentence about demand") is None and editor.waiting.part.number == 5
    assert "matches" in editor.handle("rewrite the paragraph about growth") and not doc.undo


def test_outline_reused_and_same_length_typing_invalidates_it(tmp_path):
    doc = essay(tmp_path)
    b, _ = jarvis(FakeDesk())
    editor = b.word_edit
    editor.front = lambda: (1, doc, doc)
    editor.handle(INTRO)
    first = editor.index
    assert first and max(len(line.first) for line in first.lines) <= 48
    editor.handle("rewrite the conclusion")
    assert editor.index is first
    editor.handle("shorten the paragraph about demand")
    assert editor.index is first and "demand" in first.hits
    doc.text = doc.text.replace("Introduction", "New material")
    assert "changed" in editor.rewrite(editor.waiting)[0]
    editor.handle(INTRO)
    assert editor.index is not first and editor.waiting.part.number == 1
    doc.text = doc.text.replace("growth", "profit")
    assert "changed" in editor.rewrite(editor.waiting)[0] and not doc.undo


def test_together(tmp_path, monkeypatch):
    b, _ = together.everything(tmp_path, monkeypatch)
    together.with_word(b, essay(tmp_path))
    for text in ("rewrite the paragraph under the third heading", "shorten the second last sentence"):
        assert together.owner(b, text).startswith("-> writing (editing in Word")
    assert together.owner(b, "cut the second last sentence").startswith("word_edit: Cut")
