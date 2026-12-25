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
| "Delete the lesson" | Throws away what he heard, after a yes. Straight after starting, "never mind" does |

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
