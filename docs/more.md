# More

What has no page of its own yet.

[All pages](README.md)

## Off the record

Say **“Off the record”** and wait for the sign on his display, your phone page or the lock-screen card. Say
**“Back on the record”** to finish. He also comes back after an hour and tells you. Asking again during
the hour doesn't extend it. Restarting always puts him on the record. He keeps no switch on disk, so he
says this at every start by default (`off_record.announce_start` in `config.yaml`).

Ask a question, look something up, set a timer or reminder, or say “mute yourself”. Each private question
stands alone. The reply goes to the live screen or phone that asked. Private replies stay out of history,
search, learning and the other computer. This is separate from guest mode and from muting the microphone.
Anyone looking at the screen or listening to the answer can still hear or see it.

* ChatGPT or Claude still gets questions he passes on. He asks for no retention and uses temporary sessions.
  Service and account settings still apply. Web searches can reach sites. A sent message stays sent.
* He saves timers and reminders on this computer with their due time, kind and label. Leave him running
  there to hear them. He keeps no undo details for private requests. For an immediate “Undo that”,
  a newly set reminder or timer can still identify its own request until it changes, fires or Jarvis restarts.
  There is no private redo.
* A literal WhatsApp message still needs your yes. He declines work that needs a saved draft, file,
  screen control or another tool he can't use privately. Jobs already under way continue. A new long
  job needs notes. He asks first, either to keep that job's notes or to go back on the record and ask again.
* The phone checks the current status before saving a typed request. If it can't check, the text stays in
  the box. A private request needs a live connection.

To take back a recorded exchange, say **“Don't remember this”** or **“Forget what I just said”**.
For a stretch of time, say **“Forget the last ten minutes”**. He counts the available requests and answers
and waits for your yes. Saying no or moving on leaves them alone. Forgetting removes the conversation
and the memories he can trace to it, including lines he added to his memory file. It leaves reminders,
your documents, spoken notes and messages in place. It can't recall something already delivered or erase
someone else's copy. With the debug log off he can only find exchanges still in the conversation.

See [where the words can go](off-the-record.md) for the storage inventory, limits and device checks.

## Mac Contacts

Ask **“What's Omar's number?”**, **“What's Sara's email?”** or **“When is Dad's birthday?”** on your Mac.
Jarvis looks up just that field himself, without ChatGPT or Claude. He understands nicknames and phonetic names
on the same card. A birthday he already knows from your notes or calendar comes first. If two people match,
answer with a family name or company. He shows the answer briefly and reads phone numbers digit by digit in groups. Birthdays are just the day and month.

- The first lookup can bring up a macOS permission request. Starting Jarvis doesn't open Contacts.
  If you say no, he stops trying. To allow access later, open **System Settings → Privacy & Security → Contacts**,
  switch on Terminal and restart Jarvis. On Macs without the Python Contacts bindings, he uses AppleScript instead.
  In that case allow Terminal to use Contacts under **Automation**.
- He only reads Contacts in private at the Mac. He won't use them from a phone, during a screen share,
  or in guest or party mode. On Windows he'll tell you the feature needs a Mac.
- If WhatsApp or Outlook can't find a name, he can use Mac Contacts for an immediate message or email.
  He says where he found the number or address, asks before sending, and checks it again after your yes.
  For local numbers, set `messages.country_code` to your calling code. He leaves scheduled sends to the usual sources.
- Jarvis never changes a card or fetches its notes. No numbers, addresses or birthdays go into his logs,
  conversation history, `contacts.md` or model prompts. He keeps up to 24 names in memory for spelling and hearing,
  with the people you ask about first. You can forget those hints under **Names I misheard**.
  To switch the feature off and forget its names, set `enabled: false` under `mac_contacts` in `config.yaml` and restart.

## Move your open work between a PC and a Mac

Say **“Move what I'm doing to my Mac”** or **“Carry on on my PC”**. If you're already on the Mac, say
**“Bring back what I had open on the PC”**. Both computers need the feature, the existing private Syncthing
link and permission to work together. Ask at the computer where you'll review the list.

