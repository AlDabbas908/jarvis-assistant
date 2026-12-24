"""Talking to him in Spanish, French, German, Italian and Portuguese: knowing which it is, what is meant, and answering the same way.
No model and no download. With the real ones: live_tongues.py."""
import sys
import types

import numpy as np
import pytest
import test_voice_loop as loop
from test_arabic import Bus, Model, arabic, seg, whisper

from jarvis import friday, personality, ultron
from jarvis.arabic import Arabic
from jarvis.arabic_ears import ArabicEars, is_arabic
from jarvis.brain import Brain
from jarvis.config import load_config
from jarvis.interpreter import Heard, Line, Tongues, original
from jarvis.tongue_voice import TongueVoice
from jarvis.tongues import ALL, Tongue, plain, told
from jarvis.voice_in import is_echo
from jarvis.voice_out import StreamingSpeaker, split_sentences

EVERY = pytest.mark.parametrize("code", ALL)


def tongue(code, country="", **knows):
    return Tongue(ALL[code], {}, Model(**knows), names=lambda: ("Abbas Hourani",), acks=["Right away, {user}."], country=country)


def every():
    return [tongue(code) for code in ALL]


# ---------- which language it is ----------
@pytest.mark.parametrize("text,code", [
    ("¿Qué hora es?", "es"), ("Quelle heure est-il ?", "fr"), ("Wie spät ist es?", "de"), ("Che ore sono?", "it"), ("Que horas são?", "pt"),
    ("Pon algo de Drake en Spotify", "es"), ("Ich würde gern etwas Musik hören", "de"), ("Hey Jarvis, quel temps fait-il demain ?", "fr"),
    ("Dimmi cosa ho da fare oggi", "it"), ("Me lembra às cinco de ligar pro Omar", "pt"),
    ("What's the time?", ""), ("Play La Casa de Papel", ""), ("Open Spotify", ""), ("Email Mrs Al-Saleh", ""), ("Los Angeles", ""), ("Omar's laptop", ""), ("ikea.com", ""),
    ("Show me a photo", ""), ("No problem.", ""), ("How do you say good morning in Spanish?", "")])
def test_which_language_it_is(text, code):
    assert told(text, every(), None) == code
    assert (Tongues(every()).of(text) or types.SimpleNamespace(code="")).code == code


def test_a_word_that_could_be_either_goes_by_the_sound_or_the_one_before():
    on = every()
    assert told("Sì", on, {"it": 0.9}) == "it" and told("Si", on, {"es": 0.9}) == "es"
    assert told("Ok", on, None) == "" and told("Ok", on, None, last="fr") == "fr"
    assert told("Omar", on, None, last="de") == "de" and told("Play some music", on, None, last="de") == ""


@EVERY
def test_each_common_request_is_understood(code):
    t = tongue(code)
    for english, some in t.m.PHRASES.items():
        for phrase in some.split("|"):
            assert t.quick(phrase) == t.quick(f"Jarvis, {phrase}!") == english, phrase
    assert t.quick("Jarvis") == "Jarvis" and t.quick("Taj Mahal") is None
    assert not set(t._phrases) & {"yes", "stop it"}


def test_each_common_request_needs_no_model(tmp_path, monkeypatch):
    import together

    brain, _ = together.everything(tmp_path, monkeypatch)
    every_one = {e for m in ALL.values() for e in m.PHRASES}
    lost = {e for e in sorted(every_one) if brain.command(e) is None and brain.instant(e) is None and brain.local_route(e) is None}
    assert lost <= {"yes", "yes, send it", "yes, do it", "carry on"}, lost  # these answer something


@pytest.mark.parametrize("code,said,english", [
    ("es", "pon un temporizador de diez minutos", "set a timer for 10 minutes"), ("fr", "mets un minuteur de 5 minutes", "set a timer for 5 minutes"),
    ("de", "stell einen Timer auf zehn Minuten", "set a timer for 10 minutes"), ("it", "imposta un timer di dieci minuti", "set a timer for 10 minutes"),
    ("pt", "coloca um timer de dez minutos", "set a timer for 10 minutes")])
def test_timers(code, said, english):
    assert tongue(code).quick(said) == english


def test_yes_is_only_what_surely_is_one():
    """A yes sends things."""
    for code, unsure in (("es", "bueno"), ("fr", "c'est bon"), ("es", "ya está bien"), ("de", "na ja"), ("it", "boh"), ("pt", "sei lá")):
        assert not (tongue(code).quick(unsure) or "").startswith("yes"), unsure


