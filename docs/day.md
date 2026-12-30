# Your day

Briefings, reminders, deadlines, trips and parcels.

[All pages](README.md)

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
- **Topics:** "follow Formula 1 in my paper", "take padel out of my paper", "what do I follow in my paper?". Up to six. The topic's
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

**Welcome back** is off by default. Say "welcome me back" to turn it on. A few seconds after you unlock or use
the computer again after 20 minutes away, Jarvis gives you one sentence if there's news. He names people who
wrote, reports on jobs and scheduled messages and mentions what's coming up. He uses existing alerts without
opening a chat or starting Outlook or WhatsApp. Ask "what did I miss?" for anything still waiting, including
game news. Questions that need your answer still come separately. Say "stop welcoming me back" to turn it off,
or set `enabled` and `minutes` under `welcome_back:` in `config.yaml`.

## What needs you

> "What needs me?" "Is anything waiting for me?" "Hide what needs me."

His home screen keeps a short list, most urgent first: schoolwork and tests up to tomorrow night, IA dates and this
week's IA step, an email or message he wrote that waits for your yes, and people waiting for a reply. Overdue work is left
out. The small cross takes something off the list for good. The same list is on your phone, between what is next and the
weather, until you start talking to him. It uses what he already knows, so it costs no model call.

## Timers, alarms and reminders

"Set a pasta timer for 8 minutes", "wake me up at 7", "remind me to call mum at six", "how long
is left on the timer?", "cancel all reminders". They are kept on the PC with no ChatGPT call
(`workspace/.jarvis_reminders.json`). **Jarvis has to be running to speak up.** Anything that
came due while he was closed is mentioned the next time he starts. An alarm is repeated a few
times until you say something.

### Midnight, clock changes and flights

“Wake me at 7” means 7 AM in the computer's time zone. Let the computer change zones when you land.
“Remind me in two hours to stretch” counts 120 real minutes, including sleep. Timers and snoozes work the
same way. A timed calendar appointment keeps its moment and appears at the local time. An all-day event
or a passport expiry keeps its date.

At 1 AM, “wake me at 7 tomorrow” means the coming morning. Jarvis says the date. From 5 AM, or if the
requested time has already passed, he uses the next day. “Remind me on the 31st to pack” finds the next
actual 31st. A monthly repeat on the 31st uses the last day of a shorter month, then returns to the 31st.

If a clock change skips the requested time, Jarvis uses the first valid minute. If the hour repeats, an
alarm rings once. After sleep he checks the latest repeat, so an old one cannot hide the one due now.
He leaves very late alarms quiet and asks again before sending a missed message. Older saved waits
without a time zone keep their original local reading.

### When several things happen at once

If a timer rings while Jarvis is answering, he finishes the line before speaking again.
Your phone gets the answer to its own request. Answer a quick box question in the same
box. A job that couldn't ask its question waits for another chance. If you said “yes”
before Jarvis asked a different question, he won't use it for the new one.

### Walk me through it

“Walk me through making pancakes”, “walk me through changing a bike tyre” or, with a recipe open in a browser,
“help me cook this step by step”. Claude or ChatGPT reads the page or looks up sources. Say “ready” after the list, then “next”,
“back”, “repeat”, “how much butter?”, “how long?”, “start the timer”, “stop the timer”, “pause” or “carry on”.
For other questions say his name first, as in “Jarvis, for six people” or “Jarvis, what can I use instead of eggs?”
He uses US cups and keeps weights and volumes separate. After ten quiet minutes, a mute, a call, a game, a lesson or a
restart, say “Jarvis, where were we?” the same day. “Stop” ends the walkthrough and leaves your timers running.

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

## When something happens, do something

"When Omar replies, open my physics notes and tell me." "When my download finishes, shut down the PC." "Whenever I open Rocket League, mute Discord."
"When" is once, "whenever" and "every time" is every time.

- **What can happen:** someone messages you on WhatsApp or emails you, a web page changes, drops below a price or has tickets, a mark arrives on
  Toddle, a file finishes downloading (in your Downloads folder), a program or a game opens or closes, you come back to the computer, one of his own
  longer jobs is done, or something is to be seen in a window ("when the render finishes").
- **What the message says:** "when Omar says he's coming, play some music." Claude or ChatGPT, with no tools, is shown what that person writes and answers yes or no.
  If it can't tell, he says so and does nothing.
