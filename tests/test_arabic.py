"""Talking to him in Arabic: what he hears, what he takes it for, and answering the same way. No model and no download."""
import json
import re
import threading
import types

import numpy as np
import pytest
import test_voice_loop as loop
from test_actions import runner

from jarvis import main as jmain
from jarvis import voice_in
from jarvis.arabic import PHRASES, STOCK, Arabic, for_him, needs, quick
from jarvis.arabic_ears import ArabicEars, is_arabic
from jarvis.arabic_voice import speakable, time_in_words
from jarvis.brain import Brain, clean_for_speech
from jarvis.config import load_config
from jarvis.conversation import unkept
from jarvis.interpreter import Tongues, original
from jarvis.voice_in import Transcriber, is_echo
from jarvis.voice_out import StreamingSpeaker, split_sentences

CFG = load_config()
CFG.raw["languages"] = {"country": "962"}  # so that what follows is Jordanian in any copy of him


class Model:
    """Stands in for the model that puts one language into the other: `knows` holds what it says to what."""

    def __init__(self, **knows):
        self.knows, self.prompts = knows, []

    def __call__(self, prompt, **kw):
        self.prompts.append(prompt)
        text = prompt.rpartition("The request:\n")[2] if "The request:\n" in prompt else prompt.rpartition("\n\n")[2]
        if self.knows.get(text) is None:
            raise RuntimeError(f"not expected: {text}")
        return json.dumps({"text": self.knows[text]}, ensure_ascii=False)


def arabic(**knows):
    return Arabic({}, Model(**knows), country="962", names=lambda: ("Abbas Hourani", "Ms Dina"), acks=["Right away, {user}."])


def quickly(text):
    return arabic().quickly(text)


# ---------- hearing it ----------
def ears(tmp_path, says="شو الساعة", at=None):
    e = ArabicEars(tmp_path, light=True, clock=lambda: (at or [1000.0])[0])
    e._model = lambda audio: says
    return e


@pytest.mark.parametrize("text,sure,chance,wanted", [
    ("What's the time?", -0.2, 0.9, False),   # sure of the English: not even checked
    ("What's the time?", -0.5, 0.004, False), ("See you next time!", -0.7, 0.0127, True), ("Shoes are.", -0.5, 0.3, True), ("Shoes are.", -0.5, None, True),
    ("Shoe sizes, uh.", -1.1, 0.01, True),    # it made no sense of it
    ("", -9, 0.1, False), ("", -9, 0.8, True), ("", -9, None, False)])
def test_when_he_listens_for_arabic(tmp_path, text, sure, chance, wanted):
    asked = []
    assert ears(tmp_path).wanted(text, sure, lambda: asked.append(1) or (None if chance is None else {"ar": chance, "fr": 0.9})) == wanted
    assert bool(asked) == (sure < -0.35)


def test_after_arabic_he_checks_the_next_one_even_when_sure(tmp_path):
    at = [1000.0]
    e = ears(tmp_path, at=at)
    assert not e.wanted("Yes.", -0.1, lambda: {"ar": 0.9})
    assert e(np.zeros(16000, dtype=np.float32)) == "شو الساعة"
    assert e.wanted("What if...", -0.1, lambda: {"ar": 0.01})  # "وقف", as the real ones heard it
    assert not e.wanted("", -9, lambda: {"ar": 0.01})  # no one spoke
    at[0] += 500
    assert not e.wanted("Ah.", -0.1, lambda: {"ar": 0.9})


def whisper(monkeypatch, segments, ear, vad=1.0):
    calls = []

    class Model:
        def transcribe(self, audio, **kw):
            calls.append(kw)
            return iter(segments), types.SimpleNamespace(duration_after_vad=vad)

    monkeypatch.setattr(Transcriber, "_load", lambda self, device: Model())
    monkeypatch.setattr(Transcriber, "_load_which", lambda self: None)
    return Transcriber(arabic=ear), calls


def seg(text, sure):
    return types.SimpleNamespace(text=text, avg_logprob=sure, no_speech_prob=0.0, start=0.0, end=1.0)


def test_english_is_transcribed_once_and_no_one_asks_about_arabic(monkeypatch, tmp_path):
    e = ears(tmp_path)
    e._model = lambda audio: pytest.fail("not for English")
    t, calls = whisper(monkeypatch, [seg("What's the time?", -0.2)], e)
    assert t(np.zeros(16000, dtype=np.float32)) == "What's the time?" and len(calls) == 1


