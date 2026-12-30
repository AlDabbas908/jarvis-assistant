# School and studying

Quizzes, lesson notes, answers from your own notes, and coursework.

**Toddle** is a website some schools use for timetables and homework. **IAs** and the **TOK essay** are coursework in the IB Diploma. If you have neither, the rest works without them.

[All pages](README.md)

## Quizzes

"Quiz me on chemistry", "ask me ten questions about supply and demand", "quiz me on that". Jarvis asks one
question at a time, marks what you say, and keeps score. Questions are at IB level unless you change it.

- **While it runs:** "give me a hint", "repeat the question", "skip", "I don't know", "what's my score", "stop the
  quiz" and later "carry on with the quiz". If he misheard you, say so and he puts the mark right. Ask for something
  else ("open Spotify", "why is that?") and he does it, then asks the question again.
- **Weak topics:** a topic you miss comes back the next day, then 3, 7, 16 and 35 days after each time you get it right.
  Miss it again and it starts over. "Quiz me on my weak spots", "what am I weak at in chemistry?", "how am I doing in
  physics?" (a bar for each topic, on the display). He brings it up only in a quiz you ask for. Kept on the PC in
  `workspace/.jarvis_quiz.json`.
- **Getting ready for a test:** "help me get ready for my physics test". He finds the date in Toddle, if you are signed
  in, and asks eight questions: what you missed before, anything due back before the test, then the rest of the course.
- **From your own notes:** set `notes_folder` under `quiz:` in `config.yaml` (Markdown, text or Word files, so an
  Obsidian vault works). The passages that match what you asked for are sent to ChatGPT or Claude to write the
  questions from. PDFs are read once his index is ready (see below).

An answer that is word for word right, and all of the commands above except correcting a mark, need no model call.

## Answers from your notes

"What do my notes say about ionic bonding?", "according to my economics textbook, what is a tariff?", "what did my
teacher's slides say about redox?". Jarvis finds the passages, answers from them alone and says which note it was. If
your notes don't cover it, he says so. Then "open it" (in Obsidian, or at its page), "which note was that?" or "what
about covalent?". "Which note covers elasticity?" and "open my notes on ionic bonding" need no model call.

- **Set-up:** `folders` under `vaults:` in `config.yaml`, or just the quiz's `notes_folder`. Markdown, text, Word,
  PowerPoint and PDF (`pip install pypdfium2`). Scanned pages have no text to read.
- **How:** he keeps an index in `workspace/.jarvis_vaults.db`. The first reading takes a minute or two for a few thousand
  files; after that he looks for changes every half an hour, not during games. A search takes a few thousandths of a second,
  and quizzes use it too.
- **As stars:** while he answers from your notes, they stand round him on the HUD as a sky: a cluster for each vault, a star for
  each note he can answer from, a bigger one the longer it is, and faint lines between notes that link to each other. Once the
  answer is there, the notes it really came from light up and are listed. "Show my notes as stars" puts the sky up any time, "hide the stars" takes it
  away. It needs a window more than 1000 pixels wide with no other panel you opened, and stays away during games. `stars: false` under
  `hud:` leaves it for when you ask. To see it: `?demo=stars`, `?demo=stars-lit`.
- **Private:** your notes are only read, never changed. Only the passages that match go to ChatGPT or Claude. In vaults you
  share, classmates' work is left out: files called "Name - ..." in a `Work` folder, unless the name is yours. So are
  past papers and folders starting with `_`.

### Word lists

“Make a word list from this” makes a Word table of the chapter’s key terms, short meanings and sources.
Jarvis uses highlighted text first. Otherwise he reads the open or selected file or the web page in front.
You can name the source explicitly to ignore a highlight.

