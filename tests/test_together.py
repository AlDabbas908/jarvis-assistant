"""Every feature switched on at once: each request goes to the one it is meant for."""
import types
import time
from datetime import datetime, timedelta

import pytest

pytest.importorskip("PIL")
import test_plugins
from together import DURING_WORD_REVIEW, OTHER_REQUESTS, after_a_sum, everything, outgoing_whatsapp, owner

from jarvis import main as jmain

SOON = f"{datetime.now() + timedelta(days=2):%A}"  # a day the five day forecast reaches, whichever day this is run on


@pytest.mark.parametrize("said, whose", [
    ("Take notes on this call", "call_notes: Tell the others"), ("Take notes on this Zoom meeting", "call_notes"),
    ("Open my call notes", "call_notes"), ("Take notes on this class", "lesson"), ("Join my Discord call", "discord_call"),
    ("remind me to take notes on this call at 8 tonight", "reminder"),
    ("Set up Send to Jarvis", "phone:"), ("Install Send to Jarvis on my iPad", "phone:"),
    ("sign this PDF", "sign_it"), ("set up my signature", "sign_it"), ("sign in to Toddle", "quick_command school"), ("remind me to sign the consent form at 8 tonight", "reminder"),
    ("Put captions on this video", "video_captions"), ("Add Arabic captions to my newest video", "video_captions"),
    ("Write up this recording", "recording_notes"), ("what was said in this voice memo?", "recording_notes"),
    ("who does what from this meeting?", "recording_notes"), ("write up my newest recording", "recording_notes"),
    ("Run my Homework shortcut", "shortcuts"), ("what shortcuts do I have?", "shortcuts"), ("run Make QR code with this link", "shortcuts"),
    ("what are the shortcuts here?", "app_shortcuts"), ("how do I reopen a closed tab here?", "app_shortcuts"),
    ("Turn on Do Not Disturb", "mac_focus"), ("study focus for an hour", "mac_focus"), ("turn my focus off", "mac_focus"),
    ("Put this in my Apple Notes", "apple_notes"), ("find my note about padel", "apple_notes"), ("add this to my Shopping note", "apple_notes"),
    ("AirDrop this to my phone", "airdrop"), ("send this to my phone", "phone_files"), ("help me focus for 25 minutes", "study"),
    ("Send this photo to Dad", "whatsapp_file whatsapp_file: Which picture"),
    ("Send Omar this file", "whatsapp_file whatsapp_file: Which file"),
    ("Send Dad this picture on WhatsApp", "whatsapp_file whatsapp_file: Which picture"),
    ("Message Mum on WhatsApp that I sent this photo to Dad", "a message"),
    ("What's Omar's number?", "mac_contacts"), ("what's Sara's email?", "mac_contacts"), ("when is Dad's birthday?", "mac_contacts"),
    ("Set this out properly", "essay"), ("Put in a contents page", "essay"), ("give it page numbers", "essay"),
    ("Set out my physics IA", "essay"), ("cite this page", "cite"), ("How many words is this?", "word_count"),
    ("Fix the keyboard", "wrong_keyboard"), ("I typed that in the wrong language", "wrong_keyboard"),
    ("fix my keyboard", "fix_pc"), ("my keyboard won't work", "fix_pc"),
    ("remind me to fix the keyboard at 8 tonight", "reminder"), ("message Mum on WhatsApp fix the keyboard", "-> pc (a message"),
    ("Where did my money go this month?", "spending"), ("How much have I spent at Example Store?", "spending"),
    ("How much did I spend on subscriptions?", "spending"), ("How much do I spend on subscriptions?", "orders"),
    ("Show me my spending", "spending"), ("What was my biggest purchase?", "spending"), ("How much did I spend last month?", "spending"),
    ("Am I spending more than last month?", "spending"), ("Add up my receipts", "spending"), ("How much did I spend on games in November?", "spending"),
    ("What are you working on?", "helpers"), ("show me your helpers", "helpers"), ("stop the research one", "helpers"),
    ("scan this letter", "paper_scan"), ("can you scan documents?", "paper_scan"), ("message Abbas on WhatsApp to scan this letter", "-> pc (a message"), ("remind me to scan my letter at 8 tonight", "reminder"),
    ("print my paper", "paper"), ("walk me through making pancakes", "walk"), ("walk me through changing a bike tyre", "walk"),
    ("help me cook this step by step", "walk"), ("walk me through this recipe", "walk"),
    ("show me how to turn on dark mode", "-> show_how"), ("remind me to make pancakes at six", "reminder"),
    ("how long will it take?", "-> chat"), ("how's the research going?", "research"), ("how's the skill going?", "skill"),
    ("study mode for physics", "setting up your windows"), ("start a study session for physics", "study"), ("let's work on my physics IA", "ia"),
    ("open my physics IA", "ia"), ("what's next for my physics IA?", "-> ia"), ("quiz me on my physics IA", "-> quiz"),
    ("remind me to work on my physics IA at 8 tonight", "reminder"), ("message Abbas on WhatsApp that my physics IA is done", "a message"),
    ("what do my notes say about gas exchange?", "-> vault"), ("message Abbas on WhatsApp what do my notes say about gas exchange", "-> pc (a message"),
    ("message Abbas on WhatsApp that my PC is slow", "a message"), ("why is my PC slow?", "quick_command pc_health"), ("turn off my lights", "quick_command lights"), ("lights back on please", "quick_command lights"),
    ("how hot is it?", "instant_answer"), ("how hot is my graphics card?", "quick_command pc_health"), ("what's in your memory?", "memory"),
    ("how much memory do I have left?", "quick_command pc_health"), ("how much time do I have left for my physics IA?", "ia"),
    ("what's due this week?", "-> pc (your school site)"), ("any tests coming up?", "-> pc (your school site)"), ("test my internet", "quick_command pc_health"),
    ("test me on physics", "-> quiz"), ("game mode", "gaming"), ("show your answers over my game", "gaming"), ("move your answers to the bottom left", "gaming"), ("game captions off", "gaming"), ("mute my PC", "quick_command volume"),
    ("follow the Madrid game", "-> match"), ("follow Real Madrid tonight", "-> match"), ("when do Barcelona play?", "-> match"),
    ("what's the score?", "match"), ("who scored?", "match"), ("hide the score", "match"), ("stop following the game", "match"),
    ("don't call out the goals", "match"), ("don't tell me the score of the Madrid game", "match"), ("how's my revision going?", "quiz"),
    ("mute", "quick_command volume"), ("unmute", "quick_command volume"), ("mute the sound", "quick_command volume"), ("stop talking", "command: stop"), ("turn yourself off", "command: quit"),
    ("which microphone are you using?", "sound_devices"), ("go back to the usual microphone", "sound_devices"), ("show me your microphone settings", "settings"),
    ("mute yourself", "own_sound: My voice is off"), ("mute Jarvis", "own_sound: My voice is off"), ("mute your microphone", "own_sound: My microphone is off"), ("mute your mic for ten minutes", "own_sound: My microphone is off for 10 minutes"),
    ("unmute yourself", "own_sound: I'm not muted"), ("message Abbas on WhatsApp to mute yourself", "-> pc (a message"), ("remind me to mute your mic at 8 tonight", "reminder"),
    ("add a mute button to your screen", "->"), ("Spotify to full volume", "quick_command volume"),
    ("switch to my headset", "quick_command sound_output"), ("switch to Discord", "quick_command switch_to"), ("put this on my other screen", "windows"),
    ("I'm going to Aqaba with Omar this weekend", "trip"), ("remind me to pack my bag tonight at 9", "reminder"), (f"what's the weather on {SOON}?", "instant_answer"),
    ("open Elden Ring", "quick_command game"), ("let's play Stardew Valley", "quick_command game"), ("brief me", "briefing"), ("wrap up my day", "wrap_up: Wrapping up"), ("anything I should know before bed?", "wrap_up"),
    ("good night", "command: quit"), ("remind me to wrap up my physics IA at 8 tonight", "reminder"), ("message Abbas on WhatsApp that I'm going to bed", "a message"), ("forget that I play padel", "memory"), ("clean up my windows", "windows"),
    ("remember that Abbas's number is 079 555 0100", "note_added"), ("which note covers the binomial theorem?", "vault"),
    ("show my notes as stars", "display: Your notes, every one a star"), ("show me the stars on my screen", "display"), ("hide the star map", "display"), ("show me the lyrics", "display"), ("what are the lyrics to this song", "display"), ("message Abbas on WhatsApp show me the lyrics", "-> pc (a message"), ("remind me to learn the lyrics at 8 tonight", "reminder"), ("message Abbas on WhatsApp show my notes as stars", "-> pc (a message"), ("play some Drake", "quick_command play_music"),
    ("like this song", "quick_command spotify"), ("add this song to my gym playlist", "quick_command spotify"), ("queue Not Like Us", "quick_command spotify"),
    ("what song is next?", "quick_command spotify"), ("shuffle on", "quick_command spotify"), ("play more like this", "quick_command spotify"),
    ("play something for studying", "quick_command"), ("what song is this?", "gaming"), ("what's my next lesson?", "-> pc (your school site)"),
    ("update yourself", "-> pc (about my own version"), ("is there an update?", "-> pc (about my own version"), ("what's new in this version?", "-> pc (about my own version"),
    ("go back to the last version", "-> pc (about my own version"), ("remind me to update yourself at 9 tonight", "reminder"),
    ("when I say Abbas, I mean Abbas Hourani", "a message"), ("forget which Omar I mean", "a message"), ("message the other Omar on WhatsApp that I'm late", "a message"), ("the other one", "-> "),
    ("message Abbas on WhatsApp is there an update", "-> pc (a message"), ("go back to my physics IA", "ia"),
    ("look into the best padel rackets under 100 dinars and have it ready", "research: Looking into the best padel"), ("research how sugar taxes work", "research"),
    ("look into cheap hotels in Aqaba for this weekend", "research"), ("how's the research going?", "research"), ("cancel the research", "research"),
    ("look into that", "-> pc (something to look into)"), ("look into my emails from Omar", "-> chat"), ("search the web for padel rackets", "quick_command search_web"),
    ("message Abbas on WhatsApp to look into padel rackets", "-> pc (a message"), ("remind me to research universities at 8 tonight", "reminder"),
    ("hand in my physics IA", "-> pc (handing in your work"), ("submit my TOK essay on Toddle", "-> pc (handing in your work"), ("remind me to hand in my physics IA at 8 tonight", "reminder"),
    ("message Abbas on WhatsApp to hand in my physics IA", "-> pc (a message"), ("any marks back?", "-> pc (your school site)"), ("how did I do on my physics IA?", "-> pc (your school site)"),
    ("tell me when I get feedback", "-> pc (your school site)"), ("mark my physics IA", "skill"), ("give me feedback on my physics IA", "-> ia"), ("is there a new version?", "-> pc (about my own version)"), ("write my physics IA for me", "ia: The writing"),
    ("research my physics IA", "-> chat"), ("open my physics report", "file"), ("start a study session on research methods", "study"),
    ("paste the link I copied before lunch", "copied: There you go, sir: the link to"), ("what did I copy today?", "copied"), ("open the Khan Academy link I copied earlier", "copied: Opening"),
    ("copy my last dictation", "dictations"), ("paste it", "quick_command press_keys"), ("forget what I copied", "copied"), ("message Abbas on WhatsApp the link I copied before lunch", "-> pc (a message"),
    ("remind me to paste the link I copied at 8 tonight", "reminder"),
    ("read this to me", "reading: Cell biology"), ("read this page to me", "reading: Cell biology"), ("read me my physics IA", "reading: Mhd - Physics IA"),
    ("read me my notes on gas exchange", "-> vault"), ("read me my reminders", "reminder"), ("read me my emails", "quick_command email_unread"),
    ("pause", "quick_command media"), ("skip", "quick_command media"),
    ("turn on captions", "display: Captions are on"), ("captions off", "display: Captions are off"), ("make your text bigger", "display: Bigger"), ("high contrast", "display"), ("move less", "display"), ("show me your keyboard shortcuts", "display"),
    ("make the text bigger", "-> "), ("turn on subtitles", "subtitles"), ("turn on game captions", "gaming"), ("message Abbas on WhatsApp move less", "-> pc (a message"), ("remind me to turn on captions at 8 tonight", "reminder"), ("note this down: bigger text", "my_note"), ("make the text bigger in my essay", "-> "),
    ("party mode", "display"), ("party mode on", "display"), ("party mode off", "display"), ("stop the party", "display"),
    ("guard my PC", "guard"), ("Jarvis, guard my computer while I'm at lunch", "guard"), ("stop guarding my PC", "guard"), ("who touched my PC?", "guard"), ("set a guard PIN", "guard"),
    ("who's on my Wi-Fi?", "wifi_devices"), ("is anyone stealing my wifi?", "wifi_devices"), ("tell me when something new joins my Wi-Fi", "wifi_devices"), ("is my wifi down?", "quick_command pc_health"), ("remind me to check who's on my Wi-Fi at 8 tonight", "reminder"),
    ("message Abbas on WhatsApp who's on my Wi-Fi", "-> pc (a message"), ("tell me if the doorbell rings", "room_ears"), ("listen out for my name", "room_ears"), ("stop listening to the room", "room_ears"), ("did the doorbell ring?", "room_ears"), ("learn my doorbell", "room_ears"), ("call my mum", "-> "),
    ("remind me to fix the doorbell at 8 tonight", "reminder"), ("message Abbas on WhatsApp to ring the doorbell", "-> pc (a message"), ("tell me if Omar replies", "your WhatsApp heads-ups"),
    ("do a privacy sweep", "privacy_sweep"), ("which apps can use my camera?", "privacy_sweep"), ("is anything listening to me?", "privacy_sweep"), ("stop Zoom using my microphone", "privacy_sweep"), ("mute my mic", "own_sound"), ("open your privacy settings", "settings"),
    ("remind me to do a privacy sweep at 8 tonight", "reminder"), ("message Abbas on WhatsApp to stop Zoom using my camera", "-> pc (a message"), ("show me what you know about me", "known"),
    ("remind me to guard my PC at 8 tonight", "reminder"), ("message Abbas on WhatsApp guard my PC", "-> pc (a message"),
    ("Clean slate protocol", "clean_slate"), ("give me a fresh desktop", "clean_slate"), ("show me the fireworks", "clean_slate"), ("remind me to run the clean slate protocol at 8 tonight", "reminder"),
    ("message Abbas on WhatsApp clean slate protocol", "-> pc (a message"),
    ("House party protocol", "house_party"), ("activate the house party protocol", "house_party"), ("end the house party", "house_party"),
    ("message Abbas on WhatsApp house party protocol", "-> pc (a message"), ("remind me to start the house party protocol at 8 tonight", "reminder"),
    ("message Abbas on WhatsApp stop the party", "-> pc (a message"), ("remind me to turn on party mode at 8 tonight", "reminder"),
    ("help me get ready for my physics test", "-> quiz"), ("I have a chemistry test on Thursday, can you help me revise?", "-> quiz"),
    ("what am I weak at in chemistry?", "quiz"), ("quiz me on my weak spots", "quiz"), ("how's my revision going?", "quiz"),
    ("send the legion to find me a gaming PC under 700 dinars", "legion"), ("how's the legion doing?", "legion"), ("call off the legion", "legion"), ("recall Mark 2", "-> "), ("compare my laptop with the Legion", "-> "),
    ("should I take this offer?", "-> council"), ("ask the council whether I should drop physics", "-> council"), ("what do Friday and Ultron think about zoos?", "-> council"), ("ask the council", "council"),
    ("message Abbas on WhatsApp should I take this offer", "-> pc (a message"), ("remind me to ask the council at 8 tonight", "reminder"), ("should I bring an umbrella?", "instant_answer"), ("should I move the meeting to Friday?", "-> "),
    ("help me practise my physics presentation", "presenting"), ("listen to my speech about bees, it has to be 3 minutes", "presenting"), ("am I getting better at presenting?", "presenting"),
    ("remind me to practise my presentation at 8 tonight", "reminder"), ("message Abbas on WhatsApp help me practise my speech", "-> pc (a message"), ("make me a presentation about bees", "make_file"),
    ("make a mind map while I talk about my physics IA", "mind_map"), ("which mind maps do I have?", "mind_map"), ("make a mind map of photosynthesis", "-> mind_map"), ("remind me to make a mind map at 8 tonight", "reminder"),
    ("message Abbas on WhatsApp make a mind map while I talk", "-> pc (a message"), ("map out the route to Aqaba", "-> "),
    ("practise Spanish with me", "-> partner"), ("help me practise my French, I'm a beginner", "-> partner"), ("practise ordering food in German with me", "-> partner"), ("be my speaking partner", "partner"),
    ("how is my Spanish coming along?", "partner"), ("help me practise my Spanish presentation", "presenting"), ("remind me to practise Spanish at 8 tonight", "reminder"),
    ("message Abbas on WhatsApp practise Spanish with me", "-> pc (a message"), ("quiz me on Spanish", "-> quiz"),
    ("argue with me about zoos", "-> debate"), ("argue with me", "debate"), ("my physics IA is fine as it is, prove me wrong", "-> debate"), ("message Omar on WhatsApp to argue with me", "-> pc (a message"),
    ("help me get ready for my physics IA", "-> chat"), ("remind me to revise for my physics test at 8 tonight", "reminder"),
    ("when is my next test?", "-> pc (your school site)"), ("message Abbas on WhatsApp help me get ready for my physics test", "-> pc (a message"),
    ("start a revision session for physics", "study"),
    ("shut down my PC in 30 minutes", "quick_command power"), ("set a shutdown timer for an hour", "quick_command power"), ("cancel the shutdown", "quick_command power"),
    ("shut down", "command: quit"), ("close yourself", "command: quit"), ("remind me to shut down my PC at 11", "reminder"), ("why does my PC keep shutting down?", "->"),
    ("message Abbas on WhatsApp to shut down his PC", "-> pc (a message"), ("set a sleep timer for 30 minutes", "reminder"),
    ("any new WhatsApps?", "reading your WhatsApp"), ("what did Abbas say?", "reading your WhatsApp"), ("did my message to Omar arrive?", "reading your WhatsApp"),
    ("What did Omar say in his voice message?", "reading your WhatsApp"), ("Read Omar's voice note", "reading your WhatsApp"),
    ("Message Abbas on WhatsApp what did Omar say in his voice message", "-> pc (a message"),
    ("Remind me to listen to Omar's voice note at 8 tonight", "reminder"),
    ("tell me when Abbas messages me", "your WhatsApp heads-ups"), ("let me know when Omar replies", "your WhatsApp heads-ups"), ("stop the WhatsApp heads-ups", "your WhatsApp heads-ups"),
    ("stop the homework heads-ups", "headsup"), ("warn me 20 minutes before my meetings", "headsup"), ("message Abbas on WhatsApp to tell me when Omar replies", "-> pc (a message"),
    ("stop welcoming me back", "welcome_back"), ("welcome me back", "welcome_back"), ("welcome me back again", "welcome_back"),
    ("what did Ms Dina say?", "-> chat"),
    ("Ask Omar, Sara and Dad: pizza or burgers?", "ask_group"), ("ask the boys who can come on Friday", "ask_group"),
    ("find a time for padel with Omar and Sara this week", "a time for everyone"), ("when can Omar and I play padel?", "a time for everyone"), ("message Abbas on WhatsApp to find a time for padel with Omar", "-> pc (a message"),
    ("ask Omar if he has the notes, and chase him tomorrow", "an answer from someone"), ("find out from Abbas if practice is on", "an answer from someone"), ("answer Omar for me when I'm gaming", "answering for you"), ("when I'm gaming, answer Omar", "answering for you"), ("remind me to ask Omar if he has the notes at 8 tonight", "reminder"),
    ("message Abbas on WhatsApp to ask Omar if he has the notes", "-> pc (a message"),
    ("remind me to find a time for padel with Omar at 8 tonight", "reminder"), ("any news on padel?", "->"), ("when am I free this evening?", "quick_command calendar_free"),
    ("tell me if my teacher hasn't replied by Thursday", "chase_emails"), ("who hasn't replied to me?", "chase_emails"),
    ("watch for a reply to my email to Nila by tomorrow evening", "chase_emails"), ("draft the email follow-up", "chase_emails"),
    ("remind me to reply to my teacher tomorrow", "reminder"), ("message Abbas on WhatsApp who hasn't replied to me", "-> pc (a message"),
    ("who needs a reply?", "who needs a reply"), ("which emails do I need to reply to?", "who needs a reply"), ("what should I say back to Abbas?", "what to say back"),
    ("sort my inbox", "your inbox"), ("clean up my emails", "your inbox"), ("message Abbas on WhatsApp to sort my inbox", "-> pc (a message"), ("remind me to sort my inbox at 8 tonight", "reminder"),
    ("message Abbas on WhatsApp who needs a reply", "-> pc (a message"), ("remind me to see who needs a reply at 8 tonight", "reminder"), ("what should I say in my TOK essay?", "->"), ("open WhatsApp", "quick_command open"), ("message Abbas on WhatsApp what did Omar say", "-> pc (a message"),
    ("what did Einstein say about time?", "->"), ("any new emails?", "quick_command email"),
    ("what can you do?", "guide"), ("what can you do with music?", "guide"), ("what can you do with my IAs?", "guide"), ("what haven't I tried yet?", "guide"),
    ("show me what you can do", "guide"), ("show Omar what you can do", "show"), ("show my friend what you can do", "show"),
    ("show off", "show"), ("do your show", "show"), ("what did I miss during the show?", "show"), ("message Abbas on WhatsApp show off", "-> pc (a message"),
    ("speak to me in Arabic", "language"), ("answer in English from now on", "language"), ("how do you say good morning in Arabic?", "->"), ("message Abbas on WhatsApp to speak to me in Arabic", "->"),
    ("connect my phone", "phone"), ("I lost my phone", "phone"), ("is my phone connected?", "phone"), ("remind me to connect my phone at 8 tonight", "reminder"),
    ("message Abbas on WhatsApp that I lost my phone", "a message"), ("disconnect my headset", "->"), ("come to my iPad", "follow"), ("follow me to my phone", "follow"), ("send my alerts to my iPad", "phone_alerts"),
    ("watch me", "shown"), ("watch me submit my CAS reflection", "shown"), ("what have I shown you?", "shown"), ("watch my hands", "gestures"), ("remind me to watch me do it at 8 tonight", "reminder"),
    ("message Abbas on WhatsApp to watch me play", "-> pc (a message"),
    ("what was that site I saw on Tuesday?", "had_open"), ("find the article I was reading yesterday about bridges", "had_open"), ("message Abbas on WhatsApp what was that site I saw on Tuesday", "-> pc (a message"),
    ("remind me to find that site I saw on Tuesday at 8 tonight", "reminder"), ("open the essay I was reading yesterday", "->"),
    ("dear diary, today was great", "diary"), ("read me my diary", "diary"), ("what's in my diary tomorrow?", "->"), ("message Abbas on WhatsApp what was I up to this time last year", "-> pc (a message"),
    ("remind me to write my diary at 9 tonight", "reminder"), ("every night at 10 read me my diary", "schedule"), ("put in my diary that I have the dentist on Friday", "-> pc"),
    ("where did my day go?", "my_day"), ("where did my week go?", "my_day"), ("how did I spend yesterday?", "my_day"), ("how long was I on YouTube today?", "my_day"),
    ("what's my screen time?", "my_day"), ("how long did I study today?", "study"), ("message Abbas on WhatsApp to ask where did my day go", "-> pc (a message"),
    ("remind me to check my screen time at 8 tonight", "reminder"), ("every day at 9 PM tell me where my day went", "schedule"),
    ("show my week", "week"), ("what did I do this week?", "week"), ("what did you do this week?", "deeds"), ("how long did I study this week?", "study"), ("show my week every Thursday at 8", "week"),
    ("every Friday at 6 check my Gmail", "schedule"), ("what's my week look like?", "quick_command calendar"), ("message Abbas on WhatsApp to show my week", "-> pc (a message"),
    ("send my reminders to my phone", "phone_alerts"), ("test my phone alerts", "phone_alerts"), ("remind me to turn on alerts on my phone at 8 tonight", "reminder"),
    ("message Abbas on WhatsApp to send alerts to my phone", "-> pc (a message"),
    ("what needs me?", "needs"), ("what needs me today?", "needs"), ("is anything waiting for me?", "needs"),
    ("where was I?", "setting up your windows: I don't have"), ("reopen what I had open yesterday", "setting up your windows: I don't have"), ("what was I working on last night?", "windows arrange_windows: I don't have"),
    ("forget what I had open", "windows arrange_windows: Forgotten"), ("stop keeping track of what I open", "windows arrange_windows: I've stopped"), ("remind me to pick up where I left off at 8 tonight", "reminder"),
    ("undo that", "deeds"), ("what did you do today?", "deeds"), ("undo the shutdown", "quick_command power"), ("undo", "quick_command press_keys"),
    ("message Abbas on WhatsApp what did you do today", "-> pc (a message"), ("what did we do in physics today?", "->"),
    ("share your memory with my Mac", "sharing: Which of these"), ("share what you know about me with my other computer", "sharing: Which of these"), ("is your memory shared?", "sharing: No"), ("stop sharing your memory", "sharing"),
    ("remind me to share your memory with my Mac at 8 tonight", "reminder"), ("message Abbas on WhatsApp to share your memory", "-> pc (a message"),
    ("tell me when my parcel arrives", "orders"), ("tell me when my Nike order is out for delivery", "orders"), ("stop watching for my parcels", "orders"), ("tell me when Ms Dina emails me", "quick_command email_alerts"),
    ("tell me when this drops below 50", "-> pc (a page to watch)"), ("tell me when tickets go on sale", "-> pc (a page to watch)"), ("tell me when to leave for padel at 6", "leave"), ("stop watching that page", "page_watch"),
    ("find me this cheaper", "deals: I'll see who has that"), ("where can I buy a PS5 the cheapest?", "deals"), ("is this discount real?", "deals"), ("tell me when this gets cheaper", "-> pc (a page to watch)"),
    ("remember this computer", "new_pc: I'll note down"), ("set this computer up like my old PC", "-> new_pc"), ("save my setup to a file", "new_pc"), ("what's left to set up on this computer?", "new_pc"),
    ("remember that my computer is slow", "note_added"), ("remind me to set up my new PC at 8 tonight", "reminder"), ("message Abbas on WhatsApp set up this computer", "-> pc (a message"), ("install all my apps on this computer", "-> new_pc"), ("forget this computer's setup", "->"),
    ("is this legit?", "-> scam_check"), ("is this email a scam?", "-> scam_check"), ("is example.com a scam?", "-> scam_check"), ("is this discount legit?", "deals"), ("how's the scam check going?", "scam_check"),
    ("how's the deal hunt going?", "deals"), ("remind me to find this cheaper at 8 tonight", "reminder"), ("message Abbas on WhatsApp to find me this cheaper", "-> pc (a message"),
    ("what are you watching?", "page_watch"), ("stop watching me", "gestures"), ("wake up Friday", "cast"), ("show my week on Fridays", "week"), ("remind me on Friday to call Omar", "reminder"), ("what do I have on Friday?", "quick_command calendar"),
    ("take notes on this lesson", "lesson"), ("note this down, zoos are cruel", "my_note"), ("only listen to me", "my_voice"), ("what habits have you noticed?", "habits"), ("draw supply and demand", "-> board"), ("explain osmosis", "-> chat"),
    ("I'm sharing my screen", "screen_share: "), ("screen share mode", "screen_share: "), ("share my clip with Omar", "clip: "), ("record my screen while I'm sharing it", "->"), ("share your memory with my other computer", "sharing"),
    ("clip that", "clip"), ("send that clip to Omar on Discord", "clip"), ("break down my last clip", "replay"), ("what did I do wrong in that clip", "replay"), ("make my highlight reel", "reel"), ("turn this week's clips into a montage", "reel"), ("send my highlight reel to Omar", "reel"), ("cancel my Netflix subscription", "orders"), ("I live near Rainbow Street", "leave"),
    ("record my screen for a minute", "recording"), ("record this window", "recording"), ("record Chrome", "recording"),
    ("record my screen with my voice", "recording"), ("record this window with my voice", "recording"),
    ("record just this part of the screen", "recording"), ("record my screen with Mac audio", "recording"),
    ("stop recording", "recording"), ("how long have you been recording?", "recording"),
    ("record this lesson", "lesson"), ("record the last minute", "clip"), ("stop recording games", "clip"),
    ("show me what was on my screen 10 minutes ago", "rewind: I haven't"), ("keep my screen", "rewind: I'll keep"), ("keep my screen on", "quick_command keep_awake"), ("remind me in 10 minutes what was on my screen", "reminder"),
    ("show me my screen 10 minutes ago", "rewind"), ("what was that number I saw earlier?", "rewind"), ("search my screen rewind for meadow", "rewind"),
    ("what did he just say?", "missed: I haven't"), ("catch what I miss", "missed: I'm keeping"), ("listen to this film", "missed: I'm keeping"), ("what did he say?", "->"), ("play it again", "->"), ("message Abbas on WhatsApp what did he just say", "-> pc (a message"),
    ("remind me to catch what I miss at 8 tonight", "reminder"), ("listen to my physics lesson", "lesson"),
    ("cite this page", "cite"), ("message Abbas on WhatsApp to cite this page", "-> pc (a message"), ("use APA for my citations", "cite"), ("how many words is this?", "word_count"), ("how many words are in the Quran?", "->"),
    ("how many words does a TOK essay need?", "->"), ("what do I need for school tomorrow?", "school_bag"),
    ("is everything working?", "trouble: Yes, sir. The internet is up"), ("is Claude down?", "trouble"), ("are you online?", "trouble"), ("is my internet down?", "quick_command pc_health"), ("what's wrong?", "->"),
    ("what's wrong with my PC?", "quick_command pc_health"), ("what's wrong with my essay?", "->"), ("is Claude Monet's house open?", "->"), ("message Abbas on WhatsApp are you online?", "-> pc (a message"), ("I need to bring my calculator for maths", "school_bag"), ("remind me to bring my calculator for maths at 8 tonight", "reminder"),
    ("remind me to pack my bag at 8 tonight", "reminder"), ("put my poster in my bag for tomorrow", "school_bag"), ("I need help for maths", "->"), ("message Abbas on WhatsApp what do I need for school tomorrow", "-> pc (a message"),
    ("remember that I need my calculator for maths", "school_bag"), ("what do I have at school tomorrow?", "->"), ("what's due tomorrow?", "->"),
    ("my passport runs out on 14 March 2031", "run_out: Your passport"), ("when does my visa expire?", "run_out: You haven't told me"), ("the trip form is due back on Thursday", "run_out: Your trip form"), ("what expires this year?", "run_out"),
    ("my game pass runs out tomorrow", "->"), ("how long is a passport valid?", "->"), ("remind me about my passport in 3 days", "->"),
    ("track my uni applications: UCL and Leeds", "trackers: I'm tracking"), ("track my parcels", "orders"), ("track my sleep", "->"), ("what are you tracking?", "page_watch"),
    ("remind me to track my uni applications at 8 tonight", "reminder"), ("message Abbas on WhatsApp how are my uni applications going", "-> pc (a message"), ("how are my IAs going?", "ia"),
    ("make me a grade calculator", "little_tool: I'm building"), ("build me a tool that splits a bill with a tip", "little_tool"), ("make me a spreadsheet to work out my grades", "make_file"), ("open the calculator", "quick_command open"),
    ("what tools do I have?", "little_tool: None yet"), ("remind me to make a grade calculator at 8 tonight", "reminder"), ("message Abbas on WhatsApp to make me a grade calculator", "-> pc (a message"),
    ("drop my needle", "needle: Which of your"), ("remind me to drop my needle at 8 tonight", "reminder"), ("play my gym playlist", "quick_command play_music"),
    ("stop giving me tips", "guide"), ("show me the guide", "guide"), ("what can you do about my slow PC?", "->"), ("what else do I have today?", "->"),
    ("clean up my downloads", "downloads"), ("tidy my downloads folder", "downloads"),
    ("keep versions of my essay", "versions"), ("keep versions of everything in my Physics folder", "versions"),
    ("how did my IA look yesterday?", "versions"), ("show me my essay from Monday", "file"),
    ("what changed since yesterday?", "->"), ("open the document from yesterday", "file"), ("what's changed in the world today?", "->"), ("put yesterday's version back", "versions"),
    ("delete the old versions of my essay", "versions"), ("stop keeping versions of my essay", "versions"),
    ("the version before this one", "versions"), ("remind me to keep versions of my essay at 8", "reminder"),
    ("are my IAs backed up?", "backups"), ("back up my files", "backups"), ("back up my essay", "backups"), ("stop backing up my essay", "backups"), ("is my physics IA backed up?", "backups"),
    ("keep my backups on my USB stick", "backups"), ("get back my essay from the backup", "backups"), ("I lost my phone", "phone"), ("I lost my keys", "->"), ("back up a bit", "->"), ("remind me to back up my files at 8", "reminder"),
    ("message Abbas on WhatsApp to back up my files", "-> pc (a message"), ("restore my last clip", "->"), ("bring yesterday's version back", "versions"), ("back up my pipelines", "->"),
    ("Compare the two open folders", "compare_folders"), ("What's missing from the USB stick?", "compare_folders"),
    ("Compare my Physics folder with the USB stick called Cedar", "compare_folders"), ("What's missing from my backup?", "backups"),
    ("What changed between these two?", "compare_documents"), ("compare my draft with the one the teacher sent back", "compare_documents"),
    ("compare contract A and contract B", "compare_documents"), ("How did my IA look yesterday?", "versions"),
    ("What's in my Downloads?", "file"),
    ("What did you hear?", "what_heard"), ("That's not what I said", "what_heard"), ("You misheard me", "what_heard"), ("What did you think I said?", "what_heard"),
    ("What did you just say?", "->"), ("What did you do today?", "deeds"), ("Forget what you heard", "->"),
    ("find the physics PDF in my downloads", "file"), ("open my downloads", "quick_command open"),
    ("try it another way", "->"), ("explain it another way", "->"), ("is there another way to school?", "->"),
    ("clean up my windows", "windows"), ("remind me to clean up my downloads at 8", "reminder"),
    ("wake me up like Tony Stark at 7", "reminder"), ("wake me up like in the films every weekday at 7", "schedule"), ("five more minutes", "->"), ("wake up Ultron", "cast"),
    ("message Abbas on WhatsApp to wake me up like Tony Stark at 7", "-> pc (a message"), ("play music like in the movies", "quick_command play_music"),
])
def test_who_takes_it(tmp_path, monkeypatch, said, whose):
    brain, _ = everything(tmp_path, monkeypatch)
    assert owner(brain, said).startswith(whose)


