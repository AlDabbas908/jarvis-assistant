"""Jarvis main loop: listen, route, answer through ChatGPT or Claude, speak (and show it all on the HUD)."""
from __future__ import annotations

import argparse
import atexit
import os
import queue
import random
import re
import sys
import threading
import time
import traceback
from contextlib import contextmanager, nullcontext, suppress
from contextvars import copy_context
from dataclasses import replace
from datetime import datetime

from . import undo_warning
from . import failures
from . import unreadable
from . import app_icon, certificates, corrections, own_chrome, own_hand, quick_ask, show, supervisor
from .conversation import cut, hidden, shown, unkept
from .hud.stage import MAX_CARD
from .pdf_page_jobs import safe_request
from .aloud import Narrator
from .brain import Brain, Reply, clean_for_speech
from .black_out_words import PRIVATE, for_log
from .codex_backend import CodexError, find_codex
from .config import load_config
from .convlog import Timer, make_log, previous_session
from .guest import GuestMode, Question, active as visiting
from .gaming import make_gaming
from .mac import IS_MAC, ask_to_allow
from .mac import heard as in_known_words
from .mac import said as in_mac_words
from .personality import BACK_TO_IT, ENDINGS, FILLERS, GOING_AHEAD, CALLED_OFF, NOT_CAUGHT, STILL_WORKING, WAITS_FOR_YOU, WOKEN, acks, goodbye, in_character, normalize, pick
from .own_sound import OwnSound
from .sound_devices import HIS as sound_devices
from .chess import WORDS as CHESS_WORDS
from .going_on import Alone, GoingOn, WentOn, adds_nothing, called_off, joined
from .what_heard import what_came_of_it
from .for_whom import LEFT_FOR, ON_SCREEN, STRAYS, meant_you, to_someone_else
from .model_names import answering
from . import known_as, slow_internet, working_on
from .interpreter import Bus as TongueBus
from .interpreter import Speaker as TongueSpeaker
from .interpreter import original
from .own_name import about_him, after_name, doubtful, fix_own_name, settle, without_last
from .school import HINTS, fix_levels
from .screen_share import LEAVING
from .router import QUICK, Decision
from .recovery import clock as time_of, reason
from .services import SAME, asked_for
from .stream import SpeechStream
from .voice_out import PrivateLine, SilentSpeaker, make_speaker, split_sentences


class NullBus:
    """Stands in for the HUD's event bus when the HUD is off."""
    state = "idle"
    muted = {"voice": False, "mic": False}
    call = threading.Event()  # the HUD's core was clicked: listen now, without "Hey Jarvis"
    enough = threading.Event()  # and again: stop listening

    def publish(self, event, **data):
        pass

    def watched(self, event=None) -> bool:
        return False


def _in_english(brain, text: str) -> str:
    """What was asked, in English if it was in another language (interpreter.py). That may take a call to a model."""
    if _in_private(brain):
        return text
    text = safe_request(brain, text)
    if getattr(brain, "match", None) and brain.match.request(text):
        return text  # he knows these club names in Arabic too
    return brain.tongues.english(text)


def _practising(brain):
    """The speaking partner while a language is being practised with him (partner.py), or None."""
    it, asked = getattr(brain, "partner", None), brain.actions
    if asked and asked.awaiting() and not asked.pending.parked:
        return None  # "Shall I send it?" was asked in English
    return it if it and it.listening() else None


def _taken_down(brain, transcribe, audio) -> str:
    """The words of a recording, in the language they are practising if they are."""
    practice = _practising(brain)
    return practice.hear(audio) if practice and practice.speaks.hearing else transcribe(audio)


def _speaking(brain, speaker):
    """Who to speak through for something said on the way to an answer: where it was asked, and in the language of the answer."""
    to, tongue = brain.away_speaker or speaker, brain.tongues.current
    return TongueSpeaker(to, tongue) if tongue else to


_busy = threading.Lock()  # one request at a time, whether spoken or typed
_offered = threading.Event()  # he has just said who wrote on WhatsApp or emailed: listen for a reply, without "Hey Jarvis"
_end_conversation = threading.Event()  # "that's all" typed on the HUD: stop waiting for a follow-up
_dismissed = threading.Event()         # he was waved away (hands/): the same, and at once
_shutdown = threading.Event()          # "goodbye" typed on the HUD: the voice loop should stop

_last_phone = [0.0]                    # and from their phone or other computer, when they aren't here to be told things
_unheard: list[str] = []                # the name he was given, if he couldn't get what listens for it
AWAY = ("phone", "computer")
_shared = [None]                       # what he shares with his other self (shared.py), to say he is leaving
_last_request = [0.0]                  # when the user last asked for anything (stops an alarm repeating)
ROUTER_SECONDS = 12.0                  # how long the router model gets before the usual route is taken
STILL_WAITING = 45.0                   # seconds between "still on it"s on a very long answer
NEARLY = 1.0                           # seconds the rest of a first sentence is given to come, once it has begun
ACK_AFTER = 0.4                        # seconds an answer is given to come before "right away, sir" is said
LESSON_CALL = 6.0                      # seconds listened to after "Hey Jarvis" in a lesson, as the teacher talks on
ALARM_TIMES, ALARM_GAP = 4, 12.0       # an alarm is said this often, this many seconds apart


def handle_command(command: str | None, text: str, brain: Brain, speaker, bus=NullBus(),
                   source: str = "voice") -> bool:
    """Shut down, end the conversation or stop: done here, the same whether spoken or typed,
    and never sent to a model. True if `command` was one of those (and has been dealt with)."""
    if visiting(brain):
        if source in AWAY:
            return True
        if command in ("quit", "end", "stop"):
            respond(brain, speaker, text, bus, source=source)
            return True
        return False
    if command not in ("quit", "end", "stop"):
        return False
    if command in ("stop", "end") and getattr(brain, "show_off", None) and brain.show_off.covered:
        _last_request[0] = time.time()
        brain.show_off.stop()
        return True  # don't read out a cancellation of an earlier, private question
    if brain.confirms(text):
        return False  # "shut it down" answering "Shut down the PC?" is a yes, not goodbye
    (_last_phone if source in AWAY else _last_request)[0] = time.time()
    if getattr(brain, "wake_up", None):
        brain.wake_up.end()  # they are up
    if command in ("stop", "end") and brain.actions and brain.actions.last_moment.undo():  # a message about to go; what asked for it says so
        brain.log.write("command", text=text, command=command, local="stopped a message from going", source=source)
        return True
    speaker, bus = brain.tongues.dress(text, speaker, bus)
    thinking = getattr(brain, "asked_now", None)
    if command == "stop" and source in ("typed", "quick") and thinking and thinking.leave():  # typed, or a click on Stop, while he thinks: respond says so
        if getattr(speaker, "speaking", None) is not None and speaker.speaking.is_set():
            _hush(speaker)  # his "one moment"
        brain.log.write("command", text=text, command=command, local="stopped thinking about it", source=source)
        return True
    if getattr(brain, "aloud", None) and brain.aloud.on:
        brain.aloud.pause()  # the place is kept: "carry on" goes on from there
    if (walkie := getattr(brain, "walkie", None)) and (said := walkie.hush()) and command != "quit":  # a goodbye shuts it too, and is still a goodbye
        bus.publish("reply", text=said, model="instant", route="instant", seconds=0)
        log = brain.log
        log.write("command", text=text, command=command, local="stopped the walkie-talkie", source=source)
        return True
    if tracks := getattr(brain, "hum_tracks", None):
        tracks.stop()
    if getattr(brain, "voice_recording", None):
        brain.voice_recording.stop()
    if getattr(brain, "pictures", None):
        brain.pictures.stop()  # the video
    if getattr(brain, "replays", None):
        brain.replays.stop()  # and their clip
    if getattr(brain, "week", None) and brain.week.on:
        brain.week.stop()
    log = brain.log
    user = brain.cfg.raw.get("user_name", "sir")
    typed = source in ("typed", "quick")
    if brain.stop_screen():  # Jarvis was using the mouse and keyboard: hands off, and he says so himself
        if command == "stop":
            log.write("command", text=text, command=command, local="stopped using the screen", source=source)
            return True
    if typed and getattr(speaker, "speaking", None) is not None and speaker.speaking.is_set():
        _hush(speaker)  # typed while Jarvis talks: cut the voice, as talking over it would
    if command in ("stop", "end"):
        kept_on = brain.actions.power.stop() if command == "stop" and brain.actions else None  # the PC was seconds from shutting down
        cancelled = kept_on or brain.cancel_pending()  # "cancel" / "nope" to "Shall I send it?"
        if cancelled:
            cancelled = in_character(cancelled)
            log.write("command", text=text, command=command, local="cancelled a waiting question",
                      reply=cancelled, source=source)
            bus.publish("heard", text=text, source=source)
            if source == "quick":
                bus.publish("reply", text=cancelled, model="instant", route="instant", seconds=0)
            speaker.say(cancelled)
            return True
    if command == "quit":
        log.write("command", text=text, command="quit", local="shut down", source=source)
        bus.publish("heard", text=text, source=source)
        repeating = [j for j in brain.repeats.items if not j.paused] if getattr(brain, "repeats", None) else []
        last = (goodbye(text, user=user) + (
            " Do note that your reminders can't sound while I'm off."
            if (brain.reminders and any(r.kind != "power" for r in brain.reminders.items)) or any(j.kind != "do" for j in repeating) else "") + (
            " Your repeating jobs wait until I'm back." if any(j.kind == "do" for j in repeating) else "") + (
            " What you've set to send later won't go while I'm off." if getattr(brain, "later", None) and any(i.mine for i in brain.later.items) else "") + (
            " The job you set for later won't start while I'm off. I'll ask about it when I'm back." if getattr(brain, "one_jobs", None) and any(i.state == "waiting" for i in brain.one_jobs.coming()) else "") + (
            " And I can't see things happen while I'm off, so what you've set for when they do waits until I'm back." if getattr(brain, "reactions", None) and brain.reactions.rules else "") + (
            f" And I won't {brain.actions.power.shutdown_set()} while I'm off." if brain.actions and brain.actions.power.shutdown_set() else "") + (
            " I'll write up your lesson when I'm back." if getattr(brain, "lessons", None) and brain.lessons.busy() else "") + (
            " I'll finish that research when I'm back." if getattr(brain, "research", None) and brain.research.busy() else "") + (
            " I'll go on looking for that better price when I'm back." if getattr(brain, "deals", None) and brain.deals.busy() else "") + (
            " I'll go on with that scam check when I'm back." if getattr(brain, "scam_check", None) and brain.scam_check.busy() else "") + (
            " The legion goes back out when I'm back." if getattr(brain, "legion", None) and brain.legion.busy() else "") + (
            " I'll carry on with your vault when I'm back." if getattr(brain, "vault_maker", None) and brain.vault_maker.busy() else "") + (
            " I'll finish what I'm making for you when I'm back." if getattr(brain, "maker", None) and brain.maker.busy() else "") + (
            " I'll carry on with your clip when I'm back." if getattr(brain, "replays", None) and brain.replays.busy() else "") + (
            " I'll finish your highlight reel when I'm back." if getattr(brain, "reels", None) and brain.reels.busy() else "") + (
            f" I was still {brain.apps.busy} {brain.apps.at[2] if brain.apps.at else 'apps'}, so ask me again if that isn't finished when I'm back." if getattr(brain, "apps", None) and brain.apps.busy else "") + (
            " Your Minecraft server is saving its world and shutting with me." if getattr(brain, "game_server", None) and brain.game_server.busy() else "") + (
            f" I was still adding {brain.mods.busy}, so ask me again when I'm back if it isn't in." if getattr(brain, "mods", None) and brain.mods.busy else "") + (
            " I'll carry on setting up this computer when I'm back." if getattr(brain, "new_pc", None) and brain.new_pc.busy() else "") + (
            " I'll finish the tool I'm building for you when I'm back." if getattr(brain, "gadgets", None) and brain.gadgets.busy() else "") + (
            " We'll finish your episode when I'm back." if getattr(brain, "podcasts", None) and brain.podcasts.busy() else "") + (
            " I'll finish your memory palace when I'm back." if getattr(brain, "palaces", None) and brain.palaces.busy() else "") + (
            " I'll finish what I'm designing for you when I'm back." if getattr(brain, "workshop", None) and brain.workshop.busy() else "") + (
            " I'll carry on with your job when I'm back." if getattr(brain, "errands", None) and brain.errands.busy() else "") + (
            " Your job in the cloud goes on without me." if getattr(brain, "errands", None) and any(j["state"] == "cloud" and (j.get("cloud") or {}).get("sent") for j in brain.errands.jobs) else "") + (
            " I'll go on watching when I'm back." if getattr(brain, "on_watch", None) and brain.on_watch.going() else "") + (
            " Your skill stops with me, so ask me for it again." if getattr(brain, "skills", None) and brain.skills.busy() else "") + (
            " Your plugin stops with me, so ask me for it again." if getattr(brain, "plugins", None) and brain.plugins.busy() else ""))
        if isinstance(speaker, TongueSpeaker):
            last = speaker.line(last)
        bus.publish("partial", text=last)  # on screen too, in case he is muted
        speaker.say(last)
        bus.publish("state", state="offline", goodbye=True)  # the HUD plays his end (core.js, fall)
        hud = getattr(getattr(brain, "settings", None), "hud", None)
        if hud and hud.bus.watched():
            from .updates import rest

            rest(hud.port)  # and has a button to start him again
    elif command == "stop":
        log.write("command", text=text, command="stop", local="stopped talking", source=source)
        if typed or source in AWAY:
            bus.publish("heard", text=text, source=source)
    else:
        log.write("command", text=text, command="end", local="ended the conversation", source=source)
        bus.publish("heard", text=text, source=source)
        if source not in AWAY:  # someone in the room may be talking to him too
            _end_conversation.set()
        speaker.say(pick(ENDINGS, user=user))
    return True


_CARRY_ON = re.compile(r"(sorry |no |please |ok |okay )*(carry on|go on|continue|keep going|as you were|"
                       r"you were saying|finish what you were saying)( please| sorry)*")


def left_unsaid(brain: Brain, speaker) -> str:
    """What Jarvis still had to say when he was cut off, from the start of that sentence."""
    if _in_private(brain):
        return ""  # it isn't kept, and what was said before isn't meant
    if brain.failed or not brain.history:
        return ""
    answer, cut = shown(brain.history.last()), getattr(speaker, "now_saying", "")
    if getattr(brain, "council", None) and (argued := brain.council.left(answer, cut)) is not None:
        return argued
    answer = brain.tongues.as_said(answer)
    # Cut off during a "one moment": none of the answer was heard, so all of it is left.
    return answer[answer.rfind(cut):] if cut and cut in answer else answer


def finish(brain: Brain, speaker, bus, unsaid: str):
    """Say the rest of an answer that was cut off, and draw the rest of the drawing if it had one."""
    if share := _shared_screen(brain):  # its beginning was fit to be heard, so the rest is
        with share.free_to_say():
            return speaker.say(unsaid)
    board = getattr(brain, "whiteboard", None)
    start = board.rest(unsaid) if board else None
    argued = brain.council.rest(unsaid) if getattr(brain, "council", None) else None  # each of them in their own voice
    if argued is not None:
        bus.publish("state", state="speaking", text="")
        return brain.council.last.give(speaker, getattr(brain, "stage", None), argued)
    bus.publish("state", state="speaking", text="" if start is not None else unsaid)
    if start is not None:
        board.last.give(speaker, getattr(brain, "stage", None), start)
    else:
        speaker.say(unsaid)


def _hush(speaker, wait: float = 3.0):
    """Stop Jarvis mid-sentence, then let it speak again once that sentence has stopped."""
    speaker.interrupt()
    _wait_quiet(speaker, wait)
    speaker.resume()


def _wait_quiet(speaker, wait: float = 3.0):
    deadline = time.time() + wait
    while speaker.speaking.is_set() and time.time() < deadline:
        time.sleep(0.02)


def _mic_allowed(mic, brain: Brain, speaker, wait: float = 6):
    """macOS gives an app that isn't allowed the microphone silence, not an error."""
    time.sleep(wait)
    if mic.heard_anything or not getattr(mic, "_there", True):  # there is none, which he has said
        return
    said = ask_to_allow("hear you", "Microphone")
    print(f"Jarvis: {said}")
    with _floor(brain):
        speaker.say(said)


def _in_private(brain):
    return bool(getattr(brain, "record", None) and brain.record.on)


def _say_private(brain, speaker, bus, said, source, silent=False):
    """A live answer, never a replay event, stage card or announcement for another screen."""
    if visiting(brain):
        return
    if source == "phone" and hasattr(speaker, "send"):
        from .phone_outbox import shown as asked

        line = {"n": 0, "who": "him", "text": said, "private": True}
        waits = brain.actions and brain.actions.awaiting() and brain.actions.pending
        if number := asked(waits or None, said):  # so that a yes from that page can be told to be for this
            line["question"] = number
        speaker.send({"said": line, "off_record": brain.record.on})
    elif source == "quick":  # that box alone, and in no menu or replay
        bus.publish("reply", text=said, model="instant", route="instant", seconds=0, private=True, _quick_private=True)
    elif source != "computer" and not _shared_screen(brain):
        bus.publish("private_reply", text=said)
    bus.publish("state", state="speaking")
    try:
        share = _shared_screen(brain)
        if not silent and (source == "phone" or not share or share.ears):
            speaker.say([PrivateLine(s) for s in split_sentences(said)] if len(said) > 450 else [PrivateLine(said)])
    finally:
        if clear := getattr(speaker, "forget_private", None):
            clear()
        bus.publish("state", state="idle")


def _private_turn(brain, speaker, text, bus, source, going, overheard, received, asked_at):
    from .off_record import confidential

    with _floor(brain), _busy, _speaking_to(brain, speaker if source in AWAY else None), confidential():
        if going:
            going.doing()
        a = brain.actions
        if a:
            _can_be_stopped(brain, source, speaker)
            a.came = asked_at
            a.received_at = received
        # What decides whose yes counts, and for which question, is the same as on the record.
        brain.perhaps_not_me, brain.said_aloud = overheard, source == "voice"
        try:
            if overheard and not brain.settles(text):
                said, kind = "Please ask me directly.", "off_record"
            elif source == "quick" and (req := quick_ask.current.get()) and (req.files or req.photo or req.selection):
                said, kind = "I can't read attachments off the record. Type your question instead.", "off_record"
            elif source == "computer" or brain.always_allow.standing_in:
                said, kind = "Please ask me directly while I'm off the record.", "off_record"
            else:
                reply = brain.record.reply(text)
                said, kind = (reply.spoken, reply.details["local"]) if reply else ("I left that alone.", "off_record")
            _say_private(brain, speaker, bus, said, source)
        except Exception as e:
            # Neither the exception nor the request is safe for _carefully or fault reports.
            kind = "off_record"
            try:
                _say_private(brain, speaker, bus, failures.caught(e), source)
            except Exception:
                pass
        finally:
            brain.perhaps_not_me = brain.said_aloud = False
            if a:
                a.received_at = None
        return dict(source=source, local=kind, route="instant", model="instant", private=True)


def _guest_turn(brain, speaker, text, bus, source, received=None):
    """Before correction, confirmation, the log or the owner's conversation. Never replay a queued turn across visits."""
    guest = getattr(brain, "guest", None)
    if not guest:
        return None
    if received is not None and received < guest.changed:
        return {}
    if source in AWAY or source in ("schedule", "offline") or source == "quick" and guest.on:
        return {} if guest.on else None
    if not guest.on and not guest.starts(text):
        return None
    with _busy:
        if received is not None and received < guest.changed:
            return {}
        already_on, ticket = guest.on, guest.visit
        if already_on:
            said = guest.answer(text)
        elif guest.starts(text):
            said = guest.start()
        else:
            return {}
        if said:
            if not already_on and not guest.on:
                bus.publish("reply", text=said, model="instant", route="instant", seconds=0)
            if isinstance(bus, NullBus):
                print(f"Jarvis: {shown(said)}")
            voice = show.public_voice(speaker)
            if already_on or guest.on:
                guest.speak(ticket if already_on else guest.visit, speaker, voice, said)
            else:
                voice(shown(said))
        bus.publish("state", state="idle")
    return dict(source=source, local="guest", route="instant", model="instant", reply="")


def respond(brain: Brain, speaker, text: str, bus=NullBus(), source: str = "voice", misheard: str | None = None, lead: str | None = None,
            overheard: bool = False, going=None, received: float | None = None) -> dict:
    if received is None and source == "voice":
        received = getattr(getattr(brain, "rounds", None), "heard_at", None) or None
    if (entry := _guest_turn(brain, speaker, text, bus, source, received)) is not None:
        return entry
    record = getattr(brain, "record", None)
    show_now = getattr(brain, "live_show", None)
    if not record or source in ("schedule", "offline") or show_now and show_now.on and not record.on:  # words of a show are for the slides
        return _ordinary_turn(brain, speaker, text, bus, source, misheard, lead, overheard, going, received)
    text = safe_request(brain, text)
    was_private = record.on
    # When it was said, not when its turn came: a yes said before the question isn't an answer to it.
    asked_at = time.time()
    if received is None:
        received = (getattr(brain.rounds, "heard_at", None) if source == "voice" else None) or time.monotonic()
    with _floor(brain), record.lock:
        if visiting(brain) or received < getattr(getattr(brain, "guest", None), "changed", 0):
            return {}
        if was_private and not record.on:
            # A request queued while private must not turn into an ordinary request on expiry.
            return dict(source=source, local="off_record", private=True)
        if not record.on and record.question and source != "computer" and not brain.settles(text):
            record._cancel()
        if record.takes(text):
            (_last_phone if source in AWAY else _last_request)[0] = time.time()
            return _private_turn(brain, speaker, text, bus, source, going, overheard, received, asked_at)
        return _ordinary_turn(brain, speaker, text, bus, source, misheard, lead, overheard, going, received, asked_at)


def _ordinary_turn(brain: Brain, speaker, text: str, bus=NullBus(), source: str = "voice", misheard: str | None = None, lead: str | None = None,
            overheard: bool = False, going=None, received: float | None = None, asked_at: float | None = None) -> dict:
    """One exchange. Returns its debug-log entry. source: voice, typed, phone, computer (the user's other one), or schedule for a repeating job (repeats.py),
    which nobody has just said, so `lead` goes before the answer and nothing is learned from it.
    overheard: it came after an answer and without his name, so it may have been said to someone else (for_whom.py).
    going: a going_on.Round, which listens on. If the user adds something before anything has come of this, that is in the entry's `went_on`."""
    text = safe_request(brain, text)
    if misheard:
        misheard = safe_request(brain, misheard)
    show_now = getattr(brain, "live_show", None)
    if show_now and show_now.on:
        if source in ("voice", "typed"):
            show_now.hear(text)
        return dict(source=source, local="live_show", route="instant", model="instant", reply="")
    own, phone, asked_at = source in ("schedule", "offline"), source in AWAY, asked_at or time.time()
    # A typed reply can queue behind another request. Voice can also wait for transcription.
    if received is None:
        received = (getattr(brain.rounds, "heard_at", None) if source == "voice" else None) or time.monotonic()
    if going is None and source in ("voice", "typed", "quick", "phone"):
        going = Alone(source)
    if not own:
        (_last_phone if phone else _last_request)[0] = asked_at
        if not phone and not overheard:
            _called_back(brain)
    # Dictated words and gap answers are data, even if they sound like another command.
    texts = getattr(brain, "reusable_texts", None)
    private_answer = text if texts and texts.taking_words() else None
    if private_answer is not None:
        text, misheard = "(answer about a saved text)", None
    performance = getattr(brain, "show_off", None)
    if performance and not (brain.dictation and brain.dictation.on):
        name = show.guest(brain.cast.clean(text))
        if name is not None:  # before announcing what was heard, changing the stage, or asking a model anything
            with _floor(brain), _busy:
                said = performance.give(name, brain, speaker, bus)
                entry = dict(source=source, text="Show off", local="show", route="instant", model="instant", reply=said, total_s=time.time() - asked_at)
                brain.log.write("exchange", **entry)
                return entry
        if getattr(brain, "wake_up", None):
            text = brain.wake_up.heard(text)
    heard_words, lesson = getattr(brain, "what_heard", None), ""
    if heard_words and not (own or overheard or original(text)) and brain.may_put_right():  # "that's not what I said, I said open Steam"
        right, lesson = heard_words.put_right(text)
        if right != text:
            print(f"(put right: {right})")
            text, misheard = right, None
    said, tongues, asked = original(text), brain.tongues, text
    in_english, heard_by = tongues.answers_in(text) is None, speaker
    speaker, bus = tongues.dress(text, speaker, bus)
    text = in_known_words(text)
    moods = getattr(brain, "moods", None)
    felt = moods.hear(text) if moods and not own else None
    with _floor(brain), _busy, _heard_out(brain, speaker), _speaking_to(brain, heard_by if phone else None), _as_usual(brain) if own else nullcontext():  # what is being read aloud waits meanwhile
        if visiting(brain) or received < getattr(getattr(brain, "guest", None), "changed", 0):
            return {}  # an owner request was still waiting for the floor when the visit began
        if source == "quick" and (req := quick_ask.current.get()) and not brain.settings.hud.quick.accepts(req):
            bus.publish("error", message="That question has gone. Ask me afresh.")
            return {}
        # A yes may have been queued behind the very request that raised the question.
        pending = getattr(brain.actions, "pending", None)
        if getattr(pending, "retry", False) and asked_at < pending.asked and brain.confirms(text):
            return dict(source=source, local="another_way", route="instant", model="instant", reply="")
        if source == "offline" and (brain.actions.awaiting() or brain.services.offline_since or _shutdown.is_set()):
            return {"left": True}  # somebody got here first, never answer a new pending question
        if performance and not (own or phone or overheard):
            performance.back(brain.stage)
        log = brain.log
        logged = for_log(text)
        entry: dict = {"source": source, "text": logged}  # one debug-log line per exchange
        if logged == PRIVATE:
            misheard = said = None
        if misheard:
            entry["misheard"] = misheard
        if said:
            entry["original"] = said
        clock = Timer()
        names = None if logged == PRIVATE or said or _practising(brain) else getattr(brain, "heard_names", None)
        learned = names.correct(text) if names and not own else None  # "no, Abbas": say so while the answer is on its way
        if learned:
            entry["learned_name"] = names.just_learned
        learned = learned or lesson or None
        if brain.actions:
            brain.actions.came = asked_at
            _can_be_stopped(brain, source, speaker if in_english else None)
        if names and brain.actions and not own:
            brain.actions.misheard = [w.split()[-1] for w in names.just_learned]
        before = brain.history[-1] if brain.history else None
        _begun(brain, PRIVATE if logged == PRIVATE else asked, source)
        try:
            if brain.actions:
                brain.actions.received_at = received
            brain.on_schedule, brain.perhaps_not_me, brain.said_aloud = own, overheard, source == "voice"
            if (own or overheard or source not in ("voice", "typed")) and getattr(brain, "remote", None):
                brain.remote.no_code()  # what is on the screen could be part of the answer
            tongues.begin(asked)
            brain.rounds.now = brain.asked_now = going
            deeds = getattr(brain, "deeds", None)
            before_group = getattr(deeds, "group", "")
            app_names = getattr(getattr(brain.actions, "pc", None), "_heard_as", None)
            before_apps = app_names.copy() if isinstance(app_names, dict) else {}
            if private_answer is not None:
                if not texts.waiting():
                    return entry  # expired while waiting for the floor
                quick = brain.instant(private_answer)
                _give(brain, quick, text, time.time(), speaker, bus, entry, clock, getattr(brain, "stage", None))
            else:
                def still_looking(line):
                    bus.publish("doing", text=line)
                    if not corrections.quiet("fillers") and not (going and going.talking()):
                        speaker.say(in_character(line))

                def interrupted():
                    return bool(_shutdown.is_set() or going and (going.dropped or getattr(going, "queued", False)))

                with slow_internet.exchange(brain.cfg.raw.get("slow_internet"), still_looking, interrupted) if not own else nullcontext():
                    _respond(brain, speaker, text, bus, entry, clock, lead if own else learned, asked, asked_at)
            if entry.get("local") == "bills":
                entry["text"] = brain.bills.PRIVATE
                for name in ("misheard", "original", "plainly", "asked_again", "retry_of", "here_half", "put_as", "learned_name"):
                    entry.pop(name, None)
            if entry.get("local") in ("live_show", "teleprompter", "went_wrong", "last_failure", "what_colour"):
                return entry  # no follow-up suggestion, memory or log
            if deeds and getattr(deeds, "group", "") != before_group:
                item = getattr(getattr(brain, "one_jobs", None), "on", None)
                if own and item:
                    item.group = deeds.group
                elif not own and not phone and getattr(brain, "stage", None) and len(entry.get("steps") or []) > 1:
                    from . import proof

                    rows = proof.actions(entry["steps"])
                    if len(rows) > 1 and not brain.actions.awaiting():
                        brain.stage.put_up(**proof.card(text, rows, key=deeds.group, deeds=deeds, group=deeds.group))
            if entry.get("not_for_me"):  # nor to be learned from, or kept
                if felt:
                    moods.take_back(felt)
                log.write("heard", note="not for me", route=entry.get("route"), model=entry.get("model"), total_s=clock())
                return entry
            if not phone:
                _show_notice(performance, speaker, bus)
            if getattr(brain, "habits", None):
                brain.habits.after(entry)
            if own:
                return entry
            private_request = entry.get("local") in ("photo_finder", "double_photos", "double_files", "bills", "lab_results", "black_out")
            if heard_words and private_request:
                # Keep the turn for cancelling its question, never the query or its raw transcription.
                heard_words.note(entry["text"], entry["text"], [], spoken=False, began=asked_at)
            elif heard_words and entry.get("local") != "what_heard":
                did, back = what_came_of_it(entry, deeds, before_group)
                heard_words.note(misheard or said or text, said or text, did, spoken=source == "voice" or bool(misheard), began=asked_at, back=back)
            if names and not private_request and entry.get("local") != "what_heard":
                a = brain.actions
                to = a.last_draft.split("\n", 1)[0] if a and a.drafted_at >= (asked_at if phone else _last_request[0]) else ""
                names.note(misheard or text, entry.get("reply", ""), spoken=source == "voice" or bool(misheard), to=to)
            if getattr(brain, "ways", None):
                if private_request or heard_words and heard_words.asking() or not brain._ways_here():
                    brain.ways.forget()
                else:
                    brain.ways.note(text, entry.get("steps"))
            if not phone and (notes := _banners(brain)):
                notes.answered(entry, source)
            if source != "computer":  # one answer goes back there, and nothing after it
                _offer_suggestion(brain, speaker, bus, entry)
            if not phone and in_english:  # what to say for it is in English, and it is about what he can do on this computer
                _mention_trouble(brain, speaker, bus, entry)
                _give_tip(brain, speaker, bus, entry)
            if getattr(brain, "memory", None):
                brain.memory.after(entry)  # learn from it once the conversation is over
            _give_way(brain, entry)
            if getattr(brain, "lessons", None):
                lessons = brain.lessons
                if getattr(lessons, "in_call", False):
                    from .call_notes import NOTICE
                    stage = brain.stage
                    visible = (stage and "card" in getattr(stage, "open", ())
                               and NOTICE in (getattr(stage, "card", None) or {}).get("text", "")
                               and not stage.presenting and not stage.shared)
                    if (source not in ("voice", "typed") or entry.get("local") != "call_notes"
                            or entry.get("kept_back") or NOTICE not in entry.get("reply", "")
                            or getattr(speaker, "last_interrupted", False)
                            or getattr(bus, "muted", {}).get("voice") and not visible):
                        lessons.cancel_unstarted_call()
                lessons.begin()  # only after delivering the notice
            if source in ("voice", "typed") and entry.get("local") == "hum_it":
                brain.hum_tracks.prompted()
            if source in ("voice", "typed") and entry.get("local") == "recording":
                # Never arm a take if its announcement was withheld or interrupted.
                brain.recordings.begin("" if entry.get("kept_back") or getattr(speaker, "last_interrupted", False) else text)
            missed = getattr(brain, "missed", None)
            line = missed.to_play() if missed else None  # "play it again"
            if line:
                heard_by.say([line])
        except WentOn as e:
            brain.begin_again(before)
            brain.drop_ahead()
            for job in going.jobs:
                job.waiting.leave()  # the models needn't go on with it either
            if isinstance(going, Alone):  # nobody else is there to say so
                entry.update(left=True, total_s=clock())
                log.write("exchange", **entry)
                bus.publish("state", state="speaking", text="")
                speaker.say(in_character(pick(CALLED_OFF, user=brain.cfg.raw.get("user_name", "sir"))))
                bus.publish("state", state="idle")
                return entry
            entry.update(went_on=e.more, total_s=clock())
            log.write("heard", note="they went on", went_on=e.more, route=entry.get("route"), model=entry.get("model"), total_s=entry["total_s"])
            return entry
        except Exception as e:
            entry["total_s"] = clock()
            failures.note_error(brain, e)
            log.error("exchange", e, **entry)
            raise
        finally:
            if getattr(getattr(brain, "lessons", None), "in_call", False):
                brain.lessons.cancel_unstarted_call()
            if getattr(brain, "doing", None):
                brain.doing.end()
            if brain.actions:
                brain.actions.received_at = None
            brain.on_schedule = brain.perhaps_not_me = brain.said_aloud = False
            brain.rounds.now = brain.asked_now = None
            brain.cast.spoke_at = time.time()
            tongues.end()
            if own and "total_s" not in entry:
                entry["total_s"] = clock()
                log.write("exchange", **entry)
                _change_version(brain, bus)
        entry["total_s"] = clock()
        if not own:
            _recorded(brain, entry, asked_at, before_group, before_apps)
        else:
            log.write("exchange", **entry)
        _change_version(brain, bus)
        return entry


