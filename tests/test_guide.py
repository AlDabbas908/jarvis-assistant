""" "What can you do?": the guide, its tips, and whether what it says is true.

The first part keeps the guide right as Jarvis grows. If it fails after you added something, add a line to FEATURES
in jarvis/guide.py (or to NOT_SHOWN, with the reason it isn't listed)."""
import json
import re
import time
import types
from datetime import datetime, timedelta
from pathlib import Path

import pytest
import yaml

import jarvis.main as jmain

_own_print = vars(jmain).get("print")
import live_tasks

if _own_print is None:
    del jmain.print  # live_tasks silences it
import test_messages
import test_photo
import test_selection
import together
from test_stage import stage as make_stage

from jarvis.actions.runner import TOOLS, Action
from jarvis.brain import Brain
from jarvis.centre import Centre
from jarvis.codex_backend import CodexError
from jarvis.config import load_config
from jarvis.guide import FEATURES, NOT_SHOWN, TOPICS, UNTRIED, Guide, shown_by
from jarvis.hud import EventBus, Hud
from jarvis.hud.floating import Floating
from jarvis.playlist_maker import Playlist
from jarvis.hud.wallpaper import Wallpaper
from jarvis.hud.window import AppWindow

ROOT = Path(__file__).resolve().parent.parent
NAMES = {n.partition("/")[0] for f in FEATURES for n in f.uses}


# ---------- nothing is left out ----------
def test_every_action_is_in_the_guide():
    assert {f"tool:{t}" for t in TOOLS} - NAMES - set(NOT_SHOWN) == set()


def test_no_setting_section_is_silently_replaced():
    tree = yaml.compose((ROOT / "config.yaml").read_text(encoding="utf-8"))
    sections = [key.value for key, _ in tree.value]
    assert len(sections) == len(set(sections))


def test_every_part_of_the_config_is_in_the_guide():
    cfg = yaml.safe_load((ROOT / "config.yaml").read_text(encoding="utf-8"))
    parts = {k for k, v in cfg.items() if isinstance(v, dict) and "enabled" in v} | {"guide"}
    assert {f"section:{p}" for p in parts} - {f"section:{f.section}" for f in FEATURES} - set(NOT_SHOWN) == set()


def test_every_kind_of_answer_made_on_the_pc_is_in_the_guide():
    code = "".join(p.read_text(encoding="utf-8") for p in (ROOT / "jarvis").glob("*.py"))
    kinds = set(re.findall(r'"local": "(\w+)"', code)) | set(re.findall(r'_did\([^\n]*, "(\w+)"\)', code))
    assert {"quiz", "windows", "file", "pipeline"} <= kinds
    assert {f"local:{k}" for k in kinds} - NAMES - set(NOT_SHOWN) == set()


def test_the_list_itself_is_in_order():
    keys = [f.key for f in FEATURES]
    assert len(keys) == len(set(keys)) and {f.topic for f in FEATURES} == set(TOPICS)
    assert not NAMES & set(NOT_SHOWN) - {"local:instant_answer"}
    for f in FEATURES:
        assert f.say and f.can[0].islower() and not f.can.endswith(".")
        for n in f.uses + f.after:
            kind, _, value = n.partition("/")[0].partition(":")
            assert kind in ("local", "route", "tool", "has") and (kind != "tool" or value in TOOLS), n


# ---------- and what it says works ----------
@pytest.fixture
def everything(tmp_path, monkeypatch, request):
    """Jarvis with all of it switched on, where nothing is real and no model answers."""
    brain, _ = together.everything(tmp_path, monkeypatch)
    brain.services.ask = lambda *a, **k: (_ for _ in ()).throw(CodexError("no model in this test", "missing"))
    assert not brain.subtitles.mac  # together supplies the Windows stand-in on either host
    request.addfinalizer(brain.subtitles.close)
    brain.actions.pc.spotify_volume = lambda how, amount: amount
    whatsapp = brain.actions.messages.whatsapp  # the examples name family, never a real person
    whatsapp.people = [*whatsapp.people, "Dad"]
    whatsapp.chats += [test_messages.chat(who, "See you at home", 1) for who in ("Mum", "Dad")]
    brain.selection = test_selection.Selection(test_selection.FakeDesk("Some text he highlighted."))
    brain.dictation.can_hear = True
    brain.stage.floating = Floating(EventBus(), brain.stage, command=["-"])
    brain.stage.wallpaper = Wallpaper(EventBus(), tmp_path / "wallpaper", browsers=lambda: ["edge"], windows=object())
    brain.stage.centre = Centre(brain.stage)
    window = brain.stage.own_window = AppWindow(EventBus(), tmp_path / "window")
    window.mine = window.in_front = window.fill = lambda *a: True
    window.move, window.full = window.mine, True
    brain.ask_page.front, brain.ask_page.browser_first = lambda: ("https://shop.example.com/laptops", "Laptops"), lambda: True  # and no other example may be taken for a question about it
    return brain


