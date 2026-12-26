"""The speaking partner (partner.py): asking for him, what is a correction and what isn't, which voice says what, getting harder, the end, and what is kept."""
import json
import time
import types

import numpy as np
import pytest
from test_actions import FakeOutlook, FakePC
from test_quiz import Model, say

from jarvis import main as jmain
from jarvis.actions import ActionRunner
from jarvis.brain import Brain
from jarvis.config import load_config
from jarvis.partner import STEPS, Partner, Spoken, level_in, spoken_shape
from jarvis.voice_out import StreamingSpeaker


class Ears:
    ready = True

    def __init__(self):
        self.got = 0

    def get_ready(self):
        self.got += 1
        self.ready = True

    def _load(self):
        pass


class Hearing:
    def __init__(self):
        self.ears, self.asked, self.says = Ears(), [], "Hola"

    def write_down(self, audio, code):
        self.asked.append(code)
        return self.says


class Voice:
    ready = True

    def warm(self):
        pass

    def get_ready(self):
        self.ready = True


def notes(ease=3, **kw):
    return "[[notes]] " + json.dumps({"ease": ease, "topic": "", "used": [], "words": [], **kw})


def turn(line, fix="", tell="", ease=3, **kw):
    return "\n".join(filter(None, [f"[[fix]] {fix}" if fix else "", f"[[tell]] {tell}" if tell else "", f"[[say]] {line}", notes(ease, **kw)]))


def jarvis(tmp_path, *replies, on=()):
    cfg = load_config()
    cfg.router["mode"] = "rules"
    cfg.codex["workspace"] = str(tmp_path)
    cfg.raw["languages"] = {"speak": list(on)}
    model = Model(*replies)
    brain = Brain(cfg, ask=model, actions=ActionRunner(FakePC(), FakeOutlook(), settle_seconds=0))
    brain.partner.speaks.hearing, voices = Hearing(), {}
    brain.partner.speaks.voice_for = lambda tongue: voices.setdefault(tongue.code, Voice())
    return brain, model


def underway(tmp_path, *replies, asked="Practise Spanish with me", **kw):
    brain, model = jarvis(tmp_path, turn("¡Hola! ¿Cómo estás?"), *replies, **kw)
    said = say(brain, asked)
    assert said.endswith("¡Hola! ¿Cómo estás?") and brain.partner.on and brain.debating()
    return brain, model


# ---------- asking for it ----------
@pytest.mark.parametrize("said, code", [
    ("Practise Spanish with me", "es"), ("Practice my French", "fr"), ("Hey Jarvis, help me practise my German, I'm a beginner", "de"), ("Can we practise speaking Italian?", "it"),
    ("I want to practise my Arabic with you", "ar"), ("Help me improve my English", "en"), ("Let's have a conversation in Portuguese", "pt"), ("Can you be my Spanish speaking partner?", "es"),
    ("Be my language partner for Italian", "it"), ("Let's do some French conversation practice", "fr"), ("Practise ordering food in Spanish", "es"), ("Practise ordering in a restaurant in French with me", "fr"),
    ("Role play a job interview in German", "de"), ("Chat with me in Italian", "it"), ("Teach me some Portuguese", "pt"), ("Spanish practice", "es"), ("Give me a Spanish lesson", "es"),
    ("I'd like to brush up on my French before my trip", "fr"), ("Be my German tutor", "de"), ("Practise Mexican Spanish with me", "es"), ("Let's practise Turkish", "turkish")])
def test_he_is_asked_to_practise(tmp_path, said, code):
    brain, _ = jarvis(tmp_path)
    assert Partner.starts(said) and brain.partner._names(said) == code


@pytest.mark.parametrize("said", [
    "Help me practise my presentation", "Practise my Spanish presentation", "Help me with my Spanish homework", "Improve my English essay", "Work on my French IA", "Speak Spanish", "Talk to me in Spanish", "Speak to me in French",
    "Translate this into Spanish", "How do you say hello in Spanish?", "Interpret between English and Spanish", "Quiz me on Spanish", "Remind me to practise Spanish", "Message Omar that we should practise Spanish",
    "Play some Spanish music", "I have Spanish practice tomorrow", "What's Spanish for bill?", "Learn Spanish", "Open my Spanish notes", "Teach me Spanish history", "I practised Spanish yesterday", "Practise my talk in French"])
def test_other_things_are_left_alone(said):
    assert not Partner.starts(said)




def test_he_asks_which_language_and_takes_the_answer(tmp_path):
    brain, model = jarvis(tmp_path, turn("Bonjour ! Ça va ?"))
    assert say(brain, "Be my speaking partner") == "Gladly, sir. Which language?" and not model.prompts
    assert say(brain, "French please").endswith("Bonjour ! Ça va ?") and brain.partner.side.code == "fr"


