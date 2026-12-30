"""What Jarvis can do, in the user's own terms: "what can you do?", "what can you do with music?".

FEATURES is the one list. The guide on the HUD, what he says aloud and his occasional tips all come from it,
and so does what every model is told he can do (abilities.py). tests/test_guide.py keeps it honest: it fails when an
action, a config.yaml section or a kind of answer made on the PC is in neither FEATURES nor NOT_SHOWN, and when an
example isn't understood the way FEATURES says it is.
A feature that is switched off or not set up is left out of the guide while he runs.

He also keeps track of which features have been used (their names and nothing else, in workspace/.jarvis_guide.json), so
that a tip is only ever about something new. No model calls.
"""
from __future__ import annotations

import json
import re
import sys
import threading
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from pathlib import Path

from . import unreadable
from .personality import normalize

TOPICS = {  # key: (heading, how he says it, what the user might call it)
    "school": ("School", "school", r"school(?: ?work)?|home ?work|studying|study|studies|revision|revising|exams?|tests?"),
    "music": ("Music", "music", r"music|songs?|sounds?|audio|spotify|playlists?|speakers?|headphones|headset"),
    "games": ("Games", "games", r"games?|gaming|playing games"),
    "messages": ("Messages", "messages and email", r"messages?|messaging|texts?|texting|e-?mails?|mail|inbox"),
    "day": ("Your day", "your day", r"day|days|calendar|schedule|planning|plans|time|organi[sz]ing"),
    "pc": ("This PC", "this PC", r"(?:pc|computer|laptop|desktop|windows|apps?)"),
    "text": ("Your screen", "what's on your screen", r"screen|text|writing|typing|reading|documents?"),
    "answers": ("Answers", "answers", r"answers?|questions|finding things out"),
    "jarvis": ("Making me yours", "me", r"yourself|jarvis|settings|you"),
}
UNTRIED = "untried"


@dataclass(frozen=True)
class Feature:
    key: str
    topic: str
    can: str                 # finishes "I can ..."
    say: tuple[str, ...]     # examples, best first. The first is the one he says aloud
    uses: tuple[str, ...]    # what using it looks like in an exchange's log entry: "local:quiz", "tool:game", "route:screen".
    #                          "has:highlighted_chars" (that is in the entry). "local:gaming/song" only counts when what was said has "song" in it
    more: str = ""           # one more line for the guide
    needs: tuple[str, ...] = ()    # parts of Brain it can't do without, e.g. "actions.toddle"
    section: str = ""        # its section in config.yaml
    names: str = ""          # what the user might call it: "what can you do with WhatsApp?"
    after: tuple[str, ...] = ()    # a tip about it fits straight after one of these (as in `uses`)


