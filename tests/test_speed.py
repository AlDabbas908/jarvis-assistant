import json
import stat
import sys
import threading
import time
from datetime import datetime

import pytest

from jarvis import main as jmain
from jarvis.brain import Brain
from jarvis.cache import ResponseCache, cacheable
from jarvis.codex_backend import run_codex
from jarvis.config import load_config
from jarvis.personality import FILLERS, instant_answer, pick
from jarvis.router import choose_route

CFG = load_config()
NOW = datetime(2026, 12, 21, 15, 42)
WX = {"place": "Amman", "temp": 14.2, "text": "Partly cloudy",
      "days": [{"text": "Rain", "max": 15.6, "min": 7.9, "rain": 70},
               {"text": "Clear sky", "max": 16.1, "min": 6.0, "rain": 5}]}


@pytest.mark.parametrize("said,expect", [
    ("What time is it?", "3:42 PM"),
    ("Jarvis, what's the date today", "21st of December"),
    ("what's the weather", "14 degrees in Amman"),
    ("what's the weather tomorrow", "Tomorrow in Amman: clear sky"),
    ("thank you", None),  # some stock reply, checked below
])
def test_instant_answers(said, expect):
    got = instant_answer(said, weather=WX, now=NOW)
    assert got
    if expect:
        assert expect in got


def test_rain_advice_and_real_questions_go_to_chatgpt():
    assert "umbrella" in instant_answer("what's the weather", weather=WX, now=NOW)
    assert instant_answer("what time does the pharmacy close", now=NOW) is None
    assert instant_answer("write me an email to my boss about the weather", now=NOW) is None
    assert instant_answer("what's the weather", weather=None, now=NOW) is None


def test_cache_rules(tmp_path):
    assert cacheable("what is the capital of australia")
    assert not cacheable("what's the latest news")
    assert not cacheable("explain it again")
    c = ResponseCache(tmp_path / "c.json")
    c.put("What is the capital of Australia?", "Canberra, sir.", "chat", "gpt-6-luna")
    assert ResponseCache(tmp_path / "c.json").get("what is the capital of australia")["answer"] == "Canberra, sir."
    c.put("what's on today", "x", "chat", "m")
    assert c.get("what's on today") is None


def test_saving_a_new_answer_leaves_out_expired_ones_even_if_never_asked_again(tmp_path, monkeypatch):
    from types import SimpleNamespace
    from jarvis import cache

    monkeypatch.setattr(cache, "time", SimpleNamespace(time=lambda: now))
    c = ResponseCache(tmp_path / "answers.json", ttl_hours=1)
    now = 10000
    c.put("How does fog form?", "Cooling air.", "chat", "test")
    now += 1
    c.put("How does salt dissolve?", "In water.", "chat", "test")
    now += 3599
    c.put("How does yeast work?", "Fermentation.", "chat", "test")
    assert c._items == ResponseCache(c.path)._items
    assert {row["answer"] for row in c._items.values()} == {"In water.", "Fermentation."}


class CountingAsk:
    def __init__(self):
        self.calls = []

    def __call__(self, prompt, **kw):
        self.calls.append(kw)
        return '{"route": "chat", "reason": "x"}' if "output_schema" in kw else "Canberra, sir."


def test_brain_answers_repeats_from_cache_and_uses_fast_mode(tmp_path):
    ask = CountingAsk()
    brain = Brain(CFG, ask=ask, cache=ResponseCache(tmp_path / "c.json"))
    q = "explain why canberra was chosen as the capital of australia"
    brain.answer(q)
    n = len(ask.calls)
    hit = brain.instant(q)
    assert hit and hit.text == "Canberra, sir." and hit.model == "cache" and len(ask.calls) == n

    brain.answer("think hard about this puzzle")
    assert ask.calls[-1]["service_tier"] == "fast"  # reasoning route is fast in config.yaml
    assert "service_tier" not in ask.calls[0]       # chat (Luna) is not


def test_short_requests_skip_the_router():
    ask = CountingAsk()
    assert choose_route("who painted the mona lisa", CFG, ask).route == "chat"
    assert ask.calls == []


