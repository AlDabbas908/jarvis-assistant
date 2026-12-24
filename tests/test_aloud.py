"""Reading aloud (aloud.py): what is read of a page, PDF or note, "pause", "go back a bit", questions in the middle,
and picking up another day. The voice is a stand-in; tests/live_reading.py tries the real one on the PC."""
import threading
import time
import types

import numpy as np
import pytest
from test_actions import FakeOutlook, FakePC
from test_repeating import Model, act, plan
from test_selection import FakeDesk

from jarvis import main as jmain
from jarvis.actions import ActionRunner
from jarvis.actions.front_text import Found, file_text, local_file, role_of
from jarvis.actions.pc import ActionError
from jarvis.aloud import Aloud, Narrator
from jarvis.aloud_text import Node, lines_of, page_parts, pronounce, seconds, sentences, tidy
from jarvis.brain import Brain
from jarvis.config import load_config
from jarvis.files import Files, Index
from jarvis.hud import EventBus, HudSpeaker
from jarvis.hud.stage import Stage
from jarvis.selection import Selection
from jarvis.voice_out import StreamingSpeaker


# ---------- what is read ----------
def texts(parts, kind):
    return [x.text for x in lines_of(parts, kind)]


PAGE = """OXFORD BIOLOGY                 Unit {n}
{body}
{n}
"""


def pdf(*bodies):
    return [(f"page {i}", PAGE.format(n=i, body=b)) for i, b in enumerate(bodies, 1)]


def test_a_pdf_is_read_without_its_page_furniture_and_with_whole_sentences():
    got = texts(pdf("Enzymes\nEnzymes are proteins that speed up reactions in living things without\nbeing used up. Each one has an active site, and the sub-\n"
                    "strate fits into it like a key into a lock. When it gets too hot the", "shape changes and the enzyme no longer works. This is called denaturation.",
                    "Temperature is not the only thing that matters to an enzyme.", "The end of the unit is here."), "pdf")
    assert got == ["Enzymes", "Enzymes are proteins that speed up reactions in living things without being used up.",
                   "Each one has an active site, and the substrate fits into it like a key into a lock.",
                   "When it gets too hot the shape changes and the enzyme no longer works.", "This is called denaturation.",
                   "Temperature is not the only thing that matters to an enzyme.", "The end of the unit is here."]


def test_a_note_is_read_without_its_markup():
    note = ("> [!note] Remember\n> Prices are **sticky** downwards [[Wages|wages too]].[^1]\n\n- [ ] ==Learn== the diagram #economics\n- See https://example.com/a?b=c for more\n\n"
            "```python\nprint(1)\n```\n\n| a | b |\n|---|---|\n| 1 | 2 |\n\n![[graph.png]]\n\nSo $\\frac{\\Delta Q}{P} = x^2$ holds. ^ref1")
    got = texts([("Sticky prices", note)], "note")
    assert got[0] == "Sticky prices"
    assert "Prices are sticky downwards wages too." in " ".join(got) and "Learn the diagram" in got and "See for more" in got
    assert not any(c in " ".join(got) for c in "[]#=|*`$\\") or "=" in " ".join(got)
    assert "http" not in " ".join(got) and "print" not in " ".join(got) and "economics" not in " ".join(got)
    assert any("table" in x for x in got) and any("code" in x for x in got)


def test_references_are_left_out_but_not_the_rest():
    body = [("", "The argument is long enough to matter here."), ("", "It goes on for a while after that."), ("References", "References", True), ("References", "Smith, J. (2020) A book."),
            ("Appendix", "Appendix", True), ("Appendix", "The survey had ten questions.")]
    got = texts(body, "page")
    assert not any("Smith" in x for x in got) and got[-1] == "The survey had ten questions."


@pytest.mark.parametrize("said,left", [
    ("Water boils [12] at 100 degrees [3, 4].", "Water boils at 100 degrees."), ("- 14 -", ""), ("Page 3 of 9", ""), ("Introduction ............ 4", ""), ("© 2020 Oxford University Press", ""),
    ("See www.site.org/page (https://a.b/c).", "See."), ("2 + 2 = 4", "2 + 2 = 4"), ("Done ✅", "Done ✅")])
