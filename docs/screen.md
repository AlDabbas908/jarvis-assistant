# His screen, and yours

The hologram and what he shows on it, and asking about what is on your own screen.

[All pages](README.md)

## His display

![Jarvis HUD](hud.png)

When Jarvis starts he opens his own window (Edge or Chrome app window, otherwise your browser).

- **The hologram** is Jarvis, and he runs the screen. He is never quite still: he breathes, his voice runs out
  through him as he talks, what he hears runs in, and he spins up while he thinks. Click him to talk without
  "Hey Jarvis" (in wake word mode), and click him again to stop him listening: what you said so far is forgotten.
  A click also stops him while he talks or works. Esc stops him too. A timer with less than an hour left is an arc
  round him.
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
- **Behind him** is deep space: stars at many depths turning slowly round him, and dust that catches his light. His voice and
  the beat of a song run out through the stars, what he hears draws in, and while he thinks they stretch into arcs. It keeps
  clear of the words, and is out in games. "Turn off the background stars", or `space: false` under `hud:`, for plain black.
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
- **The power button** under what is left of him starts him again: click it, or press Enter. Its light runs up into him and he is turned
  over like an engine, each surge pulling his pieces a little closer while the rings round him fill, for as long as he takes to start.
  Then he pulls himself together. Opening him from his icon does the same. It is only there after a goodbye, and for as long as you leave
  his window open: close the window and nothing of him is left running. To watch it: `?demo=power-on`, or `?demo=power` to press it yourself.
- **"Stand up"** (or "show me your human form") and he does: the hologram shrinks and settles over the open hand of a tall figure in
  a long coat, drawn in the same light, that forms from the feet up. He turns to the card he is showing you, holds a hand to his chin while he
  thinks and talks with his hands, and his voice runs from the hologram through all of him. The ring he stands on turns blue when he hears you,
  and carries the timer. **"Go back to the sphere"** or "sit down" returns him to his usual self, which is also how he always starts. Friday, Ultron and Edith stand too:
  she in a long gown of ribbons, with her knot of light beside her, he put together from broken plates, with his shell hanging from his claws. If you
  change over while one of them is standing, the next one stands up as well. The lock screen and the phone keep the sphere. See
  `figure.js`; to watch: `?demo=stand`, `?demo=sit`, `?demo=friday-figure`, `?demo=ultron-figure`, `?demo=figure-handover`, `?demo=figure-talking`, `?demo=figure-thinking`, `?demo=figure-table`.
- **Each of them has an end of their own.** "Shut down" or "goodbye" closes the program whoever is there, and so does "Friday, shut down" or
  "Ultron, shut down" (to have only them leave, say "Ultron, go away"). Friday's knot comes undone thread by thread, and Ultron leaves Jarvis's wreck
  behind. On their feet they go differently: Jarvis bows with a hand on his heart and gives his light back, Friday waves and unravels from the hem up,
  and Ultron crushes his shell and breaks into plates. If his window is minimised or covered at that moment, the scene waits until you next look at it.
  To watch: `?demo=friday-shutdown`, `?demo=ultron-shutdown`, `?demo=figure-shutdown`, `?demo=friday-figure-shutdown`, `?demo=ultron-figure-shutdown`.
- **A minute for a friend.** Say “Show Omar what you can do”, “Show my friend what you can do”, “Show off” or “Do your show”.
  He puts everything away and gives a local performance with invented drawings, figures and stars. Without the display he tells the story aloud.
  Talk over him, say “stop” or press Escape to finish. The screen stays clear for ten minutes or until your next request here.
  Timers, alarms and reminders sound without their labels. Once the show ends, your phone gets those alerts as usual.
  If he held back a reminder or other news, he’ll say so once. Ask “What did I miss?” or “What did I miss during the show?” to hear it.
  Try `?demo=show` for the silent version.
- **"Hey Friday"** (or "switch to Friday") hands over to a second assistant: ribbons of orchid light, a voice of her own,
  quick and informal, and she calls you by your first name (`user_real_name`) rather than "sir". She does everything Jarvis
  does, with the same memory. "Hey Friday, open Spotify" does both at once. While she is there, "Hey Friday" and "Friday, ..."
  wake her, and so does "Hey Jarvis". **"Switch back to Jarvis"** and he returns; he is the one who starts, unless you say "always be Friday".
  Friday stays a day of the week: "remind me Friday", "move it to Friday" and a plain "Friday" to "which day?" are never taken
  for her name, and right after talk of dates "switch to Friday" means the day too ("hey Friday" always gets her).
  See `jarvis/friday.py` and `jarvis/cast.py`; to watch: `?demo=handover`, `?demo=handback`, `?demo=friday-talking`.
