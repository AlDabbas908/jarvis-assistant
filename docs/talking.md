# Talking to him

His voice, how he knows it's you, the names he should know and what he remembers.

[All pages](README.md)

## What he can do

| Say | What happens |
|---|---|
| "What can you do?" | A short answer, and a guide on his display with things to say, by topic. Click one to put it in the box, change it and send it |
| "What can you do with music?", "... for school?", "... with WhatsApp?" | Just that. "And games?" carries on from there |
| "What haven't I tried yet?" | What you haven't used |
| "Stop giving me tips", "turn tips back on" | Now and then, at most every two days, he mentions something new that goes with what you just asked. Never the same thing twice, and not during a game, a quiz or a study session |

The guide lists only what is switched on and set up. Which features you have used is kept by name in
`workspace/.jarvis_guide.json`, worked out the first time from the debug log. No ChatGPT or Claude call. Settings are under `guide:`.

**Adding a feature?** Give it a line in `FEATURES` in `jarvis/guide.py`. `tests/test_guide.py` fails until a new action, config section
or kind of answer is listed there, and checks that every example in the guide is understood.

## Voice

- **Kokoro voice.** Jarvis speaks with Kokoro-82M, an open-source (Apache 2.0) voice model,
  in the British male voice `bm_george`, a touch faster than normal (`voice.speech_speed: 1.15`).
  Hear the other British voices with `python -m jarvis.voice_out --compare` and set
  `voice.kokoro_voice`. On a weak CPU, `voice.tts_engine: piper` is quicker but more robotic.
- **Starts talking at once.** Replies are spoken sentence by sentence: the next sentence is
  made while the current one plays, so Jarvis starts after the first sentence, not the whole answer.
- **Normal conversation.** You only say "Hey Jarvis" once. After each reply he keeps
  listening for a follow-up for 20 seconds (`voice.conversation_seconds`), then goes back
  to standby. Say "that's all" to end the conversation sooner. You can also ask in one breath:
  "Hey Jarvis, what's the time?"