1. Check the numbered list on your private display. It shows the app, the web address or saved document,
   the size of each file and which item was in front. Save anything marked unsaved yourself and ask again to include it.
2. Say **“Leave out number two”**, **“Skip Word”** or **“Leave out the tabs”**. The remaining items are numbered again.
3. Say **“Yes”** to the final list. A change to the open work invalidates that yes. Nothing closes or saves on the source.

Jarvis opens the pages in order using the destination browser and its own profiles. He tries to select your original
tab or open the foreground document last. A saved position in a web address travels with it. Where Office reports a
Word cursor or PowerPoint slide, he tries to return there on Windows. He warns about sign-in and doesn't move cookies.
He skips private and unrecognised windows (including Safari), password managers, recognised banking and sign-in pages,
addresses that appear to contain credentials, and his own workspace. On Windows he briefly selects ordinary Chromium
tabs to check their addresses and restores the selection. Check the list yourself too, especially for confidential sites.

Copies go into a new dated **Work from Windows PC** or **Work from Mac** folder in Downloads. Existing files stay
untouched. Jarvis checks file types on both computers and leaves out programs, scripts and macro-enabled formats.
The usual limit is 20 copies and 500 MB total, with up to 500 items in a move. At 25 MB he says the size aloud
in the same question. Change this threshold with `move_to_other.large_mb` or disable the feature with `move_to_other.enabled`.

Existing two-way Syncthing folders shared with the linked computer open in place. For another shared folder, put the
same name under `move_to_other.shared_folders` on both machines, with each one's own absolute path. For example, set
`school: 'C:\Users\Me\OneDrive\School'` on Windows and `school: '~/OneDrive/School'` on the Mac. Only pair folders
you already sync yourself. If a shared file hasn't arrived, Jarvis leaves it alone.

If the other computer is off, he offers to keep the list locally for today, or remind you if the list is on the sleeping
computer. It's in `workspace/.jarvis_move.json`, under **Work waiting to move** on the page of what he knows.
When he tells you it's back, say **“Resume the move”** and review it again. Nothing goes automatically.
After an interrupted move you can use the same phrase within 15 minutes. Keep both Jarvises running.
The receiver remembers which items it already opened and skips them on retry.

## Copy text you can see

Say “Copy the text in this picture” with one image selected or open, or attach a photo on your phone.
Pause a video and say “Copy the text from this video”. “Copy that error message” and “Copy the text on this
locked page” use the monitor in front. For a smaller area, say “Copy the text under my pointer”. In a private
window, password manager or while sharing, point at a single element the computer can identify.

He gives the word count and a short preview. Immediately after an ordinary local copy, try “Only the phone
number”, “Only the link” or “The second paragraph”. He holds that reading in memory for up to a minute.
Pointed and phone copies have no such history. The result stays on your computer’s clipboard until replaced.
“Copy the serial number in this photo and spell it out” compares two readings and warns about uncertain characters.

Windows OCR or Mac Vision reads here first. If it finds nothing, he asks before showing that picture to
ChatGPT or Claude. Say “Copy the Arabic text in this picture” or set the language tag under `copy_picture`
in config.yaml. On Windows install the language’s optical character recognition under Settings → Time & language →
Language & region → Language options. The languages available depend on the computer.

## Guest mode

**Guest mode is no lock.** A guest can still open files by hand, use other apps and see what's on the desktop.
Close private windows yourself before lending the computer. To let a friend use Jarvis, say **“Start guest mode”**
or **“Turn on guest mode”** with his display open. Anyone can start it. Finish guarding, a lesson, dictation,
interpreting, recording, calls, screen watching or a show first. Wait for Jarvis to finish speaking and confirm
the guest screen is up before handing over. If there's no way to check it's you, set a guard PIN on the computer
and ask again. Close any private media yourself, since a media key can resume it.