def _a_photo(b):
    """One has just come from the phone, with what is said next."""
    b.away_speaker = types.SimpleNamespace(computer=False)
    b.photos.take(test_photo.picture())


def _a_sketch(b):
    b.away_speaker = types.SimpleNamespace(computer=False)
    b.sketches.take(test_photo.picture())


def _two_corrections(b):
    from jarvis.corrections import Correction

    b.corrections.items = [Correction(f"I won't show you the {x}.", f"stop showing me the {x}", 1.0) for x in ("orals", "lyrics")]
    b.instant("What have I corrected?")


# What has to be so for an example to mean anything.
FIRST = {
    "Go back three questions": together.three_questions,
    "What was my last question?": together.after_a_sum,
    "What did you ask me?": lambda b: b.instant("Close Spotify"),
    **{said: together.after_a_sum for said in ("Are you sure?", "Is that really right?", "Check that again")},
    **{said: together.pdf_in_front for said in ("Underline inflation on page 1", "Add a note here saying check the figures", "Highlight every mention of inflation in this PDF")},
    **{said: together.word_source for f in FEATURES if f.key == "pdf_to_word" for said in f.say},
    **{said: together.selected_pdf for f in FEATURES if f.key in ("pdf_pages", "pdf_stamps") for said in f.say},
    "Do it when the internet is back": together.without_internet,
    "What are you keeping for later?": lambda b: together.without_internet(b, kept=True),
    "Forget that one": lambda b: together.without_internet(b, kept=True),
    "Put 'lock my PC' on my phone": together.with_phone_buttons,
    "Take that button off": lambda b: together.with_phone_buttons(b, one=True),
    "Make my grade calculator an app": lambda b: with_a_tool(b),
    "Send my grade calculator to a friend": lambda b: with_a_tool(b),
    **{said: lambda b: b.instant("Open my command centre") for said in ("Move the music to the top left", "Make the weather bigger", "Swap my day and the messages", "Close the command centre")},
    "Paste my absence email": lambda b: b.instant("Save this as my absence email"),
    "Read my notes": lambda b: b.instant("Note this down: buy milk"),  # with none of his own it may be a school one
    "Measure it again": lambda b: b.game_tuner.kept["games"].append({"id": "a", "game": "Rocket League", "at": datetime.now().isoformat(), "state": "done", "changes": []}),
    **{said: lambda b: b.mods.kept["mods"].append({"id": "a", "game": "Minecraft", "key": "minecraft:a", "kind": "minecraft", "root": "", "mod": "x", "name": "Sodium", "version": "", "needed": False, "needs": [], "loader": False, "files": [], "dirs": []})
       for said in ("Take that mod out", "What mods do I have?")},
    "What did I miss?": lambda b: setattr(b.gaming, "playing", "Rocket League"),
    "What's left to pack?": lambda b: b.instant("I'm going to Petra from Friday to Sunday"),
    "Help me with this question": lambda b: setattr(b.selection.desk, "text", ""),  # nothing highlighted
    "Delete the email from the book shop": lambda b: b.actions.outlook.inbox.append(live_tasks.Mail("Sara Khoury", "Lab notes", "Here they are.", 1)),
    "What should I say back to Dad?": lambda b: setattr(b.replies, "ask", lambda prompt, schema: '{"options": ["Yes", "No"]}'),
    "How should I reply to this email?": lambda b: (b.actions.outlook.inbox.append(live_tasks.Mail("Sara Khoury", "Lab notes", "Can you send yours?", 1)),
                                                      setattr(b.replies, "ask", lambda prompt, schema: '{"options": ["Say yes", "Say no"]}')),
    "Less piano": lambda b: b.playlists._keep(Playlist("spotify:playlist:" + "A" * 22, "Calm Study", "calm study music", 60, [{"uri": "x", "title": "Nights", "artist": "", "ms": 1}], time.time())),
    **{said: lambda b: [b.ways.note("Open Toldun", [])] + [b.ways.note("Open Toldun", [{"tool": "power", "target": "restart", "error": "It wouldn't."}])]
       for said in ("Try it another way", "Is there another way?", "That didn't work, try something else")},  # one he won't, as the others need a model
    "Leave the call": lambda b: b.instant("Join my Discord call"),
    "Stop interpreting": lambda b: b.instant("Interpret between English and Spanish"),
    "Did I get this right?": _a_photo, "Add these to my calendar": _a_photo,
    **{said: lambda b: b.instant("Save this for later") for said in ("Explain what I saved", "What did I save for later?")},
    "Where were we?": lambda b: b.instant("Read this page to me"),
    "Read this page to me": lambda b: setattr(b.selection.desk, "text", ""),
    **{said: lambda b: b.instant("Track my uni applications: UCL and Leeds") for said in ("How are my uni applications going?", "What's next for UCL?", "UCL is due on 15 January")},
    "Forget the second one": _two_corrections,
    **{said: lambda b: setattr(b.actions.toddle, "on_page", lambda *a, **k: None) for said in ("Any marks back?", "How did I do on my economics IA?")},
    **{said: lambda b: b.on_watch.act("the Claude tab", "press Allow whenever it asks") for said in ("Are you still watching it?", "Stop watching")},
    **{said: lambda b: setattr(b.inbox, "ask", lambda prompt, schema: '{"reply": [], "yours": [], "away": []}') for said in ("Sort my inbox", "Clean up my emails", "Get my inbox under control")},
    "What are you waiting for?": lambda b: b.reactions.act(Action("when_happens", "back", text="open Spotify")),
    "How's the research going?": lambda b: b.instant("Look into electric scooters"),
    **{said: lambda b: setattr(b.errands, "plan", lambda prompt, schema: "{}") for said in ("Write me an economics IA, do the research, perfect it and grade it", "Perfect my maths IA and mark it")},
}


