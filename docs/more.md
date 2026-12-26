# More

What has no page of its own yet.

[All pages](README.md)

## In your Discord call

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

## His name, voice and colours

He comes as Jarvis, in gold. Each of these can be yours, in his settings under **Name and style** or by asking. They are kept in
`settings.yaml`, so an update leaves them.

- **Name.** "Call yourself Nova", or "what else can I call you?". It counts from his next start, and then "Hey Nova", "Nova, open my email"
  and everything he says and shows go by it. One or two words in English letters. Friday and Ultron are taken by his other two
  selves, and Claude and ChatGPT by the assistants he works with. "Call yourself Jarvis" goes back.
- **Which names he hears well.** Any name but Jarvis uses another small wake word model (18 MB, downloaded once, Apache 2.0). Tried with
  four made-up voices each: Nova, Atlas, Orion, Juno, Jasper, Winston, Oliver and Edison were heard four times out of four, Aurora three, Sterling
  two and Athena one. Max, Sage and Echo were heard too, but are everyday words, so say "hey" first. The settings page says how
  well a name should do. It has not been tried with a real microphone yet. If the model can't be downloaded he goes by "Hey Jarvis" and says so.
- **Who is there.** Jarvis, Friday or Ultron: "always be Ultron", "make Friday my default assistant", or **Who is there** in the settings.
  They come at once, and are there again each time he starts (`starts_as` in `config.yaml`). "Hey Friday" and "Hey Ultron" then wake them
  through a small wake word model too, and "Hey Jarvis" still wakes whoever is there. "Switch to Jarvis" brings him until the
  next start, "switch back" returns to your choice, and "always be Jarvis" makes him the usual one again. In a try with four made-up voices
  "Hey Friday" was heard four times and "Hey Ultron" three. Jarvis's entrance is not played when one of the others is there from the start.
- **Voice.** Twelve, British and American; each can be heard before you take it. "Use Emma's voice", "try another voice", "use an American
  voice", "which voices do you have?", "go back to your usual voice".
- **Pace.** "Talk a bit slower", "talk faster", "set your pace to 1.3".
- **Colour.** Seventeen, or any other from the colour picker. "Always be violet", "keep this colour". "Go violet" alone still lasts until he starts again.
- **What keeps saying Jarvis:** his window's title and icon, his folders and files, and the small strip on the lock screen.

## Subtitles for anything

Say "put subtitles on this" while a video, a stream or a game is playing in another language. What is said appears in English at the bottom of
the screen while it is being said, whatever program it comes from.

| Say | What happens |
| --- | --- |
| "Put subtitles on this", "turn on subtitles", "subtitle this film" | They start in a few seconds. The first time, he may have to download what he translates with (up to 3.1 GB) |
| "It's in Korean", "subtitles from Japanese" | He goes by that instead of working out the language by its sound |
| "Subtitle the English too", "leave out the English" | English is left out as soon as another language has been heard. This changes that |
| "Make the subtitles bigger", "move the subtitles to the top", "move the subtitles to the other screen" | He keeps the size and whether they are at the top |
| "Subtitles off" | They go, and so does what they took of the graphics card |

**How far behind they run**, by a stopwatch, with recordings in Spanish, Japanese, Arabic, Russian and Chinese, one with
music behind it: on an RTX 4070 the first words are up 1 second after somebody begins to speak, and a line stands as it will stay about 0.8 seconds
after its last word. The newest word on the screen is 1 to 1.5 seconds old on average. The card was busy with it for a quarter to half of the time, and 1.4 GB of its
memory. Without an NVIDIA card the small model runs on the processor: on four slow cores it was 4 to 6 seconds behind, and it gets more wrong.

**They make mistakes.** Names, numbers, slang and people talking at once are where most of them are, and Japanese, Chinese and Hindi come out worse
than European languages. The words of a line may change until it is finished. They are always English, never another language.

**It all happens on the PC.** The sound becomes words there, no model outside it is asked, and nothing is written to a file or the log. **Subtitles on**
shows at the top of the HUD for as long as they are; click it to turn them off. They are off each time he starts.

**In a game** they take turns with it on the graphics card, so they come in larger steps, and the game may lose some frames. They show over borderless games and
most full screen ones. Over a game with an anti-cheat he leaves them out unless you say "show them anyway", as some of those report any window on top.

