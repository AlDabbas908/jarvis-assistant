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
  and carries the timer. **"Go back to the sphere"** or "sit down" returns him to his usual self, which is also how he always starts. Friday and Ultron stand too:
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
- **Asking for one of the three** works in most words people use, in English and Arabic: "go Ultron mode", "tag Friday in", "Ultron, open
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
talks, listens or thinks, and stands still during a game. He hears Spotify only (Windows 10 2004 or later), and nothing is
recorded. Say "stop moving to the music", or set `hud.music: false`. `?demo=music` shows it.

While music plays, a **Now Playing** panel shows the cover, the song, the artist, the album, how far in it is and, for Spotify, its sound as a moving waveform. It sits at the bottom left, and moves up beside the clock when he puts something on the screen. It leaves
half a minute after you pause. It covers Spotify, other music apps and music sites; videos are left out, and it is off during a game.
Say **"party mode"** or **"party mode on"** to put the panels aside and fill the window with light in the colours of the cover.
"Go full screen" makes the window as large as the display allows. Say "party mode off" or "stop the party", click or press Escape to bring
the panels back. In silence he keeps the last colours. A monochrome cover gets his own colour. Reduced motion leaves just slow colour changes.
On a Mac he can't hear Spotify by itself, so he makes a gentle rhythm while the song plays. Only in party mode does he ask Music for its artwork
or get a cover from Spotify's image server. Try `?demo=party` or `?demo=party-standing` without a player.

Say **"House party protocol"** to light up every screen he is on: this window full screen in party mode, the other computer if the two are
linked, and any phone or iPad with his page open (one whose page is shut gets an alert to tap). The PC's lights drift slowly round the
colours and a party playlist of yours starts, or a party mix, unless something is playing already. Say **"Party's over"**
or tap "End the party" on the phone, and it all goes back as it was. Nothing flashes, and with less movement the colours stand still. A song that was paused before
the party can't be put back. Choose the music, or leave the lights out, under `house_party` in `config.yaml`. Try `?demo=house-party`.

Say "hide now playing" and "show now playing", or set `hud.now_playing: false`. On a Mac the cover is only fetched for party mode, there is no waveform, and a progress bar only while the lyrics are up.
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

**As your wallpaper (Windows only):** say "be my wallpaper" and he hangs behind your desktop icons, breathing, turning blue
while he listens and moving to your music, with what is next today at the top right. Your icons work as before. "Be my wallpaper
on both screens" (or "on my other screen") puts him there, and "stop being my wallpaper" brings your own picture back, which he
never changed. He remembers it when he restarts, and leaves the desktop when you shut him down. He stops drawing in a game, on the
lock screen, and while windows cover the desktop. It takes Edge or Chrome, in a window apart from your own browser, which keeps some
memory even while he is still. Settings: `hud.wallpaper`, `hud.wallpaper_screen` and `hud.wallpaper_next`. On a Mac he can't.

To see it without talking, open `http://127.0.0.1:7777/?demo=1` while Jarvis is running. Turn the HUD
off with `hud.enabled: false` or `python -m jarvis --no-hud`. It only listens on your own PC
(127.0.0.1), and pictures of your screen are kept in memory only while they are shown.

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
- Claude searches the web for the video, which takes several seconds and a little of your plan. It plays in YouTube's own player, which won't
  play anything age-restricted there. There is no strict "safe search" switch for this one, so he also refuses unfit subjects and titles himself.
- He knows the captions, not what is in a photograph.
- He won't start a video while you're in a game. Asked from your phone, the pictures come to the phone, and a video comes as a link.
- Pictures are kept in memory only. Settings are under `pictures:` in `config.yaml`.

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
