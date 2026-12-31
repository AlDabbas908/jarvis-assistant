"""Friday: she does what Jarvis does in her own voice and manner, and her name stays a day of the week."""
import types

import numpy as np
import pytest

import test_guide
from test_guide import everything  # noqa: F401  (a fixture)
from test_ultron import Loud, brain

import jarvis.main as jmain
from jarvis import cast, friday, personality
from jarvis.cast import Cast
from jarvis.commands import classify
from jarvis.guide import FEATURES
from jarvis.hud import EventBus, HudSpeaker
from jarvis.voice_in import WakeWord
from jarvis.voice_out import StreamingSpeaker


@pytest.fixture(autouse=True)
def jarvis_again():
    yield
    personality.speak_as(None)


def make(who="jarvis", said="", awaited=False, **kw):
    c = Cast(**kw)
    if who != "jarvis":
        c.handle({"friday": "Hey Friday", "ultron": "Wake up Ultron"}[who])
    c.lately, c.spoke_at = lambda: (said, awaited), c.now()
    return c


# ---------- who is called ----------
CALLS = ["Hey Friday", "Hey, Friday!", "Hello Friday.", "Hey Jarvis, switch to Friday", "Switch to Friday", "Jarvis, hand over to Friday", "Wake up Friday", "Friday, wake up", "I want to talk to Friday",
         "Can you bring in Friday please", "Friday mode", "Let Friday take over", "F.R.I.D.A.Y., wake up", "good morning Friday", "Get me Friday", "Friday, are you there?", "replace Jarvis with Friday"]
THE_DAY = ["Friday", "Friday.", "On Friday", "What's on Friday?", "Remind me Friday", "Move it to Friday", "change it to Friday", "Make it Friday", "switch it to Friday", "Switch the meeting to Friday", "Friday works",
           "ok Friday", "Okay, Friday", "Friday, please", "what about Friday", "next Friday", "Is it Friday?", "Happy Friday", "thank God it's Friday", "Friday at 5", "call Omar on Friday", "Friday morning",
           "book padel for Friday", "go to Friday", "cancel Friday", "Friday night", "no, Friday", "Play Friday", "play Friday by Rebecca Black", "I'm free on Friday", "Good Friday", "change to Friday"]


@pytest.mark.parametrize("said", CALLS)
@pytest.mark.parametrize("who", ["jarvis", "ultron"])
def test_she_comes_when_called(who, said):
    c = make(who)
    assert c.wants(said) == "friday" and c.handle(said)[1]["to"] == "friday" and c.who == "friday"


@pytest.mark.parametrize("said", THE_DAY)
@pytest.mark.parametrize("who", ["jarvis", "friday", "ultron"])
def test_the_day_calls_nobody(who, said):
    c = make(who, "What's on my calendar?\nDentist on Thursday at 4.")
    assert c.wants(said) is None and c.calls_over(said) is None
    assert "friday" in c.clean(said).lower()


@pytest.mark.parametrize("said", ["Switch to Friday", "I want Friday", "get me Friday"])
def test_while_days_are_talked_about_it_is_the_day(said):
    assert make(said="Add dentist on Thursday\nDone, Thursday at 4.").wants(said) is None
    assert make(said="Send it\nShall I?", awaited=True).wants(said) is None
    assert make(said="Open Spotify\nOpened Spotify.").wants(said) == "friday"
    c = make(said="Add dentist on Thursday\nDone.")
    c.spoke_at -= 3600
    assert c.wants(said) == "friday"  # that was an hour ago


@pytest.mark.parametrize("said", ["Switch back to Jarvis", "Jarvis, come back", "Friday, get me Jarvis", "Thanks Friday, switch to Jarvis", "Hand over to Jarvis", "bring Jarvis back", "I want Jarvis", "Friday, you can go",
                                  "let me talk to Jarvis", "go back to normal", "Friday, take a break", "Can you switch to Jarvis please", "swap back to Jarvis"])
def test_jarvis_comes_back(said):
    c = make("friday")
    assert c.wants(said) == "jarvis" and c.handle(said)[1]["to"] == "jarvis" and not c.on and c.voice is None


@pytest.mark.parametrize("said", ["Hey Jarvis", "Jarvis, open Spotify", "Jarvis, help me with this", "goodbye", "Friday, stop", "shut down", "yes", "come back", "take a break", "go back", "Who is Jarvis?"])
def test_she_stays_through_the_rest(said):
    assert make("friday").wants(said) is None


