# Installing him

How to install, update and remove Jarvis, and what to do when something doesn't work.

[All pages](README.md)

## With the installer



### Your first evening

The website’s **Try him** demonstration shows five examples from Jarvis’s own display, with prewritten answers.
Choosing one sends nothing to Jarvis. **Your first evening with Jarvis** walks through installation, connecting a phone
and a few first requests. In the app, ask “What can you do?” for more examples.

### Coming back after several releases

You can go straight from 1.0 to the current version. Keep your Jarvis folder, including the workspace,
`settings.yaml`, notes, contacts, routines and the hidden `.release` folder. Your dictated notes can also be
in Documents under **Jarvis notes**. The [release inventory](../tests/old_copies/README.md) shows what the tests open.

If you edited `config.yaml` by hand, check for settings you also changed on his screen. At startup
`settings.yaml` wins, but an older updater can put the hand-edited value over it during the update.
Keep a copy of both files before updating. Keep personal changes in `settings.yaml` and leave the matching
lines in `config.yaml` as supplied.

If Jarvis finds a file he can't read, he tells you and sets the original aside with a name ending in
`.bad` or `.unreadable`. A second damaged file gets its own name. Say **“Show me what you know about me”**
and look under **Older copies** for workspace backups. Check beside the original for notes, contacts,
settings, routines, setup and reading files. If startup stops for a privacy or settings file, repair
the original and start again. Keep the spare until you've checked your data.

When just one reminder in a list is damaged, the readable reminders can still ring. Check what's on
the list before setting one again. If Jarvis can't verify a phone or a list of people allowed to reach
him, those connections stay off until you restore or set them up again.

## Updating himself