def with_a_tool(brain):
    from gadget_samples import GRADES

    from jarvis.gadget_page import read

    brain.gadgets.take_in("Grade calculator", read(GRADES), "a friend")


def understood(brain, said):
    """What `said` comes to, as its log entry would show, with no model: what was done, or where it was sent."""
    assert brain.command(said) is None
    FIRST.get(said, lambda b: None)(brain)
    reply = brain.instant(said)
    decision = None if reply else brain.local_route(said)
    if decision and decision.route == "pc":
        try:
            reply = brain.answer(said, decision)
        except CodexError:
            pass  # it gets as far as the model that plans it
    if reply:
        return {"text": said, "route": reply.decision.route, **reply.details}
    job = brain.selection.wanted(said)
    return {"text": said, "route": decision.route if decision else None, **({"highlighted_chars": len(job.text)} if job else {})}


@pytest.mark.parametrize("feature,said", [(f, s) for f in FEATURES for s in f.say], ids=lambda x: x if isinstance(x, str) else x.key)
def test_every_example_is_understood(everything, feature, said):
    entry = understood(everything, said)
    planned = entry["route"] == "pc" and "steps" not in entry and any(n.startswith(("tool:", "local:pipeline")) for n in feature.uses)
    seen = shown_by(entry)
    assert feature.key in seen or planned, entry
    # A generic PC route only counts if no local handler intercepted the turn.
    assert seen == [feature.key] or (planned and not entry.get("local") and not seen), entry


@pytest.mark.parametrize("said,route,local", together.EARLIER_ROUTES)
def test_old_words_and_new_neighbours(everything, said, route, local):
    entry = understood(everything, said)
    assert (entry["route"], entry.get("local")) == (route, local), entry


def test_no_two_features_teach_the_same_request():
    from jarvis.personality import normalize

    owner = {}
    for f in FEATURES:
        for said in f.say:
            assert owner.setdefault(normalize(said), f.key) == f.key, (said, owner[normalize(said)], f.key)


