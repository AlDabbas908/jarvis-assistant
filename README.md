# Jarvis

**A voice assistant that lives on your own computer and gets things done.** Say "Hey Jarvis", ask for what you want, and he does it:
writes the email, finds the file, messages your friend, plans your day or explains the diagram, and shows it on a screen of golden light.

![Jarvis has written an email, reads it back and asks before he sends it](docs/img/email.jpg)

- **Runs on the plan you have.** He uses your own ChatGPT or Claude account through their makers' own programs (Codex and Claude Code). No API key and no extra bill.
- **Hears and speaks on your computer.** The wake word, speech recognition and his voice are free and work offline.
- **Asks before it matters.** He waits for your yes before he sends, deletes or buys something, and "undo that" takes back most of the rest.
- **Windows and Mac**, and your phone, iPad, watch or car when you're away from them.

[Install](#install) · [What he can do](#what-he-can-do) · [Your privacy](#your-privacy) · [Good to know first](#good-to-know-first) · [The whole guide](docs/README.md)

## What he can do

| Ask him | More |
|---|---|
| "Email Leo that I'll be ten minutes late", "any emails from Sara?", "move padel to 6" | [Your computer, email and calendar](docs/computer.md) |
| "What did Sam say on WhatsApp?", "send it at 6", "find a time for dinner with Leo and Sara" | [Messages](docs/messages.md) |
| "Good morning", "remind me to call mum at six", "every Sunday at 6, check my email", "when should I leave?" | [Your day](docs/day.md) |
| "Quiz me on chemistry", "what do my notes say about ionic bonding?", "take notes on this lesson" | [School and studying](docs/school.md) |
| "Plan my exam season", "mark my past paper", "practise Spanish with me", "make me a 10 minute episode on enzymes" | [School and studying](docs/school.md) |
| "While I'm out, put my receipts in a spreadsheet", "plan my weekend in Aqaba", "send the legion to find me a gaming PC" | [Jobs he does for you](docs/jobs.md) |
| "Find me this cheaper", "where does he explain torque?", "put subtitles on this" (subtitles on Windows) | [Your computer](docs/computer.md) and [his screen](docs/screen.md) |
| "Make my highlight reel", "house party protocol", "join my Discord call" | [Your computer](docs/computer.md), [his screen](docs/screen.md) and [Messages](docs/messages.md) |
| "What does this error mean?", "show me how to turn on dark mode", "take apart a jet engine" | [His screen, and yours](docs/screen.md) |
| "Walk me through making pancakes", "design me a phone stand", "make me a grade calculator", "follow the Madrid game" | [His screen, and yours](docs/screen.md) and [Your computer](docs/computer.md) |
| "Which of these has the longest battery?" on any web page, "finish this", "save this for later" | [His screen, and yours](docs/screen.md) and [School and studying](docs/school.md) |
| "Make me a memory palace on ionic bonding", "build me a world where the mountains are glass", "scan this" (on your phone) | [School and studying](docs/school.md) and [his screen](docs/screen.md) |
| "I want to hum something", "hold my place", "sort my screenshots", "clean up my tabs", "make this game run smoother" (Windows) | [Your computer](docs/computer.md) |
| "Guard my PC", and "what was on my screen 10 minutes ago?" once you have said "keep my screen" (that one on Windows only) | [Your computer](docs/computer.md) |
| "Connect my phone", "come to my iPad", "set yourself up in my car" | [Your phone and your other computer](docs/devices.md) |
| "Hey Friday", "Hey Edith", "put the glasses on" (on your phone, to name what its camera sees) | [His screen, and yours](docs/screen.md) and [your phone](docs/devices.md) |
| "Play some jazz", "clean up my Downloads", "turn these into one PDF", "why is my PC slow?" | [Your computer](docs/computer.md) |
| "When I say movie night, ...", "watch me do this", "use my slides skill on this" | [Teaching him](docs/computer.md#show-him-once) and [ChatGPT and Claude](docs/models.md) |

Ask him "**what can you do?**" and he shows you, with things to click.

| | |
|---|---|
| ![A supply and demand diagram he draws while he explains a tax](docs/img/whiteboard.jpg) | ![A jet engine in golden light, taken apart, with each part named](docs/img/engine.jpg) |
| "Explain how an indirect tax works" | "Show me a jet engine. Take it apart" |
| ![A chess board of light, with his opponent in blue](docs/img/chess.jpg) | ![A globe with the way from Amman to London](docs/img/globe.jpg) |
| "Ultron, play me at chess" | "How far is London?" |

## Install

You need Windows 10 or 11, or a Mac with macOS 13 or newer, about 5 GB of space, a microphone and speakers (without them you type, and read his answers), and your own **ChatGPT or
Claude account**. One is enough. Claude needs a paid plan. A free ChatGPT account works, with simpler answers.

**Windows**

1. Download `Jarvis-Setup.exe` from the [latest release](../../releases/latest) and open it.
2. Windows may say "Windows protected your PC", because the installer isn't signed. Press **More info**, then **Run anyway**.
3. Press Next and let it finish. He opens, and leads you through the rest by voice.

**Mac**

1. Open Terminal: press Command Space, type Terminal and press Return.
2. Paste this line there and press Return:

   ```sh
   curl -fsSL https://github.com/AlDabbas908/jarvis-assistant/releases/latest/download/install-mac.sh | bash
   ```

He opens each sign-in page for you, and you sign in on the maker's own page, so he never sees a password. Leave out what you don't use.

To update him, say "update yourself". For removing him, running him from the code, and what to do when something doesn't work, see
[Installing him](docs/install.md).

## Your privacy

- **There is no Jarvis server**, no account with us and no tracking. What he knows about you is kept in files on your computer.
- **What you say is turned into text on your computer.** The text goes to ChatGPT or Claude under your own account when he needs a model
  to answer, along with your notes about people and places and what he remembers about you. The time, timers, music and many other things need no model.
- **Your email, calendar and messages** are read for what you ask, for your daily briefing, and for what you switched on, such as "tell me when
  Leo writes". What he reads may go to ChatGPT or Claude when you ask about it.
- **A picture of your screen** goes there only when you ask about what you see, have him use the screen, learn something on it or finish what is on it, or ask him to
  explain what you saved for later. "Keep my screen" and sorted screenshots stay on your computer, and so does a webcam photo of whoever touched it.
- **In a Discord call** he first says that he listens. Speech becomes text on your computer, and what is said to him goes to ChatGPT or Claude.
  Nobody in the call can reach anything of yours.
- **He keeps a log of your requests** on your computer for two weeks, to find out what went wrong. Don't share that folder.
- **Reporting a problem** is up to you: he shows you every word first, and it is public.

Each page of the [guide](docs/README.md) says what a feature reads, keeps and sends.

## Good to know first

- **He's a hobby project and he's new.** He has been used most on Windows. The Mac version does less and has been tried less.
- **Much of what's newest hasn't met the real thing.** As of version 1.2.0, the iPhone, iPad, Apple Watch and car, the Discord call and planning
  with friends' Jarvises were tried with stand-ins, not on real devices or with real people. So were many other new features, such as live
  subtitles, price hunting, guarding your PC and scanning. Tell him "report a problem" when one goes wrong.
- **Phone, iPad, watch and car** need [Tailscale](https://tailscale.com/download), which is free, and your computer switched on.
- **He uses up your plan.** Every request to ChatGPT or Claude counts towards your own limits.
- **He makes mistakes.** He can mishear, and models get facts wrong. Listen to what he reads back before you say yes.
- **Watch him when he uses the mouse and keyboard himself.** There, asking before he sends or buys relies partly on the model noticing. Press
  Esc to stop him, or move the mouse and he waits until you are done with it.
- **English first.** He also speaks Spanish, French, German, Italian, Portuguese and Arabic once you switch them on, though he mishears
  Portuguese and Arabic more.
- **Some things need a certain app.** On Windows, email and the calendar need the classic Outlook, not the new one. Timetables and
  homework come from Toddle, if your school uses it.
- **Keep it personal.** Everyone needs their own account and their own Jarvis. See [Honest limits](docs/models.md#honest-limits).

## Help, ideas and changes

- **Something wrong, or an idea?** Say "report a problem" or "I have an idea for you", or [open an issue](../../issues/new/choose).
- **Want to change something?** See [CONTRIBUTING.md](CONTRIBUTING.md).
- **Found a security problem?** Please report it in private: see [SECURITY.md](SECURITY.md).

## How he works

```
your voice ─► "Hey Jarvis" and speech to text    on your computer: openWakeWord, Whisper
           ─► which model suits this?            a quick look, on your computer when it's obvious
           ─► ChatGPT or Claude                  your own plan, through Codex or Claude Code
           ─► his voice, his screen, the job     on your computer: Kokoro, and a fixed list of actions
```

He is written in Python. For anything on your computer, the model only picks from a fixed list of actions, and Jarvis carries them out.
Every setting is explained in [config.yaml](config.yaml).

## Licence, and whose names these are

Jarvis is free software under the [GNU General Public License, version 3 or later](LICENSE). The fonts, voices, models and data he uses
have licences of their own: see [NOTICE.md](NOTICE.md). One of them, the "hey jarvis" wake word model, may not be used commercially.

This is a hobby project by a fan. It isn't made by, approved by or connected with Marvel, Disney, OpenAI, Anthropic, Spotify, WhatsApp,
Discord, Microsoft, Apple, Toddle or anyone else named here. Their names and trademarks are theirs.