Say "**update yourself**". Jarvis looks for the latest finished release (or, when you run him from the
code, at this repository's main branch), says how many changes there are, closes, and
is back a minute or so later with what's new in plain words. "**Is there an update?**" tells you first and asks.
"**Go back to the last version**" undoes it (he keeps the last five), and "what's new in this version?" says it again.

- **He reminds you.** Once a day he looks whether there is a newer version. If there is, he says so when you're there and nothing else is
  going on, with what's new, and asks "Shall I update?". Not more than once in three days (`remind_days`), never in a game or in the quiet hours.
  "Remind me later", "remind me tomorrow" and "**stop reminding me about updates**" work, and so does the switch in his settings.
- **Only at your word**, and only from this repository's main branch. A copy from the [installer](#with-the-installer) takes the latest finished
  release instead, and needs no Git.
- **Only versions that work.** Before a change is merged, and again after, GitHub runs all the tests and really starts Jarvis
  on Windows: he is typed to, hears "Hey Jarvis, what's the time?", answers and closes (`.github/workflows/check.yml`; the same
  by hand: `python tests/live_start.py`). He takes the newest version that passed and never one that failed. A merge
  with `[skip ci]` in its message is never checked there, so he doesn't wait for it: he tries it himself, as below, right away.
  Any other he gives an hour to be checked, and meanwhile takes the newest one before it that is ready.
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

## Troubleshooting

If you installed him with the installer, say or type "**run your setup**" first: it signs you in again and puts back what is missing. The lines
about `codex` and `claude` below are for running him from the code.

| Problem | Fix |
|---|---|
| Your microphone isn't found | Type to him at the bottom of his window. He listens as soon as one is plugged in |
| `Could not find 'codex'` | Run `npm install -g @openai/codex`, open a new terminal |
| "Run `codex login`" | Run `codex login`, choose Sign in with ChatGPT |
| Model not available | Your plan may not include it. `codex debug models`, then edit `config.yaml` |
| Claude never answers | Run `claude` in a terminal and sign in. If it mentions an unknown option, run `claude update` |
| Usage limit | Wait for the reset shown in `/status`, or point routes at `gpt-6-luna` |
| He wakes when you talk about him | Set `voice.wake_on_name: false`, so only "Hey Jarvis" does it |
| Wake word never triggers | Lower `voice.wakeword_threshold` to `0.3`, or use `--mode push_to_talk` |
| Cuts you off mid-sentence | Go on talking: he takes both parts together. If it happens a lot, raise `voice.silence_seconds` to `1.8`, or set `voice.notice_the_end: false` |
| Mishears you | Set `voice.whisper_model: medium.en` (slower, more accurate) |
| No voice / Kokoro error | Set `voice.tts_engine: piper`, or `system` for the Windows voice |
| Jarvis stops talking by himself | On a Windows laptop's own speaker: `pip install livekit` and set `voice.echo_cancel: true`. Otherwise raise `voice.barge_in_sensitivity` to `5`, or set `barge_in_mode: wakeword` |
| Talking over Jarvis doesn't stop him | Lower `voice.barge_in_sensitivity` to `2`, or use a headset |
| GPU not used | Run `install_gpu.bat`, then `.venv\Scripts\python -m jarvis.gpu` to see why |
| HUD says weather is offline | Set `hud.city: "Your City"` in `config.yaml` |
| "HUD couldn't start" | Port 7777 is busy: change `hud.port` |
| He should open in a window, not full screen | Set `hud.fullscreen: false` in `config.yaml` |
| HUD window doesn't open | Open http://127.0.0.1:7777 in any browser |

## When something he needs isn't there

Ask "is everything working?", "is Claude down?" or "are you online?" and he says what is wrong just then.

- **No internet.** He notices within about ten seconds, says so, and still does what happens on the computer itself. When it is
  back he tells you, if you had asked for something meanwhile. "Try again" asks it once more. He never does it by himself.
- **ChatGPT or Claude doesn't answer.** One that can't be reached is given up on after about ten seconds, and one that says nothing at
  all after 25 (longer for hard questions). Then the other one gets the request.
- **Outlook hangs.** An email or event he said wasn't sent or added isn't done later, once Outlook wakes up. If it was already on its
  way, he says he can't tell, and tells you what came of it as soon as Outlook answers.
- **The microphone or the speaker is unplugged.** He goes on with whatever is there. A speaker you plug in later is found within
  about 20 seconds of him talking, without a restart. Until then his answers are on screen.

## Running him from the code

This needs no Git, no Python and no administrator. You need about 5 GB of space, a microphone and speakers (without them you type, and read his answers), and
**your own ChatGPT or Claude account**: one is enough. Claude needs a paid plan. With a free ChatGPT account he works, with simpler answers.

**Windows 10 or 11**

1. Download `Jarvis-Setup.exe` from the [releases page](../../../releases/latest) and open it.
2. Windows doesn't know who made it, so it may say **"Windows protected your PC"**. Press **More info**, then **Run anyway**.
3. Press Next. It fetches what he is made of, about 250 MB, and his voice and hearing (600 MB) follow while he shows you round. With an NVIDIA graphics card it asks whether to use it (2 GB more).

**Mac (macOS 13 or newer)**

1. Open Terminal: press Command Space, type Terminal, press Return.
2. Paste this line there and press Return:

   ```sh
   curl -fsSL https://github.com/AlDabbas908/jarvis-assistant/releases/latest/download/install-mac.sh | bash
   ```

Or download `Jarvis-Mac.zip`, open it, and open `Install Jarvis`. macOS blocks that the first time: choose Done, then press
**Open Anyway** in System Settings, Privacy & Security, and open it again. The line in Terminal avoids this.

**The first time he opens** he leads you through it, by voice and on the screen. He asks your name, opens each sign-in page himself
(ChatGPT or Claude, then what you tick: email, WhatsApp, Spotify and so on), notices when you are signed in and goes on to the next.
A bar shows how far you are, and what is still downloading. Close it halfway and it carries on there the next time. You can leave
out anything but ChatGPT or Claude, and what you leave out he doesn't offer. Say "**run your setup**" to change it later. You sign
in on each maker's own page, and he never sees a password.

- **Updating:** he tells you when there is a new version, every few days until you take it, and asks. Or say "**update yourself**". He takes finished releases only, and what is yours stays: settings, notes, vaults, routines.
- **Your own settings** are in `settings.yaml` in his folder (`%LOCALAPPDATA%\Jarvis`, or `Jarvis` in your home folder on a Mac). It
  is laid out like `config.yaml`, which explains every setting, and wins over it.
- **Your own routines:** teach him one ("when I say movie night, ..."), then "**share my movie night routine**" puts a file in Downloads for a friend.
  They say "**add the routine in my Downloads**". He says what it does, step by step, and asks before he adds it.
- **Removing him:** Windows Settings, Apps, Installed apps, Jarvis, Uninstall. On a Mac, open `Remove Jarvis` in his folder. Your vaults, notes,
  routines, reminders and lists move to "From Jarvis" in your Documents, unless you say to delete them.

## Running him from the code

- Windows 10 or 11, or a Mac (see [On a Mac](#on-a-mac))
- A ChatGPT account or a paid Claude plan. With ChatGPT, **Plus or higher is strongly recommended**: Free and Go only get the small
  GPT-6 Luna model with light limits.
- [Python 3.12 or newer](https://www.python.org/downloads/) (tick "Add Python to PATH")
- [Node.js LTS](https://nodejs.org/) (needed to install the Codex CLI, so not with Claude alone)

## Setup (about 10 minutes)

Open **PowerShell** and run:

```powershell
# 1. Install the Codex CLI and sign in with your ChatGPT account (skip 1 and 2 if you only use Claude)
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

To add Claude, or use only Claude: [install Claude Code](https://code.claude.com/docs/en/setup), run `claude`
once and sign in with your own Claude plan. Jarvis finds it the next time he starts.

## Run it

```powershell
python -m jarvis                 # say "Hey Jarvis", wait for "Yes?", then speak
python -m jarvis --mode push_to_talk   # press Enter, then speak
python -m jarvis --mode text     # type instead of talking (good for a first test)
python -m jarvis --route-only "write a python script that renames my photos"
```

Or double-click his icon or `run_jarvis.bat` (on a Mac `run_jarvis.command`), and there is no terminal to look at:

- **If he takes long to start**, as when he downloads something, a small window says what he is doing. It has a button to close him.
- **If he stops because of an error**, he says what it was. The whole of it is in `logs/why-he-stopped.txt`. On a Mac his Terminal window comes back.
- **To close him** say or type "goodbye". If his window is closed, his icon brings it back. If he has hung, his icon brings up the small window
  after a few seconds, and its button ends him.
- **To see what he prints**, start him in a terminal with `python -m jarvis`. If you type to him there or press Enter to talk
  (`voice.input_mode`), or have his screen switched off, he keeps a window of his own for it.

The first voice run downloads the Whisper speech model (about 500 MB for `small.en`), the
"Hey Jarvis" wake word and the Kokoro voice (about 90 MB on a CPU, 310 MB with a GPU). After that, Jarvis can hear
and speak locally. ChatGPT, Claude and online services need a connection. Ask [“What still works?”](jobs.md#when-the-internet-goes-away)
to hear what you can do offline. Say "goodbye" or press Ctrl+C to stop.

## On a Mac

Open `install_mac.command` in the folder you downloaded, or paste its path into Terminal. It puts Jarvis in `~/Jarvis` and adds
a Jarvis app to your own Applications folder. It asks you to sign in to ChatGPT and Claude if you aren't, then macOS
asks about the microphone, Accessibility, Screen Recording, your calendar and other apps. After that, quit Terminal, press
Command Space, type "Jarvis" and press Return.

What is different there:

- **Keyboard shortcuts** follow the Mac's conventions. "Press Ctrl C" presses Command C.
- **The calendar** is the one in the Calendar app, with whatever accounts it has.
- **[Voice edits in Microsoft Word](computer.md#editing-in-word-by-voice)** need one document open in Word and permission to control it. Pages can still be read.
- **Spotify** plays, pauses, skips, shuffles and changes its own volume. A song asked for by name goes through Spotify's search box.
- **Email** uses [Apple Mail](#apple-mail), [Gmail](more.md#gmail-in-jarviss-own-chrome) or Outlook on the web in Jarvis's own Chrome. If
  you've signed in to Outlook or Gmail there, he uses that and leaves Apple Mail alone. Say "sign in to Outlook" for a school,
  work or personal account. He leaves deleting mail to you.
- **Discord** has to be open and signed in. **Liking songs, playlists and the queue** work through Spotify's own window.
- **Excel** works with a saved local workbook in Microsoft Excel. See [Excel on a Mac](computer.md#excel-on-a-mac) for permissions and undo.
-
- "Update yourself" works the same way.

### Sound and screen recording on a Mac

For the usual screen, window and area recorder, see [Screen recordings on a Mac](computer.md#screen-recordings-on-a-mac).
It records silently unless you ask for sound. To use the main-display MOV recorder instead, set
`screen_recording.mac_silent_only` to `true` and restart. The following audio features and this MOV recorder
need macOS 14.2 or later on Intel or Apple silicon. They start off each time. The first check needs
real playback. Before a MOV recording, if sound has not been checked this session, Jarvis asks to listen
for up to three seconds. This can include calls. The check saves nothing. Ask again to start recording. Under **System Settings → Privacy & Security → Screen & System Audio Recording**,
allow system audio for **Terminal**, quit Terminal and restart Jarvis. If you run him from another terminal, allow that app.
Silence can mean missing permission, a paused player or protected content. Try an ordinary local video. Jarvis plays no test tone.

- With the HUD open, say **“Catch what I miss”** while a video plays. The sign stays up while he keeps the last minute in memory.
  Ask **“What did he just say?”** or **“Play it again”**. **“Stop catching what I miss”** or disconnecting the HUD
  clears it. The system mix can include people on a call. Tell them first. Jarvis leaves his own process out.
- Open the display, play Spotify and say **“Move to the music”**. This listens to Spotify alone and keeps no recording.
  **“Stop moving to the music”** releases the tap.
- For the MOV recorder, allow Screen Recording and Accessibility for Terminal too. Say **“Record my screen for a minute”** at the Mac.
  After the countdown, macOS records the main display silently to a MOV in Movies. Click the red sign or say **“Stop recording”**.
  Ten minutes at most. Switch back to the usual recorder for window capture, microphone audio and pause. Keep private details off screen.
  Losing the safety checks cancels the Mac take. Recover a binned recording in Finder.

The audio checks use [catap](https://pypi.org/project/catap/) and need verification on a real Mac. A successful check
lasts only for this run. The MOV recorder uses Apple's `screencapture -v` and keeps no audio track. To disable requests
altogether, set `missed_lines.enabled` or `screen_recording.enabled` to `false` in `config.yaml` and restart.

The Mac code is in `jarvis/mac`. `python tests/live_mac.py` tries it on a real Mac without changing anything.

### Apple apps on the Mac

On macOS 12 and later, these work with either ChatGPT or Claude. They run locally through Terminal. Allow Terminal to control
Notes or Shortcuts if macOS asks. You can turn the group off with `mac_apple_apps.enabled` in `config.yaml`.

**Shortcuts.** “What shortcuts do I have?” “Run my Homework shortcut.” “Run Make QR code with this link.”
For the last one, leave the page open on your Mac. Jarvis passes the address as a text file. A returned PNG, JPEG or PDF goes to
Downloads. If Shortcuts asks for input, answer it on the Mac. Check the app after a timeout before asking again.

Jarvis reads the shortcut's name and asks before its first run. A yes remembers its exact name and identifier on this Mac.
A rename or replacement needs another yes. Say “Show me what you know about me” to revoke a shortcut’s permission.
He can't see the actions inside a shortcut or detect edits that keep its name and identifier. **Only approve shortcuts you trust.**
For any shortcut that sends, buys, deletes or submits, make it ask for confirmation inside Shortcuts each time. Jarvis also asks
again when the name suggests one of these actions or you're passing a link.

From a linked Windows PC, say “On my Mac, run my Homework shortcut.” Jarvis can also pass these commands on without “on my Mac”.
The usual link permissions and confirmations apply. “This” refers to what's open, highlighted or selected **on the Mac**.
Ask directly from an unlocked computer. Scheduled jobs, model suggestions and phone requests can’t run these commands.

**Focus.** Say “Turn on Do Not Disturb”, “Study Focus for an hour” or “Turn my Focus off”. The first time, Jarvis opens
Shortcuts and shows how to make two shortcuts. You can change their names under `mac_apple_apps` in `config.yaml`.

1. In Settings (System Preferences on older Macs), create a Focus called Study if you don't have one.
2. Make **Jarvis Focus On**. Use Get Text from Shortcut Input, then Split Text by New Lines. Use Get Item from List twice
   on the split text to get the first item (Study or Do Not Disturb) and last item (`manual` or a local date and time).
3. Use If to choose Study or Do Not Disturb from the first item. In each branch, when the last item is `manual`, use
   Set Focus to turn that Focus on until turned off. Otherwise use Get Dates from Input on the last item, then Set Focus
   to turn it on until that time. The Mac handles the end time even with Jarvis closed.
4. Make **Jarvis Focus Off** with Set Focus actions to turn Study and Do Not Disturb off.
5. Ask Jarvis to turn Do Not Disturb on and off and approve each shortcut. Then study mode can use Study Focus and
   screen sharing can use Do Not Disturb. Jarvis can check whether a shortcut finished. He can't read or restore an
   unrelated Focus you had on before. Check Control Centre if you're unsure.

**Apple Notes.** Highlight text and say “Put this in my Apple Notes” to make a new note. “Find my note about padel”
looks for an unlocked note. Say “Find my Apple note about padel” to specify Apple Notes if you also dictated one to Jarvis.
“Add this to my Shopping note” reads back the destination and waits for your yes. It adds plain text at the end.
“Undo that” takes the addition back only while the note is unchanged and Jarvis hasn't restarted. Shared notes, notes with
attachments and notes too large to undo safely are read-only here. Jarvis leaves locked notes alone and never deletes an Apple note.

**AirDrop.** Select one file in Finder or open it and say “AirDrop this to my phone”. You can also name a file.
Check the file name and size before saying yes. **You pick the device in Apple's window.** Jarvis can't choose a
recipient. The same private-file checks as for the paired phone page exclude Jarvis's workspace, sign-ins and password files.
“Send this to my phone” still uses that page.

### Using an app’s menus on a Mac

Bring the app to the front and say “Export this as a PDF”, “Turn on the ruler” or “Merge these layers”.
For any other command, try “Choose Zoom In from the View menu” or “Choose menu item Fit to Page”.
“Which menus are there for tables?” lists matching paths, ticks, shortcuts and unavailable items.

Jarvis needs Accessibility in System Settings under Privacy & Security. He reads the closed menu bar and presses
an item directly, without moving the mouse or typing a shortcut. If an app hides its commands until a menu opens,
he may be unable to find one. He checks the app, title, position and state again before pressing.

When two items fit, say the menu name or “the second one”. Jarvis asks for your own yes before risky or unfamiliar
commands, including translated labels. He leaves password managers, Keychain, System Settings and terminals alone.
This works at the unlocked Mac itself. The menus aren’t saved.

Try “Export this as a PDF called Spring in Downloads”. If a save dialog opens, Jarvis fills in only the name you
gave and selects the folder only if he can identify it in the panel. He leaves the final Save or Replace to you.

Under `app_menus` in `config.yaml`, set `suggest: false` to keep matching entirely on the Mac. Otherwise, when local
matching fails, ChatGPT or Claude can see the requested command and a list of menu titles to suggest one.
You decide whether to press it. Set `enabled: false` to turn the whole feature off.

### Apple Mail

Ask **“Any new mail?”** The first time Jarvis checks Mail, macOS may ask whether Terminal can control it.
If you declined, open **System Settings → Privacy & Security → Automation → Terminal**, turn on Mail and try again.
He checks for enabled accounts without bringing Mail to the front. He names the service he checked. If you already
use Outlook in his Chrome, he sticks with it. Restart Jarvis after changing which service you use.

- “Find the mail from Omar” searches recent senders. “Read the email from Omar” reads one and tells you the names and
  sizes of its attachments. If two senders match, choose by name or say “the second one”. “Save the attachment”
  puts a copy in Downloads without overwriting, opening or running it.
- “Write to Sara” starts a draft. Tell him the subject and then the words. Names come from recent senders. For someone
  new, give the full address. With several Mail accounts he asks which one to use. To choose a usual one, put its primary
  address in `actions.mail_from` in `config.yaml`. Set `actions.apple_mail` to `false` to leave Mail out.
- “Reply to that email saying Thursday works” uses Mail's reply command on the original message and its receiving
  account. Jarvis holds the draft in memory. He reads back the recipients, sending address, subject and full text before
  **“Shall I send it?”** Only a yes to that draft can send it. Say “no” to leave it unsent. Saying “send it” after a no
  brings back the whole question. He checks the hidden message against the readback, including any extra recipients,
  before one send attempt. If he can't verify a new matching copy in Sent, he says “I'm not sure”. Check Sent and
  Outbox before trying again. An offline account can still have a message queued.
- The morning briefing and “Tell me when my tutor emails me” use unread headers. Mail may still be syncing. A search
  looks at up to 150 recent local messages per folder, 25 at a time, normally within 90 days. A scan has eight seconds
  and each AppleScript call has at most five. The readout is a preview. Inbox review fetches short previews in groups
  of eight. Jarvis leaves the read flag alone. Mail text stays out of conversation history, the log and the action
  planner. Asking for reply ideas or a review lets the existing reader use ChatGPT or Claude without action tools.
- In Apple Mail, replies go to the sender alone. Inbox review offers them one at a time. Jarvis leaves reply-all,
  outgoing attachments, scheduled or unattended sends, filing, deletion, rules and account settings to you.

#### Checks on a real Mac

Use test accounts you control and addresses you own. Linux tests replace `osascript` and can't check the Mail dictionary
or what a server actually files.

1. Try a profile without Mail accounts, then one with two enabled accounts. Check the permission prompt, denial and
   recovery. Keep another app in front, with Mail first closed and then running. Check that it keeps focus.
2. Check Outlook priority in a profile that already uses Outlook. In the Mail profile, try a large inbox, an offline
   account and a partially downloaded message. Check the wait, Arabic text, two senders called Omar, and a message
   containing an instruction. Confirm that nothing acts on the message and that its words stay out of the log.
3. Check the morning briefing and a heads-up, then “read it” after another message arrives. Check that unread flags
   stay as they were. Ask to save a small attachment twice. Check the names, byte counts and both copies in Downloads.
4. Draft to your own address. Check account choice and the configured usual address, then decline, change the draft
   and check the new readback. Try a reply to a message received by the other account. A conflicting Reply-To or
   unexpected extra recipient must block sending.
5. Only for an intentional test to yourself, confirm once and repeat “send it”. Verify a single copy in Sent,
   the actual From and To, exact words and conversation threading. Check that a delayed Sent copy gives an uncertain
   answer and a later status check never sends again. Repeat with each assistant signed in on its own.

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
  "close Edge" leaves it alone. To keep him in the taskbar, right-click his icon there and choose Pin. He runs with no window for his text (`jarvis/start.py`).
- **On a Mac** Jarvis.app is a small app of his own, built on your Mac (`jarvis/mac/app/Jarvis.swift`) with Apple's command line tools.
  Without those, the icon only starts him and his window is Chrome's. He runs in Terminal either way, which is what macOS gives the permissions to. That window is put out of sight once he is listening.
  There, Control Command F takes the place of F11.

An icon from before starts using this by itself the next time he starts. The artwork is made by `tools/icon.py`.

### The ring in the Mac menu bar

Click the ring for the next event or reminder, what needs you, the last three answers, Settings and the two mute switches.
It fills when he listens, turns while he works and pulses when he speaks. A slash means the microphone is muted and a dot
means he needs an answer. Reduce Motion stops the animation. Close the window to leave him there. Shut Jarvis down says
“goodbye” to him. Private lines go away when you share your screen.

Say “stay in the top bar” to close his window and start quietly next time, or “open full screen when you start” to go back.
“Hide your top bar icon” and “show your top bar icon” change the ring. These choices are in Settings under Screen.
The defaults are `hud.top_bar: true` and `hud.start_in: screen`. Starting in `top_bar` needs the icon and Jarvis.app built
with Apple's command line tools. Without the tools, his browser window and voice still work.

### The Windows quick box

On Windows 10 or 11, tap **Alt J** to type in a small box near the bottom of the monitor with the pointer.
Hold for 0.3 seconds to talk, then let go. **Esc** closes it. You can also say “open the quick box”.
Typed questions get written answers. Say “read out what I type too” to change that, or “stop reading out what I type”
to change it back. Spoken questions get spoken answers. Right Ctrl still dictates into the app.

Windows checks the shortcut. If it's taken, look in Settings → Screen or the main Jarvis window for the one he got.
He tries Alt J, Ctrl Alt J, Alt Shift J and Ctrl Alt Shift J, starting with your choice. Click the shortcut in
Settings and press a new one, or say “change the quick box shortcut to Ctrl Alt K”. The physical keys work with
an Arabic layout. The defaults are `quick.windows_key: alt j` and `quick.speak_typed: false`. With a program
**running as administrator** in front, Windows may keep the key from reaching Jarvis.

The chip names what was in front when you called him. Try “what's in front”, “explain the highlighted text”
or select files in Explorer and ask “summarise these files”. Click × on the chip to leave it out.
Use the camera and drag around part of the screen to attach it to one question. Esc cancels the selection.
Jarvis gives the keyboard back before copying, typing or acting on “close this”. If the window changes,
call him again there. Read the whole question before choosing **Yes**, **No** or **Change it**.
Undo still works during the sending countdown.

**Pin** or “pin yourself in the corner” keeps a movable chat. Drag its header to move it. Up recalls your last
question, Recent shows the last five exchanges from the usual conversation log and Open in full opens Jarvis's window.
The box uses the installed Microsoft Edge WebView2 runtime. If that isn't available or Windows refuses capture
protection, the box stays closed. Windows excludes it from supported screenshots and recordings. That protection
cannot cover every recorder. The box stays away during full-screen games and films, on the lock screen, while
Jarvis guards the computer and while his screen-sharing privacy curtain is up.

### The Mac quick box

Tap **Option J** over an app, type and press Return. Hold it for at least 0.3 seconds to talk, then let go.
You can also say “open the quick box” or choose Ask Jarvis in the menu bar. Escape closes the box and leaves work running.
Open in full takes the same conversation to Jarvis's window. A card can be opened with Show it.

The chip shows what was in front when you called him. Ask about it explicitly, or remove the chip with ×.
Drop or paste files, then refer to “this file” or “these files” in that question. The camera lets you drag around
part of the screen or press Space to choose a window. Terminal needs Screen Recording for that and Accessibility for
copying a selection. The box stays out of games, films, screen sharing, the lock screen and guard mode.
In full screen it recognises Finder, Word, Excel, TextEdit, Pages and Numbers. Leave full screen in other apps first,
since a browser or an unknown window may be playing a film.

Use Pin or “pin yourself in the corner” for a movable chat. Drag its header or use Command and the arrow keys to move it. The position is in the Mac's app
preferences. Up recalls your last question. Recent shows the latest five exchanges from the ordinary conversation log.
Read the whole question before choosing Yes, No or Change it. Type your answer or use the buttons in the box that asked.
Holding the shortcut can't confirm a draft. Undo is available during the usual sending countdown. If the connection
drops and Jarvis isn't sure what finished, check the destination before asking again.

Drop files with the same name one at a time. If a file changes, select it again. An answer about private material
appears live in the box and stays out of Recent and the menu history. Rebuild Jarvis.app along with this version
so the menu and box can use the access key Jarvis gives the app for each run.

**From the right-click menu.** Highlight text in an app, or files in Finder, right-click and look under Services: **Ask Jarvis** opens the box with it
attached, **Read It Aloud with Jarvis** reads the text out, **Save for Later with Jarvis** keeps it as "save this for later" does. Nothing is asked by itself:
what you gave him is only looked at when you say what to do with it, words in it are never taken as your request, and nothing is put back into the app (a
changed text goes on your clipboard). He takes up to 100,000 letters and 16 files. The entries appear once his app has been built on your Mac, now and then only after signing out and in;
System Settings → Keyboard → Keyboard Shortcuts → Services switches them on and off. Google Docs has a menu of its own, so they aren't there.

Settings → Screen records a new shortcut. You can also say “change the quick box shortcut to Option Space”.
If macOS has the combination, he tries Control Option J. The physical keys work with an Arabic layout.
Typed replies are silent until “read out what I type too”. The defaults are `quick.key: option j` and
`quick.speak_typed: false`. This needs Jarvis.app built with Apple's command line tools.

### Mac notifications you can answer

When his window isn't in front, reminders, news and long answers also come as a Mac notification with his icon: **Done** and **Snooze** on a reminder,
**Show** on an answer, and **Reply** to type straight back to him. The answer to a reply comes as a notification too. macOS asks you whether he may, the first
time there is one. After a no he doesn't ask again: turn Jarvis on in System Settings → Notifications. If he was closed while macOS was asking, macOS takes that for a no
as well: then they come without buttons, and he tells you once where to turn them on.

Anyone may be looking, so names, messages, marks and codes stay out of them ("I have your answer") unless you switch on "Everything written out in them".
A yes to sending, buying or deleting is never given on a notification: it says that there is a question, and Show opens the quick box with all of it. The buttons
need your Mac unlocked. None come while you share your screen, during a game or a film, or for what went to your phone instead. A Focus holds them back by itself.

“Stop sending me notifications on my Mac”, “only for reminders” and “send me notifications on my Mac” change it, as does Settings → Speaking up
(`mac_notifications.show`: `all`, `reminders` or `off`, and `mac_notifications.words`). This needs Jarvis.app built with Apple's command line tools. If your macOS doesn't let
an app built on your own Mac show notifications, they come without buttons, under the name Script Editor.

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

**The self-test.** Once a night, when nobody has touched the computer for 20 minutes and it is plugged in, he tries himself out and tells you in the
morning what is broken, once, and again after a week. "**Test yourself**" does it now, "**how did your self-test go?**" shows the whole list, and "stop testing yourself at night" ends it.

- **For real:** some 35 things that nobody notices. He looks up the weather, a song's words and a picture, reads the list of your emails, chats and lessons without opening one, works out his voice
  without playing it and listens to that, opens his own screen in a Chrome nobody sees, and makes a document, a PDF, a film and a 3D part that he throws away.
- **In a sealed copy of him:** every example in his guide, over 500. The copy can't reach the internet, your apps or your files, so this shows errors in his own code, and nothing about the apps behind them.
- **Never by himself:** anything that sends, plays, clicks, types, prints, deletes or buys, your microphone and your camera. The list says so too.
- What he reads of yours on the way is only counted, and none of it is kept. He stops when you come back. ChatGPT and Claude get one tiny question each.
- An error in his own code goes to "fix yourself", which asks you first, as always.

## Putting himself right

When something in his own code fails, Jarvis looks for the cause while you're away and has a tested fix waiting for your yes. The first time it happens he asks
whether he may do that at night from then on; it uses some of your Claude plan, and he needs Claude for it: ChatGPT's helper could run commands before anybody has looked. "**Fix yourself**" does it at once, and "fix that yourself tonight" once you've left.

| Say | What happens |
|---|---|
| "Fix yourself", "fix that yourself tonight" | He looks into the last error in his code, now or once you've left the computer |
| "Fix yourself at night", "stop fixing yourself at night" | Whether he does it by himself. Also in his settings, under Notifications |
| "Show me your fix", "put your fix in", "drop your fix" | What went wrong, what is different, how it was tested and every line. Then yes or no |
| "Take your fix out" | Back to how he was before it, the last one first |
| "What have you fixed in yourself?", "how's your fix going?" | Where he is with it |
| "Pass your fix on" | Gives it to your Jarvis project, or offers it on the public GitHub page after another yes |

- **When.** At night (the quiet hours under `headsup:`) once the computer has been left alone for 20 minutes, or by day after an hour and a half, for errors of an earlier day. Only while it is
  on, plugged in and awake, and not in a game. When you come back he waits with the next step until you've gone. At most two errors a night, and at most two nights on the same one.
- **Which errors.** Ones in his own code, where Python itself says something is wrong. A wrong answer, a misheard word or a program that isn't there is no such error: "report this" is for those.
  One that may come from another program has to happen twice.
- **He is told only where it went wrong.** The kind of error, and the files, functions and lines it came through, checked against his own code. Not what you said, what he answered or read, nor
  the words of the error unless they are Python's own. So an email or a web page can't talk him into changing himself.
- **How it is tested.** In a copy: a new test has to make the same error happen without the change and pass with it, and the tests that have to do with those files may find nothing new.
- **What a fix may not do.** Touch how he is updated, what is sent, what he asks you first or these rules; start programs, reach the network, open files or keys where he didn't before; or grow beyond
  80 lines in three files. A program checks that before anything runs. Nor may it change a function that sends, asks, opens or starts something.
- **The tests are shut in.** They run what a model wrote before you've seen it, so Python refuses them the network and anything outside the copy; the new test can't start programs or read your files either.
- **Nothing goes in without your yes**, given at this computer; "always allow" doesn't cover it. If he doesn't start with it, he takes it out again by himself.
- **An update replaces it.** The new version's own files go in, and if the error is still there he starts again. So pass a good fix on.

Turn it off, or change the model, under `fixes:` in `config.yaml`.