F = Feature
FEATURES = (
    # School
    F("toddle", "school", "read Toddle", ("What's due this week?", "What lessons do I have tomorrow?", "Any tests coming up?"),
      ("tool:school",), "Homework, lessons and tests. I only read it.", ("actions.toddle",), "toddle", r"toddle|deadlines|timetable|lessons"),
    F("hand_in", "school", "hand your work in on Toddle", ("Hand in my economics IA", "Submit my TOK essay on Toddle", "Hand in the lab report PDF for the momentum lab"),
      ("tool:hand_in", "local:hand_in"), "I find the file and the assignment and ask before it goes, every time. Then I look whether it's really in.", ("actions.hand_in",), "toddle", r"handing (?:work |things |homework )?in|submitting(?: work)?", ("tool:school",)),
    F("marks", "school", "tell you when marks and feedback arrive", ("Any marks back?", "How did I do on my economics IA?", "Tell me when I get feedback", "Stop telling me about marks"),
      ("tool:school/mark", "tool:school/feedback", "tool:school/grade", "tool:school/how did i do"), "I look on Toddle every hour, and leave the mark itself out until you ask.", ("actions.marks",), "marks", r"marks?|grades?|feedback", ("tool:school",)),
    F("school_bag", "school", "tell you what to pack for school", ("What do I need for school tomorrow?", "I need to bring my calculator for maths", "I need my PE kit on Sundays", "Put my poster in my bag for tomorrow"),
      ("local:school_bag",), "Tell me once what goes with a lesson or a day. It's in “wrap up my day” too.", ("bag",), "school_bag", r"(?:school ?)?bag|packing for school|what to (?:bring|pack|take)(?: to school)?", ("local:briefing", "tool:school")),
    F("collect_sources", "school", "keep highlighted quotes with their references", ("Save this quote for my TOK essay", "Show my sources for TOK"),
      ("local:collect_sources",), "Then “drop the last one” or “put them in my essay”. I leave private windows, mail and chats alone.", ("citer",), "citations", r"(?:saved |my )?(?:sources|quotes|quotations)"),
    F("cite", "school", "write the reference for the web page you're on", ("Cite this page", "Cite this in APA", "Use Harvard for my citations"),
      ("local:cite",), "MLA, APA, Harvard or Chicago, on your clipboard. Then “now in APA” for another.", ("citer",), "citations", r"citations?|citing|references?|referencing|bibliograph(?:y|ies)"),
    F("check_references", "school", "check the sources, citations and quoted words in your essay", ("Check the references in my essay", "Are my quotes right?", "Is this source real?"),
      ("local:check_references",), "Open, select or name a Word, PDF or text document. Then “show the reference check”, “save the reference check” or “fix my references”.", ("check_references",), "check_references", r"checking (?:my )?(?:references|quotes|sources)|reference checks?"),
    F("essay", "school", "set out a Word essay without changing its words", ("Set this out properly", "Put in a contents page", "Give it page numbers", "Set out my physics IA"),
      ("local:essay",), "I make a copy and remember school rules like “Times 12, double spaced”. In Word for Windows, say “in place” for one undo step.", ("actions", "essay"), "essay", r"essay layout|formatting (?:in )?word|contents pages?|page numbers"),
    F("timeline", "school", "make a timeline from the dates in a document", ("Make a timeline of this", "Make a timeline of this PDF and a slide", "Turn the highlighted text into a timeline"),
      ("local:timeline",), "Open or select one document. I save a picture and a table with each date and where I found it. Ask for a slide to get a PowerPoint copy too.",
      ("file_jobs", "timeline"), "timeline", r"time ?lines?|dates in a document"),
    F("word_count", "school", "count your words", ("How many words is this?", "What's the word count of my physics IA?", "Am I over the word limit?"),
      ("local:word_count", "tool:own_job"), "What's highlighted, else the document in front, with the IB's limit where I know it.", ("word_count",), names=r"word ?counts?|counting(?: my)? words|word limits?"),
    F("ia", "school", "keep track of your IAs", ("How are my IAs going?", "What's next for my physics IA?", "Let's work on my economics IA"),
      ("local:ia", "route:ia", "tool:ia"), "Where each one is, what to do next, and opening the draft.", ("ias",), "ia", r"ias?|internal assessments?",
      ("tool:school",)),
    F("ia_plan", "school", "plan your IAs and TOK essay back from their deadlines", ("What are my IA steps this week?", "Plan my physics IA", "I've done this week's physics step", "My maths IA is due on 5 March"),
      ("local:ia/plan", "local:ia/step", "local:ia/due on", "route:ia/plan", "tool:ia/plan", "tool:ia/step"), "A small step a week. Miss one and I spread the rest again. Where there's no date, I ask.", ("ias",), "ia", r"ia (?:plans?|steps?)|weekly steps",
      ("local:ia", "route:ia")),
    F("word_list", "school", "make a word list from a chapter", ("Make a word list from this", "Make a word list from this page in Arabic too", "Give me fifteen key terms from the highlighted text as flashcards"),
      ("route:word_list", "local:word_list"), "A Word table of key terms with short meanings and page numbers where available. I mark meanings added from outside the text.",
      ("word_list",), "word_list", r"word ?lists?|glossar(?:y|ies)|vocabulary lists?|key terms?", ("local:flashcards", "local:quiz")),
    F("flashcards", "school", "make and review flashcards", ("Make flashcards from my biology notes", "Review my flashcards", "Put them in Anki"), ("route:flashcards", "local:flashcards"),
      "Use a note, file, highlighted text or web page. Flip by voice or click, then say “right” or “wrong”. Missed cards come back on later days.",
      ("flashcards",), "quiz", r"flash ?cards?|anki", ("local:quiz", "route:vault")),
    F("quiz", "school", "quiz you out loud", ("Quiz me on chemistry", "Help me get ready for my physics test", "What am I weak at in chemistry?"), ("local:quiz", "route:quiz"),
      "Marked as you go, and what you miss comes back days later.", ("quiz",), "quiz", r"quiz(?:zes)?", ("local:study", "tool:study", "route:vault")),
    F("mock_exam", "school", "set and mark a timed mock exam from your notes", ("Give me a mock exam on forces, 45 minutes", "Mark my mock exam"), ("local:mock_exam", "route:mock_exam"),
      "I write my own questions and a separate mark scheme. Type “Mock answers” and number them, or photograph them and say “Mark my mock exam”.",
      ("mock_exam", "focus"), "quiz", r"mock (?:exams?|papers?|tests?)", ("local:quiz", "local:past_papers")),
    F("past_paper", "school", "mark your past papers", ("Mark my past paper", "How are my past papers going?"), ("local:past_papers",),
      "Send me photos of your answers from your phone or iPad. I go strictly by the mark scheme, and without one I give no mark. Then “quiz me on what I got wrong in my last paper”.",
      ("past_papers", "phone"), "past_papers", r"past ?papers?|mark(?:ing)? ?schemes?|exam papers?", ("local:quiz", "route:quiz", "route:photo", "local:photo")),
    F("exam_season", "school", "plan your revision for the exams, day by day", ("Plan my exam season", "Make me a revision timetable"), ("local:exam_season",),
      "Tell me your exam dates, or I take them from the school calendar. Then “what should I revise today?”, “I've done my physics revision”, “I can't revise tomorrow”. It shifts with your past-paper marks and quizzes.",
      ("exam_season",), "exam_season", r"exam season|revision (?:plans?|timetables?|schedules?)|exam plans?", ("local:past_papers", "local:quiz", "route:quiz", "local:ia_plan")),
    F("explain_later", "school", "explain later what confuses you", ("Save this for later", "Explain what I saved", "What did I save for later?"), ("local:explain_later", "route:explain_later"),
      "Highlight it, or I keep a picture of the screen. “Save that for later” keeps my last answer. When you have time I make one short lesson of it all, and “give me that lesson again” repeats it.",
      ("explain_later",), "explain_later", r"explain(?:ing)? (?:it |things )?later|confusing (?:things|stuff)|catch ?up lessons?", ("local:selection", "local:screen", "route:screen")),
    F("debate", "school", "argue the other side with you", ("Argue with me about whether zoos should exist", "Homework should be banned, prove me wrong", "Play devil's advocate on my view that art needs an audience"),
      ("local:debate", "route:debate"), "Short and quick, for TOK and English. Say “who won?” and I judge which of your arguments held up.", ("debate",), "debate",
      r"debat(?:es?|ing)|argu(?:e|ing|ments?)|tok|theory of knowledge|devil's advocate", ("local:quiz", "route:quiz")),
    F("teleprompter", "school", "scroll your speech in large type as you speak", ("Scroll my speech", "Scroll my speech from my clipboard", "Scroll my speech from the speaker notes", "Start the teleprompter"),
      ("local:teleprompter",), "Open or select a saved file. I follow your voice, including Arabic. Say “pause”, “resume”, “faster”, “slower”, “back a bit”, “bigger” or “stop”. If the words are in the speech, use the keys shown.",
      ("live_show.prompter.enabled", "actions"), "teleprompter", r"teleprompters?|scroll(?:ing)? (?:a |my |the )?(?:speech|script)"),
    F("live_show", "school", "run PowerPoint or Keynote slides while you present", ("Present with me", "Present with me for ten minutes", "Get ready to present", "Start the show from the current slide", "Present with me from the first slide"),
      ("local:live_show",), "PowerPoint on Windows or Mac, Keynote on Mac. During the show say “Jarvis, next” for a build, “next slide”, “go back two”, “go to slide twelve”, “go to the slide about elasticity”, “black screen”, “white screen”, “how long have I got?” or “end the show”.",
      ("live_show.enabled", "actions", "screen_share"), "live_show", r"live presentations?|present with me|slide shows?|keynote"),
    F("mind_map", "school", "draw a mind map while you talk", ("Make a mind map while I talk about my essay", "Make a mind map of photosynthesis", "Which mind maps do I have?"), ("local:mind_map", "route:mind_map"),
      "It grows on my screen as you think out loud. Say “hey Jarvis, I'm done” at the end, and “save it” for a picture. “Add friction under method” changes it.", ("mind_maps", "lessons"), "mind_maps",
      r"mind ?maps?|spider ?diagrams?|concept maps?|brainstorming", ("local:whiteboard", "route:board")),
    F("present", "school", "listen to you practise a presentation and ask what your teacher would", ("Help me practise my presentation", "I want to rehearse my physics talk, it has to be 5 minutes", "Am I getting better at presenting?"),
      ("local:presenting", "route:presenting"), "Say “hey Jarvis, I'm done” at the end. I tell you the time, your pace and your umms, what to change, and then ask questions.", ("coach", "lessons"), "presenting",
      r"presenting|public speaking|speeches|umms?|practi[sc]ing (?:a |my )?(?:talks?|presentations?|speech(?:es)?)", ("tool:make_file", "local:make_file", "local:debate", "route:debate")),
    F("speaking_partner", "school", "practise a language with you out loud", ("Practise Spanish with me", "Practise ordering food in French with me", "Help me practise my German, I'm a beginner", "How is my Spanish coming along?"),
      ("local:partner", "route:partner"), "I put right one slip at a time and get harder as you get better. Just talk, and say “slower”, “say that again” or “how do you say ...?”. “Stop practising” gives you what to work on. I only judge the words, never your accent.",
      ("partner",), "speaking_partner", r"(?:speaking|language|conversation) (?:partner|practi[sc]e)|practi[sc]ing (?:a language|spanish|french|german|italian|portuguese|arabic|english)|learning (?:a language|languages)",
      ("local:debate", "route:debate", "local:language")),
    F("vault", "school", "answer from your own notes", ("What do my notes say about ionic bonding?", "Which note covers elasticity?"),
      ("local:vault", "route:vault"), "Then “open it” opens the note.", ("vault",), "vaults", r"notes|(?:my )?vaults?|obsidian", ("local:quiz", "route:quiz")),
    F("make_vault", "school", "build you a vault of notes from your own files", ("Build me a vault for biology", "Turn my chemistry folder into a vault", "How's my vault coming along?"),
      ("local:make_vault", "tool:make_vault"), "Word, PowerPoint, PDF and text. Every point says which file it came from. Later, “add this folder to my biology vault”.", ("vault_maker",), "vaults",
      r"(?:building|making) (?:a )?(?:vaults?|notes)|my files", ("local:vault", "route:vault", "tool:open_file", "local:file")),
    F("speaker_notes", "school", "write what to say on each PowerPoint slide in your own words",
      ("Write my speaker notes", "Write my speaker notes for a five minute talk", "Write new speaker notes for these slides", "Write my speaker notes from my rehearsal"),
      ("local:make_file/speaker notes",), "Open or select a saved PowerPoint. I put the notes in a copy beside it, keep yours unless you ask for new ones and tell you how long the talk comes to.",
      ("maker.speaker_notes",), "making", r"speaker(?:'s|s')? notes|notes for (?:my |a )?(?:slides|presentation|talk)"),
    F("translate_document", "school", "translate a document", ("Translate this document into Arabic", "Translate these slides into French", "Translate this PDF into English"),
      ("local:make_file/translate",), "Open or select one saved file first. I put a new copy beside it and tell you what changed in the layout.", ("maker",), "making",
      r"(?:translate|translating|translation of) (?:a |my |this )?(?:documents?|files?|slides|pdfs?|presentations?)"),
    F("lab_results", "school", "work out and plot your lab readings", ("Here are my readings", "Analyse my lab readings", "Here are my readings for my physics IA"),
      ("local:lab_results",), "Say or paste a table, name a sheet or send a photo. I check the figures with you and make an Excel file. Then try “plot T squared against L” or “swap the axes”.",
      ("lab_results",), "lab_results", r"lab (?:results|readings)|measurements|error bars|uncertainties"),
    F("table_from_picture", "school", "put a table from a photo, PDF or your screen into Excel", ("Put this table in Excel", "Make this table a spreadsheet", "Save the table on my screen as CSV"),
      ("local:table_from_picture",), "Select the file or show me the table. I read it here, mark uncertain cells in yellow in Excel and check the totals. For Windows Excel say “at the active cell”.",
      ("picture_tables",), "table_from_picture", r"tables? (?:from|in) (?:pictures?|photos?|pdfs?)"),
    F("join_tables", "school", "put spreadsheets together by matching their headings", ("Put these spreadsheets together", "Combine these Excel files", "Join these tables"),
      ("local:join_tables",), "Select 2 to 50 saved files in one folder. I ask about uncertain headings together, leave out totals and empty rows and add the source of each row in a new workbook.",
      ("file_jobs", "join_tables"), "join_tables", r"(?:joining|combining|merging) (?:spreadsheets|tables|excel files)"),
    F("clean_table", "school", "preview and clean a copy of a table", ("Clean up this table", "Tidy up this spreadsheet", "Clean this table up in Excel"),
      ("local:clean_table",), "Select one saved file or a cell in a saved Excel table. I ask about unclear dates, show counts and examples, and wait for yes. I keep near matches for review. Say “undo that” to move the copy aside.",
      ("file_jobs", "clean_table"), "clean_table", r"(?:cleaning|tidying)(?: up)? (?:tables|spreadsheets)"),
    F("spreadsheet", "school", "answer questions and change a table open in Excel", ("Which month did I spend most in Excel?", "Add a column with the average in Excel", "Make a chart of this in Excel", "Sort this by price in Excel", "How many rows are there in Excel?",
       "Make the header bold in Excel", "How much is that in total in Excel?"),
      ("route:spreadsheet", "local:spreadsheet"), "Select a cell in desktop Excel on Windows or Mac. On Mac, open a saved local workbook first. I leave totals in place, ask before editing and keep a copy for “undo that”. I never save.", ("actions", "spreadsheet"), names=r"open (?:excel|spreadsheet)|excel tables?"),
    F("make_file", "school", "make you documents, slides and spreadsheets", ("Make me slides about the water cycle", "Compare three tumble dryers and write it up as a document", "Make me a spreadsheet for a monthly budget"),
      ("local:make_file", "tool:make_file"), "Finished, in the background. Give me files too: “go through these invoices and put them in a spreadsheet”. Then “make it shorter” or “make it a PDF”. I fill in PDF and Word forms as well.", ("maker",), "making",
      r"(?:word )?documents?|slides?|presentations?|power ?points?|spreadsheets?|excel|reports?", ("local:research", "tool:research")),
    F("stars", "school", "show your notes as a sky of stars", ("Show my notes as stars", "Hide the stars"), ("local:display/star", "tool:display/star"),
      "A star for every note. When I answer from your notes, the ones I used light up.", ("vault", "stage"), "vaults", r"(?:my )?(?:stars|star ?map|sky)", ("local:vault", "route:vault")),
    F("video_captions", "text", "caption your own video", ("Put captions on this video", "Add Arabic captions to this video"),
      ("local:video_captions",), "Correct the timed lines on screen. Save an SRT or burn the words into a new copy.",
      ("video_captions",), "video_captions", r"video captions|captioning (?:my )?videos?|srt"),
    F("recording_notes", "text", "write up an audio or video file", ("Write up this recording", "What was said in this voice memo?", "Who does what from this meeting?"),
      ("local:recording_notes",), "Select or open one recording. I save the timed transcript beside it and ask before adding reminders.",
      ("recording_notes",), "recording_notes", r"voice memos?|recording notes|meeting notes|transcripts?"),
    F("lesson", "school", "listen to a lesson and turn it into notes", ("Take notes on this physics lesson", "Open my lesson notes"), ("local:lesson",),
      "Ask your teacher first. I stay silent and keep no sound. “Hey Jarvis, stop” ends it, “pause” and “mark that” work too. On my phone or iPad page, tap Start and keep the screen on.", ("lessons",), "lessons", r"lessons?|class(?:es)?|lectures?",
      ("local:my_note", "route:vault", "tool:school")),
    F("study", "school", "time your study sessions", ("Start a 45 minute chemistry session", "How long did I study this week?"),
      ("local:study", "tool:study"), "With breaks, and a total for each subject.", ("focus",), "focus", r"study sessions?|breaks", ("local:quiz", "tool:school")),
    F("study_mode", "school", "set the PC up for studying", ("Study mode for physics", "Study mode off"), ("local:windows/study mode", "tool:arrange_windows/study mode"),
      "Toddle and the right vault side by side, with quiet music.", ("workspaces",), "workspaces", r"study mode", ("local:study",)),
    # Music and sound
    F("play", "music", "play anything on Spotify", ("Play some Drake", "Play my gym playlist"), ("tool:play_music",), "A song, an artist or one of your playlists.",
      ("actions",)),
    F("song", "music", "name the song that's playing", ("What song is this?",), ("local:gaming/song",), "Works for YouTube too.", ("gaming",), "",
      "", ("tool:play_music", "tool:media", "tool:search_youtube")),
    F("sound", "music", "move the sound to your speaker or headset", ("Put it on the speaker", "Back to my headset"), ("tool:sound_output",),
      "My voice goes with it, unless you gave it a place of its own. Calls stay where they are.", ("actions.sound",), "sound", "", ("tool:play_music",)),
    F("dj", "music", "like, queue and shuffle songs, and add them to your playlists", ("Add this song to my gym playlist", "Queue Not Like Us", "Play more like this"),
      ("tool:spotify",), "Also “what song is next?”, “shuffle on”, “like this song” and “play something for studying”.", ("actions",), "", r"queue|shuffle|liked songs"),
    F("needle", "music", "play your own playlist when you say “drop my needle”", ("Drop my needle", "What's my needle?"), ("local:needle",),
      "I ask which of your playlists it is the first time. “Make Gym my needle” changes it.", ("needle",), "needle", r"(?:my )?needle", ("tool:play_music",)),
    F("make_playlist", "music", "make you a new Spotify playlist and start it", ("Make me an hour of calm study music", "Make me a 30 minute gym playlist", "Less piano"),
      ("local:playlist", "tool:make_playlist"), "Spotify picks from what you like. Then “more guitar”, “no vocals” or “make it longer” changes it. Takes about half a minute.", ("playlists", "services.claude"), "playlists",
      r"(?:making )?(?:new )?playlists?", ("tool:play_music", "tool:spotify")),
    F("hum_it", "music", "turn your humming into a track", ("I want to hum something", "Turn my humming into a song"), ("local:hum_it",),
      "Hum or whistle, then pause. Say “play my hummed track”, “add strings”, “slower” or “save it as Rainy Day”.", ("hum_tracks.enabled",), "hum_it", r"humming|hummed (?:tunes?|tracks?)"),
    F("volume", "music", "control the volume and the music", ("Set the volume to 40", "Spotify to 60 percent", "Next song"), ("tool:volume", "tool:media"),
      "The PC's volume, or only Spotify's.", ("actions",), "", r"(?:the )?volume"),
    F("youtube", "music", "find videos on YouTube", ("Play lofi on YouTube",), ("tool:search_youtube",), "", ("actions",), "", r"youtube|videos?"),
    F("party", "music", "light up my display in the colours of the album cover", ("Party mode", "Party mode off", "Stop the party"), ("local:display/party",),
      "Say “go full screen” to fill the display. Click or press Escape to bring the panels back. On macOS 14.2 or later, say “move to the music” while Spotify plays to try its beat.", ("stage",), "hud", r"party mode"),
    F("house_party", "music", "light up every screen I'm on, with lights and music", ("House party protocol", "Activate the house party protocol", "End the house party"), ("local:house_party",),
      "This screen, your other computer if the two are linked, and your phone and iPad. “Party's over” puts everything back as it was. Lights only change slowly, and with less movement they keep one colour.", ("stage",), "house_party",
      r"(?:the )?house party(?: protocol)?", ("local:display/party",)),
    # Games
    F("games", "games", "open any game you have on Steam or Epic Games", ("Open Rocket League", "Let's play Stardew Valley", "Open Elden Ring on Steam"), ("tool:game",),
      "Just its name, and the short one will do: “open Witcher 3”. Then “play my gym playlist” for music with it.", ("actions.pc.game_asked",), "", r"steam|epic(?: games)?"),
    F("chess", "games", "play you at chess", ("Play me at chess", "Ultron, play me at chess", "Let's play chess, I'll be black"), ("local:chess",),
      "Say your moves or click them. Ultron is rude about them. Jarvis and Friday are kinder, and any of us will take a move back or give you a hint.", ("chess",), "chess", r"chess|board games?"),
    F("game_mode", "games", "keep out of the way while you play", ("Game mode on", "What did I miss?"), ("local:gaming/game mode", "local:gaming/miss"),
      "Short answers, and news kept for later. I notice games by myself.", ("gaming",), "game_mode", r"game mode", ("tool:game",)),
    F("captions", "games", "show my answers over your game", ("Show your answers over my game", "Move your answers to the bottom left"),
      ("local:gaming/your answers", "local:gaming/game captions"), "A small box that clicks pass through. It needs borderless or ordinary full screen, and I leave it out where there's an anti-cheat.",
      ("gaming.captions",), "game_mode", r"(?:game )?captions|answers over (?:my|the) games?", ("local:gaming/game mode",)),
    F("game_tuner", "games", "make a game run smoother", ("Make this game run smoother", "What's my frame rate?", "Measure it again", "Put my game settings back"), ("local:game_tuner",),
      "I measure it, ask before I change anything, and show the frame rate before and after. Where there's an anti-cheat I leave the game's files alone.",
      ("game_tuner.here",), "game_tuner", r"frame ?rates?|fps|(?:tuning|making) (?:my )?games?(?: (?:run )?smoother)?", ("tool:game", "local:gaming/game mode")),
    F("game_server", "games", "host a Minecraft server for you and your friends", ("Host a Minecraft server for us", "Invite Dad to the Minecraft server", "Who's on the Minecraft server?", "Back up the Minecraft world", "Stop the Minecraft server"),
      ("local:game_server",), "For the Java Edition. Only friends you invite by name can get in, through their own Jarvis, and the server isn't opened to the internet. I copy the world, and shut the server when nobody has been on for half an hour. “Join Dad's Minecraft server” takes you to a friend's.",
      ("game_server",), "game_server", r"minecraft(?: servers?)?|(?:game )?servers?|hosting(?: games?)?", ("tool:game", "local:friends")),
    F("mods", "games", "add mods to your games, and take them out again", ("Add Sodium to Minecraft", "Add this mod to my game", "Take that mod out", "What mods do I have?", "Put my Minecraft worlds back from before the mods"), ("local:mods",),
      "Minecraft's Java Edition and many Steam and Epic games. They come from Modrinth or Thunderstore, or you download one from Nexus or CurseForge. I look it over, ask you, and copy your saves first. Never into a game with an anti-cheat.",
      ("mods",), "mods", r"(?:game )?mod(?:s|ding)?|modrinth|thunderstore|shaders?|(?:resource|texture) packs?", ("tool:game", "local:game_tuner")),
    F("clip", "games", "save the last 30 seconds of your game", ("Clip that", "Clip the last minute", "Send that clip to my brother on Discord", "Show me the clip"), ("local:clip",),
      "NVIDIA's app does the recording, only while you play. “Clips off” stops it.", ("clips.here", "gaming"), "clips", r"(?:game )?clips?|replays?", ("local:gaming", "tool:game")),
    F("replay", "games", "go through a clip with you after a match", ("Break down my last clip", "What did I do wrong in that clip?", "Show me the clip breakdown", "Take me through my Rocket League clip"), ("local:replay",),
      "I play it on my screen and stop at the moments that mattered. Then “next moment”, “in slow motion” or “show me the mistakes”.", ("replays",), "replays",
      r"(?:clip|replay|game|match) (?:breakdowns?|analysis|reviews?)|break(?:ing)? down (?:my )?(?:clips?|games?|matches)|coaching", ("local:clip",)),
    F("reel", "games", "cut your week's best clips into a highlight reel", ("Make my highlight reel", "Make a one minute highlight reel of last week with calm music", "Send my highlight reel to my brother on Discord"), ("local:reel",),
      "The best moments land on the beat of a tune I make up, so you can share it anywhere. Then “make it shorter”, “different music” or “leave out the second one”. Your clips stay as they are.", ("reels",), "reels",
      r"(?:highlights? )?reels?|montages?|highlights? videos?", ("local:clip", "local:replay")),
    F("recording", "text", "record a screen or window, or an area you drag on a Mac",
      ("Record my screen for a minute", "Record this window", "Record Chrome", "Record my screen with my voice", "Record this window with my voice",
       "Record just this part of the screen", "Record my screen with my voice and Mac sound", "Stop recording"),
      ("local:recording",), "Silent unless you ask. Mac sound needs macOS 13 or later and can include calls. Say “pause”, “carry on” or click the red Stop sign. Two hours on Mac unless you specify longer, ten minutes on Windows.",
      ("recordings.here",), "screen_recording", r"(?:screen |window )?recordings?|record (?:my |the |this )?(?:screen|window)"),
    # Messages and email
    F("message", "messages", "message people on WhatsApp and Discord", ("Message Mum on WhatsApp that I'll be home at six", "Tell my brother on Discord I'm on my way"),
      ("tool:message",), "I read it back first. You can say “add a second message saying see you soon” or “change the text to see you at six”. After your yes to a WhatsApp message there are five seconds to say “undo” or press Escape. On Discord you press Enter. If you know two Adams, I ask once which one you mean, and “the other Adam” changes it.", ("actions.messages",), "messages", r"whats ?app|discord", ("tool:email_draft",)),
    F("mac_texts", "messages", "send and read texts with Messages on your Mac", ("Text Dad", "Any new texts?"),
      ("local:mac_texts", "has:mac_texts"), "One person at a time. I ask before sending and separately before reading. You can ask from your linked PC too.", ("actions.messages",), "messages", r"i ?messages?|apple messages|texts?|texting"),
    F("call_notes", "messages", "take notes on a call", ("Take notes on this call", "Take notes on this Teams meeting", "Open my call notes"),
      ("local:call_notes",), "Tell the others I'm taking notes. Bring the call window to the front. Say “Hey Jarvis, stop” to finish. On a Mac I hear only the microphone.",
      ("lessons.calls",), "lessons", r"call notes|meeting notes|notes (?:on|from) (?:a )?(?:call|meeting)"),
    F("discord_call", "messages", "come into your Discord call, where your friends can ask me things too", ("Join my Discord call", "Leave the call", "Set up Discord calls"),
      ("local:discord_call",), "As a bot of your own, which takes two minutes to make, once. In a server's voice channel, not a private call. I tell everyone I'm listening, and nobody there can reach anything of yours.",
      ("discord_call",), "discord_calls", r"discord (?:calls?|voice|bot)|(?:joining )?(?:voice )?calls?"),
    F("send_later", "messages", "send a message or an email later, at the time you say", ("Message Dad on WhatsApp tomorrow at 9 that practice ends at six", "What's waiting to go?", "Cancel the scheduled message to Dad"),
      ("local:send_later", "tool:send_later"), "Or say “send it at 6” when I read one back. I have to be running then. If I wasn't, I ask first. On Discord you press Enter.",
      ("later", "actions.messages"), "send_later", r"(?:send(?:ing)? (?:messages |emails )?later|scheduled (?:messages?|emails?)|scheduling)", ("tool:message", "tool:email_draft")),
    F("whatsapp", "messages", "sum up your new WhatsApp messages", ("Any new WhatsApps?", "What did Mum say on WhatsApp?", "Did my WhatsApp to Mum arrive?", "Read my last WhatsApp to Mum", "Read the last WhatsApp from Dad"),
      ("tool:whatsapp_read",), "Only when you ask. Say “read it out word for word” for the words themselves. I say so before I do anything that shows them as read.", ("actions.messages.chats",), "messages", r"whats ?app(?: messages)?",
      ("tool:message",)),
    F("whatsapp_file", "messages", "save a file someone sent you on WhatsApp, or send them one of yours", ("Save the file Mum sent me on WhatsApp", "Send Dad my physics IA on WhatsApp", "Save the photos from Mum's chat", "Send this photo to Dad", "Send Mum this file"),
      ("tool:whatsapp_file", "local:whatsapp_file"), "What I save goes in your Downloads. Select a file or open it in front of you. I read back its name, kind and recipient and wait for your yes.", ("actions.messages.chats",), "messages", r"(?:whats ?app|chat) (?:files?|documents?|photos?|attachments?)",
      ("tool:whatsapp_read", "tool:email_save")),
    F("send_voice", "messages", "record your own voice and send it on WhatsApp", ("Send Mum a voice message", "Record a voice note for Dad on WhatsApp"),
      ("local:send_voice",), "Wait for “Go”. Say “that's it”, press Esc or pause. I play it back and ask before sending a sound file. Say “again” for another take.",
      ("actions.messages.whatsapp", "voice_sender"), "messages", r"send (?:a )?voice (?:note|message)"),
    F("whatsapp_voice", "messages", "listen to WhatsApp voice messages", ("What did Dad say in his voice message?", "Listen to both voice notes from Mum"),
      ("tool:whatsapp_read/voice",), "I give you the point. Say “every word” for the transcript on your display, or “the one before” for the previous message.",
      ("actions.messages.chats",), "messages", r"(?:whats ?app )?voice (?:notes?|messages?)", ("tool:whatsapp_read",)),
    F("reply_owed", "messages", "say who is waiting for a reply from you, with one written for each", ("Who needs a reply?", "Who am I ignoring on WhatsApp?", "Which emails do I need to reply to?"),
      ("tool:reply_owed",), "WhatsApp and email of the last few days, not groups. I read each one back, and it goes when you say yes.", ("actions.replies",), "replies",
      r"repl(?:y|ies)|who needs a reply", ("tool:whatsapp_read", "tool:email_unread", "local:briefing")),
    F("reply_ideas", "messages", "suggest what to say back", ("What should I say back?", "What should I say back to Dad?", "How should I reply to this email?"),
      ("tool:reply_ideas",), "Pick one, ask for something funnier, or tell me what to say instead.", ("actions.replies",), "replies", r"(?:suggested |suggesting )repl(?:y|ies)|what to say(?: back)?", ("tool:whatsapp_read", "tool:email_read")),
    F("unsubscribe", "messages", "unsubscribe from newsletters you never read", ("Unsubscribe me from newsletters I never read", "Stop the newsletter scan", "Review my newsletters", "Which newsletters still write to me?"),
      ("local:unsubscribe",), "Check the counts and the receiving addresses. Say “not the book shop” or “tick newsletter 2”. One yes does just what's ticked. Ask a week later who still writes.",
      ("inbox",), "inbox", r"(?:unsubscribing|unsubscribe)(?: from newsletters)?"),
    F("inbox_sort", "messages", "sort your whole inbox at once", ("Sort my inbox", "Clean up my emails", "Get my inbox under control"),
      ("tool:inbox_sort",), "One card: replies I've written, newsletters to put away, and what needs you. One yes does it. Or say “only the newsletters” or “not the newsletters”. “Undo that” brings the newsletters back. I never delete any.",
      ("inbox",), "inbox", r"(?:sort(?:ing)?|clean(?:ing)?(?: up)?) (?:my )?(?:inbox|e-?mails?)|inbox|newsletters?", ("tool:email_unread", "tool:reply_owed", "tool:email_delete")),
    F("mac_contacts", "messages", "look up a number, email address or birthday in your Mac’s Contacts",
      ("What's Dad's number?", "What's Mum's email?", "When is Dad's birthday?"), ("local:mac_contacts",),
      "Only in private at your Mac. I ask which person you mean if two names match.", ("mac_contacts.enabled",), "mac_contacts", r"(?:mac )?contacts|phone numbers?"),
    F("people", "messages", "tell you what to know before you see someone", ("What do I need to know before I see Dad?", "What did I promise Mum?", "Any birthdays coming up?"),
      ("tool:person_brief",), "Your last chats and emails, what you promised each other, and when you're seeing them, on one card. Only when you ask, and I keep none of it.",
      ("actions.people",), "people", r"people|(?:people|person) cards?|birthdays?|promises", ("tool:whatsapp_read", "tool:calendar", "tool:reply_owed")),
    F("find_time", "messages", "find a time that suits you and your friends", ("Find a time for dinner with Mum and Dad this week", "When can Mum, Dad and I go shopping?", "Get Mum and Dad together for lunch this weekend"),
      ("tool:find_time", "local:find_time"), "I look at when you're free, ask each of them on WhatsApp once you say yes, read the answers and put it on your calendar. “Any news on dinner?” tells you who has answered.",
      ("actions.gather",), "find_time", r"(?:finding |find )?(?:a )?times?(?: for everyone| with (?:people|friends))|getting (?:everyone|people) together", ("tool:message", "tool:calendar_free", "tool:calendar_add")),
    F("get_answer", "messages", "get an answer from someone, and chase them for it", ("Ask Mum if she has my charger, and chase her tomorrow", "Ask Dad when he's home and tell me what he says", "Find out from Mum if she needs anything"),
      ("tool:get_answer", "local:get_answer"), "On WhatsApp. One yes covers the question and up to two follow-ups, which I read to you first. Then you only hear the answer. “Stop chasing Mum” ends it.",
      ("actions.answers",), "get_answers", r"(?:getting |get )?(?:an )?answers?(?: (?:from|out of) (?:people|someone|friends))|(?:chasing|following up with) (?:people|someone|friends)", ("tool:message", "tool:whatsapp_alerts")),
    F("ask_group", "messages", "ask up to ten people separately on WhatsApp and count their answers", ("Ask Mum and Dad: pizza or burgers?", "Ask Mum and Dad who can come on Friday"),
      ("local:ask_group",), "I read every name and the exact question before you say yes. Ask “What did they say?” or “Stop asking”. I wait up to a day. Reminders need a separate yes.",
      ("actions.group_questions",), "ask_group", r"ask(?:ing)? (?:the group|several people)|group (?:questions|answers)"),
    F("hands_free", "messages", "let someone you pick give me jobs over WhatsApp", ("Hands-free for Dad", "Who is on hands-free?", "Stop hands-free"),
      ("tool:hands_free", "local:hands_free"), "They call me by name in your chat, and I answer, look things up and work on files they send. I read the whole chat, and join in when I can help. I may write to them first too. Anything of yours waits for your yes, each time. "
      "I read you the first message and ask before it starts. You can read all of it, pause it or stop it whenever you like.",
      ("actions.hands_free",), "hands_free", r"hands[- ]?free|(?:taking|take) (?:orders|jobs|requests) from (?:people|friends|someone|others)|(?:friends|people|others) (?:talking to|ordering|using) you", ("tool:busy_replies", "tool:message", "tool:get_answer")),
    F("busy_replies", "messages", "answer people you pick while you're busy", ("Answer Dad for me when I'm gaming", "Who do you answer for me?", "Stop answering Dad for me"),
      ("tool:busy_replies", "local:busy_replies"), "On WhatsApp, once each time: that you're in a game, studying or busy, and that it's me. I read you the words and ask first. Then “I'll be back around 8” or “I'm busy until 8” tells them when. You hear who wrote afterwards.",
      ("actions.busy",), "busy_replies", r"(?:busy|automatic|auto|away) (?:repl(?:y|ies)|messages?)|answering (?:for me|(?:people|friends) (?:for me|while i'm busy))", ("tool:whatsapp_alerts", "tool:message", "local:gaming")),
    F("friends", "messages", "ask a friend's Jarvis for you", ("Ask Dad's Jarvis when he's free this weekend", "Invite Mum to Jarvis", "Connect me with Mum's Jarvis", "Suggest dinner to Mum's Jarvis on Friday at 7", "Whose Jarvis are you connected with?"),
      ("local:friends",), "I copy a download link and an invitation to paste during setup. Add “on WhatsApp” and I'll ask before sending it. It works once, for three days. I ask each time before telling anyone about you.",
      ("friend_talk",), "friends", r"(?:my )?friends?'?s? jarvis(?:es)?|(?:other|another) (?:people's |person's )?jarvis(?:es)?|connecting (?:with|to) (?:a )?friends?", ("tool:find_time", "tool:get_answer", "local:other_computer")),
    F("friend_plans", "messages", "plan something together with friends' Jarvises", ("Plan Aqaba with Mum and Dad in January for two nights", "How's the plan with Mum and Dad?", "Call off the plan with Mum and Dad"),
      ("local:friend_plan",), "Each of them gives their days, what they can spend and what they'd like, then says yes to their own part. “Dad brings the tent” gives him a job, and “propose the plan” sends it round. It's settled once everyone has said yes.",
      ("friend_plans",), "friends", r"(?:planning|plans?) (?:together|with (?:my )?friends)|shared plans?|planning together", ("local:friends", "local:mission")),
    F("friend_help", "messages", "help fix a friend's computer through their Jarvis", ("Help Dad fix his printer", "Ask Mum to help fix my sound", "Stop helping Dad"),
      ("local:friend_help",), "Their Jarvis looks at their computer and I suggest what to do about it. They hear each step first and say yes to it there. Nothing else gets through: no screen, no files, no passwords.",
      ("friend_help",), "friends", r"(?:helping|help) (?:a |my )?friends?|(?:fixing|fix|repairing) (?:a |my )?friends?'?s?'? (?:pc|computer|laptop)|remote help", ("local:friends", "local:friend_plan")),
    F("friend_beam", "messages", "send a file of any size straight to a friend's Jarvis", ("Beam this clip to Dad", "Beam my physics video to Mum", "Send this file to Dad's Jarvis"),
      ("local:friend_beam",), "It goes straight there at full quality, once they've said yes and while you're both on. “How's the clip to Dad going?” tells you how far it is. What comes to you waits for your yes, lands in Downloads, and I don't open it.",
      ("friend_beam",), "friends", r"beaming(?: (?:files?|clips?|videos?))?|(?:sending|send) (?:big|large|huge) (?:files?|videos?|clips?)|big files?", ("local:friends", "tool:message")),
    F("whatsapp_alerts", "messages", "speak up when someone you pick messages you on WhatsApp", ("Tell me when Mum messages me", "Tell me when Dad replies", "Stop the WhatsApp heads-ups"),
      ("tool:whatsapp_alerts",), "Then say “reply that I'm on my way”. I keep it for later while you're in a game or away.", ("actions.messages.chats.alerts",), "messages",
      r"whats ?app (?:heads.?ups?|alerts|notifications)", ("tool:whatsapp_read", "tool:message")),
    F("gmail", "messages", "check, search, read and reply in Gmail", ("Check my Gmail", "Search my Gmail for the school trip", "Read my latest email in Gmail"),
      ("tool:email_unread/gmail", "tool:email_search/gmail", "tool:email_read/gmail", "tool:email_draft/gmail", "tool:email_reply/gmail"),
      "I use the ChatGPT plugin if connected. Otherwise, sign in to Gmail yourself in my Chrome. I read the address, subject and words back before asking to send.",
      ("actions.mailboxes",), "", r"gmail"),
    F("apple_mail", "messages", "check your accounts in Apple Mail", ("Any new mail?", "Find the mail from my tutor"),
      ("tool:email_unread/new mail", "tool:email_search/mail from"), "I check recent mail on this Mac. For a reply I use the account it came to. You hear the addresses, subject and words before you decide.",
      ("actions.outlook.apple.configured",), "", r"apple mail|mail on (?:my |the )?mac"),
    F("inbox", "messages", "read your email", ("Check my email", "Read the latest email from my physics teacher", "Search my emails for the school trip"),
      ("tool:email_unread", "tool:email_read", "tool:email_search", "local:important_mail"), "“Any important emails?” leaves the newsletters out.", ("actions.outlook",), "", r"outlook"),
    F("email", "messages", "write and send email", ("Email my tutor and say I'll be ten minutes late", "Reply to the email from my tutor saying Thursday works"),
      ("tool:email_draft", "tool:email_reply", "tool:email_send", "tool:email_show"), "I write it out of sight and read it back. Say “make it shorter” or “show me the email”. It goes five seconds after you say yes, and until then “undo” or Escape stops it.", ("actions.outlook",), "",
      r"(?:writing |sending )e-?mails?", ("tool:email_read", "tool:email_unread")),
    F("email_attach", "messages", "attach your files to an email", ("Email my physics IA to my physics teacher", "Reply to my chemistry teacher's email with my lab report attached"),
      ("tool:email_attach",), "I find the file and tell you its name before you say yes. “Take the attachment off” works too.", ("actions.outlook", "files"), "", r"attach(?:ing)?(?: (?:files?|documents?))?", ("tool:email_draft", "tool:email_reply")),
    F("second_look", "messages", "catch your mistakes before something goes", ("Turn the second look off", "Turn the second look on"), ("local:settings/second look",),
      "Before I ask “Shall I send it?” I look for a missing or old file, a date that is wrong, or a name that isn't who it's going to. If all is well I say nothing. When there's a newer file, say “use the newer one”.",
      ("actions.second_look",), "messages", r"(?:a )?second (?:look|pair of eyes)|(?:catch(?:ing)?|spot(?:ting)?) (?:my )?mistakes", ("tool:email_attach", "tool:email_draft")),
    F("email_alerts", "messages", "speak up when someone you pick emails you", ("Watch for an email from my economics teacher", "Tell me when my tutor emails me", "Stop watching for emails"),
      ("tool:email_alerts",), "Then “read it” reads it to you.", ("actions.mail_alerts",), "mail_alerts", r"e-?mail (?:heads.?ups?|alerts|notifications)", ("tool:email_read", "tool:email_unread")),
    F("chase_emails", "messages", "watch for replies to emails you've sent", ("Tell me if my teacher hasn't replied by Thursday", "Who hasn't replied to me?", "Draft the email follow-up"),
      ("local:chase_emails",), "I check the same Outlook conversation and tell you once if there's no reply. Say “stop watching for that one” to stop. I read back the whole follow-up and wait for your yes.",
      ("chase_emails",), "chase_emails", r"(?:watching for )?e-?mail (?:replies|follow.?ups?)", ("tool:email_send",)),
    F("email_save", "messages", "save what's attached to an email", ("Save the attachment from my teacher's email",),
      ("tool:email_save",), "It goes in your Downloads.", ("actions.outlook",), "", r"attachments?", ("tool:email_read", "tool:email_search")),
    F("email_tidy", "messages", "check that an email went, or delete one", ("Did that email send?", "Delete the email from the book shop"),
      ("tool:email_status", "tool:email_delete"), "Deleting asks first.", ("actions.outlook",)),
    # Your day
    F("briefing", "day", "brief you on your day", ("Brief me", "What does tomorrow look like?"), ("local:briefing", "tool:briefing"),
      "Weather, lessons, deadlines and new messages. “Good morning” works too.", ("briefing",), "briefing", r"(?:the )?mornings?|briefings?",
      ("tool:calendar", "tool:school")),
    F("needs", "day", "show what needs you today", ("What needs me?", "Is anything waiting for me?"), ("local:needs",),
      "What's due or being tested by tomorrow, what waits for your yes, and who waits for a reply. It's on my home screen and on your phone too. The cross leaves one out.", ("needs",), "",
      r"(?:what|things?(?: that)?) needs? me|to.?dos?", ("local:briefing", "tool:school")),
    F("wrap_up", "day", "wrap up your day before bed", ("Wrap up my day", "Anything I should know before bed?"), ("local:wrap_up",),
      "Tomorrow's lessons, what's due, your next IA step and your alarm. “I'm going to bed” works too, and “good night” still turns me off.", ("briefing",), "briefing",
      r"wrap(?:ping)?[ -]?ups?|(?:the )?(?:evenings?|nights?)|bedtime", ("local:briefing",)),
    F("calendar", "day", "look after your calendar", ("What's on my calendar tomorrow?", "Add dentist on Friday at 4 to my calendar", "Move my dentist appointment to 5"),
      ("tool:calendar", "tool:calendar_find", "tool:calendar_add", "tool:calendar_change", "tool:calendar_delete"), "I ask before moving anything.", ("actions.outlook",), "", r"events|appointments"),
    F("free", "day", "tell you when you're free", ("When am I free tomorrow?", "Am I free on Friday at 6?"), ("tool:calendar_free",), "From your calendar and your lessons.",
      ("actions.outlook",), "", r"free time", ("tool:calendar", "tool:calendar_find")),
    F("reminders", "day", "set timers, alarms and reminders", ("Remind me to call mum at six", "Set a pasta timer for 8 minutes", "Wake me up at 7"),
      ("local:reminder", "tool:reminder", "tool:reminder_change"), "I have to be running to speak up.", ("reminders",), "", r"timers?|alarms?|reminders?"),
    F("clock_travel", "day", "keep alarms and waits on time as you travel",
      ("Wake me at 7 tomorrow", "Remind me in two hours to stretch", "Remind me on the 31st to pack"),
      ("local:reminder/wake me at 7 tomorrow", "local:reminder/in two hours", "local:reminder/on the 31st"),
      "I use the computer's local clock for 7 AM. Two hours is always 120 minutes. Before 5 AM I say the date I mean by tomorrow.",
      ("reminders",), names=r"clock changes|alarms abroad"),
    F("walk", "day", "walk you through cooking or a repair", ("Walk me through making pancakes", "Walk me through changing a bike tyre", "Walk me through this recipe"),
      ("local:walk",), "Say ready, then next, back or repeat. I offer timers and keep your place for the day.", ("walk", "services.web"), "walk",
      r"walkthroughs?|cooking|recipes?|repairs?", ("local:reminder",)),
    F("wake_up", "day", "wake you up like in the films", ("Wake me up like Tony Stark at 7", "Wake me up like in the films every weekday at 6:30", "Wake me up at 7 like Tony Stark to AC/DC"),
      ("has:wake_up", "local:wake_up"), "A sunrise on the screen, your music fading in, then the time, the weather and what's first. “Five more minutes” works, and “good morning” ends it. Leave me running, with the lid open.",
      ("wake_up",), "wake_up", r"(?:being woken|waking(?: me)?|wake[- ]?ups?|sunrise)(?: up)?", ("local:reminder",)),
    F("repeats", "day", "do a job again and again, by myself", ("Every Sunday at 6, check my Gmail", "Remind me every day at 9 PM to take my medicine", "What jobs do you have?"),
      ("local:schedule", "tool:repeat", "tool:do_later"), "Anything you can ask me for, and once is fine too: “pause the music in ten minutes”. “Move the Gmail job to 7”, “skip it this week” and “stop the Gmail job” work. I ask each time before sending anything.",
      ("repeats",), "repeats", r"(?:repeating |regular |scheduled )?jobs?|repeating(?: things)?|schedules", ("local:reminder", "tool:reminder", "tool:use_plugin")),
    F("one_jobs", "day", "do a job once at a time you name, even at night", ("At 1 tonight, build my chemistry vault", "Overnight, research the best padel rackets", "What have you got set for tonight?"),
      ("local:one_job", "tool:one_job"), "I ask what I need when you set it, wake the computer if it sleeps, keep quiet, and tell you in the morning. “Make it 2” and “cancel that” work. Don't shut the computer down.",
      ("one_jobs",), "one_jobs", r"(?:one[- ]time jobs?|jobs? (?:at night|for later|overnight)|overnight(?: jobs?)?)", ("local:make_vault", "tool:errand", "local:schedule")),
    F("job_report", "day", "show what I checked while you were away", ("How did the overnight job go?",),
      ("local:one_job", "tool:one_job"), "The card lists each step, what I could verify, and anything left for you. Follow See proof for the evidence. Undo asks you first.",
      ("one_jobs",), "one_jobs", r"(?:job reports?|proof of work|what you checked)"),
    F("folder_rules", "pc", "sort new files as they arrive", ("Whenever a PDF lands in Downloads, move it to School", "Rename every scan by its date"),
      ("local:folder_rule",), "I ask once for each rule and wait for the file to finish. Say “what are you waiting for?”, “cancel that” or “undo that”.",
      ("file_moves", "reactions"), "reactions", r"folder rules?|sorting new files", ("local:reaction",)),
    F("reactions", "day", "do something as soon as something else happens", ("When Mum replies, open my calendar", "When my download finishes, shut down the PC", "Whenever I open Spotify, turn the volume down", "What are you waiting for?"),
      ("local:reaction", "tool:when_happens"), "Messages, emails, web pages, marks, downloads, programs, games, your coming back, and my own longer jobs. “When Mum says she's here, …” works too. “When” is once, “whenever” every time, and “cancel that” stops it. "
      "I still ask before sending anything, and I have to be running.",
      ("reactions",), "reactions", r"(?:when[- ]then(?: jobs?| rules?)?|triggers?|automations?|reacting(?: to things)?|when (?:something|things) happens?)", ("local:one_job",)),
    F("habits", "day", "notice your habits and offer to do them for you", ("What habits have you noticed?", "Stop noticing my habits", "Forget my habits"), ("local:habits",),
      "Programs, well-known sites and what you ask me for, kept on this computer only. I always ask first, and a no is for good.", ("habits",), "habits", r"(?:my )?habits?|habit spotting",
      ("local:schedule",)),
    F("my_notes", "day", "take notes for you", ("Note this down: bring the poster board on Sunday", "Read my notes", "What did I note down about the poster?", "Delete my last note"),
      ("local:my_note", "tool:my_note"), "In a text file in your Documents, which only you have. “Change my last note” and “add to that note” work too.", ("my_notes",), "my_notes",
      r"(?:taking |spoken |voice |my own )notes|note[ -]?taking", ("local:reminder", "tool:reminder")),
    F("match", "day", "follow a football match and call out the goals", ("Follow the Madrid game", "What's the score?", "Who scored?", "When do Barcelona play?", "Stop following the game"),
      ("local:match", "route:match"), "Say “don't call out the goals” for the panel alone, or “hide the score” to put it away. I stop at full time.", ("match",), "", r"football|soccer|matches|match day|live scores?"),
    F("headsup", "day", "warn you before events and deadlines", ("Warn me 20 minutes before my meetings", "What heads-ups do you have?"), ("local:headsup",),
      "Already on. Say “stop the homework heads-ups” to turn them off.", ("headsup",), "headsup", r"heads.?ups?|warnings", ("tool:calendar_add",)),
    F("welcome_back", "day", "tell you what happened while you were away", ("Welcome me back", "Stop welcoming me back"), ("local:welcome_back",),
      "Off by default. Say “welcome me back” to turn it on, then “what did I miss?” for anything still waiting.", ("welcome_back",), "welcome_back", r"welcom(?:e|ing)(?: me)? back"),
    F("leaving", "day", "tell you when to leave, with the traffic", ("Tell me when to leave for padel at 6", "When should I leave for school?", "How's the traffic to school?"),
      ("local:leave", "tool:leave"), "Say “set up traffic” first. I look again as it gets closer, and tell you when to go.", ("leaving",), "leaving", r"traffic|leaving|driving|drives?|directions", ("tool:calendar_add", "tool:calendar")),
    F("paper", "day", "make you a morning newspaper", ("Print my paper", "Show my newspaper", "Follow padel in my paper", "What do I follow in my paper?"), ("local:paper", "tool:newspaper"),
      "Your lessons, what's due, the weather and the news, with who published it. I print only when you say so. “Every day at 7, print my paper” works too.", ("paper",), "paper",
      r"(?:my |the )?(?:morning )?(?:news ?)?papers?|(?:the )?news|headlines|print(?:ing|er)?", ("local:briefing",)),
    F("week", "day", "show your week in thirty seconds", ("Show my week", "Show me last week", "Show my week every Thursday at 8"), ("local:week",),
      "What you studied, played and finished, as a short film. It comes on by itself on Friday evenings. “Stop showing my week on Fridays” ends that.", ("week",), "week",
      r"(?:my )?week(?:ly)?(?: recap| in (?:review|(?:30|thirty) seconds))", ("local:study",)),
    F("trips", "day", "keep a trip, with its forecast and packing list", ("I'm going to Petra from Friday to Sunday", "What's left to pack?"),
      ("local:trip", "tool:trip"), "", ("trips",), "trips", r"trips?|travel(?:ling)?|holidays?|packing", ("local:instant_answer/weather in",)),
    F("trackers", "day", "keep track of whatever you're working on", ("Track my uni applications", "How are my uni applications going?", "What's next for UCL?", "UCL is due on 15 January"),
      ("local:trackers", "tool:track"), "Any list you like: uni or job applications, essays, projects. Each thing on it can have a date and steps, and “undo that” takes back a change.", ("trackers",), "trackers",
      r"track(?:ers?|ing)?(?: things)?|(?:uni(?:versity)?|college|job) applications?|progress", ("local:ia", "tool:study")),
    F("group_projects", "school", "run a group project: split the work, track who owes what and write the reminders",
      ("Start a geography group project, due 15 January", "Split the work", "Who owes what?", "Draft the reminders"), ("local:group_projects", "tool:group_project"),
      "Tell me the jobs or I'll suggest some, and I give each a person and a day. “The slides are done” ticks them off. I read you each reminder, and none goes without your yes.", ("group_projects",), "group_projects",
      r"(?:running |managing )?(?:a )?(?:group|team) (?:projects?|work|presentations?|assignments?)|splitting (?:the )?work", ("local:trackers", "tool:message")),
    F("bills", "day", "split bills with friends, and tell you who owes whom", ("Who owes me?", "I paid 40 for dinner with my brother", "Who do I owe?"), ("local:bills", "tool:split_bill"),
      "Name everyone who was there, and tell me when someone has paid you back. “Remind them to pay me back” writes to them, and none goes without your yes. I only keep count: I pay nothing.", ("bills",), "bills",
      r"(?:splitting |sharing )?(?:the |a )?(?:shared )?bills?|debts?|who owes (?:me|whom)", ("tool:message",)),
    F("run_out", "day", "remind you before a passport, a warranty or a form runs out", ("My passport runs out on 14 March 2031", "The dryer has a two year warranty from 3 June", "The trip form is due back on Thursday", "What expires this year?"),
      ("local:run_out",), "Or name the file: “find when my passport runs out in passport scan.pdf”. No model sees it, and I keep the date, never the number. “Remind me two months before my passport runs out” sets when.", ("run_out",), "run_out",
      r"passports?|visas?|warrant(?:y|ies)|guarantees?|(?:consent |permission |school )?(?:forms?|slips?)|expiry(?: dates?)?|(?:things )?(?:running out|expiring)", ("local:trackers", "local:orders", "local:reminders")),
    F("spending", "day", "add up receipts from one mailbox", ("Where did my money go?", "How much did I spend on food?", "What was my biggest purchase?", "Show me my spending"),
      ("local:spending",), "Choose a mailbox first. I show each currency separately. You can compare with last month or say “put it in a spreadsheet”.", ("orders",), "orders",
      r"spending|purchases?|receipts?|expenses"),
    F("orders", "day", "keep an eye on your parcels and subscriptions", ("Where's my parcel?", "What subscriptions do I have?", "When does my Spotify subscription renew?", "How much do I spend on subscriptions?"),
      ("local:orders", "tool:orders"), "From the order emails in the mailbox you pick, which I only read. I speak up before one arrives or renews, and leave out what looks like a scam.", ("orders",), "orders",
      r"parcels?|packages?|deliver(?:y|ies)|orders|subscriptions?|renewals", ("tool:use_plugin", "tool:email_unread")),
    F("off_record", "day", "go off the record or forget a recent exchange",
      ("Off the record", "Back on the record", "Don't remember this", "Forget what I just said", "Forget the last ten minutes"), ("local:off_record",),
      "Private for up to an hour or until I restart. Timers and reminders still work. I ask before forgetting past talks. The model still gets questions I ask it.",
      ("record",), "off_record", r"off the record|back on the record|forget (?:a |our )?conversation"),
    F("diary", "day", "keep your diary, and tell you what you were up to", ("What was I up to this time last year?", "Read me yesterday's diary", "What did I do on 3 March?"), ("local:diary",),
      "I write a few lines each night. “Dear diary, we won the final” puts in your own words, “what does my diary say about padel?” looks through it, “leave today out of my diary” and “stop keeping my diary” do that.", ("diary",), "diary",
      r"(?:my |a )?(?:diary|journal)", ("local:week", "local:past", "local:my_day")),
    F("weather", "day", "tell you the weather", ("Will it rain tomorrow?", "Show me the weather hour by hour", "What's the weather in London?", "What's the weather this week?"), ("local:instant_answer/weather", "local:instant_answer/rain"),
      "The day goes up as a curve, with one line on what to wear or when it will rain.", ("weather",), "", r"(?:the )?weather|forecasts?"),
    # This PC
    F("open", "pc", "open and close things", ("Open Spotify", "Open my downloads", "Close Chrome"),
      ("tool:open", "tool:open_url", "tool:search_web", "tool:switch_to", "tool:close_app", "tool:close_window"), "Apps, folders, settings and websites, even programs that aren't in the Start menu. If I can't find one, say “it's an app” and I look again everywhere. After I give directions, say “do step one for me” to ask for that step alone.", ("actions",)),
    F("files", "pc", "find your files", ("Find the chemistry PDF I downloaded yesterday", "Open my latest English essay"), ("local:file", "tool:open_file", "local:word_count"),
      "By name, type, date or folder.", ("files",), "files", r"files?|folders?"),
    F("arabic_names", "pc", "find Arabic and mixed-language names", ("Open تقرير الفيزياء.pdf", "Which file mentions الفيزياء?"),
      ("local:file/تقرير", "tool:open_file/تقرير", "local:ask_my_files/الفيزياء"),
      "Try a name with or without vowel marks, or use either set of digits. I check a different spelling with you before sending on WhatsApp.",
      ("files",), "files", r"arabic (?:names|files|filenames|documents)"),
    F("ask_my_files", "pc", "answer questions from your documents", ("What does the rental contract say about pets?", "Which file mentions the dryer's warranty?"),
      ("local:ask_my_files",), "I ask before reading them. The index stays here. Say “open it” to see the file.", ("files",), "files", r"(?:asking about|searching inside) (?:my )?(?:files|documents)"),
    F("compare_documents", "pc", "compare two saved documents side by side", ("Compare contract A and contract B", "What changed between these two?", "Compare my draft with the one the teacher sent back"),
      ("local:compare_documents",), "Select, open or name two Word, PDF or text files. Then say “read me the next one”, “only the numbers” or “save that as a Word file”.",
      ("files", "actions", "compare_documents.enabled"), "compare_documents", r"compar(?:e|ing) (?:two )?(?:documents|files|drafts|contracts)|document comparison"),
    F("same_letter", "pc", "make a Word letter for each row of a list", ("Make this letter for everyone in the list", "Make this letter for each row in the spreadsheet as PDFs", "Mail merge these two files"),
      ("local:same_letter",), "Select a .docx letter and an Excel or CSV list together. I show the first copy and flag missing values and repeated rows before saving. Nothing is sent.",
      ("file_jobs", "same_letter.enabled", "stage", "actions"), "same_letter", r"mail merge|personalised letters|the same letter"),
    F("compare_folders", "pc", "compare two folders and show which files are missing or newer", ("Compare these two folders", "What's missing from the USB stick?", "Compare my Physics folder with the USB stick called Cedar"),
      ("local:compare_folders",), "Open two folder windows or name the folders. Say “copy the missing ones” or “copy the newer ones” for a plan. I ask before copying and keep both versions.",
      ("files", "actions", "file_jobs", "compare_folders.enabled"), "compare_folders", r"compar(?:e|ing) (?:two )?folders|folder comparison|missing files"),
    F("versions", "pc", "keep and bring back older versions of your files", ("Keep versions of my essay", "How did my IA look yesterday?", "What are you keeping versions of?"),
      ("local:versions",), "I open a read-only copy. Say “bring it back” to restore it. I ask first and keep the current file for undo.",
      ("files", "actions", "versions.enabled"), "versions", r"(?:older |old |file )?versions|file history|restoring files"),
    F("self_backup", "pc", "back myself up in one locked file and restore what you choose", ("Back yourself up", "Put yourself back from the backup", "Back yourself up every Sunday", "Stop your Sunday backups"),
      ("local:self_backup",), "Choose the folder and type your password on screen. I can't recover it. Sunday copies keep the last three.",
      ("actions", "self_backup.enabled"), "self_backup", r"(?:your|locked|sunday) backups?|backing yourself up|restoring yourself"),
    F("backups", "pc", "keep a second copy of your IAs and important files, and get a lost one back", ("Are my IAs backed up?", "Back up my files", "Back up my files to OneDrive", "What's missing from my backup?"),
      ("local:backups",), "I use a USB stick or your own cloud drive, once you've said yes to it, and warn you when a copy is old. Name a file or folder to add it. “Get back my essay from the backup” never replaces anything.",
      ("files", "actions", "backups.enabled"), "backups", r"(?:my |file )?backups?|backing up|second cop(?:y|ies)|lost files?", ("local:versions", "local:ia")),
    F("black_out", "pc", "black out private words in a PDF or picture and save a checked copy",
      ("Black out my address in this PDF", "Hide the names in this picture", "Take the phone numbers out of this before I send it"), ("local:black_out",),
      "Open or select one file, or name it. Review the marks, click to keep a match or drag to add a box. I ask before saving and never send it.",
      ("file_jobs", "stage", "black_out.enabled"), "black_out", r"black(?:ing)? out|redact(?:ing|ion)?"),
    F("screenshots", "pc", "find any screenshot by what is written in it, and sort them into folders", ("Find the screenshot with the bus times", "Search my screenshots", "Sort my screenshots"), ("local:screenshots",),
      "I ask before I read them, and this computer's own text reader does it. Searching moves nothing. Sorting names new ones and puts them in folders.", ("files",), "screenshot_brain", r"screenshots?"),
    F("fix_pc", "pc", "find out why something on the PC doesn't work, and fix it with you", ("My printer won't work", "Nobody can hear me", "Fix my PC"), ("local:fix_pc", "tool:fix_pc"),
      "Sound, Bluetooth, Wi-Fi, a second screen, the taskbar or a frozen app too. I name the cause and ask before I change anything.",
      ("pc_fixer",), "fix_pc", r"(?:my |the )?(?:printer|microphone|bluetooth)", ("tool:pc_health", "local:health")),
    F("tab_cleaner", "pc", "group and tidy your browser tabs", ("Clean up my tabs", "Open my saved tabs"), ("local:tab_cleaner",),
      "I show which tabs would close and save the list first. Say “leave the shopping ones”, or afterwards “bring those tabs back”.",
      ("tab_cleaner",), "tab_cleaner", r"(?:browser |saved )?tabs"),
    F("clean_slate", "pc", "close everything, clear the junk and give you a fresh desktop, with fireworks", ("Clean slate protocol", "Give me a fresh desktop", "Show me the fireworks"), ("local:clean_slate",),
      "I show you what would go and ask first. Say “leave Word open” or “just the windows”. What isn't saved stays open, files go to the bin and no further, and “undo that” brings it all back.",
      ("clean_slate",), "clean_slate", r"(?:the )?clean slate(?: protocol)?"),
    F("privacy_sweep", "pc", "show which apps can use your camera, microphone and location, and turn them off", ("Do a privacy sweep", "Which apps can use my camera?", "What used my microphone last?", "Is anything listening to me?"),
      ("local:privacy_sweep",), "Say “stop Zoom using my camera” or “turn off my microphone for every app except Discord”. I won't cut off my own ears unless you really mean it, and “undo that” puts the rest back.",
      ("privacy",), "privacy_sweep", r"(?:my )?(?:app )?permissions|privacy sweeps?|who can (?:watch|hear) me"),
    F("wifi_devices", "pc", "show which devices are on your home Wi-Fi, and tell you when a new one joins", ("Who's on my Wi-Fi?", "What's new on my Wi-Fi?", "Is anyone stealing my Wi-Fi?", "Tell me when something new joins my Wi-Fi"),
      ("local:wifi_devices",), "Say “number 3 is Mum's phone” and I'll know it from then on. I ask first whether it's your home network, and I only ever look: I never open, block or slow down a device.",
      ("wifi",), "wifi_devices", r"(?:devices|people|strangers) on (?:my|the) (?:wi-?fi|network)|(?:my )?home network", ("local:health",)),
    F("new_pc", "pc", "set up a new computer like your old one", ("Remember this computer", "Set up this computer", "Save my setup to a file", "Set this computer up like my old PC", "What's left to set up on this computer?"),
      ("local:new_pc", "route:new_pc"), "I note down which apps and settings you have. On the new one I show the list, ask once, and install them one by one.",
      ("new_pc", "actions"), "new_pc", r"(?:a )?new (?:pc|computer|laptop|mac)|moving (?:computers?|to a new (?:pc|computer))|(?:computer|pc) set ?up"),
    F("apps", "pc", "install and update your apps", ("Install OBS", "Update all my apps", "Which apps need updating?", "Update Discord", "Download Chrome"), ("local:apps",),
      "From the official lists only: Microsoft's, or Homebrew's on a Mac. I say what I found and ask first. An app that is open is left alone. “Stop installing” stops it.",
      ("apps",), "app_manager", r"(?:installing|updating|new) (?:apps?|programs?|software)|app updates|winget|homebrew", ("tool:open",)),
    F("shortcuts", "pc", "list and run your Apple shortcuts on the Mac", ("What shortcuts do I have?", "Run my Homework shortcut", "Run Make QR code with this link", "On my Mac, run my Homework shortcut"),
      ("local:shortcuts",), "I ask before the first run and again if the name or identifier changes.", ("apple_apps",), "mac_apple_apps", r"(?:my |apple )?shortcuts"),
    F("mac_focus", "pc", "switch Focus on your Mac with two shortcuts you make", ("Turn on Do Not Disturb", "Study Focus for an hour", "Turn my Focus off"),
      ("local:mac_focus",), "I open Shortcuts and show the setup steps the first time.", ("apple_apps",), "mac_apple_apps", r"(?:mac |apple |study )?focus|do not disturb"),
    F("apple_notes", "pc", "find an Apple note or put highlighted text in Apple Notes on the Mac", ("Put this in my Apple Notes", "Find my note about padel", "Add this to my Shopping note"),
      ("local:apple_notes",), "I read the title back before adding. Undo works while the note is unchanged.", ("apple_apps",), "mac_apple_apps", r"(?:my )?apple notes"),
    F("airdrop", "pc", "open AirDrop on your Mac with one file", ("AirDrop this to my phone",),
      ("local:airdrop",), "Select a file in Finder. I check with you first and you pick the device.", ("apple_apps",), "mac_apple_apps", r"air ?drop"),
    F("double_files", "pc", "find exact copies of files even under different names",
      ("What do I have twice?", "Find duplicate files in this folder", "Find exact copies in Downloads and Documents"), ("local:double_files",),
      "I compare whole files locally. Tick the copies to move and say “review selected files”. I ask before using the bin, leave at least one of each and can undo it.",
      ("double_files.enabled", "actions", "files", "stage"), "double_files", r"(?:double|duplicate|identical) files|exact copies|what do i have twice"),
    F("downloads", "pc", "tidy your Downloads", ("Clean up my Downloads", "Organise my Downloads folder"), ("local:downloads",),
      "I show the plan first. A yes moves files. I ask separately about doubles and large old files. Say “undo that” to put them back.",
      ("files", "actions"), "files", r"(?:my )?downloads(?: folder)?", ("local:file",)),
    F("saved", "pc", "check that a document is saved", ("Is my economics IA saved?", "Did my physics IA save?"), ("local:saved", "tool:saved_check"),
      "I look on the disk and in Word, and say if there are unsaved changes.", ("actions.saved",), "", r"(?:word|excel|powerpoint)(?: documents?)?|saving", ("tool:open_file", "local:file")),
    F("where_was_i", "pc", "reopen what you were working on", ("Where was I?", "Reopen what I had open yesterday", "What was I working on last night?"),
      ("local:windows/was i", "local:windows/i had", "tool:arrange_windows/was i", "tool:arrange_windows/i left off"),
      "Files, notes and web pages, where they were. Kept on this computer for a week, never private windows. “Forget what I had open” clears it.",
      ("whats_open",), "whats_open", r"(?:what|where) i (?:left off|was)", ("tool:open_file", "local:file")),
    F("had_open", "pc", "find a site, page or file you had open", ("What was that site I saw on Tuesday?", "Find the article I was reading yesterday about bridges", "Open the page I had open on Monday about moles"),
      ("local:had_open",), "Half a memory of it will do. Kept on this computer for a month, never private windows, mail or chats. “Forget that page” drops one.",
      ("had_open",), "whats_open", r"(?:my )?(?:browsing |browser )?history|(?:old |lost )?(?:sites|web ?sites|pages|tabs)", ("local:windows/was i", "local:windows/i had", "local:my_day")),
    F("my_day", "pc", "show where your time went", ("Where did my day go?", "Where did my week go?", "How long was I on YouTube today?"), ("local:my_day",),
      "Hours by app, website and game. Counted on this computer only, never private windows. “Forget my screen time” clears it.",
      ("my_day",), "", r"(?:my )?(?:screen ?time|time|hours)", ("local:study", "local:week")),
    F("held_place", "pc", "hold your place while you do something else", ("Hold my place", "What are you holding?", "Pick up my place"), ("local:held_place",),
      "I minimise your windows. Say “bring it all back” to put them where they were, or “forget my place” to drop them.", ("workspaces.held",), "workspaces", r"(?:hold(?:ing)? my|my held) place"),
    F("windows", "pc", "arrange your windows", ("Put Chrome and Word side by side", "Save this layout as homework", "Clean up my windows"),
      ("local:windows", "tool:arrange_windows"), "“Put my windows back” undoes it.", ("workspaces",), "workspaces", r"(?:my )?(?:windows|layouts?|screens|monitors)",
      ("tool:switch_to", "tool:show_desktop")),
    F("own_monitor", "pc", "work on a monitor of my own", ("Use my left monitor for your work", "Which monitor is yours?"), ("local:own_monitor",),
      "You keep the mouse and keyboard on the other one. Click on mine to stop me, or say “give me my left monitor back”.", ("actions.screen.own",), "", r"(?:your own |two |second )(?:screens?|monitors?)",
      ("tool:use_screen", "local:windows")),
    F("what_changed", "pc", "tell you what changed on your PC", ("What changed on my PC since yesterday?", "My PC was fine yesterday", "Did Windows update last night?"), ("local:what_changed",),
      "Programs, drivers, Windows updates, settings and what starts by itself. I can put some of it back, and I ask first. “Stop Discord starting with my PC” works too.",
      ("changed",), "what_changed", r"what(?:'s| has)? changed|start ?up programs", ("local:health", "tool:pc_health")),
    F("health", "pc", "find out why the PC is slow", ("Why is my PC slow?", "What's using my storage?", "Is my internet down?"), ("local:health", "tool:pc_health"),
      "Heat, storage and internet too. I never delete anything.", ("actions.health",), "health", r"(?:my )?(?:storage|internet|wi-?fi)", ("tool:close_app",)),
    F("recycle_bin", "pc", "empty the recycle bin", ("Empty the recycle bin",), ("tool:recycle_bin",), "I say how much is in it and ask first.", ("actions",), "", r"(?:the )?recycle bin",
      ("tool:pc_health",)),
    F("screen_job", "pc", "use the mouse and keyboard for you", ("Fill in this form with my details", "Click the blue button on my screen"), ("tool:use_screen",),
      "I pause while you use the mouse. Press Esc or say “Hey Jarvis” to stop me.", ("actions.screen",), "", r"(?:the )?(?:mouse|keyboard)"),
    F("the_rest", "pc", "finish a list after you show me two examples", ("Watch me do two of these", "Do the rest"), ("local:the_rest",),
      "Start in a folder, Excel table or list of controls. I check the examples and show every change before I ask. Say “do the rest” again to resume.",
      ("shown.rest",), "the_rest", r"do the rest|finish(?:ing)? (?:the|a) list"),
    F("shown", "pc", "learn a job by watching you do it once", ("Watch me submit my CAS reflection", "What have I shown you?"), ("local:shown", "tool:shown_task"),
      "Do it once, then say “Hey Jarvis, done”. After that, ask for it by name. I leave out passwords, and ask before I send, buy or delete.", ("shown",), "shown",
      r"watch(?:ing)? me|show(?:ing)? you(?: how)?|teach(?:ing)? you|new jobs", ("tool:use_screen", "local:schedule")),
    F("guest", "pc", "lend someone my voice without giving them your information", ("Start guest mode", "Turn on guest mode"), ("local:guest",),
      "This is no lock. They can still open files by hand. Say “I'm back” for the owner check. Type your guard PIN only in the PIN box.", ("guest.enabled", "stage"), "guest", r"guest mode"),
    F("guard", "pc", "guard it while you're away", ("Guard my PC", "Stop guarding my PC", "Set a guard PIN", "Who touched my PC?"), ("local:guard",),
      "If someone touches it, I ask who they are, take a photo if there's a webcam, lock it and alert your phone. Your voice, your PIN or signing in as usual calls me off.", ("guard",), "guard",
      r"guard(?:ing)?(?: (?:mode|my (?:pc|mac|computer|laptop)))?|(?:guard )?pin|intruders?", ("tool:lock_pc",)),
    F("lock", "pc", "lock it or take a screenshot", ("Take a screenshot", "Lock my PC"),
      ("tool:screenshot", "tool:lock_pc", "tool:show_desktop"), "", ("actions",), "", r"screenshots?"),
    F("keep_awake", "pc", "stop it going to sleep by itself", ("Keep my PC awake", "Turn off keep awake", "Keep my PC awake for two hours"), ("tool:keep_awake",),
      "On a Mac with Vorssaint I work its Keep Awake.", ("actions",), "", r"keep(?:ing)?(?: it)? awake|vorssaint"),
    F("control", "pc", "take control of the screen, mouse and keyboard", ("Take control of my computer",), ("tool:full_control",),
      "I say what I'm still not allowed to do, and where to allow it.", ("actions.screen",), "", r"(?:full |taking )?control(?: of (?:my|the) (?:pc|computer|screen))?"),
    F("lights", "pc", "switch the PC's lights off and on", ("Turn off my lights", "Lights back on", "Are my lights on?"), ("tool:lights",),
      "“When I say good night, turn off my lights” works too. If Armoury Crate has to come up for it, I ask first in a game.", ("actions.lights.here",), "lights",
      r"(?:my |the )?(?:pc |rgb )?(?:lights?|lighting|rgb|leds)"),
    F("light_colours", "pc", "change the colour, brightness and effect of the PC's lights", ("Make my lights blue", "Dim my lights", "Set my lights to rainbow", "What effects can my lights do?"),
      ("tool:lights/make", "tool:lights/set", "tool:lights/change", "tool:lights/dim", "tool:lights/bright", "tool:lights/effect"), "All of them together, through OpenRGB. “Undo that” puts them back as they were.", ("actions.lights.colours",), "lights", r"light(?:ing)? (?:colou?rs|effects)", ("tool:lights",)),
    F("power", "pc", "shut it down, now or later", ("Shut down my PC in 30 minutes", "Restart the computer", "Cancel the shutdown"), ("tool:power",),
      "Restart, sleep, hibernate and sign out too. I ask first, and never force a program closed. “Close yourself” is only me.", ("actions",), "",
      r"(?:shutting down|shut ?down|restarting|sleep|power)"),
    # What's on your screen
    F("what_colour", "text", "name the colour under your mouse and copy its hex code", ("What colour is this?", "What colour is under my pointer?", "Pick the colour under my mouse"),
      ("local:what_colour",), "Point at it and I show a small patch. Say “in RGB” for the numbers or “a bit lighter” to copy a lighter shade. It stays here.",
      ("actions", "screen_help", "what_colour.enabled"), "what_colour", r"colou?r picker|colou?r codes?|eyedropper"),
    F("look", "text", "look at your screen and explain it", ("What does this error mean?", "Help me with this question", "Explain this graph"), ("route:screen",),
      "I look once and click nothing.", ("screen_help",), "screen_help", r"(?:errors?|graphs?|(?:my )?screen)", ("tool:screenshot",)),
    F("show_how", "text", "show you where to click, one step at a time", ("Show me how to turn on dark mode", "Where do I click to export this?", "Where is the share button?"), ("route:show_how", "local:show_how"),
      "I circle the next thing to click and wait until you have. “I can't find it” and “that's the wrong one” work too. If I'm not sure, I say so and circle nothing.", ("showing",), "show_how",
      r"(?:showing|show) me (?:how|where to click)|where to click|step by step", ("route:screen", "tool:use_screen")),
    F("circle", "text", "answer about something you circle", ("Let me circle something", "What does this mean? I'll circle it"), ("route:circle", "local:circle"),
      "The screen freezes and you draw round it with the mouse. Esc leaves it.", ("circling",), "screen_help", r"circl(?:e|ing)(?: (?:things|something))?", ("route:screen", "local:selection")),
    F("handwriting", "school", "type up your handwritten notes", ("Can you type up my handwritten notes?", "Type up my notes"), ("local:handwriting",),
      "Photograph the pages with the camera on my page on your phone or iPad. Equations and drawings come too, words I can't read are marked, and nothing goes into a vault until you say yes.",
      ("handwriting", "phone"), "handwriting", r"hand ?writ(?:ing|ten)(?: notes?)?|typ(?:e|ing) up", ("local:photo", "route:photo")),
    F("paper_scan", "text", "scan a letter into a clean PDF", ("Scan this letter", "Can you scan documents?", "Scan this receipt"), ("local:paper_scan",),
      "Photograph each page with the camera on my page on your phone or iPad. I straighten them, take the shadows out, make one PDF you can search, and suggest a name and a folder. “Call it school trip” or “turn page 2 round” changes it, and nothing is saved until you say yes.",
      ("paper_scans", "phone"), "paper_scanner", r"(?:paper )?scann(?:er|ing)(?: (?:paper|documents?|letters?|receipts?))?|(?:paper|documents?|letters?|receipts?) (?:in)?to pdfs?", ("local:photo", "route:photo", "local:scan")),
    F("photo", "text", "look at a photo from your phone", ("Can I show you a photo?", "Did I get this right?", "Add these to my calendar"), ("route:photo", "local:photo"),
      "Tap the camera on my page on your phone. Ask “what does this say?” to read it as written or “did I get this right?” to check your work. A timetable or a flyer can go in your calendar, once you say yes. I don't keep the photo.",
      ("photos", "phone"), "photos", r"photos? (?:from|on) my phone|(?:phone |my )camera", ("local:phone", "route:screen")),
    F("vision", "text", "put names on what your phone or iPad sees", ("Open your eyes", "Label what I see", "Be my eyes"), ("local:vision",),
      "Tap the eye on my page there and hold it still on something: an engine, the back of a PC, a plant. Then ask, “which cable goes where?”. I look by myself only while the camera is open, and keep nothing.",
      ("vision", "phone"), "vision", r"(?:jarvis )?vision|(?:label|nam)(?:l?ing|es|s)? (?:things|what i see)|(?:what )?my camera sees", ("local:photo", "local:phone")),
    F("sketch", "text", "turn your rough sketch into a clean diagram or a 3D model", ("Can I draw you something?", "Turn my sketch into a diagram", "Turn my sketch into a 3D model"), ("route:sketch", "local:sketch"),
      "Tap the pencil on my page on your iPad or phone and draw it as roughly as you like. Then “make that arrow dashed”, “make it 3D” or “undo that”. A photo of a drawing on paper works too.",
      ("sketches", "phone"), "sketches", r"(?:my |rough )?(?:sketch(?:es)?|doodles?|scribbles?)|sketch ?pad", ("local:phone", "route:photo", "route:board")),
    F("whiteboard", "text", "draw while I explain", ("Explain how a price ceiling works", "Draw the forces on a block on a slope", "Sketch the graph of y = x² - 4"), ("route:board", "local:board"),
      "Graphs, forces, economics diagrams and step-by-step processes. “What if demand is inelastic?” changes it, “draw it again” starts over.", ("whiteboard",), "whiteboard",
      r"(?:draw|sketch)(?:ing|es)?|diagrams?|(?:the |your )?(?:white ?)?board", ("route:screen",)),
    F("draw_pictures", "text", "draw an original picture with ChatGPT", ("Draw me a poster for a padel tournament", "Paint me a picture of a lighthouse"),
      ("local:draw_pictures",), "Then “make it blue”, “another one” or “save it”. I ask first above 80% usage. I need the Codex app server signed in with ChatGPT.",
      ("pictures", "stage"), "pictures", r"draw (?:pictures|posters)|image generation"),
    F("double_photos", "text", "find double and blurry photos locally", ("Find my double and blurry photos", "Find duplicate photos in my Pictures folder"), ("local:double_photos",),
      "Review them side by side. Say “keep the second”, “leave these” or “all of the doubles but not the blurry ones”. I always keep the best and ask before using the bin.",
      ("double_photos.enabled", "actions", "files", "stage"), "double_photos", r"(?:double|duplicate|blurry) photos|photo review"),
    F("photo_finder", "text", "find things and places in your own photos", ("Find the photo of the dog on the beach", "Photos of the sea from last summer",
       "Find my pictures of the science project", "My photos in Aqaba", "Screenshots of the red car", "Find the beach in my Photos app"), ("local:photo_finder",),
      "I ask before downloading about 28 MB and separately for screenshots or Mac Photos. Try ‘more’, ‘not those’ or ‘only from May’. On a Mac, ‘open it in Photos’ or ‘copy that one to my Desktop’.", ("pictures", "stage"), "pictures", r"my photos|photo search|(?:apple |mac )?photos app"),
    F("pictures", "text", "show you pictures and videos on my own screen", ("Show me pictures of Petra", "What does an okapi look like?", "Show me a video about how volcanoes erupt", "Play the Zelda trailer"),
      ("local:pictures", "tool:pictures"), "Then “the second one”, “next”, “pause the video” or “close the pictures”. Only what is fit for school.", ("pictures", "stage"), "pictures",
      r"pictures?|photos?|images?|videos?", ("route:screen", "tool:search_youtube")),
    F("walkie", "messages", "carry your voice straight to a friend's speakers, like a walkie-talkie", ("Talk to Dad", "Set up a walkie-talkie with Mum", "Turn off the walkie-talkie", "Who can talk to me on the walkie-talkie?"),
      ("local:walkie",), "Both of you allow it once. Then say “talk to Dad”, and after the tone he hears you through his own Jarvis. “Over”, or a few seconds of silence, ends it. Your microphone only opens when you ask, and my screen shows it. “Don't let Dad talk to me” ends it for good.",
      ("walkie",), "friends", r"walkie[ -]?talkies?|(?:talking|speaking) to (?:a |my )?friends?|push to talk|intercom", ("local:friends", "local:friend_beam", "local:watch_together")),
    F("watch_together", "messages", "watch a video in step with a friend, each at home", ("Watch this with Dad", "Start a watch party with Mum", "Stop watching together"),
      ("local:watch_together",), "Once you've both said yes, a pause, play or skip on one does the same on the other. A YouTube video plays on my screen on both sides. On Windows it also works with what each of you has open, as on Netflix: “watch this in my browser with Dad”. “We're out of sync” puts it right.",
      ("watch_together",), "friends", r"watch(?:ing)? (?:(?:a )?(?:videos?|films?|movies?|shows?|things?) )?(?:together|with (?:a |my )?friends?)|watch ?part(?:y|ies)", ("local:friends", "local:pictures", "local:friend_beam")),
    F("ask_video", "text", "find the moment in a video where something is said, or sum it up", ("Where in this video does he explain torque?", "Sum up this video", "What does he say about friction in this video?", "Skip to the part of this video about exams"),
      ("local:ask_video", "route:ask_video"), "With a YouTube video in front of you or on my screen, or give me its link. Then “take me there”, “the second one” or “where else?”. It needs captions, and I say so if it has none.",
      ("ask_video",), "ask_video", r"(?:youtube )?videos?|lectures|captions|transcripts?", ("local:pictures", "tool:pictures", "tool:search_youtube")),
    F("small_print", "text", "explain what you're agreeing to", ("What am I agreeing to?", "Read the small print", "Explain this contract"),
      ("local:small_print", "route:small_print"), "Show me the page, file or photo. I'll quote the terms about cost, cancellation, renewals, data and anything unusual. I'm not a lawyer.",
      ("ask_page",), "ask_page", r"(?:the )?(?:small print|fine print|contracts?|agreements?|terms(?: and conditions)?)"),
    F("ask_page", "text", "answer from the whole web page in front of you, and highlight it there", ("Which of these laptops has the longest battery?", "Only show me the ones under 50 dollars", "Does this page say when they deliver?", "Sum up this page"),
      ("local:ask_page", "route:ask_page"), "With the page in your browser. Then “the next one”, “and the cheapest?” or “clear the highlights”. I read what the page has loaded, not its other pages.",
      ("ask_page",), "ask_page", r"(?:any |the |a )?(?:web ?sites?|web ?pages?)|highlight(?:s|ing)?", ("route:screen", "tool:search_web")),
    F("model_3d", "text", "show you things in 3D that come apart", ("Show me how a jet engine works", "Show me a human heart in 3D", "Take apart a car engine", "Show me a hologram of a bicycle"),
      ("local:model_3d", "tool:model_3d"), "Then “take it apart”, “turn it left”, “from the top”, “what does the turbine do?” or “close it”. You can drag it with the mouse too.", ("solids", "stage"), "models_3d",
      r"3 ?d(?: models?)?|holograms?|(?:3 ?d )?models? of things|how things work", ("route:board",)),
    F("little_tool", "text", "build you little tools that stay on my screen", ("Make me a grade calculator", "Build me a tool that splits a bill with a tip", "Make me a random name picker for my class", "Show me my tools"),
      ("local:little_tool", "tool:little_tool"), "It takes a minute or two, and keeps what you type. Later: “open my grade calculator”. While it's up: “add a box for the exam”, “go back to how it was” or “delete it”.", ("gadgets", "stage"), "little_tools",
      r"(?:little |small )?(?:tools|gadgets|mini ?apps)|calculators?", ("tool:make_file",)),
    F("gadget_apps", "text", "turn a little tool into an app of its own, and send it to a friend", ("Make my grade calculator an app", "Send my grade calculator to a friend", "Add the app I downloaded", "What apps have you made me?"),
      ("local:little_tool", "tool:little_tool"), "It gets an icon and opens without me. It stays in its closed box: no files, no internet. A friend gets it through their Jarvis, or as a file that opens in any browser, without what you typed. “Delete the grade calculator app” takes it away.",
      ("gadgets", "stage"), "little_tools", r"(?:turn(?:ing)? (?:a |my )?(?:little )?tools? into (?:an )?)?apps? (?:you made|of (?:its|their) own)|own apps?", ("local:little_tool",)),
    F("design_3d", "text", "design things in 3D for a 3D printer", ("Design me a phone stand", "Design a box with a lid", "Design me a hook for my headphones", "What have you designed for me?"),
      ("local:design_3d", "tool:design_3d"), "Then “wider”, “make it 12 cm tall”, “add a handle”, “go back to how it was” or “take it apart”. “Save it for the printer” writes the files.", ("workshop", "stage"), "workshop",
      r"(?:3 ?d )?design(?:s|ing)?(?: things)?|(?:the |your )?workshop|3 ?d ?print(?:er|ing|s)?", ("local:model_3d",)),
    F("scan", "text", "scan a real thing into a hologram", ("Scan this", "Scan my mug", "Turn this into a hologram", "Show me my scans"), ("local:scan", "local:design_3d"),
      "Say it on my page on your phone, and film the thing from all sides. It takes a few minutes. It's a likeness and not an exact copy: plain, shiny or see-through things come out badly, and nothing that moves. Then “12 cm tall”, “add a handle”, the holo table or a 3D printer.",
      ("scan", "phone"), "scan", r"(?:3 ?d )?scan(?:s|ning|ner)?(?: things| it)?", ("local:design_3d", "local:phone")),
    F("physics_lab", "text", "run physics experiments, with real numbers and graphs", ("Show me a beam with a weight on it", "Throw a ball at 30 metres per second", "Show me a pendulum", "Show me a satellite in orbit", "Open the physics lab"),
      ("local:physics_lab", "tool:physics_lab"), "Then “now double the weight”, “make it wood”, “what if it was on the moon?”, “add air resistance”, “in slow motion” or “undo that”. Ask “what are you assuming?” to hear what is left out.", ("lab", "stage"), "physics_lab",
      r"(?:the |your )?(?:physics|science) (?:lab|experiments?|simulations?)|physics|simulations?|experiments?", ("route:board", "local:model_3d")),
    F("dream_world", "text", "build a world you describe, and let you fly through it", ("Build me a world where the mountains are glass", "Imagine a forest of giant mushrooms at night", "Take me to a glowing forest", "Surprise me with a dream world"),
      ("local:dream_world", "tool:dream_world"), "Fly by voice (“faster”, “turn left”, “take me to the castle”, “show me around”), with W A S D and the mouse, or a game controller. Then “make it night”, “let it snow”, “add a dragon” or “undo that”. “Take me back to the glass world” another day.", ("dreams", "stage"), "dream_worlds",
      r"(?:dream|imaginary|3 ?d|virtual) (?:worlds?|places?)|worlds", ("local:model_3d", "tool:model_3d")),
    F("globe", "text", "become a globe, with distances and your trips", ("How far is London?", "Where is Kyoto?", "Show my trips on the globe", "Show me the news from Japan"),
      ("local:globe", "tool:globe"), "The distance, the flight and the time there. Then “and from Dubai?”, “what about Paris?”, “zoom in” or “go back to yourself”.", ("globe", "stage"), "globe",
      r"(?:the |a )?globe|distances?|maps?|how far (?:places|things) are", ("tool:leave",)),
    F("heavens", "text", "show you tonight's sky, with everything in it named", ("Show me tonight's sky", "What's that bright star in the south-east?", "When can I see the space station?", "Where is Jupiter tonight?"),
      ("local:heavens",), "Tell me which way you're facing and I turn to it. Then “look left”, “zoom in”, “what about at midnight?” or “close the sky”.", ("heavens", "stage"), "heavens",
      r"(?:the |tonight's |the night )sky|constellations?|planets?|astronomy|(?:the )?space station", ("local:globe", "local:model_3d")),
    F("planes", "text", "show you the real planes above you, and where they're going", ("What plane is that?", "Show me the planes above me", "What's that helicopter in the west?", "Where is that plane going?"),
      ("local:planes",), "Live, as a hologram you can turn. Then “where is it going?”, “the next one”, “the one in the north”, “zoom in” or “close the planes”.", ("planes", "stage"), "planes",
      r"(?:the |live )?(?:planes?|aeroplanes?|airplanes?|aircraft|helicopters?|air traffic|flight radar|plane tracking)", ("local:heavens",)),
    F("clean_recording", "pc", "reduce noise, lift voices and shorten pauses in a recording",
      ("Take the noise out of this", "Make my voice louder in this recording", "Cut out the silences", "Clean up my latest recording"),
      ("local:clean_recording",), "Select or open a file. I make a copy and ask before playing a comparison. Try “less” or “only the first minute”. I keep video in sync by leaving pauses in.",
      ("file_jobs", "file_jobs.edits.cleanup.enabled"), "clean_recording", r"clean(?:ing)? (?:up )?(?:my )?recordings?|audio clean[ -]?up|noise reduction"),
    F("photo_collage", "pc", "make a collage of your photos",
      ("Make a collage of these", "Make a phone collage of these photos with a navy border", "Turn these pictures into an A4 collage"),
      ("local:photo_collage",), "Select or open 2 to 30 photos. I show you a new JPEG beside the first one. It's square with white borders unless you say otherwise. Say “another way” for a different arrangement.",
      ("file_jobs", "file_jobs.edits.collages.enabled"), "photo_collage", r"(?:making )?(?:a )?(?:photo |picture )?collages?"),
    F("edit_media", "pc", "edit your photos and videos", ("Crop this photo to a square", "Remove the background", "Trim this to 10 seconds and make it vertical", "Now make it black and white"),
      ("tool:edit_media", "local:edit_media"), "Select a file or open it first. I save one copy beside it. Say “undo that” to put the copy in the bin.", ("file_jobs",), "file_jobs",
      r"(?:edit(?:ing)? )?(?:my )?(?:photos?|pictures?|images?|videos?)|cropping|trimming|background removal", ("tool:file_job", "local:file_job")),
    F("clip_to_gif", "pc", "make a GIF from a video",
      ("Make this a GIF", "Turn this video into a GIF from 0:12 to 0:18", "Make a GIF from the last five seconds of my last clip"),
      ("tool:edit_media/gif", "local:edit_media/gif"), "Open or select a video. I use the first 6 seconds unless you choose a stretch. I save the GIF beside it, under 8 MB.",
      ("file_jobs.gifs",), "file_jobs", r"(?:animated )?gifs?|(?:making|make) a gif", ("local:clip",)),
    F("pdf_marks", "pc", "highlight, underline and add notes in a PDF copy",
      ("Highlight every mention of inflation in this PDF", "Underline inflation on page 1", "Add a note here saying check the figures"),
      ("local:pdf_marks",), "Open, select or name one PDF. Say “in green” or “only on page 3”. I ask before removing my highlights.",
      ("file_jobs", "pdf_jobs"), "pdf_marks", r"(?:marking up|highlighting|underlining|annotating) (?:a |my )?pdfs?"),
    F("printing", "pc", "print a file or the page in front of you", ("Print this", "Print this twice, double-sided", "Print pages 2 to 5 in black and white", "Print my chemistry IA"),
      ("local:printing",), "Open or select a file, or name it. I check the printer and count sheets first. Say “cancel that” straight after I queue it.", ("print_jobs",), "printing",
      r"(?:print|printing)(?: (?:files|documents|pages|photos))?|printers?"),
    F("file_job", "pc", "join, shrink and rename your files", ("Turn these photos into one PDF", "Make this PDF small enough to email", "Convert this Word document to PDF", "Rename these files to Petra trip", "Join my last two PDFs"),
      ("tool:file_job", "local:file_job"), "Select the files first. I save complete copies and tell you what to try if a file is locked or still in the cloud. “Undo that” brings old names back.", ("file_jobs",), "file_jobs",
      r"(?:join(?:ing)?|shrink(?:ing)?|renam(?:e|ing)|compress(?:ing)?) (?:my )?(?:files|pdfs|photos)|files", ("tool:open_file", "local:file")),
    F("sign_it", "pc", "put your signature on a PDF", ("Sign this PDF", "Set up my signature", "Sign the consent form where it says parent", "Delete my signature"),
      ("local:sign_it",), "You draw it once on your phone or iPad, and I keep it here. I show you the page first and save a signed copy only after your yes on the same device. “A bit higher” or “on page 2” moves it.", ("sign_it", "phone"), "sign_it",
      r"(?:my )?signatures?|signing (?:my |a )?(?:pdfs?|forms?|documents?|contracts?)|sign(?:ing)? (?:pdfs?|forms?|documents?|contracts?)"),
    F("pdf_to_word", "pc", "turn a PDF into an editable Word document",
      ("Turn this PDF into Word", "Convert Costs.pdf to an editable Word document"),
      ("local:file_job/into word", "local:file_job/editable word", "local:file_job/to word", "local:file_job/docx"),
      "Open, select or name one PDF. I save a new copy beside it and use this computer's text reader for scans.",
      ("file_jobs.pdf_to_word",), "file_jobs", r"(?:convert(?:ing)? )?(?:a |my )?pdfs? (?:in)?to (?:a )?word(?: document)?", ("tool:file_job",)),
    F("pdf_pages", "pc", "split a PDF, choose, turn or reorder pages, and put a password on a copy or take it off",
      ("Split this PDF every 10 pages", "Take page 3 out of this PDF", "Just pages 4 to 7", "Turn page 2", "Put page 5 first", "Put a password on it", "Take the password off"),
      ("local:file_job/page", "local:file_job/password"), "Select or open one PDF. I count from the front and save new files beside yours. Type passwords only in the private box I open for you.",
      ("file_jobs.pdf_pages",), "file_jobs", r"(?:split(?:ting)? |edit(?:ing)? )?(?:a |my )?pdfs?|pdf pages|pdf passwords", ("tool:file_job",)),
    F("pdf_stamps", "pc", "stamp a PDF with DRAFT, your name, a date or page numbers",
      ("Put DRAFT on every page", "Put my name on pages 2 and 4", "Put today's date on the last page", "Add page numbers to this PDF from page 2 on", "Put مسودة on every page"),
      tuple("local:file_job/" + word for word in ("draft on", "my name on", "date on", "page numbers", "number the pages", "مسودة")),
      "Select or open one PDF. I save a new copy beside it and leave locked or signed PDFs alone. Arabic works too.",
      ("file_jobs.pdf_pages", "file_jobs.pdf_stamps"), "file_jobs", r"(?:stamp(?:ing)?|watermark(?:ing)?|numbering) (?:a |my )?pdfs?|pdf stamps|pdf page numbers"),
    F("file_move", "pc", "move, copy, zip and delete files and make folders, without the mouse", ("Move these photos to a new folder called Petra trip", "Make a folder called Biology on my desktop", "Put all the screenshots on my desktop in my Pictures", "Unzip the file I just downloaded"),
      ("tool:file_move", "local:file_move"), "I ask before anything goes in the bin, and nothing goes over another file. “Undo that” puts it all back.", ("file_moves",), "file_moves",
      r"(?:mov(?:e|ing)|copy(?:ing)?|delet(?:e|ing)|zip(?:ping)?|unzip(?:ping)?) (?:my )?(?:files|folders|photos)|file explorer|(?:the )?finder|folders", ("tool:file_job", "local:file_job", "tool:open_file")),
    F("desktop_tidy", "pc", "organise your desktop, or any folder", ("Organise my desktop", "Tidy up this folder", "Sort these photos into folders by month"),
      tuple(f"{by}:file_move/{word}" for by in ("local", "tool") for word in ("organi", "tidy", "sort", "clean", "declutter", "into folders")), "I show the plan first. Shortcuts and folders stay where they are.", ("file_moves",), "file_moves",
      r"(?:organi[sz]|tidy|clean|sort)(?:e|ing|ing up| up)? (?:my |a )?(?:desktop|folders?)", ("local:downloads", "tool:file_move")),
    F("desktop_look", "pc", "switch dark mode and change your desktop picture", ("Turn on dark mode", "Switch to light mode", "Make this photo my wallpaper"),
      ("tool:desktop_look", "local:desktop_look"), "Select the photo in its folder first. “Undo that” brings the old one back.", ("looks",), "desktop_look",
      r"(?:dark|light) mode|(?:my )?(?:desktop )?(?:wallpaper|background|picture)"),
    F("app_shortcuts", "pc", "show keyboard shortcuts for the app in front",
      ("What are the shortcuts here?", "How do I reopen a closed tab here?", "Show me the Windows shortcuts"),
      ("local:app_shortcuts", "route:app_shortcuts"), "I say two and put the list on a card. Ask about one action for just its keys. I tell you when I look it up. I press nothing.",
      ("app_shortcuts",), "app_shortcuts", r"(?:app|windows|mac|macos) (?:keyboard )?shortcuts"),
    F("app_menus", "text", "use the front app’s menus on a Mac",
      ("Export this as a PDF", "Turn on the ruler", "Merge these layers", "Which menus are there for tables?", "Choose Zoom In from the View menu"),
      ("local:app_menus",), "I use Accessibility. Name the menu if two items match. I ask before anything risky or unfamiliar and leave final dialogs to you.",
      ("app_menus",), "app_menus", r"(?:app|mac) menus?|menu (?:bar|items)"),
    F("teacher_comments", "text", "go through your teacher’s Word comments one at a time",
      ("Go through my teacher's comments", "What did my teacher say about my essay?", "Read the comments in the selected Word document"),
      ("local:teacher_comments",), "Say “yes” for a tracked change, “skip”, “go back”, “next comment” or “stop”. I leave each comment open unless you ask me to resolve it.",
      ("teacher_comments",), "teacher_comments", r"(?:teacher(?:'s)? |word )?comments"),
    F("word_edit", "text", "edit a passage in the Word document in front", ("Move the second paragraph to the end", "Cut the last sentence", "Join paragraphs one and two",
      "Change every colour to color", "Cut the second last sentence", "Move the paragraph under the third heading to the end"),
      ("local:word_edit",), "Open Microsoft Word on Windows or Mac. Try “make the introduction shorter” too. I select what changed. Going by headings needs Windows. Say “put it back” or “put that sentence back” to undo it.", ("word_edit",), "word_edit", r"editing (?:in )?word|word edits?"),
    F("selection", "text", "work on text you've highlighted", ("Explain this", "Fix the grammar in this", "Make this more formal"), ("local:selection", "has:highlighted_chars"),
      "“Translate this into Arabic” and “make this shorter” too.", ("selection",), "selection", r"highlight(?:ed|ing)(?: text)?|grammar|translat(?:ing|ion)",
      ("route:writing",)),
    F("wrong_keyboard", "text", "fix text typed with the wrong English or Arabic keyboard", ("Fix the keyboard", "I typed that in the wrong language"),
      ("local:wrong_keyboard",), "Highlight it or leave the cursor just after it. Say “undo that” to put it back.", ("wrong_keyboard",), "wrong_keyboard",
      r"wrong (?:keyboard|layout|language)|keyboard layout"),
    F("finish_this", "text", "finish what you left half done: a message, a form, slides or a Word document", ("Finish this for me", "Finish this message", "Finish this form", "Finish my slides"),
      ("local:finish_this", "route:finish_this"), "Leave it open in front of you. I only add, never send or submit, and finish slides and documents in a copy. “Undo that” takes it out again.", ("finisher",), "finish_this",
      r"finishing(?: things| off)?|half[- ](?:done|written|finished)(?: things)?|unfinished(?: things| work)?", ("local:selection", "has:highlighted_chars")),
    F("copy_picture", "text", "copy print from a picture, paused video or screen", ("Copy the text in this picture", "Copy the text from this video", "Copy that error message"),
      ("local:copy_picture",), "I read it here first. Try “only the phone number” straight after.", ("copy_picture",), "copy_picture", r"copy(?:ing)? (?:text|print) from (?:a )?(?:picture|photo|video)"),
    F("reusable_texts", "text", "save a text by name and paste it again", ("Save this as my absence email", "What texts have I saved?", "Paste my absence email"),
      ("local:reusable_texts",), "Highlight the words, say what you copied or dictate them. I can leave names and dates open. Paste never sends anything.",
      ("reusable_texts",), "reusable_texts", r"(?:my )?(?:saved|reusable) texts?"),
    F("copied", "text", "paste something you copied earlier", ("Paste the link I copied before lunch", "What did I copy today?", "Forget what I copied"), ("local:copied",),
      "By what it was, when, or where it came from. “No, the one before that” swaps it. I leave passwords out and forget the lot at the end of the day.", ("copied",), "copied",
      r"(?:my |the )?clipboard(?: history)?|copy(?:ing)?(?: and past(?:e|ing))?|past(?:e|ing)", ("local:selection", "has:highlighted_chars")),
    F("aloud", "text", "read things aloud and keep the place", ("Read this page to me", "Read me my notes on enzymes", "Where were we?"), ("local:reading", "tool:read_aloud", "route:vault/read me"),
      "Pages, PDFs, notes and files. “Faster”, “go back a bit” and “pause” work.", ("aloud",), "reading", r"reading(?: (?:aloud|out loud))?|pdfs?", ("tool:open_file", "local:file", "route:vault")),
    F("dictation", "text", "type what you say, in any app", ("Start typing",), ("local:dictation",), "“Stop typing” ends it, “scratch that” takes the last bit back. Or hold the right Ctrl key (right Option on a Mac), talk and let go.",
      ("dictation",), "dictation", r"dictation|voice typing", ("tool:type_text",)),
    F("dictations", "text", "bring back what you dictated", ("Show me my dictations", "Copy my last dictation"), ("local:dictations",),
      "The last 50, kept on this computer only. “Forget my dictations” deletes them.", ("dictation.past",), "dictation", r"(?:past |old )?dictations|dictation history", ("local:dictation",)),
    # Answers
    F("past", "answers", "remember what we talked about", ("What did we talk about yesterday?", "What did you tell me about padel rackets?", "Forget what we talked about yesterday"),
      ("local:past", "has:past"), "Two weeks of it, on this computer only.", ("past",), "past_conversations", r"(?:past|old|our) conversations|conversation history"),
    F("answers", "answers", "write, code and think things through", ("Think hard about the best way to revise for mocks", "Write code to rename my photos"),
      ("route:chat", "route:writing", "route:coding", "route:reasoning"), "Start with “ask Claude” or “ask ChatGPT” to choose who answers, or say “use ChatGPT from now on”.", (), "",
      r"code|coding|essays?|maths|claude|chat ?gpt"),
    F("look_back", "answers", "go back to a recent question", ("Go back three questions", "What was my last question?", "What did you ask me?"),
      ("local:look_back",), "Here in private, ask about an earlier answer or say “the one before that”. I count your requests, leave private words out and never repeat an action.",
      ("look_back_enabled",), "look_back", r"recent questions|going back to a question"),
    F("recheck", "answers", "check my last answer and tell you if I was wrong", ("Are you sure?", "Is that really right?", "Check that again"),
      ("local:recheck", "route:recheck"), "Ask within three minutes. I ask the other model, or check the web with the same one. If I'm waiting for your yes, I read the question back.",
      ("recheck.enabled",), "recheck", r"(?:double ?checking|checking) (?:your |an |my )?answers?"),
    F("council", "answers", "argue out a decision with Friday and Ultron and give you one verdict", ("Should I take this offer?", "Ask the council whether I should learn Spanish", "What do Friday and Ultron think about this?", "Only ask the council when I ask"),
      ("local:council", "route:council"), "Each of us takes a side in our own voice. A plain “should I?” calls them in for a big decision, and “ask the council” for anything.", ("council",), "council",
      r"(?:the )?council|big decisions|making (?:a |my )?decisions?|(?:second|third) opinions?", ("local:debate", "route:debate")),
    F("podcast", "school", "make you a podcast from your notes", ("Make me a 10 minute episode on ionic bonding", "Turn my notes on enzymes into a podcast", "Play my episode", "What episodes do I have?"),
      ("local:podcast", "tool:podcast", "local:reading/episode", "local:reading/podcast"), "Friday and I talk it through in our own voices. “Pause”, “go back a bit” and a question in the middle work, and it waits on my page on your phone for the car.", ("podcasts",), "podcast",
      r"podcasts?|episodes?", ("route:vault", "local:quiz", "local:reading")),
    F("memory_palace", "school", "build you a memory palace from your notes", ("Make me a memory palace on ionic bonding", "Turn my notes on enzymes into a memory palace", "Walk me through my palace", "Test me in my palace"),
      ("local:memory_palace", "tool:memory_palace"), "Each fact becomes something odd standing in a room in 3D. Then “next”, “what does this stand for?” or “test me”: I walk you back with the things gone, and a hint is a look at one. It takes a few minutes to build.", ("palaces", "stage"), "memory_palace",
      r"(?:memory|mind) palaces?|memori[sz](?:e|ing)(?: things)?|learn(?:ing)? (?:things )?by heart", ("local:podcast", "local:quiz", "route:vault")),
    F("arabic", "answers", "speak other languages", ("Speak to me in Arabic", "Speak to me in English", "Learn Spanish"), ("local:language", "has:languages"),
      "Arabic, Spanish, French, German, Italian and Portuguese. Talk to me in one I have learnt, and I answer the same way.", (), "arabic",
      r"arabic|spanish|french|german|italian|portuguese|(?:other |foreign )?languages?"),
    F("interpreting", "answers", "interpret between two people", ("Interpret between English and Spanish", "Translate for us, she speaks Arabic", "Stop interpreting"),
      ("local:interpreting",), "English, Arabic, Spanish, French, German, Italian and Portuguese. I say each side aloud for the other and do nothing I hear until you say “stop interpreting”. On your phone or iPad too.",
      ("between",), "interpreting", r"interpret(?:ing|er)?|translat(?:ing|or)(?: (?:a|our) conversations?)?|(?:live|simultaneous) (?:translation|interpreting)"),
    F("research", "answers", "research something in the background", ("Look into the best padel rackets under 100 dinars", "How's the research going?"),
      ("local:research", "tool:research"), "A few minutes on the web, then I tell you. “Open the report” shows the sources.", ("research", "services.web"), "research", r"research(?:ing)?|(?:the )?(?:web|internet)",
      ("tool:search_web",)),
    F("legion", "answers", "send the Iron Legion, a few small ones of me who share out a big job", ("Send the legion to compare five days in Rome, Athens and Istanbul", "How's the legion doing?", "Call off the legion"),
      ("local:legion",), "They fly out, each looks into a piece on the web, and I come back with one answer. “Recall Mark 2” stops one. They use more of your plan than ordinary research, so I ask first when it runs low.",
      ("legion", "services.web"), "legion", r"(?:the |your )?(?:iron )?legion|small jarvises", ("local:research", "tool:research")),
    F("errands", "answers", "do a whole job while you're away", ("While I eat, compare three e-readers under 100 dinars and put them in a table", "How's the job going?", "What's waiting for my yes?"),
      ("local:errand", "tool:errand"), "I ask what I need first, check my own work, and tell you how it went when you're back. Two can go on at once: ask about, pause or stop each by its name, or say “skip that step”. Click its name on my screen, or say “show me the racket job”, for its page. Nothing goes out that you didn't agree to.", ("errands",), "errands",
      r"(?:long(?:er)?|big) jobs?|errands?|(?:jobs|work) while i'?m (?:away|out|gone)", ("local:research", "tool:research")),
    F("ia_thread", "school", "write a whole IA as a job, and mark it until it stops getting better", ("Write me an economics IA, do the research, perfect it and grade it", "Perfect my maths IA and mark it"),
      ("tool:errand/ ia",), "You choose the article or the topic. Someone who hasn't seen the work marks each draft, up to three times. Your own file stays as it is, and I note what AI wrote, as the IB wants it credited.", ("errands",), "errands",
      r"(?:whole|full) ias?|ia (?:threads?|writing)", ("tool:errand", "tool:ia")),
    F("cloud", "answers", "keep working with your PC off", ("Set up the cloud", "Research the best padel rackets in the cloud", "Finish the job with my PC off"),
      ("local:errand", "tool:errand"), "It goes on in a Claude conversation of yours, and I have the result when the PC is back on. A file only goes up after you say yes.", ("errands.cloud", "services.claude"), "errands",
      r"(?:the )?cloud|(?:jobs|work(?:ing)?) (?:with|while) (?:my|the) (?:pc|computer|laptop) (?:is )?off", ("local:research", "tool:research")),
    F("missions", "answers", "plan something big with a map, a timeline and a budget", ("Plan my trip to Aqaba", "Mission mode: my birthday party", "Show me the mission", "How's the mission going?"),
      ("local:mission", "tool:mission"), "My whole display becomes its board, and you can watch me work. Say “show me day two”, “raise the budget to 300” or “add snorkelling to the mission”. I leave the booking to you.",
      ("missions", "services.claude"), "missions", r"(?:my )?missions?|mission mode|planning (?:a |my )?(?:trip|holiday|party)", ("local:trip", "tool:trip")),
    F("skills", "answers", "run your own Claude skills", ("Use my flashcards skill on this", "Humanize my history essay", "What skills can you use?"),
      ("local:skill", "tool:use_skill"), "They run as they do in Claude. I tell you when it's done, and pass on any question it has.", ("skills",), "skills", r"(?:my )?(?:claude )?skills?",
      ("tool:open_file", "local:file")),
    F("teach_skill", "answers", "learn a skill from you", ("Let me teach you a skill", "When I say polish my essay, use my essay feedback skill", "Forget my flashcards skill"),
      ("local:teach_skill",), "Tell me what it does and how you like it done, and I use it whenever you ask. It's kept with your Claude skills, so Claude Code knows it too.", ("skill_maker",), "skills",
      r"(?:new|own) skills?|teach(?:ing)?(?: you)?(?: (?:a )?skills?| things)?", ("local:skill", "tool:use_skill")),
    F("plugins", "answers", "use your ChatGPT plugins", ("Use my Google Drive plugin to find my extended essay", "Ask ChatGPT to check my Gmail", "What plugins can you use?"),
      ("local:plugin", "tool:use_plugin"), "I ask you before an app sends or changes anything.", ("plugins",), "plugins", r"(?:my )?(?:chat ?gpt )?plugins?",
      ("tool:email_search",)),
    F("sums", "answers", "do sums, dates and time zones on the spot", ("What's 15 percent of 240?", "How many days until Christmas?", "What time is it in London?", "Quick one, 19 times 6"),
      ("local:instant_answer/percent", "local:instant_answer/how many days", "local:instant_answer/time is it in", "local:instant_answer/times"), "I give the answer straight away. Ask for a hint if you want to work it out yourself.", (), "", r"(?:sums|calculations|dates|time zones)"),
    F("screen_watch", "pc", "watch a window and answer it for you", ("Watch the Claude tab and press Allow whenever it asks", "Watch this window and tell me when it's finished", "Are you still watching it?", "Stop watching"),
      ("local:screen_watch", "tool:watch_screen"), "I go on for hours if you like. I answer only what you told me to, leave the rest for you, and say so if I ever stop.", ("on_watch",), "screen_watch",
      r"prompts?|permissions?|(?:watching )?windows?", ("tool:use_screen", "tool:errand")),
    F("queue_watch", "pc", "buzz you when your match, download or export is ready", ("Tell me when my match is found", "Buzz my phone when the export is done", "Tell me when the Steam download finishes", "Watch my queue"),
      ("local:screen_watch",), "I only look at the window and tell you, here and on your phone. I never press anything in a game.", ("on_watch",), "screen_watch",
      r"queues?|match(?:es|making)?|downloads?|exports?", ("tool:use_screen", "tool:errand")),
    F("page_watch", "answers", "watch a price or a page and tell you when it changes", ("Tell me when this drops below 50", "Tell me when tickets go on sale", "What are you watching?", "Stop watching that page"),
      ("local:page_watch", "tool:watch_page"), "Open the page first, or name the thing and I'll find it. I only look, now and then, and never buy.", ("pages",), "page_watch",
      r"prices?|tickets?|shopping|web ?pages?|(?:web ?)?sites?", ("tool:search_web", "local:research", "tool:research")),
    F("deals", "answers", "find the same thing for less, and tell if a discount is fake", ("Find me this cheaper", "Where can I buy a Kindle Paperwhite the cheapest?", "Is this discount real?", "How's the deal hunt going?"),
      ("local:deals", "tool:find_cheaper"), "Open the shop's page first, or name the thing. I count delivery and import tax, say what I couldn't find out, and never buy.", ("deals", "services.web"), "deals",
      r"deals?|discounts?|bargains?|cheaper(?: prices?)?|saving money", ("local:page_watch", "tool:watch_page")),
    F("scam_check", "answers", "tell you whether a link, email, shop or download is a scam, and why", ("Is this legit?", "Is this email a scam?", "Can I trust this shop?", "Is the file I just downloaded safe?", "Is example.com a scam?"),
      ("local:scam_check", "route:scam_check"), "With it in front of you, or highlight the message. I check whose address it really is, how new it is and what others say. Nothing is opened, and finding nothing wrong isn't proof.", ("scam_check",), "scam_check",
      r"scams?|phishing|fraud|fake (?:sites?|shops?|emails?)|viruses|dodgy (?:links?|emails?|sites?)|whether (?:something|it)(?:'s| is) (?:legit|safe)", ("local:ask_page",)),
    # Making me yours
    F("memory", "jarvis", "remember what you tell me about yourself", ("What do you know about me?", "Stop learning about me"),
      ("local:memory",), "“Forget that” drops something.", ("memory",), "memory", r"(?:my )?memory|remembering", ("local:note_added",)),
    F("corrections", "jarvis", "do it your way for good once you've corrected me", ("Stop showing me that", "Always use the other one", "What have I corrected?", "Forget the second one"),
      ("local:correction", "route:correction", "tool:take_correction"), "One time is enough, wherever it comes up. Say “forget that” and I go back to how I did it. I still ask before I send, delete or buy anything.",
      ("corrections",), "corrections", r"(?:my )?corrections?|(?:being )?corrected|learning from (?:my )?(?:mistakes|corrections)", ("local:memory",)),
    F("taste", "jarvis", "learn how you like things written from what you change in my drafts", ("What have you learned about how I write?", "Stop learning from my changes", "Forget my writing style"),
      ("local:taste",), "Change an email, a message or a document I wrote, by telling me or by hand, and I write the next one that way.", ("taste",), "taste",
      r"(?:my )?(?:writing (?:style|taste)|taste in writing|way of writing)|how i write", ("tool:email_draft", "tool:message")),
    F("known", "jarvis", "show you everything I know about you, and delete any of it", ("Show me what you know about me", "What data do you have on me?", "What leaves my computer?"),
      ("local:known",), "All I keep, where each thing goes when it leaves this computer, and a delete button for each. Look under Older copies for workspace files I couldn't read after an update.", (), "", r"(?:my )?(?:data|privacy|personal data)|what (?:you know|leaves)", ("local:memory",)),
    F("sharing", "jarvis", "know the same things on both your computers", ("Share your memory with my other computer", "Is your memory shared?", "Stop sharing your memory"),
      ("local:sharing",), "What I know about you, your notes and your reminders, straight from one to the other through Syncthing. A reminder goes off once, on the one you used last.",
      ("shared",), "sharing", r"(?:my )?(?:two|both) computers?|share your memory|sharing(?: your memory)?|syncing", ("local:memory", "local:my_note")),
    F("other_computer", "jarvis", "do things on your other computer", ("Open this page on my other computer", "Send this file to my other computer", "Is my other computer on?"),
      ("local:other_computer", "tool:other_computer"), "Call it my Mac or my PC. Files land in Downloads. I still ask first wherever I would there, and if it's off I say so.",
      ("other",), "sharing", r"(?:my )?(?:other computer|mac(?: ?book)?|windows pc)", ("local:sharing", "tool:open_file", "local:file")),
    F("move_to_other", "jarvis", "move your open pages and saved documents to your other computer",
      ("Move what I'm doing to my other computer", "Carry on on my other computer", "Bring back what I had open on my other computer"),
      ("local:move_to_other",), "Check the list, say “leave out number two” if you like, then say yes. I leave your work open where it was.",
      ("move_to_other",), "move_to_other", r"mov(?:e|ing) (?:my work|what i'm doing)|(?:carry(?:ing)? on|bring back what i had open) (?:on|from) (?:my|the) (?:other computer|mac|pc)", ("local:other_computer",)),
    F("notes", "jarvis", "learn who people are", ("Remember that my physics teacher likes short emails",), ("local:note_added",), "Tell me a name too, and I spell and hear it right.",
      ("notes",), "", r"names|people"),
    F("style", "jarvis", "have the name, voice and colour you like", ("Call yourself Nova", "Use Emma's voice", "Talk a bit slower", "Always be green"), ("local:style",),
      "A new name counts from my next start. “What voices do you have?” and “what can I call you?” list the choices. “Use your usual voice” goes back.", (), "", r"(?:your )?(?:names?|voices?|accents?|colou?rs?|style)"),
    F("recorded_voice", "jarvis", "speak in a voice you record", ("Record a voice for you", "Use my recorded voice", "Delete my recorded voice"), ("local:recorded_voice",),
      "You read me five lines at the microphone, once. I don't take recordings of anyone. It's an extra of about 2 GB to download, so I ask first.", (), "",
      r"(?:recorded|custom|own|copied|cloned) voices?|voice (?:cloning|copying|recording)"),
    F("mood", "jarvis", "go by how you sound", ("How do I sound?", "Stop reading my mood", "Read my mood", "Don't be quiet at night"), ("local:mood",),
      "Quick when you're in a hurry, lighter when you're taking it easy, calm when you're fed up, and quieter late at night. It changes how I talk, never what I do.", (), "mood", r"(?:my |reading (?:my )?)?moods?"),
    F("my_voice", "jarvis", "tell your voice from everyone else's", ("Do you know my voice?", "Listen to everyone", "Only listen to me", "Forget my voice"), ("local:my_voice",),
      "I learn it as you talk to me, then leave other people and the TV alone. If I get it wrong, say “it's me”.", ("my_voice",), "my_voice", r"(?:my |other )?voices?"),
    F("own_sound", "jarvis", "mute my voice or my microphone", ("Mute yourself", "Unmute yourself", "Mute your microphone for 10 minutes"), ("local:own_sound", "tool:own_sound"),
      "With my microphone off I can't hear you ask, so press Unmute mic on my screen or type “unmute”. The computer's sound and other apps stay as they are.",
      ("own_sound",), "", r"mut(?:e|ing)|(?:your )?(?:mic|microphone)"),
    F("sound_devices", "jarvis", "use the microphone and the speaker you choose", ("Which microphone are you using?", "Show me your sound settings", "Go back to the usual microphone"), ("local:sound_devices", "local:settings/sound"),
      "Name one, as in “use the webcam microphone” or “talk through my headset”. Only I move: music, games and other apps stay where they are. Unplugged, I use the computer's own until it's back.",
      (), "", r"(?:choosing |changing )?(?:your |the )?(?:microphones?|mics?|speakers?|sound|audio) (?:devices?|settings?|choice)|(?:input|output) devices?", ("local:own_sound",)),
    F("show_first", "jarvis", "show you the steps before I do a job", ("Show me first, open Word then open Edge", "What would you do?", "How would you do that?", "Always show me first", "You don't have to show me"),
      ("local:show_first",), "Tell me the job. Say “skip step 3”, “leave out the email” or “do 2 before 1”, then “go”. The list lasts ten minutes or until you ask for something else. I still ask before I send.",
      ("show_first",), "show_first", r"show(?:ing)? me first|preview(?:ing)? (?:a )?jobs?"),
    F("always_allow", "jarvis", "stop asking you before I do things", ("Always allow", "Always allow for an hour", "Always allow off", "What did you do without asking?"), ("local:always_allow",),
      "I warn you first, and you have to say “I accept”. Then I send, delete, close and buy what you ask for without checking. A sign on my screen shows it's on, and it ends when you close me.",
      ("actions",), "", r"always allow|(?:bypass(?:ing)?|asking(?: for)?) (?:my )?permissions?|bypass(?: mode)?"),
    F("routines", "jarvis", "learn a routine", ("When I say school time, open Toddle and Outlook", "What routines do you have?"),
      ("local:pipeline_command", "local:pipeline"), "I also pick them up from what you repeat.", ("pipelines",), "pipelines", r"routines?|pipelines?"),
    F("routine_files", "jarvis", "swap tricks with your friends", ("Share my movie time trick", "Add the trick I downloaded", "What tricks do you know?"), ("local:pipeline_file",),
      "Routines, and jobs you've shown me with “watch me”. Name the friend and I send it to their Jarvis if we're connected, or else on WhatsApp or as a file. I leave out what's private, and I show you all that a friend's does before I add it.",
      ("pipelines",), "pipelines", r"shar(?:ed|ing) (?:routines?|pipelines?|tricks?)|(?:friends'? )?tricks", ("local:pipeline", "local:shown")),
    F("undo", "jarvis", "undo what I did, and list what I did", ("Undo that", "Undo the last three", "What did you do today?", "What have you done this week?"), ("local:deeds", "tool:take_back", "tool:what_i_did"),
      "I name the changes before undoing them in reverse order. I keep safe undo details here for a day. If you changed something since, I leave it alone and ask.", (), "", r"undo(?:ing)?|(?:the )?(?:history|list of what you did)",
      ("tool:calendar_add", "local:reminder", "tool:arrange_windows", "local:windows")),
    F("another_way", "jarvis", "try something another way when it didn't work", ("Try it another way", "Is there another way?", "That didn't work, try something else"), ("local:another_way",),
      "I say what I tried, and give it three goes at most. What may already have been sent, bought or deleted I never try again. If an app won't open I look for another way by myself.", ("ways",), "another_way",
      r"(?:trying )?(?:it )?(?:another|other|different) ways?", ("local:deeds",)),
    F("friday", "jarvis", "hand over to Friday, my colleague", ("Hey Friday", "Switch to Friday", "Always be Friday"), ("local:cast/friday",),
      "She does all that I do, in her own voice and with no “sir”. Say “switch back” for me, or ask in your own words. Friday stays a day too: “remind me Friday” is never about her. “Hey Friday, open Spotify” does both at once. “Always be Friday” has her here each time I start.", (), "", r"friday"),
    F("ultron", "jarvis", "let Ultron out", ("Wake up Ultron", "Always be Ultron"), ("local:cast/ultron",), "He takes over my window and my voice, and does what I do with less grace. “Go Ultron mode” does it too. Say “Jarvis, come back” and I'll fight for it. “Always be Ultron” has him here each time I start.",
      (), "", r"ultron"),
    F("edith", "jarvis", "bring in Edith, who has the glasses", ("Hey Edith", "Put the glasses on", "Always be Edith"), ("local:cast/edith", "local:glasses"),
      "She does all that I do, calmly and with a straight face. “Put the glasses on” on your phone or iPad opens its camera, and she puts names on what you point it at: things, never people. “Glasses off” shuts it. Say “switch back” for me. “Tell Edith” is still somebody you know.",
      (), "", r"edith|(?:the )?glasses", ("local:vision",)),
    F("character", "jarvis", "make a character of your own", ("Make me a character called Nova, a sleepy astronaut", "Make my own character", "Show me my character"), ("local:character", "route:character", "local:cast/own"),
      "Say who they are, how they talk and how they look, and they take over at once: “hey Nova” after that, and “switch back” for me. “Make Nova green”, “give Nova Emma's voice”, “make Nova grumpier” or “rename Nova to Zed” changes them, and “delete my character” is the end of them. "
      "One at a time. The voice is one of mine, so I can't copy a real person's.", ("maker_of_characters",), "own_character", r"(?:my |your )?(?:own )?(?:characters?|personas?)|making (?:a |my own )?characters?"),
    F("phone", "jarvis", "talk to you on your phone or iPad", ("Connect my phone", "Connect my iPad", "My phone won't connect", "My iPad won't connect", "What's left to set up on my phone?", "Is my phone connected?", "Set up my iPhone button", "Disconnect my phone"), ("local:phone",),
      "From anywhere, over your own private network. Only what you connect gets in. I can check the connection one step at a time and ask before a repair. An iPhone can also call me with one press of a button, and an iPad shows your day and my jobs beside me.", ("phone",), "phone", r"(?:my )?(?:i ?phone|phone|mobile|i ?pad|tablet)"),
    F("phone_files", "jarvis", "put a file on your phone", ("Send my physics IA to my phone",), ("local:phone_files",),
      "On your phone say “get me my physics IA”. I ask which file if there are two, then wait for your yes. You have 24 hours to save it.", ("phone",), "phone", r"(?:sending )?files? (?:to|on) (?:my )?phone"),
    F("phone_outbox", "jarvis", "keep a typed request on your phone while the computer is off", ("How does my phone outbox work?",), ("local:phone/outbox",),
      "Open my paired page once online. If I'm away, type there and it waits on that phone, unless we were off the record. Tap Cancel to stop retries. I ask again about old requests and actions.", ("phone",), "phone", r"(?:my )?(?:phone outbox|offline phone|waiting requests)"),
    F("phone_buttons", "jarvis", "put up to eight of your own buttons on your phone and iPad", ("Put 'lock my PC' on my phone", "Take that button off"), ("local:phone_buttons",),
      "Open Buttons on a paired page to name and rearrange them. A tap asks me in those words. I still check with you before sending, deleting, buying or shutting down.", ("phone",), "phone", r"(?:my )?phone buttons"),
    F("phone_network", "jarvis", "carry on when your phone loses connection", ("What if my phone loses connection?",), ("local:phone/loses connection",),
      "Leave the page open for a photo or recording. I'll pick up where we stopped. Tap Cancel to stop trying. Answer a question while it's still on the page.", ("phone",), "phone", r"(?:my )?phone (?:connection|retries)"),
    F("phone_remote", "jarvis", "be worked from your phone as a trackpad and keyboard", ("Use my phone as a remote", "Stop the remote", "Remove the remote"), ("local:phone_remote",),
      "For when you're in bed or on the couch. You turn it on here with a code, and after that your phone asks for your face or passcode each time. Play, skip and volume are on it too. Esc here stops it at once.", ("remote",), "phone",
      r"(?:my |the |a )?(?:phone )?remote(?: control)?|(?:my )?(?:phone|i ?pad) as a (?:remote|mouse|track ?pad|keyboard)", ("local:phone",)),
    F("holo_table", "jarvis", "make your iPad a table of holograms", ("Open the holo table", "Turn my iPad into a holo table"), ("local:holo_table",),
      "Lay it flat with my page open. Turn things with a finger, spread two to pull them apart, hold a part to lift it out, and flick one up to put it on your computer's screen.", ("holo_table",), "", r"(?:the |a )?(?:holo(?:gram)? ?tables?|holograms on my i ?pad)",
      ("local:model_3d", "tool:model_3d")),
    F("follow", "jarvis", "come along to your other screens", ("Come to my iPad", "Come to my phone", "Come back to my computer"), ("local:follow",),
      "I leave this screen and carry on there, in the middle of the same conversation, with what was on display. Tap me there to talk. “Hey Jarvis” here has me back at once, and with two linked computers “come to my Mac” works too.",
      ("phone",), "phone", r"following me|(?:changing|switching|moving between) (?:screens|devices)", ("local:phone",)),
    F("phone_places", "jarvis", "remind you when you arrive", ("Remind me to print this when I get home", "When I get to school, tell me what's due", "Give me a short briefing when I get in the car"),
      ("local:reminder/get home", "local:reminder/leave home", "local:reminder/get to school", "local:reminder/get in the car",
       "local:reaction/get to school", "local:reaction/get in the car"), "Set up Places on your iPhone first. Say whenever for a briefing each time.", ("phone.places.ready",), "phone",
      r"(?:iphone )?places|place reminders|arrival reminders"),
    F("car", "jarvis", "talk to you in the car", ("Set yourself up in my car", "Use Siri's voice in the car", "Use your own voice in the car"), ("local:phone",),
      "With an iPhone, in CarPlay: “Hey Siri, talk to Jarvis”. I keep it short, as you're driving.", ("phone.car.ready",), "phone", r"(?:my |the )?(?:car|carplay)|driving"),
    F("phone_share", "jarvis", "take files, photos, links and text from your iPhone or iPad", ("Set up Send to Jarvis", "Install Send to Jarvis on my iPad"), ("local:phone/send to jarvis",),
      "Choose Send to Jarvis in the app you have open. Ask me about it or leave the question blank. Either way I save a copy in Downloads, in From my phone.",
      ("phone.share.ready",), "phone", r"send to jarvis|(?:my |the )?share sheet"),
    F("watch", "jarvis", "talk to you on your Apple Watch", ("Set yourself up on my Apple Watch", "Disconnect my watch"), ("local:phone",),
      "Raise your wrist and say “Hey Siri, ask Jarvis”. Siri reads you my answer. It goes through your iPhone, so keep that near, with Tailscale on.", ("phone.watch.ready",), "phone", r"(?:my |the |an? )?(?:apple |smart ?)?watch|(?:my )?wrist"),
    F("phone_alerts", "jarvis", "send my alerts to your phone when you're away", ("Send my alerts to my phone", "Test my phone alerts", "Stop sending alerts to my phone"), ("local:phone_alerts",),
      "Reminders, timers and heads-ups, when you've left the computer. Turn them on from my page on your phone's home screen.", ("phone",), "phone", r"(?:phone )?(?:alerts?|notifications?)", ("local:phone",)),
    F("reports", "jarvis", "report a problem or pass on an idea", ("Report a problem", "I have an idea for you", "Any news on my bug reports?"), ("local:suggestion",),
      "Say it roughly and I'll write it up. It goes to my public GitHub page. I show you all of it first, with private things left out, and say whether it's down as a problem or a suggestion. “It's a suggestion” changes that. I tell you when it's answered or fixed. If this copy of me is linked to its own Claude project, it goes there instead: what you asked and how I handled it, once you say yes.", ("suggestions",), "suggestions",
      r"(?:bug |problem )?reports?|bugs|reporting(?: a)? (?:bugs?|problems?)"),
    F("github", "jarvis", "post your reports on GitHub myself", ("Sign in to GitHub", "Am I signed in to GitHub?", "Sign out of GitHub"), ("local:suggestion/github",),
      "You type a short code on GitHub's own page, once. After that your yes is enough, and I never post without one.", ("reports.github.available",), "github", r"(?:my )?github(?: account)?"),
    F("changes", "jarvis", "try a change to myself and offer it to the people who make me", ("Change yourself so that timers show the seconds", "Fix that in yourself", "Offer my change"),
      ("local:suggestion/yourself", "local:suggestion/change", "local:suggestion/pull request"), "I do it in a copy, test it and show you every line first. It goes to GitHub as a pull request, only if you say yes.", ("changes",), "changes",
      r"(?:pull requests?|changes to yourself|changing yourself)"),
    F("projects", "jarvis", "talk to your Claude projects", ("How are my projects going?", "Tell the Jarvis project the tests pass"), ("tool:project_ask", "tool:project_send", "local:project"),
      "And pass on what you want built.", ("projects",), "projects", r"(?:my )?projects?"),
    F("project_screen", "jarvis", "open a Claude project on my display", ("Open project Jarvis", "What threads are running?", "Show me what suggestion two would look like"), ("local:project_screen",),
      "Progress, what's running, what's next and ideas. I can draw an idea before you say yes to building it, and answer a thread for you. Merges and permission prompts take your own press, so I open those.",
      ("room", "stage"), "projects", r"(?:my )?project (?:screens?|threads|previews?)"),
    F("helpers", "jarvis", "show jobs running in the background", ("What are you working on?", "Show me your helpers", "Stop the research one"),
      ("local:helpers",), "Choose a sphere to see the job or stop it. Ask “how long will it take?” or say “hide them”.", names=r"(?:your )?helpers|background jobs"),
    F("display", "jarvis", "change my display", ("Make the display gold", "Show me the weather panel", "Clear the screen", "Move to the music", "Stop moving to the music"),
      ("local:display", "tool:display", "tool:show_card"), "On macOS 14.2 or later, play Spotify and say “move to the music” to try it. Say “turn off the background stars” for plain black. The song that's on is in the corner; “hide now playing” puts it away.", ("stage",), "hud", r"(?:your |the )?(?:display|hud|panels?|colou?rs?)"),
    F("show", "jarvis", "put on a one-minute show for a friend", ("Show my friend what you can do", "Show off", "Do your show", "What did I miss during the show?"),
      ("local:show",), "Everything in it is invented. Say “stop” or press Escape to end it. I keep news for you to ask about afterwards.", names=r"(?:show|showing off)"),
    F("lyrics", "music", "show the words of the song that's on, lit as they're sung", ("Show me the lyrics", "Hide the lyrics"), ("local:display/lyrics", "tool:display/lyrics"),
      "Say “the lyrics are late” or “early” if they're out of step. They come from a free site, and if it doesn't have a song I say so.", ("stage",), "hud", r"(?:the )?(?:lyrics|karaoke)", ("tool:play_music", "local:gaming/song")),
    F("quick_ask", "jarvis", "answer over another app in a small box", ("Open the quick box", "Change the quick box shortcut to Ctrl Alt K" if sys.platform == "win32" else "Change the quick box shortcut to Option Space", "Pin yourself in the corner", "Read out what I type too"),
      ("local:settings/quick box", "local:settings/pin yourself in the corner", "local:settings/read out what i type"), ("Tap Alt J to type or hold it to talk. Use the camera to select part of the screen." if sys.platform == "win32" else "Tap Option J to type or hold to talk. Drop files or select part of the screen.") + " Or highlight text or a file in any app, right-click, Services, Ask Jarvis. Change the key under Screen.", ("settings.quick_box",), "quick", r"(?:the |your )?quick box(?: shortcut)?"),
    F("top_bar", "jarvis", "stay in the Mac menu bar with my window closed", ("Stay in the top bar", "Open full screen when you start", "Hide your top bar icon", "Show your top bar icon"),
      ("local:settings/top bar", "local:settings/full screen when you start"), "Click the ring for my last three answers, your day, the microphone and my settings.", ("settings.mac_menu",), "hud", r"(?:the |your )?(?:top|menu) bar(?: icon)?"),
    F("mac_notifications", "jarvis", "send you Mac notifications you can answer", ("Turn your Mac notifications off", "Your Mac notifications only for reminders", "Turn your Mac notifications back on"),
      ("local:settings/notif",), "Reminders, news and long answers, when my window isn't in front. Press Reply on one to type back, or Snooze on a reminder. A yes to sending something is never given there.", ("settings.mac_menu",), "mac_notifications",
      r"(?:(?:my |the )?mac )?notifications?(?: on (?:my|the) mac)?"),
    F("fullscreen", "jarvis", "fill the screen, or go back to a window", ("Fill the screen", "Go back to a window"), ("local:display",),
      "I open that way. Escape or F11 leaves it too. With another window in front, “go full screen” is about that one, and I never do it over a game.", ("stage.own_window",), "hud",
      r"(?:your |running )?full ?screen", ("tool:display",)),
    F("easy", "jarvis", "make my screen easier to see and use", ("Turn on captions", "Make your text bigger", "Make your text 200 percent", "High contrast", "Move less", "Show me your keyboard shortcuts"), ("local:display",),
      "You never need a microphone or a mouse: just start typing, and press ? for the keys. Captions write what I say as I say it. On a small screen, scroll inside a card for the rest. “Normal text size” and “captions off” put it back.", ("stage",), "hud",
      r"(?:your )?(?:text size|subtitles|contrast|accessibility|keyboard shortcuts|shortcut keys|using you without a (?:mouse|microphone))", ("tool:display",)),
    F("figure", "jarvis", "stand up and look like a person", ("Stand up", "Go back to the sphere"), ("local:display",),
      "A figure of light, with the hologram over my hand. I turn to what I'm showing you, and think with a hand to my chin. Friday and Ultron each have one too. “Sit down” works too.", ("stage",), "hud", r"(?:a |the |your )?(?:standing )?(?:figure|body|human form)",
      ("tool:display",)),
    F("insides", "jarvis", "take myself apart and show you how I work", ("Take yourself apart", "Show me how you work", "Put yourself back together"), ("local:insides",),
      "Each part lights up as I use it: my ears while you talk, my mind while I think, my voice as I answer. Ask “what does your mind do?”, or click a part.", ("stage",), "hud",
      r"(?:your |my )?(?:insides?|innards|inner workings|parts)|taking yourself apart", ("tool:display",)),
    F("orb", "jarvis", "float in the corner over your other windows", ("Hide the orb", "Show the orb", "Move the orb to the top left"),
      ("local:display",), "Minimise my window and a small me stays in the corner, saying what I'm working on. Clicks go through it, and it's never over a game.", ("stage",), "hud",
      r"(?:the |your )?(?:orb|floating (?:orb|jarvis))"),
    F("centre", "jarvis", "turn a monitor into a wall of live panels", ("Open my command centre", "Move the music to the top left", "Make the weather bigger", "Swap my day and the messages", "Close the command centre"),
      ("local:display",), "Your day, messages, music, my jobs and the weather, all live. It goes on your second monitor if you have one. “Add my reminders to the wall”, “hide what my messages say” and “reset the wall” work too.", ("stage",), "hud",
      r"(?:the |my |your )?(?:command (?:cent(?:er|re)|wall)|control room|wall of panels|wall)", ("tool:display",)),
    F("wallpaper", "jarvis", "be your live wallpaper", ("Be my wallpaper", "Be my wallpaper on both screens", "Be my wallpaper on my main screen", "Stop being my wallpaper"), ("local:display",),
      "I live behind your desktop icons on a Mac or Windows. I pause when covered. On a Mac I pause on battery too, unless you say “Be my wallpaper on battery”.", ("stage.wallpaper.available",), "hud",
      r"(?:(?:the |my |your )?(?:live )?wallpapers?|(?:my |the )?desktop background)", ("tool:display",)),
    F("gestures", "jarvis", "watch for a wave or a raised palm at your webcam", ("Turn on hand gestures", "Are hand gestures on?", "Hand gestures off"), ("local:gestures",),
      "Wave to dismiss me, hold up a palm to pause the music or stop me talking. The camera is off until you ask, and off in games and calls. The picture never leaves this computer.",
      ("hands",), "gestures", r"(?:hand )?gestures?|(?:my )?(?:hands?|webcam|camera)", ("tool:media",)),
    F("missed", "answers", "tell you a line you missed in a film, a video or a call", ("What did he just say?", "Catch what I miss", "Stop catching what I miss"), ("local:missed",),
      "Then “play it again” or “before that”. I keep just a minute of sound in memory while the sign is on. On macOS 14.2 or later, play a video first so I can check I hear it.", ("missed.here",), "missed_lines",
      r"missed lines?|(?:films?|movies|videos|calls)", ("local:pictures",)),
    F("what_heard", "jarvis", "tell you what I heard, and put it right", ("What did you hear?", "That's not what I said", "You misheard me"), ("local:what_heard",),
      "Or in one go: “that's not what I said, I said open Steam”. I say the words I heard and what I did with them, then do what you really said. Anything that sends or deletes is asked about again. If it sounded alike, I learn it.", ("what_heard",), "what_heard",
      r"(?:words|things)? ?(?:you )?(?:mis|mis-)?heard(?: words)?|mishearing", ("local:deeds",)),
    F("room_ears", "answers", "tell you when the doorbell rings or someone calls your name while you have headphones on",
      ("Tell me if the doorbell rings", "Listen out for my name", "Learn my doorbell", "Stop listening to the room"), ("local:room_ears",),
      "Off until you ask. I hear it through your microphone, keep no sound and send none. If your headset cuts out noise it may cut out the bell too: “learn my doorbell” shows whether I hear yours.", ("room_ears",), "room_ears",
      r"(?:the |my )?door ?bells?|room ears|(?:hearing|listening to) (?:the|my) (?:room|door)", ("local:gaming",)),
    F("rewind", "pc", "show you your screen as it was up to an hour ago", ("Show me what was on my screen 10 minutes ago", "Rewind my screen", "Keep my screen", "Stop keeping my screen",
      "Show me my screen 10 minutes ago", "What was that number I saw earlier?", "Search my screen rewind for meadow", "Forget the last ten minutes of my screen"), ("local:rewind",),
      "Say “keep my screen” first. Then try “earlier” or “a minute later”. I search pictures only when asked, with the local text reader. On Mac, give Terminal Screen Recording and Accessibility. Pictures stay in memory and go when the Mac locks, sleeps for a minute or I close. Only Windows can save a copy.",
      ("rewind.here",), "rewind", r"(?:rewind(?:ing)?(?: my)?|(?:my )?earlier) screens?|screen rewind|(?:my )?screen (?:from )?earlier", ("local:had_open", "local:look")),
    F("screen_share", "pc", "keep private things hidden while others see your screen", ("I'm sharing my screen", "What can they see?", "I'm done sharing"), ("local:screen_share",),
      "Notifications go off, chats, mail and private windows go away, and I don't say names or messages aloud unless you say “tell me anyway”. I also tell you what I can't hide, such as the names on your tabs. It lasts until you say you're done.",
      ("screen_share", "stage"), "screen_share", r"(?:my )?(?:private (?:stuff|things|windows)|notifications)(?: (?:while|when) (?:i'm )?(?:sharing|i share)(?: my screen)?)?|screen ?sharing|screen ?share mode", ("local:rewind", "local:look")),
    F("subtitles", "answers", "put live English subtitles on a video, a stream or a game", ("Put subtitles on this", "Subtitles from Japanese", "Make the subtitles bigger", "Subtitles off"), ("local:subtitles",),
      "About a second behind the speech with a good NVIDIA card, more without one. It all happens on this PC, and the words are kept nowhere. “Subtitle the English too”, “move the subtitles to the other screen”.",
      ("subtitles.here",), "subtitles", r"(?:live |english )?subtitles|(?:translating|translate) (?:films?|movies|videos|streams?|games?)|foreign (?:films?|movies|videos|streams?|games?)", ("local:missed", "local:pictures", "local:interpreting")),
    F("usage", "jarvis", "say how much of your plans is left", ("How much usage do I have left?",), ("local:usage",), "", (), "", r"(?:usage|limits|plans?)"),
    F("pacing", "jarvis", "make your usage last through a day you choose",
      ("Make my usage last until Sunday", "Make my Claude usage last until Friday", "Make my ChatGPT plan last until it resets", "How's my usage going?", "Use it normally again"),
      ("local:pacing",), "I budget what's left by day, use lighter models for small tasks and ask before big jobs. I leave safety, sending, money and marking alone.",
      ("services.pacing.enabled",), "pacing", r"(?:daily (?:usage|shares?)|pacing|making (?:my )?usage last)", ("local:usage",)),
    F("slow_internet", "jarvis", "let you know when the internet is slow", ("Are you still connected?", "Do you have an internet connection?"),
      ("local:trouble",), "I check the connection before I blame it, tell you at most every ten minutes, and try a dropped lookup once more when it's safe. If I'm unsure a message went, I ask about checking it and never send it again by myself.",
      (), "slow_internet", r"slow (?:internet|connection)|(?:the )?internet (?:is )?slow"),
    F("offline_later", "jarvis", "keep a request here until the internet is back", ("What still works?", "Do it when the internet is back", "What are you keeping for later?", "Forget that one"),
      ("local:offline_later",), "After a failed request, say “do it when the internet is back” and I keep your words on this PC. “Forget that one” takes it off the list after your yes.",
      ("offline_later",), "offline_later", r"offline requests|working offline|without (?:the )?internet"),
    F("trouble", "jarvis", "say what isn't working", ("Is everything working?", "Is Claude down?", "Are you online?"), ("local:trouble",),
      "If a reply is cut short or makes no sense, I can ask once more for a quick answer. I stop before running a faulty plan. If one service is down I try the other, and “try again” repeats a failed request.", (), "", r"(?:problems|trouble|being offline)"),
    F("updates", "jarvis", "update myself", ("Is there an update?", "Update yourself", "Go back to the last version", "Stop reminding me about updates"), ("local:version", "tool:own_version"),
      "I mention a new version every few days, and never update without your word. Your settings stay, and if a new version doesn't start I go back by myself.", ("actions.updates",), "updates", r"updates?|updating|versions?"),
    F("last_failure", "jarvis", "explain the last thing that failed", ("Why didn't that work?", "What went wrong?"), ("local:last_failure",),
      "I tell you what stopped me and what to try. I don't repeat the job.", ("went_wrong",), "went_wrong", r"last failure|why didn't that work"),
    F("went_wrong", "jarvis", "go through what I got wrong today or this week", ("What did you get wrong this week?", "What went wrong today?"), ("local:went_wrong",),
      "I read out the worst three and show the full list here. I offer help and report nothing.", ("went_wrong",), "went_wrong", r"what went wrong|mistakes i made"),
    F("fixes", "jarvis", "put my own errors right", ("Fix yourself", "Fix yourself at night", "Show me your fix", "Take your fix out"), ("local:fix",),
      "When something in my code fails, I look for the cause while you're away and test a fix in a copy. Nothing goes in without your yes, and it comes out again as easily.", ("fixes",), "fixes",
      r"(?:your )?(?:own )?fix(?:es)?|fixing yourself|errors in you(?:rself)?"),
    F("always", "jarvis", "start with your computer", ("Start with my computer", "Don't start with my computer", "Do you start with my computer?"), ("local:always",),
      "Quietly, with my window closed, and only once you ask for it. If I stop because of an error I come back by myself.", (), "", r"starting up|start ?up"),
    F("cut_off", "jarvis", "say what was cut off when I stopped by myself", ("Did you crash?", "What was cut off?"), ("local:cut_off",),
      "“Try again” does what I was in the middle of. I never send a message again by myself.", ("doing",), "", r"crash(?:es|ing)?"),
    F("morning_check", "jarvis", "check that everything you use is still signed in", ("Check my sign-ins", "What did the morning check find?", "Stop the morning check"), ("local:morning_check",),
      "I look each morning at WhatsApp, Toddle, Outlook and Spotify, and only speak up when one doesn't work.", ("morning",), "morning_check", r"sign-?ins|morning checks?"),
    F("self_test", "jarvis", "try all my features out and tell you what's broken", ("Test yourself", "How did your self-test go?", "Stop testing yourself at night"), ("local:self_test",),
      "Every night while you're away: some for real, the rest in a sealed copy of me. Nothing is sent, played or clicked, and you only hear what's broken.", ("self_test",), "self_test", r"(?:your )?self[- ]?tests?|testing (?:yourself|your features)"),
    F("settings", "jarvis", "change how I work, on my own screen", ("Show me your settings", "Open your privacy settings", "Set your pace to 1.3", "Restart yourself"), ("local:settings",),
      "The gear at the top opens them too. Most count at once, and updates leave them alone.", ("stage",), "", r"(?:your |jarvis )?(?:settings|preferences|options)"),
    F("setup", "jarvis", "go through your setup again", ("Run your setup", "Sign in to Claude again", "How do I remove you?"), ("local:version",),
      "Choose ChatGPT or Claude, check my voice and your microphone, and connect what you use. The website has a “Try him” demonstration and a first evening guide.", ("actions.updates",), "updates", r"set ?up|signing in|accounts?"),
)

