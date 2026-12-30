"""Jarvis with everything switched on at once, and stand-ins for all he could touch: who takes which request?"""
import copy
import functools
import random
import types
from datetime import datetime, timedelta
from pathlib import Path

import live_tasks
import test_aloud
import test_ia
import test_memory
import test_research
import test_plugins
import test_skills
import test_updates
import test_workspaces
from test_trips import AMMAN, TUESDAY, Sky

from jarvis import my_games
from jarvis.config import SETTINGS, load_config
from jarvis.cut_off import Doing
from jarvis.gaming import GameMode
from jarvis.hud import EventBus
from jarvis.headsup import make_headsup
from jarvis.hud.captions import Captions
from jarvis.mail_alerts import MailAlerts
from jarvis.messages import understand
from jarvis.morning_check import Check, MorningCheck
from jarvis.research import Research
from jarvis.update_reminders import UpdateReminders
from jarvis.weather import WeatherService


class MessageMic:
    def __init__(self):
        self.takes, self.heard, self.sent = 0, [], []
        self.status = "sent"

    def check(self):
        pass

    def review(self, data=None):
        from test_voice_audio import opus

        if data is None:
            self.takes += 1
            data = opus(frequency=300 + self.takes * 20)
        self.heard.append(data)
        return data

    def upload(self, to, path, *, recording):
        self.sent.append((to, path.read_bytes(), recording))
        if isinstance(self.status, Exception):
            raise self.status
        return self.status


class Printer:
    """Only an in-memory queue, including when the tests run on a PC with real printers."""
    def __init__(self):
        self.devices = [{"name": "Home Ink", "default": True}]
        self.sent, self.jobs, self.cancelled = [], {}, []
        self.after = lambda: None

    def printers(self):
        return [dict(p) for p in self.devices]

    def check(self, p, request):
        return []

    def submit(self, p, request, path, title, options):
        from jarvis.print_queue import Receipt

        self.sent.append((p["name"], request, path.read_bytes()))
        self.jobs[Receipt(p["name"], len(self.sent), title)] = ""
        self.after()
        return len(self.sent)

    def job(self, receipt, cancel=False):
        if cancel and receipt in self.jobs:
            self.cancelled.append(receipt)
            del self.jobs[receipt]
            return "cancelled"
        return self.jobs.get(receipt)


@functools.cache
def _defaults():
    """One template per worker. Tests change even nested settings and routes."""
    return load_config(live_tasks.ROOT / "config.yaml")