def test_clutter(said, left):
    if said == "Page 3 of 9":
        assert lines_of([("page 1", "Page 3 of 9\nSome text that is worth reading.")], "pdf")[0].text.startswith("Some")
    else:
        assert tidy(said).replace(" ✅", "") == left.replace(" ✅", "")


def test_sentences_keep_short_forms_together_and_split_the_very_long():
    assert sentences("Dr. Smith met J. K. Rowling at 5 p.m. on Friday. They spoke, e.g. about Fig. 3. Then they left.") == [
        "Dr. Smith met J. K. Rowling at 5 p.m. on Friday.", "They spoke, e.g. about Fig. 3.", "Then they left."]
    assert all(len(s) <= 240 for s in sentences("word " * 400)) and " ".join(sentences("word " * 400)).split() == ["word"] * 400


def test_symbols_are_said_in_words():
    assert pronounce("E = mc²") == "E equals mc squared."
    assert pronounce("x^2 ≤ 4 and 20 °C") == "x squared is at most 4 and 20 degrees Celsius."


def text(s):
    return Node("text", s)


def test_a_web_page_is_read_from_its_article():
    body = "Volcanoes form where plates meet, and most of them are under the sea."
    page = Node("group", "", [
        Node("navigation", "", [Node("link", "", [text("Home page of the whole site, with a long name.")])]),
        Node("main", "", [
            Node("heading", "", [text("Volcanoes")]), Node("group", "", [text("5 min read")]), Node("button", "Share this with everybody you know."),
            Node("paragraph", "", [text("Volcanoes form where "), Node("link", "", [text("plates")]), text(" meet, and most of them are under the sea.")]),
            Node("list", "", [Node("listitem", "", [text("Shield volcanoes are the largest of them all.")])]),
            Node("heading", "", [text("Related stories")]), Node("list", "", [Node("listitem", "", [Node("link", "", [text("Ten volcanoes you won't believe exist on Mars today.")])])])]),
        Node("contentinfo", "", [text("All the small print of the site is down here in the footer.")])])
    assert [x.text for x in lines_of(page_parts(page), "page")] == ["Volcanoes", body, "Shield volcanoes are the largest of them all."]


def test_windows_elements_become_roles():
    assert role_of(50026, "navigation", 0, 0) == "navigation" and role_of(50026, "", 80002, 0) == "main"
    assert role_of(50020, "", 0, 80052) == "heading" and role_of(50020, "", 0, 80050) == "text" and role_of(50005, "", 0, 0) == "link"


def test_files_in_the_address_bar():
    assert local_file("file:///C:/Users/me/My%20notes.pdf#page=3") == "C:\\Users\\me\\My notes.pdf"
    assert local_file("C:/Users/me/a.pdf") == "C:\\Users\\me\\a.pdf" and local_file("school.org/a.pdf") == ""


def test_a_file_that_cannot_be_read_says_why(tmp_path):
    (tmp_path / "old.doc").write_text("x")
    (tmp_path / "bad.docx").write_text("x")
    for name, why in (("old.doc", "doc files"), ("bad.docx", "damaged"), ("gone.txt", "isn't there")):
        with pytest.raises(ActionError, match=why):
            file_text(str(tmp_path / name))


# ---------- being asked ----------
BOOK = [("page 1", "Cells\nThe cell is the smallest unit of life there is anywhere. Every living thing is made of at least one of them.\n\nPlant cells have a wall. Animal cells do not have one."),
        ("page 2", "Energy\nMitochondria release energy from glucose and oxygen. They are found in nearly every cell of the body.\n\nMuscle cells have many of them."),
        ("page 3", "Transport\nSubstances move in and out by diffusion. Osmosis is the same thing for water.\n\nActive transport needs energy.")]


class Clock:
    now = 1_000_000.0

    def __call__(self):
        return self.now


class Front:
    def __init__(self, found=None, error=""):
        self.found, self.error = found, error

    def look(self):
        if self.error:
            raise ActionError(self.error)
        return self.found


def aloud(tmp_path, found=Found("Cell biology", "pdf", "c:/cells.pdf", BOOK), **kw):
    return Aloud(tmp_path / "reading", front=Front(found), clock=kw.pop("clock", Clock()), **kw)