# ---------- hearing it ----------
def ears(tmp_path, on, says):
    e = ArabicEars(tmp_path, light=True, clock=lambda: 1000.0, on=on)
    e._model = lambda audio, language="auto": says[language] if isinstance(says, dict) else says
    return e


SOUND = np.zeros(16000, dtype=np.float32)


def test_what_whisper_is_unsure_of_is_heard_as_spanish(monkeypatch, tmp_path):
    e = ears(tmp_path, every(), "¿Qué hora es?")
    t, calls = whisper(monkeypatch, [seg("Can you see?", -0.8)], e)
    t._chances = lambda audio: {"en": 0.05, "es": 0.9}
    got = t(SOUND)
    assert got == "¿Qué hora es?" and got.tongue == "es" and len(calls) == 1
    e._heard_at = -1e9
    t._chances = lambda audio: {"en": 0.98, "cy": 0.01, "es": 0.001}  # unsure, but it was English: the second model isn't asked
    e._model = lambda *a: pytest.fail("not for English")
    assert t(SOUND) == "Can you see?"


def test_clear_english_goes_nowhere_else(monkeypatch, tmp_path):
    e = ears(tmp_path, every(), "")
    e._model = lambda *a: pytest.fail("not for English")
    t, calls = whisper(monkeypatch, [seg("What's the time?", -0.2)], e)
    t._chances = lambda audio: pytest.fail("nor this")
    assert t(SOUND) == "What's the time?" and len(calls) == 1


def test_one_that_came_out_as_english_is_asked_for_by_name(tmp_path):
    e = ears(tmp_path, every(), {"auto": "Forward became a cotton credit.", "pt": "Bloqueia o meu cartão de crédito."})
    assert e(SOUND, {"pt": 0.8}).tongue == "pt"
    assert e.transcribe(SOUND, {"en": 0.9}) == ""
    e = ears(tmp_path, every(), {"auto": "¿Qué horas sonó?", "it": "Che ore sono?"})
    assert e(SOUND, {"it": 0.8}).tongue == "it" and e(SOUND, {"es": 0.8}).tongue == "es"


def test_arabic_beside_the_others_and_alone(tmp_path):
    both = ears(tmp_path, [arabic(), *every()], "شو الساعة")
    assert both(SOUND).tongue == "ar" and both.likely({"ar": 0.02}) and both.likely({"es": 0.04}) and not both.likely({"es": 0.02})
    alone = ears(tmp_path, [arabic()], "¿Qué hora es?")
    assert alone(SOUND) == "" and not alone.likely({"es": 0.9})
    assert ears(tmp_path, [tongue("es")], "شو الساعة")(SOUND) == ""


@EVERY
def test_his_own_voice_is_an_echo_in_each(code):
    line = next(l for l in ALL[code].STOCK["NOT_CAUGHT"] if len(l) > 15).format(user=ALL[code].USERS["sir"])
    assert is_echo(plain(line), [line])


# ---------- answering ----------
@EVERY
def test_his_ready_made_lines_are_there_in_each_and_need_no_model(code):
    t = tongue(code)
    for name in t.stock:
        for line in getattr(personality, name):
            english = line.lstrip("~").format(user="sir", part="Good morning")
            assert t.line(english) != english, english
    assert ALL[code].USERS["sir"] in t.line("It's 5:45 PM, sir.") and not t.ask.prompts
    own = [l.format(user=t.user) for some in (*t.stock.values(), *t.scenes.values(), t.acks, t.never_left, t.already) for l in some]
    assert [l for l in own if t.needs(l) or t.left_in_english(l)] == []


@EVERY
def test_each_has_every_list_that_arabic_has(code):
    assert set(ALL[code].STOCK) == set(arabic().stock) and set(ALL[code].SCENES) == set(arabic().scenes)


