"""His settings, on his own screen: what can be changed there, how it is checked, and what happens when it is.

config.yaml has far more than anyone wants to read. PAGES below is the part of it people do want to change, in plain words.
A change goes into settings.yaml (config.py), which updates leave alone. Most count at once: the running Jarvis reads them
from his config each time, or `apply` tells the part of him that keeps its own copy. The others wait for his next start, and
the screen says so and offers it.

To add one: a Setting on one of the PAGES, named by its place in config.yaml. If he reads it from cfg.raw whenever he needs
it, give `apply=AT_ONCE`; if something was made with it at the start, a function that tells that thing, or nothing at all
(it counts from the next start). If the user can also change it by voice and that is kept elsewhere, `read` gives what holds now.
A whole page of another kind: a Page here, and its drawing in window.Settings.pages (hud/static/settings.js).
"""
from __future__ import annotations

import copy
import re
import sys
import threading
from dataclasses import dataclass, field
from datetime import datetime

import yaml

from . import failures
from .request_words import after_preface
from .deed_changes import preferences
from . import own_character, style, with_computer
from .config import ROOT, drop_settings, on_top, save_settings  # noqa: F401  (ROOT: tests/conftest.py)
from .personality import normalize
from .sound_devices import HIS
from .welcome.choices import CALLED

AT_ONCE = lambda s, v: None  # noqa: E731  he looks it up each time
WHEN_HE_OPENS = lambda s, v: None  # noqa: E731  about how he starts, so there is nothing to start again for


class Refused(ValueError):
    """Not that value. The text is for the user to read."""


@dataclass(frozen=True)
class Setting:
    key: str                      # its place in config.yaml: "voice.speech_speed"
    title: str
    help: object = ""             # one line under it, or a function of the settings that gives it
    kind: str = "switch"          # switch, choice, slider, text or time; "colour" is a choice, or one of the user's own; "action" is a button that says `say` to him, "open" one that opens window[`say`]
    options: tuple = ()           # choice: ((value, label), ...), or a function of the settings that gives them
    low: float = 0                # slider
    high: float = 1
    step: float = 1
    unit: str = ""                # "seconds", "%" or "x"
    default: object = None        # where config.yaml has none
    apply: object = None          # apply(settings, value), once it is saved. None: from the next start
    read: object = None           # read(brain): what holds now, if it can be changed elsewhere too
    there: object = None          # there(settings): whether this copy of him has it at all
    check: object = None          # check(settings, value): raises Refused
    clean: object = None          # clean(settings, value): the value as it is kept, for what no list or slider can hold. Raises Refused
    more: object = None           # more(settings): what its own drawing needs besides, as "more" in the row (style.js)
    names: str = ""               # what someone might call it, for "turn off ..." and "set your ... to ...". A regex
    say: str = ""                 # action: what the button asks him. open: what it opens in the page
    button: str = ""              # action and open: what it says on the button
    kept: object = None           # kept(settings, value): keeps it somewhere else than settings.yaml, and counts at once. Goes with `read`
    most: int = 60                # text: how many letters


@dataclass(frozen=True)
class Page:
    key: str
    title: str
    about: str = ""
    settings: tuple = ()
    names: str = ""               # "show me your ... settings". A regex


# ---------- telling the parts of him that keep their own copy ----------
def _on_stage(name: str):
    def apply(s, v):
        stage = s.brain.stage
        if stage:
            if name == "dance" and getattr(stage, "mac_music", None):
                stage.mac_music.switch(v)
            else:
                setattr(stage, name, v)
            stage._changed()
    return apply


def _humour(s, v):
    from . import corrections, personality

    s.brain.humour, personality.HUMOUR_RATE = v, 0 if corrections.quiet("jokes") else v


def _voice(what: str):
    def apply(s, v):
        can = getattr(getattr(s.speaker, "inner", s.speaker), "take_voice", None)
        if can and not can(**{what: v}) and what == "voice":
            raise Refused("There's only one voice available here. Choose it in my settings.")
    return apply


def _recorded(s) -> bool:
    it = getattr(s.brain, "recorded_voice", None)
    return bool(it and it.here and it.added)


def _home(s, v):
    s.brain.cast.home = v


def _colour(s, v):
    if s.brain.stage:
        s.brain.stage.usual_colour = v
        s.brain.stage.set_colour(v)


def _wake(name: str):
    def apply(s, v):
        if s.wake is not None and name == "hear":
            s.wake.hear = s.wake.by_name if v else None
        elif s.wake is not None:
            setattr(s.wake, name, v)
    return apply


def _kept(part: str, name: str, off: bool = False):
    """A switch he keeps in a file of his own, as it can be changed by voice. off: it is kept the other way round. (read, apply)"""
    def read(brain):
        return bool(getattr(getattr(brain, part), name)) != off

    def apply(s, v):
        it = getattr(s.brain, part)
        setattr(it, name, v != off)
        it._save()
    return {"read": read, "apply": apply, "there": lambda s: getattr(s.brain, part, None) is not None}


def _room(what: str):
    """What he listens for in the room (room_ears.py)."""
    def apply(s, v):
        ears = s.brain.room_ears
        if v and what == "name" and not ears.names:
            raise Refused("Say “listen for the name”, and then what people call you.")
        (ears.turn_on if v else ears.turn_off)({what})
    return {"read": lambda brain: what in brain.room_ears.wants, "apply": apply, "there": lambda s: getattr(s.brain, "room_ears", None) is not None and s.brain.room_ears.can_hear}


def _headsup(name: str):
    return {"read": lambda brain: brain.headsup.settings[name], "apply": lambda s, v: s.brain.headsup._set(**{name: v}),
            "there": lambda s: getattr(s.brain, "headsup", None) is not None}


def _quiet(name: str):
    """The hours in which nothing is brought up, for everything that goes by them."""
    def apply(s, v):
        at = datetime.strptime(v, "%H:%M").time()
        for it in (getattr(s.brain, "headsup", None), getattr(s.brain, "welcome_back", None), getattr(s.brain, "marks", None)):
            if hasattr(it, name):
                setattr(it, name, at)
    return apply


def _weather(name: str):
    def apply(s, v):
        w = s.brain.weather
        if w:
            setattr(w, name, v)
            w._place, w._latest, w._elsewhere, w._last_try, w.error = None, None, {}, 0.0, ""
    return apply


def _level(part: str):
    return lambda s, v: setattr(getattr(s.brain, part), "level", v)


def _easy(name: str):
    """hud/easy.py checks, keeps and shows these itself."""
    return {"read": lambda brain: brain.settings.hud.easy.now()[name], "apply": lambda s, v: s.hud.easy.set(**{name: v}), "there": lambda s: getattr(s.hud, "easy", None) is not None}


def _whats_open(s, v):
    s.brain.whats_open._settings("on" if v else "off")