# Everything else test_guide.py finds, and why the guide doesn't list it.
NOT_SHOWN = {
    "local:sorry": "what he says when they only swear at him after something failed",
    "local:needs_chatgpt": "only what he says where ChatGPT is missing",
    "local:left_out": "what he says about something they left out in the setup",
    "tool:own_feature": "how a plan reaches those that have no action of their own (abilities.py)",
    "tool:type_text": "a step in other jobs", "tool:press_keys": "a step in other jobs", "tool:own_chrome": "set-up, offered when it's needed",
    "local:cache": "an ordinary answer, remembered", "local:repeat": "goes without saying", "local:agreed": "goes without saying", "local:screen": "a picture of the screen that failed",
    "local:confirmation": "a yes or no to something else", "local:quick_command": "its steps say what it was",
    "local:guide": "this", "local:which_ai": "part of asking ChatGPT or Claude by name", "local:message": "its steps say what it was", "local:school": "its steps say what it was",
    "local:instant_answer": "the time, thanks and small talk; the weather is listed",
    "section:actions": "every action is listed by itself", "section:claude": "which model answers", "section:codex": "which model answers", "section:debug_log": "nothing to say",
    "section:guide": "this",
}

# What his home screen offers to begin with, while there are no routines: the first four of these that he can do here.
STARTERS = (("calendar", "what's on my calendar tomorrow"), ("email", "check my email"), ("weather", "show me the weather"), ("reminders", "set a timer for ten minutes"),
            ("model_3d", "show me a jet engine"), ("globe", "how far is London"), ("heavens", "show me tonight's sky"))