It needs Windows 10 from 2020 or later. A Mac doesn't let him hear what it plays. A film that is protected against copying may come through silent.

## One job at a time you name

"Pause the music in ten minutes", "at 1 tonight, build my chemistry vault", "at 6 tomorrow, research padel rackets", "do that at 3 AM", "overnight, compare three
laptops". He does it once, then, and tells you what came of it when you're next at the computer.

- **Questions come first.** What he needs to know, he asks when you set it, not at 1 AM. If you never answer, he tells you he
  couldn't start.
- **Waking the computer:** where Windows allows it, he sets it to wake a minute and a half before, and Windows puts it back to
  sleep afterwards. Where it can't be relied on (a Mac, many newer laptops, or "Allow wake timers" turned off), he keeps the
  computer awake instead, in the twelve hours before and only while it is plugged in. On battery he says that he can't promise.
  He changes none of your computer's settings. Switched off, it can't wake, so he warns you before shutting it down.
- **At night** (`quiet_from` and `quiet_until` under `headsup:`) he makes no sound. **Sending still waits for your yes**, in the morning, unless "always allow" is on.
- **Missed ones are told.** Up to an hour late he just does it. After that he says why and asks whether to do it now.
- **Seeing to them:** "what jobs are set for tonight?", "move the chemistry job to 2", "start it now", "cancel tonight's job".

Leave him running. "Overnight" with no time means 1 AM: `night_at` under `one_jobs:` in `config.yaml`, where `enabled: false`
turns this off. They are kept in `workspace/.jarvis_one_jobs.json`.

## When something happens, do something

"When Omar replies, open my physics notes and tell me." "When my download finishes, shut down the PC." "Whenever I open Rocket League, mute Discord."
"When" is once, "whenever" and "every time" is every time.

- **What can happen:** someone messages you on WhatsApp or emails you, a web page changes, drops below a price or has tickets, a mark arrives on
  Toddle, a file finishes downloading (in your Downloads folder), a program or a game opens or closes, you come back to the computer, one of his own
  longer jobs is done, or something is to be seen in a window ("when the render finishes").
- **What the message says:** "when Omar says he's coming, play some music." Claude or ChatGPT, with no tools, is shown what that person writes and answers yes or no.
  If it can't tell, he says so and does nothing.
- **What he does** is anything you can ask him for. If "the doc" could be several, he asks when you set it. **Sending still waits for your yes**, unless "always allow" is on.
  Shutting down is agreed when you set it, and comes with a minute's warning.
- **When you're away** he does it without a sound and tells you afterwards. In the middle of something else, he waits until that is over.
- **Seeing to them:** "what are you waiting for?", "cancel that", "don't open my notes when Omar replies".
- **Safety and privacy:** what others write only decides when, never what he does. It isn't kept or logged. He knows a message by its last line in WhatsApp's
  list, so nobody sees that it was read.

He has to be running. A "when" that hasn't come after three months is dropped, and he says so. They are kept in `workspace/.jarvis_reactions.json`.
`reactions: enabled: false` in `config.yaml` turns this off.

## Practising a presentation

Say "help me practise my physics presentation, it has to be 5 minutes", and give it. Jarvis doesn't say a word until "Hey Jarvis, I'm done".

| Say | What happens |
|---|---|
| "Help me practise my presentation", "listen to my speech about bees", "practise my English oral, ten minutes, no questions" | He listens. The clock on his screen starts, against your time if you gave one |
| "Hey Jarvis, I'm done", or "how was that?" | How long it took, your umms and your pace, the best thing about it and what to change. Then he asks what a teacher would |
| Just answer him | He says what was right or missing and asks the next one, four in all. "That's enough questions" ends it sooner, with a table of your answers |
| "Hey Jarvis, pause", "carry on", "start over", "never mind" | While you're talking |
| "Run it again" | The same talk again. He tells you if you said fewer umms than last time |
| "Am I getting better at presenting?" | Your last ten, side by side |

- **Umms are counted by their sound.** Speech recognition leaves them out, so he has a small listener of his own for "um", "uh" and "er". In 40
  minutes of podcasts, with voices he had never heard, he found 3 in 4 and took another sound for one about as often as he missed one: he
  counted 200 where there were 199. So he says "about". If he couldn't listen for them he says that, and gives no number.