The guest can ask for the time, date, maths or a joke, change the volume and use media keys.
Try “Set the volume to 40”, “Pause the music” or “Next track”. Other questions go to ChatGPT or Claude
with public web search only. Jarvis leaves out your notes, files, mail, accounts and conversation.
He keeps just the last four exchanges for follow-ups during the visit and clears them when you return.
They stay out of his log and your saved memories. The model service receives the questions it answers and
the recent guest conversation.

Say **“I'm back”** or press the button on the display to see the owner checks. Words alone never end a visit.
Use Windows Hello, Touch ID, or type your guard PIN in the PIN box. You can also tap **End guest mode**
on your already paired phone. A desktop browser, shortcut or new pairing can't do that.
Three wrong codes pause PIN attempts for five minutes. Restarting Jarvis doesn't end a visit or reset the count.
Type the PIN only in the PIN box. Jarvis uses the guard's existing PIN and keeps a separate retry count.
Changing the clock won't shorten the pause. Jarvis saves the switch, count and deadline in
`workspace/.jarvis_guest.json`. An empty `.jarvis_guest.active` marks an open visit. A missing switch with
that marker, a damaged record or an unfinished `.jarvis_guest.new` keeps the curtain up and pauses PIN
attempts for five minutes after startup. If every check is unavailable, restore access to the original
sign-in, paired phone or guard PIN. Setting `guest.enabled` to `false` only prevents new visits.
If nothing works any more, close Jarvis, delete those `.jarvis_guest` files and start him again.

Guest mode takes priority even during an hour off the record. It hides your phone buttons, job threads,
cards, undo history and failure reasons. Stop the teleprompter before starting a visit. The paired phone
covers its page when it next connects. Check both screens before handing over the computer.

Jarvis clears unanswered questions without discarding drafts, pauses reading and clears pairing codes. **Jobs already running continue
silently, their questions wait and an approved send already counting down still goes.** Alarms ring without
their labels. Ask “What did I miss?” afterwards for the announcements he held back.
If you were sharing your screen, that curtain stays up when guest mode ends.

| Way in | During a visit |
| --- | --- |
| Local voice, console and the display's text box | Only the guest answers. Queued guest requests expire when the visit ends. |
| Display, wallpaper, lock screen and live updates | Only the curtain and public controls. Talk, mute, camera off, window controls and owner checks remain available. |
| Quick box, right-click services, dropped files and menu bar | No selection, file, question or previous answer. |
| Notification buttons, undo, jobs, thread pages, Gmail and other account actions | No local approval, edits or access to the owner's tools. |
| Hold-to-type, gestures, walkie-talkie and room alerts | No guest dictation, actions or announcements through these features. |
| Clipboard history, open windows and screen rewind | Jarvis pauses these records during the visit. |
| Phone, shortcuts and the other computer | A paired mobile page can check for a visit and end it. New pairing, other phone requests, phone alerts, shortcuts and transfers from the other computer are blocked. Ask again afterwards. |
| WhatsApp | Only previously authorised chats keep their existing permissions. Requests for your approval wait. |
| Setup, power button and a running errand's private connection | Setup runs before normal use. Restarting keeps guest mode on. A running errand still needs its own key. |

See the [guest mode review](guest-mode-review.md) for the entry points, tests and remaining limits.

## When the internet is slow

When a look-up takes more than three seconds, Jarvis checks the connection. Only if that is slow too does he say
**“The internet is slow, I'm still looking.”**, at most once every ten minutes. Otherwise he says **“I'm still on it.”**
ChatGPT or Claude taking a while to think is never put down to the internet.
Timers and alarms can still speak. Ask **“Are you still connected?”** or **“Do you have an internet connection?”**
for the usual connection check. If the Wi-Fi needs a sign-in, open a browser and sign in yourself.

An ordinary lookup gets up to 12 seconds in all, including finding the site and reading its reply. Jarvis tries once more
after a dropped connection where that's safe. Change `notice_seconds` (normally 3) and `lookup_seconds` under
`slow_internet` in `config.yaml`. The assistants, signed-in apps and update check have their own time limits.