@pytest.mark.parametrize("text,route", [
    ("draft an email to my landlord about the leak", "pc"),
    ("write a python script that renames my photos", "coding"),
    ("fix this error in my code", "coding"),
    ("should I buy a car or lease one, compare the pros and cons", "reasoning"),
    ("what's the capital of peru", "chat"),
])
def test_obvious_requests_are_routed_on_the_pc(text, route):
    ask = CountingAsk()
    assert choose_route(text, CFG, ask).route == route
    assert ask.calls == []  # no router call


def test_unclear_requests_still_ask_the_router():
    ask = CountingAsk()
    choose_route("tell me about the history of rome in detail please", CFG, ask)
    assert ask.calls and "output_schema" in ask.calls[0]


def test_humour_is_occasional():
    from jarvis.personality import FILLERS, pick
    plain = [l.format(user="sir") for l in FILLERS if not l.startswith("~")]
    assert all(pick(FILLERS, humour=0, user="sir") in plain for _ in range(50))
    brain = Brain(CFG, ask=CountingAsk())
    brain.humour = 0
    assert "No jokes" in brain.build_prompt("hi")
    brain.humour = 1
    assert "dry, understated remark" in brain.build_prompt("hi")


def test_silence_is_filled_while_a_model_works(monkeypatch):
    said = []

    class Speaker:
        def say(self, text):
            said.append(text)
    worker = threading.Thread(target=time.sleep, args=(0.4,))
    worker.start()
    jmain._fill_silence(lambda t: (worker.join(t), not worker.is_alive())[1], CFG.routes["chat"], Speaker(),
                        "sir", after=0.05)
    assert len(said) == 1 and not worker.is_alive()


FAKE = r'''#!/usr/bin/env python3
import sys
a = sys.argv[1:]
out = a[a.index("--output-last-message") + 1]
if "service_tier=fast" in a:
    sys.stderr.write("service tier not supported\n"); sys.exit(1)
open(out, "w").write("ok " + " ".join(a))
'''


@pytest.mark.skipif(sys.platform == "win32", reason="fake CLI uses a shebang script")
def test_fast_mode_falls_back_to_standard_when_refused(tmp_path):
    exe = tmp_path / "codex"
    exe.write_text(FAKE)
    exe.chmod(exe.stat().st_mode | stat.S_IEXEC)
    out = run_codex("hi", model="gpt-6.2-sol", workdir=tmp_path, command=str(exe), service_tier="fast")
    assert out.startswith("ok") and "service_tier" not in out


@pytest.mark.parametrize("said", [
    "why", "why is that", "what about France", "and the second one", "is he still alive",
    "how about in winter", "so what does that mean", "tell me more about her", "what did you mean",
    "but why does it matter so much to the economy",
])
def test_follow_ups_are_never_cached(said):
    assert not cacheable(said)


@pytest.mark.parametrize("said", ["who is winning the match", "what's the score in the final", "what's the price of gold", "how much is bitcoin worth",
                                  "what's the exchange rate for the dollar", "is the big library open on sundays", "is the pharmacy closed"])
def test_what_changes_within_the_day_is_never_cached(said):
    assert not cacheable(said)


@pytest.mark.parametrize("said", [
    "explain why canberra was chosen as the capital of australia",
    "who was the first president of the united states", "how tall is mount everest",
])
def test_standalone_questions_are_cached(said):
    assert cacheable(said)


def test_old_cached_follow_ups_are_ignored(tmp_path):
    c = ResponseCache(tmp_path / "c.json")
    c._items["why"] = {"answer": "Because of the rain.", "route": "chat", "model": "m", "at": time.time()}
    assert c.get("Why?") is None


def test_humour_setting_also_covers_stock_lines():
    from jarvis import personality
    cfg = load_config()
    cfg.raw["personality"] = {"humour": 0}
    try:
        Brain(cfg, ask=CountingAsk(), actions=None)
        plain = [l for l in FILLERS if not l.startswith("~")]
        assert all(pick(FILLERS, user="{user}") in plain for _ in range(100))
    finally:
        personality.HUMOUR_RATE = 0.2