- **He only heard you.** He can't see your slides, your hands or your face, and says nothing about them.
- If you stop and forget to tell him, he takes a minute's silence as the end.
- **What is kept:** the sound becomes words on this computer and is never saved. The words go to Claude or ChatGPT for the advice and the questions,
  and are gone when you close him. The time, topic, words and umms of each talk stay in `workspace/.jarvis_talks.json`.
- `presenting:` in `config.yaml` has the settings. It uses the ears he has for lessons, so `lessons:` has to be on too.

## Practising a language

"Practise Spanish with me", and Jarvis talks with you in Spanish. You just answer: no "Hey Jarvis" in between. When you make a slip he
tells you the better way in a sentence of English, and carries on. English, Spanish, French, German, Italian, Portuguese and Arabic.

| Say | What happens |
|---|---|
| "Practise Spanish with me", "help me practise my German, I'm a beginner", "be my Italian conversation partner" | He starts at your level, or finds it in the first few answers |
| "Practise ordering food in French with me", "practise a job interview in English" | The same as a role play. You can change the scene in the middle: "you're the waiter" |
| "Slower", "say that again", "what does *cuenta* mean?", "how do you say *bill*?" | While you talk, in English or in the language |
| "Make it harder", "that's too hard" | He also does this by himself, as you find it easy or struggle |
| "How did I do?", "stop practising" | How long you talked, about what level that was, the one thing to remember, and a table of what he put right |
| "How is my Spanish coming along?" | Your level since you began, and what keeps coming back |

- **He judges the words, not the sound.** Your speech becomes text on this computer first, and only the text is looked at. So he never says
  anything about your accent, and can't tell you whether you said a word well.
- **Some slips get past him.** Speech recognition tidies up. Tried with 72 sentences with one mistake in each, read by two made-up voices, it kept
  three mistakes in four and quietly put right one in six. In 144 readings of correct sentences it never made up the mistake that was tested. He only corrects words he really
  heard you say, and never two that sound the same, such as *mangé* and *manger*. "I heard nothing to put right" doesn't mean that all was perfect.
- What he remembers for the next time stays in `workspace/.jarvis_partner.json`: level, minutes, slips and new words for each language. He brings a slip
  up again until you get it right twice. It's on "what do you know about me?", with a button to delete it.
- The first time, a language may need a download for his ears and voice. He tells you when it's ready.
- One model call for each answer. `speaking_partner:` in `config.yaml` has the settings.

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

## Without a microphone or a mouse

> "Turn on captions." "Make your text bigger." "High contrast." "Move less." "Show me your keyboard shortcuts."

Everything on his screen works by typing and from the keyboard alone. Say these or type them; he remembers each one, and his
look stays as it is until you ask.

- **Typing:** just start typing, wherever you are on his screen. Without a microphone the request box is always there.
- **Keys:** press **?** for the list. Tab goes from button to button, F6 from one part of the screen to the next, Escape stops
  him or closes what you are in, Alt with the left and right arrows turns the cards, and the arrows turn a 3D model or the globe.
- **Captions:** what he says is written along the bottom as he says it. With his voice muted they stay empty, as his whole
  answer is on the screen anyway. Captions over a game are another thing: see Game mode.
- **Text:** 125, 150 or 200 percent of its usual size. "Normal text size" goes back.
- **Contrast and movement:** if your computer is set to more contrast or less movement, he follows it by himself. "Normal contrast"
  and "move normally" put his usual look back even then.

They are on his settings screen too, under "Easier to see", and kept in `settings.yaml` under `hud: easy:`.

## Your diary

> "What was I up to this time last year?" "What did I do on 3 March?" "Read me yesterday's diary." "When did I last play padel?"

Each night, once you've gone quiet, he writes a few lines about your day. If he was closed by then he does it the next time he is on, up to two weeks
back, so on the first evening he also fills in the last days he still knows about. He never reads from it unless you ask.

- **What it is made from:** what you studied, played, finished and handed in, what he did for you, your calendar if Outlook is open, and what you
  asked him. One short call to Claude or ChatGPT turns that into sentences. A sentence with a name or number he wasn't given is thrown out.
- **What never goes in:** health, money, religion, love life, passwords and the like, websites and apps, and what other people wrote to you.
- **Your own words:** "Dear diary, we won the final" or "write in my diary that today was a good day" goes in as you said it, whatever it's about.
  "Put the dentist in my diary for Friday" is still your calendar.