def test_a_score_during_chess_or_revision(tmp_path, monkeypatch):
    brain, _ = everything(tmp_path, monkeypatch)
    brain.chess.seconds = 0.05
    assert owner(brain, "play me at chess").startswith("chess")
    assert owner(brain, "what's the score?").startswith("chess")
    brain.quiz.questions, brain.quiz._until = [{"question": "Which way is north?"}], time.time() + 300
    assert owner(brain, "what's the score?").startswith("quiz")
    assert owner(brain, "what's my score?").startswith("quiz")


def test_only_asking_for_a_check_gets_one(tmp_path, monkeypatch):
    from test_quiz import q

    brain, _ = everything(tmp_path, monkeypatch)
    after_a_sum(brain)
    assert "42" in owner(brain, "Jarvis, are you sure?")
    assert not owner(brain, "Really?").startswith("recheck")
    assert owner(brain, "Ask the council whether I should change courses").startswith("-> council")
    brain.council._ask_first("Which courses?", "")
    assert owner(brain, "Are you sure?").startswith("-> council")
    brain.council.pause()
    brain.quiz.questions, brain.quiz._until = [q(1)], time.time() + 300
    assert owner(brain, "Is that really right?").startswith("-> quiz")


def test_what_did_i_miss_takes_the_rest_and_the_game_once(tmp_path, monkeypatch):
    from jarvis.away_news import News
    from jarvis.conversation import shown

    brain, _ = everything(tmp_path, monkeypatch)
    assert brain.instant("Welcome me back").details["local"] == "welcome_back"
    brain.welcome_back._more = [News("project", "Website")]
    brain.gaming.playing = "Darts"
    brain.gaming.hold("Your clip is ready.")
    reply = brain.instant("What did I miss?")
    assert reply.details["local"] == "welcome_back"
    assert "Website project answered" in shown(reply.spoken) and "Your clip is ready." in shown(reply.spoken)
    assert "Website" not in str(brain.history)
    second = brain.instant("What did I miss?")
    assert second.details["local"] == "gaming" and second.spoken.startswith("Nothing")