If the connection breaks after Send, Jarvis won't press it again. If he's unsure, he asks about checking the chat or
Sent folder. A yes to that check never sends another copy. These checks keep no new history.

To try this without accounts, run `python -m pytest -q tests/test_slow_internet.py`. The server in `tests/cafe.py`
listens only on this computer. It can delay a reply, stall or cut it short halfway through, drop every third request
or return a Wi-Fi sign-in page. A stand-in name service can take ten seconds to find it. The tests shorten the waits
and use stand-ins for the assistants, apps and Git. The update check never installs anything.

## Lesson notes from an iPhone or iPad

With Jarvis running in voice mode on the computer, say or type “take notes on this lesson” on his paired page.
Ask your teacher first. Choose a subject or leave it blank, tap **Start** and allow the microphone.
**Keep the page open and the screen on.** Jarvis stays quiet. Use Mark for an important point, Pause to stop
the microphone, Resume to continue and Stop to finish. Keep the page open until the last piece arrives.

Only the page supplies sound. Numbered pieces of about 20 seconds wait in memory if Wi-Fi drops.
After two minutes offline the microphone pauses. Keep the page open and tap **Retry upload** when back online.
A reload loses unsent sound. Reopen the same page and tap Resume or Stop. The notes flag gaps.
The computer turns sound into words locally and writes the notes as below. Neither side saves sound.
The usual lesson time limits still apply, even offline.

## Captions for your own video

In voice mode, select or open a video file and say “Put captions on this video”. You can also say “Add Arabic captions to my
newest video” or “Put captions on the video called River trip”. Jarvis uses the installed speech models locally in the
background. “How far are you?” and “Stop captioning” work during the job. “Show my video captions” reopens the last draft.

On the computer, check the timed lines, type corrections or fill in **Find name** and **Replace everywhere**.
Click **Apply edits** before using voice controls. The page buttons also apply your edits. You can say “Make them bigger”,
“Yellow” or “At the top” while the editor is up. Choose a language and **Translate**, or say “Translate them into Arabic”.
Only translation sends the words to ChatGPT or Claude. The times stay fixed. Check the translation before exporting.

- **Save SRT** writes a UTF-8 subtitle file beside the video. The player controls its appearance.
- **Save video copy** burns styled captions into a new MP4 beside it, using the existing PyAV build of FFmpeg with libass
  and local fonts for joined Arabic. If the filter is missing, use SRT. Existing files are never overwritten.

Word timing is used where available. Within a longer phrase without word times, timing is approximate. The latest
editable lines and work in progress stay in the local job history. Forgetting the job leaves exported files in place.
The switch is `video_captions` in `config.yaml`. “Put subtitles on this” still captions what's playing live.
“Turn on captions” still shows Jarvis's own answers.

## Notes from a recording

In voice mode, select or open a local sound or video file and say “Write up this recording”, “What was said in this voice memo?”
or “Who does what from this meeting?” You can also say “Write up the recording called River plans” or “Write up my newest video”.
Jarvis uses the file index for names and the last modified time for newest. If a name matches more than one file, select one.

The existing speech models work locally in short pieces, including Arabic and English when those ears are installed.
No sound goes to the writer. ChatGPT or Claude reads the text without tools and picks exact passages for the main points,
decisions, tasks and dates. Times come from the recording. Jarvis doesn't guess who spoke. Check names, times and anything
marked [hard to hear] against the original. Say “How far are you?” or “Stop writing up the recording”. Progress survives a restart.

The page and short spoken summary come with a UTF-8 text file beside the original (or in Documents if that folder refuses writes), including the full timed transcript.
If the writer is unavailable you still get the transcript. Say “Show my recording notes” to see the latest page again.
Review the proposed reminder times before saying yes. For tasks without a clear calendar date Jarvis suggests tomorrow
at 9 am for review. Recording words never run as commands. The local job history holds progress and finished summaries.
Forgetting a finished job leaves your text file in place. Switch this off under `recording_notes` in `config.yaml`.