def test_a_no_to_which_language(tmp_path):
    brain, _ = jarvis(tmp_path)
    say(brain, "Be my speaking partner")
    assert say(brain, "Never mind") == "Very good, sir. Another time." or not brain.partner.asked_which()


def test_a_language_he_cannot_do(tmp_path):
    brain, model = jarvis(tmp_path)
    assert say(brain, "Practise Turkish with me").startswith("I can't talk Turkish yet, sir.") and not model.prompts


def test_what_is_missing_is_downloaded_first(tmp_path):
    brain, model = jarvis(tmp_path)
    p, told = brain.partner, []
    p.speaks.hearing.ears.ready, p.tell = False, told.append
    assert "download" in say(brain, "Practise Italian with me") and not p.on and not model.prompts
    deadline = time.time() + 5
    while not told and time.time() < deadline:
        time.sleep(0.01)
    assert told == ["I'm ready to practise Italian, sir. Say practise Italian with me."] and p.speaks.hearing.ears.got == 1


# ---------- what he says, and in which voice ----------
def test_how_much_he_can_hear_is_said_once(tmp_path):
    brain, _ = underway(tmp_path, turn("¿Y tú?"), turn("¡Bienvenido!"))
    assert "I can't judge your accent" in brain.history.last()
    say(brain, "Estoy bien")
    say(brain, "Stop practising")
    assert "accent" not in say(brain, "Practise Spanish with me")


def test_each_part_has_its_voice(tmp_path):
    brain, _ = underway(tmp_path, turn("Qué bien. ¿Cuál es tu mesa?", "el mesa | la mesa | mesa is feminine", "«Mesa» is feminine, so it's «la mesa»."))
    reply = brain.answer("Me gusta el mesa grande", brain.local_route("Me gusta el mesa grande"))
    es = [str(line) for line in reply.board.lines if line.by]
    en = [str(line) for line in reply.board.lines if not line.by]
    assert es == ["Mesa", "la mesa", "Qué bien.", "¿Cuál es tu mesa?"] and en == ["is feminine, so it's"]
    assert all(line.pace == STEPS[2][1] for line in reply.board.lines if str(line).startswith(("Qué", "¿")))
    assert reply.text == "“Mesa” is feminine, so it's “la mesa”. Qué bien. ¿Cuál es tu mesa?"
    assert "| el mesa | la mesa | mesa is feminine |" in reply.card["text"] and reply.details == {"local": "partner"}


def test_it_is_said_as_it_is_written(tmp_path):
    """Streamed: nothing of a correction before it has been looked at, and his line sentence by sentence."""
    brain, _ = underway(tmp_path)
    s = brain.partner.stream("Me gusta el mesa grande")
    s.feed("[[fix]] el mesa | la mesa | gender\n[[tell]] It's «la mesa».")
    assert not s.spoken
    s.feed("\n[[say]] Muy bien, qué interesante. ¿Dónde")
    assert [str(x) for x in s.spoken] == ["It's", "la mesa", "Muy bien, qué interesante."]
    s.feed(" está? [[no")
    s.feed("tes]] {\"ease\": 4}")
    s.close()
    assert [str(x) for x in s][3:] == ["¿Dónde está?"] and s.notes == {"ease": 4} and s.fix == ("el mesa", "la mesa", "gender")


def test_a_correction_of_what_was_not_heard_is_not_said(tmp_path):
    brain, _ = underway(tmp_path, turn("¿Y tu casa?", "la problema | el problema | gender", "It's «el problema»."))
    assert say(brain, "Me gusta el mesa") == "¿Y tu casa?" and not brain.partner.fixes and brain.partner.card is None


@pytest.mark.parametrize("said, right, heard, sounds, kept", [
    ("manger", "mangé", "J'ai manger une pomme", {"manger": "mɑ̃ʒˈe", "mangé": "mɑ̃ʒˈe"}, False),   # one sound: which is written was the computer's choice
    ("grand", "grande", "Une grand maison", {"grand": "ɡʁˈɑ̃", "grande": "ɡʁˈɑ̃d"}, True),
    ("grand", "grande", "Une grand maison", None, True),
    ("à", "a", "Il à faim", None, False)])
def test_only_what_sounds_different_is_put_right(tmp_path, said, right, heard, sounds, kept):
    p = jarvis(tmp_path)[0].partner
    p.phonemes = sounds and (lambda text, lang: sounds[text])
    assert bool(p.checked(f"{said} | {right} | why", heard, "fr")) is kept