def test_which_language_he_answers_in():
    a = Tongues([arabic(), tongue("es"), tongue("fr")], known=["Arabic", "Spanish", "French", "German"], turn=lambda name, on: f"{name} {on}")
    es, ar, en = a.english("¿Qué hora es?"), a.english("شو الساعة"), "what's the time?"
    assert es == ar == en and (es.tongue, ar.tongue) == ("es", "ar") and original(es) == "¿Qué hora es?"
    assert (a.answers_in(es).code, a.answers_in(ar).code, a.answers_in(en)) == ("es", "ar", None)
    assert a.handle("Speak to me in French") and a.answers_in(es).code == a.answers_in(en).code == "fr"
    assert a.handle("speak to me in English") and a.answers_in(es) is None
    assert a.handle("speak both") and a.answers_in(es).code == "es"
    assert a.handle("Learn German") == "German True" and a.handle("speak to me in German") == "German True" and a.handle("Stop speaking Spanish") == "Spanish False"
    assert "already" in a.handle("learn Spanish")
    for other in ("How do you say good morning in Spanish?", "help me learn Spanish", "open my French homework", "play Spanish music"):
        assert a.handle(other) is None
    a.by("es").voice = types.SimpleNamespace(ready=False)  # still being downloaded
    assert a.answers_in(es) is None


def test_the_models_are_told_how_to_answer_only_while_it_lasts():
    a = Tongues([tongue("es", country="52"), tongue("de")])
    a.begin(a.english("¿Qué hora es?"))
    assert "Mexico" in a.about() and "¿Qué hora es?" in a.about() and "señor" in a.about() and a.now
    a.end()
    assert not a.about() and a.now is None
    a.begin("what's the time?")
    assert not a.about()


def test_switching_one_on_is_kept(monkeypatch):
    cfg, saved = load_config(), []
    cfg.raw["languages"] = {"speak": ["Spanish"], "country": "34"}
    monkeypatch.setattr("jarvis.config.save_settings", saved.append)
    brain = Brain(cfg, ask=loop.Ask("x"))
    assert "Spanish" in [t.language for t in brain.tongues] and "Spain" in brain.tongues.by("es").spoken_as
    assert "next time I start" in brain.instant("Learn Italian").text and "next time" in brain.instant("stop speaking Spanish").text
    assert saved == [{"languages": {"speak": ["spanish", "italian"]}}, {"languages": {"speak": ["italian"]}}]


def test_none_of_it_is_on_unless_asked_for():
    assert load_config().raw["languages"]["speak"] == []


def test_what_is_to_be_sent_stays_in_their_words():
    t = tongue("fr", **{"dis à Abbas que je suis en retard": "Message Abbas: je suis en retard"})
    got = Tongues([t]).english("dis à Abbas que je suis en retard")
    assert got == "Message Abbas: je suis en retard" and "stay in French" in t.ask.prompts[0] and "Abbas Hourani" in t.ask.prompts[0]


# ---------- Arabic, where they live ----------
def test_arabic_is_that_of_where_they_live():
    said = {c: Arabic({}, country=c) for c in ("962", "20", "966", "")}
    assert "Jordanian" in said["962"].how and "Egypt" in said["20"].how and "Jordanian" not in said[""].how
    assert said["962"].line("It's 5:45 PM, sir.") == "الساعة ستة إلا ربع سيدي." and "السادسة إلا ربعاً" in said["20"].line("It's 5:45 PM, sir.")
    for a in said.values():
        assert all(is_arabic(a.line(l.lstrip("~").format(user="sir", part="Good morning"))) for l in personality.FILLERS)


# ---------- his voice ----------
class Kokoro(StreamingSpeaker):
    sample_rate = 24000

    def __init__(self, voices=("bm_george", "em_alex", "ef_dora", "ff_siwis")):
        super().__init__()
        self.voices, self.used = voices, []

    def has(self, voice):
        return voice in self.voices

    def synth(self, sentence, pace=1.0):
        self.used.append(("his own", sentence))
        return np.zeros(4, np.float32)

    def synth_as(self, sentence, voice, lang, pace=1.0):
        self.used.append((voice, lang))
        return np.zeros(4, np.float32)


def test_each_sentence_goes_to_the_voice_for_it(tmp_path):
    sp, t = Kokoro(), tongue("es", country="34")
    t.voice = TongueVoice(t, sp, tmp_path, woman=True)
    assert t.voice.ready  # his own voice has one: nothing to download
    for guise in (None, friday.VOICE, ultron.VOICE):
        sp.guise = guise
        sp._made(Line("Ahora mismo, señor.", t), 1.0)
    sp.guise = None
    sp._made(Line("Your report is ready.", t), 1.0)  # nobody could put that into Spanish
    sp._made("Right away.", 1.0)
    assert sp.used == [("em_alex", "es"), ("ef_dora", "es"), ("em_alex", "es"), ("his own", "Your report is ready."), ("his own", "Right away.")]