_POLITE = re.compile(r"^(?:(?:so|and|ok|okay|hey|hi|please|well|um|right|alright|now) )+|(?: (?:please|sir|again|then|exactly|actually|jarvis|for me|to help(?: me)?|these days))+$")
_ALL = re.compile(r"(?:what|which)(?: things| stuff| all)? (?:can|could) (?:you do|i (?:ask|use) you(?: (?:to do|for|about))?)|what are you (?:able to do|capable of)|"
                  r"how (?:can|do|could) you help(?: me)?|(?:what are|list|show me|tell me(?: about)?) (?:all )?(?:(?:of )?your|the) (?:features|abilities|capabilities|skills|commands)|"
                  r"(?:show|tell|remind) me (?:everything |all )?(?:what )?you can do|(?:show me|show|open|bring up) (?:the |your |a )?(?:guide|help)")
_ALONE = re.compile(r"what do you do|what (?:can|could) i (?:ask|say)(?: to you)?|what should i (?:ask|say)(?: to)?(?: you)?")  # "what do you do with my files?" is another question
_ELSE = re.compile(r"(?:what (?:else|other things|new things|more) can you do|what (?:haven't|have not) i (?:tried|used)(?: yet)?|(?:show|tell) me something (?:new|else) you can do|"
                   r"what can you do that i (?:haven't|have not|don't) (?:tried|used|know about|know)(?: yet)?)")