WX3 = {"place": "Amman", "temp": 14, "text": "Partly cloudy", "icon": "partly", "days": [
    {"date": "2026-12-22", "text": "Partly cloudy", "max": 16, "min": 7, "rain": 10},
    {"date": "2026-12-23", "text": "Rain", "max": 12, "min": 6, "rain": 80},
    {"date": "2026-12-24", "text": "Clear", "max": 13, "min": 5, "rain": 0}]}


@pytest.mark.parametrize("said,starts", [
    ("will it rain today", "No, sir. 10 percent"), ("do I need an umbrella tomorrow", "Very likely, sir. 80 percent"),
    ("will it rain on Thursday", "No, sir. 0 percent chance of rain in Amman on Thursday"),
    ("what's the weather on Thursday", "Thursday in Amman: clear"), ("what's the weather", "It's 14 degrees in Amman"),
    ("what's the weather and do I need a jacket", "It's 14 degrees in Amman"), ("what's the weather and is it going to rain", "It's 14 degrees in Amman"),
])
def test_weather_answers_what_was_asked(said, starts):
    assert instant_answer(said, weather=WX3).startswith(starts)


@pytest.mark.parametrize("said", ["what causes bad weather", "how is the weather formed", "what's the weather this weekend",
                                  "what's the weather and what's on my calendar", "what's the weather today and do I have homework",
                                  "will it rain on Sunday"])
def test_weather_it_cannot_answer_goes_to_chatgpt(said):
    assert instant_answer(said, weather=WX3) is None


def test_weather_elsewhere_is_not_answered_with_home():
    class Service:
        def latest(self):
            return WX3

        def at(self, city):
            return dict(WX3, place="London", temp=5) if city == "london" else None

    brain = Brain(CFG, ask=CountingAsk(), actions=None, weather=Service())
    assert "5 degrees in London" in brain.instant("What's the weather in London?").text
    assert "14 degrees in Amman" in brain.instant("What's the weather in Amman?").text
    assert brain.instant("What's the weather in Atlantis?") is None


def test_his_name_alone_is_answered():
    assert instant_answer("Hey Jarvis.") == instant_answer("Jarvis?") == "Yes, sir?"


def test_speech_keeps_file_names_and_shortens_links():
    from jarvis.brain import clean_for_speech
    assert clean_for_speech("Edit my_file_name.py, see https://www.example.com/a?b=c. It is **bold** and _soft_.") == \
        "Edit my_file_name.py, see example.com. It is bold and soft."


def test_weather_follow_up_stays_on_the_place():
    class Service:
        def latest(self):
            return WX3

        def at(self, city):
            return dict(WX3, place=city.title())

    brain = Brain(CFG, ask=CountingAsk(), actions=None, weather=Service())
    brain.instant("what's the weather in London")
    assert "London tomorrow" in brain.instant("will it rain tomorrow").text
    assert "London" in brain.instant("what's the weather on Thursday").text
    brain.instant("what time is it")
    assert "Amman" in brain.instant("will it rain tomorrow").text


def test_cold_brain_loads_only_the_recognisers_it_needs(tmp_path):
    from pathlib import Path
    from tools.speed import prepare, sample

    code = tmp_path / "code"
    prepare(Path(jmain.__file__).resolve().parents[1], code)
    loaded = sample(code, mode="modules", seconds=0)
    assert "jarvis.partner" not in loaded["imported"] and "jarvis.partner" in loaded["ready"]
    assert "jarvis.centre" not in loaded["ready"]
    assert {"jarvis.reminders", "jarvis.guard"} <= set(loaded["ready"])
    heavy = {"PIL.Image", "lxml.etree", "jarvis.word_comments", "jarvis.references.lookup", "jarvis.lab_results.workbook"}
    assert not heavy.intersection(loaded["ready"])
    assert "jarvis.subtitles" in loaded["ready"] and "jarvis.subtitle_switch" not in loaded["ready"]


def test_ordinary_answer_skips_feature_search_but_denial_still_checks(monkeypatch):
    from jarvis import abilities

    searched = []
    monkeypatch.setattr(abilities, "about", lambda text, said: searched.append(text) or [])
    assert abilities.second_look(None, "why is the sky blue", "Sunlight scatters in the air.") == ""
    assert searched == []
    assert abilities.second_look(None, "show my week", "I can't show your week.") == ""
    assert searched == ["show my week"]