## Notes from a call

Bring the Zoom, Teams, Discord or browser call window to the front and say **“Take notes on this call.”**
Jarvis starts only when you ask at this computer. **Tell the others I'm taking notes.** He reminds you on the
card and keeps a sign up while he listens. He stays silent. For Discord, have Jarvis leave the call as a bot first.

- **Windows 10 version 2004 or later** supplies the sound from that program and its child processes. Other
  tabs in the same browser can be heard too. Pause music and other tabs first. Headphones help keep the
  microphone clear. He puts “you” and “them” in time order and doesn't guess which other caller spoke.
- **On a Mac** he hears only the microphone and tells you so. With headphones he may miss the other side entirely.
- **“Hey Jarvis, stop”** or closing that window ends the notes. Leaving a meeting or closing a tab can leave
  the window open, so say stop then. Locking the computer or muting Jarvis's microphone also ends the notes.
  The lesson time limits apply too.
- **“Open my call notes”** shows one page covering the topic, decisions, who does what by when and open questions.
  Look in `Calls` under the lesson notes folder. Check names and dates before relying on them. For agreed future
  dates he offers once to add them to your calendar. Check the dates on the private card and answer at the
  unlocked computer while that card is open. Entries last 30 minutes and a day
  without a time starts at 09:00. **“Email my call notes to Nila”** is a separate request with a separate yes.
  Jarvis attaches only the unchanged page he wrote. If you've edited it, check and attach it yourself.
- Jarvis turns sound into words locally without saving audio. He treats callers' words as information only.
  The text goes to Claude or ChatGPT to write the page. The temporary transcript in `workspace/.jarvis_lessons`
  is deleted once the page is saved. If writing fails, say “Try the call notes again”.
  Choose a private folder under `lessons` in `config.yaml`. Set `lessons.call_notes` to `false` to disable call notes.

## Scroll my speech

Open a saved file or select one in Explorer or Finder, then say **“Scroll my speech”**. Jarvis uses the saved
text of a Word document (.docx), text file, Markdown file or PDF. With a PowerPoint (.pptx) he uses the speaker
notes of the visible slides, in order. Save any edits first. For copied text say **“Scroll my speech from my
clipboard”**. He only uses the clipboard for the speech when you ask. If it looks like a password, he leaves
it alone. Split long scripts into sections of up to 12,000 words each.

On Windows and Mac, the gold line sits near the camera, a quarter of the way down the screen. Arabic reads
right to left. Pause to take a breath, skip a line, repeat one or put something in your own words. A few
recognisable words from the script get him back in place. If he loses the microphone or keeps hearing
unclear speech, a small notice appears once and he scrolls at a steady speed until he finds you again.

| Say it on its own | Key in the reading window |
|---|---|
| “Pause” or “resume” | Space |
| “Faster” or “slower” | Up or Down arrow |
| “Back a bit” | Left arrow |
| “Bigger” | + |
| “Stop” | Esc |

Speed changes how quickly the lines move and the steady reading pace. If a command is in the speech, he
treats it as part of the speech. Use the key or add “Jarvis” before it if that phrase isn't in the script.
Stop when you're finished, even on the last line. Reminders wait until then. Alarms still ring.

This works locally with either sign-in. Jarvis keeps no recording, script copy or transcript. The usual
assistant commands are off while the window is up. Start on the unlocked computer, outside calls, recordings
and screen sharing. In `config.yaml`, `teleprompter` sets the starting speed in words per minute and turns the
feature on or off.

## Are you sure?

Within three minutes of an answer, say **“Are you sure?”**, **“Is that really right?”** or **“Check that again.”**
If Claude answered, ChatGPT gets the question afresh, and vice versa. Only after answering does it see the first answer
for comparison. Jarvis says what stands or what he got wrong. If there's no way to settle a disagreement, you hear both answers.

