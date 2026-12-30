Jarvis is a voice assistant that lives on your own computer and gets things done. Say "Hey Jarvis", ask for what you want, and he
does it.

## New in this version

- **Jobs go on when Claude's limit is hit:** long jobs and skills move over to ChatGPT, if you have both. You can also say "use ChatGPT for it". What only Claude can do waits for Claude.
- **Long WhatsApp messages in answers:** he now goes by the whole message when he answers, looks something up or does a job. Some places used only the first part. If he couldn't get all of one, he says so.

+ **From 1.7.0, if you missed it:** black out private details, "show me first" before a job, a locked backup of what he knows, buttons on your phone, and moving your work to your other computer.
+ **On a Mac since 1.7.0:** Apple Mail, editing in Word and Excel by voice, and the live wallpaper.

For jobs on ChatGPT he needs a recent Codex, OpenAI's own program. If yours is too old, he uses the one in the ChatGPT app or fetches one
from OpenAI's page on npm once, about 160 MB, and leaves yours alone. Jobs on ChatGPT haven't been tried on a Mac yet. Tell him "report a
problem" if something goes wrong.

Already have him? Say "update yourself". What is yours stays.

## Install him

You need Windows 10 or 11, or a Mac with macOS 13 or newer, a microphone and speakers (or type to him), 5 GB of space, and your own **ChatGPT or Claude
account**. One is enough. Claude needs a paid plan. A free ChatGPT account works, with simpler answers.

**Windows:** download **`Jarvis-Setup.exe`** below and open it. If Windows says it protected your PC, press **More info**, then **Run anyway**.
It says that because the installer isn't signed, which costs money every year.

**Mac:** open Terminal (press Command Space, type Terminal, press Return), paste this line and press Return:

```
curl -fsSL https://github.com/OWNER/NAME/releases/latest/download/install-mac.sh | bash
```

He then opens by himself and leads you through the rest by voice: your name, your accounts, and whether you can hear each other. It takes
about ten minutes, most of it downloading. You sign in on each maker's own page, so he never sees a password.

## What he can do

+ **Email, calendar and WhatsApp:** he writes, reads out and sums up, and waits for your yes before he sends, unless you turn on "always allow".
+ **Whole jobs while you're away:** he asks what he needs first, works through it, and tells you how it went. Documents, slides, spreadsheets and forms too.
+ **Your day:** a morning briefing, reminders, timers, and jobs that repeat.
+ **Your computer:** finds files, opens and arranges windows, plays your music, tidies your Downloads, or uses the mouse himself.
+ **Studying:** quizzes you, answers from your own notes, and draws while he explains.
+ **Your own routines:** teach him one by saying it or by showing him once.
+ **Other languages:** Spanish, French, German, Italian, Portuguese and Arabic, though he is best in English.

Ask him "what can you do?" to see it all, or read [the guide](https://github.com/OWNER/NAME/blob/main/docs/README.md).

## Good to know first

He is a hobby project and he is new, so expect rough edges. He has been used most on Windows, and the Mac version does less. On Windows,
the calendar needs the classic Outlook, and WhatsApp needs Google Chrome. Every request counts towards your own ChatGPT or Claude limits. He can mishear and get
facts wrong, so listen to what he reads back before you say yes.

There is no Jarvis server and no tracking. What goes to ChatGPT or Claude, and what stays with you, is under
[Your privacy](https://github.com/OWNER/NAME#your-privacy).

**Something wrong, or an idea?** Tell him "report a problem", or [open an issue](https://github.com/OWNER/NAME/issues/new/choose).

The other files below are for him and for checking: you don't need them.