def test_screen_recording_controls_only_take_their_own_requests(tmp_path, monkeypatch):
    from jarvis.recording import Request, Take

    brain, _ = everything(tmp_path, monkeypatch)
    take = brain.recordings.take = Take(Request("window", None, False))
    take.count, take.seconds = 0, 72
    assert owner(brain, "pause").startswith("recording") and take.paused
    assert owner(brain, "how long have you been recording?").startswith("recording: Paused at a minute and 12 seconds")
    assert owner(brain, "pause the music").startswith("quick_command media") and take.paused
    assert owner(brain, "carry on").startswith("recording") and not take.paused
    assert owner(brain, "clip that").startswith("clip") and not take.stop.is_set()
    assert owner(brain, "stop recording").startswith("recording") and take.stop.is_set()


@pytest.mark.parametrize("said", ["read me the whole thing", "show me every word", "what time did he say?", "and the one before?", "both"])
def test_after_a_voice_message(tmp_path, monkeypatch, said):
    brain, _ = everything(tmp_path, monkeypatch)
    chats = brain.actions.messages.chats
    chats._on("Omar")
    chats.voices.remember("Omar")
    assert owner(brain, said).startswith("reading your WhatsApp")
    chats.voices.forget()


@pytest.mark.parametrize("said, whose", [
    ("explain supply and demand with a diagram", "-> debate"), ("I think that prices drop when supply goes up", "-> debate"), ("because parcels arrive late anyway", "-> debate"), ("clip that", "clip"),
    ("remind me to call Omar at 8 tonight", "reminder"), ("speak Arabic", "language"), ("wake up Friday", "cast"), ("let me think", "debate"), ("stop", "command: stop"),
])
def test_in_the_middle_of_a_debate(tmp_path, monkeypatch, said, whose):
    brain, _ = everything(tmp_path, monkeypatch)
    brain.debate.turns, brain.debate._last = [("Zoos are cruel", "Then who would save the oryx?")], time.time()
    brain.history.append(brain.debate.turns[0])
    assert owner(brain, said).startswith(whose)