def test_what_whisper_is_unsure_of_is_heard_as_arabic(monkeypatch, tmp_path):
    t, _ = whisper(monkeypatch, [seg("Shoe Lisa.", -0.8)], ears(tmp_path))
    assert t(np.zeros(16000, dtype=np.float32)) == "شو الساعة"
    t, _ = whisper(monkeypatch, [seg("Remind me at five.", -0.8)], ears(tmp_path, says="Remind me at 5"))
    assert t(np.zeros(16000, dtype=np.float32)) == "Remind me at five."  # it was English after all


def test_a_short_one_that_ends_in_french_is_heard_again(tmp_path):
    e = ears(tmp_path)
    e._model = lambda audio, language="auto": "شو الساعة؟" if language == "ar" else "شو ça ?"
    assert e(np.zeros(16000, dtype=np.float32)) == "شو الساعة؟"


def test_silence_and_a_failure_change_nothing(monkeypatch, tmp_path):
    t, _ = whisper(monkeypatch, [], ears(tmp_path), vad=0)
    assert t(np.zeros(16000, dtype=np.float32)) == ""
    bad = ears(tmp_path)
    bad._model = lambda audio: 1 / 0
    t, _ = whisper(monkeypatch, [seg("Shoe Lisa.", -0.8)], bad)
    assert t(np.zeros(16000, dtype=np.float32)) == "Shoe Lisa."


def test_the_ears_wait_until_arabic_is_wanted_and_go_again_if_it_was_not(monkeypatch, tmp_path):
    from jarvis import arabic_ears

    made, says = [], [""]
    monkeypatch.setattr(arabic_ears, "Nano", lambda folder: made.append(1) or (lambda audio: says[0]))
    monkeypatch.setattr(arabic_ears, "LET_GO", 0.05)
    (tmp_path / "ears").mkdir()
    (tmp_path / "ears" / "config.json").write_text("{}")
    e = ArabicEars(tmp_path)
    e.get_ready()
    assert e.ready and not made
    assert e(np.zeros(16000, dtype=np.float32)) == "" and made == [1]
    e._leaving.join(5)
    assert e._model is None
    says[0] = "شو الساعة"
    assert e(np.zeros(16000, dtype=np.float32)) == "شو الساعة" and made == [1, 1]
    e(np.zeros(16000, dtype=np.float32))
    assert e._leaving is None and e._model  # someone who speaks Arabic keeps it
    again = ArabicEars(tmp_path, light=None)
    monkeypatch.setattr("psutil.virtual_memory", lambda: types.SimpleNamespace(total=32e9))
    again.get_ready()
    assert again._model  # and has it from the start the next time


def test_the_arabic_voice_loads_when_an_answer_in_arabic_is_coming(monkeypatch, tmp_path):
    from jarvis import arabic_voice
    from jarvis.arabic_ears import spoken_lately

    def load(self):
        self._speak, self._model = lambda model, text, voice, speed: np.ones(3), types.SimpleNamespace(meta={"sample_rate": 24000})
    monkeypatch.setattr(arabic_voice.ArabicVoice, "_load", load)
    (tmp_path / "voice").mkdir()
    (tmp_path / "voice" / "done").write_text("")
    v = arabic_voice.ArabicVoice(tmp_path)
    v.get_ready()
    a = Tongues([arabic()])
    a.on[0].voice = v
    assert v.ready and v._model is None
    a.dress("what's the time?", None, None)
    assert v._model is None
    a.dress(quickly("شو الساعة"), None, None)
    assert len(v.make("مرحبا", 24000)) == 3 and spoken_lately(tmp_path)
    again = arabic_voice.ArabicVoice(tmp_path)
    again.get_ready()
    assert again._model


def test_an_arabic_voice_that_will_not_load_leaves_him_english(monkeypatch, tmp_path):
    from jarvis import arabic_voice

    monkeypatch.setattr(arabic_voice.ArabicVoice, "_load", lambda self: 1 / 0)
    v = arabic_voice.ArabicVoice(tmp_path)
    v.ready, a = True, Tongues([arabic()])
    a.on[0].voice = v
    with pytest.raises(ZeroDivisionError):
        v.make("مرحبا", 24000)
    assert not v.ready and not a.answers_in(quickly("شو الساعة"))