def test_a_voice_that_has_to_be_downloaded(tmp_path, monkeypatch):
    sp, t, asked = Kokoro(), tongue("fr"), []

    def download(repo, revision, allow_patterns, local_dir):
        asked.append(allow_patterns[0])
        for name in allow_patterns:
            (local_dir / name).parent.mkdir(parents=True, exist_ok=True)
            (local_dir / name).write_text("")
    monkeypatch.setitem(sys.modules, "huggingface_hub", types.SimpleNamespace(snapshot_download=download))
    t.voice = v = TongueVoice(t, sp, tmp_path, woman=True)
    assert not v.ready and not t.can_speak
    v.get_ready()
    assert v.ready and asked == ["fr/fr_FR/upmc/medium/fr_FR-upmc-medium.onnx"]  # and hers is there
    assert TongueVoice(t, sp, tmp_path).ready
    german = TongueVoice(tongue("de"), sp, tmp_path)
    german.get_ready()
    assert asked[1:] == ["de/de_DE/thorsten/medium/de_DE-thorsten-medium.onnx"]  # not Friday's, where there is none


def test_sentences_keep_their_language():
    t = tongue("it")
    assert [getattr(s, "by", None) for s in split_sentences(Line("Certo. Subito, signore.", t))] == [t, t]


# ---------- all of it ----------
def talk(monkeypatch, heard, knows=None, speak=("spanish", "german")):
    model, real = Model(**(knows or {})), Brain.__init__

    def made(self, cfg, *a, **k):
        was = cfg.raw.get("languages")
        cfg.raw["languages"] = {"speak": list(speak), "country": "962"}
        real(self, cfg, *a, **k)
        cfg.raw["languages"] = was
        for t in self.tongues:
            t.ask = model
    monkeypatch.setattr(Brain, "__init__", made)
    bus = Bus()
    said, _, brain = loop.talk(monkeypatch, heard, one_breath=[True] * len(heard), bus=bus)
    return said, bus, brain, model


def test_asked_in_each_answered_in_each(monkeypatch):
    said, bus, brain, model = talk(monkeypatch, ["¿Qué hora es?", "Wie spät ist es?", "شو الساعة؟", "what's the time?"])
    assert "señor" in said[0] and said[1].startswith("Es ist") and is_arabic(said[2]) and said[3].startswith("It's ") and not model.prompts
    assert bus.all("heard")[:4] == ["¿Qué hora es?", "Wie spät ist es?", "شو الساعة؟", "what's the time?"] and bus.all("reply")[0] == said[0]
    assert brain.tongues.current is None


def test_a_question_for_the_models(monkeypatch):
    from jarvis.brain import Reply

    asked = []

    def answer(self, text, decision, **kw):
        asked.append(self.build_prompt(text))
        return Reply("Lo fundaron los romanos.", "Lo fundaron los romanos.", decision, "x")
    monkeypatch.setattr(Brain, "answer", answer)
    said, _, _, model = talk(monkeypatch, [Heard("cuéntame la historia de Mérida", "es"), "tell me about rome"], {"cuéntame la historia de Mérida": "Tell me the history of Mérida"})
    assert "Lo fundaron los romanos." in said and len(model.prompts) == 1
    assert "cuéntame la historia de Mérida" in asked[0] and "Spanish" in asked[0] and "said to the user in" not in asked[-1]


def test_goodbye_in_german(monkeypatch):
    said, bus, _, _ = talk(monkeypatch, ["Gute Nacht, Jarvis", "never reached"])
    assert "never reached" not in bus.all("heard")


def test_the_name_he_was_given_is_said_in_other_languages_too(tmp_path, monkeypatch):
    from jarvis import known_as

    monkeypatch.setattr(known_as, "_name", "Nova")
    speaker, spanish, heard = Kokoro(), tongue("es"), []
    spanish.voice = TongueVoice(spanish, speaker, tmp_path)
    make = spanish.voice.make
    monkeypatch.setattr(spanish.voice, "make", lambda sentence, *how, **more: heard.append(str(sentence)) or make(sentence, *how, **more))
    speaker._made(Line("Soy Jarvis, a su servicio.", spanish), 1.0)
    assert heard == ["Soy Nova, a su servicio."]
