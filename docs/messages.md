# Messages

WhatsApp and Discord: writing, reading, and who is waiting for you.

[All pages](README.md)

## Messaging people on WhatsApp and Discord

- "Message Abbas on WhatsApp that padel is at six." He reads back who it's for and what it says, and sends it when you
  say yes. "Make it seven" rewrites it, "no" drops it.
- "Tell Omar on Discord I'm on my way." He opens the chat in the Discord app, types it and reads it back, and **you
  press Enter**. Discord [bans personal accounts that programs send from](https://support.discord.com/hc/articles/115002192352),
  so he doesn't. He types only once he has checked whose chat is open, and leaves a half-written message of yours alone.
- He finds people by name in WhatsApp's own chats and contacts. If a name fits two people he asks which. Only when nobody
  fits does he ask what name they're saved under, or for their number.
- **A few seconds to change your mind:** after your yes, a WhatsApp message or an email waits five seconds before it goes, with a
  strip at the top of the screen saying who it is for. Say "undo", "wait" or "no", press Esc or click **Undo**, and nothing is sent.
  He keeps what you wrote: "send it" still sends it, and "no, make it six" changes it. "Yes, send it" again sends it at once.
  `messages.undo_seconds` sets how long, 0 for no wait. There is no wait for something you ask from your phone. On a Mac, Esc also
  reaches the app you are in.
- **A second pair of eyes:** before he asks "Shall I send it?" he looks once for the mistakes people make, in messages, emails and work
  for Toddle, and says so if he finds one: nothing attached though it says so, another subject's file, an older version ("use the
  newer one" swaps it), changes in Word that aren't saved, "Friday the 7th" when the 7th is a Thursday, a day or time other than you
  said or than your calendar has, "Hi Sara" on its way to Omar, or the other Omar being the one who has just written. If all is well he says nothing. "Yes" still
  sends it as it is. It is done on this computer without asking ChatGPT or Claude, and nothing is kept.
  `messages.second_look: false` switches it off.
- He keeps who he messaged in `contacts.md`, which you can edit, so next time he doesn't search. It is never committed or
  put in what he sends to ChatGPT or Claude, but what you say to him is part of the conversation like anything else.
- **WhatsApp needs linking once.** It goes through WhatsApp Web in Jarvis's own Chrome (or for a number, WhatsApp's
  [click to chat](https://faq.whatsapp.com/5913398998672934) links). The first time, he opens a code to scan with your
  phone (WhatsApp, Linked devices). After that it all happens with no window.
- Loading WhatsApp is most of the wait, so he starts on it as soon as you mention it, and while you decide whether to send. It then
  stays open for three minutes for whatever you ask next, with no chat open, so nothing new shows as read. That takes about 650 MB of memory.
- After sending he finds the message in the chat and says how far it got: delivered (two ticks), sent but not on their
  phone yet (one tick), or still on this PC. If he can't find it he says so, and never sends it again by himself.
- WhatsApp doesn't allow bulk or automatic messages. He sends one message at a time, to one person, after your yes, and
  has no way to do more. It still isn't an official way to send, so if you'd rather not, set `messages: whatsapp: false`.
- He can't message groups.

## Sending a message later

- "Message Omar on WhatsApp tomorrow at 9 that padel is at six", or "send it at 6" when he has just read a message or an email back to
  you. He says who it goes to, when, and every word, and sets it only after your yes. For an email that is the finished email itself.
- "What's waiting to go?", "make it 8", "cancel the message to Omar", "change the message to Omar to say it's at seven", "send it now".
  New words are read back for a new yes, and until then the old ones don't go by themselves.
- **He has to be running at that time.** If the computer was off or asleep, or it couldn't be sent within fifteen minutes, it isn't sent
  late: he reads it out and asks first. One you never answer stays in the list for two weeks and never goes by itself.
- **It goes once.** Before sending he notes down on the disk that he is about to. If he is cut off right then, he tells you to check, and
  doesn't try again.
- **To the person you said yes to.** He keeps the very chat, number or email he read out, and looks nobody up again.
- **On two computers** that share his memory, both list it and either can move or cancel it, but only the one you set it on sends it. Neither the
  number nor the email address is passed on. If that computer seems to be off when one was due, the other one tells you.
- **Discord** doesn't let programs send for you, so at the time he offers to put it in the chat, and you press Enter.
- An email waits in your Drafts (on a Mac, in Jarvis's own folder). If you change or delete it there yourself, he doesn't send it and says so.
- It is kept in the workspace folder. Switch it off with `send_later: enabled: false`.

## Reading your WhatsApp

- "Any new WhatsApps?" says who wrote and what, busy groups in a few words. "What did Abbas say?" is about one person or group.
  He sums up what they wrote, and the messages themselves are on the display. Only a few words, like "yes, two left", are said as they
  are. For the rest say "read it out word for word". Emoji and links are never said: a link is just "a link".
  "Did my message to Abbas arrive?" or "has Abbas read it?" checks the ticks. New ones are also in your daily briefing.
- After that, ask about it in your own words ("did he say which IA is left?") or say "any earlier messages?" to go further
  back, a few at a time. He can only name photos.
- "What did Omar say in his voice message?" In voice mode he listens silently on this computer, in English, Arabic or both,
  for up to ten minutes per message. He gives you the point and shows who sent it, when and how long it was. Try "what
  time did he say?", "the one before", "both" or "show me every word". He asks before opening an unread chat and again
  if getting the sound could mark it as played. Jarvis saves no audio. Only the transcript goes to a model with no tools
  for the summary or your question. He clears the words and card after two minutes or when you move to another chat.
- **Read ticks:** what is new comes from WhatsApp's list of chats, so nobody sees that you've read it. That list only has the
  last message of each chat. If someone sent several, he tells you the last and asks before opening the chat for the rest,
  because then they can see you've read them.
- **Privacy:** he looks only when you ask, when you ask for a briefing, or for people you picked (below), with no window. The messages are said and shown on
  the HUD, and don't go into the logs, his memory or the lock screen. To sum messages up, also for the briefing and heads-ups, or to answer a
  question about a chat, they are sent to Claude or ChatGPT. Asking for them word for word sends nothing. Nothing written in a message is ever taken as an instruction. Switch it off with `messages: read: false`.

## Who needs a reply, and what to say back

- "Who needs a reply?" looks at WhatsApp and your email from the last four days, picks out who is really waiting for something
  ("ok thanks" isn't), and has a reply written for each. Then one at a time: "yes" to hear it, "yes" again to send it, "skip" for
  the next, or "make it shorter". "Which emails do I need to reply to?" and "who am I ignoring on WhatsApp?" look at only one.
- Where the answer is something only you know ("are you coming?"), he asks you instead of guessing.
- "What should I say back?" after he has read you a message or an email, or "what should I say back to Omar?", gives you three
  replies. Say "the second one", "something funnier" or "tell him I'm in class". He reads it back before it goes.
- **Read ticks:** he never opens a chat that has something new in it, so with several new messages he goes by the last one. Emails
  stay unread.
- **Privacy:** he looks only when you ask. ChatGPT or Claude gets those messages to write the replies, with no tools to act on
  them. They aren't kept in his log or his memory. Groups and muted chats are left out, and so is Discord.
- On a Mac the email is read in Outlook on the web, where he goes by the start of each email that the list shows.
- `replies:` in `config.yaml` sets how many days back, or switches it off.

## Finding a time that suits everyone

- "Find a time for padel with Omar and Sara this week." He picks up to three times when you're free (calendar, lessons, trips),
  and reads you the WhatsApp message. Each person's goes only after your yes to that one, with the usual seconds to undo it.
  Days and lengths work too: "on Friday or Saturday evening", "for two hours". "Not Friday" or "make it friendlier" changes it.
- When they have all answered he says what works, puts it on your calendar after a yes, and offers to tell each of them. If nothing
  suits everyone he goes by the times they suggested, or looks for others. "Any news on padel?" says who has answered.
- **Read ticks:** he goes by WhatsApp's list of chats, which nobody sees. If someone sent several messages and he has only seen the last,
  he asks before opening the chat.
- **Privacy:** ChatGPT or Claude gets what those people wrote after they were asked, with no tools to act on it. Their words aren't kept.
  While he waits, WhatsApp stays open out of sight on the computer you asked on. `find_time: enabled: false` switches it off.
- WhatsApp only, and one person at a time: he can't write to groups, and Discord doesn't allow programs to send or read for you.

## WhatsApp heads-ups

- "Tell me when Abbas messages me" and Jarvis speaks up a few seconds after he writes, with the point of it. It works for a
  few people at once, a group, or "anyone" (everyone but groups and muted chats). "Tell me when Abbas replies" is for one message.
- Then just answer, with no "Hey Jarvis": "reply that I'm on my way" or only "reply". He reads it back and sends it after your
  yes. He listens for about seven seconds and ignores anything else he hears. With music playing, say "Hey Jarvis" first.
- He keeps it for later while you're in a game, a quiz or a study session, away from the PC, or have him muted, or the PC is
  locked. If you've read it on your phone by then, he says nothing.
- "Who are you watching for on WhatsApp?", "stop telling me when Abbas messages me", "stop the WhatsApp heads-ups".
- While someone is picked, WhatsApp's list of chats stays open in his own Chrome with no window. It takes about 650 MB of
  memory, closes during games, doesn't show you as online and doesn't mark anything as read. The names are kept in his workspace folder,
  the messages nowhere. What the people you picked write goes to ChatGPT or Claude to be summed up, nobody else's. Switch it off with `messages: alerts: false`.
