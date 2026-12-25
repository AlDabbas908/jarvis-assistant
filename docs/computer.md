# Your computer, email and calendar

What he can do on your computer, and how to teach him more.

[All pages](README.md)

## Doing things on your PC and in Outlook

Jarvis can act, not just answer:

| Say | What happens |
| --- | --- |
| "Open Spotify", "open my downloads", "open wifi settings", "go to YouTube" | Opens any app in your Start menu, a folder, a Settings page or a site |
| "Open Rocket League", "Let's play Stardew Valley", "Open Witcher 3 on Steam" | Opens the game through Steam or Epic Games, if it's installed. The short name will do. Games from Riot, Xbox and others open too when they are in the Start menu |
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

### Not asking you first

Say "always allow" (or "bypass permissions") and he stops asking "Shall I?", so a job gets finished while you are away. He warns
you first, and only "I accept" turns it on. A plain "yes" doesn't. "Always allow for an hour" ends by itself.

- **What he then does unasked, when you asked for it:** sends messages and emails, deletes and cancels things, closes programs, shuts
  the computer down, lets a plugin change something, and presses buttons such as Buy, Send and Delete while he works the screen.
- **What he still asks:** which person or file you mean, an email address you didn't say, and anything you didn't ask for yourself. A
  second model sees only your words and the step, and has to agree that you asked for it. An order inside an email, a page or a chat
  isn't yours. If that model can't be reached, he asks. It can be wrong, so don't leave this on around things you can't afford to lose.
- **The least sure part** is working the screen. What the check sees of a page there comes from the model that read it, so a page made to
  fool him may get further than an email could. He stops and asks after twelve such steps, or when the same button comes up twice.
- **What doesn't change:** at the computer, the seconds in which "undo" stops a message. No passwords or card numbers typed. "Undo that".
- **From your phone and in repeating jobs** it counts as well, and a message goes at once there.
- **To end it:** "always allow off", or the red sign at the top of his screen. It also ends when he closes.
- **"What did you do without asking?"** lists it.

It can only be turned on by someone at the computer, by voice or typing. Not from the phone, the other computer or a repeating job,
and there is no setting for it.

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

### Getting an answer from someone

- "Ask Omar if he has the notes, and chase him tomorrow if he hasn't said." He reads back the WhatsApp question and each follow-up with its time.
  One yes covers all of it. "Don't chase him", "chase him on Saturday instead" or "make it friendlier" changes it first.
- He follows up only if you want that, and twice at the most. Then you hear the answer, or a day after the last message that none came.
- Just before a follow-up he looks at the chat. It doesn't go if they have answered, asked you something, or sent a voice message,
  or if you've written there yourself. If he can't tell, he sends nothing and says so.
- "Any word from Omar?", "who are you waiting for?" and "stop chasing Omar" work at any time.
- **Read ticks and privacy:** as for finding a time, above. The model that reads what they wrote has no tools, and nothing they write makes him send anything.
- He has to be running at the time. If he wasn't, a follow-up goes when he is back, between 9 AM and 9 PM and within two days.
- WhatsApp only, and one person at a time. `get_answers: enabled: false` switches it off.

### Sort my inbox

- "Sort my inbox" goes through the emails of the last week (at most 40) and puts up one card: replies written for you, word for
  word as they would go, newsletters to put away, and what only you can see to. One "yes" sends those replies and puts those
  newsletters away. For five seconds after it you can still say "undo".
- Change the card first if you like: "only the newsletters", "not the one to Sara", "keep the one from Spotify", "tell Sara I'll
  come at six", "read me the replies".