def _rewind(s, v):
    b, rewind = s.brain, s.brain.rewind
    if v and (b._from_elsewhere() or b.perhaps_not_me or b.always_allow.standing_in):
        raise Refused("Only you can turn this on, at this computer.")
    was = rewind.on
    if why := rewind.turn(v):
        raise Refused(why)
    if v and not was and rewind.mac:
        rewind.tell(rewind.explanation())


def _my_voice(s, v):
    s.brain.my_voice.handle("only listen to me" if v else "listen to everyone")


def _wallpaper(s, v):
    said = s.brain.stage.wallpaper.turn(v)
    if v and not s.brain.stage.wallpaper.on:
        raise Refused(said)


def _with_computer(s, v):
    try:
        with_computer.turn(v)
    except with_computer.Cannot as e:
        raise Refused(str(e)) from e


def _corner(s, v):
    s.brain.stage.floating.corner = v


def _orb(s, v):
    s.brain.stage.floating.on = v


def _log(s, v):
    s.brain.log.enabled = v


def _last_moment(s, v):
    s.brain.actions.last_moment.seconds = float(v)


# ---------- what may not be ----------
def _one_mind_left(which: str):
    other, name = ("claude", "ChatGPT") if which == "chatgpt" else ("chatgpt", "Claude")

    def check(s, v):
        there = getattr(s.brain.services, other, None)
        if not v and not (there and (s.value_of("claude.enabled") if other == "claude" else s.value_of("codex.enabled"))):
            raise Refused(f"{name} is the only one available. Connect another service first.")
    return check


def _has(part: str):
    def there(s):
        at = s.brain
        for name in part.split("."):
            at = getattr(at, name, None)
        return bool(at)
    return there


def _shortcut(s, value):
    from .quick_ask import shortcut
    key = shortcut(value)
    if not key:
        raise Refused("Use Option, Command or Control with a letter, number, Space or F key.")
    return key["key"]


def _mac_notes(s):
    notes = s.hud and s.hud.banners
    if notes and notes.may == "no":
        return "macOS keeps them back. Turn Jarvis on in System Settings, under Notifications."
    if notes and notes.may == "never":
        return "They come without buttons. Turn Jarvis on in System Settings, under Notifications, to have them."
    return "Reminders, news and long answers, when his window isn't in front. Reply right there."


def _windows_shortcut(s, value):
    from .hud.quick_windows import shortcut
    key = shortcut(value)
    if not key:
        raise Refused("Try Alt J or Ctrl Alt K. Leave Windows and editing shortcuts free.")
    return key["key"]


def _quick_help(s):
    return "Click here and press the new combination. " + s.quick_notice()


def _bar(s, on):
    if on and s.hud and not s.hud.window.by_app:
        s.hud.window.quiet()


def _start_in(s, where):
    if where == "top_bar" and not s.value_of("hud.top_bar"):
        raise Refused("Show my top bar icon first.")
    if where == "top_bar" and s.hud:
        s.hud.bus.publish("window", do="close")


WINDOWS = lambda s: sys.platform == "win32"  # noqa: E731
LEVELS = (("", "Whatever suits"), ("IB Diploma", "IB Diploma"), ("A levels", "A levels"), ("GCSE", "GCSE"), ("High school", "High school"), ("University", "University"))
CORNERS = (("bottom-right", "Bottom right"), ("bottom-left", "Bottom left"), ("top-right", "Top right"), ("top-left", "Top left"))
S = Setting


def _own(part: str, title: str, help: str, kind: str, **more) -> Setting:
    """One thing about the character the user made up (own_character.py), which is kept with it."""
    def kept(s, value):
        if part != "name":
            s.brain.cast.own.change(**{part: value})
        elif value != s.brain.cast.own.design["name"]:
            try:
                s.brain.maker_of_characters.rename(value)
            except ValueError as e:
                raise Refused(str(e)) from None
    return Setting(f"own_character.{part}", title, help, kind, read=lambda brain: brain.cast.own.design[part], kept=kept, there=lambda s: bool(s.brain.cast.own and s.brain.cast.own.design), **more)