def test_check_in_a_debate_belongs_to_the_debate(tmp_path, monkeypatch):
    brain, _ = everything(tmp_path, monkeypatch)
    brain.debate.turns, brain.debate._last = [("Trains are faster", "What about the stops?")], time.time()
    brain.history.append(brain.debate.turns[0])
    assert owner(brain, "Check that again").startswith("-> debate")


@pytest.mark.parametrize("said, whose", [
    ("pause", "reading: Paused"), ("skip", "reading"), ("go back a bit", "reading"), ("faster", "reading"), ("how much is left?", "reading: At the start"),
    ("where were we?", "reading"), ("pause the music", "quick_command media"), ("skip this song", "quick_command media"), ("turn it up", "quick_command volume"),
    ("how much memory do I have left?", "quick_command pc_health"), ("how much time do I have left for my physics IA?", "ia"), ("open my physics IA", "ia"),
    ("quiz me on my physics IA", "-> quiz"), ("what do my notes say about gas exchange?", "-> vault"), ("which note covers the binomial theorem?", "vault"),
    ("remind me to pack my bag tonight at 9", "reminder"), ("I'm going to Aqaba with Omar this weekend", "trip"), (f"what's the weather on {SOON}?", "instant_answer"),
    ("message Abbas on WhatsApp that my PC is slow", "a message"), ("play some Drake", "quick_command play_music"), ("game mode", "gaming"),
    ("help me get ready for my physics test", "-> quiz"), ("what am I weak at in chemistry?", "quiz"), ("how's my revision going?", "quiz"),
])
def test_who_takes_it_while_he_reads_aloud(tmp_path, monkeypatch, said, whose):
    brain, _ = everything(tmp_path, monkeypatch)
    assert owner(brain, "read this page to me").startswith("reading") and brain.aloud.on
    assert owner(brain, said).startswith(whose)


@pytest.mark.parametrize("talk", [
    # "Forget that" is about the last thing said, whoever took it.
    [("I'm going to Petra from Friday to Sunday", "trip"), ("forget that", "trip: Petra is off"), ("what trips do I have?", "trip: You haven't"),
     ("what do you know about me?", "memory: You play padel")],
    [("I'm going to Petra from Friday to Sunday", "trip"), ("play some Drake", "quick_command"), ("what trips do I have?", "trip: Petra")],
    [("message Abbas on WhatsApp that padel is at six", "a message"), ("forget that", "confirmation : "), ("what do you know about me?", "memory: You play padel")],
    # A yes is never for a message from before something else.
    [("message Abbas on WhatsApp that padel is at six", "a message"), ("I'm going to Petra from Friday to Sunday", "trip"), ("yes", "->")],
    [("why is my PC slow?", "quick_command"), ("message Abbas on WhatsApp that padel is at six", "a message"), ("yes", "confirmation : Sent to Abbas")],
    [("look into electric scooters", "research"), ("forget that", "research: Stopped looking into electric scooters"), ("how's the research going?", "research: I'm not")],
    [("look into electric scooters", "research"), ("play some Drake", "quick_command"), ("how's the research going?", "research: Still on"),
     ("I'm going to Petra from Friday to Sunday", "trip"), ("forget that", "trip: Petra is off"), ("how's the research going?", "research: Still on")],
    [("message Abbas on WhatsApp that padel is at six", "a message"), ("look into electric scooters", "research"), ("yes", "->")],
    [("start a study session for physics", "study"), ("study mode off", "windows arrange_windows: Session")],
    [("save this layout as physics", "windows"), ("open my physics IA", "ia"), ("quiz me on physics", "-> quiz"), ("physics layout", "setting up")],
    [("I'm going to Petra from Friday to Sunday", "trip"), ("I've finished my physics IA", "ia"), ("I've packed my charger", "trip"), ("how hot is my PC?", "quick_command pc_health")],
    [("remember that Ryan's number is 079 555 0100", "note_added"), ("message Ryan on WhatsApp that padel is at six", 'a message to someone: To Ryan on WhatsApp: "Padel is at six"')],
    # Reading aloud: a yes still reaches the message asked about since, and never one from before.
    [("read this page to me", "reading"), ("message Abbas on WhatsApp that padel is at six", "a message"), ("yes", "confirmation : Sent to Abbas")],
    [("message Abbas on WhatsApp that padel is at six", "a message"), ("read this page to me", "reading"), ("yes", "->")],
    # "And games?" is about the guide only straight after it.
    [("what can you do?", "guide"), ("and games?", "guide: For games"), ("play some Drake", "quick_command"), ("and games?", "->")],
    [("what can you do?", "guide"), ("read this page to me", "reading"), ("go back", "reading")],
    [("what can you do?", "guide"), ("message Abbas on WhatsApp that padel is at six", "a message"), ("yes", "confirmation : Sent to Abbas")],
    [("message Abbas on WhatsApp that padel is at six", "a message"), ("what can you do?", "guide"), ("yes", "->")],
    [("read this page to me", "reading"), ("pause", "reading: Paused"), (f"what's the weather on {SOON}?", "instant_answer"), ("carry on", "reading")],
])
def test_one_after_another(tmp_path, monkeypatch, talk):
    brain, did = everything(tmp_path, monkeypatch)
    for said, whose in talk:
        got = owner(brain, said)
        assert got.startswith(whose), said
    assert [c for c in did.calls if c[0] == "whatsapp"] == ([("whatsapp", "962791234567", "Padel is at six")] if talk[-1][0] == "yes" and "Sent" in talk[-1][1] else [])


def test_a_trip_called_off_is_not_learned(tmp_path, monkeypatch):
    brain, _ = everything(tmp_path, monkeypatch)
    before = list(brain.memory.waiting)
    owner(brain, "I'm going to Petra from Friday to Sunday")
    owner(brain, "cancel my trip to Petra")
    assert brain.memory.waiting == before