def test_stress_only_counts_where_it_can_be_heard():
    assert spoken_shape("tˈu", "es") == spoken_shape("tu", "es") and spoken_shape("ˈaβlo", "es") != spoken_shape("aβlˈo", "es")


def test_it_may_leave_the_marks_out(tmp_path):
    brain, _ = underway(tmp_path, "Muy bien. ¿Y qué más?")
    assert say(brain, "Tengo un perro") == "Muy bien. ¿Y qué más?" and brain.partner.kept["es"]["turns"] == 1


def test_a_failure_changes_nothing(tmp_path):
    brain, _ = underway(tmp_path, RuntimeError("no internet"), turn("¿Y tú?"))
    before = json.dumps(brain.partner.kept)
    with pytest.raises(RuntimeError):
        say(brain, "Tengo un perro")
    assert len(brain.partner.turns) == 1 and json.dumps(brain.partner.kept) == before
    assert say(brain, "Tengo un perro") == "¿Y tú?"


# ---------- in the middle of it ----------
def test_no_model_for_the_small_things(tmp_path):
    brain, model = underway(tmp_path)
    p, n = brain.partner, len(model.prompts)
    assert say(brain, "Say that again") == "¡Hola! ¿Cómo estás?" and say(brain, "What did you say?") == "¡Hola! ¿Cómo estás?"
    was = p.lines[0].pace
    assert say(brain, "Slower please") == "¡Hola! ¿Cómo estás?" and p.lines[0].pace < was
    assert say(brain, "Let me think") == "Take your time, sir." and "too soon to say" in say(brain, "How am I doing?")
    assert len(model.prompts) == n and all(line.by for line in p.lines)


def test_harder_and_easier(tmp_path):
    brain, model = underway(tmp_path, turn("Vale."), turn("Vale."))
    say(brain, "Make it harder")
    assert brain.partner.kept["es"]["step"] == 5 and "step 5 of 10" in model.prompts[-1]
    say(brain, "That's too hard")
    assert brain.partner.kept["es"]["step"] == 3


def test_something_else_is_done_and_he_goes_back(tmp_path):
    brain, model = underway(tmp_path, "[[aside]]")
    assert say(brain, "What day is it today?").endswith("Back to our Spanish. Your turn.") and brain.partner.on and not brain.partner.aside
    n = len(model.prompts)
    assert say(brain, "Open Spotify").endswith("Back to our Spanish. Your turn.") and len(model.prompts) == n


def test_stop_only_pauses_and_carry_on_goes_back(tmp_path):
    brain, _ = underway(tmp_path)
    assert say(brain, "Stop") == "Very good, sir. Say how did I do, or carry on with the Spanish." and not brain.partner.on
    assert say(brain, "Carry on with the Spanish") == "Where were we? ¡Hola! ¿Cómo estás?" and brain.partner.on


def test_in_english_an_answer_is_no_command(tmp_path):
    brain, _ = jarvis(tmp_path, turn("Good evening. Anything else?"), turn("Coming right up."))
    say(brain, "Practise ordering food in English")
    assert brain.command("That's all, thank you") is None and say(brain, "That's all, thank you") == "Coming right up."
    assert brain.command("Stop") == "stop"


def test_a_language_he_is_spoken_to_in_is_not_put_into_english(tmp_path):
    brain, model = jarvis(tmp_path, turn("¡Hola!"), on=["spanish"])
    assert brain.tongues.foreign("Hola, qué tal estás hoy") and brain.tongues.of("Hola, qué tal estás hoy")
    say(brain, "Practise Spanish with me")
    assert brain.tongues.of("Hola, qué tal estás hoy") is None and brain.tongues.english("Hola, qué tal estás hoy") == "Hola, qué tal estás hoy"
    assert brain.tongues.foreign("Hola, qué tal estás hoy")  # so nothing puts the names in it right by English
    brain.partner.pause()
    assert brain.tongues.of("Hola, qué tal estás hoy").code == "es"


def test_one_conversation_at_a_time(tmp_path):
    brain, _ = jarvis(tmp_path, "Then who would save the oryx?", turn("¡Hola!"))
    say(brain, "Argue with me, I think zoos are cruel")
    assert brain.debate.on
    say(brain, "Practise Spanish with me")
    assert brain.partner.on and not brain.debate.on


# ---------- getting harder, and what comes back ----------
def test_a_new_learners_level_is_found_quickly(tmp_path):
    brain, _ = underway(tmp_path, *[turn("Vale.", ease=4)] * 4)
    for _ in range(4):
        say(brain, "Ayer fui al cine con mis amigos")
    k = brain.partner.kept["es"]
    assert k["step"] == k["first"] == 10
    assert json.loads((tmp_path / ".jarvis_partner.json").read_text(encoding="utf-8"))["es"]["step"] == 10


