"""Spoken requests for the guide changes since cbd448c. All people and conversations are invented.

Each block has requests, then things that must NOT start that job. Keep these independent:
a mistaken match mustn't change the starting state of the next test. The separate MODEL_ONLY
talks below need interpretation, context or more than one action. They aren't score denominators.
"""

TALKS = {
    "collect_sources": """
uhm save this quote for my history essay
show my quotes for biology please
keep that passage for the geography project
could you list my sources for the TOK essay
save the highlighted text for my art essay
so, show me the quotations for physics
collect this quotation for maths
quotes for the chemistry essay please

don't save this quote for my essay
the teacher said save this quote for biology
where do quotes for TOK go
remind me to list my sources for the essay at 9
""",
    "flashcards": """
uh make me ten flash cards from my history notes
turn these into flashcards
please could you go through my flash cards
export these cards to Anki
review flashcards
make a deck of flashcards on circuits
uhm study my due flashcards
could you turn my notes on cells into flash cards please

my flash cards are in my bag
don't put them in Anki
I think you should review your flashcards
remind me to make flash cards at eight
""",
    "mock_exam": """
a mock paper on rivers
could you set me a mock test for 20 minutes on waves please
mark my mock paper
uhm give me a mock exam about cells
generate a practice mock test from my history notes
grade my mock answers
make me a fresh mock paper on inflation
mock test on forces for half an hour

my mock exam starts in half an hour
I passed my mock test
mark my mock exam date on the calendar
find a real past paper for physics
""",
    "live_show": """
uh present with me for five minutes
present with me please
could you present with me for 12 minutes
okay so present with me for a minute
present with me for eight mins
present with me for a quarter of an hour
hey would you present with me for three minutes please
uhm present with me

will Noor present with me
present with me tomorrow at ten
help me practise my presentation
don't present with me for five minutes
""",
    "mind_map": """
mind map of erosion
make a mindmap about the water cycle please
uhm make a spider diagram of mitosis
draw me a concept map of gravity
which mind maps have I got
make a mind map as I talk
can you show my mind maps
start a mind map while I talk about the garden

don't make a mind map
a mind map might help
map out the route to school
message Ziad on WhatsApp to make a mind map
""",
    "translate_document": """
uhm translate this PDF to Arabic
translate the whole document to French for me
please translate my Power Point slides into Spanish
could you translate that word file into German please
translate this presentation to Turkish
translate this pee dee eff to English
translate the selected file into Italian
translate these slides to English please

translate the word file into Arabic in this sentence
translate this highlighted sentence into French
do not translate this PDF into Polish
can you teach me how to translate a document
""",
    "spreadsheet": """
in Excel which month cost me the most
could you remove duplicate rows in Excel please
in this spreadsheet, add a column for tax
how much in total in the open workbook
make a pie chart of this in Excel
fix the dates in my spreadsheet
uhm what is the average in Excel
in Excel format the prices as currency

don't remove duplicate rows in Excel
how do I remove duplicates in Excel
I work in Excel all day
delete the duplicate photos from my desktop
""",
    "mac_texts": """
uhm text Dad
any unread texts
can you text Mum that I'm outside
read my new texts please
text Dad that I'll bring tea
any new iMessages
text Mum
would you text Dad on iMessage saying see you at six

text size is fine
text Dad on Discord that I'm here
don't text Mum that I'm late
text Dad or Mum that I'm outside
""",
    "call_notes": """
take notes during our call
can you take some notes on this Zoom call
open my last call notes
show me the call notes please
uhm take notes for this meeting
please start taking notes on my Teams call
make notes during the Discord meeting
write notes on this browser call

I take notes on this call every week
don't take notes during the call
take notes on this chemistry class
remind me to open my call notes at six
""",
    "whatsapp_file": """
send Mum my physics IA on WhatsApp
save the file Mum sent me on WhatsApp
uhm send my physics IA to Mum on WhatsApp
save the essay from Mum's WhatsApp
could you send Mum my physics IA over WhatsApp please
get the essay from Mum's chat on WhatsApp
WhatsApp Mum my physics IA
download the essay Mum sent on WhatsApp

don't send Mum my physics IA on WhatsApp
did you send Mum my physics IA on WhatsApp
save the essay attached to Mum's email
I sent Mum my physics IA on WhatsApp
""",
    "unsubscribe": """
unsubscribe from newsletters I never read
would you unsubscribe me from the newsletters I don't read
please unsubscribe me from all the newsletters I do not read
unsubscribe from my newsletters that I never read please
uhm unsubscribe me from newsletters I don't read
un subscribe me from newsletters I never read
unsubscribe from all my newsletters that I don't read
can you please unsubscribe me from newsletters I never read

don't unsubscribe me from newsletters I never read
unsubscribe me from bank statements
how do I unsubscribe from newsletters I never read
I should unsubscribe from newsletters I never read
""",
    "job_report": """
job report please
show me my job report
how did my overnight job go
uhm show the job report
how did the overnight job go then
could you show me the job report
overnight job report
please show my job report

I've got a job interview
the overnight job went well
write a job report for Rima
remind me about my job report at nine
""",
    "folder_rules": """
rename every new scan by date
when a PDF shows up in Downloads, move it to School
copy every PDF in Downloads to School
uhm sort every photo by month
whenever a spreadsheet arrives in Downloads copy it to School
each time a scan lands in Downloads rename it by its date
convert every image in Downloads to PDF
could you move every new PDF in downloads into School please

don't move every PDF to School
I rename every scan by date myself
move this PDF into School
remind me to sort every photo by month tomorrow
""",
    "bills": """
uhm who owes me
I paid 18 dinars for lunch with Nada and Yusuf
how much do I owe
I owe Iman 12
Rami owes me 15 for the taxi
who do I owe money to
I paid 30 for dinner with my brother
please show my debts

I paid 30 for dinner with my card
I owe you an apology
send 15 dinars to Alia
I paid 12 for a taxi with cash
""",
    "run_out": """
my passport expires on 3 May 2032
the school trip form is due back on Tuesday
what expires next year
the fridge has a two year warranty from 4 May
uhm my visa runs out on 8 March 2031
remind me a month before my passport runs out
what's expiring this year
my passport runs out on the 15th of June 2030

I ran out of milk
my battery runs out on trips
what does the lease say about the warranty
my passport photo is terrible
""",
    "ask_my_files": """
what does my lease say about cats
which of my PDFs mentions solar panels
what does our insurance say about flooding
uhm what does the contract say about holidays
which document mentions the deposit
what did the rental contract say regarding pets
which spreadsheet mentions the club budget
please could you tell me what my lease says about repairs

what do my notes say about photosynthesis
what does this website say about leases
find the latest version of my essay
which email mentions the deposit
""",
    "the_rest": """
watch me do two of them
now do the rest
carry on with the list
can you watch me do 2 of those
uhm do the rest
resume the list please
watch me do the first two
could you please do the rest for me

I'll do the rest
do the rest of my homework
watch me do two pushups
don't do the rest
""",
    "paper_scan": """
scan these two receipts
scan in this school letter for me
please digitise this contract
could you scan my invoice into a PDF please
uhm scan this form
can you scan pages
scan the handout as a searchable pdf
scan this bill

don't scan my receipt
scan my computer for viruses
turn these photos into one PDF
I can scan this letter later
""",
    "draw_pictures": """
draw a blue bicycle in the snow
could you make a poster for our school fair please
paint me a sunset over the sea
uhm draw me a glass castle
create an image of a sleeping cat
design a colourful poster for a book club
illustrate a tiny fox in the rain
generate a picture of an orange boat

draw a conclusion from this
draw a graph of supply and demand
draw the curtains
I like to paint pictures of cats
""",
    "photo_finder": """
my photos of the sea
find my pictures of the red bike
photos of mountains last winter
could you look for my photo of a turtle
uhm find the photo of the beach
search my photos for a dog
find me the picture with the orange cat
my pictures of snow from last year

find the screenshot of my timetable
take a photo of the sea
show me photos of Istanbul online
I love my pictures of the beach
""",
    "small_print": """
uhm explain this agreement
what am I signing up for here
please read the fine print
what would I be agreeing to if I accept
go through these terms and conditions
sum up this contract
would you check the privacy policy please
what am I consenting to on this page

I agree to the terms
sign this agreement
write a contract for my landlord
what does my rental contract say about pets
""",
    "sign_it": """
sign it on page two
could you put my signature on this contract please
set up my signature please
sign the school form where it says parent
uhm sign this PDF
add my signature to the consent form
delete my signature please
sign this pee dee eff

don't sign this PDF
sign in to my account
delete my signature from the email
sign this PDF later when I say so
""",
    "word_edit": """
cut sentence two
could you move the first paragraph to the end please
join the second and third sentences
uhm remove the last sentence
make my conclusion a bit shorter
combine paragraphs 2 and 3
move the paragraph about friction to the start
rewrite the intro

don't cut the last sentence
cut the last minute of this video
I deleted the first paragraph
join the first and second calls
""",
    "phone_files": """
send my physics IA to my iPhone
put my physics IA on my mobile
could you send my physics IA to my phone please
copy the physics IA to my phone
please send my physics IA to my phone
uhm put my physics IA on my phone
send the physics IA to my phone please
copy my physics IA onto my iPhone

don't send my physics IA to my phone
send a message to my phone
send my physics IA to Nadine's phone
send my physics IA and my passwords to my phone
""",
    "phone_outbox": """
how does the phone outbox work
what is my phone outbox
how does my phone out box work
uhm how does my phone outbox work
how does my phone outbox work please
what's the phone outbox
tell me about my phone outbox
could you explain the phone outbox

empty my phone outbox
how does my Outlook outbox work
my phone outbox is empty
send everything in the outbox
""",
    "phone_places": """
remind me to get milk when I get home
when I get to school tell me what's due
remind me when I leave home to grab my bag
give me a briefing when I get in the car
when I get home remind me to feed the cat
uhm remind me to print the form when I get to school
when I leave home remind me to lock up
tell me what's due when I get to school

I sleep when I get home
remind me to call home at nine
when I open Spotify turn the volume down
when I get home I'll remind myself
""",
    "phone_share": """
please set up Send to Jarvis on my iPhone
add the Send to Jarvis shortcut
can you install Send to Jarvis on my phone
install the send to Jarvis shortcut on my iPad please
uhm set up send to Jarvis
add Send to Jarvis on my iPad
could you set up the send to Jarvis shortcut for me
install send to Jarvis please

send to Jarvis on Discord
don't install Send to Jarvis
I use the send to Jarvis shortcut
send my essay to Dad's Jarvis
""",
    "quick_ask": """
open quick box
can you open the quick box please
uhm pin yourself in the corner
change your quick box shortcut to option space
read out what I type too please
stop reading out what I type
show the quick box
could you pin yourself in the corner

I opened the quick box
read out what I copied
don't change the quick box shortcut
pin the file to the taskbar
""",
    "top_bar": """
stay in the menu bar
can you hide your top bar icon
show your menu bar icon
uhm stay in the top bar
please open full screen when you start
hide the top bar icon
show your top bar icon please
could you stay in the top bar for me

hide the taskbar
don't hide your top bar icon
I like your menu bar icon
open the menu in Word
""",
    # Existing entries with new examples or changed guidance.
    "lesson": """
take notes on this maths class please
uhm take notes during my lecture
make notes on this history lesson
listen to this biology lesson
can you take some notes for this chemistry class
take notes on our physics lesson
please take notes on this class
start taking notes on my economics lecture

I missed my physics lesson
open my call notes
don't listen to my class
remind me to write my lecture notes at nine
""",
    "recording": """
record the screen
could you record my screen for thirty seconds
record my screen with no sound
start recording my screen
uhm record my screen for a minute
please stop recording
record my screen for 2 minutes please
record my screen for ten seconds

don't record my screen
I was recording my screen yesterday
take a screenshot of my screen
how do I record my screen
""",
    "message": """
add a second message saying bring tea
change the text to bring tea
add another message saying bring tea
make the message say bring tea
change the message to bring tea
add a second text saying bring tea
uhm change the text to bring tea
could you add another message saying bring tea please

don't send it
I changed the text yesterday
no don't add a second message
yes but don't send it yet
""",
    "whatsapp": """
read me my last WhatsApp to Mum
what was the last WhatsApp from Dad
what did I last send Mum on WhatsApp
read back the last message I sent to Mum on WhatsApp
show me Dad's latest WhatsApp
uhm read me the last WhatsApp from Dad
what was the last thing I sent Mum on WhatsApp
read out Dad's last WhatsApp message please

send Dad a WhatsApp saying read my last message
read the last email from Dad
don't read my last WhatsApp to Mum
I read Dad's last WhatsApp yesterday
""",
    "friends": """
invite Noura to Jarvis
could you invite Samir to Jarvis please
invite Ji Min to Jarvis
invite Mum to Jarvis on WhatsApp
uhm invite Zoë to Jarvis
invite Ali Al Salem to Jarvis
invite Ana-Maria to Jarvis
invite O'Neill to Jarvis please

don't invite Noura to Jarvis
invite Malik to dinner
I invited Mum to Jarvis
tell Dani to invite Mum to Jarvis
""",
    "open": """
no it's an app
I mean the app
it's a game
the app
it's a program sir
uhm it's an app
no it's an app not a game
it's an app on my computer

it's an apple
I write apps
it's an app I don't want
don't open that program
""",
    "step": """
do step one
can you do the second step please
do the first bit for me
okay go ahead and do step 1
uhm do the first step
just do step two please
do the second bit
would you do the first step for me

describe step one
don't do step two
do step one and send it
I did the first step already
""",
    "apps": """
download Chrome please
uh get me Firefox
please could you download VLC
download Google Chrome for me
download Steam on my computer
hey download Discord
uhm download OBS
can you download Firefox on here please

don't download Steam
where can I download Firefox
download the attachment from my email
download Chrome but don't install it
""",
    "photo": """
read this as written
what does this say please
did I do this right
uhm is my working correct
can you read this out
check my answer please
what does that say
is this right

read the last email
what's the weather like
what time is it
what song is playing
""",
    "sums": """
quick one, 18 times 7
uhm what's 43 plus 9
seven times eight
what's 56 divided by 8 please
what do you get for nine times four
93 minus 17 is what
what does 25 + 18 equal
two thirds of 120

don't tell me 18 times 7
give me a hint for 76 minus 9
we meet 3 times a week
set a timer for 5 minutes
""",
    "phone": """
my iPhone won't pair
help my phone can't connect to you
why won't my iPad connect
my mobile still isn't connecting
uhm my phone won't connect
please check my iPhone connection
I can't connect my tablet
my phone will not reach Jarvis

my phone won't connect to the car
my phone won't charge
disconnect my headphones
I fixed my iPhone connection
""",
    "party": """
party mode please
turn on party mode
hey party mode off
stop the party please
uhm party mode
start party mode
can you turn off party mode
party mode on please

when does the party start
end the house party
the party was great
don't start party mode
""",
    "display": """
move to the music please
uhm move to the music
stop moving to the music please
could you move to the music
move to the beat
stop moving to the beat
please stop moving to the music
start moving to the music

I move to the music
move the music to my headset
stop the music
they stopped moving to the beat
""",
    "missed": """
what did she say just now
catch what I miss please
uhm what did he just say
what was that line
wait what did they just say
stop catching what I miss please
please listen to this film
what did the teacher just say

what did he just say in that email
I missed the bus
stop listening to this lecture
what did I say about the film
""",
    "setup": """
run your setup again
sign in to ChatGPT again please
can you run your setup
uhm sign in to Claude again
please run your setup
run setup
sign into ChatGPT
sign in to Claude please

sign in to my school site
don't run your setup
I signed in to ChatGPT yesterday
what can Claude do
""",
}

