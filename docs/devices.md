# Your phone and your other computer

Talking to him when you're out, and one Jarvis on two computers.

[All pages](README.md)

## On your phone

As of version 1.2.0 the iPhone, iPad, Apple Watch and CarPlay parts have been tried with stand-ins, and not yet on a real iPhone, iPad,
watch or car.

Talk to Jarvis from anywhere: tap him on your phone and say it, or type. He answers in his own voice, and does what you
ask on your computer. His cards, lists and tables show on the phone too. It opens on your day: what is next, what needs you
and the weather.

Tap **Stop** once to interrupt him and cancel any requests from that phone that haven't started yet.
Requests waiting from another device and requests you make after tapping Stop keep their turn.

1. Say "connect my phone" or "connect my iPad" at the computer. Jarvis checks [Tailscale](https://tailscale.com/download)
   and his private page. He asks before installing Tailscale, turning it on or setting up the page.
2. Follow the step on the display. Use the same Tailscale account on both devices. When the code appears, scan it with
   the phone's camera and open the link.
3. On an iPhone, tap Share, then Add to Home Screen, and he opens like an app.
4. The page shows how many things are left to set up, such as alerts, the button, the car and the watch. Tap that for the list.

| Say | What happens |
|---|---|
| "Connect my phone" | Checks the connection and shows a code when ready. It works once, for ten minutes |
| "My phone won't connect", "My iPad won't connect" | Shows where the connection stops and gives you the next step |
| "Check again" | Repeats the checks for the device on the current setup card |
| "Set up my iPhone button" | Opens the steps for it on your phone |
| "Set yourself up in my car" | Opens the steps for CarPlay on your iPhone |
| "Use Siri's voice in the car", "use your own voice in the car" | Who reads his answers there |
| "Set yourself up on my Apple Watch", "disconnect my watch" | Opens the steps for the watch on your iPhone, or ends it |
| "Is my phone connected?" | Says which phones and iPads can reach him |
| "What's left to set up on my phone?" | Says what is missing, and opens the list on the phone |
| "Disconnect my phone", "I lost my phone" | Locks out every phone at once. An iPad stays connected, and he says so. "Disconnect all my phones" ends that too |
| "Use my phone as a remote" | Makes it a trackpad and keyboard for this computer, see below |
| "Stop the remote", "remove the remote" | Ends it now, or for good until you turn it on again |
| "Connect my iPad", "disconnect my iPad" | The same for an iPad, without touching the phone |
| "Test my phone alerts" | Sends one now |
| "Stop sending alerts to my phone", "send my alerts to my phone" | Switches them off and on |

#### If the phone won't connect

Say "my phone won't connect" at the computer. The private checklist shows whether Tailscale is installed, signed in and
running, whether Jarvis answers on this computer and has a private route, whether Tailscale sees a mobile device on
your account, and whether the page is open. Say "check again" after each step while the card is up, for up to ten minutes.

Tailscale may report an iPhone and an iPad alike, or leave out the device list. Jarvis checks the page separately.
A saved pairing alone doesn't tell him the page is open. If you're already paired, open the address he shows in the
browser you used before. If the browser asks for a code, say "show me the phone code" or "show me the iPad code".

**On an iPad:** say "connect my iPad" and scan the code with it, next to your phone or without one. There is room there, so
he stands large in the middle, with your day by the hour and the weather on one side, and what needs you, his jobs and what
he has done today on the other. Held upright, it is all on one side. Tap him and talk, or just type if it has a keyboard; Esc
stops him. "Keep the screen on" is for an iPad that stands beside you. In a narrow window beside another app it looks as on
the phone. The iPhone button, the car and the watch below are for a phone only.

**As a remote, from bed or the couch:** say "use my phone as a remote" at the computer, tap Remote on his page on your phone and type
the code from the computer's screen. Slide to move the mouse, tap to click, use two fingers to scroll, and type with the phone's keyboard.
Play, skip and volume are at the top, and work without the code. A phone that can move the mouse can do almost anything, so:

- Only a phone you let in at the computer itself can do it, and it asks for your face, finger or passcode each time. A phone that
  can't do that shows a new code on the computer's screen instead.
- While it is used the computer says so over your other windows. Esc on the computer's keyboard stops it at once. It also ends after five
  minutes without a touch, a minute after you put the page away, and with "stop the remote" or "disconnect my phone".
- It keeps out of terminals, password managers, a locked screen and games with an anti-cheat, and it is off while he guards the computer.
- It doesn't count as you at the computer: he takes no clicks or words in his own window from it. Ask him on the phone instead.

**The holo table:** tap "Holo table" on the iPad, or lay it flat with his page open. One finger turns what is on it, and two
spread it apart and then enlarge it. Hold a part to pull it out, tap it to read what it does, and double tap to put everything back.
Flick it up, or say "put it on my screen", and it stands on your computer's screen as you held it; "bring it back" fetches it. What you
ask for there goes on the table too: "show me a heart in 3D", "take it apart", "how does it work?". Your own designs for the 3D
printer are on the shelf, and "make it wider" changes the one in front of you.

**He follows you:** say "come to my iPad" (or "my phone") and he leaves the computer's screen and appears there, still in the
middle of the same conversation, with what was on display. Tap him there and carry on. He only leaves once that page shows
him: if it is shut, he sends it an alert to tap (or asks you to open it) and waits ten minutes. While he is there, his alerts
go there first. "Come back" brings him home, and so does "Hey Jarvis" or typing at the computer. "Come with me" picks the
screen that is open. With two linked computers, "come to my Mac" or "come to my PC" moves him too, with the last few things
you both said; an open question has to be settled first.

**One press on an iPhone:** press the Action button, or double tap the back of the phone, and say what you want. He
answers in his own voice, and listens again if he asked you something. The page offers to set it up: it gives you a key
to paste, then an Apple shortcut to add. A locked iPhone wants Face ID first. If an answer takes longer than 40 seconds
he says so and sends it as an alert, or leaves it on his page if alerts are off. The words are taken down by the iPhone
(in English), so he can't correct names by ear as he does on the page. "Siri, Jarvis" runs it too. The key does nothing
else, a new one ends the last, and "disconnect my phone" ends them all.

**In the car:** say "Hey Siri, talk to Jarvis", wait for "Yes?", and ask. It works through CarPlay, or with the iPhone in a
holder. He answers through the car's speakers in a sentence or two, listens again if he asked you something, and says so
every now and then when something takes longer. "Set yourself up in my car" opens the steps on the iPhone: a key to paste,
an Apple shortcut to add, and a first try before you drive, as the iPhone asks then what the shortcut may use. The computer
and Tailscale have to be on. Siri may run it while the iPhone is locked, so whoever has your phone in their hand could use it
too: "disconnect my phone" ends it.

**On an Apple Watch:** raise your wrist, say "Hey Siri, ask Jarvis", wait for "Yes?", and ask. Siri reads you his answer in a
sentence or two, and listens again if he asked you something. What takes too long follows as an alert, which your watch shows
as well if alerts are on. "Set yourself up on my Apple Watch" opens the steps on the iPhone: a key to paste, an Apple shortcut
to add, and a first try. You can also start it from the Shortcuts app on the watch, from the watch face, or with the Action
button of an Apple Watch Ultra. A watch has no Tailscale of its own and goes through the iPhone, so that has to be near and
have Tailscale on: with the iPhone left at home he can't be reached. It is Siri's voice and not his, as Apple doesn't say
whether a watch can play his. "Disconnect my watch" ends it, and so does "disconnect my phone".

**Alerts:** open him from the home screen and tap "Turn on alerts". From then on, what he would have said by himself goes
to your phone when you have left the computer, and he doesn't say it to an empty room: timers, reminders, events about to
start, schoolwork that is due, an email you asked him to watch for, and research or a skill that is done. You have left
when the mouse and keyboard have been still for five minutes, the computer is locked, or you last spoke to him from the phone. If
you use more than one phone, it goes to the last one you used. With an iPad as well, it goes to the phone, and to the iPad only if that
can't be reached. "Send my alerts to my iPad" turns that round. An alarm sounds at the computer as well, as a phone on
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

### A file for your phone

Say “send my physics IA to my phone” on the computer, or “get me my physics IA” on the paired page. Pick a number if several match.
Check the name, size and destination before saying yes. From the computer this means the phone page used most recently, so open the
one you want first. On the phone it always means the page that asked. Tap **Save or share** to download it or use the share sheet.

Only that paired page can fetch it, for 24 hours, while the computer is reachable. The computer keeps the location locally with
the pairing, and sends the file straight from disk. Changing or removing it invalidates the offer. Sign-in and password files,
hidden files, links and Jarvis’s workspace are left out of the choices.

### Your own phone buttons

Say **“Put ‘lock my PC’ on my phone”** at the computer or on a paired page. To give it a short name, say
**“Put ‘lock my PC’ on my phone called Night”**. With no quotation marks, “Add a phone button for lock my PC”
works too. Open **Buttons** above the typing box to add your own words, rename a button, use the arrows to move
it, or choose **Remove**. Say **“Take that button off”** after adding one, or **“Remove phone button Night”**.
Jarvis asks before he removes it. You can also see and delete these under **What you know about me**.

The same eight slots appear on your paired phone and iPad. Swipe the row for more. Two taps in quick succession
count as one. A tap asks in the saved words, just like typing on the phone. All the usual phone restrictions apply.
Buttons still ask before sending, buying, deleting or shutting down, even with Always allow on. Answer a question
directly instead of saving a yes or no. The iPhone Action button shortcut works as before.

After three repeats of a routine request like asking the time, Jarvis can offer to make a button once. Tap the
hint to edit and save it. Counts stay in memory. He keeps your buttons and whether he offered a suggestion on the
computer. Set `phone.buttons` to `false` to turn these buttons off.

### When the phone loses connection

“**What if my phone loses connection?**” Leave the page open. After a couple of seconds you’ll see **Still sending**.
After about 30 seconds without progress it says **No connection, I'll send it when it's back** and keeps trying.
Return to the page after unlocking your phone. Tap **Cancel** to stop retries. If the computer has already started,
check the conversation first. Cancelling retries can’t undo work already done.

Photos and recordings travel in pieces. Keep this tab open for them. Only typed requests survive closing the tab.
The computer keeps unfinished uploads in memory for ten minutes and up to 16 recent answers for about 30 minutes
(`phone.answer_minutes`). A retry picks up at the last complete part. Very long readings can outgrow the buffer.
After a restart or once the answer is gone, the receipt still prevents a second run. A yes or no goes with the
question shown when you started typing or recording. If that question changed, answer the new one yourself.

### Typing while the computer is off

Open the paired phone page once online so the browser can keep a copy of the empty page. If the computer is asleep or off,
open the same page and type. The outbox shows what is waiting, unless you were off the record: then the words stay in the box. Tap **Cancel** to remove
it before it leaves. Keep the page open or return to it when the computer is reachable. Jarvis checks for waiting requests
without needing a push notification. Only typed words are queued. Clearing the browser's site data also clears them.

A fresh time, date or weather question can go through automatically. Other queued requests need a tap. After ten minutes, or for an action such as sending, buying, submitting or deleting,
Jarvis asks again on that card. Tap **Yes** to hand it over. The usual checks still apply. A saved yes or no can't answer a
different question later. The computer keeps random receipt IDs with the pairing so a lost reply or a second tab won't run the
same request twice. If the computer crashes after recording the receipt, check the conversation before asking again.

### Send to Jarvis from an iPhone or iPad

This shortcut only appears once the signed download is installed on the computer. With Tailscale on and the device
connected, say “Set up Send to Jarvis”. Open Jarvis on that device, choose **Send to Jarvis**, copy its key and paste
it into the shortcut when you add it. If the shortcut is missing from Share, turn on **Show in Share Sheet** in its
Details in Shortcuts.

Tap **Share** in Files, Photos, Safari, Voice Memos or an app where you've selected text. Choose **Send to Jarvis**.
For each item, leave “What shall I do with it?” blank to save it, or ask for something like “Make slides from this
file”, “What does this say?”, “Is this link safe?” or “Transcribe this”. Answer any confirmation on your usual
Jarvis page. If you lose a device, say “Disconnect my phone” or “Disconnect my iPad” to revoke its keys.

Jarvis keeps a copy in **Downloads → From my phone**. Text and web addresses become text files. He leaves existing
files alone and accepts common documents, photos, audio and videos. Programs, shortcuts and unknown file types
are refused. He never launches a download on arrival. Disconnecting the device
revokes access and leaves these copies in place. Set `phone.share_mb` in `config.yaml` to change the 100 MB limit
per item or set it to 0 to turn sharing off. Voice transcription uses the computer's speech model and takes up to
ten minutes of audio. A question about an item may send its contents to your signed-in ChatGPT or Claude. For
a link, only ask about a page you're happy for that service to read.

### Places on iPhone

Places appears in phone setup only in a build with the signed **Tell Jarvis where I am** shortcut and `phone.places`
turned on. The computer must be awake with Jarvis running, and Tailscale must connect the iPhone to it. The phone decides
when you cross a boundary. It sends a fixed label to Jarvis over the private connection. The address and coordinates stay
on your iPhone. The shortcut uses Apple's [Get Contents of URL](https://support.apple.com/guide/shortcuts/request-your-first-api-apd58d46713f/ios)
to POST one JSON field. [Try it](https://support.apple.com/guide/shortcuts/run-a-shortcut-from-a-url-apd624386f42/ios)
passes the selected text to the installed shortcut. The key stays out of that link.

1. Say “Set up my places” and open Jarvis on your connected iPhone. Copy the places key, open the shortcut download,
   paste the key when asked and add it once. A new key replaces the old one. “Disconnect my phone” revokes it.
2. Make each automation yourself on that iPhone. Open **Shortcuts → Automation → +** and choose a trigger below.
   Pick the location on the phone for Arrive or Leave. Choose **Run Immediately** or turn off **Ask Before Running**.
   On versions that attach triggers to shortcuts, create a shortcut with the two actions below and use **Edit → Automation**.
3. Add **Text** with just the matching label. Add **Run Shortcut**, select **Tell Jarvis where I am**, and use that
   Text as its input. Save. Do this separately for each trigger you want.
4. While unlocked, select that word on the Places page and tap **Try it**. Allow the connection and notifications.
   Check that the page reports receiving the word. Enable **Allow Running When Locked** in the shortcut’s Privacy
   settings where available. Test the actual trigger too, including with your screen locked. Test CarPlay while parked.

| Trigger | Text | What to ask Jarvis |
| --- | --- | --- |
| Arrive at home | `home` | “Remind me to print this when I get home” |
| Arrive at school | `school` | “When I get to school, tell me what's due” |
| Leave home | `left home` | “When I leave home, remind me to take my bag” |
| CarPlay connects | `car` | “Give me a short briefing when I get in the car” |

Try each label before setting a reminder. Jarvis can tell which labels have reached him, but can't inspect your automations.
If he hasn't received that word, he explains how to set it up. Ask again after setup. **Try it counts as an event** and
can trigger a waiting reminder. The same word counts once per ten minutes. Only the last label and its time survive as
an event record, under **What I know → Last place**. Jarvis keeps that file in your local user profile, outside
his model workspace and shared memory. He uses the Jarvis/Places folder in Local AppData on Windows and
Application Support on macOS. The phone key also remembers which labels work, without times.

Reminders and school deadlines appear as [Shortcuts notifications](https://support.apple.com/guide/shortcuts/use-the-show-notification-action-apd2175adcab/ios).
Check your notification previews if you share your lock screen. CarPlay stays quiet unless you asked for a briefing.
The iPhone reads one short update from your day. To talk further, use “Hey Siri, talk to Jarvis” with the separate car
shortcut. Say “whenever” for a briefing each time, and “cancel when I get in the car” to stop it. “List my reminders”
and “cancel my home reminder” work for place reminders. Confirm cancellation on the same page or computer that asked. An explicit time such as “remind me at 6 when I get home”
still sets a timed reminder.

Apple lists [Arrive, Leave and CarPlay](https://support.apple.com/guide/shortcuts/travel-triggers-apd8ebfc4e8e/9.0/ios/26)
among the [automations that can run without asking](https://support.apple.com/guide/shortcuts/enable-or-disable-a-personal-automation-apd602971e63/9.0/ios/26).
Its [current guide](https://support.apple.com/guide/shortcuts/add-automations-apdfbdbd7123/ios) also describes locked
execution and individual action permissions. These settings don't guarantee that the private network, notifications or
speech will work while locked. Check them on your iPhone.

## Asking about a photo from your phone

On [his page on your phone](#on-your-phone), tap the camera, take a photo or pick some (up to 12), then tap him and ask, or type. The answer comes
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
- While you wait, the page says what he is doing and for how long. Send another photo and he drops the one before for it.
- The phone makes the photo smaller first, which leaves out where it was taken. It goes to your computer and from there to Claude, or
  ChatGPT if Claude can't answer. It is never saved: he drops it ten minutes after you last asked about it. His answer is kept
  like any other.
- He can misread handwriting. Check what matters.
- Settings are under `photos:` in `config.yaml`.

## Names on what your camera sees

On [his page on your phone or iPad](#on-your-phone), tap the eye, or say "open your eyes" there. Hold the camera still on something, such as an engine,
the back of a PC or a plant, and he puts names on its parts. They stay on their things while you move. Point it at something else and he looks again.

| Do or say | What happens |
|---|---|
| Tap a name | What it does, in a line. On an iPad that is there already |
| "Which cable goes where?", "what's this red one?" | He tells you, and points: an arrow goes from the cable to its socket |
| The pause button | Holds the picture, so you can put the phone down and read |
| The lightning bolt | The phone's light, where the browser allows it |
| Tap the picture | He looks again now |
| "Stop looking", or the cross | Shuts the camera |

- A question mark after a name means he isn't certain. Check before you plug in, unscrew or cut anything that matters.
- While the camera is open, one picture goes to your computer each time something new is held still, and from there to Claude, or ChatGPT if
  Claude can't answer. After 8 of those, or 90 seconds, he waits until you touch the page or ask something. No picture is kept, except the one
  you last asked about: like a photo, that is dropped after ten minutes. He names things, not people.
- Settings are under `vision:` in `config.yaml`.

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
| "Take control of my Mac and open Toddle in my school profile" | He works that computer's screen, if there is no quicker way |
| "Look through my Mac for my physics IA", "lock my Mac's screen", "keep my Mac awake" | He does it there |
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

## A new computer like your old one

He remembers which apps and settings a computer has, and puts them on another one.

| Say | What he does |
|---|---|
| "Remember this computer" | Notes down its apps and settings, and looks again once a week, so the list still holds on the day it dies |
| "Save my setup to a file", "Save my setup to a USB stick" | Writes that list to a small file you can take along |
| "Set this computer up like my old PC", "Set up this computer" | On the new one: shows every app and setting that is missing, and asks once |
| "Leave out Steam", "Only the apps", "Only the settings" | Changes the list while he is asking |
| "How's the setup going?", "Stop the setup", "Finish the setup" | How far he is, stops it, or tries again what is left |
| "What's left to set up on this computer?" | What he couldn't install, and what only you can do |
| "Which computers do you remember?", "Forget this computer's setup" | The lists he has, or one fewer |

1. On the old computer, say "Remember this computer".
2. If the two already share his memory (above), that is all. If not, say "Save my setup to a USB stick", or save it to a file and send it to yourself.
3. On the new one, install him, put the stick in or the file in Downloads, and say "Set up this computer".

- **What is in it:** the names of your apps, looks and habits of the computer (dark mode, taskbar or Dock, mouse, keyboard languages, when the screen
  goes off) and his own settings, with your name and city. No files, no passwords and no sign-ins. You sign in to each app yourself.
- **Where apps come from:** only the official packages of winget, the Microsoft Store and Homebrew. The list shows the exact package of each, so
  look it over. What isn't there, such as a game from Steam or a school's own program, is listed for you to get.
- **From a PC to a Mac, or back,** the common apps are matched, and the settings both have. The rest is listed.
- **It goes on by itself:** one app at a time, not during a game, again when the internet is back, and after a restart. Windows may ask for
  permission for some apps, and only you can press yes there.
- "Undo that" puts the settings back. The apps stay until you uninstall them.
- **A setup file is only a list.** One that somebody else wrote can't make him run anything, but it could name an app you don't want, so say yes only
  to your own.
- The lists are kept in `workspace/.jarvis_setups.json`. Settings are under `new_pc:` in `config.yaml`.