def test_after_that_it_goes_a_step_at_a_time(tmp_path):
    brain, _ = underway(tmp_path, *[turn("Vale.", ease=4)] * 3, *[turn("Vale.", ease=1)] * 2, asked="Practise Spanish with me, I'm a beginner")
    k = brain.partner.kept["es"]
    assert k["step"] == 2
    k["turns"] = 10
    steps = []
    for _ in range(5):
        say(brain, "Ayer fui al cine")
        steps.append(k["step"])
    assert steps == [2, 2, 3, 3, 2]


@pytest.mark.parametrize("said, step", [("I'm a beginner", 2), ("I'm about B1", 5), ("I'm a complete beginner", 1), ("I'm fluent", 8), ("Practise Spanish", 0)])
def test_the_level_they_say(said, step):
    assert level_in(said) == step


def test_a_slip_comes_back_until_it_is_right_twice(tmp_path):
    fix = dict(fix="el mesa | la mesa | feminine", tell="It's «la mesa».", topic="gender of nouns")
    brain, model = underway(tmp_path, turn("Vale.", **fix), turn("Vale.", **fix), turn("Vale.", used=["gender of nouns"]), turn("Vale.", used=["gender of nouns"]), turn("Vale."))
    say(brain, "Me gusta el mesa")
    say(brain, "Tengo el mesa")
    slips = brain.partner.kept["es"]["slips"]
    assert len(slips) == 1 and slips[0]["count"] == 2 and "- gender of nouns: they said \"el mesa\" for \"la mesa\"" in model.prompts[-1]
    say(brain, "La mesa es grande")
    say(brain, "La silla es pequeña")
    assert brain.partner.kept["es"]["slips"] == []


# ---------- the end, and what is kept ----------
def test_the_end_needs_no_model(tmp_path):
    brain, model = underway(tmp_path, turn("Vale.", "el mesa | la mesa | mesa is feminine", "It's «la mesa».", topic="gender", words=[{"word": "la cuenta", "means": "the bill"}]))
    say(brain, "Me gusta el mesa")
    n = len(model.prompts)
    reply = brain.instant("How did I do?")
    assert reply.text.startswith("1 answer in about 1 minute, sir.") and reply.text.endswith("The one to remember: “la mesa”, not “el mesa”.") and len(model.prompts) == n
    assert "la cuenta (the bill)" in reply.card["text"] and not brain.partner.on and not brain.debating()
    assert [str(line) for line in reply.board.lines if line.by] == ["la mesa", "el mesa"]
    said = say(brain, "How is my Spanish coming along?")
    assert "What comes back most is gender." in said and not brain.partner.on


def test_no_mistakes_heard_is_not_no_mistakes(tmp_path):
    brain, _ = underway(tmp_path, turn("Vale."))
    say(brain, "Estoy bien")
    assert "a small slip can get past me" in say(brain, "That's enough Spanish")


def test_asked_to_stop_in_another_way(tmp_path):
    brain, _ = underway(tmp_path, turn("Vale."), "[[over]]")
    say(brain, "Estoy bien")
    assert say(brain, "Bueno, creo que ya es suficiente por hoy").startswith("1 answer") and not brain.partner.on


def test_only_what_is_worth_keeping_is_kept(tmp_path):
    brain, _ = underway(tmp_path, turn("¿Dónde vives?"))
    say(brain, "Tengo un secreto muy grande")
    kept = (tmp_path / ".jarvis_partner.json").read_text(encoding="utf-8")
    assert "secreto" not in kept
    brain.partner.forget()
    assert not brain.partner.on and json.loads((tmp_path / ".jarvis_partner.json").read_text(encoding="utf-8")) == {}


def test_switched_off(tmp_path):
    cfg = load_config()
    cfg.raw["speaking_partner"] = {"enabled": False}
    brain = Brain(cfg, ask=Model(), actions=None)
    assert brain.partner is None and brain.instant("Practise Spanish with me") is None and not brain.debating()


@pytest.mark.parametrize("raw", ["[]", "{", '{"es": 3, "xx": {"step": 1}, "fr": {"step": 99, "slips": [1], "words": [{"word": "x"}]}}'])
def test_a_broken_file_is_no_trouble(tmp_path, raw):
    (tmp_path / ".jarvis_partner.json").write_text(raw)
    kept = Partner({}, None, path=tmp_path / ".jarvis_partner.json").kept
    assert kept in ({}, {"fr": kept.get("fr")}) and (not kept or kept["fr"]["step"] == 10 and kept["fr"]["slips"] == kept["fr"]["words"] == [])