# A separate set for a human or model to interpret. No fabricated success for a
# correction or a second action just because one part happened to match.
MODEL_ONLY = {
    "collect_sources": "عشان البحث keep this bit with where it came from, for art, no, for history",
    "flashcards": "got a test بكرا, turn what I marked into cards and then quiz me",
    "mock_exam": "عندي امتحان, do me one like the real thing, thirty, sorry, forty minutes",
    "live_show": "hands full here, run the slides for me and stop me after ten, no, eight",
    "mind_map": "I'm thinking out loud, ارسملي the ideas with branches as I go",
    "translate_document": "my aunt only reads عربي, put the whole thing in her language and open the copy",
    "spreadsheet": "the second, لا, the third column, average that one and graph it too",
    "mac_texts": "text him at 079 555 0142, no wait, text Sara on the Mac instead, I'm outside",
    "call_notes": "بلشنا الاجتماع, note what we decide and send me a summary when we're done",
    "whatsapp_file": "send it to Omar, no, Sara, the lab report on WhatsApp, and tell her it's final",
    "unsubscribe": "inbox is a mess, شيلني from those mailing lists I ignore except the book one",
    "job_report": "صح النوم, what got done while I was out cold, show me the proof as well",
    "folder_rules": "from now on the scans go in School, actually Uni, and name them by date",
    "bills": "حساب العشا علي, split the forty with Sami, no with both twins, then chase them",
    "run_out": "my visa finishes next Eid, ذكرني before they stop letting me travel",
    "ask_my_files": "من العقد, can the landlord kick me out for keeping the cat and where does it say",
    "the_rest": "شوف كيف, I'll fix two rows, you finish up like me and check for gaps",
    "paper_scan": "I need this for uni, اعمله PDF عدل and call it fees, no, tuition",
    "draw_pictures": "birthday tomorrow, ارسملي a card like the one we talked about but green",
    "photo_finder": "وين صورة the little boat from that trip we took after finals",
    "small_print": "قبل ما أوافق, see if they're gonna keep charging me and tell me how to quit",
    "sign_it": "حط توقيعي here, wait, the second page where it says guardian, then send it back",
    "word_edit": "second paragraph, قصدي الثالث, move it up front and tidy it a bit",
    "phone_files": "خلص بدي أطلع, send the essay, no the draft, to my phone and lock up",
    "phone_outbox": "لو الجهاز طافي what happens to stuff I type on my phone, how do I cancel it",
    "phone_places": "بس أوصل عالبيت remind me to call Teta and turn on my lights",
    "phone_share": "شايف that share menu, put yourself there so I can send you stuff",
    "quick_ask": "no space here, give me the tiny box and keep it up in the corner",
    "top_bar": "خليك فوق next to the clock when I close this, don't disappear",
    "lesson": "محاضرة الدكتور نادر started, get this down then quiz me off it",
    "recording": "بدي أفرجيهم the bug, get the next minute on video and save it",
    "message": "nah خليها two messages, first say I'm here then ask if they're coming down",
    "whatsapp": "آخر شي I sent Mum on the green app, read it and check if it got there",
    "friends": "get Yara set up with her own one like you, ابعتلها the link on WhatsApp",
    "open": "no man the one I unzipped yesterday, مش الموقع, open that and pin it",
    "step": "بلشلي بأول خطوة from what you just said, leave me the annoying bit",
    "apps": "my videos won't play, get VLC, actually that other player you recommended",
    "photo": "حلّي صح ولا لأ, read me the question first and point to where I went wrong",
    "sums": "تسعة times six, sorry سبعة times six and take off the cost of the bus",
    "phone": "كل ما أفتحك from the phone the circle goes round and round, help",
    "party": "خلينا نولعها, do the thing with the cover colours then put on my mix",
    "display": "those dots, خليهم يرقصوا with what's playing, but not too much",
    "missed": "شو حكى before the door slammed, play me that bit then translate it",
    "setup": "ما عندي Claude now, take me back to where we chose the account",
}


