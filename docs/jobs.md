# Jobs he does for you

Whole jobs he works through by himself, some of them while you are away.

[All pages](README.md)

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
  separate step that sees your request and not your files.

Most take under a minute, and three to six with a look at the web. Settings are under `making:` in `config.yaml`.

## When the internet goes away

Jarvis mentions an outage once. Ask **“What still works?”** for what you can do on this computer. Timers, reminders,
music files, opening apps, finding files and taking notes can all work here. Dictation needs the local speech model and a
working microphone. Your other computer and a phone on your home Wi-Fi may still be reachable. If just one site or one
assistant is down, the usual fallback still applies.

When a request fails because the connection is down, Jarvis offers to keep it. Say **“Do it when the internet is back.”**
He saves your words and the time on this computer. Only requests you make here by voice or typing can join this list.
You can also leave it and say “try again” yourself.

He works through the list in order, even after a restart. Questions and answers wait for a good moment here.
A finished message with a current yes can go while you're away. **“What are you keeping for later?”** reads the list.
**“Forget that one”** picks the last one he mentioned, or say **“Forget the first one.”** He asks before taking it off.
You can also delete entries under **Waiting for the internet** on the “What do you know about me?” page.

- Jarvis checks the connection once a minute and every five seconds while waiting. He needs three good checks in a row.
  He checks for the exact answer Google's or Microsoft's check page gives. A sign-in page doesn't count. The check includes
  none of your words.
- Saving a request gives no permission to send, buy, delete or submit. Jarvis reads it back and asks. A yes to a finished
  WhatsApp or email read back while offline covers only that message and recipient, for up to an hour. He asks again
  if the time has passed or the words are out of date. A changed draft stays unsent. Check attachments, copies to
  other people and drafts he couldn't read in full yourself. **“Send it at 6”** still sets a time.
- If a question has lost its point, like yesterday's “Will it rain tonight?”, he tells you and leaves it out. If he was
  cut off during an attempt, check what happened before asking again. He won't risk doing it twice.

Use `offline_later.enabled` in `config.yaml` to turn this off. Requests stay in `workspace/.jarvis_offline.json` on the
computer where you asked. Keep Jarvis running there to hear the answers and any questions.

## A whole job while you're away

| Say | What happens |
|---|---|
| "While I eat, find the three best padel rackets under 100 dinars, put them in a table and email it to my dad" | He says back what he will do, asks what he needs to know, and starts |
| "Have the slides for my history presentation ready when I'm back, from the notes in my history folder" | The same, with your own files |
| "How's the job going?", "Add this to the job: ..." | Which parts are done, or one part more |
| "Pause the job", "Carry on with the job", "Stop the job" | What it says |
| "How did it go?", "I'm back" | What he did, what he couldn't and why. "Open it" shows what he made |
| "What's waiting for my yes?" | The question already waiting, then drafts from errands one at a time. For a message he reminds you about, say "send it" to send it. A bare "yes" after this check leaves it unsent. |

He asks everything he can think of before you leave. That includes whether he may send what you asked for without you seeing it first, and he
reads out the exact address or person. Say no, or nothing, and he writes it and waits for you. What he sends goes to the person you named, once.
Anything he thinks of on the way, even an answer to an email he read, waits for your yes.

Claude does the work, with your files, the web and your Chrome. It can read your email and calendar if the job needs that. Other services on your
Claude account can only be read from. He is told never to buy, order, book, post, delete or hand work in: he prepares it and leaves the last step
to you. In Chrome it only reads, unless you asked for something to be pressed or filled in on a site, and it never opens mail, chats or payment pages there.
Another Claude then checks each part, and what isn't right goes back once.

Without Claude, or while its plan is used up, **ChatGPT does the work** and goes on where Claude stopped. It gets nothing but the tools Jarvis hands it, and
he looks at each step before it happens. It reads your files (never hidden ones, or those that hold passwords), looks things up, does sums and makes documents,
slides and sheets. It can't run programs, use your Chrome or change a file you have, so a job that needs those waits for Claude if you have it, and is otherwise
left to you with a note. What it reads for a job goes to OpenAI. It needs Codex 0.179 or newer: with an older one he says so and doesn't start. To keep longer
jobs on Claude alone, set `enabled: false` under `errands:`, `chatgpt:` in `config.yaml`.

If one part gets stuck he goes on with the others. A question that comes up goes to your iPhone if you have set it up, and your answer there is
passed on. If you don't answer for a few hours, he finishes the rest and leaves that part to you. The computer stays awake until the job is done,
though not with its lid closed, and for up to six hours while it waits for your plan. If Jarvis is closed, the internet goes, or your
plans are used up, he carries on by himself afterwards. Research, skills and vaults wait for the plan in the same way.
What he makes is in `workspace/errands`. Settings are under `errands:` in `config.yaml`.

### Checking a job when you get back

The job card lists the steps, which ones Jarvis checked and why anything is still open. **See proof** jumps to the observation
for that step, such as a window he found, a file and its size, a source from the search or what the second check found.
A file check only confirms the file is there. A source check only confirms the link appeared in the search.
If he has no check, the card says **Unchecked**. A draft waiting for your yes stays separate from a sent message.

Ask “How did the overnight job go?” to see the report again. **Undo** appears for changes he can still take back.
It names the changes and waits for your yes, even if you have given him another job since.
The card uses the results already on this computer and works with either account. Jobs that need Claude to run still need Claude.

### With the computer off