def now(a):
    return a.book.lines[a.book.at].text


@pytest.mark.parametrize("said", ["read this page to me", "Read me this article.", "read this PDF out loud", "Hey Jarvis, could you read the whole page to me please?", "read what's open", "read me this", "read this"])
def test_what_is_open_is_read(tmp_path, said):
    a = aloud(tmp_path)
    got = a.handle(said) or a.this(said)
    assert a.on and got.startswith("Cell biology.")


@pytest.mark.parametrize("said", [
    "read my email", "read me my unread emails", "read the email from Omar to me", "what does this mean", "pause", "next", "continue", "faster", "go back", "skip", "read me a story",
    "read the weather", "read me my calendar", "read this page and email it to Omar", "how much is left", "say that again", "read about volcanoes", "read what I copied",
    "carry on with the email", "start over", "where are we", "read back the message", "stop"])
def test_what_is_not_about_reading(tmp_path, said):
    a = aloud(tmp_path)
    assert a.handle(said) is None and a.this(said) is None and not a.on


def test_steering(tmp_path):
    a = aloud(tmp_path)
    a.handle("read this page to me")
    assert now(a) == "Cells"
    a.handle("skip this")
    assert now(a).startswith("The cell")
    a.handle("next page")
    assert now(a) == "Energy"
    assert a.handle("go to page 3") == "Page 3." and now(a) == "Transport"
    a.handle("go back two paragraphs")
    assert now(a).startswith("Mitochondria")
    a.handle("skip ahead two sentences")
    assert now(a).startswith("Muscle")
    a.handle("say that again")
    assert now(a).startswith("They are found")
    assert a.handle("jump to transport") == "" and now(a) == "Transport"
    a.handle("from the top")
    assert a.book.at == 0
    assert "up to page 3" in a.handle("go to page 40") and a.on and a.book.at == 0
    assert a.handle("pause") == "Paused." and not a.on
    assert a.handle("next") is None and a.handle("faster") is not None  # "next" is the song once he has stopped
    assert a.handle("carry on") == "" and a.on
    assert "to go" in a.handle("how much is left?")


def test_speed_is_kept(tmp_path):
    a = aloud(tmp_path)
    a.handle("read this page to me")
    a.handle("faster")
    a.handle("a bit faster")
    assert a.pace == pytest.approx(1.15 ** 2)
    assert aloud(tmp_path).pace == pytest.approx(1.15 ** 2, abs=0.01)
    for _ in range(9):
        said = a.handle("read faster")
    assert a.pace == 1.7 and "fast as I go" in said
    a.handle("normal speed")
    assert a.pace == 1.0
    a.handle("slow down")
    assert a.pace < 1


def test_the_next_day(tmp_path):
    clock = Clock()
    a = aloud(tmp_path, clock=clock)
    a.handle("read this page to me")
    a.handle("go to page 2")
    a.book.at += 2
    a.pause()
    clock.now += 80_000
    later = aloud(tmp_path, clock=clock)
    assert later.handle("carry on") is None  # on its own that may be about anything
    assert later.handle("where were we?") == "We were on page 2 of Cell biology."
    assert later.on and now(later).startswith("Mitochondria")  # from the start of the paragraph
    named = aloud(tmp_path, clock=clock)
    assert "page 2" in named.handle("carry on reading the cell biology booklet".replace(" booklet", ""))


def test_reading_the_same_thing_again_goes_on_from_there(tmp_path):
    long = [("page 1", "\n\n".join(f"Paragraph {i} says something about cells and how they work together." for i in range(40)))]
    a = aloud(tmp_path, Found("Long", "pdf", "k", long))
    a.handle("read this page to me")
    a.book.at = 30
    a.pause()
    b = aloud(tmp_path, Found("Long", "pdf", "k", [("page 1", "A new start was added to this one.\n\n" + long[0][1])]))
    assert b.handle("read this page to me").startswith("Back to Long") and "Paragraph 30 " in now(b)
    c = aloud(tmp_path, Found("Long", "pdf", "k", long))
    c.handle("read this page to me from the start")
    assert c.book.at == 0