def test_his_own_arabic_is_an_echo():
    said = ["الساعة ستة إلا ربع سيدي.", "حاضر سيدي."]
    assert is_echo("الساعه سته الا ربع", said) and not is_echo("شغل موسيقى لو سمحت", said)


# ---------- taking it for what it means ----------
@pytest.mark.parametrize("said,english", [
    ("شو الساعة؟", "what's the time?"), ("يا جارفيس شو الساعة لو سمحت", "what's the time?"), ("هاي جارفيس، وقّف!", "stop"), ("آه.", "yes"), ("لأ", "no"),
    ("حطلي تايمر لمدة ربع ساعة", "set a timer for 15 minutes"), ("حط تايمر ساعة", "set a timer for 1 hour"), ("اعمل تايمر ل ٥ دقايق", "set a timer for 5 minutes"),
    ("خلي الصوت 40 بالمية", "set the volume to 40 percent"), ("خلي الصوت 400", None), ("احكي لعباس إني متأخر", None), ("جارفيس", "Jarvis"),
    ("كيف الجو بكرة؟", "what's the weather tomorrow?"), ("افتح سبوتيفاي", "open Spotify")])
def test_common_requests_need_no_model(said, english):
    assert quick(said) == english


def test_each_common_request_is_understood_without_a_model(tmp_path, monkeypatch):
    """What it is put into is something he does by himself, or knows where to send."""
    import together

    brain, _ = together.everything(tmp_path, monkeypatch)
    lost = {e for e in sorted(set(PHRASES.values())) if brain.command(e) is None and brain.instant(e) is None and brain.local_route(e) is None}
    assert lost <= {"yes", "yes, send it", "yes, do it", "carry on"}  # these answer something


def test_the_rest_is_put_into_english_and_the_original_is_kept():
    a = arabic(**{"قول لعباس إني متأخر": "Message Abbas: أنا متأخر"})
    got = a.english("قول لعباس إني متأخر")
    assert got == "Message Abbas: أنا متأخر" and original(got) == "قول لعباس إني متأخر"
    assert "Abbas Hourani" in a.ask.prompts[0]
    assert a.english(got) is got and a.english("Open Spotify") == "Open Spotify" and len(a.ask.prompts) == 1


def test_when_no_model_answers_the_arabic_goes_on_as_it_is(capsys):
    got = arabic().english("احكيلي عن تاريخ عمان")
    assert got == "احكيلي عن تاريخ عمان" and original(got) == got


def test_what_is_for_him_when_others_talk():
    assert for_him("رد عليه وقله إني جاي") and for_him("شو بعث؟") and for_him("لأ") and not for_him("وين حطيت المفاتيح") and not for_him("قلبي بوجعني")


# ---------- answering ----------
def test_which_language_he_answers_in():
    a = Tongues([arabic()])
    ar, en = quickly("شو الساعة"), "what's the time?"
    assert a.answers_in(ar) and not a.answers_in(en)
    assert a.handle("Speak to me in Arabic, please") and a.answers_in(en)
    assert a.handle("answer in English from now on") and not a.answers_in(ar)
    assert a.handle("speak both") and a.answers_in(ar) and not a.answers_in(en)
    assert a.handle("How do you say good morning in Arabic?") is None
    a.on[0].voice = types.SimpleNamespace(ready=False)  # still being downloaded
    assert not a.answers_in(ar)


def test_his_ready_made_lines_need_no_model():
    a = arabic()
    assert a.line("One moment, sir.") in [l.format(user="سيدي") for l in STOCK["FILLERS"]]
    assert is_arabic(a.line("Right away, sir.")) and a.line("It's 5:45 PM, sir.") == "الساعة ستة إلا ربع سيدي."
    assert not a.ask.prompts


def test_every_list_of_lines_is_there():
    a = arabic()
    from jarvis import personality

    for name in STOCK:
        assert all(is_arabic(a.line(l.lstrip("~").format(user="sir", part="Good morning"))) for l in getattr(personality, name)), name
    assert not a.ask.prompts


def test_a_line_is_put_into_arabic_once():
    a = arabic(**{"Opening Spotify, sir.": "عم بفتح Spotify سيدي."})
    assert [a.line("Opening Spotify, sir.") for _ in range(3)] == ["عم بفتح Spotify سيدي."] * 3 and len(a.ask.prompts) == 1
    assert a.line("عم بفتح Spotify سيدي.") == "عم بفتح Spotify سيدي." and len(a.ask.prompts) == 1


