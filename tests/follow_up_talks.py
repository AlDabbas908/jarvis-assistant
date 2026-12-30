"""Invented conversations. Each line gives the words, who should take them, what we should hear,
what (if anything) may change and which question, if any, is live afterwards."""
import re
from dataclasses import dataclass


@dataclass(frozen=True)
class Turn:
    say: str
    local: str
    hear: str
    effect: tuple = ()
    waiting: str = ""


def confirm(say, hear, waiting=""):
    return Turn(say, "confirmation", hear, waiting=waiting)


TIME = Turn("What's the time?", "instant_answer", ":")
SUM = Turn("What's 17 plus 28?", "instant_answer", "45")
RAIN = Turn("What's the weather tomorrow?", "instant_answer", "Amman")
CITY = Turn("What's the weather in Paris?", "instant_answer", "Paris")
CALC = Turn("Open Calculator", "quick_command", "Calculator", ("open", "Calculator"))
MUSIC = Turn("Open Spotify", "quick_command", "Spotify", ("open", "Spotify"))
LEFT = confirm("No, leave it", "left")
OPTIONS = ["On my way", "Tomorrow instead", "What time works?"]
IDEAS = "What should I say back to Mira Lake?"
TEXT = "Message Nila on WhatsApp that the tent is ready"
TENT, WATER = "The tent is ready", "Please bring water"
EDIT = "Change the text to please bring water"
OTHER = "No, the other one"
WHICH = Turn(TEXT, "message", "Nila Reed.*Nila Vale", waiting="choice")
NUMBERS = {"Nila Reed": "962795550101", "Nila Vale": "962795550102", "Mira Lake": "Mira Lake"}


def draft(say, name, words, local="confirmation"):
    return Turn(say, local, f'{name}.*"{re.escape(words)}".*Shall I send', waiting="send")


def sent(name, words, yes="Yes"):
    return Turn(yes, "confirmation", "Sent to", ("whatsapp", NUMBERS[name], words))


def ideas():
    # Different chats with the same question. Two suggestions allow "the other",
    # three need a number. Every route back to an idea still needs a fresh yes.
    who = "Mira Lake"
    ask = confirm("That one", "Which one", "choice")
    for count in (2, 3):
        start = Turn(IDEAS, "replies", '.*'.join(map(re.escape, OPTIONS[:count])) + ".*Which one", waiting="choice")
        for i, pick in enumerate(("The first one", "Option two", "The last one")):
            n = (i if i < 2 else count - 1)
            first = draft(pick, who, OPTIONS[n])
            m = 1 if n == 0 else 0
            swap = [draft(OTHER, who, OPTIONS[m])] if count == 2 else [
                confirm(OTHER, "Which one", "choice"), draft(("One", "Two")[m], who, OPTIONS[m])]
            back = draft("Actually, the " + ("first", "second", "third")[n] + " one", who, OPTIONS[n])
            paths = {
                "change": [start, ask, first, *swap, sent(who, OPTIONS[m])],
                "reconsider": [start, first, *swap, back, LEFT],
                "check": [start, first, draft("Are you sure?", who, OPTIONS[n], "recheck"), *swap,
                          draft("Say that again", who, OPTIONS[m], "repeat"), sent(who, OPTIONS[m], "Yes please")],
                "unclear": [start, confirm("First or second", "Which one", "choice"), ask, first, LEFT, CALC] if count == 2 else
                           [start, confirm("The fourth one", "Which one", "choice"), first, *swap, LEFT, MEDIA],
                "delayed": [start, first, *swap, TIME, SUM, RAIN, sent(who, OPTIONS[m], "Send it")],
            }
            for path, turns in paths.items():
                yield f"ideas-{count}-{i}-{path}", turns