def everything(folder: Path, monkeypatch, facts=("I play padel on Sundays",), *, mac_wallpaper=False, only="claude", mac_rewind=None, windows_box=False):
    """(brain, what was done). A model call fails the test."""
    def no_model(*a, **k):
        raise AssertionError("no model is needed")
    from jarvis.actions.windows import Desktop

    monkeypatch.setattr(Desktop, "windows", lambda self: [])  # what is open on the computer of whoever runs this is nobody's business
    monkeypatch.setattr(Desktop, "front", lambda self: 0)
    # Always read a local override afresh. Otherwise only the copy reaches a test.
    cfg = None if (live_tasks.ROOT / SETTINGS).exists() else copy.deepcopy(_defaults())
    brain, _ = live_tasks.make(folder, only, ask=no_model, cfg=cfg)
    if mac_wallpaper:
        from jarvis.hud.wallpaper import Wallpaper

        app = types.SimpleNamespace(app=lambda: Path("Jarvis.app"), by_app=True)
        brain.stage.wallpaper = Wallpaper(EventBus(), folder / "wallpaper", mac=app)
    brain.settings.quick_open = lambda pin: True
    brain.settings.windows_box = windows_box
    brain.settings.mac_menu = not windows_box  # stand in for either host without opening a window

    from test_mac_contacts import Book

    brain.mac_contacts.reader = Book()  # never ask macOS for access, even on a Mac

    from jarvis.usage import Meter

    reset = datetime.now().timestamp() + 2 * 86400
    if brain.services.claude:
        brain.services.claude.read_usage = lambda: [Meter("weekly_all", 40, reset)]

    # Even a readiness check must never inspect a real open presentation.
    from jarvis.actions.pc import ActionError

    def no_deck(*args):
        raise ActionError("No presentation is open.")

    def no_prompter(text):
        raise OSError("No reading window in this test.")

    brain.live_show.prompter.window = no_prompter
    brain.live_show.connect = no_deck
    if brain.live_show.open_decks:
        brain.live_show.open_decks = no_deck
    hands = brain.actions
    # App triggers need a record or None, not the generic fake PC's spoken answer.
    hands.pc._app = lambda name: live_tasks.find_app(name, live_tasks.APPS)
    from jarvis.mail_thread import Sent

    hands.outlook.sent_mail = lambda: [Sent("thread", "Nila Vale", "nila@example.com", "Lab notes", (datetime.now() - timedelta(hours=2)).isoformat())]
    hands.outlook.mail_responses = lambda sent: ["waiting"] * len(sent)
    brain.chase_emails.draft = no_model
    from jarvis.ask_group import make_group_questions
    from jarvis.voice_send import VoiceSender

    # A user's selection lives outside Jarvis's private workspace.
    brain.cfg.codex["workspace"] = str(folder / "workspace")
    brain.voice_sender = VoiceSender(brain)  # restart and upload must see the same private folder
    hands.group_questions = make_group_questions(brain.cfg, hands, brain._can_ask_group)
    # Use the same contacts and real confirmation path. No sound devices or live chat.
    brain.voice_sender.mic = MessageMic()
    wa, mic = hands.messages.whatsapp, brain.voice_sender.mic
    def attach(original):
        return lambda to, path, **kw: mic.upload(to, path, **kw) if kw.get("recording") else original(to, path)
    wa.send_file_to, wa.send_file = attach(wa.send_file_to), attach(wa.send_file)

    brain.double_photos.pictures = lambda: folder / "review-album"  # never the computer's real photo collection
    brain.double_photos.pictures().mkdir(exist_ok=True)
    brain.double_files.usual = lambda: {name.lower(): folder / "review-files" / name for name in ("Downloads", "Desktop", "Documents", "Pictures")}
    for path in brain.double_files.usual().values():
        path.mkdir(parents=True, exist_ok=True)

    from keyboard_desk import Desk
    from jarvis.wrong_keyboard import Keyboard

    brain.wrong_keyboard = Keyboard(brain, Desk())
    monkeypatch.setattr("jarvis.online.verified", lambda: True)
    hands.outlook.apple = types.SimpleNamespace(configured=True)  # enable Mail's phrases alongside every other feature
    brain.self_backup.screen = lambda *args: None  # cancel the local file picker, never open a real window
    (folder / "ia").mkdir()
    test_ia.put(folder / "ia" / "pc", "Mhd - Econ IA V2.docx", 1)
    test_ia.put(folder / "ia" / "pc", "Mhd - Physics IA draft.docx", 3, text="The biggest weakness of the method was the ruler, read to 1 mm.")
    test_ia.put(folder / "ia" / "pc", "History essay on Suez.docx", 9, text="Eden was sure of American support, and that was his first mistake.")
    ias, opened = test_ia.helper(folder / "ia")
    ias.focus = brain.focus
    brain.ias = hands.ias = ias
    if brain.lab_results:
        brain.lab_results.folder = folder / "Lab results"
    brain.files = hands.files = ias.files
    brain.files.stage = brain.stage

    def word_window():
        from jarvis.saved import Open
        from docx import Document

        path = folder / "Tides.docx"
        if not path.exists():
            d = Document()
            d.add_heading("Observations", 1)
            d.add_paragraph("The sea rose two centimetres.")
            d.save(path)
        return [Open("Word", path.name, str(path), False, True)]

    hands.saved.office = types.SimpleNamespace(open_now=word_window, silent=[])
    brain.stage.stars = lambda: {"vaults": [{"name": "Physics", "stars": [[1, 0, 0, 3]], "links": []}]}
    (folder / "ws").mkdir()
    ws, desk, _ = test_workspaces.make(folder / "ws")
    desk.add("chrome.exe", "News")
    desk.add("Spotify.exe", "Spotify")
    ws.focus, ws.toddle = brain.focus, hands.toddle
    brain.workspaces = hands.workspaces = ws
    import test_fix_pc
    from jarvis.repairs import Repairs

    brain.use_repairs(Repairs(test_fix_pc.Side(), settle=0, sleep=lambda s: None))  # a computer where all is well
    import test_subtitles

    brain.subtitles = test_subtitles.make(folder)  # the all-features PC, with stand-ins for its ears and overlay
    from jarvis.own_monitor import OwnMonitor

    hands.screen.own = OwnMonitor(desk, hands.pc, file=folder / "own_monitor.json", pick=ws._pick)
    from jarvis.hud.easy import Easy

    brain.stage.easy = Easy(EventBus())
    from jarvis.whats_open import Eyes, WhatsOpen

    brain.whats_open = ws.whats_open = WhatsOpen(Eyes(desk), file=folder / "open.json")
    from jarvis.had_open import make_had_open

    brain.use_had_open(make_had_open(brain.cfg, brain, brain.services))
    from jarvis.my_day import make_my_day

    brain.my_day = make_my_day(brain.cfg, brain, keep=False)
    from jarvis.clean_junk import Loose
    from jarvis.clean_slate import make_clean_slate

    brain.clean_slate = make_clean_slate(brain.cfg, brain, native=False)
    brain.clean_slate.look_for_junk = lambda: ([], Loose())  # the folders of whoever runs this are left alone
    brain.reminders.now = lambda: datetime.now().replace(hour=15, minute=0)  # "at 9 tonight" is still to come, whenever this runs
    brain.deeds.now = lambda: brain.reminders.now()  # one clock, or a timer set at 3 PM is long over by the evening
    Sky(monkeypatch)
    brain.repeats.now = brain.later.now = lambda: TUESDAY
    brain.trips.weather, brain.trips.now = WeatherService("Amman"), lambda: TUESDAY
    brain.trips.weather._place = AMMAN
    (folder / "mem").mkdir()
    memory, _ = test_memory.taught(folder / "mem", *facts)
    brain.use_memory(memory)
    from jarvis.corrections import Corrections

    brain.use_corrections(Corrections(folder / "corrections.json", no_model))
    from jarvis.taste import Tastes

    brain.use_taste(Tastes(folder / "taste.json", no_model))
    reading = test_aloud.aloud(folder, files=brain.files, vault=brain.vault)
    brain.use_aloud(reading)
    reading.show = brain.stage.reading
    from jarvis.needle import Needle
    from jarvis.run_out_file import Reader
    from jarvis.trackers import Trackers

    brain.needle = Needle(names=lambda: ["Gym", "Late Night Drive"])  # off in config.yaml
    brain.trackers = brain.briefing.trackers = hands.trackers = Trackers(now=lambda: TUESDAY)  # off in config.yaml
    brain.group_projects.now = lambda: TUESDAY
    brain.run_out.now = lambda: TUESDAY
    brain.run_out.read = Reader(brain, "sir", lambda: TUESDAY, by_eye=lambda shot: "")  # brain.files came after it was made
    brain.group_projects.ask = lambda prompt, schema: '{"jobs": [{"do": "the research", "size": 2, "stage": 1}, {"do": "the slides", "size": 2, "stage": 2}]}'
    brain.gaming = GameMode()
    brain.game_tuner.pc = types.SimpleNamespace(here=True, game=lambda: None, in_front=lambda: False, installed=lambda: [])  # a Windows PC with no game on
    brain.mods.side = types.SimpleNamespace(windows=True, installed=lambda: [], minecrafts=lambda: [], playing=lambda: "", newest=lambda: None)  # and none to put mods into
    brain.gaming.captions = Captions(brain.gaming, guarded=lambda game: False)
    brain.headsup = make_headsup(brain.cfg, brain, muted=lambda: False)
    from jarvis.second_look import make_second_look

    hands.second_look = make_second_look(brain.cfg, brain)
    web = test_research.Web(wait=True)  # never comes back, so it is always still going
    brain.check_references._go = lambda: None  # reference checks wait too, with no file or web calls
    brain.research = hands.research = Research(web, folder=folder / "reports", opener=opened.append, now=lambda: TUESDAY)
    import test_legion
    from jarvis.legion import Legion

    out = test_legion.Claude(wait=True)
    brain.legion = Legion(out.ask, out.think, folder=folder / "legion", opener=opened.append, now=lambda: TUESDAY)
    brain.legion._go = lambda: None
    brain.skills = hands.skills = test_skills.skills(folder / "skills", test_skills.FakeClaude({**test_skills.DONE, "question": "Which subject?"}))
    brain.skills._go = lambda: None  # never comes back either
    from jarvis.skill_maker import SkillMaker

    brain.skill_maker = SkillMaker(brain.skills, folder / "taught.json")
    brain.skill_maker.put("flashcards", "Short questions.")
    brain.skill_maker.put("essay-feedback", "What is weak.")
    brain.skills.phrases, brain.skills.theirs = brain.skill_maker.meant, lambda: brain.skill_maker.phrases
    brain.plugins = hands.plugins = test_plugins.plugins(folder / "plugins")
    brain.plugins._go = lambda: None
    from jarvis.own_sound import OwnSound

    brain.use_own_sound(OwnSound(EventBus()))
    import test_copied

    brain.use_copied(test_copied.make()[0])
    from jarvis.show_how import Look

    eyes = brain.screen_help.eyes  # live_tasks' drawn screen, here on a second monitor
    eyes.colour_at_pointer = lambda pc: (15, 76, 92)
    eyes.photo = lambda: Look(eyes.img.copy(), (-eyes.img.width, 0, 0, eyes.img.height), "chrome.exe", eyes.title)
    monkeypatch.setattr("jarvis.screenshot_reader.words", lambda *_: [])

    from jarvis.reusable_texts import Texts

    clips = brain.copied.desk
    clips.read_text = lambda selected: ("Away from school.", "") if selected else (clips.clip[1] or "", "")
    clips.paste_text = lambda text, html, window: clips.paste(text)
    brain.reusable_texts = Texts(folder / "texts.json", hands, clips)
    from jarvis.my_notes import MyNotes

    brain.use_my_notes(MyNotes(folder / "own" / "My notes.txt", start=opened.append))
    import test_lessons

    brain.lessons = test_lessons.make(folder / "school", opener=opened.append)[0]
    from jarvis import call_ears
    from jarvis.actions.windows import Window

    brain.lessons.timed = lambda audio: []
    brain.lessons.runner = hands
    def call_window(pc, app):
        exe = {"zoom": "zoom.exe", "discord": "discord.exe", "browser": "chrome.exe"}.get(app, "ms-teams.exe")
        return call_ears.Window(desk, Window(255, "Meeting", exe, pid=255), lambda pid: None)
    monkeypatch.setattr(call_ears, "find", call_window)
    brain.lessons.stop = lambda: "Stopped."  # nothing is listened to here
    import test_between

    brain.between = test_between.make()
    import test_discord_call

    brain.discord_call = test_discord_call.make()
    import test_replays

    brain.replays = test_replays.make(folder / "replays")[0]
    brain.replays._go = lambda: None
    import test_reels

    brain.reels = test_reels.make(folder / "reels")
    brain.reels._go = lambda: None
    import test_vault_maker

    brain.use_vault_maker(test_vault_maker.make(folder / "vault maker")[0])
    brain.vault_maker._go = lambda: None  # never gets going
    import test_maker

    brain.use_maker(test_maker.make(folder / "maker")[0])
    brain.maker._go = lambda: None
    import test_gadgets

    brain.use_gadgets(test_gadgets.gadgets(folder / "gadgets", stage=brain.stage)[0])
    brain.gadgets._go = lambda: None
    import test_podcast

    brain.use_podcasts(test_podcast.make(folder / "podcasts", vault=brain.vault, aloud=brain.aloud))
    test_podcast.with_one(brain.podcasts)
    brain.podcasts._go = lambda: None
    import test_palace

    brain.use_palaces(test_palace.make(folder / "palaces", stage=brain.stage, vault=brain.vault, quiz=brain.quiz))
    test_palace.with_one(brain.palaces)
    brain.palaces._go = lambda: None
    import test_deals

    brain.use_deals(test_deals.make(folder / "deals", opener=opened.append, browse=opened.append)[0])
    brain.deals._go = lambda: None
    import test_new_pc

    brain.use_new_pc(test_new_pc.make(folder / "new pc", here=test_new_pc.WINGET[:3], hands=brain.actions))
    brain.new_pc._go = lambda: None
    import test_scam_check

    route = brain.scam_check.route
    brain.use_scam_check(test_scam_check.make(folder / "scams")[0])
    brain.scam_check.route = route
    test_scam_check.in_front(brain.scam_check)
    import test_workshop

    brain.use_workshop(test_workshop.make(folder / "workshop", stage=brain.stage))
    import test_lab

    brain.use_lab(test_lab.lab(brain.stage))
    import test_dream

    brain.use_dreams(test_dream.dreams(test_dream.GLASS, test_dream.DRAGON, stage=brain.stage))
    import test_shown

    brain.use_shown(test_shown.make(folder / "shown.json")[0])
    from jarvis.the_rest_files import folder as list_folder

    batch = folder / "list"
    batch.mkdir()
    brain.shown.rest.snapshot = lambda watching=False: list_folder(batch)
    import test_phone

    brain.phone = test_phone.line(folder / "phone")
    brain.phone.buttons.deeds = brain.deeds
    brain.phone.pending = lambda: hands.pending  # the question actually shown on this page
    brain.phone.share.there = lambda: True  # stand in for the shortcut signed on a Mac
    brain.join_places()
    monkeypatch.setattr(brain.phone.places, "there", lambda: True)  # stand-in for the signed download
    brain.remote = brain._make_remote()
    brain.lay_table()
    from test_shared import Net

    from jarvis.shared import Shared

    brain.share(Shared(folder / "shared.json", folder / "shared-memory", syncthing=Net().at("pc")), brain.headsup)
    from jarvis.other_computer import OtherComputer

    from test_tab_cleaner import Browser, tab

    brain.tab_cleaner.browser = Browser([tab(1, "Study", "study", front=True)])
    brain.use_other(OtherComputer(brain.shared))
    brain.apple_apps.mac = False  # the PC side, even on a Mac. No real Shortcuts, Notes, Finder or AirDrop.
    brain.move_to_other.eyes.office = types.SimpleNamespace(open_now=list)
    import test_friend_talk

    brain.friend_talk = test_friend_talk.with_friends(hands, folder / "friends", "Mum", "Dad", now=TUESDAY)
    from jarvis.friend_plans import make_friend_plans

    brain.friend_plans = make_friend_plans(brain.friend_talk)
    from jarvis.friend_beam import FriendBeam
    from jarvis.friend_line import Lines

    brain.friend_beam = FriendBeam(brain.friend_talk, Lines(brain.friend_talk.friends, relay=None), folder / "friends" / "beams.json", lambda: brain.clips, lambda: brain.files, downloads=folder / "friends")
    from jarvis.watch_together import WatchTogether

    brain.watch_together = WatchTogether(brain.friend_talk, brain.friend_beam.lines, brain.pictures, own=lambda: False)
    from jarvis.walkie import Walkie

    brain.walkie = Walkie(brain.friend_talk, brain.friend_beam.lines)
    brain.help_friends()
    hands.pc.apps = lambda: [{"Name": "Spotify", "AppID": "Spotify"}]
    games = [{"Name": n, "AppID": f"steam://rungameid/{i}"} for i, n in enumerate(("Rocket League", "Stardew Valley", "Elden Ring"))]
    hands.pc.game_asked, hands.pc.game = lambda text: my_games.asked(text, games), lambda name: my_games.find(name, games)
    app = hands.pc.open
    hands.pc.open = lambda what: what if any(g["Name"] == what for g in games) else app(what)
    import test_lights

    import fake_open_rgb
    from jarvis.lights import Open

    lights = test_lights.use(brain, test_lights.Switch())
    lights.other, lights.use = Open(port=fake_open_rgb.shared().port), "openrgb"
    lights.other.seen = True
    from jarvis.gmail_web import Gmail
    from jarvis.mailboxes import Mailboxes

    # No network, account or browser. The normal all-on setup has the Gmail plugin and Outlook too.
    hands.mailboxes = Mailboxes(hands, Gmail(types.SimpleNamespace(folder=folder / "chrome")))
    hands.mailboxes.gmail.unread = lambda *a, **kw: "Gmail, lina@example.test. No unread emails."
    hands.mailboxes.gmail.search = hands.mailboxes.gmail.read = lambda *a, **kw: "Gmail, lina@example.test. From Omar about Aqaba."
    hands.mail_alerts = MailAlerts(hands.outlook, now=lambda: TUESDAY)
    hands.updates = test_updates.FakeUpdates()
    brain.update_reminders = UpdateReminders(hands.updates, brain.cfg.raw)
    brain.update_reminders.switch = lambda on: brain.settings.change("updates.remind", on)
    brain.doing = Doing(folder / "doing.json")
    brain.morning = MorningCheck([], brain.cfg.raw, path=folder / "morning.json")
    brain.morning.checks = [Check("toddle", "Toddle", lambda: None)]
    brain.morning.switch = lambda on: brain.settings.change("morning_check.enabled", on)
    from jarvis.self_test import SelfTest

    brain.self_test = SelfTest(brain.cfg.raw, None, folder / "self_test", path=folder / "self_test.json")
    brain.self_test.switch = lambda on: brain.settings.change("self_test.enabled", on)
    import test_hands

    brain.hands = test_hands.gestures(folder / "hands")[0]
    import test_missed

    brain.missed = test_missed.live()[0]
    import test_rewind

    brain.rewind = mac_rewind.r if mac_rewind else test_rewind.live(on=False)
    if mac_rewind:
        brain.rewind.stage = brain.stage
    import test_on_watch
    import test_page_watch

    import test_reports

    brain.suggestions = test_reports.make()  # as a friend's copy has it
    import test_changes
    import test_github

    brain.reports.github = test_github.signed_in()[0]
    brain.changes = brain.reports.changes = test_changes.changing(brain.reports, folder / "changes")
    import test_fixes

    brain._mend(test_fixes.waiting(folder / "fixes", hands.updates))  # one fix waits for a yes
    import test_finish_this

    # No running Word or real document, even on the Windows machine that runs these examples.
    from jarvis.actions.pc import ActionError
    from jarvis.word_edit import _FRONT

    def no_word():
        raise ActionError(_FRONT)

    def selected_essay():
        from docx import Document

        doc = Document()
        run = doc.add_paragraph().add_run("Prices fell.")
        doc.add_comment(run, text="What is your source?", author="Lin")
        path = folder / "Essay.docx"
        doc.save(path)
        return [path]

    brain.word_edit.front = no_word
    brain.teacher_comments.picked = selected_essay
    brain.use_finisher(test_finish_this.make(folder / "finished"))  # a chat in front, with half a message in it
    import test_leaving

    brain.leaving._drive, brain.leaving._find = test_leaving.Roads(), test_leaving.Map()  # or looking a place up goes to the internet
    import test_paper

    brain.paper = hands.paper = test_paper.paper(folder / "paper")  # no news is looked up, and nothing is printed
    import test_pictures

    test_pictures.nowhere(brain.pictures)
    import test_globe
    import test_solids

    test_solids.nowhere(brain.solids)
    test_globe.nowhere(brain.globe)
    import test_heavens
    import test_planes

    test_heavens.nowhere(brain.heavens)
    test_planes.grounded(brain.planes)
    import test_file_jobs

    # A recording comparison must never reach a real speaker, even after a yes.
    comparisons = []
    monkeypatch.setattr("jarvis.hum_audio.play_file", lambda path, stopped: comparisons.append(path.name))
    test_file_jobs.stand_in(brain, folder / "picked")  # two photos selected, and nothing is really made
    # Give the guide a real JPEG and private preview, from the two synthetic inputs only.
    other_work = brain.file_jobs.work

    def work(job, wait):
        if job["job"] == "collage":
            from jarvis.file_work import _single

            return _single(job, lambda *args: None)
        return other_work(job, wait)

    monkeypatch.setattr("jarvis.collage_faces.find", lambda photos: {})
    brain.file_jobs.work = work
    from jarvis.recording_notes import Recordings

    brain.recording_notes = Recordings(brain.file_jobs, hands, no_model)
    brain.recording_notes.hear = lambda sound: []
    from jarvis.video_captions import VideoCaptions

    brain.video_captions = VideoCaptions(brain.file_jobs, hands, no_model)
    brain.video_captions.hear = lambda sound: []


    from jarvis.app_menus import AppMenus
    from jarvis.mac.menus import Item

    # The all-features computer also has a Mac app in front. No native windows or input.
    bar = types.SimpleNamespace(read=lambda: [Item((menu, title), (i,)) for i, (menu, title) in enumerate((
        ("File", "Export as PDF…"), ("View", "Show Ruler"), ("Layer", "Merge Layers"),
        ("Table", "Insert Table"), ("View", "Zoom In")))], pressed=[])

    def press(item, name="", folder=""):
        bar.pressed.append(item.path)
        return "I pressed it."

    bar.press = press
    brain.app_menus = AppMenus(brain, no_model, lambda here: bar)
    from jarvis.in_front import InFront

    # The guide's shortcut examples are for Chrome. No window lookup or input on the host.
    brain.app_shortcuts.mac = False
    brain.app_shortcuts.front = InFront(types.SimpleNamespace(front=lambda: 12, windows=lambda: [Window(12, "A page", "chrome.exe")]))
    brain.print_jobs.queue = Printer()
    brain.print_jobs.front = brain.file_jobs.in_front.look
    brain.print_jobs.read = lambda: None
    from jarvis import screenshot_reader
    monkeypatch.setattr(screenshot_reader, "locate", lambda *_: [])  # no local OCR or PowerShell, even with one file selected
    brain.on_watch = hands.on_watch = test_on_watch.Watch(folder)
    import test_file_moves

    test_file_moves.stand_in(brain, folder / "moves")
    brain.compare_folders.drives = lambda: []  # never enumerate a real USB stick
    if brain.picture_tables:
        brain.picture_tables.folder = folder / "Made for you"
        brain.picture_tables.picture = lambda data: []  # no native text reader in these tests
    brain.pages = hands.pages = test_page_watch.watching(folder / "pages.json", opener=opened.append)
    # Never consult a live Excel window. Tests can put a made-up table in front.
    brain.spreadsheet.excel.front = lambda: False
    brain.big_jobs.attach()  # the stand-ins also wait for a yes when pacing a plan
    return brain, types.SimpleNamespace(opened=opened, desk=desk, calls=hands.pc.calls, menus=bar, comparisons=comparisons)


