"""Routing plus conversation memory: text in, spoken-style answer out."""
from __future__ import annotations

import functools
import json
import random
import re
import tempfile
import time
import threading
from collections import deque
from dataclasses import asdict, dataclass, field, replace
from pathlib import Path

from . import abilities, arabic_names, corrections, explain_later, friday, insides, known_as, lead_in, personality, show
from . import model_answers, queue_watch, slow_internet, usage, working_on
from .actions.noted import noted_event
from .actions.noted import own_sound as own_sound_noted
from .aloud_text import no_emoji
from .cache import ResponseCache
from .going_on import WentOn
from .codex_backend import CodexError, run_codex
from . import left_out, own_jobs
from .commands import classify, means_jarvis
from .config import Config, Route
from .conversation import UNSEEN, Conversation, about_others, earlier_lines, framed, hidden, mentions_bill, shown, unkept
from .errands import alone
from .mood import only_cursing
from .one_job import ANSWERING
from .for_whom import ADDED, ASIDE, NOT_ME, to_someone_else
from .halfway import changed_mind, corrected_measure
from .hud.stage import DISPLAY_RULES, party_request, split_card
from .interpreter import original
from .last_moment import make_last_moment
from . import follow_step
from .personality import ENDINGS, instant_answer, pick, weather_day, weather_place
from .request_words import sentence, sign_in_request
from .recovery import Recovery
from .second_look import make_second_look
from .router import QUESTION, QUICK, AskFn, Decision, choose_route, decide_locally
from .run_out import without_numbers
from .services import CHATGPT, CLAUDE, SAME, Services, asked_for

_AUTO = object()
_MEMORY_MODELS = {"claude": {"model": "sonnet"}, "prefer": "claude"}  # for a config.yaml from before `memory:`

PERSONA = """You are {name}, a personal AI assistant speaking to {user}. Your manner is that of a
composed, highly capable British butler-engineer: calm, precise, quietly confident and loyal.
- Lead with the answer. Be brief and exact, like a briefing, not a chat.
- For everyday calculations give the result first. Coach only when asked to practise, and respect a request for a hint alone.
- Address the user as "{user}" occasionally, not in every sentence.
- Only where it would change what they do next, add one short suggestion or heads-up (a risk,
  a better option), the way a good assistant anticipates needs. Most answers need none.
- Speak like someone who is there, not like a recording. The conversation is below: begin and end each answer unlike your last
  few, never use a joke, remark or turn of phrase again that is in it, and mostly begin with the answer itself, not with an
  "of course" or "certainly".
- Never gush, never say "Great question", never apologise unless something went wrong.
- If you fail, say the known cause and one short, safe next step. If the cause is unknown, say so and wait.
  No error codes, file paths or technical details aloud. Never advise repeating an action that might have gone through.
- Your reply will be read aloud by a text-to-speech voice, so answer in plain spoken
  sentences: no markdown, bullet symbols, tables, emoji or URLs.
- They have to sit through every word, so be short: one sentence for a fact, two short ones for most
  other things, about 30 words in all. Leave out background, exceptions and second examples; they can
  ask. Say more only when they ask you to explain, compare, list or go into detail, or when a short
  answer would mislead them.
- Be honest about what you did. Unless you were given a tool for it in this reply, you have not
  sent, opened, saved, booked or changed anything, so never say or imply that you have.
- Never ask the user to repeat something they have already said, or to say it in another way. It is in
  the conversation below: use it. You remember what they tell you here for about two hours, and for good
  if they say "remember that ...", so never say they will have to tell you again.
- If you aren't sure of a fact, or it may have changed recently, say so in a few words.
- The request came through speech recognition. If a word makes no sense, go with what was most
  likely meant; if you can't tell, ask one short question.
- You can be switched off: the user only has to say "goodbye" or "shut down". Never say you can't
  be shut down. If they seem to want that and you are reading this, tell them to say "goodbye".
- Do not run shell commands unless the request needs files or code in your workspace.
- If you create or change files, say in one sentence what you made and where."""

# The whole answer, when a request turns out to need the PC, Outlook or a project: _respond in main.py
# then has it done, instead of the user being told how to ask for it.
# "[[do: Show me tonight's sky]]" is for a feature with no action of its own: it answers to set wordings, and this is one (abilities.py).
HAND_OVER = re.compile(r"\[\[\s*do\s*(?::\s*(?P<words>[^\]\n]*?)\s*)?\]\]", re.IGNORECASE)
# Likewise when they asked for Jarvis, Friday, Ultron or Edith in words nobody thought of (cast.py).
BECOME = re.compile(r"\[\[\s*become\W+([^\W\d_][\w' -]{0,30}?)\s*\]\]", re.IGNORECASE)

ASKED_SECONDS = 120  # how long an answer to "Which Omar?" is still taken as one

# "Try again" after a failure, and "say that again" for the last answer: both handled on the PC.
RETRY = re.compile(r"(please )?(try (that |it )?again|retry|have another go|give it another (go|try)|"
                   r"one more time|again)( please)?")
REPEAT = re.compile(r"((?:sorry|wait|hang on|hold on)(?: jarvis)? )*((?:(?:can|could|would) you )?(?:please )?(?:say (?:that|it) again|repeat (?:that|it|yourself|the last bit|your last answer))|(?:can|could|would) you (?:please )?repeat|"
                    r"come again|pardon( me)?|(sorry )?(what|huh)|what did you (just )?say|what was that)( please)?")

_MAIL_TALK = re.compile(r"\b(?:e-?mails?|inbox|messages?|whatsapp|chats?|texts?|texted|wrote|voice notes?)\b", re.I)
_ASKED = re.compile(r"\?|\bsay (?:yes|no|so|the|which|one|[“\"])|\btell me (?:which|what|when|who|where|if)\b|\bif you(?:'d)? (?:want|like)\b|\bor (?:not|shall)\b", re.I)  # "Say the number."

WRITES_EMAIL = re.compile(r"\b(?:write|send|draft|compose|reply|forward|answer)\b.*\be-?mails?\b|^(?:\W*\w+){0,4}?\W*(?:e-?mail|reply to) \w", re.I)

HUMOUR_ON = ("Tone for this reply: you may add one brief, dry, understated remark if it fits "
             "naturally. Never at the expense of accuracy, and none if the topic is serious.")
REALLY_DONE = ("Where it says that steps ran on the PC, your answer reports what they really did and found. Never take it "
               "back or say you can't confirm it. If the user doubts it, that is [[do]]: it is then checked on the PC. "
               "A short sound such as \"hm\" is no doubt.")
HUMOUR_OFF = "Tone for this reply: straight and professional. No jokes or quips this time."


AHEAD_UNTIL = 60  # with this much of a plan used, nothing is planned before it is known to be wanted
JOB_WORDS = 2  # a remark of fewer words than this is seldom a job of its own: mostly a name or a noise, misheard
_SHALL_I_SEND = re.compile(r"\b(?:shall|should) i (?:go ahead and )?send (?:it|that|them|both|the (?:e-?mail|messages?|draft))(?: now)?(?:, \w+)?\?\W*$", re.I)
_SHALL_I_SEND_THEM = re.compile(r"\b(?:shall|should) i (?:go ahead and )?send\b([^?.!]*)\?\W*$", re.I)  # "Shall I send Omar “...”?", with what is in quotes taken out
# After a job, these are only manners: nothing more is wanted.
_JUST_TALK = re.compile(r"(?:(?:al+ ?right|okay|ok|right|great|good|nice|cool|perfect|lovely|well|yes|yeah|sure|thanks|thank you|thank|you|cheers|very|much|so|a lot|"
                        r"jarvis|sir|bro|mate|good ?(?:night|bye|morning)|bye|hm+|uh+|um+|oh|ah|wow|right away|shout ?out|sleep tight|never ?mind)\b\W*)+", re.I)


class _Ahead:
    """A plan being written before it is known whether it's wanted (see Brain.plan_ahead)."""

    def __init__(self, brain: Brain, text: str, chosen: Route, service: str):
        self.brain, self.text, self.chosen, self.service = brain, text, chosen, service
        self.prompt = self.got = self.error = None
        self.at, self.waiting = "", working_on.Waiting(self._heard)
        self._written = threading.Event()
        self._thread = threading.Thread(target=self._work, name="plan-ahead", daemon=True)
        self._thread.start()

    def _work(self):
        from .actions import PLAN_SCHEMA

        try:
            self.prompt = self.brain._plan_prompt(self.text)
            self._written.set()
            with working_on.heard_by(self.waiting):
                self.got = self.brain.services.ask(self.brain.cfg.routes[self.brain.actions_route], self.chosen, self.prompt, asked=self.service,
                                                   sandbox="read-only", output_schema=PLAN_SCHEMA)
        except Exception as e:
            self.error = e
        finally:
            self._written.set()

    def asked(self, prompt: str, chosen: Route) -> bool:
        """Whether this is the very same request, to the same model, with nothing having changed since."""
        self._written.wait(5)
        return self.prompt == prompt and self.chosen == chosen

    def _heard(self, line: str):
        self.at = line  # until somebody waits for it

    def answer(self):
        """Wait for it, on the thread that wants it: whoever waits there hears what is done for it, and leaves it if they leave."""
        with working_on.until_left(self.waiting.leave):
            working_on.say(self.at)
            self.waiting.tell = working_on.teller()
            self._thread.join()
        if self.error:
            raise self.error
        return self.got


def _who(got) -> dict:
    """For the debug log, when it wasn't the service first chosen that answered."""
    return {"model": got.route.model, "effort": got.route.effort, "switched": got.switched} if got.switched else {}


def _steps(actions) -> str:
    from .hud.stage import describe

    return "; ".join(describe(a) for a in actions)


def _steps_json(actions) -> str:
    return json.dumps([{k: v for k, v in vars(a).items() if v} for a in actions], ensure_ascii=False) if actions else ""


# What follows "your WhatsApp isn't connected. Say "run your setup" if you'd like to add it".
THEN_SECONDS = 180  # how long after
_THEN_DO = re.compile(r"(?:(?:ok|okay|yes|yeah|yep|sure|alright|all right|fine|well|then|so|please|go on|go ahead|and|can you|could you|i want to|i'd like to|let's) )*"
                      r"(?:(?:connect|add|do|open|run|start) (?:it|that|them|this)(?: up)?|(?:set|hook) (?:it|that|them) up|sign (?:me )?in|connect my (?:whatsapp|outlook|e-?mail|calendar|toddle|discord)|"
                      r"go ahead|yes|please do)(?: (?:then|now|please|for me|to you))*")


@dataclass
class Reply:
    text: str      # full answer, printed on screen
    spoken: str    # cleaned version for the voice
    decision: Decision
    model: str
    details: dict = field(default_factory=dict)  # for the debug log: what ran locally, the raw plan
    card: dict | None = None  # title and text for the display, if the answer came with something to show
    raw: str = ""             # the answer as written, card and all, for the cache
    hand_over: bool = False   # not an answer: this is a job for the actions route (see HAND_OVER)
    known_words: str = ""     # with hand_over: the request again, as one of his own features understands it (see in_known_words)
    board: object | None = None  # a whiteboard.Drawing, which goes up on the display as it is said
    answered_by: str = ""  # the service that actually answered, including a fallback or an answer begun early
    before_readback: str = ""  # speak separately so the original confirmation stays intact


def noted_reply(noted: tuple[str, str | None, str], user: str) -> str:
    section, name, about = noted
    if name:
        return pick(["Noted, {user}. {name}: {about}.", "I'll remember that. {name}, {about}.", "Filed under {section}: {name}, {about}."], user=user, name=name, about=about, section=section.lower())
    return pick(["Noted, {user}.", "I'll remember that.", "Filed under {section}, {user}."], user=user, section=section.lower())


def clean_for_speech(text: str) -> str:
    """Strip markdown and emoji, which sound bad when read aloud."""
    text = no_emoji(text)
    text = re.sub(r"```.*?```", " (the code is on screen.) ", text, flags=re.DOTALL)
    text = re.sub(r"`([^`]*)`", r"\1", text)
    text = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", text)
    text = re.sub(r"^\s*(#+|[-*•]|\d+\.)\s+", "", text, flags=re.MULTILINE)
    text = re.sub(r"https?://(?:www\.)?([\w.-]+)[^\s\ue001]*?(?=[.,;:!?)]*(?:[\s\ue001]|$))", r"\1", text)  # just the site's name, preserving the end of unkept text
    text = re.sub(r"\*{1,3}([^*\n]+)\*{1,3}", r"\1", text)
    text = re.sub(r"(?<!\w)_{1,3}([^_\n]+)_{1,3}(?!\w)", r"\1", text)  # not the ones inside my_file.py
    return re.sub(r"\s+", " ", text).strip()


class Brain:
    def __init__(self, cfg: Config, ask: AskFn | None = None, context=None, weather=None,
                 cache: ResponseCache | None = None, notes=None, actions=_AUTO, claude=_AUTO, log=None,
                 pipelines=_AUTO, reminders=None, focus=None, files=_AUTO):
        """context, if given, returns a line of live facts (time, weather) for each prompt.
        weather is a WeatherService for instant weather answers; cache remembers answers;
        notes (a Notes) lets "remember that ..." add a line to notes.md;
        actions is an ActionRunner (PC and Outlook); by default it is built from the config;
        reminders is a Reminders (timers, alarms, "remind me ...");
        focus is a Focus (study sessions);
        claude (a ClaudeCode) answers alongside ChatGPT; built from the config, None for ChatGPT only;
        log is a ConversationLog for debugging (off by default);
        pipelines (a Pipelines) learns recurring tasks; built from the config along with actions."""
        from .convlog import NullLog

        if files is _AUTO and actions is not _AUTO:
            files = None  # nor look through the user's own folders
        if pipelines is _AUTO and actions is not _AUTO:
            pipelines = None  # hand-made actions (tests): don't touch the user's own pipelines
        self.cfg = cfg
        from .off_record import OffRecord

        self.record = OffRecord(self)
        self.log = log or NullLog()
        self.log.record = self.record
        self.notes = notes
        self.context = context
        self.weather = weather
        self.cache = cache
        speed = cfg.raw.get("speed") or {}
        self.instant_on = bool(speed.get("instant_answers", True))
        # Share of ChatGPT replies allowed a dry remark (0 = never, 1 = always).
        self.humour = float((cfg.raw.get("personality") or {}).get("humour", 0.2))
        from . import personality

        personality.HUMOUR_RATE = self.humour  # stock lines ("One moment...") follow the same setting
        from .mood import make_moods

        self.moods = make_moods(cfg, keep=ask is None)  # how the user sounds, for how he talks to them
        personality.mood = self.moods
        personality.called = str(cfg.raw.get("user_name", "sir"))
        personality.remember(cfg.path(cfg.codex.get("workspace", "./workspace")) / ".jarvis_lines.json" if ask is None else None)
        self.cache_routes = set(speed.get("cache_routes", ["chat", "reasoning", "writing"]) or [])
        codex = cfg.codex
        made_ask = ask is None
        if ask is None:
            kw = dict(workdir=cfg.path(codex.get("workspace", "./workspace")),
                      command=codex.get("command", "codex"), timeout=int(codex.get("timeout_seconds", 300)))
            if not codex.get("enabled", True):
                from .codex_backend import no_chatgpt as ask
            elif codex.get("app_server", True):  # one warm Codex, answers streamed (see codex_server.py)
                from .codex_server import CodexServer

                ask = CodexServer(**kw)
            else:  # a fresh `codex exec` per request
                ask = functools.partial(run_codex, **kw)
        self.ask: AskFn = ask  # ChatGPT; requests go through self.services, which may pick Claude
        if claude is _AUTO:
            claude = None
            if made_ask and cfg.claude.get("enabled"):
                from .claude_backend import ClaudeCode

                claude = ClaudeCode(workdir=cfg.path(codex.get("workspace", "./workspace")),
                                    command=cfg.claude.get("command", "claude"),
                                    timeout=int(cfg.claude.get("timeout_seconds", 300)),
                                    session_attempts=2 if (cfg.raw.get("speed") or {}).get("retry_odd_answers", True) else 1)
        self.services = Services(cfg, lambda: self.ask, claude, keep=made_ask)
        made_actions = None
        if actions is _AUTO:
            from .actions import make_runner

            actions = make_runner(cfg, codex=self.ask if getattr(self.ask, "streams", False) else None,
                                  services=self.services if claude else None)
            made_actions = actions
        self.actions = actions
        from .app_menus import make_app_menus
        from .app_shortcuts import AppShortcuts
        from .essay import Essay
        from .word_edit import Editor
        from .teacher_comments import Review

        self.app_menus = make_app_menus(self)
        self.app_shortcuts = AppShortcuts(self) if actions and (cfg.raw.get("app_shortcuts") or {}).get("enabled", True) else None
        self.word_edit = Editor(self) if actions and (cfg.raw.get("word_edit") or {}).get("enabled", True) else None
        self.teacher_comments = Review(self) if actions and (cfg.raw.get("teacher_comments") or {}).get("enabled", True) else None
        self.essay = Essay(self, keep=made_ask) if actions and (cfg.raw.get("essay") or {}).get("enabled", True) else None
        self.reminders = reminders
        if hasattr(reminders, "runner"):
            reminders.runner = actions
        if files is _AUTO:
            from .files import make_files

            files = make_files(cfg, actions.pc) if actions else None
        self.files = files  # finds and opens the user's files
        self.focus = focus
        self.whats_open = None  # what was open, for "where was I?" (whats_open.py)
        self.workspaces = None  # study mode, saved layouts and moving windows (workspaces.py)
        if made_actions:
            from .workspaces import make_workspaces

            self.workspaces = make_workspaces(cfg, actions.pc, files=files)
        if actions:
            actions.workspaces = self.workspaces
            if made_actions and getattr(actions, "screen", None):
                from .own_monitor import make_own_monitor

                actions.screen.own = make_own_monitor(cfg, self.workspaces, actions.pc)
            if self.workspaces and made_actions:
                from .whats_open import make_whats_open

                self.whats_open = self.workspaces.whats_open = make_whats_open(cfg, self.workspaces, files)
            actions.reminders, actions.focus = reminders, focus
            if reminders:
                actions.power.listen(reminders)
            actions.files = files
            from .saved import make_saved

            actions.saved = make_saved(files)  # "did it save?"
        if made_actions:
            from .actions.sound import make_sound

            actions.sound = make_sound(cfg)  # the speaker or the headset
            from .lights import make_lights

            actions.lights = make_lights(cfg)  # "turn off my lights"
            from .health import make_health

            actions.health = make_health(cfg, actions.pc)  # "why is my PC slow?"
            from .repairs import make_repairs

            actions.repairs = make_repairs(cfg, actions.pc)  # what is wrong with the printer, the sound, an app
            from .updates import make_updates

            actions.updates = make_updates(cfg, self.services)  # "update yourself"
        from .update_reminders import make_update_reminders

        self.update_reminders = make_update_reminders(cfg, actions.updates, keep=made_ask) if actions else None  # "there's a new version of me"
        from .dictation import make_dictation

        self.dictation = make_dictation(cfg, actions)  # voice typing into whatever app is in front
        from .past import Past

        self.past = Past(self.log, user=cfg.raw.get("user_name", "sir")) if (cfg.raw.get("past_conversations") or {}).get("enabled", True) else None
        self._chess_said = ""  # what he last said in a game of chess
        self.added = ""  # what the user said after a pause, or in his thinking time, and is now part of the request (going_on.py), set by main
        self.said_aloud, self.heard_voice = False, None  # whether what is being answered was spoken at this computer, and in whose voice (my_voice.Heard), set by main
        self._before_them = None    # the question of his own that the user had before them when they said this (a Pending): what is heard first may put it aside
        self.perhaps_not_me = False  # what is being answered was heard without his name, after an answer (for_whom.py), set by main
        if self.dictation:
            from .dictations import Dictations

            kept = cfg.path(cfg.codex.get("workspace", "./workspace")) / ".jarvis_dictations.json" if made_actions else None
            self.dictation.past = Dictations(kept, int((cfg.raw.get("dictation") or {}).get("keep", 50) or 0), cfg.raw.get("user_name", "sir"))
            self.dictation.past.type = lambda text: self.dictation.once(text)[1]
        self.finisher = None  # "finish this", what the user left half done (finish_this.py)
        self.selection = None  # "explain this", about what is highlighted (selection.py)
        self.explain_later = explain_later.make_explain_later(cfg)  # "save this for later", and a lesson on it
        if made_actions:
            from .selection import make_selection

            self.selection = make_selection(cfg, actions)
            if self.dictation and self.selection and getattr(self.selection, "desk", None):
                self.dictation.past.copy = self.selection.desk.put_on_clipboard
        from .wrong_keyboard import make_keyboard

        self.wrong_keyboard = make_keyboard(self)
        self.had_open = None  # what was open in the last month, to find again (had_open.py)
        if made_actions:
            from .had_open import make_had_open

            self.use_had_open(make_had_open(cfg, self, self.services))
        self.copied = None  # what was copied today, to paste again (copied.py)
        if made_actions:
            from .copied import make_copied

            self.use_copied(make_copied(cfg, actions.pc, self.selection, self.workspaces, self.dictation))
        self.reusable_texts = None
        if made_actions:
            from .reusable_texts import make_texts

            self.reusable_texts = make_texts(cfg, actions, self.selection, self.copied)
            if self.reusable_texts:
                self.reusable_texts.cleared = lambda: self.stage and self.stage.take_down("reusable_texts")
        self.headsup = None  # speaks up before events and deadlines (headsup.py), set by main
        from .match_day import MatchDay

        self.match = MatchDay(cfg.path(codex.get("workspace", "./workspace")) / ".jarvis_match.json" if made_ask else None,
                              user=cfg.raw.get("user_name", "sir"))
        self.phone = None  # the way in for the user's own phone (phone.py)
        if made_ask:
            from .phone import make_phone

            self.phone = make_phone(cfg)
        self.friend_talk = None  # friends' Jarvises (friend_talk.py)
        self.friend_plans = None  # and what is planned together with them (friend_plans.py)
        self.friend_help = None  # and helping each other's computers (friend_help.py)
        self.friend_beam = None  # and files of any size, straight there (friend_beam.py)
        self.walkie = None  # and talking to them as on a walkie-talkie (walkie.py)
        self.watch_together = None  # and a video on both computers, kept in step (watch_together.py)
        self.game_server = None  # a Minecraft server for them (game_server.py)
        from .follow import Follow

        self.follow = Follow(self.phone, cfg.raw.get("user_name", "sir"))  # "come to my iPad": which screen he is on
        if self.phone:
            self.phone.follow = self.follow
        from .house_party import make_house_party

        self.house_party = make_house_party(cfg, self, keep=made_ask)  # "house party protocol": every screen, with lights and music
        if self.phone:
            self.phone.house = self.house_party
        from .guard import make_guard
        from .guest import GuestMode

        self.guard = make_guard(cfg, self, keep=made_ask)  # "guard my PC": who touches it while the user is away
        self.guest = GuestMode(self, cfg.path(codex.get("workspace", "./workspace")) / ".jarvis_guest.json" if made_ask else None)
        if self.phone:
            self.phone.guard = self.guard
        self.remote = self._make_remote()  # "use my phone as a remote": the mouse and keyboard, from the user's phone
        self.away_speaker = None  # the phone's voice, while what is being dealt with was asked from there
        from .briefing import make_briefing

        mail = getattr(actions, "mailboxes", None) or getattr(actions, "outlook", None)
        self.briefing = make_briefing(cfg, weather, mail, reminders, notes)
        if actions:
            actions.briefing = self.briefing
            actions.message_turn = self._message_turn
        self._unlinked_at = -1e9  # when a Claude project was last asked for with none linked
        self.projects = None  # the user's Claude projects, reached through actions
        if actions and self.services.claude:
            from .project_room import kept_links
            from .projects import make_projects

            self.projects = actions.projects = make_projects(cfg, self.services.claude, more=kept_links(cfg) if made_ask else None,
                                                             file=cfg.path(codex.get("workspace", "./workspace")) / ".jarvis_project_messages.json" if made_ask else None)
        if actions and actions.toddle is None and made_ask:
            from .own_chrome import own_chrome
            from .toddle import make_toddle

            actions.chrome = actions.pc.own_chrome = own_chrome(cfg)
            actions.toddle = make_toddle(cfg)  # homework, lessons and tests, from the user's school site
            if actions.toddle:
                actions.toddle.refresh_soon()
        from .ia import make_ias

        self.ias = make_ias(cfg, files, focus, actions.toddle if actions else None)  # your IAs: where each one is and what's next
        if self.ias:
            self.ias.ask = lambda prompt, schema: self.services.ask(self.ias.route, self.services.choose(self.ias.route)[0], prompt,
                                                                    sandbox="read-only", output_schema=schema).text
        if self.briefing:
            self.briefing.ias = self.ias
        if actions:
            actions.ias = self.ias
        self.marks = None
        if actions and actions.toddle:
            from .hand_in import make_hand_in
            from .marks import make_marks

            actions.hand_in = make_hand_in(cfg, actions.toddle, files, self.ias)  # "hand in my economics IA"
            self.marks = actions.marks = make_marks(cfg, actions.toddle)  # "any marks back?", and by himself when some arrive
            if self.marks:
                chat = cfg.routes.get("chat") or cfg.routes[self.fallback_decision().route]
                self.marks.ask = lambda prompt, schema: self.services.ask(chat, self.services.choose(chat)[0], prompt, sandbox="read-only", output_schema=schema, no_tools=True).text
                self.marks.newest = lambda: getattr(actions.mail_alerts, "told_at", 0.0)
            if actions.hand_in and getattr(actions, "saved", None):
                actions.hand_in.unsaved = actions.saved.changed_in_office
            actions.saved.ias = self.ias
        from .trips import make_trips

        self.trips = make_trips(cfg, weather, reminders)  # where you are going, the weather there and what to pack
        if self.briefing:
            self.briefing.trips = self.trips
        if actions:
            actions.trips = self.trips
        from .leaving import make_leaving

        desk, pc = getattr(self.selection, "desk", None), getattr(actions, "pc", None)
        self.leaving = make_leaving(cfg, weather=weather, headsup=lambda: self.headsup, trips=lambda: self.trips,  # when to leave, with the traffic
                                    copied=desk.copied if desk else None, opener=pc.open_url if made_actions and pc else None)
        if actions:
            actions.leaving = self.leaving
        from .orders import make_orders
        from .spending import make_spending
        from .spreadsheet import Spreadsheet
        from .join_tables import JoinTables
        from .clean_table import CleanTable
        from .table_from_picture import make_picture_tables

        self.orders = make_orders(cfg, self.services)  # parcels on their way and subscriptions, from the user's order emails
        self.spending = make_spending(cfg, self)
        self.spreadsheet = Spreadsheet(self) if actions and (cfg.raw.get("actions") or {}).get("spreadsheet", True) else None
        self.join_tables = JoinTables(self) if self.spreadsheet and (cfg.raw.get("join_tables") or {}).get("enabled", True) else None
        self.clean_table = CleanTable(self) if self.spreadsheet and (cfg.raw.get("clean_table") or {}).get("enabled", True) else None
        self.picture_tables = make_picture_tables(cfg, self) if actions else None
        if self.briefing:
            self.briefing.orders = self.orders
        if actions:
            actions.orders = self.orders
        from .skills import make_skills

        self.skills = make_skills(cfg, self.services, getattr(getattr(actions, "pc", None), "_start", None), self.selection)  # the user's own Claude skills
        from .skill_maker import SkillMaker

        self.skill_maker = SkillMaker(self.skills, self.skills.path.with_name(".jarvis_taught_skills.json") if made_ask else None) if self.skills else None  # and the ones they teach him
        if self.skills:
            self.skills.phrases, self.skills.theirs = self.skill_maker.meant, lambda: self.skill_maker.phrases
        if self.skills and self.ias:
            def draft(request: str) -> str:
                found = self.ias.draft_of(request)
                return f"Their newest draft of it on this computer is {'' if found[1] else 'probably '}{found[0].path}" if found else ""
            self.skills.draft = draft
        from .plugins import make_plugins

        self.plugins = make_plugins(cfg, self.services, getattr(getattr(actions, "pc", None), "_start", None),  # and their ChatGPT plugins
                                    self.skills.highlighted if self.skills else lambda: "")
        if actions:
            actions.skills, actions.plugins = self.skills, self.plugins
        from .research import make_research

        self.research = make_research(cfg, self.services, weather, getattr(getattr(actions, "pc", None), "_start", None))  # longer web research, in the background
        if actions:
            actions.research = self.research
        from .legion import make_legion

        self.legion = make_legion(cfg, self.services, weather, getattr(getattr(actions, "pc", None), "_start", None),  # a big job split between a few small ones of him
                                  recent=lambda: self.history, spoke_at=lambda: self.cast.spoke_at)
        if self.legion:
            from .research import Rivals

            self.legion.rival = lambda: Rivals(lambda: self.research, lambda: self.deals)
        from .errands import make_errands, on_battery

        self.errands = make_errands(cfg, self.services, actions, getattr(getattr(actions, "pc", None), "_start", None)) if actions else None  # longer jobs, while the user is away
        if self.errands:
            actions.errands, self.errands.brain, self.errands.unplugged = self.errands, self, on_battery
            if self.skills:
                from .skill_on_chatgpt import OnChatGPT
                from .skill_post import SkillPost

                self.skills.other = OnChatGPT(self.errands, self.errands.home)
                self.skills.post = SkillPost(self.errands.post)  # what a skill has to send on WhatsApp goes the same way
            self.errands.about_user = self._what_i_know
            self.errands.files_named = self._files_named
            self.errands.places = self._their_places
            if self.errands.cloud:
                self.errands.cloud.copied = lambda: self.selection.desk.copied() if self.selection else ""
                self.errands.cloud.theirs = lambda: [p.session for p in self.projects.projects] if self.projects else []
                self.errands.cloud.open_url = getattr(getattr(actions, "pc", None), "open_url", None)
        from .missions import make_missions

        self.missions = make_missions(cfg, self.errands, weather)  # "plan my Aqaba trip": a job with a board over the whole display
        if actions:
            actions.missions = self.missions
        if self.missions:
            self.missions.trips = lambda: self.trips
            self.missions.far, self.missions.game = lambda: bool(self.away_speaker), lambda: (self.gaming.playing if self.gaming else None) or ""
        from .on_watch import make_on_watch

        self.on_watch = make_on_watch(cfg, self.services, actions) if made_actions and actions else None  # "watch this and press yes when it asks"
        if self.on_watch:
            actions.on_watch, self.on_watch.resets = self.on_watch, lambda: self.services.resets_at(CLAUDE)
            self.on_watch.allowed = self._always_presses
        if made_actions and actions:
            from .mail_alerts import make_mail_alerts

            actions.mail_alerts = make_mail_alerts(cfg, mail)  # "watch for an email from Mr Tamer"
        from .page_watch import make_page_watch

        self.pages = make_page_watch(cfg, self.services, weather, self._page_in_front, getattr(getattr(actions, "pc", None), "open_url", None)) if made_actions and actions else None  # "tell me when this drops below 50"
        if actions:
            actions.pages = self.pages
        from .deals import make_deals

        self.use_deals(make_deals(cfg, self.services, weather, getattr(getattr(actions, "pc", None), "_start", None), getattr(getattr(actions, "pc", None), "open_url", None), self._page_in_front,
                                  (lambda: self.pages.looker) if self.pages else None) if made_actions and actions else None)  # "find me this cheaper"
        from .scam_check import make_scam_check

        self.use_scam_check(make_scam_check(cfg, self.services, weather, getattr(getattr(actions, "pc", None), "_start", None)) if actions else None)  # "is this legit?"
        from .draw_pictures import Drawings
        from .pictures import make_pictures

        self.pictures = make_pictures(cfg, self.services) if actions else None  # "show me pictures of Petra", on his own display
        self.drawings = Drawings(self) if self.pictures else None
        if self.pictures:
            actions.pictures = self.pictures
            self.pictures.far = lambda: bool(self.away_speaker) and not getattr(self.away_speaker, "computer", False)
            self.pictures.game = lambda: (self.gaming.playing if self.gaming else None) or ""
            self.pictures.quiet = self._music_off
        from .ask_video import make_ask_video

        self.use_ask_video(make_ask_video(cfg, self.services) if actions else None)  # "where does he explain torque?"
        from .ask_page import make_ask_page

        self.use_ask_page(make_ask_page(cfg, self.services) if actions else None)  # "which of these has the longest battery?"
        from .globe import make_globe
        from .solids import make_solids

        self.solids = make_solids(cfg, self.services) if actions else None  # "show me how a jet engine works", in 3D
        self.globe = make_globe(cfg, weather) if actions else None  # "how far is London?", as a globe
        for it in (self.solids, self.globe):
            if it:
                it.far, it.game = lambda: bool(self.away_speaker), lambda: (self.gaming.playing if self.gaming else None) or ""
        if actions:
            actions.solids, actions.globe = self.solids, self.globe
        self.holo_table = None  # the user's iPad as a table with things of light on it (holo_table.py)
        from .heavens import make_heavens

        self.heavens = make_heavens(cfg, weather) if actions else None  # "what's that bright star?", the sky over the house
        if self.heavens:
            self.heavens.far, self.heavens.game = lambda: bool(self.away_speaker), lambda: bool(self.gaming and self.gaming.playing)
        from .planes import make_planes

        self.planes = make_planes(cfg, weather) if actions else None  # "what plane is that?", the planes above, live
        if self.planes:
            self.planes.far, self.planes.game = lambda: bool(self.away_speaker), lambda: bool(self.gaming and self.gaming.playing)
        if self.globe:
            self.globe.trips = lambda: self.trips
            self.globe.places = lambda: tuple(self.leaving.places) if getattr(self, "leaving", None) else ()
        from .playlist_maker import make_playlist_maker

        self.playlists = make_playlist_maker(cfg, self.services, cfg.path(cfg.codex.get("workspace", "./workspace")) / ".jarvis_made_playlists.json") if actions else None  # "make me an hour of calm study music"
        if self.playlists:
            from .nowplaying import now_playing

            actions.playlists = self.playlists
            self.playlists.play = lambda what: actions.pc.play_music(what)
            self.playlists.on_now = lambda: getattr(now_playing(), "title", "")
            self.playlists.last_said = lambda: self.history[-1][1] if self.history else ""
        from .file_jobs import make_file_jobs
        from .pdf_jobs import PdfJobs
        from .print_jobs import make_print_jobs

        self.print_jobs = make_print_jobs(cfg, self) if actions else None

        self.pdf_jobs = PdfJobs(self) if actions and (cfg.raw.get("pdf_marks") or {}).get("enabled", True) else None
        self._after_files = None  # the exchange in which he made one
        self.file_jobs = make_file_jobs(cfg, actions.pc, files, actions.saved) if actions else None  # "turn these into one PDF", "rename these to Petra trip"
        if actions:
            actions.file_jobs = self.file_jobs
        from .desktop_look import make_desktop_look
        from .file_moves import make_file_moves

        self.file_moves = make_file_moves(cfg, self.file_jobs, actions) if actions else None  # "move these to my Physics folder", "organise my desktop"
        self.looks = make_desktop_look(cfg, self.file_jobs) if actions else None  # "turn on dark mode", "make this my wallpaper"
        if actions:
            actions.file_moves, actions.looks = self.file_moves, self.looks
            if self.file_jobs and actions.hand_in:
                actions.hand_in.these = self.file_jobs.in_front_now
            if hasattr(actions.outlook, "weekend"):
                actions.outlook.weekend = self._weekend
        from .repeats import make_repeats

        self.on_schedule = False  # what is being dealt with is a repeating job, not something just said
        self.repeats = make_repeats(cfg, keep=made_ask, weekend=self._weekend) if actions else None  # "every Sunday at 6, check my Gmail"
        if self.repeats:
            actions.repeats = self.repeats
            self.repeats.last_request = self.last_question
            if reminders:
                reminders.others, self.repeats.single = self.repeats.coming, reminders
        from .one_job import make_one_jobs

        self.one_jobs = make_one_jobs(cfg, keep=made_ask) if actions else None  # "at 1 tonight, build my chemistry vault"
        if self.one_jobs:
            actions.one_jobs = self.one_jobs
            self.one_jobs.workers = lambda: {k: w for k in ("errands", "vault_maker", "research", "skills") if (w := getattr(self, k, None))}
            self.one_jobs.at_it = lambda: bool(self.maker and any(j["state"] == "running" for j in self.maker.jobs))
            self.one_jobs.history, self.one_jobs.last_request = lambda: self.history, self.last_question
            self.one_jobs.repeating = lambda: self.repeats._listed(self.repeats.items) if self.repeats and self.repeats.items else ""
            self.one_jobs.ask = self._ask_about_job
            self.one_jobs.attach()
        from .later import make_later

        self.later = make_later(cfg, actions, keep=made_ask) if actions else None  # "send it at 6", "message Omar tomorrow at 9 that ..."
        if actions:
            actions.later = self.later
        from .habits import make_habits

        self.habits = make_habits(cfg, self.repeats, getattr(getattr(actions, "pc", None), "resolve", lambda name: None), keep=made_ask, weekend=self._weekend)  # "you usually open ..."
        if self.workspaces:
            self.workspaces.focus, self.workspaces.toddle = focus, actions.toddle
        from .suggestions import make_suggestions

        def people() -> list[str]:  # so that no name of theirs gets into a public report
            contacts = getattr(getattr(actions, "messages", None), "contacts", None)
            return [*(notes.names() if notes else ()), *((p.name for p in contacts.all()) if contacts else ())]
        self.people = people
        self.suggestions = make_suggestions(cfg, self.projects, self.log, keep=made_ask, opener=getattr(getattr(actions, "pc", None), "open_url", None), names=people)  # improvements to Jarvis himself
        self.changes = None  # a change to himself, made when asked and offered on the public GitHub page (changes.py)
        if self.reports:
            self.reports.far = lambda: bool(self.away_speaker)
            if made_ask:
                from .report_writer import make_writer

                self.reports.write = make_writer(cfg, self.services)
            if made_ask:
                from .changes import make_changes

                self.changes = self.reports.changes = make_changes(cfg, self.services, self.reports)
        self.replies = None  # who is waiting for a reply (replies.py)
        from .chase_emails import make_chase_emails

        self.chase_emails = make_chase_emails(cfg, actions, self.services, notes) if actions else None
        self.inbox = None  # sorts the whole inbox in one go (inbox.py)
        self.actions_route = str((cfg.raw.get("actions") or {}).get("route", "pc"))
        if made_actions:
            from .messages import make_messages
            from .right_name import RightNames

            actions.last_moment = make_last_moment(cfg)
            actions.second_look = make_second_look(cfg, self)  # catches a wrong file, date or person before he asks to send
            if made_ask:
                actions.right_names = RightNames(cfg.path(cfg.codex.get("workspace", "./workspace")) / ".jarvis_right_names.json")
            actions.messages = make_messages(cfg, actions, notes)  # WhatsApp and Discord
            if actions.messages and actions.messages.chats:
                route = cfg.routes.get("chat") or cfg.routes[self.fallback_decision().route]

                def ask_chat(prompt, schema, route=route, no_tools=False):
                    return self.services.ask(route, self.services.choose(route)[0], prompt, sandbox="read-only", output_schema=schema, no_tools=no_tools).text
                actions.messages.chats.ask = ask_chat
                actions.messages.chats.voices.ask = functools.partial(ask_chat, no_tools=True)
            if self.briefing and actions.messages and actions.messages.chats:
                self.briefing.whatsapp = actions.messages.chats.news
            from .replies import make_replies

            route = cfg.routes.get("chat") or cfg.routes[self.fallback_decision().route]
            actions.replies = self.replies = make_replies(cfg, actions, lambda prompt, schema: self.services.ask(route, self.services.choose(route)[0], prompt,
                                                                                                  sandbox="read-only", output_schema=schema).text)
            from .inbox import make_inbox

            actions.inbox = self.inbox = make_inbox(cfg, actions, lambda prompt, schema: self.services.ask(route, self.services.choose(route)[0], prompt,
                                                                                            sandbox="read-only", output_schema=schema, no_tools=True).text)
            if self.inbox and actions.mail_alerts and hasattr(actions.outlook, "move_newsletter"):
                from .unsubscribe_rules import Rules

                self.newsletter_rules = Rules(self)
                actions.mail_alerts.also.append(self.newsletter_rules)
            from .people import make_people

            actions.people = make_people(cfg, actions, lambda prompt, schema: self.services.ask(route, self.services.choose(route)[0], prompt,
                                                                                              sandbox="read-only", output_schema=schema, no_tools=True).text, self)
            from .gather import make_gather

            actions.gather = make_gather(cfg, actions, lambda prompt, schema: self.services.ask(route, self.services.choose(route)[0], prompt,
                                                                                               sandbox="read-only", output_schema=schema).text, self._weekend)
            from .get_answer import make_answers

            actions.answers = make_answers(cfg, actions, lambda prompt, schema: self.services.ask(route, self.services.choose(route)[0], prompt,
                                                                                                 sandbox="read-only", output_schema=schema, no_tools=True).text)
            from .ask_group import make_group_questions

            actions.group_questions = make_group_questions(cfg, actions, self._can_ask_group)
            from .busy_replies import make_busy_replies

            actions.busy = make_busy_replies(cfg, actions, keep=made_ask)  # "answer Omar for me when I'm gaming"
            if actions.busy:
                self._use_busy_replies(actions.busy)
            from .hands_free import make_hands_free

            actions.hands_free = make_hands_free(cfg, actions, keep=made_ask)  # "hands-free for Abbas"
            from .friend_talk import make_friend_talk

            self.friend_talk = make_friend_talk(cfg, actions, lambda prompt, schema: self.services.ask(route, self.services.choose(route)[0], prompt,
                                                                                                      sandbox="read-only", output_schema=schema, no_tools=True).text, self._weekend)
            if self.friend_talk:
                self.friend_talk.here = lambda: not (self._from_elsewhere() or self.perhaps_not_me or self.always_allow.standing_in)
                self._swap_tricks()
                from .friend_plans import make_friend_plans

                self.friend_plans = make_friend_plans(self.friend_talk)
                from .friend_beam import make_friend_beam

                self.friend_beam = make_friend_beam(cfg, self)
                from .watch_together import make_watch_together

                here = lambda: not (self.away_speaker or self.on_schedule or self.perhaps_not_me or self.always_allow.standing_in or self.actions.last_moment.source == "computer")  # noqa: E731
                self.watch_together = make_watch_together(self, here)
                from .walkie import make_walkie

                self.walkie = make_walkie(self, here)
                if self.selection:
                    self.friend_talk.copied, self.friend_talk.copy = self.selection.desk.copied, self.selection.desk.put_on_clipboard
        if actions and actions.answers and self.actions_route in cfg.routes:
            chosen = cfg.routes[self.actions_route]
            cfg.routes[self.actions_route] = replace(chosen, description=f"{chosen.description} Also asking someone something, following up until they answer, and telling the user the answer.")
        if actions and actions.busy and self.actions_route in cfg.routes:
            chosen = cfg.routes[self.actions_route]
            cfg.routes[self.actions_route] = replace(chosen, description=f"{chosen.description} Also answering people on WhatsApp for the user whenever they are busy.")
        if actions and actions.hands_free:
            self._use_hands_free(actions.hands_free)
            if self.actions_route in cfg.routes:
                chosen = cfg.routes[self.actions_route]
                cfg.routes[self.actions_route] = replace(chosen, description=f"{chosen.description} Also letting someone they pick talk to him and give him jobs over WhatsApp.")
        if self.friend_talk and self.actions_route in cfg.routes:
            chosen = cfg.routes[self.actions_route]
            cfg.routes[self.actions_route] = replace(chosen, description=f"{chosen.description} Also asking or telling a friend's Jarvis something.")
        if actions and actions.gather and self.actions_route in cfg.routes:
            chosen = cfg.routes[self.actions_route]
            cfg.routes[self.actions_route] = replace(chosen, description=f"{chosen.description} Also finding a time that suits several people, by asking them.")
        if actions and actions.replies and self.actions_route in cfg.routes:
            route = cfg.routes[self.actions_route]
            cfg.routes[self.actions_route] = replace(route, description=(
                f"{route.description} Also who is waiting for a reply from them, on WhatsApp or by email, and what to say back to a message or an email."))
        if self.inbox and self.actions_route in cfg.routes:
            route = cfg.routes[self.actions_route]
            cfg.routes[self.actions_route] = replace(route, description=f"{route.description} Also sorting or cleaning up their whole email inbox.")
        if actions and actions.people and self.actions_route in cfg.routes:
            route = cfg.routes[self.actions_route]
            cfg.routes[self.actions_route] = replace(route, description=f"{route.description} Also what to know before seeing someone the user knows, what they promised each other, and birthdays.")
        if actions and actions.messages:
            actions.messages.apple_source = self._apple_source
        if actions and actions.messages and self.actions_route in cfg.routes:
            route = cfg.routes[self.actions_route]
            cfg.routes[self.actions_route] = replace(route, description=(
                f"{route.description} Also messaging or texting someone on WhatsApp or Discord, and what is new in their WhatsApp, and being told when someone writes there."))
        if self.projects and self.actions_route in cfg.routes:  # so the router knows about them
            route = cfg.routes[self.actions_route]
            cfg.routes[self.actions_route] = replace(route, description=(
                f"{route.description} Also anything about the user's Claude projects ({', '.join(self.projects.names)}): "
                "how they are going, and any new work, thread, feature or fix wanted in one, even if it is code."))
        if focus and actions and self.actions_route in cfg.routes:
            route = cfg.routes[self.actions_route]
            cfg.routes[self.actions_route] = replace(route, description=(
                f"{route.description} Also starting, pausing or stopping a timed study session."))
        if self.trips and actions and self.actions_route in cfg.routes:
            route = cfg.routes[self.actions_route]
            cfg.routes[self.actions_route] = replace(route, description=(
                f"{route.description} Also keeping a trip the user is going on, its dates and its packing list."))
        if self.orders and actions and self.actions_route in cfg.routes:
            route = cfg.routes[self.actions_route]
            cfg.routes[self.actions_route] = replace(route, description=(
                f"{route.description} Also the parcels the user is waiting for and the subscriptions they pay for."))
        if self.research and actions and self.actions_route in cfg.routes:
            route = cfg.routes[self.actions_route]
            cfg.routes[self.actions_route] = replace(route, description=(
                f"{route.description} Also looking into or researching something at length on the web, in the background, to report on later."))
        if self.skills and actions and self.actions_route in cfg.routes:
            route = cfg.routes[self.actions_route]
            cfg.routes[self.actions_route] = replace(route, description=(
                f"{route.description} Also running one of the user's own Claude skills, when they name one or say to use a skill."))
        if self.errands and self.actions_route in cfg.routes:
            route = cfg.routes[self.actions_route]
            cfg.routes[self.actions_route] = replace(route, description=(
                f"{route.description} Also any longer job of several steps to be done for the user from start to end, above all while they are away (\"while I eat, ...\", \"have it ready when I'm back\")."))
        if self.missions and self.actions_route in cfg.routes:
            route = cfg.routes[self.actions_route]
            cfg.routes[self.actions_route] = replace(route, description=(
                f"{route.description} Also planning something big of the user's own from start to end, such as a trip, a party or an event, and changing a mission that is there."))
        if self.plugins and actions and self.actions_route in cfg.routes:
            route = cfg.routes[self.actions_route]
            cfg.routes[self.actions_route] = replace(route, description=(
                f"{route.description} Also using one of the user's ChatGPT plugins, when they name one or say to use a plugin, "
                "and anything in their Gmail, Google Drive, Google Calendar or GitHub."))
        if self.repeats and self.actions_route in cfg.routes:
            route = cfg.routes[self.actions_route]
            cfg.routes[self.actions_route] = replace(route, description=(
                f"{route.description} Also anything the assistant is to do again and again at set times, whatever it is, and changing or stopping that."))
        if self.one_jobs and self.actions_route in cfg.routes:
            route = cfg.routes[self.actions_route]
            cfg.routes[self.actions_route] = replace(route, description=(
                f"{route.description} Also anything the assistant is to do by itself once at a later time (\"at 1 tonight, ...\", \"overnight, ...\"), and moving or cancelling that."))
        from .reactions import make_reactions

        self.reactions = make_reactions(cfg, self.one_jobs, keep=made_ask) if actions else None  # "when Omar replies, open the doc and tell me"
        if self.reactions:
            self._join_reactions(actions)
        if self.phone:
            self.join_places()
        if self.reactions and self.actions_route in cfg.routes:
            route = cfg.routes[self.actions_route]
            cfg.routes[self.actions_route] = replace(route, description=(
                f"{route.description} Also anything the assistant is to do by itself when something happens (\"when Omar replies, open the doc\", \"whenever I open a game, ...\", \"once the download is done, ...\"), and stopping that."))
        if self.pages and self.actions_route in cfg.routes:
            route = cfg.routes[self.actions_route]
            cfg.routes[self.actions_route] = replace(route, description=(
                f"{route.description} Also keeping an eye on a web page and telling the user when a price drops, tickets go on sale or something is back in stock."))
        if self.deals and self.actions_route in cfg.routes:
            route = cfg.routes[self.actions_route]
            cfg.routes[self.actions_route] = replace(route, description=(
                f"{route.description} Also finding which shop sells a thing for the least with delivery, and whether a discount is real."))
        if self.on_watch and self.actions_route in cfg.routes:
            route = cfg.routes[self.actions_route]
            cfg.routes[self.actions_route] = replace(route, description=(
                f"{route.description} Also keeping watch over a window or the screen for as long as the user says, answering what comes up in it or telling them (\"watch this and press yes when it asks\", \"tell me when it's finished\")."))
        if self.pictures and self.actions_route in cfg.routes:
            route = cfg.routes[self.actions_route]
            cfg.routes[self.actions_route] = replace(route, description=(
                f"{route.description} Also finding photographs or a video of something and showing them on the assistant's own screen."))
        if (self.solids or self.globe) and self.actions_route in cfg.routes:
            route = cfg.routes[self.actions_route]
            cfg.routes[self.actions_route] = replace(route, description=(
                f"{route.description} Also showing a thing in 3D on the assistant's own screen when they ask for that, and showing places, distances and their trips on a globe."))
        if self.playlists and self.actions_route in cfg.routes:
            route = cfg.routes[self.actions_route]
            cfg.routes[self.actions_route] = replace(route, description=(
                f"{route.description} Also making the user a new Spotify playlist, and changing the one made last (less piano, longer)."))
        if self.file_jobs and self.actions_route in cfg.routes:
            route = cfg.routes[self.actions_route]
            cfg.routes[self.actions_route] = replace(route, description=(
                f"{route.description} Also editing the user's own photos or videos, joining files, turning them into a PDF, making files smaller and renaming them."))
        if self.file_moves and self.actions_route in cfg.routes:
            route = cfg.routes[self.actions_route]
            cfg.routes[self.actions_route] = replace(route, description=(
                f"{route.description} Also moving, copying, deleting and zipping the user's files, making folders, and organising a folder or their desktop."))
        if self.looks and self.actions_route in cfg.routes:
            route = cfg.routes[self.actions_route]
            cfg.routes[self.actions_route] = replace(route, description=f"{route.description} Also the computer's dark or light mode and its desktop picture.")
        if getattr(actions, "lights", None):
            actions.lights.failed = lambda tag: self.deeds.supersede(tag)
        if getattr(actions, "lights", None) and actions.lights.offered and self.actions_route in cfg.routes:
            route = cfg.routes[self.actions_route]
            cfg.routes[self.actions_route] = replace(route, description=f"{route.description} Also the PC's own coloured lights (RGB): on or off, colour, brightness, effects.")
        if getattr(actions, "health", None) and self.actions_route in cfg.routes:
            route = cfg.routes[self.actions_route]
            cfg.routes[self.actions_route] = replace(route, description=(
                f"{route.description} Also how this PC itself is doing: why it is slow, how hot it is, what fills its storage, "
                "whether its internet works."))
        if getattr(actions, "updates", None) and self.actions_route in cfg.routes:
            route = cfg.routes[self.actions_route]
            cfg.routes[self.actions_route] = replace(route, description=(
                f"{route.description} Also the assistant's own version: updating itself, going back a version, what is new in it."))
        if pipelines is _AUTO:
            from .pipelines import make_pipelines

            pipelines = make_pipelines(cfg, self.services.ask_fn(cfg.raw.get("pipelines") or {}, "pipelines"), self.log)
        self.pipelines = pipelines if self.actions else None  # tasks learned from use
        if self.pipelines and made_ask:
            self.pipelines.ready_made = [*(["reading your homework, lessons and tests from Toddle"] if actions.toddle else []),
                                         "playing things on Spotify", "opening your Obsidian vaults"]
        from .screen_help import make_screen_help

        self.screen_help = make_screen_help(cfg)  # questions about what is on the screen
        from .circling import make_circling
        from .show_how import make_show_how

        self.circling = make_circling(cfg)  # and about what the user draws round on it
        from .photo import make_photos

        self.photos = make_photos(cfg)  # and about a photo from their phone
        if self.photos:
            self.photos.there = lambda: bool(self.away_speaker) and not getattr(self.away_speaker, "computer", False)
        from .vision import make_vision

        self.vision = make_vision(cfg, self.services)  # names on what their phone's camera sees
        if self.vision:
            self.vision.there, self.vision.log = self.photos.there, self.log
            self.vision.language = lambda: getattr(self.tongues.by(self.tongues.stay), "language", "") if self.tongues.stay else self._names_in
        self._names_in = ""  # the language, if not English, they last asked in with the camera open
        from .past_papers import make_past_papers

        self.past_papers = make_past_papers(cfg, self.photos, self.files)  # marking a past paper from photos of the answers
        if self.past_papers:
            self.photos.gone = self.past_papers.drop
        self.handwriting = None  # typing up photographed handwriting (handwriting.py), once the index of notes is there
        from .paper_scan import make_paper_scans

        self.paper_scans = make_paper_scans(cfg, self.photos)  # photos of a letter as a clean PDF
        if self.paper_scans and self.file_jobs:
            self.paper_scans.find_folder = self._folder_called
        self.showing = make_show_how(cfg, self.services)  # "show me how to ...", circling what to click next
        from .whiteboard import make_whiteboard

        self.whiteboard = make_whiteboard(cfg)  # explaining with a drawing
        from .sketch import make_sketches

        self.sketches = make_sketches(cfg)  # and making a clean one of what the user drew on their iPad
        if self.sketches:
            self.sketches.there = lambda: bool(self.away_speaker) and not getattr(self.away_speaker, "computer", False)
            self.sketches.photos, self.sketches.solids, self.sketches.whiteboard = self.photos, self.solids, self.whiteboard
        self._last_usage = None
        self.history = Conversation(maxlen=int(codex.get("history_turns", 6)))
        from .quiz import make_quiz

        from .vault_answers import make_vault_answers
        from .vault_index import make_library

        library = make_library(cfg)  # the index of the user's own notes
        from .handwriting import make_handwriting

        self.handwriting = make_handwriting(cfg, self.photos, library)
        self.vault = make_vault_answers(cfg, library, start=getattr(getattr(actions, "pc", None), "_start", None))
        self.vault_maker = None  # "build me a vault for biology from this folder" (vault_maker.py)
        if made_ask:
            from .vault_maker import make_vault_maker

            self.use_vault_maker(make_vault_maker(cfg, self.services, files, getattr(getattr(actions, "pc", None), "_start", None), self._picked, library))
        self.maker = None  # "make me slides about the water cycle", "put these invoices in a spreadsheet" (maker.py)
        if made_ask:
            from .maker import make_maker

            self.use_maker(make_maker(cfg, self.services, files, getattr(getattr(actions, "pc", None), "_start", None), self._picked, self.research, getattr(self, "weather", None), self._talk_in_full, getattr(self, "pictures", None), lambda: self.memory))
            from .finish_this import make_finisher

            self.use_finisher(make_finisher(cfg, self.services, actions, files, lambda: self.memory) if made_actions else None)  # "finish this"
        self.gadgets = None  # "make me a grade calculator", a little tool on his own display (gadgets.py)
        if actions:
            from .gadgets import make_gadgets

            self.use_gadgets(make_gadgets(cfg, self.services, keep=made_ask))
        self.workshop = None  # "design me a phone stand", a solid thing for a 3D printer (workshop.py)
        if actions:
            from .workshop import make_workshop

            self.use_workshop(make_workshop(cfg, self.services, getattr(getattr(actions, "pc", None), "_start", None), keep=made_ask))
        from .scan import make_scan

        self.scan = make_scan(cfg, self.workshop)  # "scan this": a film from their phone becomes a design there
        if self.scan:
            self.scan.connected = lambda: bool(self.phone and self.phone.phones)
        from .lab_results import make_results

        self.lab_results = make_results(self)
        self.lab = None  # "show me a beam with a weight on it", "now double the weight": physics on his own display (lab/)
        if actions:
            from .lab import make_lab

            self.use_lab(make_lab(cfg))
        self.dreams = None  # "build me a world where the mountains are glass", to fly through (dream.py)
        if actions:
            from .dream import make_dreams

            self.use_dreams(make_dreams(cfg, self.services, keep=made_ask))
        from .revision import TestDates

        self.quiz = make_quiz(cfg, notes, recent=lambda: self.history, library=library, papers=self.past_papers.last if self.past_papers else None,
                              tests=TestDates(getattr(actions, "toddle", None), getattr(getattr(self.ias, "dates", None), "toddle", None)))
        from .mock_exam import MockExam

        self.mock_exam = MockExam(self.quiz, focus, self.photos, cfg.path(cfg.codex.get("workspace", "./workspace"))) if self.quiz else None
        self.palaces = None  # "make me a memory palace on enzymes", walked through and tested in (palace.py)
        if made_ask:
            from .palace import make_palaces

            self.use_palaces(make_palaces(cfg, self.services, self.vault, self.quiz))
        from .flashcards import Flashcards
        from .word_list import WordList

        self.flashcards = Flashcards(self, cfg.path(cfg.codex.get("workspace", "./workspace"))) if self.quiz else None
        self.word_list = WordList(self) if self.quiz and (cfg.raw.get("word_list") or {}).get("enabled", True) else None
        from .exam_season import make_exam_season

        self.exam_season = make_exam_season(cfg, self, keep=made_ask)  # a daily revision plan from the exam dates, shifting with marks
        from .debate import make_debate

        self.debate = make_debate(cfg, recent=lambda: self.history, manner=lambda: self.cast.about() if self.cast.on else "")
        from .presenting import make_coach

        self.coach = make_coach(cfg, lambda: self.lessons, manner=lambda: self.cast.about() if self.cast.on else "", woken=lambda: self.woken_at, recent=lambda: self.history)  # "help me practise my presentation"
        from .mind_map import make_mind_maps

        self.mind_maps = make_mind_maps(cfg, lambda: self.lessons, self.services if made_ask else None)  # "make a mind map while I talk"
        if self.mind_maps:
            self.mind_maps.still = lambda: bool(self.history) and self.history.last() == clean_for_speech(self.mind_maps.said)
        from .council import make_council

        self.council = make_council(cfg, recent=lambda: self.history, chair=lambda: self.cast.who, spoke_at=lambda: self.cast.spoke_at)  # all three of them about one decision
        from .chess import make_chess

        self.chess = make_chess(cfg)  # a game against whoever has the voice
        self.aloud = self.narrator = None  # reading aloud (aloud.py). The narrator, which has the voice, is set by main
        if made_actions:
            from .aloud import make_aloud

            self.use_aloud(make_aloud(cfg, actions, files, self.vault))
        from .interpreter import MODELS, make_tongues

        # the languages he is spoken to in besides English
        self.tongues = make_tongues(cfg, lambda options: self.services.ask_fn({**MODELS, **options}, "languages"), notes, lambda: self.history)
        self.shared = None  # the same memory on two computers (shared.py), once main has everything running
        self.move_to_other = None
        self.other = None  # asking the other one to do things (other_computer.py), likewise
        self.memory = None  # what he has picked up about the user on earlier days (memory.py)
        if made_ask:
            from .memory import make_memory

            self.use_memory(make_memory(cfg, self.services.ask_fn(cfg.raw.get("memory") or _MEMORY_MODELS, "memory"), notes, self.log))
        self.corrections = None  # "stop showing me that", once and for all (corrections.py)
        if made_ask:
            from .corrections import make_corrections

            self.use_corrections(make_corrections(cfg, self.services.ask_fn(cfg.raw.get("corrections") or _MEMORY_MODELS, "corrections"), self.log))
        self.taste = None  # how the user likes things written, from what they change in his drafts (taste.py)
        if made_ask:
            from .taste import make_tastes

            self.use_taste(make_tastes(cfg, self.services.ask_fn(cfg.raw.get("taste") or _MEMORY_MODELS, "taste"), self.log))
        self.my_notes = None  # the user's own notes, "note this down" (my_notes.py)
        if made_ask:
            from .my_notes import make_my_notes

            self.use_my_notes(make_my_notes(cfg, getattr(getattr(actions, "pc", None), "_start", None)))
        from .recording_notes import make_recordings
        from .video_captions import VideoCaptions

        self.video_captions = make_recordings(cfg, self.services, self.file_jobs, actions, VideoCaptions) if made_ask else None
        self.recording_notes = make_recordings(cfg, self.services, self.file_jobs, actions) if made_ask else None
        self.lessons = None  # notes from a lesson he listens to (lessons.py)
        if made_ask:
            from .lessons import make_lessons

            self.lessons = make_lessons(cfg, self.services.ask_fn(cfg.raw.get("lessons") or {"claude": {"model": "opus", "effort": "medium"}, "prefer": "claude"}, "lessons"),
                                        getattr(getattr(actions, "pc", None), "_start", None))
            if self.lessons:
                self.lessons.runner = actions
        self.podcasts = None  # an episode on the user's own notes, he and Friday talking it through (podcast.py)
        if made_ask:
            from .podcast import make_podcasts

            self.use_podcasts(make_podcasts(cfg, self.services, self.vault, self.aloud))
        self.between = None  # interprets between two people (between.py)
        if made_ask:
            from .between import make_between

            self.between = make_between(cfg, lambda options: self.services.ask_fn(options, "interpreting"), self.tongues)
            if self.between:
                self.between.keep = self._ready_to_interpret
        self.discord_call = None  # comes into the user's Discord call, where anyone may ask him things (discord_call.py)
        if made_ask:
            from .discord_call import make_discord_call

            self.discord_call = make_discord_call(cfg, lambda options: self.services.ask_fn(options, "discord_call"))
            if self.discord_call and self.selection:
                self.discord_call.copied, self.discord_call.copy = self.selection.desk.copied, self.selection.desk.put_on_clipboard
        from .between import make_between as ears_and_voices
        from .partner import make_partner

        # "practise Spanish with me": a conversation in another language, put right and made harder as they go
        self.partner = make_partner(cfg, self.between or ears_and_voices(cfg, lambda options: None, self.tongues, always=True), recent=lambda: self.history,
                                    manner=lambda: self.cast.about() if self.cast.on else "")
        if self.partner:
            self.tongues.practising = self.partner.listening
        self.replays = None  # goes through a clip after the match (replays.py)
        if made_ask:
            from .replays import make_replays

            self.replays = make_replays(cfg, self.services.ask_fn(cfg.raw.get("replays") or {"claude": {"model": "opus", "effort": "medium"}, "prefer": "claude"}, "replays"))
        from .hum_it import make_hum_tracks

        self.hum_tracks = make_hum_tracks(cfg, self)
        self.reels = None  # the week's best clips, cut to the beat (reels.py)
        if made_ask:
            from .reels import make_reels

            self.reels = make_reels(cfg)
        self.new_pc = None  # another computer set up like the old one (new_pc.py)
        if made_ask:
            from .new_pc import make_new_pc

            self.new_pc = make_new_pc(cfg, lambda: getattr(getattr(self, "apps", None), "installer", None), native=bool(made_actions))
        from .shown import make_shown

        self.shown = make_shown(cfg, self.services.ask_fn(cfg.raw.get("shown") or {"claude": {"model": "sonnet", "effort": "low"}, "prefer": "claude"}, "shown"), actions) if made_actions else None  # "watch me"
        if self.shown:
            self.use_shown(self.shown)
        from .heard_names import make_heard_names
        from .mac_contacts import MacContacts
        from .notes import Notes

        from .my_voice import make_my_voice
        from .turn_end import make_turn_end

        self.turn_end = make_turn_end(cfg, keep=made_ask)  # hears when the user has finished talking
        self.my_voice = make_my_voice(cfg, keep=made_ask)  # tells the user's voice from other people's
        self.heard_names = make_heard_names(cfg, notes, keep=made_ask,  # people's names, once a mishearing was corrected
                                            contacts=getattr(getattr(actions, "messages", None), "contacts", None))
        from .what_heard import make_what_heard

        self.what_heard = make_what_heard(cfg, self.heard_names, actions, keep=made_ask)  # "what did you hear?", and the right words instead
        self.mac_contacts = MacContacts(self)
        if isinstance(notes, Notes):
            notes.for_speech = self.mac_contacts.hints
        if actions:
            actions.signer.notes = notes
            actions.signer.said = lambda: f"{self.history.said()}\n{actions.heard}"
        self._planner: dict = {}  # the Claude kept waiting for the next plan, if they go to Claude
        self._marker: dict = {}  # and for the next quiz answer
        self.services.on_usage = self._ready_to_plan
        self._ahead: _Ahead | None = None  # a plan already being written, in case it is wanted
        self._job_said = ""  # the last request that ran steps on the PC
        self._lock_chat = None  # timestamps only, for repeating a chat during the same private display session
        self._steps_run: deque = deque(maxlen=self.history.maxlen)  # (said, answered, steps) of what he has just done
        self.recovery = Recovery(self.services, str(cfg.raw.get("user_name", "sir")))  # "is everything working?", and the internet coming back
        self.recovery.outlook, self.recovery.waiting_for = getattr(actions, "outlook", None), lambda: self.failed
        from .offline_later import make_offline_later

        self.offline_later = self.recovery.later = make_offline_later(cfg, self, keep=made_ask)
        if actions:
            actions.offline_later = self.offline_later
        self.failed: str | None = None  # the last request that failed, for "try again"
        self._weather_elsewhere: tuple = ("", None)  # the place last asked about, and that exchange
        self._asked_at = 0.0  # when the planner asked for something it needs ("Which Omar?")
        self.asked_now = None  # the round of the request he is answering now, whichever thread asks: "stop" leaves it
        self.rounds = threading.local()  # .now: the round a thread is answering in (going_on.py), if the user could still add to it
        self._failed_change: str | None = None  # and the draft it was changing, if it was
        self._resume_change: str | None = None
        self.own_sound = None  # an OwnSound (own_sound.py), once there is a screen to switch it back on with
        self.stage = None  # what is on the HUD (hud/stage.py), set when there is one
        self.show_off = show.Show()
        self.gaming = None  # game mode (gaming.py), set by main
        from .welcome_back import make_welcome_back

        self.welcome_back = make_welcome_back(cfg, keep=made_ask)
        if self.projects:
            self.projects.hold_answer = self.welcome_back.holds
        self.woken_at = 0.0  # when he last heard his name
        self.hands = None   # hand gestures at the webcam (hands/), set by main
        from .another_way import make_ways
        from .deeds import make_deeds
        from .went_wrong import WentWrong
        from .recheck import Recheck

        self.went_wrong = WentWrong(self) if (cfg.raw.get("went_wrong") or {}).get("enabled", True) else None

        self.ways = make_ways(cfg)  # "try it another way"
        self.deeds = make_deeds(cfg, self, keep=made_ask)  # what he has really done, for "undo that" and "what did you do today?"
        if self.phone:
            self.phone.buttons.deeds = self.deeds
        for feature in (self.mock_exam, self.mind_maps):
            if feature:
                feature.deeds = self.deeds
        self.recheck = Recheck(self)

        from .downloads import Downloads
        from .game_tuner import make_game_tuner
        from .tab_cleaner import make_tab_cleaner

        self.game_tuner = make_game_tuner(cfg, self)  # "make this game run smoother"
        self.tab_cleaner = make_tab_cleaner(cfg, self, native=bool(made_actions and made_ask))
        from .clean_slate import make_clean_slate

        self.clean_slate = make_clean_slate(cfg, self, native=bool(made_actions and made_ask))  # "clean slate protocol"
        from .privacy_sweep import make_privacy_sweep

        self.privacy = make_privacy_sweep(cfg, self, native=bool(made_actions and made_ask))
        from .wifi_devices import make_wifi_devices

        self.wifi = make_wifi_devices(cfg, self, native=bool(made_actions and made_ask))  # "who's on my Wi-Fi?"
        from .changed import make_changed

        self.changed = make_changed(cfg, self, native=bool(made_actions and made_ask))  # "what changed on my PC?"
        from .app_manager import make_app_manager

        self.apps = make_app_manager(cfg, self, native=bool(made_actions and made_ask))  # "install OBS", "update all my apps"
        if self.phone and self.apps:
            self.phone.install = self.apps.offer
        self.use_repairs(getattr(actions, "repairs", None))
        self.help_friends()
        from .game_server import make_game_server

        self.game_server = make_game_server(cfg, self, native=bool(made_actions and made_ask))  # "host a Minecraft server for us"
        from .mods import make_mods

        self.mods = make_mods(cfg, self, native=bool(made_actions and made_ask))  # "add Sodium to Minecraft"
        if self.mods:
            self.mods.page = self._page_for_mods
        self.downloads = Downloads(self)
        from .ask_my_files import FileAnswers
        from .black_out import BlackOut
        from .photo_finder import PhotoFinder
        from .double_photos import DoublePhotos
        from .double_files import DoubleFiles
        from .screenshot_brain import Screenshots
        from .versions import Versions
        from .compare_documents import CompareDocuments
        from .same_letter import SameLetter
        from .compare_folders import CompareFolders

        self.file_answers = FileAnswers(self) if actions else None
        self.screenshots = Screenshots(self)
        from .copy_picture import CopyPicture
        from .what_colour import WhatColour

        self.what_colour = WhatColour(self)
        self.copy_picture = CopyPicture(self) if (cfg.raw.get("copy_picture") or {}).get("enabled", True) else None
        self.photo_finder = PhotoFinder(self)
        self.double_photos = DoublePhotos(self)
        self.double_files = DoubleFiles(self)
        self.black_out = BlackOut(self)
        self.versions = Versions(self)
        self.compare_documents = CompareDocuments(self)
        self.same_letter = SameLetter(self)
        self.compare_folders = CompareFolders(self)
        from . import timeline

        self.timeline = timeline if (cfg.raw.get("timeline") or {}).get("enabled", True) else None
        from .backups import Backups
        from .self_backup import SelfBackup

        from .sign_it import make_sign_it

        self.sign_it = make_sign_it(cfg, self)  # "sign this PDF": a copy with their signature on it, after they have seen the page
        if self.phone:
            self.phone.signing = self.sign_it
        self.self_backup = SelfBackup(self)
        self.backups = Backups(self)  # a second copy of the user's IAs and what they name
        if self.file_jobs:
            self.file_jobs.deeds = self.deeds
        if self.file_moves:
            self.file_moves.tidy = self.downloads
        if self.looks:
            self.looks.deeds = self.deeds
        if actions:
            actions.deeds, actions.brain = self.deeds, self
        from .always_allow import make_always_allow

        self.always_allow = make_always_allow(cfg, self, ask=made_ask)  # "always allow": he stops asking first
        if self.skills:
            self.skills.own_words = lambda: self.always_allow.said()[-1:]  # which finished jobs really were revisions
        from .clips import make_clips
        from .recording import Recorder

        self.clips = make_clips(cfg, self)  # "clip that", in a game
        self.recordings = Recorder(self)
        if self.replays:
            self.replays.clips, self.replays.quiet, self.replays.picked = self.clips, self._music_off, self._picked
            self.replays.game = lambda: (self.gaming.playing if self.gaming else None) or ""
            self.replays.far = lambda: bool(self.away_speaker) and not getattr(self.away_speaker, "computer", False)
        if self.reels:
            self.reels.replays, self.reels.runner, self.reels.picked, self.reels.opener = self.replays, actions, self._picked, getattr(getattr(actions, "pc", None), "_start", None)
            self.reels.game = lambda: (self.gaming.playing if self.gaming else None) or ""
            self.reels.far = lambda: bool(self.away_speaker) and not getattr(self.away_speaker, "computer", False)
        self.use_new_pc(self.new_pc)
        from .missed import make_missed

        self.missed = make_missed(cfg, self)  # "what did he just say?", in a film or a call
        from .rewind import make_rewind

        self.rewind = make_rewind(cfg, self, getattr(getattr(self.whats_open, "eyes", None), "desktop", None))  # "what was on my screen ten minutes ago?"
        if self.rewind:
            self.rewind.did = lambda what: self.deeds.finished(what, [self.rewind.saved_picture], self.deeds.group)
        from .mac.apple_apps import make_apple_apps

        self.apple_apps = make_apple_apps(self)
        if self.workspaces and self.apple_apps:
            self.workspaces.mac_focus = self.apple_apps.focus
        from .screen_share import make_screen_share

        self.screen_share = make_screen_share(cfg, self, getattr(getattr(self.whats_open, "eyes", None), "desktop", None))  # "I'm sharing my screen"
        from .present_with_me import LiveShow

        self.live_show = LiveShow(self)
        if self.phone:
            self.phone.live_show = self.live_show
        from .subtitles import make_subtitles

        self.subtitles = make_subtitles(cfg, self)  # what the PC plays, in English under it
        from .room_ears import make_room_ears

        self.room_ears = make_room_ears(cfg, keep=made_ask)  # the doorbell and the user's name, with headphones on
        self.big_jobs = usage.BigJobs(self)
        self.big_jobs.attach()
        for background in (self.research, self.legion, self.skills, self.plugins, self.lessons, self.vault_maker, self.maker, self.workshop, self.gadgets, self.podcasts, self.palaces, self.errands, self.replays, self.reels, self.deals, self.new_pc, self.scam_check):
            if background:
                background.deeds = self.deeds
                background.did = self.deeds.finished if background is not self.workshop else self._design_done if background is not self.gadgets else self._tool_done
                background.resets = lambda: self.services.resets_at(CLAUDE)
        if self.one_jobs:
            self.one_jobs.deeds = self.deeds
        for looks in (self.research, self.legion, self.deals, self.scam_check):  # these go to whichever of the two is there
            if looks and self.services.web:
                looks.resets = self.services.web.resets_at
        if self.workshop:
            self.workshop.saved = lambda what, files: self.deeds.finished(what, files)
        from .week import make_week

        from .paper import make_paper

        self.paper = make_paper(cfg, self, opener=getattr(getattr(actions, "pc", None), "_start", None) if made_actions else None, keep=made_ask)  # "print my paper"
        if actions:
            actions.paper = self.paper
        self.week = make_week(cfg, self, keep=made_ask)  # "show my week", and by itself on Fridays
        from .my_day import make_my_day

        self.my_day = make_my_day(cfg, self, keep=made_ask)  # "where did my day go?"
        from .diary import make_diary

        self.use_diary(make_diary(cfg, self, self.services.ask_fn(cfg.raw.get("diary") or {"claude": {"model": "opus", "effort": "low"}, "prefer": "claude"}, "diary") if made_ask else None, keep=made_ask))
        from .cite import make_citer
        from .collect_sources import Sources
        from .references.check import Check as ReferenceCheck
        from .school_bag import make_school_bag
        from .word_count import make_word_count

        self.citer = make_citer(cfg, self, keep=made_ask)  # "cite this page"
        self.sources = Sources(self, keep=made_ask) if self.citer and actions else None
        refs = cfg.raw.get("check_references") or {}
        self.check_references = ReferenceCheck(self, refs) if actions and refs.get("enabled", True) else None
        self.word_count = make_word_count(cfg, self)  # "how many words is this?"
        self.bag = make_school_bag(cfg, actions.toddle if actions else None, keep=made_ask)  # "what do I need for school tomorrow?"
        if self.bag:
            self.bag.away = lambda day: bool(self.trips and self.trips.brief(day))
        if self.briefing:
            self.briefing.bag = self.bag
        from .trackers import make_trackers

        from .needle import make_needle

        pc = getattr(actions, "pc", None)
        self.needle = make_needle(cfg, pc.spotify_playlists if hasattr(pc, "spotify_playlists") else lambda: [], keep=made_ask) if actions else None  # "drop my needle"
        self.trackers = make_trackers(cfg, keep=made_ask)  # "track my uni applications"
        if self.trackers:
            self.trackers.ias = self.ias
        if self.briefing:
            self.briefing.trackers = self.trackers
        if actions:
            actions.trackers = self.trackers
        from .group_projects import make_group_projects

        self.group_projects = make_group_projects(cfg, self, (lambda prompt, schema: self.services.ask(cfg.routes[self.actions_route], self.services.choose(cfg.routes[self.actions_route])[0], prompt,
                                                                                                      sandbox="read-only", output_schema=schema, no_tools=True).text) if actions and self.actions_route in cfg.routes else None, keep=made_ask)
        if self.briefing:
            self.briefing.group_projects = self.group_projects
        if actions:
            actions.group_projects = self.group_projects
        from .bills import make_bills

        self.bills = make_bills(cfg, self, keep=made_ask)  # "I paid 40 for dinner with Omar and Sara"
        if actions:
            actions.bills = self.bills
        if self.bills:
            self.bills.still = lambda said: bool(self.history) and shown(self.history.last()) == clean_for_speech(said)
        if self.bills and actions and self.actions_route in cfg.routes:
            route = cfg.routes[self.actions_route]
            cfg.routes[self.actions_route] = replace(route, description=(
                f"{route.description} Also money between the user and their friends: a bill somebody paid for several, who owes whom, who has paid back, and a reminder to pay."))

        from .run_out import make_run_out

        self.run_out = make_run_out(cfg, self, keep=made_ask)  # "my passport runs out on 14 March 2031"
        if self.briefing:
            self.briefing.run_out = self.run_out
        if self.group_projects and actions and self.actions_route in cfg.routes:
            route = cfg.routes[self.actions_route]
            cfg.routes[self.actions_route] = replace(route, description=(
                f"{route.description} Also running a group project: who is in it, splitting the work, who owes what by when, and reminders to the others."))
        if self.trackers and actions and self.actions_route in cfg.routes:
            route = cfg.routes[self.actions_route]
            cfg.routes[self.actions_route] = replace(route, description=(
                f"{route.description} Also keeping track of anything the user is working on as a list, such as uni applications: its dates, its steps and what is next."))
        from .needs import make_needs

        from .wake_up import make_wake_up

        self.wake_up = make_wake_up(cfg, self, keep=made_ask)  # "wake me up like Tony Stark at 7"
        self.needs = make_needs(cfg, self)  # "what needs me?", on the home screen and the phone too
        self.room = self._make_room(cfg, keep=made_ask) if actions else None  # "open project Jarvis"
        from .walk import make_walk

        self.walk = make_walk(cfg, self, keep=made_ask)
        from .known import make_known

        self.known = make_known(cfg, self)  # "show me what you know about me", with a way to delete any of it
        from .helpers import Helpers

        self.helpers = Helpers(self)
        from .threads import Threads

        self.threads = Threads(self)  # several longer jobs at once, each by its name
        if self.errands:
            from .thread_page import ThreadPage

            ThreadPage(self.errands, lambda: self.stage)  # "show me the economics IA": what is done of it, what happened, and a line to tell it something
        from .cast import Cast
        from .own_character import make_own

        own = make_own(cfg, keep=made_ask)  # the character the user made up, if they did
        self.cast = Cast(cfg.raw.get("assistant_name", "Jarvis"), cfg.raw.get("user_name", "sir"), str(cfg.raw.get("user_real_name", "") or ""),
                         home=str(cfg.raw.get("starts_as") or "jarvis").lower(), own=own)
        self.cast.lately = self._lately_said
        self.cast.keep = lambda who: self.settings.change("starts_as", who)["ok"]
        if self.council:
            self.council.keep = lambda on: self.settings.change("council.on_decisions", on)["ok"]
        self.tongues.join(self.cast)
        personality.translated = lambda: self.tongues.now is not None
        from .guide import make_guide

        from .show_first import ShowFirst

        self.show_first = ShowFirst(self) if actions and (cfg.raw.get("show_first") or {}).get("enabled", True) else None
        self.guide = make_guide(cfg, self, keep=made_ask)  # "what can you do?", and now and then a tip
        if self.actions:
            self.actions.in_known_words = self._own_feature
        self._plan_tools = None  # the actions the last plan could use
        self._checked = None, []  # the last wording of a model's that was checked, and what may be done of it (asked_for)
        self._in_full = (None, "")  # the last answer kept, and all of it: an essay is on the display, and only "it's on your display" is said
        self._offered = ""         # the known wording that came nearest to it, to ask them about
        self._not_that = ""        # for the plan of a request that was put as one of his features and isn't: what it was put as
        from .settings import Settings

        from .sound_choice import ByVoice
        from .sound_devices import HIS
        from .style import Style

        self.doing = self.morning = None  # what a crash would cut off (cut_off.py), and "check my sign-ins" (morning_check.py): both need the real workspace
        if made_ask and actions:
            from .cut_off import make_doing
            from .morning_check import make_morning_check

            self.doing, self.morning = make_doing(cfg), make_morning_check(cfg, self)
            self.morning.switch = lambda on: self.settings.change("morning_check.enabled", on)
            self.recovery.found = self.morning.troubles
        self.fixes = None  # putting right what fails in his own code, at night, and only in at a yes (fixes.py)
        if made_ask and made_actions:
            from .fixes import make_fixes

            self._mend(make_fixes(cfg, self.services, getattr(actions, "updates", None)))
        self.self_test = None  # trying himself out at night (self_test.py), which needs the real computer
        if made_ask and made_actions:
            from .self_test import make_self_test

            self.self_test = make_self_test(cfg, self)
            self.self_test.switch = lambda on: self.settings.change("self_test.enabled", on)
            if self.fixes:
                self.self_test.fault = lambda error, trace: self.fixes.seen("self_test", {"error": error, "traceback": trace})
            self.recovery.found = lambda: [*(self.morning.troubles() if self.morning else []), *self.self_test.troubles()]
        if self.update_reminders:
            self.update_reminders.switch = lambda on: self.settings.change("updates.remind", on)
        from .recorded_voice import make_recorded_voice
        from .voice_recording import make_voice_recording

        self.recorded_voice = make_recorded_voice(cfg, keep=made_ask)  # a voice the user read to him, to speak in
        self.voice_recording = make_voice_recording(cfg, self.recorded_voice)
        from .voice_send import VoiceSender

        self.voice_sender = VoiceSender(self) if self.actions else None
        if self.game_server:
            self.game_server.needs = lambda mb: self.recorded_voice.aside(mb) if mb else self.recorded_voice.back()
        self.settings = Settings(cfg, self)  # "show me your settings", and the page of them on his screen
        self.style = Style(self.settings)
        self.sound_devices = ByVoice(self.settings.change, user=cfg.raw.get("user_name", "sir"), far=self._from_elsewhere)  # "use the webcam microphone"
        if self.actions and self.actions.sound:
            self.actions.sound.own_voice = lambda: HIS.target("voice")
        self.voice_recording.choose = self.style.set_voice
        self.voice_recording.able = lambda: self.settings.speaker is None or bool(getattr(self.settings.speaker, "can_be_recorded", False))
        self.voice_recording.show = self._show_line
        self.voice_recording.shows = lambda: self.stage is not None
        self.voice_recording.covered = lambda: bool(self.stage and self.stage.presenting)
        from .character_maker import make_maker

        self.maker_of_characters = make_maker(cfg, own, self)  # "make me a character called Nova" (own_character.py)
        if own:
            own.changed, own.people = self._own_changed, self.maker_of_characters.people
            self.cast.people = own.people
            self._own_name, self._was_home = (own.design or {}).get("name", ""), ""
            self.maker_of_characters.show = self._show_own  # "call yourself Nova", "use Emma's voice"
        self.moods.settings = self.settings

    def _make_room(self, cfg, keep: bool):
        from .actions import Action, noted
        from .project_room import make_room
        from .projects import make_projects

        def link(name: str, session: str):
            """Another project, linked by telling him so."""
            fresh = make_projects(cfg, self.services.claude, more=self.room.links)
            if self.projects is None:
                fresh.hold_answer = self.welcome_back.holds
                fresh.announce = lambda text: self.room.announce and self.room.announce(unkept(text), why="one of the user's Claude projects answered", urgent=False)
                self.projects = self.actions.projects = fresh
            else:
                self.projects.projects = fresh.projects
            return self.projects

        room = make_room(cfg, self.projects, self.services.claude, link, self.services, getattr(self.actions.pc, "open_url", None), keep)
        if room:
            room.on_sent = lambda name, message: noted.after_yes(self.actions, Action("project_send", name, text=message), "Sent", {})
        return room

    def _about_projects(self, text: str) -> Reply | None:
        """ "Open project Jarvis", "show me what suggestion two would look like", "build it" (project_room.py). A pipeline with this phrase comes first."""
        if not self.room or self.quizzing() or (self.pipelines and (self.pipelines.match(text) or self.pipelines.teaching(text))):
            return None
        off = self.projects.call_off(text) if self.projects and not self.actions.awaiting() else None
        if off:  # a message that waits for a new link
            self.actions.moved_on()
            self.history.append((text, off))
            return Reply(text=off, spoken=off, decision=Decision("instant", "one of your Claude projects"), model="instant", details={"local": "project_screen"})
        said = self.room.handle(text, asking=bool(self.actions.awaiting() and not self.actions.pending.parked))
        if not said and not self.room.action:
            return None
        self.actions.moved_on()
        self.actions.trace = []
        if not said:
            from .actions import Plan

            return self._did(text, self.actions.run(Plan(actions=[self.room.action])), "one of your Claude projects", "project_screen")
        self.history.append((text, said))
        return Reply(text=said, spoken=clean_for_speech(said), decision=Decision("instant", "one of your Claude projects"), model="instant", details={"local": "project_screen"})

    def _lately_said(self) -> tuple[str, bool]:
        """The last exchange, and whether a question waits for its answer: "Friday" may then be the day (see cast.py)."""
        said, answer = self.history[-1] if self.history else ("", "")
        return "" if said.startswith("(asked for ") else f"{said}\n{answer}", bool(self.actions and self.actions.awaiting())

    def show_on(self, stage):
        """Give Jarvis a display: he can put things up, and what he does is shown."""
        self.stage = stage
        self.guest.curtain()
        stage.attach(self.actions)
        self.helpers.attach(stage)
        self.guide.stage, stage.guide = stage, self.guide.picture
        self.settings.stage, stage.settings = stage, self.settings.picture
        if self.phone:
            self.phone.stage = stage
        if self.remote:
            self.remote.stage = stage
        if self.showing and getattr(stage, "overlay", None):
            self.showing.overlay = stage.overlay  # one of those is enough
        window = getattr(stage, "own_window", None)
        if window and self.workspaces:
            self.workspaces.unfill = window.unfill
        centre = getattr(stage, "centre", None)
        if centre:
            centre.brain, centre.workspaces = self, self.workspaces
            centre.own_monitor = getattr(getattr(self.actions, "screen", None), "own", None)
            alerts = getattr(getattr(getattr(self.actions, "messages", None), "chats", None), "alerts", None)
            if alerts and centre not in alerts.also:
                alerts.also.append(centre)  # WhatsApp's list, for the panel with the messages
        if window and self.actions and hasattr(self.actions.pc, "own_window"):
            self.actions.pc.own_window = window.folder
        if self.files:
            self.files.stage = stage
        if self.file_moves:
            self.file_moves.stage = stage
        if self.aloud:
            self.aloud.show = stage.reading
        if self.vault:
            from .star_map import StarMap

            self.vault.watch, stage.stars = stage.watch_notes, StarMap(self.vault.library).picture
            self.vault.on_display = True
        if self.trips:
            self.trips.stage = stage
        if self.pictures:
            self.pictures.stage, stage.pictures = stage, self.pictures
        if self.replays:
            self.replays.stage, stage.replays = stage, self.replays
        if self.palaces:
            self.palaces.stage, stage.palaces = stage, self.palaces
        for it in (self.solids, self.globe, self.heavens, self.planes, self.workshop, self.lab, self.dreams, self.missions, self.gadgets, self.palaces):
            if it:
                it.stage = stage
        if self.room:
            self.room.stage = stage
        if self.chess:
            self.chess.stage = stage
        if self.mind_maps:
            self.mind_maps.stage = stage
        stage.on_tick = self._ticked
        if self.suggestions:
            self.suggestions.stage = stage

    def use_own_sound(self, own_sound):
        """His own voice and microphone, to mute when asked (own_sound.py)."""
        self.own_sound = own_sound
        if self.actions:
            self.actions.own_sound = own_sound

    def mute_now(self, text: str) -> str | None:
        """ "Mute yourself", "unmute": done at once, whatever else is going on. None if `text` is something else."""
        if not self.own_sound or self.noting() or (self.dictation and self.dictation.on) or \
                (self.pipelines and (self.pipelines.match(text) or self.pipelines.teaching(text))):
            return None
        if self.lessons and self.lessons.on and "listen" in text.lower():
            return None  # that is about the lesson
        return self.own_sound.handle(text)

    def lay_table(self):
        """The user's iPad can be a table with things of light on it, once there is a way in for it and a display to send them to."""
        if not (self.phone and self.solids and self.stage):
            return
        from .holo_table import HoloTable
        from .phone import is_pad

        table = self.holo_table = self.phone.table = HoloTable(self.solids, self.workshop, user=self.cfg.raw.get("user_name", "sir"))
        table.stage, table.game, table.pads = self.stage, self.solids.game, lambda: any(is_pad(p) for p in self.phone.phones)
        table.here = lambda: self.away_speaker is not None and not getattr(self.away_speaker, "computer", False)

    def _about_table(self, text: str) -> Reply | None:
        """ "Open the holo table", and at it "put it on my screen", "bring it back" (holo_table.py). Before the other computer, which "send this to my Mac" could be for."""
        if not self.holo_table or self.dictation and self.dictation.on:
            return None
        said = self.holo_table.handle(text)
        if not said:
            return None
        if self.actions:
            self.actions.moved_on()
            self.actions.trace = []
        return self._did(text, said, "the holo table", "holo_table")

    def _about_own_sound(self, text: str) -> Reply | None:
        before = dict(self.own_sound.bus.muted) if self.own_sound else {}
        said = self.mute_now(text)
        if not said:
            return None
        if self.actions:
            self.actions.moved_on()
            self.actions.trace = []
            own_sound_noted(self.actions, before)
        self.history.append((text, said))
        return Reply(text=said, spoken=said, decision=Decision("instant", "my own voice and microphone"), model="instant", details={"local": "own_sound"})

    def _about_sound_devices(self, text: str) -> Reply | None:
        """ "Use the webcam microphone", "talk through my headset", "which microphone are you using?" (sound_devices.py)."""
        if self.noting() or self.dictation and self.dictation.on or self.pipelines and (self.pipelines.match(text) or self.pipelines.teaching(text)):
            return None
        said = self.sound_devices.handle(text)
        if not said:
            return None
        if self.actions:
            self.actions.moved_on()
            self.actions.trace = []
        return self._did(text, said, "my microphone and speaker", "sound_devices")

    def _ticked(self, card: dict):
        """A line was ticked by hand on the display: for whichever keeps that list."""
        with self.deeds.page("trip", "ia_plan", "exam_season"):
            if self.trips:
                self.trips.ticked(card)
            if self.ias:
                self.ias.plan.ticked(card)
            if self.exam_season:
                self.exam_season.ticked(card)

    def use_aloud(self, aloud):
        """Reads pages, notes and files aloud."""
        self.aloud = aloud
        if self.actions:
            self.actions.aloud = aloud
        if aloud and self.selection:
            self.selection.read_long = aloud.highlighted
        if aloud and self.actions and self.actions_route in self.cfg.routes:
            route = self.cfg.routes[self.actions_route]
            self.cfg.routes[self.actions_route] = replace(route, description=(
                f"{route.description} Also reading a file, a note or the page that is open out loud to the user."))

    def _reading(self, text: str, said: str | None) -> Reply | None:
        """What reading aloud has to say to this, as a reply. Often nothing: he just reads on."""
        if said is None:
            return None
        if self.actions:
            self.actions.moved_on()
            self.actions.trace = []
        if self.files and not self.aloud.log.get("asked"):
            self.files.moved_on()
        if said:
            self.history.append((text, said))
        return Reply(text=said, spoken=said, decision=Decision("instant", "reading aloud"), model="instant",
                     details={"local": "reading", **self.aloud.log})

    def _about_reading(self, text: str) -> Reply | None:
        """ "Read me the biology booklet", "pause", "go back a bit", "where were we?" """
        if not self.aloud or self.quizzing() and not self.aloud.on:
            return None
        report = (self.research.to_read(text) if self.research else None) or (self.legion.to_read(text) if self.legion else None) or (self.lessons.to_read(text) if self.lessons else None)
        if report:
            self.aloud.log = {}
            return self._reading(text, self.aloud.begin(report))
        busy = bool(self.actions and (self.actions.undone() or (self.actions.awaiting() and not self.actions.pending.parked))) or bool(self.files and self.files.waiting())
        said = self.aloud.handle(text, self.history, busy)
        self.aloud.log["asked"] = said is not None and bool(self.files and self.files.waiting())
        return self._reading(text, said)

    def use_my_notes(self, my_notes):
        """The notes the user has him write down."""
        self.my_notes = my_notes
        if my_notes and self.vault:
            my_notes.school = lambda what: bool(self.vault._best(what))
        if self.actions:
            self.actions.my_notes = my_notes
        if my_notes and self.actions and self.actions_route in self.cfg.routes:
            route = self.cfg.routes[self.actions_route]
            self.cfg.routes[self.actions_route] = replace(route, description=(
                f"{route.description} Also writing something down in the user's own spoken notes, or finding, changing or deleting one of those."))

    def noting(self) -> bool:
        """Whether the next words are a note's, or what a new skill does: the user gets longer to say them."""
        return bool(self.my_notes and self.my_notes.waiting or self.skill_maker and self.skill_maker.listening)

    def _about_my_notes(self, text: str) -> Reply | None:
        """ "Note this down", "read my notes", "delete that note". A pipeline with this phrase comes first."""
        if not self.my_notes or not self.noting() and self.pipelines and (self.pipelines.match(text) or self.pipelines.teaching(text)):
            return None
        from .vault_answers import NO_FOLDER, about_notes

        if (self.vault is None or not self.vault.library.folders) and about_notes(text) and not self.my_notes.notes() and (self.cfg.raw.get("vaults") or {}).get("enabled", True):
            return self._did(text, NO_FOLDER.format(self.cfg.raw.get("user_name", "sir")), "about your notes", "vault")
        said = self.my_notes.handle(text, self.history)
        if said is None:
            return None
        if self.actions:
            self.actions.moved_on()
            self.actions.trace = []
        if self.files:
            self.files.moved_on()
        self._asked_at = 0.0
        self.history.append((text, said))
        return Reply(text=said, spoken=clean_for_speech(said), decision=Decision("instant", "your own notes"), model="instant",
                     card=self.my_notes.card, details={"local": "my_note"})

    def _about_texts(self, text: str) -> Reply | None:
        from .actions.pc import ActionError

        saved = self.reusable_texts
        waiting = saved.waiting()
        if not waiting and (self.noting() or self.quizzing() or self.dictation and self.dictation.on or
                            self.pipelines and (self.pipelines.match(text) or self.pipelines.teaching(text))):
            return None
        here = not (self.away_speaker or self.on_schedule or self.perhaps_not_me or self.always_allow.standing_in)
        try:
            if waiting:
                said = saved.answer(text, here)
            else:
                recent = saved.at == self.history.at and time.monotonic() - self.history.at < 120
                said = saved.handle(text, here, recent)
        except ActionError as e:
            said = str(e)
        except OSError:
            said = "I couldn't read or change that saved text."
        if not said:
            return None
        self.history.append(("(answered about a saved text)" if waiting else text, hidden(said, UNSEEN)))
        saved.at = self.history.at
        return Reply(text=said, spoken=clean_for_speech(said), decision=Decision("instant", "your saved texts"), model="instant",
                     card=saved.card, details={"local": "reusable_texts"})

    def use_copied(self, copied):
        self.copied = copied
        if copied:
            copied.open_url = getattr(getattr(self.actions, "pc", None), "open_url", None)
            copied.did = lambda what, how: self.deeds.did(what, how, small=bool(how), kept=False,
                                                         why="" if how else "I have no safe copy of the previous clipboard")
            copied.cleared = lambda: self.stage and self.stage.take_down("copied")

    def _about_copied(self, text: str) -> Reply | None:
        """ "Paste the link I copied before lunch", "what did I copy today?". A pipeline with this phrase comes first."""
        if not self.copied or self.quizzing() or (self.pipelines and (self.pipelines.match(text) or self.pipelines.teaching(text))):
            return None
        if self.on_schedule or self.away_speaker:  # only for someone who is there with it
            from .copied import parse

            if not parse(text, self.copied.now()):
                return None
            said = f"What you copied is only for when you're at the computer, {self.cfg.raw.get('user_name', 'sir')}."
            self.copied.card = None
        else:
            said = self.copied.handle(text, asking=bool(self.actions and self.actions.awaiting() and not self.actions.pending.parked))
        if not said:
            return None
        if self.actions:
            self.actions.moved_on()
            self.actions.trace = []
        if self.files:
            self.files.moved_on()
        self.history.append((text, said))
        return Reply(text=said, spoken=clean_for_speech(said), decision=Decision("instant", "what you copied today"), model="instant",
                     card=self.copied.card, details={"local": "copied"})

    def use_had_open(self, had):
        self.had_open = had
        if had:
            desk = getattr(self.selection, "desk", None)
            had.open = lambda e: self.whats_open.open_one(e, self.workspaces)
            had.copy = desk.put_on_clipboard if desk else None
            had.did = lambda what: self.deeds.did(what, small=True, kept=False)

    def _looks_back(self, text: str) -> bool:
        """Whether what was open may be asked about now. A pipeline with this phrase comes first."""
        return bool(self.had_open) and not (self.dictation and self.dictation.on) and not self.quizzing() and not self.noting() and \
            not (self.pipelines and (self.pipelines.match(text) or self.pipelines.teaching(text)))

    def _about_had_open(self, text: str) -> Reply | None:
        """ "What was that site I saw on Tuesday?", and "yes, open it" after it (had_open.py)."""
        if not self._looks_back(text):
            return None
        from .whats_open import asked as all_that_was_open

        if self.whats_open and (ask := all_that_was_open(text)) and ask.do in ("open", "tell"):
            return None  # "reopen the files and pages I had open" is all of it, not one page out of the list
        if not self.history or self.history.last() != self.had_open.said:
            self.had_open.moved_on()
        asking = bool(self.actions and self.actions.awaiting() and not self.actions.pending.parked)
        said = self.had_open.handle(text, asking=asking, there=not (self.away_speaker or self.on_schedule))
        return self._told_of_had_open(text, said, Decision("instant", "what you had open")) if said else None

    def _told_of_had_open(self, text: str, said: str, decision: Decision, remember: bool = True) -> Reply:
        if self.actions:
            self.actions.moved_on()
            self.actions.trace = []
        if self.files:
            self.files.moved_on()
        if remember:
            self._remember((text, said))
            self.had_open.said = self.history.last() if self.history else ""
        return Reply(text=said, spoken=clean_for_speech(said), decision=decision, model="instant", card=self.had_open.card, details={"local": "had_open"})

    def _had_open_decision(self, text: str) -> Decision | None:
        """When what the user remembers of it isn't in any name, so a model has to look."""
        if not self._looks_back(text) or not self.had_open.for_model(text):
            return None
        return Decision("had_open", "something you had open", base=self.had_open.route)

    def use_ask_video(self, it):
        """Questions about the video in front of the user (ask_video.py)."""
        self.ask_video = it
        if it:
            it.pictures, it.front, it.go_in_tab = self.pictures, self._page_in_front, self._go_in_tab
            it.open = lambda url: self.actions.pc.open_url(url)
            it.copied = lambda: desk.copied() if (desk := getattr(self.selection, "desk", None)) else ""
            it.game = lambda: (self.gaming.playing if self.gaming else None) or ""

    def _of_a_video(self, text: str):
        """(what is asked of a video or None, whether his last answer was about one and the user is at this computer). A pipeline with this phrase comes first."""
        it = self.ask_video
        if not it or self.dictation and self.dictation.on or self._mid_answer() or self.noting() or self.pipelines and (self.pipelines.match(text) or self.pipelines.teaching(text)):
            return None, False, False
        fresh, there = bool(it.said and self.history and self.history.last() == it.said), not (self.away_speaker or self.on_schedule)
        ask = it.wanted(text, fresh, there)
        if ask and not ask.named and not fresh and self.history and _MAIL_TALK.search(" ".join(self.history[-1])):
            ask = None  # "what does she say about Friday?" is about the message he has just read out, whatever is in the browser
        return ask, fresh, there

    def _video_decision(self, text: str) -> Decision | None:
        return Decision("ask_video", "a question about a video", base=self.ask_video.route) if self._of_a_video(text)[0] else None

    def _about_a_video(self, text: str) -> Reply | None:
        """ "Take me there" and "the second one", once he has told where something is said in a video."""
        ask, fresh, there = self._of_a_video(text)
        if ask or not fresh or self.actions and self.actions.awaiting() and not self.actions.pending.parked:
            return None
        said = self.ask_video.handle(text, there)
        return self._told_of_a_video(text, said, Decision("instant", "a moment in a video")) if said else None

    def use_finisher(self, it):
        """Doing the rest of what the user left half done (finish_this.py)."""
        self.finisher = it
        if it:
            it.desk, it.open_paths, it.settle = getattr(self.selection, "desk", None) or it.desk, self._picked, self.settle
            it.form_file = lambda path, said: self.maker.start(said, "form", path, "") if self.maker else None
            it.named = self._file_called

    def _file_called(self, about: str, kinds: tuple) -> str | None:
        """The one file of the user's that goes by this, None if there are several."""
        from datetime import datetime

        from .given_files import find

        found, _ = find(f"my {about}", True, files=self.files, selected=lambda: [], user="", now=datetime.now, kinds=set(kinds), again=lambda one: "")
        return str(found[0]) if len(found) == 1 and found[0].suffix.lower() in kinds else None

    def _to_finish(self, text: str):
        """What is to be finished, None if that isn't asked. A pipeline with this phrase comes first."""
        if not self.finisher or self.away_speaker or self.on_schedule or self.dictation and self.dictation.on or self._mid_answer() or self.noting() or \
                self.pipelines and (self.pipelines.match(text) or self.pipelines.teaching(text)):
            return None
        from .finish_this import understand

        return understand(text)

    def _finish_decision(self, text: str) -> Decision | None:
        return Decision("finish_this", "something left half done", base=self.finisher.route) if self._to_finish(text) else None

    def _finish(self, text: str, decision: Decision, remember: bool = True) -> Reply:
        it, ask = self.finisher, self._to_finish(text)
        if self.actions and self.actions._locked():
            it.card, said = None, f"The computer is locked, {self.cfg.raw.get('user_name', 'sir')}. Unlock it and ask me again."
        else:
            said = it.do(ask) if ask else f"I can't see what you mean any more, {self.cfg.raw.get('user_name', 'sir')}."
            if ask and it.done:
                what, how = it.done
                if isinstance(how, list):
                    self.deeds.finished(what, how)
                else:
                    self.deeds.did(what, how, kept=False)
        if remember:
            self._remember((text, said))
        return Reply(text=said, spoken=clean_for_speech(said), decision=decision, model="instant", card=it.card, details={"local": "finish_this"})

    def _told_of_a_video(self, text: str, said: str, decision: Decision, remember: bool = True) -> Reply:
        if self.actions:
            self.actions.moved_on()
            self.actions.trace = []
        if remember:
            self._remember((text, unkept(said)))
            self.ask_video.said = self.history.last() if self.history else ""
        return Reply(text=said, spoken=clean_for_speech(said), decision=decision, model="instant", card=self.ask_video.card, details={"local": "ask_video"})

    def use_ask_page(self, it):
        """Questions about the web page in front of the user (ask_page.py)."""
        from . import ask_page

        self.ask_page = it
        if it:
            it.front, it.go_in_tab = self._page_in_front, self._go_in_tab
            it.read, it.browser_first = lambda: ask_page.read_front(self.actions.pc), lambda: ask_page.browser_first(self.actions.pc)

    def _of_a_page(self, text: str):
        """(what is asked of the page in front or None, whether his last answer was about one and the user is at this computer). A pipeline with this phrase comes first."""
        it = self.ask_page
        if not it or self.dictation and self.dictation.on or self._mid_answer() or self.noting() or self.on_schedule or self.pipelines and (self.pipelines.match(text) or self.pipelines.teaching(text)):
            return None, False, False
        fresh, there = bool(it.said and self.history and self.history.last() == it.said), not self.away_speaker
        return it.wanted(text, fresh, there), fresh, there

    def _page_decision(self, text: str) -> Decision | None:
        ask = self._of_a_page(text)[0]
        if ask and ask.terms:
            return Decision("small_print", "what you are agreeing to", base=self.ask_page.route)
        return Decision("ask_page", "a question about the page in front", base=self.ask_page.route) if ask else None

    def _about_a_page(self, text: str) -> Reply | None:
        """ "The next one" and "clear the highlights", once he has marked something on a page."""
        ask, fresh, there = self._of_a_page(text)
        if ask or not self.ask_page or not there or self.actions and self.actions.awaiting() and not self.actions.pending.parked:
            return None
        said = self.ask_page.handle(text, fresh, there)
        return self._told_of_a_page(text, said, Decision("instant", "a place on a page")) if said else None

    def _told_of_a_page(self, text: str, said: str, decision: Decision, remember: bool = True) -> Reply:
        if self.actions:
            self.actions.moved_on()
            self.actions.trace = []
        from .quick_ask import current
        if current.get() or mentions_bill(said):
            said = unkept(said)
        if remember:
            self._remember((text, unkept(said)))
            self.ask_page.said = self.history.last() if self.history else ""
        return Reply(text=said, spoken=clean_for_speech(said), decision=decision, model="instant", card=self.ask_page.card,
                     details={"local": "small_print"} if decision.route == "small_print" else {"local": "ask_page"})

    def use_shown(self, shown):
        """What the user teaches him by doing it once (shown.py)."""
        self.shown = self.actions.shown = shown
        if (self.cfg.raw.get("the_rest") or {}).get("enabled", True):
            from .the_rest import TheRest
            from .the_rest_excel import Excel

            path = shown.path.with_name(".jarvis_the_rest.json") if shown.path else None
            shown.rest = TheRest(path, shown, self.actions, Excel(self.actions.pc))
            shown.rest.local = lambda: not (self.actions._locked() or self.away_speaker or self.on_schedule or self.perhaps_not_me or self.always_allow.standing_in
                                            or self.actions.last_moment.source not in ("", "voice", "typed"))
        shown.names = self.people
        shown.busy = lambda: self.actions.at_work
        plain = self.cfg.routes[self.actions_route].description if self.actions_route in self.cfg.routes else ""

        def tell_router():
            if plain:
                self.cfg.routes[self.actions_route] = replace(self.cfg.routes[self.actions_route], description=(
                    f"{plain} Also what the user has shown the assistant how to do: {shown.about()}." if shown.items else plain))
        shown.learned = tell_router
        tell_router()

    def _about_shown(self, text: str) -> Reply | None:
        """ "Watch me submit my CAS reflection", "never mind", "what have I shown you?"."""
        if not self.shown or not self.shown.on and (self.quizzing() or self.noting() or self.pipelines and self.pipelines.teaching(text)):
            return None
        from .shown import said as words, starts, the_rest

        if self.shown.rest and the_rest.REST.fullmatch(words(text)):
            # Let new_pc keep its own ten-minute test, including failed installs.
            if reply := self._about_new_pc(text):
                return reply
            if not self.shown.rest.local():
                return self._did(text, "Ask me at the computer.", "finishing a list", "the_rest")

        if (self.on_schedule or self.away_speaker) and starts(text) is not None:
            said = f"You'd have to show me at the computer, {self.cfg.raw.get('user_name', 'sir')}. Ask me there."
        else:
            said = self.shown.handle(text)
        if not said:
            return None
        self.actions.moved_on()
        self.actions.trace = []
        if self.files:
            self.files.moved_on()
        self.history.append((text, said))
        return Reply(text=said, spoken=clean_for_speech(said), decision=Decision("instant", "what you've shown me"), model="instant",
                     card=self.shown.card, details={"local": "the_rest" if self.shown.rest and the_rest.WATCH.fullmatch(words(text)) else "shown"})

    def _shown_job(self, text: str):
        """The action for "done" while he watches, or for something he has been shown how to do. None for anything else."""
        if not self.shown or self.actions_route not in self.cfg.routes or not self.shown.on and self.quizzing():
            return None
        return self.shown.job(text)

    def use_vault_maker(self, maker):
        """The vaults he makes for the user from their files."""
        self.vault_maker = maker
        if self.actions:
            self.actions.vault_maker = maker
        if maker and self.actions and self.actions_route in self.cfg.routes:
            route = self.cfg.routes[self.actions_route]
            self.cfg.routes[self.actions_route] = replace(route, description=(
                f"{route.description} Also building the user a vault of notes from their files, or adding files to one."))

    def use_maker(self, maker):
        """The documents, slides and spreadsheets he makes."""
        self.maker = maker
        if maker:
            maker.runner, maker.practice = self.actions, lambda: self.coach and self.coach.for_notes()
        if self.actions:
            self.actions.maker = maker
        if maker and self.actions and self.actions_route in self.cfg.routes:
            route = self.cfg.routes[self.actions_route]
            self.cfg.routes[self.actions_route] = replace(route, description=(
                f"{route.description} Also making a finished file: a Word document, a report, slides or a spreadsheet, on any subject or from the user's own files."))

    def _tool_done(self, what: str, how: dict):
        name = how["now"]["name"].lower()
        self.deeds.did(what, {"do": "gadgets", **how}, back=f"Your {name} is as it was before." if how["was"] else f"Your {name} is gone.", alone=True)

    def use_gadgets(self, gadgets):
        """The little tools he builds for the user, on his own display."""
        self.gadgets = gadgets
        if self.actions:
            self.actions.gadgets = gadgets
        if not gadgets:
            return
        if hasattr(self, "deeds"):
            gadgets.deeds = self.deeds
        gadgets.apps.runner, gadgets.apps.names = self.actions, lambda: self.people()
        gadgets.far = lambda: bool(self.away_speaker)
        gadgets.game = lambda: (self.gaming.playing if self.gaming else None) or ""
        gadgets.turn = lambda: self.deeds.turn
        if self.actions and self.actions_route in self.cfg.routes:
            route = self.cfg.routes[self.actions_route]
            self.cfg.routes[self.actions_route] = replace(route, description=(
                f"{route.description} Also building the user a small working tool on the assistant's own screen, such as a calculator, a converter or a picker, and opening or changing one."))

    def _design_done(self, what: str, how: dict):
        name = how["now"]["name"].lower()
        self.deeds.did(what, {"do": "designs", **how}, back=f"Your {name} is as it was before." if how["was"] else f"Your {name} is gone.", alone=True)

    def use_workshop(self, workshop):
        """What he designs with the user in 3D, for a printer."""
        self.workshop = workshop
        if self.actions:
            self.actions.workshop = workshop
        if not workshop:
            return
        workshop.far = lambda: bool(self.away_speaker)
        workshop.game = lambda: (self.gaming.playing if self.gaming else None) or ""
        workshop.turn = lambda: self.deeds.turn
        if self.actions and self.actions_route in self.cfg.routes:
            route = self.cfg.routes[self.actions_route]
            self.cfg.routes[self.actions_route] = replace(route, description=(
                f"{route.description} Also designing the user a solid object in 3D for a 3D printer, such as a stand, a hook or a box, and changing or saving one."))

    def use_lab(self, lab):
        """Physics experiments on his own display."""
        self.lab = lab
        if self.actions:
            self.actions.lab = lab
        if not lab:
            return
        lab.far = lambda: bool(self.away_speaker)
        lab.game = lambda: (self.gaming.playing if self.gaming else None) or ""
        lab.turn = lambda: self.deeds.turn
        if self.actions and self.actions_route in self.cfg.routes:
            route = self.cfg.routes[self.actions_route]
            self.cfg.routes[self.actions_route] = replace(route, description=(
                f"{route.description} Also running a physics experiment on your display with real figures, such as a loaded beam, a thrown ball, a pendulum or an orbit, and changing it."))

    def use_dreams(self, dreams):
        """Worlds that he builds from a description, for the user to fly through."""
        self.dreams = dreams
        if self.actions:
            self.actions.dreams = dreams
        if not dreams:
            return
        dreams.far = lambda: bool(self.away_speaker)
        dreams.game = lambda: (self.gaming.playing if self.gaming else None) or ""
        dreams.turn = lambda: self.deeds.turn
        if self.actions and self.actions_route in self.cfg.routes:
            route = self.cfg.routes[self.actions_route]
            self.cfg.routes[self.actions_route] = replace(route, description=(
                f"{route.description} Also building an imaginary world or place that the user describes in 3D on your display, for them to fly through, and changing it."))

    def _picked(self) -> list[str]:
        """The files or folders the user has selected in the folder window in front, or the folder it shows."""
        from .in_front import FOLDERS, make_in_front

        front = make_in_front(self.actions.pc, self.files) if self.actions else None
        if front is None:
            return []
        kind, found = front.look()
        if kind == "files":
            return found
        w = front._window()
        shown = front.desktop.folders().get(w.id) if w and w.exe.lower() in FOLDERS else None
        return [shown] if shown else []

    def _about_vault_maker(self, text: str) -> Reply | None:
        """ "Build me a vault for biology from my Bio notes folder", "they're in", "how's my vault coming along?"."""
        if not self.vault_maker or self.quizzing() or self.noting() or self.pipelines and (self.pipelines.match(text) or self.pipelines.teaching(text)):
            return None
        from .actions.pc import ActionError

        if self._one_job(text):
            return None
        busy = bool(self.actions and self.actions.awaiting() and not self.actions.pending.parked) or bool(self.files and self.files.waiting())
        try:
            asked = lambda: self.vault_maker.handle(text, here=not (self.on_schedule or self.away_speaker), busy=busy)
            said = self.one_jobs.follow("vault_maker", text, asked) if self.one_jobs else asked()
        except ActionError as e:  # Finder may not be looked at, say
            said = str(e)
        if not said:
            return None
        if self.actions:
            self._after_job(said)
        if self.files:
            self.files.moved_on()
        self.history.append((text, said))
        return Reply(text=said, spoken=clean_for_speech(said), decision=Decision("instant", "your vaults"), model="instant",
                     card=self.vault_maker.card, details={"local": "make_vault"})

    def _about_gadgets(self, text: str) -> Reply | None:
        """ "Make me a grade calculator", "open my grade calculator", and with it up "make it round up" (gadgets.py)."""
        if not self.gadgets or self.quizzing() or self.noting() or self.pipelines and (self.pipelines.match(text) or self.pipelines.teaching(text)):
            return None
        busy = bool(self.actions and self.actions.awaiting() and not self.actions.pending.parked) or bool(self.files and self.files.waiting())
        said = self.gadgets.handle(text, busy=busy)
        if not said:
            return None
        if self.actions:
            if not self.gadgets.apps.asks:
                self.actions.moved_on()
            if self.gadgets.apps.yes:  # one a friend sent
                said = self.actions._ask(said, self.gadgets.apps.yes)
            self.actions.trace = []
        if self.files:
            self.files.moved_on()
        self.history.append((text, said))
        return Reply(text=said, spoken=clean_for_speech(said), decision=Decision("instant", "a little tool"), model="instant", card=self.gadgets.card, details={"local": "little_tool"})

    def use_palaces(self, palaces):
        """The memory palaces he builds from the user's notes."""
        self.palaces = palaces
        if self.actions:
            self.actions.palaces = palaces
        if not palaces:
            return
        palaces.far = lambda: bool(self.away_speaker)
        palaces.game = lambda: (self.gaming.playing if self.gaming else None) or ""
        if hasattr(self, "deeds"):
            palaces.deeds = self.deeds
        palaces.turn = lambda: self.deeds.turn
        if self.actions and self.actions_route in self.cfg.routes:
            route = self.cfg.routes[self.actions_route]
            self.cfg.routes[self.actions_route] = replace(route, description=(
                f"{route.description} Also building the user a memory palace from their notes, walking them through one, or testing them in it."))

    def _about_palace(self, text: str) -> Reply | None:
        """ "Make me a memory palace on enzymes", "walk me through my palace", and in it "next", "what does this stand for?", "test me" (palace.py)."""
        if not self.palaces or self._mid_answer() or self.noting() or self.pipelines and (self.pipelines.match(text) or self.pipelines.teaching(text)):
            return None
        busy = bool(self.actions and self.actions.awaiting() and not self.actions.pending.parked) or bool(self.files and self.files.waiting())
        pending = self.actions and self.actions.pending
        said = self.palaces.handle(text, busy=busy)
        if not said:
            return None
        if self.palaces.testing():
            reply = self._quizzed(text, said, Decision("quiz", "your memory palace"), "instant")
            reply.details = {"local": "memory_palace"}
            return reply
        if self.actions and self.actions.pending is pending:
            self.actions.moved_on()
            self.actions.trace = []
        if self.files:
            self.files.moved_on()
        self.history.append((text, said))
        return Reply(text=said, spoken=clean_for_speech(said), decision=Decision("instant", "your memory palace"), model="instant", card=self.palaces.card, details={"local": "memory_palace"}, board=self._on_the_way(self.palaces.walk))

    def _planned_walk(self, said: str, plan):
        """The same, when a model found out that it was about a palace."""
        if not self.palaces or [a.tool for a in plan.actions] != ["memory_palace"]:
            return None
        walk, self.palaces.walk = self.palaces.asked(said) if self.palaces.testing() else self.palaces.walk, None
        return self._on_the_way(walk)

    def _on_the_way(self, walk):
        """The way through a palace that goes with what he says. In another language that is said all at once, so the palace is as it will be at the end."""
        if walk and self.tongues.about():
            walk.settle()
            return None
        return walk

    def _about_lab(self, text: str) -> Reply | None:
        """ "Show me a beam with a weight on it", and with it up "now double the weight", "make it wood", "what are you assuming?" (lab/)."""
        if not self.lab or self.quizzing() or self.noting() or self.pipelines and (self.pipelines.match(text) or self.pipelines.teaching(text)):
            return None
        busy = bool(self.actions and self.actions.awaiting() and not self.actions.pending.parked) or bool(self.files and self.files.waiting())
        said = self.lab.handle(text, busy=busy)
        if not said:
            return None
        if self.actions:
            self.actions.moved_on()
            self.actions.trace = []
        if self.files:
            self.files.moved_on()
        self.history.append((text, said))
        return Reply(text=said, spoken=clean_for_speech(said), decision=Decision("instant", "the physics lab"), model="instant", card=self.lab.card, details={"local": "physics_lab"})

    def _about_dreams(self, text: str) -> Reply | None:
        """ "Take me to a glowing forest", and with it up "faster", "take me to the castle", "make it night", "show me around" (dream.py)."""
        if not self.dreams or self.quizzing() or self.noting() or self.pipelines and (self.pipelines.match(text) or self.pipelines.teaching(text)):
            return None
        busy = bool(self.actions and self.actions.awaiting() and not self.actions.pending.parked) or bool(self.files and self.files.waiting())
        said = self.dreams.handle(text, busy=busy)
        if not said:
            return None
        if self.actions:
            self.actions.moved_on()
            self.actions.trace = []
        if self.files:
            self.files.moved_on()
        self.history.append((text, said))
        return Reply(text=said, spoken=clean_for_speech(said), decision=Decision("instant", "a dream world"), model="instant", card=self.dreams.card, details={"local": "dream_world"}, board=self.dreams.tour if not self.tongues.about() else None)

    def _about_workshop(self, text: str) -> Reply | None:
        """ "Design me a phone stand", and with it up "wider", "take it apart", "save it for the printer" (workshop.py)."""
        if not self.workshop or self.quizzing() or self.noting() or self.pipelines and (self.pipelines.match(text) or self.pipelines.teaching(text)):
            return None
        busy = bool(self.actions and self.actions.awaiting() and not self.actions.pending.parked) or bool(self.files and self.files.waiting())
        said = self.workshop.handle(text, busy=busy)
        if not said:
            return None
        if self.actions:
            self.actions.moved_on()
            self.actions.trace = []
        if self.files:
            self.files.moved_on()
        self.history.append((text, said))
        return Reply(text=said, spoken=clean_for_speech(said), decision=Decision("instant", "the workshop"), model="instant", card=self.workshop.card, details={"local": "design_3d"})

    def _about_making(self, text: str) -> Reply | None:
        """ "Make me slides about the water cycle", "go through these invoices and put them in a spreadsheet", "make it shorter"."""
        if not self.maker or self._mid_answer() or self.noting() or self.pipelines and (self.pipelines.match(text) or self.pipelines.teaching(text)):
            return None
        from .actions.pc import ActionError
        from .maker import understand

        if understand(text) and (theirs := self._about_skills(text)):
            return theirs  # "make Ms Tan slides about rocks": they have a skill of that name, which knows better
        busy = bool(self.actions and self.actions.awaiting() and not self.actions.pending.parked) or bool(self.files and self.files.waiting())
        try:
            said = self.maker.handle(text, here=not (self.on_schedule or self.away_speaker), busy=busy)
        except ActionError as e:  # Finder may not be looked at, say
            said = str(e)
        if not said:
            return None
        if self.actions:
            self._after_job(said)
        if self.files:
            self.files.moved_on()
        self.history.append((text, said))
        return Reply(text=said, spoken=clean_for_speech(said), decision=Decision("instant", "what I make for you"), model="instant",
                     card=self.maker.card, details={"local": "make_file"})

    def _about_between(self, text: str) -> Reply | None:
        """ "Interpret between English and Spanish", "translate for us, she speaks Arabic", "stop interpreting"."""
        from . import between as b

        it = self.between
        if not it or not (it.on or it._asked) and (b.starts(text) is None or self.noting() or
                                                   self.pipelines and (self.pipelines.match(text) or self.pipelines.teaching(text))):
            return None
        away, user = self.away_speaker, self.cfg.raw.get("user_name", "sir")
        phone = bool(away) and not getattr(away, "computer", False)
        may = ""
        if self.on_schedule or away and not phone:
            may = f"I can only interpret where you are, {user}, so ask me there."
        elif phone and getattr(away, "driving", False):
            may = f"Not while you're driving, {user}."
        elif phone and getattr(away, "wrist", False):
            may = f"Your watch can't do that, {user}. Ask me on your phone."
        elif phone and it.here():
            may = f"I'm interpreting for someone at the computer, {user}."
        elif self.quizzing() or self.lessons and self.lessons.on:
            may = f"One thing at a time, {user}. Stop {'the lesson' if self.lessons and self.lessons.on else 'this'} first."
        tongue = self.tongues.of(text)
        said = it.handle(text, tongue.code if tongue else "en", "phone" if phone else "here", may)
        if not said:
            return None
        if it.on and self.aloud and self.aloud.on:
            self.aloud.pause()  # what he was reading out or playing: "carry on" goes on from there
        if self.actions:
            self.actions.moved_on()
            self.actions.trace = []
        if self.files:
            self.files.moved_on()
        self.history.append((text, said))
        return Reply(text=said, spoken=clean_for_speech(said), decision=Decision("instant", "interpreting between two people"), model="instant",
                     details={"local": "interpreting"})

    def _about_discord_call(self, text: str) -> Reply | None:
        """ "Join my Discord call", "leave the call", "connect my Discord bot"."""
        it = self.discord_call
        if not it or self.on_schedule or self.noting() or self.pipelines and (self.pipelines.match(text) or self.pipelines.teaching(text)):
            return None
        away = self.away_speaker
        from .discord_call import wants

        if self.lessons and self.lessons.in_call and wants(text, ready=True) == "join":
            said = "Stop taking call notes before asking me to join Discord."
        else:
            said = it.handle(text, here=not away)
        if not said:
            return None
        if self.actions:
            self.actions.moved_on()
            self.actions.trace = []
        if self.files:
            self.files.moved_on()
        self.history.append((text, said))
        return Reply(text=said, spoken=clean_for_speech(said), decision=Decision("instant", "coming into a Discord call"), model="instant", card=it.card,
                     details={"local": "discord_call"})

    def _ready_to_interpret(self, schema: dict | None):
        """While he interprets, have a Claude waiting, if that is who translates: it saves its start-up time on each thing said."""
        if not hasattr(self.services.claude, "let_go"):
            return
        from .interpreter import MODELS

        o = {**MODELS, **self.between.options}
        c = o.get("claude") or {}
        route = Route("interpreting", "", o["model"], o.get("effort", "low"), claude_model=c.get("model", ""), claude_effort=str(c.get("effort", "low")),
                      prefer=str(o.get("prefer", "chatgpt")))
        self._interprets = self._keep_one(getattr(self, "_interprets", {}), route, schema is not None, schema or {})

    def _about_lessons(self, text: str) -> Reply | None:
        """ "Take notes on this lesson", "the lesson's over", "open my lesson notes"."""
        if not self.lessons or not self.lessons.on and (self.quizzing() or self.noting() or self.pipelines and (self.pipelines.match(text) or self.pipelines.teaching(text))):
            return None
        from .lessons import call_request, starts

        call = call_request(text)
        user = self.cfg.raw.get("user_name", "sir")
        self.lessons.card = None
        if call and (self._from_elsewhere() or self.perhaps_not_me or self.always_allow.standing_in or self.actions and self.actions._locked()):
            said = "Ask me for call notes yourself at this computer."
        elif call == "start" and (self.recordings.take or self.discord_call and self.discord_call.busy()):
            said = "Stop the screen recording or have me leave Discord before I take call notes."
        elif call == "email":
            said = self.lessons.email(text)
        elif self.recordings.take and starts(text) is not None:
            said = "Stop the screen recording before starting a lesson."
        elif not self.on_schedule and getattr(self.away_speaker, "page", False) and (subject := starts(text)) is not None:
            if self.lessons.on:
                said = f"I'm already listening, {user}."
            elif not self.lessons.hear:
                said = "Start me in voice mode on the computer first."
            else:
                said = "Keep this page open and the screen on. Tap Start when you're ready."
                if not self.lessons.told_once:
                    said = "Ask your teacher first. " + said
                self.away_speaker.send({"lesson": {"subject": subject, "notice": said}})
        elif (self.on_schedule or self.away_speaker) and starts(text) is not None:  # only for someone who is there with it
            said = f"I only listen to a lesson when you ask me at the computer that is in it, {user}."
        else:
            before = self.actions.pending if self.actions else None
            said = self.lessons.handle(text, brain=self)
            if self.actions and self.actions.pending is not before:
                # The new question must survive moved_on below.
                return self._did(text, said, "your lesson notes", "lesson")
        if not said:
            return None
        if self.actions and call != "email":
            self.actions.moved_on()
            self.actions.trace = []
        if self.files:
            self.files.moved_on()
        self.history.append((text, said))
        return Reply(text=said, spoken=clean_for_speech(said), decision=Decision("instant", "your call notes" if call else "your lesson notes"), model="instant",
                     card=self.lessons.card, details={"local": "call_notes"} if call else {"local": "lesson"})

    def use_podcasts(self, podcasts):
        """Episodes on the user's own notes."""
        self.podcasts = podcasts
        if self.actions:
            self.actions.podcasts = podcasts
        if not podcasts:
            return
        podcasts.used = lambda: self.services.used(CLAUDE, "opus")
        if self.actions and self.actions_route in self.cfg.routes:
            route = self.cfg.routes[self.actions_route]
            self.cfg.routes[self.actions_route] = replace(route, description=(
                f"{route.description} Also making a podcast episode for the user from their notes, or playing one that was made."))

    def just_read(self) -> tuple[str, str] | None:
        """What "this topic" most likely is, as (its name, its text), when that takes no model to tell: what he is reading them, or the note an answer just came from."""
        a = self.aloud
        if a and a.mine() and a.book.kind != "episode":
            return a.book.title, "\n".join(x.text for x in a.book.lines)
        if self.vault and self.vault.sources and self.vault._straight_after(self.history):
            from .vault_answers import name_of

            return name_of(self.vault.sources[0]), ""
        return None

    def use_deals(self, deals):
        """Looking for the same thing for less (deals.py)."""
        self.deals = deals
        if self.actions:
            self.actions.deals = deals
        if deals:
            from .research import Rivals

            deals.rival = Rivals(lambda: self.research, lambda: self.legion)

    def _about_apps(self, text: str) -> Reply | None:
        """ "Install OBS", "update all my apps", "which apps need updating?" (app_manager.py)."""
        if not self.apps or self.quizzing() or self.noting() or self.pipelines and (self.pipelines.match(text) or self.pipelines.teaching(text)):
            return None
        if self.apps.answers(text):
            return None  # "install the first one" is the answer to "which one?"
        if self.gadgets and self.gadgets.apps.takes(text):
            return None  # one he made himself
        said = self.apps.handle(text)
        return replace(self._did(text, said, "your apps", "apps"), card=self.apps.card) if said else None

    def _about_mods(self, text: str) -> Reply | None:
        """ "Add Sodium to Minecraft", "add this mod to my game", "take that mod out" (mods.py)."""
        if not self.mods or self.quizzing() or self.noting() or self.pipelines and (self.pipelines.match(text) or self.pipelines.teaching(text)):
            return None
        said = self.mods.handle(text)
        return replace(self._did(text, said, "mods for your games", "mods"), card=self.mods.card) if said else None

    def _page_for_mods(self):
        """(address, title) of the page in front, or None if it can't be told."""
        try:
            return self._page_in_front()
        except Exception as e:
            print(f"[mods] {e.__class__.__name__}: {e}")
            return None

    def use_scam_check(self, it):
        """Whether a link, page, email, message or download can be trusted (scam_check.py)."""
        self.scam_check = it
        if not it or not self.actions:
            return
        from . import scam_files
        from .actions.outlook import _downloads

        def quiet(look, none):
            """`look`, with nothing to see if it can't be looked at."""
            def looked(*a):
                try:
                    return look(*a)
                except Exception as e:
                    print(f"[scams] {e.__class__.__name__}: {e}")
                    return none
            return looked
        desk = lambda: getattr(self.selection, "desk", None)
        it.highlighted = quiet(self._highlighted, "")
        it.copied = quiet(lambda: desk().copied() if desk() else "", "")
        it.page, it.words = quiet(self._page_in_front, None), quiet(self._words_of_page, "")
        it.first = quiet(self._in_front_kind, "")
        it.mail = self._mail_to_check
        it.files = quiet(lambda: self._files_in_front(), [])
        it.downloaded = quiet(lambda: scam_files.newest(_downloads()), None)
        it.of_file, it.from_where = lambda path: scam_files.of_file(path, self.actions.pc), scam_files.came_from
        it.is_person = lambda name: any(name.lower() in (n.lower(), n.lower().split()[0]) for n in self.people() if n.strip())
        it.mail_talk = lambda: bool(self.history and re.search(r"\be-?mails?\b|\binbox\b", " ".join(self.history[-1]), re.I))

    def _highlighted(self) -> str:
        from .selection import off_limits

        desk = getattr(self.selection, "desk", None)
        return "" if not desk or off_limits(desk.front()[2]) else desk.selected()

    def _words_of_page(self) -> str:
        from .ask_page import read_front

        got = read_front(self.actions.pc)
        return "\n".join([got[0], *(x.text for x in got[1])]) if got else ""

    def _in_front_kind(self) -> str:
        """browser, mail, files or "": which of those windows is furthest forward, as his own display may be over it."""
        from .actions.windows import BROWSERS, web_address
        from .in_front import FOLDERS, make_in_front

        front = make_in_front(self.actions.pc, self.files)
        for w in front.desktop.windows() if front else ():
            exe = w.exe.lower()
            if w.minimised:
                continue
            if exe in FOLDERS:
                return "files"
            if exe in ("outlook.exe", "outlook"):
                return "mail"
            if (exe in BROWSERS or exe == "safari.exe") and web_address(front._address(w)):
                return "browser"
        return ""

    def _files_in_front(self) -> list[str]:
        from .quick_ask import current
        if request := current.get():
            kind, found = request.look()
            return list(found) if kind == "files" else []
        import os

        from .given_files import shared_file

        if shared := shared_file.get():
            return [str(shared)]

        from .in_front import FOLDERS, make_in_front

        front = make_in_front(self.actions.pc, self.files)
        w = next((w for w in front.desktop.windows() if not w.minimised and w.exe.lower() in FOLDERS), None) if front else None
        return [p for p in front._selected(w) if os.path.exists(p)] if w else []

    def _mail_to_check(self, who: str = "") -> dict | None:
        outlook = self.actions.outlook
        return outlook.look_into(who, shown=self.scam_check.first() == "mail") if hasattr(outlook, "look_into") else outlook.newest_email(who)

    def _of_a_scam(self, text: str):
        """What they want judged, or None. A pipeline with this phrase comes first."""
        it = self.scam_check
        if not it or self.dictation and self.dictation.on or self._mid_answer() or self.noting() or self.on_schedule or self.pipelines and (self.pipelines.match(text) or self.pipelines.teaching(text)):
            return None
        return it.wanted(text, not self.away_speaker)

    def _scam_decision(self, text: str) -> Decision | None:
        return Decision("scam_check", "whether something can be trusted", base=self.scam_check.route) if self._of_a_scam(text) else None

    def _about_scam_checks(self, text: str) -> Reply | None:
        """ "How's the scam check going?", "cancel the scam check", "open the scam report" (scam_check.py)."""
        if not self.scam_check or self._mid_answer() or self.noting() or self.pipelines and (self.pipelines.match(text) or self.pipelines.teaching(text)):
            return None
        if self.actions and self.actions.awaiting() and not self.actions.pending.parked:
            return None
        said = self.scam_check.handle(text)
        return self._told_of_a_scam(text, said, Decision("instant", "whether something can be trusted")) if said else None

    def _told_of_a_scam(self, text: str, said: str, decision: Decision, remember: bool = True) -> Reply:
        if self.actions:
            self.actions.moved_on()
            self.actions.trace = []
        if remember:
            self._remember((text, said))
        return Reply(text=said, spoken=clean_for_speech(said), decision=decision, model="instant", card=self.scam_check.card, details={"local": "scam_check"})

    def _about_deals(self, text: str) -> Reply | None:
        """ "Find me this cheaper", "is this discount real?", "open the deal" (deals.py)."""
        if not self.deals or self._mid_answer() or self.noting() or self.pipelines and (self.pipelines.match(text) or self.pipelines.teaching(text)):
            return None
        if self.actions and self.actions.awaiting() and not self.actions.pending.parked:
            return None
        said = self.deals.handle(text)
        if not said:
            return None
        self._after_job(said)
        self.history.append((text, said))
        return Reply(text=said, spoken=clean_for_speech(said), decision=Decision("instant", "a better price"), model="instant", card=self.deals.card, details={"local": "deals"})

    def _about_podcast(self, text: str) -> Reply | None:
        """ "Make me a 10 minute episode on ionic bonding", "play my episode" (podcast.py)."""
        if not self.podcasts or self.quizzing() or self.noting() or self.pipelines and (self.pipelines.match(text) or self.pipelines.teaching(text)):
            return None
        busy = bool(self.actions and self.actions.awaiting() and not self.actions.pending.parked) or bool(self.files and self.files.waiting())
        said = self.podcasts.handle(text, busy=busy, just=self.just_read)
        if not said:
            return None
        if self.aloud and self.aloud.book and self.aloud.book.kind == "episode" and (self.aloud.on or said == "Paused."):
            return self._reading(text, said)  # it is being played, which is reading aloud from here on
        if self.actions:
            self._after_job(said)
        if self.files:
            self.files.moved_on()
        self.history.append((text, said))
        return Reply(text=said, spoken=clean_for_speech(said), decision=Decision("instant", "an episode of ours"), model="instant", card=self.podcasts.card, details={"local": "podcast"})

    def _about_missed(self, text: str) -> Reply | None:
        """ "What did he just say?", "play it again", "catch what I miss"."""
        missed = self.missed
        if not missed or self.quizzing() or self.noting() or self.pipelines and (self.pipelines.match(text) or self.pipelines.teaching(text)):
            return None
        chats = self.actions.messages.chats if self.actions and self.actions.messages else None
        theirs = bool(chats and chats.asked(text)) and (not missed.on or time.time() - max(chats.at, chats.messages.sent_at) < 60)  # "what did he say?" about a message
        waiting = bool(self.actions and self.actions.awaiting())
        fresh = not waiting and bool(self.history) and bool(missed.asked) and self.history[-1][0] == missed.asked
        away = self.on_schedule or self.away_speaker is not None
        if missed.mac:
            away = away or self._from_elsewhere() or self.perhaps_not_me or self.always_allow.standing_in
        said = missed.handle(text, fresh, away=away, theirs=theirs)
        if not said:
            return None
        missed.asked = text
        if self.actions:
            self.actions.moved_on()
            self.actions.trace = []
        self.history.append((text, said))
        return Reply(text=said, spoken=clean_for_speech(said), decision=Decision("instant", "a line you missed"), model="instant", card=missed.card, details={"local": "missed"})

    def _about_screen_share(self, text: str) -> Reply | None:
        """ "I'm sharing my screen", "I'm done sharing", "tell me anyway" (screen_share.py). A question that is open stays open."""
        share = self.screen_share
        if not share or self.dictation and self.dictation.on or self.noting() or self.pipelines and (self.pipelines.match(text) or self.pipelines.teaching(text)):
            return None
        a = self.actions
        sure = not (self.on_schedule or self.perhaps_not_me or self.always_allow.standing_in or a and a.last_moment.source == "computer")
        said = share.handle(text, sure, far=bool(self.away_speaker))
        if not said:
            return None
        said, kept_back = said
        return Reply(text=said, spoken=clean_for_speech(said), decision=Decision("instant", "sharing your screen"), model="instant", details={"local": "screen_share", "kept_back": kept_back})

    def _about_rewind(self, text: str) -> Reply | None:
        """ "Show me what was on my screen ten minutes ago", "a bit earlier", "keep my screen"."""
        rewind = self.rewind
        if not rewind or self._mid_answer() or self.noting() or self.pipelines and (self.pipelines.match(text) or self.pipelines.teaching(text)):
            return None
        waiting = bool(self.actions and self.actions.awaiting())
        fresh = not waiting and bool(self.history) and bool(rewind.asked) and self.history[-1][0] == rewind.asked
        rewind.stage = self.stage
        def away():
            return self._from_elsewhere() or self.perhaps_not_me or self.always_allow.standing_in

        def ask(question, run):
            if not self.actions or waiting:
                return "I can't ask for that confirmation just now. Please ask again later."
            def here():
                if away() or self.actions._locked():
                    return "Please ask me yourself at this computer."
                return run()
            return self.actions._ask(question, here, themselves=True)

        before = self.actions and self.actions.pending
        said = rewind.handle(text, fresh, away=away(), ask=ask)
        if not said:
            return None
        rewind.asked = text
        if self.actions:
            if self.actions.pending is before:
                self.actions.moved_on()
            self.actions.trace = []
        if self.files:
            self.files.moved_on()
        line = hidden(said, "a possible number")  # the digits are for the private picture and voice only, never replay
        self.history.append((text, line))
        return Reply(text=line, spoken=clean_for_speech(said), decision=Decision("instant", "your screen earlier"), model="instant", details={"local": "rewind"})

    def _apple_source(self):
        """A question belongs to this desktop, one paired page or the linked computer."""
        if (self.on_schedule or self.perhaps_not_me or self.always_allow.standing_in
                or not self.actions or self.actions._locked()):
            return None
        if self.away_speaker and not getattr(self.away_speaker, "computer", False):
            key = getattr(self.away_speaker, "page_mark", "")
            if key and self.phone and any(p["key"] == key and not p.get("button") for p in self.phone.phones):
                return "page", key
            return None
        if self._from_elsewhere() or self.other and getattr(self.other.from_there, "on", False):
            return "linked"
        return "here"

    def _from_elsewhere(self) -> bool:
        """Whether what is being answered wasn't said at this computer: the phone, the other computer, a repeating job."""
        return bool(self.on_schedule or self.away_speaker or self.actions and self.actions.last_moment.source == "computer")

    def at_unlocked_computer(self) -> bool:
        """For private local actions. Check both when asking and when acting on the answer."""
        return bool(not self.guest.on and self.actions and self.actions.last_moment.source in ("", "voice", "typed", "quick")
                    and not (self._from_elsewhere() or self.perhaps_not_me or self.always_allow.standing_in or self.actions._locked()
                             or self.remote and self.remote.at_it() or self.guard and self.guard.guarding))

    def _about_room_ears(self, text: str) -> Reply | None:
        """ "Tell me if the doorbell rings", "listen out for my name", "learn my doorbell" (room_ears.py)."""
        ears = self.room_ears
        if not ears or self._mid_answer() or self.noting() or self.quizzing() or self.pipelines and (self.pipelines.match(text) or self.pipelines.teaching(text)):
            return None
        said = ears.handle(text, away=self._from_elsewhere(), sure=not (self.perhaps_not_me or self.always_allow.standing_in))
        if not said:
            return None
        if self.actions:
            self.actions.moved_on()
            self.actions.trace = []
        if self.files:
            self.files.moved_on()
        return self._did(text, said, "listening to the room", "room_ears")

    def _about_subtitles(self, text: str) -> Reply | None:
        """ "Put subtitles on this", "it's in Korean", "subtitles off"."""
        subtitles = self.subtitles
        if not subtitles or self._mid_answer() or self.noting() or self.pipelines and (self.pipelines.match(text) or self.pipelines.teaching(text)):
            return None
        said = subtitles.handle(text, away=bool(self.on_schedule or self.away_speaker))
        if not said:
            return None
        if self.actions:
            self.actions.moved_on()
            self.actions.trace = []
        if self.files:
            self.files.moved_on()
        self.history.append((text, said))
        return Reply(text=said, spoken=clean_for_speech(said), decision=Decision("instant", "the subtitles"), model="instant", details={"local": "subtitles"})

    def use_corrections(self, corrections):
        """Have what the user corrects hold in every part of him."""
        from . import corrections as module

        self.corrections = corrections
        module.use(corrections)
        self.services.rules = corrections.about if corrections else lambda: ""
        self._tell_claude()
        if not corrections:
            return

        def changed():
            if self.cache:
                self.cache.clear()  # those answers were given without it
            self._ahead = None
            personality.HUMOUR_RATE = 0 if corrections.quiet("jokes") else self.humour

        def kept(c, gone):
            self.deeds.did(f"changed how I do something, as you asked: {c.will if not c.person else 'whom I take one name to mean'}", {"do": "correction", "was": [asdict(g) for g in gone], "now": [asdict(c)]},
                           back="I'll do it as I did before.", tag=f"correction {c.id}")
        corrections.on_change, corrections.on_kept = changed, kept
        corrections.on_dropped = lambda c: self.deeds.taken_back(tag=f"correction {c.id}")
        if self.actions:
            names = self.actions.right_names
            corrections.known = lambda name: names.someone(name) or bool(self.actions.messages and self.actions.messages.contacts.find(name))
            names.rules, names.unrule = corrections.people, corrections.forget_person
        corrections.told_elsewhere = lambda: [f"With every email: {w}" for p in self.pipelines.active() for w in p.told] if self.pipelines else []
        changed()

    def _tell_claude(self):
        if self.services.claude:  # its longer jobs may write anything
            self.services.claude.rules = lambda: self.services.rules() + self.services.taste()

    def use_taste(self, taste):
        """Have him learn from what the user changes in what he writes, and write the next one that way."""
        from .taste import NoTaste

        self.taste = taste
        self.services.taste = taste.about if taste else lambda: ""
        self.services.writes = {self.actions_route, "writing", "making", "errands"}
        self._tell_claude()
        if self.actions:
            self.actions.taste = taste or NoTaste()
        if self.maker:
            self.maker.finished = (lambda path, how, of: taste.made(path, how, of)) if taste else lambda path, how, of: None
        if self.pipelines:
            self.pipelines.changes_elsewhere = bool(taste)
        if not taste:
            return

        def changed():
            if self.cache:
                self.cache.clear()  # what is remembered there was written without it
            self._ahead = None

        def sent_by_hand():
            look = getattr(getattr(self.actions, "outlook", None), "sent_by_hand", None)
            pair = look() if look else None
            return pair[:2] if pair else None
        taste.on_change, taste.sent_by_hand = changed, sent_by_hand
        taste.told_elsewhere = lambda: [*(c.spoken for c in (self.corrections.now() if self.corrections else [])), *(w for p in (self.pipelines.active() if self.pipelines else []) for w in p.told)]

    def use_memory(self, memory):
        self.memory = memory
        if memory:
            memory.on_forget, memory.on_drop = self._forget, self._drop
            memory.on_wipe = lambda: (self.habits and self.habits.forget(), self.taste and self.taste.wipe())

    def _drop(self, concerns):
        """Something is to be forgotten: that goes for this conversation and saved answers too."""
        self.history.drop(concerns)
        if self.dictation and self.dictation.past:
            self.dictation.past.drop(concerns)
        if self.copied:
            self.copied.drop(concerns)
        if self.had_open:
            self.had_open.drop(concerns)
        if self.rewind:
            self.rewind.drop(concerns)
        if self.past:
            threading.Thread(target=self.past.drop, args=(concerns,), daemon=True).start()  # two weeks of it can take a second
        if self.taste:
            self.taste.forget(concerns)
        self._steps_run.clear()
        self.deeds.forget(concerns)
        if self.cache:
            self.cache.clear()

    def _forget(self, concerns):
        self._drop(concerns)
        if getattr(self, "diary", None) and not (self.memory and self.memory.forgetting_all):
            self.diary.forget(concerns)
            self._pass_on_diary()
        self.deeds.did("forgot something, as you asked", {"do": "memory"}, kept=False)

    def share(self, shared, headsup=None):
        """Keep what he knows the same on the user's two computers (shared.py). Call it once everything else is there."""
        from .shared import Corrected, DiaryDays, Facts, Jobs, LaterMessages, Liked, NoteLines, Once, Places, RunOutDates, Said, SchoolBag, Setups, SharedBills, SpokenNotes, StoredTexts, TeamWork, TrackerList

        self.shared = shared
        if not shared:
            return
        shared.parts = [part(it) for part, it in ((Facts, self.memory), (Corrected, getattr(self, "corrections", None)), (Liked, getattr(self, "taste", None)), (SpokenNotes, self.my_notes), (StoredTexts, getattr(self, "reusable_texts", None)), (Once, self.reminders), (Said, headsup), (Places, getattr(self, "leaving", None)),
                                                         (SchoolBag, getattr(self, "bag", None)), (TrackerList, getattr(self, "trackers", None)), (TeamWork, getattr(self, "group_projects", None)), (RunOutDates, getattr(self, "run_out", None)), (SharedBills, getattr(self, "bills", None)), (DiaryDays, getattr(self, "diary", None))) if it is not None]
        if self.notes:
            shared.parts.append(NoteLines(self.notes, self.memory.settled if self.memory else lambda: True))
        if getattr(self, "new_pc", None):
            shared.parts.append(Setups(self.new_pc))
            self.new_pc.told_other = shared.soon
        if self.repeats:
            shared.parts += [Jobs(self.repeats, shared.me), shared.rang]
            self.repeats.turn, self.repeats.rang, self.repeats.where = lambda key, due: shared.turn("rang", key, due), shared.said, shared.where
        if getattr(self, "later", None):
            shared.parts.append(LaterMessages(self.later, shared.me))
            self.later.linked, self.later.where, self.later.hears, self.later.changed = lambda: shared.on, shared.where, shared.hears, shared.soon
        if self.reminders:
            self.reminders.turn = lambda r: shared.turn("reminders", Once.key(r), r.at) if r.kind in Once.KINDS and not r.private else "now"
            self.reminders.rang = shared.soon
        if headsup:
            headsup.turn = lambda key, due: shared.turn("said", key, due)
            if getattr(self, "orders", None):
                self.orders.turn, self.orders.mark = headsup.turn, headsup._mark
            if getattr(self, "run_out", None):
                self.run_out.turn, self.run_out.mark = headsup.turn, headsup._mark
            if getattr(self, "marks", None):
                self.marks.turn, self.marks.mark = headsup.turn, headsup._mark
            if getattr(self, "wifi", None):
                self.wifi.turn, self.wifi.mark = headsup.turn, headsup._mark
            if getattr(self, "week", None):
                self.week.turn, self.week.told = headsup.turn, lambda key: headsup.take_in({key: headsup.now().isoformat()})

    def _about_the_past(self, text: str) -> Reply | None:
        """ "What did we talk about yesterday?" when there is nothing to tell, and "forget what we talked about yesterday". See past.py."""
        asked = self._past_asked(text)
        if not asked:
            return None
        if self.actions:
            self.actions.moved_on()
            self.actions.trace = []
        said = self.past.forget_days(asked) if asked.forget else self.past.look_up(asked)[1]
        if asked.forget and self.diary and asked.since:
            self.diary.forget_days(asked.since, asked.until)
            self._pass_on_diary()
        if not said:
            return None  # there is something: for a model (see _from_the_past)
        if asked.forget and asked.until and asked.until > self.past.now():  # today's, so this conversation too
            self.history.drop(lambda text: True)
            if self.cache:
                self.cache.clear()
            if self.memory:
                self.memory.learn_none_of_it()
        self.history.append((text, said))
        return Reply(text=said, spoken=said, decision=Decision("instant", "our past conversations"), model="instant", details={"local": "past"})

    def _past_asked(self, text: str):
        if not self.past or (self.dictation and self.dictation.on) or self.quizzing() or self.noting() or (self.pipelines and self.pipelines.match(text)):
            return None
        return self.past.asked(text)

    def _past_decision(self, text: str) -> Decision | None:
        asked = self._past_asked(text)
        return Decision(self.fallback_decision().route, "our past conversations") if asked and not asked.forget else None

    def _from_the_past(self, text: str, asked, decision: Decision, on_text, remember: bool) -> Reply:
        said, nothing = self.past.look_up(asked)
        if not said:
            self._remember((text, nothing))
            return Reply(text=nothing, spoken=nothing, decision=decision, model="instant", details={"local": "past"})
        reply = self._ask(text, decision, f"{self.build_prompt(text)}\n\n{self.past.about(asked, said)}", on_text, False)
        if remember and reply.text and not reply.hand_over:  # not for the cache: tomorrow the answer is another
            self._remember((text, reply.spoken))
        reply.details["past"] = len(said)
        return reply

    def _about_sharing(self, text: str) -> Reply | None:
        """ "Share your memory with my Mac", and the answers to what he then asks."""
        said = self.shared.handle(text) if self.shared else None
        if not said:
            return None
        if self.actions:
            self.actions.moved_on()
            self.actions.trace = []
        self.history.append((text, said))
        return Reply(text=said, spoken=clean_for_speech(said), decision=Decision("instant", "my memory on your computers"), model="instant",
                     card=self.shared.card, details={"local": "sharing"})

    def _about_what_i_know(self, text: str) -> Reply | None:
        """ "Show me what you know about me", "what leaves my computer?", and the page of it put away again (known.py)."""
        if self.quizzing() or self.noting() or (self.pipelines and (self.pipelines.match(text) or self.pipelines.teaching(text))):
            return None
        said = self.known.handle(text)
        if not said:
            return None
        if self.actions:
            self.actions.moved_on()
            self.actions.trace = []
        self.history.append((text, said))
        return Reply(text=said, spoken=said, decision=Decision("instant", "what I know about you"), model="instant", details={"local": "known"})

    def _about_whom(self, text: str) -> Reply | None:
        """ "Just Faris, never Abu Faris, remember that": kept with no model, and taken as the answer if he has just asked which (right_name.py)."""
        if not self.corrections or not self.actions or self.on_schedule or self.perhaps_not_me or (self.dictation and self.dictation.on) or self.quizzing() or self.noting():
            return None
        if self.pipelines and (self.pipelines.match(text) or self.pipelines.teaching(text)):
            return None
        if not (got := self.corrections.means(text)):
            return None
        who, means, never = got
        said = self.corrections.take_person(who, means, never, said=text)
        open_ = self.actions.pending if self.actions.awaiting() else self.actions.late[0] if self.actions.late else None
        about = open_ and open_.answer and (getattr(open_.answer, "who", "").lower() == who.lower() or re.search(rf"\bWhich {re.escape(who)}\b", shown(open_.question), re.I))
        answer = self.actions.right_names.answer(who, means)
        then = (self._answer_pending(answer) or self._answer_late(answer)) if about else None
        if not about:
            self.actions.moved_on()
            self.actions.trace, self.actions.heard = [], text
        reply = self._did(text, f"{said} {then}" if then else said, "whom you mean by a name", "confirmation" if then else "correction")
        return reply

    def _about_corrections(self, text: str) -> Reply | None:
        """ "What have I corrected?", "forget the second one", "you can show me the orals again" (corrections.py)."""
        if not self.corrections or self.quizzing() or self.noting() or (self.pipelines and (self.pipelines.match(text) or self.pipelines.teaching(text))):
            return None
        said = self.corrections.handle(text, bool(self.actions and self.actions.awaiting() and not self.actions.pending.parked))
        if not said:
            return None
        if self.actions:
            self.actions.moved_on()
            self.actions.trace = []
        self.history.append((text, said))
        return Reply(text=said, spoken=clean_for_speech(said), decision=Decision("instant", "what you have corrected"), model="instant", card=self.corrections.card, details={"local": "correction"})

    def _about_taste(self, text: str) -> Reply | None:
        """ "What have you learned about how I write?", "forget the second one", "stop learning from my changes" (taste.py)."""
        if not self.taste or self.quizzing() or self.noting() or (self.pipelines and (self.pipelines.match(text) or self.pipelines.teaching(text))):
            return None
        said = self.taste.handle(text, bool(self.actions and self.actions.awaiting() and not self.actions.pending.parked))
        if not said:
            return None
        if self.actions:
            self.actions.moved_on()
            self.actions.trace = []
        self.history.append((text, said))
        return Reply(text=said, spoken=clean_for_speech(said), decision=Decision("instant", "how you like things written"), model="instant", card=self.taste.card, details={"local": "taste"})

    def _correction(self, text: str) -> Decision | None:
        """The route for "stop showing me that", "always use the other one": what is meant takes a model that sees the conversation."""
        if not self.corrections or self.on_schedule or self.perhaps_not_me or (self.dictation and self.dictation.on) or self.quizzing() or self.noting() or not self.corrections.spots(text):
            return None
        if self.pipelines and (self.pipelines.match(text) or self.pipelines.teaching(text) or self.pipelines.habit(text)):
            return None
        if self._reacts(text) or self.reactions and self.reactions.rules and self.reactions.cancels(text):
            return None  # "always open Spotify when I open Word", "stop muting Discord when I open a game"
        marks, watch = getattr(self.actions, "marks", None), getattr(self, "on_watch", None)
        if marks and marks.asked(text) or watch and watch.wants(text):
            return None  # "stop telling me about marks" is a switch of its own, and "watch this and always press allow" a job
        if self.actions and re.match(r"\W*(?:(?:jarvis|please|ok|okay)\W+)*(?:stop|quit|no more)\b", text, re.I) and (self.actions.would(text) or self._reads_chats(text)):
            return None  # "stop shuffling", "no more WhatsApp heads-ups": something he can simply switch off
        c = self.cfg.raw.get("corrections") or _MEMORY_MODELS
        claude = c.get("claude") or {}
        return Decision("correction", "something to do differently from now on",
                        base=Route("correction", "", str(c.get("model", "gpt-6-luna")), str(c.get("effort", "low")), claude_model=claude.get("model", ""), claude_effort=str(claude.get("effort", "low")),
                                   prefer=str(c.get("prefer", "claude"))))

    def _corrected(self, text: str) -> bool:
        """Whether a correction is about this request, so that nothing that knows of none may answer it by itself."""
        return bool(self.corrections and self.corrections.touches(text))

    def _learn_correction(self, text: str, decision: Decision, on_text, remember: bool) -> Reply:
        """Take the correction in, say what it comes to, and put right what it was about."""
        said = self.take_correction(text)
        if said is None:  # it was for right now after all, so it is a request like any other
            return self.instant(text) or self._answer(text, self.local_route(text) or self.route(text), on_text, remember)
        c = self.corrections
        redo, draft = (list(self.history)[-5:][c.redo - 1][0] if c.redo else ""), c.redraft and self.actions and self.actions.recent_draft() and not self.actions.draft_sent()
        if self.actions and not draft:
            self.actions.moved_on()
        reply, more = self._did(text, said, decision.reason, "correction"), None
        reply.decision = decision
        last = c._last
        try:
            if draft:
                self.actions.changing = self.actions.last_draft
                more = self._act(text, Decision(self.actions_route, "changing what I was about to do"), self.cfg.routes[self.actions_route])
            elif redo and not self._correction(redo):
                self.always_allow.redoing = True
                try:
                    more = self.instant(redo) or self._answer(redo, self.local_route(redo) or self.route(redo), None, True)
                    if more.hand_over:
                        more = self._answer(redo, self.takes_over(more.decision), None, True)
                finally:
                    self.always_allow.redoing = False
        except CodexError as e:  # the correction itself is kept all the same
            more = Reply(text=str(e), spoken=str(e), decision=decision, model="instant")
        c._last = last  # "forget that" is still about it, whatever was done over
        if more and more.text and not more.hand_over:
            reply.text, reply.spoken, reply.card, reply.raw = f"{said} {more.text}", f"{clean_for_speech(said)} {more.spoken}", more.card, more.raw
            reply.details = {**more.details, **reply.details, "steps": more.details.get("steps", [])}
        return reply

    def take_correction(self, text: str) -> str | None:
        """What to say once `text`, the user's own words, is learned from. None: it is no correction."""
        up = ", ".join(self.stage.open) if self.stage else ""
        card = (self.stage.card or {}).get("title", "") if self.stage and "card" in self.stage.open else ""
        return self.corrections.learn(text, list(self.history)[-5:], f"{up}{f' (the card is titled {card!r})' if card else ''}")

    # --- the character the user made up (own_character.py, character_maker.py) -------
    def _own_changed(self):
        """There is another one now, or none: whoever has the voice, their name and their figure follow at once."""
        design = self.cast.own.design
        self.cast.changed_own()
        if design:
            if self._was_home == design["name"]:  # deleted, and brought back by "undo that"
                self.settings.change("starts_as", "own")
            self._own_name, self._was_home = design["name"], ""
        elif self.cfg.raw.get("starts_as") == "own":
            self.settings.change("starts_as", "jarvis")
            self._was_home = self._own_name
        become = getattr(self.settings.speaker, "become", None)
        if become:
            become(self.cast.voice)
        if self.stage:
            self.stage.bus.publish("character", who=self.cast.who, own=self.cast.own_picture, changed=True)
        self.settings.changed()

    def _show_own(self) -> bool:
        if not self.settings.stage:
            return False
        self.settings._show("own")
        return True

    def for_character(self, text: str) -> bool:
        """Whether this is about making the user's own character, or about the one there is."""
        m = self.maker_of_characters
        if not m or self.on_schedule or (self.dictation and self.dictation.on) or self.quizzing() or self.noting() or (self.pipelines and (self.pipelines.match(text) or self.pipelines.teaching(text))):
            return False
        if m.waiting and (self._still_asking() or self.actions and self.actions.awaiting() and not self.actions.pending.parked):
            return False
        return m.wants(text)

    def _about_character(self, text: str) -> Reply | None:
        """What needs no model of it."""
        said = self.maker_of_characters.handle(text)
        if said and self.actions:
            self.actions.moved_on()  # a "yes" next is to what he asked about the character
            self.actions.trace = []
        if said and self.files:
            self.files.moved_on()
        return self._did(text, said, "about the character you made", "character") if said else None

    def _character_decision(self, text: str) -> Decision | None:
        if not self.for_character(text) or self.maker_of_characters.by_model(text) is None:
            return None
        return Decision("character", "a character of your own", base=self.maker_of_characters.route)

    def _make_character(self, text: str, decision: Decision) -> Reply:
        """Have a model write the character, or change it. A new one comes in by itself, and says hello."""
        used = [self.chosen(decision).model]

        def ask(prompt: str, schema: dict) -> str:
            got = self.services.ask(self.maker_of_characters.route, self.chosen(decision), prompt, asked=decision.service, sandbox="read-only", no_tools=True, output_schema=schema)
            used[0] = got.route.model
            self.services.answered = got.route.service
            return got.text
        try:
            design, note, new = self.maker_of_characters.make(text, ask)
        except OSError as e:
            print(f"[character] {e}")
            raise CodexError("the character couldn't be saved", "unusable") from e
        if self.actions:
            self.actions.moved_on()
            self.actions.trace = []
        user = self.cfg.raw.get("user_name", "sir")
        turn = self.cast.become("own") if new else None
        if turn:
            said, more = f"{turn[0]} If something about me isn't right, say what to change.", {**turn[1], "first": f"{note} {turn[1]['first']}".strip()}
        else:
            said, more = f"{note} {design['name']} is as you asked, {user}. How is this?".strip(), {}
        self.history.append((text, said))
        return Reply(text=said, spoken=said, decision=decision, model=used[0], details={"local": "character", **more})

    def _about_his_style(self, text: str) -> Reply | None:
        """ "Call yourself Nova", "use Emma's voice", "talk a bit slower"."""
        if self.quizzing() or self.noting() or self.aloud and self.aloud.on or (self.pipelines and (self.pipelines.match(text) or self.pipelines.teaching(text))):
            return None
        said = self.style.handle(text)
        if not said:
            return None
        if self.actions:
            self.actions.moved_on()
            self.actions.trace = []
        self.history.append((text, said))
        return Reply(text=said, spoken=said, decision=Decision("instant", "my name, voice or colour"), model="instant", details={"local": "style"})

    def _show_line(self, title: str, line: str):
        """A line to read aloud (voice_recording.py), or none any more."""
        if self.stage and line:
            self.stage.put_up(title, line)
        elif self.stage and (self.stage.card or {}).get("title", "").startswith("Read this aloud"):
            self.stage.hide("card")

    def _about_a_recorded_voice(self, text: str) -> Reply | None:
        """ "Record a voice for you", "use my recorded voice", and the answers while he takes one down."""
        it = self.voice_recording
        if it.state == "asked" and self.actions and self.actions.awaiting():  # what he asked since is what a "yes" is for
            it.stop()
        if not it.state and (self._mid_answer() or self.noting() or self.aloud and self.aloud.on) or self.actions and self.actions.awaiting() or \
                self.files and self.files.waiting() or self.pipelines and (self.pipelines.match(text) or self.pipelines.teaching(text)):
            return None
        said = it.handle(text, here=not (self.away_speaker or self.on_schedule))
        if not said:
            return None
        if self.actions:
            self.actions.moved_on()
            self.actions.trace = []
        self.history.append((text, said))
        return Reply(text=said, spoken=said, decision=Decision("instant", "the voice I speak in"), model="instant", details={"local": "recorded_voice"})

    def _about_mood(self, text: str) -> Reply | None:
        """ "How do I sound?", "stop reading my mood". A pipeline with this phrase comes first."""
        if self.quizzing() or self.noting() or (self.pipelines and (self.pipelines.match(text) or self.pipelines.teaching(text))):
            return None
        said = self.moods.handle(text)
        if not said:
            return None
        if self.actions:
            self.actions.moved_on()
            self.actions.trace = []
        self.history.append((text, said))
        return Reply(text=said, spoken=said, decision=Decision("instant", "how you sound"), model="instant", details={"local": "mood"})

    def _about_my_voice(self, text: str) -> Reply | None:
        """ "Do you know my voice?", "listen to everyone", "forget my voice". A pipeline with this phrase comes first."""
        if not self.my_voice or self.quizzing() or self.noting() or (self.pipelines and (self.pipelines.match(text) or self.pipelines.teaching(text))):
            return None
        said = self.my_voice.handle(text)
        if not said:
            return None
        if self.actions:
            self.actions.moved_on()
            self.actions.trace = []
        self.history.append((text, said))
        return Reply(text=said, spoken=said, decision=Decision("instant", "whose voice I listen to"), model="instant", details={"local": "my_voice"})

    def use_other(self, other):
        """Have the user's other computer do things, and do what it asks (other_computer.py)."""
        self.other = self.follow.other = other
        self.move_to_other = None
        if not other:
            return
        other.came, self.follow.mac = self.follow.came, other.shared.mac
        if self.house_party:
            other.party_here = self.house_party.from_there
        other.files = self.files
        if self.actions:
            self.actions.other = other
            other.text_source = self._apple_source
            other.before_text = lambda leaving: self.actions.last_moment.hold(leaving)
        if self.selection:
            other.copied, other.copy = self.selection.desk.copied, self.selection.desk.put_on_clipboard
        if self.actions:
            from .in_front import make_in_front

            other.in_front = make_in_front(self.actions.pc, self.files)
            other.open_page, other.open_file = self.actions.pc.open_url, self.actions.pc._start
            if (self.cfg.raw.get("move_to_other") or {}).get("enabled", True):
                from .move_to_other import MoveToOther

                self.move_to_other = other.move = MoveToOther(self, other)
        if self.files:
            other.show_file = self.files.reveal
            hands = self.actions
            other.off_here = lambda: bool(hands.power.shutdown_set() or hands.power.going() or hands.asking_about_power())
        other.did = self.deeds.finished
        other.done_here = lambda: next((d.at for d in reversed(self.deeds.items) if not d.alone and not d.undone), None)

    def _about_following(self, text: str) -> Reply | None:
        """ "Come to my iPad", "come back" (follow.py). Nothing else moves on with it, and it isn't kept in the conversation: an open question, or
        what "it" was, is still the same on the other screen."""
        if self.dictation and self.dictation.on or self.noting() or (self.pipelines and (self.pipelines.match(text) or self.pipelines.teaching(text))):
            return None
        if self.move_to_other and not self.quizzing() and (said := self.move_to_other.handle(text)):
            self.actions.trace = []
            return self._did(text, said, "move work between linked computers", "move_to_other")
        far = self.away_speaker
        said = self.follow.handle(text, on_phone=bool(far) and not getattr(far, "computer", False), from_computer=bool(getattr(far, "computer", False)))
        if not said:
            return None
        return Reply(text=said, spoken=said, decision=Decision("instant", "which screen I'm on"), model="instant", details={"local": "follow"})

    def _make_remote(self):
        from .phone_hands import make_hands
        from .phone_remote import make_remote

        it = make_remote(self.cfg, self.phone)
        if it:
            pc, screen = getattr(self.actions, "pc", None), getattr(self.actions, "screen", None)
            it.pc, it.guard, self.phone.remote = pc, self.guard, it
            it.hands = make_hands(pc, eyes) if pc and (eyes := getattr(screen, "screen", None)) else None
        return it

    def _about_remote(self, text: str) -> Reply | None:
        """ "Use my phone as a remote", "stop the remote" (phone_remote.py). A question that is open stays open."""
        if self.remote and self.remote.ends(text):  # whatever else is going on
            said = self.remote.handle(text)
            return Reply(text=said, spoken=said, decision=Decision("instant", "your phone as a remote"), model="instant", details={"local": "phone_remote"})
        if not self.remote or self.dictation and self.dictation.on or self.noting() or (self.pipelines and (self.pipelines.match(text) or self.pipelines.teaching(text))):
            return None
        far = self.away_speaker
        here = not (far or self.on_schedule or self.perhaps_not_me or self.always_allow.standing_in or self.actions and self.actions.last_moment.source == "computer")
        said = self.remote.handle(text, here, on_phone=bool(getattr(far, "plays", False)) and not getattr(far, "computer", False))
        if not said:
            return None
        self.history.append((text, said))
        return Reply(text=said, spoken=said, decision=Decision("instant", "your phone as a remote"), model="instant", details={"local": "phone_remote"})

    def _about_guard(self, text: str) -> Reply | None:
        """ "Guard my PC", "stop guarding", "who touched my PC?" (guard.py). A question that is open stays open."""
        if not self.guard or self.dictation and self.dictation.on or self.noting() or (self.pipelines and (self.pipelines.match(text) or self.pipelines.teaching(text))):
            return None
        said = self.guard.handle(text, far=bool(self.away_speaker))
        if not said:
            return None
        if self.guard.came_back(text) and (held := self._about_held_place(text)):  # their windows too
            return replace(held, text=f"{said} {held.text}", spoken=f"{said} {held.spoken}")
        self.history.append((text, said))
        return Reply(text=said, spoken=said, decision=Decision("instant", "guarding the computer"), model="instant", details={"local": "guard"})

    def _about_game_tuning(self, text: str) -> Reply | None:
        """ "Make this game run smoother", "what's my frame rate?", "put my game settings back" (game_tuner.py)."""
        if not self.game_tuner or self.quizzing() or self.noting() or (self.pipelines and (self.pipelines.match(text) or self.pipelines.teaching(text))):
            return None
        before = self.actions.pending if self.actions else None
        said = self.game_tuner.handle(text)
        if said is None:
            return None
        if self.actions and self.actions.pending is before:
            self.actions.moved_on()
        return self._did(text, said, "how your game runs", "game_tuner")

    def _about_game_server(self, text: str) -> Reply | None:
        """ "Host a Minecraft server for us", "invite Omar to the Minecraft server", "join Omar's Minecraft server" (game_server.py)."""
        if not self.game_server or self.quizzing() or self.noting() or (self.pipelines and (self.pipelines.match(text) or self.pipelines.teaching(text))):
            return None
        said = self.game_server.handle(text)
        return self._did(text, said, "a Minecraft server", "game_server") if said else None

    def _about_house_party(self, text: str) -> Reply | None:
        """ "House party protocol", "party's over" (house_party.py). A question that is open stays open."""
        if not self.house_party or self.dictation and self.dictation.on or self.noting() or (self.pipelines and (self.pipelines.match(text) or self.pipelines.teaching(text))):
            return None
        said = self.house_party.handle(text, from_computer=bool(getattr(self.away_speaker, "computer", False)))
        if not said:
            return None
        self.history.append((text, said))
        return Reply(text=said, spoken=said, decision=Decision("instant", "the house party"), model="instant", details={"local": "house_party"})

    def _about_clean_slate(self, text: str) -> Reply | None:
        """ "Clean slate protocol", a change to what it would do, and "stop" while it does it (clean_slate.py)."""
        if not self.clean_slate or self.quizzing() or self.dictation and self.dictation.on or self.noting() or (self.pipelines and (self.pipelines.match(text) or self.pipelines.teaching(text))):
            return None
        said = self.clean_slate.handle(text)
        return self._did(text, said, "the clean slate protocol", "clean_slate") if said else None

    def _take_up(self, talk, card):
        """Go on with what was said on the other computer."""
        for one in talk:
            if one not in self.history:
                self.history.append(one)
        if card and self.stage:
            self.stage.put_up(card["title"], card["text"])

    def _about_the_other_computer(self, text: str) -> Reply | None:
        """ "Open this page on my Mac", "send my physics IA to my PC", and the answers to what the other one asks.
        A pipeline with this phrase comes first, and so does a note that is being taken down."""
        if not self.other or self.noting() or (self.pipelines and (self.pipelines.match(text) or self.pipelines.teaching(text))):
            return None
        said = self.other.answer(text) or (None if self.quizzing() else self.other.handle(text))
        if not said:
            return None
        if self.actions:
            self.actions.moved_on()
            self.actions.trace = []
        if self.files and not self.files.waiting():
            self.files.moved_on()
        self.history.append((text, said))
        return Reply(text=said, spoken=clean_for_speech(said), decision=Decision("instant", "your other computer"), model="instant",
                     card=self.other.card, details={"local": "other_computer", **self.other.last})

    def _about_friends(self, text: str) -> Reply | None:
        """ "Ask Omar's Jarvis when he's free", "connect me with Omar's Jarvis" (friend_talk.py). A pipeline with this phrase comes first,
        and so does a note that is being taken down."""
        if not self.friend_talk or self.quizzing() or self.noting() or (self.pipelines and (self.pipelines.match(text) or self.pipelines.teaching(text))):
            return None
        from .phone_share import PhoneShare

        if PhoneShare.setup_request(text):
            return None  # "Send to Jarvis" is the shortcut's name
        if self.shown and self.shown.given(text):  # "tell Omar's Jarvis how to log my hours" sends a trick, not those words
            return None
        if self.walkie and (said := self.walkie.handle(text)):  # "talk to Omar"
            self.actions.trace = []
            return self._did(text, said, "the walkie-talkie", "walkie")
        helped = self.friend_help.handle(text) if self.friend_help else None  # "help Omar fix his printer"
        planned = self.friend_plans.handle(text) if self.friend_plans and not helped else None  # "plan Aqaba with Omar and Sara"
        watched = self.watch_together.handle(text) if self.watch_together and not (helped or planned) else None  # "watch this with Omar"
        beamed = self.friend_beam.handle(text) if self.friend_beam and not (helped or planned or watched) else None  # "beam this clip to Omar"
        said = helped or planned or watched or beamed or self.friend_talk.handle(text)
        if not said:
            return None
        self.actions.trace = []
        if self.files and not self.files.waiting():
            self.files.moved_on()
        if helped:
            return self._did(text, said, "helping a friend", "friend_help")
        if planned:
            return self._did(text, said, "a plan with friends", "friend_plan")
        if watched:
            return self._did(text, said, "watching with a friend", "watch_together")
        if beamed:
            return self._did(text, said, "a file for a friend", "friend_beam")
        return replace(self._did(text, said, "a friend's Jarvis", "friends"), card=self.friend_talk.card)

    def for_both(self, text: str) -> tuple[str, str] | None:
        """ "Open Spotify on my Mac and Word on my PC": the Mac's part is done. What to say about it, and what is left for here ("" if nothing is)."""
        if not self.other or (self.dictation and self.dictation.on) or self.noting() or self.quizzing() or \
                (self.pipelines and (self.pipelines.match(text) or self.pipelines.teaching(text))) or \
                (self.projects and (self.projects.understand(text) or self.projects.about(text))):  # "tell the Jarvis project I updated him on the PC and the Mac"
            return None
        if self.show_first and self.show_first.before_dispatch(text):
            return None
        both = self.other.for_both(text)
        if both:
            if self.actions:
                self.actions.moved_on()
            self.history.append((text, both[0]))
        return both

    def _weekend(self) -> int:
        """The day the weekend starts, 0 being Monday. Friday, as in Amman, unless the weather is known to be for elsewhere."""
        return self.trips._weekend() if self.trips and self.trips._home_code() else 4

    @staticmethod
    def _film(text: str) -> dict:
        """Marks it as an alarm that is to be like in the films, for the guide."""
        from .wake_up import film

        return {"wake_up": True} if film(text)[1] else {}

    def _about_repeats(self, text: str) -> Reply | None:
        """ "Every Sunday at 6, check my Gmail", "what jobs do you have?", "stop the Gmail job". A pipeline with this phrase comes first."""
        if not self.repeats or self.quizzing() or (self.pipelines and (self.pipelines.match(text) or self.pipelines.teaching(text))):
            return None
        if self.actions.awaiting() and not self.actions.pending.parked and self.repeats.waiting() and self.confirms(text):
            return None  # "Shall I send it?" was asked too, and is what a yes is about
        said = self.repeats.handle(text)
        if not said:
            return None
        self.actions.moved_on()
        self.actions.trace = []
        self.history.append((text, said))
        return Reply(text=said, spoken=said, decision=Decision("reminders", "a repeating job"), model="instant", card=self.repeats.card, details={"local": "schedule", **self._film(text)})

    def _local_reminder(self, text):
        waiting = self.actions and self.actions.pending
        studying = self.focus.handle(text) if self.focus else None
        said = studying or (self.reminders.handle(text) if self.reminders else None)
        if said:
            if self.actions and self.actions.pending is waiting:
                self.actions.moved_on()
            self.history.append((text, said))
            return Reply(text=said, spoken=said, decision=Decision("reminders", "kept on this PC"), model="instant",
                         details={"local": "study" if studying else "reminder", **self._film(text)})

    def join_places(self):
        places = self.phone.places
        places.brain = self
        places.reactions, places.reminders, places.briefing = self.reactions, self.reminders, self.briefing
        if self.reactions:
            self.reactions.places = places
        if self.reminders:
            self.reminders.places = places

    def _join_reactions(self, actions):
        """Join what he is to do when something happens to all that can tell him it has (reactions.py)."""
        from .files import usual_folders
        from .headsup import idle_seconds
        from .helpers import QUEUES

        from .folder_rules import FolderRules

        r = actions.reactions = self.reactions
        r.folders = FolderRules(self, r)
        chats = lambda: getattr(getattr(self.actions, "messages", None), "chats", None)
        r.alerts, r.mail = lambda: getattr(chats(), "alerts", None), lambda: getattr(self.actions, "mail_alerts", None)
        r.pages, r.marks, r.watch = lambda: self.pages, lambda: getattr(self.actions, "marks", None), lambda: self.on_watch
        r.queues = lambda: {kind: q for kind, name in QUEUES.items() if (q := getattr(self, name, None)) is not None}
        r.lately = lambda: chats()._lately() if chats() else ""
        r.app, r.hands, r.idle = self._program, actions, idle_seconds
        r.windows = lambda: self.workspaces.desktop.windows() if self.workspaces else []
        r.game = lambda: self.gaming.playing if self.gaming else None
        r.downloads = lambda: usual_folders()[0]
        route = self.cfg.routes.get("chat") or self.cfg.routes[self.fallback_decision().route]
        r.ask = lambda prompt, schema: self.services.ask(route, self.services.choose(route)[0], prompt, sandbox="read-only", output_schema=schema, no_tools=True).text
        self.one_jobs.working = lambda: any(j.get("state") == "running" for q in r.queues().values() for j in list(q.jobs))
        r.attach()

    def _program(self, name: str) -> str | None:
        """What a program that is on this computer, or open now, is called, or None."""
        from .workspaces import _CALLED, called

        name = name.strip().casefold()
        if not name or len(name.split()) > 5:
            return None
        there = [*_CALLED.values(), *(called(w) for w in self.reactions.windows())]
        found = next((n for n in there if n.casefold() == name), None)
        try:
            app = None if found else self.actions.pc._app(name)
        except Exception:
            app = None
        return found or (app["Name"] if app and set(name.split()) <= set(app["Name"].casefold().split()) else None)

    def _to_react(self, text: str):
        """The action for "when my download finishes, open it", or None."""
        return self.reactions.understand(text) if self._reacts(text) else None

    def _reacts(self, text: str) -> bool:
        """Whether something is to be done once something else happens (reactions.py), though it may take a model to say what "the doc" is. A pipeline with
        this phrase comes first."""
        return bool(self.reactions and not self.on_schedule and self.actions_route in self.cfg.routes and not self.quizzing() and not self.noting() and
                    not (self.pipelines and (self.pipelines.match(text) or self.pipelines.teaching(text))) and not self._busy_asked(text) and not (self.on_watch and queue_watch.asked(text)) and self.reactions.wants(text))

    def _about_reactions(self, text: str) -> Reply | None:
        """ "What are you waiting for?", "cancel that", "don't open the doc when Omar replies"."""
        if not self.reactions or self.on_schedule or self.quizzing() or self.noting() or self.pipelines and (self.pipelines.match(text) or self.pipelines.teaching(text)):
            return None
        if self.actions.awaiting() and not self.actions.pending.parked:
            return None
        if self.reactions.folders and (said := self.reactions.folders.handle(text)):
            return self._did(text, said, "a rule for new files", "folder_rule")
        waiting = self.actions.pending
        said = self.reactions.handle(text)
        if not said:
            return None
        if self.actions.pending is waiting:
            self.actions.moved_on()
        self.actions.trace = []
        self.history.append((text, said))
        return Reply(text=said, spoken=clean_for_speech(said), decision=Decision("reminders", "what I do when something happens"), model="instant", card=self.reactions.card, details={"local": "reaction"})

    def _ask_about_job(self, question: str, yes, no):
        self.actions._ask(question, yes, about="A job they had set for an earlier time")
        self.actions.pending.unasked = True
        self.actions.pending.refused, self.actions.pending.expires = no, time.time() + ANSWERING

    def _one_job(self, text: str):
        """The action for "at 1 tonight, sort out my downloads", or None."""
        if not self.one_jobs or self.on_schedule or self.actions_route not in self.cfg.routes or self.quizzing() or self.noting() or \
                self.pipelines and (self.pipelines.match(text) or self.pipelines.teaching(text)) or not self.one_jobs.wants(text):
            return None
        from .actions.runner import Action

        what, due = self.one_jobs.split(text)
        return Action("one_job", "add", text=what, subject=due.isoformat(timespec="seconds"))

    def _about_one_jobs(self, text: str) -> Reply | None:
        """ "At 1 tonight, build my chemistry vault", "what have you got set for tonight?", "make it 2" (one_job.py), as far as that takes no model.
        A pipeline with this phrase comes first."""
        if not self.one_jobs or self.on_schedule or self.quizzing() or self.noting() or self.pipelines and (self.pipelines.match(text) or self.pipelines.teaching(text)):
            return None
        if self.actions.awaiting() and not self.actions.pending.parked and self.confirms(text):
            return None
        said = self.one_jobs.handle(text)
        if said is None and self._one_job(text) and self.one_jobs.is_quick(text):
            _, said = self.one_jobs.set(text)
        if not said:
            return None
        self._after_job(said)
        self.history.append((text, said))
        return Reply(text=said, spoken=clean_for_speech(said), decision=Decision("reminders", "a job for later"), model="instant", card=self.one_jobs.card, details={"local": "one_job"})

    def _about_later(self, text: str) -> Reply | None:
        """ "What's waiting to go?", "cancel the message to Omar", "make it 8": messages set to go later. A pipeline with this phrase comes first."""
        if not self.later or self.on_schedule or self.quizzing() or (self.pipelines and (self.pipelines.match(text) or self.pipelines.teaching(text))):
            return None
        from .actions import ActionError

        try:
            said = self.later.handle(text)
        except ActionError as e:
            said = str(e)
        if not said:
            return None
        self.actions.trace = []
        self.history.append((text, said))
        return Reply(text=said, spoken=clean_for_speech(said), decision=Decision("instant", "messages to send later"), model="instant", card=self.later.card, details={"local": "send_later"})

    def _about_update_reminders(self, text: str) -> Reply | None:
        """ "Remind me later" to "Shall I update?", and "stop reminding me about updates"."""
        if not self.update_reminders or self.quizzing() or (self.pipelines and (self.pipelines.match(text) or self.pipelines.teaching(text))):
            return None
        said = self.update_reminders.handle(text)
        if not said:
            return None
        self.actions.moved_on()
        self.history.append((text, said))
        return Reply(text=said, spoken=said, decision=Decision("reminders", "reminders of updates"), model="instant", details={"local": "version"})

    def _mend(self, fixes):
        """Have him put his own errors right with `fixes`, or None."""
        self.fixes = fixes
        if fixes is None:
            return
        self.log.noticed = fixes.seen
        fixes.resets = lambda: self.services.resets_at(CLAUDE)
        fixes.others = lambda: bool(self.changes)
        fixes.unattended = lambda: bool(self.always_allow._not_from() if getattr(self, "always_allow", None) else self.on_schedule or self.away_speaker or self.perhaps_not_me)  # not their own words, at this computer
        fixes.set_nights = lambda how: self.settings.change("fixes.nights", how)
        fixes.where = lambda: "the people who make me" if self.changes else f"the {self.suggestions.project} project" if self.suggestions and not self.reports else ""
        fixes.pass_to = self._pass_fix_on
        for job in (getattr(self, k, None) for k in ("research", "legion", "skills", "plugins", "lessons", "vault_maker", "maker", "gadgets", "podcasts", "palaces", "workshop", "errands", "changes", "replays", "reels", "deals", "new_pc", "scam_check")):
            if job:
                job.went_wrong = fixes.went_wrong

    def _pass_fix_on(self, job: dict, files: dict[str, bytes], diff: str) -> str:
        """ "Pass your fix on": to his own project, or to the public page he came from. It holds his own code and made-up values, and nothing of the user's."""
        from . import release
        from .actions.pc import ActionError
        from .fixes import SENT

        if self.changes:
            got = release.installed()
            return self.changes.pass_on(job["title"], f"{job['wrong']} {job['summary']}", job["checked"], job["by"], files, diff, f"v{got['version']}" if got else self.fixes.faults.version)
        if not self.suggestions or self.reports:
            return f"I have nobody to pass it on to, {self.actions.user}."
        cut = f"\n(The first {SENT} letters.)" if len(diff) > SENT else ""
        try:
            return self.suggestions.projects.send(self.suggestions.project, f"A fix {self.suggestions.assistant} made for an error in his own code, sent because the user asked. It runs in this copy only, and the next update replaces it, so "
                                                  f"please look it over and put it in for good if it is right.\n\n{job['title']}\n\nWhat went wrong: {job['wrong']}\nWhat is different: {job['summary']}\n"
                                                  f"The error: {self.fixes.faults.told(job['fault'])}\nVersion: {job['version']}\n{job['checked']}\n\n{diff[:SENT]}{cut}")
        except ActionError as e:
            return str(e)

    def _about_fixes(self, text: str) -> Reply | None:
        """ "Fix yourself", "show me your fix", "take your fix out" (fixes.py)."""
        if not self.fixes or not self.actions or self.quizzing() or (self.pipelines and (self.pipelines.match(text) or self.pipelines.teaching(text))):
            return None
        got = self.fixes.handle(text)
        if not got:
            return None
        said, card, yes, no = got
        self.actions.moved_on()
        self.actions.trace = []
        if card and self.stage:
            self.stage.put_up(**card)
        if yes:
            self.actions._ask(said, yes)
            self.actions.pending.refused = no
        self.history.append((text, said))
        return Reply(text=said, spoken=said, decision=Decision("instant", "putting myself right"), model="instant", details={"local": "fix"})

    def _about_always(self, text: str) -> Reply | None:
        """ "Start with my computer" (with_computer.py), "did you crash?" (cut_off.py), "check my sign-ins" (morning_check.py), "test yourself" (self_test.py). A pipeline with this phrase comes first."""
        if not self.actions or self.quizzing() or (self.pipelines and (self.pipelines.match(text) or self.pipelines.teaching(text))):
            return None
        from . import with_computer
        from .reminders import tidy

        t = tidy(text)
        user = str(self.cfg.raw.get("user_name", "sir"))
        for local, handle in (("always", lambda: with_computer.handle(t, user)), ("cut_off", lambda: self.doing and self.doing.handle(t, user)),
                              ("morning_check", lambda: self.morning and self.morning.handle(t)), ("self_test", lambda: self.self_test and self.self_test.handle(t))):
            said = handle()
            if said:
                if local == "self_test" and self.self_test.card and self.stage:
                    self.stage.put_up(**self.self_test.card)
                return self._saved_time(text, said, Decision("instant", "about how I run"), {"local": local})
        return None

    def _about_habits(self, text: str) -> Reply | None:
        """The answer to "Shall I do it for you from now on?", and "what habits have you noticed?" """
        if not self.habits or self.quizzing() or (self.pipelines and (self.pipelines.match(text) or self.pipelines.teaching(text))):
            return None
        names = self.habits.opens(text) if self.on_schedule else []
        if names:  # the job that came of one: no model has to be asked what "open Obsidian and Spotify" means
            from .actions import Action, Plan

            self.actions.moved_on()
            self.actions.trace, self.actions.heard = [], text
            return self._did(text, self.actions.run(Plan(actions=[Action("open", n) for n in names])), "something you usually open", "quick_command")
        if self.on_schedule or self.actions.awaiting() and not self.actions.pending.parked and self.confirms(text):
            return None
        said = self.habits.handle(text)
        if not said:
            return None
        self.actions.moved_on()
        self.actions.trace = []
        self.history.append((text, said))
        return Reply(text=said, spoken=said, decision=Decision("reminders", "your habits"), model="instant", card=self.habits.card, details={"local": "habits"})

    def _page_in_front(self) -> tuple[str, str] | None:
        """(address, title) of the web page the user is looking at: the browser window furthest forward, as his own display may be over it."""
        from .quick_ask import current
        if request := current.get():
            return (request.front.value, request.front.title) if request.front.kind == "page" and not request.files else None
        from .actions.front_text import BROWSER_NAME
        from .actions.windows import BROWSERS, web_address
        from .in_front import make_in_front

        front = make_in_front(self.actions.pc, self.files)
        w = next((w for w in front.desktop.windows() if not w.minimised and (w.exe.lower() in BROWSERS or w.exe.lower() == "safari.exe")), None) if front else None
        url = web_address(front._address(w)) if w else ""
        return (url, BROWSER_NAME.sub("", w.title).strip()) if url else None

    def _go_in_tab(self, was: str, to: str) -> bool:
        """Have the tab that is at `was`, in the browser window furthest forward, go to `to`. False if it isn't there any more."""
        from .actions.front_text import FrontText
        from .actions.windows import BROWSERS, web_address
        from .in_front import make_in_front
        from .mac import IS_MAC

        front = make_in_front(self.actions.pc, self.files)
        w = next((w for w in front.desktop.windows() if not w.minimised and (w.exe.lower() in BROWSERS or w.exe.lower() == "safari.exe")), None) if front else None
        if not w or web_address(front._address(w)) != was:
            return False
        return front.desktop.go_to(w, was, to) if IS_MAC else FrontText(front.desktop).go_to(w.id, to)

    def _to_watch(self, text: str):
        """The action if `text` wants a web page watched, else None. A pipeline with this phrase comes first."""
        if not self.pages or self.actions_route not in self.cfg.routes or self.quizzing() or (self.pipelines and (self.pipelines.match(text) or self.pipelines.teaching(text))):
            return None
        return self.pages.understand(text)

    def _always_presses(self, detail: str, words: str) -> bool:
        """Whether the user has it set that he may press such a button without asking (always_allow.py)."""
        always = getattr(self, "always_allow", None)
        try:
            return bool(always and always.on and always.covers("screen", detail, words))
        except Exception as e:
            print(f"(always allow couldn't be asked: {e.__class__.__name__})")
            return False

    def _for_match(self, text):
        q = self.match.request(text)
        if not q or self.quizzing() or self.noting() or self.on_schedule or self.always_allow.standing_in or (self.dictation and self.dictation.on):
            return None
        if not q.team and q.kind in ("score", "scorers") and (self.at_chess() or self.quiz and self.quiz.on_hold or self.gaming and self.gaming.playing and not self.match.watch):
            return None
        if self.pipelines and (self.pipelines.match(text) or self.pipelines.teaching(text)):
            return None
        return q

    def _match_route(self):
        return Decision("match", "a football match", chosen=Route("match", "Football scores", "instant", service=""))

    def _match_reply(self, text, q):
        said = self.match.handle(q) or "Which match did you mean?"
        return self._saved_time(text, said, self._match_route(), {"local": "match"})

    def _about_watch(self, text: str) -> Reply | None:
        """ "Are you still watching it?", "stop watching", while he watches a window (on_watch.py)."""
        if not self.on_watch or self.quizzing() or (self.pipelines and (self.pipelines.match(text) or self.pipelines.teaching(text))):
            return None
        said = self.on_watch.handle(text, pages=bool(self.pages and self.pages.items)) or self.on_watch.queued(text)  # "tell me when my match is found"
        if not said:
            return None
        if self.on_watch.everything and self.pages and self.pages.items:  # "what are you watching?"
            said = f"{said} {self.pages.handle(text)}"
        self.actions.moved_on()
        self.actions.trace = []
        self.history.append((text, said))
        return Reply(text=said, spoken=clean_for_speech(said), decision=Decision("instant", "what I'm watching"), model="instant", card=self.on_watch.card, details={"local": "screen_watch"})

    def _about_pages(self, text: str) -> Reply | None:
        """ "What are you watching?", "stop watching the PS5", and "open it" once he has spoken up about a page."""
        if not self.pages or self.quizzing() or (self.pipelines and (self.pipelines.match(text) or self.pipelines.teaching(text))):
            return None
        mail = getattr(self.actions, "mail_alerts", None)
        said = self.pages.handle(text, only=not (mail and mail.people))
        if not said:
            return None
        self.actions.moved_on()
        self.actions.trace = []
        self.history.append((text, said))
        return Reply(text=said, spoken=clean_for_speech(said), decision=Decision("instant", "pages I'm watching"), model="instant", card=self.pages.card, details={"local": "page_watch"})

    def _to_show(self, text: str):
        """The action if `text` asks for something on his own display that takes a while: pictures, a video, a thing in 3D that is still to be
        built, or the news from a country. Else None. A pipeline with this phrase comes first."""
        if not self.actions or not self.stage or self.actions_route not in self.cfg.routes or self.quizzing() or self._changing() or \
                (self.actions.awaiting() and not self.actions.pending.parked) or (self.pipelines and (self.pipelines.match(text) or self.pipelines.teaching(text))):
            return None
        return next((a for it in (self.dreams, self.missions, self.pictures, self.solids, self.globe) if it for a in [it.understand(text)] if a), self.missions.one_more(text) if self.missions else None)

    def _about_3d(self, text: str) -> Reply | None:
        """ "Show me how a jet engine works", "how far is London?", and what is said about either while it is up ("take it apart", "and from Dubai?")."""
        if not (self.solids or self.globe) or self.quizzing() or (self.actions.awaiting() and not self.actions.pending.parked) or (self.pipelines and (self.pipelines.match(text) or self.pipelines.teaching(text))):
            return None
        from .actions import ActionError

        said, tour, kind = None, None, "model_3d"
        if self.solids:
            said = self.solids.handle(text)
            a = None if said or not self.stage else self.solids.understand(text)
            if a and self.solids.ready(a):
                try:
                    said = self.solids.act(a.target, a.text)
                except ActionError:
                    return None
            tour = self.solids.tour if said and not self.tongues.about() else None  # in another language it is translated, all at once
            if said and self.sketches and self.sketches.made and self.solids.on and self.solids.on.thing is self.sketches.made[-1].thing:
                self.sketches.told(text)  # "take it apart", then "make the wheels bigger"
        if not said and self.globe:
            said, kind = self.globe.handle(text), "globe"
        if not said:
            return None
        self.actions.moved_on()
        self.actions.trace = []
        self.history.append((text, said))
        return Reply(text=said, spoken=clean_for_speech(said), decision=Decision("instant", "in 3D"), model="instant", details={"local": kind}, board=tour)

    def _about_insides(self, text: str) -> Reply | None:
        """ "Take yourself apart", "what does your memory do?", "put yourself back together" (insides.py). No model call."""
        if not self.stage or self.quizzing() or (self.actions and self.actions.awaiting() and not self.actions.pending.parked) or (self.pipelines and (self.pipelines.match(text) or self.pipelines.teaching(text))):
            return None
        got = insides.handle(self.stage, text)
        if not got:
            return None
        said, tour = got
        if self.actions:
            self.actions.moved_on()
            self.actions.trace = []
        self.history.append((text, said))
        return Reply(text=said, spoken=clean_for_speech(said), decision=Decision("instant", "what I'm made of"), model="instant", details={"local": "insides"},
                     board=None if self.tongues.about() else tour)  # in another language it is translated, all at once

    def _recall(self, text: str) -> str:
        """What he knows about the user, for a prompt."""
        if self.stage and self.memory.facts:
            self.stage.recalled()
        return self.memory.about(text)

    def _about_missions(self, text: str) -> Reply | None:
        """ "Show me the mission", "raise the budget to 300", "zoom in on the fort", "show me day two" (missions.py). No model call."""
        if not self.missions or self.quizzing() or (self.actions.awaiting() and not self.actions.pending.parked) or (self.pipelines and (self.pipelines.match(text) or self.pipelines.teaching(text))):
            return None
        said = self.missions.handle(text)
        if not said:
            return None
        self.actions.moved_on()
        self.actions.trace = []
        self.history.append((text, said))
        return Reply(text=said, spoken=clean_for_speech(said), decision=Decision("instant", "your mission"), model="instant", details={"local": "mission"})

    def _about_heavens(self, text: str) -> Reply | None:
        """ "Show me tonight's sky", "what's that bright star in the west?", "when can I see the space station?" (heavens.py). No model call."""
        if not self.heavens or self.quizzing() or (self.actions.awaiting() and not self.actions.pending.parked) or (self.pipelines and (self.pipelines.match(text) or self.pipelines.teaching(text))):
            return None
        said = self.heavens.handle(text)
        if not said:
            return None
        self.actions.moved_on()
        self.actions.trace = []
        self.history.append((text, said))
        return Reply(text=said, spoken=clean_for_speech(said), decision=Decision("instant", "the sky"), model="instant", details={"local": "heavens"})

    def _about_planes(self, text: str) -> Reply | None:
        """ "What plane is that?", "show me the planes above me", "where is it going?" (planes.py). No model call."""
        if not self.planes or self.quizzing() or (self.actions.awaiting() and not self.actions.pending.parked) or (self.pipelines and (self.pipelines.match(text) or self.pipelines.teaching(text))):
            return None
        said = self.planes.handle(text)
        if not said:
            return None
        self.actions.moved_on()
        self.actions.trace = []
        self.history.append((text, said))
        return Reply(text=said, spoken=clean_for_speech(said), decision=Decision("instant", "the planes above"), model="instant", details={"local": "planes"})

    def _to_mix(self, text: str):
        """The action if `text` asks for a new playlist, or a change to the one he has just made, else None. A pipeline with this phrase comes first."""
        if not self.playlists or self.actions_route not in self.cfg.routes or self.quizzing() or self._changing() or \
                (self.actions.awaiting() and not self.actions.pending.parked) or (self.pipelines and (self.pipelines.match(text) or self.pipelines.teaching(text))):
            return None
        return self.playlists.asked(text)

    def _about_replays(self, text: str) -> Reply | None:
        """ "Break down my last clip", "take me through it", "the next moment", "show me the mistakes" (replays.py). A pipeline with this
        phrase comes first. With something to go through (replays.tour), main shows it."""
        if not self.replays or self.quizzing() or self.noting() or self._for_chess(text) or (self.pipelines and (self.pipelines.match(text) or self.pipelines.teaching(text))):
            return None
        if self.actions and self.actions.awaiting() and not self.actions.pending.parked and self.confirms(text):
            return None  # a yes to something else
        last = self.history.last() if self.history else ""
        said = self.replays.handle(text, "clip" in last.lower(), last)
        if not said:
            return None
        if self.actions:
            self.actions.moved_on()
            self.actions.trace = []
        self.history.append((text, said))
        return Reply(text=said, spoken=clean_for_speech(said), decision=Decision("instant", "your clip"), model="instant", details={"local": "replay"})

    def _about_hum(self, text: str) -> Reply | None:
        tracks = self.hum_tracks
        if not tracks.enabled or self.away_speaker or self.on_schedule or self._mid_answer() or self.noting() or self.actions and self.actions.awaiting():
            return None
        if self.files and self.files.waiting() or self.pipelines and (self.pipelines.match(text) or self.pipelines.teaching(text)):
            return None
        said = tracks.handle(text, self.history.last() if self.history else "")
        if said is None:
            return None
        if self.actions:
            self.actions.moved_on()
            self.actions.trace = []
        locating = said.startswith("It's at ")
        spoken = "It's in Hum tracks in your workspace, sir." if locating else clean_for_speech(said)
        card = {"title": "Your hummed track", "text": said.removeprefix("It's at ").removesuffix(", sir.")} if locating else None
        self.history.append((text, said))
        return Reply(said, spoken, Decision("instant", "your hummed tune"), "instant", details={"local": "hum_it"}, card=card)

    def use_new_pc(self, it):
        """Remembering this computer, and setting it up like another one (new_pc.py)."""
        self.new_pc = it
        if it:
            it.hands, it.wrote, it.picked = self.actions, self.deeds.did, self._picked
            it.settings = lambda: getattr(self, "settings", None)
            it.far = lambda: bool(self.away_speaker)
            it.game = lambda: (self.gaming.playing if self.gaming else None) or ""

    def _about_new_pc(self, text: str) -> Reply | None:
        """ "Remember this computer", "leave out Steam", "how's the setup going?". What sets it up takes a look first (see _new_pc_decision)."""
        if not self.new_pc or not self.actions or self.on_schedule or self._mid_answer() or self.noting() or (self.pipelines and (self.pipelines.match(text) or self.pipelines.teaching(text))):
            return None
        waiting = self.actions.pending if self.actions.awaiting() else None
        said = self.new_pc.handle(text)
        if not said:
            return None
        if self.actions.pending is waiting and not self.new_pc.asking():
            self.actions.moved_on()  # unless it has just asked something itself
        return replace(self._did(text, said, "setting up a computer", "new_pc"), card=self.new_pc.card)

    def _new_pc_decision(self, text: str) -> Decision | None:
        from .new_pc import ROUTE

        if not self.new_pc or not self.actions or self.on_schedule or self.dictation and self.dictation.on or self._mid_answer() or self.noting() or \
                self.pipelines and (self.pipelines.match(text) or self.pipelines.teaching(text)):
            return None
        ask = self.new_pc.understand(text)
        return Decision("new_pc", "setting up this computer", base=ROUTE) if ask and ask["do"] == "set_up" else None

    def _set_up_this(self, text: str, decision: Decision, remember: bool = True) -> Reply:
        from .new_pc import AT_IT

        self.actions.moved_on()
        said = AT_IT if self.away_speaker else self.new_pc.set_up(text)
        if remember:
            self._remember((text, said))
        return Reply(text=said, spoken=clean_for_speech(said), decision=decision, model="instant", card=self.new_pc.card, details={"local": "new_pc"})

    def _about_reels(self, text: str) -> Reply | None:
        """ "Make my highlight reel", then "make it shorter", "calmer music", "send it to Omar" (reels.py). A pipeline with this phrase comes first."""
        if not self.reels or self._mid_answer() or self.noting() or (self.pipelines and (self.pipelines.match(text) or self.pipelines.teaching(text))):
            return None
        waiting = self.actions.pending if self.actions and self.actions.awaiting() else None
        last = self.history.last() if self.history else ""
        said = self.reels.handle(text, waiting is None and bool(last) and (last == self.reels.said or "highlight reel" in last.lower()) and time.monotonic() - max(self.reels.said_at, self.reels.told_at) < 600)
        if not said:
            return None
        self.reels.said, self.reels.said_at = said, time.monotonic()
        if self.actions and self.actions.pending is waiting:
            self.actions.moved_on()  # unless it has just asked something itself
        self.history.append((text, said))
        return Reply(text=said, spoken=clean_for_speech(said), decision=Decision("instant", "your highlight reel"), model="instant", details={"local": "reel"})

    def _about_pictures(self, text: str) -> Reply | None:
        """ "The second one", "make it bigger", "pause the video", "close the pictures", while they are up."""
        if not self.pictures or self.quizzing() or (self.actions.awaiting() and not self.actions.pending.parked) or (self.pipelines and self.pipelines.match(text)):
            return None
        said = self.pictures.handle(text)
        if not said:
            return None
        self.actions.moved_on()
        self.actions.trace = []
        self.history.append((text, said))
        return Reply(text=said, spoken=clean_for_speech(said), decision=Decision("instant", "what is on my screen"), model="instant", details={"local": "pictures"})

    def _to_print(self, text: str):
        from .print_jobs import asked

        if self.print_jobs and "print" in text.lower() and self.actions_route in self.cfg.routes and not (self.quizzing() or self.noting() or
                self.dictation and self.dictation.on or self.pipelines and (self.pipelines.match(text) or self.pipelines.teaching(text))):
            return asked(text)

    def _on_files(self, text: str):
        """The action if `text` wants something done with files or folders, or the desktop's look, else None. A pipeline with this phrase comes first."""
        if not (self.file_jobs or self.looks) or self.actions_route not in self.cfg.routes or self.quizzing() or self._changing() or \
                (self.actions.awaiting() and not self.actions.pending.parked and self.actions.pending.about != "undo conflict") or (self.pipelines and (self.pipelines.match(text) or self.pipelines.teaching(text))):
            return None
        for part in (self.file_jobs, self.file_moves, self.looks):
            job = part.understand(text) if part else None
            if job:
                return job
        return None

    def _about_file_jobs(self, text: str) -> Reply | None:
        """ "Open it", straight after he made a file."""
        if not self.file_jobs or not self.history or self.history[-1] is not self._after_files or self.actions.awaiting():
            return None
        said = self.file_jobs.handle(text) or (self.file_moves.handle(text) if self.file_moves else None)
        if said and self.file_moves and self.file_moves._there():
            reply = self._did(text, said, "the folder I made", "file_move")
            self._after_files = self.history[-1]  # "call it Petra", then "open it"
            return reply
        return self._did(text, said, "the file I made", "file_job") if said else None

    def _music_off(self):
        """For a video: two sounds at once are no good to anyone."""
        try:
            self.actions.pc.media("pause")
        except Exception as e:
            print(f"(couldn't pause the music: {e.__class__.__name__}: {e})")

    def _again_and_again(self, text: str) -> bool:
        """Whether this asks for a repeating job in words that take a model."""
        from .briefing import asked_for as briefing_for

        return bool(self.repeats and self.actions_route in self.cfg.routes and self.repeats.wants_model(text) and not self._correction(text)) and briefing_for(text) is None  # "my daily brief"

    def _about_time_savers(self, text: str) -> Reply | None:
        """ "Cite this page" (cite.py), "how many words is this?" (word_count.py), "is everything working?" (recovery.py), "what do I need for school tomorrow?" (school_bag.py) and "how are my uni applications going?" (trackers.py). A pipeline with this phrase comes first."""
        if self.quizzing() or (self.pipelines and (self.pipelines.match(text) or self.pipelines.teaching(text))):
            return None
        if self.sources and (said := self.sources.handle(text)):
            return replace(self._did(text, said, "your saved quotes", "collect_sources"), card=self.sources.card)
        said = self.citer.handle(text) if self.citer else None
        if said:
            return self._saved_time(text, said, Decision("instant", "a reference for a page"), {"local": "cite"}, self.citer.card)
        if self.check_references and (said := self.check_references.handle(text)):
            return replace(self._did(text, said, "checking references", "check_references"), card=self.check_references.card)
        said = self.word_count.handle(text) if self.word_count else None
        if said:
            return self._saved_time(text, said, Decision("instant", "counted the words"), {"local": "word_count"})
        said = self.recovery.handle(text)
        if said:
            return self._saved_time(text, said, Decision("instant", "what is working"), {"local": "trouble"})
        said = self.bag.handle(text) if self.bag else None
        if said:
            return self._saved_time(text, said, Decision("instant", "your school bag"), {"local": "school_bag"}, self.bag.card)
        said = self.trackers.handle(text) if self.trackers else None
        return self._saved_time(text, said, Decision("instant", "what I'm tracking for you"), {"local": "trackers"}, self.trackers.card) if said else None

    def _about_needle(self, text: str) -> Reply | None:
        """ "Drop my needle": the user's own playlist (needle.py). A pipeline with this phrase comes first."""
        if not self.needle or self.quizzing() or (self.actions.awaiting() and not self.actions.pending.parked) or \
                (self.pipelines and (self.pipelines.match(text) or self.pipelines.teaching(text))):
            return None
        found = self.needle.handle(text)
        if not found:
            return None
        from .actions import Plan
        from .actions.runner import Action
        from .actions.sound import split_where

        what, said, where = found
        self.actions.trace, self.actions.heard = [], text
        if what == "play":
            name = said
            both = split_where(f"play it{where}", self.actions.sound.knows) if where and self.actions.sound else None
            said = self.actions.run(Plan(actions=[*([Action("sound_output", both[1])] if both else []), Action("play_music", f"{name} playlist")]))
            if any(t.get("tool") == "play_music" and t.get("result") == "data" for t in self.actions.trace):
                self.needle.played(name)
            elif name != self.needle.playlist:
                self.needle.again(where)
        return self._did(text, said, "your own playlist", "needle")

    def _saved_time(self, text: str, said: str, decision: Decision, details: dict, card: dict | None = None) -> Reply:
        if self.actions:
            self.actions.moved_on()
            self.actions.trace = []
        self.history.append((text, said))
        return Reply(text=said, spoken=said, decision=decision, model="instant", card=card, details=details)

    def _about_needs(self, text: str) -> Reply | None:
        """ "What needs me?" (needs.py). A pipeline with this phrase comes first."""
        from .needs import asked_for

        if not asked_for(text) or self.quizzing() or (self.pipelines and (self.pipelines.match(text) or self.pipelines.teaching(text))):
            return None
        if self.actions:
            self.actions.moved_on()
            self.actions.trace = []
        said = self.needs.answer(self.cfg.raw.get("user_name", "sir"))
        if self.stage and self.needs.items() and not self.away_speaker:
            self.stage.show("needs", by="jarvis", seconds=300)
        self.history.append((text, said))
        return Reply(text=said, spoken=said, decision=Decision("instant", "what needs you"), model="instant", details={"local": "needs"})

    def _about_week(self, text: str) -> Reply | None:
        """ "Show my week", "stop showing my week on Fridays". A pipeline with this phrase comes first. With a film to show (week.film), main does."""
        if not self.week or self.quizzing() or (self.pipelines and (self.pipelines.match(text) or self.pipelines.teaching(text))):
            return None
        if self.actions and self.actions.awaiting() and not self.actions.pending.parked and self.confirms(text):
            return None  # a yes to something else
        said = self.week.handle(text)
        if not said:
            return None
        if self.actions:
            self.actions.moved_on()
            self.actions.trace = []
        self.history.append((text, said))
        return Reply(text=said, spoken=said, decision=Decision("instant", "your week"), model="instant",
                     card=self.week.film and self.week.film["card"], details={"local": "week"})

    def use_diary(self, diary):
        """The few lines he writes about each day."""
        self.diary = diary
        if self.memory:
            self.memory.kept_too = " and your diary" if diary else ""

    def _pass_on_diary(self):
        """What was deleted there is noted for the other computer at once: closing him straight after mustn't bring it back."""
        if self.diary.dropped:
            self.diary.dropped = False
            if self.shared:
                self.shared.forgot("diary")

    def _about_diary(self, text: str) -> Reply | None:
        """ "What was I up to this time last year?", "dear diary, ..." (diary.py). A pipeline with this phrase comes first."""
        if not self.diary or self.quizzing() or (self.pipelines and (self.pipelines.match(text) or self.pipelines.teaching(text))):
            return None
        if self.diary._question and (self._from_elsewhere() or self.perhaps_not_me or self.actions and self.actions._locked()):
            self.diary.moved_on(self.diary._question)
            return self._did(text, "Ask me again at the unlocked computer. I've deleted nothing.", "diary", "diary")
        said = self.diary.handle(text)
        self._pass_on_diary()
        if not said:
            return None
        if self.actions:
            self.actions.moved_on()
            self.actions.trace = []
        if self.files:
            self.files.moved_on()
        self.history.append((text, said))
        return Reply(text=said, spoken=said, decision=Decision("instant", "your diary"), model="instant", card=self.diary.card, details={"local": "diary"})

    def _about_my_day(self, text: str) -> Reply | None:
        """ "Where did my day go?", "how long was I on YouTube today?" (my_day.py). A pipeline with this phrase comes first."""
        if not self.my_day or self.quizzing() or (self.pipelines and (self.pipelines.match(text) or self.pipelines.teaching(text))):
            return None
        said = self.my_day.handle(text)
        if not said:
            return None
        if self.actions:
            self.actions.moved_on()
            self.actions.trace = []
        self.history.append((text, said))
        return Reply(text=said, spoken=said, decision=Decision("instant", "where your time went"), model="instant", card=self.my_day.card, details={"local": "my_day"})

    def _about_paper(self, text: str) -> Reply | None:
        """ "Print my paper", "follow padel in my paper" (paper.py). A pipeline with this phrase comes first."""
        if not self.paper or self.quizzing() or (self.pipelines and (self.pipelines.match(text) or self.pipelines.teaching(text))):
            return None
        before = self.actions.pending if self.actions else None
        said = self.paper.handle(text)
        if not said:
            return None
        if self.actions and self.actions.pending is before:
            self.actions.moved_on()
            self.actions.trace = []
        self.history.append((text, said))
        return Reply(text=said, spoken=clean_for_speech(said), decision=Decision("instant", "your newspaper"), model="instant",
                     details={"local": "paper", **({"missing": self.paper.problems} if self.paper.problems else {})})

    def may_put_right(self) -> bool:
        """Whether "that's not what I said" is about a request, and not an answer in a quiz, a debate or a lesson, or words to be written down."""
        return not (self.dictation and self.dictation.on or self.noting() or self.quizzing() or self.partner and self.partner.listening())

    def _about_what_heard(self, text: str) -> Reply | None:
        """ "What did you hear?" and "that's not what I said" (what_heard.py)."""
        if not self.what_heard or not self.may_put_right():
            return None
        if self.actions:
            self.actions.trace = []
        said = self.what_heard.handle(text)
        if not said:
            return None
        if card := self.what_heard.card:
            # A readback can include a file name, recipient or other private detail of the last action.
            card.update(text=unkept(card["text"]), private=True, kind="sources")
            said = unkept(said)
        reply = self._did(text, said, "what I heard", "what_heard")
        reply.card = self.what_heard.card
        return reply

    def _mistakes(self, text, said, card=None):
        # Even "say that again" on the phone mustn't read the list out there.
        self.history.append((text, "That review stays on this computer."))
        return Reply(unkept(said), unkept(said), Decision("instant", "what went wrong"), "instant", card=card, details={"local": "went_wrong"})

    def _about_deeds(self, text: str) -> Reply | None:
        """ "Undo that", "what did you do today?" A pipeline with this phrase comes first."""
        if self.pipelines and (self.pipelines.match(text) or self.pipelines.teaching(text)):
            return None
        if self.actions:
            self.actions.trace = []
        said = self.deeds.handle(text)
        if not said:
            return None
        if self.actions and not (self.actions.awaiting() and self.actions.pending.question in said):
            self.actions.moved_on()
        spoken = clean_for_speech(said)
        self.history.append((text, spoken))
        return Reply(text=said, spoken=spoken, decision=Decision("instant", "what I have done"), model="instant", card=self.deeds.card,
                     details={"local": "deeds", "steps": list(getattr(self.actions, "trace", []))})

    @property
    def look_back_enabled(self):
        return (self.cfg.raw.get("look_back") or {}).get("enabled", True)

    def _ways_here(self) -> bool:
        """A vague follow-up belongs to the user at this computer, in private."""
        return not (self._from_elsewhere() or self.perhaps_not_me or self.always_allow.standing_in
                    or self.screen_share and self.screen_share.on or getattr(self.stage, "party", False)
                    or getattr(getattr(self.stage, "bus", None), "showcase", None)
                    or self.actions and self.actions._locked())

    def _private_repeat(self) -> bool:
        if self._ways_here() and (not self.actions or self.at_unlocked_computer()):
            return True
        # A local spoken chat can be repeated with its words still hidden on the lock display.
        a = self.actions
        lock = getattr(self.stage, "lock", None)
        return bool(a and self.said_aloud and a.last_moment.source == "voice" and lock and lock.up
                    and self._lock_chat and self._lock_chat == (self.history.at, lock.since) and lock.is_private()
                    and not (self._from_elsewhere() or self.perhaps_not_me or self.always_allow.standing_in
                             or getattr(a.pc, "locked", lambda: False)() or self.remote and self.remote.at_it()
                             or self.guard and self.guard.guarding or self.screen_share and self.screen_share.on
                             or getattr(self.stage, "party", False) or getattr(getattr(self.stage, "bus", None), "showcase", None)))

    def _another_way(self, text: str) -> bool:
        """Whether this is "try it another way", about something he has just done or failed at here (another_way.py)."""
        from .another_way import wants

        return bool(self.ways and self.actions and wants(text) and not (self.dictation and self.dictation.on or self.noting() or self.quizzing())
                    and not (self.actions.awaiting() and not self.actions.pending.parked))

    def _about_another_way(self, text: str) -> Reply | None:
        """Why he won't try it another way. If he will, that takes a plan (_act)."""
        if not self._another_way(text) or not self.ways.ours(text):
            return None
        said = self.ways.refusal() if self._ways_here() else "I can only try again at this computer in private."
        if not said:
            return None
        self.actions.trace = []
        return self._did(text, said, "another way", "another_way")

    def retry_quick(self, text: str, reply: Reply):
        """A known app can fail to open even when the first attempt needed no planner."""
        if not self.ways.by_himself or self.actions.awaiting() or self.actions_route not in self.cfg.routes or not self._ways_here():
            return
        self.ways.note(text, reply.details["steps"])
        if not self.ways.by_himself_now():
            return
        decision = Decision(self.actions_route, "another way")
        reply.text = self._by_another_road(reply.text, decision, self.cfg.routes[self.actions_route], [])
        reply.spoken = clean_for_speech(reply.text)
        reply.details["steps"] = list(self.actions.trace)
        if self.history and self.history[-1][0] == text:
            self.history.pop()
            self.history.append((text, reply.spoken))

    def _retry_prompt(self, way) -> str:
        # No conversation, mailbox, notes, unfinished steps or saved routines.
        from .actions import planner_prompt

        request = way.request
        if self.ways.gone:
            from .another_way import HARMLESS

            request = " and ".join(t.what for t in self.ways.tried if t.why and t.tool in HARMLESS)
        prompt = planner_prompt(request, user=self.actions.user, name=known_as.name(),
                                messages=bool(self.actions.messages), screen="use_screen" in way.allowed)
        return f"{prompt}\n\n{way.prompt}"

    def _by_another_road(self, said: str, decision: Decision, route, log: list) -> str:
        """What he was asked for has just failed: one more go by himself, for what does no harm twice. said: how it failed."""
        from .actions.runner import parse_plan

        way, began = self.ways.again(himself=True), len(self.actions.trace)
        try:
            got, _ = self._ask_for_plan(self._retry_prompt(way), decision, route, way.request)
        except WentOn:
            raise
        except Exception:  # how it failed is still to be told
            self.ways.tried_again([])
            return f"{said} I'm not sure of another way."
        if not self._ways_here() or self.ways.refusal() or self.ways.request != way.request:
            self.ways.forget(self.actions.trace)
            return said
        plan = way.one(parse_plan(got.text), self.ways.tried, self.actions.pc)
        log.append({"another_way": [a.tool for a in plan.actions]})
        if not plan.actions:
            self.ways.tried_again([])
            return said
        then = self.actions.run(plan)
        self.ways.tried_again(self.actions.trace[began:])
        return f"{said} {then}"

    def _about_leaving(self, text: str) -> Reply | None:
        """ "When should I leave for padel?", "I live at ..." (leaving.py). """
        if not self.leaving or self.quizzing():
            return None
        asking = self.actions and self.actions.awaiting() and not getattr(self.actions.pending, "parked", False)
        said = self.leaving.handle(text) if not asking else None
        if not said:
            return None
        if self.actions:
            self.actions.moved_on()
        self.history.append((self.leaving.heard or text, said))  # the models aren't told an address
        return Reply(text=said, spoken=clean_for_speech(said), decision=Decision("instant", "when to leave"), model="instant", details={"local": "leave"})

    def _about_contacts(self, text: str) -> Reply | None:
        from .mac_contacts import Choice, asked

        a, request = self.actions, asked(text)
        choosing = isinstance(getattr(getattr(a, "pending", None), "answer", None), Choice)
        if not (request or choosing) or self.quizzing() or self.noting() or (self.pipelines and (self.pipelines.match(text) or self.pipelines.teaching(text))):
            return None
        if request:
            if request[1] == "birthday" and (self._about_people(text) or self.mac_contacts.birthday_noted(request[0])):
                return None  # Existing people and remembered birthdays come first.
            if a:
                a.moved_on()
                a.trace = []
            _, said = self.mac_contacts.lookup(*request)
        elif a.awaiting() and a.pending.answer(text):
            said = self._answer_pending(text)
            if not said:
                return None
        else:
            return None
        return self._contact_reply(text, said, Decision("instant", "Mac Contacts"))

    def _contact_reply(self, text, said, decision):
        from .mac_contacts import aloud

        # Conversation.last() normally keeps even unkept text for "say that
        # again". A contact mustn't be replayable after the room changes.
        self.history.append((text, hidden(said, UNSEEN)))
        return Reply(said, aloud(said), decision, "instant", details={"local": "mac_contacts"})

    def _about_spending(self, text: str) -> Reply | None:
        """Only a direct request can name or share a mailbox, change a receipt or export it."""
        if self.quizzing() or self.noting() or (self.pipelines and (self.pipelines.match(text) or self.pipelines.teaching(text))):
            return None
        here = not (self.on_schedule or self.away_speaker or self.always_allow.standing_in or self.actions and self.actions.last_moment.source == "computer")
        said = self.spending.handle(text, here=here)
        if not said:
            return None
        if self.actions:
            self.actions.moved_on()
            self.actions.trace = []
        self.history.append(("(chose a mailbox)" if "@" in text else text, said))
        return Reply(text=said, spoken=self.spending.aloud or said, decision=Decision("instant", "your receipts"), model="instant",
                     card=self.spending.card, details={"local": "spending"})

    def _about_orders(self, text: str) -> Reply | None:
        """ "Where's my Nike order?", "what subscriptions do I have?" A pipeline with this phrase comes first."""
        if not self.orders or self.quizzing() or (self.pipelines and (self.pipelines.match(text) or self.pipelines.teaching(text))):
            return None
        said = self.orders.handle(text)
        if not said:
            return None
        if self.actions:
            self.actions.moved_on()
            self.actions.trace = []
        spoken = clean_for_speech(said)
        self.history.append((text, spoken))
        return Reply(text=said, spoken=spoken, decision=Decision("instant", "your parcels and subscriptions"), model="instant", card=self.orders.card, details={"local": "orders"})

    def _about_run_out(self, text: str) -> Reply | None:
        """ "My passport runs out on 14 March 2031", "what runs out this year?" (run_out.py). A pipeline with this phrase comes first."""
        if not self.run_out or self._mid_answer() or self.noting() or (self.pipelines and (self.pipelines.match(text) or self.pipelines.teaching(text))):
            return None
        said = self.run_out.handle(text)
        if not said:
            return None
        if self.actions:
            self.actions.moved_on()
            self.actions.trace = []
        spoken = clean_for_speech(said)
        self.history.append((without_numbers(text), spoken))  # never a passport's number
        return Reply(text=said, spoken=spoken, decision=Decision("instant", "what runs out and when"), model="instant", card=self.run_out.card, details={"local": "run_out"})

    def _about_memory(self, text: str) -> Reply | None:
        """ "What do you know about me?", "forget that I ..." """
        if not self.memory:
            return None
        # "Forget that" may be about the question he is waiting on.
        asking = bool(self.actions and self.actions.awaiting() and not getattr(self.actions.pending, "parked", False))
        said = self.memory.handle(text, asking)
        if not said:
            return None
        if self.actions:
            self.actions.moved_on()
        # The conversation mustn't hold on to what was just forgotten.
        self.history.append(("(asked about what you remember of them)", said.split(":")[0] + "." if self.memory.forgot else said))
        return Reply(text=said, spoken=clean_for_speech(said), decision=Decision("instant", "what I know about you"), model="instant",
                     card=self.memory.card, details={"local": "memory"})

    def retry(self, text: str) -> str | None:
        """The failed request to send again if `text` is "try again" after a failure, else None."""
        from .personality import normalize

        if self.failed and RETRY.fullmatch(normalize(text)) and not (self.voice_sender and self.voice_sender.waiting()):
            again, self.failed = self.failed, None
            self._resume_change, self._failed_change = self._failed_change, None
            return again
        return None

    def plainly(self, text: str) -> str:
        """The request without what is only said before it: "Yo, ...", "All right, thank you Jarvis, ..." (see lead_in.py)."""
        if self.dictation and self.dictation.on or self.noting() or self.quizzing() or self._just_asked() or self.on_schedule or original(text):
            return text  # his own words, or an answer: how it starts may matter
        if self.cast.on and re.search(r"\bjarvis\b", text, re.I):
            return text  # "Jarvis, come back": the name says who is meant
        return lead_in.without(text, asked=self._waits_for_answer())

    def _waits_for_answer(self) -> bool:
        """Whether the last thing said was a question to the user, so that "yeah" may be the answer."""
        return bool(self.history and _ASKED.search(self.history.last()[-200:]) or self._still_asking() or self.always_allow.waiting() or (self.actions and self.actions.awaiting())
                    or (self.other and self.other.asking()) or (self.plugins and self.plugins.asking_leave()))

    def _only_agreed(self, text: str) -> Reply | None:
        """ "Alright." when nothing was asked: a word back, rather than a model going over it all once more."""
        if not self.instant_on or not self.history or self._waits_for_answer() or self.quizzing() or not lead_in.only_agrees(text):
            return None
        said = pick(ENDINGS, user=self.cfg.raw.get("user_name", "sir"))
        return Reply(text=said, spoken=said, decision=Decision("instant", "nothing was asked"), model="instant", details={"local": "agreed"})

    def instant(self, text: str) -> Reply | None:
        from .pdf_page_jobs import WITHHELD, safe_request

        if self.guest.on:
            # Only main._guest_turn can bind input to a visit. Never reroute a late owner turn.
            return Reply("", "", Decision("instant", "guest mode"), "instant", details={"local": "guest"})
        if not self.away_speaker and not self.on_schedule and self.guest.starts(text):
            said = self.guest.start()
            return Reply(said, said, Decision("instant", "guest mode"), "instant", details={"local": "guest"})
        if safe_request(self, text) == WITHHELD:
            said = "Type a PDF password only in the private box on your computer. Ask without the password, then say yes to open the box."
            return Reply(said, said, Decision("instant", "private PDF password"), "instant", details={"local": "file_job"})
        if not self.on_schedule and self.record.takes(text) and not self.always_allow.standing_in:
            if reply := self.record.reply(text):
                return reply
        if not self.live_show.on and self.recheck.wants(text):
            return self.recheck.instant(text)
        if not self.live_show.on and self.reusable_texts and self.reusable_texts.waiting():
            with self.deeds.request(new=True):
                return self._about_texts(text)
        if (said := self.live_show.prompter.handle(text)) is not None:
            return Reply(said, said, Decision("instant", "Teleprompter"), "instant", details={"local": "teleprompter"})
        if (said := self.live_show.handle(text)) is not None:
            return Reply(said, said, Decision("instant", "Live presentation"), "instant", details={"local": "live_show"})
        if self.show_first and (said := self.show_first.handle(text)):
            return self._preview(text, said)
        self.voice_recording.begin(text)
        mod = self.mods.agreed if self.mods else None
        deletion = self.diary and self.diary._question
        if reply := self._about_screen_share(text):  # before all else: a "yes" may be to hearing what he kept back
            if deletion:
                self.diary.moved_on(deletion)
            if self.screen_share.on and self.voice_recording.state in ("asked", "reading"):
                self.voice_recording.stop()  # the lines to read are behind the curtain now
            return reply
        if self.move_to_other:
            self.move_to_other.begin(text)
        if self.tab_cleaner:
            self.tab_cleaner.begin(text)
        if self.clean_slate:
            self.clean_slate.begin(text)
        if self.privacy:
            self.privacy.begin(text)
        if self.maker_of_characters:
            self.maker_of_characters.heard(text)  # his question about it is over once they talk of something else
        with self.deeds.request(new=True), sentence(text):  # whatever this changes is one thing to take back
            self._before_them = self.actions.pending if self.actions and self.actions.awaiting() and not self.actions.pending.parked else None
            self.spending.begin(text)
            self.match.begin(text)
            self.always_allow.begin(text)
            episode, palace = (it.question() if it else None for it in (self.podcasts, self.palaces))
            waiting = self.actions.pending if self.actions and self.actions.awaiting() else None
            offers = [(it, it._offered) for it in (self.research, self.legion, self.deals, self.scam_check) if it and it._offered]  # "most of your plan is used. Shall I start anyway?"
            reply = self._about_always_allow(text) or self.always_allow.settle(text, self._instant(text))
            if not reply and self.legion and self.legion.waiting:
                reply = self._for_the_legion(text)
            if reply and reply.details.get("local") not in ("legion", "house_party", "guard", "phone_remote", "follow", "display", "repeat"):
                if self.legion:
                    self.legion._ready_until = 0.0  # they talk of something else now
                if self.deals and reply.details.get("local") != "deals":
                    self.deals._told = None
            if mod and not (reply and reply.details.get("local") in ("mods", "repeat")):
                self.mods.moved_on(mod)
            for it, was in offers:
                if it._offered is was:  # somebody else answered, or a model will: a later "yes" is for them
                    it._offered = None
            # Bill confirmations use the private bills reply. New bill requests already move on in _about_bills.
            if waiting and reply and reply.details.get("local") not in ("confirmation", "bills", "repeat", "look_back", "follow", "display", "phone_remote", "house_party", "guard") and waiting.question not in reply.text:
                self._talk_went_on(waiting)
            if waiting and waiting.parked and reply and reply.details.get("local") in ("file", "double_files", "same_letter", "make_file", "compare_folders", "photo_collage", "file_job"):
                waiting.read_again = True  # "send it" could now mean the file
            if self.actions and not (reply and reply.details.get("local") == "repeat"):
                self.actions.late = None  # what they say after this isn't about it any more
            if deletion:
                self.diary.moved_on(deletion)
            if episode and reply:
                self.podcasts.moved_on(episode)
            if palace and reply:
                self.palaces.moved_on(palace)
        self.recheck.note(text, reply)  # after deeds has finished recording this request
        return reply

    def _after_job(self, said: str):
        """A question about the cost belongs to this job. Leave it for the user's answer."""
        pending = self.actions.pending
        if not (pending and pending.about == usage.ABOUT and pending.question in said):
            self.actions.moved_on()
        self.actions.trace = []

    def _preview(self, text, said):
        self.history.append((hidden(text), said))
        return Reply(said, said, Decision("instant", "showing the steps first"), "instant", details={"local": "show_first"})

    def _talk_went_on(self, waiting):
        """He has answered something else, whatever it was, so a later "yes" isn't for the question that waited before it.
        Not when he only went to another screen (follow.py), or party mode or a house party came on: the question goes along."""
        if self.actions.pending is waiting and not waiting.parked:
            self.actions.moved_on()

    def _about_always_allow(self, text: str) -> Reply | None:
        """ "Always allow", "I accept", "always allow off". Before anything else, as it has to work in the middle of a quiz too."""
        if self.dictation and self.dictation.on:
            return None
        said = self.always_allow.handle(text)
        if said is None:
            return None
        if self.actions:
            self.actions.moved_on()
            self.actions.trace = []
        if self.always_allow.card and self.stage:
            self.stage.put_up(**self.always_allow.card)
        self.history.append((text, said))
        return Reply(text=said, spoken=said, decision=Decision("instant", "whether I ask first"), model="instant", details={"local": "always_allow"})

    def _agree(self, expected) -> str:
        """Yes to what the actions wait for, for the user (always_allow.py)."""
        self.actions.trace = []
        said = self.actions.agree(expected)
        if self.pipelines:
            self.pipelines.settle(self.actions.trace, "yes", self.actions.pending.question if self.actions.awaiting() else None)
        return said

    def _show_news(self, text: str, *, short=False) -> Reply | None:
        if said := self.show_off.missed(text, short=short):
            return Reply(said, said, Decision("instant", "news kept during the show"), "instant", details={"local": "show"})

    def _instant(self, text: str) -> Reply | None:
        """A reply that needs no ChatGPT call: a yes/no to Jarvis's last question, an obvious
        PC command, a new note, a built-in answer or a remembered one."""
        from .personality import normalize
        from . import proof

        if not (self.dictation and self.dictation.on):
            if said := proof.button(self, text):
                return self._did(text, said, "the job on your display", "deeds")
            name = show.guest(text)
            if name is not None:
                said = show.refusal(self) or (f"Hello, {name}." if name else "Hello there.")
                return Reply(said, said, Decision("instant", "a show for a friend"), "instant", details={"local": "show"})
            if reply := self._show_news(text):
                return reply
        said = self.wake_up.answer() if getattr(self, "wake_up", None) else ""  # "stop the alarm", in the middle of it
        if said:
            self.history.append((text, said))
            return Reply(text=said, spoken=said, decision=Decision("instant", "woke you up"), model="instant", details={"local": "wake_up"})
        sketched = self._about_sketch(text)  # before anything the words alone would mean, a "yes" to an older question too
        if sketched is not None:
            return sketched or self._to_photo(text)
        if self.copy_picture and (said := self.copy_picture.handle(text)):
            return self._did(text, said, "copying print from a picture", "copy_picture")
        if self.join_tables and (said := self.join_tables.handle(text)):
            return self._did(text, said, "joining spreadsheets", "join_tables")
        if self.clean_table and (said := self.clean_table.handle(text)):
            return self._did(text, said, "cleaning a table", "clean_table")
        if self.picture_tables and (said := self.picture_tables.handle(text)):
            return self._did(text, said, "a table from a picture", "table_from_picture")
        if self.photos and self.photos.new and not (self.photos.live and (self.settles(text) or self._past_the_camera(text))):
            return self._to_photo(text)  # the same, unless it only came as the camera was open
        if reply := self._about_what_heard(text):  # before a question that came of the wrong words can be answered
            return reply
        if self.teacher_comments:
            said = self.teacher_comments.handle(text)
            if said is not None:
                self.actions.trace, self.actions.heard = [], text
                return self._did(text, said, "reviewing Word comments", "teacher_comments") if said else None
        if self.lab_results and (said := self.lab_results.handle(text)):
            return self._results_reply(said)
        if not (self.dictation and self.dictation.on) and (reply := self._about_contacts(text)):
            return reply
        said = self._asks_what(text)
        if said:
            return self._did(text, said, "asked which one you meant", "confirmation")
        if not self._mid_something() and (said := self.black_out.handle(text)):
            from .black_out_words import PRIVATE

            return self._did(PRIVATE, said, "a private copy", "black_out")
        if self.new_pc and self.new_pc.asking() and (reply := self._about_new_pc(text)):  # "yes, just the apps" isn't a yes to all of it
            return reply
        if self.voice_sender:
            said = self.voice_sender.handle(text)
            if said:
                return self._did(text, said, "your WhatsApp recording", "send_voice")
        if (self.offline_later and not (self.on_schedule or self.away_speaker or self.perhaps_not_me or self.noting() or self.quizzing()
                                        or self.dictation and self.dictation.on or self.pipelines and (self.pipelines.match(text) or self.pipelines.teaching(text)))):
            if said := self.offline_later.handle(text):
                self.history.append((text, said))
                return Reply(said, clean_for_speech(said), Decision("instant", "while offline"), "instant", details={"local": "offline_later"})
        if self.settles(text) or self.move_to_other and self.move_to_other.answers(text):  # before anything that a "yes" or "no" could be a request to
            review = self.went_wrong and self.went_wrong.answering(self.actions.pending)
            said = self._answer_pending(self.cast.clean(text))
            if said and review:
                return self._mistakes(text, said)
            if said:
                return self._did(text, said, "answered your question", "confirmation")
        if self.actions and getattr(self.phone, "buttons", None) and not (self.dictation and self.dictation.on):
            if said := self.phone.buttons.handle(self, text):
                return self._did(text, said, "your phone buttons", "phone_buttons")
        if self.reusable_texts and (reply := self._about_texts(text)):
            return reply
        if reply := self._about_following(text) or self._about_house_party(text) or self._about_guard(text) or self._about_remote(text) or self._about_clean_slate(text):
            return reply
        if self.friend_talk and not (self.dictation and self.dictation.on) and self.friend_talk.answers(text):  # words for a friend, which could sound like anything
            return self._did(text, self._answer_pending(text), "for a friend's Jarvis", "friends")
        if self._mock_decision(text):
            return None
        if reply := self._about_paper_scan(text) or self._about_handwriting(text):
            return reply
        if self._photo_decision(text, surely=True):
            return self._to_photo(text)
        if self._can_review_cards():
            if self._card_decision(text):
                return None
            if said := self.flashcards.handle(text):
                return self._card_reply(text, said, Decision("instant", "reviewing flashcards"), "instant")
        reply = self._about_own_sound(text) or self._about_sound_devices(text)
        if reply:  # before a quiz or a debate, which would take it for an answer
            return reply
        reply = self._about_table(text)
        if reply:
            return reply
        reply = self._about_legion(text)
        if reply:
            return reply
        if self.for_council(text):  # before anyone in it is taken to be called over
            return self._about_council(text)
        if reply := self._about_glasses(text):
            return reply
        if self.for_character(text):  # "make Nova green", before Nova is called over, and his own colour
            return self._about_character(text)
        if not (self.dictation and self.dictation.on) and self.cast.wants(text):  # also in the middle of a debate or a quiz
            return self._change_places(text)
        if self.went_wrong and (why := self.went_wrong.explain(text)):
            return Reply(unkept(why), unkept(why), Decision("instant", "last failure"), "instant", details={"local": "last_failure"})
        if self.went_wrong and (review := self.went_wrong.handle(text)):
            return self._mistakes(text, *review)
        if self.reports and self.reports.asking() and not (self.dictation and self.dictation.on):
            reply = self._about_himself(text)  # what went wrong, or the idea: it may sound like a request
            if reply:
                return reply
        reply = self._about_teaching(text)
        if reply:
            return reply
        if self._for_coach(text):
            reply = self._coached(text)
            if reply or self.coach.wants(text):
                return reply  # how it went needs a model (see _review_decision)
        if self._for_mind_map(text):
            reply = self._mind_mapped(text)
            if reply or self.mind_maps.wants(text):
                return reply  # filling one in, or a larger change, needs a model (see _mind_map_decision)
        if reply := self._about_practising_there(text):
            return reply
        if self._debate_turn(text):
            reply = self._debating(text)
            if reply:
                return reply
            if self._debate_first(text):
                return None  # his next point needs a model (see _debate_decision)
        reply = None if self.dictation and self.dictation.on else self._about_a_recorded_voice(text) or self._about_recording(text)
        if reply:
            return reply
        reply = self._about_walk(text) or self._about_chess(text) or self._about_showing(text)
        if reply:
            return reply
        if q := self._for_match(text):
            return None if self.match.lookup(q) else self._match_reply(text, q)  # a lookup goes on the answer thread
        if self.app_shortcuts and (q := self.app_shortcuts.request(text)):
            return self.app_shortcuts.answer(text, q)
        if not (self.dictation and self.dictation.on) and self._sheet_decision(text):
            return None  # a question for the open table, before receipts and the whiteboard
        if not (self.dictation and self.dictation.on) and (reply := self._about_spending(text)):
            return reply
        if reply := self._about_bills(text):
            return reply
        if reply := self.what_colour.handle(text):
            return reply
        if self._pointing(text):
            if self.actions:
                self.actions.moved_on()
                self.actions.trace, self.actions.heard = [], text
            return None  # it takes a look at the screen (see _show_how and _circled)
        if changed_mind(text) and self.actions and not (self.dictation and self.dictation.on) and not self.actions.awaiting() and not self.quizzing() and not self.noting() and \
                not self.actions.recent_draft() and not (self.files and self.files.waiting()):
            self.actions.moved_on()
            self.actions.trace, self.actions.heard = [], text
            self.actions.changing = None
            revised = corrected_measure(text)
            if not revised:
                return None  # leave other changes of mind intact for the planner
            text = revised
        if not (self.dictation and self.dictation.on):
            chats = getattr(getattr(self.actions, "messages", None), "chats", None)
            if chats and not self.quizzing() and chats.voice_request(text):  # "read me the whole thing" can mean a voice message
                self.actions.moved_on()
                self.actions.trace, self.actions.heard = [], text
                return None
            if (self.recording_notes or self.video_captions) and not self._mid_answer() and not self.noting():
                here = not (self._from_elsewhere() or self.perhaps_not_me or self.always_allow.standing_in)
                if self.video_captions and (said := self.video_captions.handle(text, here, self.stage)):
                    self.history.append((text, said))
                    return Reply(text=said, spoken=clean_for_speech(said), decision=Decision("instant", "video captions"), model="instant",
                                 card=self.video_captions.card, details={"local": "video_captions"})
                if self.recording_notes and (said := self.recording_notes.handle(text, here)):
                    self.history.append((text, said))
                    return Reply(text=said, spoken=clean_for_speech(said), decision=Decision("instant", "recording notes"), model="instant",
                                 card=self.recording_notes.card, details={"local": "recording_notes"})
            if reply := self._about_hum(text):
                return reply
            reply = self._about_held_place(text) or self._about_shown(text)
            if reply:
                return reply
            if self._shown_job(text):
                self.actions.moved_on()
                self.actions.trace, self.actions.heard = [], text
                return None  # it takes a while, so he says something first (see _act)
            if self.dreams and self.stage and self.dreams.understand(text) and self._to_show(text):
                self.actions.moved_on()
                self.actions.trace, self.actions.heard = [], text
                return None  # building a world takes a while too, and what is said of it would fit others below
            if not self.quizzing() and not self.noting() and (said := self.compare_folders.handle(text)):
                return self._did(text, said, "comparing two folders", "compare_folders")
            if self.timeline and self.file_jobs and not self.quizzing() and not self.noting() and (said := self.timeline.handle(self, text)):
                return self._did(text, said, "a timeline from a document", "timeline")
            if not self.quizzing() and not self.noting() and (said := self.compare_documents.handle(text)):
                return self._did(text, said, "comparing two saved files", "compare_documents")
            if not self.quizzing() and not self.noting() and (said := self.same_letter.handle(text)):
                return self._did(text, said, "making copies of a letter", "same_letter")
            if not self.quizzing() and not self.noting() and (said := self.screenshots.handle(text)):
                return replace(self._did(text, said, "your screenshots", "screenshots"), card=self.screenshots.card)
            if not self.quizzing() and not self.noting() and (said := self.double_photos.handle(text)):
                return self._did("(local photo review)", said, "reviewing your photos", "double_photos")
            if not self.quizzing() and not self.noting() and (said := self.double_files.handle(text)):
                return self._did("(local file review)", said, "reviewing exact copies", "double_files")
            if not self.quizzing() and not self.noting() and (said := self.photo_finder.handle(text)):
                return self._did("(local photo search)", said, "your photos", "photo_finder")
            if said := self.self_backup.handle(text):
                return self._did(text, said, "my locked backup", "self_backup")
            if reply := self._about_new_pc(text):
                return reply
            if self.essay and (said := self.essay.handle(text)):
                self.actions.trace, self.actions.heard = [], text
                return replace(self._did(text, said, "setting out a Word document", "essay"), card=self.essay.card)
            if self.word_edit:
                said = self.word_edit.handle(text)
                if said or self.word_edit.waiting:
                    self.actions.trace, self.actions.heard = [], text
                    return self._did(text, said, "editing in Word", "word_edit") if said else None
            if self.tab_cleaner and (said := self.tab_cleaner.handle(text)):
                return self._did(text, said, "your browser tabs", "tab_cleaner")
            if reply := self._about_game_server(text) or self._about_mods(text) or self._about_game_tuning(text):
                return reply
            if self.privacy and (said := self.privacy.handle(text)):
                return self._did(text, said, "who may use your camera and microphone", "privacy_sweep")
            if (self.chase_emails and not self.quizzing() and not self.noting()
                    and not (self.pipelines and (self.pipelines.match(text) or self.pipelines.teaching(text)))):
                waiting = self.actions.pending
                if said := self.chase_emails.handle(text):
                    if self.actions.pending is waiting:
                        self.actions.moved_on()
                    self.actions.trace = []
                    return self._did(text, said, "waiting for email replies", "chase_emails")
            from . import unsubscribe

            if said := unsubscribe.handle(self, text):
                return self._did(text, said, "newsletters you never read", "unsubscribe")
            if reply := self._about_busy(text) or self._about_hands_free(text):
                return reply
            if self.wifi and (said := self.wifi.handle(text)):
                return self._did(text, said, "the devices on your Wi-Fi", "wifi_devices")
            if reply := self._about_room_ears(text):
                return reply
            if self.changed and (said := self.changed.handle(text)):
                return self._did(text, said, "what changed on your PC", "what_changed")
            if self.apple_apps and (apple := self.apple_apps.handle(text)):
                kind, said = apple
                return self._did(text, said, "your Mac's apps", kind)
            if reply := self._about_apps(text):
                return reply
            if self.sign_it and (said := self.sign_it.handle(text)):
                # Refusing a save from elsewhere still leaves the original preview waiting.
                kind = "confirmation" if said == self.sign_it.ANSWER_IN_BOX else "sign_it"
                return self._did(text, said, "your signature on a PDF", kind)
            if self.actions and self.phone and (said := self.phone.files.handle(self, text)):
                return self._did(text, said, "a file for your phone", "phone_files")
            if self.pdf_jobs and self.pdf_jobs.request(text):
                self.actions.moved_on()
                self.actions.trace = []
                return None  # PDF work goes on the answer thread
            reply = self._about_group_projects(text)
            if reply:
                return reply
            if self._bill_reminder(text) or self._group_job(text):
                self.actions.moved_on()
                self.actions.trace, self.actions.heard = [], text
                return None  # finding someone to write to, or ideas for the jobs, takes a while, so he says something first (see _act)
            group = getattr(self.actions, "group_questions", None)
            if group and not self.quizzing() and not self.noting() and not (self.pipelines and (self.pipelines.match(text) or self.pipelines.teaching(text))):
                if said := group.handle(text):
                    self.actions.trace, self.actions.heard = [], text
                    return self._did(text, said, "separate WhatsApp questions", "ask_group")
            if self.wrong_keyboard and self.wrong_keyboard.asked(text) and not (self.pipelines and self.pipelines.match(text)):
                self.actions.moved_on()
                self.actions.trace = []
                return self._did(text, self.wrong_keyboard.fix(), "text typed on the wrong keyboard", "wrong_keyboard")
            if self.drawings and (said := self.drawings.handle(text)):
                return self._did(text, said, "a picture of your own", "draw_pictures")
            reply = self._about_whom(text) or self._about_corrections(text) or self._about_taste(text) or self._about_what_i_know(text) or self._about_his_style(text) or self._about_mood(text) or self._about_my_voice(text) or self._about_update_reminders(text) or self._about_fixes(text) or self._about_always(text) or self._about_habits(text) or self._about_friends(text) or self._about_the_other_computer(text) or self._about_broken(text) or self._about_subtitles(text) or self._about_missed(text) or self._about_rewind(text) or self._about_reels(text) or self._about_past_papers(text) or self._about_exam_season(text) or self._about_palace(text) or self._about_podcast(text) or self._about_deals(text) or self._about_scam_checks(text) or self._about_vault_maker(text) or self._about_dreams(text) or self._about_lab(text) or self._about_gadgets(text) or self._about_workshop(text) or self._about_making(text) or self._about_discord_call(text) or self._about_between(text) or self._about_lessons(text) or self._about_copied(text) or self._about_my_notes(text) or self._about_diary(text) or self._about_reading(text) or self._about_had_open(text)
            if reply:
                return reply
            if self._scam_decision(text) or self._had_open_decision(text) or self._video_decision(text) or self._page_decision(text) or self._finish_decision(text) or self._new_pc_decision(text):
                if self.actions:
                    self.actions.moved_on()
                    self.actions.trace, self.actions.heard = [], text
                return None  # a model looks through it (see _answer)
            reply = self._about_board(text) or self._about_projects(text) or self._about_replays(text) or self._about_missions(text) or self._about_a_video(text) or self._about_a_page(text) or self._about_pictures(text) or self._about_planes(text) or self._about_heavens(text) or self._about_insides(text) or self._about_3d(text)
            if reply:
                return reply
        if self.look_back_enabled and (said := self.history.look_back(text, self)):
            return Reply(said, clean_for_speech(said), Decision("instant", "a recent question"), "instant", details={"local": "look_back"})
        if self.history and REPEAT.fullmatch(normalize(text)):
            said = self.history.last()
            if hidden(said) != said and not self._private_repeat():
                said = "I can only repeat that in private at this computer."
            return Reply(text=said, spoken=said, decision=Decision("instant", "repeated my last answer"),
                         model="instant", board=self.council and self.council.again(said), details={"local": "repeat"})
        if not (self.dictation and self.dictation.on):  # before all that would do it now, and once
            reply = self._about_time_savers(text) or self._about_needle(text)
            if reply:
                return reply
            reply = self._about_needs(text)
            if reply:
                return reply
            reply = self._about_week(text) or self._about_my_day(text)  # and these before those, as "every Friday" can be about the week
            if reply:
                return reply
            # Before jobs for "when I'm back". Only a complete, untimed reminder owns this phrase.
            if self.reminders and "when" in text.lower() and "remind" in text.lower() and not self.quizzing() and not self.noting():
                from .reminders import at_place, tidy

                if at_place(tidy(text)) and not (self.pipelines and self.pipelines.match(text)):
                    return self._local_reminder(text)
            if self.print_jobs and (said := self.print_jobs.cancel(text)):
                self.actions.trace = []
                return self._did(text, said, "your last print job", "printing")
            reply = self._about_reactions(text)
            if reply:
                return reply
            if self._reacts(text):
                self.actions.moved_on()
                self.actions.trace, self.actions.heard = [], text
                return None  # finding their chat, or the page, takes a while, so he says something first (see _act)
            reply = self._about_one_jobs(text) or self._about_repeats(text)
            if reply:
                return reply
            if self._one_job(text) or self._errand_job(text):
                self.actions.moved_on()
                self.actions.trace, self.actions.heard = [], text
                return None  # planning it takes a while, so he says something first (see _act)
            if self._again_and_again(text):
                self.actions.moved_on()
                self.actions.trace, self.actions.heard = [], text
                return None
            reply = self._about_paper(text) or self._about_later(text)
            if reply:
                return reply
            if self._to_print(text):
                self.actions.moved_on()
                self.actions.trace, self.actions.heard = [], text
                return None  # preparing a PDF can take a while
            if self.later and self.later.redo:  # other words for an email that is set to go: a model writes them (see route)
                self.actions.trace, self.actions.heard = [], text
                self.actions.changing, self.later.redo = self.later.redo, None
                return None
            if said := self.backups.handle(text):
                return replace(self._did(text, said, "second copies of files", "backups"), card=self.backups.card)
            if said := self.versions.handle(text):
                return replace(self._did(text, said, "older versions of a file", "versions"), card=self.versions.card)
            reply = self._about_sharing(text) or self._about_the_past(text)
            if reply:
                return reply
            if self._past_decision(text):
                self.actions and self.actions.moved_on()
                return None  # for a model, with what was said (see _from_the_past)
        turn = None if self.dictation and self.dictation.on else self._change_places(text)
        if turn:
            return turn
        if self._own_version(text):
            self.actions.moved_on()
            self.actions.trace, self.actions.heard = [], text
            return None  # it takes a while, so he says something first (see _act)
        if not (self.dictation and self.dictation.on):
            reply = self._about_watch(text) or self._about_pages(text)
            if reply:
                return reply
            if self._to_watch(text):
                self.actions.moved_on()
                self.actions.trace, self.actions.heard = [], text
                return None  # looking at the page takes a while, so he says something first (see _act)
            if self._to_show(text):
                self.actions.moved_on()
                self.actions.trace, self.actions.heard = [], text
                return None  # and so does finding pictures, or building something in 3D
            if self._to_mix(text):
                self.actions.moved_on()
                self.actions.trace, self.actions.heard = [], text
                return None  # and having Spotify pick songs
            if (self.file_jobs and self.actions_route in self.cfg.routes and not self.quizzing() and not self._changing()
                    and not (self.pipelines and (self.pipelines.match(text) or self.pipelines.teaching(text)))):
                if said := self.file_jobs.edits.collages.handle(text):
                    reply = self._did(text, said, "a photo collage", "photo_collage")
                    self._after_files = self.history[-1] if self.file_jobs.edits.requested(self.deeds.group) else None
                    return reply
                said = self.file_jobs.edits.cleanup.handle(text)
                if said:
                    reply = self._did(text, said, "clean a recording", "clean_recording")
                    cleanup = self.file_jobs.edits.cleanup
                    self._after_files = self.history[-1] if cleanup.offered() else None
                    return reply
            reply = self._about_file_jobs(text)
            if reply:
                return reply
            if self.app_menus and (said := self.app_menus.handle(text)):
                return self._did(text, said, "the front app's menus", "app_menus")
            if self._on_files(text):
                self.actions.moved_on()
                if self.files:
                    self.files.moved_on()
                self.actions.trace, self.actions.heard = [], text
                return None  # and so does working on files
        past = self.dictation.past if self.dictation and not self.dictation.on and not self.away_speaker else None
        said = past.handle(text) if past else None
        if said:
            if self.actions:
                self.actions.moved_on()
                self.actions.trace = []
            return replace(self._did(text, said, "your dictations", "dictations"), card=past.card)
        said = self.dictation.handle(text) if self.dictation else None
        if said:
            self.actions.moved_on()
            self.actions.trace = []
            return self._did(text, said, "voice typing", "dictation")
        reply = self._about_himself(text)
        if reply:
            return reply
        said = self.tongues.handle(text)
        if said:
            self.actions and self.actions.moved_on()
            self.history.append((text, said))
            return Reply(text=said, spoken=said, decision=Decision("instant", "which language I speak"), model="instant", details={"local": "language"})
        reply = self._about_another_way(text) or self._about_deeds(text)
        if reply:
            return reply
        from .helper_voice import handle as helpers

        said = helpers(self, text) or self._about_threads(text)
        if said:
            if self.actions:
                self.actions.moved_on()
                self.actions.trace = []
            self.history.append((text, said))
            return Reply(text=said, spoken=clean_for_speech(said), decision=Decision("instant", "background jobs"), model="instant", details={"local": "helpers"})
        if self._about_gathering(text) or self._about_replies(text) or self._about_people(text):  # before the guide, as "what should I say?" can be about either
            self.actions.moved_on()
            self.actions.trace, self.actions.heard = [], text
            return None  # it takes a while, so he says something first (see _act)
        if self.quizzing() or (self.actions and self.actions.awaiting()):
            self.guide.moved_on()  # "time" is the answer to the question, not that part of the guide
        said = self.settings.handle(text)
        if said:
            return self._did(text, said, "my settings", "settings")
        said = self.guide.handle(text)
        if said:
            if self.actions:
                self.actions.moved_on()
            self.history.append((text, said))
            return Reply(text=said, spoken=said, decision=Decision("instant", "what I can do"), model="instant", details={"local": "guide"})
        self.guide.moved_on()
        for kind, it in (("photo", self.photos if self.phone else None), ("sketch", self.sketches if self.phone else None), ("vision", self.vision if self.phone else None), ("scan", self.scan if self.phone else None), ("phone", self.phone), ("phone_alerts", self.phone and self.phone.alerts)):
            waiting = self.actions and self.actions.pending
            if not it:
                continue
            said = it.handle(text, self._phone_fix) if kind == "phone" else it.handle(text)
            if said:
                if self.actions and self.actions.pending is waiting:  # not a question of its own ("Shall I install it?")
                    self.actions.moved_on()
                self.history.append((text, said))
                return Reply(text=said, spoken=said, decision=Decision("instant", "your phone"), model="instant", details={"local": kind})
        reply = self._about_power(text)
        if reply:  # before the timers, or "set a shutdown timer" is only a timer
            return reply
        reply = self._pipeline_file(text)
        if reply:  # before the files, or "the pipeline I downloaded" is only a file
            return reply
        if not (self.on_schedule or self.perhaps_not_me or self.always_allow.standing_in or hidden(text) != text or self.noting() or self.quizzing()
                or self.pipelines and (self.pipelines.match(text) or self.pipelines.teaching(text))):
            words = normalize(text)
            if words in ("how's it going", "how is it going", "are we on track") and self.history and self.history[-1] is self._last_usage and self.services.pacing.active():
                words = "how is my usage going"
            said = self.services.pacing_reply(words)
            if said:
                self.actions and self.actions.moved_on()
                said = unkept(said)
                self.history.append((text, said))
                self._last_usage = self.history[-1]
                return Reply(said, said, Decision("instant", "daily plan usage"), "instant", details={"local": "pacing"})
        said = self.services.about_choice(text)
        if said:
            self.actions and self.actions.moved_on()
            self.history.append((text, said))
            return Reply(text=said, spoken=said, decision=Decision("instant", "ChatGPT or Claude"), model="instant", details={"local": "which_ai"})
        reply = self._about_orders(text) or self._about_run_out(text)  # before the memory, for "forget the Nike order"
        if reply:
            return reply
        said = self.research.take_back(text) if self.research else None  # likewise, for "forget that"
        if said:
            if self.memory:
                self.memory.handle(text)
            self.actions and self.actions.moved_on()
            self.history.append((text, said))
            return Reply(text=said, spoken=said, decision=Decision("instant", "researching in the background"), model="instant",
                         details={"local": "research"})
        said = self.trips.take_back(text) if self.trips else None  # likewise
        if said:
            if self.memory:
                self.memory.handle(text)  # nor is it to be remembered
            self.actions and self.actions.moved_on()
            self.history.append((text, said))
            return Reply(text=said, spoken=said, decision=Decision("instant", "your trip"), model="instant", details={"local": "trip"})
        reply = self._about_leaving(text) or explain_later.about(self, text) or self._about_memory(text)  # "forget where home is" is the first one's; "save this for later" comes before memory's
        if reply:
            return reply
        said = self._about_centre(text)
        if said:  # before the windows, or "put the music on the left" is taken for Spotify's
            return self._did(text, said, "arranged my display", "display")
        said = self._about_own_monitor(text)
        if said:
            return self._did(text, said, "which monitor is mine", "own_monitor")
        windows = self._about_windows(text)
        if windows:  # before study sessions, or "study mode" is taken for a subject
            self.actions.moved_on()
            self.actions.trace, self.actions.heard = [], text
            if windows.slow:
                return None  # it opens things, so he says something first (see _act)
            from .actions import Plan

            return self._did(text, self.actions.run(Plan(actions=[self._window_job(text)])), "arranged your windows", "windows")
        said = self.welcome_back.handle(text, self.gaming)
        if said and said.startswith("Nothing else") and (reply := self._show_news(text, short=True)):  # but there was, during the show
            return reply
        if said:
            if self.actions:
                self.actions.moved_on()
            self.history.append((text, said))
            return Reply(text=said, spoken=said, decision=Decision("instant", "news while away"), model="instant", details={"local": "welcome_back"})
        said = self.headsup.handle(text) if self.headsup else None
        if said:
            if self.actions:
                self.actions.moved_on()
            self.history.append((text, said))
            return Reply(text=said, spoken=said, decision=Decision("reminders", "about my heads-ups"), model="instant",
                         details={"local": "headsup"})
        reply = self._about_skills(text) or self._about_errands(text)
        if reply:
            return reply
        if self.ias:
            said = self.ias.reply(text)
            if said or self.ias.job:
                if self.actions:
                    self.actions.moved_on()
                if self.files:
                    self.files.moved_on()
            if said:
                return self._about_ias(text, said, Decision("instant", "your IAs"), "instant")
            if self.ias.job:
                return None  # for a model to read (see _read_ia)
        said = self.trips.handle(text) if self.trips else None
        if said:
            if self.actions:
                self.actions.moved_on()
            spoken = clean_for_speech(said)
            self.history.append((text, spoken))
            return Reply(text=said, spoken=spoken, decision=Decision("instant", "your trip"), model="instant", card=self.trips.card,
                         details={"local": "trip"})
        service, rest = asked_for(text)
        asked = lambda: self.research.handle(rest)
        said = None if not self.research else self.one_jobs.follow("research", rest, asked) if self.one_jobs else asked()  # "ask Claude to look into ..." too
        if said and service == CHATGPT and self.research.plan() == CLAUDE:
            said = f"Research runs on Claude, so I'll use that for this one. {said}"
        if said:
            if self.actions:
                self._after_job(said)
            self.history.append((text, said))
            return Reply(text=said, spoken=said, decision=Decision("instant", "researching in the background"), model="instant",
                         card=self.research.card, details={"local": "research"})
        if reminder := self._local_reminder(text):
            return reminder
        said = self._about_clips(text)
        if said:
            return said
        said = self.hands.handle(text, away=bool(self.away_speaker)) if self.hands else None
        if said:
            if self.actions:
                self.actions.moved_on()
            self.history.append((text, said))
            return Reply(text=said, spoken=said, decision=Decision("instant", "about hand gestures"), model="instant",
                         details={"local": "gestures"})
        said = self.gaming.handle(text) if self.gaming else None
        if said:
            if self.actions:
                self.actions.moved_on()
            self.history.append((text, said))
            return Reply(text=said, spoken=said, decision=Decision("instant", "answered on this PC"), model="instant",
                         details={"local": "gaming"})
        if self._debate_decision(text) or self._review_decision(text) or self._mind_map_decision(text):
            return None
        if self.quiz and self._quiz_turn(text):
            said = self.quiz.handle(text)
            if said:
                return self._quizzed(text, said, Decision("quiz", "part of the quiz"), "instant")
            if self.quiz.wants(text):
                return None  # needs a model (see _quiz_decision)
        if self.selection and not self._means_reading(text):
            about = asked_for(text)[1] if self.services.claude else text  # "ask Claude to explain this"
            said = self.selection.handle(about)
            if (said or self.selection.job) and self.actions:
                self.actions.moved_on()  # a waiting email isn't what the next "yes" is about
            if said:
                from .quick_ask import current
                if current.get():
                    said = unkept(said)
                self.history.append((text, said))
                return Reply(text=said, spoken=clean_for_speech(said), decision=Decision("instant", "the text you highlighted"),
                             model="instant", details={"local": "selection"})
            if self.selection.job:
                return None  # for a model (see _about_selection)
        reply = self._reading(text, self.aloud.this(text)) if self.aloud else None  # "read this", with nothing highlighted
        if reply:
            return reply
        if self.actions:
            self.actions.trace = []
            self.actions.heard = text
            # Only this request can be a change; "try again" picks up the change that failed.
            self.actions.changing, self._resume_change = self._resume_change, None
            # "Make the display violet" is about the display, not the email just written.
            said = self.stage.command(text) if self.stage and not (self.pipelines and self.pipelines.match(text)) else None
            if said:
                if party_request(text) is None:  # putting the panels aside leaves the question on screen
                    self.actions.moved_on()
                if said.endswith("the weather."):  # looking away from the screen, he'd be told nothing
                    w = self.weather.latest() if self.weather else None
                    said = instant_answer("what's the weather", user=self.cfg.raw.get("user_name", "sir"), weather=w) or said
                return self._did(text, said, "arranged my display", "display")
            said = self._answer_pending(text) or self._answer_late(text)
            if said:
                return self._did(text, said, "answered your question", "confirmation")
            if self._correction(text):
                return None  # for a model, which sees what "that" is (see _learn_correction)
            self.actions.revise(text)
            if self._changing():
                return None  # "yes, but shorter": the planner redoes it (see route)
            if self.pipelines and not self._another_way(text):
                reply = self._pipeline(text)
                if reply:
                    return reply
            if self.actions.messages and self.actions.messages.chats and not self._mid_something():
                from . import chat_files
                from .actions import Plan

                if send := chat_files.asked(text, self):
                    # Settle "this" before waiting on a model or looking for the person on WhatsApp.
                    self.actions.moved_on()
                    said = self.actions.run(Plan(actions=[send], plain=True))
                    return self._did(text, said, "a file on WhatsApp", "whatsapp_file")
            if self.files and (said := self.file_answers.handle(text)):
                self.files.moved_on()
                return self._did(text, unkept(said) if mentions_bill(said) else said, "inside your files", "ask_my_files")
            said = self.vault.handle(text, self.history) if self.vault else None
            if said:
                self.actions.moved_on()
                return replace(self._did(text, said, "about your notes", "vault"), card=self.vault.card)
            if self._vault_decision(text):
                return None  # for a model, with the passages (see _from_notes)
            said = self._is_it_saved(text)
            if said:
                return self._did(text, said, "checked whether it is saved", "saved")
            if self.downloads.wanted(text):
                return self._did(text, self.downloads.start(), "a plan for Downloads", "downloads")
            said = self._file(text) if self.files else None
            if said:
                return self._did(text, said, "looked through your files", "file")
            if self.actions_decision(text):
                return None  # for a Claude project, or a pipeline that needs the planner (see route)
            brief = self._brief(text)
            if brief:
                return brief
            if self._corrected(text) and self.actions.would(text):
                return None  # the planner knows of the correction (see actions_decision)
            if (n := follow_step.number(text)) and not self.actions.awaiting() and not self._mid_something() and not self.walk.on:
                before = self._before_this()
                if not before or not before[-1][1] or before[-1] != self.history[-1] or follow_step.from_material(before[-1][0]):
                    return self._did(text, "Which instructions do you mean?", "asked about the step", "confirmation")
                opening = follow_step.opening(n, before)
                if opening and (said := self.actions.quick(opening)):
                    return self._did(text, said, "opened the app for that step", "quick_command")
            if self.offline_later and self.services.offline_since and self.offline_later.online_only(text):
                return None  # needs the connection, don't open a search page on a sign-in network
            said = self.actions.quick(text)
            if said:
                return self._did(text, said, "done on this PC", "quick_command")
            missing = left_out.about(text, self.cfg.raw)
            if missing:
                self.actions.moved_on()
                return self._did(text, missing[1], f"{missing[0]} was left out in the setup", "left_out")
        elif self._correction(text):
            return None
        brief = None if self.actions else self._brief(text)
        if brief:
            return brief
        said = self.services.usage_reply(normalize(text))
        if said:
            self.history.append((text, said))
            return Reply(text=said, spoken=said, decision=Decision("instant", "read your plans' usage"),
                         model="instant", details={"local": "usage"})
        noted = self.notes.remember(text) if self.notes else None
        if noted:
            if self.memory:
                self.memory.noted()
            said = noted_reply(noted, self.cfg.raw.get("user_name", "sir"))
            self.history.append((text, said))
            return Reply(text=said, spoken=said, decision=Decision("notes", "added to your notes"), model="instant",
                         details={"local": "note_added", "section": noted[0], "name": noted[1], "about": noted[2]})
        reply = self._forecast(text) or self._worth_a_look(text)
        if reply:
            return reply
        if self.instant_on and not self._corrected(text):
            w, at_home = None, False
            place = weather_place(text) if self.weather else None
            if place is not None:
                # "Will it rain tomorrow?" straight after London's weather is still about London.
                last = self.history[-1] if self.history else None
                if place == "" and last and last is self._weather_elsewhere[1] and "here" not in text.lower().split():
                    place = self._weather_elsewhere[0]
                w = self.weather.latest() if place == "" else None
                if place:
                    home = self.weather.latest()
                    at_home = bool(home) and home["place"].lower() == place
                    w = home if at_home else self.weather.at(place)
                if not w and slow_internet.failure():
                    return self._did(text, slow_internet.failure(), "weather unavailable", "instant_answer")
            said = instant_answer(text, user=self.cfg.raw.get("user_name", "sir"),
                                  name=self.cfg.raw.get("assistant_name", "Jarvis"), weather=w, weekend=self._weekend())
            if said:
                self.history.append((text, said))
                if self.weather and place:
                    self._weather_elsewhere = (place, self.history[-1])
                details = {"local": "instant_answer"}
                if w:  # the screen shows the place and the day he is talking about
                    days = w.get("days") or []
                    details["weather"] = {"place": "" if at_home else place, "day": days[weather_day(text, days) or 0].get("date", "") if days else ""}
                return Reply(text=said, spoken=said, decision=Decision("instant", "answered on this PC"), model="instant",
                             details=details)
        for theirs in self._by_question():  # straight after a skill's or plugin's question, and nothing else took it
            said = theirs.answers(text) if self._may_answer(theirs) else None
            if said:
                return self._skill_reply(text, said, theirs)
        said = self.errands.answers(text, **self._how_heard()) if self.errands else None
        if said:
            return self._errand_reply(text, said)
        if self.actions and not self.actions.awaiting() and self.actions.undone() and only_cursing(text):  # no request, so what failed isn't tried again
            said = f"I'm sorry, {self.cfg.raw.get('user_name', 'sir')}. I couldn't do that, and I haven't tried it again. Tell me another way to do it, or say leave it."
            self.history.append((text, said))
            return Reply(text=said, spoken=said, decision=Decision("instant", "you're cross with me, rightly"), model="instant", details={"local": "sorry"})
        if not (self.dictation and self.dictation.on) and (reply := self._show_news(text, short=True)):  # game mode gets first say
            return reply
        agreed = self._only_agreed(text)
        if agreed:
            return agreed
        if self.cache and not self._just_read() and not self.cast.on and not self.on_schedule and not self._corrected(text):  # Jarvis's words aren't theirs, and a job is done afresh
            hit = self.cache.get(text)
            if hit and model_answers.usable(hit.get("answer")):
                answer, card = split_card(hit["answer"])
                spoken = clean_for_speech(answer)
                self.history.append((text, spoken))
                return Reply(text=answer, spoken=spoken, card=card,
                             decision=Decision(hit["route"], "remembered from earlier"), model="cache",
                             details={"local": "cache", "cached_model": hit.get("model")})
        return None

    def last_question(self) -> str | None:
        """What the user last asked that a model answered or could, for "ask ChatGPT instead"."""
        return next((said for said, _ in reversed(self.history) if not said.startswith("(")), None)

    def _just_read(self) -> bool:
        """Whether something was read aloud so lately that a question may be about it."""
        return bool(self.aloud and self.aloud.mine(600))

    def _means_reading(self, text: str) -> bool:
        """ "What does this mean?" while he is reading is about that, not about what is highlighted or on the screen."""
        from .selection import parse

        job = parse(text) if self.aloud and self.aloud.on else None
        return bool(job and job.kind == "ask" and not job.named)

    def _glasses(self, text: str) -> str:
        """ "on" or "off" if this is about Edith's glasses, which are the camera of the user's phone (vision.py), else "". """
        from .edith import glasses, spelt
        from .personality import normalize

        if not self.vision or "edith" not in self.cast.others or self.on_schedule or (self.dictation and self.dictation.on) or self.quizzing() or self.noting() or (self.pipelines and (self.pipelines.match(text) or self.pipelines.teaching(text))):
            return ""
        return glasses(normalize(spelt(text)))

    def _about_glasses(self, text: str) -> Reply | None:
        """ "Put the glasses on" brings Edith, and opens the camera where they are on the phone's page. "Glasses off" shuts it, and she stays."""
        want = self._glasses(text)
        if not want:
            return None
        from . import edith

        here = bool(self.phone) and self.vision.wear(want == "on")
        turn = self.cast.become("edith") if want == "on" else None
        said = pick(edith.GLASSES_ON if want == "on" else edith.GLASSES_OFF) if here else edith.ARE_OFF if want == "off" else edith.ON_THE_PHONE if self.phone else edith.NO_PHONE
        self.actions and self.actions.moved_on()
        self.history.append((text, said))
        return Reply(text=said, spoken=said, decision=Decision("instant", "Edith's glasses"), model="instant", details={"local": "glasses", **(turn[1] if turn else {})})

    def _change_places(self, text: str = "", who: str = "") -> Reply | None:
        """Someone else is asked for (cast.py): in so many words, or `who`, as a model understood it."""
        turn = self.cast.become(who) if who else self.cast.handle(text)
        if not turn:
            return None
        self.actions and self.actions.moved_on()
        self.history.append((f"(asked for {self.cast.called_as(self.cast.who)})" if turn[1] or self.cast.wants(text) else text, turn[0]))
        return Reply(text=turn[0], spoken=turn[0], decision=Decision("instant", "who has the PC"), model="instant", details={"local": "cast", **turn[1]})

    def command(self, text: str, far: bool = False) -> str | None:
        """The control phrase in text (see commands.py): quit, end, stop or None. far: from the other computer."""
        if self.guest.on:
            return None
        if self.reusable_texts and self.reusable_texts.taking_words():
            return None  # the words to save or paste, even if they sound like a command
        if self.live_show.on:
            return None  # only the show can take a command
        if self.clean_slate and not (self.dictation and self.dictation.on):
            self.clean_slate.heard(text)
        if self.teacher_comments and self.teacher_comments.stops(text) and not (self.away_speaker or far):
            return None
        if self.walk and self.walk.ends(text) and not (self.away_speaker or far):
            return None  # stop the walkthrough, leaving its timers alone
        if self.quiz and self._quiz_turn(text) and self.quiz.not_a_command(text):
            return None  # "wait, let me think", or an answer such as "sleep"
        if self.coach and self.coach.not_a_command(text):
            return None  # "I'm done" ends the talk that is being practised
        if self.mind_maps and self.mind_maps.not_a_command(text):
            return None  # and the mind map that is being talked through
        if self._debate_turn(text) and self._bout(text).not_a_command(text):
            return None
        if self._for_chess(text):
            return None  # "stop the game", "I give up"
        if self.for_council(text) and self.council.not_a_command(text):
            return None
        if self.maker_of_characters and self.maker_of_characters.not_a_command(text) and self.for_character(text):
            return None
        if not (self.dictation and self.dictation.on) and self.cast.wants(text):
            return None  # "Ultron, go away" is only him
        called = None if self.dictation and self.dictation.on else self.cast.with_a_job(text)
        text = self.cast.clean(text) if called is None else called[1]
        if self.shown and self.shown.takes(text) and not (self.dictation and self.dictation.on):
            return None  # "stop", "that's it": he is watching something being done (shown.py)
        if self.habits and self.habits.refuses(text):
            return None  # "no thanks" to what he offered to do is for good (see habits.py), and ends nothing
        said = classify(text, self.cfg.raw.get("assistant_name", "Jarvis"))
        if said is None and self.actions and self.actions.asking_to_shut_down() and means_jarvis(text):
            return "quit"  # "Shut down the PC?" "No, just you."
        if said and self.show_first:
            self.show_first.clear()
        return said

    def _message_turn(self):
        """A queued phone yes cannot answer a question asked after it arrived."""
        if getattr(self.away_speaker, "computer", False):  # what is asked there names the question it answers (other_computer.py)
            return "linked", time.monotonic()
        if self.away_speaker:
            return getattr(self.away_speaker, "message_turn", ("", 0))
        if self.perhaps_not_me:
            return "unsure", 0
        if self.actions and self.actions.last_moment.source == "computer":
            return "linked", time.monotonic()
        return ("schedule" if self.on_schedule else "local"), time.monotonic()

    def _private_choice(self, said, previous=None):
        """Show the choice, but never put contact labels in history or in a trace of the question."""
        if not any(getattr(p, "private_names", False) for p in (previous, getattr(self.actions, "pending", None))):
            return said
        for step in self.actions.trace:
            for key in ("confirmed", "declined", "changing", "stopped", "error", "late"):
                if key in step:
                    step[key] = "a recipient choice"
        return unkept(said) if said else said

    def _answer_pending(self, text: str) -> str | None:
        """What comes of `text` as an answer to the question that waits, or None if it isn't one."""
        self.actions.trace, self.actions.heard = [], text
        retry = getattr(self.actions.pending, "retry", False)
        if retry and not self._ways_here():
            self.actions.moved_on()
            return "I can't take an answer to that from here."
        previous = getattr(self.actions, "pending", None)
        reviewed = previous and self.show_first and self.show_first.confirming is previous
        said = self._private_choice(self.actions.answer_pending(text), previous)
        if retry and self.actions.pending:
            self.actions.pending.retry, self.actions.pending.allow = True, ""
        elif retry and any("confirmed" in s for s in self.actions.trace) and any("error" in s for s in self.actions.trace):
            said = "I'm not sure whether that went through. Please check before doing anything more."
        if previous and self.bills and previous.about == self.bills.PRIVATE and said:
            self.actions.trace.append({"private_bill": True})
            if self.actions.pending and self.actions.pending.sending:
                self.actions.pending.about = self.bills.PRIVATE
        if reviewed:
            return self.show_first.answered(said)
        if self.pipelines:
            self.pipelines.settle(self.actions.trace, text, self.actions.pending.question if self.actions.awaiting() else None)
        return said

    def _answer_late(self, text: str) -> str | None:
        """The same for one that stopped waiting before they answered (runner.answer_late)."""
        late = self.actions.late
        if not late or not self.history or self.on_schedule or self.perhaps_not_me:
            return None
        return self._private_choice(self.actions.answer_late(self.cast.clean(text), self.history.last()), late[0])

    def _just_asked(self) -> bool:
        """Whether the last thing asked is a question the actions wait for a yes or no to."""
        a = self.actions
        return bool(a and a.awaiting() and not (a.pending.parked or getattr(a.pending, "needs", None) or (self.dictation and self.dictation.on)
                                                or (self.other and self.other.asking()) or (self.plugins and self.plugins.asking_leave())))

    def unclear(self, text: str) -> bool:
        """Whether `text`, said after "Shall I send it?", is a word or a few that make no sense as an answer."""
        return self._just_asked() and self.actions.pending.sending and not self.recheck.wants(text) and self.actions.unclear(text)

    def settles(self, text: str) -> bool:
        """Whether `text` is a plain yes or no to the question that waits, with nothing else having asked since."""
        from .actions.runner import confirm_reply

        a = self.actions
        return self._just_asked() and confirm_reply(a.as_answer(self.cast.clean(text)), a.pending.sending, a.pending.question, a.pending.lightly) in ("yes", "no") or \
            self._just_asked() and a.asking_about_power() and a.pending.answer is not None and bool(re.search(r"\bcloud\b", text, re.I))  # "finish it in the cloud", as he offered

    def _asks_what(self, text: str) -> str | None:
        """A model that ends with "Shall I send it?" while a message waits from before may mean that one or something
        else. So a "yes" to it gets the question about the waiting one again, which says who it is to, and sends nothing."""
        from .actions.runner import confirm_reply

        a = self.actions
        if not (a and a.awaiting() and a.pending.parked and a.pending.sending and self.history
                and self._meant_the_waiting_one(self.history.last()) and confirm_reply(text, sending=True) == "yes"):
            return None
        a.pending.parked, a.pending.expires = False, time.time() + a.confirm_seconds
        return a.pending.question

    def _meant_the_waiting_one(self, said: str) -> bool:
        """Whether a model's question may be about the message that waits: "Shall I send it?", or one that names who it is for."""
        if _SHALL_I_SEND.search(said):
            return True
        m = _SHALL_I_SEND_THEM.search(re.sub(r'"[^"]*"|“[^”]*”', "", said))
        names = {w for name in self.actions.pending.whom for w in re.findall(r"\w+", name.lower())}
        return bool(m and names & set(re.findall(r"\w+", m[1].lower())))

    def confirms(self, text: str) -> bool:
        """True if text is a yes to a question Jarvis is waiting on."""
        if self.other and self.other.confirms(self.cast.clean(text)):
            return True
        if not (self.actions and self.actions.awaiting()):
            return bool(self.plugins and self.plugins.agrees(text))
        from .actions.runner import confirm_reply

        p = self.actions.pending
        return not p.parked and confirm_reply(self.actions.as_answer(self.cast.clean(text)), p.sending, p.question, p.lightly) == "yes"

    def _swap_tricks(self):
        """Tricks go straight to a friend's Jarvis, and come from one (friend_tricks.py)."""
        from .friend_tricks import FriendTricks

        asks = self.friend_talk.path
        self.actions.friend_tricks = FriendTricks(self.friend_talk, self._trick_files, asks and asks.with_name(".jarvis_friend_tricks.json"),
                                                  lambda **card: self.stage and self.stage.put_up(**card))

    def _trick_files(self):
        from .pipeline_files import PipelineFiles

        return PipelineFiles(self.pipelines, self.cfg.raw.get("user_name", "sir"), shown=self.shown, names=self.people, runner=self.actions,
                             display=self.stage is not None and not self.away_speaker, apps=self.gadgets.apps if self.gadgets else None)

    def _pipeline_file(self, text: str) -> Reply | None:
        """ "Share my movie time pipeline", "add the trick Omar sent me": one to or from a friend, as a file or
        straight from one Jarvis to the other (pipeline_files.py, tricks.py, friend_tricks.py)."""
        if not (self.pipelines or self.shown) or self.quizzing():
            return None
        files = self._trick_files()
        found = files.handle(text)
        if not found:
            return None
        said, card, yes = found
        if not files.asks:
            self.actions.moved_on()
        if card and self.stage:
            self.stage.put_up(**card)
        if yes:
            said = self.actions._ask(said, yes)
        self.actions.trace = []
        return self._did(text, said, "a pipeline as a file", "pipeline_file")

    def _pipeline(self, text: str) -> Reply | None:
        """Save, list or forget a pipeline, or run one that needs no model call."""
        from .actions import Plan

        said = self.pipelines.command(text)
        if said:
            return self._did(text, said, "about my pipelines", "pipeline_command")
        from .pipeline_files import FROM_A_FILE

        hit = self.pipelines.match(text)
        if hit and hit[0].restored:
            return self._did(text, self.self_backup.run_trick(hit[0]), "a restored trick", "self_backup")
        ready = None if self._corrected(text) else self.pipelines.instant_steps(text)
        if not ready:
            return None
        p, steps = ready
        if self.stage:
            self.stage.source = f"Routine: {p.name}"
        self.always_allow.taught = p.how if p.taught and p.how != FROM_A_FILE else ""
        said = self.actions.run(Plan(actions=steps, or_nothing=True))
        if not self.pipelines.ran(p, self.actions.trace, self.actions.awaiting()):
            self.actions.trace = []
            return None  # failed before doing anything: have it planned afresh
        if not self.actions.awaiting():
            said = f"{said} {self.pipelines.announce()}".strip()
        return self._did(text, said, f"pipeline: {p.name}", "pipeline")

    def _phone_fix(self, question, run):
        def here():
            return not self.away_speaker and not self.on_schedule and not (self.actions and self.actions._locked())

        at_pc = "Please ask me at this computer to fix the phone connection."
        if not here():
            return at_pc
        if not self.actions:
            return "Computer actions are off. Turn them on in my settings to let me fix the connection."
        return self.actions._ask(question, lambda: run() if here() else at_pc, themselves=True)

    def _about_power(self, text: str) -> Reply | None:
        """ "Shut down the PC in half an hour", "cancel the shutdown". A pipeline with this phrase comes first."""
        from .actions import Plan

        a = self.actions.power_asked(text) if self.actions else None
        if a is None or (self.pipelines and (self.pipelines.match(text) or self.pipelines.teaching(text))):
            return None
        if a.target not in ("cancel", "when"):
            self.actions.moved_on()
        self.actions.trace, self.actions.heard = [], text
        return self._did(text, self.actions.run(Plan(actions=[a], plain=True)), "done on this PC", "quick_command")

    def _theirs(self) -> list:
        """What runs the user's own ChatGPT plugins and Claude skills."""
        return [x for x in (self.plugins, self.skills) if x]

    def _by_question(self) -> list:
        """The same, the one that asked something last first."""
        return sorted(self._theirs(), key=lambda x: -asked[1] if (asked := x._asked) and x._just_asked() else 0)

    def _may_answer(self, theirs) -> bool | None:
        """Whether what is being dealt with can be the answer to the question a skill or plugin has just asked. False: something else was asked
        since, and is what a yes is about. None: it isn't surely the user who says it."""
        if self.guest.on or self.on_schedule or self.perhaps_not_me or self.actions and self.actions.last_moment.source == "computer":
            return None
        if theirs is self.errands:
            if not (heard := theirs._heard_question()):
                return False
            question, at = heard[1]["q"], heard[2]
        else:
            if not (asked := theirs._asked):
                return False
            question, at = str(asked[0].get("question") or "?"), asked[1]
        if self.actions and self.actions.received_at is not None and self.actions.received_at < at:
            return False
        if (p := self._before_them) and p.group != self.deeds.group or any((o := x._asked) and x is not theirs and (x._just_asked() or x._asked_long_ago()) and o[1] > at for x in self._theirs()):
            return False
        put = getattr(self.errands, "_put", None)
        if theirs is not self.errands and put and put[1].get("a") is None and put[2] > at:
            return False
        last = self.history.last().rstrip() if self.history and self.history.at > at else ""
        return not last.endswith("?") or question[-60:].strip().lower() in last.lower()

    def _how_heard(self) -> dict:
        """What decides whether a job may take what is said now as its answer (errands.answers)."""
        return {"on_phone": bool(self.away_speaker) and not getattr(self.away_speaker, "computer", False), "late": self._still_on_it(), "sure": bool(self._may_answer(self.errands))}

    def _still_on_it(self) -> bool:
        """Whether a job's question is the last thing the user heard from him, however long ago, and it is surely them who speaks now."""
        heard = self.errands._heard_question()
        return bool(heard and self._may_answer(self.errands) and (self.history.at <= heard[2] or self.history and heard[1]["q"][-60:].strip().lower() in self.history.last().lower()))

    def _about_teaching(self, text: str) -> Reply | None:
        """ "Let me teach you a skill", "when I say polish my essay, use my humanizer skill", and what follows (skill_maker.py)."""
        maker = self.skill_maker
        if not maker or self.dictation and self.dictation.on or self.quizzing() or self.my_notes and self.my_notes.waiting:
            return None
        if self.actions and self.actions.awaiting() and not self.actions.pending.parked and self.confirms(text):
            return None  # "Shall I send it?" was asked too, and is what a yes is about
        said = maker.handle(text, here=not (self.on_schedule or self.away_speaker))
        if not said:
            return None
        if self.actions:
            self.actions.moved_on()
            self.actions.trace = []
        self.history.append((text, said))
        return Reply(text=said, spoken=said, decision=Decision("instant", "a skill you teach me"), model="instant", card=maker.card, details={"local": "teach_skill"})

    def _about_skills(self, text: str) -> Reply | None:
        """ "Use my humanizer skill on this", "what plugins can you use?", and the answer to a question one of them has."""
        from .plugins import needs_chatgpt

        needs = needs_chatgpt(text) if self.plugins is None and not self.cfg.codex.get("enabled", True) else ""
        if needs == "Gmail" and getattr(self.actions, "mailboxes", None):
            needs = ""
        if not (self._theirs() or needs) or self.quizzing() or (self.pipelines and (self.pipelines.match(text) or self.pipelines.teaching(text))):
            return None
        if self.actions and self.actions.awaiting() and not self.actions.pending.parked and self.confirms(text):
            return None  # "Shall I send it?" was asked too, and is what a yes is about
        for theirs in self._by_question():
            asked = lambda: theirs.handle(text, list(self.history), may=self._may_answer(theirs))
            said = self.one_jobs.follow("skills", text, asked) if self.one_jobs and theirs is self.skills else asked()
            if said:
                return self._skill_reply(text, said, theirs)
        if needs:
            said = f"I can only look in {needs} through ChatGPT, {self.cfg.raw.get('user_name', 'sir')}, and I'm not signed in there. Say \"run your setup\" to sign in."
            self.history.append((text, said))
            return Reply(text=said, spoken=said, decision=Decision("instant", "needs ChatGPT"), model="instant", details={"local": "needs_chatgpt"})
        return None

    def _what_i_know(self, request: str) -> str:
        """What the user has told him that bears on a longer job, for whoever does it."""
        return "\n\n".join(x.strip() for x in (self.notes.text() if self.notes else "", self.memory.about(request) if self.memory else "") if x and x.strip())

    def _files_named(self, name: str) -> list:
        """The files that go by this name, or are in the folder that does, for a job in the cloud."""
        from datetime import datetime

        from .given_files import find
        from .making.sources import KINDS, in_folders

        found, _ = find(name, not (self.on_schedule or self.away_speaker), files=self.files, selected=self._picked, user="", now=datetime.now, kinds=KINDS, again=lambda one: "", many=True)
        return in_folders(found)[0]

    def _their_places(self) -> list:
        """Where the user keeps files, for ChatGPT on a longer job (errand_hands.py)."""
        from pathlib import Path

        from .files import usual_folders

        vaults = (self.cfg.raw.get("vaults") or {}).get("folders") or []
        more = (self.cfg.raw.get("files") or {}).get("folders") or []  # "more places to look", their own setting
        return [p for p in (*usual_folders(), *(Path(str(v)).expanduser() for v in (*vaults, *more) if isinstance(v, str))) if p.is_dir()]

    def _errand_job(self, text: str):
        """The action for "research padel rackets in the cloud" (cloud.py) or "write me an economics IA and grade it" (ia_thread.py), or None."""
        if not self.errands or self.actions_route not in self.cfg.routes or self.quizzing() or self.noting() or \
                self.pipelines and (self.pipelines.match(text) or self.pipelines.teaching(text)):
            return None
        from .actions.runner import Action
        from .cloud import wanted
        from .ia_thread import wanted as an_ia

        if self.missions and self.missions.understand(text):
            return None  # it goes up as well, with its board (missions.py)
        if self.errands.cloud and wanted(text):
            return Action("errand", "cloud", text=text)
        ia = an_ia(text)
        if ia and (ia["how"] == "improve" or not re.search(r"\bmy\b", text, re.I)):  # "write my economics IA for me" is answered by ia.py
            return Action("errand", "start", text=text)
        return None

    def _about_errands(self, text: str) -> Reply | None:
        """ "How's the job going?", "how did it go?", "stop the job", with no model (errands.py)."""
        if not self.actions or self.quizzing() or self.actions.awaiting() and not self.actions.pending.parked and self.confirms(text):
            return None
        if not self.errands:  # messages can still wait for a yes without Claude
            from .errands import pending_question

            said = pending_question(self.actions, text)
            return self._did(text, said, "a waiting question", "confirmation") if said else None
        said = self.errands.handle(text)
        return self._errand_reply(text, said) if said else None

    def _about_threads(self, text: str) -> str | None:
        """ "How's the economics IA?", "pause the racket table", "skip that step" (threads.py)."""
        if not self.actions or self.quizzing() or self.noting() or self.actions.awaiting() and not self.actions.pending.parked and self.confirms(text):
            return None
        return self.threads.handle(text, open_question=self.actions.awaiting() and not self.actions.pending.parked)

    def _errand_reply(self, text: str, said: str) -> Reply:
        said = unkept(said)  # A job may be reading out findings or quoting the person it heard from.
        self.history.append((text, said))
        return Reply(text=said, spoken=said, decision=Decision("instant", "a longer job"), model="instant", card=self.errands.card, details={"local": "errand"})

    def _skill_reply(self, text: str, said: str, theirs) -> Reply:
        from .skills import SkillStarted

        if self.actions:
            self._after_job(said)
        if not isinstance(said, SkillStarted):
            said = unkept(said)
        self.history.append((text, said))
        return Reply(text=said, spoken=said, decision=Decision("instant", f"your {theirs.SERVICE} {theirs.ONE}s"), model="instant", card=theirs.card, details={"local": theirs.ONE})

    def _about_centre(self, text: str) -> str | None:
        """ "Open my command centre", "move the music to the left" (centre.py). A pipeline with this phrase comes first."""
        centre = getattr(self.stage, "centre", None)
        if not centre or (self.pipelines and (self.pipelines.match(text) or self.pipelines.teaching(text))):
            return None
        from .personality import normalize
        said = centre.command(normalize(text))
        if said and self.actions:
            self.actions.moved_on()
            self.actions.trace = []
        return said

    def _about_own_monitor(self, text: str) -> str | None:
        """ "Use my left monitor for your work" (own_monitor.py). A pipeline with this phrase comes first."""
        own = getattr(getattr(self.actions, "screen", None), "own", None)
        if not own or (self.pipelines and (self.pipelines.match(text) or self.pipelines.teaching(text))):
            return None
        said = own.handle(text)
        if said:
            self.actions.moved_on()
            self.actions.trace = []
        return said

    def _about_held_place(self, text: str) -> Reply | None:
        held = self.workspaces and self.workspaces.held
        if not held or self._mid_answer() or self.noting() or (self.pipelines and (self.pipelines.match(text) or self.pipelines.teaching(text))):
            return None
        before = held.place
        if said := held.handle(text):
            if not before and held.place:
                self.deeds.did("held your place", {"do": "held_place", "id": held.place["id"]}, tag="held_place")
            elif before and not held.place:
                self.deeds.taken_back(tag="held_place")
            self.actions.moved_on()
            self.actions.trace = []
            return self._did(text, said, "your held place", "held_place")
        return None

    def _about_windows(self, text: str):
        """What `text` wants done with the windows (a Want), or None. A pipeline with this phrase comes first."""
        if not self.workspaces or (self.pipelines and (self.pipelines.match(text) or self.pipelines.teaching(text))):
            return None
        return self.workspaces.understand(text)

    @staticmethod
    def _window_job(text: str):
        from .actions import Action
        from .actions.runner import plain

        return Action("arrange_windows", plain(text))

    def _is_it_saved(self, text: str) -> str | None:
        """ "Did you save it?", looked up on the disk and in Word. A pipeline with this phrase comes first."""
        saved = getattr(self.actions, "saved", None)
        if not saved or self.pipelines and (self.pipelines.match(text) or self.pipelines.teaching(text)):
            return None
        said = saved.handle(text)
        if said:
            self.actions.moved_on()
            self.actions.trace.append({"tool": "saved_check", "result": "data", **saved.log})
        return said

    def _file(self, text: str) -> str | None:
        """Find or open a file. A pipeline with this phrase comes first, and so do apps, folders and sites."""
        if self.pipelines and (self.pipelines.match(text) or self.pipelines.teaching(text)):
            return None
        before = self.actions.pending
        if (self.files.waiting() or self.files.candidates()) and not self.at_unlocked_computer():
            return None  # a remote turn cannot answer or reopen this computer's private list
        said = self.files.handle(text, known=lambda name: self.actions.profiles.match(name) or self.actions.pc.resolve(name))
        if said:
            if self.actions.pending is before:
                self.actions.moved_on()
            if arabic_names.arabic(said):
                self.actions.trace.append({"tool": "open_file"})
                return unkept(said)
            self.actions.trace.append({"tool": "open_file", **self.files.log})
            if shown(said).startswith("Opening "):
                name = shown(said).removeprefix("Opening ").rstrip(".")
                self.deeds.did(f"opened {unkept(name)}", small=True)
                if "want" in self.files.log and name.casefold() not in text.casefold():
                    return "Opening the matching file."
        return said

    @property
    def briefed_at(self):
        """When the last briefing was given (a datetime), or None."""
        return self.briefing.at if self.briefing else None

    def _brief(self, text: str) -> Reply | None:
        """The day's rundown, if `text` asks for it or is the day's first "good morning"."""
        from .briefing import WRAP_UP

        day = self.briefing.wanted(text) if self.briefing else None
        if day is None:
            return None
        if self.actions:
            self.actions.moved_on()
        said, rest, card = self.briefing.give(day, aloud=True)
        self.history.append((text, said))
        about = {"local": "wrap_up"} if day == WRAP_UP else {"local": "briefing"}
        if self.briefing.began is not None:
            about["began_s"] = self.briefing.began  # for the log: the rest of its time he was talking
        return Reply(text=said, spoken=rest, decision=Decision("instant", "your briefing"), model="instant", card=card,
                     details={**about, **({"missing": self.briefing.problems} if self.briefing.problems else {})})

    def _forecast(self, text: str) -> Reply | None:
        """ "What's the weather tonight?", "will it rain this weekend?", "when is sunset?" (forecast.py), at home."""
        from . import forecast

        if not self.instant_on or not self.weather or not forecast.asked(text):
            return None
        # Straight after London's weather it is about London.
        there = self._weather_elsewhere[0] if self.history and self.history[-1] is self._weather_elsewhere[1] and "here" not in text.lower().split() else ""
        w = self.weather.at(there) if there else self.weather.latest()
        found = forecast.answer(text, w, self.cfg.raw.get("user_name", "sir"), self._weekend())
        if not found:
            return None
        said, day = found
        self.history.append((text, said))
        if there:
            self._weather_elsewhere = (there, self.history[-1])
        return Reply(text=said, spoken=said, decision=Decision("instant", "answered on this PC"), model="instant",
                     details={"local": "instant_answer", "weather": {"place": there, "day": day}})

    def _worth_a_look(self, text: str) -> Reply | None:
        """ "Any important emails?", as the briefing would put it."""
        from .briefing import asks_for_mail

        found = self.briefing.mail() if self.briefing and self.instant_on and asks_for_mail(text) else None
        if not found:
            return None
        if self.actions:
            self.actions.moved_on()
        self.history.append((text, found.said))
        return Reply(text=found.said, spoken=found.said, decision=Decision("instant", "looked through your email"), model="instant",
                     card={"title": found.title, "text": "\n".join(f"- {line}" for line in found.lines), "kind": "briefing"} if found.lines else None,
                     details={"local": "important_mail"})

    def _about_himself(self, text: str) -> Reply | None:
        """ "Report this", or an answer to "Might I suggest this to the Jarvis project?" (suggestions.py, reports.py)."""
        said = self.suggestions.handle(text) if self.suggestions else None
        if not said:
            return None
        if self.actions and (self.reports.in_question() if self.reports else self.suggestions.waiting()):
            self.actions.moved_on()  # the next "yes" is about the suggestion
        self.history.append((text, said))
        return Reply(text=said, spoken=said, decision=Decision("instant", "about improving myself"), model="instant",
                     details={"local": "suggestion"})

    @property
    def reports(self):
        """The same as suggestions, in a copy that reports to the public GitHub page (reports.py), else None."""
        return self.suggestions if hasattr(self.suggestions, "page") else None

    def suggest(self, entry: dict, interrupted: bool = False) -> str | None:
        """After an exchange: an offer to report trouble to Jarvis's own project, if there was some."""
        if not self.suggestions or corrections.quiet("report offers"):
            return None
        pending = self.actions.pending if self.actions and self.actions.awaiting() else None
        offer = self.suggestions.after(entry, hold=interrupted or bool(pending and not pending.parked) or bool(
            self.gaming and self.gaming.holding))
        if offer:
            self._added(offer, entry)
        return offer

    def _added(self, more: str, entry: dict):
        """He said something more after his answer. One answer in the conversation, so "carry on" and the next prompt have all of it."""
        if self.history and not entry.get("error"):
            said, answered = self.history[-1]
            self.history[-1] = (said, f"{answered} {more}")
        else:
            self.history.append((entry.get("text", ""), more))

    def tip(self, entry: dict, hold: bool = False) -> str | None:
        """After an exchange: very occasionally, something related he can do that hasn't been tried (guide.py).
        hold: it was no moment for one, whatever is going on here."""
        busy = (self.between and self.between.on) or (self.actions and self.actions.awaiting()) or (self.files and self.files.waiting()) or self.quizzing() or self._still_asking() \
            or (self.dictation and self.dictation.on) or self.at_chess() or (self.gaming and self.gaming.playing) or (self.focus and self.focus.current)
        tip = self.guide.after(entry, hold=hold or bool(busy) or corrections.quiet("tips"))
        if tip:
            self._added(tip, entry)
        return tip

    def cancel_pending(self) -> str | None:
        """Drop a waiting "Shall I send it?" (what to say), or None if nothing was waiting."""
        if self.record.question and self.actions and self.actions.pending is self.record.question:
            self.record._cancel()
            return "I left that alone."
        if self.between and self.between.here():  # "stop" or "that's all" typed, or a click (a spoken one goes straight there)
            return self.between.stop()
        if self.dictation and self.dictation.on:  # "stop" typed on the HUD (a spoken one never gets here)
            return self.dictation.stop()
        said = self.suggestions.decline() if self.suggestions else None
        if said:
            return said
        said = self.other.decline() if self.other else None
        if said:
            return said
        if self.actions and self.actions.awaiting():
            self.actions.trace = []
            parked = self.actions.pending.parked
            said = self.actions.answer_pending("cancel")
            if self.pipelines:
                self.pipelines.settle(self.actions.trace)
            if said or not parked:  # an email that only waits for "send it" isn't what is being stopped
                return said
        if self.plugins and self.plugins.asking_leave():
            return self.plugins.answer("no")
        said = self.repeats.decline() if self.repeats else None
        if said:
            return said
        said = self.habits.decline() if self.habits else None
        if said:
            return said
        self._asked_at = 0.0  # "never mind" to "Which Omar?"
        said = self.files.decline() if self.files else None
        if said:
            return said
        said = self.one_jobs.decline() if self.one_jobs else None
        if said:
            if self.vault_maker:
                self.vault_maker.decline()
                self.vault_maker._dropping = None
            return said
        said = (self.vault_maker.decline() if self.vault_maker else None) or (self.maker.decline() if self.maker else None)
        if said:
            if self.one_jobs:
                self.one_jobs.called_off("vault_maker")
            return said
        said = self.my_notes.decline() if self.my_notes else None
        if said:
            return said
        said = (self.circling.decline() if self.circling else None) or (self.showing.decline() if self.showing else None)
        if said:
            return said
        said = (self.council.pause() if self.council else None) or ((bout := self._bout()) and bout.pause())
        if said:
            return said
        said = self.quiz.pause() if self.quiz else None
        if said:
            self._ready_to_mark()
        elif self.lessons and self.lessons.on:  # "stop" or "that's all" typed (a spoken one goes straight there)
            said = self.lessons.stop()
        return said

    def stop_screen(self) -> bool:
        """Stop a job Jarvis is doing with the mouse and keyboard. False if there wasn't one."""
        screen = getattr(self.actions, "screen", None)
        there = bool(self.other and self.other.halt())  # or having the other computer do
        rest = getattr(getattr(self, "shown", None), "rest", None)
        listing = bool(rest and rest.stop())
        return (screen is not None and screen.stop()) or there or listing

    def _about_recording(self, text: str) -> Reply | None:
        waiting = self.actions.pending if self.actions and self.actions.awaiting() else None
        fresh = waiting is None and bool(self.history) and "your screen recording" in self.history.last().lower()
        said = self.recordings.handle(text, fresh)
        if not said:
            return None
        if self.actions and self.actions.pending is waiting:
            self.actions.moved_on()
        self.history.append((text, said))
        return Reply(text=said, spoken=clean_for_speech(said), decision=Decision("instant", "screen recording"), model="instant", details={"local": "recording"})

    def _about_clips(self, text: str) -> Reply | None:
        if not self.clips:
            return None
        waiting = self.actions.pending if self.actions and self.actions.awaiting() else None
        fresh = waiting is None and bool(self.history) and "clip" in self.history.last().lower()
        said = self.clips.handle(text, fresh)
        if not said:
            return None
        if self.actions and self.actions.pending is waiting:
            self.actions.moved_on()  # unless it has just asked something itself
        self.history.append((text, said))
        return Reply(text=said, spoken=clean_for_speech(said), decision=Decision("instant", "game clips"), model="instant", details={"local": "clip"})

    def _did(self, text: str, said: str, reason: str, kind: str) -> Reply:
        if kind == "confirmation" and any(s.get("private_bill") for s in self.actions.trace):
            return self._bill_reply(said, Decision(self.actions_route, reason))
        self.history.append((text, unkept(said) if kind == "ask_my_files" else said))
        if kind == "file" and self.files and self._ways_here():
            self.history.chose_file(self.files)
        if kind == "confirmation" and self.file_jobs and self.file_jobs.pdf_group and self.file_jobs.pdf_group == self.deeds.group:
            self._after_files = self.history[-1]
        self._keep_steps(text)
        route = self.actions_route if self.actions_route in self.cfg.routes else "instant"
        return Reply(text=said, spoken=clean_for_speech(said), decision=Decision(route, reason), model="instant",
                     details={"local": kind, "steps": list(getattr(self.actions, "trace", []))})

    # --- putting the computer right (fix_pc.py) ------------------------------
    def use_repairs(self, repairs):
        """What finds and fixes trouble with this computer (repairs.py), or None."""
        from .fix_pc import make_pc_fixer

        if self.actions:
            self.actions.repairs = repairs
        self.pc_fixer = make_pc_fixer(self.cfg, self) if self.actions else None

    def help_friends(self):
        """Friends help each other's computers, with those same checks and fixes (friend_help.py). Once the friends' link and use_repairs are there."""
        from .friend_help import make_friend_help

        self.friend_help = make_friend_help(self.friend_talk, self.actions and self.actions.repairs, lambda: not (self.away_speaker or self.on_schedule or self.perhaps_not_me or self.always_allow.standing_in or self.actions.last_moment.source == "computer"))

    def _about_broken(self, text: str) -> Reply | None:
        """ "My printer won't work", and "no, it still doesn't" after each thing that was tried."""
        said = self.pc_fixer.handle(text) if self.pc_fixer else None
        return self._did(text, said, "putting the computer right", "fix_pc") if said else None

    # --- IAs (ia.py) ---------------------------------------------------------
    def _about_ias(self, text: str, said: str, decision: Decision, model: str) -> Reply:
        spoken = clean_for_speech(said)
        self.history.append((text, spoken))
        return Reply(text=said, spoken=spoken, decision=decision, model=model, card=self.ias.card, details={"local": "ia"})

    def _sheet_decision(self, text):
        if self.spreadsheet and self.actions_route in self.cfg.routes and self.spreadsheet.wants(text):
            return Decision("spreadsheet", "your open Excel table", base=self.cfg.routes[self.actions_route])

    def _sheet_answer(self, text, decision):
        chosen = self.chosen(decision)

        def ask(prompt, schema):
            return self.services.ask(decision.base, chosen, prompt, sandbox="read-only", no_tools=True, personalize=False, output_schema=schema).text

        said = self.spreadsheet.handle(text, ask)
        self.history.append((text, "I checked the Excel request."))  # no cell contents in later prompts
        return Reply(text=said, spoken=clean_for_speech(said), decision=decision, model=chosen.model, details={"local": "spreadsheet"})

    def _ia_decision(self, text: str) -> Decision | None:
        return Decision("ia", "reading your IA", base=self.ias.route) if self.ias and self.ias.wanted(text) else None

    def _read_ia(self, text: str, decision: Decision) -> Reply:
        chosen = self.chosen(decision)
        used = [chosen.model]

        def ask(prompt: str, schema: dict) -> str:
            got = self.services.ask(decision.base, chosen, prompt, asked=decision.service, sandbox="read-only", output_schema=schema)
            used[0] = got.route.model
            return got.text

        said = self.ias.look(ask)
        return self._about_ias(text, said, decision, used[0])

    # --- quizzes (quiz.py) ---------------------------------------------------
    def quizzing(self) -> bool:
        """Whether a quiz question or a point in a debate is waiting: he gets longer to think, and to finish a sentence."""
        return bool(self.quiz and self.quiz.asking) or self.debating()

    def _mid_answer(self) -> bool:
        """The same, unless what was said is being done in the middle of it, as something else ("subtitles off" while practising Spanish)."""
        return self.quizzing() and not any(it and it.aside for it in (self.quiz, self.debate, self.coach and self.coach.questions, self.partner))

    def _can_review_cards(self):
        return self.flashcards and self.quiz and not self.noting() and not (self.dictation and self.dictation.on) and not self._mid_answer()

    def _card_decision(self, text):
        if not self._can_review_cards():
            return None
        if self.word_list and self.word_list.wants(text):
            return Decision("word_list", "making a word list", base=self.quiz.route)
        if self.flashcards.starts(text):
            return Decision("flashcards", "making flashcards", base=self.quiz.route)

    def _make_cards(self, text, decision):
        used = self.chosen(decision)

        def ask(prompt, schema):
            nonlocal used
            got = self.services.ask(decision.base, used, prompt, asked=decision.service, sandbox="read-only", no_tools=True, personalize=False, output_schema=schema)
            used = got.route
            return got.text

        said = (self.word_list if decision.route == "word_list" else self.flashcards).make(text, ask)
        return self._card_reply(text, said, decision, used.model)

    def _card_reply(self, text, said, decision, model):
        if self.actions:
            self.actions.moved_on()
        self.history.append((text, said))
        words = decision.route == "word_list"
        card = self.word_list.card if words else self.flashcards.card
        if not words or card and card.get("kind") == "flashcard":
            self.flashcards.last = self.history.last() if self.history else ""
        return Reply(said, clean_for_speech(said), decision, model, card=card, details={"local": "word_list" if words else "flashcards"})

    def _quiz_turn(self, text: str) -> bool:
        """False while something else Jarvis asked ("Shall I send it?") is what a reply would answer."""
        waiting = (self.actions and self.actions.awaiting() and not self.actions.pending.parked) or \
            (self.files and self.files.waiting())
        return self.quiz.starts(text) or not (waiting or self._still_asking())

    def _mock_decision(self, text):
        if self.mock_exam and self.quiz and (why := self.mock_exam.wants(text)) and not self.noting() and not (self.dictation and self.dictation.on):
            return Decision("mock_exam", why, base=self.quiz.route)

    def _mock_reply(self, text, decision):
        used = self.chosen(decision)

        def ask(prompt, schema, images=()):
            nonlocal used
            got = self.services.ask(decision.base, used, prompt, asked=decision.service, sandbox="read-only", no_tools=True, personalize=False,
                                    images=list(images), output_schema=schema)
            used = got.route
            return got.text

        said = self.mock_exam.answer(text, ask)
        self.history.append((text, said))
        return Reply(said, clean_for_speech(said), decision, used.model, card=self.mock_exam.card, details={"local": "mock_exam"})

    def _quiz_decision(self, text: str) -> Decision | None:
        why = self.quiz.wants(text) if self.quiz and self._quiz_turn(text) else ""
        if not why:
            return None
        return Decision("quiz", why, base=self.quiz.starting if why == "setting a quiz" else self.quiz.route)

    def _quizzed(self, text: str, said: str, decision: Decision, model: str) -> Reply:
        if self.actions:
            self.actions.moved_on()
        if self.files:
            self.files.moved_on()
        self._asked_at = 0.0
        if self.quiz.asking and self.debating():  # one or the other
            self._bout_on().pause()
        self._ready_to_mark()
        spoken = clean_for_speech(said)
        self.history.append((text, spoken))
        return Reply(text=said, spoken=spoken, decision=decision, model=model, card=self.quiz.card, details={"local": "quiz"}, board=self._on_the_way(self.palaces.asked(said)) if self.palaces else None)

    def _ready_to_mark(self):
        """Keep a Claude waiting while there are answers to mark, which saves its start-up time on each."""
        from .quiz import MARK_SCHEMA

        if hasattr(self.services.claude, "let_go"):
            self._marker = self._keep_one(self._marker, self.quiz.route, self.quiz.asking, MARK_SCHEMA)

    def _quiz_answer(self, text: str, decision: Decision) -> Reply:
        """Set the quiz or mark the answer. If it was something else, do that, then ask the question again."""
        chosen = self.chosen(decision)
        used = [chosen.model]

        def ask(prompt: str, schema: dict) -> str:
            got = self.services.ask(decision.base, chosen, prompt, asked=decision.service, sandbox="read-only", output_schema=schema)
            used[0] = got.route.model
            return got.text

        said = self.quiz.answer(text, ask)
        if said:
            return self._quizzed(text, said, decision, used[0])
        self.quiz.aside = True
        try:
            reply = self.instant(text) or self.answer(text, self.route(text))
        finally:
            self.quiz.aside = False
        return self._back_to_quiz(reply)

    def _back_to_quiz(self, reply: Reply) -> Reply:
        """After doing something else: the waiting question again (or back to the debate), unless he has just asked something of his own."""
        if not self.quizzing():
            return reply
        if self.between and self.between.on and self.partner and self.partner.on:
            self.partner.pause()  # he talks for two people now
            return reply
        asked = "?" in reply.spoken[-2:] or (self.actions and self.actions.awaiting()) or (self.files and self.files.waiting())
        if not reply.hand_over and not asked:
            back, card = (self._bout_on().back(), None) if self.debating() else (self.quiz.back(), self.quiz.card)
            reply = replace(reply, text=f"{reply.text} {back}", spoken=f"{reply.spoken} {back}", card=reply.card or card)
            if self.history:
                self.history[-1] = (self.history[-1][0], f"{self.history[-1][1]} {back}")
        return reply

    # --- chess (chess.py) ----------------------------------------------------
    def at_chess(self) -> bool:
        """In the middle of a game: he listens on for the next move."""
        return bool(self.chess and self.chess.at_it)

    def _for_chess(self, text: str) -> bool:
        """Whether `text` is a move, or something else about the game of chess that is going."""
        if not self.chess or (self.dictation and self.dictation.on) or self.noting() or (self.pipelines and (self.pipelines.match(text) or self.pipelines.teaching(text))):
            return False
        text = self.cast.clean(text)
        if self.quizzing() and not self.chess.starts(text):  # "e4" may be the answer
            return False
        return self.chess.wants(text, last=self._chess_last())

    def _chess_last(self) -> bool:
        """Whether the game was the last thing that was talked about, for what could also be about something else ("undo that")."""
        return bool(self.history) and self._chess_said == self.history.last()

    def _about_chess(self, text: str) -> Reply | None:
        if not self._for_chess(text):
            return None
        said = self.chess.handle(text, who=self.cast.who, last=self._chess_last())
        if not said:
            return None
        if self.actions:
            self.actions.moved_on()
            self.actions.trace = []
        if self.files:
            self.files.moved_on()
        self._asked_at = 0.0
        self.history.append((text, said))
        self._chess_said = said
        return Reply(text=said, spoken=said, decision=Decision("instant", "our game of chess"), model="instant", details={"local": "chess"})

    def _about_legion(self, text: str) -> Reply | None:
        """ "Send the legion to ...", "how's the legion doing?", "call them off" (legion.py)."""
        if not self.legion or (self.dictation and self.dictation.on) or self.noting() or self._mid_answer() or self.pipelines and (self.pipelines.match(text) or self.pipelines.teaching(text)):
            return None
        said = self.legion.handle(text, busy=bool(self.actions and self.actions.awaiting() and not self.actions.pending.parked) or bool(self.files and self.files.waiting()))
        if not said:
            return None
        if self.actions:
            self._after_job(said)
        self.history.append((text, said))
        return Reply(text=said, spoken=clean_for_speech(said), decision=Decision("instant", "the Iron Legion"), model="instant", card=self.legion.card, details={"local": "legion"})

    def _for_the_legion(self, text: str) -> Reply | None:
        """What he asked to send them to do, unless it is something for another part of him."""
        d = self.local_route(text)
        if d and d.route != "chat":
            self.legion._ready_until = 0.0
            return None
        if self.dictation and self.dictation.on or self.noting() or self._mid_answer() or self.actions and self.actions.awaiting() and not self.actions.pending.parked or self.files and self.files.waiting():
            return None
        said = self.legion.take(text)
        return self._did(text, said, "the Iron Legion", "legion") if said else None

    # --- the council (council.py) ---------------------------------------------
    def council_asks(self) -> bool:
        """Whether the chair has asked what they have to know first, or he has asked what a character is to be like."""
        return bool(self.council and self.council.waiting or self.legion and self.legion.waiting or self.maker_of_characters and self.maker_of_characters.waiting)

    def for_council(self, text: str) -> bool:
        """Whether this is for the council, or about when it sits. By name it is at any time, unless the words go into a document or a note."""
        c = self.council
        if not c or c.aside or self.on_schedule or (self.dictation and self.dictation.on) or self.noting() or (self.pipelines and (self.pipelines.match(text) or self.pipelines.teaching(text))):
            return False
        waiting = self.quizzing() or self._still_asking() or (self.actions and self.actions.awaiting() and not self.actions.pending.parked) or \
            (self.files and self.files.waiting()) or (self.other and self.other.asking()) or (self.plugins and self.plugins.asking_leave())
        return c.wants(text, plain=not waiting) or c.about_itself(text, plain=not waiting)

    def _council_decision(self, text: str) -> Decision | None:
        from .council import ROUTE, SITTING

        if not self.for_council(text):
            return None
        surely = self.council.asked(text) or self.council.waiting  # or the model may find it nothing for them, and "I'll put it to the council" would be wrong
        return Decision(ROUTE, SITTING, base=self.council.route if surely else replace(self.council.route, ack=[]))

    def _about_council(self, text: str) -> Reply | None:
        """What needs no model: "ask the council" with nothing to settle, or "only when I ask"."""
        said = self.council.handle(text)
        return self._did(text, said, "about the council", "council") if said else None

    def _sit(self, text: str, decision: Decision, on_text=None) -> Reply:
        """The three of them, on what was asked. If it is nothing for them, it is answered as usual."""
        used = [self.chosen(decision).model]

        def ask(prompt: str, route: Route) -> str:
            got = self.services.ask(route, self.chosen(decision), prompt, asked=decision.service, sandbox="read-only", on_text=on_text)
            used[0] = got.route.model
            self.services.answered = got.route.service
            return got.text

        got = self.council.answer(text, ask, self._for_the_council(text))
        if not got:
            self.council.aside = True
            try:
                return self.instant(text) or self.answer(text, self.route(text))
            finally:
                self.council.aside = False
        if self.actions:
            self.actions.moved_on()
            self.actions.trace = []
        if self.files:
            self.files.moved_on()
        self._asked_at = 0.0
        said = got.text()
        self.history.append((text, said))
        return Reply(text=said, spoken=said, decision=decision, model=used[0], card=self.council.card, board=got, details={"local": "council"})

    def _for_the_council(self, text: str) -> str:
        """What he knows that may bear on a decision."""
        about = [f"Live information: {facts}" if self.context and (facts := self.context()) else "", self.memory.about(text) if self.memory else "", self.trips.about() if self.trips else "",
                 self.selection.about() if self.selection else "", self.tongues.about()]
        return "\n\n".join(a for a in about if a)

    # --- a talk that is practised (presenting.py) ------------------------------
    def _for_coach(self, text: str) -> bool:
        """Whether `text` may be about practising a talk: "help me practise my presentation", or "I'm done" at the end of it."""
        c = self.coach
        if not c or (self.dictation and self.dictation.on) or self.noting() or (self.pipelines and (self.pipelines.match(text) or self.pipelines.teaching(text))):
            return False
        return c.on or not (self.quiz and self.quiz.asking)

    def _coached(self, text: str) -> Reply | None:
        there = not (self.on_schedule or self.away_speaker)
        said = f"Stop the screen recording before we practise, {self.cfg.raw.get('user_name', 'sir')}." if self.recordings.take and self.coach.asks(text) else self.coach.handle(text, there)
        if said is None:
            return None
        return self._from_coach(text, said, Decision("instant", "practising a talk"), "instant")

    def _from_coach(self, text: str, said: str, decision: Decision, model: str) -> Reply:
        if self.actions:
            self.actions.moved_on()
            self.actions.trace = []
        if self.files:
            self.files.moved_on()
        self._asked_at = 0.0
        if self.debate and self.debate.on and self.coach.questions.on:  # one or the other
            self.debate.pause()
        if self.partner and self.partner.on and (self.coach.on or self.coach.questions.on):
            self.partner.pause()
        spoken = clean_for_speech(said)
        self.history.append((text, spoken))
        self.coach.last = self.history[-1]
        if self.coach.on and self.aloud and self.aloud.on:
            self.aloud.pause()  # what he was reading out or playing would be in the talk
        return Reply(text=said, spoken=spoken, decision=decision, model=model, card=self.coach.card, details={"local": "presenting"})

    # --- a mind map (mind_map.py) ----------------------------------------------
    def _for_mind_map(self, text: str) -> bool:
        """Whether `text` may be about a mind map: "make a mind map while I talk", "put friction under method"."""
        m = self.mind_maps
        if not m or (self.dictation and self.dictation.on) or self.noting() or (self.pipelines and (self.pipelines.match(text) or self.pipelines.teaching(text))):
            return False
        return m.on or not (self._mid_answer() or self.actions and self.actions.awaiting() and not (m.asks(text) or m.wants(text)))

    def _mind_mapped(self, text: str) -> Reply | None:
        there, m = not (self.on_schedule or self.away_speaker), self.mind_maps
        said = f"Stop the screen recording before we make a mind map, {self.cfg.raw.get('user_name', 'sir')}." if self.recordings.take and m.asks(text) else m.handle(text, there)
        return None if said is None else self._from_mind_map(text, said, Decision("instant", "your mind map"), "instant")

    def _from_mind_map(self, text: str, said: str, decision: Decision, model: str) -> Reply:
        if self.actions:
            self.actions.moved_on()
            self.actions.trace = []
        if self.files:
            self.files.moved_on()
        self._asked_at = 0.0
        if self.mind_maps.on:  # what would be heard along with them
            if self.aloud and self.aloud.on:
                self.aloud.pause()
            for it in (self.debate, self.partner):
                if it and it.on:
                    it.pause()
        spoken = clean_for_speech(said)
        self.history.append((text, spoken))
        return Reply(text=said, spoken=spoken, decision=decision, model=model, card=self.mind_maps.card, details={"local": "mind_map"})

    def _mind_map_decision(self, text: str) -> Decision | None:
        why = self.mind_maps.wants(text) if self.mind_maps and self._for_mind_map(text) else ""
        return Decision("mind_map", why, base=self.mind_maps.route) if why else None

    def _draw_mind_map(self, text: str, decision: Decision) -> Reply:
        """He fills one in, or changes the one there is as they ask."""
        from .mind_map import SCHEMA

        used = [self.chosen(decision).model]

        def ask(prompt: str) -> str:
            got = self.services.ask(self.mind_maps.route, self.chosen(decision), prompt, asked=decision.service, sandbox="read-only", output_schema=SCHEMA)
            used[0] = got.route.model
            self.services.answered = got.route.service
            return got.text

        said = "\n".join(f"They said: {a}\nYou said: {b}" for a, b in [*self.history][-2:])
        return self._from_mind_map(text, self.mind_maps.make(text, decision.reason, ask, said), decision, used[0])

    def _review_decision(self, text: str) -> Decision | None:
        from .presenting import REVIEWING

        return Decision("presenting", REVIEWING, base=self.coach.route) if self.coach and self._for_coach(text) and self.coach.wants(text) else None

    def _review(self, text: str, decision: Decision) -> Reply:
        """How the talk went, and the first question on it."""
        used = [self.chosen(decision).model]

        def ask(prompt: str, route: Route, schema: dict) -> str:
            got = self.services.ask(route, self.chosen(decision), prompt, asked=decision.service, sandbox="read-only", output_schema=schema)
            used[0] = got.route.model
            self.services.answered = got.route.service
            return got.text

        return self._from_coach(text, self.coach.review(text, ask), decision, used[0])

    # --- debates (debate.py) -------------------------------------------------
    def _bout(self, text: str = ""):
        """The debate, the questions after a talk (presenting.py) or a language being practised (partner.py), which go like one. None if there is none of them."""
        it = None if self._only_siri() else self.partner
        if it and not it.aside and (it.on or it.asked_which() or text and it.takes(text) and (it.starts(text) or not (self._bout_on() or self.quiz and self.quiz.asking))):
            return it
        asks = self.coach.questions if self.coach else None
        if asks and not asks.aside and (asks.on or text and asks.on_hold and asks.resumes(text) and not (self.debate and self.debate.on)):
            return asks
        return self.debate

    def _only_siri(self) -> bool:
        """They asked in the car or on their watch, where Siri reads his answers and listens in English."""
        return bool(getattr(self.away_speaker, "driving", False) or getattr(self.away_speaker, "wrist", False))

    def _about_practising_there(self, text: str) -> Reply | None:
        """ "Practise Spanish with me" from the car or the watch. Begun there, it would have the computer listen for Spanish."""
        if not self.partner or not self._only_siri() or self.noting() or not self.partner.starts(text):
            return None
        return self._did(text, f"Siri only listens in your own language, {self.cfg.raw.get('user_name', 'sir')}. Ask me on your phone or at your computer, and we'll practise.", "practising a language", "partner")

    def _bout_on(self):
        """The one that is going on, also while something else is done in the middle of it."""
        return next((it for it in (self.partner, self.coach and self.coach.questions, self.debate) if it and it.on), None)

    def debating(self) -> bool:
        """Whether he has made a point, asked about a talk or said something in a language being practised, and is waiting for the answer to it."""
        return self._bout_on() is not None

    def _debate_turn(self, text: str) -> bool:
        """False while something else is what a reply would answer, or the words go into a document or a note."""
        bout = self._bout(text)
        if not bout or bout.aside or (self.dictation and self.dictation.on) or self.noting() or \
                (self.pipelines and (self.pipelines.match(text) or self.pipelines.teaching(text))):
            return False
        waiting = (self.actions and self.actions.awaiting() and not self.actions.pending.parked) or \
            (self.files and self.files.waiting()) or (self.other and self.other.asking())
        return bout.starts(text) or not (waiting or self._still_asking())

    def _debate_first(self, text: str) -> bool:
        """Whether it is so plainly for the debate that nothing else is to look for a request in it."""
        return (bout := self._bout(text)).is_point(text) or bout.starts(text)

    def _debate_decision(self, text: str) -> Decision | None:
        from .debate import WEIGHING
        from .presenting import ROUTE, SUMMING_UP

        bout = self._bout(text)
        why = bout.wants(text) if self._debate_turn(text) else ""
        if not why or self.quiz and self.quiz.starts(text):  # "quiz me" in the middle of one
            return None
        if bout is self.partner:
            return Decision("partner", why, base=bout.route)
        return Decision("debate" if bout is self.debate else ROUTE, why, base=bout.judging if why in (WEIGHING, SUMMING_UP) else bout.route)

    def _debating(self, text: str) -> Reply | None:
        """What needs no model: "let me think", "carry on with the debate", or a small job for the PC in the middle of one."""
        bout = self._bout(text)
        if bout.is_job(text):
            reply = self._as_an_aside(lambda: self._instant(text))
            return reply and self._back_to_quiz(reply)
        said = bout.handle(text, resume=not (self.quiz and self.quiz.on_hold))
        if bout is self.partner:
            return self._practised(text, said, Decision("partner", "practising a language"), "instant") if said else None
        return self._debated(text, said, Decision(bout.route.name, "part of the debate" if bout is self.debate else "part of your questions"), "instant") if said else None

    def _as_an_aside(self, do):
        """Do something as if there were no debate."""
        bout = self._bout()
        bout.aside = True
        try:
            return do()
        finally:
            bout.aside = False

    def _debated(self, text: str, said: str, decision: Decision, model: str) -> Reply:
        bout = self.debate if decision.route == "debate" else self.coach.questions
        if self.partner and self.partner.on and bout.on:  # one or the other
            self.partner.pause()
        if self.actions:
            self.actions.moved_on()
            self.actions.trace = []
        if self.files:
            self.files.moved_on()
        self._asked_at = 0.0
        if self.quiz and self.quiz.asking:  # one or the other
            self.quiz.pause()
            self._ready_to_mark()
        spoken = clean_for_speech(said)
        self.history.append((text, spoken))
        if bout is not self.debate:
            self.coach.last = self.history[-1]
        return Reply(text=said, spoken=spoken, decision=decision, model=model, card=bout.card, details={"local": "debate"} if bout is self.debate else {"local": "presenting"})

    # --- a language that is practised (partner.py) -----------------------------
    def _practised(self, text: str, said, decision: Decision, model: str) -> Reply:
        """said: a partner.Said, each line of it in its own voice."""
        if self.actions:
            self.actions.moved_on()
            self.actions.trace = []
        if self.files:
            self.files.moved_on()
        self._asked_at = 0.0
        for it in (self.debate, self.coach and self.coach.questions):  # one or the other
            if self.partner.on and it and it.on:
                it.pause()
        if self.partner.on and self.quiz and self.quiz.asking:
            self.quiz.pause()
            self._ready_to_mark()
        self.history.append((text, said.text))
        return Reply(text=said.text, spoken=said.text, decision=decision, model=model, card=said.card, board=said, details={"local": "partner"})

    def _practise(self, text: str, decision: Decision, on_text=None) -> Reply:
        """What he says next in the language. If it was something else, do that, then go back to it."""
        used = [self.chosen(decision).model]

        def ask(prompt: str, route: Route, schema=None) -> str:
            got = self.services.ask(route, self.chosen(decision), prompt, asked=decision.service, sandbox="read-only", on_text=on_text)
            used[0] = got.route.model
            self.services.answered = got.route.service
            return got.text

        said = self.partner.answer(text, ask)
        if said != "aside":
            return self._practised(text, said, decision, used[0])

        def do() -> Reply:
            asked = self.tongues.english(text)  # "abre Spotify", where he is spoken to in that language too
            return self.instant(asked) or self.answer(asked, self.route(asked))
        return self._back_to_quiz(self._as_an_aside(do))

    def _argue(self, text: str, decision: Decision, on_text=None) -> Reply:
        """His next point, or the verdict. If it was something else, do that, then go back to the debate."""
        used = [self.chosen(decision).model]

        def ask(prompt: str, route: Route, schema: dict | None) -> str:
            chosen = self.chosen(decision) if route is decision.base else self.services.choose(route, decision.service)[0]
            got = self.services.ask(route, chosen, prompt, asked=decision.service, sandbox="read-only",
                                    **({"output_schema": schema} if schema else {"on_text": on_text}))
            used[0] = got.route.model
            self.services.answered = got.route.service
            return got.text

        said = (self.debate if decision.route == "debate" else self.coach.questions).answer(text, ask)
        if said:
            return self._debated(text, said, decision, used[0])
        return self._back_to_quiz(self._as_an_aside(lambda: self.instant(text) or self.answer(text, self.route(text))))

    def _changing(self) -> bool:
        return bool(self.actions and self.actions.changing is not None and self.actions_route in self.cfg.routes)

    def _unlinked(self, text: str):
        """The action that says so, if `text` is about a Claude project and there is a link to none, else None."""
        from .actions import Action
        from .projects import MENTIONED_SECONDS, about_it, unlinked

        if self.projects is not None:
            return None
        if unlinked(text, self.cfg.raw.get("assistant_name", "Jarvis")) or \
                time.time() - self._unlinked_at < MENTIONED_SECONDS and about_it(text):
            self._unlinked_at = time.time()
            return Action("project_ask", text=text)
        return None

    def _own_version(self, text: str):
        """The action if `text` is about Jarvis's own version, else None."""
        if not getattr(self.actions, "updates", None) or self.actions_route not in self.cfg.routes:
            return None
        from .personality import normalize

        found = self.actions.version_question(text)
        if found is None and sign_in_request(text) and not self.actions.awaiting():
            # Recognise the account request here. Keep the original words for the approval check.
            found = self.actions.version_question("run your setup")
        if found is None and self.history and re.search(r'\bsay ["“]?run your setup', self.history[-1][1], re.I) and not self.actions.awaiting() and \
                time.monotonic() - self.history.at < THEN_SECONDS and _THEN_DO.fullmatch(normalize(text)):
            found = self.actions.version_question("run your setup")  # "okay, connect it then", when that is what he said would do it
        return found

    def actions_decision(self, text: str) -> Decision | None:
        """The actions route when the request is known to belong there, with no router call."""
        if not self.actions or self.actions_route not in self.cfg.routes:
            return None
        if self._changing():
            return Decision(self.actions_route, "changing what I was about to do")
        if self.actions.undone() and self._resumes(text):
            return Decision(self.actions_route, "finishing what you asked for")
        if not self.quizzing() and (any(x.for_a_model(text) and self._may_answer(x) for x in self._theirs()) or self.errands and self.errands.for_a_model(text, **self._how_heard()) and self._may_answer(self.errands)):
            return Decision(self.actions_route, "answering a job's question")
        if self.projects and self.projects.understand(text):
            return Decision(self.actions_route, "one of your Claude projects")
        if self._unlinked(text):
            return Decision(self.actions_route, "a Claude project I'm not linked to")
        if self._bill_reminder(text):
            return Decision(self.actions_route, "a reminder to pay you back")
        if self._group_job(text):
            return Decision(self.actions_route, "your group project")
        school = self.actions.school_question(text)
        if school and not self.actions.at_once(school):  # else it's instant
            return Decision(self.actions_route, "handing in your work" if school.tool == "hand_in" else "your school site")
        asked = self.actions.health_question(text)
        if asked and asked.target == "speed":
            return Decision(self.actions_route, "testing your internet")
        if self.actions.messages:
            from .messages import about_message

            if about_message((self._for_when(text) or (text,))[0]):
                return Decision(self.actions_route, "a message to someone")
        asked = self._reads_chats(text)
        if asked:
            return Decision(self.actions_route, {"message": "a message to someone", "whatsapp_alerts": "your WhatsApp heads-ups", "reply_owed": "who needs a reply", "reply_ideas": "what to say back", "inbox_sort": "your inbox", "person_brief": "someone you know", "find_time": "a time for everyone", "get_answer": "an answer from someone", "busy_replies": "answering for you", "hands_free": "who can talk to me"}.get(asked.tool, "reading your WhatsApp"))
        if self.pipelines:
            if self.pipelines.teaching(text):
                return Decision(self.actions_route, "learning a pipeline")
            found = self.pipelines.match(text)
            if found:
                return Decision(self.actions_route, f"pipeline: {found[0].name}")
        if self._corrected(text) and self.actions.would(text):
            return Decision(self.actions_route, "done the way you asked for")
        if self.plugins and self.plugins.about_app(text):
            return Decision(self.actions_route, "one of your connected apps")
        if self.on_watch and self.on_watch.wants(text):
            return Decision(self.actions_route, "a window to watch")
        if self.errands and alone(text):
            return Decision(self.actions_route, "something to do while you're away")
        if self.deals and self.deals.vague(text):
            return Decision(self.actions_route, "something to find for less")
        if self.research and self.research.vague(text):
            return Decision(self.actions_route, "something to look into")
        if self._about_windows(text):
            return Decision(self.actions_route, "setting up your windows")
        if self.projects and self.projects.about(text):
            return Decision(self.actions_route, "mentions one of your Claude projects")
        return None

    def overheard(self, text: str) -> str:
        """Of what was heard in the seconds after an answer, without his name: "no" if it was for him, "yes" if it plainly was
        for someone else, "maybe" if the model that answers it should tell."""
        asked = self.history.last().rstrip().endswith("?") if self.history else False
        if asked or self._for_chess(text) or self.quizzing() or self.noting() or self._changing() or self._still_asking() or (self.actions and self.actions.awaiting()) or \
                (self.other and self.other.asking()) or (self.lessons and self.lessons.on) or self.answers_question(text):
            return "no"
        if to_someone_else(text, self.notes.names() if self.notes else (), self.history.last() if self.history else ""):
            return "yes"
        return "no" if self.for_heads_up(text) else "maybe"

    def _for_when(self, text: str) -> tuple | None:
        """A request to write to someone, without the time it is to go at, and that time (later.py)."""
        from .later import split_when

        return split_when(text, self.later.now()) if self.later else None

    def _message(self, text: str):
        """The action for a message given word for word, or None."""
        from .messages import understand

        if not self.actions.messages:
            return None
        rest, at = self._for_when(text) or (text, None)
        a = understand(rest)
        if a and at:
            a.subject = at.isoformat()
        return a

    def _whom_they_mean(self, text: str):
        """The action for "when I say Omar, I mean Omar Haddad" and "forget which Omar I mean" (right_name.py), or None."""
        return self.actions.messages.meaning(text) if self.actions and self.actions.messages else None

    def for_heads_up(self, text: str) -> bool:
        """Whether `text`, heard straight after he said who wrote or emailed, is about that and not said to someone in the room."""
        return bool(self._reads_chats(text) or (self.week and self.week.answers(text)) or (self.replays and self.replays.answers(text, self.history.last() if self.history else "")) or (self.pages and self.pages.for_me(text)) or (self.showing and self.showing.for_me(text)) or (self.actions and self.actions.about_told_mail(text)) or self.command(text) or re.search(r"\bjarvis\b", text, re.I))

    def answers_question(self, text: str) -> bool:
        """Whether `text`, heard straight after a repeating job or the other computer asked something, answers it, and wasn't said to someone in the room."""
        from .actions.runner import confirm_reply
        from .later import sending_at

        if self.show_first and self.show_first.answers(text):
            return True
        p = self.actions.pending if self.actions and self.actions.awaiting() else None
        if any(it and it.answers(text) for it in (self.tab_cleaner, self.clean_slate, self.privacy, self.what_heard, self.move_to_other)) or self.wifi and self.wifi.answers(text):
            return True
        if any(x.for_me(text) and self._may_answer(x) for x in self._theirs()):
            return True
        if self.always_allow.answers(text) or self.friend_talk and self.friend_talk.answers(text) or self.other and self.other.answers(text) or self.room and self.room.answers(text):
            return True
        return bool(self.repeats and self.repeats.answers(text) or self.habits and self.habits.answers(text) or self.update_reminders and self.update_reminders.answers(text) or p and not p.parked and (confirm_reply(text, p.sending, p.question, p.lightly) or self.actions._changes_it(text) or p.keep and self.later and sending_at(text, self.later.now())))

    def _reads_chats(self, text: str):
        """The action for "what did Abbas say?", "tell me when he replies" and the like (see chats.py), or None."""
        if not self.actions:
            return None
        chats = self.actions.messages.chats if self.actions.messages else None
        return self._busy_asked(text) or self._hands_free_asked(text) or self._about_gathering(text) or self._about_replies(text) or self._about_inbox(text) or self._about_people(text) or (chats.asked(text) if chats else None)

    def _busy_asked(self, text: str):
        """The action for "answer Omar for me when I'm gaming" (see busy_replies.py), or None."""
        busy = self.actions.busy if self.actions else None
        return busy.asked(text) if busy and not self.quizzing() else None

    def _use_busy_replies(self, busy):
        hands = self.actions
        busy.game = lambda: bool(self.gaming and self.gaming.playing)
        busy.study = lambda: bool(self.focus and self.focus.phase == "work" and self.focus.current["left"] is None)
        busy.here = lambda: not (self.away_speaker or self.on_schedule or self.perhaps_not_me or hands.last_moment.source == "computer")
        busy.theirs = lambda: not self.always_allow.standing_in

    def _about_busy(self, text: str) -> Reply | None:
        """ "I'm busy until 8", "who did you answer?", "stop answering Omar for me" (busy_replies.py)."""
        busy = self.actions.busy if self.actions else None
        if not busy or self.quizzing() or self.noting() or self.pipelines and (self.pipelines.match(text) or self.pipelines.teaching(text)):
            return None
        said = busy.handle(text)
        if said is None:
            return None
        self.actions.moved_on()
        self.actions.trace = []
        return self._did(text, said, "answering for you", "busy_replies")

    def _hands_free_asked(self, text: str):
        """The action for "hands-free for Abbas" (hands_free.py), or None."""
        hands = self.actions.hands_free if self.actions else None
        return hands.asked(text) if hands and not self.quizzing() else None

    def _use_hands_free(self, hands):
        """What it may use. The models get no tools, or the web alone, and nothing that is known of the user."""
        from . import closed_box

        given = self.cfg.raw.get("hands_free") or {}
        chosen = {**closed_box.MODELS, **{k: given[k] for k in ("model", "effort", "claude", "prefer") if k in given}}
        quick = {**chosen, "effort": "low", "claude": {**chosen["claude"], "effort": "low"}}

        def roomy(section):
            """That section, on the other plan while the one it prefers is nearly used up and the other isn't."""
            c = section["claude"]
            route = Route("hands_free", "", section["model"], section["effort"], claude_model=c["model"], claude_effort=c["effort"], prefer=section["prefer"])
            there = {s: self.services.used(s, r.model) for s, r in self.services.options(route).items() if not self.services.resting(r)}
            first, other = (CLAUDE, CHATGPT) if section["prefer"] != "chatgpt" else (CHATGPT, CLAUDE)
            return {**section, "prefer": other.lower()} if there.get(first, 100) >= 80 > there.get(other, 100) else section

        def spent():
            section = roomy(chosen)
            route = Route("hands_free", "", section["model"], section["effort"], claude_model=section["claude"]["model"], claude_effort=section["claude"]["effort"], prefer=section["prefer"])
            now = self.services.choose(route)[0]
            return self.services.used(now.service, now.model) >= 97

        def without_tools(section):
            return lambda prompt, schema, pictures=(): self.services.ask_fn(roomy(section), "hands_free")(prompt, model=section["model"], effort=section["effort"], sandbox="read-only", no_tools=True, personalize=False, output_schema=schema,
                                                           **({"images": [str(p) for p in pictures]} if pictures else {}))

        def web(prompt, **kw):
            return self.services.ask_fn(roomy(closed_box.WEB), "hands_free")(prompt, **kw)
        hands.think = without_tools(quick)
        hands.search = lambda prompt: web(prompt, model=closed_box.WEB["model"], effort=closed_box.WEB["effort"], sandbox="read-only", only_web=True, personalize=False)
        hands.box = closed_box.ClosedBox(without_tools(chosen), hands.search)
        hands.spent = spent
        hands.here = lambda: not (self.away_speaker or self.on_schedule or self.perhaps_not_me or self.actions.last_moment.source == "computer")
        hands.theirs = lambda: not self.always_allow.standing_in
        hands.sure = lambda: not (self.on_schedule or self.perhaps_not_me or self.actions.last_moment.source == "computer")
        hands.find_files = self._file_for_a_friend
        hands.is_free = lambda at, minutes: self.friend_talk._is_free(at, minutes) if self.friend_talk else None
        hands.stage = lambda: self.stage
        hands.seen = lambda: bool(self.stage) and not (self.stage.presenting or self.stage.shared or self.actions._locked() or self._from_elsewhere())
        hands.skill = (lambda task, folder, on_start: self.skills.run((), task, folder, on_start=on_start)) if self.skills else None
        hands.opener = getattr(getattr(self.actions, "pc", None), "_start", None)

    def _file_for_a_friend(self, name: str) -> list:
        """The user's files that go by a name somebody else gave. Only from the index: that name is never taken for a place on the disk or the network."""
        from datetime import datetime
        from pathlib import Path

        from .files import parse
        from .making.sources import KINDS

        if not self.files or re.search(r"[\\/:~;%$]", name):
            return []
        want = parse(re.sub(r"^(?:his|her|their|my|the) ", "", name), datetime.now(), told=True)
        if want is None or want.kind == "folder" or not want.words:
            return []
        return [f.path for f in self.files.matching(want) if not f.folder and Path(f.path).suffix.lower() in KINDS]

    def _about_hands_free(self, text: str) -> Reply | None:
        """ "What did Abbas ask?", "pause hands-free", "stop hands-free for Abbas" (hands_free.py)."""
        hands = self.actions.hands_free if self.actions else None
        if not hands or self.quizzing() or self.noting() or self.pipelines and (self.pipelines.match(text) or self.pipelines.teaching(text)):
            return None
        before = self.actions.pending
        said = hands.handle(text)
        if said is None:
            return None
        if self.actions.pending is before:  # else it is a question of his own, which waits for their yes
            self.actions.moved_on()
        self.actions.trace = []
        return self._did(text, said, "hands-free", "hands_free")

    def _can_ask_group(self):
        return not (self.on_schedule or self.perhaps_not_me or self.always_allow.standing_in or self.actions.last_moment.source == "computer")

    def _about_gathering(self, text: str):
        """The action for "find a time for padel with Omar and Sara" and "any news on padel?" (see gather.py), or for "ask Omar if he has the notes, and chase him" (get_answer.py), or None."""
        gather = getattr(self.actions, "gather", None)
        if self.quizzing():
            return None
        answers = getattr(self.actions, "answers", None)
        return (gather.asked(text) if gather else None) or (answers.asked(text) if answers else None)

    def _about_replies(self, text: str):
        """The action for "who needs a reply?" and "what should I say back?" (see replies.py), or None."""
        return self.actions.replies.asked(text) if self.actions and self.actions.replies and not self.quizzing() else None

    def _about_people(self, text: str):
        """The action for "what do I need to know before I see Omar?" and "what did I promise Omar?" (see people.py), or None."""
        return self.actions.people.asked(text) if self.actions and self.actions.people and not self.quizzing() else None

    def _about_inbox(self, text: str):
        """The action for "sort my inbox" (see inbox.py), or None."""
        return self.inbox.asked(text) if self.inbox and not self.quizzing() else None

    @staticmethod
    def _resumes(text: str) -> bool:
        from .actions.runner import RESUME
        from .personality import normalize

        return bool(RESUME.fullmatch(re.sub(r" (please|sir)$", "", normalize(text))))

    def _still_asking(self) -> Decision | None:
        """The actions route when Jarvis has just asked something he needs for a job there
        ("Which Omar?"), so the answer goes to the model that can finish it."""
        if self._asked_at and time.time() - self._asked_at < ASKED_SECONDS and self.actions:
            return Decision(self.actions_route, "answering my question")
        return None

    # --- a photo from the phone (photo.py) ---------------------------------------
    def _past_the_camera(self, text: str) -> bool:
        """Whether `text` is not about what the open camera sees: it is to be closed, or two people are to talk through him."""
        return bool(self.photos and self.photos.live and (self.vision and self.vision.closes(text) or self._glasses(text) or self.cast.wants(text) or self.between and self.between.asked(text)))

    def _results_reply(self, said):
        self.history.append(("(lab readings)", said))
        return Reply(said, said, Decision("instant", "your lab readings"), "instant", card=self.lab_results.card,
                     details={"local": "lab_results"})

    def _photo_decision(self, text: str, surely: bool = False) -> Decision | None:
        """The route for what is asked about the photo that has come from the phone."""
        from .paper_scan import SCAN

        if self._past_the_camera(text):
            return None
        if self._to_scan(text):
            return Decision("photo", SCAN, base=self.paper_scans.route)
        if self.handwriting and not self.quizzing() and not (self.photos.live and self.vision):
            if self.lab_results and self.lab_results.wants_photo(text):
                from .lab_results import PHOTO

                route = self.handwriting.route
                if "haiku" in route.claude_model.lower():
                    route = replace(route, claude_model="opus")
                return Decision("photo", PHOTO, base=route)
            why = self.handwriting.wants(text, self.photos.new, bool(self.photos.count) and self.photos.there(), self.history.last() if self.history else "")
            if why:  # before a paper being marked, which takes "these pages" for its own
                from .handwriting import ACK_CHANGE, TYPE

                route = self.handwriting.route
                return Decision("photo", why, base=route if why == TYPE else replace(route, ack=ACK_CHANGE))
        marking = self.past_papers.wants(text) if self.past_papers and not self.quizzing() and not (self.photos.live and self.vision) else ""  # a paper is marked from photos, not from the open camera
        if marking:
            from .past_papers import ACK_MORE, MARK

            route = self.past_papers.route
            return Decision("photo", marking, base=route if marking == MARK else replace(route, ack=ACK_MORE))
        why = self.photos.wants(text, self.history, surely) if self.photos else ""
        if not why:
            return None
        from .photo import ASK, diary_route

        return Decision("photo", why, base=self.photos.route if why == ASK else diary_route(self.photos.route))

    def _to_photo(self, text: str) -> None:
        """Leave it to a model, which takes a look (see _from_photo)."""
        if self.actions:
            self.actions.moved_on()
            self.actions.trace, self.actions.heard, self.actions.changing = [], text, None

    def _from_photo(self, text: str, decision: Decision, on_text) -> Reply:
        """Answer from the photo, or offer to put the dates in it in the calendar."""
        from .actions import ActionError
        from .handwriting import CHANGE as REDO, TYPE
        from .paper_scan import SCAN
        from .lab_results import PHOTO
        from .photo import ASK, CHANGE, DIARY, EVENTS, PAPER, Newer, about_photo, quick, split_marks
        from .vision import Tags, about_question, without_tags
        from . import small_print

        live = self.photos.live and self.vision
        if live:
            self._names_in = self.tongues.current.language if self.tongues.current else ""
        tell = live and self.vision.tell or (lambda line: None)
        if self.past_papers and self.photos.new and decision.reason.startswith((ASK, DIARY, TYPE, SCAN)):
            self.past_papers.drop()  # it is about something else now
        try:
            if decision.reason.startswith(SCAN):
                return self._scanned_paper(text, decision)
            if decision.reason == PHOTO:
                said, got = self.lab_results.photo(text, decision)
                reply = self._results_reply(said)
                return replace(reply, model=got.route.model, decision=decision, details={**reply.details, **_who(got)})
            if decision.reason.startswith((TYPE, REDO)):
                return self._typed_notes(text, decision)
            if decision.reason.startswith((DIARY, CHANGE)):
                return self._dates_from_photo(text, decision)
            if not decision.reason.startswith(ASK):
                return self._marked_paper(text, decision)
            if self.ask_page and small_print.wanted(text):
                with self.photos.shots() as shots:
                    said, card, marks = self.photos.unless_newer(lambda _: small_print.photos(self.ask_page.ask, shots))
                self.photos.answered(text, marks if len(shots) == 1 else [])
                self.history.append((text, said))
                return Reply(text=said, spoken=said, decision=decision, model="instant", card=card, details={"local": "small_print"})
            marked = self.past_papers.about() if self.past_papers else ""
            route, chosen = decision.base, self.chosen(decision)
            if quick(text) and not live:
                route, chosen = replace(route, effort="low", claude_effort="low"), replace(chosen, effort="low")
            if not live:
                self.photos.tell({"doing": f"Looking at your photo{'s' * (self.photos.count > 1)} with {'Claude' if chosen.service == CLAUDE else 'ChatGPT'}"})
            with self.photos.shots() as shots:
                several = len(shots) > 1
                prompt = "\n\n".join(x for x in (self.build_prompt(text), about_photo(text, several, bool(self.past_papers) and not live) + (f"\n{about_question()}" if live else ""), marked) if x)
                got = self.photos.unless_newer(lambda relay: self.services.ask(route, chosen, prompt, asked=decision.service, sandbox="read-only", images=shots, on_text=relay),
                                               on_text if self.can_stream(decision) else None)
            self.settle()
            self.services.answered = got.route.service
            if EVENTS.search(got.text):
                return self._dates_from_photo(text, decision)
            if PAPER.search(got.text) and self.past_papers and not live:
                from .past_papers import MARK

                return self._marked_paper(text, Decision("photo", MARK, base=self.past_papers.route, service=decision.service))
        except ActionError as e:
            return Reply(text=str(e), spoken=str(e), decision=decision, model="instant", details={"local": "photo"})
        except Newer:
            said = "I've left that one, for the photo you sent after it."
            return Reply(text=said, spoken=said, decision=decision, model="instant", details={"local": "photo"})
        except Exception:
            self.photos.once_more()  # so "try again" still has it
            raise
        if self.actions and self.actions_route in self.cfg.routes and HAND_OVER.search(got.text):
            return Reply(text="", spoken="", decision=decision, model=got.route.model, raw=got.text, hand_over=True)
        Tags(tell).feed(got.text)
        raw, marks = split_marks(without_tags(got.text))
        said, card = split_card(raw)
        spoken = clean_for_speech(said)
        self.photos.answered(text, [] if several else marks)
        if self.sketches:
            self.sketches.asked_about(text, self.photos)
        if card:
            card["private"] = True  # kept off the lock screen
        self.history.append((text, spoken))
        return Reply(text=said, spoken=spoken, decision=decision, model=got.route.model, card=card, raw=raw, details=_who(got))

    # --- photos of paper as a clean PDF (paper_scan.py) ---------------------------
    def _to_scan(self, text: str) -> bool:
        """Whether the photos from the phone are to become a PDF."""
        if not self.paper_scans or not self.photos or self.quizzing() or self.photos.live and self.vision:
            return False
        last = self.history.last() if self.history else ""
        if self.photos.new and self.handwriting and self.handwriting.asked == last and self.paper_scans.asked != last and self.handwriting.wants(text, True, False, last):
            return False  # "here's the next page" is for the notes he has just typed up
        there = bool(self.photos.count) and self.photos.there()
        return bool(self.paper_scans.wants(text, self.photos.new, there, there and bool(self.history) and self.photos.up(self.history[-1][0]), last))

    def _folder_called(self, name: str) -> Path | None:
        """The user's own folder of that name, if there is just the one."""
        from .actions import ActionError

        try:
            return self.file_jobs._folder(name) if self.file_jobs and self.file_jobs.files else None
        except ActionError:
            return None

    def _scanned_paper(self, text: str, decision: Decision) -> Reply:
        """Make clean pages of the photos, and ask before the PDF is saved anywhere."""
        from . import working_on

        used = []

        def look(pictures: list, prompt: str, schema: dict) -> str:
            with tempfile.TemporaryDirectory(prefix="jarvis-look-") as tmp:
                shots = [Path(tmp) / f"page {n}.jpg" for n in range(1, len(pictures) + 1)]
                for shot, jpeg in zip(shots, pictures):
                    shot.write_bytes(jpeg)
                try:
                    used.append(self.services.ask(decision.base, self.chosen(decision), prompt, asked=decision.service, sandbox="read-only", no_tools=True, personalize=False, images=shots, output_schema=schema))
                except CodexError as e:
                    if working_on.left():
                        raise
                    print(f"(nobody could name that scan: {e})")
                    return ""
            return used[-1].text

        self.photos.tell({"doing": f"Straightening your page{'s' * (self.photos.count > 1)}"})
        with self.photos.shots() as shots:
            photos = [p.read_bytes() for p in shots]
        self.paper_scans.scan(photos, text, self.history.last() if self.history else "", look)
        self.photos.answered(text)
        reply = self._ask_about_paper(text)
        if used:
            self.services.answered = used[-1].route.service
            reply.model, reply.details = used[-1].route.model, {**reply.details, **_who(used[-1])}
        return reply

    def _ask_about_paper(self, text: str, first: str = "") -> Reply:
        """Put the pages up and ask before they are saved. first: what he has to say before that, in place of what they are."""
        from .paper_scan import ASK_SECONDS

        paper = self.paper_scans
        draft = paper.held()
        folder = paper.place(draft)

        def save() -> str:
            to = paper.save(folder, draft)
            said = paper.saved(to)
            if self.file_jobs:
                from .file_jobs import _Job

                return self.file_jobs._made([to], "saved a scan as a PDF", _Job("pdf"), said)
            self.deeds.finished("saved a scan as a PDF", [to], self.deeds.group)
            return said

        asks = paper.question(draft, first)
        if self.actions:
            self.actions.moved_on()
            self.actions._ask(asks, save, themselves=True)
            self.actions.bind_message()
            paper.pending = self.actions.pending
            self.actions.pending.expires = time.time() + ASK_SECONDS
            self.actions.pending.refused = lambda: f"I haven't saved it, {paper.user}. I'll hold on to it for half an hour, if you say save the scan."
        reply = self._did(text, asks, "scanning your paper", "paper_scan")
        paper.asked = self.history.last()
        reply.card = paper.card(draft)
        return reply

    def _about_paper_scan(self, text: str) -> Reply | None:
        """ "Call it water bill", "turn page 2 round", "save the scan", and how to have paper scanned."""
        if not self.paper_scans or self.quizzing() or self.noting() or (self.dictation and self.dictation.on):
            return None
        last = self.history.last() if self.history else ""
        if self.photos and self.photos.count and self._to_scan(text):
            return None  # for _photo_decision, as there are photos to go by
        said = self.paper_scans.handle(text, last)
        if not said:
            return None
        if said == "yes" and self.actions and self.actions.awaiting() and (pending := self.actions.pending) is self.paper_scans.pending:
            return self._did(text, self._agree(pending), "answered your question", "confirmation")
        if said in ("ask", "yes"):
            return self._ask_about_paper(text)
        if self.paper_scans.held() and last == self.paper_scans.asked:
            return self._ask_about_paper(text, said)  # "There are 2 pages, sir." doesn't answer the question
        if self.actions:
            self.actions.moved_on()
            self.actions.trace = []
        return self._did(text, said, "scanning your paper", "paper_scan")

    def _typed_notes(self, text: str, decision: Decision) -> Reply:
        """Type up the handwriting in the photos (handwriting.py), or change what was typed, and ask where it may go."""
        from .handwriting import CHANGE, SCHEMA, about, more_pages, read

        notes, change = self.handwriting, decision.reason.startswith(CHANGE)
        before = notes.held() if change or more_pages(text) else None

        def look(shots: list) -> tuple:
            pages = [p.read_bytes() for p in shots]
            got = self.services.ask(decision.base, self.chosen(decision), about(text, before, change), asked=decision.service, sandbox="read-only", images=shots, output_schema=SCHEMA)
            return got, read(got.text, pages, before, change)

        if change and not self.photos.count:  # the photos have gone, but the typing is still here
            got, (draft, why) = look([])
        else:
            with self.photos.shots() as shots:
                got, (draft, why) = look(shots)
        self.services.answered = got.route.service
        self.photos.answered(text)
        if draft:
            notes.keep(draft)
            reply = self._ask_about_notes(text)
        else:
            reply = self._did(text, why or f"I couldn't make writing out of that, {notes.user}. Try a closer, sharper photo.", "typing up your notes", "handwriting")
        reply.model, reply.details = got.route.model, {**reply.details, **_who(got)}
        return reply

    def _ask_about_notes(self, text: str) -> Reply:
        """Put the typed note up and ask before it is saved anywhere."""
        from .handwriting import ASK_SECONDS

        notes = self.handwriting
        draft = notes.held()

        def save() -> str:
            said, did = notes.save()
            self.deeds.finished("saved your typed notes", notes.saved_files, self.deeds.group)
            return said

        asks = notes.question(draft)
        if self.actions:
            self.actions.moved_on()
            self.actions._ask(asks, save, themselves=True)
            self.actions.pending.expires = time.time() + ASK_SECONDS
            self.actions.pending.refused = lambda: f"I haven't saved it, {notes.user}. I'll hold on to the typing for half an hour, if you say save those notes."
        reply = self._did(text, asks, "typing up your notes", "handwriting")
        notes.asked = asks  # as it is in the history
        reply.card = notes.card(draft)
        return reply

    def _about_handwriting(self, text: str) -> Reply | None:
        """ "Put it in Maths instead", "keep it to myself", "save those notes", and how to have notes typed up."""
        if not self.handwriting or self.quizzing() or self.noting() or (self.dictation and self.dictation.on):
            return None
        said = self.handwriting.handle(text, self.history.last() if self.history else "")
        if not said:
            return None
        if said == "ask":
            return self._ask_about_notes(text)
        if self.actions:
            self.actions.moved_on()
            self.actions.trace = []
        return self._did(text, self.handwriting.how(), "typing up your notes", "handwriting")

    def _marked_paper(self, text: str, decision: Decision) -> Reply:
        """Mark the past paper in the photos, or say what is missing (past_papers.py)."""
        papers, used = self.past_papers, [self.chosen(decision)]

        def ask(prompt: str, schema: dict, pictures: list) -> str:
            got = self.services.ask(decision.base, used[0], prompt, asked=decision.service, sandbox="read-only", images=pictures, output_schema=schema)
            self.services.answered, used[0] = got.route.service, got.route
            return got.text

        papers.offer = self.quiz.offer if self.quiz else lambda paper: False
        said = papers.answer(text, decision.reason.partition(";")[0], ask)
        self.photos.answered(text, papers.rings)
        if self.exam_season and papers.paper and papers.paper.kept_as and (shift := self.exam_season.after_paper()):
            from .quiz import OFFER

            said = f"{said.removesuffix(OFFER).rstrip()} {shift}{f' {OFFER}' if said.endswith(OFFER) else ''}"  # a "yes" is for the offer, so that comes last
        spoken = clean_for_speech(said)
        self.history.append((text, spoken))
        return Reply(text=said, spoken=spoken, decision=decision, model=used[0].model, card=papers.card, details={"local": "past_papers"})

    def _about_past_papers(self, text: str) -> Reply | None:
        """ "Mark my past paper" with no photo there yet, "how are my past papers going?"."""
        if not self.past_papers or self.quizzing() or self.noting() or (self.pipelines and (self.pipelines.match(text) or self.pipelines.teaching(text))):
            return None
        said = self.past_papers.handle(text)
        if not said:
            return None
        if self.actions:
            self.actions.moved_on()
            self.actions.trace = []
        self.history.append((text, said))
        return Reply(text=said, spoken=clean_for_speech(said), decision=Decision("instant", "your past papers"), model="instant", card=self.past_papers.card, details={"local": "past_papers"})

    def _about_exam_season(self, text: str) -> Reply | None:
        """ "Plan my exam season", "what should I revise today?" (exam_season.py)."""
        if not self.exam_season or self._mid_answer() or self.noting() or (self.pipelines and (self.pipelines.match(text) or self.pipelines.teaching(text))):
            return None
        said = self.exam_season.handle(text)
        if not said:
            return None
        if self.actions:
            self.actions.moved_on()
            self.actions.trace = []
        spoken = clean_for_speech(said)
        self.history.append((text, spoken))
        return Reply(text=said, spoken=spoken, decision=Decision("instant", "your revision plan"), model="instant", card=self.exam_season.card, details={"local": "exam_season"})

    def _group_job(self, text: str):
        """The action for "split the work" and "remind Omar about the slides", in a group project (group_projects.py), or None."""
        if not self.group_projects or not self.actions or self.actions_route not in self.cfg.routes or self._mid_answer() or self.noting() or (self.pipelines and (self.pipelines.match(text) or self.pipelines.teaching(text))):
            return None
        return self.group_projects.asked(text)

    def _bill_reminder(self, text: str):
        """The action for "remind Omar to pay me back" (bills.py), or None. Finding someone to write to takes a while, so he says something first (see _act)."""
        if not self.bills or not self.actions or self.actions_route not in self.cfg.routes or self._not_for_bills(text):
            return None
        return self.bills.asked(text)

    def _not_for_bills(self, text: str) -> bool:
        return bool(self.dictation and self.dictation.on or self._mid_answer() or self.noting() or self.pipelines and (self.pipelines.match(text) or self.pipelines.teaching(text)))

    def _about_bills(self, text: str) -> Reply | None:
        """ "I paid 40 for dinner with Omar and Sara", "who owes me?", "Omar paid me back" (bills.py)."""
        if not self.bills or self._not_for_bills(text):
            return None
        pending = self.actions and self.actions.pending
        said = self.bills.handle(text)
        if not said:
            return None
        if self.actions:
            if self.actions.pending is pending:
                self.actions.moved_on()
            self.actions.trace = []
        return self._bill_reply(said, Decision("instant", "money between you and your friends"), card=self.bills.card)

    def _bill_reply(self, said, decision, model="instant", card=None):
        """Read the figures once, without feeding them back to the planner or log."""
        end = " Shall I send it?"
        said = unkept(said[:-len(end)]) + end if said.endswith(end) else unkept(said)
        spoken = clean_for_speech(said)
        self.history.append((self.bills.PRIVATE, spoken))
        details = {"local": "bills"}
        if self.actions and self.actions.trace:
            details["steps"] = [{k: s[k] for k in ("tool", "result", "s") if k in s} for s in self.actions.trace if s.get("tool")]
        return Reply(text=said, spoken=spoken, decision=decision, model=model, card=card, details=details)

    def _about_group_projects(self, text: str) -> Reply | None:
        """ "Start a group project with Omar and Sara", "who owes what?", "Omar sent me the slides" (group_projects.py)."""
        if not self.group_projects or self._mid_answer() or self.noting() or (self.pipelines and (self.pipelines.match(text) or self.pipelines.teaching(text))):
            return None
        said = self.group_projects.handle(text)
        if not said:
            return None
        if self.actions:
            self.actions.moved_on()
            self.actions.trace = []
        spoken = clean_for_speech(said)
        self.history.append((text, spoken))
        return Reply(text=said, spoken=spoken, decision=Decision("instant", "your group project"), model="instant", card=self.group_projects.card, details={"local": "group_projects"})

    # --- a sketch from the iPad or the phone (sketch.py) --------------------------
    def _sketch_decision(self, text: str) -> Decision | None:
        if not self.sketches or self.dictation and self.dictation.on:
            return None
        if not self.sketches.new and self.actions and self.actions.awaiting():
            return None  # "no, the red one" may be the answer to what he asked
        why = self.sketches.wants(text, self.history)
        return Decision("sketch", why, base=self.sketches.route) if why else None

    def _about_sketch(self, text: str) -> Reply | bool | None:
        """ "Undo that" and "save it" at once. False: a model has to look (see _from_sketch). None: it isn't about a sketch."""
        from .sketch import FORGET, SAVE, UNDO

        decision = self._sketch_decision(text)
        if not decision:
            return None
        if decision.reason not in (UNDO, SAVE, FORGET):
            return False
        self._to_photo(text)
        if decision.reason == FORGET:
            self._forget_sketch()
            said = f"It's gone, {self.sketches.user}."
        elif decision.reason == UNDO:
            made = self.sketches.back(text)
            if made:
                return self._sketched(text, made, decision, "instant", "As it was.")
            said = f"That's the first one I made of it, {self.sketches.user}. Tell me what to change."
        else:
            self.sketches.told(text)
            said = f"Tap Save under it on your iPad or phone, {self.sketches.user}, and choose where it goes." if self.sketches.made[-1].drawing else \
                f"I can only save a flat diagram, {self.sketches.user}. Say “make it a diagram” for that."
        self.history.append((text, said))
        return Reply(text=said, spoken=said, decision=Decision("instant", decision.reason), model="instant", details={"local": "sketch"})

    def _forget_sketch(self):
        """The sketch, and what was made of it, on his display too."""
        made, board = self.sketches.made, self.whiteboard
        self.sketches.forget()
        if board and board.last and board.last.sketch:
            board.last = None
        keys = {m.drawing.key for m in made if m.drawing}
        if self.solids:
            keys.update(self.solids.let_go([m.thing for m in made if m.thing]))
        for key in keys if self.stage else ():
            self.stage.forget_card(key)

    def _from_sketch(self, text: str, decision: Decision) -> Reply:
        """A clean diagram of what the user drew, or a model of it in 3D."""
        from .actions import ActionError
        from .sketch import Made

        got = None

        def ask(prompt: str, schema: dict, pictures: list) -> str:
            nonlocal got
            got = self.services.ask(decision.base, self.chosen(decision), prompt, asked=decision.service, sandbox="read-only", images=pictures, output_schema=schema)
            self.services.answered = got.route.service
            return got.text
        in_another = self.tongues.about()
        who = "\n\n".join(x for x in (self.cast.about() if self.cast.on else "", in_another and f"{in_another} Here that is only \"say\". The words on the diagram stay in the language they are written in.") if x)
        try:
            made = self.sketches.make(text, decision.reason, ask, who, instead=bool(decision.service))
        except ActionError as e:
            made = str(e)
        except Exception:
            self.sketches.once_more()  # so "try again" still has it
            raise
        model = got.route.model if got else "instant"
        if isinstance(made, Made):
            reply = self._sketched(text, made, decision, model)
        else:
            self.history.append((text, made))
            reply = Reply(text=made, spoken=clean_for_speech(made), decision=decision, model=model)
        reply.details = {**reply.details, "sketch": self.sketches.log, **(_who(got) if got else {})}
        return reply

    def _sketched(self, text: str, made, decision: Decision, model: str, said: str = "") -> Reply:
        """Put it up, on the display and on the page it was drawn on, and what to say."""
        spoken = said or clean_for_speech(made.say)
        reply = Reply(text=spoken, spoken=spoken, decision=decision, model=model, details={"local": "sketch"} if said else {})
        if made.drawing:
            if said:
                made.drawing.say(said)
            reply.card, reply.board = made.drawing.card(), made.drawing
        elif self.stage:
            keep = getattr(self.solids, "keep", None)  # the iPad's table can then hand it over (holo_table.py)
            self.solids.show(made.thing, front=False, private=True, sketch=True, id=keep(made.title, made.thing) if keep else None)
        self.history.append((text, reply.spoken))
        self.sketches.seen(text, self.photos)
        return reply

    def _dates_from_photo(self, text: str, decision: Decision) -> Reply:
        """Read the events in the photo and ask whether to add them. Nothing goes in without a yes."""
        from .photo import CHANGE, SCHEMA, about_events, card, put_in_calendar, question, read_events

        user, outlook = self.photos.user, getattr(self.actions, "outlook", None)
        if outlook is None:
            said = f"I can't get to a calendar on this computer, {user}. Ask me what it says and I'll read it to you."
            self.photos.answered(text)
            return self._did(text, said, "dates from your photo", "photo")
        before, now = self.photos.events if decision.reason.startswith(CHANGE) else None, self.photos.now()
        with self.photos.shots() as shots:
            got = self.services.ask(decision.base, self.chosen(decision), about_events(text, now, before), asked=decision.service, sandbox="read-only", images=shots, output_schema=SCHEMA)
        self.services.answered = got.route.service
        events, note = read_events(got.text, now)
        self.photos.answered(text, events=events)
        if not events:
            reply = self._did(text, note or f"I couldn't find a date in that photo that is still to come, {user}.", "dates from your photo", "photo")
        else:
            def went_in(e):
                self.deeds.did(*noted_event(self.actions, e.title), back=f"{e.title} is off your calendar again.", why="I didn't keep what I'd need to find it again")

            def add() -> str:
                self.photos.events = []
                return put_in_calendar(outlook, events, went_in, user)
            asks = question(events, now)
            self.actions._ask(asks, add, allow="calendar")
            reply = self._did(text, f"{note} {asks}" if note else asks, "dates from your photo", "photo")
            reply.card = {**card(events), "private": True}
        reply.model, reply.details = got.route.model, {**reply.details, **_who(got)}
        return reply

    def _about_walk(self, text: str) -> Reply | None:
        """A hands-free recipe or repair. Only the user's own request can start listening."""
        if not self.walk or self.on_schedule or self.away_speaker or self.always_allow.standing_in or self._mid_something() or self.at_chess():
            return None
        if self.aloud and self.aloud.on and not self.walk.on and "through" not in text.lower() and "step" not in text.lower():
            return None
        self.walk.stage = self.stage
        try:
            said = self.walk.handle(text)
        except Exception:
            self.walk.interrupt()
            said = "I couldn't do that, so I've paused the walkthrough."
        if said is None:
            return None
        if self.actions:
            self.actions.moved_on()
            self.actions.trace = []
        if self.walk.on and self.showing and self.showing.on:
            self.showing.decline()
        if self.walk.on and self.aloud and self.aloud.on:
            self.aloud.pause()
        from .walk_plan import spoken

        self.history.append((text, said))
        return Reply(said, spoken(said), Decision("instant", "a walkthrough"), "instant", details={"local": "walk"})

    # --- pointing at the screen (show_how.py, circling.py) ----------------------
    def _pointing(self, text: str) -> Decision | None:
        """The route for "show me how to ...", "next" while he is showing it, or "let me circle something"."""
        if self.dictation and self.dictation.on or self.quizzing() or self.noting():
            return None
        why = self.circling.wants(text, self.history) if self.circling else ""
        if why:
            from .circling import WHY

            return Decision("circle", why, base=self.circling.route if why == WHY else self.circling.later)
        if self.showing:
            from .show_how import ROUTE, starts

            if starts(text) and not (self.pipelines and (self.pipelines.match(text) or self.pipelines.teaching(text))):
                return Decision(ROUTE, "showing you where to click")
            if self.showing.wants(text) and not (self.actions and self.actions.awaiting()):
                return Decision(ROUTE, "the next step")
        return None

    def _about_showing(self, text: str) -> Reply | None:
        """ "I've got it from here", while he is showing the user something."""
        said = self.showing.over(text) if self.showing else None
        if not said:
            return None
        self.actions and self.actions.moved_on()
        self.history.append((text, said))
        return Reply(text=said, spoken=said, decision=Decision("instant", "showing you where to click"), model="instant", details={"local": "show_how"})

    def _show_how(self, text: str, decision: Decision, remember: bool) -> Reply:
        """Circle the next thing to click on the user's own screen, and say what it is."""
        from .actions import ActionError

        if self.away_speaker or self.on_schedule:
            return self._ask(text, self.fallback_decision(), f"{self.build_prompt(text)}\n\nYou can circle things on the user's screen, but they aren't in front of it. "
                             "Tell them in words, briefly.", None, remember)
        if game := self.gaming.off_limits() if self.gaming else None:
            self.showing.decline()
            said = self._not_over(game)
            self.history.append((text, said))
            return Reply(text=said, spoken=said, decision=decision, model="instant", details={"local": "show_how"})
        try:
            said = self.showing.carry_on(text) if self.showing.wants(text) else self.showing.begin(text)
        except ActionError as e:
            return Reply(text=str(e), spoken=str(e), decision=decision, model="instant", details={"local": "show_how"})
        if said is None:  # nothing to do with the computer after all
            other = self.board_question(text) or self.fallback_decision()
            return self._answer(text, other, None, remember)
        spoken = clean_for_speech(said)
        self.history.append((text, spoken))
        return Reply(text=said, spoken=spoken, decision=decision, model=self.chosen(decision).model, details={"pointed": list(self.showing.log[-1:])})

    def _not_over(self, game: str) -> str:
        """Why he won't circle anything, or be drawn on, over a game with an anti-cheat."""
        return (f"Not over {'this game' if game == 'your game' else game}, {self.cfg.raw.get('user_name', 'sir')}: it has an anti-cheat, and some of those "
                "report anything drawn on top of the game. Ask me in words and I'll tell you.")

    def _circled(self, text: str, decision: Decision, on_text) -> Reply:
        """Let the user draw round something, and answer about that."""
        from .actions import ActionError
        from .circling import WHY, about, question

        def plainly(said: str) -> Reply:
            self.history.append((text, said))
            return Reply(text=said, spoken=said, decision=decision, model="instant", details={"local": "circle"})

        user = self.cfg.raw.get("user_name", "sir")
        asked = text
        if decision.reason.startswith(WHY):
            if self.away_speaker or self.on_schedule:
                return plainly(f"You'd have to be at the computer to draw on its screen, {user}.")
            if game := self.gaming.off_limits() if self.gaming else None:
                return plainly(self._not_over(game))
            try:
                if not self.circling.circle():
                    return plainly(f"Never mind, {user}. Nothing circled.")
            except ActionError as e:
                return plainly(str(e))
            asked = question(text)
            if not asked:
                return plainly(self.circling.ask_what(text))
        with self.circling.shots() as shots:
            got = self.services.ask(decision.base, self.chosen(decision), f"{self.build_prompt(text)}\n\n{about(asked)}", asked=decision.service, sandbox="read-only",
                                    images=shots, on_text=on_text if self.can_stream(decision) else None)
        self.services.answered = got.route.service
        if self.actions and self.actions_route in self.cfg.routes and HAND_OVER.search(got.text):
            self.circling.forget()
            return Reply(text="", spoken="", decision=decision, model=got.route.model, raw=got.text, hand_over=True)
        said, card = split_card(got.text)
        spoken = clean_for_speech(said)
        self.circling.answered(text)
        self.history.append((text, spoken))
        return Reply(text=said, spoken=spoken, decision=decision, model=got.route.model, card=card, raw=got.text, details=_who(got))

    def screen_question(self, text: str) -> Decision | None:
        """The screen route for "what does this error mean?" and the like (see screen_help.py)."""
        if self.aloud and self.aloud.on and "screen" not in text.lower():
            return None
        if self.screen_help and self.screen_help.matches(text, self.history):
            return Decision("screen", "about what's on your screen")
        return None

    def _vault_decision(self, text: str) -> Decision | None:
        """The vault route for "what do my notes say about ...?" (see vault_answers.py)."""
        if self.vault and not self._changing() and self.vault.matches(text, self.history):
            return Decision("vault", "from your own notes")
        return None

    def board_question(self, text: str) -> Decision | None:
        """The board route for "explain price ceilings", "draw me the graph of ..." and the like (see whiteboard)."""
        if self.whiteboard and not self._changing() and not (self.aloud and self.aloud.on) and \
                self.whiteboard.matches(text, self.history, busy=bool(self.gaming and self.gaming.playing)):
            return Decision("board", "easier to see than to hear")
        return None

    def _about_board(self, text: str) -> Reply | None:
        """"Draw it again", "wipe the board", "bring back the diagram"."""
        from .personality import normalize

        what = self.whiteboard.command(text, self.history, bool(REPEAT.fullmatch(normalize(text)))) if self.whiteboard and self.stage else ""
        if not what or self.actions and self.actions.awaiting():
            return None
        self.actions and self.actions.moved_on()
        if what == "again":
            drawing = self.whiteboard.again()
            if self.sketches:
                self.sketches.drawn_again(text, drawing)
            return Reply(text="\n\n".join(say for say, _ in drawing.steps), spoken=drawing.text, decision=Decision("instant", "the drawing again"), model="instant",
                         details={"local": "board"}, card=drawing.card(), board=drawing)
        said = self.stage.board_away() if what == "wipe" else self.stage.board_back(self.whiteboard.last.key)
        return said and Reply(text=said, spoken=said, decision=Decision("instant", "the whiteboard"), model="instant", details={"local": "board"})

    def _draw(self, text: str, decision: Decision, remember: bool) -> Reply:
        """Explain with a drawing. In words alone if none came out right."""
        route, got = self.cfg.routes[decision.route], None

        def ask(prompt: str) -> str:
            nonlocal got
            from .whiteboard import SCHEMA

            got = self.services.ask(route, self.chosen(decision), prompt, asked=decision.service, sandbox="read-only", output_schema=SCHEMA)
            self.services.answered = got.route.service
            return got.text

        raw = self.cfg.raw
        who = self.cast.about() if self.cast.on else ""
        who = who or f"You are {known_as.name()}, the user's assistant: dry, courteous and quick. You may call them {raw.get('user_name', 'sir')}, once at most."
        said = "\n".join(f"User: {q}\nYou: {a}" for q, a in list(self.history)[-3:])
        said = f"The conversation so far:\n{said}" if said else ""
        if self.tongues.about():
            said = f"{said}\n\n{self.tongues.about()} Here that is only the \"say\" of each step. The title, the setup, the claims and the names of parts stay in English."
        drawing = self.whiteboard.make(text, ask, who, said)
        details = {**_who(got), "board": self.whiteboard.log}
        if drawing is None:  # nothing that was sure to be right
            reply = self._ask(text, decision, f"{self.build_prompt(text)}\n\nYou wanted to draw this on the display, but the drawing didn't pass your own checks, so there is none. "
                              "Say so in half a sentence, then explain it well in words alone. Don't put a drawing made of characters on the display.", None, remember)
            reply.details.update(details)
            return reply
        reply = Reply(text="\n\n".join(say for say, _ in drawing.steps), spoken=drawing.text, decision=decision, model=got.route.model, details=details)
        if drawing.scene:
            reply.card, reply.board = drawing.card(), drawing
        if remember:
            self.history.append((text, reply.spoken))
        return reply

    def _open_email_hint(self) -> str:
        """For the router: a remark now may be a correction to the email Jarvis has just written."""
        if not (self.actions and self.actions_route in self.cfg.routes and self.actions.recent_draft()):
            return ""
        return (f"An email was just written for the user and is still being discussed. Pick {self.actions_route} if the "
                f"request corrects, changes or redrafts it, even half-said (\"I meant Tuesday\"). It says:\n"
                f"{self.actions.last_draft}")

    def _about_selection(self, text: str) -> Decision | None:
        """The route for a request about highlighted text: how hard the job is decides, not what the text says."""
        if self.word_edit and self.word_edit.wants(text):
            return Decision("writing" if "writing" in self.cfg.routes else self.fallback_decision().route, "editing in Word")
        job = self.selection.wanted(text) if self.selection else None
        if not job:
            return None
        name = "writing" if job.kind == "change" else "reasoning" if job.hard else "chat"
        return Decision(name if name in self.cfg.routes else self.fallback_decision().route, "the text you highlighted")

    def route(self, text: str) -> Decision:
        if self.guest.on:
            return Decision("instant", "guest mode")
        if self.recheck.wants(text):
            return self.recheck.decision()
        if self.teacher_comments and self.teacher_comments.wants(text):
            return Decision("writing" if "writing" in self.cfg.routes else self.fallback_decision().route, "editing in Word comments")
        if self._for_match(text):
            return self._match_route()
        if self.app_shortcuts and self.app_shortcuts.request(text):
            return self.app_shortcuts.decision()
        if self._another_way(text):
            return Decision(self.actions_route, "another way")
        if sheet := self._sheet_decision(text):
            return sheet
        if mock := self._mock_decision(text):
            return mock
        photo = self._sketch_decision(text) or self._photo_decision(text)
        if photo:
            return photo
        if cards := self._card_decision(text):
            return cards
        council = self._council_decision(text) or self._character_decision(text)
        if council:
            return council
        debate = self._mind_map_decision(text) or self._review_decision(text) or self._debate_decision(text)
        if debate:
            return debate
        pointing = self._pointing(text)
        if pointing:
            return pointing
        if self.pdf_jobs and self.pdf_jobs.request(text):
            return Decision(self.actions_route, "marking a PDF")
        if self._shown_job(text):
            return Decision(self.actions_route, "something you've shown me")
        looked_for = self._scam_decision(text) or self._had_open_decision(text) or self._video_decision(text) or self._page_decision(text) or self._finish_decision(text) or self._new_pc_decision(text)
        if looked_for:
            return looked_for
        if self._whom_they_mean(text):
            return Decision(self.actions_route, "a message to someone")
        corrected = self._correction(text)
        if corrected:
            return corrected
        if self._again_and_again(text):
            return Decision(self.actions_route, "a job to repeat")
        if self._one_job(text):
            return Decision(self.actions_route, "a job for later")
        if self._errand_job(text):
            return Decision(self.actions_route, "a longer job")
        if self._reacts(text):
            return Decision(self.actions_route, "something to do when something happens")
        if self._own_version(text):
            return Decision(self.actions_route, "about my own version")
        if self._to_watch(text):
            return Decision(self.actions_route, "a page to watch")
        if self._to_show(text):
            return Decision(self.actions_route, "something to show")
        if self._to_mix(text):
            return Decision(self.actions_route, "a playlist to make")
        if self._to_print(text):
            return Decision(self.actions_route, "printing a document")
        if self._on_files(text):
            return Decision(self.actions_route, "a job on your files")
        return explain_later.decision(self, text) or self._past_decision(text) or self._ia_decision(text) or self._quiz_decision(text) or self._about_selection(text) or self._vault_decision(text) or self.actions_decision(text) or \
            self._still_asking() or self.screen_question(text) or self.board_question(text) or choose_route(
            text, self.cfg, self.services.ask_fn(self.cfg.router, "router"), self._open_email_hint(),
            recent=list(self.history)[-3:])

    def chosen(self, decision: Decision, text: str = "") -> Route:
        """The decision's route with ChatGPT or Claude picked for it. Picked once per decision."""
        if decision.chosen is None:
            decision.chosen, why = self.services.choose(decision.base or self.cfg.routes[decision.route], decision.service)
            if why:
                decision.reason = f"{decision.reason}; {why}"
        if text and not decision.base:
            decision.chosen = self.services.for_request(decision.chosen, text)
        return decision.chosen

    def warm(self):
        """Start Codex and Claude before the first question."""
        from .router import router_schema

        r = self.cfg.router
        c = r.get("claude") or {}
        router = Route("router", "", r.get("model", ""), claude_model=c.get("model", ""),
                       claude_effort=str(c.get("effort", "low")), prefer=str(r.get("prefer", "chatgpt")))
        self.services.warm([(self.cfg.routes[self.fallback_decision().route], {}),
                            (router, {"output_schema": router_schema(self.cfg)})])

    def _ready_to_plan(self):
        """While plans go to Claude (ChatGPT's allowance running low), keep one waiting, which saves its start-up time on each."""
        from .actions import PLAN_SCHEMA

        claude, route = self.services.claude, self.cfg.routes.get(self.actions_route)
        if self.actions and route and hasattr(claude, "let_go"):
            self._planner = self._keep_one(self._planner, route, True, PLAN_SCHEMA)

    def _keep_one(self, kept: dict, route: Route, needed: bool, schema: dict) -> dict:
        """Have a Claude waiting for the next of this kind of request if it is needed and would go to Claude, on the model that would
        take it now. kept: what is waiting already. Returns what is waiting after this."""
        r = self.services.choose(route)[0]
        wanted = {"model": r.model, "effort": r.effort, "output_schema": schema} if needed and r.service == "Claude" else {}
        if wanted != kept:
            if kept:
                self.services.claude.let_go(**kept)
            if wanted:
                self.services.claude.keep_ready(**wanted)
        return wanted

    def _last_email(self) -> str:
        about = getattr(getattr(self.actions, "outlook", None), "about_last", None)
        return about() if about else ""

    def build_prompt(self, text: str) -> str:
        parts = [PERSONA.format(name=self.cfg.raw.get("assistant_name", "Jarvis"),
                                user=self.cfg.raw.get("user_name", "sir"))]
        if self.cast.about() and (self.cast.on or self.history):
            parts.append(self.cast.about())
        parts.append(self.cast.who_else())
        real = str(self.cfg.raw.get("user_real_name", "") or "").strip()
        parts.append(f"The user's name is {real}. Never call them by any other name, even one from an "
                     "account, profile or memory." if real else
                     "Don't call the user by a personal name taken from an account, profile or memory; "
                     "use only what these instructions or the user's notes say.")
        if self.actions and self.actions_route in self.cfg.routes:
            also = f", and ask and message their Claude projects ({', '.join(self.projects.names)}), where Claude starts " \
                   "threads and builds things" if self.projects else ""
            also += ", and run the user's own Claude skills in the background" if self.skills else ""
            also += ", and use the user's ChatGPT plugins, such as their Gmail and Google Drive" if self.plugins else ""
            there = self.other.about() if self.other else ""
            also += f", and do on {there} what you do here, such as open apps and pages, play music and send files across, while you are running there too" if there else ""
            parts.append(f"You can write, change and send email in Outlook, use the calendar, brief them on their day, control this PC and "
                         f"check how it is doing (why it is slow, its temperature, storage and internet){also}. That "
                         "is done in a separate step, which sees this conversation too. If the request is for something "
                         "done there, or carries on with or answers a question about something being done there, even "
                         "half-said, your whole reply must be exactly [[do]] and nothing else: it is then done straight away. "
                         "Never tell the user how to ask for it, and never say you can't. Don't use [[do]] for a question you "
                         "can answer or for small talk.")
            parts.append(abilities.for_answers(self.guide))
            if follow_step.number(text):
                parts.append(follow_step.GUIDANCE)
            if self.actions.awaiting():
                p = self.actions.pending
                waiting = (f"It has not been sent yet. {p.about}" if p.about else  # a message to a Claude project
                           f"The email is written and has not been sent:\n{self.actions.last_draft}")
                parts.append(f"Right now you are waiting for the user's answer to: \"{hidden(p.question)}\" " + (
                    f"{waiting}\n"
                    "You can send it: it goes as soon as they say \"send it\". Answer questions about it from this, "
                    "and don't tell them to ask for it again." if p.sending and not p.answer else
                    f"{p.about} It goes no further until they answer that." if p.answer else
                    "Nothing has been done yet. It happens only if they say yes."))
                rest = self.actions.still_to_do()
                if rest:
                    parts.append(f"Once they answer, you will do the rest of what they asked by yourself: {_steps(rest)}.")
            if self.actions.recent_draft():
                parts.append("If they want that email changed, in any words, that is [[do]] too.")
            sent = self._last_email()
            if sent:
                parts.append(f"{sent} Say no more than that about whether it went. If they ask whether it did, they "
                             "can say \"check whether the email went\" and you will look in Outlook.")
        if self.stage:
            parts.append(f"{DISPLAY_RULES}\n{self.stage.about()}")
        quiz = self.quiz.about() if self.quiz else ""
        if quiz:
            parts.append(quiz)
        council = self.council.about() if self.council else ""
        if council:
            parts.append(council)
        debate = bout.about() if (bout := self._bout_on() or self.debate) else ""
        if debate:
            parts.append(debate)
        brief = self.gaming.rule() if self.gaming else ""
        if not self.cast.on:  # the others have a tone of their own
            parts.append(HUMOUR_ON if not brief and random.random() < self.moods.humour(self.humour) and not (self.corrections and self.corrections.quiet("jokes")) else HUMOUR_OFF)
        if brief:
            parts.append(brief)
        mood = self.moods.about(bool(brief), self.cast.on)
        if mood:
            parts.append(mood)
        if self.context:
            facts = self.context()
            if facts:
                parts.append(f"Live information you can use: {facts}")
        if getattr(self.away_speaker, "computer", False):
            parts.append("The user asked for this from their other computer, so they aren't at this one: they get your answer there. What you open or play happens on this one.")
        elif self.away_speaker:
            parts.append("This request came from the user's phone, so they are probably not at the computer: they hear you and read your answer there. "
                         "Anything you open or play still happens on the computer.")
            if getattr(self.away_speaker, "driving", False):
                parts.append("They are driving and only hear you. Answer in one or two short sentences, the most important first, with no lists, links or tables, and never "
                             "send them to a screen: offer to show it later. Ask at most one short question, one that a few words answer.")
            elif getattr(self.away_speaker, "wrist", False):
                parts.append("They asked from their Apple Watch, where Siri reads your answer to them and they see none of it. Answer in one or two short sentences, the most "
                             "important first, with no lists, links, tables or symbols: offer to show the rest on their phone. Ask at most one short question.")
        if self.memory:
            parts.append(self._recall(text))
        if self.focus:
            parts.append(self.focus.about())
        if self.exam_season and (season := self.exam_season.about()):
            parts.append(season)
        trips = self.trips.about() if self.trips else ""
        if trips:
            parts.append(trips)
        research = self.research.about(text) if self.research else ""
        if research:
            parts.append(research)
        deals = self.deals.about(text) if self.deals else ""
        if deals:
            parts.append(deals)
        scams = self.scam_check.about(text) if self.scam_check else ""
        if scams:
            parts.append(scams)
        legion = self.legion.about(text) if self.legion else ""
        if legion:
            parts.append(legion)
        lesson = self.lessons.about(text) if self.lessons else ""
        if lesson:
            parts.append(lesson)
        mapped = self.mind_maps.about(text) if self.mind_maps else ""
        if mapped:
            parts.append(mapped)
        episodes = self.podcasts.brief() if self.podcasts else ""
        if episodes:
            parts.append(episodes)
        watching = self.on_watch.about() if self.on_watch else ""
        if watching:
            parts.append(watching)
        errand = self.errands.about() if self.errands else ""
        if errand:
            parts.append(errand)
        parts += [about for x in self._theirs() if (about := x.about())]
        repeats = self._repeats_now()
        if repeats:
            parts.append(repeats)
        if self.one_jobs and not self.on_schedule and (jobs := self.one_jobs.about()):
            parts.append(jobs)
        if self.reactions and not self.on_schedule and (waits := self.reactions.about()):
            parts.append(waits)
        if self.later and self.later.items:
            parts.append(self.later.about())
        done = self.deeds.about()
        if done:
            parts.append(done)
        earlier = self.history.earlier()
        if earlier:
            parts.append("\n".join(earlier_lines(earlier)))
        if self.history:
            parts.append("Recent conversation:")
            for said, answered in self.history:
                parts.append(f"User: {said}\nYou: {answered}{self._really_done(said, answered)}")
            parts += about_others(answered for _, answered in self.history)
            if (reference := self.history.reference()) and self._ways_here():
                parts.append(reference)
            if self._steps_run:
                parts.append(REALLY_DONE)
        highlighted = self.selection.about(display=self.stage is not None) if self.selection else ""
        if highlighted and not self._means_reading(text):
            parts.append(highlighted)
        reading = self.aloud.about(text) if self.aloud else ""
        if reading:
            parts.append(reading)
        if self.tongues.about():
            parts.append(self.tongues.about())
        if self.perhaps_not_me:
            parts.append(ASIDE.format(where=""))
        if self.added:
            parts.append(ADDED.format(more=self.added))
        parts.append(f"User: {text}")
        return known_as.said("\n\n".join(parts))

    def _repeats_now(self) -> str:
        """For the prompts: the jobs that repeat, or that this is one of them."""
        if self.on_schedule:
            return "The request below is one the user set beforehand for this time, and its time has come: do it now, once. They may not be at the PC, so don't ask about anything you can settle yourself."
        return self.repeats.about() if self.repeats else ""

    def _keep_steps(self, text: str):
        """Remember what the exchange just kept was based on, for as long as it is in the conversation."""
        steps = [s for s in getattr(self.actions, "trace", []) if s.get("tool")]
        self._job_said = text if steps else ""
        if steps and self.history and self.history[-1][0] == text and all(s.get("result") in ("done", "data") for s in steps):
            self._steps_run.append((*self.history[-1], ", ".join(dict.fromkeys(s["tool"].replace("_", " ") for s in steps))))

    def _really_done(self, said: str, answered: str) -> str:
        """After an answer of Jarvis's that came from steps that ran on the PC, a note of that for the model."""
        ran = next((steps for t, a, steps in self._steps_run if t == said and answered.startswith(a)), "")
        return f"\n(Steps that ran on the PC: {ran}.)" if ran else ""

    def can_stream(self, decision: Decision) -> bool:
        """Whether this route's answer can be spoken while it is still being written.
        Not for PC actions (a JSON plan), routes that may run tools (their text can include
        progress notes), or emails whose sign-off gets corrected after the fact."""
        from .quick_ask import current
        if (req := current.get()) and req.private:
            return False
        if decision.reason.startswith(("editing in Word", "marking a PDF")):
            return False
        if decision.route == "match" or not self.services.can_stream(self.chosen(decision)):
            return False
        if self.screen_share and self.screen_share.on and not self.screen_share.ears and not self.away_speaker:
            return False  # it is looked at whole before anybody hears it
        if decision.route == "circle":
            return True
        if decision.route == "photo":
            return decision.reason.startswith("about your photo")
        if decision.route == "council":
            return True
        if decision.route == "character":
            return False
        if decision.base:
            return any(it and decision.base is it.route for it in (self.debate, self.coach and self.coach.questions, self.partner))
        route = self.cfg.routes[decision.route]
        if (self.actions and route.name == self.actions_route) or route.sandbox != "read-only":
            return False
        if self.selection and self.selection.job and self.selection.job.kind == "change":
            return False  # it goes into the user's document, not out loud
        if self.showing and route.name == "show_how":
            return False
        if self.whiteboard and route.name == "board":
            return False  # a plan, checked before a word of it is said
        return not (route.name == "writing" and self._signer().name())

    def settle(self):
        """Call before the first thing is done for a request. Raises going_on.WentOn if the user has added to it meanwhile: then none of it is done."""
        now = getattr(self.rounds, "now", None)
        if now:
            now.settle()

    def can_begin_again(self, decision: Decision) -> bool:
        """Whether nothing has come of a request until its answer is there, or until settle(): it is only words, or a plan."""
        from .photo import ASK

        if decision.route == "photo":
            return decision.reason.startswith(ASK)  # see _from_photo
        return not decision.base and decision.route not in ("debate", "presenting", "mind_map", "ia", "sketch", "circle") and \
            (decision.route == self.actions_route and not self.quizzing() or self.can_stream(decision))

    def _dropped(self) -> bool:
        """Whether this thread is still working on a request that was begun again with more."""
        return bool(getattr(getattr(self.rounds, "now", None), "dropped", False))

    def _remember(self, exchange: tuple):
        if not self._dropped():
            self.history.append(exchange)

    def begin_again(self, last):
        """The user went on: forget what has come of the request so far. last: the exchange before it, or None."""
        if self.history and self.history[-1] is not last:
            self.history.pop()
        if self._failed_change is not None and self.actions and self.actions.changing is None:
            self.actions.changing, self._failed_change = self._failed_change, None

    def answer(self, text: str, decision: Decision | None = None, on_text=None, remember: bool = True) -> Reply:
        """on_text, if given (and can_stream allows it), gets the answer piece by piece.
        remember=False leaves the conversation alone (an answer started before the route was
        known); call keep() if it is used."""
        if self.guest.on:
            return Reply("", "", Decision("instant", "guest mode"), "instant", details={"local": "guest"})
        if self.record.on and not self.on_schedule:
            if not remember or self.always_allow.standing_in:
                return Reply("", "", decision, "instant")
            return self.record.reply(text)
        if (decision and decision.route == "recheck") or self.recheck.wants(text):
            return self.recheck.answer(text, decision or self.recheck.decision())
        if not remember:  # only words, which may never be used
            return self._answer(text, decision, on_text, remember)
        with self.deeds.request():
            self.always_allow.begin(text)
            try:
                reply = self._answer(text, decision, on_text, remember)
            except model_answers.OddAnswer:
                if on_text:
                    raise  # the speaker needs to abandon the unfinished stream
                said = f"I couldn't handle “{text[:120]}”." if self.debate and self.debate.aside else model_answers.SORRY
                return Reply(said, said, decision or Decision("instant", "unusable answer"), "instant")
            reply = self.always_allow.settle(text, reply)
        if reply and not reply.answered_by:  # ordinary answers are recorded by keep(), including speculative ones
            self.recheck.note(text, reply)
        return reply

    def _answer(self, text: str, decision: Decision | None, on_text, remember: bool) -> Reply:
        decision = decision or self.route(text)
        if remember and self.actions and self.actions.awaiting() and decision.route in ("quiz", "mock_exam", "match", "debate", "presenting", "council", "character"):
            self._talk_went_on(self.actions.pending)  # a quiz, say, asks questions of its own
        if decision.reason.startswith("editing in Word comments"):
            said = self.teacher_comments.suggest(text, decision) if remember else "I left Word alone."
            if remember:
                self.history.append((text, said))
            return Reply(said, clean_for_speech(said), decision, decision.chosen.model if decision.chosen else "instant", details={"local": "teacher_comments"})
        if decision.reason.startswith("marking a PDF"):
            job = self.pdf_jobs.request(text)
            previous = self.pdf_jobs.last
            said = self.pdf_jobs.handle(job) if job and remember else "I left the PDF alone."
            if remember:
                self.history.append((text, said))
                if self.pdf_jobs.last is not previous:
                    self.pdf_jobs.exchange = self._after_files = self.history[-1]
            return Reply(said, clean_for_speech(said), decision, "instant", details={"local": "pdf_marks"})
        if decision.reason.startswith("printing a document"):
            # No planner action or speculative answer can submit a job.
            req = self._to_print(text) if remember else None
            said = self.print_jobs.start(req) if req else "I left the printer alone."
            if remember:
                self._remember((text, said))
            return Reply(said, clean_for_speech(said), decision, "instant", details={"local": "printing"})
        if decision.reason.startswith("editing in Word"):
            said, got = self.word_edit.rewrite(self.word_edit.waiting, decision) if remember and self.word_edit.wants(text) else ("I left Word alone.", None)
            if remember:
                self.history.append((text, said))
            return Reply(said, said, decision, got.route.model if got else "instant", details={**(_who(got) if got else {}), "local": "word_edit"})
        if decision.route == "match":
            return self._match_reply(text, self._for_match(text))
        if decision.route == "app_shortcuts":
            return self.app_shortcuts.answer(text, self.app_shortcuts.request(text), decision)
        if decision.route == "spreadsheet":
            return self._sheet_answer(text, decision)
        if decision.route == "mock_exam":
            return self._mock_reply(text, decision)
        if decision.route == "ia":
            return self._read_ia(text, decision)
        if decision.route in ("flashcards", "word_list"):
            return self._make_cards(text, decision)
        if self.mind_maps and decision.base is self.mind_maps.route:
            return self._draw_mind_map(text, decision)
        if self.coach and decision.base is self.coach.route:
            return self._review(text, decision)
        if decision.route == "partner":
            return self._practise(text, decision, on_text)
        if decision.route in ("debate", "presenting"):
            return self._argue(text, decision, on_text)
        if decision.route == "council":
            return self._sit(text, decision, on_text)
        if decision.route == "character":
            return self._make_character(text, decision)
        if decision.route == "photo":
            return self._from_photo(text, decision, on_text)
        if decision.route == "sketch":
            return self._from_sketch(text, decision)
        if decision.route == "circle":
            return self._circled(text, decision, on_text)
        if decision.route == "had_open":
            said = self.had_open.by_model(text, there=not (self.away_speaker or self.on_schedule))
            return self._told_of_had_open(text, said or f"I can't find that, {self.cfg.raw.get('user_name', 'sir')}.", decision, remember)
        if decision.route == "ask_video":
            ask, _, there = self._of_a_video(text)
            return self._told_of_a_video(text, self.ask_video.answer(ask, there) if ask else f"I can't see a video any more, {self.cfg.raw.get('user_name', 'sir')}.", decision, remember)
        if decision.route == "scam_check":
            ask = self._of_a_scam(text)
            return self._told_of_a_scam(text, self.scam_check.answer(ask) if ask else f"I can't see that any more, {self.cfg.raw.get('user_name', 'sir')}.", decision, remember)
        if decision.route == "small_print":
            from .small_print import in_front

            ask, *_ = self._of_a_page(text)
            if not ask or not ask.terms:
                said = "I'm not a lawyer. I can't read that agreement here."
                return Reply(text=said, spoken=said, decision=decision, model="instant", details={"local": "small_print"})
            said, self.ask_page.card = in_front(self.ask_page, self.file_jobs, self.screen_help, text)
            return self._told_of_a_page(text, said, decision, remember)
        if decision.route == "ask_page":
            ask, *_ = self._of_a_page(text)
            return self._told_of_a_page(text, self.ask_page.answer(ask) if ask else f"I can't see that page any more, {self.cfg.raw.get('user_name', 'sir')}.", decision, remember)
        if decision.route == "finish_this":
            return self._finish(text, decision, remember)
        if decision.route == "new_pc":
            return self._set_up_this(text, decision, remember)
        if decision.route == "correction":
            return self._learn_correction(text, decision, on_text, remember)
        if decision.route == explain_later.ROUTE:
            return explain_later.teach(self, text, decision)
        if decision.base:
            return self._quiz_answer(text, decision)
        route = self.cfg.routes[decision.route]
        asked = self._past_asked(text)
        if asked and not asked.forget and route.name != self.actions_route:
            return self._from_the_past(text, asked, decision, on_text, remember)
        if self.actions and route.name == self.actions_route:
            reply = self._act(text, decision, route)
            aside = any(it and it.aside for it in (self.quiz, self.debate, self.coach and self.coach.questions, self.partner))  # it is done once, by whoever began the aside
            return reply if aside else self._back_to_quiz(reply)
        job = self.selection.wanted(text) if self.selection else None
        if job and job.kind == "change":
            return self._change_selection(text, job, decision, route)
        if self.screen_help and route.name == "screen":
            return self._look(text, decision, on_text, remember)
        if self.showing and route.name == "show_how":
            return self._show_how(text, decision, remember)
        if self.whiteboard and route.name == "board":
            return self._draw(text, decision, remember)
        if self.vault and route.name == "vault":
            return self._from_notes(text, decision, on_text, remember)
        big = route.name in ("coding", "reasoning") or route.name == "writing" and (
            len(text.split()) > 100 or re.search(r"\b(?:long|detailed|full|essay|report|chapter|book|\d{3,} words?)\b", text, re.I))
        if remember and big and self.services.pacing.active() and self.services.pacing.active(self.chosen(decision).service):
            self.settle()
            name = decision.chosen.service
            prompt = self.build_prompt(text)

            def yes():
                with self.services.pacing.measure([name], route.name, self.services.refresh):
                    answer = self._ask(text, decision, prompt, None, False)
                if answer.hand_over or not answer.text:
                    return "That needs a separate request. I haven't taken any action."
                if answer.card and self.stage:
                    self.stage.put_up(**answer.card)
                return unkept(answer.text)

            question = self.big_jobs.confirm([name], route.name, yes)
            if question:
                return Reply(question, question, Decision("instant", "before a large job"), "instant", details={"local": "pacing"})
        return self._ask(text, decision, self.build_prompt(text), on_text, remember)

    def _not_me(self, text: str, decision: Decision, model: str, raw: str) -> Reply:
        """The model says that this was said to someone else in the room (for_whom.py). Nothing of it is kept."""
        return Reply(text="", spoken="", decision=decision, model=model, raw=raw, details={"not_for_me": True})

    def _from_notes(self, text: str, decision: Decision, on_text, remember: bool) -> Reply:
        """Answer from the passages of the user's notes that match."""
        found, nothing = self.vault.look_up(text)
        if not found:
            self._remember((text, nothing))
            return Reply(text=nothing, spoken=nothing, decision=decision, model="instant", details={"local": "vault"})
        self.vault.watch("look")
        reply = self._ask(text, decision, f"{self.build_prompt(text)}\n\n{self.vault.about(found)}", on_text, remember,
                          tidy=lambda raw: self.vault.answered(text, found, raw))
        reply.details["vault"] = self.vault.log
        return reply

    def _look(self, text: str, decision: Decision, on_text, remember: bool) -> Reply:
        """Answer from one picture of the screen."""
        from .actions import ActionError

        try:
            with self.screen_help.look() as (shot, about):
                reply = self._ask(text, decision, f"{self.build_prompt(text)}\n\n{about}", on_text, remember, images=[shot])
        except ActionError as e:
            return Reply(text=str(e), spoken=str(e), decision=decision, model="instant", details={"local": "screen"})
        self.screen_help.answered(text)
        return reply

    def _ask(self, text: str, decision: Decision, prompt: str, on_text, remember: bool, tidy=None, **kw) -> Reply:
        """tidy, if given, takes the answer as written and returns what is to be said and shown of it."""
        route = self.cfg.routes[decision.route]
        from .quick_ask import current
        if (req := current.get()) and req.private:
            # Never feed model output derived from a selection back to the action planner.
            return req.answer_material(self, text, selection=self.selection.about())
        got = self.services.ask(route, self.chosen(decision, text), prompt, asked=decision.service,
                                sandbox=route.sandbox, **kw, on_text=on_text if self.can_stream(decision) else None)
        self.services.answered = got.route.service
        raw = model_answers.words(got.text)
        job = self.selection.wanted(text) if self.selection else None
        if self.perhaps_not_me and NOT_ME.search(raw):
            return self._not_me(text, decision, got.route.model, raw)
        who = BECOME.search(raw)
        if who and not self.cast.knows(who[1]):  # somebody there isn't: the rest of the answer is what counts
            rest = BECOME.sub("", raw).strip()
            raw, who = (rest, None) if rest else (raw, who)
        if who:
            return Reply(text="", spoken="", decision=decision, model=got.route.model, raw=raw, details={"become": who[1].lower()})
        denied = ""
        if tidy is None and route.name != "writing" and self.actions and self.actions_route in self.cfg.routes and not HAND_OVER.search(raw):
            again = abilities.second_look(self.guide, text, raw)
            if again:  # he was about to deny something he may well have
                denied = raw
                try:
                    got = self.services.ask(route, self.chosen(decision), f"{prompt}\n\n{again}", asked=decision.service, sandbox=route.sandbox, **kw)
                    raw = model_answers.words(got.text)
                except CodexError as e:
                    print(f"(couldn't check what I was about to deny: {e})")
        if self.actions and self.actions_route in self.cfg.routes and HAND_OVER.search(raw):
            return Reply(text="", spoken="", decision=decision, model=got.route.model, raw=raw, hand_over=True,
                         known_words=HAND_OVER.search(raw)["words"] or "")
        raw = tidy(raw) if tidy else raw
        if route.name == "writing":  # sign emails with the user's name, not an account's
            raw = self._signer().fix(raw)
        path = getattr(self.ask, "last_path", "") if got.route.service == "ChatGPT" else ""
        said, card = split_card(raw)
        reply = Reply(text=said, spoken=clean_for_speech(said), decision=decision, model=got.route.model, answered_by=got.route.service,
                      card=card, raw=raw, details={**({"codex": path} if path else {}), **_who(got),
                                                   **({"highlighted_chars": len(job.text)} if job else {}), **({"denied_first": denied} if denied else {})})
        if remember:
            self.keep(text, reply)
        return reply

    def _change_selection(self, text: str, job, decision: Decision, route) -> Reply:
        """Have the highlighted text rewritten, and put the new version in its place."""
        from .quick_ask import ANSWER_SCHEMA, current
        private = {"no_tools": True, "personalize": False, "output_schema": ANSWER_SCHEMA} if current.get() else {}
        prompt = self.selection.change_prompt(job)
        if private:
            from .secrets_out import without_secrets
            if without_secrets(job.text) != job.text:
                said = unkept("That looks like it contains a secret. I left the text as it was.")
                return Reply(said, said, decision, "instant", details={"local": "selection"})
            prompt += "\nReturn only the revised text in the JSON answer field."
        try:
            got = self.services.ask(route, self.chosen(decision), prompt, asked=decision.service, sandbox="read-only", **private)
        except model_answers.OddAnswer:
            said, _ = self.selection.put(job, "")
            return Reply(said, said, decision, "instant", details={"local": "selection"})
        self.settle()
        revised = json.loads(got.text)["answer"] if private else got.text
        said, new = self.selection.put(job, revised)
        if private:
            said = unkept(said)
        if self.selection.placed:
            self.deeds.did(f"rewrote the text you highlighted{f' in {job.title}' if job.title else ''}", {"do": "selection"}, kept=False)
        self.history.append((text, said))
        return Reply(text=said, spoken=said, decision=decision, model=got.route.model,
                     card={"title": "Your text", "text": new} if new else None,
                     details={**_who(got), "local": "selection", "highlighted_chars": len(job.text)})

    def _weather_now(self) -> str:
        from .weather import spoken_summary, week_ahead

        w = self.weather.latest() if self.weather else None
        return f"{spoken_summary(w)}{week_ahead(w)}" if w else ""

    def _signer(self):
        if self.actions:
            return self.actions.signer
        from .signing import Signer

        signer = Signer(str(self.cfg.raw.get("user_real_name", "") or ""))
        signer.notes, signer.said = self.notes, self.history.said
        return signer

    def in_known_words(self, text: str, words: str) -> Reply | None:
        """Do what a model understood `text` to mean: `words` is the same request, worded as one of his features knows it (abilities.py).
        None if it isn't understood, or isn't what they asked for."""
        words = known_as.heard(words)
        if self.record.takes(words) or self._mid_something():
            return None
        return next((reply for w in self.asked_for(text, words) if (reply := self._as_though_said(text, w))), None)

    def _mid_something(self) -> bool:
        """In the middle of these, a request in other words would be taken for something else."""
        return bool(self.quizzing() or self.debating() or self.noting() or (self.dictation and self.dictation.on))

    def asked_for(self, text: str, words: str) -> list[str]:
        """The wordings to act on for `text`, of which a model that may have read more than the user's words made `words`."""
        if abilities.may_say(text, words, self._plan_tools):
            return [words]
        before = self._before_this()  # "do it" is another request after something else was said
        if self._checked[0] != (text, words, before):
            self._checked, self._offered = (None, []), ""
            prompt = abilities.check_prompt(text, words, before)
            route = self.cfg.routes.get("chat") or self.cfg.routes[self.fallback_decision().route]
            try:
                said = prompt and self.services.ask(route, self.services.choose(route)[0], prompt, sandbox="read-only", output_schema=abilities.CHECK_SCHEMA, no_tools=True).text
            except CodexError as e:
                print(f"  -> couldn't check what was asked for ({e.kind})")
                return []
            self._checked, self._offered = ((text, words, before), abilities.checked(text, words, said or "")), abilities.offered(text, words, said or "")
        return self._checked[1]

    def _as_though_said(self, text: str, words: str) -> Reply | None:
        a = self.actions
        kept = (a.trace, a.heard, a.changing) if a else ()
        if self.settles(words):
            return None
        before = len(self.history), self.history[-1] if self.history else None
        reply = None
        always, stood = self.always_allow, self.always_allow.standing_in
        always.standing_in = stood or text
        try:
            reply = self.instant(words)
            if reply is None:
                decision = self.local_route(words)
                taught = self.pipelines and self.pipelines.teaching(words)
                if decision is None or decision.reason in (QUICK, "default route") or (decision.route == self.actions_route and not taught and not self._nothing_to_plan(words)):
                    return None
                reply = self.answer(words, decision)
        finally:
            always.standing_in = stood
            if a and (reply is None or reply.hand_over):
                a.trace, a.heard, a.changing = kept  # those words weren't the user's
            elif a and a.heard == words:
                a.heard = text
            if self.history and self.history[-1][0] == words and (len(self.history), self.history[-1]) != before:
                was, now = self.history[-1], (text, self.history[-1][1])  # what they really said
                self.history[-1] = now
                if self._after_files is was:
                    self._after_files = now
                if self._weather_elsewhere[1] is was:
                    self._weather_elsewhere = (self._weather_elsewhere[0], now)
        if reply.hand_over or reply.details.get("local") in ("confirmation", "agreed", "repeat", "cache"):
            return None
        reply.details["known_words"] = words
        return reply

    def known_after_all(self, text: str, reply: Reply) -> Reply:
        """A feature was meant, and the words for it weren't understood or aren't what was asked for: he asks whether they want the one that
        comes nearest, or else plans it once more without it."""
        words = known_as.heard(reply.known_words)
        said = self._ask_if_meant(text, words) or self._lacking(words)
        if not said and self.actions and not self._not_that:
            self._not_that = words
            try:
                again = self.answer(text, self.takes_over(reply.decision))
            except CodexError as e:
                print(f"  -> couldn't plan it again ({e.kind})")
            else:
                if not again.hand_over:
                    return replace(again, details={**reply.details, **again.details, "not_that": words})
            finally:
                self._not_that = ""
        said = said or abilities.not_followed(self.guide, text, words)
        self.history.append((text, said))
        return Reply(text=said, spoken=said, decision=reply.decision, model=reply.model, details=reply.details)

    def _lacking(self, words: str) -> str:
        f = abilities.whose(words)
        return abilities.not_followed(self.guide, "", words) if f and abilities.lacks(self.guide, f) else ""

    def _ask_if_meant(self, text: str, words: str) -> str | None:
        """ "Do you want me to ...?" about the known wording that came nearest to what they said, which a yes then does. None if there is none."""
        a, offer = self.actions, self._offered if self._checked[0] == (text, words, self._before_this()) else ""
        f = offer and abilities.whose(offer)
        if not f or not a or a.awaiting() or self.on_schedule:  # another question waits, or nobody is there to answer
            return None
        if abilities.lacks(self.guide, f):
            return abilities.not_followed(self.guide, text, offer)

        def go():
            done = self._as_though_said(text, offer)
            if done is None:
                return abilities.not_followed(self.guide, text, offer)
            if done.card and self.stage:
                self.stage.put_up(**done.card)
            return done.spoken
        return a._ask(f"I can {f.can}. Do you mean “{offer}”, {self.cfg.raw.get('user_name', 'sir')}?", go, about=offer, lightly="any" if abilities.may_say(text, offer) else "")

    def may_be_wrong(self, text: str, said: str) -> bool:
        """Whether an answer that begins like this denies something he may well have, so that it isn't said before it is checked."""
        return bool(self.actions) and abilities.denies(said) and bool(abilities.about(text, said))

    def _own_feature(self, words: str) -> tuple[str, str]:
        """The same as one step of several: (kind, what to say) for actions/runner.py."""
        from .actions import ActionError

        a = self.actions
        if self.cast.wants(words):
            raise ActionError(f"Say “{words}” by itself for that one.")
        kept, before = (a.trace, a.heard, a.changing), a.pending
        try:
            reply = self.in_known_words(a.heard, words)
        finally:
            a.trace, a.heard, a.changing = kept
        if reply is None:
            words = known_as.heard(words)
            question = self._ask_if_meant(a.heard, words)
            if question and a.awaiting():
                return "ask", question
            raise ActionError(question or abilities.not_followed(self.guide, a.heard, words))
        if reply.card and self.stage:
            self.stage.put_up(**reply.card)
        return "ask" if a.awaiting() and a.pending is not before else "data", reply.spoken  # the steps after it wait for the answer

    def takes_over(self, was: Decision) -> Decision:
        """The route for a request whose answer was a hand-over."""
        return Decision(self.actions_route, "needs doing, not just answering", service=was.service)

    def _talk_in_full(self) -> list[tuple[str, str]]:
        """What was said lately, for "put it in a Word document"."""
        kept, whole = self._in_full
        return [(x[0], whole) if x is kept and whole else x for x in self.history]

    def _about_others(self) -> bool:
        """Whether answers just now may be drawn from what other people wrote: what was highlighted or read aloud, or a report."""
        return any(it and it.recent() for it in (self.selection, self.research, self.deals, self.scam_check, self.legion)) or self._just_read()

    def _before_this(self) -> list[tuple[str, str]]:
        """What was said just before, for a check of what they ask for now (abilities.lately)."""
        others = self._about_others()
        return abilities.lately(self.history, lambda said, answered: others or bool(self._really_done(said, answered)))

    def keep(self, text: str, reply: Reply):
        """Add an answer to the conversation (and the cache, where its route allows)."""
        if self.record.on and not self.on_schedule or self._dropped():
            return  # they went on, and it is being answered again
        route = self.cfg.routes[reply.decision.route]
        self.history.append((text, reply.spoken))
        self.recheck.note(text, reply)
        self._in_full = (self.history[-1], hidden(framed(reply.text), UNSEEN))
        brief = self.gaming and self.gaming.rule() or self.moods.current  # cut short for a game, or for the user's mood: not the answer to give another day
        about_text = self._about_others() or bool(self.lessons and self.lessons.about(text) or self.mind_maps and self.mind_maps.about(text))  # nor one drawn from a report
        in_another = self.tongues.now is not None  # nor one in the wrong language
        if self.cache and not self.cast.on and not in_another and not about_text and not brief and route.name in self.cache_routes and route.sandbox == "read-only" \
                and hidden(text) == text and hidden(reply.raw or reply.text) == (reply.raw or reply.text):
            self.cache.put(text, reply.raw or reply.text, route.name, reply.model)

    def local_route(self, text: str) -> Decision | None:
        """The route when it's clear without asking the router model, else None."""
        if self.guest.on:
            return None
        if self.recheck.wants(text):
            return self.recheck.decision()
        if self.teacher_comments and self.teacher_comments.wants(text):
            return Decision("writing" if "writing" in self.cfg.routes else self.fallback_decision().route, "editing in Word comments")
        if self._for_match(text):
            return self._match_route()
        if self.app_shortcuts and self.app_shortcuts.request(text):
            return self.app_shortcuts.decision()
        if self._another_way(text):
            return Decision(self.actions_route, "another way")
        if sheet := self._sheet_decision(text):
            return sheet
        if mock := self._mock_decision(text):
            return mock
        photo = self._sketch_decision(text) or self._photo_decision(text)
        if photo:
            return photo
        if cards := self._card_decision(text):
            return cards
        council = self._council_decision(text) or self._character_decision(text)
        if council:
            return council
        debate = self._mind_map_decision(text) or self._review_decision(text) or self._debate_decision(text)
        if debate:
            return debate
        pointing = self._pointing(text)
        if pointing:
            return pointing
        if self.pdf_jobs and self.pdf_jobs.request(text):
            return Decision(self.actions_route, "marking a PDF")
        if self._shown_job(text):
            return Decision(self.actions_route, "something you've shown me")
        looked_for = self._scam_decision(text) or self._had_open_decision(text) or self._video_decision(text) or self._page_decision(text) or self._finish_decision(text) or self._new_pc_decision(text)
        if looked_for:
            return looked_for
        if self._whom_they_mean(text):
            return Decision(self.actions_route, "a message to someone")
        corrected = self._correction(text)
        if corrected:
            return corrected
        if self._again_and_again(text):
            return Decision(self.actions_route, "a job to repeat")
        if self._one_job(text):
            return Decision(self.actions_route, "a job for later")
        if self._errand_job(text):
            return Decision(self.actions_route, "a longer job")
        if self._reacts(text):
            return Decision(self.actions_route, "something to do when something happens")
        if self._own_version(text):
            return Decision(self.actions_route, "about my own version")
        if self._to_watch(text):
            return Decision(self.actions_route, "a page to watch")
        if self._to_show(text):
            return Decision(self.actions_route, "something to show")
        if self._to_mix(text):
            return Decision(self.actions_route, "a playlist to make")
        if self._to_print(text):
            return Decision(self.actions_route, "printing a document")
        if self._on_files(text):
            return Decision(self.actions_route, "a job on your files")
        return explain_later.decision(self, text) or self._past_decision(text) or self._ia_decision(text) or self._quiz_decision(text) or self._about_selection(text) or self._vault_decision(text) or self.actions_decision(text) or \
            self._still_asking() or self.screen_question(text) or self.board_question(text) or decide_locally(text, self.cfg, self._open_email_hint())

    def fallback_decision(self) -> Decision:
        name = self.cfg.router.get("fallback_route", next(iter(self.cfg.routes)))
        return Decision(name if name in self.cfg.routes else next(iter(self.cfg.routes)), "default route")

    def _nothing_to_plan(self, text: str):
        """The action for a request that is plain without a model, or None."""
        if whom := self._whom_they_mean(text):
            return whom
        if changed_mind(text):
            return self._on_files(text) if corrected_measure(text) else None
        if self._shown_job(text):
            return self._shown_job(text)
        if self._again_and_again(text) or self._corrected(text):
            return None
        if job := self._one_job(text) or self._errand_job(text):
            return job
        if self._reacts(text):
            return self._to_react(text)
        if job := self._bill_reminder(text) or self._group_job(text):
            return job
        showing = self._to_show(text)
        if showing:
            return showing if showing.target else None  # "a picture of it" takes the conversation
        mix = self._to_mix(text)
        if mix:
            return mix if mix.text else None  # "make me a playlist", of what they were just talking about
        return self._own_version(text) or self._to_watch(text) or self._on_files(text) or (self.projects.understand(text) if self.projects else None) or self._unlinked(text) or \
            self.actions.school_question(text) or self.actions.health_question(text) or \
            (self._window_job(text) if self._about_windows(text) else None) or \
            self._message(text) or self._reads_chats(text)

    def _plan_prompt(self, request: str, lesson: bool = False, progress: str = "") -> str:
        from .actions import planner_prompt

        if self.actions.recent_draft() and self.actions.changing in (None, self.actions.last_draft):
            before = self.actions.last_draft
            self.actions.refresh_draft()  # with whatever the user typed into it themselves
            if self.actions.changing == before:
                self.actions.changing = self.actions.last_draft
        prompt = planner_prompt(request, user=self.cfg.raw.get("user_name", "sir"),
                                name=known_as.name(), history=self.history.for_plan(),
                                real_name=str(self.cfg.raw.get("user_real_name", "") or "").strip(),
                                changing=self.actions.changing or "",
                                recent=self.actions.last_draft if self.actions.recent_draft() else "",
                                gone=self.actions.draft_sent(),
                                earlier=self.history.earlier(), signature=self.actions.signer.name(),
                                weather=self._weather_now(),
                                undone=_steps_json(self.actions.undone()), timers=self.reminders.about() if self.reminders else "", own_jobs=own_jobs.about(self),
                                last_email=self._last_email(), deeds=self.deeds.about(),
                                notes=self.notes.text() if self.notes else "", progress=progress,
                                memory=self._recall(request) if self.memory else "",
                                recipes=self.pipelines.recipes(request) if self.pipelines and not lesson and not progress else "",
                                screen=getattr(self.actions, "screen", None) is not None,
                                aside=bool(getattr(getattr(self.actions, "screen", None), "own", None) and self.actions.screen.own.on),
                                projects=self.projects.names if self.projects else (),
                                school=self.actions.toddle is not None, hand_in=self.actions.hand_in is not None,
                                profiles=self.actions.profiles.about(),
                                display=self.stage.about() if self.stage else None, files=self.files is not None,
                                sound=self.actions.sound.about() if self.actions.sound else None,
                                other=self.other.about() if self.other else "",
                                lights=bool(self.actions.lights and self.actions.lights.offered),
                                health=self.actions.health is not None, repairs=self.pc_fixer is not None, updates=self.actions.updates is not None,
                                windows=self.workspaces is not None, messages=self.actions.messages is not None, chats=bool(self.actions.messages and self.actions.messages.chats), replies=self.actions.replies is not None, inbox=self.inbox is not None, people=self.actions.people is not None, gather=self.actions.gather is not None, answers=self.actions.answers is not None, busy=self.actions.busy is not None, hands_free=self.actions.hands_free is not None,
                                my_notes=self.my_notes is not None, corrections=self.corrections is not None,
                                later=self.later.about() if self.later else None,
                                orders=self.orders is not None, trackers=self.trackers.about() if self.trackers else None, group_projects=self.group_projects.about() if self.group_projects else None, bills=self.bills is not None, trips=self.trips.about() if self.trips else None, reading=self.aloud is not None,
                                research=self.research.brief() if self.research else None, deals=self.deals is not None, vaults=self.vault_maker.about() if self.vault_maker else None, making=self.maker.about() if self.maker else None, workshop=self.workshop.about() if self.workshop and self.stage else None, lab=self.lab.about() if self.lab and self.stage else None, dreams=self.dreams.about() if self.dreams and self.stage else None, gadgets=self.gadgets.about() if self.gadgets and self.stage else None, podcasts=self.podcasts.brief() if self.podcasts else None, palaces=self.palaces.about() if self.palaces and self.stage else None,
                                skills=self.skills.brief() if self.skills else None, errands=self.errands.brief() if self.errands else None, missions=self.missions.about() if self.missions and self.stage else None, watching=self.on_watch is not None,
                                repeats=self._repeats_now() if self.repeats else None, one_jobs=self.one_jobs.about() if self.one_jobs else None, reactions=self.reactions.about() if self.reactions else None, leaving=bool(self.leaving), pages=self.pages is not None, paper=self.paper is not None, pictures=self.pictures is not None and self.stage is not None, solids=self.solids is not None and self.stage is not None, globe=self.globe is not None, playlists=self.playlists is not None, file_jobs=self.file_jobs is not None, file_moves=self.file_moves is not None, looks=self.looks is not None, shown=self.shown.about() if self.shown else "",
                                plugins=self.plugins.brief() if self.plugins else None,
                                features=None if progress or self.quizzing() or self.noting() else self._own_features)
        if getattr(self.actions, "mailboxes", None):
            prompt += ("\nFor Gmail use its connected ChatGPT plugin first if listed, otherwise use the email actions. "
                       "For ordinary mail use the email actions. The configured mailbox is selected locally. "
                       "Web Gmail can only check, search, read, draft for one address or reply to the sender. "
                       "Never use screen, links or typing for these or for Google sign-in. Gmail results are private and unavailable for planning.")
        if self.perhaps_not_me:
            prompt = f"{prompt}\n\n{ASIDE.format(where=', which goes in say, with no actions,')}"
        if self.added:
            prompt = f"{prompt}\n\n{ADDED.format(more=self.added)}"
        if not progress and (reference := self.history.reference()) and self._ways_here():
            prompt = f"{prompt}\n\n{reference}"
        if not progress and follow_step.number(request):
            prompt = f"{prompt}\n\n{follow_step.GUIDANCE}"
        if self._not_that:
            prompt = f"{prompt}\n\n{abilities.NOT_THAT.format(own=abilities.OWN, words=self._not_that)}"
        if self.cast.about_plans():
            prompt = f"{self.cast.about_plans()}\n\n{prompt}"
        if self.quizzing():
            prompt = f"{self._bout_on().about() if self.debating() else self.quiz.about()}\n\n{prompt}"
        if self.tongues.about():
            prompt = f"{prompt}\n\n{self.tongues.about()}"
        return prompt

    def _own_features(self, tools) -> str:
        self._plan_tools = tools
        return abilities.for_plans(self.guide, tools)

    def plan_ahead(self, text: str, service: str = "", wanted: bool = False):
        """Start planning `text` while it is still being settled whether it is a job for the PC at all. A plan does nothing by
        itself: _act uses it only if it comes to ask the very same thing, and otherwise it is thrown away.
        wanted: it has just been settled that it is one, so this only saves waiting for what he is saying meanwhile."""
        if self.record.takes(text):
            return
        if self.show_first and self.show_first.before_dispatch(text):
            return
        if wanted and self._ahead and self._ahead.text == text:
            return
        self._ahead = None
        if not self.actions or self.actions_route not in self.cfg.routes or self._changing() or self.quizzing() or self._another_way(text) or \
                not self.cfg.router.get("answer_while_routing", True):
            return
        if (self.pdf_jobs and self.pdf_jobs.request(text)) or self._nothing_to_plan(text) or (self.pipelines and self.pipelines.teaching(text)):
            return
        decision = Decision(self.actions_route, "planned ahead", service=service)
        chosen = self.chosen(decision)
        if not wanted and (self.services.pacing.active(chosen.service) or self.services.used(chosen.service, chosen.model) >= AHEAD_UNTIL):
            return
        self._ahead = _Ahead(self, text, chosen, service)

    def drop_ahead(self):
        """The request was called off, so the plan for it isn't wanted either."""
        ahead, self._ahead = self._ahead, None
        if ahead:
            ahead.waiting.leave()

    def likely_job(self, text: str) -> bool:
        """Whether a short remark that would go to the chat model may well be a job for the PC: "drop my needle on my headset", or
        after another job just "up". The chat model would hand it over, but only after its own two or three seconds. (In
        the user's logs four in ten of these were jobs, and those were the slowest thing he did.)"""
        said = re.sub(r"^(?:(?:hey|ok|okay)\s+)?jarvis[,.!]?\s*", "", text.strip().lower())
        after_a_job = bool(self._job_said and self.history and self._job_said == self.history[-1][0])
        if (not after_a_job and len(said.split()) < JOB_WORDS) or QUESTION.match(said) or _JUST_TALK.fullmatch(said):
            return False
        # "Could you explain ..." is still a question. Don't start a PC plan beside the answer.
        from .actions.runner import plain

        question = plain(said).lower()
        return not QUESTION.match(question) and not question.startswith("explain ")

    def _ask_for_plan(self, prompt: str, decision: Decision, route: Route, request: str = ""):
        """The model's plan, and whether it was started ahead. That one is used only if it was asked just this."""
        from .actions import PLAN_SCHEMA
        from .actions.runner import READ_PLAN, with_music, wont_play

        ahead, self._ahead = self._ahead, None
        chosen = self.chosen(decision)
        if ahead and ahead.asked(prompt, chosen):
            got, early = ahead.answer(), True
        else:
            got, early = self.services.ask(route, chosen, prompt, asked=decision.service, sandbox="read-only", output_schema=PLAN_SCHEMA), False
        model_answers.read(got.text, READ_PLAN)
        wrongly = wont_play(got.text, request)
        if wrongly and (mended := with_music(got.text, request)):
            print("[plan] It said it can't play music; the song is taken from what was asked.")
            return replace(got, text=mended), early
        if wrongly:  # nothing of it has been done yet
            print("[plan] It said it can't play music; asking once more.")
            try:
                again = self.services.ask(route, chosen, f"{prompt}\n\n{wrongly}", asked=decision.service, sandbox="read-only", output_schema=PLAN_SCHEMA)
                model_answers.read(again.text, READ_PLAN)
                return again if not wont_play(again.text, request) else got, early
            except Exception as e:  # the first plan still has the rest of it
                print(f"[plan] {e.__class__.__name__}: {e}")
        return got, early

    def _plan_the_rest(self, request: str, plan, decision: Decision, route, log: list):
        """What is left of a request, planned now that its first steps have found out what that depends on (steps.py)."""
        from .actions.runner import parse_plan, second_plan

        waited = time.monotonic()
        got, _ = self._ask_for_plan(self._plan_prompt(request, progress=second_plan(plan)), decision, route, request)
        log.append({"plan": got.text, "plan_s": round(time.monotonic() - waited, 3)})
        return parse_plan(got.text)

    def _act(self, text: str, decision: Decision, route) -> Reply:
        """Ask the model for a plan of PC/Outlook actions, then carry it out here."""
        from .actions import Plan, parse_plan
        from .actions.runner import ANOTHER_EMAIL

        # A routing decision can outlive the request. Never let an expired retry
        # fall through to a fresh, unrestricted plan, even after a restart.
        way = None
        if decision.reason == "another way" or self._another_way(text):
            refusal = self.ways.refusal() if self._another_way(text) and self._ways_here() else "I'm not sure what went through. Please check first."
            if refusal:
                self.actions.trace = []
                return self._did(text, refusal, "another way", "another_way")
            way = self.ways.again()
        elif self.show_first and self.show_first.always and self.show_first._source() and not (self.pipelines and self.pipelines.teaching(text)):
            return self._preview(text, self.show_first.prepare(text, automatic=True))
        known = self._nothing_to_plan(text) if not way and self.actions.changing is None else None
        if known:  # nothing to plan
            if self.offline_later and self.services.offline_since and known.tool in ("whatsapp_read", "school", "hand_in", "make_playlist"):
                raise CodexError("There is no internet connection.", "offline")
            self.actions.rewording = ""
            self.settle()
            self._asked_at = 0.0
            self.actions.trace = []
            said = self._private_choice(self.actions.run(Plan(actions=[known], plain=True)))
            if known.tool == "split_bill":
                return self._bill_reply(said, decision)
            if known.tool == "person_brief" and known.text == "birthday" and hidden(said) != said:
                return self._contact_reply(text, said, decision)
            spoken = clean_for_speech(said)
            self.history.append((text, spoken))
            self._keep_steps(text)
            if known.tool == "whatsapp_read" and self.said_aloud and self.actions.last_moment.source == "voice":
                lock = getattr(self.stage, "lock", None)
                if lock and lock.up and getattr(lock, "since", None) and not self._from_elsewhere():
                    self._lock_chat = (self.history.at, lock.since)
            if known.tool in ("file_job", "file_move") or known.tool == "edit_media" and self.file_jobs.edits.requested(self.deeds.group):
                self._after_files = self.history[-1]
            model, local = {"school": ("Toddle", "school"), "hand_in": ("Toddle", "hand_in"), "pc_health": ("instant", "health"), "own_version": ("instant", "version"), "one_job": ("instant", "one_job"), "when_happens": ("instant", "reaction"), "watch_page": ("instant", "page_watch"), "pictures": ("instant", "pictures"), "model_3d": ("instant", "model_3d"), "dream_world": ("instant", "dream_world"), "globe": ("instant", "globe"), "mission": ("instant", "mission"), "make_playlist": ("instant", "playlist"), "file_job": ("instant", "file_job"), "edit_media": ("instant", "edit_media"), "file_move": ("instant", "file_move"), "desktop_look": ("instant", "desktop_look"), "shown_task": ("instant", "shown"),
                            "arrange_windows": ("instant", "windows"), "message": ("instant", "message"), "mac_texts": ("instant", "mac_texts"), "whatsapp_read": ("instant", "whatsapp"),
                            "whatsapp_alerts": ("instant", "whatsapp"), "reply_owed": ("instant", "replies"), "reply_ideas": ("instant", "replies"), "inbox_sort": ("instant", "inbox"), "person_brief": ("instant", "people"), "find_time": ("instant", "find_time"), "get_answer": ("instant", "get_answer"), "busy_replies": ("instant", "busy_replies"), "hands_free": ("instant", "hands_free"), "group_project": ("instant", "group_projects"), "split_bill": ("instant", "bills")}.get(known.tool, ("Claude", "project"))
            if known.tool == "message" and known.target == "imessage":
                local = "mac_texts"
            if known.tool == "message" and known.subject:  # when it is to go
                local = "send_later"
            if known.tool == "shown_task" and known.target == "rest":
                local = "the_rest"
            tour = self.solids.tour if known.tool == "model_3d" and self.solids and not self.tongues.about() else None
            if tour:
                self.solids.tour = None
            return Reply(text=said, spoken=spoken, decision=decision, model=model,
                         details={"local": local, "steps": list(self.actions.trace)}, board=tour)
        alone = self.actions.changing is None and not self._still_asking() and not self._resumes(text)
        lesson = self.pipelines.teaching(text) if self.pipelines and self.actions.changing is None else None
        request = lesson[1] if lesson else text  # teaching: plan what it should do, but don't do it
        if way:
            request = self.actions.heard = way.request
        prompt = self._retry_prompt(way) if way else self._plan_prompt(request, bool(lesson))
        self.actions.redoing = self.actions.changing is not None and not ANOTHER_EMAIL.search(text)
        self.actions.rewording = text if self.actions.redoing else ""
        if not self.actions.redoing:
            self.actions.changed_from = None
        self._failed_change, self.actions.changing = self.actions.changing, None  # kept if the model call fails
        if WRITES_EMAIL.search(text) and hasattr(self.actions.outlook, "get_ready"):
            self.actions.outlook.get_ready()  # the email is written meanwhile
        if self.actions.messages and self.actions.messages.whatsapp and re.search(r"\bwhat'?s ?app", text, re.I):
            self.actions.messages.whatsapp.get_ready()
        waited = time.monotonic()
        try:
            got, ahead = self._ask_for_plan(prompt, decision, route, request)
        except model_answers.OddAnswer:
            self.actions.trace = []
            return Reply(model_answers.SORRY, model_answers.SORRY, decision, "instant")
        except CodexError:
            if not way:
                raise
            self.actions.trace = []
            self.ways.tried_again([])
            said = "I couldn't reach the planner. I haven't tried another action."
            return self._did(text, f"{said} {self.ways.refusal()}".strip(), "another way", "another_way")
        self.settle()
        waited = round(time.monotonic() - waited, 3)
        self.services.answered = got.route.service
        raw = got.text
        self._failed_change = None
        self.actions.trace = []
        plan, more = parse_plan(raw), []
        if way:
            if not self._ways_here() or self.ways.refusal() or self.ways.request != way.request:
                return self._did(text, "I'm not sure that request is still current. I left it alone.", "another way", "another_way")
            plan = way.one(plan, self.ways.tried, self.actions.pc)
        denied = ""
        if not lesson and not way and not plan.actions:
            again = abilities.second_look(self.guide, text, plan.say or "I'm not sure how to do that.", re.findall(r"^- (\w+): ", prompt, re.M))
            if again:  # he was about to deny something he may well have
                denied = plan.say
                try:
                    got, _ = self._ask_for_plan(f"{prompt}\n\n{again}", decision, route)
                    raw, plan = got.text, parse_plan(got.text)
                except CodexError as e:
                    print(f"(couldn't check what I was about to deny: {e})")
        if not lesson and len(plan.actions) == 1 and plan.actions[0].tool == abilities.OWN and not plan.later:
            return Reply(text="", spoken="", decision=decision, model=got.route.model, raw=raw, hand_over=True, known_words=plan.actions[0].target or text,
                         details={**_who(got), "plan": raw, "plan_s": waited, **({"denied_first": denied} if denied else {})})
        if self.perhaps_not_me and not plan.actions and NOT_ME.search(plan.say):
            return self._not_me(text, decision, got.route.model, raw)
        self._asked_at = time.time() if not lesson and not plan.actions and "?" in plan.say else 0.0
        if lesson:
            said = self.pipelines.teach(*lesson, plan.actions)
        else:
            if self.stage:
                self.stage.source = got.route.model
            self.actions.planned(plan, resuming=self._resumes(text))
            plan.rethink = lambda so_far: self._plan_the_rest(request, so_far, decision, route, more)
            self.actions.briefs_aloud = len(plan.actions) == 1 and not plan.later and not self.on_schedule  # nothing else to say or do around it
            self.actions.briefed = None
            try:
                said = self.actions.run(plan)
            finally:
                self.actions.briefs_aloud = False
            said = self._private_choice(self.actions.once_more(text) or said)
            if self.bills and any(a.tool == "split_bill" for a in plan.actions):
                return self._bill_reply(said, decision, got.route.model)
            if way:
                self.ways.tried_again(self.actions.trace)
                if self.actions.awaiting():
                    self.actions.pending.retry, self.actions.pending.allow = True, ""
                else:
                    warning = self.ways.refusal()
                    if self.ways.gone and not warning:
                        warning = "I'm not sure what else went through. Please check. I left that part alone."
                    said = f"{said} {warning}".strip()
            elif self.ways and not plan.later and not self.actions.awaiting() and self._ways_here():
                self.ways.note(text, self.actions.trace)
                if self.ways.by_himself_now():
                    said = self._by_another_road(said, decision, route, more)
            if self.pipelines and not plan.later and not way:  # an alternative to one step must not replace the whole routine
                # Only a question asked by this task, not an email still waiting from before.
                asked = any(s.get("result") == "ask" for s in self.actions.trace)
                waiting = asked and self.actions.awaiting()
                self.pipelines.observe(request, plan.actions, self.actions.trace,
                                       self.actions.pending.question if waiting else None, alone)
                news = "" if waiting else self.pipelines.announce()  # never after "Shall I send it?"
                said = f"{said} {news}".strip()
        if got.switched and decision.service:  # they asked for one by name
            said = f"{decision.service} isn't available, so I asked {got.route.service}. {said}"
        spoken = clean_for_speech(said)
        begun = None if lesson else self.actions.briefed
        if begun and begun[0] in said:  # it greets by itself, so not the plan's own greeting as well
            said = said[said.index(begun[0]):]
            spoken = clean_for_speech(said)
        if begun and begun[1] != begun[0]:  # a briefing he is already in the middle of
            aloud = clean_for_speech(f"{begun[1]}{said.partition(begun[0])[2]}")
            self.history.append((text, spoken))
            self._keep_steps(text)
            return Reply(text=said, spoken=aloud, decision=decision, model=got.route.model,
                         details={**_who(got), "plan": raw, "plan_s": waited, "began_s": self.briefing.began, "steps": list(self.actions.trace)})
        self.history.append((text, spoken))
        self._keep_steps(text)
        if not lesson and any(a.tool == "edit_media" for a in plan.actions) and self.file_jobs and self.file_jobs.edits.requested(self.deeds.group):
            self._after_files = self.history[-1]
        return Reply(text=said, spoken=spoken, decision=decision, model=got.route.model,
                     details={**({"local": "another_way"} if way else {"plan": raw}), **_who(got), "plan_s": waited, **({"plans_after": more} if more else {}), **({"planned_ahead": True} if ahead else {}), **({"denied_first": denied} if denied else {}), "steps": list(getattr(self.actions, "trace", []))}, board=self._planned_walk(said, plan))
