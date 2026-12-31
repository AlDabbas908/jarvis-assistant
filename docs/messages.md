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
- **"Just Faris, never Abu Faris, remember that":** somebody called exactly what you say comes first, without a question. Said for good, it is kept with your corrections, holds on
  WhatsApp, Discord, Messages and email, and is the answer too if he has just asked which. For an email he otherwise still asks, and says the addresses.
- **Two people called Omar:** he asks once, "Which Omar: Omar Haddad or Omar Khalil?", and then remembers, for WhatsApp, Discord and email
  apart. The whole name is still in "Shall I send it?", and he always asks that, also when he may otherwise send without asking. "No, the other Omar"
  asks about the other one instead, who is Omar from then on. It works right after one has gone, too: the other one gets the same words after a yes. He asks
  again when a new Omar turns up. "When I say Omar, I mean Omar Haddad" settles it beforehand, and "forget which Omar I mean" has him ask again.
  When you ask what Omar wrote and it is the other one who has just written, he asks. It is kept in `workspace/.jarvis_right_names.json`, on this computer only.
- **Two messages to one person**, asked for together, are read back in one question, and one yes sends each of them once, on WhatsApp.
  If the first may not have arrived he stops and says so. "Send it to Omar" is a yes too, when Omar is who it is for.
- **Two names for one person:** when he says "I can't find Omar Nasser in your WhatsApp, but there's Omar", tell him "they're the same person".
  He keeps that, asks once more without the doubt, and next time knows.
- **The same words again:** if they went to that person in the last ten minutes, he says so before he asks.
- **A few seconds to change your mind:** after your yes, a WhatsApp message or an email waits five seconds before it goes, with a
  strip at the top of the screen saying who it is for. Say "undo", "wait" or "no", press Esc or click **Undo**, and nothing is sent.
  The countdown starts once the display shows Undo. If the display is late he gives you the full warning aloud.
  If the display and voice are both unavailable and he isn't listening for your "undo" either, the draft stays put.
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
- WhatsApp doesn't allow bulk or automatic messages. He only ever writes to one person at a time, after your yes, and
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

- "Read the last WhatsApp from Omar" uses the chat list if it has the answer. "Read my last WhatsApp to Omar" can use
  what Jarvis sent for you in the last ten minutes, from the same check he makes for duplicates. That misses anything
  you sent yourself from another device. Otherwise he checks just the last five messages. Ask for earlier messages to go
  further back. Delivery checks still use WhatsApp. The log gives seconds for the page, search, opening and reading,
  without names or message text.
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
- On a Mac he uses short previews in Apple Mail or the start of each email in Outlook on the web.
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

## Getting an answer from someone

- "Ask Omar if he has the notes, and chase him tomorrow if he hasn't said." He reads back the WhatsApp question and each follow-up with its time.
  One yes covers all of it. "Don't chase him", "chase him on Saturday instead" or "make it friendlier" changes it first.
- He follows up only if you want that, and twice at the most. Then you hear the answer, or a day after the last message that none came.
- Just before a follow-up he looks at the chat. It doesn't go if they have answered, asked you something, or sent a voice message,
  or if you've written there yourself. If he can't tell, he sends nothing and says so.
- "Any word from Omar?", "who are you waiting for?" and "stop chasing Omar" work at any time.
- **Read ticks and privacy:** as for finding a time, above. The model that reads what they wrote has no tools, and nothing they write makes him send anything.
- He has to be running at the time. If he wasn't, a follow-up goes when he is back, between 9 AM and 9 PM and within two days.
- WhatsApp only, and one person at a time. `get_answers: enabled: false` switches it off.

## Asking a friend's Jarvis

- **Connecting, once:** "Connect me with Omar's Jarvis" makes an invitation and copies it. Send it to Omar on WhatsApp or wherever you talk. He copies
  your message and tells his Jarvis "use the invitation I copied". It is for one person, works once and lasts three days. Both need this version
  of Jarvis or a newer one, and a connection is between two computers: connect your other computer too if you want it there.
- "Ask Omar's Jarvis when he's free this weekend", "find a time for padel with Omar's and Sara's Jarvis". Omar's Jarvis works out the hours from
  Omar's calendar, tells him what it would say, and sends only that, and only after his yes. He can say "only Saturday after four", "say I'm
  busy", or no, which tells you nothing. When you want to do something together, yours then offers to suggest a time you both have.
- "Suggest padel to Omar's Jarvis on Saturday at 5": a yes there puts it on his calendar, and yours asks whether to put it on yours.
- "Ask Omar's Jarvis if he has the physics notes" and "tell Omar's Jarvis I'm on my way" are read to him, and so is his answer to you.
- "Any news from Omar's Jarvis?", "what did Omar's Jarvis ask?", "stop asking Omar's Jarvis", "whose Jarvis are you connected with?" and
  "disconnect Omar's Jarvis" do what they say.