@pytest.mark.parametrize("said, whose", [
    ("cancel padel", "quick_command calendar_delete"), ("move padel to 8", "quick_command calendar_change"), ("push padel back an hour", "quick_command calendar_change"),
    ("when is padel?", "quick_command calendar_find"), ("when am I free tomorrow?", "quick_command calendar_free"), ("am I free tonight?", "quick_command calendar_free"),
    ("what do I have this week?", "quick_command calendar"), ("any emails from Ms Dina?", "quick_command email_search"), ("read the email from Abbas", "quick_command email_read"), ("read my latest email", "quick_command email_read"),
    ("scroll down", "quick_command press_keys"),
    ("when is my physics test?", "quick_command school"), ("what time do I finish school tomorrow?", "quick_command school"), ("empty the recycle bin", "quick_command recycle_bin"),
    ("remind me about school at 6", "reminder: I'll remind you about school at 6 PM"), ("open my economics IA", "ia"), ("what's 12 times 13", "instant_answer"),
    ("how many days until Christmas?", "instant_answer"), ("undo", "quick_command press_keys"), ("new tab", "quick_command press_keys"),
    ("move Chrome to my other screen", "windows"), ("cancel my study session", "study"), ("when is my physics IA due?", "ia"), ("make Spotify bigger", "->"),
    ("cancel the quiz", "->"), ("help me get ready for my physics test", "-> quiz"), ("when is GTA VI coming out?", "->"), ("cancel my order", "->")])
def test_who_takes_an_everyday_request(tmp_path, monkeypatch, said, whose):
    brain, _ = everything(tmp_path, monkeypatch)
    brain.actions.toddle.data()  # read already, as it is a minute after he starts
    assert owner(brain, said).startswith(whose)


@pytest.mark.parametrize("talk", [
    [("I'm going to Petra from Friday to Sunday", "trip"), ("cancel my trip to Petra", "trip"), ("cancel padel", "quick_command calendar_delete: Cancel Padel")],
    [("cancel padel", "quick_command"), ("yes", "confirmation : Padel")],
    [("cancel padel", "quick_command"), ("I'm going to Petra from Friday to Sunday", "trip"), ("yes", "->")],
    [("empty the recycle bin", "quick_command"), ("message Abbas on WhatsApp that padel is at six", "a message"), ("yes", "confirmation : Sent to Abbas")]])
def test_an_everyday_request_among_others(tmp_path, monkeypatch, talk):
    brain, did = everything(tmp_path, monkeypatch)
    for said, whose in talk:
        got = owner(brain, said)
        assert got.startswith(whose), said
    assert ("empty_recycle_bin",) not in did.calls


def test_how_a_subject_is_going_once_there_are_results(tmp_path, monkeypatch):
    brain, _ = everything(tmp_path, monkeypatch)
    brain.quiz.record.add({"subject": "Physics", "topic": "waves", "question": "What is a wave?"}, 0.0)
    for said in ("how am I doing in physics?", "what am I weak at in physics?", "what should I revise for physics?"):
        assert owner(brain, said).startswith("quiz"), said
    assert owner(brain, "quiz me on my weak spots").startswith("-> quiz")
    assert owner(brain, "how are my IAs going?").startswith("ia")


@pytest.mark.parametrize("talk", [
    # Away on a trip is not free, whatever the calendar says.
    [("I'm going to Petra from {3} to {5}", "trip"), ("am I free on {4}?", "quick_command calendar_free: Not really. You're in Petra then"),
     ("what am I doing on {4}?", "quick_command calendar: Nothing on your calendar on {4} the "), ("cancel Petra", "trip: Petra is off"),
     ("am I free on {4}?", "quick_command calendar_free: You're free")],
    [("move padel to 8", "quick_command calendar_change"), ("no, 9", "-> pc (changing")],
    [("move padel to 8", "quick_command calendar_change"), ("no", "confirmation : Very well")],
    [("look into electric scooters", "research"), ("how's it going?", "research: Still on")],
    [("research photosynthesis and quiz me on it", "-> pc (something to look into)")],
])
def test_mix_ups_of_the_third_batch(tmp_path, monkeypatch, talk):
    brain, _ = everything(tmp_path, monkeypatch)
    brain.trips.now = datetime.now  # the calendar's clock: with another, "Thursday" is a different one to each of them
    days = [f"{datetime.now() + timedelta(days=n):%A}" for n in range(6)]  # further off than what is on the calendar here
    for said, whose in talk:
        got = owner(brain, said.format(*days))
        assert got.startswith(whose.format(*days)), said
        assert not said.startswith("what am I doing") or "You're in Petra" in got


@pytest.mark.parametrize("said, whose", [
    ("use my humanizer skill on this", "skill"), ("make Ms Dina slides about elasticity", "skill"), ("run IA grader on my economics essay", "skill"), ("what skills can you use?", "skill"),
    ("humanize my history essay", "skill"), ("humanize my physics IA and grade it", "skill: Using your humanizer ultra and IA grader"), ("grade my economics IA", "skill"),
    ("let me teach you a skill", "teach_skill"), ("learn a new skill called flashcards: turn my notes into questions", "teach_skill"),
    ("when I say polish my essay, use my humanizer skill", "teach_skill"), ("build me a vault for Biology from my bio notes folder", "make_vault"),
    ("how's the skill going?", "skill"), ("ask Claude to use my fable mode skill to plan my week", "skill"), ("what can you do?", "guide"), ("what are your skills", "guide"),
    ("remind me to use my flashcards skill at 6", "reminder"), ("message Abbas on WhatsApp to use his skills", "-> pc (a message"), ("explain this", "->"), ("fix this", "->"),
    ("ask Claude to look into electric scooters", "research: Looking into electric scooters"), ("look into electric scooters with ChatGPT", "research: Research runs on Claude"),
    ("use ChatGPT from now on", "which_ai"), ("switch to ChatGPT", "quick_command switch_to"), ("open Claude", "-> pc"), ("are you using ChatGPT or Claude?", "which_ai"),
    ("how do I improve my speaking skills?", "->"), ("what's Claude's usage?", "->")])
def test_skills_and_naming_an_ai_among_the_rest(tmp_path, monkeypatch, said, whose):
    brain, _ = everything(tmp_path, monkeypatch)
    assert owner(brain, said).startswith(whose)


@pytest.mark.parametrize("said,whose", [
    ("use my Google Drive plugin to find my extended essay", "plugin"), ("ask ChatGPT to check my Gmail", "plugin"), ("what plugins can you use?", "plugin"), ("how's the plugin going?", "plugin"),
    ("ask ChatGPT to use my humanizer skill on this", "plugin"), ("use my humanizer skill on this", "skill"), ("open Gmail", "quick_command open"), ("ask ChatGPT what GitHub is", "->"),
    ("remind me to update my plugins at 6", "reminder"), ("what's on my calendar today", "quick_command calendar"), ("open Google Drive", "quick_command open"), ("make me a Minecraft plugin", "->")])
def test_plugins_among_the_rest(tmp_path, monkeypatch, said, whose):
    brain, _ = everything(tmp_path, monkeypatch)
    assert owner(brain, said).startswith(whose)


def test_the_report_is_read_and_not_the_page_in_front(tmp_path, monkeypatch):
    import test_research

    brain, _ = everything(tmp_path, monkeypatch)
    assert owner(brain, "read me the report").startswith("reading: Cell biology")
    brain.research.ask = test_research.Web()
    owner(brain, "look into electric scooters")
    for _ in range(100):
        if not brain.research.busy():
            break
        time.sleep(0.05)
    got = owner(brain, "read me the report")
    assert got.startswith("reading: ") and "Cell biology" not in got


def test_it_waits_while_he_is_being_answered_about_something_else(tmp_path, monkeypatch):
    """ "Shall I send it?", then "Shall I let it?": the yes would have sent the message."""
    b, _ = everything(tmp_path, monkeypatch)
    b.plugins = test_plugins.plugins(tmp_path / "real", test_plugins.FakeCodex(wants=test_plugins.SEND))
    said = []
    assert "Shall I send it?" in owner(b, "message Abbas on WhatsApp that padel is at six")
    monkeypatch.setattr(jmain, "_last_request", [time.time()])
    jmain._tell_jobs(b, jmain.NullBus(), lambda text, **kw: said.append(text))
    b.plugins.start("email Omar", (), b.plugins.apps()[0])
    assert test_plugins.until(lambda: b.plugins._permit()) and not said
    assert owner(b, "yes").startswith("confirmation : Sent to Abbas") and not b.plugins.claude.allowed
    b.plugins.tell()
    assert "Shall I let it?" in said[-1] and owner(b, "yes").startswith("plugin") and test_plugins.until(lambda: b.plugins.claude.allowed == [(True, "")])


@pytest.mark.parametrize("said, whose", [
    ("explain how a price ceiling works", "-> board"), ("draw the forces on a block on a slope", "-> board"), ("sketch the graph of y = x squared", "-> board"),
    ("why does a tariff cause welfare loss?", "-> board"), ("explain osmosis with a diagram", "-> board"), ("explain this graph", "-> screen"), ("explain this", "->"),
    ("quiz me on price ceilings", "-> quiz"), ("what do my notes say about price ceilings?", "-> vault"), ("read me my notes on tariffs", "reading"),
    ("remind me to draw a supply and demand diagram at 8 tonight", "reminder"), ("message Abbas on WhatsApp to draw the diagram", "-> pc (a message"),
    ("look into tariffs", "research"), ("note this down: draw the tax diagram again", "my_note"), ("draw it again", "->"), ("wipe the board", "->")])
def test_drawing_among_the_rest(tmp_path, monkeypatch, said, whose):
    brain, _ = everything(tmp_path, monkeypatch)
    assert owner(brain, said).startswith(whose) and (whose != "->" or "board" not in owner(brain, said))


def test_3d_and_the_globe_among_everything_else(tmp_path, monkeypatch):
    """Only what is about them is taken, and what is up is turned and closed with no model."""
    brain, _ = everything(tmp_path, monkeypatch)
    brain.solids.stage.window = lambda what: True
    for said, whose in [("show me how a jet engine works", "model_3d"), ("take it apart", "model_3d: There"), ("turn it left", "model_3d: There"), ("what does the turbine do?", "model_3d: On its way"), ("turn it up", "quick_command volume"),
                        ("what time is it?", ""), ("close the model", "model_3d: Gone"), ("how far is London?", "globe: London is"), ("and from Dubai?", "globe: London is"), ("zoom in", "globe: There"),
                        ("go back to yourself", "globe: There"), ("show me a hologram of a bicycle", "-> pc (something to show"), ("show me the news from Japan", "-> pc (something to show"),
                        ("show me how photosynthesis works", "-> board"), ("explain how a price ceiling works", "-> board"), ("show me how to turn on dark mode", "-> show_how"), ("how long does it take to get to London?", "")]:
        got = owner(brain, said)
        assert got.startswith(whose) and (got.startswith(("model_3d", "globe")) == whose.startswith(("model_3d", "globe"))), (said, got)


