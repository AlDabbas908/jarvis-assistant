# Your computer, email and calendar

What he can do on your computer, and how to teach him more.

[All pages](README.md)

## Doing things on your PC and in Outlook

Jarvis can act, not just answer:

| Say | What happens |
| --- | --- |
| "Open Spotify", "open my downloads", "open wifi settings", "go to YouTube" | Opens any app on this computer, a folder, a Settings page or a site |
| "Open Rocket League", "Let's play Stardew Valley", "Open Witcher 3 on Steam" | Opens the game through Steam or Epic Games, if it's installed. The short name will do. Games from Riot, Xbox and others open too when they are in the Start menu |
| "Open Toldun" (misheard) | Asks "Did you mean Toddle?" Say yes, or the name again, and he remembers it for next time |
| "Open Moon Diggers" (not in the Start menu) | On Windows he also knows programs by their desktop icon, by Windows' list of installed programs, and by the programs you have started before, such as one you only unzipped. One you have never opened he looks for in your folders, and asks before he starts it |
| "It's an app" | Straight after he couldn't find something: he looks again, everywhere, and offers the app with the closest name. "It's an app called Moon Diggers" works too |
| "Play lofi on YouTube", "google best shawarma in Amman" | Opens the search |
| "Put it on the speaker", "back to my headset", "play some Drake on the JBL" | Moves all sound there, Jarvis's voice too unless you gave it a speaker of its own. Calls stay put. Asking for music moves it to the speaker by itself once your speaker is named under `sound:` in `config.yaml` |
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
| "Check my email", "read the latest email from Sara" | Reads your configured inbox aloud |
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
If one needs your yes, the ones after it follow by themselves once you answer. "No" skips that step and anything
that depends on it. He remembers your answer when he plans the rest of the request. "Cancel" drops the rest as well.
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
dentist appointment" picks one from the last day, "and the one before that" goes further back, and "put that back"
changes your mind again. If you have asked for something else in between, he says what he is about to undo and waits for a yes.

He looks first whether it is still as he left it. An event or file you have changed since is left alone. Files aren't
deleted but moved to `workspace/undone`. Some things can't be undone, such as a sent email or message, a closed window or
an emptied recycle bin, and then he says so. "Undo" by itself is still Ctrl+Z, unless he did something in the last minute.

"What did you do today?" (or yesterday, last night, this week) reads out what he really did, from a list written as each
thing worked. It stays on this PC for two weeks, in `workspace/.jarvis_deeds.json`: who a message went to, never what it said.

#### Undo several requests

Say **“Undo the last three”**. He tells you which changes he can reverse and waits for your yes. One request
can contain several steps. He starts with the newest request and works backwards, stopping at a conflict.
If you changed the file or setting, a yes to “check again” only repeats the check. It never permits overwriting your edit.
Set `undo.ask_first: true` in `config.yaml` to hear a question even for one recent change.
The [action table](undo.md) lists the limits for each tool, page, phone control and worker.

Undo details for saved actions last **24 hours** on this computer, including across a restart. The activity list lasts
two weeks. Private text, open apps and some active jobs can only be undone during the same session. You can withdraw
a file from the phone page, but a downloaded copy stays on the device. A print job can only be stopped while the same
job is still in the queue. Printed pages, delivered messages and completed purchases can't be recalled.
For a clipboard copy, only previous plain text already in today's clipboard history can come back. Clearing that
history or copying anything else prevents the restore.

A timeline’s picture, spreadsheet and optional slide go back together. A word list and the flashcards you later
made from it are separate requests. Undo leaves source workbooks and PDFs in place. It asks before moving a
cleaned table or stamped copy aside, or putting a GIF in the bin. If an output has changed, it stays where it is.

### Editing in Word by voice

Bring your document to the front in **Microsoft Word for Windows or Mac**. On a Mac, leave just that one
document open in Word and close any dialog. Pages doesn't support these edits. The first time, macOS asks
whether Terminal can control Microsoft Word. If you said no, open **System Settings → Privacy & Security →
Automation**, turn on **Microsoft Word** under **Terminal**, then restart Jarvis.

| Say | What happens |
| --- | --- |
| “Move the second paragraph to the end” | Moves the paragraph with its spaces. Word counts paragraphs and sentences from the start of the document. |
| “Cut the last sentence” | Selects the sentence and asks first. Say no to leave it alone. |
| “Join paragraphs one and two” | Replaces the break between neighbours with a space. |
| “Change every colour to color” | Replaces whole words, including “Colour” and “COLOUR”. Leaves “colours” alone. |
| “Make the introduction shorter” | Rewrites the first paragraph under Introduction, or the first non-empty paragraph if there's no heading. He selects and reads back the result. |
| “Put that sentence back” or “Put it back” | Reverses the last edit in one request. If the document has changed since, he stops. |

“Reword the paragraph about friction” works too. When several passages fit, he selects one and asks. Say no
and give its number to pick another. **“Make this shorter”** still works on your own highlight.

In Word for Windows you can also say **"shorten the second last sentence"** or **"rewrite the paragraph under the third
heading"**. Headings are Word heading styles or outline levels. A rewrite there also gives the writing model at most a short
heading for context. Turn off `word_edit.heading_context` to leave the heading out. For a long document he keeps the
headings, paragraph openings and lengths in memory while it stays the same. For a saved local .docx he builds that outline
directly from the file. For unsaved changes he uses Word's live XML to check for typing and changes of formatting,
including before undo. He asks Word for the exact range to edit.

The text is checked locally against the expected result, including the words outside the edit. Only a rewrite
sends a passage to ChatGPT or Claude, with your writing preferences. The passage and readback stay out of
the conversation history and debug log. Jarvis never saves the document. Windows uses Word's undo record.
On Mac he keeps the old words and formatting for the affected ranges in memory so a single request works
even when Word splits the edit into several steps. Do this before closing Jarvis. To switch off voice edits
in Word, set `word_edit.enabled` to `false` in `config.yaml`.

Use an editable document with Track Changes off and no outstanding revisions. For safety, he leaves documents
with tables, fields, pictures, comments or footnotes alone. He also leaves a rewrite or word replacement alone
if the words to change mix bold, italic or underline.

#### Trying it on a real Mac

1. Use a disposable Word document with four paragraphs, **Introduction**, **“The colour of the sky is blue.” 🪶**,
   **Colour and colours. Another sentence.** and **لون السماء أزرق.** Set the Arabic paragraph right to left
   and right aligned. Give the second paragraph a uniform bold font. Keep a copy for comparison.
2. With just that document open, try the move above. Check the selection, quotes, emoji, paragraph spacing,
   bold and Arabic direction. Say “put it back” once. Compare every paragraph and its formatting with the copy.
3. Try the colour change and undo it. Join two paragraphs and undo. Cut the last sentence, first saying no,
   then yes on a new request. Say “put that sentence back”. Check that the last paragraph mark is still there.
4. Try shortening the introduction once signed in to just ChatGPT and once with just Claude. Check the readback
   and selection. Type during a rewrite, move the selection before confirming a cut, then change the font after
   a successful edit and try undo. Each time Jarvis should leave your own change alone.
5. Try Pages, no document, two Word documents, a dialog, a read-only copy, protection and Track Changes in turn.
   Also try a mixed bold and italic passage, a table, a footnote, a comment, a picture and a field separately.
   Check that each refusal explains why and leaves the text alone. Check the permission denial and recovery above.

### Going through a teacher’s Word comments

Open a saved document in Word for Windows and say **“Go through my teacher's comments”** or **“What did my teacher
say about my essay?”**. You can also select one .docx file in Explorer or Finder, or say **“Go through the comments
in Village Trade.docx”**. On a Mac, save first. Jarvis uses the saved file.

He reads the author, marked words, comment and replies. Add **“including resolved ones”** to hear closed threads.
Say **“next comment”**, **“skip”**, **“no”**, **“go back”** or **“stop”**. At the end he counts the fixes, skips and
comments left. A fresh review starts at the first unresolved comment, even if you fixed the wording last time.

* For a wording suggestion, only the marked text goes to ChatGPT or Claude. Try **“say it shorter”** or dictate
  **“write that the demand is elastic instead”**. For evidence, sources, figures or your own reasoning he asks you
  for the words. **“Add my survey had 25 responses”** appends your words. He reads the proposal before changing anything.
* **“Yes”** replaces just the marked words with a tracked change. The comment stays open. **“Yes and resolve it”**
  also marks the thread resolved. **“Mark it resolved”** changes only its status.
* To write a reply, select or name the saved file and say **“reply to this comment saying I used the survey”**.
  He reads it back and asks first. Replies go only into the reviewed copy. He never posts through a live Word window.
* **“Undo that”** takes back the last fix and **“undo all of them”** takes back the round. Use these while reviewing
  or just after the count. If you change the document yourself, start the review again.
* In the Word window he restores your Track Changes setting and leaves saving to you. For a selected or named file,
  the first change makes a reviewed copy beside the original. He tells you its path. Select that copy next time.
* He reads comments on pictures, tables, multiple paragraphs, missing words and mixed formatting, leaving unsafe
  edits to you. He never sends or hands in the file. PDF and Google Docs comments aren't supported. Feedback on
  Toddle or in email still belongs to those services.

The review runs at the unlocked computer. Jarvis keeps no review log. Switch it off under `teacher_comments` in
`config.yaml` by setting `enabled` to `false`.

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

### Reusable texts

Highlight words in an app and say **“Save this as my absence email.”** To use the clipboard, say “Save what I copied as my absence email.”
With nothing selected, he asks you to dictate the words. You can also say “Save what I dictate as my absence email” and speak the text in one reply.
Say “new line” or “new paragraph” while dictating.

- For “Dear [name], I will be away on [date]”, he offers to leave the name and date open. He also spots greetings such as “Dear Ms Dina” and dates such as “14 January”.
  Say yes or no to each. A no keeps those words as written. Use brackets for other gaps such as [class].
- Click in the box and say **“Paste my absence email for Tuesday, to Ms Dina.”** He asks for missing answers. Say “cancel” to leave the box alone.
  For another gap, try “with class Biology”. If two names sound alike, he asks which one.
- He uses Paste on Windows or Mac and puts the clipboard back. He never presses Enter or sends the text. Bold and web links carry over when the app provides and accepts HTML.
  If the window changes or a terminal or password manager is in front, he stops. Some apps silently ignore Paste, so check the box.
- **“Write Sara my absence email”** uses your usual mail draft and signature. He asks before sending.
- “What texts have I saved?” shows the names and gaps on his display. “Change my absence email” uses a new selection or asks for the replacement.
  He asks before replacing or deleting. “Undo that” straight after replacing brings the old version back. Say “delete it” after using one, or “delete my absence email”.
- Texts stay on this computer and follow spoken notes to your other computer if you linked them. You can also delete them in **What I know about you**.
  He refuses likely passwords, card numbers, keys and sign-in codes. The words are data and stay out of the planner. No model sign-in is needed.
  Under `reusable_texts` in `config.yaml`, `enabled` switches this feature on or off and `date_format` defaults to the computer's date style.

### Typed with the wrong keyboard

Highlight the text and say **“Fix the keyboard”** or **“I typed that in the wrong language.”** For example, `اثممخ`
becomes `hello` and `lvpfh` becomes `مرحبا`. With nothing selected, leave the cursor just after the mistake. He works
back from the last word over consecutive mistakes on that line. He doesn't monitor your keystrokes. Select the exact
passage for anything longer, including several paragraphs.

He checks English and Arabic words against fixed key tables on this computer, with no model or internet. He keeps
recognised words, links, email addresses and numbers. The lists are small, so for an unfamiliar name or a word that
makes sense both ways he can show both readings and ask. The same Arabic letters can come from different keys.
For example, `لا` could be `b` or `gh`. In his own typing box he can offer once to read a clear mistake back.
He never runs the recovered words as a command. Translation, Arabic dictation and your keyboard settings stay as they were.

The app must expose an editable selection or cursor through Windows UI Automation or Mac Accessibility. He checks
the window, box and text again before one plain-text paste, restores the clipboard and never presses Enter. Formatting
inside the selection can be lost. He leaves terminals, password boxes and password managers alone. Say **“undo that”**
within five minutes with the same box still in front and untouched, or use the app's own Undo.

Under `wrong_keyboard` in `config.yaml`, `layout: auto` uses Arabic 101 on Windows (including Jordan and Saudi Arabia)
and tries Arabic and Arabic PC on a Mac. To choose explicitly, use `windows`, `jordan`, `saudi`, `mac` or `mac_pc`.
Set `enabled: false` there to switch it off. Turning off `selection` also disables it.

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

### Is this a scam?

Ask before you click, pay or open something:

| Say | He looks at |
|---|---|
| "Is this legit?", "Is this a scam?" | What is highlighted, or the email, page or file in front of you |
| "Can I trust this shop?", "Is example.com a scam?", "Is Temu legit?" | The site's address, the page, and what others say of it |
| "Is this email a scam?", "Is this email from PayPal real?" | Who really sent it, where its links go, its attachments and what it asks for |
| "Is this link safe?" | The link you highlighted or copied (right-click it, copy link) |
| "Is this message a scam?" | The text you highlighted or copied |
| "Is the file I just downloaded safe?" | Who signed it, where it came from, and what Windows Defender finds in it |
| "How's the scam check going?", "Open the scam report" | The look-up of what others say, and its sources |

He says whether to trust it and the two or three reasons that decide it. The rest is on his display.

- **Nothing is opened, answered or deleted.** Only the name of a site is looked up: when it was registered, and whether it's on Cloudflare's list of dangerous sites.
  For a short link, the shortening service is asked where it leads, which it may count as a click.
- **The verdict comes from fixed rules.** A model with no tools reads the words, and can only tick which of the usual tricks are there, so an email can't talk him into
  calling it safe.
- **"I found nothing wrong" isn't proof**, and he says so. New scams are on no list yet. "Really is PayPal's own" is said only of an address known to be
  theirs, or an email that your mail server found to be from them.
- For a site he doesn't know, Claude or ChatGPT looks up what others say for a few minutes, on your plan. Until he's back, don't pay.
- **Limits:** in Gmail and Outlook on the web he can't see where links go. Many countries' registers, Jordan's too, don't tell how old a site is. On a Mac there is no virus
  scan, only the signature. He doesn't look people up.
- **Privacy:** the words of the email, message or page go to Claude or ChatGPT. Files stay on your computer. Change it under `scam_check:` in `config.yaml`.

As of version 1.2.1 this has been tried with made-up emails and files, not yet with real Outlook or Windows Defender.

### What am I agreeing to?

Say **"What am I agreeing to?"**, **"Read the small print"** or **"Explain this contract"** with a sign-up page or agreement
in front of you. You can also open or select one saved PDF, Word file, text file or photo, or ask with a photo from the phone.

The private card covers cost, how to cancel, automatic renewal, data collection and unusual terms. Each finding comes with
the source sentence. He marks the words in the browser where he can. Say "the next one" to step through them.
He can point to sentences on a phone photo too. He never accepts, signs, submits, cancels or follows links for you.

He uses the same read-only ChatGPT or Claude reader as page questions. He checks the loaded page or the saved file.
He checks up to about 60,000 characters and can read up to 20 scanned pages in a PDF. He flags a partial reading
on the card and aloud, including when he can only see the screen. Check quotations from scans and photos against
the original. "Not found" means he didn't find it in the part he could read. He's not a lawyer, and other pages,
linked policies and unreadable text can change the answer. Switch this off with the page reader in `ask_page`.

### Checking the references in an essay

Open a Word document, PDF with selectable text, or text file on the computer. You can also select one file in Explorer
or Finder, highlight the passage and its references, or name the file. Try **“Check the references in my essay”**,
**“Check the citations in my history essay”**, **“Are my quotes right?”** or, with a single entry highlighted,
**“Is this source real?”**. “Cite this page” still makes a new citation.

Jarvis matches the citations to the list, looks for unused entries, inconsistent names and dates, missing page numbers,
dead links and mixed MLA, APA, Harvard or Chicago conventions. The style check is a guide to common patterns. Unusual
layouts, scans, notes outside the main text and references without a clear heading can be missed. A References,
Bibliography or Works Cited heading and a separate paragraph for each entry help.

He compares publication details with Crossref, Open Library and public pages. He compares quoted words in order on
your computer, showing small differences word for word. Brackets and omissions need your judgement. A private list
shows the most important findings first. Each check says **right**, **wrong, and here is what the source says**,
**not found**, or **couldn't be checked** with a reason. **Not found never means made up.** He doesn't judge the
truth of the source's claims. Paywalls and sign-ins stay closed. Offline, he still checks consistency within the essay.

- **“How's the reference check going?”**, **“Stop checking references”**, **“Resume the reference check”** and
  **“Show the reference check”** work while Jarvis stays open. He keeps one check in memory. Starting a new check
  replaces the old one.
- **“Save the reference check as a Word file”** saves the list in `workspace/Reference checks`.
- **“Fix my references”** shows an exact change. Answer yes or no, then say **“Fix the next reference”**.
  Each yes makes a fresh text-only Word copy of the checked text in the same folder, including the earlier changes
  you approved. It leaves out formatting, pictures and later edits. The original stays as it was.

Under `check_references` in `config.yaml`, the default limit is 120 lookups per essay, one at a time. Up to six
of these can be searches by ChatGPT or Claude. Either service works alone. Searches use publication details only.
For a difficult entry the model can also sort masked fields. The essay and quote text stay on this computer.
Set `lookups` to 0 for local checks only.

### Collecting quotes for an essay