With one plan, he tells you he's using the same model and gives you the sources he found on the web.
He keeps private questions out of web searches and respects which model can see the material. If he can't check, he says so.
The check has 40 seconds by default. Change `recheck.timeout_seconds` in `config.yaml`, or turn off `recheck.enabled`.

For sums, dates and times he works it out again. For calendar and file lookups he goes back to the source.
After an action he reads its record and leaves the action alone. **If he's waiting for your permission, he reads the
question back and still waits for your answer**, even with checking turned off.

## What went wrong today?



### Why didn't that work?

Ask **“Why didn't that work?”** or **“What went wrong?”** at the computer. Jarvis tells you the last reason he knows
and one thing to try. If a message might already have gone, check the chat or Sent before asking again. Asking why
never repeats the job or approves anything. If he doesn't know the cause, he says so and waits.

The last reason stays in memory until Jarvis closes or you clear the conversation. It holds no request, name or file path.
It works with either sign-in and with the conversation log off. Turn it off with the review under `went_wrong`.
The [list of failure lines](failure-lines.txt) can be printed with `python tests/test_failure_lines.py`.

### Today and this week

Ask **“What did you get wrong this week?”** or **“What went wrong today?”** at the computer. The day starts at 4 a.m. and the week starts on Sunday, as for “what did you do today?”. He reads out the three worst problems and puts the whole numbered list on his screen. He counts repeats together and says when he saw a later attempt work.

- He looks for unfinished requests, failed steps and jobs, complaints, corrections, questions asked again, trouble hearing you, late reminders, sign-in trouble, restarts and crashes. A repeated question is a clue. It doesn't prove the answer was wrong.
- Say **“yes”** to the step he offers, or **“help with mistake two”** to hear the offer for a different line. He can switch to the other microphone when he can tell which one it is, turn on automatic restarts after a crash, show a setting or walk you through a check. You sign in yourself. He never retries a send or runs a request from the log.
- He uses only records already on this computer. If the conversation log is off, cut short or missing older days, he can only tell you what remains. If an error count covers earlier days too, he gives a minimum for the period you asked about. He leaves out private exchanges and message contents. A failed message may name the recipient.
- The review works without ChatGPT or Claude. It stays off the phone and lock screen. Nothing is reported. “Fix yourself at night” is still a separate request.

To turn the review off, set `enabled` to `false` under `went_wrong` in `config.yaml`.

## Put spreadsheets together

Save your changes. Select 2 to 50 files in one folder in Explorer or Finder and say “Put these spreadsheets together”
or “Combine these Excel files”. Jarvis creates **Joined tables.xlsx** beside them, using a fresh name if needed.
Each row has a source column with the file and sheet. The original files stay as they are.

Use one plain table per visible sheet, with unique headings in the first occupied row. The columns can come in any
order. Jarvis matches capitals, spacing and Arabic spelling marks locally. For close spellings or abbreviations he
lists the possible pairs in one question. Say “yes” to match all, “no” to keep them separate, or “one and three”
to match just those pairs. Say “cancel” to stop. Unmatched columns get their own space. He reports how many empty
rows and totals he left out.

XLSX and XLSM files contribute their saved values, including dates and the last calculated results of formulas.
Recalculate before saving. A missing result stops the join. CSV and TSV fields stay text, including numbers,
phone numbers and long identifiers. No links, formulas or macros run. Nothing goes to a model.
Use up to 100,000 data rows across the selection, 100 columns per table and 100 MB per file.
Turn this off under `join_tables` in `config.yaml`.

## Clean up a table on a copy

Select a saved XLSX, XLSM, CSV or TSV file in its folder and say “Clean up this table” or “Tidy up this spreadsheet”.
Use one visible table with headings at the top, starting in column A. For a workbook with several sheets, select a
cell in the table in desktop Excel on Windows or Mac. Save your changes first.