def people():
    for name, other, pick, ordinal in (("Nila Vale", "Nila Reed", "Vale", "second"), ("Nila Reed", "Nila Vale", "Reed", "first")):
        first = draft(pick, name, TENT)
        change = draft(OTHER, other, TENT)
        clarify = confirm("That one", "Which Nila", "choice")
        fix = draft(EDIT, name, WATER)
        other_words = draft(OTHER, other, WATER)
        back = draft(f"No, the {ordinal} one", name, TENT)
        for start, intro in (
                ("names", [WHICH, clarify, first]),
                ("positions", [WHICH, draft(f"The {ordinal} one", name, TENT)]),
                ("doubt", [CITY, WHICH, confirm("The other one", "Which Nila", "choice"), first])):
            paths = {
                "refuse": [change, back, LEFT],
                "edit-first": [fix, other_words, sent(other, WATER)],
                "edit-last": [change, draft(EDIT, other, WATER), draft("No, the other Nila", name, WATER), sent(name, WATER)],
                "check": [change, draft("Are you sure?", other, TENT, "recheck"), sent(other, TENT)],
                "aside": [change, TIME, SUM, RAIN, draft("No, the other Nila", name, TENT), LEFT],
                "back": [change, back, fix, other_words, draft("I meant " + name, name, WATER), sent(name, WATER)],
            }
            for path, turns in paths.items():
                yield f"people-{pick}-{start}-{path}", intro + turns




PAIRS = {"Cedar": ("Red", "Blue"), "Cobalt": ("East", "West")}
PLACES = ("Documents", "Downloads")
BEACON = Turn("Open the Beacon PDF", "file", "Opening Beacon", ("file", "Documents/Beacon.pdf"))
CANCEL = confirm("No", "cancelled")
POINT = confirm("That one", "Which file", "choice")


def documents():
    for subject, pair in PAIRS.items():
        names = [f"{subject} {colour}" for colour in pair]
        paths = [f"{folder}/{name}.pdf" for folder, name in zip(PLACES, names)]
        order = ("first", "second")
        listing = Turn(f"Open the {subject} PDF", "file", ".*".join(names) + ".*Which one", waiting="files")
        choose = Turn(f"Delete the {subject} PDF", "file_move", ".*".join(names) + ".*Which file", waiting="choice")
        move = Turn(f"Move the {subject} PDF to my desktop", "file_move", ".*".join(names) + ".*Which file", waiting="choice")
        for i, j in ((0, 1), (1, 0)):
            pick = f"The {order[i]} one"
            other = f"No, the {order[j]} one"
            path, second = paths[i], paths[j]
            name, alt = names[i], names[j]
            desktop = f"Desktop/{name}.pdf"
            first = Turn(pick, "file", f"Opening {name}", ("file", path))
            switch = Turn(OTHER, "file", f"{alt}.*Shall I open", waiting="files")
            correct = Turn("That one", "file", f"Opening {alt}", ("file", second))
            here = Turn("Where is it?", "file", PLACES[i])
            there = Turn("Where did you find it?", "file", PLACES[j])
            delete = Turn("Delete that file", "file_move", f"Put {name} in", waiting="confirm")
            ask = confirm(pick, f"Put {name} in", "confirm")
            remove = Turn("Yes", "confirmation", "Recycle Bin", ("move", path, f"Trash/${name}.pdf"))
            remove_alt = Turn("Yes", "confirmation", "Recycle Bin", ("move", second, f"Trash/${alt}.pdf"))
            moved = Turn(pick, "confirmation", f"{name} is on your desktop", ("move", path, desktop))
            undo = [Turn("What did you just do?", "deeds", f"moved {name}"),
                    Turn("Undo that", "deeds", f"{name}.*undo", waiting="confirm"),
                    Turn("Yes", "confirmation", "Undone", ("move", desktop, path))]
            paths_back = {
                "ask": [listing, Turn("That one", "file", "Which one", waiting="files"), first, here,
                        Turn("Open it", "file", name, ("file", path))],
                "switch": [listing, first, switch, correct, there, Turn(OTHER, "file", f"{name}.*Shall I open", waiting="files"),
                           Turn("Yes", "file", name, ("file", path)), here],
                "ordinal": [listing, first, SUM, CITY, TIME, Turn(other, "file", f"Opening {alt}", ("file", second)), there],
                "new-list": [BEACON, listing, first, switch, correct, Turn("Open that file", "file", alt, ("file", second))],
                "forget-old": [BEACON, listing, Turn("Delete that file", "file_move", "Which file", waiting="choice"), POINT, ask, remove],
                "change-bin": [listing, first, delete, confirm(OTHER, f"Put {alt} in", "confirm"), remove_alt],
                "choose-bin": [choose, POINT, ask, confirm(other, f"Put {alt} in", "confirm"), CANCEL],
                "undo-choice": [BEACON, choose, ask, confirm(OTHER, f"Put {alt} in", "confirm"), ask, remove],
                "abandon": [choose, ask, TIME, SUM, BEACON, Turn("What did you just do?", "deeds", "opened Beacon")],
                "move": [BEACON, move, POINT, moved, Turn("Where is it?", "file", "Desktop"), *undo],
                "move-found": [listing, first, here, Turn("Move it to my desktop", "file_move", f"{name} is on your desktop", ("move", path, desktop)),
                               undo[0], Turn("Undo that", "deeds", "Undone", ("move", desktop, path))],
                "no-move": [move, POINT, TIME, CALC, last_action("opened Calculator")] if i == 0 else
                           [move, POINT, CANCEL, listing, first, here, last_action(f"opened {name}")],
                "move-then-bin": [move, moved, TIME, delete,
                                  Turn("Yes", "confirmation", "Recycle Bin", ("move", desktop, f"Trash/${name}.pdf"))],
                "wrong-chat": [WHICH, draft("Reed", "Nila Reed", TENT), listing, first, switch, correct, there,
                               draft("Send it", "Nila Reed", TENT), LEFT],
                "wrong-file": [listing, first, WHICH, draft("Vale", "Nila Vale", TENT), draft(OTHER, "Nila Reed", TENT),
                               sent("Nila Reed", TENT), Turn("What did you just do?", "deeds", "message on WhatsApp")],
            }
            for path_name, turns in paths_back.items():
                yield f"files-{subject}-{order[i]}-{path_name}", turns