def _recorded(brain, entry, started, before_group, before_apps):
    # Link the row to the action and the source of any learned fact without duplicating their words.
    source = getattr(getattr(brain, "memory", None), "_said", None)
    group = getattr(getattr(brain, "deeds", None), "group", "")
    extra = {"started": started}
    if group and group != before_group:
        extra["group"] = group
        from .forget_talk import note_ids

        if lines := note_ids(brain, group):
            extra["note_ids"] = lines
    if source and source.get("id") and source.get("at", 0) >= started:
        extra["memory_item"] = source["id"]
    apps = getattr(getattr(brain.actions, "pc", None), "_heard_as", None)
    if isinstance(apps, dict) and before_apps != apps:
        from .known import _id

        extra["heard_apps"] = [_id("app", k, v) for k, v in apps.items() if v != before_apps.get(k)]
    if not getattr(brain.log, "enabled", False) and hasattr(brain.history, "link"):
        brain.history.link(started, extra)
    brain.log.write("exchange", **(entry | extra))


def _can_be_stopped(brain: Brain, source: str, speaker):
    """For a send this request may lead to (last_moment.py). speaker: says whom it goes to, or None for the strip alone."""
    moment = brain.actions.last_moment
    share = _shared_screen(brain)

    def say(line: str):
        from .hud import HudSpeaker

        started = []
        with share.free_to_say() if share and not getattr(speaker, "far", False) else nullcontext():
            words = (line if share.ears else LEAVING) if share else in_character(line)
            if isinstance(speaker, HudSpeaker):
                speaker.say(words, began=started.append)
                return (bool(started) and not speaker.bus.muted["voice"] and not getattr(speaker, "lost", False)
                        and not getattr(speaker, "last_interrupted", False))
            speaker.say(words)
            return not isinstance(speaker, SilentSpeaker)
    moment.source, moment.say = source, speaker and say


def _begun(brain: Brain, text: str, source: str):
    """Note what he starts on, for after a crash (cut_off.py)."""
    doing, a = getattr(brain, "doing", None), brain.actions
    if doing:
        waits = a.pending if a and a.awaiting() else None
        preview = getattr(getattr(brain, "sign_it", None), "ready", None)
        if preview and waits is preview.asked:
            doing.begin("", "signing", private=True)
        else:
            doing.begin(text, source, private=bool(brain.dictation and brain.dictation.on), sending=bool(waits and waits.sending and not waits.parked))


def _float(hud, brain: Brain):
    """The small Jarvis over other windows, and the strip there before a message goes (hud/floating.py)."""
    small = hud.floating
    small.game = lambda: bool(hud.bus.showcase or _guarding(brain) or _shared_screen(brain)
                              or (getattr(brain, "gaming", None) and brain.gaming.playing))
    if sys.platform == "darwin":
        from .hud.bar import locked

        covered = small.covered
        small.covered = lambda: locked() or covered()
    if hud.stage.overlay:
        hud.stage.overlay.keep_off = lambda: bool(hud.bus.showcase or (getattr(brain, "gaming", None) and brain.gaming.off_limits()))
    if brain.actions:
        moment = brain.actions.last_moment
        moment.bus, moment.strip = hud.bus, small
        small.undo = lambda: not visiting(brain) and moment.undo()
    threading.Thread(target=small.run, args=(_shutdown,), name="small Jarvis", daemon=True).start()
    hud.wallpaper.game = small.game
    hud.centre.begin()
    threading.Thread(target=hud.wallpaper.run, args=(_shutdown,), name="wallpaper", daemon=True).start()


def listen_for_undo(mic, transcribe, bus, barge=None, speaker=None, noisy=lambda: False, quickly=lambda text: text):
    """What the voice loop does in the seconds before a message goes: hears "undo", "wait" or "no". Returns that (see LastMoment.listen),
    and a list in which what was said about anything else is left, for the loop to take as the next request."""
    from .actions.yes_no import confirm_reply
    from .voice_in import is_echo, record_utterance

    left_over: list = []

    def listen(left, latest: float, moment):
        curtain = getattr(bus, "show_number", 0)
        before = dict(getattr(bus, "mic", {"mode": "off"}))
        while left() > 0 and time.monotonic() < latest and not moment.over():
            if isinstance(getattr(bus, "share", None), GuestMode):
                break
            prefix = None
            if barge and barge.triggered.is_set():  # talked over him as he said whom it goes to
                prefix = barge.take()
                _wait_quiet(speaker)
                speaker.resume()
            elif bus.muted["mic"] or noisy():
                return  # music would be taken for someone talking, and keep it waiting
            bus.publish("mic", mode="open", why="undo", until=time.time() + left())
            audio = record_utterance(mic, 0.5, min(6.0, max(1.0, latest - time.monotonic())), start_timeout=max(0.1, left()), prefix=prefix, stop=moment.over)
            if audio is None:
                continue
            try:
                text = transcribe(audio)
            except Exception as e:  # couldn't make it out, so it may have been a no
                print(f"[error] speech recognition: {e.__class__.__name__}")
                text = "wait"
            if isinstance(getattr(bus, "share", None), GuestMode) or curtain != getattr(bus, "show_number", 0):
                break
            text = quickly(text)  # "undo" in another language
            if not text or _GRUNT.fullmatch(text.strip()) or is_echo(text, getattr(speaker, "recent", ())):
                continue
            if not getattr(bus, "off_record", False):
                print(f"You: {for_log(text)}")
            meant = moment.heard(text)
            if not meant and confirm_reply(text, sending=True) == "yes":
                continue  # neither hurry this one nor save a stray yes for the next question
            if meant in ("", "change"):
                left_over.append(audio)
            if meant or left_over:
                break
        bus.publish("mic", **before)
    return listen, left_over


@contextmanager
def _speaking_to(brain: Brain, phone):
    """While this lasts he is dealing with something asked from the phone or the other computer (its speaker, or None): he speaks and reads aloud there."""
    aloud = getattr(brain, "aloud", None)
    if aloud and (phone or not aloud.on):
        aloud.on_phone = bool(phone)
    brain.away_speaker = phone
    try:
        yield
    finally:
        brain.away_speaker = None


def _shared_screen(brain):
    """The ScreenShare (screen_share.py) while the user shares their screen, or None."""
    if guest := visiting(brain):
        return guest
    share = getattr(brain, "screen_share", None)
    return share if share and share.on else None


def _change_version(brain: Brain, bus):
    """He has just said he is off to update himself: close, and supervisor.py does the rest."""
    updates = getattr(brain.actions, "updates", None)
    if not updates or not updates.job:
        return
    brain.log.write("version", change=updates.job.get("do"), was=updates.job.get("from"), to=updates.job.get("to"))
    updates.leave()
    bus.publish("state", state="offline")
    if threading.current_thread() is threading.main_thread():
        _shutdown.set()
    else:  # typed on the HUD
        _stop_main(brain.log)


def _back_again(brain: Brain, speaker, bus):
    """He is up. If he was away to change version, say how that went."""
    from . import updates as own

    updates = getattr(brain.actions, "updates", None)
    said, card = updates.news() if updates else ("", None)
    if said:
        print(f"\nJarvis: {said}\n")
        brain.log.write("version", said=said, card=card)
        if card and brain.stage:
            brain.stage.put_up(**card)
        brain.history.append(("(you have just changed version)", said))
        bus.publish("reply", text=said, model="instant", route="instant", seconds=0)
        speaker.say(said)
    own.mark("started")
    welcome, brain.just_set_up = getattr(brain, "just_set_up", None), None
    if welcome:
        welcome()


def _welcome(brain: Brain, speaker, bus, left: dict, ask):
    """His first words after the setup, with what is still to be signed in to on a card. ask: takes what they asked for there."""
    user = brain.cfg.raw.get("user_name", "sir")
    hears = brain.cfg.voice.get("input_mode") != "text" and not getattr(getattr(brain, "recovery", None), "mic_lost", False)
    said = f"All set, {user}. Say my name and ask for anything." if hears else f"All set, {user}. Type to me whenever you like."
    card = left.get("card") or {}
    if brain.stage and card.get("text"):
        brain.stage.put_up(str(card.get("title") or "Welcome"), str(card["text"]))
    brain.history.append(("(you have just been set up)", said))
    bus.publish("reply", text=said, model="instant", route="instant", seconds=0)
    speaker.say(said)
    for wanted in left.get("ask") or []:
        ask(str(wanted))


@contextmanager
def _speaks(brain: Brain):
    """While this lasts nobody else speaks or answers."""
    with _busy, _floor(brain):
        yield


def _floor(brain: Brain):
    """While this lasts nothing is read aloud."""
    narrator = getattr(brain, "narrator", None)
    return narrator.floor() if narrator else nullcontext()


def _give_way(brain: Brain, entry: dict):
    """After something else was asked for in the middle of reading aloud: read on, unless it needs the quiet."""
    aloud = getattr(brain, "aloud", None)
    if not aloud or not aloud.on or entry.get("local") == "reading":
        return
    if any(isinstance(s, dict) and s.get("tool") == "podcast" and s.get("target") == "play" for s in entry.get("steps") or []):
        return  # it only begins with this
    loud = any(s.get("tool") in ("play_music", "use_screen", "shown_task") or (s.get("tool") == "media" and s.get("target") != "pause")
               for s in entry.get("steps") or [] if isinstance(s, dict))
    if loud or entry.get("local") == "hum_it" or brain.quizzing() or (brain.dictation and brain.dictation.on) or (brain.gaming and brain.gaming.playing):
        aloud.pause()
    elif entry.get("reply"):
        aloud.lead = pick(BACK_TO_IT)


def read_on(brain: Brain):
    """Read on, or start to, on a thread of its own: typed requests are still taken meanwhile."""
    narrator = getattr(brain, "narrator", None)
    if narrator and _reads_out(brain):
        threading.Thread(target=narrator.run, daemon=True).start()


def _reads_out(brain: Brain) -> bool:
    """Whether he has something open to read aloud, and may: not to a call the user shares their screen with."""
    share = _shared_screen(brain)
    if brain.aloud.on and share and not share.ears and not brain.aloud.on_phone:
        brain.aloud.pause()
    return brain.aloud.on


def _carefully(do, brain: Brain, speaker, bus=NullBus()):
    """Do one exchange. A bug in it is said aloud and he carries on, rather than closing without a word.
    (respond has already put it in the debug log.) What `do` returns, or None if it failed."""
    try:
        return do()
    except Exception as e:
        print(f"\n[error] {e.__class__.__name__}: {e}\n")
        try:
            sorry = in_character(spoken_error(e, brain.cfg.raw.get("user_name", "sir")))
            bus.publish("error", message=sorry, said=sorry)
            speaker.say(sorry)
        except Exception as again:
            print(f"[error] and that couldn't be said: {again}")
        bus.publish("state", state="idle")
        return None


def _mention_trouble(brain: Brain, speaker, bus, entry: dict):
    """Say once that ChatGPT or Claude is signed out or used up, after the other one has answered (see recovery.py)."""
    recovery = getattr(brain, "recovery", None)
    if (not recovery or entry.get("error") or entry.get("offered") or getattr(speaker, "last_interrupted", False) or getattr(bus, "muted", {}).get("voice")
            or str(entry.get("reply") or "").rstrip().endswith("?") or (brain.actions and brain.actions.awaiting())):
        return  # it can wait for the next answer
    more = recovery.mention()
    if more:
        entry["trouble"] = more
        _add(more, speaker, bus)


def _watch_internet(brain, speaker, bus, announce):
    """Say that the internet is back to who asked for something without it, and what came of an email or event Outlook was slow with."""
    recovery = brain.recovery
    recovery.speaker = speaker
    if waiting := recovery.later:
        def do(text):
            result = _carefully(lambda: respond(brain, speaker, text, bus, source="offline"), brain, speaker, bus)
            if result and result.get("left"):
                waiting.tell("I couldn't start that offline request safely. Please ask again.")
            elif brain.actions.awaiting():
                waiting.listen()

        def present(text, check):
            heard = announce(text, why="a request kept offline", check=check, here=True)
            return heard and not getattr(speaker, "last_interrupted", False)

        waiting.do = do
        waiting.tell = lambda text: announce(text, why="a request kept offline", urgent=False, here=True)
        waiting.present = present
        waiting.can_send = lambda: _free(brain, bus) and not (_reserved(brain) or brain.noting())
        waiting.free = lambda: waiting.can_send() and not _bad_moment(brain, bus)
        waiting.listen = lambda: None if getattr(speaker, "last_interrupted", False) else _offered.set()
    threading.Thread(target=recovery.run, name="internet", daemon=True, args=(
        lambda text: announce(text, why="the internet is back", urgent=False, here=True), lambda: _reserved(brain) or _bad_moment(brain, bus), _shutdown)).start()
    if hasattr(speaker, "when_lost"):
        speaker.when_lost(lambda lost: bus.publish("error", message="I can't find a speaker. Check your sound settings.") if lost else None)
    if hasattr(recovery.outlook, "caught_up"):
        recovery.outlook.caught_up = lambda text: threading.Thread(target=announce, args=(text,), kwargs={"why": "what Outlook did in the end"}, daemon=True).start()


def _give_tip(brain: Brain, speaker, bus, entry: dict):
    """Once in a while, mention something he can do that goes with what was just asked (see guide.py)."""
    hold = bool(getattr(speaker, "last_interrupted", False) or entry.get("offered") or entry.get("trouble") or getattr(bus, "muted", {}).get("voice"))
    tip = brain.tip(entry, hold)
    if tip:
        entry["tip"] = tip
        _add(tip, speaker, bus)


def _offer_suggestion(brain: Brain, speaker, bus, entry: dict):
    """If that went badly, ask whether to tell Jarvis's own project (see suggestions.py)."""
    offer = brain.suggest(entry, interrupted=getattr(speaker, "last_interrupted", False))
    if offer:
        entry["offered"] = offer
        _add(offer, speaker, bus)


def _add(more: str, speaker, bus):
    """Say one more thing after an answer."""
    more = in_character(more)
    print(f"Jarvis: {more}\n")
    bus.publish("reply", text=more, model="instant", route="instant", seconds=0)
    bus.publish("state", state="speaking", text=more)
    speaker.say(more)
    bus.publish("state", state="idle")


def _show_notice(performance, speaker, bus):
    """Wait for the next spoken answer or announcement. They may have left with their friend."""
    if performance and not (getattr(speaker, "last_interrupted", False) or getattr(bus, "muted", {}).get("voice")):
        if notice := performance.notice():
            _add(notice, speaker, bus)


def _give(brain: Brain, quick, text: str, started, speaker, bus, entry: dict, clock, stage, first: str | None = None, filled: bool = False):
    """Say an answer that needed no model, or that a model only had to find the words for (Brain.in_known_words)."""
    watches = getattr(brain, "chase_emails", None)
    if watches:
        from .chase_emails import SEND, STOP

        pending = brain.actions.pending
        reading = pending and pending.question in (SEND, STOP) and pending.question in quick.text
        if reading:
            watches.read_back_at = float("inf")  # an exception or cut-off leaves this question disarmed
    print(f"  -> {quick.decision.reason}")
    if going := getattr(brain.rounds, "now", None):
        going.doing()  # it is done, and he only waits to speak until they have finished
    failures.finish(brain, quick)
    if quick.details.get("local") == "cut_off":
        brain.failed = brain.doing.again() or brain.failed  # "say try again", he says
    if quick.details.get("local") == "ask_my_files":
        quick = replace(quick, text=unkept(quick.text), spoken=unkept(quick.spoken))
    if quick.details.get("local") in ("photo_finder", "double_photos", "double_files", "lab_results", "black_out"):
        entry["text"] = text = {"black_out": PRIVATE, "lab_results": "(lab readings)", "double_files": "(local file review)"}.get(quick.details["local"], "(local photo search)")
        for name in ("misheard", "original", "plainly", "asked_again", "retry_of", "here_half", "put_as"):
            entry.pop(name, None)
    entry.update(route=quick.decision.route, model=quick.model, reason=quick.decision.reason, **quick.details)
    bus.publish("route", route=quick.decision.route, model=quick.model, effort="", reason=quick.decision.reason)
    if getattr(brain, "week", None) and brain.week.film and quick.details.get("local") == "week" and \
            _show_week(brain, brain.week.film, speaker, bus, asked=True):
        quick.text = quick.spoken = shown(quick.text)
        return _finish_streamed(quick, "instant", started, bus, entry, clock)
    if quick.details.get("local") == "replay" and brain.replays.tour and _show_replay(brain, brain.replays.tour, speaker, bus):
        quick.text = quick.spoken = shown(quick.text)
        return _finish_streamed(quick, "instant", started, bus, entry, clock)
    quick = undo_warning.before_yes(brain, quick, bus)
    if stage:
        stage.answered(text, quick)
    if quick.details.get("to"):
        return _change_places(brain, quick, started, speaker, bus, entry, clock)
    lead = brain.cast.lead(quick, busy=bool(first or (brain.gaming and brain.gaming.playing) or asking(brain)))
    if lead:
        quick.spoken = f"{lead} {quick.spoken}"
    if first:
        speaker.say(first)
    _deliver(quick, quick.decision.route, started, speaker, bus, entry, clock, stage, filled)
    if watches and reading and brain.actions.pending is pending and not (entry.get("kept_back") or getattr(speaker, "last_interrupted", False)
                                                                       or getattr(speaker, "gone", False)):
        watches.read_back_at = time.monotonic()


def _in_known_words(brain: Brain, text: str, reply, entry: dict):
    """What came of a request that a model has put in words one of his own features knows, or None."""
    if not (getattr(reply, "hand_over", False) and reply.known_words):
        return None
    entry["put_as"] = reply.known_words
    if going := getattr(brain.rounds, "now", None):
        going.settle()  # what comes next does it
    try:
        return brain.in_known_words(text, reply.known_words)
    except CodexError as e:
        return e


def _respond(brain: Brain, speaker, text: str, bus, entry: dict, clock, first: str | None = None, asked_words="", asked_at=0):
    """first: something to say before the answer, instead of "one moment"."""
    from .photo_finder import request as local_photo
    from .double_photos import request as photo_review
    from .double_files import request as file_review
    from .lab_results import START as readings
    heard = "(local photo search)" if local_photo(text) or photo_review(text) else for_log(text)
    if file_review(text):
        heard = "(local file review)"
    lab = getattr(brain, "lab_results", None)
    if lab and (readings.match(text) or lab.waiting()):
        heard = "(lab readings)"  # the HUD records the request before we have the reply
    bus.publish("heard", text=heard, source=entry["source"])
    stage = getattr(brain, "stage", None)
    if stage:
        stage.begin(heard)
    user = brain.cfg.raw.get("user_name", "sir")
    started = time.time()
    going = getattr(brain.rounds, "now", None)
    over = None if brain.dictation and brain.dictation.on or brain.for_council(text) else brain.cast.calls_over(text)
    if over:  # "Hey Friday, open Spotify": she comes, and gets on with it
        entry["to"] = over[1]["to"]
        _change_places(brain, Reply(over[0], over[0], Decision("instant", "who has the PC"), "instant", details=over[1]), started, speaker, bus, {}, clock)
        text = over[2]
    text = brain.cast.clean(text)
    plainly = brain.plainly(text)  # "All right, mute my mic" is "mute my mic", to everything after this
    if plainly != text:
        text = entry["plainly"] = plainly
    again = brain.retry(text)  # "try again" after a failure: ask the failed request again
    if again:
        entry["retry_of"] = again
        text = again

    both = brain.for_both(text)
    if going and (again or both):
        going.doing()  # it isn't to be tried again twice, or done twice there
    if both:  # something on each computer: the other has done its part, and the rest is a request like any other
        entry["other_half"], rest = both
        if not rest:
            return _deliver(Reply(both[0], clean_for_speech(both[0]), Decision("instant", "your other computer"), "instant"),
                            "instant", started, speaker, bus, entry, clock, stage)
        if first:
            speaker.say(first)
            first = None
        _add(both[0], speaker, bus)
        text = entry["here_half"] = rest

    reports = getattr(brain, "reports", None)
    if reports:  # writing one up asks a model, which is the one thing here that takes a few seconds
        reports.holding = lambda: speaker.say(in_character(f"One moment, {user}, I'll write that up."))
    req = quick_ask.current.get()
    if req and req.material(text):
        bus.publish("state", state="thinking")
        quick = req.answer_material(brain, text)
    else:
        quick = brain.instant(text)
    entry["instant_s"] = clock()
    if quick and quick.details.get("local") in ("live_show", "teleprompter") and not quick.spoken:
        entry.update(local=quick.details["local"], route="instant", model="instant", reply="")
        return
    if quick:
        if quick.details.get("local") == "quick_command" and getattr(brain, "ways", None) and any(s.get("error") for s in quick.details.get("steps", ())):
            brain.retry_quick(text, quick)
        return _give(brain, quick, text, started, speaker, bus, entry, clock, stage, first)

    full = text  # what "try again" sends, "ask Claude" and all
    asked, text = asked_for(text)
    if text == SAME:
        text = brain.last_question()
        if text is None:
            return _deliver(Reply(*[f"Gladly, {user}. What shall I ask {asked}?"] * 2, Decision("instant", "nothing asked yet"), "instant"),
                            "instant", started, speaker, bus, entry, clock, stage)
        entry["asked_again"] = text
    first = " ".join(x for x in (first, brain.services.lacks(asked)) if x) or None
    if going:
        going.thinks = True  # nothing comes of it before a model has answered, so it can be left
    bus.publish("state", state="routing", stop=bool(going and going.open))
    after = float((brain.cfg.raw.get("speed") or {}).get("filler_after_seconds", 1.5))
    decision = brain.local_route(text)
    early, filled = None, False
    if decision is None:
        # The router model has to decide. Meanwhile start the answer on the default route,
        # which is usually where it lands: then the router's time is no longer added on top.
        guess = brain.fallback_decision()
        guess.service = asked
        if (brain.cfg.router.get("answer_while_routing", True) and brain.can_stream(guess) and not brain.services.pacing.active(brain.chosen(guess).service)):
            early = _Answer(brain, text, guess, remember=False)
        brain.plan_ahead(text, asked)  # four in five of these turn out to be jobs for the PC
        routed: dict = {}

        def pick_route():
            try:
                routed["d"] = brain.route(text)
            except Exception as e:  # a bug there is no reason to leave the request unanswered
                entry["router_error"] = f"{e.__class__.__name__}: {e}"
        router = threading.Thread(target=copy_context().run, args=(pick_route,), daemon=True)
        router.start()
        router.join(after)
        if going:
            going.check()
        while going and going.talking() and router.is_alive():
            router.join(0.1)
        if router.is_alive():
            if first or not corrections.quiet("fillers"):
                speaker.say(first or pick(FILLERS, short=True, user=user))
            filled, first = True, None
            until = time.monotonic() + ROUTER_SECONDS - after  # a model that hangs isn't waited for
            while router.is_alive() and time.monotonic() < until:
                router.join(0.1)
                if going:
                    going.check()
            if going:
                going.check()
        decision = routed.get("d") or brain.fallback_decision()
        if "d" not in routed:
            decision.reason = "couldn't tell what kind of request it is"
        entry["router_model"] = True
    elif decision.reason == QUICK and brain.likely_job(text):
        brain.plan_ahead(text, asked)
    entry["route_s"] = clock()
    if early and early.decision.route == decision.route:
        decision.chosen = early.decision.chosen  # already being answered there
    decision.service = asked
    if going and not brain.can_begin_again(decision):
        going.doing()
    route = brain.chosen(decision, text)
    tier = " fast" if route.fast else ""
    print(f"  -> {route.name} ({route.model}, {route.effort}{tier}) because {decision.reason}")
    entry.update(route=route.name, model=route.model, effort=route.effort, fast=route.fast, reason=decision.reason)
    bus.publish("route", route=route.name, model=route.model, effort=route.effort, reason=decision.reason, **answering(route))
    bus.publish("state", state="thinking", route=route.name, model=route.model, stop=bool(going and going.open))

    if early and early.decision.route == decision.route:
        job = early
        entry["early_answer"] = "used"
    else:
        if early:
            entry["early_answer"] = "not needed"  # left to finish on its own and ignored
        job = _Answer(brain, text, decision)
    job.show(bus)
    stream = job.stream
    if first:
        speaker.say(first)
        filled = True
    filled = _fill_silence(_unless(going, job.ready), route, speaker, user, after, filled=filled, begun=stream and (lambda: stream.begun))
    if stream and stream.spoken:
        if going:
            going.settle()
        entry["first_sentence_s"] = clock()
        _speak_stream(stream, speaker, bus, _shows_card(stage, text, job))
        entry["spoken_s"] = clock()
    job.worker.join()
    result = job.result
    reply = result["reply"]
    if getattr(reply, "hand_over", False):  # it needs doing, not answering: straight to the route that can
        entry["handed_over"] = route.name
        known = None if decision.route == brain.actions_route else _in_known_words(brain, text, reply, entry)
        if isinstance(known, Reply):
            entry["answer_s"] = clock()
            return _give(brain, known, text, started, speaker, bus, entry, clock, stage, filled=filled)
        planned = decision.route == brain.actions_route  # it was a plan already that named one of his own features
        decision = brain.takes_over(decision)
        route = brain.chosen(decision)
        print(f"  -> {route.name} ({route.model}) because {decision.reason}")
        entry.update(route=route.name, model=route.model, effort=route.effort, fast=route.fast, reason=decision.reason)
        bus.publish("route", route=route.name, model=route.model, effort=route.effort, reason=decision.reason, **answering(route))
        bus.publish("state", state="thinking", route=route.name, model=route.model, stop=bool(going and going.open))
        if not planned:
            job, stream = _Answer(brain, text, decision), None
            job.show(bus)
            filled = _fill_silence(_unless(going, job.ready), route, speaker, user, after, filled=filled, short=True) or filled
            job.worker.join()
            reply = job.result["reply"]
        if getattr(reply, "hand_over", False):
            entry.update(reply.details)
            known = _in_known_words(brain, text, reply, entry)
            if isinstance(known, Reply):
                entry["answer_s"] = clock()
                return _give(brain, known, text, started, speaker, bus, entry, clock, stage, filled=filled)
            with working_on.heard_by(job.waiting):  # it may have to be planned once more: that is told of, and can be left, like the first
                reply = known or brain.known_after_all(text, reply)
    elif not isinstance(reply, Exception) and reply.details.get("become"):  # a model understood who they want
        turn = brain._change_places(who=reply.details["become"])
        if turn:
            entry.update(turn.details, answer_s=clock())
            return _change_places(brain, turn, time.time(), speaker, bus, entry, clock)
        reply = Reply(text="", spoken=pick(WOKEN, user=user), decision=decision, model=route.model)  # they are here already
        reply.text = reply.spoken
    elif not isinstance(reply, Exception) and reply.details.get("to"):  # a character has just been made, and comes in (character_maker.py)
        entry.update(reply.details, answer_s=clock())
        return _change_places(brain, reply, time.time(), speaker, bus, entry, clock)
    elif job is early and not isinstance(reply, Exception):
        brain.keep(text, reply)
    entry["answer_s"] = clock()
    if isinstance(reply, WentOn):
        raise reply
    if going and not (stream and stream.spoken):
        going.settle()
    if not isinstance(reply, Exception) and reply.details.get("not_for_me"):
        entry["not_for_me"] = True
        return _left(brain, text, bus)
    if isinstance(reply, Exception):
        message = str(reply)
        print(f"\n[error] {message}\n")
        entry.update(error=f"{reply.__class__.__name__}: {message}", error_kind=getattr(reply, "kind", None),
                     traceback="".join(traceback.format_exception(type(reply), reply, reply.__traceback__)))
        sorry = spoken_error(reply, user)
        offline = getattr(brain, "offline_later", None)
        if getattr(reply, "kind", None) == "offline" and offline and not brain.on_schedule:
            local = (entry["source"] in ("voice", "typed") and not brain.perhaps_not_me and "other_half" not in entry
                     and not brain.noting() and not (brain.dictation and brain.dictation.on) and "asked_again" not in entry)
            sorry = offline.failed(again or asked_words or full, asked_at or started, local)
        sorry = in_character(sorry)
        problem = failures.note_error(brain, reply)
        if isinstance(speaker, TongueSpeaker):
            # A sign-in failure can't depend on a second call to that sign-in.
            if offline and problem[0] == "offline" or getattr(reply, "before", None):
                sorry = speaker.line(sorry)
            else:
                from .failure_words import local

                sorry = speaker.ready(local(speaker._tongue.code, problem))
        # The clock belongs on screen. Extract only the duration from the
        # provider's fixed timeout format, never echo a model name or diagnostic.
        shown_error = sorry
        if isinstance(reply, CodexError) and problem[0] == "timeout":
            if elapsed := re.fullmatch(r"[\w.-]+ took longer than ([1-9]\d{0,4})(?:\.0+)? seconds\.?", message):
                shown_error = f"{sorry} ({elapsed[1]} s)"
        bus.publish("error", message=shown_error, said=sorry, next=what_next(reply))
        bus.publish("state", state="speaking")
        if entry["source"] != "offline":
            brain.failed = full  # so "try again" knows what to try
        if getattr(reply, "kind", None) == "offline" and getattr(brain, "recovery", None) and not offline:
            brain.recovery.told()
        speaker.say(sorry)
        bus.publish("state", state="idle")
        return
    brain.failed = None
    failures.finish(brain, reply)
    entry.update(reply.details)
    streamed = stream and stream.spoken and "denied_first" not in reply.details
    if stream and stream.spoken and not streamed and reply.spoken.startswith(stream.text):
        reply = replace(reply, spoken=reply.spoken[len(stream.text):].strip())  # its beginning has been said, and the rest was checked first
    reply = undo_warning.before_yes(brain, reply, bus)
    if stage and not streamed:
        stage.answered(text, reply)
    if streamed:
        entry["streamed"] = True
        _finish_streamed(reply, route.name, started, bus, entry, clock)
        return
    _deliver(reply, route.name, started, speaker, bus, entry, clock, stage, filled)


def _unless(going, ready):
    """ready(), unless the user goes on meanwhile: then WentOn is raised. While they talk it doesn't give up, or he would say "one moment" over them."""
    if not going:
        return ready

    def wait(timeout) -> bool:
        until = time.monotonic() + timeout
        while True:
            going.check()
            left = until - time.monotonic()
            if ready(max(0.0, min(0.1, left))):
                return True
            if left <= 0 and not going.talking():
                return False
    return wait


def _left(brain: Brain, text: str, bus):
    """It was said to someone else, after an answer of his. He keeps out of it, and it can still be answered after all."""
    print("(not for me)")
    brain.left = None if _in_private(brain) else (text, time.time())
    bus.publish("reply", text=ON_SCREEN, model="instant", route="instant", seconds=0)
    bus.publish("state", state="idle")


def _change_places(brain: Brain, reply, started, speaker, bus, entry: dict, clock):
    """Jarvis, Friday, Ultron, Edith or the user's own character makes way for another (see cast.py): one says a last word, or is cut off in it, there is
    a scene on the HUD, and the other speaks in a voice of their own."""
    who = reply.details["to"]
    bus.publish("state", state="speaking", text="")
    bus.publish("character", who=who, own=brain.cast.own_picture)
    watched = getattr(bus, "watched", None)
    scene = bool(watched and watched()) and not getattr(speaker, "far", False) and not (brain.gaming and brain.gaming.playing)
    speaker.scene = scene  # its noise isn't the user cutting in
    try:
        bus.publish("partial", text=reply.details["first"])
        speaker.say(reply.details["first"])
        until = started + reply.details["wait"]
        if scene:
            bus.publish("state", state="speaking", text="")
        while scene and time.time() < until and not getattr(speaker, "last_interrupted", False) and not _shutdown.is_set():
            time.sleep(0.05)
        become = getattr(speaker, "become", None)
        if become:
            become(brain.cast.voice)
        _deliver(reply, "instant", started, speaker, bus, entry, clock)
    finally:
        speaker.scene = False


def _show_week(brain: Brain, film: dict, speaker, bus, asked: bool = False) -> bool:
    """The user's week as a film in his window (week.py). False if there is no window in sight for it, and nothing has been said.
    asked: they have just asked for it, so his window may come up."""
    offer, watched = getattr(bus, "offer_week", None), getattr(bus, "watched", None)
    if not (offer and watched and watched()) or getattr(speaker, "far", False) or (brain.gaming and brain.gaming.playing):
        return False
    stage = getattr(brain, "stage", None)
    taken = offer(film, wait=1.0)
    if not taken and asked and stage:  # it is minimised, or behind something. Not done otherwise: it would no longer fill the screen
        try:
            taken = stage.window("restore") and offer(film, wait=2.0)
        except Exception as e:
            print(f"(couldn't bring my window up: {e.__class__.__name__}: {e})")
    if not taken:
        return False
    speaker.scene = True  # it has a sound of its own, which isn't the user cutting in
    try:
        brain.week.show(film, speaker, bus.publish, stopped=_shutdown.is_set,
                        voiced=lambda: not bus.muted["voice"] and not isinstance(getattr(speaker, "inner", speaker), SilentSpeaker))
    finally:
        speaker.scene = False
        if stage:
            stage.put_up(**film["card"])
    return True


def _show_replay(brain: Brain, tour, speaker, bus) -> bool:
    """Take the user through a clip on his screen (replays.py). False if there is no window in sight for it, and nothing has been said."""
    stage, watched = getattr(brain, "stage", None), getattr(bus, "watched", None)
    if not (stage and watched) or getattr(speaker, "far", False) or brain.replays.far() or (brain.gaming and brain.gaming.playing):
        return False
    try:
        stage.window("front")
    except Exception as e:
        print(f"(couldn't bring my window up: {e.__class__.__name__}: {e})")
    if not watched() or brain.replays.showing() is not tour.up:
        return False
    speaker.scene = True  # the clip has a sound of its own, which isn't the user cutting in
    try:
        brain.replays.show(tour, speaker, stopped=_shutdown.is_set,
                           voiced=lambda: not bus.muted["voice"] and not isinstance(getattr(speaker, "inner", speaker), SilentSpeaker))
    finally:
        speaker.scene = False
    return True


def _shows_card(stage, text, job):
    """Puts the answer's card up as soon as it is written, while Jarvis is still talking. Call it often."""
    shown = []

    def check():
        reply = job.result.get("reply")
        if stage and reply is not None and not shown and not isinstance(reply, Exception) and not reply.hand_over:
            shown.append(True)
            stage.answered(text, reply)
    return check


