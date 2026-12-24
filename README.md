# Jarvis (voice, on your ChatGPT and Claude plans)

A voice assistant for Windows that you talk to ("Hey Jarvis..."). Each request is sent to
the ChatGPT model that suits it: a fast model for chat, a stronger one for writing and
code, and the top reasoning model for hard problems. It runs on your **ChatGPT
subscription through OpenAI's official Codex CLI**, so there is **no OpenAI API key** and
no extra bill. If you also have a Claude plan, he uses **Claude** too and picks between them
(see [ChatGPT and Claude together](#chatgpt-and-claude-together)). The voice parts (wake word, speech-to-text, text-to-speech) run locally and
are free.

```
 mic ─► "Hey Jarvis" ─► record ─► Whisper (local) ─► router ─► codex app-server ───► Kokoro voice (local)
        openWakeWord               faster-whisper    GPT-6 Luna   (your ChatGPT plan)
```

## Install him

This needs no Git, no Python and no administrator. You need a computer with a microphone and speakers, about 5 GB of space, and
**your own ChatGPT or Claude account**: one is enough. Claude needs a paid plan. With a free ChatGPT account he works, with simpler answers.

**Windows 10 or 11**

1. Download `Jarvis-Setup.exe` from the [releases page](../../releases/latest) and open it.
2. Windows doesn't know who made it, so it may say **"Windows protected your PC"**. Press **More info**, then **Run anyway**.
3. Press Install. It fetches what he is made of, about 250 MB, and his voice and hearing (600 MB) follow while he shows you round. With an NVIDIA graphics card it asks whether to use it (2 GB more).

**Mac (macOS 13 or newer)**

1. Open Terminal: press Command Space, type Terminal, press Return.
2. Copy the one line for Macs from the [releases page](../../releases/latest), paste it there and press Return.

Or download `Jarvis-Mac.zip`, open it, and open `Install Jarvis`. macOS blocks that the first time: choose Done, then press
**Open Anyway** in System Settings, Privacy & Security, and open it again. The line in Terminal avoids this.

**The first time he opens** he leads you through it, by voice and on the screen. He asks your name, opens each sign-in page himself
(ChatGPT or Claude, then what you tick: email, WhatsApp, Spotify and so on), notices when you are signed in and goes on to the next.
A bar shows how far you are, and what is still downloading. Close it halfway and it carries on there the next time. You can leave
out anything but ChatGPT or Claude, and what you leave out he doesn't offer. Say "**run your setup**" to change it later. You sign
in on each maker's own page, and he never sees a password.

- **Updating:** say "**update yourself**". He takes finished releases only, and what is yours stays: settings, notes, vaults, routines.
- **Your own settings** are in `settings.yaml` in his folder (`%LOCALAPPDATA%\Jarvis`, or `Jarvis` in your home folder on a Mac). It
  is laid out like `config.yaml`, which explains every setting, and wins over it.
- **Your own routines:** teach him one ("when I say movie night, ..."), then "**share my movie night routine**" puts a file in Downloads for a friend.
  They say "**add the routine in my Downloads**". He says what it does, step by step, and asks before he adds it.
- **Removing him:** Windows Settings, Apps, Installed apps, Jarvis, Uninstall. On a Mac, open `Remove Jarvis` in his folder. Your vaults, notes and
  routines move to "From Jarvis" in your Documents, unless you say to delete them.

The rest of this page has everything he can do. [Setup](#setup-about-10-minutes) below is for running him from the code instead.

## What you need

- Windows 10 or 11, or a Mac (see [On a Mac](#on-a-mac)), with a microphone and speakers
- A ChatGPT plan. **Plus or higher is strongly recommended**: Free and Go only get the small
  GPT-6 Luna model with light limits, so every `model:` in `config.yaml` would have to be `gpt-6-luna`.
- [Python 3.12 or newer](https://www.python.org/downloads/) (tick "Add Python to PATH")
- [Node.js LTS](https://nodejs.org/) (needed to install the Codex CLI)

## Setup (about 10 minutes)

Open **PowerShell** and run:

```powershell
# 1. Install the Codex CLI and sign in with your ChatGPT account
npm install -g @openai/codex
codex login          # choose "Sign in with ChatGPT"; a browser window opens

# 2. Check which models your plan gives you
codex debug models

# 3. Get Jarvis
git clone https://github.com/AlDabbas908/jarvis-assistant
cd jarvis-assistant
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

If PowerShell refuses to run `Activate.ps1`, run
`Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` once and try again.

Optional, to add Claude: [install Claude Code](https://code.claude.com/docs/en/setup), run `claude`
once and sign in with your own Claude plan. Jarvis finds it the next time he starts.

## On a Mac

Open `install_mac.command` in the folder you downloaded, or paste its path into Terminal. It puts Jarvis in `~/Jarvis` and adds
a Jarvis app to your own Applications folder. It asks you to sign in to GitHub, ChatGPT and Claude if you aren't, then macOS
asks about the microphone, Accessibility, Screen Recording, your calendar and other apps. After that, quit Terminal, press
Command Space, type "Jarvis" and press Return.

What is different there:

- **Shortcuts** you name are taken as the Mac's: "press Ctrl C" presses Command C.
- **The calendar** is the one in the Calendar app, with whatever accounts it has.
- **Spotify** plays, pauses, skips, shuffles and changes its own volume. A song asked for by name goes through Spotify's search box.
- **Email** is Outlook on the web, for a school or work account, read in Jarvis's own Chrome with no window showing. Say
  "sign in to Outlook" once and type your password in the window that opens. He can check, search, read, write and reply, save
  what's attached, and speak up about an email. He can't delete one, because Outlook on the web would delete the whole conversation.
- **Discord** has to be open and signed in. **Liking songs, playlists and the queue** work through Spotify's own window.
- **Not on a Mac**, and he says so: the hologram moving to the music. MacLock is for Windows.
- "Update yourself" works the same way.

The Mac code is in `jarvis/mac`. `python tests/live_mac.py` tries it on a real Mac without changing anything.

## His icon and his own window

```powershell
python -m jarvis.app_icon            # put him on the desktop and in the Start menu, or in Applications on a Mac
python -m jarvis.app_icon --remove   # take that away again
```

He opens filling the screen. To leave that, press Escape (once he has nothing else to stop) or F11, click "Leave full screen", or say
"leave full screen" or "go back to a window". "Fill the screen" puts it back. With another window in front, "go full screen" is about that
window. He never comes up over a game, a film or a presentation: his window opens minimised when it is over. `hud.fullscreen: false` in
`config.yaml` has him open in a window.

- **On Windows** his window is Edge's or Chrome's, in a browser of its own (`workspace/window`), so it has his icon in the taskbar and
  "close Edge" leaves it alone. To keep him in the taskbar, right-click his icon there and choose Pin. The black window he runs in starts minimised.
- **On a Mac** Jarvis.app is a small app of his own, built on your Mac (`jarvis/mac/app/Jarvis.swift`) with Apple's command line tools.
  Without those, the icon only starts him and his window is Chrome's. He runs in Terminal either way, which is what macOS gives the permissions to.
  There, Control Command F takes the place of F11.

An icon from before starts using this by itself the next time he starts. The artwork is made by `tools/icon.py`.

## Run it

```powershell
python -m jarvis                 # say "Hey Jarvis", wait for "Yes?", then speak
python -m jarvis --mode push_to_talk   # press Enter, then speak
python -m jarvis --mode text     # type instead of talking (good for a first test)
python -m jarvis --route-only "write a python script that renames my photos"
```

Or double-click `run_jarvis.bat`. Its window closes when he shuts down. If he stopped because of an error it stays open, and
the reason is in `logs/` too.

The first voice run downloads the Whisper speech model (about 500 MB for `small.en`), the
"Hey Jarvis" wake word and the Kokoro voice (about 90 MB on a CPU, 310 MB with a GPU). After that it all works offline except the
ChatGPT calls. Say "goodbye" or press Ctrl+C to stop.

## Voice

- **Kokoro voice.** Jarvis speaks with Kokoro-82M, an open-source (Apache 2.0) voice model,
  in the British male voice `bm_george`, a touch faster than normal (`voice.speech_speed: 1.15`).
  Hear the other British voices with `python -m jarvis.voice_out --compare` and set
  `voice.kokoro_voice`. On a weak CPU, `voice.tts_engine: piper` is quicker but more robotic.
- **Starts talking at once.** Replies are spoken sentence by sentence: the next sentence is
  made while the current one plays, so Jarvis starts after the first sentence, not the whole answer.
- **Normal conversation.** You only say "Hey Jarvis" once. After each reply he keeps
  listening for a follow-up for 20 seconds (`voice.conversation_seconds`), then goes back
  to standby. Say "that's all" to end the conversation sooner. You can also ask in one breath:
  "Hey Jarvis, what's the time?"
- **Just his name works too.** "Jarvis", "yo Jarvis", "what's up Jarvis" or "Jarvis, what's the time?". His name has to
  come first, or right after a greeting, so "I was telling Omar about Jarvis" and "Jarvis is really cool" are left alone.
  For this he turns the first second and a half of what anyone near him says into text, on your computer, and forgets it:
  nothing is saved or sent. During a game that has the graphics card, and while he talks over loud music, it takes
  "Hey Jarvis". Set `voice.wake_on_name: false` to go back to that alone.
- **He knows your voice.** After about ten requests that begin with his name, he tells you he knows your voice, and from then on
  leaves other people, videos and the television alone. There is nothing to set up; each computer learns by itself.
  - If he turns someone away by name he says so, at most every ten minutes. If it was you, say "it's me": he does what you asked and
    knows that voice too for two days (a cold), or for good if it is needed twice (a new microphone).
  - "Listen to everyone", "let my friend talk to you" (an hour), "only listen to me", "do you know my voice?", "forget my voice".
    `my_voice.enabled: false` switches it off altogether.
  - Never checked: typing, your phone, a click on his window, voice typing, "stop", and anything under about a second of speech, which
    is too short to tell. So it stops accidents. It isn't a lock.
  - Your voiceprint is 256 numbers for each of up to 40 requests, in `workspace/.jarvis_my_voice.json` on that computer. No sound or
    words are kept, and nothing is sent, committed or shared with your other computer. The model (26 MB) is downloaded once.
  - Measured on 48 people from Google's Speech Commands recordings: he learned all 48 within 13 requests, though one in five was someone
    else. He then took over 99% of their own requests, clear or with noise or a blocked-up nose, and turned away about 94% of other
    people's. A made-up heavy cold (much deeper and muffled) got through only about half the time, which is what "it's me" is for.
- **Interrupt him.** Just talk over Jarvis and he stops and listens, no wake word needed
  (`voice.barge_in`). Saying "stop" or "never mind" just silences him. Jarvis learns how much
  of his own voice your mic picks up, so he doesn't interrupt himself. If it was only a cough,
  he picks up where he left off; after a real interruption, say "carry on". With loud speakers, set
  `voice.barge_in_mode: wakeword` so only "Hey Jarvis" cuts in. A headset works best.
  On a Mac, where the speaker sits right beside the microphone, he also takes his own voice out of
  what the microphone hears (`voice.echo_cancel`), so you can talk over him without a headset.

### Arabic

Talk to him in Arabic, or mix it with English in one sentence, and he answers the same way: in Jordanian Arabic, in a voice of its own.
"شو الساعة؟", "ذكرني الساعة خمسة أحكي مع عمر", "شغل Spotify". It works by voice, typed, and from your phone.

- **English is as before.** The English model always listens first. Only when it is unsure of what it heard does a second one check whether that was Arabic. For a minute and
  a half after you spoke Arabic the second one listens to everything, which takes about 0.2 seconds more.
- A very short "آه" sounds like an English "Oh" to him, and he won't take that for a yes. Say "أيوه" or "تمام".
- What you said is put into English first, with one short call to a model (`arabic:` in `config.yaml`), and then done like any other request. Common ones
  (the time, stop, yes, no, volume, next song, timers) are looked up instead, with no call.
- **What you want sent, noted or searched for stays in your own Arabic words.** Messages other people sent you are read as they were written, and are not given to the model that translates.
- "Speak to me in Arabic" makes him answer in Arabic whatever you speak, "speak to me in English" the reverse, and "speak both" goes back to following you.
- Still in English: "Hey Jarvis", what he says by himself (reminders, heads-ups), voice typing commands other than "وقف الكتابة", and Ultron's Arabic is Jarvis's voice made darker.
- The first start downloads about 400 MB into `voices/arabic`. Until that is there he answers in English. It all runs on your computer and is free:
  [Cohere Transcribe 2.0 Nano](https://huggingface.co/whisperian/cohere-transcribe-2.0-nano-onnx) hears it and
  [tiny-voca](https://huggingface.co/oddadmix/tiny-voca-neural-levantine-code-switching) speaks it.
- On 250 clips of Jordanian television he got about seven words in ten exactly right, so expect him to mishear more than in English. In a longer request the model usually makes up for that.

### NVIDIA GPU (much faster)

With an RTX card, run `install_gpu.bat` once (after the setup above). It needs only an
up-to-date NVIDIA driver: the CUDA 12 and cuDNN 9 libraries come from pip, so there is no
CUDA Toolkit to install. It ends by printing whether the GPU is ready. Speech recognition
and the voice then run on the GPU automatically (`whisper_device: auto`, `tts_device: auto`).
If you run `pip install -r requirements.txt` again later, run `install_gpu.bat` again after it.

## What he can do

| Say | What happens |
|---|---|
| "What can you do?" | A short answer, and a guide on his display with things to say, by topic. Click one to put it in the box, change it and send it |
| "What can you do with music?", "... for school?", "... with WhatsApp?" | Just that. "And games?" carries on from there |
| "What haven't I tried yet?" | What you haven't used |
| "Stop giving me tips", "turn tips back on" | Now and then, at most every two days, he mentions something new that goes with what you just asked. Never the same thing twice, and not during a game, a quiz or a study session |

The guide lists only what is switched on and set up. Which features you have used is kept by name in
`workspace/.jarvis_guide.json`, worked out the first time from the debug log. No ChatGPT or Claude call. Settings are under `guide:`.

**Adding a feature?** Give it a line in `FEATURES` in `jarvis/guide.py`. `tests/test_guide.py` fails until a new action, config section
or kind of answer is listed there, and checks that every example in the guide is understood.

## Your notes (names Jarvis should know)

Jarvis reads `notes.md` in the jarvis-assistant folder. It's made from `notes.example.md` the
first time he runs. Put each teacher, friend or place on its own line, with the name spelt
exactly right, then anything useful after a dash:

```
# Teachers
- Ms Haddad - Chemistry
# Friends
- Siobhan - plays padel with me on Fridays
```

The names go to speech recognition, so he hears them correctly. The whole file goes to
ChatGPT or Claude with each question, so he knows who you mean and spells them right. He picks up
edits straight away, with no restart. `notes.md` stays on your PC: it's in `.gitignore`,
so it's never committed (but its text is sent to ChatGPT or Claude with each request). Keep it to about a page.

**Add to it by voice.** Say "remember that Mr Haddad is my physics teacher" and Jarvis adds
`- Mr Haddad - physics teacher` under `# Teachers` (friends and family, places and facts about
you go under their own headings). "Remember that Lina's my cousin", "remember my best friend
is Zaid" and "remember that the exam is on 5 May" work too. Saying it again about the same
person adds to their line. No ChatGPT call is used. If he spells a new name wrong, fix it in
`notes.md` once and he'll hear it right from then on.

**Your own name.** Set `user_real_name` in `config.yaml` (for example `Mohammed`) and Jarvis
uses only that, never a name from your ChatGPT account or Codex settings.

**The name on your emails.** Say it once, "put my full name, Sam Smith, at the end" or "always sign my emails
Sam Smith", and later emails end with it too. It is kept in `notes.md` as `I sign my emails as Sam Smith.`, which
you can also write or change by hand. Without that line emails end with `user_real_name`. A different name
("sign it your captain") is for that one email.

**Misheard names are corrected.** If speech recognition still writes "Ms Hadad" or "Zaynab",
Jarvis swaps in the spelling from your notes before answering (the console shows what was
heard). Only capitalised words are changed, so "a ruler" stays a ruler. Set
`name_correction` in `config.yaml` higher to be more cautious, or to 0 to turn it off.
Days, months, subjects, apps and local places (Amman, Dubai, Ramadan...) are never turned into
a name. If he still "corrects" an ordinary word, add it to the `# Words to leave alone` section
of `notes.md`, comma separated. The notes can be about two pages long (a whole year group fits).

**He learns a name from one correction.** Some mishearings look nothing like the name: "Email our Berson" for
Abbas. Say "No, Abbas" ("I meant Abbas", "Not Berson, Abbas" or just "Abbas!" work too) and he says "Abbas. I'll know
next time.", redoes the email, and from then on hears "our Berson" as Abbas. Abbas has to be in your notes or `contacts.md`, and
he only learns it if it looks misheard: nobody by that name in your contacts, or it sounds like the right one.
"No, send it to Omar" about someone else you know is just a change of mind. If he learned it wrong, say
"No, I said Berson" the next time he changes it. It's kept in `workspace/.jarvis_heard_names.json` on your PC, needs no
model call, and never changes what you type.

**His own name wins.** When "Hey Jarvis" sets him listening or cuts him off, he keeps the whole name in the recording, so
it isn't heard as a name from your notes ("Al-Saleh, morning briefing"). If it still comes out as "Al-Harvis" or "Javis", he knows
that's him. "Email Mrs Al-Saleh" is still about her.

**HL and SL.** "Chemistry HL" often gets heard as "Chemistry at Shell" or "at Chad". Right after
a school subject, Jarvis changes those back to HL. Anywhere else, "Shell" stays Shell.

## What Jarvis remembers about you

Mention something lasting ("I play padel on Sundays", "I like short answers") and Jarvis keeps it, then uses it in later
answers and jobs without being asked. When a conversation is over, one short call to Claude (ChatGPT if Claude can't
answer) picks out what will still matter in a few weeks. Requests that say nothing about you cost nothing.

| Say | What happens |
|---|---|
| "What do you know about me?" | He tells you, and lists it on his display. "What else?" goes on |
| "Forget that" | Drops what you just said, or the note you just had him make |
| "Forget that I play padel", "forget about padel" | Drops that. "Put that back" undoes it for two minutes |
| "Forget everything you know about me" | Asks first. Your own `notes.md` stays |
| "Remember that" (straight after saying something) | Puts it in `notes.md`, for good |
| "Stop learning about me", "start learning about me again" | Picks up nothing new, or carries on |

- **Never picked up by themselves:** passwords and codes, phone and card numbers, your address, health, religion, politics,
  money and love life. If you want one kept, say "remember that ...".
- **Where it is:** `workspace/.jarvis_memory.json` on your PC, never committed. Like your notes, what's in it is sent to
  ChatGPT or Claude along with your requests. He is told not to put any of it in an email unless you ask.
- Forgetting also clears it from the current conversation and saved answers. The debug log keeps what you said until it's
  deleted after `keep_days` (14).
- Settings are under `memory:` in `config.yaml`.

## The same memory on two computers

Run Jarvis on two computers, such as a PC and a Mac, and he can know the same things on both: what he has picked up about
you, `notes.md`, your spoken notes, timers, alarms, reminders and the jobs that repeat.

You need [Syncthing](https://syncthing.net) on both, connected to each other. Then:

1. On one, say "Share your memory with my other computer". Pick it by its number, and say yes if it is your own.
2. On the other, say "Share your memory", and say yes there too.

| Say | What happens |
|---|---|
| "Is your memory shared?" | With which computer, and when he last heard from it |
| "Stop sharing your memory" | Each keeps what it knows. Say it on both |

- **Where it goes.** Straight from one computer to the other, encrypted, in one private Syncthing folder that he makes
  (`workspace/shared-memory`). Not to GitHub, not in your vaults, and not to any other computer in your Syncthing. He looks
  once a minute at who the folder is shared with. If that is ever anyone but your other computer, he takes his files out and stops.
- **Forgetting** something on one forgets it on the other, and its words are gone from the folder. Syncthing keeps no old copies of it.
- **Once, not twice.** A timer, alarm, reminder or heads-up is given by the computer you used last. If that one turns out not to
  be there, the other says it half a minute later. If both are running with no connection between them, you may hear it twice.
- **Jobs that do something** ("every Sunday at 6, check my Gmail") run only on the computer you set them on. You can see, change and stop them from either.
- **Apart for a while?** Each carries on, and they catch up when both are on. If you changed the same note on both, the later change stays.
- **Not shared:** sign-ins, settings, contacts, pipelines, study times and what he did ("undo that" is about the computer you say it on,
  unless what he did just before was on the other).

### Having the other computer do something

Once the two are linked, either can have the other do things. The same yes covers both. If you linked them before he could do this,
say "Let my computers work together" on each.

| Say | What happens |
|---|---|
| "Open this page on my Mac" | The page in front of you opens there |
| "Send this file to my PC", "... and open it" | The file selected in your folder, or open in front of you, goes to Downloads there |
| "Send my physics IA to my Mac" | He finds it by name first, and asks if there are several |
| "Get the TOK essay from my PC" | The other way round |
| "Send my clipboard to my Mac" | What you last copied can be pasted there |
| "Play some jazz on my Mac", "On my PC, close Chrome" | Anything you could ask him there |
| "Open Spotify on my Mac and Word on my PC" | Each does its own part. What names neither goes with the one named before it |
| "Lock both my computers" | Both do it |
| "Is my Mac on?" | Whether it is, and whether he is running there |
| "Stop letting my computers work together" | Neither can ask the other for anything. They still share his memory |

- **If it's off** or asleep, or he isn't running there, he says so and does nothing. It isn't done later either.
- **He still asks first** wherever he would there ("Shall I send it?"). You hear the question where you are, and your yes counts for
  that question only.
- **Who can ask:** only the one computer you linked. Every request is sealed with a key the two made between them, which is
  no longer in the folder, and before each one he checks with Syncthing that nobody else has that folder.
- **Files:** up to 20 at a time and 500 MB together, not whole folders. Nothing there is overwritten. A program is saved but never started.
- **Not from the other computer:** dictation, reading aloud, and closing him (you couldn't wake him again).
- `work_together: false` under `sharing:` in `config.yaml` switches it off.

To switch the feature off altogether, set `enabled: false` under `sharing:`.

## Speed and personality

- **Instant answers.** Time, date, weather, greetings, thanks, "how are you" and jokes are
  answered on the PC in a fraction of a second, with no ChatGPT call.
- **Memory.** A question asked again within a day is answered from memory
  (`workspace/.jarvis_cache.json`). Anything about "today", "latest", the weather or the
  conversation so far is never remembered. Turn it off with `speed.cache_hours: 0`.
- **Routing on the PC when it's obvious.** "Draft an email to my landlord" goes straight to
  writing, "fix this error in my code" to coding, "compare the pros and cons" to reasoning,
  and short everyday questions to chat, with no router call. Only unclear requests ask the
  router model (`router.mode: hybrid`), and the chat answer starts at the same time, so the
  router's time isn't added on top. If the router then picks another route, that early answer
  is thrown away and costs one extra short answer (`router.answer_while_routing: false` stops it).
- **Jobs for the PC are planned early too.** While the router decides, and while the chat model hears a remark
  that may be a job ("drop my music on my headset"), the plan is already being written. A plan does nothing by itself: it is used only if the request turns out to be a job and
  nothing has changed since, and it isn't started once 60% of the plan's allowance is used. The same setting stops it.
- **Codex is sent only the job.** For plans and other answers in JSON, your own Codex plugins, skills, tool servers and Codex's
  coding manual are left out. On one PC that took a request from 36,000 tokens to 12,000.
- **One warm Codex.** Jarvis keeps `codex app-server` running instead of starting Codex for
  every request, and speaks each sentence as it arrives. If the server fails it falls back to
  `codex exec`. `codex.app_server: false` goes back to `codex exec` for everything.
- **Fast mode.** The writing, coding and reasoning routes use Codex Fast mode
  (`fast: true`), which works with GPT-6.3 Astra and GPT-6.2 Sol. It is quicker but uses
  more of your ChatGPT allowance. If your plan refuses it, Jarvis quietly asks at standard
  speed instead. Set `fast: false` on a route to save allowance.
- **Never silent.** If an answer takes more than 1.5 seconds Jarvis says something like
  "One moment, sir", and on very slow answers "Still on it". It is always a short line, and he skips it when the answer has just begun. There are a few dozen such lines, and as many
  goodbyes (with "good night" ones after 10 pm), and he doesn't repeat one he said lately. They are lists at the top
  of `jarvis/personality.py`, plus each route's `ack` in `config.yaml`.
- **Personality.** Jarvis is composed and precise, leads with the answer and now and then
  adds a useful heads-up. Dry humour turns up in about one reply in five
  (`personality.humour: 0.2`), never on serious topics. Witty stock lines start with `~` in
  `jarvis/personality.py`.

## Game mode

When a game fills the screen, Jarvis keeps out of its way until it ends: answers shrink to a sentence, speech
recognition moves from the graphics card to the processor (each request takes a little longer to understand), and
news that can wait, like a Claude project answering, is kept and said in one go afterwards. Timers, alarms and
reminders still sound. It starts and stops by itself. "Game mode on" or "off" overrides it, and "what did I miss?"
reads out what is waiting. If he misses a game, or takes something else for one, add the program to `games` or
`not_games` under `game_mode:` in `config.yaml`.

**His answers over the game.** While you play, what he heard and his answer appear in a small box in the top right, and go once
you have had time to read them. It is an ordinary window on top: clicks pass through it, it never takes the focus, nothing is
put into the game or read from it, and it isn't in screenshots or recordings of the screen. "Move your answers to the bottom
left", "stop showing your answers over my game" and "why can't I see your answers?" work any time.

| The game's screen setting | Does the box show? |
|---|---|
| Borderless, windowed full screen | Yes |
| Full screen on Windows 10 or 11, for most games | Yes: Windows runs these as borderless underneath |
| Exclusive full screen (older games, or "Disable full-screen optimisations" ticked for the game) | No. No ordinary window can. Set the game to borderless |
| A game on a console, or streamed to a TV | No |
| Full screen on a Mac | Made for it, not yet tried on a real Mac |

Some anti-cheats report any window that lies over their game, so in games that have one (Valorant, Fortnite, Apex Legends and
the like, or whenever an anti-cheat such as BattlEye or Easy Anti-Cheat is running) he leaves the box out and only talks. "Show
your answers over my game", then "show them anyway", turns it on for that one game, at your own risk. While the box is up,
Windows has to blend it over the game, which can cost a little speed. `captions: false` under `game_mode:` turns it all off.

**Clips.** "Clip that" saves the last 30 seconds of the game, "clip the last two minutes" more, up to what NVIDIA's app
keeps. "Show me the clip", then "send it to Omar on Discord" (he puts it in the chat, you press Enter) or "on WhatsApp"
(after your yes). NVIDIA's app does the recording: Jarvis asks it to over the interface it has for assistants, so nothing
touches the game. He turns its Instant Replay on when a game starts and off when it ends. "Clips off" stops that. It needs
an NVIDIA card, the NVIDIA app, and In-Game Overlay switched on in that app (Settings, Features).

**Screen recordings.** On Windows 10 (2004 or later) or 11, say "record my screen for a minute" for the monitor under
the pointer, "record this window" or "record Chrome". Add "with my voice" for the microphone. Otherwise it's silent.
After the countdown, say "pause", "carry on", "how long have you been recording?" or "stop recording", or click either
red sign. Ten minutes is the limit, including pauses. A covered window keeps recording. Minimising or closing it,
locking the PC or focusing a recognised password field stops it. Only ask at the PC, and keep private details out of
view. The MP4 goes to Videos. Try "show me", "send that to Omar on WhatsApp" or "delete that recording". He asks
before sharing or recycling it. On Discord you press Enter. "Undo that" restores it from the Recycle Bin.

"What song is this?" works any time, for Spotify, YouTube in a browser and most other players on the PC.

## A line you missed

Say "catch what I miss" before a film, a video or a call. Then, whenever something gets past you:

| Say | What happens |
| --- | --- |
| "What did he just say?", "what was that line?" | Jarvis tells you the line and how long ago it was. It also shows over the film |
| "Play it again" | You hear that line itself, as it was said |
| "And before that?" | The line before it |
| "What did they say in the last 30 seconds?" | All of it, up to a minute back |
| "Stop catching what I miss" | He stops, and what he had is gone |

**What is kept** is the last minute of the PC's sound, in memory only. It is turned into words on the PC, and only when you ask. The words are
said and shown. They aren't written to a file, and no model is sent them.

**It is off** each time he starts, until you turn it on. **Hearing this PC** shows at the top of the HUD for as long as it is on; click it to turn it
off. It hears the other people on a call too, so tell them. He can't be told to use it from your phone or your other computer.

What was playing while Jarvis talked is left out. Some protected films play as silence to every other program, and then he
says that he heard nothing. It needs Windows 10 version 2004 or later, and doesn't work on a Mac.

## Hand gestures

Say "turn on hand gestures" at the computer, and Jarvis watches your webcam for two things:

- **A wave**, side to side a couple of times: he's dismissed. He stops talking, stops listening for a follow-up and clears
  the display. If he was waiting for your yes, a wave is a no. It also stops an alarm and takes his hands off the mouse.
- **A raised palm**, held still for about a second: the music pauses. Hold it up again and it carries on. If he is
  talking, it stops him instead. A palm never starts music that a palm didn't pause.

Your hand should be open, upright and nearer than anyone behind you. Then put it down before the next one. Reaching, scratching
your head and other shapes of hand are let go.

**The camera** is off until you ask, and "hand gestures off" lets go of it at once. They stay on for the next time he starts,
until you say that. **Camera on** shows at the top of the HUD for as long as it is on; click it to turn it off. It turns itself off
during games, on the lock screen, and on Windows while you're on a call. On a Mac, turn it off before one yourself. He can't be
told to turn it on from your phone or your other computer.

**The picture** is looked at on this computer by a small program of its own (`jarvis/hands/camera.py`) and forgotten straight away.
It is never saved or sent anywhere. The first time, he downloads two models for finding hands (8 MB), Google's MediaPipe ones, from OpenCV's collection.

With more than one camera he prefers a built-in or plugged-in one to a phone used as a webcam. Name another under `gestures:` in
`config.yaml`. A phone's camera (Iriun, for one) only works with its app open on the phone.

## Timers, alarms and reminders

"Set a pasta timer for 8 minutes", "wake me up at 7", "remind me to call mum at six", "how long
is left on the timer?", "cancel all reminders". They are kept on the PC with no ChatGPT call
(`workspace/.jarvis_reminders.json`). **Jarvis has to be running to speak up.** Anything that
came due while he was closed is mentioned the next time he starts. An alarm is repeated a few
times until you say something.

### Woken like in the films

"Wake me up like Tony Stark at 7", "wake me up like in the films every weekday at 6:30", "... to AC/DC". At that time his window
warms up like a sunrise, your music comes up from nothing over a minute, and he tells you the time, the weather and what's first.

- **"Five more minutes"** (say his name first) puts it all away and does it again then. **"Good morning"** or "I'm up" fades the
  music out and gives you your briefing, if you haven't had it today. "Stop" ends it. Ask for anything else and the music stays on.
- **Until you answer** he says a line every 45 seconds, eight at most, with the usual alarm sound from the third one on.
- **The music** is what you named, or `play:` under `wake_up:` in `config.yaml`, or whatever Spotify had on. Only Spotify's own
  volume is faded, and it goes back to where it was. If the computer is muted or below 40, it is turned up to 40.
- **It never costs you the alarm.** With no music, no internet or no window he still wakes you, and in a game it is the usual alarm.
- **Leave him running**, the computer on and a laptop open. Plugged in, he keeps it from falling asleep by itself in the
  twelve hours before.
- Plain "wake me up at 7" is the usual alarm. `always: true` makes every morning alarm like this. It works the same on Windows
  and Mac. To see it now, open his window with `?demo=sunrise` after the address.

## Jobs that repeat

"Every Sunday at 6, check my Gmail", "every weekday at 7 AM, brief me", "remind me every day at 9 PM to take my
medicine", "do that every morning". Say it once and Jarvis does it from then on, as if you had just asked: anything you can
ask him for can be a job. **An email or a message still waits for your yes, every time.**

- **Seeing to them:** "what jobs do you have?", "move the Gmail job to 7", "skip it tomorrow", "pause the Gmail job", "stop
  the Gmail job", "cancel all my jobs". "Undo that" works too.
- **Times:** every day, weekdays (Sunday to Thursday in Jordan), certain days, every other week, dates of the month, or every
  so many minutes or hours, which he keeps between 7 AM and 11 PM. Without AM or PM, 7 to 11 is the morning and 1 to 6 the
  afternoon or evening. He says the time back, so "no, 7 AM" puts it right.
- **When you're busy:** a job that comes due during a game, a quiz or a conversation is done straight afterwards. Reminders
  and alarms don't wait.
- **When he wasn't running** (PC off or asleep): up to an hour late he just does it. After that he asks once whether to do it
  now, and lets it go when the next time is nearer or you have ignored him twice.
- **When you're away from the PC:** he does the job and tells you what came of it when you're back. "Shall I send it?" is
  asked again then.

The jobs are kept in `workspace/.jarvis_repeats.json`. `repeats: enabled: false` in `config.yaml` turns this off.

## Habits he notices

If you open the same things, or ask him the same, at about the same time on most days, or on the same day each week, he offers
to do it for you: "I've noticed that you usually open Obsidian and Spotify around 7 PM. Shall I do it for you from now on?"

- **He only offers.** Nothing starts without your yes. A yes makes a job like the ones above, so "make it 7:30", "stop the
  Spotify job" and "undo that" work. "Yes, but at 8" and "only Spotify" change it as you say yes.
- **A no is for good.** "Not now", or no answer, means he asks once more after two weeks and then never again.
- **He doesn't nag.** At most one offer in three days, just after you've done the thing, and never during a game, a quiz, a
  study session or a conversation, with his voice muted, or between 11 PM and 7 AM.
- **Such a job waits for you** to be at the computer, leaves out what you have opened already, and is dropped for the day when
  it is 45 minutes late.
- **What he notes:** the names of programs and well-known websites, what you asked him, and when. Never an address, a title or
  a file, and nothing of browsers, games, password managers or sites he doesn't know. It takes a week or two to be a habit.

"What habits have you noticed?", "forget my habits" and "stop noticing my habits" work. It is all in
`workspace/.jarvis_habits.json` on that computer, for four weeks, and no model is told. `habits: enabled: false` in
`config.yaml` turns it off.

## Your own notes

Say it and Jarvis writes it down, word for word, with no model call:

| Say | What happens |
|---|---|
| "Note this down: bring the poster board on Sunday", "make a note to email Omar" | Writes it down |
| "Take a note" | He waits for the words. "Never mind" calls it off |
| "Note that down" (after an answer, or something you said) | Keeps that |
| "Read my notes", "what did I note down about the poster?", "what did I note yesterday?" | Reads them, newest first, five at a time. "What else?" goes on |
| "Change my last note to ...", "change Monday to Tuesday in that note", "add two colours to the note about the poster" | Changes that note |
| "Delete that note", "delete the note about the poster" | Deletes it, and asks which if several fit. "Undo that" brings it back until he is closed. "Delete all my notes" asks first |
| "Open my notes" | Opens the file |

- **Where:** `My notes.txt`, in a `Jarvis notes` folder in your Documents. You can change it by hand too. Set another folder under
  `my_notes:` in `config.yaml`, but not a vault: those are shared with classmates, so he won't put your notes there.
- **Not the same as** "remember that ...", which is for Jarvis to know ([the names](#your-notes-names-jarvis-should-know)), or "my notes on
  enzymes", which are your [school notes](#answers-from-your-notes). "Note down that Mr Haddad is my physics teacher" still goes with the names.
- If you have no notes of your own yet, "read my notes" and "open my notes" mean your files, as before.

## Notes from a lesson

Say "take notes on this physics lesson" and Jarvis listens until you say "Hey Jarvis, stop". A minute or two later the notes are ready:
a summary, homework and dates, what was taught, and what he wasn't sure he heard right.

| Say | What happens |
|---|---|
| "Take notes on this lesson", "listen to my chemistry class" | He starts listening, once you have asked. **Ask your teacher first**; he reminds you the first time |
| "Hey Jarvis, stop", or "the lesson's over" | He stops and writes it up |
| "Hey Jarvis, pause", "Hey Jarvis, carry on" | Nothing said in between is heard |
| "Hey Jarvis, mark that" | What was just said is marked as important in the notes |
| "Open my lesson notes", "read me my lesson notes", "what was the homework from that lesson?" | Afterwards |
| "Delete the lesson" | Throws away what he heard, after a yes. Straight after starting, "never mind" does |

- **While he listens** the display says so, with the time, and so does the title of its window. He makes no sound at all: reminders and answers
  to what you type are only shown. The computer doesn't go to sleep by itself, but closing the lid ends the listening.
- **The teacher can't give him orders.** After "Hey Jarvis" he takes only stop, pause, carry on and "mark that", whoever says it.
- **What is kept:** the sound becomes words on this computer and is never saved. The words go to Claude or ChatGPT, which write the notes, and are
  deleted once those are there. If that fails they are kept, for "try the lesson notes again".
- **Where:** a folder for each subject under `Jarvis notes/Lessons` in your Documents, as markdown files. Set another under `lessons:` in
  `config.yaml`. In a shared vault your classmates can read them.
- If you forget him, he stops after 20 minutes without a word, or after two hours.

## Quizzes

"Quiz me on chemistry", "ask me ten questions about supply and demand", "quiz me on that". Jarvis asks one
question at a time, marks what you say, and keeps score. Questions are at IB level unless you change it.

- **While it runs:** "give me a hint", "repeat the question", "skip", "I don't know", "what's my score", "stop the
  quiz" and later "carry on with the quiz". If he misheard you, say so and he puts the mark right. Ask for something
  else ("open Spotify", "why is that?") and he does it, then asks the question again.
- **Weak topics:** a topic you miss comes back the next day, then 3, 7, 16 and 35 days after each time you get it right.
  Miss it again and it starts over. "Quiz me on my weak spots", "what am I weak at in chemistry?", "how am I doing in
  physics?" (a bar for each topic, on the display). He brings it up only in a quiz you ask for. Kept on the PC in
  `workspace/.jarvis_quiz.json`.
- **Getting ready for a test:** "help me get ready for my physics test". He finds the date in Toddle, if you are signed
  in, and asks eight questions: what you missed before, anything due back before the test, then the rest of the course.
- **From your own notes:** set `notes_folder` under `quiz:` in `config.yaml` (Markdown, text or Word files, so an
  Obsidian vault works). The passages that match what you asked for are sent to ChatGPT or Claude to write the
  questions from. PDFs are read once his index is ready (see below).

An answer that is word for word right, and all of the commands above except correcting a mark, need no model call.

## Debates

"Argue with me about whether zoos should exist", "homework should be banned, prove me wrong", "play devil's advocate on my
view that art needs an audience", "argue with me about that". Jarvis takes the side you don't and goes for the weakest part
of each point you make, in two or three sentences. You just talk back: no "Hey Jarvis" in between, and you can cut in.

- **At the end:** "who won?", "which of my arguments held up?" or "let's end the debate". He drops his side and tells you
  what held up, what didn't and what to work on, with every argument of yours in a table on the display.
- **Meanwhile:** "let me think" gives you time, "swap sides" and "go easier on me" work, and he does anything else you ask
  ("turn it down", "what's the weather?") and then goes back to it. "Stop" leaves it for now, and "carry on with the
  debate" picks it up again.
- The side he takes isn't his opinion. He is told to argue only from what is true, but check a fact before you use it in
  an essay. What you say in a debate isn't remembered as a fact about you, and the debate is gone once he is closed.
- `debate:` in `config.yaml` has the models. One model call for each point.

## Chess

"Ultron, play me at chess", "let's play chess", "play chess with me, I'll be black". A board of light comes up, with your
pieces in gold and theirs in the colour of whoever you play. Ultron plays as well as he can and mocks your moves. Jarvis and
Friday go easier, and tell you when a move gave something away.

- **Moving:** say it ("e4", "knight to f3", "take the bishop", "castle") or click the piece and then the square. No "Hey
  Jarvis" is needed between moves for the first 45 seconds. If two pieces could do it he asks which, and a move that isn't
  allowed is never made: he says why.
- **On the way:** "take that back", "give me a hint", "who's winning?", "play harder", "go easy on me", "I resign", "new
  game". Drag the board to turn it. Anything else you ask is done as usual, and the game waits.
- **Later:** "put the board away", and "back to the chess" when you want it. An unfinished game is still there after he has
  been closed (`workspace/.jarvis_chess.json`).
- `chess:` in `config.yaml` has how hard he plays and how long he thinks. He works the moves out on the PC, with no model calls.

## Answers from your notes

"What do my notes say about ionic bonding?", "according to my economics textbook, what is a tariff?", "what did my
teacher's slides say about redox?". Jarvis finds the passages, answers from them alone and says which note it was. If
your notes don't cover it, he says so. Then "open it" (in Obsidian, or at its page), "which note was that?" or "what
about covalent?". "Which note covers elasticity?" and "open my notes on ionic bonding" need no model call.

- **Set-up:** `folders` under `vaults:` in `config.yaml`, or just the quiz's `notes_folder`. Markdown, text, Word,
  PowerPoint and PDF (`pip install pypdfium2`). Scanned pages have no text to read.
- **How:** he keeps an index in `workspace/.jarvis_vaults.db`. The first reading takes a minute or two for a few thousand
  files; after that he looks for changes every half an hour, not during games. A search takes a few thousandths of a second,
  and quizzes use it too.
- **As stars:** while he answers from your notes, they stand round him on the HUD as a sky: a cluster for each vault, a star for
  each note he can answer from, a bigger one the longer it is, and faint lines between notes that link to each other. Once the
  answer is there, the notes it really came from light up and are listed. "Show my notes as stars" puts the sky up any time, "hide the stars" takes it
  away. It needs a window more than 1000 pixels wide with no other panel you opened, and stays away during games. `stars: false` under
  `hud:` leaves it for when you ask. To see it: `?demo=stars`, `?demo=stars-lit`.
- **Private:** your notes are only read, never changed. Only the passages that match go to ChatGPT or Claude. In vaults you
  share, classmates' work is left out: files called "Name - ..." in a `Work` folder, unless the name is yours. So are
  past papers and folders starting with `_`.

### Vaults he makes for you

No notes ready for him? "Build me a vault for biology from my Bio notes folder" and he makes some from your files: a note for each
topic, linked to each other, in which every point names the file and page it came from.

| Say | What happens |
|---|---|
| "Build me a vault for biology" | He opens a folder. Copy your files into it, then say "they're in" |
| "... from my Bio notes folder", "... from this folder", "... from these files" | He takes them from there: a folder by its name, or what you have selected in the window in front |
| "Turn my chemistry folder into a vault" | The same |
| "Add this folder to my biology vault" | Adds what is new to the notes there are, and makes notes for new topics |
| "How's my vault coming along?", "stop building the vault", "carry on with the vault" | How far he is; stops, keeping what is written; goes on from there |
| "Open my biology vault", "what vaults do I have?" | Opens it, in Obsidian if it knows it |

- **Where:** `vaults` in Jarvis's own folder, one folder for each. Updating him never touches it, git doesn't see it, and he has no way
  to delete a vault: ask him to and he only tells you where it is. To remove Jarvis and keep them, move that folder first.
- **Which files:** Word (.docx), PowerPoint (.pptx), PDF, text and Markdown. Not scans, pictures, or the old .doc and .ppt; he names
  those he couldn't read. Yours are only read: the vault has copies, in `Course Files`. Folders called Past papers, or starting with `_`, are left out.
- **What you change stays:** when you add files he puts new lines into the notes and takes none out. Rename a note, move it or rewrite
  it as you like. A note you made yourself he never writes in.
- **Obsidian isn't needed.** He answers from the notes, and shows them on his display. In Obsidian: "Open folder as vault", and pick the vault's folder.
- **Your plan:** what is in the files goes to ChatGPT or Claude, a few pages at a time. Before more than about 130 pages, or once 80% of your
  plan is used, he says so and waits for a yes. If it runs out halfway, what is written stays, and "carry on with the vault" does the rest.
- **Check what matters:** a point without a source is left out, but he can still misread one. The link beside it opens the file.
- Settings are under `vaults: build:` in `config.yaml`. The rules for writing in a vault are in `jarvis/vault_files.py`.

## Your daily briefing

Say "good morning" (the first time each day), "brief me" or "what does tomorrow look like?" and Jarvis
runs through the weather, your lessons and calendar, schoolwork that is due and tests coming up
(from Toddle, if it is set up), today's reminders, and new messages: email worth reading and who wrote on WhatsApp. The details go on the display. After 6 PM
"brief me" covers the rest of the evening and tomorrow.

It uses no ChatGPT or Claude call. From early morning until you've had your briefing, and again in the evening, he
looks everything up in the background so he can start at once (`prepare: false` turns that off). It stops while a game
is on. He still checks again when you ask, and only uses what he prepared if it is at most 20 minutes old (30 for the
weather, 10 for email and the calendar) or, if the check fails, tells you what time it is from. With nothing prepared he
starts talking as soon as something is ready (WhatsApp is only looked at once you ask, and takes about ten seconds), waits up to 25 seconds for the rest, and says so if Outlook or Toddle
couldn't be read. "Worth reading" is worked out with simple rules: people in
`notes.md` first, then email marked important, then anything written by a person rather than a mailing list.
Change what is included under `briefing:` in `config.yaml`.

**At night,** "wrap up my day", "anything I should know before bed?" or "I'm going to bed" (once a night, after 7 PM) gets a
shorter one: tomorrow's lessons and events, what is due by then, one IA with its next step, and any alarm. The step is the one
he found the last time he read that draft; if you've changed it since, he says so instead of repeating an old one. Overdue work is left
out. After midnight he names the day, as "tomorrow" could mean either. It doesn't close him: "good night" still does that, straight away.

## Your newspaper

> "Show my newspaper." "Print my paper." "Follow padel in my paper." "Put the paper away."

**The Daily Jarvis** is one page about your own day and the news: lessons, calendar, what is due, tests coming up, the weather, and
stories from Jordan, the world, technology and whatever you follow. It opens over Jarvis's window as a spread (Esc folds it away),
or prints on one sheet of A4, with a sudoku. After 6 PM it is about tomorrow.

- **It only prints when you say print.** To have it every morning, say so once: "every day at 7, print my paper". With no printer, or
  one that is off, he says so and opens it on the screen instead. He never uses a "printer" that only makes a file.
- **The news is printed as it was published**, with who published it and when. No model writes or shortens any of it, and a story
  with no source, link or time is left out. On the screen, click a headline to read the story.
- **Topics:** "follow GTA VI in my paper", "take padel out of my paper", "what do I follow in my paper?". Up to six. The topic's
  words are looked up on Google News; nothing else about you is sent anywhere.
- What he couldn't look up is named at the foot of the page. Late schoolwork, email and messages are never on it.
- Printing needs Chrome or Edge on the computer. The last 30 printed copies are kept as PDFs in `workspace/newspaper`. Settings,
  and how to add another site's feed, are under `paper:` in `config.yaml`.

## Heads-ups

Jarvis speaks first when something is coming up: "A heads-up, sir: padel at Abdoun courts starts in 10
minutes." He tries hard not to nag:

- **Calendar events** are mentioned once, 10 minutes before. All-day events, cancelled ones and one you
  only just added are left out. Moving an event gets it mentioned again at its new time.
- **Schoolwork** in Toddle that isn't handed in comes up once, at 7 in the evening, with everything due by
  the end of the next day and any test tomorrow in one go, then once more two hours before it's due if it still isn't in. He keeps
  it to himself between 11 at night and 7 in the morning, while you're away from the PC, during a game and
  while his voice is muted. Overdue work is never brought up this way, nor in the briefing: ask "what's overdue?".

With his voice muted, an event only appears on screen. Say "warn me 20 minutes before my meetings", "stop
the homework heads-ups", "turn heads-ups back on" or "what heads-ups do you have?", and after one about
schoolwork, "don't remind me about that again". The defaults are under `headsup:` in `config.yaml`.

He reads the calendar from classic Outlook. If it has been closed for a few hours he starts it in the
background, with no window, except during a game. What he read counts for a day after Outlook closes.

**Welcome back.** Off until you say "welcome me back". Then, a few seconds after you unlock or use the computer again after 20 minutes away, Jarvis gives
you one sentence if there's news. He names people who wrote, reports how jobs and scheduled messages went and
mentions what's coming up soon. He uses your existing alerts, without starting Outlook or WhatsApp or opening
a chat. Ask "what did I miss?" for the rest, including anything held during a game. Say "stop welcoming me back"
to turn it off again, or set `enabled` and `minutes` under `welcome_back:` in `config.yaml`.

## How your PC is doing

"Why is my PC slow?", "how hot is my graphics card?", "what's using my storage?", "is my internet down?", "how fast is my
internet?", "how's my PC doing?". Jarvis measures it there and then and answers in a sentence or two, with the details on
his display. No ChatGPT or Claude call.

- **A program hogging the PC:** he names it and offers to close it. He does so only after your yes, and gently, so the
  program can still ask about unsaved work. He never offers to close Windows' own programs or the game you're playing.
- **Storage:** the first time, he adds up the whole disk in the background, which takes about a minute, then tells you.
  After that the answer is instant. He only reads names and sizes, and **never deletes anything**.
- **Speaking up:** once, when a drive is nearly full, memory has been full for minutes, the graphics card is at its limit
  or a disk says it's failing. It waits while you're away, muted, playing or in the quiet hours. "Stop warning me about
  my PC" turns that off.
- **Heat** is the graphics card's (NVIDIA only). Windows doesn't share the processor's temperature.
- The internet check asks two public name servers and Microsoft's test page. The speed test downloads from Cloudflare for
  a few seconds. Settings are under `health:` in `config.yaml`.

## The PC's lights

"Turn off my lights", "lights back on", "are my lights on?", and with OpenRGB also "make my lights blue", "dim my lights", "set my
lights to 40 percent", "set my lights to rainbow", "what effects can my lights do?". "Undo that" puts them back. He never touches
them by himself, but you can have it in a pipeline: "when I say good night, turn off my lights and lock my PC".

There are two ways, and he uses one at a time (`use:` under `lights:` in `config.yaml`):

**A script of yours**, called with `on`, `off` or `status`. That does on and off only. He answers at once, does it in the background, and
if it didn't work he says so, and why. The one he was made for presses the buttons in ASUS's Armoury Crate, which comes up for a few
seconds. So **in a game he asks first**, and with the PC locked he leaves it. "On" is what Armoury Crate has saved: he can't see the lights.

**[OpenRGB](https://openrgb.org)**, a free program that knows most makes, where there is no such script. With its server on (SDK Server
tab, Start Server) he asks it, on this computer only. All the lights change together, at once, with nothing coming up. He says which
ones couldn't. He never saves anything into a device, so a restart may bring its own colours back.

If neither is there he says so, and offers to show how to set OpenRGB up. He installs and starts nothing himself. **Know the risks first:**

- Makers don't publish how their lights work, so OpenRGB had to find out. Its own page says some devices were damaged in the past. Look yours
  up at openrgb.org/devices.
- Only one program can work the lights. The maker's own (Armoury Crate, iCUE, Synapse) must be off for good, with its background service.
  Two at once can confuse the hardware. **So don't add OpenRGB to a PC where the Armoury Crate script does the job.**
- For memory and some motherboards it needs a driver, [PawnIO](https://pawnio.eu), and to be run as administrator. Some anti-cheats may refuse it.
- Windows 11 can colour some devices by itself, with none of these risks: "open dynamic lighting settings". Windows lets only apps from
  its own kind of package do that in the background, so Jarvis can open that page but not work it.

## Updating himself

Say "**update yourself**". Jarvis looks at this repository's main branch, says how many changes there are, closes, and
is back a minute or so later with what's new in plain words. "**Is there an update?**" tells you first and asks.
"**Go back to the last version**" undoes it (he keeps the last five), and "what's new in this version?" says it again.

- **Only when you ask**, and only from this repository's main branch. A copy from the [installer](#install-him) takes the latest finished
  release instead, and needs no Git.
- **Only versions that work.** Before a change is merged, and again after, GitHub runs all the tests and really starts Jarvis
  on Windows: he is typed to, hears "Hey Jarvis, what's the time?", answers and closes (`.github/workflows/check.yml`; the same
  by hand: `python tests/live_start.py`). He takes the newest version that passed and never one that failed. If GitHub hasn't
  checked it an hour after the merge, because the free minutes are used up, he tries it himself as below.
- **Your settings stay.** Lines you changed in `config.yaml` are carried over; if an update changes the same line, yours
  wins. `notes.md`, pipelines, voices, logs and everything in `workspace` aren't touched. If you edited another file and
  the update changes the same lines, he leaves everything as it is and says which file.
- **If the new version won't start**, breaks within its first 45 seconds or isn't up in five minutes, he puts the old one
  back by himself, with your settings as they were, and tells you why.
- **New packages** are installed by name, only the missing ones, and never the processor's `onnxruntime` over the
  graphics card's.

`python -m jarvis` is a small program (`jarvis/supervisor.py`) that starts Jarvis and makes the swap while he is closed, so
you'll see two Python processes. Git has to be installed, and signed in if the repository is private. The plain words are
one short question to Claude (or ChatGPT) per update. Turn it off under `updates:` in `config.yaml`. To try it all on a copy:
`python tests\live_updates.py`.

## Study sessions

"Start a 45 minute chemistry session", "let's study physics for 2 hours", "start a maths session until 6".
Longer sessions get breaks, inside the time you asked for. Along the way: "how long is left?", "take a
five minute break", "skip the break", "pause the session", "add 10 minutes to the session", "stop the
session". If a game is opened while you should be working, Jarvis mentions it, three times at most; "stop
nagging me" ends that for the session. Then ask "how long did I study this week?", or yesterday, last week,
or "how much chemistry have I studied this month". Time is counted only while Jarvis is running. Lengths,
breaks and nudges are under `focus:` in `config.yaml`.

## When to leave

"Tell me when to leave for padel at 6", "when should I leave for school to be there by 8?", "how's the traffic to the gym?" Jarvis
works out the drive with the traffic, looks again as the time gets closer, and speaks up ten minutes before and when it is time to go,
on your phone if you have left the computer. An event in your calendar at a place he knows gets the same by itself. "I'm leaving now"
or "stop telling me when to leave" ends it.

**Setting it up.** Say "set up traffic". He opens Mapbox, where you sign up without a card and copy the token; then say "I've copied
it". Tell him where home is: "I live near ...", or copy a Google Maps link and say "my home is the link I copied". He asks about other
places the first time they come up.

- **It costs nothing.** An account with no card can't be charged: past 10,000 drives a month it only stops. He stops at 250 a day.
  Mapbox means this free access for trying things out.
- **Live or not.** Mapbox lists Jordan among the countries with live traffic. He says "with the traffic now" only when it has figures for
  at least a third of the road; otherwise he says it is an estimate.
- **Who sees what.** Mapbox gets the two points of a drive, as coordinates, and when. [OpenStreetMap](https://www.openstreetmap.org/copyright)'s
  search gets the words of a place you have him look up, once. Google is asked only to open a short Maps link you copied. Places and the
  key are kept in the workspace folder; shared memory takes the places, not the key, to your other computer. ChatGPT and Claude
  are not told an address you give him in these words, but one said in some other way may go to the model that works out what you meant.

## What needs you

> "What needs me?" "Is anything waiting for me?" "Hide what needs me."

His home screen keeps a short list, most urgent first: schoolwork and tests up to tomorrow night, IA dates and this
week's IA step, an email or message he wrote that waits for your yes, and people waiting for a reply. Overdue work is left
out. The small cross takes something off the list for good. The same list is on your phone, between what is next and the
weather, until you start talking to him. It uses what he already knows, so it costs no model call.

## Your school bag

> "I need to bring my calculator for maths." "I need my PE kit on Sundays." "Put my poster in my bag for tomorrow."
> "What do I need for school tomorrow?" "Take the calculator out of my bag."

Tell him once what goes with a lesson, a weekday or one single day. From then on he looks at your timetable in Toddle and tells you what to
pack, when you ask, in "wrap up my day" and in the morning's briefing until your lessons begin. Without a day he takes the next one with
lessons. "Undo that" takes back a change. It's kept in `workspace/.jarvis_bag.json`, and on both computers if they share a memory. Without
Toddle he only knows what goes with a day, not with a lesson, and says so. Switch it off with `school_bag: enabled: false`.

## Keeping track of anything

> "Track my uni applications: UCL, Manchester and Toronto." "UCL is due on 15 January." "Add Leeds, due 20 January."
> "I've written the personal statement for UCL." "What's next for UCL?" "How are my uni applications going?" "I got into Leeds."

Point him at whatever you are working on: uni or job applications, scholarships, essays, projects, chess openings to learn. Each thing on a
list has a date, its steps and how it stands. Applications, essays and projects start with their usual steps ("add a step to UCL: book the
interview" adds one of your own), and once there is a date the steps left are spread over the weeks until then. A date is never made up. What
is due soon is in the morning's briefing and in "what needs me?". "Mark Leeds as waiting for a reply", "take Leeds off my uni applications",
"stop tracking my uni applications" and "undo that" do what they say, and "what are you tracking?" lists it all.

With the IA helper on, "how are my IAs going?" is answered by that, as it finds your drafts by itself. It's kept in
`workspace/.jarvis_trackers.json`, and on both computers if they share a memory. Switch it off with `trackers: enabled: false`.

## Your week in 30 seconds

> "Show my week." "Show me last week." "Show my week every Thursday at 8." "Stop showing my week on Fridays."

A short film in Jarvis's window of what you studied, played and finished, told by him. It comes on by itself on Friday at
6 PM, or at the first good moment after that: not while you are away, in a game or talking to him. If his window isn't in
sight he asks first, and never pulls it up by himself. Click it, press Esc or say "Hey Jarvis, stop" to leave.

- **Only what he saw himself.** Study sessions you timed with him, games while they are on the screen, steps you ticked off your
  IA plan, work he saw change to handed in on Toddle, quiz topics, notes and what he did for you. What he doesn't know he leaves out,
  and he never brings up what is late. A quiet week makes a short film.
- **A week** is the seven days that end today, so on a Friday it runs from Saturday to Friday.
- How long each game was played is kept in `workspace/.jarvis_week.json`, on this PC, for five weeks. The first time he also looks
  through his debug log, which goes back two weeks. Until he has counted a whole week, the film says since when.
- With his voice muted the words are on the screen. From your phone or during a game he tells you instead.
  Settings are under `week:` in `config.yaml`. To watch it with made-up figures: `?demo=week`, `?demo=week-quiet`.

## Where did my day go?

> "Where did my day go?" "Where did my week go?" "How long was I on YouTube today?" "What was my screen time on Friday?"

One card with your hours by app, website and game, for today, another day this week, or the last seven days. He only tells you when you ask.

- **It stays on your computer.** He keeps names and minutes ("YouTube, 40 minutes"), never a page, a title or a file, for two weeks in
  `workspace/.jarvis_my_day.json`. Your other computer isn't told and no model is asked. What he says about it isn't kept in the
  conversation or the debug log, and the card stays off the lock screen.
- **Not counted:** private windows, sign-in, bank and payment pages, password managers, and time when you haven't touched anything
  for five minutes. A film you're watching goes on counting while it makes a sound. A game counts while it is on the screen, and
  what you open during a game doesn't.
- "Forget my screen time" clears it, the games in your week included. "Stop counting my screen time" turns it off. "Forget what I had open" and "stop
  keeping track of what I open" do the same for apps and websites. It needs `whats_open` in `config.yaml`.

## Trips

| Say | What happens |
|---|---|
| "I'm going to Petra from Friday to Sunday" | Keeps the trip, gives the forecast for those days and puts a packing list on the display |
| "Make me a packing list for Petra" | Starts the list and asks when you're going. "Friday to Sunday" is enough of an answer |
| "What's the weather for my trip?", "Will it rain in Petra?" | The forecast for the days you're there, not for today |
| "Add my camera and a book to my packing list", "I've packed the charger", "What's left to pack?" | Keeps the list. You can also tick things off on the display |
| "Move my trip to Saturday", "until Monday", "Cancel my trip to Petra" | Changes it. The list stays when only the dates move |

At 7 the evening before he says what is still to pack and what the weather will do, and the briefing that covers the day you leave
mentions it too. The list depends on how long you're away, whether you leave the country, the place and the forecast. As the forecast
comes in he adds what it calls for, but never puts back something you took off. Forecasts reach two weeks ahead.

"I'm going to ..." counts as a trip only with a day in it and a town over 60 km away, so the gym doesn't get a packing list; for one
day it also has to be in your own country. "My trip to ..." and "I'm flying to ..." always count. He books and pays for nothing. The trip is kept in
`workspace/.jarvis_trips.json`, and only the place and dates go to the weather service. Settings are under `trips:` in `config.yaml`.

## Research in the background

| Say | What happens |
|---|---|
| "Look into the best padel rackets under 100 dinars and have it ready", "Research how sugar taxes work", "Look into that" | Claude searches and reads the web for a few minutes while you carry on |
| "How's the research going?" | How far he has got, or the answer if it's done |
| "Open the report", "Open the report on padel" | The whole report in your browser, with links to its sources |
| "Cancel the research", "Try the research again" | Stops it, or has another go at one that failed |

When it's done he gives the answer in two sentences. He waits with that while you're in a game, away or have muted him, and in the quiet hours
(`quiet_from` and `quiet_until` under `headsup:`). One runs at a time, and up to three more wait their turn. If you close Jarvis in the middle, he
starts it again next time.

It uses your Claude plan, never ChatGPT, and stops itself after 20 minutes or 40 look-ups. After eight in a day, or once 90% of the plan is used,
he asks first. The research can only search and read web pages: it can't open, send or change anything, whatever a page says. It is given your
question and your town, not your notes or what he knows about you. A link is kept only if it really came up in the search. Reports are
kept in `workspace/research`. Settings are under `research:` in `config.yaml`.

## Your Claude skills

| Say | What happens |
|---|---|
| "Use my calc cards skill on this", "Make Ms Dina slides about elasticity" | Claude runs that skill in the background while you carry on |
| "What skills can you use?" | How many there are, with the list on the display |
| "How's the skill going?", "Cancel the skill", "Try the skill again" | How it is going, stops it, or has another go |
| "Open it", straight after he says it's done, or "Open what the skill made" | Opens what it made |

Your skills come from your Claude account through Claude Code, and run just as they are written, with your files, scripts, Chrome and connectors.
"This" is the text you have highlighted. When a skill has a question he asks it aloud, and what you say next is the answer. Your own files are left
as they are and copies are worked on, unless you ask for the file itself to be changed. Each job has a folder in `workspace/skills`. Claude Code's
auto mode decides what may be done without asking, and refuses what is risky or wasn't asked for. Skills need Claude.
One runs at a time, and closing Jarvis stops it. Settings are under `skills:` in `config.yaml`.

## Your ChatGPT plugins

| Say | What happens |
|---|---|
| "Use my Google Drive plugin to find my extended essay", "Ask ChatGPT to check my Gmail" | ChatGPT does it with that plugin in the background while you carry on |
| "What plugins can you use?" | How many there are, with the list on the display |
| "How's the plugin going?", "Cancel the plugin", "Try the plugin again", "Open it" | As with skills |

These are the plugins you have added in ChatGPT or Codex, with the apps connected to your ChatGPT, such as Gmail, Google Drive and GitHub.
They come through the Codex CLI. Plugins that control the browser, like Chrome, only work
inside the ChatGPT app. Reading just happens. Before a connected app sends, adds, changes or
deletes anything, he says what it is about to do and waits for your yes; no answer in ten minutes is a no. Each job has a folder in
`workspace/plugins`, and settings are under `plugins:` in `config.yaml`.

## Your IAs

| Say | What happens |
|---|---|
| "How are my IAs going?", "When are my IAs due?" | Where each one is, the school's dates for them, and which to pick up first |
| "Let's work on my economics IA", "... for an hour" | Opens your newest draft, starts a study session and recalls the next step |
| "What's next for my physics IA?", "Give me feedback on my maths IA" | Reads the draft, the comments in it and your notes, says where it stands, and puts the next steps on the display |
| "Open my CS IA", "When is my maths IA due?" | Just that |
| "My physics IA is the pendulum" | Remembers which of your drafts it is, and ignores the ones on another topic and their notes |
| "My TOK exhibition is done" | Leaves it out from now on. Nothing changes in Toddle |
| "What are my IA steps this week?" | This week's small step for each IA and the TOK essay, nearest deadline first |
| "Plan my physics IA", "Plan my TOK essay" | Reads the draft if it has changed, and works weekly steps back from the due date |
| "I've done this week's physics step", "I've done the uncertainties" | Ticks it off and says what is next. Ticking it on the display works too |
| "I missed this week's physics step", "I'm behind on my maths IA" | Spreads what is left over the weeks that remain, and says if it gets tight |
| "My maths IA is due on 5 March" | Plans to your date instead of the school's. "Use the school's date for my maths IA" goes back |
| "I've handed in my TOK essay draft" | Moves on to the next date, such as the final |

Which IAs you have and their dates come from Toddle, up to five months ahead. Drafts are found on this PC by name. One
with your name on it is yours ("Mhd" counts for Mohammed), one starting with somebody else's isn't, and if that leaves a
doubt he asks once and remembers. Only "what's next" and feedback use a model, and send it that draft and your notes on
it. He never makes up a due date: where the school has none, he asks. A week ends on Saturday, a step not done by then
moves to the next one, and until a draft has been read the steps are the usual ones for that kind of work. Orals and
exhibitions are only planned if you ask for one by name. He never changes a draft and won't write any of one: it has to be your own work. Only Word files can be read, not
PDFs, and he can't see graphs or equations. Settings are under `ia:` in `config.yaml`.

## Setting up your PC

"Study mode" opens Toddle and a vault side by side, with quiet music. "Study mode for physics for 45 minutes" picks
the physics vault and times the session too; with no subject he picks the one with work due next. "Study mode off"
pauses the music he started and puts your windows back.

Arrange your windows how you like and say "save this layout as homework". "Homework layout" brings it back, opening
what isn't open: apps, vaults, folders and web pages (a Word document only as far as Word). "What layouts do I have?"
and "forget the homework layout" work too. Save one as "study" and study mode uses it.

"Where was I?" (or "pick up where I left off", "reopen what I had open yesterday") brings back the files, vault notes, folders
and web pages you were using last time, in the same places. In Word and PowerPoint he also goes to where your cursor or slide was.
"What was I working on last night?" only tells you, then "bring it back" opens it. Videos stay closed, so nothing starts playing.
For this he notes which file or page is in front, about every 20 seconds while you're using the computer: its name and address,
never what's in it. Private windows, sign-in and payment pages and games are left out. It stays on this computer for a week, in
`workspace/.jarvis_open.json`. "Forget what I had open" clears it, and "stop keeping track of what I open" turns it off
(or `whats_open:` in `config.yaml`). Web pages are noted from Chrome, Edge and Brave, not from Safari or Firefox.

"Move yourself to the TV" (or "put your window on my other screen") moves Jarvis's own display. Screens go by "other",
"main", "left", "the TV" or their make, such as "the Samsung".

"Put this on my other screen", "put Chrome on the left and Word on the right", "put Chrome and Word side by side",
"maximise this", "swap my screens" and "clean up my windows", which keeps what you can see and minimises what is buried.
"Put my windows back" undoes the last one. None of this closes a window, or needs ChatGPT or Claude. Your own modes go
under `workspaces:` in `config.yaml`. Saved layouts stay on this PC, in `workspace/.jarvis_layouts.json`.

## Doing things on your PC and in Outlook

Jarvis can act, not just answer:

| Say | What happens |
| --- | --- |
| "Open Spotify", "open my downloads", "open wifi settings", "go to YouTube" | Opens any app in your Start menu, a folder, a Settings page or a site |
| "Open Toldun" (misheard) | Asks "Did you mean Toddle?" Say yes, or the name again, and he remembers it for next time |
| "Play lofi on YouTube", "google best shawarma in Amman" | Opens the search |
| "Put it on the speaker", "back to my headset", "play some Drake on the JBL" | Moves all sound there, Jarvis's voice too. Calls stay put. Asking for music moves it to the speaker by itself once your speaker is named under `sound:` in `config.yaml` |
| "Volume up", "set the volume to 40", "mute", "pause", "next song" | Volume and music keys |
| "Why is my PC slow?", "what's using my storage?" | Checks, says what it is, and offers to close a program that's hogging it ([more](#how-your-pc-is-doing)) |
| "Turn off my lights", "lights back on", "are my lights on?" | The PC's own RGB lights ([more](#the-pcs-lights)) |
| "Make my lights blue", "dim my lights", "set my lights to rainbow" | The same, where OpenRGB is running |
| "Take a screenshot", "lock my PC", "show the desktop" | Saved to Pictures\Screenshots, locks, minimises all |
| "Close Chrome", "switch to Word" | Closing asks "are you sure?" first |
| "Shut down my PC", "restart the computer", "put my PC to sleep", "hibernate", "sign me out" | Asks first. Programs are never forced closed: with unsaved work open, Windows shows it and waits for you |
| "Shut down my PC in 30 minutes", "restart my PC at midnight", "set a shutdown timer for an hour" | Asks first, then gives a minute's warning when it's time. Jarvis has to be running, and a time that went by without him is left alone |
| "Cancel the shutdown", "when is my PC shutting down?" | Calls it off, also in the last minute ("stop" works then too), or says when it is |
| "Close yourself", "go to sleep", "shut down" | Closes only Jarvis |
| "Close this window", "close the tab" | Closes what's in front, as its X would |
| "Open Notepad and write a shopping list for pasta" | Opens it, then types for you |
| "Check my email", "read the latest email from Sara" | Reads your Outlook inbox aloud |
| "Email Omar and tell him I'll be ten minutes late" | Writes the email out of sight, reads it back, asks "Shall I send it?" |
| "Show me the email", "delete it" | Opens the email just written in a window, or throws the draft away |
| "Reply to the email from Sara saying Thursday works" | Same, as a reply |
| "Make it shorter", "I meant Chemistry HL", "redraft it" | Rewrites the email just written, then asks again. If it was already sent, he drafts a new one |
| "Save the attachment from Sara's email" | Saves it to Downloads, never over another file |
| "Watch for an email from Mr Tamer", "stop watching for emails" | Says so when one comes. Then "read it" reads it |
| "Tell me when this drops below 50" with a page open, "tell me when tickets for Coldplay in Abu Dhabi go on sale" | Watches that page and says so once. Then "open it", or "keep watching it" |
| "Tell me when this page changes", "tell me when this page says registration is open" | The same, for anything new or for those words |
| "What are you watching?", "stop watching the PS5" | Says which pages and their last price, or stops |
| "Send it" with an unsent email open in Outlook | Reads out who it's to and the subject, and sends it after a yes |
| "Delete it", after he reads an email out | Moves it to Deleted Items after a yes |
| "Did that email send?" | Looks in Sent Items and the Outbox and says where it is |
| "Search my sent items for Omar" | Looks in Sent Items; with no place named, in the inbox, Sent Items, Outbox and Drafts |
| "What's on my calendar tomorrow?", "add dentist on Friday at 4 to my calendar" | Reads or adds Outlook events |
| "Move padel to 6", "push padel back an hour", "cancel my dentist appointment tomorrow" | Finds the event, says what he's about to do and does it after a yes. If several fit he asks which. Meetings with other people are left to you |
| "When am I free tomorrow?", "am I free on Friday at 6?" | Looks at your calendar and your lessons |
| "When is padel?", "what do I have this week?", "what's my next event?" | Reads it from your calendar |
| "Any emails from Ms Dina?", "what did Abbas say in his email?" | Finds them, or reads out the newest |
| "Empty the recycle bin" | Says how much is in it, and empties it after a yes |
| "Undo", "copy that", "new tab", "scroll down", "refresh the page" | Presses the keys for it in the window in front |
| "What's 15 percent of 240?", "how many days until Christmas?", "what time is it in London?" | Works it out on the PC |

| "Go to my Spotify playlists and play the gym one", "fill in this form with my details" | Looks at the screen and uses the mouse and keyboard, step by step |
| "What does this error mean?", "help me with this question", "what am I looking at?" | Looks at the screen once and tells you |
| "Show me how to turn on dark mode", "where do I click to export this?" | Circles each thing to click, one step at a time |
| "Let me circle something", "what does this mean? I'll circle it" | You draw round it with the mouse, and he answers about that |

Obvious commands run instantly on the PC with no ChatGPT call. Anything more involved goes
to the `pc` route: its model (GPT-6.2 Sol, fast) only writes a short plan from a fixed list
of actions, and Jarvis carries it out. **The model can't run commands or anything outside
that list.** Sending email, moving or cancelling an event, emptying the recycle bin, closing apps, shutting down, and pressing Enter
after typing into anything but an editor (it may send a message) always wait for you to say
"yes" (or "no" to cancel, or "yes, but make it shorter" to change it). If you talk about
something else first, a waiting email only goes when you say "send it". Say it however you like ("go ahead", "yeah
that's fine, send it", "آه ابعثها"). If he can't make out the answer, he asks "Yes or no, sir?" and sends nothing.

**Several things in one request** ("email Sara the notes, then open Spotify and mute the sound") are done in order.
If one needs your yes, the ones after it follow by themselves once you answer. "No" skips just that step, and
"cancel" drops the rest as well.
- **If a step fails,** he does the others and tells you which one didn't work and why. Only steps that rest on it are held:
  he won't type into the wrong window, or shut the PC down when the job before it went wrong. "Carry on" or "try again"
  goes back to what is left.
- **He checks.** With several steps, he looks whether each app he opened is really there before saying so.
- **Steps can depend on each other:** "find the email about my physics test and put the test on my calendar", "if I'm free
  tomorrow morning, add gym at 10". He looks first, then plans the rest with what he found, which takes a few seconds more.
  What the rest may do is settled by your own words before he reads anything, so an email can't add steps of its own.

**You shouldn't have to say anything twice:** he keeps the last few exchanges whole and what you said in the two
hours before them, and if a request reaches the chat model but needs doing, it is passed on and done.

Settings are under `actions:` in `config.yaml`.

### Undoing what he did

"Undo that" takes back the last thing Jarvis did: an event he added, moved or cancelled, a reminder, a trip, a change to
your IA list, windows he moved, the volume, a song he liked, a file he saved, an email he wrote but hasn't sent. "Undo the
dentist appointment" picks one from the last two days, "and the one before that" goes further back, and "put that back"
changes your mind again. If you have asked for something else in between, he says what he is about to undo and waits for a yes.

He looks first whether it is still as he left it. An event or file you have changed since is left alone. Files aren't
deleted but moved to `workspace/undone`. Some things can't be undone, such as a sent email or message, a closed window or
an emptied recycle bin, and then he says so. "Undo" by itself is still Ctrl+Z, unless he did something in the last minute.

"What did you do today?" (or yesterday, last night, this week) reads out what he really did, from a list written as each
thing worked. It stays on this PC for two weeks, in `workspace/.jarvis_deeds.json`: who a message went to, never what it said.

### Text you've highlighted

Highlight something in any app and say what you want done with "this":

| Say | What happens |
| --- | --- |
| "Explain this", "summarise this in two sentences", "translate this into Arabic", "how do I solve this?" | Answers about the highlighted text. Follow-up questions work for ten minutes |
| "Fix the grammar in this", "make this shorter", "make this more formal" | Puts the new version in its place. "Undo that" brings yours back |
| "Read this to me" | Reads it aloud, with no model |
| "Explain what I copied" | The same, for what's on the clipboard |

- If the text is no longer highlighted when the new version is ready, or can't be edited (a web page, a PDF), the
  new version is left on your clipboard instead. Changed text goes in as plain text, so bold and links inside it are lost.
- With nothing highlighted, "this" means whatever it did before: the conversation, or the email you're working on.
- **Privacy:** the highlighted text goes to ChatGPT or Claude with your request (not for reading aloud). Your clipboard
  is put back as it was, and what is on it goes to them only when you say "copied" or "clipboard". Terminals and password
  managers are left alone. Switch it all off with `selection: enabled: false`.

### What you copied earlier

He remembers what you copy until the end of the day, so you can have something back by what it was:

| Say | What happens |
| --- | --- |
| "Paste the link I copied before lunch" | Pasted where the cursor is, and he says which one and from when. Your clipboard stays as it is |
| "Paste the paragraph about supply I copied this morning", "the YouTube link", "the phone number I copied an hour ago", "the picture I copied at 2" | Found by what it says, what it is, when, or the page or app it came from |
| "No, the one before that" | Takes it out and puts the one before in, as long as you haven't touched anything since |
| "Copy the link I copied this morning", "open the link I copied earlier" | Back on the clipboard, or opened |
| "What did I copy today?" | The last twelve on his screen. Then "paste the second one" |
| "Paste all the links I copied today" | One to a line |
| "Forget what I copied", "stop remembering what I copy" | Forgets it all at once; the second also stops until you say "start remembering what I copy" or he starts again |

- **Privacy:** it is only in memory: never saved, never in the debug log and never sent to ChatGPT or Claude. It is gone at the end of
  the day (4 AM, for late evenings) and whenever he closes or restarts. It isn't shared between your PC and your Mac.
- **Left out:** what password managers and private windows mark as secret, anything copied in a password manager, a terminal or on a
  sign-in, payment or bank page, and whatever looks like a password, a code, a key or a card number. So a short code, or a link with a
  password in it such as some Zoom links, has to be copied again. A password made only of ordinary words, copied from an ordinary
  page, can't be told from text, so use "forget what I copied" after one of those.
- Text comes back plain. The last ten pictures are kept, and files as long as they are still where they were.
- On a Mac, macOS may ask whether he may paste from other apps. Allow it under System Settings, Privacy & Security.
- Switch it off with `copied: enabled: false`.

### Citing a page

> "Cite this page." "Cite this in APA." "Now in Chicago." "Cite the link I copied." "Use Harvard for my citations."

With a web page in front, he puts its reference on your clipboard in MLA, APA, Harvard or Chicago, with the italics where they
belong. It's on his display too, with what goes in brackets in your text.

- He loads the page once more and uses what it says about itself: author, date, site, and the journal, volume and DOI of a paper.
  **Nothing is made up.** What the page doesn't give is left out, and he says so. Always give it a quick look before you hand it in.
- Some sites don't let him read the page. Then the reference only has the title and address, and he tells you.
- No ChatGPT or Claude call. Settings are under `citations:` in `config.yaml`.

### Counting words

> "How many words is this?" "What's the word count of my physics IA?" "Am I over the word limit?"

He counts what is highlighted, else the document or page in front, or a file you name. For a Word file he also says about how many
are left without headings, tables, captions and references, and how far that is from the IB's limit where he knows which one applies:
a science, business or history IA, the TOK essay and exhibition, the extended essay. Check your own subject's rules for what counts.
Google Docs and Word in the browser don't show him the whole text, so press Ctrl+A there first (Command+A on a Mac).

### Reading things aloud

Listen instead of reading. Jarvis reads in his own voice, on your PC, with no model involved:

| Say | What he reads |
| --- | --- |
| "Read this to me" | What you've highlighted, or if nothing is, what is open in front |
| "Read this page to me", "read this PDF from page 12" | The web page, PDF, Obsidian note, Word document or slides in front |
| "Read me my notes on enzymes" | The note in your vaults that covers it |
| "Read me the chemistry booklet I downloaded yesterday" | A file, found the way "open" finds one. If several fit, he asks |
| "Read it to me" | The note an answer just came from, or the file he just found |

While he reads, talk over him:

| Say | What happens |
| --- | --- |
| "Pause", "stop", "carry on" | He keeps the place |
| "Go back a bit", "say that again", "go back two paragraphs" | Back |
| "Skip ahead", "next page", "skip this section", "go to page 9", "go to the conclusion", "from the top" | On, or straight there |
| "Faster", "slow down", "normal speed" | Only the reading changes, and he remembers it |
| "How much is left?", "what page are we on?" | Tells you, and reads on |
| "What does that mean?", or anything else | Answers, knowing what he just read, then reads on |

- **Another day:** "where were we?" or "carry on reading the booklet" picks up from the start of that paragraph. Asking
  for the same thing again does too, unless you say "from the start". He remembers the last 12 things.
- The HUD shows the text with the line he is on, how much is left, and buttons for back, pause and skip.
- Page numbers, repeated headers, links, footnote marks, menus and lists of references are left out. Tables and code
  he mentions but doesn't read. Formulae are read roughly.
- Timers and reminders are said in between. Playing music, a quiz or a game pauses him.
- He can't read scans (unless your vaults hold a text copy), Google Docs in the browser, or languages other than English.
- **Privacy:** a question in the middle sends the last few paragraphs with it to ChatGPT or Claude. The text itself is
  kept in `workspace/reading`. Vaults and files are only read. Switch it off with `reading: enabled: false`.

### Messaging people on WhatsApp and Discord

- "Message Abbas on WhatsApp that padel is at six." He reads back who it's for and what it says, and sends it when you
  say yes. "Make it seven" rewrites it, "no" drops it.
- "Tell Omar on Discord I'm on my way." He opens the chat in the Discord app, types it and reads it back, and **you
  press Enter**. Discord [bans personal accounts that programs send from](https://support.discord.com/hc/articles/115002192352),
  so he doesn't. He types only once he has checked whose chat is open, and leaves a half-written message of yours alone.
- He finds people by name in WhatsApp's own chats and contacts. If a name fits two people he asks which. Only when nobody
  fits does he ask what name they're saved under, or for their number.
- **A few seconds to change your mind:** after your yes, a WhatsApp message or an email waits five seconds before it goes, with a
  strip at the top of the screen saying who it is for. Say "undo", "wait" or "no", press Esc or click **Undo**, and nothing is sent.
  He keeps what you wrote: "send it" still sends it, and "no, make it six" changes it. "Yes, send it" again sends it at once.
  `messages.undo_seconds` sets how long, 0 for no wait. There is no wait for something you ask from your phone. On a Mac, Esc also
  reaches the app you are in.
- He keeps who he messaged in `contacts.md`, which you can edit, so next time he doesn't search. It is never committed or
  put in what he sends to ChatGPT or Claude, but what you say to him is part of the conversation like anything else.
- **WhatsApp needs linking once.** It goes through WhatsApp Web in Jarvis's own Chrome (or for a number, WhatsApp's
  [click to chat](https://faq.whatsapp.com/5913398998672934) links). The first time, he opens a code to scan with your
  phone (WhatsApp, Linked devices). After that it all happens with no window.
- Loading WhatsApp is most of the wait, so he starts on it as soon as you mention it, and while you decide whether to send. It then
  stays open for three minutes for whatever you ask next, with no chat open, so nothing new shows as read. That takes about 650 MB of memory.
- After sending he finds the message in the chat and says how far it got: delivered (two ticks), sent but not on their
  phone yet (one tick), or still on this PC. If he can't find it he says so, and never sends it again by himself.
- WhatsApp doesn't allow bulk or automatic messages. He sends one message at a time, to one person, after your yes, and
  has no way to do more. It still isn't an official way to send, so if you'd rather not, set `messages: whatsapp: false`.
- He can't message groups.

### Sending a message later

- "Message Omar on WhatsApp tomorrow at 9 that padel is at six", or "send it at 6" when he has just read a message or an email back to
  you. He says who it goes to, when, and every word, and sets it only after your yes. For an email that is the finished email itself.
- "What's waiting to go?", "make it 8", "cancel the message to Omar", "change the message to Omar to say it's at seven", "send it now".
  New words are read back for a new yes, and until then the old ones don't go by themselves.
- **He has to be running at that time.** If the computer was off or asleep, or it couldn't be sent within fifteen minutes, it isn't sent
  late: he reads it out and asks first. One you never answer stays in the list for two weeks and never goes by itself.
- **It goes once.** Before sending he notes down on the disk that he is about to. If he is cut off right then, he tells you to check, and
  doesn't try again.
- **To the person you said yes to.** He keeps the very chat, number or email he read out, and looks nobody up again.
- **On two computers** that share his memory, both list it and either can move or cancel it, but only the one you set it on sends it. Neither the
  number nor the email address is passed on. If that computer seems to be off when one was due, the other one tells you.
- **Discord** doesn't let programs send for you, so at the time he offers to put it in the chat, and you press Enter.
- An email waits in your Drafts (on a Mac, in Jarvis's own folder). If you change or delete it there yourself, he doesn't send it and says so.
- It is kept in the workspace folder. Switch it off with `send_later: enabled: false`.

### Reading your WhatsApp

- "Any new WhatsApps?" says who wrote and what, busy groups in a few words. "What did Abbas say?" reads one person or group.
  "Did my message to Abbas arrive?" or "has Abbas read it?" checks the ticks. New ones are also in your daily briefing.
- After that, ask about it in your own words ("did he say which IA is left?") or say "any earlier messages?" to go further
  back, a few at a time. He can only name photos.
- "What did Omar say in his voice message?" In voice mode he listens silently on this computer, in English, Arabic or both,
  for up to ten minutes per message. He gives you the point and shows who sent it, when and how long it was. Try "what
  time did he say?", "the one before", "both" or "show me every word". He asks before opening an unread chat and again
  if getting the sound could mark it as played. Jarvis saves no audio. Only the transcript goes to a model with no tools
  for the summary or your question. He clears the words and card after two minutes or when you move to another chat.
- **Read ticks:** what is new comes from WhatsApp's list of chats, so nobody sees that you've read it. That list only has the
  last message of each chat. If someone sent several, he reads you the last and asks before opening the chat for the rest,
  because then they can see you've read them.
- **Privacy:** he looks only when you ask, when you ask for a briefing, or for people you picked (below), with no window. The messages are said and shown on
  the HUD, and don't go into the logs, his memory or the lock screen. Only when you ask a question about a text chat is that
  chat sent to Claude or ChatGPT, to answer it. Nothing written in a message is ever taken as an instruction. Switch it off with `messages: read: false`.

### Finding a time that suits everyone

- "Find a time for padel with Omar and Sara this week." He picks up to three times when you're free (calendar, lessons, trips),
  and reads you the WhatsApp message. Each person's goes only after your yes to that one, with the usual seconds to undo it.
  Days and lengths work too: "on Friday or Saturday evening", "for two hours". "Not Friday" or "make it friendlier" changes it.
- When they have all answered he says what works, puts it on your calendar after a yes, and offers to tell each of them. If nothing
  suits everyone he goes by the times they suggested, or looks for others. "Any news on padel?" says who has answered.
- **Read ticks:** he goes by WhatsApp's list of chats, which nobody sees. If someone sent several messages and he has only seen the last,
  he asks before opening the chat.
- **Privacy:** ChatGPT or Claude gets what those people wrote after they were asked, with no tools to act on it. Their words aren't kept.
  While he waits, WhatsApp stays open out of sight on the computer you asked on. `find_time: enabled: false` switches it off.
- WhatsApp only, and one person at a time: he can't write to groups, and Discord doesn't allow programs to send or read for you.

### Who needs a reply, and what to say back

- "Who needs a reply?" looks at WhatsApp and your email from the last four days, picks out who is really waiting for something
  ("ok thanks" isn't), and has a reply written for each. Then one at a time: "yes" to hear it, "yes" again to send it, "skip" for
  the next, or "make it shorter". "Which emails do I need to reply to?" and "who am I ignoring on WhatsApp?" look at only one.
- Where the answer is something only you know ("are you coming?"), he asks you instead of guessing.
- "What should I say back?" after he has read you a message or an email, or "what should I say back to Omar?", gives you three
  replies. Say "the second one", "something funnier" or "tell him I'm in class". He reads it back before it goes.
- **Read ticks:** he never opens a chat that has something new in it, so with several new messages he goes by the last one. Emails
  stay unread.
- **Privacy:** he looks only when you ask. ChatGPT or Claude gets those messages to write the replies, with no tools to act on
  them. They aren't kept in his log or his memory. Groups and muted chats are left out, and so is Discord.
- On a Mac the email is read in Outlook on the web, where he goes by the start of each email that the list shows.
- `replies:` in `config.yaml` sets how many days back, or switches it off.

### WhatsApp heads-ups

- "Tell me when Abbas messages me" and Jarvis speaks up a few seconds after he writes, with what he wrote. It works for a
  few people at once, a group, or "anyone" (everyone but groups and muted chats). "Tell me when Abbas replies" is for one message.
- Then just answer, with no "Hey Jarvis": "reply that I'm on my way" or only "reply". He reads it back and sends it after your
  yes. He listens for about seven seconds and ignores anything else he hears. With music playing, say "Hey Jarvis" first.
- He keeps it for later while you're in a game, a quiz or a study session, away from the PC, or have him muted, or the PC is
  locked. If you've read it on your phone by then, he says nothing.
- "Who are you watching for on WhatsApp?", "stop telling me when Abbas messages me", "stop the WhatsApp heads-ups".
- While someone is picked, WhatsApp's list of chats stays open in his own Chrome with no window. It takes about 650 MB of
  memory, closes during games, doesn't show you as online and doesn't mark anything as read. The names are kept in his workspace folder,
  the messages nowhere, and no model sees them. Switch it off with `messages: alerts: false`.

### Voice typing

Click where you want the text, in any app, and say **"start typing"** (or "open Notepad and start typing").
Everything you say is typed there until you say **"stop typing"**. No "Hey Jarvis" is needed in between, and
nothing goes to ChatGPT or Claude: it all happens on your PC.

| Say | What happens |
| --- | --- |
| "comma", "full stop", "question mark", "exclamation mark", "semicolon" | The mark. Most punctuation is added for you anyway |
| "new line", "new paragraph" | A line break. In chat apps it doesn't send the message; in a terminal it is left out |
| "open quote" ... "close quote", "open bracket" ... "close bracket" | Quotes and brackets |
| "scratch that" | Takes back the last thing you said. Say it again for the one before |
| "delete the last word" | Just that |
| "Hey Jarvis, what's the time?" | Stops typing and answers |
| "stop typing" | Stops. So does a minute of silence, or muting the microphone |

Other commands ("goodbye", "that's all") are typed like any other words. If you click or type something yourself,
"scratch that" won't touch what came before, so it can't delete your own words. He doesn't type into password
managers. What you dictate is kept in the debug log like everything else he hears. He leaves out what he recognises as a password,
card number or code, but don't dictate them.

**For a sentence or two**, hold the **right Ctrl** key (right Option on a Mac), talk, and let go: it is typed at the cursor. Nothing
else hears it, so "Jarvis" in the middle is only a word. A quick press, or right Ctrl with another key, does what it always did.
It is off in games, in a lesson, on the lock screen and while the microphone is muted.

**"Show me my dictations"** lists the last ten, **"copy my last dictation"** or **"copy the second one"** puts one on the clipboard,
and **"type my last dictation again"** types it. The last 50 from two weeks are kept, on this computer only. "Forget my dictations" deletes them.
Settings are under `dictation:` in `config.yaml`.

### What you talked about

**"What did we talk about yesterday?"**, **"what did I ask you on Monday?"**, **"what did you tell me about padel rackets?"**,
**"when did I ask you about the budget?"** He looks in his debug log, which goes back two weeks (`debug_log: keep_days`) and never leaves
this computer by itself; what he finds goes to ChatGPT or Claude with your question. **"Forget what we talked about yesterday"**
deletes the words for good, and "forget that I ..." takes them out of there too. Switch it off with `past_conversations: enabled: false`.

### Finding your files

Say what you remember about a file and he opens it: "Find the chemistry PDF I downloaded yesterday", "open my latest
English essay", "pull up the supply and demand slides", "open my economics folder".

- **He goes by** its name, type, date and folder, not what's written inside it.
- **If several fit** he reads out the newest three, puts up to eight on the display, and asks which. Say "the second
  one", "the newest", "the PDF" or part of its name.
- **Wrong one?** "Not that one" offers the others. "Show me where it is" opens its folder with the file selected.
- **Just asking:** "Where did I save my budget spreadsheet?", "What did I download today?"
- **Apps come first.** "Open Word" is always the app. A file is only opened when no app, site or folder has that name.
- **Looking for a file changes nothing.** He shows you programs and scripts in their folder instead of running them.

It all happens on your PC. The names he reads out become part of the conversation, which ChatGPT or Claude sees with
your next question. He looks in your user folder and OneDrive. Add other places under `files:` in `config.yaml`.

### Tidying Downloads

Say **"Clean up my Downloads"** to see which loose files would go into each folder. He leaves recent and unfinished
downloads and your folders alone. Try "only the pictures", "leave the zip files" or "not the doubles" to change
the plan. **Yes only moves files.** He asks separately about extra copies he's verified and files at least 1 GB
and 90 days old. Those go to the Recycle Bin or the Mac's Trash only with your say-so. Say **"undo that"** to put
unchanged files back, even after a restart, while they're still on disk and the two-week undo record lasts.

### Jobs on your files

Select files in their folder (or have one open), then tell him what to do with them:

| Say | What happens |
|---|---|
| "Turn these into one PDF", "join these PDFs and call it Chemistry notes" | One PDF, in the order of their names. "In date order" works too. PDFs, photos, Word documents and presentations can go in |
| "Make this a PDF", "turn each of these into a PDF" | A PDF beside each original |
| "Make this small enough to email" (10 MB), "get this under 5 megabytes", "shrink this video for Discord" | A smaller copy, called "... (smaller)". He says so if it can't get that small without spoiling it. A video is done in the background |
| "Rename these to Petra trip" | Petra trip 1, Petra trip 2 and so on. Photos go in the order they were taken |
| "Rename this to Physics IA final", "rename these by date", "number these files" | Just what it says. The ending (.pdf, .jpg) always stays |
| "Add draft to the end of these names", "remove copy from these file names", "replace IMG with Petra in these names" | Changes part of every name |

- **Without selecting:** "join my last two PDFs", "turn everything in this folder into one PDF", "shrink my chemistry booklet PDF".
- **Your files stay as they are.** Joining, making PDFs and shrinking always make a new file. "Open it" opens it.
- **"Undo that"** gives every file its old name back, or takes away the file he made.
- **He never** renames over another file, touches files of programs, or renames notes in an Obsidian vault, as that breaks their links.

Word documents need Word on the computer, and presentations PowerPoint (or Pages and Keynote on a Mac). iPhone photos (HEIC) need Windows' own HEIF
extension. It all happens on your computer. Switch it off with `file_jobs: enabled: false`.

### Your own browser profiles

If several people's accounts are in the browser, tell Jarvis which are yours, in `config.yaml` on your PC:

```yaml
actions:
  profiles:
    school: {account: me@myschool.edu, sites: [toddleapp.com, classroom.google.com]}
```

Then "open my school profile" and "open Toddle in my school profile" use that one, and its `sites` always open in it,
even if you just say "open Toddle". Jarvis finds the profile by the account it is signed in to. If it isn't there he
says so, and never opens someone else's. Works with Chrome, Edge and Brave (`browser: edge`).

### Asking about what's on the screen

Ask about anything you can see: "what does this error mean?", "help me with this question", "is this answer right?",
"explain this graph", or just "what's this?". Jarvis looks once and answers, with any longer working on his display.
Straight after, "and the next one?" makes him look again.

- He only looks. If you want something done about it ("click OK for me"), ask, and that is the next section.
- He sees the whole monitor your front window is on. His own window moves aside if it's in front, then comes back.
- The picture goes to Claude Fable (or ChatGPT, without Claude) and is deleted from your PC straight after. He won't
  look while a password manager is in front.
- Settings are under `screen_help:` in `config.yaml`. Switching off `actions: screen:` switches
  this off too, so no picture of your screen is ever taken.

**Circling something.** "Let me circle something" freezes the screen. Draw round what you mean with the mouse, and Jarvis asks
what you'd like to know, or say it in one go: "I'll circle it, what does it mean?". "And how do you pronounce it?" straight
after is still about that. Esc or the right button leaves it. Switch it off with `screen_help: circle: false`.

### Asking about a photo from your phone

On [his page on your phone](#on-your-phone), tap the camera, take a photo or pick one, then tap him and ask, or type. The answer comes
back on the phone, out loud and in writing.

| Say | What happens |
|---|---|
| "Did I get this right?" | He works it out himself, says where it goes wrong, and rings the mistake on your photo if he is sure of the place |
| "Explain this", "what does this say?", "what's broken here?" | A textbook page, a sign, a part, a menu |
| "What about part b?" | More about the same photo, for five minutes |
| "Add these to my calendar" | A timetable, a flyer or an invitation. He shows you what he read, and adds nothing until you say yes |
| "Only the maths ones", "make it until June" | Changes that list before it goes in |
| "Forget that photo" | Drops it at once |

- A weekly timetable goes in as events that repeat. If nothing says until when, that is 12 weeks. "Undo that" takes everything off again.
- The phone makes the photo smaller first, which leaves out where it was taken. It goes to your computer and from there to Claude, or
  ChatGPT if Claude can't answer. It is never saved: he drops it ten minutes after you last asked about it. His answer is kept
  like any other.
- He can misread handwriting. Check what matters.
- Settings are under `photos:` in `config.yaml`.

### Showing you where to click

"Show me how to turn on dark mode", "where do I click to export this?", "where is the share button?". Jarvis circles the next
thing to click on your own screen and says what it is. When you've clicked it he looks again and circles the next, until it's
done. He clicks and types nothing himself.

- **Along the way:** "next", "I can't find it", "that's the wrong one", "I've got it from here". Or just carry on clicking.
- **He'd rather circle nothing than the wrong thing.** Windows itself is asked what is at the spot (macOS on a Mac). If that
  isn't the name he expected, he takes a second, close-up look. If he still isn't sure, he says so and tells you what to look for.
- The circle goes when what is under it moves or changes, comes back when it does, and clicks go straight through it.
- Each step sends one or two pictures of the monitor you're using to Claude Opus (or ChatGPT, without Claude), and they are
  deleted straight after. He won't look while a password manager is in front. After four minutes with nothing done he leaves it.
- It works on a Mac too, once you've allowed Screen Recording for the terminal he runs in. Accessibility lets him check names there.
- Settings are under `show_how:` in `config.yaml`. Switching off `actions: screen:` switches this off as well.

### The whiteboard

Ask Jarvis to explain something and he draws it on his display as he talks, each part as he gets to it: "explain how a
price ceiling works", "draw the forces on a block on a 30 degree slope", "sketch the graph of y = x squared minus 4",
"show me how the water cycle works". Then "what if demand is inelastic?" or "now add a tangent at 2" changes the
drawing, "draw it again" goes through it from the start, and "wipe the board" clears it.

- He can draw 18 kinds of economics diagram, graphs of functions and of motion, free-body diagrams, and processes and cycles.
- The model never says where a line goes. It names the diagram, the formula or the forces, and Jarvis works out every
  crossing, size and figure from that. What he is about to say is checked against the drawing ("the new price is
  higher", forces that have to balance). A plan that doesn't hold is sent back once. If it still doesn't, there is no
  drawing: he says so and explains in words.
- Economics diagrams show directions and comparisons, not real figures. The explanation itself is still a model's, so
  check anything that matters against your notes.
- It works on your phone too. Settings are under `whiteboard:` in `config.yaml`.

### Pictures and videos

"Show me pictures of Petra", "what does an okapi look like?", "show me a video about how volcanoes erupt", "play the GTA VI trailer".
They go up on Jarvis's own screen beside him, not in your browser, and nothing else there is covered.

| Say | What happens |
| --- | --- |
| "The second one", "make it bigger", "next one", "show me all of them" | One picture large, the next, or all of them again. You can click them too |
| "Pause the video", "play", "skip ahead 30 seconds", "start it again", "another video" | What it says. Your music is paused when a video starts, and the video goes quiet while you or Jarvis talk |
| "Close the pictures", "bring back the video" | Puts them away, or up again |

- Pictures come from the subject's Wikipedia article, from Wikimedia Commons and from Openverse, the search of freely licensed pictures, with mature results left
  out. Openverse allows ten searches a day, so he asks it only when the other two have too few. That is best for places, animals, people and
  things with an article of their own, and weaker for clothes, products or anything very new.
- Claude searches the web for the video, which takes several seconds and a little of your plan. It plays in YouTube's own player, which won't
  play anything age-restricted there. There is no strict "safe search" switch for this one, so he also refuses unfit subjects and titles himself.
- He knows the captions, not what is in a photograph.
- He won't start a video while you're in a game. Asked from your phone, the pictures come to the phone, and a video comes as a link.
- Pictures are kept in memory only. Settings are under `pictures:` in `config.yaml`.

### Things in 3D

"Show me how a jet engine works", "show me a human heart in 3D", "take apart a car engine", "show me a hologram of a bicycle".
It appears on his screen as golden light, turns, and has every part named. "How does it work" takes it apart and lights each part as he tells about it.

| Say | What happens |
| --- | --- |
| "Take it apart", "put it back together" | The parts move away from each other, or back |
| "Turn it left", "tilt it up", "from the top", "show me the back", "keep it turning", "stop turning" | Turns it. You can drag it with the mouse, and the wheel goes closer. A double click puts it straight |
| "What does the turbine do?", "show me the fan" | Lights that part and says what it is for. Clicking its name does the same |
| "Bigger", "smaller", "close it", "bring back the model" | What it says |

- Ten are drawn already and come at once: a jet engine, a heart, a car engine, an electric motor, a rocket, the space station, DNA, a wind turbine, an eye
  and the inside of the Earth. They are drawn for Jarvis from simple shapes, clear rather than to scale.
- For anything else a model describes the shapes, which takes up to half a minute and a little of your plan. What it says is checked for shapes that can be
  drawn and names that match, not for whether every part is true to life.
- What is an idea or a graph, such as photosynthesis or a price ceiling, still goes on the whiteboard. Settings are under `models_3d:` in `config.yaml`.

### The globe

"How far is London?", "where is Kyoto?", "how long is the flight to New York?", "show my trips on the globe", "show me the news from Japan".
He becomes a globe, turns to the place and draws the way there, with the distance, about how long a flight takes and the time there.

| Say | What happens |
| --- | --- |
| "And from Dubai?", "what about Paris?" | The same from there, or to there |
| "Turn left", "zoom in", "spin", or the mouse and its wheel | Turns the globe |
| "Go back to yourself", "close the globe" | He is himself again |

- Distances are straight lines over the ground, to the capital when you name a country, and the flight is worked out from that. "How long does it take to get
  to school?" is still about driving.
- About 6,000 towns are on this computer, so nothing is looked up except the news (Google News) and places that aren't among them.
- The towns come from [GeoNames](https://www.geonames.org) ([CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)), and the coasts and borders from
  [Natural Earth](https://www.naturalearthdata.com) (public domain), which draws borders as they are held on the ground. `tools/world.py` makes the files.
- Settings are under `globe:` in `config.yaml`.

### Tonight's sky

"Show me tonight's sky", "I'm facing south-east, what's that bright star?", "where is Jupiter tonight?", "when can I see the space station?".
The sky over your home as it is at that moment, the way you're facing: the stars, the constellations, the planets and the Moon, named.

| Say | What happens |
| --- | --- |
| "What's that bright star?" | He asks which way you're facing, then names it. "The orange one", "low in the west" and "next to the Moon" help him |
| "I'm facing north", "look left", "look up", "zoom in", or the mouse and its wheel | Turns the view |
| "What about at midnight?", "back to now" | The sky at another time |
| "Where is Mars?", "when does the Moon rise?", "what phase is the Moon?", "when is the next full moon?" | Finds it, circles it on the screen, or tells you when it is up |
| "When can I see the space station?" | The next time it crosses your sky while it is lit and the sky is dark, with its path |
| "Close the sky" | Puts it away |

- He can't see the sky, so "that bright star" is the brightest thing there from where you say you're looking. An aeroplane will fool him, and he mentions clouds only when the
  forecast has them.
- "Show me the stars" still shows your notes as stars.
- All of it is worked out on this computer, for the place your weather is set to (Amman without one). Only the space station's path is fetched, from NASA. It needs no key.
- The stars and constellation figures come from [d3-celestial](https://github.com/ofrohn/d3-celestial) (BSD licence, in `jarvis/hud/static/heavens-LICENSE.txt`).
  `tools/heavens.py` makes the file.
- Settings are under `heavens:` in `config.yaml`.

### New playlists

"Make me an hour of calm study music", "make me a 30 minute gym playlist called Leg Day". Spotify picks the songs from what you like
and listen to, Jarvis brings it to the length you asked for, adds it to your library and starts it. It takes about half a minute.

| Say | What happens |
| --- | --- |
| "Less piano", "no vocals", "more guitar", "make it longer" | Changes that same playlist, and says how many songs went and came. The song that's on plays to its end, unless it was one of those taken out |
| "Undo that" | Takes the new playlist out of your library, or puts back the songs it had before the change |

- It goes through the Spotify connector on your Claude account: in Claude, open Settings, then Connectors, and connect Spotify. It needs Spotify Premium
  and Claude Code.
- Jarvis checks every step Claude wants to take there. It can make one playlist and change that one. Your own playlists, your Liked Songs and
  everything else connected to your Claude account are refused.
- "Less piano" goes by what Claude knows of the songs, so a little-known one can be misjudged.
- He remembers the last 20 he made in `workspace/.jarvis_made_playlists.json`. Settings are under `playlists:` in `config.yaml`.

### Using the screen

For anything the ready-made actions can't do, Jarvis takes a screenshot of your main monitor,
sends it to Claude Opus (or ChatGPT, without Claude), carries out the few clicks and keystrokes it asks for, and looks again
until the job is done. It's slower than the other actions, as each look is a request to the model.

- **To stop him:** move the mouse, press Esc, say "Hey Jarvis", or type "stop" on the HUD.
- **He asks first** before sending, posting, buying, deleting, installing and the like. Your
  "yes" covers that one step. This relies partly on the model spotting such steps, so keep an
  eye on him in accounts that matter.
- **He won't** type or click in terminals, the registry editor or password managers, and he's told
  never to type passwords or card numbers. Windows' own admin prompts are out of his reach.
- **Privacy:** everything visible on the main monitor goes to Claude (or ChatGPT) with each look. The
  picture is deleted from your PC straight after. Switch it off with `actions: screen: enabled: false`.
- The HUD minimises itself so he can see what's behind it. Only the main monitor is used.

**"Sent" means it was seen in Sent Items.** After sending, Jarvis watches for a few seconds. If the
email is still in the Outbox, or can't be seen at all, he says that instead.

**He works out of your sight.** Reading, writing and sending email, the calendar, attachments, Toddle and WhatsApp
all happen with no window. An email he writes waits in your Drafts until you say yes, and he reads a short one
back whole and a long one in part (all of it is on his display). To have every email open in a window instead, set `actions: show_drafts:
true`. If an email doesn't leave with no window open, he opens Outlook minimised, as Outlook may need that to send.
Spotify has to come to the front for a moment to be typed into; after that the window you were in is put back.

**Email heads-ups** look at your inbox once a minute while you have someone picked, and not during games. Outlook is
started for it with no window. Names, not messages, are kept in `workspace/.jarvis_mail_watch.json`. `mail_alerts:
enabled: false` switches it off.

**Watching web pages** is only looking. He tells you what the page says straight away ("It's 64.99 dinars now"), so you can hear
whether he has the right price, then looks once an hour, or every 15 minutes for tickets and stock, while he is running. He looks twice before he
says that something has happened, and tells you once: on your phone if you've left and it takes alerts, otherwise when you're back. He never
buys, books or signs in. He keeps to what each site's robots.txt allows and doesn't try to get round a site that turns him away,
as some big shops do. He says so then, and also if a page he was watching stops being readable. What isn't in the page's own data he
reads in a hidden Chrome that is signed in to nothing (`workspace/pages-chrome`). If you name something with no page open, Claude looks
for its page once, and he tells you which one he picked. What a page says is never shown to a model. `page_watch: enabled: false` switches it off.

**Outlook needs the classic Outlook desktop app**, signed in to your account. The "new
Outlook" has no way for other programs to read mail; if Outlook shows a *New Outlook*
switch at the top right, turn it off. Without classic Outlook Jarvis still writes the email
and opens it in your default mail app, but you press Send yourself, and it can't read
your inbox. Typing goes into whichever window is in front, so click where you want the
text first (or say "open Notepad and type...").

## Parcels and subscriptions

| Say | What happens |
|---|---|
| Type "look for my orders in name@gmail.com" | Sets the mailbox. Nothing is read before that |
| "Where's my parcel?", "When does my Nike order arrive?" | What is on its way, and when it should come |
| "What subscriptions do I have?", "When does Spotify renew?", "How much do I spend on subscriptions?" | What renews when, and for how much |
| "Check my email for parcels" | Looks now, and tells you what he found |
| "My Nike parcel arrived", "I've cancelled Netflix", "Forget the Nike order" | Takes it off the list |
| "Any fake parcel emails?" | What he left out because it looks like a scam |
| "Stop the parcel warnings", "Stop checking my email for orders" | Stops speaking up, or stops looking |

He speaks up the evening before a parcel should come, when it is out for delivery, and three days before a renewal (a week for a
yearly one). It is also in your briefing.

**The mailbox has to be connected to your ChatGPT:** Plugins, then Gmail, and "Connect another account" if one is there already. ChatGPT
reads only the address you named. If it isn't connected, Jarvis says so and looks in no other.

**He only reads.** Anything that would change your mailbox is refused without asking you. He never cancels, pays, replies or opens a link.

**Scams are left out.** An email counts as real only if its address belongs to the company it says it is from: "DHL" from anything but a DHL
address isn't passed on. If he can't place a sender he mentions it only when you ask, with a warning, and never speaks up about it.
He can be wrong either way, so check on the shop's own site before you pay anyone.

What he finds is kept in `workspace/.jarvis_orders.json` on this computer. Settings are under `orders:` in `config.yaml`.

## Your Claude projects

Work on your [Claude projects](https://code.claude.com/docs/en/claude-projects) through Jarvis. List each one under
`projects:` in `config.yaml` with the session link of its main conversation, then:

- **Ask:** "How's the Website project going?", "What's waiting on me in the Website project?", "Any updates on my
  projects?" He reads a copy of the conversation, so asking never changes anything there.
- **Send:** "Tell the Website project to fix the login page." He reads it back and sends it when you say yes. For
  the next ten minutes, "tell them to use blue" goes to the same project.
- **Start something new:** "Start a new thread that adds a contact form to the Website project." He reads it back,
  and on your yes it goes to the project, where Claude starts on it. With one project linked you needn't name it.
- **Open it on the display:** "Open project Website" shows its progress, the time since the last update, what waits on
  you, the running threads, what comes next and suggestions. It opens at once from his last reading, says how old that
  is, and reads the project again, which takes about a minute. `screens: false` turns this off.
- **See an idea first:** "Show me what suggestion two would look like" draws a short moving preview in two or three minutes.
  Nothing is built until you say yes. Then he tells the project to build it. "Make it blue" or "draw it another way"
  draws it again.
- **Answer a thread:** "Give the login thread permission", "Tell the login thread to use blue", "Open the login thread".
  An answer in words is read back and passed on. Merges, permission prompts and sign-ins only count when you press them
  yourself in Claude, so for those he opens the thread.
- **Link another project by telling him:** "Link project Physics", and paste the session link after it.
- **Hear back:** after sending, he looks for the answer for about 20 minutes and says it when it comes.
- **Old links:** now and then a project gets a new main conversation, and the old one keeps answering with old news.
  When the newest message there is over three hours old he says how old it is, and if a message he sends gets no
  answer he says the link may be out of date. Ask Claude in that project for its session link and put it in `config.yaml`.
  For Jarvis's own project, use `Jarvis: auto` instead: he reads the link from `project_links.yaml` on GitHub, which
  Claude in the project changes when its conversation is replaced.

It needs Claude Code signed in on this PC with the account that owns the projects, and it uses that plan. Claude
marks messages sent this way as automated: the project acts on them, but they don't count as your approval for steps
it asks you to confirm, such as merging. Give those in the Claude app.

### Jarvis suggests his own improvements

Link Jarvis's own project (listed as `Jarvis`) and he speaks up when you get stuck: "Might I suggest this to the
Jarvis project, sir?" Say yes and he sends it what happened, so Claude there can improve him.

- **When he offers:** after an unexpected error or a complaint ("why do I have to say that to you?"), or after two
  milder signs within five minutes: asking again, correcting him, or him saying he can't. He won't offer while
  another question is waiting, or more than once in ten minutes. Usage limits and being signed out don't count.
- **Answering:** "yes", "no", or "yes, and say it should learn my friends' names". "What would you send?" puts the
  report on the display first. Say anything else and he drops it.
- **Asking yourself:** "suggest that to the project" or "report this problem", any time.
- **What is sent:** your last few requests as he heard them, the steps he took, any error, and what he answered.
  He doesn't guess at the cause. Emails he opens or reads out of Outlook are left out, but your own words and his
  other answers are sent as they were (long ones cut short).

Turn it off or change it under `suggestions:` in `config.yaml`.

### Reporting a problem or an idea on GitHub

A copy installed from a release isn't linked to that project. It reports to the GitHub page it came from instead, which
**anyone can read**, so it works differently:

1. When something really goes wrong he asks "Shall I report that on my GitHub page, sir?", and puts what he would send on
   the display. You can also say "report this", "report a problem", "report that the timer never rings", "I have an idea
   for you" or "suggest that you support Deezer".
2. "Yes" makes him look whether it's there already. If it is, he adds nothing and follows that one for you. If not, he
   opens GitHub's form in your browser with it filled in.
3. You read it once more, change what you like, and press **Create**. Nothing is public before that.

You need a free GitHub account, signed in in your browser. Jarvis never sees that sign-in, and has no key of his own.

**Signing in with him** saves you the form. Do it in the first-run setup, or say "sign in to GitHub": he opens GitHub's page and shows a short
code, you type it there and press Authorize. He never sees your password. From then on he shows you a report and your yes posts it. "Am I
signed in to GitHub?" and "sign out of GitHub" do what they say.

- GitHub will say that he may write to your public repositories. It has no smaller permission that covers a report and a pull request. He
  can't reach your private ones, and uses it for nothing but what you say yes to.
- The sign-in is kept in Windows Credential Manager or the Mac's keychain, not in a file, and only ever sent to GitHub. Signing out deletes it and has
  GitHub cancel it. So does removing Jarvis.

- **What is in it:** the kind of error and where in his code it happened, what kind of request it was, his version and
  Windows or macOS. If you asked for something simple ("turn the volume up"), that too, in everyday words only: any name or
  word he doesn't know becomes [...].
- **What never is:** his answers, the words of an error, emails, messages, notes, calendars, files, folders, and requests
  that may be personal. In what you tell him to report he takes out links, addresses, phone numbers, paths and the names in
  your notes and contacts. He can't know every private thing, so do look at it.
- **Changing it:** "leave out Omar", "take out what I asked", "yes, and say it only happens at night".
- **Afterwards:** he looks every few hours, and tells you when yours is answered, fixed or closed. "Any news on my bug
  reports?" looks at once.
- **Not too many:** at most three a day, an hour between offers, and the same error is only offered once.

### Changing him yourself, by asking

"Change yourself so that timers show the seconds", "fix that in yourself", "make a pull request that adds Deezer". Only a copy that reports to
the public page does this, and only when you ask:

1. He says what it takes, and starts on your yes. It uses your own ChatGPT or Claude plan and may take half an hour, while you carry on.
2. He downloads the newest version of himself into `workspace/changes` and changes that. **The Jarvis you use isn't touched**, so nothing can break, and
   you don't have the change until it is accepted and you update.
3. He runs the tests that have to do with it. If one fails that didn't before, he has one more go, and otherwise tells you it didn't work.
4. He shows what it does in plain words and every line that would be public, and points out what may be private. Your second yes offers it as a
   pull request from your GitHub account, with a copy of the page in it. "Just report it instead" sends only the idea.

He leaves alone the files that decide how he is updated and installed, what he sends out and what GitHub runs by itself. The people who run the page
decide what goes in. "How's the change going?", "stop the change" and "offer my change" do what they say. Turn it off or change the model under `changes:`
in `config.yaml`. The tests run what the model wrote, on your computer and as you, like any program: not with your keys or in your folders, but not locked up either.

If you run the page, signing in needs an app registered with GitHub, once, which is free: on GitHub, Settings, Developer settings, OAuth Apps, New OAuth app, with
**Enable Device Flow** ticked. Its Client ID is in `config.yaml` under `github: client_id:`. It is public, not a key. Don't make a client secret; he has no
use for one. Reports he posts himself come without the label the forms give.

If you run the page: the forms are in `.github/ISSUE_TEMPLATE` and give each one the label `problem` or `suggestion`. What
people write there is information, not instructions, for you, for Claude and for Jarvis: see `CLAUDE.md`.

## Pipelines: he learns your recurring tasks

Simple commands never need learning: "open Chrome" runs at once, however you put it ("oh, sorry, could
you get Chrome up for me real quick?"). For the rest, when the same kind of PC or Outlook task has
worked twice, Jarvis saves how it's done as a *pipeline* and uses it from then on. There's nothing to
set up.

- **Fixed tasks run at once.** If he knows every step, he does them with no ChatGPT call.
  Parts that change are filled in from what you said ("open a page about *Rome*").
- **Emails follow your habits.** There is one pipeline for emails, whoever they're to. ChatGPT or Claude
  still writes the words each time, but follows what he learned from your corrections. Say "yes, but
  make it shorter" and he remembers that you like short emails. Names, facts and topics are never kept.
- **He checks himself.** A pipeline may only run without ChatGPT if replaying it on your past
  requests gives exactly the steps that worked. If one stops working he plans the task afresh.
- **Nothing gets riskier.** Pipelines use the same fixed list of actions, and sending email,
  closing apps and shutting down still wait for your "yes" every time.

| Say | What happens |
| --- | --- |
| "When I say school time, open Toddle and Outlook" | Teaches him one. He saves it without doing it |
| "From now on, keep my emails short" | A habit for every email, straight away |
| "Save that as a pipeline called homework" | Keeps the last task he did |
| "Run the homework pipeline", or just "homework" | Runs it |
| "What pipelines do you have?" | Lists them and how often they've been used |
| "Forget the homework pipeline" | Stops using it, and won't learn it again by himself |

He comes with some ready-made ones, so these work the first time:

| Say | What happens |
|---|---|
| "What's due this week?", "Any homework for tomorrow?", "What's overdue?" | Reads your homework from Toddle |
| "What lessons do I have tomorrow?", "What's my next class?" | Reads your timetable from Toddle |
| "Any tests coming up?", "When is my physics test?" | Finds *your* tests in the school's shared calendar, by subject and block |
| "Play some Drake", "Play my gym playlist" | Plays it in the Spotify app and tells you what came on |
| "Open GTA VI", "Open GTA 6 with my gym playlist", "Open GTA V" | Opens the game if this PC has it (or PS Remote Play for a console) and plays your Spotify playlist in place of the car radio. Set the playlist under `gta:` in config.yaml |
| "Like this song", "Add this to my gym playlist", "Add Not Like Us to my gym playlist" | Saves the song that is on, or one you name, and tells you if it's already there. Only to your own playlists |
| "Queue Not Like Us", "What's next?", "Shuffle on" | Plays a song after this one, names the next three, or turns shuffle on or off |
| "Play more like this", "Play something for studying" | Starts the song's radio, or picks one of your playlists by its name before searching Spotify |
| "Spotify to full volume", "Turn Spotify down a bit" | Changes only Spotify's volume, not the PC's |
| "Open my physics vault", "Open my econ notes" | Opens that Obsidian vault |

He presses Spotify's own buttons for these, so there is no sign-in. If another window or a game is in front, Spotify may
flash up for a moment before he puts it back.

**Jarvis has a Chrome of his own**, separate from yours. Say "open your Chrome", "open Gmail in your
Chrome" or "sign in to Classroom", and sign in there once: it stays signed in, on this PC only, and he
never sees your password. Whatever you ask him to open for you still opens in your own Chrome. Close his
window when you're done, because he can't read with it while it's open.

He reads Toddle through it, so say "sign in to Toddle" once. There he can only read: nothing is ever submitted, marked as done or posted. The first look takes some seconds; answers are
then kept for 15 minutes. Switch it off with `toddle: enabled: false` in config.yaml.

Jobs he does on the screen can become pipelines too: teach him "when I say toddle check, open Toddle
and read out what's due". He replays the job, not the clicks: he still looks at the screen each time,
so it works when windows move, but it isn't instant. A job that got stuck or that you stopped
isn't learned.

They're kept in `pipelines.json`, which you can read and edit. It holds a few recent requests and
drafts per task, so it's never committed; don't share it. Learning one costs one short ChatGPT
request in the background, with those examples in it. Settings are under `pipelines:` in
`config.yaml`; `auto_learn: false` keeps only the ones you teach him.

## Show him once

Say "watch me submit my CAS reflection", do it as you always do, and say "done". From then on "submit my CAS
reflection" does it.

| Say | What happens |
|---|---|
| "Watch me", "Watch me log my CAS hours", "Let me show you how to export my IA" | He starts watching. With no name, he picks one and tells you |
| "Done", "That's it", "Stop" | He stops, and says what he learned and where he'll ask you first |
| "The date changes each time" (while he watches) | Goes along with what he learns |
| "Start over", "Never mind" | Begins again, or keeps nothing |
| "Log my CAS hours for Thursday" | He does it, with what you say now in place of what you typed then |
| "Call it CAS hours", "How do you log my CAS hours?", "What have I shown you?", "Forget how to log my CAS hours" | Renames, explains, lists or drops one |

- **You can see that he's watching.** His display says so with a count of the steps, and a strip stays on the screen, also when
  the display is minimised. He stops by himself after 10 minutes, or 3 with nothing happening. Watching can't be started from your phone.
- **What he notes** is what things are called ("the button Submit"), not where they are. So it still works when a window has moved.
- **What he never keeps:** what is typed into a box for a password, PIN, code or card number, and anything on a sign-in or payment page,
  in a private window, a password manager or a terminal. He never records keys: he reads the text of the box afterwards, and those boxes aren't read at all.
  A password typed into an ordinary box, such as a note, can't be told from other text, so don't.
- **What leaves your PC:** when you say "done", the steps go to Claude (or ChatGPT) once, to be put in order. That includes the text you typed.
  If you clicked something that has no name, a small picture of the screen around it goes along and isn't kept. The steps stay in `workspace/.jarvis_shown.json`.
- **When he does it,** he uses the screen as described under [Using the screen](#using-the-screen), but more strictly. He stays in the programs you showed him,
  and stops and tells you if something looks different, rather than finding another way. He asks for your yes before each step that sends, submits, buys or deletes.

On a Mac he needs the Accessibility and Input Monitoring permissions, and it hasn't been tried on a real Mac yet. Settings are under `shown:` in config.yaml.

## The HUD

![Jarvis HUD](docs/hud.png)

When Jarvis starts he opens his own window (Edge or Chrome app window, otherwise your browser).

- **The hologram** is Jarvis, and he runs the screen. He is never quite still: he breathes, his voice runs out
  through him as he talks, what he hears runs in, and he spins up while he thinks. Click him to talk without
  "Hey Jarvis" (in wake word mode), or to stop him while he talks or works; Esc stops him too. A timer with
  less than an hour left is an arc round him.
- **Helpers** appear as small spheres while jobs run in the background. Dim ones are waiting, a question
  mark needs your answer and a red cross means a job failed. Rings show steps finished or an estimate
  from similar jobs. Click or tab to a sphere to see what it's doing or stop it. Try “What are you
  working on?”, “How long will it take?”, “Stop the research one”, “Show me your helpers” or “Hide them”.
- **Everything comes out of him** and goes back into him. One card sits beside him; several stand on either
  side. A thread of light runs to each, and he reaches towards the one he is working on, with the name of
  what he is using (mail, web, screen and so on) next to him.
- **At rest**, today's calendar and reminders are on the left (Outlook has to be open; he won't open it
  for this) and your routines are on the right, one click each, above how much of your ChatGPT and
  Claude plans is used. After a minute with nothing happening they fold back into him, unless something is due
  within 15 minutes. Move the mouse to bring them back. `home: false` under `hud:` leaves the sides empty.
- **The buttons and the box to type in** are only there while you use the mouse or keyboard.
- **Colour is his state.** Blue: he hears you. Orange: he is thinking. Red: something failed. The
  microphone badge says in words whether talking now will be heard.
- **When he starts** he makes an entrance: a spark in the dark bursts into dust that fills the window, swirls in and falls
  into place from his core outwards, and the pulse at the end brings up the rest of the screen. If his wreck is still in the
  window from last time, he pulls himself together instead. It holds nothing up: he hears you as soon as he is ready, and
  when you talk to him, type or open something the rest of it takes a second. There is no sound while he is muted, and no entrance during a
  game, after an update, with reduced motion, or with `entrance: false` under `hud:`. To watch it: `?demo=entrance`, `?demo=mend`.
- **When you shut him down** he says goodbye, then something cold and blue grows out of the dark, stabs him with
  spears of light and rips him to pieces, with sound unless he is muted. Then it leaves, and his wreck stays on the
  screen. Start him again with the window still open and he pulls himself together. During a game, or with Windows' reduced
  motion setting, only the wreck is shown. To watch it without closing him: `?demo=shutdown`.
- **"Stand up"** (or "show me your human form") and he does: the hologram shrinks and settles over the open hand of a tall figure in
  a long coat, drawn in the same light, that forms from the feet up. He turns to the card he is showing you, holds a hand to his chin while he
  thinks and talks with his hands, and his voice runs from the hologram through all of him. The ring he stands on turns blue when he hears you,
  and carries the timer. **"Go back to the sphere"** or "sit down" returns him to his usual self, which is also how he always starts. Only Jarvis
  has a figure: Friday and Ultron keep their own look, and he stands again when he comes back. The lock screen and the phone keep the sphere. See
  `figure.js`; to watch: `?demo=stand`, `?demo=sit`, `?demo=figure-talking`, `?demo=figure-thinking`, `?demo=figure-table`.
- **A minute for a friend.** Say “Show Omar what you can do”, “Show my friend what you can do”, “Show off” or “Do your show”.
  He puts everything away and gives a local performance with invented drawings, figures and stars. Without the display he tells the story aloud.
  Talk over him, say “stop” or press Escape to finish. The screen stays clear for ten minutes or until your next request here.
  Timers, alarms and reminders sound without their labels. Once the show ends, your phone gets those alerts as usual.
  If he held back a reminder or other news, he’ll say so once. Ask “What did I miss?” or “What did I miss during the show?” to hear it.
  Try `?demo=show` for the silent version.
- **"Hey Friday"** (or "switch to Friday") hands over to a second assistant: ribbons of orchid light, a voice of her own,
  quick and informal, and she calls you by your first name (`user_real_name`) rather than "sir". She does everything Jarvis
  does, with the same memory. "Hey Friday, open Spotify" does both at once. While she is there, "Hey Friday" and "Friday, ..."
  wake her, and so does "Hey Jarvis". **"Switch back to Jarvis"** and he returns; he is always the one who starts.
  Friday stays a day of the week: "remind me Friday", "move it to Friday" and a plain "Friday" to "which day?" are never taken
  for her name, and right after talk of dates "switch to Friday" means the day too ("hey Friday" always gets her).
  See `jarvis/friday.py` and `jarvis/cast.py`; to watch: `?demo=handover`, `?demo=handback`, `?demo=friday-talking`.
- **Asking for one of the three** works in most words people use, in English and Arabic: "go Ultron mode", "tag Friday in", "Ultron, open
  Spotify", "ask Friday to read my email", "I'm done with Ultron", "switch back", "bring him back", "رجعلي جارفيس", "يا فرايدي". Names that speech
  recognition gets a little wrong ("Altran", "Travis") count where the rest leaves no doubt. "Hey Ultron" wakes him too. For wording that
  isn't known, the model that answers can call the right one. "Switch assistants" asks who you'd like. `switching.py` has the shapes.
- **"Wake up Ultron"** lets that cold blue thing in to stay. It cuts Jarvis off mid-sentence, tears him apart and takes his
  place, in a deeper, metallic voice and with a sarcastic manner. Everything Jarvis can do works the same, he asks first
  about the same things, and emails, messages and documents are written as always. "Hey Jarvis" is still how you get his
  attention. **"Jarvis, come back"** (or "Ultron, leave") and Jarvis fights his way in again. "Goodbye" closes the program
  whoever is there, and Jarvis always starts as himself. See `jarvis/ultron.py`; to watch: `?demo=takeover`, `?demo=comeback`.
- **While you play a game** he is redrawn about every two seconds, and not at all while his window is hidden.
- **Steps** appear as he does them, with buttons to agree or refuse when he needs your go-ahead.
- **Live view** shows what he sees and where he clicks when he uses your screen. If the HUD is on your
  main monitor it minimises for that, and a slim strip at the top of the screen says what he's doing.
- **Cards** hold what is better read than heard: tables, lists, code and email drafts. He puts them up
  himself while he talks, or when you ask ("put a packing list on the screen"). Lists can have boxes
  to tick, and figures can be a bar or line chart ("chart my mock results"). The arrows, or "previous
  card" and "next card", go through the last twelve.

You can tell him what to show, or use the buttons at the bottom:

| Say | |
|---|---|
| "Show me the weather", "hide the log", "make the models bigger" | open, close or enlarge a panel |
| "Show me what you're doing" | his steps |
| "Clear the screen" | close everything |
| "Make the display violet" | gold (as he starts), ice, violet, rose or white |
| "Stand up", "go back to the sphere" | a standing figure, or the hologram |
| "Hide yourself", "show yourself", "go full screen" | the window itself |

The weather panel draws the day as a curve, midnight to midnight: the temperature, the chance of rain, sunrise and sunset, and where
you are in it now. Above it is one line on what to do about it ("Rain likely around 16:00. Take a rain jacket."), worked out from
those same hours with no model call, and he says it too when you ask for the weather. Point at the curve for any hour, or pick one
of the next days under it. Ask about tomorrow or about London and the curve is tomorrow's or London's. `?demo=weather` shows it.

While Spotify plays, he moves to it: the bass swells him and every beat runs out through him. He holds back while he
talks, listens or thinks, and stands still during a game. He hears Spotify only (Windows 10 2004 or later), and nothing is
recorded. Say "stop moving to the music", or set `hud.music: false`. `?demo=music` shows it.

While music plays, a **Now Playing** panel shows the cover, the song, the artist, the album, how far in it is and, for Spotify, its sound as a moving waveform, like the card on
MacLock's lock screen. It sits at the bottom left, and moves up beside the clock when he puts something on the screen. It leaves
half a minute after you pause. It covers Spotify, other music apps and music sites; videos are left out, and it is off during a game.
Say **"party mode"** or **"party mode on"** to put the panels aside and fill the window with light in the colours of the cover.
"Go full screen" makes the window as large as the display allows. Say "party mode off" or "stop the party", click or press Escape to bring
the panels back. In silence he keeps the last colours. A monochrome cover gets his own colour. Reduced motion leaves just slow colour changes.
On a Mac he can't hear Spotify by itself, so he makes a gentle rhythm while the song plays. Only in party mode does he ask Music for its artwork
or get a cover from Spotify's image server. Try `?demo=party` or `?demo=party-standing` without a player.

Say "hide now playing" and "show now playing", or set `hud.now_playing: false`. On a Mac the cover is only fetched for party mode, there is no waveform, and a progress bar only while the lyrics are up.
`?demo=song` shows it.

"Show me the lyrics" puts the words of the song over him in light, each line filling with colour as it is sung, and they carry on
with the next song until you say "hide the lyrics" or "clear the screen". They make way while he shows you something else. If they
are out of step, say "the lyrics are late" or "the lyrics are early" for half a second either way. The colour moves through a line
at a guessed pace: only the start of each line is known. The words come from [LRCLIB](https://lrclib.net), a free collection made by its
users, with no key or account. It is asked only while the lyrics are up, and told the song, the artist and the length, nothing about
you. Nothing is saved. Songs it has without times come up on a card to read, and when it doesn't have one he says so. On a Mac it works
with Spotify and Apple Music. `?demo=lyrics` shows it, with made-up words.

Say "mute yourself" or "mute your mic", either with a time ("for ten minutes"), and "unmute yourself" to have his voice back. With
his mic muted he can't hear that, so press **Unmute mic**, type "unmute", or let the time run out. The buttons do the same:
at the top right, **Mute voice** silences Jarvis: his voice and the HUD's tones stop at once, even in
mid-sentence, and answers only appear on screen. That includes timers and reminders. **Mute mic** stops
him hearing you, "Hey Jarvis" included; you can still type. Anything you were in the middle of saying is
thrown away. A muted button turns red, and both are off again when Jarvis restarts. They don't touch the
rest of the PC: the microphone itself stays on in Windows, but Jarvis drops the sound as it arrives.

Panels you open stay open. Ones he opens leave when they are done. In `config.yaml` under `hud:`,
`panels` lists what is open from the start, `show_work: false` stops him opening panels by himself,
and `overlay: false` turns the strip off. Set `hud.city` for the weather, otherwise it guesses from
your internet connection.

**Over your other windows:** minimise his window and a small Jarvis floats in the corner. He turns blue while he listens, and
says beside him what he is working on or that he is waiting for you. Clicks go through him, he never takes the keyboard, he fades
when the mouse comes near, and he isn't there over a game or anything else that fills the screen, on the lock screen, or in
screenshots (newer versions of macOS may show him in those). "Hide the orb", "show the orb" and "move the orb to the top left"
last until he restarts; `hud.orb: false` and `hud.orb_corner` in `config.yaml` stay. On a Mac he needs the Accessibility
permission to know that his window is minimised.

**As your wallpaper (Windows only):** say "be my wallpaper" and he hangs behind your desktop icons, breathing, turning blue
while he listens and moving to your music, with what is next today at the top right. Your icons work as before. "Be my wallpaper
on both screens" (or "on my other screen") puts him there, and "stop being my wallpaper" brings your own picture back, which he
never changed. He remembers it when he restarts, and leaves the desktop when you shut him down. He stops drawing in a game, on the
lock screen, and while windows cover the desktop. It takes Edge or Chrome, in a window apart from your own browser, which keeps some
memory even while he is still. Settings: `hud.wallpaper`, `hud.wallpaper_screen` and `hud.wallpaper_next`. On a Mac he can't.

To see it without talking, open `http://127.0.0.1:7777/?demo=1` while Jarvis is running. Turn the HUD
off with `hud.enabled: false` or `python -m jarvis --no-hud`. It only listens on your own PC
(127.0.0.1), and pictures of your screen are kept in memory only while they are shown.

## On your phone

Talk to Jarvis from anywhere: tap him on your phone and say it, or type. He answers in his own voice, and does what you
ask on your computer. His cards, lists and tables show on the phone too. It opens on your day: what is next, what needs you
and the weather.

1. Put [Tailscale](https://tailscale.com/download) (free) on the computer and on your phone, signed in to the same
   account, and turn it on. It is a private network of your own devices.
2. Say "connect my phone". He shows a code on his display: point your phone's camera at it and open the link.
3. On an iPhone, tap Share, then Add to Home Screen, and he opens like an app.

| Say | What happens |
|---|---|
| "Connect my phone" | Shows the code. It works once, for ten minutes |
| "Set up my iPhone button" | Opens the steps for it on your phone |
| "Is my phone connected?" | Says which phones can reach him |
| "Disconnect my phone", "I lost my phone" | Locks out every phone at once |
| "Test my phone alerts" | Sends one now |
| "Stop sending alerts to my phone", "send my alerts to my phone" | Switches them off and on |

**One press on an iPhone:** press the Action button, or double tap the back of the phone, and say what you want. He
answers in his own voice, and listens again if he asked you something. The page offers to set it up: it gives you a key
to paste, then an Apple shortcut to add. A locked iPhone wants Face ID first. If an answer takes longer than 40 seconds
he says so and sends it as an alert, or leaves it on his page if alerts are off. The words are taken down by the iPhone
(in English), so he can't correct names by ear as he does on the page. "Siri, Jarvis" runs it too. The key does nothing
else, a new one ends the last, and "disconnect my phone" ends them all.

**Alerts:** open him from the home screen and tap "Turn on alerts". From then on, what he would have said by himself goes
to your phone when you have left the computer, and he doesn't say it to an empty room: timers, reminders, events about to
start, schoolwork that is due, an email you asked him to watch for, and research or a skill that is done. You have left
when the mouse and keyboard have been still for five minutes, MacLock is up, or you last spoke to him from the phone. If
you use more than one phone, it goes to the last one you used. An alarm sounds at the computer as well, as a phone on
silent wakes nobody. What someone writes on WhatsApp isn't sent, as your phone has told you already.

Apple (or Google, on Android) passes each alert on, encrypted on your computer so that only your phone can read it. They
can tell that one came, and when. On a locked phone it can be read by whoever is looking, unless your phone hides previews
(Settings, Notifications, Show Previews). An email alert never says who it is from until you open him, and with
`phone.alert_text: false` in `config.yaml` no alert says what it is about.

**Who can reach him:** only you. He isn't on the internet. Tailscale has to say that a request comes from your own
account, so people you share your computer with in Tailscale get nothing, and then the phone also needs the key it got
from the code. If anything else you run is public through Tailscale Funnel, he keeps to a port that can't be.

**What to know:** the computer has to be on and awake, with Jarvis running. There is no "Hey Jarvis" on the phone, as a
web page can't listen in your pocket. What he said while the page was shut is there when
you open it. "Goodbye" from the phone leaves him running, and voice typing only works at the computer. What you say
goes to your computer to be understood, never to anyone else. Turn all of it off with `phone.enabled: false` in
`config.yaml`.

## Debug log

Every exchange is saved as one line of JSON in `logs\jarvis-YYYY-MM-DD.jsonl`: what Jarvis
heard (and what it first misheard, if a name was fixed), the route and model with the reason,
any local command (shut down, stop, a note, PC and Outlook steps, a yes or no to "Shall I
send it?"), the reply, how long each part took, and any error with its traceback. Audio is
never saved. Typed requests are logged too.

Read today's log in PowerShell:

```powershell
Get-Content logs\jarvis-$(Get-Date -Format yyyy-MM-dd).jsonl -Tail 20
```

Turn it off or change the limits under `debug_log:` in `config.yaml`. By default a day's file
starts a new part past 5 MB, days older than 14 are deleted, and the folder stays under 50 MB.
The `logs` folder is never committed, but it holds your requests and emails, so don't share it.

## Choosing models: `config.yaml`

Routes map a kind of request to a model. Change a model by editing one line, no code.

| Route | ChatGPT | Claude | Goes first | Used for |
|---|---|---|---|---|
| chat | `gpt-6.2-sol`, low | Fable, low | Claude | small talk, quick facts |
| pc | `gpt-6.2-sol`, low | Fable, low | whichever has more left | doing things on the PC and in Outlook |
| screen | `gpt-6.3-astra`, low | Fable, low | Claude | questions about what you can see (set under `screen_help:`) |
| board | `gpt-6.2-sol`, low | Fable, low | Claude | explaining something with a drawing (set under `whiteboard:`) |
| writing | `gpt-6.3-astra`, low | Fable, medium | Claude | emails, summaries, explanations |
| coding | `gpt-6.3-astra`, medium | Fable, medium | Claude | code and scripts (can write files in `workspace/`) |
| reasoning | `gpt-6.3-astra`, high | Fable, high | whichever has more left | maths, planning, hard decisions |

- The **router** is one quick call to Claude Sonnet (or `gpt-6-luna`) that reads the route descriptions and picks
  one. Set `router.mode: rules` to skip it and save a call.
- **Keywords** force a route: say "think hard about..." to go straight to reasoning.
- Add a route by adding a block with a `description` and `model`. The router picks it up.
- Effort can be `low`, `medium`, `high`, `xhigh` or `max`. Higher is smarter, slower and
  uses more of your plan.

## ChatGPT and Claude together

The route is how demanding a request is; then Jarvis picks which plan answers it:

1. **By name.** "Ask Claude to...", "use ChatGPT for this: ..." always goes where you said.
2. **By preference.** Each route's `prefer` in `config.yaml`: `chatgpt`, `claude` or `balanced`.
3. **By what's left.** Once a plan is 80% used (`claude.switch_at`), its requests go to the other
   one if that has more left. Usage is read from Codex and Claude Code every ten minutes or so,
   which uses none of your allowance.
4. **Fable while there is some.** It is the strongest Claude and answers fastest of the strong ones, but it has a weekly
   limit of its own, on the plans that include it. Without it, or once 80% of that limit or of your plan is used, Sonnet
   (for quick answers) or Opus (for the rest) stands in for it.
5. **If one fails.** Limit reached, signed out or not installed: the other one answers instead.

Ask "how much usage do I have left?" to hear both. The HUD and the debug log show the model that
answered. Using the mouse and keyboard on your screen goes to Claude Opus even past that 80%; ChatGPT
steps in only if Claude can't answer. Change it under `actions: screen:`.

Claude runs through the official Claude Code with your own sign-in, which Jarvis never sees, and it
counts towards your normal Claude limits. Your own Claude Code settings, plugins and connectors are
left out. Jarvis uses Sonnet, Opus and Fable, never Haiku, including for web searches. Claude can search the web for an answer, and on the coding route can write files in
`workspace/`, but it can't run commands. As with ChatGPT, each person needs their own account.
If you have paid usage credits turned on for Claude, requests past your limit could use them.

Without Claude Code, or with `claude.enabled: false`, everything goes to ChatGPT.

## Honest limits

- **It uses your ChatGPT usage limit.** Since December 2026, ChatGPT and Codex share one
  allowance on Plus, Pro and Business. Every Jarvis request (and every router call) counts.
  Plus has a five-hour and a weekly limit. Check with `codex` then `/status`. Keep the cheap
  models on chat and save Astra for the reasoning route.
- **It's slower than the ChatGPT app.** Each request starts a Codex run, so expect a couple
  of seconds before the answer plus model thinking time. Jarvis says a short "On it" for
  slow routes. Use `router.mode: rules` to cut one call out.
- **Codex is an agent made for coding and everyday work**, so it can read files and run
  commands. Jarvis runs it with a read-only sandbox for normal answers and only lets the
  coding route write inside `workspace/`.
- **Your account, your use.** You sign in with your own ChatGPT account through OpenAI's
  official client, which is the supported way to use the plan. OpenAI's Terms of Use say
  not to share your account or credentials, not to get around rate limits, and not to
  extract output automatically. So keep this personal: don't share your login
  (`~/.codex/auth.json` is effectively your password), don't run it as a service for other
  people, and don't loop it to bulk-generate content. If that's what you want, use an API key.
- Model names change. If a model stops working, run `codex debug models` and update
  `config.yaml`.

## Troubleshooting

| Problem | Fix |
|---|---|
| `Could not find 'codex'` | Run `npm install -g @openai/codex`, open a new terminal |
| "Run `codex login`" | Run `codex login`, choose Sign in with ChatGPT |
| Model not available | Your plan may not include it. `codex debug models`, then edit `config.yaml` |
| Claude never answers | Run `claude` in a terminal and sign in. If it mentions an unknown option, run `claude update` |
| Usage limit | Wait for the reset shown in `/status`, or point routes at `gpt-6-luna` |
| He wakes when you talk about him | Set `voice.wake_on_name: false`, so only "Hey Jarvis" does it |
| Wake word never triggers | Lower `voice.wakeword_threshold` to `0.3`, or use `--mode push_to_talk` |
| Cuts you off mid-sentence | Raise `voice.silence_seconds` to `1.8` |
| Mishears you | Set `voice.whisper_model: medium.en` (slower, more accurate) |
| No voice / Kokoro error | Set `voice.tts_engine: piper`, or `system` for the Windows voice |
| Jarvis stops talking by himself | On a Windows laptop's own speaker: `pip install livekit` and set `voice.echo_cancel: true`. Otherwise raise `voice.barge_in_sensitivity` to `5`, or set `barge_in_mode: wakeword` |
| Talking over Jarvis doesn't stop him | Lower `voice.barge_in_sensitivity` to `2`, or use a headset |
| GPU not used | Run `install_gpu.bat`, then `.venv\Scripts\python -m jarvis.gpu` to see why |
| HUD says weather is offline | Set `hud.city: "Your City"` in `config.yaml` |
| "HUD couldn't start" | Port 7777 is busy: change `hud.port` |
| He should open in a window, not full screen | Set `hud.fullscreen: false` in `config.yaml` |
| HUD window doesn't open | Open http://127.0.0.1:7777 in any browser |

## Tests

```powershell
pip install -r requirements-dev.txt
python -m pytest
```

The tests cover routing, config and the Codex and Claude command lines with fake ones, so they need
no sign-in and no microphone.

## Making a release

Make it in the public repository, never in a private one with your own examples and names in it. On GitHub: Actions, release, Run workflow, with a version such as `1.0.0`. It makes the installers (`installer/build.py`), installs, starts, updates and removes
him on a real Windows machine, and in a public repository on a Mac too, then leaves a **draft** on the releases page. Friends get it once you press Publish.

The packages and their exact versions are in `installer/*.txt`. After changing `requirements.txt`, run `installer/lock.sh`; a test fails until you do.
No package, voice or speech model is in a release: each comes from its own site, under its own licence, when he is installed.

## Licence, and whose names these are

Jarvis is free software under the [GNU General Public License, version 3 or later](LICENSE). The fonts, voices, models and
data he uses have licences of their own: see [NOTICE.md](NOTICE.md). One of them, the "hey jarvis" wake word model, may not
be used commercially.

This is a hobby project by a fan. It isn't made by, approved by or connected with Marvel, Disney, OpenAI, Anthropic, Spotify,
WhatsApp, Discord, Microsoft, Apple, Toddle or anyone else named here. Their names and trademarks are theirs.

Found a security problem? See [SECURITY.md](SECURITY.md). Want to change something? See [CONTRIBUTING.md](CONTRIBUTING.md).