# ---------- his ears and his voice ----------
def test_he_listens_in_that_language(tmp_path):
    brain, _ = underway(tmp_path)
    english = lambda audio: "Ola come esta"  # noqa: E731
    assert jmain._taken_down(brain, english, np.zeros(10)) == "Hola" and brain.partner.speaks.hearing.asked == ["es"]
    brain.partner.speaks.hearing.says = "¿Open Spotify."
    assert jmain._taken_down(brain, english, np.zeros(10)) == "Open Spotify."
    brain.partner.pause()
    assert jmain._taken_down(brain, english, np.zeros(10)) == "Ola come esta"


def test_he_speaks_at_their_pace():
    s, slow = StreamingSpeaker(), Spoken("Hola.")
    slow.pace = 0.75
    assert s._manner(slow) == (0.75, 1.0) and s._manner(Spoken("Hola.")) == (1.0, 1.0)
    s.manner = lambda: (1.2, 0.5)
    assert s._manner(slow) == (0.75, 0.5) and s._manner("Hello.") == (1.2, 0.5)


class Speaker:
    muted = staticmethod(lambda: False)

    def __init__(self):
        self.said = []

    def say(self, text, *a, **kw):
        self.said += [text] if isinstance(text, str) else list(text)


def test_through_the_whole_of_it(tmp_path):
    """As main.py answers, with the bus: what is shown and what is said, by whom."""
    brain, _ = underway(tmp_path, turn("¿Y tú?", "el mesa | la mesa | gender", "It's «la mesa»."))
    speaker, log, shown = Speaker(), [], []
    brain.log = types.SimpleNamespace(write=lambda event, **d: log.append(d), error=lambda *a, **k: log.append(k), enabled=False)
    bus = types.SimpleNamespace(publish=lambda event, **d: shown.append((event, d)), showcase=None)
    jmain.respond(brain, speaker, "Tengo el mesa", bus)
    assert [(str(x), x.by and x.by.code) for x in speaker.said if isinstance(x, Spoken)] == [("It's", None), ("la mesa", "es"), ("¿Y tú?", "es")]
    assert log[-1]["local"] == log[-1]["route"] == "partner" and "error" not in log[-1]
    assert next(d["text"] for event, d in shown if event == "reply") == "It's “la mesa”. ¿Y tú?"


def test_in_the_voice_loop(tmp_path, monkeypatch):
    """No "Hey Jarvis" in between, his ears for that language, more time to think, and nothing put right by the English names."""
    import test_voice_loop
    from test_between import PhoneVoice

    from jarvis.hud import EventBus

    model, hearing, waits = Model(turn("¡Hola!"), turn("¿Y tú?", "el mesa | la mesa | gender", "It's «la mesa»."), turn("¿Dónde vives?")), Hearing(), []

    class Practising(Brain):
        def __init__(self, cfg, **k):
            super().__init__(cfg, **{**k, "ask": model})
            self.partner.path, self.partner.kept = None, {}
            self.partner.speaks.hearing, self.partner.speaks.voice_for = hearing, lambda tongue: Voice()
    monkeypatch.setattr(test_voice_loop, "Brain", Practising)
    monkeypatch.setattr(jmain, "_put_right", lambda text, audio, brain, *a: text if brain.tongues.foreign(text) or text == "practise Spanish with me" or text == "goodbye" else "WRONG")

    def listening(*a, **k):
        waits.append((k["start_timeout"], k["slack"], k["ends"]))
        hearing.says = "Me gusta el mesa"
        return "this is what English ears make of it"
    said, woken, brain = test_voice_loop.talk(monkeypatch, ["practise Spanish with me", listening, lambda *a, **k: setattr(hearing, "says", "Stop practising") or "x"], one_breath=[True])
    assert waits == [(45.0, 1.0, None)] and len(woken) == 1
    assert "Me gusta el mesa" in model.prompts[1] and not brain.partner.on and hearing.asked == ["es", "es"]
    # the same from the phone
    model.replies.insert(0, turn("¡Hola!"))
    voice = PhoneVoice()
    answer = jmain._phone_answers(brain, voice, EventBus(), lambda audio: "practise Spanish with me")
    answer(None, np.zeros(1600, np.float32))
    hearing.says = "Vivo en Madrid"
    answer(None, np.zeros(1600, np.float32))
    assert "Vivo en Madrid" in model.prompts[-1] and [str(x) for x in voice.said][-1] == "¿Dónde vives?" and voice.said[-1].by.code == "es"
