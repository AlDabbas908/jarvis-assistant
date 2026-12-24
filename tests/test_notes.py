from pathlib import Path

from jarvis.main import make_context
from jarvis.config import load_config
from jarvis.notes import Notes, extract_names

ROOT = Path(__file__).resolve().parents[1]


def test_names_come_from_the_start_of_each_bullet():
    text = """# Teachers
- Ms Zainab Haddad - Chemistry, strict about deadlines
- Mr O'Connell (Maths)
- Siobhan: best friend, spelt the Irish way
* Qasr Al-Hosn, the old fort
- the gym on Fridays
"""
    assert extract_names(text) == ["Ms Zainab Haddad", "Mr O'Connell", "Siobhan", "Qasr Al-Hosn"]


def test_empty_template_gives_nothing(tmp_path):
    notes = Notes(tmp_path / "notes.md", template=ROOT / "notes.example.md")
    assert (tmp_path / "notes.md").exists()  # copied from the template on first run
    assert notes.text() == "" and notes.hotwords() is None


def test_notes_reach_the_prompt_and_reload_when_edited(tmp_path):
    path = tmp_path / "notes.md"
    path.write_text("# Friends\n- Siobhan - plays padel\n", encoding="utf-8")
    notes = Notes(path)
    ctx = make_context(None, notes)
    assert "Siobhan - plays padel" in ctx() and notes.hotwords() == "Siobhan"
    import os, time
    path.write_text("# Friends\n- Siobhan\n- Niamh\n", encoding="utf-8")
    os.utime(path, (time.time() + 5, time.time() + 5))
    assert notes.hotwords() == "Siobhan, Niamh"


def test_notes_are_never_committed():
    assert "notes.md" in (ROOT / ".gitignore").read_text().split()


from jarvis.notes import add_note, correct_names, parse_remember

NAMES = ["Ms Dina AbuTaleb", "Ms Zainab Haddad", "Mr O'Connell", "Qasr Al-Hosn"]


def test_misheard_names_are_fixed():
    assert correct_names("Ask Ms Hadad about the lab.", NAMES) == "Ask Ms Haddad about the lab."
    assert correct_names("Text Zaynab that I'm late", NAMES) == "Text Zainab that I'm late"
    assert correct_names("Tell Miss Abu Talleb I finished", NAMES) == "Tell Ms AbuTaleb I finished"
    assert correct_names("What did Dinah say?", NAMES) == "What did Dina say?"
    assert correct_names("Email Ms Dena tonight", NAMES) == "Email Ms Dina tonight"
    assert correct_names("Meet me at Qasr al Hosn", NAMES) == "Meet me at Qasr Al-Hosn"


def test_ordinary_words_are_left_alone():
    for text in ["I need a ruler for maths", "What time is it?", "There is Sam", "Haddad, Dina and Zainab"]:
        assert correct_names(text, NAMES) == text
    assert correct_names("Ask Ms Hadad", NAMES, threshold=0) == "Ask Ms Hadad"  # switched off


def test_remember_commands_are_understood():
    assert parse_remember("remember that Mr Haddad is my physics teacher") == ("Teachers", "Mr Haddad", "physics teacher")
    assert parse_remember("Jarvis, remember my best friend is zaid.") == ("Friends and family", "Zaid", "best friend")
    assert parse_remember("remember that Lina's my cousin") == ("Friends and family", "Lina", "cousin")
    assert parse_remember("remember that Abdoun is the area I live in") == ("Places", "Abdoun", "the area I live in")
    assert parse_remember("remember that I hate mornings") == ("About me", None, "I hate mornings")
    assert parse_remember("remember that the exam is on 5 May") == ("Other things Jarvis should know", None, "The exam is on 5 May")
    for text in ["remember to buy milk", "do you remember Zaid", "remember when we went to Aqaba", "what's my teacher's name"]:
        assert parse_remember(text) is None