def recall(hear, request="Go back three questions", waiting=""):
    return Turn(request, "look_back", hear, waiting=waiting)


def last_action(hear):
    return Turn("What did you just do?", "deeds", hear)


def returns():
    for subject, pair in PAIRS.items():
        listing = Turn(f"Open the {subject} PDF", "file", "Which one", waiting="files")
        for i, colour in enumerate(pair):
            name, alt = f"{subject} {colour}", f"{subject} {pair[1-i]}"
            path = f"{PLACES[i]}/{name}.pdf"
            pick = Turn(("The first one", "The second one")[i], "file", name, ("file", path))
            other = Turn(OTHER, "file", f"{alt}.*Shall I open", waiting="files")
            again = Turn("Open it", "file", f"Opening {name}", ("file", path))
            home = Turn("Where is it?", "file", PLACES[i])
            yield f"back-{name}-move", [listing, pick, BEACON, SUM, recall(name),
                                       Turn("Move it to my desktop", "file_move", f"{name} is on your desktop", ("move", path, f"Desktop/{name}.pdf")),
                                       last_action(f"moved {name}"), Turn("Undo that", "deeds", "Undone", ("move", f"Desktop/{name}.pdf", path))]
            yield f"back-{name}-list", [listing, BEACON, RAIN, recall(subject, waiting="files"),
                                       recall("which file", "What did you ask me?", "files"), pick, home, again]
            yield f"back-{name}-switch", [CALC, listing, pick, BEACON, TIME, recall(name, "Jump back 3 turns"), home, again, other,
                                          Turn("That one", "file", alt, ("file", f"{PLACES[1-i]}/{alt}.pdf")), last_action(f"opened {alt}")]


