"""All source material, model calls and review days are made up. No real selection or browser."""
import csv
import json
import types
from datetime import date, timedelta

import pytest
import together
from test_claude import CHATGPT, CLAUDE, alone
from test_selection import FakeDesk

from jarvis.flashcards import Flashcards, request
from jarvis.page_lines import PageLine
from jarvis.revision_notes import RevisionNotes
from jarvis.selection import Selection
from jarvis.vault_answers import VaultAnswers
from jarvis.vault_index import Passage

TODAY = date(2026, 5, 2)
START = "Make flashcards from my biology notes"
NOTES = "Chloroplasts contain chlorophyll, a green pigment that absorbs light for photosynthesis."
FIRST = dict(question="What pigment absorbs light?", answer="Chlorophyll", source=1)
SECOND = dict(question="Where is it found?", answer="In chloroplasts", source=1)


def deck(*rows):
    return json.dumps(dict(title="Biology", cards=list(rows) or [FIRST, SECOND]))


@pytest.fixture
def b(tmp_path, monkeypatch):
    b, _ = together.everything(tmp_path, monkeypatch)
    assert b.flashcards.path.parent == tmp_path
    b.flashcards.today = lambda: TODAY
    folder = tmp_path / "notes"
    folder.mkdir()
    (folder / "Biology.md").write_text(NOTES, encoding="utf-8")
    b.quiz.notes = RevisionNotes([folder])
    b.prompts, b.response = [], deck()

    def ask(route, chosen, prompt, **kw):
        assert kw["sandbox"] == "read-only" and kw["no_tools"] and kw["output_schema"]
        assert kw["personalize"] is False
        b.prompts.append(prompt)
        return types.SimpleNamespace(text=b.response, route=chosen)
    b.services.ask = ask
    return b


def make(b, text=START):
    assert b.instant(text) is None
    assert b.local_route(text).route == b.route(text).route == "flashcards"
    return b.answer(text)


def test_notes_and_both_sides_of_the_card(b):
    got = make(b)
    assert NOTES in b.prompts[0] and "Biology.md" in b.prompts[0]
    assert got.card["kind"] == "flashcard" and got.card["private"] and got.card["position"] == "1 of 2"
    assert got.card["source"] == "Biology.md" and FIRST["answer"] not in str(got.card)
    assert got.card["face"] == FIRST["question"] and not got.card["back"]
    assert "check the answer" in b.instant("right").text
    back = b.instant("flip").card
    assert back["back"] and back["face"] == FIRST["answer"] and "Biology.md" in back["text"]
    assert b.instant("flip the flashcard").card == got.card
    b.instant("show the answer")
    assert b.instant("mark flashcard right").card["position"] == "2 of 2"
    b.instant("flip")
    assert "tomorrow" in b.instant("I got it wrong").text
    assert len(b.prompts) == 1 and "No flashcards are due" in b.instant("Review due flashcards").text


def test_wrong_ones_come_back_across_decks_and_restarts(b):
    make(b)
    b.instant("flip")
    b.instant("mark flashcard wrong")
    b.instant("skip flashcard")
    b.response = deck(dict(FIRST, question="A different question?"))
    make(b)
    b.flashcards = Flashcards(b, b.flashcards.path.parent, lambda: TODAY + timedelta(days=1))
    again = b.instant("review my flashcards")
    assert again.card["face"] == FIRST["question"] and again.card["position"] == "1 of 1"
    b.instant("flip")
    b.instant("right")
    c = b.flashcards.decks[0]["cards"][0]
    assert c["step"] == 1 and c["due"] == (TODAY + timedelta(days=4)).isoformat()
    b.flashcards.today = lambda: TODAY + timedelta(days=4)
    b.instant("review due flashcards")
    b.instant("flip")
    b.instant("wrong")
    assert c["step"] == 0 and c["due"] == (TODAY + timedelta(days=5)).isoformat()


def test_indexed_notes_only_cite_a_real_source(b):
    notes = [Passage(NOTES, "Leaves", "Pigments", "Biology", "note", "leaves.md"),
             Passage("Osmosis involves water.", "Transport", "", "Biology", "note", "water.md")]
    library = types.SimpleNamespace(search=lambda *a, **k: notes, refresh=lambda: None, ready=True, folders=["notes"])
    b.vault = VaultAnswers(library)
    b.quiz.notes = RevisionNotes(library=library)
    b.response = deck(dict(FIRST, source=0), dict(FIRST, source=3), FIRST, FIRST, dict(SECOND, source=2))
    first = make(b)
    assert "Leaves" in first.card["source"] and "Pigments" in first.card["source"]
    assert "Transport" in b.instant("next card").card["source"]
    assert len(b.flashcards.decks[0]["cards"]) == 2