def test_a_line_stays_english_when_it_cannot_be_done(capsys):
    assert arabic().line("Your report is ready.") == "Your report is ready."


@pytest.mark.parametrize("text,yes", [("فتحت Spotify", False), ("Opening Spotify.", True), ("تمام. Your report is ready now.", True), ("الـ meeting الساعة 5", False), ("5:45", False)])
def test_what_still_has_to_be_put_into_arabic(text, yes):
    assert needs(text) == yes


def test_what_others_wrote_goes_to_no_model():
    a = arabic(**{"Abbas says: ⟦1⟧ Shall I reply?": "عباس بيحكي: ⟦1⟧ أرد عليه؟"})
    text = f"Abbas says: {unkept('My secret is 1234.')} Shall I reply?"
    shown, spoken = a.reply(text, text)
    assert shown == spoken == "عباس بيحكي: My secret is 1234. أرد عليه؟"
    assert a.line(spoken) == spoken and len(a.ask.prompts) == 1  # nor afterwards, on its way out
    assert not any("secret" in p for p in a.ask.prompts)


def test_a_message_that_got_lost_on_the_way_is_said_in_english_with_it():
    a = arabic(**{"Abbas says: ⟦1⟧": "عباس بعث رسالة"})
    assert a.reply(f"Abbas says: {unkept('Hi')}", f"Abbas says: {unkept('Hi')}") == ("Abbas says: Hi", "Abbas says: Hi")


def test_a_long_answer_is_said_in_arabic_and_shown_as_it_is():
    a = arabic(**{"I found three.": "لقيت ثلاثة."})
    text = "# Three rackets\n" + "Details here. " * 60
    assert a.reply(text, "I found three.") == (text, "لقيت ثلاثة.")
    assert a.as_said("I found three.") == "لقيت ثلاثة."


def test_times_and_signs_are_said_in_words():
    assert speakable("5:45 PM").split() == ["ستة", "إلا", "ربع"] and time_in_words(17, 30) == "خمسة ونص" and "بالمية" in speakable("30%")
    assert split_sentences("كيفك؟ أنا تمام.") == ["كيفك؟", "أنا تمام."]


def test_a_download_that_breaks_off_goes_on_from_there(tmp_path):
    import hashlib
    from http.server import BaseHTTPRequestHandler, HTTPServer

    from jarvis.arabic_voice import _fetch

    whole, asked = bytes(range(256)) * 400, []

    class Slow(BaseHTTPRequestHandler):
        def do_GET(self):
            start = int((self.headers.get("Range") or "bytes=0-")[6:-1])
            asked.append(start)
            self.send_response(206 if start else 200)
            self.send_header("Content-Length", str(len(whole) - start))
            if start:
                self.send_header("Content-Range", f"bytes {start}-{len(whole) - 1}/{len(whole)}")
            self.end_headers()
            self.wfile.write(whole[start:start + 60000])  # and hangs up

        def log_message(self, *a):
            pass

    server = HTTPServer(("127.0.0.1", 0), Slow)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url, right = f"http://127.0.0.1:{server.server_port}/x", hashlib.sha256(whole).hexdigest()
    try:
        assert _fetch(url, right, tmp_path / "x").read_bytes() == whole and asked == [0, 60000]
        with pytest.raises(ValueError):
            _fetch(url, "0" * 64, tmp_path / "y")
        assert not list(tmp_path.glob("y*"))
    finally:
        server.shutdown()


def test_each_sentence_goes_to_the_voice_that_can_say_it():
    sp = StreamingSpeaker()
    sp.sample_rate = 24000
    sp.synth = lambda s, *a: np.full(3, 1.0)
    with pytest.raises(RuntimeError):
        sp._made("مرحبا", 1.0)
    sp.arabic = types.SimpleNamespace(ready=True, make=lambda text, rate, pace: np.full(3, 2.0))
    assert sp._made("فتحت Spotify", 1.0)[0] == 2.0 and sp._made("Opened Spotify.", 1.0)[0] == 1.0


# ---------- all of it ----------
class Bus(jmain.NullBus):
    def __init__(self):
        self.muted, self.call, self.sent = {"voice": False, "mic": False}, threading.Event(), []

    def publish(self, event, **data):
        self.sent.append((event, data))

    def all(self, event):
        return [d["text"] for e, d in self.sent if e == event]