MILES = Turn("Convert 10 km to miles", "instant_answer", "6.21 miles")
PERCENT = Turn("What is 15 percent of 200?", "instant_answer", "30")
ZONE = Turn("What's the time in London?", "instant_answer", "London")
DATE = Turn("What day is it?", "instant_answer", "day")
MEDIA = Turn("Pause the music", "quick_command", "Paused", ("media", "pause"))
LOUDER = Turn("Turn the volume up", "quick_command", "Volume up", ("volume", "up", 10))
GUIDE = Turn("What can you do with music?", "guide", "For music")
CALENDAR = Turn("What's on my calendar tomorrow?", "quick_command", "English oral practice.*Dentist", ("calendar", "tomorrow"))
MAIL = Turn("Read my latest email", "quick_command", "Tali Brook.*Kites", ("read", ""))
BIN = Turn("Delete the email from Tali Brook", "quick_command", "Delete.*Tali Brook.*Kites", waiting="confirm")
CHECK_MAIL = recall("Delete.*Kites", "What did you ask me?", "confirm")
GONE = Turn("Yes", "confirmation", "Deleted Items", ("delete_email", "Kites"))
CLOSE = Turn("Close Spotify", "quick_command", "Close spotify", waiting="confirm")
CLOSED = Turn("Yes", "confirmation", "Closed spotify", ("close", "spotify"))
TIMER = Turn("Set a timer for nine minutes", "reminder", "9 minutes", ("timer", 9, ""))
LEFT_ON_TIMER = Turn("How much time is left?", "reminder", "9 minutes left")
UNDO_TIMER = [Turn("Undo that", "deeds", "timer.*undo", waiting="confirm"), Turn("Yes", "confirmation", "timer is gone", ("undo_timer",))]
BACK = "No, the one before that"
NO_QUESTION = recall("not waiting", "What did you ask me?")
OFF_SCREEN = recall("public card", "What did you just show me?")
ON_SCREEN = recall("Calendar", "What did you show me?")
REED = draft("Reed", "Nila Reed", TENT)
VALE = draft(OTHER, "Nila Vale", TENT)


def threads():
    # Return to different points in a discussion. Ask, check a result and then
    # act on something else. A remembered request must never replay itself.
    for topic, start in {
        "morning": [CALENDAR, TIME, RAIN, MILES, PERCENT],
        "travel": [GUIDE, CITY, DATE, ZONE, TIME, CALENDAR],
        "inbox": [CALC, MAIL, PERCENT, ZONE, RAIN],
        "checklist": [BEACON, MILES, CALC, MEDIA, TIME],
        "window": [CITY, CALENDAR, MUSIC, CLOSE, CANCEL, DATE, SUM],
        "volume": [MUSIC, LOUDER, SUM, MEDIA, PERCENT, DATE],
        "class": [MILES, SUM, ZONE, PERCENT, RAIN, CITY, CALC],
        "waiting": [WHICH, REED, VALE, LEFT, TIME, CALC, CITY, MILES, RAIN],
    }.items():
        a, b, c, d = [re.escape(t.say.rstrip("?")) for t in start[-4:]]
        for end, rest in {
            "earlier": [recall(b), recall(a, BACK), GUIDE, NO_QUESTION],
            "ask": [recall(d, "What was my last question?"), recall(c, "What did I ask two turns ago?"), recall(b, "Go back one more"), SUM],
            "timer": [TIMER, LEFT_ON_TIMER, recall(d), last_action("set a timer"), *UNDO_TIMER],
            "interrupt": [CLOSE, recall("Close spotify", "What was your last question?", "confirm"), recall(c), NO_QUESTION, CALC],
            "message": [recall(c, "Back to my question from two turns ago"),
                        *([draft(TEXT, "Nila Vale", TENT, "message"), draft(OTHER, "Nila Reed", TENT)] if topic == "waiting" else [WHICH, REED]),
                        VALE, sent("Nila Vale", TENT), last_action("message on WhatsApp")],
            "email": [BIN, CHECK_MAIL, CANCEL, recall(d), MAIL, OFF_SCREEN],
        }.items():
            yield f"thread-{topic}-{end}", start + rest