def test_a_damaged_memory_is_not_the_end(tmp_path):
    a = aloud(tmp_path)
    a.handle("read this page to me")
    (tmp_path / "reading" / "places.json").write_text("{nonsense")
    assert aloud(tmp_path).handle("where were we reading") is None
    assert "weren't in the middle" in aloud(tmp_path).handle("carry on reading")


def test_only_the_last_few_are_kept(tmp_path):
    clock = Clock()
    for i in range(16):
        clock.now += 10
        aloud(tmp_path, Found(f"Text {i}", "pdf", str(i), BOOK), clock=clock).handle("read this page to me")
    assert len(list((tmp_path / "reading").glob("*.json"))) == 13


def test_what_can_not_be_read(tmp_path):
    a = aloud(tmp_path, Found("Arabic", "page", "k", [("", "هذه صفحة باللغة العربية وليست بالإنجليزية")]))
    assert "isn't in English" in a.handle("read this page to me") and not a.on
    a = aloud(tmp_path, None)
    assert "Highlight" in a.handle("read this page to me") and a.this("read this") is None
    a = Aloud(tmp_path, front=Front(error="That is a scan."))
    assert a.handle("read this pdf") == "That is a scan."
    a = aloud(tmp_path)
    a.voice = lambda: False
    assert "voice is off" in a.handle("read this page to me") and not a.on


# ---------- reading ----------
class Voice(StreamingSpeaker):
    """Plays into nothing. after: {the start of a line: what happens as it starts}."""

    def __init__(self, after=None):
        super().__init__()
        self.said, self.paces, self.after = [], [], after or {}

    def synth(self, sentence, pace=1.0):
        self.paces.append(pace)
        return np.zeros(10, dtype=np.float32)

    def _play(self, q, left, began=None):
        while not self._stop.is_set():
            item = q.get()
            if item is None:
                return
            self.said.append(str(item[0]))
            self.now_saying = item[0]
            if began:
                began(item[0])
            do = self.after.pop(next((k for k in self.after if item[0].startswith(k)), None), None)
            if do:
                do()


def narrator(tmp_path, after=None, wrap=lambda v: v):
    a, v = aloud(tmp_path), Voice(after)
    a.handle("read this page to me")
    return a, v, Narrator(a, wrap(v), [])


def test_everything_is_read_once_and_in_order(tmp_path):
    a, v, n = narrator(tmp_path)
    a.pace = 1.3
    n.run()
    assert v.said == [pronounce(x.text) for x in a.book.lines] + ["That's the end of Cell biology, sir."]
    assert not a.on and a.book.done and v.paces[0] == 1.3 and v.paces[-1] == 1.0
    assert a.handle("where were we") is None or not a.on


def test_cut_in_on_he_goes_on_from_that_sentence(tmp_path):
    a, v, n = narrator(tmp_path)
    v.after["Mitochondria"] = v.interrupt
    n.run()
    assert a.on and now(a).startswith("Mitochondria")
    v.resume()
    n.run()
    assert [s for s in v.said if s.startswith("Mito")] == ["Mitochondria release energy from glucose and oxygen."] * 2


def test_anything_else_he_says_goes_first(tmp_path):
    a, v, n = narrator(tmp_path)
    ready, done = threading.Event(), threading.Event()

    def timer():
        ready.wait(5)
        with n.floor():
            v.said.append("TIMER")
            time.sleep(0.1)
        done.set()
    threading.Thread(target=timer).start()
    v.after["Plant"] = lambda: (ready.set(), v._stop.wait(5))
    n.run()
    assert done.is_set() and a.book.done
    at = v.said.index("TIMER")
    assert v.said[at - 1] == v.said[at + 1] == "Plant cells have a wall."


def test_a_pause_stops_it_and_muting_pauses(tmp_path):
    a, v, n = narrator(tmp_path)
    v.after["Plant"] = lambda: (a.pause(), v.interrupt())
    n.run()
    assert not a.on and now(a).startswith("Plant")
    v.resume()
    a.handle("carry on")
    heard = [True]
    a.voice = lambda: heard[0]
    v.after["Energy"] = lambda: heard.clear() or heard.append(False)
    n.run()
    assert not a.on and not a.book.done and a.book.at >= 5