- **Taking things out:** "Leave today out of my diary", "delete yesterday's diary", "delete my diary" (he asks first). "Forget that I ..." takes
  out what the last two weeks say about it. "Stop keeping my diary" ends it and keeps what's there. It is on the page of all he knows about you too.
- It stays in `workspace/.jarvis_diary.json`, and on your other computer if you share his memory. What he reads out isn't kept in the
  conversation or the log, and its card stays off the lock screen. Settings are under `diary:` in `config.yaml`.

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

## Work he does for you

Ask for a finished file and go and do something else. He says when it's ready and what is left for you to check.

| Say | What you get |
|---|---|
| "Compare the three best e-readers under 150 dollars and write it up as a document" | A Word document with his pick first, a table, and links to where he read it |
| "Turn these notes into slides", "make me slides about how Petra got its water, for a ten minute talk" | A PowerPoint with charts, photographs and notes for the speaker |
| "Go through these invoices and put them in a spreadsheet", "make me a spreadsheet to plan a trip to Rome" | An Excel file with working formulas, totals and a chart. What didn't add up or couldn't be read is listed |
| "Fill in this form with my CV" | A filled-in copy of a PDF or Word form. What he doesn't know stays empty, and he never signs or agrees for you |
| "Read through these CVs and tell me who to hire", "turn this into minutes with who does what by when" | A document that says what matters in them |
| "Make it shorter", "add a slide about costs", "add a column for the price per person" | A new version. The one before stays |
| "How's the document coming along?", "open it", "cancel the document" | Just that |

- **"These"** are the files you selected in their folder, the one you have open, or the ones you name. He reads PDFs, Word, Excel, PowerPoint,
  text and photos of pages, and a whole folder at once.
- **They go in** `Made for you` in your Documents. He never changes or replaces a file of yours, and sends nothing to anyone.
- **Read it before you use it.** He reads everything over once and checks each formula, but he can still be wrong. What he guessed or left open he says.
- **Your files are read by** the model that writes, Claude or ChatGPT, which can't open, send or change anything. What he looks up on the web is found by a
  separate step that sees your request and not your files. That step needs Claude.

Most take under a minute, and three to six with a look at the web. Settings are under `making:` in `config.yaml`.

## A whole job while you're away

| Say | What happens |
|---|---|
| "While I eat, find the three best padel rackets under 100 dinars, put them in a table and email it to my dad" | He says back what he will do, asks what he needs to know, and starts |
| "Have the slides for my history presentation ready when I'm back, from the notes in my history folder" | The same, with your own files |
| "How's the job going?", "Add this to the job: ..." | Which parts are done, or one part more |
| "Pause the job", "Carry on with the job", "Stop the job" | What it says |
| "How did it go?", "I'm back" | What he did, what he couldn't and why. "Open it" shows what he made |
| "What's waiting for my yes?" | What he has written but not sent, one at a time |

He asks everything he can think of before you leave. That includes whether he may send what you asked for without you seeing it first, and he
reads out the exact address or person. Say no, or nothing, and he writes it and waits for you. What he sends goes to the person you named, once.
Anything he thinks of on the way, even an answer to an email he read, waits for your yes.

Claude does the work, with your files, the web and your Chrome. It can read your email and calendar if the job needs that. Other services on your
Claude account can only be read from. He is told never to buy, order, book, post, delete or hand work in: he prepares it and leaves the last step
to you. In Chrome it only reads, unless you asked for something to be pressed or filled in on a site, and it never opens mail, chats or payment pages there.
Another Claude then checks each part, and what isn't right goes back once.

If one part gets stuck he goes on with the others. A question that comes up goes to your iPhone if you have set it up, and your answer there is
passed on. If you don't answer for a few hours, he finishes the rest and leaves that part to you. The computer stays awake until the job is done,
though not with its lid closed, and for up to six hours while it waits for your plan. If Jarvis is closed, the internet goes, or your Claude
plan is used up, he carries on by himself afterwards. Research, skills and vaults wait for the plan in the same way.
What he makes is in `workspace/errands`. Settings are under `errands:` in `config.yaml`.

### With the computer off