PAGES = (
    Page("you", "You", "What he calls you, and where you are.", (
        S("user_name", "What he calls you", "Sir, boss, or your name.", "text", names=r"(?:what|how) you (?:call|address) me"),
        S("user_real_name", "Your name", "For signing emails, and finding your own work among your files.", "text", names=r"my (?:first |own |real |full )?name"),
        S("hud.city", "Your town", "For the weather. Empty, he guesses from your internet connection.", "text", apply=_weather("city"), there=_has("weather"),
          names=r"(?:my |the |your )?(?:home ?)?(?:town|city|weather (?:town|city|place|location))"),
        S("hud.units", "Temperatures in", "", "choice", (("celsius", "Celsius"), ("fahrenheit", "Fahrenheit")), apply=_weather("units"), there=_has("weather"),
          names=r"(?:the |your )?(?:temperatures?|temperature units?|weather units?|units)"),
        S("quiz.level", "Quizzes set at", "", "choice", LEVELS, apply=_level("quiz"), there=_has("quiz"), names=r"(?:the |my |your )?quiz(?:zes)? level"),
        S("debate.level", "Debates set at", "", "choice", LEVELS, apply=_level("debate"), there=_has("debate"), names=r"(?:the |my |your )?debates? level"),
        S("presenting.level", "Practised talks set at", "How hard he is on them, and on your answers.", "choice", LEVELS, apply=_level("coach"), there=_has("coach"), names=r"(?:the |my |your )?(?:presentations?|presenting|talks?|speech(?:es)?) level"),
        S("council.on_decisions", "The council on big decisions", "“Should I take this offer?” brings in Friday and Ultron too. Asked for by name, they always come.",
          apply=lambda s, v: setattr(s.brain.council, "on_decisions", v), there=_has("council"), names=r"(?:the )?council(?: on (?:big )?decisions)?"),
        S("setup", "Accounts and microphone", "Signing in, and choosing what you use, as on the first day.", "action", say="Run your setup", button="Run the setup"),
    ), r"personal|my own|about me"),
    Page("style", "Name and style", "What he is called, how he sounds, and how he looks.", (
        S("known_as", "His name", "What you call him. One or two words.", "text", clean=style.a_name, more=style.about_name),
        S("starts_as", "Who is there", "Each time he starts. The others bring a voice and a look of their own, and the rest of this page is Jarvis's.", "choice",
          lambda s: (("jarvis", "Jarvis"), ("friday", "Friday"), ("ultron", "Ultron"), *((("edith", "Edith"),) if "edith" in getattr(getattr(s.brain, "cast", None), "others", ("edith",)) else ()), *((("own", own["name"]),) if (own := getattr(getattr(s.brain, "cast", None), "own_picture", None)) else ())), default="jarvis", apply=_home),
        S("voice.kokoro_voice", "Voice", "", "choice", lambda s: (*((v, about[0]) for v, about in style.VOICES.items()), *(((style.RECORDED, "Yours"),) if _recorded(s) else ())),
          more=lambda s: {**{v: about[1] for v, about in style.VOICES.items()}, **({style.RECORDED: "The one you recorded"} if _recorded(s) else {})},
          apply=_voice("voice"), there=lambda s: s.value_of("voice.tts_engine") == "kokoro", names=r"voice"),
        S("recorded_voice", "A voice of your own", "An extra, not here until you add it: you read him five lines, and he speaks in that voice. About 2 GB to download, once, and 2 GB of memory while it is his voice. He asks first.", "action", say="Record a voice for you", button="Record",
          there=lambda s: s.value_of("voice.tts_engine") == "kokoro" and getattr(s.brain, "voice_recording", None) is not None),
        S("voice.speech_speed", "Pace", "How fast he talks.", "slider", low=style.SLOWEST, high=style.FASTEST, step=0.05, unit="x", apply=_voice("speed"), names=r"(?:talking |speaking |speech |voice )?(?:pace|speed)"),
        S("personality.humour", "Dry remarks", "How often he allows himself one.", "slider", low=0, high=1, step=0.05, unit="%", apply=_humour, names=r"humou?r(?: level)?|dry remarks|jokes|sarcasm"),
        S("mood.enabled", "Goes by how you sound", "Quick when you're in a hurry, lighter when you're not, calm when you're fed up. It changes how he talks, never what he does.", default=True, apply=AT_ONCE,
          names=r"(?:reading )?(?:my |the )?moods?(?: reading)?"),
        S("mood.quiet_at_night", "Quieter late at night", "In your quiet hours, unless you talk up yourself. Alarms and reminders stay as loud as ever.", default=True, apply=AT_ONCE,
          there=lambda s: s.value_of("mood.enabled"), names=r"(?:being |talking )?quiet(?:er)? (?:late )?at night"),
        S("hud.colour", "Colour", "What he is made of. “Go violet” changes it until he starts again.", "colour",
          tuple((c, n.capitalize()) for c, n in style.COLOURS.items()) + tuple((c, n.capitalize()) for n, c in style.MORE_COLOURS.items()),
          default="gold", clean=style.a_colour, apply=_colour, names=r"usual colou?r"),
        S("hud.form", "Shape", "", "choice", (("sphere", "Sphere"), ("figure", "Standing figure")), default="sphere", apply=_on_stage("form"), names=r"usual (?:shape|form)"),
        S("phone.car_voice", "His own voice in the car", "Off, Siri reads his answers. For a car in which you don't hear him.", default=True, apply=AT_ONCE, there=_has("phone.car.ready"),
          names=r"(?:your |his )?(?:own )?voice in (?:the|my) car"),
    ), r"name and style|style|voice and look|look"),
    Page("own", "Your own character", "Someone you made up, beside Jarvis, Friday, Ultron and Edith. Say “hey” and the name, and they take over.", (
        S("own_character.make", "Nobody yet", "Tell him who they are, how they talk and how they look.", "action", say="Make my own character", button="Make one", there=lambda s: s.brain.cast.own and not s.brain.cast.own.design),
        _own("name", "Name", "One or two words that are easy to call out.", "text", most=24),
        _own("trait", "Who they are", "In a few words.", "text", most=own_character.TRAIT),
        _own("manner", "How they talk", "This goes to the model with each question, so it takes effect at once. The ready-made lines stay as they are: say “make them grumpier” to have those written anew.", "text", most=own_character.MANNER),
        _own("calls", "What they call you", "Empty, they call you nothing.", "text", most=24),
        _own("look", "Look", "", "choice", options=tuple((k, w.removeprefix("a ").capitalize()) for k, w in own_character.LOOKS.items())),
        _own("colour", "Colour", "What they are made of.", "colour", options=tuple((c, n.capitalize()) for c, n in style.COLOURS.items()) + tuple((c, n.capitalize()) for n, c in style.MORE_COLOURS.items()), clean=style.a_colour),
        _own("voice", "Voice", "", "choice", options=tuple(own_character.VOICES.items()), more=lambda s: {**{v: about[1] for v, about in style.VOICES.items()}, "af_heart": "American, warm"}),
        _own("pitch", "Deeper or higher", "", "slider", low=own_character.LOWEST, high=own_character.HIGHEST, step=0.02, unit="x"),
        _own("pace", "Pace", "", "slider", low=own_character.SLOWEST, high=own_character.FASTEST, step=0.05, unit="x"),
        _own("effect", "Heard through", "", "choice", options=(("none", "Nothing"), ("robot", "A robot"), ("radio", "An old radio"), ("hall", "A great hall"))),
        S("own_character.delete", "Delete them", "He asks first, and “undo that” brings them back.", "action", say="Delete my character", button="Delete", there=lambda s: s.brain.cast.own and s.brain.cast.own.design),
    ), r"(?:my |your )?(?:own )?(?:character|persona)"),
    Page("voice", "Listening", "When he listens, and how long he waits for you.", (
        S("voice.input_mode", "Talk to him by", "", "choice", (("wakeword", "Saying his name"), ("push_to_talk", "Pressing Enter"), ("text", "Typing only")), names=r"input mode"),
        S("voice.wake_on_name", "His name without “hey”", "“Jarvis, what's the time?” The first moment of what is said near him becomes text on this computer, and is forgotten.", apply=_wake("hear"),
          names=r"(?:waking (?:up )?(?:to|on) )?your name (?:alone|without hey|on its own)"),
        S("voice.wake_on_name_last", "His name at the end", "“What do you think, Jarvis?” Up to 8 seconds are looked at the same way.", apply=_wake("last"), names=r"your name (?:at the end|last)"),
        S("voice.conversation_seconds", "Goes on listening after an answer", "So a follow-up needs no name. 0 is never.", "slider", low=0, high=60, step=5, unit="seconds", apply=AT_ONCE,
          names=r"(?:follow[- ]?up|conversation) (?:time|seconds|window)"),
        S("voice.silence_seconds", "Waits when you pause", "Longer if he cuts you off, shorter if he is slow to start.", "slider", low=0.6, high=3, step=0.1, unit="seconds", apply=AT_ONCE,
          names=r"(?:pause|silence)(?: (?:time|length|seconds))?"),
        S("voice.notice_the_end", "Hears when you have finished", "He answers sooner then, and waits longer while you look for a word.", apply=AT_ONCE,
          names=r"(?:noticing|hearing|knowing) when (?:i(?:'m| am|'ve| have)|you(?:'re| are|'ve| have)?) (?:finished|done)(?: talking)?"),
        S("voice.listen_while_thinking", "Listens while he thinks", "What you add before he answers counts, and “never mind” ends it.", apply=AT_ONCE,
          names=r"listening while (?:he(?:'s| is)? |you(?:'re| are)? )?think(?:s|ing)?"),
        S("voice.barge_in", "Talk over him to stop him", "", names=r"(?:barge[- ]?in|interrupting(?: you)?|talking over you)"),
        S("voice.barge_in_mode", "What stops him", "Loud speakers can make him hear himself. His name alone is safer there.", "choice", (("voice", "Anything you say"), ("wakeword", "Only his name"))),
        S("voice.whisper_model", "Hearing", "The first start with another one downloads it.", "choice", (("tiny.en", "Quickest"), ("base.en", "Quick"), ("small.en", "Balanced"), ("medium.en", "Careful"), ("large-v3", "Most careful"))),
        S("arabic.enabled", "Arabic", "Talk to him in Arabic too. About 400 MB, downloaded once.", names=r"arabic"),
        S("languages", "More languages", "Spanish, French, German, Italian and Portuguese. Tick them in the setup, or say “learn Spanish”.", "action", say="Run your setup", button="Open the setup"),
        S("speaking_partner.enabled", "Practises languages with you", "“Practise Spanish with me.” He puts right one slip at a time, and gets harder as you improve.", names=r"(?:the |my |your )?(?:speaking|language|conversation) (?:partner|practi[sc]e)"),
        S("interpreting.enabled", "Interprets between two people", "“Interpret between English and Spanish.” He says each side aloud for the other.", names=r"interpreting|(?:the |live )?interpreter"),
        S("discord_calls.enabled", "Joins your Discord calls", "“Join my Discord call.” Everyone there can ask him things, and none of them can reach anything of yours.", names=r"(?:joining )?discord calls?"),
        S("room_ears.bell", "Tells you when the doorbell rings", "For when you have headphones on. Heard on this computer, and no sound is kept.", default=False, **_room("bell"), names=r"(?:listening for )?(?:the |my )?door ?bell"),
        S("room_ears.name", "Tells you when someone calls you", "The same, for your name.", default=False, **_room("name"), names=r"listening for my name"),
        S("subtitles.model", "Live subtitles", "Large translates best and takes 1.5 GB of an NVIDIA card while subtitles are on. Small is for a PC without one.", "choice", (("auto", "By your PC"), ("large", "Large"), ("medium", "Medium"), ("small", "Small"))),
    ), r"listening|hearing|voice"),
    Page("sound", "Sound", "The microphone and the speakers he uses. Your computer's own settings stay as they are.", (
        S("voice.microphone", "Microphone", lambda s: HIS.about("mic"), "choice", lambda s: HIS.options("mic"), apply=lambda s, v: HIS.chosen()),
        S("voice.speaker", "His voice comes out of", lambda s: HIS.about("voice"), "choice", lambda s: HIS.options("voice"), apply=lambda s, v: HIS.chosen()),
        S("hud.sounds", "Tones when the microphone opens", "", apply=AT_ONCE, names=r"(?:the |your )?(?:microphone |mic |listening )?(?:tones|beeps|chimes)"),
        S("sound.music_to_speaker", "Music goes to the speaker", "Even when your headset is on.", apply=lambda s, v: setattr(s.brain.actions.sound, "music_to_speaker", v),
          there=lambda s: hasattr(getattr(s.brain.actions, "sound", None), "music_to_speaker")),
    ), r"sound|audio|microphone|mic|speakers?|headset|headphones?|(?:input|output)(?: device)?"),
    Page("screen", "Screen", "What is on it, and what comes up by itself.", (
        S("quick.key", "Quick box shortcut", "Click the shortcut, then press the new combination.", "text", clean=_shortcut,
          apply=AT_ONCE, there=lambda s: s.mac_menu),
        S("quick.windows_key", "Quick box shortcut", _quick_help, "text", clean=_windows_shortcut,
          apply=AT_ONCE, there=lambda s: s.windows_box),
        S("quick.speak_typed", "Read out what I type too", "In the quick box. Held questions are answered aloud.", default=False,
          apply=AT_ONCE, there=lambda s: s.quick_box),
        S("hud.top_bar", "Show the top bar icon", "On a Mac. Hiding it also brings back the window at startup.", apply=_bar, there=lambda s: s.mac_menu),
        S("hud.start_in", "Start in", "Choosing the top bar also closes this window now.", "choice", (("screen", "My window"), ("top_bar", "Top bar")),
          apply=_start_in, there=lambda s: s.mac_menu),
        S("hud.fullscreen", "Opens filling the screen", "", apply=WHEN_HE_OPENS, names=r"opening (?:in )?full ?screen"),
        S("hud.entrance", "Makes an entrance", "When he starts.", apply=WHEN_HE_OPENS, names=r"(?:your |the )?entrance"),
        S("hud.show_work", "Shows what he is doing", "His steps, and a live view while he uses your screen.", apply=_on_stage("show_work")),
        S("hud.home", "Your day beside him", "Today's calendar, routines and plan usage, while nothing else is up.", apply=lambda s, v: s.hud and setattr(s.hud, "home", v), names=r"(?:the |your )?home (?:screen|panels)"),
        S("hud.music", "Moves to your music", "", read=lambda b: b.stage.dance, apply=_on_stage("dance"), there=_has("stage")),
        S("hud.now_playing", "Shows the song that's on", "", read=lambda b: b.stage.song, apply=_on_stage("song"), there=_has("stage")),
        S("hud.stars", "Your notes as stars", "While he answers from them.", apply=_on_stage("star_answers"), there=_has("stage.stars")),
        S("hud.orb", "Small Jarvis in the corner", "While his window is minimised. Never over a game.", read=lambda b: b.stage.floating.on, apply=_orb, there=_has("stage.floating.available")),
        S("hud.orb_corner", "Which corner", "", "choice", CORNERS, read=lambda b: b.stage.floating.corner, apply=_corner, there=_has("stage.floating.available")),
        S("hud.wallpaper", "Live wallpaper", "Behind your desktop icons. He stops drawing in games.", read=lambda b: b.stage.wallpaper.on, apply=_wallpaper, there=_has("stage.wallpaper.available")),
    ), r"screen|display|hud|window"),
    Page("easy", "Easier to see", "Larger, clearer, calmer.", (
        S("hud.easy.captions", "Captions", "What he says, in words on his screen.", default=False, **_easy("captions")),
        S("hud.easy.text_size", "Text size", "", "choice", ((100, "Normal"), (125, "Large"), (150, "Larger"), (200, "Largest")), default=100, **_easy("text_size")),
        S("hud.easy.contrast", "Contrast", "", "choice", (("auto", "As on this computer"), ("normal", "Normal"), ("more", "Stronger")), default="auto", **_easy("contrast")),
        S("hud.easy.movement", "Movement", "", "choice", (("auto", "As on this computer"), ("less", "Less"), ("full", "All of it")), default="auto", **_easy("movement")),
    ), r"accessibility|easier to see(?: and use)?|reading|text size"),
    Page("apps", "Apps and models", "Who answers, and what he works with.", (
        S("codex.enabled", "ChatGPT", "Answers through your own ChatGPT plan.", check=_one_mind_left("chatgpt")),
        S("claude.enabled", "Claude", "Answers through your own Claude plan.", check=_one_mind_left("claude")),
        S("messages.whatsapp", "WhatsApp", "Through WhatsApp Web, once you have scanned its code.", there=lambda s: s.value_of("messages.enabled")),
        S("messages.discord", "Discord", "He types the message, you press Enter.", there=lambda s: s.value_of("messages.enabled")),
        S("messages.undo_seconds", "Time to undo a message", "After your yes, before it goes. 0 sends at once.", "slider", low=0, high=30, step=1, unit="seconds", apply=_last_moment, there=_has("actions.last_moment"),
          names=r"(?:the )?undo (?:time|seconds)"),
        S("messages.second_look", "Second look before sending", "Tells you about a missing or old file, a wrong date or the wrong person. Checked on this computer only.", default=True,
          apply=lambda s, v: setattr(s.brain.actions.second_look, "on", v), there=_has("actions.second_look"), names=r"(?:(?:the|my|that) )?second (?:look|pair of eyes)(?: thing)?"),
        S("toddle.enabled", "Toddle", "Your school site. He reads it, and hands in a file when you say yes."),
        S("toddle.hand_in", "Handing in on Toddle", "He always asks first.", there=lambda s: s.value_of("toddle.enabled")),
        S("game_mode.enabled", "Game mode", "Short answers and less work for your computer while you play."),
    ), r"apps?(?: and models)?|models?|messages|chat ?gpt|claude"),
    Page("alerts", "Speaking up", "What he brings up by himself.", (
        S("headsup.events", "Before calendar events", "", **_headsup("events")),
        S("headsup.event_minutes", "How long before", "", "slider", low=1, high=60, step=1, unit="minutes", **_headsup("minutes")),
        S("mac_notifications.show", "Mac notifications", _mac_notes, "choice", (("all", "Everything"), ("reminders", "Only reminders"), ("off", "None")), default="all", apply=AT_ONCE, there=lambda s: s.mac_menu),
        S("mac_notifications.words", "Everything written out in them", "Off, names, messages and marks stay out of them, as anyone may be looking.", default=False, apply=AT_ONCE, there=lambda s: s.mac_menu),
        S("headsup.schoolwork", "Schoolwork nearly due", "Once in the evening, and once more two hours before.", **{**_headsup("school"), "there": lambda s: getattr(s.brain, "headsup", None) and s.value_of("toddle.enabled")}),
        S("marks.enabled", "Marks and feedback on Toddle", "When a teacher lets you see one. He never says the mark until you ask.", read=lambda b: b.marks.on, apply=lambda s, v: s.brain.marks.switch(v), there=_has("marks")),
        S("headsup.quiet_from", "Quiet from", "Nothing about schoolwork, news or your PC between these.", "time", apply=_quiet("quiet_from"), names=r"quiet (?:hours )?(?:from|start)"),
        S("headsup.quiet_until", "Quiet until", "", "time", apply=_quiet("quiet_until"), names=r"quiet (?:hours )?(?:until|end)"),
        S("welcome_back.enabled", "Welcomes you back", "With what happened while you were away.", read=lambda b: b.welcome_back.enabled, apply=lambda s, v: s.brain.welcome_back.switch(v), there=_has("welcome_back")),
        S("habits.enabled", "Offers to do your habits", "When you do the same thing at the same time again and again.", **_kept("habits", "noticing")),
        S("guide.tips", "Tips", "One thing you haven't tried, now and then.", read=lambda b: b.guide.tips_on, apply=lambda s, v: s.brain.guide._tips(v)),
        S("morning_check.enabled", "Morning check", "Whether WhatsApp, Toddle, Outlook and Spotify are still signed in. He speaks up only if one isn't.", apply=AT_ONCE, there=_has("morning"), names=r"(?:the |my |your )?morning checks?"),
        S("morning_check.at", "Morning check from", "", "time", default="07:00", apply=AT_ONCE, there=_has("morning")),
        S("self_test.enabled", "Tries himself out at night", "While nobody is there, with nothing sent or played. He tells you what's broken.", apply=AT_ONCE, there=_has("self_test"), names=r"(?:the |your |nightly )?self[- ]?tests?"),
        S("updates.remind", "New versions of him", "He looks once a day, tells you, and asks before he updates.", apply=lambda s, v: None, there=_has("update_reminders"), names=r"updates? reminders?"),
        S("updates.remind_days", "How often he reminds you of one", "", "slider", low=1, high=14, step=1, unit="days", default=3, apply=lambda s, v: None, there=_has("update_reminders")),
        S("fixes.nights", "Puts his own errors right at night", "He uses some of your plan for it, and changes nothing in himself without a yes.", "choice", (("ask", "Ask me first"), ("always", "Yes"), ("never", "Only when I say so")), default="ask", apply=AT_ONCE, there=_has("fixes")),
        S("health.warnings", "Trouble with your computer", "A full drive, or a hot graphics card.", read=lambda b: b.actions.health.warn, apply=lambda s, v: s.brain.actions.health.answer(f"warnings {'on' if v else 'off'}"), there=_has("actions.health")),
        S("wifi_devices.tell", "New devices on your Wi-Fi", "He looks round your home network every few minutes, once you've said which one that is. Off, he only looks when you ask.",
          apply=AT_ONCE, there=_has("wifi"), names=r"new (?:devices|things) on (?:my|the) (?:wi-?fi|network)|(?:wi-?fi|network) (?:alerts|warnings)"),
        S("suggestions.enabled", "Offers to report his mistakes", "He shows you what he would send, and sends nothing without a yes."),
    ), r"alerts?|notifications?|heads?[- ]?ups?|speaking up"),
    Page("privacy", "Privacy", "What he keeps, on this computer. What an answer needs goes to ChatGPT or Claude with your question.", (
        S("known", "What Jarvis knows about you", "Everything he keeps, and what leaves this computer.", "open", say="Known", button="Show me"),
        S("memory.learn", "Learns about you", "From what you say. Never passwords, health, money or religion.", read=lambda b: b.memory.learning, apply=lambda s, v: (setattr(s.brain.memory, "may_learn", v or s.brain.memory.may_learn), setattr(s.brain.memory, "paused", not v), s.brain.memory._save()),
          there=_has("memory")),
        S("my_voice.enabled", "Only listens to you", "Once he knows your voice, he leaves other people and the TV alone.", read=lambda b: not b.my_voice.now() < b.my_voice.anyone_until, apply=_my_voice, there=_has("my_voice")),
        S("guard.photo", "A photo while guarding", "If someone touches this computer while I guard it. The photo stays here.", default=True, apply=lambda s, v: setattr(s.brain.guard, "photos", v), there=_has("guard")),
        S("past_conversations.enabled", "Remembers past conversations", "“What did we talk about yesterday?”", names=r"(?:remembering )?past conversations"),
        S("versions.enabled", "Older file versions", "On this computer, for your IA drafts, files I revise and anything you name. Turning this off leaves existing copies intact.",
          apply=lambda s, v: s.brain.versions.switch(v), there=_has("versions"), names=r"(?:older )?file versions"),
        S("versions.limit_mb", "Space for older versions", "Identical copies share the space.", "slider", low=256, high=16384, step=256, unit="MB", default=2048,
          apply=lambda s, v: s.brain.versions.limit(v), there=_has("versions")),
        S("backups.enabled", "Second copies", "Of your IA drafts and what you name, on another disk or in your own cloud drive. Nothing is copied before you've said yes to the place. Turning this off leaves the copies there.",
          apply=lambda s, v: s.brain.backups.switch(v), there=_has("backups"), names=r"(?:file )?backups?|second copies"),
        S("backups.remind_days", "Warns about old copies", "When changes have gone this long without a second copy.", "slider", low=1, high=30, step=1, unit="days", default=7,
          apply=lambda s, v: s.brain.backups.remind(v), there=_has("backups")),
        S("backups.limit_gb", "Space for second copies", "In all, older copies too.", "slider", low=1, high=200, step=1, unit="GB", default=10,
          apply=lambda s, v: s.brain.backups.limit(v), there=_has("backups")),
        S("whats_open.enabled", "Remembers what you had open", "For “where was I?” and “where did my day go?”, and “what was that site I saw?” for a month. Never private windows. Turning it off clears it.",
          read=lambda b: not b.whats_open.off, apply=_whats_open, there=_has("whats_open")),
        S("rewind.on", "Keeps the last hour of your screen", lambda s: s.brain.rewind.explanation() if s.brain.rewind.mac else "For “show me what was on my screen 10 minutes ago”. In memory on this PC only. Never private windows, sign-in pages, passwords or games. Turning it off deletes it.",
          read=lambda b: b.rewind.on, kept=_rewind, default=False, there=_has("rewind.here"), names=r"(?:the |your )?(?:screen rewind|rewind(?:ing)?(?: (?:of )?my screen)?)"),
        S("diary.write", "Keeps your diary", "A few lines about each day, written at night, to look back on. Turning it off keeps what's in it.", read=lambda b: not b.diary.off, apply=lambda s, v: s.brain.diary.set_off(not v), there=_has("diary")),
        S("reusable_texts.enabled", "Saved texts", "Save words by name and paste them again, with gaps for names and dates."),
        S("copied.enabled", "Remembers what you copied", "Until the end of the day, in memory only."),
        S("debug_log.enabled", "Keeps a log", "What you asked and what he answered, for two weeks. Past conversations need it.", apply=_log, there=_has("log.enabled"), names=r"(?:the |your )?(?:debug )?log(?:s|ging)?"),
        S("phone.alert_text", "Words in phone alerts", "Off, an alert only says that he has something for you.", there=_has("phone")),
    ), r"privacy|private|security"),
    Page("about", "About", "", (
        S("always.with_computer", "Starts with your computer", "Quietly, with his window closed. Off until you turn it on.", default=False, read=lambda b: with_computer.on(), apply=_with_computer,
          there=lambda s: sys.platform in ("win32", "darwin"), names=r"starting with (?:my |the )?(?:computer|pc|mac)"),
        S("always.window", "Opens his window then", "", default=False, apply=WHEN_HE_OPENS, there=lambda s: sys.platform in ("win32", "darwin")),
        S("always.come_back", "Comes back after an error", "He starts again by himself, and says what was cut off.", apply=AT_ONCE),
        S("update", "Updates", "He never updates without your word, and your settings stay.", "action", say="Is there an update?", button="Look for one", there=_has("actions.updates")),
        S("guide", "What he can do", "Everything, with things to say.", "action", say="What can you do?", button="Show me"),
        S("phone", "Your phone", "Talk to him from anywhere.", "action", say="Connect my phone", button="Connect", there=_has("phone")),
        S("restart", "Start him again", "A few seconds. Nothing is lost.", "action", say="Restart yourself", button="Restart"),
    ), r"about|version"),
)
_BUTTONS = ("action", "open")