def mac_recorder(brain, **stand_ins):
    """Exercise the same local words on a Mac. No native lookup, UI or capture even if begin() runs."""
    from jarvis.recording import Recorder

    def blocked(*args):
        raise AssertionError("No real recording in a routing test")

    defaults = dict(pin=lambda name: name, desktop=blocked, sign=blocked)
    brain.recordings = Recorder(brain, mac=True, **(defaults | stand_ins))
    return brain.recordings


SLOW_INTERNET_NEIGHBOURS = (
    ("Are you still connected?", "trouble"),
    ("Do you have an internet connection?", "trouble"),
    ("Test my internet", "quick_command pc_health"),
    ("Remind me to check the internet at six tonight", "reminder"),
    ("Message Mum on WhatsApp are you still connected", "-> pc (a message"),
)


def without_internet(brain, kept=False):
    """One real offer, with no model, network or timed send involved."""
    now = brain.offline_later.now()
    brain.services.offline_since = now
    brain.services.check_connection = lambda: False
    brain.offline_later.failed("Explain why the moon has phases", now, True)
    if kept:
        brain.instant("Do it when the internet is back")
        brain.instant("What are you keeping for later?")


# A bill can be followed by a request about a promise, a group job or spending.
BILL_NEIGHBOURS = (
    ("I paid 40 for dinner with Omar and Sara", "bills"),
    ("Who owes me?", "bills"),
    ("How much does Omar owe me?", "bills"),
    ("What does Omar owe me?", "someone you know"),
    ("Who owes what?", "group_projects"),
    ("How much did I spend last month?", "spending"),
    ("Remind me to pay Omar back at 8 tonight", "reminder"),
    ("Who do I owe?", "bills"),
)