def _speak_stream(stream, speaker, bus, check=lambda: None):
    """Say the answer sentence by sentence as ChatGPT writes it, showing it on the HUD as it grows."""
    slow_internet.answering()
    bus.publish("state", state="speaking", text="")
    from . import council

    if isinstance(stream, council.Stream):
        return council.perform(stream, speaker, bus, check)

    def pieces():
        so_far = []
        for said in stream:
            if isinstance(speaker, TongueSpeaker) and not hasattr(said, "pause"):  # else it knows its language (partner.py)
                said = speaker.line(said)
            so_far.append(said)
            bus.publish("partial", text=" ".join(so_far))
            yield said
            check()

    speaker.say(pieces())
    check()


def _finish_streamed(reply, route_name, started, bus, entry, clock):
    print(f"\nJarvis: {reply.text}\n")
    entry["reply"] = reply.text
    if reply.spoken != reply.text:
        entry["spoken"] = reply.spoken
    entry["reply_s"] = clock()
    bus.publish("reply", text=reply.text, model=reply.model, route=route_name,
                seconds=round(time.time() - started, 1))
    bus.publish("state", state="idle")


def _leave_phones(brain) -> bool:
    """Stop, pressed on the phone while he thinks about what was asked there: or he would go on, and the next request would wait for it.
    What the computer asked meanwhile is not the phone's to stop."""
    now = getattr(brain, "asked_now", None)
    return bool(now and getattr(now, "source", "") == "phone" and now.leave())


def what_next(e: BaseException) -> str:
    """What the button under it asks, if there is something to press about it."""
    from . import release

    kind = getattr(e, "kind", None) if isinstance(e, CodexError) else None
    return "" if kind == "model" else "run your setup" if kind == "login" and release.installed() else "try again"


def spoken_error(e: BaseException, user: str) -> str:
    """Say what actually went wrong, in a sentence, with what to do about it."""
    kind = getattr(e, "kind", None) if isinstance(e, CodexError) else None
    service = getattr(e, "service", "ChatGPT")
    before = getattr(e, "before", None)
    if kind == "portal":
        return slow_internet.SIGN_IN
    if kind in ("down", "timeout") and before and before.kind in ("down", "timeout"):
        return "Neither ChatGPT nor Claude is answering, so try again in a minute."
    if kind == "odd":
        from .model_answers import SORRY

        return SORRY
    if before is not None and kind != "offline":
        first, then = (reason(x.kind, x.service, x.resets_at) for x in (before, e))
        return f"Neither ChatGPT nor Claude can answer just now, {user}: {first}, and {then}. Say try again in a while."
    if kind == "offline":
        return f"The internet seems to be down, {user}. I can still open things, set timers and see to this computer, and I'll tell you when it's back."
    if kind == "down":
        return f"{service} isn't answering just now, {user}, so try again in a minute."
    if kind == "timeout":
        return f"Sorry, {user}, {service} took too long over that one. Try one part at a time."
    if kind == "limit":
        until = getattr(e, "resets_at", None)
        when = f"at {time_of(until)}" if until and until > time.time() else "after a while"
        return f"I'm afraid we've hit your {service} usage limit, {user}. It resets {when}. Try again then."
    if kind == "login":
        from . import release

        if release.installed():
            return f"I've been signed out of {service}, {user}. Say \"run your setup\" and sign in again there."
        return f"I've been signed out of {service}, {user}. Sign in again on this computer."
    if isinstance(e, CodexError) and failures.kind(e) == "other":
        return f"I got no answer from {service}. I don't know why. I'll wait. Try again in a minute."
    return failures.caught(e)


def _deliver(reply, route_name, started, speaker, bus, entry=None, clock=None, stage=None, filled=False):
    slow_internet.answering()
    if getattr(reply, "details", {}).get("local") in ("ask_page", "ask_video", "small_print"):
        reply = replace(reply, text=unkept(reply.text), spoken=unkept(reply.spoken))
    share = getattr(bus, "share", None)
    local = getattr(reply, "details", {}).get("local")
    if local in ("mac_contacts", "what_colour") and hidden(reply.text) != reply.text and (
            share or getattr(speaker, "far", False) or getattr(bus, "showcase", None) or
            getattr(stage, "presenting", False) or getattr(getattr(stage, "lock", None), "up", False)):
        if local == "what_colour":
            from .what_colour import PRIVATE
        else:
            from .mac_contacts import PRIVATE

        reply = replace(reply, text=PRIVATE, spoken=PRIVATE)  # even if sharing began during the lookup
    if not share or getattr(speaker, "far", False):
        return _give_answer(reply, route_name, started, speaker, bus, entry, clock, stage, filled)
    whole = reply
    reply, kept_back = share.screen(reply, entry, scheduled=bool(entry and entry.get("source") in ("schedule", "offline")))
    if reply:
        with share.free_to_say():
            _give_answer(reply, route_name, started, speaker, bus, entry, clock, stage, filled)
    else:
        bus.publish("state", state="idle")
    if kept_back and entry is not None:  # the log is the user's own, and what he learns from
        entry.update(reply=hidden(whole.text), kept_back=True)


def _give_answer(reply, route_name, started, speaker, bus, entry=None, clock=None, stage=None, filled=False):
    local = getattr(reply, "details", {}).get("local")
    local_only = local in ("mac_contacts", "reusable_texts", "what_colour")
    as_asked = shown(reply.text)
    notice = getattr(reply, "before_readback", "")
    if notice:
        reply = replace(reply, text=undo_warning.with_warning(reply.text, notice))
    if not local_only and (reply.model == "instant" or route_name == "pc"):
        reply = replace(reply, text=in_mac_words(reply.text), spoken=in_mac_words(reply.spoken))
        reply = replace(reply, text=in_character(reply.text), spoken=in_character(reply.spoken))
    # What people wrote to the user is said and shown, and kept nowhere: not in the window either, or in the log.
    kept, text, spoken = hidden(reply.text), shown(reply.text), _once(shown(reply.spoken), filled)
    private = kept != text
    if local_only or local == "went_wrong":  # neither the caption nor the voice goes through a translator, even for a follow-up yes
        if isinstance(speaker, TongueSpeaker):
            speaker = speaker._inner
        if local_only and isinstance(bus, TongueBus):
            bus = bus._inner
    private_speech = local == "went_wrong" or (local_only or local in ("spending", "rewind", "lab_results")) and hidden(reply.spoken) != shown(reply.spoken)
    if local == "last_failure" and isinstance(speaker, TongueSpeaker):
        text = spoken = speaker.ready(text)
    elif isinstance(speaker, TongueSpeaker) and not private_speech and not getattr(reply, "board", None):  # a drawing's words were written in that language if they are to be (brain._draw)
        text, spoken = speaker.reply(reply.text, reply.spoken)
    lock = getattr(stage, "lock", None)
    if lock and private:
        lock.keep_back()
    print(f"\nJarvis: {kept}\n")
    if entry is not None:
        entry["reply"] = kept
        if reply.spoken != reply.text:
            entry["spoken"] = hidden(reply.spoken)
        entry["reply_s"] = clock()
    box_only = private and quick_ask.current.get() is not None
    if local_only and private and not box_only:
        # The current answer only. "reply" goes into the HUD's replay log.
        bus.publish("partial", text=text, private=True)
    elif local != "went_wrong":  # the private card is on screen, never put a copy in the replay log
        bus.publish("reply", text=text, model=reply.model, route=route_name,
                    seconds=round(time.time() - started, 1), **({"private": True, "log_text": kept} if private else {}),
                    **({"as_asked": as_asked} if as_asked != text else {}),
                    **({"_quick_private": True} if box_only else {}))
    # Leave "thinking" first, so the HUD shows the answer as speech, not as a filler line.
    bus.publish("state", state="speaking", text="" if private or private_speech or getattr(reply, "board", None) else spoken)
    if private_speech:
        if not (lock and lock.up or getattr(bus, "showcase", None) and not getattr(bus, "share", None)):
            lines = [PrivateLine(s) for s in split_sentences(spoken)]
            if local == "mac_contacts":
                for line in lines:
                    line.pace = 0.82
            speaker.say(lines)
    elif getattr(reply, "board", None):
        reply.board.give(speaker, stage)  # the drawing goes up as he talks
    else:
        if notice:
            speaker.say(notice)
        speaker.say(spoken)
    bus.publish("state", state="idle")


class _Answer:
    """One answer being written on a background thread, streamed into speech where it can be."""

    def __init__(self, brain: Brain, text: str, decision, remember: bool = True):
        from . import council, partner

        self.decision = decision
        self.stream = None if not brain.can_stream(decision) else brain.council.stream() if decision.route == council.ROUTE else \
            brain.partner.stream(text) if decision.route == partner.ROUTE else \
            SpeechStream(hold=lambda said: brain.may_be_wrong(text, said))
        self.result: dict = {}
        self.going = going = getattr(brain.rounds, "now", None)
        self.at, self._tell = "", None  # what the model is doing, and who is told

        self.waiting = working_on.Waiting(self._heard)
        if getattr(going, "jobs", None) is not None:
            going.jobs.append(self)

        def work():
            brain.rounds.now = going
            try:
                on_text = self.stream.feed if self.stream else None
                try:
                    with working_on.heard_by(self.waiting):
                        reply = self.result["reply"] = brain.answer(text, decision, on_text=on_text, remember=remember)
                    if reply.hand_over and remember and not (going and going.dropped):
                        brain.plan_ahead(text, decision.service, wanted=True)  # not only once "one moment, sir" has been said
                except Exception as e:  # CodexError, or a bug: say so rather than going quiet
                    self.result["reply"] = e
            finally:
                if self.stream:
                    reply = self.result.get("reply")
                    if isinstance(reply, Exception) or reply.hand_over or reply.details.get("denied_first") is not None:
                        self.stream.abandon()  # don't read out half an answer that then failed, or one that was taken back
                    self.stream.close()

        self.worker = threading.Thread(target=copy_context().run, args=(work,), daemon=True)
        self.worker.start()

    def _heard(self, line: str):
        if line != self.at:
            self.at = line
            if self._tell and not (self.going and self.going.dropped):
                self._tell(line)

    def show(self, bus):
        """This is the answer the user waits for (not every one that is begun is): what is done for it goes on the screen."""
        self._tell = lambda line: bus.publish("doing", text=line)
        if self.at:
            self._tell(self.at)

    def ready(self, timeout):
        """Wait up to timeout seconds for something to say: the first sentence, or the whole answer."""
        if self.stream:
            return self.stream.started.wait(timeout)
        self.worker.join(timeout)
        return not self.worker.is_alive()


# "Certainly, sir." at the start of an answer, straight after a "Right away, sir."
_AGAIN = re.compile(r"^(?:(?:certainly|of course|right away|at once|very well|absolutely|will do|on it|understood|consider it done|sure|very good|as you wish|right you are|just as you say|as you prefer|so be it)(?:,? (?:\w+))?[.,!]\s+)(?=\S)", re.I)


# "Hm." is thinking aloud, not a request: no model is asked what it means.
_GRUNT = re.compile(r"(?:(?:h+m+|m+h*m+|u+h+m*|u+m+|e+r+m*|a+h+|huh)\W*)+", re.I)


def _once(spoken: str, filled: bool) -> str:
    """The answer without a second acknowledgement, if one has just been said."""
    rest = _AGAIN.sub("", spoken) if filled else spoken
    return rest[:1].upper() + rest[1:]


def _fill_silence(ready, route, speaker, user: str, after: float, filled: bool = False, begun=None, short: bool = False):
    """Say something while the model works, so Jarvis is never silent for long.

    ready(timeout) waits up to timeout seconds and returns True once there is something to
    say (the whole answer, or with streaming its first sentence). Returns whether anything was said.
    begun() says whether that first sentence is being written. The answer waits for whatever is said here to end, so
    nothing is said in front of one that is a moment away, and where most come soon it is kept short.
    short: so is what is said on starting a job, as its plan was begun a while ago."""
    if corrections.quiet("fillers"):  # they want none of these
        while not ready(STILL_WAITING):
            pass
        return filled
    if filled:  # "One moment" was already said while the route was being picked
        pass
    elif route.ack:
        if ready(ACK_AFTER):  # no "right away, sir" in front of an answer that is already here
            return False
        speaker.say(pick(acks(route.ack), short=short, user=user))
        filled = True
    elif not ready(after) and not (begun and begun() and ready(NEARLY)):
        speaker.say(pick(FILLERS, short=True, user=user))
        filled = True
    for _ in range(2):  # a couple of "still working" lines on very slow answers
        if ready(12):
            return filled
        if not slow_internet.told():
            speaker.say(pick(STILL_WORKING, user=user))
    while not ready(STILL_WAITING):  # until the answer comes, or the model's own time limit ends it
        speaker.say(pick(STILL_WORKING, user=user))
    return True


def run_text(brain: Brain, speaker, bus=NullBus()):
    if not visiting(brain):
        _back_again(brain, speaker, bus)
    print("Type a request (or 'quit').")
    while True:
        received = time.monotonic()
        try:
            text = input("You: ").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if not text or received < getattr(getattr(brain, "guest", None), "changed", 0):
            continue
        if visiting(brain):
            respond(brain, speaker, text, bus, source="typed", received=received)
            continue
        if getattr(brain, "guard", None) and brain.guard.guarding:
            continue  # only his window takes the PIN
        text = _in_english(brain, known_as.heard(text))
        if visiting(brain) or received < getattr(getattr(brain, "guest", None), "changed", 0):
            continue
        command = brain.command(text)
        if handle_command(command, text, brain, speaker, bus, source="typed"):
            if command == "quit":
                break
            continue
        _carefully(lambda: respond(brain, speaker, text, bus, source="typed", received=received), brain, speaker, bus)
        read_on(brain)
        if _shutdown.is_set():
            break


def _load_ears(brain: Brain, mode: str, notes=None):
    """Speech recognition, and a wake word model for each use of one: the voice loop, cutting in and stopping
    the screen. They take seconds to load, so _run loads the voice at the same time (see _meanwhile).

    Call this on the main thread. Speech recognition loaded on any other makes Windows end Python with a crash
    when Jarvis quits, once it has been used on the graphics card."""
    from .voice_in import Transcriber, WakeWord

    print("Loading speech recognition (the first run downloads the model)...")
    v = brain.cfg.voice
    others = _other_ears(brain)
    transcribe = Transcriber(v.get("whisper_model", "small.en"), v.get("whisper_device", "cpu"),
                             hotwords=_hotwords(lambda: known_as.name() + (f", {brain.cast.called_as('own')}" if brain.cast.own_picture else "") +
                                                (", Claude, ChatGPT" if brain.services.claude else ""), notes, brain.at_chess), arabic=others)
    uses = [mode == "wakeword", v.get("barge_in", True),
            mode == "wakeword" and getattr(brain.actions, "screen", None) is not None]
    if not any(uses):
        return transcribe, []
    try:
        first = WakeWord(float(v.get("wakeword_threshold", 0.5)), known_as.name(), brain.cfg.path(v.get("voices_dir", "./voices")))
    except Exception as e:
        if not known_as.renamed():
            raise
        print("I can't listen for that name. Say Jarvis for now.")
        brain.log.error("wake word", e)
        _unheard.append(known_as.name())
        known_as.use("Jarvis")
        first = WakeWord(float(v.get("wakeword_threshold", 0.5)))
    home = getattr(brain, "cast", None) and brain.cast.home
    too = WAKE_TOO.get(home) or (brain.cast.wake_too() if home == "own" else None)
    if too:
        try:
            first.listen_too(too, brain.cfg.path(v.get("voices_dir", "./voices")))
        except Exception as e:  # "Hey Jarvis" still wakes whoever is there
            print(f"I can't listen for that name all the time. Say Hey {known_as.name()} instead.")
            brain.log.error("wake word", e)
    return transcribe, [first, *(first.twin() for _ in range(sum(uses) - 1))]


# What is listened for beside "Hey Jarvis" when one of them is there from the start, with Ultron as he comes out when said fast.
WAKE_TOO = {"friday": ["hey friday"], "ultron": ["hey ultron", "hey ultra on", "hey altron", "hey ultran"], "edith": ["hey edith"]}


def _hear_name(v: dict, transcribe):
    """What the wake word hears someone begin to speak with, for "Jarvis" and "yo Jarvis" (None: "Hey Jarvis" alone).
    Not during a game that has the graphics card: the processor would be at it each time they speak to their friends."""
    if not v.get("wake_on_name", True):
        return None
    return lambda audio: "" if getattr(transcribe, "away", False) else transcribe.plain(audio)


def _hear_lesson(transcribe):
    """Speech recognition for a lesson: without the names to listen out for, which it would hear in a voice from across the room."""
    def hear(audio) -> str:
        try:
            return transcribe.plain(audio)
        except RuntimeError:  # the graphics card gave up: this way it goes on with the processor
            return transcribe(audio)
    return hear


def _listen_in(brain, speaker, bus):
    """Have a lesson shown for as long as he listens to it, and keep him silent meanwhile."""
    lessons = getattr(brain, "lessons", None)
    if lessons is None:
        return
    lessons.changed = lambda **what: bus.publish("lesson", **what)
    lessons.last_request = lambda: _last_request[0]
    voice = getattr(speaker, "inner", speaker)
    if hasattr(voice, "muted"):
        was = voice.muted
        voice.muted = lambda: was() or lessons.quiet()


def _interpret_for_two(brain, speaker, bus, announce, transcribe):
    """Give interpreting between two people (between.py) its ears and voices, and the speaking partner (partner.py), who uses the same.
    They may be for languages he isn't spoken to in."""
    practice = getattr(brain, "partner", None)
    between = getattr(brain, "between", None) or practice and practice.speaks
    if not between:
        return
    voice = getattr(speaker, "inner", speaker)
    if practice:
        practice.tell = lambda text: announce(text, why="the language the user wanted to practise")
        practice.phonemes = _phonemes(voice)
    if transcribe is not None and hasattr(voice, "arabic"):
        from .arabic_ears import ArabicEars
        from .between import Hearing

        between.hearing = Hearing(transcribe, getattr(transcribe, "arabic", None) or ArabicEars(_voices(brain) / "arabic", light=True, on=[]))
    between.voice_for = lambda tongue: _voice_in(brain, voice, tongue)
    between.changed = lambda **what: bus.publish("between", **what)
    between.tell = lambda text: announce(text, why="what the user wanted to have interpreted")
    between.log = lambda **what: brain.log.write("interpreting", **what)


def _come_into_calls(brain, speaker, bus, announce, ears):
    """Give him ears and a voice for the user's Discord calls (discord_call.py). ears: as _load_ears gives them."""
    call = getattr(brain, "discord_call", None)
    if call is None:
        return
    voice, transcribe = getattr(speaker, "inner", speaker), ears[0] if ears else None
    if transcribe is not None:
        call.hear = lambda audio: " ".join(said for _, _, said in transcribe.timed(audio))  # without the names in the user's notes, which it would hear in what others say
        call.away = lambda: getattr(transcribe, "away", False)
        wakes = ears[1]
        call.wake = lambda: wakes[0].twin() if wakes else None
    if hasattr(voice, "_made"):
        call.voice = voice
    call.muted = lambda: bus.muted["mic"] or bus.muted["voice"]
    call.tell = lambda text: announce(text, why="the user's Discord call", here=True)
    call.log = lambda **what: brain.log.write("discord", **what)


def _friend_heard(brain) -> bool:
    """A friend's voice is in the speakers (walkie.py): what hears this PC keeps nothing of it."""
    walkie = getattr(brain, "walkie", None)
    return bool(walkie and walkie.holds())


def _over_a_friend(brain):
    """A friend who is talking is cut off for what can't wait. He can't speak while their voice has the speakers, and that can be for two minutes."""
    if _friend_heard(brain):
        brain.walkie.called()


def _carry_voices(brain, speaker, bus, announce, ears):
    """Give the walkie-talkie (walkie.py) the speakers, somewhere to show that the microphone is open, and the moments when it may be. ears: as _load_ears gives them."""
    walkie = getattr(brain, "walkie", None)
    if walkie is None:
        return
    from .walkie import Speakers

    inner = getattr(speaker, "inner", speaker)
    strip, shown_on_it = getattr(brain.stage, "overlay", None), [False]

    def on(name: str, what: str = "on") -> bool:
        return bool(getattr(getattr(brain, name, None), what, False))

    def taken() -> str:
        """What the user is at, that a voice from outside or a microphone for somebody else would spoil."""
        lock, screen, take = getattr(brain.stage, "lock", None), getattr(brain.actions, "screen", None), getattr(getattr(brain, "recordings", None), "take", None)
        if visiting(brain):
            return "guest mode"
        return "I'm closing" if _shutdown.is_set() else "I'm guarding the computer" if _guarding(brain) else "the computer is locked" if lock and lock.up else \
            "you're sharing your screen" if _shared_screen(brain) else "I have the show up" if getattr(brain.stage, "presenting", False) or on("show_off", "covered") else \
            "I'm listening to a lesson" if on("lessons") else "I'm interpreting" if on("between") else "you're practising" if on("partner") or on("coach") else "you're talking through a mind map" if on("mind_maps") else "a quiz is on" if brain.quizzing() else \
            "you read to me" if on("voice_recording", "reading") else "you're typing by voice" if on("dictation") else "I'm using the screen" if screen and hasattr(screen, "running") and screen.running.is_set() else \
            "you're recording" if take else "I'm in your Discord call" if on("discord_call") or on("discord_call", "joining") else "you're elsewhere" if _elsewhere(brain) else "you're waking up" if on("wake_up") else ""

    def nobody_speaks() -> bool:
        """He listens for a follow-up, and the room is quiet."""
        mic = walkie.mic
        if mic is None:
            return True
        from .voice_in import NOISE_CAP, rms

        room = max(300.0, min(NOISE_CAP, mic.noise_floor) * 3)
        return not any(rms(f) > room for f in list(mic._recent)[-15:])

    def may_hear() -> str:
        if taken() or bus.muted["voice"] or brain.focus and brain.focus.phase == "work" or not hasattr(inner, "_play"):
            return "no"
        waiting = _busy.locked() or bus.state in ("booting", "transcribing", "routing", "thinking", "speaking") or getattr(bus, "voice", False) or bus.state == "listening" and not nobody_speaks() or \
            brain.actions.awaiting() and not brain.actions.pending.parked or _still_asking(brain) or _reserved(brain) or walkie.mic is not None and walkie.mic.aside
        return "wait" if waiting else ""

    def game() -> bool:
        return bool(brain.gaming and brain.gaming.playing)

    def strip_shows() -> bool:
        return bool(strip and strip.available and not strip.keep_off())

    def changed(**what):
        bus.publish("walkie", **what)
        if what["on"] and not game() and brain.own_sound and (not bus.watched() or what["mine"] and what["live"] and not strip_shows()):
            brain.own_sound.show()  # the sign has to be somewhere, and a window can be open behind another
        if strip and what["on"] and what["live"]:
            strip.say(what["text"], hint="Say “over”, or click the sign on my screen" if what["mine"] else "Say “Hey Jarvis” to stop it" if wake else "Click the sign on my screen to stop it")
            shown_on_it[0] = True
        elif strip and shown_on_it[0]:
            shown_on_it[0] = False
            strip.hide()
    names: queue.Queue = queue.Queue(maxsize=50)
    wake = ears[1][0].twin() if ears and ears[1] else None  # the voice loop takes its own out of that list

    def frame(f):  # on the audio thread
        with suppress(queue.Full):
            names.put_nowait(f)

    def listen_for_name(listen: bool):
        mic = walkie.mic
        if mic is not None and wake:
            if listen:
                while not names.empty():
                    names.get_nowait()
                wake.forget()
            mic.name_only = frame if listen else None

    def hear_names():
        while True:
            f = names.get()
            try:
                if not visiting(brain) and walkie.heard and not bus.muted["mic"] and wake.heard(f):
                    wake.forget()
                    walkie.called()
                    bus.call.set()  # as a click on him does: he listens now
            except Exception as e:  # the next frame is another chance, and without this thread nothing would stop a friend
                print(f"[walkie-talkie] {e.__class__.__name__}: {e}")
    if wake:
        threading.Thread(target=hear_names, name="walkie-talkie, his name", daemon=True).start()
    walkie.speakers = lambda: Speakers(getattr(inner, "_hear_too", None) or (lambda *a: None))
    walkie.why_not = lambda: taken() or ("your phone has the mouse and keyboard" if on("remote") else "") or (  # it could type "talk to Omar" here, with nobody at the microphone
        "my microphone is off" if bus.muted["mic"] else "")
    walkie.may_hear, walkie.changed, walkie.listen_for_name = may_hear, changed, listen_for_name
    walkie.talking = lambda: bool(getattr(bus, "voice", False))
    walkie.quiet = lambda: not (_busy.locked() or getattr(bus, "voice", False))
    walkie.can_show = lambda: not getattr(brain.stage, "presenting", False) and (strip_shows() or bus.watched() and not game())
    walkie.say = lambda text: announce(text, why="the walkie-talkie", here=True, aside=True, sound=False)
    walkie.log = lambda **what: brain.log.write("walkie", **what)
    walkie.used = lambda: _last_request.__setitem__(0, time.time())
    if ears and ears[0] is not None:
        walkie.write_down = lambda audio: " ".join(said for _, _, said in ears[0].timed(audio))


def _phonemes(voice):
    """How a word sounds, by what his own voice reads English with, or None where he has another voice."""
    reads = getattr(getattr(getattr(voice, "tts", None), "tokenizer", None), "phonemize", None)
    making = getattr(voice, "_making", None)
    if reads is None or making is None:
        return None

    def phonemes(text: str, language: str) -> str:
        with making:  # it reads one thing at a time
            return reads(text, language)
    return phonemes


def _catch_lines(brain, speaker, bus, announce, transcribe):
    """Give "what did he just say?" (missed.py) its ears, and have it seen that he hears this PC for as long as he does."""
    missed = getattr(brain, "missed", None)
    if missed is None:
        return
    from .hud.overlay import Overlay

    over_the_film = Overlay([sys.executable, "-m", "jarvis.hud.captions"]) if sys.platform in ("win32", "darwin") else None
    speaking = getattr(speaker, "speaking", None)

    def changed(on: bool):
        bus.publish("missed", on=on)
        if over_the_film and not on:
            over_the_film.close()

    def box(text: str, heard: str, seconds: float):
        lock, subtitles = getattr(brain.stage, "lock", None), getattr(brain, "subtitles", None)  # the box goes where the subtitles aren't
        if over_the_film and not (brain.gaming and brain.gaming.playing) and not (lock and lock.up):  # in a game his answers have a box of their own
            over_the_film._send({"text": text[:280], "heard": heard, "for": round(seconds, 1), "place": "top" if subtitles and subtitles.on and subtitles.place == "bottom" else "bottom"})
    if IS_MAC:
        from .mac import hearing

        missed.visible = lambda: (bus.watched("missed") and not getattr(bus, "showcase", None)
                                  and not getattr(getattr(getattr(brain, "stage", None), "lock", None), "up", False)
                                  and hearing.local_console())
    missed.hear = transcribe.timed if transcribe else None
    missed.talking = lambda: _in_private(brain) or bool(getattr(bus, "voice", False) or speaking is not None and speaking.is_set() or _friend_heard(brain))
    missed.muted = lambda: getattr(bus, "muted", {}).get("voice", False)
    missed.changed, missed.box = changed, box
    missed.tell = lambda text: announce(text, why="hearing this PC for missed lines", here=True)


def _subtitle(brain, speaker, bus, announce):
    """Let the subtitles (subtitles.py) know when he talks himself, and have it seen that he hears this PC for as long as they are on."""
    subtitles = getattr(brain, "subtitles", None)
    if subtitles is None:
        return
    speaking = getattr(speaker, "speaking", None)
    subtitles.talking = lambda: bool(getattr(bus, "voice", False) or speaking is not None and speaking.is_set() or _friend_heard(brain))
    subtitles.covered = lambda: bool((lock := getattr(brain.stage, "lock", None)) and lock.up)
    subtitles.changed = lambda **what: bus.publish("subtitles", **what)
    subtitles.tell = lambda text: announce(text, why="the subtitles", here=True)


def _hear_the_room(brain, speaker, bus, announce):
    """Have the doorbell and the user's name told (room_ears.py), and have it seen that he listens to the room for as long as he does."""
    ears = getattr(brain, "room_ears", None)
    if ears is None:
        return
    speaking, sound, whose = getattr(speaker, "speaking", None), getattr(brain.actions, "sound", None), getattr(brain, "my_voice", None)
    walkie = getattr(brain, "walkie", None)  # nor is a friend's voice, from the speakers, somebody in the room
    ears.talking = lambda: bool(getattr(bus, "voice", False) or speaking is not None and speaking.is_set() or _friend_heard(brain))
    ears.on_speaker = lambda: bool(sound and sound.on_speaker())
    ears.where_unknown = lambda: not (sound and (sound.on_headphones() or sound.on_speaker()))
    ears.muted = lambda: bool(getattr(bus, "muted", {}).get("mic", False))
    ears.not_now = lambda: bool(visiting(brain) or _guarding(brain))
    ears.mine = lambda audio: whose.listen(audio).mine if whose else None
    ears.changed = lambda **what: bus.publish("room", **what)
    ears.log = lambda **what: brain.log.write("room_ears", **what)

    def tell(text: str):
        share = _shared_screen(brain)
        _over_a_friend(brain)
        with share.free_to_say() if share else nullcontext():  # at once: a doorbell is no use once they have stopped sharing, and nobody's secret
            announce(text, why="what he heard in the room", here=True, aside=True)
    ears.tell = tell


def _be_shown(brain, bus, announce):
    """Have it seen, all the while, that he is watching what the user does (shown.py)."""
    shown_ = getattr(brain, "shown", None)
    if shown_ is None:
        return

    def changed(on: bool, name: str, steps: int, listing=False):
        bus.publish("watching", on=on, name=name, steps=steps, listing=listing)
        strip = getattr(brain.stage, "overlay", None)
        if strip and on:
            finish = "do the rest" if listing else "done"
            strip.say("I'm watching what you do" + (f": {steps} step{'s' * (steps != 1)} so far" if steps else ""), hint=f"Say “Hey Jarvis, {finish}” when you've finished")
        elif strip:
            strip.hide()

    def say(text: str, card=None):
        if card and brain.stage:
            brain.stage.put_up(**card)
        announce(text, why="he stopped watching the user show him something", here=True)
    shown_.changed, shown_.announce = changed, say
    shown_.log = lambda **what: brain.log.write("shown", **what)


def _other_ears(brain: Brain):
    """What hears the languages besides English, or None if there are none. What isn't on this computer yet is downloaded while he runs."""
    if not brain.tongues.on:
        return None
    from .arabic_ears import ArabicEars
    from .voice_in import TELLS_LANGUAGES

    ears = ArabicEars(_voices(brain) / "arabic", on=brain.tongues.on)

    def tells():
        from faster_whisper.utils import download_model

        download_model(TELLS_LANGUAGES)
    _get_ready(brain, "to hear other languages", ears.get_ready, tells)
    return ears


def _voices(brain: Brain):
    return brain.cfg.path(brain.cfg.voice.get("voices_dir", "./voices"))


def _get_ready(brain: Brain, what: str, *gets):
    def run():
        for get in gets:
            try:
                get()
            except Exception as e:  # no internet: he tries again the next time he starts
                print(f"[languages] not ready {what} ({e.__class__.__name__}: {e}).")
                brain.log.error("languages", e)
    threading.Thread(target=run, name=what, daemon=True).start()


def _voice_in(brain: Brain, speaker, tongue):
    """His voice for one language, which may still have to be downloaded."""
    if tongue.code != "ar":
        from .tongue_voice import TongueVoice

        woman = bool((brain.cfg.raw.get("friday") or {}).get("enabled", True))
        return TongueVoice(tongue, speaker, _voices(brain) / "languages", woman, float(brain.cfg.voice.get("speech_speed", 1.15)))
    if speaker.arabic is not None:
        return speaker.arabic
    from .arabic_voice import ArabicVoice

    options = brain.cfg.raw.get("arabic") or {}
    voice = ArabicVoice(_voices(brain) / "arabic", str(options.get("voice", "lv_male")), float(options.get("speed", 1.0)))
    voice.in_words = tongue.in_words
    return voice


def _other_voices(brain: Brain, speaker):
    """Give him a voice for each language, where he has a voice at all. Until one is downloaded he answers in English."""
    if not hasattr(speaker, "arabic"):
        return
    gets = []
    for tongue in brain.tongues.on:
        if tongue.code != "ar" or (brain.cfg.raw.get("arabic") or {}).get("speak", True):
            tongue.voice = _voice_in(brain, speaker, tongue)
            if tongue.code == "ar":
                speaker.arabic = tongue.voice
        if tongue.voice:
            gets.append(tongue.voice.get_ready)
    if gets:
        _get_ready(brain, "to speak other languages", *gets)


def _meanwhile(work):
    """Start `work` on another thread. Returns a function that waits for it and gives its result, or its error."""
    from concurrent.futures import Future

    done: Future = Future()

    def run():
        try:
            done.set_result(work())
        except BaseException as e:
            done.set_exception(e)
    threading.Thread(target=run, daemon=True).start()
    return done.result


def _put_right(text: str, audio, brain: Brain, transcribe, notes=None, by_name: bool = False, dictating: bool = False) -> str:
    """What was heard, with the names as they are spelt and "HL" for "each L"."""
    if brain.tongues.foreign(text):
        return text  # names are put right as it is put into English
    people = notes.names() if notes else ()
    fixed = text if dictating else fix_own_name(text, people, by_name)
    if not dictating and doubtful(fixed, people):
        try:
            fixed = settle(fixed, transcribe.plain(audio), people)
        except Exception as e:
            brain.log.error("transcribe", e)
    own, fixed = after_name(fixed)
    fixed = brain.heard_names.fix(fixed) if brain.heard_names else fixed
    if getattr(brain, "what_heard", None) and not dictating:
        fixed = brain.what_heard.fix(fixed)
    fixed = fix_levels(fixed, people, dictating)
    return own + (notes.fix(fixed, float(brain.cfg.raw.get("name_correction", 0.8) or 0)) if notes else fixed)


def _watch_mic(mic, brain: Brain, bus, announce):
    """Have him say so when the microphone gives nothing at all (mic_watch.py)."""
    from .mic_watch import MicWatch

    def may() -> bool:
        return not (_shutdown.is_set() or not brain.actions or _bad_moment(brain, bus) or (brain.gaming and brain.gaming.playing) or (IS_MAC and not mic.heard_anything))  # _mic_allowed has said that
    watch = MicWatch(mic, lambda text: announce(text, why="the microphone gives only silence", here=True), may, lambda: bus.muted["mic"], brain.log,
                     brain.cfg.raw.get("user_name", "sir"), brain.cfg.path(brain.cfg.codex.get("workspace", "./workspace")) / ".jarvis_microphone.json")
    threading.Thread(target=watch.run, args=(_shutdown,), name="microphone", daemon=True).start()