def test_shared_handlers_credit_only_the_example_that_ran():
    said = "Open the quick box"
    assert shown_by({"text": said, "local": "settings"}) == ["quick_ask"]
    assert shown_by({"text": said, "local": "quiz"}) == ["quiz"]
    assert not shown_by({"text": said, "route": "pc"})
    steps = [{"tool": "school"}, {"tool": "play_music"}]
    assert {"toddle", "play"} <= set(shown_by({"text": "Any marks back?", "steps": steps}))


def test_the_examples_name_nobody():
    """The guide is on his display for anyone to see, so it says "Mum" or "my physics teacher", never a friend's or a teacher's name."""
    named = re.compile(r"\b(?:Mr|Mrs|Ms|Miss|Dr)\b\.?|\b(?:Omar|Sara|Abbas|Dina|Tamer|Haddad)\b")  # titles, and the names used in the other tests
    assert not [said for f in FEATURES for said in (*f.say, f.more, f.can) if named.search(said.replace("Miss one", ""))]


def test_with_everything_on_all_of_it_is_shown(everything):
    everything.stage = everything.stage or object()
    from jarvis.mac import IS_MAC

    assert [f.key for f in everything.guide.features()] == [f.key for f in FEATURES if not (IS_MAC and f.key == "clip")]  # clips need the NVIDIA app


# ---------- asking ----------
@pytest.fixture
def jarvis(everything):
    return everything


def ask(brain, said):
    reply = brain.instant(said)
    return reply.text if reply and reply.details["local"] == "guide" else None


@pytest.mark.parametrize("said,topic", [
    ("What can you do?", ""), ("Hey Jarvis, what can you do for me?", ""), ("What can I ask you?", ""), ("show me what you can do", ""),
    ("What are your features?", ""), ("open the guide", ""), ("So what do you do exactly?", ""), ("how can you help me", ""),
    ("What can you do with music?", "music"), ("what can you do with my music please", "music"), ("What can you do for school?", "school"),
    ("what can you do with Spotify", "music"), ("What can you do in games?", "games"), ("What can you do with WhatsApp?", "messages"),
    ("what can you do with my email", "messages"), ("What can you do on this PC?", "pc"), ("what can you do with my IAs", "school"),
    ("how can you help with my homework", "school"), ("what music things can you do", "music"), ("What can you do with my calendar?", "day"),
    ("what else can you do", UNTRIED), ("What haven't I tried yet?", UNTRIED)])
def test_the_ways_of_asking(jarvis, said, topic):
    text = ask(jarvis, said)
    assert text and len(text.split()) < 70
    assert "guide" in jarvis.stage.open and jarvis.stage.snapshot()["guide"]["newest"] and jarvis.stage.topic == topic


@pytest.mark.parametrize("said", [
    "what can you do about the leak in my roof", "What can you do with a chemistry degree?", "what do you do with my messages", "what can I do with music",
    "what can I say in my email to Omar", "can you play music", "how can you help me with my essay on Macbeth", "show me", "help me with this question", "music", "and games?",
    "give me a tip for the exam", "stop giving me the answers", "don't give me tips on writing", "any tips?"])
def test_other_questions_are_left_alone(jarvis, said):
    assert jarvis.guide.handle(said) is None


def test_what_he_says(jarvis):
    said = ask(jarvis, "what can you do?")
    assert said == ("Quite a lot, sir. I can help with school, music, games, messages and email, your day, and this PC. "
                    "There are examples on your display. You can also ask what I can do with music.")
    assert ask(jarvis, "what can you do with music") == (
        "For music, I can play anything on Spotify, name the song that's playing and move the sound to your speaker or headset. "
        "Try “Play some Drake”. The rest are on your display.")
    assert ask(jarvis, "what can you do with Discord") == (
        "I can message people on WhatsApp and Discord. Try “Message Mum on WhatsApp that I'll be home at six”.")


def test_carrying_on_from_the_guide(jarvis):
    ask(jarvis, "what can you do?")
    assert ask(jarvis, "And games?") and jarvis.stage.topic == "games"
    assert ask(jarvis, "what about messages") and jarvis.stage.topic == "messages"
    assert ask(jarvis, "go back") and jarvis.stage.topic == ""
    jarvis.instant("What's the time?")
    assert ask(jarvis, "And games?") is None


def test_a_waiting_question_comes_first(jarvis):
    ask(jarvis, "what can you do?")
    jarvis.quizzing = lambda: True
    assert ask(jarvis, "time") is None