def after_a_sum(brain):
    """An answer on this computer for the follow-up examples, with every other feature listening too."""
    assert brain.instant("What's 18 plus 24?").details["local"] == "instant_answer"


def three_questions(brain):
    after_a_sum(brain)
    assert brain.instant("What time is it?").details["local"] == "instant_answer"
    assert brain.instant("What's 6 times 7?").details["local"] == "instant_answer"


# Phrases close to a preview still belong to their usual features with everything on.
SHOW_FIRST = (
    ("Show me first, open Word then open Edge", "show_first"),
    ("Do 2 before 1", "show_first"),
    ("Skip step 2", "show_first"),
    ("What can you do?", "guide"),
    ("Go", "show_first: There’s no plan"),
    ("Show me how to turn on dark mode", "-> show_how"),
    ("What would you do if you were me?", "->"),
    ("Undo that", "deeds"),
)


def excel_in_front(brain, adapter):
    """Exercise the real routing and confirmations, including a Mac using a fake osascript."""
    brain.spreadsheet.excel = adapter
    return brain.spreadsheet


RECORD_REQUESTS = ("Off the record", "Don't remember this", "Forget what I just said", "Forget the last ten minutes", "Back on the record")


def owner(brain, text: str) -> str:
    """Who took it: a feature on this PC, or the route it goes to and why."""
    command = brain.command(text)
    if command:
        return f"command: {command}"
    reply = brain.instant(text)
    if reply:
        from jarvis.black_out_words import for_log
        brain.memory.after({"text": for_log(text), "reply": reply.text, "local": reply.details.get("local")})  # as main does
        steps = [s.get("tool", "") for s in reply.details.get("steps", [])]
        return f"{reply.details.get('local')}{' ' + '+'.join(steps) if steps else ''}: {reply.text}"
    d = brain.local_route(text)
    if d and d.route == brain.actions_route and (brain.actions.messages and understand(text) or brain._reads_chats(text) or brain._about_windows(text)):
        return f"{d.reason}: {brain.answer(text, d).text}"
    return f"-> {d.route} ({d.reason})" if d else "-> router"


def mac_media(folder, monkeypatch):
    """The Mac's three local requests with all the usual competing features present."""
    brain, calls = everything(folder, monkeypatch)
    return _mac_media(brain, calls.opened)


def _mac_media(brain, opened):
    from jarvis import recording
    from jarvis.mac import hearing
    from jarvis.missed import Missed

    brain.missed = Missed(mac=True)
    brain.stage.dance = False
    brain.stage.bus = EventBus()
    brain.stage.bus.subscribe()
    brain.stage.mac_music = hearing.Music(brain.stage, lambda: False, lambda: brain.away_speaker is not None, opened.append)
    brain.cfg.raw["screen_recording"]["mac_silent_only"] = True
    brain.recordings = recording.Recorder(brain, mac=True, pin=lambda name: name)
    return brain


# Requests on either side of a WhatsApp read-back, with all the other features available.
WHATSAPP_LAST = [
    ("Read my last WhatsApp to Omar", "reading your WhatsApp"),
    ("Read the last WhatsApp from Abbas", "reading your WhatsApp"),
    ("What did I last send Omar on WhatsApp?", "reading your WhatsApp"),
    ("Message Abbas on WhatsApp that I sent it", "a message"),
    ("Read Omar's voice note", "reading your WhatsApp"),
    ("Copy my last dictation", "dictations"),
]