_LINK = r"(?:with|for|in|on|when it comes to|to do with|around|using)"
_WITH = re.compile(rf"(?P<ask>.+?) {_LINK} (?P<what>.+)")
_KIND = re.compile(r"what (?P<what>.+?)(?: related)? (?:things|stuff|features|commands) (?:can you do|do you have|are there|can i (?:use|say|ask))")
_NEXT = re.compile(r"(?:and |what about |how about |and what about |and how about |show me |tell me about |and with |with )(?P<what>.+)|(?P<bare>\w+(?: \w+)?)")
_BACK = re.compile(r"(?:go |take me )?back(?: to (?:the )?(?:guide|start|everything))?|(?:show me )?(?:everything|all of (?:it|them)|the rest|the whole (?:guide|thing|list))")
_TIPS = r"(?:tips?|suggestions of things to try|hints about (?:yourself|what you can do))"
_NO_TIPS = re.compile(rf"(?:stop|quit|no more|don't|do not|never)(?: (?:giv(?:e|ing)|tell(?:ing)?|offer(?:ing)?|say(?:ing)?))?(?: me)?(?: (?:any|your|the|those|these|more))* {_TIPS}(?: any ?more)?|"
                      rf"(?:turn|switch) (?:off )?(?:the |your )?{_TIPS}(?: off)?|i don't (?:want|need) (?:any |your )?(?:more )?{_TIPS}")