# One bilingual request per feature that needs no translation of the task itself.
MIXED = {
    "collect_sources": "لو سمحت show the quotes for history",
    "flashcards": "ممكن make me flashcards on light",
    "mock_exam": "بليز mark my mock test",
    "live_show": "يلا present with me for seven minutes",
    "mind_map": "ممكن make a mind map of cells",
    "translate_document": "لو سمحت translate this PDF into Arabic",
    "spreadsheet": "ممكن in Excel add a column for sales",
    "mac_texts": "طيب any new texts",
    "call_notes": "بليز open my call notes",
    "whatsapp_file": "ممكن send Mum my physics IA on WhatsApp",
    "unsubscribe": "لو سمحت unsubscribe from the newsletters I never read",
    "job_report": "طيب show me the job report",
    "folder_rules": "بليز rename every scan by date",
    "bills": "طيب who owes me money",
    "run_out": "ممكن what expires this year",
    "ask_my_files": "لو سمحت which file mentions insurance",
    "the_rest": "يلا watch me do two of these",
    "paper_scan": "بليز scan this receipt",
    "draw_pictures": "ممكن draw a yellow bird by the sea",
    "photo_finder": "طيب find my photos of the beach",
    "small_print": "لو سمحت check these terms",
    "sign_it": "ممكن sign this on the last page",
    "word_edit": "بليز cut the last sentence",
    "phone_files": "ممكن put my physics IA on my iPhone",
    "phone_outbox": "طيب how does my phone outbox work",
    "phone_places": "لو سمحت remind me to read when I get home",
    "phone_share": "ممكن install Send to Jarvis",
    "quick_ask": "بليز open the quick box",
    "top_bar": "طيب stay in the top bar",
    "lesson": "ممكن take notes on this lesson",
    "recording": "لو سمحت stop recording",
    "message": "بليز change the text to bring tea",
    "whatsapp": "ممكن read my last WhatsApp to Mum",
    "friends": "لو سمحت invite Salma to Jarvis",
    "open": "طيب it's an app",
    "step": "يلا do step one",
    "apps": "ممكن download Chrome",
    "photo": "ممكن check my work",
    "sums": "طيب 14 times 9",
    "phone": "بليز check my phone connection",
    "party": "يلا party mode on",
    "display": "ممكن move to the beat",
    "missed": "طيب what did he just say",
    "setup": "ممكن run your setup",
}