def comparing(brain, folder, *paths):
    """A folder of made-up documents and just what is selected there. Never touch the user's desktop."""
    from test_file_jobs import Front
    from jarvis.files import Files, Index

    brain.cfg.raw["making"] = {"folder": str(folder / "Reports")}
    brain.files = brain.actions.files = brain.file_jobs.files = Files(Index([folder]), None, None)
    brain.file_jobs._front = Front(*paths, folder=folder)
    brain.file_jobs.unsaved = lambda path: False
    return brain.file_jobs._front


def letter_files(brain, folder, words="Dear {Name}", rows="Name\nLina Vale\nNila Moss"):
    """Saved files selected together in the stand-in folder, with the list first."""
    from docx import Document

    letter, table = folder / "Invitation.docx", folder / "Guests.csv"
    doc = Document()
    doc.add_paragraph(words)
    doc.save(letter)
    table.write_text(rows, encoding="utf-8-sig")
    comparing(brain, folder, table, letter)
    return letter, table


def collage_requests(brain):
    """A layout follow-up is local to this exchange. Leave generic retries and other picture jobs alone."""
    for words, expected in (
        ("Make a collage of these", "photo_collage: I saved"),
        ("Another way", "photo_collage: I saved"),
        ("What's 18 plus 24?", "instant_answer"),
        ("Another way", "-> pc (another way)"),
        ("Show me pictures of Petra", "-> pc (something to show"),
        ("Turn these photos into one PDF", "-> pc"),
        ("Crop this photo to a square", "-> pc"),
        ("Remind me to make a collage of these at 8 tonight", "reminder"),
        ("Message Mum on WhatsApp make a collage of these", "-> pc (a message to someone)"),
    ):
        got = owner(brain, words)
        assert got.startswith(expected), (words, got)


def timeline_document(brain, folder, text, *, opened=False):
    """A single document in the foreground with the rest of Jarvis listening."""
    path = folder / "Harbour records.txt"
    path.write_text(text, encoding="utf-8")
    front = comparing(brain, folder, path)
    front.window = not opened
    return path


def photo_requests(brain):
    """Keep the private search, web pictures and the screenshot text reader distinct."""
    for words, expected in (
        ("show me pictures of Petra", "-> pc (something to show"),
        ("pictures of Wadi Rum please", "-> pc (something to show"),
        ("find the screenshot with the bus times", "screenshots:"),
        ("find my pictures of the science project", "photo_finder: Download"),
        ("the one with the red car", "photo_finder: Download"),
        ("my pictures of the beach", "photo_finder: Download"),
        ("screenshots of the red car", "photo_finder: Download"),
        ("photos from last summer", "photo_finder: Download"),
        ("my photos in Aqaba", "photo_finder: Download"),
    ):
        got = owner(brain, words)
        assert got.startswith(expected), (words, got)
        if brain.actions.awaiting():
            owner(brain, "no")


# A request for another feature may begin with "write" or "add", like a correction in Word.
DURING_WORD_REVIEW = [
    ("Write up this recording", "recording_notes"),
    ("Write up my newest video", "recording_notes"),
    ("Add this to my Shopping note", "apple_notes"),
    ("Add this to my Apple Notes", "apple_notes"),
    ("Write my own sentence", "teacher_comments"),
    ("Add our figures from May", "teacher_comments"),
]


# Only a direct request starts a visit.
GUEST_NEIGHBOURS = [
    ("Start guest mode", "guest"),
    ("Please switch to guest mode", "guest"),
    ("Guest mode on", "guest"),
    ("Undo the last three", "deeds"),
    ("What did you do today?", "deeds"),
    ("What went wrong?", "last_failure"),
    ("What went wrong today?", "went_wrong"),
    ("Off the record", "off_record"),
    ("Remind me to ask what went wrong at 8 tonight", "reminder"),
    ("Enter guest mode please", "guest"),
    ("Set a timer for ten minutes", "reminder"),
    ("Open my downloads", "quick_command open"),
    ("Hey Jarvis, turn on guest mode", "guest"),
    ("Set a guard PIN", "guard"),
    ("Remind me to start guest mode at 8 tonight", "reminder"),
    ("I'm sharing my screen", "screen_share"),
    ("Open the quick box", "settings"),
]


# The box is an input surface. Its controls must leave ordinary requests to their existing handlers.
QUICK_BOX = [
    ("Open the quick box", "settings"),
    ("Change the quick box shortcut to Option Space", "settings"),
    ("Pin yourself in the corner", "settings"),
    ("Read out what I type too", "settings"),
    ("Stay in the top bar", "settings"),
    ("Open full screen when you start", "settings"),
    ("Make your text 200 percent", "display"),
    ("Normal text size", "display"),
    ("Hide your top bar icon", "settings"),
    ("Show your top bar icon", "settings"),
    ("Remind me to open the quick box at 8 tonight", "reminder"),
    ("Open my downloads", "quick_command open"),
    ("Give me a quick summary of this article", "->"),
]


def order(seed, *events):
    """Repeat a particular interleaving. A reply can queue only after its question."""
    events = list(events)
    random.Random(seed).shuffle(events)
    for before, after in (("quick", "yes"), ("share", "back")):
        if before in events and after in events:
            i, j = events.index(before), events.index(after)
            if i > j:
                events[i], events[j] = events[j], events[i]
    return events


def queued_answer(brain, text="yes"):
    """An answer received before another feature put its question up."""
    import time

    received = time.monotonic()

    def deliver():
        brain.actions.received_at = received
        try:
            return brain.instant(text)
        finally:
            brain.actions.received_at = None

    return deliver


def quick_turn(hud, brain, text, previous=None):
    """Deliver a fresh request or an answer to the exact question the quick box displayed."""
    from test_quick_ask import token

    hud.brain.actions = brain.actions
    data = {"box": previous.box if previous else token(), "id": token(), "text": text}
    if previous:
        data["answer"] = previous.id
    assert hud.quick.post(data)[1] == 200
    return hud.requests.get_nowait()


def two_omars(brain):
    """A private address book on the all-features PC, independent of its sample school notes."""
    import test_messages

    messages = brain.actions.messages
    messages.contacts.notes = None
    messages.contacts.path.write_text("- Omar Haddad: 079 555 0101\n- Omar Khalil: 079 555 0202\n", encoding="utf-8")
    messages.whatsapp = test_messages.FakeWhatsApp()
    return messages.whatsapp.sent


def after_failed_open(brain, text):
    """Who takes the next words with a live 'try another way' request?"""
    brain.ways.note("Open Quillpad", [{"tool": "open", "target": "Quillpad", "error": "No such app."}])
    return owner(brain, text)


def follow_up_mailbox(brain, body):
    """Only this in-memory outbox can receive a confirmed follow-up."""
    import json

    sent = []
    brain.chase_emails.draft = lambda prompt, schema: json.dumps(dict(draft=body, need=""))
    brain.actions.outlook.follow_up = lambda mail, text: sent.append((mail, text)) or "sent"
    return sent


# Keep these next to one another when checking what claims a request with everything on.
NEWSLETTERS = (
    ("Unsubscribe me from newsletters I never read", "unsubscribe"),
    ("Review my newsletters", "unsubscribe"),
    ("Stop the newsletter scan", "unsubscribe"),
    ("Which newsletters still write to me?", "unsubscribe"),
    ("How much do I spend on subscriptions?", "orders"),
    ("Remind me to review my newsletters at 8 tonight", "reminder"),
    ("Message Mum on WhatsApp to stop the newsletter scan", "a message"),
)


def with_history(folder, monkeypatch, now):
    """All the usual stand-ins, with a local log and the same day for deeds and mistakes."""
    from jarvis.convlog import ConversationLog

    brain, did = everything(folder, monkeypatch)
    brain.deeds.now = brain.morning.now = brain.reminders.now = lambda: now
    brain.log = brain.past.log = ConversationLog(folder / "review_logs", today=lambda: now.date())
    return brain, did


def outgoing_whatsapp(folder, monkeypatch):
    """One selected photo and two individual chats, with the usual fake microphone."""
    from test_messages import chat

    brain, done = everything(folder, monkeypatch)
    app = brain.actions.messages.whatsapp
    app.people = ["Mum", "Dad"]
    app.chats = [chat(name, "Old", at="10:00") for name in app.people]
    front = brain.file_jobs.in_front
    front.paths = front.paths[:1]
    return brain, done.calls, brain.voice_sender.mic


