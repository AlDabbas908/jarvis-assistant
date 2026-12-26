"""The words of a request that may stand in a public report (in_public.py). Any other word is taken out, so a name, a place or a
subject he doesn't know about never gets through. Only add everyday words that say nothing about anyone.

WORDS is also what tricks.py lets a friend's trick type and open, so a word that is only wanted in reports goes in MORE."""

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

# Also kept in a report. Nothing here on health, bodies, food, faith, money, the law, places, jobs or school subjects, and no word that is a first name.
# The last few are in neither, though WORDS has some of them.
MORE = (WORDS | frozenset("""
printing sweep privacy backup backups installer installers onedrive icloud legit download proxy antivirus
ability absolutely accept accepted accepts accident accidentally accurate accurately across activate activated activates active activity actual adapt adjust
adjusted adjusting adjustment advanced advice affect affects agree agreed ago aha ahem alike allowed allowing almost alongside alright alternative
alternatively although amazing amount analyse analyze animated animation animations annoyed annoys anymore anyways apparently appeared appearing appears
application applications apply applied approach appropriate approve approved approximately aren't arrow arrows aside assume assumed assuming
attempt attempted attempts attention automatic availability available avoid aware awesome awful awkward awhile bad badly barely base based basic basically
became becoming beep beeping beeps begin beginning begins begun believe belong belongs below beneath bigger bits bizarre blank blink blinking blinks blocked blocks
blurry boring borrow bother bothering bound brand breaking breath bright broke bubble buffer buffering bugged buggy build building builds bunch
button's calibrate calibrated calling calm capable capital capture captured captures cares case cases catch catches category caught cause caused causes causing
certain certainly chance chances channel channels character characters charge charged charger charging cheap chosen chunk clarify classic clean cleaner cleanly clear cleared clearer
clearly clever clone cloned clones cloning closely closest cloud clue colours colors combination combine combined comfortable comic common commonly compare compared
comparison compatible complain complaining complaint complete completed completely complicated component compute conclude condition configuration configure configured confirmed
confirming confirms confuse confused confuses confusing confusion consider considered considering consistent consistently constant constantly contain containing contains content
continue continued continues continuing continuously convert converted convince cool copying correct corrected correctly corner corners correction couldn't countless
crackle crackling crackly crap crashing crazy create created creates creating creation curious currently custom customise customize damn data deal dealing dear decent
deep default defaults definitely delay delayed delays depend depending depends describe described describing deserve despite detail detailed detect detected detecting
detects determine device difference differences differently difficult difficulty digital dim dimmer direct directly disable disabled disables disabling disappear disappeared
disappearing disappears disconnect disconnected disconnecting disconnects discover discovered distorted distortion disturb doable double doubled doubt downloading
drag dragged dragging driver drivers dropped dropping dub due dull duplicate duration dynamic earlier earliest ease easier easiest easily easy echo echoes echoing effect effective effects
eh em emotion emphasis empties emulate enable enables enabling encounter encountered ended ending endless endlessly enjoy enjoyed enormous ensure entered entering entire entirely
equal equally er erm especially essential essentially etc eventually evidently exact exaggerated excellent excited exclusive excuse existing exists exit exits expected expecting
experience experimental experiment explained explanation explicitly explore express expressive extension extensions extent external extremely eyes face faces facing factor
fair fairly familiar fancy fault faulty favourite favorite feasible feed female fiddle field fields figured fill filled filter final finally fine finishing fixes fixing flash flashes flashing flat
flicker flickering flickers flip flow fluent folks foolish force forced forever forgetting forgot format formatting former forth forward found frame frames frankly freezing
frequency frequent frequently frozen frustrated frustration fully fun function functional functionality functions funny fuzzy gap gaps gather gathered general generally generate generated
generates generating generic gentle gently genuinely getting giant glad glitch glitches glitching glitchy global goal goodnight gosh gotcha gotten gradually grand greater greatest grey gray grey guessed
guessing guys ha handle handled handles handling handy happy harder hardest hardly hardware hasn't haven't heck height helped helpful helping helps here's hesitate hint hints hit
hits hm hmm hmmm hopefully hoping horizontal horrible how'd huge huh human hung idea ideas ideal ideally identical identify idle ignored imagine imitate imitated imitates imitating imitation immediate immediately
impersonate impersonating implement implemented impossible impress impressive improve improved improvement improvements improves improving inaccurate inactive inbuilt incorrect incorrectly increase
increased increases increasing incredibly indeed independent indicate indicates indicator individual info inform information initial initially input inputs instance instantly instruct instruction instructions intelligent intend
intended intends intense intention interact interaction interesting interface interfere interpret interrupt interrupted interrupting interruption interrupts introduce invalid invisible irritating isn't issue issues
it'd it'll items jerky joke joking jump jumped jumping jumps kidding killed kinda kinds knew knowing known label labels lacking lags lagged lagging lag laid laptop laptops largely launch launched
launches launching lead leads leading led length letter letters letting levels library lifelike likely limited limitation limitations listened listing literally load loaded loading loads location logged logic logging loop looped looping
loops lose loses losing loudly loudest lovely lower lowered lowest luck luckily machine machines magic magically mainly maintain major majority making manner manual manually mask
massive matched matches matching maximum maybe meaning meanwhile measure measured mess messed messing messy method methods middle mid million mimic mimicked mimicking mimics mini minimal minimum minor
mispronounce mispronounced mispronounces mispronouncing misheard mishear mishearing mishears misinterpret mistake mistaken mistakes misunderstand misunderstanding misunderstood mixed mm mmm modern modify modified moments
monotone mostly motion multiple mumble mumbling muffled mustn't mysterious namely narrow narrator nasal natural naturally nature nearest nearby necessarily necessary needing needless negative neutral
nice nicely nicer noise noises noisy none nonsense nope normally noticeable notified notify nah nearly numerous object objects obvious occasion occasional occasionally occur occurred occurs odd oddly oh okay omg
onto opposite optional options ordered ordering original originally oops ought output outputs overall overlap overlapped overlapping overlaps overly owner pace paired pairing pair partial partially particular
particularly patience pattern patterns paused pausing peculiar perfect perfectly perform performance performed performing performs perhaps period permanent permanently permissions permit permitted
phrase phrased phrases physical pitch pitched placed pleasant pleased pleasure pointless points polite politely poor poorly pop popped popping pops popup popups position positions positive possibility possible
possibly potential potentially practical practically precise precisely preference preferences preferred prefers presence present pressed pressing presumably pretend pretending pretends pretty prevent
preventing prevents primary prior priority probably procedure proceed proceeds process processing produce produced produces producing prompt prompted pronounce pronounced pronounces pronouncing pronunciation pronunciations proof
properly properties property propose provide provided provides providing punctuation purely purpose purposely pushed push pushes pushing puzzled quality quietly quit quite quits quote quoted quotes ran random randomly range rapid rapidly rare
rarely rate rates rating react reacted reacting reaction reacts readable realise realised realize realized realistic reality rebooted reboot rebooting reasonable reasonably receive received receives recently
recognise recognised recognises recognising recognize recognized recognizes recognizing recommend recommended recommends reconnect record recorded recover redo reduce reduces refer reference referring refers refresh refreshed refuse
refusing regardless region regular regularly reinstall reinstalled reinstalling reject rejected related relative relatively relaxed relevant reliable reliably reload rely remain remaining remains
remote remove removed removes removing repeatedly repetitive replace replacement replacing replicate replicating replying represent request requested requesting require required requires requiring resemble resembles resembling reset resets resetting resize resolution resolve resolved
respect respond responded responding responds response responses responsive restarted restarting restore restored restriction restrictions restrict result resulting retry reveal ridiculous rid robot robotic rotate rough roughly
rubbish rude ruined runs sad safe safely safety samples sample satisfied satisfying scary scratch scratchy screwed scrolled scrolling scrolls seamless secondary section sections seem seemed seems seldom select selecting selects senses sensible
sensitive sensitivity separate separately sequence serious seriously setups shall shaky shame shape sharp sharper shift shiny shortcut shortcuts shorten shorter shortly shouldn't shout shouting shouts shutting shy sign significant
significantly silently silly similar similarly simpler simplest simply simultaneously single situation situations sized sizes skipped skipping slider sliders slight slightly slowed slowing slowly slowness slurred smart smooth smoother smoothly
softer softly software solid solution solutions solve solved solves solving somehow sometime sometimes somewhat somewhere sort sorts sounded sounding space spaces spare speaking special specific
specifically specify spell spelled spelling spinning split sped speeding speeds spontaneously stable stable stammer standard startup state stated states static status steady stick sticks stopping strange
strangely stream streaming strength stretch strict strong stronger strongly structure struggle struggles struggling stutter stuttered stuttering stutters style styles subtle subtitle subtitles succeed success successful successfully
sudden suddenly sufficient suitable suited super support supported supporting supports suppose supposed supposedly surely surprise surprised surprising suspect swapped swapping switching symbol sync syncing synthetic synthesised synthesized
taking talks tap tapped tapping task technical technically temporarily temporary tend tends term terms terrible terribly thankfully that'd that'll there'll therefore they'd they'll they've thick thin
third thorough thoroughly though thousand throughout tidy tight till timbre timed timing tiny tired title titles toggle toggled toggles tonight tool tools total totally tougher toward trace train trained training transcribe transcribed transcribing transcript
transcription transfer transition transparent treat trick tricky trigger triggered triggering triggers trouble troubles troubleshoot true truly trust truth trying turning tweak type typical typically ugly uh uhh ultimately um umm unavailable unclear
uncomfortable underneath understanding understands unexpected unexpectedly unfortunately unhappy unhelpful uninstall uninstalled unique unknown unless unlike unlikely unnatural unnecessary unplug unplugged unplugging unpredictable unreadable unresponsive
unstable unsure unusable unusual unwanted updated updating upgrade upgraded upper upset urgent usable user's useful valid value variation variety various vary vertical via viewed viewing visible visibly visual vocal vocals voiced waited wakes waking
wanted wanting wants warned waste wasted wasting ways weird weirdly welcome well weren't what'll what's whenever whereas whether whisper whispering who'd who's whoa who'll wide wider width willing windowed wish wishes wonder
wonderful wondering worked worry worrying worse worst worth would've could've should've might've wouldn't wow wrongly yeah yep yup zero zoomed zooming
accents adult deepest mine bass actually here ok finish finishes backs choosing chooses chill tall cheaper fullscreen calculator taller older wake-up earphones cable plugged socket usb tv cpu gpu ram fps childish cadence tones tonal warmer warm crisp crispy raspy husky whispery lively energetic dramatic slang fluently bilingual
male female recordings recorded sampled voiceprint enrol enroll enrolled online locally
ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen twenty thirty forty fifty sixty seventy eighty ninety hundred second fourth fifth sixth seventh eighth ninth tenth half quarter once twice
""".split())) - frozenset("""
sad unhappy upset tired worry worrying shy ugly scary killed accident alone job jobs grade grades relaxed hurt
""".split())  # fine to ask for, and too telling about someone

# The languages and accents he can be asked for. Kept with a capital as well.
LANGUAGES = frozenset("english british american spanish french german italian portuguese arabic".split())