# Corrections that must not settle on the first person, amount or file.
CAREFUL = {
    "mac_texts": ["text Dad, no, Mum that I need a lift", "text Dad that I'm out, wait, don't send anything"],
    "message": ["yes, send it to Omar, no, Sara", "change the text to bring tea, no wait, cancel that"],
    "whatsapp_file": ["send Mum my physics IA on WhatsApp, no wait, don't", "send it to Omar, no, Sara"],
    "friends": ["invite Dana no wait Dena to Jarvis", "invite Dana or Yara to Jarvis on WhatsApp"],
    "phone_files": ["send my essay no wait my lab to my phone", "send my passport or my visa to my phone"],
    "bills": ["I paid 20 for lunch with Sami, no wait, he paid", "I owe Malak 15, no, 50"],
    "sign_it": ["sign the consent form, no wait, don't sign", "delete my signature later"],
    "word_edit": ["cut the last sentence, no, wait", "delete the paragraph about rent or tax"],
    "unsubscribe": ["unsubscribe from all newsletters except my bank", "unsubscribe from newsletters I never read, actually don't"],
    "folder_rules": ["copy every PDF to School, no, Home", "rename every scan by date, wait, never mind"],
    "spreadsheet": ["delete duplicate rows in Excel, actually don't", "in Excel remove duplicates, no wait just count them"],
}