def test_the_workshop_among_everything_else(tmp_path, monkeypatch):
    """Only what is about a design is taken: "bigger" is its size while it is the last thing asked about, and "undo that" has the size before."""
    brain, _ = everything(tmp_path, monkeypatch)
    brain.workshop.stage = brain.stage
    if brain.stage:
        brain.stage.window = lambda what: True
    width = lambda: list(brain.workshop.designs.values())[-1]["versions"][list(brain.workshop.designs.values())[-1]["at"]]["design"]["sizes"][0]["value"]
    for said, whose in [("design me a poster about the water cycle", ""), ("make me a 3D model of a bicycle", "-> pc (something to show"), ("design me a phone stand", "design_3d: It holds a phone"), ("wider", "design_3d: It's 8.9"),
                        ("turn it around", "design_3d: There"), ("add a slot for a pen", "design_3d: On it"), ("turn it up", "quick_command volume"), ("make it bigger", ""), ("show me how a jet engine works", "model_3d"), ("take it apart", "model_3d: There"),
                        ("open my phone stand", "design_3d: Here it is"), ("print it", "design_3d: Saved"), ("what time is it?", ""), ("print my paper", ""), ("make the phone stand 10 cm wide", "design_3d: It's 10"), ("close it", "design_3d: Gone"),
                        ("remind me to design a phone stand at 8 tonight", "reminder"), ("message Abbas on WhatsApp to design me a mug", "-> pc (a message")]:
        got = owner(brain, said)
        assert got.startswith(whose) and got.startswith("design_3d") == whose.startswith("design_3d"), (said, got)
    assert width() == 100
    owner(brain, "make the phone stand 12 cm wide")
    assert width() == 120
    said = owner(brain, "undo that")
    assert width() == 100 and "phone stand" in said.lower(), said


def test_the_lab_among_everything_else(tmp_path, monkeypatch):
    """Only what is about an experiment is taken, and a bare "make it longer" or "undo that" only right after one."""
    brain, _ = everything(tmp_path, monkeypatch)
    brain.lab.stage = brain.stage
    if brain.stage:
        brain.stage.window = lambda what: True
    for said, whose in [("show me a beam with a weight on it", "physics_lab: It sags 19.6"), ("now double the weight", "physics_lab: The weight is 20"), ("make it wood", "physics_lab: It's wood"), ("undo that", "physics_lab: Back"), ("what are you assuming?", "physics_lab: The beam"),
                        ("turn it up", "quick_command volume"), ("what time is it?", ""), ("double the weight", "physics_lab: The weight is 40"), ("design me a phone stand", "design_3d: It holds"), ("wider", "design_3d: It's 8.9"), ("throw a ball", "physics_lab: It lands"),
                        ("what if it was on the moon?", "physics_lab: This is the Moon"), ("show me how a jet engine works", "model_3d"), ("take it apart", "model_3d: There"), ("how far is the moon?", ""), ("show me a pendulum", "physics_lab: One swing"),
                        ("close it", "physics_lab: Gone"), ("remind me to throw a ball at 8 tonight", "reminder"), ("make me a grade calculator", "little_tool")]:
        got = owner(brain, said)
        assert got.startswith(whose) and got.startswith("physics_lab") == whose.startswith("physics_lab"), (said, got)


def test_dream_worlds_among_everything_else(tmp_path, monkeypatch):
    """What is said while flying is about the world, and nothing else that is said with one up is."""
    brain, _ = everything(tmp_path, monkeypatch)
    brain.dreams.stage = brain.stage
    if brain.stage:
        brain.stage.window = lambda what: True
    for said, whose in [("take me to a glowing forest", "dream_world: A forest"), ("faster", "dream_world: Faster"), ("turn left", "dream_world: Left"), ("make it night", "dream_world: Lights"), ("undo that", "dream_world: Back"), ("where can I go?", "dream_world: There's"),
                        ("take me to the great mushroom", "dream_world: The oldest"), ("go up", "dream_world: Climbing"), ("let it snow", "dream_world: Here comes"), ("land here", "dream_world: You're on"), ("show me around", "dream_world: The oldest"),
                        ("turn it up", "quick_command volume"), ("what time is it?", ""), ("set a timer for ten minutes", ""), ("add milk to my shopping list", ""), ("turn right", "dream_world: Right"), ("add a dragon", "-> pc (something to show)"), ("build me a world where the mountains are glass", "-> pc (something to show)"),
                        ("show me a beam with a weight on it", "physics_lab"), ("make it wood", "physics_lab"), ("take me back to the glowing forest", "dream_world: "), ("close it", "dream_world: Back to the real one"), ("make me a grade calculator", "little_tool")]:
        got = owner(brain, said)
        assert got.startswith(whose) and got.startswith("dream_world") == whose.startswith("dream_world"), (said, got)


def test_what_is_new_in_1_2_0_side_by_side(tmp_path, monkeypatch):
    """The words that several of them listen for go to the one that is up, or was just talked of."""
    import test_rewind

    brain, _ = everything(tmp_path, monkeypatch)
    if not brain.palaces.stage:
        pytest.skip("no display here")
    brain.stage.window = lambda what: True
    brain.rewind = test_rewind.live()
    for said, whose in [("hold my place", "held_place: I'm holding"), ("guard my PC", "guard: I'll guard"), ("it's me", "guard: I've stopped"), ("back to work", "held_place: Your windows"), ("back to work", "->"),
                        ("take me to a glowing forest", "dream_world: A forest"), ("make it night", "dream_world"), ("undo that", "dream_world"), ("the next one", "dream_world"), ("show me around", "dream_world"), ("leave", "dream_world: Back to the real one"), ("leave", "->"),
                        ("show me what was on my screen 10 minutes ago", "rewind: Your screen"), ("next", "rewind"), ("a minute earlier", "rewind"), ("save this for later", "explain_later: Saved"), ("explain what I saved", "-> explain_later"),
                        ("walk me through my palace", "memory_palace"), ("next", "memory_palace"), ("show me around", "memory_palace"), ("close it", "memory_palace: Gone"), ("next", "quick_command media"),
                        ("hold my place", "held_place: I'm holding"), ("undo that", "deeds: Your windows are back"), ("finish this", "-> finish_this"), ("scan this", "scan"), ("sort my screenshots", "screenshots"),
                        ("hold my place", "held_place"), ("clean up my tabs", "tab_cleaner"), ("bring those tabs back", "tab_cleaner"), ("bring it all back", "held_place: Your windows"), ("clean up my windows", "windows"),
                        ("make this game run smoother", "game_tuner"), ("why is my game so slow", "quick_command pc_health"), ("make it faster", "->"), ("what's my frame rate", "game_tuner"),
                        ("add this mod to my game", "mods"), ("add Sodium to Minecraft", "mods"), ("install the shaders mod for Minecraft", "mods"), ("what mods do I have", "mods"), ("add milk to my shopping list", "->"), ("install OBS", "apps"), ("game mode on", "gaming"),
                        ("use my phone as a remote", "phone_remote"), ("stop the remote", "phone_remote"), ("remove the remote", "phone_remote"),
                        ("host a Minecraft server for us", "game_server"), ("no", "confirmation : Very well"), ("who's on the Minecraft server", "game_server"), ("back up the Minecraft world", "game_server")]:
        got = owner(brain, said)
        assert got.startswith(whose), (said, got)


def test_a_palace_among_everything_else(tmp_path, monkeypatch):
    """Walking through it, a bare "next" is the next thing; once it is shut that is Spotify's again. A test in it goes by the quiz."""
    brain, _ = everything(tmp_path, monkeypatch)
    if not brain.palaces.stage:
        pytest.skip("no display here")
    brain.palaces.stage.window = lambda what: True
    for said, whose in [("show me pictures of Buckingham Palace", "-> pc"), ("walk me through my palace", "memory_palace: How enzymes work"), ("next", "memory_palace"), ("what does this stand for?", "memory_palace"), ("turn it up", "quick_command volume"),
                        ("what time is it?", ""), ("go to the melting egg", "memory_palace: "), ("close it", "memory_palace: Gone"), ("next", "quick_command"), ("quiz me on enzymes", ""), ("make me a podcast on enzymes", "podcast"), ("make me a memory palace on bonding", "memory_palace")]:
        got = owner(brain, said)
        assert got.startswith(whose) and got.startswith("memory_palace") == whose.startswith("memory_palace"), (said, got)
        brain.palaces.at = max(0, brain.palaces.at)  # nobody speaks here, so nobody is led anywhere
    brain.quiz._clear()
    first = brain.instant("test me in my palace")
    assert first.board and brain.quiz.asking and first.details["local"] == "memory_palace"
    second = brain.instant("skip")
    assert second.board and second.details["local"] == "quiz" and brain.quiz.at == 1
    plan = types.SimpleNamespace(actions=[types.SimpleNamespace(tool="memory_palace")])  # and when it was a model that understood it
    brain.quiz._clear()
    said = brain.palaces.act("walk", "")
    assert brain._planned_walk(said, plan) and brain.palaces.walk is None
    assert brain._planned_walk(brain.palaces.act("test", ""), plan) and brain.palaces.testing() and brain._planned_walk("x", types.SimpleNamespace(actions=[])) is None


def test_the_sky_among_everything_else(tmp_path, monkeypatch):
    """The real sky is his only when it is asked about: his notes as stars, the globe and the 3D space station keep their own."""
    brain, _ = everything(tmp_path, monkeypatch)
    brain.heavens.stage.window = lambda what: True
    for said, whose in [("show me the stars", "display"), ("show me tonight's sky", "heavens: Here's the sky"), ("I'm facing south-east", "heavens: Facing south-east"), ("what's that bright star?", "heavens: That's Sirius"), ("turn it up", "quick_command volume"),
                        ("look left", "heavens"), ("what time is it?", ""), ("close the sky", "heavens: Gone"), ("when can I see the space station?", "heavens: I can't reach NASA"), ("show me the space station in 3D", "model_3d"), ("turn it left", "model_3d"),
                        ("where is Mars?", "heavens"), ("where is London?", "globe"), ("zoom in", "globe"), ("what's the weather tonight?", ""), ("play some Queen", "quick_command")]:
        got = owner(brain, said)
        assert got.startswith(whose) and (got.startswith("heavens") == whose.startswith("heavens")), (said, got)


def test_the_planes_among_everything_else(tmp_path, monkeypatch):
    """What flies over is his only when it is asked about, and what is up decides what "zoom in" is for."""
    brain, _ = everything(tmp_path, monkeypatch)
    brain.planes.stage.window = lambda what: True
    for said, whose in [("what plane is that?", "planes: That's probably"), ("where is it going?", "planes"), ("zoom in", "planes"), ("tell me about the Emirates one", "planes: Emirates 903"), ("the next one", "planes"), ("turn it up", "quick_command volume"),
                        ("play some Queen", "quick_command"), ("show me tonight's sky", "heavens: Here's the sky"), ("zoom in", "heavens"), ("what planets are up tonight?", "heavens"), ("show me the planes above me", "planes: There are 4"), ("what time is it?", ""), ("how far is London?", "globe"),
                        ("zoom in", "globe"), ("show me the air traffic", "planes"), ("close the planes", "planes: Gone"), ("zoom in", "")]:
        got = owner(brain, said)
        assert got.startswith(whose) and (got.startswith("planes") == whose.startswith("planes")), (said, got)