_YES_TIPS = re.compile(rf"(?:turn|switch) (?:back )?on (?:the |your )?{_TIPS}(?: back on)?|(?:turn|switch) (?:the |your )?{_TIPS} (?:back )?on|"
                       rf"(?:start|resume|go back to) giving me {_TIPS}|you can give me {_TIPS}(?: again)?")
ABOUT_THAT = timedelta(minutes=3)  # how long "and games?" still follows on from the guide


def _in(name: str, text: str, entry: dict) -> bool:
    """Whether a log entry (with what was said, in small letters) shows `name`: "local:quiz", "tool:game", "local:gaming/song"."""
    name, _, word = name.partition("/")
    kind, _, value = name.partition(":")
    seen = {"local": (entry.get("local"),), "route": (entry.get("route"),),
            "has": [k for k in entry if k == value], "tool": [s.get("tool") for s in entry.get("steps") or () if isinstance(s, dict) and not s.get("error")]}[kind]
    return value in seen and word in text


def shown_by(entry: dict, names=None) -> list[str]:
    """The features used in an exchange, from its log entry. names: which names to go by (uses, unless told)."""
    text = normalize(str(entry.get("text", "")))
    found = [f for f in FEATURES if any(_in(n, text, entry) for n in (names(f) if names else f.uses))]
    # Several features share one handler (e.g. the quick box and the top bar both
    # use settings). Credit an example only among features the handler actually
    # reported. Keep all the evidence for multi-step jobs and for related tips.
    if names is None and len(found) > 1 and len(entry.get("steps") or ()) <= 1:
        exact = [f for f in found if any(normalize(s) == text for s in f.say)]
        if exact:
            found = exact
    return [f.key for f in found]