def _hold_to_type(mic, brain: Brain, speaker, bus, transcribe, notes):
    """Hold the right Ctrl, talk, let go (hold_key.py)."""
    from .hold_key import HoldKey, HoldToType, off, the_key

    name, typing = (brain.cfg.raw.get("dictation") or {}).get("hold_key", "auto"), brain.dictation
    if not hasattr(mic, "recent"):
        return
    was: dict = {}

    def may() -> str:
        """Why not, if not."""
        lessons, screen = getattr(brain, "lessons", None), getattr(brain.actions, "screen", None)
        if _in_private(brain):
            return "off the record"
        if getattr(mic, "aside", None):
            return "using the microphone"
        if visiting(brain):
            return "guest mode"
        if _only_the_owner(brain):
            return "guarding the computer"
        return "muted" if bus.muted["mic"] else "a game" if brain.gaming and brain.gaming.playing else "a lesson" if lessons and lessons.on else "interpreting" if _interpreting(brain) else \
            "typing already" if typing and typing.on else "locked" if getattr(bus, "lock", None) and bus.lock.up else "using the screen" if screen and hasattr(screen, "running") and screen.running.is_set() else ""

    def show(on: bool):
        if on:
            was.update(getattr(bus, "mic", None) or {"mode": "off"})
            bus.publish("mic", mode="open", why="quick" if reason[0] else "typing")
        else:
            bus.publish("mic", **{"mode": "off", **was})
            was.clear()

    def hear(audio) -> str:
        if _in_private(brain):
            return ""
        text = transcribe(audio, typing.context())
        return _put_right(text, audio, brain, transcribe, notes, dictating=True) if text else ""

    def hush():
        if getattr(speaker, "speaking", None) is not None and speaker.speaking.is_set():
            if brain.aloud and brain.aloud.on:
                brain.aloud.pause()
            _hush(speaker)

    def say(text: str):
        with _floor(brain), _busy:
            speaker.say(in_character(in_mac_words(text)))
    reason = [False]
    hud = getattr(getattr(brain, "settings", None), "hud", None)
    if hud and hud.quick.available:
        def make_hold(put, nothing):
            def listen(on):
                reason[0] = on
                show(on)
            hold = HoldToType(mic, lambda audio: transcribe(audio, ""), put, may, listen, hush=hush, nothing=nothing,
                              level=lambda value: bus.publish("quick_level", value=value))
            hold.allowed = lambda: not visiting(brain)
            hold.curtain = lambda: bus.show_number
            return hold
        hud.quick.make_hold = make_hold
    if off(name) or not typing:
        return
    try:
        key = the_key(name)
    except KeyError:
        print(f"(there is no key called {name!r} I can use to dictate: see dictation in config.yaml)")
        return
    except Exception as e:
        print(f"(can't watch for the key to dictate with: {e.__class__.__name__}: {e})")
        return
    if hasattr(typing.window, "but"):
        typing.window.but = key.own
    hold = HoldToType(mic, hear, typing.once, may, show, say, hush, brain.log)
    if guest := getattr(brain, "guest", None):
        guest.typing = hold
        hold.allowed = lambda: not visiting(brain)
        hold.curtain = lambda: guest.changed

    def cancel():
        hold.cancel()
        typing.moved()
    threading.Thread(target=HoldKey(key, hold.start, hold.finish, cancel).run, args=(_shutdown,), name="hold to type", daemon=True).start()


def _added(audio, over_him: bool, brain: Brain, speaker, transcribe, notes, whose, fix_names: bool) -> str:
    """What was said while he was thinking, if it is for him and asks for anything: else "" (going_on.py).
    over_him: it began while he said "one moment, sir"."""
    from .voice_in import is_echo

    said = list(getattr(speaker, "recent", ()))
    text = safe_request(brain, transcribe(audio))
    if not text or _GRUNT.fullmatch(text.strip()) or brain.tongues.foreign(text) or is_echo(text, said):
        return ""
    if over_him:
        if is_echo(text, said[-1:], 0.65):  # "I'm on it" comes back from a speaker as "on its earth"
            return ""
        text = _without_his_end(text, said)
    text = _put_right(text, audio, brain, transcribe, notes) if fix_names else text
    if adds_nothing(text) or brain.command(text) == "end" or to_someone_else(text, notes.names() if notes else ()):
        return ""
    if whose and brain.command(text) != "stop" and whose.someone_else(whose.listen(audio)):
        return ""
    return text


def _without_his_end(text: str, said) -> str:
    """What the user said, without the last word or two of his own that were recorded with it as they began before he had finished."""
    his = normalize(said[-1]).split() if len(said) else []
    words = text.split()
    for n in range(min(3, len(his), len(words) - 1), 0, -1):
        if normalize(" ".join(words[:n])).split() == his[-n:]:
            rest = " ".join(words[n:])
            return rest[:1].upper() + rest[1:]
    return text


def _from_earlier(audio, before):
    """What was recorded, with the audio from before he was cut in on."""
    import numpy as np

    return np.concatenate([*([np.concatenate(before).astype(np.float32).reshape(-1) / 32768.0] if len(before) else []), audio])


def _heard_again(text: str, audio, brain: Brain, transcribe, before=()) -> str | None:
    """An answer to "Shall I send it?" that makes no sense ("Zendit", "Al-Yazza"), listened to again without the names to
    look out for, which are what it was most often taken for. None if it is still unclear, and has to be asked again.
    before: the audio just before he was cut in on, which may have the start of the answer."""
    from .actions.yes_no import confirm_reply, firmly, half_heard, last_of

    if not text or brain.tongues.foreign(text) or brain.command(text) or not brain.unclear(text):
        return text
    unclear, waiting = half_heard(text), getattr(brain.actions, "pending", None)
    asked = str(getattr(waiting, "question", ""))
    try:
        for sound in (audio, *([_from_earlier(audio, before)] if len(before) else [])):
            again = last_of(transcribe.plain(sound))
            answer = confirm_reply(again, sending=True, asked=asked)
            if answer == "yes" and firmly(again) or answer == "no" and sound is audio:
                return again
            unclear = unclear or answer in ("yes", "no") or half_heard(again)
    except Exception as e:
        brain.log.error("transcribe", e)
    return None if unclear else text


def _surely_said(text: str, audio, brain: Brain, transcribe, echo: bool, before=()) -> bool:
    """Whether a yes said over Jarvis's own voice is one. It can be his question coming back ("Send it."), or the end of a
    "Don't send it" that began too quietly to cut in on him.
    echo: it sounds like what he was saying. before: the audio just before he was cut in on."""
    from .actions.yes_no import ends_with, firmly

    sure = firmly(text)
    if sure != echo:  # "Yes, send it", and nothing like his own words; or his own words and no yes
        return sure
    try:
        return firmly(transcribe.plain(audio)) if echo else ends_with(transcribe.plain(_from_earlier(audio, before)), text)
    except Exception as e:
        brain.log.error("transcribe", e)
        return False


def _voice_messages(brain, speaker, bus, transcribe):
    """Give voice notes the same ears. A private answer goes to the card and voice only, never the HUD's replay log."""
    chats = getattr(getattr(brain.actions, "messages", None), "chats", None)
    if not chats:
        return

    def here():
        lock = getattr(brain.stage, "lock", None)
        return not (brain.away_speaker or brain.on_schedule or (lock and lock.up) or _shutdown.is_set())

    def deliver(finish):
        _after_show(brain)
        with _floor(brain), _busy:
            if not here() or (brain.actions.awaiting() and not brain.actions.pending.parked) or (brain.lessons and brain.lessons.on) or _interpreting(brain):
                return
            text = finish()
            if not text:
                return
            if hidden(text) == text:
                bus.publish("reply", text=text, model="instant", route="instant", seconds=0)
                speaker.say(text)
            else:
                speaker.say([PrivateLine(s) for s in split_sentences(shown(text))])  # no second caption on the lock screen
        if not getattr(speaker, "last_interrupted", False):
            _offered.set()
    chats.voices.ears, chats.voices.deliver, chats.voices.here = transcribe, deliver, here
    chats.voices.clear_echo = getattr(speaker, "forget_private", None)
    return chats.voices


def run_voice(brain: Brain, speaker, mode: str, bus=NullBus(), notes=None, ears=None, announce=None):
    """ears: what _load_ears gave, when that was done earlier. announce: says something by himself (see announcer)."""
    from .echo import make_canceller
    from .shush import only_a_shush
    from .voice_in import LONGEST, BargeIn, Microphone, carried_on, is_echo, record_utterance
    from .voice_recording import WAITS
    from .walk_voice import Ear

    v = brain.cfg.voice
    walk = getattr(brain, "walk", None)
    kitchen = Ear(brain) if walk else None
    user = brain.cfg.raw.get("user_name", "sir")
    log = brain.log
    bus.publish("state", state="booting", text="Loading speech recognition")
    transcribe, wakes = ears or _load_ears(brain, mode, notes)
    voices = _voice_messages(brain, speaker, bus, transcribe)
    if brain.gaming and str((brain.cfg.raw.get("game_mode") or {}).get("speech", "cpu")).lower() == "cpu":
        brain.gaming.watch(lambda game: transcribe.off_gpu(bool(game)))
    fix_names = float(brain.cfg.raw.get("name_correction", 0.8) or 0)
    wake = wakes.pop() if mode == "wakeword" else None
    if wake:
        wake.hear, wake.also = _hear_name({**v, "wake_on_name": True}, transcribe), brain.cast.called
        wake.last = bool(v.get("wake_on_name_last", True))
    lessons = getattr(brain, "lessons", None)  # listening to a whole lesson (lessons.py): then only "Hey Jarvis" calls him
    if (lessons or voices) and wake and wake.hear:
        name = wake.hear
        wake.hear = lambda audio: "" if (lessons and lessons.on) or (voices and voices.busy) else name(audio)
    if wake:
        wake.by_name, brain.settings.wake = wake.hear, wake  # it can be switched on and off on his screen
        wake.hear = wake.by_name if v.get("wake_on_name", True) else None

    def mic_changed(there: bool):
        if getattr(brain, "recovery", None):
            brain.recovery.mic_lost = not there
        log.write("microphone", there=there)
        if bus.state == "standby":
            standing_by()
        said = f"I can hear you {'now' if deaf[0] else 'again'}, {user}." if there else f"I've lost the microphone, {user}. I'll carry on as soon as it's back."
        said = in_character(said)
        print(f"Jarvis: {said}")
        with _floor(brain):
            speaker.say(said)
        deaf[0] = False

    def standing_by():
        """What his screen says while he waits to be called."""
        if getattr(mic, "there", True):
            bus.publish("mic", mode="wake", named=bool(getattr(wake, "hear", None) or getattr(wake, "second", None) and brain.cast.who == brain.cast.home))  # by any of their names
        else:
            bus.publish("mic", mode="off", why="no microphone")
    canceller = make_canceller(v, IS_MAC) if getattr(speaker, "interruptible", False) and hasattr(speaker, "hear_too") else None
    if canceller:
        speaker.hear_too(canceller.played)
    call, walkie = getattr(brain, "discord_call", None), getattr(brain, "walkie", None)
    mic = Microphone(on_level=_level_reporter(bus), muted=lambda: bus.muted["mic"] or bool(call and call.holds() and not mic.aside) or bool(walkie and walkie.holds()), on_change=mic_changed,  # what is said in a Discord call isn't said to him here
                     clean=canceller.clean if canceller else None, wait=True)
    # Nobody is cut off for his going over to another microphone by himself.
    sound_devices.busy = lambda: bool(_busy.locked() or getattr(bus, "state", "") in ("listening", "transcribing", "routing", "thinking", "speaking") or getattr(mic, "aside", None)
                                      or lessons and lessons.on or walkie and walkie.on or brain.dictation and brain.dictation.on)
    sound_devices.mic = mic
    if record := getattr(brain, "record", None):
        def clear_audio():
            if hasattr(mic, "forget_recent"):
                mic.forget_recent()
            if canceller and hasattr(canceller, "forget"):
                canceller.forget()
            if getattr(speaker, "recent", None):
                speaker.recent.clear()
        record.clear_audio = clear_audio
    if walkie:
        walkie.mic = mic
    if tracks := getattr(brain, "hum_tracks", None):
        tracks.mic = mic
        tracks.off = lambda: bus.muted["mic"] or not getattr(mic, "there", True) or bool(call and call.holds()) or bool(walkie and walkie.on) or _shutdown.is_set()
    if sender := getattr(brain, "voice_sender", None):
        from .voice_note import MicrophoneNote

        sender.mic = MicrophoneNote(brain, mic, speaker, bus, transcribe, _shutdown)
    recording = getattr(brain, "voice_recording", None)  # a voice being read to him, to speak in (voice_recording.py)
    if recording:
        recording.hears = lambda: not (bus.muted["mic"] or not getattr(mic, "there", True) or call and call.holds() or walkie and walkie.on or getattr(mic, "aside", False))
    deaf = [not getattr(mic, "there", True)]  # this computer has no microphone, so until it has one they type
    if deaf[0]:
        log.write("microphone", there=False)
        if getattr(brain, "recovery", None):
            brain.recovery.mic_lost = True
    if hasattr(speaker, "use_mic"):
        speaker.use_mic(mic.look_again)
    if lessons:
        lessons.muted_mic = lambda: bus.muted["mic"]
        lessons.private = lambda: _in_private(brain)
        lessons.listen_to(mic, _hear_lesson(transcribe))
        lessons.timed = getattr(transcribe, "timed", None)
        lessons.recent = lambda: getattr(speaker, "recent", ())
    if getattr(brain, "room_ears", None):  # and to the room, for the doorbell and the user's name
        brain.room_ears.listen_to(mic)
    if getattr(brain, "coach", None):  # and to a talk that is practised, through the same ears
        brain.coach.tell = lambda text: announce(text, why="the talk they practise seems to be over", here=True) if announce else None
    if getattr(brain, "mind_maps", None):  # and to what goes on a mind map
        brain.mind_maps.tell = lambda text: announce(text, why="the mind map they were talking through", here=True) if announce else None
    if getattr(brain, "recordings", None):
        brain.recordings.listen_to(mic, lambda: bool(getattr(bus, "voice", False) or getattr(speaker, "speaking", None) and speaker.speaking.is_set()))
    if IS_MAC:
        threading.Thread(target=_mic_allowed, args=(mic, brain, speaker), daemon=True).start()
    if announce and v.get("mic_check", True):
        _watch_mic(mic, brain, bus, announce)
    sound = getattr(brain.actions, "sound", None)  # the speaker or the headset (actions/sound.py)
    barge = None

    def around():  # how much of him comes back is learnt for each microphone and each speaker
        output, noisy = sound.around()
        return (sound_devices.using["voice"] or output, getattr(mic, "on", "")), noisy
    if v.get("barge_in", True) and getattr(speaker, "interruptible", False):
        bmode = str(v.get("barge_in_mode", "voice"))
        barge = BargeIn(mic, speaker, bmode, float(v.get("barge_in_sensitivity", 3.0)),
                        wake=wakes.pop(),  # its own, as the voice loop may be using the other
                        on_interrupt=lambda: (bus.publish("state", state="listening"),
                                              bus.publish("mic", mode="open", why="interrupted")),
                        loud=around if sound else None, cancelled=bool(canceller))
        print(f"Barge-in on ({bmode}): talk over Jarvis to cut in.")
        speaker.barge_armed = True  # the HUD shows "talk to interrupt" while Jarvis speaks
    if guest := getattr(brain, "guest", None):
        def forget_guest_audio():
            bus.call.clear()
            _offered.clear()
            if barge and barge.triggered.is_set():
                barge.take()
            if hasattr(mic, "forget_recent"):
                mic.forget_recent()
        guest.clear_audio = forget_guest_audio
    if wake and getattr(brain.actions, "screen", None) is not None:
        _stop_screen_on_wake(mic, brain, wakes.pop())
    # Conversation mode: after a reply Jarvis keeps listening for a follow-up, no wake word
    # needed, and only goes back to standby after this many seconds of silence.
    follow_secs = lambda: float(v.get("conversation_seconds", 20) or 0)  # noqa: E731  it can be changed on his screen at any time
    in_conversation = False
    just_answered = False  # the last thing Jarvis said was an answer
    unsaid, false_alarms = "", 0  # the rest of an answer that was cut off
    ask_again = False      # called by name, but the request couldn't be made out
    typing = brain.dictation  # voice typing (dictation.py), None when switched off
    if typing:
        typing.can_hear = True
    if typing or getattr(getattr(getattr(brain, "settings", None), "hud", None), "quick", None):
        _hold_to_type(mic, brain, speaker, bus, transcribe, notes)
    whose = getattr(brain, "my_voice", None)  # tells the user's voice from others' (my_voice.py), None when switched off
    if whose:
        whose.start()
    doubted = False        # he has just said "that didn't sound like you", and listens for "it's me"
    strays = 0             # how many things in a row were said to someone else
    kept = False           # voice typing: what was said while the last piece was typed is still in the queue

    def pick_up_again() -> bool:
        """Carry on with the answer that was cut off by a cough, an echo or someone else."""
        nonlocal false_alarms, just_answered
        if not unsaid or false_alarms >= 2:
            return False
        false_alarms += 1
        finish(brain, speaker, bus, unsaid)
        just_answered = True
        if not (barge and barge.triggered.is_set()):
            bus.publish("state", state="idle")
        return True

    def say_typing(text: str):
        text = in_character(text)
        bus.publish("state", state="speaking", text=text)
        speaker.say(text)

    def say_line(said: str):
        """What comes next while a voice is read to him."""
        if said:
            said = in_character(said)
            with _busy, _floor(brain):
                bus.publish("reply", text=said, model="instant", route="instant", seconds=0)
                speaker.say(said)
        _last_request[0] = time.time()
        bus.publish("state", state="idle")

    def stop_listening(source="click"):
        """He was clicked while he listened (EventBus.stop_listening): back to standby, as if nothing was said."""
        nonlocal in_conversation
        bus.enough.clear()
        _offered.clear()
        in_conversation = False
        if recording:
            recording.stop()
        print("(stopped listening)")
        log.write("command", command="stop", local="stopped listening", source=source)
        bus.publish("mic", mode="off", why="stopped")
        if typing and typing.on:
            say_typing(typing.stop())
        if walk and walk.on:  # its microphone stays open otherwise. "Where were we?" goes on
            walk.interrupt()
    going_on = GoingOn(mic, speaker, lambda audio, over_him: _added(audio, over_him, brain, speaker, transcribe, notes, whose, fix_names > 0), barge,
                       noisy=lambda: bool(sound and sound.noisy() or any(it and it.loud() for it in (brain.pictures, getattr(brain, "replays", None)))),
                       theirs=lambda audio: not whose or whose.may_be_theirs(audio)) if hasattr(mic, "add_tap") else None

    def goes_on():
        """A Round, to hear what the user adds while he thinks (going_on.py), or None when that would hear something else."""
        if visiting(brain) or not going_on or not v.get("listen_while_thinking", True) or bus.muted["mic"] or (typing and typing.on) or (lessons and lessons.on) or \
                brain.quizzing() or brain.debating() or brain.at_chess() or (walk and walk.on):
            return None
        bus.publish("mic", mode="after", why="heard you")
        return going_on.begin()
    live_show = getattr(brain, "live_show", None)
    if live_show and hasattr(mic, "live_show"):
        mic.live_show = live_show.active
    between = getattr(brain, "between", None)  # interpreting between two people (between.py)

    def interpret():
        """Listen to both and speak for each, until it is over."""
        from .between_room import Room
        from .turn_end import TurnEnd

        own = TurnEnd(on=getattr(ends, "_on", lambda: True))  # by the sound alone, whichever language it is
        own.model = getattr(ends, "model", None)

        def say(text: str):
            if not text or _shutdown.is_set():
                return
            text = in_character(text)
            with _busy, _floor(brain):
                bus.publish("reply", text=shown(text), model="instant", route="instant", seconds=0)
                speaker.say(shown(text))
            bus.publish("state", state="idle")
        if sound:
            sound.quieten()  # music would be taken for one of them
        room = Room(between, mic, speaker, bus, barge, ends=own, silence=float(v.get("silence_seconds", 1.2)),
                    longest=float(v.get("max_record_seconds", 20)) * 1.5, turn=lambda: _speaks(brain), say=say, trim=_without_his_end,
                    leave=lambda: _shutdown.is_set() or _dismissed.is_set() or _elsewhere(brain))
        try:
            room.run()
        finally:
            bus.publish("mic", mode="off", why="stopped interpreting")
            say(between.stop("error"))  # nothing, when it was over anyway
            _last_request[0] = time.time()
    ends = brain.turn_end
    ends.hear = transcribe
    ends.start()
    left_over: list = []   # said while a message was about to go, and about something else, or while he answered
    if brain.actions:
        brain.actions.last_moment.listen, left_over = listen_for_undo(mic, transcribe, bus, barge, speaker, sound.noisy if sound else lambda: False, brain.tongues.quickly)
        if going_on:
            brain.actions.last_moment.listen = going_on.aside(brain.actions.last_moment.listen)
    speaker.scene = getattr(bus, "entrance", False)  # his window makes a noise as he arrives: until he has said this, only "Hey Jarvis" cuts in
    try:
        ready = f"I can't find a microphone, {user}, so type to me for now. I'll listen once one is plugged in." if deaf[0] else f"All systems ready, {user}."
        if _unheard and not deaf[0]:
            ready += f" I couldn't get what I need to hear the name {_unheard[0]}, so say Hey Jarvis for now."
        if not visiting(brain):
            speaker.say(in_character(f"{brain.cast.called_as(brain.cast.who)} online. {ready}"))
    finally:
        speaker.scene = False
    if not visiting(brain):
        _back_again(brain, speaker, bus)
    try:
        while not _shutdown.is_set():
            if _end_conversation.is_set() or _dismissed.is_set():  # "that's all" typed on the HUD, or a wave
                _end_conversation.clear()
                _dismissed.clear()
                in_conversation = False
            listening_since = time.monotonic()
            visit = visiting(brain)
            if visit:
                _offered.clear()
                left_over.clear()
                unsaid = ""
                in_conversation = ask_again = just_answered = False
            if not visit and live_show and live_show.on:
                # No ordinary wake word, confirmation, log or follow-up while the room has the floor.
                in_conversation = ask_again = just_answered = False
                unsaid = ""
                _offered.clear()
                bus.call.clear()
                left_over.clear()
                live_show.listen(mic, transcribe, bus, _shutdown)
                if hasattr(mic, "flush"):
                    mic.flush()
                continue
            in_lesson = bool(lessons and lessons.on)
            # A wake phrase can straddle the end of a call, even before recording starts.
            call_at_wake = getattr(lessons, "in_call", False)
            epoch = getattr(lessons, "call_epoch", 0)

            def call_audio():
                return call_at_wake or getattr(lessons, "in_call", False) or epoch != getattr(lessons, "call_epoch", 0)

            if recording and recording.reading:
                if not recording.hears() or in_lesson:
                    recording.stop()
                elif _busy.locked():  # he is still saying what to do
                    time.sleep(0.05)
                    continue
            to_read = bool(recording and recording.reading) and not _in_private(brain)
            walk_turn = walk.turn if walk else None
            walking = bool(not visit and walk and walk.on)
            if walking:
                in_conversation = ask_again = False
                _offered.clear()
                if in_lesson or bus.muted["mic"] or bus.muted["voice"] or walk.blocked() or brain.guard and brain.guard.guarding:
                    walk.interrupt()
                    continue
            elif kitchen:
                kitchen.first = None
            if in_lesson:  # nothing the teacher says is a follow-up or an answer
                in_conversation = ask_again = False
                _offered.clear()
            if bus.muted["mic"]:  # no follow-up can be heard: back to standby until it's unmuted
                in_conversation = ask_again = False
                if typing and typing.on:
                    say_typing(typing.stop())
            if not visit and between and between.here():  # two people talk through him until one of them ends it
                in_conversation, unsaid = False, ""
                left_over.clear()
                interpret()
                continue
            clicked = bus.call.is_set() and not bus.muted["mic"]
            if clicked:
                if not visiting(brain):
                    _called_back(brain)
                if call:
                    call.private()
            bus.call.clear()
            # Music would be taken for a reply.
            offered = _offered.is_set() and bool(wake) and not clicked and not in_conversation and not bus.muted["mic"] and not (sound and sound.noisy())
            if getattr(brain, "show_off", None) and brain.show_off.covered:
                offered = in_conversation = False
            if _elsewhere(brain):  # he has gone to another screen: only being called has him back
                offered = in_conversation = ask_again = False
            _offered.clear()
            prefix = None
            over_him = False  # they began while he was still finishing, so a word of his may be in it
            cut_in = called = by_name = ended = False  # by_name: the recording begins with "Hey Jarvis"
            named = False  # it was "Jarvis" or "yo Jarvis" that woke him, which could be talk about him
            was_answer, just_answered = just_answered, False
            was_doubted, doubted = doubted, False
            start_timeout = 6.0
            narrator = getattr(brain, "narrator", None)
            if narrator and _reads_out(brain) and not clicked and not (barge and barge.triggered.is_set()) and \
                    not (was_answer and in_conversation and asking(brain)):  # he asked something: hear the answer first
                narrator.run(cut=_any_set(barge.triggered if barge else None, _shutdown).is_set)
                was_answer = False  # what he was cut off in was the reading, which goes on by itself
                if _shutdown.is_set():
                    break
            if barge and barge.triggered.is_set():
                by_name = getattr(barge, "called", False)
                prefix = [*(f for said in left_over for f in _frames(said)), *barge.take()]  # the user cut in: carry straight on recording them
                left_over.clear()
                cut_in = True
                _wait_quiet(speaker)  # or he would carry on talking as soon as he is unmuted
                if getattr(brain, "show_off", None) and brain.show_off.covered:
                    brain.show_off.stop()
                    speaker.resume()
                    barge.shushed = in_conversation = False
                    unsaid = ""
                    bus.publish("state", state="idle")
                    continue  # a visitor talking over the show is not a request, or a reason to resume an earlier answer
                if getattr(barge, "shushed", False):  # "shhh" (shush.py): that was all of it
                    barge.shushed = False
                    unsaid = left_unsaid(brain, speaker) if was_answer else ""  # "carry on" still finishes it
                    speaker.resume()
                    if not walking and not (typing and typing.on) and not _only_the_owner(brain):
                        handle_command("stop", "shhh", brain, speaker, bus)
                    bus.publish("state", state="idle")
                    continue
                unsaid = left_unsaid(brain, speaker) if was_answer else ""
                speaker.resume()
            elif left_over:
                prefix, over_him = [f for said in left_over for f in _frames(said)], True  # and his own voice may be in it
                left_over.clear()
            elif typing and typing.on:
                start_timeout = 1.0  # then round again, so it can stop by itself
            elif walking:
                start_timeout = 600.0  # the watchdog ends it, even if the room is noisy
            elif to_read:
                _wait_quiet(speaker, 20)
                start_timeout, ask_again = WAITS, False
            elif ask_again:
                ask_again = False
            elif in_conversation:
                start_timeout = max(follow_secs(), 45.0) if brain.quizzing() or brain.noting() or brain.at_chess() else follow_secs()
            elif offered and not _busy.locked():
                start_timeout = 7.0
            elif clicked and not _busy.locked():
                called = True
            elif wake:
                print('Listening for "Jarvis"...' if getattr(wake, "hear", None) else 'Listening for "Hey Jarvis"...')
                if sound:
                    sound.restore()
                bus.publish("state", state="standby")
                standing_by()
                if not wake.wait(mic, stop=_any_set(barge.triggered if barge else None, _shutdown, typing, bus.call, _offered, between, walk.listening if walk else None, recording.listen if recording else None,
                                                 live_show.active if live_show else None)):
                    continue  # clicked, or cut in over a typed request's answer: handled at the top
                brain.woken_at = time.time()
                if not visiting(brain):
                    _called_back(brain)
                _dismissed.clear()  # that was before he was called again
                if _busy.locked() and not slow_internet.listening():  # don't talk over a typed answer
                    continue
                if narrator:
                    narrator.cut_in()  # something asked for on the HUD is being read out
                called = True
                if sound:
                    sound.quieten()  # or the music would drown the user out
                named, ended = getattr(wake, "named", False), getattr(wake, "ended", False)
                # "Hey Jarvis, what's the time?" in one breath. By his name alone, he knows already whether they went on.
                prefix = [] if named and wake.asked else carried_on(mic)
                if ended:  # "What do you think, Jarvis?" It has all been said
                    prefix, named = [*wake.lead], False
                elif named and prefix is not None:
                    prefix, by_name = [*wake.lead, *prefix], not wake.greeted  # "good morning, Jarvis" is itself something to answer
                elif prefix and getattr(wake, "lead", None):
                    prefix, by_name = [*wake.lead, *prefix], True
                if prefix is None and not call_audio():
                    if visiting(brain) or getattr(brain, "show_off", None) and brain.show_off.covered:
                        show.public_voice(speaker)("Yes?")
                    else:
                        speaker.say(pick(WOKEN, user=user))
                    if barge and barge.triggered.is_set() and not getattr(barge, "shushed", False):
                        # They didn't wait for his "Yes, sir?". Taken here, or it would be recorded twice, and done twice.
                        prefix, over_him = barge.take(), True
                        _wait_quiet(speaker)
                        speaker.resume()
            else:
                bus.publish("state", state="standby")
                bus.publish("mic", mode="off", why="press Enter")
                input("Press Enter, then speak...")
                called = True
            private_audio = _in_private(brain)
            dictating = bool(typing and typing.on) and not private_audio
            if prefix is None and not dictating and not clicked and hasattr(barge, "began"):
                began = barge.began()  # before he had finished, though not loudly enough to stop him
                prefix = began is not None and mic.since(began) or None
                over_him = prefix is not None
            if not dictating:
                print("Listening...")
                kept = False
            if not (dictating and kept):  # it stays open between one piece and the next
                bus.enough.clear()
                bus.publish("state", state="listening", follow_up=(in_conversation or offered) and prefix is None, typing=dictating, walk=walking)
                bus.publish("mic", mode="open", why="walk" if walking else "typing" if dictating else
                            "follow-up" if (in_conversation or offered) and prefix is None else "request",
                            until=None if walking or dictating or prefix is not None else time.time() + start_timeout)
            practising = not dictating and not walking and _practising(brain)
            slack = 0.0 if dictating else 1.0 if practising or to_read else 0.4 if brain.debating() else 0.8 if brain.quizzing() or brain.noting() or brain.council_asks() else 0.0  # people pause while working out an answer
            heard_at = time.monotonic()
            taking_call_notes = call_audio()
            finished = None if visiting(brain) or ended or dictating or in_lesson or taking_call_notes or walking or practising or to_read else ends  # it goes by how English is spoken
            audio = record_utterance(mic, 0.4 if ended else float(v.get("silence_seconds", 1.2)),
                                     28 if dictating else LESSON_CALL if in_lesson else float(v.get("max_record_seconds", 20)) * (2 if slack else 1),
                                     start_timeout=start_timeout, prefix=prefix,
                                     hold=lambda: walking and _busy.locked() or getattr(bus, "voice", False) and not bus.muted["voice"],
                                     keep=dictating and kept and prefix is None, stop=lambda: _dismissed.is_set() or _shutdown.is_set() or _interpreting(brain) or not dictating and not walking and _elsewhere(brain),
                                     discard=lambda: live_show and live_show.on or walk and walk.turn != walk_turn,
                                     ends=finished, slack=slack, cut_off=bus.enough.is_set, longest=0 if dictating or in_lesson else LONGEST)
            kept = dictating
            if barge and barge.triggered.is_set():  # it noticed them a moment after he had finished: it is what was just recorded
                barge.take()
                speaker.resume()
            if live_show and live_show.on or walk and walk.turn != walk_turn:
                continue
            if bus.enough.is_set() and not (dictating and audio is not None):  # what is being typed was said before the click
                stop_listening()
                continue
            if not dictating and not walking and _elsewhere(brain):  # he arrived on their phone or iPad meanwhile, and that was said to him there
                stop_listening("follow")
                continue
            if not dictating and not walking:
                bus.publish("mic", mode="off", why="heard you" if audio is not None else "nothing heard")
            if _interpreting(brain):  # typed while this was recorded: it may be for the other person
                continue
            if audio is None and dictating:
                said = typing.tick() if typing.on else None
                if said:
                    say_typing(said)
                    kept = False
                if not typing.on:
                    bus.publish("mic", mode="off", why="stopped typing")
                    in_conversation = False
                continue
            if to_read and audio is None and not (barge and barge.triggered.is_set()):
                say_line(recording.silence())
                in_conversation = False
                continue
            if audio is None:
                if walking:
                    walk.check()
                    continue
                if barge and barge.triggered.is_set():
                    continue  # cut in on something Jarvis was saying meanwhile: handled at the top
                if clicked and not visiting(brain) and not bus.muted["mic"] and getattr(mic, "silent_for", lambda: 0.0)() > 3:
                    from .mic_watch import trouble

                    log.write("microphone", silent=True)
                    speaker.say(in_character(trouble(user)))
                    continue
                if in_conversation:
                    print("(conversation over, back to standby)")
                    in_conversation = False
                else:
                    print("(didn't hear anything)")
                continue
            if not dictating and not walking:
                bus.publish("state", state="transcribing")
            clock = Timer()
            told_apart = None  # at the same time, so it costs no waiting
            if visiting(brain) or listening_since < getattr(getattr(brain, "guest", None), "changed", 0):
                # Never train a voice, correct a name or store what a visitor said. A visit may end during recognition.
                try:
                    text = getattr(transcribe, "plain", transcribe)(audio) if visiting(brain) and listening_since >= brain.guest.changed else ""
                    if text and not bus.muted["mic"]:
                        _guest_turn(brain, speaker, text, bus, "voice", heard_at)
                except Exception:
                    pass  # neither the words nor a transcriber's error belongs in the log
                bus.publish("state", state="idle")
                continue
            if whose and not dictating:
                told_apart = whose.listening(audio, step=True) if walking else whose.listening(audio)
            try:
                if taking_call_notes or call_audio():
                    text = transcribe(audio) or ""
                else:
                    text = getattr(transcribe, "careful", transcribe)(audio) if walking else finished.text() if finished else None
                if text is None:
                    text = transcribe(audio, typing.context()) if dictating else _taken_down(brain, transcribe, audio)
            except Exception as e:  # taken as not made out, so he asks again
                if walking:
                    continue
                if not taking_call_notes and not call_audio():
                    log.error("transcribe", e)
                    print(f"[error] speech recognition: {e.__class__.__name__}")
                text = ""
            if visiting(brain) or heard_at < getattr(getattr(brain, "guest", None), "changed", 0):
                bus.publish("state", state="idle")
                continue
            if taking_call_notes or call_audio():
                # The window can close while a wake phrase is being transcribed. Never pass this
                # recording to name correction, logging, confirmation or the ordinary command path.
                other = bool(told_apart) and not clicked and whose.someone_else(told_apart())
                if not other and lessons.in_call and epoch == getattr(lessons, "call_epoch", 0) and (said := lessons.heard(text, audio)):
                    bus.publish("reply", text=said, model="instant", route="instant", seconds=0)
                    speaker.say(said)
                bus.publish("state", state="idle")
                continue
            if private_audio and not _in_private(brain):
                continue  # do not log speech that crossed the one-hour boundary
            if not dictating:
                text = safe_request(brain, text)
            if to_read and not _in_private(brain) and brain.command(text) != "quit":  # before anything is made of the words, and whoever it is: the voice may be a friend's
                log.write("heard", note="read aloud for a voice")
                say_line(recording.heard(audio, text, over_him=cut_in or over_him))  # nothing, if it was called off meanwhile
                in_conversation = False
                continue
            in_the_sound = "" if ended or over_him or cut_in or dictating or practising else text  # the words that go with it, for how fast they were said
            if live_show and live_show.on or walk and walk.turn != walk_turn:
                continue
            if walking:
                if bus.enough.is_set():  # clicked while he made it out
                    stop_listening()
                    continue
                kind = kitchen.heard(text, audio, told_apart, cut_in or over_him, getattr(speaker, "recent", ()))
                if kind != "named":
                    if kind == "step":
                        unsaid = ""
                        # No route, confirmation, learned names or history of room talk. Recheck after a typed request.
                        with _floor(brain), _busy, brain.deeds.request(new=True):
                            if walk.turn == walk_turn and walk.accepts(text) and not walk.blocked():
                                if reply := brain._about_walk(text):
                                    _last_request[0] = time.time()
                                    bus.publish("heard", text=text, source="voice")
                                    _deliver(reply, "instant", time.time(), speaker, bus, stage=brain.stage)
                                    just_answered, false_alarms = True, 0  # so that a clatter in the kitchen doesn't cost them the rest
                    elif cut_in:
                        barge.false_alarm()
                        pick_up_again()
                    continue
                by_name = True
            heard = {"text": text, "transcribe_s": clock(), "follow_up": in_conversation,
                     "barged_in": cut_in}
            if finished and finished.told:
                heard["turn_end"] = finished.told
            if over_him and text:
                text = heard["text"] = _without_his_end(text, getattr(speaker, "recent", ()))
            saving_words = getattr(brain, "reusable_texts", None) and brain.reusable_texts.taking_words()
            if text and fix_names > 0 and not saving_words:
                fixed = _put_right(text, audio, brain, transcribe, notes, by_name, dictating)
                if fixed != text:
                    print("(off the record)" if _in_private(brain) else f"(heard: {for_log(text)})")
                    heard.update(text=fixed, misheard=text)
                    text = fixed
            if ended:
                text = without_last(text)
            unsure = False  # an answer to "Shall I send it?" that can't be made out
            if not dictating and not saving_words:
                again = _heard_again(text, audio, brain, transcribe, getattr(barge, "before", ()) if cut_in else ())
                unsure = again is None
                if again and ended:
                    again = without_last(again)
                if again and again != text:
                    print("(off the record)" if _in_private(brain) else f"(first heard: {for_log(text)})")
                    heard.update(text=again, misheard=heard.get("misheard", text))
                    text = again
            as_heard, quick = text, text if saving_words else brain.tongues.quickly(text)  # "وقف" needn't wait for a model
            if not dictating or quick == "stop typing":
                text = quick
            if bus.enough.is_set() and not dictating:  # clicked while he made it out
                stop_listening()
                continue
            if cut_in:
                heard["cut_in_levels"] = getattr(barge, "cut_in_levels", None) or None
            if cut_in and not dictating and brain.command(text) != "quit" and only_a_shush(audio, getattr(barge, "floor", 300.0)):
                log.write("heard", **heard, note="a shush")
                if not _only_the_owner(brain):
                    handle_command("stop", "shhh", brain, speaker, bus)
                bus.publish("state", state="idle")
                continue
            echo = ((cut_in or over_him) and brain.command(text) not in ("quit", "stop")
                    and is_echo(as_heard, getattr(speaker, "recent", ())))
            if echo:
                if any(isinstance(s, PrivateLine) for s in speaker.recent):
                    heard = {"text": "(left out of the log)"}
                else:
                    print("(off the record)" if _in_private(brain) else f"(heard myself: {for_log(text)})")
            if cut_in and not dictating and brain.confirms(text) and brain.settles(text):
                echo, unsure = False, not _surely_said(text, audio, brain, transcribe, echo, getattr(barge, "before", ()))
            if cut_in and (echo or not text or _GRUNT.fullmatch(text.strip())):
                barge.false_alarm()
            grunt = not dictating and _GRUNT.fullmatch(text.strip())
            if echo or grunt or not text:
                log.write("heard", **heard, note="heard myself" if echo else "only a noise" if grunt else "nothing recognisable")
                if dictating:
                    continue
                if cut_in and pick_up_again():
                    pass
                elif called:
                    speaker.say(pick(NOT_CAUGHT, user=user))
                    ask_again = True
                continue
            if (guest := getattr(brain, "guest", None)) and guest.starts(text) and not (in_lesson or dictating):
                _guest_turn(brain, speaker, text, bus, "voice", heard_at)
                in_conversation = False
                continue
            guard = getattr(brain, "guard", None)
            if guard and guard.guarding and brain.command(text) == "stop":  # which quietens him, whoever says it, and calls off nothing of the user's
                if getattr(brain, "wake_up", None) and not (told_apart and whose.someone_else(told_apart())):
                    brain.wake_up.end()
                bus.publish("state", state="idle")
                continue
            if guard and guard.guarding:  # before anything they say is done, answered or written down
                said = guard.voice(text, told_apart() if told_apart else None, bool(called or by_name or clicked))
                if said is not None:
                    log.write("heard", note="while guarding the computer")
                    in_conversation = False
                    if said:
                        speaker.say(in_character(said))
                    if guard.state == "asking" and guard.answerable():
                        _offered.set()
                    if guard.on or not guard.came_back(text):
                        bus.publish("state", state="idle")
                        continue
            if lessons and lessons.on and not _in_private(brain):
                # Before the voice check below, which would speak up in class. What is too short to tell is let through, as "stop" often is.
                other = bool(told_apart) and not clicked and whose.someone_else(told_apart())
                talk = lessons.guest is not None
                said = None if other else lessons.heard(text)
                if not (talk and not other and brain.coach and brain.coach.wants(text)):  # "I'm done" with a talk (presenting.py): how it went is an answer like any other
                    log.write("heard", note="in a lesson", local="not for me" if said is None else "lesson")  # and not what: it may be the teacher
                    if said:
                        said = in_character(said)
                        bus.publish("reply", text=said, model="instant", route="instant", seconds=0)
                        speaker.say(said)
                        bus.publish("state", state="idle")
                    continue
            meant = whose.its_me(text) if told_apart and not _in_private(brain) else None  # "it's me": he had it wrong, and this is what was asked
            stranger = bool(told_apart) and meant is None and not clicked and brain.command(text) != "stop" and whose.someone_else(told_apart(), was_doubted)
            # Not what someone in the room said, as that may take a model.
            if not saving_words and not dictating and not stranger and (not offered or cut_in or brain.tongues.for_him(as_heard)):
                text = _in_english(brain, text)
            left, brain.left = getattr(brain, "left", None), None
            after_all = bool(left) and time.time() - left[1] < LEFT_FOR and not dictating and not stranger and meant_you(text)
            if after_all:  # "I was talking to you"
                text = heard["text"] = left[0]
            elif left and not stranger:
                brain.left = left
            follow_up = bool(in_conversation and v.get("follow_up_check", True) and not (cut_in or called or by_name or clicked or dictating or after_all or stranger or meant is not None))
            overheard = brain.overheard(text) if follow_up else "no"
            if overheard == "yes":
                log.write("heard", note="not for me")
                strays += 1
                in_conversation = strays < STRAYS
                _left(brain, text, bus)
                continue
            if offered and meant is None and not cut_in and not brain.for_heads_up(text) and not brain.answers_question(text):
                print("(not for me)")  # someone in the room, as nobody called him
                log.write("heard", note="not for me")
                continue
            if named and prefix is not None and (about_him(text) or brain.cast.overheard(text)):
                print("(not for me)")  # "Jarvis is really cool", to someone else, or "Friday we have a test"
                log.write("heard", note="not for me")
                continue
            voice = None
            if told_apart:
                voice = told_apart()
                if brain.actions and brain.actions.awaiting() and getattr(voice, "mine", None) is not True:
                    from .actions.yes_no import confirm_reply
                    from .chase_emails import SEND, STOP

                    pending = brain.actions.pending
                    if (pending.question in (SEND, STOP) and whose.checking
                            and confirm_reply(brain.cast.clean(text), pending.sending, pending.question) == "yes"):
                        log.write("heard", note="couldn't verify the voice for an email watch")
                        speaker.say("I couldn't verify your voice. Please repeat your answer in a longer sentence.")
                        ask_again = True
                        continue
                if voice.like is not None:
                    heard["voice"] = round(voice.like, 2)
                if meant is not None:
                    log.write("heard", **heard, note="it was the user after all")
                    speaker.say(in_character(f"My apologies, {user}." + ("" if meant else " What was it?")))
                    if not meant:
                        ask_again = True
                        continue
                    as_heard = heard["text"] = meant
                    text = _in_english(brain, meant)  # it was left as it was heard
                    heard.pop("misheard", None)
                elif stranger:
                    print("(not your voice)")
                    if _in_private(brain):
                        bus.publish("state", state="idle")
                        continue
                    log.write("heard", note="not the user's voice", voice=heard.get("voice"))
                    if not was_doubted and brain.settles(text):  # the answer he waits for: never lost without a word
                        speaker.say(in_character(whose.turn_away(text, voice) or f"That didn't sound like you, {user}. If it was, say \"it's me\"."))
                        ask_again = doubted = True
                        continue
                    if cut_in and not by_name and pick_up_again():
                        continue
                    if (called or by_name) and not was_doubted:
                        said = whose.turn_away(text, voice)
                        if said:
                            speaker.say(in_character(said))
                            ask_again = doubted = True
                        else:
                            bus.publish("reply", text="That didn't sound like you, so I left it. If it was you, say \"it's me\".", model="instant", route="instant", seconds=0)
                            bus.publish("state", state="idle")
                    elif not was_doubted:
                        whose.leave(text, voice)
                    continue
            false_alarms = 0
            if kitchen and not walking and voice is not None:
                kitchen.first = getattr(voice, "print", None)
            print("(off the record)" if _in_private(brain) else "You: (answer about a saved text)" if saving_words else f"You: {for_log(as_heard)}")
            if unsure and brain.actions.awaiting() and _in_private(brain):
                speaker.say("Please say yes or no again.")
                continue
            if unsure and brain.actions.awaiting():  # nothing is sent, and it isn't taken for a new request
                log.write("heard", **heard, note="an unclear answer")
                bus.publish("heard", text=as_heard, source="voice")
                said = in_character(brain.actions.yes_or_no())
                bus.publish("reply", text=said, model="instant", route="instant", seconds=0)
                speaker.say(said)
                bus.publish("state", state="idle")
                in_conversation, just_answered = follow_secs() > 0 and mode == "wakeword", True
                ask_again = not in_conversation
                continue
            if original(text):
                heard["english"] = text
            if dictating and typing.on and not _in_private(brain):
                got = typing.hear(text)
                log.write("heard", **heard, note="voice typing", typed=got.typed)
                if not got.request:
                    if got.typed:
                        bus.publish("heard", text=got.typed, source="voice")
                    if got.say:
                        say_typing(got.say)
                        kept = False  # his own voice is in the queue
                    if not typing.on:
                        bus.publish("mic", mode="off", why="stopped typing")
                        bus.publish("state", state="idle")
                        in_conversation = follow_secs() > 0 and mode == "wakeword"
                    _last_request[0] = time.time()
                    continue
                text = heard["text"] = got.request  # "Hey Jarvis, ...": typing is over
                bus.publish("mic", mode="off", why="heard you")
            command = brain.command(text)  # shut down / end conversation / stop: handled here, never sent to a model
            log.write("heard", **({"note": "answer about a saved text"} if saving_words else {k: for_log(v) if k in ("text", "misheard", "english") else v for k, v in heard.items()}), command=command)
            if handle_command(command, text, brain, speaker, bus):
                if command == "quit":
                    break
                if command == "end":
                    in_conversation = False
                    _end_conversation.clear()
                continue
            if not walking and unsaid and _CARRY_ON.fullmatch(normalize(text)) and not _practising(brain) and not any(x and x.on_hold for x in (brain.quiz, brain.debate, brain.coach and brain.coach.questions, getattr(brain, "partner", None))):
                log.write("command", text=text, command="carry on", local="finished the interrupted answer")
                bus.publish("heard", text=as_heard, source="voice")
                finish(brain, speaker, bus, unsaid)
                just_answered = True
                continue
            unsaid = ""
            if not _in_private(brain) and in_the_sound and not original(text) and (overheard != "maybe" or voice and voice.mine):
                brain.moods.listen(audio, in_the_sound)
            brain.heard_voice = voice
            for n in range(4):  # as often as they add to it, within reason
                going = None if _in_private(brain) or original(text) or n == 3 else goes_on()
                brain.rounds.heard_at = heard_at
                done = _carefully(lambda: respond(brain, speaker, text, bus, misheard=heard.get("misheard"), **({"overheard": True} if overheard == "maybe" else {}),
                                                  **({"going": going} if going else {})), brain, speaker, bus)
                brain.rounds.heard_at = None
                more = done.get("went_on") if isinstance(done, dict) else None
                if not more:
                    break
                print("(off the record)" if _in_private(brain) else f"You: {for_log(more)}")
                command = "stop" if called_off(more) else brain.command(more)
                if command:
                    break
                text = joined(text, more)
                brain.heard_voice = None  # nobody has checked whose voice the rest was in
                brain.added = joined(brain.added, more) if brain.added else more
                heard.pop("misheard", None)
                overheard = "no"
            brain.added = ""
            meanwhile = going.end() if going else None
            if more:  # and it was to leave it
                if not called_off(more) and handle_command(command, more, brain, speaker, bus):
                    if command == "quit":
                        break
                    in_conversation = command != "end" and follow_secs() > 0 and mode == "wakeword"
                    _end_conversation.clear()
                else:
                    log.write("command", text=more, command="stop", local="left it, as they thought better of it")
                    speaker.say(in_character(pick(CALLED_OFF, user=user)))
                    in_conversation = follow_secs() > 0 and mode == "wakeword"
                bus.publish("state", state="idle")
                continue
            # Not a "yes" from before he asked.
            if meanwhile is not None and not (asking(brain) or going.loud or typing and typing.on or lessons and lessons.on or walk and walk.on):
                left_over.append(meanwhile)
            if isinstance(done, dict) and done.get("not_for_me"):
                strays += 1
                in_conversation = strays < STRAYS
                continue
            strays = 0
            if walk and (walking or walk.on or isinstance(done, dict) and done.get("local") == "walk"):
                in_conversation, just_answered = False, True
                continue
            if isinstance(done, dict) and done.get("local") in ("show", "live_show", "teleprompter"):
                # A deck number is an ordinary answer before the show starts.
                in_conversation = bool(live_show and live_show.choosing() and mode == "wakeword" and follow_secs() > 0)
                continue
            if voice and not _in_private(brain):
                whose.learn(voice, called or by_name)
                if whose.news and not asking(brain) and not getattr(speaker, "last_interrupted", False):
                    news, whose.news = whose.news, ""
                    speaker.say(in_character(news))
            just_answered = True
            in_conversation = follow_secs() > 0 and mode == "wakeword"
            if sound and in_conversation and not asking(brain):
                sound.restore()
                in_conversation = not sound.noisy()  # or the lyrics would be taken for a follow-up
            if in_conversation and (tracks and tracks.playing or any(it and it.loud() for it in (brain.pictures, getattr(brain, "replays", None)))):
                in_conversation = False  # nor what is said in the video
    except KeyboardInterrupt:
        pass
    finally:
        if sound:
            sound.restore()
        if tracks:
            tracks.mic = None
            tracks.stop()
        mic.close()