def test_pictures_among_everything_else(tmp_path, monkeypatch):
    """Asked for, talked through and put away with no model, and only what is about them is taken."""
    brain, _ = everything(tmp_path, monkeypatch)
    brain.pictures.stage.window = lambda what: True
    for said, whose in [("show me pictures of the Petra treasury", "-> pc (something to show"), ("what does an okapi look like?", "-> pc (something to show"), ("play the GTA VI trailer", "-> pc (something to show"),
                        ("show me my photos of Petra", "->"), ("explain osmosis with a diagram", "-> board"), ("play a video about osmosis on YouTube", "quick_command search_youtube")]:
        got = owner(brain, said)
        assert got.startswith(whose) and ("something to show" in got) == ("something" in whose), (said, got)
    d = brain.local_route("show me pictures of the Petra treasury")
    assert brain.answer("show me pictures of the Petra treasury", d).text == "Here are 6 pictures of the Petra treasury."
    for said, whose in [("the second one", "pictures: There"), ("next", "pictures: There"), ("what time is it?", ""), ("next", "quick_command media"), ("close the pictures", "pictures: Gone")]:
        got = owner(brain, said)
        assert got.startswith(whose) and (whose.startswith("pictures") or not got.startswith("pictures")), (said, got)


@pytest.mark.parametrize("talk", [
    [("build me a vault for biology", "make_vault: Copy your Biology files"), ("open my physics report", "file"), ("they're in", "make_vault: There's nothing new")],
    [("build me a vault", "make_vault: What is it for"), ("biology", "make_vault: Copy your Biology files")],
    [("build me a vault", "make_vault: What is it for"), ("play some Drake", "quick_command"), ("what song is next?", "quick_command spotify")],
    [("build me a vault for biology", "make_vault"), ("message Abbas on WhatsApp that padel is at six", "a message"), ("go ahead", "confirmation : Sent to Abbas")],
    [("open my physics vault", "-> pc"), ("what do my notes say about gas exchange?", "-> vault"), ("take notes on this physics lesson", "lesson")],
    [("message Abbas on WhatsApp to build me a vault for biology", "-> pc (a message"), ("remind me to build a vault for biology at 8 tonight", "reminder")]])
def test_making_a_vault_among_the_rest(tmp_path, monkeypatch, talk):
    brain, _ = everything(tmp_path, monkeypatch)
    for said, whose in talk:
        assert owner(brain, said).startswith(whose), (said, owner(brain, said))


def test_a_skill_taught_in_the_middle_of_everything(tmp_path, monkeypatch):
    """What the skill does may sound like any other request, and is still the answer."""
    brain, _ = everything(tmp_path, monkeypatch)
    assert owner(brain, "teach you a skill").startswith("teach_skill") and brain.noting()
    assert "What shall I call it" in owner(brain, "Open my notes and remind me of the three weakest topics, then quiz me")
    assert "Shall I keep it" in owner(brain, "weak spots") and not brain.noting()
    assert "remember that" in owner(brain, "yes")
    assert owner(brain, "use my weak spots skill on chemistry").startswith("skill: Using your weak spots skill")
    assert "forgotten" in owner(brain, "forget my weak spots skill")
    at = brain.skill_maker.folder / "weak-spots" / "SKILL.md"
    assert not at.exists()
    owner(brain, "undo that")
    assert at.exists() and "weakest topics" in at.read_text(encoding="utf-8")


@pytest.mark.parametrize("said, whose", [
    ("organise my desktop", "-> pc (a job on your files)"), ("tidy up this folder", "-> pc (a job on your files)"), ("make a folder called Petra on my desktop", "-> pc (a job on your files)"),
    ("move these photos to my Physics folder", "-> pc (a job on your files)"), ("delete these photos", "-> pc (a job on your files)"), ("rename these photos to Petra", "-> pc (a job on your files)"),
    ("turn on dark mode", "-> pc (a job on your files)"), ("make this photo my wallpaper", "-> pc (a job on your files)"),
    ("remove the background", "-> pc (a job on your files)"), ("mute this video", "-> pc (a job on your files)"),
    ("trim this to 10 seconds and make it vertical", "-> pc (a job on your files)"), ("join these two videos", "-> pc (a job on your files)"),
    ("make the background white", "-> pc (a job on your files)"), ("crop this photo to a square", "-> pc (a job on your files)"),
    ("be my wallpaper", "->"), ("clean up my Downloads", "downloads"), ("open my physics IA", "ia"), ("study mode", "setting up your windows"), ("game mode", "gaming"),
    ("put it on the speaker", "quick_command sound_output"), ("put this song in my gym playlist", "quick_command spotify"), ("cancel that", ""), ("note this down: bring the poster", "my_note")])
def test_who_moves_the_files(tmp_path, monkeypatch, said, whose):
    brain, _ = everything(tmp_path, monkeypatch)
    took = owner(brain, said)
    assert took.startswith(whose) and (whose != "->" or "files" not in took), took


def test_a_mission_among_everything_else(tmp_path, monkeypatch):
    """Planning a trip is a mission; a trip they tell of, a day, a route and the packing keep their own. What is said about the board is only taken while it is up."""
    brain, _ = everything(tmp_path, monkeypatch)
    m = brain.missions
    assert m and m.stage is brain.stage
    show = lambda said: owner(brain, said)
    for said, whose in [("plan my Aqaba trip", "-> pc (something to show"), ("plan a trip to Petra for Friday to Sunday and make me a packing list", "trip"), ("I'm going to Petra from Friday to Sunday", "trip"),
                        ("mission mode", "mission: There's no mission yet"), ("how much is left?", ""), ("show me day two", ""), ("zoom in on the fort", "")]:
        got = show(said)
        assert got.startswith(whose) and got.startswith("mission") == whose.startswith("mission"), (said, got)
    one = m._new("plan my Aqaba trip")
    one.update(name="Weekend in Aqaba", state="done", start="2026-12-25", end="2026-12-26", limit=200, currency="JOD", places=[{"name": "Aqaba", "lat": 29.53, "lon": 35.0, "note": ""}, {"name": "Aqaba Fort", "lat": 29.52, "lon": 35.0, "note": ""}],
               timeline=[{"day": "2026-12-25", "at": "09:00", "what": "Drive down", "place": "", "sure": True}], costs=[{"what": "Hotel", "amount": 90, "source": "x"}], jobs=[{"what": "Look", "state": "done", "note": ""}])
    m.missions.append(one)
    for said, whose in [("show me the mission", "mission: Weekend"), ("zoom in on the fort", "mission: Aqaba Fort"), ("zoom in", "mission: There"), ("show me day one", "mission: "), ("how much is left?", "mission: 90 dinars"), ("raise the budget to 300", "mission: The budget is 300"),
                        ("what's the weather tonight?", ""), ("turn it up", ""), ("what's next?", ""), ("set a timer for ten minutes", ""), ("how far is London?", "globe: London is"), ("zoom in", "globe: There"), ("go back to yourself", "globe: There"),
                        ("zoom in", "mission: There"), ("add snorkelling to the mission", "-> pc (something to show"), ("close the mission", "mission: Closed"), ("show me day one", "")]:
        got = show(said)
        assert got.startswith(whose) and got.startswith("mission") == whose.startswith("mission"), (said, got)


@pytest.mark.parametrize("said, whose", [
    ("what do I need to know before I see Omar?", "someone you know"), ("when is Omar's birthday?", "someone you know"), ("whose birthday is next?", "someone you know"),
    ("what do I need to know before my physics test?", ""), ("remind me it's Omar's birthday on Friday", ""),
    ("message Omar on WhatsApp happy birthday", "-> pc (a message"), ("who do I owe a reply?", "")])
def test_someone_among_the_rest(tmp_path, monkeypatch, said, whose):
    brain, _ = everything(tmp_path, monkeypatch)
    took = owner(brain, said)
    assert took.startswith(whose) and (whose or "someone you know" not in took), took


def test_putting_the_computer_right_among_everything_else(tmp_path, monkeypatch):
    """What doesn't work is his to put right, whatever else has "printer", "sound" or a name in it. The questions keep their own."""
    brain, _ = everything(tmp_path, monkeypatch)
    side = brain.actions.repairs.side
    side.vol[1] = True
    for said, whose in [("my printer won't work", "fix_pc: Nothing looks wrong with HP Envy"), ("no", ""), ("I have no sound", "fix_pc: This computer's sound is muted"), ("yes", ""), ("no, still not working", "fix_pc"), ("it still doesn't work", "fix_pc"),
                        ("what else can we try?", "fix_pc"), ("nobody can hear me on Discord", "fix_pc"), ("Spotify won't open", "fix_pc"), ("my wifi keeps dropping", "fix_pc"), ("yes, that fixed it", "fix_pc: Good"), ("my second monitor isn't showing up", "fix_pc"), ("fix my PC", "fix_pc: Gladly"),
                        ("the mouse", "fix_pc"), ("done", "fix_pc"), ("yes", "fix_pc: Good"),
                        ("why is my PC slow?", "quick_command pc_health"), ("fix my grammar", "-> "), ("turn it up", "quick_command volume"), ("mute my mic", ""), ("my essay is broken", "-> "), ("what time is it?", "")]:
        got = owner(brain, said)
        assert got.startswith(whose) and (whose or not got.startswith("fix_pc")), (said, got)


def test_one_whatsapp_among_the_rest(tmp_path, monkeypatch):
    from together import WHATSAPP_LAST
    brain, _ = everything(tmp_path, monkeypatch)
    for said, whose in WHATSAPP_LAST:
        assert owner(brain, said).startswith(whose), said


@pytest.mark.parametrize("said,whose", DURING_WORD_REVIEW)
def test_a_request_during_a_word_review(tmp_path, monkeypatch, said, whose):
    brain, _ = everything(tmp_path, monkeypatch)
    assert owner(brain, "Go through my teacher's comments").startswith("teacher_comments:")
    assert brain.teacher_comments.asking()
    assert owner(brain, said).startswith(whose + ":")
    assert bool(brain.teacher_comments.asking()) == (whose == "teacher_comments")
    assert not brain.teacher_comments.history  # no tracked change on a request alone


@pytest.mark.parametrize("said, whose", [
    ("That didn't work, try another way", "-> pc (another way)"),
    ("Explain it another way", "->"),
    ("Is there another way to school?", "->"),
    ("Remind me to try another way at 8 tonight", "reminder"),
    ("Message Zilo on WhatsApp that didn't work, try another way", "a message"),
    ("Read this page to me", "reading"),
    ("Undo that", "deeds"),
])
def test_which_words_belong_to_another_way(tmp_path, monkeypatch, said, whose):
    from together import after_failed_open

    brain, did = everything(tmp_path, monkeypatch)
    got = after_failed_open(brain, said)
    assert got.startswith(whose)
    if "another way" not in whose:
        assert "(another way)" not in got
    assert not [c for c in did.calls if c[0] == "whatsapp"]


@pytest.mark.parametrize("said,expected", [
    ("find a time for padel with Omar and Sara", "a time for everyone"),
    ("Plan my trip to Aqaba with Mum and Dad in January for two nights", "friend_plan"),
    ("Start a geography group project with Omar and Sara, due 20 November", "group_projects"),
    ("split the bill between me and Omar", "bills: \ue000How much"),
    ("split the bill between me and Omar", "->"),
])
def test_other_requests_while_waiting_for_group_answers(tmp_path, monkeypatch, said, expected):
    from test_messages import chat

    brain, _ = everything(tmp_path, monkeypatch)
    app = brain.actions.messages.whatsapp
    app.chats.extend(chat(n, "Old", at="10:00") for n in ("Mum", "Dad"))
    assert "Shall I send" in owner(brain, "Ask Mum and Dad: pizza or burgers?")
    assert "Sent to" in owner(brain, "yes")
    assert brain.actions.group_questions.waiting()
    if expected == "->":  # The original fallback when the newer bill splitter is off.
        brain.bills = brain.actions.bills = None
    assert owner(brain, said).startswith(expected)
    assert brain.actions.group_questions.waiting()