- **Nothing goes without a yes** from whoever it is about, to those very words, each time. "Always allow" doesn't cover any of it. A friend's Jarvis
  can only ask: nothing it sends does anything by itself, and no model gets to read it, except the steps of a [trick](computer.md#swap-tricks-with-friends) you added.
- **How it gets there:** through [ntfy.sh](https://ntfy.sh), a free relay that needs no account. Every message is locked on your computer first, so that
  only that friend's Jarvis can open it. The relay sees your internet address, and when something goes. A friend you're connected with can tell when your computer is on. It holds a message for 12 hours, and he hands it over
  again for three days if the other computer is off. `friends: server:` takes an ntfy server of your own, and `friends: enabled: false` switches it all off.

## Planning something together

- "Plan Aqaba with Omar and Sara in January for two nights" works once you're connected with their Jarvises. They needn't be connected with each other.
- **Their part first.** Each Jarvis works out from the calendar which days its own user could do, and asks them. They can add what it may cost them, what
  they'd like and anything else ("up to 80 dinars, I want to snorkel, and ask if we can leave after noon"). It is read back, and only that goes to you after
  their yes. The others never see it, and a plain no tells you nothing.
- **Then the plan.** You hear what each of them said and which days suit you all. A yes has him work out the rest as a [mission](jobs.md#mission-mode), within the least
  anyone can spend. Change what you like: "Omar brings the tent", "I'll drive", "make it 70 dinars each", "start on Friday", "without the timeline".
- **"Propose the plan"** shows you exactly what they get before it goes: the days, their share, who does what and the timeline. Each of them says yes to their
  part, says what they'd change, or says they can't come. After a change everyone is asked again.
- **It's settled** once everyone has said yes to the same plan and you've told him to say so. Then each Jarvis offers to put it on its own user's calendar.
- "How's the Aqaba plan?", "leave Sara out of the Aqaba plan", "call off the Aqaba plan", and for a friend's plan "I can't come to Aqaba" and "what did Lina's Jarvis ask?".
- What friends write is read out and shown as theirs, and no model gets it. Only the days, the numbers and wishes from a fixed list go into the mission, without names.
  He books and pays for nothing. Everyone needs this version or a newer one. It comes with `friends:` in `config.yaml`.

## Before you see someone

- "What do I need to know before I see Omar?" puts up one card and tells you the main points: when you're seeing them, what you last talked
  about on WhatsApp and by email, what you said you'd do, what they said they'd do, what they asked and you never answered, their birthday,
  and any message, reminder or question he has waiting for them. "Brief me before my next meeting" takes the person from your calendar.
- "What did I promise Omar?", "what did Omar promise me?", "when is Omar's birthday?" and "any birthdays coming up?" give just that part.
  Birthdays come from your calendar and from what you've told him: "remember that Omar's birthday is 5 March".
- **Read ticks:** he never opens a chat that has something new in it without asking, as that shows them you've read it. Emails stay unread.
- **Two people of one name** are never mixed: he asks which one, or leaves out what may be the other's and says so.
- **Privacy:** he looks only when you ask, and keeps none of it: not in his log, his memory or on the lock screen. ChatGPT or Claude gets that one
  chat (about 80 messages) and at most eight emails, with no tools to act on them. Your calendar, notes and reminders aren't sent for this. Each
  promise has to come from a message the right person wrote, or it is left out. He can still misread one, so check what matters.
- Groups and Discord are left out. On a Mac he uses short email previews. `people: enabled: false` switches it off.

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

## In your Discord call

As of version 1.2.0 this has been tried with stand-ins and not yet in a real call.

Say "join my Discord call" while you are in a voice channel, and he comes in. Everyone there can say "Hey Jarvis" and ask him something, and all of you hear the answer.

**Once, to begin with** (free, about two minutes). Say "set up Discord calls" and he opens the page and shows these steps:

1. On [Discord's developer page](https://discord.com/developers/applications), sign in with your own account, press **New Application**, call it Jarvis and create it.
2. Open **Bot** on the left, press **Reset Token**, then **Copy**.
3. Say "connect my Discord bot". He takes the token from your clipboard, keeps it in the computer's own keychain and empties the clipboard.
4. Discord asks which server he may come into. Pick yours and press **Authorise**. You need "Manage Server" there.

| Say | And he |
| --- | --- |
| "Join my Discord call", "hop in the voice chat" (to him, at the computer) | Comes into the voice channel you are in, and tells everyone what he is and that he listens |
| "Hey Jarvis, who won the 2018 World Cup?" (anyone, in the call) | Answers there |
| "Hey Jarvis, stop" (anyone) | Stops talking |
| "Hey Jarvis, don't listen to me" (anyone) | Leaves that person out for the rest of the call |
| "Hey Jarvis, leave" (anyone), or "leave the call" at the computer | Goes. He also goes when you do |
| "Forget my Discord bot" | Deletes the token here |

- **Voice channels in a server only.** Discord lets no bot into a private call or a group's. He never uses your own account, as Discord bans accounts that a program works.
- **Nobody in the call can reach anything of yours**, whoever they say they are: no files, messages, email, memory or computer. That goes for you there too, as he can't be sure
  whose voice it is. What answers has a web search and nothing else. For the Jarvis who can do all the rest, mute yourself on Discord first, or click him, or type.
- **Everyone knows.** He says that he listens as he comes in, and to whoever comes later. Until someone has been told, he doesn't listen to them.
- **Nothing is kept:** no recording, and nothing in the log or in what he remembers. Speech becomes words on your computer, and what is said to him goes to Claude or ChatGPT.
- While someone in the call talks, the computer's own microphone is kept from him, so that a friend coming out of your speakers can't give him orders. A click on him lets your own voice through for 25 seconds, and nobody else's.
- During a game that has the graphics card he only hears "Hey Jarvis", not "Jarvis" alone. Mute him (microphone or voice) and he hears nobody in the call. The same if someone who runs the server mutes him there.
- He answers at most 6 questions a minute for one person and 80 an hour for all of you, as they come off your own plan.
- Switch it off with `discord_calls: enabled: false`.