def _and(items: list[str]) -> str:
    last = ", and " if any(" and " in i for i in items) else " and "
    return last.join(filter(None, [", ".join(items[:-1]), items[-1]])) if items else ""


def _quoted(said: str) -> str:
    """An example at the end of a sentence."""
    return f"“{said}”" if said.endswith("?") else f"“{said}”."


class Guide:
    def __init__(self, brain, *, file: Path | None = None, logs: Path | None = None, user: str = "sir", tips: bool = True,
                 tip_days: float = 2, now=datetime.now):
        """brain: asked which features are there. logs: the debug log's folder, read once to see what has been used before."""
        self.brain, self.file, self.logs, self.user, self.now = brain, file, logs, user, now
        self.stage = None  # the HUD's Stage, when there is one
        self.tips_on, self.tip_days = tips, tip_days
        self.used: set[str] = set()
        self.told: set[str] = set()     # features a tip was given about: once each, ever
        self.last_tip: datetime | None = None
        self._by_voice: bool | None = None  # tips turned on or off by talking; config.yaml decides otherwise
        self._open_until = datetime.min
        self._lock = threading.RLock()
        self._load()

    # ---------- what is kept ----------
    def _load(self):
        try:
            d = json.loads(self.file.read_text(encoding="utf-8")) if self.file and self.file.exists() else None
            if d is not None:
                self.used, self.told = set(d.get("used", [])), set(d.get("told", []))
                self.last_tip = datetime.fromisoformat(d["last_tip"]) if d.get("last_tip") else None
                self._by_voice = d.get("tips")
                if self._by_voice is not None and type(self._by_voice) is not bool:
                    raise ValueError
                self.tips_on = self.tips_on if self._by_voice is None else self._by_voice
                return
        except (OSError, ValueError, TypeError, AttributeError, RecursionError, OverflowError):
            unreadable.keep(self.file)
            self.used, self.told = set(), set()
            self._by_voice = self.tips_on = False
        self.last_tip = self.now()  # none on the day he learns to give them
        if self.file:
            self.used |= self._from_logs()
            self._save()

    def _from_logs(self) -> set[str]:
        found: set[str] = set()
        try:
            for path in sorted(self.logs.glob("jarvis-*.jsonl")) if self.logs else ():
                with path.open(encoding="utf-8", errors="replace") as lines:
                    for line in lines:
                        try:
                            entry = json.loads(line)
                        except ValueError:
                            continue
                        if isinstance(entry, dict) and not entry.get("error"):
                            found.update(shown_by(entry))
        except OSError as e:
            print(f"(guide: the logs couldn't be read: {e})")
        return found

    def _save(self):
        if not self.file:
            return
        d = {"used": sorted(self.used), "told": sorted(self.told), "last_tip": self.last_tip.isoformat() if self.last_tip else None, "tips": self._by_voice}
        try:
            self.file.parent.mkdir(parents=True, exist_ok=True)
            self.file.write_text(json.dumps(d), encoding="utf-8")
        except OSError as e:
            print(f"(guide couldn't be saved: {e})")

    # ---------- what there is ----------
    def features(self, topic: str = "") -> list[Feature]:
        """What he can do as he is set up now, in one topic or all of them."""
        shown = [f for f in FEATURES if (not topic or f.topic == topic or (topic == UNTRIED and f.key not in self.used)) and self._there(f)]
        if getattr(getattr(self.brain, "recordings", None), "silent_only", False):
            for i, feature in enumerate(shown):
                if feature.key == "recording":
                    shown[i] = replace(feature, can="record the main screen without sound",
                                       say=("Record my screen for a minute", "Stop recording"),
                                       more="Play sound for my first check. I save up to ten minutes in Movies. Click the red sign to stop.")
        return shown

    def _there(self, f: Feature) -> bool:
        return self.missing(f) is None

    def missing(self, f: Feature) -> str | None:
        """The part of him it can't do without that isn't there, "" if they left it out in the setup, or None: he can do it."""
        if f.key in (getattr(getattr(self.brain, "cfg", None), "raw", None) or {}).get("not_used", ()):  # they said so in the setup
            return ""
        for need in f.needs:
            at = self.brain
            for part in need.split("."):
                at = getattr(at, part, None)
            if at is None or at is False:
                return need
        return None

    def starters(self, most: int = 4) -> list[str]:
        """Things to say, for his home screen."""
        here = {f.key for f in self.features()}
        return [say for key, say in STARTERS if key in here][:most]

    def picture(self) -> dict:
        """The whole guide, for the HUD to draw."""
        def items(topic):
            return [{"can": f.can[0].upper() + f.can[1:], "more": f.more, "say": list(f.say), "new": f.key not in self.used} for f in self.features(topic)]
        with self._lock:
            topics = [{"key": k, "title": title, "items": items(k)} for k, (title, _, _) in TOPICS.items()]
            topics.append({"key": UNTRIED, "title": "Not tried yet", "items": items(UNTRIED)})
        return {"topics": [t for t in topics if t["items"]]}

    # ---------- asked ----------
    def handle(self, text: str) -> str | None:
        """What to say to "what can you do (with music)?" or "stop giving me tips", or None. Puts the guide up too."""
        t = normalize(text)
        while _POLITE.search(t):
            t = _POLITE.sub("", t)
        if not t or len(t.split()) > 14:
            return None
        if _NO_TIPS.fullmatch(t):
            return self._tips(False)
        if _YES_TIPS.fullmatch(t):
            return self._tips(True)
        if _ELSE.fullmatch(t):
            return self._untried()
        if _ALL.fullmatch(t) or _ALONE.fullmatch(t):
            return self._everything()
        m = _WITH.fullmatch(t)
        asked = m["what"] if m and _ALL.fullmatch(m["ask"]) else ""
        m = _KIND.fullmatch(t)
        asked = asked or (m["what"] if m else "")
        if not asked and self.now() < self._open_until:  # "and games?", with the guide just up
            if _BACK.fullmatch(t):
                return self._everything()
            m = _NEXT.fullmatch(t)
            asked = (m["what"] or m["bare"]) if m else ""
        return self._about(asked) if asked else None

    def moved_on(self):
        """Something else was asked: "and games?" is no longer about the guide."""
        self._open_until = datetime.min

    def _about(self, asked: str) -> str | None:
        asked = re.sub(r"^(?:(?:my|the|this|your|a|some|all) )+|(?: (?:stuff|things))+$", "", asked)
        for f in self.features():
            if f.names and re.fullmatch(f.names, asked):
                self._show(f.topic)
                return f"I can {f.can}. {self._try(f)}"
        for key, (_, spoken, names) in TOPICS.items():
            if re.fullmatch(names, asked) and self.features(key):
                return self._topic(key, spoken)
        return None

    def _everything(self) -> str:
        there = [spoken for key, (_, spoken, _) in TOPICS.items() if key not in ("text", "answers", "jarvis") and self.features(key)]
        self._show("")
        if not there:
            return f"I answer questions, write and code, {self.user}. Just ask."
        again = "music" if "music" in there else there[0]
        where = "There are examples on your display." if self.stage else self._try(self.features()[0])
        return f"Quite a lot, {self.user}. I can help with {_and(there)}. {where} You can also ask what I can do with {again}."

    def _topic(self, key: str, spoken: str) -> str:
        there = self.features(key)
        self._show(key)
        some = _and([f.can for f in there[:3]])
        rest = f" The rest {'is' if len(there) == 4 else 'are'} on your display." if len(there) > 3 and self.stage else ""
        return f"{'As for' if key == 'jarvis' else 'For'} {spoken}, I can {some}. {self._try(next((f for f in there if f.key not in self.used), there[0]))}{rest}"

    def _untried(self) -> str:
        there = self.features(UNTRIED)
        if not there:
            self._show("")
            return f"You've tried everything I have, {self.user}."
        self._show(UNTRIED)
        some = _and([f"I can {f.can}" for f in there[:2]])
        return f"Here's something you haven't tried. {some}. {self._try(there[0])}" + (" There's more on your display." if len(there) > 2 and self.stage else "")

    @staticmethod
    def _try(f: Feature) -> str:
        return f"Try {_quoted(f.say[0])}"

    def _show(self, topic: str):
        self._open_until = self.now() + ABOUT_THAT
        if self.stage:
            self.stage.show_guide(topic)

    # ---------- tips ----------
    def _tips(self, on: bool) -> str:
        with self._lock:
            self.tips_on = self._by_voice = on
            self._save()
        return f"I'll mention something new now and then, {self.user}." if on else f"No more tips, {self.user}. You can still ask what I can do."

    def after(self, entry: dict, hold: bool = False) -> str | None:
        """Take in a finished exchange (its debug-log entry). Returns a tip to add, or None, which is nearly always.
        hold: this isn't the moment."""
        if entry.get("error"):
            return None
        with self._lock:
            new = set(shown_by(entry)) - self.used
            if new:
                self.used |= new
                self._save()
            if hold or not self.tips_on or not self.tip_days or "?" in str(entry.get("reply", "")):
                return None
            if self.last_tip and self.now() - self.last_tip < timedelta(days=self.tip_days):
                return None
            fits = set(shown_by(entry, lambda f: f.after)) - self.used - self.told
            f = next((f for f in self.features() if f.key in fits), None)
            if not f:
                return None
            self.told.add(f.key)
            self.last_tip = self.now()
            self._save()
        return f"By the way, {self.user}, I can {f.can}. Just say {_quoted(f.say[0])}"


def make_guide(cfg, brain, keep: bool = True) -> Guide:
    """From the `guide:` section of config.yaml. keep=False: nothing is read or saved (tests)."""
    g = cfg.raw.get("guide") or {}
    log = cfg.raw.get("debug_log") or {}
    where = dict(file=cfg.path(cfg.codex.get("workspace", "./workspace")) / ".jarvis_guide.json", logs=cfg.path(log.get("folder", "./logs"))) if keep else {}
    return Guide(brain, **where, user=cfg.raw.get("user_name", "sir"), tips=bool(g.get("tips", True)), tip_days=float(g.get("tip_days", 2) or 0))