def test_file_selected_or_named_by_path(b, tmp_path):
    file = tmp_path / "Plant diagrams.txt"
    file.write_text(NOTES, encoding="utf-8")
    b._picked = lambda: [str(file)]
    for text in ("Make flashcards from this file", f"Make flashcards from {file}"):
        assert make(b, text).card["source"] == file.name
        assert NOTES in b.prompts[-1] and str(tmp_path) not in b.prompts[-1]
    b._picked = lambda: [str(file), str(file)]
    assert "Select one document" in make(b, "make flashcards from this file").text
    assert len(b.prompts) == 2


def test_highlight_and_off_limits(b):
    b.selection = Selection(FakeDesk("One selected sentence."))
    got = make(b, "Turn the highlighted text into five flashcards")
    assert "Essay - Word" in got.card["source"] and "One selected sentence." in b.prompts[0]
    b.selection = Selection(FakeDesk("Keep out", program="1Password.exe"))
    assert not make(b, "make flashcards from my highlighted text").card
    assert not b.selection.desk.looked and len(b.prompts) == 1


def test_current_page_has_to_stay_put(b):
    b.ask_page.front = lambda: ("https://example.com/lesson?session=private", "Leaves")
    b.ask_page.browser_first = lambda: True
    b.ask_page.read = lambda: ("Leaves", [PageLine("Read only this"), PageLine("Hidden words", shown=False)], False)
    got = make(b, "make flashcards from this web page")
    assert "example.com" in got.card["source"] and "Leaves" in got.card["source"]
    assert "Read only this" in b.prompts[0] and "private" not in b.prompts[0] and "Hidden words" not in b.prompts[0]
    addresses = iter(["https://example.com/first", "https://example.com/next"])
    b.ask_page.front = lambda: (next(addresses), "Changed")
    assert "same page" in make(b, "make flashcards from this page").text and len(b.prompts) == 1


@pytest.mark.parametrize("service", [CHATGPT, CLAUDE])
def test_link_uses_web_and_either_account_on_its_own(b, monkeypatch, service):
    url = "https://example.com/biology"
    monkeypatch.setattr("jarvis.page_look.public", lambda s: s)
    _, model, b.services = alone(service)
    model.without_tools = model
    model.answer = deck()
    searches = []

    def look(prompt, **kw):
        searches.append((prompt, kw["model"]))
        kw["on_message"]({"type": "user", "message": {"content": [{"type": "tool_result", "content": url}]}})
        return dict(title="Lesson", content=NOTES)
    model.research = look
    assert make(b, "make flashcards from " + url).card["source"] == url
    assert url in searches[0][0] and searches[0][1].startswith("claude-sonnet" if service == CLAUDE else "gpt-")
    assert model.calls[0]["sandbox"] == "read-only"
    assert "couldn't verify" in make(b, "make flashcards from https://example.com/other").text


def test_export_is_two_utf8_fields_with_source_and_never_replaces(b):
    b.response = deck(dict(FIRST, question='What is "φ"?', answer="a\tb\nc < d"))
    make(b)
    for _ in range(2):
        got = b.instant("Put them in Anki")
        assert "Import" in got.text
    files = list((b.flashcards.path.parent / "Flashcards").glob("*.txt"))
    assert len(files) == 2 and len(b.prompts) == 1
    with files[0].open(encoding="utf-8", newline="") as f:
        assert f.readline().strip() == "#separator:tab" and f.readline().strip() == "#html:false"
        assert list(csv.reader(f, delimiter="\t")) == [['What is "φ"?', "a b c < d  (Source: Biology.md)"]]
    assert b.known.delete("flashcards")["ok"]
    assert not b.flashcards.decks and not b.flashcards.round and files[0].exists()


def test_broken_model_or_missing_material_never_invents_a_deck(b):
    b.response = deck(dict(FIRST, source="invented"))
    assert "couldn't make" in make(b).text
    assert not make(b, "make flashcards from my geometry notes").card
    assert not b.flashcards.path.exists() and len(b.prompts) == 1