Highlight words on a web page and say **“Save this quote for my TOK essay”**. Jarvis keeps the selection as it is, the page title and link, and a reference in your usual citation style. He uses the same public page lookup as “cite this page”. Only a page number shown in a PDF link is kept. He tells you when an author, date or title is missing.

**“Show my sources for TOK”** puts them on a private card. Say **“drop the last one”** to remove the newest quote in that collection, or click where you want the text in Word, Google Docs or a text editor and say **“put them in my essay”**. He asks before removing anything or pasting. Each quotation gets its citation where available and repeated references are listed once at the end. He leaves highlighted text in the essay alone.

Use a regular browser window whose page and privacy status Jarvis can check. Mail, chats and private windows stay out. The collection stays in the local workspace and is listed under **Essay sources** in “What do you know about me?”. No model writes the reference or sees the quote.

### Setting out a Word essay

> “Set this out properly.” “Set out my physics IA.” “Put in a contents page.” “Give it page numbers.”

Save the latest changes in Word first. Jarvis works on a local `.docx` open in Word or a file you name. By default he puts
a **new copy beside the original**, with “set out” in its name. For the open document in Word for Windows, say
**“Set this out properly in place.”** Keep it in front with Track Changes off. One Undo or “put it back” reverses the layout.
On a Mac he can make the copy. Ask at the unlocked computer.

A full set-out uses Calibri 12, 1½ line spacing and one-inch margins. Jarvis looks at existing styles, size, bold and
numbering. He lists uncertain lines on a private card and asks once before treating them as headings. Say no to cancel.
He uses Word heading styles and a contents field, page numbers, hanging indents for references and numbered captions for
uncaptioned figures and tables. He leaves out the contents page if there are no headings. Ask for just the contents or
page numbers to leave the rest of the layout alone. If Word hasn't filled in the page numbers in the contents, choose
**Update Table** in Word.

Say **“Set this out properly, Times 12, double spaced, name in the header”** or **“My school’s rules are Arial 11,
single spaced, 2.5 cm margins.”** These choices carry over. See or remove them under **School layout rules** in
“What do you know about me?”. The name comes from `user_real_name` in `config.yaml`. If it's empty, he asks for
a name for this document only.

Jarvis checks the original text, including numbers, quotations, notes and tracked text, before keeping the result.
A failed check discards the temporary copy or undoes the live edit. He leaves equations, tables, pictures, revisions and
comments in place. Formatting runs locally without a model call. Turn it off under `essay` in `config.yaml`.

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

### Texts with Messages on the Mac

Say **“text Dad”** and give the words when asked, or **“text Dad that I’m outside”**.
Jarvis uses a single phone number from contacts.md or asks for one. Check the name, number
and exact words before saying yes. Say “undo” during the usual countdown or press Escape.
“Text Dad tomorrow at 9 that I’m outside” sets it for later after a yes. Keep the Mac running.
Scheduled texts stay on that Mac. If Jarvis restarts or the Mac is locked when the text is due,
he waits for a fresh yes. Ask on the Mac to change or cancel a scheduled text.
Sign in to iMessage in Messages and allow Terminal to control Messages under Privacy & Security →
Automation when macOS asks. Only individual phone numbers are supported.

**“Any new texts?”** asks separately before reading. A no leaves sending and the other apps working.
For reading, give Terminal Full Disk Access in the Mac’s Privacy & Security settings and restart Jarvis.
Consent is for that device and session. A linked PC asks for each read. Jarvis opens the Messages database read-only and reads up to ten
unread direct texts without marking them read. He skips possible codes and leaves unsupported
attachments for you to open. Other people’s words never become commands.

With reading allowed he checks for a new outgoing row matching the recipient and words.
If he can’t verify it, including without read permission, check Messages yourself. He never retries
the send. The same request is blocked for ten minutes to guard against duplicates.
On the PC, link the computers and say “let my computers work together” on both. The same requests
go to the Mac, with the questions and undo window on the PC. Without a Mac you can ask for WhatsApp.
Name WhatsApp or Discord explicitly to choose that app. Set `imessage: false` under `messages:` on the Mac to turn this integration off.

### Sending the file in front of you on WhatsApp

Select a file in File Explorer or Finder, or bring a saved document to the front. Say **“Send this photo to Dad”**
or **“Send Omar this file”**. You can add “on WhatsApp” to make the app explicit. A local picture open in a browser
works when the browser gives Jarvis its file path. A web picture, a window title or a name in a message can't choose a file.

If several files or people fit, he asks which one. If he can't tell what's open, he asks you to select one file and
repeat the request. He reads back the person's name, the filename and the kind of file. **He waits for your yes**
even with “always allow” on. You still have the usual time to say “undo”.

Changing your selection leaves the original choice in place. If the file changes or disappears, he stops and tells
you. He leaves out folders, shortcuts, sign-ins, password files and his own workspace. The WhatsApp limit here is 100 MB.

### Sending your own voice on WhatsApp

Say **“Send Omar a voice message”** at the computer, or **“Send a voice message”** and give the name when asked.
Jarvis uses your microphone and the linked WhatsApp Web account. He asks which person you mean if the name is unclear.
Groups are excluded. The microphone and Jarvis's voice must be on, with his display available.

- Wait for **“Go”** and the recording strip. Say **“that's it”**, press **Esc**, click **Stop** or pause for four seconds.
  The limit is two minutes. Set `messages.voice_silence_seconds` to change the pause to anything from 2 to 10 seconds.
  He pauses recognised music and waits to speak or announce reminders. A detected call interrupts the recording.
- He uses local speech recognition on the end of a phrase to trim the stop words. He ignores his name and commands
  throughout recording and playback. No transcript goes to ChatGPT or Claude. Listen to the playback to check the cut.
- He names the recipient and asks before sending an **Opus sound file in Ogg**. The web attachment can look different
  from a voice note recorded inside WhatsApp. He never simulates a microphone in the browser.
- **“Again”** records a new take. **“Play it again”** repeats the playback. **“Send it to Sara instead”** plays the same
  recording back for a fresh confirmation. **“No”** discards it. **“Yes”** starts the usual undo window.
- Until then the recording stays in memory. Only an empty folder marks it for a restart notice. For the approved upload
  Chrome needs a temporary file, which Jarvis removes afterward or on the next startup after a crash. He reports success
  only on a new matching outgoing attachment with a sent tick. If he's unsure, check the chat. He never retries on his own.

### Changing a WhatsApp before your yes

While he waits, say "add a second message saying sorry for the wait" or "change the second message to thanks for waiting".
For just one, try "change the text to see you at six". He reads back the revised words and asks again. He uses the person
you picked unless you change the name. He still checks the open chat before sending. Saying "they're the same person"
settles the name alone. For a scheduled message, he keeps the time when you correct the words. Check it in the
new question. Answer on the same device, with the computer unlocked.

### Asking several people the same question

- “Ask Omar, Sara and Dad: pizza or burgers?” Jarvis reads every contact name and exactly what he'll send. One yes sends
  one private WhatsApp to each of two to ten people. He needs a verifiable existing private chat with each person and asks about
  ambiguous names first. “Change burgers to pasta” or “Ask Mum instead of Dad” gets a fresh readback and needs a new yes.
- For a named list, say “Remember that the boys are Omar and Dad”, then “Ask the boys who can come on Friday”.
  Jarvis uses only a list you gave him in your notes. He never writes to a group chat.
- “What did they say?” gives you the count, each latest reply and who's missing, with a small private card on the display.
  Clear choices are counted literally. You see unclear replies and emoji as written. A voice message is labelled and stays unplayed.
  He watches the chat previews for a day or until everyone answers, tells you when they're all in and takes one question at a time.
  “Stop asking” ends it. “Remind them” reads a new message for the people still silent and asks for its own yes.
- If a send is interrupted or there's no tick, check WhatsApp. Jarvis reports uncertain names and never retries automatically.
  Only the last preview is visible without marking a chat read. After a restart, if that preview has changed, a previous answer's
  words may be available only in WhatsApp. No model handles the replies. Only the question, people, times, delivery status and
  fingerprints for recognising previews are saved locally. Delete a question under “What do you know about me?”.
  Switch it off with `ask_group: enabled: false`.

### Answering friends while you're busy

- "Answer Omar for me when I'm gaming." He reads you the words and asks. After your yes, Omar gets one answer if he writes during a game:
  "This is Jarvis, Mohammed's assistant (automatic reply). Mohammed is in a game right now. I'll pass on that you wrote."
- "When I'm busy" covers games and study sessions. "I'm busy until 8" or "I'll be back around 8" adds the time, which he never guesses.
  "Just say I'm busy" leaves out what you're doing. He never says which game.
- He waits a minute first, in case you read it on your phone. Once you're free he tells you who wrote and what. **Answering marks the chat as read.**
- One answer per person each time you're busy, never two within three hours and at most two a day. He never answers another automatic reply,
  so two Jarvises can't go back and forth.
- Only people you name, not groups, and he asks even with "always allow" on. You can only turn it on at this computer.
- "Who do you answer for me?", "who did you answer?" and "stop answering Omar for me" work at any time.
- **Privacy:** the words are fixed. No model reads what they wrote to answer it, and nothing they write changes the answer. Their messages aren't kept.
- During a game this keeps WhatsApp open out of sight, about 650 MB of memory. `busy_replies: enabled: false` switches it off.

### Inviting a friend to Jarvis

Say **“Invite Omar to Jarvis”** to copy one message with the download link and a private invitation. Send it only to Omar.
Or say **“Invite Omar to Jarvis on WhatsApp”** and check the name before you say yes. The first person to use it gets the
connection. It works once and expires after three days.

On the last setup screen, Omar can paste the whole message under **“Did a friend invite you? Paste it here”**, tick yes and
start Jarvis. The two copies connect when they can reach each other. Connecting shares no files, messages or calendar entries.
If the invitation is old or damaged, he can finish setup and use a fresh one as described below.

### Helping with a friend's computer

- "Help Omar fix his printer" or "Omar's Wi-Fi isn't working, help him", once you're [connected](messages.md#asking-a-friends-jarvis). Omar's Jarvis asks him whether it may look,
  tells him what it finds, and asks before you hear any of it. You then get the likeliest fix to suggest, and "what else?" for the next one.
- **Omar says yes to each step at his own computer,** after hearing there what it does and what it may cost him. Then his own Jarvis does it, looks again, and yours tells you how it went.
- The other way round: "Ask Omar to help fix my Wi-Fi" looks at yours first, and asks before Omar is told what is wrong.
- "How's it going with Omar's printer?", "what else can Omar try?", "stop helping Omar", and for your own computer "stop letting Omar help me", after which his Jarvis can't bring it up again for a day. It's over by itself after a day of nothing.
- **What can't get through:** a command, a file, the screen, a password, or anything typed or clicked. The two only send which part it is about, what was found and which fix, each from a fixed list, with no names in it.
  Only fixes that Omar's Jarvis itself offered for what it found, and that are marked as fit for a friend to suggest, can be asked about, and one you've said no to isn't asked again. Unmuting a microphone or switching a camera back on isn't among them. "Always allow" covers none of it, nor does a yes from the phone.
- Looking at someone's computer lets you know what is wrong with it, so help only people you know, and take help only from them. Both need this version or a newer one, and it is off when `friends:` is.

### Beaming files to a friend

- "Beam this clip to Omar", "beam my physics video to Omar and Sara" or "send this file to Omar's Jarvis", once you're [connected](messages.md#asking-a-friends-jarvis). It goes straight from your
  computer to theirs, at full quality, with no size limit from Discord or WhatsApp. "Send this clip to Omar" goes this way too, if Omar is connected and you name no app. Up to 20 files at a time.
- Both of you say yes: you to sending it, and they to taking it, after hearing what it is and how big. If they say no, you aren't told.
- It goes while both computers are on. When the line breaks, or one of them sleeps, it goes on where it was, for up to three days. "How's the clip to Omar going?", "stop sending the clip to Omar".
- **What comes to you is still from someone else's computer.** It lands in Downloads, in "From Omar", never over anything of yours, and nothing opens it. He says so if it's a program, doesn't take shortcuts at all, and marks everything
  as downloaded, so Windows and macOS check it before it can run. "Open what Omar sent me" opens a video, a picture or a document, and only shows you where anything else is.