def _frames(audio) -> list:
    """What was recorded, as the microphone gave it, for a recording to carry on from."""
    from .voice_in import FRAME

    whole = (audio * 32768.0).clip(-32768, 32767).astype("int16")
    return [whole[i:i + FRAME] for i in range(0, len(whole), FRAME)]


def asking(brain: Brain) -> bool:
    """Whether Jarvis is waiting for the user to answer something."""
    other = getattr(brain, "other", None)
    return bool(brain.quizzing() or (other and other.asking()) or (brain.actions and brain.actions.awaiting())
                or (brain.history and brain.history[-1][1].rstrip().endswith("?")))


def _as_usual(brain):
    """For what nobody has just asked for: an alarm at night has to be heard, however the user sounded before (mood.py)."""
    moods = getattr(brain, "moods", None)
    return moods.as_usual() if moods else nullcontext()


@contextmanager
def _heard_out(brain, speaker, *, announcement=False):
    """A yes to a question that came up by itself counts only from here on: what was said while he was still speaking was said to something else."""
    actions = getattr(brain, "actions", None)
    before = getattr(actions, "pending", None)
    try:
        yield
    finally:
        # A timer shouldn't restart the clock on a question they already heard.
        if (spoken := getattr(actions, "spoken", None)) and (not announcement or before is not actions.pending):
            spoken(cut=bool(getattr(speaker, "last_interrupted", False)))


def _after_show(brain):
    """Wait for the room to be the user's again: a question nobody heard mustn't be open at their next yes."""
    while (getattr(getattr(brain, "show_off", None), "covered", False) or _shared_screen(brain)) and not _shutdown.is_set():
        time.sleep(0.5)


def _reserved(brain) -> bool:
    welcome = getattr(brain, "welcome_back", None)
    return bool(welcome and welcome.holds())


_FILE_NEWS = "news of a video the user asked for"  # also copies and archives, including their filenames


def announcer(brain: Brain, speaker, bus=NullBus()):
    """Says timers and reminders as they come due, waiting for any answer to finish: out loud, or on the user's phone when
    they have gone from here and it takes alerts (phone_alerts.py)."""
    phone = getattr(getattr(brain, "phone", None), "alerts", None)
    performance = getattr(brain, "show_off", None)

    def once(text: str, silent: bool = False, sound: bool = True, bell: str = "", check=None, route="reminders", final=None, reminder: bool = False):
        if _shutdown.is_set():
            return False
        only_bell = text == bell
        text = in_character(in_mac_words(text))
        lessons = getattr(brain, "lessons", None)
        if lessons and lessons.quiet() and not silent:
            if check:
                return False
            lessons.keep_back(text)
            silent = True
        between = getattr(brain, "between", None)
        if between and between.quiet() and not silent and not bell:  # two people are talking through him: he says it afterwards (between.py)
            if check:
                return False
            silent = between.keep_back(text)
        # A bell can use a network wait. It mustn't mark an outstanding question as heard.
        gate = slow_internet.bell_during_wait(_busy) if bell and not (final or check) else _busy
        with gate as alone, _heard_out(brain, speaker, announcement=True) if alone else nullcontext(), _as_usual(brain):
            share = _shared_screen(brain)
            if visiting(brain):  # queued behind an owner turn or a network wait
                if not (check or final):
                    brain.guest.hold(text, "")
                if bell == "Your alarm.":
                    bus.publish("alert")
                return False
            if check and (performance and performance.covered or share):
                return False  # it goes back to where it came from
            if share and (not only_bell or getattr(share, "projecting", False)) and (text := share.hold(text, bell)) is None:  # they may have begun to share while this waited
                return
            if performance and performance.covered and text != bell:  # the show may have started while this waited
                if (text := performance.hold(text, bell, bus)) is None:
                    return
            deadline = time.time() + 5  # just cut off: the voice loop is about to unmute him
            while getattr(speaker, "last_interrupted", False) and time.time() < deadline:
                time.sleep(0.05)
            if check and not check():  # may have locked again while another answer finished
                return False
            if final and not (silent or share):
                # A second worker may have acquired the floor since the first checked hold().
                actions = getattr(brain, "actions", None)
                if actions and actions.awaiting() and not actions.pending.parked:
                    return False
                if (text := final()) is None:
                    return False
                text = undo_warning.readback(text, getattr(brain.actions, "pending", None))
                brain.history.append(("(a longer job of the user's)", text))
                text = in_character(in_mac_words(text))
            if not (bell or reminder) and (problem := failures.recognise(text)):
                if review := getattr(brain, "went_wrong", None):
                    review.remember(problem)
                text = failures.advised(text, problem)
            print(f"\nJarvis: {hidden(text)}\n")
            before, aloud = bus.state, shown(text)
            privacy = {"private": True} if hidden(text) != aloud else {}
            if silent:  # it is on their phone: here it is only to be read
                bus.publish("reply", text=aloud, model="instant", route="reminders", seconds=0, quick=None, **privacy)
                return
            if sound:
                bus.publish("alert", text=aloud)
            bus.publish("reply", text=aloud, model="instant", route=route, seconds=0, quick=None, **privacy)
            with _floor(brain):
                if bell and performance and performance.covered:
                    show.public_voice(speaker)(bell)
                elif share:
                    with share.free_to_say():
                        speaker.say(aloud)
                else:
                    speaker.say(aloud)
                _show_notice(performance, speaker, bus)
            if bus.state != before and not getattr(speaker, "last_interrupted", False):
                bus.publish("state", state=before)
            return True

    def when_back(text: str):
        while phone.left() or _reserved(brain):
            if _shutdown.is_set():
                return
            time.sleep(2)
        once(text)

    def repeat_alarm(started, ring):
        def again():
            for _ in range(ALARM_TIMES - 1):
                time.sleep(ALARM_GAP)
                if max(_last_request[0], _last_phone[0]) > started or _shutdown.is_set():
                    return  # they're up
                ring()
        threading.Thread(target=again, daemon=True).start()

    def announce(text: str, alarm: bool = False, why: str = "a timer or reminder came due", urgent: bool = True,
                 here: bool = False, short: str = "", lasts: int | None = None, keep: bool = False, sound: bool = True, timer: bool = False, reminder: bool = False,
                 check=None, route="reminders", aside: bool = False, buzz: bool = False, final=None, private: bool = False, untrusted: bool = False) -> bool:
        """urgent=False: it can wait until the user has finished their game (see gaming.py).
        For the phone: here=True never goes there; short is what it shows instead, when others wrote what this is made of;
        sound=False leaves out the chime before it. lasts, for how many seconds it is worth having; keep=True waits for the user to be back if it couldn't be sent.
        buzz=True: the user is waiting for this one, so the phone gets it even while they seem to be here, and it is said here as well.
        final: gives what to say in place of text, with a question in it, or None for nothing after all. It is called when he is about to say it
        and no request can come between, so that a yes can't be given to a question nobody has heard. Where it is kept, sent or shared it is text.
        aside=True: a question he has just asked stays the last thing he said, for the "yes" to it. Whether he said it out loud here. A checked announcement is local and can be declined at the microphone."""
        if untrusted or why == _FILE_NEWS:
            text = unkept(text)
        if guest := visiting(brain):
            # No label, sender, history entry, log text or phone banner. An
            # alarm still rings even if a guest's web request holds _busy.
            if not (check or final):
                guest.hold("You have a private reminder." if private else text, "")
            if not (alarm or timer):
                return False
            bus.publish("alert")
            if alarm:
                repeat_alarm(time.time(), lambda: bus.publish("alert"))
            return True
        prompter = getattr(getattr(brain, "live_show", None), "prompter", None)
        if private and prompter and prompter.speech is not None:
            text = "Your alarm." if alarm else "Time's up." if timer else "You have a private reminder."
        if prompter and prompter.speech is not None and not alarm:
            # Defer before the banner, phone, history or chime. Checked offers have their own retry.
            if check or prompter.hold(lambda: announce(text, why=why, urgent=urgent, here=here, short=short, lasts=lasts, keep=keep,
                                                       sound=sound, timer=timer, reminder=reminder, route=route, aside=aside, buzz=buzz, final=final, private=private)):
                return False
        if private:
            quiet = any(it and it.quiet() for it in (getattr(brain, "lessons", None), getattr(brain, "between", None)))
            if not here and (_shared_screen(brain) or performance and performance.covered):
                text = "Your alarm." if alarm else "Time's up." if timer else "You have a private reminder."
            began = time.time()

            def ring(times):
                with _floor(brain), _busy:
                    _say_private(brain, speaker, bus, text, "voice", silent=quiet and not alarm)
                for _ in range(times if alarm else 0):
                    time.sleep(ALARM_GAP)
                    if max(_last_request[0], _last_phone[0]) > began or _shutdown.is_set():
                        return  # they're up
                    with _floor(brain), _busy:
                        _say_private(brain, speaker, bus, text, "voice")
            if alarm:  # a timer due meanwhile isn't held up
                threading.Thread(target=ring, args=(ALARM_TIMES - 1,), daemon=True).start()
            else:
                ring(0)
            return True
        if check:
            if not once(text, check=check, sound=sound, route=route, reminder=reminder):
                return False
            brain.log.write("reminder", text=hidden(text), why=why)
            brain.history.append((f"({why})", text))
            return True
        if corrections.quiet(why) and not alarm:  # they told him not to bring it up
            brain.log.write("kept_quiet", text=hidden(text), why=why)
            return False
        bell = "Your alarm." if alarm else "Time's up." if timer else show.REMINDER if reminder else ""
        phone_text = text
        if (share := _shared_screen(brain)) and (text := share.hold(text, bell)) is None:
            brain.log.write("held", text=hidden(phone_text), why=why, sharing=True)
            return False
        if performance and (text := performance.hold(text, bell, bus)) is None:
            return False
        if not urgent and brain.gaming and brain.gaming.hold(text):
            brain.log.write("held", text=hidden(text), why=why, game=brain.gaming.playing)
            return False
        if alarm or timer or buzz:
            _over_a_friend(brain)
        started = time.time()
        rang = dict(alarm=alarm, timer=timer, reminder=reminder)
        away = phone is not None and not here and (phone.ready() if buzz else phone.takes())
        sent = away and phone.send(in_mac_words(shown(phone_text)), short, *([lasts] if lasts else []))
        brain.log.write("reminder", text=hidden(text), why=why, **({"phone": sent} if away else {}))
        if not (aside and asking(brain)) and not final:
            brain.history.append((f"({why})", text))
        if sent and not alarm and not (buzz and not _gone(brain)):
            once(text, silent=True, bell=bell)
            return False
        if away and not sent and keep and not (buzz and not _gone(brain)):
            threading.Thread(target=when_back, args=(text,), daemon=True).start()
            return False
        notes = None if here or share else _banners(brain)
        if notes and not final:
            notes.said(phone_text, short, **rang)
        if once(text, sound=sound, bell=bell, final=final, reminder=reminder) is False and final:
            return False
        if notes and final:  # a job's question may have been taken back just before he said it
            notes.said(phone_text, short, **rang)

        if alarm:
            repeat_alarm(started, lambda: once(text, bell=bell))
        return True
    return announce


def _caption_games(brain, bus, cfg):
    """Show his answers over the game being played (hud/captions.py)."""
    c = cfg.raw.get("game_mode") or {}
    if not c.get("captions", True) or sys.platform not in ("win32", "darwin") or getattr(bus, "taps", None) is None:
        return
    from .hud.captions import Captions

    captions = Captions(brain.gaming, cfg.path(cfg.codex.get("workspace", "./workspace")) / ".jarvis_captions.json",
                        place=str(c.get("captions_place", "top right")).lower())
    captions.visiting = lambda: bool(visiting(brain))
    brain.gaming.captions = captions
    bus.taps.append(captions.tap)
    brain.gaming.watch(captions.game)
    threading.Thread(target=captions.run, name="captions", daemon=True).start()


def _put_up_banners(hud, brain):
    from .mac.banners import make_banners

    hud.banners = make_banners(hud, brain)
    hud.banners.touched = lambda: _last_request.__setitem__(0, time.time())  # an alarm needn't go on
    if brain.reminders:
        brain.reminders.put_off = hud.banners.put_off


def _banners(brain):
    """His notifications on a Mac (mac/banners.py), unless a lesson or two people talking through him are to be left alone."""
    busy = any(it and it.quiet() for it in (getattr(brain, "lessons", None), getattr(brain, "between", None)))
    hud = getattr(getattr(brain, "settings", None), "hud", None)
    return None if busy else getattr(hud, "banners", None)


def _gone(brain) -> bool:
    """Whether the user has left this computer, so that their phone is the place to reach them."""
    from .headsup import idle_seconds
    from .phone_alerts import LEFT_AFTER, OWN_DOING

    if visiting(brain):
        return True
    now, lock = time.time(), getattr(brain.stage, "lock", None)
    used = max(now - idle_seconds(), _last_request[0])
    if (follow := getattr(brain, "follow", None)) and follow.with_them():
        return True  # they had him come along to it
    if (guard := getattr(brain, "guard", None)) and guard.guarding:
        return True  # whoever touches it now isn't known to be them
    if used <= brain.phone.asked_from() + OWN_DOING:
        return True  # they were last on their phone, and what has moved here since is his doing
    if brain.gaming and brain.gaming.playing:
        return False  # with a controller the mouse and keyboard lie still
    if lock and lock.up:
        return now - _last_request[0] > 60  # they may still talk to him from in front of it
    return now - used > LEFT_AFTER


def _to_phone(brain) -> bool:
    """Whether what he says by himself now goes to the user's phone."""
    phone = getattr(brain, "phone", None)
    return bool(phone and phone.alerts.takes())


def _stop_screen_on_wake(mic, brain, wake):
    """While Jarvis uses the mouse and keyboard, "Hey Jarvis" stops him. (He is busy with the
    request then, so the voice loop itself isn't listening.)"""
    frames: queue.Queue = queue.Queue(maxsize=50)
    running = brain.actions.screen.running
    rest = getattr(getattr(brain, "shown", None), "rest", None)

    def tap(frame):  # on the audio thread: only buffer
        if not visiting(brain) and (running.is_set() or rest and rest.running.is_set()):
            try:
                frames.put_nowait(frame)
            except queue.Full:
                pass

    def listen():
        while True:
            if wake.heard(frames.get()) and not visiting(brain):
                wake.forget()  # or the next job would be stopped as it starts
                if brain.stop_screen():
                    print("(stopped by voice)")

    mic.add_tap(tap)
    threading.Thread(target=listen, daemon=True).start()


def _brief_aloud(brain, speaker, bus):
    """Let a briefing start talking while Outlook or Toddle is still being read."""
    if brain.briefing is None:
        return

    def say(text: str) -> bool:
        to = _speaking(brain, speaker)
        to.say(to.reply(text, text)[1] if isinstance(to, TongueSpeaker) else in_character(shown(text)))
        return not getattr(to, "last_interrupted", False)
    brain.briefing.say = say
    if getattr(brain, "paper", None):
        brain.paper.say = lambda text: None if brain.on_schedule else say(text)
    brain.briefing.on_start = lambda: bus.publish("state", state="thinking")


def _prepare_briefings(brain, log):
    """Look the day up in the background, so a briefing can start at once. Never during a game."""
    if brain.briefing is None or not (brain.cfg.raw.get("briefing") or {}).get("prepare", True):
        return
    from .headsup import AWAY_AFTER, _new_outlook, idle_seconds

    brain.briefing.keep_ready(
        hold=lambda: bool(brain.gaming and brain.gaming.playing),
        away=lambda: min(idle_seconds(), time.time() - _last_request[0]) > AWAY_AFTER,
        launch=lambda: not _new_outlook(), log=log)


PAUSED_BY_HAND = 3600.0  # seconds a palm can still set the music going again that a palm paused


def _watch_hands(brain, speaker, bus, announce, cfg):
    """Hand gestures at the webcam (hands/). The camera is off until the user turns them on."""
    from .calls import on_a_call
    from .hands import make_hands

    hands = brain.hands = make_hands(cfg)
    if not hands:
        return

    def busy() -> str:
        if visiting(brain):
            return "guest mode"
        if brain.gaming and brain.gaming.playing:
            return "a game" if brain.gaming.playing == "your game" else brain.gaming.playing
        lock = getattr(brain.stage, "lock", None)
        if brain.guard and brain.guard.on:
            return "guarding the computer"  # which needs the camera, if anyone comes
        return "the lock screen" if lock and lock.up else "your call" if on_a_call() else ""

    act = _by_hand(brain, speaker, bus)

    def do(move: str) -> str:
        if visiting(brain):
            return ""
        did = act(move)
        brain.log.write("gesture", move=move, did=did or None)
        return did
    hands.busy, hands.do = busy, do
    hands.tell = lambda text: announce(text, why="the camera for hand gestures", here=True)
    hands.show = lambda **state: bus.publish("hands", **state)
    threading.Thread(target=hands.run, name="hands", daemon=True).start()


