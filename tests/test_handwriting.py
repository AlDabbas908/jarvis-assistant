"""Typing up handwriting from photos on the phone. Every page and vault here is made up, and no model is real."""
import base64
import json
import types

import pytest
from test_phone import ask, jarvis, lines, words  # noqa: F401  (fixtures too)
from test_photo import Model, picture

from jarvis import handwriting as hw
from jarvis.vault_index import Library


def typed(markdown="## Forces\n$F = ma$ and ==torqe?==\n\n[[figure 1]]\n", subject="Physics", title="Forces", figures=((1, 1, 0.1, 0.5, 0.6, 0.9, "a free body diagram"),), **more):
    keys = ("n", "photo", "left", "top", "right", "bottom", "caption")
    return json.dumps({"readable": True, "why": "", "subject": subject, "title": title, "markdown": markdown, "figures": [dict(zip(keys, f)) for f in figures], **more})


@pytest.fixture
def him(jarvis, tmp_path):  # noqa: F811
    b = jarvis.brain
    shared = tmp_path / "Vaults"
    for name in ("Physics", "Maths"):
        (shared / name / ".obsidian").mkdir(parents=True)
    notes = b.handwriting
    notes.library = Library(tmp_path / "v.db", [shared], own=tmp_path / "own vaults")
    notes.library.refresh = lambda every=0: None
    notes.folder, notes.me = tmp_path / "Documents", "Sam"
    model, b.phone.stage = Model(b), b.stage

    def send(text, *photos):
        pics = [base64.b64encode(p).decode() for p in photos]
        code, got, _ = ask(b.phone, "POST", "/api/say", {"text": text, **({"photo": pics} if pics else {})}, **jarvis.key)
        assert code == 200
        return lines(got)
    return types.SimpleNamespace(brain=b, notes=notes, model=model, send=send, vaults=shared, docs=tmp_path / "Documents")


def card(got):
    return next((e["card"] for e in got if "card" in e), None)


def said(got):
    return words(got)[-1]


def saved(folder):
    return sorted(str(p.relative_to(folder)) for p in folder.rglob("*") if p.is_file())


def test_it_is_shown_first_and_saved_to_the_vault_only_on_a_yes(him):
    him.model.replies = [typed()]
    got = him.send("Type up my notes", picture())
    assert "Shall I save it to your Physics vault? Anyone who shares that vault will see it." in said(got) and "One word I couldn't read" in said(got)
    shown = card(got)
    assert shown["title"] == "Forces" and "$F = ma$" in shown["text"] and "Not saved yet" in shown["text"] and shown["figures"][0].startswith("data:image/jpeg;base64,")
    assert saved(him.vaults) == []
    assert said(him.send("yes")).startswith("Saved to your Physics vault, sir, as Sam - Forces.")
    assert saved(him.vaults / "Physics") == ["Attachments/Sam - Forces drawing 1.jpg", "Handwritten notes/Sam - Forces.md"]
    text = (him.vaults / "Physics" / "Handwritten notes" / "Sam - Forces.md").read_text(encoding="utf-8")
    assert "==torqe?==" in text and "![a free body diagram](../Attachments/Sam%20-%20Forces%20drawing%201.jpg)" in text and "[[figure" not in text


def test_no_means_nothing_is_saved_and_it_can_still_be_saved_later(him):
    him.model.replies = [typed()]
    him.send("Type up my notes", picture())
    assert "haven't saved it" in said(him.send("no"))
    assert saved(him.vaults) == [] and not him.docs.exists()
    assert "Shall I save it" in said(him.send("save those notes"))


def test_another_subject_or_kept_private_and_never_over_what_is_there(him):
    him.model.replies = [typed(), typed()]
    him.send("Type up my notes", picture())
    assert "to your Maths vault?" in said(him.send("put it in Maths instead"))
    assert said(him.send("keep it to myself")).endswith("Shall I save it to your Documents, under Maths?")
    him.send("yes")
    assert saved(him.docs) == ["Maths/Attachments/Forces drawing 1.jpg", "Maths/Forces.md"] and saved(him.vaults) == []
    him.send("Type up my notes", picture())
    him.send("keep it to myself")
    him.send("yes")
    him.model.replies = [typed()]
    him.send("Type up my notes", picture())
    him.send("keep it to myself")
    him.send("yes")
    assert "Physics/Forces.md" in saved(him.docs) and "Physics/Forces 2.md" in saved(him.docs)


def test_put_it_in_maths_means_the_notes_only_straight_after_the_question(him):
    him.model.replies = [typed()]
    him.send("Type up my notes", picture())
    assert him.notes.handle("put it in maths", him.notes.asked) == "ask"
    assert him.notes.handle("put it in maths", "It's half past four, sir.") == ""


def test_a_word_is_put_right_before_saving(him):
    him.model.replies = [typed(), typed(markdown="$F = ma$ and torque\n\n[[figure 1]]", figures=())]
    him.send("Type up my notes", picture())
    got = him.send("change torqe to torque")
    assert "couldn't read" not in said(got) and "torque" in card(got)["text"] and len(card(got)["figures"]) == 1
    assert "What you had:" in him.model.asked[-1][1]


def test_what_cannot_be_read_is_said_and_nothing_is_asked(him):
    him.model.replies = [typed(readable=False, why="That photo is too blurred to read, sir.")]
    got = him.send("Type up my notes", picture())
    assert said(got) == "That photo is too blurred to read, sir." and not him.brain.actions.pending


def test_a_bad_box_is_no_drawing_and_nothing_in_a_note_can_run_or_fetch():
    pages = [picture()]
    draft, _ = hw.read(typed(figures=((1, 1, 0.9, 0.5, 0.1, 0.9, "x"), (2, 7, 0, 0, 1, 1, "y"))), pages)
    assert not draft.figures and "[[figure" not in hw.body(draft, lambda n, f: "")
    text = hw.safe('<img src=http://x/p> ![a](http://x/p.png) ![[secret]] [go](obsidian://open) <% tp.x %> $a<b$\n```dataviewjs\ndv.x()\n```\n`= this.file`')
    assert "<img" not in text and "![" not in text and "](obsidian" not in text and "<%" not in text and "dataviewjs" not in text and "`=" not in text
    assert "$a< b$" in text


def test_asking_with_no_photo_says_how(him):
    assert "Photograph the pages" in said(him.send("can you type up my handwritten notes"))