Jarvis shows the counts and examples before he writes anything. Say **yes** to create **Cleaned table.xlsx**
beside the original, or **no** to cancel. The copy contains the table's saved values. Formulas, macros and links
don't run. Check the saved total rows afterwards, as they won't recalculate in the copy.

- Only exact repeats in the original data group are removed. Totals and blank gaps separate groups. Two different
  formulas with the same result stay. If rows look alike or become identical after cleanup, Jarvis keeps both and
  lists the original row numbers on a Review sheet.
- Extra spaces are trimmed. In name columns, Jarvis reuses an existing spelling for differences in case, spacing
  and Arabic vowel marks. He leaves different spellings for review.
- Dates like “13 Jan 2026”, “2026-01-13” and “13/01/2026” become Excel dates. For “05/12” he asks once for that
  column. Say “day first”, “month first” or “leave them”. A missing year stays missing, so “day first” gives “5 Dec”.
  Answering a date question never approves the copy.
- Clear numbers stored as text become numbers. Phone numbers, leading zeros, long identifiers and ambiguous amounts
  stay as text. The preview and the file stay on this computer.

Say “undo that” and confirm to move the unchanged copy into the workspace's `undone` folder. This works during
the current session. The original stays where it was. Turn off `clean_table` in `config.yaml` to disable cleanup.

## Show me first

Say **“Show me first, open Word then check my email then open Edge.”** Or say **“What would you do?”** or
**“How would you do that?”**, then give the job or name a routine you taught him. You can also end a request with
“but show me first”. Jarvis reads the numbered steps, what would change, what needs your yes, what he still has to
find out and a rough time estimate. He doesn't open apps, look through your files, draft mail or start a job to draw up the list.

- **“Skip step 3”**, **“leave out the email”** and **“do 2 before 1”** change the list. Listen for the new numbers.
  If two steps fit, give the number. Say “how would you do that?” to hear it again.
- **“Go”** starts that list once, in order. A send still needs a separate yes. A missing file or an uncertain
  recipient stops the work. When a later decision needs a result, Jarvis tells you what he can't settle in advance
  and leaves that decision to you. Nothing he reads gets to add another step.
- Only the latest list counts. It expires after ten minutes, another request, switching between the computer and
  phone, or a restart. Editing doesn't extend the time. A longer job you already started has its usual job history.
- **“Always show me first”** turns on previews for jobs that change things. **“You don't have to show me”** turns
  automatic previews off. Only this preference goes in `settings.yaml`. The defaults are under `show_first` in `config.yaml`.

## Gmail in Jarvis's own Chrome

Say **“Check my Gmail”**. If you have connected Gmail to ChatGPT, that plugin still comes first.
Otherwise Jarvis can use the desktop Gmail site with either ChatGPT or Claude. The first time, sign in
yourself in the separate Chrome window he opens, close it, then ask again. Never tell Jarvis a password
or a code. If Google refuses that browser, stop there. Use Outlook or connect Gmail under Plugins in
ChatGPT. A security check is yours to handle.

| Say | What happens in web Gmail |
| --- | --- |
| “Any new mail?” | He checks unread conversations in the inbox. With Outlook set up as well he uses Outlook for “my email” and says which mailbox he used. Name Gmail to use it. |
| “Find the email from Omar about Aqaba” | He looks for the sender and subject. You can also say “Search my Gmail for Aqaba”. |
| “Read the email from Omar about Aqaba” | He reads the latest message in that conversation. Opening it can mark it read. |
| “Write to Sara that tomorrow works” | He looks up one address and reads the draft back. A short dictated note without a subject uses “Message”. With both mailboxes you can say “Write to Sara that tomorrow works in Gmail”. |
| “Reply that six is fine” | He checks the conversation you just read and replies to the sender in that thread. |
| “Watch for an email from Omar” | As with Outlook, he speaks up about new mail from that person. Say “read it”. Important unread mail also goes in the morning briefing. |