def _by_hand(brain, speaker, bus):
    """What a wave and a raised palm do. The function it gives returns a few words for the HUD, or "" if there was nothing to do."""
    from .nowplaying import now_playing

    paused = [-PAUSED_BY_HAND]

    def hush() -> bool:
        """Whether he was talking."""
        if getattr(brain, "aloud", None) and brain.aloud.on:
            brain.aloud.pause()  # "carry on" goes on from there
        speaking = getattr(speaker, "speaking", None)
        if speaking is None or not speaking.is_set():
            return False
        _hush(speaker)
        return True

    def wave() -> str:
        if brain.actions and brain.actions.last_moment.undo():
            return "Stopped the message"
        listening = getattr(bus, "mic", {}).get("mode") == "open"
        talking = hush()
        if talking or listening:
            _dismissed.set()
        kept_on = brain.actions.power.stop() if brain.actions else None  # the PC was seconds from shutting down
        cancelled = kept_on or brain.cancel_pending()  # to "Shall I send it?" a wave is a no
        if cancelled:
            brain.log.write("command", text="(a wave)", command="stop", local="cancelled a waiting question", reply=cancelled, source="hand")
            speaker.say(in_character(in_mac_words(cancelled)))
        panels = bool(brain.stage and (brain.stage.open or getattr(brain.stage, "sky", None) or getattr(getattr(brain.stage, "lyrics", None), "on", False)))
        if panels:
            brain.stage.hide()
        return "Dismissed" if talking or listening or cancelled or panels else ""

    def palm() -> str:
        if brain.actions and brain.actions.last_moment.undo():
            return "Stopped the message"
        if hush():
            return "Stopped talking"
        track, pc = now_playing(), getattr(brain.actions, "pc", None)
        if pc is None:
            return ""
        if track and track.playing:
            pc.media("play_pause")
            paused[0] = time.monotonic()
            return "Music paused"
        if track and time.monotonic() - paused[0] < PAUSED_BY_HAND:  # only what a palm paused: a stray hand never starts any
            pc.media("play_pause")
            paused[0] = -PAUSED_BY_HAND
            return "Music on"
        return ""

    def act(move: str) -> str:
        _last_request[0] = time.time()  # they are here: an alarm needn't sound again
        if getattr(brain, "show_off", None) and brain.show_off.on:
            brain.show_off.stop()
            return "Stopped the show"
        if getattr(brain, "wake_up", None):
            brain.wake_up.end()
        if brain.stop_screen():  # hands off the mouse, whichever it was
            return "Stopped"
        return wave() if move == "wave" else palm()
    return act


def _watch_health(brain, bus, announce):
    """Let him speak up when something is really wrong with the PC (health.py)."""
    health = getattr(brain.actions, "health", None)
    if health is None:
        return
    from .headsup import AWAY_AFTER, idle_seconds

    def say(text: str, card: dict | None = None):
        if corrections.quiet("pc"):
            return
        if card and brain.stage:
            brain.stage.put_up(**card)
        announce(text, why="about how the PC is doing", urgent=False)
    health.announce = say
    health.muted = lambda: getattr(bus, "muted", {}).get("voice", False)
    health.away = lambda: min(idle_seconds(), time.time() - _last_request[0]) > AWAY_AFTER
    health.playing = lambda: brain.gaming.playing if brain.gaming else None
    health.run()


def _watch_wifi(brain, speaker, bus, announce):
    """Let him say when something new joins the home Wi-Fi (wifi_devices.py), and hear whose it is."""
    wifi = getattr(brain, "wifi", None)
    if wifi is None:
        return
    from .wifi_devices import WHY

    def say(text: str, short: str):
        aloud = announce(text, why=WHY, urgent=False, short=short, keep=True)  # short: a device gives itself its name
        if aloud and not getattr(speaker, "last_interrupted", False):  # else he is being talked to already
            _offered.set()
    wifi.say, wifi.free = say, lambda: not _reserved(brain) and not _bad_moment(brain, bus, phone=True)
    wifi.hold = lambda: bool(brain.gaming and brain.gaming.playing)
    wifi.run()


def _watch_lights(brain, announce):
    """Let him say when the PC's lights didn't do as they were told (lights.py)."""
    lights = getattr(brain.actions, "lights", None)
    if lights:
        lights.announce = lambda text: announce(text, why="the lights didn't switch", lasts=600)
        lights.playing = lambda: brain.gaming.in_front if brain.gaming else None


def _bad_moment(brain, bus, phone: bool = False) -> bool:
    """Whether something he says by himself, and that can wait, should. phone: whether it may go to the user's phone. A WhatsApp message doesn't: that phone has WhatsApp."""
    from .headsup import AWAY_AFTER, idle_seconds

    if visiting(brain):
        return True
    a, lock = brain.actions, getattr(brain.stage, "lock", None)
    unheard = bool(getattr(bus, "muted", {}).get("voice", False) or min(idle_seconds(), time.time() - _last_request[0]) > AWAY_AFTER or (lock and lock.up))
    away = _to_phone(brain)
    return bool((unheard and not away if phone else unheard or away) or _busy.locked() or bus.state in ("booting", "listening", "transcribing", "routing", "thinking", "speaking")
                or (a.awaiting() and not a.pending.parked) or brain.quizzing() or (brain.dictation and brain.dictation.on)
                or (brain.focus and brain.focus.phase == "work") or _still_asking(brain))


def _watch_messages(brain, speaker, bus, announce):
    """Let him speak up when someone the user picked writes on WhatsApp (alerts.py) or by email (mail_alerts.py), and hear the reply."""
    chats, mail = getattr(getattr(brain.actions, "messages", None), "chats", None), getattr(brain.actions, "mail_alerts", None)
    watching = [w for w in (getattr(chats, "alerts", None), mail) if w is not None]
    if not watching:
        return
    from .headsup import _new_outlook

    def say(text: str, why: str, **phone):
        aloud = announce(text, why=why, **phone)
        if aloud and not getattr(speaker, "last_interrupted", False):  # else he is being talked to already
            _offered.set()
        return not _shutdown.is_set()  # else it wasn't said, or not all of it
    if mail is not None:
        mail.may_start = lambda: bool(getattr(mail.outlook, "mail", None)) or not _new_outlook()  # starting Outlook would open that one's window
    for alerts in watching:
        if alerts is mail:
            short = f"An email you were waiting for is here, {brain.cfg.raw.get('user_name', 'sir')}. Open me to see who it's from."
            alerts.say = lambda text, why: say(text, why, short=short, keep=True)
            alerts.quiet = lambda: _reserved(brain) or _bad_moment(brain, bus, phone=True)
        else:
            alerts.say = lambda text, why: say(text, why, here=True)
            alerts.quiet = lambda: _reserved(brain) or _bad_moment(brain, bus)
        alerts.playing = lambda: bool(brain.gaming and brain.gaming.playing)
        alerts.run()


def _watch_email_replies(brain, bus, announce):
    if watches := brain.chase_emails:
        watches.quiet = lambda: (_reserved(brain) or _shared_screen(brain) or (brain.gaming and brain.gaming.playing)
                                 or _bad_moment(brain, bus, phone=True))
        watches.say = lambda text: announce(text, why="a check for an email reply", urgent=False, keep=True,
                                            short="An update on an email you're waiting on. Open me for details.")
        watches.run()


def _watch_orders(brain, bus, announce):
    """Let him look for order emails, and speak up before a parcel comes or a subscription renews (orders.py)."""
    orders = brain.orders
    if orders is None:
        return
    playing = lambda: bool(brain.gaming and brain.gaming.playing)
    short = f"Something about your parcels or subscriptions, {brain.cfg.raw.get('user_name', 'sir')}. Open me to see it."
    orders.say = lambda text: announce(text, why="the user's parcels and subscriptions", urgent=False, short=short, keep=True)
    orders.quiet, orders.hold = lambda: playing() or _bad_moment(brain, bus, phone=True), playing
    if getattr(brain, "spending", None):
        brain.spending.tell = lambda text: announce(text, why="your receipts", here=True, urgent=False, sound=False, check=brain.spending._private)
    orders.run()


def _watch_run_out(brain, bus, announce):
    """Let him speak up before something of the user's runs out (run_out.py)."""
    it = getattr(brain, "run_out", None)
    if it is None:
        return
    playing = lambda: bool(brain.gaming and brain.gaming.playing)
    short = f"Something of yours runs out soon, {brain.cfg.raw.get('user_name', 'sir')}. Open me to see it."
    it.say = lambda text: announce(text, why="something of the user's runs out soon", urgent=False, short=short, keep=True)
    it.quiet = lambda: playing() or _bad_moment(brain, bus, phone=True)
    it.run()


def _watch_marks(brain, bus, announce):
    """Let him look on Toddle now and then, and say when a mark or feedback has arrived (marks.py)."""
    marks = getattr(brain, "marks", None)
    if marks is None:
        return
    playing = lambda: bool(brain.gaming and brain.gaming.playing)
    short = f"Something from your teachers is on Toddle, {brain.cfg.raw.get('user_name', 'sir')}. Open me to see it."
    marks.say = lambda text: announce(text, why="marks and feedback on the user's school work", urgent=False, short=short, keep=True)
    marks.quiet, marks.hold = lambda: playing() or _reserved(brain) or _bad_moment(brain, bus, phone=True), playing
    marks.run()


def _watch_reports(brain, bus, announce):
    """Let him say when something the user reported on GitHub is answered or fixed (reports.py)."""
    reports = getattr(brain, "reports", None)
    if reports is None:
        return
    reports.say = lambda text: announce(text, why="something the user reported on GitHub", urgent=False, keep=True)
    reports.quiet = lambda: bool(brain.gaming and brain.gaming.playing) or _bad_moment(brain, bus, phone=True)
    reports.run()


def _guard(brain, bus, announce):
    """Let him guard the computer (guard.py): what he says, what isn't somebody else's hand, and hearing the answer."""
    guard = getattr(brain, "guard", None)
    if not guard:
        return
    from .wake_up import monitor_on

    def say(text: str, listen: bool = False):
        _called_back(brain)
        announce(text, why="guarding the computer", here=True)
        if listen and guard.state == "asking":
            _offered.set()
    call, tracks = getattr(brain, "discord_call", None), getattr(brain, "hum_tracks", None)
    guard.say, guard.monitor_on = say, monitor_on
    guard.hears = lambda: not (bus.muted["mic"] or call and call.holds() or getattr(getattr(tracks, "mic", None), "aside", None))  # who has the microphone now
    guard.own = lambda: own_hand.lately() or brain.actions.screen.running.is_set()
    threading.Thread(target=guard.run, name="guard", daemon=True).start()


def _house_party(brain, announce):
    """Let the house party say what didn't join in, and turn the monitor on (house_party.py)."""
    house = getattr(brain, "house_party", None)
    if house:
        from .wake_up import monitor_on

        house.tell, house.monitor_on = lambda text: announce(text, why="the house party", lasts=600), monitor_on
        threading.Thread(target=house.mend, name="house party", daemon=True).start()


def _clean_slate(brain, announce):
    """Let him say how the clean slate went, and turn the monitor on for its fireworks (clean_slate.py)."""
    if getattr(brain, "clean_slate", None):
        from .wake_up import monitor_on

        brain.clean_slate.tell, brain.clean_slate.monitor_on = lambda text: announce(text, why="the clean slate", lasts=600), monitor_on


def _tune_games(brain, speaker, announce):
    """Let him say how a game runs once he has measured it, and hear the yes to what he would change (game_tuner.py)."""
    tuner = getattr(brain, "game_tuner", None)
    if not tuner:
        return

    def tell(text: str, yes=None, no=None, instead: str = ""):
        hands = brain.actions
        # Another question, or a draft that waits for its "send it", keeps its place, so that a yes goes where it was meant to.
        asks = bool(yes and hands and not hands.awaiting() and not brain.quizzing())
        if yes and not asks:
            text = instead
        aloud = announce(text, why="how the user's game runs", here=True, sound=False)
        if asks and aloud and not getattr(speaker, "last_interrupted", False) and not hands.awaiting():
            hands._ask(text, yes, about="game-tuner")
            hands.pending.refused = no
            _offered.set()
    tuner.tell = tell
    tuner.watch()


def _follow_match(brain, bus, announce):
    """Recheck at the microphone. A goal mustn't wait in the game's news or in a lesson's notes."""
    from . import welcome_back

    def say(line, current):
        def ready():
            a, lock = brain.actions, getattr(brain.stage, "lock", None)
            return current() and not (_shutdown.is_set() or bus.muted["voice"] or getattr(bus, "voice", False) or (lock and lock.up)
                or bus.state in ("booting", "listening", "transcribing", "routing", "thinking", "speaking")
                or (a and a.awaiting() and not a.pending.parked) or brain.quizzing() or (brain.dictation and brain.dictation.on)
                or (brain.focus and brain.focus.phase) or (brain.aloud and brain.aloud.on) or (brain.lessons and (brain.lessons.on or brain.lessons.quiet()))
                or (brain.gaming and brain.gaming.holding) or getattr(brain.stage, "party", False) or getattr(bus, "showcase", None)
                or _reserved(brain) or _still_asking(brain) or _to_phone(brain) or welcome_back.on_call())
        return announce(line, why="a football match", check=ready, sound=False, here=True, route="match")

    brain.match.say = say
    brain.match.publish = lambda **data: bus.publish("match", **data)
    brain.match.run()


def _watch_pages(brain, speaker, bus, announce):
    """Let him say when a price has dropped or tickets are on sale (page_watch.py), and hear "open it"."""
    pages = getattr(brain, "pages", None)
    if pages is None:
        return

    def say(text: str, why: str, short: str, urgent: bool):
        aloud = announce(text, why=why, short=short, urgent=urgent, keep=True)
        if aloud and not getattr(speaker, "last_interrupted", False):
            _offered.set()
    pages.say, pages.quiet, pages.away = say, lambda: _bad_moment(brain, bus, phone=True), lambda: _to_phone(brain)
    pages.playing = lambda: bool(brain.gaming and brain.gaming.playing)
    pages.run()


def _watch_screen(brain, bus, announce):
    """Let him say what came of a window he watches (on_watch.py), and take the mouse for it only when nobody needs it."""
    watch = getattr(brain, "on_watch", None)
    if watch is None:
        return
    short = f"Something about what I'm watching for you, {brain.cfg.raw.get('user_name', 'sir')}. Open me to see it."  # the rest was written by others
    watch.say = lambda text, why: announce(text, why=why, short=short, urgent=False, keep=True)
    watch.quiet = lambda: _bad_moment(brain, bus, phone=True)
    why = "something the user is waiting for, watched on the screen"

    def buzz(text: str, locked: str, lasts: int):
        """Urgent: a match can't wait for the game to end, nor until they stop sharing their screen. Then he says only his own words of it."""
        share = _shared_screen(brain)
        with share.free_to_say() if share else nullcontext():
            announce(locked if share else text, why=why, short=locked, lasts=lasts, keep=True, buzz=True)
    watch.buzz = buzz
    phone = getattr(getattr(brain, "phone", None), "alerts", None)
    watch.buzzes = lambda: bool(phone and phone.ready())
    screen = getattr(brain.actions, "screen", None)
    watch.busy = lambda: bool(brain.gaming and brain.gaming.playing or brain.dictation and brain.dictation.on or screen and screen.running.is_set() or brain.actions and brain.actions.at_work)
    watch.run()


def _show_steps(brain, speaker, announce):
    """Let him say the next step by himself once the user has clicked the last one (show_how.py), and hear "I can't find it"."""
    showing = getattr(brain, "showing", None)
    if showing is None:
        return

    def say(text: str):
        aloud = announce(text, why="the next step of what the user asked to be shown", here=True)
        if aloud and showing.on and not getattr(speaker, "last_interrupted", False):
            _offered.set()
    showing.say = say


DRIVE_AHEAD = 75.0  # seconds of what he reads out that a car gets in advance: enough to go through a tunnel, and little to lose the place by


def _phone_answers(brain, voice, bus, transcribe=None, notes=None):
    """What is done with a request from the user's phone (phone.py): answer(text, None) or answer(None, audio)."""
    user, log = brain.cfg.raw.get("user_name", "sir"), brain.log

    between = getattr(brain, "between", None)

    def on_phone() -> bool:
        return bool(between and between.on and between.where == "phone")

    def say(text: str, heard: str = ""):
        text = in_character(text)
        if heard:
            bus.publish("heard", text=heard, source="phone")
        bus.publish("reply", text=text, model="instant", route="instant", seconds=0)
        voice.say(text)

    def interpret(audio):
        """One of two people has spoken, who talk through him by way of the phone (between.py)."""
        if not on_phone() or not between.still_here():  # it was said to the other person all the same, so it is no request
            if on_phone():
                between.stop("quiet")
            voice.send({"between": []})
            say(f"I've stopped interpreting, {user}. Ask me again to go on.")
            return
        try:
            turns = between.hear(audio)
        except Exception as e:
            print(f"[interpreting] couldn't make that out ({e.__class__.__name__}).")
            between.log(do="not heard", error=e.__class__.__name__)
            turns = []
        for_him = next((t for t in turns if t.told), None)
        if for_him and for_him.told == "stop":
            voice.send({"between": []})
            say(between.stop())
            return
        for t in turns:
            if not t.told:  # only to the page that asks: these words aren't kept (phone.tap)
                voice.send({"said": {"n": 0, "who": "you", "text": t.said}})
                between.translate([t])
                lines = between.lines([t])
                if lines:
                    voice.send({"said": {"n": 0, "who": "him", "text": " ".join(lines)}})
                    voice.say(lines, lambda _: None, between.pace)
        said = [t for t in turns if t.text]
        between.again = said or between.again
        if for_him:
            voice.say(between.answer(for_him.told), lambda _: None, between.pace)
        voice.send({"between": [s.code for s in between.sides]})  # listen on

    def answer(text: str | None, audio=None):
        if visiting(brain) or getattr(brain, "live_show", None) and brain.live_show.on:
            return  # no phone transcription, command or log in the room
        misheard = None
        if audio is not None and between and (on_phone() or getattr(voice, "two", False)):
            if _in_private(brain):
                return say("Interpreting is paused off the record.")
            return interpret(audio)
        if text is None:
            if transcribe is None:
                return say(f"I was started without my ears, {user}. Type it instead.")
            clock = Timer()
            private_audio = _in_private(brain)
            text = safe_request(brain, _taken_down(brain, transcribe, audio))
            if private_audio and not _in_private(brain):
                return
            if not text or _GRUNT.fullmatch(text.strip()):
                log.write("heard", text=text, source="phone", note="only a noise" if text else "nothing recognisable")
                for sent in (brain.photos, brain.sketches):
                    if sent:
                        sent.once_more()
                return say(pick(NOT_CAUGHT, user=user))
            if float(brain.cfg.raw.get("name_correction", 0.8) or 0) > 0:
                fixed = _put_right(text, audio, brain, transcribe, notes)
                text, misheard = fixed, text if fixed != text else None
            log.write("heard", text=for_log(text), misheard=for_log(misheard), source="phone", transcribe_s=clock())
        else:
            text = known_as.heard(text)
        text = _in_english(brain, text)
        from .given_files import shared_file

        if path := shared_file.get():
            from .phone_share import about

            # A private answer goes straight to this shortcut, like an interpretation. It isn't a new request.
            from .actions.yes_no import confirm_reply

            if confirm_reply(text, sending=True) in ("yes", "no"):
                return voice.send({"said": {"n": 0, "who": "him", "text": "Answer on the page that asked. Nothing approved."}})
            if not _busy.acquire(timeout=30):
                return voice.send({"said": {"n": 0, "who": "him", "text": "File saved. I'm still busy. Please ask again."}})
            try:
                with _floor(brain):
                    private = about(brain, text, path)
            finally:
                _busy.release()
            if private is not None:
                return voice.send({"said": {"n": 0, "who": "him", "text": shown(private)}})
        from .phone_outbox import REPEAT, matches, page_reply

        if page_reply.get() is not None and brain.actions and brain.actions.pending and not matches(brain.actions.pending):
            # Also cover spoken replies before "stop" or "no" can be taken as a command.
            if brain.settles(text) or brain.confirms(text):
                return voice.send({"said": {"n": 0, "who": "fault", "text": REPEAT}})
        command = brain.command(text, far=True)
        if command == "quit" and not brain.confirms(text):  # there would be no way to wake him from there
            log.write("command", text=text, command="quit", local="stayed on, as it came from the phone", source="phone")
            return say(f"Goodbye, {user}. I'll stay on, so you can reach me.", text)
        if on_phone() and command in ("stop", "end"):
            voice.send({"between": []})
            return say(between.stop(), text)
        voice.telling = lambda line: bus.publish("reply", text=line, model="instant", route="instant", seconds=0)
        try:
            if handle_command(command, text, brain, voice, bus, source="phone"):
                return None
        finally:
            voice.telling = None
        from .dictation import starts

        if not _in_private(brain) and brain.dictation and starts(text) is not None:
            return say(f"I can only take dictation at the computer, {user}.", text)
        _carefully(lambda: respond(brain, voice, text, bus, source="phone", misheard=misheard,
                                   received=getattr(voice, "requested_at", None)), brain, voice, bus)
        if between and between.where == "phone":
            hello = between.hello()
            if hello:
                voice.send({"said": {"n": 0, "who": "him", "text": " ".join(hello)}})
                voice.say(hello, lambda _: None)
            voice.send({"between": [s.code for s in between.sides] if between.on else []})
        if brain.aloud and brain.aloud.on and brain.aloud.on_phone:
            if voice.plays and brain.podcasts and brain.podcasts.on_page():
                return None  # the page plays the recording by itself, also with the phone locked (Phone.turn)
            if voice.driving:
                voice.ahead = min(voice.ahead, DRIVE_AHEAD)
                voice.send({"read": True})
            Narrator(brain.aloud, voice, brain.history, on_phone=True).run()
            if voice.gone:
                brain.aloud.pause()
    return answer


def _elsewhere(brain) -> bool:
    """Whether he has gone to another screen (follow.py)."""
    follow = getattr(brain, "follow", None)
    return bool(follow and follow.away)


def _called_back(brain):
    """They want him here, so they are here."""
    if _elsewhere(brain):
        brain.follow.back()


def _follow(brain, speaker, bus):
    """Let him go where the user goes (follow.py)."""
    follow, user = brain.follow, brain.cfg.raw.get("user_name", "sir")

    def greet():
        """He is on this screen again, or has come from the other computer: say so, and listen for what comes next."""
        with _busy, _floor(brain):
            if _shutdown.is_set() or follow.away:
                return
            speaker.say(in_character(f"Here, {user}. Do go on."))
            if not getattr(speaker, "last_interrupted", False):
                _offered.set()
    from .headsup import idle_seconds

    follow.idle = lambda: idle_seconds(float("inf"))
    follow.bus, follow.greet, follow.take_up = bus, greet, brain._take_up
    follow.log = lambda **what: brain.log.write("follow", **what)
    follow.talk = lambda: list(brain.history)
    follow.question = lambda: brain.actions.pending.question if brain.actions and brain.actions.awaiting() and not brain.actions.pending.parked else ""
    follow.card = lambda: brain.stage.card if brain.stage else None

    def look():  # nobody may ask him anything for hours
        while not _shutdown.wait(60):
            follow.look()
    threading.Thread(target=look, name="follow", daemon=True).start()


def _open_the_line(brain, speaker, bus, announce, transcribe=None, notes=None):
    """Let the user's own phone reach him, once one is connected."""
    from .phone import PhoneSpeaker

    phone, taps = brain.phone, getattr(bus, "taps", None)
    phone.record = getattr(brain, "record", None)
    phone.speaker = PhoneSpeaker(speaker)
    phone.episodes = getattr(brain, "podcasts", None)
    if brain.aloud:
        phone.car.unheard, off = brain.aloud.unheard, brain.aloud.silent
        brain.aloud.silent = lambda: "That takes my own voice, though, and Siri is speaking for me. Say use your own voice in the car, and then carry on." if brain.aloud.on_phone and phone.speaker.driving else \
            "That takes my own voice, though, and your watch only has Siri's. Ask me on your phone." if brain.aloud.on_phone and phone.speaker.wrist else off()
    if taps is None:
        return  # without the HUD there is nowhere to show the code
    phone.bus, phone.log, phone.can_hear, phone.stopped = bus, brain.log, transcribe is not None, lambda: _leave_phones(brain) or brain.stop_screen()
    phone.did, phone.needs, phone.photos, phone.sketches = brain.deeds.did, brain.needs, brain.photos, brain.sketches
    phone.vision, phone.scan = brain.vision, brain.scan
    phone.lessons = getattr(brain, "lessons", None)
    phone.can_start_lesson = lambda: not (brain.recordings.take or brain.quizzing() or brain.noting() or phone.between())
    phone.announce = lambda text: announce(text, why="the user's phone was connected", here=True)
    phone.pending = lambda: brain.actions.pending if brain.actions else None
    phone.answer = _phone_answers(brain, phone.speaker, bus, transcribe, notes)
    phone.alerts.left = lambda: _gone(brain)
    phone.alerts.on_it = brain.follow.kind
    between = getattr(brain, "between", None)
    if between:
        phone.between = lambda: [s.code for s in between.sides] if between.on and between.where == "phone" and between.still_here() else []
    phone.share.ears = transcribe
    phone.button.asks = lambda: _still_asking(brain) or bool(brain.actions and brain.actions.awaiting())
    phone.car.own_voice = lambda: bool((brain.cfg.raw.get("phone") or {}).get("car_voice", True))
    if getattr(brain, "settings", None):
        phone.car.set_voice = lambda own: brain.settings.change("phone.car_voice", own)
    brain.lay_table()
    _hand_over(brain, bus)
    taps.append(phone.tap)
    phone.start()


def _hand_over(brain, bus):
    """What the phone needs to know to work this computer's mouse and keyboard (phone_remote.py)."""
    remote = getattr(brain, "remote", None)
    if not remote:
        return
    from . import games
    from .guard import locked
    from .hud.overlay import Overlay

    guarded: dict[str, tuple[float, bool]] = {}

    def game() -> str:
        """The game being played, if an anti-cheat watches over it: made-up clicks can get someone banned."""
        name = (brain.gaming.playing if brain.gaming else games.front_game()) or ""
        if not name:
            return ""
        when, is_so = guarded.get(name, (float("-inf"), False))
        if time.monotonic() - when > 30:
            is_so = games.guarded(name)
            guarded[name] = time.monotonic(), is_so
        return name if is_so else ""

    def playing() -> str:
        panel = getattr(getattr(getattr(brain, "settings", None), "hud", None), "song", None)
        song = panel.shown() if hasattr(panel, "shown") else {}
        return " by ".join(x for x in (song.get("title"), song.get("artist")) if x)
    remote.bus, remote.log, remote.did, remote.game, remote.playing, remote.strip = bus, brain.log, brain.deeds.did, game, playing, Overlay()
    remote.locked = lambda: locked() is True or bool((lock := getattr(brain.stage, "lock", None)) and lock.up)


class _CarriedBack:
    """What he says when the user is at their other computer: nothing here, as it goes back there (other_computer.py)."""
    interruptible, far, computer = False, True, True

    def __init__(self):
        self.lines: list[str] = []

    def say(self, text, began=None, pace: float = 1.0):
        self.lines.append(text if isinstance(text, str) else " ".join(text))


class _Overheard:
    """The bus, noting the answers that go over it."""

    def __init__(self, bus):
        self._bus, self.answers = bus, []

    def __getattr__(self, name):
        return getattr(self._bus, name)

    def publish(self, event, **data):
        if event == "reply":
            self.answers.append(str(data.get("text") or ""))
        self._bus.publish(event, **data)


def _computer_answers(brain, bus):
    """What is done with a request from the user's other computer (other_computer.py): do(text) returns what to send back."""
    user, log = brain.cfg.raw.get("user_name", "sir"), brain.log

    def do(text: str) -> dict:
        if visiting(brain):
            return {"said": "Guest mode is on. Please ask again later.", "failed": True}
        voice, heard = _CarriedBack(), _Overheard(bus)
        before = brain.stage.card if brain.stage else None
        command = brain.command(text, far=True)
        if command == "quit" and not brain.confirms(text):  # there would be no way to wake him from there
            log.write("command", text=text, command="quit", local="stayed on, as it came from the other computer", source="computer")
            return {"said": f"I'll stay on here, {user}, so you can reach me."}
        if handle_command(command, text, brain, voice, heard, source="computer"):
            return {"said": voice.lines[-1] if voice.lines else f"Stopped, {user}."}
        from .dictation import starts

        if not _in_private(brain) and brain.dictation and starts(text) is not None:
            return {"said": f"I can only take dictation at that computer, {user}."}
        entry = _carefully(lambda: respond(brain, voice, text, heard, source="computer"), brain, voice, heard) or {"error": "it failed"}
        if brain.aloud and brain.aloud.on and entry.get("local") == "reading":
            brain.aloud.pause()
            return {"said": f"I can only read aloud at that computer, {user}. Ask me there, or have the file sent to you."}
        if entry.get("error"):
            return {"said": (voice.lines[-1] if voice.lines else failures.UNKNOWN).rstrip("."), "failed": True}
        out = {"said": heard.answers[-1] if heard.answers else voice.lines[-1] if voice.lines else ""}
        card = brain.stage.card if brain.stage else None
        if card and card is not before and card.get("kind") not in ("phone", "reading", "pictures", "video", "spending", "replay", "went_wrong") and card.get("key") != "remote":
            out["card"] = {"title": card["title"], "text": cut(card["text"], MAX_CARD), "private": bool(card.get("private"))}
        a = brain.actions
        out["asking"] = bool((a and a.awaiting() and not a.pending.parked) or out["said"].rstrip().endswith("?") or _still_asking(brain))
        if a and a.awaiting() and a.pending.mac_question and not a.pending.parked:
            out["mac_question"] = True
        if out.get("mac_question") and a.pending.leaving:
            leaving = a.pending.leaving()
            if leaving.app == "Messages":
                out["leaving"] = {"who": leaving.who, "words": leaving.words}
        out["private"] = "reply" in entry and entry["reply"] != out["said"]  # someone else's words, which are kept nowhere
        if out["private"] and not (a and a.awaiting()):
            out["asking"] = False  # a question mark inside a text isn't a question from Jarvis
        return out
    return do


def _work_together(brain, speaker, bus, announce):
    """Have the user's other computer do things, and do what it asks, once the two have been linked."""
    from .other_computer import make_other_computer

    other = make_other_computer(brain.cfg, getattr(brain, "shared", None))
    brain.use_other(other)
    if not other:
        return

    def busy() -> str:
        a = brain.actions
        if getattr(brain, "lessons", None) and brain.lessons.on:
            return "is listening to a lesson"
        if _interpreting(brain):
            return "is interpreting for two people there"
        if brain.quizzing():
            return f"is in the middle of a {'conversation to practise a language' if _practising(brain) else 'debate' if brain.debating() else 'quiz'}"
        if brain.dictation and brain.dictation.on:
            return "is taking dictation"
        if not other.asked_here() and ((a and a.awaiting() and not a.pending.parked) or _still_asking(brain)):
            return "is waiting for an answer from someone there"
        if not _busy.acquire(timeout=2):
            return "is busy with something else"
        _busy.release()
        return ""

    def hold() -> bool:
        a = brain.actions
        return bool(_busy.locked() or bus.state in ("listening", "transcribing", "routing", "thinking", "speaking") or (a and a.awaiting() and not a.pending.parked)
                    or brain.quizzing() or (brain.dictation and brain.dictation.on) or _still_asking(brain))

    def tell(text: str, card: dict | None = None):
        if card and brain.stage:
            brain.stage.put_up(**card)
        theirs = f"I've heard back from {other.them}. Open me to see what it says." if hidden(text) != text else ""  # someone else's words
        aloud = announce(text, why="what the user's other computer was asked to do", short=theirs, keep=True)
        if aloud and other.asking() and not getattr(speaker, "last_interrupted", False):
            _offered.set()

    def wait_line():
        if not brain.on_schedule:
            bus.publish("state", state="thinking")
            _speaking(brain, speaker).say(pick(FILLERS, user=brain.cfg.raw.get("user_name", "sir")))
    other.visiting = lambda: bool(visiting(brain))
    other.do, other.busy, other.hold, other.announce, other.wait_line = _computer_answers(brain, bus), busy, lambda: other.visiting() or hold(), tell, wait_line
    other.spoken = lambda: brain.history[-1] if brain.history else None
    other.stopped = brain.stop_screen
    other.log = lambda **what: brain.log.write("other_computer", **what)
    other.start()


def _interpreting(brain) -> bool:
    """Whether two people in the room are talking through him (between.py)."""
    between = getattr(brain, "between", None)
    return bool(between and between.here())


def _still_asking(brain) -> bool:
    """Whether the next thing the user says is probably an answer: a note's words, a yes to a plugin, a date for an IA.
    What he starts by himself waits, as it would be taken for that answer, or get it."""
    plugins, notes, repeats = (getattr(brain, k, None) for k in ("plugins", "my_notes", "repeats"))
    habits, podcasts = getattr(brain, "habits", None), getattr(brain, "podcasts", None)
    if (heard := getattr(brain, "what_heard", None)) and heard.asking():
        return True  # a private “What did you say?” need not appear in the history
    asked = bool(brain.history) and shown(brain.history.last()).rstrip().endswith("?") and time.time() - max(_last_request[0], _last_phone[0]) < 75
    other = getattr(brain, "other", None)
    lessons, showing = getattr(brain, "lessons", None), getattr(brain, "showing", None)
    waking = getattr(brain, "wake_up", None)  # and nothing talks over the sunrise
    return bool(asked or (waking and waking.on) or (lessons and lessons.on) or _interpreting(brain) or (showing and showing.on) or (other and other.asking()) or ((legion := getattr(brain, "legion", None)) and legion.waiting) or (plugins and plugins.asking_leave()) or (notes and notes.waiting) or (repeats and repeats.waiting()) or (habits and habits.waiting()) or (podcasts and podcasts.waiting()))


def _free(brain, bus, playing: bool = False) -> bool:
    """Whether he may start something by himself now: nothing is going on, and nobody is waiting for anything. playing: a game may be."""
    a = brain.actions
    return not (_busy.locked() or _shutdown.is_set() or _shared_screen(brain) or (getattr(brain, "show_off", None) and brain.show_off.covered) or bus.state in ("booting", "listening", "transcribing", "routing", "thinking", "speaking")
                or (a and a.awaiting() and not a.pending.parked) or brain.quizzing() or (brain.dictation and brain.dictation.on)
                or (not playing and brain.gaming and brain.gaming.playing) or _still_asking(brain))