def test_only_one_thread_reads(tmp_path):
    a, v, n = narrator(tmp_path)
    v.after["Plant"] = lambda: Narrator.run(n)  # returns at once
    n.run()
    assert v.said.count("Plant cells have a wall.") == 1


# ---------- all together ----------
def jarvis(tmp_path, *replies, found=Found("Cell biology", "pdf", "c:/cells.pdf", BOOK), desk=None, folder=None):
    cfg = load_config()
    cfg.router["mode"] = "rules"
    model = Model(*replies)
    files = Files(Index([folder]), opener=lambda p: None, reveal=lambda p: None) if folder else None
    brain = Brain(cfg, ask=model, actions=ActionRunner(FakePC(), FakeOutlook(), settle_seconds=0), files=files)
    brain.selection = Selection(desk or FakeDesk())
    brain.use_aloud(aloud(tmp_path, found, files=files))
    v = Voice()
    brain.narrator = Narrator(brain.aloud, v, brain.history)
    return brain, model, v


def test_a_question_in_the_middle_is_answered_and_then_he_reads_on(tmp_path):
    brain, model, v = jarvis(tmp_path, "It is what cells run on, sir.")
    jmain.respond(brain, v, "read this page to me")
    v.after["Mitochondria"] = v.interrupt
    brain.narrator.run()
    v.resume()
    jmain.respond(brain, v, "What does that mean?")
    assert "Mitochondria release energy" in model.prompts[0] and "Cell biology" in model.prompts[0] and brain.aloud.on
    brain.narrator.run()
    at = v.said.index("It is what cells run on, sir.")
    assert v.said[at + 1] in ("Back to it.", "Carrying on.", "Where were we.", "Now, as I was saying.") and v.said[at + 2].startswith("Mitochondria")
    assert brain.aloud.book.done


def test_what_does_this_mean_is_about_what_he_reads_not_the_highlight(tmp_path):
    desk = FakeDesk("something highlighted")
    brain, model, v = jarvis(tmp_path, "It means energy.", desk=desk)
    brain.instant("read this page to me")
    assert brain.instant("what does this mean?") is None
    brain.answer("what does this mean?", brain.local_route("what does this mean?"))
    assert "something highlighted" not in model.prompts[0] and "You are reading" in model.prompts[0]


def test_read_this_takes_the_highlight_first(tmp_path):
    brain, _, _ = jarvis(tmp_path, desk=FakeDesk("Only this bit."))
    assert brain.instant("read this to me").text == "Only this bit." and not brain.aloud.on
    brain, _, _ = jarvis(tmp_path, desk=FakeDesk("This sentence is highlighted. " * 40))
    assert "highlighted part of Essay" in brain.instant("read this to me").text and brain.aloud.on
    brain, _, _ = jarvis(tmp_path)
    assert brain.instant("read this to me").text.startswith("Cell biology") and brain.aloud.on


def test_a_file_is_found_and_read(tmp_path):
    folder = tmp_path / "Downloads"
    folder.mkdir()
    for name in ("Macbeth essay.txt", "Volcano report 1.txt", "Volcano report 2.txt"):
        (folder / name).write_text(f"This is the {name[:-4]}. It is not long.")
    (folder / "Macbeth.mp3").write_text("x")
    brain, _, _ = jarvis(tmp_path, folder=folder)
    assert brain.instant("read me my Macbeth essay").text.startswith("Macbeth essay") and brain.aloud.on
    brain.aloud.pause()
    asked = brain.instant("read the volcano report to me").text
    assert "Which one?" in asked and not brain.aloud.on
    assert brain.instant("the second one").text.startswith("Volcano report") and brain.aloud.on
    assert brain.aloud.book.lines[0].text.startswith("This is the Volcano")
    brain.aloud.pause()
    for said in ("read me the riot act", "read me the last one", "read that back to me", "read them to me", "read me the lyrics"):
        assert brain.instant(said) is None, said
    assert brain.instant("read me the rest").text == "" and brain.aloud.on


def test_stop_keeps_the_place_and_music_stops_him(tmp_path):
    brain, _, v = jarvis(tmp_path)
    jmain.respond(brain, v, "read this page to me")
    assert jmain.handle_command("stop", "stop", brain, v) and not brain.aloud.on
    brain.instant("carry on reading")
    jmain._give_way(brain, {"reply": "Playing it.", "steps": [{"tool": "play_music", "target": "x"}]})
    assert not brain.aloud.on