def spoken_context(brain, key, folder, monkeypatch, request, turn=-1):
    """Where a short first turn needs something in front of him. Never answer a pending question."""
    from jarvis.actions.runner import Action, Plan
    from jarvis.phone import _print_of

    hands = brain.actions
    if key == "word_edit":
        from test_word_edit import Word
        doc = Word("One.\rFriction.\rThree.\r")
        brain.word_edit.front = lambda: (5, doc, doc)
    elif key == "spreadsheet":
        from test_spreadsheet import Office
        brain.spreadsheet.excel = Office()
    elif key == "message":
        hands.run(Plan(actions=[Action("message", "whatsapp", text="I am here", to="Mum")]))
        assert hands.awaiting()
    elif key == "open":
        hands.run(Plan(actions=[Action("open", "Moon Diggers")]))
    elif key == "step":
        brain.history.append(("How do I check this?", "First open Settings. Second open Calculator."))
    elif key == "friends":
        brain.friend_talk.copy = lambda words: None
    elif key == "unsubscribe":
        from test_unsubscribe import Mailbox, music
        hands.outlook = Mailbox(*music())
    elif key == "apps":
        from test_app_manager import Fake
        brain.apps.installer = Fake(folder)
    elif key == "mac_texts":
        from test_mac_messages import Mailbox, MacMessages
        brain.other.shared.mac = True
        box = Mailbox(folder / "stand-in.db")
        def unsent():
            assert not box.sent
        request.addfinalizer(unsent)
        hands.messages.imessage = MacMessages(box.path, box.osa, sleep=lambda _: None)
        hands.messages.contacts.path.write_text("- Dad: 079 555 0137\n- Mum: 079 555 0138\n", encoding="utf8")
    elif key in ("recording", "display", "missed", "party"):
        tap = request.getfixturevalue("tap")
        tap.list_audio_processes = lambda: []
        _mac_media(brain, [])
        request.addfinalizer(brain.missed.close)
        request.addfinalizer(lambda: brain.stage.mac_music.switch(False))
        request.addfinalizer(brain.recordings.close)
    elif key in ("phone_files", "phone_share", "lesson"):
        token = brain.phone.let_in(brain.phone.new_code(), "iPhone")
        if key == "lesson":
            brain.away_speaker = types.SimpleNamespace(page=True, page_mark=_print_of(token), computer=False, send=lambda data: None)
    elif key == "photo":
        import test_guide
        test_guide._a_photo(brain)
        # A follow-up. A fresh attachment always deliberately takes the whole turn.
        brain.photos.answered("Look at this page")
        brain.history.append(("Look at this page", "Which part?"))
    elif key == "folder_rules":
        from jarvis import downloads_fs
        home = request.getfixturevalue("home")
        (home / "Documents" / "School").mkdir()
        monkeypatch.setattr(downloads_fs, "downloads", lambda: home / "Downloads")
        brain.file_jobs.files.index.folders = [home / "Documents", home / "Downloads"]
    elif key == "guest":
        from jarvis.hud import EventBus
        brain.stage.bus = EventBus()
        monkeypatch.setattr("jarvis.guest_proof.biometric", lambda check=False: False)
        with_phone_buttons(brain)
    elif key == "off_record":
        after_a_sum(brain)
    elif key == "old_copies":
        from jarvis.known import _workspace
        where = _workspace(brain)
        where.mkdir(parents=True, exist_ok=True)
        (where / ".jarvis_kites.bad").write_text("private", encoding="utf8")
        assert any(k["key"] == "copies" and k["there"] for k in brain.known.kinds())
    elif key == "last_failure":
        brain.went_wrong.remember(("timeout", "", ""))
    elif key == "clock_travel":
        brain.reminders.now = lambda: datetime(2032, 1, 29, 14)
    elif key == "arabic_names":
        arabic_file(brain, folder)
    elif key == "speaker_notes":
        from test_speaker_notes import deck_at
        deck = deck_at(folder, ("Bridges across rivers", ""))
        brain.maker.selected = lambda: [deck]
        from jarvis.conversation import unkept
        brain.maker.practice = lambda: ("test-talk", 2, unkept("Bridges cross rivers"))
    elif key == "apple_mail":
        import test_apple_mail
        app = request.getfixturevalue("app")
        hands.plugins = None
        hands.outlook = test_apple_mail.runner().outlook
        def no_mail():
            assert not app.sent
        request.addfinalizer(no_mail)
    elif key == "hands_free":
        h = hands.hands_free
        h.people.append(h._new("Mira Vale", "Mira@lid", "Jarvis", h.now(), None))
    elif key == "same_letter":
        letter_files(brain, folder)
    elif key == "join_tables":
        from test_join_tables import pair
        comparing(brain, folder, *pair(folder))
    elif key == "clean_table":
        from test_clean_table import workbook
        comparing(brain, folder, workbook(folder))
    elif key == "pdf_to_word":
        word_source(brain)
    elif key in ("pdf_stamps", "pdf_pages"):
        selected_pdf(brain)
    elif key == "word_pdf":
        from test_file_jobs import pick
        pick(brain, test_ia.put(folder, "Reeds.docx"))
    elif key == "what_colour":
        brain.screen_help.eyes.colour_at_pointer = lambda pc: (15, 76, 92)
        brain.selection.desk.put_on_clipboard = lambda *a, **kw: None
        request.addfinalizer(brain.what_colour.forget)
        if turn >= 6:
            brain.instant("What colour is this?")
    elif key == "photo_collage" and turn >= 6:
        assert brain.instant("Make a collage of these").details["local"] == key
    elif key == "follow_ups":
        two_omars(brain)
        from test_guide import understood
        start = understood(brain, "Message Omar on WhatsApp that the tent is ready")
        assert start["local"] == "message" and hands.awaiting() and hands.pending.needs
        assert "Omar Khalil" in hands.pending.question and "Omar Haddad" in hands.pending.question
        if turn in (3, 4, 5, 6):
            pick = brain.instant("The second one" if turn == 4 else "The first one")
            assert hands.pending.sending and "tent is ready" in pick.text
    elif key == "look_back":
        three_questions(brain)
        if turn >= 6:
            brain.instant("What was my last question?")
    elif key == "phone_buttons":
        with_phone_buttons(brain, one=turn == 7)
    elif key == "offline_later":
        without_internet(brain, kept=turn in (4, 6))
    elif key == "show_first" and turn >= 6:
        brain.instant("Show me first, open Word then open Edge")
    elif key == "spreadsheet_mac":
        from test_mac_excel import Mac
        book = Mac(monkeypatch)
        if turn == 7:  # add a total to a table without an existing one
            book.rows.pop()
            book.formulas.pop()
        excel_in_front(brain, book.excel)
        def no_writes():
            assert not book.writes
        request.addfinalizer(no_writes)
    elif key == "word_edit_mac":
        from jarvis.mac import word_edit
        request.getfixturevalue("word")
        brain.word_edit.front = word_edit.front
    elif key == "recording_mac":
        from test_mac_recording import Mac
        monkeypatch.setattr("jarvis.recording_files.movies", lambda: folder / "Movies")
        monkeypatch.setattr("jarvis.mac.film.modern", lambda: True)
        request.addfinalizer(Mac(brain, folder).rec.close)
    elif key == "photo_finder_mac":
        from test_apple_photos import Library
        monkeypatch.setattr("jarvis.photo_finder.IS_MAC", True)
        monkeypatch.setattr("jarvis.mac.photos.Library", Library)
    elif key == "live_show_mac":
        brain.live_show.mac = True
    elif key == "wallpaper":
        from jarvis.hud import EventBus
        from jarvis.hud.wallpaper import Wallpaper
        mac = types.SimpleNamespace(app=lambda: Path("Jarvis.app"), by_app=True)
        brain.stage.wallpaper = Wallpaper(EventBus(), folder / "wallpaper", mac=mac)