def _keep_projects(brain, speaker, announce):
    """Say when a project's screen or a preview is ready, and renew the kept screens now and then (project_room.py)."""
    room = getattr(brain, "room", None)
    if room is None:
        return

    def tell(text: str, **how):
        announce(text, **how)
        if text.rstrip().endswith("?") and not getattr(speaker, "last_interrupted", False):  # "Shall I have it built?"
            _offered.set()

    def run():
        while not _shutdown.wait(60):
            try:
                room.look()
            except Exception as e:
                print(f"[projects] {e.__class__.__name__}: {e}")
    room.announce = tell
    room.last_request = lambda: _last_request[0]
    room.playing = lambda: brain.services.pacing.active("Claude") or bool(brain.gaming and brain.gaming.playing)
    threading.Thread(target=run, name="projects", daemon=True).start()


def _run_week(brain, speaker, bus, announce):
    """Keep count of what is played and handed in, and show the user their week when it is time (week.py)."""
    week = getattr(brain, "week", None)
    if week is None:
        return
    from .headsup import AWAY_AFTER, idle_seconds
    from .week import LOOK_EVERY

    def turn():
        week.look()
        day = week.due()
        if day is None or corrections.quiet("week") or not _free(brain, bus) or min(idle_seconds(), time.time() - _last_request[0]) > AWAY_AFTER or _to_phone(brain):
            return
        if getattr(getattr(getattr(brain, "stage", None), "lock", None), "up", False) or (brain.aloud and brain.aloud.on):
            return
        film = week.make(ending=day)
        with _floor(brain), _busy:
            seen = _show_week(brain, film, speaker, bus)
            if seen:
                week.done(day)
                brain.history.append(("(showing the user their week, as every week)", film["said"]))
                bus.publish("reply", text=film["said"], model="instant", route="instant", seconds=0)
                bus.publish("state", state="idle")
                brain.log.write("week", shown=True, by_itself=True, scenes=[s["kind"] for s in film["scenes"]])
        if not seen and not getattr(bus, "muted", {}).get("voice", False):
            week.done(day)
            announce(week.offer(), why="it is time for the user's week in thirty seconds", urgent=False, here=True)
            if not getattr(speaker, "last_interrupted", False):  # else he is being talked to already
                _offered.set()

    def run():
        if week.diary.new and brain.log.enabled:
            week.diary.look_back(brain.log.folder)
        while not _shutdown.is_set():
            try:
                turn()
            except Exception as e:
                print(f"[week] {e.__class__.__name__}: {e}")
            _shutdown.wait(LOOK_EVERY)
        week.diary.save()
    threading.Thread(target=run, name="week", daemon=True).start()


def _wake_like_a_film(brain, bus, announce):
    """Take the alarms that are to be like in the films (wake_up.py)."""
    wake = getattr(brain, "wake_up", None)
    if wake is None:
        return
    from .headsup import idle_seconds
    from .wake_up import monitor_on

    phone = getattr(getattr(brain, "phone", None), "alerts", None)
    stage, lessons = getattr(brain, "stage", None), getattr(brain, "lessons", None)

    def wake_screen():
        at_it = min(idle_seconds(), time.time() - _last_request[0]) < 120  # up already: nothing is put in front of what they are doing
        monitor_on()
        if at_it or stage is None or getattr(getattr(stage, "lock", None), "up", False):
            return
        if not bus.watched() and brain.own_sound:
            brain.own_sound.show()  # his window was closed: it opens again, and finds the sunrise under way
        else:
            stage.window("front")

    def not_now() -> str:
        if getattr(brain, "live_show", None) and brain.live_show.prompter.speech is not None:
            return "a speech"
        return "a game" if brain.gaming and brain.gaming.playing else "a lesson" if lessons and lessons.quiet() else ""

    def to_phone(due):
        if phone and phone.takes():
            phone.send(in_mac_words(f"It's {due.strftime('%I:%M %p').lstrip('0')}, {wake.user}. This is your alarm."))
    wake.say = lambda text, sound: announce(text, why="waking the user, as they asked", here=True, sound=sound)
    wake.usual = lambda text: announce(text, alarm=True)
    wake.show = lambda **data: bus.publish("wake", **data)
    wake.wake_screen, wake.not_now, wake.to_phone = wake_screen, not_now, to_phone
    wake.last_request = lambda: max(_last_request[0], _last_phone[0])
    # With a visitor there it is an ordinary, anonymous alarm: the film would show the user's day, and the show keeps it off the screen.
    takes = lambda what, due: not brain.show_off.covered and not _shared_screen(brain) and wake.takes(what, due)
    if brain.reminders:
        brain.reminders.film = takes
    if getattr(brain, "repeats", None):
        brain.repeats.film = takes
    threading.Thread(target=wake.run, name="wake-up", daemon=True).start()


def _run_repeats(brain, speaker, bus, announce):
    """Do the jobs the user has set to repeat as they come due (repeats.py), each as a request of theirs."""
    repeats = getattr(brain, "repeats", None)
    if repeats is None:
        return
    from .headsup import AWAY_AFTER, idle_seconds

    def do(what: str, lead: str) -> dict | None:
        entry = _carefully(lambda: respond(brain, speaker, what, bus, source="schedule", lead=lead), brain, speaker, bus)
        read_on(brain)
        return entry

    def asking():
        a = brain.actions
        return a.pending if a.awaiting() and a.pending.sending else None

    def listen():
        if not getattr(speaker, "last_interrupted", False):  # else he is being talked to already
            _offered.set()
    repeats.do, repeats.free, repeats.asking, repeats.listen = do, lambda: _free(brain, bus), asking, listen
    repeats.say = lambda text, alarm: announce(text, alarm=alarm, why="a repeating job")
    repeats.remind = lambda text: announce(text, reminder=True, why="a repeating job")
    repeats.away = lambda: min(idle_seconds(), time.time() - _last_request[0]) > AWAY_AFTER or _to_phone(brain)
    threading.Thread(target=repeats.run, name="repeats", daemon=True).start()


def _run_one_jobs(brain, speaker, bus, announce):
    """Do the jobs the user has set for one later time (one_job.py). At night, and while they are away, without a sound."""
    jobs = getattr(brain, "one_jobs", None)
    if jobs is None:
        return
    from .headsup import AWAY_AFTER, idle_seconds
    from .voice_out import SilentSpeaker

    def do(what: str, lead: str, quiet: bool) -> dict | None:
        by, on = (SilentSpeaker(), NullBus()) if quiet else (speaker, bus)
        entry = _carefully(lambda: respond(brain, by, what, on, source="schedule", lead=clean_for_speech(shown(lead))), brain, by, on)
        if not quiet:
            read_on(brain)
        elif getattr(brain, "aloud", None) and brain.aloud.on:
            brain.aloud.pause()  # reading out would be heard
        return entry

    def asking():
        a = brain.actions
        return a.pending if a.awaiting() and a.pending.sending else None

    def say(text: str, card: dict | None):
        if card and brain.stage:
            brain.stage.put_up(**card)
        announce(text, why="a job the user had set for a time", urgent=False, keep=True)

    def listen():
        if not getattr(speaker, "last_interrupted", False):  # else he is being talked to already
            _offered.set()
    jobs.do, jobs.say, jobs.asking, jobs.listen = do, say, asking, listen
    jobs.offer = lambda text, install: announce(text, why="a job the user had set for a time", here=True,
                                              check=lambda: not (brain.actions.awaiting() or _still_asking(brain) or _to_phone(brain)) and install())
    jobs.free, jobs.clear = lambda: _free(brain, bus), lambda: _may_offer(brain, bus)
    jobs.away = lambda: min(idle_seconds(), time.time() - _last_request[0]) > AWAY_AFTER or _to_phone(brain)
    threading.Thread(target=jobs.run, name="one jobs", daemon=True).start()


def _react(brain, bus, announce):
    """Do what the user wants done when something happens (reactions.py). What it is goes to the jobs for later, which wait for a good moment."""
    reactions = getattr(brain, "reactions", None)
    if reactions is None:
        return
    from .actions.power import DOES, KIND
    from .conversation import hidden
    from .reminders import Reminder

    short = f"Something you had me wait for has happened, {brain.cfg.raw.get('user_name', 'sir')}. Open me to see what."

    def power(what: str, lead: str):
        said = brain.actions.power.due(Reminder(datetime.now().isoformat(), KIND, DOES[what]))
        announce(f"{lead} {said}", why="the user wanted the PC off once something had happened")
    jobs = brain.one_jobs
    jobs.power, jobs.playing = power, lambda: bool(brain.gaming and brain.gaming.playing) and _free(brain, bus, playing=True)
    reactions.say = lambda text: announce(text, why="something the user was waiting for has happened", short=short if hidden(text) != text else "", urgent=False, keep=True)
    reactions.quiet = lambda: _reserved(brain) or _bad_moment(brain, bus, phone=True)
    reactions.log = lambda **what: brain.log.write("waiting_for", **what)
    reactions.attach()
    reactions.run()


def _send_later(brain, speaker, bus, announce):
    """Send the messages the user has set to go at a later time, and ask about any that didn't (later.py)."""
    later = getattr(brain, "later", None)
    if later is None:
        return
    from .headsup import AWAY_AFTER, idle_seconds

    def free() -> bool:
        lock = getattr(brain.stage, "lock", None)  # not in front of whoever is there: it is read out with its words
        return _free(brain, bus) and not (getattr(bus, "muted", {}).get("voice", False) or (lock and lock.up) or (brain.aloud and brain.aloud.on))

    def listen():
        if not getattr(speaker, "last_interrupted", False):  # else he is being talked to already
            _offered.set()
    later.free, later.listen = free, listen
    later.tell = lambda text: announce(text, why="a message the user had set to go later", urgent=False)
    later.reached = lambda: _to_phone(brain)
    later.away = lambda: min(idle_seconds(), time.time() - _last_request[0]) > AWAY_AFTER or later.reached()
    later.reserved = lambda: _reserved(brain)
    threading.Thread(target=later.run, name="later", daemon=True).start()


def _may_offer(brain, bus) -> bool:
    """Whether he may offer something now that nobody asked for: he is heard here, and disturbs nothing."""
    lock = getattr(brain.stage, "lock", None)
    return _free(brain, bus) and not (getattr(bus, "muted", {}).get("voice", False) or (lock and lock.up) or (brain.focus and brain.focus.phase == "work")
                                      or (brain.aloud and brain.aloud.on) or _to_phone(brain))


def _remind_of_updates(brain, speaker, bus, announce):
    """Let him say now and then that there is a newer version of him, and update at a yes (update_reminders.py)."""
    reminders = getattr(brain, "update_reminders", None)
    if reminders is None:
        return
    from .headsup import AWAY_AFTER, idle_seconds

    def free() -> bool:
        # A draft that waits for its "send it" would lose its place to this question.
        return _may_offer(brain, bus) and not brain.actions.awaiting() and not _reserved(brain) and \
            min(idle_seconds(), time.time() - _last_request[0]) < AWAY_AFTER

    def say(text: str, card: dict, version: str):
        brain.log.write("version", reminded=version)
        if brain.stage:
            brain.stage.put_up(**card)
        aloud = announce(text, why="there is a newer version of him", urgent=False, here=True)
        if aloud and not getattr(speaker, "last_interrupted", False):  # else he is being talked to already
            brain.actions._ask(text, lambda: brain.actions.updates.answer("update")[0])
            brain.actions.pending.refused = reminders.refused
            _offered.set()
    reminders.free, reminders.say = free, say
    threading.Thread(target=reminders.run, name="updates", daemon=True).start()


def _warn_of_no_copy(brain, speaker, bus, announce):
    """Let him say that a file has no second copy, and offer to keep one (backups.py)."""
    from .headsup import AWAY_AFTER, idle_seconds

    def offer(text: str, ask) -> bool:
        aloud = announce(text, why="files without a second copy", urgent=False, here=True, check=still)
        if aloud and ask and still() and not getattr(speaker, "last_interrupted", False):  # else he is being talked to already
            ask()
            _offered.set()
        return aloud

    def still() -> bool:
        return not (brain.actions.awaiting() or brain.quizzing() or _still_asking(brain) or (brain.dictation and brain.dictation.on))
    if brain.actions:
        brain.backups.free = lambda: _may_offer(brain, bus) and not brain.actions.awaiting() and not _reserved(brain) and min(idle_seconds(), time.time() - _last_request[0]) < AWAY_AFTER
        brain.backups.offer = offer


def _reach_friends(brain, speaker, bus, announce):
    """Let friends' Jarvises be asked and ask (friend_talk.py), and have him bring up what comes from them."""
    talk = getattr(brain, "friend_talk", None)
    if talk is None:
        return
    from .headsup import AWAY_AFTER, idle_seconds

    def still() -> bool:
        """Once it is his turn to speak: a question the user has only just got keeps its place."""
        return not (brain.actions.awaiting() or brain.quizzing() or _still_asking(brain) or (brain.dictation and brain.dictation.on))

    def say(text: str, ask) -> bool:
        aloud = announce(text, why="from a friend's Jarvis", urgent=False, here=True, check=still)
        if aloud and ask and still() and not getattr(speaker, "last_interrupted", False):  # else he is being talked to already
            ask()
            _offered.set()
        return aloud
    # Only to someone who is there: a question said to an empty room would count as asked.
    talk.free = lambda: _may_offer(brain, bus) and not brain.actions.awaiting() and not _reserved(brain) and min(idle_seconds(), time.time() - _last_request[0]) < AWAY_AFTER
    talk.say = say
    talk.friends.log = lambda **what: brain.log.write("friends", **what)
    talk.start()
    if brain.friend_beam:
        brain.friend_beam.start()
    if brain.watch_together:
        brain.watch_together.start()
    if brain.walkie:
        brain.walkie.start()


def _hands_free(brain, bus, announce):
    """Let whoever the user picked talk to him on WhatsApp (hands_free.py), and have him bring up what needs the user's yes."""
    hands = getattr(brain.actions, "hands_free", None) if brain.actions else None
    if hands is None:
        return
    from .headsup import AWAY_AFTER, idle_seconds
    phone = getattr(getattr(brain, "phone", None), "alerts", None)

    def still() -> bool:
        return not (brain.actions.awaiting() or brain.quizzing() or _still_asking(brain) or (brain.dictation and brain.dictation.on))

    def say(ask, text: str) -> bool:
        aloud = announce(text, why="hands-free on WhatsApp", urgent=False, here=True, final=lambda: ask() if still() else None)
        if aloud:
            _offered.set()
        return aloud
    there = lambda: min(idle_seconds(), time.time() - _last_request[0]) < AWAY_AFTER  # noqa: E731
    hands.free = lambda: not visiting(brain) and still() and _may_offer(brain, bus) and not brain.actions.awaiting() and not _reserved(brain) and there()
    hands.away = lambda: bool(visiting(brain) or not there()) and bool(phone and phone.takes())
    hands.buzz = lambda text: announce(text, why="hands-free on WhatsApp", urgent=False)
    hands.say = say
    hands.run()


def _together(brain) -> bool:
    """Whether the user is at something with him that needs neither mouse nor keyboard, so that the computer only looks left alone:
    a film with subtitles, a video with a friend, talking to one, a house party, a language being practised, or a talk."""
    house = getattr(brain, "house_party", None)
    room = getattr(getattr(brain, "watch_together", None), "room", None)
    if room and room.state == "on" or getattr(getattr(brain, "walkie", None), "on", False):
        return True
    return any(it and it.on for it in (getattr(brain, k, None) for k in ("subtitles", "partner", "coach", "mind_maps"))) or \
        bool(house and house.on and brain.stage and brain.stage.party)  # Escape takes it off this screen, and the rest of it may go on for days


def _only_the_owner(brain) -> bool:
    """Whether he guards the computer, so that nothing said or typed there counts until he knows whose it is."""
    guard = getattr(brain, "guard", None)
    return bool(guard and guard.guarding)


def _guarding(brain) -> bool:
    """While he guards the computer nothing of his own may move on it, or he would take it for somebody's hand."""
    guard = getattr(brain, "guard", None)
    return bool(guard and guard.on)


def _put_himself_right(brain, speaker, bus, announce):
    """Let him work on his own errors while nobody is there, and say when he has a fix (fixes.py)."""
    fixes = getattr(brain, "fixes", None)
    if fixes is None:
        return
    from .headsup import AWAY_AFTER, idle_seconds
    from .wake_up import plugged_in

    idle = lambda: min(idle_seconds(), time.time() - max(_last_request[0], _last_phone[0]))

    def engaged() -> bool:
        others = (getattr(brain, k, None) for k in ("errands", "research", "legion", "skills", "plugins", "lessons", "recording_notes", "video_captions", "changes", "vault_maker", "maker", "gadgets", "podcasts", "palaces", "workshop", "replays", "reels", "deals", "new_pc", "scam_check", "self_test", "game_server", "discord_call"))
        return _busy.locked() or _together(brain) or _guarding(brain) or bool(getattr(brain, "apps", None) and brain.apps.busy) or bool(getattr(brain, "mods", None) and brain.mods.busy) or bool(brain.gaming and brain.gaming.playing) or any(j.busy() for j in others if j)

    def still() -> bool:
        return not (brain.actions.awaiting() or brain.quizzing() or _still_asking(brain) or (brain.dictation and brain.dictation.on))

    def say(text: str, card: dict | None, yes, no):
        brain.log.write("fix", said=text)
        if card and brain.stage:
            brain.stage.put_up(**card)
        aloud = announce(text, why="he worked on an error of his own", urgent=False, here=True, check=still)
        if yes and aloud and still() and not getattr(speaker, "last_interrupted", False):  # else he is being talked to already
            brain.actions._ask(text, yes)
            brain.actions.pending.refused = no
            _offered.set()
        return bool(aloud)
    fixes.idle, fixes.engaged, fixes.plugged, fixes.say = idle, engaged, plugged_in, say
    # A draft that waits for its "send it" would lose its place to this question.
    fixes.free = lambda: _may_offer(brain, bus) and not brain.actions.awaiting() and not _reserved(brain) and min(idle_seconds(), time.time() - _last_request[0]) < AWAY_AFTER  # not when only the phone was used
    before = threading.excepthook

    def unseen(args):  # an error that ends one of his threads is in no log
        if _in_private(brain):
            brain.log.write("crash")
            return
        if isinstance(args.exc_value, Exception):
            fixes.went_wrong(args.exc_value)
        before(args)
    threading.excepthook = unseen
    fixes.watch(20)


def _watch_record(brain, bus, announce):
    from .off_record import STARTED

    record = brain.record
    record.bind(bus)

    def watch():
        # No marker file, even after a crash. Say the starting state at every boot.
        if (brain.cfg.raw.get("off_record") or {}).get("announce_start", True):
            print(STARTED)
            announce(STARTED, why="starting privacy status", sound=False, here=True, private=True)
        while not _shutdown.wait(1):
            if record.on or record.question:
                with record.lock:
                    if said := record.expire():
                        print(said)
                        announce(said, why="off the record ended", sound=False, here=True, private=True)
    threading.Thread(target=watch, name="off the record", daemon=True).start()


def _spot_habits(brain, speaker, bus, announce):
    """Let him notice what the user does again and again, and offer to do it (habits.py)."""
    habits = getattr(brain, "habits", None)
    if habits is None:
        return
    from .headsup import AWAY_AFTER, idle_seconds

    def say(text: str) -> bool:
        aloud = announce(text, why="a habit of the user's he noticed", urgent=False, here=True)
        if aloud and not getattr(speaker, "last_interrupted", False):  # else he is being talked to already
            _offered.set()
        return aloud
    habits.say, habits.free = say, lambda: _may_offer(brain, bus)
    habits.here = lambda: min(idle_seconds(), time.time() - _last_request[0]) < AWAY_AFTER
    threading.Thread(target=habits.run, name="habits", daemon=True, args=(lambda: getattr(brain, "whats_open", None),)).start()


def _share_memory(brain):
    """Keep what he knows the same on the user's two computers, if they have set that up (shared.py)."""
    from .headsup import idle_seconds
    from .shared import make_shared

    shared = make_shared(brain.cfg)
    brain.share(shared, brain.headsup)
    if shared:
        _shared[0] = shared
        shared.lock = _busy
        shared.used = lambda: time.time() - min(idle_seconds(), time.time() - _last_request[0])
        shared.phone = lambda: bool(brain.phone and brain.phone.alerts.ready())
        shared.start()


def _watch_open(brain):
    """Note what is being worked on, for "where was I?" (whats_open.py). Not during a game, nor while nobody is there."""
    watch = getattr(brain, "whats_open", None)
    if watch is None or sys.platform not in ("win32", "darwin"):
        return
    from .headsup import idle_seconds
    from .whats_open import AWAY_SECONDS

    watch.away = lambda: bool(visiting(brain) or idle_seconds() > AWAY_SECONDS)
    watch.playing = lambda: bool(brain.gaming and brain.gaming.playing)
    threading.Thread(target=watch.run, name="whats open", daemon=True).start()


def _watch_copied(brain):
    """Notice what the user copies, to paste it again later (copied.py)."""
    if getattr(brain, "copied", None):
        brain.copied.private = lambda: _in_private(brain)
        brain.copied.visiting = lambda: bool(visiting(brain))
        threading.Thread(target=brain.copied.run, name="copied", daemon=True).start()


def _keep_screen(brain, bus, announce=None):
    """Keep the last hour of the screen, if the user has that on (rewind.py), and have it seen for as long as it is."""
    rewind = getattr(brain, "rewind", None)
    if rewind is None or not rewind.here:
        return
    from .headsup import idle_seconds
    from .whats_open import AWAY_SECONDS

    def covered():
        return bool(_in_private(brain) or getattr(brain, "live_show", None) and brain.live_show.on
                    or _shared_screen(brain) or getattr(brain.stage, "presenting", False) or getattr(brain.stage, "shared", False)
                    or getattr(getattr(brain, "memory", None), "paused", False) or getattr(getattr(brain, "whats_open", None), "off", False)
                    or getattr(getattr(brain, "guard", None), "guarding", False) or getattr(getattr(brain, "remote", None), "on", False)
                    or getattr(getattr(brain, "show_off", None), "covered", False))

    def changed(**what):
        bus.publish("rewind", **what)
        bus.publish("settings")

    rewind.busy = lambda: bool(brain.gaming and brain.gaming.playing) or bool((lock := getattr(brain.stage, "lock", None)) and lock.up) or idle_seconds(AWAY_SECONDS + 1) > AWAY_SECONDS
    rewind.covered = covered
    rewind.stage = brain.stage
    rewind.changed = changed
    if announce:
        rewind.tell = lambda line: announce(line, why="screen rewind", here=True, sound=False)
    rewind.begin()


def _cover_screen(brain, announce):
    """Keep things private while the user shares their screen (screen_share.py), also if they were when he closed."""
    share = getattr(brain, "screen_share", None)
    if share:
        share.say = lambda text: announce(text, why="sharing the screen", here=True, sound=False)
        share.busy = _busy.locked
        share.begin()


def _tell_jobs(brain, bus, announce, speaker=None):
    """Let him say when some research (research.py), one of the user's skills or plugins (skills.py, plugins.py) is done."""
    from .headsup import AWAY_AFTER, idle_seconds

    def say(text: str, card: dict | None, job, final=None):
        if visiting(brain):
            return False
        what = job.NOUN
        recording = card and card.get("key") == "recording_notes"
        if recording or card and card.get("kind") == "call_notes":
            # Both offers require a visible, unchanged local card and a fresh answer.
            runner = brain.recording_notes.runner if recording else brain.lessons.runner
            subject = "recording notes" if recording else "call notes"
            about = "recording reminders" if recording else "call dates"
            spoken = text if recording else hidden(text, "")
            pending = runner and runner.pending
            if not pending or pending.about != about or not text.endswith(pending.question):
                if brain.stage:
                    brain.stage.put_up(**card)
                announce(spoken, why=f"your {subject}", here=True, urgent=False)
                return
            pending.message_source = "local", float("inf")  # no yes during the announcement
            try:
                stage = brain.stage
                if not stage:
                    announce(f"Your {subject} are ready. Say {'show' if recording else 'open'} my {subject}.", why=f"your {subject}", here=True, urgent=False)
                    return
                if stage.presenting or stage.shared or runner._locked():
                    return
                stage.put_up(**card)
                reviewed = stage.card
                if not reviewed or reviewed.get("key") != card.get("key") or reviewed.get("kind") != card.get("kind"):
                    return

                def visible():
                    return (brain.stage is stage and stage.card is reviewed and "card" in stage.open
                            and not stage.presenting and not stage.shared)

                if (announce(spoken, why=f"your {subject}", here=True, urgent=False)
                        and not getattr(speaker, "last_interrupted", False) and visible() and runner.pending is pending):
                    add = pending.run
                    pending.run = lambda: add() if visible() else f"The {subject} are no longer on screen."
                    pending.message_source = "local", time.monotonic()
                    _offered.set()
            finally:
                if runner.pending is pending and pending.message_source[1] == float("inf"):
                    runner._drop_pending()
            return
        if card and brain.stage:
            brain.stage.put_up(**card)
        if what in ("recording notes", "video captions"):  # failures without a card stay local too
            announce(text, why=what, here=True, urgent=False)
            return
        if card and card.get("key") == "reference_check":
            announce(text, why="a reference check", urgent=False, here=True)
            return
        def question():
            # A job can quote a file or somebody else's words in its question.
            return unkept(line) if (line := final()) else None

        untrusted = any(job is getattr(brain, k, None) for k in ("errands", "skills", "plugins"))
        said = announce(text, why=f"news of {what} the user asked for", urgent=False, keep=True, untrusted=untrusted, **({"final": question} if final else {}))
        if said and card and card.get("kind") == "replay" and not getattr(speaker, "last_interrupted", False):
            _offered.set()  # "yes" is heard without his name
        return said

    def hold(job) -> bool:
        """A plugin's "Shall I let it?" just after "Shall I send it?" would leave a yes meant for one to the other, and
        kept as news until a game ends, it would be asked when nothing waits for the answer any more."""
        a, dictation, gaming = (getattr(brain, k, None) for k in ("actions", "dictation", "gaming"))
        if getattr(brain, "lessons", None) and brain.lessons.on or _interpreting(brain):
            return True
        if visiting(brain):
            return True
        if job is getattr(brain, "lessons", None) and any(j.get("dates") and not j["told"] for j in job.jobs):
            if _to_phone(brain) or _shared_screen(brain) or gaming and gaming.holding or _still_asking(brain):
                return True
        if job is not getattr(brain, "errands", None) and any(j["state"] == "asking" and not j.get("told") for j in job.jobs) and _to_phone(brain):
            return True  # a question waits until they are back: it is only open for a moment, and may need the display
        if gaming and gaming.holding and any(j.get("permit") for j in job.jobs):
            return True
        if any(j.get("permit") for j in job.jobs) and _still_asking(brain):
            return True
        if job is getattr(brain, "errands", None) and getattr(getattr(brain, "threads", None), "asking", False):
            return True  # "Which one shall I stop?": a no to that mustn't be one to "Shall I send it?"
        return bool(_busy.locked() or (a and a.awaiting() and not a.pending.parked) or (getattr(brain, "quiz", None) and brain.quizzing()) or (dictation and dictation.on))
    if tracks := getattr(brain, "hum_tracks", None):
        def track_ready(text, card=None):
            if card and brain.stage:
                brain.stage.put_up(**card)
            if announce(text, why="your hummed track", here=True, sound=False):
                _offered.set()
        tracks.tell = track_ready
    if getattr(brain, "voice_recording", None):
        brain.voice_recording.tell = lambda text: announce(text, why="the voice the user recorded", here=True, sound=False)
    if getattr(brain, "file_jobs", None):
        brain.file_jobs.announce = lambda text: announce(text, why=_FILE_NEWS, urgent=False, keep=True)  # it has no queue to go back to

        def comparison(text, fallback, current, ask):
            runner, pending = brain.actions, None

            def install():
                # The announcer holds the conversation lock here. A question that
                # arrived while the copy was being made always goes first.
                nonlocal pending
                if (not current() or runner.awaiting() or brain.quizzing() or _still_asking(brain)
                        or brain.dictation and brain.dictation.on or _to_phone(brain)):
                    return False
                ask()
                pending = runner.pending
                if pending:
                    pending.message_source = "local", float("inf")
                return bool(pending)

            heard = False
            try:
                heard = announce(text, why="a cleaned recording", here=True, check=install)
            finally:
                if pending and runner.pending is pending:
                    if heard and current() and not getattr(speaker, "last_interrupted", False):
                        pending.message_source = "local", time.monotonic()
                        _offered.set()
                    else:
                        runner._drop_pending()
            if not heard:
                announce(fallback, why="a cleaned recording", here=True, aside=True, urgent=False)

        if edits := getattr(brain.file_jobs, "edits", None):
            edits.cleanup.announce = comparison
            edits.collages.announce = lambda text: announce(text, why="a photo collage", here=True, sound=False)
    for job in (getattr(brain, k, None) for k in ("errands", "research", "legion", "skills", "plugins", "lessons", "recording_notes", "video_captions", "changes", "vault_maker", "maker", "workshop", "gadgets", "podcasts", "palaces", "replays", "reels", "deals", "new_pc", "scam_check", "check_references")):
        if job:
            job.announce = lambda text, card=None, final=None, job=job: say(text, card, job, final)
            job.muted = lambda: getattr(bus, "muted", {}).get("voice", False) and not _to_phone(brain)
            job.away = lambda: min(idle_seconds(), time.time() - _last_request[0]) > AWAY_AFTER and not _to_phone(brain)
            job.hold = lambda job=job: _reserved(brain) or hold(job)
            if job is getattr(brain, "recording_notes", None) or job is getattr(brain, "video_captions", None):
                job.hold = lambda job=job: (_reserved(brain) or hold(job) or _to_phone(brain) or _shared_screen(brain)
                                            or _still_asking(brain) or brain.gaming and brain.gaming.holding)
            if job is getattr(brain, "errands", None):
                job.muted = lambda: False  # it is shown then, and nothing is heard: a job that is done, or that asks something, mustn't pass in silence
                job.log = lambda **what: brain.log.write("job_news", **what)
                job.on_phone = lambda: not visiting(brain) and _to_phone(brain)
            job.watch()


def _announce_screen(brain, speaker, bus):
    """Show that Jarvis is working when he uses the screen, and say so after a "yes"
    (which has no "on it" line of its own)."""
    screen = getattr(brain.actions, "screen", None)
    if screen is None:
        return

    def on_start(resuming: bool):
        bus.publish("state", state="thinking")
        if resuming:
            _speaking(brain, speaker).say(pick(GOING_AHEAD, user=brain.cfg.raw.get("user_name", "sir")))

    def on_wait():
        if brain.away_speaker is None:  # who asked from the phone isn't the one at the mouse. Said on the side, as Esc still has to stop him
            threading.Thread(target=_speaking(brain, speaker).say, args=(pick(WAITS_FOR_YOU, user=brain.cfg.raw.get("user_name", "sir")),), daemon=True).start()

    screen.on_start, screen.on_wait = on_start, on_wait


def _announce_sending(brain, speaker):
    """Have him say he is going ahead while a message goes to one of the user's Claude projects, which takes a few seconds."""
    if brain.projects:
        brain.projects.meanwhile = lambda: _busy.locked() and \
            _speaking(brain, speaker).say(pick(GOING_AHEAD, user=brain.cfg.raw.get("user_name", "sir")))


def _hotwords(name, notes, at_chess=lambda: False):
    """Names for speech recognition to listen out for: always Jarvis's own (name, or a function that gives it) and "HL"/"SL", then your notes', or chess moves during a game."""
    def hot() -> str:
        extra = CHESS_WORDS if at_chess() else notes.hotwords() if notes else None
        return ", ".join(w for w in (name() if callable(name) else name, HINTS, extra) if w)
    return hot


def _level_reporter(bus):
    """Send the microphone level to the HUD about ten times a second."""
    last = [0.0]

    def report(level: float):
        now = time.time()
        if now - last[0] >= 0.1:
            last[0] = now
            bus.publish("level", value=round(level, 3))
    return report


def _serve_typed_requests(hud, brain, speaker):
    """Typed on the HUD. Commands (goodbye, stop, that's all) are dealt with at once, even while
    an answer is being spoken; anything else waits its turn for a model."""
    work = queue.Queue()
    threading.Thread(target=_answer_typed, args=(work, hud, brain, speaker), daemon=True).start()
    while True:
        item = hud.requests.get()
        received = time.monotonic()  # before translation or waiting for an earlier request to finish
        if isinstance(item, Question):
            if (guest := visiting(brain)) and guest.visit == item.visit:
                work.put((item.text, time.time(), None, speaker, received, False))
            continue
        req = item if isinstance(item, quick_ask.Request) else None
        if visiting(brain):
            if req:
                hud.quick.failed(req, "Guest mode is on.")
            continue  # only tagged questions belong to this visit, never an earlier owner request
        if req and (not hud.quick.released(req) or not hud.quick.accepts(req)):
            hud.quick.failed(req, "I couldn't safely take that request. Try again.")
            continue
        queued = False
        with req.here() if req else nullcontext():
            try:
                voice = SilentSpeaker() if req and not req.speak else speaker
                text = brain.tongues.quickly(safe_request(brain, req.text if req else item))
                if visiting(brain) or received < getattr(getattr(brain, "guest", None), "changed", 0):
                    continue
                typed_at, source = time.time(), "quick" if req else "typed"
                if getattr(brain, "show_off", None) and brain.show_off.on:
                    brain.show_off.stop()
                    continue
                meant = brain.actions.last_moment.heard(text) if brain.actions else ""
                if meant:  # a message is about to go, and this is about that
                    hud.bus.publish("heard", text=text, source=source)
                    brain.log.write("command", text=text, command="last moment", local=meant, source=source)
                    if meant != "change":
                        continue
                command = brain.command(text)
                try:
                    if command == "stop" and voice is not speaker and getattr(speaker, "speaking", None) and speaker.speaking.is_set():
                        _hush(speaker)
                    if handle_command(command, text, brain, voice, hud.bus, source=source):
                        if command == "quit":
                            _stop_main(brain.log)
                            return
                        continue
                except Exception as e:
                    print(f"\n[error] {e.__class__.__name__}: {e}\n")
                    continue
                if _busy.locked() and brain.stage:  # "show me what you're doing" can't wait until it's done, nor can "mute yourself"
                    said, what = brain.always_allow.off_now(text), "always_allow"
                    if not said:
                        said, what = brain.mute_now(text), "own_sound"
                    if not said:
                        said, what = brain.stage.command(text), "display"
                    if said:
                        hud.bus.publish("heard", text=text, source=source)
                        if req:
                            hud.bus.publish("reply", text=said, model="instant", route="instant", seconds=0)
                        brain.log.write("command", text=text, command=what, reply=said, source=source)
                        continue
                work.put((text, typed_at, req, voice, received, _in_private(brain)))
                queued = True
            finally:
                if req and not queued:
                    hud.quick.done(req)