def test_without_a_display_he_gives_an_example():
    brain = Brain(load_config(), ask=lambda *a, **k: "", actions=None)
    said = brain.instant("What can you do?").text
    assert "display" not in said and "Try “" in said


def test_what_is_off_is_not_offered(jarvis):
    jarvis.actions.toddle = jarvis.quiz = jarvis.chess = jarvis.gaming = jarvis.game_tuner = jarvis.game_server = jarvis.mods = jarvis.actions.pc.game_asked = jarvis.replays = jarvis.reels = None
    keys = [f.key for f in jarvis.guide.features()]
    assert "study" in keys and not {"toddle", "quiz", "games", "chess", "game_mode"} & set(keys)
    assert "games" not in [t["key"] for t in jarvis.guide.picture()["topics"]]
    assert "games" not in ask(jarvis, "what can you do?") and jarvis.guide.handle("what can you do in games") is None


# ---------- what has been used, and tips ----------
class Clock:
    def __init__(self):
        self.now = datetime(2026, 12, 22, 16, 0)

    def __call__(self):
        return self.now


def test_the_first_suggestions_are_things_he_can_do_here(jarvis, everything):
    assert everything.guide.starters() == ["what's on my calendar tomorrow", "check my email", "show me the weather", "set a timer for ten minutes"]
    jarvis.cfg.raw["not_used"] = ["email", "calendar"]
    first = jarvis.guide.starters()
    assert len(first) == 4 and not [s for s in first if "calendar" in s or "email" in s]


def test_what_needs_claude_is_not_offered_without_it(jarvis):
    jarvis.services.claude = None
    assert not {"research", "make_playlist"} & {f.key for f in jarvis.guide.features()}


def guide(tmp_path, brain=None, **kw):
    clock = Clock()
    brain = brain or types.SimpleNamespace(quiz=1, focus=1, gaming=1, actions=types.SimpleNamespace(sound=1), workspaces=1)
    g = Guide(brain, file=tmp_path / "guide.json", now=clock, **kw)
    clock.now += timedelta(days=3)
    return g, clock


def did(tool="", **entry):
    return {"text": "something", "reply": "Done.", **({"steps": [{"tool": tool, "result": "done"}]} if tool else {}), **entry}


def test_a_tip_fits_what_was_just_done_and_is_rare(tmp_path):
    g, clock = guide(tmp_path)
    assert g.after(did("open")) is None
    assert g.after(did("play_music")) == "By the way, sir, I can name the song that's playing. Just say “What song is this?”"
    assert g.after(did("play_music")) is None  # one in two days
    clock.now += timedelta(days=2)
    assert "speaker" in g.after(did("play_music"))
    clock.now += timedelta(days=30)
    assert g.after(did("play_music")) is None  # and never the same one twice


def test_no_tip_about_what_he_already_uses(tmp_path):
    g, clock = guide(tmp_path)
    g.after({"text": "What song is this?", "local": "gaming", "reply": "Nights."})
    g.after(did("sound_output"))
    assert g.after(did("play_music")) is None


@pytest.mark.parametrize("entry,hold", [
    (did("play_music", reply="Which Drake?"), False), (did("play_music", error="CodexError: no"), False), (did("play_music"), True),
    ({"text": "x", "reply": "Done.", "steps": [{"tool": "play_music", "error": "Spotify is closed"}]}, False)])
def test_no_tip_at_a_bad_moment(tmp_path, entry, hold):
    g, _ = guide(tmp_path)
    assert g.after(entry, hold) is None and g.after(did("play_music"))


def test_tips_are_turned_off_for_good_by_voice(tmp_path):
    g, _ = guide(tmp_path)
    for said in ("Stop giving me tips", "no more tips please", "turn tips off", "Turn off the tips", "don't give me any more tips", "I don't want tips"):
        g.tips_on = True
        assert "No more tips" in g.handle(said) and g.after(did("play_music")) is None
    again = Guide(g.brain, file=g.file, now=g.now)
    assert not again.tips_on and again.after(did("play_music")) is None
    assert "now and then" in again.handle("turn tips back on") and again.after(did("play_music"))
    assert not Guide(g.brain, tips=False).tips_on