def with_word(brain, document):
    """A Word window in front, leaving all the other features on."""
    brain.word_edit.front = lambda: (1, document, document)
    return brain


def pdf_in_front(brain):
    """A selected, local PDF in the stand-in folder. No viewer or desktop access."""
    from test_pdf_marks import paper
    from test_file_jobs import pick

    path = paper(Path(brain.file_jobs.in_front.folder()) / "Costs.pdf")
    pick(brain, path)
    return path


CLOCK_NEIGHBOURS = (
    ("Wake me at 7 tomorrow", "reminder"),
    ("Remind me in two hours to stretch", "reminder"),
    ("Wake me every Friday at 7", "schedule"),
    ("Remind me on the 31st to pack", "reminder"),
    ("How many days until 29 February?", "instant_answer"),
    ("What's my briefing for tomorrow?", "briefing"),
    ("My passport expires on 29 February 2028", "run_out"),
)


# These are the contents of a reminder or message, even with the named feature enabled.
OTHER_REQUESTS = (
    "go back three questions", "what was my last question", "what did you show me",
    "write my speaker notes for a five minute talk",
    "find duplicate files", "review selected files", "mail merge these two files",
    "convert this Word document to PDF", "make this PDF small enough to email",
    "compare these two folders", "copy the missing ones", "make a collage of these",
    "open تقرير الفيزياء.pdf", "check the internet connection",
    "make a word list from this", "check my Gmail", "paste my absence email", "find duplicate photos", "rewind my screen",
    "put DRAFT on every page", "add page numbers to this PDF",
    "turn this PDF into Word", "highlight the total in this PDF", "review my Word document", "make my usage last until Sunday",
    "open the quick box", "look up Nila Vale in Contacts", "show the File menu",
    "set this out properly", "turn page 2", "put this table in Excel", "fix the keyboard",
    "scroll my speech", "start the teleprompter",
    "take the noise out of this", "print this twice", "present with me", "record this window with my voice",
    "find the beach in my Photos app", "do it when the internet is back", "make your text bigger", "pick the colour under my mouse",
    "read my notes", "open my older copies", "check for updates",
    "make this letter for everyone in the list",
    "show me the shortcuts here", "join these tables", "clean up this table", "make a timeline of this", "make this a GIF",
)


def word_source(brain):
    """Real text for Word conversion. Leave the desktop, account and opener as stand-ins."""
    from test_file_jobs import in_process

    path = pdf_in_front(brain)
    brain.file_jobs.work = in_process
    return path


def selected_pdf(brain, count=12):
    """A PDF in the folder in front, instead of the two photos. Only the test worker can touch it."""
    import test_file_jobs

    jobs = brain.file_jobs
    path = test_file_jobs.pdf(Path(jobs.in_front.folder()) / "Booklet.pdf", count)
    test_file_jobs.pick(brain, path, folder=path.parent)
    jobs.work = test_file_jobs.in_process
    return path


def library_requests(brain):
    """When a Mac is standing in, and before the library has been allowed."""
    for words, expected in (
        ("find the beach in my Photos app", "photo_finder: Download"),
        ("search my Photos app for the science project", "photo_finder: Download"),
        ("my pictures of the beach", "photo_finder: Download"),
        ("show me pictures of Petra", "-> pc (something to show"),
        ("find the screenshot with the bus times", "screenshots:"),
    ):
        got = owner(brain, words)
        assert got.startswith(expected), (words, got)
        if brain.actions.awaiting():
            owner(brain, "no")


# Route and local handler on 1.3.0 (67ff92d9). Include the example that
# has since been reworded and the neighbours of the Apple Messages request.
EARLIER_ROUTES = (
    # Keep a message or reminder intact even if its words sound like answers or commands.
    ("Send Mira a WhatsApp saying wait for me", "pc", "message"),
    ("Message Mira on WhatsApp yes send it", "pc", None),
    ("Remind me to send the email at six", "reminders", "reminder"),
    ("Remind me to stop sharing my screen at six", "reminders", "reminder"),
    ("Send Mira a WhatsApp saying are you back yet", "pc", "message"),
    ("Remind me to pause WhatsApp at noon", "reminders", "reminder"),
    # Direct file and screen commands, and similar words addressed to somebody else.
    ("Take out page 3 of this PDF", "pc", "file_job"),
    ("Make this a GIF", "pc", "edit_media"),
    ("Make a GIF of the last five seconds", "pc", "edit_media"),
    ("Make a timeline of this file", "pc", "timeline"),
    ("Make a word list from this chapter", "word_list", None),
    ("Put DRAFT on every page", "pc", "file_job"),
    ("What colour is this?", "instant", "what_colour"),
    ("Scroll my speech from the clipboard", "instant", "teleprompter"),
    ("Show me keyboard shortcuts for Word", "instant", "app_shortcuts"),
    ("Clean this table", "pc", "clean_table"),
    ("Join these tables", "pc", "join_tables"),
    ("Clean up the dates in Excel", "spreadsheet", None),
    ("Put this table in Excel", "pc", "table_from_picture"),
    ("Message Mira on WhatsApp put DRAFT on every page", "pc", None),
    ("Remind me to clean this table at 8 tonight", "reminders", "reminder"),
    ("Remind me to scroll my speech at 7 tonight", "reminders", "reminder"),
    ("Send Mira a WhatsApp saying what colour is this", "pc", "message"),
    ("Undo the last three", "instant", "deeds"),
    ("Reverse the last 3 changes", "instant", "deeds"),
    ("Remind me to undo that at 8 tonight", "reminders", "reminder"),
    ("Why didn't that work?", "instant", "last_failure"),
    ("What went wrong?", "instant", "last_failure"),
    ("What went wrong today?", "instant", "went_wrong"),
    ("What did you get wrong this week?", "instant", "went_wrong"),
    ("Set a pasta timer for 8 minutes", "reminders", "reminder"),
    ("Wake me up at 7", "reminders", "reminder"),
    ("What heads-ups do you have?", "reminders", "headsup"),
    ("How's the job going?", "instant", "errand"),
    ("What's waiting for my yes?", "instant", "errand"),
    ("Is my phone connected?", "instant", "phone"),
    ("Who is on hands-free?", "pc", "hands_free"),
    ("Open the quick box", "pc", "settings"),
    ("While I eat, compare three padel rackets under 100 dinars and put them in a table", "pc", None),
    ("any texts", "pc", None),
    ("Any texts?", "pc", None),
    ("Any new texts?", "instant", "other_computer"),  # explicit new route on main
    # A file can share its name with a dream. Keep nearby requests with their own handlers too.
    ("Open the Reef PDF", "pc", "file"),
    ("Take me to the reef", "instant", "dream_world"),
    ("Find duplicate pictures", "pc", "double_photos"),
    ("Find exact copies in Downloads and Documents", "pc", "double_files"),
    ("Remind me to find duplicate files at 8 tonight", "reminders", "reminder"),
    ("Message Nira on WhatsApp undo the last two", "pc", None),
    ("Show the file review", "pc", "double_files"),
    ("Resume hands-free for Nira", "pc", "hands_free"),
    ("Find my old notes", "vault", None),
    ("Read the notes I made yesterday", "instant", "reading"),
    ("What did you just do?", "instant", "deeds"),
    ("Go back to the previous slide", "pc", "quick_command"),
    ("Open my latest presentation", "pc", "file"),
    # Joined 9 requests, including the same words inside messages and reminders.
    ("Compare draft A and draft B", "pc", "compare_documents"),
    ("Turn these pictures into one PDF", "pc", "file_job"),
    ("Turn this Word document into a PDF", "pc", "file_job"),
    ("Make a collage of these with navy borders", "pc", "photo_collage"),
    ("What messages are scheduled?", "instant", "send_later"),
    ("Cancel the scheduled message to Mira", "instant", "send_later"),
    ("Find my old Physics notes", "vault", None),
    ("Translate this PDF into Arabic", "instant", "make_file"),
    ("Compare the two open folders", "pc", "compare_folders"),
    ("Turn this PDF into an editable Word document", "pc", "file_job"),
    ("Message Mira on WhatsApp make a collage of these", "pc", None),
    ("Remind me to compare these two folders at 9 tonight", "reminders", "reminder"),
    ("Open تقرير الفيزياء.pdf", "pc", "file"),
    # Keep new speech forms inside a reminder, document edit or older request.
    ("Remind me to turn on guest mode at 6", "reminders", "reminder"),
    ("Remind me to start the teleprompter at nine", "reminders", "reminder"),
    ("Find duplicate photos", "pc", "double_photos"),
    ("Write a letter to Yara", "writing", None),
    ("Take notes on this call", "instant", "call_notes"),
    ("Turn these photos into a collage", "pc", "photo_collage"),
    ("Open Excel for me", "pc", "quick_command"),
)