def test_and_ultron_can_push_her_out():
    c = make("friday")
    assert c.handle("Wake up Ultron")[1]["to"] == "ultron" and c.handle("Hey Friday")[1]["to"] == "friday" and c.handle("Jarvis, come back")[1]["to"] == "jarvis"


def test_calling_her_twice_changes_nothing():
    c = make("friday")
    said, more = c.handle("Hey Friday")
    assert more == {} and c.who == "friday" and said


# ---------- her name in what is asked ----------
@pytest.mark.parametrize("said,left", [
    ("Friday, open Spotify", "open Spotify"), ("Hey Friday, what's the time?", "what's the time?"), ("Hey Friday what's the time", "what's the time"), ("Friday, what's on my calendar?", "what's on my calendar?"),
    ("Friday can you open Word", "can you open Word"), ("Friday, is it going to rain?", "is it going to rain?"), ("Friday, I need help with physics", "I need help with physics"),
    ("What's the time, Friday?", "What's the time?"), ("Pause, Friday", "Pause"), ("Open Spotify, Friday", "Open Spotify"), ("Am I free on Friday, Friday?", "Am I free on Friday?"), ("Thanks, Friday.", "Thanks."), ("Thanks Friday", "Thanks"), ("Good night, Friday", "Good night"), ("Yes, Friday.", "Yes."), ("Friday, stop", "stop"),
    ("Friday, remind me on Friday to call Omar", "remind me on Friday to call Omar"), ("What's due tomorrow, Friday?", "What's due tomorrow?"), ("F.R.I.D.A.Y., open Word", "open Word"), ("Friday!", "Jarvis"),
    # the day
    ("Friday, the 25th", None), ("Friday, I have a test", None), ("Friday at 5, remind me to call Omar", None), ("What's on Friday?", None), ("Remind me Friday to call Omar", None), ("Friday we have a test", None),
    ("not Thursday, Friday", None), ("Aqaba, Friday", None), ("The gym, Friday", None), ("What do I have on, Friday?", None), ("No, Friday", None), ("What lessons do I have, Friday?", None), ("What's due Friday?", None), ("Friday what's on my calendar", None),
    ("Is the test Thursday or Friday?", None), ("Move padel to Friday, please", None), ("What's the weather Friday?", None), ("Wake me at 7 Friday", None), ("Friday, 5 pm", None), ("Friday, not Thursday", None),
])
def test_her_name_is_looked_past_and_the_day_is_not(said, left):
    assert make("friday").clean(said) == (left or said)
    assert make().clean(said) == said


def test_an_answer_of_one_word_is_the_day():
    asked = make("friday", "Remind me to call Omar\nWhen should I remind you?")
    assert asked.clean("Friday") == "Friday" and asked.clean("Friday.") == "Friday."
    assert make("friday", "x\nShall I?", awaited=True).clean("Friday") == "Friday"
    assert make("friday", "Open Word\nOpened Word.").clean("Friday") == "Jarvis"  # her name alone: she answers


def test_called_with_a_request_she_comes_and_does_it():
    for who in ("jarvis", "ultron"):
        said, more, rest = make(who).calls_over("Hey Friday, open Spotify")
        assert more["to"] == "friday" and rest == "open Spotify" and said
    for said in ("Hey, Friday works for me", "Friday, open Spotify", "Okay Friday, 5 pm", "Hey Friday is the test", "Hi, Friday at 5?", "What's the time?"):
        assert make().calls_over(said) is None
    assert make("friday").calls_over("Hey Friday, open Spotify") is None


# ---------- waking ----------
@pytest.mark.parametrize("said,off,on", [("Hey Friday", "greeted", "name"), ("Hey, Friday, what's the", "greeted", "asked"), ("a Friday,", "greeted", "name"), ("A Friday in May", "", ""), ("Friday", "", "name"), ("Friday, what's the", "", "asked"), ("Friday, open", "", "asked"),
                                         ("Friday we have a test", "", ""), ("On Friday", "", ""), ("Okay, Friday", "", ""), ("Thanks Friday", "", ""), ("Hey, Friday works", "", ""), ("Is it Friday", "", ""),
                                         ("Good morning, Friday", "greeted", "greeted"), ("Friday is the last day", "", ""), ("", "", "")])