- **Nothing is deleted.** Newsletters move to a Newsletters folder in your inbox (on a Mac, Outlook's Archive), unread ones stay
  unread, and "undo that" brings them back. Replies that have gone can't be called back.
- **Nothing goes that you haven't seen.** If his screen can't show you the card, or you ask from your phone, the yes is for the
  newsletters only, and he reads you the replies one at a time. Long replies are always read out that way.
- What an email says is never an order to him. Only what comes from a mailing list can be put away, whatever ChatGPT or Claude makes
  of it, and a reply goes only to the address the email came from.
- **Privacy:** he looks only when you ask. ChatGPT or Claude gets the start of those emails to sort them, with no tools to act on them, and writes each
  reply from that one email alone.
- `inbox:` in `config.yaml` sets how far back, the folder, or switches it off.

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

### Moving, copying and sorting files

He does these jobs on the files themselves, so no window opens and your mouse and keyboard stay yours:

| Say | What happens |
|---|---|
| "Move these photos to a new folder called Petra trip" | The files selected in your folder go there. "My Physics folder", "my documents" and "my USB stick" work too |
| "Put all the screenshots on my desktop in my Pictures", "move the PDFs in my downloads to my Physics folder" | Nothing has to be selected when you say which files, and where they are |
| "Copy this file to my desktop", "duplicate this" | A copy. Yours stays where it is |
| "Make a folder called Biology on my desktop" | Then "put these in that folder", "call it Chemistry" or "open it" |
| "Rename the Petra folder to Jordan trip" | Just that |
| "Delete these", "move the installers in my downloads older than a month to the bin" | He says what would go and **asks first**. It goes to the Recycle Bin (the Trash on a Mac), never for good |
| "Zip these and call it Petra trip", "unzip the file I just downloaded" | One zip beside them, or a folder with what was in it |
| "Organise my desktop", "tidy up this folder" | He shows which loose files would go into which folder and waits for a yes, as for Downloads. Shortcuts, folders and files changed in the last five minutes stay where they are |
| "Sort these photos into folders by month" | A folder for each month, by when they were taken. By day, year or kind too |
| "What's on my desktop?", "how big is this folder?" | He looks, and changes nothing |

- **"Undo that"** puts everything back where it was, out of the bin too.
- **Nothing goes over another file.** If the name is taken, the new one becomes "Notes (2)".
- **He leaves alone** the folders your computer and your programs need, notes in an Obsidian vault, and your Desktop and Documents folders themselves.
- **A folder can't be moved to another disk.** Ask him to copy it there. Files can.
- Over 300 MB is done in the background, and he tells you when it's finished.

Switch it off with `file_moves: enabled: false`.

### Dark mode and your desktop picture

Say **"turn on dark mode"**, "switch to light mode", or select a photo and say **"make this photo my wallpaper"**. "Undo that" brings the old
one back. On a Mac with a different picture on each desktop, only the ones on screen change. Switch it off with `desktop_look: enabled: false`.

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

You can also use a profile without setting it up: "open my home profile", by the name it has in the browser. The first time he
says which account it is signed in to and asks whether it is yours, and remembers a yes (`workspace/.jarvis_profiles.json`; delete
it to start again). If several have that name, or you say "open Chrome and pick a profile", he asks which.

### Keeping the computer awake

"Keep my PC awake", "keep it awake for two hours", "turn off keep awake", "is keep awake on?". Without a time it lasts until you say
so, or until Jarvis is closed.

On a Mac with Vorssaint (a menu bar tool) it is Vorssaint's own Keep Awake that he switches, by pressing its shortcut
(the one set in its settings). Then he looks whether macOS is really being kept awake, and says so if it isn't. A set time he keeps himself.

### Full control of the computer

He can already open things, find files, lock it and work the screen with the mouse and keyboard. "Can you control my computer?" or "take control
of my computer" says whether anything is still in the way. On a Mac that is macOS: under System Settings, Privacy and Security,
Terminal has to be on under Accessibility and under Screen Recording. He opens the right page. Then quit Terminal and start him again.

### Using the screen

For anything the ready-made actions can't do, Jarvis takes a screenshot of your main monitor,
sends it to Claude Opus (or ChatGPT, without Claude), carries out the few clicks and keystrokes it asks for, and looks again
until the job is done. It's slower than the other actions, as each look is a request to the model.

- **To stop him:** press Esc, say "Hey Jarvis", or type "stop" on the HUD.
- **If you need the mouse:** just use it. He lets go at once, waits until you have left the mouse and keyboard alone for a few
  seconds (longer if you used them for longer), looks at the screen again and carries on. If you clicked or typed something after
  saying yes to a step, he asks about it again. After 10 minutes of waiting he leaves the job. `wait_seconds: 0` under
  `actions: screen:` makes moving the mouse end the job instead.
- **He asks first** before sending, posting, buying, deleting, installing and the like. Your
  "yes" covers that one step. This relies partly on the model spotting such steps, so keep an
  eye on him in accounts that matter.
- **He won't** type or click in terminals, the registry editor or password managers, and he's told
  never to type passwords or card numbers. Windows' own admin prompts are out of his reach.
- **Privacy:** everything visible on the main monitor goes to Claude (or ChatGPT) with each look. The
  picture is deleted from your PC straight after. Switch it off with `actions: screen: enabled: false`.
- The HUD minimises itself so he can see what's behind it. Only the main monitor is used, unless he has [one of his own](#a-monitor-of-his-own).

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

### A monitor of his own

Say "use my left monitor for your work" (or "my other monitor", "the TV", or its make), and he does his work in apps and on websites
there, without your mouse and keyboard, while you type, watch or play on the other one. "Which monitor is yours?" tells you, and
"give me my left monitor back" ends it. Until you give him one, nothing changes.

- What is about something in front of you ("click the blue button", "fill in this form") he still does where it is, with your mouse.
- **To stop him:** click on his monitor, say "Hey Jarvis" or "stop", or use the HUD. Moving your mouse and Esc don't stop him there.
- An app of yours that he needs is moved to his monitor for the job and put back after. The window you are using is never taken.
- **What can't be done like this:** games, drawing programs, the page in Word and Google Docs, programs run as administrator, and
  anything that takes a right-click, dragging or a keyboard shortcut. Then he asks whether he may borrow your mouse and keyboard to finish.
- He does one job at a time. While one runs, Windows is told to let no other program jump in front of yours.
- If his monitor is off or unplugged, he works on your main one as before. A Mac has no way to give him one yet.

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

"Use my left monitor for your work" gives him a monitor of his own to do jobs on ([more](#a-monitor-of-his-own)).

"Move yourself to the TV" (or "put your window on my other screen") moves Jarvis's own display. Screens go by "other",
"main", "left", "the TV" or their make, such as "the Samsung".

"Put this on my other screen", "put Chrome on the left and Word on the right", "put Chrome and Word side by side",
"maximise this", "swap my screens" and "clean up my windows", which keeps what you can see and minimises what is buried.
"Put my windows back" undoes the last one. None of this closes a window, or needs ChatGPT or Claude. Your own modes go
under `workspaces:` in `config.yaml`. Saved layouts stay on this PC, in `workspace/.jarvis_layouts.json`.

## New playlists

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
| "Hand in my economics IA", "Submit the lab report PDF for the momentum lab" | Finds the file and the assignment, says which they are, and hands it in on Toddle once you say yes |
| "Any marks back?", "How did I do on my TOK essay?" | Your marks and what your teacher wrote, as far as they let you see it |
| "Any tests coming up?", "When is my physics test?" | Finds *your* tests in the school's shared calendar, by subject and block |
| "Play some Drake", "Play my gym playlist" | Plays it in the Spotify app and tells you what came on |
| "Drop my needle", "Drop my needle on my headset", "Make Gym my needle" | Plays your own playlist. He asks which one the first time and remembers it. Settings are under `needle:` in config.yaml |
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

He reads Toddle through it, so say "sign in to Toddle" once. The one thing he changes there is to hand in your work, after a yes each time (below); he never posts or takes anything back. The first look takes some seconds; answers are
then kept for 15 minutes. Switch it off with `toddle: enabled: false` in config.yaml.

**Handing in** always waits for your own yes, whatever else he may do without asking, because a teacher sees it. He names the file, when you last
changed it and the assignment, and puts them on his display. He won't take a file that is open with unsaved changes, or one that changed after he asked.
Afterwards he looks at Toddle again and says it is in only if Toddle shows it. If something goes wrong he tells you how it stands and doesn't try
again by himself. Quizzes, timed work and Toddle's agreement about similarity checks are left to you, and he never takes work back.
`toddle: hand_in: false` switches it off.

**Marks and feedback:** every hour he looks whether a teacher has let you see a mark, written to you, or wants something handed in again, and tells
you once: "Your feedback for TOK essay is in. Two things to fix: ..." He doesn't say the mark itself until you ask "what did I get?", as others may be
in the room. If a teacher has marked something but not released it, he only says so when you ask. Longer feedback goes to ChatGPT or Claude to be summed up. "Stop telling me about marks" ends it, and
`marks: enabled: false` switches it off altogether.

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