def mixed():
    first = Turn("Open the Cedar PDF", "file", "Which one", waiting="files")
    pick = Turn("The second one", "file", "Opening Cedar Blue", ("file", "Downloads/Cedar Blue.pdf"))
    red = Turn("That one", "file", "Opening Cedar Red", ("file", "Documents/Cedar Red.pdf"))
    file_turns = [first, recall("Which file", "What did you show me?", "files"), pick,
                  Turn(OTHER, "file", "Cedar Red.*Shall I open", waiting="files"), red]
    chat = [WHICH, recall("Which Nila", "What did you ask me?", "choice"), REED, VALE,
            draft(EDIT, "Nila Vale", WATER), draft("The other Nila", "Nila Reed", WATER)]
    verify = recall("Nila Reed.*water", "What did you ask me?", "send")
    offer = Turn(IDEAS, "replies", "On my way.*Tomorrow instead", waiting="choice")
    later = draft("Two", "Mira Lake", OPTIONS[1])
    now = draft(OTHER, "Mira Lake", OPTIONS[0])
    edit = [offer, recall("Which one", "What did you ask me?", "choice"), later, now]
    arrange_day = [CALENDAR, ON_SCREEN, PERCENT, TIME, recall("calendar.*Dentist"), CITY, DATE]
    start_music = [MUSIC, LOUDER, MEDIA, GUIDE, last_action("paused the music")]
    timer = [TIMER, MILES, LEFT_ON_TIMER, RAIN, last_action("timer"), *UNDO_TIMER]
    for topic, turns in {
        "mail-instead": [MAIL, OFF_SCREEN, *chat, verify, LEFT, BIN, CHECK_MAIL, GONE, last_action("deleted an email")],
        "old-bin": [BEACON, BIN, CHECK_MAIL, ZONE, NO_QUESTION, CALENDAR, ON_SCREEN, SUM, recall("London"), last_action("opened Beacon")],
        "message-after-mail": [BIN, CHECK_MAIL, CANCEL, *edit, sent("Mira Lake", OPTIONS[0]), NO_QUESTION, MAIL],
        "window": [MUSIC, CLOSE, recall("Close spotify", "What did you ask me?", "confirm"), CLOSED, TIMER, TIME, *UNDO_TIMER],
        "no-replay": [*chat, verify, sent("Nila Reed", WATER), TIME, SUM, recall("Yes"), NO_QUESTION, last_action("sent Nila")],
        "parked": [*chat, verify, MILES, TIME, ZONE, draft(OTHER, "Nila Vale", WATER), LEFT, last_action("Nothing")],
        "evening": [*arrange_day, *file_turns, *start_music, *chat, verify, LEFT, TIMER, LEFT_ON_TIMER, TIME, *UNDO_TIMER],
        "start-over": [*chat, LEFT, *file_turns, *edit, sent("Mira Lake", OPTIONS[0]), last_action("sent Mira"), *arrange_day],
        "reading": [*arrange_day, MAIL, TIME, ZONE, recall("Read my latest email"), BIN, CHECK_MAIL, CANCEL, *file_turns, *timer],
        "wrong-yes": [*start_music, CLOSE, TIME, NO_QUESTION, *edit, LEFT, *chat, verify, sent("Nila Reed", WATER), *file_turns],
        "end-of-day": [*timer, *file_turns, *arrange_day, MAIL, OFF_SCREEN, BIN, CHECK_MAIL, CANCEL, *edit, LEFT],
        "wrong-draft": [*chat, *file_turns, draft("Send it", "Nila Reed", WATER), LEFT, *arrange_day, *start_music],
        "change-subject": [*file_turns, *edit, LEFT, *timer, *arrange_day, BIN, CHECK_MAIL, GONE],
        "forgetful": [*arrange_day, *start_music, *file_turns, recall("Which question", "Go back nine questions", "choice"),
                      TIME, NO_QUESTION, *chat, LEFT, last_action("opened Cedar Red")],
    }.items():
        yield f"mixed-{topic}", turns


def talks():
    yield from ideas()
    yield from people()
    yield from documents()
    yield from returns()
    yield from threads()
    yield from mixed()
