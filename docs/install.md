# Installing him

How to install, update and remove Jarvis, and what to do when something doesn't work.

[All pages](README.md)

## With the installer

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
  by hand: `python tests/live_start.py`). He takes the newest version that passed and never one that failed. If GitHub hasn't
  checked it an hour after the merge, because the free minutes are used up, he tries it himself as below.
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
"Hey Jarvis" wake word and the Kokoro voice (about 90 MB on a CPU, 310 MB with a GPU). After that it all works offline except the
ChatGPT calls. Say "goodbye" or press Ctrl+C to stop.

## On a Mac

Open `install_mac.command` in the folder you downloaded, or paste its path into Terminal. It puts Jarvis in `~/Jarvis` and adds
a Jarvis app to your own Applications folder. It asks you to sign in to ChatGPT and Claude if you aren't, then macOS
asks about the microphone, Accessibility, Screen Recording, your calendar and other apps. After that, quit Terminal, press
Command Space, type "Jarvis" and press Return.

What is different there:

- **Shortcuts** you name are taken as the Mac's: "press Ctrl C" presses Command C.
- **The calendar** is the one in the Calendar app, with whatever accounts it has.
- **Spotify** plays, pauses, skips, shuffles and changes its own volume. A song asked for by name goes through Spotify's search box.
- **Email** is Outlook on the web, for a school or work account, read in Jarvis's own Chrome with no window showing. Say
  "sign in to Outlook" once and type your password in the window that opens. He can check, search, read, write and reply, save
  what's attached, and speak up about an email. He can't delete one, because Outlook on the web would delete the whole conversation.
- **Discord** has to be open and signed in. **Liking songs, playlists and the queue** work through Spotify's own window.
- **Not on a Mac**, and he says so: the hologram moving to the music.
- "Update yourself" works the same way.

The Mac code is in `jarvis/mac`. `python tests/live_mac.py` tries it on a real Mac without changing anything.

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