_HIS = r"(?:your|jarvis(?:'s)?|jarvis's own|the jarvis)"
_OPENS = r"(?:show(?: me)?|open(?: up)?|bring up|pull up|go to|take me to|let me (?:see|change)|i want to (?:see|change)|change)"
_WHOLE = re.compile(rf"{_OPENS} (?:{_HIS} (?:own )?(?P<page>[\w ]+? )?(?:settings|preferences|options)(?: (?:page|screen|panel))?|(?:the )?settings (?:page|screen|panel))|(?:where are )?{_HIS} settings")
_CLOSE = re.compile(rf"(?:close|hide|put away|dismiss|leave) (?:(?:{_HIS} |the )?settings(?: (?:page|screen|panel))|{_HIS} settings)")
_RESTART = re.compile(r"(?:restart|reboot) (?:yourself|jarvis)|(?:start|turn) yourself (?:off and on )?again|turn yourself off and on")
_TIDY = re.compile(r"^(?:(?:please|can you|could you|would you|will you|ok|okay|and|now|jarvis) )+|(?: (?:please|now|for me|thanks|jarvis))+$")


class Settings:
    def __init__(self, cfg, brain, pages=PAGES):
        self.cfg, self.brain, self.pages, self.user = cfg, brain, list(pages), str(cfg.raw.get("user_name", "sir"))
        from .hud.window import _mac_app
        from .mac.banners import Choice
        self.mac_menu = bool(_mac_app())
        self.mac_notes = Choice()
        self.windows_box = sys.platform == "win32"
        self.quick_open = lambda pin: self.hud and self.hud.quick.show(pin)
        self.stage = self.hud = None      # set once there is a screen
        self.speaker = self.wake = None   # and a voice, and ears
        self.changed = lambda: None       # the page is told
        self.can_restart = lambda: False
        self._lock = threading.RLock()
        self.started = {s.key: self._in_file(s) for s in self._all()}
        for s in ("voice.tts_engine", "messages.enabled"):
            self.started[s] = self._look(cfg.raw, s)

    @property
    def quick_box(self):
        return self.mac_menu or self.windows_box

    def quick_notice(self):
        return getattr(getattr(self.hud, "quick", None), "notice", "")

    def _all(self):
        return [s for p in self.pages for s in p.settings if s.kind not in _BUTTONS]

    # ---------- what holds ----------
    @staticmethod
    def _look(raw, key: str):
        for part in key.split("."):
            raw = raw.get(part) if isinstance(raw, dict) else None
        return raw

    def _in_file(self, s: Setting):
        """What config.yaml and settings.yaml say, in the shape it should have."""
        got = self._look(self.cfg.raw, s.key)
        if got is None:
            options = self._options(s)
            got = s.default if s.default is not None else {"switch": True, "text": "", "slider": s.low, "time": "00:00", "choice": options[0][0] if options else "", "colour": "gold"}[s.kind]
        return bool(got) if s.kind == "switch" else str(got) if s.kind in ("text", "time") else got

    def _options(self, s: Setting) -> tuple:
        return tuple(s.options(self)) if callable(s.options) else s.options

    def value(self, s: Setting):
        if s.read:
            try:
                return s.read(self.brain)
            except (AttributeError, KeyError, TypeError):  # that part of him isn't there
                pass
        return self._in_file(s)

    def value_of(self, key: str):
        return self._look(self.cfg.raw, key)

    def _there(self, s: Setting) -> bool:
        try:
            return s.there is None or bool(s.there(self))
        except (AttributeError, KeyError, TypeError):
            return False

    def find(self, key: str) -> Setting | None:
        return next((s for s in self._all() if s.key == key and self._there(s)), None)

    def waiting(self) -> list[str]:
        """What counts only from the next start, and isn't as it was at this one."""
        return [s.key for s in self._all() if s.apply is None and s.kept is None and self._in_file(s) != self.started[s.key]]

    def picture(self) -> dict:
        """All of it, for the page to draw."""
        waiting, pages = self.waiting(), []
        for p in self.pages:
            rows = [self._row(s, waiting) for s in p.settings if self._there(s)]
            if rows:
                kept = all(s.kept or s.kind in _BUTTONS for s in p.settings)  # there is no other way for it to be, so nothing to put back
                pages.append({"key": p.key, "title": p.title, "about": p.about, "rows": rows, **({"kept": True} if kept else {})})
        return {"pages": pages, "waiting": len(waiting), "can_restart": bool(self.can_restart())}

    def _row(self, s: Setting, waiting) -> dict:
        row = {"key": s.key, "title": s.title, "help": s.help(self) if callable(s.help) else s.help, "kind": s.kind}
        if s.kind in _BUTTONS:
            return {**row, "say": s.say, "button": s.button}
        value = self.value(s)
        row.update(value=value, waits=s.key in waiting)
        if s.more:
            row["more"] = s.more(self)
        if s.kind == "colour":
            row["options"] = [list(o) for o in self._options(s)]
        if s.kind == "choice":  # something else that was set by hand is kept, and shown
            row["options"] = [list(o) for o in self._options(s)] + ([] if value in [o[0] for o in self._options(s)] else [[value, str(value) or "Something else"]])
        if s.most != 60:
            row["most"] = s.most
        if s.kind == "slider":
            row.update(low=min(s.low, value), high=max(s.high, value), step=s.step, unit=s.unit)
        return row

    # ---------- changing it ----------
    def _checked(self, s: Setting, value):
        if s.kind == "colour":
            pass  # clean() knows
        elif s.kind == "switch":
            if type(value) is not bool:
                raise Refused("That setting takes two choices. Choose on or off.")
        elif s.kind == "choice":
            if value not in [o[0] for o in self._options(s)]:
                raise Refused("That isn't one of the choices. Pick from the list.")
        elif s.kind == "slider":
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not s.low <= value <= s.high:
                raise Refused(f"That's outside the range. Choose a number from {s.low:g} to {s.high:g}.")
            steps = round((value - s.low) / s.step)
            value = round(s.low + steps * s.step, 4)
            value = int(value) if float(s.step).is_integer() and float(value).is_integer() else value
        elif s.kind == "time":
            try:
                value = datetime.strptime(str(value), "%H:%M").strftime("%H:%M")
            except ValueError:
                raise Refused("I need a time. Give it like 22:30.") from None
        else:
            value = re.sub(r"\s+", " ", re.sub(r"[\x00-\x1f\x7f{}<>]", " ", str(value))).strip()[:s.most]
            if s.key == "user_name" and not value:
                raise Refused("I need a name for you. Type one here.")
        if s.clean:
            value = s.clean(self, value)
        if s.check:
            s.check(self, value)
        return value

    def change(self, key: str, value) -> dict:
        """Check it, tell him, and keep it. {"ok", "waits"} or {"ok": False, "why"}."""
        with self._lock:
            s = self.find(key)
            if s is None:
                return {"ok": False, "why": "There is no such setting."}
            with preferences(self, [s]):
                try:
                    value = self._checked(s, value)
                    if s.kept:
                        s.kept(self, value)
                        self.changed()
                        return {"ok": True, "waits": False}
                    was = self._in_file(s)
                    self._put(s.key, value)
                    try:
                        if s.apply:
                            s.apply(self, value)
                        *into, last = s.key.split(".")
                        more = {last: value}
                        for part in reversed(into):
                            more = {part: more}
                        save_settings(more, self.cfg.folder)
                    except Exception:
                        self._put(s.key, was)
                        raise
                except Refused as e:
                    return {"ok": False, "why": str(e)}
                except (OSError, ValueError) as e:  # a settings.yaml that can't be read, or written
                    why = failures.caught(e) if isinstance(e, OSError) else "I couldn't read settings.yaml. Check the last change to that file."
                    return {"ok": False, "why": why}
        self.changed()
        return {"ok": True, "waits": s.apply is None and value != self.started[key]}

    def _put(self, key: str, value):
        """Into the config he is running with. The same dictionaries, as parts of him hold on to theirs."""
        at = self.cfg.raw
        *into, last = key.split(".")
        for part in into:
            if not isinstance(at.get(part), dict):
                at[part] = {}
            at = at[part]
        at[last] = value

    def reset(self, page: str) -> dict:
        """One page as it came."""
        with self._lock:
            p = next((p for p in self.pages if p.key == page), None)
            rows = [s for s in p.settings if s.kind not in _BUTTONS and s.kept is None and self._there(s)] if p else []
            if not rows:
                return {"ok": False, "why": "There is nothing to put back."}
            with preferences(self, rows):
                try:
                    base = yaml.safe_load((self.cfg.folder / "config.yaml").read_text(encoding="utf-8")) or {}
                    mine, was = Settings.__new__(Settings), {s.key: self.value(s) for s in rows}
                    mine.cfg = copy.copy(self.cfg)
                    mine.cfg.raw = on_top({}, base)
                    drop_settings([s.key for s in rows], self.cfg.folder)
                    for s in rows:
                        new = mine._in_file(s)
                        self._put(s.key, new)
                        if s.apply and new != was[s.key]:
                            s.apply(self, new)
                except Refused as e:
                    return {"ok": False, "why": str(e)}
                except (OSError, ValueError, yaml.YAMLError) as e:
                    why = failures.caught(e) if isinstance(e, OSError) else "I couldn't read settings.yaml. Check the last change to that file."
                    return {"ok": False, "why": why}
        self.changed()
        return {"ok": True}

    # ---------- by voice ----------
    def handle(self, text: str) -> str | None:
        """ "Show me your settings", "set your pace to 1.3", "restart yourself". None if it is about something else."""
        t = normalize(re.sub(r"(?<=\d)\.(?=\d)", "_", text.replace("’", "'"))).replace("_", ".")
        while (less := _TIDY.sub("", t)) != t:
            t = less
        # The Mac menu bar is also called the top bar. Keep these aliases
        # local to its controls, not other settings or the shortcut value.
        mac = after_preface(t)
        if re.fullmatch(r"(?:open|show|bring up) (?:the |your )?quick box", mac):
            mac = "open the quick box"
        if re.fullmatch(r"stay in the (?:menu|top) bar|(?:show|hide) (?:your|the) (?:menu|top) bar icon(?: (?:for me|would you|could you))*", mac):
            mac = re.sub(r"(?: (?:for me|would you|could you))+$", "", mac)
            mac = mac.replace("menu bar", "top bar").replace("the top bar icon", "your top bar icon")
        change_key = re.fullmatch(r"change (?:the |your )?quick box shortcut to (.+)", mac)
        if change_key or mac in ("open the quick box", "pin yourself in the corner", "read out what i type too", "stop reading out what i type"):
            if not self.quick_box:
                return "The quick box needs Jarvis.app on a Mac with Apple's command line tools."
            if change_key:
                return self._say_changed(self.find("quick.windows_key" if self.windows_box else "quick.key"), change_key[1])
            if "type" in mac:
                return self._say_changed(self.find("quick.speak_typed"), mac.startswith("read"))
            if self.brain._from_elsewhere() or not self.quick_open(mac.startswith("pin")):
                return "I can't show my quick box just now."
            return "Here I am."
        if self.mac_menu and not self.brain._from_elsewhere():
            notes = self.hud and self.hud.banners
            if said := self.mac_notes.handle(t, lambda key, value: self._say_changed(self.find(key), value), notes.may if notes else ""):
                return said
        if mac in ("stay in the top bar", "open full screen when you start", "hide your top bar icon", "show your top bar icon"):
            if not self.mac_menu:
                return "That needs Jarvis.app on a Mac with Apple's command line tools."
            if "icon" in mac:
                return self._say_changed(self.find("hud.top_bar"), mac.startswith("show"))
            stay = mac.startswith("stay")
            if not self.value_of("hud.top_bar" if stay else "hud.fullscreen"):
                first = self.change("hud.top_bar" if stay else "hud.fullscreen", True)
                if not first["ok"]:
                    return first["why"]
            return self._say_changed(self.find("hud.start_in"), "top_bar" if stay else "screen")
        if _RESTART.fullmatch(t):
            return self._restart()
        if self.stage and _CLOSE.fullmatch(t):
            self.stage.hide("settings")
            return "Gone."
        m = _WHOLE.fullmatch(t)
        if m:
            wanted = (m["page"] or "").strip()
            page = next((p for p in self.pages if wanted and (wanted == p.title.lower() or p.names and re.fullmatch(p.names, wanted))), None)
            if wanted and not page:
                return None
            return self._show(page.key if page else "")
        return self._by_name(t)

    def _show(self, page: str) -> str:
        if not self.stage:
            return f"My screen is off, {self.user}. Open the settings file in my folder."
        self.stage.show_settings(page)
        return f"Here are my settings, {self.user}. Change them there, or tell me."

    def _restart(self) -> str:
        updates = getattr(self.brain.actions, "updates", None)
        if not updates or not self.can_restart():
            return f"I can't start myself again the way I was opened this time, {self.user}. Close me and open me once more."
        updates.job = {"do": "restart"}  # main.py acts on it once this has been said, as it does for an update
        return f"Back in a moment, {self.user}."

    def _named(self, name: str) -> Setting | None:
        name = re.sub(r"^(?:your|the|jarvis's) ", "", name)
        return next((s for s in self._all() if s.names and self._there(s) and re.fullmatch(rf"(?:your |the )?(?:{s.names})", name)), None)

    def _by_name(self, t: str) -> str | None:
        if (m := re.fullmatch(r"stop (?:doing|using) (?P<name>.+)", t)) and (s := self._named(m["name"])) and s.kind == "switch":
            return self._say_changed(s, False)
        m = re.fullmatch(r"(?:turn|switch) (?:back )?(?P<on>on|off) (?P<name>.+)|(?:turn|switch) (?P<name2>.+?)(?: back)? (?P<on2>on|off)(?: again)?", t)
        if m:
            s = self._named(m["name"] or m["name2"])
            return self._say_changed(s, (m["on"] or m["on2"]) == "on") if s and s.kind == "switch" else None
        m = re.fullmatch(r"(?:set|change|switch|put|turn|make) (?P<name>.+?)(?: (?:up|down))? to (?P<to>.+)", t)
        s = self._named(m["name"]) if m else None
        if not s or s.kind == "switch":
            return None
        to = m["to"]
        if s.kind in ("choice", "colour"):
            value = next((v for v, label in self._options(s) if to in (str(v).lower(), label.lower())), None)
            return None if value is None else self._say_changed(s, value)
        if s.kind == "slider":
            n = re.fullmatch(r"(\d+(?:\.\d+)?) ?(%|percent)?(?: ?(?:seconds?|minutes?|times|x))?", to)
            if not n:
                return None
            value = float(n[1]) / (100 if s.unit == "%" and (n[2] or float(n[1]) > 1) else 1)
            return self._say_changed(s, value)
        if s.kind == "time":
            at = _clock_time(to)
            return self._say_changed(s, at) if at else None
        if s.key == "user_name" and to in CALLED:
            return self._say_changed(s, to)
        return self._say_changed(s, " ".join(w[:1].upper() + w[1:] for w in to.split()))

    def _say_changed(self, s: Setting, value) -> str:
        b = self.brain
        if s.key.startswith("room_ears.") and value and (b._from_elsewhere() or b.perhaps_not_me or b.always_allow.standing_in):
            return f"I only start listening to the room when you ask me yourself, at the computer, {self.user}."
        done = self.change(s.key, value)
        if not done["ok"]:
            return done["why"]
        if s.key == "quick.windows_key" and self.hud and self.hud.quick.host:
            if report := self.hud.quick.host.report(self.value(s)):
                return report
        return f"Done, {self.user}. That counts once I've been started again. Say “restart yourself” whenever it suits." if done["waits"] else f"Done, {self.user}."


def _clock_time(said: str) -> str:
    """ "10 pm", "22:30", "half past ten" is asking too much. "" if it isn't a time."""
    m = re.fullmatch(r"(\d{1,2})(?:[: .](\d\d))? ?(am|pm|a m|p m)?", said)
    if not m or int(m[1]) > 23 or int(m[2] or 0) > 59 or (m[3] and not 1 <= int(m[1]) <= 12) or not (m[2] or m[3]):
        return ""
    hour = int(m[1]) % 12 + 12 * m[3].startswith("p") if m[3] else int(m[1])
    return f"{hour:02d}:{m[2] or '00'}"