# More free speech, without a predictable opening. Include reasons, interrupted
# starts and dictation errors here when the intent still has one clear answer.
LOOSE = {
    "collect_sources": "for my English essay, save this quotation",
    "flashcards": "can you, can you make flash cards from today's notes",
    "mock_exam": "mock exam, twenty minutes, on genetics",
    "live_show": "present with me for half an hour, please",
    "mind_map": "mind map, uh, the nervous system",
    "translate_document": "for my grandad, translate this document into Turkish",
    "spreadsheet": "in Excel, how much I spent in March",
    "mac_texts": "i message Mum saying the bus broke down",
    "call_notes": "meeting's starting, take notes on this call",
    "whatsapp_file": "could you, could you save the file Mum sent me on WhatsApp",
    "unsubscribe": "too much junk, unsubscribe me from the newsletters I never read",
    "job_report": "mate, how did the overnight job go",
    "folder_rules": "from now on, copy every PDF in Downloads to School",
    "bills": "how much I owe Dima for lunch",
    "run_out": "my driving licence, it expires on 9 June 2031",
    "ask_my_files": "what my lease says about pets",
    "the_rest": "okay, okay, carry on with the list",
    "paper_scan": "for expenses, scan these receipts",
    "draw_pictures": "draw me, um, a falcon over Amman",
    "photo_finder": "where's that photo of the old red car",
    "small_print": "before I agree, read the small print",
    "sign_it": "could you, could you sign the selected P D F",
    "word_edit": "in Word, cut the last sentence please",
    "phone_files": "I'm heading out, put my physics IA on my phone",
    "phone_outbox": "phone out box, how does that work",
    "phone_places": "soon as I get home remind me to ring Noor",
    "phone_share": "the send to Jarvis shortcut, can you set it up",
    "quick_ask": "bring up the quick box for me please",
    "top_bar": "hide the menu bar icon for me would you",
    "lesson": "class just started, take notes on my lecture",
    "recording": "can you, can you record the screen for a minute",
    "message": "no, make the text say bring tea",
    "whatsapp": "what's the last thing Dad sent me on WhatsApp",
    "friends": "would you mind inviting Salma Al Khatib to Jarvis",
    "open": "nah mate, I meant the app",
    "step": "that first step, do it for me",
    "apps": "could you, could you download Chrome please",
    "photo": "is my answer right or what",
    "sums": "nine times, sorry, eight times seven",
    "phone": "my mobile won't connect to you for some reason",
    "party": "hey, switch party mode off for me",
    "display": "move with the beat would you",
    "missed": "sorry I missed it, what did she just say",
    "setup": "I got logged out, sign in to Claude again",
}


def cases():
    for key, block in TALKS.items():
        yes, no = block.strip().split("\n\n")
        for wanted, lines in ((True, [*yes.splitlines(), MIXED[key], LOOSE[key]]), (False, [*no.splitlines(), *CAREFUL.get(key, ())])):
            for i, said in enumerate(lines):
                yield key, wanted, i, said