def phrases():
    """The shared request tables, including the same words inside another request."""
    for said, *_ in EARLIER_ROUTES:
        yield said
    for table in (BILL_NEIGHBOURS, WHATSAPP_LAST, DURING_WORD_REVIEW, QUICK_BOX, NEWSLETTERS):
        for said, _ in table:
            yield said
    for said in OTHER_REQUESTS:
        yield said
        yield f"Remind me to {said} at 8 tonight"
        yield f"Message Nila on WhatsApp to {said}"


def incoming_document(folder, monkeypatch, only):
    """An attachment whose name comes from a chat, with every other feature enabled."""
    from test_messages import chat
    from jarvis import chat_files

    brain, _ = everything(folder, monkeypatch, only=only)
    app = brain.actions.messages.whatsapp
    app.people = ["Mina Dawn"]
    app.chats = [chat("Mina Dawn")]
    app.has = ["Send my files to Nia.docx"]
    monkeypatch.setattr(chat_files, "downloads", lambda: folder / "Downloads")
    return brain, app.has[0]



def with_phone_buttons(brain, one=False):
    """A paired page with no public listener or real phone."""
    phone = brain.phone
    phone.let_in(phone.new_code(), "iPhone")
    if one:
        brain.instant("Put 'lock my PC' on my phone")


def arabic_file(brain, folder):
    """A mixed folder on the stand-in computer and a private WhatsApp chat."""
    from test_messages import chat

    path = test_ia.put(folder / "ia" / "pc", "تَقْرير الفـيزياء.docx", text="النسخة (Lab ٢) لمُحمّد")
    brain.files.index.invalidate()
    app = brain.actions.messages.whatsapp
    app.people.append("محمد")
    app.chats.append(chat("محمد", "موعد (Lab 2)", 1))
    return path, app


class ModelReplies:
    """A single signed-in service. Repeat the last answer, never go online."""
    streams = True

    def __init__(self, *answers):
        self.answers, self.calls, self.meters = list(answers), [], {}

    def __call__(self, prompt, *args, **kw):
        self.calls.append(kw)
        reply = self.answers.pop(0) if len(self.answers) > 1 else self.answers[0]
        if send := kw.get("on_text"):
            if isinstance(reply, str):
                send(reply[:8])
                send(reply[8:])
        return reply

    research = only_web = without_tools = __call__


def folder_windows(brain, folder, here, there, *, mac=False):
    """Two local Finder or Explorer windows and one removable volume. No real windows, index or drives."""
    from jarvis.backup_places import Place
    from jarvis.in_front import InFront

    comparing(brain, folder)
    window = types.SimpleNamespace(id=2, exe="finder.exe" if mac else "explorer.exe")
    desktop = types.SimpleNamespace(folders=lambda: {1: str(there), 2: str(here)}, windows=lambda: [window], front=lambda: 2)
    front = brain.file_jobs._front = InFront(desktop, brain.files)
    front.folder = lambda: str(here)
    front.look = lambda **kw: ("", [])
    brain.compare_folders.drives = lambda: [Place("drive", "the drive Cedar", there)]
    return front


def week_desk(folder, monkeypatch, clock, only):
    """Keep one of the all-features desks running, including real worker threads and local files."""
    from jarvis import main, research
    from jarvis.convlog import ConversationLog
    from jarvis.helpers import Helpers
    from jarvis.hud import Hud
    from jarvis.voice_out import SilentSpeaker

    brain, desk = everything(folder, monkeypatch, only=only, windows_box=only == "chatgpt")
    brain.humour = 0
    brain.log = brain.past.log = ConversationLog(folder / "logs", today=lambda: clock().date())
    brain.deeds.path = folder / "deeds.json"
    brain.my_notes.now = brain.reminders.now = brain.deeds.now = brain.repeats.now = brain.later.now = clock
    brain.history.clock = brain.phone.clock = clock.time

    def answer(prompt, **kw):
        if kw.get("output_schema"):
            return '{"route":"chat","reason":"a question"}'
        return "The fields cool down after sunset."

    def lookup(prompt, *, on_message, on_start, **kw):
        return test_research.Web()(prompt, on_message, on_start)

    # Both the router and services.web reach only this one stand-in.
    if only == "chatgpt":
        brain.ask = answer
        answer.research = lookup
    else:
        brain.services.chatgpt = False
        monkeypatch.setattr(type(brain.services.claude), "__call__", lambda self, *a, **kw: answer(*a, **kw))
        brain.services.claude.research = lookup
    brain.research = brain.actions.research = research.make_research(brain.cfg, brain.services, opener=desk.opened.append)
    brain.research.now, brain.research.did = clock, brain.deeds.finished
    brain.cfg.raw["hud"].update(entrance=False, sounds=False, overlay=False, orb=False, wallpaper=False)
    hud = Hud(brain.cfg, port=0)
    hud.brain, hud.stage = brain, brain.stage
    brain.stage.bus = hud.bus
    Helpers(brain).attach(brain.stage)
    brain.phone.stage = brain.stage
    speaker = SilentSpeaker()
    main._open_the_line(brain, speaker, hud.bus, lambda *a, **k: None)
    return brain, hud, speaker


def gif_requests(brain, folder):
    """A saved game clip and a different open video, with other video requests still available."""
    import time
    from jarvis.clips import Clip
    from jarvis.guide import FEATURES, shown_by
    from test_guide import understood
    from test_media_jobs import done, work
    from test_media_video import video

    selected = video(folder / "Dunes.mp4", seconds=19, fps=3, rate=None)
    last = video(folder / "Jump.mp4", seconds=7, fps=3, rate=None)
    comparing(brain, folder, selected)
    brain.clips.last = Clip(last, "Jump", 7, time.time())
    brain.file_jobs.work = work
    examples = next(f.say for f in FEATURES if f.key == "clip_to_gif")
    for words in examples:
        entry = understood(brain, words)
        assert "clip_to_gif" in shown_by(entry) and entry["local"] == "edit_media", entry
        saved = done(brain)
        assert saved.suffix == ".gif" and saved.stem.startswith("Jump" if "last clip" in words else "Dunes")
    for words, key in (("Show me the clip", "clip"), ("Make my highlight reel", "reel"),
                       ("Trim this to 10 seconds and make it vertical", "edit_media")):
        entry = understood(brain, words)
        assert key in shown_by(entry) and "clip_to_gif" not in shown_by(entry), entry
    brain.file_jobs.edits.close()


def selected_tables(folder, monkeypatch, *paths, only="claude", mac=False):
    """A Finder or Explorer selection, with the spreadsheet and other file handlers listening too."""
    brain, _ = everything(folder, monkeypatch, only=only)
    front = comparing(brain, folder, *paths)
    front._window = lambda: types.SimpleNamespace(id=1, exe="finder.exe" if mac else "explorer.exe")
    brain.spreadsheet.excel.front = lambda: True
    return brain


# With a table selected and Excel available, these still go to their own handlers.
TABLE_REQUESTS = (
    ("Clean up this table", "clean_table"),
    ("Put these spreadsheets together", "join_tables"),
    ("Clean up the dates in Excel", "-> spreadsheet"),
    ("Remove duplicate rows in Excel", "-> spreadsheet"),
    ("Add a total in Excel", "-> spreadsheet"),
    ("How many rows are there in Excel?", "-> spreadsheet"),
    ("Put this table in Excel", "table_from_picture"),
)