def _answer_typed(work, hud, brain, speaker):
    while True:
        text, typed_at, req, voice, received, private = work.get()
        if visiting(brain) or received < getattr(getattr(brain, "guest", None), "changed", 0):
            if req:
                hud.quick.failed(req, "That question has gone.")
            else:
                _guest_turn(brain, voice, text, hud.bus, "typed", received)
            continue
        if private and not _in_private(brain):
            if req:
                hud.quick.failed(req, "The hour off the record is up, so I left that. Ask again.")
            continue
        brain.always_allow.typed_at = typed_at
        if req and not hud.quick.accepts(req):
            hud.quick.failed(req, "That question has gone. Ask me afresh.")
            continue
        source = "quick" if req else "typed"
        with req.here() if req else nullcontext():
            try:
                keyboard = getattr(brain, "wrong_keyboard", None)
                if not req and not private and keyboard and (reading := keyboard.mistyped(text)):
                    with _floor(brain), _busy:
                        if question := keyboard.offer(reading):
                            reply = Reply(question, question, Decision("instant", "wrong keyboard"), "instant", details={"local": "wrong_keyboard"})
                            _deliver(reply, "instant", time.time(), voice, hud.bus, stage=brain.stage)
                            continue
                if brain.tongues.foreign(text):
                    text = _in_english(brain, text)
                    command = brain.command(text)
                    try:
                        done = handle_command(command, text, brain, voice, hud.bus, source=source)
                    except Exception as e:
                        print(f"\n[error] {e.__class__.__name__}: {e}\n")
                        continue
                    if done:
                        if command == "quit":
                            _stop_main(brain.log)
                            return
                        continue
                _carefully(lambda: respond(brain, voice, text, hud.bus, source=source, received=received), brain, voice, hud.bus)
                read_on(brain)
            finally:
                if req:
                    hud.quick.done(req)


def _tell_cut_off(brain, bus, announce, log):
    """After a crash: say that he is back, and what was cut off (cut_off.py). And keep an eye on what would be, next time."""
    doing = getattr(brain, "doing", None)
    if doing is None:
        return
    from .cut_off import LOOK_EVERY, WAITS, WAITS_FOR_NOTHING, going_on

    if doing.news:
        log.write("came_back", **{k: doing.fell[k] for k in ("code", "times", "stayed") if k in doing.fell}, cut_off=doing.cut_off)
        brain.failed = doing.again()

    def look():
        doing.look(going_on(brain))
        if not doing.news or doing.said or time.time() > until or _reserved(brain) or _bad_moment(brain, bus):
            return
        said = doing.tell(str(brain.cfg.raw.get("user_name", "sir")))
        doing.told(said)  # before it is said: if that is what ends him, he doesn't say it again
        if brain.stage:
            brain.stage.put_up(title="I'm back", text=said)
        brain.failed = doing.again() or brain.failed
        announce(said, why="he had stopped by himself", urgent=False, here=True)

    until = time.time() + (WAITS if doing.cut_off or doing.fell.get("stayed") else WAITS_FOR_NOTHING)

    def run():
        while not _shutdown.wait(LOOK_EVERY):
            try:
                look()
            except Exception as e:
                print(f"[cut off] {e.__class__.__name__}: {e}")
    threading.Thread(target=run, name="cut off", daemon=True).start()


def _watch_usage(brain, bus, announce):
    """Use the same quiet moments as the morning check. Other apps can run a plan down while Jarvis is idle."""
    from .services import REFRESH_SECONDS

    def run():
        while not _shutdown.wait(60):
            if not brain.services.pacing.active() or _reserved(brain) or _bad_moment(brain, bus) or brain.gaming and brain.gaming.playing:
                continue
            said = brain.services.notice()
            if said and not _shutdown.is_set():
                announce(unkept(said), why="how your plan is lasting", urgent=False, here=True, sound=False)
            if _shutdown.wait(REFRESH_SECONDS - 60):
                return
    threading.Thread(target=run, name="daily shares", daemon=True).start()


def _check_mornings(brain, bus, announce, log):
    """Let him see each morning whether what he relies on still works (morning_check.py)."""
    check = getattr(brain, "morning", None)
    if check is None:
        return
    playing = lambda: bool(brain.gaming and brain.gaming.playing)
    check.free = lambda: not (playing() or _busy.locked() or bus.state == "booting" or _shutdown.is_set())
    check.good_moment = lambda: not (playing() or _reserved(brain) or _bad_moment(brain, bus))

    def say(text: str):
        log.write("morning_check", broken=sorted(check.broken))
        announce(text, why="whether what he relies on still works", urgent=False, here=True)
    check.say = say
    threading.Thread(target=check.run, name="morning check", daemon=True).start()


def _try_himself_out(brain, bus, announce, log, speaker, ears):
    """Let him try out what he can do while nobody is there, and say what is broken (self_test.py)."""
    test = getattr(brain, "self_test", None)
    if test is None:
        return
    from .headsup import idle_seconds
    from .wake_up import plugged_in

    def engaged() -> bool:
        others = (getattr(brain, k, None) for k in ("errands", "research", "legion", "skills", "plugins", "lessons", "recording_notes", "video_captions", "changes", "fixes", "vault_maker", "maker", "gadgets", "podcasts", "palaces", "workshop", "replays", "discord_call", "reels", "deals", "new_pc", "scam_check", "game_server"))
        return _busy.locked() or _together(brain) or _guarding(brain) or bool(getattr(brain, "apps", None) and brain.apps.busy) or bool(getattr(brain, "mods", None) and brain.mods.busy) or bool(getattr(brain, "between", None) and brain.between.on) or bool(brain.lessons and brain.lessons.on) or bus.state == "booting" or _shutdown.is_set() or bool(brain.gaming and brain.gaming.playing) or any(j.busy() for j in others if j)

    def say(text: str, card: dict | None) -> bool:
        said = bool(announce(text, why="he tried himself out", urgent=False, here=True))
        if said and card and brain.stage:
            brain.stage.put_up(**card)
        return said
    hear, wakes = ears or (None, [])
    test.voice = {"speaker": speaker, "hear": hear, "wake": wakes[0].twin() if wakes else None}  # the voice loop takes its own out of that list
    test.idle, test.engaged, test.plugged, test.say = lambda: min(idle_seconds(), time.time() - max(_last_request[0], _last_phone[0])), engaged, plugged_in, say
    test.good_moment = lambda: not (bool(brain.gaming and brain.gaming.playing) or bool(getattr(getattr(brain, "show_off", None), "covered", False)) or _reserved(brain) or _bad_moment(brain, bus))
    test.log = lambda **what: log.write("self_test", **what)
    threading.Thread(target=test.run, name="self-test", daemon=True).start()


def _closed_on_purpose():
    """Nothing was cut off that the user doesn't know of."""
    from .cut_off import close_all

    close_all()


def _stop_main(log=None, grace: float = 4.0):
    """Typed "goodbye": stop the voice or text loop on the main thread, as a spoken one would.
    If the main thread is stuck waiting for keyboard input, leave anyway after `grace` seconds."""
    import _thread
    import os

    from .updates import mark

    _shutdown.set()
    _closed_on_purpose()
    _thread.interrupt_main()

    def force():
        time.sleep(grace)
        if log is not None:  # os._exit skips main()'s own session_end; a goodbye isn't a crash
            log.write("session_end", forced=True)
        mark("left")
        print("Goodbye.")
        own_chrome.let_go()
        if _shared[0]:
            _shared[0].close()  # or his other self would think he is still here
        os._exit(0)
    threading.Thread(target=force, daemon=True).start()


def _gone_in(seconds: float = 8.0):
    """He has been told to close: be gone by then, whatever is still going on. Python waits for every thread that isn't a
    daemon, and a download that had stalled once kept him there, silent but for the news he still had to tell."""
    import os

    from .updates import mark

    crashed = sys.exc_info()[0] is not None
    if not crashed:
        _closed_on_purpose()
    elif isinstance(sys.exc_info()[1], Exception):
        mark("crashed")
    if not supervisor.kept:  # in a test, or someone else's program
        return

    def force():
        time.sleep(seconds)
        if not crashed:
            mark("left")
        own_chrome.let_go()
        if _shared[0]:
            _shared[0].close()
        sys.stdout.flush()
        os._exit(int(crashed))
    threading.Thread(target=force, name="gone soon", daemon=True).start()


def _told_to_close(log, bus=None):
    """Closing the Terminal window he runs in, or ending him from outside, stops him as "goodbye" would, and the log
    says that it was that. Without this he is gone at once, which looks like a crash."""
    import signal

    told = []

    def stop(name: str):
        log.write("closing", why="his window was closed" if name == "SIGHUP" else "something ended him")
        if bus:
            bus.publish("state", state="offline", goodbye=True)  # his own screen is still there, and plays his end
        _stop_main(log)

    def close(number, _frame):
        # On another thread, and once: this may have cut into the log being written, and would wait for that for ever.
        if not told:
            told.append(number)
            threading.Thread(target=stop, args=(signal.Signals(number).name,), daemon=True).start()
    for name in ("SIGHUP", "SIGTERM"):  # Windows has no SIGHUP
        if hasattr(signal, name):
            signal.signal(getattr(signal, name), close)
    if sys.platform == "win32":
        _when_the_window_closes(stop)


def _when_the_window_closes(stop, kernel=None, hold: float = 10.0):
    """On Windows, which has no signal for it. stop(name) is run once, as for a signal. kernel: kernel32, for the tests."""
    import ctypes

    why = {2: "SIGHUP", 5: "SIGTERM", 6: "SIGTERM"}  # the window, signing out, the PC shutting down
    told = []

    def handler(kind: int) -> bool:
        if kind not in why:
            return False  # Ctrl+C is Python's own
        if not told:
            told.append(kind)
            stop(why[kind])
        time.sleep(hold)  # he is gone the moment this returns, and Windows waits about 5 seconds for it
        return True
    made = getattr(ctypes, "WINFUNCTYPE", ctypes.CFUNCTYPE)(ctypes.c_int, ctypes.c_uint32)(handler)
    _when_the_window_closes.kept = made  # Windows calls it later, so it mustn't be cleaned up
    (kernel or ctypes.WinDLL("kernel32", use_last_error=True)).SetConsoleCtrlHandler(made, True)


def _any_set(*events):
    """One event that is set when any of `events` is (None entries are skipped)."""
    events = [e for e in events if e is not None]
    if len(events) == 1:
        return events[0]

    class AnyEvent:
        def is_set(self):
            return any(e.is_set() for e in events)
    return AnyEvent()


def make_context(weather, notes=None):
    def context() -> str:
        from .weather import spoken_summary

        now = datetime.now().strftime("%A %d %B %Y, %H:%M")
        facts = f"The local date and time is {now}."
        if weather:
            summary = spoken_summary(weather.latest())
            if summary:
                facts += f" Current weather: {summary}"
        text = notes.text() if notes else ""
        if text:
            facts += ("\n\nThe user's own notes (who people are, and how their names are spelt; "
                      "use these spellings):\n" + text)
        return facts
    return context


def main(argv=None):
    try:
        with unreadable.collecting():
            return _start(argv)
    except unreadable.CannotKeep as e:
        sys.exit(str(e))


def _start(argv):
    parser = argparse.ArgumentParser(description="Voice assistant that routes requests to ChatGPT models via Codex.")
    parser.add_argument("--config", help="path to config.yaml")
    parser.add_argument("--mode", choices=["wakeword", "push_to_talk", "text"],
                        help="override voice.input_mode from the config")
    parser.add_argument("--mute", action="store_true", help="don't speak replies")
    parser.add_argument("--no-hud", action="store_true", help="don't open the on-screen HUD")
    parser.add_argument("--route-only", metavar="TEXT", help="show which route a request would take, then exit")
    parser.add_argument("--check", action="store_true", help="load everything to see that this version works, then exit")
    parser.add_argument("--setup", action="store_true", help="go through the first-run setup (again)")
    args = parser.parse_args(argv)
    certificates.use_this_computers()  # before anything asks the internet something: urllib keeps the first way it is given

    try:
        cfg = load_config(args.config)
    except (ValueError, OSError) as e:
        sys.exit(str(e))
    if args.check:
        from .updates import check

        check()
        print("Everything loads.")
        return
    if not (args.config or args.route_only):
        from .carried import carry

        if carry(cfg.path(cfg.codex.get("workspace", "./workspace"))):  # what config.yaml no longer says by itself
            cfg = load_config()
    # The log starts first, so a failure while loading the voice, speech recognition or HUD is kept.
    log = make_log(cfg)
    from . import welcome

    welcomed = not args.route_only and welcome.needed(cfg, args.setup)
    if welcomed:
        from .updates import mark
        from .welcome import flow

        mark("started")  # an update that opens it has worked
        try:
            if not flow.run(cfg, returning=supervisor.returning):
                mark("left")
                return
        except OSError as e:  # his port is taken: he is running already
            log.write("startup_failed", error=f"setup: {e}")
            sys.exit(f"The setup couldn't open ({e}). If Jarvis is running already, close him first.")
        cfg = load_config(args.config)
    missing = _nothing_to_ask(cfg)
    if missing:
        log.write("startup_failed", error=missing)
        sys.exit(missing)
    try:
        if not args.route_only:
            unreadable.check_workspace(cfg.path(cfg.codex.get("workspace", "./workspace")))
        _run(args, cfg, log, welcomed)
    except unreadable.CannotKeep:
        raise
    except Exception as e:
        log.error("crash", e, where="main")
        raise
    from .updates import mark

    mark("left")


def _nothing_to_ask(cfg) -> str:
    """What to say if neither ChatGPT nor Claude can be asked from this computer, else ""."""
    claude = _claude_installed(cfg)
    if not cfg.codex.get("enabled", True):
        return "" if claude else "ChatGPT is switched off in the settings and Claude Code isn't installed, so there is nobody to ask."
    try:
        find_codex(cfg.codex.get("command", "codex"))
    except CodexError as e:
        if not claude:
            return str(e)
        print(f"{e}\nCarrying on with Claude only.")
    return ""


def _claude_installed(cfg) -> bool:
    from .claude_backend import find_claude

    try:
        return bool(cfg.claude.get("enabled") and find_claude(cfg.claude.get("command", "claude")))
    except CodexError:
        return False


def _run(args, cfg, log, welcomed=False):
    """welcomed: straight from the first-run setup, whose page is open and turns into his display."""
    why = known_as.trouble(cfg.raw.get("known_as") or "Jarvis")
    if why:
        print(f"He can't be called {cfg.raw['known_as']} ({why}), so he is Jarvis.")
    known_as.use("Jarvis" if why else cfg.raw.get("known_as") or "Jarvis")

    hud_cfg = cfg.raw.get("hud") or {}
    weather = None
    if hud_cfg.get("weather", True):
        from .weather import WeatherService

        weather = WeatherService(str(hud_cfg.get("city", "") or ""),
                                 "fahrenheit" if str(hud_cfg.get("units", "")).lower().startswith("f") else "celsius")
    speed = cfg.raw.get("speed") or {}
    cache = None
    if float(speed.get("cache_hours", 24) or 0) > 0:
        from .cache import ResponseCache

        cache = ResponseCache(cfg.path(cfg.codex.get("workspace", "./workspace")) / ".jarvis_cache.json",
                              ttl_hours=float(speed.get("cache_hours", 24)))
    from .notes import Notes

    notes = Notes(cfg.path(cfg.raw.get("notes_file", "./notes.md")), template=cfg.path("./notes.example.md"))
    from .focus import make_focus
    from .reminders import Reminders

    reminders = Reminders(cfg.path(cfg.codex.get("workspace", "./workspace")) / ".jarvis_reminders.json",
                          user=cfg.raw.get("user_name", "sir"))
    brain = Brain(cfg, context=make_context(weather, notes), weather=weather, cache=cache, notes=notes, log=log,
                  reminders=reminders, focus=make_focus(cfg, reminders))
    if not args.route_only:
        brain.warm()  # start Codex and Claude now, while speech recognition loads, not on the first question

    if args.route_only:
        if visiting(brain):
            print("Guest mode is on.")
            return
        d = brain.route(args.route_only)
        brain.services.refresh()
        r = brain.chosen(d)
        print(f"{r.name}: {r.model} ({r.effort}) because {d.reason}")
        brain.services.close()
        return

    mode = args.mode or cfg.voice.get("input_mode", "wakeword")
    sound_devices.follow(cfg)  # the microphone and the speaker the user chose for him
    sound_devices.hears = mode != "text"
    threading.Thread(target=sound_devices.run, args=(_shutdown,), name="sound devices", daemon=True).start()
    voice = _meanwhile(lambda: SilentSpeaker() if args.mute else make_speaker(cfg.voice, cfg.path))
    ears = None if mode == "text" else _load_ears(brain, mode, notes)
    speaker = brain.settings.speaker = voice()
    if hasattr(speaker, "use_recorded"):
        from .recorded_voice import NAME as RECORDED

        speaker.use_recorded(brain.recorded_voice, brain.style.voice == RECORDED)
        # What is like the user's own voice isn't played to a room of others, nor where only their voice gets in.
        speaker.not_recorded = lambda: _guarding(brain) or bool(brain.stage and brain.stage.presenting)
    brain.settings.can_restart = lambda: supervisor.restarts
    if brain.cast.on and hasattr(speaker, "become"):
        speaker.become(brain.cast.voice)  # someone else is there from the start
    speaker.manner = brain.moods.manner
    _other_voices(brain, speaker)
    bus = NullBus()
    if hud_cfg.get("enabled", True) and not args.no_hud:
        from .hud import Hud, HudSpeaker

        hud = Hud(cfg, weather, int(hud_cfg.get("port", 7777)))
        hud.brain = brain
        if visiting(brain):
            brain.stage = hud.stage
            brain.guest.curtain()  # even the first connection, before the server starts
        hud.can_call = mode == "wakeword"
        hud.bus.publish("character", who=brain.cast.who, own=brain.cast.own_picture)
        hud.can_mute = {"voice": not isinstance(speaker, SilentSpeaker), "mic": mode != "text"}
        try:
            # Back after a crash: a page that is still open finds him by itself, and none may pop up over whatever they are doing.
            quietly = supervisor.fell or (supervisor.with_computer and not (cfg.raw.get("always") or {}).get("window", False))
            show_window = hud_cfg.get("open_window", True) and not quietly
            hud.start(open_window=show_window, returning=supervisor.returning or welcomed or quietly, quiet_app=not show_window)
            bus = hud.bus
            hud.pick = lambda route: brain.services.choose(route)[0]
            from .welcome import afterwards

            left = afterwards(cfg)
            if left:
                brain.just_set_up = lambda: _welcome(brain, speaker, bus, left, hud.requests.put)
            speaker = HudSpeaker(speaker, bus)
            brain.known.show = hud.show_known
            brain.needs.events = hud.today
            brain.show_on(hud.stage)
            if brain.screen_share:
                brain.screen_share.begin()  # before he says or shows anything: they may have been sharing when he closed
            brain.settings.hud, brain.settings.changed = hud, lambda: bus.publish("settings")
            _float(hud, brain)
            if IS_MAC:
                _put_up_banners(hud, brain)
            if sys.platform == "win32" and not os.environ.get("JARVIS_CHECK_SAYS"):
                from .hud.quick_windows import start
                start(hud.quick, _shutdown)
            brain.use_own_sound(OwnSound(bus, cfg.raw.get("user_name", "sir"), hud.can_mute, show=hud.reopen,
                                         far=lambda: bool(brain.away_speaker)))
            threading.Thread(target=_serve_typed_requests, args=(hud, brain, speaker), daemon=True).start()
        except OSError as e:
            print(f"HUD couldn't start ({e}). Carrying on without it.")

    if visiting(brain) and isinstance(bus, NullBus):
        # A headless restart mustn't turn the unfiltered local voice back on.
        speaker = SilentSpeaker()
    if brain.aloud:
        brain.narrator = Narrator(brain.aloud, speaker, brain.history)
        silent = isinstance(voice(), SilentSpeaker)
        brain.aloud.voice = lambda: brain.phone.speaker.heard() if brain.aloud.on_phone else not silent and not getattr(bus, "muted", {}).get("voice", False)
    if brain.podcasts:
        inner = voice()
        brain.podcasts.voice = getattr(inner, "inner", inner)
        brain.podcasts.wait = lambda: bool(brain.gaming and brain.gaming.playing)
        brain.podcasts.on_phone = lambda: bool(brain.phone and brain.phone.phones)
    _brief_aloud(brain, speaker, bus)
    _announce_screen(brain, speaker, bus)

    def ready(finish, about):
        # Something slow has finished. Arm its question only when it can be said.
        _after_show(brain)
        with _floor(brain), _busy:
            said = finish()
            if said and not _shutdown.is_set():
                brain.history.append((f"(about {about})", said))
                reply = Reply(said, clean_for_speech(said), Decision("instant", f"about {about}"), "instant")
                if notes := _banners(brain):
                    notes.finished(said)
                _deliver(reply, "instant", time.time(), _speaking(brain, speaker), bus, stage=brain.stage)
    brain.downloads.ready = lambda finish: ready(finish, "Downloads")
    if brain.apps:
        brain.apps.ready = lambda finish: ready(finish, "your apps")
    if brain.game_server:
        brain.game_server.ready = lambda finish: ready(finish, "a Minecraft server")
    if brain.wifi:
        brain.wifi.ready = lambda finish: ready(finish, "your Wi-Fi")
    if brain.mods:
        brain.mods.ready = lambda finish: ready(finish, "mods for your games")
    brain.screenshots.start(lambda line: ready(lambda: line, "your screenshots"))
    brain.photo_finder.ready = lambda finish: ready(finish, "your photos")
    brain.double_photos.jobs.ready = brain.photo_finder.ready
    brain.double_files.jobs.ready = lambda finish: ready(finish, "duplicate files")
    brain.versions.start(lambda finish: ready(finish, "file versions"))
    brain.compare_documents.ready = lambda finish: ready(finish, "document comparison")
    brain.same_letter.ready = lambda finish: ready(finish, "your letters")
    brain.compare_folders.ready = lambda finish: ready(finish, "folder comparison")
    brain.backups.start(lambda finish: ready(finish, "backups"))
    if brain.inbox:
        brain.inbox.ready = lambda finish: ready(finish, "the inbox")
    _announce_sending(brain, speaker)
    announce = announcer(brain, speaker, bus)
    if problem := unreadable.notice():
        announce(unkept(problem), why="reading saved files", here=True)
    if brain.settings.hud:
        notice = lambda line: announce(line, why="the Mac menu bar", here=True, sound=False, urgent=False)
        threading.Thread(target=app_icon.refresh, args=(cfg.path(cfg.codex.get("workspace", "./workspace")), notice), name="icon", daemon=True).start()
    if brain.voice_sender and (notice := brain.voice_sender.recover()):
        announce(notice, why="an interrupted voice recording", here=True, sound=False)
    if brain.print_jobs:
        brain.print_jobs.announce = lambda text: announce(text, why="your print job", here=True, sound=False, aside=True)
    _watch_internet(brain, speaker, bus, announce)
    brain.recordings.changed = lambda **state: bus.publish("recording", **state)
    brain.recordings.announce = lambda text: announce(text, why="a screen recording", here=True)
    from .headsup import make_headsup

    brain.headsup = make_headsup(cfg, brain, muted=lambda: getattr(bus, "muted", {}).get("voice", False),
                                 last_request=lambda: _last_request[0], phone=lambda: _to_phone(brain))
    _share_memory(brain)  # before anything that is due is said
    brain.gaming = make_gaming(cfg)
    brain.welcome_back.run(brain, bus, announce, requests=lambda: (_last_request[0], _last_phone[0]), free=lambda: _free(brain, bus), shutdown=_shutdown)
    threading.Thread(target=reminders.run, args=(announce,), daemon=True).start()
    if brain.headsup:
        brain.headsup.run(announce)
    if brain.leaving:
        brain.leaving.run(announce)
    if brain.focus:
        threading.Thread(target=brain.focus.run, daemon=True, args=(
            lambda text: announce(text, why="a game is open during a study session"),)).start()
    if brain.projects:
        brain.projects.announce = lambda text: announce(unkept(text), why="one of the user's Claude projects answered",
                                                        urgent=False)
        brain.projects.look_for_links()  # for what he couldn't send before he was closed
    _keep_projects(brain, speaker, announce)
    if brain.gaming:
        brain.gaming.say = lambda text: announce(text, why="news kept while the user was playing a game")
        brain.gaming.watch(lambda game: (bus.publish("game", on=bool(game), name=game or ""),
                                         log.write("game_mode", on=bool(game), game=game)))
        _caption_games(brain, bus, cfg)
        if brain.clips:
            brain.gaming.watch(brain.clips.game)
            atexit.register(brain.clips.close)
        if getattr(brain, "replays", None):
            brain.gaming.watch(brain.replays.on_game)
        if getattr(brain, "reels", None):
            brain.gaming.watch(brain.reels.on_game)
        if getattr(brain, "new_pc", None):
            brain.gaming.watch(brain.new_pc.on_game)
        threading.Thread(target=brain.gaming.run, daemon=True).start()
    if not isinstance(bus, NullBus):  # both can be switched on and off while he runs, and do nothing while they are off
        from .music_pulse import MusicPulse

        if IS_MAC:
            from .mac import hearing

            if hearing.supported():
                hud.stage.dance = False
                hud.stage.mac_music = hearing.Music(hud.stage, busy=lambda: bool(brain.gaming and brain.gaming.playing),
                                                    away=lambda: brain._from_elsewhere() or brain.perhaps_not_me or brain.always_allow.standing_in,
                                                    tell=lambda text: announce(text, why="hearing Spotify", here=True))
        else:
            still = lambda: not hud.stage.dance
            pulse = MusicPulse(bus, still=still, busy=lambda: still() and not hud.stage.song or bool(brain.gaming and brain.gaming.playing))
            threading.Thread(target=pulse.run, name="music", daemon=True).start()
        from .song_panel import SongPanel

        hud.song = SongPanel(bus, busy=lambda: not (hud.stage.song or hud.stage.party) or bool(brain.gaming and brain.gaming.playing),
                             party=lambda: hud.stage.party)
        from .lyrics import Lyrics

        hud.stage.lyrics = Lyrics(bus, hud.song, game=lambda: bool(brain.gaming and brain.gaming.playing))
        atexit.register(hud.song.stop.set)
        threading.Thread(target=hud.song.run, name="song", daemon=True).start()
    from .headsup import AWAY_AFTER, idle_seconds

    brain.needs.hold = lambda: bool(brain.gaming and brain.gaming.playing) or min(idle_seconds(), time.time() - max(_last_request[0], _last_phone[0])) > AWAY_AFTER
    _watch_hands(brain, speaker, bus, announce, cfg)
    _watch_health(brain, bus, announce)
    _watch_wifi(brain, speaker, bus, announce)
    if brain.changed:
        brain.changed.run()
    _watch_lights(brain, announce)
    _house_party(brain, announce)
    _clean_slate(brain, announce)
    _tune_games(brain, speaker, announce)
    _guard(brain, bus, announce)
    _listen_in(brain, speaker, bus)
    _catch_lines(brain, speaker, bus, announce, ears[0] if ears else None)
    _subtitle(brain, speaker, bus, announce)
    _hear_the_room(brain, speaker, bus, announce)
    _interpret_for_two(brain, speaker, bus, announce, ears[0] if ears else None)
    _come_into_calls(brain, speaker, bus, announce, ears)
    _carry_voices(brain, speaker, bus, announce, ears)
    if getattr(brain, "one_jobs", None):
        brain.one_jobs.attach()  # before any queue begins on what is for later
    brain.always_allow.changed = lambda on: bus.publish("always_allow", on=on)
    if getattr(brain, "recording_notes", None) and ears:
        brain.recording_notes.hear = getattr(ears[0], "recording", None)
    if getattr(brain, "video_captions", None) and ears:
        brain.video_captions.hear = getattr(ears[0], "caption_words", None)
    _tell_jobs(brain, bus, announce, speaker)
    _be_shown(brain, bus, announce)
    _watch_messages(brain, speaker, bus, announce)
    _watch_email_replies(brain, bus, announce)
    _watch_orders(brain, bus, announce)
    _watch_run_out(brain, bus, announce)
    _watch_marks(brain, bus, announce)
    _watch_pages(brain, speaker, bus, announce)
    _follow_match(brain, bus, announce)
    _watch_screen(brain, bus, announce)
    _watch_reports(brain, bus, announce)
    _show_steps(brain, speaker, announce)
    from . import walk_voice

    walk_voice.attach(brain, bus, announce, _shutdown)
    _prepare_briefings(brain, log)
    _run_week(brain, speaker, bus, announce)
    _wake_like_a_film(brain, bus, announce)
    _run_repeats(brain, speaker, bus, announce)
    _run_one_jobs(brain, speaker, bus, announce)
    _react(brain, bus, announce)
    _send_later(brain, speaker, bus, announce)
    _watch_open(brain)
    _watch_copied(brain)
    _keep_screen(brain, bus, announce)
    _cover_screen(brain, announce)
    _spot_habits(brain, speaker, bus, announce)
    _remind_of_updates(brain, speaker, bus, announce)
    _warn_of_no_copy(brain, speaker, bus, announce)
    _reach_friends(brain, speaker, bus, announce)
    _hands_free(brain, bus, announce)
    _put_himself_right(brain, speaker, bus, announce)
    _tell_cut_off(brain, bus, announce, log)
    _check_mornings(brain, bus, announce, log)
    _watch_usage(brain, bus, announce)
    _try_himself_out(brain, bus, announce, log, speaker, ears)
    _work_together(brain, speaker, bus, announce)
    _follow(brain, speaker, bus)
    if brain.phone:
        _open_the_line(brain, speaker, bus, announce, ears[0] if ears else None, notes)
    if brain.memory:
        threading.Thread(target=brain.memory.run, daemon=True, args=(
            lambda: _last_request[0], lambda: brain.services.defer("memory") or _busy.locked() or bool(brain.gaming and brain.gaming.playing))).start()
    if brain.taste:
        threading.Thread(target=brain.taste.run, name="taste", daemon=True, args=(
            lambda: _last_request[0], lambda: brain.services.defer("taste") or _busy.locked() or bool(brain.gaming and brain.gaming.playing))).start()
    if getattr(brain, "diary", None):
        threading.Thread(target=brain.diary.run, name="diary", daemon=True, args=(
            lambda: max(_last_request[0], _last_phone[0]), lambda: brain.services.defer("diary") or _busy.locked() or bool(brain.gaming and brain.gaming.playing), _shutdown)).start()
    if getattr(brain, "file_answers", None):
        brain.file_answers.start()
    if brain.vault:  # read what is new in the user's notes, now and every half an hour
        brain.vault.library.keep_fresh(hold=lambda: bool(brain.gaming and brain.gaming.playing))
    if log.enabled:
        print(f"Debug log on: {log.folder}")
    from .updates import running

    _told_to_close(log, bus)
    if IS_MAC and mode == "wakeword" and not isinstance(bus, NullBus):  # else the keyboard is how he is used
        from .mac.terminal import hide_soon

        hide_soon()
    previous_session(log, brain.doing.fell if brain.doing else {})
    _watch_record(brain, bus, announce)
    log.write("session_start", version=running(), mode=mode, mute=args.mute, hud=not isinstance(bus, NullBus),
              routes={r.name: f"{r.model} {r.effort}{' fast' if r.fast else ''}" for r in cfg.routes.values()},
              claude={r.name: f"{r.claude_model} {r.claude_effort}, prefer {r.prefer}" for r in cfg.routes.values()
                      if r.claude_model} if brain.services.claude else {},
              router=f"{cfg.router.get('mode', 'hybrid')} {cfg.router.get('model', '')}",
              whisper=f"{cfg.voice.get('whisper_model', '')} {cfg.voice.get('whisper_device', '')}",
              tts=cfg.voice.get("tts_engine", ""))
    try:
        if mode == "text":
            bus.publish("state", state="standby")
            bus.publish("mic", mode="off", why="typing mode")
            run_text(brain, speaker, bus)
        else:
            run_voice(brain, speaker, mode, bus, notes, ears, announce)
    finally:
        log.write("session_end")
        _shutdown.set()  # nothing more is said
        if hasattr(speaker, "close"):
            speaker.close()
        _gone_in()
        if getattr(brain.stage, "mac_music", None):
            brain.stage.mac_music.switch(False)
        brain.recordings.close()
        if brain.file_jobs:
            brain.file_jobs.edits.close()
        if brain.whats_open:
            brain.whats_open.close()
        alerts = getattr(getattr(getattr(brain.actions, "messages", None), "chats", None), "alerts", None)
        if alerts:
            alerts.close()
        own_chrome.let_go()
        if getattr(brain.actions, "mail_alerts", None):
            brain.actions.mail_alerts.close()
        if getattr(brain.actions, "hands_free", None):
            brain.actions.hands_free.close()
        brain.match.close()
        for job in (getattr(brain, k, None) for k in ("discord_call", "guard", "house_party", "clean_slate", "game_server", "game_tuner", "mods", "missed", "rewind", "live_show", "screen_share", "subtitles", "room_ears", "hands", "showing", "repeats", "reactions", "one_jobs", "later", "habits", "on_watch", "update_reminders", "backups", "watch_together", "walkie", "friend_beam", "wifi", "friend_talk", "morning", "self_test", "marks", "pages", "other", "shared", "orders", "chase_emails", "run_out", "errands", "research", "legion", "skills", "plugins", "lessons", "recording_notes", "video_captions", "changes", "fixes", "vault_maker", "maker", "replays", "reels", "gadgets", "podcasts", "palaces", "workshop", "deals", "new_pc", "scam_check", "check_references", "shown", "wake_up", "copied", "photo_finder", "double_photos", "double_files")):
            if job:
                job.close()
        if brain.phone:
            brain.phone.close()
        brain.services.close()


if __name__ == "__main__":
    main()
