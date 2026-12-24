"""The words of a request that may stand in a public report (in_public.py). Any other word is taken out, so a name, a place or a
subject he doesn't know about never gets through. Only add everyday words that say nothing about anyone."""

WORDS = frozenset("""
a able about above accent account accounts act action actions add added adding adds after afterwards again against ahead alarm alarms
album alert alerts all allow allows alone along aloud already also altogether always am an and another answer answered answering answers
any anyone anything anyway anywhere apart app appear appears appointment apps arabic are aren't around arrive arrives article as ask
asked asking asks asleep assistant assistants at attached attachment attachments audience audio auto automatically away back background
balanced bar be beat because become becomes bed been before behind being below beside best better between bigger bin bit black block
blue bluetooth board book books bool borderless both bottom box boxes brain branch break breaks brief briefing brighter brightness bring
brings broken browser budget bug bugs built busy but button buttons buy buying buys by calendar call called calls came camera can can't
cancel cancelled cancels captions car careful carefully carries carry center centre change changed changes chart chats check checked
checking checks choose circle class classic classmates clean clears click clicked clicks clip clipboard clips clock close closed closer
closes closing code codes coding cold color colour come comes coming comma command commands comments committed computer computers
confirm connect connected connection connectors console contacts control conversation copied copies copy core corner correcting
corrections cost costs could couldn't count countdown counted country counts couple course cover covers crash crashed crashes cross
current cursor curve cut cuts daily dark darker date dates day day's days deadlines debate debug decide decides decisions deeper degrees
delete deleted deletes deleting demanding description desktop details devices diagram diagrams dictate dictation dictations did didn't
different directions disk dismiss display do dock document documents does doesn't doing don't done doubt down downloaded downloads draft
drafts draw drawing draws drive drives drops due during each early edit edited editor effort eight either else else's email emails empty
enabled encrypted end ends english enter entrance entry error errors escape essay essays even evening evenings event events ever every
everyday everyone everything exactly example examples except exchange exchanges exist expect explain explaining explains explanations
export extended extra fact failed failing fails fake far fast faster fastest feature features feed feedback few figure figures file
files fills film find finding finds finished first fit fits five fix fixed float floating focus folder folders follow following follows
for forecast forget forgets forgotten form formal four free freeze freezes fresh friend friends from front frozen full funnier further
game games gaming gestures get gets give given gives giving go goes going gone good goodbye got grade grades grammar graph graphics
graphs green greetings group groups guess guide habit habits had half hand handed hands hang hangs happened happening happens hard
has hasn't have haven't he he'll he's headphones heads headset headsup health hear heard hears held hello help her hey hibernate hidden
hide high higher highlighted him himself his history hogging hold holds hologram home homework hot hour hours how how's however hud
humour hybrid i i'd i'll i'm i've icon if ignores ignoring import important in inbox include included includes index ing inside install
installed instant instantly instead internet into involved is isn't it it's items its itself job jobs jokes just keep keeping keeps kept
key keyboard keys keywords kind know knows laggy language languages larger last lasting late lately later latest layout layouts learn
learned learning learns least leave leaves leaving left less lesson lessons let let's lets level light like liked limit limits line
lines link linked links list listed listen listening listens lists little live local lock locked locking locks log login logs long
longer longest look looked looking looks loop lost loud louder low lyrics made mail mailbox mails main make makes male manager managers
many map marked marks match matter matters maximise maximize may me mean means meant media meetings memory mention mentioned mentions
menu message messages mic microphone middle midnight might mind minimise minimised minimises minimize minus minute minutes misheard miss
missed mix mode model models modes moment money monitor month months more morning most motion mouse move moved moves moving much music
mute muted my myself name named names near nearer nearly need needed needs neither network never new newest news newspaper next night no
nobody normal normalize not note noted notes nothing notice noticed noticing notifications now nowhere number numbers obvious of off
offer offers official offline often old older on once one ones only open opened opening opens option or orange orb order orders ordinary
other others otherwise our out over overdue own pack packages packed packing page pages paid palm panel panels paper papers paragraph
paragraphs parcel parcels part parts pass passages passed passes past paste path pause pauses payment pays pc people people's per
percent permission person personal personality phone phone's photos pick picked picks picture pictures pipeline pipelines place places
plain plan planned planning plans play played player playing playlist playlists plays please plugin plugins plus point port power prefer
prepared press presses preview previews previous print printed printer prints private problems processes processor processor's profile
profiles program programs progress project projects prompts proper prove public published pulls put puts question questions queue quick
quicker quiet quieter quiz quiz's quizzes radio raise raised rather reach reaches read reading reads ready real really reason reasoning
recent recognition recording recordings recycle red reduced refuses remember remembered remembers remind reminder reminders reminds
rename renew renewal renews reopen repeat repeated repeating repeats replaced replays replies reply report repository's request requests
research rest restart restarts results resume return returns reverse revision right room round route route's router routes routines
rules run running runs said sale same sandbox save saved saves saw say saying says scan schedule scheduled school school's schoolwork
score screen screens screenshot screenshots scripts scroll sealed search searches searching second seconds section see seen sees
selected selection self send sending sends sent sentence sentences service session sessions set sets setting settings setup seven
several shapes share shared sharing she shopping short shorter should show showing shown shows shrink shuffle shut shutdown shuts
shutting side sides sight sign signed signs silence silent simple since sir site site's sites sits six size skill skills skip skips sky
sleep slide slides slow slower small smaller snooze so some someone something song songs soon sooner sound sounds source sources speak
speaker speakers speaks speech speed spells spend sphere spoke spoken spot spotting spread spreadsheet stage stand standing stands star
stars start started starting starts stay stays step steps still stop stopped stops stopwatch storage story straight strip stuck studied
study studying stuff subject subject's subjects submit submits subscription subscriptions such suggest suggestion suggestions suits
summaries sums supply sure swap switch switched switches system tab tables take taken takes talk talked talking talks tap task taskbar
tasks teach teacher technology television tell tells temperature ten terminal test tests text than thank thanks that that's the their
them themselves then there there's these they they're thing things think thinking thinks thirty this those thought thread threads three
through tick ticked tickets ticks time timer timers times timetable tip tips title to today today's together told tomorrow tomorrow's
tone tones too took tool top topic topics touch towards town track trackpad traffic trailer translate tricks tried tries trip trips try
turn turned turns twice two type typed types typing under understood undo undoes undone unless unmute unsaved unsure until up update
updates ups usage use used useful user uses using usual usually value vault vaults version versions very video videos view voice voices
volume wait waiting waits wake wakes wakeword wallpaper want warn warning warnings was wasn't watch watched watches watching wave
waveform way we weak weather web webcam websites week week's weekly weeks well went were what what's whatever whatsapp when whenever
where wherever whether which whichever while white whiteboard who whoever whole whose why wide wifi will window windows with within
without won won't word words work worked working works workspace workspaces world would wrap write writes writing written wrong wrote
yearly yellow yes yesterday yet yo you you'd you're you've your yours yourself youtube zoom
annoying circles dumb frustrating hadn't idiot manage managed mustn't needn't shouldn't sorry stupid third ugh unable understand useless we're weren't wouldn't you'll
""".split())

# Written with a capital, and kept all the same.
PROGRAMS = frozenset("""
spotify youtube google chrome edge firefox safari word excel powerpoint outlook whatsapp discord toddle obsidian windows mac macos
iphone android steam notepad explorer finder github chatgpt claude jarvis friday ultron teams zoom netflix gmail notion bluetooth nvidia
""".split())