- **He notices when you have finished.** He used to wait 1.2 seconds after everything. Now a small open model
  ([Smart Turn v3](https://huggingface.co/pipecat-ai/smart-turn-v3) by Pipecat, BSD 2-Clause, 9 MB, downloaded once) listens to how you said it, on your
  computer: after about half a second he answers when you have finished, and he waits twice as long when you are looking for a word
  (`voice.notice_the_end`).
- **You can add to it.** "Open something calm" ... "on my headset." What you add while he is still thinking counts as part of the
  request, and "never mind" ends it. You needn't wait for his "Yes, sir?" either. Once he has begun to do something, what you say is
  the next request (`voice.listen_while_thinking`).
- **Just his name works too.** "Jarvis", "yo Jarvis", "what's up Jarvis" or "Jarvis, what's the time?". His name has to
  come first, or right after a greeting, so "I was telling Omar about Jarvis" and "Jarvis is really cool" are left alone.
  For this he turns the first second and a half of what anyone near him says into text, on your computer, and forgets it:
  nothing is saved or sent. During a game that has the graphics card, and while he talks over loud music, it takes
  "Hey Jarvis". Set `voice.wake_on_name: false` to go back to that alone.
- **He knows your voice.** After about ten requests that begin with his name, he tells you he knows your voice, and from then on
  leaves other people, videos and the television alone. There is nothing to set up; each computer learns by itself.
  - If he turns someone away by name he says so, at most every ten minutes. If it was you, say "it's me": he does what you asked and
    knows that voice too for two days (a cold), or for good if it is needed twice (a new microphone).
  - "Listen to everyone", "let my friend talk to you" (an hour), "only listen to me", "do you know my voice?", "forget my voice".
    `my_voice.enabled: false` switches it off altogether.
  - Never checked: typing, your phone, a click on his window, voice typing, "stop", and anything under about a second of speech, which
    is too short to tell. So it stops accidents. It isn't a lock.
  - Your voiceprint is 256 numbers for each of up to 40 requests, in `workspace/.jarvis_my_voice.json` on that computer. No sound or
    words are kept, and nothing is sent, committed or shared with your other computer. The model (26 MB) is downloaded once.
  - Measured on 48 people from Google's Speech Commands recordings: he learned all 48 within 13 requests, though one in five was someone
    else. He then took over 99% of their own requests, clear or with noise or a blocked-up nose, and turned away about 94% of other
    people's. A made-up heavy cold (much deeper and muffled) got through only about half the time, which is what "it's me" is for.
- **He goes by how you sound.** In a hurry ("quickly", "I'm late", or simply talking faster than you usually do) you get the bare answer,
  said a little quicker, with no jokes. Taking it easy, he jokes more. Fed up, he is calm and gets to the point. In your quiet hours (11 pm to 7 am)
  he keeps his voice down, unless you talk up yourself or something has to be heard, such as an alarm.
  - It changes how he talks, never what he does, what he asks you first, or what he writes for you.
  - He knows how fast you usually talk after about fifteen longer sentences. Until then he goes by your words and the clock.
  - "How do I sound?" tells you what he makes of it, "stop reading my mood" ends it, and "don't be quiet at night" ends that part.
    Both are in his settings too, under Name and style.
  - It is worked out on your computer in about a millisecond, so no answer waits for it. Two averages are kept, no sound and no words.
- **Interrupt him.** Just talk over Jarvis and he stops and listens, no wake word needed
  (`voice.barge_in`). Saying "stop" or "never mind" just silences him. Jarvis learns how much
  of his own voice your mic picks up, so he doesn't interrupt himself. If it was only a cough,
  he picks up where he left off; after a real interruption, say "carry on". With loud speakers, set
  `voice.barge_in_mode: wakeword` so only "Hey Jarvis" cuts in. A headset works best.
  On a Mac, where the speaker sits right beside the microphone, he also takes his own voice out of
  what the microphone hears (`voice.echo_cancel`), so you can talk over him without a headset.
- **His own microphone and speakers.** He uses whatever your computer does. To give him others, open Sound in his settings, or say "use the
  webcam microphone" or "talk through my headset". "Which microphone are you using?" lists them, and "go back to the usual microphone" undoes it.
  - Only he moves. Your computer's own choice, music, games and Discord stay where they are, and so do the small sounds of his screen.
  - While the one you chose is unplugged he uses your computer's own, and goes back to it a few seconds after it returns, once he isn't busy.

### Other languages

Talk to him in another language, or mix it with English in one sentence, and he answers the same way. It works by voice, typed, and from your phone.
Tick them in the setup, say "learn Spanish" (and "stop speaking Spanish"), or list them under `languages:` in `config.yaml`. They are there from his next start.

| | Hears it | Speaks it |
|---|---|---|
| Spanish, Italian, German | Well | Well |
| French | Well | Well. His voice is another one than in English |
| Portuguese | **Partly**: he mishears about twice as much, more so the Portuguese of Portugal | As in Brazil |
| Arabic | **Partly**: about seven words in ten exactly right | In words like yours, with a voice that sounds like the Levant (Jordan, Lebanon, Syria, Palestine) |

He was tried on 40 people a language, speaking over the phone, and on 250 clips of Jordanian television. He knew Spanish, French, German and Italian for what they were every time, and Portuguese 37 times.
In a longer request the model usually makes up for a misheard word.

- **English is as before.** The English model always listens first. Only when it is unsure of what it heard does a second one check whether that was another language. For a minute and
  a half after you spoke one, the second one listens to everything, which takes about 0.2 seconds more. None of 110 clips in English, some with a strong accent, was taken for another language.
- **He speaks it as people do where you live**, by your country's calling code (`messages.country_code`, or `languages.country`): the Spanish of Mexico or of Spain, the Arabic of Egypt, the Gulf or Jordan. Without one it is plain Arabic
  and a Spanish that is at home anywhere.
- What you said is put into English first, with one short call to a model, and then done like any other request. Common ones
  (the time, stop, yes, no, volume, next song, timers) are looked up instead, with no call.
- **What you want sent, noted or searched for stays in your own words.** Messages other people sent you are read as they were written, and are not given to the model that translates.
- "Speak to me in Spanish" makes him answer in Spanish whatever you speak, "speak to me in English" the reverse, and "speak both" goes back to following you.
- Still in English: "Hey Jarvis", and what he says by himself (reminders, heads-ups). Voice typing writes down what it hears, but its commands are English, apart from "stop typing". Ultron is Jarvis's voice made darker.
- A very short "آه" sounds like an English "Oh" to him, and he won't take that for a yes. Say "أيوه" or "تمام".
- What hears them is 280 MB and is shared by all of them. The voice for Arabic is 120 MB, for French and German up to 77 MB each, and the other three have one already. All of it is downloaded once, into `voices`,
  and until it is there he answers in English. It runs on your computer and is free: [Cohere Transcribe 2.0 Nano](https://huggingface.co/whisperian/cohere-transcribe-2.0-nano-onnx) hears them, and
  Kokoro, [Piper](https://huggingface.co/rhasspy/piper-voices) and, for Arabic, [tiny-voca](https://huggingface.co/oddadmix/tiny-voca-neural-levantine-code-switching) speak them.

### Arabic names and files

Say “open تقرير الفيزياء” and then “send it to محمد”. Right after opening a file, Jarvis can
offer that file on WhatsApp. He reads back the file and recipient before sending. If he
finds a different spelling, he checks who you mean first. Choosing a name leaves the send
question waiting for your own yes.

- “Open تقرير الفيزياء (Lab 2)” can find “تَقْرير الفـيزياء (Lab ٢)”. Searches ignore vowel
  marks and stretched letters, and compare forms of alef, ي and ى, ة and ه, and 2, ٢ and ۲.
  The original spelling stays in your files, contacts and reminders.
- Try “remind me to call مُحمّد at 6” or “which file mentions Muhammad?”. The local
  comparison recognises a short list of common spellings, including Mohammed and Muhammad
  for محمد. For other names use the spelling on the contact or file.
- The usual `files` and `messages` settings apply even with Arabic speech off. Searching inside
  documents still needs your permission. Existing document and notes indexes rebuild with the
  extra search terms on the computer.
- Word, PowerPoint and Excel keep mixed text in reading order. Word handles PDF export from
  a document. Jarvis and the phone page follow the direction of the text.

### NVIDIA GPU (much faster)

With an RTX card, run `install_gpu.bat` once (after the [setup](install.md#setup-about-10-minutes)). It needs only an
up-to-date NVIDIA driver: the CUDA 12 and cuDNN 9 libraries come from pip, so there is no
CUDA Toolkit to install. It ends by printing whether the GPU is ready. Speech recognition
and the voice then run on the GPU automatically (`whisper_device: auto`, `tts_device: auto`).
If you run `pip install -r requirements.txt` again later, run `install_gpu.bat` again after it.

## Your notes (names Jarvis should know)

Jarvis reads `notes.md` in the jarvis-assistant folder. It's made from `notes.example.md` the
first time he runs. Put each teacher, friend or place on its own line, with the name spelt
exactly right, then anything useful after a dash:

```
# Teachers
- Ms Haddad - Chemistry
# Friends
- Siobhan - plays padel with me on Fridays
```

The names go to speech recognition, so he hears them correctly. The whole file goes to
ChatGPT or Claude with each question, so he knows who you mean and spells them right. He picks up
edits straight away, with no restart. `notes.md` stays on your PC: it's in `.gitignore`,
so it's never committed (but its text is sent to ChatGPT or Claude with each request). Keep it to about a page.

**Add to it by voice.** Say "remember that Mr Haddad is my physics teacher" and Jarvis adds
`- Mr Haddad - physics teacher` under `# Teachers` (friends and family, places and facts about
you go under their own headings). "Remember that Lina's my cousin", "remember my best friend
is Zaid" and "remember that the exam is on 5 May" work too. Saying it again about the same
person adds to their line. No ChatGPT call is used. If he spells a new name wrong, fix it in
`notes.md` once and he'll hear it right from then on.

**Your own name.** Set `user_real_name` in `config.yaml` (for example `Mohammed`) and Jarvis
uses only that, never a name from your ChatGPT account or Codex settings.

**The name on your emails.** Say it once, "put my full name, Sam Smith, at the end" or "always sign my emails
Sam Smith", and later emails end with it too. It is kept in `notes.md` as `I sign my emails as Sam Smith.`, which
you can also write or change by hand. Without that line emails end with `user_real_name`. A different name
("sign it your captain") is for that one email.

**Misheard names are corrected.** If speech recognition still writes "Ms Hadad" or "Zaynab",
Jarvis swaps in the spelling from your notes before answering (the console shows what was
heard). Only capitalised words are changed, so "a ruler" stays a ruler. Set
`name_correction` in `config.yaml` higher to be more cautious, or to 0 to turn it off.
Days, months, subjects, apps and local places (Amman, Dubai, Ramadan...) are never turned into
a name. If he still "corrects" an ordinary word, add it to the `# Words to leave alone` section
of `notes.md`, comma separated. The notes can be about two pages long (a whole year group fits).

**He learns a name from one correction.** Some mishearings look nothing like the name: "Email our Berson" for
Abbas. Say "No, Abbas" ("I meant Abbas", "Not Berson, Abbas" or just "Abbas!" work too) and he says "Abbas. I'll know
next time.", redoes the email, and from then on hears "our Berson" as Abbas. Abbas has to be in your notes, `contacts.md` or the names heard from Mac Contacts, and
he only learns it if it looks misheard: nobody by that name in your contacts, or it sounds like the right one.
"No, send it to Omar" about someone else you know is just a change of mind. If he learned it wrong, say
"No, I said Berson" the next time he changes it. It's kept in `workspace/.jarvis_heard_names.json` on your PC, needs no
model call, and never changes what you type. Corrections learned solely from Mac Contacts last only for this session.

**"What did you hear?"** He says the words he heard and what he did with them, and shows them on his screen. "That's not what I said" does the
same and asks what you said; the next thing you say is then done in its place. "That's not what I said, I said open Steam" does it in one go. A question he had
asked because of the wrong words is dropped, so a later "yes" can't send it, and the right words are asked about like any new request: nothing goes
a second time by itself. If the two sound alike he learns it: a name of something ("Todel" for Toddle) wherever he hears it, ordinary words only when he
hears that same sentence again. "No, I said open team" the next time he changes it takes it back. What he learned is in `workspace/.jarvis_heard_words.json` on
your computer and on the page of what he knows about you, never goes to a model by itself, and never changes what you type. `what_heard` in `config.yaml` switches it off.

**His own name wins.** When "Hey Jarvis" sets him listening or cuts him off, he keeps the whole name in the recording, so
it isn't heard as a name from your notes ("Al-Saleh, morning briefing"). If it still comes out as "Al-Harvis" or "Javis", he knows
that's him. "Email Mrs Al-Saleh" is still about her.

**"Try it another way."** When something he did on your computer failed, or wasn't what you meant, he plans it again by a road he hasn't taken: the
website in place of the app, another app, another name for it, and with the mouse only if nothing else is left. He says what he does instead, and after
three ways he says what he tried and leaves it. When an app, a page or a window won't open he tries one other way by himself. What may already have been
sent, bought, handed in or deleted is never tried again, and whatever asks you first still does. `another_way` in `config.yaml` switches it off, or only
the trying by himself.

**HL and SL.** "Chemistry HL" often gets heard as "Chemistry at Shell" or "at Chad". Right after
a school subject, Jarvis changes those back to HL. Anywhere else, "Shell" stays Shell.

## What Jarvis remembers about you

Mention something lasting ("I play padel on Sundays", "I like short answers") and Jarvis keeps it, then uses it in later
answers and jobs without being asked. When a conversation is over, one short call to Claude (ChatGPT if Claude can't
answer) picks out what will still matter in a few weeks. Requests that say nothing about you cost nothing.

| Say | What happens |
|---|---|
| "What do you know about me?" | He tells you, and lists it on his display. "What else?" goes on |
| "Forget that" | Drops what you just said, or the note you just had him make |
| "Forget that I play padel", "forget about padel" | Drops that. "Put that back" undoes it for two minutes |
| "Forget everything you know about me" | Asks first. Your own `notes.md` stays |
| "Remember that" (straight after saying something) | Puts it in `notes.md`, for good |
| "Stop learning about me", "start learning about me again" | Picks up nothing new, or carries on |

- **Never picked up by themselves:** passwords and codes, phone and card numbers, your address, health, religion, politics,
  money and love life. If you want one kept, say "remember that ...".
- **Where it is:** `workspace/.jarvis_memory.json` on your PC, never committed. Like your notes, what's in it is sent to
  ChatGPT or Claude along with your requests. He is told not to put any of it in an email unless you ask.
- Forgetting also clears it from the current conversation and saved answers. The debug log keeps what you said until it's
  deleted after `keep_days` (14).
- Settings are under `memory:` in `config.yaml`.

### What you've corrected

Correct him once and it stays corrected, in everything he does. One short call to Claude works out what you meant from the last
things you both said, he says what he'll do from now on, and then he puts right what it was about.

| Say | What happens |
|---|---|
| "Stop showing me that", "stop bringing up the orals" | Gone from his lists, briefing, heads-ups, home screen and answers |
| "Always use the other one", "from now on open that in my school profile" | He does it that way whenever it comes up |
| "Don't call me sir", "no more jokes", "stop saying one moment" | He stops |
| "What have I corrected?" | He tells you, newest first, and lists them on his display |
| "Forget that", "forget the second one", "forget the correction about the orals" | He goes back to how he did it. "Put that back" undoes it if you say it straight after |

- **It has to be meant to last.** "No, the other one" is only about now. "Always the other one" is a correction. If he can't tell
  what you mean, he asks once.
- **Only what you say to him yourself counts.** Nothing he reads in an email, a message or a page can change what he does.
- **He still asks before he sends, deletes or buys anything.** No correction switches that off.
- What you told him to leave out is still there when you ask for it by name.
- Your two computers share them if they share his memory. They are in `workspace/.jarvis_corrections.json`, with settings under
  `corrections:` in `config.yaml`, and on the page below.

### Writing it the way you like

Change something he wrote, and he writes the next one that way. Tell him ("make it shorter", "don't start with hope you're well"), or
change it yourself: an email in Outlook before it goes, or a document or slides he made, in Word or PowerPoint.

| Say | What happens |
|---|---|
| "What have you learned about how I write?" | He tells you, newest first, and lists it on his display |
| "Forget the second one" | He stops doing that one. "Put that back" undoes it if you say it straight after |
| "Forget my writing style" | All of it goes |
| "Stop learning from my changes" | He keeps to what he knows. "Learn how I write" starts him again |

- **He looks once you've gone quiet,** at most ten times a day. One short call to Claude says which changes were taste ("no exclamation
  marks") and which were only about that one ("Thursday, not Tuesday"). Only the taste is kept, and what you changed is deleted then.
- **Once is a hint, twice is how it's done.** Something about one person, such as a greeting, is only used when he writes to them.
- **It is only about wording.** It never changes whom something goes to, or that he asks before he sends.
- What you say now, and what you've corrected him on, counts for more.
- With Outlook on the web, as on a Mac, he learns from what you tell him to change, but can't see what you change by hand.
- He keeps the words of a document he made for a week, to compare. Your two computers share what he learned if they share his memory.
  It is in `workspace/.jarvis_taste.json`, with settings under `taste:` in `config.yaml`, and on the page below.

### All of it on one page

Say "show me what you know about me" (or "show me my data"). A page opens on his screen with everything he keeps about you:
what he picked up, your notes, contacts and places, your conversations, habits and time, reminders and routines, what he looked
up for you, and where he is signed in. Open a line to see what is in it, and delete one thing or all of that kind. What your two
computers share is deleted on both. "Delete everything" is at the bottom, and asks you to type the word first.

"What leaves my computer?" opens the same page at the list of who gets what: ChatGPT, Claude, the weather and so on, with only
those that are switched on.

- Deleting is for good. "Put that back" doesn't work for it.
- He says so if something couldn't be deleted, for example because a file was in use.
- What has already gone to ChatGPT, Claude or anyone else is deleted there, not here.
- Documents he made for you, your settings and your sign-ins stay when you delete everything. Sign-ins have a button of their own.
- The page doesn't open while a visitor is being shown him, and from your phone he only tells you about it.

## What you talked about

**"What did we talk about yesterday?"**, **"what did I ask you on Monday?"**, **"what did you tell me about padel rackets?"**,
**"when did I ask you about the budget?"** He looks in his debug log, which goes back two weeks (`debug_log: keep_days`) and never leaves
this computer by itself; what he finds goes to ChatGPT or Claude with your question. **"Forget what we talked about yesterday"**
deletes the words for good, and "forget that I ..." takes them out of there too. Switch it off with `past_conversations: enabled: false`.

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

### Small screens and large text

Say “Make your text 200 percent” to enlarge the words on his page and in the quick box. “Normal text size” goes back.
This works alongside the scale you set in Windows. When space is tight, the sound and window buttons show their icons.
Scroll inside a card to read the rest or reach its buttons. With large text, scroll sideways along the row of panel
buttons or use Tab. On a narrow iPad, the day and jobs share one column beside the conversation.

## Interpreting between two people

Say "interpret between English and Spanish" and put the computer, or your phone, between the two of you. Each talks as usual, and Jarvis
says it aloud in the other language. On his screen each of you can read the whole conversation in your own language.

| Say | And he |
| --- | --- |
| "Interpret between English and Arabic", "translate for us, she speaks Spanish", "be my interpreter" | Starts, and tells the other person what he is doing in their language. If he can't tell which languages you mean, he asks |
| "Stop interpreting", "Hey Jarvis, that's all", or the same in the other language | Stops. So does a click on him, or five minutes in which nobody speaks |
| "Hey Jarvis, say that again", "Hey Jarvis, slower" | Repeats the last thing, or talks more slowly from then on |

- **Languages:** English, Arabic, Spanish, French, German, Italian and Portuguese, in any pair. They needn't be switched on as [other languages](#other-languages): what is missing
  is downloaded the first time (up to 550 MB), and he tells you when he is ready.
- **Nothing said meanwhile is done.** Whoever says it, "delete my files" is only translated. He listens to both of you, also where he otherwise [only listens to you](#voice).
- Pause when you have finished. He speaks two or three seconds later. You can go on or answer while he does: talk over him and he stops, and what you add is translated too.
- Reminders wait until you have finished. Alarms and timers don't.
- **On your phone or iPad:** ask him there, and it listens again after each of you. Tap him if it has stopped. Not in the car.
- Speech becomes words on your computer, and the words go to Claude or ChatGPT to be translated. None of it is kept here, in the log or in what he remembers.
- He is good for travel, visitors and shopping. For a doctor, a lawyer or a contract, get a person: he can mishear, and neither of you would notice.
- Switch it off with `interpreting: enabled: false`.

## The council

"Should I take this offer?" brings in all three of them: Jarvis, Friday and Ultron each argue their side in their own voice,
answer each other, and then you get one verdict. Whoever is there at the time opens, and gives the verdict. Jarvis looks at
what lasts, Friday at you, and Ultron at the numbers and what you would rather not hear.

- **For anything:** "ask the council whether I should learn Spanish", "what do Friday and Ultron think about this?", "I might
  skip padel tonight. What does the council think?".
- **On its own** it sits only for a decision of some weight: an offer, a job, quitting, moving, selling the car, dropping a
  subject. "Should I take an umbrella?" is answered as always. "Only ask the council when I ask" turns that off, and so does
  "The council on big decisions" in his settings.
- When they can't judge it without knowing something, such as what the offer is, you are asked first. What you highlighted,
  and what you were just talking about, they know already.
- On the display they stand around the ring and whoever speaks comes forward. Afterwards there is a card with what each of
  them said, the verdict, and what would change it. Ask on as usual: "what if they pay more?", "Ultron, why?".
- You can cut in at any time, and "carry on" goes on where they were. They only talk: nothing is done because of it, and
  nothing of it is kept once he is closed. About illness, grief and the like he answers you himself, without the act.
- It is advice from a model. For money, law or medicine, ask someone who knows as well.
- `council:` in `config.yaml` has the models. One model call for each sitting.

## His name, voice and colours

He comes as Jarvis, in gold. Each of these can be yours, in his settings under **Name and style** or by asking. They are kept in
`settings.yaml`, so an update leaves them.

- **Name.** "Call yourself Nova", or "what else can I call you?". It counts from his next start, and then "Hey Nova", "Nova, open my email"
  and everything he says and shows go by it. One or two words in English letters. Friday, Ultron and Edith are taken by his other
  selves, and Claude and ChatGPT by the assistants he works with. "Call yourself Jarvis" goes back.
- **Which names he hears well.** Any name but Jarvis uses another small wake word model (18 MB, downloaded once, Apache 2.0). Tried with
  four made-up voices each: Nova, Atlas, Orion, Juno, Jasper, Winston, Oliver and Edison were heard four times out of four, Aurora three, Sterling
  two and Athena one. Max, Sage and Echo were heard too, but are everyday words, so say "hey" first. The settings page says how
  well a name should do. It has not been tried with a real microphone yet. If the model can't be downloaded he goes by "Hey Jarvis" and says so.
- **Who is there.** Jarvis, Friday, Ultron or Edith: "always be Ultron", "make Friday my default assistant", or **Who is there** in the settings.
  They come at once, and are there again each time he starts (`starts_as` in `config.yaml`). "Hey Friday" and "Hey Ultron" then wake them
  through a small wake word model too, and "Hey Jarvis" still wakes whoever is there. "Switch to Jarvis" brings him until the
  next start, "switch back" returns to your choice, and "always be Jarvis" makes him the usual one again. In a try with four made-up voices
  "Hey Friday" was heard four times and "Hey Ultron" three. Jarvis's entrance is not played when one of the others is there from the start.
- **Voice.** Twelve, British and American; each can be heard before you take it. "Use Emma's voice", "try another voice", "use an American
  voice", "which voices do you have?", "go back to your usual voice". "Is there a way to change your voice?" tells you all this.
- **A voice of your own.** "Record a voice for you": he shows five lines, you read them aloud, and he speaks in that voice from then on, also
  after a restart. "Use your usual voice" goes back, "use my recorded voice" returns, "delete my recorded voice" ends it.
  - Live only. He takes no recordings or clips, nothing from the phone or the other computer, the lines are picked at random, the first says
    that it is the reader's own voice, and one person has to read them all. That keeps other people's voices out. It isn't a lock.
  - What is kept is 1024 numbers (`workspace/.jarvis_recorded_voice.npz`), not the sound. They stay on that computer and are never sent.
    In a Discord call he uses his own voice, so that nobody takes him for you.
  - It is an extra. Nothing of it comes with him, with an update or with the setup: he says what it takes and downloads it only at your yes.
    That is about 2 GB, once, and about 2 GB of memory for as long as it is his voice. In any other voice it uses none.
  - ZONOS3-Mini speaks it, run by llama.cpp on the processor. Windows, and Macs with Apple's own chips. Not Macs with Intel's.
  - Measured on four cores with no graphics card: a sentence starts after 0.4 to 1.2 seconds, a very short one after up to 2.6 the first time.
    Two volunteers' voices from an open collection came out word for word in 26 of 26 lines. Not tried yet: Windows, a Mac, a real microphone.
- **Pace.** "Talk a bit slower", "talk faster", "set your pace to 1.3".
- **Colour.** Seventeen, or any other from the colour picker. "Always be violet", "keep this colour". "Go violet" alone still lasts until he starts again.
- **What keeps saying Jarvis:** his window's title and icon, his folders and files, and the small strip on the lock screen.

## Speed and personality

- **Instant answers.** Time, date, weather, greetings, thanks, "how are you" and jokes are
  answered on the PC in a fraction of a second, with no ChatGPT call.
- **Memory.** A question asked again within a day is answered from memory
  (`workspace/.jarvis_cache.json`). Anything about "today", "latest", the weather or the
  conversation so far is never remembered. Turn it off with `speed.cache_hours: 0`.
- **Routing on the PC when it's obvious.** "Draft an email to my landlord" goes straight to
  writing, "fix this error in my code" to coding, "compare the pros and cons" to reasoning,
  and short everyday questions to chat, with no router call. Only unclear requests ask the
  router model (`router.mode: hybrid`), and the chat answer starts at the same time, so the
  router's time isn't added on top. If the router then picks another route, that early answer
  is thrown away and costs one extra short answer (`router.answer_while_routing: false` stops it).
- **Jobs for the PC are planned early too.** While the router decides, and while the chat model hears a remark
  that may be a job ("drop my music on my headset"), the plan is already being written. A plan does nothing by itself: it is used only if the request turns out to be a job and
  nothing has changed since, and it isn't started once 60% of the plan's allowance is used. The same setting stops it.
- **Codex is sent only the job.** For plans and other answers in JSON, your own Codex plugins, skills, tool servers and Codex's
  coding manual are left out. On one PC that took a request from 36,000 tokens to 12,000.
- **Chat and photos.** Streamed ChatGPT answers also leave out the coding manual, plugins and tool servers.
  They keep the usual web search setting, model, reasoning effort and photo resolution. “What does this say?” reads the work
  as written. “Did I get this right?” checks the steps. To time both on a made-up page and compare first words with finished
  answers, run `python tests/live_chatgpt_times.py`. This uses your ChatGPT plan and leaves out the phone upload and voice.
- **One warm Codex.** Jarvis keeps `codex app-server` running instead of starting Codex for
  every request, and speaks each sentence as it arrives. If the server fails it falls back to
  `codex exec`. `codex.app_server: false` goes back to `codex exec` for everything.
- **Fast mode.** The writing, coding and reasoning routes use Codex Fast mode
  (`fast: true`), which works with GPT-6.3 Astra and GPT-6.2 Sol. It is quicker but uses
  more of your ChatGPT allowance. If your plan refuses it, Jarvis quietly asks at standard
  speed instead. Set `fast: false` on a route to save allowance.
- **Never silent.** If an answer takes more than 1.5 seconds Jarvis says something like
  "One moment, sir", and on very slow answers "Still on it". It is always a short line, and he skips it when the answer has just begun. There are a few dozen such lines, and as many
  goodbyes (with "good night" ones after 10 pm), and he doesn't repeat one he said lately. They are lists at the top
  of `jarvis/personality.py`, plus each route's `ack` in `config.yaml`.
- **Personality.** Jarvis is composed and precise, leads with the answer and now and then
  adds a useful heads-up. Dry humour turns up in about one reply in five
  (`personality.humour: 0.2`), never on serious topics. Witty stock lines start with `~` in
  `jarvis/personality.py`.

## The doorbell, with headphones on

With a headset on you hear neither the door nor someone calling you. Ask him to listen, and he says so in your ear, also in the middle of a game.

| Say | What happens |
|---|---|
| "Tell me if the doorbell rings", "listen out for the door" | He listens from then on, until you say stop |
| "Tell me if someone calls my name", "listen out for my name" | The same, for the first word of `user_real_name` |
| "Listen for the name Moe" | Another name you go by |
| "Learn my doorbell" | Ring it twice within two minutes. He knows yours from then on, and tells you if he can't hear it |
| "That wasn't the doorbell" | He leaves that sound alone |
| "Did the doorbell ring?", "are you listening for the doorbell?" | He tells you |
| "Stop listening for my name", "stop listening to the room" | He stops. So does a click on **Room ears on** on his screen |

**He hears through your headset's microphone**, and many of those take out all that isn't a voice, as NVIDIA Broadcast does. Then he hears no bell
either. "Learn my doorbell" shows that at once: if he says he heard nothing, turn the noise removal off. He doesn't listen while the microphone is
muted, or while your sound is on a speaker you named under `sound:`.

**It all happens on this computer**, on the processor, and only when there is something to hear. No sound is kept or sent, and nothing said in the room
becomes words. He keeps the names you gave him, and a row of numbers for your doorbell. It is off until you ask.

**How well it does**, measured on recordings (`tools/doorbell/train.py`), not yet in a real home: he heard about 3 in 4 doorbells that were new to him and
95% of those he had been taught. He took 7 of 1,000 household and outdoor sounds for a bell, church bells and alarm clocks above all, and nothing in 52
minutes of talk. A name is harder. Called in the same room he hears about 8 in 10, from another room 1 in 4 to a half, and he never made one up in half
an hour of talk. Names that are also English ones do best, and Yousef and Khaled he mostly misses.