def test_check_before_and_after_a_message(tmp_path, monkeypatch):
    from jarvis.conversation import shown

    brain, _ = everything(tmp_path, monkeypatch)
    owner(brain, "message Abbas on WhatsApp that practice is at six")
    pending = brain.actions.pending
    assert pending and shown(brain.instant("Are you sure?").text) == shown(pending.question)
    assert brain.actions.pending is pending and not pending.parked
    assert owner(brain, "yes").startswith("confirmation : Sent to Abbas")
    recorded = len(brain.deeds.items)
    assert shown(brain.instant("Is that really right?").text) == "My record says I sent Abbas Hourani a message on WhatsApp."
    assert len(brain.deeds.items) == recorded


@pytest.mark.parametrize("start", ["Send a voice message", "Send Mum a voice message"])
@pytest.mark.parametrize("next_request,feature,people", [
    ("Send this file to Dad", "whatsapp_file", ["Dad"]),
    ("Ask Mum and Dad who can come on Friday", "ask_group", ["Mum", "Dad"]),
])
def test_switch_from_recording_to_another_send(tmp_path, monkeypatch, start, next_request, feature, people):
    brain, calls, mic = outgoing_whatsapp(tmp_path, monkeypatch)
    assert owner(brain, start).startswith("send_voice")
    old = brain.actions.pending
    stale = old.answer("yes") if old.leaving else None
    assert owner(brain, next_request).startswith(feature)
    assert brain.voice_sender.data is None and not brain.voice_sender.folder.exists()
    pending = brain.actions.pending
    assert pending is not old and pending.leaving and not pending.allow
    assert owner(brain, "Are you sure?").startswith("recheck")
    assert brain.actions.pending is pending and not pending.parked
    if stale:
        assert "expired" in stale()
    assert not mic.sent and not [c for c in calls if c[0] == "whatsapp"]
    owner(brain, "yes")
    assert [c[1] for c in calls if c[0] == "whatsapp"] == people and not mic.sent


def test_unkept_group_readback_is_live_only(tmp_path, monkeypatch):
    from jarvis.hud import EventBus
    from test_abilities import Speaker

    brain, _, _ = outgoing_whatsapp(tmp_path, monkeypatch)
    bus, speaker = EventBus(), Speaker()
    owner(brain, "Ask Mum and Dad: tea or lemonade?")
    entry = jmain.respond(brain, speaker, "Are you sure?", bus, source="typed")
    assert "lemonade" in str(speaker.said)
    assert "lemonade" not in str((entry, bus.log))
    assert brain.actions.awaiting()


def test_lab_readings_stay_out_of_replay_and_speech_correction(tmp_path, monkeypatch):
    from jarvis.hud import EventBus
    from test_abilities import Speaker

    brain, _ = everything(tmp_path, monkeypatch)
    bus, speaker = EventBus(), Speaker()
    for text in ("Here are my readings", "L (m), T (s)", "1.237, 2.41"):
        entry = jmain.respond(brain, speaker, text, bus, source="typed")
        assert entry["local"] == "lab_results"
    assert "1.237" in str(speaker.said)
    assert "1.237" not in str((entry, bus.log, brain.what_heard.last, brain.history, brain.stage.about()))


@pytest.mark.parametrize("kind,key", [
    ("spending", "spending"), ("went_wrong", "went_wrong"), ("video-captions", "video-captions"),
    ("voice", "video-captions"), ("lab_results", "lab_results"), ("newsletters", "unsubscribe"),
    ("note", "group_answers"),
])
def test_private_cards_stay_off_the_wallpaper(kind, key):
    from jarvis.hud import EventBus

    bus = EventBus()
    wall, display = bus.subscribe(behind=True), bus.subscribe()
    card = dict(kind=kind, key=key, text="Private example", private=True)
    bus.publish("stage", card=card)
    assert display.get_nowait()["card"] == card
    assert wall.get_nowait()["card"] is None


def test_caption_notice_waits_for_a_send_and_cannot_offer_a_reminder(tmp_path, monkeypatch):
    import threading
    from jarvis.background import Background
    from jarvis.hud import EventBus

    brain, calls, mic = outgoing_whatsapp(tmp_path, monkeypatch)
    notes, captions = brain.recording_notes, brain.video_captions
    desk = types.SimpleNamespace(recording_notes=notes, video_captions=captions, actions=brain.actions,
                                 stage=brain.stage, history=[], gaming=None)
    monkeypatch.setattr(Background, "watch", lambda self: None)
    monkeypatch.setattr(jmain, "_offered", threading.Event())
    notices = []
    jmain._tell_jobs(desk, EventBus(), lambda text, **kw: notices.append((text, kw)) or True)
    assert "Shall I send" in owner(brain, "Send Mum a voice message")
    pending = brain.actions.pending
    assert notes.hold() and captions.hold()
    assert owner(brain, "Are you sure?").startswith("recheck") and brain.actions.pending is pending
    owner(brain, "no")
    assert not notes.hold() and not captions.hold()
    captions.announce("Your captions are ready.")
    assert len(notices) == 1 and notices[0][1]["here"]
    assert not jmain._offered.is_set() and not brain.actions.awaiting()
    assert not mic.sent and not [c for c in calls if c[0] == "whatsapp"]


@pytest.mark.parametrize("request_text", OTHER_REQUESTS)
def test_a_reminder_or_message_about_another_feature(tmp_path, monkeypatch, request_text):
    b, _ = everything(tmp_path, monkeypatch)
    for phrase, expected in ((f"Remind me to {request_text} at 8 tonight", "reminder"),
                             (f"Message Nila on WhatsApp to {request_text}", "-> pc (a message")):
        got = owner(b, phrase)
        assert got.startswith(expected), (phrase, got)
        assert not b.actions.awaiting()


def test_gmail_alert_waits_for_a_saved_text_question(tmp_path, monkeypatch):
    from test_reusable_texts import Desk
    from jarvis.reusable_texts import Texts
    from jarvis.conversation import shown

    b, _ = everything(tmp_path, monkeypatch)
    desk = Desk()
    desk.selected = "Meet at [place]."
    b.reusable_texts = Texts(tmp_path / "texts.json", b.actions, desk)
    alerts = b.actions.mail_alerts
    alerts.run = lambda: None
    b.actions.messages.chats.alerts = None
    bus = types.SimpleNamespace(state="standby", muted={})
    monkeypatch.setattr(jmain, "_last_request", [time.time()])
    jmain._watch_messages(b, None, bus, lambda *a, **k: None)
    alerts._waiting.append(dict(id="a", sender="Nila Vale", gmail="lin@example.test", address="nila@example.test", subject="yes"))
    assert "place open" in shown(owner(b, "Save this as my directions"))
    waiting = b.actions.pending
    assert waiting and not alerts.due() and b.actions.pending is waiting
    assert owner(b, "no").startswith("reusable_texts")
    assert not b.actions.awaiting()
    assert [m["id"] for m in alerts.due()] == ["a"]
    assert not alerts.due() and not desk.pasted


def test_doubt_in_the_seconds_before_it_goes_stops_it():
    from jarvis.actions.yes_no import pending_readback

    undone = []
    runner = types.SimpleNamespace(last_moment=types.SimpleNamespace(on=True, undo=lambda: undone.append(1) or True), pending=None)
    assert pending_readback(runner) == "Stopping it." and undone


def test_a_quick_box_question_is_not_read_back_elsewhere(tmp_path, monkeypatch):
    brain, _ = everything(tmp_path, monkeypatch)
    owner(brain, "message Abbas on WhatsApp that practice is at six")
    brain.actions.pending.quick_id = "a" * 32
    assert "practice" not in brain.instant("Are you sure?").text


def test_names_said_or_written_another_way():
    from jarvis.messages import pick_person
    from jarvis.right_name import RightNames, check_names

    names = ["Omar Haddad", "Omar Khalil"]
    assert [pick_person(t, names) for t in ("to Haddad", "Haddad, thanks", "Mr Haddad", "Khalil please", "the second one")] == [0, 0, 0, 1, 1]
    assert pick_person("tell Haddad I'm late", names) is None
    check_names(["\u200fعمر\u200f"])  # as WhatsApp writes many Arabic names
    kept = RightNames()
    kept.mean("Omar", "Omar Haddad")
    people = [["o@example.test", "Haddad, Omar"], ["k@example.test", "Omar Khalil"]]
    assert kept.best("email", "Omar", people) == 0
    kept.mean("Omar", "Omar Haddad")
    assert kept.best("email", "Omar", [*people, ["x@example.test", "Omar Haddad"]]) is None  # two fit: he asks


@pytest.mark.parametrize("request_text", ["What still works?", "What are you keeping for later?", "Set this out properly"])
def test_a_different_request_cannot_leave_an_old_yes_live(tmp_path, monkeypatch, request_text):
    b, _ = everything(tmp_path, monkeypatch)
    sent = []
    b.actions._ask("Shall I send it?", lambda: sent.append(True), sending=True)
    waiting = b.actions.pending
    assert owner(b, request_text).startswith(("offline_later:", "essay:"))
    assert b.actions.pending is not waiting or waiting.parked
    b.instant("yes")
    assert not sent


def test_reconnection_waits_for_a_pdf_choice_and_ignores_its_yes(tmp_path, monkeypatch):
    from test_file_jobs import say
    from together import selected_pdf, without_internet

    b, _ = everything(tmp_path, monkeypatch)
    selected_pdf(b)
    without_internet(b, kept=True)
    later = b.offline_later
    done = []
    later.do = done.append
    assert "just page 3" in say(b, "Take page 3 out of this PDF")
    waiting = b.actions.pending
    b.services.offline_since = 0
    later.step()
    assert not done and b.actions.pending is waiting and waiting
    assert "just page 3" in say(b, "yes")
    assert not b.file_jobs.made
    later.step()
    assert not done and b.actions.awaiting()
    say(b, "no")
    later.step()
    assert done == ["Explain why the moon has phases"] and not b.file_jobs.made


@pytest.mark.parametrize("only", ["chatgpt", "claude"])
def test_downloaded_whatsapp_names_are_shown_but_never_kept(tmp_path, monkeypatch, only):
    from jarvis.conversation import hidden, shown
    from together import incoming_document
    from test_whatsapp_files import ask

    brain, filename = incoming_document(tmp_path, monkeypatch, only)
    result = ask(brain.actions, "", to="Mina Dawn")
    assert filename in shown(result)
    assert filename not in hidden(result) and filename not in str(brain.actions.trace)


def test_moving_work_leaves_single_items_and_conversation_alone(tmp_path, monkeypatch):
    brain, _ = everything(tmp_path, monkeypatch)
    for request, wanted in (
        ("move what I'm doing to my Mac", "move_to_other"),
        ("carry on on my Mac", "move_to_other"),
        ("bring back what I had open on the Mac", "move_to_other"),
        ("send this file to my Mac", "other_computer"),
        ("open this on my Mac", "other_computer"),
        ("come to my iPad", "follow"),
        ("continue our conversation on my Mac", "follow"),
        ("come to my iPhone", "follow"),
        ("note this down: move what I'm doing to my Mac", "my_note"),
    ):
        took = owner(brain, request)
        assert took.startswith(wanted + ":"), (request, took)