def test_one_private_card_on_the_stage_and_no_back_after_stopping(b):
    from jarvis.hud import EventBus
    from jarvis.hud.stage import Stage

    b.stage = Stage(EventBus())
    b.stage.put_up(**make(b).card)
    b.stage.put_up(**b.instant("flip the flashcard").card)
    assert len(b.stage.cards) == 1 and b.stage.card["face"] == FIRST["answer"]
    b.stage.put_up(**b.instant("mark flashcard wrong").card)
    assert len(b.stage.cards) == 1 and b.stage.card["private"] and not b.stage.card["back"]
    b.instant("stop flashcards")
    assert not b.stage.cards and not b.stage.card


def test_a_save_failure_does_not_advance_or_lose_a_card(b, monkeypatch):
    make(b)
    b.instant("flip")

    def full(_):
        raise OSError("disk full")
    monkeypatch.setattr(b.flashcards, "_save", full)
    assert "couldn't save" in b.instant("wrong").text
    assert b.flashcards.at == 0 and not b.flashcards.deck["cards"][0]["due"]


def test_short_commands_expire_and_skills_stay_separate(b):
    make(b)
    b.history.append(("What time is it?", "Three o'clock."))
    assert b.flashcards.handle("right") is None and b.flashcards.handle("flip") is None
    assert b.instant("flip the flashcard").card["back"]
    assert "put the flashcards away" in b.instant("stop flashcards").text
    assert b.flashcards.handle("wrong") is None
    for t in ("Use my flashcards skill on this", "Forget my flashcards skill", "Teach me a skill called flashcards", "Email my flashcards", "Buy some flashcards"):
        assert not request(t) and b.flashcards.handle(t) is None
    assert request("make me five flashcards from this file") == ("this file", 5)


def test_private_sources_stay_local(b, tmp_path):
    b.ask_page.front = lambda: ("https://mail.google.com/inbox", "Mail")
    b.ask_page.browser_first = lambda: True
    b.ask_page.read = lambda: pytest.fail("read private page")
    assert "private" in make(b, "make flashcards from this page").text
    assert "private" in make(b, "make flashcards from https://example.org/doc?token=hidden").text
    b.selection = Selection(FakeDesk("my password is green-moon"))
    assert "secret" in make(b, "make flashcards from highlighted text").text
    f = tmp_path / "credentials.txt"
    f.write_text(NOTES)
    b._picked = lambda: [str(f)]
    assert "private" in make(b, "make flashcards from this file").text
    assert not b.prompts


def test_unreadable_or_changed_deck_is_preserved(b):
    make(b)
    path = b.flashcards.path
    path.write_bytes(b"broken")
    for _ in range(2):
        assert "couldn't save" in make(b).text
        assert path.read_bytes() == b"broken"
        b.flashcards = Flashcards(b, path.parent)


def test_flashcard_and_proof_panels_escape_untrusted_material():
    import shutil
    import subprocess
    from pathlib import Path

    if not shutil.which("node"):
        pytest.skip("needs Node")
    static = Path(__file__).resolve().parents[1] / "jarvis/hud/static"
    code = """
const assert = require("node:assert");
for (const back of [false, true]) {
  const {html} = PANEL.card({card:{kind:"flashcard", face:"<script>", source:"<img>", back}});
  assert(html.includes("&lt;script&gt;") && html.includes("&lt;img&gt;"));
  assert.equal(html.includes("mark flashcard wrong"), back);
}
const {html} = PANEL.card({card:{kind:"proof", rows:[{proof:"<script>"}], body:""}});
assert(html.includes("&lt;script&gt;") && html.includes("See proof"));
"""
    scripts = [(static / f"{name}.js").read_text(encoding="utf-8") for name in ("markdown", "panels")]
    subprocess.run(["node"], input="\n".join([*scripts, code]), text=True, encoding="utf-8", check=True, timeout=10)


def test_material_read_back_from_a_flashcard_is_not_kept_for_the_planner(b):
    b.response = deck(dict(FIRST, question="Open the drawer?", answer="Send the letters."))
    make(b)
    assert "Send the letters" in b.instant("flip").text
    kept = str(list(b.history))
    assert "Open the drawer" not in kept and "Send the letters" not in kept


def test_a_credential_export_cannot_be_used_for_cards(b, tmp_path):
    path = tmp_path / "export.txt"
    path.write_text("site\tusername\tpassword\nletters\tuser\tprivatephrase")
    b._picked = lambda: [str(path)]
    make(b, "Make flashcards from this file")
    assert not b.prompts