def test_earlier_use_is_read_from_the_logs_once(tmp_path):
    logs = tmp_path / "logs"
    logs.mkdir()
    lines = [{"event": "exchange", "text": "What song is this?", "local": "gaming", "reply": "Nights."}, {"event": "exchange", **did("game")},
             {"event": "exchange", "local": "quiz", "error": "failed"}, {"event": "startup"}]
    (logs / "jarvis-2026-12-21.jsonl").write_text("\n".join(map(json.dumps, lines)) + "\n{half a li", encoding="utf-8")
    g, clock = guide(tmp_path, logs=logs)
    assert g.used == {"song", "games"}
    kept = json.loads(g.file.read_text(encoding="utf-8"))
    assert set(kept) == {"used", "told", "last_tip", "tips"} and "Nights" not in g.file.read_text(encoding="utf-8")
    g.file.write_text("not json", encoding="utf-8")
    assert Guide(g.brain, file=g.file, logs=logs).used == {"song", "games"}


def test_no_tip_in_the_first_days_after_it_arrives(tmp_path):
    clock = Clock()
    g = Guide(types.SimpleNamespace(gaming=1), file=tmp_path / "g.json", now=clock)
    assert g.after(did("play_music")) is None


class Speaker:
    last_interrupted = False

    def __init__(self):
        self.said = []

    def say(self, text):
        self.said.append(text)


def test_the_tip_follows_the_answer(jarvis):
    speaker, jarvis.guide.last_tip = Speaker(), None
    jmain.respond(jarvis, speaker, "Play some Drake")
    assert len(speaker.said) == 2 and speaker.said[1].startswith("By the way, sir, I can name the song")
    assert jarvis.history[-1][1].endswith(speaker.said[1])
    jmain.respond(jarvis, speaker, "Play some Drake")
    assert len(speaker.said) == 3


def test_no_tip_during_a_game_a_session_or_with_his_voice_off(jarvis):
    speaker, bus, jarvis.guide.last_tip = Speaker(), jmain.NullBus(), None
    jarvis.gaming.playing = "Rocket League"
    jmain.respond(jarvis, speaker, "Play some Drake")
    jarvis.gaming.playing = None
    jarvis.focus.start("Physics")
    jmain.respond(jarvis, speaker, "Play some Drake")
    jarvis.focus.current = None
    bus.muted = {"voice": True, "mic": False}
    jmain.respond(jarvis, speaker, "Play some Drake", bus)
    assert len(speaker.said) == 3


# ---------- on the HUD ----------
def test_on_the_stage(jarvis):
    s = make_stage()
    assert s.command("show the guide") is None and s.snapshot()["guide"] is None  # none to show
    jarvis.show_on(s)
    assert jarvis.instant("show the guide") and list(s.open) == ["guide"]
    assert s.command("close the guide") == "Gone." and not s.open
    assert s.act("show guide") == "What I can do, on your display."
    picture = s.guide()
    s.put_up("Notes", "Read this first")
    assert not s.snapshot()["guide"]["newest"]
    assert [t["key"] for t in picture["topics"]] == [*TOPICS, UNTRIED]
    assert {"can": "Name the song that's playing", "more": "Works for YouTube too.", "say": ["What song is this?"], "new": True} in picture["topics"][1]["items"]


def test_over_http(jarvis):
    import urllib.request

    hud = Hud(load_config(), None, 0)
    url = hud.start(open_window=False)
    try:
        assert json.load(urllib.request.urlopen(url + "api/guide")) == {"topics": []}
        jarvis.show_on(hud.stage)
        assert len(json.load(urllib.request.urlopen(url + "api/guide"))["topics"]) == len(TOPICS) + 1
        body = json.dumps({"panel": "guide", "do": "show", "topic": "music"}).encode()
        urllib.request.urlopen(urllib.request.Request(url + "api/stage", data=body, headers={"Content-Type": "application/json"}))
        assert hud.stage.topic == "music" and "guide" in hud.stage.open
    finally:
        hud.stop()


def test_a_web_page_watch_is_not_an_app_trigger(everything):
    assert everything.actions.pc._app("Word")["Name"] == "Word"
    assert everything.actions.pc._app("the door") is None
    entry = understood(everything, "Tell me when this page says registration is open")
    assert entry["local"] == "page_watch" and "page_watch" in shown_by(entry)


def test_earlier_guide_comparison_still_goes_to_the_planner(everything):
    entry = understood(everything, "While I eat, compare three padel rackets under 100 dinars and put them in a table")
    assert entry["route"] == "pc" and not entry.get("local") and not entry.get("steps")