def test_the_planner_can_start_it(tmp_path):
    brain, model, _ = jarvis(tmp_path, plan(act("read_aloud", "this"), say=""))
    from jarvis.router import Decision

    reply = brain.answer("I'd rather listen to this thing than look at it", Decision("pc", "test"))
    assert "read_aloud" in model.prompts[0] and "Cell biology" in reply.text and brain.aloud.on


def test_the_place_is_shown_and_a_closed_card_stays_closed(tmp_path):
    bus = EventBus()
    stage = Stage(bus)
    a = aloud(tmp_path)
    a.show = stage.reading
    a.handle("read this page to me")
    v = Voice()
    seen = []
    bus.taps.append(lambda e, d: seen.append(d["text"]) if e == "partial" else None)
    card = lambda: next(y["text"] for r in stage.card["rows"] for y in r["lines"] if y["now"])
    v.after["Plant"] = lambda: (seen.append(card()), stage.hide("card"))
    Narrator(a, HudSpeaker(v, bus)).run()
    assert "Plant cells have a wall." in seen and "card" not in stage.open and stage.card["side"] == "Finished, page 3"
    assert stage.card["private"] and stage.card["progress"] == 100 and len(stage.cards) == 1


def test_in_the_voice_loop(monkeypatch, tmp_path):
    """Asked for by voice, cut in on with a cough and then with a question, and read to the end."""
    import test_voice_loop as loop

    class Speaker(loop.Voice):
        def say(self, text, began=None, pace=1.0):
            for s in ([text] if isinstance(text, str) else text):
                if self.last_interrupted:
                    return
                if began:
                    began(s)
                super().say(str(s))
            if self.next_cut and began and self.last_interrupted:
                self.cut_at = self.next_cut.pop(0)
        next_cut = ["Muscle"]

        def interrupt(self):
            self.last_interrupted = True
    monkeypatch.setattr(loop, "Voice", Speaker)
    real = jmain.Brain if hasattr(jmain, "Brain") else Brain

    def make(*a, **k):
        brain = real(*a, **k)
        brain.use_aloud(aloud(tmp_path))
        return brain
    monkeypatch.setattr(loop, "Brain", make)
    run = jmain.run_voice
    monkeypatch.setattr(jmain, "run_voice", lambda brain, sp, *a, **k: (setattr(brain, "narrator", Narrator(brain.aloud, sp, brain.history)), run(brain, sp, *a, **k)))
    said, _, brain = loop.talk(monkeypatch, ["read this page to me", "", loop.Q, None], cut_at="Plant cells", one_breath=[True])
    assert brain.aloud.book.done
    plants = [i for i, s in enumerate(said) if s.startswith("Plant cells")]
    assert len(plants) == 2 and plants[1] == plants[0] + 1  # the cough
    at = said.index(loop.ANSWER)
    assert said[at - 1].startswith("Muscle") and said[at + 2].startswith("Muscle")
    assert any(s.startswith("That's the end") for s in said)


def test_how_long():
    assert 50 < seconds(lines_of([("", "word " * 180)], "text")) < 80


def test_a_speaker_that_goes_away_keeps_the_place(tmp_path):
    a, v, n = narrator(tmp_path)

    def unplugged():
        raise OSError("the headset is gone")
    v.after["Mitochondria"] = unplugged
    play, v._new_devices = v._play, lambda: False

    def gone(q, left, began=None):
        if any(s.startswith("Mito") for s in v.said):
            raise OSError("no output device")
        play(q, left, began)
    v._play = gone
    n.run()
    assert v.lost and not a.on and not a.book.done and now(a).startswith("Mitochondria")


def test_a_file_with_a_hash_in_its_name_is_found_in_the_address_bar():
    assert local_file("file:///C:/Users/me/Essay%20%232.pdf#page=3") == "C:\\Users\\me\\Essay #2.pdf"
    assert local_file("C:/Users/me/Essay %232.pdf") == "C:\\Users\\me\\Essay #2.pdf"