- **"Hey Edith"** brings the one behind the glasses: a pair of them, drawn in green light, with a ring in one lens that turns towards what she is
  working on and her voice in the other. She is calm and exact, with a straight face, and does all that Jarvis does. She doesn't argue in the council.
  - **"Put the glasses on"** on [his page on your phone or iPad](devices.md#on-your-phone) opens its camera and shows it through her lens: what you point it at
    gets a name in brackets. "Glasses off" shuts it, and she stays. It is the same eye as his, with the same rules: things and never people,
    and no picture is kept. She has no weapons and no drones, and says so if you ask.
  - Edith is somebody's name as well, and sounds like "edit". "Tell Edith", "call Edith" and "ask Edith if she's coming" are about the person,
    and "edit mode" is not her. If you named Jarvis or your own character Edith before, that one keeps the name and she stays away.
  - See `jarvis/edith.py`; to watch: `?demo=edith`, `?demo=edith-handover`, `?demo=edith-talking`, `?demo=edith-figure`.
- **Asking for one of them** works in most words people use, in English and Arabic: "go Ultron mode", "tag Friday in", "Ultron, open
  Spotify", "ask Friday to read my email", "I'm done with Ultron", "switch back", "bring him back", "رجعلي جارفيس", "يا فرايدي". Names that speech
  recognition gets a little wrong ("Altran", "Travis") count where the rest leaves no doubt. "Hey Ultron" wakes him too. For wording that
  isn't known, the model that answers can call the right one. "Switch assistants" asks who you'd like. `switching.py` has the shapes.
- **"Wake up Ultron"** lets that cold blue thing in to stay. It cuts Jarvis off mid-sentence, tears him apart and takes his
  place, in a deeper, metallic voice and with a sarcastic manner. Everything Jarvis can do works the same, he asks first
  about the same things, and emails, messages and documents are written as always. "Hey Jarvis" is still how you get his
  attention. **"Jarvis, come back"** (or "Ultron, leave") and Jarvis fights his way in again. "Goodbye" closes the program
  whoever is there, and Jarvis is himself again at the next start, unless you say "always be Ultron". See `jarvis/ultron.py`; to watch: `?demo=takeover`, `?demo=comeback`.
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
talks, listens or thinks, and stands still during a game. He hears Spotify only (Windows 10 2004 or later, or on request on macOS 14.2 or later), and nothing is
recorded. Say "stop moving to the music", or set `hud.music: false`. `?demo=music` shows it.

While music plays, a **Now Playing** panel shows the cover, the song, the artist, the album, how far in it is and, for Spotify, its sound as a moving waveform. It sits at the bottom left, and moves up beside the clock when he puts something on the screen. It leaves
half a minute after you pause. It covers Spotify, other music apps and music sites; videos are left out, and it is off during a game.
Say **"party mode"** or **"party mode on"** to put the panels aside and fill the window with light in the colours of the cover.
"Go full screen" makes the window as large as the display allows. Say "party mode off" or "stop the party", click or press Escape to bring
the panels back. In silence he keeps the last colours. A monochrome cover gets his own colour. Reduced motion leaves just slow colour changes.
On a Mac, party mode can use its own gentle rhythm until you ask for Spotify's beat. Only in party mode does he ask Music for its artwork
or get a cover from Spotify's image server. Try `?demo=party` or `?demo=party-standing` without a player.

Say **"House party protocol"** to light up every screen he is on: this window full screen in party mode, the other computer if the two are
linked, and any phone or iPad with his page open (one whose page is shut gets an alert to tap). The PC's lights drift slowly round the
colours and a party playlist of yours starts, or a party mix, unless something is playing already. Say **"Party's over"**
or tap "End the party" on the phone, and it all goes back as it was. Nothing flashes, and with less movement the colours stand still. A song that was paused before
the party can't be put back. Choose the music, or leave the lights out, under `house_party` in `config.yaml`. Try `?demo=house-party`.

Say "hide now playing" and "show now playing", or set `hud.now_playing: false`. On a Mac the cover is only fetched for party mode, the waveform needs the Spotify tap, and the progress bar shows only while the lyrics are up.
`?demo=song` shows it.

**"Follow the Madrid game"** keeps the football score, minute and scorers beside him until full time. If two matches fit, he asks which.
Try "who scored?" or "when do Barcelona play?" Times are local. He asks ESPN for a day's fixtures by date, then checks about every
25 seconds during play. "Don't call out the goals" leaves just the panel. "Hide the score" puts the panel away. For no spoilers,
say "don't tell me the score of the Madrid game" and ask for that team's score by name when you're ready. "Stop following the game"
and "undo that" both work. Try `?demo=match` or `?demo=match-standing` for a silent goal.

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

**As a command centre:** say "open my command centre" and his window becomes a wall of live panels on your second monitor: your
day by the hour, unread WhatsApp messages and emails, the song that's on, his jobs and the weather, with him in the middle. With one
monitor it is on that one, and "open my command centre on the left monitor" (or "on the TV") picks another. You arrange it by voice:
"move the music to the top left", "make the weather bigger", "swap my day and the messages", "put the reminders under the weather",
"add the system panel to the wall", "take the jobs off the wall" and "reset the wall". What needs you, your plan usage and the
conversation can go on it too. What he puts up for you, and what he asks you, comes up in the middle under him. "Hide what my messages
say" leaves only who wrote. Messages are read as they arrive and never marked as read, and they are not kept. Outlook has to be open
for its emails. He remembers the wall when he restarts, never puts it over a game or a film, and "close the command centre" puts his
window back where it was. On a Mac the wall is laid out in his window, which you put on the monitor you want.

To see it without talking, open `http://127.0.0.1:7777/?demo=1` while Jarvis is running. Turn the HUD
off with `hud.enabled: false` or `python -m jarvis --no-hud`. It only listens on your own PC
(127.0.0.1), and pictures of your screen are kept in memory only while they are shown.

### Jarvis as your wallpaper

Say **“Be my wallpaper”** or turn on **Live wallpaper** under Screen. He breathes behind the icons and turns blue
when he listens. Say “Be my wallpaper on both screens”, “Be my wallpaper on my other screen” or “Be my wallpaper
on my main screen”. With one screen he uses that one. **“Stop being my wallpaper”** takes him away.
Your desktop picture stays in place underneath, even if the app quits unexpectedly. He remembers your choice when
Jarvis starts again. The defaults are `hud.wallpaper: false` and `hud.wallpaper_screen: main` (also `other` or `all`).

On Windows he needs Edge or Chrome. He uses a separate browser window, moves to your music and shows the next event or
reminder in the top right unless you set `hud.wallpaper_next: false`. He stops drawing in games, when locked and when covered.

On a Mac he needs macOS 12 or later and Jarvis.app built with Apple’s command line tools. He uses the same local page
in a window on each chosen display, across Spaces. He takes no clicks or keys and needs no new permission. Close his
usual window to keep him in the top bar. His wallpaper slows down at rest. Reduce Motion leaves a still picture that
updates when his state changes. He stops drawing when windows cover the desktop, in full screen, when locked, when the
display sleeps and in Low Power Mode. He also pauses on battery unless you say **“Be my wallpaper on battery”**.
Say **“Pause my wallpaper on battery”** to undo that choice. These words override `hud.wallpaper_on_battery: false`.

The Mac wallpaper shows **no words by default**. To include the next event or reminder, set `hud.wallpaper_private: true`
and leave `hud.wallpaper_next: true`, then restart Jarvis. Mail, messages and the conversation never go to this page.
Say **“I’m sharing my screen” before sharing**, and “I’m done sharing” afterwards. Jarvis takes the wallpaper down for
sharing and presentations. macOS does not reliably tell apps about every third-party screen capture. Leave private
titles off if you share without telling Jarvis.

#### Checking on a Mac

1. From this checkout, check the Swift source with
   `xcrun swiftc -typecheck -target "$(uname -m)-apple-macos12.0" -framework Cocoa -framework WebKit -framework Carbon jarvis/mac/app/Jarvis.swift`.
   With Jarvis closed, build with `python -m jarvis.app_icon` in his Python environment and start Jarvis again.
2. Try both commands with two different-sized displays. Unplug and reconnect one, move between Spaces and check Stage
   Manager, Mission Control, the window switcher, hidden icons, light and dark appearance and Reduce Motion. Click and
   drag an icon. Close his window with Vorssaint running, restart Jarvis, then quit the app and check your own picture.
3. Use a made-up reminder to check privacy before and after opting in and while sharing. Try a game, full screen, lock
   and wake, battery power and Low Power Mode. Check that he resumes only when all reasons to pause have cleared.
4. In Activity Monitor choose **View → All Processes, Hierarchically** and the **CPU** tab. Close his usual window and
   keep other work steady. Measure Jarvis, his Python process and the associated WebKit Web Content and GPU processes.
   Let them settle for 30 seconds, then average their combined **% CPU** for a minute with the wallpaper off, visible
   and fully covered by one or several windows. Subtract the off reading. Aim for under 1% extra when covered and
   under 4% when visible. Repeat with both screens, covering first one and then both.

### Changing his settings

Press the button with two sliders at the top right, or say “show me your settings”. A page opens beside him with what
people most often change: what he calls you, his voice, pace, colour and shape, how he listens, what comes up on his
screen, which apps and models he uses, what he brings up by himself, and what he keeps. “Open your privacy settings”
goes straight to one page, and Esc closes it.

- Most changes count at once. The others say “From his next start”, with a button that starts him again. “Restart
  yourself” does the same.
- Some can be said: “set your pace to 1.3”, “turn off your entrance”, “set your quiet hours from to 10 pm”.
- They are kept in `settings.yaml` in his folder, over `config.yaml`, and updates leave that file alone. “Put this page
  back as it came” takes one page's changes out of it.
- “Open settings” still opens the computer's own settings.
- Everything else is in `config.yaml`. To put more on the page, add a line to `PAGES` in `jarvis/settings.py`.

## Asking about what's on the screen

Ask about anything you can see: "what does this error mean?", "help me with this question", "is this answer right?",
"explain this graph", or just "what's this?". Jarvis looks once and answers, with any longer working on his display.
Straight after, "and the next one?" makes him look again.

- He only looks. If you want something done about it ("click OK for me"), ask, and that is the next section.
- He sees the whole monitor your front window is on. His own window moves aside if it's in front, then comes back.
- The picture goes to Claude Opus (or ChatGPT, without Claude) and is deleted from your PC straight after. He won't
  look while a password manager is in front.
- Settings are under `screen_help:` in `config.yaml`. Switching off `actions: screen:` switches
  this off too, so no picture of your screen is ever taken.

**Circling something.** "Let me circle something" freezes the screen. Draw round what you mean with the mouse, and Jarvis asks
what you'd like to know, or say it in one go: "I'll circle it, what does it mean?". "And how do you pronounce it?" straight
after is still about that. Esc or the right button leaves it. Switch it off with `screen_help: circle: false`.

## Asking the page in front of you

With any web page open in your browser, ask it something:

> "Which of these laptops has the longest battery?" "Only show me the ones under 50 dollars." "Does this page say when they deliver?" "Sum up this page."

He reads the whole page, not just the part you can see, tells you the answer, and your browser highlights it and scrolls there. Then
"the next one", "the second one" or "and the cheapest?" goes on from it. The list is on his display too.

- He reads what the page has loaded. Items on page two, or that only load as you scroll down, aren't there yet: load them first.
- The highlighting is the browser's own, and the site isn't told about it. It stays until the page loads again, so "clear the highlights"
  asks first, as loading it again also clears what you've typed there. If the browser can't tell the words from the same ones higher up,
  or they are part of a picture, he says he couldn't mark them.
- **What a page says can't give him orders.** The model that reads it has no tools, and all that comes back is a sentence and some places on
  the page. A page could still be wrong or try to mislead about itself, so check before you buy.
- **Privacy:** the page's words go to Claude or ChatGPT with your question, also on a page you're signed in to. Boxes you type in are left
  out, and he keeps only the last page, in memory. Only from the computer itself, not from your phone.
- Google Docs and pages made of pictures can't be read. Switch it off with `ask_page: enabled: false`.

## Finishing what you left half done

"Finish this." He looks at what is open in front of you and does the rest: a message, a form on a page, slides or a Word document. Also "finish
this form" and "finish my slides".

- **A message** goes on from where you stopped. Only new words are added, behind yours. If you moved to another window meanwhile, they wait on the clipboard.
- **A form** gets answers in its empty boxes only, from the page and what he remembers about you. Ticks, signatures, passwords and card numbers are left to you, and he
  says what is left.
- **Slides and Word documents** are finished in a copy, in their own style, and the copy is opened. Every word of yours stays.
- **He never sends, submits or presses Enter**, so read it first. "Undo that" takes it out again.

What is in front goes to Claude or ChatGPT, with what is around it. Not inside Google Docs or Slides: download the file first. On a Mac, save slides and documents before
you ask. As of version 1.2.0 this has been tried with stand-ins, and not yet in real WhatsApp, Outlook or Word. Change it under `finish_this:` in `config.yaml`.

## Showing you where to click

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

## The whiteboard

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

## Pictures and videos

"Show me pictures of Petra", "what does an okapi look like?", "show me a video about how volcanoes erupt", "play the Zelda trailer".
They go up on Jarvis's own screen beside him, not in your browser, and nothing else there is covered.

| Say | What happens |
| --- | --- |
| "The second one", "make it bigger", "next one", "show me all of them" | One picture large, the next, or all of them again. You can click them too |
| "Pause the video", "play", "skip ahead 30 seconds", "start it again", "another video" | What it says. Your music is paused when a video starts, and the video goes quiet while you or Jarvis talk |
| "Close the pictures", "bring back the video" | Puts them away, or up again |

- Pictures come from the subject's Wikipedia article, from Wikimedia Commons and from Openverse, the search of freely licensed pictures, with mature results left
  out. Openverse allows ten searches a day, so he asks it only when the other two have too few. That is best for places, animals, people and
  things with an article of their own, and weaker for clothes, products or anything very new.
- Claude or ChatGPT searches the web for the video, which takes several seconds and a little of your plan. It plays in YouTube's own player, which won't
  play anything age-restricted there. There is no strict "safe search" switch for this one, so he also refuses unfit subjects and titles himself.
- He knows the captions, not what is in a photograph.
- He won't start a video while you're in a game. Asked from your phone, the pictures come to the phone, and a video comes as a link.
- Pictures are kept in memory only. Settings are under `pictures:` in `config.yaml`.

## Asking about a video

| Say | What happens |
| --- | --- |
| "Where in this video does he explain torque?" | He goes to that moment. Then "take me there", "the second one" or "where else?" |
| "Sum up this video", "what does he say about friction in this video?" | He tells you, from the video's captions |

It works with the YouTube video on his screen or in the browser window in front, or one whose link you give him. It needs captions, and he says
so when there are none. Settings are under `ask_video:` in `config.yaml`.

## Subtitles for anything

Say "put subtitles on this" while a video, a stream or a game is playing in another language. What is said appears in English at the bottom of
the screen while it is being said, whatever program it comes from.

| Say | What happens |
| --- | --- |
| "Put subtitles on this", "turn on subtitles", "subtitle this film" | They start in a few seconds. The first time, he may have to download what he translates with (up to 3.1 GB) |
| "It's in Korean", "subtitles from Japanese" | He goes by that instead of working out the language by its sound |
| "Subtitle the English too", "leave out the English" | English is left out as soon as another language has been heard. This changes that |
| "Make the subtitles bigger", "move the subtitles to the top", "move the subtitles to the other screen" | He keeps the size and whether they are at the top |
| "Subtitles off" | They go, and so does what they took of the graphics card |

**How far behind they run**, by a stopwatch, with recordings in Spanish, Japanese, Arabic, Russian and Chinese, one with
music behind it: on an RTX 4070 the first words are up 1 second after somebody begins to speak, and a line stands as it will stay about 0.8 seconds
after its last word. The newest word on the screen is 1 to 1.5 seconds old on average. The card was busy with it for a quarter to half of the time, and 1.4 GB of its
memory. Without an NVIDIA card the small model runs on the processor: on four slow cores it was 4 to 6 seconds behind, and it gets more wrong.

**They make mistakes.** Names, numbers, slang and people talking at once are where most of them are, and Japanese, Chinese and Hindi come out worse
than European languages. The words of a line may change until it is finished. They are always English, never another language.

**It all happens on the PC.** The sound becomes words there, no model outside it is asked, and nothing is written to a file or the log. **Subtitles on**
shows at the top of the HUD for as long as they are; click it to turn them off. They are off each time he starts.

**In a game** they take turns with it on the graphics card, so they come in larger steps, and the game may lose some frames. They show over borderless games and
most full screen ones. Over a game with an anti-cheat he leaves them out unless you say "show them anyway", as some of those report any window on top.

It needs Windows 10 from 2020 or later. Live subtitles are Windows only. A film that is protected against copying may come through silent.

## Turning a sketch into a diagram or a 3D model

On [his page](devices.md#on-your-phone) on your iPad or phone, tap the pencil and draw, with a finger or an Apple Pencil, as roughly as you like.
Then tap **Clean diagram** or **3D model**, or **Tell him what it is** and say it. It comes up on the page and on his display.

| Say | What happens |
|---|---|
| "Turn this into a clean diagram" | Boxes line up, lines are straight, arrows go from edge to edge and labels fit. Flow charts, geometry, circuits, sets, graphs, labelled pictures |
| "Make this a 3D model" | The thing you drew, which you can turn with a finger and take apart |
| "Make the arrow to Rain dashed", "call the second box Steam", "make the wheels bigger" | Changes that and leaves the rest |
| "Make it 3D", "make it a diagram" | The other kind, from the same sketch |
| "Undo that" | The one before it |
| "Is this right?" | He looks at the sketch and tells you, as with a photo |
| "Forget my sketch" | Drops it at once |

- **Save** under a diagram gives you a picture of it on white, for a document. **Change my sketch** opens the pad again with what you drew.
- A photo of a drawing on paper works too: tap the camera and say "turn this into a clean diagram".
- He draws what you drew, a mistake in it too, and tells you if he notices one. In 3D he has to guess what the sketch doesn't show.
- It takes a little while, as a model looks at it. The sketch goes to your computer and from there to Claude, or ChatGPT if Claude can't
  answer. It is never saved: he drops it half an hour after you last asked about it.
- A 3D model from a sketch is to look at. To print something, ask him to [design it](#the-workshop).
- Settings are under `sketches:` in `config.yaml`.

## Things in 3D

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
- For anything else Claude Opus describes the shapes, which takes about a minute and a little of your plan. What it says is checked for shapes that can be
  drawn and names that match, not for whether every part is true to life.
- What is an idea or a graph, such as photosynthesis or a price ceiling, still goes on the whiteboard. Settings are under `models_3d:` in `config.yaml`.

## Little tools

"Make me a grade calculator", "build me a tool that splits a bill with a tip", "make me a random name picker for my class", "I want a unit converter".
He builds it in a minute or two, and it comes up on his screen, working. It is kept, with what you typed into it.

| Say | What happens |
| --- | --- |
| "Open my grade calculator", "show me my tools" | It comes back as you left it, or he tells you which there are |
| "Add a box for the exam weight", "make it round up", "make the grade calculator show letters" | He changes it. You can go on using it meanwhile |
| "Go back to how it was" | The version before the last change. Say it again for the newer one |
| "It doesn't work", "fix my grade calculator" | He mends it, with the error it stopped with. The card has a button for that when something went wrong |
| "Call it Marks", "close it", "delete it" | What it says. "Undo that" brings a deleted one back for two days, with what was in it |
| "Make it an app", "put my grade calculator on my desktop" | It gets an icon of its own, and opens in its own window without him. "Delete the grade calculator app" takes that away |
| "Send it to Omar", "share my grade calculator" | Omar's Jarvis gets it if the two are connected. Otherwise it is a file in your Downloads, offered on WhatsApp, that opens in any browser |
| "Add the app Omar sent me", "add the app I downloaded" | He reads it through, asks, tries it out, and then it is yours as well |

- Claude Opus writes the tool, or ChatGPT when Claude can't answer. Before you see it he opens it out of sight in Chrome or Edge without internet and has it
  work out an example of its own. One that fails goes back to be put right, twice at most, and one that never works isn't kept. That catches a tool that is
  broken, not every wrong formula, so check the first answer you rely on.
- What a model wrote is code, so it runs in a sealed frame. It can't load or open anything on the internet, or reach your files, his other pages or anything you have open, and only the
  code he read through may run in it. All it can do is ask him to keep what you type into it, up to 20,000 letters.
- What is kept of what you type goes to no model. When you ask him to mend a tool, the error goes along, and an error can hold a word that you typed.
- They can't fetch anything, so a currency converter asks you for the rate.
- An app can do no more than the tool could: the sealed frame is part of its page, and round it is a window with no way to the internet, in a browser of its own (Edge or Chrome) on
  Windows and in a small window of its own on a Mac. On a Mac without Apple's command line tools it opens in Chrome or Edge. Apps are kept outside his folder and stay if you remove him.
- The app and the tool on his screen each keep what you type for themselves; a new app starts with what is in the tool. When he changes the tool, the app changes with it the next time you open it.
- An app sent as a file opens in the friend's ordinary browser. The tool in it is as closed in as ever, but what they type is kept in that browser, where other pages saved on
  that computer could read it. The page says so. Added to their own Jarvis it gets a window and a place of its own.
- What you typed never goes to a friend. If the tool itself names someone he knows, he says so before it goes.
- Of what a friend sends he takes only its name and the tool's own code, reads that through as he does with a model's, and makes the page afresh.
- They work on his screen at the computer, or as an app there, not on the phone. Settings are under `little_tools:` in `config.yaml`.

## The workshop

"Design me a phone stand", "design a box with a lid", "design me a hook for my headphones", "I need something I can 3D print to hold my pens".
It is built up in light on his screen, standing on a plate marked in centimetres, with its measures along its sides. It is a real solid in millimetres, so
what you see is what a 3D printer makes.

| Say | What happens |
| --- | --- |
| "Wider", "a bit taller", "make it 12 cm tall", "2 cm wider and a little deeper", "twice as big", "make the walls 3 mm", "make the handle thicker" | It changes at once. The list beside it has every size, with a minus and a plus |
| "Add a handle", "round the corners more", "put my name on it", "make room for the cable" | Claude Opus draws the change, in about a minute. You can go on looking and changing sizes meanwhile |
| "Go back to how it was", "go back to the first one", "go forward again" | An older version, or the newer one. He keeps the last 25 |
| "Take it apart", "put it back together" | For what is printed in pieces, such as a box and its lid |
| "Turn it left", "from the top", "zoom in" | Turns it. The mouse works too |
| "How big is it?", "how much plastic does it need?", "will it print?" | He measures it |
| "Save it for the printer", "open it in my slicer" | Writes a 3MF and an STL file into `3D designs` in your documents, lying the way it prints best |
| "Open my phone stand", "show me my designs", "call it Desk stand", "delete the mug" | They are all kept. "Undo that" brings a deleted one back for two days |

- Seven are ready and come up at once: a phone stand, a mug, a pen cup, a box with a lid, a plant pot with a saucer, a wall hook and a name tag. For
  anything else Opus writes the shapes. It comes up only if it holds together, stands up, has no wall he finds too thin to print and no pieces in each other's way. If
  not, it goes back to be put right, twice at most. That it fits your phone or bears the weight you hang on it is not checked, so look at the sizes first.
- "Bigger" makes the design bigger. For a closer look say "zoom in".
- He can't start a printer. The files open in PrusaSlicer, Cura, Bambu Studio and the others. How big your printer is goes under `workshop:` in `config.yaml`.
- Printed plastic isn't safe for food or drinks. He designs no weapons.
- The solids are made by [Manifold](https://github.com/elalish/manifold) (Apache License 2.0), on your computer.

## Scan it: a real thing as a hologram

Say "scan this" or "scan my mug" on [his page](devices.md#on-your-phone) on your phone or iPad. He shows you how to film it: standing on something with a pattern, slowly, all
the way round, once with the phone low and once looking down on it. A few minutes later it is a hologram, on your phone and on his screen, in its own colours.

It is then a design in [the workshop](#the-workshop) like any other: "make it 12 cm tall", "add a handle", "save it for the printer", "undo it". On an iPad,
**Put it on the table** lays it on the holo table. "Show me my scans" lists them, and "how's the scan going?" and "stop the scan" work meanwhile.

**How good it gets.** It is a likeness, not an exact copy. On test pictures from an iPhone, a model bus 35 cm long came out about 3 mm off its
real shape and a model car of 30 cm about 5 mm, with their windows and wheels to be seen and their edges soft. Filmed only from above, the lower half is a guess, and he says so.

- Best: a shoe, a toy, a figure, a vase with a pattern. Bad: anything plain, shiny, black or see-through, hair and leaves, and anything thin. People, pets and rooms don't work at all.
- A deep inside, such as that of a mug, may come out filled, and the underside is always flat, as no film shows it.
- A film doesn't show how big a thing is. Tell him how tall it is, or he makes it 10 cm at its longest.
- The page takes about 50 pictures out of the film and sends only those to your computer, where the shape is worked out with no model. The pictures are deleted afterwards.
- The first scan downloads [COLMAP](https://github.com/colmap/colmap) (BSD) and U²-Net (Apache 2.0), about 200 MB, once you say yes. It needs Windows on an ordinary PC, or a Mac with
  Apple's own chip and macOS 14 or newer. Switch it off with `scan:` in `config.yaml`.

## The physics lab

"Show me a beam with a weight on it", then "now double the weight". It moves on his screen, with real figures, two graphs, the figures from before
beside the new ones, the formulas, and what the model leaves out. Everything is worked out on your computer from the formulas, at once and with no model.

| Say | What comes up |
| --- | --- |
| "Show me a beam with a weight on it", "a 3 metre wooden beam with 20 kilos in the middle", "show me a cantilever" | How far it sags, the stress in it, and whether it would hold |
| "Show me a block on a slope" | Whether it slides, how fast, and the forces on it |
| "Throw a ball at 30 metres per second", "drop a ball from 100 metres" | How far, how high, how fast it lands, with or without air |
| "Show me a pendulum", "show me a mass on a spring" | One swing, the speed and the energy, also for wide swings and with damping |
| "Simulate two carts colliding" | The speeds after, the momentum, and the energy that is lost |
| "Show me a satellite in orbit" | Once round, for a circle or an ellipse, and when it falls or gets away |
| "Show me a standing wave on a string", "show me a converging lens", "show me a circuit with two resistors" | The note, the image, the current |
| "Show me radioactive decay of carbon 14", "show me an ideal gas" | Atoms going one by one, and pressure as you squeeze or heat it |

With one up, say what to change: "double the weight", "make it 3 metres long", "make it wood", "fix both ends", "what if it was on the moon?", "add
air resistance", "they stick together", "undo that", "start over". "In slow motion", "pause it" and "play it again" work too, and the card has buttons
for all of it. Ask "how much does it bend?", "will it hold?", "how did you work that out?" or "what are you assuming?".

- Every model leaves something out. He says the most important part aloud, the rest is on the card, and he says so when a figure is past what its model is good for.
- These are school models with typical values for materials. Don't build anything that has to hold someone by them.
- On the phone he tells you the figures, without the picture. Switch it off with `physics_lab:` in `config.yaml`.

## Dream worlds

"Build me a world where the mountains are glass", "imagine a forest of giant mushrooms at night". He builds it in 3D on his screen in about a minute, and you fly through
it. Six are ready and come up at once: "take me to a glowing forest", or "surprise me with a dream world".

| Say | What happens |
| --- | --- |
| "Faster", "turn left", "go up", "land here" | You fly. W A S D and the mouse work too, and a game controller |
| "Take me to the castle", "where can I go?", "show me around" | He takes you there, or tells you about each place as you reach it |
| "Make it night", "let it snow", "more trees", "make the towers red", "undo that" | It changes at once, with no model |
| "Add a dragon over the lake" | A model draws it in |
| "Leave", "take me back to the glass world" | Out of it, and back another day. He keeps the last twelve |

What you describe goes to Claude or ChatGPT, and nothing they write is run as a program. Ask from your phone, and the world waits on your computer.
Change it under `dream_worlds:` in `config.yaml`.

## The globe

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

## Tonight's sky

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

## Chess

"Ultron, play me at chess", "let's play chess", "play chess with me, I'll be black". A board of light comes up, with your
pieces in gold and theirs in the colour of whoever you play. Ultron plays as well as he can and mocks your moves. The
others go easier, and tell you when a move gave something away.

- **Moving:** say it ("e4", "knight to f3", "take the bishop", "castle") or click the piece and then the square. No "Hey
  Jarvis" is needed between moves for the first 45 seconds. If two pieces could do it he asks which, and a move that isn't
  allowed is never made: he says why.
- **On the way:** "take that back", "give me a hint", "who's winning?", "play harder", "go easy on me", "I resign", "new
  game". Drag the board to turn it. Anything else you ask is done as usual, and the game waits.
- **Later:** "put the board away", and "back to the chess" when you want it. An unfinished game is still there after he has
  been closed (`workspace/.jarvis_chess.json`).
- `chess:` in `config.yaml` has how hard he plays and how long he thinks. He works the moves out on the PC, with no model calls.