| Say | What happens |
|---|---|
| "Set up the cloud" | Once: he opens Claude with a message ready to send, and shows the few steps. Then type `link the cloud` and paste the address |
| "Research the best electric cars in the cloud", "In the cloud, write a study guide on the French Revolution" | It goes to that conversation, and he says when it is there. You can turn the computer off |
| "Finish the job in the cloud", "Finish the research with my PC off" | What he was doing here goes on there |
| "Shut down the PC" while he is on a job | He offers to send it up first |
| "How's the job going?", "Bring the job back", "Stop the job" | What it says |

The work is done by Claude in a conversation of your own on claude.ai/code. It counts towards your Claude plan, and costs nothing else. When the
computer is on again he fetches what came of it, turns documents into Word files, does what needs this computer (such as sending it to someone, with
the usual yes) and tells you. While the computer is on he also looks every few minutes.

- **What goes up** is what you asked for, not what he knows about you. For the text of a file, or his notes on a job begun here, he asks first and
  names the files. Passwords and keys are taken out. It then stays in that conversation until you delete it.
- **It can't reach** this computer, your email or your accounts. Those parts wait until the computer is on.
- **If it doesn't go up**, or nothing comes back, he does the job here and says so. "Unlink the cloud" ends it.

## The Iron Legion

"Send the legion to compare five days in Rome, Athens and Istanbul" splits a big job between a few small Jarvises. You see them
fly out from him, each looks into its own piece on the web at the same time, and as each is done it flies home. Then he joins what they
found and tells you one answer.

| Say | What happens |
| --- | --- |
| "Send the legion to find me a gaming PC under 700 dinars" | He splits it and they go. "Find me a ..., and send the legion" works too |
| "Send the legion on that" | The same, for what you just asked |
| "How's the legion doing?" | Who is out, on what, and how many are back |
| "Recall Mark 2", "call off the legion" | One stops, and the rest go on without it, or all of them stop at once |
| "Open the legion's report", "read me the legion's report" | The whole answer with its sources |

- **They only find out.** They search the web, read, compare, work out and write. They can't send, buy, open or change anything, and
  can't see your files or messages. Each is told its own task and your town, and nothing else.
- **What it costs:** each small one is a Claude of its own, and there are two short calls to split the job and join the answer. So he sends
  as few as the job needs, four at most, on Sonnet, with a limit on time and look-ups. He asks first when 75% of your plan is used, or
  after four trips in a day.
- If one doesn't come back he tells you what is missing. If the plan runs out or you close him, what was found is kept, and only
  the others go out again.
- `legion:` in `config.yaml` has the settings. To see it: `?demo=legion`.

## Mission mode

"Plan my trip to Aqaba" fills his whole display. He becomes the map in the middle, with the days beside him, what it costs and the jobs to do, and
he works through them while you watch or while you do something else.

| Say | What happens |
|---|---|
| "Plan my trip to Aqaba", "plan our weekend in Petra for under 200 dinars", "mission mode: my birthday party" | He asks what he needs to know, such as the days and the budget, and starts |
| "Show me day two", "zoom in on the fort", "show me the whole way", "zoom out" | Turns the map and the days to it. The mouse and its wheel work too |
| "How much is left?", "raise the budget to 300" | What he has found so far, and a new limit he keeps to |
| "Add snorkelling to the mission" | One more thing to work out, also when he had finished |
| "How's the mission going?", "what's next on the trip?" | Said in a sentence |
| "Close the mission", "show me the mission" | It leaves the display and comes back. The work goes on meanwhile |
| "Pause the mission", "stop the mission", "delete the mission" | What it says |

- **He books and pays for nothing.** He finds the times, the prices and the pages, puts what has to be booked on the timeline, and leaves that step to you.
- **Every price says where it comes from.** Until he has found one, there is only a line without a figure.
- **A trip with its days** gets its packing list, the forecast and the reminder to pack as well (see your trips).
- The map is on your computer: coasts, borders, main roads and towns, with your stops numbered as in the days. It has no streets, and the
  line between stops is straight. Coasts, borders and roads are [Natural Earth](https://www.naturalearthdata.com)'s, towns [GeoNames](https://www.geonames.org)'
  ([CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)). `tools/atlas.py` makes the file.
- It is one of his longer jobs, so all of the above holds: Claude does the work, another Claude checks it, and it goes on after a restart.

Settings are under `missions:` in `config.yaml`. The missions are kept in `workspace/.jarvis_missions.json`.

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
keyboard alone for three seconds, looks again, presses, and gives the mouse and your window back. He doesn't press during a game, and never in one.

He answers only the kind of thing you named, and picks "Allow once" over "Always allow" unless you said always. A button that sends, buys, deletes
or installs is left for you if you didn't mention that, and he tells you. He never presses anything in a terminal or a password manager.
In a browser he sees only the tab in front, so leave the right one showing. The computer and its screen stay awake while he watches. If it gets
locked, or the window is minimised, he says that he can't see it, and goes on when he can. Settings are under `screen_watch:` in `config.yaml`.

### Tell me when my match is found

| Say | What happens |
|---|---|
| "Tell me when my match is found", "Buzz my phone when the queue pops", "Watch my queue" | He watches the game, and says so here and on your iPhone the moment the match is there |
| "Tell me when the Steam download finishes", "... when Fortnite is done updating" | The same, for a download or an update |
| "Buzz me when the export is done", "Tell me when the Premiere render finishes" | The same, for a long export |

He only looks and tells: he never presses accept or anything else in a game, and never reads a game's memory or files, so that no anti-cheat has a
reason to object. You can leave the window behind others, but not minimised, as then there is nothing to see. A queue is given up after two hours,
a download or export after twelve. Your iPhone is buzzed if it takes his alerts ("connect my phone"), even while you are at the computer.