def talk(monkeypatch, heard, knows=None, **kw):
    """The voice loop over `heard`, with a model that knows only `knows`."""
    model, real = Model(**(knows or {})), Brain.__init__

    def made(self, *a, **k):
        real(self, *a, **k)
        self.tongues.by("ar").ask = model
    monkeypatch.setattr(Brain, "__init__", made)
    monkeypatch.setitem(loop.CFG.raw, "languages", {"country": "962"})
    bus = Bus()
    said, _, brain = loop.talk(monkeypatch, heard, one_breath=[True], bus=bus, **kw)
    return said, bus, brain, model


def test_asked_in_arabic_answered_in_arabic(monkeypatch):
    said, bus, brain, model = talk(monkeypatch, ["شو الساعة؟", "what's the time?"])
    assert re.fullmatch(r"الساعة .+ سيدي\.", said[0]) and said[1].startswith("It's ") and not model.prompts
    assert bus.all("heard")[:2] == ["شو الساعة؟", "what's the time?"] and bus.all("reply")[0] == said[0]
    assert brain.tongues.now is None


def test_a_question_for_the_models(monkeypatch):
    asked = []

    def answer(self, text, decision, **kw):
        asked.append(self.build_prompt(text))
        from jarvis.brain import Reply
        return Reply("عمّان كان اسمها فيلادلفيا.", "عمّان كان اسمها فيلادلفيا.", decision, "x")
    monkeypatch.setattr(Brain, "answer", answer)
    said, bus, _, model = talk(monkeypatch, ["احكيلي عن تاريخ عمان", "tell me about rome"], {"احكيلي عن تاريخ عمان": "Tell me about the history of Amman"})
    assert "عمّان كان اسمها فيلادلفيا." in said and len(model.prompts) == 1
    assert "احكيلي عن تاريخ عمان" in asked[0] and "Jordanian" in asked[0] and "User: Tell me about the history of Amman" in asked[0]
    assert "Jordanian" not in asked[-1]


def test_yes_and_no_in_arabic(monkeypatch):
    acts = runner()
    talk(monkeypatch, ["shut down my pc", "لأ"], {}, actions=acts)
    assert ("power", "shutdown") not in acts.pc.calls
    acts = runner()
    talk(monkeypatch, ["shut down my pc", "آه"], {}, actions=acts)
    assert ("power", "shutdown") in acts.pc.calls


def test_goodbye_in_arabic(monkeypatch):
    said, bus, brain, _ = talk(monkeypatch, ["مع السلامة", "never reached"])
    assert said == [] and bus.all("heard") == ["مع السلامة"]


def test_salam_greets_him_and_a_clear_goodbye_closes_him():
    from jarvis.commands import classify

    for said in ("سلام", "سلام جارفيس", "سلام عليكم", "السلام عليكم"):
        assert quickly(said) == "hello" and classify(quickly(said)) != "quit", said
    for said in ("مع السلامة", "باي", "يلا سلام", "الله معك"):
        assert classify(quickly(said)) == "quit", said


def test_a_brain_without_it_is_as_before(monkeypatch):
    real = Brain.__init__

    def made(self, *a, **k):
        real(self, *a, **k)
        self.tongues = Tongues([])
    monkeypatch.setattr(Brain, "__init__", made)
    said, _, _ = loop.talk(monkeypatch, [loop.Q], one_breath=[True])
    assert said == [loop.ANSWER]


def test_typed_in_arabic(monkeypatch):
    brain, sp, bus = Brain(CFG, ask=loop.Ask("x")), loop.Voice(), Bus()
    brain.tongues.by("ar").ask = Model(**{"كم يوم لعيد الميلاد": "How many days until Christmas?"})
    lines = iter(["كم يوم لعيد الميلاد", "quit"])
    monkeypatch.setattr("builtins.input", lambda *a: next(lines))
    monkeypatch.setattr(Arabic, "line", lambda self, t: t if is_arabic(t) else "بالعربي")
    jmain.run_text(brain, sp, bus)
    assert bus.all("heard")[0] == "كم يوم لعيد الميلاد" and sp.said[0] == "بالعربي"


def test_the_name_ali_is_not_the_volume():
    assert quick("علي") is None and quick("علي الصوت") == "turn the volume up"  # to "who should I send it to?"


def test_half_a_minute_is_not_half_an_hour():
    assert quick("حط تايمر نص دقيقة") == "set a timer for 30 seconds" and quick("حط تايمر نص ساعة") == "set a timer for 30 minutes"
