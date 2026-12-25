# More

What has no page of its own yet.

[All pages](README.md)

## His name, voice and colours

He comes as Jarvis, in gold. Each of these can be yours, in his settings under **Name and style** or by asking. They are kept in
`settings.yaml`, so an update leaves them.

- **Name.** "Call yourself Nova", or "what else can I call you?". It counts from his next start, and then "Hey Nova", "Nova, open my email"
  and everything he says and shows go by it. One or two words in English letters. Friday and Ultron are taken by his other two
  selves, and Claude and ChatGPT by the assistants he works with. "Call yourself Jarvis" goes back.
- **Which names he hears well.** Any name but Jarvis uses another small wake word model (18 MB, downloaded once, Apache 2.0). Tried with
  four made-up voices each: Nova, Atlas, Orion, Juno, Jasper, Winston, Oliver and Edison were heard four times out of four, Aurora three, Sterling
  two and Athena one. Max, Sage and Echo were heard too, but are everyday words, so say "hey" first. The settings page says how
  well a name should do. It has not been tried with a real microphone yet. If the model can't be downloaded he goes by "Hey Jarvis" and says so.
- **Who is there.** Jarvis, Friday or Ultron: "always be Ultron", "make Friday my default assistant", or **Who is there** in the settings.
  They come at once, and are there again each time he starts (`starts_as` in `config.yaml`). "Hey Friday" and "Hey Ultron" then wake them
  through a small wake word model too, and "Hey Jarvis" still wakes whoever is there. "Switch to Jarvis" brings him until the
  next start, "switch back" returns to your choice, and "always be Jarvis" makes him the usual one again. In a try with four made-up voices
  "Hey Friday" was heard four times and "Hey Ultron" three. Jarvis's entrance is not played when one of the others is there from the start.
- **Voice.** Twelve, British and American; each can be heard before you take it. "Use Emma's voice", "try another voice", "use an American
  voice", "which voices do you have?", "go back to your usual voice".
- **Pace.** "Talk a bit slower", "talk faster", "set your pace to 1.3".
- **Colour.** Seventeen, or any other from the colour picker. "Always be violet", "keep this colour". "Go violet" alone still lasts until he starts again.
- **What keeps saying Jarvis:** his window's title and icon, his folders and files, and the small strip on the lock screen.

## One job at a time you name

"Pause the music in ten minutes", "at 1 tonight, build my chemistry vault", "at 6 tomorrow, research padel rackets", "do that at 3 AM", "overnight, compare three
laptops". He does it once, then, and tells you what came of it when you're next at the computer.

- **Questions come first.** What he needs to know, he asks when you set it, not at 1 AM. If you never answer, he tells you he
  couldn't start.
- **Waking the computer:** where Windows allows it, he sets it to wake a minute and a half before, and Windows puts it back to
  sleep afterwards. Where it can't be relied on (a Mac, many newer laptops, or "Allow wake timers" turned off), he keeps the
  computer awake instead, in the twelve hours before and only while it is plugged in. On battery he says that he can't promise.
  He changes none of your computer's settings. Switched off, it can't wake, so he warns you before shutting it down.
- **At night** (`quiet_from` and `quiet_until` under `headsup:`) he makes no sound. **Sending still waits for your yes**, in the morning, unless "always allow" is on.
- **Missed ones are told.** Up to an hour late he just does it. After that he says why and asks whether to do it now.
- **Seeing to them:** "what jobs are set for tonight?", "move the chemistry job to 2", "start it now", "cancel tonight's job".

Leave him running. "Overnight" with no time means 1 AM: `night_at` under `one_jobs:` in `config.yaml`, where `enabled: false`
turns this off. They are kept in `workspace/.jarvis_one_jobs.json`.

## Always there

**With the computer.** Off until you ask: "**start with my computer**" (or the switch in his settings, under About), and "don't start with
my computer" ends it. He then starts quietly when you sign in to the computer, with no window and no entrance, and hears "Hey Jarvis" as usual;
his icon opens his window. `window: true` under `always:` in `config.yaml` has him come with his window instead. On Windows he is in Task
Manager's list of startup apps, on a Mac under Login Items in System Settings, and you can switch him off there too.

**After an error.** If he stops because of an error, he starts again by himself a moment later, says so when you're there, and says what was cut off:
"I stopped unexpectedly, sir, and I'm back. I was cut off at "what's due tomorrow"." "**Try again**" does it. He does nothing again by himself, and if
it may have sent, moved or bought something, he tells you to look first and "try again" isn't offered. "**Did you crash?**" and "what was cut off?" say it again.

- **He doesn't go round in circles.** He waits longer each time, and after the fourth time in half an hour he stays closed, with the reason in
  `logs/why-he-stopped.txt`. If he fails before he is up, he doesn't try again at all.
- "Goodbye", ending him in Task Manager or with Force Quit, and shutting down the computer are no errors: he stays closed. `come_back: false` under `always:` turns it off.
- What you ask is in `workspace/.jarvis_doing.json` only until it is answered.

**The morning check.** Once each morning, from 7:00, he looks whether WhatsApp, Toddle, Outlook, Spotify, ChatGPT and Claude are still signed
in, as far as you use them. He says nothing if they are. If not: "WhatsApp has unlinked, sir. Everything else works." and what to do about it, once, and
again after a week. He looks in the background, not while you play, and what merely didn't load he tries again before he says anything. It opens no chat or
email and asks no model anything. "**Check my sign-ins**" does it now and tells you either way, "what did the morning check find?" says it again, and
"stop the morning check" ends it. The hour is under `morning_check:`.

## Without a microphone or a mouse

> "Turn on captions." "Make your text bigger." "High contrast." "Move less." "Show me your keyboard shortcuts."