| Say | What happens |
|---|---|
| "Set up the cloud" | Once: he opens Claude with a message ready to send, and shows the few steps. Then type `link the cloud` and paste the address |
| "Research the best electric cars in the cloud", "In the cloud, write a study guide on the French Revolution" | It goes to that conversation, and he says when it is there. You can turn the computer off |
| "Finish the job in the cloud", "Finish the research with my PC off" | What he was doing here goes on there |
| "Shut down the PC" while he is on a job | He offers to send it up first |
| "How's the job going?", "Bring the job back", "Stop the job" | What it says |

The work is done by Claude in a conversation of your own on claude.ai/code. It counts towards your Claude plan, and costs nothing else. When the
computer is on again he fetches what came of it, turns documents into Word files, does what needs this computer (such as sending it to someone, with
the usual yes) and tells you. While the computer is on he also looks every few minutes.

- **What goes up** is what you asked for, not what he knows about you. For the text of a file, or his notes on a job begun here, he asks first and
  names the files. Passwords and keys are taken out. It then stays in that conversation until you delete it.
- **It can't reach** this computer, your email or your accounts. Those parts wait until the computer is on.
- **If it doesn't go up**, or nothing comes back, he does the job here and says so. "Unlink the cloud" ends it.

## Mission mode

"Plan my trip to Aqaba" fills his whole display. He becomes the map in the middle, with the days beside him, what it costs and the jobs to do, and
he works through them while you watch or while you do something else.

| Say | What happens |
|---|---|
| "Plan my trip to Aqaba", "plan our weekend in Petra for under 200 dinars", "mission mode: my birthday party" | He asks what he needs to know, such as the days and the budget, and starts |
| "Show me day two", "zoom in on the fort", "show me the whole way", "zoom out" | Turns the map and the days to it. The mouse and its wheel work too |
| "How much is left?", "raise the budget to 300" | What he has found so far, and a new limit he keeps to |
| "Add snorkelling to the mission" | One more thing to work out, also when he had finished |
| "How's the mission going?", "what's next on the trip?" | Said in a sentence |
| "Close the mission", "show me the mission" | It leaves the display and comes back. The work goes on meanwhile |
| "Pause the mission", "stop the mission", "delete the mission" | What it says |

- **He books and pays for nothing.** He finds the times, the prices and the pages, puts what has to be booked on the timeline, and leaves that step to you.
- **Every price says where it comes from.** Until he has found one, there is only a line without a figure.
- **A trip with its days** gets its packing list, the forecast and the reminder to pack as well (see your trips).
- The map is on your computer: coasts, borders, main roads and towns, with your stops numbered as in the days. It has no streets, and the
  line between stops is straight. Coasts, borders and roads are [Natural Earth](https://www.naturalearthdata.com)'s, towns [GeoNames](https://www.geonames.org)'
  ([CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)). `tools/atlas.py` makes the file.
- It is one of his longer jobs, so all of the above holds: Claude does the work, another Claude checks it, and it goes on after a restart.

Settings are under `missions:` in `config.yaml`. The missions are kept in `workspace/.jarvis_missions.json`.

## Watching a window for you

| Say | What happens |
|---|---|
| "Watch the Claude tab and press Allow whenever it asks for permission" | He watches it and presses Allow each time, until you tell him to stop |
| "Watch this window and tell me when it's finished", "... until 6" | He tells you, here or on your iPhone |
| "Whenever it stops, type continue" | He types that and presses Enter |
| "Are you still watching it?", "What have you pressed?" | What he has done so far, with the times on the display |
| "Stop watching" | He stops |

He looks at the window about once a second on your own computer, which costs nothing. Claude sees a picture only when something has changed, so a
quiet window can be watched for hours. Moving the mouse doesn't stop him. When there is something to press he waits until you have left the mouse and
keyboard alone for three seconds, looks again, presses, and gives the mouse and your window back. He doesn't press during a game.

He answers only the kind of thing you named, and picks "Allow once" over "Always allow" unless you said always. A button that sends, buys, deletes
or installs is left for you if you didn't mention that, and he tells you. He never presses anything in a terminal or a password manager.
In a browser he sees only the tab in front, so leave the right one showing. The computer and its screen stay awake while he watches. If it gets
locked, or the window is minimised, he says that he can't see it, and goes on when he can. Settings are under `screen_watch:` in `config.yaml`.