| Say | What happens |
| --- | --- |
| “Make a word list from this file” | Uses one saved PDF, Word document, slide deck, text or Markdown file, or scan |
| “Make a word list from this page in Arabic too” | Adds a column with the Arabic term and meaning |
| “Give me fifteen key terms from the highlighted text as flashcards” | Starts a [flashcard](#flashcards) deck with each term on the front and its meaning on the back |
| “Turn them into flashcards” immediately after making a Word list | Uses the same entries without reading the chapter again |

Unless you give a number, he aims for one term per 150 words, between 10 and 40. He can give fewer if the text
has fewer useful terms. He checks each term against the passage. The label **meaning added** identifies
definitions whose wording he can't verify there. The source names the PDF page or slide where the term appears.
PDF page numbers count from the first page, including any cover. For material without fixed page numbers
he labels the document, web page or selection.

Long chapters go through in parts. The computer's text reader handles scans. If a page or part can't be read,
Jarvis flags the list as partial. The file reader stops at 600 PDF pages or 600,000 characters of file text.
Save changes in your editor before asking.

Ask at the unlocked computer. With `word_list` and `quiz` enabled in `config.yaml`, Jarvis gives the text to
the signed-in ChatGPT or Claude model with tools off. He saves a new file in `workspace/Word lists` unless you
ask for cards. The chapter text stays out of the conversation log and action planner. To turn a new Word list
into cards, ask on your next turn within ten minutes. Removing a deck leaves the Word file in place.

### Flashcards

“Make flashcards from my biology notes” makes up to ten question and answer cards from the same revision folders
and vaults as quizzes. Each card names its source. Ask for a number up to twenty, or try these requests.

| Say | What happens |
| --- | --- |
| “Make five flashcards from my note on enzymes” | Uses the matching note passages |
| “Make flashcards from this file” | Reads the document selected in its folder. You can also name a file or give its path |
| “Make flashcards from the highlighted text” | Uses just the text you highlighted |
| “Make flashcards from this web page” | Reads the open page. You can also give a public web address |
| “Flip”, “right”, “wrong”, “skip” | Turns the card over, records how you did or moves on. You can click the same controls |
| “Review my flashcards”, “Review due flashcards”, “Review flashcards on biology” | Starts with cards due today. With none due, the first and last requests show the most recent matching deck |
| “Stop flashcards” | Puts them away without losing your decks |
| “Put them in Anki” | Saves the current deck under `workspace/Flashcards`. The UTF-8 file is ready for the Basic note type in Anki |

For [Anki's text importer](https://docs.ankiweb.net/manual/importing/text-files), choose File → Import and select
the exported file. The two columns are separated by a tab. Each answer includes its source. Jarvis only saves
the file locally. Repeating the export creates another copy.

Missed cards come back the next day when you review. Getting them right on later reviews increases the gap to
3, 7, 16 and 35 days. Getting one wrong brings it back tomorrow. A skip leaves the review date alone.

Relevant text goes to the signed-in model. File and page reading is limited to the first 24,000 characters of accessible text.
Decks and review dates stay in `workspace/.jarvis_flashcards.json`. “Show me what you know about me” lets you remove
a deck after confirmation. Exported files stay in place. Flashcards use the quiz settings.

### A podcast from your notes

"Make me a 10 minute episode on ionic bonding", "turn my notes on enzymes into a podcast", or "make me an episode on this" with
something open. Jarvis and Friday talk it through in their own voices, made from what your notes say about it. It ends with a few
quick questions, with time to answer out loud. It takes a few minutes in the background, and he tells you when it's ready.

| Say | What happens |
| --- | --- |
| "Play my episode", "play the episode on enzymes" | From where you left off, or "from the start" |
| "Pause", "go back a bit", "skip this section", "faster", or any question | As when he reads aloud. He answers, then the two of them go on |
| "What episodes do I have?", "is my podcast ready?", "cancel the podcast" | The list, how far it is, or stop making it |
| "Make the last episode shorter", "delete the episode on enzymes" | Another version, or gone, with its recording |

- **On your phone:** it waits under Episodes on his page. Tap it, and it plays on with the phone locked, in a tunnel or with your
  computer off, and the car's own buttons work. Ask him something and it stops, then goes on after the answer. The place is
  shared, so what you hear in the car is where it carries on at your desk.
- **"Hey Siri, talk to Jarvis" in the car:** "play my episode" plays it there too, as long as he uses his own voice and not Siri's.
- **What it is made of:** your notes and nothing else. If they have next to nothing on it, he says so and asks before making one from
  what he knows himself. If a note is plainly wrong, one of them says so. They can still get something wrong, so check what matters.
- **Length:** 10 minutes unless you say, from 3 to 30. A longer one uses more of your plan, and he asks first when the plan is nearly used up.
- **Where:** a sound file (.m4a) for each in `Jarvis podcasts` in your Documents, and the words in `workspace/podcasts`. Nothing is
  published. "Play me a podcast about history" is still Spotify's.
- **Private:** the passages that match go to Claude or ChatGPT, as when he answers from your notes. The voices are made on your
  computer. Change it all under `podcast:` in `config.yaml`. To see it: `?demo=episode`.

### Vaults he makes for you

No notes ready for him? "Build me a vault for biology from my Bio notes folder" and he makes some from your files: a note for each
topic, linked to each other, in which every point names the file and page it came from.

| Say | What happens |
|---|---|
| "Build me a vault for biology" | He opens a folder. Copy your files into it, then say "they're in" |
| "... from my Bio notes folder", "... from this folder", "... from these files" | He takes them from there: a folder by its name, or what you have selected in the window in front |
| "Turn my chemistry folder into a vault" | The same |
| "Add this folder to my biology vault" | Adds what is new to the notes there are, and makes notes for new topics |
| "How's my vault coming along?", "stop building the vault", "carry on with the vault" | How far he is; stops, keeping what is written; goes on from there |
| "Open my biology vault", "what vaults do I have?" | Opens it, in Obsidian if it knows it |

- **Where:** `vaults` in Jarvis's own folder, one folder for each. Updating him never touches it, git doesn't see it, and he has no way
  to delete a vault: ask him to and he only tells you where it is. To remove Jarvis and keep them, move that folder first.
- **Which files:** Word (.docx), PowerPoint (.pptx), PDF, text and Markdown. Not scans, pictures, or the old .doc and .ppt; he names
  those he couldn't read. Yours are only read: the vault has copies, in `Course Files`. Folders called Past papers, or starting with `_`, are left out.
- **What you change stays:** when you add files he puts new lines into the notes and takes none out. Rename a note, move it or rewrite
  it as you like. A note you made yourself he never writes in.
- **Obsidian isn't needed.** He answers from the notes, and shows them on his display. In Obsidian: "Open folder as vault", and pick the vault's folder.
- **Your plan:** what is in the files goes to ChatGPT or Claude, a few pages at a time. Before more than about 130 pages, or once 80% of your
  plan is used, he says so and waits for a yes. If it runs out halfway, what is written stays, and "carry on with the vault" does the rest.
- **Check what matters:** a point without a source is left out, but he can still misread one. The link beside it opens the file.
- Settings are under `vaults: build:` in `config.yaml`. The rules for writing in a vault are in `jarvis/vault_files.py`.

## A memory palace of your notes

"Make me a memory palace on ionic bonding", or "turn my notes on enzymes into a memory palace". It's the old trick for learning by
heart: each fact becomes something odd standing in a room, and you walk from one to the next. It takes a few minutes in the
background, and he tells you when it's ready.

| Say | What happens |
| --- | --- |
| "Walk me through my palace" | He walks you from room to room in 3D, and says what stands there and what it stands for |
| "Next", "go back", "go to the melting egg", "the third room", "what does this stand for?" | You move about in it |
| "Test me" | He walks you back through with the things gone and asks at each place. The thing comes back once you have answered |
| "Give me a hint" | A look at the thing, without its name |
| "What memory palaces do I have?", "delete my palace on enzymes", "stop building the palace" | As it says |

- **What it is made of:** your notes and nothing else. If they have next to nothing on it, he says so and asks before building one from
  what he knows himself. A model picks the facts and can get one wrong, so check what matters.
- **The test is a quiz:** "skip", "what's my score" and "carry on with the quiz" work, and what you missed comes back in your quizzes.
- **How big:** 8 things unless you say ("with ten things"), from 4 to 12, two to a room.
- **On your phone:** he can test you there by voice. The rooms are only on his screen at the computer.
- **Private:** the passages that match go to Claude or ChatGPT, as when he answers from your notes. The palaces stay on your computer.
  Change it under `memory_palace:` in `config.yaml`. To see one: `?demo=palace`.

## Explaining it later

Something confuses you, and there's no time for it now. Say **"save this for later"**, and he keeps the text you highlighted, or a picture of the screen if nothing is
highlighted. "Save that for later" keeps his last answer. When you have time, say **"explain what I saved"** and he makes one short lesson of it all.

- "What did I save for later?" lists it, "forget that one" and "forget everything I saved" clear it, and "give me that lesson again" repeats the last one.
- Up to six things go into one lesson, and are deleted once he has explained them. The rest wait for the next.
- Saving uses no model and stays on your computer. The lesson goes to Claude, or to ChatGPT if Claude can't answer, with the text and pictures you saved.

He never brings it up himself. Change it under `explain_later:` in `config.yaml`.

## Notes from a lesson

Say "take notes on this physics lesson" and Jarvis listens until you say "Hey Jarvis, stop". A minute or two later the notes are ready:
a summary, homework and dates, what was taught, and what he wasn't sure he heard right.

| Say | What happens |
|---|---|
| "Take notes on this lesson", "listen to my chemistry class" | He starts listening, once you have asked. **Ask your teacher first**; he reminds you the first time |
| "Hey Jarvis, stop", or "the lesson's over" | He stops and writes it up |
| "Hey Jarvis, pause", "Hey Jarvis, carry on" | Nothing said in between is heard |
| "Hey Jarvis, mark that" | What was just said is marked as important in the notes |
| "Open my lesson notes", "read me my lesson notes", "what was the homework from that lesson?" | Afterwards |
| "Delete the lesson" | Asks before discarding it. Confirm at the unlocked computer, even for “never mind” |

- **While he listens** the display says so, with the time, and so does the title of its window. He makes no sound at all: reminders and answers
  to what you type are only shown. The computer doesn't go to sleep by itself, but closing the lid ends the listening.
- **The teacher can't give him orders.** After "Hey Jarvis" he takes only stop, pause, carry on and "mark that", whoever says it.
- **What is kept:** the sound becomes words on this computer and is never saved. The words go to Claude or ChatGPT, which write the notes, and are
  deleted once those are there. If that fails they are kept, for "try the lesson notes again".
- **Where:** a folder for each subject under `Jarvis notes/Lessons` in your Documents, as markdown files. Set another under `lessons:` in
  `config.yaml`. In a shared vault your classmates can read them.
- If you forget him, he stops after 20 minutes without a word, or after two hours.

## Study sessions

"Start a 45 minute chemistry session", "let's study physics for 2 hours", "start a maths session until 6".
Longer sessions get breaks, inside the time you asked for. Along the way: "how long is left?", "take a
five minute break", "skip the break", "pause the session", "add 10 minutes to the session", "stop the
session". If a game is opened while you should be working, Jarvis mentions it, three times at most; "stop
nagging me" ends that for the session. Then ask "how long did I study this week?", or yesterday, last week,
or "how much chemistry have I studied this month". Time is counted only while Jarvis is running. Lengths,
breaks and nudges are under `focus:` in `config.yaml`.

## Debates

"Argue with me about whether zoos should exist", "homework should be banned, prove me wrong", "play devil's advocate on my
view that art needs an audience", "argue with me about that". Jarvis takes the side you don't and goes for the weakest part
of each point you make, in two or three sentences. You just talk back: no "Hey Jarvis" in between, and you can cut in.

- **At the end:** "who won?", "which of my arguments held up?" or "let's end the debate". He drops his side and tells you
  what held up, what didn't and what to work on, with every argument of yours in a table on the display.
- **Meanwhile:** "let me think" gives you time, "swap sides" and "go easier on me" work, and he does anything else you ask
  ("turn it down", "what's the weather?") and then goes back to it. "Stop" leaves it for now, and "carry on with the
  debate" picks it up again.
- The side he takes isn't his opinion. He is told to argue only from what is true, but check a fact before you use it in
  an essay. What you say in a debate isn't remembered as a fact about you, and the debate is gone once he is closed.
- `debate:` in `config.yaml` has the models. One model call for each point.

## Citing a page

> "Cite this page." "Cite this in APA." "Now in Chicago." "Cite the link I copied." "Use Harvard for my citations."

With a web page in front, he puts its reference on your clipboard in MLA, APA, Harvard or Chicago, with the italics where they
belong. It's on his display too, with what goes in brackets in your text.

- He loads the page once more and uses what it says about itself: author, date, site, and the journal, volume and DOI of a paper.
  **Nothing is made up.** What the page doesn't give is left out, and he says so. Always give it a quick look before you hand it in.
- Some sites don't let him read the page. Then the reference only has the title and address, and he tells you.
- No ChatGPT or Claude call. Settings are under `citations:` in `config.yaml`.

## Counting words

> "How many words is this?" "What's the word count of my physics IA?" "Am I over the word limit?"

He counts what is highlighted, else the document or page in front, or a file you name. For a Word file he also says about how many
are left without headings, tables, captions and references, and how far that is from the IB's limit where he knows which one applies:
a science, business or history IA, the TOK essay and exhibition, the extended essay. Check your own subject's rules for what counts.
Google Docs and Word in the browser don't show him the whole text, so press Ctrl+A there first (Command+A on a Mac).

## Your school bag

> "I need to bring my calculator for maths." "I need my PE kit on Sundays." "Put my poster in my bag for tomorrow."
> "What do I need for school tomorrow?" "Take the calculator out of my bag."

Tell him once what goes with a lesson, a weekday or one single day. From then on he looks at your timetable in Toddle and tells you what to
pack, when you ask, in "wrap up my day" and in the morning's briefing until your lessons begin. Without a day he takes the next one with
lessons. "Undo that" takes back a change. It's kept in `workspace/.jarvis_bag.json`, and on both computers if they share a memory. Without
Toddle he only knows what goes with a day, not with a lesson, and says so. Switch it off with `school_bag: enabled: false`.

## Your IAs

| Say | What happens |
|---|---|
| "How are my IAs going?", "When are my IAs due?" | Where each one is, the school's dates for them, and which to pick up first |
| "Let's work on my economics IA", "... for an hour" | Opens your newest draft, starts a study session and recalls the next step |
| "What's next for my physics IA?", "Give me feedback on my maths IA" | Reads the draft, the comments in it and your notes, says where it stands, and puts the next steps on the display |
| "Open my CS IA", "When is my maths IA due?" | Just that |
| "My physics IA is the pendulum" | Remembers which of your drafts it is, and ignores the ones on another topic and their notes |
| "My TOK exhibition is done" | Leaves it out from now on. Nothing changes in Toddle |
| "What are my IA steps this week?" | This week's small step for each IA and the TOK essay, nearest deadline first |
| "Plan my physics IA", "Plan my TOK essay" | Reads the draft if it has changed, and works weekly steps back from the due date |
| "I've done this week's physics step", "I've done the uncertainties" | Ticks it off and says what is next. Ticking it on the display works too |
| "I missed this week's physics step", "I'm behind on my maths IA" | Spreads what is left over the weeks that remain, and says if it gets tight |
| "My maths IA is due on 5 March" | Plans to your date instead of the school's. "Use the school's date for my maths IA" goes back |
| "I've handed in my TOK essay draft" | Moves on to the next date, such as the final |

Which IAs you have and their dates come from Toddle, up to five months ahead. Drafts are found on this PC by name. One
with your name on it is yours ("Mhd" counts for Mohammed), one starting with somebody else's isn't, and if that leaves a
doubt he asks once and remembers. Only "what's next" and feedback use a model, and send it that draft and your notes on
it. He never makes up a due date: where the school has none, he asks. A week ends on Saturday, a step not done by then
moves to the next one, and until a draft has been read the steps are the usual ones for that kind of work. Orals and
exhibitions are only planned if you ask for one by name. He never changes a draft and won't write any of one: it has to be your own work. Only Word files can be read, not
PDFs, and he can't see graphs or equations. Settings are under `ia:` in `config.yaml`.

## Writing speaker notes

Save your PowerPoint (`.pptx`) and bring it to the front, or select it in Explorer or Finder. Say
**“Write my speaker notes for a five minute talk.”** Jarvis puts what to say in the Notes pane of each
slide in **a copy beside the original**. Look for “Speaker notes” in the new filename, or say “Open my speaker notes”.

- He aims for about 130 words a minute, giving busier slides more time. Five minutes gives him about 650 words.
  He counts notes you already wrote toward that total and leaves them alone. **“Write new speaker notes”**
  replaces them in the copy. Without a time he allows about half a minute per slide that needs notes.
- To give him more facts, select the PowerPoint and the supporting files together and say
  **“Write my speaker notes using these files.”** Use readable text such as Word, PDF, Markdown or plain text.
  He checks the draft against excerpts from your slides and files. He can go short if there isn't enough to say.
  He tells you how long the words actually come to.
- He uses what he's learned about how you write. After practising, say **“Write my speaker notes from my rehearsal”**
  within 30 minutes to use your phrasing and the time you asked for in practice. You can give him a different time.
  The rehearsal supplies wording only. Starting another rehearsal or closing Jarvis puts the previous one out of reach.
- Look for **[Jarvis draft]** in the notes. Check his wording before you present. For a slide with just a picture,
  he marks his description for review or says which slide he couldn't read.

The slide text, any pictures he needs to read, supporting text and any rehearsal you ask him to use go to
ChatGPT or Claude without tools or web access. The job history records the request, file locations and timing.
The draft stays in the PowerPoint copy. Turn this off with `speaker_notes` under `making` in `config.yaml`.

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

## Mind maps

Say "make a mind map while I talk about my physics IA", and think out loud. A mind map grows on his screen as you go, and he doesn't say a word
until "Hey Jarvis, I'm done".

| Say | What happens |
|---|---|
| "Make a mind map while I talk", "let's brainstorm, make a mind map" | He listens. A few seconds after a sentence or two, what you said is on the map, under the branch it belongs to |
| "Hey Jarvis, I'm done" | He stops listening and tells you how much is on it. "Pause", "carry on", "undo that" and "never mind" work in the middle too |
| "Make a mind map of photosynthesis" | He fills one in by himself |
| "Add friction under method", "move parallax to errors", "take off the pulley", "rename results to data" | Changed at once |
| "Join the two about errors", "add some ideas to theory", "what's missing?" | He thinks first |
| "Carry on with the mind map" | He listens again and adds to it |
| "Save it" | A picture and an outline, in your Documents under Jarvis notes, Mind maps |
| "Which mind maps do I have?", "open my mind map of the beam", "delete it" | The last forty are kept |

- **It holds what you said, in few words**, and nothing you didn't say, unless you ask him for ideas. A branch keeps its place and its colour, so the
  map grows and doesn't jump about.
- **What is kept:** the sound becomes words on this computer and is never saved. The words go to Claude or ChatGPT to be put on the map, and are
  then gone. The maps stay in `workspace/.jarvis_mind_maps.json` until you delete them.
- If you forget to tell him, he stops after four minutes of silence.
- `mind_maps:` in `config.yaml` has the settings. It uses the ears he has for lessons, so `lessons:` has to be on too.

## Presenting with PowerPoint or Keynote

Open a deck in **PowerPoint on Windows or Mac**, or **Keynote on Mac**. On Windows bring PowerPoint to the front.
On a Mac say **“get ready to present”** while you have time to allow Automation. Jarvis checks the open apps and
their slides without starting a show. He needs his display, computer control and screen-sharing protection.
Turn on Do Not Disturb yourself on a Mac.

Say **“present with me”** for a five-minute clock, or **“present with me for ten minutes”**. You can also say
**“start the show from the current slide”** or **“present with me from the first slide”**. With several presentations
open on a Mac, he asks which one. Say its number before the talk. He checks that the same document is still open.
The Mac starts at the first visible slide by default. The clock reaching zero never ends your talk.

| During the show | What happens |
|---|---|
| “Jarvis, next” | One step, including a build. A bare “next” from the room does nothing. |
| “Next slide”, “go back”, “go back two” | Move by whole slides, skipping hidden slides. |
| “Go to slide twenty-three”, “slide 200” | Go to that number if it’s visible. |
| “Go to the slide about elasticity” | Search the titles first, then the words on the slides. If more than one matches, nothing moves. |
| “Black screen”, “white screen” | Blank the show. Repeat the colour or say “back to the slides” to return. On Mac keep the presenting app in front for these shortcuts. |
| “How long have I been talking?”, “how long have I got?” | Show the clock silently. On a paired phone, tap **Presentation time** to see elapsed and remaining time. |
| “End the show” or Esc | Finish and put back the windows Jarvis hid. If you were already sharing, you still are. |

On Mac, the clock appears only when Jarvis can identify a separate presenter display. If the screens are mirrored,
there’s just one, or the window has an unfamiliar name, use the phone. On Windows the other monitor shows the time
left and the next title. With one Windows monitor the clock appears only on request.

Jarvis stays silent and holds alerts. He recognises just these short commands locally. No conversation model hears
the room. He keeps no recording, transcript or slide index. The words in the open file are only searched in memory.
He waits for you to move the slides unless you say **“move on when I'm ready”**. Say the last written point on the
slide (at least two words) and pause. A key press, a click or **“stop moving on”** switches that off. Set the default
clock or turn the feature off under `live_show` in `config.yaml`. Practising a talk has separate settings.

### Trying it on a Mac before a talk

1. Open a short test deck in each app. Include a build, a skipped slide, a word only in the body and two slides with the same title. Select a middle slide. Connect an extended display and enable presenter view in the app.
2. Say “get ready to present”. Allow the presenting apps and System Events under Automation. Check Accessibility and the microphone in System Settings, Privacy & Security. If access is denied, check that Jarvis reports it before the show. Repeat after granting access.
3. Start from the current slide, pick the numbered deck and verify the right file and slide on the audience screen. Repeat from the first slide with the other app. Check that no permission prompt interrupts either show.
4. Try the commands above, including a build followed by a whole slide, back two, a numbered jump and both colours. Check that the body word works, a repeated title and a bare “next” do nothing, and unrelated speech never gets an answer.
5. In a longer test deck, try “go to slide two hundred” and “go back two”. Check that the right slides appear without a new permission prompt.
6. Ask for time, swap displays, then try mirroring. Check that the audience never sees the clock. Tap **Presentation time** on a paired iPhone. It should show both times for four seconds, without moving a slide or speaking. Check for silence even when a timer expires.
7. End by voice, then try Esc and quitting the app in separate runs. Check that sharing returns to its earlier state and that the talk and slide text are absent from history and logs.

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

## Marking a past paper

Do a past paper by hand, then on [his page on your phone or iPad](devices.md#on-your-phone) take a photo of each page, up to 12 at a time, and tap
**Mark my past paper**. He marks it by the mark scheme, says where you lost marks and why, and offers to quiz you on those bits.

| Say | What happens |
|---|---|
| "Mark my past paper" | Your marks, a table of every question on the screen, and rings on your photos where marks were lost |
| "It's physics paper 2, May 2023" | If the photos don't show which paper it is |
| "The second one", "it's called bio p1 ms", "it's in my downloads" | Which mark scheme he should use, if he asks |
| "Here's question 3 again" with a closer photo | He adds what he couldn't read before |
| "Look at 2b again, I did write the unit" | He looks once more, and changes the mark only if the mark scheme and your photo support it |
| "Yes" after his offer, or later "quiz me on what I got wrong in my last paper" | A [quiz](#quizzes) on the ideas behind the marks you lost |
| "How are my past papers going?" | The ones he has marked, with your marks |

- **The mark scheme** can be among your photos, or a file on this computer (PDF, Word or a picture) with the subject, the paper and "mark scheme",
  "markscheme" or "MS" in its name or in the names of its folders. If more than one could be it, or the photos
  don't show which year it is, he asks. He never gets one from the web.
- **He makes no mark up.** With no mark scheme he says so and gives none. The same for a question he can't read, or whose marks he can't find in the mark scheme:
  it is left out of the total, and he tells you which. If the mark scheme turns out to be for another paper, he says that and marks nothing.
- He can still misread handwriting or judge a point differently from an examiner. He says which marks he isn't sure of.
- The photos and the mark scheme go to Claude, or to ChatGPT if Claude can't answer. The photos are never saved, and go ten minutes after you last
  asked about them. Your marks and where you lost them are kept in `workspace/.jarvis_past_papers.json`; "show me what you know about me" lists
  them and can delete them.
- Settings are under `past_papers:` in `config.yaml`.

## Planning your exam season

Say **"plan my exam season"**. He takes your exam dates from the school calendar and your own, asks for any he doesn't have, and gives you a
revision plan for every day until the last one.

| Say | What happens |
|---|---|
| "Physics paper 1 is on 5 May and paper 2 on the 6th" | He notes the dates and plans around them |
| "What should I revise today?", "what's my revision for tomorrow?", "what should I revise this week?" | The day's blocks out loud, the week and your exams on the screen |
| "I've done my physics revision", "I've done the first one", "that's done" | Ticked off. A study session on that subject ticks it off too |
| "Start my revision" | A [study session](#study-sessions) on the next block |
| "I can revise two hours a day", "an hour on Mondays", "no revision on Fridays", "I can't revise tomorrow", "less revision" | He plans again around that |
| "Why so much physics?", "what changed in my revision plan?" | What it goes by |
| "I don't have a chemistry exam", "take chemistry off my revision plan", "stop my revision plan" | Out it goes |

- **It shifts by itself.** The nearer an exam is, and the lower your marks in [past papers](#marking-a-past-paper) and [quizzes](#quizzes), the more time that subject gets,
  starting with the topics you lost marks on. The day before an exam belongs to that exam. What you miss is spread over the days left.
- He never makes a date up, and never brings the plan up by himself, except to say after marking a paper that it has changed.
- Until you say otherwise it is 90 minutes on a school day and 3 hours on a day off, in blocks of 45. That, and the days of your weekend, are under `exam_season:` in `config.yaml`.
- No model is used. It is kept in `workspace/.jarvis_exam_season.json`; "show me what you know about me" can delete it.