- **What he does** is anything you can ask him for. If "the doc" could be several, he asks when you set it. **Sending still waits for your yes**, unless "always allow" is on.
  Shutting down is agreed when you set it, and comes with a minute's warning.
- **When you're away** he does it without a sound and tells you afterwards. In the middle of something else, he waits until that is over.
- **Seeing to them:** "what are you waiting for?", "cancel that", "don't open my notes when Omar replies".
- **Safety and privacy:** what others write only decides when, never what he does. It isn't kept or logged. He knows a message by its last line in WhatsApp's
  list, so nobody sees that it was read.

He has to be running. A "when" that hasn't come after three months is dropped, and he says so. They are kept in `workspace/.jarvis_reactions.json`.
`reactions: enabled: false` in `config.yaml` turns this off.

## Rules for new files

Say **“Whenever a PDF lands in Downloads, move it to School”** or **“Rename every scan by its date”**. Name an existing folder. Check the folders and action, then say yes.
“Whenever” runs each time, “when” just once. A scan means a PDF or picture whose name starts with “scan”. The short form watches Downloads.
A fixed name works too, for example **“Whenever a PDF lands in Downloads, rename it to Invoice”**. Jarvis keeps the extension and adds a number if needed.
For dates Jarvis uses the photo date when available and the last saved date otherwise.

You can also ask **“Whenever a photo arrives in Downloads, copy it to Pictures”**, **“Sort every new PDF by month”** or **“Whenever a picture lands in Downloads, turn it into a PDF”**.
Rules watch the top level while Jarvis is running. They leave existing files alone on startup and wait for new ones to stop changing.
They skip links and cloud placeholders, use free names and never launch a viewer. A move stays on the same drive. A rule's results won't start another job.

Say **“What are you waiting for?”** to list rules and **“cancel that”** to stop the rule just discussed.
Say **“undo that”** to reverse the last file change. Jarvis may ask which change you mean.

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
- **Not the same as** "remember that ...", which is for Jarvis to know ([the names](talking.md#your-notes-names-jarvis-should-know)), or "my notes on
  enzymes", which are your [school notes](school.md#answers-from-your-notes). "Note down that Mr Haddad is my physics teacher" still goes with the names.
- If you have no notes of your own yet, "read my notes" and "open my notes" mean your files, as before.

## Your diary

> "What was I up to this time last year?" "What did I do on 3 March?" "Read me yesterday's diary." "When did I last play padel?"

Each night, once you've gone quiet, he writes a few lines about your day. If he was closed by then he does it the next time he is on, up to two weeks
back, so on the first evening he also fills in the last days he still knows about. He never reads from it unless you ask.

- **What it is made from:** what you studied, played, finished and handed in, what he did for you, your calendar if Outlook is open, and what you
  asked him. One short call to Claude or ChatGPT turns that into sentences. A sentence with a name or number he wasn't given is thrown out.
- **What never goes in:** health, money, religion, love life, passwords and the like, websites and apps, and what other people wrote to you.
- **Your own words:** "Dear diary, we won the final" or "write in my diary that today was a good day" goes in as you said it, whatever it's about.
  "Put the dentist in my diary for Friday" is still your calendar.
- **Taking things out:** "Leave today out of my diary", "delete yesterday's diary", "delete my diary" (he asks first). "Forget that I ..." takes
  out what the last two weeks say about it. "Stop keeping my diary" ends it and keeps what's there. It is on the page of all he knows about you too.
- It stays in `workspace/.jarvis_diary.json`, and on your other computer if you share his memory. What he reads out isn't kept in the
  conversation or the log, and its card stays off the lock screen. Settings are under `diary:` in `config.yaml`.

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

### Where did my money go?

Type “look for my receipts in me@example.com” or let him use your orders mailbox when he asks. “Show me my spending” puts this
month's receipts on a private card, one total per currency. Cash, other cards and other mailboxes may be missing. Ask “how much
did I spend on games in November?”, “compare it with last month” or “make that a spreadsheet”. If he takes a bare $ as US dollars,
he says so on the card. **Not counted** lists uncertain receipts and why he left them out. Say “count row two” to confirm a
verified total and remember its sender. Say “row two”, then “that's food” to remember the shop or “that wasn't mine” to leave
just that purchase out. “Undo that” reverses a change. He only reads amounts aloud when asked.
Delete **Spending** under **What I know about you** to stop checks and clear `workspace/.jarvis_spending.json`.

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