def test_what_wakes_him_by_her_name(said, off, on):
    assert (make().called(said), make("friday").called(said)) == (off, on)


def test_the_wake_word_asks_for_her_too():
    w = WakeWord.__new__(WakeWord)
    said = [np.zeros(1280, dtype=np.int16)]
    w.hear = lambda audio: "Hey Friday"
    assert w._called(said) == ""
    w.also = make().called
    assert w._called(said) == "greeted"
    w.hear = lambda audio: "Hey Jarvis"
    assert w._called(said) == "name"


def test_talk_of_the_day_that_woke_her_is_dropped():
    c = make("friday")
    assert c.overheard("Friday, we have a test") and c.overheard("Friday the shops are closed")
    assert c.overheard("Friday, I'm at my cousin's")
    assert c.overheard("Friday, my passport expires") and not c.overheard("Friday, my passport expires on 14 March 2031")
    assert not any(c.overheard(t) for t in ("Friday, I'm sharing my screen", "Friday, I'm done sharing", "Friday, open Spotify", "Friday what's the time", "Hey Friday", "Jarvis, open Spotify", "Friday, switch to Jarvis"))


# ---------- nothing else changes ----------
@pytest.mark.parametrize("feature,said", [(f, f.say[0]) for f in FEATURES if f.key != "friday"], ids=lambda x: x if isinstance(x, str) else x.key)
def test_she_can_do_what_jarvis_can(everything, feature, said):  # noqa: F811
    everything.instant("Hey Friday")
    if feature.key == "last_failure":  # after some talk he only answers this about a failure of just now
        everything.went_wrong.remember(("timeout", "", ""))
    left = everything.cast.clean(f"Friday, {said}")
    if feature.key != "ultron":
        assert left == said
    entry = test_guide.understood(everything, left)
    planned = entry["route"] == "pc" and "steps" not in entry and any(n.startswith(("tool:", "local:pipeline")) for n in feature.uses)
    assert feature.key in test_guide.shown_by(entry) or planned, entry


def test_closing_and_stopping_work(everything):  # noqa: F811
    assert everything.command("Hey Friday, stop") == "stop" and everything.command("Hey Friday") is None
    everything.instant("Hey Friday")
    assert everything.command("Goodbye, Friday") == everything.command("Friday, shut down") == everything.command("good night Friday") == "quit"
    assert everything.command("Friday, stop") == "stop" and everything.command("Friday, switch to Jarvis") is None


def test_she_asks_first_and_a_yes_is_a_yes(everything):  # noqa: F811
    everything.instant("Hey Friday")
    assert "?" in everything.instant("Shut down my PC").text and everything.actions.awaiting()
    assert everything.confirms("Yes, Friday") and not everything.confirms("Friday")


# ---------- her manner ----------
def test_only_a_spoken_answer_is_in_her_manner():
    from jarvis.router import Decision

    b, prompts = brain(["Sure."] * 2)
    b.instant("Hey Friday")
    b.answer("Why is the sky blue?", Decision("chat", "test"))
    assert "not Jarvis but Friday" in prompts[0] and "[[do]]" in prompts[0] and 'Never say "sir"' in prompts[0]
    b.instant("Switch back to Jarvis")
    b.answer("Why is grass green?", Decision("chat", "test"))
    assert "not Jarvis but Friday" not in prompts[1] and "handed back" in prompts[1]


def test_she_uses_the_first_name_or_none():
    named, unnamed = make("friday", friend="Mohammed Alsalem"), None
    assert "Call the user Mohammed," in named.about()
    said = {personality.pick(personality.GREETINGS, user="sir", part="Good morning") for _ in range(60)}
    assert "Hi, Mohammed!" in said and not any("sir" in s or "{" in s for s in said)
    unnamed = make("friday")
    said = {personality.pick(personality.GREETINGS, user="sir", part="Good morning") for _ in range(60)} | {unnamed._say(friday.HERE) for _ in range(40)}
    assert "Hi!" in said and not any("{" in s or " ," in s or s.startswith(",") for s in said)


def test_lines_written_for_jarvis_lose_the_sir():
    assert personality.in_character("Sent, sir.") == "Sent, sir."
    c = make("friday")
    assert personality.in_character("Sent, sir.") == "Sent."
    assert personality.in_character("Done, sir.") in friday.LINES["ALL_DONE"]
    assert personality.in_character("Sir, your timer is up.") == "Your timer is up."
    assert personality.in_character("It's 14 degrees, sir, and sunny.") == "It's 14 degrees, and sunny."
    assert personality.in_character('It says "Good morning, sir."') == 'It says "Good morning, sir."'
    assert personality.in_character("Sir Isaac Newton did.") == "Sir Isaac Newton did."
    c.handle("switch to Jarvis")
    assert personality.in_character("Sent, sir.") == "Sent, sir."