- While either of you is in a game it slows down, so the game doesn't feel it: `pace_in_games` under `friends:` in `config.yaml`.
- The files are locked on the way. Each of the two computers sees the other's internet address, which he tells you the first time. Where routers let nothing straight through, it goes by way of
  [iroh](https://www.iroh.computer)'s free relays, slower and still locked, or your own (`relay:`, the same on both sides). It needs Windows or a Mac with Apple's own chip, and both need this version or a newer one.

### Watching a video together with a friend

- "Watch this with Omar" or "start a watch party with Omar", once you're [connected](messages.md#asking-a-friends-jarvis). Each of you watches at home, and a pause, play or skip on one does the same on the other, however you do it: with the mouse,
  the keyboard or by asking him. Only that goes between you, and which video it is. The video itself never does.
- Both of you say yes first. If they say no, you aren't told. The question is good for half an hour. "Join Omar" says yes later, and "stop watching together" leaves: theirs goes on without you.
- **A YouTube video**, on his screen or in the tab in front of you, plays on his screen on both sides, from where you are. That works on Windows and the Mac. Some videos may only play on YouTube itself, and then he says so.
- **Anything else you both can open**, as on Netflix or a file you beamed over, stays where you have it: "watch this in my browser with Omar". They open it too and say "I'm ready". That takes Windows on both sides, as he goes by Windows' own
  media controls. It works in Chrome, Edge, Firefox and the Media Player, and in other players that tell Windows where they are. Netflix can't be moved from outside, so when one of you skips there, the other does it by hand, and the first one waits.
- When one is loading, the other waits, so nobody misses anything. "We're out of sync" brings them level, "who paused it?" says who did, and "is Omar still watching?" says whether he's there.
- Omar's Jarvis can stop, start and move that one video and nothing else. Once you put on something else it's over, and he isn't told what you're watching.
- It's for two at a time. The two computers connect directly, as for [beaming](#beaming-files-to-a-friend), with the same needs, and nothing of it is kept.

### Talking to a friend like on a walkie-talkie

- "Talk to Omar", once you're [connected](messages.md#asking-a-friends-jarvis). After the tone, what you say comes out of Omar's speakers straight away, through his own Jarvis. No call, and nothing for him to pick up. Say "over", or stop talking for
  a few seconds, and a second tone tells you both that it's done. Omar answers with "talk to" and your name, or just "talk back".
- **Both of you allow it first**, once. The first "talk to Omar" asks him, and he hears what it means before he says yes. If he says no, you aren't told.
- **Your microphone** opens only when you ask for it at your computer, only once Omar's Jarvis is ready to play it, and never because he asked. While it's open his screen says "Omar hears you", and on Windows so does a strip over your other windows. On a Mac his window
  comes to the front. With nowhere to show it, it stays shut. A click on the sign, "stop" typed to him, or two minutes ends it too. Your timers and reminders aren't passed on if they go off meanwhile.
- **To stop a friend**, say "Hey Jarvis" or click the sign. They aren't heard again for half a minute, and longer each time. Jarvis does the same himself for your doorbell, a timer, an alarm or a match he's watching for. "Don't let Omar talk to me" ends it for good, without telling him. "Turn off the walkie-talkie for an hour" is for everybody, and "who can talk to me on the walkie-talkie?" says who it's on with.
- **Not now:** nobody is heard while you share your screen, in a lesson, a quiz, a study session or a Discord call he's in, with the computer locked or Jarvis's voice muted. The other side is only told that you can't be reached. In a game you do hear them.
- Jarvis doesn't listen to what comes out of the speakers then, so a friend can't give him orders. Nothing that's said is kept or given to a model, and the subtitles and "what did he just say?" leave a friend's voice out. The end of what you say is listened to on your own computer, for the word "over".
- One friend at a time, and one at a time talks. The two computers connect directly, as for [beaming](#beaming-files-to-a-friend), with the same needs.

### Playing Minecraft together

- **"Host a Minecraft server for us"** runs one on your own computer, for Minecraft: Java Edition. The server and its Java come from Mojang, and each file is checked against
  Mojang's list. The first time he opens Minecraft's licence, which you have to accept yourself, and fetches about 170 MB. He then tells you what to type in the game.
- **"Invite Omar to the Minecraft server"**, once you're [connected](messages.md#asking-a-friends-jarvis). Omar's Jarvis asks him, and after his yes sends back his Minecraft name and connects him. From then on, whenever your
  server is up, Omar's Jarvis asks whether to connect him, and he types `localhost` in the game. "Remove Omar from the Minecraft server" ends it at once.
- "Who's on the Minecraft server?", "how do I join the Minecraft server?", "join Omar's Minecraft server", "leave Omar's server", "my Minecraft name is Steve_12".
- **The world** is copied every hour somebody plays and when the server shuts, and the ten newest copies are kept, in `workspace/minecraft/backups`. "Back up the Minecraft world" makes one now, and
  "go back to yesterday's Minecraft world" puts one back, keeping a copy of how it was. That's all on one disk: copy the folder elsewhere if you'd hate to lose it.
- **It shuts** when you say "stop the Minecraft server", when you close Jarvis or shut the computer down through him, and after half an hour with nobody on it (`game_server: empty_minutes:`), or an hour if nobody has come yet. The computer stays awake while it's up.
- "Host a Minecraft server on version 1.21.4" picks a version, from 1.18.2 on: older ones have a known hole that lets a player take over the host's computer. A world keeps its version until you say "update the Minecraft server".
- **Who can get in: only friends you invited by name.** The server listens to your own computer alone, and no port of it is opened in your router. Friends come through an encrypted connection between the
  two Jarvises ([iroh](https://iroh.computer), fetched the first time). iroh may ask your router for a port for that connection. A caller without an invited friend's key is hung up on before anything reaches the server, and an invited one reaches the Minecraft
  server and nothing else on your computer. Minecraft then checks that it's a real account and on your list.
- **What it does show:** you and a friend on it can find out each other's internet address, as the two computers connect directly where they can. Where they can't, it goes through iroh's free public relays, which can't read it, are slower
  and come with no promise. Windows may ask whether Python may use the network. It works either way.
- Friends need Jarvis too, this version or a newer one, and a Mac needs an Apple chip. Consoles, phones and Minecraft: Bedrock Edition can't join. The server is Mojang's own, so it takes no mods or plugins. [Mods](#mods-for-your-games) that only change your own game, such as Sodium, work on it.

### Waiting for an email reply

- “Tell me if my teacher hasn't replied by Thursday.” Jarvis looks among your 50 most recent sent emails. He can use
  the teachers in your notes. If more than one person or email fits, pick one by name, subject or position.
  Right after Jarvis sends an email, try “and tell me if she hasn't answered by tomorrow evening” or “in three days”.
- Add “and tell me if she does” for a heads-up when a reply arrives. Otherwise an answer quietly ends the watch.
  An automatic response, such as an out-of-office notice, gets a mention and the watch continues.
- “Who hasn't replied to me?” checks your watched emails now. “Stop watching for that one” asks before removing a watch.
  You can also remove it under “show me what you know about me”. The original email stays in Outlook.
- Jarvis checks periodically while running and again before alerting you. After sleep or a restart he catches up when
  it's a good time to speak. He respects quiet hours and screen sharing, and uses your reminder alerts when you're away.
  If he can't check at the deadline, he says so and tries again later.
- When a reply is overdue he tells you once. Say “draft the email follow-up”. ChatGPT or Claude can write a short note
  using your writing preferences without seeing the mail. Jarvis reads you the recipient, address, subject and every word.
  **Only a separate yes sends it.** He checks again and replies in the original conversation to that person alone.
  If sending is uncertain, check Sent Items and the Outbox yourself. He won't retry.
- This needs a conversation ID and recipient address in classic Outlook or English Outlook on the web. On the web he
  checks recent inbox rows, up to 60 per list. Replies moved out of the inbox can be missed. If the list is too short
  to check or the sent conversation can't be verified, he can't confirm the status.
- `chase_emails` in `config.yaml` controls the feature and the interval (15 minutes by default). Up to ten watches stay on
  this computer in `workspace/.jarvis_chase_emails.json`. Each holds the recipient, subject, Outlook identifiers,
  sent time, deadline and watch status. The email body and follow-up text stay out of this file.

### Sort my inbox

With Apple Mail, replies are always read back individually and newsletters stay where they are. The batch actions below apply to Outlook.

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

### Unsubscribe from newsletters you never read

Say **“unsubscribe me from newsletters I never read”**. Jarvis checks up to 5,000 inbox messages and 5,000 sent
messages per account over 180 days. Change `inbox.newsletter_days` and `inbox.newsletter_limit` in `config.yaml`.
He works in small batches in the background. Say **“stop the newsletter scan”** at any time. If another question
is waiting when he finishes, say **“review my newsletters”** afterwards.

- One private card shows each list, its receiving account where known, how many messages came and how many Outlook
  marks as read. Those flags are estimates. He checks list headers, bulk indicators and repeated automated senders.
  Personal mail, school, banks, orders, bills, sign-in codes, important mail and conversations you answered stay out.
- Check the ticks. Say **“not the book shop”**, **“untick newsletter 1”** or **“tick newsletter 2”**.
  Uncertain matches appear under **Not sure** with no tick. Partly read lists and mail without a verified exit
  can't be ticked for an unsubscribe. **One yes** approves just the ticked actions after a fresh check.
  You can't recall a request. **“Stop unsubscribing”** stops further requests.
- Classic Outlook checks the delivered address against the account in that store. If the address is an alias, the
  store is shared or the evidence conflicts, Jarvis won't guess. A signed one-click header takes priority. It gets
  one HTTPS POST with no cookies or redirects. The other option is a verified header mailbox on the sender's domain.
  He names the destination and sends “unsubscribe” as the subject and message from the receiving account.
  He never follows a body link, fills out a form or signs in. Neither chat service sees the mail.
- Outlook on the web, including on Mac, supplies conversation previews and read flags. Its list view doesn't prove
  the original headers or delivery address. Jarvis shows possible lists for manual review and leaves them untouched.
- With classic Outlook and email alerts enabled, **“move newsletter 3”** adds a local rule to the review for a
  list with no verified exit. Suspicious mail and failed signatures are never answered. **“Block newsletter 4”**
  selects a local Junk rule instead. After your yes, Jarvis checks recent unread mail while running and moves
  matching new messages within that account to Newsletters or Junk. He never deletes them.
- The result distinguishes requests accepted for delivery, refusals and uncertain outcomes. Acceptance doesn't
  prove the list stopped. Ask **“Which newsletters still write to me?”** a week later to check for newer mail.
  Local records contain list and account fingerprints, times and outcomes. Jarvis records each attempt before
  contacting the list and won't repeat it after a restart, even if the answer was lost. Deleting **Newsletter
  requests and rules** under **What I know about you** stops the rules and clears that protection.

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

### Make a timeline from a document

Open a saved Word document, PDF, text or Markdown file, or select it in Explorer or Finder.
Say **“Make a timeline of this”**. For an excerpt, say **“Turn the highlighted text into a timeline”**.
A PDF needs selectable text. Save any Word edits first. Tracked changes are read as accepted.

Jarvis shows one evenly spaced picture and saves a 300 dpi PNG with an Excel table in **Documents → Made for you**
(or the folder set under `making`). **“Make a timeline of this PDF and a slide”** adds a one-slide PowerPoint
with the same picture. Each run uses new files. The table gives the date as written, a short excerpt, its page,
paragraph or table cell, and whether it made the picture. For plain and highlighted text each nonempty line counts
as a paragraph. For more than 20 entries he groups repeated dates, samples across
the sections if needed, says how many he left out and keeps every entry in the table.

For Arabic, try **“اعمل لي خط زمني لهذا الملف وشريحة”**.

He reads English and Arabic dates locally. BC years run toward the present, spans stay together in order of
their starts, and Hijri dates have a separate scale. “Early 1960s” and “around 1914” keep those words.
Dates he can't place, such as “that summer” or “03/04/2001”, appear under **Order unclear**.
Check the table against the document, especially for unusual date formats and numbers that look like years.

Use this at the unlocked computer with your screen private. No document text goes to a model.
Clearing conversations clears the preview and leaves your saved files in place. Switch the feature off under
`timeline` in `config.yaml`.

### Compare two documents

Select two saved files in Explorer or Finder, or open them, and ask **“What changed between these two?”**
You can also say **“Compare contract A and contract B”**, **“Compare this document with Contract B.pdf”** or
**“Compare my draft with the one the teacher sent back”**. The teacher's copy must already be on the computer.
Jarvis asks you to choose when the names are ambiguous, and asks which came first if the order is unclear.

He compares Word (.docx and .docm), text, Markdown and selectable PDF text locally. Save open edits first.
He reads Word revisions as accepted and tells you about them. He compares the words in paragraphs and table cells,
ignoring changes to fonts, spaces and line wrapping. A PDF needs selectable text. He flags picture-only pages and
can't read a password-locked copy. For long files you can carry on talking or say **“Stop comparing”**.

The display pairs the older and newer words, with figures, dates and amounts first. A dash marks a missing side.
He reads the first few changes. Say **“Read me the next one”**, **“Only the numbers”** or **“Show all the changes”**.
**“Save that as a Word file”** saves the displayed list in a new document in **Made for you** under Documents
(or the folder set under `making`). Both originals stay untouched.

No passages go to a model. The current comparison stays in memory on this computer and is cleared with conversation
history. A Word report you ask for stays in your folder. Switch the feature off under `compare_documents` in
`config.yaml`. For a single file's history, use older file versions below.

### Make the same letter for everyone in a list

Select a saved Word letter (`.docx`) and one Excel (`.xlsx`) or CSV list together in Explorer or Finder. Say
**“Make this letter for everyone in the list”** or **“Mail merge these two files”**. For a PDF alongside each Word copy,
say **“Make this letter for each row in the spreadsheet as PDFs”**. PDF export uses Word on Windows and Word or Pages on a Mac.

Put headings in the first row and up to 500 records below them. Jarvis reads the first visible Excel sheet.
Save formulas as values first and keep numbers with leading zeroes as text. For example, with columns
`Name` and `City`, write **Dear {Name}, welcome to <<City>>** in the letter. Word merge fields work too,
including in tables, headers and footers. Arabic names and text are welcome.

He matches headings ignoring case, spaces, underscores and hyphens. For an uncertain match, he shows the blanks
and numbered columns together. Say **“two”**, **“two then three”** for several, or **“skip”** to leave a blank empty.
He shows the first letter’s text and the total on your private display. Check below the preview for empty cells,
repeated rows and blanks without a column. Missing values stay empty. Repeated rows each get a copy.

**“Yes”** saves the copies in a new folder beside the letter. The row number and name (or first column) keep
filenames distinct. **“No”** leaves no files. Both originals stay as they were. Nothing is sent to a model or
a recipient. Switch this off under `same_letter` in `config.yaml`.

### Compare two folders or check a USB stick

Open two folder windows in Explorer or Finder and say **“Compare these two folders”**. The front folder is
**Here**. Or say **“Compare my Physics folder with the USB stick called Cedar”** or **“Compare folders Physics
and Revision”**. The first folder is Here and the second is **There**. For **“What's missing from the USB stick?”**
open the folder you want to check against it. If there are several drives, name the stick. Check the two paths on the card.

Jarvis checks files in subfolders too. He shows what is only here or there, which copies are newer, how many match
and which files have the same contents under different names. He compares the contents even when names, sizes and
dates agree. When contents differ, dates within two seconds of each other or of an hour apart count as tied.
Cloud-only files are listed without downloading them. Hidden and system items, links and unreadable files are skipped.
He reports progress for long checks. Say **“How far are you?”**, **“Stop comparing”** or, after the check,
**“Next folder page”** and **“Previous folder page”**.

Comparing only reads. Say **“Copy the missing ones”** or **“Copy the newer ones”** to see a plan from Here to
There. Add **“here”** to go the other way. Jarvis asks for a separate yes before copying up to 3,000 files at a time.
He keeps the subfolders, gives newer files a fresh name beside the old copy and never replaces or deletes an original.
A folder you sync may upload new copies. **“Stop copying”** stops a long job. **“Undo that”** moves the finished
copies out of the way if they're unchanged.

The comparison runs on the unlocked computer with the screen private. Clearing conversation history clears the
comparison. You can undo the copies for 24 hours. The activity list lasts two weeks. Switch comparison off under
`compare_folders` in `config.yaml`. Copying also needs `file_moves` and the display.

### Older file versions

Say **“Keep versions of my essay”** or **“Keep versions of everything in my Physics folder”**. Jarvis also watches IA drafts he knows
are yours and documents he revises for you. He waits for a quiet save and skips games, battery saver and cloud-only files.
Ask **“How did my IA look yesterday?”** for a dated read-only copy. **“What changed since yesterday?”** compares the text of
modern Word, text and Markdown files on this computer. **“Bring it back”** asks first and saves the present file for **“Undo that”**.
Ask what he's keeping, tell him to stop, or say **“Delete the old versions of my essay”** to remove saved copies after a check.
In `workspace/versions` he keeps every save he catches for two days, then one a day for two months and one a week after that.
He thins the oldest first at the space limit, initially 2 GB. You can change it in Privacy settings.

### Answers from your documents

Ask **“What does the rental contract say about pets?”** or **“Which file mentions the dryer's warranty?”** Say **“open it”** straight afterwards to see the source.
The first time, Jarvis asks before reading documents. After a yes he builds a local search index in the background. Give him a few minutes on the first pass, then ask again.
Finding a file by its contents is local. For an answer he sends only the question and matching excerpts, with recognised secrets removed, to ChatGPT or Claude.

He looks in the same folders as file search, skipping code projects, vaults, online-only files, scans without text and files over 120 MB.
He reads DOCX, PDF, PPTX, XLSX, XLSM, CSV, TSV, TXT and Markdown with the same limits as when making a document (up to 600 pages, 20,000 rows and 600,000 characters per file).
Remove **Your document index** from “What do you know about me?” to stop indexing and clear permission. Ask about **“my notes”** as before for a vault.

### A locked backup of Jarvis

Say **“Back yourself up”** at the unlocked computer. Choose an existing folder on the computer, a USB stick or a locally
available synced drive. Confirm, then type a password twice in the private window. Use at least 16 characters and four
unrelated words or a mix of letters, numbers and symbols. **Keep the password somewhere safe. Jarvis can't recover it.**
He never asks you to say it. A sync service may upload the locked file.

Move the single `.jarvis-backup` file to the new computer and say **“Put yourself back from the backup”**. Pick the file,
type its password, check the computer, date, version and counts, and untick anything to leave out. Jarvis asks before
merging. He warns about collisions even if he can't tell which copy is newer. Different items stay together. If anything
changes while you're deciding, ask again. **“Undo that”** takes back the whole restore while Jarvis is still running,
provided the affected stores haven't changed again. He holds the old state in memory. Restart him to use restored settings.
If you already share memory between computers, the usual shared items can reach the other computer.

- The file can carry facts, remembered and spoken notes, places, reminders, alarms, repeating reminders, tracked lists,
  group projects, school bag items, portable tricks, your own character and the personal settings allowed for a new PC.
  Jarvis checks the shapes he knows and reports skipped entries. Restored facts are available for local recall. Remembered
  notes from the file are marked in `notes.md` and kept out of prompts and contact selection. Your character keeps its name,
  appearance and voice. Descriptions and custom lines are saved as data, kept out of prompts and speech. Tell Jarvis
  how you want the character to act again to give it a new manner. Imported reminders and lists stay out of planner
  summaries. For a restored group project, give the jobs, recipient and message yourself. Special alarms that can start
  music stay behind.
- Say **“Run my movie time trick”** for a restored trick named “movie time”. He reads the steps and asks again on every
  run. Imported triggers never start a job. Only fixed steps he can check travel, including simple messages and selected
  deletion actions. Teach a restored trick here before sharing it. Model prompts, examples, key presses, screen automation
  and attachments stay behind.
- Sign-ins, browser profiles, phone permissions, approvals, scheduled commands, credentials, executable settings and
  programs stay on the old machine. He also filters apparent secrets from text. Avoid keeping passwords in ordinary notes,
  where unlabelled secrets can look like any other words. For installed apps see **“Set this computer up like my old PC”**.
- Say **“Do it every Sunday”** right after a backup, or **“Back yourself up every Sunday”** to choose the folder.
  When Jarvis is running and you're at the computer on Sunday, he asks again and you type a password. After a successful
  write he keeps the last three scheduled copies. Manual backups stay. **“Stop your Sunday backups”** leaves the files
  where they are. His privacy page also lets you forget the schedule. Set `self_backup.enabled` in `config.yaml` to disable it.
- Each file holds up to 8 MiB of uncompressed JSON protected by scrypt and AES-256-GCM. The contents are authenticated
  before parsing. There are no archive paths to extract. Download a cloud-only file to the disk before opening it.

### Second copies of your files

Older versions are on the same disk as the file. For the day that disk fails, say **“Back up my files”**. Jarvis asks before the first
copy where it may go: the folder of your own OneDrive, iCloud Drive, Google Drive or Dropbox, or a USB stick or other disk. After that he
copies your IA drafts by himself a few minutes after each change, and anything you name.

- **“Back up my essay”**, **“back up my Physics folder”**, **“back this up”**, **“stop backing up my essay”**, **“use my USB stick for backups”**.
- **“Are my IAs backed up?”** He only says yes to a copy he has read back, and says so when a cloud drive hasn't uploaded it yet or doesn't tell.
- **“I lost my essay”**, **“get back my essay from the backup”**, **“get back yesterday's essay from the backup”**, **“what's missing from my backup?”** He never writes over a file: if there is one with that name, the copy goes beside it. **“Undo that”** takes it out again.
- He warns you when changes have gone a week without a copy, for example because the stick wasn't plugged in. If an IA is only on this computer he offers to back it up, twice at most.
- The copies are ordinary files in a folder called `Jarvis backup`, so you can get at them on any computer. A new computer's Jarvis finds them there too. What a copy replaces is kept in `Older copies`, thinned out with time. Nothing there is deleted because the original went missing.
- He uses 10 GB at most. Change that, or the days before a warning, in his settings. He doesn't copy whole computers, programs, or to another computer or a NAS.

### Find double and blurry photos

Say **“Find my double and blurry photos”** for Pictures, or **“Find duplicate photos in the Holiday folder”**.
You can also give a full local folder path. Jarvis checks subfolders in the background on this computer.
Say **“stop the photo scan”** and **“resume the photo scan”**. After restarting Jarvis, name the folder again.
He walks it afresh and reuses measurements of unchanged files. **“Show the photo review”** brings back a finished review.

- Compare the pictures side by side. The card shows the date taken (or file date), file size, dimensions, folder and GPS coordinates when available.
  The best in each set stays protected. Jarvis favours sharp, large originals with camera details, stars or favourite markings.
- Tick the photos to move, then choose **Review selected**. **“Keep the second”** keeps that picture in addition to the best and selects
  the remaining copies in the set. **“Leave these”** protects the set. **“All of the doubles but not the blurry ones”** selects extra
  copies across the review and leaves out possible blur and black frames. Each selection is counted only once.
- Jarvis gives the count and potential space saving and warns about synced folders before asking for **one yes**. Deleting a synced file can
  remove it from every device. He checks the files and keepers again and uses only the Windows Recycle Bin or Mac Trash. Space may stay in
  use until the bin is emptied. Say **“Undo that”** while the files are still there and their old names are free.

Jarvis compares file hashes, local picture hashes, colour and focus. Similarity and blur are estimates, so inspect the sets before agreeing.
He skips links, online-only files, the Mac Photos library and recognised RAW, Live Photo and edit pairs. He checks still JPEG, PNG, BMP,
TIFF and WebP files up to 50 MB and 80 megapixels. No model, web lookup or sign-in is needed for this feature.
Use **What you know about me → Photo review** to forget the comparisons and their undo records. Switch it off under `double_photos` in `config.yaml`.

### Find a photo on this computer

Say **"Find my pictures of the science project"**, **"The one with the red car"**, **"Photos from last summer"** or
**"My photos of boats in Aqaba"**. **"Show me pictures of Petra"** still searches the web. For your own photos say
**"Find my pictures of Petra"**. Both ChatGPT alone and Claude alone work. Jarvis asks before downloading about
28 MB from Hugging Face and indexing Pictures. Searches then work offline.

- He tries three descriptions of the scene on this computer. He uses familiar objects, colours and places, leaves
  unfamiliar words out and never identifies people. Matches can be wrong. He says when he's unsure or finds nothing.
- Up to nine appear, best first. With just a date or place he shows the newest first. Try **"the second one"**, **"next"**,
  **"more"**, **"not those"**, **"only from May"** or **"close the pictures"**. A month without a year includes all
  matching years. "Last summer" means the last complete June through August. Winter runs from December through February.
- Camera dates take priority over file modification dates. For a known town or sight, he checks the picture's GPS
  position within about 25 km or a matching city tag if GPS is missing. He uses the offline globe. A picture without
  this information won't match a place filter.
- **"Screenshots of the red car"** searches visually with its own permission in Pictures and the system screenshot
  folder. **"Find the screenshot with the bus times"** still uses the separate text reader below. Ordinary photos leave
  out screenshots identified by folder, filename or metadata. An unmarked, renamed screenshot may look like a photo.
  Under `pictures` in config.yaml, `visual_screenshots: false` turns off the visual screenshot search and
  `local_search: false` turns off both visual searches.

The first pass can take a while. A low-priority CPU process checks for changed and missing files on each search.
It pauses during games and on battery. It skips hidden files, links and cloud-only files. It reads JPEG, PNG, WebP,
BMP and TIFF up to 50 MB and 80 megapixels with a short side of at least 240 pixels.

The local index holds file fingerprints, dates, approximate locations or city fingerprints and numeric image descriptions.
No photos or search words go to a model service. Use **What you know about me → Your photo index → Delete** and
confirm to stop the search and remove the index, model, permissions and photo cards. Originals stay in place.

**How the cutoff was chosen.** `python -m tools.measure_photos MODEL_FOLDER` uses already verified weights, ONNX Runtime,
tokenizers and the free Noto Color Emoji font. It draws eight variants of 40 subjects and asks for each subject and 20
absent ones. On first pages, the old 0.22 cutoff gave 242 correct and 298 wrong hits. Three wordings at 0.36 gave 201
correct and 135 wrong. A 0.32 floor tightened according to the collection's score distribution gave 203 correct and
92 wrong. Seven absent subjects still got results, down from 20. This calibration favours precision and misses some
matches. Personal photos may give different results.

The same drawings also tested phrasing. Alternating "find my pictures of the ..." and "the one with the ..." for the
40 present subjects, the old search understood 20 requests and showed 117 correct and 63 wrong pictures. The new
one understood all 40 and showed 203 correct and 41 wrong pictures.

| Quantized ONNX export | Model and tokenizer | Licence listed by distributor |
| --- | ---: | --- |
| [TinyCLIP 8M/3M](https://huggingface.co/onnx-community/TinyCLIP-ViT-8M-16-Text-3M-YFCC15M-ONNX) | 27,923,585 bytes | MIT |
| [CLIP ViT-B/32](https://huggingface.co/Xenova/clip-vit-base-patch32) | 155,919,821 bytes | MIT |

Both exports pair text and images in ONNX Runtime. Jarvis uses TinyCLIP for its smaller download. The comparison is by size and
licence only. No weights are bundled. Jarvis verifies the two downloaded files against fixed sizes and SHA-256 digests.

### Search the Photos app on a Mac

Say **"Find the beach in my Photos app"** or **"Search my Photos app for the science project"**. Jarvis asks
before he builds the local index. macOS asks for Photos access the first time he needs it. He uses PhotoKit
through the PyObjC already on the Mac. The system permission allows reading and writing, but Jarvis only
requests images and metadata. He never opens the library package or its database. Windows searches Pictures
and explains that the app search needs a Mac.

- **If you said no**, Jarvis remembers. To allow it later, go to **System Settings → Privacy & Security → Photos**,
  enable Terminal (or the app macOS named), restart Jarvis and ask again. A limited grant covers only the
  pictures you shared. To stop using the app in Jarvis, set `pictures.apple_photos` to `false` in config.yaml.
- A plain **"Find my pictures of the beach"** searches Pictures and, once allowed, Photos together. The answer
  names the source. Hidden and Recently Deleted items stay out. Live Photos contribute one still. The app
  search leaves out screenshots. Use the separate visual search in your screenshot folders for those.
- Jarvis first requests images with network access off. When PhotoKit reports cloud-only pictures, he counts
  the ones in the date and place range he couldn't check. They might not match. Only a yes lets him fetch
  those pictures for that search. The full-size still can separately need a download even if a preview is local.
- Pick **"the second one"**, then say **"Open it in Photos"** or **"Copy that one to my Desktop"**. The first
  may need permission under **Privacy & Security → Automation** to tell Photos which item to show. The second
  creates a new numbered file with the current still, including its embedded metadata. No existing file is
  replaced. JPEG, PNG, HEIC, HEIF, TIFF, AVIF and GIF copies are supported. The Mac's usual Desktop syncing applies.
- **"Stop the photo search"** interrupts a scan. A later search resumes from the saved batches. The Photos
  fingerprints and vectors share **What you know about me → Your photo index** with folder results. Confirm
  **Delete** there to clear both, the model, Jarvis's permission choices and private cards. Your originals,
  Desktop copies and macOS's own permission setting stay in place.

**Checks on a real Mac**

1. Use a test library containing visible stills, a Live Photo, a hidden and a recently deleted item, a
   location-tagged photo and some iCloud-only pictures. With Photos access undecided, try a folder search.
   Only the explicit app request should trigger the macOS Photos dialog.
2. Deny access and repeat the request. Check the way back and that no further dialog appears. Allow access
   in Settings, restart and repeat. Check limited access if available.
3. Check the sources, ranking, date and place filters, "more" and "only from May" in both searches. Confirm
   one still per Live Photo, no hidden or deleted results, and no private card on a paired phone or while sharing.
4. Decline the iCloud question and check that no images download. Repeat and accept. Check counts and
   try a picture with a local preview and a cloud-only original.
5. Select a result and test both actions, including a Desktop name collision. Hide or remove a test item
   in Photos between searching and selecting it. Jarvis should decline to open or copy it.
6. Say **"Stop the photo search"** midway through a large scan. Repeat the search and check that only the
   missing work resumes. On a laptop unplug the charger, then reconnect it to test pause and resume.
7. Confirm deletion of **Your photo index**. Check that the library, ordinary pictures and Desktop copies
   remain intact and the next search asks again. Revoking Photos access in System Settings is separate.

### Blacking out private details in a PDF or picture

Open one local file, select it in Finder or File Explorer, or name it. Try **“Black out my address in this PDF”**,
**“Hide the names in this picture”**, **“Take the phone numbers out of this before I send it”** or
**“Black out ‘Leto’ in Parcel.pdf”**. For an exact phrase, use double quotes. This needs the private display on
the computer, file jobs and `black_out.enabled`. A phone or scheduled request cannot approve it.

Jarvis checks the PDF text and reads the visible pages with Windows OCR or Mac Vision. He looks for addresses,
phone numbers, email addresses, ID numbers and card numbers here on the computer. For names and other categories
such as company names he asks separately before showing document text to ChatGPT or Claude. He filters out obvious
numbers and addresses first. Only exact quotes he finds again in the document can be marked. No model gets the
file itself. Jarvis keeps no index, remembered words or preview files for this.

- Review the orange marks on the card. Use the page number or **Next marked page** and zoom to check the details.
  Click to leave a match in place everywhere it occurs (dashed green) or to select it again. Drag to add a black
  rectangle, including over handwriting. A reader may mark a whole line. Overlapping marks still hide their shared area.
- Use **Show result** to see the black areas. Say **yes** to save the current selection, or **no** to cancel.
  A separate PNG or PDF named `Blackout-` followed by a random code goes beside the unchanged original. If that
  folder syncs to the cloud, the copy will sync too. Jarvis never sends the file for you.
- Every PDF page becomes a picture. Text can no longer be selected or copied. Form fields, comments, links,
  attachments, bookmarks, hidden text and revisions are discarded, even on unmarked pages. Pictures lose their
  location, camera details and thumbnails. Jarvis declines encrypted or signed PDFs, signature fields, animations
  and multi-frame images. Large jobs can take time. The limits include 500 PDF pages, 128 MiB of input and a
  separate memory limit for rendered pages.
- He reopens the result, checks the decoded streams and pixels, and runs the local reader again. A failed check
  leaves no finished copy. **Look over every page before sending it.** A faint scan, unusual font, handwriting,
  missing OCR language or different address format can fool the reader twice.

### Sorting and finding screenshots

Say **“Find the screenshot with the bus times”** or **“do I have a screenshot of the Wi-Fi password?”** The first time, he asks whether he may read the writing in your screenshots. This computer's own text reader does it, old ones and new ones, where they are: nothing is renamed, moved or sent. He starts with the newest and tells you when he has found it. **“Stop reading my screenshots”** ends that and deletes what he had read.

- **“Which screenshot mentions the physics test?”**, **“search my screenshots for chicken pasta”**, **“find the screenshot of the bus times from last week”**. Matches appear on your screen. Say **“the second one”** to select it, **“yes”** to open it, or **“read that screenshot”** to hear the kept text.
- A picture with a password, code, key or card number is only remembered as that. He can find it, but he never keeps, says or shows the secret itself, so he can't tell the Netflix password from another. One he sees being taken in a password app isn't read at all.
- While you share your screen he neither lists nor opens any.

To have them sorted too, say **“Sort my screenshots”** and answer yes. Jarvis reads new system screenshots with Windows OCR or Apple Vision, names them with a short title and date, and files them under folders such as School, Receipts, or Other. He uses the screenshot folder set on your Mac (usually the Desktop), or Pictures/Screenshots on Windows, including OneDrive. Screenshots he takes for you are included.

- **“Sort my old screenshots too.”** He counts them, asks first, and tells you when he's done. **“Stop sorting my screenshots”** switches off the watcher.
- **“What was that called before?”** shows the original name. **“Undo that”** takes back the last move. **“Put my screenshots back”** restores the journalled moves whose original names are free.
- Both start off. The switches, search text and undo journal stay in `workspace/.jarvis_screenshots.sqlite3` on this computer. Recognised credentials are left out. On **“show me what you know about me”**, delete one entry or the whole screenshot index. The pictures stay in their folders.

### The clean slate protocol

Say **“Clean slate protocol”** or **“give me a fresh desktop”**. Jarvis shows what he would close, bin and sort, and asks once. After a yes he does it and ends in fireworks on his screen. **“Show me the fireworks”** plays just those.

- **Windows** are asked to close, as their X does, never forced. These stay open and are only minimised: anything unsaved, private windows, terminals and code editors, a program using your microphone or camera (on a Mac, any app for calls, as he can't tell), recorders and installers, music while it plays, a browser window with a page he can't read or something typed into one, and anything he couldn't open again. On a Mac, browser windows stay too, as he can't check their pages. A program that asks you something as it closes is left for you to answer.
- **Junk** is extra copies of a file whose first copy stays, downloads that broke off two weeks ago or more, and installers that have been in Downloads for a month. It goes to the Recycle Bin (Trash on a Mac), which he never empties. He looks in Downloads and on the desktop themselves, never inside folders.
- **Loose files on your desktop** go into folders there, such as Pictures and Documents.
- Change it before you agree: **“leave Word open”**, **“just the windows”**, **“leave my desktop alone”**, **“keep GameSetup”**. **“Stop”** halts it halfway.
- **“Undo that”** brings back the files and the windows, with their tabs. **“Bring it all back”** brings back just the windows, also after a restart, for two weeks. What was on a page or in a program comes back as it was last saved. He holds the windows of the last clean slate only. He can't see a box ticked or a choice made on a page, so finish a form first.
- He wants you at this computer for it, and not during a game. Turn it off with `clean_slate.enabled: false`. Try `?demo=clean-slate` and `?demo=fireworks`. With less movement the fireworks stand still.

### Seeing which apps can watch or hear you

Say **“do a privacy sweep”**. Jarvis tells you which apps may use your camera, microphone and location, shows when each last did, and offers to turn off the ones that haven't in three months. Also **“which apps can use my camera?”**, **“is anything listening to me?”** and **“what used my microphone last?”**

- **“Stop Zoom using my camera”**, **“don't let Roblox use my mic”**, **“turn off my microphone for every app except Discord”**, **“turn off my location”**. One app you name is done at once. He asks before anything wider. **“Let Zoom use my camera again”** or **“undo that”** puts it back.
- **On Windows**, apps from the Store have a switch each. All desktop programs, such as Discord, Chrome and Jarvis himself, share one, so he can't turn off just one of them, and says who else it would stop. The newest test versions of Windows have a switch for each, and he uses it where there is one. Windows can't promise to stop every desktop program.
- **His own hearing** goes by that shared microphone switch. A list, “for everything” or a yes never turns it off. He tells you what would happen, and only “turn it off for you too” does it. To bring him back, type “let yourself use the microphone”.
- **On a Mac**, he can take an app off the camera or microphone list, and it then has to ask you again. Only you can let one in or change the location, so he opens the page. macOS hides the list from him unless Terminal has Full Disk Access, which he doesn't ask for.

He reads the system's own switches each time and keeps no list. The switch is `privacy_sweep.enabled` in `config.yaml`.

### Seeing who's on your Wi-Fi

Say **“who's on my Wi-Fi?”**. Jarvis lists the devices on your home network by name: your iPhone, the printer, the TV. Also **“is anyone stealing my Wi-Fi?”**, **“what's new on my Wi-Fi?”** and **“is Omar's phone on my Wi-Fi?”**

- **Your home only.** The first time, he asks whether this is your home network, and does nothing before you say yes at the computer. He refuses one that can't be a home: where everyone signs in with their own name, where there's no password, or as big as a school's. **“This isn't my home network”** takes a yes back.
- **Naming them.** **“Number 3 is Omar's phone”** gives one on the list a name, and **“rename the TV to living room TV”** changes it. “Undo that” works too. Before that he goes by what a device calls itself, what the router calls it, or who made it.
- **Something new.** He looks every few minutes and tells you once when a new device joins, not at night or during a game. Say **“that's Omar's phone”** or **“that's mine”** straight after. In the first days it may be something of yours that was off. **“Stop telling me when something new joins my Wi-Fi”** ends it, and then he only looks when you ask.
- **He only looks.** He asks who is there and hears what devices announce to everyone near. He never opens, tests, blocks or slows down a device. To put one off, change the Wi-Fi password, or block it on the router's own page.
- **What he can't tell.** A sleeping phone may not answer, so it counts as there for a quarter of an hour (on a Mac up to about half an hour). Phones often hide who made them, and some change their address now and then, so one can look new again. He can't know whose a device is until you say so.

Nothing leaves your home. The list is in `workspace/.jarvis_wifi.json`, you can delete it on the page of what he knows, and the switches are under `wifi_devices` in `config.yaml`.

### Everyday questions and follow-ups

**"Quick one, 19 times 6"** gets the answer straight away. For practice, ask for a hint. After a list of instructions,
**"do step one for me"** means just that step. Jarvis can open a built-in app from simple directions locally. More complicated
steps go through the usual planner and its confirmation checks.

### Going back to an earlier question

Say **“Go back three questions”** to hear what you asked and the answer, then **“the one before that”** to go back
one more. Jarvis counts your requests from the most recent one. Looking back leaves the order intact. The next
follow-up can refer to that exchange. **“What did I ask two turns ago?”** gives just your words.

- **“What did you ask me?”** repeats a live question. **“What did you show me?”** gives the title of the current
  public card. **“What did you just do?”** checks the record of completed actions.
- After choosing a file, a recipient or a suggested WhatsApp or email reply, say **“No, the other one”**. If several are
  possible, say which one. Jarvis reads a changed message or deletion back for a fresh yes. Looking back never
  repeats an action or restores a permission.

Looking back works in private at the unlocked computer, with either account. It uses the recent conversation
(`codex.history_turns`, six exchanges by default). File choices last two minutes in memory. Clearing “Our
conversations” clears them too. Set `look_back.enabled` to `false` to turn off the look-back phrases.

### Installing and updating apps

Say **"install OBS"**, or several at once: **"install OBS, Discord and VLC"**. He finds it, says whose it is and where it comes from, and installs
it once you say yes, with no website to find and no installer to click through. **"Install Discord and open it"** works too.
**"Download Chrome"** gets the same offer from the official list. Jarvis asks before installing it.

- **"Update all my apps"** or **"which apps need updating?"** shows the whole list first. "Not Obsidian" or "only Zoom" changes it. He leaves alone what is
  open (updating would close it), what updates itself, and what he may be running on, such as Python. **"Update Discord"** does just that one.
- He carries on with other things meanwhile and tells you how it went. **"How's the install going?"** and **"stop installing"** work until then. A setup that
  has already begun is left to finish.
- Everything comes from the official lists only: on Windows Microsoft's own list (winget) and then the Microsoft Store, on a Mac Homebrew. They fetch each app
  from its maker and check the file before it is run. What isn't in a list he doesn't install.
- Windows may still ask for permission in its own window, and only you can press that. On a Mac you need [Homebrew](https://brew.sh), and an app whose setup wants your
  password is left to you: he shows the line to run in Terminal. There he only updates what Homebrew installed, as the rest update themselves.
- Only at the computer, not from the phone. An app he installed is taken off in Windows' settings, not with "undo that". The switch is `app_manager.enabled` in `config.yaml`.

### What do I have twice?

Say **“What do I have twice?”** to compare files across Downloads, Desktop, Documents and Pictures, including
their subfolders. Jarvis groups files by size, then compares every byte, even when the names or extensions differ.
For a smaller search, try **“Find duplicate files in this folder”**, **“Find exact copies in Downloads and Documents”**
or **“Find duplicate files in my Receipts folder”**. You can also select two folders in Explorer or Finder and say
**“Find duplicate files in these two folders”**. Say “stop the file scan” to stop a long search.

On the unlocked computer, each set shows the paths and sizes. Jarvis suggests keeping a file outside Downloads,
then prefers the older modification date, then a clearer name. You can keep a different one. Tick the files to
move or say “select file two” on the current page. “Next file set” and “previous file set” move between sets.
“Select extra copies” resets the selection to all but the suggested keeper in every set.

Choose **Review selected files** and answer the question. Only a plain yes moves anything. Jarvis compares
each selection with a remaining copy again and skips changed files. He uses the Windows Recycle Bin or Mac
Trash only. Space becomes available when you empty the bin. Say **“undo that”** within 24 hours while the
unchanged copies are still there. He never overwrites a file that took the old name.

The scan stays on this computer. It skips system and program folders, programs, links, hard-linked files, Git
repositories, vaults, Jarvis’s own files and recognized sync folders. It counts online-only files it encounters
without downloading them. Add custom sync folders to `double_files.exclude` in `config.yaml` and use
`double_files.enabled` to switch the feature off. Only the undo details survive a restart. You can forget them
under **What you know about me → Duplicate file review**. For photos that look alike, ask for duplicate photos.

### Tidying Downloads

Say **"Clean up my Downloads"** to see which loose files would go into each folder. He leaves recent and unfinished
downloads and your folders alone. Try "only the pictures", "leave the zip files" or "not the doubles" to change
the plan. **Yes only moves files.** He asks separately about extra copies he's verified and files at least 1 GB
and 90 days old. Those go to the Recycle Bin or the Mac's Trash only with your say-so. Say **"undo that"** within
24 hours to put unchanged files back, even after a restart, while they're still on disk.

### Translate a document

Open or select one saved file and say **"Translate this document into Arabic"**, **"Translate these slides into French"** or
**"Translate this PDF into English"**. He works in the background from the saved version. He puts a new copy beside the
original, adding the language and a number if needed. Say "open the translation" when he finishes.

- Word (.docx) and PowerPoint (.pptx) keep their headings, tables, pictures and styles. Arabic runs right to left.
  Check wrapping and page breaks. Words in pictures and charts, and Word paragraphs with fields or tracked changes, stay as they were.
- For PDFs of up to 100 pages, including scans, he lays out the translation again and includes a picture of each source page.
  He names pages he couldn't fully read. If PDF export isn't available, he keeps the translated Word file instead.
- The words, and page images for a PDF, go to your signed-in ChatGPT or Claude with tools off. He treats them as text to translate.
  This uses the same settings as making documents.

### When a file won't open or save

Select the file and say “Convert this Word document to PDF” or “Make this PDF small enough to email”.
If another app has locked it, Jarvis asks you to close it. A read-only original can still be read for a copy.
If there's no room left, a USB drive disconnects, the path is too long or the file has moved, he explains what to do next.

Jarvis tries to bring a selected OneDrive or iCloud file onto the device first. For conversions, joins and shrinking,
`file_jobs.cloud_wait_seconds` sets how long he waits, from zero to five seconds. The default is two.
The cloud provider may keep downloading after Jarvis stops waiting. Automatic backup and version scans still leave online-only files alone.

Jarvis writes beside the destination and gives the finished file its name only after the write succeeds.
A failed save leaves the original in place. For a batch, copies that already finished may remain.
This works locally with either sign-in and keeps no new history.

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

**Photos and videos.** Select a file or open it, then say “crop this to a square and make it warmer” or “trim this to 10 seconds and make it vertical”.
“Keep all of it” fits the whole video on a blurred background. “Now make it black and white” works on the last copy. Each request saves one file
beside the original, without the camera's location. “Undo that” sends the copy to the Recycle Bin or Trash. Say “stop the edit” to cancel,
or “send it to my brother” when it's ready. Background removal uses U²-Net (Apache 2.0) on your processor. He asks before downloading
the model once (about 176 MB) and checks it before use. Your photo stays on your computer.

### Make a photo collage

Select 2 to 30 photos in Explorer or Finder, or open them in separate windows, and say **“Make a collage of these.”**
Jarvis shows the result and saves a new **Collage.jpg** beside the first photo. If that name is taken he adds a number.
Your originals stay as they are. Say **“another way”** straight afterwards for a different arrangement in a new file.

- The default is a square with thin white borders. Try **“Make a phone collage of these photos with a navy border”**
  for a 9:16 picture, or **“Turn these pictures into an A4 collage”** for a portrait page at 300 dpi.
- He turns the pictures upright and fits rows or columns around their shapes. Where the computer can find faces,
  he keeps the detected faces together. Otherwise he favours the upper middle. For a tight fit he puts the whole
  photo over a soft copy of itself.
- He uses local files only. HEIC photos need a reader already on the computer. He names any files he leaves out
  and needs at least two readable photos. The JPEG contains no camera or location tags.
- **“Undo that”** asks before moving the copy to the bin. Set `photo_collage.enabled` to `false` in `config.yaml`
  to switch off collages. They also need `file_jobs` switched on.

### Make a GIF

Open or select a video and say **“Make this a GIF”**. Jarvis says he's using the first 6 seconds. To pick a different part,
say **“Turn this video into a GIF from 0:12 to 0:18”** or **“Make a GIF from the last five seconds of my last clip”**.
With nothing selected or open, he can use the last game clip he saved since starting.

He makes a silent, looping GIF locally with FFmpeg and saves it beside the video. If the name is taken, he adds a number.
He starts at 480 pixels wide and uses a palette chosen from the video. To stay under 8 MB he lowers the frame rate first,
then the width. If he has to shorten it, he tells you how much he kept. “Stop the edit” cancels it.

Once it's ready, **“Send it to my brother”** gets its own confirmation. “Undo that” asks before moving the GIF to the bin.
Turn GIFs off with `gifs: false` under `file_jobs` in `config.yaml`.

### Sign a PDF

Say **"set up my signature"** on [your phone's or iPad's page](devices.md#on-your-phone), draw it once and tap **Keep as my signature**. After that,
open or select a PDF on the computer and say **"sign this PDF"**, or say "sign the consent form" on the phone.

- **You see the page first.** He puts your signature on a copy, shows you the page and asks. Only your "yes" saves it, as "... signed.pdf" beside
  the original, which stays as it was. In the same session, "undo that" asks before moving the unchanged copy to the bin.
  If the connection drops during saving, check beside the original before trying again.
- **To move it,** say "a bit higher", "bigger", "bottom right", "on page 2" or "the other line" before you say yes.
- **Several places to sign?** He asks which one, and signs one at a time. "Sign this where it says parent" picks it straight away.
- **Whose yes?** Press **Save a signed copy**, or say yes. A spoken yes counts only once he knows your voice and was sure that it was you who asked.
  He turns away a voice that isn't yours. If he can't match a short answer, press the button. On your phone keep the same page open.
- **He never signs by himself:** not from a schedule, a message, a document or anyone else's words, whatever else you let him do without asking.
- **The drawing stays on this computer.** Jarvis keeps it outside the model workspace and doesn't share it with your other computer.
  "Delete my signature" removes the drawing after you confirm. Signed PDFs still contain the picture, including copies in backups or the bin.
- He leaves dates and ticks to you. He leaves protected and digitally signed PDFs alone. He also stops if he finds scripts or active forms,
  can't verify the file, or can't find enough clear space. Check the placement in the preview before agreeing.
- This is a picture of your signature, like one from a scanner, not a digital signature with a certificate. Some places want the other kind.

Switch it off with `sign_it: enabled: false`.

### Marking up a PDF

Open a local PDF, select it in its folder or say its name. “Highlight every mention of inflation in this PDF” finds whole words
regardless of case. Say “highlight inflation and its forms in green” to include *inflationary*. Yellow, green, pink, red, orange,
blue, purple and cyan work. “Underline inflation in Costs.pdf only on page 3” counts from the first page.
“Add a note here saying check the figures” puts a sticky note near the top of the page. If the page is unclear he asks which one.

He reports the number and pages and saves a **marked** copy beside the original. “Open it” shows the copy. He continues in the
same copy while he can verify it from his recent history. If it has been edited elsewhere, he leaves it alone and starts a fresh
copy. The marks are ordinary PDF annotations. “Only on page 3” after highlighting or underlining narrows the last batch.
“Take the highlights off” clears his highlights. He asks before removing marks or restoring the previous copy with “undo that”.
He keeps one version in memory for undo until he closes or marks another PDF.

Exact searches stay local. For “highlight the paragraph about elasticity” or “underline the definitions”, he gives the page text
to your signed-in ChatGPT or Claude with tools off. He checks each quote on the given page and tells you about any misses.
For scans he tries Windows OCR, macOS Vision or an installed Tesseract reader. It can miss words or mark a whole line.
He leaves locked PDFs alone. A copy with marks loses a digital signature. Switch this off with `pdf_marks.enabled`.

### Turn a PDF into Word

Open or select one PDF and say **“Turn this PDF into Word”**, or name it with **“Convert Costs.pdf to an editable Word document”**.
Jarvis saves `Costs.docx` beside `Costs.pdf`. If that name is taken, he adds a number. The PDF stays untouched. Say **“Open it”**
to see the copy or **“Undo that”** to move it to the `undone` folder in Jarvis’s workspace.

He works locally, without opening Word or sending the PDF to a model. He rebuilds headings, lists and tables as editable
Word content, includes pictures and follows columns in reading order, right to left for Arabic. Check complex layouts,
formulas, forms and unusual fonts. The original keeps any digital signature.

For scans he tries the computer's text reader first. Check the spelling and numbers, especially if the reader lacks the
page's language. He tells you which pages came through only as pictures or came out empty. He leaves locked PDFs alone
without asking for a password. To turn conversion off, set `pdf_to_word: false` under `file_jobs` in `config.yaml`.

### Stamping PDF pages

Open one PDF or select it in its folder. Jarvis saves a new PDF beside it, leaving the original and earlier copies alone.
The job runs on this computer, including on scans, with no model or account needed.

| Say | What goes on the copy |
|---|---|
| “Put DRAFT on every page” | A large, pale diagonal word across the visible part of each page. |
| “Put my name on pages 2 and 4” | Your `user_real_name` at the foot. If it is blank, he asks. Say “use” followed by your name for that copy. |
| “Put today's date on the last page” or “Put 12 March 2030 on pages 2 to 5” | A small date at the foot. |
| “Add page numbers to this PDF from page 2 on” | The cover gets no number. Page 3 of a 12-page PDF reads “page 3 of 12”. |
| “Put مسودة on every page” or “Add Arabic page numbers to this PDF” | The Arabic draft mark or numbers such as “صفحة ٣ من ١٢”. You can also give your name in Arabic. |

He counts from the front, keeps all the pages, and looks for a clear space near the bottom of each one. Check crowded
pages before printing. Links, form fields and existing marks stay in the PDF. He leaves locked and digitally signed
PDFs alone. A stamp would break a digital signature. “Undo that” asks before moving the copy out of the way.
Set `pdf_stamps: false` under `file_jobs` in `config.yaml` to switch stamps off. They also need `pdf_pages` turned on.

### Taking a PDF apart

Select one PDF in its folder or open it on your computer. Jarvis works locally and saves a new file beside the original for
each part. Existing files keep their names and contents. He tells you what he saved, the page count and the size.

| Say | What you get |
|---|---|
| “Take page 3 out of this PDF” | He asks which you mean. Say “keep” for just page 3 or “leave out” for everything except page 3. |
| “Give me page 3” or “leave out page 3” | A copy with the pages you asked for. |
| “Just pages 4 to 7”, “the last page” or “odd pages” | One PDF with those pages. He counts from 1 at the front, even when printed page numbers differ. |
| “Split this every 10 pages” | A PDF for each group, including the shorter last part. |
| “Turn page 2” | A quarter turn clockwise. “Turn page 2 left” and “turn page 2 upside down” work too. |
| “Put page 5 first” | Page 5 followed by the others in their original order. |
| “Put a password on it” | A copy protected with AES-256. Type the new password twice in the private box on the computer. |
| “Take the password off” | An unlocked copy, only with the current password you type. Use that copy for further edits. |

**Keep the password somewhere safe.** Jarvis can't recover it. Never say it or put it in a message. Say “yes” to open
the masked password box on the unlocked computer. The password stays inside the local file worker. No account or network
connection is needed for the edit.

A new copy loses a digital signature. Jarvis warns you before making it. Bookmarks, links and editable form fields
are carried over where the PDF library supports them. Check important forms before using a copy. “Undo that” moves the
new copies out of the way. Switch these jobs off with `pdf_pages: false` under `file_jobs` in `config.yaml`.

### Cleaning a recording

Select a sound or video file in its folder, or open it and ask “Take the noise out of this” or “Make my voice louder in this recording”.
You can also say “Remove the hum from seminar.wav”, “Clean up my newest recording” or “Cut out the silences”. For a long recording,
watch the progress on the helpers display or say “stop the edit”. The original stays where it is. Each attempt makes a separate copy
beside it, such as `seminar (less noise).wav`. Only a finished copy gets its name.

Jarvis measures hiss, 50 or 60 Hz hum, levels and clipped peaks. He starts gently to avoid a watery voice. He offers up to ten seconds
from a noisy stretch of the original, then the copy, on this computer. Say “yes” to listen. If you missed the offer, say “compare the
recording”. Try “more”, “less”, “leave the breaths in” or “only the first minute” straight afterwards. He goes back to the original each
time. “Only the first minute” keeps the rest of the recording.

- He saves mono or stereo audio as WAV. If one side is empty he puts the good side on both. He copies the compressed picture into
  MP4 or MKV and changes only the sound. Silence cuts are for audio files because cutting the soundtrack alone would lose sync.
- He can't restore clipped peaks or isolate one person from music or another speaker. Raising the level can raise those sounds too.
- This works on saved files. “Turn the noise down” lowers the volume. Microphone settings, Discord calls, transcripts and captions
  are separate. The filters run locally through PyAV with no extra model or download. To switch this off, set `enabled` to `false`
  under `clean_recording` in `config.yaml`.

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

### What colour is this?

Point at a colour on either screen and say **“What colour is this?”** Jarvis says a name like “dark teal”,
shows a small patch with the exact values and copies the hex code, for example `#0F4C5C`.
This replaces what's on your clipboard. He leaves the mouse where it is.

- **“In RGB”** reads the three numbers, in this case 15, 76 and 92. The hex code stays on the clipboard.
- **“A bit lighter”** mixes in one eighth white, updates the patch and copies the new hex code.
  You can ask again. Both follow-ups use the last colour even if you've moved the mouse.

Ask at the unlocked computer, away from screen sharing. Jarvis reads one spot in memory and discards the image
immediately. The colour stays local, out of the log and model prompts. The patch and follow-up last up to a
minute or until you change the subject. The clipboard keeps the code until you replace it.

On a Mac, turn on Terminal in System Settings → Privacy & Security → Screen Recording, then restart Jarvis.
To switch the picker off, set `enabled: false` under `what_colour` in `config.yaml`. It also respects the
`screen_help` and `actions.screen` switches.

### Typing up your handwritten notes

On [his page on your phone or iPad](devices.md#on-your-phone), photograph the pages you wrote (up to 12) and say **"type up my notes"**. He shows you the whole
note first: equations written properly, your drawings cut out of the photo, and any word he couldn't read marked ==like this?==.

| Say | What happens |
|---|---|
| "Yes" | He saves it into that subject's vault, or under `Jarvis notes/Handwritten` in your Documents if you have none |
| "Put it in Maths instead", "keep it to myself" | Another place, and he asks again |
| "Change torqe to torque" | Puts a word right before it is saved |
| "Here's the next page" (with its photo) | Adds it to the same note |

- **Nothing is saved until you say yes.** Classmates who share a vault can read what goes into it, and he says so.
- It never writes over a note that is there already.
- The photos go to Claude, or ChatGPT if Claude can't answer, and are never saved. Settings are under `handwriting:` in `config.yaml`.

### Scanning paper

On [his page on your phone or iPad](devices.md#on-your-phone), photograph each page (up to 12 at a time) and say **"scan this letter"**. He finds the sheet in each
photo, pulls it straight, takes out the shadows and makes one clean PDF. He shows you the pages, with the name and folder he suggests.

| Say | What happens |
|---|---|
| "Yes" | He saves it, for example as `Northfield Water bill, 3 March 2027` in `Scans/Bills` in your Documents |
| "Call it school trip", "put it in my Physics folder" | Another name or place, and he asks again |
| "Here's the next page" (with its photo) | Adds it to the same PDF |
| "Turn page 2 round", "leave out page 3", "swap pages 1 and 2" | Puts the pages right |
| "Keep the whole photo" | For when he cut off too much |
| "In black and white", "in colour" | He picks by himself which it is, unless you say |

- **Nothing is saved until you say yes.** Until then the pages are only in memory, for half an hour. "Undo that" takes a saved one away again.
- He uses a folder you have already, such as `Receipts` in your Documents, before he makes one. He never writes over a file.
- If he can't make out the edges of the paper, he keeps the whole photo and says so. Paper on a darker table works best.
- On Windows and a Mac the PDF can be searched and copied from, in the languages your computer reads.
- The scanning is done on your computer. Small copies of the pages go to Claude, or ChatGPT if Claude can't answer, to suggest the name.
  Set `name_it: false` under `paper_scanner:` in `config.yaml` and nothing leaves it.
- "Scan this" without a photo is for [making a hologram of a thing](screen.md#scan-it-a-real-thing-as-a-hologram).

### Timed mock exams

“Give me a mock exam on forces, 45 minutes” starts a paper based on the revision notes used by quizzes.
Jarvis writes his own questions and tells you they aren't a real past paper. He shows the questions and saves two
Word documents under `workspace/Mock exams`, one for the paper with marks and one for the mark scheme.
The study timer starts after both are saved. There are no scheduled breaks. Leave out the time for a 45-minute paper.
Ask “How long is left in the session?” to check the clock. If you're already studying, finish that session first.

Type “Mock answers: 1) 12 N 2) The forces balance” with your own numbered answers, or attach all the pages
as photos from your phone and say “Mark my mock exam”. You can finish early or answer after the timer ends.
He marks against his own scheme, shows the breakdown and says what to revise. Missing or unreadable answers
stay out of the score. Include all your answers again for a new total. The latest paper and scheme stay in
`workspace/.jarvis_mock_exam.json` so you can finish after a restart. This file holds no student answers.
“Show me what you know about me” lets you forget the latest exam while keeping the Word documents.
The quiz and study session features need to be on. Relevant notes and answers go to the signed-in model, as for quizzes.

### Running a group project

Say **"start a geography group project with Omar and Sara, due 15 January"**. He keeps who is in it, the jobs, who has which and by when.

| Say | What happens |
|---|---|
| "The jobs are the research, the slides and the script", "add a poster to the group project" | He notes the jobs |
| "Split the work" | Everyone gets a fair share, and each job a day that leaves time to put it all together. With no jobs yet, he suggests some |
| "Split the work from this" | The same, from the brief you have highlighted |
| "Split it again", "split the work between Omar and Sara", "give the slides to Sara", "Omar's doing the script by Thursday" | Shared out another way |
| "Omar sent me the slides", "Sara finished her part", "I've done the research", "the script isn't done" | Ticked off, or put back |
| "Who owes what?", "what does Omar owe?", "who's late?", "how's the group project going?" | Out loud, and the whole plan on the screen |
| "Draft the reminders", "remind Omar about the slides", "remind everyone in the group" | He writes to each of them, see below |
| "Write an update for the group chat" | The plan goes on your clipboard to paste there, as he can't write in a group chat |
| "The geography project is due on 20 January", "add Layla to the group project", "Omar left the group" | He plans around it |
| "We handed in the geography project" | It's over, and he doesn't bring it up again |

- **Nothing goes to anyone before you say yes.** He reads you each reminder word for word, one person at a time, and sends it the way he sends any
  [message](messages.md#messaging-people-on-whatsapp-and-discord). Say "make it friendlier" or "send it at 6", or say no and he goes on to the next. That is so while "always allow" is on too.
  "Draft the reminders" is for whoever is late or due within two days, and only once a day for each of them.
- He goes by what you tell him. He doesn't read the others' messages to find out what is done.
- What is late or due by tomorrow is in the [briefing](day.md#your-daily-briefing) and in "what needs me?". He doesn't speak up about it by himself.
- A model is only asked when he suggests the jobs. It gets the project's name, how many of you there are and the brief, never a name.
- "Undo that" takes back any change. It is kept in `workspace/.jarvis_group_projects.json`, and on both computers if they share a memory. Switch it off with `group_projects: enabled: false`.

### Splitting bills with friends

Say **"I paid 40 for dinner with Omar and Sara"**. He works out the shares, says them, and keeps count of who owes whom.

| Say | What happens |
|---|---|
| "I paid 40 for dinner with Omar and Sara" | Split in three, with you: they owe you 13.33 each |
| "I paid 40 for Omar and Sara" | It was for the two of them, so they owe you 20 each |
| "Omar paid 12 for the taxi with me", "I owe Sara 15", "Omar owes me 20 for the ticket", "I lent Omar 10" | Noted, whichever way round it is |
| "..., Omar had 15", "... plus a 10% tip" | That share is Omar's, and the rest is split. The tip goes on top |
| "It was 45", "Layla was there too", "Omar wasn't there", "delete that bill" | Puts the last bill right. He reads the entry back and asks before deleting it |
| "Who owes me?", "who do I owe?", "how much does Omar owe me?" | Out loud, with every open bill on the screen |
| "Omar paid me back", "Omar paid me 10", "I paid Sara back", "Omar and I are even" | Taken off the count |
| "Remind Omar to pay me back", "remind everyone who owes me" | He writes to them, see below |

- **Nothing goes to anyone before you say yes.** He reads you each reminder word for word, one person at a time, and sends it the way he sends any
  [message](messages.md#messaging-people-on-whatsapp-and-discord). That is so while "always allow" is on too. He never brings a debt up by himself.
  If the balance or contact changes, ask for a fresh reminder. Approve a WhatsApp or Apple Messages reminder when he reads it back. He won't queue that draft for later. If he can't tell whether it went, check the chat before trying again.
- Ask in private, with the computer unlocked. He keeps bills back during screen sharing and guest mode. Answer on the same device that heard the question.
- He only keeps count of what you tell him. He pays nothing, and sees no bank or payment app.
- "With" counts you in, "for" doesn't. He says the shares each time, so you hear at once if he took it wrong. "Undo that" takes back any change.
- Currencies are kept apart, never converted. "40" alone is in your own country's money, or in `currency` under `bills:` in `config.yaml`.
- What two friends owe each other isn't kept, only what is between you and each of them.
- "Who owes what?" is about the jobs in a [group project](#running-a-group-project), and "what does Omar owe me?" about promises. For money, ask "how much".
- It is kept in `workspace/.jarvis_bills.json`, and on both computers if they share a memory. Switch it off with `bills: enabled: false`.

### Reminders before things run out

Tell him once when your passport, a warranty or a school form runs out, and he speaks up in good time.

| Say | What happens |
|---|---|
| "My passport runs out on 14 March 2031", "my card expires 03/27" | He keeps the day and says when he'll remind you |
| "The dryer has a two year warranty from 3 June" | He works out the last day |
| "The trip form is due back on Thursday" | He reminds you a week, two days and a day before, and that morning. "I handed in the trip form" ends it |
| "Find when my passport runs out in passport scan.pdf", "get the expiry date from this file" | He finds the day in a PDF, a photo, a Word document or a text file, and tells you which day he found |
| "When does my passport run out?", "is the dryer still under warranty?", "what runs out this year?" | He tells you, with the list on the screen |
| "Remind me two months before my passport runs out" | He speaks up then instead |
| "I renewed my passport", "no, 14 May", "stop reminding me about the dryer warranty", "forget my passport's expiry date" | Changed, quiet or gone |

- **He keeps the day, never a number.** If you say your passport number with it, it is left out of what he keeps, of the log and of what a model is told later.
- A file is read on your computer, by the text reader that comes with Windows or macOS. ChatGPT and Claude never see it, and nothing of it is kept but the day.
  If there is more than one day it could be, or 3/4 could be March or April, he asks.
- He first speaks up 8 months before for a passport, as many countries want six months left on it, 3 months for a visa or a residence permit, 2 months for a licence, a card, insurance or a contract,
  a month for a warranty, a voucher or medicine, and a week for a form. He says each once, not at night, in a game or while you share your screen, and it is in the [briefing](day.md#your-daily-briefing) too.
- Subscriptions are in [parcels and subscriptions](day.md#parcels-and-subscriptions).
- "Undo that" takes back any change. It is kept in `workspace/.jarvis_run_out.json`, and on both computers if they share a memory. Switch it off with `run_out: enabled: false`.

### Keyboard shortcuts for the app in front

Ask **“What are the shortcuts here?”** at your unlocked computer. Jarvis shows up to ten default shortcuts
for the front app on a card and reads the first two aloud. He never presses a key. For one answer, ask
**“How do I reopen a closed tab here?”** In Chrome that's Ctrl+Shift+T on Windows or Command+Shift+T on a Mac.
You can also ask **“Show me the Windows shortcuts”** or **“Show me the Mac shortcuts”** for the system itself.

The [checked lists](../jarvis/shortcut_lists.py) include the makers' pages and the date checked. Steam has three
confirmed in-game keys. Notepad uses Microsoft's Windows text-editing shortcuts. App versions, keyboard
layouts and custom bindings can change the defaults.

For an app outside the list, including WhatsApp, or a missing action, Jarvis tells you when he looks it up.
He asks ChatGPT or Claude to search the maker's documentation using the app name, platform and requested
action. He leaves out the window title, file paths and screen contents. He keeps no search history for this
feature. Set `look_up: false` under `app_shortcuts:` in `config.yaml` for local answers only, or `enabled: false`
to turn it off.

### Drawing pictures

“Draw me a poster for a padel tournament.” While the picture is up, try “make it blue”, “another one” or “save it”.
Edits send only the current generated picture and description back to ChatGPT. Another one starts fresh from the description.
Jarvis accepts the PNG returned by the image tool and ignores file paths and links in the reply.
After your yes, a full-size PNG goes in **Pictures/Jarvis** under a new name. Codex can also keep its own generated image cache.

This needs the Codex app server signed in with ChatGPT. Claude alone can't generate these pictures.
Jarvis checks usage first and asks if more than 80% is used or the meter is unavailable. Only the drawing turn gets
the image tool. ChatGPT checks the request and the resulting picture for real people, sexual content, documents,
tickets and logos before Jarvis displays it. Keep diagrams and graphs on the whiteboard.

### Your lab readings

Say **“Here are my readings”** for measurements you took yourself. Give the headings, then the rows, one number or one row at a time.
Repeat the heading for repeats. For instance, say “L in metres, T in seconds, T in seconds”. He reads each group back before using it.
“No, 1.47” corrects the last figure. Say “yes” for a correct row and “finished” at the end.
For a whole table, type or paste something like this and check the preview before saying yes.

```text
Here are my readings for my physics IA:
L (m) ± 0.001, T1 (s) ± 0.01, T2 (s)
0.25, 0.95, 1.05
1.00, 1.95, 2.05
2.25, 2.95, 3.05
```

- You can also say “Here are my readings from pendulum.xlsx” on the computer. Give one visible sheet of raw numbers, a CSV or a TSV.
  Formula cells are refused. Use up to 120 rows and 16 input columns. Use tabs or semicolons between columns for decimal commas.
  A blank, a dash or “missing” leaves the cell empty. Use the same unit down a column.
- On the paired phone, send a photo with “Here are my readings”. The handwriting service uses Claude or ChatGPT for transcription only.
  Check the figures and units. Something uncertain like `==1.52?==` stays out of the calculations. Say “row 2 column 3 is 1.47” to correct it before accepting.
- “Plot T squared against L”, “swap the axes” and “make the axes start at zero” change the graph. Negative data stays visible.
  Try “add 1/L”, “add log T”, “add ln T”, “add Final minus Initial” or “add A times B”. Log means base ten. Give a unit for each measured quantity.
- Jarvis takes the mean of the available repeats. He uses the larger of half their range and the instrument uncertainty when both are given.
  You can also give a column headed ΔT (s) for a different instrument uncertainty in each row.
  Say “use 0.02 s for T”, “use the instrument for T” or “use half the spread for T”. Sums and differences add absolute uncertainties.
  Products and quotients add percentage uncertainties. Powers multiply the percentage by the absolute exponent. At zero he uses the absolute form where defined.
- The first two distinct quantities are x and y until you change them. He uses least squares for the gradient, intercept and R².
  The two extreme gradients must each cross every included error rectangle. Half their difference gives the gradient uncertainty.
  An unspecified uncertainty leaves that coordinate fixed. If the limits are unavailable, he explains why.
  When he flags an unusual point, “leave it out” excludes it from the fit and marks the row. The original readings stay in the workbook.

The private card and Excel workbook show the working and a graph. Blue cells feed live formulas. The graph picture and worked examples record the figures at export.
Each change makes a new file under **Documents → Lab results**, or beside the named IA draft if he can identify it with certainty.
“Save it in my physics IA folder” also works after the calculation. He leaves the writing of the IA to you.
The current table is available for follow-ups for half an hour. Change the default folder or switch the feature off under `lab_results` in `config.yaml`.

### The planes above you

"What plane is that?", "show me the planes above me", "what's that helicopter in the west?". The real planes within 100 kilometres of you, live and in 3D:
which flight each one is, what kind of plane, how high, and where it comes from and is going.

| Say | What happens |
| --- | --- |
| "What plane is that?", "what plane just flew over?" | Names the one that is highest in your sky. "In the west", "low in the north" or "going south" help him |
| "Where is it going?", "how high is it?", "how fast is it?" | More about that one |
| "The next one", "the one in the north", "tell me about the Emirates one" | Another one |
| "Turn left", "from above", "zoom in", or the mouse and its wheel | Turns the hologram |
| "Close the planes" | Puts them away |

- He can't see your plane, so it is "probably" that one. Planes that don't broadcast where they are, military ones above all, aren't there.
- Planes don't broadcast where they're going. He looks the flight number up in a list that volunteers keep, and tells you only if it fits where the plane is and
  which way it flies. Else he says he doesn't know.
- The planes come from [adsb.lol](https://www.adsb.lol) ([ODbL](https://opendatacommons.org/licenses/odbl/1-0/)), or from [adsb.fi](https://adsb.fi) when that doesn't
  answer, which is free for personal, non-commercial use only. Neither needs a key. They are asked about a rounded-off point up to some 40 kilometres from you, never your exact place.
- Routes and the names of airlines and planes are [Virtual Radar Server's](https://github.com/vradarserver/standing-data) (CC0). `tools/planes.py` makes the file of names.
- Settings are under `planes:` in `config.yaml`.

### Using the screen

For anything the ready-made actions can't do, Jarvis takes a screenshot of the monitor with the window in front,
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
- **Privacy:** everything visible on that monitor goes to Claude (or ChatGPT) with each look. The
  picture is deleted from your PC straight after. Switch it off with `actions: screen: enabled: false`.
- The HUD minimises itself so he can see what's behind it. He looks at one monitor at a time, the one with the window in front, or only [his own](#a-monitor-of-his-own) if you gave him one.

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
reads in a hidden Chrome that is signed in to nothing (`workspace/pages-chrome`). If you name something with no page open, Claude or ChatGPT looks
for its page once, and he tells you which one he picked. What a page says is never shown to a model. `page_watch: enabled: false` switches it off.

**Outlook needs the classic Outlook desktop app**, signed in to your account. The "new
Outlook" has no way for other programs to read mail; if Outlook shows a *New Outlook*
switch at the top right, turn it off. He notices which one you have, in the setup and when you
ask, and says what to change. On a PC with no classic Outlook, or with that switch on, email goes
through **Outlook on the web** instead, as on a Mac: say "check my email" and sign in once in the
window he opens, with a school, work or personal account. That needs Chrome or Edge, and Outlook on
the web in English. Your calendar still needs classic Outlook. Typing goes into whichever window is in front, so click where you want the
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

## Talk to a spreadsheet

In desktop Excel on Windows or Mac, put the cursor inside a plain table with one row of unique headings. Try “which month did I spend most?”,
“add a column with the average”, “make a chart of this” and “undo that”. Keep Excel in front. Either Claude or ChatGPT
gets the headings, up to four sample rows with free text masked, row count and column totals. Jarvis checks the proposed formula against his own
list of functions and works it out on all the rows here. No macros or arbitrary commands.

He asks before editing. He can add a formula column, sort, filter, total, make the header bold, format, chart, fix unambiguous dates or remove
identical rows. Sorting and deduplication move plain values within the table, leaving the layout and neighbouring cells in place.
For “all sheets” each sheet needs one table with matching headings. Protected sheets stay untouched. Use a writable workbook
with AutoSave off. He never saves. The undo copy lasts in memory while Jarvis is running. Return to the same workbook and sheet
to undo. He checks for later edits first.

### Sorting without moving totals

Try “sort this by price in Excel”, “what’s the highest price?” or “how many rows are there in Excel?”.
Jarvis leaves summary rows in place and counts, calculates and charts just the data. He recognises Excel table totals,
SUM, SUBTOTAL, AVERAGE and COUNT over other rows, and total labels in English, Arabic, French, Spanish, German, Italian
and Portuguese. A total can be above the data or across a blank line. If a customer might be called Total, or the last
number just happens to add up, he asks about that row first. Answering that question never approves an edit.

He can answer across subtotals. Choose a single group to make changes when there are gaps or subtotals in the middle.
Show hidden rows and clear filters before moving rows. He leaves comments and hand colours alone. Use a plain range to
add a column, total or filter to a structured Excel table. He checks totals after recalculation and rolls back an
unexpected change. Removing duplicates can change a formula total, and filtering can change a SUBTOTAL. A typed total
stays as written. Turn off `actions.spreadsheet` in config.yaml to disable these requests.

### Excel on a Mac

Use Microsoft Excel with a local workbook you have already saved. Keep it in front with one sheet tab selected
and AutoSave off. Finish editing any cell first. Jarvis leaves Numbers alone. On first use macOS asks whether
Terminal may control Excel. If permission was denied, open **System Settings → Privacy & Security → Automation**,
expand **Terminal**, enable **Microsoft Excel** and restart Jarvis.

Try these checks with a spare workbook on a real Mac.

1. Make a table with Item and Price headings, three prices of 8, 3 and 2, and a SUM row of 13. Save it locally.
   Open another workbook. Bring the first back to the front and select a price.
2. Ask “how much is that in total?” and “sort this by price”. Decline once, then repeat and agree.
   Check that the result is 13, the SUM stays at the bottom, and “undo that” restores the original order.
3. Say “add a column with the average”. Check the formulas in your Excel language and that they stop above
   the total. Try “make the header bold”, type a new heading, then undo. The new words should remain.
4. Test filtering, a chart and removing duplicate rows, undoing each in turn. Repeat with a blank line above
   the total, a built-in table total, and 5,000 rows. Include a text cell starting with an equals sign.
5. Switch workbooks before agreeing. Also try a protected sheet, editing a cell, a comment, coloured rows,
   hidden rows and an existing filter. Check that unsafe edits stop. Try a customer called Total and check that
   deciding whether the row is data still leaves the edit waiting for approval.
6. Change a sorted value by hand and try undo again. A conflicting change should stop undo. A change outside
   the affected range should survive. Repeat the voice requests with each model signed in on its own.

Jarvis keeps a copy in memory before writing. “Undo that” checks the workbook, sheet and affected cells or
formatting and restores just that change. It works without Excel’s own undo history. If Excel stops responding
during an edit, check the result before saving.

## Put a table from a picture in Excel

Select a photo or PDF in its folder, show the table on screen, or include a still photo with your request on your paired phone.
Say “Put this table in Excel” or “Make this table a spreadsheet”. To read the screen even with a file selected, say
“Put the table on my screen in Excel”. Jarvis makes a new Table.xlsx in Documents → Made for you (or your `making.folder`).
“Save this table as CSV” makes a separate file. Existing files stay untouched.

Jarvis reads selectable PDF text and drawn lines directly. For scans and pictures he uses the computer's Windows or Mac
text reader. No picture or cell goes to a model. Keep the language of the picture installed on the computer.
He straightens tilted photos, uses the positions of the words when there are no borders, and reads Arabic tables
from right to left. For one table across pages, select the pages in order. Repeating the column headings helps.
If he finds two tables, say “the first one” or “the second one” when he asks.

Yellow cells need checking. Unreadable cells stay blank. Jarvis checks printed totals against the readings and gives
the cell addresses of any that don't add up. He keeps long identifiers and phone numbers as text. An ambiguous
date or decimal stays as written unless the rest of the table settles it. Review the result against the original,
especially for faint lines, handwriting or strong perspective. CSV cannot keep colours, merged headings or Excel
cell types. Text that could run as a formula gets a protective apostrophe in CSV.

For an open workbook say “Put this table in Excel at the active cell”. Bring Windows desktop Excel to the front
when asked. Select the first cell on a writable sheet with AutoSave off. Jarvis tells you the range and waits
for your yes. He only fills visible blank cells with General format and no fill, up to 5,000 cells. He leaves
saving to you. Say “undo that” on the same sheet before making other edits. The undo copy lasts for this session.

Switch this off under `table_from_picture` in `config.yaml`. The file reader accepts up to 20 pages per PDF and
50 MB per file. Ask for lab readings, bank statements and bills as usual.

## Printing files and web pages

> “Print this.” “Print this twice, double-sided.” “Print pages 2 to 5 in black and white.” “Print my chemistry IA.”

Open a saved file, select it in Explorer or Finder, or name it. If several files match, say their number when Jarvis asks.
“Print this web page” makes a clean PDF from the text the browser can read, without visiting the site again. Save a PDF
yourself if you need the original page layout, pictures or a page he can't read in full.

- Ask for “three copies”, “double-sided, short edge” (long edge by default), “landscape”, “two to a sheet” or “on Study Laser”.
  Jarvis checks the printer's reported status and settings first. He stops if he can't verify a requested option or page range.
  Copies start on separate sheets. “Print this twice, double-sided” uses six sheets for a five-page file.
- He tells you the printer, sheets and copies. Over ten sheets, an unfamiliar printer or something that looks private on
  a possibly shared printer requires a yes. Under `printing` in `config.yaml`, list exact names in `home` for your own
  printers and `shared` for shared ones. He treats even the default as possibly shared unless you list it at home.
  The privacy check uses names and readable text. It can miss sensitive material, especially in scans or photos.
- Ask at the unlocked computer. He uses a snapshot of the saved file, checks it again before submission and never retries
  a missing receipt. To prevent repeats, he blocks the same content and settings for two minutes, even if you change
  printers. After a missing receipt, check the queue before asking again. A receipt confirms acceptance. He checks briefly for
  problems like running out of paper. Say **“cancel that”** right away or **“cancel my print job”** to stop only his last
  job if it's still in the queue. He can't take back sheets that already came out.
- PDFs and pictures use the built-in file converters. For Word, Excel or PowerPoint you need the corresponding app
  (on Mac, Pages, Numbers or Keynote can also export a PDF). Text files and web pages use Chrome or Edge.
  Windows draws the PDF into one print job. Mac uses the system print queue. Virtual printers are never picked automatically.
  Name Microsoft Print to PDF on Windows to save a new PDF in Downloads. Interactive destinations like Fax and OneNote
  need their own app. Jarvis keeps the duplicate check and last job ID in memory only. Your system's queue may keep jobs.
- “Print my paper” still prints [your newspaper](day.md#your-newspaper). “My printer won't work” starts troubleshooting.

## The same thing for less

| Say | What happens |
|---|---|
| "Find me this cheaper", with the shop's page open | He looks for shops that deliver to your country, and says which costs least with delivery and import tax |
| "Where can I buy a Kindle Paperwhite the cheapest?", "Find me a better price for the PS5 Pro in Dubai" | The same, for something you name, and for another country if you say one |
| "Is this discount real?", "Is this a good price?" | Whether the thing usually costs that anyway |
| "Open the deal", "Open the comparison" | The page of the best one, or the whole list: price, delivery and tax at each shop, and what isn't certain |
| "How's the deal hunt going?", "Cancel the deal hunt" | How far he is, or stops it |

- **He never buys.** He signs in nowhere and puts nothing in a basket. The rest is yours to do.
- **He says what he doesn't know.** A delivery cost he couldn't find is never counted as free, and a price in other money is given as "about".
  He opens the pages of the cheapest few himself to check their prices, and says so when a shop doesn't let him.
- **A discount looks fake** when other shops, or its own price history, have it at about the "reduced" price anyway. With too little to compare, he says he can't tell.
- A price far below everybody else's is left out of the running and marked in the list.
- Claude does the looking on your Claude plan, for at most 8 minutes. It is given the name of the thing, the shop's address without anything after the "?", and your country.
- Prices change, so check the total at the shop. Lists are kept in `workspace/deals`. Settings are under `deals:` in `config.yaml`.

## Setting up your PC

"Study mode" opens Toddle and a vault side by side, with quiet music. "Study mode for physics for 45 minutes" picks
the physics vault and times the session too; with no subject he picks the one with work due next. "Study mode off"
pauses the music he started and puts your windows back.

### Finding something you had open

| Say | What happens |
|---|---|
| "What was that site I saw on Tuesday?" | He names it, and "yes" opens it. If several fit, they are on his screen: "the second one" |
| "Find the article I was reading last week about coral", "where did I read about sourdough?" | Found by any words you remember |
| "Open the page about moles I had open on Monday" | Opens it at once |
| "It was about bread", "it was in the morning", "not that one" | Looks again |
| "Copy the link" | Puts its address on your clipboard |
| "Forget that page", "forget what I had open" | Drops one, or all of it |

- **Where from:** the same looks as for "where was I?", so web pages from Chrome, Edge and Brave, files, notes and folders. Something that was
  in front for only a few seconds can be missed.
- **Privacy:** names, addresses and times stay on this computer for a month, in `workspace/.jarvis_had_open.json`. Private windows, sign-in and
  payment pages, games, mail and chat pages are never kept. If your words aren't in any name ("that thing about old water pipes"),
  ChatGPT or Claude is shown the names and sites of what you had open then, without addresses, and picks. That happens only when you ask.
- `whats_open: history_days` in `config.yaml` sets how long he keeps it. 0 turns it off.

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

He reads Toddle through it, so say "sign in to Toddle" once. It has to be a student's account: in the Diploma, the Middle Years or another programme your school uses there. With a parent's or teacher's account he says that he can't read it. The one thing he changes there is to hand in your work, after a yes each time (below); he never posts or takes anything back. The first look takes some seconds; answers are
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

### Do the rest of a list

Put a folder, an Excel table or a list of named controls in front. Say **“Watch me do two of these”**, do two,
then say **“Do the rest”**. For example, rename two files from `raw-01.png` and `raw-02.png` to `01.png` and `02.png`.
Jarvis tries the rule on your examples first. If it misses, he asks to watch a third. He shows the next three changes first, then the rest
of the list on the same private card. With no card he reads them out before asking for approval. After a PC setup, “do the rest” keeps its setup meaning for ten minutes.

- **Files** come first. He can rename, move into an existing subfolder, copy, or put files in the bin.
  He skips occupied names and changed files. Without watching, he can check matching pairs of originals and copies
  in the folder. Copies need to be on the same drive as his workspace for undo. For a rename he needs to see the old names first.
- **Excel on Windows** uses the open workbook. Select a cell in a plain table with headings, turn AutoSave off and
  leave the workbook in front. He can fill a column from other columns, change text or dates, add or multiply.
  Two filled examples can be enough without watching. He leaves saving to you.
- **Screen jobs** need a list of distinct accessible names and one click per example. He warns you before starting
  because he can't undo clicks. Sending, buying, submitting and ticking a checkbox need a separate yes each time.
  He skips delete buttons. Review and approve the list on the unlocked computer with screen sharing off.
- **Stop and resume.** Say “Hey Jarvis” while he works, then “do the rest” to review the remaining items.
  He shows a count and lists anything left out. **“Undo that”** takes back the latest file or Excel run, including
  work before a stop. Your examples stay. A copy he made moves to `undone` in his workspace.
- **Privacy.** The model under `shown:` (Claude or ChatGPT) gets the list and examples, including names, cell
  values or visible labels. Screen work also uses screenshots. Only the latest approved list, progress and undo
  details stay in `workspace/.jarvis_the_rest.json`. Remove them under “What you know about me” or turn off the
  feature with `the_rest: enabled: false`. The usual watching and screen settings must be on.

## Swap tricks with friends

Teach your Jarvis a job once, and a friend's can do it too. A trick is a job you showed him with "watch me", or a pipeline that only opens apps
and sites or works the sound, music, lights and windows.

| Say | What happens |
|---|---|
| "Share my CAS hours trick", "Share what I just showed you" | Puts it in your Downloads as a small file, and shows you everything that is in it. Send it any way you like |
| "Send my CAS hours trick to Omar", "Teach Omar's Jarvis how to log my CAS hours" | Shows you everything that is in it, and once you say yes sends it straight to Omar's Jarvis, if the two are [connected](messages.md#asking-a-friends-jarvis). Otherwise it offers WhatsApp |
| "Add the trick I downloaded", "Add the trick Omar sent me" | Shows you what it does, step by step, and adds it once you say yes. One that Omar's Jarvis sent he brings up by himself, at a good moment |
| "Log my CAS hours with two hours of padel" | Does a friend's trick, with what you said where it had a blank |
| "What tricks do you know?", "Forget the CAS hours trick" | Lists them, or drops one |

- **What goes out:** the steps, never what you typed unless it is only everyday words. Names he knows, numbers, files and the part of a web address that is
  yours become a blank, such as "the hours", which your friend fills in by saying it. Your ChatGPT or Claude finds those, then Jarvis checks it himself. He can't
  know every private thing, so look at what he shows you before you send it.
- **What can't come in:** a trick only holds steps from a short list, with the names of buttons and boxes, so it can't tell your Jarvis anything else. One that types an
  address, presses Pay, Install, Allow or Share, or opens a terminal or the computer's settings is refused whole.
- **When a friend's trick runs,** he stays in its programs, and asks you before he opens or types anything that is neither in it nor in what you said. He also asks
  before each step that sends, submits or deletes, presses Enter, or presses something he has no word for, even with "always allow" on.

A trick made on a computer in another language may not find its buttons on yours. He then stops and tells you, and you can show him your way with "watch me".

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

### What changed on your PC

Say **"My PC was fine yesterday"**, **"What changed on my PC this week?"**, **"Did Windows update last night?"** or
**"What was installed since Monday?"** He names the changes most likely to be felt first, and puts the whole list on the
display: Windows updates, drivers, programs, Steam games, what starts by itself, and settings such as the power plan, the
screen's refresh rate and a proxy. Being first on the list is a reason to look there, not proof.

He can put some of it back, one at a time and only after a yes: a program that now starts with the PC, the power plan, the
screen's mode, and a proxy that was switched on. "Undo that" turns it round again. **"Stop Discord starting with my PC"**
does it at once. He never uninstalls anything. For programs, drivers and Windows updates he offers to open the page where you can.

He looks at how things are a few minutes after he starts and every six hours, but not during a game. For the days before
his first look he only knows what Windows dated itself: updates, installs, drivers and Steam games, not settings or what
was switched on at startup. On a Mac he lists apps, updates and background items, and puts nothing back. Names and versions
are kept for two months in `workspace/.jarvis_pc_changes.json`, and can be deleted on the page of what he knows. No model is
asked for it. `what_changed: enabled: false` in config.yaml switches it off.

## Fixing your PC

"My printer won't work", "I have no sound", "nobody can hear me", "my wifi keeps dropping", "my mouse isn't working", "my second monitor isn't
showing up", "the taskbar is frozen", "Spotify won't open", or just "fix my PC". Jarvis looks for the cause, names the likeliest one and offers
the one thing that puts it right. Then he asks whether it works. If it doesn't, he goes on to the next cause.

- **What he looks at:** printers and what is waiting to print, sound, the microphone, the camera, Bluetooth, Wi-Fi and the internet, screens,
  things plugged in, the taskbar and desktop, an app that hangs or crashes, Windows Update and the clock.
- **Nothing changes without your yes**, to that one thing. He says first what you would lose, such as unsaved work in an app he closes by force.
  Some repairs need Windows' own permission, so press Yes on the screen when it asks. If things changed since he looked, he leaves them alone.
- **What only you can do** (paper, a cable, a switch) he tells you, one thing at a time. Say "I've done that", "still not working" or "what else can we try?".
- **"Undo that"** puts back the usual printer, where the sound goes, a mute or a proxy he changed.
- **What he never does:** delete your files, install anything, or touch your accounts, antivirus or firewall.
- **When he runs out of causes,** he offers to think harder. That is one Claude or ChatGPT call, with what you said and in general words what he found and tried.
  It gives advice to try by hand, and can't do anything to your PC.
- **On a Mac** he can do less: printers, sound, Wi-Fi, stuck apps and the Dock. For the rest he looks and tells you what to do.
- From your phone he looks and advises. Repairs that need someone at the PC wait until you're there.

Settings are under `fix_pc:` in `config.yaml`.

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

**Clip breakdowns.** After a match, "break down my last clip", "what did I do wrong in that clip?" or, for any video of a game
you've selected in a folder, "break down this video". It takes a few minutes. Then "take me through it", and he plays it on his
screen, stops at the moments that mattered (each marked under the clip as well played, a mistake, a missed chance or a turning
point), closes in on what he means and says what to do instead. "Next moment", "that again in slow motion", "show me the
mistakes" and "show me the breakdown" work too, and you can ask about what he said. He sees still pictures from the clip, not the
video, so take a close call with a pinch of salt. The pictures go to Claude or ChatGPT; the video and its sound don't leave the
computer. He only looks at saved files: nothing runs while a game is on, and a breakdown that is under way waits until it's over.
Of clips longer than ten minutes he takes the last ten. By himself he only picks clips he made or that NVIDIA's app keeps in
a folder of their game's name, so that a private video never goes along by mistake. For others (OBS, Xbox, a Mac) set `folder:`
under `replays:` in config.yaml, or select the file: he asks before he sends pictures from one that doesn't look like a clip.

### Mods for your games

- **"Add Sodium to Minecraft"**, "add the MoreCompany mod to Lethal Company", or open a mod's page and say **"add this mod to my game"**. He finds it, says whose it is, how many people have it, how new it is and
  what comes with it, and asks. Then he copies your saves, looks the mod over and puts it in, with whatever it needs.
- **"Take that mod out"**, "remove Sodium from Minecraft", "remove all mods from Lethal Company", or "undo that". The game is then as it was: what only that mod needed goes too, and a file it replaced comes back. He only takes out what he put in.
- "What mods do I have?" lists those. **"Put my Minecraft worlds back from before the mods"** puts back a copy of your saves, and keeps a copy of how they were until then.
- **Which games:** Minecraft: Java Edition (with its own launcher he also puts in Fabric, which loads mods. Forge and NeoForge you install yourself), and on Windows the many Steam and Epic games on
  [Thunderstore](https://thunderstore.io) whose mods BepInEx loads. For Stardew Valley with SMAPI, and for single-player games that only need a `.pak` file, download the mod and say "add the mod I just downloaded to Stardew Valley".
- **Where from:** [Modrinth](https://modrinth.com) and Thunderstore, or a file you downloaded yourself from there, Nexus or CurseForge within the last hour. Nothing else, whoever recommends it.
- **A mod is a stranger's program, and nobody can promise that one is safe.** What he does about it: he takes a version that has been out for a week if there is one, as stolen accounts are found out within days. He compares the file with what Modrinth says it
  should be, has Windows Defender look at it, and refuses one with a program to start in it or files that lead out of the game's folder. The yes has to be yours, at this computer: "always allow" doesn't cover it.
- **Never into a game with an anti-cheat**, or one played against others online that isn't known for its mods: a ban can't be undone. He doesn't help with cheats or copied games either.
- The game has to be closed. If you use r2modman or the Thunderstore app for a game already, he leaves it to them.

What he put in is kept in `workspace/.jarvis_mods.json`, and the copies of your saves (the first and the four newest of each game) in `workspace/mods`. `mods: enabled: false` in `config.yaml` turns it off.

### Screen recordings on a Mac

Say "record this window with my voice", "record just this part of the screen" or "record my screen for a minute".
Bring the window to the front first. Jarvis sticks to that window even if you cover it. For an area, drag on the main
screen or press Esc to cancel. A whole-screen take uses the main screen. He says what he'll record, then counts down.
The red sign shows the time and sound choice. Click Stop or say "stop recording". You can also say "pause", "carry on"
and "how long have you been recording?" The limit is two hours including pauses unless you ask for longer.

Recordings start silent. Ask for "with my voice" to use the microphone Jarvis already listens to. On macOS 13 or later,
try "record my screen with Mac sound" or "record this window with my voice and Mac sound". Mac sound can include other
apps and calls. Get everyone's permission first. Protected content may be blank or silent. A muted microphone or missing
permission stops a requested voice take. In System Settings under Privacy & Security, check Accessibility, Screen Recording
(or Screen & System Audio Recording) and Microphone for Terminal. Restart Terminal after changes. Jarvis.app needs none of
these for recording. Python loads Apple’s recording frameworks through the existing PyObjC installation.

Keep private information out of view. Jarvis leaves out his own windows and Notification Center where macOS allows it,
and stops on recognised password prompts, a lost Stop sign, lock, sleep or low disk space. He can't recognise every
password page or third-party banner. Only ask at this Mac. Disable starts with `screen_recording.enabled` in `config.yaml`.

The MP4 goes to Movies. Say "show me" after saving or "cut the first ten seconds" for an edited copy. He asks before
sharing or moving the recording to Trash. If Jarvis crashes, look in Movies for the last complete fragments of the
recording. A crash before the first fragment is written may leave nothing playable.

"What song is this?" works any time, for Spotify, YouTube in a browser and most other players on the PC.

## Making a game run smoother

Say **"make this game run smoother"** while you play, somewhere busy. Jarvis watches 20 seconds of it, says how many frames a second it
runs at and how low it drops, and names what he would change. A yes does it. Then go back to the same place and say **"measure it
again"**: a card shows the frame rate before and after, and he says so if it made no difference. **"Even smoother"** goes a step
further, **"what's my frame rate?"** only measures, and **"put my game settings back"** or "undo that" takes it all back.

What he can change, on Windows only:

| Where | What |
|---|---|
| Windows, for any game | A monitor running slower than it can, Game Mode switched off, the Power saver plan, a laptop's game on the slower of its two graphics cards |
| The game's own settings | For most games made with Unreal Engine (Ready or Not, Satisfactory, Subnautica 2 and many more): shadows, lighting, reflections, effects and the like, one or two steps, never to the lowest. A frame limit below what your monitor shows is raised |
| Any other game | Nothing in the game. He shows what to set in its own menu, best first, for your graphics card |

- He goes by what holds the game back. When it's the graphics card he lowers what costs that most, when it's the processor he lowers
  what costs *that*, and when it's only a frame limit he leaves the picture alone.
- A game writes over its settings when it closes, so he waits until you have closed it, then changes them. He never closes it himself.
- **Anti-cheat.** In a game with one (Fortnite, Valorant, Rainbow Six Siege and the like) he never touches the game's files, and measures only
  if you say "measure it anyway" for that game, at your own risk.
- **The first time**, Windows has to let your account read frame rates, as it does for the counter in its own Game Bar. He asks, Windows
  asks you once, and it counts from your next sign-in. "Without measuring" goes ahead by your graphics card alone.
- Frame rates are read with Intel's free [PresentMon](https://github.com/GameTechDev/PresentMon), downloaded once and checked. It reads Windows' own
  record of each frame, puts nothing into the game and draws nothing over it. What it reads stays on your computer.

What he changed is kept in `workspace/.jarvis_game_tuner.json`, so that it can be put back. `game_tuner: enabled: false` in `config.yaml`
turns it off.

## Hum a track

Say “I want to hum something”, wait for the prompt, then hum, sing la-la or whistle one melody.
Pause for two seconds to finish, or say “stop”. He listens for up to 45 seconds. You can also say “turn this audio file into a track”
with a file selected, or “turn the hum in Rainy Day.wav into a song”. He finds the notes and makes a stereo track
with piano, bass and drums on this computer. The microphone recording is discarded.

Say “play my hummed track”. While it is the topic, try “a lot faster”, “at 90 beats a minute”, “higher”, “make it sadder”,
“add strings”, “guitar louder”, “no drums”, “just the piano”, “make it lofi”, “longer” or “undo that”.
The styles are calm, lofi, rock and dance. “Start again” takes a fresh hum. “Save it as Rainy Day” names the WAV and
“where is it?” gives its location. Later, “edit my hummed track” returns to the most recently saved tune, or say “edit my hummed track called Rainy Day”.
The WAV and score are in `workspace/Hum tracks`. Delete a track and its notes from “show me what you know about me”.
The setting is `hum_it.enabled` in `config.yaml`.

**Highlight reels.** "Make my highlight reel" cuts the best of this week's clips into one video of about 45 seconds, with each big
moment landing on the beat. Say more if you like: "make a one minute highlight reel of my Rocket League clips from last week with
heavy music". It takes a few minutes, in the background and never while a game is on. Then "show me my highlight reel", "make it
shorter", "different music", "leave out the second one", "without the game sound" or "send it to Omar on WhatsApp" (after your
yes; on Discord you press Enter). It is never sent by itself. For one every week, say "every Sunday at 6, make my highlight reel".
He finds the moments by where the sound jumps and the picture moves, and by what he said in a breakdown if he made one, so he can
miss a quiet one. The music is a new tune each time that he makes up on your computer, with no recording in it, so sharing it
needs nobody's permission. For a song of your own, select its file and say "make my highlight reel with this song", or put it in
your Music folder and name it. Spotify's songs can't be used, and apps may mute a well-known song. Friends' voices in a clip are
in the reel too, unless you leave the game's sound out. Your clips are only read, never changed. Change it under `reels:`.

**Screen recordings.** On Windows 10 (2004 or later) or 11, say "record my screen for a minute" for the monitor under
the pointer, "record this window" or "record Chrome". Add "with my voice" for the microphone. Otherwise it's silent.
After the countdown, say "pause", "carry on", "how long have you been recording?" or "stop recording", or click either
red sign. Ten minutes is the limit, including pauses. A covered window keeps recording. Minimising or closing it,
locking the PC or focusing a recognised password field stops it. Only ask at the PC, and keep private details out of
view. The MP4 goes to Videos. Try "show me", "send that to Omar on WhatsApp" or "delete that recording". He asks
before sharing or recycling it. On Discord you press Enter. "Undo that" restores it from the Recycle Bin.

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
says that he heard nothing. It needs Windows 10 version 2004 or later or [macOS 14.2 or later](install.md#sound-and-screen-recording-on-a-mac).

## Your screen, a while ago

Say **“keep my screen”** or switch it on under Settings → Privacy. It starts off. Jarvis explains what he will keep, and **Keeping your screen**
appears at the top of his display. Click that sign to stop and clear the pictures. On a Mac the switch starts off every time Jarvis opens.
Windows remembers how you left it.

| Say | What happens |
| --- | --- |
| “Show me my screen 10 minutes ago”, “what was on my screen at 3:15?”, “rewind my screen” | A picture with a slider for the rest of the hour |
| “Earlier”, “a minute later”, “at 3:10” | Another time, while the picture is up |
| “What was that number I saw earlier?” | Reads a possible number aloud and shows the picture so you can check it |
| “Search my screen rewind for meadow”, “find meadow on my screen earlier” | Shows the most recent picture where he can read those words |
| “Forget the last ten minutes”, “forget my screen pictures” | Asks before clearing those pictures. Rewind continues |
| “Stop keeping my screen” | Stops immediately and clears everything |
| “Save that picture” on Windows | Saves that one copy in Pictures under Screen rewind. Mac rewind cannot save a copy |

**On a Mac**, allow Screen Recording for Terminal when macOS asks. If you said no, go to System Settings → Privacy & Security →
Screen & System Audio Recording (called Screen Recording on some versions), enable Terminal, quit Terminal and reopen Jarvis.
macOS may ask again every month. Jarvis needs Accessibility for Terminal to check password fields. Browser checks may also need
Automation access to that browser. If he can't check, he skips the picture.

**What stays here.** Up to one hour of pictures stays in memory. Closing Jarvis or switching rewind off clears them. A Mac lock,
switching away from the local session or a minute asleep clears them too. Ask about a time during sleep and he explains the gap.
You can also clear pictures from the page of what he knows about you. Neither your phone nor your other computer can ask to see them.
Only a search starts the computer's own text reader (Apple Vision on Mac). It reads newest first, keeps no transcript or index and
sends no picture to ChatGPT or Claude. A reader can mistake digits or find a different number, so check the picture.

**What he leaves out.** Say “I'm sharing my screen” before starting a call or stream and “I'm done sharing” afterwards. Jarvis uses
his sharing mode because he can't detect every app that broadcasts a screen. “Off the record” pauses screen rewind too,
until “back on the record”. Pausing learning or tracking of open windows also pauses rewind. He skips games, idle time, his own
window, terminals, password managers, Keychain, secure input, password fields, private windows and sign-in or payment pages.
Add names, titles or parts of addresses to `rewind.leave_out` in `config.yaml`. One match on that monitor cancels the whole sample.
A password typed in plain text in an ordinary document can still be pictured.

The Mac looks about every six seconds, Windows every ten. Brief changes can be missed. The Mac uses the current Space on the
monitor containing most of the front window, including full-screen apps. It checks before and after capture and includes only
recognised windows, without the desktop or menu bar. Examples include TextEdit, Preview, Notes and Word. Chrome, Edge, Brave
and Vivaldi need a uniquely identifiable normal window and a readable page address. Safari, Firefox, unknown apps and ambiguous
windows cause a gap. A window behind another can count too. On battery at 20% or below the Mac pauses capture.

### Measuring screen rewind

Mac samples fit in 1440 × 1000 pixels, including on Retina displays. Only changed pictures are kept as JPEGs. At 40 MiB of JPEGs
he thins out older pictures first. Run `python tests/measure_rewind.py` to repeat the in-memory test with two generated 1440 × 900
screens. On Linux with Python 3.13, 600 samples represented one hour. CPU is process CPU time divided by 3,600 seconds, as a
percentage of one core. Memory is peak resident memory of the whole test process, including Python and the generated inputs.

| Simulated hour | Pictures left | CPU seconds | One core | Peak memory |
| --- | ---: | ---: | ---: | ---: |
| Same picture every time | 1 | 3.24 | 0.090% | 66.1 MB |
| Alternating noisy pictures | 48 | 8.51 | 0.236% | 126.0 MB |

This covers pixel conversion, change detection, compression and expiry. It excludes macOS window checks, capture, the HUD and
on-demand searches. To measure on a Mac, open Activity Monitor and find the Python process running Jarvis. Record Memory and
CPU Time for ten minutes with rewind off, then repeat with it on, doing the same scrolling and window changes. Keep other jobs
idle. Divide the extra CPU seconds by 600 and multiply by 100. The target is below 1% (under six extra seconds) and under 150 MB
of extra memory. Check memory again after an hour, then lock and unlock, try a minute asleep and confirm old pictures are gone.
Repeat with an external monitor and a full-screen app. Measure a text search separately.

## While you share your screen

Say "I'm sharing my screen" before a call, a class or a stream, and he keeps your private things off it until you tell him you've stopped.

| Say | What happens |
| --- | --- |
| "I'm sharing my screen", "I'm about to share my screen" | Notifications go off, private windows are minimised, and his own screen shows nothing of yours |
| "What can they see?" | What is hidden, and what he can't hide |
| "Tell me anyway" | Says aloud an answer he had kept back |
| "They can't hear you" | He answers aloud as usual. The screen stays covered |
| "I'm done sharing" | Your windows and notifications are back, and he says how many things came up |

**What is put away**: WhatsApp, Discord, Telegram and other chats, mail, calendars, sticky notes, password managers, private browser windows, and browser windows
that show webmail, a chat, a bank or a sign-in page. One that opens later goes too. Bring one back and he leaves it alone. Teams, Zoom and Meet stay, as you may be sharing
through them. Add words to `screen_share: hide` or `leave` in `config.yaml` to change this.

**What he says**: people on a call can hear him. So news of his own waits until you've stopped, timers say only that time is up, and an answer that may have something
private in it, such as a name you didn't say yourself, is kept back until you say "tell me anyway". That can be an ordinary answer too: when he can't tell, he asks.
What he kept back is there when you ask "what did I miss?" afterwards.

**What he can't hide**: the names on your browser's tabs and bookmarks, your taskbar, the files on your desktop, whatever is inside a window you leave open, and pop-ups that
apps such as Steam and Discord draw themselves. A new private window shows for about a second before it goes. He can't see into Firefox or Safari, so check those
yourself. If you've given an app priority in Do Not Disturb, it may still get through. He tells you when that applies, and his screen lists it for as long as you share.

**On a Mac** Jarvis uses the two [Focus shortcuts](install.md#apple-apps-on-the-mac) once you've approved both. Otherwise turn on Do Not Disturb in Control Centre under Focus.

It lasts until you say you're done, even if he is restarted.

## Holding your place

Say **"hold my place"** or **"I'm switching to gaming"** to minimise your windows. You can name a saved layout or mode
to open next, as in "hold my place, I'm switching to homework". Game detection works as usual. "What are you holding?"
names the windows. "Bring it all back", "I'm back" or "back to work" restores their positions and the window in front.
Windows that were already minimised stay that way. Anything opened in between stays open.

The held place survives a restart in `workspace/.jarvis_held_place.json`. Jarvis can reopen a file, folder, note or page
he could identify. He tells you if something couldn't come back. Only the window is put away. If Word reports changes or
a document title marks them, he tells you so you can save before restarting. Private windows, sensitive pages and pages he
can't verify are put away and brought back too, but nothing about them is written down, so after a restart they are gone. A second hold keeps the first. "Forget my place" drops it.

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

## Cleaning up browser tabs

Say **“clean up my tabs”**, **“sort out my tabs”** or **“I have too many tabs”**. The card groups ordinary tabs by site and title and shows each proposed close by browser, window and position. Start with repeats, or say **“save and close the rest”** for a new plan. **“Leave the shopping ones”**, **“only the repeats”** and **“no”** work while the question is open.

A yes saves the listed addresses locally before closing anything. On Windows he asks separately before briefly selecting background tabs to read their addresses, and puts the selected tab back. He keeps each window's selected tab, pinned or audible tabs, likely drafts, forms, calls and checkouts, and anything he can't check. He leaves Safari out because it doesn't reliably identify private windows. A browser that doesn't report pin or sound status can still contribute to the list.

**“What tabs did you save?”** shows the latest list. **“Open my saved tabs”** reopens it. **“Open the shopping tabs from yesterday”** uses the latest matching list from that day. **“Bring those tabs back”** or **“undo that”** reopens the tabs he actually closed in his last cleanup this session. **“Delete that list”** follows saving, showing or opening a list. Older lists can be deleted under **Saved tab lists** on the page of what he knows. The file is `workspace/.jarvis_tab_lists.json`, and the switch is `tab_cleaner.enabled` in `config.yaml`.

## Guarding your PC

Say **"Guard my PC"** before you walk away. Once nobody has touched it for ten seconds, he watches. If someone then uses the mouse or the
keyboard, he fills the screen, asks who they are and takes a photo with the webcam. If they don't answer as you within twenty seconds, he locks
the PC and alerts your phone, if it takes his alerts.

- **To call him off**, just talk to him, type your PIN, ask him from your phone, or sign in to Windows as usual. Signing in always works, and he locks the
  PC once at most each time he guards, so you can't be locked out.
- **Your voice** counts once he knows it, which takes about ten requests. It is checked more strictly here than elsewhere, but a good recording of you could still pass.
- **A PIN** is worth having if there's no microphone: say "set a guard PIN" and type four to eight digits on his screen. Only a scrambled form is kept.
  After three wrong ones he locks the PC and takes none for five minutes. If you forget it, sign in to Windows and set a new one.
- **No webcam?** Then there's no photo, and the rest is the same.
- **"Who touched my PC?"** shows the last photo, on your phone too if you ask there. All of them are on the page of what he keeps about you, each with a delete button.
  They stay on this PC and go after thirty days. If you were the one, no photo is kept.

While he guards, he takes no requests from anyone else, spoken or typed. Your Windows account needs a password or a PIN of its own, or
the lock keeps nobody out. In some places you have to tell people that a camera may photograph them. Change it under `guard` in `config.yaml`.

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