def test_notes_land_under_the_right_heading(tmp_path):
    path = tmp_path / "notes.md"
    notes = Notes(path, template=ROOT / "notes.example.md")
    assert notes.remember("remember that Mr Haddad is my physics teacher")
    assert notes.remember("remember that Ms Dina is my economics teacher")
    assert notes.remember("remember that Mr Haddad is strict about lab reports")
    assert notes.remember("remember that I'm in year 12")
    raw = path.read_text(encoding="utf-8")
    teachers = raw.split("# Teachers")[1].split("#")[0]
    assert "- Mr Haddad - physics teacher; strict about lab reports" in teachers
    assert "- Ms Dina - economics teacher" in teachers
    assert "I'm in year 12." in raw.split("# About me")[1].split("#")[0]
    assert notes.names() == ["Mr Haddad", "Ms Dina"] and notes.hotwords() == "Haddad, Dina"
    add_note(path, "Pets", "Biscuit", "the cat")  # a heading that isn't there yet
    assert path.read_text(encoding="utf-8").rstrip().endswith("# Pets\n\n- Biscuit - the cat")


def test_a_full_disk_half_way_loses_no_notes(tmp_path, monkeypatch):
    path = tmp_path / "notes.md"
    notes = Notes(path)
    notes.remember("remember that Mr Haddad is my physics teacher")
    had = path.read_text(encoding="utf-8")

    def full(self, text, **kw):
        self.write_bytes(text.encode()[:10])
        raise OSError(28, "No space left on device")
    monkeypatch.setattr(Path, "write_text", full)
    for change in (lambda: notes.remember("remember that I'm in year 12"), lambda: notes.remember("remember that Mr Haddad is strict"),
                   lambda: notes.set_signature("Sam Smith"), lambda: notes.put("")):
        try:
            change()
        except OSError:
            pass
        assert path.read_text(encoding="utf-8") == had


def test_brain_saves_notes_without_calling_chatgpt(tmp_path):
    from jarvis.brain import Brain

    calls = []
    notes = Notes(tmp_path / "notes.md")
    brain = Brain(load_config(), ask=lambda *a, **k: calls.append(a) or "x", notes=notes)
    reply = brain.instant("Remember that Zainab is my chemistry teacher.")
    assert reply and reply.decision.route == "notes" and "Zainab" in reply.spoken and calls == []
    assert "- Zainab - chemistry teacher" in (tmp_path / "notes.md").read_text(encoding="utf-8")
    assert notes.fix("Ask Zaynab") == "Ask Zainab"


def test_only_the_configured_name_is_used():
    from jarvis.brain import Brain

    cfg = load_config()
    cfg.raw["user_real_name"] = "Mohammed"
    prompt = Brain(cfg, ask=lambda *a, **k: "x").build_prompt("hi")
    assert "The user's name is Mohammed. Never call them by any other name" in prompt


def test_ordinary_words_and_places_are_not_turned_into_people(tmp_path):
    names = ["Maribel Haddad", "Hourani Saleh", "Ahmad Odeh", "Dina AbuTaleb"]
    assert correct_names("I watched Marvel films", names) == "I watched Marvel films"
    assert correct_names("What's the weather in Amman", names) == "What's the weather in Amman"
    names2 = names + ["Ahmad Almasri", "Sami Abu Ali"]
    assert correct_names("Is Ramadan in February", names2) == "Is Ramadan in February"
    assert correct_names("Amman on Monday", names2) == "Amman on Monday"
    assert correct_names("Text Sami abu Aly", names2) == "Text Sami Abu Ali"
    assert correct_names("Call Ahmed tonight", names) == "Call Ahmad tonight"  # same name, other spelling
    assert correct_names("Text Mrs Dena now", names) == "Text Mrs Dina now"
    path = tmp_path / "notes.md"
    path.write_text("# Friends\n- Petar Ivanov\n\n# Words to leave alone\nPetra, Gaza\n", encoding="utf-8")
    notes = Notes(path)
    assert notes.names() == ["Petar Ivanov"] and "Petra" not in notes.text()
    assert notes.fix("We went to Petra with Petar") == "We went to Petra with Petar"


def test_hotwords_fit_many_people_and_dates_are_not_names(tmp_path):
    path = tmp_path / "notes.md"
    people = "\n".join(f"- Student{i} Family{i % 40}" for i in range(120))
    path.write_text("# Teachers\n- Mr Tamer Yaseen - IB teacher\n- Mrs Salma Yaseen\n- July 5 - mock exams\n\n# Classmates\n" + people, encoding="utf-8")
    notes = Notes(path)
    hot = notes.hotwords()
    assert hot.startswith("Tamer, Yaseen, Salma, Student0, Family0")  # teachers first, no titles or repeats
    assert "July" not in notes.names() and len(hot) <= 600
    assert correct_names("Exams start in July", notes.names() + ["Julie Haddad"]) == "Exams start in July"