def test_every_line_can_be_said_and_is_no_command():
    more = [l for _, first, then in cast.SCENES.values() for l in first + then] + friday.ALREADY + friday.IN_PASSING
    for name, lines in friday.LINES.items():
        assert isinstance(getattr(personality, name), list) and len(set(lines)) == len(lines)
    closing = sum((friday.LINES[n] for n in ("GOODBYES", "GOOD_NIGHTS", "ENDINGS")), [])
    for friend in ("Mohammed", ""):
        c = Cast(friend=friend)
        for line in [l for ls in friday.LINES.values() for l in ls] + friday.ACKS + friday.LEADS + more:
            said = c._lines([line])[0].removeprefix("~").format(user="sir", name="Jarvis", part="Good morning")
            assert classify(said) is None or line in closing, said


def test_she_has_a_line_for_whatever_jarvis_and_ultron_have():
    from jarvis import ultron

    assert set(friday.LINES) == set(ultron.LINES)


# ---------- the hand-over and the voice ----------
def test_one_makes_way_and_the_other_speaks(everything, monkeypatch):  # noqa: F811
    monkeypatch.setattr(cast, "SCENES", {k: (0.1, *v[1:]) for k, v in cast.SCENES.items()})
    bus, inner = EventBus(), Loud()
    speaker = inner.outer = HudSpeaker(inner, bus)
    page, seen = bus.subscribe(), []
    jmain.respond(everything, speaker, "Hey Friday, what time is it?", bus, source="typed")
    assert [s[1] for s in inner.said] == [False, True, True] and "It's" in inner.said[2][0] and "sir" not in inner.said[2][0]
    assert bus.character == "friday" and bus.state == "idle" and speaker.scene is False
    jmain.respond(everything, speaker, "Switch back to Jarvis", bus, source="typed")
    assert [s[1] for s in inner.said[-2:]] == [True, False] and bus.character == "jarvis"
    while not page.empty():
        seen.append(page.get())
    assert [e["who"] for e in seen if e["event"] == "character"] == ["friday", "jarvis"]
    assert [e.get("who") for e in seen if e["event"] == "reply"] == ["Friday", "Friday", None]


def test_an_engine_without_her_voice_makes_its_own_higher():
    class S(StreamingSpeaker):
        def synth(self, sentence, pace=1.0):
            self.pace = pace
            return np.full(1000, 0.1, dtype=np.float32)
    s = S()
    s.become(friday.VOICE)
    assert len(s._made("Hello.", 1.0)) < 800 and s.pace < 0.8
    s.has = lambda voice: voice == friday.VOICE.kokoro
    s.become(friday.VOICE)
    assert len(s._made("Hello.", 1.0)) == 1000 and 0.9 < s.pace < 1


def test_her_voice_is_made_louder_but_never_cut_off():
    assert np.isclose(friday.VOICE.shape(np.full(10, 0.1), 24000), 0.125).all() and np.max(friday.VOICE.shape(np.full(10, 0.9), 24000)) <= 0.971
    assert not friday.VOICE.shape(np.zeros(10), 24000).any() and len(friday.VOICE.shape(np.zeros(0), 24000)) == 0


def test_kokoro_says_it_in_her_accent():
    from jarvis.voice_out import KokoroSpeaker

    s, made = KokoroSpeaker.__new__(KokoroSpeaker), []
    StreamingSpeaker.__init__(s)
    s.voice, s.lang, s.speed = "bm_george", "en-gb", 1.15
    s.tts = types.SimpleNamespace(get_voices=lambda: ["bm_george", "bm_lewis", "af_heart"], create=lambda t, voice, speed, lang: (made.append((voice, lang)) or np.zeros(10, dtype=np.float32), 24000))
    for guise in (None, friday.VOICE, cast.OTHERS["ultron"].VOICE):
        s.become(guise)
        s._made("Hello.", 1.0)
    assert made == [("bm_george", "en-gb"), ("af_heart", "en-us"), ("bm_lewis", "en-gb")]