With two Google accounts, pick the first or second when asked. Jarvis names the account and uses that choice
for background checks until you change it or restart. He leaves both alone in the background until he knows which to use.
He checks the current page of results. Email text is for you to hear and stays out of his log and planning prompts.

A draft waits in memory. Listen for the sending account, recipient address, subject, all the words and
**“Shall I send it?”** Say “no” to leave it unsent. “Send it” brings the question back. After a yes you can
still say “undo” during the usual pause. He presses Send once and checks for a new matching message in Sent.
If he's unsure, check Sent yourself before trying again. Gmail may autosave an unfinished draft after a yes.

This path leaves existing drafts, attachments, links, forwarding, deletion, filters and settings alone.
It stops on unfamiliar layouts, including a signature or extra recipient it can't verify.
Set `actions.gmail` to `false` in `config.yaml` to turn it off. To sign out, use **My own Chrome**
in what Jarvis knows about you. This clears that shared Chrome profile, including its other sign-ins.

**Tested on a local imitation of Gmail.** On a real account, check that sign-in survives closing Chrome,
that both accounts and the language of the mailbox are recognized, and that the right conversation,
message, address and Sent copy are found. Check the briefing and a heads-up after restarting.

## When a model gives an odd answer

Jarvis checks replies from ChatGPT and Claude before using them. A broken plan, a wrong field type or an unknown tool stops the whole plan.
He checks for obvious error pages, refusals, cut-off text and instructions copied from other people. These checks cannot tell you whether every plausible answer is true.
For ordinary chat, a complete sentence can still be spoken while he waits for the rest. If the rest fails, he drops it and tells you.

A quick chat or routing request can get one more try before he has spoken. Set `speed.retry_odd_answers` to `false` to save that call.
The checks stay on. He never retries an action because its reply looked wrong. Say “Is everything working?” to check the services.

## Make my usage last until Sunday

Say **“Make my usage last until Sunday”** to pace both plans, or the one you have. You can name one with
**“Make my Claude usage last until Friday”** or **“Make my ChatGPT plan last until it resets”**.
**“How's my usage going?”** gives the current figures. **“Use it normally again”** stops pacing.
You can also say **“Use Claude normally again”** and leave ChatGPT as it was.

- The day you name counts, including today if it's already Sunday. Jarvis divides what's left by the number of local
  calendar days, stopping at an earlier reset. A midnight reset belongs to the new day. He uses the weekly balance
  when available and reports the session limit separately. If he can only see a session, he can budget only that session.
- Each day starts with a new share of the remaining balance. Other people and apps using the plan count too.
  If the balance rises or the window changes, he starts from the new figure. He waits for a fresh reading after a reset.
  A date stays in force through that day. A request just for the next reset ends at that reset.
- The shares are a guide. Short requests like a joke or a little poem can use Luna without Fast mode or Sonnet
  at low effort. Safety checks, sending, money and schoolwork he marks keep their usual models and effort. He leaves
  out speculative answers and plans, and waits to learn preferences, update his memory, write the diary or reread
  Claude projects. He doesn't change which plan you chose, sign in or buy credits.
- He asks before large jobs, including research, reasoning, coding, long writing, making a document, building a vault,
  drawing a picture, running a skill or starting an errand. A yes about usage gives no permission to send, buy,
  delete or submit anything. His estimate uses the median of up to five measured changes for that kind of job on
  the same plan and meter. Shared usage during a job can affect it. With no useful readings he says he doesn't know yet.
  Queued research and price checks keep the plan you agreed to even if usage changes while they wait.
- He checks at quiet moments, gives a morning update between 7 and noon, and warns once per plan when today's
  share runs out, a limit is reached or 10% or less remains. When signed out or a figure is missing he says what
  he can't read. A reset-only deadline needs a known reset.

The dates, balances, notice flags and measured costs survive a restart in `workspace/.jarvis_pacing.json`.
This file contains no prompts or answers. **“Show me what you know about me”** lets you clear it under
**Daily plan usage**. Set `pacing.enabled` to `false` in `config.yaml` to switch the feature off.