Everything on his screen works by typing and from the keyboard alone. Say these or type them; he remembers each one, and his
look stays as it is until you ask.

- **Typing:** just start typing, wherever you are on his screen. Without a microphone the request box is always there.
- **Keys:** press **?** for the list. Tab goes from button to button, F6 from one part of the screen to the next, Escape stops
  him or closes what you are in, Alt with the left and right arrows turns the cards, and the arrows turn a 3D model or the globe.
- **Captions:** what he says is written along the bottom as he says it. With his voice muted they stay empty, as his whole
  answer is on the screen anyway. Captions over a game are another thing: see Game mode.
- **Text:** 125, 150 or 200 percent of its usual size. "Normal text size" goes back.
- **Contrast and movement:** if your computer is set to more contrast or less movement, he follows it by himself. "Normal contrast"
  and "move normally" put his usual look back even then.

They are on his settings screen too, under "Easier to see", and kept in `settings.yaml` under `hud: easy:`.

## Work he does for you

Ask for a finished file and go and do something else. He says when it's ready and what is left for you to check.

| Say | What you get |
|---|---|
| "Compare the three best e-readers under 150 dollars and write it up as a document" | A Word document with his pick first, a table, and links to where he read it |
| "Turn these notes into slides", "make me slides about how Petra got its water, for a ten minute talk" | A PowerPoint with charts, photographs and notes for the speaker |
| "Go through these invoices and put them in a spreadsheet", "make me a spreadsheet to plan a trip to Rome" | An Excel file with working formulas, totals and a chart. What didn't add up or couldn't be read is listed |
| "Fill in this form with my CV" | A filled-in copy of a PDF or Word form. What he doesn't know stays empty, and he never signs or agrees for you |
| "Read through these CVs and tell me who to hire", "turn this into minutes with who does what by when" | A document that says what matters in them |
| "Make it shorter", "add a slide about costs", "add a column for the price per person" | A new version. The one before stays |
| "How's the document coming along?", "open it", "cancel the document" | Just that |

- **"These"** are the files you selected in their folder, the one you have open, or the ones you name. He reads PDFs, Word, Excel, PowerPoint,
  text and photos of pages, and a whole folder at once.
- **They go in** `Made for you` in your Documents. He never changes or replaces a file of yours, and sends nothing to anyone.
- **Read it before you use it.** He reads everything over once and checks each formula, but he can still be wrong. What he guessed or left open he says.
- **Your files are read by** the model that writes, Claude or ChatGPT, which can't open, send or change anything. What he looks up on the web is found by a
  separate step that sees your request and not your files. That step needs Claude.

Most take under a minute, and three to six with a look at the web. Settings are under `making:` in `config.yaml`.

## A whole job while you're away

| Say | What happens |
|---|---|
| "While I eat, find the three best padel rackets under 100 dinars, put them in a table and email it to my dad" | He says back what he will do, asks what he needs to know, and starts |
| "Have the slides for my history presentation ready when I'm back, from the notes in my history folder" | The same, with your own files |
| "How's the job going?", "Add this to the job: ..." | Which parts are done, or one part more |
| "Pause the job", "Carry on with the job", "Stop the job" | What it says |
| "How did it go?", "I'm back" | What he did, what he couldn't and why. "Open it" shows what he made |
| "What's waiting for my yes?" | What he has written but not sent, one at a time |

He asks everything he can think of before you leave. That includes whether he may send what you asked for without you seeing it first, and he
reads out the exact address or person. Say no, or nothing, and he writes it and waits for you. What he sends goes to the person you named, once.
Anything he thinks of on the way, even an answer to an email he read, waits for your yes.

Claude does the work, with your files, the web and your Chrome. It can read your email and calendar if the job needs that. Other services on your
Claude account can only be read from. He is told never to buy, order, book, post, delete or hand work in: he prepares it and leaves the last step
to you. In Chrome it only reads, unless you asked for something to be pressed or filled in on a site, and it never opens mail, chats or payment pages there.
Another Claude then checks each part, and what isn't right goes back once.

If one part gets stuck he goes on with the others. A question that comes up goes to your iPhone if you have set it up, and your answer there is
passed on. If you don't answer for a few hours, he finishes the rest and leaves that part to you. The computer stays awake until the job is done,
though not with its lid closed, and for up to six hours while it waits for your plan. If Jarvis is closed, the internet goes, or your Claude
plan is used up, he carries on by himself afterwards. Research, skills and vaults wait for the plan in the same way.
What he makes is in `workspace/errands`. Settings are under `errands:` in `config.yaml`.

## Watching a window for you

| Say | What happens |
|---|---|
| "Watch the Claude tab and press Allow whenever it asks for permission" | He watches it and presses Allow each time, until you tell him to stop |
| "Watch this window and tell me when it's finished", "... until 6" | He tells you, here or on your iPhone |
| "Whenever it stops, type continue" | He types that and presses Enter |
| "Are you still watching it?", "What have you pressed?" | What he has done so far, with the times on the display |
| "Stop watching" | He stops |

He looks at the window about once a second on your own computer, which costs nothing. Claude sees a picture only when something has changed, so a
quiet window can be watched for hours. Moving the mouse doesn't stop him. When there is something to press he waits until you have left the mouse and
keyboard alone for three seconds, looks again, presses, and gives the mouse and your window back. He doesn't press during a game.

He answers only the kind of thing you named, and picks "Allow once" over "Always allow" unless you said always. A button that sends, buys, deletes
or installs is left for you if you didn't mention that, and he tells you. He never presses anything in a terminal or a password manager.
In a browser he sees only the tab in front, so leave the right one showing. The computer and its screen stay awake while he watches. If it gets
locked, or the window is minimised, he says that he can't see it, and goes on when he can. Settings are under `screen_watch:` in `config.yaml`.
